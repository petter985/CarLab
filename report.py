"""Export reproducible runs and compare controllers without a GUI."""
import argparse,base64,csv,json
from datetime import datetime
from pathlib import Path
from sim import Run
from native import CODE
from storage import data_root
from world import NAMES
import race

def folder(root):
    path=root/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    path.mkdir(parents=True)
    return path

def save(run,root,shots=()):
    out=folder(root)
    summary=run.summary()
    if run.gates:
        with (out/'splits.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(['路标','录像估计_s','仿真_s','仿真减录像_s','仿真帧号_从0开始',
                        '原片时刻_s','录像分段估计_s','仿真分段_s','分段差_s'])
            for i,g in enumerate(run.gates):
                split=run.splits[i] if i<len(run.splits) else None
                ref=round(g['video']-run.gates[0]['video'],2)
                segment=round(g['video']-run.gates[i-1]['video'],2) if i else 0.
                w.writerow([g['name'],ref,*([split['sim'],split['delta'],split['i']] if split else ['','','']),
                            round(run.movie_start+g['video'],4),segment,
                            *([split['segment'],round(split['segment']-segment,4)] if split else ['',''])])
    with (out/'frames.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=run.frames[0].keys())
        w.writeheader()
        w.writerows(run.frames)
    payload=dict(params=run.c,course=run.data,summary=summary)
    if getattr(run,'source_path',None):payload['controller_source']=run.source_path
    (out/'run.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf8')
    # Keep a compact record of the lead-up to a fault for automatic triage.
    frames=run.frames
    focus=run.first if run.first is not None else max(range(len(frames)),key=lambda i:abs(frames[i]['err']))
    keys=('i','time','err','angle','speed','yaw','lost_l','lost_r','row','cross','ring','zebra','stop','event','slip','line_side','target_gyro',
          'mid_source','held_frames','ring_hold','angle_valid','preview_actual','stop_flag')
    events={n for n in (run.first_departure,run.first_return) if n is not None}
    samples=sorted({0,len(frames)-1,*(j for i in (focus,*events)
                    for j in range(max(0,i-15),min(len(frames),i+8)) if (j-i)%3==0)})
    small=[dict({k:round(frames[i][k],4) for k in keys if k in frames[i]},departure=frames[i]['departure']) for i in samples]
    (out/'focus.json').write_text(json.dumps(dict(summary=summary,focus=focus,samples=small),
                                              ensure_ascii=False,separators=(',',':')),encoding='utf8')
    for frame in shots:
        for name in ('raw','overlay'):
            if frame and frame.get(name):
                (out/f"{frame['i']:05d}_{name}.png").write_bytes(base64.b64decode(frame[name]))
    return out

def trial(params,root,custom=None,source=CODE,plugin=None):
    s=Run(params,custom,source,plugin)
    try:
        shots=[]
        while not s.status:
            last=s.step(True)
            if last['i'] in (s.first,s.first_departure,s.first_return): shots.append(last)
        path=save(s,root,[*shots,last])
        summary=s.summary()
        splits=summary.pop('splits')
        lap=splits[-1]['sim'] if splits and len(splits)==len(s.gates) else None
        return dict(mode=s.c['mode'],map=s.c['map'],speed=s.c['speed'],hz=s.c['hz'],**summary,lap_s=lap,
                    off_s=round(s.off_frames/s.c['hz'],4),
                    time=last['time'],progress=last['progress'],path=path.name)
    finally: s.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--modes',default='vision')
    p.add_argument('--maps',default='oval,s,hairpin,cross,ring,zebra,complex')
    p.add_argument('--speeds',default='1.6')
    p.add_argument('--code',type=Path,default=CODE)
    p.add_argument('--plugin',type=Path)
    p.add_argument('--set',action='append',default=[],metavar='key=value')
    p.add_argument('--rerun',type=Path,help='previous run.json')
    p.add_argument('--track',type=Path,help='custom .track.json, optionally with video timing')
    p.add_argument('--final',action='store_true',help='run the video scenario with fitted simulation settings')
    a=p.parse_args()
    if sum(bool(v) for v in (a.track,a.rerun,a.final))>1: p.error('请只选择一种地图来源')
    root=folder(data_root()/'runs')
    items=[]
    if a.rerun:
        prev=json.loads(a.rerun.read_text('utf8'))
        params=prev['params']
        params['map']='custom'
        jobs=[(params,prev['course'])]
    elif a.final:
        jobs=[(race.PRESET.copy(),None)]
    elif a.track:
        course=json.loads(a.track.read_text('utf-8-sig'))
        jobs=[(dict(mode=m,map='custom',width=course['road_width'],speed=float(v)),course)
              for m in a.modes.split(',') for v in a.speeds.split(',')]
    else:
        jobs=[(dict(mode=m,map=k,speed=float(v)),None) for m in a.modes.split(',') for k in a.maps.split(',') for v in a.speeds.split(',')]
    for c,data in jobs:
        c.update(dict(item.split('=',1) for item in a.set))
        row=trial(c,root,data,a.code,a.plugin)
        items.append(row)
        print(row['mode'],row['map'],row['status'],f"{row['progress']:.1%}  RMS {row['rms']:.2f} cm  peak {row['peak']:.2f} cm",flush=True)
        if row['lap_s'] is not None: print(f"两次过线间隔 {row['lap_s']:.2f} s")
        if a.rerun and prev['summary']['version']!=row['version']: print('提示：控制器版本不同')
    with (root/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=items[0].keys());w.writeheader();w.writerows(items)
    print(root)

if __name__=='__main__': main()
