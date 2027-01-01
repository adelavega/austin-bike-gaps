/* The map and options on each bikeway's report page. The page sets NB = {key, plan, map}; plan is null on routes we have not modeled block by block. */
(function () {
  "use strict";
  const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const activeTab = NB.key;
  const MAPS = { [activeTab]: NB.map };
  const PLANS = [NB.plan || { key: activeTab, options: [{ zones: { build: "build", there: "there" } }] }];
  const activeOptByCor = { [activeTab]: PLANS[0].defaultOpt || 0 };
  let activeYear = "2015";
  let selectedPinId = null;

  const corCanvas = document.getElementById("corMap");
  const corCtx = corCanvas.getContext("2d");
  const corView = { cx: 0, cy: 0, scale: 1, key: null };

  // high, med, calm and lane are traffic on a modeled route. build and there are for routes we have not modeled yet
  const ZONE_COLOR = {
    build: "#009e73",
    there: "#56b4e9",
    high: "#c2410c",
    med: "#e69f00",
    calm: "#009e73",
    lane: "#0072b2",
  };

  function resetCorView(key) {
    const m = MAPS[key];
    if (!m) return;
    corView.key = key;
    const rect = corCanvas.getBoundingClientRect();
    const w = Math.max(300, rect.width || 800), h = Math.max(320, rect.height || 490);
    let rMinX = 1e9, rMaxX = -1e9, rMinY = 1e9, rMaxY = -1e9;
    for (const s of m.segs) {
      for (let i = 0; i < s.pts.length; i += 2) {
        if (s.pts[i] < rMinX) rMinX = s.pts[i];
        if (s.pts[i] > rMaxX) rMaxX = s.pts[i];
        if (s.pts[i + 1] < rMinY) rMinY = s.pts[i + 1];
        if (s.pts[i + 1] > rMaxY) rMaxY = s.pts[i + 1];
      }
    }
    corView.cx = (rMinX + rMaxX) / 2;
    corView.cy = (rMinY + rMaxY) / 2;
    const spanX = Math.max(60, (rMaxX - rMinX) * 1.3);
    const spanY = Math.max(60, (rMaxY - rMinY) * 1.2);
    corView.scale = corView.home = Math.min((w - 56) / spanX, (h - 56) / spanY);
    corView.x0 = corView.cx;
    corView.y0 = corView.cy;
    hand.show();
  }

  function corToScreen(x, y, w, h) {
    return [(x - corView.cx) * corView.scale + w / 2, (corView.cy - y) * corView.scale + h / 2];
  }

  function getActivePins(key) {
    const m = MAPS[key];
    if (!m) return [];
    const oi = activeOptByCor[key] || 0;
    return m.pins.filter((p) => p.opts.includes(oi));
  }

  function drawCorMap() {
    const m = MAPS[activeTab];
    const p = PLANS.find((x) => x.key === activeTab);
    if (!m || !p) return;
    const opt = p.options[activeOptByCor[activeTab] || 0] || p.options[0];
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = corCanvas.getBoundingClientRect();
    const w = Math.max(300, rect.width || 800), h = Math.max(320, rect.height || 490);
    if (corCanvas.width !== Math.round(w * dpr) || corCanvas.height !== Math.round(h * dpr)) {
      corCanvas.width = Math.round(w * dpr);
      corCanvas.height = Math.round(h * dpr);
    }
    corCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const dark = document.documentElement.classList.contains("dark");
    corCtx.fillStyle = dark ? "#11161d" : "#f7f6f0";
    corCtx.fillRect(0, 0, w, h);

    const g = m.grid;
    function strokeLines(arr, color, lw) {
      if (!arr || !arr.length) return;
      corCtx.strokeStyle = color;
      corCtx.lineWidth = lw;
      corCtx.lineCap = "round";
      corCtx.lineJoin = "round";
      corCtx.beginPath();
      for (const ln of arr) {
        for (let i = 0; i < ln.length; i += 2) {
          const [sx, sy] = corToScreen(ln[i], ln[i + 1], w, h);
          if (i === 0) corCtx.moveTo(sx, sy); else corCtx.lineTo(sx, sy);
        }
      }
      corCtx.stroke();
    }

    strokeLines(g.creeks, dark ? "rgba(86,180,233,0.22)" : "rgba(56,152,216,0.28)", 2.2);
    strokeLines(g.s1, dark ? "rgba(148,163,184,0.22)" : "rgba(120,130,138,0.34)", Math.max(1, Math.min(2.2, corView.scale * 0.35)));
    strokeLines(g.s2, dark ? "rgba(148,163,184,0.34)" : "rgba(100,112,122,0.45)", 2.0);
    strokeLines(g.s3, dark ? "rgba(148,163,184,0.42)" : "rgba(85,98,110,0.52)", 2.6);
    strokeLines(g.s4, dark ? "rgba(203,213,225,0.42)" : "rgba(71,85,105,0.52)", 3.8);
    strokeLines(g.s5, dark ? "rgba(226,232,240,0.52)" : "rgba(51,65,85,0.62)", 5.4);
    strokeLines(g.built, dark ? "rgba(86,180,233,0.48)" : "rgba(0,114,178,0.36)", 2.6);

    for (const s of m.segs) {
      let state = (opt.zones && opt.zones[s.zone]) || "calm";
      if (activeYear === "2023" && opt.over23 === "0 mi" && (state === "high" || state === "med")) state = "calm";
      const col = ZONE_COLOR[state] || "#009e73";
      strokeLines([s.pts], dark ? "#0d1117" : "#ffffff", 11.5);
      strokeLines([s.pts], col, 6.8);
    }

    corCtx.font = "600 13px 'IBM Plex Sans', sans-serif";
    corCtx.textAlign = "center";
    corCtx.textBaseline = "middle";
    // names step aside for the markers, the zoom buttons and each other, or are left out
    const taken = getActivePins(activeTab).map((pn) => corToScreen(pn.x, pn.y, w, h)).map(([x, y]) => [x - 11, y - 11, x + 11, y + 11]);
    taken.push([w - 56, 0, w, 156]);
    for (const [text, lx, ly] of m.labels) {
      const [ax, ay] = corToScreen(lx, ly, w, h);
      if (ax < 0 || ax > w || ay < 0 || ay > h) continue;
      const tw = corCtx.measureText(text).width + 10;
      const spot = [[0, 0], [0, -20], [0, 20], [tw / 2 + 10, 0], [-tw / 2 - 10, 0], [0, -34], [0, 34]].map(([dx, dy]) => [ax + dx, ay + dy]).find(([x, y]) =>
        x - tw / 2 >= 4 && x + tw / 2 <= w - 4 && y >= 14 && y <= h - 14 && taken.every((b) => x + tw / 2 < b[0] || x - tw / 2 > b[2] || y + 10 < b[1] || y - 10 > b[3]));
      if (!spot) continue;
      const [sx, sy] = spot;
      taken.push([sx - tw / 2, sy - 10, sx + tw / 2, sy + 10]);
      corCtx.fillStyle = dark ? "rgba(13,17,23,0.82)" : "rgba(255,254,250,0.86)";
      corCtx.fillRect(sx - tw / 2, sy - 10, tw, 20);
      corCtx.fillStyle = dark ? "#cbd5e1" : "#334155";
      corCtx.fillText(text, sx, sy + 0.5);
    }

    const activePins = getActivePins(activeTab);
    for (const pn of activePins) {
      const [sx, sy] = corToScreen(pn.x, pn.y, w, h);
      if (sx < -20 || sx > w + 20 || sy < -20 || sy > h + 20) continue;
      const isSel = pn.id === selectedPinId;
      if (isSel) {
        corCtx.beginPath();
        corCtx.arc(sx, sy, 16, 0, Math.PI * 2);
        corCtx.fillStyle = dark ? "rgba(255,255,255,0.22)" : "rgba(17,22,27,0.16)";
        corCtx.fill();
      }
      corCtx.lineWidth = isSel ? 3 : 2.2;
      corCtx.strokeStyle = dark ? "#0d1117" : "#ffffff";

      if (pn.kind === "half") {
        corCtx.save();
        corCtx.translate(sx, sy);
        corCtx.rotate(Math.PI / 4);
        corCtx.fillStyle = "#e2551f";
        corCtx.fillRect(-7.5, -7.5, 15, 15);
        corCtx.strokeRect(-7.5, -7.5, 15, 15);
        corCtx.restore();
      } else if (pn.kind === "full") {
        corCtx.beginPath();
        corCtx.arc(sx, sy, 9.5, 0, Math.PI * 2);
        corCtx.fillStyle = "#991b1b";
        corCtx.fill();
        corCtx.stroke();
        corCtx.strokeStyle = "#ffffff";
        corCtx.lineWidth = 2.2;
        corCtx.beginPath();
        corCtx.moveTo(sx - 4.5, sy); corCtx.lineTo(sx + 4.5, sy);
        corCtx.stroke();
      } else if (pn.kind === "beacon") {
        corCtx.fillStyle = "#0072b2";
        corCtx.fillRect(sx - 8, sy - 8, 16, 16);
        corCtx.strokeRect(sx - 8, sy - 8, 16, 16);
        corCtx.fillStyle = "#ffffff";
        corCtx.beginPath();
        corCtx.arc(sx, sy, 3.2, 0, Math.PI * 2);
        corCtx.fill();
      } else if (pn.kind === "lane") {
        corCtx.beginPath();
        corCtx.arc(sx, sy, 8.5, 0, Math.PI * 2);
        corCtx.fillStyle = "#0284c7";
        corCtx.fill();
        corCtx.stroke();
      } else {
        corCtx.beginPath();
        corCtx.arc(sx, sy, 7.5, 0, Math.PI * 2);
        corCtx.fillStyle = "#009e73";
        corCtx.fill();
        corCtx.stroke();
      }
    }
  }

  function renderPinCard() {
    const el = document.getElementById("corPinCard");
    const activePins = getActivePins(activeTab);
    const pn = activePins.find((x) => x.id === selectedPinId);
    if (!pn) {
      el.classList.add("hidden");
      return;
    }
    const kindLabel = {
      half: "Half closure (partial diverter)",
      full: "Full traffic diverter",
      beacon: "Arterial crossing beacon / signal",
      lane: "Protected bike lane",
      built: "Existing / planned bikeway link",
    }[pn.kind] || "Corner note";
    el.classList.remove("hidden");
    el.innerHTML = `
      <div class="flex items-start justify-between gap-3">
        <div>
          <div class="text-[13px] font-semibold text-[var(--link)]">${esc(kindLabel)}</div>
          <div class="font-bold text-[var(--foreground)] mt-0.5">${esc(pn.name)}</div>
          <p class="text-[var(--muted-foreground)] mt-1 leading-snug">${esc(pn.detail)}</p>
        </div>
        <button type="button" id="closePinBtn" class="text-[var(--muted-foreground)] hover:text-[var(--foreground)] text-xl font-bold w-11 h-11 -mt-2 -mr-3 shrink-0" aria-label="Close corner note">&times;</button>
      </div>`;
    document.getElementById("closePinBtn").onclick = () => { selectedPinId = null; renderPinCard(); drawCorMap(); };
  }

  const hand = mapGestures(corCanvas, corView, drawCorMap, (px, py) => {
    let best = null, bestD = 26;
    for (const pn of getActivePins(activeTab)) {
      const [sx, sy] = corToScreen(pn.x, pn.y, corCanvas.clientWidth, corCanvas.clientHeight);
      const d = Math.hypot(sx - px, sy - py);
      if (d < bestD) { bestD = d; best = pn.id; }
    }
    selectedPinId = best;
    renderPinCard();
    drawCorMap();
  }, 20);
  document.getElementById("corZin").onclick = () => hand.zoom(1.5);
  document.getElementById("corZout").onclick = () => hand.zoom(1 / 1.5);
  document.getElementById("corZfit").onclick = () => resetCorView(activeTab);
  let fitted = 0;
  new ResizeObserver(() => { if (corCanvas.clientWidth !== fitted) { fitted = corCanvas.clientWidth; resetCorView(activeTab); } else drawCorMap(); }).observe(corCanvas);
  if (document.fonts) document.fonts.ready.then(drawCorMap);

  function renderCorridorReport(key) {
    const p = PLANS.find((x) => x.key === key);
    if (!p) return;
    const oi = activeOptByCor[key] || 0;
    const opt = p.options[oi] || p.options[0];

    document.getElementById("corOptBar").innerHTML = p.options.map((o, idx) => {
      const on = idx === oi;
      const style = on
        ? "background:var(--foreground);color:var(--background);border-color:var(--foreground)"
        : "background:var(--background);color:var(--foreground);border-color:var(--border)";
      return `<button type="button" data-oi="${idx}" aria-pressed="${on ? "true" : "false"}" style="${style}" class="px-3 min-h-[44px] rounded-md border font-semibold nav-tr">${esc(o.btn)}</button>`;
    }).join("");
    document.querySelectorAll("#corOptBar [data-oi]").forEach((b) => {
      b.addEventListener("click", () => {
        activeOptByCor[key] = Number(b.dataset.oi);
        selectedPinId = null;
        renderCorridorReport(key);
        drawCorMap();
      });
    });

    document.querySelectorAll(".yr-btn").forEach((b) => {
      const on = b.dataset.yr === activeYear;
      b.style.background = on ? "var(--primary)" : "transparent";
      b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)";
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });

    const overVal = activeYear === "2015" ? opt.over15 : opt.over23;
    const isOk = opt.maxN <= 2000;
    document.getElementById("corStats").innerHTML = `
      <div>
        <div class="text-[13px] font-medium text-[var(--muted-foreground)]">Average cars / day</div>
        <div class="text-2xl font-extrabold tabular-nums mt-0.5">${esc(opt.avg)}</div>
        <div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">${opt.maxN === 0 ? "Physically separated lane" : "Modeled on shared blocks"}</div>
      </div>
      <div>
        <div class="text-[13px] font-medium text-[var(--muted-foreground)]">Busiest shared block</div>
        <div class="text-2xl font-extrabold tabular-nums mt-0.5" style="color:${isOk ? "var(--success)" : "var(--error)"}">${esc(opt.max)}</div>
        <div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">${isOk ? "Meets NACTO ≤ 2,000 limit" : "Above NACTO 2,000 limit"}</div>
      </div>
      <div>
        <div class="text-[13px] font-medium text-[var(--muted-foreground)]">Miles over 2,000 (${activeYear})</div>
        <div class="text-2xl font-extrabold tabular-nums mt-0.5" style="color:${overVal === "0 mi" ? "var(--success)" : "var(--foreground)"}">${esc(overVal)}</div>
        <div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">2015: ${esc(opt.over15)} &middot; 2023 est: ${esc(opt.over23)}</div>
      </div>
      <div>
        <div class="text-[13px] font-medium text-[var(--muted-foreground)]">Driver detour &amp; cost</div>
        <div class="text-2xl font-extrabold tabular-nums mt-0.5">${esc(opt.cost)}</div>
        <div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">Max extra drive: ${esc(opt.drive)}</div>
      </div>`;

    const maxScale = Math.max(3500, ...p.options.map((o) => o.maxN || 0));
    const limitPct = Math.min(95, (2000 / maxScale) * 100).toFixed(1);
    document.getElementById("corCompare").innerHTML = p.options.map((o, idx) => {
      const on = idx === oi;
      const pct = o.maxN === 0 ? 0 : Math.min(100, (o.maxN / maxScale) * 100).toFixed(1);
      const barColor = o.maxN === 0 ? "#0072b2" : (o.maxN <= 2000 ? "#009e73" : "#c2410c");
      return `
        <button type="button" data-pickoi="${idx}" class="text-left rounded-md border p-4 flex flex-col justify-start gap-2 nav-tr ${on ? "border-[var(--primary)] bg-[var(--accent)]/60 ring-1 ring-[var(--primary)]" : "border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)]"}">
          <div class="flex items-start justify-between gap-2">
            <div class="font-semibold text-sm text-[var(--foreground)]">${esc(o.name)}</div>
            <span class="text-[13px] font-bold tabular-nums whitespace-nowrap text-[var(--muted-foreground)]">${esc(o.cost)}</span>
          </div>
          <div class="relative h-5 rounded bg-[var(--card)] border border-[var(--border)] overflow-hidden">
            ${o.maxN === 0
              ? `<div class="h-full w-full flex items-center pl-2 text-[13px] font-semibold text-white" style="background:#0072b2">Physically separated protected bike lane</div>`
              : `<div class="h-full" style="width:${pct}%;background:${barColor}"></div>`}
            <div title="NACTO 2,000 cars/day limit" style="left:${limitPct}%" class="absolute top-0 bottom-0 w-0.5 border-l-2 border-dashed border-[var(--foreground)] opacity-75"></div>
          </div>
          <div class="flex flex-wrap justify-between gap-2 text-[13px] tabular-nums text-[var(--muted-foreground)]">
            <span>Peak: <strong class="text-[var(--foreground)]">${esc(o.max)}</strong> &middot; Avg: ${esc(o.avg)}</span>
            <span>Spillover: ${esc(o.gain)}</span>
          </div>
          <p class="text-[13px] text-[var(--muted-foreground)] leading-snug">${esc(o.desc)}</p>
        </button>`;
    }).join("");

    document.querySelectorAll("#corCompare [data-pickoi]").forEach((b) => {
      b.addEventListener("click", () => {
        activeOptByCor[key] = Number(b.dataset.pickoi);
        selectedPinId = null;
        renderCorridorReport(key);
        drawCorMap();
      });
    });

    renderPinCard();
  }

  if (NB.plan) {
    renderCorridorReport(activeTab);
    document.querySelectorAll(".yr-btn").forEach((b) => b.addEventListener("click", () => { activeYear = b.dataset.yr; renderCorridorReport(activeTab); drawCorMap(); }));
  }
  window.addEventListener("themechange", drawCorMap);
})();
