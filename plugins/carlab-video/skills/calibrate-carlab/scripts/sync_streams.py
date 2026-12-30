"""Index independent camera and logger clocks against common physical events."""
import argparse
import csv
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np
from telemetry import load


def video(path):
    exe=shutil.which('ffmpeg')
    if not exe:
        import imageio_ffmpeg
        exe=imageio_ffmpeg.get_ffmpeg_exe()
    cmd=[exe,'-nostdin','-hide_banner','-nostats','-copyts','-protocol_whitelist','file,pipe',
         '-i',str(path.resolve()),'-map','0:v:0','-an','-sn','-dn',
         '-vf','scale=64:48,format=gray,showinfo','-fps_mode','passthrough','-f','null','-']
    ticks=[]; repeated=[]; prev=None; base=None; last=''
    with subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                          encoding='utf8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            for line in proc.stderr:
                last=line
                if 'showinfo' not in line:
                    continue
                clock=re.search(r'config in time_base:\s*(\d+)/(\d+)',line)
                if clock:
                    scale=1000*int(clock[1])/int(clock[2])
                    if base is not None and base!=scale:
                        raise ValueError('时间基有变化，须分段分析')
                    base=scale
                m=re.search(r'\bn:\s*(\d+)\s+pts:\s*(\S+).*?\bchecksum:([0-9A-Fa-f]+)',line)
                if not m:
                    continue
                if int(m[1])!=len(ticks) or base is None:
                    raise ValueError('视频帧编号不连续，须分段分析')
                ticks.append(int(m[2])*base)
                repeated.append(m[3]==prev)
                prev=m[3]
            if proc.wait() or len(ticks)<2:
                raise ValueError('无法可靠读取视频显示时间戳 '+last[:120])
        finally:
            if proc.poll() is None:
                proc.kill()
    return np.array(ticks)-ticks[0], repeated


def clock(t, events, reference, primary=False, tolerance=25.):
    if not np.isfinite(t).all() or len(t)<2:
        raise ValueError('时钟数据不完整')
    dt=np.diff(t)
    med=float(np.median(dt))
    out=dict(count=len(t),duration_ms=round(float(t[-1]),3),step_ms=round(med,4),
             nonpositive=int((dt<=0).sum()),long_intervals=int((dt>1.5*med).sum()))
    for value in events.values():
        if not (0<=float(value)<=t[-1]+1e-6):
            raise ValueError('同步事件超出流时长')
    def skip(status):
        return dict(out,status=status),np.full(len(t),np.nan)
    if out['nonpositive']:
        return skip('时间重复或回退，须分段核查')
    if primary:
        return dict(out,status='基准'),t
    labels=sorted(events.keys() & reference.keys(),key=lambda n:float(events[n]))
    out['events']=labels
    if not labels:
        return skip('未对齐')
    x=np.array([float(events[n]) for n in labels])
    y=np.array([float(reference[n]) for n in labels])
    if (np.diff(x)<=0).any() or (np.diff(y)<=0).any():
        return skip('事件次序冲突')
    if len(x)==1:
        slope=1.
        offset=y[0]-x[0]
        status='单点粗对齐，漂移未知'
    else:
        slope,offset=np.polyfit(x,y,1)
        status='两点估计，残差未验证' if len(x)==2 else '多点估计'
        residual=abs(x*slope+offset-y)
        out.update(max_residual_ms=round(float(max(residual)),4),span_ms=round(float(x[-1]-x[0]),3))
        if max(residual)>tolerance:
            return skip('事件残差过大，核对剪辑、传输抖动和事件时间')
        if abs(slope-1)>.01:
            return skip('钟速相差超过 1%，核对变速、短基线或时间单位')
        if (x[-1]-x[0])<.5*t[-1]:
            status+='，覆盖不足一半'
    out.update(offset_ms=round(float(offset),4),scale=round(float(slope),9))
    return dict(out,status=status),t*slope+offset


def sync(job,index=None):
    config=json.loads(job.read_text('utf-8-sig'))
    primary=config['reference']
    streams=config['streams']
    ref=streams[primary].get('events_ms',{})
    tolerance=float(config.get('tolerance_ms',25.))
    if not math.isfinite(tolerance) or tolerance<=0:
        raise ValueError('同步误差阈值应为正')
    summary={}
    times={}
    starts={}
    ref_clock=streams[primary].get('clock_id')
    for name in [primary]+[k for k in streams if k!=primary]:
        spec=streams[name]
        path=job.parent/spec['path']
        if spec['kind'] in ('external','onboard'):
            local,repeat=video(path)
        elif spec['kind'] in ('encoder','gyro','controller','log'):
            data,_=load(path,spec.get('map',{}))
            starts[name]=float(data['t_ms'][0])
            local=data['t_ms']-starts[name]
            repeat=None
        else:
            raise ValueError('未知数据类型 '+str(spec['kind']))
        result,aligned=clock(local,spec.get('events_ms',{}),ref,name==primary,tolerance)
        if (name!=primary and name in starts and primary in starts and ref_clock
                and spec.get('clock_id')==ref_clock and not result['nonpositive']):
            offset=starts[name]-starts[primary]
            errs=[abs(float(spec['events_ms'][label])+offset-float(ref[label])) for label in result['events']]
            if errs and max(errs)>tolerance:
                result.update(status='同源时钟和事件矛盾，核查时间基准')
                aligned=np.full(len(local),np.nan)
            else:
                result.update(status='同源时钟',offset_ms=offset,scale=1.)
                aligned=local+offset
        if repeat is not None:
            result['unchanged_previews']=sum(repeat)
        if name==primary and result['nonpositive']:
            raise ValueError('基准时钟不连续，须先分段')
        if name!=primary:
            result['outside_reference']=int(((aligned<0)|(aligned>times[primary][0][-1])).sum())
        summary[name]=result
        times[name]=(local,aligned,repeat)
    if index:
        with index.open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(['stream','sample_index','local_ms','reference_ms','status','same_preview'])
            for name,(local,aligned,repeat) in times.items():
                for i,(x,y) in enumerate(zip(local,aligned)):
                    w.writerow([name,i,round(x,5),round(y,5) if math.isfinite(y) else '',
                                summary[name]['status'],int(repeat[i]) if repeat is not None else ''])
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('job',type=Path)
    p.add_argument('--index',type=Path)
    args=p.parse_args()
    try:
        print(json.dumps(sync(args.job,args.index),ensure_ascii=False,allow_nan=False))
    except (ValueError,KeyError,OSError,ImportError) as e:
        print('对齐失败',str(e)[:300],file=sys.stderr)
        sys.exit(1)
