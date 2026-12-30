import csv
import json
import runpy
import sys
import tempfile
import subprocess
from pathlib import Path
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parent
SCRIPT=ROOT/'plugins/carlab-video/skills/calibrate-carlab/scripts/sync_streams.py'
sys.path.insert(0,str(SCRIPT.parent))
try:
    clock=runpy.run_path(str(SCRIPT))['clock']
finally:
    sys.path.pop(0)


class TestSync(unittest.TestCase):
    def test_offset_and_drift(self):
        t=np.arange(0,12001,5)
        local=dict(a=100,b=6100,c=11100)
        ref={k:v*1.001+123 for k,v in local.items()}
        info,aligned=clock(t,local,ref)
        self.assertAlmostEqual(info['scale'],1.001)
        self.assertAlmostEqual(aligned[100],623.5)
        self.assertLess(info['max_residual_ms'],.001)
        info,aligned=clock(t,dict(a=100),ref)
        self.assertIn('单点',info['status'])
        self.assertEqual(aligned[0],ref['a']-100)

    def test_refuse_bad_alignment(self):
        ev=dict(a=0,b=300,c=600)
        for bad in [{},dict(a=300,b=0),dict(a=0,b=300,c=500),dict(a=0,b=150,c=300)]:
            info,result=clock(np.arange(1000),ev,bad)
            self.assertTrue(np.isnan(result).all())
        self.assertTrue(np.isnan(clock(np.array([0,10,5]),{},{})[1]).all())

    def test_separate_files(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            d=Path(tmp)
            (d/'enc.csv').write_text('t_ms,enc_l,enc_r\n120,5,4\n125,6,4\n130,7,6\n')
            (d/'gyro.csv').write_text('t_us,gyro_z_raw\n125000,53\n130000,80\n')
            streams=dict(enc=dict(path='enc.csv',kind='encoder',clock_id='mcu'),
                         imu=dict(path='gyro.csv',kind='gyro',clock_id='mcu'),
                         unlinked=dict(path='gyro.csv',kind='log'))
            job=d/'job.json'
            out=d/'index.csv'
            job.write_text(json.dumps(dict(reference='enc',streams=streams)))
            cmd=[sys.executable,'-B','-X','utf8',str(ROOT/'sync_streams.py'),str(job),'--index',str(out)]
            r=subprocess.run(cmd,capture_output=True,check=True)
            self.assertEqual(json.loads(r.stdout)['imu']['offset_ms'],5)
            with out.open(encoding='utf-8-sig') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(float(rows[3]['reference_ms']),5)
            self.assertEqual(rows[-1]['reference_ms'],'')
