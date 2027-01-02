// Exercise the same-frame cache, subframes and backward seeks.
import '../viewer/src/model.js';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const model = new globalThis.HGPT.Model(new Uint8Array(fs.readFileSync(process.argv[2])).buffer);
function sample(f) {
  const meshes=model.evaluate(f);
  for (const d of meshes) {
    assert(d.P.every(Number.isFinite));
    assert(d.N.every(Number.isFinite));
  }
  return meshes.map(d=>Buffer.from(d.P.buffer.slice(0)));
}
const a=sample(0), b=sample(24.5);
assert.deepEqual(sample(24.5),b);
sample(159);
assert.deepEqual(sample(0),a);
assert.deepEqual(sample(24.5),b);
console.log('Repeated and fractional seeks are stable');
