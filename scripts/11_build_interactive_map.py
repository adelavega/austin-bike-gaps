#!/usr/bin/env python3
"""Build compact interactive vector map payload and public GeoJSON layers."""

from __future__ import annotations

from atx_bike.config import load_config
from atx_bike.viz.build_interactive_map import build_interactive_map_assets


def main() -> None:
    cfg = load_config()
    build_interactive_map_assets(cfg)


if __name__ == "__main__":
    main()
