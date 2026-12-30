"""Build only staged bytes. No includes, binary output or writes in the source tree."""
import hashlib, os, queue, shutil, struct, subprocess, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT/'.cache'
BASE = Path.home()/'Desktop/three'
SUBDIR = 'Seekfree_CYT4BB_Opensource_Library/project/code'
CODE = Path(os.environ.get('LUCKY_CODE', BASE/'lucky - 副本'/SUBDIR))
LEGACY_CODE = BASE/'lucky'/SUBDIR
LEGACY_PROJECT = ('image.c','camer.c','function.c','image.h','camer.h','function.h','init.h','motor.c','pid.c','motor.h','pid.h')
VISION = tuple(n+e for n in ('track_edge','cross','track_center','track_vision') for e in ('.c','.h'))
PROJECT = LEGACY_PROJECT+VISION
HIDDEN = getattr(subprocess,'CREATE_NO_WINDOW',0)

def point_project(source):
    return any((source/f).exists() for f in VISION)

def build(source=CODE, plugin=False, zou=False,ring=False):
    source=Path(source)
    files={f.name:f.read_bytes() for f in (ROOT/'native').glob('*.[ch]')}
    if zou:
        from zou import stage
        files=stage()
        units='zou_host.cpp'
    elif plugin:
        files['controller.c']=source.read_bytes()
        units='host.c controller.c'
    else:
        points=point_project(source)
        if source==BASE/'lucky - 副本'/SUBDIR and not points:
            raise ValueError('未找到新版图像模块，请检查本机工程路径。')
        files.update({f:(source/f).read_bytes() for f in (PROJECT if points else LEGACY_PROJECT)})
        units='host.c image.c camer.c function.c pid.c motor.c'
        if points:
            units+=' track_edge.c cross.c track_center.c track_vision.c'
            files['zf_common_headfile.h']=b'#define POINT_VISION 1\n'+files['zf_common_headfile.h']
            if ring:
                files['point_ring.c']=(ROOT/'point_ring.c').read_bytes()
                files['host.c']=b'#define POINT_RING 1\n'+files['host.c']
                units+=' point_ring.c'
    digest=hashlib.sha256(Path(__file__).read_bytes())
    for k,v in sorted(files.items()):
        digest.update(k.encode()+b'\0'+v)
    CACHE.mkdir(exist_ok=True)
    path=CACHE/(digest.hexdigest()[:20]+'.exe')
    if path.is_file(): return path
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        d=Path(tmp)
        for k,v in files.items(): (d/k).write_bytes(v)
        if os.name=='nt':
            setup=''
            if not shutil.which('cl'):
                vs=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
                if not vs.exists(): raise RuntimeError('需要 MSVC C++ 桌面开发工具。')
                install=subprocess.check_output([vs,'-latest','-products','*','-requires',
                    'Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath','-utf8'],
                    creationflags=HIDDEN).decode().strip()
                if not install: raise RuntimeError('未安装 MSVC x64。')
                setup=f'call "{install}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul || exit /b 1\n'
            flags='/std:c++17 /EHsc ' if zou else '/std:c11 '+('' if plugin else '/DLUCKY ')
            (d/'build.cmd').write_text(setup+'cl /nologo /utf-8 /MT /Od /fp:precise /D_CRT_SECURE_NO_WARNINGS '+flags+units+' /Fe:host.exe\n',encoding='mbcs')
            cmd=['cmd.exe','/d','/c','build.cmd']
        else:
            cmd=(['c++','-std=c++17'] if zou else ['cc','-std=gnu11']+([] if plugin else ['-DLUCKY']))+units.split()+['-lm','-o','host.exe']
        r=subprocess.run(cmd,cwd=d,env=dict(os.environ,TEMP=tmp,TMP=tmp),capture_output=True,creationflags=HIDDEN,timeout=90)
        log=(r.stdout+r.stderr).decode('mbcs' if os.name=='nt' else 'utf8','replace')
        (CACHE/'compile.log').write_text(log,encoding='utf8')
        if r.returncode: raise RuntimeError('编译失败\n'+log[-1500:])
        # Two windows may finish compiling the same content at the same time.
        # Publish once on Windows, where a running executable cannot be replaced.
        try:
            (d/'host.exe').rename(path)
        except (FileExistsError, PermissionError):
            if not path.is_file(): raise
    return path

class Driver:
    """Time-bounded pipe. Static C globals are reset by replacing the process."""
    def __init__(self,source,plugin=False,zou=False,ring=False):
        self.points=not (plugin or zou) and point_project(Path(source))
        exe=build(source,plugin,zou,ring)
        self.zou=zou
        self.version=exe.stem
        self.plugin=plugin
        self.tmp=tempfile.TemporaryDirectory(dir=CACHE)
        self.proc=subprocess.Popen([str(exe)],cwd=self.tmp.name,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,creationflags=HIDDEN)
        self.work=queue.Queue()
        self.result=queue.Queue()
        self.worker=threading.Thread(target=self._worker,daemon=True)
        self.worker.start()

    def _worker(self):
        try:
            while (item:=self.work.get()) is not None:
                packet,n=item
                self.proc.stdin.write(packet)
                self.proc.stdin.flush()
                data=self.proc.stdout.read(n)
                if len(data)!=n: raise EOFError
                self.result.put(data)
        except (EOFError,OSError,ValueError):
            self.result.put(None)

    def tick(self,frame,left,right,yaw,c):
        if frame is not None and len(frame)!=(76800 if self.zou else 22560):
            raise ValueError('输入图像尺寸与控制器不符')
        packet=struct.pack('<10f',frame is not None,left,right,yaw,c['speed'],c['zou_ticks'] if self.zou else c['ticks'],
                           c['zou_kp'] if self.zou else c['track'],c['zou_kd'] if self.zou else c['look'],
                           c['far'] if self.zou else c['preview'],c['gp'] if self.zou else 0)
        extra=78240 if self.zou else 22560+40 if self.points else 22920
        self.work.put((packet+(frame if frame is not None else b''),56+(extra if frame is not None and not self.plugin else 0)))
        try: data=self.result.get(timeout=3)
        except queue.Empty:
            self.close()
            raise RuntimeError('C 控制器超过 3 秒没有返回，已停止。请检查循环和数组边界。') from None
        if not data: raise RuntimeError('C 进程意外退出。请检查控制器代码并重置。')
        return struct.unpack_from('<14f',data),data[56:]

    def close(self):
        if self.proc is None: return
        self.work.put(None)
        if self.proc.poll() is None: self.proc.kill()
        self.proc.wait()
        self.worker.join(2)
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.proc=None
        self.tmp.cleanup()

if __name__=='__main__':
    print(build())
    print(build(ROOT/'examples/controller.c',True))
