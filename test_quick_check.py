"""Cache checks use a disposable firmware copy. Never edit the user's source."""
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import quick_check as q


@unittest.skipUnless(all((q.native.CODE/n).is_file() for n in q.native.PROJECT), '本机工程不可用')
class Quick(unittest.TestCase):
    def test_incremental(self):
        with tempfile.TemporaryDirectory(dir=q.ROOT) as tmp, patch.object(q,'CACHE',Path(tmp)/'cache'):
            source = Path(tmp)/'copy'
            source.mkdir()
            for n in q.native.PROJECT:
                shutil.copyfile(q.native.CODE/n,source/n)
            config = q.sim.config(dict(mode='lucky'))
            def run(**kw):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    result = q.check(source,config,**kw)
                return result,buf.getvalue()
            run(status=True)
            self.assertFalse(q.CACHE.exists())
            first,log = run()
            self.assertIn('实跑',log)
            with patch.object(q.sim, 'Run', side_effect=AssertionError('不应重跑')):
                self.assertEqual(first,run()[0])
                (source/'new_module.c').write_bytes(b'')
                self.assertIn('未编入仿真的文件有改动 new_module.c',run()[1])
            self.assertIn('实跑',run(force=True)[1])
            config['delay'] += 1
            self.assertIn('实跑',run()[1])
            changed = source/'image.c'
            changed.write_bytes(changed.read_bytes()+b'\n/* test */\n')
            self.assertIn('改动 image.c',run(status=True)[1])
            second,log = run()
            self.assertIn('改动 image.c',log)
            self.assertNotEqual(first['version'],second['version'])
            changed.unlink()
            with self.assertRaisesRegex(ValueError,'image.c'):
                run()
