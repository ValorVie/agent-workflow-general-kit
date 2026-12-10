"""驗證自測環境、指定組別與已知失敗的處理。"""
import importlib.util
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('selftest_all', SCRIPTS / 'tests/selftest-all.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class Runner(unittest.TestCase):
    def test_environment_excludes_session_state(self):
        with patch.dict(os.environ, {'PATH': '/bin', 'HOME': '/tmp/example', 'LANG': 'C',
                                     'CLAUDE_PROJECT_DIR': '/wrong', 'HERDR_PANE_ID': 'wrong'}, clear=True):
            self.assertEqual(runner.test_environment(), {'PATH': '/bin', 'HOME': '/tmp/example', 'LANG': 'C'})

    def test_selection_and_known_failure(self):
        known = next(iter(runner.KNOWN_FAILURES))
        passing = next(name for name in runner.SUITES if name not in runner.KNOWN_FAILURES)
        with patch.object(runner, 'run', side_effect=lambda scripts, suite: (1 if suite == known else 0, 'example')), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(['--suite', known, '--suite', passing]), 0)
        with patch.object(runner, 'run', return_value=(1, 'example')), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(['--suite', passing]), 1)

    def test_unknown_suite_is_error(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            runner.main(['--suite', 'unknown-suite'])

    def test_known_failure_changed_warns_without_blocking(self):
        known = next(iter(runner.KNOWN_FAILURES))
        with patch.object(runner, 'failure_baselines', return_value={known: '原本錯誤'}), \
             patch.object(runner, 'run', return_value=(1, '新錯誤')), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(runner.main(['--suite', known]), 0)
        self.assertIn('已知不過的組出現新失敗', output.getvalue())
        with patch.object(runner, 'failure_baselines', return_value={known: '原本錯誤'}), \
             patch.object(runner, 'run', return_value=(1, '原本錯誤')), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(runner.main(['--suite', known]), 0)
        self.assertNotIn('已知不過的組出現新失敗', output.getvalue())
        self.assertEqual(runner.normalized_failure("missing '/tmp/tmp1234abcd/path'"),
                         runner.normalized_failure("missing '/tmp/tmp5678efgh/path'"))


if __name__ == '__main__':
    unittest.main()
