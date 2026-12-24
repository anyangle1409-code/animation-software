"use strict";
// Everything the viewer measures live from the very geometry it shows, plus the camera arithmetic. No page, no graphics.
(function (H) {
  const TINY = 1e-5;                                              // an edge shorter than 0.01 mm at rest says nothing (same rule as the engine)

  // Edges between source vertices. Copies of a vertex (texture seams) count as one.
  function links(d) {
    if (d.links) return d.links;
    const top = d.vid.reduce((a, b) => Math.max(a, b), 0) + 1, rep = new Int32Array(top).fill(-1), n = d.idx.length, key = new Float64Array(n);
    for (let v = 0; v < d.count; v++) if (rep[d.vid[v]] < 0) rep[d.vid[v]] = v;
    for (let k = 0; k < n; k += 3) for (let e = 0; e < 3; e++) { const a = d.vid[d.idx[k + e]], b = d.vid[d.idx[k + (e + 1) % 3]]; key[k + e] = Math.min(a, b) * top + Math.max(a, b); }
    key.sort();
    const A = [], B = [], L = []; let last = -1;
    for (let k = 0; k < n; k++) {
      if (key[k] === last) continue; last = key[k];
      const a = rep[Math.floor(last / top)], b = rep[last % top], l = Math.hypot(d.pos[a * 3] - d.pos[b * 3], d.pos[a * 3 + 1] - d.pos[b * 3 + 1], d.pos[a * 3 + 2] - d.pos[b * 3 + 2]);
      if (l > TINY) { A.push(a); B.push(b); L.push(l); }
    }
    return d.links = { a: Uint32Array.from(A), b: Uint32Array.from(B), rest: Float64Array.from(L), rep };
  }
  // Largest stretch (or strongest squeeze, as a factor) of the edges at every shown vertex, against the standing shape.
  function strain(d, squeeze) {
    const { a, b, rest, rep } = links(d), P = d.P, own = new Float32Array(d.count).fill(1), out = new Float32Array(d.count); let worst = 1, at = 0;
    for (let e = 0; e < a.length; e++) {
      const i = a[e], j = b[e], x = P[i * 3] - P[j * 3], y = P[i * 3 + 1] - P[j * 3 + 1], z = P[i * 3 + 2] - P[j * 3 + 2]; let r = Math.sqrt(x * x + y * y + z * z) / rest[e];
      if (squeeze) r = 1 / Math.max(r, 1e-6);
      if (r > own[i]) own[i] = r; if (r > own[j]) own[j] = r; if (r > worst) { worst = r; at = i; }
    }
    for (let v = 0; v < d.count; v++) out[v] = own[rep[d.vid[v]]];
    return { values: out, worst, at };
  }
  // How far the corrective shapes move every vertex now, in millimetres.
  function shapes(model, d) {
    const S = new Float64Array(d.count * 3), w = model.weights[d.node] || d.base, out = new Float32Array(d.count); let worst = 0, at = 0;
    d.shapes.forEach(({ p }, k) => { const a = w[k] || 0; if (a) for (let e = 0; e < p.index.length; e++) for (let c = 0; c < 3; c++) S[p.index[e] * 3 + c] += a * p.values[e * 3 + c]; });
    for (let v = 0; v < d.count; v++) { out[v] = Math.hypot(S[v * 3], S[v * 3 + 1], S[v * 3 + 2]) * 1000; if (out[v] > worst) { worst = out[v]; at = v; } }
    return { values: out, worst, at, weights: Array.from(w) };
  }
  // Why two bodies must not be compared point by point; "" when they may. Both files have to number their points, and equal numbers have to mean equal places of the standing shape.
  function comparable(d, q) {
    if (!d.numbered || !q.numbered) return "One of the two files does not say which point is which, so the distance cannot be measured. Side by side, wipe and overlay still work.";
    if (d.pair && d.pair.q === q) return d.pair.why;
    const own = new Map(); for (let v = 0; v < q.count; v++) own.set(q.vid[v], v);
    let near = 0; for (let v = 0; v < d.count; v++) { const o = own.get(d.vid[v]); if (o !== undefined && Math.hypot(d.pos[v * 3] - q.pos[o * 3], d.pos[v * 3 + 1] - q.pos[o * 3 + 1], d.pos[v * 3 + 2] - q.pos[o * 3 + 2]) < 0.03) near++; }
    d.pair = { q, why: near > 0.95 * d.count ? "" : "The two files show different models, so the distance cannot be measured point by point. Side by side, wipe and overlay still work." };
    return d.pair.why;
  }
  // Distance between two versions of the same body, vertex by vertex (same source numbers), in millimetres.
  function apart(d, q) {
    const n = Math.max(d.vid.reduce((a, b) => Math.max(a, b), 0), q.vid.reduce((a, b) => Math.max(a, b), 0)) + 1, at2 = new Int32Array(n).fill(-1), out = new Float32Array(d.count); let worst = 0, at = 0, both = 0;
    for (let v = 0; v < q.count; v++) at2[q.vid[v]] = v;
    for (let v = 0; v < d.count; v++) { const o = at2[d.vid[v]]; if (o < 0) continue; both++; out[v] = Math.hypot(d.P[v * 3] - q.P[o * 3], d.P[v * 3 + 1] - q.P[o * 3 + 1], d.P[v * 3 + 2] - q.P[o * 3 + 2]) * 1000; if (out[v] > worst) { worst = out[v]; at = v; } }
    return { values: out, worst, at, share: both / d.count };
  }

  // ---------------------------------------------------------------- camera
  const DIRS = (() => { const n = 72, o = []; for (let i = 0; i < n; i++) { const y = 1 - 2 * (i + 0.5) / n, r = Math.sqrt(1 - y * y), a = i * 2.399963229728653; o.push([r * Math.cos(a), y, r * Math.sin(a)]); } return o; })();
  // Outermost points of everything visible, over every different frame of the exercise.
  function outline(model) {
    const pts = [], keep = model.frame;
    for (const f of model.distinct().list) {
      const best = new Float64Array(DIRS.length).fill(-1e9), at = DIRS.map(() => null);
      for (const d of model.evaluate(f)) for (let i = 0; i < d.P.length; i += 3) { const x = d.P[i], y = d.P[i + 1], z = d.P[i + 2];
        for (let k = 0; k < DIRS.length; k++) { const q = DIRS[k], s = q[0] * x + q[1] * y + q[2] * z; if (s > best[k]) { best[k] = s; at[k] = [x, y, z]; } } }
      pts.push(...at.filter(Boolean));
    }
    model.evaluate(keep);
    return pts;
  }
  function basis(yaw, pitch) {                                     // right, up and into the picture, for a camera placed at (yaw, pitch) around the model
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    return { r: [cy, 0, -sy], u: [-sy * sp, cp, -cy * sp], f: [-sy * cp, -sp, -cy * cp] };
  }
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  // Closest camera that shows all points with a margin: exact, one pass, no guessing.
  function fit(points, yaw, pitch, fovy, aspect, margin = 0.05) {
    const { r, u, f } = basis(yaw, pitch), ty = Math.tan(fovy / 2) * (1 - margin), tx = Math.tan(fovy / 2) * aspect * (1 - margin);
    let a = -1e9, b = -1e9, c = -1e9, d = -1e9, near = 1e9, far = -1e9;
    for (const p of points) { const x = dot(p, r), y = dot(p, u), z = dot(p, f);
      a = Math.max(a, x - z * tx); b = Math.max(b, -x - z * tx); c = Math.max(c, y - z * ty); d = Math.max(d, -y - z * ty); near = Math.min(near, z); far = Math.max(far, z); }
    const ez = Math.min(-(a + b) / (2 * tx), -(c + d) / (2 * ty), near - 0.05), cx = (a - b) / 2, cy = (c - d) / 2, mid = (near + far) / 2;
    return { yaw, pitch, dist: mid - ez, target: [0, 1, 2].map(k => r[k] * cx + u[k] * cy + f[k] * mid) };
  }
  function eye(cam) { const { f } = basis(cam.yaw, cam.pitch); return [0, 1, 2].map(k => cam.target[k] - f[k] * cam.dist); }
  function viewProjection(cam, fovy, aspect, near = 0.02, far = 40) {
    const { r, u, f } = basis(cam.yaw, cam.pitch), e = eye(cam), t = 1 / Math.tan(fovy / 2), A = (far + near) / (near - far), B = 2 * far * near / (near - far), o = new Float32Array(16);
    const zc = [-f[0], -f[1], -f[2]], X = -dot(r, e), Y = -dot(u, e), Z = -dot(zc, e);
    for (let c = 0; c < 3; c++) { o[c * 4] = t / aspect * r[c]; o[c * 4 + 1] = t * u[c]; o[c * 4 + 2] = A * zc[c]; o[c * 4 + 3] = -zc[c]; }
    o[12] = t / aspect * X; o[13] = t * Y; o[14] = A * Z + B; o[15] = -Z;
    return o;
  }
  Object.assign(H, { links, strain, shapes, comparable, apart, outline, fit, eye, viewProjection, basis });
})(globalThis.HGPT);
