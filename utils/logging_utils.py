"""Logging utility placeholders."""

import logging


def get_logger(name: str) -> logging.Logger:
    """Return a standard library logger without configuring global handlers."""

    return logging.getLogger(name)
