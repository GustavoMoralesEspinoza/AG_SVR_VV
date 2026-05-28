"""SVR-based initial network segmentation for PHASE_05.

This implementation is conservative: it builds a graph from extracted lines and
transformers, uses SVR candidate buses as boundaries when available, and falls
back to a single whole-network zone when reliable boundaries cannot be inferred.
"""

from __future__ import annotations

import csv
from dataclasses import asdict
from pathlib import Path
from typing import Any

from network.case_loader import CaseLoader
from network.device_mapper import DeviceMapper
from network.device_mapper import DeviceMappingResult
from network.device_mapper import normalize_bus_name
from network.dss_interface import DSSInterface
from network.network_extractor import NetworkExtractor
from network.network_model import NetworkModel
from segmentation.zone_assignment import assign_loads_to_zones
from segmentation.zone_assignment import assign_pvs_to_zones
from segmentation.zone_model import NetworkZone
from segmentation.zone_model import ZoneMappingResult
from utils.logging_utils import print_key_value
from utils.logging_utils import print_list
from utils.logging_utils import print_phase_header
from utils.logging_utils import print_step
from utils.logging_utils import print_summary
from utils.path_utils import ensure_directory
from utils.path_utils import resolve_path
from utils.serialization import load_yaml
from utils.serialization import save_json


class SVRBasedSegmenter:
    """Segment a NetworkModel using SVR candidate boundaries when available."""

    def __init__(
        self,
        network_model: NetworkModel,
        device_mapping_result: DeviceMappingResult | None = None,
        config: dict[str, Any] | None = None,
        verbose: bool = False,
    ):
        self.network_model = network_model
        self.device_mapping_result = device_mapping_result
        self.config = config or {}
        self.verbose = verbose
        self.graph: dict[str, set[str]] = {}
        self.bus_coordinates: dict[str, dict[str, float]] = {}

    def build_graph(self) -> dict[str, set[str]]:
        """Build an undirected bus graph from lines and transformers."""

        graph: dict[str, set[str]] = {}
        for bus in self.network_model.buses:
            name = normalize_bus_name(bus.name)
            if name:
                graph.setdefault(name, set())

        for line in self.network_model.lines:
            self._add_edge(graph, line.bus1, line.bus2)

        for transformer in self.network_model.transformers:
            buses = [normalize_bus_name(bus) for bus in transformer.buses if normalize_bus_name(bus)]
            for index in range(len(buses) - 1):
                self._add_edge(graph, buses[index], buses[index + 1])

        self.graph = graph
        edge_count = sum(len(neighbors) for neighbors in graph.values()) // 2
        print_key_value("Graph nodes", len(graph), phase_name="PHASE_05", enabled=self.verbose)
        print_key_value("Graph edges", edge_count, phase_name="PHASE_05", enabled=self.verbose)
        return graph

    def identify_source_bus(self) -> str | None:
        """Pick a conservative source bus candidate."""

        if not self.graph:
            return None
        candidates = [bus for bus in self.graph if "source" in bus.lower()]
        source_bus = sorted(candidates)[0] if candidates else sorted(self.graph)[0]
        print_key_value("Source bus candidate", source_bus, phase_name="PHASE_05", enabled=self.verbose)
        return source_bus

    def identify_svr_boundary_buses(self) -> dict[str, list[str]]:
        """Collect normalized boundary buses from SVR candidates."""

        boundaries: dict[str, list[str]] = {}
        if not self.device_mapping_result:
            print_list("SVR candidates used as segmentation boundaries", [], phase_name="PHASE_05", enabled=self.verbose)
            return boundaries

        for svr in self.device_mapping_result.control_devices.svrs:
            buses = [normalize_bus_name(bus) for bus in svr.buses if normalize_bus_name(bus)]
            buses = [bus for bus in buses if bus in self.graph]
            if buses:
                boundaries[svr.device_id] = sorted(set(buses))

        printable = [f"{device}: {buses}" for device, buses in boundaries.items()]
        print_list("SVR candidates used as segmentation boundaries", printable, phase_name="PHASE_05", enabled=self.verbose)
        return boundaries

    def segment_by_svr(self) -> list[NetworkZone]:
        """Create zones using SVR boundaries or a single fallback zone."""

        if not self.graph:
            self.build_graph()

        source_bus = self.identify_source_bus()
        boundaries = self.identify_svr_boundary_buses()

        if not boundaries:
            buses = sorted(self.graph)
            return [
                NetworkZone(
                    zone_id="Zone_1",
                    name="Zone_1",
                    description="Whole-network fallback zone; no reliable SVR boundary buses were available.",
                    upstream_device=None,
                    buses=buses,
                    source_bus=source_bus,
                    metadata={"segmentation_mode": "single_zone_fallback", "reason": "no_svr_boundary_buses"},
                )
            ]

        assigned: set[str] = set()
        zones: list[NetworkZone] = []
        for index, (device_id, boundary_buses) in enumerate(boundaries.items(), start=1):
            reachable = self._bfs_from_many(boundary_buses, blocked=set().union(*[set(buses) for name, buses in boundaries.items() if name != device_id]))
            assigned.update(reachable)
            zones.append(
                NetworkZone(
                    zone_id=f"Zone_{index}",
                    name=f"Zone_{index}",
                    description=f"Zone seeded from SVR boundary candidate {device_id}.",
                    upstream_device=device_id,
                    buses=sorted(reachable),
                    regcontrols=[device_id],
                    source_bus=boundary_buses[0] if boundary_buses else source_bus,
                    metadata={"segmentation_mode": "svr_boundary_candidate", "boundary_buses": boundary_buses},
                )
            )

        remaining = sorted(set(self.graph) - assigned)
        if remaining:
            zones.insert(
                0,
                NetworkZone(
                    zone_id="Zone_upstream",
                    name="Zone_upstream",
                    description="Buses not assigned to an SVR-seeded zone.",
                    buses=remaining,
                    source_bus=source_bus,
                    metadata={"segmentation_mode": "remaining_upstream_or_unknown"},
                ),
            )
        return zones

    def assign_buses_to_zones(self, zones: list[NetworkZone]) -> tuple[dict[str, str], list[str]]:
        """Create bus-to-zone mapping."""

        bus_to_zone: dict[str, str] = {}
        for zone in zones:
            for bus in zone.buses:
                bus_to_zone[bus] = zone.zone_id
        all_buses = {normalize_bus_name(bus.name) for bus in self.network_model.buses if normalize_bus_name(bus.name)}
        unmapped = sorted(all_buses - set(bus_to_zone))
        return bus_to_zone, unmapped

    def run(self) -> ZoneMappingResult:
        """Run segmentation and assignments."""

        print_step("Building graph from NetworkModel...", phase_name="PHASE_05", enabled=self.verbose)
        self.build_graph()
        self.bus_coordinates = load_bus_coordinates(self.config, verbose=self.verbose)
        self._attach_coordinates()

        zones = self.segment_by_svr()
        bus_to_zone, unmapped_buses = self.assign_buses_to_zones(zones)

        pv_to_zone, unmapped_pvs = assign_pvs_to_zones(self.device_mapping_result.pvs if self.device_mapping_result else [], bus_to_zone)
        load_to_zone, unmapped_loads = assign_loads_to_zones(self.device_mapping_result.loads if self.device_mapping_result else [], bus_to_zone)

        for zone in zones:
            zone.pvs = sorted([name for name, zone_id in pv_to_zone.items() if zone_id == zone.zone_id])
            zone.loads = sorted([name for name, zone_id in load_to_zone.items() if zone_id == zone.zone_id])

        result = ZoneMappingResult(
            zones=zones,
            bus_to_zone=bus_to_zone,
            pv_to_zone=pv_to_zone,
            load_to_zone=load_to_zone,
            unmapped_buses=unmapped_buses,
            unmapped_pvs=unmapped_pvs,
            unmapped_loads=unmapped_loads,
        )
        print_key_value("Zones created", len(zones), phase_name="PHASE_05", enabled=self.verbose)
        for zone in zones:
            print_key_value(f"{zone.zone_id} buses", len(zone.buses), phase_name="PHASE_05", enabled=self.verbose)
            print_key_value(f"{zone.zone_id} PVs", len(zone.pvs), phase_name="PHASE_05", enabled=self.verbose)
            print_key_value(f"{zone.zone_id} loads", len(zone.loads), phase_name="PHASE_05", enabled=self.verbose)
        print_key_value("Unmapped buses", len(unmapped_buses), phase_name="PHASE_05", enabled=self.verbose)
        print_key_value("Unmapped PVs", len(unmapped_pvs), phase_name="PHASE_05", enabled=self.verbose)
        print_key_value("Unmapped loads", len(unmapped_loads), phase_name="PHASE_05", enabled=self.verbose)
        return result

    def export_segmentation(self, result: ZoneMappingResult, output_dir: str | Path | None = None) -> Path:
        """Export segmentation JSON/CSV artifacts."""

        if output_dir is None:
            output_dir = Path("outputs") / "runs" / "phase_05_network_segmentation" / "segmentation"
        output_path = ensure_directory(output_dir)

        save_json([asdict(zone) for zone in result.zones], output_path / "zone_mapping.json")
        save_json(result.summary(), output_path / "segmentation_summary.json")
        self._write_mapping_csv(output_path / "bus_zone_mapping.csv", "bus", result.bus_to_zone)
        self._write_mapping_csv(output_path / "pv_zone_mapping.csv", "pv", result.pv_to_zone)
        self._write_mapping_csv(output_path / "load_zone_mapping.csv", "load", result.load_to_zone)
        if self.bus_coordinates:
            self._write_coordinates_csv(output_path / "bus_coordinates.csv", self.bus_coordinates)

        print_key_value("Segmentation exported to", output_path, phase_name="PHASE_05", enabled=self.verbose)
        return output_path

    def _attach_coordinates(self) -> None:
        for bus in self.network_model.buses:
            coord = self.bus_coordinates.get(normalize_bus_name(bus.name) or "")
            if coord:
                bus.x = coord["x"]
                bus.y = coord["y"]

    @staticmethod
    def _add_edge(graph: dict[str, set[str]], bus1: str | None, bus2: str | None) -> None:
        left = normalize_bus_name(bus1)
        right = normalize_bus_name(bus2)
        if not left or not right or left == right:
            return
        graph.setdefault(left, set()).add(right)
        graph.setdefault(right, set()).add(left)

    def _bfs_from_many(self, starts: list[str], blocked: set[str]) -> set[str]:
        visited: set[str] = set()
        queue = list(starts)
        while queue:
            bus = queue.pop(0)
            if bus in visited:
                continue
            visited.add(bus)
            for neighbor in self.graph.get(bus, set()):
                if neighbor not in visited and neighbor not in blocked:
                    queue.append(neighbor)
        return visited

    @staticmethod
    def _write_mapping_csv(path: Path, label: str, mapping: dict[str, str | None]) -> None:
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[label, "zone"])
            writer.writeheader()
            for key, zone in sorted(mapping.items()):
                writer.writerow({label: key, "zone": zone or ""})

    @staticmethod
    def _write_coordinates_csv(path: Path, coordinates: dict[str, dict[str, float]]) -> None:
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["bus", "x", "y"])
            writer.writeheader()
            for bus, coord in sorted(coordinates.items()):
                writer.writerow({"bus": bus, "x": coord["x"], "y": coord["y"]})


def load_bus_coordinates(config: dict[str, Any], verbose: bool = False) -> dict[str, dict[str, float]]:
    """Load optional bus coordinates from CSV with flexible column detection."""

    coord_config = config.get("network_coordinates", {})
    if not coord_config.get("enabled", False):
        return {}

    file_path = coord_config.get("file_path")
    if not file_path:
        print_step("Bus coordinates file: not configured", phase_name="PHASE_05", enabled=verbose)
        return {}

    config_dir = Path(config.get("_config_dir", "."))
    path = resolve_path(file_path, base_dir=config_dir)
    print_key_value("Bus coordinates file", path, phase_name="PHASE_05", enabled=verbose)
    if not path.exists():
        message = f"Bus coordinates file not found: {path}"
        if coord_config.get("required", False):
            raise FileNotFoundError(message)
        print_step(message, phase_name="PHASE_05", enabled=verbose)
        return {}

    rows = _read_coordinate_rows(path)
    if not rows:
        print_step("Bus coordinates file is empty or unreadable; continuing without coordinates.", phase_name="PHASE_05", enabled=verbose)
        return {}

    coordinates: dict[str, dict[str, float]] = {}
    for row in rows:
        bus = normalize_bus_name(row.get("bus"))
        try:
            x = float(row.get("x"))
            y = float(row.get("y"))
        except (TypeError, ValueError):
            continue
        if bus:
            coordinates[bus] = {"x": x, "y": y}

    print_key_value("Bus coordinates loaded", len(coordinates), phase_name="PHASE_05", enabled=verbose)
    if not coordinates:
        print_step("No recognizable bus coordinate columns found; continuing without coordinates.", phase_name="PHASE_05", enabled=verbose)
    return coordinates


def _read_coordinate_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        sample = stream.readline()
        stream.seek(0)
        first_cells = [cell.strip() for cell in sample.split(",")]
        has_header = any(cell.lower() in {"bus", "busname", "x", "y", "coord_x", "coord_y"} for cell in first_cells)
        if has_header:
            reader = csv.DictReader(stream)
            rows = []
            for raw in reader:
                lowered = {str(key).strip().lower(): value for key, value in raw.items()}
                rows.append(
                    {
                        "bus": lowered.get("bus") or lowered.get("busname"),
                        "x": lowered.get("x") or lowered.get("coord_x"),
                        "y": lowered.get("y") or lowered.get("coord_y"),
                    }
                )
            return rows

        reader = csv.reader(stream)
        return [{"bus": row[0], "x": row[1], "y": row[2]} for row in reader if len(row) >= 3]


def run_phase_05_network_segmentation(
    config_path: str | Path = "config/cases/rcso1307.yaml",
    output_dir: str | Path | None = None,
    verbose: bool = True,
) -> ZoneMappingResult:
    """Run PHASE_05 without solve, daily simulation, controls, or optimization."""

    print_phase_header("PHASE_05", "Starting network segmentation...", enabled=verbose)
    loader = CaseLoader(config_path)
    config = load_yaml(loader.config_path)
    config["_config_dir"] = str(loader.config_dir)
    debug_config = config.get("debug", {})
    phase_verbose = bool(verbose and debug_config.get("verbose", True))

    case = loader.load_case()
    print_key_value("Case", case.name, phase_name="PHASE_05", enabled=phase_verbose)
    dss_interface = DSSInterface(case, verbose=phase_verbose, phase_name="PHASE_05")
    dss_interface.compile_case()

    extractor = NetworkExtractor(dss_interface, verbose=False)
    network_model = extractor.extract_all()

    device_mapper = DeviceMapper(network_model, config=config, verbose=False)
    device_mapping_result = device_mapper.map_all()

    segmenter = SVRBasedSegmenter(network_model, device_mapping_result=device_mapping_result, config=config, verbose=phase_verbose)
    result = segmenter.run()
    segmenter.export_segmentation(result, output_dir=output_dir)

    if debug_config.get("print_segmentation_summary", True):
        print_summary("Network segmentation completed.", result.summary(), phase_name="PHASE_05", enabled=phase_verbose)
    return result


def segment_by_svr(network_model: NetworkModel, regulator_map=None):
    """Compatibility wrapper for PHASE_05 segmentation."""

    return SVRBasedSegmenter(network_model, device_mapping_result=regulator_map).run()
