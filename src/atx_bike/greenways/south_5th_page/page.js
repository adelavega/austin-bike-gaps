/* The South 5th page: plan switcher, drive times, build-your-own, and the comparison lists. */
(async function () {
  const $ = (i) => document.getElementById(i), esc = (s) => String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
  const num = (v) => Math.round(v).toLocaleString("en-US"), short = (n) => n.replace(/ (Street|Avenue)$/, "");
  const round = (v) => (v < 1000 ? Math.round(v / 10) * 10 : Math.round(v / 50) * 50);
  const few = (v) => (v < 50 ? "under 50" : num(round(v)));
  const get = async (f) => { const r = await fetch(f); if (!r.ok) throw new Error(f); return r.json(); };

  const PLACES = { 107: "South 5th, Columbus to James", 301: "Bouldin, Columbus to James", 273: "South 3rd, Columbus to James", 479: "South 5th, Brodie to Live Oak", 310: "Bouldin, Johanna to Live Oak", 264: "South 3rd, Johanna to Live Oak", 10: "South 2nd, Johanna to Live Oak", 484: "South 5th, Oltorf to Juanita", 690: "South 5th, Annie to Mary", 480: "South 5th, just south of Live Oak", 166: "South 6th, Fieldcrest to Juanita" };
  // the corner each half closure sits at, by block number
  const HALVES = [["At Christopher", [106, 303]], ["At Mary", [690]], ["At Live Oak", [479, 480, 310]], ["At Juanita", [484]], ["At South Center", [826]]];
  const LINES = [["North line", [107, 301, 273]], ["Live Oak line", [479, 310, 264, 10]], ["Mary and Live Oak", [690, 480]], ["Oltorf line", [484, 166]]];
  const RUNS = [["Barton Springs to Christopher", "north", -4250], ["Christopher to Annie", "south", -1750], ["Annie to Mary", "north", -330], ["Mary to Live Oak", "south", 620], ["Live Oak to Oltorf", "north", 1620], ["Oltorf to Herndon", "south", 2450], ["Herndon to Cumberland", "north", 3080]];
  const PLANS = {
    today: { n: "Today", d: "The route follows South 5th from Barton Springs Road to Cumberland Road, then Ray Wood and Garden Villa to Banister Lane. Nothing on it stops through traffic." },
    three: { n: "Three, all on South 5th", c: "$0.1M", v: "The easiest to accept. Three blocks of the route stay a little over the limit.", d: "Three half closures at two corners, and nothing on any other street. Cars can’t drive in where you see orange. They can still drive out that way, and bikes go both ways." },
    two: { n: "Two, at Live Oak only", c: "$0.1M", v: "South of Oltorf stays at about 3,000.", d: "The two half closures on South 5th at Live Oak, and nothing else." },
    half: { n: "Seven half closures", c: "$0.3M", v: "Meets NACTO’s daily limit on every block and closes no street.", d: "Cars can’t drive in where you see orange. They can still drive out that way, in the direction of the arrow. Bikes go both ways, and every block can be reached from its other end or a side street." },
    half_mary: { n: "Seven, plus an eighth at Mary", c: "$0.3M to $0.4M", v: "Brings all but one block under 1,500. Mary gains more traffic.", d: "The seven half closures, and no driving north into South 5th from Mary." },
    filters: { n: "Nine filters", c: "$0.5M", v: "The calmest streets for the money, but nobody can drive straight through.", d: "At nine spots, bikes and people walking pass straight through and cars turn back. The spots form three lines, so there is no next street over to jump to. Posts at the end of Juanita close a way around through a church parking lot. A half closure at South Center covers the last block." },
    comox: { n: "One-way, Comox style", c: "$0.7M to $1.1M", v: "Nearly as calm as the filters, with no barrier on South 5th. Costs more.", d: "Vancouver’s Comox Street idea. Cars drive South 5th one way, and the direction flips at six corners so it never works as a shortcut. Riders going against the cars get a lane behind a curb. Five filters protect Bouldin, South 3rd and South 2nd, and a half closure at South Center covers the last block." },
    filters_block: { n: "Nine filters, one one-way block", c: "$0.6M", v: "Also calms Annie to Mary. Mary gains more traffic.", d: "The nine filters, with cars northbound only from Annie to Mary and a protected lane for southbound riders." },
    first: { n: "First seven filters", c: "$0.4M", v: "South of Oltorf stays busy.", d: "The North and Live Oak lines only." },
    alone: { n: "Three full filters on South 5th only", c: "$0.2M", v: "Cuts more than three half closures, but nobody can drive past them. Mary gains 1,500 a day.", d: "Filters at three spots from Mary south, and none on the streets beside it." },
    comox_alone: { n: "One-way South 5th only", c: "$0.4M to $0.8M", v: "Moves the problem: Bouldin Avenue takes the cars.", d: "The flipping one-way pattern without filters on the streets beside it." },
    straight: { n: "One-way north, end to end", c: "$0.4M to $0.5M", v: "Still far too many cars.", d: "Cars northbound from Cumberland to Barton Springs, with a protected southbound bike lane. It stays a handy shortcut in one direction." },
    light: { n: "Turn bans at both ends", c: "$0.1M to $0.2M", v: "Too weak, and Gibson Street takes the detour.", d: "No driving into South 5th or Bouldin at Barton Springs, or into South 5th at Oltorf. Bikes exempt." },
    own: { n: "Your own", d: "Tap a street on the map, then add a half closure or a filter, or make the block one-way. The traffic model runs again each time." },
  };
  const YEARS = { 2015: "2015", recent: "2023" };
  const st = { plan: "half", year: "2015", change: false, photo: false, sel: -1, dest: 0 };
  let S, sites, homes, vol = {}, add = {}, eng = null, own = { cut: [], one: [], ban: [], spots: [], enter: [] }, ownRes = {}, corner = new Map();

  const map = window.StreetMap($("map"), { pick: (i) => { st.sel = i; paths = null; show(); if (i >= 0) reveal(); }, zoom: (a, b) => { $("zin").disabled = a; $("zout").disabled = b; } });
  let paths = null;
  try {
    const [a, b] = await Promise.all([get("streets.json"), get("plans.json")]);
    S = a; sites = b[0].plans; homes = b[0].homes; b.slice(1).forEach((r) => { vol[r.case + r.plan] = r.v; add[r.case + r.plan] = r.add; });
  } catch (e) { $("status").textContent = "The map data did not load. Reload the page to try again."; return; }
  map.streets(S); own.enter = sites.half.enter.slice(); sites.own = own;
  // posts where Juanita meets the church parking lot, in page feet
  for (const k of ["filters", "filters_block"]) sites[k].posts = [[838, 2396, 840, 2434]];
  S.forEach((s) => { const e = [s.pts[0], s.pts[s.pts.length - 1]]; for (const p of e) { const k = p.join(); if (!corner.has(k)) corner.set(k, new Set()); if (s.n) corner.get(k).add(s.n); } });
  Promise.all([get("ground.json"), get("photo.json")]).then(([g, p]) => { map.ground(g); map.photos(p); $("status").textContent = ""; }).catch(() => { $("status").textContent = "Buildings and trees did not load. The traffic map still works."; });

  /* ---------- numbers for the plan on screen ---------- */
  const key = () => st.year + st.plan;
  const vNow = () => (st.plan === "own" ? (ownRes[st.year] && ownRes[st.year].v) || vol[st.year + "today"] : vol[key()]);
  const aNow = () => (st.plan === "own" ? (ownRes[st.year] && ownRes[st.year].add) || homes.map(() => 0) : add[key()]);
  const mean = (v, f) => { let a = 0, b = 0; S.forEach((s, i) => { if (f(s)) { a += v[i] * s.m; b += s.m; } }); return a / b; };
  const isFifth = (s) => s.o === 1, isRoute = (s) => !!s.r, isBouldin = (s) => s.o === 2, isFirst = (s) => s.n === "South 1st Street" && !s.g && !s.ow && s.box[1] > -4950 && s.box[3] < 3600;
  const sum = (v, f) => S.reduce((a, s, i) => a + (f(s) ? v[i] * s.m : 0), 0);
  const count = (a, lim) => homes.reduce((n, h, i) => n + (a[i] >= lim ? S[h].u : 0), 0), allHomes = homes.reduce((n, h) => n + S[h].u, 0);
  const tidy = (n) => (n < 100 ? Math.round(n / 5) * 5 : Math.round(n / 10) * 10);
  const pct = (a, b) => { const d = Math.round((b / a - 1) * 100); return d > 0 ? `+${d}%` : d < 0 ? `−${-d}%` : "no change"; };

  const stats = () => {
    const v = vNow(), v0 = vol[st.year + "today"], a = aNow(), t = st.plan === "today", top = Math.max(...S.filter(isRoute).map((s) => v[S.indexOf(s)]));
    const worst = Math.max(0, ...homes.map((h, i) => (S[h].u ? a[i] : 0)));
    $("stats").innerHTML = [
      [t ? num(round(mean(v0, isFifth))) : `${num(round(mean(v0, isFifth)))} <i>to</i> ${num(round(mean(v, isFifth)))}`, `cars a day on South 5th, on average. Busiest block of the route: ${num(round(top))}, ${top > 2000 ? "over" : "within"} NACTO’s limit of 2,000.`],
      [t ? num(round(mean(v0, isBouldin))) : `${num(round(mean(v0, isBouldin)))} <i>to</i> ${num(round(mean(v, isBouldin)))}`, "cars a day on Bouldin Avenue, the next street over."],
      [t ? "0" : pct(sum(v0, (s) => s.k === 1), sum(v, (s) => s.k === 1)), t ? "change in driving on nearby local streets." : "driving on nearby local streets, all added together."],
      [t ? "0" : num(tidy(count(a, 60))), t ? "homes with a longer drive." : `of ${num(Math.round(allHomes / 100) * 100)} homes would add over a minute to an average drive. Longest: ${worst < 90 ? Math.round(worst) + " seconds" : (worst / 60).toFixed(1) + " minutes"}.`],
    ].map(([b, s]) => `<div><b>${b}</b><span>${s}</span></div>`).join("");
  };

  /* ---------- the panel beside the map ---------- */
  const ends = (i) => { const s = S[i], all = new Set(); for (const j of map.block(i)) for (const p of [S[j].pts[0], S[j].pts[S[j].pts.length - 1]]) { const c = [...(corner.get(p.join()) || [])].filter((n) => n !== s.n); if (c.length) all.add(JSON.stringify([p[1] + p[0] * 0.2, c[0]])); } return [...all].map(JSON.parse).sort((a, b) => a[0] - b[0]).map((a) => short(a[1]).replace(/^West |^East /, "")); };
  const title = (i) => { const s = S[i], e = ends(i); if (!s.n) return "Unnamed street"; return short(s.n) + (e.length > 1 && e[0] !== e[e.length - 1] ? `, ${e[0]} to ${e[e.length - 1]}` : e.length ? `, at ${e[0]}` : ""); };
  // where most trips head: name, street that leaves the area, and which of its ends (lowest score wins)
  const DEST = [["Downtown by South 1st", "South 1st Street", (b) => b[1]], ["Zilker by Barton Springs", "Barton Springs Road", (b) => b[0]], ["I-35 by Oltorf", "East Oltorf Street", () => 0], ["Ben White by South 1st", "South 1st Street", (b) => -b[1]]];
  const level = (v, k) => (k === 4 ? "A main street, built to carry this." : v <= 500 ? "Calm: easy for almost anyone on a bike." : v <= 1500 ? "Within NACTO’s limit for sharing: 1,500 with cars at 25 mph." : v <= 2000 ? "Fine to share only if cars keep to 20 mph, by NACTO’s chart." : "Over NACTO’s 2,000 limit: too busy to share comfortably.");

  const engine = async () => { if (eng) return eng; const m = await get("model.json"); eng = window.Roads.make(m); eng.model = m; eng.at = new Map(eng.zone.map((s, i) => [s, i])); return eng; };
  let ends4 = null;
  const drives = async (i) => {
    const e = await engine(); if (!ends4) ends4 = DEST.map(([, n, f]) => e.zone.slice(0, e.gates).map((s, z) => [s, z]).filter(([s, z]) => S[s].n === n && e.open(z)).sort((a, b) => f(S[a[0]].box) - f(S[b[0]].box))[0][1]);
    const own_ = map.block(i).map((j) => e.at.get(j)).filter((z) => z !== undefined); if (!own_.length) return null;
    const c0 = e.closures(sites.today, S), c1 = e.closures(sites[st.plan], S);
    // average the two halves of a filtered block instead of picking the luckier one
    const avg = (a, out, c) => { const r = own_.map((z) => (out ? e.drive(z, a, c) : e.drive(a, z, c))); return r.some((x) => !x) ? null : { s: r.reduce((n, x) => n + x.s, 0) / r.length, all: r }; };
    return ends4.map((g, k) => { const o0 = avg(g, 1, c0), b0 = avg(g, 0, c0), o1 = avg(g, 1, c1), b1 = avg(g, 0, c1); return { n: DEST[k][0], t0: o0 && b0 && o0.s + b0.s, t1: o1 && b1 && o1.s + b1.s, out: o1 && o1.all, back: b1 && b1.all, was: o0 && o0.all }; });
  };
  const min = (s) => (s / 60).toFixed(1);
  // which way cars drive on a half block, given as twice its number, plus one if against the way it is drawn
  const headOf = (e) => { const p = S[e >> 1].pts, all = map.block(e >> 1), g = map.along(S[all[0]].pts, 0.5), a = map.along(p, 0.5), f = e & 1 ? -1 : 1; return Math.abs(g[3]) > Math.abs(g[2]) ? (a[3] * f < 0 ? "north" : "south") : a[2] * f > 0 ? "east" : "west"; };
  // the half block cars would turn into to drive this block in one direction
  const mouth = (bl, d) => { const c = bl.flatMap((j) => [2 * j, 2 * j + 1]).filter((e) => headOf(e) === d), from = (e) => { const p = S[e >> 1].pts; return e & 1 ? p[p.length - 1] : p[0]; }, to = (e) => from(e ^ 1).join(); return c.find((e) => !c.some((o) => o !== e && to(o) === from(e).join())); };

  let token = 0;
  const panel = async () => {
    const p = PLANS[st.plan], el = $("panel"), mine = ++token;
    if (st.sel < 0) {
      const o = sites[st.plan];
      let h = `<h3>${esc(p.n)}</h3><p>${esc(p.d)}</p>`;
      if (st.plan === "own") h += `<div class="row"><button type="button" class="btn" data-start="three">Start from three</button><button type="button" class="btn" data-start="half">Start from seven</button><button type="button" class="btn" data-start="filters">Start from nine filters</button><button type="button" class="btn" data-start="comox">Start from one-way</button><button type="button" class="btn" data-start="today">Clear all</button></div>`;
      const cuts = new Set(o.cut);
      if (cuts.size && st.plan !== "own") h += LINES.map(([n, l]) => [n, l.filter((b) => cuts.has(b))]).filter((l) => l[1].length).map(([n, l]) => `<h4>${n}</h4><ul class="spots">${l.map((b) => `<li><button type="button" data-spot="${b}">${esc(PLACES[b])}</button></li>`).join("")}${n === "Oltorf line" && o.posts ? `<li><button type="button" data-xy="838,2414">Posts at the end of Juanita</button></li>` : ""}</ul>`).join("");
      if (o.enter && o.enter.length && st.plan !== "own") h += HALVES.map(([n, l]) => [n, l.flatMap((b) => o.enter.filter((e) => S[e >> 1].b === b))]).filter((g) => g[1].length).map(([n, l]) => `<h4>${n}</h4><ul class="spots">${l.map((e) => `<li><button type="button" data-half="${e}">${esc(short(S[e >> 1].n))}: no driving in heading ${headOf(e)}</button></li>`).join("")}</ul>`).join("");
      if (st.plan === "comox" || st.plan === "comox_alone") h += `<h4>Which way cars drive</h4><ul class="spots">${RUNS.map(([n, d, y]) => `<li><button type="button" data-y="${y}">${esc(n)}: ${d}</button></li>`).join("")}</ul>`;
      el.innerHTML = h + `<p class="hint">Tap any street for its traffic and drive times. Zoom in to see the design on the real curbs.</p>`; return;
    }
    const i = st.sel, s = S[i], bl = map.block(i), v = vNow(), v0 = vol[st.year + "today"], cut = sites[st.plan].cut.includes(s.b), u = bl.reduce((n, j) => n + S[j].u, 0);
    const now = Math.max(...bl.map((j) => v[j])), was = Math.max(...bl.map((j) => v0[j]));
    let h = `<button type="button" class="close" id="shut" aria-label="Close street details">×</button><h3>${esc(title(i))}</h3>`;
    h += st.plan === "today" ? `<p class="big">${few(was)} <span>cars a day</span></p>` : `<p class="big">${few(was)} <i>to</i> ${few(now)} <span>cars a day</span></p>`;
    h += `<p>${level(now, s.k)}${cut ? " A filter sits on this block, so only its residents and their visitors drive here." : ""}${(sites[st.plan].enter || []).some((e) => bl.includes(e >> 1)) ? ` Cars can’t drive in heading ${(sites[st.plan].enter || []).filter((e) => bl.includes(e >> 1)).map(headOf).join(" or ")}.` : ""}</p>`;
    if (st.plan === "own" && s.k !== 4 && s.n) {
      const can = bl.some((j) => S[j].h), dirs = own.one.filter((e) => bl.includes(e >> 1)), g = map.along(s.pts, 0.5), ns = Math.abs(g[3]) > Math.abs(g[2]), ways = ns ? ["north", "south"] : ["east", "west"], held = own.enter.filter((e) => bl.includes(e >> 1)).map(headOf);
      h += `<h4>Half closure: no driving in</h4><div class="row">${ways.map((d) => `<button type="button" class="btn" data-hold="${d}" aria-pressed="${held.includes(d)}">heading ${d}</button>`).join("")}</div><h4>One-way block, bikes both ways</h4><div class="row">${ways.map((d) => `<button type="button" class="btn" data-edit="${d}" aria-pressed="${dirs.some((e) => headOf(e) === d)}">cars ${d} only</button>`).join("")}</div>`;
      h += can ? `<h4>Full filter</h4><div class="row"><button type="button" class="btn" data-edit="cut" aria-pressed="${cut}">${cut ? "Remove filter" : "Add filter"}</button></div>` : `<p class="hint">Full filters can go on local streets west of South 1st.</p>`;
    }
    h += `<div id="drive"></div>`; el.innerHTML = h; $("shut").onclick = () => { st.sel = -1; paths = null; show(); };
    if (s.g || s.k === 4) return;
    const zi = bl.map((j) => homes.indexOf(j)).filter((z) => z >= 0), a = aNow(), extra = zi.length ? zi.reduce((n, z) => n + a[z] * S[homes[z]].u, 0) / Math.max(1, zi.reduce((n, z) => n + S[homes[z]].u, 0)) : null;
    try {
      const d = await drives(i); if (mine !== token || !d) return;
      $("drive").innerHTML = `<h4>Driving there and back, in minutes</h4><div class="trips">${d.map((r, k) => `<button type="button" data-dest="${k}" aria-pressed="${k === st.dest}"><span>${r.n}</span><b>${r.t0 ? min(r.t0) : "–"}${st.plan === "today" ? "" : ` <i>to</i> ${r.t1 ? min(r.t1) : "blocked"}`}</b></button>`).join("")}</div><p class="hint"><span class="ln out"></span>out <span class="ln back"></span>back.${u && extra !== null && st.plan !== "today" ? ` An average trip from the ${num(u)} ${u === 1 ? "home" : "homes"} here takes ${extra < 3 ? "about the same time" : `${Math.round(extra)} seconds longer`}.` : ""}</p>`;
      const r = d[st.dest], P = (l, c, dash) => (l || []).map((x) => ({ path: map.path(x.path.map((e) => e >> 1)), color: c, dash }));
      paths = [...P(r.back, "#8a5ac2", true), ...P(r.out, "#2b5fd0")]; map.set({ paths });
    } catch (e) { $("drive").innerHTML = `<p class="hint">Drive times did not load.</p>`; }
  };

  /* ---------- comparison and who gets more cars ---------- */
  const compare = () => {
    const peak = (v) => Math.max(...S.map((s, i) => (isRoute(s) ? v[i] : 0))), max = peak(vol[st.year + "today"]) * 1.02, bar = (v) => `<span class="bar"><i style="width:${Math.min(100, (v / max) * 100)}%;background:${map.heat(v)}"></i><u style="left:${(2000 / max) * 100}%"></u></span>`;
    $("compare").innerHTML = ["today", "three", "half", "half_mary", "two", "filters", "comox", "filters_block", "first", "alone", "comox_alone", "straight", "light"].map((k) => { const v = vol[st.year + k], a = mean(v, isFifth), b = peak(v), p = PLANS[k], n = tidy(count(add[st.year + k], 60));
      return `<li><button type="button" data-plan="${k}" aria-pressed="${st.plan === k}"><span class="nm"><b>${esc(p.n)}</b>${p.c ? `<em>${p.c}</em>` : ""}</span><span class="ln2"><span>Average</span>${bar(a)}<b>${num(round(a))}</b></span><span class="ln2"><span>Busiest</span>${bar(b)}<b>${num(round(b))}</b></span>${p.v ? `<span class="vd">${esc(p.v)} ${n ? `${num(n)} homes drive over a minute longer.` : "No home drives over a minute longer."}</span>` : ""}</button></li>`; }).join("");
  };
  const payers = () => {
    const v = vNow(), v0 = vol[st.year + "today"], by = new Map();
    S.forEach((s, i) => { if (!s.n || s.k === 0 || s.g) return; const d = v[i] - v0[i], b = by.get(s.n); if (!b || d > b.d) by.set(s.n, { n: s.n, d, a: v0[i], b: v[i], k: s.k, i }); });
    const list = [...by.values()].filter((r) => r.d > 100 && r.b / Math.max(r.a, 1) > 1.04).sort((a, b) => b.d - a.d);
    const row = (r, max) => `<li><button type="button" data-seg="${r.i}"><span>${esc(short(r.n))}</span><span class="two"><i style="width:${Math.min(100, (r.a / max) * 100)}%"></i><i style="width:${Math.min(100, (r.b / max) * 100)}%"></i></span><b>${num(round(r.a))} <i>to</i> ${num(round(r.b))}</b></button></li>`;
    const group = (h, note, l, max) => (l.length ? `<div><h3>${h}</h3><p>${note}</p><ul>${l.slice(0, 7).map((r) => row(r, max)).join("")}</ul>${l.length > 7 ? `<p class="hint">And ${l.length - 7} more with smaller gains.</p>` : ""}</div>` : "");
    const loc = list.filter((r) => r.k === 1 || r.k === 2), over = loc.filter((r) => r.b > 1000).length;
    $("payers").innerHTML = st.plan === "today" ? "<p>Pick a plan to see which streets gain traffic.</p>" : group("Local streets", over ? `${over} of these ${over === 1 ? "ends" : "end"} above 1,000 on ${over === 1 ? "its" : "their"} busiest block.` : "All of these stay under 1,000.", loc, 3000) + group("Collectors", "The City classes these as streets that gather traffic from the neighborhood.", list.filter((r) => r.k === 3), 7000) + group("Main streets", "Where most of the through trips go.", list.filter((r) => r.k === 4), 40000) || "<p>No street gains more than 100 cars a day.</p>";
    $("payhead").textContent = st.plan === "own" ? "Your plan" : PLANS[st.plan].n; $("payyear").textContent = st.year === "2015" ? "2015 counts" : "2023 estimates";
  };

  const show = () => {
    const v = vNow(), o = sites[st.plan];
    map.set({ v, v0: vol[st.year + "today"], change: st.change && st.plan !== "today", photo: st.photo, plan: o, sel: st.sel, paths: paths || [] });
    document.querySelectorAll("#plans button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.plan === st.plan));
    document.querySelectorAll("#year button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.year === st.year));
    $("change").setAttribute("aria-pressed", st.change); $("photo").setAttribute("aria-pressed", st.photo); $("change").disabled = st.plan === "today"; document.querySelector(".stage").classList.toggle("picked", st.sel >= 0 || st.plan === "own");
    const extra = !["today", "three", "half", "filters", "comox", "own"].includes(st.plan); $("ownbtn").setAttribute("aria-pressed", st.plan === "own"); $("other").hidden = !extra; $("other").textContent = extra ? `On the map: ${PLANS[st.plan].n}` : "";
    $("legend").innerHTML = st.change && st.plan !== "today" ? `<b>Change in cars a day</b>${[["#14708f", "down 500+"], ["#5fa9bf", "down"], ["#9aa09b", "about the same"], ["#e2964a", "up"], ["#c0392f", "up 500+"]].map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join("")}` : `<b>Cars a day</b>${map.HEAT.map(([h, c], i) => `<span><i style="background:${c}"></i>${i === 4 ? "over 2,000" : (i ? map.HEAT[i - 1][0].toLocaleString("en-US") + "–" : "under ") + h.toLocaleString("en-US")}</span>`).join("")}<span><i style="background:#737c7e"></i>main street</span>`;
    if (st.plan !== "today" && o.cut.length) $("legend").innerHTML += `<span><i class="f"></i>filter</span>`;
    if (st.plan !== "today" && o.enter && o.enter.length) $("legend").innerHTML += `<span><svg width="30" height="18" viewBox="0 0 30 18" aria-hidden="true"><path d="M15 4h13v9H15z" fill="#e2551f"/><path d="M8 15L3.5 5h9z" fill="#fff" stroke="#13251f" stroke-width="1.6"/></svg>half closure</span>`;
    stats(); panel(); compare(); payers();
  };

  /* ---------- build your own: the full model, split over a few workers ---------- */
  let pool = null, job = 0, sent = {}, base = {};
  const start = async () => { if (pool) return pool; const e = await engine(), n = Math.max(1, Math.min(4, (navigator.hardwareConcurrency || 2) - 1)), lite = S.map((s) => ({ b: s.b, h: s.h })); pool = Array.from({ length: n }, () => { const w = new Worker("engine.js"); w.postMessage({ model: e.model, streets: lite }); return w; }); return pool; };
  const compute = async (plan, year, id, tick) => {
    const ws = await start(); if (!sent[year]) { const t = await get(`trips-${YEARS[year]}.json`); ws.forEach((w) => w.postMessage({ trips: t, year })); sent[year] = true; }
    const nz = eng.nz, step = Math.ceil(nz / ws.length);
    const parts = await Promise.all(ws.map((w, k) => new Promise((ok, no) => { const f = ({ data: d }) => { if (d.id !== id) return; if (d.tick) tick && tick(d.tick / nz); if (d.done) { w.removeEventListener("message", f); ok(d.done); } }; w.addEventListener("message", f); w.onerror = no; w.postMessage({ id, plan, year, from: k * step, to: Math.min(nz, (k + 1) * step) }); })));
    const x = new Float64Array(eng.n), secs = new Float64Array(nz), wt = new Float64Array(nz); let lost = 0; for (const p of parts) { p.x.forEach((v, i) => (x[i] += v)); p.secs.forEach((v, i) => (secs[i] += v)); p.wt.forEach((v, i) => (wt[i] += v)); lost += p.lost; } return { x, secs, wt, lost };
  };
  const rerun = async () => {
    const id = ++job, year = st.year, plan = JSON.parse(JSON.stringify({ cut: own.cut, one: own.one, ban: [], enter: own.enter })); let done = 0; const bar = $("run"); bar.hidden = false; bar.firstElementChild.style.width = "2%"; $("status").textContent = "Running the traffic model…";
    try {
      const both = base[year] ? 1 : 2, tick = (f) => { if (id === job) { done += f / both; bar.firstElementChild.style.width = Math.min(100, done * 100) + "%"; } };
      if (!base[year]) base[year] = await compute({}, year, "b" + id, tick); if (id !== job) return; const r = await compute(plan, year, "p" + id, tick); if (id !== job) return;
      const v = S.map((_, i) => Math.round(r.x[2 * i] + r.x[2 * i + 1])), b = base[year]; ownRes[year] = { v, add: homes.map((h) => { const z = eng.at.get(h); return r.wt[z] ? r.secs[z] / r.wt[z] - b.secs[z] / b.wt[z] : 0; }) };
      const cut = Math.round(r.lost - b.lost); $("status").textContent = cut > 5 ? `This plan seals off some homes: ${num(cut)} car trips a day have no way through. Take one closure away.` : ""; if (st.plan === "own") { paths = null; show(); }
    } catch (e) { $("status").textContent = "The traffic model could not run in this browser."; }
    if (id === job) bar.hidden = true;
  };

  /* ---------- buttons ---------- */
  const setPlan = (k) => { st.plan = k; paths = null; if (k === "own" && !ownRes[st.year]) rerun(); show(); };
  $("plans").onclick = (e) => { const b = e.target.closest("[data-plan]"); if (b) { st.sel = -1; setPlan(b.dataset.plan); } };
  $("ownbtn").onclick = () => { st.sel = -1; setPlan(st.plan === "own" ? "half" : "own"); };
  $("year").onclick = (e) => { const b = e.target.closest("[data-year]"); if (b) { st.year = b.dataset.year; paths = null; if (st.plan === "own") { ownRes = {}; rerun(); } show(); } };
  $("change").onclick = () => { st.change = !st.change; show(); }; $("photo").onclick = () => { st.photo = !st.photo; show(); };
  $("zin").onclick = () => map.zoom(1.9); $("zout").onclick = () => map.zoom(1 / 1.9); $("whole").onclick = () => map.home();
  // on a phone the details sit under the map, so bring their first lines into view
  const reveal = () => { const y = $("panel").getBoundingClientRect().top - innerHeight * 0.66; if (innerWidth < 960 && y > 0) scrollBy({ top: y, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" }); };
  const toMap = () => { const r = $("map").getBoundingClientRect(); if (r.top < 0 || r.bottom > innerHeight + 200) $("tool").scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" }); };
  $("panel").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
    if (d.half) { const [x, y] = map.atHalf(+d.half); map.go(x, y, 0.3); toMap(); } else if (d.spot) { const [x, y] = map.at(+d.spot); map.go(x, y, 0.34); toMap(); } else if (d.xy) { const [x, y] = d.xy.split(",").map(Number); map.go(x, y, 0.4); toMap(); } else if (d.y) { map.go(+d.y < -4000 ? -150 : +d.y > 2000 ? 150 : 10, +d.y, 0.32); toMap(); }
    else if (d.dest) { st.dest = +d.dest; panel(); }
    else if (d.start) { const o = sites[d.start]; Object.assign(own, { cut: o.cut.slice(), one: o.one.slice(), enter: (o.enter || []).slice() }); rerun(); show(); }
    else if (d.hold) { const e = mouth(map.block(st.sel), d.hold); if (e !== undefined) own.enter = own.enter.includes(e) ? own.enter.filter((x) => x !== e) : [...own.enter, e]; rerun(); show(); }
    else if (d.edit) { const bl = map.block(st.sel), id = S[st.sel].b; if (d.edit === "cut") own.cut = own.cut.includes(id) ? own.cut.filter((c) => c !== id) : [...own.cut, id]; else { const cur = own.one.filter((x) => bl.includes(x >> 1)), had = cur.length && headOf(cur[0]) === d.edit; own.one = own.one.filter((x) => !bl.includes(x >> 1)); if (!had) for (const j of bl) for (const x of [2 * j, 2 * j + 1]) if (headOf(x) === d.edit) own.one.push(x); } rerun(); show(); }
  };
  $("compare").onclick = (e) => { const b = e.target.closest("[data-plan]"); if (b) { st.sel = -1; setPlan(b.dataset.plan); toMap(); } };
  $("payers").onclick = (e) => { const b = e.target.closest("[data-seg]"); if (b) { st.sel = +b.dataset.seg; paths = null; const q = map.along(S[st.sel].pts, 0.5); map.go(q[0], q[1], 2); show(); toMap(); } };
  document.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => { const k = b.dataset.go, id = +b.dataset.spot, hf = b.dataset.half; st.sel = -1; if (st.plan !== k) setPlan(k); st.photo = b.dataset.photo === "1"; show(); if (hf) { const [x, y] = map.atHalf(sites[k].enter[+hf]); map.go(hf === "2" ? x + 4 : x, hf === "2" ? y + 34 : y, 0.3); } else if (id) { const [x, y] = map.at(id); map.go(x, y, st.photo ? 0.36 : 0.26); } else map.go(+b.dataset.x, +b.dataset.y, +b.dataset.k); toMap(); }));
  $("status").textContent = "Loading buildings and trees…"; show();
  window.CarProfile($("profile"), { S, vol, heat: map.heat, corner: (p, own) => { const c = [...(corner.get(p.join()) || [])].filter((n) => n !== own && !(own === "South 5th Street" && n === "Dawson Road")); return c.length ? short(c[0]).replace(/^West |^East /, "") : ""; } }); window.Ways($("ways"), S);
  window.S5 = { st, map, setPlan, show, own, sites, S, ownRes: () => ownRes, vol };
})();
