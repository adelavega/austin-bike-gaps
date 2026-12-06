#!/usr/bin/env python3
"""Supplementary analysis: which streets matter for long rides, which for local connectivity, which for both.

Run after ``12_run_segment_grid_scoring.py``. Pass ``--force`` to re-route the trips instead of reusing the cache.
"""

from __future__ import annotations

import sys

from atx_bike.analysis.ride_roles import run_ride_roles
from atx_bike.config import load_config


def main() -> None:
    run_ride_roles(load_config(), force_routing="--force" in sys.argv[1:])


if __name__ == "__main__":
    main()
