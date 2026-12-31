"""Diverters, one-way blocks and turn bans, and what each plan does to traffic, access and driving distance."""
import numpy as np
import pandas as pd

from atx_bike.greenways.diverter_model import uses
from atx_bike.greenways.diverter_net import M

AB = {"5": "South 5th Street", "D": "Dawson Road", "B": "Bouldin Avenue", "6": "South 6th Street", "3": "South 3rd Street", "2": "South 2nd Street", "4": "South 4th Street", "OC": "Oak Crest Avenue", "GV": "Garden Villa Lane", "RW": "Ray Wood Drive", "BS": "Barton Skyway", "C": "Cumberland Road", "BR": "Briar Street"}
ROUTE = ["Dawson Road", "South 5th Street", "Cumberland Road", "Ray Wood Drive", "Barton Skyway", "Garden Villa Lane"]


def full(n):
    return AB.get(n, n)


class Plans:
    def __init__(self, model):
        self.m = model
        s = model.s
        self.names = {}
        for r in s.itertuples():
            for n in (r.a, r.b):
                self.names.setdefault(n, set()).add(r.name)
        self.E, self.F = model.T["E"], model.T["F"]
        self.route_blocks()

    def node(self, a, b):
        """Junction of two streets; if there are several, the list from north to south."""
        a, b = full(a), full(b)
        q = [n for n, v in self.names.items() if a in v and any(x.startswith(b) for x in v)]
        if not q:  # streets that meet across a small island
            x = [n for n, v in self.names.items() if a in v]
            z = [n for n, v in self.names.items() if any(k.startswith(b) for k in v)]
            d, n = min((np.hypot(self.m.pts[i][0] - self.m.pts[j][0], self.m.pts[i][1] - self.m.pts[j][1]), i) for i in x for j in z)
            assert d < 150, (a, b)
            q = [n]
        return sorted(q, key=lambda n: -self.m.pts[n][1])

    def y(self, a, b, pick=0):
        return self.m.pts[self.node(a, b)[pick]][1]

    def between(self, street, a, b):
        """States on a street between two cross streets."""
        s = self.m.s
        ya, yb = np.mean([self.m.pts[n][1] for n in self.node(street, a)]), np.mean([self.m.pts[n][1] for n in self.node(street, b)])
        lo, hi = min(ya, yb), max(ya, yb)
        q = s[(s.name == full(street))]
        c = q.geometry.interpolate(0.5, normalized=True).y
        return q[(c > lo) & (c < hi)].index.values

    def mid(self, street, a, b):
        """Middle of the block between two cross streets: the turns a mid-block diverter forbids."""
        k = self.between(street, a, b)
        s = self.m.s
        blocks = s.block[k].unique()
        full_ = [x for x in blocks if (s.half[s.block == x] > 0).all()]
        assert full_, (street, a, b)
        x = max(full_, key=lambda v: s.m[s.block == v].sum())
        n = f"mid{x}"
        return self.at(n, lambda e, f: True), self.m.pts[n]

    def at(self, node, rule):
        s = self.m.s
        out = np.zeros(len(self.E), bool)
        for i, (e, f) in enumerate(zip(self.E, self.F)):
            end = s.b[e // 2] if e % 2 == 0 else s.a[e // 2]
            if end == node and (e // 2) != (f // 2) and rule(e // 2, f // 2):
                out[i] = True
        return out

    def upstream(self, block, heading):
        """The corner where cars enter a block heading north or south."""
        s = self.m.s
        q = s[s.block == block]
        ends = [n for n in {*q.a, *q.b} if not n.startswith("mid")]
        return min(ends, key=lambda n: self.m.pts[n][1] * (1 if heading == "N" else -1))

    def leg(self, node, toward):
        """Compass side of each block touching a junction."""
        s = self.m.s
        p = np.array(self.m.pts[node])
        g = s.geometry[toward]
        q = np.array(g.interpolate(60 if s.a[toward] == node else g.length - 60).coords[0])
        d = q - p
        a = np.degrees(np.arctan2(d[1], d[0]))
        # the grid here leans about 28 degrees; name legs by the street grid
        a = (a - 62 + 90 + 360) % 360
        return "E" if a < 45 or a >= 315 else ("N" if a < 135 else ("W" if a < 225 else "S"))

    def build(self, items):
        ft = np.zeros(len(self.E), bool)
        fs = np.zeros(self.m.n, bool)
        sites = []
        s = self.m.s
        for it in items:
            kind = it[0]
            if kind == "cut":
                x, p = self.mid(*it[1:4])
                ft |= x
                sites.append((kind, p, it))
            elif kind == "block":  # filter in the middle of one numbered block
                n = f"mid{it[1]}"
                ft |= self.at(n, lambda e, f: True)
                sites.append((kind, self.m.pts[n], it))
            elif kind == "enter":  # half closure: cars may not enter this block heading N or S; they may still leave it
                n = self.upstream(it[1], it[2])
                ft |= self.at(n, lambda e, f: s.block[f] == it[1])
                sites.append((kind, self.m.pts[n], it))
            elif kind == "diag":  # diagonal diverter: groups such as "NE" "SW"
                n = self.node(it[1], it[2])[0]
                g1 = it[3]
                L = {k: self.leg(n, k) for k in self.m.T["inc"][n]}
                ft |= self.at(n, lambda e, f: (L[e] in g1) != (L[f] in g1))
                sites.append((kind, self.m.pts[n], it))
            elif kind == "median":  # keeps cross-street cars out of the bikeway crossing: right turns only
                n = self.node(it[1], it[2])[0]
                K = self.m.T["K"]
                x = self.at(n, lambda e, f: True)
                ft |= x & (K != "R")
                sites.append((kind, self.m.pts[n], it))
            elif kind == "oneway":  # street, from, to, allowed direction N or S
                for k in self.between(*it[1:4]):
                    north = s.geometry[k].coords[-1][1] > s.geometry[k].coords[0][1]
                    a_to_b = 2 * k
                    ok_ = a_to_b if north == (it[4] == "N") else a_to_b + 1
                    fs[ok_ ^ 1] = True
                sites.append((kind, None, it))
            elif kind == "ban":  # street a, street b, from leg, to leg
                for n in self.node(it[1], it[2]):
                    L = {k: self.leg(n, k) for k in self.m.T["inc"][n]}
                    ft |= self.at(n, lambda e, f: L[e] in it[3] and L[f] in it[4])
                sites.append((kind, self.m.pts[self.node(it[1], it[2])[0]], it))
        return ft, fs, sites

    def route_blocks(self):
        """Blocks of the South 5th route, by matching the drawn route line."""
        import geopandas as gpd

        s = self.m.s
        g = gpd.read_file("research/greenways/routes.geojson").to_crs(s.crs)
        line = g[g.name.str.contains("South 5th")].geometry.iloc[0]
        self.line = line
        q = [s.geometry.interpolate(f, normalized=True).distance(line) for f in (0.2, 0.5, 0.8)]
        near = (pd.concat(q, axis=1).max(axis=1) < 40) & (s.gate == "")
        self.route = np.flatnonzero(near)
        self.north = np.array([i for i in self.route if s.name[i] in ("Dawson Road", "South 5th Street")])

    def run(self, items, od, slow=1.0):
        ft, fs, sites = self.build(items)
        r = self.m.route(ft, fs, slow=slow)
        x = self.m.flows(r, od)
        lost = float((od * (r["arr"] < 0).mean(1))[od > 0].sum() - od[np.arange(len(od)), np.arange(len(od))].sum())
        return r, x, self.m.two_way(x), lost, sites

    def zones_added(self, r0, r1, od):
        """Added driving per one-way trip for homes on each block: metres and seconds, averaged over their trips."""
        m = self.m
        from atx_bike.greenways.diverter_model import back

        g = np.repeat(m.s.m.values, 2).astype(float)
        out = []
        for r in (r0, r1):
            a = back(r["pred"], r["order"], r["cnt"], r["arr"], g)
            ng = m.ng
            w = od[ng:]
            wt = od[:, ng:].T
            out.append(((a[ng:] * w).sum(1) + (a[:, ng:].T * wt).sum(1)) / np.maximum(w.sum(1) + wt.sum(1), 1e-9))
        return out[1] - out[0]

    def summary(self, v0, v1):
        """Bikeway sections, side streets that gain traffic, and change on the big streets."""
        s = self.m.s
        L = s.m.values
        rt = self.route
        y = s.geometry.interpolate(0.5, normalized=True).y.values
        cut = [self.y("5", "Christopher Street"), self.y("5", "West Mary Street"), self.y("5", "West Oltorf Street"), self.y("5", "Cumberland Road")]
        names = ["Barton Springs-Christopher", "Christopher-Mary", "Mary-Oltorf", "Oltorf-Cumberland", "Cumberland-Banister"]
        sec = np.digitize(-y[rt], [-c for c in cut])
        rows = {}
        for i, n in enumerate(names):
            k = rt[sec == i]
            rows[n] = (np.average(v0[k], weights=L[k]).round(), np.average(v1[k], weights=L[k]).round(), v0[k].max().round(), v1[k].max().round())
        return rows
