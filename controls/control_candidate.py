"""Decoded control candidate placeholder."""

from dataclasses import dataclass, field


@dataclass
class ControlCandidate:
    """Container for future OLTC, SVR, and zone Volt-Var decisions."""

    oltc: object | None = None
    svrs: list[object] = field(default_factory=list)
    zone_curves: dict[str, object] = field(default_factory=dict)
