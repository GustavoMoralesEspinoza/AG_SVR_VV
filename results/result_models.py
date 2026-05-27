"""Result data model placeholders."""

from dataclasses import dataclass


@dataclass
class RunResult:
    """Minimal run result descriptor."""

    run_id: str
