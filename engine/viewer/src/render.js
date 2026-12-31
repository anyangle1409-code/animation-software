"use strict";
// Draws models and overlays with WebGL2. First-party, no library. The vertex buffers hold exactly what model.js computed.
(function (H) {
  const MESH_VS = `#version 300 es
layout(location=0) in vec3 aPos; layout(location=1) in vec3 aNor; layout(location=2) in vec2 aUv; layout(location=3) in vec4 aCol;
uniform mat4 uVP; out vec3 vN, vP; out vec2 vUv; out vec4 vCol;
void main(){ vN = aNor; vP = aPos; vUv = aUv; vCol = aCol; gl_Position = uVP * vec4(aPos, 1.0); }`;
  const MESH_FS = `#version 300 es
precision highp float; in vec3 vN, vP; in vec2 vUv; in vec4 vCol;
uniform vec3 uCol, uEye, uKey, uTint; uniform float uRough, uAlpha, uHeat, uTintMix; uniform bool uPic, uFlat; uniform sampler2D uTex; out vec4 o;
void main(){
  vec3 v = normalize(uEye - vP), n = uFlat ? normalize(cross(dFdx(vP), dFdy(vP))) : normalize(vN);
  if (dot(n, v) < 0.0) n = uFlat ? -n : normalize(n - 1.05 * dot(n, v) * v);
  vec3 c = uCol; float gloss = 1.0; if (uPic) { vec4 t = texture(uTex, vUv); c = pow(t.rgb, vec3(2.2)); gloss = mix(0.22, 1.0, smoothstep(0.02, 0.22, dot(c, vec3(0.33)))); }      // one roughness per picture: dark hair and cloth on it are duller than skin
  c = mix(c, uTint, uTintMix); vec3 h = pow(vCol.rgb, vec3(2.2)); c = mix(c, h, uHeat * vCol.a);
  vec3 k = normalize(uKey), f = normalize(vec3(-uKey.x, 0.25 * uKey.y, uKey.z)), sky = vec3(0.60, 0.63, 0.68), floorc = vec3(0.24, 0.21, 0.19);
  float wrap = clamp((dot(n, k) + 0.15) / 1.15, 0.0, 1.0);
  vec3 L = mix(floorc, sky, 0.5 + 0.5 * n.y) * 0.62 + vec3(1.10, 1.05, 0.98) * wrap * 1.05 + vec3(0.42, 0.47, 0.55) * max(dot(n, f), 0.0) * 0.45;
  vec3 hv = normalize(k + v); float g = mix(90.0, 8.0, uRough), s = pow(max(dot(n, hv), 0.0), g) * (1.0 - uRough) * 0.55, rim = pow(1.0 - max(dot(n, v), 0.0), 3.5) * 0.10;
  vec3 q = c * L + vec3(s) * gloss * (1.0 - uHeat) + rim * gloss * sky; q = q / (1.0 + 0.22 * q);
  o = vec4(pow(q, vec3(1.0 / 2.2)), uAlpha); }`;
  const LINE_VS = `#version 300 es
layout(location=0) in vec2 aQ; layout(location=1) in vec3 aA; layout(location=2) in vec3 aB; layout(location=3) in vec4 aCol;
uniform mat4 uVP; uniform vec2 uHalf; uniform float uWide; out vec4 vCol;
void main(){ vec4 a = uVP * vec4(aA, 1.0), b = uVP * vec4(aB, 1.0); vCol = aCol;
  if (a.w < 0.01 || b.w < 0.01) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  vec2 d = (b.xy / b.w - a.xy / a.w) * uHalf; float l = length(d); d = l > 1e-4 ? d / l : vec2(1.0, 0.0);
  vec4 p = mix(a, b, aQ.x); p.xy += vec2(-d.y, d.x) * aQ.y * uWide / uHalf * p.w; gl_Position = p; }`;
  const POINT_VS = `#version 300 es
layout(location=0) in vec3 aA; layout(location=1) in vec4 aCol; layout(location=2) in float aSize; uniform mat4 uVP; uniform float uDpr; out vec4 vCol;
void main(){ vCol = aCol; gl_Position = uVP * vec4(aA, 1.0); gl_PointSize = aSize * uDpr; }`;
  const LINE_FS = `#version 300 es
precision highp float; in vec4 vCol; uniform float uFade; out vec4 o; void main(){ o = vec4(vCol.rgb, vCol.a * uFade); }`;
  const POINT_FS = `#version 300 es
precision highp float; in vec4 vCol; uniform float uFade; out vec4 o; void main(){ vec2 q = gl_PointCoord * 2.0 - 1.0; float r = dot(q, q); if (r > 1.0) discard;
  if (uFade < 1.0) { if (r < 0.4) discard; o = vec4(vCol.rgb, vCol.a * 0.9); return; }                                                      // a ring: the place lies behind the surface
  o = vec4(r > 0.62 ? vec3(0.05) : vCol.rgb, vCol.a * uFade); }`;
  const NAMES = ["uVP", "uCol", "uEye", "uKey", "uTint", "uRough", "uAlpha", "uHeat", "uTintMix", "uPic", "uFlat", "uTex", "uHalf", "uWide", "uDpr", "uFade"];

  class Renderer {
    constructor(canvas) {
      this.canvas = canvas; const g = this.gl = canvas.getContext("webgl2", { antialias: true, preserveDrawingBuffer: true, powerPreference: "high-performance" });
      if (!g) throw new Error("this browser has no WebGL2");
      this.setup();
    }
    setup() {                                                      // everything that lives in graphics memory; again after a phone took that memory away
      const g = this.gl;
      this.mesh = this._program(MESH_VS, MESH_FS); this.line = this._program(LINE_VS, LINE_FS); this.point = this._program(POINT_VS, POINT_FS);
      this.lv = g.createVertexArray(); g.bindVertexArray(this.lv);
      const q = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, q); g.bufferData(g.ARRAY_BUFFER, new Float32Array([0, -1, 1, -1, 0, 1, 1, 1]), g.STATIC_DRAW); g.enableVertexAttribArray(0); g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
      this.lb = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, this.lb);
      [[1, 3, 0], [2, 3, 12], [3, 4, 24]].forEach(([i, n, o]) => { g.enableVertexAttribArray(i); g.vertexAttribPointer(i, n, g.FLOAT, false, 40, o); g.vertexAttribDivisor(i, 1); });
      this.pv = g.createVertexArray(); g.bindVertexArray(this.pv); this.pb = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, this.pb);
      [[0, 3, 0], [1, 4, 12], [2, 1, 28]].forEach(([i, n, o]) => { g.enableVertexAttribArray(i); g.vertexAttribPointer(i, n, g.FLOAT, false, 32, o); });
      g.bindVertexArray(null);
    }
    _program(vs, fs) {
      const g = this.gl, p = g.createProgram();
      for (const [t, s] of [[g.VERTEX_SHADER, vs], [g.FRAGMENT_SHADER, fs]]) { const q = g.createShader(t); g.shaderSource(q, s); g.compileShader(q); if (!g.getShaderParameter(q, g.COMPILE_STATUS)) throw new Error(g.getShaderInfoLog(q)); g.attachShader(p, q); }
      g.linkProgram(p); if (!g.getProgramParameter(p, g.LINK_STATUS)) throw new Error(g.getProgramInfoLog(p));
      const u = {}; for (const n of NAMES) u[n] = g.getUniformLocation(p, n); return { p, u };
    }
    async add(model) {                                             // buffers for one model; pictures arrive as soon as they are decoded
      const g = this.gl; model.gpu = [];
      for (const d of model.meshes) {
        const b = { d, v: -1, vao: g.createVertexArray() }; g.bindVertexArray(b.vao);
        const buf = (i, n, data, use, type = g.FLOAT, norm = false) => { const q = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, q); g.bufferData(g.ARRAY_BUFFER, data, use); g.enableVertexAttribArray(i); g.vertexAttribPointer(i, n, type, norm, 0, 0); return q; };
        b.pos = buf(0, 3, d.P, g.DYNAMIC_DRAW); b.nor = buf(1, 3, d.N || new Float32Array(d.count * 3), g.DYNAMIC_DRAW);
        if (d.uv) buf(2, 2, d.uv, g.STATIC_DRAW);
        b.col = buf(3, 4, new Uint8Array(d.count * 4), g.DYNAMIC_DRAW, g.UNSIGNED_BYTE, true);
        const i = g.createBuffer(); g.bindBuffer(g.ELEMENT_ARRAY_BUFFER, i); g.bufferData(g.ELEMENT_ARRAY_BUFFER, d.idx, g.STATIC_DRAW); g.bindVertexArray(null);
        const m = (d.material && d.material.pbrMetallicRoughness) || {}; b.colour = (m.baseColorFactor || [0.8, 0.8, 0.8, 1]).slice(0, 3); b.rough = m.roughnessFactor === undefined ? 0.8 : m.roughnessFactor; b.picture = null; b.hide = false;
        model.gpu.push(b);
      }
      // The skin lies under everything that is worn. Where it is seen edge-on its depth is so steep that single samples came through the cloth as light dots, so it is
      // drawn a little further back there. The skin is the mesh with the most triangles (all its pieces).
      const many = new Map(); for (const b of model.gpu) many.set(b.d.name, (many.get(b.d.name) || 0) + b.d.idx.length);
      const skin = [...many].reduce((x, y) => (y[1] > x[1] ? y : x), ["", 0])[0]; for (const b of model.gpu) b.under = many.size > 1 && b.d.name === skin;
      for (const b of model.gpu) { const im = d3(model, b.d); if (!im) continue; try { b.picture = this._texture(await createImageBitmap(new Blob([im.bytes], { type: im.mime }))); } catch (e) { console.warn("picture not shown", e); } }
    }
    remove(model) { const g = this.gl; for (const b of model.gpu || []) { g.deleteVertexArray(b.vao); [b.pos, b.nor, b.col].forEach(q => g.deleteBuffer(q)); if (b.picture) g.deleteTexture(b.picture); } }
    _texture(im) {
      const g = this.gl, t = g.createTexture(); g.bindTexture(g.TEXTURE_2D, t); g.texImage2D(g.TEXTURE_2D, 0, g.RGBA, g.RGBA, g.UNSIGNED_BYTE, im); g.generateMipmap(g.TEXTURE_2D);
      g.texParameteri(g.TEXTURE_2D, g.TEXTURE_MIN_FILTER, g.LINEAR_MIPMAP_LINEAR); const x = g.getExtension("EXT_texture_filter_anisotropic"); if (x) g.texParameterf(g.TEXTURE_2D, x.TEXTURE_MAX_ANISOTROPY_EXT, 4); return t;
    }
    update(model) { const g = this.gl; g.bindVertexArray(null); for (const b of model.gpu) if (b.v !== b.d.version) { b.v = b.d.version; g.bindBuffer(g.ARRAY_BUFFER, b.pos); g.bufferSubData(g.ARRAY_BUFFER, 0, b.d.P); if (b.d.N) { g.bindBuffer(g.ARRAY_BUFFER, b.nor); g.bufferSubData(g.ARRAY_BUFFER, 0, b.d.N); } } }
    colours(b, rgba) { const g = this.gl; g.bindVertexArray(null); g.bindBuffer(g.ARRAY_BUFFER, b.col); g.bufferSubData(g.ARRAY_BUFFER, 0, rgba); }
    // What the graphics memory really holds: the shown positions and surface directions, read back.
    shown(b) { const g = this.gl, P = new Float32Array(b.d.count * 3), N = new Float32Array(b.d.count * 3); g.bindVertexArray(null); g.bindBuffer(g.ARRAY_BUFFER, b.pos); g.getBufferSubData(g.ARRAY_BUFFER, 0, P); g.bindBuffer(g.ARRAY_BUFFER, b.nor); g.getBufferSubData(g.ARRAY_BUFFER, 0, N); return { P, N }; }

    begin(bg) { const g = this.gl; g.disable(g.SCISSOR_TEST); g.viewport(0, 0, this.canvas.width, this.canvas.height); g.clearColor(bg[0], bg[1], bg[2], 1); g.clear(g.COLOR_BUFFER_BIT | g.DEPTH_BUFFER_BIT); }
    // part: {x, y, w, h} in canvas pixels; clip: the same, to cut a picture in two
    draw(part, clip, cam, fovy, items, opts) {
      const g = this.gl, VP = H.viewProjection(cam, fovy, part.w / part.h), eye = H.eye(cam), { r, f } = H.basis(cam.yaw, cam.pitch);
      g.viewport(part.x, part.y, part.w, part.h); g.enable(g.SCISSOR_TEST); const c = clip || part; g.scissor(c.x, c.y, c.w, c.h);
      g.enable(g.DEPTH_TEST); g.depthFunc(g.LEQUAL); g.depthMask(true); g.disable(g.BLEND);
      const key = [-f[0] * 0.75 - r[0] * 0.55, 0.62, -f[2] * 0.75 - r[2] * 0.55];                                                       // the light moves with the viewer, so every side is lit alike
      const lay = opts.overlay || { lines: [], points: [] }, m = this.mesh;
      const meshes = (it, alpha) => {
        g.useProgram(m.p); g.uniformMatrix4fv(m.u.uVP, false, VP); g.uniform3fv(m.u.uEye, eye); g.uniform3fv(m.u.uKey, key); g.uniform1i(m.u.uFlat, opts.flat ? 1 : 0); g.uniform1i(m.u.uTex, 0); g.uniform1f(m.u.uAlpha, alpha);
        g.uniform3fv(m.u.uTint, it.tint || [0, 0, 0]); g.uniform1f(m.u.uTintMix, it.tint ? 0.8 : 0);
        for (const b of it.model.gpu) { if (b.hide) continue; g.uniform3fv(m.u.uCol, b.colour); g.uniform1f(m.u.uRough, b.rough); g.uniform1f(m.u.uHeat, it.heat && b.d === it.heat ? 1 : 0); g.uniform1i(m.u.uPic, b.picture && !(it.heat === b.d) ? 1 : 0);
          if (b.picture) { g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, b.picture); } if (b.under) { g.enable(g.POLYGON_OFFSET_FILL); g.polygonOffset(2, 1); }
          g.bindVertexArray(b.vao); g.drawElements(g.TRIANGLES, b.d.idx.length, g.UNSIGNED_INT, 0); if (b.under) g.disable(g.POLYGON_OFFSET_FILL); } };
      const see = it => it.alpha !== undefined && it.alpha < 1;
      for (const it of items) if (!see(it)) meshes(it, 1);
      if (items.some(see)) this._overlay(lay, VP, part, 1);
      for (const it of items) if (see(it) && it.alpha > 0) {       // see-through skin: only its nearest surface, over the overlays
        g.colorMask(false, false, false, false); meshes(it, 1); g.colorMask(true, true, true, true); g.enable(g.BLEND); g.blendFunc(g.SRC_ALPHA, g.ONE_MINUS_SRC_ALPHA); g.depthFunc(g.EQUAL); meshes(it, it.alpha); g.depthFunc(g.LEQUAL); g.disable(g.BLEND); }
      if (!items.some(see)) { g.depthFunc(g.GREATER); this._overlay(lay, VP, part, 0.45); g.depthFunc(g.LEQUAL); this._overlay(lay, VP, part, 1); }
      if (opts.floor) this._overlay({ lines: opts.floor, points: [], wide: 0.6 }, VP, part, 0.6);
      g.disable(g.SCISSOR_TEST); g.bindVertexArray(null);
      return VP;
    }
    _overlay(lay, VP, part, fade) {
      const g = this.gl, dpr = this.dpr || 1; g.enable(g.BLEND); g.blendFunc(g.SRC_ALPHA, g.ONE_MINUS_SRC_ALPHA);
      if (lay.lines.length) { const p = this.line; g.useProgram(p.p); g.uniformMatrix4fv(p.u.uVP, false, VP); g.uniform2f(p.u.uHalf, part.w / 2, part.h / 2); g.uniform1f(p.u.uWide, (lay.wide || 1.4) * dpr); g.uniform1f(p.u.uFade, fade);
        g.bindVertexArray(this.lv); g.bindBuffer(g.ARRAY_BUFFER, this.lb); g.bufferData(g.ARRAY_BUFFER, new Float32Array(lay.lines), g.DYNAMIC_DRAW); g.drawArraysInstanced(g.TRIANGLE_STRIP, 0, 4, lay.lines.length / 10); }
      if (lay.points.length) { const p = this.point; g.useProgram(p.p); g.uniformMatrix4fv(p.u.uVP, false, VP); g.uniform1f(p.u.uDpr, dpr); g.uniform1f(p.u.uFade, fade);
        g.bindVertexArray(this.pv); g.bindBuffer(g.ARRAY_BUFFER, this.pb); g.bufferData(g.ARRAY_BUFFER, new Float32Array(lay.points), g.DYNAMIC_DRAW); g.drawArrays(g.POINTS, 0, lay.points.length / 8); }
      g.disable(g.BLEND);
    }
  }
  const d3 = (model, d) => d.uv ? model.image(d.material) : null;
  H.Renderer = Renderer;
})(globalThis.HGPT);
