"""Main runner for controlled modular project phase checks.

This entry point orchestrates early phases of the new modular AG project. It
does not implement device mapping, segmentation, controls, fitness, or the
genetic algorithm.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from network.case_loader import CaseLoader
from network.dss_interface import DSSInterface
from utils.logging_utils import print_key_value
from utils.logging_utils import print_list
from utils.logging_utils import print_phase_header
from utils.logging_utils import print_step


DEFAULT_CONFIG_PATH = "config/cases/rcso1307.yaml"


def run_phase02(config_path: str | Path, verbose: bool = True):
    """Run PHASE_02 case loading and validation without solving."""

    print_phase_header("PHASE_02", "Loading case...", enabled=verbose)
    loader = CaseLoader(config_path)
    case = loader.load_case()

    print_key_value("Case name", case.name, phase_name="PHASE_02", enabled=verbose)
    print_key_value("Base DSS", case.base_dss_path, phase_name="PHASE_02", enabled=verbose)
    print_key_value("DER DSS", case.der_dss_path, phase_name="PHASE_02", enabled=verbose)

    if verbose:
        print_phase_header("PHASE_02", "Case definition:", enabled=True)
        for key, value in case.to_dict().items():
            print_key_value(key, value, phase_name="PHASE_02", enabled=True)

    dss_interface = DSSInterface(case, verbose=verbose)
    print_list("Startup commands", dss_interface.get_startup_commands(), phase_name="PHASE_02", enabled=verbose)

    if case.compile_on_load:
        print_step("compile_on_load=true; compiling startup commands only.", phase_name="PHASE_02", enabled=verbose)
        dss_interface.compile_case()
    else:
        print_step("compile_on_load=false; OpenDSS compile skipped.", phase_name="PHASE_02", enabled=verbose)

    print_step("Case validation completed.", phase_name="PHASE_02", enabled=verbose)
    return case


def run_phase03(config_path: str | Path, verbose: bool = True):
    """Run PHASE_03 network extraction if the phase implementation exists."""

    try:
        from network.network_extractor import run_phase_03_extraction
    except ImportError:
        print_step("PHASE_03 extraction function not available yet.", phase_name="MAIN", enabled=True)
        return None

    return run_phase_03_extraction(config_path=config_path, verbose=verbose)


def run_phase04(config_path: str | Path, verbose: bool = True):
    """Run PHASE_04 device mapping if the phase implementation exists."""

    try:
        from network.device_mapper import run_phase_04_device_mapping
    except ImportError:
        print_step("PHASE_04 device mapping function not available yet.", phase_name="MAIN", enabled=True)
        return None

    return run_phase_04_device_mapping(config_path=config_path, verbose=verbose)


def run_phase05(config_path: str | Path, verbose: bool = True):
    """Run PHASE_05 network segmentation if the phase implementation exists."""

    try:
        from segmentation.svr_based_segmentation import run_phase_05_network_segmentation
    except ImportError:
        print_step("PHASE_05 network segmentation function not available yet.", phase_name="MAIN", enabled=True)
        return None

    return run_phase_05_network_segmentation(config_path=config_path, verbose=verbose)


def run_all(config_path: str | Path, verbose: bool = True) -> dict[str, Any]:
    """Run the currently supported early-phase checks in sequence."""

    results: dict[str, Any] = {}
    results["phase02"] = run_phase02(config_path=config_path, verbose=verbose)
    results["phase03"] = run_phase03(config_path=config_path, verbose=verbose)
    results["phase04"] = run_phase04(config_path=config_path, verbose=verbose)
    results["phase05"] = run_phase05(config_path=config_path, verbose=verbose)
    return results


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""

    parser = argparse.ArgumentParser(description="Controlled runner for modular AG project phases.")
    parser.add_argument(
        "--phase",
        choices=("phase02", "phase03", "phase04", "phase05", "all"),
        default="phase02",
        help="Phase to run.",
    )
    parser.add_argument(
        "--config",
        default=DEFAULT_CONFIG_PATH,
        help="YAML case configuration path.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable controlled phase output.",
    )
    return parser.parse_args()


def main() -> None:
    """CLI entry point."""

    args = parse_args()
    verbose = bool(args.verbose)

    print_phase_header("MAIN", "Starting modular AG project runner", enabled=verbose)
    print_key_value("Selected phase", args.phase, phase_name="MAIN", enabled=verbose)
    print_key_value("Config file", args.config, phase_name="MAIN", enabled=verbose)

    try:
        if args.phase == "phase02":
            run_phase02(args.config, verbose=verbose)
        elif args.phase == "phase03":
            run_phase03(args.config, verbose=verbose)
        elif args.phase == "phase04":
            run_phase04(args.config, verbose=verbose)
        elif args.phase == "phase05":
            run_phase05(args.config, verbose=verbose)
        elif args.phase == "all":
            run_all(args.config, verbose=verbose)
        else:
            raise ValueError(f"Unsupported phase: {args.phase}")
    except Exception as exc:
        print_step(f"Execution failed: {exc}", phase_name="MAIN", enabled=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
