import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from native import ROOT
from server import Lab
from storage import Locations, data_root


class TestStorage(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.old = Path(temp.name)
        self.data = self.old/'独立导出 空格'
        self.lab = Lab(root=self.old)
        self.addCleanup(self.lab.close)
        self.lab.locations = Locations(self.data,self.old)

    @unittest.skipUnless(os.name=='nt','Windows Explorer')
    def test_destinations(self):
        with patch.dict(os.environ,clear=False):
            os.environ.pop('CARLAB_DATA',None)
            self.assertEqual(data_root(),Path('D:/codex/CarLab'))
            os.environ['CARLAB_DATA']=str(self.data)
            self.assertEqual(data_root(),self.data)
        api=self.lab.api
        with patch('storage.os.startfile') as op:
            for payload in ({'target':'../'}, {'target':'latest','path':'C:/'}, {'path':'file.exe'}):
                with self.assertRaises(ValueError):
                    api('open-folder',payload)
            op.assert_not_called()
            api('open-folder',{'target':'runs'})
            op.assert_called_with(str(self.data/'runs'),'open')
            run=api('new',{'params':{'mode':'vision'}})
            saved=api('export',{'id':run['id']})
            path=Path(saved['path'])
            self.assertEqual(path.parent,self.data/'runs')
            self.assertFalse((self.old/'runs').exists())
            for name in ('run.json','frames.csv','focus.json','00000_overlay.png'):
                self.assertTrue((path/name).is_file())
            api('open-folder',{'target':'latest'})
            op.assert_called_with(str(path),'open')
            self.assertEqual(Locations(self.data,self.old).latest,path)
            exported=api('workspace/export',{'kind':'track','name':'demo','data':{}})
            self.assertEqual(Path(exported['path']).parent.parent,self.data/'exports')

    def test_previous_and_failed_export(self):
        old=self.old/'runs'/'20261230-184734-245832'
        old.mkdir(parents=True)
        for name in ('run.json','frames.csv','focus.json'):
            (old/name).touch()
        (old.parent/'20261231-000000-000000').mkdir()
        self.lab.locations=Locations(self.data,self.old)
        self.assertEqual(self.lab.locations.latest,old)
        self.data.write_text('blocked',encoding='utf8')
        api=self.lab.api
        run=api('new',{'params':{'mode':'vision'}})
        with self.assertRaisesRegex(ValueError,'导出失败'):
            api('export',{'id':run['id']})
        self.assertEqual(self.lab.locations.latest,old)
        self.assertEqual(len(list(old.parent.iterdir())),2)
        self.assertTrue(api('next',{'id':run['id']})['frames'])
