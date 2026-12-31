#!/usr/bin/env python3
"""Build docs/spending-plan.html and docs/neighborhood-bikeways.html from verified research outputs.

Inputs (tracked in git):
  - research/one_list.csv
  - research/first_40M_list.csv
  - research/greenways/routes.geojson
  - docs/map.html (optional lightweight Austin backdrop: lakes, freeways, arterials, built bikeways, landmarks)
  - docs/data/austin_street_segments_top300.geojson (for exact lon/lat -> Austin grid alignment)

Outputs:
  - docs/spending-plan.html
  - docs/neighborhood-bikeways.html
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


def make_header(active: str) -> str:
    items = [
        ("index.html", "Overview", "Overview"),
        ("evaluation.html", "Bike Plan", "Bike Plan &amp; Gaps"),
        ("map.html", "Map", "Street Map"),
        ("spending-plan.html", "Spending", "Spending Plan"),
        ("neighborhood-bikeways.html", "Bikeways", "Neighborhood Bikeways"),
    ]
    nav_links = []
    for href, short, full in items:
        label = full if short == full else f'<span class="md:hidden">{short}</span><span class="hidden md:inline">{full}</span>'
        if href == active:
            nav_links.append(
                f'        <a href="{href}" aria-current="page" class="text-[var(--foreground)] font-semibold border-b-2 border-[var(--primary)] py-2.5 sm:py-4 -mb-px">{label}</a>'
            )
        else:
            nav_links.append(
                f'        <a href="{href}" class="text-[var(--muted-foreground)] hover:text-[var(--foreground)] font-medium py-2.5 sm:py-4 nav-tr">{label}</a>'
            )
    return (
        '  <!-- Unified Editorial Masthead -->\n'
        '  <header class="sticky top-0 z-20 bg-[var(--background)] border-b border-[var(--border)]">\n'
        '    <div class="max-w-5xl mx-auto px-4 sm:px-8 sm:h-14 flex flex-wrap sm:flex-nowrap items-center justify-between gap-x-4">\n'
        '      <a href="index.html" class="font-bold text-[1.0625rem] tracking-[-0.02em] text-[var(--foreground)] whitespace-nowrap shrink-0 py-3 sm:py-0 order-1">\n'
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
        ("a bikeway", "a Neighborhood Bikeway"),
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


def build_spending_plan() -> None:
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
                    "dist": r["council_district"],
                    "note": clean_term(r["ask_the_city"]),
                    "proj": r["active_city_project"],
                    "tx": round(float(r["txdot_share"] or 0), 2),
                    "ph": r["cost_is_placeholder"] == "True",
                }
            )

    data_json = json.dumps({"one": one_rows, "lane40": lane40_rows}, separators=(",", ":"))
    header = make_header("spending-plan.html")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="Top-priority spending plan for Austin's bike network: 144 protected bike lane gaps and 11 Neighborhood Bikeways ranked together by commuters reached per dollar." />
  <title>Austin Bike Gaps: Top-Priority Spending Plan</title>
{SHARED_STYLES_AND_THEME}
</head>
<body class="bg-[var(--background)] text-[var(--foreground)] antialiased m-0 p-0">

{header}

  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-10 sm:py-14 space-y-14">

    <!-- Opening Lead -->
    <header class="space-y-6">
      <div class="space-y-3 max-w-[68ch]">
        <div class="text-sm font-semibold" style="color:var(--chart-2)">Investment Roadmap &middot; Protected Lanes + Neighborhood Bikeways</div>
        <h1 class="text-[2rem] sm:text-[2.65rem] font-bold tracking-[-0.03em] leading-[1.08] text-[var(--foreground)]">
          Where Austin's next bike dollars go furthest
        </h1>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
          Funding the first <strong class="text-[var(--foreground)]">$15M</strong> of a combined priority list—<strong class="text-[var(--foreground)]">46 protected bike lane gap closures and 3 Neighborhood Bikeways</strong>—gives roughly <strong class="text-[var(--foreground)]">13,000 additional Austin commuters</strong> a comfortable, direct bike route. That outperforms spending <strong class="text-[var(--foreground)]">$38.8M on protected lanes alone</strong> (~10,200 commuters on the same measure).
        </p>
      </div>

      <!-- How This Relates to the Bike Plan & Gaps Analysis -->
      <section aria-label="How this relates to the Bike Plan evaluation" class="bg-[var(--card)] border border-[var(--border)] rounded-md p-5 sm:p-6 space-y-3">
        <div class="text-sm font-semibold text-[var(--foreground)]">How this spending plan builds on the Bike Plan &amp; Gaps analysis</div>
        <div class="grid grid-cols-1 md:grid-cols-3 gap-5 text-sm text-[var(--muted-foreground)] leading-relaxed">
          <div>
            <div class="font-semibold text-[var(--foreground)] mb-1">1. Adds construction costs &amp; linked pairs</div>
            The <a href="evaluation.html" class="text-[var(--link)] hover:underline">Bike Plan &amp; Gaps</a> report scores all 1,219 high-stress segments by need without price tags. Here, we price each stretch and rank projects by <strong class="text-[var(--foreground)]">comfort gained per dollar</strong>—keeping connected stretches together when two links unlock a route as a pair.
          </div>
          <div>
            <div class="font-semibold text-[var(--foreground)] mb-1">2. Uses a construction-only baseline</div>
            Only ~1% of "Active" City design entries list a completion date. Rather than assuming design studies will be built soon, this plan counts <strong class="text-[var(--foreground)]">only finished bikeways and active construction</strong> as already built—so stalled corridors can compete on equal footing.
          </div>
          <div>
            <div class="font-semibold text-[var(--foreground)] mb-1">3. Pairs protected lanes with Neighborhood Bikeways</div>
            Protected lanes close irreplaceable arterial bottlenecks (bridges, short commercial gaps), while <a href="neighborhood-bikeways.html" class="text-[var(--link)] hover:underline">Neighborhood Bikeways</a> open long parallel residential corridors at a fraction of arterial cost. Ranking both together lets each tool work where it fits best.
          </div>
        </div>
      </section>
    </header>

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
          <button type="button" data-tier="5" class="tier-btn px-3 py-1.5 font-medium nav-tr">$5M</button>
          <button type="button" data-tier="10" class="tier-btn px-3 py-1.5 font-medium nav-tr">$10M</button>
          <button type="button" data-tier="15" class="tier-btn px-3 py-1.5 font-medium nav-tr">$15M</button>
          <button type="button" data-tier="25" class="tier-btn px-3 py-1.5 font-medium nav-tr">$25M</button>
          <button type="button" data-tier="40" class="tier-btn px-3 py-1.5 font-medium nav-tr">$40M</button>
          <button type="button" data-tier="68" class="tier-btn px-3 py-1.5 font-medium nav-tr">All $67.8M</button>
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
          <strong>Metric note:</strong> The combined spending plan evaluates <strong>127,703 Austin commutes under 5 miles</strong> on a comfort-weighted scale (accounting for hills, turns, crossings, and traffic; an "easy" route feels &le; 30% longer than the direct street route). The earlier protected-lanes-only $40M list (used in <a href="front-door.html" class="text-[var(--link)] hover:underline">From Your Door</a>) scores <strong>76,913 commutes under 3 miles</strong> on a pass/fail calm-route test (49.6% &rarr; 64.4%, +11,338 commuters). All figures reflect modeled access rather than observed ridership.
        </p>
      </div>
    </section>

    <!-- Where Neighborhood Bikeways Land -->
    <section class="pt-10 border-t border-[var(--border)] space-y-5">
      <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div class="space-y-1.5 max-w-[65ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Where Neighborhood Bikeways land in the combined plan</h2>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            Three Neighborhood Bikeways—<strong class="text-[var(--foreground)]">East 5th</strong> (#19), <strong class="text-[var(--foreground)]">South 5th</strong> (#25), and <strong class="text-[var(--foreground)]">Bluebonnet &amp; Clawson</strong> (#26)—earn spots in the first $10M alongside Austin's highest-return arterial gap closures.
          </p>
        </div>
        <a href="neighborhood-bikeways.html" class="text-sm font-semibold text-[var(--link)] hover:underline shrink-0">Explore all 11 Neighborhood Bikeways &rarr;</a>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-sm border-collapse">
          <thead>
            <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)]">
              <th class="py-2.5 pr-3 font-medium">Rank</th>
              <th class="py-2.5 px-3 font-medium">Neighborhood Bikeway</th>
              <th class="py-2.5 px-3 text-right font-medium">Length</th>
              <th class="py-2.5 px-3 text-right font-medium">Est. cost</th>
              <th class="py-2.5 px-3 text-right font-medium">Cumulative spend</th>
              <th class="py-2.5 px-3 text-right font-medium">New commuters</th>
              <th class="py-2.5 px-3 text-right font-medium">In top $20M (6 tests)</th>
              <th class="py-2.5 pl-3 text-right font-medium">Deep dive</th>
            </tr>
          </thead>
          <tbody id="nbLandBody" class="divide-y divide-[var(--border)] tabular-nums"></tbody>
        </table>
      </div>
      <p class="text-xs text-[var(--muted-foreground)] leading-relaxed">
        South 5th appears in the first $20M in 5 of 6 sensitivity tests; it drops to ~$22M only in the scenario that removes traffic diverters. Across all 155 projects, 44 projects totaling $10.1M appear in the first $20M under every sensitivity test (rank correlation 0.91&ndash;0.97).
      </p>
    </section>

    <!-- Full Searchable Project List -->
    <section id="project-list" class="pt-10 border-t border-[var(--border)] space-y-5 scroll-mt-20">
      <div class="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div class="space-y-1.5 max-w-[62ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Full ranked project list</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            Filter by budget cap, facility type, or Council District. Switch tabs to inspect the protected-lanes-only $40M package featured in <a href="front-door.html" class="text-[var(--link)] hover:underline">From Your Door</a>.
          </p>
        </div>
        <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-xs sm:text-sm shrink-0 self-start" role="group" aria-label="List mode">
          <button type="button" data-list="one" class="list-btn px-3 py-1.5 font-medium nav-tr">Combined plan (155)</button>
          <button type="button" data-list="lane40" class="list-btn px-3 py-1.5 font-medium nav-tr">Protected lanes $40M (144)</button>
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
          <option value="lane">Protected lanes</option>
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
        <table class="w-full text-sm border-collapse">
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
                <th class="py-2 px-3 text-right font-medium">Additional spend</th>
                <th class="py-2 px-3 text-right font-medium">Easy trips inside area</th>
                <th class="py-2 px-3 text-right font-medium">+Commuters (area plan)</th>
                <th class="py-2 pl-3 text-right font-medium">Same $ down citywide list</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--border)] tabular-nums">
              <tr><td class="py-2 pr-3 font-medium">Downtown &amp; UT</td><td class="py-2 px-3 text-right">$9.8M</td><td class="py-2 px-3 text-right">33% &rarr; <strong>69%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+7,800</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+2,600</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Central East</td><td class="py-2 px-3 text-right">$12.8M</td><td class="py-2 px-3 text-right">43% &rarr; <strong>80%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+6,500</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,400</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Inner South</td><td class="py-2 px-3 text-right">$12.3M</td><td class="py-2 px-3 text-right">33% &rarr; <strong>59%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+4,600</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,400</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Hyde Park to Mueller</td><td class="py-2 px-3 text-right">$10.2M</td><td class="py-2 px-3 text-right">43% &rarr; <strong>64%</strong></td><td class="py-2 px-3 text-right font-bold" style="color:var(--success)">+3,500</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+2,700</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Crestview</td><td class="py-2 px-3 text-right">$11.1M</td><td class="py-2 px-3 text-right">51% &rarr; <strong>82%</strong></td><td class="py-2 px-3 text-right">+2,000</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+2,800</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Riverside &amp; Montopolis</td><td class="py-2 px-3 text-right">$17.4M</td><td class="py-2 px-3 text-right">28% &rarr; <strong>75%</strong></td><td class="py-2 px-3 text-right">+1,400</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,800</td></tr>
              <tr><td class="py-2 pr-3 font-medium">South Austin</td><td class="py-2 px-3 text-right">$12.1M</td><td class="py-2 px-3 text-right">15% &rarr; <strong>51%</strong></td><td class="py-2 px-3 text-right">+1,300</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,300</td></tr>
              <tr><td class="py-2 pr-3 font-medium">Rundberg / Govalle / Northwest</td><td class="py-2 px-3 text-right">$12&ndash;$14M</td><td class="py-2 px-3 text-right">27&ndash;63% &rarr; <strong>72&ndash;87%</strong></td><td class="py-2 px-3 text-right">+700&ndash;800</td><td class="py-2 pl-3 text-right text-[var(--muted-foreground)]">+3,400&ndash;3,600</td></tr>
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
            City paving schedules for FY 2025&ndash;2027 overlap roughly <strong class="text-[var(--foreground)]">30 miles</strong> of high-stress Bike Plan streets—including listed sections of East Oltorf, West 12th (Colorado to North Lamar), Meadow Lake, Ridgeline, and Tisdale to Grover. Coordinating striping with resurfacing dramatically cuts standalone installation costs.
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

    <!-- Honest Caveats & Sensitivity -->
    <section class="pt-10 border-t border-[var(--border)] space-y-4">
      <h2 class="text-[1.25rem] font-bold tracking-[-0.02em]">Limitations &amp; sensitivity checks</h2>
      <div class="grid grid-cols-1 md:grid-cols-2 gap-6 text-sm text-[var(--muted-foreground)] leading-relaxed">
        <ul class="list-disc pl-5 space-y-2">
          <li><strong class="text-[var(--foreground)]">Planning-level costs:</strong> Budgets use typical Austin per-mile unit costs rather than block-level engineering bids. Re-running the $40M list with high-end costs across every project still retains <strong>75%</strong> of the access gain; banning all road diets (building off-street paths instead) retains <strong>64%</strong>.</li>
          <li><strong class="text-[var(--foreground)]">Desktop verification only:</strong> Every top-ranked segment and all 24 newly added gaps were checked against City bikeway maps and project records, but none has been inspected on the ground yet.</li>
        </ul>
        <ul class="list-disc pl-5 space-y-2">
          <li><strong class="text-[var(--foreground)]">Exclusions:</strong> Private Domain streets (Kramer Ln, Esperanza Crossing) and ~15 miles slated for Project Connect light rail or I-35 reconstruction are omitted so near-term bike dollars are not torn up.</li>
          <li><strong class="text-[var(--foreground)]">Geographic balance:</strong> Purely maximizing citywide access per dollar allocates more funding to high-density central and northwest corridors (~$1M in District 1 vs. $6M+ in Districts 6 and 7 on the $40M lane list); bond packages typically add district equity floors.</li>
        </ul>
      </div>
    </section>

    <footer class="pt-6 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-3 text-sm text-[var(--muted-foreground)]">
      <span>Austin Bike Gaps &middot; Top-Priority Spending Plan (Dec 2026)</span>
      <div class="flex flex-wrap items-center gap-5">
        <a href="index.html" class="hover:text-[var(--foreground)] nav-tr">Overview</a>
        <a href="evaluation.html" class="hover:text-[var(--foreground)] nav-tr">Bike Plan &amp; Gaps</a>
        <a href="map.html" class="hover:text-[var(--foreground)] nav-tr">Street Map</a>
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

    const TIERS = {{
      5:  {{ label: "$5M",  projs: 22, lanes: 21, nb: 1, mi: 9,  comm: 8082,  share: "31%", nbNames: ["East 5th (#19)"] }},
      10: {{ label: "$10M", projs: 32, lanes: 29, nb: 3, mi: 17, comm: 10468, share: "33%", nbNames: ["East 5th (#19)", "South 5th (#25)", "Bluebonnet & Clawson (#26)"] }},
      15: {{ label: "$15M (Recommended Phase 1)", projs: 49, lanes: 46, nb: 3, mi: 25, comm: 13010, share: "35%", nbNames: ["East 5th (#19)", "South 5th (#25)", "Bluebonnet & Clawson (#26)"] }},
      25: {{ label: "$25M", projs: 75, lanes: 70, nb: 5, mi: 35, comm: 15919, share: "38%", nbNames: ["East 5th", "South 5th", "Bluebonnet & Clawson", "East 2nd (#69)", "Woodhue (#74)"] }},
      40: {{ label: "$40M", projs: 98, lanes: 90, nb: 8, mi: 58, comm: 18440, share: "40%", nbNames: ["East 5th", "South 5th", "Bluebonnet & Clawson", "East 2nd", "Woodhue", "NW Hills to Jefferson (#90)", "Medical Pkwy to Woodrow (#92)", "Wilson (#95)"] }},
      68: {{ label: "All $67.8M", projs: 155, lanes: 144, nb: 11, mi: 93, comm: 20478, share: "41%", nbNames: ["All 11 Neighborhood Bikeways included"] }},
    }};

    const COMPARE = {{
      15: [
        {{ label: "Combined Priority Plan (Protected Lanes + Neighborhood Bikeways)", val: 13000, color: "var(--chart-2)", note: "46 protected-lane gaps + 3 Neighborhood Bikeways" }},
        {{ label: "Both earlier lists simply merged", val: 10800, color: "var(--chart-1)", note: "Without the 24 newly identified short gaps" }},
        {{ label: "Protected-lane $40M list alone", val: 6000, color: "var(--chart-3)", note: "First $15M in its own order" }},
        {{ label: "Neighborhood Bikeways alone", val: 4500, color: "var(--chart-5)", note: "Strongest when paired with arterial gap closures" }},
      ],
      40: [
        {{ label: "Combined Priority Plan (Protected Lanes + Neighborhood Bikeways)", val: 18400, color: "var(--chart-2)", note: "90 protected-lane gaps + 8 Neighborhood Bikeways" }},
        {{ label: "Both earlier lists simply merged", val: 14400, color: "var(--chart-1)", note: "Without the 24 newly identified short gaps" }},
        {{ label: "Protected-lane $40M list alone ($38.8M)", val: 10200, color: "var(--chart-3)", note: "Beats random segments by ~18x, but trails the mixed plan" }},
        {{ label: "All 11 Neighborhood Bikeways ($15.6M max)", val: 4600, color: "var(--chart-5)", note: "All 11 corridors complete at $15.6M" }},
      ],
    }};

    const NB_LINK = {{
      "South 5th": {{ href: "south-5th/", text: "South 5th model &rarr;" }},
      "Tisdale to Grover": {{ href: "neighborhood-bikeways.html#calming-explorer", text: "Calming plan &rarr;" }},
      "Bluebonnet and Clawson": {{ href: "neighborhood-bikeways.html#calming-explorer", text: "Calming plan &rarr;" }},
      "Wilson": {{ href: "neighborhood-bikeways.html#calming-explorer", text: "Calming plan &rarr;" }},
      "Woodhue": {{ href: "neighborhood-bikeways.html#calming-explorer", text: "Calming plan &rarr;" }},
      "Merriwood and Lunar": {{ href: "neighborhood-bikeways.html#calming-explorer", text: "Calming plan &rarr;" }},
    }};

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
            <td class="py-2.5 px-3 font-semibold text-[var(--foreground)]">${{esc(r.name)}}</td>
            <td class="py-2.5 px-3 text-right">${{r.mi.toFixed(2)}} mi</td>
            <td class="py-2.5 px-3 text-right">${{fmtM(r.cost)}}</td>
            <td class="py-2.5 px-3 text-right">${{fmtM(r.cum)}}</td>
            <td class="py-2.5 px-3 text-right font-semibold" style="color:var(--success)">+${{r.comm.toLocaleString()}}</td>
            <td class="py-2.5 px-3 text-right">${{r.t20}} / 6</td>
            <td class="py-2.5 pl-3 text-right whitespace-nowrap"><a href="${{lk.href}}" class="text-[var(--link)] hover:underline font-medium">${{lk.text}}</a></td>
          </tr>`;
      }}).join("");
    }}

    function renderTable() {{
      styleGroup(".list-btn", activeList, "list");
      const isOne = activeList === "one";
      const typeSel = document.getElementById("typeFilter");
      typeSel.disabled = !isOne;
      typeSel.classList.toggle("opacity-50", !isOne);
      document.getElementById("thComm").textContent = isOne ? "+Commuters" : "Status";

      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const cap = parseFloat(document.getElementById("capFilter").value);
      const tf = isOne ? typeSel.value : "all";
      const df = document.getElementById("distFilter").value;

      const src = isOne ? SPEND_DATA.one : SPEND_DATA.lane40;
      const filtered = src.filter((r) => {{
        if (r.cum > cap + 0.01) return false;
        if (tf === "nb" && !r.nb) return false;
        if (tf === "lane" && r.nb) return false;
        if (df !== "all") {{
          const parts = String(r.dist || "").split("/");
          if (!parts.includes(df)) return false;
        }}
        if (q) {{
          const hay = `${{r.name}} ${{r.from}} ${{r.to}} ${{r.work}} ${{r.note}} ${{r.proj}}`.toLowerCase();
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
        const badge = r.nb
          ? `<span class="inline-block px-2 py-0.5 rounded text-xs font-semibold whitespace-nowrap" style="background:var(--accent);color:var(--primary)">Neighborhood Bikeway</span>`
          : `<span class="inline-block px-2 py-0.5 rounded text-xs font-medium bg-[var(--card)] border border-[var(--border)] text-[var(--muted-foreground)] whitespace-nowrap">Protected lane</span>`;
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
              <div class="font-semibold text-[var(--foreground)]">${{esc(r.name)}}</div>
              <div class="text-xs text-[var(--muted-foreground)]">${{esc(r.from)}} &rarr; ${{esc(r.to)}}</div>
            </td>
            <td class="py-2.5 px-2">${{badge}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{r.mi.toFixed(2)}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{fmtM(r.cost)}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap font-medium">${{fmtM(r.cum)}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{col7}}</td>
            <td class="py-2.5 px-2 tabular-nums whitespace-nowrap text-xs text-[var(--muted-foreground)]">${{r.dist ? "D" + esc(r.dist) : "&mdash;"}}</td>
            <td class="py-2.5 pl-2 pr-2 text-xs text-[var(--muted-foreground)] max-w-[300px]">
              <div class="text-[var(--foreground)] font-medium">${{esc(r.work)}}${{linkHtml}}</div>
              ${{extra.length ? `<div class="mt-0.5 leading-snug">${{extra.join(" &middot; ")}}</div>` : ""}}
            </td>
          </tr>`;
      }}).join("");
    }}

    document.querySelectorAll(".tier-btn").forEach((b) => b.addEventListener("click", () => {{
      activeTier = Number(b.dataset.tier);
      renderTier();
      const capEl = document.getElementById("capFilter");
      capEl.value = activeTier === 68 ? "999" : String(activeTier);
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
  <script>document.addEventListener("DOMContentLoaded",function(){{if(window.syncThemeIcon)window.syncThemeIcon();}});</script>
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


def extract_austin_backdrop() -> tuple[dict, callable]:
    """Extract lightweight lakes, freeways, arterials, built AAA bikeways, and labels aligned to routes.geojson."""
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
        # Compare both ends in case polyline direction is reversed
        c_end = geom["coordinates"][-1] if geom["type"] == "LineString" else geom["coordinates"][-1][-1]
        pairs.append((lon, lat, pts[0][0], pts[0][1]))
        pairs.append((c_end[0], c_end[1], pts[-1][0], pts[-1][1]))

    # Robust 2-pass affine fit (drop any reversed-direction outliers)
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

    # Bounding box around central/south/north-central Austin covering all 11 corridors with generous margin
    p_sw = project(-97.835, 30.165)
    p_ne = project(-97.685, 30.385)
    x_min, x_max = min(p_sw[0], p_ne[0]), max(p_sw[0], p_ne[0])
    y_min, y_max = min(p_sw[1], p_ne[1]), max(p_sw[1], p_ne[1])

    def filter_lines(encoded_list: list[str], step: int = 1) -> list[list[int]]:
        kept = []
        for s in encoded_list:
            pts = _decode_map_line(s)
            if any(x_min <= x <= x_max and y_min <= y <= y_max for x, y in pts):
                if step > 1 and len(pts) > 4:
                    pts = pts[::step] + ([pts[-1]] if (len(pts) - 1) % step else [])
                kept.append([v for pt in pts for v in pt])
        return kept

    backdrop = {
        "bbox": [x_min, y_min, x_max, y_max],
        "lakes": filter_lines(md["lakes"], step=2),
        "s5": filter_lines(md["s5"], step=2),
        "s4": filter_lines(md["s4"], step=2),
        "built": filter_lines(md["built"], step=2),
        "lm": [
            [name, x, y, tier]
            for name, x, y, tier, *_ in md["lm"]
            if x_min + 20 <= x <= x_max - 20 and y_min + 20 <= y <= y_max - 20 and tier <= 2
        ][:28],
    }
    return backdrop, project


def build_neighborhood_bikeways() -> None:
    backdrop, project = extract_austin_backdrop()
    gj = json.loads((RESEARCH / "greenways/routes.geojson").read_text(encoding="utf-8"))

    # Map combined spending-plan rank from one_list.csv
    one_rank = {}
    with (RESEARCH / "one_list.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["kind"] == "quiet street":
                one_rank[r["name"]] = (int(r["rank"]), float(r["running_cost_musd"]), int(r["in_first_20M_tests"]))

    detail_key = {
        "South 5th": "south5th",
        "Tisdale to Grover": "grover",
        "Bluebonnet and Clawson": "clawson",
        "Wilson": "wilson",
        "Woodhue": "woodhue",
        "Merriwood and Lunar": "lunar",
    }

    routes = []
    for feat in gj["features"]:
        p = feat["properties"]
        g = feat["geometry"]
        raw_lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        proj_lines = []
        for ln in raw_lines:
            flat = []
            for lon, lat in ln:
                xy = project(lon, lat)
                flat.extend(xy)
            proj_lines.append(flat)
        rk, cum, t20 = one_rank.get(p["name"], (None, None, 0))
        routes.append(
            {
                "order": int(p["order"]),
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
                "detail": detail_key.get(p["name"], ""),
                "lines": proj_lines,
            }
        )

    # Diverter / half-closure intersection markers (approximate coordinates for map context)
    # Verified locations from research/greenways/south_5th.md and five_streets.md
    calming_plans = [
        {
            "key": "south5th",
            "name": "South 5th Street",
            "headline": "Seven half closures bring the entire 2.7-mile route under NACTO limits—or start with three",
            "miles": 2.7,
            "summary": "Austin's #1 Neighborhood Bikeway candidate (Barton Springs Rd to Banister Ln). Carrying ~3,800 cars/day in 2015 (~2,250 in 2023 estimates) on a 28-foot street, South 5th is too narrow for protected bike lanes and too busy for cushions alone. Half closures block cut-through drivers without closing any street to residents.",
            "over2015": [1.8, 0.35, 0.0],
            "over2023": [1.1, 0.08, 0.0],
            "overLabels": ["Today", "3 half closures (starter)", "7 half closures (full)"],
            "interactiveUrl": "south-5th/",
            "options": [
                {"name": "Today (baseline)", "avg": "3,800", "max": "5,900", "over": "1.8 / 1.1 mi", "gain": "—", "drive": "—", "cost": "—", "pick": False, "desc": "Unmarked shared street carrying heavy cut-through traffic parallel to South 1st and South Congress."},
                {"name": "Starter trial: 3 half closures on South 5th", "avg": "1,250", "max": "2,350", "over": "0.35 / 0.08 mi", "gain": "Live Oak (+1,200), W Elizabeth (+640)", "drive": "49 s max (0 homes > 1 min)", "cost": "$0.1M", "pick": False, "desc": "Two half closures at Live Oak and one at Juanita. Touches only two corners on South 5th; all three are reused if the City upgrades to seven."},
                {"name": "Recommended: 7 half closures", "avg": "920", "max": "1,950", "over": "0 / 0 mi", "gain": "Live Oak (+1,050), S 2nd near Galindo (+650)", "drive": "66 s max (35 homes > 1 min)", "cost": "$0.3M", "pick": True, "desc": "Adds closures at Christopher (S 5th & Bouldin), Bouldin at Live Oak, and Garden Villa at South Center. Brings every block from Barton Springs to Banister under 2,000 cars/day."},
                {"name": "9 full traffic diverters (reserve option)", "avg": "330", "max": "1,800", "over": "0 / 0 mi", "gain": "S 1st (+10%), fewer side streets", "drive": "3.5 min max (340 homes > 1 min)", "cost": "$0.5M", "pick": False, "desc": "Bikes and pedestrians pass through while cars turn back. Meets even strict rush-hour targets (< 50 cars/hr), held in reserve if half closures see heavy cut-through noncompliance."},
            ],
            "closures": [
                "South 5th at Live Oak (north & south sides — no entry into South 5th)",
                "South 5th at Juanita (no northbound entry into South 5th)",
                "Christopher at South 5th & Bouldin (no southbound entry)",
                "Bouldin at Live Oak (no northbound entry into Bouldin)",
                "Garden Villa at South Center (no southbound entry toward Banister)",
            ],
            "know": [
                "Full interactive browser traffic model available: test 12 preset plans or place your own half closures, one-way blocks, and full diverters live on the curb-level map.",
                "Parallel South Lamar, South 1st, and South Congress logged 124 fatal or serious-injury crashes from 2016–2026 vs. 4 along the South 5th corridor.",
                "Live Oak should receive speed cushions and upgraded crosswalks alongside any trial, and Galindo Elementary needs upgraded crossings if the South Center closure is installed.",
            ],
        },
        {
            "key": "grover",
            "name": "Tisdale to Grover",
            "headline": "Speed cushions north of Romeria, plus a short protected lane on Grover—no traffic diverters needed",
            "miles": 3.1,
            "summary": "Runs 3.1 miles from US 183 to North Lamar through Wooten, Crestview, and Brentwood. Cut-through traffic concentrates on the southern stretch of Grover and Houston leading to North Lamar. Extending Austin's newly built Grover protected lane north to Romeria solves the busy stretch without diverting a single turn.",
            "over2015": [1.1, 0.5, 0.0],
            "over2023": [0.05, 0.0, 0.0],
            "overLabels": ["Today", "Speed cushions only", "Cushions + short lane"],
            "options": [
                {"name": "Today (baseline)", "avg": "1,890", "max": "4,810", "over": "1.1 / 0.05 mi", "gain": "—", "drive": "—", "cost": "—", "pick": False, "desc": "Busy on the southern blocks where drivers cut over to North Lamar."},
                {"name": "Speed cushions only (to Houston St)", "avg": "1,380", "max": "3,370", "over": "0.5 / 0 mi", "gain": "North Loop +1,060", "drive": "10 s max", "cost": "$1.3M", "pick": False, "desc": "Cushions, 20 mph signs, and a crossing beacon at W Anderson & Tisdale. Enough on its own if 2023 traffic estimates hold."},
                {"name": "Recommended: Cushions + protected lane south of Romeria", "avg": "1,130", "max": "1,890", "over": "0 / 0 mi", "gain": "Gault +370", "drive": "9 s max", "cost": "$1.6M", "pick": True, "desc": "Connects into Austin's newly finished two-way protected lane on Grover (North Loop to 49th). Meets NACTO limits everywhere with zero traffic diverters."},
                {"name": "Two full diverters + one half closure", "avg": "950", "max": "1,830", "over": "0 / 0 mi", "gain": "North Loop +1,880, Woodrow +1,260", "drive": "46 s max", "cost": "$1.5M", "pick": False, "desc": "Reaches the same target without removing parking on Grover, but pushes substantially more traffic onto North Loop and Woodrow."},
            ],
            "closures": [
                "No traffic diverters required under the recommended plan (short two-way protected lane south of Romeria handles the busiest 0.7 mi).",
            ],
            "know": [
                "City records show a two-way protected lane on Grover from North Loop to 49th St finished in Feb 2026; extending it to Romeria removes on-street parking on at least one side for 0.7 miles.",
                "If fresh 1-week counts confirm 2023 TxDOT estimates (only 0.05 mi over 2,000 today), speed cushions alone clear the entire corridor.",
                "Includes $575k for a Pedestrian Hybrid Beacon at W Anderson Ln & Tisdale Dr.",
            ],
        },
        {
            "key": "clawson",
            "name": "Bluebonnet & Clawson",
            "headline": "Half of this South Austin spine is already built; a short Del Curto lane and two half closures finish the link to Stassney",
            "miles": 4.3,
            "summary": "Extends 4.3 miles from Collier St to Stassney Ln through Zilker, South Lamar, and South Manchaca. Over half the corridor already has protected lanes or paths; the remaining gaps are shared blocks on Del Curto, Clawson, and Casey plus 1,300 feet of missing path along St. Elmo and Vinson.",
            "over2015": [1.5, 0.7, 0.1],
            "over2023": [0.6, 0.2, 0.0],
            "overLabels": ["Today", "Speed cushions only", "Lane + 2 half closures"],
            "options": [
                {"name": "Today (baseline)", "avg": "2,600", "max": "5,500", "over": "1.5 / 0.6 mi", "gain": "—", "drive": "—", "cost": "—", "pick": False, "desc": "Del Curto and Casey carry 2,100–3,200 cars/day in 2015 counts."},
                {"name": "Speed cushions only", "avg": "1,870", "max": "2,970", "over": "0.7 / 0.2 mi", "gain": "None > 100", "drive": "3 s max", "cost": "$1.6M", "pick": False, "desc": "Cushions, planned Banister protected lanes, and the missing St. Elmo/Vinson path. Leaves 0.7 mi above 2,000 in 2015 counts."},
                {"name": "Recommended: Del Curto lane + 2 half closures", "avg": "1,400", "max": "2,020", "over": "0.1 / 0 mi", "gain": "Redd +480, Mount Vernon +450", "drive": "26 s max", "cost": "$1.8M", "pick": True, "desc": "Adds a two-way protected lane on Del Curto (Bluebonnet to Cinnamon Path) and two half closures at Clawson/Valleyridge and Mount Vernon/St. Elmo Cir."},
                {"name": "Shift alignment to Kinney, South Oak & Dolphin", "avg": "930", "max": "2,900", "over": "0.3 / 0 mi", "gain": "None", "drive": "2 s max", "cost": "$1.7M", "pick": False, "desc": "No closures and gentler hills, but adds turns and 400 feet—cutting modeled bike benefit by 15%–27%."},
                {"name": "Half closures on Del Curto & Mount Vernon (no lane)", "avg": "1,030", "max": "1,950", "over": "0 / 0 mi", "gain": "Thornton +800, Waterloo Trail +670", "drive": "41 s max", "cost": "$1.7M", "pick": False, "desc": "Clears every block without narrowing Del Curto, but shifts heavier spillover onto Thornton and Waterloo Trail."},
            ],
            "closures": [
                "Clawson Rd at Valleyridge Dr (no northbound entry into Clawson)",
                "Mount Vernon Dr at St. Elmo Cir (no northbound entry into Mount Vernon)",
            ],
            "know": [
                "Sensitivity check: this corridor is a close call—under alternative route-choice assumptions, up to 0.9 miles edge back above 2,000 cars/day.",
                "Del Curto narrows to 28 feet for ~400 feet (tight for a two-way lane without removing parking), and the missing St. Elmo/Vinson path accounts for ~$1.1M of the $1.8M budget.",
                "Forms the southern centerpiece of a potential 16-mile cross-town Neighborhood Bikeway spine from Crestview to Dittmar.",
            ],
        },
        {
            "key": "wilson",
            "name": "Wilson",
            "headline": "Mostly calm already—two crossing beacons and two half closures handle the remaining pinch points",
            "miles": 2.0,
            "summary": "Runs 2.0 miles from South Lamar to South Congress via Evergreen, West Mary, Bouldin, Live Oak, and Wilson. South of Live Oak it already carries under 750 cars/day; only Evergreen and Live Oak between South 1st and Wilson exceed 2,000 cars/day on 2015 counts.",
            "over2015": [0.3, 0.3, 0.0],
            "over2023": [0.0, 0.0, 0.0],
            "overLabels": ["Today", "Speed cushions only", "2 half closures"],
            "options": [
                {"name": "Today (baseline)", "avg": "840", "max": "2,760", "over": "0.3 / 0 mi", "gain": "—", "drive": "—", "cost": "—", "pick": False, "desc": "Quiet south of Live Oak; West Mary has painted bike lanes."},
                {"name": "Speed cushions + 2 crossing beacons", "avg": "740", "max": "2,440", "over": "0.3 / 0 mi", "gain": "West Mary +160", "drive": "3 s max", "cost": "$1.5M", "pick": False, "desc": "Meets NACTO thresholds everywhere under 2023 traffic estimates; good first step before adding closures."},
                {"name": "Recommended: Cushions + 2 half closures + 2 beacons", "avg": "490", "max": "1,150", "over": "0 / 0 mi", "gain": "South 5th +570, Dawson +560", "drive": "15 s max", "cost": "$1.6M", "pick": True, "desc": "No shared block tops 1,150 cars/day under either count year; held up across all five route-choice stress tests."},
                {"name": "Two full traffic diverters", "avg": "330", "max": "720", "over": "0 / 0 mi", "gain": "West Mary +860, South 5th +850", "drive": "17 s max", "cost": "$1.6M", "pick": False, "desc": "Even quieter for the same budget, at the cost of blocking through driving on both blocks."},
            ],
            "closures": [
                "Evergreen Ave at West Mary St (no northbound entry into Evergreen)",
                "West Live Oak St at Wilson St (no westbound entry into Live Oak)",
            ],
            "know": [
                "West Mary is the weak link: painted bike lanes beside up to 7,300 cars/day (above NACTO's 3,000-car limit for unbuffered paint). Protected lanes there are listed as a future City project.",
                "Two crossing beacons (South Lamar at Collier and W Oltorf at Wilson) make up $1.2M of the cost. The City previously declined a full signal at Oltorf & Wilson.",
                "Because Wilson and South 5th share adjacent Bouldin Creek streets, they should be modeled together if both advance.",
            ],
        },
        {
            "key": "woodhue",
            "name": "Woodhue",
            "headline": "Two viable paths on a wide 40-foot street: cushions + one half closure ($0.2M) or a standalone protected lane ($0.5M)",
            "miles": 0.7,
            "summary": "A 0.7-mile north–south connector across William Cannon between Speer Lane and Matthews Lane. All 0.7 miles carry 2,400–3,200 cars/day in 2015 counts. Because Woodhue is 40 feet wide curb-to-curb, Austin can choose between low-cost traffic calming or a protected bike lane that works at any traffic volume.",
            "over2015": [0.7, 0.3, 0.0],
            "over2023": [0.2, 0.2, 0.0],
            "overLabels": ["Today", "Speed cushions only", "1 half closure"],
            "options": [
                {"name": "Today (baseline)", "avg": "2,880", "max": "3,230", "over": "0.7 / 0.2 mi", "gain": "—", "drive": "—", "cost": "—", "pick": False, "desc": "No bike lanes; entire 0.7-mile stretch exceeds 2,000 cars/day in 2015 counts."},
                {"name": "Speed cushions only", "avg": "1,810", "max": "2,160", "over": "0.3 / 0.2 mi", "gain": "Emerald Forest +490", "drive": "6 s max", "cost": "$0.15M", "pick": False, "desc": "Comes within ~160 cars/day of NACTO's limit on the busiest blocks."},
                {"name": "Recommended (low cost): Cushions + 1 half closure", "avg": "1,310", "max": "1,980", "over": "0 / 0 mi", "gain": "Matthews +670, Cooper +460", "drive": "27 s max", "cost": "$0.2M", "pick": True, "desc": "Brings every block just under 2,000 cars/day with a single half closure at Ivory Key Court."},
                {"name": "Two half closures", "avg": "690", "max": "1,230", "over": "0 / 0 mi", "gain": "Emerald Forest +1,340, Matthews +800", "drive": "28 s max", "cost": "$0.3M", "pick": False, "desc": "Strong volume drop, but sends +1,340 cars/day to Emerald Forest and raises Armadillo from 300 to 840."},
                {"name": "Alternative: Standalone two-way protected bike lane", "avg": "Separated", "max": "Separated", "over": "0 / 0 mi", "gain": "None", "drive": "0 s", "cost": "$0.5M", "pick": False, "desc": "Fits comfortably in Woodhue's 40-foot width (removing parking on at least one side). Zero traffic diversion and immune to future traffic growth."},
            ],
            "closures": [
                "Woodhue Dr at Ivory Key Ct (no entry toward William Cannon) — or omit closures entirely by building a protected bike lane.",
            ],
            "know": [
                "The single-closure option leaves the busiest block only ~20 cars/day under 2,000; if neighbors prefer trading one side of parking rather than a turn restriction, the $0.5M protected lane is the sturdier choice.",
                "Austin's Bike Plan already lists Woodhue as a candidate Neighborhood Bikeway.",
            ],
        },
        {
            "key": "lunar",
            "name": "Merriwood & Lunar",
            "headline": "Already calm north of William Cannon—speed cushions alone may finish the job",
            "miles": 1.8,
            "summary": "Runs 1.8 miles from South Congress to West Dittmar via Ainsworth, Merriwood, Sunstrip, and Lunar. Everything north of William Cannon is already quiet enough to share today; only Lunar Drive south of William Cannon exceeds 2,000 cars/day in 2015 counts (and peaks at 1,750 in 2023 estimates).",
            "over2015": [0.8, 0.1, 0.0],
            "over2023": [0.0, 0.0, 0.0],
            "overLabels": ["Today", "Speed cushions only", "1 half closure"],
            "options": [
                {"name": "Today (baseline)", "avg": "1,600", "max": "3,180", "over": "0.8 / 0 mi", "gain": "—", "drive": "—", "cost": "—", "pick": False, "desc": "Quiet north of William Cannon; Lunar Drive carries 2,100–3,200 cars/day in 2015 counts."},
                {"name": "Speed cushions only (great starter step)", "avg": "1,170", "max": "2,290", "over": "0.1 / 0 mi", "gain": "West Dittmar +280", "drive": "5 s max", "cost": "$0.4M", "pick": False, "desc": "Clears 100% of the route under 2023 estimates and leaves just ~500 feet slightly over under 2015 counts."},
                {"name": "Recommended: Cushions + 1 half closure on Lunar", "avg": "910", "max": "1,620", "over": "0 / 0 mi", "gain": "West Dittmar +570, Meadow Lea +270", "drive": "12 s max", "cost": "$0.4M", "pick": True, "desc": "Blocks northbound cut-through entry past Wishing Well Dr. One of the sturdier picks across sensitivity tests."},
                {"name": "One full traffic diverter", "avg": "750", "max": "1,220", "over": "0 / 0 mi", "gain": "West Dittmar +570, Meadow Lea +500", "drive": "30 s max", "cost": "$0.4M", "pick": False, "desc": "Lowest traffic on Lunar for the same cost, but prevents end-to-end driving on Lunar."},
                {"name": "Protected lane on Lunar + cushions on rest", "avg": "860", "max": "1,790", "over": "0 / 0 mi", "gain": "None", "drive": "5 s max", "cost": "$0.8M", "pick": False, "desc": "No closures and works at any traffic volume, at roughly double the cost and with parking removal on Lunar."},
            ],
            "closures": [
                "Lunar Dr at Wishing Well Dr (no northbound entry toward William Cannon) — add only if post-cushion counts stay above 2,000.",
            ],
            "know": [
                "Held under 2,000 cars/day in four of five route-choice stress tests.",
                "The City lists painted bike lanes on Merriwood & Lunar as a potential project; NACTO accepts unbuffered paint only up to 3,000 cars/day, close to Lunar's 2015 peak.",
            ],
        },
    ]

    nb_payload = json.dumps(
        {"backdrop": backdrop, "routes": routes, "plans": calming_plans},
        separators=(",", ":"),
    )
    header = make_header("neighborhood-bikeways.html")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="Austin Neighborhood Bikeways exploration: interactive map of all 11 corridors analyzed, traffic-calming comparison across six corridors (speed cushions, half closures, full diverters, short protected lanes), and South 5th Street traffic model." />
  <title>Austin Bike Gaps: Neighborhood Bikeways</title>
{SHARED_STYLES_AND_THEME}
</head>
<body class="bg-[var(--background)] text-[var(--foreground)] antialiased m-0 p-0">

{header}

  <!-- Sub-navigation linking the Hub & South 5th Deep Dive -->
  <div class="bg-[var(--card)] border-b border-[var(--border)]">
    <div class="max-w-5xl mx-auto px-4 sm:px-8 flex items-center gap-5 overflow-x-auto overflow-y-hidden whitespace-nowrap text-xs sm:text-[13px]">
      <a href="neighborhood-bikeways.html" aria-current="page" class="py-2.5 font-semibold text-[var(--foreground)] border-b-2 border-[var(--primary)] -mb-px">All 11 Corridors &amp; Calming Plans</a>
      <a href="#corridor-index" class="py-2.5 font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)] nav-tr">Corridor Index</a>
      <a href="#calming-explorer" class="py-2.5 font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)] nav-tr">Traffic-Calming Comparison (6 Streets)</a>
      <a href="south-5th/" class="py-2.5 font-semibold text-[var(--link)] hover:underline">South 5th Interactive Diverter Map &rarr;</a>
    </div>
  </div>

  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-10 sm:py-14 space-y-14">

    <!-- Opening Lead -->
    <header class="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
      <div class="lg:col-span-8 space-y-4">
        <div class="text-sm font-semibold" style="color:var(--chart-3)">City of Austin Neighborhood Bikeways &middot; 11 Corridors Explored</div>
        <h1 class="text-[2rem] sm:text-[2.65rem] font-bold tracking-[-0.03em] leading-[1.08] text-[var(--foreground)]">
          Turning Austin's quiet residential streets into Neighborhood Bikeways
        </h1>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed max-w-[65ch]">
          In City of Austin planning, <strong class="text-[var(--foreground)]">Neighborhood Bikeways</strong> are low-speed, low-traffic residential streets enhanced with speed cushions, traffic diverters, safer arterial crossings, and wayfinding so people of all ages can share the street comfortably. We screened over 600 candidate residential corridors to identify Austin's <strong class="text-[var(--foreground)]">11 highest-impact Neighborhood Bikeways</strong>, then modeled block-by-block traffic calming on six of them.
        </p>
        <div class="flex flex-wrap items-center gap-3 pt-1">
          <a href="south-5th/" class="inline-flex items-center gap-2 px-4 py-2.5 rounded-md bg-[var(--primary)] text-[var(--primary-foreground)] text-sm font-semibold hover:opacity-90 nav-tr">
            Launch South 5th interactive diverter map &rarr;
          </a>
          <a href="#calming-explorer" class="inline-flex items-center gap-2 px-4 py-2.5 rounded-md border border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] text-sm font-semibold hover:border-[var(--primary)] nav-tr">
            Compare calming ideas on 6 streets
          </a>
        </div>
      </div>

      <aside class="lg:col-span-4 lg:border-l lg:border-[var(--border)] lg:pl-7 grid grid-cols-2 lg:grid-cols-1 gap-5 lg:divide-y lg:divide-[var(--border)]">
        <div class="lg:pt-0">
          <div class="text-[1.6rem] font-bold tabular-nums leading-none">24.4 mi</div>
          <div class="text-sm font-medium text-[var(--foreground)] mt-1">11 priority Neighborhood Bikeways</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">$15.6M planning estimate &middot; +4,600 easy commuters</div>
        </div>
        <div class="lg:pt-4">
          <div class="text-[1.6rem] font-bold tabular-nums leading-none">&le; 2,000</div>
          <div class="text-sm font-medium text-[var(--foreground)] mt-1">NACTO daily car limit at 20 mph</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Or &le; 1,500 cars/day at 25 mph for shared streets</div>
        </div>
        <div class="lg:pt-4">
          <div class="text-[1.6rem] font-bold tabular-nums leading-none">80% lost</div>
          <div class="text-sm font-medium text-[var(--foreground)] mt-1">If Austin installs signs without calming</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Slowing &amp; diverting cut-through cars drives the gain</div>
        </div>
      </aside>
    </header>

    <!-- Interactive Map of All 11 Neighborhood Bikeways -->
    <section class="pt-10 border-t border-[var(--border)] space-y-4">
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div class="space-y-1">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Interactive map of all 11 corridors explored</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            Click any highlighted Neighborhood Bikeway on the map—or pick one from the list—to inspect its route, traffic volumes, crossings, and detailed calming plan. Drag to pan; scroll or use buttons to zoom.
          </p>
        </div>
        <div class="flex items-center gap-1.5 text-xs">
          <button type="button" id="nbZin" class="w-8 h-8 rounded border border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)] font-bold" aria-label="Zoom in">+</button>
          <button type="button" id="nbZout" class="w-8 h-8 rounded border border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)] font-bold" aria-label="Zoom out">&minus;</button>
          <button type="button" id="nbZfit" class="px-2.5 h-8 rounded border border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)] font-medium">Reset view</button>
        </div>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
        <div class="lg:col-span-7 relative rounded-md border border-[var(--border)] overflow-hidden bg-[var(--card)] min-h-[420px] sm:min-h-[480px]">
          <canvas id="nbMap" class="w-full h-full block cursor-grab active:cursor-grabbing" style="height:480px;touch-action:none" role="img" aria-label="Interactive geographic map of 11 Austin Neighborhood Bikeway corridors"></canvas>
          <div class="absolute left-3 bottom-3 bg-[var(--background)]/95 border border-[var(--border)] rounded px-3 py-2 text-xs space-y-1 shadow-sm">
            <div class="flex items-center gap-2"><span class="w-4 h-1 rounded inline-block" style="background:#0072b2"></span><span>Interactive traffic model (South 5th)</span></div>
            <div class="flex items-center gap-2"><span class="w-4 h-1 rounded inline-block" style="background:#009e73"></span><span>Block-by-block calming plan (5 streets)</span></div>
            <div class="flex items-center gap-2"><span class="w-4 h-1 rounded inline-block" style="background:#e69f00"></span><span>Citywide priority corridor (5 streets)</span></div>
            <div class="flex items-center gap-2"><span class="w-4 h-0.5 inline-block opacity-60" style="background:#56b4e9"></span><span class="text-[var(--muted-foreground)]">Built AAA bikeways today</span></div>
          </div>
        </div>
        <div id="nbDetail" class="lg:col-span-5 border border-[var(--border)] rounded-md bg-[var(--background)] p-5 flex flex-col justify-between gap-4"></div>
      </div>
    </section>

    <!-- Complete Index of All 11 Explored Corridors -->
    <section id="corridor-index" class="pt-10 border-t border-[var(--border)] space-y-5 scroll-mt-20">
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div class="space-y-1 max-w-[65ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Complete index of the 11 Neighborhood Bikeways</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            Ordered by incremental citywide comfort gain. Tap any row to highlight it on the map above, or open its detailed calming study where available.
          </p>
        </div>
        <a href="data/neighborhood_bikeways.geojson" class="text-xs font-semibold text-[var(--link)] hover:underline">Download routes GeoJSON &darr;</a>
      </div>

      <div class="overflow-x-auto border-y border-[var(--border)]">
        <table class="w-full text-sm border-collapse">
          <thead>
            <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)] bg-[var(--card)]">
              <th class="py-2.5 pl-2 pr-2 font-medium">#</th>
              <th class="py-2.5 px-2 font-medium">Corridor &amp; neighborhoods</th>
              <th class="py-2.5 px-2 text-right font-medium">Miles (to build)</th>
              <th class="py-2.5 px-2 text-right font-medium">Planning cost</th>
              <th class="py-2.5 px-2 text-right font-medium">+Commuters</th>
              <th class="py-2.5 px-2 text-right font-medium">Spending Plan rank</th>
              <th class="py-2.5 pl-2 pr-2 text-right font-medium">Study depth</th>
            </tr>
          </thead>
          <tbody id="nbIndexBody" class="divide-y divide-[var(--border)]"></tbody>
        </table>
      </div>

      <div class="bg-[var(--card)] border border-[var(--border)] rounded-md p-4 sm:p-5 text-sm text-[var(--muted-foreground)] leading-relaxed">
        <strong class="text-[var(--foreground)]">16-mile cross-town spine opportunity:</strong> Linking <em>Medical Parkway &amp; Woodrow</em>, the <em>Shoal Creek Trail</em>, the <em>Pfluger Bridge</em>, <em>Bluebonnet &amp; Clawson</em>, and <em>Merriwood &amp; Lunar</em> creates a continuous 16-mile north&ndash;south route from Crestview to Dittmar. Two-thirds already exists; finishing the remaining connectors beyond the 11 corridors adds roughly $1.3M.
      </div>
    </section>

    <!-- Interactive Traffic-Calming & Diverter Comparison Explorer -->
    <section id="calming-explorer" class="pt-10 border-t border-[var(--border)] space-y-6 scroll-mt-20">
      <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div class="space-y-1.5 max-w-[65ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Interactive report: testing traffic-calming ideas on six corridors</h2>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            For six busy Neighborhood Bikeways—<strong class="text-[var(--foreground)]">South 5th, Tisdale to Grover, Bluebonnet &amp; Clawson, Wilson, Woodhue, and Merriwood &amp; Lunar</strong>—we built neighborhood-scale car traffic models to test speed cushions, short protected lanes, half closures, and full diverters against NACTO's 2,000 cars/day threshold.
          </p>
        </div>
        <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-xs sm:text-sm shrink-0 self-start" role="group" aria-label="Traffic data year">
          <button type="button" data-yr="2015" class="yr-btn px-3 py-1.5 font-medium nav-tr">2015 City counts</button>
          <button type="button" data-yr="2023" class="yr-btn px-3 py-1.5 font-medium nav-tr">2023 TxDOT est.</button>
        </div>
      </div>

      <!-- Overview Bar Chart: Miles Over 2,000 Cars/Day Across All 6 Modeled Streets -->
      <div class="border border-[var(--border)] rounded-md p-5 space-y-3 bg-[var(--background)]">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <h3 class="text-sm font-semibold text-[var(--foreground)]">Miles exceeding 2,000 cars/day: Today &rarr; Speed Cushions / Starter &rarr; Recommended Plan</h3>
          <span id="yrCaption" class="text-xs text-[var(--muted-foreground)]"></span>
        </div>
        <div id="overChart" class="space-y-2.5"></div>
      </div>

      <!-- Corridor Selector Tabs -->
      <div id="planTabs" class="flex flex-wrap gap-2" role="tablist" aria-label="Select modeled corridor"></div>

      <!-- Active Corridor Deep-Dive Panel -->
      <div id="planPanel" class="border border-[var(--border)] rounded-md bg-[var(--background)] p-5 sm:p-7 space-y-6"></div>
    </section>

    <!-- Traffic-Calming Toolkit Visual Guide -->
    <section class="pt-10 border-t border-[var(--border)] space-y-6">
      <div class="space-y-1.5 max-w-[65ch]">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Traffic-calming toolkit: what each treatment does</h2>
        <p class="text-sm text-[var(--muted-foreground)]">
          None of the recommended plans closes a residential street to local homes or emergency vehicles.
        </p>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5 text-sm">
        <div class="border border-[var(--border)] rounded-md p-4 bg-[var(--card)] space-y-2.5">
          <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><g fill="#4b5250"><rect x="50" y="5" width="20" height="15" rx="2"/><rect x="50" y="24.5" width="20" height="15" rx="2"/><rect x="50" y="44" width="20" height="15" rx="2"/></g><path d="M52 8v9l7-4.5zM52 27.5v9l7-4.5zM52 47v9l7-4.5zM68 8v9l-7-4.5zM68 27.5v9l-7-4.5zM68 47v9l-7-4.5z" fill="#fff"/></svg>
          <h3 class="font-semibold text-[var(--foreground)]">Speed cushions</h3>
          <p class="text-xs text-[var(--muted-foreground)] leading-relaxed">Raised pads spaced ~300 ft apart that slow cars toward 20 mph while letting bikes and wide fire-truck wheelbases pass smoothly through the gaps. Typically cuts cut-through volume ~20%.</p>
        </div>
        <div class="border border-[var(--border)] rounded-md p-4 bg-[var(--card)] space-y-2.5">
          <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect x="46" y="34" width="28" height="22" rx="3" fill="#7c5a3c" stroke="#e2551f" stroke-width="2"/><rect x="42" y="57" width="36" height="7" fill="#009e73"/><g fill="#3f8f4f"><circle cx="53" cy="41" r="3.5"/><circle cx="61" cy="46" r="3.5"/><circle cx="68" cy="40" r="3.5"/><circle cx="55" cy="50" r="3"/><circle cx="67" cy="50" r="3"/></g><path d="M96 16H30M38 9l-9 7 9 7" fill="none" stroke="#fff" stroke-width="4"/></svg>
          <h3 class="font-semibold text-[var(--foreground)]">Half closure (partial diverter)</h3>
          <p class="text-xs text-[var(--muted-foreground)] leading-relaxed">A planted curb island blocks cars from entering from one direction while allowing exit traffic, two-way bikes, and emergency vehicles. Every home stays reachable from the other end of the block.</p>
        </div>
        <div class="border border-[var(--border)] rounded-md p-4 bg-[var(--card)] space-y-2.5">
          <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect x="50" y="11" width="20" height="42" rx="3" fill="#ece6d6" stroke="#e2551f" stroke-width="2"/><rect x="44" width="32" height="9" fill="#009e73"/><rect x="44" y="55" width="32" height="9" fill="#009e73"/><circle cx="60" cy="24" r="3.5" fill="#e2551f"/><circle cx="60" cy="40" r="3.5" fill="#e2551f"/></svg>
          <h3 class="font-semibold text-[var(--foreground)]">Full traffic diverter</h3>
          <p class="text-xs text-[var(--muted-foreground)] leading-relaxed">Bicycles and pedestrians pass freely through curb gaps while through cars turn back (with collapsible posts for fire trucks). Strongest calming, held in reserve where half closures are not enough.</p>
        </div>
        <div class="border border-[var(--border)] rounded-md p-4 bg-[var(--card)] space-y-2.5">
          <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect y="42" width="120" height="22" fill="#009e73"/><rect y="37" width="120" height="5" fill="#eef0ea"/><path d="M0 53h120" stroke="#fff" stroke-width="1.5" stroke-dasharray="8 7"/><path d="M0 18h120" stroke="#fff" stroke-width="2"/></svg>
          <h3 class="font-semibold text-[var(--foreground)]">Short protected lane</h3>
          <p class="text-xs text-[var(--muted-foreground)] leading-relaxed">Used on short high-volume links (such as Grover south of Romeria or Del Curto) so riders get physical separation without diverting cars onto side streets; typically trades on-street parking on one side.</p>
        </div>
      </div>
    </section>

    <!-- Practical Rollout, Cost Reconciliation & Limitations -->
    <section class="pt-10 border-t border-[var(--border)] grid grid-cols-1 md:grid-cols-2 gap-8 text-sm">
      <div class="space-y-3">
        <h2 class="text-[1.15rem] font-bold tracking-[-0.02em]">Recommended phased rollout</h2>
        <ol class="list-decimal pl-5 space-y-2 text-[var(--muted-foreground)] leading-relaxed">
          <li><strong class="text-[var(--foreground)]">Count traffic for one full week first:</strong> 2015 City counts and 2023 TxDOT estimates diverge widely (4.5 miles above threshold in 2015 vs. 0.8 miles in 2023 across the five corridors). Fresh counts tell Austin immediately whether cushions alone suffice.</li>
          <li><strong class="text-[var(--foreground)]">Install speed cushions, 20 mph signage, short lanes, and crossing beacons:</strong> Low-controversy improvements that deliver immediate safety benefits.</li>
          <li><strong class="text-[var(--foreground)]">Recount and pilot half closures only where needed:</strong> Add modular planters and signage on blocks still above 2,000 cars/day, monitoring side-street spillover during a 6-month trial.</li>
        </ol>
      </div>
      <div class="space-y-3">
        <h2 class="text-[1.15rem] font-bold tracking-[-0.02em]">Key caveats &amp; cost notes</h2>
        <ul class="list-disc pl-5 space-y-2 text-[var(--muted-foreground)] leading-relaxed">
          <li><strong class="text-[var(--foreground)]">Why two cost scales appear:</strong> The citywide 11-route table uses Austin's ~$600k/mi planning allowance (matching the <a href="spending-plan.html" class="text-[var(--link)] hover:underline">Spending Plan</a>). The block-by-block calming plans use Austin's actual recent cushion/signage cost (~$210k/mi on the North University / Heritage / Rosedale Neighborhood Bikeway) plus ~$60k per diverter.</li>
          <li><strong class="text-[var(--foreground)]">Peak-hour traffic:</strong> Even where daily volumes drop below 2,000/day, rush-hour flows (~80&ndash;100 cars/hr in the peak direction) can remain above NACTO's stricter 50/hr target.</li>
          <li><strong class="text-[var(--foreground)]">Field engineering required:</strong> Austin Fire Department clearance, CapMetro bus routes (such as Bus 105 on South 5th), drainage, driveway sight lines, and neighbor engagement must precede any pilot.</li>
        </ul>
      </div>
    </section>

    <footer class="pt-6 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-3 text-sm text-[var(--muted-foreground)]">
      <span>Austin Bike Gaps &middot; Neighborhood Bikeways Analysis (Dec 2026)</span>
      <div class="flex flex-wrap items-center gap-5">
        <a href="index.html" class="hover:text-[var(--foreground)] nav-tr">Overview</a>
        <a href="evaluation.html" class="hover:text-[var(--foreground)] nav-tr">Bike Plan &amp; Gaps</a>
        <a href="spending-plan.html" class="hover:text-[var(--foreground)] nav-tr">Spending Plan</a>
        <a href="south-5th/" class="hover:text-[var(--foreground)] nav-tr">South 5th Interactive Plan</a>
      </div>
    </footer>

  </main>

  <script>
const NB_DATA = {nb_payload};
  </script>
  <script>
  (function () {{
    "use strict";

    const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }}[c]));
    const ROUTES = NB_DATA.routes;
    const BG = NB_DATA.backdrop;
    const PLANS = NB_DATA.plans;

    let selectedOrder = 1;
    let activePlanKey = "south5th";
    let activeYear = "2015";

    // ---------------- Interactive Geographic Canvas Map ----------------
    const canvas = document.getElementById("nbMap");
    const ctx = canvas.getContext("2d");
    const [bx0, by0, bx1, by1] = BG.bbox;
    const cx0 = (bx0 + bx1) / 2, cy0 = (by0 + by1) / 2;
    const view = {{ cx: cx0, cy: cy0, scale: 1 }};

    function resetView() {{
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(300, rect.width || 560), h = Math.max(300, rect.height || 480);
      view.cx = cx0;
      view.cy = cy0;
      view.scale = Math.min((w - 40) / (bx1 - bx0), (h - 40) / (by1 - by0));
      drawMap();
    }}

    function focusRoute(r) {{
      let minx = 1e9, maxx = -1e9, miny = 1e9, maxy = -1e9;
      for (const flat of r.lines) {{
        for (let i = 0; i < flat.length; i += 2) {{
          if (flat[i] < minx) minx = flat[i];
          if (flat[i] > maxx) maxx = flat[i];
          if (flat[i + 1] < miny) miny = flat[i + 1];
          if (flat[i + 1] > maxy) maxy = flat[i + 1];
        }}
      }}
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(300, rect.width || 560), h = Math.max(300, rect.height || 480);
      view.cx = (minx + maxx) / 2;
      view.cy = (miny + maxy) / 2;
      const spanX = Math.max(120, (maxx - minx) * 1.9);
      const spanY = Math.max(120, (maxy - miny) * 1.9);
      view.scale = Math.min(4.2, Math.max(0.65, Math.min(w / spanX, h / spanY)));
      drawMap();
    }}

    function toScreen(x, y, w, h) {{
      return [(x - view.cx) * view.scale + w / 2, (view.cy - y) * view.scale + h / 2];
    }}

    function routeColor(r) {{
      if (r.detail === "south5th") return "#0072b2";
      if (r.detail) return "#009e73";
      return "#e69f00";
    }}

    function drawMap() {{
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(300, rect.width || 560), h = Math.max(300, rect.height || 480);
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {{
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }}
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const dark = document.documentElement.classList.contains("dark");
      ctx.fillStyle = dark ? "#11161d" : "#f5f7f9";
      ctx.fillRect(0, 0, w, h);

      // Lakes / Lady Bird Lake
      ctx.fillStyle = dark ? "#16324a" : "#d4e8f7";
      for (const poly of BG.lakes) {{
        if (poly.length < 6) continue;
        ctx.beginPath();
        for (let i = 0; i < poly.length; i += 2) {{
          const [sx, sy] = toScreen(poly[i], poly[i + 1], w, h);
          if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        }}
        ctx.closePath();
        ctx.fill();
      }}

      // Major arterials (s4)
      ctx.strokeStyle = dark ? "rgba(148,163,184,0.18)" : "rgba(100,116,139,0.22)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (const ln of BG.s4) {{
        for (let i = 0; i < ln.length; i += 2) {{
          const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
          if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        }}
      }}
      ctx.stroke();

      // Freeways (s5)
      ctx.strokeStyle = dark ? "rgba(148,163,184,0.34)" : "rgba(71,85,105,0.34)";
      ctx.lineWidth = 2;
      ctx.beginPath();
      for (const ln of BG.s5) {{
        for (let i = 0; i < ln.length; i += 2) {{
          const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
          if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        }}
      }}
      ctx.stroke();

      // Built AAA bikeways
      ctx.strokeStyle = dark ? "rgba(86,180,233,0.30)" : "rgba(0,114,178,0.22)";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      for (const ln of BG.built) {{
        for (let i = 0; i < ln.length; i += 2) {{
          const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
          if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        }}
      }}
      ctx.stroke();

      // Neighborhood labels
      ctx.font = "500 11px 'IBM Plex Sans', sans-serif";
      ctx.textAlign = "center";
      ctx.fillStyle = dark ? "rgba(154,167,182,0.72)" : "rgba(75,85,99,0.72)";
      for (const [name, x, y] of BG.lm) {{
        const [sx, sy] = toScreen(x, y, w, h);
        if (sx > 24 && sx < w - 24 && sy > 16 && sy < h - 16) ctx.fillText(name, sx, sy);
      }}

      // Draw all 11 Neighborhood Bikeways (selected on top)
      const ordered = [...ROUTES].sort((a, b) => (a.order === selectedOrder ? 1 : b.order === selectedOrder ? -1 : 0));
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const r of ordered) {{
        const isSel = r.order === selectedOrder;
        if (isSel) {{
          ctx.strokeStyle = dark ? "#ffffff" : "#11161b";
          ctx.lineWidth = 8.5;
          ctx.beginPath();
          for (const ln of r.lines) {{
            for (let i = 0; i < ln.length; i += 2) {{
              const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
              if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
            }}
          }}
          ctx.stroke();
        }}
        ctx.strokeStyle = routeColor(r);
        ctx.lineWidth = isSel ? 5.2 : 3.2;
        ctx.globalAlpha = isSel ? 1 : 0.85;
        ctx.beginPath();
        for (const ln of r.lines) {{
          for (let i = 0; i < ln.length; i += 2) {{
            const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
            if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
          }}
        }}
        ctx.stroke();
        ctx.globalAlpha = 1;

        // Numbered pill at route midpoint
        const midLine = r.lines[Math.floor(r.lines.length / 2)];
        const mi = Math.floor(midLine.length / 4) * 2;
        const [mx, my] = toScreen(midLine[mi], midLine[mi + 1], w, h);
        if (mx > 8 && mx < w - 8 && my > 8 && my < h - 8) {{
          ctx.beginPath();
          ctx.arc(mx, my, isSel ? 11 : 9, 0, Math.PI * 2);
          ctx.fillStyle = routeColor(r);
          ctx.fill();
          ctx.lineWidth = 2;
          ctx.strokeStyle = dark ? "#0d1117" : "#ffffff";
          ctx.stroke();
          ctx.fillStyle = "#ffffff";
          ctx.font = "700 10.5px 'IBM Plex Sans', sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(String(r.order), mx, my + 0.5);
          ctx.textBaseline = "alphabetic";
        }}
      }}
    }}

    // Pan, Zoom, Click hit-test
    let drag = null, moved = false;
    canvas.addEventListener("pointerdown", (e) => {{
      canvas.setPointerCapture(e.pointerId);
      drag = {{ x: e.clientX, y: e.clientY, cx: view.cx, cy: view.cy }};
      moved = false;
    }});
    canvas.addEventListener("pointermove", (e) => {{
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.hypot(dx, dy) > 4) moved = true;
      view.cx = drag.cx - dx / view.scale;
      view.cy = drag.cy + dy / view.scale;
      drawMap();
    }});
    canvas.addEventListener("pointerup", (e) => {{
      const wasMoved = moved;
      drag = null;
      if (wasMoved) return;
      const rect = canvas.getBoundingClientRect();
      const px = e.clientX - rect.left, py = e.clientY - rect.top;
      const w = rect.width, h = rect.height;
      let best = null, bestD = 24;
      for (const r of ROUTES) {{
        for (const ln of r.lines) {{
          for (let i = 0; i < ln.length; i += 2) {{
            const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
            const d = Math.hypot(sx - px, sy - py);
            if (d < bestD) {{ bestD = d; best = r.order; }}
          }}
        }}
      }}
      if (best !== null) selectRoute(best, false);
    }});
    canvas.addEventListener("wheel", (e) => {{
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.2 : 1 / 1.2;
      view.scale = Math.max(0.45, Math.min(8, view.scale * factor));
      drawMap();
    }}, {{ passive: false }});

    document.getElementById("nbZin").onclick = () => {{ view.scale = Math.min(8, view.scale * 1.4); drawMap(); }};
    document.getElementById("nbZout").onclick = () => {{ view.scale = Math.max(0.45, view.scale / 1.4); drawMap(); }};
    document.getElementById("nbZfit").onclick = resetView;
    window.addEventListener("themechange", drawMap);
    new ResizeObserver(drawMap).observe(canvas);

    function renderDetail() {{
      const r = ROUTES.find((x) => x.order === selectedOrder) || ROUTES[0];
      const badge = r.detail === "south5th"
        ? `<span class="inline-block px-2 py-0.5 rounded text-xs font-semibold text-white" style="background:#0072b2">Interactive traffic model</span>`
        : r.detail
        ? `<span class="inline-block px-2 py-0.5 rounded text-xs font-semibold text-white" style="background:#009e73">Block-by-block calming plan</span>`
        : `<span class="inline-block px-2 py-0.5 rounded text-xs font-semibold text-[#11161b]" style="background:#e69f00">Citywide priority corridor</span>`;

      let actionBtn = "";
      if (r.detail === "south5th") {{
        actionBtn = `<a href="south-5th/" class="inline-flex items-center justify-center gap-1.5 w-full px-4 py-2.5 rounded-md bg-[var(--primary)] text-[var(--primary-foreground)] text-sm font-semibold hover:opacity-90 nav-tr">Open South 5th interactive diverter map &rarr;</a>`;
      }} else if (r.detail) {{
        actionBtn = `<button type="button" id="jumpPlanBtn" class="inline-flex items-center justify-center gap-1.5 w-full px-4 py-2.5 rounded-md bg-[var(--primary)] text-[var(--primary-foreground)] text-sm font-semibold hover:opacity-90 nav-tr">Inspect block-by-block calming options below &darr;</button>`;
      }}

      document.getElementById("nbDetail").innerHTML = `
        <div class="space-y-3.5">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-semibold text-[var(--muted-foreground)]">Corridor #${{r.order}} of 11</span>
            ${{badge}}
          </div>
          <div>
            <h3 class="text-xl font-bold tracking-[-0.02em] text-[var(--foreground)]">${{esc(r.name)}}</h3>
            <p class="text-xs text-[var(--muted-foreground)] mt-0.5">${{esc(r.limits)}} &middot; ${{esc(r.hoods)}}</p>
          </div>
          <div class="grid grid-cols-3 gap-3 py-3 border-y border-[var(--border)] tabular-nums">
            <div><div class="text-xs text-[var(--muted-foreground)]">Length</div><div class="font-bold text-base">${{r.mi.toFixed(1)}} mi</div><div class="text-[11px] text-[var(--muted-foreground)]">${{r.miWork.toFixed(1)}} to build</div></div>
            <div><div class="text-xs text-[var(--muted-foreground)]">Planning cost</div><div class="font-bold text-base">$${{r.cost.toFixed(2)}}M</div><div class="text-[11px] text-[var(--muted-foreground)]">${{r.diverters}} diverter${{r.diverters === 1 ? "" : "s"}}</div></div>
            <div><div class="text-xs text-[var(--muted-foreground)]">+Commuters</div><div class="font-bold text-base" style="color:var(--success)">+${{r.comm.toLocaleString()}}</div><div class="text-[11px] text-[var(--muted-foreground)]">Rank #${{r.spendRank}} overall</div></div>
          </div>
          <div class="space-y-2 text-sm">
            <div><strong class="text-[var(--foreground)]">Recommended work:</strong> <span class="text-[var(--muted-foreground)]">${{esc(r.toBuild)}}</span></div>
            <div><strong class="text-[var(--foreground)]">Traffic check:</strong> <span class="text-[var(--muted-foreground)]">${{esc(r.count || r.busiest)}}</span></div>
            ${{r.crossings ? `<div><strong class="text-[var(--foreground)]">Major crossings:</strong> <span class="text-[var(--muted-foreground)]">${{esc(r.crossings)}}</span></div>` : ""}}
            <div class="bg-[var(--card)] border border-[var(--border)] rounded p-3 text-xs text-[var(--muted-foreground)] leading-relaxed"><strong class="text-[var(--foreground)]">Key consideration:</strong> ${{esc(r.catch)}}</div>
          </div>
        </div>
        ${{actionBtn}}`;

      const jp = document.getElementById("jumpPlanBtn");
      if (jp) {{
        jp.onclick = () => {{
          activePlanKey = r.detail;
          renderPlans();
          document.getElementById("calming-explorer").scrollIntoView({{ behavior: "smooth" }});
        }};
      }}
    }}

    function renderIndex() {{
      document.getElementById("nbIndexBody").innerHTML = ROUTES.map((r) => {{
        const on = r.order === selectedOrder;
        const depth = r.detail === "south5th"
          ? `<a href="south-5th/" class="text-[var(--link)] font-semibold hover:underline" onclick="event.stopPropagation()">Interactive map &rarr;</a>`
          : r.detail
          ? `<button type="button" data-openplan="${{r.detail}}" class="text-[var(--link)] font-semibold hover:underline">Calming plan &darr;</button>`
          : `<span class="text-xs text-[var(--muted-foreground)]">Citywide screen</span>`;
        return `
          <tr data-order="${{r.order}}" class="cursor-pointer nav-tr ${{on ? "bg-[var(--accent)]" : "hover:bg-[var(--card)]"}}">
            <td class="py-2.5 pl-2 pr-2 tabular-nums font-bold" style="color:${{routeColor(r)}}">${{r.order}}</td>
            <td class="py-2.5 px-2">
              <div class="font-semibold text-[var(--foreground)]">${{esc(r.name)}}</div>
              <div class="text-xs text-[var(--muted-foreground)]">${{esc(r.hoods)}} &middot; ${{esc(r.limits)}}</div>
            </td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{r.mi.toFixed(2)}} <span class="text-xs text-[var(--muted-foreground)]">(${{r.miWork.toFixed(2)}})</span></td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">$${{r.cost.toFixed(2)}}M</td>
            <td class="py-2.5 px-2 text-right tabular-nums font-semibold" style="color:var(--success)">+${{r.comm.toLocaleString()}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums text-xs">#${{r.spendRank}} ($${{r.spendCum.toFixed(1)}}M)</td>
            <td class="py-2.5 pl-2 pr-2 text-right whitespace-nowrap text-xs">${{depth}}</td>
          </tr>`;
      }}).join("");

      document.querySelectorAll("#nbIndexBody tr[data-order]").forEach((tr) => {{
        tr.addEventListener("click", () => selectRoute(Number(tr.dataset.order), true));
      }});
      document.querySelectorAll("[data-openplan]").forEach((btn) => {{
        btn.addEventListener("click", (e) => {{
          e.stopPropagation();
          activePlanKey = btn.dataset.openplan;
          renderPlans();
          document.getElementById("calming-explorer").scrollIntoView({{ behavior: "smooth" }});
        }});
      }});
    }}

    function selectRoute(order, zoom) {{
      selectedOrder = order;
      const r = ROUTES.find((x) => x.order === order);
      if (zoom && r) focusRoute(r); else drawMap();
      renderDetail();
      renderIndex();
    }}

    // ---------------- Interactive Calming Explorer (6 Streets) ----------------
    function renderOverChart() {{
      document.querySelectorAll(".yr-btn").forEach((b) => {{
        const on = b.dataset.yr === activeYear;
        b.style.background = on ? "var(--primary)" : "transparent";
        b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)";
        b.setAttribute("aria-pressed", on ? "true" : "false");
      }});
      const is15 = activeYear === "2015";
      const totalToday = PLANS.reduce((s, p) => s + (is15 ? p.over2015[0] : p.over2023[0]), 0);
      const totalMid = PLANS.reduce((s, p) => s + (is15 ? p.over2015[1] : p.over2023[1]), 0);
      const totalPick = PLANS.reduce((s, p) => s + (is15 ? p.over2015[2] : p.over2023[2]), 0);
      document.getElementById("yrCaption").textContent =
        `Across 6 modeled routes: ${{totalToday.toFixed(2)}} mi today -> ${{totalMid.toFixed(2)}} mi starter/cushions -> ${{totalPick.toFixed(2)}} mi recommended`;

      document.getElementById("overChart").innerHTML = PLANS.map((p) => {{
        const vals = is15 ? p.over2015 : p.over2023;
        const max = 2.0;
        const on = p.key === activePlanKey;
        return `
          <button type="button" data-pickplan="${{p.key}}" class="w-full text-left p-2 rounded nav-tr ${{on ? "bg-[var(--accent)]" : "hover:bg-[var(--card)]"}}">
            <div class="flex flex-wrap items-baseline justify-between gap-2 text-xs sm:text-sm mb-1">
              <span class="font-semibold text-[var(--foreground)]">${{esc(p.name)}} <span class="font-normal text-[var(--muted-foreground)]">(${{p.miles}} mi)</span></span>
              <span class="tabular-nums text-xs text-[var(--muted-foreground)]">Today <strong>${{vals[0]}} mi</strong> &rarr; ${{p.overLabels[1]}} <strong>${{vals[1]}} mi</strong> &rarr; Recommended <strong style="color:var(--success)">${{vals[2]}} mi</strong></span>
            </div>
            <div class="grid grid-cols-3 gap-2">
              ${{vals.map((v, idx) => {{
                const col = idx === 0 ? "var(--chart-4)" : idx === 1 ? "var(--chart-3)" : "var(--chart-2)";
                return `<div class="h-2.5 rounded-[2px] bg-[var(--card)] border border-[var(--border)] overflow-hidden"><div style="width:${{Math.min(100, (v / max) * 100).toFixed(1)}}%;background:${{col}}" class="h-full"></div></div>`;
              }}).join("")}}
            </div>
          </button>`;
      }}).join("");

      document.querySelectorAll("[data-pickplan]").forEach((b) => b.addEventListener("click", () => {{
        activePlanKey = b.dataset.pickplan;
        renderPlans();
      }}));
    }}

    function renderPlans() {{
      renderOverChart();
      document.getElementById("planTabs").innerHTML = PLANS.map((p) => {{
        const on = p.key === activePlanKey;
        return `<button type="button" role="tab" aria-selected="${{on}}" data-tab="${{p.key}}" class="px-3.5 py-2 rounded-md border text-sm font-medium nav-tr ${{on ? "bg-[var(--primary)] text-[var(--primary-foreground)] border-[var(--primary)] font-semibold" : "bg-[var(--background)] text-[var(--foreground)] border-[var(--border)] hover:bg-[var(--card)]"}}">${{esc(p.name)}}</button>`;
      }}).join("");
      document.querySelectorAll("#planTabs [data-tab]").forEach((b) => b.addEventListener("click", () => {{
        activePlanKey = b.dataset.tab;
        renderPlans();
      }}));

      const p = PLANS.find((x) => x.key === activePlanKey) || PLANS[0];
      const launchCta = p.interactiveUrl
        ? `<a href="${{p.interactiveUrl}}" class="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-[var(--primary)] text-[var(--primary-foreground)] text-sm font-semibold hover:opacity-90 nav-tr shrink-0">Open curb-level map &amp; build-your-own model &rarr;</a>`
        : "";

      document.getElementById("planPanel").innerHTML = `
        <div class="flex flex-col md:flex-row md:items-start justify-between gap-4">
          <div class="space-y-2 max-w-[65ch]">
            <h3 class="text-xl font-bold tracking-[-0.02em] text-[var(--foreground)]">${{esc(p.name)}}: ${{esc(p.headline)}}</h3>
            <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">${{esc(p.summary)}}</p>
          </div>
          ${{launchCta}}
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-sm border-collapse">
            <thead>
              <tr class="border-b border-[var(--border)] text-left text-[var(--muted-foreground)]">
                <th class="py-2 pr-3 font-medium">Design option tested</th>
                <th class="py-2 px-2 text-right font-medium">Avg. cars/day</th>
                <th class="py-2 px-2 text-right font-medium">Busiest block</th>
                <th class="py-2 px-2 text-right font-medium">Miles &gt; 2,000 (2015 / 2023)</th>
                <th class="py-2 px-2 font-medium">Nearby streets gaining most</th>
                <th class="py-2 px-2 text-right font-medium">Max extra drive</th>
                <th class="py-2 pl-2 text-right font-medium">Est. cost</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--border)]">
              ${{p.options.map((o) => `
                <tr class="align-top ${{o.pick ? "bg-[var(--accent)]" : ""}}">
                  <td class="py-2.5 pr-3">
                    <div class="font-semibold text-[var(--foreground)]">${{esc(o.name)}}</div>
                    <div class="text-xs text-[var(--muted-foreground)] mt-0.5 leading-snug max-w-[38ch]">${{esc(o.desc)}}</div>
                  </td>
                  <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap font-medium">${{esc(o.avg)}}</td>
                  <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{esc(o.max)}}</td>
                  <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap font-semibold">${{esc(o.over)}}</td>
                  <td class="py-2.5 px-2 text-xs text-[var(--muted-foreground)]">${{esc(o.gain)}}</td>
                  <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap text-xs">${{esc(o.drive)}}</td>
                  <td class="py-2.5 pl-2 text-right tabular-nums whitespace-nowrap font-semibold">${{esc(o.cost)}}</td>
                </tr>`).join("")}}
            </tbody>
          </table>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-6 pt-2 border-t border-[var(--border)] text-sm">
          <div class="space-y-2">
            <h4 class="font-semibold text-[var(--foreground)]">Where proposed half closures go</h4>
            <ul class="list-disc pl-5 space-y-1 text-[var(--muted-foreground)]">
              ${{p.closures.map((c) => `<li>${{esc(c)}}</li>`).join("")}}
            </ul>
          </div>
          <div class="space-y-2">
            <h4 class="font-semibold text-[var(--foreground)]">Know before building</h4>
            <ul class="list-disc pl-5 space-y-1 text-[var(--muted-foreground)]">
              ${{p.know.map((k) => `<li>${{esc(k)}}</li>`).join("")}}
            </ul>
          </div>
        </div>`;
    }}

    document.querySelectorAll(".yr-btn").forEach((b) => b.addEventListener("click", () => {{
      activeYear = b.dataset.yr;
      renderOverChart();
    }}));

    resetView();
    renderDetail();
    renderIndex();
    renderPlans();
  }})();
  </script>
  <script>document.addEventListener("DOMContentLoaded",function(){{if(window.syncThemeIcon)window.syncThemeIcon();}});</script>
</body>
</html>
"""
    (DOCS / "neighborhood-bikeways.html").write_text(html, encoding="utf-8")
    shutil.copy2(RESEARCH / "greenways/routes.geojson", DOCS_DATA / "neighborhood_bikeways.geojson")
    print(f"[Build] Wrote docs/neighborhood-bikeways.html ({len(html) / 1024:.1f} KB)")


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
    verify_inline_js(DOCS / "neighborhood-bikeways.html")
    print("[Build] Inline JS syntax verified cleanly for both pages.")


if __name__ == "__main__":
    main()
