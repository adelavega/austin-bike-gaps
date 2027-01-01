/* Car routing for the South 5th page. The same method as the Python model: every trip takes its quickest
   route under ten slightly different ideas of "quickest", and the trip table is fixed to match counts. */
(function (root) {
  const make = (rec) => {
    const m = Object.assign({}, ...rec.filter((r) => !r.noise)), noise = rec.filter((r) => r.noise).map((r) => r.noise);
    const ns = m.t.length, n = 2 * ns, nt = m.E.length, nz = m.src.length / 2;
    // turns sorted by the block they leave
    const order = [...Array(nt).keys()].sort((a, b) => m.E[a] - m.E[b] || m.F[a] - m.F[b]);
    const ptr = new Int32Array(n + 1), to = new Int32Array(nt), from = new Int32Array(nt), delay = new Float64Array(nt), sig = new Uint8Array(nt);
    order.forEach((q, i) => { to[i] = m.F[q]; from[i] = m.E[q]; delay[i] = m.C[q]; sig[i] = m.S[q]; ptr[m.E[q] + 1]++; });
    for (let i = 0; i < n; i++) ptr[i + 1] += ptr[i];
    const p = m.par;
    const costs = (k) => {
      const t = new Float64Array(n), c = new Float64Array(nt), slow = k < 0 ? 1.2 : m.slow[k];
      for (let i = 0; i < n; i++) {
        const s = i >> 1, b = m.t[s] * (k < 0 ? 1 : noise[k][s]);
        t[i] = m.big[s] ? b * slow * (k < 0 ? 1 : p.art) : b * (k < 0 ? 1 : m.rank[s] >= 2 ? p.collector : p.local);
      }
      for (let i = 0; i < nt; i++) c[i] = delay[i] * (0.7 + 0.45 * slow) * (sig[i] && k >= 0 ? p.sig : 1);
      return { t, c };
    };
    const w = Float64Array.from({ length: nz }, (_, i) => (i < m.gates ? 1 : 0.5));
    const src = Int32Array.from(m.src), dst = Int32Array.from(m.dst);
    const dist = new Float64Array(n), pred = new Int32Array(n), ord = new Int32Array(n), done = new Uint8Array(n);
    const hd = new Float64Array(4 * n + 8), hi = new Int32Array(4 * n + 8);
    /** Quickest routes from one place, avoiding blocked turns (ban) and blocked directions (shut). */
    const tree = (z, cost, ban, shut) => {
      const { t, c } = cost;
      dist.fill(1e18); pred.fill(-1); done.fill(0);
      let size = 0, count = 0;
      const push = (d, u) => {
        let i = size++;
        while (i > 0) { const q = (i - 1) >> 1; if (hd[q] <= d) break; hd[i] = hd[q]; hi[i] = hi[q]; i = q; }
        hd[i] = d; hi[i] = u;
      };
      for (let j = 0; j < 2; j++) { const s = src[2 * z + j]; if (s >= 0 && !(shut && shut[s])) { dist[s] = w[z] * t[s]; push(dist[s], s); } }
      while (size > 0) {
        const d = hd[0], u = hi[0], ld = hd[--size], li = hi[size];
        let i = 0;
        for (;;) { let q = 2 * i + 1; if (q >= size) break; if (q + 1 < size && hd[q + 1] < hd[q]) q++; if (ld <= hd[q]) break; hd[i] = hd[q]; hi[i] = hi[q]; i = q; }
        hd[i] = ld; hi[i] = li;
        if (done[u]) continue;
        done[u] = 1; ord[count++] = u;
        for (let k = ptr[u]; k < ptr[u + 1]; k++) {
          if (ban && ban[k]) continue;
          const v = to[k]; if (shut && shut[v]) continue;
          const nd = d + c[k] + t[v];
          if (nd < dist[v] - 1e-9) { dist[v] = nd; pred[v] = u; push(nd, v); }
        }
      }
      return count;
    };
    /** Which half of which block a trip to place q arrives on, and when. */
    const arrive = (q, t, shut) => {
      let best = 1e17, at = -1;
      for (let j = 0; j < 2; j++) { const e = dst[2 * q + j]; if (e >= 0 && !(shut && shut[e])) { const d = dist[e] - (1 - w[q]) * t[e]; if (d < best) { best = d; at = e; } } }
      return [at, best];
    };
    /** cut: blocks with a filter in the middle. one: directions cars may use on one-way blocks. ban: single turns.
        enter: half closures, as the half block and direction no car may turn into. */
    const closures = ({ cut = [], one = [], ban = [], enter = [] }, streets) => {
      const shut = new Uint8Array(n), stop = new Uint8Array(nt), half = {};
      streets.forEach((s, i) => { if (s.h) (half[s.b] = half[s.b] || []).push(i); });
      one.forEach((e) => { shut[e ^ 1] = 1; });
      const cutSet = new Set(cut.filter((b) => half[b]).map((b) => half[b].slice().sort().join()));
      const banned = new Set(ban.map((x) => x.join())), into = new Set(enter);
      for (let k = 0; k < nt; k++) {
        const a = from[k] >> 1, b = to[k] >> 1;
        if (a !== b && cutSet.has([a, b].sort().join())) stop[k] = 1;
        if (banned.has(from[k] + "," + to[k])) stop[k] = 1;
        if (into.has(to[k]) && streets[a].b !== streets[b].b) stop[k] = 1;
      }
      return { shut, stop };
    };
    /** Cars a day in each direction of each block, for the places z0 to z1, plus minutes driven by the clock. */
    const run = (trips, z0, z1, { shut, stop }, tick) => {
      const x = new Float64Array(n), one = new Float64Array(n), nd = m.draws, cost = [...Array(nd).keys()].map(costs), clock = costs(-1);
      const secs = new Float64Array(nz), wt = new Float64Array(nz), at = new Int32Array(nz);
      let lost = 0;
      for (let z = z0; z < z1; z++) {
        const row = trips[z];
        if (row.length) {
          for (let k = 0; k < nd; k++) {
            const { t } = cost[k], count = tree(z, cost[k], stop, shut);
            one.fill(0);
            for (let q = 0; q < row.length; q += 2) { const e = arrive(row[q], t, shut)[0]; at[q >> 1] = e; if (e < 0) lost += row[q + 1] / nd; else one[e] += row[q + 1]; }
            for (let i = count - 1; i >= 0; i--) { const u = ord[i]; if (pred[u] >= 0) one[pred[u]] += one[u]; }
            for (let q = 0; q < row.length; q += 2) if (at[q >> 1] >= 0 && w[row[q]] < 1) one[at[q >> 1]] -= row[q + 1] / 2;
            if (w[z] < 1) for (let j = 0; j < 2; j++) { const s = src[2 * z + j]; if (s >= 0) one[s] /= 2; }
            for (let i = 0; i < n; i++) x[i] += one[i] / nd;
          }
          tree(z, clock, stop, shut);
          for (let q = 0; q < row.length; q += 2) {
            const d = arrive(row[q], clock.t, shut)[1]; if (d > 1e16) continue;
            const v = row[q + 1]; secs[z] += v * d; wt[z] += v; secs[row[q]] += v * d; wt[row[q]] += v;
          }
        }
        if (tick && (z - z0) % 20 === 19) tick(20);
      }
      return { x, secs, wt, lost };
    };
    const clockCost = costs(-1);
    /** The quickest drive between two places by the clock: seconds and the blocks used, first to last. */
    const drive = (a, b, { shut, stop }) => {
      tree(a, clockCost, stop, shut);
      const [e, s] = arrive(b, clockCost.t, shut); if (e < 0) return null;
      const path = []; for (let u = e; u >= 0; u = pred[u]) path.push(u);
      return { s, path: path.reverse() };
    };
    /** Can cars both leave from and arrive at this place? */
    const open = (z) => (src[2 * z] >= 0 || src[2 * z + 1] >= 0) && (dst[2 * z] >= 0 || dst[2 * z + 1] >= 0);
    return { open, n, nz, zone: m.zone, gates: m.gates, closures, run, drive };
  };
  /** Trip rows arrive as gaps between places and hundredths of a car; turn them into place, cars pairs. */
  const unpack = (rows) => rows.map(([gap, v]) => { const o = new Float64Array(2 * gap.length); let j = 0; gap.forEach((g, i) => { j += g; o[2 * i] = j; o[2 * i + 1] = v[i] / 100; }); return o; });
  root.Roads = { make, unpack };
  if (typeof WorkerGlobalScope !== "undefined" && root instanceof WorkerGlobalScope) {
    let e, trips = {}, streets;
    root.onmessage = ({ data: d }) => {
      if (d.model) { e = make(d.model); streets = d.streets; }
      else if (d.trips) trips[d.year] = unpack(d.trips);
      else { const r = e.run(trips[d.year], d.from, d.to, e.closures(d.plan, streets), (k) => root.postMessage({ id: d.id, tick: k })); root.postMessage({ id: d.id, done: r }); }
    };
  }
})(typeof self !== "undefined" ? self : globalThis);
