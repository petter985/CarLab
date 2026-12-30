"""Export actual rendered frames. Older exports need an independently checked rerun."""
import base64
import csv
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from sim import Run

NAMES=('raw.mp4','overlay.mp4')


def images(run, frame):
    # References only. Keep no second decoded copy and avoid any per-tick disk I/O.
    return (run.capture_png or frame['raw'],frame['overlay'])


def encoder():
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError,RuntimeError):
        exe=shutil.which('ffmpeg')
        if not exe:
            raise ValueError('未找到 FFmpeg，仍可导出数据。')
        return exe


def encode(frames,hz,channel,dest):
    # Use original sampling times. Nearest-neighbour doubling protects coloured
    # overlays at 4:2:0 subsampling without changing their geometry.
    filters='scale=in_range=full:out_range=full,format=yuv420p' if channel==0 else 'scale=2*iw:2*ih:flags=neighbor,format=yuv420p'
    cmd=[encoder(),'-hide_banner','-loglevel','error','-nostdin','-n',
         '-f','image2pipe','-framerate',str(hz),'-c:v','png','-i','pipe:0','-an',
         '-vf',filters,'-c:v','libx264','-threads','3','-preset','veryfast','-crf','12',
         '-movflags','+faststart']
    if channel==0: cmd+=['-color_range','pc']
    with tempfile.TemporaryFile(dir=dest.parent) as errors:
        with subprocess.Popen(cmd+[str(dest)],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                              stderr=errors,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            try:
                try:
                    with proc.stdin as pipe:
                        for pair in frames:
                            pipe.write(base64.b64decode(pair[channel],validate=True))
                except BrokenPipeError:
                    pass
                if proc.wait(timeout=120) or not dest.is_file() or not dest.stat().st_size:
                    errors.seek(0)
                    raise ValueError('视频编码失败 '+errors.read(500).decode('utf8','replace'))
            finally:
                if proc.poll() is None:
                    proc.kill()


def export_pair(out,frames,hz):
    if len(frames)<2:
        raise ValueError('请先开始试跑，至少需要两帧才能导出视频。')
    if any((out/name).exists() for name in NAMES):
        raise ValueError('目录中已有视频，不覆盖原文件。')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage=Path(tmp)
        for i,name in enumerate(NAMES):
            encode(frames,hz,i,stage/name)
        for name in NAMES:
            (stage/name).rename(out/name)
    return dict(count=len(frames),hz=hz)


def reproduce(out,source,plugin):
    # Never take an executable path from an old run or an HTTP request.
    payload=json.loads((out/'run.json').read_text('utf8'))
    c=payload['params']
    summary=payload['summary']
    count=int(summary['frames'])
    if count<2 or count>12001:
        raise ValueError('旧记录的帧数不适合补导视频。')
    r=Run(c,payload['course'],source,plugin)
    pairs=[]
    try:
        if r.version!=summary['version'] or r.map_id!=summary['map_id']:
            raise ValueError('控制器或地图已变化，无法核实原试跑。请导入 run.json 重新试跑。')
        with (out/'frames.csv').open(encoding='utf-8-sig',newline='') as f:
            rows=csv.DictReader(f)
            for i in range(count):
                if r.status: raise ValueError('复跑提前结束，未写视频。')
                frame=r.step(True)
                row=next(rows,None)
                if row!={k:str(v) if v is not None else '' for k,v in r.frames[-1].items()}:
                    raise ValueError(f'第 {i} 帧与原记录不同，已停止补导。')
                pairs.append(images(r,frame))
            if next(rows,None) is not None:
                raise ValueError('原始记录帧数不符。')
        for shot in out.glob('*.png'):
            if not shot.stem[:5].isdigit():continue
            i=int(shot.stem[:5])
            if shot.name==f'{i:05d}_overlay.png':channel=1
            elif shot.name==f'{i:05d}_raw.png' and not (r.c['delay'] or r.c['drop']):channel=0
            else:continue
            if i>=count or base64.b64decode(pairs[i][channel])!=shot.read_bytes():
                raise ValueError(f'关键帧 {i} 与原图不符，已停止补导。')
    finally:
        r.close()
    return pairs,r.c['hz']
