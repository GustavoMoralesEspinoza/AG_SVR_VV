"""Path utilities for configuration and output handling.

These helpers are intentionally independent from OpenDSS so they can be used
during early validation phases and by later modules.
"""

from pathlib import Path


def get_project_root() -> Path:
    """Return the project root inferred from this utility module location."""

    return Path(__file__).resolve().parents[1]


def resolve_path(path_like: str | Path, base_dir: str | Path | None = None) -> Path:
    """Resolve a filesystem path using an optional base directory."""

    path = Path(path_like).expanduser()
    if not path.is_absolute():
        base = Path(base_dir).expanduser() if base_dir is not None else get_project_root()
        path = base / path
    return path.resolve()


def ensure_directory(path_like: str | Path) -> Path:
    """Create a directory if needed and return its resolved path."""

    path = resolve_path(path_like)
    path.mkdir(parents=True, exist_ok=True)
    return path


def make_relative_if_possible(path: str | Path, start: str | Path | None = None) -> str:
    """Return a relative path string when possible; otherwise return absolute."""

    resolved_path = resolve_path(path)
    resolved_start = resolve_path(start) if start is not None else get_project_root()
    try:
        return str(resolved_path.relative_to(resolved_start))
    except ValueError:
        return str(resolved_path)


def resolve_project_path(relative_path: str | Path) -> Path:
    """Resolve a path relative to the project root.

    Kept for compatibility with the PHASE_01 scaffold.
    """

    return resolve_path(relative_path, base_dir=get_project_root())
