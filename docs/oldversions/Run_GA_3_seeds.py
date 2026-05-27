# -*- coding: utf-8 -*-
"""
Run_GA_3_seeds.py

Wrapper script to execute the GA 3 times with different seeds:
  2024, 2025, 2026

Imports:
  - GAConfig, GeneticAlgorithmSVRVV, BinaryCodec3, _default_dss_path from AG_SVR_VoltVar_Binary_v3.py
  - BaseDataSVR from Base_Data_SVR_VV_GA_ready_v3.py

Prints the best fitness and chromosome for each seed.
"""

from __future__ import annotations

import pathlib
from typing import Dict, Any, List

from AG_SVR_VoltVar_Binary_v3 import GAConfig, GeneticAlgorithmSVRVV, BinaryCodec3, _default_dss_path
from Base_Data_SVR_VV_GA_ready_v4 import BaseDataSVR


def run_one(seed: int, dss_path: pathlib.Path) -> Dict[str, Any]:
    cfg = GAConfig(
        population_size=20,
        generations=20,
        crossover_rate=0.9,
        mutation_rate=0.01,
        elitism=True,
        seed=seed,
        engine="invcontrol",   # change to "pyconsensus" when ready
        verbose=True,
    )

    base = BaseDataSVR(
        dss_master_path=dss_path,
        enable_cenario_gd_redirect=True,
        cenario_gd_filename="cenario_GD.dss",
        enable_plots=False,
        vpu_limits_pu=(0.96, 1.03),
    )

    ga = GeneticAlgorithmSVRVV(base=base, cfg=cfg)
    res = ga.run()

    best_bits = res["best_bits"]
    best_dec = res["best_decoded"]

    best_bits_str = BinaryCodec3.bitlist_to_str(best_bits) if best_bits is not None else None
    best_genes_bin = best_dec["genes_bin"] if best_dec else None
    best_genes_dec = best_dec["genes"] if best_dec else None

    return {
        "seed": seed,
        "best_fitness": res["best_fitness"],
        "best_bits_str": best_bits_str,
        "best_genes_bin": best_genes_bin,
        "best_genes_dec": best_genes_dec,
        "best_decoded": best_dec,
        "history": res["history"],
    }


if __name__ == "__main__":
    dss_path = _default_dss_path()

    seeds = [2024, 2025, 2026]
    results: List[Dict[str, Any]] = []

    print("=== Running GA for 3 seeds ===")
    print("DSS_PATH:", dss_path)
    print("Seeds:", seeds)

    for s in seeds:
        print("\n" + "=" * 60)
        print(f"SEED = {s}")
        r = run_one(seed=s, dss_path=dss_path)
        results.append(r)

        print("\n--- BEST (seed {}) ---".format(s))
        print("Best fitness:", r["best_fitness"])
        print("Genes (bin):", r["best_genes_bin"])
        print("Genes (dec):", r["best_genes_dec"])
        if r["best_decoded"] is not None:
            d = r["best_decoded"]
            print("SVR steps:", d.get("svr_steps"))
            print("V2,V4,Q:", d.get("V2"), d.get("V4"), d.get("Q"))

    print("\n" + "=" * 60)
    print("=== SUMMARY ===")
    for r in results:
        print(f"seed={r['seed']}  best_fitness={r['best_fitness']} chromosome={r['best_genes_dec']}")
