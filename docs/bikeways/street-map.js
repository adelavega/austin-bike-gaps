/* The street map on every bikeway report: cars a day on each block, the route, closures, cushions and lanes drawn to scale, labels, and touch control.
   Pages may add aerial photos, one-way blocks, posts and drawn drives (South 5th does). */
(function () {
  const LIGHT = { bg: "#f7f6f0", t: "#dbe6cd", p: "#e6e5df", d: "#e6e5df", r: "#cfd4d8", s: "#ffffff", b: "#e0d5c5", m: "#dbe6cd", w: "#b5d6ea", ink: "#11161b", halo: "#ffffff", big: "#737c86", num: "#6d5c45", pill: "#ffffff", route: "#0072b2" };
  const DARK = { bg: "#11161d", t: "#1a2721", p: "#1e252e", d: "#1e252e", r: "#313b47", s: "#262f3a", b: "#37332f", m: "#1a2721", w: "#1d3a50", ink: "#eef2f6", halo: "#0d1117", big: "#8b96a3", num: "#b7a88f", pill: "#0d1117", route: "#56b4e9" };
  // green: fine to share. amber: fine only at 20 mph. orange: too many cars. The same three colors as the charts and cards
  const HEAT = [[1500, "#009e73"], [2000, "#e69f00"], [1e9, "#c2410c"]];
  const heat = (v) => HEAT.find((h) => v <= h[0])[1];
  const shift = (d) => (d < -500 ? "#0072b2" : d < -100 ? "#56b4e9" : d <= 100 ? "#9aa3ad" : d <= 500 ? "#e69f00" : "#c2410c");
  const ORANGE = "#e2551f", LANE = "#009e73", FONT = "'IBM Plex Sans', sans-serif";
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const num = (v) => Math.round(v).toLocaleString("en-US");

  window.StreetMap = function (canvas, on) {
    const ctx = canvas.getContext("2d"), back = document.createElement("canvas"), bctx = back.getContext("2d");
    let W = 0, H = 0, dpr = 1, wide = false, C = LIGHT, home = null, raf = 0, idle = 0, frame = 0, baked = null;
    const V = { x: 200, y: -700, k: 10 }; // centre in feet, and feet for each pixel
    let S = [], tiles = [], photoList = [], photos = new Map(), lab = [], frame0 = { box: [-1000, -5000, 1000, 5000], turn: 0 }, marks = [], have = [];
    let band = { shared: new Path2D(), own: new Path2D() };
    const none = { cut: [], enter: [], hump: [], one: [], posts: [] };
    let view = { v: null, v0: null, change: false, photo: false, plan: none, build: [], sel: -1, paths: [] };
    const calm = () => matchMedia("(prefers-reduced-motion:reduce)").matches;

    // map feet to screen pixels and back. On wide screens the street runs left to right, north on the left.
    const toS = (x, y) => (wide ? [(y - V.y) / V.k + W / 2, -(x - V.x) / V.k + H / 2] : [(x - V.x) / V.k + W / 2, (y - V.y) / V.k + H / 2]);
    const toM = (a, b) => (wide ? [V.x - (b - H / 2) * V.k, V.y + (a - W / 2) * V.k] : [V.x + (a - W / 2) * V.k, V.y + (b - H / 2) * V.k]);
    const setT = (c, q, v = V, w = W, h = H) => { const f = q / v.k; wide ? c.setTransform(0, -f, f, 0, (w / 2) * q - v.y * f, (h / 2) * q + v.x * f) : c.setTransform(f, 0, 0, f, (w / 2) * q - v.x * f, (h / 2) * q - v.y * f); };
    const seen = (v = V, w = W, h = H) => { const a = ((wide ? h : w) / 2) * v.k, b = ((wide ? w : h) / 2) * v.k; return [v.x - a, v.y - b, v.x + a, v.y + b]; };

    const decode = (p) => { const o = []; let x = 0, y = 0; for (let i = 0; i < p.length; i += 2) { x += p[i]; y += p[i + 1]; o.push([x, y]); } return o; };
    const along = (q, f) => { let L = 0; for (let i = 1; i < q.length; i++) L += Math.hypot(q[i][0] - q[i - 1][0], q[i][1] - q[i - 1][1]); let d = f * L; for (let i = 1; i < q.length; i++) { const s = Math.hypot(q[i][0] - q[i - 1][0], q[i][1] - q[i - 1][1]); if (d <= s || i === q.length - 1) { const e = s ? d / s : 0; return [q[i - 1][0] + (q[i][0] - q[i - 1][0]) * e, q[i - 1][1] + (q[i][1] - q[i - 1][1]) * e, (q[i][0] - q[i - 1][0]) / (s || 1), (q[i][1] - q[i - 1][1]) / (s || 1)]; } d -= s; } return [...q[0], 0, 1]; };

    /* ---------- ground ---------- */
    const TILE = 800, SIZE = 1024;
    const pathOf = (t, k) => { t.P = t.P || {}; if (t.P[k]) return t.P[k]; const P = new Path2D(); for (const r of t[k]) { let x = r[0], y = r[1]; P.moveTo(x, y); for (let i = 2; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; P.lineTo(x, y); } P.closePath(); } return (t.P[k] = P); };
    const bake = () => {
      const g = 1.25, w = Math.round(W * g), h = Math.round(H * g), v = { ...V };
      if (back.width !== w * dpr || back.height !== h * dpr) { back.width = w * dpr; back.height = h * dpr; }
      bctx.setTransform(1, 0, 0, 1, 0, 0); bctx.fillStyle = C.bg; bctx.fillRect(0, 0, back.width, back.height);
      setT(bctx, dpr, v, w, h);
      const [a, b, c, d] = seen(v, w, h), vis = tiles.filter((t) => (t.x + 1) * TILE > a && t.x * TILE < c && (t.y + 1) * TILE > b && t.y * TILE < d);
      if (view.photo && v.k < 14) {
        for (const [x, y] of photoList) {
          if ((x + 1) * SIZE < a || x * SIZE > c || (y + 1) * SIZE < b || y * SIZE > d) continue;
          const key = x + "_" + y; let im = photos.get(key);
          if (!im) { im = new Image(); im.onload = () => { im.ok = true; dirty(); }; im.src = `${frame0.photo}${key}.jpg`; photos.set(key, im); }
          if (im.ok) bctx.drawImage(im, x * SIZE, y * SIZE, SIZE + 0.6, SIZE + 0.6);
        }
      } else for (const k of ["t", "p", "d", "m", "r", "s", "w", "b"]) { bctx.fillStyle = C[k]; for (const t of vis) if (t[k]) bctx.fill(pathOf(t, k)); }
      if (v.k < 0.75) { // house numbers
        bctx.setTransform(dpr, 0, 0, dpr, 0, 0); bctx.font = `500 13px ${FONT}`; bctx.textAlign = "center"; bctx.textBaseline = "middle";
        for (const t of vis) for (const [x, y, n] of t.n || []) { const q = wide ? [(y - v.y) / v.k + w / 2, -(x - v.x) / v.k + h / 2] : [(x - v.x) / v.k + w / 2, (y - v.y) / v.k + h / 2]; if (view.photo) { bctx.lineWidth = 3; bctx.strokeStyle = "#0009"; bctx.strokeText(n, ...q); bctx.fillStyle = "#fff"; } else bctx.fillStyle = C.num; bctx.fillText(n, ...q); }
      }
      baked = { v, w, h };
    };

    /* ---------- things drawn to scale on the real curbs ---------- */
    const curb = (b) => { const i = S.findIndex((s) => s.b === b && s.c); return i < 0 ? null : S[i].c; };
    const across = (c, f) => [c[0] + (c[2] - c[0]) * f, c[1] + (c[3] - c[1]) * f];
    const poly = (pts, fill) => { ctx.beginPath(); pts.forEach((p, i) => (i ? ctx.lineTo(...p) : ctx.moveTo(...p))); ctx.closePath(); ctx.fillStyle = fill; ctx.fill(); };
    const strip = (c, f0, f1, fill) => { let run = []; const flush = () => { if (run.length > 1) poly([...run.map((r) => across(r, f0)), ...run.map((r) => across(r, f1)).reverse()], fill); run = []; }; for (const r of c) r[4] ? flush() : run.push(r); flush(); };
    const mark = (x, y, dx, dy, kind, color, z = 1) => { // chevrons and arrows painted on the street, pointing along dx, dy
      ctx.save(); ctx.translate(x, y); ctx.rotate(Math.atan2(dy, dx)); ctx.scale(z, z); ctx.strokeStyle = ctx.fillStyle = color; ctx.lineWidth = 0.7; ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.beginPath();
      if (kind === "bike") { for (const o of [-1.6, 0.6]) { ctx.moveTo(o - 1.2, -1.7); ctx.lineTo(o + 0.7, 0); ctx.lineTo(o - 1.2, 1.7); } ctx.stroke(); }
      else { ctx.moveTo(-5, 0); ctx.lineTo(3, 0); ctx.stroke(); ctx.beginPath(); ctx.moveTo(6, 0); ctx.lineTo(2, -1.9); ctx.lineTo(2, 1.9); ctx.fill(); }
      ctx.restore();
    };
    // A two-way protected lane along one curb, or a path just behind it. The side is only an example.
    const lane = (b, path) => {
      const c = curb(b); if (!c) return; const ok = c.filter((q) => !q[4]); if (ok.length < 2) return;
      const w = ok.reduce((n, q) => n + Math.hypot(q[2] - q[0], q[3] - q[1]), 0) / ok.length, wide = w < 32 ? 8 : 10, gap = w < 32 ? 1 : 3;
      const f0 = path ? 1 + 4 / w : 1 - wide / w, f1 = path ? 1 + 14 / w : 0.995, m = (f0 + f1) / 2;
      if (!path) strip(c, 1 - (wide + gap) / w, f0, "#eef0ea"); strip(c, f0, f1, LANE);
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 0.4; ctx.setLineDash([4, 6]); ctx.beginPath(); c.forEach((q, i) => { const n = c[i + 1]; if (n && !q[4] && !n[4]) { ctx.moveTo(...across(q, m)); ctx.lineTo(...across(n, m)); } }); ctx.stroke(); ctx.setLineDash([]);
      for (let i = 3; i < c.length - 2; i += 6) { if (c[i][4]) continue; for (const [f, d] of [[(m + f1) / 2, -1], [(m + f0) / 2, 1]]) { const o = across(c[i], f), n = across(c[i + 1], f); mark(...o, (n[0] - o[0]) * d, (n[1] - o[1]) * d, "bike", "#fff", 0.9); } }
    };
    const oneWay = (b, up) => { // up: cars drive toward the top of the page (north)
      // a one-way block: a lane behind a curb for riders going against the cars
      const c = curb(b); if (!c) return;
      const f = (v) => (up ? v : 1 - v), W0 = 31, a = 8 / W0, z = 11 / W0, p = 23 / W0;
      strip(c, f(0.01), f(a), LANE); strip(c, f(a), f(z), "#eef0ea"); strip(c, f(a + 0.03), f(z - 0.03), "#b9c0b8"); strip(c, f(p), f(0.99), view.photo ? "#8f9794" : "#aab0b0");
      ctx.strokeStyle = "#fff"; ctx.lineWidth = 0.45; ctx.beginPath();
      c.forEach((r, i) => { if (r[4]) return; const q = c[i + 1]; if (q && !q[4]) { ctx.moveTo(...across(r, f(p))); ctx.lineTo(...across(q, f(p))); } if (i % 1.5 < 1 && i % 3 === 0) { ctx.moveTo(...across(r, f(p))); ctx.lineTo(...across(r, f(0.99))); } }); ctx.stroke();
      for (let i = 3; i < c.length - 2; i += 6) { if (c[i][4]) continue; const q = c[Math.min(i + 1, c.length - 1)], o = across(c[i], f(a / 2)), n = across(q, f(a / 2)), dx = n[0] - o[0], dy = n[1] - o[1], s = up ? 1 : -1; mark(...o, dx * s, dy * s, "bike", "#fff", 1.1); mark(...across(c[i], f((z + p) / 2)), -dx * s, -dy * s, i % 12 === 3 ? "car" : "bike", "#fff", 1.1); }
    };
    // Speed cushions: raised pads with gaps for fire trucks and bikes. Spots are evenly spaced examples.
    const pads = (b) => {
      const s = S.find((q) => q.b === b), c = curb(b); if (!s) return []; const L = S.reduce((n, q) => n + (q.b === b ? q.m * 3.28 : 0), 0), had = S.reduce((n, q) => n + (q.b === b ? q.q || 0 : 0), 0), n = Math.max(Math.round(L / 300 - had), 0), out = [];
      for (let j = 0; j < n; j++) { const f = (j + 0.5) / n; if (c) { const i = clamp(f * (c.length - 1), 0, c.length - 1.001), k = Math.floor(i), e = i - k; out.push(c[k].map((v, z) => v + (c[k + 1][z] - v) * e)); } else { const all = S.filter((q) => q.b === b), q = all.length > 1 ? along(all[f < 0.5 ? 0 : 1].pts, (f * 2) % 1) : along(all[0].pts, f); out.push([q[0] + q[3] * 13, q[1] - q[2] * 13, q[0] - q[3] * 13, q[1] + q[2] * 13]); } }
      return out;
    };
    const cushion = (q) => {
      const w = Math.hypot(q[2] - q[0], q[3] - q[1]), n = Math.max(2, Math.round((w - 4) / 8)), z = (w - 4) / n; ctx.save(); ctx.translate((q[0] + q[2]) / 2, (q[1] + q[3]) / 2); ctx.rotate(Math.atan2(q[3] - q[1], q[2] - q[0]));
      for (let j = 0; j < n; j++) { const x = -w / 2 + 2 + j * z + (z - 6) / 2; ctx.fillStyle = "#4b5250"; ctx.beginPath(); ctx.roundRect(x, -3.5, 6, 7, 0.8); ctx.fill(); ctx.fillStyle = "#fff"; for (const d of [-1, 1]) { ctx.beginPath(); ctx.moveTo(x + 1.2, 3.1 * d); ctx.lineTo(x + 4.8, 3.1 * d); ctx.lineTo(x + 3, 0.7 * d); ctx.fill(); } }
      ctx.restore();
    };
    // Full diverters sit mid-block, or where the page says (clear of driveways).
    const filterAt = (b) => {
      const c = curb(b), t = (frame0.at || {})[b] || 0.5; if (!c) return null;
      const i = clamp(t * (c.length - 1), 0, c.length - 1.001), j = Math.floor(i), e = i - j, q = c[j].map((v, n) => v + (c[j + 1][n] - v) * e);
      return q;
    };
    const filter = (b) => {
      const q = filterAt(b); if (!q) return false;
      const w = Math.hypot(q[2] - q[0], q[3] - q[1]), ang = Math.atan2(q[3] - q[1], q[2] - q[0]);
      ctx.save(); ctx.translate((q[0] + q[2]) / 2, (q[1] + q[3]) / 2); ctx.rotate(ang);
      const R = (x, y, a, d, fill, r = 0) => { ctx.fillStyle = fill; ctx.beginPath(); ctx.roundRect(x, y, a, d, r); ctx.fill(); }, h = w / 2, gap = 6, bed = 3;
      R(-h, -9, gap, 18, LANE); R(h - gap, -9, gap, 18, LANE);
      R(-h + gap + bed, -6, w - 2 * gap - 2 * bed, 12, "#e9e4d4"); ctx.strokeStyle = ORANGE; ctx.lineWidth = 0.7; ctx.save(); ctx.beginPath(); ctx.rect(-h + gap + bed, -6, w - 2 * gap - 2 * bed, 12); ctx.clip(); ctx.beginPath(); for (let x = -h - 12; x < h + 12; x += 3.4) { ctx.moveTo(x, 6); ctx.lineTo(x + 12, -6); } ctx.stroke(); ctx.restore();
      for (const x of [-h + gap, h - gap - bed]) { R(x, -8, bed, 16, "#7c5a3c", 0.6); for (let y = -6; y <= 6; y += 4) { ctx.fillStyle = "#3f8f4f"; ctx.beginPath(); ctx.arc(x + bed / 2, y, 1.35, 0, 7); ctx.fill(); } }
      for (const x of [-2.6, 2.6]) { ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(x, 0, 0.95, 0, 7); ctx.fill(); ctx.fillStyle = ORANGE; ctx.beginPath(); ctx.arc(x, 0, 0.65, 0, 7); ctx.fill(); }
      mark(-h + gap / 2, 0, 0, 1, "bike", "#fff"); mark(h - gap / 2, 0, 0, -1, "bike", "#fff"); ctx.restore(); return true;
    };

    // A half closure: where it sits, and which way cars may not drive in. e is a half block and direction.
    // Gives the west and east curb there, and up: true if the closed direction is north (up the page).
    const halfAt = (e, far) => {
      const s = S[e >> 1], p = e & 1 ? s.pts[s.pts.length - 1] : s.pts[0], c = curb(s.b), d = far ? clamp(5 * V.k, 34, 75) : 34;
      if (c) { const to = (q) => Math.hypot((q[0] + q[2]) / 2 - p[0], (q[1] + q[3]) / 2 - p[1]), up = to(c[c.length - 1]) < to(c[0]), i = clamp(d / 15, 0, c.length - 1.001), k = up ? c.length - 1 - i : i, j = Math.min(Math.floor(k), c.length - 2), f = k - j; return { q: c[j].map((v, n) => v + (c[j + 1][n] - v) * f), up }; }
      const g = along(e & 1 ? s.pts.slice().reverse() : s.pts, clamp(d / (s.m * 3.28), 0, 1)), n = [-g[3] * 14, g[2] * 14]; return { q: [g[0] - n[0], g[1] - n[1], g[0] + n[0], g[1] + n[1]], up: true };
    };
    // To scale: a bike gap at the curb, then a planted island across the side cars would have entered on. The other side stays open.
    const half = (e) => {
      const { q, up } = halfAt(e), w = Math.hypot(q[2] - q[0], q[3] - q[1]), ang = Math.atan2(q[3] - q[1], q[2] - q[0]) + (up ? 0 : Math.PI);
      ctx.save(); ctx.translate((q[0] + q[2]) / 2, (q[1] + q[3]) / 2); ctx.rotate(ang); // now the closed lane is on the right and its cars would drive up
      const R = (x, y, a, d, fill, r = 0) => { ctx.fillStyle = fill; ctx.beginPath(); ctx.roundRect(x, y, a, d, r); ctx.fill(); }, h = w / 2, gap = 5.5, isle = h - gap - 0.5;
      R(h - gap, -13, gap, 26, LANE); mark(h - gap / 2, 0, 0, -1, "bike", "#fff");
      R(0.5, -11, isle, 22, "#7c5a3c", 2); for (let y = -8; y <= 8; y += 4) for (let x = 2.6; x < isle - 0.8; x += 3) { ctx.fillStyle = "#3f8f4f"; ctx.beginPath(); ctx.arc(x, y, 1.4, 0, 7); ctx.fill(); }
      ctx.strokeStyle = ORANGE; ctx.lineWidth = 1; ctx.beginPath(); ctx.roundRect(0.5, -11, isle, 22, 2); ctx.stroke();
      ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(0.5 + isle / 2, 15.5, 3.9, 0, 7); ctx.fill(); ctx.fillStyle = "#c0392f"; ctx.beginPath(); ctx.arc(0.5 + isle / 2, 15.5, 3.4, 0, 7); ctx.fill(); ctx.fillStyle = "#fff"; ctx.fillRect(0.5 + isle / 2 - 2.2, 14.8, 4.4, 1.4);
      mark(-h / 2, -6, 0, 1, "car", "#fff", 1.2); mark(-h / 2, 9, 0, 1, "bike", "#fff"); ctx.restore();
    };

    /* ---------- one frame ---------- */
    const widthOf = (s, v) => { const big = s.k === 4, base = big ? 5 : 1.4 + 8.5 * Math.sqrt(Math.min(v, 6500) / 6500), grow = home ? clamp(Math.pow(home.k / V.k, 0.4), 0.8, 4) : 1; return Math.min(base * grow, Math.max(3, (big ? 50 : 25) / V.k)); };
    const draw = () => {
      raf = 0; if (!W) return;
      ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.fillStyle = C.bg; ctx.fillRect(0, 0, canvas.width, canvas.height);
      if (baked) { const f = baked.v.k / V.k, [x, y] = toS(baked.v.x, baked.v.y); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.drawImage(back, x - (baked.w * f) / 2, y - (baked.h * f) / 2, baked.w * f, baked.h * f); }
      const [a, b, c, d] = seen(), pad = 200, vis = S.map((s, i) => i).filter((i) => { const q = S[i].box; return q[2] > a - pad && q[0] < c + pad && q[3] > b - pad && q[1] < d + pad; });
      const near = V.k < 0.8, fade = clamp((V.k - 0.45) / 0.5, 0, 1), { v, v0 } = view;
      setT(ctx, dpr); ctx.lineCap = "round"; ctx.lineJoin = "round";
      if (v && fade > 0) {
        const order = vis.slice().sort((i, j) => (S[j].k === 4) - (S[i].k === 4) || v[i] - v[j]);
        ctx.strokeStyle = view.photo ? "#ffffff" : C.route; ctx.lineWidth = Math.min(24, 15 + 90 / V.k) * V.k; ctx.globalAlpha = fade * 0.3; ctx.stroke(band.shared); ctx.globalAlpha = fade * 0.95; ctx.stroke(band.own);
        for (const pass of [0, 1]) for (const i of order) {
          const s = S[i], w = widthOf(s, view.change ? Math.abs(v[i] - v0[i]) * 2.5 : v[i]); ctx.globalAlpha = fade * (s.far && s.k !== 4 ? 0.35 : pass ? 0.96 : 0.85); ctx.lineWidth = (w + (pass ? 0 : 2.4)) * V.k;
          ctx.strokeStyle = pass ? (view.change ? shift(v[i] - v0[i]) : s.k === 4 ? C.big : heat(v[i])) : view.photo ? "#101614" : C.halo; ctx.stroke(s.path);
        }
        ctx.globalAlpha = 1;
      }
      if (near) for (const [b, kind] of view.build) lane(b, kind === "path");
      if (near) for (const e of view.plan.one || []) { const s = S[e >> 1]; if (s.c && s.h !== 2) oneWay(s.b, s.up === !(e & 1)); }
      for (const p of view.paths) { ctx.strokeStyle = view.photo ? "#fff" : C.halo; ctx.lineWidth = 7 * V.k; ctx.stroke(p.path); ctx.strokeStyle = p.color; ctx.lineWidth = 3.6 * V.k; ctx.setLineDash(p.dash ? [6 * V.k, 6 * V.k] : []); ctx.stroke(p.path); ctx.setLineDash([]); }
      if (V.k < 9) for (const b of view.plan.hump || []) for (const q of pads(b)) { if (near) { cushion(q); continue; } const m = [(q[0] + q[2]) / 2, (q[1] + q[3]) / 2], n = Math.hypot(q[2] - q[0], q[3] - q[1]), h = clamp(11 * V.k, 0, 1e4) / n / 2, x = q[2] - q[0], y = q[3] - q[1]; ctx.beginPath(); ctx.moveTo(m[0] - x * h, m[1] - y * h); ctx.lineTo(m[0] + x * h, m[1] + y * h); ctx.strokeStyle = "#13251f"; ctx.lineWidth = 6 * V.k; ctx.stroke(); ctx.strokeStyle = "#fff"; ctx.lineWidth = 3 * V.k; ctx.stroke(); }
      if (view.sel >= 0) for (const i of block(view.sel)) { ctx.strokeStyle = C.ink; ctx.lineWidth = Math.max(3 * V.k, near ? 1 : 0); ctx.globalAlpha = near ? 0.35 : 1; if (near) ctx.lineWidth = 4 * V.k; else { ctx.lineWidth = (widthOf(S[i], v ? v[i] : 0) + 7) * V.k; ctx.stroke(S[i].path); ctx.strokeStyle = view.change ? shift(v[i] - v0[i]) : S[i].k === 4 ? C.big : heat(v[i]); ctx.lineWidth = (widthOf(S[i], v ? v[i] : 0) + 1) * V.k; } ctx.stroke(S[i].path); ctx.globalAlpha = 1; }
      const used = [[W - 60, 0, W, 156], [0, 0, 72, 68], [0, H - 44, 120, H]], fits = (x, y, w, h) => { const q = [x - w / 2, y - h / 2, x + w / 2, y + h / 2]; if (q[0] < 2 || q[1] < 2 || q[2] > W - 2 || q[3] > H - 2 || used.some((o) => q[0] < o[2] && q[2] > o[0] && q[1] < o[3] && q[3] > o[1])) return false; used.push(q); return true; };
      if (near) { view.plan.cut.forEach((k) => filter(k)); (view.plan.enter || []).forEach((e) => half(e)); }
      for (const [x0, y0, x1, y1] of view.plan.posts || []) { // a row of posts across the end of a street
        const n = near ? 6 : 3, r = near ? 1.6 : 3.2 * V.k; for (let j = 0; j < n; j++) { const f = (j + 0.5) / n, x = x0 + (x1 - x0) * f, y = near ? y0 + (y1 - y0) * f : (y0 + y1) / 2 + (j - 1) * 7.5 * V.k; ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(x, y, r * 1.5, 0, 7); ctx.fill(); ctx.fillStyle = ORANGE; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); }
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.textAlign = "center"; ctx.textBaseline = "middle";
      // closures as orange bars, when too far out to draw them to scale
      if (!near) {
        for (const e of view.plan.one || []) { const s = S[e >> 1], len = (s.m * 3.28) / V.k; if (len < 9 || s.box[2] < a || s.box[0] > c || s.box[3] < b || s.box[1] > d) continue; const n = Math.max(1, Math.floor(len / 34)); for (let j = 0; j < n; j++) { const q = along(s.pts, (j + 0.5) / n), p = toS(q[0], q[1]), g = e & 1 ? -1 : 1, t = toS(q[0] + q[2] * g, q[1] + q[3] * g); ctx.save(); ctx.translate(...p); ctx.rotate(Math.atan2(t[1] - p[1], t[0] - p[0])); ctx.strokeStyle = "#13251f"; ctx.fillStyle = "#fff"; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(7, 0); ctx.lineTo(-4, -5); ctx.lineTo(-1.5, 0); ctx.lineTo(-4, 5); ctx.closePath(); ctx.stroke(); ctx.fill(); ctx.restore(); } }
        view.plan.cut.forEach((k, n) => { const q = filterAt(k) || mid(k); if (!q) return; const p = toS((q[0] + q[2]) / 2, (q[1] + q[3]) / 2), e = toS(q[2], q[3]), g = Math.atan2(e[1] - p[1], e[0] - p[0]), L = clamp(34 / V.k, 9, 30), h = clamp(12 / V.k, 3, 8); if (p[0] < -20 || p[0] > W + 20 || p[1] < -20 || p[1] > H + 20) return; ctx.save(); ctx.translate(...p); ctx.rotate(g); ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.roundRect(-L - 2, -h - 2, 2 * L + 4, 2 * h + 4, 4); ctx.fill(); ctx.fillStyle = ORANGE; ctx.beginPath(); ctx.roundRect(-L, -h, 2 * L, 2 * h, 3); ctx.fill(); ctx.restore(); used.push([p[0] - L, p[1] - 9, p[0] + L, p[1] + 9]); });
        for (const e of view.plan.enter || []) { // orange across the closed side, an arrow for the way cars can still go
          const { q, up } = halfAt(e, true), p = toS((q[0] + q[2]) / 2, (q[1] + q[3]) / 2), t = toS(q[2], q[3]), g = Math.atan2(t[1] - p[1], t[0] - p[0]) + (up ? 0 : Math.PI), L = clamp(38 / V.k, 13, 34), h = clamp(12 / V.k, 3.4, 8); if (p[0] < -20 || p[0] > W + 20 || p[1] < -20 || p[1] > H + 20) continue;
          ctx.save(); ctx.translate(...p); ctx.rotate(g); ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.roundRect(-3, -h - 2, L + 5, 2 * h + 4, 4); ctx.fill(); ctx.fillStyle = ORANGE; ctx.beginPath(); ctx.roundRect(-1, -h, L + 1, 2 * h, 3); ctx.fill();
          const a = h * 1.7; ctx.beginPath(); ctx.moveTo(-L * 0.62, a); ctx.lineTo(-L * 0.62 - a, -a * 0.55); ctx.lineTo(-L * 0.62 + a, -a * 0.55); ctx.closePath(); ctx.strokeStyle = "#13251f"; ctx.lineWidth = 2.4; ctx.stroke(); ctx.fillStyle = "#fff"; ctx.fill(); ctx.restore(); used.push([p[0] - L, p[1] - L, p[0] + L, p[1] + L]);
        }
      }
      // pedestrian beacons (PHBs) that stand on the route today: an amber sign with its name, always on. Like the real thing, two red lamps over a yellow one
      for (const [x, y, , kind, name] of have) { if (kind !== "beacon") continue; const p = toS(x, y); if (p[0] < -14 || p[1] < -14 || p[0] > W + 14 || p[1] > H + 14) continue;
        ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.roundRect(p[0] - 11, p[1] - 11, 22, 22, 6); ctx.fill(); ctx.fillStyle = "#13251f"; ctx.beginPath(); ctx.roundRect(p[0] - 9, p[1] - 9, 18, 18, 4.5); ctx.fill();
        for (const [i, j, c] of [[-3.8, -3, "#ff5a4f"], [3.8, -3, "#ff5a4f"], [0, 4, "#ffc933"]]) { ctx.fillStyle = c; ctx.beginPath(); ctx.arc(p[0] + i, p[1] + j, 2.9, 0, 7); ctx.fill(); }
        const top = "PHB here today", under = name; ctx.font = `700 13px ${FONT}`; const a1 = ctx.measureText(top).width; ctx.font = `500 13px ${FONT}`; const w = Math.max(a1, ctx.measureText(under).width) + 16;
        // the first side with room: clear of the zoom buttons, the north arrow, the scale bar and the other signs
        const shut = [[W - 64, 0, W, 158], [0, 0, 66, 66], [0, H - 50, 120, H], ...have.map((h) => toS(h[0], h[1])).map((q) => [q[0] - 11, q[1] - 11, q[0] + 11, q[1] + 11])], open = ([x, y]) => x >= 4 && y >= 4 && x + w <= W - 4 && y + 40 <= H - 4 && !shut.some((r) => x < r[2] && x + w > r[0] && y < r[3] && y + 40 > r[1]);
        const mid = clamp(p[0] - w / 2, 6, W - w - 6), sides = [[p[0] + 15, p[1] - 20], [p[0] - 15 - w, p[1] - 20], [mid, p[1] - 56], [mid, p[1] + 16], [p[0] + 15, p[1] - 46], [p[0] + 15, p[1] + 6], [p[0] - 15 - w, p[1] - 46], [p[0] - 15 - w, p[1] + 6], ...[24, 60, 100, 150].flatMap((d) => [[6, p[1] - 40 - d], [6, p[1] + d], [W - w - 6, p[1] - 40 - d], [W - w - 6, p[1] + d]])], spot = sides.find(open); if (!spot) { used.push([p[0] - 12, p[1] - 12, p[0] + 12, p[1] + 12]); continue; }
        const [x0, y0] = spot, ex = clamp(p[0], x0, x0 + w), ey = clamp(p[1], y0, y0 + 40), gap = Math.hypot(ex - p[0], ey - p[1]);
        if (gap > 18) for (const [c, lw] of [["#fff", 5], ["#13251f", 2.5]]) { const g = 11 / gap; ctx.strokeStyle = c; ctx.lineWidth = lw; ctx.beginPath(); ctx.moveTo(p[0] + (ex - p[0]) * g, p[1] + (ey - p[1]) * g); ctx.lineTo(ex, ey); ctx.stroke(); }
        ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.roundRect(x0 - 2, y0 - 2, w + 4, 44, 8); ctx.fill(); ctx.fillStyle = "#13251f"; ctx.beginPath(); ctx.roundRect(x0, y0, w, 40, 6); ctx.fill(); const was = ctx.textAlign; ctx.textAlign = "left"; ctx.fillStyle = "#ffc933"; ctx.font = `700 13px ${FONT}`; ctx.fillText(top, x0 + 8, y0 + 12); ctx.fillStyle = "#fff"; ctx.font = `500 13px ${FONT}`; ctx.fillText(under, x0 + 8, y0 + 29); ctx.textAlign = was;
        used.push([p[0] - 12, p[1] - 12, p[0] + 12, p[1] + 12], [x0 - 2, y0 - 2, x0 + w + 2, y0 + 42]); }
      // signals that stand on the route today: a small dark box with three lamps
      for (const [x, y, , kind] of have) { if (kind === "beacon") continue; const p = toS(x, y); if (p[0] < -12 || p[1] < -12 || p[0] > W + 12 || p[1] > H + 12) continue; ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.roundRect(p[0] - 5.5, p[1] - 9.5, 11, 19, 4); ctx.fill(); ctx.fillStyle = "#13251f"; ctx.beginPath(); ctx.roundRect(p[0] - 4, p[1] - 8, 8, 16, 3); ctx.fill(); ctx.fillStyle = "#fff"; for (const j of [-4.6, 0, 4.6]) { ctx.beginPath(); ctx.arc(p[0], p[1] + j, 1.5, 0, 7); ctx.fill(); } used.push([p[0] - 7, p[1] - 11, p[0] + 7, p[1] + 11]); }
      // new crossings and signals
      for (const [x, y, n] of view.fresh ? marks : []) { const p = toS(x, y); if (p[0] < -12 || p[1] < -12 || p[0] > W + 12 || p[1] > H + 12) continue; ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(...p, 8.5, 0, 7); ctx.fill(); ctx.fillStyle = "#0072b2"; ctx.beginPath(); ctx.arc(...p, 6.5, 0, 7); ctx.fill(); ctx.fillStyle = "#fff"; ctx.fillRect(p[0] - 3.5, p[1] - 1, 7, 2); ctx.fillRect(p[0] - 1, p[1] - 3.5, 2, 7); used.push([p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9]); }
      // street names, then cars a day on each block where there is room
      const halo = (t, x, y) => { ctx.lineWidth = 4; ctx.lineJoin = "round"; ctx.strokeStyle = view.photo ? "#101614cc" : C.halo; ctx.strokeText(t, x, y); ctx.fillStyle = view.photo ? "#fff" : C.ink; ctx.fillText(t, x, y); };
      for (const L of lab) {
        const main = L.k === 0 && L.on > 1700; if (V.k > (L.k === 4 || main ? 40 : L.len > 1500 ? 12 : L.len > 700 ? 7 : 4)) continue;
        ctx.font = `${L.k === 0 || L.k === 4 ? 700 : 500} ${L.k === 0 ? 15 : 13}px ${FONT}`; const w = ctx.measureText(L.n).width + 8;
        const spots = []; for (const i of L.i) { const s = S[i], q = along(s.pts, 0.5); if (main && s.k !== 0) continue; if (q[0] < a || q[0] > c || q[1] < b || q[1] > d) continue; const m = Math.hypot(q[0] - V.x, q[1] - V.y) - s.m * (main ? 20 : 2); spots.push([m, q]); }
        spots.sort((m, n) => m[0] - n[0]); for (const [, q] of spots.slice(0, main ? 60 : 1)) { const p = toS(q[0], q[1]), t = toS(q[0] + q[2], q[1] + q[3]); let g = Math.atan2(t[1] - p[1], t[0] - p[0]); if (g > Math.PI / 2 + 0.01) g -= Math.PI; if (g <= -Math.PI / 2 + 0.01) g += Math.PI;
        const off = near ? 24 / V.k + 10 : 15, x = p[0] + Math.sin(g) * off * 1, y = p[1] - Math.cos(g) * off, cw = Math.abs(w * Math.cos(g)) + Math.abs(18 * Math.sin(g)), ch = Math.abs(w * Math.sin(g)) + Math.abs(18 * Math.cos(g));
        if (!fits(x, y, cw, ch)) continue; ctx.save(); ctx.translate(x, y); ctx.rotate(g); halo(L.n, 0, 0); ctx.restore(); break; }
      }
      if (v && V.k < 6.5) {
        ctx.font = `700 13px ${FONT}`;
        const doneB = new Set(), cut = new Set(view.plan.cut);
        for (const i of vis.slice().sort((i, j) => S[i].k - S[j].k || v[j] - v[i])) {
          const s = S[i]; if (s.g || !s.n || s.far || (s.k > 1 && V.k > 3 && s.k !== 4) || (s.k && s.k !== 4 && V.k > 5)) continue; if (doneB.has(s.b)) continue;
          let q; if (s.h && !cut.has(s.b)) { doneB.add(s.b); q = along(s.h === 1 ? s.pts : s.pts, s.h === 1 ? 0.8 : 0.2); } else q = along(s.pts, 0.5);
          const dv = v[i] - v0[i], txt = view.change ? (dv >= 5 ? "+" : dv <= -5 ? "−" : "") + num(Math.round(Math.abs(dv) / 10) * 10) : v[i] < 50 ? "under 50" : num(v[i] < 1000 ? Math.round(v[i] / 10) * 10 : Math.round(v[i] / 50) * 50), p = toS(q[0], q[1]), w = ctx.measureText(txt).width + 14; if (!fits(p[0], p[1], w, 21)) continue;
          ctx.fillStyle = view.change ? shift(dv) : s.k === 4 ? C.big : heat(v[i]); ctx.beginPath(); ctx.roundRect(p[0] - w / 2, p[1] - 10.5, w, 21, 10.5); ctx.fill(); ctx.fillStyle = C.pill; ctx.beginPath(); ctx.roundRect(p[0] - w / 2 + 2, p[1] - 8.5, w - 4, 17, 8.5); ctx.fill(); ctx.fillStyle = C.ink; ctx.fillText(txt, p[0], p[1] + 1);
        }
      }
      // north arrow and scale bar
      ctx.save(); ctx.translate(40, 40); const nd = wide ? Math.PI : -Math.PI / 2, tilt = (frame0.turn * Math.PI) / 180; ctx.fillStyle = C.halo; ctx.beginPath(); ctx.arc(0, 0, 18, 0, 7); ctx.fill(); ctx.rotate(nd - tilt); ctx.fillStyle = C.ink; ctx.beginPath(); ctx.moveTo(14, 0); ctx.lineTo(-7, -6); ctx.lineTo(-3, 0); ctx.lineTo(-7, 6); ctx.fill(); ctx.restore(); ctx.font = `700 13px ${FONT}`; halo("N", 40 + Math.cos(nd - tilt) * 27, 41 + Math.sin(nd - tilt) * 27);
      const ft = [20, 50, 100, 200, 500, 1000, 2000].find((f) => f / V.k > 46) || 2000, L = ft / V.k; ctx.strokeStyle = C.halo; ctx.lineWidth = 6; ctx.beginPath(); ctx.moveTo(14, H - 16); ctx.lineTo(14 + L, H - 16); ctx.stroke(); ctx.strokeStyle = C.ink; ctx.lineWidth = 2.5; ctx.stroke(); ctx.textAlign = "left"; halo(num(ft) + " ft", 14, H - 30);
    };
    const paint = () => { if (!raf) raf = requestAnimationFrame(draw); };
    const dirty = () => { clearTimeout(idle); idle = setTimeout(() => { bake(); paint(); }, 60); };
    const moved = () => { canvas.classList.toggle("z", V.k < home.k * 0.97); paint(); clearTimeout(idle); idle = setTimeout(() => { bake(); paint(); }, 140); on.zoom && on.zoom(V.k <= 0.0601, V.k >= home.k * 1.59); };

    /* ---------- moving around ---------- */
    const inside = (v) => { v.k = clamp(v.k, 0.06, home.k * 1.6); const b = frame0.box; v.x = clamp(v.x, b[0] - 3500, b[2] + 3500); v.y = clamp(v.y, b[1] - 2500, b[3] + 2500); return v; };
    const go = (x, y, k) => { cancelAnimationFrame(frame); const b = inside({ x, y, k }), a = { ...V }; if (calm()) { Object.assign(V, b); return moved(); } const t0 = performance.now(), step = (t) => { const q = clamp((t - t0) / 420, 0, 1), e = q < 0.5 ? 2 * q * q : 1 - 2 * (1 - q) ** 2, kk = a.k * (b.k / a.k) ** e, f = Math.abs(a.k - b.k) < 1e-6 ? e : (a.k - kk) / (a.k - b.k); Object.assign(V, q < 1 ? { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f, k: kk } : b); moved(); if (q < 1) frame = requestAnimationFrame(step); }; frame = requestAnimationFrame(step); };
    const zoomAt = (px, py, f) => { const [x, y] = toM(px, py), k = clamp(V.k / f, 0.06, home.k * 1.6), r = k / V.k; return { x: x + (V.x - x) * r, y: y + (V.y - y) * r, k }; };
    const size = () => {
      const r = canvas.getBoundingClientRect(); if (!r.width) return; const was = home && Math.abs(V.k - home.k) < home.k * 0.02;
      W = r.width; H = r.height; dpr = Math.min(3, devicePixelRatio || 1); wide = W > H * 1.15; canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      const b = frame0.box, len = (b[3] - b[1]) * 1.09, across = (b[2] - b[0]) * 1.12 + 500; home = { x: (b[0] + b[2]) / 2, y: (b[1] + b[3]) / 2, k: wide ? Math.max(len / W, across / H) : Math.max(across / W, len / H) }; if (!baked || was) Object.assign(V, home); inside(V); bake(); moved();
    };
    const block = (i) => (i < 0 ? [] : S.map((s, j) => j).filter((j) => S[j].b === S[i].b));
    const mid = (b) => { const s = S.find((q) => q.b === b && q.h === 1); if (!s) return null; const q = along(s.pts, 0.999), n = [-q[3] * 14, q[2] * 14]; return [q[0] - n[0], q[1] - n[1], q[0] + n[0], q[1] + n[1]]; };
    const hit = (px, py) => { const [x, y] = toM(px, py), lim = Math.max(18 * V.k, 14); let best = -1, bd = lim; S.forEach((s, i) => { const q = s.box; if (x < q[0] - lim || x > q[2] + lim || y < q[1] - lim || y > q[3] + lim) return; for (let j = 1; j < s.pts.length; j++) { const [ax, ay] = s.pts[j - 1], [bx, by] = s.pts[j], t = clamp(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2 || 1), 0, 1), e = Math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)) * (s.n ? 1 : 1.6); if (e < bd) { bd = e; best = i; } } }); return best; };
    // One finger scrolls the page at the first view and moves the map once zoomed in. Two fingers always zoom.
    const ptr = new Map(); let from = null, drag = false, tap = null;
    const at = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    canvas.addEventListener("pointerdown", (e) => { if (e.button) return; cancelAnimationFrame(frame); from = at(e); if (!ptr.size) drag = false; ptr.set(e.pointerId, from); if (ptr.size > 1) drag = true; });
    canvas.addEventListener("pointermove", (e) => {
      const a = ptr.get(e.pointerId), q = at(e); if (!a) { if (e.pointerType === "mouse") canvas.style.cursor = hit(...q) >= 0 ? "pointer" : "grab"; return; }
      if (ptr.size === 1) { if (e.pointerType !== "mouse" && !canvas.classList.contains("z")) return; if (!drag && Math.hypot(q[0] - from[0], q[1] - from[1]) < 7) return; if (!drag) { drag = true; canvas.setPointerCapture(e.pointerId); } const o = toM(...a), n = toM(...q); V.x -= n[0] - o[0]; V.y -= n[1] - o[1]; }
      else { const o = [...ptr].find((z) => z[0] !== e.pointerId)[1], d0 = Math.hypot(a[0] - o[0], a[1] - o[1]), d1 = Math.hypot(q[0] - o[0], q[1] - o[1]), m0 = toM((a[0] + o[0]) / 2, (a[1] + o[1]) / 2), m1 = toM((q[0] + o[0]) / 2, (q[1] + o[1]) / 2); V.x -= m1[0] - m0[0]; V.y -= m1[1] - m0[1]; Object.assign(V, zoomAt((q[0] + o[0]) / 2, (q[1] + o[1]) / 2, d0 > 8 ? d1 / d0 : 1)); }
      ptr.set(e.pointerId, q); inside(V); moved();
    });
    for (const n of ["pointerup", "pointercancel"]) addEventListener(n, (e) => ptr.delete(e.pointerId));
    canvas.addEventListener("touchmove", (e) => { if (e.cancelable && (e.touches.length > 1 || canvas.classList.contains("z"))) e.preventDefault(); }, { passive: false });
    canvas.addEventListener("wheel", (e) => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); Object.assign(V, inside(zoomAt(...at(e), Math.exp(-clamp(e.deltaY, -60, 60) * 0.01)))); moved(); }, { passive: false });
    canvas.addEventListener("click", (e) => { if (drag) return; const q = at(e), t = e.timeStamp; if (tap && t - tap[2] < 320 && Math.hypot(q[0] - tap[0], q[1] - tap[1]) < 30) { tap = null; const v = zoomAt(...q, 2.4); return go(v.x, v.y, v.k); } tap = [...q, t]; on.pick(hit(...q)); });
    canvas.addEventListener("keydown", (e) => { const d = 80 * V.k, m = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, -d], ArrowDown: [0, d] }[e.key]; if (m) { const o = toM(W / 2 + m[0] / V.k, H / 2 + m[1] / V.k); go(...o, V.k); } else if (e.key === "+" || e.key === "=") go(V.x, V.y, V.k / 1.8); else if (e.key === "-") go(V.x, V.y, V.k * 1.8); else return; e.preventDefault(); });
    new ResizeObserver(size).observe(canvas);
    const theme = () => { C = document.documentElement.classList.contains("dark") ? DARK : LIGHT; if (W) { bake(); paint(); } };
    theme(); new MutationObserver(theme).observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    document.fonts && document.fonts.ready.then(() => { if (W) { bake(); paint(); } });

    return {
      heat, HEAT,
      streets(list, f) {
        S = list; frame0 = f; marks = f.marks || []; have = f.have || []; photoList = f.photos || []; photos = new Map(); tiles = []; baked = null; home = null; view = { ...view, v: null, v0: null, sel: -1, build: [], photo: false, paths: [], plan: none };
        S.forEach((s) => { s.pts = decode(s.p); s.path = new Path2D(); s.pts.forEach((q, j) => (j ? s.path.lineTo(...q) : s.path.moveTo(...q))); const xs = s.pts.map((q) => q[0]), ys = s.pts.map((q) => q[1]); s.box = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; s.far = s.f; s.base = s.k; s.up = s.pts[s.pts.length - 1][1] < s.pts[0][1]; });
        size();
      },
      // seg: half blocks on the route in order. kind: what bikes get on each ("" is shared with cars).
      route(seg, kind) {
        const names = new Map(); band = { shared: new Path2D(), own: new Path2D() }; S.forEach((s) => (s.k = s.base)); seg.forEach((i, j) => { S[i].k = 0; (kind[j] ? band.own : band.shared).addPath(S[i].path); });
        S.forEach((s, i) => { if (!s.n || s.g) return; const L = names.get(s.n) || { n: s.n.replace(/^South (?!5th)/, "S ").replace(/^North /, "N ").replace(/^West /, "W ").replace(/^East /, "E ").replace(/ (Street|Avenue|Drive|Road|Lane|Boulevard)$/, ""), i: [], len: 0, on: 0, k: 9 }; L.i.push(i); L.len += s.m * 3.28; if (s.k === 0) L.on += s.m * 3.28; L.k = Math.min(L.k, s.k); names.set(s.n, L); });
        lab = [...names.values()].sort((a, b) => (a.k === 0 ? 0 : a.k === 4 ? 1 : 2) - (b.k === 0 ? 0 : b.k === 4 ? 1 : 2) || b.len - a.len); paint();
      },
      ground(t) { tiles = t; dirty(); },
      set(o) { const p = view.photo; Object.assign(view, o); if (view.photo !== p) bake(); paint(); },
      path(list) { const P = new Path2D(); list.forEach((i) => P.addPath(S[i].path)); return P; },
      block, mid, go, home: () => go(home.x, home.y, home.k), zoom: (f) => go(V.x, V.y, V.k / f), at: (b) => { const q = filterAt(b) || mid(b); return [(q[0] + q[2]) / 2, (q[1] + q[3]) / 2]; }, atHalf: (e) => { const { q } = halfAt(e); return [(q[0] + q[2]) / 2, (q[1] + q[3]) / 2]; }, along, now: () => ({ ...V, W, H, wide }), screen: toS,
    };
  };
})();
