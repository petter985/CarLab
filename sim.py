"""Deterministic controller-in-the-loop simulation, independent from the web UI."""
from math import sin,cos,atan2,exp,degrees,radians,isfinite,hypot,sqrt
from collections import deque
import base64,hashlib,json,struct,zlib
from copy import copy,deepcopy
import numpy as np
from PIL import Image,ImageDraw
from native import Driver,CODE,ROOT,point_project
from world import Track,Camera,course,project
import race

DT=.005
BOUNDS={
 'speed':(1.6,.1,5),'track':(.156,.09,.35),'look':(.48,.15,1.2),'ticks':(8000,1000,30000),
 'preview':(30,12,80),'tau':(65,15,400),'top':(5.6,1,12),'bias':(0,-25,25),'grip':(1.2,.2,3),
 'offset':(0,-20,20),'yaw':(0,-45,45),'start':(0,0,100),'width':(.45,.25,.8),
 'height':(.22,.08,.55),'fov':(85,45,140),'pitch':(30,8,65),'scale':(.012,.004,.025),'near':(.15,0,.4),
 'noise':(0,0,60),'blur':(0,0,4),'light':(1,.25,1.6),'delay':(0,0,12),'drop':(0,0,80),
 'onset':(1.5,0,60),'duration':(.4,.02,10),'seed':(42,0,999999),'hz':(50,20,100),'laps':(1,1,10),
 'limit':(45,2,120),'push':(0,-90,90),
 'gp':(8.0,0,30),'far':(18,18,65),'zou_scale':(.0045,.002,.009),'zou_ticks':(50000,5000,80000),
 'zou_kp':(.4,0,10),'zou_kd':(.05,0,10)}
CHOICE={'mode':['vision','lucky','lucky_ring','plugin','zou'],'camera':['ipm','pin'],
        'event':['none','shadow','glare','left','right','blind']}
DEFAULT={k:v[0] for k,v in {**BOUNDS,**CHOICE}.items()}
DEFAULT['map']='oval'

def config(params):
    c=DEFAULT.copy()
    for k,(_,lo,hi) in BOUNDS.items():
        v=float(params.get(k,c[k]))
        if not lo<=v<=hi: raise ValueError('参数超出范围 '+k)
        c[k]=int(v) if isinstance(c[k],int) else v
    for k,choices in CHOICE.items():
        c[k]=params.get(k,c[k])
        if c[k] not in choices: raise ValueError('未知选项 '+k)
    if c['hz'] not in (20,25,40,50,100): raise ValueError('帧率无效')
    c['map']=params.get('map','oval')
    return c

def _chunk(tag,data):
    return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(data,zlib.crc32(tag)))

def png(im):
    # Binary track textures compress well with PNG filter 0. Avoid per-row filter selection.
    w,h=im.size
    header=struct.pack('>IIBBBBB',w,h,8,{'L':0,'RGB':2}[im.mode],0,0,0)
    pixels=np.asarray(im).reshape(h,-1)
    rows=np.empty((h,pixels.shape[1]+1),dtype=np.uint8)
    rows[:,0]=0
    rows[:,1:]=pixels
    data=b'\x89PNG\r\n\x1a\n'+_chunk(b'IHDR',header)+_chunk(b'IDAT',zlib.compress(rows,1))+_chunk(b'IEND',b'')
    return base64.b64encode(data).decode()

class Vision:
    """Reference algorithm. Project a metric scan grid and track contiguous white runs."""
    def __init__(self,cam,c):
        self.c=c
        y,x=np.indices((120,188))
        f=.12+(119-y)*.009
        right=(x-94)*.006
        u,v=project(cam.matrix,f,right)
        self.u=np.rint(u).astype(int)
        self.v=np.rint(v).astype(int)
        self.mask=(self.u>=0)&(self.u<188)&(self.v>=0)&(self.v<120)
        self.u=self.u.clip(0,187); self.v=self.v.clip(0,119)
        self.prev=0.
        self.lost=0

    def infer(self,raw):
        im=raw[self.v,self.u].copy()
        im[~self.mask]=0
        threshold=int((int(raw.min())+int(raw.max()))*.5)
        white=(im>threshold)&(im>78)
        start=94; half=self.c['width']/.012
        target=self.c['look']; best=5
        heading=None; L=R=0; marker=0
        rows=[]
        for j in range(118,0,-3):
            line=white[j]
            if not line[start]:
                found=np.flatnonzero(line)
                if not len(found): continue
                nearest=found[np.argmin(abs(found-start))]
                if abs(nearest-start)>18: continue
                start=int(nearest)
            left=np.flatnonzero(~line[:start])
            right=np.flatnonzero(~line[start:])
            l=int(left[-1]+1) if len(left) else 0
            r=int(right[0]+start-1) if len(right) else 187
            lv=l>0 and self.mask[j,l-1]
            rv=r<187 and self.mask[j,r+1]
            L+=int(not lv); R+=int(not rv)
            if r-l<half*.65: continue
            if lv and rv and r-l<half*2.95: mid=(l+r)/2
            elif lv and not rv: mid=l+half
            elif rv and not lv: mid=r-half
            else: continue
            start=max(0,min(187,round(mid)))
            rows.append((j,l,r,start))
            f=.12+(119-j)*.009
            side=(mid-94)*.006
            delta=abs(hypot(f,side)-target)
            if delta<best:
                best=delta; heading=atan2(side,f); marker=j
        if heading is not None:
            self.prev=heading; self.lost=0
        else: self.lost+=1
        return self.prev,self.lost>=6,im,rows,(L,R,marker,0,threshold,0,0,0,0,94)

POINT_COLORS=np.array([(0,191,121) if k&16 else (255,159,52) if k&12 else
                       (50,122,255) if k&2 else (255,83,67) if k&1 else (35,42,49)
                       for k in range(32)]+[(235,240,242),(255,161,0)],dtype=np.uint8)

class Run:
    def __init__(self,params=None,custom=None,source=CODE,plugin=None):
        c=self.c=config(params or {})
        self.data=custom if c['map']=='custom' else course(c['map'])
        self.track=t=Track(self.data,c['width'])
        self.ring_observers=race.ring_observers(self.data,t.width)
        self.gates=race.timing_gates(self.data,t) if not c['start'] else []
        self.movie_start=self.data.get('video_start_s',race.START) if self.gates else None
        self.launch=round(self.gates[0]['at']/t.ds) if self.gates else 0
        self.splits=[]
        self.cam=Camera(c,t)
        self.vision=Vision(self.cam,c) if c['mode']=='vision' else None
        self.rng=np.random.default_rng(c['seed']+1)
        self.index=(t.origin+round(t.n*c['start']/100))%t.n
        self.h=float(t.heading[self.index])
        self.x,self.y=map(float,t.xy[self.index]+np.array([-sin(self.h),cos(self.h)])*c['offset']/100)
        self.h+=radians(c['yaw'])
        self.wheels=[0.,0.]
        self.rem=[0.,0.]
        self.pulses=[0,0]
        self.omega=self.steps=self.progress=self.distance=self.sumsq=self.peak=self.slip=self.slips=0
        self.buffer=deque(maxlen=c['delay']+1)
        self.n=200//c['hz']
        self.frames=[]
        self.status=''
        self.first=None
        self.first_departure=self.first_return=None
        self.off_frames=0
        self.driver=None
        self.version='vision-1'
        self.source_path=str(source) if c['mode'] in ('lucky','lucky_ring') else None
        self.map_id=hashlib.sha256(json.dumps(self.data,sort_keys=True).encode()).hexdigest()[:12]
        if c['mode']=='lucky_ring' and not point_project(source):
            from lucky_trial import trial_source
            with trial_source(source) as staged:
                self.driver=Driver(staged)
            self.version=self.driver.version
        elif c['mode']!='vision':
            if c['mode']=='plugin' and not plugin: raise ValueError('请用 --plugin 指定受信任的单文件 C 控制器')
            self.driver=Driver(plugin if c['mode']=='plugin' else source,c['mode']=='plugin',c['mode']=='zou',c['mode']=='lucky_ring')
            self.version=self.driver.version

    def close(self):
        if self.driver:
            self.driver.close()
            self.driver=None

    def free_drive(self):
        """Use a separate state after a real stop. Never alter the recorded controller run."""
        if self.status!='控制器停车': raise ValueError('仅在控制器停车后可以点动')
        preview=copy(self)
        preview.wheels=[0.,0.]
        preview.pulses=[0,0]
        preview.rem=[0.,0.]
        preview.cam=copy(self.cam)
        preview.cam.rand=deepcopy(self.cam.rand)
        return preview

    def nudge(self,command):
        # Each click starts and ends at rest. The simulated drive is independent of scoring.
        c=self.c
        turn=c['track']*radians(15)/.4
        l,r={'forward':(.6,.6),'back':(-.6,-.6),'left':(-turn,turn),'right':(turn,-turn)}[command]
        for n in range(40+round(6*c['tau']/1000/DT)):
            self._integrate((l*8000/c['top'],r*8000/c['top']) if n<40 else (0,0))
        self.wheels=[0.,0.]
        self.omega=0.
        self.index,_,err,_=self.track.locate(self.x,self.y,self.index)
        raw,_=self.cam.render(self.x,self.y,self.h,self.steps*DT)
        return dict(x=self.x,y=self.y,h=self.h,err=err*100,raw=png(Image.fromarray(raw)))

    def _integrate(self,pwm):
        c=self.c
        _,pitch=self.track.pose(self.x,self.y,self.h)
        for i,duty in enumerate(pwm):
            target=max(-1,min(1,duty/8000))*c['top']*(1+c['bias']*.01*i)
            self.wheels[i]+=(target-self.wheels[i])*(1-exp(-DT*1000/c['tau']))
            self.wheels[i]-=9.81*sin(pitch)*DT
            ticks=self.rem[i]+self.wheels[i]*DT*(c['zou_ticks'] if c['mode']=='zou' else c['ticks'])
            self.pulses[i]=round(ticks)
            self.rem[i]=ticks-self.pulses[i]
        l,r=self.wheels
        v=(l+r)*.5
        desired=(r-l)/c['track']
        cap=c['grip']*9.81/max(.15,abs(v))
        self.omega=max(-cap,min(cap,desired))
        self.slip=int(abs(desired)>cap)
        self.slips+=self.slip
        dh=self.omega*DT
        self.x+=v*DT*cos(pitch)*cos(self.h+dh*.5)
        self.y+=v*DT*cos(pitch)*sin(self.h+dh*.5)
        self.h+=dh
        self.distance+=abs(v)*DT
        self.steps+=1

    def step(self,images=False):
        if self.status: raise RuntimeError('试跑已结束，请重置。')
        t,c=self.track,self.c
        now=self.steps*DT
        if c['push'] and self.steps==round(c['onset']*c['hz'])*self.n:
            self.h+=radians(c['push'])
        self.index,delta,err,dist=t.locate(self.x,self.y,self.index)
        # Scoring only. Never use the route or the departure flag in a control command.
        departure=''
        idx=len(self.frames)
        if dist>t.width/2:
            other=float(np.min(((t.xy-[self.x,self.y])**2).sum(axis=1)))**.5
            departure='偏离指定路线' if other<=t.width/2 else '驶出赛道'
            if self.first_departure is None: self.first_departure=idx
            self.off_frames+=1
        elif self.first_departure is not None and self.first_return is None:
            self.first_return=idx
        if not departure and (not self.frames or not self.frames[-1]['departure']):
            self.progress+=delta
        raw,event=self.cam.render(self.x,self.y,self.h,now)
        dropped=bool(self.buffer and self.rng.random()<c['drop']*.01)
        self.buffer.append((self.buffer[-1] if dropped else (raw,now,event)))
        frame,stamp,event=self.buffer[0]
        stamp=round(stamp,4)
        self.sumsq+=err**2;self.peak=max(self.peak,abs(err))
        rec=dict(i=idx,time=round(now,4),x=self.x,y=self.y,h=self.h,err=err*100,
                 progress=self.progress/(t.n+self.launch/c['laps']),distance=self.distance,vl=self.wheels[0],vr=self.wheels[1],
                 yaw=degrees(self.omega),speed=sum(self.wheels)*.5,drop=int(dropped),sensor_time=stamp,
                 event=int(event),slip=self.slip,enc_l=self.pulses[0],enc_r=self.pulses[1],departure=departure)
        z,pitch=t.pose(self.x,self.y,self.h)
        rec.update(height_cm=100*z,pitch_deg=degrees(pitch))
        if self.ring_observers:
            rec['ring_degrees']=[o.sample(self.x,self.y) for o in self.ring_observers]
        while not self.off_frames and len(self.splits)<len(self.gates):
            gate=self.gates[len(self.splits)]
            target=self.launch+t.n if len(self.splits)==len(self.gates)-1 else round(gate['at']/t.ds)
            if self.progress<target: break
            self.splits.append(race.split(self.gates,self.splits,idx,rec['time']))
        if not self.driver:
            angle,stop,ipm,rows,diag=self.vision.infer(frame)
        for j in range(self.n):
            if self.driver:
                values,extra=self.driver.tick(frame.tobytes() if not j else None,*self.pulses,self.omega,c)
                if not all(map(isfinite,values)): raise RuntimeError('C 控制器输出非有限数值')
                left,right,angle,stop,*diag=values
                pwm=(left,right)
                if not j and self.driver.points:
                    side,held,count,valid,px,py,arc,visible,warning,phase=struct.unpack_from('<10f',extra)
                    rec.update(mid_source=int(side),held_frames=int(held),points=int(count),
                               ring_hold=int(diag[9]) if c['mode']=='lucky_ring' else 0,
                               angle_valid=int(valid),preview_x=px,preview_y=py,preview_actual=arc,
                               preview_visible=int(visible),stop_flag=int(warning),cross_phase=int(phase))
                if not j and images:
                    if c['mode']=='zou':
                        ipm=np.frombuffer(extra[:76800],np.uint8).reshape(240,320)
                        lines=np.frombuffer(extra[76800:],'<i2').reshape(3,240)
                        rows=list(zip(range(240),*lines.tolist()))
                    elif self.driver.points:
                        ipm=POINT_COLORS[np.frombuffer(extra, np.uint8, offset=40).reshape(120,188)]
                        rows=[]
                    elif extra:
                        ipm=np.frombuffer(extra[:22560],np.uint8).reshape(120,188)
                        lines=np.frombuffer(extra[22560:],np.uint8).reshape(3,120)
                        rows=list(zip(range(120),*lines.tolist()))[int(diag[3])+1:]
                    else: ipm=frame;rows=[]
            else:
                diff=c['track']/c['look']*sin(angle)
                pwm=tuple(8000*c['speed']*(1+s*diff)/c['top'] for s in (1,-1))
            if not j:
                rec.update(angle=degrees(angle),pwm_l=0 if stop else pwm[0],pwm_r=0 if stop else pwm[1],
                           lost_l=int(diag[0]),lost_r=int(diag[1]),row=int(diag[2]),threshold=int(diag[4]),
                           cross=int(diag[5]),ring=int(diag[6]),zebra=int(diag[7]),integral=diag[8],stop=int(stop))
                if c['mode']=='zou':
                    rec.update(line_side=int(diag[3]),target_gyro=diag[8],edge_result=int(diag[9]),integral=0)
                if stop: self.status='控制器停车'
                elif not departure and self.progress>=t.n*c['laps']+self.launch:
                    if self.off_frames:
                        self.status='累计里程达标（曾偏离）'
                    elif (not c['start'] and c['map'] in ('ring','final') and
                          any(o.turns<c['laps'] for o in self.ring_observers)):
                        self.status='累计里程达标（环岛未绕完）'
                    else:
                        self.status='完赛'
                elif now>=c['limit']: self.status='达到时限'
                if self.status: break
            self._integrate((0,0) if stop else pwm)
        self.frames.append(rec)
        if self.first is None and (abs(err)>.10 or rec['stop'] or rec['slip'] or departure):
            self.first=idx
        out=dict(rec)
        if images:
            img=Image.fromarray(ipm).convert('RGB')
            d=ImageDraw.Draw(img)
            # Batch the scanlines on either side of the marker, preserving pixel overlap.
            cut=next((i+1 for i,row in enumerate(rows) if row[0]==rec['row']),len(rows))
            for group in (rows[:cut],rows[cut:]):
                if not group: continue
                for column,color in enumerate(('#ff5343','#327aff','#00bf79'),1):
                    d.point([(row[column],row[0]) for row in group],color)
                y,_,_,m=group[-1]
                if y==rec['row'] and m>=0: d.ellipse((m-3,y-3,m+3,y+3),outline='#fc9b10',width=2)
            self.capture_png = None if raw is frame else png(Image.fromarray(raw))
            out.update(raw=png(Image.fromarray(frame)),overlay=png(img))
        if self.status: self.close()
        return out

    def summary(self):
        return dict(status=self.status or '进行中',frames=len(self.frames),first=self.first,splits=list(self.splits),
                    departure=self.first_departure,returned=self.first_return,off_frames=self.off_frames,
                    rms=100*sqrt(self.sumsq/max(1,len(self.frames))),peak=self.peak*100,
                    slips=self.slips,version=self.version,map_id=self.map_id)
