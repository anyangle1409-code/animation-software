// Opens the real viewer page in a headless browser and tries what a person would do with it. Prints one JSON line.
//   node viewer/check_page.cjs PAGE.html FILE.glb [INSPECTION.json] [camera distance factor, for the test of the test]
// Development only (Node and Playwright); the viewer itself needs neither.
const { chromium } = require("playwright"), path = require("path");
const SIZES = { phone: [390, 844], "phone on its side": [844, 390], computer: [1280, 800] };
(async () => {
  const [page, glb, insp, factor] = process.argv.slice(2), out = { requests: [], errors: [], cropped: [], drawn: 0, seen: [], layers: {}, findings: null };
  const b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await (await b.newContext({ deviceScaleFactor: 1 })).newPage(); p.on("pageerror", e => out.errors.push(e.message)); p.on("request", r => { if (!/^(file|data|blob):/.test(r.url())) out.requests.push(r.url()); });
  await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 15000 });
  await p.setInputFiles("#pick", [glb, insp].filter(x => x && x !== "-")); await p.waitForFunction("__hgpt.state.A && !__hgpt.busy()", null, { timeout: 60000 });
  for (const [name, [width, height]] of Object.entries(SIZES)) {              // is every angle free of cropping, over the whole exercise?
    await p.setViewportSize({ width, height }); await p.waitForTimeout(60);
    const r = await p.evaluate(factor => {
      const h = __hgpt, s = h.state, gl = h.renderer.gl, bad = [], seen = []; s.floor = false; s.area = "body"; s.on.clear(); s.heat = "none"; const { list } = s.A.distinct(); let n = 0;
      const edge = () => { const w = gl.drawingBufferWidth, t = gl.drawingBufferHeight, bg = s.bg || [0.083, 0.091, 0.106]; let c = 0; for (const [x, y, a, b] of [[0, 0, w, 2], [0, t - 2, w, 2], [0, 0, 2, t], [w - 2, 0, 2, t]]) { const q = new Uint8Array(a * b * 4); gl.readPixels(x, y, a, b, gl.RGBA, gl.UNSIGNED_BYTE, q); for (let i = 0; i < q.length; i += 4) if (Math.abs(q[i] - bg[0] * 255) + Math.abs(q[i + 1] - bg[1] * 255) + Math.abs(q[i + 2] - bg[2] * 255) > 24) c++; } return c; };
      const filled = () => { const w = gl.drawingBufferWidth, t = gl.drawingBufferHeight, q = new Uint8Array(w * t * 4), bg = s.bg || [0.083, 0.091, 0.106]; gl.readPixels(0, 0, w, t, gl.RGBA, gl.UNSIGNED_BYTE, q); let y0 = t, y1 = 0, x0 = w, x1 = 0; for (let y = 0; y < t; y++) for (let x = 0; x < w; x++) { const i = (y * w + x) * 4; if (Math.abs(q[i] - bg[0] * 255) + Math.abs(q[i + 1] - bg[1] * 255) + Math.abs(q[i + 2] - bg[2] * 255) > 24) { if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; } } return Math.max((y1 - y0) / t, (x1 - x0) / w); };
      for (const a of Object.keys(h.ANGLES)) { let most = 0, at = 0, size = 0; for (const f of list) { s.angle = a; s.free = false; h.setFrame(f); h.draw(factor); const c = edge(); n++; if (c > most) { most = c; at = f; } if (f === list[0] || f === list[list.length >> 1]) size = Math.max(size, filled()); } if (most) bad.push({ angle: a, frame: at, pixels: most }); seen.push(+size.toFixed(3)); }
      return { bad, n, seen };
    }, +(factor || 1));
    out.cropped.push(...r.bad.map(q => ({ screen: name, ...q }))); out.drawn += r.n; out.seen.push(Math.min(...r.seen));
  }
  out.layers = await p.evaluate(() => {                                       // every layer, colouring and comparison once
    const h = __hgpt, s = h.state, r = {}, f = s.A.last >> 1; s.floor = true;
    for (const k of ["rig", "skeleton", "landmarks", "axes", "ribs", "muscles", "contacts", "normals"]) { s.on.clear(); s.on.add(k); h.setFrame(f); h.draw(); const o = h.H.overlays(s.A, s.inspA, s.on); r[k] = o.lines.length / 10 + o.points.length / 8; } s.on.clear();
    for (const k of ["stretch", "squeeze", "shapes", "regions"]) { s.heat = k; h.refresh(); h.draw(); r["colour " + k] = !!s.now; } s.heat = "none";
    for (const a of Object.keys(h.AREAS)) { s.area = a; s.free = false; h.refresh(true); h.draw(); } s.area = "body"; for (const t of ["look", "layers", "compare", "checks", "files"]) h.tab(t); return r;
  });
  if (insp && insp !== "-") {                                                  // does every finding open with its place inside the picture?
    await p.setViewportSize({ width: 390, height: 844 }); await p.waitForTimeout(60);
    out.findings = await p.evaluate(() => {
      const h = __hgpt, s = h.state, bad = []; let n = 0; s.on.clear(); s.mode = "a";
      for (const r of s.inspA.checks) { h.showRow(r); const m = s.highlight ? s.highlight() : []; if (!m.length) continue; n++;
        const q = h.parts()[0], V = h.H.viewProjection(s.cam, h.FOV, q.w / q.h), at = (p, k) => V[k] * p[0] + V[4 + k] * p[1] + V[8 + k] * p[2] + V[12 + k];
        const c = [0, 1, 2].map(k => m.reduce((t, p) => t + p[k], 0) / m.length), w = at(c, 3), x = at(c, 0) / w, y = at(c, 1) / w, e = s.area === "body" ? 0.97 : 0.9; if (!(w > 0 && Math.abs(x) < e && Math.abs(y) < e)) bad.push({ id: r.id, side: r.side, frame: r.frame, x: +x.toFixed(2), y: +y.toFixed(2) }); }
      return { tried: n, outside: bad, layers_left_on: [...s.on].filter(k => !s.lent.includes(k)) };
    });
  }
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
