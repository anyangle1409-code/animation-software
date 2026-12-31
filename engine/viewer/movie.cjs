// A film or single pictures of the real viewer: one exercise, or two side by side with the same camera, light and moment.
//   node viewer/movie.cjs PAGE.html PLAN.json OUT.mp4            film at normal speed (needs ffmpeg)
//   node viewer/movie.cjs PAGE.html PLAN.json OUT_DIR --stills   one PNG per shot and frame
// PLAN.json: {"files": ["a.glb", "b.glb"], "names": ["v0.2", "v0.3"], "title": "...", "note": "DRAFT", "width": 1080, "height": 1100, "fps": 40, "from": 0, "to": 159,
//             "shots": [{"angle": "front34R", "area": "body", "text": "Front, three-quarter", "frames": [0, 20, 45]}], "scale": 1}
// "look": [turn, height] in degrees gives a shot an angle of its own under the name in "angle" (turn 0 = front, negative height = from below).
// "at": [x, y, z, radius] in metres (y up, as in the file) makes a shot a close-up of any place; it needs "look" as well.
// "names" stand under each figure; "zoom" above 1 comes closer; "frames" is only used for stills. Between two frames the viewer interpolates as it does when it plays.
// Development only (Node, Playwright, ffmpeg); the viewer itself needs none of them.
const { chromium } = require("playwright"), fs = require("fs"), path = require("path"), { spawn } = require("child_process");
(async () => {
  const [page, plan, dst] = process.argv.slice(2), q = JSON.parse(fs.readFileSync(plan, "utf8")), stills = process.argv.includes("--stills"), W = q.width || 1080, HH = q.height || 1100, K = q.scale || 1, two = q.files.length > 1;
  const HEAD = 58, FOOT = 54, b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await (await b.newContext({ viewport: { width: W, height: HH }, deviceScaleFactor: 1 })).newPage(); p.on("pageerror", e => { console.error("page:", e.message); process.exit(1); });
  await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 15000 });
  await p.setInputFiles("#pick", q.files[0]); await p.waitForFunction("__hgpt.state.A && !__hgpt.busy()", null, { timeout: 60000 });
  if (two) { await p.setInputFiles("#pickB", q.files[1]); await p.waitForFunction("__hgpt.state.B && !__hgpt.busy()", null, { timeout: 60000 }); }
  await p.evaluate(({ W, H, K, HEAD, FOOT, two, names, title, note, bg }) => {
    const h = __hgpt, S = h.state, gl = document.getElementById("gl"), out = document.createElement("canvas"), t = out.getContext("2d"); out.width = W * K; out.height = H * K;
    Object.assign(gl.style, { position: "fixed", left: "0", top: "0", width: W + "px", height: (H - HEAD - FOOT) + "px" }); Object.defineProperty(window, "devicePixelRatio", { value: K, configurable: true });
    S.floor = true; S.on.clear(); S.heat = "none"; S.playing = false; S.free = false; S.bg = bg; S.mode = two ? "side" : "a";
    // Pauses, and moments that repeat (the way down, the second repetition), are drawn once: a picture is used again only if every point of both figures is where it was, to 0.01 mm.
    const seen = new Map(); let view = ""; window.drawn = 0;
    const key = () => { let a = 2166136261, b = 5381; for (const M of [S.A, S.B]) if (M) for (const g of M.gpu) { const P = g.d.P; for (let i = 0; i < P.length; i++) { const v = Math.round(P[i] * 1e5); a = Math.imul(a ^ v, 16777619); b = Math.imul(b + v, 2654435761) ^ (b >>> 15); } } return a + "/" + b; };
    const figure = s => {
      const v = JSON.stringify([s.angle, s.area, s.zoom, s.at]); if (v !== view) { seen.clear(); view = v; }
      const k = key(); if (seen.has(k)) return seen.get(k);
      h.draw(s.zoom ? 1 / s.zoom : 1); window.drawn++; const c = document.createElement("canvas"); c.width = gl.width; c.height = gl.height; c.getContext("2d").drawImage(gl, 0, 0); seen.set(k, c); return c;
    };
    window.shot = (s, f, type) => {
      if (s.look) h.ANGLES[s.angle] = [s.angle, ...s.look];
      S.angle = s.angle; S.area = s.area || "body"; S.free = false; h.setFrame(f); S.free = false;
      if (s.at) { const D = Math.PI / 180, tall = 2 * (H - HEAD - FOOT) / (two ? W : 2 * W); S.cam = { yaw: s.look[0] * D, pitch: s.look[1] * D, target: s.at.slice(0, 3), dist: s.at[3] * Math.max(1, tall) / Math.tan(h.FOV / 2) }; S.free = true; }
      const g = figure(s);
      t.setTransform(1, 0, 0, 1, 0, 0); t.fillStyle = "#15171b"; t.fillRect(0, 0, out.width, out.height); t.drawImage(g, 0, HEAD * K, W * K, (H - HEAD - FOOT) * K); t.scale(K, K);
      const text = (x, y, s, size, colour, align, weight) => { t.font = `${weight || 400} ${size}px "DejaVu Sans", sans-serif`; t.fillStyle = colour; t.textAlign = align; t.fillText(s, x, y); };
      text(16, 37, title, 21, "#f2f3f5", "left", 700); text(W - 16, 37, s.text || "", 19, "#c3c7ce", "right");
      if (two) { t.fillStyle = "#2b2f36"; t.fillRect(W / 2 - 1, HEAD, 2, H - HEAD - FOOT); }
      names.forEach((n, i) => text(two ? W * (1 + 2 * i) / 4 : W / 2, H - 19, n, 22, "#f2f3f5", "center", 700));
      text(16, H - 19, "frame " + Math.round(f), 16, "#9aa0a9", "left"); text(W - 16, H - 19, note || "", 16, "#9aa0a9", "right");
      return out.toDataURL(type, 0.93).split(",")[1];
    };
  }, { W, H: HH, K, HEAD, FOOT, two, names: q.names, title: q.title || "", note: q.note || "", bg: q.background || [0.083, 0.091, 0.106] });
  const take = async (s, f, type) => Buffer.from(await p.evaluate(([s, f, type]) => window.shot(s, f, type), [s, f, type]), "base64"), t0 = Date.now(); let n = 0;
  if (stills) {
    fs.mkdirSync(dst, { recursive: true });
    for (const s of q.shots) for (const f of s.frames || [0]) { fs.writeFileSync(path.join(dst, `${s.name || s.area + "_" + s.angle}_f${String(f).padStart(3, "0")}.png`), await take(s, f, "image/png")); n++; }
  } else {
    const native = await p.evaluate("__hgpt.state.A.fps"), fps = q.fps || native, from = q.from || 0, to = q.to === undefined ? await p.evaluate("__hgpt.state.A.last") : q.to;
    const ff = spawn("ffmpeg", ["-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-r", String(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", String(q.crf || 20), "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst], { stdio: ["pipe", "inherit", "inherit"] });
    const done = new Promise((ok, no) => ff.on("close", c => c ? no(new Error("ffmpeg " + c)) : ok()));
    for (const s of q.shots) for (let k = 0; from + k * native / fps <= to + 1e-9; k++) { const j = await take(s, from + k * native / fps, "image/jpeg"); if (!ff.stdin.write(j)) await new Promise(r => ff.stdin.once("drain", r)); n++; }
    ff.stdin.end(); await done;
  }
  console.log(JSON.stringify({ pictures: n, drawn: await p.evaluate("window.drawn"), seconds: Math.round((Date.now() - t0) / 100) / 10, out: path.basename(dst) })); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
