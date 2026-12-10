"""不同檔案系統的已合併工作樹依新規則直接清理。"""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / 'worktree-sweep.py'
spec = importlib.util.spec_from_file_location('sweep_xdev', TOOL)
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)

def git(repo, *args):
    return subprocess.run(['git', *map(str, args)], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

home_base = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='worktree-xdev-', dir=home_base) as home_tmp, \
        tempfile.TemporaryDirectory(prefix='worktree-xdev-', dir='/dev/shm') as other_tmp:
    if os.stat(home_tmp).st_dev == os.stat(other_tmp).st_dev:
        print('SKIP：兩個暫存目錄在同一個檔案系統')
        sys.exit(0)
    repo = Path(home_tmp) / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Review')
    git(repo, 'config', 'user.email', 'review@example.invalid')
    (repo / '.gitignore').write_text('.cache/\n')
    (repo / 'tracked').write_text('x')
    git(repo, 'add', '.')
    git(repo, 'commit', '-m', 'base')
    candidate = Path(other_tmp) / 'candidate'
    git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 10 * 86400,) * 2)
    issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
    with patch.object(sweep.simple, 'process_dirs', return_value=[]):
        main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
    assert rows[0]['class'] == '可清', rows
    with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        assert not sweep.apply(repo, main, rows)
    assert not candidate.exists(), '跨檔案系統仍應直接清理已合併工作樹'
    log = next((repo / 'docs/records/worktree-sweep').iterdir()).read_text()
    assert '已刪' in log and git(repo, 'branch', '--list', 'candidate') == 'candidate', log
print('PASS worktree_sweep_cross_device_selftest')
