"""What was tried on each bikeway, from easy fixes to car filters, and the numbers for each.

    python -m atx_bike.greenways.area_options grover          # every option, both traffic cases, 20 seconds to 2 minutes
    python -m atx_bike.greenways.area_options grover stress   # the pick again, with other driver habits

Places are written with street names. ("half", street, cross, "N") is a half closure: cars may not drive into the street at that
corner heading for the north end of the route. ("full", street, a, b) is a filter in the block between two cross streets.
Lanes are (street, a, b, kind): from cross street a to b, or the whole street when both are None.
"""
import json
import sys

import numpy as np
import pandas as pd

from atx_bike.greenways.area_model import CASES, HOME, Route, Tester, model

RUSH = 830  # cars a day that make about 50 an hour in the busier direction at rush hour, if a tenth of the day's cars come in one hour, 60% of them one way
SHARE, PAINT = 2000, 3000  # most cars a day at 20 mph for sharing the street, and for a painted lane (NACTO 2017)
# prices in millions of dollars. Cushions and signs: what Austin has spent on North University-Heritage-Rosedale. Lanes: the City's planning price, in 2026 dollars.
COST = dict(calm=0.21, lane=0.72, path=890 * 5280 / 1e6, half=0.06, full=0.06, beacon=0.575)
SAFE = ("protected", "path")  # what makes a block fine at any traffic

C, G, W = "clawson", "grover", "wilson"
SOUTH = [("Banister Lane", None, None, "protected"), ("Saint Elmo Circle", None, None, "path"), ("Saint Elmo Road West", None, None, "path"),
         ("West Saint Elmo Road", None, None, "path"), ("Vinson Drive", "West Saint Elmo Road", "Philco Drive", "path")]
# Built already, by the City's project list, but missing or out of date on its bikeway map: protected lanes on Bluebonnet, Southridge (June 2024) and
# Banister north of Ben White (January 2023), a path along Vinson (project 1231, January 2025),
# lanes on Woodrow north of Koenig (project 1836, fall 2026), and a two-way lane on Bull Creek from 45th to Hancock (project 1643, 2024)
THERE = {
    C: [("Bluebonnet Lane", None, None, "protected"), ("Southridge Drive", None, None, "protected"), ("Banister Lane", "Southridge Drive", "West Ben White Boulevard", "protected"), ("Vinson Drive", "Philco Drive", "Emerald Forest Drive", "path")],
    "medical": [("Woodrow Avenue", "Morrow Street", "West Koenig Lane", "protected")],
    "nwhills": [("Bull Creek Road", "Perry Lane", "West 45th Street", "protected")],
}
PATH_BUILT = {C: 504}  # feet of the Vinson path that already run north of Philco Drive, inside a block we count as missing
TOP = [("Del Curto Road", "Bluebonnet Lane", "Cinnamon Path", "protected")]
CASEY = [("half", "Mount Vernon Drive", "Saint Elmo Circle", "N")]
MORROW = [("Morrow Street", None, None, "protected")]
HILL = [("Ranch Road 2222", None, None, "path")]
GLEN = ["West 34th Street", "Glenview Avenue", "Mohle Drive", "Harris Boulevard", "Northwood Road", "Oakhurst Avenue", "Westover Road", "Wooldridge Drive"]
WOODROW = [("Woodrow Avenue", "West Koenig Lane", "West 49th Street", "protected"), ("West 49th Street", "Woodrow Avenue", "Burnet Road", "protected")]
OPTIONS = {
    C: {
        "calm": dict(name="Cushions", lanes=SOUTH),
        "two": dict(name="Cushions, a lane on Del Curto, two half closures", lanes=SOUTH + TOP, close=[("half", "Clawson Road", "Valleyridge Drive", "N")] + CASEY, pick=True),
        "shift": dict(name="Move over to Kinney, no closures", lanes=SOUTH + TOP, via=("Del Curto Road", "Southridge Drive", ["Del Curto Road", "Cinnamon Path", "Kinney Avenue", "Lightsey Road", "South Oak Drive", "Valleyridge Drive", "Dolphin Drive"])),
        "closure": dict(name="Half closures on Del Curto and Mount Vernon", lanes=SOUTH, close=[("half", "Del Curto Road", "Village Oak Court", "S")] + CASEY),
    },
    G: {
        "calm": dict(name="Cushions, as drawn", lanes=MORROW, beacons=1),
        "lane": dict(name="Cushions, then a lane south of Romeria", via=("Grover Avenue", "West North Loop Boulevard", ["Grover Avenue"]), end=True,
                     lanes=MORROW + [("Grover Avenue", "Romeria Drive", None, "protected")], beacons=1, pick=True),
        "closure": dict(name="Three diverters, as drawn", lanes=MORROW, beacons=1,
                        close=[("full", "Grover Avenue", "Pasadena Drive", "Richcreek Road"), ("half", "Grover Avenue", "Houston Street", "N"), ("full", "Houston Street", "Sunshine Drive", "Mc Candless Street")]),
    },
    # starts at South 5th: cars cannot be turned off West Mary, the only street across the railroad between Barton Springs Road and Oltorf
    W: {
        "calm": dict(name="Cushions", beacons=1),
        "two": dict(name="Cushions and one half closure", beacons=1, close=[("half", "West Live Oak Street", "Wilson Street", "N")], pick=True),
        "closure": dict(name="Cushions and one full filter", beacons=1, close=[("full", "West Live Oak Street", "South 1st Street", "Wilson Street")]),
    },
    "woodhue": {
        "calm": dict(name="Cushions"),
        "one": dict(name="Cushions and one half closure", close=[("half", "Woodhue Drive", "Ivory Key Court", "N")], pick=True),
        "closure": dict(name="Cushions and two half closures", close=[("half", "Woodhue Drive", "Armadillo Road", "S"), ("half", "Woodhue Drive", "Ivory Key Court", "N")]),
        "lane": dict(name="A protected lane instead", lanes=[("Woodhue Drive", None, None, "protected")]),
    },
    "lunar": {
        "calm": dict(name="Cushions"),
        "one": dict(name="Cushions and one half closure", close=[("half", "Lunar Drive", "Wishing Well Drive", "N")], pick=True),
        "closure": dict(name="Cushions and one full filter", close=[("full", "Lunar Drive", "Cloudview Drive", "Wishing Well Drive")]),
        "lane": dict(name="A protected lane on Lunar", lanes=[("Lunar Drive", None, None, "protected")]),
    },
    "east2nd": {
        "calm": dict(name="Cushions", pick=True),
        "one": dict(name="Cushions and one half closure", close=[("half", "East 2nd Street", "Chalmers Avenue", "S")]),
        "closure": dict(name="Cushions and one full filter", close=[("full", "East 2nd Street", "Chalmers Avenue", "Salina Street")]),
        "lane": dict(name="A protected lane east of Comal", lanes=[("East 2nd Street", "Comal Street", None, "protected")]),
    },
    "monroe": {
        "calm": dict(name="Cushions", pick=True),
        "one": dict(name="Cushions and one half closure", close=[("half", "East Monroe Street", "South Congress Avenue", "S")]),
        "closure": dict(name="Cushions and one full filter", close=[("full", "East Monroe Street", "Newning Avenue", "East Side Drive")]),
    },
    # no closures on Hancock, Jefferson, Medical Parkway or Woodrow: drivers there have no bigger street close by
    "nwhills": {
        "calm": dict(name="Cushions, as drawn", lanes=HILL, beacons=1),
        "shift": dict(name="Cushions, and move over to Glenview and Wooldridge", lanes=HILL + [("Harris Boulevard", None, None, "protected")], beacons=1, via=("West 34th Street", "Wooldridge Drive", GLEN), pick=True),
        "closure": dict(name="Glenview, then one half closure on Harris", lanes=HILL, beacons=1, via=("West 34th Street", "West 30th Street", ["West 34th Street", "Glenview Avenue", "West 30th Street"]), close=[("half", "Harris Boulevard", "Westover Road", "S")]),
        "full": dict(name="The same, with lanes or a path in place of paint", beacons=1, via=("West 34th Street", "Wooldridge Drive", GLEN),
                     lanes=HILL + [(x, None, None, "protected") for x in ("Harris Boulevard", "Parkcrest Drive", "Balcones Drive", "Bull Creek Road", "Jefferson Street")] + [("Hancock Drive", "Balcones Drive", "Valley Oak Drive", "path")]),
    },
    "medical": {
        "calm": dict(name="Cushions"),
        "lane": dict(name="Cushions, and a protected lane on Woodrow", lanes=WOODROW, pick=True),
        "full": dict(name="The same, with a path along Medical Parkway", lanes=WOODROW + [("Medical Parkway", "West 44th Street", "West 38th Street", "path")]),  # 30 feet wide: no room for a protected lane
    },
}


class Way:
    """A route, block by block, with the bike lane or path each piece has, today and with an option."""

    def __init__(self, m, route, there=()):
        self.m, self.R, self.s = m, route, m.s
        self.ft = m.s.m.values[route.seg] / 0.3048
        self.now = np.array([{"climb": "", "buffered": "protected"}.get(x, x) for x in m.lane[route.seg]], dtype=object)
        for x in there:
            self.now[self.span(*x[:3])] = x[3]
        # big streets with no lane are not streets to share: a few steps where a side street does not line up are part of the crossing, and more is a gap
        big = (self.now == "") & (m.rank[route.seg] >= 4)
        self.now[big] = np.where(self.ft[big] < 100, "crossing", "gap")
        # a piece with no lane of its own, between two that have one, is a turn pocket or the middle of a crossing
        for i in range(1, len(self.now) - 1):
            if self.ft[i] < 150 and self.now[i] == "" and self.now[i - 1] and self.now[i + 1]:
                self.now[i] = self.now[i - 1]

    def corner(self, name):
        """Places along the route (counted in blocks) where a street with this name meets it."""
        s, inc = self.s, self.m.T["inc"]
        return [k for k, n in enumerate(self.R.path) if any(s.name[i] == name for i in inc.get(n, []))]

    def span(self, street, a=None, b=None):
        on = self.s.name.values[self.R.seg] == street
        at = np.arange(len(on))
        if a:
            ka = self.corner(a)
            kb = self.corner(b) if b else [len(on)]
            pair = min(((x, y) for x in ka for y in kb if x != y and on[min(x, y):max(x, y)].all()), key=lambda p: abs(p[0] - p[1]))
            on = on & (at >= min(pair)) & (at < max(pair))
        assert on.any(), (street, a, b)
        return np.flatnonzero(on)

    def closing(self, items):
        """The plan the model runs, and where each closure is, for the page."""
        cut, enter, spots = [], [], []
        for kind, street, a, b in items:
            if kind == "full":
                q = self.span(street, a, b)
                q = q[self.ft[q] > 50]  # not the bits inside a wide corner
                cut.append(int(self.s.block[self.R.seg[q[0]]]))
                assert len(set(self.s.block[self.R.seg[q]])) == 1, (street, a, b)
                spots.append(dict(kind="full", street=street, a=a, b=b, block=cut[-1]))
            else:
                on = self.s.name.values[self.R.seg] == street
                at = self.corner(a) if a else np.flatnonzero(on & (self.ft > 50)) + (b == "N")  # no cross street: the end of the street
                k = next(k for k in (at if b == "S" else at[::-1]) if (k < len(on) and on[k] if b == "S" else k > 0 and on[k - 1]))
                j = k if b == "S" else k - 1
                e = int(2 * self.R.seg[j] + (0 if self.R.fwd[j] == (b == "S") else 1))
                enter.append(e)
                spots.append(dict(kind="half", street=street, a=a, to=heading(self.s, e), e=e))
        return dict(cut=cut, enter=enter), spots


def heading(s, e):
    """Compass word for the way cars drive on a state."""
    c = np.array(s.geometry[e >> 1].coords)
    d = (c[-1] - c[0]) * (1 if e % 2 == 0 else -1)
    return ["north", "east", "south", "west"][int(np.round(np.degrees(np.arctan2(d[0], d[1])) / 90)) % 4]


def setup(m, o):
    """Route, lanes and plan for one option."""
    R = Route(m)
    if "via" in o:
        a, b, names = o["via"]
        R = R.through(a, b, names, o.get("end", False))
    y = Way(m, R, THERE.get(m.area, ()))
    kind = y.now.copy()
    for x in o.get("lanes", ()):
        kind[y.span(*x[:3])] = x[3]
    plan, spots = y.closing(o.get("close", ()))
    share = (kind == "") & (y.ft > 40)  # the middle of a wide crossing is not a street to share
    calm = [int(b) for b in pd.unique(m.s.block.values[R.seg[share]])]
    if o.get("cushions", True):
        plan["hump"] = calm
    return R, y, kind, share, plan, spots


def cost(m, o, y, kind, share, plan):
    """Rough cost in millions: low detail, from City prices."""
    new = (kind != y.now) & (kind != "")
    mi = lambda q: y.ft[q].sum() / 5280
    parts = dict(calm=COST["calm"] * mi(share) if plan.get("hump") else 0, lane=COST["lane"] * mi(new & (kind == "protected")), path=COST["path"] * max(mi(new & (kind == "path")) - PATH_BUILT.get(m.area, 0) / 5280, 0),
                 close=COST["half"] * len(plan["enter"]) + COST["full"] * len(plan["cut"]), beacon=COST["beacon"] * o.get("beacons", 0))
    return {k: round(float(v), 3) for k, v in parts.items() if v}


def clock(m, T, plan):
    """Fastest clock time between every pair of zones, without taste or noise."""
    keep = m.par, m.seg_noise, m.slow, m.draws, m.T["t"]
    ban, shut = T.closures(plan)
    full = np.zeros(len(ban), bool)
    full[T.o] = ban
    fs = np.zeros(m.n, bool)
    fs[shut] = True
    m.T["t"] = keep[4] + np.repeat(T.slower(dict(plan, hump=plan.get("hump", ()))), 2)
    m.par, m.seg_noise, m.slow, m.draws = dict(local=1.0, collector=1.0, art=1.0, sig=1.0), np.ones((1, len(m.s))), np.array([1.2]), 1
    r = m.route(full, fs)
    m.par, m.seg_noise, m.slow, m.draws, m.T["t"] = keep
    return r["time"][:, 0, :].astype(float)


def side(m, R, v0, v):
    """What happens on the streets around the route: the blocks that gain most, and miles of local street pushed past 1,000 cars a day."""
    s = m.s
    small = s.cls.isin(["residential", "unclassified", "living_street"])
    q = pd.DataFrame({"name": s.name, "block": s.block, "v0": v0, "v": v, "m": s.m, "local": small, "ok": (s.gate == "") & (small | (s.cls == "tertiary")) & ~s.block.isin(R.blocks) & (s.name != "")})
    q = q[q.ok].groupby(["name", "block"]).agg(v0=("v0", "max"), v=("v", "max"), m=("m", "sum"), local=("local", "max")).reset_index()
    q["d"] = q.v - q.v0
    top = q[q.d > 75].sort_values("d", ascending=False).drop_duplicates("name").head(6)
    bad = q[q.local & (q.d > 100) & (q.v > 1000)]
    inside = ((s.gate == "") & ~s.cls.isin(["primary", "secondary", "motorway", "trunk"])).values
    miles = lambda x: int(round((x * s.m.values)[inside].sum() / 1609.344))
    return dict(up=[(r["name"], int(r.v0), int(r.v), int(r.local)) for _, r in top.iterrows()], bad_mi=round(float(bad.m.sum() / 1609.344), 2), bad=sorted(set(bad.name)), miles=(miles(v0), miles(v)))


def grade(v, kind, share, ft):
    """How a route does against the daily limits, by feet."""
    over = (share & (v > SHARE)) | ((kind == "lane") & (v > PAINT)) | (kind == "gap")
    return dict(mean=round(float(np.average(v[share], weights=ft[share]))) if share.any() else 0, max=round(float(v[share].max())) if share.any() else 0, share_mi=round(float(ft[share].sum() / 5280), 2),
                over_mi=round(float(ft[share & (v > SHARE)].sum() / 5280), 2), paint_mi=round(float(ft[(kind == "lane") & (v > PAINT)].sum() / 5280), 2), over1500_mi=round(float(ft[share & (v > 1500)].sum() / 5280), 2), rush_mi=round(float(ft[share & (v > RUSH)].sum() / 5280), 2),
                fine=round(float(1 - ft[over].sum() / ft.sum()), 3), miles=round(float(ft.sum() / 5280), 2))


def report(area, keys=None, draws=10, seed=5, cases=CASES, **par):
    m = model(area, draws=draws, seed=seed, **par)
    ng, units = m.ng, m.z.units.values[m.homes]
    out = {}
    for case in cases:
        od = np.load(HOME / area / f"od_{case}.npy").astype(float)
        base = Tester(m, od)
        R, y, kind, share, _, _ = setup(m, {})
        now = grade(base.v0[R.seg], y.now, (y.now == "") & (y.ft > 40), y.ft)
        out.setdefault("today", {})[case] = dict(v=base.v0.round().astype(int).tolist(), grade=now)
        t0 = clock(m, base, {})
        for k, o in OPTIONS[area].items():
            if keys and k not in keys:
                continue
            R, y, kind, share, plan, spots = setup(m, o)
            v, lost = base.flow(plan)
            t = clock(m, base, plan)
            a, b = od[ng:], od[:, ng:].T
            more, less = np.nan_to_num(t[ng:] - t0[ng:]), np.nan_to_num((t[:, ng:] - t0[:, ng:]).T)
            add = ((more * a).sum(1) + (less * b).sum(1)) / np.maximum(a.sum(1) + b.sum(1), 1e-9)
            h = units > 0
            rec = out.setdefault(k, dict(name=o["name"], pick=o.get("pick", False), spots=spots, plan=plan, cost=cost(m, o, y, kind, share, plan), seg=R.seg.tolist(), fwd=R.fwd.astype(int).tolist(), at=np.round(R.at).astype(int).tolist(), kind=kind.tolist(), now=y.now.tolist()))
            rec[case] = dict(v=v.round().astype(int).tolist(), grade=grade(v[R.seg], kind, share, y.ft), today=grade(base.v0[R.seg], y.now, (y.now == "") & (y.ft > 40), y.ft), side=side(m, R, base.v0, v), lost=round(float(lost), 1),
                             homes=int(units.sum()), homes_60s=int(units[add > 60].sum()), longest=round(float(add[h].max())), add=np.round(add).astype(int).tolist(), typical=round(float(np.average(add[h], weights=units[h])), 1))
    return out, m


def show(area, out):
    for k, r in out.items():
        for c in CASES:
            if c not in r:
                continue
            q, g = r[c], r[c]["grade"]
            if k == "today":
                print(f"{area:8s} today      {c:6s} {g}")
                continue
            print(f"{area:8s} {k:9s}{'*' if r['pick'] else ' '} {c:6s} shared {g['share_mi']} of {g['miles']} mi, avg {g['mean']} max {g['max']}; over 2,000: {g['over_mi']} mi, over 1,500: {g['over1500_mi']}, over 830: {g['rush_mi']}, paint over 3,000: {g['paint_mi']} | side miles {q['side']['miles']} bad {q['side']['bad_mi']} {q['side']['bad'][:3]} up {q['side']['up'][:4]} | homes >1 min {q['homes_60s']} of {q['homes']}, longest {q['longest']} s, lost {q['lost']} | ${sum(r['cost'].values()):.2f}M {r['cost'] if c == '2015' else ''}")


def stress(area):
    """The pick with other route choices: do the daily limits still hold?"""
    k = next(k for k, o in OPTIONS[area].items() if o.get("pick"))
    for name, par in (("as reported", {}), ("other random routes", dict(seed=11)), ("again", dict(seed=23)), ("drivers mind local streets less", dict(local=1.1, collector=1.08)), ("drivers mind them more", dict(local=1.5, collector=1.36))):
        out, _ = report(area, [k], cases=("2015",), **par)
        g, s = out[k]["2015"]["grade"], out[k]["2015"]["side"]
        print(f"{area:8s} {name:32s} today max {out[k]['2015']['today']['max']:5d} | pick avg {g['mean']:5d} max {g['max']:5d} over 2,000: {g['over_mi']} mi | worst side street {s['up'][:1]}", flush=True)


if __name__ == "__main__":
    area = sys.argv[1]
    if sys.argv[2:] == ["stress"]:
        stress(area)
        sys.exit()
    out, m = report(area)
    (HOME / area / "options.json").write_text(json.dumps(out, default=lambda x: x.item()))
    show(area, out)
