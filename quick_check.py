"""Small, repeatable checks for the local point-vision controller."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from datetime import datetime
from tempfile import NamedTemporaryFile

import numpy as np
import native
import race
import report
from storage import data_root
import sim

ROOT = native.ROOT
CACHE = native.CACHE / 'quick'
MODES = ('lucky', 'lucky_ring')


def digest(b):
    return hashlib.sha256(b).hexdigest()


def key(obj):
    return digest(json.dumps(obj, sort_keys=True).encode())


def read(path):
    try:
        return json.loads(path.read_text('utf8'))
    except (FileNotFoundError, ValueError):
        return {}


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', encoding='utf8', dir=path.parent, delete=False) as f:
        json.dump(obj, f, ensure_ascii=False)
    Path(f.name).replace(path)


def snapshot(source, ring, course):
    missing = [n for n in native.PROJECT if not (source/n).is_file()]
    if missing:
        raise ValueError('缺少新版源码 ' + ', '.join(missing))
    files = {n:source/n for n in native.PROJECT}
    adapter = ['sim.py', 'native.py', 'world.py', 'race.py', 'quick_check.py']
    if course == 'oval':
        adapter.append('oval.json')
    if ring:
        adapter.append('point_ring.c')
    files.update({'lab/'+n:ROOT/n for n in adapter})
    files.update({'native/'+p.name:p for p in (ROOT/'native').glob('*.[ch]')})
    if (ROOT/'bridge.py').exists():
        files['lab/bridge.py'] = ROOT/'bridge.py'
    other = {p.name:digest(p.read_bytes()) for p in source.glob('*.[ch]') if p.name not in native.PROJECT}
    return {n:digest(p.read_bytes()) for n,p in files.items()}, other


def changes(old, new):
    names = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    return ','.join(names[:6]) + (f' 等{len(names)}个' if len(names)>6 else '') or '无'


def check(source, params, status=False, force=False):
    mode = params['mode']
    ring = mode == 'lucky_ring'
    track = params['map']
    state = CACHE / (key([str(source), mode, track, params['speed']])+'.json')
    prev = read(state)
    files, other = snapshot(source, ring, track)
    print(f"{mode} {track} {params['speed']}m/s {params['hz']}Hz", end=' · ')
    print('改动 '+changes(prev['files'], files) if prev else '首次检查')
    if prev and other != prev['other']:
        print('未编入仿真的文件有改动 '+changes(prev['other'], other))
    if status:
        print('仅核对文件，上次构建 '+prev.get('version','无'))
        return
    exe = native.build(source, ring=ring)
    identity = key([files, params, exe.stem, digest(exe.read_bytes()), sys.version, np.__version__])
    cached = prev.get('identity') == identity and not force
    if cached and prev.get('record'):
        record = ROOT/prev['record']
        cached = record.parent == data_root()/'runs' and all((record/n).is_file() for n in ('run.json','frames.csv','focus.json'))
    if cached:
        result = prev.copy()
        result.pop("other", None)
    else:
        r = sim.Run(params, source=source)
        try:
            if r.version != exe.stem or not r.driver.points:
                raise RuntimeError('实际控制器与预期不一致')
            while not r.status:
                f = r.step(not r.frames)
                if f['i'] == 0 and not (f.get('overlay') and 'mid_source' in f):
                    raise RuntimeError('缺少新版图像诊断')
            first = r.first_departure
            result = dict(version=r.version, identity=identity, files=files,
                          time=datetime.now().isoformat(timespec='seconds'), status=r.status,
                          seconds=f['time'], off=None if first is None else r.frames[first]['time'],
                          rings=f.get('ring_degrees'), peak=round(r.summary()['peak'],2),
                          map_id=r.map_id, params=r.c)
            if track == 'final' or r.status != '完赛':
                result['record'] = str(report.save(r, data_root()/'runs'))
        finally:
            r.close()
    if snapshot(source, ring, track) != (files, other):
        raise RuntimeError('检查期间文件发生变化，请重新执行')
    if not cached or other != prev.get('other'):
        write(state, dict(result, other=other))
    msg = ('复用 '+result['time'] if cached else '实跑') + ' ' + result['version'][:9]
    msg += f" · {result['status']} {result['seconds']}s"
    if result['off'] is not None:
        msg += f" · 首偏 {result['off']}s"
    else:
        msg += f" · 峰值 {result['peak']}cm"
    if result['rings'] is not None:
        msg += f" · 实绕 {result['rings']}°"
    print(msg)
    if result.get('record'):
        print(result['record'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=['oval','fast','low'], default='oval')
    parser.add_argument('--mode', choices=[*MODES,'both'], default='lucky')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--status', action='store_true', help='只读检查，不编译、试跑或刷新记录')
    group.add_argument('--force', action='store_true', help='忽略试跑结果缓存')
    args = parser.parse_args()
    if not native.CODE.is_absolute():
        raise ValueError('请为 LUCKY_CODE 配置绝对路径，避免误用其他工程')
    source = native.CODE.resolve()
    print(source)
    base = {'oval':dict(map='oval'), 'low':dict(map='final', limit=90), 'fast':race.PRESET}[args.case]
    for mode in MODES if args.mode == 'both' else [args.mode]:
        check(source, sim.config(dict(base,mode=mode)), args.status, args.force)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('检查失败', str(exc)[-500:], file=sys.stderr)
        sys.exit(1)
