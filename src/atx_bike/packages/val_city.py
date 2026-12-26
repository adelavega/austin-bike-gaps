"""Citywide checks of the project's premise: does calm-network connectivity go with more riding and fewer crashes?

Four tests, pre-specified in ``research/val_city.md``. Run one or all::

    OMP_NUM_THREADS=2 .venv/bin/python -m atx_bike.packages.val_city acs od safety pace

Needs ``statsmodels`` and ``pyfixest`` (not in pyproject.toml). Results go to ``data/outputs/packages/val_city/``.
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import geopandas as gpd
import httpx
import numpy as np
import pandas as pd
import shapely
from scipy.spatial import cKDTree

import atx_bike.packages.problem as pp
from atx_bike.config import load_config
from atx_bike.network.builder import normalize_coa_facility_tier
from atx_bike.network.lts import score_dataframe_lts
from atx_bike.packages.routing import trip_distances
from atx_bike.spatial import line_bearing_deg, load_austin_boundary

warnings.filterwarnings("ignore", category=FutureWarning)
pp.N_THREADS = 2
CFG = load_config()
OUT = CFG.outputs_dir / "packages" / "val_city"
CACHE = OUT / "cache"
MI = 1609.344
PATHS = {"cycleway", "path", "footway", "pedestrian", "track", "bridleway"}
HIGH = {"separated", "neighborhood_bikeway", "buffered_lane"}
SEED = 20261225


def _save(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, pd.DataFrame):
        obj.to_csv(OUT / f"{name}.csv", index=False)
    else:
        (OUT / f"{name}.json").write_text(json.dumps(obj, indent=1, default=float))


def _fetch(url: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / url.rsplit("/", 1)[1]
    if not dest.exists():
        with httpx.stream("GET", url, timeout=180.0, follow_redirects=True) as r:
            r.raise_for_status()
            with dest.with_suffix(".part").open("wb") as fh:
                for c in r.iter_bytes(1 << 20):
                    fh.write(c)
        dest.with_suffix(".part").rename(dest)
    return dest


# ---------------------------------------------------------------- network today and rolled back


def _date(ms) -> pd.Series:
    return pd.to_datetime(ms, unit="ms")


def moped() -> gpd.GeoDataFrame:
    m = gpd.read_parquet(CFG.raw_dir / "coa" / "aaa_moped_lines.parquet").to_crs(CFG.metric_crs)
    m["date"] = _date(m["substantial_completion_date"]).dt.normalize()
    m["tier"] = m["component_name_full"].map(normalize_coa_facility_tier)
    m["phase"] = m["current_phase_name_simple"]
    return m.reset_index(drop=True)


def overlaps(target: gpd.GeoDataFrame, source: gpd.GeoDataFrame, *, buf=20.0, ang=30.0, share=0.25) -> pd.DataFrame:
    """Every (target row, source row) pair that runs together: same rule as the repo's conflation, but all matches."""
    b = source.geometry.buffer(buf).to_numpy()
    ti, si = shapely.STRtree(target.geometry.to_numpy()).query(b, predicate="intersects")[::-1]
    tg = target.geometry.to_numpy()
    # source components bend, so compare the target with the part of the source next to it
    near = shapely.intersection(source.geometry.to_numpy()[si], shapely.buffer(tg[ti], buf * 1.5))
    tb = np.array([line_bearing_deg(g) for g in tg])
    nb = np.array([line_bearing_deg(g) if g.geom_type in ("LineString", "MultiLineString") else np.nan for g in near])
    d = np.abs(tb[ti] - nb) % 180.0
    d = np.where(np.isnan(d), 0.0, np.minimum(d, 180.0 - d))
    ov = shapely.length(shapely.intersection(tg[ti], b[si])) / np.maximum(shapely.length(tg[ti]), 1e-3)
    ok = (d <= ang) & (ov >= share)
    return pd.DataFrame({"t": ti[ok], "s": si[ok], "ov": ov[ok]})


class Net:
    """The Problem plus, per edge, the first completion date of a high-comfort city component on it."""

    def __init__(self):
        self.prob = pp.load_problem(CFG)
        e = gpd.read_parquet(CFG.outputs_dir / "prioritization" / "austin_master_edges_with_moped.parquet").to_crs(CFG.metric_crs)
        self.e = e.set_index("edge_id").loc[self.prob.edge_id].reset_index()
        self.is_path = self.e["highway"].isin(PATHS).to_numpy()
        self.bare = score_dataframe_lts(self.e.assign(_n="none"), "_n").to_numpy()
        m = moped()
        self.done = m[(m["phase"] == "Complete") & m["tier"].isin(HIGH)].reset_index(drop=True)
        p = CACHE / "edge_component_pairs.parquet"
        if not p.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            overlaps(self.e, self.done).to_parquet(p)
        self.pairs = pd.read_parquet(p)
        dt = self.done["date"].to_numpy()[self.pairs["s"]]
        g = pd.DataFrame({"t": self.pairs["t"], "d": dt, "na": pd.isna(dt)}).groupby("t").agg(d=("d", "min"), na=("na", "any"))
        self.first = pd.Series(pd.NaT, index=range(len(self.e)), dtype="datetime64[ns]")
        self.first.loc[g.index[~g["na"]]] = g["d"][~g["na"]].astype("datetime64[ns]")

    def open_at(self, when: str) -> np.ndarray:
        """Calm edges on a date: anything first finished later goes back to its no-facility rating."""
        late = (self.first > pd.Timestamp(when)).to_numpy()
        return self.prob.edge_calm & ~(late & (self.is_path | (self.bare > 2)))

    def dist(self, trips: pp.TripSet, op: np.ndarray, *, stretch=pp.DETOUR_MAX) -> np.ndarray:
        q = self.prob
        return trip_distances(q.indptr, q.nbr, q.arc_edge, q.edge_len, op, trips.src_nodes, trips.src_ptr, trips.dst,
                              trips.direct * stretch, pp.N_THREADS)

    def make_trips(self, src, dst, max_m=12000.0) -> pp.TripSet:
        """Pairs with their direct street distance filled in; ``w`` carries the original row number."""
        t = pp._group(np.asarray(src, np.int64), np.asarray(dst, np.int64), np.arange(len(src), dtype=float),
                      np.full(len(src), max_m))
        t.direct = self.dist(t, np.ones(len(self.e), bool), stretch=1.0)
        return t


def rcs(x, k=4, lo=0.05, hi=0.95) -> np.ndarray:
    """Restricted cubic spline basis with ``k`` knots (k-1 columns), standardized."""
    x = np.asarray(x, float)
    t = np.quantile(x, np.linspace(lo, hi, k))
    p = lambda z: np.clip(z, 0, None) ** 3
    cols = [x]
    for j in range(k - 2):
        cols.append((p(x - t[j]) - p(x - t[-2]) * (t[-1] - t[j]) / (t[-1] - t[-2])
                     + p(x - t[-1]) * (t[-2] - t[j]) / (t[-1] - t[-2])) / (t[-1] - t[0]) ** 2)
    b = np.column_stack(cols)
    return (b - b.mean(0)) / b.std(0)


# ---------------------------------------------------------------- test 1: bike commuting


def ppml(y, X, off, *, iters=100):
    """Poisson pseudo-likelihood by Newton steps. Returns coefficients, fitted means and the inverse Hessian."""
    X = np.asarray(X, float)
    b = np.zeros(X.shape[1])
    b[0] = np.log(y.sum() / np.exp(off).sum())
    for _ in range(iters):
        mu = np.exp(np.clip(X @ b + off, -30, 30))
        H = X.T @ (X * mu[:, None])
        step = np.linalg.solve(H, X.T @ (y - mu))
        step *= min(1.0, 2.0 / max(np.abs(X @ step).max(), 1e-9))
        b += step
        if np.abs(X @ step).max() < 1e-9:
            break
    mu = np.exp(np.clip(X @ b + off, -30, 30))
    return b, mu, np.linalg.inv(X.T @ (X * mu[:, None]))


def conley(X, r, Hinv, xy, bw=5000.0):
    d = np.hypot(*(xy[:, None, :] - xy[None, :, :]).transpose(2, 0, 1))
    k = np.clip(1 - d / bw, 0, None)
    S = X * r[:, None]
    return Hinv @ (S.T @ k @ S) @ Hinv


def pdev(y, mu):
    return 2 * np.sum(np.where(y > 0, y * np.log(np.where(y > 0, y, 1) / mu), 0) - (y - mu))


def acs_table(net: Net) -> pd.DataFrame:
    base = "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-"
    pre = tuple(f"1500000US{g}" for g in CFG.county_geoids)
    want = {"b08301": {"B08301_E001": "workers", "B08301_M001": "workers_moe", "B08301_E003": "drove_alone", "B08301_E010": "transit",
                       "B08301_E018": "bike", "B08301_M018": "bike_moe", "B08301_E019": "walk", "B08301_E021": "wfh"},
            "b14007": {"B14007_E001": "pop3", "B14007_E017": "ugrad", "B14007_E018": "grad"}}
    a = None
    for t, cols in want.items():
        p = CACHE / f"acs_{t}.parquet"
        if not p.exists():
            CACHE.mkdir(parents=True, exist_ok=True)
            rows = []
            with httpx.stream("GET", f"{base}{t}.dat", timeout=180.0) as r:
                r.raise_for_status()
                it = r.iter_lines()
                h = next(it).split("|")
                rows = [ln.split("|") for ln in it if ln.startswith(pre)]
            d = pd.DataFrame(rows, columns=h)
            d["bg"] = d["GEO_ID"].str.split("US").str[1]
            d[["bg", *cols]].rename(columns=cols).set_index("bg").apply(pd.to_numeric).reset_index().to_parquet(p)
        d = pd.read_parquet(p)
        a = d if a is None else a.merge(d, on="bg")
    r = pd.read_parquet(CFG.raw_dir / "census" / "acs5_2024_block_groups_austin.parquet").rename(columns={"bg_geoid": "bg"})
    return a.merge(r[["bg", "total_pop", "median_hh_income", "zero_veh_share"]], on="bg")


def acs_exposures(net: Net) -> pd.DataFrame:
    """Block-group connectivity by home end, from the same LODES commutes and the same snapping as the Problem."""
    path = CACHE / "bg_exposures.parquet"
    if path.exists():
        return pd.read_parquet(path)
    prob = net.prob
    austin = load_austin_boundary(CFG).geometry.iloc[0]
    shapely.prepare(austin)
    blk = gpd.read_parquet(CFG.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(CFG.metric_crs)
    c = blk.geometry.centroid
    blk["g"], blk["x"], blk["y"] = blk["GEOID20"].astype(str), c.x, c.y
    blk["bg"] = blk["g"].str[:12]
    tree = cKDTree(prob.node_xy)
    blk["node"] = tree.query(blk[["x", "y"]].to_numpy())[1]
    B = blk.set_index("g")
    od = pd.read_parquet(CFG.raw_dir / "census" / "lodes_od_2024_austin.parquet", columns=["h_geocode", "w_geocode", "total_jobs"])
    od = od.astype({"h_geocode": str, "w_geocode": str})
    od = od.join(B[["x", "y", "node", "bg"]].add_prefix("h_"), on="h_geocode").join(B[["x", "y", "node"]].add_prefix("w_"), on="w_geocode")
    held = od.groupby(od["h_geocode"].str[:12])["total_jobs"].sum()  # every job held by residents, any distance in the 3 counties
    od = od.dropna()
    d = np.hypot(od.h_x - od.w_x, od.h_y - od.w_y)
    od = od[(d >= 300) & (d <= pp.COMMUTE_MAX_M)]
    t = prob.trips["commute"]
    res = {"a": t.src, "b": t.dst, "direct": t.direct}
    nets = {"today": prob.edge_calm, "y2022": net.open_at("2022-07-01"), "pipeline": prob.edge_calm | prob.edge_pipeline,
            "plan": prob.edge_calm | prob.edge_plan}
    for k, op in nets.items():
        res[k] = prob.unlocked("commute", op)
    m = od.merge(pd.DataFrame(res), left_on=["w_node", "h_node"], right_on=["a", "b"], how="inner")
    w = m["total_jobs"].to_numpy(float)
    g = m.assign(w=w, **{k: m[k] * w for k in nets}, direct=m["direct"] * w).groupby("h_bg")
    x = g[[*nets, "direct"]].sum().div(g["w"].sum(), axis=0).rename(columns={k: f"calm_{k}" for k in nets})
    x["short_jobs"] = g["w"].sum()
    x["held_jobs"] = held
    x["short_share"] = x["short_jobs"] / x["held_jobs"]
    # access version: all jobs within 3 miles of the block group's three most populous blocks
    wac = pd.read_parquet(CFG.raw_dir / "census" / "lodes_wac_2024_austin.parquet", columns=["geoid20", "workplace_jobs"])
    blk = blk.merge(wac.assign(geoid20=wac["geoid20"].astype(str)), left_on="g", right_on="geoid20", how="left")
    blk["jobs"] = blk["workplace_jobs"].fillna(0.0)
    J = blk[blk["jobs"] > 0].reset_index(drop=True)
    H = blk[blk["bg"].isin(x.index) & (blk["POP20"] > 0)].sort_values("POP20", ascending=False).groupby("bg").head(3).reset_index(drop=True)
    near = cKDTree(J[["x", "y"]].to_numpy()).query_ball_point(H[["x", "y"]].to_numpy(), pp.COMMUTE_MAX_M)
    hi = np.repeat(np.arange(len(H)), [len(n) for n in near])
    ji = np.concatenate([np.asarray(n, int) for n in near])
    far = np.hypot(H.x.to_numpy()[hi] - J.x.to_numpy()[ji], H.y.to_numpy()[hi] - J.y.to_numpy()[ji]) >= 300
    hi, ji = hi[far], ji[far]
    ts = net.make_trips(H["node"].to_numpy()[hi], J["node"].to_numpy()[ji])
    row = ts.w.astype(int)
    calm = np.isfinite(net.dist(ts, prob.edge_calm)) & np.isfinite(ts.direct)
    a = pd.DataFrame({"bg": H["bg"].to_numpy()[hi[row]], "hw": H["POP20"].to_numpy()[hi[row]].astype(float),
                      "j": J["jobs"].to_numpy()[ji[row]], "calm": calm})
    a["wj"] = a["hw"] * a["j"]
    x["access_calm"] = a["wj"].where(a["calm"], 0).groupby(a["bg"]).sum() / a.groupby("bg")["wj"].sum()
    pw = H.groupby("bg")["POP20"].sum()
    x["jobs_3mi"] = a.groupby("bg")["wj"].sum() / pw
    # location and area
    blk["w"] = blk["POP20"] + 1e-3
    s = blk.assign(wx=blk.x * blk.w, wy=blk.y * blk.w).groupby("bg")
    x["x"], x["y"] = s["wx"].sum() / s["w"].sum(), s["wy"].sum() / s["w"].sum()
    x["land_km2"] = s["ALAND20"].sum() / 1e6
    x = x.rename_axis("bg").reset_index()
    x["in_austin"] = shapely.contains_xy(austin, x["x"], x["y"])
    x.to_parquet(path)
    return x


def acs_frame(net: Net) -> pd.DataFrame:
    d = acs_exposures(net).merge(acs_table(net), on="bg")
    d["travel"] = d["workers"] - d["wfh"]
    d = d[d["in_austin"] & (d["travel"] >= 50) & (d["short_jobs"] >= 20)].reset_index(drop=True)
    pt = gpd.GeoSeries(gpd.points_from_xy([-97.7429, -97.7394], [30.2682, 30.2861]), crs=4326).to_crs(CFG.metric_crs)
    d["km_downtown"] = np.hypot(d.x - pt.iloc[0].x, d.y - pt.iloc[0].y) / 1000
    d["km_campus"] = np.hypot(d.x - pt.iloc[1].x, d.y - pt.iloc[1].y) / 1000
    d["ln_density"] = np.log(d["total_pop"].clip(lower=50) / d["land_km2"])
    d["inc_missing"] = d["median_hh_income"].isna().astype(float)
    d["ln_income"] = np.log(d["median_hh_income"]).fillna(np.log(d["median_hh_income"]).median())
    d["student"] = (d["ugrad"] + d["grad"]) / d["pop3"].clip(lower=1)
    d["ln_jobs3"] = np.log(d["jobs_3mi"].clip(lower=1))
    d["direct_km"] = d["direct"] / 1000
    d["zero_veh_share"] = d["zero_veh_share"].fillna(d["zero_veh_share"].median())
    return d


CTRL = ["ln_density", "zero_veh_share", "ln_income", "inc_missing", "student", "ln_jobs3", "short_share", "direct_km"]


def acs_design(d: pd.DataFrame, parts: list[str]) -> tuple[np.ndarray, list[str]]:
    cols, names = [np.ones(len(d))], ["const"]
    for p in parts:
        if p == "downtown":
            b = rcs(d["km_downtown"], 4); cols += list(b.T); names += [f"downtown{i}" for i in range(b.shape[1])]
        elif p == "campus":
            b = rcs(d["km_campus"], 4); cols += list(b.T); names += [f"campus{i}" for i in range(b.shape[1])]
        elif p == "controls":
            for c in CTRL:
                cols.append((d[c] - d[c].mean()) / d[c].std()); names.append(c)
        elif p == "smooth":  # thin-plate style surface, 12 anchors
            from sklearn.cluster import KMeans
            xy = d[["x", "y"]].to_numpy() / 1000
            k = KMeans(12, n_init=10, random_state=0).fit(xy).cluster_centers_
            r = np.hypot(*(xy[:, None] - k[None]).transpose(2, 0, 1))
            b = r**2 * np.log(np.maximum(r, 1e-6))
            u = np.linalg.svd(b - b.mean(0), full_matrices=False)[0][:, :10]
            cols += list((u / u.std(0)).T); names += [f"s{i}" for i in range(10)]
        else:
            cols.append(d[p].to_numpy(float)); names.append(p)
    return np.column_stack(cols).astype(float), names


def acs_fit(d, parts, focus, *, y="bike", exposure="travel", bw=5000.0) -> dict:
    X, nm = acs_design(d, parts)
    yy, off = d[y].to_numpy(float), np.log(d[exposure].to_numpy(float))
    b, mu, Hi = ppml(yy, X, off)
    V = conley(X, yy - mu, Hi, d[["x", "y"]].to_numpy(), bw)
    H1 = Hi @ ((X * (yy - mu)[:, None]).T @ (X * (yy - mu)[:, None])) @ Hi
    j = nm.index(focus)
    se = np.sqrt(V[j, j])
    sm = np.nan
    if y == "bike":  # what the published margins of error alone would produce: a floor for any honest error
        v = d["bike_moe"].to_numpy(float) ** 2 / 1.645**2
        sm = np.sqrt((Hi @ (X.T @ (X * v[:, None])) @ Hi)[j, j])
    return {"model": "+".join(parts), "outcome": y, "focus": focus, "n": len(d), "beta": b[j], "se_conley": se, "se_moe_only": sm,
            "se_hc": np.sqrt(H1[j, j] * len(d) / (len(d) - X.shape[1])),
            "irr_10pp": np.exp(0.1 * b[j]), "irr_10pp_lo": np.exp(0.1 * (b[j] - 1.96 * se)), "irr_10pp_hi": np.exp(0.1 * (b[j] + 1.96 * se)),
            "dev_expl": 1 - pdev(yy, mu) / pdev(yy, np.exp(off) * yy.sum() / np.exp(off).sum())}


def run_acs(net: Net) -> None:
    from sklearn.cluster import KMeans

    d = acs_frame(net)
    d["calm"] = d["calm_today"]
    d["gain"] = d["calm_plan"] - d["calm_today"]
    d.to_parquet(OUT / "acs_block_groups.parquet")
    se = d["bike_moe"] / 1.645
    full = ["downtown", "campus", "controls"]
    X, _ = acs_design(d, [*full, "calm"])
    y, off = d["bike"].to_numpy(float), np.log(d["travel"].to_numpy(float))
    _, mu, _ = ppml(y, X, off)
    info = {
        "n_bg": len(d), "bike_commuters": float(y.sum()), "bike_commuters_moe": float(np.sqrt((d["bike_moe"] ** 2).sum())),
        "travelling_workers": float(d["travel"].sum()), "bike_share_pct": 100 * float(y.sum() / d["travel"].sum()),
        "share_bg_zero_bike": float((y == 0).mean()), "median_cv_nonzero": float((se / d["bike"])[y > 0].median()),
        "sampling_share_of_residual_variance": float((se[y > 0] ** 2).sum() / ((y - mu) ** 2).sum()),
        "calm_today_mean": float(np.average(d["calm"], weights=d["travel"])), "calm_today_sd": float(d["calm"].std()),
        "calm_iqr": [float(v) for v in d["calm"].quantile([0.25, 0.75])],
        "corr_calm_downtown": float(d["calm"].corr(d["km_downtown"])), "corr_calm_access": float(d["calm"].corr(d["access_calm"])),
        "corr_today_2022": float(d["calm"].corr(d["calm_y2022"])), "mean_calm_2022": float(np.average(d["calm_y2022"], weights=d["travel"])),
    }
    r = [
        acs_fit(d, ["calm"], "calm"), acs_fit(d, ["downtown", "calm"], "calm"), acs_fit(d, ["downtown", "campus", "calm"], "calm"),
        {**acs_fit(d, [*full, "calm"], "calm"), "note": "PRIMARY"},
        {**acs_fit(d, [*full, "calm_y2022"], "calm_y2022"), "note": "network rolled back to 2022-07-01"},
        {**acs_fit(d, [*full, "access_calm"], "access_calm"), "note": "all jobs within 3 mi, not only residents' jobs"},
        {**acs_fit(d, [*full, "calm", "gain"], "calm"), "note": "with future gain in model"},
        {**acs_fit(d, [*full, "calm", "gain"], "gain"), "note": "FALSIFICATION: future gain"},
        {**acs_fit(d, [*full, "smooth", "calm"], "calm"), "note": "plus 2-D spatial smooth"},
        {**acs_fit(d, [*full, "calm"], "calm", exposure="workers"), "note": "exposure = all workers"},
        {**acs_fit(d, [*full, "calm"], "calm", bw=2500.0), "note": "Conley 2.5 km"},
        {**acs_fit(d, [*full, "calm"], "calm", bw=10000.0), "note": "Conley 10 km"},
        *[{**acs_fit(d, [*full, "calm"], "calm", y=o), "note": "FALSIFICATION: other mode"} for o in ("walk", "transit", "drove_alone")],
    ]
    # tract aggregation
    d["tract"] = d["bg"].str[:11]
    wcols = ["calm", *CTRL, "km_downtown", "km_campus", "x", "y"]
    t = d.assign(**{c: d[c] * d["travel"] for c in wcols}).groupby("tract")[[*wcols, "bike", "travel"]].sum()
    t[wcols] = t[wcols].div(t["travel"], axis=0)
    t["bike_moe"] = np.sqrt((d["bike_moe"] ** 2).groupby(d["tract"]).sum())
    r.append({**acs_fit(t.reset_index(), [*full, "calm"], "calm"), "note": "tracts"})
    # negative binomial on the same data
    import statsmodels.api as sm
    nb = sm.NegativeBinomial(y, X, offset=off).fit(disp=0, maxiter=500, method="bfgs", start_params=np.append(ppml(y, X, off)[0], 1.0))
    b, s = nb.params[X.shape[1] - 1], nb.bse[X.shape[1] - 1]
    r.append({"model": "negbin full+calm", "outcome": "bike", "focus": "calm", "n": len(d), "beta": b, "se_hc": s, "irr_10pp": np.exp(b / 10),
              "irr_10pp_lo": np.exp((b - 1.96 * s) / 10), "irr_10pp_hi": np.exp((b + 1.96 * s) / 10), "note": f"alpha {nb.params[-1]:.2f}, model SE"})
    R = pd.DataFrame(r)
    _save("acs_models", R)
    # leave-one-area-out prediction
    k = KMeans(20, n_init=10, random_state=0).fit_predict(d[["x", "y"]].to_numpy())
    sets = {"nothing (citywide rate)": [], "distance to downtown": ["downtown"], "connectivity": ["calm"], "downtown + connectivity": ["downtown", "calm"],
            "all controls": full, "all controls + connectivity": [*full, "calm"], "zero-car + student only": ["zero_veh_share", "student"]}
    cv, base = [], None
    for nm, parts in sets.items():
        X, _ = acs_design(d, parts)
        p = np.empty(len(d))
        for f in range(20):
            tr = k != f
            b, _, _ = ppml(y[tr], X[tr], off[tr])
            p[~tr] = np.exp(np.clip(X[~tr] @ b + off[~tr], -20, 12))
        dv = np.array([pdev(y[k == f], p[k == f]) for f in range(20)])
        base = dv if base is None else base
        cv.append({"model": nm, "cv_deviance": dv.sum(), "cv_dev_explained": 1 - dv.sum() / base.sum(), "folds_better_than_rate": int((dv < base).sum())})
        sets[nm] = dv
    C = pd.DataFrame(cv)
    _save("acs_cv", C)
    df = sets["all controls"] - sets["all controls + connectivity"]
    info["cv_gain_from_connectivity_full"] = float(df.sum()); info["cv_folds_improved_full"] = int((df > 0).sum())
    df = sets["distance to downtown"] - sets["downtown + connectivity"]
    info["cv_gain_from_connectivity_downtown"] = float(df.sum()); info["cv_folds_improved_downtown"] = int((df > 0).sum())
    p = R[R["note"].eq("PRIMARY")].iloc[0]
    info["mde_irr_10pp_80power"] = float(np.exp(0.28 * p["se_conley"]))
    _save("acs_info", info)
    print(json.dumps(info, indent=1)); print(R.drop(columns=["outcome"]).to_string()); print(C.to_string())


def acs_2019_tracts() -> pd.DataFrame:
    p = CACHE / "acs2019_tract_b08301.parquet"
    if not p.exists():
        u = "https://www2.census.gov/programs-surveys/acs/summary_file/2019/prototype/5YRData/acsdt5y2019-b08301.dat"
        pre = tuple(f"1400000US{g}" for g in CFG.county_geoids)
        with httpx.stream("GET", u, timeout=180.0) as r:
            r.raise_for_status()
            it = r.iter_lines()
            h = next(it).split("|")
            d = pd.DataFrame([ln.split("|") for ln in it if ln.startswith(pre)], columns=h)
        d["tract"] = d["GEO_ID"].str.split("US").str[1]
        k = {"B08301_E001": "workers", "B08301_E021": "wfh", "B08301_E018": "bike", "B08301_M018": "bike_moe", "B08301_E019": "walk", "B08301_M019": "walk_moe"}
        d = d[["tract", *k]].rename(columns=k)
        d[list(k.values())] = d[list(k.values())].apply(pd.to_numeric)
        d.to_parquet(p)
    return pd.read_parquet(p)


def tracts10() -> gpd.GeoDataFrame:
    z = [gpd.read_file(f"zip://{_fetch(f'https://www2.census.gov/geo/tiger/TIGER2010/TRACT/2010/tl_2010_{c}_tract10.zip')}") for c in CFG.county_geoids]
    t = pd.concat(z, ignore_index=True)[["GEOID10", "geometry"]].rename(columns={"GEOID10": "tract"})
    return gpd.GeoDataFrame(t, crs=z[0].crs).to_crs(CFG.metric_crs)


def bg_calm_at(net: Net, when: str) -> pd.Series:
    """Share of each home block group's short jobs with a calm route on a past date (2024 commutes held fixed)."""
    blk = gpd.read_parquet(CFG.raw_dir / "census" / "census_blocks_2020_austin.parquet", columns=["GEOID20", "geometry"]).to_crs(CFG.metric_crs)
    c = blk.geometry.centroid
    node = pd.Series(cKDTree(net.prob.node_xy).query(np.column_stack([c.x, c.y]))[1], index=blk["GEOID20"].astype(str))
    xy = pd.DataFrame({"x": c.x.to_numpy(), "y": c.y.to_numpy()}, index=node.index)
    od = pd.read_parquet(CFG.raw_dir / "census" / "lodes_od_2024_austin.parquet", columns=["h_geocode", "w_geocode", "total_jobs"])
    od = od.astype({"h_geocode": str, "w_geocode": str})
    od = od.join(xy.add_prefix("h_"), on="h_geocode", how="inner").join(xy.add_prefix("w_"), on="w_geocode", how="inner")
    e = np.hypot(od.h_x - od.w_x, od.h_y - od.w_y)
    od = od[(e >= 300) & (e <= pp.COMMUTE_MAX_M)]
    t = net.prob.trips["commute"]
    ok = pd.DataFrame({"a": t.src, "b": t.dst, "ok": net.prob.unlocked("commute", net.open_at(when))})
    m = od.assign(a=od["w_geocode"].map(node), b=od["h_geocode"].map(node)).merge(ok, on=["a", "b"])
    g = m.assign(k=m["ok"] * m["total_jobs"]).groupby(m["h_geocode"].str[:12])
    return g["k"].sum() / g["total_jobs"].sum()


def run_acs_change(net: Net) -> None:
    """1b (change over time), 1c (timing) and 1d (null simulation, drop one area)."""
    from sklearn.cluster import KMeans

    d = acs_frame(net)
    d["calm"] = d["calm_today"]
    full = ["downtown", "campus", "controls"]
    d["late_gain"] = d["calm_today"] - d["calm_y2022"]
    r = [{**acs_fit(d, [*full, "calm_y2022", "late_gain"], f), "note": "1c timing"} for f in ("calm_y2022", "late_gain")]
    # 1d
    y, off = d["bike"].to_numpy(float), np.log(d["travel"].to_numpy(float))
    X, nm = acs_design(d, [*full, "calm"])
    b1 = ppml(y, X, off)[0][-1]
    X0 = X[:, :-1]
    _, mu0, _ = ppml(y, X0, off)
    se = d["bike_moe"].to_numpy() / 1.645
    wt = float((se[y > 0] ** 2).sum() / y[y > 0].sum())  # people represented per sampled bike commuter
    # each area's true rate varies (gamma), then a sampled count with weight wt; match the residual variance actually seen
    extra = max(((y - mu0) ** 2 - wt * mu0).sum() / (mu0**2).sum(), 0.0)
    rng = np.random.default_rng(SEED)
    sim = []
    for _ in range(1000):
        lam = mu0 * (rng.gamma(1 / extra, extra, len(y)) if extra > 0 else 1.0)
        ys = wt * rng.poisson(lam / wt)
        try:
            sim.append(ppml(ys.astype(float), X, off, iters=40)[0][-1])
        except np.linalg.LinAlgError:
            continue
    sim = np.asarray(sim)
    k = KMeans(20, n_init=10, random_state=0).fit_predict(d[["x", "y"]].to_numpy())
    drop = [acs_fit(d[k != f].reset_index(drop=True), [*full, "calm"], "calm") for f in range(20)]
    info = {"people_per_sampled_bike_commuter": wt, "extra_variance": extra, "null_sd_of_beta": float(sim.std()), "beta": float(b1),
            "p_two_sided_sim": float((np.abs(sim - sim.mean()) >= abs(b1 - sim.mean())).mean()), "null_mean": float(sim.mean()),
            "drop_one_area_irr10_min": min(q["irr_10pp"] for q in drop), "drop_one_area_irr10_max": max(q["irr_10pp"] for q in drop),
            "drop_one_area_n_significant": int(sum(q["irr_10pp_lo"] > 1 for q in drop)),
            "bg_with_any_bike": int((y > 0).sum()), "top10_bg_share_of_bikers": float(np.sort(y)[-10:].sum() / y.sum())}
    # 1b
    t10 = tracts10()
    d["c17"], d["c22"] = d["bg"].map(bg_calm_at(net, "2017-07-01")), d["bg"].map(bg_calm_at(net, "2022-07-01"))
    j = gpd.sjoin(gpd.GeoDataFrame(d, geometry=gpd.points_from_xy(d.x, d.y), crs=CFG.metric_crs), t10, predicate="within")
    j["walk_moe"] = np.nan
    g = j.assign(**{c: j[c] * j["short_jobs"] for c in ("c17", "c22", "km_downtown", "x", "y")}, v=j["bike_moe"] ** 2).groupby("tract")
    T = g[["c17", "c22", "km_downtown", "x", "y"]].sum().div(g["short_jobs"].sum(), axis=0)
    T[["bike24", "walk24", "travel24", "v24"]] = g[["bike", "walk", "travel", "v"]].sum()
    o = acs_2019_tracts().set_index("tract")
    T["bike19"], T["walk19"], T["travel19"], T["v19"] = o["bike"], o["walk"], o["workers"] - o["wfh"], o["bike_moe"] ** 2
    T = T.dropna()
    T["gain"] = T["c22"] - T["c17"]
    n = len(T)
    base19 = np.log((T["bike19"] + 5) / (T["travel19"] + 500))
    spl = rcs(T["km_downtown"], 4)
    adj = {"none": np.zeros((n, 0)), "PRE-SPECIFIED: period x downtown": ((T["km_downtown"] - T["km_downtown"].mean()).to_numpy())[:, None],
           "period x downtown spline": spl, "downtown spline + 2017 calm share": np.column_stack([spl, T["c17"]]),
           "downtown spline + 2017 calm share + 2015-19 bike rate": np.column_stack([spl, T["c17"], base19])}
    for o_, a in [("bike", a) for a in adj] + [("walk", a) for a in list(adj)[:3]]:
        keep = (T[f"{o_}19"] + T[f"{o_}24"]).to_numpy() > 0
        # with two periods the tract effect conditions out: a weighted logit of period on the change
        S = T[keep]
        tot = (S[f"{o_}19"] + S[f"{o_}24"]).to_numpy(float)
        yy = S[f"{o_}24"].to_numpy(float)
        Z = np.column_stack([np.ones(len(S)), adj[a][keep], S["gain"]])
        of = np.log(S["travel24"] / S["travel19"]).to_numpy()
        b = np.zeros(Z.shape[1])
        for _ in range(60):
            p = 1 / (1 + np.exp(-(Z @ b + of)))
            H = Z.T @ (Z * (tot * p * (1 - p))[:, None])
            b = b + np.linalg.solve(H, Z.T @ (yy - tot * p))
        V = conley(Z, yy - tot * p, np.linalg.inv(H), S[["x", "y"]].to_numpy())
        s, sm_ = np.sqrt(V[-1, -1]), np.nan
        if o_ == "bike":  # spread that published ACS margins of error alone would cause: a floor for any honest error
            v = (1 - p) ** 2 * S["v24"].to_numpy() / 1.645**2 + p**2 * S["v19"].to_numpy() / 1.645**2
            Hi = np.linalg.inv(H)
            sm_ = np.sqrt((Hi @ (Z.T @ (Z * v[:, None])) @ Hi)[-1, -1])
        r.append({"model": f"1b tract change, {a}", "outcome": o_, "focus": "calm gain", "n": len(S), "beta": b[-1], "se_conley": s, "se_moe_only": sm_,
                  "irr_10pp": np.exp(b[-1] / 10), "irr_10pp_lo": np.exp((b[-1] - 1.96 * s) / 10), "irr_10pp_hi": np.exp((b[-1] + 1.96 * s) / 10), "note": "1b"})
    T["third"] = pd.qcut(T["gain"].rank(method="first"), 3, labels=["low", "middle", "high"])
    q = T.groupby("third", observed=True).agg(tracts=("gain", "size"), calm17=("c17", "mean"), calm22=("c22", "mean"), bike19=("bike19", "sum"), bike24=("bike24", "sum"),
                                             travel19=("travel19", "sum"), travel24=("travel24", "sum"), v19=("v19", "sum"), v24=("v24", "sum")).reset_index()
    for a in ("19", "24"):
        q[f"share{a}_pct"], q[f"share{a}_moe"] = 100 * q[f"bike{a}"] / q[f"travel{a}"], 100 * np.sqrt(q[f"v{a}"]) / q[f"travel{a}"]
    q = q.drop(columns=["v19", "v24"])
    info["n_tracts_change"], info["gain_sd"] = n, float(T["gain"].std())
    info["corr_gain_with_2015_19_bike_share"] = float(T["gain"].corr(T["bike19"] / T["travel19"], method="spearman"))
    for a in ("19", "24"):
        info[f"city_bike_share{a}_pct"] = float(100 * T[f"bike{a}"].sum() / T[f"travel{a}"].sum())
        info[f"city_bike_share{a}_moe"] = float(100 * np.sqrt(T[f"v{a}"].sum()) / T[f"travel{a}"].sum())
    _save("acs_followups", pd.DataFrame(r)); _save("acs_change_by_third", q); _save("acs_followups_info", info)
    print(pd.DataFrame(r).to_string()); print(q.to_string()); print(json.dumps(info, indent=1))


# ---------------------------------------------------------------- test 2: scooter and dockless-bike trips between tracts

YEARS = {2018: "2018-07-01", 2019: "2019-07-01", 2020: "2020-07-01", 2021: "2021-07-01", 2022: "2022-03-01"}
N_PTS = 12


def od_pairs(net: Net, draw: int = 0) -> pd.DataFrame:
    """Every ordered pair of served 2010 tracts with trips by year, distances, barriers and calm share by date."""
    path = CACHE / f"od_pairs_{draw}.parquet"
    if path.exists():
        return pd.read_parquet(path)
    o = pd.read_csv(CFG.raw_dir / "validation" / "micro_od_0.csv", dtype={"census_geoid_start": str, "census_geoid_end": str})
    o.columns = ["a", "b", "veh", "year", "trips", "avg_m", "avg_s"]
    t10 = tracts10()
    o = o[o["a"].isin(t10["tract"]) & o["b"].isin(t10["tract"]) & o["veh"].isin(["scooter", "bicycle"]) & o["year"].isin(YEARS)]
    ends = o.groupby("a")["trips"].sum().add(o.groupby("b")["trips"].sum(), fill_value=0)
    t10 = t10[t10["tract"].isin(ends.index[ends >= 1000])].reset_index(drop=True)
    blk = gpd.read_parquet(CFG.raw_dir / "census" / "census_blocks_2020_austin.parquet").to_crs(CFG.metric_crs)
    wac = pd.read_parquet(CFG.raw_dir / "census" / "lodes_wac_2019_austin.parquet", columns=["geoid20", "workplace_jobs"])
    w = blk["POP20"].to_numpy(float) + blk["GEOID20"].astype(str).map(wac.assign(geoid20=wac["geoid20"].astype(str)).set_index("geoid20")["workplace_jobs"]).fillna(0).to_numpy()
    b = gpd.GeoDataFrame({"w": w}, geometry=blk.geometry.centroid, crs=CFG.metric_crs)
    b = gpd.sjoin(b[b["w"] > 0], t10, predicate="within")
    b["node"] = cKDTree(net.prob.node_xy).query(np.column_stack([b.geometry.x, b.geometry.y]))[1]
    rng = np.random.default_rng(SEED + draw)
    tr, pts, cen = [], [], []
    for t, g in b.groupby("tract"):
        tr.append(t)
        pts.append(rng.choice(g["node"].to_numpy(), N_PTS, p=(g["w"] / g["w"].sum()).to_numpy()))
        cen.append([np.average(g.geometry.x, weights=g["w"]), np.average(g.geometry.y, weights=g["w"])])
    cen, n = np.array(cen), len(tr)
    i, j = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    e = np.hypot(*(cen[i] - cen[j]).transpose(2, 0, 1))
    ok = (i != j) & (e <= 8000)
    i, j = i[ok], j[ok]
    P = pd.DataFrame({"a": np.array(tr)[i], "b": np.array(tr)[j], "euclid": e[ok]})
    # sampled routes: undirected network, so route each unordered pair once
    half = np.flatnonzero(i < j)
    key = {(x, y): k for k, (x, y) in enumerate(zip(i[half], j[half]))}
    pp_i = np.array(pts)
    s = pp_i[i[half]][:, :, None].repeat(N_PTS, 2).reshape(-1)
    d = pp_i[j[half]][:, None, :].repeat(N_PTS, 1).reshape(-1)
    pid = np.repeat(np.arange(len(half)), N_PTS * N_PTS)
    diff = s != d
    ts = net.make_trips(s[diff], d[diff], max_m=16000.0)
    pid = pid[diff][ts.w.astype(int)]
    good = np.isfinite(ts.direct) & (ts.direct > 0)
    back = np.array([key[(min(x, y), max(x, y))] for x, y in zip(i, j)])
    cnt = np.bincount(pid[good], minlength=len(half))
    P["direct"] = (np.bincount(pid[good], ts.direct[good], len(half)) / np.maximum(cnt, 1))[back]
    P["routes"] = cnt[back]
    near = np.where(good, np.exp(-np.where(good, ts.direct, 0) / 1500.0), 0.0)  # favors the short routes riders actually take
    nsum = np.bincount(pid, near, len(half))
    P["direct_near"] = (-1500.0 * np.log(np.maximum(nsum, 1e-300) / np.maximum(cnt, 1)))[back]
    prob = net.prob
    nets = {**{f"calm_{y}": net.open_at(q) for y, q in YEARS.items()}, "calm_today": prob.edge_calm, "calm_plan": prob.edge_calm | prob.edge_plan}
    for k, op in nets.items():
        c = np.isfinite(net.dist(ts, op)) & good
        P[k] = (np.bincount(pid[c], minlength=len(half)) / np.maximum(cnt, 1))[back]
        P[f"{k}_near"] = (np.bincount(pid[c], near[c], len(half)) / np.maximum(nsum, 1e-300))[back]
        print("  routed", k, round(P[k].mean(), 3), flush=True)
    lines = shapely.linestrings(np.stack([cen[i], cen[j]], axis=1))
    lk = gpd.read_parquet(CFG.raw_dir / "coa" / "lakes.parquet").to_crs(CFG.metric_crs)
    lk = lk[lk["NAME"].isin(["Lady Bird Lake", "Lake Austin", "Colorado River"])].geometry
    cr = gpd.read_parquet(CFG.raw_dir / "coa" / "creeks.parquet", columns=["STREAM_NAME", "geometry"]).to_crs(CFG.metric_crs)
    river = shapely.union_all([*lk.buffer(0), *cr[cr["STREAM_NAME"].astype(str).str.upper().isin(["COLORADO RIVER"])].geometry])
    ed = gpd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet", columns=["highway", "ref", "geometry"]).to_crs(CFG.metric_crs)
    ed = ed[ed["highway"] == "motorway"]
    for nm, g in {"x_river": river, "x_i35": shapely.union_all(ed[ed["ref"].fillna("").str.contains("I 35")].geometry),
                  "x_mopac": shapely.union_all(ed[ed["ref"].fillna("").str.contains("Loop 1")].geometry)}.items():
        shapely.prepare(g)
        P[nm] = shapely.intersects(g, lines).astype(int)
    G = t10.set_index("tract").geometry
    P["touch"] = shapely.dwithin(G.loc[P["a"]].to_numpy(), G.loc[P["b"]].to_numpy(), 1.0).astype(int)
    o["k"] = o["veh"].str[:3] + "_" + o["year"].astype(str)
    v = o.pivot_table(index=["a", "b"], columns="k", values="trips", aggfunc="sum", fill_value=0).reset_index()
    P = P.merge(v, on=["a", "b"], how="left")
    P[[c for c in v if c not in "ab"]] = P[[c for c in v if c not in "ab"]].fillna(0)
    P = P[P["routes"] > 0].reset_index(drop=True)
    P.to_parquet(path)
    return P


def run_od(net: Net) -> None:
    import pyfixest as pf

    P = od_pairs(net)
    for v in ("sco", "bic"):
        P[f"trips_{v}"] = P[[f"{v}_{y}" for y in YEARS]].sum(axis=1)
    P["trips"] = P["trips_sco"] + P["trips_bic"]
    for k, c in enumerate(rcs(np.log(P["direct"]), 7).T):
        P[f"sp{k}"] = c
    SP = " + ".join(f"sp{k}" for k in range(6))
    P["bin"] = (P["direct"] // 250).astype(int)
    P["later"] = P["calm_today"] - P["calm_2020"]
    P["plan_gain"] = P["calm_plan"] - P["calm_today"]
    BAR = "x_river + x_i35 + x_mopac + touch"
    rows = []

    def fit(y, x, rhs, fe, d, note, keep=None, vc="a+b"):
        m = pf.fepois(f"{y} ~ {x} + {rhs} | {fe}" if rhs else f"{y} ~ {x} | {fe}", data=d, vcov={"CRV1": vc})
        t = m.tidy()
        for k in keep or [x.split(" + ")[0]]:
            b, s = t.loc[k, "Estimate"], t.loc[k, "Std. Error"]
            rows.append({"model": note, "outcome": y, "term": k, "beta": b, "se": s, "ratio_none_to_full": np.exp(b), "lo": np.exp(b - 1.96 * s),
                         "hi": np.exp(b + 1.96 * s), "ratio_per_10pp": np.exp(b / 10), "p": 2 * (1 - __import__("scipy.stats").stats.norm.cdf(abs(b / s))),
                         "pairs": m._N, "trips": float(d[y].sum())})

    fit("trips", "calm_2020", SP, "a + b", P, "A0 no barriers")
    fit("trips", "calm_2020", f"{SP} + {BAR}", "a + b", P, "A PRIMARY")
    fit("trips", "calm_today", f"{SP} + {BAR}", "a + b", P, "A today's network")
    fit("trips", "calm_2020 + later", f"{SP} + {BAR}", "a + b", P, "A FALSIFICATION later links", ["calm_2020", "later"])
    fit("trips", "calm_2020 + later + plan_gain", f"{SP} + {BAR}", "a + b", P, "A with later and plan links", ["calm_2020", "later", "plan_gain"])
    fit("trips", "calm_2020", BAR, "a + b + bin", P, "A 250 m distance bins")
    fit("trips_sco", "calm_2020", f"{SP} + {BAR}", "a + b", P, "A scooters only")
    fit("trips_bic", "calm_2020", f"{SP} + {BAR}", "a + b", P, "A dockless bikes only")
    fit("trips", "calm_2020", f"{SP} + {BAR}", "a + b", P[P["touch"] == 0], "A non-touching tracts")
    fit("trips", "calm_2020", f"{SP} + {BAR}", "a + b", P[P["direct"].between(800, 4000)], "A 0.5 to 2.5 mi")
    top = P.groupby("a")["trips"].sum().nlargest(10).index
    fit("trips", "calm_2020", f"{SP} + {BAR}", "a + b", P[~(P["a"].isin(top) & P["b"].isin(top))], "A without pairs inside the 10 busiest tracts")
    fit("trips", "x_river + x_i35 + x_mopac + touch", f"{SP} + calm_2020", "a + b", P, "A positive control: barriers", ["x_river", "x_i35", "x_mopac", "touch"])
    for k, c in enumerate(rcs(np.log(P["direct_near"].clip(lower=50)), 7).T):
        P[f"sn{k}"] = c
    SN = " + ".join(f"sn{k}" for k in range(6))
    fit("trips", "calm_2020_near", f"{SN} + {BAR}", "a + b", P, "A short routes weighted up")
    fit("trips", "calm_today_near", f"{SN} + {BAR}", "a + b", P, "A short routes weighted up, today's network")
    Q = od_pairs(net, 1).merge(P[["a", "b", "calm_2020", "calm_2020_near", "trips"]], on=["a", "b"], suffixes=("", "_first"))
    rel = {"redraw_corr_calm_2020": float(Q["calm_2020"].corr(Q["calm_2020_first"])), "redraw_corr_calm_2020_near": float(Q["calm_2020_near"].corr(Q["calm_2020_near_first"]))}
    for k, c in enumerate(rcs(np.log(Q["direct"]), 7).T):
        Q[f"sp{k}"] = c
    fit("trips", "calm_2020", f"{SP} + {BAR}", "a + b", Q, "A second draw of points")
    # B: panel
    L = []
    for y in YEARS:
        L.append(pd.DataFrame({"a": P["a"], "b": P["b"], "year": y, "trips": P[f"sco_{y}"] + P[f"bic_{y}"], "calm": P[f"calm_{y}"],
                               "lead": P["calm_today"] - P["calm_2022"], "direct": P["direct"]}))
    L = pd.concat(L, ignore_index=True)
    L["pair"] = L["a"] + L["b"]
    L["ay"], L["by"] = L["a"] + L["year"].astype(str), L["b"] + L["year"].astype(str)
    L["ld"] = np.log(L["direct"])
    for y in list(YEARS)[1:]:
        L[f"ld{y}"] = L["ld"] * (L["year"] == y)
        L[f"lead{y}"] = L["lead"] * (L["year"] == y)
    DY = " + ".join(f"ld{y}" for y in list(YEARS)[1:])
    fit("trips", "calm", "", "pair + ay + by", L, "B panel")
    fit("trips", "calm", DY, "pair + ay + by", L, "B panel, distance effect may shift by year")
    fit("trips", "calm", DY, "pair + ay + by", L[L["year"].isin([2018, 2019])], "B 2018 to 2019 only")
    fit("trips", "calm", DY, "pair + ay + by", L[L["year"].isin([2019, 2021])], "B 2019 to 2021 only")
    R = pd.DataFrame(rows)
    _save("od_models", R)
    ch = (P["calm_2022"] - P["calm_2018"])
    w = P["trips"]
    info = {"tracts": int(P["a"].nunique()), "pairs": len(P), "trips_in_model": float(w.sum()), "share_pairs_zero": float((w == 0).mean()),
            "mean_calm_2020_trip_weighted": float(np.average(P["calm_2020"], weights=w)), "mean_calm_today_trip_weighted": float(np.average(P["calm_today"], weights=w)),
            "mean_direct_m_trip_weighted": float(np.average(P["direct"], weights=w)), "corr_calm_2020_today": float(P["calm_2020"].corr(P["calm_today"])),
            "pairs_gaining_over_10pp_2018_2022": int((ch > 0.1).sum()), "trips_share_pairs_gaining_over_10pp": float(w[ch > 0.1].sum() / w.sum()),
            "top_10_tract_share_of_trips": float(P.groupby("a")["trips"].sum().nlargest(10).sum() / w.sum())}
    info.update(rel)
    _save("od_info", info)
    print(R.drop(columns=["pairs"]).to_string()); print(json.dumps(info, indent=1))


# ---------------------------------------------------------------- test 3: crashes before and after corridor projects

STREETS = {"primary", "secondary", "tertiary", "unclassified", "residential", "primary_link", "secondary_link", "tertiary_link"}
ON_STREET = ("Bike Lane", "Trail - Shared Use Path (Paved One-Way Bike)", "Trail - Shared Use Path (Paved In-Street)")
W0, W1 = pd.Timestamp("2021-01-01"), pd.Timestamp("2026-10-01")
KINDS = ("injury", "serious", "all")


def crashes() -> gpd.GeoDataFrame:
    c = gpd.read_parquet(CFG.raw_dir / "coa" / "vision_zero_crashes.parquet").to_crs(CFG.metric_crs)
    c = c[~c["is_deleted"]].reset_index(drop=True)
    n = lambda k: pd.to_numeric(c[k], errors="coerce").fillna(0)
    c["t"] = pd.to_datetime(c["crash_timestamp_ct"])
    c["injury"] = (n("tot_injry_cnt") + n("death_cnt")) > 0
    c["serious"] = (n("sus_serious_injry_cnt") + n("death_cnt")) > 0
    c["all"] = True
    c["bike"] = c["units_involved"].fillna("").str.contains("Bicycle|E-scooter|Micromobility")
    e = gpd.read_parquet(CFG.processed_dir / "austin_network_edges.parquet", columns=["highway", "geometry"]).to_crs(CFG.metric_crs)
    k = shapely.STRtree(e.geometry.to_numpy()).nearest(c.geometry.to_numpy())
    c["fwy"] = e["highway"].to_numpy()[k]
    return c[~c["fwy"].isin(["motorway", "motorway_link", "trunk", "trunk_link"])].reset_index(drop=True)


def corridors(net: Net) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Treated corridors and unbuilt control streets, with matching traits. No crash data used."""
    e, prob, done = net.e, net.prob, net.done
    pt = gpd.GeoSeries(gpd.points_from_xy([-97.7429], [30.2682]), crs=4326).to_crs(CFG.metric_crs).iloc[0]
    q = net.pairs.assign(d=done["date"].to_numpy()[net.pairs["s"]])
    q = q[q["d"].notna()].sort_values(["t", "d"]).drop_duplicates("t")
    q["comp"], q["proj"] = done["component_name_full"].to_numpy()[q["s"]], done["project_id"].to_numpy()[q["s"]]
    q = q[q["d"].between("2022-07-01", "2025-06-30") & q["comp"].str.startswith(ON_STREET) & e["highway"].isin(STREETS).to_numpy()[q["t"]]
          & e["in_austin_fp"].to_numpy(bool)[q["t"]]]
    dd = q[["proj", "d"]].drop_duplicates().sort_values(["proj", "d"])
    dd["part"] = (dd.groupby("proj")["d"].diff() > pd.Timedelta(days=90)).groupby(dd["proj"]).cumsum()
    q = q.merge(dd, on=["proj", "d"])
    geo = e.geometry.to_numpy()

    def traits(ix):
        w = prob.edge_miles[ix]
        a = e["aadt"].to_numpy(float)[ix]
        ok = np.isfinite(a)
        g = shapely.union_all(geo[ix])
        return {"miles": w.sum(), "speed": np.average(e["effective_speed_mph"].to_numpy()[ix], weights=w), "lanes": np.average(e["effective_lanes"].to_numpy()[ix], weights=w),
                "aadt": np.average(a[ok], weights=w[ok]) if ok.any() and w[ok].sum() > 0 else np.nan, "km_downtown": g.distance(pt) / 1000, "geometry": g}

    T = []
    for (pr, part), g in q.groupby(["proj", "part"]):
        s = done.loc[g["s"].unique()]
        T.append({"id": f"P{pr}-{part}", "name": s["project_name"].iloc[0], "sponsor": "; ".join(sorted(set(s["project_sponsor"].dropna().astype(str)))),
                  "facility": s["component_name_full"].mode().iloc[0], "first": g["d"].min(), "last": g["d"].max(),
                  "was_calm": np.average(net.bare[g["t"]] <= 2, weights=prob.edge_miles[g["t"]] + 1e-9), **traits(g["t"].to_numpy())})
    T = pd.DataFrame(T)
    T = T[T["miles"] >= 0.1].reset_index(drop=True)
    U = prob.units
    has = np.flatnonzero(prob.edge_unit >= 0)
    dated = pd.Series(net.first.notna().to_numpy()[has] | e["moped_phase"].isin(["Active", "Construction", "Complete"]).to_numpy()[has]).groupby(prob.edge_unit[has]).mean()
    ok = (~U["pipeline"]) & (U["plan_share"] >= 0.5) & (U["austin_share"] >= 0.5) & (U["miles"] >= 0.15) & (U["kind"] != "unnamed") & U["highway"].isin(STREETS)
    ok &= dated.reindex(U.index).fillna(0) < 0.1
    by = pd.Series(has).groupby(prob.edge_unit[has]).apply(np.asarray)
    C = pd.DataFrame([{"id": f"U{u}", "name": U.at[u, "label"], **traits(by[u])} for u in U.index[ok]])
    # a control that touches a treated street shares its intersections
    allT = shapely.union_all(T["geometry"].to_numpy())
    C = C[~shapely.dwithin(C["geometry"].to_numpy(), allT, 30.0)].reset_index(drop=True)
    return T, C


def _count(g, c, tree) -> np.ndarray:
    return tree.query(g.buffer(25.0), predicate="intersects")


def match(t, C, *, k=10, extra=None) -> np.ndarray:
    ok = (np.abs(C["speed"] - t["speed"]) <= 5) & (np.abs(C["lanes"] - t["lanes"]) <= 1)
    if np.isfinite(t["aadt"]):
        ok &= C["aadt"].between(t["aadt"] / 2, t["aadt"] * 2)
    z = lambda d: np.column_stack([d["speed"], d["lanes"], np.log(d["aadt"].fillna(C["aadt"].median()).clip(lower=100)), np.log(d["km_downtown"] + 0.5)])
    A, b = z(C), z(pd.DataFrame([t]))
    sd = A.std(0)
    if extra is not None:
        A, b, sd = np.column_stack([A, extra[0]]), np.column_stack([b, [extra[1]]]), np.append(sd, extra[0].std() / 2)
    d = (((A - b) / sd) ** 2).sum(1)
    d[~ok.to_numpy()] = np.inf
    o = np.argsort(d)[:k]
    return o[np.isfinite(d[o])]


def mh(a, b, c, d) -> float:
    """Mantel-Haenszel ratio of (after/before) in treated (b/a) to (after/before) in controls (d/c)."""
    n = np.maximum(a + b + c + d, 1e-9)
    return float((b * c / n).sum() / (a * d / n).sum())


def run_safety(net: Net) -> None:
    T, C = corridors(net)
    c = crashes()
    tree = shapely.STRtree(c.geometry.to_numpy())
    ct = c["t"].to_numpy()
    hit = {"T": [_count(g, c, tree) for g in T["geometry"]], "C": [_count(g, c, tree) for g in C["geometry"]]}
    flag = {k: c[k].to_numpy() for k in (*KINDS, "bike")}
    d180, d30m = pd.Timedelta(days=180), pd.DateOffset(months=30)
    T["pre0"] = (T["first"] - d180 - d30m).clip(lower=W0); T["pre1"] = T["first"] - d180
    T["post0"] = T["last"]; T["post1"] = (T["last"] + d30m).clip(upper=W1)

    def n(ix, k, a, b):
        t = ct[ix]
        return int((flag[k][ix] & (t >= np.datetime64(a)) & (t < np.datetime64(b))).sum())

    def stacks(matcher, sub=None, windows=("pre0", "pre1", "post0", "post1")):
        out = []
        for i, t in T.iterrows():
            if sub is not None and not sub[i]:
                continue
            m = matcher(i, t)
            if len(m) < 3:
                continue
            w = [t[x] for x in windows] if isinstance(windows, tuple) else windows(t)
            r = {"i": i, "m": m}
            for k in KINDS:
                r[k] = np.array([n(hit["T"][i], k, w[0], w[1]), n(hit["T"][i], k, w[2], w[3])])
                r[k + "_c"] = np.array([[n(hit["C"][j], k, w[0], w[1]), n(hit["C"][j], k, w[2], w[3])] for j in m])
            out.append(r)
        return out

    rng = np.random.default_rng(SEED)

    def summarize(S, note, kinds=KINDS):
        rows = []
        for k in kinds:
            a, b = np.array([s[k] for s in S], float).T
            cc = np.array([s[k + "_c"].sum(0) for s in S], float)
            est = mh(a, b, cc[:, 0], cc[:, 1])
            bs = []
            for _ in range(2000):
                q = rng.integers(0, len(S), len(S))
                bs.append(mh(a[q], b[q], cc[q, 0], cc[q, 1]))
            pl = []
            for _ in range(1000):  # pretend some controls, adding up to the same length, were the project
                z = np.empty((len(S), 4))
                for h, s in enumerate(S):
                    o = rng.permutation(len(s["m"]))
                    cum = np.cumsum(C["miles"].to_numpy()[s["m"][o]])
                    p = min(int(np.searchsorted(cum, T.at[s["i"], "miles"])) + 1, len(o) // 2)
                    f = s[k + "_c"][o]
                    z[h] = [*f[:p].sum(0), *f[p:].sum(0)]
                pl.append(np.log(mh(*z.T)))
            pl = np.array(pl)
            lo, hi = np.nanquantile(bs, [0.025, 0.975])
            se = np.nanstd(np.log(np.maximum(bs, 1e-6)))
            rows.append({"analysis": note, "outcome": k, "corridors": len(S), "before": a.sum(), "after": b.sum(), "ctrl_before": cc[:, 0].sum(), "ctrl_after": cc[:, 1].sum(),
                         "ratio": est, "lo": lo, "hi": hi, "p_placebo": float((np.abs(pl - np.median(pl)) >= abs(np.log(est))).mean()), "placebo_sd_log": pl.std(),
                         "smallest_detectable_drop_pct": 100 * (1 - np.exp(-2.8 * max(se, pl.std())))})
        return rows

    base = {i: match(t, C) for i, t in T.iterrows()}
    S = stacks(lambda i, t: base[i])
    kept = [s["i"] for s in S]
    R = summarize(S, "PRIMARY matched")

    def with_pre(i, t):
        yr = max((t["pre1"] - t["pre0"]).days / 365.25, 0.1)
        rate = lambda k, m: np.log((k + 0.5) / m / yr)
        x = np.array([rate(n(h, "injury", t["pre0"], t["pre1"]), m) for h, m in zip(hit["C"], C["miles"])])
        return match(t, C, extra=(x, rate(n(hit["T"][i], "injury", t["pre0"], t["pre1"]), t["miles"])))

    S2 = stacks(with_pre)
    R += summarize(S2, "RTM: also matched on before-period crash rate")
    vz = ~T["sponsor"].str.contains("Vision Zero|Speed Management").to_numpy()
    R += summarize(stacks(lambda i, t: base[i], vz), "RTM: no safety-program sponsor")
    mid = lambda t: t["pre0"] + (t["pre1"] - t["pre0"]) / 2
    R += summarize(stacks(lambda i, t: base[i], windows=lambda t: [t["pre0"], mid(t), mid(t), t["pre1"]]), "PLACEBO: second half of before period vs first half")
    R += summarize(stacks(lambda i, t: base[i], (T["was_calm"] < 0.5).to_numpy()), "streets that were high-stress before")
    R += summarize(stacks(lambda i, t: base[i], T["facility"].str.contains("Protected|One-Way").to_numpy()), "protected or raised only")

    # Empirical Bayes: what the street type predicts, blended with what was observed, so one bad year is not taken as the norm
    import statsmodels.api as sm
    X = lambda d: np.column_stack([np.ones(len(d)), d["speed"] / 10, d["lanes"], np.log(d["aadt"].fillna(C["aadt"].median()).clip(lower=100)), d["km_downtown"] / 10, np.log(d["miles"])])
    unit_mi = float(C["miles"].median())
    for k in KINDS:
        a0, a1 = W0, pd.Timestamp("2023-01-01")
        y = np.array([n(h, k, a0, a1) for h in hit["C"]], float)
        off = np.full(len(C), np.log((a1 - a0).days / 365.25))
        b0 = ppml(y, X(C), off)[0]
        f = sm.NegativeBinomial(y, X(C), offset=off).fit(disp=0, method="bfgs", maxiter=500, start_params=np.append(b0, 0.8))
        al = f.params[-1]
        # the curve is fitted on ~0.3 mi pieces, so a 2 mi corridor is priced as that many pieces, not as one long one
        pieces = (T["miles"] / unit_mi).to_numpy()
        rate = np.exp(X(T.assign(miles=unit_mi)) @ f.params[:-1]) * pieces
        cnt = lambda p, q: sum(n(h, k, p, q) for h in hit["C"]) / ((q - p).days / 365.25)
        ref = cnt(a0, a1)
        # two priors: the fitted crash curve, and the matched streets' own per-mile rate (pieces share end intersections,
        # so adding up pieces of the curve overstates a long corridor; the matched rate has the same flaw to a smaller degree)
        by_i = {s["i"]: s for s in S}
        for prior in ("crash curve", "matched-street rate"):
            ob, ex, rows = [], [], []
            for i in kept:
                t = T.loc[i]
                y0, y1 = (t["pre1"] - t["pre0"]).days / 365.25, (t["post1"] - t["post0"]).days / 365.25
                if prior == "crash curve":
                    mu = rate[i] * y0 * cnt(t["pre0"], t["pre1"]) / ref
                else:
                    mu = by_i[i][k + "_c"][:, 0].sum() / C["miles"].to_numpy()[base[i]].sum() * t["miles"]
                w = 1 / (1 + al / max(pieces[i], 1.0) * mu)
                obs = n(hit["T"][i], k, t["pre0"], t["pre1"])
                eb = w * mu + (1 - w) * obs
                ob.append(n(hit["T"][i], k, t["post0"], t["post1"])); ex.append(eb / y0 * y1 * cnt(t["post0"], t["post1"]) / cnt(t["pre0"], t["pre1"]))
                rows.append((obs, mu, eb))
            ob, ex, rows = np.array(ob, float), np.array(ex), np.array(rows)
            q = [rng.integers(0, len(ob), len(ob)) for _ in range(4000)]
            bs = np.array([ob[j].sum() / ex[j].sum() for j in q])
            R.append({"analysis": f"RTM: Empirical Bayes, {prior}", "outcome": k, "corridors": len(ob), "before": rows[:, 0].sum(), "after": ob.sum(), "ctrl_before": rows[:, 1].sum(), "ctrl_after": ex.sum(),
                      "ratio": ob.sum() / ex.sum(), "lo": np.quantile(bs, 0.025), "hi": np.quantile(bs, 0.975), "p_placebo": np.nan, "placebo_sd_log": np.nan, "smallest_detectable_drop_pct": np.nan})
    R = pd.DataFrame(R)
    _save("safety_results", R)
    for tag, (a, b) in {"before": ("pre0", "pre1"), "after": ("post0", "post1")}.items():
        for k in (*KINDS, "bike"):
            T[f"{k}_{tag}"] = [n(hit["T"][i], k, t[a], t[b]) for i, t in T.iterrows()]
    T["controls"] = [len(base[i]) for i in T.index]
    T["yrs_before"], T["yrs_after"] = (T["pre1"] - T["pre0"]).dt.days / 365.25, (T["post1"] - T["post0"]).dt.days / 365.25
    _save("safety_corridors", T.drop(columns="geometry"))
    K = T.loc[kept]
    cm = C.iloc[np.concatenate([base[i] for i in kept])]
    a, b = np.array([s["injury"] for s in S], float).T
    cc = np.array([s["injury_c"].sum(0) for s in S], float)
    loo = [mh(*(np.delete(v, j) for v in (a, b, cc[:, 0], cc[:, 1]))) for j in range(len(S))]
    used = np.unique(np.concatenate([base[i] for i in kept]))
    cb = {y: sum(n(hit["C"][j], "bike", pd.Timestamp(f"{y}-01-01"), pd.Timestamp(f"{y + 1}-01-01")) for j in used) for y in range(2021, 2026)}
    # before-period injury crashes the matched streets' per-mile rate would imply on the treated miles
    imp = sum(s["injury_c"][:, 0].sum() / C["miles"].to_numpy()[s["m"]].sum() * T.at[s["i"], "miles"] for s in S)
    info = {"before_injury_observed_vs_matched_rate": [float(a.sum()), float(imp)], "same_after_matching_on_crash_rate": float(sum(s["injury_c"][:, 0].sum() / C["miles"].to_numpy()[s["m"]].sum() * T.at[s["i"], "miles"] for s in S2)),
            "injury_ratio_drop_one_corridor": [min(loo), max(loo)], "bike_scooter_crashes_on_controls_by_year": cb, "corridors_found": len(T), "corridors_matched": len(kept), "treated_miles": float(K["miles"].sum()), "control_pool": len(C), "distinct_controls_used": int(cm["id"].nunique()),
            "median_years_before": float(K["yrs_before"].median()), "median_years_after": float(K["yrs_after"].median()),
            "bike_scooter_crashes_before": int(K["bike_before"].sum()), "bike_scooter_crashes_after": int(K["bike_after"].sum()),
            "bike_rate_before_per_year": float((K["bike_before"] / K["yrs_before"]).sum()), "bike_rate_after_per_year": float((K["bike_after"] / K["yrs_after"]).sum()),
            "balance": {v: [float(K[v].mean()), float(cm[v].mean())] for v in ("speed", "lanes", "aadt", "km_downtown", "miles")},
            "injury_crashes_per_mile_year_before": [float(K["injury_before"].sum() / (K["miles"] * K["yrs_before"]).sum()),
                                                    float(sum(s["injury_c"][:, 0].sum() for s in S) / sum(C["miles"].to_numpy()[s["m"]].sum() * T.at[s["i"], "yrs_before"] for s in S))]}
    _save("safety_info", info)
    print(R.round(3).to_string()); print(json.dumps(info, indent=1))


# ---------------------------------------------------------------- test 4: delivery pace


def _kind(c: str) -> str:
    c = str(c)
    if c.startswith("Bike Lane - Protected"):
        return "protected lane"
    if c == "Trail - Unpaved":
        return "unpaved trail"
    if c.startswith("Trail"):
        return "paved path"
    if c in ("Neighborhood Bikeway", "Shared Street"):
        return "neighborhood bikeway"
    return "buffered or painted lane" if c.startswith("Bike Lane") else "other"


TOP = ("protected lane", "paved path", "neighborhood bikeway")


def new_miles(m: gpd.GeoDataFrame, *, step=10.0, reach=25.0, ang=30.0) -> np.ndarray:
    """Miles each row adds that no earlier row (or earlier part of itself) already covers with a parallel line within ``reach``."""
    xy, br, row, part, arc = [], [], [], [], []
    k = 0
    for r, g in enumerate(m.geometry):
        for ln in getattr(g, "geoms", [g]):
            n = max(int(round(ln.length / step)), 1)
            s = (np.arange(n) + 0.5) * ln.length / n
            p = shapely.get_coordinates(shapely.line_interpolate_point(ln, s))
            a = shapely.get_coordinates(shapely.line_interpolate_point(ln, np.maximum(s - 8, 0)))
            b = shapely.get_coordinates(shapely.line_interpolate_point(ln, np.minimum(s + 8, ln.length)))
            xy.append(p); br.append(np.degrees(np.arctan2(b[:, 1] - a[:, 1], b[:, 0] - a[:, 0])) % 180)
            row.append(np.full(n, r)); part.append(np.full(n, k)); arc.append(s); k += 1
    seg = np.concatenate([np.full(len(p), l) for p, l in zip(xy, [ln.length / max(int(round(ln.length / step)), 1) for g in m.geometry for ln in getattr(g, "geoms", [g])])])
    xy, br, row, part, arc = (np.concatenate(v) for v in (xy, br, row, part, arc))
    q = cKDTree(xy).query_pairs(reach, output_type="ndarray")
    lo, hi = q.min(1), q.max(1)
    d = np.abs(br[lo] - br[hi]); d = np.minimum(d, 180 - d)
    ok = (d <= ang) & ((part[lo] != part[hi]) | (np.abs(arc[lo] - arc[hi]) > 100))
    lo, hi = lo[ok], hi[ok]
    o = np.argsort(hi, kind="stable")
    lo, hi = lo[o], hi[o]
    ptr = np.searchsorted(hi, np.arange(len(xy) + 1))
    keep = np.ones(len(xy), bool)
    for i in np.unique(hi):
        if keep[lo[ptr[i]:ptr[i + 1]]].any():
            keep[i] = False
    return np.bincount(row[keep], seg[keep], len(m)) / MI


def run_pace(net=None) -> None:
    m = moped()
    m["kind"] = m["component_name_full"].map(_kind)
    au = load_austin_boundary(CFG).geometry.iloc[0]
    m = m[m["phase"].ne("On hold")]
    rank = {"Complete": 0, "Construction": 1, "Active": 2, "Potential": 3}
    m["o1"] = m["phase"].map(rank)
    m["raw_mi"] = m.length / MI
    out, info = [], {}
    for area in ("all", "austin"):
        d = m if area == "all" else m.assign(geometry=m.geometry.intersection(au))
        d = d[~d.geometry.is_empty & d.geometry.geom_type.isin(["LineString", "MultiLineString"])]
        hc = d[d["kind"].isin(TOP)].sort_values(["o1", "date"], na_position="first", kind="stable").reset_index(drop=True)
        hc["net_mi"] = new_miles(hc)
        done = hc[hc["phase"] == "Complete"]
        yr = done["date"].dt.year
        y = done.groupby(yr)["net_mi"].sum().reindex(range(2010, 2027), fill_value=0)
        rw = done.assign(r=done.length / MI).groupby(yr)["r"].sum().reindex(y.index, fill_value=0)
        city = done[done["project_lead"].fillna("").str.contains("COA")].groupby("date")["net_mi"].sum()
        city = city.groupby(city.index.year).sum().reindex(y.index, fill_value=0)
        by = done.pivot_table(index=yr, columns="kind", values="net_mi", aggfunc="sum", fill_value=0).reindex(y.index, fill_value=0)
        out.append(pd.DataFrame({"area": area, "year": y.index, "net_new_mi": y.to_numpy(), "as_drawn_mi": rw.to_numpy(), "city_led_mi": city.to_numpy(), **{k: by[k].to_numpy() for k in by}}))
        left = {k: float(hc.loc[hc["phase"] == k, "net_mi"].sum()) for k in rank}
        rem = left["Construction"] + left["Active"] + left["Potential"]
        w = y.loc[2016:2025].to_numpy()
        five = np.convolve(w, np.ones(5) / 5, "valid")
        import statsmodels.api as sm
        f = sm.OLS(w, sm.add_constant(np.arange(10.0))).fit()
        ci = f.conf_int()[1]
        t19 = (y.loc[2016:2020].mean(), y.loc[2021:2025].mean())
        p5 = float(y.loc[2021:2025].mean())
        info[area] = {"complete_net_mi": left["Complete"], "remaining_net_mi": rem, **{f"remaining_{k}": left[k] for k in list(rank)[1:]},
                      "pace_2016_2025": float(w.mean()), "pace_2016_2020": float(t19[0]), "pace_2021_2025": p5, "so_far_2026": float(y.loc[2026]),
                      "trend_mi_per_year_each_year": float(f.params[1]), "trend_ci": [float(ci[0]), float(ci[1])],
                      "finish_at_2021_2025_pace": 2027 + rem / p5, "finish_range": [2027 + rem / five.max(), 2027 + rem / five.min()],
                      "finish_if_trend_continues": float(next((2026 + n for n in range(1, 200) if sum(max(f.params[0] + f.params[1] * (10 + k), 0) for k in range(1, n + 1)) >= rem), np.nan)),
                      "city_led_share_2021_2025": float(city.loc[2021:2025].sum() / y.loc[2021:2025].sum()),
                      "pace_needed_to_finish_by_2042": rem / 16}
    c = m[m["phase"] == "Complete"]
    dt = c["date"]
    ph = (dt.dt.month == 1) & (dt.dt.day == 1)
    r16 = dt.dt.year.between(2016, 2025)
    info["dates"] = {"complete_components": len(c), "with_date": int(dt.notna().sum()), "jan_1_placeholder": int(ph.sum()), "jan_1_2000": int((dt == "2000-01-01").sum()),
                     "jan_1_since_2016": int((ph & r16).sum()), "miles_share_with_real_day_since_2016": float(c.loc[r16 & ~ph, "raw_mi"].sum() / c.loc[r16, "raw_mi"].sum()),
                     "high_comfort_miles_dated_before_2010": float(c.loc[(dt.dt.year < 2010) & c["kind"].isin(TOP), "raw_mi"].sum())}
    Y = pd.concat(out)
    _save("pace_by_year", Y); _save("pace_info", info)
    print(Y.round(1).to_string()); print(json.dumps(info, indent=1))


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    which = sys.argv[1:] or ["acs", "acs_change", "od", "safety", "pace"]
    net = Net() if set(which) - {"pace"} else None
    for w in which:
        print(f"\n===== {w}")
        globals()[f"run_{w}"](net)
