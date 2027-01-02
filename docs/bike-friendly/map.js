/* The bike-friendly map. Data comes from data.js (scripts/21_build_bike_friendly.py). The streets that appear when zoomed in are the spending map's.
   Map units are 10 m from the city's top left corner, y down. A hexagon is [column, row, today, after construction (both -1 where too little is nearby to score), neighborhood, lat, lon,
   7 counts nearby, 7 calm today, 7 calm after construction, places score today, after construction]. A neighborhood's v is [residents, share today,
   after, 7 calm today, places score today, after]. The map shows the share of nearby places (mode 0) or the number of places (mode 1). */
(() => {
"use strict";
const $ = i => document.getElementById(i), NS = "http://www.w3.org/2000/svg", svg = $("map"), R3 = Math.sqrt(3), S = B.size;
const val = h => h[(mode ? 28 : 2) + net], hoodVal = v => v[(mode ? 10 : 1) + net], unit = v => mode ? `${v} of 100` : `${v}%`;
const esc = s => String(s).replace(/[&<>"']/g, c => "&#" + c.charCodeAt(0) + ";"), num = n => n.toLocaleString("en-US");
const KINDS = ["jobs", "groceries", "schools", "parks", "libraries", "clinics", "frequent bus stops"], ONE = ["job", "grocery store", "school", "park", "library", "clinic", "frequent bus stop"], MANY = ["jobs", "grocery stores", ...KINDS.slice(2)];
let mode = location.hash === "#share" ? 0 : 1, net = 0, sel = null, hood = -1, tiles = [], W = 0, H = 0, soon = 0;      // net: 0 today, 1 once construction is done

// ---- hexagons, drawn as one path per color
const center = h => [S * R3 * (h[0] + h[1] / 2), S * 1.5 * h[1]], at = new Map(B.hex.map(h => [h[0] + "," + h[1], h])), STEPS = [[10, 20, 30, 40, 50, 60, 70, 80, 90], [5, 10, 20, 30, 40, 50, 60, 70, 80]];
const band = v => v < 0 ? 10 : STEPS[mode].filter(s => v >= s).length, fifth = v => v < 0 ? 5 : Math.min(4, Math.floor(v / 20));      // color, and words;
const outline = (h, s = S) => { const [x, y] = center(h); return "M" + [0, 1, 2, 3, 4, 5].map(i => { const a = Math.PI / 180 * (60 * i - 30); return (x + s * Math.cos(a)).toFixed(1) + " " + (y + s * Math.sin(a)).toFixed(1); }).join("L") + "z"; };
function hexAt(x, y) {
  const q = (R3 / 3 * x - y / 3) / S, r = 2 / 3 * y / S, s = -q - r; let a = Math.round(q), b = Math.round(r); const c = Math.round(s), da = Math.abs(a - q), db = Math.abs(b - r), dc = Math.abs(c - s);
  if (da > db && da > dc) a = -b - c; else if (db > dc) b = -a - c;
  return at.get(a + "," + b);
}
svg.innerHTML = `<path class="city" d="${B.city}"/><g class="hexes">${["x", 0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => `<path class="hex h${i}"/>`).join("")}</g><path class="lake" d="${B.lake}"/><g class="tiles"></g><path class="fw" transform="scale(.1)" d="${B.fw}"/>`
  + `<path class="halo"/><path class="hood"/><path class="halo"/><path class="pick"/><g class="names"></g>`;
const layer = svg.querySelector(".tiles"), names = svg.querySelector(".names"), [halo1, halo2] = svg.querySelectorAll(".halo"), line = svg.querySelector(".hood"), ring = svg.querySelector(".pick"), pool = [];
function color() { const d = Array(11).fill(""); for (const h of B.hex) { const b = band(val(h)); d[b] += outline(h, S * (b === 10 ? 0.8 : 0.96)); } d.forEach((p, i) => svg.querySelector(".h" + (i < 10 ? i : "x")).setAttribute("d", p)); }

// ---- the view. gestures.js counts y upward and scale in pixels per map unit
const V = { cx: B.w / 2, cy: -B.h / 2, x0: B.w / 2, y0: -B.h / 2, scale: 1, home: 1 };
const text = (i, t, x, y, px, w) => { const e = pool[i] || (pool[i] = names.appendChild(document.createElementNS(NS, "text"))); e.textContent = t; e.style.display = ""; e.setAttribute("x", x); e.setAttribute("y", y); e.setAttribute("font-size", px); e.setAttribute("stroke-width", px * 0.3); e.style.fontWeight = w; };
function paint() {
  soon = 0; if (!W) return;
  const k = 1 / V.scale, zoomed = V.scale > V.home * 1.02;
  V.cx = Math.min(B.w, Math.max(0, V.cx)); V.cy = Math.max(-B.h, Math.min(0, V.cy));
  const x = V.cx - W * k / 2, y = -V.cy - H * k / 2;
  svg.setAttribute("viewBox", [x, y, W * k, H * k].map(n => n.toFixed(2)).join(" "));
  const fine = tiles.length && V.scale > V.home * 2.2; svg.classList.toggle("near", !!fine);
  for (const t of tiles) {
    const on = fine && t.b[2] > x && t.b[0] < x + W * k && t.b[3] > y && t.b[1] < y + H * k;
    if (on && !t.g) { t.g = layer.appendChild(document.createElementNS(NS, "g")); t.g.innerHTML = ["l", "m"].map(c => t[c] ? `<path class="${c}" transform="scale(${c === "l" ? .2 : .1})" d="${t[c]}"/>` : "").join(""); }
    if (t.g) { t.g.style.display = on ? "" : "none"; const l = t.g.querySelector(".l"); if (l) l.style.display = k < 2.6 ? "" : "none"; }
  }
  // names, each only where it has room: a few landmarks for the whole city, neighborhoods closer in
  const used = [[W - 66, 0, W, 112], [0, H - 24, 200, H]]; let n = 0;
  const put = (t, a, b, size, w) => { const p = (a - x) / k, q = (b - y) / k, l = t.length * size * 0.29 + 4, o = [p - l, q - size, p + l, q + 5]; if (o[0] < 0 || o[1] < 0 || o[2] > W || o[3] > H || used.some(u => o[0] < u[2] && o[2] > u[0] && o[1] < u[3] && o[3] > u[1])) return; used.push(o); text(n++, t, a, b, size * k, w); };
  if (hood >= 0) put(B.hoods[hood].n, ...B.hoods[hood].c, 15, 700);
  if (V.scale < V.home * 1.7) for (const [t, p] of Object.entries(B.at)) put(t, ...p, 14, 600);
  else B.hoods.forEach((h, i) => { if (i !== hood) put(h.n.replace(/ \(.*/, ""), ...h.c, 13, 600); });
  for (; n < pool.length; n++) pool[n].style.display = "none";
  $("zout").disabled = !zoomed; $("zin").disabled = V.scale > 1.99; $("whole").hidden = !zoomed && !sel && hood < 0;
}
const later = () => { if (!soon) soon = requestAnimationFrame(paint); };
const hit = (px, py) => hexAt(V.cx + (px - W / 2) / V.scale, -V.cy + (py - H / 2) / V.scale);
const G = mapGestures(svg, V, later, (px, py) => pick(hit(px, py)), 2);
function size() { const all = !W || V.scale <= V.home * 1.02; W = svg.clientWidth; H = svg.clientHeight; if (!W) return; V.home = Math.min(W / B.w, H / B.h) * 0.97; if (all || V.scale < V.home) Object.assign(V, { scale: V.home, cx: V.x0, cy: V.y0 }); G.show(); }
function fit(b) { const s = Math.min(2, Math.max(V.home * 2.3, Math.min(W / (b[2] - b[0]), H / (b[3] - b[1])) * 0.6)); Object.assign(V, { cx: (b[0] + b[2]) / 2, cy: -(b[1] + b[3]) / 2, scale: s }); G.show(); }
window.addStreets = t => { tiles = t; paint(); };

// ---- the card under the map
const list = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a[a.length - 1];
const WORD = ["Very little nearby is a calm ride away", "Some of what is nearby is a calm ride away", "About half of what is nearby is a calm ride away", "Most of what is nearby is a calm ride away", "The great majority of what is nearby is a calm ride away", "Too little is nearby to give this spot a share"];
const ahead = v => `Calm rides from here reach about ${v}% of the most any block in Austin does, averaged over seven kinds of place`;
const ABOUT = ["Share of nearby places that are a calm ride away. Outlined hexagons have too little nearby to give a share.", "How many places are a calm ride away. 100 would be the most any block in Austin reaches today, for every kind of place at once."];
function card() {
  const box = $("text"), when = net ? "once current construction is done" : "today";
  if (sel) {
    const near = sel.slice(7, 14), c = sel.slice(14 + 7 * net, 21 + 7 * net), v = val(sel), name = sel[4] >= 0 ? B.hoods[sel[4]].n : "Edge of the city";
    const round = n => n >= 1000 ? Math.round(n / 100) * 100 : n;
    box.innerHTML = `<h3>${esc(name)}${v < 0 ? "" : `: ${unit(v)} ${when}`}</h3><p>${mode ? ahead(v) : WORD[fifth(v)]}. Calm within 3 miles: ${list(c.map((n, i) => `${num(round(n))} of ${num(round(near[i]))} ${near[i] === 1 ? ONE[i] : MANY[i]}`).filter((t, i) => near[i]))}.</p>`
      + `<p><a href="../front-door.html#at=${sel[5]},${sel[6]}${net ? "&net=underway" : ""}">See the calm streets from here, and the missing link that would help most</a></p>`;
  } else if (hood >= 0) {
    const h = B.hoods[hood], v = h.v;
    box.innerHTML = `<h3>${esc(h.n)}${v && hoodVal(v) >= 0 ? `: ${unit(hoodVal(v))} ${when}` : ""}</h3><p>${v ? `${mode ? ahead(hoodVal(v)).replace("from here", "here") : WORD[fifth(hoodVal(v))].replace("this spot", "this area")}. Today the average resident has a calm ride to about ${list(v.slice(3, 10).map((n, i) => `${num(n >= 1000 ? Math.round(n / 1000) * 1000 : Math.round(n))} ${Math.round(n) === 1 ? ONE[i] : MANY[i]}`))}.` : "Not ranked: too few residents."}</p><p class="soft">Tap a hexagon for one spot.</p>`;
  } else box.innerHTML = `<div class="key"><div>${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => `<i style="background:var(--c${i})"></i>`).join("")}</div><p><span>${mode ? "Under 5" : "Under 10%"}</span><span>${mode ? "40" : "50%"}</span><span>${mode ? "80 or more" : "90% or more"}</span></p></div><p class="soft" style="margin-top:12px">${ABOUT[mode]} Blank areas have no residents. Tap any hexagon for details. Pinch or press + to zoom in.</p>`;
}
function show() {
  const a = sel ? outline(sel) : "", b = hood >= 0 ? B.hoods[hood].p : "";
  ring.setAttribute("d", a); halo2.setAttribute("d", a); line.setAttribute("d", b); halo1.setAttribute("d", b); card(); paint();
}
function pick(h) { sel = h || null; hood = -1; show(); }
function pickHood(i) { hood = i; sel = null; show(); fit(B.hoods[i].b); svg.scrollIntoView({ block: "start" }); svg.focus({ preventScroll: true }); }

// ---- controls
$("zin").onclick = () => G.zoom(1.7); $("zout").onclick = () => G.zoom(1 / 1.7);
$("whole").onclick = () => { sel = null; hood = -1; Object.assign(V, { scale: V.home, cx: V.x0, cy: V.y0 }); G.show(); show(); };
$("nets").onclick = e => { const b = e.target.closest("button"); if (!b) return; net = +b.dataset.v; for (const c of $("nets").children) c.setAttribute("aria-pressed", c === b); color(); words(); show(); };
$("modes").onclick = e => { const b = e.target.closest("button"); if (!b || +b.dataset.v === mode) return; mode = +b.dataset.v; by = 1; down = true; history.replaceState(null, "", mode ? location.pathname : "#share"); color(); words(); table(); show(); };
/** The parts of the page that depend on what the map shows. */
function words() {
  $("mean").textContent = B.mean[net] + "%";
  for (const c of $("modes").children) c.setAttribute("aria-pressed", +c.dataset.v === mode);
  document.querySelectorAll("[data-mode]").forEach(e => { e.hidden = +e.dataset.mode !== mode; });
}
svg.addEventListener("keydown", e => {
  const d = 70 / V.scale, m = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, d], ArrowDown: [0, -d] }[e.key];
  if (m && V.scale > V.home * 1.02) { V.cx += m[0]; V.cy += m[1]; paint(); } else if (e.key === "+" || e.key === "=") G.zoom(1.7); else if (e.key === "-") G.zoom(1 / 1.7); else if (e.key === "Enter") pick(hit(W / 2, H / 2)); else if (e.key === "Escape") pick(null); else return;
  e.preventDefault();
});
const tip = $("tip");
svg.addEventListener("pointermove", e => {
  const r = svg.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, h = e.pointerType === "mouse" && !e.buttons && hit(x, y);
  tip.hidden = !h; if (h) { tip.textContent = `${h[4] >= 0 ? B.hoods[h[4]].n : "Edge of the city"}: ${val(h) < 0 ? "too little nearby" : unit(val(h))}`; const w = tip.offsetWidth / 2 + 4; tip.style.left = Math.min(W - w, Math.max(w, x)) + "px"; tip.style.top = Math.max(44, y) + "px"; }
});
svg.addEventListener("pointerleave", () => { tip.hidden = true; });

// ---- the table
const ranked = B.hoods.map((h, i) => ({ ...h, i })).filter(h => h.v), HEAD = ["Neighborhood", null, "After construction", "Residents", "Jobs", "Groceries", "Schools", "Parks", "Libraries", "Clinics", "Bus stops"], FIRST = ["Calm share today", "Places score today"];
let by = 1, down = true, all = false;
function table() {
  const COL = [null, mode ? 10 : 1, mode ? 11 : 2, 0, 3, 4, 5, 6, 7, 8, 9], m = COL[1], place = new Map([...ranked].filter(h => h.v[m] >= 0).sort((a, b) => b.v[m] - a.v[m] || a.r[mode] - b.r[mode]).map((h, i) => [h.i, i + 1]));
  const c = COL[by], rows = [...ranked].sort((a, b) => (c === null ? a.n.localeCompare(b.n) : a.v[c] - b.v[c] || b.r[mode] - a.r[mode]) * (down ? -1 : 1));
  $("rows").innerHTML = rows.slice(0, all ? 999 : 15).map(h => `<tr><td>${place.get(h.i) || "&ndash;"}</td><td class="nm"><button type="button" data-i="${h.i}">${esc(h.n)}</button></td>` + COL.slice(1).map((c, j) => `<td>${j ? num(c === 3 && h.v[c] >= 1000 ? Math.round(h.v[c] / 1000) * 1000 : h.v[c]) + (j === 1 && !mode ? "%" : "") : `<span class="bar"><i style="width:${h.v[c]}%"></i></span>${h.v[c]}${mode ? "" : "%"}`}</td>`.replace(/<td>.*-1.*<\/td>/, "<td>&ndash;</td>")).join("") + "</tr>").join("");
  $("head").innerHTML = `<th><span style="display:block;padding:10px 12px">Rank</span></th>` + HEAD.map((t, i) => `<th class="${i ? "" : "nm"}"${i === by ? ` aria-sort="${down ? "descending" : "ascending"}"` : ""}><button type="button" data-c="${i}">${t || FIRST[mode]}</button></th>`).join("");
  $("more").textContent = all ? "Show the first 15" : `Show all ${ranked.length} neighborhoods`;
}
$("head").onclick = e => { const b = e.target.closest("button"); if (!b) return; const c = +b.dataset.c; down = c === by ? !down : c > 0; by = c; table(); $("head").querySelector(`[data-c="${c}"]`).focus(); };
$("rows").onclick = e => { const b = e.target.closest("button"); if (b) pickHood(+b.dataset.i); };
$("more").onclick = () => { all = !all; table(); };

$("bands").innerHTML = B.bands.map((n, i) => `<i style="flex:${n};${i ? `background:var(--c${i - 1})` : "border:1.5px solid var(--road)"}"></i>`).join("");
color(); words(); table(); card(); size(); new ResizeObserver(size).observe(svg);
setTimeout(() => document.head.append(Object.assign(document.createElement("script"), { src: "../spending-map/streets.js" })), 300);     // the map works without this, so it loads last
window.BikeFriendly = { V, pick, pickHood, hexAt };
})();
