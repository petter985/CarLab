"""Planar PVC track, metric sampling and camera. World +Y points up, yaw positive left."""
import json, math
from math import cos, sin, pi
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from native import ROOT
import race
from bridge import Bridge

NAMES={'oval':'基础椭圆','s':'连续 S 弯','hairpin':'急弯回头','cross':'八字十字','ring':'侧环岛组合','zebra':'斑马线','complex':'综合练习'}
NAMES['final']=race.TITLE
def course(key):
    if key=='final': return race.build()
    if key in ('oval','cross','ring','zebra'):
        data=json.loads((ROOT/(('oval' if key=='zebra' else key)+'.json')).read_text('utf8'))
        if key=='zebra': data['objects']=[dict(kind='zebra',primitive=0,along=1.6)]
        return data
    if key not in NAMES: raise ValueError('未知赛道')
    # Opposite identical halves give exact closure, including the S section.
    r=.51 if key=='hairpin' else 1.06
    half=[2.6,(180,r)]
    if key=='s': half=[1.2,(45,.95),(-90,.95),(45,.95),1.2,(180,r)]
    if key=='complex': half=[1.8,(55,.85),(-55,.85),1.6,(90,.76),1.7,(90,.95)]
    parts=[]
    x=y=h=0.
    for entry in half*2:
        if isinstance(entry,tuple):
            angle,rad=entry
            side=1 if angle>0 else -1
            cx,cy=x-side*rad*sin(h),y+side*rad*cos(h)
            a=math.degrees(h)-side*90
            parts.append(dict(kind='arc',centre=[cx,cy],start_deg=a,end_deg=a+angle,radius=rad))
            h+=math.radians(angle)
            x,y=cx+side*rad*sin(h),cy-side*rad*cos(h)
        else:
            a=[x,y]
            x+=entry*cos(h); y+=entry*sin(h)
            parts.append(dict(kind='line',a=a,b=[x,y]))
    return dict(primitives=parts,start=[0,0,0],road_width=.45,units='m',name=NAMES[key])

def sample(p):
    if p['kind']=='line':
        a,b=np.array([p['a'],p['b']],float)
        length=float(np.linalg.norm(a-b))
    elif p['kind']=='arc':
        a,b=np.radians([p['start_deg'],p['end_deg']])
        length=abs(b-a)*float(p['radius'])
    else: raise ValueError('只接受直线和圆弧图元')
    if not .00001<length<=150: raise ValueError('图元长度异常')
    n=math.ceil(length/.009)
    if p['kind']=='line': return np.linspace(a,b,n+1)
    t=np.linspace(a,b,n+1)
    return np.column_stack([np.cos(t),np.sin(t)])*p['radius']+p['centre']

class Track:
    def __init__(self,data,width=None):
        if data.get('units','m')!='m': raise ValueError('仅支持米制地图')
        self.width=float(width or data['road_width'])
        if not .2<=self.width<=1: raise ValueError('赛道宽度超出范围')
        parts=data['primitives']
        if not 2<=len(parts)<=600: raise ValueError('请导入已闭合的 .track.json')
        arrays=[]
        total=0
        for p in parts:
            pts=sample(p)
            if pts.ndim!=2 or pts.shape[1]!=2 or not np.isfinite(pts).all() or np.max(abs(pts))>1000: raise ValueError('无效坐标')
            total+=len(pts)
            if total>50000: raise ValueError('地图过长')
            arrays.append(pts)
        if any(np.linalg.norm(a[0]-b[-1])>.035 for a,b in zip(arrays,arrays[-1:]+arrays[:-1])): raise ValueError('赛道存在断口，请先闭合')
        raw=np.vstack([a[:-1] for a in arrays]+[arrays[0][:1]])
        dist=np.r_[0,np.cumsum(np.linalg.norm(np.diff(raw,axis=0),axis=1))]
        self.length=float(dist[-1])
        if self.length<1.5: raise ValueError('赛道过短')
        self.n=math.ceil(self.length/.01)
        self.ds=self.length/self.n
        self.xy=np.stack([np.interp(np.arange(self.n)*self.ds,dist,u) for u in raw.T],axis=1)
        self.tangent=np.roll(self.xy,-1,axis=0)-np.roll(self.xy,1,axis=0)
        self.heading=np.arctan2(self.tangent[:,1],self.tangent[:,0])
        x,y,h=map(float,data['start'])
        if not all(map(math.isfinite,(x,y,h))): raise ValueError('发车点无效')
        self.origin=int(np.argmin(((self.xy-[x,y])**2).sum(axis=1)+.05*(1-np.cos(self.heading-h))))
        self.floor=self.xy.min(axis=0)-.65
        size=self.xy.max(axis=0)+.65-self.floor
        self.scale=min(190,4200/max(size))
        if self.scale<50: raise ValueError('场地过大，请缩小到 80 m 以内')
        im=Image.new('L',tuple(np.ceil(size*self.scale).astype(int)),38)
        draw=ImageDraw.Draw(im)
        def pixels(points): return [tuple(v) for v in np.rint((np.array(points)-self.floor)*self.scale).astype(int).tolist()]
        draw.line(pixels(raw),fill=225,width=round(self.width*self.scale),joint='curve')
        self.marks=[]
        self.kinds=[]
        self.bridges=[]
        self.warnings=[]
        for mark in data.get('objects',[]):
            kind=mark['kind']
            arr=arrays[mark['primitive']]
            i=min(len(arr)-2,max(0,round(mark['along']/np.linalg.norm(arr[1]-arr[0]))))
            d=arr[i+1]-arr[i]; d/=np.linalg.norm(d)
            side=np.array([-d[1],d[0]])
            if kind=='ramp':
                if parts[mark['primitive']]['kind']!='line': raise ValueError('坡桥应放在直道')
                bridge=Bridge(arr[i],d,self.width,mark)
                self.bridges.append(bridge)
                self.marks.append(bridge.poly)
                self.kinds.append(kind)
                continue
            if kind=='zebra': boxes=[(.1,.025,j*.05,18) for j in range(-4,5)]
            elif kind=='brick':
                boxes=[(.24,.115,mark.get('offset',.16),85)]
                self.warnings.append('红砖仅模拟俯视遮挡，无碰撞')
            else:
                self.warnings.append('未建模的设施已忽略')
                continue
            for l,w,offset,color in boxes:
                poly=[arr[i]+side*(offset+b*w/2)+d*(a*l/2) for a,b in ((-1,-1),(-1,1),(1,1),(1,-1))]
                draw.polygon(pixels(poly),fill=color)
                self.marks.append(np.array(poly).tolist())
                self.kinds.append(kind)
        self.texture=np.array(im.filter(ImageFilter.GaussianBlur(.7)))
        self.window=np.arange(-18,19)

    def locate(self,x,y,last):
        # A local search follows the requested traversal through overlapping lanes.
        idx=(last+self.window)%self.n
        delta=[x,y]-self.xy[idx]
        j=int(np.argmin((delta**2).sum(axis=1)))
        k=int(idx[j]); h=self.heading[k]
        error=-sin(h)*delta[j,0]+cos(h)*delta[j,1]
        return k,int(self.window[j]),float(error),float(np.linalg.norm(delta[j]))

    def info(self):
        return dict(path=self.xy[::3].round(4).tolist(),width=self.width,length=self.length,
                    marks=self.marks,kinds=self.kinds,warnings=sorted(set(self.warnings)),origin=self.origin/self.n)

    def pose(self,x,y,h):
        for bridge in self.bridges:
            z,pitch=bridge.pose(x,y,h)
            if z: return z,pitch
        return 0.,0.

# Ground calibration hypothesis from the local camera mapping. No control logic here.
H=np.array([[.195514,-.192586,2.287079],[.003823,.008487,4.213841],[-.000284,-.001951,.237925]])
ZOU_H=np.array([[-.373500,.407359,-72.087307],[0,.071048,-51.245684],[0,.002520,-.817953]])

def zou_undistort(u,v):
    # Invert the lens polynomial used by ImagePerspective1_Init to synthesize raw pixels.
    fx,fy,cx,cy=92.055875,92.320304,166.461189,115.837917
    xd,yd=(u-cx)/fx,(v-cy)/fy
    x,y=xd,yd
    for _ in range(12):
        r=x*x+y*y
        radial=1+r*(-.014048+r*(-.013327+r*.002692))
        tx=-.003648*x*y-.001394*(r+2*x*x)
        ty=-.001824*(r+2*y*y)-.002788*x*y
        x,y=(xd-tx)/radial,(yd-ty)/radial
    return fx*x+cx,fy*y+cy
def project(mat,x,y):
    z=mat[2,0]*x+mat[2,1]*y+mat[2,2]
    z=np.where(abs(z)<1e-7,1e-7,z)
    return tuple((mat[i,0]*x+mat[i,1]*y+mat[i,2])/z for i in (0,1))

class Camera:
    def __init__(self,c,track):
        self.c=c
        self.t=track
        self.rand=np.random.default_rng(c['seed'])
        zou=c['mode']=='zou'
        height,width=(240,320) if zou else (120,188)
        v,u=np.indices((height,width),dtype=float)
        self.col=u*188/width
        if zou and c['camera']=='ipm':
            scale=c['zou_scale']
            self.matrix=ZOU_H@np.array([[0,1/scale,159],[-1/scale,0,239+c['near']/scale],[0,0,1]])
            u,v=zou_undistort(u+.5,v+.5)
            u+=.5
            v+=.5
        elif c['camera']=='ipm':
            # bottom row offset and metric scale are estimates, not measured intrinsics
            self.matrix=H@np.array([[0,1/c['scale'],91],[-1/c['scale'],0,89+c['near']/c['scale']],[0,0,1]])
        else:
            pitch=math.radians(c['pitch'])
            f=width*.5/math.tan(math.radians(c['fov']/2))
            a,b=cos(pitch),sin(pitch)
            cx,cy=(width-1)/2,(height-1)/2
            self.matrix=np.array([[cx*a,f,cx*b*c['height']],[cy*a-f*b,0,(cy*b+f*a)*c['height']],[a,0,b*c['height']]])
        forward,right=project(np.linalg.inv(self.matrix),u,v)
        self.valid=(forward>.02)&(forward<5)&(abs(right)<5)
        self.f=(np.where(self.valid,forward,0)*track.scale).astype('f')
        self.r=(np.where(self.valid,right,0)*track.scale).astype('f')
        if track.bridges: self.metric=(self.f/track.scale,self.r/track.scale)
        self.boundary=[]
        for col in (0,width-1):
            ok=np.flatnonzero(self.valid[:,col]&(forward[:,col]<1.65))
            for j in ([ok[-1],ok[0]] if len(ok) else []):
                self.boundary.append([float(forward[j,col]),float(right[j,col])])

    def render(self,x,y,h,seconds):
        t,c=self.t,self.c
        for bridge in t.bridges:
            rays=bridge.rays(x,y,h,*self.metric,c['height'])
            if rays is not None:
                ix=np.rint((x-t.floor[0]+rays[0])*t.scale).astype(np.int32)
                iy=np.rint((y-t.floor[1]+rays[1])*t.scale).astype(np.int32)
                break
        else:
            a,b=cos(h),sin(h)
            ix=np.rint((x-t.floor[0])*t.scale+a*self.f+b*self.r).astype(np.int32)
            iy=np.rint((y-t.floor[1])*t.scale+b*self.f-a*self.r).astype(np.int32)
        height,width=t.texture.shape
        ok=(ix>=0)&(iy>=0)&(ix<width)&(iy<height)&self.valid
        ix.clip(0,width-1,out=ix)
        iy.clip(0,height-1,out=iy)
        frame=t.texture[iy,ix]
        frame[~ok]=38
        active=c['onset']<=seconds<c['onset']+c['duration']
        if c['light']==1 and not c['noise'] and not c['blur'] and (not active or c['event']=='none'):
            return frame,False
        frame=frame.astype('f')
        if active:
            event=c['event']
            if event=='shadow': frame[self.col<110]*=.46
            if event=='glare': frame[(self.col>=36)&(self.col<162)]+=115
            if event=='left': frame[self.col<94]=225
            if event=='right': frame[self.col>=94]=225
            if event=='blind': frame[:]=38
        frame*=c['light']
        if c['noise']: frame+=self.rand.standard_normal(frame.shape,dtype='f')*c['noise']
        im=Image.fromarray(frame.clip(0,255).astype('uint8'))
        if c['blur']: im=im.filter(ImageFilter.GaussianBlur(c['blur']))
        return np.asarray(im),active and c['event']!='none'
