// How heavy is a file for the viewer? Opens it in a headless browser and times reading it and posing one frame, also with the processor slowed down.
//   node viewer/measure_load.cjs PAGE.html FILE.glb
// A slowed desktop browser is NOT an iPhone: the numbers say how much work there is, not that it runs on a certain device.
const { chromium } = require("playwright"), path = require("path"), fs = require("fs");
(async () => {
  const [page, glb] = process.argv.slice(2), out = { file_mb: +(fs.statSync(glb).size / 1e6).toFixed(1), slowed: {} };
  const b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--enable-precise-memory-info", "--js-flags=--expose-gc"] });
  for (const rate of [1, 4, 6]) {
    const c = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 }), p = await c.newPage(), cdp = await c.newCDPSession(p);
    await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 60000 }); await cdp.send("Emulation.setCPUThrottlingRate", { rate });
    const t = Date.now(); await p.setInputFiles("#pick", [glb]); await p.waitForFunction("__hgpt.state.A && !__hgpt.busy()", null, { timeout: 110000 }); const open = Date.now() - t;
    const r = await p.evaluate(() => {
      const A = __hgpt.state.A, ms = []; for (let k = 0; k < 24; k++) { const f = (k * 6.5) % A.last, t = performance.now(); A.evaluate(f); ms.push(performance.now() - t); } ms.sort((a, b) => a - b);
      if (window.gc) gc(); return { pose_ms_median: +ms[12].toFixed(1), pose_ms_most: +ms[23].toFixed(1), heap_mb: +(performance.memory.usedJSHeapSize / 1e6).toFixed(0), vertices: A.meshes.reduce((s, m) => s + m.count, 0), triangles: A.meshes.reduce((s, m) => s + m.idx.length / 3, 0) };
    });
    out.vertices = r.vertices; out.triangles = r.triangles; out.slowed["x" + rate] = { open_ms: open, pose_ms_median: r.pose_ms_median, pose_ms_most: r.pose_ms_most, heap_mb: r.heap_mb }; await c.close();
  }
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
