"""Case loading and validation for DSS base and DER/PV case definitions.

PHASE_02 is limited to reading YAML configuration, validating DSS paths, and
preparing a typed case definition. It does not execute OpenDSS, solve power
flows, run daily simulations, or start the genetic algorithm.
"""

from __future__ import annotations

from dataclasses import asdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from utils.path_utils import make_relative_if_possible
from utils.path_utils import resolve_path
from utils.serialization import load_yaml
from utils.validation import validate_dss_file
from utils.validation import validate_required_keys


@dataclass(frozen=True)
class CaseDefinition:
    """Validated case descriptor for future OpenDSS-based workflows."""

    name: str
    base_dss_path: Path
    der_dss_path: Path | None
    frequency_hz: int | float
    simulation_mode: str
    simulation_hours: int | float
    opendss_interface: str
    controlmode: str
    compile_on_load: bool
    redirect_der_file: bool
    voltage_vmin: float
    voltage_vmax: float
    run_root: Path

    @property
    def has_der_file(self) -> bool:
        """Return whether an external DER/PV DSS file is configured."""

        return self.der_dss_path is not None

    def to_dict(self) -> dict[str, Any]:
        """Export the case definition using JSON/YAML-friendly values."""

        data = asdict(self)
        data["base_dss_path"] = make_relative_if_possible(self.base_dss_path)
        data["der_dss_path"] = make_relative_if_possible(self.der_dss_path) if self.der_dss_path else None
        data["run_root"] = make_relative_if_possible(self.run_root)
        data["has_der_file"] = self.has_der_file
        return data


class CaseLoader:
    """Load and validate a modular GA case definition from YAML."""

    def __init__(self, config_path: str | Path):
        self.config_path = resolve_path(config_path)
        self.config_dir = self.config_path.parent
        self._config: dict[str, Any] | None = None

    def load_config(self) -> dict[str, Any]:
        """Read the YAML configuration and validate required top-level keys."""

        config = load_yaml(self.config_path)
        validate_required_keys(
            config,
            ("case", "opendss", "voltage_limits", "controls", "segmentation", "outputs"),
            context=f"configuration file {self.config_path}",
        )
        self._config = config
        return config

    def build_case_definition(self) -> CaseDefinition:
        """Build a CaseDefinition from the loaded YAML configuration."""

        config = self._config if self._config is not None else self.load_config()

        case_config = config["case"]
        opendss_config = config["opendss"]
        voltage_config = config["voltage_limits"]
        outputs_config = config["outputs"]

        validate_required_keys(
            case_config,
            ("name", "base_dss_path", "der_dss_path", "frequency_hz", "simulation_mode", "simulation_hours"),
            context="case",
        )
        validate_required_keys(
            opendss_config,
            ("interface", "controlmode", "compile_on_load", "redirect_der_file"),
            context="opendss",
        )
        validate_required_keys(voltage_config, ("vmin", "vmax"), context="voltage_limits")
        validate_required_keys(outputs_config, ("run_root",), context="outputs")

        base_dss_path = self._resolve_optional_path(case_config["base_dss_path"], required=True, key="case.base_dss_path")
        der_dss_path = self._resolve_optional_path(case_config["der_dss_path"], required=False, key="case.der_dss_path")
        run_root = resolve_path(outputs_config["run_root"])

        case_definition = CaseDefinition(
            name=str(case_config["name"]),
            base_dss_path=base_dss_path,
            der_dss_path=der_dss_path,
            frequency_hz=case_config["frequency_hz"],
            simulation_mode=str(case_config["simulation_mode"]),
            simulation_hours=case_config["simulation_hours"],
            opendss_interface=str(opendss_config["interface"]),
            controlmode=str(opendss_config["controlmode"]),
            compile_on_load=bool(opendss_config["compile_on_load"]),
            redirect_der_file=bool(opendss_config["redirect_der_file"]),
            voltage_vmin=float(voltage_config["vmin"]),
            voltage_vmax=float(voltage_config["vmax"]),
            run_root=run_root,
        )
        return case_definition

    def validate_case_files(self, case_definition: CaseDefinition) -> None:
        """Validate configured DSS files without compiling or solving them."""

        validate_dss_file(case_definition.base_dss_path, label="case.base_dss_path")

        if case_definition.redirect_der_file and case_definition.der_dss_path is not None:
            validate_dss_file(case_definition.der_dss_path, label="case.der_dss_path")

    def load_case(self) -> CaseDefinition:
        """Load, build, and validate a case definition."""

        case_definition = self.build_case_definition()
        self.validate_case_files(case_definition)
        return case_definition

    def to_dict(self) -> dict[str, Any]:
        """Return the current validated case definition as a dictionary."""

        return self.load_case().to_dict()

    def _resolve_optional_path(self, value: str | Path | None, required: bool, key: str) -> Path | None:
        """Resolve optional path values relative to the config file directory."""

        if value in (None, ""):
            if required:
                raise ValueError(f"{key} is required and cannot be null.")
            return None
        return resolve_path(value, base_dir=self.config_dir)


def load_case_from_config(config_path: str | Path) -> CaseDefinition:
    """Convenience function for loading a case definition from YAML."""

    return CaseLoader(config_path).load_case()
