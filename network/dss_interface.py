"""Minimal OpenDSS command builder for future DSS execution.

PHASE_02 only prepares compile/redirect command strings. It does not execute
OpenDSS commands, solve power flows, or import py_dss_interface at module load.
"""

from __future__ import annotations

from network.case_loader import CaseDefinition


class DSSInterface:
    """Small wrapper around a CaseDefinition for future OpenDSS integration."""

    def __init__(self, case_definition: CaseDefinition):
        self.case_definition = case_definition
        self.engine = None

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
        """Initialize py_dss_interface for future phases without solving.

        This method is deliberately not called automatically.
        """

        try:
            import py_dss_interface
        except ImportError as exc:
            raise ImportError(
                "py_dss_interface is required to initialize the OpenDSS engine. "
                "Install it before using DSSInterface.initialize_engine()."
            ) from exc

        self.engine = py_dss_interface.DSS()
        return self.engine
