// Two exercises and a reference in the real viewer page, used as a person would. Prints one JSON line.
//   node viewer/check_compare.cjs PAGE.html A.glb A.json|- B.glb B.json|- [REFERENCE.png] [REFERENCE.webm]
// Every comparison is judged by the pixels on the screen, never by the page's own opinion. Development only (Node and Playwright).
const { chromium } = require("playwright"), path = require("path");
const SIZES = { phone: [390, 844], "phone on its side": [844, 390], computer: [1280, 800] };
(async () => {
  const [page, a, ia, b, ib, image, video] = process.argv.slice(2), out = { errors: [], requests: [], cropped: [] };
  const br = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await (await br.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 })).newPage(); p.on("pageerror", e => out.errors.push(e.message)); p.on("request", r => { if (!/^(file|data|blob):/.test(r.url())) out.requests.push(r.url()); });
  const idle = () => p.waitForFunction("__hgpt.state.A && !__hgpt.busy()", null, { timeout: 60000 });
  await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 15000 });
  await p.setInputFiles("#pick", [a, ia].filter(x => x && x !== "-")); await idle();
  await p.setInputFiles("#pickB", b); await p.waitForFunction("__hgpt.state.B && !__hgpt.busy()", null, { timeout: 60000 });
  if (ib && ib !== "-") { await p.setInputFiles("#pickB", ib); await p.waitForFunction("__hgpt.state.inspB && !__hgpt.busy()", null, { timeout: 60000 }); }
  await p.evaluate(() => {
    const h = __hgpt, s = h.state, gl = h.renderer.gl;
    window.look = (mode, frame, wipe) => { s.mode = mode; s.wipe = wipe === undefined ? 0.5 : wipe; s.floor = false; s.on.clear(); s.heat = "none"; h.setFrame(frame); h.draw(); const w = gl.drawingBufferWidth, t = gl.drawingBufferHeight, q = new Uint8Array(w * t * 4); gl.readPixels(0, 0, w, t, gl.RGBA, gl.UNSIGNED_BYTE, q); return { q, w, t }; };
    window.differs = (x, y, from, to) => { let n = 0, m = 0; for (let r = 0; r < x.t; r++) for (let c = from; c < to; c++) { const k = (r * x.w + c) * 4; m++; if (Math.max(Math.abs(x.q[k] - y.q[k]), Math.abs(x.q[k + 1] - y.q[k + 1]), Math.abs(x.q[k + 2] - y.q[k + 2])) > 2) n++; } return n / m; };
    window.filled = (x, from, to) => { const g = [0.083, 0.091, 0.106].map(v => v * 255); let n = 0, m = 0; for (let r = 0; r < x.t; r++) for (let c = from; c < to; c++) { const k = (r * x.w + c) * 4; m++; if (Math.abs(x.q[k] - g[0]) + Math.abs(x.q[k + 1] - g[1]) + Math.abs(x.q[k + 2] - g[2]) > 9) n++; } return n / m; };
    window.border = (x, from, to) => { const g = [0.083, 0.091, 0.106].map(v => v * 255); let n = 0; const on = (r, c) => { const k = (r * x.w + c) * 4; if (Math.abs(x.q[k] - g[0]) + Math.abs(x.q[k + 1] - g[1]) + Math.abs(x.q[k + 2] - g[2]) > 9) n++; }; for (let r = 0; r < x.t; r++) { on(r, from); on(r, to - 1); } for (let c = from; c < to; c++) { on(0, c); on(x.t - 1, c); } return n; };
  });
  out.same_moment = await p.evaluate(() => { const h = __hgpt, s = h.state; h.setFrame(s.A.last * 0.4); return Math.abs(s.A.frame / s.A.fps - s.B.frame / s.B.fps); });
  out.modes = await p.evaluate(() => {
    const h = __hgpt, s = h.state, f = Math.round(s.A.last * 0.25), r = {}; s.free = false; s.area = "body"; s.angle = "front34R"; s.mode = "side"; h.refresh(true); s.mode = "wipe"; h.refresh(true); s.free = true;                 // one camera for all four pictures
    const A = look("a", f), B = look("b", f), W = look("wipe", f, 0.37), G = look("ghost", f), w = A.w, x = Math.round(w * 0.37);
    r.first_against_second = differs(A, B, 0, w); r.wipe_left_is_first = differs(W, A, 0, x); r.wipe_right_is_second = differs(W, B, x, w); r.ghost_against_first = differs(G, A, 0, w); r.ghost_against_second = differs(G, B, 0, w);
    s.free = false; s.mode = "side"; h.refresh(true); const S = look("side", f), m = S.w >> 1; r.side_left_filled = filled(S, 0, m); r.side_right_filled = filled(S, m, S.w); r.tags = [document.getElementById("tagA").textContent, document.getElementById("tagB").textContent];
    s.mode = "a"; const one = look("a", f); r.back_to_first = filled(one, 0, one.w); return r;
  });
  for (const [name, [width, height]] of Object.entries(SIZES)) {               // side by side and wipe must fit both exercises, at every angle, over the whole movement
    await p.setViewportSize({ width, height }); await p.waitForTimeout(60);
    out.cropped.push(...(await p.evaluate(name => { const h = __hgpt, s = h.state, bad = [], fs = s.A.distinct().list.filter((_, i) => i % 3 === 0); s.free = false; s.area = "body";
      for (const mode of ["side", "wipe"]) for (const a of Object.keys(h.ANGLES)) { s.angle = a; s.mode = mode; h.refresh(true); let most = 0; for (const f of fs) { const x = look(mode, f), m = x.w >> 1; most = Math.max(most, mode === "side" ? border(x, 0, m) + border(x, m, x.w) : border(x, 0, x.w)); } if (most) bad.push({ screen: name, mode, angle: a, pixels: most }); } return bad; }, name)));
  }
  await p.setViewportSize({ width: 1280, height: 800 });
  out.apart = await p.evaluate(() => {                                          // the colour of the difference against a plain recount, or the reason why there is none
    const h = __hgpt, s = h.state; s.mode = "a"; s.heat = "apart"; h.setFrame(Math.round(s.A.last * 0.25)); const n = s.now, r = { shown: n && n.scale ? n.worst : null, text: (n && n.text) || "", legend: document.getElementById("legend").textContent };
    if (r.shown !== null) { const d = n.mesh, e = s.B.meshes.find(m => m.name === d.name), at = {}; for (let v = 0; v < e.count; v++) at[e.vid[v]] = [e.P[3 * v], e.P[3 * v + 1], e.P[3 * v + 2]]; let w = 0; for (let v = 0; v < d.count; v++) { const q = at[d.vid[v]]; if (q) w = Math.max(w, Math.hypot(d.P[3 * v] - q[0], d.P[3 * v + 1] - q[1], d.P[3 * v + 2] - q[2])); } r.recount = w * 1000; }
    s.heat = "none"; h.refresh(); return r;
  });
  if (image) {
    await p.setInputFiles("#pickRef", image); await p.waitForFunction("document.getElementById('refImage').naturalWidth > 0", null, { timeout: 10000 });
    out.picture = {}; for (const m of ["side", "over", "off"]) { await p.evaluate(m => { __hgpt.tab("compare"); document.querySelector(`[data-ref="${m}"]`).click(); }, m); await p.waitForTimeout(80); out.picture[m] = await p.evaluate(() => { const r = document.getElementById("ref").getBoundingClientRect(), c = document.getElementById("gl").getBoundingClientRect(), i = document.getElementById("refImage"); return { shown: getComputedStyle(document.getElementById("ref")).display !== "none" && r.width > 0, opacity: +getComputedStyle(document.getElementById("ref")).opacity, over_the_model: r.left < c.right - 2 && r.right > c.left + 2, whole: i.getBoundingClientRect().right <= innerWidth + 1 && i.getBoundingClientRect().bottom <= innerHeight + 1 }; }); }
  }
  if (video) {
    await p.evaluate(() => document.querySelector('[data-ref="side"]').click()); await p.setInputFiles("#pickRef", video); await p.waitForFunction("document.getElementById('refVideo').duration > 0", null, { timeout: 10000 });
    const step = async (f, start, rate) => { await p.evaluate(([f, a, r]) => { document.getElementById("refStart").value = a; document.getElementById("refRate").value = r; __hgpt.state.playing = false; __hgpt.setFrame(f); }, [f, start, rate]); await p.waitForTimeout(250); return p.evaluate(([f, a, r]) => { const v = document.getElementById("refVideo"), A = __hgpt.state.A; return { wanted: Math.min(a + Math.min(f, A.last) / A.fps * r, v.duration - 0.01), shown: v.currentTime, paused: v.paused, late: v.readyState }; }, [f, start, rate]); };
    const last = await p.evaluate("__hgpt.state.A.last"), at = k => Math.round(last * k);
    out.video = [await step(0, 0, 1), await step(at(0.5), 0, 1), await step(at(0.5), 0.5, 1), await step(at(0.8), 0.2, 0.5), await step(last, 0, 1)];
    await p.evaluate(() => { document.getElementById("refStart").value = 0; document.getElementById("refRate").value = 1; __hgpt.setFrame(0); document.getElementById("play").click(); }); let worst = 0; for (let i = 0; i < 8; i++) { await p.waitForTimeout(150); worst = Math.max(worst, await p.evaluate(() => { const v = document.getElementById("refVideo"), s = __hgpt.state, d = v.duration, x = Math.abs(v.currentTime - s.frame / s.A.fps); return Math.min(x, Math.abs(d - x)); })); } out.video_while_playing = worst; await p.evaluate(() => { if (__hgpt.state.playing) document.getElementById("play").click(); });
  }
  console.log(JSON.stringify(out)); await br.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
