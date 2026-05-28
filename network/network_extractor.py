"""Initial OpenDSS network extraction for PHASE_03.

This module compiles a configured case through DSSInterface and extracts basic
inventories. It does not run daily simulations, solve loops, optimization,
segmentation, fitness, or control changes.
"""

from __future__ import annotations

import csv
from dataclasses import asdict
from pathlib import Path
from typing import Any

from network.case_loader import CaseLoader
from network.dss_interface import DSSInterface
from network.network_model import BusData
from network.network_model import LineData
from network.network_model import LoadData
from network.network_model import NetworkModel
from network.network_model import PVSystemData
from network.network_model import RegControlData
from network.network_model import TransformerData
from utils.logging_utils import print_key_value
from utils.logging_utils import print_phase_header
from utils.logging_utils import print_step
from utils.logging_utils import print_summary
from utils.path_utils import ensure_directory
from utils.path_utils import resolve_path
from utils.serialization import save_json


class NetworkExtractor:
    """Extract basic network inventories from an initialized DSSInterface."""

    def __init__(self, dss_interface: DSSInterface, verbose: bool = False):
        self.dss_interface = dss_interface
        self.verbose = verbose

    @property
    def dss(self):
        """Return the initialized py_dss_interface engine."""

        engine = self.dss_interface.get_engine()
        if engine is None:
            raise RuntimeError("OpenDSS engine is not initialized. Call compile_case() before extraction.")
        return engine

    def extract_buses(self) -> list[BusData]:
        """Extract bus names, base kV, and nodes."""

        buses: list[BusData] = []
        circuit = getattr(self.dss, "circuit", None)
        bus_names = self._safe_get(circuit, ("buses_names", "all_bus_names"), default=[]) or []

        for bus_name in bus_names:
            self._set_active_bus(bus_name)
            active_bus = getattr(self.dss, "bus", None)
            nodes = self._safe_get(active_bus, ("nodes",), default=[]) or []
            buses.append(
                BusData(
                    name=str(bus_name),
                    kv_base=self._as_float(self._safe_get(active_bus, ("kv_base", "kvbase"), default=None)),
                    nodes=self._as_int_list(nodes),
                    num_nodes=self._as_int(self._safe_get(active_bus, ("num_nodes", "n_nodes"), default=None))
                    or len(nodes),
                )
            )
        print_key_value("Extracted buses", len(buses), enabled=self.verbose)
        return buses

    def extract_lines(self) -> list[LineData]:
        """Extract line inventory."""

        lines: list[LineData] = []
        collection = getattr(self.dss, "lines", None)
        for name in self._iterate_collection(collection):
            lines.append(
                LineData(
                    name=str(name),
                    bus1=self._as_str(self._safe_get(collection, ("bus1",), default=None)),
                    bus2=self._as_str(self._safe_get(collection, ("bus2",), default=None)),
                    phases=self._as_int(self._safe_get(collection, ("phases", "num_phases"), default=None)),
                    length=self._as_float(self._safe_get(collection, ("length",), default=None)),
                    units=self._safe_get(collection, ("units",), default=None),
                )
            )
        print_key_value("Extracted lines", len(lines), enabled=self.verbose)
        return lines

    def extract_transformers(self) -> list[TransformerData]:
        """Extract transformer inventory."""

        transformers: list[TransformerData] = []
        collection = getattr(self.dss, "transformers", None)
        for name in self._iterate_collection(collection):
            transformers.append(
                TransformerData(
                    name=str(name),
                    buses=self._as_str_list(self._safe_get(collection, ("buses",), default=[])),
                    kvs=self._as_float_list(self._safe_get(collection, ("kvs",), default=[])),
                    kvas=self._as_float_list(self._safe_get(collection, ("kvas",), default=[])),
                    phases=self._as_int(self._safe_get(collection, ("phases", "num_phases"), default=None)),
                )
            )
        print_key_value("Extracted transformers", len(transformers), enabled=self.verbose)
        return transformers

    def extract_regcontrols(self) -> list[RegControlData]:
        """Extract RegControl inventory."""

        regcontrols: list[RegControlData] = []
        collection = getattr(self.dss, "regcontrols", None)
        for name in self._iterate_collection(collection):
            regcontrols.append(
                RegControlData(
                    name=str(name),
                    transformer=self._as_str(self._safe_get(collection, ("transformer",), default=None)),
                    winding=self._as_int(self._safe_get(collection, ("winding",), default=None)),
                    vreg=self._as_float(self._safe_get(collection, ("forward_vreg", "vreg"), default=None)),
                    band=self._as_float(self._safe_get(collection, ("band",), default=None)),
                    ptratio=self._as_float(self._safe_get(collection, ("ptratio",), default=None)),
                    tap_number=self._as_float(self._safe_get(collection, ("tap_number", "tapnum"), default=None)),
                    bus=self._as_str(self._safe_get(collection, ("bus",), default=None)),
                )
            )
        print_key_value("Extracted RegControls", len(regcontrols), enabled=self.verbose)
        return regcontrols

    def extract_pvsystems(self) -> list[PVSystemData]:
        """Extract PVSystem inventory with direct properties and DSS queries."""

        pvsystems: list[PVSystemData] = []
        collection = getattr(self.dss, "pvsystems", None)
        for name in self._iterate_collection(collection):
            name_str = str(name)
            pvsystems.append(
                PVSystemData(
                    name=name_str,
                    bus1=self._query_or_property(collection, name_str, "PVSystem", "bus1", ("bus1",)),
                    phases=self._as_int(self._query_or_property(collection, name_str, "PVSystem", "phases", ("phases",))),
                    kv=self._as_float(self._query_or_property(collection, name_str, "PVSystem", "kV", ("kv",))),
                    pmpp=self._as_float(self._query_or_property(collection, name_str, "PVSystem", "Pmpp", ("pmpp",))),
                    kva=self._as_float(self._query_or_property(collection, name_str, "PVSystem", "kVA", ("kva",))),
                    pf=self._as_float(self._query_or_property(collection, name_str, "PVSystem", "pf", ("pf",))),
                )
            )
        print_key_value("Extracted PVSystems", len(pvsystems), enabled=self.verbose)
        return pvsystems

    def extract_loads(self) -> list[LoadData]:
        """Extract load inventory."""

        loads: list[LoadData] = []
        collection = getattr(self.dss, "loads", None)
        for name in self._iterate_collection(collection):
            loads.append(
                LoadData(
                    name=str(name),
                    bus1=self._as_str(self._safe_get(collection, ("bus1",), default=None)),
                    phases=self._as_int(self._safe_get(collection, ("phases",), default=None)),
                    kv=self._as_float(self._safe_get(collection, ("kv",), default=None)),
                    kw=self._as_float(self._safe_get(collection, ("kw",), default=None)),
                    kvar=self._as_float(self._safe_get(collection, ("kvar",), default=None)),
                )
            )
        print_key_value("Extracted Loads", len(loads), enabled=self.verbose)
        return loads

    def extract_all(self) -> NetworkModel:
        """Extract all supported inventories into a NetworkModel."""

        case = self.dss_interface.case_definition
        model = NetworkModel(
            buses=self.extract_buses(),
            lines=self.extract_lines(),
            transformers=self.extract_transformers(),
            regcontrols=self.extract_regcontrols(),
            pvsystems=self.extract_pvsystems(),
            loads=self.extract_loads(),
            source_file=case.base_dss_path,
            der_file=case.der_dss_path,
        )
        print_summary("Extraction summary", model.summary(), enabled=self.verbose)
        return model

    def export_initial_data(self, network_model: NetworkModel, output_dir: str | Path | None = None) -> Path:
        """Export initial inventories as CSV files plus a JSON summary."""

        if output_dir is None:
            output_dir = Path("outputs") / "runs" / "phase_03_network_extraction" / "initial_data"
        output_path = ensure_directory(output_dir)

        self._write_table(output_path / "buses.csv", network_model.buses)
        self._write_table(output_path / "lines.csv", network_model.lines)
        self._write_table(output_path / "transformers.csv", network_model.transformers)
        self._write_table(output_path / "regcontrols.csv", network_model.regcontrols)
        self._write_table(output_path / "pvsystems.csv", network_model.pvsystems)
        self._write_table(output_path / "loads.csv", network_model.loads)
        save_json(network_model.summary(), output_path / "network_summary.json")

        print_key_value("Initial data exported to", output_path, enabled=self.verbose)
        return output_path

    def _iterate_collection(self, collection) -> list[str]:
        """Iterate an OpenDSS collection using common py_dss_interface patterns."""

        if collection is None:
            return []

        names = self._safe_get(collection, ("all_names", "names"), default=None)
        if names:
            collected = []
            for name in names:
                self._set_collection_name(collection, name)
                collected.append(str(name))
            return collected

        count = self._as_int(self._safe_get(collection, ("count",), default=0)) or 0
        if count <= 0 or not hasattr(collection, "first"):
            return []

        collected = []
        index = self._call(collection.first)
        while index:
            name = self._safe_get(collection, ("name",), default=None)
            if name is not None:
                collected.append(str(name))
            if not hasattr(collection, "next"):
                break
            index = self._call(collection.next)
        return collected

    def _set_active_bus(self, bus_name: str) -> None:
        circuit = getattr(self.dss, "circuit", None)
        if circuit is None:
            return
        setter = getattr(circuit, "set_active_bus", None)
        if callable(setter):
            setter(bus_name)
            return
        if hasattr(circuit, "active_bus"):
            try:
                circuit.active_bus = bus_name
            except Exception:
                return

    def _set_collection_name(self, collection, name: str) -> None:
        if hasattr(collection, "name"):
            try:
                setattr(collection, "name", name)
            except Exception:
                pass

    def _query_or_property(self, collection, name: str, element_type: str, property_name: str, attr_names: tuple[str, ...]):
        value = self._safe_get(collection, attr_names, default=None)
        if value not in (None, ""):
            return value
        try:
            return self.dss_interface.query(f"{element_type}.{name}.{property_name}")
        except Exception:
            return None

    def _safe_get(self, obj, attr_names: tuple[str, ...], default=None):
        if obj is None:
            return default
        for attr_name in attr_names:
            if not hasattr(obj, attr_name):
                continue
            try:
                value = getattr(obj, attr_name)
                return value() if callable(value) else value
            except Exception:
                continue
        return default

    def _call(self, func):
        try:
            return func()
        except Exception:
            return None

    def _write_table(self, path: Path, rows: list[Any]) -> None:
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

    @staticmethod
    def _as_int(value) -> int | None:
        try:
            if value in (None, ""):
                return None
            return int(float(value))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _as_float(value) -> float | None:
        try:
            if value in (None, ""):
                return None
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _as_str(value) -> str | None:
        if value in (None, ""):
            return None
        return str(value)

    @classmethod
    def _as_int_list(cls, value) -> list[int]:
        if value in (None, ""):
            return []
        if not isinstance(value, (list, tuple)):
            value = [value]
        return [item for item in (cls._as_int(entry) for entry in value) if item is not None]

    @classmethod
    def _as_float_list(cls, value) -> list[float]:
        if value in (None, ""):
            return []
        if not isinstance(value, (list, tuple)):
            value = [value]
        return [item for item in (cls._as_float(entry) for entry in value) if item is not None]

    @staticmethod
    def _as_str_list(value) -> list[str]:
        if value in (None, ""):
            return []
        if not isinstance(value, (list, tuple)):
            value = [value]
        return [str(entry) for entry in value]


def extract_network(dss_interface: DSSInterface, verbose: bool = False) -> NetworkModel:
    """Extract a NetworkModel from a compiled DSSInterface."""

    return NetworkExtractor(dss_interface, verbose=verbose).extract_all()


def run_phase_03_extraction(
    config_path: str | Path = "config/default_config.yaml",
    output_dir: str | Path | None = None,
    verbose: bool = True,
) -> NetworkModel:
    """Run PHASE_03 end-to-end without solve, daily simulation, or optimization."""

    print_phase_header("PHASE_03", "Starting network extraction...", enabled=verbose)
    print_key_value("Config file", resolve_path(config_path), enabled=verbose)

    loader = CaseLoader(config_path)
    config = loader.load_config()
    debug_config = config.get("debug", {})
    phase_verbose = bool(verbose and debug_config.get("verbose", True))

    case = loader.load_case()
    print_key_value("Case name", case.name, enabled=phase_verbose)
    print_key_value("Base DSS", case.base_dss_path, enabled=phase_verbose)
    print_key_value("DER/PV DSS", case.der_dss_path, enabled=phase_verbose)

    dss_interface = DSSInterface(case, verbose=phase_verbose)
    if debug_config.get("print_startup_commands", True):
        print_step("Startup commands:", enabled=phase_verbose)
        for command in dss_interface.get_startup_commands():
            print(f"  {command}")

    dss_interface.compile_case()

    extractor = NetworkExtractor(dss_interface, verbose=phase_verbose)
    model = extractor.extract_all()
    extractor.export_initial_data(model, output_dir=output_dir)

    if debug_config.get("print_extraction_summary", True):
        print_summary("Network extraction completed.", model.summary(), enabled=phase_verbose)

    return model


if __name__ == "__main__":
    print("PHASE_03 network extraction is available through run_phase_03_extraction(config_path=...).")
    print("Provide a YAML config with real DSS paths before running extraction.")
