// Puts a person's file and an exercise's file together with the very code of the players and writes an ordinary .glb file.
//   node viewer/join.cjs PERSON EXERCISE OUT.glb [--plain]
// --plain uses the player's own unpacker instead of the one built into the browser. Needs Node (development only).
const fs = require("fs"), path = require("path");
require(path.join(__dirname, "src/model.js")); require(path.join(__dirname, "src/shared.js"));
(async () => {
  const [person, exercise, out] = process.argv.slice(2), H = globalThis.HGPT, read = f => { const b = fs.readFileSync(f); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };
  H.plainInflate = process.argv.includes("--plain"); const t = [Date.now()];
  const files = []; for (const f of [person, exercise]) files.push({ name: path.basename(f), buffer: read(f) });
  const q = await H.shared.gather(files); t.push(Date.now()); if (q.length !== 1) throw new Error(q.length + " exercises instead of one");
  const m = new H.Model(q[0].file, q[0].name); t.push(Date.now()); fs.writeFileSync(out, Buffer.from(H.shared.glb(q[0].file)));
  console.log(JSON.stringify({ unpack_and_join_ms: t[1] - t[0], model_ms: t[2] - t[1], frames: m.frames, meshes: m.meshes.length, points: m.meshes.reduce((s, d) => s + d.count, 0) }));
})().catch(e => { console.error("failed: " + e.message); process.exit(1); });
