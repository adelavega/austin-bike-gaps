/* The extras on the South 5th report: drive times from any street, build your own design, and the list of streets that run the whole way.
   report.js calls ready once, card when a street is tapped, and start when "Build your own" is picked. */
(function () {
  "use strict";
  const $ = (i) => document.getElementById(i), YEARS = { 2015: "2015", recent: "2023" };
  let R, S, P, eng = null, own, dest = 0, token = 0, ends4 = null, pool = null, job = 0; const sent = {}, base = {};

  /* ---------- the traffic model, in the browser ---------- */
  const engine = async () => { if (!eng) { const m = await R.get("model.json"); eng = window.Roads.make(m); eng.model = m; eng.at = new Map(eng.zone.map((s, i) => [s, i])); } return eng; };
  const plan = (k) => (k === "today" ? {} : { cut: [], one: [], enter: [], ...R.opt(k).plan });
  // where most trips head: name, the street that leaves the area, and which of its ends (lowest score wins)
  const DEST = [["Downtown by South 1st", "South 1st Street", (b) => b[1]], ["Zilker by Barton Springs", "Barton Springs Road", (b) => b[0]], ["I-35 by Oltorf", "East Oltorf Street", () => 0], ["Ben White by South 1st", "South 1st Street", (b) => -b[1]]];
  const drives = async (i) => {
    const e = await engine(); if (!ends4) ends4 = DEST.map(([, n, f]) => e.zone.slice(0, e.gates).map((s, z) => [s, z]).filter(([s, z]) => S[s].n === n && e.open(z)).sort((a, b) => f(S[a[0]].box) - f(S[b[0]].box))[0][1]);
    const here = R.map.block(i).map((j) => e.at.get(j)).filter((z) => z !== undefined); if (!here.length) return null;
    const c0 = e.closures({}, S), c1 = e.closures(plan(R.st.o), S);
    // average the two halves of a closed block instead of picking the luckier one
    const avg = (a, out, c) => { const r = here.map((z) => (out ? e.drive(z, a, c) : e.drive(a, z, c))); return r.some((x) => !x) ? null : { s: r.reduce((n, x) => n + x.s, 0) / r.length, all: r }; };
    return ends4.map((g, k) => { const o0 = avg(g, 1, c0), b0 = avg(g, 0, c0), o1 = avg(g, 1, c1), b1 = avg(g, 0, c1); return { n: DEST[k][0], t0: o0 && b0 && o0.s + b0.s, t1: o1 && b1 && o1.s + b1.s, out: o1 && o1.all, back: b1 && b1.all }; });
  };

  /* ---------- build your own ---------- */
  // which way cars drive on a half block, given as twice its number, plus one if against the way it is drawn
  const headOf = (e) => { const all = R.map.block(e >> 1), g = R.map.along(S[all[0]].pts, 0.5), a = R.map.along(S[e >> 1].pts, 0.5), f = e & 1 ? -1 : 1; return Math.abs(g[3]) > Math.abs(g[2]) ? (a[3] * f < 0 ? "north" : "south") : a[2] * f > 0 ? "east" : "west"; };
  // the half block cars would turn into to drive this block in one direction
  const mouth = (bl, d) => { const c = bl.flatMap((j) => [2 * j, 2 * j + 1]).filter((e) => headOf(e) === d), from = (e) => { const p = S[e >> 1].pts; return e & 1 ? p[p.length - 1] : p[0]; }, to = (e) => from(e ^ 1).join(); return c.find((e) => !c.some((o) => o !== e && to(o) === from(e).join())); };
  const spots = () => [...own.plan.enter.map((e) => ({ kind: "half", street: S[e >> 1].n, e })), ...own.plan.cut.map((b) => ({ kind: "full", street: S.find((s) => s.b === b).n, block: b }))];
  const workers = async () => { if (pool) return pool; const e = await engine(), n = Math.max(1, Math.min(4, (navigator.hardwareConcurrency || 2) - 1)), lite = S.map((s) => ({ b: s.b, h: s.h })), src = [...document.scripts].find((s) => s.src.endsWith("/engine.js")).src; pool = Array.from({ length: n }, () => { const w = new Worker(src); w.postMessage({ model: e.model, streets: lite }); return w; }); return pool; };
  const compute = async (p, year, id, tick) => {
    const ws = await workers(); if (!sent[year]) { const t = await R.get(`trips-${YEARS[year]}.json`); ws.forEach((w) => w.postMessage({ trips: t, year })); sent[year] = true; }
    const nz = eng.nz, step = Math.ceil(nz / ws.length);
    const parts = await Promise.all(ws.map((w, k) => new Promise((ok, no) => { const f = ({ data: d }) => { if (d.id !== id) return; if (d.tick) tick(d.tick / nz); if (d.done) { w.removeEventListener("message", f); ok(d.done); } }; w.addEventListener("message", f); w.onerror = no; w.postMessage({ id, plan: p, year, from: k * step, to: Math.min(nz, (k + 1) * step) }); })));
    const x = new Float64Array(eng.n), secs = new Float64Array(nz), wt = new Float64Array(nz); let lost = 0; for (const q of parts) { q.x.forEach((v, i) => (x[i] += v)); q.secs.forEach((v, i) => (secs[i] += v)); q.wt.forEach((v, i) => (wt[i] += v)); lost += q.lost; } return { x, secs, wt, lost };
  };
  const grade = (v) => { let a = 0, b = 0, over = 0; S.forEach((s, i) => { if (s.o === 1) { a += v[i] * s.m; b += s.m; } }); own.seg.forEach((i, j) => { if (v[i] > 2000) over += own.at[j + 1] - own.at[j]; }); return { ...P.options[0]["2015"].today, mean: a / b, max: Math.max(...own.seg.map((i) => v[i])), over_mi: over / 5280 }; };
  const gains = (v0, v) => { const by = new Map(); S.forEach((s, i) => { if (!s.n || s.k === 0 || s.g) return; const d = v[i] - v0[i], q = by.get(s.n); if (!q || d > q[3]) by.set(s.n, [s.n, v0[i], v[i], d, s.k === 4 ? 2 : +(s.k < 3)]); }); return [...by.values()].filter((q) => q[3] > 100 && q[2] > 1.04 * q[1]).sort((a, b) => b[3] - a[3]).map(([n, a, b, , k]) => [n, a, b, k]); };
  const rerun = async () => {
    const id = ++job, year = R.st.year, p = { cut: own.plan.cut.slice(), one: own.plan.one.slice(), ban: [], enter: own.plan.enter.slice() }; let done = 0; own.spots = spots();
    try {
      const both = base[year] ? 1 : 2, tick = (f) => { if (id === job) { done += f / both; R.status(`Running the traffic model: ${Math.min(99, Math.round(done * 100))}%`); } }; R.status("Running the traffic model");
      if (!base[year]) base[year] = await compute({}, year, "b" + id, tick); if (id !== job) return; const r = await compute(p, year, "p" + id, tick); if (id !== job) return;
      const v = S.map((_, i) => Math.round(r.x[2 * i] + r.x[2 * i + 1])), b = base[year], add = P.homes.map((h) => { const z = eng.at.get(h); return r.wt[z] ? r.secs[z] / r.wt[z] - b.secs[z] / b.wt[z] : 0; });
      own[year] = { v, add, grade: grade(v), today: P.options[0][year].today, side: { up: gains(P.today[year], v) }, longest: Math.max(0, ...P.homes.map((h, i) => (S[h].u ? add[i] : 0))) };
      const cut = Math.round(r.lost - b.lost); R.status(cut > 5 ? `This design seals off some homes: ${R.num(cut)} car trips a day have no way through. Take one closure away.` : ""); if (R.st.o === "own" && R.st.year === year) R.paint();
    } catch (e) { R.status("The traffic model could not run in this browser."); }
  };
  const change = (f) => { f(own.plan); own.spots = spots(); rerun(); R.paint(); };
  const builder = (i) => {
    const s = S[i], bl = R.map.block(i), g = R.map.along(s.pts, 0.5), ways = Math.abs(g[3]) > Math.abs(g[2]) ? ["north", "south"] : ["east", "west"], held = own.plan.enter.filter((e) => bl.includes(e >> 1)).map(headOf), one = own.plan.one.filter((e) => bl.includes(e >> 1)), cut = own.plan.cut.includes(s.b);
    const b = (k, v, text, on) => R.chip(`data-${k}="${v}" aria-pressed="${!!on}" ${on ? 'style="background:var(--foreground);color:var(--background)"' : ""}`, text), row = (t, l) => `<div class="space-y-1.5"><div class="font-semibold">${t}</div><div class="flex flex-wrap gap-2">${l.join("")}</div></div>`;
    return `<div class="space-y-3 pt-3">${row("Half closure: no driving in", ways.map((d) => b("hold", d, `heading ${d}`, held.includes(d))))}${row("One-way block, bikes both ways", ways.map((d) => b("oneway", d, `cars ${d} only`, one.some((e) => headOf(e) === d))))}${bl.some((j) => S[j].h) ? row("Full diverter", [b("full", s.b, cut ? "Remove it" : "Add one", cut)]) : ""}</div>`;
  };

  /* ---------- under the map ---------- */
  const min = (s) => (s / 60).toFixed(1);
  const card = async (el, i) => {
    const mine = ++token, s = S[i]; el.innerHTML = ""; if (!s.n || s.k === 4) return; if (R.st.o === "own") el.innerHTML = builder(i);
    const box = document.createElement("div"); el.append(box); if (s.g) return;
    try {
      const d = await drives(i); if (mine !== token || !d) return; const t = R.st.o === "today", r = d[dest], line = (l, color, dash) => (l || []).map((x) => ({ path: R.map.path(x.path.map((e) => e >> 1)), color, dash }));
      box.innerHTML = `<div class="pt-3 space-y-1"><div class="font-semibold">Driving there and back, in minutes</div>${d.map((q, k) => `<button type="button" data-dest="${k}" aria-pressed="${k === dest}" class="w-full min-h-[44px] flex items-center justify-between gap-3 text-left ${k === dest ? "font-semibold" : ""}"><span>${q.n}</span><span class="tabular-nums">${q.t0 ? min(q.t0) : "–"}${t ? "" : ` to ${q.t1 ? min(q.t1) : "blocked"}`}</span></button>`).join("")}<p class="text-[var(--muted-foreground)]">On the map: solid blue is the way out, dashed purple the way back.</p></div>`;
      R.setPaths([...line(r.back, "#8a5ac2", true), ...line(r.out, "#2b5fd0")]);
    } catch (e) { box.innerHTML = '<p class="text-[var(--muted-foreground)]">Drive times did not load.</p>'; }
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || !R) return; const d = b.dataset, i = R.st.sel, bl = i >= 0 ? R.map.block(i) : [];
    if (d.dest) { dest = +d.dest; card($("cardMore"), i); }
    else if (d.hold) change((p) => { const m = mouth(bl, d.hold); if (m !== undefined) p.enter = p.enter.includes(m) ? p.enter.filter((x) => x !== m) : [...p.enter, m]; });
    else if (d.full) change((p) => { const id = +d.full; p.cut = p.cut.includes(id) ? p.cut.filter((c) => c !== id) : [...p.cut, id]; });
    else if (d.oneway) change((p) => { const cur = p.one.filter((x) => bl.includes(x >> 1)), had = cur.length && headOf(cur[0]) === d.oneway; p.one = p.one.filter((x) => !bl.includes(x >> 1)); if (!had) for (const j of bl) for (const x of [2 * j, 2 * j + 1]) if (headOf(x) === d.oneway) p.one.push(x); });
    else if (d.from) change((p) => { const o = d.from === "today" ? { cut: [], one: [], enter: [] } : R.opt(d.from).plan; Object.assign(p, { cut: o.cut.slice(), one: o.one.slice(), enter: o.enter.slice() }); });
  });

  /* ---------- which streets go all the way ---------- */
  const TOP = -4802, END = 7920; // page feet: Barton Springs Road and Banister Lane
  const WAYS = [
    ["South Lamar", "big", null, "40,000 to 44,000 cars a day. Mostly painted bike lanes."], ["South 6th", "", ["South 6th Street"], "Three separate pieces."], ["South 5th route", "us", "route", "Up to 5,900 cars a day. No bike lanes."],
    ["Bouldin", "", ["Bouldin Avenue"], "Ends at Live Oak."], ["South 4th", "", ["South 4th Street"], "Three short pieces."], ["South 3rd", "", ["South 3rd Street"], "In pieces, and misses both ends."], ["South 2nd", "", ["South 2nd Street"], "Four separate pieces."],
    ["South 1st", "big", null, "21,000 to 34,000 cars a day. Almost no bike lanes."], ["South Congress", "big", null, "25,000 to 34,000 cars a day. Bike lanes, some protected."],
  ];
  const ways = () => {
    const pct = (y) => ((Math.max(TOP, Math.min(END, y)) - TOP) / (END - TOP)) * 100;
    $("ways").innerHTML = WAYS.map(([n, kind, names, note]) => {
      // blocks joined into runs; a jog of up to 130 feet across a side street still counts as going through
      const run = !names ? [[TOP, END]] : S.filter((s) => (names === "route" ? s.r : names.includes(s.n))).map((s) => [s.box[1], s.box[3]]).sort((a, b) => a[0] - b[0]).reduce((o, r) => { const l = o[o.length - 1]; if (l && r[0] <= l[1] + 130) l[1] = Math.max(l[1], r[1]); else o.push(r.slice()); return o; }, []).filter((r) => r[1] > TOP && r[0] < END && r[1] - r[0] > 100);
      const color = kind === "us" ? "#009e73" : kind === "big" ? "#c2410c" : "#737c86";
      return `<li class="grid sm:grid-cols-[9rem_1fr_1fr] gap-x-4 gap-y-1 items-center"><span class="${kind === "us" ? "font-bold text-[var(--foreground)]" : "font-medium"}">${n}</span><span class="relative h-3 rounded bg-[var(--card)]" aria-hidden="true">${run.map(([a, b]) => `<span class="absolute inset-y-0 rounded" style="left:${pct(a).toFixed(2)}%;width:${(pct(b) - pct(a)).toFixed(2)}%;background:${color}"></span>`).join("")}</span><span class="text-[15px]">${note}</span></li>`;
    }).join("");
  };

  window.ROUTE_EXTRAS = {
    ready(r) {
      R = r; S = r.S; P = r.P; const half = R.opt("half"), copy = (y) => ({ ...half[y] });
      own = { ...half, key: "own", plan: { ...half.plan, cut: [], one: [], enter: half.plan.enter.slice() }, spots: half.spots, 2015: copy("2015"), recent: copy("recent") }; P.options.push(own);
      ways(); document.querySelectorAll("[data-cars]").forEach((d) => { d.innerHTML = '<span class="w-6 h-3.5 rounded-[5px]" style="background:#c2410c"></span>'.repeat(+d.dataset.cars); });
    },
    card: (el, i) => card(el, i),
    start: rerun,
    tools: () => `<span class="self-center text-[var(--muted-foreground)]">Start from</span>${[["three", "three"], ["half", "seven"], ["filters", "nine diverters"], ["comox", "one-way"], ["today", "nothing"]].map(([k, t]) => R.chip(`data-from="${k}"`, t)).join("")}`,
  };
})();
