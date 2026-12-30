// Exercise the actual front-end handlers against a temporary loopback server.
// DOM and canvas methods here are test doubles, not a screenshot test.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
let copied='';
const host=process.argv[2],els=new Map();
const noop=()=>{};
const ctx=new Proxy({},{get:(target,key)=>target[key]||noop});
class Element{
 constructor(){this.style={};this.classList={add:noop,remove:noop,toggle:noop};this.value='';this.clientWidth=700;this.clientHeight=360}
 set id(key){els.set(key,this)}
 set innerHTML(v){for(const match of v.matchAll(/ id="([^"]+)"/g))new Element().id=match[1]}
 focus(){} select(){this.selected=true} append(){} replaceChildren(){} add(){} getContext(){return ctx}
 click(){return this.onclick()}
}
const get=k=>{assert(els.has(k),'missing #'+k);return els.get(k)};
new Element().innerHTML=fs.readFileSync('ui/index.html','utf8');
get('signal').value='err';get('rate').value='1';
const context=vm.createContext({
 document:{getElementById:k=>els.get(k)||null,createElement:()=>new Element(),addEventListener:noop},
 navigator:{clipboard:{writeText:async value=>{copied=value}}},
 window:{devicePixelRatio:1.25,addEventListener:noop},location:{search:''},Option:class {},
 fetch:(path,p)=>fetch(host+path,p),requestAnimationFrame:noop,setTimeout,clearTimeout,URLSearchParams,performance:{now:()=>Math.floor(performance.now())}
});
const src=fs.readFileSync('ui/app.js','utf8').split('\ninit().catch')[0];
vm.runInContext(src,context);
const exec=s=>vm.runInContext(s,context);
(async()=>{
 await exec('init()');assert(exec('!!run'),get('notice').textContent);
 assert.equal(exec('frames.length'),1);
 await get('next').click();assert.equal(exec('pos'),1);
 get('prev').click();assert.equal(exec('pos'),0);
 get('baseline').click();assert(exec('compatible()'));
 await exec("set('map','cross');set('mode','vision');mark();reset()");
 assert(!exec('compatible()'));
 await exec('advance(8)');assert.equal(exec('pos'),8);
 await get('play').click();await exec('idle()');
 assert.equal(exec('pos'),8);assert(exec('frames.length>9'));
 await exec('animate(lastTime+20);idle()');
 await exec('animate(lastTime+20);idle()');
 const before=exec('pos');
 await exec('animate(lastTime+40);idle()');
 assert.equal(exec('pos'),before+2);
 await get('play').click();assert(!exec('playing'));
 const count=exec('frames.length');
 await get('replay').click();assert.equal(exec('pos'),0);
 assert(exec('playing'));assert.equal(exec('frames.length'),count);
 get('peak').click();assert(!exec('playing'));
 assert.equal(exec('Math.abs(frames[pos].err)'),exec('Math.max(...frames.map(f=>Math.abs(f.err)))'));
 await exec('idle()');
 get('follow').click();get('place').click();
 await get('mapview').onclick({offsetX:180,offsetY:130});await exec('idle()');
 await exec("set('event','blind');set('onset',0);mark();reset()");
 await exec('advance(10)');assert.equal(exec('run.summary.status'),'控制器停车');
 assert(!get('manual').hidden);
 await get('forward').click();assert.equal(exec('manualPath.length'),1);
 await get('restore').click();assert.equal(exec('manualPath.length'),0);
 get('issue').click();assert(get('raw').src.startsWith('data:image/png;base64,'));
 await get('save').click();assert(get('folderLabel').textContent.includes('CSV'));
 assert(!get('folderPanel').hidden);
 assert.equal(get('folderPath').value,exec('info.locations.path'));
 await get('copyFolder').click();assert.equal(copied,get('folderPath').value);
 get('hideFolder').click();assert(get('folderPanel').hidden);
 get('showFolder').click();assert(!get('folderPanel').hidden);
 assert.equal(get('folderPath').value,copied);
 await get('openSaved').click();await get('openFolder').click();await get('allRuns').click();
 assert.equal(get('folderStatus').textContent,'');
 context.navigator.clipboard.writeText=()=>Promise.reject(Error('blocked'));
 await get('copyFolder').click();assert(get('folderPath').selected);
 get('hideFolder').click();
 assert(!get('rebuildVideo').hidden);
 await get('saveVideo').click();
 assert(get('folderLabel').textContent.includes('raw.mp4'),get('notice').textContent);
 assert(get('folderLabel').textContent.includes('overlay.mp4'));
 assert.equal(get('folderPath').value,copied);
 assert(get('rebuildVideo').hidden);
 get('hideFolder').click();
 const m=require('./editor/pieces.js');
 const course=m.exportTrack(m.example('oval'),'integration');
 const response=await fetch(host+'/api/editor/course',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(course)});
 assert.equal(response.status,200);
 await exec("location.search='?course=custom';init()");assert.equal(exec('run.params.map'),'custom');
 assert.equal(get('trackname').textContent,'integration');
 if(exec('info.lucky_ring')){
  assert(!get('ghost').checked);
  await exec("location.search='';info.desktop=true;defaults();reset()");
  assert.equal(exec('run.params.mode'),'lucky');
  assert.equal(exec('run.params.preview'),30);
  assert.equal(exec('run.params.speed'),4.3);
  assert(get('sourceNote').textContent);
  assert.equal(get('sourceNote').textContent,exec('info.source_path'));
  await get('tryFast').click();
  assert.equal(exec('run.params.mode'),'lucky_ring');
  assert.equal(exec('run.params.speed'),4.3);
  assert.equal(exec('run.params.preview'),30);
  assert.equal(get('processed').textContent,'二值图叠线');
  assert.equal(exec('run.params.hz'),100);
  assert.equal(exec('run.params.ticks'),8000);
  assert(get('ringAudit').textContent.includes('近环 0°'));
  await get('tryFinal').click();
  assert.equal(exec('run.params.limit'),90);
  assert.equal(exec('run.params.map'),'final');
  await get('tryRing').click();
  assert.equal(exec('run.params.mode'),'lucky_ring');
  assert.equal(exec('run.params.map'),'ring');
  assert.equal(exec('run.params.speed'),1.6);
  for(let j=0;j<13;j++)await exec('advance(20)');
  assert.equal(exec('ringChanges.map(i=>frames[i].ring).join("")'),'234561');
  assert(get('ringAudit').textContent.includes('360°'));
  assert(!get('ringLog').hidden);
  const enter=exec('ringChanges[1]');
  get('ringLog').onclick({target:{closest:()=>({dataset:{frame:String(enter)}})}});
  assert.equal(exec('pos'),enter);
  assert.equal(exec('frames[pos].ring'),3);
 }
 if(exec('info.zou')){
  await exec("set('mode','zou');mark();reset()");
  assert.equal(get('dimensions').textContent,'320 × 240');
  assert(!get('zouControls').hidden);
  get('stock').click();await exec('idle()');assert.equal(get('gp').value,0);
  await exec('idle()');
  assert.equal(exec('run.params.gp'),0);
  await get('racePreset').click();
  assert.equal(exec('run.params.map'),'final');
  assert.equal(exec('run.params.hz'),100);
  assert(!get('timing').hidden);
  for(let j=0;j<3;j++)await exec('advance(18)');
  assert.equal(exec('run.summary.splits.length'),1);
  get('ghost').checked=true;exec('render()');
  get('splits').onclick({target:{closest:()=>({dataset:{frame:'37'}})}});
  assert.equal(exec('pos'),37);
  exec("movieURL='mock';movie.duration=33.635;movie.currentTime=0;syncMovie()");
  assert.equal(get('movie').currentTime,2.7);
  assert.equal(get('lapClock').textContent,'首圈 0.00 s');
  exec('seek(0)');
  assert.equal(get('movie').currentTime,2.45);
  assert.equal(get('lapClock').textContent,'等待过线');
  get('splitMode').click();
  assert.equal(get('splitMode').textContent,'看累计用时');
  assert(get('timingNote').textContent.includes('上一处路标'));
  get('splitMode').click();
  exec("movieURL='';seek(50)");
  await get('save').click();assert(get('folderLabel').textContent.includes('CSV'));
 }
 console.log('UI handlers, editor export and loopback service passed');
 process.exit(0);
})().catch(e=>{console.error(e,get('notice').textContent);process.exit(1)});
