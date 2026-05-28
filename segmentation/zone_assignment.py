"""Helpers for assigning mapped PVSystems and Loads to network zones."""

from network.device_mapper import LoadMapping
from network.device_mapper import PVMapping
from network.device_mapper import normalize_bus_name


def assign_pvs_to_zones(pv_mapping: list[PVMapping], bus_to_zone: dict[str, str]) -> tuple[dict[str, str | None], list[str]]:
    """Assign PV mappings to zones using normalized bus names."""

    pv_to_zone: dict[str, str | None] = {}
    unmapped: list[str] = []
    for pv in pv_mapping:
        zone_id = bus_to_zone.get(normalize_bus_name(pv.bus))
        pv_to_zone[pv.name] = zone_id
        if zone_id is None:
            unmapped.append(pv.name)
    return pv_to_zone, unmapped


def assign_loads_to_zones(load_mapping: list[LoadMapping], bus_to_zone: dict[str, str]) -> tuple[dict[str, str | None], list[str]]:
    """Assign load mappings to zones using normalized bus names."""

    load_to_zone: dict[str, str | None] = {}
    unmapped: list[str] = []
    for load in load_mapping:
        zone_id = bus_to_zone.get(normalize_bus_name(load.bus))
        load_to_zone[load.name] = zone_id
        if zone_id is None:
            unmapped.append(load.name)
    return load_to_zone, unmapped
