// The part the Home Gym PT app plugs into its own demonstration player (docs/animation-integration.md of the app): it draws a file, and nothing else.
// No timers, no controls, no network, no storage. All of it is first-party.
const FOV = 26 * Math.PI / 180, BACK = [0.039, 0.039, 0.039];      // the app's own dark ground

const plain = b => b instanceof ArrayBuffer ? b : b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
// A person's file and an exercise's file as they were downloaded (docs/SHARED_MODEL.md) -> what hgptRenderer takes as bytes.
// The person can stay in memory as hgptOpen(person) and be used for every exercise: hgptOpen(thatPerson, exercise).
export async function hgptOpen(person, exercise) {
  const get = f => f.json ? f : H.shared.open(plain(f)), p = await get(person);
  return exercise ? H.shared.join(p, await get(exercise)) : p;
}

export function hgptRenderer(canvas, { bytes, asset }) {
  const data = bytes.json ? bytes : plain(bytes);
  const R = new H.Renderer(canvas), model = new H.Model(data, asset.modelId);
  if (model.frames !== asset.frameCount) throw new Error("the file and its record do not agree about the number of frames");
  let gone = false, now = { frame: 0, yaw: 0, zoom: 1 };
  const draw = () => {
    if (gone || !canvas.width || !canvas.height || R.gl.isContextLost()) return;
    model.evaluate(Math.min(Math.max(now.frame, 0), model.last)); R.update(model);
    const w = canvas.width, h = canvas.height, c = asset.camera;
    const cam = { yaw: now.yaw * Math.PI / 180, pitch: 4 * Math.PI / 180, dist: c.distance / Math.min(1, w / h) / now.zoom, target: c.target };
    R.begin(BACK); R.draw({ x: 0, y: 0, w, h }, null, cam, FOV, [{ model, alpha: 1 }], {});
  };
  // a phone may take the graphics memory away while the app is in the background; it hands it back empty
  const lost = (e) => e.preventDefault();
  const back = () => { if (!gone) { R.setup(); R.add(model).then(draw); draw(); } };
  canvas.addEventListener("webglcontextlost", lost); canvas.addEventListener("webglcontextrestored", back);
  R.add(model).then(draw);                                       // pictures (hair, clothes) are decoded a moment later: draw again, also when paused
  return {
    draw(q) { now = q; draw(); },
    resize(width, height, dpr) { canvas.width = Math.max(1, Math.round(width * dpr)); canvas.height = Math.max(1, Math.round(height * dpr)); },
    dispose() {
      if (gone) return; gone = true;
      canvas.removeEventListener("webglcontextlost", lost); canvas.removeEventListener("webglcontextrestored", back);
      if (model.gpu) R.remove(model); model.meshes.length = 0; model.curves.length = 0; model.bin = null;
      // not loseContext(): the app puts the next file into the same canvas, and a lost context would never come back for it
      canvas.width = canvas.height = 1;
    },
  };
}
export const APP_FOV_DEG = FOV * 180 / Math.PI;
