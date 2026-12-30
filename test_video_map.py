import json, math, tempfile, unittest
from pathlib import Path
import race
from reconstruct import project_shot,build
from world import Track
from sim import Run
from report import save

class VideoMap(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads(Path(__file__).with_name('examples').joinpath('oval-video.json').read_text('utf8'))

    def test_projection(self):
        # A known projective camera, including a held-out control.
        def p(x,y):return [(50+100*x)/(1+.1*y),(40+100*y)/(1+.1*y)]
        def pair(x,y):return p(x,y)+[x,y]
        shot=dict(controls=[pair(0,0),pair(4,0),pair(0,4),pair(4,4)],checks=[pair(2,3)],
                  pixels=[p(3,2),p(2,3),p(1,2),p(2,1)])
        m=project_shot(shot)
        self.assertAlmostEqual(m['radius_m'],1)
        self.assertLess(m['check_rms_m'],1e-8)
        self.assertAlmostEqual(m['step_m'][0],math.sqrt(2))
        with self.assertRaises(ValueError):
            project_shot(dict(shot,controls=[pair(x,0) for x in range(4)]))

    def test_other_clock(self):
        data,stats=build(self.spec)
        self.assertAlmostEqual(Track(data).length,stats['length_m'])
        a=Run(dict(map='custom',mode='vision'),data)
        try:
            while not a.status: a.step()
            self.assertEqual(a.status,'完赛')
            self.assertEqual(len(a.splits),4)
            self.assertAlmostEqual(a.splits[-1]['video'],7.7)
            self.assertEqual(a.splits[-1]['time'],a.frames[-1]['time'])
            self.assertAlmostEqual(a.splits[-1]['sim'],a.frames[-1]['time']-a.splits[0]['time'])
            with tempfile.TemporaryDirectory() as d:
                out=save(a,Path(d))
                self.assertIn(',13.2,',(out/'splits.csv').read_text(encoding='utf-8-sig'))
        finally: a.close()

    def test_reject(self):
        with self.assertRaises(ValueError):
            build(dict(self.spec,segments=self.spec['segments'][:-1]))
        data,_=build(self.spec)
        for key,val in [('name','<svg>'),('video',-1),('at',0)]:
            invalid=json.loads(json.dumps(data))
            invalid['video_gates'][1][key]=val
            with self.assertRaises(ValueError): race.timing_gates(invalid)
        self.assertFalse(race.timing_gates(build(dict(self.spec,gates=[]))[0]))

if __name__=='__main__': unittest.main()
