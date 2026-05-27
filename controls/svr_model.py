"""SVR control model placeholder."""

from dataclasses import dataclass


@dataclass
class SVRControl:
    """Minimal SVR control descriptor."""

    name: str
    enabled: bool = True
