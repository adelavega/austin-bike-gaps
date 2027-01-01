#!/usr/bin/env python3
"""Put the block-by-block traffic data for every bikeway report into docs/bikeways/data/<route>/.

Each route gets three files: streets.json (blocks and curbs), plans.json (cars a day under every design) and
ground.json (buildings, trees, pavement). plans.json also has the signals and beacons that stand on the route today. South 5th also gets the traffic model that runs in the browser and its
aerial photo, and its older plan file is rewritten in the same form as the others so all reports share one page.

data/outputs/ and data/raw/ are not in git. Where a route's output is missing, the copy already in docs/ stays as it is.
Run before scripts/19_build_spending_and_bikeways.py.

Aerial photo tiles (~9 MB) are Capital Area Council of Governments Jan 2022 imagery (CC0):
https://api.tnris.org/api/v1/collections/a15f67db-9535-464e-9058-f447325b6251
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

ROOT = Path(__file__).resolve().parents[1]
AREAS = ROOT / "data/outputs/greenways/five_streets"
SOUTH = ROOT / "data/outputs/greenways/south_5th"
OUT = ROOT / "docs/bikeways/data"
WORDS = ROOT / "research/greenways/reports.json"
LIMIT = 2000                                                       # cars a day a shared street can carry, by NACTO's guide

# South 5th: cross streets by feet along the route, and the corner each closure sits at, by block number
CROSS = [[0, "Barton Springs Road", 1], [1755, "Christopher Street", 0], [4865, "West Mary Street", 1], [5724, "West Live Oak Street", 0],
         [6735, "West Oltorf Street", 1], [8236, "Cumberland Road", 0], [10808, "Barton Skyway", 0], [13211, "South Center Street", 0], [14272, "Banister Lane", 1]]
CORNERS = {"Christopher": [106, 303, 107, 301, 273], "Mary": [690], "Live Oak": [479, 480, 310, 264, 10], "Juanita": [484, 166], "South Center": [826]}
DIVERTER_AT = {479: 0.6, 310: 0.83, 264: 0.84, 10: 0.74, 107: 0.56, 484: 0.44}   # how far down the block, clear of driveways
POSTS = [[838, 2396, 840, 2434]]                                   # where Juanita meets a church parking lot, in page feet
VIEW = [-406, -4518, 1066, 7638]                                   # page feet that fit the whole route


def rows(path: Path, items: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[\n" + ",\n".join(json.dumps(i, separators=(",", ":")) for i in items) + "\n]\n", encoding="utf-8")


def ends(s: dict) -> tuple[tuple, tuple]:
    """First and last point of a half block; points are stored as steps from the one before."""
    x, y = s["p"][0], s["p"][1]
    a = (x, y)
    for i in range(2, len(s["p"]), 2):
        x, y = x + s["p"][i], y + s["p"][i + 1]
    return a, (x, y)


def gains(streets: list, v0: list, v: list) -> list:
    """Each street's block that gains the most cars, if over 100 a day and 4%. The last number is 1 for a local street, 0 for a collector, 2 for a main street."""
    best = {}
    for s, a, b in zip(streets, v0, v, strict=True):
        if s["n"] and s["k"] != 0 and not s["g"] and b - a > best.get(s["n"], (0, 0, 0))[0]:
            best[s["n"]] = (b - a, a, b, s["k"])
    return [[n, a, b, 2 if k == 4 else int(k in (1, 2))] for n, (d, a, b, k) in sorted(best.items(), key=lambda q: -q[1][0]) if d > 100 and b > 1.04 * a]


def south_5th() -> tuple[list, list]:
    """South 5th's streets and plans in the form the other routes use."""
    streets = json.loads((SOUTH / "streets.json").read_text())
    first, *runs = json.loads((SOUTH / "plans.json").read_text())
    for s in streets:
        (x0, _), (x1, _) = ends(s)
        s["f"] = int(not -1000 <= (x0 + x1) / 2 <= 1780)            # too far off to matter: drawn faintly
    seg = sorted((i for i, s in enumerate(streets) if s.get("r")), key=lambda i: streets[i]["r"])
    at = [streets[i]["r"][0] for i in seg] + [max(streets[i]["r"][1] for i in seg)]
    feet = [b - a for a, b in zip(at, at[1:])]
    near = lambda p, q: abs(p[0] - q[0]) + abs(p[1] - q[1])
    fwd = []
    for j, i in enumerate(seg):                                    # 1 if the half block is drawn the way the route runs
        a, b = ends(streets[i])
        other = ends(streets[seg[j + 1]]) if j + 1 < len(seg) else ends(streets[seg[j - 1]])
        on = min(near(b, q) for q in other) <= min(near(a, q) for q in other)
        fwd.append(int(on if j + 1 < len(seg) else not on))
    corner = {b: n for n, blocks in CORNERS.items() for b in blocks}
    data = {(r["case"], r["plan"]): r for r in runs}
    five = [s["m"] if s.get("o") == 1 else 0 for s in streets]

    def grade(v: list) -> dict:
        return {
            "mean": round(sum(a * b for a, b in zip(v, five)) / sum(five)),      # South 5th itself, as in the City's counts
            "max": max(v[i] for i in seg), "miles": round(at[-1] / 5280, 2), "share_mi": round(at[-1] / 5280, 2),
            "over_mi": round(sum(f for i, f in zip(seg, feet) if v[i] > LIMIT) / 5280, 2),
        }

    out = [{"area": "south5th", "turn": 27, "box": VIEW, "homes": first["homes"], "today": {y: data[y, "today"]["v"] for y in ("2015", "recent")},
            "at": DIVERTER_AT, "photos": json.loads((SOUTH / "photo.json").read_text()), "marks": []}]
    for key, p in first["plans"].items():
        if key == "today":
            continue
        spots = [{"kind": "half", "street": streets[e >> 1]["n"], "e": e, "label": corner[streets[e >> 1]["b"]]} for e in p["enter"]]
        spots += [{"kind": "full", "street": next(s["n"] for s in streets if s["b"] == b), "block": b, "label": corner[b]} for b in p["cut"]]
        rec = {"key": key, "spots": spots, "plan": {"cut": p["cut"], "enter": p["enter"], "one": p["one"], "hump": [], "posts": POSTS if key in ("filters", "filters_block") else []},
               "cost": {}, "seg": seg, "fwd": fwd, "at": at, "kind": [""] * len(seg), "now": [""] * len(seg), "cross": CROSS}
        for y in ("2015", "recent"):
            v0, r = data[y, "today"]["v"], data[y, key]
            homes = [(a, streets[h]["u"]) for a, h in zip(r["add"], first["homes"], strict=True) if streets[h]["u"]]
            rec[y] = {"v": r["v"], "grade": grade(r["v"]), "today": grade(v0), "side": {"up": gains(streets, v0, r["v"])}, "add": r["add"],
                      "homes": sum(u for _, u in homes), "homes_60s": sum(u for a, u in homes if a >= 60), "longest": round(max(0, *(a for a, _ in homes)))}
        out.append(rec)
    return streets, out


def brief(street: str) -> str:
    """West 45th Street -> W 45th, for labels on the map."""
    s = re.sub(r" (Street|Avenue|Drive|Road|Lane|Boulevard)$", "", street)
    return re.sub(r"^(North|South|East|West) ", lambda m: m[1][0] + " ", s)


def signals_today(name: str, streets: list[dict], plans: list[dict], net, lights, routes) -> list[list]:
    """Signals and pedestrian beacons that already stand where the route crosses a bigger street: [x, y, street, kind].

    A beacon also gets a label for the map, and the month it was turned on."""
    g, out = routes[name], []
    near = net[net.intersects(g)]
    own = set(net[net.within(g.buffer(6)) & (net.length > 30)]["name"].astype(str))
    on = {q for i in plans[1]["seg"] for q in ends(streets[i])}
    for street, e in near.groupby(near["name"].astype(str)):
        if street in own:
            continue
        for p in shapely.get_parts(g.intersection(e.geometry.union_all())):
            d = lights.distance(p.centroid)
            if d.min() > 40:                                                       # meters
                continue
            light = lights.loc[d.idxmin()]
            kind = "beacon" if light["SIGNAL_TYPE"] == "PHB" else "signal"
            for q in (q for s in streets if s["n"] == street for q in ends(s)):
                if q in on and all(math.dist(q, o[:2]) > 200 for o in out):
                    more = []
                    if kind == "beacon":
                        ours = next((streets[i]["n"] for i in plans[1]["seg"] if q in ends(streets[i]) and streets[i]["n"] not in ("", street)), "")
                        since = pd.to_datetime(light["TURN_ON_DATE"], unit="ms")
                        more = [" & ".join(filter(None, (brief(street), brief(ours)))), "" if pd.isna(since) else f"{since:%B %Y}"]
                    out.append([*q, street, kind, *more])
    return out


def load_signals() -> tuple:
    """Streets, working signals and route lines for signals_today."""
    crs = "EPSG:26914"
    net = gpd.read_parquet(ROOT / "data/processed/austin_network_edges.parquet", columns=["name", "highway", "geometry"]).to_crs(crs)
    net = net[net["highway"].astype(str).str.contains("trunk|primary|secondary|tertiary") | (net["highway"] == "residential")]
    lights = gpd.read_parquet(ROOT / "data/raw/coa/signals.parquet").to_crs(crs)
    lights = lights[lights["SIGNAL_STATUS"] == "TURNED_ON"]
    gj = pd.concat([gpd.read_file(ROOT / f"research/greenways/{f}.geojson") for f in ("routes", "dropped_routes")]).to_crs(crs)
    routes = gj.drop_duplicates("name").set_index("name").geometry
    return net, lights, routes


def main() -> None:
    words, city = json.loads(WORDS.read_text(encoding="utf-8")), load_signals()
    for key, w in words.items():
        to = OUT / key
        to.mkdir(parents=True, exist_ok=True)
        if key == "south5th":
            if SOUTH.exists():
                streets, plans = south_5th()
                plans[0]["have"] = signals_today(w["route"], streets, plans, *city)
                rows(to / "streets.json", streets)
                rows(to / "plans.json", plans)
                for name in ("ground.json", "model.json", "trips-2015.json", "trips-2023.json"):
                    shutil.copyfile(SOUTH / name, to / name)
                shutil.copytree(SOUTH / "photo", to / "photo", dirs_exist_ok=True)
        else:
            if (AREAS / key / "ground.json").exists():
                streets, plans = (json.loads((AREAS / key / n).read_text()) for n in ("streets.json", "plans.json"))
                v, top = [max(a, b) for a, b in zip(plans[0]["today"]["2015"], plans[0]["today"]["recent"])], {}
                for s, c in zip(streets, v, strict=True):
                    top[s["n"]] = max(top.get(s["n"], 0), c)
                for s in streets:                                   # the City calls a few quiet streets main streets
                    if s["k"] == 4 and s["n"] and top[s["n"]] < 2500:
                        s["k"] = 2
                plans[0]["marks"] = [m for m in plans[0]["marks"] if not m[2].startswith("RM 2222")]    # a path to the signal, not a new crossing
                plans[0]["have"] = signals_today(w["route"], streets, plans, *city)
                rows(to / "streets.json", streets)
                rows(to / "plans.json", plans)
                shutil.copyfile(AREAS / key / "ground.json", to / "ground.json")
        missing = [n for n in ("streets.json", "plans.json", "ground.json") if not (to / n).exists()]
        if missing:
            raise SystemExit(f"{key}: no {', '.join(missing)}. Run python -m atx_bike.greenways.area_page {key} first")
    for f in sorted((ROOT / "docs/bikeways").glob("*.js")):
        subprocess.run(["node", "--check", str(f)], check=True)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"[Bikeways] Traffic data for {len(list(OUT.iterdir()))} routes in docs/bikeways/data/ ({size:.1f} MB)")


if __name__ == "__main__":
    main()
