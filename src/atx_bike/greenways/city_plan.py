"""Where our projects meet the City's 2026 Local Mobility Annual Plan (LMAP).

The plan is the City's yearly list of bond-funded projects it expects to work on. The City's tracker calls far more
projects "active", so being on the plan is the better sign that the City is tied to a project. It is not a promise:
some projects stay on the plan for years. This file only labels. ``funded`` decides which City projects likely have money
for protected lanes or a path, and takes those off our list.

    python -m atx_bike.greenways.city_plan          downloads the plan, writes research/mobility_plan_2026.{geojson,csv}
    python -m atx_bike.greenways.city_plan fresh    the same, with a new download

The City's working notes on each project name residents and staff, so they are not copied into our files.
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.config import load_config
from atx_bike.ingest.arcgis import download_arcgis_layer

ROOT = Path(__file__).resolve().parents[3]
RESEARCH = ROOT / "research"
CFG = load_config()
RAW = CFG.raw_dir / "coa" / "mobility_plan"
SERVER = "https://services.arcgis.com/0L95CJ0VTaxqcmED/arcgis/rest/services"
LINES = RESEARCH / "mobility_plan_2026.geojson"
TABLE = RESEARCH / "mobility_plan_2026.csv"
MILE = 1609.344
# file: service, layer, name column
LAYERS = {"bikeways_2026": ("MAP_2026_Projects", 0, "project_name"), "safety_2026": ("MAP_2026_Projects", 7, "project_name"),
          "bikeways_2025": ("MAP_2025_Projects", 0, "PROJECT_NAME"), "bikeways_2024": ("MAP_Bikeways_2024", 0, "PROJECT_NAME")}
# the City tracker's words, and ours
PHASE = {"Complete": "It is finished", "Construction": "It is under construction", "Active": "It is in planning or design", "Potential": "Work has not started", "On hold": "It is on hold"}
DESIGN = {"Bike Lane - Protected One-Way": "protected lanes", "Bike Lane - Protected Two-Way": "a two-way protected lane", "Bike Lane - Buffered": "buffered lanes", "Bike Lane": "painted lanes",
          "Neighborhood Bikeway": "a neighborhood bikeway", "Trail - Shared Use Path (Paved)": "a shared path", "Trail - Shared Use Path (Paved One-Way Bike)": "a path on each side"}


def layer(key: str, fresh: bool = False) -> gpd.GeoDataFrame:
    service, n, col = LAYERS[key]
    f = RAW / f"{key}.parquet"
    download_arcgis_layer(SERVER, service, n, f, force=fresh)
    g = gpd.read_parquet(f).to_crs(CFG.metric_crs)
    g = g[g.geometry.notna() & ~g.geometry.is_empty]
    return gpd.GeoDataFrame({"name": g[col].astype(str).str.split().str.join(" ").str.replace(r"_Bike Route \d+$", "", regex=True)}, geometry=g.geometry.values, crs=g.crs)


def tracker() -> gpd.GeoDataFrame:
    m = gpd.read_parquet(ROOT / "data/raw/coa/aaa_moped_lines.parquet").to_crs(CFG.metric_crs)
    m = m[m.geometry.notna() & ~m.geometry.is_empty]
    return m.assign(done=pd.to_datetime(m["substantial_completion_date"], unit="ms", errors="coerce"))


def phase(g, m: gpd.GeoDataFrame, name: str = "", program: str = "bikeways") -> tuple[str, str, str]:
    """Phase, design and finish date of the tracker entry that covers most of g. Entries with the same name win.
    A safety project only gets a design from its own entry: a bike lane beside it in the tracker is another project."""
    near = g.buffer(18)
    h = m[m.intersects(near)]
    h = h.assign(on=h.geometry.intersection(near).length)
    h = h[h["on"] > 0.3 * np.minimum(h.length, g.length)]
    same = h[h["project_name"].astype(str).str.split().str.join(" ").str.replace(r"_Bike Route \d+$", "", regex=True) == name]
    if program == "safety" and not len(same):
        return "", "", ""
    h = same if len(same) else h[~h["component_name_full"].astype(str).str.contains("Shared Street|Unpaved|Bridge")]
    if not len(h):
        return "", "", ""
    h = h[h["project_id"] == h.groupby("project_id")["on"].sum().idxmax()] if not len(same) else h
    p = h.groupby("current_phase_name_simple")["on"].sum().idxmax()
    q = h[h["current_phase_name_simple"] == p]
    done = q["done"].max() if p == "Complete" else pd.NaT
    return p, q.groupby("component_name_full")["on"].sum().idxmax(), "" if pd.isna(done) else f"{done:%Y-%m}"


def build(fresh: bool = False) -> gpd.GeoDataFrame:
    m, rows = tracker(), []
    old = {y: shapely.buffer(layer(f"bikeways_{y}", fresh).union_all(), 25) for y in (2024, 2025)}
    for key, program in (("bikeways_2026", "bikeways"), ("safety_2026", "safety")):
        for name, q in layer(key, fresh).groupby("name"):
            g = shapely.line_merge(shapely.union_all(q.geometry.values))
            p, design, done = phase(g, m, name, program)
            since = next((y for y in (2024, 2025) if program == "bikeways" and g.intersection(old[y]).length > 0.5 * g.length), 2026 if program == "bikeways" else "")
            rows.append(dict(name=name, program=program, miles=round(g.length / MILE, 2), on_plan_since=since, phase=p, design=design, finished=done, geometry=g))
    d = gpd.GeoDataFrame(rows, crs=CFG.metric_crs)
    LINES.unlink(missing_ok=True)
    d.assign(geometry=d.geometry.simplify(2)).to_crs(4326).to_file(LINES, driver="GeoJSON", COORDINATE_PRECISION=5)
    d.drop(columns="geometry").to_csv(TABLE, index=False)
    return d


class Plan:
    """Answers: is this street on the City's plan, and how far along is it?"""

    def __init__(self):
        self.d = gpd.read_file(LINES).to_crs(CFG.metric_crs)
        self.m = tracker()

    def __call__(self, g, least: float = 0.25) -> dict | None:
        """The plan's projects on g, if they cover enough of it: the longest one's name, design and phase, and the share they cover together."""
        rows = []
        for r in self.d[self.d.intersects(g.buffer(15))].itertuples():
            on = g.intersection(r.geometry.buffer(18))
            if on.length > 0.05 * g.length:                                        # not just a street it crosses
                rows.append((r.program == "bikeways", on.length, r, on))
        if any(x[0] for x in rows):
            rows = [x for x in rows if x[0]]                                       # a bikeway says more than a safety project
        share = shapely.union_all([x[3] for x in rows]).length / g.length if rows else 0
        if share < least:
            return None
        _, _, r, on = max(rows, key=lambda x: x[1])
        p, design, done = phase(on, self.m, r.name, r.program)
        return dict(name=r.name, program=r.program, share=share, since=r.on_plan_since, phase=p, design=design, done=done)


def sentence(x: dict | None, off_street: bool = False) -> str:
    """What the City plans on a street, for a map card. Empty when the street is not on the plan."""
    if not x:
        return ""
    what = DESIGN.get(x["design"], "")
    if x["program"] == "safety" and not what:
        return "The City's 2026 mobility plan has a safety project on this street. The two could be built together."
    part = x["share"] < 0.8
    say = f"{'Partly on' if part else 'On'} the City's 2026 mobility plan{', as ' + what if what else ''}. {PHASE.get(x['phase'], 'The tracker gives no status')}."
    if part and x["phase"] == "Complete":
        say = say.replace("It is", "That part is")
    if off_street and "lane" in what:
        say += " If lanes fit in the street after all, it would cost about a tenth as much."
    return say


if __name__ == "__main__":
    t = build("fresh" in sys.argv[1:])
    b = t[t["program"] == "bikeways"]
    print(f"{len(b)} bikeway projects, {shapely.union_all(b.geometry.values).length / MILE:.1f} miles; {len(t) - len(b)} safety projects")
    print(b.groupby("phase").agg(projects=("name", "size"), miles=("miles", "sum")).to_string())
    print(b.groupby("on_plan_since").size().to_dict())
    print(b[b["phase"] == "Complete"][["name", "miles", "on_plan_since", "finished"]].to_string())
