#!/usr/bin/env python3
"""Run Built-Today (All Ages and Abilities Bicycle Priority Network) baseline, 4-stage benchmarks, plain-English audit v2, and AAA project prioritization."""

from __future__ import annotations

from atx_bike.analysis.prioritize_existing import run_existing_network_prioritization
from atx_bike.config import load_config


def main() -> None:
    cfg = load_config()
    run_existing_network_prioritization(cfg)


if __name__ == "__main__":
    main()
