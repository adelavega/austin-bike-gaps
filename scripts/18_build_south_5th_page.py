#!/usr/bin/env python3
"""Put the South 5th page on the public site, under docs/south-5th/.

The page is written by hand in src/atx_bike/greenways/south_5th_page/. This script copies it, adds the
site's header and light/dark button, and copies the newest data files from data/outputs/ when they
exist (otherwise it keeps the ones already in docs/). Then it checks the JavaScript with node.

The aerial photo is left out unless you add --photo, which also copies about 9 MB of image tiles.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "src/atx_bike/greenways/south_5th_page"
DATA = ROOT / "data/outputs/greenways/south_5th"
OUT = ROOT / "docs/south-5th"
FILES = ["streets.json", "plans.json", "ground.json", "model.json", "trips-2015.json", "trips-2023.json"]

MENU = [
    ("../index.html", "Overview", "Overview"),
    ("../evaluation.html", "Plan", "Plan evaluation"),
    ("../map.html", "Map", "Street map"),
    ("../ride-roles.html", "Long vs. local", "Long vs. local"),
    ("../dashboard.html", "Tables", "Data tables"),
    ("./", "South 5th", "South 5th"),
]

HEAD = """<style>
.site { border-bottom: 1px solid var(--line); }
.site > div { max-width: 1240px; margin: 0 auto; padding: 0 18px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; column-gap: 16px; }
.site a { color: var(--soft); text-decoration: none; font-weight: 500; white-space: nowrap; padding: 11px 0; }
.site a:hover { color: var(--ink); }
.site .home { color: var(--ink); font-weight: 700; font-size: 17px; }
.site nav { order: 3; width: 100%; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px; border-top: 1px solid var(--line); font-size: 13px; }
.site nav [aria-current] { color: var(--ink); font-weight: 700; border-bottom: 2px solid var(--green); margin-bottom: -1px; }
.site nav .w { display: none; }
.site button { width: 44px; height: 44px; display: inline-flex; align-items: center; justify-content: center; padding: 0; border: 0; background: none; color: var(--soft); cursor: pointer; }
.site button svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
:root[data-theme="dark"] .site .moon, :root[data-theme="light"] .site .sun { display: none; }
@media (min-width: 640px) { .site nav { order: 2; flex-wrap: nowrap; width: auto; margin-left: auto; border: 0; gap: 20px; font-size: 14px; } .site nav a { padding: 16px 0; } .site button { order: 3; } }
@media (min-width: 960px) { .site > div { padding: 0 32px; } .site nav .w { display: inline; } .site nav .n { display: none; } }
</style>
<script>
(function () {
  var root = document.documentElement, saved = null;
  try { saved = localStorage.getItem("atx-bike-theme"); } catch (e) {}
  root.dataset.theme = saved || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  window.toggleSiteTheme = function () {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("atx-bike-theme", root.dataset.theme); } catch (e) {}
  };
})();
</script>
"""


def once(html: str, old: str, new: str) -> str:
    if html.count(old) != 1:
        raise SystemExit(f"Expected exactly one {old!r} in the page, found {html.count(old)}")
    return html.replace(old, new)


def header() -> str:
    links = []
    for href, short, full in MENU:
        here = ' aria-current="page"' if href == "./" else ""
        label = full if short == full else f'<span class="n">{short}</span><span class="w">{full}</span>'
        links.append(f'<a href="{href}"{here}>{label}</a>')
    return (
        '<div class="site"><div>\n<a class="home" href="../index.html">Austin Bike Gaps</a>\n'
        '<nav aria-label="Primary navigation">' + "".join(links) + "</nav>\n"
        '<button type="button" onclick="toggleSiteTheme()" aria-label="Switch between light and dark mode">'
        '<svg class="sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M2 12h2m16 0h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>'
        '<svg class="moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg></button>\n</div></div>\n'
    )


def main() -> None:
    photo = "--photo" in sys.argv[1:]
    OUT.mkdir(parents=True, exist_ok=True)
    for f in PAGE.iterdir():
        if f.suffix in (".js", ".css"):
            shutil.copyfile(f, OUT / f.name)
    for name in FILES:
        if (DATA / name).exists():
            shutil.copyfile(DATA / name, OUT / name)
        elif not (OUT / name).exists():
            raise SystemExit(f"Missing {name}: run python -m atx_bike.greenways.diverter_page first")

    html = (PAGE / "index.html").read_text(encoding="utf-8")
    html = once(html, '<meta name="claude:search"', '<meta name="description"')
    html = once(html, "<title>South 5th bikeway plan</title>", "<title>Austin Bike Gaps: South 5th bikeway plan</title>")
    icon = re.search(r'<link rel="icon"[^>]*>', (ROOT / "docs/index.html").read_text(encoding="utf-8")).group(0)
    html = once(html, "</head>", icon + "\n" + HEAD + "</head>")
    html = once(html, "<body>\n", "<body>\n" + header())
    if photo:
        shutil.copytree(DATA / "photo", OUT / "photo", dirs_exist_ok=True)
        shutil.copyfile(DATA / "photo.json", OUT / "photo.json")
    else:
        shutil.rmtree(OUT / "photo", ignore_errors=True)
        (OUT / "photo.json").write_text(json.dumps([]) + "\n", encoding="utf-8")
        html = once(html, '<button type="button" id="photo">', '<button type="button" id="photo" style="display:none">')
        html = once(html, '<button type="button" class="btn" data-go="half" data-half="0" data-photo="1">See one on the aerial photo</button>', "")
        html = once(html, " Aerial photo: 2022.", "")
    (OUT / "index.html").write_text(html, encoding="utf-8")

    for f in sorted(OUT.glob("*.js")):
        subprocess.run(["node", "--check", str(f)], check=True)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"[South5th] Built docs/south-5th/ ({size:.1f} MB, aerial photo {'included' if photo else 'left out'})")


if __name__ == "__main__":
    main()
