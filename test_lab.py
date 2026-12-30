import base64,csv,json,math,shutil,subprocess,tempfile,threading,unittest
from urllib.request import Request,urlopen
from unittest.mock import patch
from urllib.error import HTTPError
from pathlib import Path
from server import Lab,serve
from native import CODE,PROJECT,ROOT,LEGACY_CODE
from sim import Run
from report import save
from world import Track,NAMES,course
import numpy as np
import zou
import race

class Check(unittest.TestCase):
    def test_winding(self):
        for sign in (-1,1):
            observer=race.RingAudit(dict(centre=[0,0],radius=1,start_deg=0,end_deg=sign*360),.45)
            def observe(deg):
                a=math.radians(sign*deg)
                return observer.sample(math.cos(a),math.sin(a))
            for i in range(-10,321): observe(i)
            self.assertLess(observe(323),360)
            for i in range(323,290,-1): observe(i)
            self.assertLess(observe(290),300)
            for i in range(291,362): observe(i)
            self.assertEqual(observe(365),360)
            self.assertEqual(observer.sample(0,0),360)
            for i in range(-10,60): observe(i)
            self.assertEqual(observer.sample(0,0),360)

    def test_legacy_roundabouts(self):
        from lucky_trial import compatible
        from itertools import groupby
        if not compatible(LEGACY_CODE): self.skipTest('旧版对照工程不在本机')
        for left in (False,True):
            data=course('ring')
            if left:
                for piece in data['primitives']:
                    if piece['kind']=='arc':
                        piece['centre'][1]*=-1
                        piece['start_deg']*=-1
                        piece['end_deg']*=-1
                    else:
                        for key in ('a','b'): piece[key][1]*=-1
            r=Run(dict(mode='lucky_ring',preview=27,map='custom',delay=2 if left else 0),custom=data,source=LEGACY_CODE)
            try:
                while not r.status: r.step()
                self.assertEqual(r.status,'完赛')
                self.assertEqual(r.off_frames,0)
                self.assertEqual([k for k,_ in groupby(f['ring'] for f in r.frames)],[1,2,3,4,5,6,1])
            finally: r.close()
        cross=self.run_case(dict(mode='lucky_ring',map='cross',preview=27),source=LEGACY_CODE)
        self.assertEqual(cross.status,'完赛')
        self.assertTrue(all(f['ring']==1 for f in cross.frames))
        self.assertLess(cross.summary()['peak'],6)

    def test_legacy_fast_double_ring(self):
        from lucky_trial import compatible
        from itertools import groupby
        if not compatible(LEGACY_CODE): self.skipTest('旧版对照工程不在本机')
        r=Run(dict(race.PRESET,mode='lucky_ring',preview=27),source=LEGACY_CODE)
        try:
            while not r.status: f=r.step()
            self.assertEqual(r.c['speed'],4.3)
            self.assertEqual(r.c['hz'],100)
            self.assertEqual(f['ring_degrees'],[360,360])
            self.assertEqual([k for k,_ in groupby(x['ring'] for x in r.frames)],
                             [1,2,3,4,5,6,1,2,3,4,5,6,1])
            self.assertEqual(r.off_frames,0)
            self.assertEqual(r.status,'完赛')
            self.assertEqual(len(r.splits),len(r.gates))
        finally: r.close()

    def test_legacy_low_speed_exit(self):
        from lucky_trial import compatible
        if not compatible(LEGACY_CODE): self.skipTest('旧版对照工程不在本机')
        r=Run(dict(map='final',mode='lucky_ring',limit=90,speed=2.0,preview=27),source=LEGACY_CODE)
        try:
            while not r.status: f=r.step()
            self.assertEqual(f['ring_degrees'],[360,360])
            self.assertEqual(r.off_frames,0)
            self.assertEqual(r.status,'完赛')
        finally: r.close()

    def run_case(self,c,n=3000,**params):
        run=Run(c,**params)
        try:
            for _ in range(n):
                out=run.step(True)
                if run.status: break
            self.assertTrue(base64.b64decode(out['overlay']).startswith(b'\x89PNG'))
            return run
        finally: run.close()

    def test_maps(self):
        for key in NAMES:
            t=Track(course(key))
            self.assertGreater(t.length,5)
            self.assertLess(np.linalg.norm(t.xy[-1]-t.xy[0]),.015)
        with self.assertRaises(ValueError):
            p=course('oval');p['primitives'].pop();Track(p)

    def test_determinism(self):
        c=dict(seed=24,map='s',noise=10,delay=3,drop=20,blur=.5,offset=4,yaw=3,camera='pin',hz=40)
        a=self.run_case(c,65);b=self.run_case(c,65)
        self.assertEqual(a.frames,b.frames)
        self.assertTrue(any(f['drop'] for f in a.frames))
        self.assertGreater(a.frames[-1]['distance'],1)
        self.assertLessEqual(a.frames[-1]['sensor_time'],a.frames[-1]['time']-.074)

    def test_ramp(self):
        c=dict(map='final',mode='vision')
        a=Run(c)
        b=a.track.bridges[0]
        self.assertAlmostEqual(a.track.pose(b.x,b.y,0)[0],.12)
        self.assertEqual(a.track.pose(b.x+1,b.y,0),(0.,0.))
        for side in (1,-1):
            a.x,a.y,a.h=b.x,b.y+side*.4,-math.pi/2
            self.assertGreater(a.track.pose(a.x,a.y,a.h)[1]*side,0)
            self.assertLess(a.track.pose(a.x,a.y,-a.h)[1]*side,0)
            a.wheels=[0.,0.]
            a._integrate((0,0))
            self.assertLess(a.wheels[0]*side,0)
        p=(b.x,b.y+.45,-math.pi/2,0)
        raised=a.cam.render(*p)[0]
        a.track.bridges=[]
        self.assertFalse(np.array_equal(raised,a.cam.render(*p)[0]))
        self.assertFalse(Run(dict(c,start=10)).gates)

    def test_timing_points(self):
        data=race.build()
        gates=race.timing_gates(data)
        self.assertEqual(len(gates),13)
        self.assertTrue(all(a['at']<b['at'] and a['video']<b['video']
                            for a,b in zip(gates,gates[1:])))
        self.assertAlmostEqual(gates[-1]['at']-gates[0]['at'],Track(data).length,places=3)
        legacy=[gates[i] for i in (0,1,2,4,5,6,7,9,12)]
        self.assertEqual(race.timing_gates(dict(data,video_gates=legacy)),legacy)
        self.assertFalse(race.timing_gates(dict(data,video_gates=legacy[:-1])))
        self.assertFalse(race.timing_gates(dict(data,objects=[])))
        run=self.run_case(dict(map='final',mode='vision'),30)
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path=save(run,Path(tmp))
            with (path/'splits.csv').open(encoding='utf-8-sig') as f:
                table=list(csv.reader(f))
            self.assertEqual(len(table),14)
            self.assertEqual(table[1][2:4],['0.0','0.0'])
            self.assertEqual(table[-1][2:5],['','',''])
            self.assertEqual(table[-1][5],'28.93')
            self.assertEqual(table[-1][-2:],['',''])

    @unittest.skipUnless(zou.available(),'走马观碑工程不在本机')
    def test_final(self):
        c=race.PRESET.copy()
        a=Run(c)
        try:
            while not a.status: a.step()
        finally: a.close()
        self.assertEqual(a.status,'完赛')
        self.assertEqual(a.off_frames,0)
        self.assertEqual(len(a.splits),13)
        self.assertAlmostEqual(sum(g['segment'] for g in a.splits),a.splits[-1]['sim'])
        self.assertAlmostEqual(sum(g['video_segment'] for g in a.splits),26.23)
        self.assertAlmostEqual(a.splits[-1]['delta'],a.splits[-1]['sim']-26.23)
        self.assertAlmostEqual(a.splits[-1]['sim'],a.frames[-1]['time']-a.splits[0]['time'])
        self.assertLess(max(abs(g['sim']-g['video']) for g in a.splits),1.)
        self.assertAlmostEqual(max(f['height_cm'] for f in a.frames),12)
        self.assertGreater(max(f['pitch_deg'] for f in a.frames),9)
        self.assertLess(min(f['pitch_deg'] for f in a.frames),-9)
        self.assertEqual(race.PRESET,c)

    def test_blind(self):
        a=self.run_case(dict(event='blind',onset=.2,duration=.5))
        self.assertEqual(a.status,'控制器停车')
        self.assertEqual(a.frames[-1]['pwm_l'],0)
        original=(a.x,a.y,a.summary())
        preview=a.free_drive()
        point=preview.nudge('forward')
        self.assertGreater(math.hypot(point['x']-a.x,point['y']-a.y),.11)
        self.assertGreater(preview.nudge('left')['h'],point['h'])
        self.assertEqual(original,(a.x,a.y,a.summary()))

    def test_departure_is_not_terminal(self):
        a=Run(dict(map='oval'))
        a.step()
        a.y=.29
        first=a.step()
        self.assertEqual(first['departure'],'驶出赛道')
        self.assertFalse(a.status)
        self.assertEqual(a.first_departure,1)
        self.assertGreater(a.step()['distance'],first['distance'])
        a.y=0
        self.assertFalse(a.step()['departure'])
        self.assertEqual(a.first_return,3)
        self.assertEqual(a.off_frames,2)
        self.assertFalse(a.status)

    @unittest.skipUnless(zou.available(),'走马观碑工程不在本机')
    def test_zou(self):
        initial={f:f.read_bytes() for f in (zou.PROJECT/'src').glob('*.cpp')}
        a=self.run_case(dict(mode='zou',map='ring'))
        self.assertEqual(a.status,'完赛')
        self.assertGreater(max(f['ring'] for f in a.frames),30)
        self.assertEqual(a.off_frames,0)
        self.assertNotEqual(max(abs(f['target_gyro']) for f in a.frames),0)
        self.assertEqual(a.frames[:12],self.run_case(a.c,12).frames)
        b=self.run_case(dict(mode='zou',gp=0,zou_kp=5,zou_kd=3,far=50),220)
        self.assertTrue(all(f['target_gyro']==0 for f in b.frames))
        self.assertEqual(b.status,'控制器停车')
        self.assertLess(b.first_departure,len(b.frames)-1)
        self.assertEqual(initial,{f:f.read_bytes() for f in initial})

    def test_timing_and_yaw(self):
        a=self.run_case(dict(push=20,onset=.1),7)
        self.assertAlmostEqual(a.frames[5]['time'],.1)
        self.assertGreater(a.frames[5]['h'],.3)
        self.assertGreater(a.frames[5]['angle'],0)

    def test_start_and_laps(self):
        a=self.run_case(dict(start=35,laps=2,hz=25))
        self.assertEqual(a.status,'完赛')
        self.assertGreater(a.distance,22)

    @unittest.skipUnless(all((CODE/f).exists() for f in PROJECT),'工程不在本机')
    def test_project(self):
        initial={f:(CODE/f).read_bytes() for f in PROJECT}
        a=self.run_case(dict(mode='lucky'))
        self.assertEqual(a.status,'完赛')
        self.assertLess(a.summary()['peak'],10)
        self.assertGreater(a.frames[120]['pwm_r'],a.frames[120]['pwm_l'])
        self.assertGreater(a.frames[120]['yaw'],50)
        self.assertEqual(a.frames[:25],self.run_case(dict(mode='lucky'),25).frames)
        self.assertEqual(a.frames[0]['preview_actual'],30)
        self.assertIn('mid_source',a.frames[0])
        black=self.run_case(dict(mode='lucky',event='blind',onset=.4),80)
        self.assertTrue(any(f['stop_flag'] for f in black.frames))
        self.assertTrue(any(f['stop_flag'] and not f['stop'] and f['pwm_l'] for f in black.frames))
        self.assertTrue(any(f['angle_valid']==0 for f in black.frames))
        self.assertEqual(initial,{f:(CODE/f).read_bytes() for f in PROJECT})

    @unittest.skipUnless(all((CODE/f).exists() for f in PROJECT),'工程不在本机')
    def test_point_ring(self):
        r=self.run_case(dict(mode='lucky_ring',map='ring',limit=30))
        self.assertEqual(r.status,'完赛')
        self.assertEqual(r.off_frames,0)
        self.assertEqual(r.frames[-1]['ring_degrees'],[360])
        self.assertTrue({2,3,4,5,6}.issubset({f['ring'] for f in r.frames}))
        self.assertNotEqual(r.version,self.run_case(dict(mode='lucky'),1).version)
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            result=save(r,Path(d))
            self.assertEqual(json.loads((result/'run.json').read_text('utf8'))['controller_source'],str(CODE))

    def test_plugin(self):
        a=self.run_case(dict(mode='plugin'),24,plugin=ROOT/'examples/controller.c')
        self.assertGreater(a.frames[-1]['speed'],.5)
        self.assertNotEqual(a.frames[0]['pwm_l'],0)

    def test_server(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as d:
            root=Path(d)
            lab=Lab(root=root)
            srv=serve(lab)
            worker=threading.Thread(target=srv.serve_forever,daemon=True)
            worker.start()
            url='http://'+srv.addr
            def api(path,**data):
                req=Request(url+'/api/'+path,json.dumps(data).encode(),{'Content-Type':'application/json','Origin':url})
                with urlopen(req,timeout=10) as response: return json.load(response)
            try:
                for path in ['/','/ui/app.js','/editor/','/editor/pieces.js','/editor/workshop.js','/simulator.html?course=custom']:
                    with urlopen(url+path) as response:self.assertEqual(response.status,200)
                for path in ['/server.py','/.cache/compile.log','/ui/../native.py']:
                    with self.assertRaises(HTTPError) as caught: urlopen(url+path)
                    caught.exception.close()
                with self.assertRaises(HTTPError) as caught:
                    urlopen(Request(url+'/api/info',b'{}',{'Content-Type':'application/json','Origin':'http://unrelated.invalid'}))
                caught.exception.close()
                draft=api('workspace/draft',op='open')
                api('workspace/draft',op='save',draft={'name':'a'},revision=draft['revision'])
                self.assertEqual(api('workspace/draft',op='open')['draft']['name'],'a')
                result=api('workspace/export',kind='track',name='test',data=course('oval'))
                self.assertTrue(Path(result['path']).is_file())
                api('editor/course',**course('cross'))
                self.assertEqual(api('info')['customWidth'],.45)
                r=api('new',params={'map':'custom'})
                b=api('next',id=r['id'],count=5)
                self.assertEqual(b['frames'][-1]['i'],5)
                data=Path(api('export',id=r['id'])['path'])
                self.assertTrue((data/'run.json').is_file())
                with (data/'frames.csv').open(encoding='utf-8-sig') as f:self.assertEqual(len(list(csv.DictReader(f))),6)
                if shutil.which('node'):
                    with patch.object(lab.locations,'open',return_value={'ok':True}) as launch:
                        subprocess.run(['node','test_ui.js',url],cwd=ROOT,timeout=70,check=True)
                        self.assertEqual([c.args[0] for c in launch.call_args_list],['latest','latest','runs'])
            finally:
                srv.shutdown();srv.server_close();lab.close()

if __name__=='__main__':unittest.main()
