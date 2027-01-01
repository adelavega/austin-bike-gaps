/* The bikeways landing page: a map of all the routes, the picked route beside it, and the index. The page sets NB_DATA = {backdrop, routes, plans}. */
(function () {
  "use strict";
  const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const comma = (s) => String(s || "").replace(/(\d{1,3})(\d{3})(?= \(|;|$)/g, "$1,$2");
  const ROUTES = NB_DATA.routes;
  const BG = NB_DATA.backdrop;
  const PLANS = NB_DATA.plans;

  // Older links such as #grover go to that street's own page
  const old = ROUTES.find((r) => r.detail && "#" + r.detail === location.hash.toLowerCase());
  if (old) { location.replace(old.href); return; }
  if (location.hash.toLowerCase() === "#grover") { location.replace("bikeways/tisdale-to-grover.html"); return; }

  let activeYear = "2015";
  let selectedOrder = 1;

  const canvas = document.getElementById("nbMap");
  const ctx = canvas.getContext("2d");
  const xs = ROUTES.flatMap((r) => r.lines.flatMap((l) => l.filter((v, i) => i % 2 === 0)));
  const ys = ROUTES.flatMap((r) => r.lines.flatMap((l) => l.filter((v, i) => i % 2 === 1)));
  const [bx0, by0, bx1, by1] = [Math.min(...xs) - 40, Math.min(...ys) - 30, Math.max(...xs) + 40, Math.max(...ys) + 30];
  const cx0 = (bx0 + bx1) / 2, cy0 = (by0 + by1) / 2;
  const view = { cx: cx0, cy: cy0, scale: 1 };

  function resetCityView() {
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(300, rect.width || 560), h = Math.max(300, rect.height || 470);
    view.cx = cx0;
    view.cy = cy0;
    view.scale = view.home = Math.min((w - 40) / (bx1 - bx0), (h - 40) / (by1 - by0));
    view.x0 = view.cx;
    view.y0 = view.cy;
    hand.show();
  }

  function focusRoute(r) {
    let minx = 1e9, maxx = -1e9, miny = 1e9, maxy = -1e9;
    for (const flat of r.lines) {
      for (let i = 0; i < flat.length; i += 2) {
        if (flat[i] < minx) minx = flat[i];
        if (flat[i] > maxx) maxx = flat[i];
        if (flat[i + 1] < miny) miny = flat[i + 1];
        if (flat[i + 1] > maxy) maxy = flat[i + 1];
      }
    }
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(300, rect.width || 560), h = Math.max(300, rect.height || 470);
    view.cx = (minx + maxx) / 2;
    view.cy = (miny + maxy) / 2;
    const spanX = Math.max(120, (maxx - minx) * 1.9);
    const spanY = Math.max(120, (maxy - miny) * 1.9);
    view.scale = Math.min(4.2, Math.max(view.home, Math.min(w / spanX, h / spanY)));
    hand.show();
  }

  function toScreen(x, y, w, h) {
    return [(x - view.cx) * view.scale + w / 2, (view.cy - y) * view.scale + h / 2];
  }

  function routeColor(r) {
    if (r.detail === "south5th") return "#0072b2";
    if (r.detail) return "#009e73";
    return "#e69f00";
  }

  function drawCityMap() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    const w = Math.max(300, rect.width || 560), h = Math.max(300, rect.height || 470);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const dark = document.documentElement.classList.contains("dark");
    ctx.fillStyle = dark ? "#11161d" : "#f5f7f9";
    ctx.fillRect(0, 0, w, h);

    ctx.fillStyle = dark ? "#16324a" : "#d4e8f7";
    for (const poly of BG.lakes) {
      if (poly.length < 6) continue;
      ctx.beginPath();
      for (let i = 0; i < poly.length; i += 2) {
        const [sx, sy] = toScreen(poly[i], poly[i + 1], w, h);
        if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
      }
      ctx.closePath();
      ctx.fill();
    }

    function strokeBg(arr, col, lw) {
      ctx.strokeStyle = col;
      ctx.lineWidth = lw;
      ctx.beginPath();
      for (const ln of arr) {
        for (let i = 0; i < ln.length; i += 2) {
          const [sx, sy] = toScreen(ln[i], ln[i + 1], w, h);
          if (i === 0) ctx.moveTo(sx, sy); else ctx.lineTo(sx, sy);
        }
      }
      ctx.stroke();
    }
    strokeBg(BG.s4, dark ? "rgba(148,163,184,0.18)" : "rgba(100,116,139,0.22)", 1);
    strokeBg(BG.s5, dark ? "rgba(148,163,184,0.34)" : "rgba(71,85,105,0.34)", 2);
    strokeBg(BG.built, dark ? "rgba(86,180,233,0.30)" : "rgba(0,114,178,0.22)", 1.4);

    const ordered = [...ROUTES].sort((a, b) => (a.order === selectedOrder ? 1 : b.order === selectedOrder ? -1 : 0));
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    const badges = [];
    for (const r of ordered) {
      const isSel = r.order === selectedOrder;
      if (isSel) strokeBg(r.lines, dark ? "#ffffff" : "#11161b", 8.5);
      ctx.globalAlpha = isSel ? 1 : 0.85;
      strokeBg(r.lines, routeColor(r), isSel || r.detail === "south5th" ? 5.2 : 3.2);
      ctx.globalAlpha = 1;

      const line = r.lines.reduce((a, b) => (b.length > a.length ? b : a));
      const along = (f) => { const i = Math.round((line.length / 2 - 1) * f) * 2; return toScreen(line[i], line[i + 1], w, h); };
      const clear = (p) => Math.min(99, ...badges.map((q) => Math.hypot(p[0] - q[0], p[1] - q[1])));
      const spots = [0.5, 0.35, 0.65, 0.2, 0.8, 0, 1].map(along);
      const spot = spots.find((p) => clear(p) >= 24) || spots.reduce((a, b) => (clear(b) > clear(a) ? b : a));
      badges.push(spot);
      const [mx, my] = spot;
      if (mx > 8 && mx < w - 8 && my > 8 && my < h - 8) {
        ctx.beginPath();
        ctx.arc(mx, my, isSel ? 12 : 10, 0, Math.PI * 2);
        ctx.fillStyle = routeColor(r);
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = dark ? "#0d1117" : "#ffffff";
        ctx.stroke();
        ctx.fillStyle = "#ffffff";
        ctx.font = "700 12px 'IBM Plex Sans', sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(String(r.order), mx, my + 0.5);
        ctx.textBaseline = "alphabetic";
      }
    }

    // place names last, each only where it does not cover a route, a number or another name
    ctx.font = "500 13px 'IBM Plex Sans', sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineWidth = 3.5;
    ctx.lineJoin = "round";
    ctx.strokeStyle = dark ? "#11161d" : "#f5f7f9";
    ctx.fillStyle = dark ? "#9aa7b6" : "#4b5563";
    const dots = ROUTES.flatMap((r) => r.lines.flatMap((l) => l.map((v, i) => i % 2 ? null : toScreen(v, l[i + 1], w, h)).filter(Boolean)));
    const used = [[w - 64, 0, w, 150]];
    for (const [name, x, y] of BG.lm) {
      const [sx, sy] = toScreen(x, y, w, h), half = ctx.measureText(name).width / 2 + 4;
      const b = [sx - half, sy - 10, sx + half, sy + 10];
      if (b[0] < 2 || b[2] > w - 2 || b[1] < 2 || b[3] > h - 2) continue;
      if (used.some((o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1])) continue;
      if (dots.some(([px, py]) => px > b[0] - 6 && px < b[2] + 6 && py > b[1] - 6 && py < b[3] + 6)) continue;
      used.push(b);
      ctx.strokeText(name, sx, sy);
      ctx.fillText(name, sx, sy);
    }
    ctx.textBaseline = "alphabetic";
  }

  const hand = mapGestures(canvas, view, drawCityMap, (px, py) => {
    let best = null, bestD = 24;
    for (const r of ROUTES) {
      for (const ln of r.lines) {
        for (let i = 0; i < ln.length; i += 2) {
          const [sx, sy] = toScreen(ln[i], ln[i + 1], canvas.clientWidth, canvas.clientHeight);
          const d = Math.hypot(sx - px, sy - py);
          if (d < bestD) { bestD = d; best = r.order; }
        }
      }
    }
    if (best !== null) selectRoute(best, false);
  }, 8);
  document.getElementById("nbZin").onclick = () => hand.zoom(1.5);
  document.getElementById("nbZout").onclick = () => hand.zoom(1 / 1.5);
  document.getElementById("nbZfit").onclick = resetCityView;
  let fitted = 0;
  new ResizeObserver(() => { if (canvas.clientWidth !== fitted) { fitted = canvas.clientWidth; resetCityView(); } else drawCityMap(); }).observe(canvas);

  function renderDetail() {
    const r = ROUTES.find((x) => x.order === selectedOrder) || ROUTES[0];
    const badge = r.detail === "south5th"
      ? `<span class="inline-block px-2 py-0.5 rounded text-[13px] font-semibold text-white" style="background:#0072b2">Full traffic simulator</span>`
      : r.detail
      ? `<span class="inline-block px-2 py-0.5 rounded text-[13px] font-semibold text-white" style="background:#009e73">Block-level calming map</span>`
      : `<span class="inline-block px-2 py-0.5 rounded text-[13px] font-semibold text-[#11161b]" style="background:#e69f00">Citywide priority corridor</span>`;
    const actionBtn = `<a href="${r.href}" class="inline-flex items-center justify-center w-full min-h-[46px] px-4 rounded-md bg-[var(--primary)] text-[var(--primary-foreground)] text-[15px] font-semibold text-center hover:opacity-90 nav-tr">${r.detail === "south5th" ? "Open the South 5th plan &amp; simulator" : r.detail ? `Open ${esc(r.name)} interactive report &amp; map` : `Open the ${esc(r.name)} report`} &rarr;</a>`;

    document.getElementById("nbDetail").innerHTML = `
      <div class="space-y-3.5">
        <div class="flex items-center justify-between gap-2">
          <span class="text-[13px] font-semibold text-[var(--muted-foreground)]">Corridor #${r.order} of ${ROUTES.length}</span>
          ${badge}
        </div>
        ${r.detail === "south5th" ? `<p class="text-[15px] font-semibold" style="color:var(--success)">Highest leverage: it would help more commuters than any other route.</p>` : ""}
        <div>
          <h3 class="text-xl font-bold tracking-[-0.02em] text-[var(--foreground)]">${esc(r.name)}</h3>
          <p class="text-[13px] text-[var(--muted-foreground)] mt-0.5">${esc(r.limits)} &middot; ${esc(r.hoods)}</p>
        </div>
        <div class="grid grid-cols-3 gap-3 py-3 border-y border-[var(--border)] tabular-nums">
          <div><div class="text-[13px] text-[var(--muted-foreground)]">Length</div><div class="font-bold text-base">${r.mi.toFixed(1)} mi</div><div class="text-[13px] text-[var(--muted-foreground)]">${r.miWork.toFixed(1)} to build</div></div>
          <div><div class="text-[13px] text-[var(--muted-foreground)]">Planning cost</div><div class="font-bold text-base">$${r.cost.toFixed(2)}M</div><div class="text-[13px] text-[var(--muted-foreground)]">${r.diverters} diverter${r.diverters === 1 ? "" : "s"}</div></div>
          <div><div class="text-[13px] text-[var(--muted-foreground)]">+Commuters</div><div class="font-bold text-base" style="color:var(--success)">+${r.comm.toLocaleString()}</div><div class="text-[13px] text-[var(--muted-foreground)]">#${r.spendRank} on the <a class="text-[var(--link)] underline underline-offset-2" href="index.html#p${r.spendRank}">spending map</a></div></div>
        </div>
        <div class="space-y-2 text-[15px]">
          <div><strong class="text-[var(--foreground)]">Recommended work:</strong> <span class="text-[var(--muted-foreground)]">${esc(r.toBuild)}</span></div>
          <div><strong class="text-[var(--foreground)]">Traffic check:</strong> <span class="text-[var(--muted-foreground)]">${esc(comma(r.count || r.busiest))}</span></div>
          ${r.crossings ? `<div><strong class="text-[var(--foreground)]">Major crossings:</strong> <span class="text-[var(--muted-foreground)]">${esc(r.crossings.replace(/; RM 2222.*/, "").replace(/\$575k/g, "(about $575,000)"))}</span></div>` : ""}
          <div class="bg-[var(--card)] border border-[var(--border)] rounded p-3 text-[13px] text-[var(--muted-foreground)] leading-relaxed"><strong class="text-[var(--foreground)]">Key consideration:</strong> ${esc(r.catch)}</div>
        </div>
      </div>
      ${actionBtn}`;
  }

  function renderIndex() {
    document.getElementById("nbIndexBody").innerHTML = ROUTES.map((r) => {
      const on = r.order === selectedOrder;
      const depth = `<a href="${r.href}" class="inline-flex items-center min-h-[44px] text-[var(--link)] font-semibold hover:underline">${r.detail === "south5th" ? "Plan &amp; simulator" : r.detail ? "Report &amp; map" : "Report"} &rarr;</a>`;
      return `
        <tr data-order="${r.order}" class="cursor-pointer nav-tr ${on ? "bg-[var(--accent)]" : "hover:bg-[var(--card)]"}">
          <td class="py-2.5 pl-2 pr-2 tabular-nums font-bold" style="color:${routeColor(r)}">${r.order}</td>
          <td class="py-2.5 px-2">
            <div class="font-semibold text-[var(--foreground)]">${esc(r.name)}</div>
            <div class="hidden sm:block text-[13px] text-[var(--muted-foreground)]">${esc(r.hoods)} &middot; ${esc(r.limits)}</div>
            <div class="sm:hidden text-[13px] text-[var(--muted-foreground)] tabular-nums">${r.mi.toFixed(1)} miles, $${r.cost.toFixed(1)}M, #${r.spendRank} on the spending list</div>
            <div class="sm:hidden text-[15px]">${depth}</div>
          </td>
          <td class="hidden sm:table-cell py-2.5 px-2 text-right tabular-nums whitespace-nowrap">${r.mi.toFixed(2)} <span class="text-[13px] text-[var(--muted-foreground)]">(${r.miWork.toFixed(2)})</span></td>
          <td class="hidden sm:table-cell py-2.5 px-2 text-right tabular-nums whitespace-nowrap">$${r.cost.toFixed(2)}M</td>
          <td class="py-2.5 px-2 text-right tabular-nums font-semibold" style="color:var(--success)">+${r.comm.toLocaleString()}</td>
          <td class="hidden sm:table-cell py-2.5 px-2 text-right tabular-nums whitespace-nowrap">#${r.spendRank} ($${r.spendCum.toFixed(1)}M)</td>
          <td class="hidden sm:table-cell py-2.5 pl-2 pr-2 text-right whitespace-nowrap">${depth}</td>
        </tr>`;
    }).join("");

    document.querySelectorAll("#nbIndexBody tr[data-order]").forEach((tr) => {
      tr.addEventListener("click", (e) => { if (e.target.closest("a")) return; selectRoute(Number(tr.dataset.order), true); canvas.scrollIntoView({ block: "center" }); });
    });
  }

  function selectRoute(order, zoom) {
    selectedOrder = order;
    const r = ROUTES.find((x) => x.order === order);
    if (zoom && r) focusRoute(r); else drawCityMap();
    renderDetail();
    renderIndex();
  }

  function renderOverChart() {
    document.querySelectorAll(".yr-btn").forEach((b) => {
      const on = b.dataset.yr === activeYear;
      b.style.background = on ? "var(--primary)" : "transparent";
      b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)";
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    const is15 = activeYear === "2015";
    const totalToday = PLANS.reduce((s, p) => s + (is15 ? p.over2015[0] : p.over2023[0]), 0);
    const totalMid = PLANS.reduce((s, p) => s + (is15 ? p.over2015[1] : p.over2023[1]), 0);
    const totalPick = PLANS.reduce((s, p) => s + (is15 ? p.over2015[2] : p.over2023[2]), 0);
    document.getElementById("yrCaption").textContent =
      `Across ${PLANS.length} modeled routes: ${totalToday.toFixed(2)} mi today -> ${totalMid.toFixed(2)} mi starter/cushions -> ${totalPick.toFixed(2)} mi recommended`;

    document.getElementById("overChart").innerHTML = PLANS.map((p) => {
      const vals = is15 ? p.over2015 : p.over2023;
      const max = 2.0;
      return `
        <a href="${p.href}" class="block p-2 rounded hover:bg-[var(--card)] nav-tr">
          <div class="flex flex-wrap items-baseline justify-between gap-2 text-[15px] mb-1">
            <span class="font-semibold text-[var(--foreground)]">${esc(p.name)} <span class="font-normal text-[var(--muted-foreground)]">(${p.miles} mi)</span></span>
            <span class="tabular-nums text-[13px] text-[var(--muted-foreground)]">Today <strong>${vals[0]} mi</strong> &rarr; ${p.overLabels[1]} <strong>${vals[1]} mi</strong> &rarr; Rec. <strong style="color:var(--success)">${vals[2]} mi</strong></span>
          </div>
          <div class="grid grid-cols-3 gap-2">
            <div class="h-2.5 rounded-[2px] bg-[var(--card)] border border-[var(--border)] overflow-hidden"><div style="width:${Math.min(100, (vals[0] / max) * 100).toFixed(1)}%;background:var(--chart-4)" class="h-full"></div></div>
            <div class="h-2.5 rounded-[2px] bg-[var(--card)] border border-[var(--border)] overflow-hidden"><div style="width:${Math.min(100, (vals[1] / max) * 100).toFixed(1)}%;background:var(--chart-3)" class="h-full"></div></div>
            <div class="h-2.5 rounded-[2px] bg-[var(--card)] border border-[var(--border)] overflow-hidden"><div style="width:${Math.min(100, (vals[2] / max) * 100).toFixed(1)}%;background:var(--chart-2)" class="h-full"></div></div>
          </div>
        </a>`;
    }).join("");
  }

  document.querySelectorAll(".yr-btn").forEach((b) => b.addEventListener("click", () => { activeYear = b.dataset.yr; renderOverChart(); }));
  window.addEventListener("themechange", drawCityMap);
  renderOverChart();
  renderDetail();
  renderIndex();
})();
