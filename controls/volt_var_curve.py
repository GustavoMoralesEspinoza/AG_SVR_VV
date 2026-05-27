"""Volt-Var curve model placeholder."""

from dataclasses import dataclass


@dataclass
class VoltVarCurve:
    """Minimal Volt-Var descriptor using future optimized parameters."""

    v3: float | None = None
    v4: float | None = None
    q4: float | None = None
