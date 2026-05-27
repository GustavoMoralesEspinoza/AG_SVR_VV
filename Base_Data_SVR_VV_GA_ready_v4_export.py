# -*- coding: utf-8 -*-
from __future__ import annotations

"""
Base_Data_SVR_VV_only.py  (current stage: SVR + file generation + PyConsensus KPIs)

This file implements the workflow needed for the GA (chromosome evaluation) focusing on SVR (RegControl):

A) Base network compile (DSS_PATH) + (optional) redirect cenario_GD.dss
B) Apply SVR Vref changes by GROUP (creg1a/b/c -> creg1) using +/- 1% steps of the BASE Vref:
      Vnew[g] = Vbase[g] * (1 + step_pct * steps[g])
   Base Vref is extracted automatically from the compiled DSS (no manual assignment).
C) Run DAILY 24h to compute taps and KPIs (OpenDSS)
D) ALWAYS overwrite (same folder as DSS_PATH):
      - DADOS_VCR.txt (VR block, with Vref column)
      - RED_MED.txt   (RED + MED blocks)
E) Execute PyConsensus (Local Control) and return KPIs for T2:
      Nbarras_T2, FluxoReverso_T2_kW, CargTrafo_T2_kVA, EnergyLosses_T2_kWh

Voltage limits are parameters (vpu_limits_pu) and are used consistently in:
- violation counting
- bus voltage plots (external plotter)
- RED_MED MED block: Vpumin/Vpumax

Plots remain in BaseDataPlotter_SVR.py (separate file).
"""

import pathlib
import datetime
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd
import math
import py_dss_interface


class BaseDataSVR:
    def __init__(
        self,
        dss_master_path: pathlib.Path,
        enable_cenario_gd_redirect: bool = True,
        cenario_gd_filename: str = "cenario_GD.dss",
        trafo_mva_base: float = 60.0,
        vpu_limits_pu: Tuple[float, float] = (0.95, 1.05),
        mv_kv_min: float = 2.3,
        mv_kv_max: float = 25.0,
        enable_plots: bool = False,
        # Volt-Var curve configuration (OpenDSS InvControl)
        vv_v1_pu: float = 0.80,
        vv_v6_pu: float = 1.20,
        vv_deadband_low_pu: float = 0.99,
        vv_deadband_high_pu: float = 1.01,
        vv_pf_min: float = 0.90,
        # InvControl scaling & stability
        inv_ref_reactive_kvar: float = 325.0,
        inv_deltaq_factor: float = 0.2,
        inv_vtol: float = 0.0005,
        inv_qtol: float = 0.01,
        inv_min_knee_sep_pu: float = 0.01,
    ):
        self.dss_master_path = pathlib.Path(dss_master_path)
        self.enable_cenario_gd_redirect = bool(enable_cenario_gd_redirect)
        self.cenario_gd_filename = str(cenario_gd_filename)

        self.trafo_mva_base = float(trafo_mva_base)
        self.trafo_kva_base = self.trafo_mva_base * 1000.0

        # Voltage limits (used across: violations, RED_MED, plots)
        self.vmin_limit_pu = float(vpu_limits_pu[0])
        self.vmax_limit_pu = float(vpu_limits_pu[1])
        self.vpu_limits_pu = (self.vmin_limit_pu, self.vmax_limit_pu)

        self.mv_kv_min = float(mv_kv_min)
        self.mv_kv_max = float(mv_kv_max)

        self.enable_plots = bool(enable_plots)

        # Volt-Var curve fixed points (for OpenDSS InvControl)
        self.vv_v1_pu = float(vv_v1_pu)
        self.vv_v6_pu = float(vv_v6_pu)
        self.vv_deadband_low_pu = float(vv_deadband_low_pu)
        self.vv_deadband_high_pu = float(vv_deadband_high_pu)
        self.vv_pf_min = float(vv_pf_min)

        # InvControl parameters (OpenDSS Volt-Var)
        self.inv_ref_reactive_kvar = float(inv_ref_reactive_kvar)
        self.inv_deltaq_factor = float(inv_deltaq_factor)
        self.inv_vtol = float(inv_vtol)
        self.inv_qtol = float(inv_qtol)
        self.inv_min_knee_sep_pu = float(inv_min_knee_sep_pu)

        # DSS engine
        self.dss: Optional[py_dss_interface.DSS] = None
        self._compiled: bool = False

        # Scenario PV names (parsed from cenario_GD; fallback to DSS PV list)
        self.PVScenarioNames: List[str] = []

        # SVR/RegControl detection + grouping
        self.SVR_RegNames_Phase: List[str] = []
        self.SVR_RegGroups: Dict[str, List[str]] = {}
        self.SVR_GroupOrder: List[str] = []  # stable gene order for GA
        self.SVR_Baseline_Tap_ByPhase: Dict[str, int] = {}
        self.SVR_Baseline_Vreg_ByPhase: Dict[str, float] = {}

        # Base Vref extracted from compiled DSS (stored once per network)
        self.SVR_Vref_Base_ByGroup: Dict[str, float] = {}
        self.SVR_Vref_Base_IsReady: bool = False

        # Last applied Vref per group (for logging/debug)
        self.SVR_Vref_Applied_ByGroup: Dict[str, float] = {}

        # Results
        self.reset_results()

        # Lazy plotter
        self._plotter = None

    # =========================================================
    # Network switching (IMPORTANT for multiple feeders)
    # =========================================================
    def set_dss_master_path(self, new_master_path: pathlib.Path) -> None:
        """
        Switch to a different network (DSS_PATH) safely.
        Resets compile state so that iniciar_rede() will compile the new network.
        """
        self.dss_master_path = pathlib.Path(new_master_path)
        self._compiled = False
        self.dss = None
        self.SVR_Vref_Base_ByGroup = {}
        self.SVR_Vref_Base_IsReady = False

    # =========================================================
    # Compile / init
    # =========================================================
    def _get_cenario_gd_path(self) -> Optional[pathlib.Path]:
        master = self.dss_master_path.resolve()
        folder = master.parent
        candidates = [
            folder / self.cenario_gd_filename,
            folder / self.cenario_gd_filename.lower(),
            folder / self.cenario_gd_filename.upper(),
            folder / "CenarioGD.dss",
            folder / "cenarioGD.dss",
            folder / "Cenario_GD.dss",
            folder / "cenario_gd.dss",
        ]
        for p in candidates:
            if p.exists():
                return p
        return None

    def iniciar_rede(self) -> None:
        """Open a clean DSS and compile master + optional redirect scenario file."""
        master = self.dss_master_path.resolve()
        if not master.exists():
            raise FileNotFoundError(f"No existe el archivo DSS: {master}")

        self.dss = py_dss_interface.DSS()
        self.dss.text(f"compile [{str(master)}]")

        if self.enable_cenario_gd_redirect:
            scen = self._get_cenario_gd_path()
            if scen is not None and scen.exists():
                self.dss.text(f'redirect "{str(scen)}"')

        self._compiled = True

        # PV list: scenario parsing first, else fallback to DSS pvsystems list
        self._load_pv_names()

        # Detect SVR / RegControls (if any)
        self._detect_and_group_svr()

        # Extract base Vref immediately from compiled DSS (no need for a base 24h run)
        self.extract_vref_base_by_group()

    def _ensure_compiled(self) -> None:
        if not self._compiled:
            self.iniciar_rede()
        if self.dss is None:
            raise RuntimeError("OpenDSS engine no inicializado.")

    
    # =========================================================
    # GA helpers: chromosome layout + baseline run
    # =========================================================
    def get_chromosome_length(self) -> int:
        """
        Chromosome length used by GA:
          n_reg_groups + 3 (Volt-Var genes: V2, V4, Q)
        """
        self._ensure_compiled()
        return int(len(self.SVR_GroupOrder) + 3)

    def get_gene_names(self) -> List[str]:
        """
        Returns gene names in the exact order expected by evaluate_chromosome():
          [svr_step_<group1>, ..., svr_step_<groupN>, vv_V2_pu, vv_V4_pu, vv_Q_ratio]
        """
        self._ensure_compiled()
        names = [f"svr_step_{g}" for g in self.SVR_GroupOrder]
        names += ["vv_V2_pu", "vv_V4_pu", "vv_Q_ratio"]
        return names

    def run_initial_state(self, plot: bool = True, controlmode: str = "STATIC", reset_network: bool = True) -> None:
        """
        Run the feeder in its natural state (no SVR step changes, no new InvControl injected),
        generate plots (if plot=True), and store baseline copies for later comparison.
        """
        if reset_network:
            self.iniciar_rede()

        self.executar_24h(controlmode=controlmode, plot=plot)

        self.Baseline = {
            "Data": None if self.Data is None else self.Data.copy(deep=True),
            "DF_TensionBarras": None if self.DF_TensionBarras is None else self.DF_TensionBarras.copy(deep=True),
            "DF_PV_PQ": None if self.DF_PV_PQ is None else self.DF_PV_PQ.copy(deep=True),
            "DF_SVR_Taps_Phase": None if self.DF_SVR_Taps_Phase is None else self.DF_SVR_Taps_Phase.copy(deep=True),
        }

    # =========================================================
    # Unified chromosome evaluation: choose engine (PyConsensus or OpenDSS InvControl)
    # =========================================================
    def evaluate_chromosome(
        self,
        chromosome: List[float],
        engine: str = "invcontrol",
        controlmode: str = "STATIC",
        plot: bool = False,
        reset_network: bool = True,
        step_pct: float = 0.01,
        grupo_dados: str = "GPD1",
        fator_e: float = 0.025,
        fator_G: float = 40.0,
        enable_logs: bool = False,
        master_dss_path: Optional[pathlib.Path] = None,
    ) -> Dict[str, float]:
        """
        GA-facing evaluation method.

        Chromosome:
          - first N genes: SVR Vref steps per group, intended range [0, -7]
          - last 3 genes: [V2, V4, Q] for Volt-Var curve

        Where:
          - N = len(self.SVR_GroupOrder)
          - Length must be N + 3.
        """
        if master_dss_path is not None:
            self.set_dss_master_path(master_dss_path)

        if reset_network:
            self.iniciar_rede()

        n_groups = len(self.SVR_GroupOrder)
        expected = n_groups + 3
        if len(chromosome) != expected:
            raise ValueError(
                f"Chromosome length mismatch. Expected {expected} (= {n_groups} SVR groups + 3 VV genes), "
                f"got {len(chromosome)}. SVR groups: {self.SVR_GroupOrder}"
            )

        steps_raw = chromosome[:n_groups]
        v2 = float(chromosome[-3])
        v4 = float(chromosome[-2])
        q = float(chromosome[-1])

        steps_by_group: Dict[str, int] = {}
        for g, val in zip(self.SVR_GroupOrder, steps_raw):
            try:
                s = int(round(float(val)))
            except Exception:
                s = 0
            if s > 0:
                s = 0
            if s < -7:
                s = -7
            steps_by_group[g] = s

        if steps_by_group:
            self.apply_vref_steps_by_group(steps_by_group=steps_by_group, step_pct=step_pct)

        eng = engine.strip().lower()

        if eng in ("invcontrol", "opendss", "opendss_invcontrol"):
            self.inserir_invcontrol_voltvar_todos_pvs(v2_pu=v2, v4_pu=v4, q_pu=q)
            self.executar_24h(controlmode=controlmode, plot=plot)
            return {
                "NbarrasViol_max": float(max(self.PerfilBusesViol)) if self.PerfilBusesViol else 0.0,
                "FluxoReverso_max_kW": float(max(0.0, -min(self.PerfilReverseFlow))) if self.PerfilReverseFlow else 0.0,
                "CargTrafo_max_pct": float(max(self.PerfilCargamentoTrafo)) if self.PerfilCargamentoTrafo else 0.0,
                "EnergyLosses_kWh": float(self.EnergyLosses_kWh) if self.EnergyLosses_kWh is not None else 0.0,
                "NbarrasViol_unique_24h": float(getattr(self, "NbarrasViol_unique_24h", 0)),
                "NbarrasViol_severity_bus_hours": float(getattr(self, "NbarrasViol_severity_bus_hours", 0)),
            }

        if eng in ("pyconsensus", "consensus"):
            # VV genes are accepted but not used by PyConsensus for now
            self.executar_24h(controlmode=controlmode, plot=plot)
            self.export_redmed_txt(grupo_dados=grupo_dados)
            kpi_t2 = self.run_pyconsensus_T2(
                master_dss_path=self.dss_master_path,
                fator_e=fator_e,
                fator_G=fator_G,
                enable_logs=enable_logs,
            )
            kpi_t2["NbarrasViol_unique_24h"] = float(getattr(self, "NbarrasViol_unique_24h", 0))
            kpi_t2["NbarrasViol_severity_bus_hours"] = float(getattr(self, "NbarrasViol_severity_bus_hours", 0))
            return kpi_t2

        raise ValueError(f"Unknown engine='{engine}'. Use 'invcontrol' or 'pyconsensus'.")

# =========================================================
    # DSS query helper (no text.result dependency)
    # =========================================================
    def _q(self, expr: str) -> str:
        cmd = f"? {expr}"
        try:
            res = self.dss.text(cmd)
            if isinstance(res, str) and res.strip():
                return res.strip().strip('"')
        except Exception:
            try:
                self.dss.text(cmd)
            except Exception:
                return ""

        for attr in ("text_result", "TextResult", "Text_Result", "result", "Result"):
            if hasattr(self.dss, attr):
                val = getattr(self.dss, attr)
                try:
                    val = val() if callable(val) else val
                except Exception:
                    val = None
                if isinstance(val, str) and val.strip():
                    return val.strip().strip('"')
        return ""

    # =========================================================
    # PV names (scenario parsing + fallback)
    # =========================================================
    def _load_pv_names(self) -> None:
        self.PVScenarioNames = []

        scen = self._get_cenario_gd_path()
        if scen is not None and scen.exists():
            names = self._parse_pv_names_from_dss_recursive(scen)
            seen = set()
            out: List[str] = []
            for n in names:
                key = n.strip().lower()
                if key and key not in seen:
                    seen.add(key)
                    out.append(n.strip())
            self.PVScenarioNames = out

        # Fallback: if no scenario file or parsing returned empty, use DSS PV list
        if not self.PVScenarioNames:
            try:
                # many versions: dss.pvsystems.all_names
                names = list(self.dss.pvsystems.all_names)
            except Exception:
                try:
                    names = list(self.dss.pvsystems.names)
                except Exception:
                    names = []
            self.PVScenarioNames = [str(x) for x in names if str(x).strip()]

    def _parse_pv_names_from_dss_recursive(self, dss_path: pathlib.Path, visited: Optional[Set[pathlib.Path]] = None) -> List[str]:
        if visited is None:
            visited = set()
        dss_path = dss_path.resolve()
        if dss_path in visited:
            return []
        visited.add(dss_path)

        try:
            text = dss_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            text = dss_path.read_text(encoding="latin-1", errors="ignore")

        pv_names: List[str] = []
        redirect_paths: List[pathlib.Path] = []

        pv_pat = re.compile(r"^\s*(new|edit)\s+pvsystem\.([^\s]+)", re.IGNORECASE)
        red_pat = re.compile(r'^\s*redirect\s+"?([^"]+)"?', re.IGNORECASE)

        for raw_line in text.splitlines():
            line = raw_line.split("!")[0].strip()
            if not line:
                continue

            mred = red_pat.match(line)
            if mred:
                rel = mred.group(1).strip()
                redirect_paths.append((dss_path.parent / rel).resolve())
                continue

            mpv = pv_pat.match(line)
            if mpv:
                pv_names.append(mpv.group(2).strip())
                continue

        for rp in redirect_paths:
            if rp.exists():
                pv_names.extend(self._parse_pv_names_from_dss_recursive(rp, visited))

        return pv_names

    # =========================================================
    # SVR detection/grouping
    # =========================================================
    @staticmethod
    def _base_reg_name(reg_name: str) -> str:
        m = re.match(r"^(.*?)([abcABC])$", reg_name.strip())
        return m.group(1) if m else reg_name.strip()

    def _detect_and_group_svr(self) -> None:
        self._ensure_compiled()
        n = self.dss.regcontrols.count
        if n == 0:
            self.SVR_RegNames_Phase = []
            self.SVR_RegGroups = {}
            self.SVR_GroupOrder = []
            self.SVR_Baseline_Tap_ByPhase = {}
            self.SVR_Baseline_Vreg_ByPhase = {}
            return

        names: List[str] = []
        self.dss.regcontrols.first()
        for _ in range(n):
            names.append(self.dss.regcontrols.name)
            self.dss.regcontrols.next()

        groups: Dict[str, List[str]] = {}
        for rn in names:
            base = self._base_reg_name(rn)
            groups.setdefault(base, []).append(rn)
        for g in list(groups.keys()):
            groups[g] = sorted(groups[g], key=lambda x: x.lower())

        self.SVR_RegNames_Phase = names
        self.SVR_RegGroups = groups
        self.SVR_GroupOrder = sorted(list(groups.keys()), key=lambda x: x.lower())

        tap_by, vreg_by = self._snapshot_regcontrols()
        self.SVR_Baseline_Tap_ByPhase = tap_by
        self.SVR_Baseline_Vreg_ByPhase = vreg_by

    def _snapshot_regcontrols(self) -> Tuple[Dict[str, int], Dict[str, float]]:
        tap_by: Dict[str, int] = {}
        vreg_by: Dict[str, float] = {}
        n = self.dss.regcontrols.count
        if n == 0:
            return tap_by, vreg_by
        self.dss.regcontrols.first()
        for _ in range(n):
            name = self.dss.regcontrols.name
            tap_by[name] = int(self.dss.regcontrols.tap_number)
            vreg_by[name] = float(self.dss.regcontrols.forward_vreg)
            self.dss.regcontrols.next()
        return tap_by, vreg_by

    # =========================================================
    # Base Vref extraction + application by % steps (GA interface)
    # =========================================================
    def extract_vref_base_by_group(self) -> Dict[str, float]:
        self._ensure_compiled()
        if not self.SVR_RegGroups:
            self.SVR_Vref_Base_ByGroup = {}
            self.SVR_Vref_Base_IsReady = True
            return self.SVR_Vref_Base_ByGroup

        base: Dict[str, float] = {}
        for g, regs in self.SVR_RegGroups.items():
            vals = []
            for r in regs:
                try:
                    self.dss.regcontrols.name = r
                    vals.append(float(self.dss.regcontrols.forward_vreg))
                except Exception:
                    pass
            base[g] = float(np.mean(vals)) if vals else float("nan")

        self.SVR_Vref_Base_ByGroup = base
        self.SVR_Vref_Base_IsReady = True
        return base

    def apply_vref_steps_by_group(self, steps_by_group: Dict[str, int], step_pct: float = 0.01) -> Dict[str, float]:
        self._ensure_compiled()
        if not self.SVR_Vref_Base_IsReady:
            self.extract_vref_base_by_group()

        if not self.SVR_RegGroups:
            return {}

        applied: Dict[str, float] = {}
        for g, regs in self.SVR_RegGroups.items():
            if g not in steps_by_group:
                continue
            vbase = float(self.SVR_Vref_Base_ByGroup.get(g, float("nan")))
            if vbase != vbase:
                continue
            s = int(steps_by_group[g])
            vnew = vbase * (1.0 + float(step_pct) * float(s))

            for r in regs:
                self.dss.regcontrols.name = r
                self.dss.regcontrols.forward_vreg = float(vnew)

            applied[g] = float(vnew)

        self.SVR_Vref_Applied_ByGroup = dict(applied)
        return applied

    # =========================================================
    # Core 24h run (computes taps + KPIs) and overwrites IO files
    # =========================================================
    def reset_results(self) -> None:
        self.Hours: List[int] = list(range(24))
        self.PerfilVmin: List[float] = []
        self.PerfilVmax: List[float] = []
        self.PerfilVavg: List[float] = []
        self.PerfilPactiva: List[float] = []
        self.PerfilPreactiva: List[float] = []
        self.PerfilPLosses: List[float] = []
        self.PerfilReverseFlow: List[float] = []
        self.PerfilCargamentoTrafo: List[float] = []
        self.PerfilBusesViol: List[int] = []
        self.EnergyLosses_kWh: Optional[float] = None

        # Voltage-violation aggregations across 24h
        self.NbarrasViol_unique_24h: int = 0
        self.NbarrasViol_severity_bus_hours: int = 0  # sum over hours of (#violating buses)

        self.PerfilPV_P_kw: List[float] = []
        self.PerfilPV_Q_kvar: List[float] = []
        self.PerfilPV_S_kva: List[float] = []
        self.DF_PV_PQ: Optional[pd.DataFrame] = None
        self.DF_TensionBarras: Optional[pd.DataFrame] = None

        self.DF_SVR_Taps_Phase: Optional[pd.DataFrame] = None
        self.DF_SVR_Vreg_Phase: Optional[pd.DataFrame] = None

        self.Data: Optional[pd.DataFrame] = None

    def executar_24h(self, controlmode: str = "STATIC", plot: Optional[bool] = None) -> None:
        self._ensure_compiled()
        if plot is None:
            plot = self.enable_plots

        self.reset_results()

        bus_names = list(self.dss.circuit.buses_names)
        pv_names = list(self.PVScenarioNames)
        reg_names = list(self.SVR_RegNames_Phase)

        voltage_profiles_by_bus: Dict[str, List[float]] = {b: [] for b in bus_names}
        pv_p_profiles: Dict[str, List[float]] = {n: [] for n in pv_names}
        pv_q_profiles: Dict[str, List[float]] = {n: [] for n in pv_names}

        taps_phase: Dict[str, List[float]] = {r: [] for r in reg_names}
        vreg_phase: Dict[str, List[float]] = {r: [] for r in reg_names}

        # Aggregations across the full 24h
        violated_buses_union = set()
        violated_bus_hours_total = 0

        # Solver settings to reduce "MAX CONTROL ITERATIONS EXCEEDED"

        for hour in range(24):
            self.dss.dssinterface.allow_forms = False
            #print(a)
            self.dss.text("set mode=daily")
            self.dss.text(f"set hour={int(hour)}")
            self.dss.text(f"set controlmode={controlmode.upper()}")
            self.dss.text("set maxcontroliter=200")
            self.dss.text("set maxiterations=100")
            self.dss.text("set tolerance=0.01")
            #self.dss.text("set showreports=no")
            #self.dss.text("set showexport=no")
            self.dss.text("solve")

            if plot and hour == 13:
                # optional diagnostic plot (only when plot=True)
                self.dss.text("plot profile")

            vm = self._extract_voltage_metrics_system()
            pw = self._extract_power_losses()

            self.PerfilVmin.append(vm["vmin"])
            self.PerfilVmax.append(vm["vmax"])
            self.PerfilVavg.append(vm["vavg"])
            self.PerfilBusesViol.append(vm["n_viol"])
            # Unique buses with violation across 24h + severity (bus-hours)
            viol_set = vm.get("viol_buses", set())
            if isinstance(viol_set, set):
                violated_buses_union.update(viol_set)
                violated_bus_hours_total += len(viol_set)

            p_signed = pw["p_kw"]
            q_signed = pw["q_kvar"]
            self.PerfilPactiva.append(abs(p_signed))
            self.PerfilPreactiva.append(abs(q_signed))
            self.PerfilPLosses.append(abs(pw["ploss_kw"]))
            # Store signed substation power profile (kW). Negative values indicate reverse power flow.
            self.PerfilReverseFlow.append(float(p_signed))
            self.PerfilCargamentoTrafo.append(self._trafo_loading_pct(abs(p_signed), abs(q_signed)))

            # PV totals + per PV
            if pv_names:
                p_by, q_by = self._extract_pv_pq_for_names(pv_names)
                p_total = float(np.nansum([p_by[n] for n in pv_names]))
                q_total = float(np.nansum([q_by[n] for n in pv_names]))
                s_total = float((p_total**2 + q_total**2) ** 0.5)

                self.PerfilPV_P_kw.append(p_total)
                self.PerfilPV_Q_kvar.append(q_total)
                self.PerfilPV_S_kva.append(s_total)

                for n in pv_names:
                    pv_p_profiles[n].append(p_by.get(n, float("nan")))
                    pv_q_profiles[n].append(q_by.get(n, float("nan")))
            else:
                self.PerfilPV_P_kw.append(0.0)
                self.PerfilPV_Q_kvar.append(0.0)
                self.PerfilPV_S_kva.append(0.0)

            # bus avg voltage
            for b in bus_names:
                self.dss.circuit.set_active_bus(b)
                vpu = self.dss.bus.vmag_angle_pu[::2]
                kv = float(self.dss.bus.kv_base)
                if (self.mv_kv_min <= kv <= self.mv_kv_max) and any(v > 0.15 for v in vpu):
                    voltage_profiles_by_bus[b].append(float(np.mean(vpu)))
                else:
                    voltage_profiles_by_bus[b].append(np.nan)

            # SVR taps/vreg snapshot
            if reg_names:
                tap_h, vreg_h = self._snapshot_regcontrols()
                for r in reg_names:
                    taps_phase[r].append(float(tap_h.get(r, 0)))
                    vreg_phase[r].append(float(vreg_h.get(r, np.nan)))

        self.EnergyLosses_kWh = float(np.sum(np.array(self.PerfilPLosses) * 1.0))

        # DataFrames
        self.DF_TensionBarras = pd.DataFrame(voltage_profiles_by_bus).dropna(axis=1, how="all")
        self.DF_TensionBarras.index = np.arange(0, 24)
        self.DF_TensionBarras.index.name = "Hour"

        if pv_names:
            cols: Dict[str, List[float]] = {}
            for n in pv_names:
                cols[f"{n}_P(kW)"] = pv_p_profiles[n]
                cols[f"{n}_Q(kVAr)"] = pv_q_profiles[n]
            self.DF_PV_PQ = pd.DataFrame(cols)
            self.DF_PV_PQ.index = np.arange(0, 24)
            self.DF_PV_PQ.index.name = "Hour"
        else:
            self.DF_PV_PQ = None

        if reg_names:
            self.DF_SVR_Taps_Phase = pd.DataFrame(taps_phase)
            self.DF_SVR_Taps_Phase.index = np.arange(0, 24)
            self.DF_SVR_Taps_Phase.index.name = "Hour"
            self.DF_SVR_Vreg_Phase = pd.DataFrame(vreg_phase)
            self.DF_SVR_Vreg_Phase.index = np.arange(0, 24)
            self.DF_SVR_Vreg_Phase.index.name = "Hour"
        else:
            self.DF_SVR_Taps_Phase = None
            self.DF_SVR_Vreg_Phase = None

        self.Data = pd.DataFrame({
            "Hour": np.arange(0, 24),
            "Vmin (pu)": self.PerfilVmin,
            "Vmax (pu)": self.PerfilVmax,
            "Vavg (pu)": self.PerfilVavg,
            "Total P (kW)": self.PerfilPactiva,
            "Total Q (kVAr)": self.PerfilPreactiva,
            "Active Losses (kW)": self.PerfilPLosses,
            "Reverse Flow (kW)": self.PerfilReverseFlow,
            "Transformer Loading (%)": self.PerfilCargamentoTrafo,
            "Buses with Violations": self.PerfilBusesViol,
            "PV Total P (kW)": self.PerfilPV_P_kw,
            "PV Total Q (kVAr)": self.PerfilPV_Q_kvar,
            "PV Total S (kVA)": self.PerfilPV_S_kva,
        })

        # Store 24h aggregated violation metrics
        self.NbarrasViol_unique_24h = int(len(violated_buses_union))
        self.NbarrasViol_severity_bus_hours = int(violated_bus_hours_total)

        if plot:
            print(f"[Voltage Violations] Unique buses (24h): {self.NbarrasViol_unique_24h}")
            print(f"[Voltage Violations] Severity (bus-hours): {self.NbarrasViol_severity_bus_hours}")

        print("PerfilPV_Q_kvar",sum(self.PerfilPV_Q_kvar),self.PerfilPV_Q_kvar,"PerfilBusesViol",sum(self.PerfilBusesViol),self.PerfilBusesViol)


        # ALWAYS overwrite IO files in the DSS folder
        self.export_dados_vcr_txt()
        self.export_redmed_txt(grupo_dados="GPD1")

        # Optional plots
        if plot and self.enable_plots:
            self.plot_requested(
                plot_voltage_buses=True,
                plot_power_substation=True,
                plot_losses=True,
                plot_reverse_flow=True,
                plot_trafo_loading=True,
                plot_pv_total=True,
                plot_pv_per_element=True,
                plot_svr_taps_phase=True,
                plot_svr_taps_group=False,
                plot_svr_vreg_phase=False,
                plot_svr_vreg_group=False,
            )

    # =========================================================
    # Voltage / power helpers
    # =========================================================
    def _bus_voltage_min_max_and_violations(self) -> Tuple[float, float, int, set]:
        buses = self.dss.circuit.buses_names
        all_vpu: List[float] = []
        n_buses_with_viol = 0
        viol_buses = set()

        for bus in buses:
            # MV-only: count violations only for buses in medium voltage range
            if str(bus).strip().lower() == "sourcebus":
                continue
            self.dss.circuit.set_active_bus(bus)
            kv_base = float(self.dss.bus.kv_base)
            if not (self.mv_kv_min <= kv_base <= self.mv_kv_max):
                continue
            v_mag = self.dss.bus.vmag_angle[::2]
            base_kv = kv_base * 1000.0

            vpu = []
            for v in v_mag:
                pu = (v / base_kv) if base_kv > 0 else 0.0
                if pu >= 0.05:
                    vpu.append(pu)

            if not vpu:
                continue

            all_vpu.extend(vpu)
            if any((x < self.vmin_limit_pu) or (x > self.vmax_limit_pu) for x in vpu):
                n_buses_with_viol += 1
                viol_buses.add(bus)

        if not all_vpu:
            return 0.0, 0.0, n_buses_with_viol, viol_buses

        return float(np.min(all_vpu)), float(np.max(all_vpu)), int(n_buses_with_viol), viol_buses

    def _extract_voltage_metrics_system(self) -> Dict[str, Any]:
        vmin, vmax, n_viol, viol_buses = self._bus_voltage_min_max_and_violations()
        all_nodes = []
        for bus in self.dss.circuit.buses_names:
            self.dss.circuit.set_active_bus(bus)
            vpu = self.dss.bus.vmag_angle_pu[::2]
            for x in vpu:
                if x >= 0.05:
                    all_nodes.append(float(x))
        vavg = float(np.mean(all_nodes)) if all_nodes else 0.0
        return {"vmin": vmin, "vmax": vmax, "vavg": vavg, "n_viol": n_viol, "viol_buses": viol_buses}

    def _extract_power_losses(self) -> Dict[str, float]:
        try:
            p_kw, q_kvar = self.dss.circuit.total_power
        except Exception:
            p_kw, q_kvar = self.dss.circuit._total_power()

        try:
            losses_w, _ = self.dss.circuit.losses
        except Exception:
            losses_w, _ = self.dss.circuit._losses()

        ploss_kw = float(losses_w) / 1000.0
        return {"p_kw": float(p_kw), "q_kvar": float(q_kvar), "ploss_kw": float(ploss_kw)}

    def _trafo_loading_pct(self, p_kw: float, q_kvar: float) -> float:
        s_kva = float((p_kw ** 2 + q_kvar ** 2) ** 0.5)
        return float(100.0 * (s_kva / self.trafo_kva_base)) if self.trafo_kva_base > 0 else 0.0

    def _extract_pv_pq_for_names(self, pv_names: List[str]) -> Tuple[Dict[str, float], Dict[str, float]]:
        p_by: Dict[str, float] = {}
        q_by: Dict[str, float] = {}
        for name in pv_names:
            try:
                self.dss.circuit.set_active_element(f"PVSystem.{name}")
                powers = self.dss.cktelement.powers
            except Exception:
                p_by[name] = float("nan")
                q_by[name] = float("nan")
                continue

            p1 = float(sum(powers[0:7:2]))
            q1 = float(sum(powers[1:8:2]))

            # Injection positive
            p_by[name] = abs(-p1)
            q_by[name] = abs(-q1)
        return p_by, q_by

    # =========================================================
    # DADOS_VCR export (VR taps file) - fixed name/location + Vref column
    # =========================================================
    def export_dados_vcr_txt(self) -> pathlib.Path:
        """
        Always writes DADOS_VCR.txt in the master DSS folder.
        If there is no SVR, writes only header + END_VR (still valid for PyConsensus).
        """
        master_dir = self.dss_master_path.resolve().parent
        output_path = (master_dir / "DADOS_VCR.txt").resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        header = "Nome_VR;Vref;" + ";".join([f"TAP_{i}" for i in range(1, 25)]) + ";"

        with open(output_path, "w", encoding="utf-8") as f:
            f.write("VR\n")
            f.write(header + "\n")

            if self.DF_SVR_Taps_Phase is not None and not self.DF_SVR_Taps_Phase.empty:
                df_taps = self.DF_SVR_Taps_Phase
                # Vref per phase regulator: read current property
                for reg_name in df_taps.columns:
                    try:
                        self.dss.regcontrols.name = reg_name
                        vref = float(self.dss.regcontrols.forward_vreg)
                    except Exception:
                        vref = float("nan")

                    taps = df_taps[reg_name].tolist()
                    taps_int = []
                    for v in taps:
                        try:
                            taps_int.append(int(round(float(v))))
                        except Exception:
                            taps_int.append(0)

                    f.write(reg_name + ";" + str(vref) + ";" + ";".join(str(int(t)) for t in taps_int) + ";\n")

            f.write("END_VR\n")

        return output_path

    # =========================================================
    # RED_MED export (fixed name/location)
    # =========================================================
    def export_redmed_txt(self, grupo_dados: str = "GPD1") -> pathlib.Path:
        master_dir = self.dss_master_path.resolve().parent
        output_path = (master_dir / "RED_MED.txt").resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        pv_names = list(self.PVScenarioNames)

        header_red = "Nome_RED;Grupo_Dados;barra_nome;kWp;kWinjmax;kWinj;kVAinv;kV;Permite_LC;Fases;FP;Permite_DC"
        header_med = "Nome_MED;Barra_M;Vpu;Controle;Vpumin;Vpumax;"

        rows_red: List[str] = []
        bus_list: List[str] = []

        for pv in pv_names:
            bus1 = self._q(f"PVSystem.{pv}.bus1")
            bus_base = bus1.split(".")[0] if bus1 else ""
            if bus_base:
                bus_list.append(bus_base)

            kwp_str = self._q(f"PVSystem.{pv}.Pmpp") or self._q(f"PVSystem.{pv}.kW")
            try:
                kwp = float(kwp_str)
            except Exception:
                kwp = 0.0

            kva_str = self._q(f"PVSystem.{pv}.kVA")
            try:
                kva = float(kva_str) if kva_str else 0.0
            except Exception:
                kva = 0.0
            if kva <= 0.0:
                kva = 1.2 * kwp if kwp > 0 else 0.0

            kv_str = self._q(f"PVSystem.{pv}.kV")
            try:
                kv = float(kv_str) if kv_str else 0.0
            except Exception:
                kv = 0.0
            if kv <= 0.0 and bus_base:
                try:
                    self.dss.circuit.set_active_bus(bus_base)
                    kv = float(self.dss.bus.kv_base)
                except Exception:
                    kv = 0.0

            ph_str = self._q(f"PVSystem.{pv}.phases")
            try:
                fases = int(float(ph_str)) if ph_str else 3
            except Exception:
                fases = 3

            pf_str = self._q(f"PVSystem.{pv}.pf")
            try:
                fp = float(pf_str) if pf_str else 1.0
            except Exception:
                fp = 1.0

            permite_lc = 1
            permite_dc = 1

            rows_red.append(
                f"{pv};{grupo_dados};{bus_base};{kwp};{kwp};{kwp};{kva:.2f};{kv:.3f};{permite_lc};{fases};{fp};{permite_dc};"
            )

        # MED: unique buses
        seen = set()
        buses_unique: List[str] = []
        for b in bus_list:
            k = b.lower()
            if k not in seen:
                seen.add(k)
                buses_unique.append(b)

        rows_med: List[str] = []
        for i, b in enumerate(buses_unique):
            rows_med.append(f"M{i};{b};0.9;1;{self.vmin_limit_pu};{self.vmax_limit_pu};")

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(header_red + "\n")
            for line in rows_red:
                f.write(line + "\n")
            f.write("END_RED\n")
            f.write(header_med + "\n")
            for line in rows_med:
                f.write(line + "\n")
            f.write("END_MED\n")

        return output_path

    # =========================================================
    # PyConsensus execution (Local Control) - KPIs for T2
    # =========================================================
    def run_pyconsensus_T2(
        self,
        master_dss_path: Optional[pathlib.Path] = None,
        fator_e: float = 0.025,
        fator_G: float = 40.0,
        enable_logs: bool = False,
    ) -> Dict[str, float]:
        """
        Runs PyConsensus using:
          - master_dss_path (DSS_PATH of the current network)
          - DADOS_PV.csv, DADOS_VCR.txt, RED_MED.txt in the SAME folder as master_dss_path
        """
        if master_dss_path is None:
            master_dss_path = self.dss_master_path
        master_dss_path = pathlib.Path(master_dss_path).resolve()
        master_dir = master_dss_path.parent

        red_med = (master_dir / "RED_MED.txt").resolve()
        dados_vcr = (master_dir / "DADOS_VCR.txt").resolve()
        dados_pv = (master_dir / "DADOS_PV.csv").resolve()

        if not red_med.exists():
            raise FileNotFoundError(f"RED_MED.txt not found at: {red_med}")
        if not dados_vcr.exists():
            raise FileNotFoundError(f"DADOS_VCR.txt not found at: {dados_vcr}")
        if not dados_pv.exists():
            raise FileNotFoundError(f"DADOS_PV.csv not found at: {dados_pv}")

        try:
            from PyConsensus.PyConsensusUSP import PyConsensusUSP
        except Exception:
            # fallback: some users keep PyConsensusUSP.py in project root
            try:
                from PyConsensusUSP import PyConsensusUSP
            except Exception as e:
                raise ImportError("PyConsensusUSP not importable. Check your project paths.") from e

        pyConsensusUSP = PyConsensusUSP()
        pyConsensusUSP.PermiteControleLocal = True
        pyConsensusUSP.PermiteControleDescentralizado = False

        pyConsensusUSP.LogFluxoSemNovosPV = bool(enable_logs)
        pyConsensusUSP.LogFluxoComNovosPV_SemControle = bool(enable_logs)
        pyConsensusUSP.LogFluxoComNovosPV_ComControleLocal = bool(enable_logs)
        pyConsensusUSP.LogFluxoComNoovsPV_ComControleDescentralizado = False

        pyConsensusUSP.IteracoesControleDescentralizadoMaximo = 50
        pyConsensusUSP.fator_e = float(fator_e)
        pyConsensusUSP.fator_G = float(fator_G)

        pyConsensusUSP.LeerDadosPV(str(dados_pv))
        pyConsensusUSP.Leer_Arquivo_RED_MED(str(red_med))
        pyConsensusUSP.Leer_Arquivo_VCR(str(dados_vcr))

        # IMPORTANT: pass the exact DSS_PATH of the current network
        pyConsensusUSP.Executar(str(master_dss_path))

        return {
            "Nbarras_T2": float(pyConsensusUSP.Devolver_Nbarras_ProblemasTensao(2)),
            "FluxoReverso_T2_kW": float(pyConsensusUSP.Devolver_FluxoReverso_kW(2)),
            "CargTrafo_T2_kVA": float(pyConsensusUSP.Devolver_CarregamentoTrafo_kVA(2)),
            "EnergyLosses_T2_kWh": float(pyConsensusUSP.Devolver_EnergyLosses_kWh_dia(2)),
        }

    # =========================================================
    # GA-ready executor (single flow for chromosome evaluation)
    # =========================================================
    def executar_cromossomo_svr_consensus(
        self,
        steps_by_group: Optional[Dict[str, int]] = None,
        steps_all_groups: Optional[int] = None,
        step_pct: float = 0.01,
        controlmode: str = "STATIC",
        plot: bool = False,
        reset_network: bool = True,
        master_dss_path: Optional[pathlib.Path] = None,
        fator_e: float = 0.025,
        fator_G: float = 40.0,
        enable_logs: bool = False,
    ) -> Dict[str, float]:
        """
        Single evaluation flow (what the GA will call):

          1) optionally switch network via master_dss_path
          2) optionally reset (compile from scratch)
          3) apply SVR steps (uniform or per group)
          4) executar_24h() -> writes DADOS_VCR + RED_MED in the DSS folder
          5) run PyConsensus -> returns KPIs(T2)

        NOTE: VoltVar curve params will be added later.
        """
        if master_dss_path is not None:
            self.set_dss_master_path(master_dss_path)

        if reset_network:
            self.iniciar_rede()

        # steps selection
        if self.SVR_RegGroups:
            if steps_by_group is None and steps_all_groups is not None:
                steps_by_group = {g: int(steps_all_groups) for g in self.SVR_RegGroups.keys()}
            if steps_by_group:
                self.apply_vref_steps_by_group(steps_by_group=steps_by_group, step_pct=step_pct)

        self.executar_24h(controlmode=controlmode, plot=plot)

        return self.run_pyconsensus_T2(
            master_dss_path=self.dss_master_path,
            fator_e=fator_e,
            fator_G=fator_G,
            enable_logs=enable_logs,
        )


    # =========================================================
    # OpenDSS InvControl (Volt-Var) insertion for ALL PVSystems
    # =========================================================
    def _voltvar_q_limit_scale_pu(self, pf_min: Optional[float] = None) -> float:
        """(Deprecated) Previously used to rescale Qpu w.r.t VARMAX.

        You requested NOT to rescale Q dynamically. We keep this method only for reference.
        Current implementation returns 1.0 always.
        """
        return 1.0

    def build_voltvar_curve_6pts(
        self,
        v2_pu: float,
        v4_pu: float,
        q_pu: float,
    ) -> Tuple[List[float], List[float]]:
        """
        Build a 6-point Volt-Var curve with:
          - V1 fixed: self.vv_v1_pu
          - V6 fixed: self.vv_v6_pu
          - Deadband fixed: [V3, V4_dead] = [self.vv_deadband_low_pu, self.vv_deadband_high_pu]
          - GA inputs: V2 (low-side knee) and V4 (high-side knee)
          - q_pu interpreted as |Q|/P (ratio), capped to PF>=vv_pf_min:
                |Q|/P <= tan(acos(vv_pf_min))  -> for vv_pf_min=0.9 => ~0.484

        IMPORTANT:
          - RefReactivePower will be fixed (default 250 kVAr). Since your PVs have Pmpp=250 kW,
            y-array values are numerically consistent with |Q|/P ratio at rated power.

        Points:
          x = [V1, V2, V3, V4_dead, V4, V6]
          y = [+Qratio, +Qratio,  0,    0,   -Qratio, -Qratio]
        """
        v1 = float(self.vv_v1_pu)
        v6 = float(self.vv_v6_pu)
        v3 = float(self.vv_deadband_low_pu)
        v4d = float(self.vv_deadband_high_pu)

        # minimum separation to avoid extremely steep slopes (helps prevent hunting)
        sep = max(1e-3, float(self.inv_min_knee_sep_pu))

        v2 = float(v2_pu)
        v4 = float(v4_pu)

        # enforce ordering with clamping
        v2 = max(v1 + sep, min(v2, v3 - sep))
        v4 = min(v6 - sep, max(v4, v4d + sep))

        # PF limit ratio
        pf = max(min(float(self.vv_pf_min), 0.9999), 0.1)
        q_ratio_max = math.tan(math.acos(pf))  # e.g., 0.484 for pf=0.9

        q_ratio = abs(float(q_pu))
        if q_ratio > q_ratio_max:
            q_ratio = q_ratio_max

        x = [v1, v2, v3, v4d, v4, v6]
        y = [q_ratio, q_ratio, 0.0, 0.0, -q_ratio, -q_ratio]
        y = [0, 0, 0.0, 0.0, -q_ratio, -q_ratio]

        return x, y

    def inserir_invcontrol_voltvar_todos_pvs(
        self,
        v2_pu: float,
        v4_pu: float,
        q_pu: float,
        inv_name: str = "InvPVCtrl",
        curve_name: str = "SmartInv0",
        voltage_curvex_ref: str = "rated",
    ) -> Tuple[str, str]:
        """
        Insert OpenDSS Volt-Var control for ALL PVSystems using dss.text("New ...") only (no Edit).

        It creates:
          - New XYCurve.<curve_name> npts=6 xarray=[...] yarray=[...]
          - New InvControl.<inv_name> mode=VOLTVAR voltage_curvex_ref=<...> vvc_curve1=<curve_name>
                RefReactivePower=<fixed kVAr>  (default 250)
                DeltaQ_Factor=<...> VarChangeTolerance=<...> VoltageChangeTolerance=<...>
                derlist=[pvsystem.pv1 pvsystem.pv2 ...]

        Notes about stability:
          - DeltaQ_Factor < 1 limits the Q step per control iteration (reduces hunting).
          - Knee separation (inv_min_knee_sep_pu) avoids very steep slopes.
        """
        self._ensure_compiled()

        pv_names = list(self.PVScenarioNames)
        if not pv_names:
            try:
                pv_names = list(self.dss.pvsystems.names)
            except Exception:
                pv_names = []

        if not pv_names:
            raise RuntimeError("No PVSystems found to apply InvControl.")

        x, y = self.build_voltvar_curve_6pts(v2_pu=v2_pu, v4_pu=v4_pu, q_pu=q_pu)
        xarr = " ".join([f"{v:.4f}" for v in x])
        yarr = " ".join([f"{v:.4f}" for v in y])

        # Create curve
        self.dss.text(f"New XYcurve.{curve_name} npts={len(x)} xarray=[{xarr}] yarray=[{yarr}]")

        derlist = "[" + " ".join([f"pvsystem.{n}" for n in pv_names]) + "]"

        refQ = float(self.inv_ref_reactive_kvar)
        dq = float(self.inv_deltaq_factor)
        vtol = float(self.inv_vtol)
        qtol = float(self.inv_qtol)

        self.dss.text(
            f"New InvControl.{inv_name} mode=VOLTVAR "
            f"voltage_curvex_ref={voltage_curvex_ref} vvc_curve1={curve_name} "
            f"RefReactivePower={refQ} "
            #f"DeltaQ_Factor={dq} VoltageChangeTolerance={vtol} VarChangeTolerance={qtol} "
            #f"derlist={derlist}"
        )

        print(f"New XYcurve.{curve_name} npts={len(x)} xarray=[{xarr}] yarray=[{yarr}]")
        print(f"New InvControl.{inv_name} mode=VOLTVAR voltage_curvex_ref={voltage_curvex_ref} "
            f"vvc_curve1={curve_name} RefReactivePower={refQ} "
            #f"DeltaQ_Factor={dq} VoltageChangeTolerance={vtol} VarChangeTolerance={qtol} derlist={derlist}"
              )

        return inv_name, curve_name

    # =========================================================
    # GA-ready executor using OpenDSS InvControl (temporary replacement of PyConsensus)
    # =========================================================
    def executar_cromossomo_svr_invcontrol(
        self,
        steps_by_group: Optional[Dict[str, int]] = None,
        steps_all_groups: Optional[int] = None,
        step_pct: float = 0.01,
        v2_pu: float = 0.95,
        v4_pu: float = 1.05,
        q_pu: float = 0.30,
        controlmode: str = "STATIC",
        plot: bool = False,
        reset_network: bool = True,
        master_dss_path: Optional[pathlib.Path] = None,
    ) -> Dict[str, float]:
        """
        Chromosome evaluation flow (OpenDSS InvControl version):

          1) optionally switch network via master_dss_path
          2) optionally reset (compile from scratch)
          3) apply SVR steps (uniform or per group)
          4) insert InvControl Volt-Var for all PVs (New ... only)
          5) executar_24h() -> extract KPIs/series (bus voltages, PV P/Q, losses, etc.)

        Returns a small dict of key KPIs that you typically use for fitness (from OpenDSS extraction):
          - NbarrasViol_max
          - FluxoReverso_max_kW
          - CargTrafo_max_pct
          - EnergyLosses_kWh
        """
        if master_dss_path is not None:
            self.set_dss_master_path(master_dss_path)

        if reset_network:
            self.iniciar_rede()

        # Apply SVR steps
        if self.SVR_RegGroups:
            if steps_by_group is None and steps_all_groups is not None:
                steps_by_group = {g: int(steps_all_groups) for g in self.SVR_RegGroups.keys()}
            if steps_by_group:
                self.apply_vref_steps_by_group(steps_by_group=steps_by_group, step_pct=step_pct)

        # Insert Volt-Var control after SVR changes
        self.inserir_invcontrol_voltvar_todos_pvs(v2_pu=v2_pu, v4_pu=v4_pu, q_pu=q_pu)

        # Run 24h and extract (OpenDSS)
        self.executar_24h(controlmode=controlmode, plot=plot)
        """
        print(f"NbarrasViol_max:, {float(max(self.PerfilBusesViol))} "),
        print(f"FluxoReverso_max_kW:, {float(max(self.PerfilReverseFlow))} "),
        print(f"CargTrafo_max_pct:, {float(max(self.PerfilCargamentoTrafo))} "),
        print(f"EnergyLosses_kWh:, {float(max(self.EnergyLosses_kWh))} "),
        print(f"ReacrivePower:, {float(max(self.PerfilPV_Q_kvar))} "),
        """

        return {
            "NbarrasViol_max": float(max(self.PerfilBusesViol)) if self.PerfilBusesViol else 0.0,
            "FluxoReverso_max_kW": float(max(self.PerfilReverseFlow)) if self.PerfilReverseFlow else 0.0,
            "CargTrafo_max_pct": float(max(self.PerfilCargamentoTrafo)) if self.PerfilCargamentoTrafo else 0.0,
            "EnergyLosses_kWh": float(self.EnergyLosses_kWh) if self.EnergyLosses_kWh is not None else 0.0,
        }


    
    # =========================================================
    # Export results of the LAST simulated scenario (DataFrames per hour)
    # =========================================================
    def export_simulation_results(
        self,
        scenario_tag: str = "scenario",
        output_dir: Optional[pathlib.Path] = None,
        overwrite: bool = False,
    ) -> pathlib.Path:
        """
        Export the most important result tables (24h) created by BaseData into CSV files.

        Files exported (when available):
          - summary_24h.csv            -> self.Data
          - voltages_buses_pu.csv      -> self.DF_TensionBarras
          - pv_pq_24h.csv              -> self.DF_PV_PQ
          - svr_taps_24h.csv           -> self.DF_SVR_Taps_Phase
          - svr_vreg_24h.csv           -> self.DF_SVR_Vreg_Phase (if exists)
          - meta.txt                   -> key scalar metrics and configuration

        Output location:
          - Default: <folder_of_DSS_master>/Resultados_BaseData/<scenario_tag>_<timestamp>/
          - If overwrite=True: <folder_of_DSS_master>/Resultados_BaseData/<scenario_tag>/

        Returns:
          Path to the created folder.
        """
        master_dir = self.dss_master_path.resolve().parent
        base_dir = pathlib.Path(output_dir).resolve() if output_dir is not None else (master_dir / "Resultados_BaseData").resolve()
        base_dir.mkdir(parents=True, exist_ok=True)

        if overwrite:
            run_dir = (base_dir / scenario_tag).resolve()
        else:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            run_dir = (base_dir / f"{scenario_tag}_{ts}").resolve()

        run_dir.mkdir(parents=True, exist_ok=True)

        # Export DataFrames
        if self.Data is not None:
            self.Data.to_csv(run_dir / "summary_24h.csv", index=False)

        if self.DF_TensionBarras is not None:
            self.DF_TensionBarras.to_csv(run_dir / "voltages_buses_pu.csv", index=True)

        if self.DF_PV_PQ is not None:
            self.DF_PV_PQ.to_csv(run_dir / "pv_pq_24h.csv", index=True)

        if self.DF_SVR_Taps_Phase is not None:
            self.DF_SVR_Taps_Phase.to_csv(run_dir / "svr_taps_24h.csv", index=True)

        if hasattr(self, "DF_SVR_Vreg_Phase") and (self.DF_SVR_Vreg_Phase is not None):
            self.DF_SVR_Vreg_Phase.to_csv(run_dir / "svr_vreg_24h.csv", index=True)

        # Export meta information
        meta_lines = []
        meta_lines.append(f"DSS_master_path: {self.dss_master_path.resolve()}")
        meta_lines.append(f"Voltage_limits_pu: [{self.vmin_limit_pu}, {self.vmax_limit_pu}]")
        meta_lines.append(f"MV_kV_range: [{self.mv_kv_min}, {self.mv_kv_max}]")
        meta_lines.append(f"SVR_groups: {getattr(self, 'SVR_GroupOrder', [])}")
        meta_lines.append(f"NbarrasViol_unique_24h: {getattr(self, 'NbarrasViol_unique_24h', None)}")
        meta_lines.append(f"NbarrasViol_severity_bus_hours: {getattr(self, 'NbarrasViol_severity_bus_hours', None)}")
        meta_lines.append(f"EnergyLosses_kWh: {getattr(self, 'EnergyLosses_kWh', None)}")
        try:
            # Signed power at substation is stored in PerfilReverseFlow in v3+
            pmin = min(self.PerfilReverseFlow) if getattr(self, "PerfilReverseFlow", None) else None
            meta_lines.append(f"Min_Substation_P_kW: {pmin}")
        except Exception:
            pass

        (run_dir / "meta.txt").write_text("\n".join(meta_lines) + "\n", encoding="utf-8")

        return run_dir


# =========================================================
    # Plotting delegation (external plotter)
    # =========================================================
    def _get_plotter(self):
        if self._plotter is None:
            from BaseDataPlotter_SVR import BaseDataPlotterSVR
            self._plotter = BaseDataPlotterSVR(self)
        return self._plotter

    def plot_requested(
        self,
        plot_voltage_buses: bool = True,
        plot_power_substation: bool = True,
        plot_losses: bool = True,
        plot_reverse_flow: bool = True,
        plot_trafo_loading: bool = True,
        plot_pv_total: bool = True,
        plot_pv_per_element: bool = True,
        plot_svr_taps_phase: bool = True,
        plot_svr_taps_group: bool = False,
        plot_svr_vreg_phase: bool = False,
        plot_svr_vreg_group: bool = False,
    ) -> None:
        if not self.enable_plots:
            return
        p = self._get_plotter()
        if plot_voltage_buses:
            p.plot_voltage_profiles_all_buses()
        if plot_power_substation:
            p.plot_power_profiles_substation()
        if plot_losses:
            p.plot_losses_profile()
        if plot_reverse_flow:
            p.plot_reverse_flow_profile()
        if plot_trafo_loading:
            p.plot_trafo_loading_profile()
        if plot_pv_total:
            p.plot_pv_total_injection_profile()
        if plot_pv_per_element:
            p.plot_pv_systems_pq_profiles()
        if plot_svr_taps_phase:
            p.plot_svr_taps_phase_24h()
        if plot_svr_taps_group:
            p.plot_svr_taps_group_24h()
        if plot_svr_vreg_phase:
            p.plot_svr_vreg_phase_24h()
        if plot_svr_vreg_group:
            p.plot_svr_vreg_group_24h()


if __name__ == "__main__":
    import os

    script_path = pathlib.Path(os.path.dirname(os.path.abspath(__file__))).resolve()

    DSS_34VR = script_path.joinpath("../feeders", "34Bus_VR", "ieee34Mod3_3Controles.dss")
    DSS_CSO = script_path.joinpath("../feeders", "RCSO1307", "DU_1_Master_391_CSO_RCSO1307.dss")

    DSS_PATH = DSS_CSO if DSS_CSO.exists() else DSS_34VR

    base = BaseDataSVR(
        dss_master_path=DSS_PATH,
        enable_cenario_gd_redirect=True,
        cenario_gd_filename="cenario_GD.dss",
        enable_plots=True,
        vpu_limits_pu=(0.96, 1.03),
    )

    # Baseline run (natural state)
    base.run_initial_state(plot=False, controlmode="STATIC", reset_network=True)
    print("SVR groups detected:", base.SVR_GroupOrder)
    print("Chromosome length for GA:", base.get_chromosome_length())
    print("Gene names:", base.get_gene_names())

    # Build example chromosome: steps (0..-7) per group + [V2, V4, Q]
    n = len(base.SVR_GroupOrder)
    steps = []
    if n >= 1:
        steps.append(-1)
    if n >= 2:
        steps.append(-2)
    for _ in range(max(0, n - len(steps))):
        steps.append(0)

    chromosome = steps + [0.96, 1.03, 0.50]
    print("\\nExample chromosome:", chromosome)

    # Evaluate with OpenDSS InvControl
    k_inv = base.evaluate_chromosome(
        chromosome=chromosome,
        engine="invcontrol",
        reset_network=True,
        controlmode="STATIC",
        plot=True,
    )
    print("\\n=== KPIs (OpenDSS InvControl) ===")
    for k, v in k_inv.items():
        print(f"{k}: {v}")

    # Export results of this example run
    out_folder = base.export_simulation_results(scenario_tag="example_invcontrol", overwrite=False)
    print("\nResults exported to:", out_folder)
"""
    # Evaluate with PyConsensus (optional)
    try:
        k_con = base.evaluate_chromosome(
            chromosome=chromosome,
            engine="pyconsensus",
            reset_network=True,
            controlmode="STATIC",
            plot=False,
        )
        print("\\n=== KPIs (PyConsensus T2) ===")
        for k, v in k_con.items():
            print(f"{k}: {v}")
    except Exception as e:
        print("\\nPyConsensus run skipped/failed:", e)
        """


