/* The spending map. Data comes from data.js (scripts/20_build_spending_map.py); streets.js adds detail when zoomed in.
   It runs on two pages. The landing page colors projects by what this budget buys. The details page (<svg data-mode="type">) colors them by how they
   would be built: in the street, off the street, or as a Neighborhood Bikeway. City projects that likely have money already are never in the budgets.
   Both pages hide them until the visitor turns on a switch. High-cost projects are numbered by how many people they would help. The landing page's
   switch adds only the top ones; the details page has them all. */
(() => {
"use strict";
const $ = i => document.getElementById(i), NS = "http://www.w3.org/2000/svg";
const esc = s => String(s).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";");
const num = n => n.toLocaleString("en-US"), usd = c => c < 0.995 ? `$${Math.round(c * 1000)}k` : `$${c.toFixed(1)}M`;
const L = D.list, G = D.gaps, X = D.high, F = D.paid, T = D.t, svg = $("map"), ALL = 999, DETAIL = svg.dataset.mode === "type";
let cap = DETAIL ? ALL : 15, high = DETAIL, paid = false, type = "all", sel = null;     // sel: {k: "p" project, "h" high-cost project, "f" funded City project or "g" gap, i: index}
const TOP = 10, known = i => DETAIL || i < TOP;     // the high-cost projects this map shows
const TYPE = { in: "Fits in the street", off: "Path off the street", nb: "Neighborhood Bikeway" };

svg.innerHTML = `<path class="city" d="${D.city}"/><path class="lake" d="${D.lake}"/><path class="fw" transform="scale(.1)" d="${D.fw}"/><g class="tiles"></g>`
  + `<g transform="scale(.1)">${F.map(f => `<path class="f" d="${f.p}"/><path class="f in" d="${f.p}"/>`).join("")}${X.filter((h, i) => known(i)).map(h => `<path class="h" d="${h.p}"/>`).join("")}${L.map((r, i) => r.e ? `<path class="s q e" data-e="${i}" d="${r.e}"/>` : "").join("")}`
  + `${L.map((r, i) => `<path id="s${i}" d="${r.p}"/>`).join("")}<path class="halo" id="halo"/><path class="sel" id="sel"/><path id="selTop"/></g>`
  + X.map(() => `<path class="stem"/>`).join("") + Object.entries(D.at).map(([k, p]) => `<text class="pl" x="${p[0]}" y="${p[1]}">${esc(k)}</text>`).join("") + `<g id="streetNames"></g>` + X.map((h, i) => `<g class="rank"><circle/><text>${i + 1}</text></g>`).join("")
  + L.map(r => `<text class="nm ${DETAIL ? "t-" + r.y : r.k === "q" ? "q" : ""}">${esc(r.s)}</text>`).join("") + X.map(h => `<text class="hn">${esc(h.s)}</text>`).join("") + F.map(f => `<text class="fn">${esc(f.s)}</text>`).join("") + `<text class="nm" id="gapName" style="fill:var(--sm-gap)"></text>`;

// ---- the view: center x and y in map units (10 m each), and k map units per screen pixel. k0 shows the whole city
const V = { x: D.w / 2, y: D.h / 2, k: 0 }, clamp = (v, a, b) => Math.min(b, Math.max(a, v)), still = () => matchMedia("(prefers-reduced-motion:reduce)").matches;
const names = [...svg.querySelectorAll(".nm:not(#gapName)")], highNames = [...svg.querySelectorAll(".hn")], paidNames = [...svg.querySelectorAll(".fn")], ranks = [...svg.querySelectorAll(".rank")], stems = [...svg.querySelectorAll(".stem")], places = [...svg.querySelectorAll(".pl")], layer = svg.querySelector(".tiles"), byLength = L.map((r, i) => i).sort((a, b) => L[b].m - L[a].m);
const ASIDE = [[0, 0], ...[20, 32, 44].flatMap(r => [-90, 90, 180, 0, -135, -45, 135, 45].map(a => [Math.round(r * Math.cos(a * Math.PI / 180)), Math.round(r * Math.sin(a * Math.PI / 180))]))];     // where a number can go when its line is crowded, in pixels
let tiles = [], W = 0, H = 0, k0 = 1, aim = null, frame = 0, soon = 0;
const inside = v => { v.k = clamp(v.k, 0.4, k0); const f = 1 - v.k / k0, a = f * (D.w / 2 + W * v.k * 0.3), b = f * (D.h / 2 + H * v.k * 0.3); v.x = clamp(v.x, D.w / 2 - a, D.w / 2 + a); v.y = clamp(v.y, D.h / 2 - b, D.h / 2 + b); return v; };
const pool = [];
function paint() {
  if (!W) return;
  const { x, y, k } = V, near = k < k0 * 0.98;
  svg.setAttribute("viewBox", [x - W * k / 2, y - H * k / 2, W * k, H * k].map(n => n.toFixed(2)).join(" "));
  svg.classList.toggle("z", near);
  $("zin").disabled = k <= 0.401; $("zout").disabled = !near;
  if ($("whole")) $("whole").hidden = !near && !sel;
  // closer in, detailed streets appear one 3 km tile at a time
  const fine = tiles.length && k < k0 * 0.6, small = k < 2.6, seen = [];
  tiles.forEach(t => {
    const [a, b, c, d] = t.b, on = fine && c > x - W * k / 2 && a < x + W * k / 2 && d > y - H * k / 2 && b < y + H * k / 2;
    if (on) {
      seen.push(t);
      if (!t.g) { t.g = document.createElementNS(NS, "g"); t.g.innerHTML = ["l", "m"].map(c => t[c] ? `<path class="${c}" transform="scale(${c === "l" ? 0.2 : 0.1})" d="${t[c]}"/>` : "").join(""); t.side = t.g.querySelector(".l"); layer.append(t.g); }
      if (t.side) t.side.style.display = small ? "" : "none";
    }
    if (t.g) t.g.style.display = on ? "" : "none";
  });
  // names: the picked line, then places, then the list, then other streets, each only where it has room
  const used = [[W - 66, 0, W, 112], [0, H - 22, 190, H]];
  const fits = (cx, cy, n) => {
    const w = n * 3.9 + 4; let px = (cx - x) / k; px = clamp(px + W / 2, 0, W) === px + W / 2 ? clamp(px + W / 2, w, Math.max(w, W - w)) : -1e4;
    const py = (cy - y) / k + H / 2, b = [px - w, py - 15, px + w, py + 5];
    if (px < 0 || b[1] < 0 || b[3] > H || used.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1])) return null;
    used.push(b); return x + (px - W / 2) * k;
  };
  if (!near) places.forEach(t => fits(...(t.p = t.p || [+t.getAttribute("x"), +t.getAttribute("y")]), t.textContent.length));
  const put = (t, at, ty) => { t.style.display = at == null ? "none" : ""; if (at != null) { t.setAttribute("font-size", 13 * k); t.setAttribute("x", at); t.setAttribute("y", ty); } };
  const gn = $("gapName"); put(gn, null);
  if (sel && sel.k === "g") { const g = G[sel.i], t = g.s.replace(/ \(.*/, ""); gn.textContent = t; put(gn, fits(g.o[0], g.o[1] - 11 * k, t.length), g.o[1] - 11 * k); }
  const mine = sel && sel.k === "p" ? sel.i : -1;
  // the numbers of the high-cost projects, each on its line or tied to it by a short stroke. The top ones come first, the rest once zoomed in
  const picked = (c, i) => sel && sel.k === c && sel.i === i, dashed = svg.classList.contains("high");
  X.map((h, i) => i).sort((a, b) => picked("h", b) - picked("h", a) || a - b).forEach(i => {
    const g = ranks[i], h = X[i], ok = picked("h", i) || dashed && known(i) && (i < TOP || k < k0 * 0.6), a = (h.mid[0] - x) / k + W / 2, b = (h.mid[1] - y) / k + H / 2;
    const d = ok && ASIDE.find(([p, q]) => a + p > 11 && a + p < W - 11 && b + q > 11 && b + q < H - 11 && !used.some(o => a + p - 11 < o[2] && a + p + 11 > o[0] && b + q - 11 < o[3] && b + q + 11 > o[1]));
    g.style.display = stems[i].style.display = d ? "" : "none"; h.at = d ? [a + d[0], b + d[1]] : null; if (!d) return;
    used.push([h.at[0] - 11, h.at[1] - 11, h.at[0] + 11, h.at[1] + 11]);
    stems[i].setAttribute("d", `M${h.mid[0]} ${h.mid[1]}l${d[0] * k} ${d[1] * k}`);                 // under the place names, so it never cuts through one
    g.setAttribute("transform", `translate(${h.mid[0] + d[0] * k} ${h.mid[1] + d[1] * k}) scale(${k})`);
  });
  const extraName = (c, i) => {
    const [S, N, on] = c === "h" ? [X, highNames, high && known(i) || picked(c, i)] : [F, paidNames, paid], h = S[i], up = h.at ? 17 : 11, o = h.at ? [x + (h.at[0] - W / 2) * k, y + (h.at[1] - H / 2) * k] : h.o;
    put(N[i], on && (k < k0 * 0.6 || picked(c, i)) ? fits(o[0], o[1] - up * k, h.s.length) : null, o[1] - up * k);
  };
  if (sel && (sel.k === "h" || sel.k === "f")) extraName(sel.k, sel.i);
  if (mine >= 0) put(names[mine], fits(L[mine].o[0], L[mine].o[1] - 11 * k, L[mine].s.length), L[mine].o[1] - 11 * k);
  places.forEach(t => { t.p = t.p || [+t.getAttribute("x"), +t.getAttribute("y")]; put(t, near && k < 1.4 ? null : near ? fits(...t.p, t.textContent.length) : t.p[0], t.p[1]); });
  for (const [c, S] of [["h", X], ["f", F]]) S.forEach((h, i) => { if (!(sel && sel.k === c && sel.i === i)) extraName(c, i); });
  byLength.forEach(i => { if (i === mine) return; const o = L[i].o, ty = o[1] - 11 * k; put(names[i], k < k0 * 0.6 && shown(L[i]) ? fits(o[0], ty, L[i].s.length) : null, ty); });
  let n = 0; const listed = new Set(L.filter((r, i) => names[i].style.display === "").map(r => r.s));
  if (fine && k < 3.4) for (const t of seen) for (const [s, a, b, big] of t.n) {
    if (listed.has(s) || !big && k > 1) continue;
    const at = fits(a, b - 3 * k, s.length); if (at == null) continue; listed.add(s);
    const e = pool[n] || (pool[n] = $("streetNames").appendChild(document.createElementNS(NS, "text"))); n++;
    e.setAttribute("class", "st"); if (e.textContent !== s) e.textContent = s; put(e, at, b - 3 * k);
  }
  for (; n < pool.length; n++) pool[n].style.display = "none";
}
window.addStreets = t => { tiles = t; paint(); };
const paintSoon = () => { if (!soon) soon = requestAnimationFrame(() => { soon = 0; paint(); }); };
const halt = () => { cancelAnimationFrame(frame); aim = null; };
function go(x, y, k) {
  halt(); const b = inside({ x, y, k }); if (still() || !W) { Object.assign(V, b); return paint(); }
  const a = { ...V }, t0 = performance.now(); aim = b;
  const step = t => { const q = clamp((t - t0) / 280, 0, 1), e = 1 - (1 - q) ** 3, k = a.k * (b.k / a.k) ** e, f = Math.abs(a.k - b.k) < 1e-6 ? e : (a.k - k) / (a.k - b.k); Object.assign(V, q < 1 ? { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f, k } : b); paint(); if (q < 1) frame = requestAnimationFrame(step); else aim = null; };
  frame = requestAnimationFrame(step);
}
/** The view that zooms by f and keeps the point px, py on the screen where it is. */
const zoomed = (v, px, py, f) => { const k = clamp(v.k / f, 0.4, k0), d = v.k - k; return inside({ x: v.x + (px - W / 2) * d, y: v.y + (py - H / 2) * d, k }); };
const zoomTo = (f, px = W / 2, py = H / 2) => { const v = zoomed(aim || V, px, py, f); go(v.x, v.y, v.k); };
const city = () => go(D.w / 2, D.h / 2, k0);
function size() { const all = !W || V.k > k0 * 0.98; W = svg.clientWidth; H = svg.clientHeight; if (!W) return; k0 = Math.max(D.w / W, D.h / H) * 1.03; if (all) V.k = k0; halt(); inside(V); paint(); }

// ---- what is on the map at this budget, and the card under it
const shown = r => r.r <= cap && (type === "all" || type === r.y);
const item = s => ({ p: L, h: X, f: F, g: G })[s.k][s.i];
const people = n => num(n < 100 ? n : Math.round(n / 10) * 10);
const span = r => !r.a && !r.b ? "" : r.b === "end" || r.a === "end" ? `Near ${r.a === "end" ? r.b : r.a}` : r.a === r.b ? `Near ${r.a}` : `${r.a} to ${r.b}`;
const WORK = { "posts or curb on existing lane": "posts or curb on the painted lane", "narrower travel lanes": "narrower car lanes to make room", "path behind curb or rebuild": "a path behind the curb, or a rebuild", "speed limit or calming": "a lower speed limit or traffic calming", "use a parking lane": "protected lanes in place of a parking lane", "cannot tell": "treatment not known yet, placeholder price" };
const work = r => { const t = r.k === "q" ? r.t : r.t.split(" + ").map(x => WORK[x] || x).join(", "); return t[0].toUpperCase() + t.slice(1) + (/[.?]$/.test(t) ? "" : "."); };
const city26 = r => (r.na ? `<p><b>${esc(r.na)}.</b></p>` : "") + (r.cp ? `<p class="soft">${esc(r.cp)}</p>` : "");
const edge = r => /^Borderline: /.test(r.q) ? `<p><b>Borderline.</b> ${esc(r.q[12].toUpperCase() + r.q.slice(13))}</p>` : "";
const REPORT = { "South 5th": "south-5th/" };
const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, "-");
const stage = r => r.r <= 15 ? "In the first $15M" : r.r <= 40 ? "In the first $40M" : "Later, after the first $40M";
const HEAD = { cost: "Costs too much for what it adds", little: "Adds too little on its own", rail: "Held back for light rail or I-35", building: "Already being built", noplan: "Not in the Bike Plan", bridge: "Has a better route beside it", frontage: "A freeway frontage road", missed: "Not on the list yet" };
function card() {
  const box = $("info"), whole = `<button type="button" class="smap-btn" id="whole">Whole city</button>`;
  if (!sel) {
    const key = (c, h, o, t, dash) => `<span><i class="${dash ? dash === 1 ? "dash" : dash : ""}" style="--c:var(--sm-${c});height:${h}px;opacity:${o}"></i>${t}</span>`;
    const keys = DETAIL ? key("lane", 5, 1, "Fits in the street, ~$0.6M a mile") + key("high", 5, 1, "Path off the street, ~$6M a mile") + key("quiet", 5, 1, "Neighborhood Bikeway, ~$0.6M a mile") + key("high", 4, 1, "Path off the street, left off the list for its cost", 1)
      : key("lane", 5, 1, "Protected lane") + key("quiet", 5, 1, "Neighborhood Bikeway") + (cap < ALL ? key("lane", 2, 0.5, "On the list, but later") : "") + (high ? key("high", 4, 1, `High cost, high impact: the top ${TOP}`, 1) : "");
    box.innerHTML = `<div class="smap-row"><div style="flex:1"><div class="smap-keys">${keys}${paid ? key("ink", 7, 1, "Funded or in-progress City project", "hollow") : ""}</div><p class="soft" style="margin:10px 0 0">${DETAIL ? `Tap any line to see what would be built there and why. Numbers mark the ${TOP} high-cost projects that would help the most people. Zoom in for the rest.` : paid && high ? "Tap any line to see what it is." : paid ? "Tap a hollow line to see what the City plans there." : high ? "Tap a dashed line to see why it costs so much. Number 1 would help the most people." : "Tap any line to see why."} Pinch or press + to zoom in.</p></div>${whole}</div>`;
  } else if (sel.k === "p") {
    const r = L[sel.i], n = r.n < 5 ? "" : ` It would give about ${people(r.n)} more commuters an easy ride.`, where = span(r) ? esc(span(r)) + ". " : "", mi = `${r.m.toFixed(r.m < 1 ? 2 : 1)} miles, about ${usd(r.c)}`;
    box.innerHTML = `<div class="smap-row"><h3>${sel.i + 1}. ${esc(r.s)}</h3>${whole}</div>`
      + (DETAIL ? `<p>${where}</p><p><b>${TYPE[r.y]}.</b> ${esc(r.h)}</p><p>${mi}, or ${usd(r.c / r.m)} a mile. ${stage(r)}.${n}</p>`
        : `<p>${where}${r.k === "q" ? "Neighborhood Bikeway" : "Protected lane"}, ${mi}.</p><p><b>${stage(r)}.</b>${n}</p><p class="soft">${esc(work(r))}${r.q && r.k === "l" && !edge(r) ? ` Open question: ${esc(r.q)}` : ""}</p>`)
      + edge(r)
      + city26(r)
      + (r.k === "q" ? `<p><a href="${REPORT[r.s] || "bikeways/" + slug(r.s) + ".html"}">Read the ${esc(r.s)} report</a></p>` : "");
  } else if (sel.k === "h") {
    const h = X[sel.i];
    box.innerHTML = `<div class="smap-row"><h3>${esc(h.s)}</h3>${whole}</div><p>${span(h) ? esc(span(h)) + ". " : ""}Path off the street, ${h.m.toFixed(1)} miles, about ${usd(h.c)}.</p><p><b>High impact: number ${sel.i + 1} of ${X.length}</b> by people helped. It would give about ${people(h.n)} more commuters an easy ride.</p><p><b>High cost.</b> ${esc(h.w)}</p>${city26(h)}`;
  } else if (sel.k === "f") {
    const f = F[sel.i], end = t => t ? " " + esc(t) + "." : "";
    box.innerHTML = `<div class="smap-row"><h3>${esc(f.s)}</h3>${whole}</div><p>${esc(span(f))}. City project: ${esc(f.h[0].toLowerCase() + f.h.slice(1))}.</p><p><b>Likely funded already,</b> so it is not in our budgets.${end(f.c)}</p><p>${esc(f.w)}.${end(f.t)}${f.n < 5 ? "" : ` It would give about ${people(f.n)} more commuters an easy ride.`}</p>`
      + `<p class="soft">The line shows the ${f.m.toFixed(1)} miles our maps count as a gap. <a href="${esc(f.u)}">${/speakup/.test(f.u) ? "The City's project page" : /465499/.test(f.u) ? "The City's 2026 plan" : "The City's record of this project"}</a></p>`;
  } else {
    const g = G[sel.i];
    box.innerHTML = `<div class="smap-row"><h3>${esc(g.s)}</h3>${whole}</div><p><b>${HEAD[g.st]}.</b> ${esc(g.w)}</p>${city26(g)}<p class="soft">Number ${g.n} of 1,219 on the <a href="map.html#${g.i}">gap map</a>, which ranks by need alone.</p>`;
  }
  $("whole").onclick = () => { pick(null); city(); };
}
function draw() {
  const color = r => DETAIL ? " t-" + r.y : r.k === "q" ? " q" : "";
  L.forEach((r, i) => $("s" + i).setAttribute("class", "s" + color(r) + (shown(r) ? " on" : DETAIL ? " off" : "")));
  svg.querySelectorAll("[data-e]").forEach(e => { const r = L[+e.dataset.e]; e.setAttribute("class", "s e" + color(r) + (r.k === "q" && !DETAIL ? " q" : "") + (shown(r) ? " on" : DETAIL ? " off" : "")); });
  svg.classList.toggle("high", high && (type === "all" || type === "off")); svg.classList.toggle("paid", paid);
  const d = !sel ? "" : item(sel).p, top = $("selTop");
  $("halo").setAttribute("d", d); $("sel").setAttribute("d", d); top.setAttribute("d", d);
  top.setAttribute("class", !sel ? "" : sel.k === "p" ? "s on" + color(L[sel.i]) : { h: "picked", f: "f top", g: "g" }[sel.k]); top.style.strokeWidth = 4;
  if ($("fig")) {
    const t = T.find(t => t[0] === cap);
    $("fig").innerHTML = `<div><b style="color:var(--success)">${t[6]}%</b><span>of commutes under 5 miles are easy, up from ${Math.round(D.start)}% without them</span></div><div><b>${t[4]} mi</b><span>${t[2]} lane projects, ${t[3]} Neighborhood ${t[3] === 1 ? "Bikeway" : "Bikeways"}</span></div>`;
  }
  document.querySelectorAll("#steps button").forEach(b => b.setAttribute("aria-pressed", +b.dataset.v === cap));
  document.querySelectorAll("#types button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === type));
  if ($("high")) $("high").setAttribute("aria-checked", high);
  if ($("paid")) $("paid").setAttribute("aria-checked", paid);
  card(); paint();
}
function pick(s, fly) {
  sel = s;
  if (s) {
    const r = item(s), k = Math.max(r.o[2] * 1.5, 420) / Math.min(W, H);
    if (s.k === "p" && r.r > cap) cap = T.find(t => r.r <= t[0])[0];
    if (s.k === "p" && !shown(r)) type = "all";
    if (s.k === "h") { high = true; if (type !== "off") type = "all"; }
    if (s.k === "f") paid = true;
    draw(); if (fly || V.k > k * 1.6) go(r.o[0], r.o[1], k);
  } else draw();
}
if ($("steps")) {
  $("steps").innerHTML = T.map(t => `<button type="button" data-v="${t[0]}">${t[0] === ALL ? "All" : "$" + t[0] + "M"}</button>`).join("");
  $("steps").onclick = e => { const b = e.target.closest("button"); if (!b) return; cap = +b.dataset.v; if (sel && sel.k === "p" && L[sel.i].r > cap) sel = null; draw(); };
}
if ($("types")) $("types").onclick = e => { const b = e.target.closest("button"); if (!b) return; type = b.dataset.v; if (sel && (sel.k === "p" ? !shown(L[sel.i]) : type !== "all" && type !== "off")) sel = null; draw(); };
function showHigh(on) { high = on; if (!on && sel && sel.k === "h") sel = null; draw(); }
if ($("high")) $("high").onclick = () => showHigh(!high);
if ($("highNote")) $("highNote").textContent = `The top ${TOP} of ${X.length} high-impact projects kept off this list by construction cost.`;

function showPaid(on) { paid = on; if (!on && sel && sel.k === "f") sel = null; draw(); }
if ($("paid")) $("paid").onclick = () => showPaid(!paid);
if ($("paidNote")) $("paidNote").textContent = `${F.length} City projects that would close gaps on our map, and are already funded or in progress.`;

// ---- which line is under a point: every line as runs of points in map units
const runs = d => d.split("M").slice(1).map(s => { const n = s.match(/-?\d+/g).map(Number), p = [n[0] / 10, n[1] / 10]; for (let i = 2, x = n[0], y = n[1]; i < n.length; i += 2) { x += n[i]; y += n[i + 1]; p.push(x / 10, y / 10); } return p; });
/** The point halfway along a line's longest run. */
const middle = d => {
  const len = (p, i) => Math.hypot(p[i] - p[i - 2], p[i + 1] - p[i - 1]), sum = p => { let s = 0; for (let i = 2; i < p.length; i += 2) s += len(p, i); return s; };
  const p = runs(d).reduce((a, b) => sum(b) > sum(a) ? b : a); let left = sum(p) / 2, i = 2;
  while (i < p.length - 2 && left > len(p, i)) { left -= len(p, i); i += 2; }
  const t = left / (len(p, i) || 1); return [p[i - 2] + (p[i] - p[i - 2]) * t, p[i - 1] + (p[i + 1] - p[i - 1]) * t];
};
X.forEach(h => { h.mid = middle(h.p); });
const LINES = [...L.map((r, i) => ({ k: "p", i, o: r.o, p: runs(r.p) })), ...X.map((h, i) => ({ k: "h", i, o: h.o, p: runs(h.p) })), ...F.map((f, i) => ({ k: "f", i, o: f.o, p: runs(f.p) }))];
function under(px, py, reach) {
  const x = V.x + (px - W / 2) * V.k, y = V.y + (py - H / 2) * V.k; let best = null, bd = reach * V.k;
  const num = X.findIndex(h => h.at && Math.hypot(h.at[0] - px, h.at[1] - py) < 12); if (num >= 0) return { k: "h", i: num };     // a number is a target too
  for (const l of LINES) {
    if (l.k === "h" ? !svg.classList.contains("high") || !known(l.i) : l.k === "f" ? !paid : DETAIL && !shown(L[l.i])) continue;
    const on = l.k !== "p" || L[l.i].r <= cap, extra = (on ? 0 : 5) * V.k;     // what this budget buys wins a close call
    if (Math.hypot(x - l.o[0], y - l.o[1]) - l.o[2] > bd) continue;
    for (const p of l.p) for (let i = 0; i + 3 < p.length; i += 2) {
      const dx = p[i + 2] - p[i], dy = p[i + 3] - p[i + 1], t = clamp(((x - p[i]) * dx + (y - p[i + 1]) * dy) / (dx * dx + dy * dy || 1), 0, 1), d = Math.hypot(x - p[i] - t * dx, y - p[i + 1] - t * dy) + extra;
      if (d < bd) { bd = d; best = l; }
    }
  }
  return best && { k: best.k, i: best.i };
}

// ---- touch, mouse and keyboard. One finger scrolls the page at whole-city view and moves the map once zoomed in. Two fingers always zoom
const ptr = new Map(); let from = null, moved = false, tapped = null;
const at = e => { const r = svg.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
svg.addEventListener("pointerdown", e => { if (e.button) return; halt(); from = at(e); if (!ptr.size) moved = false; ptr.set(e.pointerId, from); if (ptr.size > 1) moved = true; });
svg.addEventListener("pointermove", e => {
  const a = ptr.get(e.pointerId), q = at(e); if (!a) { if (e.pointerType === "mouse") svg.classList.toggle("over", !!under(q[0], q[1], 9)); return; }
  if (ptr.size === 1) { if (V.k > k0 * 0.98 || !moved && Math.hypot(q[0] - from[0], q[1] - from[1]) < 7) return; if (!moved) { moved = true; svg.setPointerCapture(e.pointerId); } V.x -= (q[0] - a[0]) * V.k; V.y -= (q[1] - a[1]) * V.k; inside(V); }
  else { const o = [...ptr].find(z => z[0] !== e.pointerId)[1], d0 = Math.hypot(a[0] - o[0], a[1] - o[1]), d1 = Math.hypot(q[0] - o[0], q[1] - o[1]); V.x -= (q[0] - a[0]) / 2 * V.k; V.y -= (q[1] - a[1]) / 2 * V.k; Object.assign(V, zoomed(V, (q[0] + o[0]) / 2, (q[1] + o[1]) / 2, d0 > 8 ? d1 / d0 : 1)); }
  ptr.set(e.pointerId, q); paintSoon();
});
for (const n of ["pointerup", "pointercancel"]) addEventListener(n, e => ptr.delete(e.pointerId));
svg.addEventListener("touchmove", e => { if (e.cancelable && (e.touches.length > 1 || svg.classList.contains("z"))) e.preventDefault(); }, { passive: false });
svg.addEventListener("wheel", e => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); halt(); const q = at(e); Object.assign(V, zoomed(V, q[0], q[1], Math.exp(-clamp(e.deltaY, -60, 60) * 0.01))); paintSoon(); }, { passive: false });
svg.addEventListener("keydown", e => { const v = aim || V, d = 70 * v.k, m = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, -d], ArrowDown: [0, d] }[e.key]; if (m && V.k < k0 * 0.98) go(v.x + m[0], v.y + m[1], v.k); else if (e.key === "+" || e.key === "=") zoomTo(1.7); else if (e.key === "-") zoomTo(1 / 1.7); else if (e.key === "Escape" && sel) pick(null); else return; e.preventDefault(); });
svg.onclick = e => {
  if (moved) return; const q = at(e), hit = under(q[0], q[1], 22), t = e.timeStamp;
  if (hit) { tapped = null; return pick(hit); }
  if (tapped && t - tapped[2] < 350 && Math.hypot(q[0] - tapped[0], q[1] - tapped[1]) < 30) { tapped = null; zoomTo(2, q[0], q[1]); } else tapped = [q[0], q[1], t];
};
$("zin").onclick = () => zoomTo(1.7); $("zout").onclick = () => zoomTo(1 / 1.7);

// ---- where the worst gaps stand, as one bar
if ($("stack")) {
const W2 = D.worst, n = (...k) => k.reduce((s, x) => s + (W2[x] || 0), 0);
const SHARE = [
  [n("first", "second"), "var(--sm-lane)", 1, "in the first $40M"],
  [n("later"), "var(--sm-lane)", 0.45, "on the list, but later"],
  [n("cost"), "var(--sm-high)", 1, `left off for their cost (${G.filter(g => g.st === "cost" && X.some(x => x.g.includes(g.i))).length} high-impact ones are dashed on the map above)`],
  [n("little"), "var(--sm-gap)", 0.6, "add too little on their own, at any price"],
  [n("funded"), "var(--sm-ink)", 1, "funded or in-progress City projects (toggleable on the map above)"],
  [n("rail", "building", "bridge", "frontage"), "var(--chart-3)", 1, "held back for light rail or I-35, already being built, or on a freeway frontage road that TxDOT plans"],
  [n("missed"), "var(--sm-gap)", 0.8, "not on the list yet"],
  [n("noplan"), "var(--chart-5)", 1, "not in the Bike Plan"],
].filter(x => x[0]);
$("stack").innerHTML = SHARE.map(x => `<i style="flex:${x[0]};background:${x[1]};opacity:${x[2]}"></i>`).join("");
$("stack").setAttribute("aria-label", "The 300 worst gaps: " + SHARE.map(x => `${x[0]} ${x[3]}`).join("; "));
$("stackKey").innerHTML = SHARE.map(x => `<li><i style="background:${x[1]};opacity:${x[2]}"></i><b>${x[0]}</b><span>${x[3]}</span></li>`).join("");
}

// ---- links like #p25 (place on the list), #h3 (number on the high-cost list), #SEG-0378 (a gap), #high (the high-cost projects) and #funded (City projects with money) open that, here or from another page
function open(h, scroll = true) {
  h = h.replace(/^#/, ""); const p = /^([ph])(\d+)$/.exec(h), x = X.findIndex(x => x.g.includes(h)), f = F.findIndex(f => f.g.includes(h)), i = p ? +p[2] - 1 : x >= 0 ? x : f >= 0 ? f : G.findIndex(g => g.i === h);
  if (h === "high") { sel = null; showHigh(true); city(); }
  else if (h === "funded" && !DETAIL) { sel = null; showPaid(true); city(); }
  else if (i < 0 || p && i >= (p[1] === "p" ? L : X).length) return false;
  else pick({ k: p ? p[1] : x >= 0 ? "h" : f >= 0 ? "f" : "g", i }, true);
  if (scroll) svg.scrollIntoView({ block: "start", behavior: still() || Math.abs(svg.getBoundingClientRect().top) > 3 * innerHeight ? "instant" : "smooth" });     // from far down a long list, go straight there
  return true;
}
// a link changes the address, so the browser's Back button returns to where the link was. Back brings up the earlier project too, but leaves
// the page where it is. A link tapped twice does not change the address, so it is opened here
let tap = false;
document.addEventListener("click", e => {
  const a = e.target.closest('a[href^="#"]'); if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
  if (location.hash !== a.hash) tap = true; else if (a.dataset.show && open(a.hash)) e.preventDefault();
});
draw(); size(); new ResizeObserver(size).observe(svg);
if (location.hash) open(location.hash);
addEventListener("hashchange", () => { open(location.hash, tap); tap = false; });
window.SpendingMap = { V, L, G, X, F, pick, open, under, state: () => ({ cap, high, paid, type, sel, k0, W, H }) };
setTimeout(() => document.head.append(Object.assign(document.createElement("script"), { src: "spending-map/streets.js" })), 300);   // the map works without this, so it loads last
})();
