#!/usr/bin/env python3
"""Create a compact (<150 KB) JSON snapshot of Austin missing-link results for the interactive artifact."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from atx_bike.config import load_config


def main() -> None:
    cfg = load_config()
    pub_dir = cfg.outputs_dir / "public_map"
    ml_dir = cfg.outputs_dir / "missing_links"
    full = json.loads((pub_dir / "dashboard_bundle.json").read_text(encoding="utf-8"))

    # Keep crisp high-signal subsets so the standalone HTML artifact loads instantaneously
    compact = {
        "bounds": full["bounds"],
        "districts": full["districts"],
        "water": full["water"],
        # Keep every 2nd/major creek line (> 3 vertices or longer) to keep size tiny
        "creeks": full["creeks"][:450],
        "planned_aaa": full["planned_aaa"][:900],
        "barriers": full["barriers"][:70],
        "gaps": full["gaps"][:61],
        "arterials": full["arterials"][:500],
        "bias_audit": full["bias_audit"],
        "top_arterial_corridors": full["top_arterial_corridors"][:20],
        "top_safety_corridors": full["top_safety_corridors"][:20],
        "district_scorecard": (
            pd.read_csv(ml_dir / "council_district_scorecard.csv").replace({float("nan"): None}).to_dict(orient="records")
            if (ml_dir / "council_district_scorecard.csv").exists()
            else []
        ),
    }
    out = pub_dir / "artifact_data_compact.json"
    out.write_text(json.dumps(compact, separators=(",", ":")), encoding="utf-8")
    print(f"Saved {out} ({out.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
