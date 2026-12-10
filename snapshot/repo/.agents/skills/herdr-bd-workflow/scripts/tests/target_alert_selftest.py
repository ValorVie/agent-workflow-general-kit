"""指定主控告警不可漏送，也不能送給其他主控。"""
import importlib
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
monitor = importlib.import_module('monitor')


class TargetAlertTest(unittest.TestCase):
    def test_target_and_idempotency(self):
        a = '11111111-1111-4111-8111-111111111111'
        b = '22222222-2222-4222-8222-222222222222'
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict('os.environ', {'BACKGROUND_TASK_ROOT': directory}):
            for sid in (a, b):
                monitor.runs.atomic(monitor.runs.root() / 'sessions' / sid / 'scope.conf', 'FALLBACK_ALERT_SOURCES="*"\n')
            monitor.add_alerts('decision-answer', ['答案'], target_session=a, event_key='replica:10')
            monitor.add_alerts('decision-answer', ['答案'], target_session=a, event_key='replica:10')
            self.assertEqual(len(monitor.unread(a)), 1)
            self.assertEqual(len(monitor.unread(b)), 0)


if __name__ == '__main__':
    unittest.main()
