#!/usr/bin/env python3
"""Build public GitHub Pages site under docs/ (Overview, Plan Evaluation, Map, Dashboard, and downloadable CSV/GeoJSONs).

Structure:
  - docs/index.html       — Short editorial intro & methodology explainer
  - docs/evaluation.html  — Empirical Bike Plan & AAA Network evaluation with interactive charts
  - docs/map.html         — Simplified, accessible interactive street-level map
  - docs/dashboard.html   — 5-Tab executive dashboard
  - docs/data/            — Curated downloadable CSV & GeoJSON datasets

Places a crisp SVG Sun/Moon light/dark mode icon toggle at the far right of the top bar on every page.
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

# Sun (shown in dark mode) & Moon (shown in light mode) SVG icons — zero external icon CDN needed
THEME_ICON_BTN = (
    '<button id="themeToggleBtn" onclick="window.toggleSiteTheme()" '
    'aria-label="Toggle light or dark mode" title="Toggle light/dark mode" '
    'class="w-8 h-8 inline-flex items-center justify-center rounded-md border border-[var(--border)] '
    'bg-transparent text-[var(--muted-foreground)] hover:text-[var(--foreground)] hover:bg-[var(--card)] shrink-0 nav-tr">'
    '<svg id="iconSun" class="hidden w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>'
    '</svg>'
    '<svg id="iconMoon" class="hidden w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>'
    '</svg>'
    '</button>'
)

PUBLIC_THEME_HEAD = """
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%230072b2'/%3E%3Ccircle cx='10' cy='21' r='4.5' fill='none' stroke='%23fff' stroke-width='2.2'/%3E%3Ccircle cx='22' cy='21' r='4.5' fill='none' stroke='%23fff' stroke-width='2.2'/%3E%3Cpath d='M10 21l5-9h5l2 9M15 12l2 9' fill='none' stroke='%23fff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;0,700;1,400&display=swap" rel="stylesheet" />
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root {
      --background: #ffffff;
      --content: #ffffff;
      --card: #f5f7f9;
      --surface: #f5f7f9;
      --sidebar: #f5f7f9;
      --border: #dde2e7;
      --card-border: #dde2e7;
      --foreground: #11161b;
      --muted-foreground: #4b5563;
      --placeholder: #6b7280;
      --primary: #0072b2;
      --primary-foreground: #ffffff;
      --secondary: #e5e9ee;
      --secondary-foreground: #11161b;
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
    }
    html.dark {
      --background: #0d1117;
      --content: #0d1117;
      --card: #151b23;
      --surface: #151b23;
      --sidebar: #11161d;
      --border: #26303d;
      --card-border: #26303d;
      --foreground: #eef2f6;
      --muted-foreground: #9aa7b6;
      --placeholder: #6e7d8f;
      --primary: #0284c7;
      --primary-foreground: #ffffff;
      --secondary: #1e2733;
      --secondary-foreground: #eef2f6;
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
    }
    body {
      font-family: "IBM Plex Sans", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      font-feature-settings: "cv02", "cv03", "cv04";
    }
    .tabular-nums { font-variant-numeric: tabular-nums; }
    .nav-tr { transition: color 180ms cubic-bezier(0.22, 1, 0.36, 1), background-color 180ms cubic-bezier(0.22, 1, 0.36, 1), border-color 180ms cubic-bezier(0.22, 1, 0.36, 1), opacity 180ms cubic-bezier(0.22, 1, 0.36, 1); }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }
    }
  </style>
  <script>
    (function () {
      let saved = null;
      try { saved = localStorage.getItem("atx-bike-theme"); } catch (e) {}
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      const isDark = saved ? saved === "dark" : prefersDark;
      document.documentElement.classList.toggle("dark", isDark);
      document.documentElement.classList.toggle("light", !isDark);

      window.syncThemeIcon = function () {
        const dark = document.documentElement.classList.contains("dark");
        const sun = document.getElementById("iconSun");
        const moon = document.getElementById("iconMoon");
        const btn = document.getElementById("themeToggleBtn");
        if (sun) sun.classList.toggle("hidden", !dark);
        if (moon) moon.classList.toggle("hidden", dark);
        if (btn) {
          btn.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
          btn.setAttribute("title", dark ? "Switch to light mode" : "Switch to dark mode");
        }
      };

      window.toggleSiteTheme = function () {
        const nowDark = !document.documentElement.classList.contains("dark");
        document.documentElement.classList.toggle("dark", nowDark);
        document.documentElement.classList.toggle("light", !nowDark);
        try { localStorage.setItem("atx-bike-theme", nowDark ? "dark" : "light"); } catch (e) {}
        window.syncThemeIcon();
        window.dispatchEvent(new Event("themechange"));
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

    if page in ("intro", "eval", "dashboard"):
        assert "<!-- PUBLIC_THEME_BTN -->" in out, f"Missing PUBLIC_THEME_BTN in {page}"
        out = out.replace("<!-- PUBLIC_THEME_BTN -->", THEME_ICON_BTN, 1)
    elif page == "map":
        nav_left = (
            '<nav aria-label="Site sections" class="hidden lg:flex items-center gap-5 mr-2 text-sm">\n'
            '        <a href="index.html" class="text-[var(--muted-foreground)] hover:text-[var(--foreground)] font-medium nav-tr whitespace-nowrap">Overview</a>\n'
            '        <a href="evaluation.html" class="text-[var(--muted-foreground)] hover:text-[var(--foreground)] font-medium nav-tr whitespace-nowrap">Plan evaluation</a>\n'
            '        <a href="map.html" aria-current="page" class="text-[var(--foreground)] font-semibold border-b-2 border-[var(--primary)] pb-0.5 whitespace-nowrap">Street map</a>\n'
            '        <a href="dashboard.html" class="text-[var(--muted-foreground)] hover:text-[var(--foreground)] font-medium nav-tr whitespace-nowrap">Data tables</a>\n'
            '      </nav>'
        )
        assert "<!-- PUBLIC_NAV_LEFT -->" in out
        assert "<!-- PUBLIC_THEME_BTN_RIGHT -->" in out
        out = out.replace("<!-- PUBLIC_NAV_LEFT -->", nav_left, 1)
        out = out.replace("<!-- PUBLIC_THEME_BTN_RIGHT -->", THEME_ICON_BTN, 1)

    theme_sync = '<script>document.addEventListener("DOMContentLoaded",function(){if(window.syncThemeIcon)window.syncThemeIcon();});</script>\n</body>'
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

    # 2. docs/evaluation.html — Bike Plan Evaluation & Interactive Visualizations
    eval_src = ARTIFACT_DIR / "austin_bike_plan_evaluation.html"
    eval_html = _adapt_html(eval_src.read_text(encoding="utf-8"), page="eval")
    _verify_inline_js(eval_html, "docs/evaluation.html")
    (DOCS / "evaluation.html").write_text(eval_html, encoding="utf-8")

    # 3. docs/map.html — Simplified Interactive Street-Level Map
    map_src = ROOT / "data" / "outputs" / "public_map" / "austin_bike_network_map.html"
    map_html = _adapt_html(map_src.read_text(encoding="utf-8"), page="map")
    _verify_inline_js(map_html, "docs/map.html")
    (DOCS / "map.html").write_text(map_html, encoding="utf-8")

    # 4. docs/dashboard.html — 5-Tab Executive Dashboard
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
    print(
        f"[PublicSite] Built docs/index.html ({len(intro_html)/1024:.1f} KB), "
        f"docs/evaluation.html ({len(eval_html)/1024:.1f} KB), "
        f"docs/map.html ({len(map_html)/1024:.1f} KB), "
        f"docs/dashboard.html ({len(dash_html)/1024:.1f} KB)"
    )
    print(f"[PublicSite] Copied {copied} CSV/GeoJSON files into docs/data/ | Total docs/ size: {total_kb/1024:.2f} MB")


if __name__ == "__main__":
    main()
