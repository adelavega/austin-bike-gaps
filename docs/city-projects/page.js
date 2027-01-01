/* The City Projects page: map, lists, money bars and table, all drawn from CITY_PROJECTS in data.js.
   Row: id, n name, e extent, s status, done, m miles, c cost in $M, rec cost is the City's, p easier riding and q connections (% of our bar),
   gain and use (commuters), hurt (killed or seriously hurt since 2021), why, g lines in 10 m units. */
(() => {
  "use strict";
  const { base, rows } = CITY_PROJECTS;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
  const num = (x) => x.toLocaleString("en-US");
  const usd = (c) => "$" + c.toFixed(c >= 10 ? 1 : 2) + "M";
  const pct = (p) => num(p >= 1000 ? Math.round(p / 100) * 100 : Math.round(p)) + "%";
  const cost = (r) => usd(r.c) + (r.rec ? "" : " est.");
  const about = (r) => [r.e, r.s, r.m + "\u00a0mi"].filter(Boolean).map(esc).join(" · ");
  for (const r of rows) r.best = Math.max(r.p, r.q);

  // --- lists ------------------------------------------------------------------------------------------------------
  const weak = rows.filter((r) => r.best < 50);
  weak.filter((r) => r.done).forEach((r, i) => { r.tag = String(i + 1); });
  weak.filter((r) => !r.done).forEach((r, i) => { r.tag = String.fromCharCode(65 + i); });
  const go = (r) => `<button type="button" class="go" data-id="${r.id}">${esc(r.n)}</button>`;
  const bars = (r) => `<div class="bars${r.best < 50 ? "" : " ok"}">` + [["Easier riding", r.p], ["Connections", r.q]]
    .map(([t, v]) => `<span>${t}</span><div class="bar"><i style="width:${Math.min(v, 100)}%"></i></div><b>${pct(v)}</b>`).join("") + "</div>";
  const item = (r) => `<li><span class="tag${r.done ? "" : " open"}">${r.tag}</span><div>${go(r)}<p class="small">${about(r)}</p>${bars(r)}
    <p class="nums"><span><b>${cost(r)}</b></span> <span><b>${num(r.gain)}</b> gain</span> <span><b>${num(r.use)}</b> use it</span></p><p class="why">${esc(r.why)}</p></div></li>`;
  $("done").innerHTML = weak.filter((r) => r.done).map(item).join("");
  $("soon").innerHTML = weak.filter((r) => !r.done).map(item).join("");
  $("turned").innerHTML = rows.filter((r) => r.p < 50 && r.q >= 50).sort((a, b) => b.q - a.q)
    .map((r) => `<div>${go(r)}<p class="small">${about(r)}</p>${bars(r)}<p class="why">${esc(r.why)}</p></div>`).join("");
  const over = weak.map((r) => [r, r.c * (1 - r.best / 100)]).sort((a, b) => b[1] - a[1]).slice(0, 8).map((x) => x[0]), most = Math.max(...over.map((r) => r.c));
  $("money").innerHTML = over.map((r) => `<div class="row"><div><b>${esc(r.n)}</b><p class="small">${esc(r.e)}</p></div>
    <div><div class="paid" style="width:${(100 * r.c) / most}%"><i style="width:${r.best}%"></i></div><p class="small"><b>${cost(r)}</b> for what ${usd((r.c * r.best) / 100)} buys on our list</p></div></div>`).join("");
  $("strong").innerHTML = rows.filter((r) => r.c >= 1).sort((a, b) => b.p - a.p).slice(0, 6)
    .map((r) => `<div><strong>${(r.p / 100).toFixed(1)}×</strong><div>${go(r)}<p class="small">${about(r)} · ${num(r.gain)} gain</p></div></div>`).join("");

  // --- table ------------------------------------------------------------------------------------------------------
  const COLS = [["Project", "", "name"], ["Miles", "m"], ["Cost", "c"], ["Gain", "gain"], ["Use it", "use"], ["Easier riding", "p"], ["Connections", "q"], ["Hurt", "hurt"]];
  let by = "", dir = 1, show = "";
  const table = () => {
    $("heads").innerHTML = COLS.map(([t, f, c = ""]) => `<th scope="col" class="${c}"${by === f ? ` aria-sort="${dir > 0 ? "ascending" : "descending"}"` : ""}>${f ? `<button type="button" data-by="${f}">${t}</button>` : t}</th>`).join("");
    const some = rows.filter((r) => show === "" || r.done === +show);
    if (by) some.sort((a, b) => dir * (a[by] - b[by]));
    $("rows").innerHTML = some.map((r) => `<tr><td class="name">${esc(r.n)}<span>${about(r).replace(/ · [^·]*$/, "")}</span></td><td>${r.m}</td><td>${cost(r)}</td><td>${num(r.gain)}</td><td>${num(r.use)}</td><td>${pct(r.p)}</td><td>${pct(r.q)}</td><td>${r.hurt}</td></tr>`).join("");
  };
  $("heads").addEventListener("click", (e) => {
    const f = e.target.dataset.by;
    if (!f) return;
    dir = by === f ? -dir : -1;
    by = f;
    table();
    $("heads").querySelector(`[data-by=${f}]`).focus();
  });
  $("which").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    show = b.dataset.show;
    for (const x of $("which").children) { x.setAttribute("aria-pressed", x === b); x.classList.toggle("seg-on", x === b); }
    table();
  });
  table();

  // --- map --------------------------------------------------------------------------------------------------------
  const PLACES = [["Downtown", 1870, 2764], ["The Domain", 2025, 1268], ["Airport", 2617, 3528], ["Lakeline", 1360, 497]];
  const cv = $("map"), g = cv.getContext("2d"), land = Object.fromEntries(["city", "lake", "fw", "art"].map((k) => [k, new Path2D(base[k])]));
  for (const r of rows) {
    r.path = new Path2D();
    for (const a of r.g) for (let i = 0; i < a.length; i += 2) r.path[i ? "lineTo" : "moveTo"](a[i], a[i + 1]);
  }
  const xs = rows.flatMap((r) => r.g.flatMap((a) => a.filter((_, i) => i % 2 === 0))), ys = rows.flatMap((r) => r.g.flatMap((a) => a.filter((_, i) => i % 2)));
  const [X0, X1, Y0, Y1] = [xs.reduce((a, b) => Math.min(a, b)), xs.reduce((a, b) => Math.max(a, b)), ys.reduce((a, b) => Math.min(a, b)), ys.reduce((a, b) => Math.max(a, b))];
  const view = { cx: 0, cy: 0, x0: 0, y0: 0, scale: 1, home: 1 }, ink = {};
  const sx = (x) => cv.clientWidth / 2 + (x - view.cx) * view.scale, sy = (y) => cv.clientHeight / 2 + (y + view.cy) * view.scale;
  let picked = null, tags = [];
  const color = (r) => ink[r.best >= 100 ? "good" : r.best >= 50 ? "mid" : "weak"];
  const colors = () => { const s = getComputedStyle($("mapbox")); for (const k of ["good", "mid", "weak", "on", "land", "lake", "road", "line", "foreground", "muted-foreground"]) ink[k] = s.getPropertyValue("--" + k).trim(); };

  // the weak projects' labels sit just above their lines and push each other apart
  const place = () => {
    tags = rows.filter((r) => r.tag).map((r, i) => {
      const a = r.g.reduce((p, q) => (q.length > p.length ? q : p)), m = Math.floor((a.length - 2) / 4) * 2;
      const x = sx((a[m] + a[m + 2]) / 2), y = sy((a[m + 1] + a[m + 3]) / 2);
      return { r, x0: x, y0: y, x: x + i * 0.01, y: y - 15 };
    });
    for (let n = 0; n < 80; n++) tags.forEach((a, i) => tags.slice(i + 1).forEach((b) => {
      const dx = b.x - a.x, dy = b.y - a.y, q = Math.hypot(dx, dy) || 1, m = (25 - q) / 2 / q;
      if (m > 0) { a.x -= dx * m; a.y -= dy * m; b.x += dx * m; b.y += dy * m; }
    }));
  };
  const draw = () => {
    const d = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight, s = view.scale, z = Math.min(2.2, Math.sqrt(s / view.home));
    if (cv.width !== Math.round(w * d) || cv.height !== Math.round(h * d)) { cv.width = Math.round(w * d); cv.height = Math.round(h * d); }
    g.setTransform(d, 0, 0, d, 0, 0);
    g.clearRect(0, 0, w, h);
    g.setTransform(d * s, 0, 0, d * s, d * sx(0), d * sy(0));
    g.lineCap = g.lineJoin = "round";
    const line = (p, c, px) => { g.strokeStyle = c; g.lineWidth = px / s; g.stroke(p); };
    g.fillStyle = ink.land; g.fill(land.city, "evenodd");
    g.fillStyle = ink.lake; g.fill(land.lake, "evenodd");
    line(land.art, ink.road, 0.7 * z); line(land.fw, ink.road, 2 * z);
    for (const r of rows) if (r.best >= 50 && r.best < 100) line(r.path, ink.mid, 2 * z);
    for (const r of rows) if (r.best >= 100) line(r.path, ink.good, 2.2 * z);
    for (const r of rows) if (r.tag) {
      line(r.path, ink.land, 6.5 * z);
      if (!r.done) g.setLineDash([(5 * z) / s, (5.5 * z) / s]);
      line(r.path, ink.weak, 3.6 * z);
      g.setLineDash([]);
    }
    if (picked) { line(picked.path, ink.foreground, 9 * z); line(picked.path, color(picked), 4 * z); }
    g.setTransform(d, 0, 0, d, 0, 0);
    g.textAlign = "center"; g.textBaseline = "middle";
    g.font = '600 14px "IBM Plex Sans", system-ui, sans-serif';
    place();
    for (const [t, px, py] of PLACES) {
      const x = sx(px), y = sy(py), half = g.measureText(t).width / 2;
      if (tags.some((q) => Math.abs(q.x - x) < half + 16 && Math.abs(q.y - y) < 21)) continue;
      g.lineWidth = 4; g.strokeStyle = ink.land; g.strokeText(t, x, y); g.fillStyle = ink["muted-foreground"]; g.fillText(t, x, y);
    }
    g.font = '700 14px "IBM Plex Sans", system-ui, sans-serif';
    for (const t of tags) if (Math.hypot(t.x - t.x0, t.y - t.y0) > 19) { g.beginPath(); g.moveTo(t.x0, t.y0); g.lineTo(t.x, t.y); g.strokeStyle = ink.weak; g.lineWidth = 1.3; g.stroke(); }
    for (const t of tags) {
      g.beginPath(); g.arc(t.x, t.y, 11, 0, 7);
      g.lineWidth = 4; g.strokeStyle = t.r === picked ? ink.foreground : ink.land; g.stroke();
      g.fillStyle = t.r.done ? ink.weak : ink.land; g.fill();
      g.lineWidth = 2; g.strokeStyle = ink.weak; g.stroke();
      g.fillStyle = t.r.done ? ink.on : ink.weak; g.fillText(t.r.tag, t.x, t.y + 0.5);
    }
  };
  const hint = $("pick").innerHTML;
  const choose = (r) => {
    picked = r;
    $("pick").innerHTML = r ? `<b>${r.tag ? r.tag + ". " : ""}${esc(r.n)}</b>${about(r)}<br>${cost(r)} · ${num(r.gain)} gain · ${num(r.use)} use it<br>Easier riding ${pct(r.p)} · Connections ${pct(r.q)} of our bar` : hint;
    draw();
  };
  const tap = (x, y) => {
    let hit = null, least = 22;
    for (const t of tags) { const q = Math.hypot(t.x - x, t.y - y); if (q < least) { least = q; hit = t.r; } }
    if (!hit) {
      least = 16;
      for (const r of rows) for (const a of r.g) for (let i = 2; i < a.length; i += 2) {
        const ax = sx(a[i - 2]), ay = sy(a[i - 1]), dx = sx(a[i]) - ax, dy = sy(a[i + 1]) - ay, l = dx * dx + dy * dy;
        const t = l ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / l)) : 0, q = Math.hypot(ax + t * dx - x, ay + t * dy - y) - (r.tag ? 3 : 0);
        if (q < least) { least = q; hit = r; }
      }
    }
    choose(hit);
  };
  const MOST = 2.5, move = mapGestures(cv, view, draw, tap, MOST);
  const fit = () => Math.min((cv.clientWidth - 24) / (X1 - X0), (cv.clientHeight - 36) / (Y1 - Y0));
  const home = () => { view.x0 = view.cx = (X0 + X1) / 2; view.y0 = view.cy = -(Y0 + Y1) / 2; view.home = view.scale = fit(); move.show(); };
  $("in").onclick = () => move.zoom(1.7);
  $("out").onclick = () => move.zoom(1 / 1.7);
  $("fit").onclick = () => { choose(null); home(); };
  document.addEventListener("click", (e) => {
    const b = e.target.closest(".go");
    if (!b) return;
    const r = rows[+b.dataset.id], x = r.g.flatMap((a) => a.filter((_, i) => i % 2 === 0)), y = r.g.flatMap((a) => a.filter((_, i) => i % 2));
    const [a, c, f, h] = [Math.min(...x), Math.max(...x), Math.min(...y), Math.max(...y)];
    view.scale = Math.max(view.home, Math.min(MOST, view.home * 9, 0.55 * Math.min(cv.clientWidth / (c - a + 1), cv.clientHeight / (h - f + 1))));
    view.cx = (a + c) / 2; view.cy = -(f + h) / 2;
    choose(r);
    move.show();
    $("mapbox").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  });
  addEventListener("themechange", () => { colors(); draw(); });
  new ResizeObserver(() => {
    if (!cv.clientWidth) return;
    const k = view.scale / view.home;
    if (k > 1.02) { view.home = fit(); view.scale = view.home * k; draw(); } else home();
  }).observe(cv);
  colors();
  home();
  if (document.fonts) document.fonts.ready.then(draw);
})();
