"""Tests only use synthetic data. No measured data or simulator parameters are changed."""
import csv
import importlib.util
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parent
M=runpy.run_path(str(ROOT/'plugins/carlab-video/skills/calibrate-carlab/scripts/telemetry.py'))
analyse=M['analyse']


def synthetic(seed=1):
    u=np.repeat(np.random.default_rng(seed).integers(0,4600,50),20)
    output=[]
    for tau,delay in [(30,2),(50,0)]:
        a=np.exp(-5/tau)
        y=[0.]
        for i in range(1,len(u)):
            cmd=u[i-delay-1] if i>delay else 0
            y.append(a*y[-1]+(1-a)*.02*cmd)
        output.append(np.rint(y).astype(int))
    return [['t_ms','pwm_l','pwm_r','enc_l','enc_r','frame_id','capture_ms','apply_ms']]+[
        [i*5,x,x,output[0][i],output[1][i],i//4,20*(i//4),20*(i//4)+12] for i,x in enumerate(u)]


class TestTelemetry(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.model=self.tmp/'model.json'

    def table(self,data,name='test.csv',encoding='utf-8-sig',sep=','):
        p=self.tmp/name
        with p.open('w',encoding=encoding,newline='') as f:
            csv.writer(f,delimiter=sep).writerows(data)
        return p

    def test_freeze(self):
        train=self.table(synthetic())
        result=analyse(train,fit=self.model)
        self.assertEqual(result['latency_ms_p50_p95'],[12,12])
        self.assertAlmostEqual(result['l']['tau_ms'],30,delta=.5)
        self.assertAlmostEqual(result['r']['tau_ms'],50,delta=.5)
        self.assertEqual(result['l']['extra_ms'],10)
        self.assertEqual(result['r']['extra_ms'],0)
        before=self.model.read_bytes()
        with self.assertRaises(FileExistsError):
            analyse(train,fit=self.model)
        copy=synthetic()
        for row in copy[1:]:
            row[0]+=20000
        with self.assertRaisesRegex(ValueError,'重复'):
            analyse(self.table(copy,'renamed.csv'),validate=self.model)
        test=analyse(self.table(synthetic(2),'second.csv'),validate=self.model)
        self.assertEqual(test['role'],'验证')
        self.assertLess(test['l']['rmse_ticks'],.5)
        self.assertLess(test['r']['rmse_ticks'],.5)
        self.assertEqual(before,self.model.read_bytes())

    def test_bad_sampling(self):
        rows=synthetic()
        rows[3][0]=5
        rows[6][0]=2
        rows[9][1]=''
        result=analyse(self.table(rows))
        self.assertEqual((result['duplicate'],result['backwards'],result['gaps']),(1,1,2))
        self.assertEqual(result['invalid']['pwm_l'],1)
        with self.assertRaises(ValueError):
            analyse(self.table(rows),fit=self.model)
        self.assertFalse(self.model.exists())

    def test_partial_and_units(self):
        p=self.table([['时间','左轮PWM','motor_l.encoder_speed'],[0,100,3.3],[5000,120,3.5]],'log.txt','gb18030','\t')
        with self.assertRaisesRegex(ValueError,'时间列'):
            analyse(p)
        info=analyse(p,mapping={'t_us':'时间'})
        self.assertEqual(info['median_ms'],5)
        self.assertIn('enc_l',info['missing'])
        self.assertNotIn('pwm_l',info['missing'])
        self.assertIn('motor_l.encoder_speed',info['unmapped'])

    def test_invalid_signal(self):
        for value in (0,9000):
            rows=synthetic()
            for row in rows[1:]:
                row[1]=value
            with self.assertRaises(ValueError):
                analyse(self.table(rows),fit=self.model)
        rows=synthetic()
        rows[1][3]=1.5
        self.assertTrue(analyse(self.table(rows))['blocked'])

    @unittest.skipUnless(importlib.util.find_spec('openpyxl'), 'openpyxl unavailable')
    def test_excel(self):
        from openpyxl import Workbook
        p=self.tmp/'sample.xlsx'
        book=Workbook()
        for row in synthetic():
            book.active.append(row)
        book.save(p)
        book.close()
        self.assertFalse(analyse(p)['blocked'])

    def test_cli(self):
        p=self.table(synthetic())
        result=subprocess.run([sys.executable,'-B','-X','utf8',str(ROOT/'telemetry.py'),str(p)],
                              capture_output=True,check=True)
        self.assertIn(b'"rows": 1000',result.stdout)


if __name__=='__main__':
    unittest.main()
