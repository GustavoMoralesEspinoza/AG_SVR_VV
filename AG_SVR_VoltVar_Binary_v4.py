# -*- coding: utf-8 -*-
"""
AG_SVR_VoltVar_Binary.py

Genetic Algorithm (GA) to tune:
  1) SVR/RegControl Vref steps per regulator group (monophase groups like creg1a/b/c -> creg1)
  2) Volt-Var curve parameters: V2, V4, Q

Chromosome (binary):
  - Each gene is 3 bits -> integer in [0..7]
  - First N genes: SVR step codes per group (0..7) -> real step = -code (0..-7)
  - Last 3 genes:
      * V2_code (0..7) -> V2 = deadband_low - 0.01*V2_code
      * V4_code (0..7) -> V4 = deadband_high + 0.01*V4_code
      * Q_code  (0..7) -> Q  = 0.07*Q_code  (BaseData will cap by PF>=0.9 internally)

Fitness (minimize):
  - Main objective: minimize mean(|PV Total Q|) over 24h (kVAr)
  - Constraint: no voltage violations (NbarrasViol_max == 0). If violations exist, apply penalty.

Fast-skip / hard-penalty rules (to save time and avoid unstable simulations):
  - If any SVR code == 0 (step 0): hard penalty (skip simulation)  [requested: avoid "tension de referencia 0" cases]
  - If any SVR code >= 5 (steps -5..-7): hard penalty (skip simulation)

Plots:
  - Baseline network plots (BaseData.run_initial_state)
  - Best solution plots (BaseData.evaluate_chromosome with plot=True)
  - GA evolution plots: Best iteration, Best global, Median iteration
  - Best Volt-Var curve plot (6 points)

NOTE:
  This script does NOT modify Base_Data_SVR_VV_GA_ready.py.
  It imports BaseDataSVR from that file.

Author: (Gustavo project)
"""

from __future__ import annotations

import os
import math
import random
import pathlib
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import matplotlib.pyplot as plt

# Import your BaseData "engine"
from Base_Data_SVR_VV_GA_ready_v4_export import BaseDataSVR


# -------------------------
# Plot style (similar vibe to BaseData plots)
# -------------------------
def _apply_plot_style():
    plt.rcParams["font.family"] = "Times New Roman"
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.alpha"] = 0.25
    plt.rcParams["axes.titlesize"] = 14
    plt.rcParams["axes.labelsize"] = 12
    plt.rcParams["legend.fontsize"] = 10


@dataclass
class GAConfig:
    population_size: int = 20
    generations: int = 20
    crossover_rate: float = 0.9
    mutation_rate: float = 0.01  # per-bit flip probability
    elitism: bool = True
    seed: int = 1234

    # Evaluation engine: "invcontrol" or "pyconsensus"
    engine: str = "invcontrol"
    controlmode: str = "STATIC"

    # Vref step percent (BaseData applies: Vnew = Vbase*(1+step_pct*step))
    step_pct: float = 0.01

    # Decode rules
    dv_pu: float = 0.01     # 0.01 pu per code step for V2/V4
    dq_step: float = 0.07   # Q per code step

    # Penalties
    penalty_invalid: float = 1e8
    penalty_sim_fail: float = 5e7
    penalty_voltage_per_bus: float = 1e5

    # Fitness weights
    w_q_mean: float = 1.0

    # Verbosity
    verbose: bool = True


class BinaryCodec3:
    """3-bit gene codec. Handles conversion between bitstring and integer gene list."""
    @staticmethod
    def int_to_bits3(x: int) -> List[int]:
        x = int(max(0, min(7, x)))
        return [(x >> 2) & 1, (x >> 1) & 1, x & 1]

    @staticmethod
    def bits3_to_int(bits: List[int]) -> int:
        if len(bits) != 3:
            raise ValueError("bits3_to_int expects exactly 3 bits.")
        b2, b1, b0 = (int(bits[0]), int(bits[1]), int(bits[2]))
        return (b2 << 2) | (b1 << 1) | b0

    @staticmethod
    def genes_to_bitlist(genes: List[int]) -> List[int]:
        out: List[int] = []
        for g in genes:
            out.extend(BinaryCodec3.int_to_bits3(g))
        return out

    @staticmethod
    def bitlist_to_genes(bits: List[int]) -> List[int]:
        if len(bits) % 3 != 0:
            raise ValueError("Bit chromosome length must be multiple of 3.")
        genes: List[int] = []
        for i in range(0, len(bits), 3):
            genes.append(BinaryCodec3.bits3_to_int(bits[i:i+3]))
        return genes

    @staticmethod
    def bitlist_to_str(bits: List[int]) -> str:
        return "".join(str(int(b)) for b in bits)

    @staticmethod
    def genes_to_str3(genes: List[int]) -> str:
        return " ".join("".join(str(b) for b in BinaryCodec3.int_to_bits3(g)) for g in genes)


class GeneticAlgorithmSVRVV:
    def __init__(self, base: BaseDataSVR, cfg: GAConfig):
        self.base = base
        self.cfg = cfg

        random.seed(cfg.seed)
        np.random.seed(cfg.seed)

        # Determine chromosome structure from network (SVR groups + 3 VV genes)
        self.base.iniciar_rede()
        self.group_order: List[str] = list(self.base.SVR_GroupOrder)
        self.n_groups: int = len(self.group_order)
        self.n_genes: int = self.n_groups + 3  # (SVR groups) + (V2,V4,Q)
        self.n_bits: int = 3 * self.n_genes

        # Cache to avoid rerunning repeated chromosomes
        self._fitness_cache: Dict[str, float] = {}

        # History for plots
        self.hist_best_iter: List[float] = []
        self.hist_best_global: List[float] = []
        self.hist_median: List[float] = []

        # Best solution tracking
        self.best_bits: Optional[List[int]] = None
        self.best_fitness: float = float("inf")
        self.best_decoded: Optional[Dict[str, object]] = None

    # -------------------------
    # Decoding: binary genes -> real inputs for BaseData
    # -------------------------
    def decode(self, bits: List[int]) -> Dict[str, object]:
        genes = BinaryCodec3.bitlist_to_genes(bits)

        svr_codes = genes[:self.n_groups]
        v2_code, v4_code, q_code = genes[-3], genes[-2], genes[-1]

        # SVR steps: code -> step = -code
        steps = [-int(c) for c in svr_codes]

        # VV conversions use BaseData deadband values
        db_low = float(self.base.vv_deadband_low_pu)
        db_high = float(self.base.vv_deadband_high_pu)

        v2 = db_low - self.cfg.dv_pu * float(v2_code)
        v4 = db_high + self.cfg.dv_pu * float(v4_code)
        q = self.cfg.dq_step * float(q_code)

        return {
            "genes": genes,
            "genes_bin": BinaryCodec3.genes_to_str3(genes),
            "svr_codes": svr_codes,
            "svr_steps": steps,
            "v2_code": v2_code,
            "v4_code": v4_code,
            "q_code": q_code,
            "V2": v2,
            "V4": v4,
            "Q": q,
        }

    # -------------------------
    # Constraint-based fast skipping (no simulation)
    # -------------------------
    def _is_hard_invalid(self, decoded: Dict[str, object]) -> Tuple[bool, str]:
        """
        Fast-skip invalid chromosomes (do NOT simulate) to avoid wasting time and to prevent
        OpenDSS "MAX CONTROL ITERATIONS EXCEEDED" for extreme/unstable settings.

        Rules (hard penalties):
          - SVR genes (if any SVR groups exist):
              * any SVR code == 0   -> invalid (step 0)
              * any SVR code >= 5   -> invalid (steps -5..-7)
          - Volt-Var genes:
              * V2_code in {0, 1}   -> invalid (knee too close to deadband, very steep slope)
              * V4_code in {0, 1}   -> invalid (knee too close to deadband, very steep slope)
        """
        # SVR codes rules only apply if there are SVR groups
        if self.n_groups > 0:
            svr_codes: List[int] = list(decoded["svr_codes"])  # type: ignore
            if any(c == 0 for c in svr_codes):
                return True, "SVR code 0 detected (step 0)."
            if any(c >= 5 for c in svr_codes):
                return True, "SVR code >=5 detected (steps -5..-7)."

        # Volt-Var knee codes (avoid codes 0/1 that often cause max-control-iterations issues)
        v2_code = int(decoded.get("v2_code", 0))
        v4_code = int(decoded.get("v4_code", 0))
        if v2_code in (0, 1):
            return True, "V2_code in {0,1} (too close to deadband)."
        if v4_code in (0, 1):
            return True, "V4_code in {0,1} (too close to deadband)."

        return False, ""

    # -------------------------
    # Fitness
    # -------------------------
    def fitness(self, bits: List[int]) -> float:
        key = BinaryCodec3.bitlist_to_str(bits)
        if key in self._fitness_cache:
            return self._fitness_cache[key]

        print(bits)
        decoded = self.decode(bits)

        hard_invalid, reason = self._is_hard_invalid(decoded)
        if hard_invalid:
            f = float(self.cfg.penalty_invalid)
            self._fitness_cache[key] = f
            return f

        # Build the "real" chromosome for BaseData: [steps..., V2, V4, Q]
        real_chrom = list(decoded["svr_steps"]) + [float(decoded["V2"]), float(decoded["V4"]), float(decoded["Q"])]
        print(real_chrom)

        try:
            # IMPORTANT: plot=False for speed inside GA
            kpis = self.base.evaluate_chromosome(
                chromosome=real_chrom,
                engine=self.cfg.engine,
                controlmode=self.cfg.controlmode,
                plot=False,
                reset_network=True,
                step_pct=self.cfg.step_pct,
            )

            # Constraint / penalty from voltage violations
            n_viol = float(kpis.get("NbarrasViol_unique_24h", 0.0))
            n_sev = float(kpis.get("NbarrasViol_severity_bus_hours", 0.0))

            # Objective: minimize reactive power injected during PV generation hours.
            # Requested window: matrix positions [7]..[18] (inclusive) => Python slice [7:19]
            q_series = getattr(self.base, "PerfilPV_Q_kvar", None)
            if q_series and len(q_series) == 24:
                q_arr = np.abs(np.array(q_series, dtype=float))
                q_sum_gen = float(np.sum(q_arr[7:19]))
            else:
                q_sum_gen = 0.0
            print("val_fitness", q_sum_gen, n_viol)

            # Fitness = Q_sum_gen + penalty if violations
            f = self.cfg.w_q_mean * q_sum_gen + self.cfg.penalty_voltage_per_bus * max(0.0, n_viol)

        except Exception:
            f = float(self.cfg.penalty_sim_fail)

        self._fitness_cache[key] = f
        return f

    # -------------------------
    # GA operators
    # -------------------------
    def _random_individual(self) -> List[int]:
        # Create random genes in [0..7], then to bits.
        # SVR genes: we bias to 1..4 (valid region) to reduce wasted computation.
        genes: List[int] = []
        for i in range(self.n_groups):
            genes.append(random.randint(1, 4))  # 1..4 -> steps -1..-4
        # VV genes can be fully random in 0..7
        genes.append(random.randint(2, 7))  # V2 code (avoid 0/1 for stability)
        genes.append(random.randint(2, 7))  # V4 code (avoid 0/1 for stability)
        genes.append(random.randint(0, 7))  # Q code
        return BinaryCodec3.genes_to_bitlist(genes)

    def _one_point_crossover(self, p1: List[int], p2: List[int]) -> Tuple[List[int], List[int]]:
        if random.random() > self.cfg.crossover_rate:
            return p1[:], p2[:]
        pt = random.randint(1, self.n_bits - 1)
        c1 = p1[:pt] + p2[pt:]
        c2 = p2[:pt] + p1[pt:]
        return c1, c2

    def _mutate(self, bits: List[int]) -> List[int]:
        out = bits[:]
        for i in range(len(out)):
            if random.random() < self.cfg.mutation_rate:
                out[i] = 1 - out[i]
        return out

    # -------------------------
    # Run GA
    # -------------------------
    def run(self) -> Dict[str, object]:
        # Population init
        pop: List[List[int]] = [self._random_individual() for _ in range(self.cfg.population_size)]

        for gen in range(self.cfg.generations):
            fits = [self.fitness(ind) for ind in pop]

            # Stats
            best_idx = int(np.argmin(fits))
            best_iter = float(fits[best_idx])
            med_iter = float(np.median(fits))

            # Global best update
            if best_iter < self.best_fitness:
                self.best_fitness = best_iter
                self.best_bits = pop[best_idx][:]
                self.best_decoded = self.decode(self.best_bits)

                if self.cfg.verbose:
                    d = self.best_decoded
                    print(f"\n[GEN {gen}] New global best fitness = {self.best_fitness:.6f}")
                    print("  Genes (bin):", d["genes_bin"])
                    print("  Genes (dec):", d["genes"])
                    print("  SVR codes   :", d["svr_codes"], "-> steps:", d["svr_steps"])
                    print("  V2,V4,Q     :", f"{d['V2']:.4f}", f"{d['V4']:.4f}", f"{d['Q']:.4f}")
                    # Verify voltage violation metrics for this best chromosome
                    real_chrom = list(d["svr_steps"]) + [float(d["V2"]), float(d["V4"]), float(d["Q"])]
                    try:
                        kk = self.base.evaluate_chromosome(
                            chromosome=real_chrom,
                            engine=self.cfg.engine,
                            controlmode=self.cfg.controlmode,
                            plot=False,
                            reset_network=True,
                            step_pct=self.cfg.step_pct,
                        )
                        print("  Unique buses (24h):", kk.get("NbarrasViol_unique_24h", None))
                        print("  Severity (bus-hours):", kk.get("NbarrasViol_severity_bus_hours", None))
                    except Exception:
                        print("  (Could not verify violation metrics)")

            self.hist_best_iter.append(best_iter)
            self.hist_best_global.append(float(self.best_fitness))
            self.hist_median.append(med_iter)

            if self.cfg.verbose:
                print(f"[GEN {gen}] best_iter={best_iter:.6f}  median={med_iter:.6f}  best_global={self.best_fitness:.6f}")

            # Selection (tournament)
            def tournament_select(k: int = 3) -> List[int]:
                cand_idx = random.sample(range(len(pop)), k)
                cand_idx.sort(key=lambda i: fits[i])
                return pop[cand_idx[0]][:]

            new_pop: List[List[int]] = []

            # Elitism (keep best of this generation)
            if self.cfg.elitism:
                new_pop.append(pop[best_idx][:])

            while len(new_pop) < self.cfg.population_size:
                p1 = tournament_select(3)
                p2 = tournament_select(3)
                c1, c2 = self._one_point_crossover(p1, p2)
                c1 = self._mutate(c1)
                c2 = self._mutate(c2)
                new_pop.append(c1)
                if len(new_pop) < self.cfg.population_size:
                    new_pop.append(c2)

            pop = new_pop

        return {
            "best_fitness": self.best_fitness,
            "best_bits": self.best_bits,
            "best_decoded": self.best_decoded,
            "history": {
                "best_iter": self.hist_best_iter,
                "best_global": self.hist_best_global,
                "median": self.hist_median,
            }
        }

    # -------------------------
    # Plots
    # -------------------------
    def plot_evolution(self):
        _apply_plot_style()
        x = np.arange(len(self.hist_best_iter))

        plt.figure()
        plt.plot(x, self.hist_best_iter, label="Best Iteration Fitness")
        plt.plot(x, self.hist_best_global, label="Best Global Fitness")
        plt.plot(x, self.hist_median, label="Median Iteration Fitness")
        plt.xlabel("Generation")
        plt.ylabel("Fitness")
        plt.title("GA Convergence")
        plt.legend()
        plt.tight_layout()
        plt.show()

    def plot_best_voltvar_curve(self):
        if self.best_decoded is None:
            return
        _apply_plot_style()

        v2 = float(self.best_decoded["V2"])
        v4 = float(self.best_decoded["V4"])
        q = float(self.best_decoded["Q"])

        # Use BaseData's curve builder (6 points)
        x, y = self.base.build_voltvar_curve_6pts(v2_pu=v2, v4_pu=v4, q_pu=q)

        plt.figure()
        plt.plot(x, y, marker="o")
        plt.xlabel("Voltage (pu)")
        plt.ylabel("Q ratio (|Q|/P)")
        plt.title("Best Volt-Var Curve (6 points)")
        plt.tight_layout()
        plt.show()


def _default_dss_path() -> pathlib.Path:
    """Edit here to point to your feeder master file."""
    script_path = pathlib.Path(os.path.dirname(os.path.abspath(__file__))).resolve()
    DSS_34VR = script_path.joinpath("../feeders", "34Bus_VR", "ieee34Mod3_3Controles.dss")
    DSS_CSO = script_path.joinpath("../feeders", "RCSO1307", "DU_1_Master_391_CSO_RCSO1307.dss")
    return DSS_CSO if DSS_CSO.exists() else DSS_34VR


if __name__ == "__main__":
    # -------------------------
    # User settings
    # -------------------------
    DSS_PATH = _default_dss_path()

    cfg = GAConfig(
        population_size=10,
        generations=10,
        crossover_rate=0.9,
        mutation_rate=0.01,
        elitism=True,
        seed=2025,
        engine="invcontrol",   # or "pyconsensus"
        verbose=True,
    )

    # BaseData instance (enable_plots=True so baseline/best can plot)
    base = BaseDataSVR(
        dss_master_path=DSS_PATH,
        enable_cenario_gd_redirect=True,
        cenario_gd_filename="cenario_GD.dss",
        enable_plots=True,
        vpu_limits_pu=(0.96, 1.03),
    )

    # 1) Baseline plots (requested)
    print("\n=== Baseline network run (plots ON) ===")
    base.run_initial_state(plot=True, controlmode=cfg.controlmode, reset_network=True)

    # 2) Run GA (plots OFF inside loop)
    print("\n=== Running GA ===")
    ga = GeneticAlgorithmSVRVV(base=base, cfg=cfg)
    res = ga.run()

    # 3) GA evolution plot
    ga.plot_evolution()

    # 4) Best solution: print chromosome + run with plots ON
    best_bits = res["best_bits"]
    best_dec = res["best_decoded"]
    if best_bits is None or best_dec is None:
        raise RuntimeError("GA did not produce a best solution.")

    print("\n=== Best solution (GLOBAL) ===")
    print("Genes (bin):", best_dec["genes_bin"])
    print("Genes (dec):", best_dec["genes"])
    print("SVR codes   :", best_dec["svr_codes"], "-> steps:", best_dec["svr_steps"])
    print("V2,V4,Q     :", f"{best_dec['V2']:.4f}", f"{best_dec['V4']:.4f}", f"{best_dec['Q']:.4f}")
    print("Best fitness:", res["best_fitness"])

    # Best curve plot
    ga.plot_best_voltvar_curve()

    # Evaluate the best with BaseData plots ON (requested)
    real_best = list(best_dec["svr_steps"]) + [float(best_dec["V2"]), float(best_dec["V4"]), float(best_dec["Q"])]
    print("\n=== Best solution run (BaseData plots ON) ===")
    kpis_best = base.evaluate_chromosome(
        chromosome=real_best,
        engine=cfg.engine,
        controlmode=cfg.controlmode,
        plot=True,
        reset_network=True,
        step_pct=cfg.step_pct,
    )
    print("KPIs best:", kpis_best)
