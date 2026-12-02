#!/usr/bin/env python3
"""Run plan-blind uniform ~3-4 block street-segment scoring across all of Austin."""

from __future__ import annotations

from atx_bike.analysis.segment_grid_scorer import run_segment_grid_scoring
from atx_bike.config import load_config


def main() -> None:
    cfg = load_config()
    run_segment_grid_scoring(cfg)


if __name__ == "__main__":
    main()
