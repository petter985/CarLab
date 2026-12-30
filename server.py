"""Loopback-only, single active simulation. Never accept executable paths from HTTP."""
import argparse,base64,json,mimetypes,os,re,secrets,threading,webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from native import ROOT,CODE,PROJECT

from sim import Run,DEFAULT,BOUNDS
from world import NAMES,Track
import race
import run_video
from retention import rotate
from tempfile import TemporaryDirectory
from report import save,folder
from storage import Locations,data_root
from zou import available as zou_available

def read(path):
    return json.loads(path.read_text('utf8')) if path.exists() else None

def write(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    tmp.replace(path)

def filename(s):
    return re.sub(r'[^\w.\-一-龥 ]','_',str(s))[:80].strip(' .') or 'track'

class Lab:
    def __init__(self,source=CODE,plugin=None,root=ROOT,prefer_zou=False,final=False,desktop=False):
        self.desktop=desktop
        self.final=final
        self.prefer_zou=prefer_zou
        self.source=source
        self.plugin=plugin
        self.root=root
        self.locations=Locations(data_root() if root==ROOT else root,root)
        self.work=root/'workspace'
        self.work.mkdir(exist_ok=True)
        self.current=None
        self.uid=''
        self.lock=threading.Lock()
        self.custom=read(self.work/'course.json')
        self.draft=self.work/'draft.json'
        self.lucky=all((source/f).is_file() for f in PROJECT)

    def close(self):
        if self.current: self.current.close()
        self.current=None
        self.pictures=[]
        self.last_saved=None

    def api(self,path,data):
        if path=='info':
            return dict(defaults=DEFAULT,bounds=BOUNDS,maps=NAMES,lucky=self.lucky,plugin=bool(self.plugin),zou=zou_available(),prefer_zou=self.prefer_zou,
                        lucky_ring=self.lucky,source_path=str(self.source),
                        locations=self.locations.info(),desktop=self.desktop,final=self.final,race=race.PRESET,movieStart=race.START,
                        customWidth=self.custom['road_width'] if self.custom else .45,
                        custom=str(self.custom.get('name','导入赛道')) if self.custom else None)
        if path=='open-folder':
            if set(data)!={'target'}: raise ValueError('只能打开试跑记录目录')
            return self.locations.open(data['target'])
        if path=='video-last':
            out=self.locations.latest
            if not out or out.parent!=self.locations.runs or out.resolve().parent!=self.locations.runs.resolve():
                raise ValueError('没有可补导的当前数据盘记录，请导入 run.json 复跑。')
            if any((out/name).exists() for name in run_video.NAMES):
                raise ValueError('该记录已有视频，请打开文件夹查看。')
            pairs,hz=run_video.reproduce(out,self.source,self.plugin)
            video=run_video.export_pair(out,pairs,hz)
            return dict(**self.locations.info(),video=video)
        if path=='editor/course':
            track=Track(data)
            race.timing_gates(data,track)
            write(self.work/'course.json',data)
            self.custom=data
            return dict(url='/simulator.html?course=custom',name=str(data.get('name','自定义')),width=track.width)
        if path=='workspace/draft':
            d=read(self.draft) or {}
            if data['op']=='open':
                return dict(draft=d.get('draft') or data.get('legacy'),revision=d.get('revision'),path=str(self.draft))
            if data['op']!='save': raise ValueError('无效的草稿操作')
            if data.get('revision')!=d.get('revision'):
                if data.get('draft')==d.get('draft'): return dict(revision=d['revision'],path=str(self.draft))
                copy=folder(self.work/'copies')/'backup.gatecar.json'
                write(copy,data['draft'])
                raise ValueError('其他窗口已更新草稿，此版本另存至 '+str(copy))
            revision=secrets.token_hex(6)
            write(self.draft,dict(draft=data['draft'],revision=revision))
            return dict(revision=revision,path=str(self.draft))
        if path=='workspace/export':
            ext={'draft':'.gatecar.json','track':'.track.json','track-png':'.png'}[data['kind']]
            name=filename(data['name'])
            if not name.endswith(ext): name+=ext
            dest=folder(self.locations.exports)/name
            if ext=='.png':
                buf=base64.b64decode(data['data'],validate=True)
                if not buf.startswith(b'\x89PNG\r\n\x1a\n'): raise ValueError('PNG 格式错误')
                dest.write_bytes(buf)
            else: write(dest,data['data'])
            return dict(filename=name,path=str(dest))
        if path=='new':
            c=data['params']
            if c.get('map')=='custom' and not self.custom: raise ValueError('没有自定义赛道')
            runner=Run(c,self.custom,self.source,self.plugin)
            try: initial=runner.step(True)
            except Exception:
                runner.close()
                raise
            self.close()
            self.uid=secrets.token_hex(8)
            self.current=runner
            self.manual=None
            self.shots={0:initial}
            self.pictures=[run_video.images(runner,initial)]
            return dict(id=self.uid,track=runner.track.info(),boundary=runner.cam.boundary,gates=runner.gates,
                        movieStart=runner.movie_start,
                        frames=[initial],summary=runner.summary(),params=runner.c)
        if not self.current or data.get('id')!=self.uid: raise ValueError('会话已切换，请重置后再试。')
        r=self.current
        if path=='drive':
            if data['command']=='reset':
                self.manual=None
                return dict(ok=True)
            if self.manual is None: self.manual=r.free_drive()
            return self.manual.nudge(data['command'])
        if path=='next':
            frames=[]
            for _ in range(min(20,max(1,int(data.get('count',1))))):
                if r.status: break
                f=r.step(True)
                frames.append(f)
                self.pictures.append(run_video.images(r,f))
                self.shots['last']=f
                if f['i']==r.first: self.shots['first']=f
                if f['i']==r.first_departure: self.shots['departure']=f
                if f['i']==r.first_return: self.shots['returned']=f
            return dict(frames=frames,summary=r.summary())
        if path=='export':
            try:
                video=None
                if data.get('video') is True:
                    if len(self.pictures)!=len(r.frames) or len(r.frames)<2:
                        raise ValueError('请先开始试跑，至少需要两帧才能导出视频。')
                    if self.last_saved and self.last_saved[0]==len(r.frames) and self.last_saved[1].is_dir():
                        p=self.last_saved[1]
                        if not all((p/name).is_file() for name in run_video.NAMES):
                            run_video.export_pair(p,self.pictures,r.c['hz'])
                    else:
                        root=self.locations.runs
                        root.mkdir(parents=True,exist_ok=True)
                        with TemporaryDirectory(dir=root) as tmp:
                            stage=save(r,Path(tmp),self.shots.values())
                            run_video.export_pair(stage,self.pictures,r.c['hz'])
                            p=root/stage.name
                            stage.rename(p)
                    video=dict(count=len(self.pictures),hz=r.c['hz'])
                else:
                    p=save(r,self.locations.runs,self.shots.values())
            except OSError as exc:
                raise ValueError(f'导出失败，请检查 {self.locations.runs} 的写入权限和可用空间。{exc}') from exc
            self.locations.latest=p
            self.last_saved=(len(r.frames),p)
            return dict(**self.locations.info(),video=video,**rotate(self.locations))
        raise ValueError('未知请求')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,b,kind='application/json; charset=utf-8',code=200):
        if not isinstance(b,bytes): b=json.dumps(b,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(b)
    def valid(self):
        return self.headers.get('Host')==self.server.addr and self.headers.get('Origin','http://'+self.server.addr)=='http://'+self.server.addr
    def do_GET(self):
        if not self.valid(): return self.send_error(403)
        p=urlsplit(self.path).path
        if p in ('/','/simulator.html'): p='/ui/index.html'
        if p=='/editor/': p='/editor/index.html'
        if p=='/favicon.ico': return self.reply(b'','image/x-icon',204)
        if not re.fullmatch(r'/(ui|editor)/[A-Za-z0-9._-]+\.(js|css|html|svg)',p): return self.send_error(404)
        f=ROOT/p[1:]
        if not f.is_file(): return self.send_error(404)
        self.reply(f.read_bytes(),'text/javascript' if f.suffix=='.js' else mimetypes.guess_type(f.name)[0])
    def do_POST(self):
        if not self.valid() or self.headers.get_content_type()!='application/json': return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=24000000: raise ValueError('文件过大或为空')
            data=json.loads(self.rfile.read(n))
            if not self.path.startswith('/api/'): raise ValueError('未知接口')
            if self.path=='/api/exit':
                self.reply(dict(ok=True))
                self.server.shutdown()
                return
            with self.server.lab.lock:
                result=self.server.lab.api(self.path[5:],data)
            self.reply(result)
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError): pass
        except Exception as e: self.reply(dict(error=str(e) or type(e).__name__),code=400)

def serve(lab,port=0):
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.lab=lab
    server.addr='127.0.0.1:'+str(server.server_port)
    return server

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--code',type=Path,default=CODE)
    p.add_argument('--plugin',type=Path)
    p.add_argument('--zou',action='store_true')
    p.add_argument('--final',action='store_true')
    p.add_argument('--port',type=int,default=0)
    p.add_argument('--no-open',action='store_true')
    a=p.parse_args()
    if (a.zou or a.final) and not zou_available(): p.error('没有找到走马观碑工程，请设置 ZOUMA_ROOT 指向含 project 的目录。')
    lab=Lab(a.code,a.plugin,prefer_zou=a.zou or a.final,final=a.final)
    server=serve(lab,a.port)
    url='http://'+server.addr+'/'
    print('CarLab 三轮车仿真   '+url+'\n请保持窗口打开，按 Ctrl+C 退出。',flush=True)
    if not a.no_open: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close()
        lab.close()
