"use strict";
// One file per person, one small file per exercise (written by hgpt_engine/shared.py): unpacks them and puts them together again.
// No page, no graphics, no network: the same code runs in the viewer, in the app player and in the tests.
globalThis.HGPT = globalThis.HGPT || {};
(function (H) {
  const KIND = { 1: Uint8Array, 2: Uint16Array, 4: Uint32Array };

  // ------------------------------------------------------------------ unpacking
  const LB = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258], LX = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
  const DB = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577], ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];
  function book(len) {                                           // canonical code: how many codes of each length, and the symbols in their order
    const count = new Uint16Array(16), at = new Uint16Array(16), sym = new Uint16Array(len.length);
    for (const l of len) count[l]++; count[0] = 0;
    for (let l = 1; l < 15; l++) at[l + 1] = at[l] + count[l];
    for (let s = 0; s < len.length; s++) if (len[s]) sym[at[len[s]]++] = s;
    return { count, sym };
  }
  // RFC 1951, for browsers that have no unpacker of their own
  function inflateHere(src, size) {
    const bad = () => { throw new Error("the packed file is damaged"); };
    let out = new Uint8Array(size || Math.max(1024, src.length * 4)), n = 0, p = 0, hold = 0, have = 0;
    const room = k => { if (n + k > out.length) { const o = new Uint8Array(Math.max(out.length * 2, n + k)); o.set(out); out = o; } };
    const bits = k => { while (have < k) { if (p >= src.length) bad(); hold |= src[p++] << have; have += 8; } const v = hold & ((1 << k) - 1); hold >>>= k; have -= k; return v; };
    const next = b => { let code = 0, first = 0, i = 0; for (let l = 1; l < 16; l++) { code |= bits(1); const c = b.count[l]; if (code - c < first) return b.sym[i + code - first]; i += c; first = (first + c) << 1; code <<= 1; } return bad(); };
    let fixed = null;
    for (let last = 0; !last;) {
      last = bits(1); const kind = bits(2);
      if (kind === 0) {
        hold = have = 0; const k = src[p] | src[p + 1] << 8; if ((k ^ (src[p + 2] | src[p + 3] << 8)) !== 0xFFFF || p + 4 + k > src.length) bad();
        room(k); out.set(src.subarray(p + 4, p + 4 + k), n); n += k; p += 4 + k; continue;
      }
      let a, d;
      if (kind === 1) { fixed = fixed || [book([...Array(288)].map((_, i) => i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8)), book(Array(30).fill(5))]; [a, d] = fixed; }
      else if (kind === 2) {
        const nl = bits(5) + 257, nd = bits(5) + 1, nc = bits(4) + 4, c = Array(19).fill(0), len = []; for (let i = 0; i < nc; i++) c[ORDER[i]] = bits(3);
        const b = book(c);
        while (len.length < nl + nd) { const s = next(b); if (s < 16) len.push(s); else { const v = s === 16 ? len[len.length - 1] : 0; if (v === undefined) bad(); for (let k = s === 16 ? 3 + bits(2) : s === 17 ? 3 + bits(3) : 11 + bits(7); k > 0; k--) len.push(v); } }
        a = book(len.slice(0, nl)); d = book(len.slice(nl, nl + nd));
      } else bad();
      for (;;) {
        let s = next(a);
        if (s < 256) { room(1); out[n++] = s; } else if (s === 256) break;
        else { s -= 257; if (s > 28) bad(); const k = LB[s] + bits(LX[s]), e = next(d); if (e > 29) bad(); const far = DB[e] + bits(e < 2 ? 0 : (e >> 1) - 1); if (far > n) bad(); room(k); for (let i = 0; i < k; i++, n++) out[n] = out[n - far]; }
      }
    }
    return out.subarray(0, n);
  }
  let own = null;                                                // does this browser unpack by itself?
  async function inflate(u, size) {
    if (own === null) try { new DecompressionStream("deflate-raw"); own = true; } catch (e) { own = false; }
    if (!own || H.plainInflate) return inflateHere(u, size);
    try { return new Uint8Array(await new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer()); } catch (e) { throw new Error("the packed file is damaged"); }
  }
  const packed = b => b.byteLength >= 12 && new DataView(b).getUint32(0) === 0x4847504B;        // "HGPK"
  // {json, bin} of a file, packed or not
  async function open(buffer) {
    if (!packed(buffer)) return H.parse(buffer);
    const dv = new DataView(buffer), n = dv.getUint32(8, true);
    if (dv.getUint32(4, true) !== 1) throw new Error("this file was packed in a newer way than this player knows");
    const top = JSON.parse(new TextDecoder().decode(await inflate(new Uint8Array(buffer, 12, n)))), json = top.json, bin = new Uint8Array(json.buffers[0].byteLength);
    let o = 12 + n;
    for (let i = 0; i < top.views.length; i++) {
      const [way, size, per, m] = top.views[i], v = json.bufferViews[i], at = v.byteOffset || 0, x = way === 3 ? new Uint8Array(buffer, o, m) : await inflate(new Uint8Array(buffer, o, m), v.byteLength); o += m;
      if (x.length !== v.byteLength) throw new Error("the packed file is damaged");
      if (way !== 1 && way !== 2) { bin.set(x, at); continue; }
      const w = way === 1 ? size : size * per, rows = x.length / w;       // first bytes of all numbers, then the second bytes, ...
      for (let c = 0, q = 0; c < w; c++) for (let r = at + c, e = at + x.length; r < e; r += w) bin[r] = x[q++];
      if (way === 2) { const d = new KIND[size](bin.buffer, at, rows * per); for (let k = per; k < d.length; k++) d[k] += d[k - per]; }      // every point was written as the step from the one before
    }
    return { json, bin: bin.buffer };
  }

  // ------------------------------------------------------------------ person and exercise
  const kindOf = f => { const e = f.json.asset && f.json.asset.extras; return f.json.hgpt ? "exercise" : e && e.format === "hgpt.person/1" ? "person" : "whole"; };
  const names = m => { const n = (m.primitives[0].targets || []).length, g = (m.extras && m.extras.targetNames) || []; return Array.from({ length: n }, (_, k) => g[k] || "SHAPE_" + String(k + 1).padStart(2, "0")); };
  // The whole exercise as {json, bin}. Shapes the person has and the exercise knows nothing of stay at rest.
  function join(person, exercise) {
    const p = person.json, e = exercise.json, x = e.hgpt;
    if (kindOf(exercise) !== "exercise") throw new Error("this is not an exercise file");
    if (x.person.fingerprint !== ((p.asset.extras || {}).fingerprint)) throw new Error("this exercise was made for another person, or for another version of this one");
    const copy = v => v === undefined ? undefined : JSON.parse(JSON.stringify(v)), up = n => n + 3 & ~3, a = up(person.bin.byteLength), b = up(exercise.bin.byteLength), more = [];
    const nA = p.accessors.length, nV = p.bufferViews.length, size = { m: (p.materials || []).length, t: (p.textures || []).length, i: (p.images || []).length, s: (p.samplers || []).length };
    const j = { asset: copy(e.asset), accessors: copy(p.accessors), bufferViews: copy(p.bufferViews), nodes: copy(p.nodes), scene: 0, scenes: copy(p.scenes), skins: copy(p.skins), meshes: copy(p.meshes), animations: [] };
    delete j.asset.extras.format;
    for (const v of copy(e.bufferViews)) { v.byteOffset = (v.byteOffset || 0) + a; j.bufferViews.push(v); }
    for (const c of copy(e.accessors)) { if (c.bufferView !== undefined) c.bufferView += nV; if (c.sparse) { c.sparse.indices.bufferView += nV; c.sparse.values.bufferView += nV; } j.accessors.push(c); }
    const images = q => { for (const k of Object.keys(q)) if (q[k] && typeof q[k] === "object") { if (/Texture$/.test(k) && q[k].index !== undefined) q[k].index += size.t; images(q[k]); } };
    const list = (k, change) => { const q = [...copy(p[k] || []), ...copy(e[k] || []).map(v => (change(v), v))]; if (q.length) j[k] = q; };
    list("materials", images); list("textures", v => { v.source += size.i; if (v.sampler !== undefined) v.sampler += size.s; }); list("images", v => { v.bufferView += nV; }); list("samplers", () => {});
    const shift = t => Object.fromEntries(Object.entries(t).map(([k, v]) => [k, v + nA])), at = {}, order = {};
    p.nodes.forEach((n, i) => {
      at[n.name] = i; if (n.mesh === undefined) return;
      const m = j.meshes[n.mesh], mine = names(m), his = x.shapes[n.name]; order[n.name] = [...(his ? his.names : []), ...mine];
      if (his) m.primitives.forEach((q, k) => { q.targets = [...his.primitives[k].map(shift), ...(q.targets || [])]; });
      if (order[n.name].length) { m.weights = order[n.name].map(() => 0); m.extras = { targetNames: order[n.name] }; }
    });
    const nN = j.nodes.length, nM = j.meshes.length;
    for (const m of copy(e.meshes || [])) { for (const q of m.primitives) { q.attributes = shift(q.attributes); if (q.indices !== undefined) q.indices += nA; if (q.material !== undefined) q.material += size.m; if (q.targets) q.targets = q.targets.map(shift); } j.meshes.push(m); }
    for (const n of copy(e.nodes || [])) { if (n.children) n.children = n.children.map(c => c + nN); if (n.mesh !== undefined) n.mesh += nM; at[n.name] = j.nodes.length; j.nodes.push(n); }
    for (const h of x.holds) { if (h.parent === null) j.scenes[0].nodes.push(h.node + nN); else { const n = j.nodes[at[h.parent]]; n.children = [...(n.children || []), h.node + nN]; } }
    // strength curves: one column per shape, in the order of the joined surface
    const columns = (s, have, want) => {
      const v = H.readAccessor(e, exercise.bin, s.output), rows = v.length / have.length, w = new Float32Array(rows * want.length);
      want.forEach((n, k) => { const c = have.indexOf(n); if (c >= 0) for (let r = 0; r < rows; r++) w[r * want.length + k] = v[r * have.length + c]; });
      const o = a + b + more.reduce((q, m) => q + m.byteLength, 0); more.push(w); j.bufferViews.push({ buffer: 0, byteOffset: o, byteLength: w.byteLength }); return j.accessors.push({ bufferView: j.bufferViews.length - 1, componentType: 5126, count: w.length, type: "SCALAR" }) - 1;
    };
    for (const an of e.animations || []) {
      const q = { ...copy(an), samplers: [], channels: [] };
      for (const c of an.channels) {
        const s = an.samplers[c.sampler], n = c.target.name, k = c.target.path; if (at[n] === undefined) throw new Error("the exercise moves " + n + ", which this person does not have");
        const other = k === "weights" && x.strengths[n].join("\n") !== order[n].join("\n");
        q.samplers.push({ ...s, input: s.input + nA, output: other ? columns(s, x.strengths[n], order[n]) : s.output + nA }); q.channels.push({ sampler: q.samplers.length - 1, target: { node: at[n], path: k } });
      }
      j.animations.push(q);
    }
    for (const k of ["extensionsUsed", "extensionsRequired"]) { const q = [...new Set([...(p[k] || []), ...(e[k] || [])])].sort(); if (q.length) j[k] = q; }
    const bin = new Uint8Array(a + b + more.reduce((q, m) => q + m.byteLength, 0)); bin.set(new Uint8Array(person.bin), 0); bin.set(new Uint8Array(exercise.bin), a); let o = a + b; for (const m of more) { bin.set(new Uint8Array(m.buffer), o); o += m.byteLength; }
    j.buffers = [{ byteLength: bin.length }];
    return { json: j, bin: bin.buffer };
  }
  // {json, bin} as one ordinary .glb file, for every other player
  function glb({ json, bin }) {
    const s = new TextEncoder().encode(JSON.stringify(json)), a = s.length + 3 & ~3, b = bin.byteLength + 3 & ~3, out = new Uint8Array(28 + a + b), dv = new DataView(out.buffer);
    [0x46546C67, 2, out.length, a, 0x4E4F534A].forEach((v, k) => dv.setUint32(4 * k, v, true)); out.fill(32, 20, 20 + a); out.set(s, 20); dv.setUint32(20 + a, b, true); dv.setUint32(24 + a, 0x004E4942, true); out.set(new Uint8Array(bin), 28 + a);
    return out.buffer;
  }
  // Any number of files as they were read -> every whole exercise in them: [{name, file}]. A person goes with each exercise made for it.
  async function gather(files) {
    const all = []; for (const f of files) { const q = await open(f.buffer); all.push({ name: f.name, file: q, kind: kindOf(q) }); }
    const persons = all.filter(f => f.kind === "person"), out = [];
    for (const f of all) {
      if (f.kind === "whole") out.push(f);
      if (f.kind === "exercise") { const mark = f.file.json.hgpt.person.fingerprint, p = persons.find(q => q.file.json.asset.extras.fingerprint === mark); if (!p) throw new Error(persons.length ? "this exercise was made for another person, or for another version of this one" : "please choose the person's file together with the exercise"); out.push({ name: f.name, file: join(p.file, f.file) }); }
    }
    if (!out.length) for (const p of persons) out.push(p);       // a person alone: simply standing
    return out.map(({ name, file }) => ({ name, file }));
  }
  H.shared = { open, join, glb, gather, kindOf, packed, inflateHere };
})(globalThis.HGPT);
