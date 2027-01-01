// Plays an exercise in the real viewer page in a real browser and writes down what its graphics memory holds at every moment.
//   node viewer/record.cjs PAGE.html FILE.glb OUT_DIR [moments per frame, default 2]
// FILE.glb may also be a person's file and an exercise's file with a comma between them (docs/SHARED_MODEL.md).
// Needs Node and Playwright (development only; the viewer itself needs neither). Equal geometry is stored once.
const { chromium } = require("playwright"), fs = require("fs"), path = require("path");
(async () => {
  const [page, glb, out, per] = process.argv.slice(2), t0 = Date.now(); fs.mkdirSync(out, { recursive: true });
  const b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await (await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 })).newPage(); const errors = []; p.on("pageerror", e => errors.push(e.message));
  await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 15000 });
  await p.setInputFiles("#pick", glb.split(",")); await p.waitForFunction("__hgpt.state.A && !__hgpt.busy()", null, { timeout: 60000 });
  const info = await p.evaluate(() => {
    const h = __hgpt, A = h.state.A, gl = h.renderer.gl; window.__seen = new Map();
    window.__b64 = a => { const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength); let s = ""; for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768)); return btoa(s); };
    window.__hash = a => { const w = new Uint32Array(a.buffer, a.byteOffset, a.byteLength / 4); let x = 2166136261, y = 84696351; for (let i = 0; i < w.length; i++) { x = Math.imul(x ^ w[i], 16777619); y = Math.imul(y ^ (w[i] + i), 2246822519); } return (x >>> 0) + "_" + (y >>> 0); };
    return { title: A.extras.title || "", frames: A.frames, fps: A.fps, duration: A.duration, nodes: A.nodeNames, renderer: gl.getParameter(gl.VERSION), agent: navigator.userAgent,
      meshes: A.meshes.map(d => ({ name: d.name, count: d.count, numbered: d.numbered, vid: __b64(d.vid), idx: __b64(d.idx) })) };
  });
  const bin = (n, s) => fs.writeFileSync(path.join(out, n), Buffer.from(s, "base64")); info.meshes.forEach((m, k) => { bin(`mesh${k}_vid.bin`, m.vid); bin(`mesh${k}_idx.bin`, m.idx); delete m.vid; delete m.idx; });
  const n = Math.max(1, +(per || 2)), times = []; for (let f = 0; f < info.frames; f++) for (let k = 0; k < n; k++) if (f + k / n <= info.frames - 1) times.push(f + k / n);
  const moments = []; let files = 0;
  for (const f of times) {
    const r = await p.evaluate(f => {
      const parts = __hgpt.shown(f).map((q, k) => { const key = k + ":" + __hash(q.P) + ":" + __hash(q.N), had = __seen.has(key); if (!had) __seen.set(key, __seen.size); return { file: __seen.get(key), data: had ? null : [__b64(q.P), __b64(q.N)] }; });
      return { parts, world: __b64(__hgpt.state.A.world) };
    }, f);
    for (const q of r.parts) if (q.data) { bin(`g${q.file}_P.bin`, q.data[0]); bin(`g${q.file}_N.bin`, q.data[1]); files++; }
    moments.push({ f, parts: r.parts.map(q => q.file), world: r.world });
  }
  fs.writeFileSync(path.join(out, "index.json"), JSON.stringify({ format: "hgpt.viewer_record/1", ...info, errors, moments }));
  console.log(`${times.length} moments, ${files} different surfaces, ${((Date.now() - t0) / 1000).toFixed(0)} s, ${info.renderer}` + (errors.length ? " ERRORS: " + errors.join("; ") : "")); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
