"""Reusable validation helpers for configuration and filesystem inputs."""

from pathlib import Path

from utils.path_utils import resolve_path


def validate_file_exists(path: str | Path, label: str = "file") -> Path:
    """Validate that a file exists and return the resolved path."""

    resolved = resolve_path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"{label} does not exist: {resolved}")
    if not resolved.is_file():
        raise ValueError(f"{label} is not a file: {resolved}")
    return resolved


def validate_dss_file(path: str | Path, label: str = "DSS file") -> Path:
    """Validate that a path points to an existing .dss file."""

    resolved = validate_file_exists(path, label=label)
    if resolved.suffix.lower() != ".dss":
        raise ValueError(f"{label} must have .dss extension: {resolved}")
    return resolved


def validate_directory_exists(path: str | Path, label: str = "directory") -> Path:
    """Validate that a directory exists and return the resolved path."""

    resolved = resolve_path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"{label} does not exist: {resolved}")
    if not resolved.is_dir():
        raise ValueError(f"{label} is not a directory: {resolved}")
    return resolved


def validate_required_keys(data: dict, required_keys: list[str] | tuple[str, ...], context: str = "config") -> None:
    """Validate that all required keys exist in a dictionary."""

    if not isinstance(data, dict):
        raise TypeError(f"{context} must be a dictionary.")

    missing = [key for key in required_keys if key not in data]
    if missing:
        joined = ", ".join(missing)
        raise KeyError(f"Missing required key(s) in {context}: {joined}")
