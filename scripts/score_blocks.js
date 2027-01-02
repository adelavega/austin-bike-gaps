// Ask the From Your Door page what is a calm ride away, for many homes at once.
//
//     node scripts/score_blocks.js homes.json scores.json [miles]      # 3 miles unless given, as on the page
//
// homes.json is [[lon, lat], ...]. scores.json gets one row per home: [nearby, calm today, calm once construction is done], each a
// list of counts in the page's order of places (jobs, groceries, schools, parks, libraries, clinics, frequent bus stops).
//
// This runs the page's own routing code, cut out of docs/front-door.html, so a block's score is what the page shows there.
"use strict";
const fs = require("fs"), os = require("os"), path = require("path"), { Worker, isMainThread, parentPort, workerData } = require("worker_threads");
const PAGE = path.join(__dirname, "..", "docs", "front-door.html"), END = "// ---------------------------------------------------------------- test links";

function router(miles) {
  const html = fs.readFileSync(PAGE, "utf8"), data = {};
  for (const m of html.matchAll(/<script type="[^"]+" id="(d-\w+)">([\s\S]*?)<\/script>/g)) data[m[1]] = { textContent: m[2], remove() {} };
  const code = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(s => s.includes(END));
  if (!code) throw new Error("The routing code in docs/front-door.html has moved: update END in scripts/score_blocks.js");
  const body = code.slice(0, code.indexOf(END)) + `
    setReach(${miles});
    return (lon, lat) => {
      const [x, y] = toXY(lon, lat), s = snap(x, y);
      if (!s.start) return null;
      H.start = s.start; solveDirect(); solveCalm(0); solveCalm(1);
      return [[...totals], [...counts[0]], [...counts[1]]];
    };
  })();`;
  return new Function("document", "performance", "return " + body.trim())({ getElementById: id => data[id] }, performance);
}

if (isMainThread) {
  const [inFile, outFile, miles] = process.argv.slice(2), homes = JSON.parse(fs.readFileSync(inFile)), out = new Array(homes.length);
  const n = Math.min(os.availableParallelism(), homes.length, 8);
  let left = n;
  for (let w = 0; w < n; w++) {
    const k = new Worker(__filename, { workerData: { miles: +miles || 3, homes: homes.filter((h, i) => i % n === w) } });
    k.on("error", e => { throw e; });
    k.on("message", rows => { rows.forEach((r, i) => { out[i * n + w] = r; }); if (!--left) fs.writeFileSync(outFile, JSON.stringify(out)); });
  }
} else {
  const ask = router(workerData.miles);
  parentPort.postMessage(workerData.homes.map(h => ask(h[0], h[1])));
}
