"""panes.tsv 並行讀改寫自測：20 個 pane-add 同時跑，登記列不能少。
執行：uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/panes_lock_selftest.py
"""
import os
import fcntl
import importlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / "background-task.py"
sys.path.insert(0, str(TOOL.parent))
module = importlib.import_module('background-task')
SID = "00000000-0000-4000-8000-000000000001"
with tempfile.TemporaryDirectory() as tmp:
    fake_bd = Path(tmp) / 'bd'
    fake_bd.write_text('#!/bin/sh\nif [ "$1" = "--readonly" ]; then printf \'[{"metadata":{"lead_session":"fixture"}}]\'; fi\n')
    fake_bd.chmod(0o755)
    env = dict(os.environ, BACKGROUND_TASK_ROOT=tmp, BD_BIN=str(fake_bd))
    procs = [subprocess.Popen([sys.executable, str(TOOL), "pane-add", f"w9:p{i}", "--save", f"s{i}.txt", "--bead", "acme-arch-test",
                               "--session", SID], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for i in range(20)]
    errs = [p.communicate()[1] for p in procs]
    assert all(p.returncode == 0 for p in procs), errs
    rows = [l for l in (Path(tmp) / "sessions" / SID / "panes.tsv").read_text().splitlines() if l and not l.startswith("#")]
    assert len(rows) == 20, len(rows)
    # adopt 等來源鎖時新增的登記，也必須搬到目的端。
    old = Path(tmp) / 'sessions' / SID / 'panes.tsv'
    new_sid = '00000000-0000-4000-8000-000000000002'
    with old.with_name('panes.tsv.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        proc = subprocess.Popen([sys.executable, str(TOOL), 'adopt', '--from', SID, '--session', new_sid], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(.3)
        assert proc.poll() is None
        with old.open('a') as f:
            f.write('w9:late\tscreen\tacme-arch-test\t2026-01-01 00:00\t\n')
        fcntl.flock(lock, fcntl.LOCK_UN)
    out, err = proc.communicate(timeout=10)
    assert proc.returncode == 0, (out, err)
    assert 'w9:late' in (Path(tmp) / 'sessions' / new_sid / 'panes.tsv').read_text()
    assert 'w9:late' not in old.read_text()
    with patch.object(module.fcntl, 'flock', side_effect=BlockingIOError), \
         patch.object(module.time, 'monotonic', side_effect=[0, 31]), \
         patch.object(module.time, 'sleep'):
        try:
            with module.panes_lock(old):
                raise AssertionError('lock unexpectedly acquired')
        except TimeoutError:
            pass
        else:
            raise AssertionError('lock did not time out')
print("panes lock selftest PASS")
