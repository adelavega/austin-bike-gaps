/* The five-street page: overview bars, one street at a time, its options, chart, map and details. */
(async function () {
  const $ = (i) => document.getElementById(i), all = (q) => [...document.querySelectorAll(q)], esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
  const num = (v) => Math.round(v).toLocaleString("en-US"), round = (v) => (v < 1000 ? Math.round(v / 10) * 10 : Math.round(v / 50) * 50), few = (v) => (v < 50 ? "under 50" : num(round(v)));
  const short = (n) => n.replace(/ (Street|Avenue|Drive|Road|Lane|Boulevard)$/, "").replace(/^Mc C/, "McC").replace(/^((West )?)Saint /, "$1St. "), miles = (v) => (v < 0.05 && v > 0 ? "under 0.1" : v ? v.toFixed(1) : "0");
  const money = (v) => `$${v.toFixed(1)}M`, sum = (o) => Object.values(o).reduce((a, b) => a + b, 0);
  const LIMIT = 2000, R = window.STREETS, by = Object.fromEntries(R.map((r) => [r.key, r]));
  const st = { r: "", o: "", year: "2015", change: false, sel: -1 };
  let S = [], P = null, D = null, own = new Map(), corner = new Map(), token = 0;
  const get = async (f) => { const r = await fetch(f); if (!r.ok) throw new Error(f); return r.json(); };
  const map = window.StreetMap($("map"), { pick: (i) => pick(i), zoom: (a, b) => { $("zin").disabled = a; $("zout").disabled = b; $("zall").disabled = !$("map").classList.contains("z"); } });

  /* ---------- the five at a glance ---------- */
  let G = null;
  const rows = () => {
    if (!G) return;
    const top = Math.max(...R.flatMap((r) => ["2015", "recent"].map((y) => G[r.key].over[y][0])));
    $("rows").innerHTML = R.map((r) => { const g = G[r.key], v = g.over[st.year]; return `<button type="button" data-go="${r.key}"><span class="nm"><span>${r.n}</span><em>${g.miles.toFixed(1)} mi, ${money(g.cost)}</em></span>${["Today", "Cushions", "Our pick"].map((n, i) => `<span class="b"><span>${n}</span><i style="width:${(v[i] / top) * 100}%"></i><b>${miles(v[i])}</b></span>`).join("")}</button>`; }).join("");
  };

  /* ---------- numbers for the option on screen ---------- */
  const opt = () => (st.o === "today" ? { ...P.options[0], key: "today", kind: P.options[0].now, plan: { cut: [], enter: [], hump: [] }, spots: [], cost: {} } : P.options.find((o) => o.key === st.o));
  const res = (o) => (o.key === "today" ? { v: P.today[st.year], grade: P.options[0][st.year].today, today: P.options[0][st.year].today } : o[st.year]);
  const ends = (i) => { const s = S[i], out = new Set(); for (const j of map.block(i)) for (const p of [S[j].pts[0], S[j].pts[S[j].pts.length - 1]]) { const c = [...(corner.get(p.join()) || [])].filter((n) => n !== s.n); if (c.length) out.add(JSON.stringify([p[1] + p[0] * 0.2, c[0]])); } return [...new Set([...out].map(JSON.parse).sort((a, b) => a[0] - b[0]).map((a) => short(a[1])))]; };
  const title = (i) => { const s = S[i], e = ends(i); if (!s.n) return "Unnamed street"; return short(s.n) + (e.length > 1 ? `, ${e[0]} to ${e[e.length - 1]}` : e.length ? `, at ${e[0]}` : ""); };

  const stats = () => {
    const o = opt(), r = res(o), t = o.key === "today", a = P.options[0][st.year].today, b = r.grade, c = sum(o.cost), none = !b.share_mi;
    $("stats").innerHTML = [
      none ? ["None", "of the route is shared with cars any more."] : [t ? num(round(a.mean)) : `${num(round(a.mean))} <i>to</i> ${num(round(b.mean))}`, "cars a day on the shared blocks, on average."],
      [t ? miles(a.over_mi) : `${miles(a.over_mi)} <i>to</i> ${miles(b.over_mi)}`, `miles shared with more than 2,000 cars a day${none ? "" : `. The busiest shared block has ${num(round(b.max))}`}.`],
      t ? [`${b.miles.toFixed(1)}`, `miles in all. Bikes share ${b.share_mi.toFixed(1)} of them with cars.`] : [r.longest < 5 ? "Seconds" : `${r.longest} <i>sec</i>`, r.longest < 5 ? "of extra driving at most, for any home nearby." : "of extra driving on an average trip, for the home it affects most."],
      t ? null : [money(c), `to build. ${o.plan.enter.length + o.plan.cut.length ? "" : "Closes no turns."}`],
    ].filter(Boolean).map(([h, s]) => `<div><b>${h}</b><span>${s}</span></div>`).join("");
  };

  /* ---------- chart along the route ---------- */
  const plot = document.querySelector(".plot"); let X = null;
  const text = document.createElement("canvas").getContext("2d");
  const wide = (t, b) => { text.font = `${b ? 700 : 500} 13px Overpass, Arial, sans-serif`; return text.measureText(t).width; };
  const chart = () => {
    if (!P) return;
    const o = opt(), r = res(o), v = r.v, v0 = P.today[st.year], W = plot.clientWidth, H = 292, L = 50, T = 14, B = 212, n = o.seg.length, len = o.at[n];
    if (!W) return;
    const top = Math.max(3000, ...P.options.flatMap((q) => q.seg.flatMap((i) => [P.today["2015"][i], q["2015"].v[i], q.recent.v[i]]))), step = top > 6500 ? 2000 : 1000, max = Math.ceil(top / step) * step;
    const x = (f) => L + (f / len) * (W - L - 4), y = (c) => B - (c / max) * (B - T); X = { x, len, L, W };
    let h = ""; for (let c = 0; c <= max; c += step) h += `<line class="${c ? "gr" : "bs"}" x1="${L}" x2="${W}" y1="${y(c)}" y2="${y(c)}"/><text x="${L - 7}" y="${y(c) + 4}" text-anchor="end">${c ? num(c) : 0}</text>`;
    // bars: colored where bikes share, grey where they have their own space
    let was = "", prev = null;
    o.seg.forEach((i, j) => {
      const a = x(o.at[j]), b = x(o.at[j + 1]), k = o.kind[j], small = o.at[j + 1] - o.at[j] < 40;
      h += `<rect ${k ? 'class="quiet"' : `fill="${map.heat(v[i])}"`} x="${a}" width="${Math.max(b - a - (small ? 0 : 0.6), 0.6)}" y="${y(v[i])}" height="${B - y(v[i])}"/><rect class="${k ? "own" : "sh"}" x="${a}" width="${Math.max(b - a, 0.6)}" y="${B + 5}" height="9"/>`;
      was += `${j ? "L" : "M"}${a} ${y(v0[i])}L${b} ${y(v0[i])}`;
    });
    // the limit, only where it applies
    let from = null; o.kind.forEach((k, j) => { const share = !k; if (share && from === null) from = o.at[j]; if (from !== null && (!share || j === n - 1)) { const to = share ? o.at[j + 1] : o.at[j]; if (to - from > 60) h += `<line class="lm" x1="${x(from)}" x2="${x(to)}" y1="${y(LIMIT)}" y2="${y(LIMIT)}"/>`; from = null; } });
    if (o.key !== "today") h += `<path class="was" d="${was}"/>`;
    for (const s of o.spots) { const j = o.seg.findIndex((i) => (s.kind === "half" ? i === s.e >> 1 : S[i].b === s.block)); if (j < 0) continue; const f = s.kind === "full" ? (() => { const q = o.seg.map((i, z) => (S[i].b === s.block ? z : -1)).filter((z) => z >= 0); return (o.at[q[0]] + o.at[q[q.length - 1] + 1]) / 2; })() : o.fwd[j] === 1 - (s.e & 1) ? o.at[j] : o.at[j + 1]; const p = x(f); h += `<path class="fc" d="M${p} ${B - 7}l7 7l-7 7l-7 -7z" stroke="var(--paper)" stroke-width="1.5"/>`; }
    // street names under their stretch, then the cross streets that fit
    const run = []; o.seg.forEach((i, j) => { const m = S[i].n, q = run[run.length - 1]; if (q && (q.n === m || !m || o.at[j + 1] - o.at[j] < 90)) q.b = o.at[j + 1]; else run.push({ n: m, a: o.at[j], b: o.at[j + 1] }); });
    run.forEach((q, j) => { const a = x(q.a), b = x(q.b), t = short(q.n).replace(/^West /, "W "); if (j) h += `<line class="bs" x1="${a}" x2="${a}" y1="${B + 5}" y2="${B + 34}"/>`; if (wide(t, 1) + 6 < b - a) h += `<text class="st" x="${(a + b) / 2}" y="${B + 31}" text-anchor="middle">${esc(t)}</text>`; });
    const used = [[-9, -9]], put = o.cross.slice().sort((a, b) => b[2] - a[2]); let cr = "";
    for (const [f, m, big] of put) { const t = short(m).replace("West ", "W ").replace("East ", "E ").replace("South ", "S ").replace("North ", "N ").replace("Research", "US 183"), w = wide(t, big), p = Math.min(Math.max(x(f), L - 30 + w / 2), W - w / 2), lo = p - w / 2 - 7, hi = p + w / 2 + 7; let row = [0, 1].find((z) => !used.some((u) => u[2] === z && u[0] < hi && u[1] > lo)); if (row === undefined || (!big && row)) continue; used.push([lo, hi, row]); cr += `<line class="gr" x1="${x(f)}" x2="${x(f)}" y1="${B + 37}" y2="${B + 44 + row * 17}"/><text ${big ? 'class="st"' : ""} style="${big ? "" : "font-weight:500"}" x="${p}" y="${B + 57 + row * 17}" text-anchor="middle">${esc(t)}</text>`; }
    h += cr;
    if (st.sel >= 0) { const q = o.seg.map((i, z) => (S[i].b === S[st.sel].b ? z : -1)).filter((z) => z >= 0); if (q.length) { const a = x(o.at[q[0]]), b = x(o.at[q[q.length - 1] + 1]), m = Math.max(...q.map((z) => v[o.seg[z]])); h += `<rect class="on" x="${a}" y="${y(m)}" width="${Math.max(b - a, 2)}" height="${B - y(m)}"/>`; } }
    plot.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Cars a day on each block, north to south. Average ${num(r.grade.mean)} and busiest ${num(r.grade.max)} on shared blocks.">${h}</svg>`;
    $("key").innerHTML = `<span><i></i>2,000: the limit for sharing at 20 mph</span>${o.key === "today" ? "" : '<span><i class="w"></i>today</span>'}<span><i class="s"></i>shared with cars</span>${o.kind.some(Boolean) ? '<span><i class="o"></i>own lane or path</span>' : ""}${o.spots.length ? '<span><i class="f"></i>closure</span>' : ""}`;
    read();
  };
  const read = (i = st.sel) => {
    const o = opt(), v = res(o).v, v0 = P.today[st.year]; if (i < 0 || !o.seg.some((q) => S[q].b === S[i].b)) { $("read").textContent = "North is on the left. Tap a block for its numbers."; return; }
    const b = map.block(i), m = (u) => Math.max(...b.map((j) => u[j])); $("read").innerHTML = `<b>${esc(title(i))}</b>: ${few(m(v0))} cars a day${o.key === "today" ? "" : ` now, ${few(m(v))} with this option`}.`;
  };
  const near = (e) => { const f = ((e.clientX - plot.getBoundingClientRect().left - X.L) / (X.W - X.L - 4)) * X.len, o = opt(); let j = o.at.findIndex((a) => a > f) - 1; if (f <= 0) j = 0; if (j < 0) j = o.seg.length - 1; while (j < o.seg.length - 1 && !S[o.seg[j]].n) j++; return o.seg[j]; };
  plot.addEventListener("pointermove", (e) => { if (X && e.pointerType === "mouse") read(near(e)); });
  plot.addEventListener("pointerleave", () => P && read());
  plot.addEventListener("click", (e) => X && pick(near(e), true));
  new ResizeObserver(chart).observe(plot);

  /* ---------- beside the map ---------- */
  const level = (v, i) => { const s = S[i], k = own.get(i); return k === "path" ? "Bikes get a path beside the street here." : k === "protected" ? "Bikes have or get their own protected lane here, so the number of cars matters less." : k === "lane" ? (v > 3000 ? "Bikes have a painted lane, but NACTO calls for a buffer or a curb above 3,000 cars a day." : "Bikes have a painted lane, which NACTO accepts up to 3,000 cars a day.") : s.k === 4 ? "A main street, built to carry this." : v <= 500 ? "Calm: easy for almost anyone on a bike." : v <= 1500 ? "Within NACTO’s limit for sharing, even at 25 mph." : v <= 2000 ? "Fine to share only if cars keep to 20 mph." : "Over the limit for sharing."; };
  const where = (s) => (s.kind === "full" ? `Full filter: ${short(s.street)}, ${short(s.a || "") ? `${short(s.a)} to ${short(s.b)}` : "mid-block"}` : `Half closure: ${short(s.street)}${s.a ? ` at ${short(s.a)}` : ""}`);
  const built = (o) => { const out = []; o.seg.forEach((i, j) => { const k = o.kind[j]; if (!k || k === o.now[j]) return; const q = out[out.length - 1], n = S[i].n || (q && q.n); if (q && q.k === k && q.j === j - 1 && q.n === n) { q.j = j; q.ft += o.at[j + 1] - o.at[j]; q.i.push(i); } else out.push({ k, n, j, i: [i], ft: o.at[j + 1] - o.at[j] }); }); return out.filter((q) => q.ft > 60); };
  const panel = () => {
    const o = opt(), r = res(o), el = $("panel");
    if (st.sel < 0) {
      let h = `<h3>${o.key === "today" ? "Today" : esc(D.o[o.key].t)}</h3>`;
      const b = built(o);
      if (o.spots.length) h += `<ul class="spots">${o.spots.map((s, i) => `<li><button type="button" data-spot="${i}">${esc(where(s))}</button></li>`).join("")}</ul>`;
      if (b.length) h += `<h4>New lanes and paths</h4><ul class="spots">${b.map((q) => `<li><button type="button" data-see="${q.i[q.i.length >> 1]}"><span>${esc(short(q.n))}, ${q.k === "path" ? "path" : "protected lane"}</span><b>${num(Math.round(q.ft / 10) * 10)} ft</b></button></li>`).join("")}</ul>`;
      if (o.key !== "today") h += r.side.up.length ? `<h4>Streets that gain the most cars</h4><ul class="spots">${r.side.up.slice(0, 4).map(([n, a, c]) => `<li><button type="button" data-gain="${esc(n)}"><span>${esc(short(n))}</span><b>${num(round(a))} <i>to</i> ${num(round(c))}</b></button></li>`).join("")}</ul>` : `<p>No street nearby gains more than 75 cars a day.</p>`;
      else h += `<p>${esc(D.today)}</p>`;
      el.innerHTML = h + `<p class="hint">Tap any street for its traffic. Zoom in to see the pieces drawn on the real curbs. Their exact spots are examples.</p>`; return;
    }
    const i = st.sel, s = S[i], bl = map.block(i), v = r.v, v0 = P.today[st.year], m = (u) => Math.max(...bl.map((j) => u[j])), u = bl.reduce((n, j) => n + S[j].u, 0), cu = bl.reduce((n, j) => n + (S[j].q || 0), 0), hit = o.spots.find((q) => (q.kind === "half" ? bl.includes(q.e >> 1) : S[i].b === q.block));
    let h = `<button type="button" class="close" id="shut" aria-label="Close street details">×</button><h3>${esc(title(i))}</h3><p class="big">${few(m(v0))}${o.key === "today" ? "" : ` <i>to</i> ${few(m(v))}`} <span>cars a day</span></p><p>${level(m(v), i)}${hit ? (hit.kind === "half" ? " A half closure stops cars from driving in at one end." : " A full filter sits on this block.") : ""}</p>`;
    const facts = []; if (s.w) facts.push(`${s.w} feet wide`); if (cu >= 0.7) facts.push(`${Math.round(cu)} speed cushion${Math.round(cu) > 1 ? "s" : ""} already`); if (u) facts.push(`${num(u)} home${u > 1 ? "s" : ""}`); if (facts.length) h += `<p class="hint">${facts.join(", ").replace(/^./, (c) => c.toUpperCase())}.</p>`;
    if (u && r.add) { let a = 0; bl.forEach((j) => { const z = P.homes.indexOf(j); if (z >= 0) a += (r.add[z] * S[j].u) / u; }); h += `<p class="hint">${a < 3 ? "An average car trip from here takes about as long as now." : `An average car trip from here takes about ${Math.round(a)} seconds longer.`}</p>`; }
    el.innerHTML = h; $("shut").onclick = () => pick(-1);
  };
  const legend = () => {
    const o = opt(), H = map.HEAT, sw = (c, t) => `<span><i style="background:${c}"></i>${t}</span>`;
    let h = st.change ? sw("#14708f", "500+ fewer") + sw("#5fa9bf", "100 to 500 fewer") + sw("#9aa09b", "about the same") + sw("#e2964a", "100 to 500 more") + sw("#c0392f", "500+ more") : sw(H[0][1], "up to 500") + sw(H[1][1], "1,000") + sw(H[2][1], "1,500") + sw(H[3][1], "2,000") + sw(H[4][1], "more") + sw("#8a9294", "big street");
    h += '<span><i class="sh"></i>route, shared</span>'; if (o.kind.some(Boolean)) h += '<span><i class="own"></i>route, own lane or path</span>';
    if (o.plan.enter.length) h += '<span><svg width="26" height="18" viewBox="0 0 26 18"><rect x="13" y="6" width="12" height="6" rx="2" fill="#e2551f"/><path d="M6 15l5-8H1z" fill="#fff" stroke="#13251f" stroke-width="1.4"/></svg>half closure, arrow shows the open side</span>';
    if (o.plan.cut.length) h += '<span><svg width="26" height="10" viewBox="0 0 26 10"><rect width="26" height="8" y="1" rx="2" fill="#e2551f"/></svg>full filter</span>';
    if ((o.plan.hump || []).length) h += '<span><svg width="16" height="16" viewBox="0 0 16 16"><rect x="1" y="4" width="14" height="7" rx="2" fill="#13251f"/><rect x="2.5" y="5.8" width="11" height="3.4" fill="#fff"/></svg>cushion, once zoomed in</span>';
    $("legend").innerHTML = h;
  };

  /* ---------- putting it together ---------- */
  const paint = () => {
    if (!P) return; const o = opt(), r = res(o); if (o.key === "today") st.change = false;
    own = new Map(o.seg.map((i, j) => [i, o.kind[j]]).filter((q) => q[1]));
    const seen = new Set(), build = []; o.seg.forEach((i, j) => { const k = o.kind[j]; if ((k === "protected" || k === "path") && k !== o.now[j] && !seen.has(S[i].b)) { seen.add(S[i].b); build.push([S[i].b, k]); } });
    map.route(o.seg, o.kind); map.set({ v: r.v, v0: P.today[st.year], change: st.change, plan: o.plan, build, sel: st.sel });
    all("#opts button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.o === st.o)); all(".years button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.year === st.year)); all("[data-change]").forEach((b) => { b.setAttribute("aria-pressed", (b.dataset.change === "1") === st.change); b.disabled = b.dataset.change === "1" && o.key === "today"; });
    $("desc").textContent = o.key === "today" ? D.today : D.o[o.key].d;
    $("compare").innerHTML = P.options.map((q) => { const w = D.o[q.key], a = q["2015"].grade.over_mi, b = q.recent.grade.over_mi; return `<li><button type="button" data-o="${q.key}" aria-pressed="${q.key === st.o}"><span class="nm"><span>${esc(w.t)}${q.pick ? " (our pick)" : ""}</span><em>${money(sum(q.cost))}</em></span><span class="vd">${esc(w.v)}</span><span class="ov">Miles over 2,000: ${miles(a)} by 2015 counts, ${miles(b)} by 2023 estimates.</span></button></li>`; }).join("");
    stats(); chart(); panel(); legend();
  };
  const pick = (i, go) => { st.sel = i; map.set({ sel: i }); chart(); panel(); if (go && i >= 0) { const q = map.along(S[i].pts, 0.5), n = map.now(); map.go(q[0], q[1], Math.min(n.k, 6)); } if (i >= 0 && innerWidth < 960 && !go) $("panel").scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" }); };
  const cache = {};
  const load = (k) => (cache[k] = cache[k] || Promise.all([get(`${k}/streets.json`), get(`${k}/plans.json`)]).catch((e) => { delete cache[k]; throw e; }));
  const street = async (k, jump) => {
    const mine = ++token, D1 = by[k]; st.r = k; st.sel = -1;
    all("#tabs button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.go === k));
    $("name").textContent = D1.h; $("intro").innerHTML = D1.p.map((p) => `<p>${esc(p)}</p>`).join(""); $("know").innerHTML = D1.know.map((p) => `<li>${esc(p)}</li>`).join("");
    const nx = R[(R.indexOf(D1) + 1) % R.length]; $("next").textContent = `Next street: ${nx.n}`; $("next").dataset.go = nx.key;
    if (jump) $("plan").scrollIntoView();
    $("status").textContent = "Loading the map";
    let a, b; try { [a, b] = await load(k); } catch (e) { if (mine === token) $("status").textContent = "The map did not load. Tap the street’s name again to retry."; return; }
    if (mine !== token) return;
    S = a; D = D1; P = { ...b[0], options: b.slice(1) }; st.o = P.options.find((o) => o.pick).key;
    $("opts").innerHTML = `<button type="button" data-o="today">Today</button>` + P.options.map((o) => `<button type="button" data-o="${o.key}">${esc(D.o[o.key].t)}${o.pick ? "<small>our pick</small>" : ""}</button>`).join("");
    map.streets(S, { box: P.box, turn: P.turn }); corner = new Map(); S.forEach((s) => { for (const p of [s.pts[0], s.pts[s.pts.length - 1]]) { const c = p.join(); if (!corner.has(c)) corner.set(c, new Set()); if (s.n) corner.get(c).add(s.n); } });
    paint();
    get(`${k}/ground.json`).then((g) => { if (mine === token) { map.ground(g); $("status").textContent = ""; } }).catch(() => { if (mine === token) $("status").textContent = "Buildings and trees did not load. The traffic map still works."; });
  };

  $("tabs").innerHTML = R.map((r) => `<button type="button" data-go="${r.key}">${r.n}</button>`).join("");
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
    if (d.go) { const h = "#" + d.go, tab = b.closest("#tabs"); try { history.replaceState(null, "", h); } catch (x) {} street(d.go, !tab); }
    else if (d.year) { st.year = d.year; rows(); paint(); }
    else if (d.o) { st.o = d.o; st.sel = -1; const far = b.closest("#compare"); paint(); if (far) $("opts").scrollIntoView({ block: "start" }); }
    else if (d.change) { st.change = d.change === "1"; paint(); }
    else if (d.spot) { const o = opt(), s = o.spots[+d.spot], q = s.kind === "half" ? map.atHalf(s.e) : map.at(s.block); map.go(q[0], q[1], 0.3); show(); }
    else if (d.see) { const q = map.along(S[+d.see].pts, 0.5); map.go(q[0], q[1], 0.3); show(); }
    else if (d.gain) { const v = res(opt()).v, v0 = P.today[st.year]; let best = -1; S.forEach((s, i) => { if (s.n === d.gain && s.k !== 0 && !s.g && (best < 0 || v[i] - v0[i] > v[best] - v0[best])) best = i; }); if (best >= 0) { const q = map.along(S[best].pts, 0.5); map.go(q[0], q[1], 3); pick(best); show(); } }
  });
  const show = () => { if (innerWidth < 960) document.querySelector(".mapbox").scrollIntoView({ block: "center" }); };
  $("zin").onclick = () => map.zoom(1.8); $("zout").onclick = () => map.zoom(1 / 1.8); $("zall").onclick = () => map.home();
  addEventListener("hashchange", () => { const k = location.hash.slice(1); if (by[k] && k !== st.r) street(k, true); });

  const first = by[location.hash.slice(1)] ? location.hash.slice(1) : "grover";
  street(first, first !== "grover");
  try { G = (await get("five.json"))[0]; rows(); const t = (y) => R.reduce((n, r) => n + G[r.key].over[y][0], 0).toFixed(1) + " miles"; $("t15").textContent = t("2015"); $("t23").textContent = t("recent"); } catch (e) { $("rows").textContent = "These numbers did not load. Reload the page to try again."; }
})();
