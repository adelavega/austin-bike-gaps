#!/usr/bin/env python3
"""Run Secondary Variant: Multi-Mile Neighborhood Cycling Propensity & Propensity-Weighted Prioritization."""

from __future__ import annotations

from atx_bike.analysis.cycling_propensity import run_propensity_secondary_variant
from atx_bike.config import load_config


def main() -> None:
    cfg = load_config()
    run_propensity_secondary_variant(cfg)


if __name__ == "__main__":
    main()
