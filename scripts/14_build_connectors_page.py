#!/usr/bin/env python3
"""Build interactive Neighborhood Connectors & Cut-Through Gaps page (standalone artifact + public source).

Reuses the exact projected base vector layers (streets, parks, lakes, creeks, railroads, districts,
landmarks, propensity hexes, and Built Today AAA lines) from austin_bike_network_map.html and embeds
all 250 scored low-stress grid connectors from data/outputs/connectors/austin_neighborhood_connectors.parquet.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/c9010885-6fee-476f-baad-97fbf62b9992"
)

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Austin Bike Gaps — Neighborhood Connectors &amp; Cut-Throughs</title>
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
  <style>
    html, body { height: 100%; margin: 0; padding: 0; overflow: hidden; }
    .tabular-nums { font-variant-numeric: tabular-nums; }
    .scroll-thin::-webkit-scrollbar { width: 6px; height: 6px; }
    .scroll-thin::-webkit-scrollbar-thumb { background: var(--border); border-radius: 999px; }
    canvas { touch-action: none; display: block; }
  </style>
</head>
<body class="bg-[var(--background)] text-[var(--foreground)] antialiased flex flex-col h-screen">

  <!-- Top Navigation & Global Controls -->
  <header class="shrink-0 bg-[var(--card)] border-b border-[var(--border)] px-3 py-2 flex flex-wrap items-center justify-between gap-2 z-20">
    <div class="flex items-center gap-2 min-w-0">
      <button id="toggleSidebarBtn" aria-label="Toggle filters panel" class="md:hidden px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-xs font-semibold">
        Filters
      </button>
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <span class="inline-block w-2.5 h-2.5 rounded-full bg-[var(--primary)] shrink-0"></span>
          <span class="font-bold text-sm tracking-tight truncate">Austin Bike Gaps</span>
          <span class="hidden sm:inline text-xs text-[var(--muted-foreground)] truncate">&middot; Neighborhood Connectors</span>
        </div>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-1.5 sm:gap-2">
      <!-- PUBLIC_NAV_LEFT -->
      <!-- Demand Weighting Switcher -->
      <div class="inline-flex rounded-lg border border-[var(--border)] bg-[var(--background)] p-0.5 text-xs" role="group" aria-label="Demand weighting">
        <button data-mode="propensity" class="mode-btn px-2.5 py-1 rounded-md font-semibold transition-colors">
          Area Demand
        </button>
        <button data-mode="main" class="mode-btn px-2.5 py-1 rounded-md font-semibold transition-colors">
          Unweighted
        </button>
      </div>

      <!-- District Filter -->
      <select id="districtSel" aria-label="Filter by Council District" class="text-xs bg-[var(--background)] border border-[var(--border)] rounded-lg px-2 py-1.5 text-[var(--foreground)]">
        <option value="all">All Districts</option>
        <option value="1">District 1 (NE / E)</option>
        <option value="2">District 2 (SE)</option>
        <option value="3">District 3 (East / Riverside)</option>
        <option value="4">District 4 (North Central)</option>
        <option value="5">District 5 (South)</option>
        <option value="6">District 6 (Far NW)</option>
        <option value="7">District 7 (N / Burnet / Domain)</option>
        <option value="8">District 8 (SW)</option>
        <option value="9">District 9 (Central / UT)</option>
        <option value="10">District 10 (West / NW Hills)</option>
      </select>
      <!-- PUBLIC_THEME_BTN_RIGHT -->
    </div>
  </header>

  <!-- Main Workspace -->
  <div class="flex-1 flex min-h-0 relative overflow-hidden">

    <!-- Left Control Sidebar -->
    <aside id="sidebar" aria-label="Connector filters and ranked list" class="hidden md:flex flex-col w-80 max-w-[88vw] shrink-0 bg-[var(--card)] border-r border-[var(--border)] z-30 md:relative absolute inset-y-0 left-0 overflow-hidden">
      <div class="p-3 border-b border-[var(--border)] space-y-2">
        <div class="flex items-center justify-between md:hidden">
          <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Connector Filters</span>
          <button id="closeSidebarBtn" aria-label="Close panel" class="text-xs px-2 py-1 rounded border border-[var(--border)]">Close</button>
        </div>

        <input id="searchBox" type="search" aria-label="Search street, bridge, or project" placeholder="Search street (e.g. Broadmoor, Treadwell, Braker)..."
          class="w-full text-xs bg-[var(--background)] border border-[var(--border)] rounded-lg px-2.5 py-1.5 text-[var(--foreground)] placeholder:text-[var(--placeholder)]" />
      </div>

      <div class="flex-1 overflow-y-auto scroll-thin p-3 space-y-3.5">

        <!-- Concise Explainer -->
        <section class="space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Low-Stress Grid Shortcuts</span>
            <button id="howBtn" type="button" aria-expanded="false" aria-controls="howBox" class="text-xs underline text-[var(--link)] hover:opacity-80">How found?</button>
          </div>
          <p class="text-xs text-[var(--muted-foreground)] leading-snug">
            Short bridges &amp; cut-throughs (20–320 m) connecting two existing calm streets across a discontinuous grid—like <button id="jumpBroadmoor" type="button" class="underline text-[var(--link)] font-medium hover:opacity-80">Broadmoor &harr; Belfast/Mueller</button>.
          </p>
          <div id="howBox" class="hidden p-2.5 rounded-lg bg-[var(--background)] border border-[var(--border)] text-xs text-[var(--muted-foreground)] space-y-1.5 leading-snug">
            <div class="font-semibold text-[var(--foreground)]">How connectors are discovered &amp; scored</div>
            <ul class="list-disc pl-4 space-y-1">
              <li>Scans Austin's Built-Today <strong class="text-[var(--foreground)]">low-stress grid (LTS &le; 2)</strong> for calm street pairs 20–320 m apart that require &ge; 1.0 km (&ge; 4.5&times;) low-stress detour AND &ge; 600 m car detour (excluding mid-block crosswalks, lakes, &amp; freeway mega-bridges).</li>
              <li><strong class="text-[var(--foreground)]">Score (0–100):</strong> 35% Shortcut Leverage (detour saved + shortness), 35% Two-Sided Activity (homes, jobs &amp; destinations on <em>both</em> sides), 20% Arterial Relief, 10% Zero-Car Equity, scaled by Area Demand.</li>
              <li>Click any connector and tap <strong class="text-[var(--foreground)]">Satellite View</strong> to inspect the gap on the ground.</li>
            </ul>
          </div>
        </section>

        <!-- Gap Type Multi-Select -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Barrier / Gap Type</span>
            <button id="gtAllBtn" class="text-xs underline text-[var(--muted-foreground)] hover:opacity-80">All</button>
          </div>
          <div class="flex flex-wrap gap-1" role="group" aria-label="Filter by gap type">
            <button data-gt="0" class="gt-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Cul-de-Sac / Grid</button>
            <button data-gt="1" class="gt-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Creek Bridge</button>
            <button data-gt="2" class="gt-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Rail Crossing</button>
          </div>
        </section>

        <!-- Plan Status Multi-Select -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Plan Status</span>
            <span class="flex items-center gap-2 text-xs">
              <button id="psNeedsBtn" class="underline text-[var(--link)] hover:opacity-80">Unfunded / New</button>
              <button id="psAllBtn" class="underline text-[var(--muted-foreground)] hover:opacity-80">All</button>
            </span>
          </div>
          <div class="flex flex-wrap gap-1" role="group" aria-label="Filter by plan status">
            <button data-ps="0" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Unplanned Discovery</button>
            <button data-ps="1" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Unfunded in Plan</button>
            <button data-ps="2" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Planned / Active</button>
            <button data-ps="3" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Construction</button>
          </div>
        </section>

        <!-- Max Gap Length & Show Top % Sliders -->
        <section class="space-y-2.5 pt-2.5 border-t border-[var(--border)]">
          <div class="space-y-1">
            <div class="flex items-center justify-between gap-2 text-xs">
              <label for="gapMaxSlider" class="font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Max Gap Length</label>
              <span id="gapMaxReadout" class="font-mono font-semibold tabular-nums">&le; 320 m (0.20 mi)</span>
            </div>
            <input id="gapMaxSlider" type="range" min="60" max="320" step="20" value="320" class="w-full accent-[var(--primary)]" />
            <div class="flex justify-between text-[11px] text-[var(--muted-foreground)]">
              <span>60 m (curb cut)</span><span>160 m</span><span>320 m</span>
            </div>
          </div>

          <div class="space-y-1">
            <div class="flex items-center justify-between gap-2 text-xs">
              <label for="pctSlider" class="font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Show Top</label>
              <span id="pctReadout" class="font-mono font-semibold tabular-nums">Top 50%</span>
            </div>
            <input id="pctSlider" type="range" min="10" max="100" step="10" value="50" class="w-full accent-[var(--primary)]" />
            <div class="flex justify-between text-[11px] text-[var(--muted-foreground)]">
              <span>10%</span><span>50%</span><span>All 100%</span>
            </div>
          </div>
        </section>

        <!-- Color Connectors By -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Color Connectors By</div>
          <div class="grid grid-cols-3 gap-1" role="group" aria-label="Color connectors by">
            <button data-cm="type" class="cm-btn px-1.5 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">Gap Type</button>
            <button data-cm="status" class="cm-btn px-1.5 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">Plan Status</button>
            <button data-cm="score" class="cm-btn px-1.5 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">Score</button>
          </div>
          <div id="legType" class="flex flex-wrap gap-x-2.5 gap-y-1 text-xs text-[var(--muted-foreground)] pt-0.5">
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#d97706"></span>Cul-de-Sac / Grid</span>
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#0284c7"></span>Creek Bridge</span>
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#7c3aed"></span>Rail Crossing</span>
          </div>
          <div id="legStatus" class="hidden flex flex-wrap gap-x-2.5 gap-y-1 text-xs text-[var(--muted-foreground)] pt-0.5">
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#e11d48"></span>Unplanned Discovery</span>
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#f59e0b"></span>Unfunded in Plan</span>
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#0284c7"></span>Planned / Active</span>
            <span class="inline-flex items-center gap-1"><span class="w-2.5 h-2.5 rounded-full" style="background:#10b981"></span>Construction</span>
          </div>
          <div id="legScore" class="hidden space-y-0.5 pt-0.5">
            <div class="h-2 rounded-full w-full" style="background:linear-gradient(90deg,#64748b 0%,#f59e0b 45%,#ea580c 75%,#dc2626 100%)"></div>
            <div class="flex justify-between text-xs text-[var(--muted-foreground)]"><span>Lower</span><span>Higher</span><span>Top Priority</span></div>
          </div>
        </section>

        <!-- Map Context Layers -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Map Layers</div>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyHex" checked class="accent-[var(--primary)]" />
            <span class="inline-block w-3.5 h-3.5 rounded-sm shrink-0" style="background:linear-gradient(135deg,#3b82f6,#14b8a6,#f59e0b,#ef4444)"></span>
            <span class="truncate">Area Cycling Propensity</span>
          </label>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyBarriers" checked class="accent-[var(--primary)]" />
            <span class="inline-block w-4 h-1 rounded-full shrink-0" style="background:#38bdf8"></span>
            <span class="truncate">Creeks &amp; Railroads</span>
          </label>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyBuilt" class="accent-[var(--primary)]" />
            <span class="inline-block w-4 h-1 rounded-full shrink-0" style="background:#10b981"></span>
            <span class="truncate">Built Today (AAA Complete, 399 mi)</span>
          </label>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyStreets" checked class="accent-[var(--primary)]" />
            <span class="truncate text-[var(--muted-foreground)]">Street Grid, Parks &amp; Labels</span>
          </label>
        </section>

        <!-- Ranked Quick-Jump List -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Top Connectors</span>
            <span id="listCount" class="text-xs font-mono text-[var(--muted-foreground)]"></span>
          </div>
          <div id="connList" class="space-y-1"></div>
        </section>
      </div>
    </aside>

    <!-- Interactive Map Viewport -->
    <main class="flex-1 relative min-w-0 min-h-0 overflow-hidden bg-[var(--background)]">
      <canvas id="mapCanvas" role="application" aria-label="Interactive map of low-stress Austin neighborhood connector gaps" class="w-full h-full cursor-grab active:cursor-grabbing"></canvas>

      <!-- Floating Top-Left Summary Pill -->
      <div class="pointer-events-none absolute top-3 left-3 flex flex-wrap gap-1.5 z-10">
        <div id="modeBadge" class="bg-[var(--card)]/90 backdrop-blur border border-[var(--border)] rounded-lg px-2.5 py-1 text-xs shadow-sm"></div>
      </div>

      <!-- Zoom Controls -->
      <div class="absolute top-3 right-3 flex flex-col gap-1 z-10">
        <button id="zoomInBtn" aria-label="Zoom in" class="w-8 h-8 rounded-lg bg-[var(--card)] border border-[var(--border)] font-bold text-sm shadow-sm hover:opacity-85">+</button>
        <button id="zoomOutBtn" aria-label="Zoom out" class="w-8 h-8 rounded-lg bg-[var(--card)] border border-[var(--border)] font-bold text-sm shadow-sm hover:opacity-85">&minus;</button>
        <button id="resetViewBtn" aria-label="Reset citywide view" title="Reset Citywide View" class="w-8 h-8 rounded-lg bg-[var(--card)] border border-[var(--border)] text-xs font-semibold shadow-sm hover:opacity-85">All</button>
      </div>

      <!-- Hover Tooltip -->
      <div id="tooltip" class="hidden fixed z-50 pointer-events-none max-w-xs bg-[var(--card)] border border-[var(--border)] rounded-xl shadow-lg px-3 py-2 text-xs"></div>

      <!-- Selected Connector Inspector Drawer -->
      <div id="inspector" class="hidden absolute bottom-3 right-3 left-3 md:left-auto md:w-96 bg-[var(--card)]/95 backdrop-blur border border-[var(--border)] rounded-xl shadow-xl p-3.5 z-20 max-h-[60vh] overflow-y-auto scroll-thin space-y-2.5">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <div id="inspType" class="text-[11px] font-bold uppercase tracking-wider text-[var(--muted-foreground)]"></div>
            <h3 id="inspTitle" class="text-sm font-bold leading-snug mt-0.5"></h3>
          </div>
          <button id="closeInspBtn" aria-label="Close details" class="px-2 py-0.5 rounded border border-[var(--border)] text-xs text-[var(--muted-foreground)] hover:opacity-80 shrink-0">&times;</button>
        </div>
        <div id="inspBody" class="space-y-2 text-xs"></div>
      </div>

      <!-- Bottom-Left Scale Note -->
      <div class="pointer-events-none absolute bottom-3 left-3 hidden sm:flex items-center gap-2 bg-[var(--card)]/85 backdrop-blur border border-[var(--border)] rounded-lg px-2.5 py-1 text-[11px] text-[var(--muted-foreground)] z-10">
        <span>Scroll to zoom &middot; Drag to pan &middot; Click any connector to inspect &amp; open Satellite View</span>
      </div>
    </main>
  </div>

  <script>
/*__INJECT_CONNECTORS_DATA__*/
  </script>

  <script>
  (function () {
    "use strict";

    if (typeof CONN_DATA === "undefined") {
      document.getElementById("modeBadge").textContent = "Connector map data not loaded.";
      return;
    }

    // --- 1. Decode URL-safe 64-char varint polylines (exact match to build_interactive_map.py) ---
    const ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    const LUT = new Int16Array(128).fill(-1);
    for (let i = 0; i < ALPHA.length; i++) LUT[ALPHA.charCodeAt(i)] = i;

    function decodeLine(str) {
      const out = [];
      let idx = 0, x = 0, y = 0;
      const n = str.length;
      while (idx < n) {
        let res = 0, shift = 0, b = 0;
        do { b = LUT[str.charCodeAt(idx++)]; res |= (b & 31) << shift; shift += 5; } while (b >= 32 && idx < n);
        x += (res & 1) ? ~(res >> 1) : (res >> 1);
        res = 0; shift = 0;
        do { b = LUT[str.charCodeAt(idx++)]; res |= (b & 31) << shift; shift += 5; } while (b >= 32 && idx < n);
        y += (res & 1) ? ~(res >> 1) : (res >> 1);
        out.push(x, y);
      }
      return new Int16Array(out);
    }

    // Spatial grid for local residential streets (s1) — crucial when zoomed into cul-de-sacs!
    const GX = 16, GY = 20;
    const W = CONN_DATA.meta.w, H = CONN_DATA.meta.h;
    const cellW = W / GX, cellH = H / GY;
    const s1Grid = Array.from({ length: GX * GY }, () => []);
    for (let i = 0; i < (CONN_DATA.s1 || []).length; i++) {
      const arr = decodeLine(CONN_DATA.s1[i]);
      let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
      for (let j = 0; j < arr.length; j += 2) {
        const vx = arr[j], vy = arr[j + 1];
        if (vx < minX) minX = vx; if (vx > maxX) maxX = vx;
        if (vy < minY) minY = vy; if (vy > maxY) maxY = vy;
      }
      const c0 = Math.max(0, Math.min(GX - 1, Math.floor(minX / cellW)));
      const c1 = Math.max(0, Math.min(GX - 1, Math.floor(maxX / cellW)));
      const r0 = Math.max(0, Math.min(GY - 1, Math.floor(minY / cellH)));
      const r1 = Math.max(0, Math.min(GY - 1, Math.floor(maxY / cellH)));
      s1Grid[((r0 + r1) >> 1) * GX + ((c0 + c1) >> 1)].push(arr);
    }

    const G = {
      w: W,
      h: H,
      unitM: CONN_DATA.meta.unit_m,
      hexR: CONN_DATA.meta.hex_r,
      districts: CONN_DATA.districts.map(d => ({ ...d, rings: d.p.map(decodeLine) })),
      parks: CONN_DATA.parks.map(decodeLine),
      lakes: CONN_DATA.lakes.map(decodeLine),
      creeks: CONN_DATA.creeks.map(decodeLine),
      rails: CONN_DATA.rails.map(decodeLine),
      s5: CONN_DATA.s5.map(decodeLine),
      s4: CONN_DATA.s4.map(decodeLine),
      s3: CONN_DATA.s3.map(decodeLine),
      s2: CONN_DATA.s2.map(decodeLine),
      built: CONN_DATA.built.map(decodeLine),
      hex: CONN_DATA.hex,
      lm: CONN_DATA.lm,
      conns: CONN_DATA.conns.map(a => ({
        id: a[0], n: a[1], gt: a[2], ps: a[3], proj: a[4], d: a[5],
        gapM: a[6], detM: a[7], savM: a[8], rat: a[9], carM: a[10], cut: a[11] === 1,
        avoids: a[12], pjBoth: a[13], minSide: a[14],
        pShort: a[15], pAct: a[16], pRel: a[17], pEq: a[18],
        ap: a[19], mSc: a[20], pSc: a[21], mRk: a[22], pRk: a[23],
        x1: a[24], y1: a[25], x2: a[26], y2: a[27],
        cx: (a[24] + a[26]) * 0.5, cy: (a[25] + a[27]) * 0.5,
        lat: a[28], lon: a[29],
      })),
    };

    const GT_NAMES = ["Cul-de-Sac / Grid Cut-Through", "Creek / Greenbelt Bridge", "Rail Crossing"];
    const GT_SHORT = ["Grid Cut-Through", "Creek Bridge", "Rail Crossing"];
    const PS_NAMES = ["Unplanned Discovery", "Unfunded in Plan", "Planned / Active", "Under Construction"];
    const PROPENSITY_OPACITY = 0.18;

    const state = {
      mode: "propensity",
      district: "all",
      gapTypes: new Set(["0", "1", "2"]),
      planStatuses: new Set(["0", "1", "2", "3"]),
      maxGapM: 320,
      topPct: 50,
      colorMode: "type",
      search: "",
      layers: { hex: true, barriers: true, built: false, streets: true },
      cx: G.w * 0.5, cy: G.h * 0.5, scale: 0.35,
      hovered: null, selected: null,
      lastMatchTotal: 0,
    };

    const canvas = document.getElementById("mapCanvas");
    const ctx = canvas.getContext("2d");
    let cw = 800, ch = 600, dpr = 1;

    function isLight() {
      if (document.documentElement.classList.contains("light")) return true;
      if (document.documentElement.classList.contains("dark")) return false;
      const bg = getComputedStyle(document.documentElement).getPropertyValue("--background").trim();
      if (bg.startsWith("#") && bg.length >= 7) {
        const r = parseInt(bg.slice(1, 3), 16), g = parseInt(bg.slice(3, 5), 16), b = parseInt(bg.slice(5, 7), 16);
        return (r * 0.299 + g * 0.587 + b * 0.114) > 140;
      }
      const bodyBg = getComputedStyle(document.body).backgroundColor || "";
      const m = bodyBg.match(/\d+/g);
      if (m && m.length >= 3) return (0.299 * +m[0] + 0.587 * +m[1] + 0.114 * +m[2]) > 140;
      return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches;
    }

    function palette() {
      const light = isLight();
      const cs = getComputedStyle(document.documentElement);
      const fg = cs.getPropertyValue("--foreground").trim() || (light ? "#0f172a" : "#f8fafc");
      const muted = cs.getPropertyValue("--muted-foreground").trim() || (light ? "#475569" : "#94a3b8");
      const card = cs.getPropertyValue("--card").trim() || (light ? "#ffffff" : "#18181b");
      return {
        light, fg, muted, card,
        bg: light ? "#eef2f6" : "#0b0e13",
        cityFill: light ? "#f8fafc" : "#12161e",
        parkFill: light ? "rgba(34,197,94,0.18)" : "rgba(34,197,94,0.14)",
        distStroke: light ? "rgba(100,116,139,0.40)" : "rgba(148,163,184,0.24)",
        distHighlight: light ? "rgba(37,99,235,0.12)" : "rgba(96,165,250,0.12)",
        lakeFill: light ? "rgba(56,189,248,0.38)" : "rgba(56,189,248,0.26)",
        creek: light ? "rgba(2,132,199,0.52)" : "rgba(56,189,248,0.44)",
        rail: light ? "rgba(124,58,237,0.55)" : "rgba(167,139,250,0.50)",
        s1: light ? "rgba(148,163,184,0.46)" : "rgba(148,163,184,0.22)",
        s2: light ? "rgba(100,116,139,0.42)" : "rgba(148,163,184,0.24)",
        s3: light ? "rgba(100,116,139,0.48)" : "rgba(148,163,184,0.28)",
        s4: light ? "rgba(71,85,105,0.52)" : "rgba(148,163,184,0.34)",
        s5Case: light ? "rgba(71,85,105,0.55)" : "rgba(148,163,184,0.42)",
        s5Core: light ? "#e2e8f0" : "#1e293b",
        built: light ? "#059669" : "#10b981",
        gtColors: [
          light ? "#d97706" : "#f59e0b", // Grid Cut-Through
          light ? "#0284c7" : "#38bdf8", // Creek Bridge
          light ? "#7c3aed" : "#a78bfa", // Rail Crossing
        ],
        psColors: [
          light ? "#e11d48" : "#fb7185", // Unplanned Discovery
          light ? "#d97706" : "#f59e0b", // Unfunded in Plan
          light ? "#0284c7" : "#38bdf8", // Planned / Active
          light ? "#059669" : "#34d399", // Construction
        ],
        halo: light ? "#0f172a" : "#ffffff",
      };
    }

    function scoreColor(score, light) {
      const stops = [[0, light ? 148 : 100, light ? 163 : 116, light ? 184 : 139], [35, 245, 158, 11], [60, 234, 88, 12], [80, 220, 38, 38]];
      const v = Math.max(0, Math.min(80, score));
      for (let i = 0; i < stops.length - 1; i++) {
        const a = stops[i], b = stops[i + 1];
        if (v <= b[0]) {
          const t = (v - a[0]) / Math.max(1e-6, b[0] - a[0]);
          return `rgb(${Math.round(a[1] + t * (b[1] - a[1]))},${Math.round(a[2] + t * (b[2] - a[2]))},${Math.round(a[3] + t * (b[3] - a[3]))})`;
        }
      }
      return "rgb(220,38,38)";
    }

    function propColor(score, alpha) {
      const stops = [[0, 51, 65, 85], [28, 37, 99, 235], [55, 20, 184, 166], [80, 245, 158, 11], [100, 239, 68, 68]];
      const v = Math.max(0, Math.min(100, score));
      for (let i = 0; i < stops.length - 1; i++) {
        const a = stops[i], b = stops[i + 1];
        if (v <= b[0]) {
          const t = (v - a[0]) / Math.max(1e-6, b[0] - a[0]);
          return `rgba(${Math.round(a[1] + t * (b[1] - a[1]))},${Math.round(a[2] + t * (b[2] - a[2]))},${Math.round(a[3] + t * (b[3] - a[3]))},${alpha})`;
        }
      }
      return `rgba(239,68,68,${alpha})`;
    }

    const toScreenX = wx => (wx - state.cx) * state.scale + cw * 0.5;
    const toScreenY = wy => (state.cy - wy) * state.scale + ch * 0.5;
    const toWorldX = sx => (sx - cw * 0.5) / state.scale + state.cx;
    const toWorldY = sy => state.cy - (sy - ch * 0.5) / state.scale;

    function getScore(c) { return state.mode === "propensity" ? c.pSc : c.mSc; }
    function getRank(c) { return state.mode === "propensity" ? c.pRk : c.mRk; }

    function getFiltered() {
      const q = state.search.trim().toLowerCase();
      const list = G.conns.filter(c => {
        if (state.district !== "all" && String(c.d) !== state.district) return false;
        if (!state.gapTypes.has(String(c.gt))) return false;
        if (!state.planStatuses.has(String(c.ps))) return false;
        if (c.gapM > state.maxGapM) return false;
        if (q && !(c.n.toLowerCase().includes(q) || (c.proj || "").toLowerCase().includes(q) || (c.avoids || "").toLowerCase().includes(q))) return false;
        return true;
      });
      list.sort((a, b) => getRank(a) - getRank(b));
      state.lastMatchTotal = list.length;
      if (!q && list.length > 0 && state.topPct < 100) {
        return list.slice(0, Math.max(1, Math.round(list.length * (state.topPct / 100))));
      }
      return list;
    }

    function connColor(c, pal) {
      if (state.colorMode === "status") return pal.psColors[c.ps];
      if (state.colorMode === "score") return scoreColor(getScore(c), pal.light);
      return pal.gtColors[c.gt];
    }

    function fitCitywide() {
      state.cx = G.w * 0.50;
      state.cy = G.h * 0.49;
      state.scale = Math.min((cw * 0.90) / G.w, (ch * 0.90) / G.h);
      draw();
    }

    function flyTo(wx, wy, spanWorld) {
      state.cx = wx;
      state.cy = wy;
      state.scale = Math.max(0.15, Math.min(10.0, Math.min(cw, ch) / Math.max(35, spanWorld)));
      draw();
    }

    function tracePoly(arr) {
      if (arr.length < 4) return;
      ctx.moveTo(toScreenX(arr[0]), toScreenY(arr[1]));
      for (let i = 2; i < arr.length; i += 2) ctx.lineTo(toScreenX(arr[i]), toScreenY(arr[i + 1]));
    }

    function drawHex(cx, cy, rPx) {
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const ang = (Math.PI / 180) * (60 * i - 30);
        const x = cx + rPx * Math.cos(ang), y = cy + rPx * Math.sin(ang);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.closePath();
    }

    function draw() {
      const pal = palette();
      ctx.save();
      ctx.fillStyle = pal.bg;
      ctx.fillRect(0, 0, cw, ch);

      const sc = state.scale;

      // 1. Districts silhouette & boundaries
      for (const dist of G.districts) {
        const isSelD = state.district !== "all" && String(dist.d) === state.district;
        ctx.beginPath();
        for (const ring of dist.rings) { tracePoly(ring); ctx.closePath(); }
        ctx.fillStyle = isSelD ? pal.distHighlight : pal.cityFill;
        ctx.fill();
        ctx.strokeStyle = isSelD ? (pal.light ? "#2563eb" : "#60a5fa") : pal.distStroke;
        ctx.lineWidth = isSelD ? 2.0 : 1.0;
        ctx.stroke();
      }

      // 2. Area Cycling Propensity Hexes
      if (state.layers.hex) {
        const rPx = G.hexR * sc * 1.02;
        for (let i = 0; i < G.hex.length; i++) {
          const h = G.hex[i];
          const sx = toScreenX(h[0]), sy = toScreenY(h[1]);
          if (sx < -rPx || sx > cw + rPx || sy < -rPx || sy > ch + rPx) continue;
          const dim = state.district !== "all" && String(h[3]) !== state.district;
          drawHex(sx, sy, rPx);
          ctx.fillStyle = propColor(h[2], dim ? PROPENSITY_OPACITY * 0.2 : PROPENSITY_OPACITY);
          ctx.fill();
        }
      }

      // 3. Parks & Lakes
      if (state.layers.streets) {
        ctx.beginPath();
        for (const poly of G.parks) { tracePoly(poly); ctx.closePath(); }
        ctx.fillStyle = pal.parkFill;
        ctx.fill();
      }
      ctx.beginPath();
      for (const poly of G.lakes) { tracePoly(poly); ctx.closePath(); }
      ctx.fillStyle = pal.lakeFill;
      ctx.fill();

      // 4. 5-Tier Street Basemap (including local residential streets s1 when zoomed in!)
      if (state.layers.streets) {
        if (sc >= 0.72) {
          const wMinX = toWorldX(0) - 10, wMaxX = toWorldX(cw) + 10, wMinY = toWorldY(ch) - 10, wMaxY = toWorldY(0) + 10;
          const c0 = Math.max(0, Math.floor(wMinX / cellW) - 1), c1 = Math.min(GX - 1, Math.floor(wMaxX / cellW) + 1);
          const r0 = Math.max(0, Math.floor(wMinY / cellH) - 1), r1 = Math.min(GY - 1, Math.floor(wMaxY / cellH) + 1);
          ctx.beginPath();
          for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) {
            const bucket = s1Grid[r * GX + c];
            for (let k = 0; k < bucket.length; k++) tracePoly(bucket[k]);
          }
          ctx.strokeStyle = pal.s1;
          ctx.lineWidth = Math.max(0.75, Math.min(1.6, sc * 0.48));
          ctx.stroke();
        }
        if (sc >= 0.36) {
          ctx.beginPath();
          for (const ln of G.s2) tracePoly(ln);
          ctx.strokeStyle = pal.s2;
          ctx.lineWidth = Math.max(0.75, Math.min(1.8, sc * 0.75));
          ctx.stroke();
        }
        ctx.beginPath();
        for (const ln of G.s3) tracePoly(ln);
        ctx.strokeStyle = pal.s3;
        ctx.lineWidth = Math.max(0.7, Math.min(2.1, sc * 1.1));
        ctx.stroke();

        ctx.beginPath();
        for (const ln of G.s4) tracePoly(ln);
        ctx.strokeStyle = pal.s4;
        ctx.lineWidth = Math.max(1.0, Math.min(2.6, sc * 1.5));
        ctx.stroke();

        const hwyW = Math.max(2.0, Math.min(4.6, sc * 3.0));
        ctx.beginPath();
        for (const ln of G.s5) tracePoly(ln);
        ctx.strokeStyle = pal.s5Case;
        ctx.lineWidth = hwyW;
        ctx.stroke();
        if (hwyW >= 2.8) {
          ctx.strokeStyle = pal.s5Core;
          ctx.lineWidth = hwyW - 1.4;
          ctx.stroke();
        }
      }

      // 5. Creeks & Railroads (vital context for connectors!)
      if (state.layers.barriers) {
        ctx.beginPath();
        for (const ln of G.creeks) tracePoly(ln);
        ctx.strokeStyle = pal.creek;
        ctx.lineWidth = Math.max(1.1, Math.min(2.4, sc * 1.8));
        ctx.stroke();

        ctx.save();
        ctx.beginPath();
        for (const ln of G.rails) tracePoly(ln);
        ctx.strokeStyle = pal.rail;
        ctx.setLineDash([5, 4]);
        ctx.lineWidth = Math.max(1.2, Math.min(2.3, sc * 1.4));
        ctx.stroke();
        ctx.restore();
      }

      // 6. Built Today AAA Complete
      if (state.layers.built) {
        ctx.beginPath();
        for (const ln of G.built) tracePoly(ln);
        ctx.strokeStyle = pal.built;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.lineWidth = Math.max(1.5, Math.min(3.4, sc * 2.4));
        ctx.globalAlpha = 0.78;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      // 7. Connectors! Draw lower ranks first so top connectors sit cleanly on top
      const conns = getFiltered();
      const ordered = conns.slice().reverse();
      for (const c of ordered) {
        const sx1 = toScreenX(c.x1), sy1 = toScreenY(c.y1);
        const sx2 = toScreenX(c.x2), sy2 = toScreenY(c.y2);
        const mx = (sx1 + sx2) * 0.5, my = (sy1 + sy2) * 0.5;
        if (mx < -50 || mx > cw + 50 || my < -50 || my > ch + 50) continue;

        const isSel = state.selected && state.selected.id === c.id;
        const isHov = state.hovered && state.hovered.id === c.id;
        const col = connColor(c, pal);
        const top30 = getRank(c) <= 30;

        // Draw exact gap bridge line when zoomed in or selected
        const lineLenPx = Math.hypot(sx2 - sx1, sy2 - sy1);
        if (lineLenPx >= 4 || isSel || isHov) {
          ctx.beginPath();
          ctx.moveTo(sx1, sy1);
          ctx.lineTo(sx2, sy2);
          ctx.strokeStyle = pal.halo;
          ctx.lineWidth = isSel || isHov ? 7.5 : 5.2;
          ctx.lineCap = "round";
          ctx.stroke();

          ctx.save();
          ctx.beginPath();
          ctx.moveTo(sx1, sy1);
          ctx.lineTo(sx2, sy2);
          ctx.strokeStyle = col;
          ctx.lineWidth = isSel || isHov ? 4.4 : 3.0;
          ctx.setLineDash([5, 3]);
          ctx.stroke();
          ctx.restore();

          // Endpoint dots when zoomed in
          if (lineLenPx >= 10 || isSel) {
            for (const [ex, ey] of [[sx1, sy1], [sx2, sy2]]) {
              ctx.beginPath();
              ctx.arc(ex, ey, isSel ? 4.5 : 3.2, 0, Math.PI * 2);
              ctx.fillStyle = pal.card;
              ctx.fill();
              ctx.lineWidth = 2;
              ctx.strokeStyle = col;
              ctx.stroke();
            }
          }
        }

        // Crisp circular midpoint pin
        const r = isSel ? 9 : (isHov ? 8 : (top30 ? 6.2 : 4.8));
        ctx.beginPath();
        ctx.arc(mx, my, r, 0, Math.PI * 2);
        ctx.fillStyle = col;
        ctx.fill();
        ctx.lineWidth = isSel || isHov ? 2.5 : 1.5;
        ctx.strokeStyle = pal.halo;
        ctx.stroke();
      }

      // 8. Collision-Free Neighborhood, Highway, Park & Street Labels
      if (state.layers.streets) {
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        const boxes = [];
        const canPlace = (x, y, w, h) => {
          const x0 = x - w * 0.5 - 3, x1 = x + w * 0.5 + 3, y0 = y - h * 0.5 - 2, y1 = y + h * 0.5 + 2;
          for (let i = 0; i < boxes.length; i++) {
            const b = boxes[i];
            if (x0 < b[2] && x1 > b[0] && y0 < b[3] && y1 > b[1]) return false;
          }
          boxes.push([x0, y0, x1, y1]);
          return true;
        };

        ctx.font = "700 12px system-ui, sans-serif";
        for (const d of G.districts) {
          const sx = toScreenX(d.cx), sy = toScreenY(d.cy);
          if (sx < 10 || sx > cw - 10 || sy < 10 || sy > ch - 10) continue;
          ctx.fillStyle = pal.light ? "rgba(51,65,85,0.40)" : "rgba(203,213,225,0.30)";
          ctx.fillText("D" + d.d, sx, sy);
        }

        for (const wantKind of [2, 1, 3, 4]) {
          for (const lm of G.lm) {
            const [name, gx, gy, kind, minScale] = lm;
            if (kind !== wantKind || sc < minScale) continue;
            const sx = toScreenX(gx), sy = toScreenY(gy);
            if (sx < 24 || sx > cw - 24 || sy < 14 || sy > ch - 14) continue;
            if (kind === 2) {
              ctx.font = "700 11px system-ui, sans-serif";
              const tw = ctx.measureText(name).width + 10;
              if (!canPlace(sx, sy, tw, 18)) continue;
              ctx.fillStyle = pal.light ? "rgba(255,255,255,0.92)" : "rgba(24,24,27,0.90)";
              ctx.strokeStyle = pal.distStroke;
              ctx.lineWidth = 1;
              ctx.beginPath();
              if (ctx.roundRect) ctx.roundRect(sx - tw / 2, sy - 9, tw, 18, 4);
              else ctx.rect(sx - tw / 2, sy - 9, tw, 18);
              ctx.fill();
              ctx.stroke();
              ctx.fillStyle = pal.fg;
              ctx.fillText(name, sx, sy + 0.5);
            } else if (kind === 1) {
              ctx.font = "700 12px system-ui, sans-serif";
              const tw = ctx.measureText(name).width + 6;
              if (!canPlace(sx, sy, tw, 16)) continue;
              ctx.lineWidth = 3.2;
              ctx.strokeStyle = pal.light ? "rgba(255,255,255,0.90)" : "rgba(11,14,19,0.90)";
              ctx.strokeText(name, sx, sy);
              ctx.fillStyle = pal.fg;
              ctx.fillText(name, sx, sy);
            } else if (kind === 3) {
              ctx.font = "italic 600 12px system-ui, sans-serif";
              const tw = ctx.measureText(name).width + 6;
              if (!canPlace(sx, sy, tw, 15)) continue;
              ctx.lineWidth = 3;
              ctx.strokeStyle = pal.light ? "rgba(255,255,255,0.88)" : "rgba(11,14,19,0.88)";
              ctx.strokeText(name, sx, sy);
              ctx.fillStyle = name.includes("Lake") ? (pal.light ? "#0369a1" : "#7dd3fc") : (pal.light ? "#15803d" : "#86efac");
              ctx.fillText(name, sx, sy);
            } else if (kind === 4) {
              ctx.font = "600 11px system-ui, sans-serif";
              const tw = ctx.measureText(name).width + 6;
              if (!canPlace(sx, sy, tw, 14)) continue;
              ctx.lineWidth = 3;
              ctx.strokeStyle = pal.light ? "rgba(255,255,255,0.90)" : "rgba(11,14,19,0.90)";
              ctx.strokeText(name, sx, sy);
              ctx.fillStyle = pal.muted;
              ctx.fillText(name, sx, sy);
            }
          }
        }
      }

      // Floating callout pill for selected connector
      if (state.selected) {
        const s = state.selected;
        const sx = toScreenX(s.cx), sy = toScreenY(s.cy) - 18;
        const lbl = (s.n || "").slice(0, 42);
        ctx.font = "700 12px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        const tw = ctx.measureText(lbl).width + 14;
        ctx.fillStyle = pal.card;
        ctx.strokeStyle = pal.halo;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(sx - tw / 2, sy - 11, tw, 22, 6);
        else ctx.rect(sx - tw / 2, sy - 11, tw, 22);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = pal.fg;
        ctx.fillText(lbl, sx, sy + 0.5);
      }

      ctx.restore();
    }

    function distToSeg(px, py, x1, y1, x2, y2) {
      const dx = x2 - x1, dy = y2 - y1, lenSq = dx * dx + dy * dy;
      let t = lenSq > 0 ? ((px - x1) * dx + (py - y1) * dy) / lenSq : 0;
      t = Math.max(0, Math.min(1, t));
      return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
    }

    function hitTest(sx, sy) {
      const conns = getFiltered();
      let best = null, bestD = 14;
      for (const c of conns) {
        const d = distToSeg(sx, sy, toScreenX(c.x1), toScreenY(c.y1), toScreenX(c.x2), toScreenY(c.y2));
        if (d < bestD) { bestD = d; best = c; }
      }
      return best;
    }

    const tooltip = document.getElementById("tooltip");
    const inspector = document.getElementById("inspector");

    function badgeHTML(text, col) {
      return `<span class="inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-semibold border" style="border-color:${col};color:${col}">${text}</span>`;
    }

    function miniBar(label, val, col) {
      return `<div class="space-y-0.5">
        <div class="flex justify-between text-[11px]"><span class="text-[var(--muted-foreground)]">${label}</span><span class="font-mono font-semibold">${val.toFixed(0)}</span></div>
        <div class="h-1.5 rounded-full bg-[var(--border)] overflow-hidden"><div class="h-full rounded-full" style="width:${Math.min(100, val)}%;background:${col}"></div></div>
      </div>`;
    }

    function showTooltip(c, clientX, clientY) {
      if (!c) { tooltip.classList.add("hidden"); return; }
      const pal = palette();
      tooltip.innerHTML = `
        <div class="font-bold">${c.n}</div>
        <div class="flex flex-wrap items-center gap-1 mt-1">${badgeHTML(GT_SHORT[c.gt], pal.gtColors[c.gt])} ${badgeHTML(PS_NAMES[c.ps], pal.psColors[c.ps])}</div>
        <div class="text-[var(--muted-foreground)] mt-1">Gap: <b>${c.gapM} m</b> (${Math.round(c.gapM * 3.28084)} ft) &middot; Saves <b>+${(c.savM / 1609.344).toFixed(2)} mi</b> (${c.rat}&times;)</div>
        <div class="mt-0.5">Rank: <b>#${getRank(c)}</b> (${getScore(c)}/100)${c.proj ? ` &middot; ${c.proj.slice(0, 34)}` : ""}</div>`;
      tooltip.classList.remove("hidden");
      const tw = tooltip.offsetWidth || 250;
      tooltip.style.left = Math.min(window.innerWidth - tw - 12, clientX + 14) + "px";
      tooltip.style.top = Math.max(12, clientY - 12) + "px";
    }

    function openInspector(c) {
      state.selected = c;
      if (!c) { inspector.classList.add("hidden"); draw(); return; }
      const pal = palette();
      document.getElementById("inspType").innerHTML = `<span class="inline-flex items-center gap-1.5 flex-wrap">D${c.d} &middot; ${badgeHTML(GT_SHORT[c.gt], pal.gtColors[c.gt])} ${badgeHTML(PS_NAMES[c.ps], pal.psColors[c.ps])}</span>`;
      document.getElementById("inspTitle").textContent = c.n;

      const gmapsUrl = `https://www.google.com/maps/@?api=1&map_action=map&center=${c.lat},${c.lon}&zoom=17&basemap=satellite`;
      document.getElementById("inspBody").innerHTML = `
        <div class="grid grid-cols-3 gap-2 text-center">
          <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="text-[var(--muted-foreground)]">Gap Length</div>
            <div class="text-base font-bold tabular-nums">${c.gapM} m</div>
            <div class="text-[var(--muted-foreground)]">${Math.round(c.gapM * 3.28084)} ft</div>
          </div>
          <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="text-[var(--muted-foreground)]">Bike Detour Saved</div>
            <div class="text-base font-bold tabular-nums" style="color:var(--success)">+${(c.savM / 1609.344).toFixed(2)} mi</div>
            <div class="text-[var(--muted-foreground)]">${c.cut ? "Cut off today" : c.rat + "× detour"}</div>
          </div>
          <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="text-[var(--muted-foreground)]">Score / Rank</div>
            <div class="text-base font-bold tabular-nums">#${getRank(c)}</div>
            <div class="text-[var(--muted-foreground)]">${getScore(c)} / 100</div>
          </div>
        </div>
        <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)] space-y-1">
          <div class="flex justify-between"><span class="text-[var(--muted-foreground)]">Car / All-Streets Detour</span><span class="font-semibold">${(c.carM / 1609.344).toFixed(2)} mi (${c.carM} m)</span></div>
          <div class="flex justify-between"><span class="text-[var(--muted-foreground)]">Homes + Jobs (0.5 mi both sides)</span><span class="font-semibold">${c.pjBoth.toLocaleString()}</span></div>
          ${c.avoids ? `<div class="flex justify-between gap-2"><span class="text-[var(--muted-foreground)] shrink-0">Helps Avoid</span><span class="font-semibold text-right">${c.avoids}</span></div>` : ""}
          ${c.proj ? `<div class="flex justify-between gap-2"><span class="text-[var(--muted-foreground)] shrink-0">Matched Plan Project</span><span class="font-semibold text-right">${c.proj}</span></div>` : ""}
        </div>
        <div class="grid grid-cols-2 gap-x-3 gap-y-1.5 pt-1 border-t border-[var(--border)]">
          ${miniBar("Shortcut Leverage", c.pShort, "var(--chart-1)")}
          ${miniBar("Two-Sided Activity", c.pAct, "var(--chart-2)")}
          ${miniBar("Arterial Relief", c.pRel, "var(--chart-3)")}
          ${miniBar("Zero-Car Equity", c.pEq, "var(--chart-5)")}
        </div>
        <div class="pt-1.5 flex items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--muted-foreground)]">Area Demand: <b>${c.ap}/100</b></span>
          <a href="${gmapsUrl}" target="_blank" rel="noopener noreferrer" class="px-2.5 py-1 rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)] font-semibold hover:opacity-90">
            Inspect on Satellite &nearr;
          </a>
        </div>`;
      inspector.classList.remove("hidden");
      draw();
    }

    function stylePills(sel, activeVal, attr) {
      document.querySelectorAll(sel).forEach(b => {
        const on = b.dataset[attr] === activeVal;
        b.setAttribute("aria-pressed", String(on));
        b.style.background = on ? "var(--primary)" : (sel.includes("mode") ? "transparent" : "var(--background)");
        b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)";
      });
    }

    function styleMulti(sel, setObj, attr) {
      document.querySelectorAll(sel).forEach(b => {
        const on = setObj.has(b.dataset[attr]);
        b.setAttribute("aria-pressed", String(on));
        b.style.background = on ? "var(--primary)" : "var(--background)";
        b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)";
      });
    }

    function syncUI() {
      const pal = palette();
      stylePills(".mode-btn", state.mode, "mode");
      stylePills(".cm-btn", state.colorMode, "cm");
      styleMulti(".gt-btn", state.gapTypes, "gt");
      styleMulti(".ps-btn", state.planStatuses, "ps");

      document.getElementById("legType").classList.toggle("hidden", state.colorMode !== "type");
      document.getElementById("legStatus").classList.toggle("hidden", state.colorMode !== "status");
      document.getElementById("legScore").classList.toggle("hidden", state.colorMode !== "score");

      const list = getFiltered();
      document.getElementById("gapMaxReadout").textContent = `≤ ${state.maxGapM} m (${(state.maxGapM / 1609.344).toFixed(2)} mi)`;
      document.getElementById("pctReadout").textContent = `Top ${state.topPct}% (${list.length} of ${state.lastMatchTotal})`;
      document.getElementById("listCount").textContent = `${list.length} of ${state.lastMatchTotal}`;
      document.getElementById("modeBadge").innerHTML = `<span class="font-bold">Neighborhood Connectors</span> <span class="text-[var(--muted-foreground)]">&middot; ${state.mode === "propensity" ? "Area Demand" : "Unweighted"} &middot; ${list.length} shown</span>`;

      const listEl = document.getElementById("connList");
      if (!list.length) {
        listEl.innerHTML = `<div class="text-xs text-[var(--muted-foreground)] py-3 text-center">No matching connectors. Broaden filters above.</div>`;
      } else {
        listEl.innerHTML = "";
        for (const c of list.slice(0, 30)) {
          const col = connColor(c, pal);
          const btn = document.createElement("button");
          btn.className = "w-full text-left p-2 rounded-lg border border-[var(--border)] bg-[var(--background)] hover:opacity-90 flex items-start gap-2";
          btn.innerHTML = `
            <span class="w-2.5 h-2.5 rounded-full mt-1 shrink-0" style="background:${col}"></span>
            <div class="min-w-0 flex-1 space-y-0.5">
              <div class="text-xs font-semibold leading-snug">#${getRank(c)} ${c.n}</div>
              <div class="text-xs text-[var(--muted-foreground)] flex items-center justify-between gap-1 flex-wrap">
                <span>${c.gapM} m gap &middot; saves +${(c.savM / 1609.344).toFixed(2)} mi</span>
                <span>${badgeHTML(PS_NAMES[c.ps], pal.psColors[c.ps])}</span>
              </div>
            </div>`;
          btn.addEventListener("click", () => {
            flyTo(c.cx, c.cy, 85);
            openInspector(c);
            if (window.innerWidth < 768) document.getElementById("sidebar").classList.add("hidden");
          });
          listEl.appendChild(btn);
        }
      }
      if (state.selected) openInspector(state.selected);
      draw();
    }

    // Pan / Zoom / Hover / Click
    let dragging = false, moved = false, lastX = 0, lastY = 0, lastPinchDist = 0;
    const pointers = new Map();
    const canvasPt = e => { const r = canvas.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };

    canvas.addEventListener("pointerdown", e => {
      canvas.setPointerCapture(e.pointerId);
      const pt = canvasPt(e);
      pointers.set(e.pointerId, pt);
      if (pointers.size === 1) { dragging = true; moved = false; lastX = pt.x; lastY = pt.y; }
      else if (pointers.size === 2) {
        dragging = false;
        const pts = [...pointers.values()];
        lastPinchDist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
      }
    });
    canvas.addEventListener("pointermove", e => {
      const pt = canvasPt(e);
      if (pointers.has(e.pointerId)) pointers.set(e.pointerId, pt);
      if (pointers.size === 2) {
        const pts = [...pointers.values()];
        const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
        if (lastPinchDist > 5) {
          const factor = dist / lastPinchDist;
          const mx = (pts[0].x + pts[1].x) * 0.5, my = (pts[0].y + pts[1].y) * 0.5;
          const wx = toWorldX(mx), wy = toWorldY(my);
          state.scale = Math.max(0.12, Math.min(10.0, state.scale * factor));
          state.cx = wx - (mx - cw * 0.5) / state.scale;
          state.cy = wy + (my - ch * 0.5) / state.scale;
          draw();
        }
        lastPinchDist = dist;
        return;
      }
      if (dragging) {
        const dx = pt.x - lastX, dy = pt.y - lastY;
        if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
        state.cx -= dx / state.scale;
        state.cy += dy / state.scale;
        lastX = pt.x; lastY = pt.y;
        tooltip.classList.add("hidden");
        draw();
        return;
      }
      const hit = hitTest(pt.x, pt.y);
      if (hit !== state.hovered) { state.hovered = hit; draw(); }
      canvas.style.cursor = hit ? "pointer" : "grab";
      showTooltip(hit, e.clientX, e.clientY);
    });
    canvas.addEventListener("pointerup", e => {
      const pt = canvasPt(e);
      pointers.delete(e.pointerId);
      if (dragging && !moved) openInspector(hitTest(pt.x, pt.y));
      dragging = false;
    });
    canvas.addEventListener("pointercancel", e => { pointers.delete(e.pointerId); dragging = false; });
    canvas.addEventListener("pointerleave", () => { state.hovered = null; tooltip.classList.add("hidden"); draw(); });
    canvas.addEventListener("wheel", e => {
      e.preventDefault();
      const pt = canvasPt(e);
      const wx = toWorldX(pt.x), wy = toWorldY(pt.y);
      const factor = e.deltaY < 0 ? 1.18 : 1 / 1.18;
      state.scale = Math.max(0.12, Math.min(10.0, state.scale * factor));
      state.cx = wx - (pt.x - cw * 0.5) / state.scale;
      state.cy = wy + (pt.y - ch * 0.5) / state.scale;
      draw();
    }, { passive: false });

    // Wire UI controls
    document.querySelectorAll(".mode-btn").forEach(b => b.addEventListener("click", () => { state.mode = b.dataset.mode; syncUI(); }));
    document.querySelectorAll(".cm-btn").forEach(b => b.addEventListener("click", () => { state.colorMode = b.dataset.cm; syncUI(); }));
    document.querySelectorAll(".gt-btn").forEach(b => b.addEventListener("click", () => {
      const k = b.dataset.gt;
      if (state.gapTypes.has(k)) state.gapTypes.delete(k); else state.gapTypes.add(k);
      syncUI();
    }));
    document.getElementById("gtAllBtn").addEventListener("click", () => { state.gapTypes = new Set(["0", "1", "2"]); syncUI(); });
    document.querySelectorAll(".ps-btn").forEach(b => b.addEventListener("click", () => {
      const k = b.dataset.ps;
      if (state.planStatuses.has(k)) state.planStatuses.delete(k); else state.planStatuses.add(k);
      syncUI();
    }));
    document.getElementById("psNeedsBtn").addEventListener("click", () => { state.planStatuses = new Set(["0", "1"]); syncUI(); });
    document.getElementById("psAllBtn").addEventListener("click", () => { state.planStatuses = new Set(["0", "1", "2", "3"]); syncUI(); });
    document.getElementById("gapMaxSlider").addEventListener("input", e => { state.maxGapM = Number(e.target.value); syncUI(); });
    document.getElementById("pctSlider").addEventListener("input", e => { state.topPct = Number(e.target.value); syncUI(); });
    document.getElementById("searchBox").addEventListener("input", e => { state.search = e.target.value; syncUI(); });
    document.getElementById("districtSel").addEventListener("change", e => {
      state.district = e.target.value;
      if (state.district !== "all") {
        const dObj = G.districts.find(x => String(x.d) === state.district);
        if (dObj) flyTo(dObj.cx, dObj.cy, 580);
      } else fitCitywide();
      syncUI();
    });

    const howBtn = document.getElementById("howBtn");
    const howBox = document.getElementById("howBox");
    howBtn.addEventListener("click", () => {
      const open = howBox.classList.toggle("hidden") === false;
      howBtn.setAttribute("aria-expanded", String(open));
    });

    // Quick-jump anchor to Broadmoor <-> Belfast/Mueller validation example!
    document.getElementById("jumpBroadmoor").addEventListener("click", () => {
      const bm = G.conns.find(c => c.n.toLowerCase().includes("broadmoor") || (c.proj || "").toLowerCase().includes("belfast"));
      if (bm) {
        state.planStatuses.add(String(bm.ps));
        state.gapTypes.add(String(bm.gt));
        state.topPct = 100;
        document.getElementById("pctSlider").value = "100";
        syncUI();
        flyTo(bm.cx, bm.cy, 70);
        openInspector(bm);
        if (window.innerWidth < 768) document.getElementById("sidebar").classList.add("hidden");
      }
    });

    const bindCheck = (id, key) => document.getElementById(id).addEventListener("change", e => { state.layers[key] = e.target.checked; draw(); });
    bindCheck("lyHex", "hex");
    bindCheck("lyBarriers", "barriers");
    bindCheck("lyBuilt", "built");
    bindCheck("lyStreets", "streets");

    document.getElementById("zoomInBtn").addEventListener("click", () => { state.scale = Math.min(10.0, state.scale * 1.4); draw(); });
    document.getElementById("zoomOutBtn").addEventListener("click", () => { state.scale = Math.max(0.12, state.scale / 1.4); draw(); });
    document.getElementById("resetViewBtn").addEventListener("click", fitCitywide);
    document.getElementById("closeInspBtn").addEventListener("click", () => openInspector(null));

    const sb = document.getElementById("sidebar");
    document.getElementById("toggleSidebarBtn").addEventListener("click", () => { sb.classList.toggle("hidden"); sb.classList.toggle("flex"); });
    document.getElementById("closeSidebarBtn").addEventListener("click", () => { sb.classList.add("hidden"); sb.classList.remove("flex"); });

    function resize(refit) {
      const rect = canvas.parentElement.getBoundingClientRect();
      const nw = Math.max(200, Math.floor(rect.width));
      const nh = Math.max(200, Math.floor(rect.height));
      if (nw === cw && nh === ch && canvas.width > 0 && !refit) return;
      cw = nw;
      ch = nh;
      dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.width = Math.floor(cw * dpr);
      canvas.height = Math.floor(ch * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (refit) fitCitywide(); else draw();
    }
    window.addEventListener("resize", () => resize(false));
    if (typeof ResizeObserver !== "undefined") {
      let fittedOnce = false;
      new ResizeObserver(() => {
        const shouldRefit = !fittedOnce && !state.selected;
        fittedOnce = true;
        resize(shouldRefit);
      }).observe(canvas.parentElement);
    }
    window.addEventListener("themechange", () => { syncUI(); draw(); });

    resize(true);
    syncUI();
  })();
  </script>
</body>
</html>
"""


def main() -> None:
    # Load base projected vector layers from the existing interactive map payload
    map_src = (ROOT / "data/outputs/public_map/austin_bike_network_map.html").read_text(encoding="utf-8")
    m = re.search(r"const MAP_DATA = (\{.*?\});\n", map_src)
    assert m, "MAP_DATA not found in austin_bike_network_map.html"
    base = json.loads(m.group(1))

    # Recover exact x0, y0, unit_m used by build_interactive_map.py from austin_street_segments_scored.parquet
    segs = gpd.read_parquet(ROOT / "data/outputs/segment_grid/austin_street_segments_scored.parquet")
    seg_by_id = {str(r["segment_id"]): r.geometry.centroid for _, r in segs.iterrows()}
    unit_m = float(base["meta"]["unit_m"])
    # Solve exact x0, y0 from median of (c.x - cx*unit_m) across mapped segments
    xs, ys = [], []
    for s in base["segs"][:100]:
        pt = seg_by_id.get(s[0])
        if pt is not None:
            xs.append(pt.x - s[26] * unit_m)
            ys.append(pt.y - s[27] * unit_m)
    x0 = float(pd.Series(xs).median())
    y0 = float(pd.Series(ys).median())

    # Load scored connectors in metric CRS + WGS84 for Satellite links
    conns = gpd.read_parquet(ROOT / "data/outputs/connectors/austin_neighborhood_connectors.parquet")
    conns_wgs = conns.to_crs("EPSG:4326")

    gt_map = {
        "Grid / Cul-de-Sac Cut-Through": 0,
        "Creek / Greenbelt Bridge": 1,
        "Rail Crossing": 2,
    }
    ps_map = {
        "Unplanned Discovery": 0,
        "Unfunded in Plan": 1,
        "Planned / Active": 2,
        "Under Construction": 3,
    }

    conns_out = []
    for idx, r in conns.iterrows():
        coords = list(r.geometry.coords)
        p1, p2 = coords[0], coords[-1]
        x1 = round((p1[0] - x0) / unit_m, 1)
        y1 = round((p1[1] - y0) / unit_m, 1)
        x2 = round((p2[0] - x0) / unit_m, 1)
        y2 = round((p2[1] - y0) / unit_m, 1)
        mid_wgs = conns_wgs.geometry.iloc[idx].centroid
        conns_out.append([
            str(r["connector_id"]),
            str(r["connector_label"])[:58],
            gt_map.get(str(r["gap_type"]), 0),
            ps_map.get(str(r["plan_status"]), 0),
            str(r["plan_project"])[:54] if pd.notna(r["plan_project"]) else "",
            int(r["council_district"]) if pd.notna(r["council_district"]) else 0,
            int(r["gap_m"]),
            int(r["detour_today_m"]),
            int(r["detour_saved_m"]),
            round(float(r["detour_ratio"]), 1),
            int(r["car_dist_m"]),
            1 if bool(r["is_cutoff_today"]) else 0,
            str(r["avoids_arterials"])[:48] if pd.notna(r["avoids_arterials"]) else "",
            int(r["pop_jobs_both_sides"]),
            int(r["min_side_pop_jobs"]),
            round(float(r["score_shortcut"]), 1),
            round(float(r["score_activity"]), 1),
            round(float(r["score_arterial_relief"]), 1),
            round(float(r["score_equity"]), 1),
            round(float(r["area_cycling_propensity"]), 1),
            round(float(r["connector_main_score"]), 1),
            round(float(r["connector_prop_score"]), 1),
            int(r["main_rank"]),
            int(r["prop_rank"]),
            x1, y1, x2, y2,
            round(float(mid_wgs.y), 5),
            round(float(mid_wgs.x), 5),
        ])

    payload = {
        "meta": base["meta"],
        "districts": base["districts"],
        "parks": base["parks"],
        "lakes": base["lakes"],
        "creeks": base["creeks"],
        "rails": base["rails"],
        "s5": base["s5"],
        "s4": base["s4"],
        "s3": base["s3"],
        "s2": base["s2"],
        "s1": base["s1"],
        "built": base["built"],
        "hex": base["hex"],
        "lm": base["lm"],
        "conns": conns_out,
    }

    html = HTML_TEMPLATE.replace(
        "/*__INJECT_CONNECTORS_DATA__*/",
        "const CONN_DATA = " + json.dumps(payload, separators=(",", ":")) + ";",
        1,
    )

    # Verify JS syntax
    scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
        tf.write("\n;\n".join(scripts))
        tmp = tf.name
    res = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"JS syntax check failed for connectors.html:\n{res.stderr}")

    out_pub = ROOT / "data/outputs/public_map/austin_neighborhood_connectors.html"
    out_pub.write_text(html, encoding="utf-8")
    out_art = ARTIFACT_DIR / "austin_neighborhood_connectors.html"
    out_art.write_text(html, encoding="utf-8")
    print(f"[ConnectorsPage] Built {out_pub.name} ({len(html)/1024:.1f} KB, {len(conns_out)} connectors) and passed node --check!")


if __name__ == "__main__":
    main()
