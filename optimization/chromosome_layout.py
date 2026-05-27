"""Chromosome layout placeholder for OLTC, SVRs, and zone Volt-Var genes."""

from dataclasses import dataclass, field


@dataclass
class ChromosomeLayout:
    """Minimal layout container for future gene specifications."""

    genes: list[str] = field(default_factory=list)
