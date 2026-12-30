'use strict';
const $=id=>document.getElementById(id);
let manualPath=[];
let info,run,frames=[],pos=0,playing=false,fast=false,busy=false,dirty=false,placing=false,following=false,A=null;
let elapsed=0,lastTime=0,noticeTimer,routePixels,firstLoad=true;
const modes={lucky:'新版 C · 车端原算法',lucky_ring:'新版 C · 环岛实验版',zou:'走马观碑 · C++ 循迹',vision:'参考算法 · 扫线循迹',plugin:'外接 C · controller.c'};
const ringStages=['','普通循迹','确认入口','入环','绕环','寻找出口','尝试出环'];
const events={none:'无干扰',left:'左半图过曝',right:'右半图过曝',blind:'画面全黑',shadow:'左侧阴影',glare:'中央强光'};
const cameras={ipm:'工程 IPM 标定近似',pin:'针孔模型'};
const groups=[
 ['常用参数',['speed','目标速度 m/s',.1],['look','差速前瞻 m',.01],['preview','C 预瞄弧长 px',1],['offset','起步左偏 cm',1],['yaw','起步偏航 °',1]],
 ['走马观碑',['gp','方向增益 gp',.1],['far','预瞄点数',1],['zou_kp','角速度 Kp',.01],['zou_kd','角速度 Kd',.01],['zou_ticks','编码器 脉冲/m',100],['zou_scale','IPM 比例 m/px',.0001]],
 ['场景与干扰',['event','画面干扰',events],['onset','触发时刻 s',.1],['duration','持续时间 s',.02],['push','瞬时偏航 °',1],['light','亮度倍数',.05],['noise','灰度噪声 σ',1],['blur','模糊半径 px',.1],['drop','丢帧率 %',1],['delay','图像延迟 帧',1],['seed','随机种子',1]],
 ['赛道与时长',['start','发车位置 %',.1],['width','赛道宽度 m',.01],['laps','目标圈数',1],['limit','时限 s',1]],
 ['相机标定',['camera','投影方式',cameras],['hz','相机帧率 Hz',{'20':20,'25':25,'40':40,'50':50,'100':100}],['scale','IPM 比例 m/px',.001],['near','IPM 底行距离 m',.01],['height','安装高度 m',.01],['pitch','俯角 °',1],['fov','水平视场 °',1]],
 ['差速底盘',['track','轮距 m',.001],['tau','电机时间常数 ms',1],['ticks','编码器 脉冲/m',100],['top','满输出轮速 m/s',.1],['bias','右轮增益偏差 %',1],['grip','附着系数 μ',.05]]
];
async function api(name,data={}){
 const r=await fetch('/api/'+name,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const b=await r.json();if(!r.ok)throw Error(b.error||'服务请求失败');return b;
}
function notify(msg,ms=5000){
 $('folderPanel').hidden=true;
 clearTimeout(noticeTimer);$('notice').textContent=msg;$('notice').hidden=false;
 if(ms)noticeTimer=setTimeout(()=>$('notice').hidden=true,ms);
}
$('notice').onclick=()=>$('notice').hidden=true;
function options(el,items){
 el.replaceChildren();for(const [k,v] of Object.entries(items))el.add(new Option(v,k));
}
function toggleFields(){
 const ipm=$('camera').value==='ipm',zou=$('mode').value==='zou';
 $('raceControls').hidden=$('map').value!=='final'&&!run?.gates?.length;
 $('racePreset').hidden=!info.zou||$('map').value!=='final';
 $('wrap-near').hidden=!ipm;
 $('wrap-scale').hidden=!ipm||zou;
 $('wrap-zou_scale').hidden=!ipm;
 $('wrap-ticks').hidden=zou;$('wrap-look').hidden=zou;
 $('zouPanel').hidden=$('zouControls').hidden=!zou;
 for(const k of ['pitch','fov'])$('wrap-'+k).hidden=ipm;
 $('wrap-height').hidden=ipm&&$('map').value!=='final'&&$('map').value!=='custom';
 $('wrap-preview').hidden=!['lucky','lucky_ring'].includes($('mode').value);
 $('sourceNote').hidden=$('wrap-preview').hidden;
 $('sourceNote').textContent=info.source_path||'';
 $('ringNote').hidden=$('mode').value!=='lucky_ring';
}
function mark(){
 dirty=true;$('replay').disabled=true;$('apply').classList.add('dirty');$('apply').textContent='应用新参数并重置';
 toggleFields();
}
function initControls(){
 const available={};for(const k of Object.keys(modes))if(k==='vision'||info[k])available[k]=modes[k];
 options($('mode'),available);
 $('ringPresets').hidden=!info.lucky_ring;
 async function loadRing(map){
  stop();await idle();
  for(const [key,value] of Object.entries(info.defaults))set(key,value);
  set('mode','lucky_ring');set('map',map);
  if(map==='final')set('limit',90);
  mark();await reset();
 }
 $('tryRing').onclick=()=>loadRing('ring');
 $('tryFinal').onclick=()=>loadRing('final');
 $('tryFast').onclick=async()=>{
  stop();await idle();loadRace();set('mode','lucky_ring');mark();await reset();
 };
 $('ringLog').onclick=e=>{
  const button=e.target.closest('button');
  if(button)seek(Number(button.dataset.frame));
 };
 if(info.custom)info.maps.custom=info.custom;
 options($('map'),info.maps);
 for(const [title,...fields] of groups){
  let d=document.createElement('details');d.open=title==='常用参数';
  if(title==='走马观碑'){d.id='zouControls';d.open=true}
  d.innerHTML='<summary>'+title+'</summary>';$('settings').append(d);
  for(const [k,label,s] of fields){
   let l=document.createElement('label');l.id='wrap-'+k;d.append(l);
   if(typeof s==='object'){
    l.innerHTML=label+'<select id="'+k+'"></select>';options($(k),s);
   }else{
    const [,min,max]=info.bounds[k];
    const attrs=' min="'+min+'" max="'+max+'" step="'+s+'"';
    l.innerHTML='<div class="row">'+label+'<span class="spacer"></span><input type="number" id="'+k+'"'+attrs+'></div><input type="range" aria-label="'+label+'" id="r-'+k+'"'+attrs+'>';
    $('r-'+k).oninput=()=>{$(k).value=$('r-'+k).value;mark()};
    $(k).oninput=()=>{$('r-'+k).value=$(k).value;mark()};
   }
   $(k).onchange=mark;
  }
 }
 $('map').onchange=()=>{
  set('start',0);set('width',$('map').value==='custom'?info.customWidth:.45);
  if($('map').value==='final'&&Number($('limit').value)===info.defaults.limit)set('limit',90);
  mark();
 };
 $('racePreset').onclick=async()=>{stop();await idle();loadRace();await reset()};
 $('ghost').onchange=drawMap;
 $('splits').onclick=e=>{const b=e.target.closest('button');if(b&&!b.disabled)seek(Number(b.dataset.frame))};
 $('mode').onchange=mark;
 const preset=stock=>{
  const base={gp:0,far:50,zou_kp:5,zou_kd:3,zou_ticks:50000,zou_scale:.0045,speed:1.6};
  if($('map').value==='final')for(const k of ['top','grip','tau','hz'])set(k,info.defaults[k]);
  for(const [k,v] of Object.entries(base))set(k,stock?v:info.defaults[k]);
  mark();$('apply').click();
 };
 $('stock').onclick=()=>preset(true);$('adapted').onclick=()=>preset(false);
 defaults();
 if(new URLSearchParams(location.search).get('course')==='custom'&&info.custom){set('map','custom');set('width',info.customWidth)}
}
function set(k,v){$(k).value=v;if($('r-'+k))$('r-'+k).value=v}
function loadRace(){
 for(const [k,v] of Object.entries({...info.defaults,...info.race}))set(k,v);
 $('timing').open=true;mark();
}
function defaults(){
 if(info.desktop&&info.lucky){loadRace();set('mode','lucky');mark();return}
 if(info.final&&info.zou){loadRace();return}
 for(const [k,v] of Object.entries(info.defaults))set(k,v);
 set('mode',info.prefer_zou&&info.zou?'zou':info.plugin?'plugin':info.lucky?'lucky':'vision');mark();
}
function params(){
 const c={};for(const k of Object.keys(info.defaults)){
  if($(k).value==='')throw Error('请填全参数');
  c[k]=info.bounds[k]?Number($(k).value):$(k).value;
 }return c;
}
function stop(){
 playing=fast=false;$('play').textContent='▶　继续';$('finish').textContent='快速跑完 ⇥';
}
function lock(b){
 busy=b;
 for(const id of ['reset','apply','import','defaults','save','saveVideo','rebuildVideo'])$(id).disabled=b;
}
async function reset(){
 stop();if(busy)return;
 lock(true);$('state').textContent='准备中…';
 try{
  const p=params();const result=await api('new',{params:p});
  run=result;frames=run.frames;pos=0;manualPath=[];ringChanges=[];lastRingKey='';
  $('ringLog').hidden=true;
  $('trackname').textContent=info.maps[p.map];$('len').textContent=run.track.length.toFixed(1)+' m';
  $('build').textContent=(p.mode==='vision'?'纯图像输入':'构建 '+run.summary.version.slice(0,9))+'  ·  5 ms 控制周期';
  $('fps').textContent=p.hz+' Hz';
  $('dimensions').textContent=p.mode==='zou'?'320 × 240':'188 × 120';
  const points='mid_source' in frames[0];
  $('processed').textContent=points?'二值图叠线':p.mode==='plugin'?'外接 C · 输入副本':'逆透视与识别';
  $('legend').textContent=points?'绿中线 · 橙补线与预瞄':p.mode==='plugin'?'无调试线':p.mode==='zou'?'左右线 / 选侧中线':'左右线 / 中线 / 预瞄';
  dirty=false;$('apply').classList.remove('dirty');$('apply').textContent='应用并重置';
  toggleFields();lastSplitKey='';
  if(JSON.stringify(params())!==JSON.stringify(p))mark();
  if(run.track.warnings.length)notify(run.track.warnings.join('，'));
  if(firstLoad&&p.mode==='vision'&&!info.lucky)notify('未找到本机工程，已使用参考算法。');
  firstLoad=false;
  $('play').textContent='▶　开始';render();
 }catch(e){notify(e.message,0);$('state').textContent='启动失败';if(!run&&$('mode').value!=='vision'){set('mode','vision');mark()}}
 finally{lock(false)}
}
function ended(){return run.summary.status!=='进行中'}
function compatible(){return A&&A.id===run.summary.map_id&&A.width===run.track.width&&A.start===run.params.start}
let lastSplitKey='',bySegment=false;
$('splitMode').onclick=()=>{
 bySegment=!bySegment;
 $('splitMode').textContent=bySegment?'看累计用时':'看分段用时';
 renderSplits();
};
function renderSplits(){
 const gates=run.gates,s=run.summary.splits;
 $('timing').hidden=!gates.length;
 if(!gates.length)return;
 const current=s.filter(x=>x.i<=pos).length-1;
 const valid=run.summary.departure==null||pos<run.summary.departure;
 const lap=current===gates.length-1?s[current].sim:current<0?null:frames[pos].time-s[0].time;
 $('lapClock').textContent=!valid&&!s[gates.length-1]?'计时中止':lap==null?'等待过线':'首圈 '+lap.toFixed(2)+' s';
 const key=[current,s.length,run.summary.departure,bySegment].join('/');
 if(key===lastSplitKey)return;
 lastSplitKey=key;
 $('timingNote').textContent=run.summary.departure!=null&&s.length<gates.length?'发生偏离，后续不计时。车辆继续受控制器驱动。':(bySegment?'从上一处路标算起。':'从首次过线算起。')+'点路标回看，正值表示仿真较慢。';
 const cells=arr=>arr.map(x=>'<span>'+x+'</span>').join('');
 $('splits').innerHTML='<div>'+cells(['路标','录像≈','仿真','差值'])+'</div>'+gates.map((g,i)=>{
  const hit=s[i],ref=g.video-gates[bySegment&&i?i-1:0].video;
  const elapsed=bySegment?hit?.segment:hit?.sim,d=hit?Math.round((elapsed-ref)*100)/100:0;
  return '<button class="'+(i===current?'current':'')+'" '+(hit?'data-frame="'+hit.i+'"':'disabled')+'>'+
    cells([g.name,ref.toFixed(2),hit?elapsed.toFixed(2):'—',hit?(d>0?'+':'')+d.toFixed(2):'—'])+'</button>';
 }).join('');
 const row=$('splits').children?.[current+1];
 if(row&&current>=0)$('splits').scrollTop=Math.max(0,row.offsetTop-$('splits').offsetTop-$('splits').clientHeight/2);
}
function showCamera(f){
 lastView=performance.now();
 $('raw').src='data:image/png;base64,'+f.raw;$('overlay').src='data:image/png;base64,'+f.overlay;
}
let ringChanges=[],lastRingKey='';
function renderRings(){
 if(!ringChanges.length)return;
 const log=$('ringLog');
 const current=ringChanges.findLastIndex(i=>i<=pos);
 const key=current+'/'+ringChanges.length;
 if(key===lastRingKey)return;
 lastRingKey=key;
 log.hidden=false;
 log.innerHTML=ringChanges.map((i,j)=>{
  const f=frames[i],stage=f.ring===1?'恢复循迹':ringStages[f.ring];
  return '<button class="'+(j===current?'current':'')+'" data-frame="'+i+'">'+stage+'<span>'+f.time.toFixed(2)+' s</span></button>';
 }).join('');
 const active=log.children?.[current];
 if(active)log.scrollTop=Math.max(0,active.offsetTop-log.offsetTop-25);
}
function render(paintMap=true){
 if(!run)return;
 const f=frames[pos],s=run.summary;
 $('ringAudit').hidden=!f.ring_degrees;
 if(f.ring_degrees){
  const deg=f.ring_degrees;
  const labels=deg.length===2&&run.params.map==='final'?['近环','远环']:deg.map((_,i)=>'环岛 '+(i+1));
  $('ringAudit').textContent='实际绕行　'+deg.map((v,i)=>labels[i]+' '+v+'°').join('　');
 }
 $('manual').hidden=!(f.stop&&s.status==='控制器停车'&&pos===frames.length-1);
 const free=$('manual').hidden?null:manualPath.at(-1);
 showCamera(f);
 $('time').max=frames.length-1;$('time').value=pos;
 $('clock').textContent=f.time.toFixed(2)+' s   ·   '+(pos+1)+' / '+frames.length+' 帧';
 $('progress').textContent=(f.progress<0?'反向净进度 ':'')+(f.progress*100).toFixed(1)+'%  ·  '+f.distance.toFixed(2)+' m';
 $('state').textContent=playing?(fast?'加速试跑':warming?'正在缓冲':'播放中'):pos<frames.length-1?'回看':ended()?s.status:pos?'已暂停':'就绪';
 if(f.departure)$('state').textContent+=' · '+f.departure;
 if(f.stop&&f.ring_degrees?.some(v=>v%360!==0))$('state').textContent+=' · 环岛未绕完';
 $('state').style.color=ended()&&s.status!=='完赛'&&pos===frames.length-1?'#b74821':'';
 const m=[[f.stop?'停车指令时车速 m/s':'车速 m/s',f.speed],['横向偏差 cm',f.err],['视觉角 °',f.angle],['角速度 °/s',f.yaw]];
 if(free){
  $('state').textContent='手动点动 · 下图保留停车帧';
  $('raw').src='data:image/png;base64,'+free.raw;
  m[0][1]=m[3][1]=0;m[1][1]=free.err;m[2][0]='停车帧视觉角 °';
 }
 $('metrics').innerHTML=m.map(([k,v])=>'<div><span>'+k+'</span><b>'+v.toFixed(2)+'</b></div>').join('');
 const pair=(a,b)=>a+' / '+b;
 let tags=[f.drop?'丢帧':'',f.event?'干扰':'',f.slip?'附着受限':'',f.stop?'停车':'',f.cross?'十字':'',f.zebra?'斑马线':'',f.ring>1?'环岛阶段 '+f.ring:''].filter(Boolean);
 if(run.params.mode==='lucky_ring'&&f.ring>1)tags[tags.length-1]=ringStages[f.ring];
 if(f.stop_flag&&!f.stop)tags.push('出界标志已置位');
 if(f.ring_hold)tags.push('环岛短时沿用');
 if(f.held_frames)tags.push('沿用 '+f.held_frames+' 帧');
 if(f.angle_valid===0)tags.push('无有效预瞄');
 const detail=[
 ['左右轮 m/s',pair(f.vl.toFixed(2),f.vr.toFixed(2))],['左右 PWM',pair(Math.round(f.pwm_l),Math.round(f.pwm_r))],
 [run.params.mode==='zou'?'边界丢点 L / R':'左右丢线行数',run.params.mode==='plugin'?'—':pair(f.lost_l,f.lost_r)],['图像时刻 s',f.sensor_time.toFixed(2)],
 ['已计算 RMS / 峰值 cm',pair(s.rms.toFixed(2),s.peak.toFixed(2))],['帧标记',tags.join(' · ')||'—']];
 if('mid_source' in f){
  detail.splice(2,0,['选边 / 中线点数',pair(['无', '左边', '右边'][f.mid_source],f.points)],
   ['实际预瞄 px',f.angle_valid?f.preview_actual.toFixed(1)+(f.preview_visible?'':' · 画外'):'—']);
 }
 $('detail').innerHTML=detail.map(([k,v])=>'<div>'+k+'<b>'+v+'</b></div>').join('');
 $('issue').disabled=s.first===null;$('issue').textContent=s.first===null?'暂无异常':'定位首次异常 · 第 '+(s.first+1)+' 帧';
 for(const name of ['departure','returned'])$(name).hidden=s[name]==null;
 if(s.departure!=null)$('issue').textContent='首次异常';
 $('replay').disabled=frames.length<2||dirty;$('peak').disabled=frames.length<2;
 $('prev').disabled=!pos;$('next').disabled=ended()&&pos===frames.length-1;
 $('comparison').textContent=compatible()?'A 组 '+A.name+'　RMS '+A.rms.toFixed(2)+' cm　当前变化 '+(s.rms-A.rms).toFixed(2)+' cm'+(A.status==='完赛'&&s.status==='完赛'?'':' · 未全部完赛'):(A?'起点或地图不同，未叠加基准':'点击曲线查看对应帧 · 空格暂停 · ← → 单步');
 $('baseLegend').hidden=!compatible();renderSplits();renderRings();syncMovie();if(paintMap)drawMap();drawChart();
}
// The recording stays in the browser. Align once to the launch stripe, never warp the lap.
let movieURL='';
const movie=$('movie');
function syncMovie(){
 if(!movieURL||!run?.gates.length||movie.seeking||!Number.isFinite(movie.duration))return;
 const hit=run.summary.splits[0],f=frames[pos];
 const stripe=run.gates[0].video;
 // The launch is unscored. Use the same pre-stripe clock for live and replay.
 const t=run.movieStart+(hit&&pos>=hit.i?stripe+f.time-hit.time:Math.min(stripe,f.time));
 const goal=Math.min(movie.duration,t);
 if(Math.abs(movie.currentTime-goal)>(playing?.085:.006))movie.currentTime=goal;
}
$('pickMovie').onclick=()=>{stop();$('movieFile').click()};
$('closeMovie').onclick=()=>{
 if(movieURL)URL.revokeObjectURL(movieURL);
 movieURL='';movie.removeAttribute('src');movie.load();
 movie.hidden=$('closeMovie').hidden=true;
};
$('movieFile').onchange=e=>{
 const file=e.target.files[0];if(!file)return;
 if(movieURL)$('closeMovie').click();
 movieURL=URL.createObjectURL(file);movie.src=movieURL;
 movie.hidden=$('closeMovie').hidden=false;e.target.value='';
};
movie.onloadedmetadata=syncMovie;
movie.onseeked=()=>{if(!playing)syncMovie()};
movie.onerror=()=>{if(movieURL){$('closeMovie').click();notify('本机浏览器未能解码这份录像，仍可查看分段时间。')}};
async function advance(n,prefetch=false){
 if(!run||busy)return;
 if(!prefetch&&pos<frames.length-1&&!fast){pos=Math.min(frames.length-1,pos+n);render();return}
 if(ended()){stop();pos=frames.length-1;render();return}
 const before=pos,auto=playing;
 busy=true;
 try{
  const result=await api('next',{id:run.id,count:n});
  frames.push(...result.frames);run.summary=result.summary;
  if(run.params.mode==='lucky_ring'){
   for(const f of result.frames)if(frames[f.i-1].ring!==f.ring)ringChanges.push(f.i);
  }
  if(prefetch){if(!playing)render();return}
  if(before===pos&&(!auto||playing))pos=frames.length-1;
  if(ended())stop();
  render();
 }catch(e){stop();notify(e.message,0);$('state').textContent='试跑中断，请重置'}
 finally{busy=false}
}
async function idle(){while(busy)await new Promise(done=>setTimeout(done,12))}
// Keep the deterministic controller clock independent of display refresh and HTTP latency.
let warming=false,lastReadout=-Infinity,lastView=-Infinity;
async function refill(){
 if(!run||busy||ended()||!playing||fast)return;
 const hz=run.params.hz,rate=Number($('rate').value);
 const target=Math.ceil(hz*.35*Math.max(1,rate)),available=frames.length-1-pos;
 if(available>=target)return;
 const count=Math.min(20,Math.max(4,Math.round(.10*hz*rate)),target-available);
 if(count<3&&available>4)return;
 await advance(count,true);
}
async function go(quick=false){
 if(playing){stop();render();return}
 await idle();
 if(!run||dirty||ended()&&(pos===frames.length-1||quick)){await reset();if(!run||dirty)return}
 playing=true;fast=quick;elapsed=0;lastTime=performance.now();
 warming=!fast&&!ended()&&pos===frames.length-1;
 $('play').textContent='Ⅱ　暂停';$('finish').textContent=quick?'停止快跑':'快速跑完 ⇥';render();
 if(!fast)refill();
}
function animate(now){
 requestAnimationFrame(animate);
 if(!playing||!run)return;
 if(fast){if(!busy)advance(20);return}
 refill();
 const hz=run.params.hz,rate=Number($('rate').value),buffered=frames.length-1-pos;
 const dt=Math.min(80,Math.max(0,now-lastTime));lastTime=now;
 if(warming){
  if(!ended()&&buffered<Math.max(3,Math.round(hz*.14)))return;
  warming=false;elapsed=0;
 }else elapsed+=dt*hz*rate/1000;
 const ticks=Math.min(buffered,Math.floor(elapsed));pos+=ticks;elapsed-=ticks;
 if(pos===frames.length-1){
  if(ended()){stop();render();return}
  if(elapsed>=1){warming=true;elapsed=0;render();return}
 }
 if(now-lastReadout>=65){lastReadout=now;render(false)}
 else if(ticks&&now-lastView>=30)showCamera(frames[pos]);
 drawMap(Math.min(1,elapsed));
}
function seek(i){if(!run)return;stop();pos=Math.min(frames.length-1,Math.max(0,Math.round(i)));render()}
function canvas(id){
 const el=$(id),w=el.clientWidth,h=el.clientHeight,d=window.devicePixelRatio||1;
 const width=Math.max(1,Math.round(w*d)),height=Math.max(1,Math.round(h*d));
 if(el.width!==width)el.width=width;
 if(el.height!==height)el.height=height;
 const g=el.getContext('2d');g.setTransform(d,0,0,d,0,0);g.clearRect(0,0,w,h);return {g,w,h};
}
function path(g,points,stroke,width,dash=[]){
 if(!points.length)return;
 g.beginPath();g.setLineDash(dash);g.lineJoin='round';g.lineCap='round';
 for(let i=0;i<points.length;i++)g[i?'lineTo':'moveTo'](...points[i]);
 g.strokeStyle=stroke;g.lineWidth=width;g.stroke();g.setLineDash([]);
}
function drawRoad(g,w,h,xy,yaw,zoom,t){
 routePixels=t.path.map(xy);
 const grid=Math.max(.5,Math.ceil(24/zoom))*zoom;
 g.fillStyle='#284050';
 for(let x=xy([0,0])[0]%grid;x<w;x+=grid)for(let y=xy([0,0])[1]%grid;y<h;y+=grid)g.fillRect(x,y,1.5,1.5);
 const pts=routePixels.concat([routePixels[0]]);
 path(g,pts,'#2c4655',zoom*t.width+5);path(g,pts,'#dde6e9',zoom*t.width);
 path(g,pts,'#8b9faa',1.1,[5,5]);
 for(const [i,poly] of t.marks.entries()){
  const kind=t.kinds[i];
  g.beginPath();for(const p of poly)g.lineTo(...xy(p));g.closePath();
  g.fillStyle=kind==='brick'?'#c3523d':kind==='ramp'?'#68a7d5':'#142633';g.fill();
  if(kind==='ramp')for(const v of [.36,.64]){
   const line=[0,1].map(j=>xy(poly[j].map((p,k)=>p*(1-v)+poly[3-j][k]*v)));
   path(g,line,'white',1.6);
  }
 }
 const first=frames[0];g.save();g.translate(...xy([first.x,first.y]));g.rotate(yaw(first.h));
 const size=zoom*t.width/8;
 for(let i=0;i<8;i++)for(let j=0;j<2;j++){
  g.fillStyle=(i+j)%2?'#f3f6f7':'#324657';g.fillRect(j*size,(i-4)*size,size,size)
 }
 g.restore();
}
let geometry=null,mapLayer=null;
function drawMap(fraction=0){
 if(!run)return;
 const {g,w,h}=canvas('mapview'),t=run.track;
 if(!w||!h)return;
 let f=(!$('manual').hidden&&manualPath.at(-1))||frames[pos];
 // Only interpolate the map glyph. Debug images, controls and stored poses are untouched.
 if(playing&&fraction>0&&frames[pos+1]){
  const n=frames[pos+1],lerp=k=>f[k]+(n[k]-f[k])*fraction;
  f={x:lerp('x'),y:lerp('y'),h:lerp('h')};
 }
 if(geometry?.t!==t){
  const X=t.path.map(a=>a[0]),Y=t.path.map(a=>a[1]);
  geometry={t,a:Math.min(...X),b:Math.max(...X),c:Math.min(...Y),d:Math.max(...Y)};
  mapLayer=null;
 }
 const a=Math.min(f.x,geometry.a),b=Math.max(f.x,geometry.b),c=Math.min(f.y,geometry.c),d=Math.max(f.y,geometry.d);
 const rotate=!following&&d-c>1.6*(b-a)&&w>h;
 const zoom=following?Math.min(w/3.6,h/2.65):Math.min((rotate?h:w)/(b-a+t.width+.82),(rotate?w:h)/(d-c+t.width+.72));
 const cx=following?f.x:(a+b)/2,cy=following?f.y:(c+d)/2;
 const xy=([x,y])=>rotate?[w/2+(y-cy)*zoom,h/2+(x-cx)*zoom]:[w/2+(x-cx)*zoom,h/2-(y-cy)*zoom];
 const yaw=h=>(rotate?Math.PI/2:0)-h;
 const ratio=window.devicePixelRatio||1;
 const key=[w,h,ratio,zoom,cx,cy,rotate].join('/');
 if(following){
  mapLayer=null;
  drawRoad(g,w,h,xy,yaw,zoom,t);
 }else{
  if(mapLayer?.key!==key){
   const surface=document.createElement('canvas');
   surface.width=Math.round(w*ratio);surface.height=Math.round(h*ratio);
   const layer=surface.getContext('2d');layer.scale(ratio,ratio);
   drawRoad(layer,w,h,xy,yaw,zoom,t);
   mapLayer={key,surface};
  }
  g.drawImage(mapLayer.surface,0,0,w,h);
 }
 const trajectory=r=>xy([r.x,r.y]);
 if(compatible())path(g,A.xy.map(xy),'#ff9f3a',2.8,[5,4]);
 path(g,frames.slice(0,pos+1).map(trajectory),'#00b693',3);
 for(let i=0;i<=pos;i++){
  if(!frames[i].departure)continue;
  const start=Math.max(0,i-1);
  while(i<pos&&frames[i+1].departure)i++;
  path(g,frames.slice(start,i+1).map(trajectory),'#ff7144',3);
 }
 if(!$('manual').hidden&&manualPath.length)path(g,[frames[pos],...manualPath].map(trajectory),'#ffc16c',3,[5,3]);
 const gates=run.gates,origin=run.summary.splits[0];
 if($('ghost').checked&&origin&&pos>=origin.i){
  const time=frames[pos].time-origin.time+gates[0].video;
  const i=gates.findIndex(g=>g.video>time+1e-6);
  if(i>0){
   const left=gates[i-1],right=gates[i];
   const m=left.at+(right.at-left.at)*(time-left.video)/(right.video-left.video);
   const pt=routePixels[Math.round((t.origin+m/t.length)*routePixels.length)%routePixels.length];
   g.beginPath();g.arc(...pt,5,0,Math.PI*2);g.fillStyle='#9351ea';g.fill();
   g.strokeStyle='#fff';g.lineWidth=1.5;g.stroke();
   g.save();g.font='12px "Microsoft YaHei"';
   const lx=Math.max(0,Math.min(w-62,pt[0]-30)),ly=pt[1]>32?pt[1]-30:pt[1]+9;
   g.fillStyle='#573e95';g.fillRect(lx,ly,61,19);
   g.fillStyle='white';g.fillText('录像估计',lx+6,ly+14);g.restore();
  }
 }
 g.save();g.translate(...trajectory(f));g.rotate(yaw(f.h));
 if(run.boundary.length===4){
  g.beginPath();g.moveTo(0,0);
  for(const i of [0,1,3,2]){const [u,v]=run.boundary[i];g.lineTo(u*zoom,v*zoom)}
  g.closePath();g.fillStyle='rgba(3,206,173,.17)';g.fill();g.strokeStyle='#00a88ba8';g.stroke();
 }
 const k=Math.max(.78,zoom/100);g.scale(k,k);
 g.fillStyle='#132530';
 for(const [x,y] of [[-7,-12],[-7,7],[7,-2.5]])g.fillRect(x,y,10,5);
 g.beginPath();g.moveTo(-8,-8);g.lineTo(5,-7);g.lineTo(15,0);g.lineTo(5,7);g.lineTo(-8,8);g.closePath();
 g.strokeStyle='white';g.lineWidth=1.6;g.fillStyle='#ff693f';g.fill();g.stroke();
 path(g,[[1,-3],[6,0],[1,3]],'white',2);
 g.restore();
 let m=zoom<40?2:zoom>130?.25:.5;
 path(g,[[18,h-12],[18,h-8],[18+m*zoom,h-8],[18+m*zoom,h-12]],'#9fb8bf',1.2);
 g.fillStyle='#b6cdd4';g.font='11px Consolas';g.fillText(m+' m',20,h-16);
}
function drawChart(){
 if(!run)return;
 const {g,w,h}=canvas('chart'),k=$('signal').value;
 let data=[frames.map(f=>f[k])];
 if(k==='pwm_l')data.push(frames.map(f=>f.pwm_r));
 else if(compatible())data.push(A.frames.map(f=>f[k]));
 const max=Math.max(1,...data.map(arr=>Math.max(...arr.map(Math.abs))))*1.1;
 const end=Math.max(1,frames.at(-1).time,compatible()?A.frames.at(-1).time:0);
 const x=t=>40+(w-54)*t/end,y=v=>(h-20)*(.5-.45*v/max)+3;
 g.font='11px Consolas';g.fillStyle='#687d85';
 for(const v of [max,0,-max]){
  path(g,[[40,y(v)],[w-14,y(v)]],'#dde6e9',1);
  g.fillText(v.toFixed(max>=100?0:1),3,y(v)+4);
 }
 for(let i=0;i<=4;i++)g.fillText((end*i/4).toFixed(1)+'s',x(end*i/4)-13,h-4);
 data.forEach((arr,i)=>path(g,arr.map((v,j)=>[x((i&&k!=='pwm_l'?A.frames:frames)[j].time),y(v)]),i?'#ee8a34':'#00866e',1.8));
 const t=x(frames[pos].time);path(g,[[t,3],[t,h-17]],'#758f9c',1,[3,3]);
 if(run.summary.first!==null){let a=x(frames[run.summary.first].time);path(g,[[a,3],[a,h-17]],'#ef633d',1.5)}
 $('chart').onclick=e=>seek((e.offsetX-40)/(w-54)*end*run.params.hz);
}
$('signal').onchange=drawChart;
$('baseline').onclick=()=>{
 if(!run)return;
 if(A){A=null;$('baseline').textContent='设为基准 A'}
 else{
  A={id:run.summary.map_id,width:run.track.width,start:run.params.start,name:modes[run.params.mode].split(' · ')[0],
     rms:run.summary.rms,status:run.summary.status,xy:frames.map(f=>[f.x,f.y]),frames:frames.map(({raw,overlay,...r})=>r)};
  $('baseline').textContent='清除基准 A';notify('已冻结当前记录。调整参数或更换控制器后重新试跑。');
 }render();
};
$('mapview').onclick=async e=>{
 if(!placing||!run)return;
 let best=Infinity,index=0;routePixels.forEach(([x,y],i)=>{let d=Math.hypot(x-e.offsetX,y-e.offsetY);if(d<best){best=d;index=i}});
 const p=((index/routePixels.length-run.track.origin+1)%1*100).toFixed(1);
 set('start',p);mark();$('place').click();await idle();reset();
};
$('place').onclick=()=>{placing=!placing;$('place').classList.toggle('active',placing);$('mapview').style.cursor=placing?'crosshair':'';if(placing){stop();notify('点击赛道设置起点，车头将沿路线切线对齐。',2500)}};
$('follow').onclick=()=>{following=!following;$('follow').classList.toggle('active',following);drawMap()};
$('play').onclick=()=>go();
$('finish').onclick=async()=>{if(playing&&!fast){stop();await idle()}go(true)};
$('time').oninput=()=>seek(+$('time').value);
$('replay').onclick=async()=>{
 if(!run||dirty)return;
 stop();await idle();seek(0);await go();
};
$('peak').onclick=()=>seek(frames.reduce((best,f,i)=>Math.abs(f.err)>Math.abs(frames[best].err)?i:best,0));
$('prev').onclick=()=>seek(pos-1);
$('next').onclick=async()=>{stop();await idle();if(!run||dirty){await reset();return}await advance(1)};
$('issue').onclick=()=>seek(run.summary.first);
$('departure').onclick=()=>seek(run.summary.departure);
$('returned').onclick=()=>seek(run.summary.returned);
for(const id of ['left','forward','back','right','restore'])$(id).onclick=async()=>{
 if(busy||!run||$('manual').hidden)return;
 lock(true);
 try{
  const pose=await api('drive',{id:run.id,command:id==='restore'?'reset':id});
  if(id==='restore')manualPath=[];
  else{if(manualPath.length)delete manualPath.at(-1).raw;manualPath.push(pose)}
  render();
 }catch(e){notify(e.message)}finally{lock(false)}
};
$('apply').onclick=$('reset').onclick=async()=>{stop();await idle();reset()};
$('defaults').onclick=()=>{defaults();$('apply').click()};
function setLocations(loc){
 info.locations=loc;
 $('openFolder').title='打开 '+loc.path;
 $('save').title='导出至 '+loc.runs;
 $('rebuildVideo').hidden=!loc.can_rebuild;
 $('legacyRuns').hidden=!loc.legacy;
 $('legacyRuns').title=loc.legacy||'';
 $('allRuns').title=loc.runs;
 $('folderPath').value=loc.path;
 $('folderPath').title=loc.path;
}
function showLocation(saved=false){
 const loc=info.locations;
 $('folderLabel').textContent=saved?'数据已保存，含 CSV、配置和关键帧。':loc.saved?'最近一次导出':'试跑记录目录';
 if(loc.video)$('folderLabel').textContent='已保存 raw.mp4 和 overlay.mp4 · '+loc.video.count+' 帧 · '+loc.video.hz+' Hz';
 $('folderStatus').textContent=loc.cleanup_error?'旧记录未全部清理，回收站不可用。'+loc.cleanup_error:loc.recycled?'已将 '+loc.recycled+' 次旧记录移到回收站。':'';
 $('folderPanel').hidden=false;
 $('notice').hidden=true;
}
async function openFolder(target){
 const msg=$('folderStatus');
 try{
  await api('open-folder',{target});
  msg.textContent='';
 }catch(e){
  showLocation();
  msg.textContent=e.message;
 }
}
$('openFolder').onclick=$('openSaved').onclick=()=>openFolder('latest');
$('allRuns').onclick=()=>openFolder('runs');
$('legacyRuns').onclick=()=>openFolder('legacy');
$('showFolder').onclick=()=>showLocation();
$('hideFolder').onclick=()=>$('folderPanel').hidden=true;
$('folderPath').onclick=()=>$('folderPath').select();
$('copyFolder').onclick=async()=>{
 const field=$('folderPath'),msg=$('folderStatus');
 try{
  await navigator.clipboard.writeText(field.value);
  msg.textContent='路径已复制';
 }catch{
  field.focus();field.select();
  msg.textContent='已选中路径，按 Ctrl+C 复制';
 }
};
async function exportRun(video=false,rebuild=false){
 if(!run&&!rebuild)return;
 stop();await idle();if(run)render();
 lock(true);
 try{
  if(video)notify(rebuild?'正在复跑并核对旧记录，完成后生成两份视频…':'正在编码相机和处理视频，共 '+frames.length+' 帧…',0);
  const result=rebuild?await api('video-last'):await api('export',{id:run.id,video});
  setLocations(result);showLocation(true);
 }catch(e){notify(e.message,0)}finally{lock(false)}
}
$('save').onclick=()=>exportRun();
$('saveVideo').onclick=()=>exportRun(true);
$('rebuildVideo').onclick=()=>exportRun(true,true);
$('import').onclick=()=>$('file').click();
$('exit').onclick=async()=>{
 if(!confirm('结束本地仿真服务？未导出的本次记录将丢失。'))return;
 stop();await idle();
 try{await api('exit');notify('服务已关闭。可关闭本页，双击 Start.cmd 可再次启动。',0)}
 catch(e){notify(e.message)}
};
$('file').onchange=async e=>{
 stop();await idle();
 try{
  const file=e.target.files[0];if(!file)return;
  if(file.size>5000000)throw Error('赛道文件不能超过 5 MB');
  const b=JSON.parse((await file.text()).replace(/^\uFEFF/,''));
  const replay=b.course&&b.params&&b.summary;
  if(!replay&&!b.primitives)throw Error('请选择 run.json 或闭环地图 .track.json。草稿可在拼装台中打开。');
  if(replay&&b.params.mode!=='vision'&&!info[b.params.mode])throw Error('当前没有对应的 C 控制器，请先接入后再复跑。');
  const result=await api('editor/course',replay?b.course:b);
  info.maps.custom=result.name;info.customWidth=result.width;
  options($('map'),info.maps);set('map','custom');$('map').onchange();
  if(replay){
   for(const k of Object.keys(info.defaults))if(k!=='map'&&k in b.params)set(k,b.params[k]);
   mark();
  }
  await reset();
  if(replay&&run&&!dirty)notify(run.summary.version===b.summary.version?'已恢复赛道与参数，点开始复跑。':'控制器版本已变化，复跑结果可能不同。');
 }catch(e){notify(e.message)}finally{e.target.value=''}
};
document.addEventListener('keydown',e=>{
 if(e.code==='Escape'&&!$('folderPanel').hidden){$('folderPanel').hidden=true;return}
 if(['INPUT','SELECT','SUMMARY'].includes(e.target.tagName))return;
 const cmd={Space:'play',ArrowRight:'next',ArrowLeft:'prev',KeyR:'reset'}[e.code];
 if(cmd&&!e.ctrlKey&&!e.metaKey&&!e.altKey){e.preventDefault();$(cmd).click()}
});
window.addEventListener('resize',()=>{drawMap();drawChart()});
async function init(){
 info=await api('info');setLocations(info.locations);initControls();await reset();requestAnimationFrame(animate);
}
init().catch(e=>notify('启动失败：'+e.message,0));
