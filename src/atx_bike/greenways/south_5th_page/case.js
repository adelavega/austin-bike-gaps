/* The opening argument: South 5th's traffic block by block against the national limit, and which streets run the whole way. */
(function () {
  const TOP = -4802, END = 7920; // page feet: Barton Springs Road and Banister Lane
  // feet along the route from Barton Springs Road. South 5th ends at Cumberland, and most of the rest is Garden Villa
  const LONG = 14272, SOUTH = 8236, CROSS = [["Barton Springs", 0], ["Christopher", 1755], ["Mary", 4865], ["Live Oak", 5724], ["Oltorf", 6735], ["Cumberland", SOUTH], ["Barton Skyway", 10808], ["South Center", 13211], ["Banister", LONG]];
  const FULL = 6400, LIMIT = 2000, LOW = 1500, NS = "http://www.w3.org/2000/svg";
  const num = (v) => Math.round(v).toLocaleString("en-US"), round = (v) => (v < 1000 ? Math.round(v / 10) * 10 : Math.round(v / 50) * 50);

  /* ---------- cars a day along the route ---------- */
  window.CarProfile = function (box, { S, vol, corner, heat, onPick }) {
    const seen = new Map();
    S.forEach((s, i) => { if (!s.r) return; const [a, b] = s.r, k = seen.get(s.b); if (k) { k.a = Math.min(k.a, a); k.b = Math.max(k.b, b); k.i.push(i); } else seen.set(s.b, { a, b, i: [i] }); });
    const blocks = [...seen.values()].filter((k) => k.b - k.a > 45).sort((p, q) => p.a - q.a);
    // name each block by its cross streets, borrowing the next named one where an alley or lot meets the street
    for (const k of blocks) { const p = k.i.flatMap((i) => [S[i].pts[0], S[i].pts[S[i].pts.length - 1]]).sort((q, r) => q[1] - r[1]), own = S[k.i[0]].n; k.n = own.replace(" Street", ""); k.p = corner(p[0], own); k.q = corner(p[p.length - 1], own); }
    blocks.forEach((k, j) => { for (let i = j - 1; !k.p && i >= 0; i--) k.p = blocks[i].q || blocks[i].p; });
    for (let j = blocks.length - 1; j >= 0; j--) for (let i = j + 1; !blocks[j].q && i < blocks.length; i++) blocks[j].q = blocks[i].q;
    const WITH = { today: "today", three: "with three half closures", half: "with seven half closures" }, title = (k) => (k.p === k.q ? `${k.n}, at ${k.p}` : `${k.n}, ${k.p} to ${k.q}`);
    let plan = "today", sel = -1, W = 0;
    const year = "2015", at = (k, p) => Math.max(...k.i.map((i) => vol[year + p][i]));
    const plot = box.querySelector(".plot"), read = box.querySelector(".read"), svg = document.createElementNS(NS, "svg"); plot.append(svg);
    svg.setAttribute("tabindex", "0"); svg.setAttribute("role", "img");
    const el = (n, a, t) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (t !== undefined) e.textContent = t; svg.append(e); return e; };
    const say = () => {
      if (sel < 0) { read.textContent = "Tap a bar for that block."; return; }
      const k = blocks[sel], now = at(k, plan), was = at(k, "today"), over = now - LIMIT;
      read.innerHTML = `<b>${title(k)}:</b> ${plan === "today" ? `${num(round(now))} cars a day` : `${num(round(was))} to ${num(round(now))} cars a day`}${over > 0 ? `, ${(now / LIMIT).toFixed(1)} times NACTO’s limit` : now > LOW ? ", fine to share only if cars go 20 mph" : ", within the limit"}.`;
    };
    const draw = () => {
      W = plot.clientWidth; if (!W) return; svg.replaceChildren();
      const H = W < 600 ? 270 : 300, L = 46, R = 2, T = 24, B = 44, x = (d) => L + (d / LONG) * (W - L - R), h = (v) => (Math.min(v, FULL) / FULL) * (H - T - B), base = H - B;
      svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", W); svg.setAttribute("height", H);
      svg.setAttribute("aria-label", `Cars a day on each block of the route, from Barton Springs Road along South 5th and Garden Villa to Banister Lane, ${WITH[plan]}. Lowest ${num(round(Math.min(...blocks.map((k) => at(k, plan)))))}, highest ${num(round(Math.max(...blocks.map((k) => at(k, plan)))))}. The limit is 2,000. Use the left and right arrow keys to read each block.`);
      for (const v of [4000, 6000]) { el("line", { x1: L, x2: W - R, y1: base - h(v), y2: base - h(v), class: "gr" }); el("text", { x: L - 7, y: base - h(v) + 4.5, class: "tk", "text-anchor": "end" }, num(v)); }
      blocks.forEach((k, j) => {
        const a = x(k.a) + 0.8, w = Math.max(2.5, x(k.b) - x(k.a) - 1.6), v = at(k, plan), t = h(v), r = Math.min(3, w / 2);
        if (plan !== "today") { const g = h(at(k, "today")); el("path", { d: `M${a} ${base - t}V${base - g + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${base - t}`, class: "gh" }); }
        el("path", { d: `M${a} ${base}V${base - t + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${base}Z`, fill: heat(v), class: j === sel ? "on" : "" });
      });
      el("line", { x1: L, x2: W - R, y1: base - h(LIMIT), y2: base - h(LIMIT), class: "lm" }); el("line", { x1: L, x2: W - R, y1: base - h(LOW), y2: base - h(LOW), class: "lm lo" });
      el("text", { x: L - 7, y: base - h(LIMIT) + 1, class: "tk st", "text-anchor": "end" }, "2,000"); el("text", { x: L - 7, y: base - h(LOW) + 8, class: "tk", "text-anchor": "end" }, "1,500");
      el("line", { x1: L, x2: W - R, y1: base, y2: base, class: "bs" });
      const best = blocks.reduce((p, q) => (at(q, plan) > at(p, plan) ? q : p)), bv = at(best, plan); el("text", { x: Math.max(L + 24, Math.min(W - 24, x((best.a + best.b) / 2))), y: base - h(bv) - 8, class: "pk", "text-anchor": "middle" }, num(round(bv)));
      const rows = [[], []], ticks = []; // cross streets, most useful first: a second line where names would touch, or left out
      el("line", { x1: x(SOUTH), x2: x(SOUTH), y1: T, y2: base, class: "gr" }); el("text", { x: x((SOUTH + LONG) / 2), y: base - h(3300), class: "tk", "text-anchor": "middle" }, "Garden Villa");
      if (W > 600) el("text", { x: x(SOUTH) - 8, y: T + 10, class: "tk", "text-anchor": "end" }, "South 5th");
      for (const [n, d] of [0, 8, 2, 5, 4, 3, 1, 7, 6].map((i) => CROSS[i])) {
        const px = x(d), an = d === 0 ? "start" : d === LONG ? "end" : "middle", w = n.length * 7.1, l = an === "start" ? px : an === "end" ? px - w : px - w / 2, free = (r) => l + w <= W + 1 && rows[r].every(([p, q]) => l > q + 8 || l + w < p - 8), row = free(0) && ticks.every((q) => q < l - 3 || q > l + w + 3) ? 0 : 1; if (row && (!free(1) || rows[0].some(([p, q]) => px > p - 3 && px < q + 3))) continue; rows[row].push([l, l + w]); if (row) ticks.push(px);
        el("line", { x1: px, x2: px, y1: base, y2: base + (row ? 22 : 6), class: "bs" }); el("text", { x: px, y: base + 19 + row * 17, class: "tk", "text-anchor": an }, n);
      }
      blocks.forEach((k, j) => { const e = el("rect", { x: x(k.a), y: T - 20, width: x(k.b) - x(k.a), height: base - T + 20, fill: "transparent" }); e.addEventListener("pointerenter", (o) => { if (o.pointerType === "mouse") pick(j); }); e.addEventListener("click", () => { pick(j); onPick && onPick(k.i[0]); }); });
      say();
    };
    const pick = (j) => { if (j === sel) return; sel = j; svg.querySelectorAll("path[fill]").forEach((p, i) => p.classList.toggle("on", i === j)); say(); };
    svg.addEventListener("keydown", (e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (!d) return; e.preventDefault(); pick(Math.max(0, Math.min(blocks.length - 1, sel + d))); });
    box.querySelectorAll("[data-view]").forEach((b) => (b.onclick = () => { plan = b.dataset.view; box.querySelectorAll("[data-view]").forEach((o) => o.setAttribute("aria-pressed", o === b)); draw(); }));
    new ResizeObserver(() => { if (plot.clientWidth !== W) draw(); }).observe(plot);
    box.querySelector("tbody").innerHTML = blocks.map((k) => `<tr><td>${title(k)}</td>${["today", "three", "half"].map((p) => `<td>${num(round(at(k, p)))}</td>`).join("")}</tr>`).join("");
    draw();
  };

  /* ---------- which streets go all the way ---------- */
  const BIG = "big", US = "us", SMALL = "small";
  const WAYS = [
    ["South Lamar", BIG, null, "40,000 to 44,000 cars a day. Mostly painted bike lanes."],
    ["South 6th", SMALL, ["South 6th Street"], "Three separate pieces."],
    ["South 5th route", US, "route", "Up to 5,900 cars a day. No bike lanes."],
    ["Bouldin", SMALL, ["Bouldin Avenue"], "Ends at Live Oak."],
    ["South 4th", SMALL, ["South 4th Street"], "Three short pieces."],
    ["South 3rd", SMALL, ["South 3rd Street"], "In pieces, and misses both ends."],
    ["South 2nd", SMALL, ["South 2nd Street"], "Four separate pieces."],
    ["South 1st", BIG, null, "21,000 to 34,000 cars a day. Almost no bike lanes."],
    ["South Congress", BIG, null, "25,000 to 34,000 cars a day. Bike lanes, some protected."],
  ];
  window.Ways = function (list, S) {
    const pct = (y) => ((Math.max(TOP, Math.min(END, y)) - TOP) / (END - TOP)) * 100;
    list.innerHTML = WAYS.map(([n, kind, names, note]) => {
      let run = [[TOP, END]];
      if (names) { // join blocks into runs; a jog of up to 130 feet across a side street still counts as going through
        run = S.filter((s) => (names === "route" ? s.r : names.includes(s.n))).map((s) => { const y = s.pts.map((p) => p[1]); return [Math.min(...y), Math.max(...y)]; }).sort((a, b) => a[0] - b[0]).reduce((o, r) => { const l = o[o.length - 1]; if (l && r[0] <= l[1] + 130) l[1] = Math.max(l[1], r[1]); else o.push(r.slice()); return o; }, []).filter((r) => r[1] > TOP && r[0] < END && r[1] - r[0] > 100);
      }
      return `<li class="${kind}"><b>${n}</b><span class="tr" aria-hidden="true">${run.map(([a, b]) => `<i style="left:${pct(a).toFixed(2)}%;width:${(pct(b) - pct(a)).toFixed(2)}%"></i>`).join("")}</span><span class="nt">${note}</span></li>`;
    }).join("");
  };
})();
