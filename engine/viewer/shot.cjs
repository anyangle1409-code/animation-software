// One picture of the real viewer page, with the camera and light it used (so that another program can take the same picture).
//   node viewer/shot.cjs PAGE.html FILE.glb SHOTS.json
// SHOTS.json: {"width": 900, "height": 900, "shots": [{"frame": 45, "angle": "front34R", "area": "shoulders", "flat": false, "png": "a.png"}], "scale": 1}; prints the cameras as JSON.
// "plain": [{"name", "colour", "rough"}] shows only these meshes, in one plain colour each. Development only (Node and Playwright); the viewer itself needs neither.
const { chromium } = require("playwright"), fs = require("fs"), path = require("path");
(async () => {
  const [page, glb, plan] = process.argv.slice(2), q = JSON.parse(fs.readFileSync(plan, "utf8")), out = [];
  const b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await (await b.newContext({ viewport: { width: q.width, height: q.height }, deviceScaleFactor: q.scale || 1 })).newPage(); p.on("pageerror", e => { throw e; });
  await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 15000 });
  await p.setInputFiles("#pick", glb); await p.waitForFunction("__hgpt.state.A && !__hgpt.busy()", null, { timeout: 60000 });
  for (const s of q.shots) {
    const r = await p.evaluate(s => {
      const h = __hgpt, S = h.state, c = h.renderer.canvas; S.floor = false; S.on.clear(); S.heat = "none"; S.playing = false; S.free = false; S.angle = s.angle; S.area = s.area; S.flat = !!s.flat; if (s.plain) for (const b of S.A.gpu) { const q = s.plain.find(x => x.name === b.d.name); b.hide = !q; if (q) { b.picture = null; b.colour = q.colour; b.rough = q.rough; } } h.setFrame(s.frame); h.draw();
      const P = h.parts()[0], { r, u, f } = h.H.basis(S.cam.yaw, S.cam.pitch), gl = h.renderer.gl, a = new Uint8Array(P.w * P.h * 4); gl.readPixels(P.x, P.y, P.w, P.h, gl.RGBA, gl.UNSIGNED_BYTE, a);
      const k = document.createElement("canvas"); k.width = P.w; k.height = P.h; const t = k.getContext("2d"), d = t.createImageData(P.w, P.h); for (let y = 0; y < P.h; y++) d.data.set(a.subarray((P.h - 1 - y) * P.w * 4, (P.h - y) * P.w * 4), y * P.w * 4); t.putImageData(d, 0, 0);
      return { right: r, up: u, into: f, eye: h.H.eye(S.cam), fovy: h.FOV, width: P.w, height: P.h, background: S.bg || [0.083, 0.091, 0.106], meshes: S.A.gpu.map(b => ({ name: b.d.name, colour: b.colour, rough: b.rough, picture: !!b.picture })), png: k.toDataURL("image/png").split(",")[1] };
    }, s);
    fs.writeFileSync(s.png, Buffer.from(r.png, "base64")); delete r.png; out.push({ ...s, ...r });
  }
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
