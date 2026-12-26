// The joint curves and the saved report of the real viewer page.
//   node viewer/check_joints.cjs PAGE.html FILE.glb INSPECTION.json      prints what the page showed, as JSON. Development only (Node and Playwright).
const { chromium } = require("playwright"), fs = require("fs"), path = require("path");
(async () => {
  const [page, glb, marks] = process.argv.slice(2), out = { errors: [], requests: [], at: {} }, b = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const p = await (await b.newContext({ viewport: { width: 1200, height: 800 }, acceptDownloads: true })).newPage(); p.on("pageerror", e => out.errors.push(e.message)); p.on("request", r => { if (/^(https?|wss?):/.test(r.url())) out.requests.push(r.url()); });
  await p.goto("file://" + path.resolve(page)); await p.waitForFunction("window.__hgpt && __hgpt.ready", null, { timeout: 15000 }); await p.setInputFiles("#pick", [glb, marks]); await p.waitForFunction("__hgpt.state.A && __hgpt.state.inspA && !__hgpt.busy()", null, { timeout: 60000 });
  await p.click('[data-tab="joints"]'); out.curves = await p.locator(".graph").count();
  for (const f of [2, 2.5]) { await p.evaluate(f => __hgpt.setFrame(f), f); out.at[f] = await p.locator(".graph").first().locator(".gn b").allTextContents(); }
  const box = await p.locator(".graph svg").first().boundingBox(), k = box.width / 330; await p.mouse.click(box.x + (34 + (330 - 38) / 2) * k, box.y + 40 * k); out.dragged = await p.evaluate("__hgpt.state.frame");
  await p.click('[data-tab="checks"]'); const [d] = await Promise.all([p.waitForEvent("download"), p.click("#saveReport")]); out.report = fs.readFileSync(await d.path(), "utf8");
  console.log(JSON.stringify(out)); await b.close();
})().catch(e => { console.error("failed:", e.message); process.exit(1); });
