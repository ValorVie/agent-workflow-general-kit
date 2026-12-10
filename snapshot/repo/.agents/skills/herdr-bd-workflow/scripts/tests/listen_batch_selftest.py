"""接收器在未讀變動時等待靜止窗，並遵守最大等待時間。"""
import contextlib
import importlib
import io
import pathlib
import runpy
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
monitor = importlib.import_module('monitor')
SID = '11111111-1111-4111-8111-111111111111'


class ListenBatchTest(unittest.TestCase):
    def test_full_suite_registers_listener_tests(self):
        runner = runpy.run_path(str(pathlib.Path(__file__).with_name('selftest-all.py')))
        self.assertEqual(runner['SUITES'].get('listen-batch'), [sys.executable, 'tests/listen_batch_selftest.py'])

    def run_listen(self, arrivals, quiet=2, limit=8):
        clock = [0.0]
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict('os.environ', {'BACKGROUND_TASK_ROOT': directory}):
            scope = monitor.runs.root() / 'sessions' / SID / 'scope.conf'
            scope.parent.mkdir(parents=True)
            scope.write_text('')
            def unread(_):
                return [dict(seq=i, at='2026-01-01T00:00:00', source='test', text=str(i))
                        for i, at in enumerate(arrivals, 1) if clock[0] >= at]
            def sleep(seconds):
                clock[0] += seconds
            def number(key, kind=float):
                return {'FALLBACK_ALERT_QUIET_SEC': quiet, 'FALLBACK_ALERT_MAX_WAIT_SEC': limit,
                        'FALLBACK_ALERT_ESCALATE_MIN': 10, 'FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS': 24}[key]
            out = io.StringIO()
            with mock.patch.object(monitor, 'unread', side_effect=unread), mock.patch.object(monitor, 'number', side_effect=number), mock.patch.object(monitor.time, 'monotonic', side_effect=lambda: clock[0]), mock.patch.object(monitor.time, 'sleep', side_effect=sleep), contextlib.redirect_stdout(out):
                monitor.cmd_listen(SimpleNamespace(session=SID, poll_sec=1, timeout=30))
            return out.getvalue(), clock[0]

    def test_collect_and_reset_quiet_window(self):
        output, elapsed = self.run_listen([0, 1])
        self.assertIn('#1 ', output)
        self.assertIn('#2 ', output)
        self.assertEqual(elapsed, 3)

    def test_no_alert_still_times_out(self):
        output, elapsed = self.run_listen([])
        self.assertIn('逾時，沒有新告警', output)
        self.assertEqual(elapsed, 30)

    def test_invalid_settings_use_safe_defaults(self):
        output, elapsed = self.run_listen([0, 1], quiet=float('nan'), limit=-1)
        self.assertIn('#2 ', output)
        self.assertEqual(elapsed, 7)

    def test_cap_during_continuous_arrivals(self):
        output, elapsed = self.run_listen([0, 1, 2, 3, 4], quiet=2, limit=3)
        self.assertIn('#4 ', output)
        self.assertNotIn('#5 ', output)
        self.assertEqual(elapsed, 3)


if __name__ == '__main__':
    unittest.main()
