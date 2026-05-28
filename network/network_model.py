"""Data models for the initial OpenDSS network extraction."""

from dataclasses import asdict
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from typing import Any


@dataclass
class BusData:
    """Basic bus data extracted from OpenDSS."""

    name: str
    kv_base: float | None = None
    nodes: list[int] = field(default_factory=list)
    num_nodes: int | None = None
    x: float | None = None
    y: float | None = None


@dataclass
class LineData:
    """Basic line data extracted from OpenDSS."""

    name: str
    bus1: str | None = None
    bus2: str | None = None
    phases: int | None = None
    length: float | None = None
    units: Any = None


@dataclass
class TransformerData:
    """Basic transformer data extracted from OpenDSS."""

    name: str
    buses: list[str] = field(default_factory=list)
    kvs: list[float] = field(default_factory=list)
    kvas: list[float] = field(default_factory=list)
    phases: int | None = None


@dataclass
class RegControlData:
    """Basic RegControl data extracted from OpenDSS."""

    name: str
    transformer: str | None = None
    winding: int | None = None
    vreg: float | None = None
    band: float | None = None
    ptratio: float | None = None
    tap_number: int | float | None = None
    bus: str | None = None


@dataclass
class PVSystemData:
    """Basic PVSystem data extracted from OpenDSS."""

    name: str
    bus1: str | None = None
    phases: int | None = None
    kv: float | None = None
    pmpp: float | None = None
    kva: float | None = None
    pf: float | None = None


@dataclass
class LoadData:
    """Basic load data extracted from OpenDSS."""

    name: str
    bus1: str | None = None
    phases: int | None = None
    kv: float | None = None
    kw: float | None = None
    kvar: float | None = None


@dataclass
class NetworkModel:
    """Container for initial network inventories."""

    buses: list[BusData] = field(default_factory=list)
    lines: list[LineData] = field(default_factory=list)
    transformers: list[TransformerData] = field(default_factory=list)
    regcontrols: list[RegControlData] = field(default_factory=list)
    pvsystems: list[PVSystemData] = field(default_factory=list)
    loads: list[LoadData] = field(default_factory=list)
    source_file: Path | str | None = None
    der_file: Path | str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly representation of the network model."""

        data = asdict(self)
        data["source_file"] = str(self.source_file) if self.source_file is not None else None
        data["der_file"] = str(self.der_file) if self.der_file is not None else None
        return data

    def summary(self) -> dict[str, int]:
        """Return inventory counts for the extracted network."""

        return {
            "number_of_buses": len(self.buses),
            "number_of_lines": len(self.lines),
            "number_of_transformers": len(self.transformers),
            "number_of_regcontrols": len(self.regcontrols),
            "number_of_pvsystems": len(self.pvsystems),
            "number_of_loads": len(self.loads),
        }
