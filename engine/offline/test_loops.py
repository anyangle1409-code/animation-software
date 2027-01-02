import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from compile_loops import build, motion, sources


class Loops(unittest.TestCase):
    def test_seam(self):
        self.assertRaises(ValueError,motion,bytes(54*90*60),60)
        bad=b''.join(bytes([i])*54*90 for i in range(60))
        self.assertRaisesRegex(ValueError,'Loop jump',motion,bad,60)
        good=b''.join(bytes([min(i,60-i)])*54*90 for i in range(60))
        self.assertEqual(motion(good,60)['joinRms'],1)

    def test_incomplete(self):
        self.assertRaisesRegex(ValueError,'frame count',motion,b'0',60)

    def test_protect(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            self.assertRaises(FileExistsError,build,root,root,['compact'])
            self.assertRaises(ValueError,sources,root)

    def test_catalog(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/'curl.mp4').touch()
            item=dict(id='curl',title='Alternating curl',source='curl.mp4')
            for data in [[item,dict(item,id='Curl')],[dict(item,source='../curl.mp4')],[dict(item,id='../bad')]]:
                (root/'catalog.json').write_text(json.dumps(data))
                self.assertRaises(ValueError,sources,root)
