#!/usr/bin/env python3
"""Build public GitHub Pages site under docs/ (Overview, Map, Dashboard, and downloadable CSV/GeoJSONs).

Structure:
  - docs/index.html      — Short editorial intro & methodology explainer
  - docs/map.html        — Interactive street-level multi-lens map (1,294 ~3-block segments + 102 AAA projects)
  - docs/dashboard.html  — 5-Tab executive dashboard
  - docs/data/           — Curated downloadable CSV & GeoJSON datasets
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
DOCS_DATA = DOCS / "data"

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/c9010885-6fee-476f-baad-97fbf62b9992"
)

PUBLIC_THEME_HEAD = """
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root {
      --background: #f8fafc;
      --content: #ffffff;
      --card: #ffffff;
      --sidebar: #f1f5f9;
      --border: #e2e8f0;
      --card-border: #e2e8f0;
      --foreground: #0f172a;
      --muted-foreground: #475569;
      --placeholder: #94a3b8;
      --primary: #2563eb;
      --primary-foreground: #ffffff;
      --secondary: #e2e8f0;
      --secondary-foreground: #0f172a;
      --accent: #dbeafe;
      --link: #2563eb;
      --success: #059669;
      --warning: #d97706;
      --error: #dc2626;
      --chart-1: #2563eb;
      --chart-2: #0d9488;
      --chart-3: #d97706;
      --chart-4: #e11d48;
      --chart-5: #7c3aed;
      --chart-6: #0284c7;
    }
    html.dark {
      --background: #0b0e13;
      --content: #12161e;
      --card: #161b22;
      --sidebar: #11151c;
      --border: #262e3a;
      --card-border: #262e3a;
      --foreground: #f1f5f9;
      --muted-foreground: #94a3b8;
      --placeholder: #64748b;
      --primary: #3b82f6;
      --primary-foreground: #ffffff;
      --secondary: #1e293b;
      --secondary-foreground: #f1f5f9;
      --accent: #1e3a5f;
      --link: #60a5fa;
      --success: #10b981;
      --warning: #f59e0b;
      --error: #f87171;
      --chart-1: #3b82f6;
      --chart-2: #14b8a6;
      --chart-3: #f59e0b;
      --chart-4: #fb7185;
      --chart-5: #a78bfa;
      --chart-6: #38bdf8;
    }
    body {
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
  </style>
  <script>
    (function () {
      const saved = localStorage.getItem("atx-bike-theme");
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      const isDark = saved ? saved === "dark" : prefersDark;
      document.documentElement.classList.toggle("dark", isDark);
      document.documentElement.classList.toggle("light", !isDark);
      window.toggleSiteTheme = function () {
        const nowDark = !document.documentElement.classList.contains("dark");
        document.documentElement.classList.toggle("dark", nowDark);
        document.documentElement.classList.toggle("light", !nowDark);
        localStorage.setItem("atx-bike-theme", nowDark ? "dark" : "light");
        window.dispatchEvent(new Event("themechange"));
        const btn = document.getElementById("themeToggleBtn");
        if (btn) btn.textContent = nowDark ? "Light" : "Dark";
      };
    })();
  </script>
"""


def _verify_inline_js(html: str, label: str) -> None:
    scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    if not scripts:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
        tf.write("\n;\n".join(scripts))
        tmp_js = tf.name
    res = subprocess.run(["node", "--check", tmp_js], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"JS syntax check failed for {label}: {res.stderr}")


def _adapt_html(src_html: str, *, page: str) -> str:
    out = src_html.replace(
        '<script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>',
        PUBLIC_THEME_HEAD.strip(),
    )
    theme_btn = (
        '<button id="themeToggleBtn" onclick="window.toggleSiteTheme()" '
        'class="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] '
        'text-xs font-semibold hover:opacity-85">Theme</button>'
    )

    if page == "intro":
        assert "<!-- PUBLIC_THEME_BTN -->" in out
        out = out.replace("<!-- PUBLIC_THEME_BTN -->", theme_btn, 1)
    elif page == "map":
        nav_snippet = (
            '<a href="index.html" class="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] '
            'text-xs font-semibold hover:opacity-85 whitespace-nowrap">Overview</a>\n'
            '      <a href="dashboard.html" class="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] '
            'text-xs font-semibold hover:opacity-85 whitespace-nowrap">Dashboard</a>\n'
            f'      {theme_btn}\n'
            '      <!-- Unit Granularity Switcher -->'
        )
        assert "<!-- Unit Granularity Switcher -->" in out
        out = out.replace("<!-- Unit Granularity Switcher -->", nav_snippet, 1)
    elif page == "dashboard":
        nav_snippet = (
            '<div class="flex flex-wrap items-center gap-2 shrink-0">\n'
            '        <a href="index.html" class="px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] '
            'text-xs font-semibold hover:opacity-85 whitespace-nowrap">Overview</a>\n'
            '        <a href="map.html" class="px-2.5 py-1.5 rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)] '
            'text-xs font-semibold hover:opacity-90 whitespace-nowrap">Interactive Map</a>\n'
            f'        {theme_btn}'
        )
        target = '<div class="flex flex-wrap items-center gap-2 shrink-0">'
        assert target in out
        out = out.replace(target, nav_snippet, 1)

    theme_sync = (
        '<script>document.addEventListener("DOMContentLoaded",function(){'
        'var b=document.getElementById("themeToggleBtn");'
        'if(b)b.textContent=document.documentElement.classList.contains("dark")?"Light":"Dark";'
        '});</script>\n</body>'
    )
    out = out.replace("</body>", theme_sync, 1)
    return out


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    DOCS_DATA.mkdir(parents=True, exist_ok=True)
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")

    # 1. docs/index.html — Editorial Intro & Explainer
    intro_src = ARTIFACT_DIR / "austin_bike_gaps_intro.html"
    intro_html = _adapt_html(intro_src.read_text(encoding="utf-8"), page="intro")
    _verify_inline_js(intro_html, "docs/index.html")
    (DOCS / "index.html").write_text(intro_html, encoding="utf-8")

    # 2. docs/map.html — Interactive Street-Level Multi-Lens Map
    map_src = ROOT / "data" / "outputs" / "public_map" / "austin_bike_network_map.html"
    map_html = _adapt_html(map_src.read_text(encoding="utf-8"), page="map")
    _verify_inline_js(map_html, "docs/map.html")
    (DOCS / "map.html").write_text(map_html, encoding="utf-8")

    # 3. docs/dashboard.html — 5-Tab Executive Dashboard
    dash_src = ARTIFACT_DIR / "austin_missing_links_dashboard.html"
    dash_html = _adapt_html(dash_src.read_text(encoding="utf-8"), page="dashboard")
    _verify_inline_js(dash_html, "docs/dashboard.html")
    (DOCS / "dashboard.html").write_text(dash_html, encoding="utf-8")

    # 4. Curated downloadable CSV & GeoJSON outputs
    exports = [
        ROOT / "data/outputs/segment_grid/austin_street_segments_scored.csv",
        ROOT / "data/outputs/public_map/austin_street_segments_top300.geojson",
        ROOT / "data/outputs/propensity_variant/all_unbuilt_aaa_propensity_variant.csv",
        ROOT / "data/outputs/propensity_variant/unfunded_aaa_propensity_variant.csv",
        ROOT / "data/outputs/propensity_variant/district_cycling_propensity.csv",
        ROOT / "data/outputs/propensity_variant/barriers_propensity_variant.csv",
        ROOT / "data/outputs/propensity_variant/island_gaps_propensity_variant.csv",
        ROOT / "data/outputs/propensity_variant/missed_arterials_propensity_variant.csv",
        ROOT / "data/outputs/public_map/neighborhood_cycling_propensity.geojson",
        ROOT / "data/outputs/prioritization/planning_bias_audit_v2_plain_english.csv",
        ROOT / "data/outputs/prioritization/four_stage_commute_detours.csv",
        ROOT / "data/outputs/prioritization/four_stage_islands.csv",
        ROOT / "data/outputs/missing_links/council_district_scorecard.csv",
    ]
    copied = 0
    for src in exports:
        if src.exists():
            shutil.copy2(src, DOCS_DATA / src.name)
            copied += 1

    total_kb = sum(p.stat().st_size for p in DOCS.rglob("*") if p.is_file()) / 1024.0
    print(f"[PublicSite] Built docs/index.html ({len(intro_html)/1024:.1f} KB), docs/map.html ({len(map_html)/1024:.1f} KB), docs/dashboard.html ({len(dash_html)/1024:.1f} KB)")
    print(f"[PublicSite] Copied {copied} CSV/GeoJSON files into docs/data/ | Total docs/ size: {total_kb/1024:.2f} MB")


if __name__ == "__main__":
    main()
