// The app's plug-in in a real browser, used the way the app uses it.
//   node viewer/check_app_player.cjs PLAYER.js FILE.glb RECORD.json      prints what was drawn, as JSON. Development only (Node and Playwright).
const { chromium } = require("playwright"), fs = require("fs");
(async () => {
  const [player, glb, record] = process.argv.slice(2), out = { errors: [], requests: [] }, b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await b.newPage({ viewport: { width: 400, height: 400 } }); p.on("pageerror", e => out.errors.push(e.message)); p.on("request", r => { if (/^(https?|wss?):/.test(r.url())) out.requests.push(r.url()); });
  await p.setContent("<canvas></canvas>");
  Object.assign(out, await p.evaluate(async ({ code, data, asset }) => {
    const { hgptRenderer } = await import(URL.createObjectURL(new Blob([code], { type: "text/javascript" }))), bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0)), c = document.querySelector("canvas");
    const wait = t => new Promise(r => setTimeout(r, t)), seen = () => { const k = document.createElement("canvas"); k.width = c.width; k.height = c.height; const g = k.getContext("2d"); g.drawImage(c, 0, 0); const d = g.getImageData(0, 0, k.width, k.height).data; let n = 0, edge = 0, sum = 0; for (let i = 0; i < d.length; i += 4) if (Math.max(d[i], d[i + 1], d[i + 2]) > 26) { const x = i / 4 % k.width, y = i / 4 / k.width | 0; n++; sum += x * 7 + y; if (!x || !y || x === k.width - 1 || y === k.height - 1) edge++; } return { points: n, edge, sum }; };
    const show = (R, frame, yaw, zoom) => { R.draw({ frame, yaw, zoom }); return seen(); };
    const res = {}; let R = hgptRenderer(c, { bytes, asset }); R.resize(200, 200, 1); R.draw({ frame: 0, yaw: 0, zoom: 1 }); await wait(200);
    res.views = []; for (const yaw of [0, 35, 90, 180]) for (let f = 0; f < asset.frameCount; f++) res.views.push(show(R, f, yaw, 1));
    R.resize(120, 200, 1); res.narrow = [0, 90].map(y => show(R, 0, y, 1)); R.resize(200, 200, 1); res.near = show(R, 0, 0, 1.4);
    const g = c.getContext("webgl2"), x = g.getExtension("WEBGL_lose_context"), before = show(R, 0, 0, 1); x.loseContext(); await wait(150); R.draw({ frame: 1, yaw: 0, zoom: 1 }); R.draw({ frame: 0, yaw: 0, zoom: 1 }); x.restoreContext(); await wait(300); res.back = [before, show(R, 0, 0, 1)];
    R.dispose(); R.dispose(); R.draw({ frame: 0, yaw: 0, zoom: 1 }); R = hgptRenderer(c, { bytes, asset }); R.resize(200, 200, 1); R.draw({ frame: 0, yaw: 0, zoom: 1 }); await wait(100); res.again = seen(); R.dispose();
    try { hgptRenderer(c, { bytes, asset: { ...asset, frameCount: asset.frameCount + 1 } }); res.refused = ""; } catch (e) { res.refused = e.message; }
    return res;
  }, { code: fs.readFileSync(player, "utf8"), data: fs.readFileSync(glb).toString("base64"), asset: JSON.parse(fs.readFileSync(record)) }));
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
