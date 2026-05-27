"""Serialization helpers for YAML and JSON configuration artifacts."""

import json
from pathlib import Path
from typing import Any

from utils.path_utils import resolve_path


def _import_yaml():
    """Import PyYAML with a clear error message when it is unavailable."""

    try:
        import yaml
    except ImportError as exc:
        raise ImportError("PyYAML is required for YAML support. Install it with: pip install pyyaml") from exc
    return yaml


def load_yaml(path: str | Path) -> dict:
    """Load a YAML file and return a dictionary."""

    yaml = _import_yaml()
    resolved = resolve_path(path)
    with resolved.open("r", encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML file must contain a mapping at the root: {resolved}")
    return data


def save_yaml(data: dict, path: str | Path) -> None:
    """Save a dictionary as YAML."""

    yaml = _import_yaml()
    resolved = resolve_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with resolved.open("w", encoding="utf-8") as stream:
        yaml.safe_dump(data, stream, sort_keys=False)


def load_json(path: str | Path) -> dict:
    """Load a JSON file and return a dictionary."""

    resolved = resolve_path(path)
    with resolved.open("r", encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise ValueError(f"JSON file must contain an object at the root: {resolved}")
    return data


def save_json(data: dict, path: str | Path) -> None:
    """Save a dictionary as formatted JSON."""

    resolved = resolve_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with resolved.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")


def to_json_serializable(value: Any):
    """Return a value prepared for future JSON serialization hooks."""

    if isinstance(value, Path):
        return str(value)
    return value
