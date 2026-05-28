"""Minimal OpenDSS command builder and startup executor.

PHASE_03 may initialize py_dss_interface and execute only startup commands:
compile for the base DSS file and optional redirect for the DER/PV DSS file.
It does not execute solve, daily simulations, optimization, or control changes.
"""

from __future__ import annotations

from network.case_loader import CaseDefinition
from utils.logging_utils import print_step


class DSSInterface:
    """Small wrapper around a CaseDefinition for future OpenDSS integration."""

    def __init__(self, case_definition: CaseDefinition, verbose: bool = False, phase_name: str = "PHASE_03"):
        self.case_definition = case_definition
        self.engine = None
        self.verbose = verbose
        self.phase_name = phase_name
        self._compiled = False

    def build_compile_command(self) -> str:
        """Build the OpenDSS compile command for the base network file."""

        return f'compile "{self.case_definition.base_dss_path}"'

    def build_redirect_command(self) -> str | None:
        """Build the OpenDSS redirect command for the DER/PV file if enabled."""

        if not self.case_definition.redirect_der_file or self.case_definition.der_dss_path is None:
            return None
        return f'redirect "{self.case_definition.der_dss_path}"'

    def get_startup_commands(self) -> list[str]:
        """Return startup commands without executing them."""

        commands = [self.build_compile_command()]
        redirect_command = self.build_redirect_command()
        if redirect_command is not None:
            commands.append(redirect_command)
        return commands

    def initialize_engine(self):
        """Initialize py_dss_interface without solving the circuit."""

        if self.engine is not None:
            return self.engine
        try:
            import py_dss_interface
        except ImportError as exc:
            raise ImportError(
                "py_dss_interface is required to initialize the OpenDSS engine. "
                "Install it before using DSSInterface.initialize_engine()."
            ) from exc

        self.engine = py_dss_interface.DSS()
        print_step("OpenDSS engine initialized.", phase_name=self.phase_name, enabled=self.verbose)
        return self.engine

    def execute_command(self, command: str, log: bool = True):
        """Execute a single OpenDSS text command through py_dss_interface."""

        if self.engine is None:
            self.initialize_engine()

        print_step(f"Executing command: {command}", phase_name=self.phase_name, enabled=self.verbose and log)
        text = getattr(self.engine, "text", None)
        if callable(text):
            return text(command)

        if text is not None and hasattr(text, "command"):
            text.command = command
            return self._get_text_result()

        raise AttributeError("Unable to execute OpenDSS command: engine.text API not recognized.")

    def compile_case(self) -> None:
        """Initialize OpenDSS and execute only compile/redirect startup commands."""

        self.initialize_engine()
        for command in self.get_startup_commands():
            self.execute_command(command)
        self._compiled = True
        print_step("Network compiled successfully.", phase_name=self.phase_name, enabled=self.verbose)

    def query(self, expression: str) -> str:
        """Execute a simple OpenDSS query and return its textual result."""

        result = self.execute_command(f"? {expression}", log=False)
        if result is not None:
            return str(result).strip()
        text_result = self._get_text_result()
        return "" if text_result is None else str(text_result).strip()

    def get_engine(self):
        """Return the initialized py_dss_interface engine or None."""

        return self.engine

    def is_initialized(self) -> bool:
        """Return whether the OpenDSS engine was initialized."""

        return self.engine is not None

    def is_compiled(self) -> bool:
        """Return whether startup commands were executed."""

        return self._compiled

    def _get_text_result(self):
        """Best-effort retrieval of the OpenDSS text result."""

        text = getattr(self.engine, "text", None)
        for attr_name in ("result", "Result"):
            if text is not None and hasattr(text, attr_name):
                attr = getattr(text, attr_name)
                return attr() if callable(attr) else attr
        for attr_name in ("result", "text_result"):
            if hasattr(self.engine, attr_name):
                attr = getattr(self.engine, attr_name)
                return attr() if callable(attr) else attr
        return None
