"""Turn the corrected $40M order into the list we show: drop what the street checks struck, tag what to ask the City.

    .venv/bin/python -m atx_bike.packages.finalize

Reads ``opt_final`` and the street checks. Writes ``research/first_40M_list.csv`` (tracked) and
``data/outputs/packages/final_package.json`` (read by scripts/17_build_front_door.py).
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from atx_bike.config import load_config
from atx_bike.packages import corrections as cr
from atx_bike.packages import opt_dollars as od
from atx_bike.packages.referee import objective, score

STRIKE = {  # street pieces that are not projects, found by checking the list street by street
    (94974, 122606, 123447): "driveways off W 24th St", (79998, 79999, 83229): "Slaughter corridor work listed as completed",
    (54293, 54294, 67832, 67833): "link inside a junction", (161312, 161314): "link inside a junction", (1262, 1265, 51008): "frontage road ramp",
    (27226, 27227): "ramp between Crestwood and Airport", (58561, 58562, 58563, 58565, 111113, 111114, 111115, 111117, 126252, 126253, 126254, 126255, 126256, 126258): "Escarpment south of SH 45: buffered lanes finished January 2026 (project 3670)"}
ONLY = {"E 51st St": {5512}, "Latta Dr": {4755}, "W Braker Ln": {426, 3198, 424}}   # the question applies to these units, not every stretch of the street
ASK = {  # street: what to ask the City
    "E Braker Ln": "The City says buffered lanes were finished in May 2025 (project 3195). Are posts still needed?",
    "Tech Ridge Blvd": "Does the I-35 North project rebuild this approach?",
    "W Dean Keeton St": "Is the Dean Keeton redesign funded through construction?",
    "E Dean Keeton St": "Is the Dean Keeton redesign funded, with protected lanes? Parking has to move first",
    "W Braker Ln": "Project 2888 is adding plain lanes. Can they be protected now?",
    "W Rundberg Ln": "Does transit project 3550 include a bikeway here?",
    "Scotland Well Dr": "Two lanes or three? With two it is calm already",
    "W Courtyard Dr": "Does the Loop 360 interchange project include it?",
    "Quicksilver Blvd": "Going in with 2026 resurfacing, or on hold (project 3290)?",
    "Lyndhurst St": "Does the Lakeline widening cover it?",
    "City Park Rd": "What is the posted limit? At 25 mph it is calm already",
    "Amherst Dr": "One record says buffered lanes are in. Are they?",
    "La Crosse Ave": "Is speed management 22B on hold, or set for 2026?",
    "E 51st St": "Does the Red Line Trail close this gap?",
    "W 26th St": "City limit is 25 mph. Is it calm already?",
    "Pleasant Valley Rd": "MetroRapid is under construction here. Does it include a bikeway?",
    "Balcones Woods Dr": "183 North lists plain lanes. Can posts be added?",
    "Latta Dr": "One record says buffered lanes went in during 2020. Did they?",
    "S Mopac Service Rd": "Does TxDOT have plans here?",
}


def main() -> None:
    cfg = load_config()
    out = cfg.outputs_dir / "packages"
    P, c = cr.load()
    pk = json.loads((out / "opt_final" / "main.json").read_text())
    cost, mi, k = c["cost"].to_numpy(), P.units["miles"].to_numpy(), c["treatment_class"].to_numpy()
    strike = np.unique(P.edge_unit[np.isin(P.edge_id, [e for g in STRIKE for e in g])])
    strike = np.union1d(strike, np.flatnonzero(cr.rebuilt(P.units)))   # the search ran before the rail extension north of W 40th was held back
    order = np.array([i for i in pk["order"] if i not in strike])
    full = np.array([i for i in pk["40"] if i not in strike])
    order = order[np.isin(order, full)]
    st = od.Streets(P)
    t = od.project_table(P, c, st, full, order, pd.Series(1.0, index=full)).drop(columns=["chosen_in_draws", "meets_calm_street_both_ends"])
    t["ask_the_city"] = t["street"].map(ASK).fillna("")
    other = [s in ONLY and not ONLY[s] & {int(i) for i in str(x).split()} for s, x in zip(t["street"], t["units"])]
    t.loc[other, "ask_the_city"] = ""
    act = P.units["active_project"]
    t["active_city_project"] = [next((act[int(i)] for i in str(x).split() if isinstance(act[int(i)], str)), "") for x in t["units"]]
    t.loc[(t["street"] == "S Congress Ave") & (t["txdot_share"] > 0.5), "ask_the_city"] = "State road: would TxDOT agree?"
    t["running_cost_musd"] = t["cost_musd"].cumsum()
    t = t.drop(columns="sb441")
    t.round(3).to_csv("research/first_40M_list.csv", index=False)

    f = lambda x: score(P, np.asarray(x, np.int64), trips=["commute", "everyday", "commute_2022"])
    rows = []
    for b in (0, 5, 10, 15, 25, 40):
        x = order[np.cumsum(cost[order]) <= b]
        s = f(x)
        rows.append({"budget": b, "spent": cost[x].sum(), "miles": mi[x].sum(), "J": objective(s, fold=1), "commute": s["commute_pct"], "everyday": s["everyday_pct"],
                     "commute_2022": s["commute_2022_pct"], "commuters": s["commute_pct"] / 100 * P.trips["commute"].total,
                     "J_without_road_diets": objective(f(x[k[x] != 4]), fold=1), "diet_miles": mi[x[k[x] == 4]].sum()})
    r = pd.DataFrame(rows)
    r.to_csv(out / "opt_final" / "final_curve.csv", index=False)
    print(r.round(2).to_string())
    asked = t["ask_the_city"] != ""
    left = full[~np.isin(full, [int(i) for s in t.loc[asked, "units"] for i in str(s).split()])]
    print(f"{len(t)} stretches, {t.miles.sum():.1f} mi, ${t.cost_musd.sum():.1f}M; {asked.sum()} to ask about ({t.miles[asked].sum():.1f} mi, ${t.cost_musd[asked].sum():.1f}M); "
          f"score without those {objective(f(left), fold=1):.2f}; at least half a mile: {(t.miles >= .5).sum()} holding {t.miles[t.miles >= .5].sum():.1f} mi")
    (out / "final_package.json").write_text(json.dumps({"units": [int(i) for i in full], "label": "First $40M of our build order", "miles": round(float(mi[full].sum()), 1)}))


if __name__ == "__main__":
    main()
