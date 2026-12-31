"""Traffic counts used to fit the South 5th car model, as two cases: 2015 counts and recent estimates."""
import numpy as np
import pandas as pd

from atx_bike.greenways.diverter_net import S5


def tables():
    """Counts and 2023 estimates by street block; `on` turns a block into its row in the network."""
    return pd.read_parquet(S5 / "count_seg.parquet"), pd.read_parquet(S5 / "aadt_seg.parquet")


def by_row(m):
    c, a = tables()
    on = m.s.reset_index().groupby("block")["index"].first()
    c["seg"] = c.block.map(on)
    a["seg"] = a.block.map(on)
    return c.dropna(subset="seg").astype({"seg": int}), a.dropna(subset="seg").astype({"seg": int}).set_index("seg")


def gate_trips(m, case):
    c, a = by_row(m)
    s = m.s
    g = s.loc[m.gates]
    nl = a.nl[m.gates].values
    v = a.aadt23[m.gates].fillna(1200).values / np.maximum(nl, 1)
    cap = np.where(g.hw.str.contains("link"), 5000, np.where(g.cls.isin(["residential", "unclassified"]), 1200, np.where(g.cls == "tertiary", 4000, 60000)))
    v = np.minimum(v, cap)
    # clean values for the big gateways, two-way cars a day
    big = {"South Lamar Boulevard": 29000 if case == "recent" else 40000, "South 1st Street": 22000 if case == "recent" else 26500}
    for i, k in enumerate(m.gates):
        n = g["name"].iloc[i]
        if g.cls.iloc[i] == "primary" and n == "South Lamar Boulevard":
            one = s.ow[k] != 0
            v[i] = big[n] / (2 if one else 1)
        if case == "2015" and k in set(c.seg[c.year == 2015]):
            v[i] = c.v[(c.year == 2015) & (c.seg == k)].mean()
    return v


def targets(m, case):
    """Blocks, target cars a day and weights."""
    c, a = by_row(m)
    s = m.s
    rows = {}
    if case == "2015":
        for y, w in ((2010, 0.5), (2015, 1.0)):
            for k, v in c[c.year == y].groupby("seg").v.mean().items():
                rows[k] = (v, w)
        rows = {k: v for k, v in rows.items() if s["name"][k] != "College Avenue"}
        # recent estimates only steer streets that were never counted
        q = a[(a.nl == 1) & s.cls.reindex(a.index).isin(["residential", "tertiary", "unclassified"]) & (s.gate.reindex(a.index) == "")]
        for k in q.index:
            if k not in rows and q.aadt23[k] > 20:
                rows[k] = (max(q.aadt23[k] * 1.3, 80), 0.12)
    else:
        q = a[(a.nl == 1) & ~s.hw.reindex(a.index).str.contains("link")]
        for k in q.index:
            if q.aadt23[k] > 20:
                w = {"primary": 0.5, "secondary": 0.5, "tertiary": 0.5}.get(s.cls[k], 0.15)
                rows[k] = (max(q.aadt23[k], 60), w)
    seg = np.array(sorted(rows))
    return seg, np.array([rows[k][0] for k in seg]), np.array([rows[k][1] for k in seg])
