"""Initial device mapping for PHASE_04.

This module maps extracted RegControls, PVSystems, and Loads into simple
structures for later segmentation and control-model phases. It does not apply
controls, run optimization, run daily simulations, or segment the network.
"""

from __future__ import annotations

import csv
from dataclasses import asdict
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from statistics import mean
from typing import Any

from network.case_loader import CaseLoader
from network.dss_interface import DSSInterface
from network.network_extractor import NetworkExtractor
from network.network_model import NetworkModel
from utils.logging_utils import print_key_value
from utils.logging_utils import print_list
from utils.logging_utils import print_phase_header
from utils.logging_utils import print_step
from utils.logging_utils import print_summary
from utils.path_utils import ensure_directory
from utils.serialization import load_yaml
from utils.serialization import save_json


def infer_regcontrol_group_name(regcontrol_name: str, phase_suffixes: list[str] | None = None) -> str:
    """Infer a physical regulator group name from a phase-specific RegControl."""

    if not regcontrol_name:
        return regcontrol_name
    suffixes = phase_suffixes or ["a", "b", "c"]
    lowered = regcontrol_name.lower()
    for suffix in suffixes:
        if lowered.endswith(str(suffix).lower()) and len(regcontrol_name) > len(str(suffix)):
            return regcontrol_name[: -len(str(suffix))]
    return regcontrol_name


def normalize_bus_name(bus_name: str | None) -> str | None:
    """Remove phase suffixes from OpenDSS bus names such as bus.1.2.3."""

    if bus_name in (None, ""):
        return None
    parts = str(bus_name).split(".")
    while len(parts) > 1 and parts[-1].isdigit():
        parts.pop()
    return ".".join(parts).lower()


@dataclass
class RegControlGroup:
    """RegControls grouped as one physical regulating device candidate."""

    group_name: str
    phase_regcontrols: list[str] = field(default_factory=list)
    transformers: list[str] = field(default_factory=list)
    buses: list[str] = field(default_factory=list)
    avg_vreg: float | None = None
    tap_numbers: list[float] = field(default_factory=list)
    is_candidate_oltc: bool = False
    is_candidate_svr: bool = True


@dataclass
class MappedControlDevice:
    """Mapped or candidate control device."""

    device_id: str
    device_type: str
    group_name: str | None = None
    regcontrol_names: list[str] = field(default_factory=list)
    transformer_names: list[str] = field(default_factory=list)
    buses: list[str] = field(default_factory=list)
    base_vreg: float | None = None
    tap_numbers: list[float] = field(default_factory=list)
    source: str = "auto_candidate"
    notes: str = ""


@dataclass
class ControlDeviceMap:
    """Control-device mapping container."""

    oltc: MappedControlDevice | None = None
    svrs: list[MappedControlDevice] = field(default_factory=list)
    regcontrol_groups: list[RegControlGroup] = field(default_factory=list)
    unmapped_regcontrols: list[str] = field(default_factory=list)


@dataclass
class PVMapping:
    """PVSystem to bus mapping."""

    name: str
    bus: str | None = None
    zone: str | None = None
    phases: int | None = None
    kv: float | None = None
    pmpp: float | None = None
    kva: float | None = None


@dataclass
class LoadMapping:
    """Load to bus mapping."""

    name: str
    bus: str | None = None
    phases: int | None = None
    kv: float | None = None
    kw: float | None = None
    kvar: float | None = None


@dataclass
class DeviceMappingResult:
    """Result of PHASE_04 device mapping."""

    control_devices: ControlDeviceMap
    pvs: list[PVMapping] = field(default_factory=list)
    loads: list[LoadMapping] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        """Return mapping counts."""

        return {
            "number_of_regcontrol_groups": len(self.control_devices.regcontrol_groups),
            "number_of_oltc_confirmed": 1 if self.control_devices.oltc else 0,
            "number_of_svr_candidates": len(self.control_devices.svrs),
            "number_of_unmapped_regcontrols": len(self.control_devices.unmapped_regcontrols),
            "number_of_pvs_mapped": len(self.pvs),
            "number_of_loads_mapped": len(self.loads),
        }

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-friendly mapping data."""

        return asdict(self)


class DeviceMapper:
    """Map extracted network devices into AG-relevant inventories."""

    def __init__(self, network_model: NetworkModel, config: dict[str, Any] | None = None, verbose: bool = False):
        self.network_model = network_model
        self.config = config or {}
        self.verbose = verbose
        self.phase_suffixes = self.config.get("device_mapping", {}).get("phase_suffixes", ["a", "b", "c"])
        self._groups: list[RegControlGroup] | None = None

    def group_regcontrols(self) -> list[RegControlGroup]:
        """Group phase RegControls by inferred physical device name."""

        grouped: dict[str, list[Any]] = {}
        for regcontrol in self.network_model.regcontrols:
            group_name = infer_regcontrol_group_name(regcontrol.name, self.phase_suffixes)
            grouped.setdefault(group_name, []).append(regcontrol)

        groups: list[RegControlGroup] = []
        for group_name, regcontrols in grouped.items():
            vregs = [reg.vreg for reg in regcontrols if reg.vreg is not None]
            taps = [reg.tap_number for reg in regcontrols if reg.tap_number is not None]
            transformers = sorted({reg.transformer for reg in regcontrols if reg.transformer})
            buses = sorted({normalize_bus_name(reg.bus) for reg in regcontrols if normalize_bus_name(reg.bus)})
            groups.append(
                RegControlGroup(
                    group_name=group_name,
                    phase_regcontrols=[reg.name for reg in regcontrols],
                    transformers=transformers,
                    buses=buses,
                    avg_vreg=mean(vregs) if vregs else None,
                    tap_numbers=[float(tap) for tap in taps],
                    is_candidate_oltc=False,
                    is_candidate_svr=True,
                )
            )

        self._groups = groups
        print_key_value("RegControl groups detected", len(groups), phase_name="PHASE_04", enabled=self.verbose)
        for group in groups:
            print_step(f"Group: {group.group_name}", phase_name="PHASE_04", enabled=self.verbose)
            print_list("RegControls", group.phase_regcontrols, phase_name="PHASE_04", enabled=self.verbose)
            print_list("Transformers", group.transformers, phase_name="PHASE_04", enabled=self.verbose)
            print_key_value("Avg Vreg", group.avg_vreg, phase_name="PHASE_04", enabled=self.verbose)
        return groups

    def map_oltc(self) -> tuple[MappedControlDevice | None, list[MappedControlDevice]]:
        """Map a manually configured OLTC or return unconfirmed candidates."""

        groups = self._require_groups()
        oltc_config = self.config.get("controls", {}).get("oltc", {})
        manual_values = [
            oltc_config.get("regcontrol_name"),
            oltc_config.get("name"),
            oltc_config.get("transformer_name"),
        ]
        manual_values = [str(value).lower() for value in manual_values if value]

        if manual_values:
            print_key_value("OLTC manual mapping", manual_values, phase_name="PHASE_04", enabled=self.verbose)
            for group in groups:
                haystack = [group.group_name, *group.phase_regcontrols, *group.transformers]
                if any(str(item).lower() in manual_values for item in haystack):
                    return self._device_from_group(group, "OLTC", "manual", "confirmed_from_config"), []
            return None, [self._device_from_group(group, "OLTC", "auto_candidate", "manual config did not match") for group in groups]

        print_key_value("OLTC manual mapping", "not provided", phase_name="PHASE_04", enabled=self.verbose)
        candidates = [self._device_from_group(group, "OLTC", "auto_candidate", "not_confirmed") for group in groups]
        print_list("OLTC candidates", [candidate.device_id for candidate in candidates], phase_name="PHASE_04", enabled=self.verbose)
        return None, candidates

    def map_svrs(self, oltc: MappedControlDevice | None = None) -> list[MappedControlDevice]:
        """Map manually configured SVRs or return RegControl groups as candidates."""

        groups = self._require_groups()
        svr_config = self.config.get("controls", {}).get("svrs", {})
        manual_names = [*svr_config.get("regcontrol_names", []), *svr_config.get("names", [])]
        manual_names = [str(name).lower() for name in manual_names if name]
        assigned_oltc_group = oltc.group_name if oltc else None

        if manual_names:
            print_key_value("SVR manual mapping", manual_names, phase_name="PHASE_04", enabled=self.verbose)
            svrs = []
            for group in groups:
                haystack = [group.group_name, *group.phase_regcontrols, *group.transformers]
                if any(str(item).lower() in manual_names for item in haystack):
                    svrs.append(self._device_from_group(group, "SVR", "manual", "confirmed_from_config"))
            print_list("SVR candidates", [svr.device_id for svr in svrs], phase_name="PHASE_04", enabled=self.verbose)
            return svrs

        print_key_value("SVR manual mapping", "not provided", phase_name="PHASE_04", enabled=self.verbose)
        svrs = [
            self._device_from_group(group, "SVR", "auto_candidate", "not_confirmed")
            for group in groups
            if group.group_name != assigned_oltc_group
        ]
        print_list("SVR candidates", [svr.device_id for svr in svrs], phase_name="PHASE_04", enabled=self.verbose)
        return svrs

    def map_pvs(self) -> list[PVMapping]:
        """Map PVSystems to normalized bus names."""

        mappings = [
            PVMapping(
                name=pv.name,
                bus=normalize_bus_name(pv.bus1),
                zone=None,
                phases=pv.phases,
                kv=pv.kv,
                pmpp=pv.pmpp,
                kva=pv.kva,
            )
            for pv in self.network_model.pvsystems
        ]
        print_key_value("PVSystems mapped", len(mappings), phase_name="PHASE_04", enabled=self.verbose)
        return mappings

    def map_loads(self) -> list[LoadMapping]:
        """Map Loads to normalized bus names."""

        mappings = [
            LoadMapping(
                name=load.name,
                bus=normalize_bus_name(load.bus1),
                phases=load.phases,
                kv=load.kv,
                kw=load.kw,
                kvar=load.kvar,
            )
            for load in self.network_model.loads
        ]
        print_key_value("Loads mapped", len(mappings), phase_name="PHASE_04", enabled=self.verbose)
        return mappings

    def map_all(self) -> DeviceMappingResult:
        """Run all PHASE_04 mappings."""

        groups = self.group_regcontrols()
        oltc, _oltc_candidates = self.map_oltc()
        svrs = self.map_svrs(oltc=oltc)
        pvs = self.map_pvs()
        loads = self.map_loads()

        assigned = set()
        if oltc:
            assigned.update(oltc.regcontrol_names)
        for svr in svrs:
            assigned.update(svr.regcontrol_names)
        unmapped = [reg.name for reg in self.network_model.regcontrols if reg.name not in assigned]

        result = DeviceMappingResult(
            control_devices=ControlDeviceMap(
                oltc=oltc,
                svrs=svrs,
                regcontrol_groups=groups,
                unmapped_regcontrols=unmapped,
            ),
            pvs=pvs,
            loads=loads,
        )
        print_summary("Device mapping summary", result.summary(), phase_name="PHASE_04", enabled=self.verbose)
        return result

    def export_mapping(self, mapping_result: DeviceMappingResult, output_dir: str | Path | None = None) -> Path:
        """Export mapping JSON/CSV artifacts."""

        if output_dir is None:
            output_dir = Path("outputs") / "runs" / "phase_04_device_mapping" / "device_mapping"
        output_path = ensure_directory(output_dir)

        save_json([asdict(group) for group in mapping_result.control_devices.regcontrol_groups], output_path / "regcontrol_groups.json")
        save_json(asdict(mapping_result.control_devices), output_path / "control_devices.json")
        save_json(mapping_result.summary(), output_path / "device_mapping_summary.json")
        self._write_table(output_path / "pv_mapping.csv", mapping_result.pvs)
        self._write_table(output_path / "load_mapping.csv", mapping_result.loads)

        print_key_value("Mapping exported to", output_path, phase_name="PHASE_04", enabled=self.verbose)
        return output_path

    def _require_groups(self) -> list[RegControlGroup]:
        return self._groups if self._groups is not None else self.group_regcontrols()

    @staticmethod
    def _device_from_group(group: RegControlGroup, device_type: str, source: str, notes: str) -> MappedControlDevice:
        return MappedControlDevice(
            device_id=f"{device_type.lower()}_{group.group_name}",
            device_type=device_type,
            group_name=group.group_name,
            regcontrol_names=group.phase_regcontrols,
            transformer_names=group.transformers,
            buses=group.buses,
            base_vreg=group.avg_vreg,
            tap_numbers=group.tap_numbers,
            source=source,
            notes=notes,
        )

    @staticmethod
    def _write_table(path: Path, rows: list[Any]) -> None:
        records = [asdict(row) for row in rows]
        try:
            import pandas as pd

            pd.DataFrame(records).to_csv(path, index=False)
            return
        except ImportError:
            pass

        fieldnames = list(records[0].keys()) if records else []
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames)
            if fieldnames:
                writer.writeheader()
                writer.writerows(records)


def map_devices(network_model: NetworkModel, config: dict[str, Any] | None = None, verbose: bool = False) -> DeviceMappingResult:
    """Map devices from an extracted NetworkModel."""

    return DeviceMapper(network_model, config=config, verbose=verbose).map_all()


def run_phase_04_device_mapping(
    config_path: str | Path = "config/cases/rcso1307.yaml",
    output_dir: str | Path | None = None,
    verbose: bool = True,
) -> DeviceMappingResult:
    """Run PHASE_04 without solve, daily simulation, controls, or optimization."""

    print_phase_header("PHASE_04", "Starting device mapping...", enabled=verbose)
    loader = CaseLoader(config_path)
    config = load_yaml(loader.config_path)
    debug_config = config.get("debug", {})
    phase_verbose = bool(verbose and debug_config.get("verbose", True))

    case = loader.load_case()
    dss_interface = DSSInterface(case, verbose=phase_verbose, phase_name="PHASE_04")
    dss_interface.compile_case()

    extractor = NetworkExtractor(dss_interface, verbose=False)
    network_model = extractor.extract_all()

    mapper = DeviceMapper(network_model, config=config, verbose=phase_verbose)
    mapping_result = mapper.map_all()
    mapper.export_mapping(mapping_result, output_dir=output_dir)

    if debug_config.get("print_device_mapping_summary", True):
        print_summary("Device mapping completed.", mapping_result.summary(), phase_name="PHASE_04", enabled=phase_verbose)
    return mapping_result
