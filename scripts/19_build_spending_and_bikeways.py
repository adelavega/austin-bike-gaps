#!/usr/bin/env python3
"""Build the spending details page, the bikeways landing page and a report page for each bikeway.

Run scripts/18_build_bikeway_data.py first: it puts the traffic model's numbers in docs/bikeways/data/.

Inputs (tracked in git):
  - research/one_list.csv
  - research/first_40M_list.csv
  - research/off_aaa_map.csv
  - research/greenways/routes.geojson
  - research/greenways/reports.json (the words on each report page)
  - docs/bikeways/data/<route>/plans.json
  - docs/map.html (optional lightweight Austin backdrop: lakes, freeways, arterials, built bikeways, landmarks)
  - docs/data/austin_street_segments_top300.geojson (for exact lon/lat -> Austin grid alignment)

Outputs:
  - docs/spending-plan.html
  - docs/neighborhood-bikeways.html
  - docs/bikeways/<route>.html and docs/south-5th/index.html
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

import pandas as pd

from atx_bike.packages.corrections import no_diet

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
DOCS_DATA = DOCS / "data"
RESEARCH = ROOT / "research"
SOUTH_5TH = ROOT / "src/atx_bike/greenways/south_5th_details.html"   # the extra sections on the South 5th page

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
        ("Blocking cars there will be a fight, and some of them may move to South 1st.", "Adding traffic diverters there will be a fight, and some of the diverted cars may shift to South 1st."),
        ("Blocking cars there", "Adding traffic diverters there"),
        ("With cars blocked", "With traffic diverters"),
        ("full filters", "full traffic diverters"),
        ("full filter", "full traffic diverter"),
        ("Full filter", "Full traffic diverter"),
        ("for a bikeway", "for a Neighborhood Bikeway"),
        ("speed humps", "speed cushions"),
        (" It has hills.", " Several blocks have noticeable hills."),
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
        "right-turn lanes become bike lanes": "Right-turn lanes become bike lanes",
    }
    if work in mapping:
        return mapping[work]
    return clean_term(work)


COMMUTERS = 127_703                        # commutes up to 5 miles
# More easy commutes from other ways to spend $15M and $40M, on the same trips (``together compare``). The lane list runs out of projects at LANES_COST, without the funded ones and the streets too busy for a road diet
S5_NOTE = "; it drops to ~$22M in the scenario that removes traffic diverters"
RANK_CORRELATION = "0.89&ndash;0.97"
OTHER_PLANS = {"merged": {15: 9_932, 40: 12_619}, "lanes": {15: 6_354, 40: 8_592}, "bikeways": {15: 4_063, 40: 4_063}}


LANES_COST = 30.2
AAA_MIN = 90                               # commuters a project missing from the City's AAA map must help to be named on the page
S1_BESIDE_S5 = 694                         # commuters South 1st still adds once South 5th is built (``city_maps south5th``)
UNFUNDED_SAME = 41                         # projects in the first $15M with and without the City's funded projects (``together order unfunded 0.25``)


MOVED = {"wilson.html": "live-oak-and-wilson.html"}                # old page -> new page
WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower())


def city_2026(rows: list[dict], on_map: dict) -> str:
    """How our list lines up with the City's 2026 Local Mobility Annual Plan. Counts come from research/mobility_plan_2026.csv."""
    with (RESEARCH / "mobility_plan_2026.csv").open(encoding="utf-8") as fh:
        plan = [r for r in csv.DictReader(fh) if r["program"] == "bikeways"]
    with (RESEARCH / "funded_projects.csv").open(encoding="utf-8") as fh:
        paid = sum(r["on_2026_plan"] == "yes" for r in csv.DictReader(fh))
    done, old = (sum(r[k] == v for r in plan) for k, v in (("phase", "Complete"), ("on_plan_since", "2024")))
    return f"""        <details class="py-3.5" id="city-plan">
          <summary class="flex items-center justify-between gap-3 font-semibold text-[var(--foreground)] hover:text-[var(--primary)] nav-tr select-none">
            <span>How this lines up with the City's 2026 mobility plan</span>
            <span class="chev text-[var(--muted-foreground)]">&rsaquo;</span>
          </summary>
          <div class="mt-3 space-y-3 max-w-[70ch] text-base text-[var(--muted-foreground)] leading-relaxed">
            <p>The City's <a href="https://services.austintexas.gov/edims/document.cfm?id=465499" class="text-[var(--link)] underline underline-offset-2">2026 Local Mobility Annual Plan</a> lists what its mobility bonds are meant to build, including {len(plan)} bikeway projects. The City's tracker marks {done} of them finished. {paid} of the {on_map["paidCount"]} <a href="#funded" class="text-[var(--link)] underline underline-offset-2">City projects we leave off our list</a> are on it. Most of the others are on streets our maps already count as calm, such as Nueces, Shady Lane and Holly, so they do not change the list.</p>
            <p>The plan says more than the word &ldquo;active&rdquo; in the City's project tracker. Only about a tenth of the tracker's active miles are on it. But it is not a promise: {old} of the {len(plan)} have been on the plan since at least 2024. So a street that is only &ldquo;active&rdquo; in the tracker stays on our list.</p>
            <p>A few streets on the plan stay on our list too. South 5th is there for signs and markings only, Banister for painted lanes only, and Quicksilver is on hold.</p>
          </div>
        </details>
"""


def funded_section(on_map: dict, n_first: int) -> str:
    """The City projects that likely have money already, and the ones that do not count."""
    with (RESEARCH / "not_funded_projects.csv").open(encoding="utf-8") as fh:
        left = list(csv.DictReader(fh))
    F = on_map["paid"]
    order = sorted(range(len(F)), key=lambda i: -F[i]["n"])
    end = lambda t: f" {esc(t)}." if t else ""
    people = lambda n: f"+{round(n, -1) if n >= 100 else n:,}" if n >= 5 else "&mdash;"
    rows = "\n".join(f"""              <tr class="align-top">
                <td class="py-3 pr-3"><a href="index.html#{F[i]["g"][0] if F[i]["g"] else "funded"}" data-paid="{i}" class="font-semibold text-[var(--link)] underline underline-offset-2">{esc(F[i]["s"])}</a><div class="text-[15px] text-[var(--muted-foreground)]">{esc(F[i]["a"])} to {esc(F[i]["b"])}. {esc(F[i]["h"])}.</div>
                  <div class="text-[15px] text-[var(--muted-foreground)] sm:hidden">{esc(F[i]["w"])}.{end(F[i]["c"])}{end(F[i]["t"])}</div></td>
                <td class="py-3 px-2 text-[15px] text-[var(--muted-foreground)] hidden sm:table-cell">{esc(F[i]["w"])}.{end(F[i]["c"])}{end(F[i]["t"])}</td>
                <td class="py-3 pl-2 text-right tabular-nums whitespace-nowrap font-semibold">{people(F[i]["n"])}</td>
              </tr>""" for i in order)
    others = "\n".join(f"""              <li><strong class="text-[var(--foreground)]">{esc(r["street"])}</strong>, {esc(r["where"])}. <strong class="font-semibold">{esc(r["why_not"])}.</strong> {esc(r["say"])}</li>""" for r in left)
    fold = lambda t: f"""<summary class="flex items-center justify-between gap-3 font-semibold text-[var(--foreground)] hover:text-[var(--primary)] nav-tr select-none">
            <span>{t}</span>
            <span class="chev text-[var(--muted-foreground)]">&rsaquo;</span>
          </summary>"""
    return f"""    <!-- City projects that likely have money already (research/funded_projects.csv) -->
    <section id="funded" class="pt-10 border-t border-[var(--border)] space-y-5 scroll-mt-20">
      <div class="space-y-3 max-w-[68ch] text-base text-[var(--muted-foreground)] leading-relaxed">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em] text-[var(--foreground)]">What likely has money already</h2>
        <p>We found <strong class="text-[var(--foreground)]">{len(F)} City projects</strong> that would put protected lanes or a path on a street our maps count as a gap, and that are on the City's 2026 mobility plan or have bond or grant money. South Lamar is the biggest. We leave them off our list and count them as built, so the list shows what still needs money. On their own they would lift easy commutes from {on_map["today"]:.0f}% to {on_map["start"]:.0f}%.</p>
        <p>Having money is not a promise. If none of them were built, {UNFUNDED_SAME} of the {n_first} projects in our first $15M would still be there, and four of the other five would make the first $22M. The fifth, a short gap on Woodward, only pays off once the City finishes St. Elmo.</p>
      </div>
      <div class="border-y border-[var(--border)] divide-y divide-[var(--border)]">
        <details class="py-3.5" id="funded-list">
          {fold(f"See the {len(F)} City projects with money")}
          <table class="mt-3 w-full text-base border-collapse">
            <thead>
              <tr class="border-b border-[var(--border)] text-left text-[15px] text-[var(--muted-foreground)]">
                <th class="py-2 pr-3 font-medium">Street</th>
                <th class="py-2 px-2 font-medium hidden sm:table-cell">Where it stands</th>
                <th class="py-2 pl-2 text-right font-medium">Commuters</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--border)]">
{rows}
            </tbody>
          </table>
          <p class="mt-3 text-[15px] text-[var(--muted-foreground)] leading-relaxed max-w-[70ch]">Commuters are the people who would gain an easy ride from that project alone. Money is for the whole street, not just the bike lanes. We read this off the City's <a href="https://services.austintexas.gov/edims/document.cfm?id=465499" class="text-[var(--link)] underline underline-offset-2">2026 mobility plan</a>, its map of bond projects and its project pages in December 2026. Off-street trails with money, like the Bergstrom Spur, are not in our model.</p>
        </details>
        <details class="py-3.5" id="not-funded">
          {fold(f"{len(left)} City projects we did not count, and why")}
          <div class="mt-3 max-w-[70ch] space-y-3 text-base text-[var(--muted-foreground)] leading-relaxed">
            <p>These streets have a City project, but no clear money for protected lanes or a path. They stay on our maps as gaps.</p>
            <ul class="space-y-2.5">
{others}
            </ul>
          </div>
        </details>
      </div>
    </section>

"""


def aaa_section(n_all: int) -> str:
    """Projects that rank high but are mostly missing from the City's AAA map (research/off_aaa_map.csv)."""
    with (RESEARCH / "off_aaa_map.csv").open(encoding="utf-8") as fh:
        off = list(csv.DictReader(fh))
    on_list = [r for r in off if r["kind"] != "high cost"]
    top = sorted((r for r in off if r["kind"] != "quiet street" and float(r["more_easy_commuters"]) >= AAA_MIN and float(r["state_road_share"]) < 0.5), key=lambda r: -float(r["more_easy_commuters"]))
    gone = lambda r: "all of it" if float(r["on_aaa_map"]) < 0.05 else f"about {round(100 - 100 * float(r['on_aaa_map']), -1):.0f}%"
    place = lambda r: f"#{r['rank']} on our list" if r["rank"] else "Off the list due to cost"
    near = lambda s: " ".join({"West": "W", "East": "E", "South": "S", "North": "N", "Street": "St", "Road": "Rd", "Avenue": "Ave"}.get(w, w) for w in s.split())
    money = lambda c: f"${float(c):.1f}M"
    people = lambda r: round(float(r["more_easy_commuters"]), -1)
    by = {(r["street"], r["rank"] != ""): r for r in top}
    assert {("S 1st St", True), ("W 24th St", True)} <= set(by), "the words under the table name these"
    lamar = by["N Lamar Blvd", False]
    rows = "\n".join(f"""            <tr class="align-top">
              <td class="py-3 pr-3"><a href="#{r["show"]}" data-show="{r["show"]}" class="font-semibold text-[var(--link)] underline underline-offset-2">{esc(r["street"])}</a><div class="text-[15px] text-[var(--muted-foreground)]">{esc(near(r["from"]))} to {esc(near(r["to"]))}, {float(r["miles"]):.{1 if float(r["miles"]) >= 1 else 2}f} miles. {place(r)}.</div><div class="text-[15px] text-[var(--muted-foreground)] sm:hidden">Missing: {gone(r)}</div></td>
              <td class="py-3 px-2 text-right whitespace-nowrap hidden sm:table-cell">{gone(r).capitalize()}</td>
              <td class="py-3 px-2 text-right tabular-nums whitespace-nowrap">{money(r["cost_musd"])}</td>
              <td class="py-3 pl-2 text-right tabular-nums whitespace-nowrap font-semibold" style="color:var(--success)">+{people(r):,.0f}</td>
            </tr>""" for r in top)
    return f"""    <!-- Good projects the City's AAA map leaves out (research/off_aaa_map.csv) -->
    <section id="not-on-aaa" class="smap pt-10 border-t border-[var(--border)] space-y-5 scroll-mt-20">
      <div class="space-y-2 max-w-[68ch]">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Good projects missing from the City's AAA map</h2>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
          The City plans its next bike projects from its All Ages and Abilities (AAA) map. Of our {n_all} projects, {n_all - len(on_list)} are mostly or fully on it. The streets below are in the Bike Plan and would serve hundreds of commuters, but are largely missing from the AAA map, making them easy to overlook. <strong class="text-[var(--foreground)]">We recommend adding them.</strong>
        </p>
      </div>
      <table class="w-full text-base border-collapse">
        <thead>
          <tr class="border-b border-[var(--border)] text-left text-[15px] text-[var(--muted-foreground)]">
            <th class="py-2 pr-3 font-medium">Street</th>
            <th class="py-2 px-2 text-right font-medium hidden sm:table-cell">Missing from the map</th>
            <th class="py-2 px-2 text-right font-medium">Cost</th>
            <th class="py-2 pl-2 text-right font-medium">Commuters</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-[var(--border)]">
{rows}
        </tbody>
      </table>
      <div class="space-y-3 text-base text-[var(--muted-foreground)] leading-relaxed max-w-[68ch]">
        <p><strong class="text-[var(--foreground)]">South 1st</strong> is the clearest case: it is cheap, and it helps the most people. Much of South 1st south of Live Oak is on the AAA map, but the part that reaches the river is not. South 5th, a few blocks west, is on the map, but it does not replace South 1st. Even with South 5th built first, South 1st would help about {round(S1_BESIDE_S5, -1)} more commuters.</p>
        <p><strong class="text-[var(--foreground)]">West 24th</strong> is on the map only at its west end, near Windsor. The rest of the way to Guadalupe is missing. The City once had a bond project here and cancelled it.</p>
        <p><strong class="text-[var(--foreground)]">North Lamar</strong>, from West 34th up to where Guadalupe joins it, costs far more: {money(lamar["cost_musd"])}, because the bike path has to go behind the curb. It is still worth putting on the map. It would help about {people(lamar):,.0f} more commuters, and none of it is on the AAA map today.</p>
        <p class="text-[15px]">Monroe, a Neighborhood Bikeway, is missing too. State highways are not in this table, because TxDOT plans those. To see every project on our list that is mostly missing, including the small ones, pick "Missing from the AAA map" in the <a href="#project-list" class="text-[var(--link)] underline underline-offset-2">full list</a>.</p>
      </div>
    </section>

"""


def build_spending_plan() -> None:
    js = (DOCS / "spending-map/data.js").read_text(encoding="utf-8")         # how each project would be built, from scripts/20_build_spending_map.py
    on_map = json.loads(js[js.index("{"):js.rindex("}") + 1])
    on_map["paidCount"] = len(on_map["paid"])
    with (RESEARCH / "funded_projects.csv").open(encoding="utf-8") as fh:
        paid_units = {u for r in csv.DictReader(fh) for u in r["units"].split()}
    no = no_diet()
    busy_units = {str(u) for u in no.index[no != ""]}                        # too busy for the road diet the older list assumed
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
        r["city"], r["proj"] = x.get("cp", ""), x.get("cn") or r["proj"]     # the City's 2026 mobility plan
        r["aaa"] = x.get("na", "")                                           # how much of it the City's AAA map leaves out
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
                    "paid": bool(paid_units & set(r["units"].split())),
                    "hi": bool(busy_units & set(r["units"].split())) and "behind curb" not in r["treatment"],
                }
            )

    with (RESEARCH / "one_list_added.csv").open(encoding="utf-8") as fh:
        n_new = sum(1 for _ in csv.DictReader(fh))
    high = on_map["high"]                                                      # most commuters first, the order the maps number them in
    assert [h["n"] for h in high] == sorted((h["n"] for h in high), reverse=True)
    dist = pd.read_parquet(ROOT / "data/outputs/packages/buildability/units_buildability.parquet", columns=["council_district"])["council_district"].dropna().astype(int)
    with (RESEARCH / "high_cost_projects.csv").open(encoding="utf-8") as fh:
        high_dist = ["/".join(str(d) for d in sorted(set(dist.reindex([int(u) for u in r["units"].split()]).dropna().astype(int)) - {0})) for r in csv.DictReader(fh)]
    high_rows = [{"n": i, "high": True, "nb": False, "name": h["s"], "from": h["a"], "to": h["b"], "mi": h["m"], "cost": h["c"], "comm": h["n"], "y": "off", "dist": d, "near": h["near"],
                  "how": "A separate path behind the curb", "note": f"Lanes in the street would cost about ${0.6 * h['m']:.1f}M, if they fit", "city": h.get("cp", ""), "aaa": h.get("na", ""), "proj": "", "tx": 0}
                 for i, (h, d) in enumerate(zip(high, high_dist, strict=True), 1)]
    data_json = json.dumps({"one": one_rows, "high": high_rows, "lane40": lane40_rows}, separators=(",", ":"))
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
                      "share": f"{on_map['start'] + 100 * gain(budget) / COMMUTERS:.0f}%",
                      "nbNames": [f"All {n_nb} Neighborhood Bikeways included"] if budget == 999 else [f"{r['name']} (#{r['rk']})" for r in q if r["nb"]]}
    bar = lambda label, val, color, note: {"label": label, "val": round(val, -2), "color": f"var(--chart-{color})", "note": note}
    compare = {
        b: [
            bar("Combined Priority Plan (Protected Lanes + Neighborhood Bikeways)", gain(b), 2, f"{lanes_in(b)} protected-lane gaps + {len(upto(b)) - lanes_in(b)} Neighborhood Bikeways"),
            bar("Protected lanes + bikeways, without short connector gaps", OTHER_PLANS["merged"][b], 1, f"Excludes {n_new} short arterial connectors added in the combined run"),
            bar("Protected-lane $40M list alone" + (f" (${LANES_COST:.1f}M, without funded or high-cost streets)" if b == 40 else ""), OTHER_PLANS["lanes"][b], 3, "First $15M in its own order" if b == 15 else "Beats random segments by ~18x, but trails the mixed plan"),
            bar(f"All {n_nb} Neighborhood Bikeways alone (${nb_cost:.1f}M)", OTHER_PLANS["bikeways"][b], 5, "Strongest when paired with arterial gap closures" if b == 15 else f"All {n_nb} corridors complete at ${nb_cost:.1f}M"),
        ]
        for b in (15, 40)
    }
    always = [r for r in one_rows if r["t20"] == 6]
    kinds = {k: [r for r in one_rows if r["y"] == k] for k in ("in", "off", "nb")}
    said = {k: f"{len(q)} projects, {sum(r['mi'] for r in q):.0f} miles, ${sum(r['cost'] for r in q):.0f}M" for k, q in kinds.items()}
    near, part = [h["s"] for h in high if h["near"] == 1], [h["s"] for h in high if h["near"] == 2]
    assert set(near) == {"Metric Blvd", "W Oltorf St", "W MLK Jr Blvd", "E MLK Jr Blvd"} and set(part) == {"Menchaca Rd", "S 1st St", "E Stassney Ln"}, (near, part)          # named in the text below
    lamar = next(h for h in high if h["s"] == "N Lamar Blvd")
    s5 = next(r for r in one_rows if r["name"] == "South 5th")
    report = {r["name"]: {"href": "south-5th/" if r["name"] == "South 5th" else f"bikeways/{slug(r['name'])}.html", "text": "Report &rarr;"} for r in nbs}

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="Top-priority spending plan for Austin's bike network: {n_lane} protected bike lane gaps and {n_nb} Neighborhood Bikeways ranked together by commuters reached per dollar." />
  <title>Austin Bike Gaps: Spending Details</title>
{SHARED_STYLES_AND_THEME}
  <link href="spending-map/map.css?v=3" rel="stylesheet" />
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
          Pairing <strong class="text-[var(--foreground)]">protected bike lane gap closures</strong> with <strong class="text-[var(--foreground)]">Neighborhood Bikeways</strong> reaches roughly <strong class="text-[var(--foreground)]">{round(gain(15), -3):,} more Austin commuters for $15M</strong>, beating ${LANES_COST:.1f}M spent on protected lanes alone (about {round(OTHER_PLANS['lanes'][40], -2):,} commuters). This is the full list behind the <a href="index.html" class="text-[var(--link)] underline underline-offset-2">spending map</a>.
        </p>
      </div>

      <!-- Compact Take-Home Strip -->
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-4 border-y border-[var(--border)] py-4 text-sm">
        <div>
          <div class="font-semibold text-[var(--foreground)]">Mix both tools early</div>
          <p class="text-xs text-[var(--muted-foreground)] mt-0.5 leading-relaxed">Fix short arterial pinch points with protected lanes, and open long parallel corridors with Neighborhood Bikeways.</p>
        </div>
        <div>
          <div class="font-semibold text-[var(--foreground)]">The first $15M goes furthest</div>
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
          <button type="button" id="paid" class="smap-switch" role="switch" aria-checked="false" aria-describedby="paidNote"><i></i><span>Show funded or in-progress projects</span></button>
          <p id="paidNote" class="text-[15px] text-[var(--muted-foreground)] leading-snug"></p>
        </div>
        <div>
          <div class="smap-frame">
            <svg id="map" class="sm" data-mode="type" tabindex="0" role="application" aria-label="Map of Austin with every project colored by how it would be built. Dashed lines are high-cost, high-impact projects that are not on the list. Arrow keys move, plus and minus zoom."></svg>
            <div class="smap-zoom"><button type="button" id="zin" aria-label="Zoom in">+</button><button type="button" id="zout" aria-label="Zoom out">&minus;</button></div>
            <div class="smap-osm">&copy; OpenStreetMap contributors</div>
          </div>
          <div id="info" class="smap-info" aria-live="polite"></div>
        </div>
      </div>
    </section>

{funded_section(on_map, len(upto(15)))}    <!-- Need against cost: where the 300 worst gaps stand -->
    <section id="missing" class="smap pt-10 border-t border-[var(--border)] space-y-4 scroll-mt-20">
      <div class="space-y-2 max-w-[68ch]">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Where the 300 worst gaps stand</h2>
        <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
          The <a href="map.html" class="text-[var(--link)] underline underline-offset-2">gap map</a> ranks streets by need alone; this plan factors in construction cost, so about a quarter of the 300 worst gaps make the spending list.
        </p>
      </div>
      <div id="stack" class="smap-stack" role="img"></div>
      <ul id="stackKey" class="smap-stack-key"></ul>
      <p class="max-w-[68ch] text-sm text-[var(--muted-foreground)] leading-relaxed">
        For example, <strong class="text-[var(--foreground)]">North Lamar (Triangle to W 34th)</strong> needs a $7.3M off-street path for 1.3 miles, so those dollars reach more commuters elsewhere (<a href="#SEG-0378" data-show="SEG-0378" class="text-[var(--link)] underline underline-offset-2">see it on the map</a>). Tap any street on the <a href="map.html" class="text-[var(--link)] underline underline-offset-2">gap map</a> to see why it made or missed the list.
      </p>
    </section>

    <!-- Interactive Budget Explorer -->
    <section class="pt-10 border-t border-[var(--border)] space-y-6">
      <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div class="space-y-1.5 max-w-[60ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Explore impact by budget tier</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            Select a cumulative budget to see how many projects, miles, Neighborhood Bikeways, and commuters it reaches. The starting point is {on_map["start"]:.1f}% of commutes &le; 5 mi, with everything finished, under construction or <a href="#funded" class="text-[var(--link)] hover:underline">likely funded already</a> in place.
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
            {words[len(nb15)]} Neighborhood Bikeways ({joined([f'<strong class="text-[var(--foreground)]">{called(r)}</strong> (#{r["rk"]})' for r in nb15])}) earn spots in the first ${10 if nb15[-1]["cum"] <= 10 else 15}M alongside Austin's highest-return arterial gap closures.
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

{aaa_section(n_all)}    <!-- Full Searchable Project List -->
    <section id="project-list" class="smap pt-10 border-t border-[var(--border)] space-y-5 scroll-mt-20">
      <div class="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div class="space-y-1.5 max-w-[62ch]">
          <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Full ranked project list</h2>
          <p class="text-sm text-[var(--muted-foreground)]">
            The {n_all} projects on our list come first, in the order we would build them. The {len(high)} high-cost, high-impact projects come last, <strong class="text-[var(--foreground)]">in orange</strong>. Each would help at least 100 commuters, but needs a path behind the curb at about ten times the price. Sort by most people to see where they would land on impact alone.
          </p>
        </div>
        <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-xs sm:text-sm shrink-0 self-start" role="group" aria-label="List mode">
          <button type="button" data-list="one" class="list-btn px-3 py-1.5 font-medium nav-tr">All projects ({n_all + len(high)})</button>
          <button type="button" data-list="lane40" class="list-btn px-3 py-1.5 font-medium nav-tr">Protected lanes $40M ({len(lane40_rows)})</button>
        </div>
      </div>

      <div id="high-cost" class="flex flex-col sm:flex-row sm:flex-wrap sm:items-end gap-x-8 gap-y-3 scroll-mt-20">
        <div>
          <div id="sortLabel" class="text-[15px] font-semibold mb-1.5">Sort by</div>
          <div id="sortBy" class="smap-steps" style="grid-template-columns:repeat(2,minmax(0,1fr));width:min(320px,calc(100vw - 32px))" role="group" aria-labelledby="sortLabel"><button type="button" data-by="per" aria-pressed="true">Most per dollar</button><button type="button" data-by="comm" aria-pressed="false">Most people</button></div>
        </div>
        <button type="button" id="highOnly" class="smap-switch" style="width:auto" role="switch" aria-checked="false"><i></i><span>Show only high-cost, high-impact projects</span></button>
      </div>

      <!-- Filter Bar -->
      <div class="flex flex-wrap items-center gap-2.5 bg-[var(--card)] border border-[var(--border)] rounded-md p-3 text-sm">
        <input id="searchInput" type="search" placeholder="Search street, cross-street, or City project..." aria-label="Search projects" class="flex-1 min-w-[200px] bg-[var(--background)] border border-[var(--border)] rounded-md px-3 py-1.5 text-sm text-[var(--foreground)]" />
        <select id="capFilter" aria-label="Filter by budget cap" class="bg-[var(--background)] border border-[var(--border)] rounded-md px-2.5 py-1.5 text-sm text-[var(--foreground)]">
          <option value="5">First $5M</option>
          <option value="10">First $10M</option>
          <option value="15">First $15M (Phase 1)</option>
          <option value="25">First $25M</option>
          <option value="40">First $40M</option>
          <option value="999" selected>Any budget</option>
        </select>
        <select id="typeFilter" aria-label="Filter by facility type" class="bg-[var(--background)] border border-[var(--border)] rounded-md px-2.5 py-1.5 text-sm text-[var(--foreground)]">
          <option value="all">All types</option>
          <option value="in">Fits in the street</option>
          <option value="off">Path off the street</option>
          <option value="nb">Neighborhood Bikeways</option>
          <option value="city">City plan or study, no money</option>
          <option value="aaa">Missing from the AAA map</option>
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
          <a href="data/high_cost_projects.csv" class="text-[var(--link)] hover:underline font-semibold">Download high-cost list (CSV) &darr;</a>
          <a href="data/first_40M_list.csv" class="text-[var(--link)] hover:underline font-semibold">Download $40M lane list (CSV) &darr;</a>
        </div>
      </div>
      <details id="high-notes" class="border-b border-[var(--border)] pb-3">
        <summary class="cursor-pointer min-h-[44px] flex items-center text-base font-semibold">About the high-cost projects and the borderline ones</summary>
        <div class="space-y-3 pt-1 text-base text-[var(--muted-foreground)] leading-relaxed max-w-[68ch]">
          <p>They are numbered by how many commuters each would help, the same numbers as on the maps. Each would make the first $40M of our list if it fit in the street.</p>
          <p>We count each project's commuters with the ones ahead of it on the list already built, and the high-cost ones with the first $15M built. So treat small differences between projects as ties.</p>
          <p><strong class="text-[var(--foreground)]">North Lamar</strong> is high cost between {esc(lamar["a"])} and {esc(lamar["b"])}. It carries about 26,000 to 34,000 cars a day with no spare width, so the bike path has to go behind the curb. That is ${lamar["c"]:.1f}M for {lamar["m"]:.1f} miles, against about ${0.6 * lamar["m"]:.1f}M for lanes in the street. North of there, up to Crestview, we hold North Lamar back because light rail will rebuild it.</p>
          <p><strong class="text-[var(--foreground)]">Borderline:</strong> Four of these come close to fitting in the street, for about a tenth of the price. West Oltorf is 40 feet wide with four car lanes. Going to two car lanes and a turn lane would leave about 10 feet. We ask for 14, a protected lane on each side, but 10 is enough for a two-way bike lane on one side. Metric has the room, but the car lanes that stay would be slightly busier than our limit. On West MLK and most of East MLK, a two-way bike lane on one side would fit if the car lanes were narrower.</p>
          <p>Parts of Menchaca, South 1st and East Stassney are borderline too. They have room for a road diet, but more cars than we count on for one. A traffic study could settle it.</p>
          <p><strong class="text-[var(--foreground)]">Far West</strong>, from Hart to MoPac, is on the list because it has a right-turn lane along both curbs. Those can become the bike lanes, and all four through lanes stay. That costs about $0.3M, against $3.2M for a path behind the curb.</p>
        </div>
      </details>
    </section>

    <!-- Five Complementary Strategies -->
    <section class="pt-10 border-t border-[var(--border)] space-y-8">
      <div class="space-y-2 max-w-[65ch]">
        <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Five broader strategies worth pairing with the list</h2>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
          Beyond funding projects strictly in citywide rank order, the same network model points to five practical strategies, from finishing one central neighborhood network at a time to adding bike lanes during scheduled street repaving.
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
            Targeted half closures on South 5th (about $0.1M&ndash;$0.3M) deliver roughly 40% of the corridor's benefit (about 590 commuters) at quick-build cost before any curb reconstruction.
          </p>
          <a href="south-5th/" class="inline-block text-sm font-semibold text-[var(--link)] hover:underline">Test South 5th diverter options &rarr;</a>
        </div>
        <div class="border-t-2 pt-4 space-y-2" style="border-color:var(--chart-1)">
          <h3 class="text-base font-semibold text-[var(--foreground)]">3. Add protected lanes during scheduled street repaving</h3>
          <p class="text-sm text-[var(--muted-foreground)] leading-relaxed">
            City paving schedules for FY 2025&ndash;2027 overlap roughly <strong class="text-[var(--foreground)]">30 miles</strong> of high-stress Bike Plan streets, including listed sections of East Oltorf, West 12th (Colorado to North Lamar), Meadow Lake, and Ridgeline. Coordinating striping with resurfacing dramatically cuts standalone installation costs.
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
            Two campus-adjacent Neighborhood Bikeways (San Jacinto to Hemphill Park and 21st Street / Clyde Littlefield / Manor, 3.6 miles, about $0.8M) would open easy routes for about 555 commuters today (about 290 after the first $15M), pending university partnership.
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
              The <a href="evaluation.html" class="text-[var(--link)] hover:underline">Bike Plan &amp; Gaps</a> report scores all 1,219 high-stress street segments by need without price tags. Here, we price each stretch and rank projects by <strong class="text-[var(--foreground)]">comfort gained per dollar</strong>, keeping connected stretches together when two links open a route as a pair.
            </div>
            <div>
              <div class="font-semibold text-[var(--foreground)] mb-1">2. Uses a construction-only baseline</div>
              Only ~1% of "Active" City design entries list a completion date. Rather than assuming design studies will be built soon, this plan counts <strong class="text-[var(--foreground)]">only finished bikeways and active construction</strong> as already built, so stalled corridors are judged alongside unfunded ones. The one exception is <a href="#funded" class="text-[var(--link)] hover:underline">City projects that likely have money</a>. Those are left off the list and counted as built.
            </div>
            <div>
              <div class="font-semibold text-[var(--foreground)] mb-1">3. Pairs arterial lanes with Neighborhood Bikeways</div>
              Protected lanes close irreplaceable arterial bottlenecks (bridges, short commercial gaps), while <a href="neighborhood-bikeways.html" class="text-[var(--link)] hover:underline">Neighborhood Bikeways</a> open long parallel residential routes for much less per mile. Ranking both together lets each tool work where it fits best.
            </div>
          </div>
        </details>
{city_2026(one_rows, on_map)}        <details class="py-3.5">
          <summary class="flex items-center justify-between gap-3 font-semibold text-[var(--foreground)] hover:text-[var(--primary)] nav-tr select-none">
            <span>Limitations, exclusions &amp; sensitivity checks</span>
            <span class="chev text-[var(--muted-foreground)]">&rsaquo;</span>
          </summary>
          <div class="mt-3 grid grid-cols-1 md:grid-cols-2 gap-6 text-sm text-[var(--muted-foreground)] leading-relaxed">
            <ul class="list-disc pl-5 space-y-2">
              <li><strong class="text-[var(--foreground)]">Planning-level costs:</strong> Budgets use typical Austin per-mile unit costs rather than block-level engineering bids. Re-running the $40M list with high-end costs across every project still retains <strong>75%</strong> of the access gain; banning all road diets (building off-street paths instead) retains <strong>64%</strong>.</li>
              <li><strong class="text-[var(--foreground)]">Desktop verification only:</strong> Every top-ranked segment and all {n_new} added connector gaps were checked against City bikeway maps and project records, but none has been inspected on the ground yet.</li>
            </ul>
            <ul class="list-disc pl-5 space-y-2">
              <li><strong class="text-[var(--foreground)]">Exclusions:</strong> Private Domain streets (Kramer Ln, Esperanza Crossing) and ~18 miles that Project Connect light rail or I-35 reconstruction will rebuild are omitted so near-term bike dollars are not torn up. That includes Guadalupe up to North Lamar, and North Lamar from there to Crestview, the line's first planned extension. North Lamar south of Guadalupe stays in. The <a href="#funded" class="text-[var(--link)] hover:underline">{len(on_map["paid"])} City projects that likely have money already</a> are also left out, and so are freeway frontage roads, like East Anderson beside US 183, because TxDOT plans those.</li>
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
    let sortBy = "per";          // "per": our list in order, then the high-cost projects by commuters per dollar. "comm": most commuters first
    let highOnly = false;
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
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Added beyond funded projects</div>
        </div>
        <div class="py-4 sm:px-5">
          <div class="text-xs font-medium text-[var(--muted-foreground)]">Additional easy commuters</div>
          <div class="text-[1.6rem] font-bold tabular-nums leading-tight mt-1" style="color:var(--success)">+${{t.comm.toLocaleString()}}</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Commutes &le; 5 mi (&le; 30% perceived detour)</div>
        </div>
        <div class="py-4 sm:pl-5">
          <div class="text-xs font-medium text-[var(--muted-foreground)]">Easy commute share</div>
          <div class="text-[1.6rem] font-bold tabular-nums leading-tight mt-1">${{t.share}}</div>
          <div class="text-xs text-[var(--muted-foreground)] mt-0.5">Up from {on_map["start"]:.1f}% with funded City projects</div>
        </div>`;
      document.getElementById("tierBikeways").innerHTML = t.nbNames.length
        ? `<strong class="text-[var(--foreground)]">Neighborhood Bikeways included by ${{t.label}}:</strong> ${{t.nbNames.join(", ")}}.`
        : `<strong class="text-[var(--foreground)]">Neighborhood Bikeways included by ${{t.label}}:</strong> None yet (all projects at this tier are short protected-lane gaps).`;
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
      for (const v of ["nb", "aaa"]) {{
        typeSel.querySelector(`[value="${{v}}"]`).disabled = !isOne;
        if (!isOne && typeSel.value === v) typeSel.value = "all";
      }}
      document.getElementById("thComm").textContent = isOne ? "+Commuters" : "Status";

      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const cap = parseFloat(document.getElementById("capFilter").value);
      const tf = typeSel.value;
      const df = document.getElementById("distFilter").value;

      const only = isOne && highOnly;
      document.getElementById("high-cost").style.display = isOne ? "" : "none";
      document.getElementById("capFilter").disabled = only;
      document.getElementById("highOnly").setAttribute("aria-checked", only);
      document.querySelectorAll("#sortBy button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.by === sortBy));
      const perM = (r) => r.comm / r.cost;
      const src = !isOne ? SPEND_DATA.lane40 : only ? [...SPEND_DATA.high] : [...SPEND_DATA.one, ...SPEND_DATA.high];
      if (isOne) src.sort(sortBy === "comm" ? (a, b) => b.comm - a.comm : (a, b) => (a.high ? 1 : 0) - (b.high ? 1 : 0) || (a.high ? perM(b) - perM(a) : a.rk - b.rk));
      const filtered = src.filter((r) => {{
        if (!only && (r.high ? cap < 999 : r.cum > cap + 0.01)) return false;
        if (tf === "city" ? !r.city : tf === "aaa" ? !r.aaa : tf !== "all" && r.y !== tf) return false;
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
        const badge = r.high
          ? `<span class="inline-flex items-start gap-1.5 text-[13px] font-semibold leading-tight"><i class="shrink-0 w-3 h-3 mt-px rounded-[3px]" style="background:repeating-linear-gradient(90deg,var(--sm-high) 0 3px,transparent 3px 5px)"></i><span>High cost<span class="sm:block font-normal"><span class="sm:hidden">, </span>path off the street</span></span></span>`
          : `<span class="inline-flex items-center gap-1.5 text-[13px] font-semibold leading-tight"><i class="shrink-0 w-3 h-3 rounded-[3px]" style="background:var(--sm-${{color}})"></i>${{kind}}</span>`;
        const col7 = isOne
          ? `<span class="font-semibold" style="color:${{r.comm >= 300 ? "var(--success)" : "var(--foreground)"}}">+${{r.comm.toLocaleString()}}</span>`
          : r.paid ? `<span class="text-xs font-semibold text-[var(--foreground)]">Likely funded</span>` : r.hi ? `<span class="text-xs font-semibold text-[var(--foreground)]">Now high cost</span>` : (r.proj ? `<span class="text-xs text-[var(--link)]">Active City</span>` : `<span class="text-xs text-[var(--muted-foreground)]">Unfunded</span>`);
        const extra = [];
        if (r.near) extra.push(`<strong class="font-semibold text-[var(--foreground)]">${{r.near === 1 ? "Borderline" : "Partly borderline"}}</strong>`);
        if (r.aaa) extra.push(`<strong class="font-semibold text-[var(--foreground)]">${{esc(r.aaa)}}</strong>`);
        if (r.city) extra.push(`<span class="text-[var(--foreground)]">${{esc(r.city)}}</span>`);
        else if (r.proj) extra.push(`${{isOne ? "Active in the City's tracker, but not on its 2026 plan" : "Active City project"}}: ${{esc(r.proj)}}`);
        if (r.note) extra.push(esc(r.note));
        if (r.tx > 0) extra.push(`${{Math.round(r.tx * 100)}}% TxDOT roadway`);
        const linkHtml = r.nb && NB_LINK[r.name]
          ? ` <a href="${{NB_LINK[r.name].href}}" class="text-[var(--link)] hover:underline font-medium whitespace-nowrap">${{NB_LINK[r.name].text}}</a>`
          : "";
        return `
          <tr class="nav-tr align-top ${{r.high ? "high-row" : "hover:bg-[var(--card)]"}}">
            <td class="py-2.5 pl-2 pr-2 tabular-nums font-semibold text-[var(--muted-foreground)]">${{r.high ? `<span class="high-num" title="High-cost project ${{r.n}}">${{r.n}}</span>` : r.rk}}</td>
            <td class="py-2.5 px-2 min-w-[180px]">
              <div class="font-semibold text-[var(--foreground)]">${{r.high ? `<a href="#high-${{r.n}}" data-high="${{r.n - 1}}" class="text-[var(--link)] hover:underline" title="See it on the map">${{esc(r.name)}}</a>` : isOne ? `<a href="index.html#p${{r.rk}}" class="text-[var(--link)] hover:underline" title="See it on the map">${{esc(r.name)}}</a>` : esc(r.name)}}</div>
              <div class="text-xs text-[var(--muted-foreground)]">${{esc(r.from)}} &rarr; ${{esc(r.to)}}</div>
            </td>
            <td class="py-2.5 px-2">${{badge}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap" data-unit=" mi">${{r.mi.toFixed(2)}}</td>
            <td class="py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${{fmtM(r.cost)}}</td>
            <td class="total py-2.5 px-2 text-right tabular-nums whitespace-nowrap font-medium">${{r.high ? "&mdash;" : fmtM(r.cum)}}</td>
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
    document.getElementById("sortBy").addEventListener("click", (e) => {{
      const b = e.target.closest("button");
      if (b) {{ sortBy = b.dataset.by; expanded = false; renderTable(); }}
    }});
    const showHighOnly = (on) => {{ highOnly = on; sortBy = on ? "comm" : "per"; expanded = false; renderTable(); }};
    document.getElementById("highOnly").addEventListener("click", () => showHighOnly(!highOnly));
    document.getElementById("showAllBtn").addEventListener("click", () => {{ expanded = true; renderTable(); }});

    renderTier();
    renderCompare();
    renderNbLand();
    showHighOnly(location.hash === "#high-cost");
  }})();
  </script>
  <script src="spending-map/data.js?v=4"></script>
  <script src="spending-map/map.js?v=4"></script>
  <script>
  document.getElementById("projBody").addEventListener("click", (e) => {{
    const a = e.target.closest("a[data-high]");
    if (!a) return;
    e.preventDefault();
    SpendingMap.pick({{ k: "h", i: Number(a.dataset.high) }}, true);
    document.getElementById("map").scrollIntoView({{ block: "start" }});
  }});
  document.querySelectorAll("a[data-paid]").forEach((a) => a.addEventListener("click", (e) => {{
    e.preventDefault();
    SpendingMap.pick({{ k: "f", i: Number(a.dataset.paid) }}, true);
    document.getElementById("map").scrollIntoView({{ block: "start" }});
  }}));
  document.addEventListener("DOMContentLoaded",function(){{if(window.syncThemeIcon)window.syncThemeIcon();}});
  </script>
</body>
</html>
"""
    (DOCS / "spending-plan.html").write_text(html, encoding="utf-8")
    shutil.copy2(RESEARCH / "one_list.csv", DOCS_DATA / "one_list.csv")
    shutil.copy2(RESEARCH / "high_cost_projects.csv", DOCS_DATA / "high_cost_projects.csv")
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
    """The citywide background for the landing map, and a function that puts longitude and latitude on it."""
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

    return backdrop, project


# Pieces of the bikeways landing page and of the page for each route. The scripts are docs/bikeways/landing.js and report.js.
BIKEWAYS_LANDING = r"""  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-8 sm:py-10 space-y-10">

    <!-- Compact Framing Intro -->
    <div class="space-y-3 max-w-[70ch]">
      <h1 class="text-[1.75rem] sm:text-[2.35rem] font-bold tracking-[-0.025em] leading-[1.12] text-[var(--foreground)]">
        Calming Austin's residential streets into Neighborhood Bikeways
      </h1>
      <p class="text-base text-[var(--muted-foreground)] leading-relaxed">
        We screened over 600 residential corridors to find Austin's @@N@@ highest-impact Neighborhood Bikeways, then modeled traffic calming block by block on all @@nine@@ of them. Each has a report with a traffic map, a few designs to compare and our pick.
      </p>
      <p class="text-base leading-relaxed border-l-4 pl-4" style="border-color:#0072b2">
        <strong>Start with South 5th.</strong> On its own it would give about @@TOP@@ more commuters an easy ride. The next best route would help @@NEXT@@. It is also the only one of the @@nine@@ that is on the City's 2026 mobility plan from end to end. <a href="south-5th/" class="font-semibold text-[var(--link)] underline underline-offset-2">See the South 5th report</a>
      </p>
    </div>

    <!-- STAGE 3: ALL CORRIDORS (CITYWIDE OVERVIEW MAP & FULL INDEX) -->
    <section aria-label="All @@N@@ routes" class="space-y-10">
      <div class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-3">
          <div class="space-y-1">
            <h2 class="text-[1.375rem] font-bold tracking-[-0.02em]">Citywide map: all @@N@@ priority Neighborhood Bikeways (@@MILES@@ miles)</h2>
            <p class="text-sm text-[var(--muted-foreground)]">
              Together, these @@N@@ routes cost about $@@COST@@M at planning scale and open direct low-stress commutes for about @@ALONE@@ more riders, or up to about @@PAIRED@@ when paired with arterial protected-lane gaps. Tap any route to see it, then open its report.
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
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#0072b2"></span>South 5th, the one to start with</span>
          <span class="inline-flex items-center gap-2"><span class="w-5 h-1.5 rounded inline-block" style="background:#009e73"></span>The other routes</span>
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
          <strong class="text-[var(--foreground)]">16-mile cross-town spine opportunity:</strong> Linking <em>Medical Parkway &amp; Woodrow</em>, the <em>Shoal Creek Trail</em>, the <em>Pfluger Bridge</em>, <em>Bluebonnet &amp; Clawson</em>, and <em>Merriwood &amp; Lunar</em> creates a continuous 16-mile north&ndash;south route from Crestview to Dittmar. More than half already exists; finishing the remaining connectors beyond the @@N@@ corridors adds roughly $1.3M.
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
            <h3 class="text-sm font-semibold text-[var(--foreground)]">@@Nine@@ modeled corridors: miles over NACTO's 2,000 cars/day limit</h3>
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
            <li><strong class="text-[var(--foreground)]">Count traffic for one full week first:</strong> 2015 City counts and 2023 TxDOT estimates differ sharply (@@OVER15@@ mi over 2,000 in 2015 vs. @@OVER23@@ mi in 2023 across the @@nine@@ routes). Fresh counts show immediately whether speed cushions alone suffice.</li>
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

# The part of a report page that draws itself: designs, four numbers, chart and map. docs/bikeways/report.js fills it in.
REPORT_STYLE = """  <style>
    #chart { cursor: pointer; }
    #chart svg { display: block; max-width: 100%; }
    #chart text { font: 500 13px "IBM Plex Sans", Arial, sans-serif; fill: var(--muted-foreground); }
    #chart .st { font-weight: 700; fill: var(--foreground); }
    #chart .halo { paint-order: stroke; stroke: var(--background); stroke-width: 4px; }
    #chart .gr { stroke: var(--border); }
    #chart .bs { stroke: var(--muted-foreground); }
    #chart .lm { stroke: var(--foreground); stroke-width: 2; stroke-dasharray: 6 5; }
    #chart .off { fill: var(--muted-foreground); fill-opacity: .25; }
    #chart .on { fill: none; stroke: var(--foreground); stroke-width: 2.5; }
    .key { display: flex; flex-wrap: wrap; gap: 4px 18px; font-size: 14px; color: var(--muted-foreground); }
    .key span { display: inline-flex; align-items: center; gap: 7px; }
    .key i { display: inline-block; width: 20px; height: 8px; border-radius: 2px; }
    .key .lim { height: 0; border-top: 2px dashed var(--foreground); border-radius: 0; }
    .key .was { height: 13px; width: 12px; background: #c2410c; opacity: .3; }
    .key .lane { background: var(--primary); }
    .key .band { background: var(--primary); opacity: .35; height: 11px; }
    .key .stop { width: 10px; height: 10px; transform: rotate(45deg); background: #e2551f; }
    #map { touch-action: pan-y; }
    #map.z { touch-action: none; cursor: grab; }
    button:disabled { cursor: default; opacity: .45; }
    @media (max-width: 480px) { #blocks { font-size: 14px } #blocks th, #blocks td { padding-left: 6px; padding-right: 0 } #blocks thead th { font-size: 13px } #blocks th:first-child, #blocks td:first-child { padding-left: 0 } }
  </style>
"""

REPORT_TOOL = r"""      <div id="plan" class="space-y-6 scroll-mt-28">
        <div class="space-y-3">
          <div class="flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div id="opts" class="flex flex-wrap items-center gap-2 text-[15px]" role="group" aria-label="Design"></div>
            <div class="inline-flex rounded-md border border-[var(--border)] bg-[var(--background)] divide-x divide-[var(--border)] overflow-hidden text-[14px] shrink-0 self-start md:self-auto" role="group" aria-label="Which traffic counts">
              <button type="button" data-year="2015" class="px-3 min-h-[44px] font-medium nav-tr">2015 counts</button>
              <button type="button" data-year="recent" class="px-3 min-h-[44px] font-medium nav-tr">2023 estimates</button>
            </div>
          </div>
          <p id="desc" class="text-base leading-relaxed max-w-[70ch]" aria-live="polite"></p>
        </div>
        <div id="stats" class="grid grid-cols-2 lg:grid-cols-4 gap-5 pt-4 border-t-2 border-[var(--foreground)]" aria-live="polite"></div>
        <div class="space-y-2">
          <h2 class="text-lg font-bold">Cars a day on each block</h2>
          <div id="chartKey" class="key"></div>
          <div id="chart" class="min-h-[292px]"></div>
          <p id="chartRead" class="text-[15px] text-[var(--muted-foreground)] min-h-[1.5em]" aria-live="polite"></p>
        </div>
        <div id="mapBox" class="space-y-3 scroll-mt-28">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-lg font-bold">On the map</h2>
            <div class="flex flex-wrap gap-2 text-[15px]">
              <button type="button" id="change" class="px-3 min-h-[44px] rounded-md border font-medium nav-tr">Show change</button>
@@PHOTO@@            </div>
          </div>
          <div class="relative rounded-lg border border-[var(--border)] overflow-hidden bg-[var(--card)]">
            <canvas id="map" tabindex="0" class="w-full block" style="height:min(130vw,560px)" role="img" aria-label="Street map of the route and the blocks around it, with cars a day on each and where the closures go. The same numbers are in the table below."></canvas>
            <div class="absolute top-3 right-3 flex flex-col rounded-lg border border-[var(--border)] bg-[var(--background)] overflow-hidden">
              <button type="button" id="zin" class="w-11 h-11 hover:bg-[var(--card)] text-xl font-bold border-b border-[var(--border)]" aria-label="Zoom in">+</button>
              <button type="button" id="zout" class="w-11 h-11 hover:bg-[var(--card)] text-xl font-bold border-b border-[var(--border)]" aria-label="Zoom out">&minus;</button>
              <button type="button" id="zall" class="w-11 h-11 hover:bg-[var(--card)] text-[15px] font-semibold" aria-label="Show the whole route">&#8634;</button>
            </div>
          </div>
          <p id="status" role="status" class="text-[15px] text-[var(--muted-foreground)] empty:hidden">Loading the map</p>
          <div id="card" class="rounded-md border border-[var(--border)] bg-[var(--card)] px-4 py-3 text-[15px]" aria-live="polite" hidden></div>
          <div id="spots" class="flex flex-wrap gap-2 text-[15px] empty:hidden"></div>
          <div id="mapKey" class="key"></div>
          <p class="text-[15px] text-[var(--muted-foreground)]">Tap any street for its numbers. Zoom in to see the pieces drawn on the real curbs. Their exact spots are examples.</p>
        </div>
      </div>

"""

REPORT_KIT = r"""        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-[15px]">
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><g fill="#4b5250"><rect x="50" y="5" width="20" height="15" rx="2"/><rect x="50" y="24.5" width="20" height="15" rx="2"/><rect x="50" y="44" width="20" height="15" rx="2"/></g><path d="M52 8v9l7-4.5zM52 27.5v9l7-4.5zM52 47v9l7-4.5zM68 8v9l-7-4.5zM68 27.5v9l-7-4.5zM68 47v9l-7-4.5z" fill="#fff"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Speed cushions</div>
            <p class="text-[var(--muted-foreground)] leading-relaxed">Raised pads spaced ~300 ft apart that slow cars toward 20 mph while letting bikes and fire trucks pass smoothly. Cuts volume ~20%.</p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect x="46" y="34" width="28" height="22" rx="3" fill="#7c5a3c" stroke="#e2551f" stroke-width="2"/><rect x="42" y="57" width="36" height="7" fill="#009e73"/><g fill="#3f8f4f"><circle cx="53" cy="41" r="3.5"/><circle cx="61" cy="46" r="3.5"/><circle cx="68" cy="40" r="3.5"/><circle cx="55" cy="50" r="3"/><circle cx="67" cy="50" r="3"/></g><path d="M96 16H30M38 9l-9 7 9 7" fill="none" stroke="#fff" stroke-width="4"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Half closure</div>
            <p class="text-[var(--muted-foreground)] leading-relaxed">Planted curb island blocking cars from entering from one direction while allowing exit traffic, two-way bikes, and emergency vehicles.</p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect x="50" y="11" width="20" height="42" rx="3" fill="#ece6d6" stroke="#e2551f" stroke-width="2"/><rect x="44" width="32" height="9" fill="#009e73"/><rect x="44" y="55" width="32" height="9" fill="#009e73"/><circle cx="60" cy="24" r="3.5" fill="#e2551f"/><circle cx="60" cy="40" r="3.5" fill="#e2551f"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Full traffic diverter</div>
            <p class="text-[var(--muted-foreground)] leading-relaxed">Bikes and pedestrians roll straight through curb gaps while through cars turn back (with collapsible posts for fire trucks).</p>
          </div>
          <div class="border border-[var(--border)] rounded-md p-3.5 bg-[var(--card)] space-y-2">
            <svg viewBox="0 0 120 64" class="w-full h-auto rounded" aria-hidden="true"><rect width="120" height="64" fill="#c4c8c9"/><rect y="42" width="120" height="22" fill="#009e73"/><rect y="37" width="120" height="5" fill="#eef0ea"/><path d="M0 53h120" stroke="#fff" stroke-width="1.5" stroke-dasharray="8 7"/><path d="M0 18h120" stroke="#fff" stroke-width="2"/></svg>
            <div class="font-semibold text-[var(--foreground)]">Short protected lane</div>
            <p class="text-[var(--muted-foreground)] leading-relaxed">Physical separation on short high-volume stretches (like Del Curto) without diverting cars onto side streets.</p>
          </div>
        </div>
"""


def build_neighborhood_bikeways() -> None:
    backdrop, project = extract_austin_backdrop()
    gj = json.loads((RESEARCH / "greenways/routes.geojson").read_text(encoding="utf-8"))
    dropped = json.loads((RESEARCH / "greenways/dropped_routes.geojson").read_text(encoding="utf-8"))

    one_rank = {}
    with (RESEARCH / "one_list.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["kind"] == "quiet street":
                one_rank[r["name"]] = (int(r["rank"]), float(r["running_cost_musd"]), int(r["in_first_20M_tests"]))

    reports = json.loads((RESEARCH / "greenways/reports.json").read_text(encoding="utf-8"))   # the words on each report page
    detail_key = {w["route"]: key for key, w in reports.items()}

    routes = []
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
        dk = detail_key[p["name"]]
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
                "city": reports[dk].get("city", [""])[0],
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

    plans = [over_limit(r, reports[r["detail"]]) for r in routes]
    nb_payload = json.dumps({"backdrop": backdrop, "routes": routes, "plans": plans}, separators=(",", ":"))
    with (RESEARCH / "one_list.csv").open(encoding="utf-8") as fh:
        paired = sum(float(r["more_easy_commuters"]) for r in csv.DictReader(fh) if float(r["running_cost_musd"]) <= 15)
    fill = {"TOP": f"{routes[0]['comm']:,}", "NEXT": f"{max(r['comm'] for r in routes[1:]):,}", "N": len(routes), "MILES": f"{sum(r['mi'] for r in routes):.1f}", "COST": f"{sum(r['cost'] for r in routes):.1f}",
            "ALONE": f"{round(OTHER_PLANS['bikeways'][40], -2):,}", "PAIRED": f"{round(int(paired), -3):,}", "nine": WORDS[len(routes)].lower(), "Nine": WORDS[len(routes)],
            "OVER15": f"{sum(p['over2015'][0] for p in plans):.1f}", "OVER23": f"{sum(p['over2023'][0] for p in plans):.1f}"}
    body = BIKEWAYS_LANDING
    for k, v in fill.items():
        body = body.replace(f"@@{k}@@", str(v))
    assert "@@" not in body
    write_page(
        "neighborhood-bikeways.html", "Austin Bike Gaps: Neighborhood Bikeways",
        f"Map of Austin's {len(routes)} highest-impact Neighborhood Bikeways, led by South 5th Street, with a report and map for each route.",
        body, f"const NB_DATA = {nb_payload};", "gestures.js", "landing.js",
    )
    (DOCS / "bikeways").mkdir(exist_ok=True)
    for i, r in enumerate(routes + off_list):
        w, up = reports[r["detail"]], "../"
        page = {"key": r["detail"], "data": f"{up}bikeways/data/{r['detail']}/", "today": w["today"], "options": w["options"]} | ({"average": w["average"]} if "average" in w else {})
        south = r["detail"] == "south5th"
        write_page(
            r["href"] + ("index.html" if south else ""), f"Austin Bike Gaps: {w['name']} Neighborhood Bikeway",
            f"{w['name']} Neighborhood Bikeway: {w['limits']}. Cars a day block by block, designs compared, costs and what to build.",
            REPORT_STYLE + route_report(r, w, routes[i - 1], routes[(i + 1) % len(routes)], len(routes)), f"const ROUTE = {json.dumps(page, ensure_ascii=False, separators=(',', ':'))};",
            "street-map.js", *(["engine.js", "south-5th.js"] if south else []), "report.js",
        )
    for f in (DOCS / "bikeways").glob("*.html"):                     # a renamed route leaves no old page behind
        if f"bikeways/{f.name}" not in {r["href"] for r in routes + off_list} | {f"bikeways/{old}" for old in MOVED}:
            f.unlink()
    for old, new in MOVED.items():
        (DOCS / "bikeways" / old).write_text(f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="UTF-8" /><title>Moved</title><meta http-equiv="refresh" content="0; url={new}" /></head><body><a href="{new}">This page moved</a></body></html>\n', encoding="utf-8")
    for n, feat in enumerate(gj["features"], 1):
        feat["properties"]["order"] = n
    (DOCS_DATA / "neighborhood_bikeways.geojson").write_text(json.dumps(gj, ensure_ascii=False) + "\n", encoding="utf-8")


def over_limit(r: dict, w: dict) -> dict:
    """Miles of a route shared with more than 2,000 cars a day: today, with the simplest design and with the recommended one."""
    _, *plans = json.loads((DOCS / "bikeways/data" / r["detail"] / "plans.json").read_text(encoding="utf-8"))
    by = {p["key"]: p for p in plans}
    first, pick = w["options"][0], next(o for o in w["options"] if o.get("pick"))
    row = lambda y: [round(v, 2) for v in (by[first["key"]][y]["today"]["over_mi"], by[first["key"]][y]["grade"]["over_mi"], by[pick["key"]][y]["grade"]["over_mi"])]
    return {"key": r["detail"], "name": w["name"], "miles": round(by[pick["key"]]["2015"]["grade"]["miles"], 1), "over2015": row("2015"), "over2023": row("recent"), "first": first["btn"], "href": r["href"]}


def write_page(path: str, title: str, about: str, body: str, data: str, *scripts: str) -> None:
    up = "../" * path.count("/")
    footer = "\n".join(f'        <a href="{up}{h}" class="hover:text-[var(--foreground)] nav-tr">{t}</a>' for h, t in (
        ("index.html", "Spending Map"), ("evaluation.html", "Bike Plan"), ("map.html", "Gap Map"), ("neighborhood-bikeways.html", "Neighborhood Bikeways"), ("spending-plan.html", "Spending Details")) if h != path)
    tags = "\n".join(f'  <script src="{up}bikeways/{s}"></script>' for s in scripts)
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
{tags}
  <script>document.addEventListener("DOMContentLoaded",function(){{if(window.syncThemeIcon)window.syncThemeIcon();}});</script>
</body>
</html>
"""
    (DOCS / path).write_text(html, encoding="utf-8")
    print(f"[Build] Wrote docs/{path} ({len(html) / 1024:.1f} KB)")


def fold(name: str, inner: str, anchor: str = "") -> str:
    """One closed section; a page's sections sit together in one frame."""
    return f'''        <details{f' id="{anchor}"' if anchor else ""} class="scroll-mt-28">
          <summary class="px-4 sm:px-5 py-3 min-h-[52px] flex items-center justify-between gap-3 text-base font-semibold hover:text-[var(--link)] nav-tr">
            <span>{name}</span>
            <span class="chev text-xl text-[var(--muted-foreground)]" aria-hidden="true">&rsaquo;</span>
          </summary>
          <div class="px-4 sm:px-5 pb-5 space-y-3 text-base text-[var(--muted-foreground)] leading-relaxed">
{inner}
          </div>
        </details>
'''


def route_report(r: dict, w: dict, before: dict, after: dict, n: int) -> str:
    """The page of one bikeway. Words come from research/greenways/reports.json; docs/bikeways/report.js adds the modeled numbers."""
    def box(name: str, big: str, small: str) -> str:
        return (f'        <div>\n          <div class="text-[13px] font-medium text-[var(--muted-foreground)]">{name}</div>\n'
                f'          <div class="text-2xl font-extrabold tabular-nums mt-0.5">{big}</div>\n          <div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">{small}</div>\n        </div>')
    on, south = r["order"] is not None, r["detail"] == "south5th"   # on is False for a route we took off the list
    first = "" if not on else "in the first $15M" if r["spendCum"] <= 15 else "in the first $40M" if r["spendCum"] <= 40 else "after the first $40M"
    facts = "\n".join([
        box("Length", f"{r['mi']:.1f} mi", f"{r['miWork']:.1f} miles to build".replace("1.0 miles", "1 mile")),
        box("Planning cost", f"${r['cost']:.2f}M", "At the City's planning price"),
        box("New easy commutes", f"+{r['comm']:,}", "If built on its own" if on else "About half are riders who can now use Woodrow"),
        box("Place on the spending list", "None", "Taken off, see above") if not on else
        box("Place on the spending list", f"#{r['spendRank']}", f'{first[0].upper() + first[1:]}. <a href="../index.html#p{r["spendRank"]}" class="text-[var(--link)] underline underline-offset-2">See the map</a>'),
    ])
    listing = lambda rows: "\n".join(f"            <li>{esc(x)}</li>" for x in rows)
    section = lambda name, rows: (f'        <div class="space-y-2">\n          <h2 class="text-lg font-bold">{name}</h2>\n          <ul class="list-disc pl-5 space-y-1.5 text-[var(--muted-foreground)] leading-relaxed">\n{listing(rows)}\n          </ul>\n        </div>\n')
    price = "The designs price speed cushions at what Austin recently paid for them, well under the City's planning price used on the spending list." if not south else "The designs price only the closures. The City's planning price, used on the spending list, covers a full rebuild of the route."
    price += w.get("price", "")
    banner = "" if on else f"""      <div class="border-l-4 pl-4 max-w-[70ch] space-y-1.5" style="border-color:var(--warning)">
        <p class="text-base font-bold">We took this route off the list.</p>
        <p class="text-base leading-relaxed">{esc(r["catch"])} The plan below still works, but the money would do more on <a href="../neighborhood-bikeways.html" class="text-[var(--link)] underline underline-offset-2">the routes we kept</a>.</p>
      </div>
"""
    start = "" if "start" not in w else f"""      <div class="border-l-4 pl-4 max-w-[70ch] space-y-1.5" style="border-color:var(--primary)">
        <p class="text-base font-bold">{esc(w["start"][0])}</p>
        <p class="text-base leading-relaxed">{esc(w["start"][1])}</p>
      </div>
"""
    city = "" if "city" not in w else f"""      <div class="max-w-[70ch] space-y-1.5">
        <h2 class="text-lg font-bold">What the City plans here</h2>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed"><strong class="text-[var(--foreground)]">{esc(w["city"][0])}</strong> {esc(w["city"][1])}</p>
      </div>
"""
    more = dict(re.findall(r"<!-- (\w+): [^\n]* -->\n(.*?)(?=<!-- \w+: |\Z)", SOUTH_5TH.read_text(encoding="utf-8"), flags=re.S)) if south else {}
    extra = lambda key, name: fold(name, more[key].rstrip(), key) if south else ""
    tested = sum(o["key"] != "own" for o in w["options"])
    sure = f"""            <p>We built a traffic model of the streets around this route. Each car trip takes its quickest way, and the trips are set so today's numbers match City and state counts. Then we close or slow a street and let every trip find its way again. We use two sets of counts, from 2015 and 2023, because they differ a lot.</p>
            <p>{esc(w.get("sure", ""))}</p>
            <p>Treat single blocks as rough. Before building, count cars here for a full week.</p>"""
    folds = "".join([
        extra("why", "Why South 5th, and not another street"),
        extra("rush", "At rush hour, a car passes every 16 seconds"),
        fold(f"All {WORDS[tested].lower()} designs compared", '            <p>The dashed line is 2,000 cars a day. Tap a design to see it in the chart and on the map.</p>\n            <div id="compare" class="grid grid-cols-1 md:grid-cols-2 gap-3 text-[var(--foreground)]"></div>', "designs"),
        fold("Which streets get more cars", '            <div id="gains" class="space-y-3"></div>', "more-cars"),
        extra("look", "What the closures look like on the street"),
        extra("trial", "How to run the trial, and what to settle first"),
        extra("tradeoffs", "Trade-offs of three closures and of seven"),
        fold("Every block in numbers", '            <div id="blocks" class="overflow-x-auto text-[15px]"></div>', "blocks-table"),
        fold("How sure we are", more["sure"].rstrip() if south else sure, "how-sure"),
        "" if south else fold("What cushions, half closures, diverters and short lanes look like", REPORT_KIT.rstrip(), "toolkit"),
        extra("sources", "Sources"),
    ])
    link = lambda x, text, side: f'<a href="../{x["href"]}" class="inline-flex items-center min-h-[44px] font-semibold text-[var(--link)] hover:underline {side}">{text}</a>'
    photo = '              <button type="button" id="photo" class="px-3 min-h-[44px] rounded-md border font-medium nav-tr">Aerial photo</button>\n' if south else ""
    return f"""  <div class="bg-[var(--card)] border-b border-[var(--border)]">
    <div class="max-w-5xl mx-auto px-4 sm:px-8 flex flex-wrap items-center gap-x-4 text-[15px]">
      <a href="../neighborhood-bikeways.html" class="inline-flex items-center min-h-[44px] font-semibold text-[var(--link)] hover:underline">&larr; All {n} bikeways</a>
      <span class="text-[var(--muted-foreground)]">{f"Route {r['order']} of {n}" if on else "Not on our list"}</span>
    </div>
  </div>

  <main class="max-w-5xl mx-auto px-4 sm:px-8 py-8 sm:py-10 space-y-10">
    <section class="space-y-8">
      <div class="space-y-2.5 max-w-[70ch]">
        <div class="text-[15px] font-semibold" style="color:var(--success)">{esc(w["name"])} Neighborhood Bikeway &middot; {esc(w["limits"])} ({esc(w["hoods"])})</div>
        <h1 class="text-[1.75rem] sm:text-[2.35rem] font-bold tracking-[-0.025em] leading-[1.1] text-[var(--foreground)]">{esc(w["headline"])}</h1>
        <p class="text-base text-[var(--muted-foreground)] leading-relaxed">{esc(w["summary"])}</p>
      </div>
{banner}
{REPORT_TOOL.replace("@@PHOTO@@", photo)}{start}{city}
      <div class="grid grid-cols-1 md:grid-cols-2 gap-8 pt-6 border-t border-[var(--border)] text-base">
{section("Where treatments go", w["closures"])}{section("Know before building", w["know"])}      </div>

      <div class="space-y-3 pt-5 border-t border-[var(--border)]">
        <div class="grid grid-cols-2 lg:grid-cols-4 gap-5">
{facts}
        </div>
        <p class="text-[15px] text-[var(--muted-foreground)] leading-relaxed max-w-[70ch]">{esc(price)}</p>
      </div>

      <div id="details" class="border border-[var(--border)] rounded-md divide-y divide-[var(--border)]">
{folds}      </div>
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
    pages = [DOCS / "neighborhood-bikeways.html", DOCS / "south-5th/index.html", *sorted((DOCS / "bikeways").glob("*.html"))]
    for page in pages:
        verify_inline_js(page)
    print(f"[Build] Inline JS syntax verified cleanly for {len(pages) + 1} pages.")


if __name__ == "__main__":
    main()
