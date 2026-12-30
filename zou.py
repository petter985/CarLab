"""Stage only the road-following parts of the local LoongArch project."""
from pathlib import Path
import hashlib, os

PROJECT=Path(os.environ.get('ZOUMA_ROOT',r'D:\智能车学习\祖传代码\ZouMaGuanBei-main'))/'project'
REVISIONS={'start':'51ea69519a69c205','control':'1e3219472aa0d3a2',
           'camera':'fb924b691f28ff2e','find_road':'95f8c4091ae7687c'}

def available():
    return all((PROJECT/'src'/(n+'.cpp')).is_file() for n in REVISIONS) and (PROJECT/'include/find_road.h').is_file()

def stage():
    # Do not silently extract the wrong functions on a different source revision.
    files={}
    for name,sha in REVISIONS.items():
        src=(PROJECT/'src'/(name+'.cpp')).read_text('utf-8-sig')
        if hashlib.sha256(src.encode()).hexdigest()[:16]!=sha:
            raise ValueError('走马观碑 '+name+'.cpp 版本已变化，请先核对适配范围。')
        files[name]=src.split('\n')
    def part(name,*spans):
        return ''.join(f'#line {a} "{name}.cpp"\n'+'\n'.join(files[name][a-1:b])+'\n' for a,b in spans)
    staged={
        'camera.inc':part('camera',(45,64),(392,469),(529,604),(738,747)),
        'globals.inc':part('start',(7,169)),
        'control.inc':part('control',(5,207)),
        'road.inc':part('find_road',(4,2332),(3226,3571)),
        'init.inc':part('start',(217,253)),
        'vision.inc':part('start',(304,330),(333,402),(523,539),(545,579),(581,606),(645,702),(715,736)),
    }
    # The upstream filter includes its last point at index 900.
    staged['road.inc']=staged['road.inc'].replace('float tmp[900][2];','float tmp[901][2];')
    result={k:v.encode() for k,v in staged.items()}
    result['find_road.h']=(PROJECT/'include/find_road.h').read_bytes()
    result['zou_host.cpp']=Path(__file__).with_name('zou_host.cpp').read_bytes()
    return result
