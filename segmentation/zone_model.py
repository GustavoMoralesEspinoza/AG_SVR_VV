"""Zone data models for network segmentation."""

from dataclasses import asdict
from dataclasses import dataclass
from dataclasses import field
from typing import Any


@dataclass
class NetworkZone:
    """Representation of a network segment or operating zone."""

    zone_id: str
    name: str
    description: str = ""
    upstream_device: str | None = None
    downstream_devices: list[str] = field(default_factory=list)
    buses: list[str] = field(default_factory=list)
    pvs: list[str] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)
    regcontrols: list[str] = field(default_factory=list)
    source_bus: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ZoneMappingResult:
    """Result of assigning buses, PVSystems, and loads to zones."""

    zones: list[NetworkZone] = field(default_factory=list)
    bus_to_zone: dict[str, str] = field(default_factory=dict)
    pv_to_zone: dict[str, str | None] = field(default_factory=dict)
    load_to_zone: dict[str, str | None] = field(default_factory=dict)
    unmapped_buses: list[str] = field(default_factory=list)
    unmapped_pvs: list[str] = field(default_factory=list)
    unmapped_loads: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        """Return segmentation counts."""

        return {
            "number_of_zones": len(self.zones),
            "buses_mapped": len(self.bus_to_zone),
            "pvs_mapped": len([zone for zone in self.pv_to_zone.values() if zone]),
            "loads_mapped": len([zone for zone in self.load_to_zone.values() if zone]),
            "unmapped_buses": len(self.unmapped_buses),
            "unmapped_pvs": len(self.unmapped_pvs),
            "unmapped_loads": len(self.unmapped_loads),
        }

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-friendly segmentation data."""

        return asdict(self)
