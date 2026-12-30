"""Approximate reconstruction from the landscape race video. Distances in metres."""
import math
import re

TITLE = '国赛录像 · 双环四连弯'
START = 2.45   # absolute movie clock, first motion
# Fitted scenario only. The controller never reads the timing gates.
PRESET = dict(map='final',mode='zou',speed=4.3,hz=100,grip=3.,top=9.,tau=28,
              zou_ticks=18600,gp=17.,zou_kp=.24,zou_kd=.02,limit=90)

class RingAudit:
    """Score directed winding about a full-circle primitive using the actual car centre.
    This observer has no connection to controller inputs or lap progress.
    """
    def __init__(self,arc,width):
        self.x,self.y=arc['centre']
        self.radius=arc['radius']
        self.half=width/2
        self.sign=1 if arc['end_deg']>arc['start_deg'] else -1
        self.zero=math.radians(arc['start_deg'])
        self.prev=self.angle=None
        self.turns=0
        self.exiting=False

    def sample(self,x,y):
        dx,dy=x-self.x,y-self.y
        if abs(math.hypot(dx,dy)-self.radius)>self.half:
            self.prev=self.angle=None
            self.exiting=False
        elif not self.exiting:
            phi=math.remainder(self.sign*(math.atan2(dy,dx)-self.zero),math.tau)
            if self.prev is not None:
                if self.angle is None:
                    if -.5<self.prev<=0 and 0<phi<.5: self.angle=phi
                else:
                    self.angle+=math.remainder(phi-self.prev,math.tau)
                    if self.angle>=math.tau-1e-9:
                        self.turns+=1
                        self.angle=None
                        self.exiting=True
                    elif self.angle<0:
                        self.angle=None
            self.prev=phi
        return 360*self.turns+int(math.degrees(self.angle or 0))

def ring_observers(data,width):
    return [RingAudit(p,width) for p in data['primitives'] if p['kind']=='arc'
            and abs(abs(p['end_deg']-p['start_deg'])-360)<1e-6]

def timing_gates(data,track=None):
    if 'video_start_s' in data:
        # A new recording carries its own launch clock and one lap of ordered gates.
        if track is None:
            from world import Track
            track=Track(data)
        gates=data.get('video_gates',[])
        start=data['video_start_s']
        def valid(v):
            return type(v) in (int,float) and 0<=v<=86400
        if not valid(start) or not isinstance(gates,list) or not 2<=len(gates)<=100:
            raise ValueError('录像需要发车时刻和 2 到 100 个路标')
        dist=stamp=-1
        for g in gates:
            if (not isinstance(g,dict) or not isinstance(g.get('name'),str)
                    or not re.fullmatch(r'[\w\u4e00-\u9fff][\w .()（）·-]{0,23}',g['name'])
                    or not valid(g.get('at')) or not valid(g.get('video'))
                    or g['at']<=dist or g['video']<=stamp):
                raise ValueError('检查路标名称、递增里程和递增录像时间')
            dist,stamp=g['at'],g['video']
        first=gates[0]['at']
        if first>=track.length or abs(dist-first-track.length)>.01:
            raise ValueError('两次过线间的里程须等于赛道一圈')
        return [*gates[:-1],dict(gates[-1],at=first+track.length)]
    # Old exported runs used fewer gates. Keep their geometry and their original
    # timing references. Never interpret arbitrary names from imported JSON as UI.
    ref=build()
    if any(data.get(k)!=v for k,v in ref.items() if k!='video_gates'): return []
    gates=data.get('video_gates')
    if gates==ref['video_gates']: return gates
    legacy=[g for g in ref['video_gates'] if g['name'] not in
            ('长直入口','第二回环','第四回环','末段红砖')]
    return legacy if gates==legacy else []

def split(gates,previous,idx,now):
    i=len(previous)
    g=gates[i]
    elapsed=round(now-previous[0]['time'],4) if i else 0.
    video=round(g['video']-gates[0]['video'],2)
    return dict(name=g['name'],i=idx,time=now,sim=elapsed,video=video,
                delta=round(elapsed-video,4),
                segment=round(elapsed-previous[-1]['sim'],4) if i else 0.,
                video_segment=round(video-previous[-1]['video'],2) if i else 0.)

def build():
    parts, objects, gates = [], [], []
    x, y, h, s = 0., 0., math.pi/2, 0.

    def line(end):
        """Continue on the current axis to an absolute coordinate."""
        nonlocal x,y,s
        length = (end-x)/math.cos(h) if abs(math.cos(h))>.5 else (end-y)/math.sin(h)
        assert length > 0
        a = [x,y]
        x += length*math.cos(h)
        y += length*math.sin(h)
        parts.append(dict(kind='line',a=a,b=[x,y]))
        s += length
        return length

    def turn(angle,r):
        nonlocal x,y,h,s
        signed = math.copysign(r,angle)
        u,v = x-signed*math.sin(h),y+signed*math.cos(h)
        a = math.degrees(h)-math.copysign(90,angle)
        parts.append(dict(kind='arc',centre=[u,v],radius=r,start_deg=a,end_deg=a+angle))
        h += math.radians(angle)
        x,y = u+signed*math.sin(h),v-signed*math.cos(h)
        s += abs(math.radians(angle))*r

    def gate(name,stamp,back=0):
        gates.append(dict(name=name,at=round(s-back,4),video=round(stamp-START,2)))

    def obj(kind,along,**kw):
        objects.append(dict(primitive=len(parts)-1,kind=kind,along=along,**kw))

    length=line(1.24)
    obj('zebra',.62)
    gate('起点过线',2.7,length-.62)
    turn(-90,.54); line(1.43); turn(180,.55); line(.55); turn(-90,.55)
    line(5.25); turn(-90,.55); line(1.98)
    gate('近环入口',4.95)
    turn(-360,.67)
    gate('近环出口',6.05)
    line(2.94); turn(-90,.56); line(3.94); turn(180,.56)
    gate('长直入口',7.48)

    # Distant switchbacks are partially occluded. Keep both crossings on tangents.
    line(15.54); turn(90,.56); line(1.67); turn(90,.56)
    line(13.55); turn(90,.55); line(2.94); turn(-180,.95)
    line(1.98)
    gate('远环入口',12.45)
    turn(-360,.64)
    gate('远环出口',13.55)
    line(.56); turn(-90,.56)
    line(16.60); obj('brick',1.05,offset=-.166)
    turn(-90,.56); line(5.34); turn(-90,.56)
    line(15.66); turn(-90,.56); line(2.48); turn(180,.53)
    line(5.34); turn(-90,.56)
    length=line(2.16)
    obj('ramp',length-2.25,height=.12,angle=12,radius=.15,platform=.32)
    gate('坡桥中央',22.1,2.25)
    turn(-90,.56)
    line(4.06)
    gate('第一回环',23.1)
    turn(-270,.56)
    line(-.59); gate('第二回环',24.46); turn(270,.59)
    line(2.16)
    gate('第三回环',26.0)
    turn(-270,.54)
    line(-2.06); gate('第四回环',27.21); turn(270,.56)
    length=line(.56); obj('brick',length-.58,offset=.16)
    gate('末段红砖',28.28,.58)
    turn(-90,.56); line(0.)
    assert math.hypot(x,y)<1e-6
    gate('再次过线',28.93,-.62)
    return dict(name=TITLE,units='m',road_width=.45,start=[0,0,math.pi/2],
                primitives=parts,objects=objects,video_gates=gates)
