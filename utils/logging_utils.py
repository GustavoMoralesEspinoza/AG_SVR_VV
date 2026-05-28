"""Small verbose-print helpers for phase-oriented execution traces."""

import logging
from typing import Any


def get_logger(name: str) -> logging.Logger:
    """Return a standard library logger without configuring global handlers."""

    return logging.getLogger(name)


def print_phase_header(phase_name: str, title: str, enabled: bool = True) -> None:
    """Print a compact phase header when verbose output is enabled."""

    if enabled:
        print(f"[{phase_name}] {title}")


def print_step(message: str, phase_name: str = "PHASE_03", enabled: bool = True) -> None:
    """Print one phase step when verbose output is enabled."""

    if enabled:
        print(f"[{phase_name}] {message}")


def print_key_value(key: str, value: Any, phase_name: str = "PHASE_03", enabled: bool = True) -> None:
    """Print a named value when verbose output is enabled."""

    if enabled:
        print(f"[{phase_name}] {key}: {value}")


def print_summary(title: str, data: dict[str, Any], phase_name: str = "PHASE_03", enabled: bool = True) -> None:
    """Print a small key-value summary when verbose output is enabled."""

    if not enabled:
        return
    print(f"[{phase_name}] {title}")
    for key, value in data.items():
        print(f"[{phase_name}]   {key}: {value}")


def print_list(title: str, values: list[Any], phase_name: str = "MAIN", enabled: bool = True) -> None:
    """Print a titled list when verbose output is enabled."""

    if not enabled:
        return
    print(f"[{phase_name}] {title}:")
    for value in values:
        print(f"  {value}")
