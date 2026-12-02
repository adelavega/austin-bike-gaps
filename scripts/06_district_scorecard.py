#!/usr/bin/env python3
"""Generate Austin 10-1 Council District missing-link scorecard for BAC advocacy."""

from __future__ import annotations

from atx_bike.analysis.district_summary import build_council_district_scorecard
from atx_bike.config import load_config


def main() -> None:
    cfg = load_config()
    build_council_district_scorecard(cfg)


if __name__ == "__main__":
    main()
