// Offline diagnostic buffers. Use the same glTF evaluator as the engine viewer.
import '../viewer/src/model.js';
import fs from 'node:fs';
import path from 'node:path';
const [source, destination] = process.argv.slice(2);
const model = new globalThis.HGPT.Model(new Uint8Array(fs.readFileSync(source)).buffer);
fs.mkdirSync(destination);
function write(name, data) {
  fs.writeFileSync(path.join(destination,name),data);
}
const meshes = model.meshes.map((d,i)=>{
  write('idx'+i, d.idx);
  return {count:d.count, node:d.node};
});
write('layout.json',JSON.stringify({meshes,frames:model.frames,fps:model.fps}));
for(let i=0;i<model.frames;i++) {
  model.evaluate(i);
  write('world'+i,model.world);
  const file=fs.openSync(path.join(destination,'frame'+i),'wx');
  try {
    for(const mesh of model.meshes) {
      fs.writeFileSync(file,mesh.P);
      fs.writeFileSync(file,mesh.N);
    }
  } finally { fs.closeSync(file); }
}
