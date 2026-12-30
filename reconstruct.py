"""Turn reviewed video observations into reusable CarLab maps. No controller tuning."""
import argparse
import json
import math
from pathlib import Path

def project_shot(shot):
    """Map pixels to the ground in one fixed view. Controls and checks are u,v,X,Y."""
    import numpy as np
    pts = np.asarray(shot["controls"], float)
    if pts.ndim != 2 or pts.shape[1] != 4 or len(pts) < 4 or not np.isfinite(pts).all():
        raise ValueError("每个固定视角至少需要四组 [u,v,X,Y] 对应点")

    def normalize(p):
        center = p.mean(axis=0)
        scale = np.linalg.norm(p-center, axis=1).mean()
        if scale < 1e-9:
            raise ValueError("控制点重合")
        transform = np.eye(3)
        transform[:2, 2] = -center
        transform[:2] /= scale
        return (p-center)/scale, transform

    src, a = normalize(pts[:, :2])
    dst, b = normalize(pts[:, 2:])
    rows = []
    for (u,v), (x,y) in zip(src, dst):
        rows.extend([[u,v,1,0,0,0,-u*x,-v*x,-x],
                     [0,0,0,u,v,1,-u*y,-v*y,-y]])
    _, singular, vt = np.linalg.svd(rows)
    if singular[7] < singular[0]*1e-8:
        raise ValueError("控制点退化，请选择分散且不共线的地面点")
    H = np.linalg.inv(b) @ vt[-1].reshape(3,3) @ a
    if np.linalg.matrix_rank(H) < 3:
        raise ValueError("地面投影不可逆")

    def apply(p):
        q = np.column_stack((p,np.ones(len(p)))) @ H.T
        if not np.isfinite(q).all() or np.any(abs(q[:,2]) < 1e-8):
            raise ValueError("测点接近投影地平线或数值无效")
        return q[:,:2]/q[:,2,None]

    def rms(data):
        p = np.asarray(data,float)
        return float(np.sqrt(np.mean(np.sum((apply(p[:,:2])-p[:,2:])**2, axis=1))))

    ground = apply(np.asarray(shot['pixels'],float))
    output = dict(xy_m=ground.tolist(), fit_rms_m=rms(pts),
                  check_rms_m=rms(shot['checks']) if shot.get('checks') else None,
                  step_m=np.linalg.norm(np.diff(ground,axis=0),axis=1).tolist())
    if len(ground) >= 3:
        p = ground-ground.mean(axis=0)
        A = np.column_stack((2*p,np.ones(len(p))))
        coef,_,rank,_ = np.linalg.lstsq(A,(p*p).sum(axis=1),rcond=None)
        if rank == 3:
            center = ground.mean(axis=0)+coef[:2]
            radii = np.linalg.norm(ground-center,axis=1)
            output.update(circle_center_m=center.tolist(),radius_m=float(radii.mean()),
                          radial_rms_m=float(radii.std()))
    return output


def build(spec):
    """Heading in degrees, left positive. Keep route order through crossings."""
    x,y,h = spec.get('start',[0,0,0])
    h = math.radians(h)
    route = dict(name=spec['name'],units='m',road_width=spec['width_m'],start=[x,y,h],
                 primitives=[],objects=spec.get('objects',[]),evidence=spec.get('evidence',{}))
    if not .25 <= route['road_width'] <= .8:
        raise ValueError('CarLab 试跑道宽范围为 0.25 到 0.8 m')
    lengths = []
    for item in spec['segments']:
        if item[0] == 'line':
            _,length = item
            a = [x,y]
            x += length*math.cos(h)
            y += length*math.sin(h)
            part = dict(kind='line',a=a,b=[x,y])
        elif item[0] == 'turn':
            _,deg,r = item
            if r <= 0 or not 0 < abs(deg) <= 360:
                raise ValueError('转弯须指定非零角度和正半径')
            radius = math.copysign(r,deg)
            u,v = x-radius*math.sin(h),y+radius*math.cos(h)
            begin = math.degrees(h)-math.copysign(90,deg)
            part = dict(kind='arc',centre=[u,v],radius=r,start_deg=begin,end_deg=begin+deg)
            h += math.radians(deg)
            x,y = u+radius*math.sin(h),v-radius*math.cos(h)
            length = abs(math.radians(deg))*r
        else:
            raise ValueError('图元只支持 line 或 turn')
        if not 0 < length <= 150:
            raise ValueError('图元长度超出范围')
        route['primitives'].append(part)
        lengths.append(length)
    x0,y0,h0 = route['start']
    gap = math.hypot(x-x0,y-y0)
    angle = math.degrees(math.remainder(h-h0,2*math.pi))
    if gap > .035 or abs(angle) > .5:
        raise ValueError(f'未闭合，终点相对起点 dx={x-x0:.4f} m, dy={y-y0:.4f} m, 航向差={angle:.3f}°')
    for obj in route['objects']:
        i = obj['primitive']
        if not 0 <= i < len(lengths) or not 0 <= obj['along'] <= lengths[i]:
            raise ValueError('设施位置超出图元范围')
    ends=[]
    for length in lengths:
        ends.append(round((ends[-1] if ends else 0)+length,9))
    # Standalone use requires only Python. Match CarLab's chord sampling on arcs.
    distance=0.
    for part,length in zip(route['primitives'],lengths):
        n=math.ceil(length/.009)
        distance+=length if part['kind']=='line' else 2*n*part['radius']*math.sin(length/(2*n*part['radius']))
    if not 2<=len(lengths)<=600 or distance<1.5:
        raise ValueError('赛道应包含 2 到 600 个图元，且总长至少 1.5 m')
    if spec.get('gates'):
        start = route['video_start_s'] = spec['video_start_s']
        gates = route['video_gates'] = []
        for name,at,stamp in spec['gates']:
            if at == 'lap' and gates:
                at = gates[0]['at']+distance
            gates.append(dict(name=name,at=at,video=round(stamp-start,6)))
        if (len(gates)<2 or not 0<=start<=86400 or gates[0]['video']<0
                or not 0<=gates[0]['at']<distance
                or not math.isclose(gates[-1]['at']-gates[0]['at'],distance,abs_tol=.01)
                or any(a['at']>=b['at'] or a['video']>=b['video'] for a,b in zip(gates,gates[1:]))):
            raise ValueError('检查两次过线位置、起步时刻、里程和时间顺序')
    return route,dict(length_m=distance,gap_m=gap,heading_gap_deg=angle,segment_ends_m=ends)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('observations',type=Path)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--project',action='store_true',help='project one fixed-camera shot only')
    args = parser.parse_args()
    values = json.loads(args.observations.read_text(encoding='utf-8-sig'))
    if args.project:
        print(json.dumps(project_shot(values),ensure_ascii=False,allow_nan=False))
    else:
        course,stats = build(values)
        path = args.out or args.observations.with_suffix('.track.json')
        with path.open('x',encoding='utf8') as stream:
            stream.write(json.dumps(course,ensure_ascii=False,indent=2,allow_nan=False))
        print(path)
        print(json.dumps(stats,ensure_ascii=False))
