"""指定計時精度時才改對應 timer；不呼叫 systemctl。"""
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
systemd = importlib.import_module('monitor_systemd')

class TestTimerAccuracy(unittest.TestCase):
    def test_accuracy_is_optional_and_specific(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(systemd, 'unit_dir', return_value=Path(d)), mock.patch.object(systemd, 'ctl'):
            systemd.install('human-answers', ['/bin/true'], interval='30s', accuracy='1s')
            text = (Path(d) / 'acme-mon-human-answers.timer').read_text()
            self.assertIn('AccuracySec=1s', text)
            systemd.install('existing', ['/bin/true'], interval='10min')
            text = (Path(d) / 'acme-mon-existing.timer').read_text()
            self.assertNotIn('AccuracySec=', text)

if __name__ == '__main__':
    unittest.main()
