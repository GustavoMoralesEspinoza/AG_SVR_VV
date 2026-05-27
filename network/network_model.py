"""Network data model placeholders.

Future phases will add buses, branches, transformers, regulators, PV systems,
and connectivity data extracted from OpenDSS.
"""

from dataclasses import dataclass, field


@dataclass
class NetworkModel:
    """Minimal network container for scaffolding validation."""

    buses: list[str] = field(default_factory=list)
    branches: list[str] = field(default_factory=list)
