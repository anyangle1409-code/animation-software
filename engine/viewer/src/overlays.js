"use strict";
// Turns the inspection file and the played bones into lines, points and skin colours. No page and no graphics calls.
(function (H) {
  const bytes = s => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
  const mix = (a, b, t) => a.map((x, i) => x + (b[i] - x) * t);
  const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
  const C = { bone: hex("#f4f1e8"), rig: hex("#8b95a5"), mark: hex("#ffd166"), rib: hex("#8fd3c1"), fwd: hex("#ff7b72"), up: hex("#7ee787"), side: hex("#79c0ff"), hinge: hex("#ffd166"), short: hex("#ff9e64"), long: hex("#6cb2ff"), rest: hex("#e8e8e8"),
    ok: hex("#4cc38a"), warn: hex("#f0b13c"), fail: hex("#ff4d4d"), hair: hex("#c4b5fd") };
  // Colour scales: value -> colour, with the limits of the checks as corner points.
  const SCALES = {
    stretch: { title: "Skin stretch", stops: [[1, "#8c8f96"], [1.3, "#b9a978"], [1.6, "#ffcf4a"], [2.2, "#ff5b4a"], [3.2, "#b3105a"]], ends: ["not stretched", "3.2 times"], unit: "times" },
    squeeze: { title: "Skin squeezed together", stops: [[1, "#8c8f96"], [1.5, "#86a9c9"], [2, "#59b7ff"], [4, "#3a5bff"], [7, "#7a1fd1"]], ends: ["not squeezed", "7 times"], unit: "times" },
    shapes: { title: "Moved by corrective shapes", stops: [[0, "#8c8f96"], [5, "#7fb7a4"], [20, "#4cc38a"], [60, "#f0b13c"], [150, "#ff5b4a"]], ends: ["0 mm", "150 mm"], unit: "mm" },
    apart: { title: "Difference between the two", stops: [[0, "#8c8f96"], [2, "#7f9fd1"], [10, "#59b7ff"], [30, "#f0b13c"], [80, "#ff5b4a"]], ends: ["0 mm", "80 mm"], unit: "mm" },
  };
  for (const s of Object.values(SCALES)) s.rgb = s.stops.map(([v, c]) => [v, hex(c)]);
  function colour(scale, v) { const q = SCALES[scale].rgb; if (v <= q[0][0]) return q[0][1]; for (let k = 1; k < q.length; k++) if (v <= q[k][0]) return mix(q[k - 1][1], q[k][1], (v - q[k - 1][0]) / (q[k][0] - q[k - 1][0])); return q[q.length - 1][1]; }
  function regionColour(i) { const h = (i * 0.618034) % 1 * 6, s = 0.5, v = 0.92 - 0.16 * (i % 3), f = n => { const k = (n + h) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); }; return [f(5), f(3), f(1)]; }

  class Inspection {
    constructor(j) {
      if (j.format !== "hgpt.inspection/1") throw new Error("this .json is not an inspection file of this viewer");
      Object.assign(this, j); const m = j.muscles;
      if (m) this.paths = new Int16Array(bytes(m.data));
      if (j.regions) this.label = new Uint8Array(bytes(j.regions.label));
      if (j.muscle_regions) this.under = new Uint8Array(bytes(j.muscle_regions.label));
      if (j.source) { this.exported = new Float32Array(bytes(j.source.exported)); this.solved = j.source.solved ? new Float32Array(bytes(j.source.solved)) : null; }
      this.marks = {}; for (const q of j.landmarks) this.marks[q.id] = q;
    }
    pose(f) { return this.pose_of_frame[Math.max(0, Math.min(this.frames - 1, Math.round(f)))]; }
    phase(f) { return this.phases.find(p => f >= p.from && f < p.to + 1) || null; }
  }
  const line = (L, a, b, c, al = 1) => { L.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2], al); };
  const point = (P, a, c, size = 9, al = 1) => { P.push(a[0], a[1], a[2], c[0], c[1], c[2], al, size); };
  const add = (a, d, k) => [a[0] + d[0] * k, a[1] + d[1] * k, a[2] + d[2] * k];

  function mark(model, insp, id) { const q = insp && insp.marks[id]; return q && model.id[q.bone] !== undefined ? model.at(model.id[q.bone], q.at) : null; }
  // Everything switched on, at the moment the model shows now.
  function build(model, insp, on, extra = {}) {
    const L = [], P = [], at = q => model.id[q.bone] !== undefined ? model.at(model.id[q.bone], q.at) : null, f = model.frame;
    if (on.has("rig")) { const s = model.json.skins && model.json.skins[0]; if (s) { const J = new Set(s.joints); for (const n of s.joints) { const p = model.parent[n], a = model.at(n, [0, 0, 0]); if (J.has(p)) line(L, model.at(p, [0, 0, 0]), a, C.rig, 0.8); point(P, a, C.rig, 5, 0.9); } } }
    if (insp) {
      if (on.has("skeleton")) for (const o of insp.outlines) for (const row of o.lines) for (let k = 1; k < row.length; k++) { const a = at(row[k - 1]), b = at(row[k]); if (a && b) line(L, a, b, C.bone); }
      if (on.has("landmarks")) for (const q of insp.landmarks) { const a = at(q); if (a) point(P, a, C.mark, 9); }
      if (on.has("axes")) for (const q of insp.axes) { const n = model.id[q.bone]; if (n === undefined) continue; const o = model.at(n, q.at); if (q.line) { const d = model.along(n, q.line); line(L, add(o, d, -0.07), add(o, d, 0.07), C.hinge); } else q.dirs.forEach((d, k) => line(L, o, add(o, model.along(n, d), 0.06), [C.fwd, C.up, C.side][k])); }
      if (on.has("ribs") && insp.ribs && model.id[insp.ribs.bone] !== undefined) { const n = model.id[insp.ribs.bone], R = insp.ribs.rings.map(r => r.map(p => model.at(n, p))); R.forEach((r, i) => r.forEach((p, k) => { line(L, p, r[(k + 1) % r.length], C.rib, 0.8); if (i && k % 5 === 0) line(L, p, R[i - 1][k], C.rib, 0.5); })); }
      if (on.has("muscles") && insp.paths) { const M = insp.muscles, n = M.count * 3, i0 = Math.floor(f), u = f - i0, a = insp.pose(i0) * n, b = insp.pose(Math.min(i0 + 1, insp.frames - 1)) * n, X = k => [0, 1, 2].map(c => ((1 - u) * insp.paths[a + k * 3 + c] + u * insp.paths[b + k * 3 + c]) * M.unit); let k = 0;
        M.items.forEach((q, m) => { const r = M.relative_length[insp.pose(f)][m], c = r < 1 ? mix(C.rest, C.short, Math.min((1 - r) / 0.35, 1)) : mix(C.rest, C.long, Math.min((r - 1) / 0.5, 1)); for (let e = 0; e < q.fibres; e++) { let p = X(k++); for (let s = 1; s < q.points; s++) { const z = X(k++); line(L, p, z, c); p = z; } } }); }
      if (on.has("contacts")) {
        const body = model.meshes.find(d => insp.source && d.name === insp.source.mesh), rep = body && H.links(body).rep, kinds = { "touching the handle": C.ok, "pressed in 2 to 4 mm": C.warn, "too deep": C.fail };
        if (rep) for (const c of insp.contacts[insp.pose(f)]) for (const v of c.vertices) { const i = rep[v]; if (i >= 0) point(P, [body.P[i * 3], body.P[i * 3 + 1], body.P[i * 3 + 2]], kinds[c.kind], 6); }
        for (const r of insp.checks) if (r.points && r.frame !== null && insp.pose(r.frame) === insp.pose(f)) for (const p of r.points) point(P, p, C.fail, 7);
      }
    }
    if (on.has("normals")) for (const d of model.meshes) { if (!d.N || !d.skin) continue; const st = Math.max(1, Math.round(d.count / 4500)); for (let v = 0; v < d.count; v += st) { const a = [d.P[v * 3], d.P[v * 3 + 1], d.P[v * 3 + 2]], n = [d.N[v * 3], d.N[v * 3 + 1], d.N[v * 3 + 2]]; line(L, a, add(a, n, 0.012), C.hair, 0.9); } }
    const chosen = extra.highlight || []; for (const p of chosen) point(P, p, C.fail, chosen.length > 6 ? 8 : 15);
    return { lines: L, points: P };
  }
  // Skin colours for one question. Returns {mesh, rgba, text, scale, worst} or null.
  function heat(kind, model, insp, other) {
    const d = model.meshes.filter(q => q.skin).sort((a, b) => b.count - a.count)[0]; if (!d) return null;
    const out = new Uint8Array(d.count * 4), put = (v, c, a = 255) => { out[v * 4] = c[0] * 255; out[v * 4 + 1] = c[1] * 255; out[v * 4 + 2] = c[2] * 255; out[v * 4 + 3] = a; };
    if (kind === "muscles") { if (!insp || !insp.under || insp.muscle_regions.mesh !== d.name) return null; for (let v = 0; v < d.count; v++) { const k = insp.under[d.vid[v]]; put(v, k ? regionColour(k) : [0.3, 0.31, 0.34]); } return { mesh: d, rgba: out, title: "Muscles under the skin", text: "Tap the body to read a muscle's name. Calculated from the muscle paths, not from a scan." }; }
    if (kind === "regions") { if (!insp || !insp.label || insp.regions.mesh !== d.name) return null; for (let v = 0; v < d.count; v++) put(v, regionColour(insp.label[d.vid[v]])); return { mesh: d, rgba: out, title: "Body regions", text: "Tap the body to read a region's name." }; }
    let r = null;
    if (kind === "stretch" || kind === "squeeze") r = H.strain(d, kind === "squeeze");
    else if (kind === "shapes") r = H.shapes(model, d);
    else if (kind === "apart") { const q = other && other.meshes.find(z => z.name === d.name) || (other && other.meshes.filter(z => z.skin).sort((a, b) => b.count - a.count)[0]), why = q ? H.comparable(d, q) : "Open a second exercise under Compare first."; if (why) return { mesh: d, rgba: out, title: SCALES.apart.title, text: why }; r = H.apart(d, q); }
    if (!r) return null;
    for (let v = 0; v < d.count; v++) put(v, colour(kind, r.values[v]));
    return { mesh: d, rgba: out, title: SCALES[kind].title, scale: SCALES[kind], worst: r.worst, at: r.at, weights: r.weights, share: r.share };
  }
  // Largest distance between the shown surface and the stored source vertices at a whole frame, in millimetres.
  function source(model, insp) {
    if (!insp || !insp.source) return null; const d = model.meshes.find(q => q.name === insp.source.mesh); if (!d) return null;
    const rep = H.links(d).rep, S = insp.source.vertices, o = insp.pose(model.frame) * S.length * 3, far = A => { let w = 0; for (let k = 0; k < S.length; k++) { const i = rep[S[k]]; if (i < 0) continue; w = Math.max(w, Math.hypot(d.P[i * 3] - A[o + k * 3], d.P[i * 3 + 1] - A[o + k * 3 + 1], d.P[i * 3 + 2] - A[o + k * 3 + 2])); } return w * 1000; };
    return { points: S.length, of: insp.source.of, exported: far(insp.exported), solved: insp.solved ? far(insp.solved) : null, whole: Math.abs(model.frame - Math.round(model.frame)) < 1e-6 };
  }
  Object.assign(H, { Inspection, overlays: build, heat, source, mark, SCALES, regionColour });
})(globalThis.HGPT);
