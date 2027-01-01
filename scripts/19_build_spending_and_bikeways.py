#!/usr/bin/env python3
"""Build the spending details page, the bikeways landing page and a report page for each bikeway.

Run scripts/20_build_spending_map.py first: it writes research/greenways/route_parts.geojson.

Inputs (tracked in git):
  - research/one_list.csv
  - research/first_40M_list.csv
  - research/greenways/routes.geojson
  - research/greenways/route_parts.geojson
  - docs/map.html (optional lightweight Austin backdrop: lakes, freeways, arterials, built bikeways, landmarks)
  - docs/data/austin_street_segments_top300.geojson (for exact lon/lat -> Austin grid alignment)

Outputs:
  - docs/spending-plan.html
  - docs/neighborhood-bikeways.html
  - docs/bikeways/<route>.html (South 5th has its own page, built by scripts/18_build_south_5th_page.py)
  - docs/data/one_list.csv
  - docs/data/first_40M_list.csv
  - docs/data/neighborhood_bikeways.geojson
"""

from __future__ import annotations

import csv
import json
import math
import re
import shutil
import subprocess
from html import escape as esc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
DOCS_DATA = DOCS / "data"
RESEARCH = ROOT / "research"

FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='6' fill='%230072b2'/%3E"
    "%3Ccircle cx='10' cy='21' r='4.5' fill='none' stroke='%23fff' stroke-width='2.2'/%3E"
    "%3Ccircle cx='22' cy='21' r='4.5' fill='none' stroke='%23fff' stroke-width='2.2'/%3E"
    "%3Cpath d='M10 21l5-9h5l2 9M15 12l2 9' fill='none' stroke='%23fff' stroke-width='2' "
    "stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E"
)

SHARED_STYLES_AND_THEME = """  <link rel="icon" type="image/svg+xml" href="{favicon}" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;0,700;1,400&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root {{
      --background: #ffffff;
      --content: #ffffff;
      --card: #f5f7f9;
      --surface: #f5f7f9;
      --border: #dde2e7;
      --foreground: #11161b;
      --muted-foreground: #4b5563;
      --primary: #0072b2;
      --primary-foreground: #ffffff;
      --secondary: #e5e9ee;
      --accent: #e0f0fa;
      --link: #0072b2;
      --success: #007a5a;
      --warning: #b45309;
      --error: #c2410c;
      --chart-1: #0072b2;
      --chart-2: #009e73;
      --chart-3: #e69f00;
      --chart-4: #c2410c;
      --chart-5: #882255;
      --chart-6: #56b4e9;
    }}
    html.dark {{
      --background: #0d1117;
      --content: #0d1117;
      --card: #151b23;
      --surface: #151b23;
      --border: #26303d;
      --foreground: #eef2f6;
      --muted-foreground: #9aa7b6;
      --primary: #0284c7;
      --primary-foreground: #ffffff;
      --secondary: #1e2733;
      --accent: #16324a;
      --link: #56b4e9;
      --success: #2dd4bf;
      --warning: #fde047;
      --error: #ff6b35;
      --chart-1: #56b4e9;
      --chart-2: #009e73;
      --chart-3: #fde047;
      --chart-4: #ff6b35;
      --chart-5: #cc79a7;
      --chart-6: #38bdf8;
    }}
    body {{
      font-family: "IBM Plex Sans", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      font-feature-settings: "cv02", "cv03", "cv04";
    }}
    html {{ scroll-behavior: smooth; }}
    .tabular-nums {{ font-variant-numeric: tabular-nums; }}
    .nav-tr {{ transition: color 180ms cubic-bezier(0.22, 1, 0.36, 1), background-color 180ms cubic-bezier(0.22, 1, 0.36, 1), border-color 180ms cubic-bezier(0.22, 1, 0.36, 1), opacity 180ms cubic-bezier(0.22, 1, 0.36, 1); }}
    details > summary {{ list-style: none; cursor: pointer; }}
    details > summary::-webkit-details-marker {{ display: none; }}
    details[open] summary .chev {{ transform: rotate(90deg); }}
    .chev {{ transition: transform 180ms cubic-bezier(0.22, 1, 0.36, 1); display: inline-block; }}
    /* On a phone each project is a short card: name, the numbers on one line, then the notes. */
    @media (max-width: 639px) {{
      .proj-table, .proj-table tbody {{ display: block; }}
      .proj-table thead {{ display: none; }}
      .proj-table tr {{ display: flex; flex-wrap: wrap; align-items: baseline; gap: .25rem .75rem; padding: .875rem 0 .875rem 2.25rem; position: relative; }}
      .proj-table td {{ display: block; padding: 0; text-align: left; font-size: .875rem; max-width: none; }}
      .proj-table td:nth-child(1) {{ position: absolute; left: .125rem; top: .875rem; }}
      .proj-table td:nth-child(2), .proj-table td:nth-child(9) {{ flex: 1 0 100%; }}
      .proj-table td .text-xs, .proj-table td.text-xs {{ font-size: .8125rem; }}
      .proj-table td[data-unit]::after {{ content: attr(data-unit); }}
      .proj-table td.total {{ display: none; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{ animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }}
    }}
  </style>
  <script>
    (function () {{
      let saved = null;
      try {{ saved = localStorage.getItem("atx-bike-theme"); }} catch (e) {{}}
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      const isDark = saved ? saved === "dark" : prefersDark;
      document.documentElement.classList.toggle("dark", isDark);
      document.documentElement.classList.toggle("light", !isDark);

      window.syncThemeIcon = function () {{
        const dark = document.documentElement.classList.contains("dark");
        const sun = document.getElementById("iconSun");
        const moon = document.getElementById("iconMoon");
        const btn = document.getElementById("themeToggleBtn");
        if (sun) sun.classList.toggle("hidden", !dark);
        if (moon) moon.classList.toggle("hidden", dark);
        if (btn) {{
          btn.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
          btn.setAttribute("title", dark ? "Switch to light mode" : "Switch to dark mode");
        }}
      }};

      window.toggleSiteTheme = function () {{
        const nowDark = !document.documentElement.classList.contains("dark");
        document.documentElement.classList.toggle("dark", nowDark);
        document.documentElement.classList.toggle("light", !nowDark);
        try {{ localStorage.setItem("atx-bike-theme", nowDark ? "dark" : "light"); }} catch (e) {{}}
        window.syncThemeIcon();
        window.dispatchEvent(new Event("themechange"));
      }};
    }})();
  </script>""".format(favicon=FAVICON)


def make_header(active: str, up: str = "") -> str:
    """Site menu. ``up`` is "../" on pages one folder down."""
    items = [
        ("index.html", "Spending", "Spending Map"),
        ("evaluation.html", "Bike Plan", "Bike Plan"),
        ("map.html", "Gap Map", "Gap Map"),
        ("neighborhood-bikeways.html", "Bikeways", "Neighborhood Bikeways"),
        ("spending-plan.html", "Details", "Spending Details"),
    ]
    nav_links = []
    for href, short, full in items:
        label = full if short == full else f'<span class="md:hidden">{short}</span><span class="hidden md:inline">{full}</span>'
        if href == active:
            nav_links.append(
                f'        <a href="{up}{href}" aria-current="page" class="text-[var(--foreground)] font-semibold border-b-2 border-[var(--primary)] py-2.5 sm:py-4 -mb-px">{label}</a>'
            )
        else:
            nav_links.append(
                f'        <a href="{up}{href}" class="text-[var(--muted-foreground)] hover:text-[var(--foreground)] font-medium py-2.5 sm:py-4 nav-tr">{label}</a>'
            )
    return (
        '  <!-- Unified Editorial Masthead -->\n'
        '  <header class="sticky top-0 z-20 bg-[var(--background)] border-b border-[var(--border)]">\n'
        '    <div class="max-w-5xl mx-auto px-4 sm:px-8 sm:h-14 flex flex-wrap sm:flex-nowrap items-center justify-between gap-x-4">\n'
        f'      <a href="{up}index.html" class="font-bold text-[1.0625rem] tracking-[-0.02em] text-[var(--foreground)] whitespace-nowrap shrink-0 py-3 sm:py-0 order-1">\n'
        '        Austin Bike Gaps\n'
        '      </a>\n'
        '      <div class="order-2 sm:order-3 py-2 sm:py-0 shrink-0">\n'
        '        <button id="themeToggleBtn" onclick="window.toggleSiteTheme()" aria-label="Toggle light or dark mode" title="Toggle light/dark mode" class="w-8 h-8 inline-flex items-center justify-center rounded-md border border-[var(--border)] bg-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)] hover:bg-[var(--card)] shrink-0 nav-tr"><svg id="iconSun" class="hidden w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg><svg id="iconMoon" class="hidden w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg></button>\n'
        '      </div>\n'
        '      <nav aria-label="Primary navigation" class="order-3 sm:order-2 w-full sm:w-auto sm:ml-auto sm:mr-2 flex items-center justify-between sm:justify-end gap-2 sm:gap-5 lg:gap-6 border-t sm:border-t-0 border-[var(--border)] whitespace-nowrap text-[13px] sm:text-sm">\n'
        + "\n".join(nav_links)
        + "\n      </nav>\n    </div>\n  </header>"
    )


def clean_term(text: str) -> str:
    """Normalize City of Austin terminology (Neighborhood Bikeways, traffic diverters)."""
    if not text:
        return ""
    out = text
    replacements = [
        ("quiet-street routes", "Neighborhood Bikeways"),
        ("quiet-street bikeways", "Neighborhood Bikeways"),
        ("quiet street", "Neighborhood Bikeway"),
        ("car blocks", "traffic diverters"),
        ("block through cars in about five places", "add traffic diverters in about five places"),
        ("Blocking cars there", "Adding traffic diverters there"),
        ("With cars blocked", "With traffic diverters"),
        ("full filters", "full traffic diverters"),
        ("full filter", "full traffic diverter"),
        ("Full filter", "Full traffic diverter"),
        ("for a bikeway", "for a Neighborhood Bikeway"),
        ("speed humps", "speed cushions"),
    ]
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def clean_work_label(work: str, kind: str) -> str:
    if kind == "quiet street":
        return clean_term(work)
    mapping = {
        "posts or curb on existing lane": "Add vertical protection to existing lane",
        "road diet": "Road diet (reallocate motor lane)",
        "narrower travel lanes": "Narrow travel lanes for protected bikeway",
        "speed limit or calming": "Speed management / traffic calming",
        "path behind curb or rebuild": "Shared-use path behind curb",
        "cannot tell": "Needs field width check",
    }
    if work in mapping:
        return mapping[work]
    return clean_term(work)


BASELINE, COMMUTERS = 25.124, 127_703      # percent of commutes up to 5 miles that are easy once current construction is done, and how many there are
# More easy commutes from other ways to spend $15M and $40M, on the same trips (atx_bike.greenways.together.curve)
S5_NOTE = "; it drops to ~$29M only in the scenario that removes traffic diverters"
RANK_CORRELATION = "0.90&ndash;0.97"
OTHER_PLANS = {"merged": {15: 10_546, 40: 13_813}, "lanes": {15: 5_960, 40: 9_910}, "bikeways": {15: 4_110, 40: 4_110}}


MOVED = {"wilson.html": "live-oak-and-wilson.html"}                # old page -> new page
WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower())


def build_spending_plan() -> None:
    js = (DOCS / "spending-map/data.js").read_text(encoding="utf-8")         # how each project would be built, from scripts/20_build_spending_map.py
    on_map = json.loads(js[js.index("{"):js.rindex("}") + 1])
    one_rows = []
    with (RESEARCH / "one_list.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            is_nb = r["kind"] == "quiet street"
            one_rows.append(
                {
                    "rk": int(r["rank"]),
                    "nb": is_nb,
                    "name": r["name"],
                    "from": r["from"],
                    "to": r["to"],
                    "mi": round(float(r["miles"]), 2),
                    "cost": round(float(r["cost_musd"]), 3),
                    "cum": round(float(r["running_cost_musd"]), 2),
                    "ben": round(float(r["benefit"]), 1),
                    "comm": int(round(float(r["more_easy_commuters"]))),
                    "t20": int(r["in_first_20M_tests"]),
                    "work": clean_work_label(r["work"], r["kind"]),
                    "dist": r["council_district"],
                    "note": clean_term(r["question_or_catch"]),
                    "proj": r["active_city_project"],
                    "tx": round(float(r["state_road_share"] or 0), 2),
                    "src": "Neighborhood Bikeway" if is_nb else ("New gap" if r["source"] == "new" else "$40M lane list"),
                }
            )
    assert [r["name"] for r in one_rows] == [x["s"] for x in on_map["list"]], "run scripts/20_build_spending_map.py first"
    for r, x in zip(one_rows, on_map["list"]):
        r["y"], r["how"] = x["y"], x["h"]                                    # "in" the street, "off" it, or "nb"

    lane40_rows = []
    with (RESEARCH / "first_40M_list.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            lane40_rows.append(
                {
                    "rk": int(r["first_in_order"]),
                    "name": r["street"],
                    "from": r["from"],
                    "to": r["to"],
                    "mi": round(float(r["miles"]), 2),
                    "cost": round(float(r["cost_musd"]), 3),
                    "cum": round(float(r["running_cost_musd"]), 2),
                    "work": clean_work_label(r["treatment"], "protected lane"),
                    "y": "off" if "behind curb" in r["treatment"] else "in",
                    "dist": r["council_district"],
                    "note": clean_term(r["ask_the_city"]),
                    "proj": r["active_city_project"],
                    "tx": round(float(r["txdot_share"] or 0), 2),
                    "ph": r["cost_is_placeholder"] == "True",
                }
            )

    with (RESEARCH / "one_list_added.csv").open(encoding="utf-8") as fh:
        n_new = sum(1 for _ in csv.DictReader(fh))
    data_json = json.dumps({"one": one_rows, "lane40": lane40_rows}, separators=(",", ":"))
    header = make_header("spending-plan.html")

    # every count and total on the page comes from the list
    upto = lambda b: [r for r in one_rows if r["cum"] <= b]
    total, n_all = one_rows[-1]["cum"], len(one_rows)
    n_nb = sum(r["nb"] for r in one_rows)
    n_lane = n_all - n_nb
    gain = lambda b: sum(r["comm"] for r in upto(b))
    lanes_in = lambda b: sum(not r["nb"] for r in upto(b))
    nbs = [r for r in one_rows if r["nb"]]
    nb15 = [r for r in nbs if r["cum"] <= 15]
    nb_cost = sum(r["cost"] for r in nbs)
    full = {"Bluebonnet and Clawson": "Bluebonnet &amp; Clawson"}
    called = lambda r: full.get(r["name"], r["name"])
    words = WORDS
    joined = lambda q: ", ".join(q[:-1]) + f", and {q[-1]}" if len(q) > 2 else " and ".join(q)
    tiers = {}
    for key, budget, label in ((5, 5, "$5M"), (10, 10, "$10M"), (15, 15, "$15M (Recommended Phase 1)"), (25, 25, "$25M"), (40, 40, "$40M"), (999, 999, f"All ${total:.1f}M")):
        q = upto(budget)
        tiers[key] = {"label": label, "projs": len(q), "lanes": lanes_in(budget), "nb": sum(r["nb"] for r in q), "mi": round(sum(r["mi"] for r in q)), "comm": gain(budget),
                      "share": f"{BASELINE + 100 * gain(budget) / COMMUTERS:.0f}%",
                      "nbNames": [f"All {n_nb} Neighborhood Bikeways included"] if budget == 999 else [f"{r['name']} (#{r['rk']})" for r in q if r["nb"]]}
    bar = lambda label, val, color, note: {"label": label, "val": round(val, -2), "color": f"var(--chart-{color})", "note": note}
    compare = {
        b: [
            bar("Combined Priority Plan (Protected Lanes + Neighborhood Bikeways)", gain(b), 2, f"{lanes_in(b)} protected-lane gaps + {len(upto(b)) - lanes_in(b)} Neighborhood Bikeways"),
            bar("Both earlier lists simply merged", OTHER_PLANS["merged"][b], 1, f"Without the {n_new} newly identified short gaps"),
            bar("Protected-lane $40M list alone" + (f" (${lane40_rows[-1]['cum']:.1f}M)" if b == 40 else ""), OTHER_PLANS["lanes"][b], 3, "First $15M in its own order" if b == 15 else "Beats random segments by ~18x, but trails the mixed plan"),
            bar(f"All {n_nb} Neighborhood Bikeways alone (${nb_cost:.1f}M)", OTHER_PLANS["bikeways"][b], 5, "Strongest when paired with arterial gap closures" if b == 15 else f"All {n_nb} corridors complete at ${nb_cost:.1f}M"),
        ]
        for b in (15, 40)
    }
    always = [r for r in one_rows if r["t20"] == 6]
    kinds = {k: [r for r in one_rows if r["y"] == k] for k in ("in", "off", "nb")}
    said = {k: f"{len(q)} projects, {sum(r['mi'] for r in q):.0f} miles, ${sum(r['cost'] for r in q):.0f}M" for k, q in kinds.items()}
    high = sorted(on_map["high"], key=lambda h: -h["n"])
    span = lambda h: f"Near {h['a']}" if h["a"] == h["b"] else f"{h['a']} to {h['b']}"
    near = [h["s"] for h in high if h["near"]]
    lamar = next(h for h in high if h["s"] == "N Lamar Blvd")
    high_rows = "\n".join(f"""            <tr class="align-top">
              <td class="py-3 pr-3"><a href="#high-{i}" data-high="{on_map['high'].index(h)}" class="font-semibold text-[var(--link)] underline underline-offset-2">{esc(h["s"])}</a><div class="text-[15px] text-[var(--muted-foreground)]">{esc(span(h))}, {h["m"]:.1f} miles{'. <strong class="font-semibold">Close call</strong>' if h["near"] else ""}</div></td>
              <td class="py-3 px-2 text-right tabular-nums whitespace-nowrap">${h["c"]:.1f}M</td>
              <td class="py-3 px-2 text-right tabular-nums whitespace-nowrap hidden sm:table-cell">${0.6 * h["m"]:.1f}M</td>
              <td class="py-3 pl-2 text-right tabular-nums whitespace-nowrap font-semibold" style="color:var(--success)">+{round(h["n"], -1):,}</td>
            </tr>""" for i, h in enumerate(high, 1))
    s5 = next(r for r in one_rows if r["name"] == "South 5th")
    report = {r["name"]: {"href": "south-5th/" if r["name"] == "South 5th" else f"bikeways/{slug(r['name'])}.html", "text": "South 5th plan &rarr;" if r["name"] == "South 5th" else "Report &rarr;"} for r in nbs}

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="Top-priority spending plan for Austin's bike network: {n_lane} protected bike lane gaps and {n_nb} Neighborhood Bikeways ranked together by commuters reached per dollar." />
  <title>Austin Bike Gaps: Spending Details</title>
{SHARED_STYLES_AND_THEME}
  <link href="spending-map/map.css" rel="stylesheet" />
</head>
<body class="bg-[var(--background)] text-[var(--foreground)] antialiased m-0 p-0">

{header}

  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-10 sm:py-14 space-y-14">

    <!-- Opening Lead -->
    <header class="space-y-6">
      <div class="space-y-3 max-w-[66ch]">
        <div class="text-sm font-semibold" style="color:var(--chart-2)">Combined Investment Plan &middot; Protected Lanes + Neighborhood Bikeways</div>
        <h1 class="text-[2rem] sm:text-[2.65rem] font-bold tracking-[-0.03em] leading-[1.08] text-[var(--foreground)]">
          The spending plan in detail
        </h1>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
          Pairing <strong class="text-[var(--foreground)]">protected bike lane gap closures</strong> with <strong class="text-[var(--foreground)]">Neighborhood Bikeways</strong> reaches roughly <strong class="text-[var(--foreground)]">{round(gain(15), -3):,} more Austin commuters for $15M</strong>—beating ${lane40_rows[-1]['cum']:.1f}M spent on protected lanes alone (~{round(OTHER_PLANS['lanes'][40], -2):,} commuters). This is the full list behind the <a href="index.html" class="text-[var(--link)] underline underline-offset-2">spending map</a>.
        </p>
      </div>

      <!-- Compact Take-Home Strip -->
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-4 border-y border-[var(--border)] py-4 text-sm">
        <div>
          <div class="font-semibold text-[var(--foreground)]">Mix both tools early</div>
          <p class="text-xs text-[var(--muted-foreground)] mt-0.5 leading-relaxed">Fix short arterial pinch points with protected lanes, and open long parallel corridors with Neighborhood Bikeways.</p>
        </div>
        <div>
          <div class="font-semibold text-[var(--foreground)]">First $15M is the sweet spot</div>
          <p class="text-xs text-[var(--muted-foreground)] mt-0.5 leading-relaxed">{lanes_in(15)} protected-lane gaps + {len(nb15)} Neighborhood Bikeways ({", ".join(called(r) for r in nb15)}) deliver {100 * gain(15) / gain(999):.0f}% of the ${total:.1f}M gain.</p>
        </div>
        <div>
          <div class="font-semibold text-[var(--foreground)]">Then finish whole neighborhoods</div>
          <p class="text-xs text-[var(--muted-foreground)] mt-0.5 leading-relaxed">After $15M, completing a connected central zone reaches 2&times;&ndash;3&times; more riders than spreading funds thin. <a href="#methods" class="text-[var(--link)] hover:underline">Methods &darr;</a></p>
        </div>
      </div>
    </header>

    <!-- What gets built, and why prices differ. The map is the one on the landing page, colored by build type (spending-map/map.js) -->
    <section id="build-types" class="smap pt-10 border-t border-[var(--border)] space-y-6 scroll-mt-20">
      <div class="space-y-2 max-w-[68ch]">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">What would be built, and why some of it costs ten times more</h2>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
          Most projects fit inside the street that is already there: take a car lane, narrow the lanes, or protect a painted one. Where there is no room, the bike path has to go behind the curb. That is mostly new construction, and it costs about ten times more per mile.
        </p>
      </div>
      <div class="grid grid-cols-1 md:grid-cols-3 gap-4 text-base leading-relaxed">
        <div class="border border-[var(--border)] border-t-4 rounded-md p-4 space-y-1.5" style="border-top-color:var(--sm-lane)">
          <h3 class="font-bold">Fits in the street</h3>
          <div class="text-[1.5rem] font-bold tabular-nums leading-tight">About $0.6M a mile</div>
          <p class="text-[var(--muted-foreground)]">Paint, posts or low curbs, with the street's own curbs left where they are. About $0.3M a mile where a painted lane only needs protecting.</p>
          <p class="text-[15px] font-semibold">{said["in"]}</p>
        </div>
        <div class="border border-[var(--border)] border-t-4 rounded-md p-4 space-y-1.5" style="border-top-color:var(--sm-high)">
          <h3 class="font-bold">Path off the street</h3>
          <div class="text-[1.5rem] font-bold tabular-nums leading-tight">About $6M a mile</div>
          <p class="text-[var(--muted-foreground)]">A new path behind the curb, for streets too narrow, too fast or too busy to give up a lane. Recent City projects ran $5.4M to $8.5M a mile.</p>
          <p class="text-[15px] font-semibold">{said["off"]}</p>
        </div>
        <div class="border border-[var(--border)] border-t-4 rounded-md p-4 space-y-1.5" style="border-top-color:var(--sm-quiet)">
          <h3 class="font-bold">Neighborhood Bikeway</h3>
          <div class="text-[1.5rem] font-bold tabular-nums leading-tight">About $0.6M a mile</div>
          <p class="text-[var(--muted-foreground)]">Speed cushions, signs and a few traffic diverters on a quiet street. A new crossing beacon adds about $0.6M.</p>
          <p class="text-[15px] font-semibold">{said["nb"]}</p>
        </div>
      </div>

      <div class="space-y-3">
        <div id="typesLabel" class="text-[15px] font-semibold">Show on the map</div>
        <div id="types" class="smap-steps smap-types" role="group" aria-labelledby="typesLabel"><button type="button" data-v="all">All</button><button type="button" data-v="in">In the street</button><button type="button" data-v="off">Off the street</button><button type="button" data-v="nb">Bikeways</button></div>
        <div>
          <div class="smap-frame">
            <svg id="map" class="sm" data-mode="type" tabindex="0" role="application" aria-label="Map of Austin with every project colored by how it would be built. Dashed lines are high-cost, high-impact projects that are not on the list. Arrow keys move, plus and minus zoom."></svg>
            <div class="smap-zoom"><button type="button" id="zin" aria-label="Zoom in">+</button><button type="button" id="zout" aria-label="Zoom out">&minus;</button></div>
            <div class="smap-osm">&copy; OpenStreetMap contributors</div>
          </div>
          <div id="info" class="smap-info" aria-live="polite"></div>
        </div>
      </div>

      <div id="high-cost" class="space-y-3 scroll-mt-20">
        <h3 class="text-[1.15rem] font-bold tracking-[-0.015em]">High-cost, high-impact projects</h3>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed max-w-[68ch]">
          These {len(high)} projects are not on the list. Each would help at least 100 commuters, and each would make the first $40M if it fit in the street. It does not, so the price is what keeps it off. Tap one to see it on the map.
        </p>
        <table class="w-full text-base border-collapse">
          <thead>
            <tr class="border-b border-[var(--border)] text-left text-[15px] text-[var(--muted-foreground)]">
              <th class="py-2 pr-3 font-medium">Street</th>
              <th class="py-2 px-2 text-right font-medium">Cost</th>
              <th class="py-2 px-2 text-right font-medium hidden sm:table-cell">If it fit in the street</th>
              <th class="py-2 pl-2 text-right font-medium">Commuters</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[var(--border)]">
{high_rows}
          </tbody>
        </table>
        <div class="space-y-3 text-base text-[var(--muted-foreground)] leading-relaxed max-w-[68ch]">
          <p><strong class="text-[var(--foreground)]">North Lamar</strong> is on this table between {esc(lamar["a"])} and {esc(lamar["b"])}. Most of it carries about 34,000 cars a day with no spare width, so the bike path has to go behind the curb. That is ${lamar["c"]:.1f}M for {lamar["m"]:.1f} miles, against about ${0.6 * lamar["m"]:.1f}M for lanes in the street. North of there, up to Crestview, we hold North Lamar back because light rail will rebuild it.</p>
          <p><strong class="text-[var(--foreground)]">Close calls:</strong> {len(near)} of these come close to fitting in the street, for about a tenth of the price. Burnet, Menchaca, West Oltorf and most of South 1st are 40 to 42 feet wide with four car lanes. Going to two car lanes and a turn lane would leave 10 to 12 feet. We ask for 14, a protected lane on each side, but that is enough for a two-way bike lane on one side. Far West and Metric have the room, but the car lanes that stay would be slightly busier than our limit. An engineer should look at these first.</p>
        </div>
      </div>
    </section>

    <!-- Interactive Budget Explorer -->
    <section class="pt-10 border-t border-[var(--border)] space-y-6">
      <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div class="space-y-1.5 max-w-[60ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Explore impact by budget tier</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            Select a cumulative budget to see how many projects, miles, Neighborhood Bikeways, and commuters are unlocked from the construction-only baseline (25.1% of commutes &le; 5 mi).
          </p>
        </div>
        <div id="tierBtns" class="inline-flex flex-wrap rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-xs sm:text-sm shrink-0" role="group" aria-label="Budget tier">
          <button type="button" data-tier="5" class="tier-btn px-2.5 sm:px-3 py-2.5 sm:py-1.5 font-medium nav-tr">$5M</button>
          <button type="button" data-tier="10" class="tier-btn px-2.5 sm:px-3 py-2.5 sm:py-1.5 font-medium nav-tr">$10M</button>
          <button type="button" data-tier="15" class="tier-btn px-2.5 sm:px-3 py-2.5 sm:py-1.5 font-medium nav-tr">$15M</button>
          <button type="button" data-tier="25" class="tier-btn px-2.5 sm:px-3 py-2.5 sm:py-1.5 font-medium nav-tr">$25M</button>
          <button type="button" data-tier="40" class="tier-btn px-2.5 sm:px-3 py-2.5 sm:py-1.5 font-medium nav-tr">$40M</button>
          <button type="button" data-tier="999" class="tier-btn px-2.5 sm:px-3 py-2.5 sm:py-1.5 font-medium nav-tr">All<span class="hidden sm:inline"> ${total:.1f}M</span></button>
        </div>
      </div>

      <!-- Live Milestone Strip -->
      <div id="tierSummary" class="grid grid-cols-2 lg:grid-cols-4 border-y border-[var(--border)] divide-y sm:divide-y-0 sm:divide-x divide-[var(--border)]"></div>
      <div id="tierBikeways" class="text-sm text-[var(--muted-foreground)]"></div>

      <!-- Strategy Comparison Chart -->
      <div class="pt-4 space-y-4">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <h3 class="text-base font-semibold text-[var(--foreground)]">How the combined plan compares against single-mode approaches</h3>
          <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-xs" role="group" aria-label="Comparison budget">
            <button type="button" data-cb="15" class="cb-btn px-2.5 py-1 font-medium nav-tr">At $15M</button>
            <button type="button" data-cb="40" class="cb-btn px-2.5 py-1 font-medium nav-tr">At $40M</button>
          </div>
        </div>
        <div id="compareBars" class="space-y-3"></div>
        <p class="text-xs text-[var(--muted-foreground)] leading-relaxed max-w-[75ch]">
          <strong>Metric note:</strong> The combined spending plan evaluates <strong>127,703 Austin commutes under 5 miles</strong> on a comfort-weighted scale (accounting for hills, turns, crossings, and traffic; an "easy" route feels &le; 30% longer than the direct street route). The earlier protected-lanes-only $40M list (used in <a href="front-door.html" class="text-[var(--link)] hover:underline">From Your Door</a>) scores <strong>76,913 commutes under 3 miles</strong> on a pass/fail calm-route test (49.6% &rarr; 64.3%, +11,305 commuters). All figures reflect modeled access rather than observed ridership.
        </p>
      </div>
    </section>

    <!-- Where Neighborhood Bikeways Land -->
    <section class="pt-10 border-t border-[var(--border)] space-y-5">
      <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div class="space-y-1.5 max-w-[65ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Where Neighborhood Bikeways land in the combined plan</h2>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            {words[len(nb15)]} Neighborhood Bikeways—{joined([f'<strong class="text-[var(--foreground)]">{called(r)}</strong> (#{r["rk"]})' for r in nb15])}—earn spots in the first ${10 if nb15[-1]["cum"] <= 10 else 15}M alongside Austin's highest-return arterial gap closures.
          </p>
        </div>
        <a href="neighborhood-bikeways.html" class="text-sm font-semibold text-[var(--link)] hover:underline shrink-0">Explore all {n_nb} Neighborhood Bikeways &rarr;</a>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-sm border-collapse">
          <thead>
            <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)]">
              <th class="py-2.5 pr-3 font-medium">Rank</th>
              <th class="py-2.5 px-3 font-medium">Neighborhood Bikeway</th>
              <th class="hidden sm:table-cell py-2.5 px-3 text-right font-medium">Length</th>
              <th class="py-2.5 px-3 text-right font-medium">Est. cost</th>
              <th class="hidden sm:table-cell py-2.5 px-3 text-right font-medium">Cumulative spend</th>
              <th class="py-2.5 px-3 text-right font-medium">New commuters</th>
              <th class="hidden sm:table-cell py-2.5 px-3 text-right font-medium">In top $20M (6 tests)</th>
              <th class="hidden sm:table-cell py-2.5 pl-3 text-right font-medium">Deep dive</th>
            </tr>
          </thead>
          <tbody id="nbLandBody" class="divide-y divide-[var(--border)] tabular-nums"></tbody>
        </table>
      </div>
      <p class="text-xs text-[var(--muted-foreground)] leading-relaxed">
        South 5th appears in the first $20M in {s5["t20"]} of 6 sensitivity tests{S5_NOTE}. Across all {n_all} projects, {len(always)} projects totaling ${sum(r["cost"] for r in always):.1f}M appear in the first $20M under every sensitivity test (rank correlation {RANK_CORRELATION}).
      </p>
    </section>

    <!-- Full Searchable Project List -->
    <section id="project-list" class="smap pt-10 border-t border-[var(--border)] space-y-5 scroll-mt-20">
      <div class="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div class="space-y-1.5 max-w-[62ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Full ranked project list</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            Filter by budget cap, how it would be built, or Council District. Switch tabs to inspect the protected-lanes-only $40M package featured in <a href="front-door.html" class="text-[var(--link)] hover:underline">From Your Door</a>.
          </p>
        </div>
        <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-xs sm:text-sm shrink-0 self-start" role="group" aria-label="List mode">
          <button type="button" data-list="one" class="list-btn px-3 py-1.5 font-medium nav-tr">Combined plan ({n_all})</button>
          <button type="button" data-list="lane40" class="list-btn px-3 py-1.5 font-medium nav-tr">Protected lanes $40M ({len(lane40_rows)})</button>
        </div>
      </div>

      <!-- Filter Bar -->
      <div class="flex flex-wrap items-center gap-2.5 bg-[var(--card)] border border-[var(--border)] rounded-md p-3 text-sm">
        <input id="searchInput" type="search" placeholder="Search street, cross-street, or City project..." aria-label="Search projects" class="flex-1 min-w-[200px] bg-[var(--background)] border border-[var(--border)] rounded-md px-3 py-1.5 text-sm text-[var(--foreground)]" />
        <select id="capFilter" aria-label="Filter by budget cap" class="bg-[var(--background)] border border-[var(--border)] rounded-md px-2.5 py-1.5 text-sm text-[var(--foreground)]">
          <option value="5">First $5M</option>
          <option value="10">First $10M</option>
          <option value="15">First $15M (Phase 1)</option>
          <option value="25">First $25M</option>
          <option value="40" selected>First $40M</option>
          <option value="999">All projects</option>
        </select>
        <select id="typeFilter" aria-label="Filter by facility type" class="bg-[var(--background)] border border-[var(--border)] rounded-md px-2.5 py-1.5 text-sm text-[var(--foreground)]">
          <option value="all">All types</option>
          <option value="in">Fits in the street</option>
          <option value="off">Path off the street</option>
          <option value="nb">Neighborhood Bikeways</option>
        </select>
        <select id="distFilter" aria-label="Filter by council district" class="bg-[var(--background)] border border-[var(--border)] rounded-md px-2.5 py-1.5 text-sm text-[var(--foreground)]">
          <option value="all">All districts</option>
          <option value="1">District 1</option>
          <option value="2">District 2</option>
          <option value="3">District 3</option>
          <option value="4">District 4</option>
          <option value="5">District 5</option>
          <option value="6">District 6</option>
          <option value="7">District 7</option>
          <option value="8">District 8</option>
          <option value="9">District 9</option>
          <option value="10">District 10</option>
        </select>
        <span id="filterCount" class="text-xs text-[var(--muted-foreground)] tabular-nums ml-auto"></span>
      </div>

      <div class="overflow-x-auto border-y border-[var(--border)]">
        <table class="proj-table w-full text-sm border-collapse">
          <thead>
            <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)] bg-[var(--card)]">
              <th class="py-2.5 pl-2 pr-2 font-medium">#</th>
              <th class="py-2.5 px-2 font-medium">Street / Corridor</th>
              <th class="py-2.5 px-2 font-medium">Type</th>
              <th class="py-2.5 px-2 text-right font-medium">Miles</th>
              <th class="py-2.5 px-2 text-right font-medium">Est. cost</th>
              <th class="py-2.5 px-2 text-right font-medium">Running total</th>
              <th id="thComm" class="py-2.5 px-2 text-right font-medium">+Commuters</th>
              <th class="py-2.5 px-2 font-medium">Dist.</th>
              <th class="py-2.5 pl-2 pr-2 font-medium">Treatment &amp; notes</th>
            </tr>
          </thead>
          <tbody id="projBody" class="divide-y divide-[var(--border)]"></tbody>
        </table>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-3 text-sm">
        <button type="button" id="showAllBtn" class="hidden px-3.5 py-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)] font-medium nav-tr">Show all matching rows</button>
        <div class="flex flex-wrap items-center gap-4 text-xs text-[var(--muted-foreground)] ml-auto">
          <a href="data/one_list.csv" class="text-[var(--link)] hover:underline font-semibold">Download combined list (CSV) &darr;</a>
          <a href="data/first_40M_list.csv" class="text-[var(--link)] hover:underline font-semibold">Download $40M lane list (CSV) &darr;</a>
        </div>
      </div>
    </section>

    <!-- Five Complementary Strategies -->
    <section class="pt-10 border-t border-[var(--border)] space-y-8">
      <div class="space-y-2 max-w-[65ch]">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Five broader strategies worth pairing with the list</h2>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
          Beyond funding projects strictly in citywide rank order, the same network model highlights five practical policy levers—from finishing a complete central neighborhood network to piggybacking on scheduled street repaving.
        </p>
      </div>

      <!-- Strategy 1: Finish One Concentrated Area -->
      <div class="space-y-3">
        <h3 class="text-base font-semibold text-[var(--foreground)]">1. After the first $15M, complete one concentrated neighborhood network</h3>
        <p class="text-sm text-[var(--muted-foreground)] max-w-[68ch] leading-relaxed">
          Each row compares spending ~$10M&ndash;$17M to finish a connected network inside one 1.5-mile-radius zone versus spending the same money continuing down the citywide list. In central areas like Downtown &amp; UT or Central East, finishing a complete neighborhood grid reaches two to three times as many commuters.
        </p>
        <div class="overflow-x-auto">
          <table class="w-full text-sm border-collapse">
            <thead>
              <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)]">
                <th class="py-2 pr-3 font-medium">Focus area (1.5-mi radius)</th>
                <th class="hidden sm:table-cell py-2 px-3 text-right font-medium">Additional spend</th>
                <th class="hidden sm:table-cell py-2 px-3 text-right font-medium">Easy trips inside area</th>
                <th class="py-2 px-3 text-right font-medium">+Commuters (area plan)</th>
                <th class="py-2 pl-3 text-right font-medium">Same $ down citywide list</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--border)] tabular-nums">
              <tr><td class="py-2 pr-3 font-medium">Downtown &amp; UT</td><td class="hidden sm:table-cell py-2 px-3 text-right">$9.8M</td><td class="hidden sm:table-cell py-2 px-3 text-right">33% &rarr; <strong>69%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+7,800</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+2,600</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Central East</td><td class="hidden sm:table-cell py-2 px-3 text-right">$12.8M</td><td class="hidden sm:table-cell py-2 px-3 text-right">43% &rarr; <strong>80%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+6,500</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,400</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Inner South</td><td class="hidden sm:table-cell py-2 px-3 text-right">$12.3M</td><td class="hidden sm:table-cell py-2 px-3 text-right">33% &rarr; <strong>59%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+4,600</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,400</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Hyde Park to Mueller</td><td class="hidden sm:table-cell py-2 px-3 text-right">$10.2M</td><td class="hidden sm:table-cell py-2 px-3 text-right">43% &rarr; <strong>64%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+3,500</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+2,700</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Crestview</td><td class="hidden sm:table-cell py-2 px-3 text-right">$11.1M</td><td class="hidden sm:table-cell py-2 px-3 text-right">51% &rarr; <strong>82%</strong></td><td class="py-2 px-3 text-right">+2,000</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+2,800</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Riverside &amp; Montopolis</td><td class="hidden sm:table-cell py-2 px-3 text-right">$17.4M</td><td class="hidden sm:table-cell py-2 px-3 text-right">28% &rarr; <strong>75%</strong></td><td class="py-2 px-3 text-right">+1,400</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,800</td></tr>
              <tr><td class="py-2 pr-3 font-medium">South Austin</td><td class="hidden sm:table-cell py-2 px-3 text-right">$12.1M</td><td class="hidden sm:table-cell py-2 px-3 text-right">15% &rarr; <strong>51%</strong></td><td class="py-2 px-3 text-right">+1,300</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,300</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Rundberg / Govalle / Northwest</td><td class="hidden sm:table-cell py-2 px-3 text-right">$12&ndash;$14M</td><td class="hidden sm:table-cell py-2 px-3 text-right">27&ndash;63% &rarr; <strong>72&ndash;87%</strong></td><td class="py-2 px-3 text-right">+700&ndash;800</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,400&ndash;3,600</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Strategies 2-5 -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-6 pt-2">
        <div class="border-t-2 pt-4 space-y-2" style="border-color:var(--chart-2)">
          <h3 class="text-base font-semibold text-[var(--foreground)]">2. Pilot traffic diverters on South 5th first</h3>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            Targeted half closures on South 5th (~$0.1M&ndash;$0.3M) unlock roughly 40% of the entire corridor's benefit (~590 commuters) at quick-build cost before any curb reconstruction.
          </p>
          <a href="south-5th/" class="inline-block text-sm font-semibold text-[var(--link)] hover:underline">Test South 5th diverter options &rarr;</a>
        </div>
        <div class="border-t-2 pt-4 space-y-2" style="border-color:var(--chart-1)">
          <h3 class="text-base font-semibold text-[var(--foreground)]">3. Add protected lanes during scheduled street repaving</h3>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            City paving schedules for FY 2025&ndash;2027 overlap roughly <strong class="text-[var(--foreground)]">30 miles</strong> of high-stress Bike Plan streets—including listed sections of East Oltorf, West 12th (Colorado to North Lamar), Meadow Lake, and Ridgeline. Coordinating striping with resurfacing dramatically cuts standalone installation costs.
          </p>
        </div>
        <div class="border-t-2 pt-4 space-y-2" style="border-color:var(--chart-3)">
          <h3 class="text-base font-semibold text-[var(--foreground)]">4. Safe Routes to public elementary schools</h3>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            About 612,000 Austinites live within 1.5 miles of 99 open AISD elementary schools (38% have an easy route today). A dedicated $15.7M school-access program lifts that to <strong class="text-[var(--foreground)]">55%</strong> (and raises schools where a majority of neighbors have a calm route from 34 to 53).
          </p>
        </div>
        <div class="border-t-2 pt-4 space-y-2" style="border-color:var(--chart-5)">
          <h3 class="text-base font-semibold text-[var(--foreground)]">5. Partner with UT Austin on two campus bikeways</h3>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            Two campus-adjacent Neighborhood Bikeways—San Jacinto to Hemphill Park and 21st Street / Clyde Littlefield / Manor (3.6 miles, ~$0.8M)—would open easy routes for ~555 commuters today (~290 after the first $15M), pending university partnership.
          </p>
        </div>
      </div>
    </section>

    <!-- Methods, Connections & Limitations (Collapsible) -->
    <section id="methods" class="pt-10 border-t border-[var(--border)] space-y-4 scroll-mt-20">
      <h2 class="text-[1.25rem] font-bold tracking-[-0.02em]">Methods &amp; limitations</h2>
      <div class="border-y border-[var(--border)] divide-y divide-[var(--border)] text-sm">
        <details class="py-3.5">
          <summary class="flex items-center justify-between gap-3 font-semibold text-[var(--foreground)] hover:text-[var(--primary)] nav-tr select-none">
            <span>How this spending plan builds on Bike Plan &amp; Gaps and Neighborhood Bikeways</span>
            <span class="chev text-[var(--muted-foreground)]">&rsaquo;</span>
          </summary>
          <div class="mt-3 grid grid-cols-1 md:grid-cols-3 gap-5 text-sm text-[var(--muted-foreground)] leading-relaxed">
            <div>
              <div class="font-semibold text-[var(--foreground)] mb-1">1. Adds construction costs &amp; linked pairs</div>
              The <a href="evaluation.html" class="text-[var(--link)] hover:underline">Bike Plan &amp; Gaps</a> report scores all 1,219 high-stress street segments by need without price tags. Here, we price each stretch and rank projects by <strong class="text-[var(--foreground)]">comfort gained per dollar</strong>—keeping connected stretches together when two links unlock a route as a pair.
            </div>
            <div>
              <div class="font-semibold text-[var(--foreground)] mb-1">2. Uses a construction-only baseline</div>
              Only ~1% of "Active" City design entries list a completion date. Rather than assuming design studies will be built soon, this plan counts <strong class="text-[var(--foreground)]">only finished bikeways and active construction</strong> as already built—so stalled corridors compete on equal footing.
            </div>
            <div>
              <div class="font-semibold text-[var(--foreground)] mb-1">3. Pairs arterial lanes with Neighborhood Bikeways</div>
              Protected lanes close irreplaceable arterial bottlenecks (bridges, short commercial gaps), while <a href="neighborhood-bikeways.html" class="text-[var(--link)] hover:underline">Neighborhood Bikeways</a> open long parallel residential corridors at a fraction of arterial cost. Ranking both together lets each tool work where it fits best.
            </div>
          </div>
        </details>
        <details class="py-3.5">
          <summary class="flex items-center justify-between gap-3 font-semibold text-[var(--foreground)] hover:text-[var(--primary)] nav-tr select-none">
            <span>Limitations, exclusions &amp; sensitivity checks</span>
            <span class="chev text-[var(--muted-foreground)]">&rsaquo;</span>
          </summary>
          <div class="mt-3 grid grid-cols-1 md:grid-cols-2 gap-6 text-sm text-[var(--muted-foreground)] leading-relaxed">
            <ul class="list-disc pl-5 space-y-2">
              <li><strong class="text-[var(--foreground)]">Planning-level costs:</strong> Budgets use typical Austin per-mile unit costs rather than block-level engineering bids. Re-running the $40M list with high-end costs across every project still retains <strong>75%</strong> of the access gain; banning all road diets (building off-street paths instead) retains <strong>64%</strong>.</li>
              <li><strong class="text-[var(--foreground)]">Desktop verification only:</strong> Every top-ranked segment and all {n_new} newly added gaps were checked against City bikeway maps and project records, but none has been inspected on the ground yet.</li>
            </ul>
            <ul class="list-disc pl-5 space-y-2">
              <li><strong class="text-[var(--foreground)]">Exclusions:</strong> Private Domain streets (Kramer Ln, Esperanza Crossing) and ~18 miles that Project Connect light rail or I-35 reconstruction will rebuild are omitted so near-term bike dollars are not torn up. That includes Guadalupe up to North Lamar, and North Lamar from there to Crestview, the line's first planned extension. North Lamar south of Guadalupe stays in.</li>
              <li><strong class="text-[var(--foreground)]">Geographic balance:</strong> Purely maximizing citywide access per dollar allocates more funding to high-density central and northwest corridors (~$1M in District 1 vs. $6M+ in Districts 6 and 7 on the $40M lane list); bond packages typically add district equity floors.</li>
            </ul>
          </div>
        </details>
      </div>
    </section>

    <footer class="pt-6 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-3 text-sm text-[var(--muted-foreground)]">
      <span>Austin Bike Gaps &middot; Top-Priority Spending Plan (Dec 2026)</span>
      <div class="flex flex-wrap items-center gap-5">
        <a href="index.html" class="hover:text-[var(--foreground)] nav-tr">Spending Map</a>
        <a href="evaluation.html" class="hover:text-[var(--foreground)] nav-tr">Bike Plan</a>
        <a href="map.html" class="hover:text-[var(--foreground)] nav-tr">Gap Map</a>
        <a href="front-door.html" class="hover:text-[var(--foreground)] nav-tr">From Your Door</a>
        <a href="neighborhood-bikeways.html" class="hover:text-[var(--foreground)] nav-tr">Neighborhood Bikeways</a>
      </div>
    </footer>

  </main>

  <script>
const SPEND_DATA = {data_json};
  </script>
  <script>
  (function () {{
    "use strict";

    const TIERS = {json.dumps(tiers)};
    const COMPARE = {json.dumps(compare)};
    const NB_LINK = {json.dumps(report)};
    const TYPES = {{ in: ["lane", "Fits in the street"], off: ["high", "Path off the street"], nb: ["quiet", "Neighborhood Bikeway"] }};

    let activeTier = 15;
    let activeCb = 15;
    let activeList = "one";
    let expanded = false;

    const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }}[c]));
    const fmtM = (v) => (v < 0.1 ? "$" + Math.round(v * 1000) + "k" : "$" + v.toFixed(2) + "M");

    function styleGroup(sel, active, attr) {{
      document.querySelectorAll(sel).forEach((b) => {{
        const on = String(b.dataset[attr]) === String(active);
        b.style.background = on ? "var(--primary)" : "transparent";
        b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)";
        b.setAttribute("aria-pressed", on ? "true" : "false");
      }});
    }}

    function renderTier() {{
      styleGroup(".tier-btn", activeTier, "tier");
      const t = TIERS[activeTier];
      document.getElementById("tierSummary").innerHTML = `
        <div class="py-4 sm:pr-5">
          <div class="text-xs font-medium text-[var(--muted-foreground)]">Projects funded</div>
          <div class="text-[1.6rem] font-bold tabular-nums leading-tight mt-1">${{t.projs}}</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">${{t.lanes}} protected lanes &middot; ${{t.nb}} Neighborhood Bikeway${{t.nb === 1 ? "" : "s"}}</div>
        </div>
        <div class="py-4 sm:px-5">
          <div class="text-xs font-medium text-[var(--muted-foreground)]">New comfortable miles</div>
          <div class="text-[1.6rem] font-bold tabular-nums leading-tight mt-1">${{t.mi}} mi</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Added beyond current construction</div>
        </div>
        <div class="py-4 sm:px-5">
          <div class="text-xs font-medium text-[var(--muted-foreground)]">Additional easy commuters</div>
          <div class="text-[1.6rem] font-bold tabular-nums leading-tight mt-1" style="color:var(--success)">+${{t.comm.toLocaleString()}}</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Commutes &le; 5 mi (&le; 30% perceived detour)</div>
        </div>
        <div class="py-4 sm:pl-5">
          <div class="text-xs font-medium text-[var(--muted-foreground)]">Easy commute share</div>
          <div class="text-[1.6rem] font-bold tabular-nums leading-tight mt-1">${{t.share}}</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Up from 25.1% baseline (construction only)</div>
        </div>`;
      document.getElementById("tierBikeways").innerHTML =
        `<strong class="text-[var(--foreground)]">Neighborhood Bikeways unlocked by ${{t.label}}:</strong> ${{t.nbNames.join(", ")}}.`;
    }}

    function renderCompare() {{
      styleGroup(".cb-btn", activeCb, "cb");
      const rows = COMPARE[activeCb];
      const max = Math.max(...rows.map((r) => r.val));
      document.getElementById("compareBars").innerHTML = rows.map((r) => `
        <div class="space-y-1 text-sm">
          <div class="flex flex-wrap justify-between gap-2">
            <span class="font-medium text-[var(--foreground)]">${{r.label}}</span>
            <span class="tabular-nums font-bold">+${{r.val.toLocaleString()}} commuters</span>
          </div>
          <div class="h-5 rounded-[2px] bg-[var(--card)] border border-[var(--border)] overflow-hidden">
            <div style="width:${{((r.val / max) * 100).toFixed(1)}}%;background:${{r.color}}" class="h-full"></div>
          </div>
          <div class="text-xs text-[var(--muted-foreground)]">${{r.note}}</div>
        </div>`).join("");
    }}

    function renderNbLand() {{
      const nbs = SPEND_DATA.one.filter((r) => r.nb);
      document.getElementById("nbLandBody").innerHTML = nbs.map((r) => {{
        const lk = NB_LINK[r.name] || {{ href: "neighborhood-bikeways.html", text: "Corridor index &rarr;" }};
        return `
          <tr class="hover:bg-[var(--card)] nav-tr">
            <td class="py-2.5 pr-3 font-semibold">#${{r.rk}}</td>
            <td class="py-2.5 px-2 sm:px-3 font-semibold text-[var(--foreground)]"><span class="hidden sm:inline">${{esc(r.name)}}</span><a href="${{lk.href}}" class="sm:hidden text-[var(--link)] hover:underline">${{esc(r.name)}}</a></td>
            <td class="hidden sm:table-cell py-2.5 px-3 text-right whitespace-nowrap">${{r.mi.toFixed(2)}} mi</td>
            <td class="py-2.5 px-3 text-right">${{fmtM(r.cost)}}</td>
            <td class="hidden sm:table-cell py-2.5 px-3 text-right">${{fmtM(r.cum)}}</td>
            <td class="py-2.5 px-3 text-right font-semibold" style="color:var(--success)">+${{r.comm.toLocaleString()}}</td>
            <td class="hidden sm:table-cell py-2.5 px-3 text-right">${{r.t20}} / 6</td>
            <td class="hidden sm:table-cell py-2.5 pl-3 text-right whitespace-nowrap"><a href="${{lk.href}}" class="text-[var(--link)] hover:underline font-medium">${{lk.text}}</a></td>
          </tr>`;
      }}).join("");
    }}

    function renderTable() {{
      styleGroup(".list-btn", activeList, "list");
      const isOne = activeList === "one";
      const typeSel = document.getElementById("typeFilter");
      typeSel.querySelector('[value="nb"]').disabled = !isOne;
      if (!isOne && typeSel.value === "nb") typeSel.value = "all";
      document.getElementById("thComm").textContent = isOne ? "+Commuters" : "Status";

      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const cap = parseFloat(document.getElementById("capFilter").value);
      const tf = typeSel.value;
      const df = document.getElementById("distFilter").value;

      const src = isOne ? SPEND_DATA.one : SPEND_DATA.lane40;
      const filtered = src.filter((r) => {{
        if (r.cum > cap + 0.01) return false;
        if (tf !== "all" && r.y !== tf) return false;
        if (df !== "all") {{
          const parts = String(r.dist || "").split("/");
          if (!parts.includes(df)) return false;
        }}
        if (q) {{
          const hay = `${{r.name}} ${{r.from}} ${{r.to}} ${{r.work}} ${{r.how || ""}} ${{r.note}} ${{r.proj}}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});

      document.getElementById("filterCount").textContent = `${{filtered.length}} of ${{src.length}} shown`;
      const limit = expanded ? filtered.length : 40;
      const rows = filtered.slice(0, limit);
      const btn = document.getElementById("showAllBtn");
      if (filtered.length > limit) {{
        btn.classList.remove("hidden");
        btn.textContent = `Show all ${{filtered.length}} matching projects`;
      }} else {{
        btn.classList.add("hidden");
      }}

      if (!rows.length) {{
        document.getElementById("projBody").innerHTML = `<tr><td colspan="9" class="py-8 text-center text-[var(--muted-foreground)]">No projects match those filters. Try raising the budget cap or clearing the search box.</td></tr>`;
        return;
      }}

      document.getElementById("projBody").innerHTML = rows.map((r) => {{
        const [color, kind] = TYPES[r.y];
        const badge = `<span class="inline-flex items-center gap-1.5 text-[13px] font-semibold leading-tight"><i class="shrink-0 w-3 h-3 rounded-[3px]" style="background:var(--sm-${{color}})"></i>${{kind}}</span>`;
        const col7 = isOne
          ? `<span class="font-semibold" style="color:${{r.comm >= 300 ? "var(--success)" : "var(--foreground)"}}">+${{r.comm.toLocaleString()}}</span>`
          : (r.proj ? `<span class="text-xs text-[var(--link)]">Active City</span>` : `<span class="text-xs text-[var(--muted-foreground)]">Unfunded</span>`);
        const extra = [];
        if (r.proj) extra.push(`Active City project: ${{esc(r.proj)}}`);
        if (r.note) extra.push(esc(r.note));
        if (r.tx > 0) extra.push(`${{Math.round(r.tx * 100)}}% TxDOT roadway`);
        const linkHtml = r.nb && NB_LINK[r.name]
          ? ` <a href="${{NB_LINK[r.name].href}}" class="text-[var(--link)] hover:underline font-medium whitespace-nowrap">${{NB_LINK[r.name].text}}</a>`
          : "";
        return `
          <tr class="hover:bg-[var(--card)] nav-tr align-top">
            <td class="py-2.5 pl-2 pr-2 tabular-nums font-semibold text-[var(--muted-foreground)]">${{r.rk}}</td>
            <td class="py-2.5 px-2 min-w-[180px]">
              <div class="font-semibold text-[var(--foreground)]">${{isOne ? `<a href="index.html#p${{r.rk}}" class="text-[var(--link)] hover:underline" title="See it on the map">${{esc(r.name)}}</a>` : esc(r.name)}}</div>
              <div class="text-xs text-[var(--muted-foreground)]">${{esc(r.from)}} &rarr; ${{esc(r.to)}}</div>
            </td>
            <td class="py-2.5 px-2">${{badge}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap" data-unit=" mi">${{r.mi.toFixed(2)}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{fmtM(r.cost)}}</td>
            <td class="total py-2.5 px-2 text-right tabular-nums whitespace-nowrap font-medium">${{fmtM(r.cum)}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap"${{isOne ? ` data-unit=" commuters"` : ""}}>${{col7}}</td>
            <td class="py-2.5 px-2 tabular-nums whitespace-nowrap text-xs text-[var(--muted-foreground)]">${{r.dist ? "D" + esc(r.dist) : "&mdash;"}}</td>
            <td class="py-2.5 pl-2 pr-2 text-xs text-[var(--muted-foreground)] max-w-[300px]">
              <div class="text-[var(--foreground)] font-medium">${{esc(r.nb || !r.how ? r.work : r.how)}}${{linkHtml}}</div>
              ${{extra.length ? `<div class="mt-0.5 leading-snug">${{extra.join(" &middot; ")}}</div>` : ""}}
            </td>
          </tr>`;
      }}).join("");
    }}

    document.querySelectorAll(".tier-btn").forEach((b) => b.addEventListener("click", () => {{
      activeTier = Number(b.dataset.tier);
      renderTier();
      const capEl = document.getElementById("capFilter");
      capEl.value = String(activeTier);
      expanded = false;
      renderTable();
    }}));
    document.querySelectorAll(".cb-btn").forEach((b) => b.addEventListener("click", () => {{ activeCb = Number(b.dataset.cb); renderCompare(); }}));
    document.querySelectorAll(".list-btn").forEach((b) => b.addEventListener("click", () => {{ activeList = b.dataset.list; expanded = false; renderTable(); }}));
    ["searchInput", "capFilter", "typeFilter", "distFilter"].forEach((id) => {{
      document.getElementById(id).addEventListener("input", () => {{ expanded = false; renderTable(); }});
      document.getElementById(id).addEventListener("change", () => {{ expanded = false; renderTable(); }});
    }});
    document.getElementById("showAllBtn").addEventListener("click", () => {{ expanded = true; renderTable(); }});

    renderTier();
    renderCompare();
    renderNbLand();
    renderTable();
  }})();
  </script>
  <script src="spending-map/data.js"></script>
  <script src="spending-map/map.js"></script>
  <script>
  document.querySelectorAll("a[data-high]").forEach((a) => a.addEventListener("click", (e) => {{
    e.preventDefault();
    SpendingMap.pick({{ k: "h", i: Number(a.dataset.high) }}, true);
    document.getElementById("map").scrollIntoView({{ block: "start" }});
  }}));
  document.addEventListener("DOMContentLoaded",function(){{if(window.syncThemeIcon)window.syncThemeIcon();}});
  </script>
</body>
</html>
"""
    (DOCS / "spending-plan.html").write_text(html, encoding="utf-8")
    shutil.copy2(RESEARCH / "one_list.csv", DOCS_DATA / "one_list.csv")
    shutil.copy2(RESEARCH / "first_40M_list.csv", DOCS_DATA / "first_40M_list.csv")
    print(f"[Build] Wrote docs/spending-plan.html ({len(html) / 1024:.1f} KB)")


def _decode_map_line(s: str) -> list[tuple[int, int]]:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    lut = {ch: i for i, ch in enumerate(alphabet)}
    out = []
    idx = 0
    x = 0
    y = 0
    n = len(s)
    while idx < n:
        res = 0
        shift = 0
        while idx < n:
            b = lut[s[idx]]
            idx += 1
            res |= (b & 31) << shift
            shift += 5
            if b < 32:
                break
        x += ~(res >> 1) if (res & 1) else (res >> 1)
        res = 0
        shift = 0
        while idx < n:
            b = lut[s[idx]]
            idx += 1
            res |= (b & 31) << shift
            shift += 5
            if b < 32:
                break
        y += ~(res >> 1) if (res & 1) else (res >> 1)
        out.append((x, y))
    return out


def _solve_affine(rows: list[tuple[float, float, float]]) -> list[float]:
    A = [[0.0] * 3 for _ in range(3)]
    B = [0.0] * 3
    for x1, x2, y in rows:
        v = [x1, x2, 1.0]
        for i in range(3):
            B[i] += v[i] * y
            for j in range(3):
                A[i][j] += v[i] * v[j]
    for i in range(3):
        piv = A[i][i]
        for j in range(i, 3):
            A[i][j] /= piv
        B[i] /= piv
        for k in range(3):
            if k != i:
                f = A[k][i]
                for j in range(i, 3):
                    A[k][j] -= f * A[i][j]
                B[k] -= f * B[i]
    return B


def extract_austin_backdrop() -> tuple[dict, callable, callable]:
    """Extract Austin citywide backdrop and a local block-level street clipper aligned to routes.geojson."""
    md = json.loads(re.search(r"const MAP_DATA = (\{.*?\});\n", (DOCS / "map.html").read_text(encoding="utf-8")).group(1))
    gj = json.loads((DOCS_DATA / "austin_street_segments_top300.geojson").read_text(encoding="utf-8"))
    by_id = {s[0]: s for s in md["segs"]}
    pairs = []
    for feat in gj["features"]:
        sid = feat["properties"]["segment_id"]
        if sid not in by_id:
            continue
        geom = feat["geometry"]
        lon, lat = geom["coordinates"][0] if geom["type"] == "LineString" else geom["coordinates"][0][0]
        encoded_lines = by_id[sid][28]
        if not encoded_lines:
            continue
        pts = _decode_map_line(encoded_lines[0])
        if not pts:
            continue
        c_end = geom["coordinates"][-1] if geom["type"] == "LineString" else geom["coordinates"][-1][-1]
        pairs.append((lon, lat, pts[0][0], pts[0][1]))
        pairs.append((c_end[0], c_end[1], pts[-1][0], pts[-1][1]))

    cx = _solve_affine([(lo, la, x) for lo, la, x, y in pairs])
    cy = _solve_affine([(lo, la, y) for lo, la, x, y in pairs])
    inliers = [
        p for p in pairs
        if math.hypot(cx[0] * p[0] + cx[1] * p[1] + cx[2] - p[2], cy[0] * p[0] + cy[1] * p[1] + cy[2] - p[3]) < 10
    ]
    cx = _solve_affine([(lo, la, x) for lo, la, x, y in inliers])
    cy = _solve_affine([(lo, la, y) for lo, la, x, y in inliers])

    def project(lon: float, lat: float) -> list[int]:
        return [int(round(cx[0] * lon + cx[1] * lat + cx[2])), int(round(cy[0] * lon + cy[1] * lat + cy[2]))]

    decoded = {k: [_decode_map_line(s) for s in md[k]] for k in ("s1", "s2", "s3", "s4", "s5", "built", "creeks", "lakes")}

    p_sw = project(-97.835, 30.165)
    p_ne = project(-97.685, 30.385)
    x_min, x_max = min(p_sw[0], p_ne[0]), max(p_sw[0], p_ne[0])
    y_min, y_max = min(p_sw[1], p_ne[1]), max(p_sw[1], p_ne[1])

    def clip_layer(lines: list[list[tuple[int, int]]], bx0: int, by0: int, bx1: int, by1: int, step: int = 1) -> list[list[int]]:
        kept = []
        for pts in lines:
            if any(bx0 <= x <= bx1 and by0 <= y <= by1 for x, y in pts):
                if step > 1 and len(pts) > 4:
                    pts = pts[::step] + ([pts[-1]] if (len(pts) - 1) % step else [])
                kept.append([v for pt in pts for v in pt])
        return kept

    backdrop = {
        "bbox": [x_min, y_min, x_max, y_max],
        "lakes": clip_layer(decoded["lakes"], x_min, y_min, x_max, y_max, step=2),
        "s5": clip_layer(decoded["s5"], x_min, y_min, x_max, y_max, step=2),
        "s4": clip_layer(decoded["s4"], x_min, y_min, x_max, y_max, step=2),
        "built": clip_layer(decoded["built"], x_min, y_min, x_max, y_max, step=2),
        "lm": [
            [name, x, y, tier]
            for name, x, y, tier, *_ in md["lm"]
            if x_min + 20 <= x <= x_max - 20 and y_min + 20 <= y <= y_max - 20 and tier <= 2
        ][:28],
    }

    def extract_local_grid(proj_lines: list[list[int]], pad: int = 58) -> dict:
        xs = [ln[i] for ln in proj_lines for i in range(0, len(ln), 2)]
        ys = [ln[i + 1] for ln in proj_lines for i in range(0, len(ln), 2)]
        lx0, lx1 = min(xs) - pad, max(xs) + pad
        ly0, ly1 = min(ys) - pad, max(ys) + pad
        return {
            "bbox": [lx0, ly0, lx1, ly1],
            "s1": clip_layer(decoded["s1"], lx0, ly0, lx1, ly1, step=1),
            "s2": clip_layer(decoded["s2"], lx0, ly0, lx1, ly1, step=1),
            "s3": clip_layer(decoded["s3"], lx0, ly0, lx1, ly1, step=1),
            "s4": clip_layer(decoded["s4"], lx0, ly0, lx1, ly1, step=1),
            "s5": clip_layer(decoded["s5"], lx0, ly0, lx1, ly1, step=1),
            "built": clip_layer(decoded["built"], lx0, ly0, lx1, ly1, step=1),
            "creeks": clip_layer(decoded["creeks"], lx0, ly0, lx1, ly1, step=2),
        }

    return backdrop, project, extract_local_grid


def _split_route_zones(raw_coords: list[list[float]], project: callable, zone_fn: callable) -> list[dict]:
    """Split a continuous lon/lat LineString into overlapping projected polylines tagged by zone."""
    if not raw_coords:
        return []
    segs: list[dict] = []
    cur_zone = zone_fn(raw_coords[0][0], raw_coords[0][1])
    cur_pts = list(project(raw_coords[0][0], raw_coords[0][1]))
    for idx in range(1, len(raw_coords)):
        lo, la = raw_coords[idx]
        z = zone_fn(lo, la)
        xy = project(lo, la)
        if z != cur_zone:
            cur_pts.extend(xy)
            segs.append({"zone": cur_zone, "pts": cur_pts})
            cur_zone = z
            cur_pts = list(xy)
        else:
            cur_pts.extend(xy)
    if len(cur_pts) >= 4:
        segs.append({"zone": cur_zone, "pts": cur_pts})
    return segs


# Pieces of the bikeways landing page and of the page for each route. The scripts are docs/bikeways/landing.js and report.js.
BIKEWAYS_LANDING = r"""  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-8 sm:py-10 space-y-10">

    <!-- Compact Framing Intro -->
    <div class="space-y-3 max-w-[70ch]">
      <h1 class="text-[1.75rem] sm:text-[2.35rem] font-bold tracking-[-0.025em] leading-[1.12] text-[var(--foreground)]">
        Calming Austin's residential streets into Neighborhood Bikeways
      </h1>
      <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
        We screened over 600 residential corridors to find Austin's @@N@@ highest-impact Neighborhood Bikeways, then modeled traffic calming block by block on @@modeled@@ of them—starting with our deepest interactive diverter model on <strong class="text-[var(--foreground)]">South 5th</strong>.
      </p>
      <p class="text-base leading-relaxed border-l-4 pl-4" style="border-color:#0072b2">
        <strong>Start with South 5th.</strong> On its own it would give about @@TOP@@ more commuters an easy ride. The next best route would help @@NEXT@@. <a href="south-5th/" class="font-semibold text-[var(--link)] underline underline-offset-2">See the South 5th plan</a>
      </p>
    </div>

    <!-- STAGE 3: ALL CORRIDORS (CITYWIDE OVERVIEW MAP & FULL INDEX) -->
    <section aria-label="All @@N@@ routes" class="space-y-10">
      <div class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-3">
          <div class="space-y-1">
            <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Citywide map: all @@N@@ priority Neighborhood Bikeways (@@MILES@@ miles)</h2>
            <p class="text-sm text-[var(--muted-foreground)]">
              Together, these @@N@@ routes cost ~$@@COST@@M at planning scale and open direct low-stress commutes for ~@@ALONE@@ more riders—or up to ~@@PAIRED@@ when paired with arterial protected-lane gaps. Tap any route to see it, then open its report.
            </p>
          </div>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
          <div class="lg:col-span-7 relative rounded-md border border-[var(--border)] overflow-hidden bg-[var(--card)] self-start">
            <canvas id="nbMap" class="w-full h-full block" style="height:min(125vw,560px);touch-action:pan-y" role="img" aria-label="Interactive citywide map of @@N@@ Austin Neighborhood Bikeway corridors"></canvas>
            <div class="absolute top-3 right-3 flex flex-col rounded-lg border border-[var(--border)] bg-[var(--background)] overflow-hidden">
              <button type="button" id="nbZin" class="w-11 h-11 hover:bg-[var(--card)] text-xl font-bold border-b border-[var(--border)]" aria-label="Zoom in">+</button>
              <button type="button" id="nbZout" class="w-11 h-11 hover:bg-[var(--card)] text-xl font-bold border-b border-[var(--border)]" aria-label="Zoom out">&minus;</button>
              <button type="button" id="nbZfit" class="w-11 h-11 hover:bg-[var(--card)] text-[15px] font-semibold" title="Reset view" aria-label="Reset map view">&#8634;</button>
            </div>
          </div>
          <div id="nbDetail" class="lg:col-span-5 border border-[var(--border)] rounded-md bg-[var(--background)] p-5 flex flex-col gap-5"></div>
        </div>
        <div class="flex flex-wrap gap-x-5 gap-y-2 text-[15px] text-[var(--muted-foreground)]">
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#0072b2"></span>South 5th: full traffic simulator</span>
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#009e73"></span>Block-level calming map (@@PLANS@@ streets)</span>
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#e69f00"></span>Citywide priority corridor (@@REST@@ streets)</span>
          <span class="inline-flex items-center gap-2"><span class="w-5 h-0.5 inline-block" style="background:#56b4e9"></span>Built AAA bikeways today</span>
        </div>
      </div>

      <div class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h3 class="text-lg font-bold tracking-[-0.015em]">Complete index of the @@N@@ Neighborhood Bikeways</h3>
            <p class="text-sm text-[var(--muted-foreground)]">Tap any row to see it on the map, or open its report.</p>
          </div>
          <a href="data/neighborhood_bikeways.geojson" class="text-[13px] font-semibold text-[var(--link)] hover:underline">Download routes GeoJSON &darr;</a>
        </div>

        <div class="overflow-x-auto border-y border-[var(--border)]">
          <table class="w-full text-sm border-collapse">
            <thead>
              <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)] bg-[var(--card)]">
                <th class="py-2.5 pl-2 pr-2 font-medium">#</th>
                <th class="py-2.5 px-2 font-medium">Corridor &amp; neighborhoods</th>
                <th class="hidden sm:table-cell py-2.5 px-2 text-right font-medium">Miles (to build)</th>
                <th class="hidden sm:table-cell py-2.5 px-2 text-right font-medium">Planning cost</th>
                <th class="py-2.5 px-2 text-right font-medium">+Commuters</th>
                <th class="hidden sm:table-cell py-2.5 px-2 text-right font-medium">Spending list rank</th>
                <th class="hidden sm:table-cell py-2.5 pl-2 pr-2 text-right font-medium">Report</th>
              </tr>
            </thead>
            <tbody id="nbIndexBody" class="divide-y divide-[var(--border)]"></tbody>
          </table>
        </div>

        <div class="bg-[var(--card)] border border-[var(--border)] rounded-md p-4 text-sm text-[var(--muted-foreground)] leading-relaxed">
          <strong class="text-[var(--foreground)]">16-mile cross-town spine opportunity:</strong> Linking <em>Medical Parkway &amp; Woodrow</em>, the <em>Shoal Creek Trail</em>, the <em>Pfluger Bridge</em>, <em>Bluebonnet &amp; Clawson</em>, and <em>Merriwood &amp; Lunar</em> creates a continuous 16-mile north&ndash;south route from Crestview to Dittmar. Two-thirds already exists; finishing the remaining connectors beyond the @@N@@ corridors adds roughly $1.3M.
        </div>
      </div>

      <div id="checks" class="space-y-4 scroll-mt-20">
        <div class="space-y-1.5 max-w-[70ch]">
          <h3 class="text-lg font-bold tracking-[-0.015em]">Two checks every route has to pass</h3>
          <p class="text-base text-[var(--muted-foreground)] leading-relaxed">A quiet street is not enough. A route comes off the list, or gets moved, if it fails either of these.</p>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-5 text-base leading-relaxed">
          <div class="border border-[var(--border)] rounded-md p-5 space-y-2.5">
            <h4 class="font-bold text-[var(--foreground)]">1. Does it add something the next street over doesn't have?</h4>
            <p class="text-[var(--muted-foreground)]">If protected lanes already run nearby, a bikeway mostly moves riders from one good street to another. We score each route again counting protected lanes as just as good, and drop it if it loses more than 40% of its benefit.</p>
            <p class="text-[var(--muted-foreground)]"><strong class="text-[var(--foreground)]">Taken off: Tisdale to Grover.</strong> Woodrow Avenue, about 1,000 feet west, got protected lanes from Koenig to Mullen in fall 2026. With those counted in full, Grover loses half its benefit. <a href="bikeways/tisdale-to-grover.html" class="text-[var(--link)] underline underline-offset-2">See what we had planned</a></p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-5 space-y-2.5">
            <h4 class="font-bold text-[var(--foreground)]">2. Do drivers have another way?</h4>
            <p class="text-[var(--muted-foreground)]">A shared street only works with few cars, so some have to be turned away. Where a street carries more than 3,000 cars a day, it has to be a local street, or have a bigger one within a quarter mile that runs the same way. If not, only protected lanes will do.</p>
            <p class="text-[var(--muted-foreground)]"><strong class="text-[var(--foreground)]">Moved off West Mary: Live Oak and Wilson, and Monroe.</strong> West Mary is the only street across the railroad between Barton Springs Road and Oltorf, about a mile apart, and it carried up to 7,300 cars a day in 2015. Both routes now start at South 5th. South 5th passes, because drivers can use South Lamar or South 1st instead.</p>
          </div>
        </div>
      </div>

      <div class="border border-[var(--border)] rounded-md p-5 space-y-3 bg-[var(--background)]">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-[var(--foreground)]">@@MODELED@@ modeled corridors: miles over NACTO's 2,000 cars/day limit</h3>
            <span id="yrCaption" class="text-[13px] text-[var(--muted-foreground)]"></span>
          </div>
          <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-[13px]" role="group" aria-label="Summary traffic year">
            <button type="button" data-yr="2015" class="yr-btn px-3 min-h-[44px] font-medium nav-tr">2015 counts</button>
            <button type="button" data-yr="2023" class="yr-btn px-3 min-h-[44px] font-medium nav-tr">2023 est.</button>
          </div>
        </div>
        <div id="overChart" class="space-y-2"></div>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 gap-8 pt-6 border-t border-[var(--border)] text-sm">
        <div class="space-y-2.5">
          <h3 class="font-bold text-[var(--foreground)]">Recommended phased rollout</h3>
          <ol class="list-decimal pl-5 space-y-1.5 text-[var(--muted-foreground)] leading-relaxed text-[15px]">
            <li><strong class="text-[var(--foreground)]">Count traffic for one full week first:</strong> 2015 City counts and 2023 TxDOT estimates differ sharply (@@OVER15@@ mi over 2,000 in 2015 vs. @@OVER23@@ mi in 2023 across @@streets@@ streets). Fresh counts show immediately whether speed cushions alone suffice.</li>
            <li><strong class="text-[var(--foreground)]">Build cushions, 20 mph signage, short lanes, and beacons first:</strong> Low-controversy upgrades that deliver immediate safety gains.</li>
            <li><strong class="text-[var(--foreground)]">Pilot half closures only on blocks still above 2,000 cars/day:</strong> Use modular planters and monitor side streets during a 6-month trial.</li>
          </ol>
        </div>
        <div class="space-y-2.5">
          <h3 class="font-bold text-[var(--foreground)]">Key caveats &amp; cost scales</h3>
          <ul class="list-disc pl-5 space-y-1.5 text-[var(--muted-foreground)] leading-relaxed text-[15px]">
            <li><strong class="text-[var(--foreground)]">Why two cost scales appear:</strong> The @@N@@-route table uses Austin's ~$600k/mi planning allowance (matching the <a href="spending-plan.html" class="text-[var(--link)] hover:underline">Spending Plan</a>). The block-level plans use Austin's actual recent cushion/signage cost (~$210k/mi) plus ~$60k per diverter.</li>
            <li><strong class="text-[var(--foreground)]">Signs alone lose ~80% of the gain:</strong> Without speed cushions, diverters, and safe arterial crossings, busy cut-through streets stay too stressful for most riders.</li>
            <li><strong class="text-[var(--foreground)]">Field engineering required:</strong> Austin Fire Department clearance, CapMetro bus routes (such as Bus 105 on South 5th), drainage, and neighbor outreach must precede any pilot.</li>
          </ul>
        </div>
      </div>
    </section>


"""

REPORT_OPTIONS = r"""      <div class="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div id="corOptBar" class="flex flex-wrap items-center gap-1.5 text-[15px]" role="group" aria-label="Select calming option"></div>
        <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-[13px] shrink-0 self-start md:self-auto" role="group" aria-label="Traffic count baseline">
          <button type="button" data-yr="2015" class="yr-btn px-3 min-h-[44px] font-medium nav-tr">2015 City counts</button>
          <button type="button" data-yr="2023" class="yr-btn px-3 min-h-[44px] font-medium nav-tr">2023 TxDOT est.</button>
        </div>
      </div>

"""

REPORT_MAP = r"""      <div class="space-y-3">
        <div class="relative rounded-lg border border-[var(--border)] overflow-hidden bg-[var(--card)]">
          <canvas id="corMap" class="w-full block" style="height:min(118vw,520px);touch-action:pan-y" role="img" aria-label="Zoomed interactive street map for selected Neighborhood Bikeway"></canvas>
          <div class="absolute top-3 right-3 flex flex-col rounded-lg border border-[var(--border)] bg-[var(--background)]/95 overflow-hidden shadow-sm text-sm">
            <button type="button" id="corZin" class="w-11 h-11 hover:bg-[var(--card)] font-bold border-b border-[var(--border)]" aria-label="Zoom in">+</button>
            <button type="button" id="corZout" class="w-11 h-11 hover:bg-[var(--card)] font-bold border-b border-[var(--border)]" aria-label="Zoom out">&minus;</button>
            <button type="button" id="corZfit" class="w-11 h-11 hover:bg-[var(--card)] text-[13px] font-semibold" title="Reset view" aria-label="Reset map view">&#8634;</button>
          </div>
          <div id="corPinCard" class="hidden absolute left-3 right-14 bottom-3 sm:max-w-md rounded-md border border-[var(--border)] bg-[var(--background)]/95 backdrop-blur px-3.5 py-2.5 text-[15px] shadow-md"></div>
        </div>

"""

REPORT_KEY = r"""        <div class="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-[var(--muted-foreground)]">
          <span class="font-semibold text-[var(--foreground)]">Map key:</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-4 h-1.5 rounded inline-block" style="background:#009e73"></span>Calm shared street (&le; 2,000 cars/day)</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-4 h-1.5 rounded inline-block" style="background:#e69f00"></span>Tight / needs 20 mph calming</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-4 h-1.5 rounded inline-block" style="background:#c2410c"></span>Over 2,000 cars/day</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-4 h-1.5 rounded inline-block" style="background:#0072b2"></span>Short protected bike lane</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-2.5 h-2.5 rotate-45 inline-block" style="background:#e2551f"></span>Half closure</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-full inline-block" style="background:#991b1b"></span>Full diverter</span>
          <span class="inline-flex items-center gap-1.5"><span class="w-2.5 h-2.5 rounded-[2px] inline-block" style="background:#0072b2"></span>Crossing beacon</span>
          <span class="ml-auto italic">Tap any corner marker to inspect</span>
        </div>
"""

SIMPLE_KEY = r"""        <div class="flex flex-wrap items-center gap-x-5 gap-y-2 text-[15px] text-[var(--muted-foreground)]">
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#009e73"></span>Needs slowing</span>
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#56b4e9"></span>Has bike lanes or is calm already</span>
          <span class="inline-flex items-center gap-2"><span class="w-3 h-3 rounded-[2px] inline-block" style="background:#0072b2"></span>New crossing</span>
        </div>
"""

REPORT_COMPARE = r"""      <div id="corStats" class="grid grid-cols-2 lg:grid-cols-4 gap-5 pt-4 border-t-2 border-[var(--foreground)]"></div>

      <div class="space-y-4 pt-6 border-t border-[var(--border)]">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <h3 class="text-lg font-bold tracking-[-0.015em]">All options compared</h3>
          <span class="text-[13px] text-[var(--muted-foreground)]">Tap any plan to preview it on the map above &middot; dashed line = NACTO 2,000 cars/day limit</span>
        </div>
        <div id="corCompare" class="grid grid-cols-1 md:grid-cols-2 gap-3"></div>
      </div>

"""

REPORT_KIT = r"""      <details class="border border-[var(--border)] rounded-md bg-[var(--card)]/40">
        <summary class="px-5 py-3.5 flex items-center justify-between gap-3 text-sm font-semibold text-[var(--foreground)] hover:text-[var(--primary)] nav-tr select-none">
          <span>Traffic-calming toolkit: what speed cushions, half closures, full diverters, and short lanes look like</span>
          <span class="chev text-[var(--muted-foreground)]">&rsaquo;</span>
        </summary>
        <div class="px-5 pb-5 pt-3 border-t border-[var(--border)] bg-[var(--background)] rounded-b-md grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><g fill="#4b5250"><rect x="50" y="5" width="20" height="15" rx="2"/><rect x="50" y="24.5" width="20" height="15" rx="2"/><rect x="50" y="44" width="20" height="15" rx="2"/></g><path d="M52 8v9l7-4.5zM52 27.5v9l7-4.5zM52 47v9l7-4.5zM68 8v9l-7-4.5zM68 27.5v9l-7-4.5zM68 47v9l-7-4.5z" fill="#fff"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Speed cushions</div>
            <p class="text-[13px] text-[var(--muted-foreground)] leading-relaxed">Raised pads spaced ~300 ft apart that slow cars toward 20 mph while letting bikes and fire trucks pass smoothly. Cuts volume ~20%.</p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect x="46" y="34" width="28" height="22" rx="3" fill="#7c5a3c" stroke="#e2551f" stroke-width="2"/><rect x="42" y="57" width="36" height="7" fill="#009e73"/><g fill="#3f8f4f"><circle cx="53" cy="41" r="3.5"/><circle cx="61" cy="46" r="3.5"/><circle cx="68" cy="40" r="3.5"/><circle cx="55" cy="50" r="3"/><circle cx="67" cy="50" r="3"/></g><path d="M96 16H30M38 9l-9 7 9 7" fill="none" stroke="#fff" stroke-width="4"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Half closure</div>
            <p class="text-[13px] text-[var(--muted-foreground)] leading-relaxed">Planted curb island blocking cars from entering from one direction while allowing exit traffic, two-way bikes, and emergency vehicles.</p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect x="50" y="11" width="20" height="42" rx="3" fill="#ece6d6" stroke="#e2551f" stroke-width="2"/><rect x="44" width="32" height="9" fill="#009e73"/><rect x="44" y="55" width="32" height="9" fill="#009e73"/><circle cx="60" cy="24" r="3.5" fill="#e2551f"/><circle cx="60" cy="40" r="3.5" fill="#e2551f"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Full traffic diverter</div>
            <p class="text-[13px] text-[var(--muted-foreground)] leading-relaxed">Bikes and pedestrians roll straight through curb gaps while through cars turn back (with collapsible posts for fire trucks).</p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect y="42" width="120" height="22" fill="#009e73"/><rect y="37" width="120" height="5" fill="#eef0ea"/><path d="M0 53h120" stroke="#fff" stroke-width="1.5" stroke-dasharray="8 7"/><path d="M0 18h120" stroke="#fff" stroke-width="2"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Short protected lane</div>
            <p class="text-[13px] text-[var(--muted-foreground)] leading-relaxed">Physical separation on short high-volume stretches (like Grover or Del Curto) without diverting cars onto side streets.</p>
          </div>
        </div>
      </details>
"""


def build_neighborhood_bikeways() -> None:
    backdrop, project, extract_local_grid = extract_austin_backdrop()
    gj = json.loads((RESEARCH / "greenways/routes.geojson").read_text(encoding="utf-8"))
    dropped = json.loads((RESEARCH / "greenways/dropped_routes.geojson").read_text(encoding="utf-8"))
    route_parts = json.loads((RESEARCH / "greenways/route_parts.geojson").read_text(encoding="utf-8"))

    one_rank = {}
    with (RESEARCH / "one_list.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["kind"] == "quiet street":
                one_rank[r["name"]] = (int(r["rank"]), float(r["running_cost_musd"]), int(r["in_first_20M_tests"]))

    detail_key = {
        "South 5th": "south5th",
        "Tisdale to Grover": "grover",
        "Bluebonnet and Clawson": "clawson",
        "Live Oak and Wilson": "wilson",
        "Woodhue": "woodhue",
        "Merriwood and Lunar": "lunar",
    }

    routes = []
    raw_by_key = {}
    proj_by_key = {}
    for place, feat in enumerate([*gj["features"], *dropped["features"]], 1):
        listed = place <= len(gj["features"])
        p = feat["properties"]
        g = feat["geometry"]
        raw_lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        proj_lines = []
        for ln in raw_lines:
            flat = []
            for lon, lat in ln:
                flat.extend(project(lon, lat))
            proj_lines.append(flat)
        dk = detail_key.get(p["name"], "")
        if dk:
            raw_by_key[dk] = raw_lines[0]
            proj_by_key[dk] = proj_lines
        rk, cum, t20 = one_rank.get(p["name"], (None, None, 0))
        routes.append(
            {
                "order": place if listed else None,                # numbered by place on the page
                "name": p["name"],
                "limits": p["limits"],
                "hoods": p["neighborhoods"],
                "mi": round(float(p["miles"]), 2),
                "miWork": round(float(p["miles_to_build"]), 2),
                "cost": round(float(p["cost_musd"]), 2),
                "comm": int(p["more_easy_commuters"]),
                "already": int(p["already_there_pct"]),
                "busiest": p["busiest_quiet_street_cars"],
                "count": p["highest_city_or_state_count"],
                "crossings": p["crossings"],
                "diverters": int(p["car_blocks"]),
                "toBuild": clean_term(p["to_build"]),
                "catch": clean_term(p["catch"]),
                "spendRank": rk,
                "spendCum": cum,
                "t20": t20,
                "detail": dk,
                "href": "south-5th/" if dk == "south5th" else f"bikeways/{slug(p['name'])}.html",
                "lines": proj_lines,
            }
        )

    off_list = [r for r in routes if r["order"] is None]
    routes = [r for r in routes if r["order"]]

    def pin(pid: str, name: str, kind: str, lon: float, lat: float, opts: list[int], detail: str) -> dict:
        x, y = project(lon, lat)
        return {"id": pid, "name": name, "kind": kind, "x": x, "y": y, "opts": opts, "detail": detail}

    def lbl(text: str, lon: float, lat: float) -> list:
        x, y = project(lon, lat)
        return [text, x, y]

    corridor_maps = {
        "grover": {
            "grid": extract_local_grid(proj_by_key["grover"], pad=54),
            "segs": _split_route_zones(
                raw_by_key["grover"],
                project,
                lambda lo, la: "south" if la <= 30.3320 else ("mid" if la <= 30.3420 else "north"),
            ),
            "labels": [
                lbl("US 183", -97.7175, 30.3618),
                lbl("W Anderson Ln", -97.7285, 30.3522),
                lbl("Tisdale Dr", -97.7152, 30.3445),
                lbl("Romeria Dr", -97.7210, 30.3332),
                lbl("Grover Ave", -97.7375, 30.3322),
                lbl("North Loop Blvd", -97.7425, 30.3222),
                lbl("N Lamar Blvd", -97.7220, 30.3248),
            ],
            "pins": [
                pin("g-and", "Tisdale & W Anderson Ln", "beacon", -97.71929, 30.35066, [1, 2, 3],
                    "Proposed Pedestrian Hybrid Beacon ($575k) to help riders cross busy 5-lane W Anderson Lane safely."),
                pin("g-rom-lane", "Grover & Romeria Dr (Lane north end)", "lane", -97.72750, 30.33196, [2],
                    "Recommended two-way protected bike lane begins here and runs 0.7 mi south to North Loop, avoiding any traffic diverters."),
                pin("g-rom-div", "Grover & Romeria Dr (Half closure)", "half", -97.72750, 30.33196, [3],
                    "Alternative diverter plan: half closure limits southbound cut-through traffic into Grover without removing curb parking."),
                pin("g-hou", "Grover & Houston St (Full diverter)", "full", -97.73264, 30.32546, [3],
                    "Alternative diverter plan: full traffic diverter blocks through cars while bikes pass freely (shifts +1,880 cars/day to North Loop)."),
                pin("g-nloop", "Grover & North Loop (Built Feb 2026)", "built", -97.73400, 30.32329, [0, 1, 2, 3],
                    "Connects directly into Austin's newly completed two-way protected bike lane on Grover (North Loop to 49th St)."),
            ],
        },
        "clawson": {
            "grid": extract_local_grid(proj_by_key["clawson"], pad=54),
            "segs": _split_route_zones(
                raw_by_key["clawson"],
                project,
                lambda lo, la: "north" if la > 30.2451 else ("delcurto" if la >= 30.2425 else "south"),
            ),
            "labels": [
                lbl("S Lamar Blvd", -97.7685, 30.2535),
                lbl("Bluebonnet Ln", -97.7695, 30.2465),
                lbl("Del Curto Rd", -97.7848, 30.2438),
                lbl("Clawson Rd", -97.7845, 30.2360),
                lbl("Ben White / US 290", -97.7875, 30.2286),
                lbl("St. Elmo Rd", -97.7715, 30.2238),
            ],
            "pins": [
                pin("c-dc-n", "Del Curto & Bluebonnet Ln", "lane", -97.77620, 30.24504, [2],
                    "North end of the short two-way protected bike lane on Del Curto (Bluebonnet to Cinnamon Path). Tight 28-ft width for ~400 ft."),
                pin("c-dc-half", "Del Curto & Bluebonnet (Half closure)", "half", -97.77620, 30.24504, [4],
                    "No-lane alternative: half closure stops cut-through drivers on Del Curto without removing parking, shifting +800 cars/day to Thornton."),
                pin("c-dc-s", "Del Curto & Cinnamon Path", "lane", -97.77777, 30.24260, [2],
                    "South end of the Del Curto protected lane; route continues south on shared residential blocks."),
                pin("c-val", "Clawson & Valleyridge Dr", "half", -97.77806, 30.23734, [2, 4],
                    "Recommended half closure: blocks northbound cut-through entry into Clawson while keeping full two-way neighborhood access."),
                pin("c-bw", "Banister & Ben White Blvd", "built", -97.77966, 30.22741, [0, 1, 2, 3, 4],
                    "Planned Banister protected bike lanes carry riders safely beneath US 290 / Ben White."),
                pin("c-stelmo", "Mount Vernon & St. Elmo Cir", "half", -97.77790, 30.22331, [2, 4],
                    "Recommended half closure: blocks northbound entry into Mount Vernon; connects to the 1,300-ft missing path along St. Elmo & Vinson."),
            ],
        },
        "wilson": {
            "grid": extract_local_grid(proj_by_key["wilson"], pad=54),
            "segs": _split_route_zones(
                raw_by_key["wilson"],
                project,
                lambda lo, la: "south" if la < 30.2432 else ("west" if lo < -97.7572 else "mid"),
            ),
            "labels": [
                lbl("South 5th St", -97.7637, 30.2478),
                lbl("W Mary St", -97.7605, 30.2487),
                lbl("S 1st St", -97.7583, 30.2422),
                lbl("W Live Oak St", -97.7600, 30.2462),
                lbl("W Oltorf St", -97.7618, 30.2421),
                lbl("Wilson St", -97.7585, 30.2370),
                lbl("S Congress Ave", -97.7530, 30.2395),
            ],
            "pins": [
                pin("w-lo-h", "W Live Oak & Wilson St", "half", -97.75548, 30.24328, [2],
                    "Recommended half closure: blocks westbound entry into W Live Oak toward South 1st. Cuts the busiest block to about 780 cars/day."),
                pin("w-lo-f", "W Live Oak & Wilson (Full diverter)", "full", -97.75548, 30.24328, [3],
                    "Full diverter alternative: stops through cars at Wilson while bikes pass cleanly through curb gaps."),
                pin("w-oltorf", "W Oltorf & Wilson St", "beacon", -97.75694, 30.24085, [1, 2, 3],
                    "Proposed crossing beacon across W Oltorf St ($575k). The City previously declined a full signal here."),
            ],
        },
        "woodhue": {
            "grid": extract_local_grid(proj_by_key["woodhue"], pad=46),
            "segs": _split_route_zones(
                raw_by_key["woodhue"],
                project,
                lambda lo, la: "main",
            ),
            "labels": [
                lbl("Speer Ln", -97.7955, 30.2054),
                lbl("Armadillo Rd", -97.7946, 30.2028),
                lbl("W William Cannon Dr", -97.8032, 30.2016),
                lbl("Emerald Forest Dr", -97.7938, 30.1992),
                lbl("Matthews Ln", -97.8022, 30.1972),
            ],
            "pins": [
                pin("wd-arm", "Woodhue & Armadillo Rd", "half", -97.79738, 30.20261, [3],
                    "Second half closure option: cuts Woodhue down to 1,230 cars/day peak, but sends +1,340 cars/day to Emerald Forest."),
                pin("wd-wc", "Woodhue & W William Cannon Dr", "beacon", -97.79878, 30.20042, [0, 1, 2, 3, 4],
                    "Existing signalized crossing at W William Cannon Dr connecting north and south halves of Woodhue."),
                pin("wd-ik", "Woodhue & Ivory Key Ct", "half", -97.80121, 30.19870, [2, 3],
                    "Recommended half closure ($0.2M total): blocks entry toward William Cannon, bringing busiest block to 1,980 cars/day."),
                pin("wd-lane", "40-ft street cross-section", "lane", -97.79990, 30.19950, [4],
                    "Alternative $0.5M standalone two-way protected bike lane: fits in Woodhue's 40-ft width with zero traffic diversion."),
            ],
        },
        "lunar": {
            "grid": extract_local_grid(proj_by_key["lunar"], pad=52),
            "segs": _split_route_zones(
                raw_by_key["lunar"],
                project,
                lambda lo, la: "north" if la > 30.1945 else "south",
            ),
            "labels": [
                lbl("S Congress Ave", -97.7728, 30.2025),
                lbl("Merriwood Dr", -97.7782, 30.1992),
                lbl("W William Cannon Dr", -97.7885, 30.1956),
                lbl("Lunar Dr", -97.7882, 30.1905),
                lbl("W Dittmar Rd", -97.7848, 30.1822),
            ],
            "pins": [
                pin("l-wc", "Lunar & W William Cannon Dr", "beacon", -97.78329, 30.19449, [0, 1, 2, 3, 4],
                    "Arterial crossing at William Cannon. Everything north of here (Merriwood & Sunstrip) is already calm enough to share today."),
                pin("l-cv", "Lunar & Cloudview Dr (Full diverter)", "full", -97.78476, 30.19116, [3],
                    "Full diverter alternative: drops Lunar peak to 1,220 cars/day at the same $0.4M cost, but blocks end-to-end driving on Lunar."),
                pin("l-ww", "Lunar & Wishing Well Dr", "half", -97.78519, 30.19050, [2],
                    "Recommended half closure: blocks northbound cut-through toward William Cannon (peak 1,620 cars/day). Add only if post-cushion counts stay >2,000."),
                pin("l-lane", "Protected bike lane on Lunar Dr", "lane", -97.78580, 30.18750, [4],
                    "Protected lane alternative ($0.8M): physical separation south of William Cannon with zero traffic diverters (trades curb parking)."),
            ],
        },
    }

    calming_plans = [
        {
            "key": "south5th",
            "short": "South 5th",
            "name": "South 5th Street",
            "badge": "Full simulator",
            "limits": "Barton Springs Rd to Banister Ln",
            "hoods": "Bouldin Creek, Dawson, Galindo",
            "miles": 2.7,
            "over2015": [1.8, 0.35, 0.0],
            "over2023": [1.1, 0.08, 0.0],
            "overLabels": ["Today", "3 half closures (starter)", "7 half closures (full)"],
            "headline": "Seven half closures bring the entire 2.7-mile route under NACTO limits—or start with three",
            "summary": "Austin's #1 Neighborhood Bikeway candidate. Carrying ~3,800 cars/day in 2015 on a 28-foot street, South 5th is too narrow for protected bike lanes and too busy for speed cushions alone.",
            "defaultOpt": 2,
            "options": [],
            "closures": [],
            "know": [],
        },
        {
            "key": "grover",
            "short": "Tisdale to Grover",
            "name": "Tisdale to Grover",
            "badge": "3.1 mi · 0 diverters",
            "limits": "US 183 to North Loop / N Lamar",
            "hoods": "Wooten, Crestview, Brentwood",
            "miles": 3.1,
            "over2015": [1.1, 0.5, 0.0],
            "over2023": [0.05, 0.0, 0.0],
            "overLabels": ["Today", "Speed cushions only", "Cushions + short lane"],
            "headline": "Speed cushions north of Romeria, plus a short protected lane on Grover—no traffic diverters needed",
            "summary": "Runs 3.1 miles from US 183 to North Lamar through Wooten, Crestview, and Brentwood. Cut-through cars pile onto the southern blocks of Grover near North Lamar; extending Austin's newly built Grover protected lane north to Romeria solves the busy stretch without diverting a single turn.",
            "defaultOpt": 2,
            "options": [
                {"btn": "Today", "name": "Today (baseline)", "avg": "1,890", "avgN": 1890, "max": "4,810", "maxN": 4810, "over15": "1.1 mi", "over23": "0.05 mi", "gain": "None", "drive": "0 s", "cost": "—", "pick": False, "zones": {"south": "high", "mid": "med", "north": "calm"}, "desc": "Busy on the southern blocks where drivers cut over to North Lamar."},
                {"btn": "Cushions only", "name": "Speed cushions + Anderson beacon", "avg": "1,380", "avgN": 1380, "max": "3,370", "maxN": 3370, "over15": "0.5 mi", "over23": "0 mi", "gain": "North Loop +1,060", "drive": "10 s max", "cost": "$1.3M", "pick": False, "zones": {"south": "high", "mid": "calm", "north": "calm"}, "desc": "Cushions, 20 mph signs, and a crossing beacon at W Anderson & Tisdale. Enough on its own if 2023 traffic estimates hold."},
                {"btn": "Cushions + short lane", "name": "Recommended: Cushions + short protected lane", "avg": "1,130", "avgN": 1130, "max": "1,890", "maxN": 1890, "over15": "0 mi", "over23": "0 mi", "gain": "Gault +370", "drive": "9 s max", "cost": "$1.6M", "pick": True, "zones": {"south": "lane", "mid": "calm", "north": "calm"}, "desc": "Extends Austin's Feb 2026 Grover two-way protected lane north to Romeria. Meets NACTO limits everywhere with zero traffic diverters."},
                {"btn": "Full diverters", "name": "Two full diverters + one half closure", "avg": "950", "avgN": 950, "max": "1,830", "maxN": 1830, "over15": "0 mi", "over23": "0 mi", "gain": "North Loop +1,880, Woodrow +1,260", "drive": "46 s max", "cost": "$1.5M", "pick": False, "zones": {"south": "calm", "mid": "calm", "north": "calm"}, "desc": "Hits the same car limit without removing parking on Grover, but pushes heavier spillover onto North Loop and Woodrow."},
            ],
            "closures": [
                "No traffic diverters needed under the recommended plan — extending the Grover protected lane 0.7 miles to Romeria handles the busy southern stretch.",
                "Includes a $575k Pedestrian Hybrid Beacon at W Anderson Ln & Tisdale Dr.",
            ],
            "know": [
                "Austin finished a two-way protected lane on Grover (North Loop to 49th St) in Feb 2026; extending it to Romeria removes on-street parking on at least one side for 0.7 miles.",
                "If fresh 1-week counts confirm 2023 TxDOT estimates (only 0.05 mi over 2,000 today), speed cushions alone clear the entire corridor.",
            ],
        },
        {
            "key": "clawson",
            "short": "Bluebonnet & Clawson",
            "name": "Bluebonnet & Clawson",
            "badge": "4.3 mi · 2 half closures",
            "limits": "Collier St to Stassney Ln",
            "hoods": "Zilker, South Lamar, South Manchaca",
            "miles": 4.3,
            "over2015": [1.5, 0.7, 0.1],
            "over2023": [0.6, 0.2, 0.0],
            "overLabels": ["Today", "Speed cushions only", "Lane + 2 half closures"],
            "headline": "Half of this South Austin spine is already built; a short Del Curto lane and two half closures finish it to Stassney",
            "summary": "Runs 4.3 miles from Collier St to Stassney Ln through Zilker, South Lamar, and South Manchaca. Over half the corridor already has protected lanes or paths; the remaining work is calming shared blocks on Del Curto, Clawson, and Casey plus closing a 1,300-foot path gap along St. Elmo and Vinson.",
            "defaultOpt": 2,
            "options": [
                {"btn": "Today", "name": "Today (baseline)", "avg": "2,600", "avgN": 2600, "max": "5,500", "maxN": 5500, "over15": "1.5 mi", "over23": "0.6 mi", "gain": "None", "drive": "0 s", "cost": "—", "pick": False, "zones": {"north": "calm", "delcurto": "high", "south": "high"}, "desc": "Del Curto and Casey carry 2,100–3,200+ cars/day in 2015 counts."},
                {"btn": "Cushions only", "name": "Speed cushions + Banister lane + St. Elmo path", "avg": "1,870", "avgN": 1870, "max": "2,970", "maxN": 2970, "over15": "0.7 mi", "over23": "0.2 mi", "gain": "None > 100", "drive": "3 s max", "cost": "$1.6M", "pick": False, "zones": {"north": "calm", "delcurto": "high", "south": "med"}, "desc": "Adds cushions, planned Banister lanes, and the missing St. Elmo/Vinson path, but leaves 0.7 mi above 2,000 in 2015 counts."},
                {"btn": "Del Curto lane + 2 closures", "name": "Recommended: Del Curto lane + 2 half closures", "avg": "1,400", "avgN": 1400, "max": "2,020", "maxN": 2020, "over15": "0.1 mi", "over23": "0 mi", "gain": "Redd +480, Mount Vernon +450", "drive": "26 s max", "cost": "$1.8M", "pick": True, "zones": {"north": "calm", "delcurto": "lane", "south": "calm"}, "desc": "Adds a short two-way protected lane on Del Curto (Bluebonnet to Cinnamon Path) and two half closures at Clawson/Valleyridge and Mount Vernon/St. Elmo Cir."},
                {"btn": "Kinney shift", "name": "Shift route to Kinney, South Oak & Dolphin", "avg": "930", "avgN": 930, "max": "2,900", "maxN": 2900, "over15": "0.3 mi", "over23": "0 mi", "gain": "None", "drive": "2 s max", "cost": "$1.7M", "pick": False, "zones": {"north": "calm", "delcurto": "med", "south": "med"}, "desc": "Avoids diverters and steep hills, but adds turns and 400 feet—cutting modeled bike benefit by 15%–27%."},
                {"btn": "Closures only (no lane)", "name": "Half closures on Del Curto & Mount Vernon", "avg": "1,030", "avgN": 1030, "max": "1,950", "maxN": 1950, "over15": "0 mi", "over23": "0 mi", "gain": "Thornton +800, Waterloo Trail +670", "drive": "41 s max", "cost": "$1.7M", "pick": False, "zones": {"north": "calm", "delcurto": "calm", "south": "calm"}, "desc": "Clears every block without narrowing Del Curto, but pushes heavier spillover onto Thornton and Waterloo Trail."},
            ],
            "closures": [
                "Clawson Rd at Valleyridge Dr (no northbound entry into Clawson)",
                "Mount Vernon Dr at St. Elmo Cir (no northbound entry into Mount Vernon)",
                "Short protected bike lane on Del Curto (Bluebonnet Ln to Cinnamon Path) plus the 1,300-ft St. Elmo/Vinson path.",
            ],
            "know": [
                "Close call on sensitivity tests: under alternative route-choice assumptions, up to 0.9 miles edge back above 2,000 cars/day.",
                "Del Curto narrows to 28 feet for ~400 feet (tight for a two-way lane without removing curb parking); the St. Elmo/Vinson path accounts for ~$1.1M of the $1.8M budget.",
                "Anchors the southern half of a potential 16-mile cross-town Neighborhood Bikeway spine from Crestview to Dittmar.",
            ],
        },
        {
            "key": "wilson",
            "short": "Live Oak & Wilson",
            "name": "Live Oak & Wilson",
            "badge": "1.5 mi · 1 half closure",
            "limits": "South 5th to South Congress",
            "hoods": "Bouldin Creek, Dawson",
            "miles": 1.5,
            "over2015": [0.2, 0.2, 0.0],
            "over2023": [0.0, 0.0, 0.0],
            "overLabels": ["Today", "Speed cushions only", "1 half closure"],
            "headline": "Mostly calm already—one crossing beacon and one half closure handle the remaining pinch points",
            "summary": "Runs 1.5 miles from South 5th to South Congress via West Live Oak and Wilson. South of Live Oak it already carries under 750 cars/day; only the block of Live Oak between South 1st and Wilson tops 2,000 cars/day on 2015 counts.",
            "defaultOpt": 2,
            "options": [
                {"btn": "Today", "name": "Today (baseline)", "avg": "750", "avgN": 750, "max": "2,760", "maxN": 2760, "over15": "0.2 mi", "over23": "0 mi", "gain": "None", "drive": "0 s", "cost": "—", "pick": False, "zones": {"west": "calm", "mid": "high", "south": "calm"}, "desc": "Already calm apart from Live Oak between South 1st and Wilson."},
                {"btn": "Cushions + beacon", "name": "Speed cushions + 1 crossing beacon", "avg": "640", "avgN": 640, "max": "2,280", "maxN": 2280, "over15": "0.2 mi", "over23": "0 mi", "gain": "W Mary +160", "drive": "3 s max", "cost": "$0.9M", "pick": False, "zones": {"west": "calm", "mid": "med", "south": "calm"}, "desc": "Meets NACTO thresholds everywhere under 2023 estimates; strong first step before adding a closure."},
                {"btn": "1 half closure", "name": "Recommended: Cushions + 1 half closure + 1 beacon", "avg": "470", "avgN": 470, "max": "780", "maxN": 780, "over15": "0 mi", "over23": "0 mi", "gain": "W Mary +550, South 5th +120", "drive": "14 s max", "cost": "$1.0M", "pick": True, "zones": {"west": "calm", "mid": "calm", "south": "calm"}, "desc": "No shared block tops 780 cars/day under either count year; stayed under 2,000 in all five route-choice stress tests."},
                {"btn": "1 full diverter", "name": "One full traffic diverter + 1 beacon", "avg": "390", "avgN": 390, "max": "720", "maxN": 720, "over15": "0 mi", "over23": "0 mi", "gain": "W Mary +770, South 5th +170", "drive": "17 s max", "cost": "$1.0M", "pick": False, "zones": {"west": "calm", "mid": "calm", "south": "calm"}, "desc": "Slightly quieter for the same budget, at the cost of blocking through driving on Live Oak."},
            ],
            "closures": [
                "West Live Oak St at Wilson St (no westbound entry into Live Oak)",
                "One crossing beacon: W Oltorf at Wilson St ($0.6M of the $1.0M budget).",
            ],
            "know": [
                "It starts at South 5th, not South Lamar. West Mary is the only street across the railroad between Barton Springs Road and Oltorf, so the City could not turn cars away there. Riders would reach it from South 5th.",
                "The half closure would send about 550 more cars a day to West Mary, on top of about 4,000. West Mary has painted bike lanes only. Protected lanes there are listed as a future City project.",
                "The City turned down a full signal at Oltorf and Wilson. If it refuses a beacon too, a path to the Durwood beacon would cost about $170,000 more.",
                "Because this route and South 5th share adjacent Bouldin Creek side streets, model both together if both move forward.",
            ],
        },
        {
            "key": "woodhue",
            "short": "Woodhue",
            "name": "Woodhue",
            "badge": "0.7 mi · 40 ft wide",
            "limits": "Speer Ln to Matthews Ln across W William Cannon",
            "hoods": "Garrison Park, South Austin",
            "miles": 0.7,
            "over2015": [0.7, 0.3, 0.0],
            "over2023": [0.2, 0.2, 0.0],
            "overLabels": ["Today", "Speed cushions only", "1 half closure"],
            "headline": "Two viable choices on a wide 40-foot street: one half closure ($0.2M) or a standalone protected lane ($0.5M)",
            "summary": "A 0.7-mile north–south connector across William Cannon between Speer Lane and Matthews Lane. Every block carries 2,400–3,200 cars/day in 2015 counts, but Woodhue's generous 40-foot curb-to-curb width lets Austin choose between cheap traffic calming or physical separation that works at any traffic volume.",
            "defaultOpt": 2,
            "options": [
                {"btn": "Today", "name": "Today (baseline)", "avg": "2,880", "avgN": 2880, "max": "3,230", "maxN": 3230, "over15": "0.7 mi", "over23": "0.2 mi", "gain": "None", "drive": "0 s", "cost": "—", "pick": False, "zones": {"main": "high"}, "desc": "No bike lanes; entire 0.7-mile stretch exceeds 2,000 cars/day in 2015 counts."},
                {"btn": "Cushions only", "name": "Speed cushions only", "avg": "1,810", "avgN": 1810, "max": "2,160", "maxN": 2160, "over15": "0.3 mi", "over23": "0.2 mi", "gain": "Emerald Forest +490", "drive": "6 s max", "cost": "$0.15M", "pick": False, "zones": {"main": "med"}, "desc": "Gets within ~160 cars/day of NACTO's limit on the busiest blocks."},
                {"btn": "1 half closure", "name": "Recommended (low cost): Cushions + 1 half closure", "avg": "1,310", "avgN": 1310, "max": "1,980", "maxN": 1980, "over15": "0 mi", "over23": "0 mi", "gain": "Matthews +670, Cooper +460", "drive": "27 s max", "cost": "$0.2M", "pick": True, "zones": {"main": "calm"}, "desc": "Brings every block just under 2,000 cars/day with a single half closure at Ivory Key Court."},
                {"btn": "2 half closures", "name": "Two half closures (Ivory Key & Armadillo)", "avg": "690", "avgN": 690, "max": "1,230", "maxN": 1230, "over15": "0 mi", "over23": "0 mi", "gain": "Emerald Forest +1,340, Matthews +800", "drive": "28 s max", "cost": "$0.3M", "pick": False, "zones": {"main": "calm"}, "desc": "Bigger volume drop, but sends +1,340 cars/day onto Emerald Forest and raises Armadillo from 300 to 840."},
                {"btn": "Protected lane", "name": "Alternative: Standalone two-way protected bike lane", "avg": "Separated", "avgN": 0, "max": "Separated", "maxN": 0, "over15": "0 mi", "over23": "0 mi", "gain": "None", "drive": "0 s", "cost": "$0.5M", "pick": False, "zones": {"main": "lane"}, "desc": "Fits comfortably in Woodhue's 40-foot width (removes parking on one side). Zero traffic diversion and immune to future traffic growth."},
            ],
            "closures": [
                "Woodhue Dr at Ivory Key Ct (no entry toward William Cannon) — or skip closures completely and build a standalone protected bike lane in Woodhue's 40-foot width.",
            ],
            "know": [
                "The single half closure leaves the busiest block only ~20 cars/day under 2,000; if neighbors prefer trading one side of parking rather than a turn restriction, the $0.5M protected lane is the sturdier choice.",
                "Austin's 2023 Bike Plan already lists Woodhue as a candidate Neighborhood Bikeway.",
            ],
        },
        {
            "key": "lunar",
            "short": "Merriwood & Lunar",
            "name": "Merriwood & Lunar",
            "badge": "1.8 mi · 0–1 closure",
            "limits": "South Congress to West Dittmar Rd",
            "hoods": "South Congress, Dittmar",
            "miles": 1.8,
            "over2015": [0.8, 0.1, 0.0],
            "over2023": [0.0, 0.0, 0.0],
            "overLabels": ["Today", "Speed cushions only", "1 half closure"],
            "headline": "Already calm north of William Cannon—speed cushions alone may finish the job",
            "summary": "Runs 1.8 miles from South Congress to West Dittmar via Ainsworth, Merriwood, Sunstrip, and Lunar. Everything north of William Cannon is already quiet enough to share today; only Lunar Drive south of William Cannon tops 2,000 cars/day in 2015 counts (and peaks at 1,750 in 2023 estimates).",
            "defaultOpt": 2,
            "options": [
                {"btn": "Today", "name": "Today (baseline)", "avg": "1,600", "avgN": 1600, "max": "3,180", "maxN": 3180, "over15": "0.8 mi", "over23": "0 mi", "gain": "None", "drive": "0 s", "cost": "—", "pick": False, "zones": {"north": "calm", "south": "high"}, "desc": "Quiet north of William Cannon; Lunar Drive carries 2,100–3,200 cars/day in 2015 counts."},
                {"btn": "Cushions only", "name": "Speed cushions only (great starter step)", "avg": "1,170", "avgN": 1170, "max": "2,290", "maxN": 2290, "over15": "0.1 mi", "over23": "0 mi", "gain": "W Dittmar +280", "drive": "5 s max", "cost": "$0.4M", "pick": False, "zones": {"north": "calm", "south": "med"}, "desc": "Clears 100% of the route under 2023 estimates and leaves just ~500 feet slightly over under 2015 counts."},
                {"btn": "1 half closure", "name": "Recommended: Cushions + 1 half closure on Lunar", "avg": "910", "avgN": 910, "max": "1,620", "maxN": 1620, "over15": "0 mi", "over23": "0 mi", "gain": "W Dittmar +570, Meadow Lea +270", "drive": "12 s max", "cost": "$0.4M", "pick": True, "zones": {"north": "calm", "south": "calm"}, "desc": "Blocks northbound cut-through entry past Wishing Well Dr. One of the sturdier picks across sensitivity tests."},
                {"btn": "Full diverter", "name": "One full traffic diverter on Lunar", "avg": "750", "avgN": 750, "max": "1,220", "maxN": 1220, "over15": "0 mi", "over23": "0 mi", "gain": "W Dittmar +570, Meadow Lea +500", "drive": "30 s max", "cost": "$0.4M", "pick": False, "zones": {"north": "calm", "south": "calm"}, "desc": "Lowest traffic on Lunar for the same cost, but prevents end-to-end driving on Lunar."},
                {"btn": "Protected lane", "name": "Protected lane on Lunar + cushions north", "avg": "860", "avgN": 860, "max": "1,790", "maxN": 1790, "over15": "0 mi", "over23": "0 mi", "gain": "None", "drive": "5 s max", "cost": "$0.8M", "pick": False, "zones": {"north": "calm", "south": "lane"}, "desc": "No traffic diverters and works at any volume, at roughly double the cost and with curb parking removal on Lunar."},
            ],
            "closures": [
                "Lunar Dr at Wishing Well Dr (no northbound entry toward William Cannon) — add only if post-cushion traffic counts stay above 2,000 cars/day.",
            ],
            "know": [
                "Held under 2,000 cars/day in four of five route-choice sensitivity tests.",
                "The City lists painted bike lanes on Merriwood & Lunar as a potential project; NACTO accepts unbuffered paint only up to 3,000 cars/day, close to Lunar's 2015 peak.",
            ],
        },
    ]

    def parts(name: str, what: str) -> list[dict]:
        return [f for f in route_parts["features"] if f["properties"]["name"] == name and f["properties"]["what"] == what]

    def simple_map(r: dict) -> dict:
        """Map for a route we have not modeled block by block: what is new, what is there already, new crossings."""
        segs = []
        for what in ("there", "build"):
            for f in parts(r["name"], what):
                g = f["geometry"]
                for ln in g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]:
                    segs.append({"zone": what, "pts": [v for lon, lat in ln for v in project(lon, lat)]})
        pins = [pin(f"x{i}", name, "beacon", *f["geometry"]["coordinates"], [0], note) for i, (f, (name, note)) in enumerate(zip(parts(r["name"], "crossing"), new_crossings(r), strict=True))]
        return {"grid": extract_local_grid(r["lines"], pad=46), "segs": segs, "labels": [lbl(f["properties"]["text"], *f["geometry"]["coordinates"]) for f in parts(r["name"], "label")], "pins": pins}

    for p in calming_plans:
        p["href"] = next(r["href"] for r in routes + off_list if r["detail"] == p["key"])
    on_list = {r["detail"] for r in routes}
    shown = [p for p in calming_plans if p["key"] in on_list]
    nb_payload = json.dumps(
        {"backdrop": backdrop, "routes": routes, "plans": [{k: p[k] for k in ("key", "name", "miles", "over2015", "over2023", "overLabels", "href")} for p in shown]},
        separators=(",", ":"),
    )
    with (RESEARCH / "one_list.csv").open(encoding="utf-8") as fh:
        paired = sum(float(r["more_easy_commuters"]) for r in csv.DictReader(fh) if float(r["running_cost_musd"]) <= 15)
    rest = shown[1:]                                                # the modeled streets besides South 5th
    fill = {"TOP": f"{routes[0]['comm']:,}", "NEXT": f"{max(r['comm'] for r in routes[1:]):,}", "N": len(routes), "MILES": f"{sum(r['mi'] for r in routes):.1f}", "COST": f"{sum(r['cost'] for r in routes):.1f}",
            "ALONE": f"{round(OTHER_PLANS['bikeways'][40], -2):,}", "PAIRED": f"{round(int(paired), -3):,}", "MODELED": len(shown), "modeled": WORDS[len(shown)].lower(), "PLANS": len(rest), "REST": len(routes) - len(shown),
            "streets": WORDS[len(rest)].lower(), "OVER15": f"{sum(p['over2015'][0] for p in rest):.1f}", "OVER23": f"{sum(p['over2023'][0] for p in rest):.1f}"}
    body = BIKEWAYS_LANDING
    for k, v in fill.items():
        body = body.replace(f"@@{k}@@", str(v))
    assert "@@" not in body
    write_page(
        "neighborhood-bikeways.html", "Austin Bike Gaps: Neighborhood Bikeways",
        f"Map of Austin's {len(routes)} highest-impact Neighborhood Bikeways, led by South 5th Street, with a report and map for each route.",
        body, f"const NB_DATA = {nb_payload};", "landing.js",
    )
    plan_of = {p["key"]: p for p in calming_plans}
    (DOCS / "bikeways").mkdir(exist_ok=True)
    for i, r in enumerate(routes + off_list):
        if r["detail"] == "south5th":
            continue
        plan = plan_of.get(r["detail"])
        route_map = corridor_maps[r["detail"]] if plan else simple_map(r)
        data = json.dumps({"key": r["detail"] or "route", "plan": plan, "map": route_map}, separators=(",", ":"))
        write_page(
            r["href"], f"Austin Bike Gaps: {r['name']} Neighborhood Bikeway",
            f"{r['name']} Neighborhood Bikeway: {r['limits']}. Map, costs and what to build.",
            route_report(r, plan, routes[i - 1], routes[(i + 1) % len(routes)], len(routes)), f"const NB = {data};", "report.js",
        )
    for f in (DOCS / "bikeways").glob("*.html"):                     # a renamed route leaves no old page behind
        if f"bikeways/{f.name}" not in {r["href"] for r in routes + off_list} | {f"bikeways/{old}" for old in MOVED}:
            f.unlink()
    for old, new in MOVED.items():
        (DOCS / "bikeways" / old).write_text(f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="UTF-8" /><title>Moved</title><meta http-equiv="refresh" content="0; url={new}" /></head><body><a href="{new}">This page moved</a></body></html>\n', encoding="utf-8")
    for n, feat in enumerate(gj["features"], 1):
        feat["properties"]["order"] = n
    (DOCS_DATA / "neighborhood_bikeways.geojson").write_text(json.dumps(gj, ensure_ascii=False) + "\n", encoding="utf-8")


def comma(t: str) -> str:
    """2230 -> 2,230 in lists of counts, leaving years in brackets alone."""
    return re.sub(r"(\d{1,3})(\d{3})(?= \(|;|$)", r"\1,\2", t)


def new_crossings(r: dict) -> list[tuple[str, str]]:
    """Name and note for each new crossing on a route, in the order of its points in route_parts.geojson."""
    if r["name"] == "Northwest Hills to Jefferson":
        return [("RM 2222 at Highland Hills Cir", "A 410-foot path along RM 2222 to the signal, instead of a new beacon."), ("Balcones Dr at Parkcrest Dr", "New crossing beacon, about $575,000.")]
    return [(x.strip().split(" $")[0], "New crossing beacon, about $575,000.") for x in r["crossings"].split(";") if x.strip()]


def write_page(path: str, title: str, about: str, body: str, data: str, script: str) -> None:
    up = "../" * path.count("/")
    footer = "\n".join(f'        <a href="{up}{h}" class="hover:text-[var(--foreground)] nav-tr">{t}</a>' for h, t in (
        ("index.html", "Spending Map"), ("evaluation.html", "Bike Plan"), ("map.html", "Gap Map"), ("neighborhood-bikeways.html", "Neighborhood Bikeways"), ("spending-plan.html", "Spending Details")) if h != path)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="{esc(about)}" />
  <title>{esc(title)}</title>
{SHARED_STYLES_AND_THEME}
</head>
<body class="bg-[var(--background)] text-[var(--foreground)] antialiased m-0 p-0">

{make_header("neighborhood-bikeways.html", up)}

{body}
    <footer class="pt-6 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-3 text-sm text-[var(--muted-foreground)]">
      <span>Austin Bike Gaps &middot; Neighborhood Bikeways Analysis (Dec 2026)</span>
      <div class="flex flex-wrap items-center gap-x-5 gap-y-2">
{footer}
      </div>
    </footer>

  </main>

  <script>
{data}
  </script>
  <script src="{up}bikeways/gestures.js"></script>
  <script src="{up}bikeways/{script}"></script>
  <script>document.addEventListener("DOMContentLoaded",function(){{if(window.syncThemeIcon)window.syncThemeIcon();}});</script>
</body>
</html>
"""
    (DOCS / path).write_text(html, encoding="utf-8")
    print(f"[Build] Wrote docs/{path} ({len(html) / 1024:.1f} KB)")


def route_report(r: dict, plan: dict | None, before: dict, after: dict, n: int) -> str:
    """The page of one bikeway: a modeled route with its options, or the plain facts for one we have not modeled yet."""
    def box(name: str, big: str, small: str) -> str:
        return (f'        <div>\n          <div class="text-[13px] font-medium text-[var(--muted-foreground)]">{name}</div>\n'
                f'          <div class="text-2xl font-extrabold tabular-nums mt-0.5">{big}</div>\n          <div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">{small}</div>\n        </div>')
    on = r["order"] is not None                                     # False for a route we took off the list
    first = "" if not on else "in the first $15M" if r["spendCum"] <= 15 else "in the first $40M" if r["spendCum"] <= 40 else "after the first $40M"
    facts = "\n".join([
        box("Length", f"{r['mi']:.1f} mi", f"{r['miWork']:.1f} miles to build".replace("1.0 miles", "1 mile")),
        box("Planning cost", f"${r['cost']:.1f}M", "At the City's planning price"),
        box("New easy commutes", f"+{r['comm']:,}", "If built on its own" if on else "About half are riders who can now use Woodrow"),
        box("Place on the spending list", "None", "Taken off, see above") if not on else
        box("Place on the spending list", f"#{r['spendRank']}", f'{first[0].upper() + first[1:]}. <a href="../index.html#p{r["spendRank"]}" class="text-[var(--link)] underline underline-offset-2">See the map</a>'),
    ])
    facts = f'      <div class="grid grid-cols-2 lg:grid-cols-4 gap-5 pt-5 border-t border-[var(--border)]">\n{facts}\n      </div>\n'
    listing = lambda rows: "\n".join(f"            <li>{esc(x)}</li>" for x in rows)
    section = lambda name, rows: (f'        <div class="space-y-2">\n          <h2 class="text-lg font-bold">{name}</h2>\n          <ul class="list-disc pl-5 space-y-1.5 text-[var(--muted-foreground)] leading-relaxed">\n{listing(rows)}\n          </ul>\n        </div>\n')
    if plan:
        meta = f"{plan['name']} Neighborhood Bikeway &middot; {plan['miles']} miles &middot; {esc(plan['limits'])} ({esc(plan['hoods'])})"
        title, lead = plan["headline"], plan["summary"]
        mid = REPORT_OPTIONS + REPORT_MAP + REPORT_KEY + "      </div>\n\n" + REPORT_COMPARE
        notes = section("Where treatments go", plan["closures"]) + section("Know before building", plan["know"])
        price = '      <p class="text-[15px] text-[var(--muted-foreground)] leading-relaxed max-w-[70ch]">The options above use what Austin recently paid for speed cushions, so they cost less than the City\'s planning price used on the spending list.</p>\n'
        if plan["key"] == "clawson":
            price = price.replace("used on the spending list.</p>", "used on the spending list. The list also stops at St. Elmo, 3.0 miles in. The plan above carries on to Stassney.</p>")
        tail = facts + price + REPORT_KIT
    else:
        meta = f"Neighborhood Bikeway &middot; {r['mi']:.1f} miles &middot; {esc(r['limits'])} ({esc(r['hoods'])})"
        title, lead = r["name"], r["toBuild"]
        there, new = r["already"] >= 1, bool(new_crossings(r))
        key = "".join(x for x in SIMPLE_KEY.splitlines(True) if (there or "calm already" not in x) and (new or "New crossing" not in x))
        mid = facts + REPORT_MAP + key + "      </div>\n\n"
        rows = [f"Estimated cars a day: {comma(r['busiest'])}."] if r["busiest"] else []
        rows += [f"Highest City or state count: {comma(r['count'])}."] if r["count"] else []
        rows += [f"About {r['already']}% of the route already has bike lanes or is calm enough to ride."] if r["already"] else []
        rows += [f"{name}: {note[0].lower() + note[1:]}" for name, note in new_crossings(r)]
        notes = section("Traffic and crossings", rows) + section("Know before building", [r["catch"], f"We have not modeled this street block by block yet. The price allows for about {r['diverters']} traffic diverter{'s' if r['diverters'] != 1 else ''}. {'Where it goes' if r['diverters'] == 1 else 'Where they go'}, and whether speed cushions alone would do, needs a closer look like the one on South 5th."])
        tail = REPORT_KIT
    banner = "" if on else f"""      <div class="border-l-4 pl-4 max-w-[70ch] space-y-1.5" style="border-color:var(--warning)">
        <p class="text-base font-bold">We took this route off the list.</p>
        <p class="text-base leading-relaxed">{esc(r["catch"])} The plan below still works, but the money would do more on <a href="../neighborhood-bikeways.html" class="text-[var(--link)] underline underline-offset-2">the routes we kept</a>.</p>
      </div>
"""
    link = lambda x, text, side: f'<a href="../{x["href"]}" class="inline-flex items-center min-h-[44px] font-semibold text-[var(--link)] hover:underline {side}">{text}</a>'
    return f"""  <div class="bg-[var(--card)] border-b border-[var(--border)]">
    <div class="max-w-5xl mx-auto px-4 sm:px-8 flex flex-wrap items-center gap-x-4 text-[15px]">
      <a href="../neighborhood-bikeways.html" class="inline-flex items-center min-h-[44px] font-semibold text-[var(--link)] hover:underline">&larr; All {n} bikeways</a>
      <span class="text-[var(--muted-foreground)]">{f"Route {r['order']} of {n}" if on else "Not on our list"}</span>
    </div>
  </div>

  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-8 sm:py-10 space-y-10">
    <section class="space-y-8">
      <div class="space-y-2.5 max-w-[70ch]">
        <div class="text-[15px] font-semibold" style="color:var(--success)">{meta}</div>
        <h1 class="text-[1.75rem] sm:text-[2.35rem] font-bold tracking-[-0.025em] leading-[1.1] text-[var(--foreground)]">{esc(title)}</h1>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">{esc(lead)}</p>
      </div>
{banner}
{mid}
      <div class="grid grid-cols-1 md:grid-cols-2 gap-8 pt-6 border-t border-[var(--border)] text-base">
{notes}      </div>

{tail}
    </section>

    <nav aria-label="Other bikeways" class="flex flex-wrap justify-between gap-x-6 text-[15px]">
      {link(before, f"&larr; {esc(before['name'])}", "") if on else ""}
      {link(after, f"{esc(after['name'])} &rarr;", "text-right") if on else ""}
    </nav>

"""


def verify_inline_js(html_path: Path) -> None:
    text = html_path.read_text(encoding="utf-8")
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", text, flags=re.S)
    for i, body in enumerate(scripts):
        proc = subprocess.run(["node", "--check"], input=body, text=True, capture_output=True)
        if proc.returncode != 0:
            raise SystemExit(f"JS syntax error in {html_path} script #{i}:\n{proc.stderr}")


def main() -> None:
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    build_spending_plan()
    build_neighborhood_bikeways()
    verify_inline_js(DOCS / "spending-plan.html")
    pages = [DOCS / "neighborhood-bikeways.html", *sorted((DOCS / "bikeways").glob("*.html"))]
    for page in pages:
        verify_inline_js(page)
    print(f"[Build] Inline JS syntax verified cleanly for {len(pages) + 1} pages.")


if __name__ == "__main__":
    main()
