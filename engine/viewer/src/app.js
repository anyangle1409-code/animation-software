"use strict";
// The page: files, playback, camera, layers, comparisons and the list of checks.
(function (H) {
  const $ = id => document.getElementById(id), D = Math.PI / 180, FOV = 26 * D;
  const ANGLES = { front34R: ["Front \u00be right", -40, 6], front34L: ["Front \u00be left", 40, 6], front: ["Front", 0, 4], sideR: ["Right side", -90, 4], sideL: ["Left side", 90, 4], back34R: ["Back \u00be right", -140, 6], back34L: ["Back \u00be left", 140, 6], back: ["Back", 180, 4] };
  const BEST = { back: "back34R", armpitR: "front34R", armpitL: "front34L", elbowR: "front34R", elbowL: "front34L", handR: "front", handL: "front" };     // the angle a close-up opens with
  const AREAS = { body: "Full body", head: "Face and neck", shoulders: "Shoulders", armpitR: "Right armpit", armpitL: "Left armpit", back: "Upper back", elbowR: "Right elbow", elbowL: "Left elbow", handR: "Right hand", handL: "Left hand" };
  const TOGGLES = { skeleton: ["Skeleton", "Collarbones, shoulder blades, arm bones"], landmarks: ["Landmarks", "Tap one to read its name"], axes: ["Joint axes", "Red forward, green up or along, blue sideways, yellow hinge"], ribs: ["Rib cage", "Calculated surface used for the shoulder blades"],
    muscles: ["Muscle paths", "Orange shorter, blue longer than standing"], contacts: ["Contact points", "Green touching, yellow pressed in, red too deep or crossing"], normals: ["Surface directions", "Fine lines standing on the skin"], rig: ["Model bones", "All bones in the file"] };
  const HEATS = { none: ["Natural colour", ""], stretch: ["Stretch", "Against the standing shape"], squeeze: ["Squeezing", "Against the standing shape"], shapes: ["Corrective shapes", "How far they move the skin now"], regions: ["Body regions", "Tap to read the name"], muscles: ["Muscles under the skin", "Tap to read the name"], apart: ["Difference to the second", "Needs a second exercise of the same model"] };
  const S = { A: null, B: null, inspA: null, inspB: null, frame: 0, playing: false, speed: 1, angle: "front34R", area: "body", cam: { yaw: -40 * D, pitch: 6 * D, dist: 4, target: [0, 0.95, 0] }, free: false, on: new Set(), heat: "none", skin: "solid", flat: false, mode: "a", wipe: 0.5, ref: "side", filter: "fail", pick: null, highlight: null, shift: null, chosen: false, lent: [], dirty: true, floor: true };
  let R, last = 0, tasks = 0;
  try { R = new H.Renderer($("gl")); } catch (e) { $("drop").innerHTML = "<b>This browser cannot show 3D</b><p>" + e.message + "</p>"; return; }

  // ------------------------------------------------------------------ files
  const say = t => { $("info").textContent = t; };
  async function openModel(buf, name, second) {
    S.pairTitle = "";                                               // a title for a packed pair ends when another file is opened
    const m = new H.Model(buf, name); m.points = H.outline(m); await R.add(m);
    const k = second ? "B" : "A"; if (S[k]) R.remove(S[k]); S[k] = m; if (k === "A") { S.inspA = null; S.frame = 0; S.pick = null; S.highlight = S.shift = null; }
    if (second && S.mode === "a") S.mode = "side";
    $("drop").style.display = "none"; describe(); refresh(true); return m;
  }
  function openInspection(j, second) { const q = new H.Inspection(j); S[second ? "inspB" : "inspA"] = q; describe(); refresh(true); return q; }
  function openReference(url, video) { const v = $("refVideo"), i = $("refImage"); S.refKind = video ? "video" : "image"; v.style.display = video ? "block" : "none"; i.style.display = video ? "none" : "block"; if (video) { v.src = url; v.load(); } else i.src = url; if (S.ref === "off") S.ref = "side"; refresh(true); }
  async function openFiles(list, second) {
    tasks++;
    try {
      const f = [...list], g = f.filter(x => /\.(glb|hgpk)$/i.test(x.name)), js = f.filter(x => /\.json$/i.test(x.name)), im = f.find(x => /^(image|video)\//.test(x.type) || /\.(mp4|mov|m4v|webm|png|jpe?g|heic|webp)$/i.test(x.name));
      if (!g.length && !js.length && !im) throw new Error("please choose a .glb, .hgpk, .json, picture or video file");
      if (g[0]) { say("Opening " + g[0].name + " \u2026"); await new Promise(r => setTimeout(r, 20)); }
      const whole = []; for (const x of g) whole.push({ name: x.name, buffer: await x.arrayBuffer() });       // whole exercises, or a person together with exercises
      const ready = await H.shared.gather(whole); if (ready[0]) await openModel(ready[0].file, ready[0].name, second); if (ready[1]) await openModel(ready[1].file, ready[1].name, true);
      for (const x of js) openInspection(JSON.parse(await x.text()), second && !g.length ? true : second);
      if (im) openReference(URL.createObjectURL(im), /^video/.test(im.type) || /\.(mp4|mov|m4v|webm)$/i.test(im.name));
    } catch (e) { $("drop").style.display = S.A ? "none" : ""; say("Could not open this: " + e.message); if (!S.A) $("drop").querySelector("p").textContent = "Could not open this: " + e.message; tab("files"); }
    tasks--;
  }
  const version = (m, i, other) => { const q = /v(\d+)[._](\d+)/i.exec(m.name || ""); return (i && i.version) || m.extras.version || (q ? `v${q[1]}.${q[2]}` : other); };
  function describe() {
    const A = S.A, i = S.inspA; $("title").textContent = A ? (S.pairTitle || (i && i.title) || A.extras.title || A.name) : "No exercise open"; $("badge").textContent = (A && A.extras.status) || "DRAFT";
    if (A) say(`${A.name}\n${A.frames} frames at ${A.fps} per second, ${(A.duration || 0).toFixed(2)} seconds\n${A.meshes.reduce((s, d) => s + d.count, 0).toLocaleString("en")} points in ${A.meshes.length} parts` + (S.B ? `\nSecond: ${S.B.extras.title || S.B.name}` : "") + (i ? `\nInspection file: ${i.title}` : "\nNo inspection file: joints, muscles and checks are not shown."));
    $("info").style.whiteSpace = "pre-line"; $("scrub").max = A ? A.last : 0; S.curves = null;
  }

  // ------------------------------------------------------------------ camera
  const side = (stem, s, m = S.A) => { const c = m.nodeNames.map((n, i) => [n, i]).filter(([n]) => n === stem + "_l" || n === stem + "_r").map(([, i]) => i); return c.sort((a, b) => m.at(a, [0, 0, 0])[0] - m.at(b, [0, 0, 0])[0])[s === "R" ? 0 : 1]; };
  const joint = (stem, s, m = S.A) => { const n = side(stem, s, m); return n === undefined ? null : m.at(n, [0, 0, 0]); };
  const mean = P => [0, 1, 2].map(k => P.reduce((s, p) => s + p[k], 0) / P.length);
  function area(k, M = S.A, I = S.inspA) {                          // middle and size of a region of one figure; null for the whole body, or if the figure has neither the landmarks nor the bones for it
    const m = (id, stem) => H.mark(M, I, id) || joint(stem, id.slice(-1), M), s = k.slice(-1);
    if (k === "head") { const n = M.id.head; return n === undefined ? null : { c: M.at(n, [0, 0, 0]).map((x, i) => x + (i === 1 ? 0.045 : 0)), r: 0.20 }; }
    if (k === "shoulders") { const a = m("GH_R", "upperarm"), b = m("GH_L", "upperarm"); return a && b && { c: mean([a, b]), r: Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) / 2 + 0.13 }; }
    if (k.startsWith("armpit")) { const g = m("GH_" + s, "upperarm"), q = g && (H.mark(M, I, "LB2_" + s) || [g[0], g[1] - 0.1, g[2]]); return g && { c: mean([g, g, q]), r: 0.17 }; }
    if (k === "back") { const q = ["TS_R", "TS_L", "AI_R", "AI_L"].map(x => m(x, "scapula")); return q.every(Boolean) ? { c: mean(q), r: 0.25 } : null; }
    if (k.startsWith("elbow")) { const c = m("EJC_" + s, "forearm"); return c && { c, r: 0.15 }; }
    if (k.startsWith("hand")) { const n = M.id["HGPT_Dumbbell_" + s], c = n !== undefined ? M.at(n, [0, 0, 0]) : m("WJC_" + s, "hand"); return c && { c, r: 0.16 }; }
    return null;
  }
  const parts = () => { const c = $("gl"), w = c.width, h = c.height, g = Math.round(w / 2); return S.B && S.mode === "side" ? [{ x: 0, y: 0, w: g, h }, { x: g, y: 0, w: w - g, h }] : [{ x: 0, y: 0, w, h }, { x: 0, y: 0, w, h }]; };
  function aim() {
    if (!S.A || S.free) return; const p = parts()[0], asp = Math.max(p.w, 1) / Math.max(p.h, 1), [, y, t] = ANGLES[S.angle], a = area(S.area);
    if (!a) { const pts = S.B && S.mode !== "a" ? S.A.points.concat(S.B.points) : S.A.points; S.cam = H.fit(pts, y * D, t * D, FOV, asp, 0.05); return; }
    S.cam = { yaw: y * D, pitch: t * D, target: middle(a), dist: a.r / Math.tan(FOV / 2) / Math.min(1, asp) };
  }
  const middle = a => S.shift ? a.c.map((x, i) => x + S.shift[i]) : a.c;
  function shift() {                                                // a chosen finding pulls the middle of its close-up half-way towards itself, further if it would still lie near the edge
    const a = area(S.area), h = a && S.highlight ? S.highlight() : []; if (!h.length) { S.shift = null; return; }
    const d = mean(h).map((x, i) => x - a.c[i]), k = Math.max(0.5, 1 - 0.6 * a.r / Math.hypot(...d, 1e-9)); S.shift = d.map(x => x * k);
  }
  function follow() { const a = S.A && !S.free && area(S.area); if (a) S.cam.target = middle(a); }
  function camB() {                                                 // side by side, a close-up keeps to the same region of each figure: same angle, same distance, its own middle. A figure without that region is shown whole
    const a = S.mode === "side" && area(S.area); if (!a) return S.cam;
    const b = area(S.area, S.B, S.inspB), q = parts()[1]; return b ? { ...S.cam, target: S.cam.target.map((x, i) => x + b.c[i] - a.c[i]) } : H.fit(S.B.points, S.cam.yaw, S.cam.pitch, FOV, q.w / q.h, 0.05);
  }

  // ------------------------------------------------------------------ drawing
  const FLOOR = (() => { const L = [], c = [0.42, 0.45, 0.5]; for (let i = -5; i <= 5; i++) { const x = i * 0.2; L.push(x, 0, -1, x, 0, 1, ...c, 0.5, -1, 0, x, 1, 0, x, ...c, 0.5); } return L; })();
  function draw() {
    const c = $("gl"), dpr = Math.min(window.devicePixelRatio || 1, S.playing ? 2 : 3), w = Math.max(1, Math.round(c.clientWidth * dpr)), h = Math.max(1, Math.round(c.clientHeight * dpr));
    if (c.width !== w || c.height !== h) { c.width = w; c.height = h; aim(); }
    R.dpr = dpr; R.begin(S.bg || [0.083, 0.091, 0.106]); if (!S.A) return;
    const A = S.A, B = S.B, two = B && S.mode !== "a", [p, q] = parts(), alpha = { solid: 1, glass: 0.38, none: 0 }[S.skin], heatA = S.now && S.now.mesh;
    const extra = { highlight: S.highlight ? S.highlight() : [] }, ovA = H.overlays(A, S.inspA, S.on, extra), o = (ov) => ({ overlay: ov, flat: S.flat, floor: S.floor ? FLOOR : null });
    const only = S.on.has("rig") || S.on.size === 0 ? S.on : S.on, ovB = two ? H.overlays(B, S.inspB, only, {}) : null;
    if (S.mode === "b" && B) R.draw(p, null, S.cam, FOV, [{ model: B, alpha }], o(ovB));
    else if (S.mode === "side" && B) { R.draw(p, null, S.cam, FOV, [{ model: A, alpha, heat: heatA }], o(ovA)); R.draw(q, null, camB(), FOV, [{ model: B, alpha, heat: S.nowB && S.nowB.mesh }], o(ovB)); }
    else if (S.mode === "wipe" && B) { const x = Math.round(w * S.wipe); R.draw(p, { x: 0, y: 0, w: x, h }, S.cam, FOV, [{ model: A, alpha, heat: heatA }], o(ovA)); R.draw(p, { x, y: 0, w: w - x, h }, S.cam, FOV, [{ model: B, alpha, heat: S.nowB && S.nowB.mesh }], o(ovB)); }
    else if (S.mode === "ghost" && B) R.draw(p, null, S.cam, FOV, [{ model: A, alpha, heat: heatA }, { model: B, alpha: 0.4, tint: [0.15, 0.45, 1] }], o(ovA));
    else R.draw(p, null, S.cam, FOV, [{ model: A, alpha, heat: heatA }], o(ovA));
  }
  function refresh(reaim) {                                         // everything that depends on the moment shown
    S.dirty = true; if (!S.A) return;
    const A = S.A, B = S.B; A.evaluate(S.frame); R.update(A); if (B) { B.evaluate(Math.min(S.frame * B.fps / A.fps, B.last)); R.update(B); }
    if (S.chosen) { shift(); S.chosen = false; } if (reaim) aim(); else follow();
    S.now = S.nowB = null;
    if (S.heat !== "none") { S.now = H.heat(S.heat, A, S.inspA, B); if (S.now) R.colours(A.gpu.find(b => b.d === S.now.mesh), S.now.rgba); if (B && S.mode !== "a" && S.heat !== "apart" && S.heat !== "regions" && S.heat !== "muscles") { S.nowB = H.heat(S.heat, B, S.inspB, A); if (S.nowB) R.colours(B.gpu.find(b => b.d === S.nowB.mesh), S.nowB.rgba); } }
    texts();
  }
  function setFrame(f) { if (!S.A) return; S.frame = Math.max(0, Math.min(S.A.last, f)); refresh(false); syncVideo(); }
  function joints() {                                               // drawn when the page is opened, then only the moment moves
    if (!$("joints").classList.contains("on")) return; if (!S.curves) S.curves = H.graphs($("joints"), S.inspA, f => { S.playing = false; buttons(); setFrame(f); }); S.curves(S.frame);
  }
  function texts() {
    joints();
    const A = S.A, i = S.inspA; if (document.activeElement !== $("scrub") || S.playing) $("scrub").value = S.frame;
    const ph = i && i.phase(S.frame); $("when").textContent = `${Math.round(S.frame)} / ${A.last}`; $("when").title = ph ? ph.plain : "";
    const L = $("legend"), h = S.now; L.style.display = h || ph ? "block" : "none"; let t = ph ? `<div>${ph.plain}</div>` : "";
    if (h && h.scale) t += `<div><b>${h.title}</b></div><div class="bar" style="background:linear-gradient(90deg,${h.scale.stops.map(([, c], k, a) => c + " " + Math.round(100 * k / (a.length - 1)) + "%").join(",")})"></div><div class="ends"><span>${h.scale.ends[0]}</span><span>${h.scale.ends[1]}</span></div><div>Largest now: ${h.worst.toFixed(h.worst < 10 ? 2 : 0)} ${h.scale.unit}</div>`;
    else if (h) t += `<div><b>${h.title}</b></div><div>${S.note || h.text}</div>`; if (S.note && !(h && !h.scale)) t += `<div>${S.note}</div>`;
    if ((S.highlight || S.on.has("contacts")) && S.skin === "solid") t += "<div>Dot: on the surface you see. Ring: behind it.</div>"; if (L.innerHTML !== t) L.innerHTML = t;
    if (S.note || S.highlight) L.style.display = "block";
    const two = S.B && S.mode !== "a"; $("split").style.display = two && (S.mode === "side" || S.mode === "wipe") ? "block" : "none"; $("split").style.left = (S.mode === "side" ? 50 : S.wipe * 100) + "%";
    const na = version(A, i, "first"), nb = S.B ? version(S.B, S.inspB, "second") : ""; $("tagA").style.display = two && S.mode !== "b" ? "block" : "none"; $("tagB").style.display = two ? "block" : "none"; $("tagA").textContent = na; $("tagB").textContent = nb; $("tagA").style.left = "10px"; $("tagB").style.right = "10px";
    if ($("panel").querySelector('[data-page="compare"].on')) { const q = H.source(A, i); $("sourceInfo").textContent = !q ? "Open the inspection file to compare the shown surface with the source." : !q.whole ? "Stop on a whole frame to compare." : `${q.points} of ${q.of} source points compared at this frame. Largest difference to the exported source: ${q.exported.toFixed(4)} mm.` + (q.solved === null ? "" : ` To the solved surface before it was simplified for playing: ${q.solved.toFixed(2)} mm.`); }
    if ($("panel").querySelector('[data-page="layers"].on')) { const w = h && h.weights; $("heatInfo").innerHTML = w ? `<div>${w.length} shapes in the file. Bars show how strongly each one acts now.</div><div class="bars">${w.map((x, k) => `<span>${k + 1}</span><i style="width:${Math.min(Math.abs(x), 1) * 100}%"></i><span>${x.toFixed(2)}</span>`).join("")}</div>` : ""; }
  }

  // ------------------------------------------------------------------ reference picture or video
  function syncVideo() {
    const v = $("refVideo"); if (S.refKind !== "video" || !v.duration) return; const want = (+$("refStart").value || 0) + S.frame / (S.A ? S.A.fps : 20) * (+$("refRate").value || 1), t = Math.min(want, v.duration - 0.01);
    if (S.playing) { v.playbackRate = Math.max(0.1, Math.min(4, S.speed * (+$("refRate").value || 1))); if (v.paused) v.play().catch(() => {}); if (Math.abs(v.currentTime - t) > 0.12) v.currentTime = t; } else { if (!v.paused) v.pause(); if (Math.abs(v.currentTime - t) > 0.01) v.currentTime = t; }
  }
  function placeRef() { const r = $("ref"); r.className = S.refKind && S.ref !== "off" ? S.ref : ""; r.style.opacity = S.ref === "over" ? $("refAlpha").value : 1; }

  // ------------------------------------------------------------------ checks
  const NAMES = { fail: "Failing", warn: "Warnings", ok: "Passed" };
  const num = r => r.value === null || r.value === undefined ? "" : (Math.abs(r.value) >= 100 || Number.isInteger(r.value) ? r.value.toFixed(0) : r.value.toFixed(2)) + (r.unit === "x" ? "\u00d7" : /^[a-z%]{1,4}$/i.test(r.unit) ? " " + r.unit : "");
  const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
  function showRow(r) {
    S.pick = r; S.playing = false; S.free = false; S.angle = r.view.angle; S.area = r.view.area; S.highlight = null; S.note = ""; S.chosen = true;
    if (/stretch/.test(r.id)) S.heat = "stretch"; else if (/squeeze/.test(r.id)) S.heat = "squeeze"; else if (S.heat !== "none") S.heat = "none";
    for (const k of S.lent) S.on.delete(k); S.lent = [/equipment|grip/.test(r.id) && "contacts", (r.landmark || /scapula|girdle|joint|elbow\.|reference/.test(r.id)) && "skeleton"].filter(k => k && !S.on.has(k)); for (const k of S.lent) S.on.add(k);     // layers a finding needs are switched on for it alone
    const d = S.A && S.A.meshes.find(q => S.inspA.source && q.name === S.inspA.source.mesh);
    if (r.vertices && d) { const rep = H.links(d).rep; S.highlight = () => r.vertices.map(v => rep[v]).filter(i => i >= 0).map(i => [d.P[i * 3], d.P[i * 3 + 1], d.P[i * 3 + 2]]); }
    if (r.landmark) S.highlight = () => [H.mark(S.A, S.inspA, r.landmark)].filter(Boolean);
    else if (r.points && !S.highlight) S.highlight = () => Math.abs(S.frame - r.frame) < 0.51 ? r.points : [];      // places in the room are true at their own frame only
    if (r.frame !== null && S.A) S.frame = Math.min(r.frame, S.A.last);
    checks(); buttons(); refresh(true); syncVideo(); $("panel").querySelector('[data-page="checks"]').scrollTop = 0;
  }
  function checks() {
    const i = S.inspA, st = $("status"), de = $("detail"), fi = $("filters"), box = $("rows"); st.textContent = ""; de.textContent = ""; fi.textContent = ""; box.textContent = "";
    if (!i) { st.textContent = "Open the inspection file to see the checks."; return; }
    const s = i.summary; st.append(el("b", "", `${s.fail} failing, ${s.warn} warnings, ${s.ok} passed`), el("div", "", s.coverage === "COMPLETE" ? "Complete: every frame was examined." : "Incomplete: some checks used samples only."), el("div", "", i.approval));
    const r = S.pick; if (r) { de.append(el("b", "", r.problem ? r.problem[0].toUpperCase() + r.problem.slice(1) : r.title)); const l = el("dl"), put = (k, v) => { if (v !== "" && v !== null && v !== undefined) l.append(el("dt", "", k), el("dd", "", v)); };
      put("Check", r.title); put("Compared", r.where); put("Side", r.side); put("Region", r.region); put("Worst frame", r.frame); put("Measured", num(r) + (num(r).match(/[a-z\u00d7%]/i) ? "" : " " + r.unit)); put("Expected", r.expected); put("Examined", r.coverage.label); put("Likely cause", r.layer); put("Limit", r.provisional ? "provisional" : ""); put("Note", r.note); de.append(l); }
    for (const k of ["fail", "warn", "ok"]) { const b = el("button", S.filter === k ? "on" : "", `${NAMES[k]} ${s[k]}`); b.onclick = () => { S.filter = k; checks(); }; fi.append(b); }
    for (const q of i.checks.filter(x => x.level === S.filter)) { const b = el("button", "row" + (q === r ? " on" : "")), t = el("span", "t", q.title); t.append(el("small", "", [q.side !== "both" ? q.side : "", q.where || "", q.frame !== null ? "frame " + q.frame : ""].filter(Boolean).join(", "))); b.append(el("span", "dot " + q.level), t, el("span", "v", num(q))); b.onclick = () => showRow(q); box.append(b); }
  }
  function timeline() {
    const p = $("phases"), m = $("marks"), i = S.inspA, n = S.A ? S.A.last || 1 : 1; p.textContent = ""; m.textContent = "";
    const COL = { rack: "#4b5563", press: "#3b82c4", lockout: "#9b6bd3", lower: "#2f9e8f" };
    if (!i) { const b = el("i"); b.style.cssText = "flex:1;background:#4b5563"; p.append(b); return; }
    for (const q of i.phases) { const b = el("i"); b.style.cssText = `flex:${q.to - q.from + 1};background:${COL[q.id.split("_")[0]] || "#4b5563"}`; b.title = q.plain; p.append(b); }
    const lv = {}; for (const r of i.checks) if (r.frame !== null && r.level !== "ok") { const f = Math.round(r.frame); lv[f] = lv[f] === "fail" ? "fail" : r.level; }
    for (const [f, l] of Object.entries(lv)) { const b = el("i", l); b.style.left = 100 * f / n + "%"; m.append(b); }
  }

  // ------------------------------------------------------------------ buttons
  function group(id, items, key, get, set) { const g = $(id); g.textContent = ""; for (const [k, v] of Object.entries(items)) { const b = el("button", "", Array.isArray(v) ? v[0] : v); b.dataset[key] = k; b.onclick = () => { set(k); buttons(); refresh(true); }; g.append(b); } }
  function options(id, items, multi) { const g = $(id); g.textContent = ""; for (const [k, [t, d]] of Object.entries(items)) { const b = el("button", "opt"), s = el("span"); s.append(el("b", "", t), el("small", "", d)); b.append(s); b.dataset.opt = k; b.onclick = () => { S.note = ""; if (multi) { if (S.on.has(k)) S.on.delete(k); else S.on.add(k); if (S.skin === "solid" && ["skeleton", "ribs", "muscles", "rig"].includes(k) && S.on.has(k)) S.skin = "glass"; } else { S.heat = k; S.highlight = null; } buttons(); refresh(false); }; g.append(b); } }
  function buttons() {
    const on = (sel, f) => document.querySelectorAll(sel).forEach(b => b.classList.toggle("on", f(b))); on("[data-angle]", b => !S.free && b.dataset.angle === S.angle); on("[data-area]", b => b.dataset.area === S.area); on("[data-skin]", b => b.dataset.skin === S.skin); on("[data-shade]", b => (b.dataset.shade === "flat") === S.flat);
    on("#toggles [data-opt]", b => S.on.has(b.dataset.opt)); on("#heats [data-opt]", b => b.dataset.opt === S.heat); on("[data-mode]", b => b.dataset.mode === S.mode); document.querySelectorAll("[data-mode]").forEach(b => { b.disabled = !S.B && b.dataset.mode !== "a"; }); on("[data-ref]", b => b.dataset.ref === S.ref);
    $("play").textContent = S.playing ? "Pause" : "Play"; $("speed").textContent = { 1: "1\u00d7", 0.5: "\u00bd\u00d7", 0.25: "\u00bc\u00d7" }[S.speed]; placeRef();
  }
  function tab(k) { document.querySelectorAll("[data-tab]").forEach(b => b.classList.toggle("on", b.dataset.tab === k)); document.querySelectorAll("[data-page]").forEach(p => p.classList.toggle("on", p.dataset.page === k)); if (k === "checks") checks(); joints(); if (S.A) texts(); }
  group("angles", ANGLES, "angle", 0, k => { S.angle = k; S.free = false; }); group("areas", AREAS, "area", 0, k => { S.area = k; S.free = false; S.highlight = S.shift = null; const has = !S.A || k === "body" || area(k); S.note = has ? "" : "This figure has no joints or landmarks for that region, so all of it is shown."; if (has && BEST[k]) S.angle = BEST[k]; });
  options("toggles", TOGGLES, true); options("heats", HEATS, false);
  document.querySelectorAll("[data-tab]").forEach(b => { b.onclick = () => tab(b.dataset.tab); });
  document.querySelectorAll("[data-skin]").forEach(b => { b.onclick = () => { S.skin = b.dataset.skin; buttons(); S.dirty = true; }; });
  document.querySelectorAll("[data-shade]").forEach(b => { b.onclick = () => { S.flat = b.dataset.shade === "flat"; buttons(); S.dirty = true; }; });
  document.querySelectorAll("[data-mode]").forEach(b => { b.onclick = () => { S.mode = b.dataset.mode; buttons(); refresh(true); }; });
  document.querySelectorAll("[data-ref]").forEach(b => { b.onclick = () => { S.ref = b.dataset.ref; buttons(); S.dirty = true; }; });
  $("play").onclick = () => { S.playing = !S.playing; last = 0; buttons(); S.dirty = true; if (!S.playing) setFrame(Math.round(S.frame)); syncVideo(); };
  $("prev").onclick = () => { S.playing = false; buttons(); setFrame(Math.ceil(S.frame) - 1); }; $("next").onclick = () => { S.playing = false; buttons(); setFrame(Math.floor(S.frame) + 1); };
  $("speed").onclick = () => { S.speed = { 1: 0.5, 0.5: 0.25, 0.25: 1 }[S.speed]; buttons(); };
  $("scrub").oninput = e => { S.playing = false; buttons(); setFrame(+e.target.value); }; $("scrub").onchange = e => setFrame(Math.round(+e.target.value));
  $("wipe").oninput = e => { S.wipe = +e.target.value; if (S.B) S.mode = "wipe"; buttons(); refresh(false); }; $("refAlpha").oninput = placeRef; $("refStart").onchange = syncVideo; $("refRate").onchange = syncVideo;
  const ask = (b, i) => { $(b).onclick = () => $(i).click(); }; ask("open", "pick"); ask("openBig", "pick"); ask("openB", "pickB"); ask("openRef", "pickRef");
  $("pick").onchange = e => openFiles(e.target.files).then(() => { e.target.value = ""; }); $("pickB").onchange = e => openFiles(e.target.files, true).then(() => { e.target.value = ""; }); $("pickRef").onchange = e => openFiles(e.target.files).then(() => { e.target.value = ""; });
  addEventListener("dragover", e => e.preventDefault()); addEventListener("drop", e => { e.preventDefault(); openFiles(e.dataTransfer.files); });
  addEventListener("keydown", e => { if (/INPUT|TEXTAREA/.test(e.target.tagName) && e.target.type !== "range") return; if (e.key === " ") { e.preventDefault(); $("play").click(); } if (e.key === "ArrowRight") $("next").click(); if (e.key === "ArrowLeft") $("prev").click(); });
  addEventListener("resize", () => { aim(); S.dirty = true; });

  // ------------------------------------------------------------------ fingers and mouse on the picture
  const T = new Map(); let gap = 0, mid = null, moved = 0, tapAt = 0; const cv = $("gl");
  const pan = (dx, dy) => { const { r, u } = H.basis(S.cam.yaw, S.cam.pitch), k = 2 * S.cam.dist * Math.tan(FOV / 2) / cv.clientHeight; S.cam.target = S.cam.target.map((x, i) => x - r[i] * dx * k + u[i] * dy * k); };
  cv.addEventListener("pointerdown", e => { cv.setPointerCapture(e.pointerId); T.set(e.pointerId, [e.clientX, e.clientY]); moved = T.size > 1 ? 99 : 0; gap = 0; mid = null; });
  cv.addEventListener("pointermove", e => {
    if (!T.has(e.pointerId)) return; const p = T.get(e.pointerId), dx = e.clientX - p[0], dy = e.clientY - p[1]; T.set(e.pointerId, [e.clientX, e.clientY]); moved += Math.abs(dx) + Math.abs(dy); if (moved < 6) return; S.free = true; S.cam = { ...S.cam, target: S.cam.target.slice() };
    if (T.size === 1 && !e.shiftKey && e.buttons !== 2) { S.cam.yaw -= dx * 0.008; S.cam.pitch = Math.max(-1.45, Math.min(1.45, S.cam.pitch + dy * 0.006)); }
    else if (T.size === 1) pan(dx, dy);
    else { const [a, b] = [...T.values()], g = Math.hypot(a[0] - b[0], a[1] - b[1]), m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; if (gap) { S.cam.dist = Math.max(0.15, Math.min(12, S.cam.dist * gap / Math.max(g, 1))); pan(m[0] - mid[0], m[1] - mid[1]); } gap = g; mid = m; }
    buttons(); S.dirty = true; });
  const up = e => { const was = T.delete(e.pointerId); gap = 0; mid = null; if (!was || moved > 6 || e.type === "pointercancel") return; if (e.timeStamp - tapAt < 320) { S.free = false; aim(); buttons(); S.dirty = true; tapAt = 0; } else { tapAt = e.timeStamp; tap(e); } };
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up); cv.addEventListener("contextmenu", e => e.preventDefault());
  cv.addEventListener("wheel", e => { e.preventDefault(); S.free = true; S.cam = { ...S.cam, dist: Math.max(0.15, Math.min(12, S.cam.dist * Math.exp(e.deltaY * 0.001))) }; buttons(); S.dirty = true; }, { passive: false });
  $("saveReport").onclick = () => { if (S.inspA) H.save(H.report(S.inspA, $("title").textContent), $("title").textContent.replace(/[^\w.-]+/g, "_") + "_report.html"); };
  function tap(e) {                                                 // names a landmark or a region under the finger
    if (!S.A || !S.inspA) return; const b = cv.getBoundingClientRect(), p = parts()[0], k = cv.width / b.width, x = (e.clientX - b.left) * k, y = (e.clientY - b.top) * k, M = H.viewProjection(S.cam, FOV, p.w / p.h); if (x > p.w) return;
    const px = q => { const w = M[3] * q[0] + M[7] * q[1] + M[11] * q[2] + M[15]; return [((M[0] * q[0] + M[4] * q[1] + M[8] * q[2] + M[12]) / w + 1) / 2 * p.w, (1 - (M[1] * q[0] + M[5] * q[1] + M[9] * q[2] + M[13]) / w) / 2 * p.h, w]; };
    S.note = ""; let best = 26 * k;
    if (S.on.has("landmarks")) for (const q of S.inspA.landmarks) { const a = H.mark(S.A, S.inspA, q.id); if (!a) continue; const s = px(a), d = Math.hypot(s[0] - x, s[1] - y); if (d < best) { best = d; S.note = (q.side ? q.side + ": " : "") + q.plain; } }
    if (!S.note && (S.heat === "regions" || S.heat === "muscles") && S.now) { const d = S.now.mesh; let near = 1e9, v = -1; for (let i = 0; i < d.count; i++) { const s = px([d.P[i * 3], d.P[i * 3 + 1], d.P[i * 3 + 2]]); if (Math.hypot(s[0] - x, s[1] - y) < 9 * k && s[2] < near) { near = s[2]; v = i; } } if (v >= 0) { const m = S.heat === "muscles", q = (m ? S.inspA.muscle_regions : S.inspA.regions).names[(m ? S.inspA.under : S.inspA.label)[d.vid[v]]]; S.note = (q.side ? q.side + ": " : "") + q.plain; } }
    texts(); S.dirty = true;
  }

  // ------------------------------------------------------------------ clock
  function tick(t) {
    if (S.playing && S.A && last) { let f = S.frame + (t - last) / 1000 * S.speed * S.A.fps; if (f > S.A.last) f %= Math.max(S.A.last, 1); setFrame(f); }
    last = t; if (S.dirty) { S.dirty = false; draw(); } requestAnimationFrame(tick);
  }
  const refreshAll = refresh; refresh = r => { refreshAll(r); if (r) { timeline(); if ($("panel").querySelector('[data-page="checks"].on')) checks(); } };
  buttons(); requestAnimationFrame(tick);

  // ------------------------------------------------------------------ files packed into this page, and a handle for the tests
  window.__hgpt = { state: S, H, ready: false, renderer: R, openModel, openInspection, openReference, setFrame, refresh: r => refresh(r), draw: k => { aim(); if (k && k !== 1) S.cam = { ...S.cam, dist: S.cam.dist * k }; draw(); }, buttons, tab, showRow, busy: () => tasks > 0, ANGLES, AREAS, area, parts, FOV,
    // Everything the viewer draws at a moment, read back from the graphics memory.
    shown(f) { S.frame = f; S.A.evaluate(f); R.update(S.A); return S.A.gpu.map(b => ({ name: b.d.name, vid: b.d.vid, idx: b.d.idx, numbered: b.d.numbered, ...R.shown(b) })); } };
  (async () => {
    const got = id => { const e = $(id); return e && e.textContent.trim(); }, un = s => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
    try {
      const n = q => $(q).dataset.name || "exercise"; if (got("embed-a")) { await openModel(un(got("embed-a")), n("embed-a")); $("embed-a").textContent = ""; } if (got("embed-b")) { await openModel(un(got("embed-b")), n("embed-b"), true); S.mode = $("embed-b").dataset.start || "a"; S.pairTitle = $("embed-b").dataset.title || ""; $("embed-b").textContent = ""; describe(); }
      if (got("embed-ia")) openInspection(JSON.parse(got("embed-ia"))); if (got("embed-ib")) openInspection(JSON.parse(got("embed-ib")), true); buttons();
    } catch (e) { say("Could not open the packed exercise: " + e.message); tab("files"); }
    window.__hgpt.ready = true;
  })();
})(globalThis.HGPT);
