"""Cars a day on every street block, from the best count we have.

The network's own counts come from the state's road file. Many of them are dated 2020, the pandemic year, and those run at about
70% of what was counted at the same spots in 2015, and half of it where a road diet would fit. Some are plainly wrong: E William Cannon at S Congress had 1,231. A road
diet lives or dies on this number, so each block gets the best of these, in order:

  1. a City traffic camera at one end of the block, or close by on the same street (``CAMERA``)
  2. the state's own count, if it is dated 2022 or later
  3. the middle of the 2015 count (within 350 m on the same street) and the 2023 estimate
  4. whichever one of those two there is
  5. the old count, which also wins where it is higher than the middle in 3 or 4: a count from 2020 does not run high, and the
     2023 estimates cover only one side of some divided streets, such as Dessau

    python -m atx_bike.packages.traffic        # writes research/traffic_counts.csv

Checked against five cameras, the 2015 counts ran from 2% under to 36% over, and the 2023 estimates from 41% over to 33% under.
A sixth camera, on S 1st at Oltorf, is left out: its 12,600 (2022) is under half the 2015 count beside it. ``together.ASK`` says so.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from atx_bike.config import load_config

OUT = "research/traffic_counts.csv"
# Average of Tuesdays to Thursdays, both ways, from "Camera Traffic Counts" on data.austintexas.gov (sh59-i6y9): cars a day, year, where
CAMERA = {"W Anderson Ln (Spicewood Springs Rd to Shoal Creek Blvd)": (29_200, 2024, "west side of Shoal Creek Blvd"),
          "W 38th St (W Ave to Guadalupe St)": (24_200, 2024, "east side of Medical Pkwy"),
          "Menchaca Rd (Redd St to Gathright Cove)": (27_000, 2019, "north side of Redd St"),
          "S 1st St (Mairo St to Blue Valley Dr)": (19_800, 2019, "south side of Dittmar Rd"),
          "W Braker Ln (W Balcones Center Dr to N Mopac Service Rd)": (25_800, 2023, "west side of MoPac")}
NEAR_M = 350.0
SKIP = set("west east north south w e n s street st road rd drive dr lane ln boulevard blvd avenue ave parkway pkwy trail trl circle cir way loop cove highway hwy".split())


def key(name) -> str:
    """A street's name without its direction and type, so the same street matches across files."""
    s = re.sub(r"[^a-z0-9 ]", "", str(name).lower().replace("manchaca", "menchaca").replace("mc ", "mc"))
    return " ".join(w for w in s.split() if w not in SKIP) or s


def best(recorded, year, c15, e23, camera) -> float:
    if camera == camera:
        return camera
    if recorded == recorded and year >= 2022:
        return recorded
    both = [x for x in (c15, e23) if x == x]
    mid = float(np.mean(both)) if both else np.nan
    return float(np.nanmax([mid, recorded])) if both or recorded == recorded else np.nan


def build() -> pd.DataFrame:
    import geopandas as gpd

    from atx_bike.packages import opt_dollars as od

    cfg = load_config()
    P, _ = od.load_raw()
    crs = cfg.metric_crs
    u = P.units[P.units["label"].fillna("").ne("") & (P.units["kind"] != "unnamed")][["label", "aadt"]].copy()
    u["key"] = u["label"].str.split("(").str[0].str.strip().map(key)
    m = gpd.read_parquet(cfg.processed_dir / "austin_network_edges.parquet", columns=["edge_id", "name", "highway", "geometry"]).to_crs(crs).set_index("edge_id")
    e = m.loc[P.edge_id].reset_index()
    e["unit"], e["k"] = P.edge_unit, e["name"].map(key)
    e = e[e["unit"].isin(u.index)]
    e = e[e["k"] == e["unit"].map(u["key"])]
    line = gpd.GeoDataFrame({"k": u["key"]}, geometry=e.dissolve("unit").geometry, crs=crs).dropna(subset=["geometry"]).rename_axis("unit")
    # 2015 counts: each belongs to the nearest street, then to blocks of that street close by
    named = m[m["name"].notna() & ~m["highway"].astype(str).str.contains("foot|cycle|path|service|motorway")][["name", "geometry"]]
    pt = gpd.read_parquet(cfg.raw_dir / "greenways" / "counts_txdot_2015_saturation.parquet")[["F2015_TRAF", "geometry"]].to_crs(crs)
    pt = gpd.sjoin_nearest(pt[pt["F2015_TRAF"] > 0], named, max_distance=25).reset_index(drop=True).drop_duplicates("geometry")
    pt["pk"] = pt["name"].map(key)
    j = gpd.sjoin(gpd.GeoDataFrame(line[["k"]], geometry=line.buffer(NEAR_M), crs=crs).reset_index(), pt[["F2015_TRAF", "pk", "geometry"]])
    j = j[j["k"] == j["pk"]]
    j["d"] = line.geometry.loc[j["unit"]].distance(pt.geometry.loc[j["index_right"]].set_axis(line.geometry.loc[j["unit"]].index), align=False).to_numpy()
    u["count_2015"] = j.sort_values("d").groupby("unit")["F2015_TRAF"].first()
    # 2023 estimates: one line a direction on divided streets, one line for both elsewhere
    g = gpd.read_parquet(cfg.raw_dir / "greenways" / "aadt_2023_travis_links.parquet")[["aadt", "street_nm", "heading", "geometry"]].to_crs(crs)
    g = g[(g["aadt"] > 0) & g["street_nm"].notna()]
    g["gk"], g["way"], g["len"] = g["street_nm"].map(key), g["heading"] % 360 // 180, g.length
    j = gpd.sjoin(g, gpd.GeoDataFrame(line[["k"]], geometry=line.buffer(25), crs=crs).reset_index())
    j = j[j["gk"] == j["k"]]
    j["x"] = j["aadt"] * j["len"]
    way = j.groupby(["unit", "way"])[["x", "len"]].sum()
    u["estimate_2023"] = (way["x"] / way["len"]).groupby("unit").sum().round(-1)
    # the year of the state's count: the line beside the block with that very number on it
    ri = gpd.read_parquet(cfg.raw_dir / "txdot" / "roadway_inventory.parquet", columns=["ADT_CUR", "ADT_YEAR", "geometry"]).to_crs(crs)
    j = gpd.sjoin(ri[ri["ADT_CUR"] > 0], gpd.GeoDataFrame(line[["k"]], geometry=line.buffer(25), crs=crs).reset_index())
    j = j[(j["ADT_CUR"] - j["unit"].map(u["aadt"])).abs() < 1]
    u["recorded_year"] = j.groupby("unit")["ADT_YEAR"].max()
    u["camera"], u["camera_year"] = u["label"].map({k: v[0] for k, v in CAMERA.items()}), u["label"].map({k: v[1] for k, v in CAMERA.items()})
    assert set(CAMERA) <= set(u["label"])
    u["cars_a_day"] = [round(x, -2) if x >= 1000 else round(x, -1) if x == x else np.nan for x in map(best, u["aadt"], u["recorded_year"].fillna(0), u["count_2015"], u["estimate_2023"], u["camera"])]
    d = u.rename(columns={"aadt": "recorded"})[["label", "recorded", "recorded_year", "count_2015", "estimate_2023", "camera", "camera_year", "cars_a_day"]]
    d = d[d["cars_a_day"].notna()]
    d.round(0).astype({c: "Int64" for c in d.columns[1:]}).rename_axis("unit").to_csv(OUT)
    return d


def cars() -> pd.Series:
    """Cars a day by unit."""
    return pd.read_csv(OUT, index_col="unit")["cars_a_day"].astype(float)


if __name__ == "__main__":
    t = build()
    q = t["recorded"] / t["cars_a_day"]
    print(len(t), "blocks; old count against the one we use:", q[t["recorded"] > 2000].describe().round(2).to_dict())
    print(t["recorded_year"].value_counts(dropna=False).head(6).to_dict())
