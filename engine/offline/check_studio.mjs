// Exercise the generated page's event handlers in a DOM test double, without a browser.
import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const html=fs.readFileSync(process.argv[2],'utf8');
const code=html.split('<script>')[1].split('</script>')[0];
const nodes={};
function node(){
 return {value:'',children:[],paused:true,style:{},setAttribute(k,v){this[k]=v},
  append(...x){this.children.push(...x)},replaceChildren(){this.children=[]},
  add(o){if(!this.value)this.value=o.value},pause(){this.paused=true;this.onpause?.()},
  play(){this.paused=false;this.onplay?.();return Promise.resolve()},load(){},
  get childElementCount(){return this.children.length}};
}
const document={getElementById(k){return nodes[k]??=node()},createElement:node};
const ctx=vm.createContext({document,URL,Blob,TextEncoder,atob,Option:class{constructor(l,v){this.value=v}}});
vm.runInContext(code,ctx);
vm.runInContext('download=(blob,name)=>{globalThis.result={blob,name}}',ctx);
for(const p of vm.runInContext('Object.keys(library)',ctx)){
 nodes.profile.value=p;nodes.profile.onchange();
 const folder=process.argv[3]+'/'+p;
 const manifest=JSON.parse(fs.readFileSync(folder+'/manifest.json'));
 assert.equal(nodes.list.childElementCount,manifest.clips.length);
 for(const [i,item] of manifest.clips.entries()){
  nodes.list.children[i].onclick();nodes.save.onclick();
  assert.equal(nodes.title.textContent,item.title);
  assert.deepEqual(Buffer.from(await ctx.result.blob.arrayBuffer()),fs.readFileSync(folder+'/'+item.file));
 }
 nodes.pack.onclick();
 fs.writeFileSync(process.argv[3]+'/'+p+'.zip',Buffer.from(await ctx.result.blob.arrayBuffer()));
}
nodes.player.duration=6;nodes.join.onclick();assert.equal(nodes.player.currentTime,5);
nodes.play.onclick();assert(nodes.player.paused);nodes.play.onclick();assert(!nodes.player.paused);
nodes.filter.value='---nothing---';nodes.filter.oninput();assert.equal(nodes.list.childElementCount,0);
console.log('Studio handler checks passed');
ctx.requestAnimationFrame=fn=>{ctx.next=fn;return 1};
ctx.cancelAnimationFrame=()=>{};
nodes.player.readyState=4;
nodes.set.onclick();
const source=nodes.player.src;
for(let i=0;i<=300;i++){
 ctx.next(i*100+1);
 if(i<300)assert(!nodes.player.paused);
}
assert.equal(nodes.player.src,source);
assert(nodes.player.paused);
assert.equal(nodes.badge.textContent,'SET COMPLETE');
console.log('Simulated 30-second set retained one video source and stopped');
