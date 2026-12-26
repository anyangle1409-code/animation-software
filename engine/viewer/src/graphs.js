// Joint curves and the saved report. Everything is measured by the engine beforehand; the page only draws it.
(function (H) {
  const NS = "http://www.w3.org/2000/svg", W = 330, T = 96, L = 34, B = 14, COL = { R: "#338ced", L: "#e76624", "": "#338ced" }, WHO = { R: "Right", L: "Left", "": "Body" };
  const svg = (t, a, parent) => { const e = document.createElementNS(NS, t); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); if (parent) parent.append(e); return e; };
  const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
  const show = (v, u) => v === null || v === undefined ? "\u2013" : v.toFixed(u === "\u00b0" ? 0 : 2).replace(/^-(0(\.0+)?)$/, "$1").replace("-", "\u2212") + u;

  // Value at any moment, also between two frames, from the values per distinct pose.
  H.valueAt = (list, poseOf, f) => { const n = poseOf.length, a = Math.max(0, Math.min(Math.floor(f), n - 1)), b = Math.min(a + 1, n - 1), x = list[poseOf[a]], y = list[poseOf[b]]; return x === null || y === null ? x : x + (y - x) * (f - a); };

  function ticks(lo, hi) { const raw = (hi - lo) / 3, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 5, 10].map(k => k * p).find(k => k >= raw), out = []; for (let v = Math.ceil(lo / s) * s; v <= hi + 1e-9; v += s) out.push(Math.abs(v) < 1e-9 ? 0 : v); return out; }

  // One small chart per joint. Returns a function that moves the line of the present moment.
  H.graphs = function (box, insp, onPick) {
    box.textContent = ""; const G = insp && insp.angles, movers = [];
    if (!G || !G.length) { box.append(el("div", "card", insp ? "This inspection file holds no joint curves." : "Open the inspection file to see the joint curves.")); return () => {}; }
    const poseOf = insp.pose_of_frame, n = poseOf.length, X = f => L + (W - L - 4) * f / Math.max(n - 1, 1); let head = "";
    for (const g of G) {
      if (g.group !== head) { head = g.group; box.append(el("h2", "", head)); }
      const keys = Object.keys(g.values), card = el("figure", "card graph"), cap = el("figcaption"), t = el("div", "gt"); t.append(el("b", "", g.title), el("small", "", g.meaning)); cap.append(t);
      const now = {}; for (const k of keys) { const s = el("span", "gn"), i = el("i"); i.style.background = k === "L" ? `repeating-linear-gradient(90deg, ${COL[k]} 0 5px, #0000 5px 8px)` : COL[k]; now[k] = el("b"); s.append(i, el("small", "", WHO[k]), now[k]); cap.append(s); } card.append(cap);
      const all = keys.flatMap(k => g.values[k]).concat(g.range ? Object.values(g.range).flat(2) : []).filter(v => v !== null); let lo = Math.min(...all), hi = Math.max(...all); if (hi - lo < (g.unit ? 8 : 0.2)) { const m = (hi + lo) / 2, h = g.unit ? 4 : 0.1; lo = m - h; hi = m + h; }
      const Y = v => 4 + (T - B - 8) * (hi - v) / (hi - lo), s = svg("svg", { viewBox: `0 0 ${W} ${T}`, role: "img", "aria-label": `${g.title}: ` + keys.map(k => `${WHO[k]} ${show(Math.min(...g.values[k].filter(v => v !== null)), g.unit)} to ${show(Math.max(...g.values[k].filter(v => v !== null)), g.unit)}`).join(", ") });
      for (const v of ticks(lo, hi)) { svg("line", { x1: L, x2: W - 4, y1: Y(v), y2: Y(v), class: "gl" }, s); svg("text", { x: L - 5, y: Y(v) + 4, class: "gx", "text-anchor": "end" }, s).textContent = show(v, g.unit); }
      if (g.range) { const k = keys.includes("R") ? "R" : keys[0], r = g.range[k], at = [...Array(n).keys()].filter(f => r[0][poseOf[f]] !== null && r[1][poseOf[f]] !== null); if (at.length) svg("path", { class: "gb", d: "M" + at.map(f => `${X(f)},${Y(r[1][poseOf[f]])}`).join("L") + "L" + at.slice().reverse().map(f => `${X(f)},${Y(r[0][poseOf[f]])}`).join("L") + "Z" }, s); }
      for (const k of keys) svg("path", { class: k === "L" ? "gc left" : "gc", stroke: COL[k], d: poseOf.map((p, f) => g.values[k][p] === null ? "" : (f && g.values[k][poseOf[f - 1]] !== null ? "L" : "M") + `${X(f).toFixed(1)},${Y(g.values[k][p]).toFixed(1)}`).join("") }, s);
      const line = svg("line", { y1: 2, y2: T - B, class: "gp" }, s); svg("text", { x: L, y: T - 2, class: "gx" }, s).textContent = "0"; svg("text", { x: W - 4, y: T - 2, class: "gx", "text-anchor": "end" }, s).textContent = `frame ${n - 1}`; card.append(s);
      if (g.range) { const p = el("div", "gr"); p.append(el("i"), el("small", "", g.range_name + (g.values.R && JSON.stringify(g.range.R) !== JSON.stringify(g.range.L) ? ", right side" : ""))); card.append(p); }
      const pick = e => { const b = s.getBoundingClientRect(); onPick(Math.max(0, Math.min(1, ((e.clientX - b.left) / b.width * W - L) / (W - L - 4))) * (n - 1)); }; s.onpointerdown = e => { s.setPointerCapture(e.pointerId); pick(e); }; s.onpointermove = e => { if (e.buttons) pick(e); };
      movers.push(f => { line.setAttribute("x1", X(f)); line.setAttribute("x2", X(f)); for (const k of keys) now[k].textContent = show(H.valueAt(g.values[k], poseOf, f), g.unit); }); box.append(card);
    }
    const d = el("details", "card"), tb = el("table"), hr = el("tr"); d.append(el("summary", "", "All values as a table")); for (const c of ["Joint", "Side", "Lowest", "Highest", "Now"]) hr.append(el("th", "", c)); tb.append(hr);
    for (const g of G) for (const k of Object.keys(g.values)) { const r = el("tr"), v = g.values[k].filter(x => x !== null), c = el("td"); r.append(el("td", "", g.title), el("td", "", WHO[k]), el("td", "", show(Math.min(...v), g.unit)), el("td", "", show(Math.max(...v), g.unit)), c); movers.push(f => { c.textContent = show(H.valueAt(g.values[k], poseOf, f), g.unit); }); tb.append(r); }
    d.append(tb); box.append(d); return f => movers.forEach(m => m(f));
  };

  // The report as one page that needs nothing else: findings first, then joints.
  H.report = function (insp, name) {
    const e = x => String(x ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]), s = insp.summary, G = insp.angles || [], LV = { fail: "Failing", warn: "Warning", ok: "Passed" };
    const rows = insp.checks.map(r => `<tr class="${r.level}"><td>${LV[r.level]}</td><td>${e(r.title)}${r.problem && r.level !== "ok" ? "<br><small>" + e(r.problem) + "</small>" : ""}</td><td>${e(r.side)}</td><td>${e(r.frame)}</td><td>${r.value === null || r.value === undefined ? "" : e(+(+r.value).toFixed(3)) + " " + e(r.unit)}</td><td>${e(r.expected)}</td><td>${e(r.coverage && r.coverage.label)}</td></tr>`).join("");
    const ang = G.flatMap(g => Object.keys(g.values).map(k => { const v = g.values[k].filter(x => x !== null); return `<tr><td>${e(g.title)}</td><td>${WHO[k]}</td><td>${show(Math.min(...v), g.unit)}</td><td>${show(Math.max(...v), g.unit)}</td><td>${e(g.range_name)}</td></tr>`; })).join("");
    return `<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${e(name)}: report</title><style>body{font:15px/1.4 system-ui,sans-serif;margin:24px;color:#1b1f24;background:#fff}table{border-collapse:collapse;width:100%;margin:8px 0 24px}td,th{border-bottom:1px solid #d5d9de;padding:6px 8px;text-align:left;vertical-align:top}tr.fail td:first-child{color:#b3261e;font-weight:600}tr.warn td:first-child{color:#8a5a00;font-weight:600}</style><h1>${e(name)}</h1><p><b>${e(insp.status || "DRAFT")}.</b> ${e(insp.approval)}</p><p>${s.fail} failing, ${s.warn} warnings, ${s.ok} passed. Coverage: ${e(s.coverage)}.</p><h2>Checks</h2><table><tr><th>Result<th>Check<th>Side<th>Frame<th>Measured<th>Expected<th>Examined</tr>${rows}</table><h2>Joints over the exercise</h2><table><tr><th>Joint<th>Side<th>Lowest<th>Highest<th>Compared with</tr>${ang}</table></html>`;
  };
  H.save = async function (text, file) {
    const f = new File([text], file, { type: "text/html" }), phone = matchMedia("(pointer: coarse)").matches;
    if (phone && navigator.canShare && navigator.canShare({ files: [f] })) { try { await navigator.share({ files: [f] }); return; } catch (x) { if (x.name === "AbortError") return; } }
    const a = document.createElement("a"), u = URL.createObjectURL(f); a.href = u; a.download = file; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 4000);
  };
})(globalThis.HGPT);
