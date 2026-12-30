"""Render the supplied landscape recording and a verified CarLab lap side by side."""
import argparse
import base64
import io
import json
import math
import subprocess
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

from sim import Run

WHITE='#f2f7fb'
MUTED='#a7bccf'
GREEN='#4ee3bb'
ORANGE='#ffb575'
FPS=25

@lru_cache(None)
def font(size,bold):
    return ImageFont.truetype('msyhbd.ttc' if bold else 'msyh.ttc',size)

def label(draw,x,y,s,size=22,color=WHITE,bold=False,anchor='lm'):
    draw.text((x,y),s,font=font(size,bold),fill=color,anchor=anchor)

def background(t,mode):
    im=Image.new('RGB',(1600,1040),'#091521')
    d=ImageDraw.Draw(im)
    label(d,36,42,'CarLab',34,GREEN,True)
    controller={'zou':'走马观碑','vision':'参考算法','lucky':'本机 C'}[mode]
    label(d,209,44,controller+'    /    比赛录像与闭环仿真',27,WHITE,True)
    label(d,1044,45,'首圈同步回放',22,MUTED,False,'rm')
    d.rounded_rectangle((36,678,1043,1006),16,'#122538')
    d.rounded_rectangle((1074,82,1564,1006),16,'#122538')
    label(d,1096,118,'仿真车载视觉',24,WHITE,True)
    label(d,1542,118,'逆透视与识别',20,MUTED,False,'rm')
    label(d,1096,514,'车速   m/s',19,MUTED)
    label(d,1324,514,'横向偏差   cm',19,MUTED)
    label(d,1096,620,'角速度   °/s',19,MUTED)
    label(d,1324,620,'坡桥俯仰   °',19,MUTED)
    d.line((1096,710,1542,710),'#395063',2)
    label(d,1096,746,'最近通过',19,MUTED)
    label(d,1542,746,'累计时间差',19,MUTED,False,'rm')
    label(d,1096,848,'录像估计',20,MUTED)
    label(d,1096,892,'仿真过线计时',20,MUTED)
    label(d,1096,948,'赛道尺寸与动力参数为估计值',18,MUTED)
    label(d,1096,978,'按首次过线对齐，正值表示仿真较慢',18,MUTED)
    lo=t.xy.min(axis=0)
    hi=t.xy.max(axis=0)
    mid=(lo+hi)/2
    rotate=hi[1]-lo[1] >= hi[0]-lo[0]
    width,height=sorted(hi-lo,reverse=True)
    k=min(944/(width+t.width),238/(height+t.width))
    def xy(x,y):
        u,v=x-mid[0],y-mid[1]
        return (round(536+k*v),round(857+k*u)) if rotate else (round(536+k*u),round(857-k*v))
    xy.rotate=rotate
    pts=[xy(*p) for p in t.xy[::3]]
    d.line(pts+[pts[0]],'#d3e1e9',max(2,round(t.width*k)),joint='curve')
    for poly,kind in zip(t.marks,t.kinds):
        d.polygon([xy(*p) for p in poly],{'ramp':'#699dca','brick':'#e26644','zebra':'#1d3042'}[kind])
    label(d,68,707,'仿真轨迹',20,GREEN,True)
    label(d,1010,707,f'估计全长  {t.length:.1f} m',18,MUTED,False,'rm')
    return im,xy

def render(base,xy,trail,f,hit,elapsed):
    im=base.copy()
    d=ImageDraw.Draw(im)
    label(d,1542,42,'过线计时    '+(f'{elapsed:.2f} s' if elapsed>=0 else '发车中'),30,GREEN,True,'rm')
    overlay=Image.open(io.BytesIO(base64.b64decode(f['overlay'])))
    im.paste(overlay.resize((448,336),Image.Resampling.NEAREST),(1095,148))
    for x,y,key in [(1096,559,'speed'),(1324,559,'err'),(1096,665,'yaw'),(1324,665,'pitch_deg')]:
        label(d,x,y,f'{f[key]:.2f}',35,WHITE,True)
    label(d,1096,789,hit['name'][:8] if hit else '等待过线',28,WHITE,True)
    if hit:
        label(d,1542,789,f"{hit['delta']:+.2f} s",30,ORANGE if hit['delta']>0 else GREEN,True,'rm')
        for y,key in [(848,'video'),(892,'sim')]:
            label(d,1542,y,f"{hit[key]:.2f} s",24,WHITE,True,'rm')
    if len(trail)>1: d.line(trail,'#009f80',6,joint='curve')
    x,y=xy(f['x'],f['y'])
    d.ellipse((x-14,y-14,x+14,y+14),'#102031',WHITE,2)
    h=f['h'] if xy.rotate else f['h']+math.pi/2
    d.polygon([(x+r*math.sin(h+a),y+r*math.cos(h+a))
               for r,a in [(14,0),(10,2.38),(6,math.pi),(10,-2.38)]],ORANGE)
    return im

def export(movie,record):
    saved=json.loads(record.read_text(encoding='utf8'))
    summary=saved['summary']
    if (summary['status']!='完赛' or saved['params']['mode'] not in ('zou','lucky','vision')
            or saved['params']['laps']!=1 or not summary['splits']):
        raise ValueError('请选择带录像路标的单圈完赛记录，支持走马观碑、本机 C 和参考算法')
    run=Run(dict(saved['params'],map='custom'),saved['course'])
    legacy='video_start_s' not in run.data
    dest=record.with_name('国赛同步对照.mp4' if legacy else '赛道同步对照.mp4')
    temp=record.with_name('comparison.tmp.mp4')
    try:
        if not run.gates or run.version!=summary['version'] or run.map_id!=summary['map_id']:
            raise ValueError('控制器或地图已变化，请重新试跑')
        start=summary['splits'][0]['time']
        offset=run.movie_start+run.gates[0]['video']-start
        hz=run.c['hz']
        fps=min(hz,FPS)
        # Pad an unseen launch with black instead of inventing pre-roll.
        pad=f'tpad=start_duration={max(0,-offset):.6f}:start_mode=add'
        crop='crop=1920:1080,' if legacy else ''
        # Use presentation timestamps for the variable-rate recording. Discard all audio.
        cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
             '-s','1600x1040','-r',str(fps),'-i','pipe:0','-ss',str(max(0,offset)),'-i',str(movie),
             '-filter_complex',f'[1:v]fps={fps},{crop}scale=1008:568:force_original_aspect_ratio=decrease,'
             f'pad=1008:568:(ow-iw)/2:(oh-ih)/2,setsar=1,{pad}[v];'
             '[0:v][v]overlay=36:82:eof_action=pass,tpad=stop_mode=clone:stop_duration=3[out]',
             '-map','[out]','-an','-c:v','libx264','-threads','4','-preset','veryfast','-crf','17',
             '-pix_fmt','yuv420p','-movflags','+faststart',str(temp)]
        base,xy=background(run.track,run.c['mode'])
        trail=[]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
            while not run.status:
                i=len(run.frames)
                draw=i==round(round(i*fps/hz)*hz/fps) or i==summary['frames']-1
                f=run.step(draw)
                trail.append(xy(f['x'],f['y']))
                if draw:
                    hit=run.splits[-1] if run.splits else None
                    proc.stdin.write(render(base,xy,trail,f,hit,f['time']-start).tobytes())
        if proc.returncode: raise RuntimeError('FFmpeg 导出失败')
        if run.summary()!=summary: raise RuntimeError('复跑与原始记录不一致')
        temp.replace(dest)
        print(dest)
    finally:
        run.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('movie',type=Path)
    parser.add_argument('record',type=Path)
    args=parser.parse_args()
    export(args.movie,args.record)
