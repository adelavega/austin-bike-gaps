"""Facts for one chosen route: traffic and speed on its streets, City plan status, whose land its links cross, and what a
protected lane on the big street beside it would do instead."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from atx_bike.greenways import network as gn
from atx_bike.greenways import routes as rt

OUT = Path("data/outputs/greenways")


class Facts:
    def __init__(self, m, judge):
        self.m, self.J = m, judge
        p = m.n.piece
        q = pd.read_parquet(OUT / "quiet_edges.parquet").drop_duplicates("edge_id").set_index("edge_id")
        cols = ["edge_id", "facility_full_plan", "facility_funded_pipeline", "facility_built_today", "is_planned_aaa", "moped_project_name", "moped_phase"]
        e = pd.read_parquet("data/outputs/prioritization/austin_master_edges_with_moped.parquet", columns=cols).drop_duplicates("edge_id").set_index("edge_id")
        self.q, self.e = q.reindex(p["edge_id"]).reset_index(), e.reindex(p["edge_id"]).reset_index()
        d = gpd.read_parquet("data/raw/coa/asmp_bike_plan_2023.parquet").to_crs(p.crs)
        nb = d[d["FacilityType"].fillna("").str.contains("Neighborhood Bikeway")]
        self.plan = {k: shapely.union_all(nb.geometry[v].to_numpy()).buffer(20) for k, v in {
            "open": nb["PhaseSimple"].eq("Complete"), "any": nb["PhaseSimple"].notna()}.items()}
        self.links = gpd.read_parquet(OUT / "links.parquet").set_index("link_id")

    def __call__(self, r) -> dict:
        m, p = self.m, self.m.n.piece
        pc = pd.unique(np.asarray(r["pieces"]))
        L, kind = p["len"].to_numpy()[pc], m.kind[pc]
        st = kind == gn.QUIET
        w = lambda c, k=st: float(np.average(np.nan_to_num(self.q[c].to_numpy(float)[pc[k]]), weights=L[k])) if k.any() else 0.0
        adt = np.nan_to_num(self.q["adt_est"].to_numpy(float)[pc])
        names = p["name"].to_numpy()[pc]
        by = pd.DataFrame({"n": names[st], "L": L[st], "a": adt[st] * L[st]}).groupby("n").sum()
        by = by[(by["L"] > 100) & (by.index != "")]
        worst = (by["a"] / by["L"]).sort_values(ascending=False)
        plan = self.e["facility_full_plan"].astype(str).to_numpy()[pc]
        out = {"adt_mean": w("adt_est"), "over_1500_mi": float(L[st & (adt > 1500)].sum() / gn.MILE), "p_v85_over_30": w("p_v85_over_30"),
               "p_v85_over_25": w("p_v85_over_25"), "busiest": [(k, int(round(v, -1))) for k, v in worst.head(3).items()],
               "planned_nb": float(L[plan == "neighborhood_bikeway"].sum() / L.sum()), "planned_any": float(L[self.e["is_planned_aaa"].fillna(False).to_numpy(bool)[pc]].sum() / L.sum()),
               "moped": sorted({str(x) for x in self.e["moped_project_name"].to_numpy()[pc[st]] if isinstance(x, str) and x})[:4]}
        k = self.links.loc[p["link_id"].to_numpy()[pc[kind == gn.LINK]]]
        out["link_list"] = [{"id": i, "cls": a["class"], "m": round(a["length_m"]), "barrier": a["barrier"], "land": a["land"], "cost": int(a["cost_central"]), "near": a["near"],
                             "there": bool(a["path_there"]), "planned": a["planned"], "notes": a["notes"], "xy": [round(c, 1) for c in shapely.get_coordinates(a["geometry"].centroid)[0]]} for i, a in k.iterrows()]
        X = m.n.cross.iloc[r["crosses"]]
        g = shapely.union_all(p.geometry.to_numpy()[pc])
        out["city"] = {k: round(shapely.length(shapely.intersection(g, v)) / shapely.length(g), 2) for k, v in self.plan.items()}
        out["cross_list"] = [{"at": f"{a['name']}", "street": a["street"], "lanes": float(a["lanes"]), "speed": float(a["speed"]), "price": float(a["price"]), "xy": [float(a["x"]), float(a["y"])]} for _, a in X.iterrows()]
        return out

    def versus_lane(self, r) -> list[dict]:
        """The one or two big streets this route could stand in for, and the same money question asked of each."""
        out = []
        for v in rt.rivals(self.m, r["build"])[:2]:
            if v["cover"] < 0.3 or v["mi"] < 0.4:
                continue
            g = rt.lane_instead(self.m, self.J, v["pieces"])
            out.append({"street": v["name"], "beside": round(v["cover"], 2), "mi": round(v["mi"], 2)} | {k: (round(x, 3) if not isinstance(x, np.ndarray) else x.tolist()) for k, x in g.items()})
        return out
