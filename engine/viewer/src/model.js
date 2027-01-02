"use strict";
// Reads a .glb file and evaluates it at any moment. No page and no graphics here: the same code runs in the viewer and in its tests.
globalThis.HGPT = globalThis.HGPT || {};
(function (H) {
  const TYPE = { 5120: Int8Array, 5121: Uint8Array, 5122: Int16Array, 5123: Uint16Array, 5125: Uint32Array, 5126: Float32Array };
  const FULL = { 5120: 127, 5121: 255, 5122: 32767, 5123: 65535 }, COMP = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };

  function parse(buf) {
    const dv = new DataView(buf);
    if (buf.byteLength < 20 || dv.getUint32(0, true) !== 0x46546C67) throw new Error("this is not a .glb file");
    let o = 12, json = null, bin = new ArrayBuffer(0);
    while (o + 8 <= buf.byteLength) {
      const n = dv.getUint32(o, true), k = dv.getUint32(o + 4, true);
      if (k === 0x4E4F534A) json = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, o + 8, n)));
      else if (k === 0x004E4942) bin = buf.slice(o + 8, o + 8 + n);
      o += 8 + n;
    }
    if (!json) throw new Error("the file holds no model");
    return { json, bin };
  }
  function raw(j, bin, view, off, count, type) {
    const o = (j.bufferViews[view].byteOffset || 0) + off, T = TYPE[type];
    return new T(bin.slice(o, o + count * T.BYTES_PER_ELEMENT));
  }
  // Plain numbers of an accessor; {index, values} for one that is zero almost everywhere (corrective shapes).
  function read(j, bin, i, keepSparse) {
    const a = j.accessors[i], nc = COMP[a.type], n = a.count * nc, T = TYPE[a.componentType];
    const plain = v => { if (!a.normalized || !FULL[a.componentType]) return v; const q = FULL[a.componentType], f = new Float32Array(v.length); for (let k = 0; k < v.length; k++) f[k] = Math.max(v[k] / q, -1); return f; };      // shorter numbers that stand for -1..1 or 0..1
    if (a.sparse && a.bufferView === undefined && keepSparse) { const [ix, v] = sparse(j, bin, a.sparse, nc, a.componentType); return { index: Uint32Array.from(ix), values: plain(v) }; }
    let out = new T(n);
    if (a.bufferView !== undefined) {
      const st = j.bufferViews[a.bufferView].byteStride || 0, size = nc * T.BYTES_PER_ELEMENT;
      if (st && st !== size) for (let e = 0; e < a.count; e++) out.set(raw(j, bin, a.bufferView, (a.byteOffset || 0) + e * st, nc, a.componentType), e * nc);
      else out = raw(j, bin, a.bufferView, a.byteOffset || 0, n, a.componentType);
    }
    out = plain(out);
    if (a.sparse) { const [ix, w] = sparse(j, bin, a.sparse, nc, a.componentType), v = plain(w); for (let k = 0; k < ix.length; k++) for (let c = 0; c < nc; c++) out[ix[k] * nc + c] = v[k * nc + c]; }
    return out;
  }
  function sparse(j, bin, s, nc = 3, type = 5126) {
    return [raw(j, bin, s.indices.bufferView, s.indices.byteOffset || 0, s.count, s.indices.componentType), raw(j, bin, s.values.bufferView, s.values.byteOffset || 0, s.count * nc, type)];
  }
  function shape(j, bin, i) {                                    // a corrective shape as the vertices it moves
    const q = read(j, bin, i, true);
    if (q.index) return q;
    const ix = []; for (let v = 0; v < q.length / 3; v++) if (q[v * 3] || q[v * 3 + 1] || q[v * 3 + 2]) ix.push(v);
    const values = new Float32Array(ix.length * 3); ix.forEach((v, k) => values.set(q.subarray(v * 3, v * 3 + 3), k * 3));
    return { index: Uint32Array.from(ix), values };
  }
  function turn(q, o) {                                          // quaternion x y z w to a column-major 3x3 in a 4x4
    const n = 1 / Math.hypot(q[0], q[1], q[2], q[3]), x = q[0] * n, y = q[1] * n, z = q[2] * n, w = q[3] * n;
    o[0] = 1 - 2 * (y * y + z * z); o[1] = 2 * (x * y + z * w); o[2] = 2 * (x * z - y * w);
    o[4] = 2 * (x * y - z * w); o[5] = 1 - 2 * (x * x + z * z); o[6] = 2 * (y * z + x * w);
    o[8] = 2 * (x * z + y * w); o[9] = 2 * (y * z - x * w); o[10] = 1 - 2 * (x * x + y * y);
    return o;
  }
  function between(v, a, b, u, out) {                            // the short way round on the sphere, as every glTF player does it
    let d = 0, s = 1; for (let k = 0; k < 4; k++) d += v[a + k] * v[b + k];
    if (d < 0) { d = -d; s = -1; }
    let p = 1 - u, q = u;
    if (d < 0.9995) { const th = Math.acos(d), h = Math.sin(th); p = Math.sin((1 - u) * th) / h; q = Math.sin(u * th) / h; }
    for (let k = 0; k < 4; k++) out[k] = p * v[a + k] + q * s * v[b + k];
    return out;
  }
  function mul(a, ao, b, bo, o, oo) {                            // o = a * b, column-major 4x4
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o[oo + c * 4 + r] = a[ao + r] * b[bo + c * 4] + a[ao + 4 + r] * b[bo + c * 4 + 1] + a[ao + 8 + r] * b[bo + c * 4 + 2] + a[ao + 12 + r] * b[bo + c * 4 + 3];
  }

  // The rack mask stays fixed. Original skin and expression tracks remain
  // separate from the alternate arm and equipment transforms.
  function pressTransfer(model, spec) {
    if (spec.version !== 1 || spec.chains.length !== 2) throw Error("Unsupported press transfer");
    const original = model.curves, variant = original.slice();
    for (const track of spec.curves) {
      const i = original.findIndex(c => c.node === track.node && c.path === track.path);
      if (i < 0 || !["translation","rotation"].includes(track.path)) throw Error("Invalid press curve");
      const values = read(model.json, model.bin, track.accessor);
      if (values.length !== original[i].values.length) throw Error("Invalid press sample count");
      variant[i] = {...original[i], values};
    }
    const body = model.meshes.filter(d => d.node === spec.body);
    if (!body.length || body.some(d => !d.N)) throw Error("Missing press surface");
    const count = body.reduce((sum,d)=>sum+d.count,0);
    const weld = new Uint32Array(count), before = new Float64Array(model.world.length);
    const p = new Float64Array(count*3), q = new Float64Array(p.length);
    const n = new Float64Array(p.length), m = new Float64Array(p.length);
    const smooth = v => v<=0 ? 0 : v>=1 ? 1 : v*v*(3-2*v);
    function gather() {
      let j=0;
      for (const d of body) {
        for (let i=0;i<d.P.length;i+=3) {
          const a=3*weld[j++];
          p[a]=d.P[i]; p[a+1]=d.P[i+1]; p[a+2]=d.P[i+2];
        }
      }
    }
    model.pose(0);
    const lookup=new Map();
    let offset=0;
    for (const d of body) {
      model._deform(d);
      for (let i=0;i<d.P.length;i+=3) {
        const key=d.P[i]+","+d.P[i+1]+","+d.P[i+2];
        if (!lookup.has(key)) lookup.set(key,lookup.size);
        weld[offset++]=lookup.get(key);
      }
    }
    const size=lookup.size;
    lookup.clear();
    gather();
    const point = (w,id) => w.subarray(id*16+12,id*16+15);
    const length = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
    const active=new Uint8Array(size);
    const arms=spec.chains.map(([u,f,h])=>{
      const s=point(model.world,u), e=point(model.world,f), l=length(s,e);
      const ids=[], weights=[];
      for (let k=0;k<size;k++) {
        const a=smooth((p[3*k]*Math.sign(s[0])-.60*Math.abs(s[0]))/(.45*l));
        const b=smooth((p[3*k+1]-Math.min(s[1],e[1])+.65*l)/(.35*l));
        if (a*b>0) {
          if (active[k]) throw Error("Overlapping press masks");
          active[k]=1; ids.push(k*3); weights.push(a*b);
        }
      }
      return {u,f,h,ids,weights};
    });
    function visitFaces(fn) {
      let start=0;
      for(const d of body) {
        for(let i=0;i<d.idx.length;i+=3) {
          fn(weld[start+d.idx[i]],weld[start+d.idx[i+1]],weld[start+d.idx[i+2]]);
        }
        start+=d.count;
      }
    }
    // Include the neighbours at the edge of the moving region for shading.
    const shading=active.slice(), triangles=[];
    visitFaces((a,b,c)=>{if(active[a]||active[b]||active[c]) shading[a]=shading[b]=shading[c]=1;});
    visitFaces((a,b,c)=>{if(shading[a]||shading[b]||shading[c]) triangles.push(3*a,3*b,3*c);});
    function yaw(id) {
      const i=16*id, w=model.world;
      let x=0,z=0;
      for(let a=i;a<i+12;a+=4) {x+=w[a]*before[a+2];z+=w[a+2]*before[a+2];}
      return Math.atan2(x,z);
    }
    function transport({u,f,h,ids,weights}) {
      const s=point(before,u),e=point(before,f),w=point(before,h);
      const l=length(s,e), r=length(w,e), upper=yaw(u), lower=yaw(h)-upper;
      const dx=(w[0]-e[0])/(r*r),dy=(w[1]-e[1])/(r*r),dz=(w[2]-e[2])/(r*r);
      for(let j=0;j<ids.length;j++) {
        const i=ids[j], x=p[i], y=p[i+1], z=p[i+2], weight=weights[j];
        const radius=Math.sqrt((x-s[0])**2+(y-s[1])**2+(z-s[2])**2)/l;
        const a=upper*smooth((radius-.19)/.61)*weight;
        const t=(x-e[0])*dx+(y-e[1])*dy+(z-e[2])*dz;
        const b=lower*smooth((t-.03)/.71)*smooth((radius-.54)/.36)*weight;
        const X=e[0]+Math.cos(b)*(x-e[0])+Math.sin(b)*(z-e[2])-s[0];
        const Z=e[2]-Math.sin(b)*(x-e[0])+Math.cos(b)*(z-e[2])-s[2];
        q[i]=s[0]+Math.cos(a)*X+Math.sin(a)*Z;
        q[i+2]=s[2]-Math.sin(a)*X+Math.cos(a)*Z;
      }
    }
    function area(v,out) {
      out.fill(0);
      for (let k=0;k<triangles.length;k+=3) {
        const a=triangles[k], b=triangles[k+1], c=triangles[k+2];
        const x=v[b]-v[a], y=v[b+1]-v[a+1], z=v[b+2]-v[a+2];
        const X=v[c]-v[a], Y=v[c+1]-v[a+1], Z=v[c+2]-v[a+2];
        const nx=y*Z-z*Y, ny=z*X-x*Z, nz=x*Y-y*X;
        for(let j=k;j<k+3;j++) {
          const i=triangles[j];
          out[i]+=nx; out[i+1]+=ny; out[i+2]+=nz;
        }
      }
    }
    model.curves=variant;
    return function evaluatePress(frame) {
      if (model.frame===frame) { model.pose(frame); return model.meshes; }
      model.curves=original;
      try {
        model.pose(frame); before.set(model.world);
        for(const d of body) { d.last=null; model._deform(d); }
      } finally { model.curves=variant; }
      model.pose(frame);
      for(const d of model.meshes) if(d.node!==spec.body) model._deform(d);
      gather(); q.set(p);
      for (const arm of arms) transport(arm);
      area(p,n); area(q,m);
      let index=0;
      for (const d of body) {
        for (let k=0;k<d.P.length;k+=3) {
          const id=weld[index++];
          if (!shading[id]) continue;
          const i=3*id;
          d.P[k]=q[i]; d.P[k+2]=q[i+2];
          const a=1/Math.max(1e-15,Math.sqrt(n[i]**2+n[i+1]**2+n[i+2]**2));
          const b=1/Math.max(1e-15,Math.sqrt(m[i]**2+m[i+1]**2+m[i+2]**2));
          const x=d.N[k]+m[i]*b-n[i]*a,y=d.N[k+1]+m[i+1]*b-n[i+1]*a,z=d.N[k+2]+m[i+2]*b-n[i+2]*a;
          const t=1/Math.max(1e-10,Math.sqrt(x*x+y*y+z*z));
          d.N[k]=x*t; d.N[k+1]=y*t; d.N[k+2]=z*t;
        }
      }
      model.frame=frame;
      return model.meshes;
    };
  }

  class Model {
    constructor(buffer, name = "") {
      const { json: j, bin } = buffer.json ? buffer : parse(buffer);      // a file as it was read, or one put together by shared.js
      this.name = name; this.json = j; this.bin = bin; this.extras = (j.asset && j.asset.extras) || {};
      const N = j.nodes.length, id = {};
      this.nodeNames = j.nodes.map(n => n.name || ""); this.nodeNames.forEach((n, i) => { id[n] = i; }); this.id = id;
      this.parent = new Int32Array(N).fill(-1); j.nodes.forEach((n, i) => (n.children || []).forEach(c => { this.parent[c] = i; }));
      this.order = []; const seen = new Uint8Array(N), visit = i => { if (seen[i]) return; if (this.parent[i] >= 0) visit(this.parent[i]); seen[i] = 1; this.order.push(i); };
      for (let i = 0; i < N; i++) visit(i);
      this.rest = j.nodes.map(n => { if (n.matrix) throw new Error("nodes with a fixed matrix are not supported"); return { t: n.translation || [0, 0, 0], r: n.rotation || [0, 0, 0, 1], s: n.scale || [1, 1, 1] }; });
      this.world = new Float64Array(16 * N); this.local = new Float64Array(16 * N);
      const all = j.animations || [], end = a => Math.max(0, ...a.samplers.map(s => (j.accessors[s.input].max || [0])[0])), used = new Set(), key = c => c.target.node + c.target.path;
      // some exporters write one clip per object: clips of the same length that move different things are one exercise and are played together
      const parts = all.filter((a, i) => { const ok = !i || (Math.abs(end(a) - end(all[0])) < 1e-3 && !a.channels.some(c => used.has(key(c)))); if (ok) a.channels.forEach(c => used.add(key(c))); return ok; });
      this.curves = []; this.duration = 0; let keys = 1;
      for (const an of parts) for (const c of an.channels) {
        const s = an.samplers[c.sampler], times = read(j, bin, s.input), values = read(j, bin, s.output);
        if (s.interpolation && s.interpolation !== "LINEAR" && s.interpolation !== "STEP") throw new Error(s.interpolation + " curves are not supported");
        this.curves.push({ node: c.target.node, path: c.target.path, times, values, w: values.length / times.length, step: s.interpolation === "STEP" });
        this.duration = Math.max(this.duration, times[times.length - 1]); keys = Math.max(keys, times.length);
      }
      this.frames = this.extras.frames || keys;
      this.fps = this.extras.fps || (keys > 1 && this.duration > 0 ? Math.round((keys - 1) / this.duration) : 20);
      this.weights = {}; this.meshes = [];
      j.nodes.forEach((n, i) => { if (n.mesh !== undefined) for (const p of j.meshes[n.mesh].primitives) if (p.mode === undefined || p.mode === 4) this.meshes.push(this._mesh(n, i, j.meshes[n.mesh], p)); });
      if (j.extensions?.HGPT_press_transfer) this.evaluate = pressTransfer(this,j.extensions.HGPT_press_transfer);
      this.evaluate(0);
    }
    _mesh(n, node, m, p) {
      const j = this.json, b = this.bin, at = p.attributes, pos = read(j, b, at.POSITION), count = pos.length / 3;
      const d = { node, name: n.name || m.name || "", count, pos, nor: at.NORMAL !== undefined ? read(j, b, at.NORMAL) : null, uv: at.TEXCOORD_0 !== undefined ? read(j, b, at.TEXCOORD_0) : null,
        idx: Uint32Array.from(p.indices !== undefined ? read(j, b, p.indices) : Array.from({ length: count }, (_, k) => k)), vid: null, material: p.material !== undefined ? j.materials[p.material] : null,
        base: Float32Array.from(m.weights || []), shapes: (p.targets || []).map(t => ({ p: shape(j, b, t.POSITION), n: t.NORMAL !== undefined ? shape(j, b, t.NORMAL) : null })), skin: null };
      d.numbered = at._HGPT_VID !== undefined;
      d.vid = d.numbered ? Uint32Array.from(read(j, b, at._HGPT_VID)) : Uint32Array.from({ length: count }, (_, k) => k);
      if (n.skin !== undefined) {
        const s = j.skins[n.skin];
        d.skin = { joints: s.joints, ibm: Float64Array.from(read(j, b, s.inverseBindMatrices)) };
        d.J = Uint16Array.from(read(j, b, at.JOINTS_0)); d.W = read(j, b, at.WEIGHTS_0);
      }
      d.mats = new Float64Array(16 * (d.skin ? d.skin.joints.length : 1)); d.last = null;
      d.P = new Float32Array(count * 3); d.N = d.nor ? new Float32Array(count * 3) : null; d.version = 0;
      return d;
    }
    get last() { return Math.max(this.frames - 1, 0); }
    // Everything at frame f (fractions allowed). Returns the meshes; a mesh whose bones and shapes did not change is left as it is.
    evaluate(f) {
      this.pose(f);
      for (const d of this.meshes) this._deform(d);
      this.frame = f;
      return this.meshes;
    }
    pose(f) {
      const t = Math.min(Math.max(f / this.fps, 0), this.duration || 0), N = this.rest.length, T = new Array(N), q = [0, 0, 0, 1];
      for (let i = 0; i < N; i++) T[i] = { t: this.rest[i].t, r: this.rest[i].r, s: this.rest[i].s };
      this.weights = {};
      for (const c of this.curves) {
        const ts = c.times, n = ts.length; let lo = 0, hi = n - 1;
        while (hi - lo > 1) { const m = (lo + hi) >> 1; if (ts[m] <= t) lo = m; else hi = m; }
        if (n === 1) hi = 0;
        let u = n === 1 ? 0 : Math.min(Math.max((t - ts[lo]) / (ts[hi] - ts[lo]), 0), 1); if (c.step) u = u < 1 ? 0 : 1; const a = lo * c.w, b = hi * c.w, v = c.values;
        if (c.path === "rotation") T[c.node].r = between(v, a, b, u, q.slice());
        else { const o = new Float64Array(c.w); for (let k = 0; k < c.w; k++) o[k] = v[a + k] + u * (v[b + k] - v[a + k]); if (c.path === "weights") this.weights[c.node] = o; else T[c.node][c.path === "translation" ? "t" : "s"] = o; }
      }
      const L = new Float64Array(16);
      for (const i of this.order) {
        const { t: p, r, s } = T[i]; turn(r, L);
        for (let c = 0; c < 3; c++) for (let k = 0; k < 3; k++) L[c * 4 + k] *= s[c];
        L[3] = L[7] = L[11] = 0; L[12] = p[0]; L[13] = p[1]; L[14] = p[2]; L[15] = 1;
        if (this.parent[i] >= 0) mul(this.world, 16 * this.parent[i], L, 0, this.world, 16 * i); else this.world.set(L, 16 * i);
      }
    }
    _deform(d) {
      const w = this.weights[d.node] || d.base, M = d.mats;
      if (d.skin) d.skin.joints.forEach((n, k) => mul(this.world, 16 * n, d.skin.ibm, 16 * k, M, 16 * k)); else M.set(this.world.subarray(16 * d.node, 16 * d.node + 16));
      if (d.last && d.last.w.length === w.length) {               // nothing moved: shoes and shorts cost nothing in an arm exercise
        let same = true; const Q = d.last.M; for (let k = 0; k < M.length && same; k++) same = Math.abs(M[k] - Q[k]) < 1e-12;
        for (let k = 0; k < w.length && same; k++) same = w[k] === d.last.w[k];
        if (same) return;
      }
      d.last = { M: M.slice(), w: Float64Array.from(w) }; d.version++;
      const S = d._s = d._s || new Float64Array(d.count * 3), R = d._r = d._r || (d.nor ? new Float64Array(d.count * 3) : null);
      S.set(d.pos); if (R) R.set(d.nor);
      for (let k = 0; k < d.shapes.length; k++) {
        const a = w[k] || 0; if (!a) continue;
        const { p, n } = d.shapes[k];
        for (let e = 0; e < p.index.length; e++) { const v = p.index[e] * 3; S[v] += a * p.values[e * 3]; S[v + 1] += a * p.values[e * 3 + 1]; S[v + 2] += a * p.values[e * 3 + 2]; }
        if (R && n) for (let e = 0; e < n.index.length; e++) { const v = n.index[e] * 3; R[v] += a * n.values[e * 3]; R[v + 1] += a * n.values[e * 3 + 1]; R[v + 2] += a * n.values[e * 3 + 2]; }
      }
      const P = d.P, N = d.N, J = d.J, W = d.W, B = new Float64Array(12);
      for (let v = 0, i = 0; v < d.count; v++, i += 3) {
        if (d.skin) {
          B.fill(0);
          for (let k = v * 4; k < v * 4 + 4; k++) { const a = W[k]; if (!a) continue; const m = J[k] * 16;
            B[0] += a * M[m]; B[1] += a * M[m + 1]; B[2] += a * M[m + 2]; B[3] += a * M[m + 4]; B[4] += a * M[m + 5]; B[5] += a * M[m + 6];
            B[6] += a * M[m + 8]; B[7] += a * M[m + 9]; B[8] += a * M[m + 10]; B[9] += a * M[m + 12]; B[10] += a * M[m + 13]; B[11] += a * M[m + 14]; }
        } else if (!v) { B[0] = M[0]; B[1] = M[1]; B[2] = M[2]; B[3] = M[4]; B[4] = M[5]; B[5] = M[6]; B[6] = M[8]; B[7] = M[9]; B[8] = M[10]; B[9] = M[12]; B[10] = M[13]; B[11] = M[14]; }
        const x = S[i], y = S[i + 1], z = S[i + 2];
        P[i] = B[0] * x + B[3] * y + B[6] * z + B[9]; P[i + 1] = B[1] * x + B[4] * y + B[7] * z + B[10]; P[i + 2] = B[2] * x + B[5] * y + B[8] * z + B[11];
        if (N) { const a = R[i], b = R[i + 1], c = R[i + 2], nx = B[0] * a + B[3] * b + B[6] * c, ny = B[1] * a + B[4] * b + B[7] * c, nz = B[2] * a + B[5] * b + B[8] * c, l = 1 / (Math.sqrt(nx * nx + ny * ny + nz * nz) || 1);
          N[i] = nx * l; N[i + 1] = ny * l; N[i + 2] = nz * l; }
      }
    }
    // A point given in the axes of a bone, where that bone is now.
    at(node, p, out = [0, 0, 0]) {
      const o = 16 * node, M = this.world;
      for (let k = 0; k < 3; k++) out[k] = M[o + k] * p[0] + M[o + 4 + k] * p[1] + M[o + 8 + k] * p[2] + M[o + 12 + k];
      return out;
    }
    along(node, d) { const o = 16 * node, M = this.world; return [0, 1, 2].map(k => M[o + k] * d[0] + M[o + 4 + k] * d[1] + M[o + 8 + k] * d[2]); }
    // Frames whose curves are equal show the same picture: {list: distinct frames, of: index per frame}
    distinct() {
      if (this._distinct) return this._distinct;
      const seen = new Map(), list = [], of = [];
      for (let f = 0; f < this.frames; f++) {
        const key = []; for (const c of this.curves) { const n = c.times.length, k = Math.min(f, n - 1); if (n > 2) for (let e = 0; e < c.w; e++) key.push(Math.round(c.values[k * c.w + e] * 1e7)); }
        const s = key.join(); if (!seen.has(s)) { seen.set(s, list.length); list.push(f); } of.push(seen.get(s));
      }
      return this._distinct = { list, of };
    }
    image(m) {                                                    // the picture of a material as {bytes, mime}, or null
      const t = m && m.pbrMetallicRoughness && m.pbrMetallicRoughness.baseColorTexture; if (!t) return null;
      const im = this.json.images[this.json.textures[t.index].source], v = this.json.bufferViews[im.bufferView];
      return { bytes: new Uint8Array(this.bin, v.byteOffset || 0, v.byteLength), mime: im.mimeType };
    }
  }
  H.parse = parse; H.readAccessor = read; H.Model = Model;
})(globalThis.HGPT);
