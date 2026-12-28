"""What the two reports take as given: bikeways that are finished or under construction, and nothing else.

The City's project tracker (MoPed) calls a project "Active" at any point between a first study and the start of
construction. That says little about whether or when it gets built: 1% of active bikeway projects show a finish date.
So the reports treat an active project like any other unbuilt street. Trails still in design or preliminary engineering
get the same treatment. The site's own ranking is separate and still counts both as funded (``facility_funded_pipeline``).
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

from atx_bike.config import StudyConfig, load_config

UNDER_WAY = ("Complete", "Construction")


def underway_edges(cfg: StudyConfig | None = None, *, force: bool = False) -> pd.DataFrame:
    """Per street piece (index ``edge_id``): ``facility_underway`` and ``lts_underway``, once construction now going on is
    finished; and ``active_project``, the name of a City project listed there as active, for information only."""
    from atx_bike.analysis.prioritize_existing import TIER_RANK, load_moped_projects, match_moped_projects
    from atx_bike.network.lts import score_dataframe_lts

    cfg = cfg or load_config()
    f = cfg.outputs_dir / "packages" / "underway.parquet"
    if f.exists() and not force:
        return pd.read_parquet(f)
    e = gpd.read_parquet(cfg.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(cfg.metric_crs)
    m = load_moped_projects(cfg)
    act = match_moped_projects(e, m[m["phase"] == "Active"].reset_index(drop=True))
    t = match_moped_projects(e, m[m["phase"].isin(UNDER_WAY)].reset_index(drop=True))
    trail = e["trail_build_status"].fillna("").astype(str).str.upper().eq("CONSTRUCTION")
    best = [max(a, b, key=TIER_RANK.get) for a, b in zip(e["facility_built_today"], t["tier_funded"])]
    e["facility_underway"] = pd.Series(best, index=e.index).mask(trail, "separated")
    e["lts_underway"] = score_dataframe_lts(e, facility_col="facility_underway")
    e["active_project"] = act["project_name"].where(act["tier_funded"] != "none")
    out = e.drop_duplicates("edge_id").set_index("edge_id")[["facility_underway", "lts_underway", "active_project"]]
    f.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(f)
    return out
