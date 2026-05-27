"""OLTC control model placeholder."""

from dataclasses import dataclass


@dataclass
class OLTCControl:
    """Minimal OLTC control descriptor."""

    name: str
    enabled: bool = True
