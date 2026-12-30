import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from native import ROOT
from server import Lab
import retention
import run_video


class Exports(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.lab=Lab(root=self.root)
        self.addCleanup(self.lab.close)
        self.api=self.lab.api
        self.req={'id':self.api('new',dict(params={'mode':'vision','delay':1}))['id']}
        self.api('next',dict(self.req,count=10))

    def test_video(self):
        self.assertEqual(len(self.lab.pictures),11)
        out=Path(self.api('export',self.req)['path'])
        old=(out/'frames.csv').read_bytes()
        result=self.api('video-last',{})
        self.assertEqual(result['video'],dict(count=11,hz=50))
        self.assertEqual((out/'frames.csv').read_bytes(),old)
        for name in run_video.NAMES:
            self.assertEqual((out/name).read_bytes()[4:8],b'ftyp')
        self.assertFalse(result['can_rebuild'])
        with self.assertRaises(ValueError):self.api('video-last',{})
        self.api('next',self.req)
        new=Path(self.api('export',dict(self.req,video=True))['path'])
        self.assertNotEqual(new,out)
        self.assertTrue((new/'raw.mp4').is_file())

    def test_failure(self):
        out=Path(self.api('export',self.req)['path'])
        with (out/'frames.csv').open('ab') as f:f.write(b'bad,row\r\n')
        with self.assertRaisesRegex(ValueError,'不符'):
            self.api('video-last',{})
        self.api('next',self.req)
        with patch('run_video.encode',side_effect=ValueError('error')),patch('server.rotate') as rotate:
            with self.assertRaises(ValueError):
                self.api('export',dict(self.req,video=True))
            rotate.assert_not_called()
        self.assertEqual(self.lab.locations.latest,out)
        self.assertEqual(list(out.parent.iterdir()),[out])

    def test_keep_latest(self):
        with patch('retention.recycle_directory') as recycle:
            dirs=[Path(self.api('export',self.req)['path']) for i in range(6)]
            recycle.assert_called_once_with(dirs[0])
            self.assertEqual(retention.pending(self.lab.locations),dirs[:1])
            (dirs[0]/'personal.txt').touch()
            self.assertEqual(retention.pending(self.lab.locations),[])
            self.api('export',self.req)
            self.assertEqual(retention.pending(self.lab.locations),[dirs[1]])
            recycle.side_effect=PermissionError('no recycle bin')
            status=self.api('export',self.req)
            self.assertIn('cleanup_error',status)
            self.assertTrue(all(p.exists() for p in dirs))
