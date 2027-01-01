/* Every bikeway report: pick a design, then see cars a day on each block as a chart and on the map.
   The page sets ROUTE = {key, data, n, options: [{key, btn, name, desc, cost?, main?}], today, average?}.
   data is the folder with streets.json, plans.json and ground.json. Words come from the page, numbers from the model. */
(async function () {
  "use strict";
  const $ = (i) => document.getElementById(i), all = (q) => [...document.querySelectorAll(q)];
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
  const num = (v) => Math.round(v).toLocaleString("en-US");
  const round = (v) => (v < 1000 || Math.abs(v - 2000) < 50 ? Math.round(v / 10) * 10 : Math.round(v / 50) * 50); // finer next to the limit, so 2,023 never reads as 2,000
  const few = (v) => (v < 50 ? "under 50" : num(round(v)));
  const short = (n) => String(n || "").replace(/ (Street|Avenue|Drive|Road|Lane|Boulevard|Circle|Court|Trail|Parkway)$/, "").replace(/^Mc C/, "McC").replace(/^((West |East )?)Saint /, "$1St. ").replace(/^West /, "W ").replace(/^East /, "E ").replace(/^South (?!5th$)/, "S ").replace(/^North /, "N ");
  const miles = (v) => (v > 0 && v < 0.05 ? "under 0.1" : v ? (Math.round(v * 10 + 1e-6) / 10).toFixed(1) : "0") + " mi";
  const money = (o, w) => (w && w.cost) || (o.key === "today" ? "—" : `$${total(o.cost).toFixed(total(o.cost) < 0.2 ? 2 : 1)}M`.replace(/(\.\d)0M/, "$1M"));
  const total = (c) => Object.values(c || {}).reduce((a, b) => a + b, 0);
  const secs = (s) => (s < 3 ? "almost none" : s < 90 ? `${Math.round(s)} seconds` : `${(s / 60).toFixed(1)} minutes`);
  const gentle = () => (matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth");
  const get = async (f) => { const r = await fetch(ROUTE.data + f); if (!r.ok) throw new Error(f); return r.json(); };
  const LIMIT = 2000, YEARS = [["2015", "2015 counts"], ["recent", "2023 estimates"]];
  const st = { o: "", year: "2015", change: false, photo: false, sel: -1 };
  const words = new Map(ROUTE.options.map((o) => [o.key, o]));
  let S = [], P = null, corner = new Map(), paths = [];

  const map = window.StreetMap($("map"), { pick: (i) => pick(i), zoom: (a, b) => { $("zin").disabled = a; $("zout").disabled = b; $("zall").disabled = !$("map").classList.contains("z"); } });

  /* ---------- the design on screen ---------- */
  const none = { cut: [], enter: [], hump: [], one: [], posts: [] };
  const today = () => ({ ...P.options[0], key: "today", kind: P.options[0].now, plan: none, spots: [], cost: {} });
  const opt = (k = st.o) => (k === "today" ? today() : P.options.find((o) => o.key === k));
  const res = (o, y = st.year) => (o.key === "today" ? { v: P.today[y], grade: P.options[0][y].today, side: { up: [] }, longest: 0 } : o[y]);
  const LANES = new Set(["protected", "path", "lane"]), laned = (o) => o.kind.some((k) => LANES.has(k)); // other kinds: "crossing" and "gap", neither shared nor a lane
  const before = (o, y = st.year) => P.options[0][y].today;

  /* ---------- names of blocks ---------- */
  const ends = (i) => {
    const s = S[i], out = new Map();
    for (const j of map.block(i)) for (const p of [S[j].pts[0], S[j].pts[S[j].pts.length - 1]]) { const c = [...(corner.get(p.join()) || [])].filter((n) => n !== s.n); if (c.length) out.set(c[0], p[1] + p[0] * 0.2); }
    return [...out].sort((a, b) => a[1] - b[1]).map((a) => short(a[0]));
  };
  const title = (i) => { const s = S[i], e = ends(i); if (!s.n) return "Unnamed street"; return short(s.n) + (e.length > 1 ? `, ${e[0]} to ${e[e.length - 1]}` : e.length ? `, at ${e[0]}` : ""); };
  const peak = (v, bl) => Math.max(...bl.map((j) => v[j]));

  /* ---------- buttons, and the four numbers ---------- */
  const ON = "background:var(--foreground);color:var(--background);border-color:var(--foreground)", OFF = "background:var(--background);color:var(--foreground);border-color:var(--border)";
  const buttons = () => {
    const main = ROUTE.options.filter((o) => o.main), rest = ROUTE.options.filter((o) => !o.main), other = rest.some((o) => o.key === st.o);
    $("opts").innerHTML = [{ key: "today", btn: "Today" }, ...main].map((o) => `<button type="button" data-o="${o.key}" aria-pressed="${st.o === o.key}" style="${st.o === o.key ? ON : OFF}" class="px-3 min-h-[44px] rounded-md border font-semibold nav-tr">${esc(o.btn)}</button>`).join("")
      + (rest.length ? `<select id="more" aria-label="Other designs" style="${other ? ON : OFF}" class="px-3 min-h-[44px] max-w-full rounded-md border font-semibold"><option value="">Other designs (${rest.length})</option>${rest.map((o) => `<option value="${o.key}" ${st.o === o.key ? "selected" : ""}>${esc(o.btn)}</option>`).join("")}</select>` : "");
    if (rest.length) $("more").onchange = (e) => e.target.value && design(e.target.value);
    all("[data-year]").forEach((b) => { const on = b.dataset.year === st.year; b.style.background = on ? "var(--primary)" : "transparent"; b.style.color = on ? "var(--primary-foreground)" : "var(--foreground)"; b.setAttribute("aria-pressed", on); });
    const t = st.o === "today", w = words.get(st.o);
    $("desc").innerHTML = t ? esc(ROUTE.today) : `<strong>${esc(w.name)}.</strong> ${esc(w.desc)}`;
  };
  const tile = (name, big, small, color) => `<div><div class="text-[13px] font-medium text-[var(--muted-foreground)]">${name}</div><div class="text-2xl font-extrabold tabular-nums mt-0.5" ${color ? `style="color:var(--${color})"` : ""}>${big}</div><div class="text-[13px] text-[var(--muted-foreground)] mt-0.5">${small}</div></div>`;
  const stats = () => {
    const o = opt(), r = res(o), g = r.grade, a = before(o), t = o.key === "today", apart = !g.share_mi, ok = g.max <= LIMIT;
    $("stats").innerHTML = [
      apart ? tile("Cars sharing with bikes", "None", "Bikes get their own lane") : tile(ROUTE.average || "Average cars a day", num(round(g.mean)), t ? "On blocks bikes share" : `${num(round(a.mean))} today`),
      apart ? tile("Busiest shared block", "None", "No shared blocks left") : tile("Busiest shared block", num(round(g.max)), ok ? "Within the 2,000 limit" : "Over the 2,000 limit", ok ? "success" : "error"),
      tile("Miles over 2,000", miles(g.over_mi), t ? `Of ${g.miles.toFixed(1)} miles in all` : `${miles(a.over_mi)} today`, g.over_mi ? "" : "success"),
      t ? tile("Cost", "—", "No change for drivers") : o.key === "own" ? tile(o.plan.one.length ? "Closures and one-way blocks" : "Closures", o.spots.length + new Set(o.plan.one.map((e) => S[e >> 1].b)).size, `Longest added drive: ${secs(r.longest)}`) : tile("Cost", money(o, words.get(o.key)), `Longest added drive: ${secs(r.longest)}`),
    ].join("");
  };

  /* ---------- chart along the route ---------- */
  const plot = $("chart"), ruler = document.createElement("canvas").getContext("2d"); let X = null;
  const wide = (t, b) => { ruler.font = `${b ? 700 : 500} 13px 'IBM Plex Sans', Arial, sans-serif`; return ruler.measureText(t).width; };
  // half blocks joined back into whole blocks
  const bars = (o) => { const out = []; o.seg.forEach((i, j) => { const q = out[out.length - 1]; if (q && q.block === S[i].b && q.kind === o.kind[j]) { q.b = o.at[j + 1]; q.i.push(i); } else out.push({ block: S[i].b, kind: o.kind[j], own: !!o.kind[j], lane: LANES.has(o.kind[j]), a: o.at[j], b: o.at[j + 1], i: [i] }); }); return out; };
  const chart = () => {
    if (!P) return;
    const o = opt(), r = res(o), v = r.v, v0 = P.today[st.year], W = plot.clientWidth, L = 46, T = 20, B = 218, H = B + 74, len = o.at[o.seg.length]; if (!W) return;
    const top = Math.max(3000, ...P.options.flatMap((q) => q.seg.flatMap((i, j) => (q.now[j] && q.kind[j] ? [] : [P.today["2015"][i], q["2015"].v[i]])))), step = top > 6500 ? 2000 : 1000, max = Math.ceil(top / step) * step;
    const x = (f) => L + (f / len) * (W - L - 2), y = (c) => B - (Math.min(c, max) / max) * (B - T), list = bars(o); X = { len, L, W };
    let h = ""; for (let c = step; c <= max; c += step) if (c !== LIMIT) h += `<line class="gr" x1="${L}" x2="${W}" y1="${y(c)}" y2="${y(c)}"/><text x="${L - 7}" y="${y(c) + 4}" text-anchor="end">${num(c)}</text>`;
    const bar = (k, c, fill) => { const a = x(k.a) + 0.5, w = Math.max(x(k.b) - x(k.a) - 1, 1), t = y(c), q = Math.min(3, w / 2, Math.max(0, B - t)); return `<path d="M${a} ${B}V${t + q}q0 ${-q} ${q} ${-q}h${w - 2 * q}q${q} 0 ${q} ${q}V${B}Z" ${fill}/>`; };
    for (const k of list) {
      const c = peak(v, k.i), was = peak(v0, k.i);
      if (o.key !== "today" && was > c && !k.own) h += bar(k, was, `fill="${map.heat(was)}" opacity=".26"`);
      h += bar(k, c, k.own ? 'class="off"' : `fill="${map.heat(c)}"`);
      if (k.lane) h += `<rect fill="var(--primary)" x="${x(k.a)}" width="${Math.max(x(k.b) - x(k.a), 1)}" y="${B + 3}" height="5"/>`;
    }
    h += `<line class="bs" x1="${L}" x2="${W}" y1="${B}" y2="${B}"/><line class="lm" x1="${L}" x2="${W}" y1="${y(LIMIT)}" y2="${y(LIMIT)}"/><text class="st" x="${L - 7}" y="${y(LIMIT) + 4}" text-anchor="end">2,000</text>`;
    const open = list.filter((k) => !k.own); if (open.length) { const k = open.reduce((a, b) => (peak(v, b.i) > peak(v, a.i) ? b : a)), c = peak(v, k.i); h += `<text class="st halo" x="${Math.min(W - 20, Math.max(L + 20, x((k.a + k.b) / 2)))}" y="${y(c) - 7}" text-anchor="middle">${num(round(c))}</text>`; }
    for (const s of o.spots) { const f = spotAt(o, s); if (f !== null) h += `<path fill="#e2551f" stroke="var(--background)" stroke-width="1.5" d="M${x(f)} ${B - 7}l7 7l-7 7l-7 -7z"/>`; }
    // street names under their stretch, then the cross streets that fit
    const run = []; o.seg.forEach((i, j) => { const m = S[i].n, q = run[run.length - 1]; if (q && (q.n === m || !m || o.at[j + 1] - o.at[j] < 90)) q.b = o.at[j + 1]; else run.push({ n: m, a: o.at[j], b: o.at[j + 1] }); });
    const fits = run.map((q) => wide(short(q.n), 1) + 6 < x(q.b) - x(q.a)); run.forEach((q, j) => { const a = x(q.a), b = x(q.b), t = short(q.n); if (j && (fits[j] || fits[j - 1])) h += `<line class="bs" x1="${a}" x2="${a}" y1="${B + 9}" y2="${B + 28}"/>`; if (fits[j]) h += `<text class="st" x="${(a + b) / 2}" y="${B + 24}" text-anchor="middle">${esc(t)}</text>`; });
    const used = []; for (const [f, m, big] of o.cross.slice().sort((a, b) => b[2] - a[2])) { const t = short(m).replace("Research", "US 183"), w = wide(t, big), p = Math.min(Math.max(x(f), w / 2), W - w / 2), lo = p - w / 2 - 7, hi = p + w / 2 + 7, row = [0, 1].find((z) => !used.some((u) => u[2] === z && u[0] < hi && u[1] > lo)); if (row === undefined || (!big && row)) continue; used.push([lo, hi, row]); h += `<line class="gr" x1="${x(f)}" x2="${x(f)}" y1="${B + 30}" y2="${B + 37 + row * 17}"/><text ${big ? 'class="st"' : ""} x="${p}" y="${B + 50 + row * 17}" text-anchor="middle">${esc(t)}</text>`; }
    if (st.sel >= 0) for (const k of list) if (k.block === S[st.sel].b) h += `<rect class="on" x="${x(k.a)}" y="${y(peak(v, k.i))}" width="${Math.max(x(k.b) - x(k.a), 2)}" height="${B - y(peak(v, k.i))}"/>`;
    plot.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Cars a day on each block of the route. Busiest shared block ${num(round(r.grade.max))}. The limit for sharing is 2,000. The same numbers are in the table further down.">${h}</svg>`;
    $("chartKey").innerHTML = `<span><i class="lim"></i>2,000, NACTO’s limit for sharing</span>${o.key === "today" ? "" : '<span><i class="was"></i>today</span>'}${laned(o) ? '<span><i class="lane"></i>bike lane or path</span>' : ""}${o.spots.length ? '<span><i class="stop"></i>closure</span>' : ""}`;
    read();
  };
  const spotAt = (o, s) => {
    const j = o.seg.findIndex((i) => (s.kind === "half" ? i === s.e >> 1 : S[i].b === s.block)); if (j < 0) return null;
    if (s.kind === "half") return o.fwd[j] === 1 - (s.e & 1) ? o.at[j] : o.at[j + 1];
    const q = o.seg.map((i, z) => (S[i].b === s.block ? z : -1)).filter((z) => z >= 0); return (o.at[q[0]] + o.at[q[q.length - 1] + 1]) / 2;
  };
  const read = (i = st.sel) => {
    const o = opt(), on = i >= 0 && o.seg.some((q) => S[q].b === S[i].b); if (!on) { $("chartRead").textContent = "Tap a bar for that block."; return; }
    const b = map.block(i), v = res(o).v, v0 = P.today[st.year]; $("chartRead").innerHTML = `<strong>${esc(title(i))}:</strong> ${few(peak(v0, b))} cars a day${o.key === "today" ? "" : ` today, ${few(peak(v, b))} with this design`}.`;
  };
  const near = (e) => { const f = ((e.clientX - plot.getBoundingClientRect().left - X.L) / (X.W - X.L - 2)) * X.len, o = opt(); let j = f <= 0 ? 0 : o.at.findIndex((a) => a > f) - 1; if (j < 0) j = o.seg.length - 1; while (j < o.seg.length - 1 && !S[o.seg[j]].n) j++; return o.seg[j]; };
  plot.addEventListener("pointermove", (e) => { if (X && e.pointerType === "mouse") read(near(e)); });
  plot.addEventListener("pointerleave", () => P && read());
  plot.addEventListener("click", (e) => X && pick(near(e), true));
  new ResizeObserver(chart).observe(plot);

  /* ---------- around the map ---------- */
  const level = (v, i, o) => {
    const j = o.seg.indexOf(i), k = j < 0 ? "" : o.kind[j];
    return k === "gap" ? "No safe way to ride this stretch today." : k === "crossing" ? "Riders go a few steps along the big street here, at the signal." : k === "path" ? "Bikes get a path beside the street here." : k === "protected" ? "Bikes have or get their own protected lane here, so the number of cars matters less." : k === "lane" ? "Bikes have a painted lane here. NACTO accepts that up to 3,000 cars a day." : S[i].k === 4 ? "A main street, built to carry this." : v <= 1500 ? "Few enough cars to share." : v <= LIMIT ? "Fine to share only if cars keep to 20 mph." : "Too many cars to share comfortably.";
  };
  const chip = (attr, text) => `<button type="button" ${attr} class="px-3 min-h-[44px] rounded-md border border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)] font-medium nav-tr">${text}</button>`;
  const fresh = (o, j) => (o.kind[j] === "protected" || o.kind[j] === "path") && o.kind[j] !== o.now[j]; // a lane or path this design adds
  const places = (o) => { const by = new Map(); o.spots.forEach((s, i) => { const t = s.label || `${short(s.street)}${s.a ? ` at ${short(s.a)}` : ""}`; by.has(t) ? by.get(t).push(i) : by.set(t, [i]); }); (P.have || []).forEach((h, i) => { if (h[3] === "beacon") by.set(`Beacon today: ${h[4]}`, ["h" + i]); }); if (o.key === "today") return by; (P.marks || []).forEach((m, i) => by.set(m[2], ["m" + i]));
    o.seg.forEach((i, j) => { const k = o.kind[j]; if (!fresh(o, j) || !S[i].n) return; const t = `${k === "path" ? "Path on" : "Lane on"} ${short(S[i].n)}`; by.has(t) ? by.get(t).push("s" + i) : by.set(t, ["s" + i]); }); return by; };
  const around = () => {
    const o = opt(), heat = map.HEAT, sw = (c, t) => `<span><i style="background:${c}"></i>${t}</span>`, t = o.key === "today";
    $("mapKey").innerHTML = (st.change && !t ? sw("#0072b2", "500+ fewer cars") + sw("#56b4e9", "fewer") + sw("#9aa3ad", "about the same") + sw("#e69f00", "more") + sw("#c2410c", "500+ more") : sw(heat[0][1], "up to 1,500 cars a day") + sw(heat[1][1], "1,500 to 2,000") + sw(heat[2][1], "over 2,000") + sw("#737c86", "main street"))
      + '<span><i class="band"></i>the route</span>' + (laned(o) ? '<span><i class="lane"></i>its own lane or path</span>' : "")
      + (o.plan.enter.length ? '<span><svg width="26" height="18" viewBox="0 0 26 18" aria-hidden="true"><rect x="13" y="6" width="12" height="6" rx="2" fill="#e2551f"/><path d="M6 15l5-8H1z" fill="#fff" stroke="#13251f" stroke-width="1.4"/></svg>half closure: cars can still drive out</span>' : "") + (o.plan.cut.length ? '<span><svg width="24" height="10" viewBox="0 0 26 10" aria-hidden="true"><rect width="26" height="8" y="1" rx="2" fill="#e2551f"/></svg>full diverter: only bikes pass</span>' : "")
      + (!t && (P.marks || []).length ? '<span><svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="7" fill="#0072b2"/><path d="M9 5.5v7M5.5 9h7" stroke="#fff" stroke-width="2"/></svg>new crossing</span>' : "")
      + ((P.have || []).some((h) => h[3] === "beacon") ? '<span><svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><rect x="1" y="1" width="18" height="18" rx="4.5" fill="#13251f" stroke="#fff"/><circle cx="6.2" cy="7" r="2.9" fill="#ff5a4f"/><circle cx="13.8" cy="7" r="2.9" fill="#ff5a4f"/><circle cx="10" cy="14" r="2.9" fill="#ffc933"/></svg>pedestrian beacon (PHB) here today</span>' : "")
      + ((P.have || []).some((h) => h[3] !== "beacon") ? `<span><svg width="12" height="18" viewBox="0 0 12 18" aria-hidden="true"><rect x="2" y="1" width="8" height="16" rx="3" fill="#13251f" stroke="#fff"/><g fill="#fff"><circle cx="6" cy="4.6" r="1.5"/><circle cx="6" cy="9" r="1.5"/><circle cx="6" cy="13.4" r="1.5"/></g></svg>signal today</span>` : "");
    const spots = places(o); $("spots").innerHTML = st.o === "own" ? window.ROUTE_EXTRAS.tools() : spots.size ? `<span class="self-center text-[var(--muted-foreground)]">Zoom to</span>${[...spots].map(([n, l]) => chip(`data-spot="${l.join()}"`, esc(n))).join("")}` : "";
    for (const [id, on, off] of [["change", st.change, t], ["photo", st.photo, false]]) { const b = $(id); if (!b) continue; b.setAttribute("aria-pressed", on && !off); b.disabled = off; b.style.cssText = on && !off ? ON : OFF + (off ? ";opacity:.45" : ""); }
  };
  const card = () => {
    const el = $("card"), i = st.sel; el.hidden = i < 0; if (i < 0) { el.innerHTML = ""; return; }
    const o = opt(), r = res(o), s = S[i], bl = map.block(i), v0 = P.today[st.year], t = o.key === "today", now = peak(r.v, bl), homes = bl.reduce((n, j) => n + S[j].u, 0), here = o.spots.find((q) => (q.kind === "half" ? bl.includes(q.e >> 1) : s.b === q.block)), facts = [];
    if (s.w) facts.push(`${s.w} feet wide`); if (homes) facts.push(`${num(homes)} home${homes > 1 ? "s" : ""}`);
    if (homes && r.add) { let a = 0; bl.forEach((j) => { const z = P.homes.indexOf(j); if (z >= 0) a += (r.add[z] * S[j].u) / homes; }); facts.push(a < 3 ? "an average drive from here takes about as long as now" : `an average drive from here takes ${Math.round(a)} seconds longer`); }
    el.innerHTML = `<div class="flex items-start justify-between gap-3"><div class="space-y-1 min-w-0"><div class="font-bold text-base">${esc(title(i))}</div><div><strong class="text-xl tabular-nums">${few(peak(v0, bl))}${t || few(now) === few(peak(v0, bl)) ? "" : ` to ${few(now)}`}</strong> cars a day${!t && few(now) === few(peak(v0, bl)) ? ", same as today" : ""}</div><p class="text-[var(--muted-foreground)]">${level(now, i, o)}${here ? (here.kind === "half" ? " Cars can’t drive in at the closed end." : " A full diverter sits on this block.") : ""}</p>${facts.length ? `<p class="text-[var(--muted-foreground)]">${esc(facts.join(", ").replace(/^./, (c) => c.toUpperCase()))}.</p>` : ""}</div><button type="button" id="shut" class="text-xl font-bold w-11 h-11 -mt-2 -mr-3 shrink-0 text-[var(--muted-foreground)] hover:text-[var(--foreground)]" aria-label="Close street details">&times;</button></div><div id="cardMore"></div>`;
    $("shut").onclick = () => pick(-1);
    if (window.ROUTE_EXTRAS && P) window.ROUTE_EXTRAS.card($("cardMore"), i);
  };

  /* ---------- lists inside the accordions ---------- */
  const compare = () => {
    const list = [["today", { name: "Today", desc: ROUTE.today }], ...words].filter(([k]) => k !== "own"), top = Math.max(3500, ...list.map(([k]) => res(opt(k)).grade.max));
    $("compare").innerHTML = list.map(([k, w]) => {
      const o = opt(k), r = res(o), g = r.grade, on = k === st.o, apart = !g.share_mi, up = (r.side.up || []).filter((q) => q[3] !== 2).slice(0, 2).map(([n, a, b]) => `${short(n)} +${num(round(b - a))}`).join(", ");
      return `<button type="button" data-o="${k}" data-jump aria-pressed="${on}" class="text-left rounded-md border p-4 flex flex-col justify-start gap-2 nav-tr ${on ? "border-[var(--primary)] bg-[var(--accent)]/60 ring-1 ring-[var(--primary)]" : "border-[var(--border)] bg-[var(--background)] hover:bg-[var(--card)]"}">
        <span class="flex items-start justify-between gap-2"><span class="font-semibold text-[15px]">${esc(w.name)}</span><span class="text-[13px] font-bold tabular-nums whitespace-nowrap text-[var(--muted-foreground)]">${money(o, w)}</span></span>
        <span class="relative block h-5 rounded bg-[var(--card)] border border-[var(--border)] overflow-hidden">${apart ? '<span class="h-full w-full flex items-center pl-2 text-[13px] font-semibold text-white" style="background:#0072b2">Bikes get their own lane</span>' : `<span class="block h-full" style="width:${Math.min(100, (g.max / top) * 100)}%;background:${map.heat(g.max)}"></span>`}<span style="left:${(LIMIT / top) * 100}%" class="absolute top-0 bottom-0 border-l-2 border-dashed border-[var(--foreground)] opacity-75"></span></span>
        <span class="text-[13px] tabular-nums text-[var(--muted-foreground)]">${apart ? "" : `Busiest block <strong class="text-[var(--foreground)]">${num(round(g.max))}</strong>, average ${num(round(g.mean))}. `}${k === "today" ? "" : up ? `Most added elsewhere: ${esc(up)}.` : "No nearby street gains much."}</span>
        <span class="text-[15px] text-[var(--muted-foreground)] leading-snug">${esc(w.desc)}</span></button>`;
    }).join("");
  };
  const rows = (l, name) => (!l.length ? "" : `${name ? `<p class="font-semibold text-[var(--foreground)]">${name}</p>` : ""}<ul class="divide-y divide-[var(--border)]">${l.slice(0, 8).map(([n, a, b]) => `<li><button type="button" data-gain="${esc(n)}" class="w-full min-h-[44px] flex items-center justify-between gap-3 text-left hover:text-[var(--link)]"><span>${esc(short(n))}</span><span class="tabular-nums">${num(round(a))} to <strong>${num(round(b))}</strong></span></button></li>`).join("")}</ul>${l.length > 8 ? `<p>${l.length - 8} more streets gain less than these.</p>` : ""}`);
  const gains = () => {
    const o = opt(), up = res(o).side.up || [], name = o.key === "today" ? "" : words.get(o.key).name;
    $("gains").innerHTML = o.key === "today" ? "<p>Pick a design above to see which streets gain cars.</p>" : !up.length ? `<p>With “${esc(name)}”, no nearby street gains more than 75 cars a day.</p>` : `<p>${esc(name)}: cars a day now, and after. We assume nobody gives up a car trip, so these are on the high side.</p>${rows(up.filter((q) => q[3] !== 2), "")}${rows(up.filter((q) => q[3] === 2), "Main streets")}`;
  };
  const table = () => {
    const cols = [["today", "Today"], ...ROUTE.options.filter((o) => o.main && o.key !== "own").map((o) => [o.key, o.btn])], base = opt(ROUTE.options.find((o) => o.pick).key);
    let street = "";
    const line = (k) => {
      const [name, ...rest] = title(k.i[0]).split(", "), head = name === street ? "" : `<tr><th colspan="${cols.length + 1}" class="pt-4 pb-1 text-left font-semibold text-[var(--foreground)]">${esc(name)}</th></tr>`; street = name;
      return `${head}<tr class="border-b border-[var(--border)]"><td class="py-2 pr-2">${esc(rest.join(", ").replace(/^at /, "At ") || "Whole street")}</td>${cols.map(([c]) => `<td class="py-2 pl-2 text-right align-top">${num(round(peak(res(opt(c)).v, k.i)))}</td>`).join("")}</tr>`;
    };
    $("blocks").innerHTML = `<table class="w-full tabular-nums"><thead><tr class="text-left border-b border-[var(--border)]"><th class="py-2 pr-2 font-semibold align-bottom">Cars a day</th>${cols.map((c) => `<th class="py-2 pl-2 font-semibold text-right align-bottom">${esc(c[1])}</th>`).join("")}</tr></thead><tbody>${bars(base).filter((k) => S[k.i[0]].n && k.b - k.a > 45).map(line).join("")}</tbody></table>`;
  };

  /* ---------- putting it together ---------- */
  const paint = () => {
    const o = opt(), r = res(o), seen = new Set(), build = []; if (o.key === "today") st.change = false;
    o.seg.forEach((i, j) => { if (fresh(o, j) && !seen.has(S[i].b)) { seen.add(S[i].b); build.push([S[i].b, o.kind[j]]); } });
    map.route(o.seg, o.kind.map((k) => (LANES.has(k) ? k : ""))); map.set({ fresh: o.key !== "today", v: r.v, v0: P.today[st.year], change: st.change, photo: st.photo, plan: { ...none, ...o.plan }, build, sel: st.sel, paths });
    buttons(); stats(); chart(); around(); card(); compare(); gains(); if ($("blocks").closest("details").open) table();
  };
  const design = (k) => { st.o = k; paths = []; if (k !== "own") st.sel = -1; if (k === "own") window.ROUTE_EXTRAS.start(); paint(); };
  const pick = (i, far) => {
    st.sel = i; paths = []; map.set({ sel: i, paths }); chart(); card();
    if (far && i >= 0) { const q = map.along(S[i].pts, 0.5); map.go(q[0], q[1], Math.min(map.now().k, 6)); }
    else if (i >= 0) { const y = $("card").getBoundingClientRect().top - innerHeight * 0.72; if (y > 0) scrollBy({ top: y, behavior: gentle() }); }
  };
  const toMap = () => { const r = $("map").getBoundingClientRect(); if (r.top < 90 || r.bottom > innerHeight + 40) $("mapBox").scrollIntoView({ block: "start", behavior: gentle() }); };
  const zoomTo = (ids) => {
    const o = opt(), pts = ids.flatMap((i) => { if (i[0] === "s") { const l = S[+i.slice(1)].pts; return [l[0], l[l.length - 1]]; } if (i[0] === "m") return [P.marks[+i.slice(1)]]; if (i[0] === "h") return [P.have[+i.slice(1)]]; const s = o.spots[+i]; return [s.kind === "half" ? map.atHalf(s.e) : map.at(s.block)]; });
    const q = [0, 1].map((a) => pts.reduce((n, p) => n + p[a], 0) / pts.length), far = Math.max(0, ...pts.map((p) => Math.hypot(p[0] - q[0], p[1] - q[1])));
    map.go(q[0], q[1], Math.max(0.32, (far * 2.6) / Math.min(map.now().W, map.now().H))); toMap();
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || !P) return; const d = b.dataset;
    if (d.year) { st.year = d.year; paths = []; if (st.o === "own") window.ROUTE_EXTRAS.start(); paint(); }
    else if (d.show) { st.photo = d.photo === "1"; if (st.o !== d.show) design(d.show); else paint(); d.at === "xy" ? (map.go(0, -330, 0.3), toMap()) : zoomTo(d.at.split(",")); }
    else if (d.o) { design(d.o); if ("jump" in d) $("plan").scrollIntoView({ block: "start", behavior: gentle() }); }
    else if (d.spot) zoomTo(d.spot.split(","));
    else if (d.gain) { const v = res(opt()).v, v0 = P.today[st.year]; let best = -1; S.forEach((s, i) => { if (s.n === d.gain && s.k !== 0 && !s.g && (best < 0 || v[i] - v0[i] > v[best] - v0[best])) best = i; }); if (best >= 0) { pick(best, true); const q = map.along(S[best].pts, 0.5); map.go(q[0], q[1], 3); toMap(); } }
    else if (b.id === "change") { st.change = !st.change; paint(); } else if (b.id === "photo") { st.photo = !st.photo; paint(); }
  });
  $("zin").onclick = () => map.zoom(1.8); $("zout").onclick = () => map.zoom(1 / 1.8); $("zall").onclick = () => map.home();
  $("blocks").closest("details").addEventListener("toggle", (e) => e.target.open && P && table());
  if (document.fonts) document.fonts.ready.then(() => P && chart());

  let streets, plans;
  try { [streets, plans] = await Promise.all([get("streets.json"), get("plans.json")]); } catch (e) { $("status").textContent = "The map did not load. Reload the page to try again."; return; }
  S = streets; P = { ...plans[0], options: plans.slice(1) }; st.o = ROUTE.options.find((o) => o.pick).key;
  map.streets(S, { box: P.box, turn: P.turn, marks: P.marks, have: P.have, photos: P.photos, photo: ROUTE.data + "photo/", at: P.at });
  S.forEach((s) => { for (const p of [s.pts[0], s.pts[s.pts.length - 1]]) { const c = p.join(); if (!corner.has(c)) corner.set(c, new Set()); if (s.n) corner.get(c).add(s.n); } });
  window.REPORT = { S, P, st, map, get, opt, res, paint, short, num, round, chip, setPaths: (l) => { paths = l; map.set({ paths }); }, status: (t) => { $("status").textContent = t; } };
  if (window.ROUTE_EXTRAS) window.ROUTE_EXTRAS.ready(window.REPORT);
  paint();
  get("ground.json").then((g) => { map.ground(g); $("status").textContent = ""; }).catch(() => { $("status").textContent = "Buildings and trees did not load. The traffic map still works."; });
})();
