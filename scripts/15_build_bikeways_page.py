#!/usr/bin/env python3
"""Build interactive Neighborhood Bikeways & Greenways map page (standalone artifact + public source).

Reuses the exact projected 5-tier street basemap (including s1 local residential streets, parks,
lakes, creeks, railroads, districts, landmarks, propensity hexes, and Built Today AAA / Urban Trails)
from austin_bike_network_map.html and encodes all 120 discovered continuous Neighborhood Bikeway
corridors + their exact signalized & unsignalized arterial crossings.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, MultiLineString

from atx_bike.viz.build_interactive_map import encode_coords

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/c9010885-6fee-476f-baad-97fbf62b9992"
)

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Austin Bike Gaps — Neighborhood Bikeways &amp; Greenways</title>
  <script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>
  <style>
    html, body { height: 100%; margin: 0; padding: 0; overflow: hidden; }
    .tabular-nums { font-variant-numeric: tabular-nums; }
    .scroll-thin::-webkit-scrollbar { width: 6px; height: 6px; }
    .scroll-thin::-webkit-scrollbar-thumb { background: var(--border); border-radius: 999px; }
    canvas { touch-action: none; display: block; }
    button:focus-visible, select:focus-visible, input:focus-visible, a:focus-visible {
      outline: 2px solid var(--primary);
      outline-offset: 2px;
    }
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
          <span class="inline-block w-2.5 h-2.5 rounded-full bg-[var(--success)] shrink-0"></span>
          <span class="font-bold text-sm tracking-tight truncate">Austin Bike Gaps</span>
          <span class="hidden sm:inline text-xs text-[var(--muted-foreground)] truncate">&middot; Neighborhood Bikeways (Greenways)</span>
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
    <aside id="sidebar" aria-label="Neighborhood bikeway filters and ranked list" class="hidden md:flex flex-col w-80 max-w-[88vw] shrink-0 bg-[var(--card)] border-r border-[var(--border)] z-30 md:relative absolute inset-y-0 left-0 overflow-hidden">
      <div class="p-3 border-b border-[var(--border)] space-y-2">
        <div class="flex items-center justify-between md:hidden">
          <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Greenway Filters</span>
          <button id="closeSidebarBtn" aria-label="Close panel" class="text-xs px-2 py-1 rounded border border-[var(--border)]">Close</button>
        </div>

        <input id="searchBox" type="search" aria-label="Search bikeway or arterial avoided" placeholder="Search street or arterial avoided (e.g. Burnet, Congress, Grover)..."
          class="w-full text-xs bg-[var(--background)] border border-[var(--border)] rounded-lg px-2.5 py-1.5 text-[var(--foreground)] placeholder:text-[var(--placeholder)]" />
      </div>

      <div class="flex-1 overflow-y-auto scroll-thin p-3 space-y-3.5">

        <!-- Concise Explainer -->
        <section class="space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Vancouver-Style Greenways</span>
            <button id="howBtn" type="button" aria-expanded="false" aria-controls="howBox" class="text-xs underline text-[var(--link)] hover:opacity-80">How discovered?</button>
          </div>
          <p class="text-xs text-[var(--muted-foreground)] leading-snug">
            Continuous multi-mile calm-street corridors (&le;30 mph, 2 lanes) that let people ride across Austin while <strong class="text-[var(--foreground)]">avoiding noisy major arterials</strong>—including <span id="offPlanStat" class="font-semibold text-[var(--foreground)]"></span> not on the Bike Plan or AAA map.
          </p>
          <div id="howBox" class="hidden p-2.5 rounded-lg bg-[var(--background)] border border-[var(--border)] text-xs text-[var(--muted-foreground)] space-y-1.5 leading-snug">
            <div class="font-semibold text-[var(--foreground)]">How calm-street greenway spines are discovered</div>
            <ul class="list-disc pl-4 space-y-1">
              <li><strong class="text-[var(--foreground)]">100% real public streets:</strong> Routes 118k real Austin 1–6 mi commute &amp; everyday trips over a turn-penalized calm-street graph that strongly avoids riding along major Level 3–4 corridors (even those with roadside paths).</li>
              <li><strong class="text-[var(--foreground)]">Continuous spines (&ge;0.65 mi):</strong> Extracts aligned multi-block corridors across arterial crossings, auditing every corridor's Bike Plan coverage, parallel arterial(s) relieved, and exact unsignalized crossings needing a PHB/signal.</li>
              <li><strong class="text-[var(--foreground)]">Score (0–100):</strong> 30% Calm-Street Demand, 25% Major Corridor Relief, 20% Continuity &amp; Comfort, 15% Schools/Parks/Trails, 10% Crossing Readiness &amp; Equity.</li>
            </ul>
          </div>
        </section>

        <!-- Plan Status Multi-Select -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Bike Plan Status</span>
            <span class="flex items-center gap-2 text-xs">
              <button id="psNewBtn" class="underline text-[var(--link)] hover:opacity-80">Off-Plan &amp; Ext.</button>
              <button id="psAllBtn" class="underline text-[var(--muted-foreground)] hover:opacity-80">All</button>
            </span>
          </div>
          <div class="flex flex-wrap gap-1" role="group" aria-label="Filter by Bike Plan status">
            <button data-ps="0" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Off the Map (New)</button>
            <button data-ps="1" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Partial Plan (Ext.)</button>
            <button data-ps="2" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Planned / Unfunded</button>
            <button data-ps="3" class="ps-btn px-2 py-1 rounded-md text-xs border border-[var(--border)]">Existing / Active</button>
          </div>
        </section>

        <!-- Direction & Min Length -->
        <section class="space-y-2.5 pt-2.5 border-t border-[var(--border)]">
          <div class="space-y-1">
            <div class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Corridor Axis</div>
            <div class="grid grid-cols-3 gap-1" role="group" aria-label="Filter by corridor direction">
              <button data-dir="all" class="dir-btn px-2 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">All Axes</button>
              <button data-dir="NS" class="dir-btn px-2 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">North–South</button>
              <button data-dir="EW" class="dir-btn px-2 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">East–West</button>
            </div>
          </div>

          <div class="space-y-1">
            <div class="flex items-center justify-between gap-2 text-xs">
              <label for="minLenSlider" class="font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Min Length</label>
              <span id="minLenReadout" class="font-mono font-semibold tabular-nums">&ge; 0.65 mi</span>
            </div>
            <input id="minLenSlider" type="range" min="0.65" max="1.65" step="0.10" value="0.65" class="w-full accent-[var(--primary)]" />
            <div class="flex justify-between text-[11px] text-[var(--muted-foreground)]">
              <span>0.65 mi</span><span>1.15 mi</span><span>1.65+ mi</span>
            </div>
          </div>

          <div class="space-y-1">
            <div class="flex items-center justify-between gap-2 text-xs">
              <label for="pctSlider" class="font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Show Top</label>
              <span id="pctReadout" class="font-mono font-semibold tabular-nums">All 100%</span>
            </div>
            <input id="pctSlider" type="range" min="15" max="100" step="5" value="100" class="w-full accent-[var(--primary)]" />
            <div class="flex justify-between text-[11px] text-[var(--muted-foreground)]">
              <span>Top 15%</span><span>50%</span><span>All 100%</span>
            </div>
          </div>
        </section>

        <!-- Color Bikeways By -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Color Bikeways By</div>
          <div class="grid grid-cols-3 gap-1" role="group" aria-label="Color bikeways by">
            <button data-cm="status" class="cm-btn px-1.5 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">Plan Status</button>
            <button data-cm="score" class="cm-btn px-1.5 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">Score</button>
            <button data-cm="dir" class="cm-btn px-1.5 py-1 rounded-md text-xs font-semibold border border-[var(--border)]">Axis</button>
          </div>
          <div id="legStatus" class="flex flex-wrap gap-x-2.5 gap-y-1 text-xs text-[var(--muted-foreground)] pt-0.5">
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#e11d48"></span>Off the Map (New)</span>
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#d97706"></span>Partial Plan</span>
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#0284c7"></span>Planned Unfunded</span>
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#059669"></span>Existing / Active</span>
          </div>
          <div id="legScore" class="hidden space-y-0.5 pt-0.5">
            <div class="h-2 rounded-full w-full" style="background:linear-gradient(90deg,#64748b 0%,#f59e0b 45%,#ea580c 75%,#dc2626 100%)"></div>
            <div class="flex justify-between text-xs text-[var(--muted-foreground)]"><span>Lower</span><span>Higher</span><span>Top Priority</span></div>
          </div>
          <div id="legDir" class="hidden flex flex-wrap gap-x-2.5 gap-y-1 text-xs text-[var(--muted-foreground)] pt-0.5">
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#2563eb"></span>North–South</span>
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#0d9488"></span>East–West</span>
            <span class="inline-flex items-center gap-1"><span class="w-3 h-1 rounded-full" style="background:#7c3aed"></span>Diagonal</span>
          </div>
        </section>

        <!-- Map Context Layers -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Map Layers</div>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyBuilt" checked class="accent-[var(--primary)]" />
            <span class="inline-block w-4 h-1 rounded-full shrink-0" style="background:#10b981"></span>
            <span class="truncate">Built Today AAA &amp; Trails (399 mi)</span>
          </label>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyCross" checked class="accent-[var(--primary)]" />
            <span class="inline-block w-2.5 h-2.5 rotate-45 shrink-0" style="background:#f97316"></span>
            <span class="truncate">Arterial Crossings (on selected)</span>
          </label>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyHex" checked class="accent-[var(--primary)]" />
            <span class="inline-block w-3.5 h-3.5 rounded-sm shrink-0" style="background:linear-gradient(135deg,#3b82f6,#14b8a6,#f59e0b,#ef4444)"></span>
            <span class="truncate">Area Cycling Propensity</span>
          </label>
          <label class="flex items-center gap-2 text-xs cursor-pointer">
            <input type="checkbox" id="lyStreets" checked class="accent-[var(--primary)]" />
            <span class="truncate text-[var(--muted-foreground)]">Street Grid, Parks &amp; Labels</span>
          </label>
        </section>

        <!-- Ranked Quick-Jump List -->
        <section class="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold uppercase tracking-wider text-[var(--muted-foreground)]">Top Neighborhood Bikeways</span>
            <span id="listCount" class="text-xs font-mono text-[var(--muted-foreground)]"></span>
          </div>
          <div id="bwList" class="space-y-1"></div>
        </section>
      </div>
    </aside>

    <!-- Interactive Map Viewport -->
    <main class="flex-1 relative min-w-0 min-h-0 overflow-hidden bg-[var(--background)]">
      <canvas id="mapCanvas" role="application" aria-label="Interactive map of Austin Neighborhood Bikeways and Greenways" class="w-full h-full cursor-grab active:cursor-grabbing"></canvas>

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

      <!-- Selected Greenway Inspector Drawer -->
      <div id="inspector" class="hidden absolute bottom-3 right-3 left-3 md:left-auto md:w-[400px] bg-[var(--card)]/95 backdrop-blur border border-[var(--border)] rounded-xl shadow-xl p-3.5 z-20 max-h-[65vh] overflow-y-auto scroll-thin space-y-2.5">
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <div id="inspType" class="text-[11px] font-bold uppercase tracking-wider text-[var(--muted-foreground)]"></div>
            <h3 id="inspTitle" class="text-sm font-bold leading-snug mt-0.5"></h3>
            <div id="inspLimits" class="text-xs text-[var(--muted-foreground)] mt-0.5"></div>
          </div>
          <button id="closeInspBtn" aria-label="Close details" class="px-2 py-0.5 rounded border border-[var(--border)] text-xs text-[var(--muted-foreground)] hover:opacity-80 shrink-0">&times;</button>
        </div>
        <div id="inspBody" class="space-y-2 text-xs"></div>
      </div>

      <!-- Bottom-Left Scale Bar & Interaction Hint -->
      <div class="pointer-events-none absolute bottom-3 left-3 hidden sm:flex items-center gap-2.5 bg-[var(--card)]/85 backdrop-blur border border-[var(--border)] rounded-lg px-2.5 py-1 text-[11px] text-[var(--muted-foreground)] z-10">
        <div class="flex items-center gap-1.5">
          <span id="scaleBarLine" class="inline-block h-0.5 bg-[var(--foreground)]" style="width:50px"></span>
          <span id="scaleBarLabel" class="font-mono font-semibold text-[var(--foreground)]">1 mi</span>
        </div>
        <span>&middot; Click any greenway to inspect parallel arterials avoided &amp; crossing upgrades</span>
      </div>
    </main>
  </div>

  <script>
/*__INJECT_BIKEWAYS_DATA__*/
  </script>

  <script>
  (function () {
    "use strict";

    if (typeof BW_DATA === "undefined") {
      document.getElementById("modeBadge").textContent = "Bikeways map data not loaded.";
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

    // Spatial grid for local residential streets (s1)
    const GX = 16, GY = 20;
    const W = BW_DATA.meta.w, H = BW_DATA.meta.h;
    const cellW = W / GX, cellH = H / GY;
    const s1Grid = Array.from({ length: GX * GY }, () => []);
    for (let i = 0; i < (BW_DATA.s1 || []).length; i++) {
      const arr = decodeLine(BW_DATA.s1[i]);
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
      unitM: BW_DATA.meta.unit_m,
      hexR: BW_DATA.meta.hex_r,
      districts: BW_DATA.districts.map(d => ({ ...d, rings: d.p.map(decodeLine) })),
      parks: BW_DATA.parks.map(decodeLine),
      lakes: BW_DATA.lakes.map(decodeLine),
      creeks: BW_DATA.creeks.map(decodeLine),
      rails: BW_DATA.rails.map(decodeLine),
      s5: BW_DATA.s5.map(decodeLine),
      s4: BW_DATA.s4.map(decodeLine),
      s3: BW_DATA.s3.map(decodeLine),
      s2: BW_DATA.s2.map(decodeLine),
      built: BW_DATA.built.map(decodeLine),
      hex: BW_DATA.hex,
      lm: BW_DATA.lm,
      bws: BW_DATA.bws.map(a => ({
        id: a[0], n: a[1], lim: a[2], dir: a[3], d: a[4], ps: a[5],
        mi: a[6], direct: a[7], pctLoc: a[8], spd: a[9], grade: a[10],
        pctOff: a[11], pctBuilt: a[12],
        nSig: a[13], nUnsig: a[14], sigTxt: a[15], unsigTxt: a[16],
        rel: a[17], parSpd: a[18], parLanes: a[19], parCr: a[20], parKsi: a[21],
        sch: a[22], prk: a[23], stp: a[24], trl: a[25],
        pDem: a[26], pRel: a[27], pCont: a[28], pDest: a[29], pEq: a[30],
        ap: a[31], mSc: a[32], pSc: a[33], mRk: a[34], pRk: a[35],
        cx: a[36], cy: a[37], span: a[38], lat: a[39], lon: a[40],
        lines: a[41].map(decodeLine),
        cross: a[42] || [],
      })),
    };

    const PS_NAMES = ["Off the Map (New Discovery)", "Partial Plan (Missing Extensions)", "Planned / Unfunded Bikeway", "Existing / Active Bikeway"];
    const PS_SHORT = ["Off the Map", "Partial Plan", "Planned Unfunded", "Existing / Active"];
    const PROPENSITY_OPACITY = 0.16;

    // Summary stat in intro blurb
    const offMapMi = G.bws.filter(b => b.ps === 0 || b.ps === 1).reduce((acc, b) => acc + b.mi * (b.pctOff / 100), 0);
    const offEl = document.getElementById("offPlanStat");
    if (offEl) offEl.textContent = `${offMapMi.toFixed(0)}+ miles`;

    const state = {
      mode: "propensity",
      district: "all",
      planStatuses: new Set(["0", "1", "2", "3"]),
      dir: "all",
      minLenMi: 0.65,
      topPct: 100,
      colorMode: "status",
      search: "",
      layers: { built: true, cross: true, hex: true, streets: true },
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
        lakeFill: light ? "rgba(56,189,248,0.36)" : "rgba(56,189,248,0.24)",
        creek: light ? "rgba(14,165,233,0.42)" : "rgba(56,189,248,0.30)",
        rail: light ? "rgba(71,85,105,0.42)" : "rgba(148,163,184,0.34)",
        s1: light ? "rgba(148,163,184,0.44)" : "rgba(148,163,184,0.20)",
        s2: light ? "rgba(100,116,139,0.42)" : "rgba(148,163,184,0.22)",
        s3: light ? "rgba(100,116,139,0.46)" : "rgba(148,163,184,0.26)",
        s4: light ? "rgba(71,85,105,0.50)" : "rgba(148,163,184,0.32)",
        s5Case: light ? "rgba(71,85,105,0.52)" : "rgba(148,163,184,0.40)",
        s5Core: light ? "#e2e8f0" : "#1e293b",
        built: light ? "rgba(5,150,105,0.42)" : "rgba(16,185,129,0.36)",
        psColors: [
          light ? "#e11d48" : "#fb7185", // Off the Map (New)
          light ? "#d97706" : "#fbbf24", // Partial Plan (Ext.)
          light ? "#0284c7" : "#38bdf8", // Planned Unfunded
          light ? "#059669" : "#34d399", // Existing / Active
        ],
        dirColors: {
          NS: light ? "#2563eb" : "#60a5fa",
          EW: light ? "#0d9488" : "#2dd4bf",
          DG: light ? "#7c3aed" : "#a78bfa",
        },
        halo: light ? "#0f172a" : "#ffffff",
        lineHalo: light ? "rgba(255,255,255,0.88)" : "rgba(11,14,19,0.88)",
      };
    }

    function scoreColor(score, light) {
      const stops = [[0, light ? 148 : 100, light ? 163 : 116, light ? 184 : 139], [35, 245, 158, 11], [62, 234, 88, 12], [85, 220, 38, 38]];
      const v = Math.max(0, Math.min(85, score));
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

    function getScore(b) { return state.mode === "propensity" ? b.pSc : b.mSc; }
    function getRank(b) { return state.mode === "propensity" ? b.pRk : b.mRk; }

    function dirGroup(dirStr) {
      if (dirStr.includes("North")) return "NS";
      if (dirStr.includes("East")) return "EW";
      return "DG";
    }

    function getFiltered() {
      const q = state.search.trim().toLowerCase();
      const list = G.bws.filter(b => {
        if (state.district !== "all" && String(b.d) !== state.district) return false;
        if (!state.planStatuses.has(String(b.ps))) return false;
        if (state.dir === "NS" && dirGroup(b.dir) !== "NS") return false;
        if (state.dir === "EW" && dirGroup(b.dir) !== "EW") return false;
        if (b.mi < state.minLenMi - 1e-6) return false;
        if (q && !(
          b.n.toLowerCase().includes(q)
          || (b.lim || "").toLowerCase().includes(q)
          || (b.rel || "").toLowerCase().includes(q)
          || (b.unsigTxt || "").toLowerCase().includes(q)
          || (b.trl || "").toLowerCase().includes(q)
        )) return false;
        return true;
      });
      list.sort((a, b) => getRank(a) - getRank(b));
      state.lastMatchTotal = list.length;
      if (!q && list.length > 0 && state.topPct < 100) {
        return list.slice(0, Math.max(1, Math.round(list.length * (state.topPct / 100))));
      }
      return list;
    }

    function bwColor(b, pal) {
      if (state.colorMode === "score") return scoreColor(getScore(b), pal.light);
      if (state.colorMode === "dir") return pal.dirColors[dirGroup(b.dir)];
      return pal.psColors[b.ps];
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
      state.scale = Math.max(0.15, Math.min(8.0, Math.min(cw, ch) / Math.max(55, spanWorld)));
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

    function updateScaleBar() {
      const metersPerPx = G.unitM / state.scale;
      const milesTarget = (metersPerPx * 80) / 1609.344;
      const niceMiles = [0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10];
      let best = niceMiles[0];
      for (const m of niceMiles) if (m <= milesTarget * 1.35) best = m;
      const lineEl = document.getElementById("scaleBarLine");
      const lblEl = document.getElementById("scaleBarLabel");
      if (lineEl) lineEl.style.width = `${Math.max(24, Math.round((best * 1609.344) / metersPerPx))}px`;
      if (lblEl) lblEl.textContent = `${best} mi`;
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

      // 3. Parks, Lakes & Creeks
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

      ctx.beginPath();
      for (const ln of G.creeks) tracePoly(ln);
      ctx.strokeStyle = pal.creek;
      ctx.lineWidth = Math.max(0.9, Math.min(2.0, sc * 1.5));
      ctx.stroke();

      // 4. 5-Tier Street Basemap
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
          ctx.lineWidth = Math.max(0.7, Math.min(1.5, sc * 0.45));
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
        ctx.lineWidth = Math.max(0.7, Math.min(2.0, sc * 1.05));
        ctx.stroke();

        ctx.beginPath();
        for (const ln of G.s4) tracePoly(ln);
        ctx.strokeStyle = pal.s4;
        ctx.lineWidth = Math.max(1.0, Math.min(2.5, sc * 1.45));
        ctx.stroke();

        ctx.save();
        ctx.beginPath();
        for (const ln of G.rails) tracePoly(ln);
        ctx.strokeStyle = pal.rail;
        ctx.setLineDash([4, 4]);
        ctx.lineWidth = Math.max(0.9, Math.min(1.8, sc * 1.2));
        ctx.stroke();
        ctx.restore();

        const hwyW = Math.max(2.0, Math.min(4.4, sc * 2.8));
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

      // 5. Built Today AAA & Urban Trails (subtle context backbone!)
      if (state.layers.built) {
        ctx.beginPath();
        for (const ln of G.built) tracePoly(ln);
        ctx.strokeStyle = pal.built;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.lineWidth = Math.max(1.3, Math.min(2.8, sc * 2.0));
        ctx.stroke();
      }

      // 6. Neighborhood Bikeways / Greenways (draw lower ranks first so top corridors shine on top)
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      const list = getFiltered();
      for (let i = list.length - 1; i >= 0; i--) {
        const b = list[i];
        const isSel = state.selected && state.selected.id === b.id;
        const isHov = state.hovered && state.hovered.id === b.id;
        const isTop30 = getRank(b) <= 30;
        const col = bwColor(b, pal);

        ctx.beginPath();
        for (const ln of b.lines) tracePoly(ln);

        if (isSel || isHov) {
          ctx.strokeStyle = pal.halo;
          ctx.lineWidth = 9.5;
          ctx.stroke();
        } else if (isTop30) {
          ctx.strokeStyle = pal.lineHalo;
          ctx.lineWidth = Math.max(5.4, Math.min(7.8, sc * 4.8));
          ctx.stroke();
        }

        ctx.strokeStyle = col;
        ctx.globalAlpha = (isSel || isHov || isTop30) ? 1.0 : 0.84;
        ctx.lineWidth = (isSel || isHov)
          ? 5.6
          : (isTop30 ? Math.max(3.6, Math.min(5.6, sc * 3.8)) : Math.max(2.6, Math.min(4.2, sc * 2.8)));
        ctx.stroke();
        ctx.globalAlpha = 1.0;
      }

      // 7. Arterial Crossing Markers on Selected (or Hovered) Greenway
      const activeBw = state.selected || state.hovered;
      if (state.layers.cross && activeBw && activeBw.cross && activeBw.cross.length) {
        for (const [cx, cy, isSig, artName] of activeBw.cross) {
          const sx = toScreenX(cx), sy = toScreenY(cy);
          if (sx < -20 || sx > cw + 20 || sy < -20 || sy > ch + 20) continue;
          if (isSig) {
            ctx.beginPath();
            ctx.arc(sx, sy, 5.5, 0, Math.PI * 2);
            ctx.fillStyle = "#10b981";
            ctx.fill();
            ctx.lineWidth = 2;
            ctx.strokeStyle = pal.halo;
            ctx.stroke();
          } else {
            // Bright orange/red diamond = unsignalized arterial crossing needing PHB / refuge!
            const r = 6.5;
            ctx.beginPath();
            ctx.moveTo(sx, sy - r);
            ctx.lineTo(sx + r, sy);
            ctx.lineTo(sx, sy + r);
            ctx.lineTo(sx - r, sy);
            ctx.closePath();
            ctx.fillStyle = "#f97316";
            ctx.fill();
            ctx.lineWidth = 2;
            ctx.strokeStyle = pal.halo;
            ctx.stroke();
          }
        }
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

      // Floating callout pill for selected bikeway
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
      updateScaleBar();
    }

    function distToSegSq(px, py, x1, y1, x2, y2) {
      const dx = x2 - x1, dy = y2 - y1, lenSq = dx * dx + dy * dy;
      let t = lenSq > 0 ? ((px - x1) * dx + (py - y1) * dy) / lenSq : 0;
      t = Math.max(0, Math.min(1, t));
      const rx = px - (x1 + t * dx), ry = py - (y1 + t * dy);
      return rx * rx + ry * ry;
    }

    function hitTest(sx, sy) {
      const list = getFiltered();
      let best = null, bestD2 = 12 * 12;
      for (let i = 0; i < list.length; i++) {
        const b = list[i];
        for (const arr of b.lines) {
          for (let j = 0; j < arr.length - 2; j += 2) {
            const d2 = distToSegSq(sx, sy, toScreenX(arr[j]), toScreenY(arr[j + 1]), toScreenX(arr[j + 2]), toScreenY(arr[j + 3]));
            if (d2 < bestD2) { bestD2 = d2; best = b; }
          }
        }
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

    function showTooltip(b, clientX, clientY) {
      if (!b) { tooltip.classList.add("hidden"); return; }
      const pal = palette();
      tooltip.innerHTML = `
        <div class="font-bold">${b.n}</div>
        <div class="flex flex-wrap items-center gap-1 mt-1">${badgeHTML(PS_SHORT[b.ps], pal.psColors[b.ps])} <span class="text-[var(--muted-foreground)]">${b.mi.toFixed(2)} mi &middot; ${b.dir}</span></div>
        <div class="text-[var(--muted-foreground)] mt-1">Avoids: <b class="text-[var(--foreground)]">${b.rel}</b></div>
        <div class="mt-0.5">Rank <b>#${getRank(b)}</b> (${getScore(b)}/100) &middot; <b>${b.pctOff.toFixed(0)}%</b> off Bike Plan</div>`;
      tooltip.classList.remove("hidden");
      const tw = tooltip.offsetWidth || 260;
      tooltip.style.left = Math.min(window.innerWidth - tw - 12, clientX + 14) + "px";
      tooltip.style.top = Math.max(12, clientY - 12) + "px";
    }

    function openInspector(b) {
      state.selected = b;
      if (!b) { inspector.classList.add("hidden"); draw(); return; }
      const pal = palette();
      document.getElementById("inspType").innerHTML = `<span class="inline-flex items-center gap-1.5 flex-wrap">D${b.d} &middot; ${b.dir} &middot; ${badgeHTML(PS_NAMES[b.ps], pal.psColors[b.ps])}</span>`;
      document.getElementById("inspTitle").textContent = b.n;
      document.getElementById("inspLimits").textContent = b.lim ? `Limits: ${b.lim}` : "";

      const gmapsUrl = `https://www.google.com/maps/@?api=1&map_action=map&center=${b.lat},${b.lon}&zoom=15`;
      document.getElementById("inspBody").innerHTML = `
        <div class="grid grid-cols-3 gap-2 text-center">
          <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="text-[var(--muted-foreground)]">Length</div>
            <div class="text-base font-bold tabular-nums">${b.mi.toFixed(2)} mi</div>
            <div class="text-[var(--muted-foreground)]">${b.grade}</div>
          </div>
          <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="text-[var(--muted-foreground)]">Off Bike Plan</div>
            <div class="text-base font-bold tabular-nums" style="color:${b.pctOff >= 50 ? 'var(--error)' : 'var(--foreground)'}">${b.pctOff.toFixed(0)}%</div>
            <div class="text-[var(--muted-foreground)]">${b.pctLoc.toFixed(0)}% local street</div>
          </div>
          <div class="p-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="text-[var(--muted-foreground)]">Score / Rank</div>
            <div class="text-base font-bold tabular-nums">#${getRank(b)}</div>
            <div class="text-[var(--muted-foreground)]">${getScore(b)} / 100</div>
          </div>
        </div>

        <div class="p-2.5 rounded-lg bg-[var(--background)] border border-[var(--border)] space-y-1.5">
          <div class="flex justify-between gap-2">
            <span class="text-[var(--muted-foreground)] shrink-0">Avoids Major Corridor(s)</span>
            <span class="font-semibold text-right">${b.rel}</span>
          </div>
          <div class="flex justify-between gap-2 text-[11px]">
            <span class="text-[var(--muted-foreground)]">Calm Street vs Parallel Arterial</span>
            <span class="font-mono font-semibold">${b.spd.toFixed(0)} mph (2 ln) vs ${b.parSpd.toFixed(0)} mph (${b.parLanes.toFixed(0)} ln)</span>
          </div>
          <div class="flex justify-between gap-2 text-[11px]">
            <span class="text-[var(--muted-foreground)]">Parallel Arterial Crashes</span>
            <span class="font-semibold">${b.parCr.toLocaleString()} crashes (${b.parKsi} KSI)</span>
          </div>
        </div>

        <div class="p-2.5 rounded-lg bg-[var(--background)] border border-[var(--border)] space-y-1">
          <div class="font-semibold text-[11px] uppercase tracking-wider text-[var(--muted-foreground)]">Arterial Crossings Inventory</div>
          <div class="flex items-start justify-between gap-2">
            <span class="inline-flex items-center gap-1.5 shrink-0"><span class="w-2.5 h-2.5 rounded-full bg-[#10b981]"></span>Signal / PHB Ready (${b.nSig})</span>
            <span class="text-right text-[var(--muted-foreground)]">${b.sigTxt || (b.nSig ? "Signalized" : "None")}</span>
          </div>
          <div class="flex items-start justify-between gap-2">
            <span class="inline-flex items-center gap-1.5 shrink-0"><span class="w-2.5 h-2.5 rotate-45 bg-[#f97316]"></span>Needs Crossing (${b.nUnsig})</span>
            <span class="text-right font-semibold">${b.unsigTxt || (b.nUnsig ? "Unsignalized arterial" : "None needed!")}</span>
          </div>
        </div>

        <div class="flex flex-wrap gap-1.5 text-[11px]">
          <span class="px-2 py-0.5 rounded-full bg-[var(--background)] border border-[var(--border)]"><b>${b.sch}</b> Schools</span>
          <span class="px-2 py-0.5 rounded-full bg-[var(--background)] border border-[var(--border)]"><b>${b.prk}</b> Parks</span>
          <span class="px-2 py-0.5 rounded-full bg-[var(--background)] border border-[var(--border)]"><b>${b.stp}</b> Transit Stops</span>
          ${b.trl ? `<span class="px-2 py-0.5 rounded-full bg-[var(--background)] border border-[var(--border)]">Links: <b>${b.trl}</b></span>` : ""}
        </div>

        <div class="grid grid-cols-2 gap-x-3 gap-y-1.5 pt-1 border-t border-[var(--border)]">
          ${miniBar("Calm-Street Demand", b.pDem, "var(--chart-1)")}
          ${miniBar("Corridor Relief", b.pRel, "var(--chart-4)")}
          ${miniBar("Continuity & Comfort", b.pCont, "var(--chart-2)")}
          ${miniBar("Schools, Parks & Trails", b.pDest, "var(--chart-3)")}
          ${miniBar("Readiness & Equity", b.pEq, "var(--chart-5)")}
          <div class="flex flex-col justify-end text-[11px] text-[var(--muted-foreground)]">
            <span>Area Demand: <b class="text-[var(--foreground)]">${b.ap}/100</b></span>
          </div>
        </div>

        <div class="pt-1 flex items-center justify-between gap-2">
          <span class="text-[11px] text-[var(--muted-foreground)]">Directness: <b>${Math.round(b.direct * 100)}%</b></span>
          <a href="${gmapsUrl}" target="_blank" rel="noopener noreferrer" class="px-2.5 py-1 rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)] font-semibold hover:opacity-90">
            Inspect on Google Maps &nearr;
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
      stylePills(".dir-btn", state.dir, "dir");
      styleMulti(".ps-btn", state.planStatuses, "ps");

      document.getElementById("legStatus").classList.toggle("hidden", state.colorMode !== "status");
      document.getElementById("legScore").classList.toggle("hidden", state.colorMode !== "score");
      document.getElementById("legDir").classList.toggle("hidden", state.colorMode !== "dir");

      const list = getFiltered();
      const totMi = list.reduce((a, b) => a + b.mi, 0);
      document.getElementById("minLenReadout").textContent = `≥ ${state.minLenMi.toFixed(2)} mi`;
      document.getElementById("pctReadout").textContent = state.topPct >= 100 ? `All (${list.length})` : `Top ${state.topPct}% (${list.length} of ${state.lastMatchTotal})`;
      document.getElementById("listCount").textContent = `${list.length} (${totMi.toFixed(1)} mi)`;
      document.getElementById("modeBadge").innerHTML = `<span class="font-bold">Neighborhood Bikeways</span> <span class="text-[var(--muted-foreground)]">&middot; ${list.length} corridors (${totMi.toFixed(1)} mi) &middot; ${state.mode === "propensity" ? "Area Demand" : "Unweighted"}</span>`;

      const listEl = document.getElementById("bwList");
      if (!list.length) {
        listEl.innerHTML = `<div class="text-xs text-[var(--muted-foreground)] py-3 text-center">No matching bikeways. Broaden filters above.</div>`;
      } else {
        listEl.innerHTML = "";
        for (const b of list.slice(0, 35)) {
          const col = bwColor(b, pal);
          const btn = document.createElement("button");
          btn.className = "w-full text-left p-2 rounded-lg border border-[var(--border)] bg-[var(--background)] hover:opacity-90 flex items-start gap-2";
          btn.innerHTML = `
            <span class="w-2.5 h-2.5 rounded-full mt-1 shrink-0" style="background:${col}"></span>
            <div class="min-w-0 flex-1 space-y-0.5">
              <div class="text-xs font-semibold leading-snug">#${getRank(b)} ${b.n}</div>
              <div class="text-[11px] text-[var(--muted-foreground)] truncate">Avoids: ${b.rel}</div>
              <div class="text-xs text-[var(--muted-foreground)] flex items-center justify-between gap-1 flex-wrap">
                <span>${b.mi.toFixed(2)} mi &middot; ${b.pctOff.toFixed(0)}% off plan</span>
                <span>${badgeHTML(PS_SHORT[b.ps], pal.psColors[b.ps])}</span>
              </div>
            </div>`;
          btn.addEventListener("click", () => {
            flyTo(b.cx, b.cy, Math.max(110, b.span * 2.1));
            openInspector(b);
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

    // Wire UI Controls
    document.querySelectorAll(".mode-btn").forEach(b => b.addEventListener("click", () => { state.mode = b.dataset.mode; syncUI(); }));
    document.querySelectorAll(".cm-btn").forEach(b => b.addEventListener("click", () => { state.colorMode = b.dataset.cm; syncUI(); }));
    document.querySelectorAll(".dir-btn").forEach(b => b.addEventListener("click", () => { state.dir = b.dataset.dir; syncUI(); }));
    document.querySelectorAll(".ps-btn").forEach(b => b.addEventListener("click", () => {
      const k = b.dataset.ps;
      if (state.planStatuses.has(k)) state.planStatuses.delete(k); else state.planStatuses.add(k);
      syncUI();
    }));
    document.getElementById("psNewBtn").addEventListener("click", () => { state.planStatuses = new Set(["0", "1"]); syncUI(); });
    document.getElementById("psAllBtn").addEventListener("click", () => { state.planStatuses = new Set(["0", "1", "2", "3"]); syncUI(); });
    document.getElementById("minLenSlider").addEventListener("input", e => { state.minLenMi = Number(e.target.value); syncUI(); });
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

    const bindCheck = (id, key) => document.getElementById(id).addEventListener("change", e => { state.layers[key] = e.target.checked; draw(); });
    bindCheck("lyBuilt", "built");
    bindCheck("lyCross", "cross");
    bindCheck("lyHex", "hex");
    bindCheck("lyStreets", "streets");

    document.getElementById("zoomInBtn").addEventListener("click", () => { state.scale = Math.min(10.0, state.scale * 1.4); draw(); });
    document.getElementById("zoomOutBtn").addEventListener("click", () => { state.scale = Math.max(0.12, state.scale / 1.4); draw(); });
    document.getElementById("resetViewBtn").addEventListener("click", fitCitywide);
    document.getElementById("closeInspBtn").addEventListener("click", () => openInspector(null));

    const sb = document.getElementById("sidebar");
    document.getElementById("toggleSidebarBtn").addEventListener("click", () => { sb.classList.toggle("hidden"); sb.classList.toggle("flex"); });
    document.getElementById("closeSidebarBtn").addEventListener("click", () => { sb.classList.add("hidden"); sb.classList.remove("flex"); });

    window.addEventListener("keydown", e => {
      if (e.key === "Escape" && !inspector.classList.contains("hidden")) openInspector(null);
    });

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


def _encode_geom_lines(geom, x0: float, y0: float, unit_m: float, tol_m: float = 12.0) -> list[str]:
    if geom is None or geom.is_empty:
        return []
    g = geom.simplify(tol_m, preserve_topology=False) if tol_m > 0 else geom
    parts: list[LineString] = []
    if isinstance(g, LineString):
        parts = [g]
    elif isinstance(g, MultiLineString):
        parts = list(g.geoms)
    else:
        for p in getattr(g, "geoms", []):
            if isinstance(p, LineString):
                parts.append(p)
    out: list[str] = []
    for ln in parts:
        pts = [(int(round((x - x0) / unit_m)), int(round((y - y0) / unit_m))) for x, y in ln.coords]
        dedup = [pts[0]]
        for p in pts[1:]:
            if p != dedup[-1]:
                dedup.append(p)
        if len(dedup) >= 2:
            out.append(encode_coords(dedup))
    return out


def main() -> None:
    # Load base projected vector layers from the existing interactive map payload
    map_src = (ROOT / "data/outputs/public_map/austin_bike_network_map.html").read_text(encoding="utf-8")
    m = re.search(r"const MAP_DATA = (\{.*?\});\n", map_src)
    assert m, "MAP_DATA not found in austin_bike_network_map.html"
    base = json.loads(m.group(1))

    # Recover exact x0, y0, unit_m used by build_interactive_map.py
    segs = gpd.read_parquet(ROOT / "data/outputs/segment_grid/austin_street_segments_scored.parquet")
    seg_by_id = {str(r["segment_id"]): r.geometry.centroid for _, r in segs.iterrows()}
    unit_m = float(base["meta"]["unit_m"])
    xs, ys = [], []
    for s in base["segs"][:150]:
        pt = seg_by_id.get(s[0])
        if pt is not None:
            xs.append(pt.x - s[26] * unit_m)
            ys.append(pt.y - s[27] * unit_m)
    x0 = float(pd.Series(xs).median())
    y0 = float(pd.Series(ys).median())

    bws = gpd.read_parquet(ROOT / "data/outputs/bikeways/austin_neighborhood_bikeways.parquet")
    bws_wgs = bws.to_crs("EPSG:4326")

    ps_map = {
        "Off the Map (New Discovery)": 0,
        "Partial Plan (Missing Extensions)": 1,
        "Planned / Unfunded Bikeway": 2,
        "Existing / Active Bikeway": 3,
    }

    bws_out = []
    for idx, r in bws.iterrows():
        enc_lines = _encode_geom_lines(r.geometry, x0, y0, unit_m, tol_m=10.0)
        if not enc_lines:
            continue
        b = r.geometry.bounds
        cx = round(((b[0] + b[2]) * 0.5 - x0) / unit_m, 1)
        cy = round(((b[1] + b[3]) * 0.5 - y0) / unit_m, 1)
        span = round(max(b[2] - b[0], b[3] - b[1]) / unit_m, 1)
        mid_wgs = bws_wgs.geometry.iloc[idx].centroid

        # Convert arterial crossing points to map grid coords
        raw_cross = json.loads(r["crossing_pts_json"]) if pd.notna(r["crossing_pts_json"]) else []
        cross_grid = [
            [round((px - x0) / unit_m, 1), round((py - y0) / unit_m, 1), int(is_s), str(anm)[:30]]
            for px, py, is_s, anm in raw_cross
        ]

        bws_out.append([
            str(r["bikeway_id"]),
            str(r["corridor_name"])[:58],
            str(r["limits"])[:58] if pd.notna(r["limits"]) else "",
            str(r["direction"]),
            int(r["council_district"]) if pd.notna(r["council_district"]) else 0,
            ps_map.get(str(r["plan_status"]), 0),
            round(float(r["length_mi"]), 2),
            round(float(r["directness"]), 2),
            round(float(r["pct_local_calm"]), 1),
            round(float(r["avg_speed_mph"]), 1),
            str(r["grade_profile"]),
            round(float(r["pct_off_plan"]), 1),
            round(float(r["pct_built"]), 1),
            int(r["n_sig_crossings"]),
            int(r["n_unsig_crossings"]),
            str(r["sig_crossings"])[:64] if pd.notna(r["sig_crossings"]) else "",
            str(r["unsig_crossings"])[:64] if pd.notna(r["unsig_crossings"]) else "",
            str(r["relieves_corridors"])[:64] if pd.notna(r["relieves_corridors"]) else "",
            round(float(r["parallel_arterial_mph"]), 1),
            round(float(r["parallel_arterial_lanes"]), 1),
            int(r["parallel_arterial_crashes"]),
            int(r["parallel_arterial_ksi"]),
            int(r["n_schools"]),
            int(r["n_parks"]),
            int(r["n_transit_stops"]),
            str(r["connects_trails"])[:48] if pd.notna(r["connects_trails"]) else "",
            round(float(r["score_demand"]), 1),
            round(float(r["score_relief"]), 1),
            round(float(r["score_continuity"]), 1),
            round(float(r["score_destinations"]), 1),
            round(float(r["score_readiness_equity"]), 1),
            round(float(r["area_cycling_propensity"]), 1),
            round(float(r["bikeway_main_score"]), 1),
            round(float(r["bikeway_prop_score"]), 1),
            int(r["main_rank"]),
            int(r["prop_rank"]),
            cx, cy, span,
            round(float(mid_wgs.y), 5),
            round(float(mid_wgs.x), 5),
            enc_lines,
            cross_grid,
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
        "bws": bws_out,
    }

    html = HTML_TEMPLATE.replace(
        "/*__INJECT_BIKEWAYS_DATA__*/",
        "const BW_DATA = " + json.dumps(payload, separators=(",", ":")) + ";",
        1,
    )

    # Verify JS syntax
    scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
        tf.write("\n;\n".join(scripts))
        tmp = tf.name
    res = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"JS syntax check failed for bikeways.html:\n{res.stderr}")

    out_pub = ROOT / "data/outputs/public_map/austin_neighborhood_bikeways.html"
    out_pub.write_text(html, encoding="utf-8")
    out_art = ARTIFACT_DIR / "austin_neighborhood_bikeways.html"
    out_art.write_text(html, encoding="utf-8")
    print(f"[BikewaysPage] Built {out_pub.name} ({len(html)/1024:.1f} KB, {len(bws_out)} bikeways) and passed node --check!")


if __name__ == "__main__":
    main()
