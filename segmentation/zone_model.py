"""Zone model placeholder for network segmentation."""

from dataclasses import dataclass, field


@dataclass
class NetworkZone:
    """Minimal representation of a future network zone."""

    name: str
    buses: list[str] = field(default_factory=list)
