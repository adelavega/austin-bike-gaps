#!/usr/bin/env python3
"""Run baseline low-stress island & connectivity diagnostics across Graphs A, B, and C."""

from __future__ import annotations

from atx_bike.analysis.baseline_diagnostics import run_baseline_summary
from atx_bike.config import load_config


def main() -> None:
    cfg = load_config()
    results = run_baseline_summary(cfg)
    for mode, df in results.items():
        print(f"\n=== Baseline Low-Stress Island Summary ({mode}) ===")
        print(df.to_string(index=False))


if __name__ == "__main__":
    main()
