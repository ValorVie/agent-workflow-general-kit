"""在拋棄式 repo 測試部分取出。"""
from pathlib import Path
import shutil
import importlib.util
import subprocess
import sys
import tempfile
import os
import time
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / 'repo'
    root.mkdir()
    def git(*args):
        return subprocess.run(['git', *args], cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    git('init', '-b', 'main')
    git('config', 'user.email', 'test@example.invalid')
    git('config', 'user.name', 'Test')
    scripts = root / '.agents/skills/herdr-bd-workflow/scripts'
    scripts.mkdir(parents=True)
    tool = scripts / 'worktree-create.py'
    shutil.copy2(Path(__file__).resolve().parents[1] / 'worktree-create.py', tool)
    for name in ('docs/records/acme-arch-test/keep', 'docs/records/acme-arch-other/omit', 'docs/report/omit', 'README'):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('data\n')
    git('add', '.')
    git('commit', '-m', 'fixture')
    target = Path(tmp) / 'tree'
    args = [sys.executable, str(tool), str(target), 'test/partial', 'acme-arch-test']
    subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert not target.exists()
    subprocess.run(args + ['--apply'], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert (target / 'docs/records/acme-arch-test/keep').is_file()
    assert not (target / 'docs/records/acme-arch-other/omit').exists()
    assert not (target / 'docs/report/omit').exists()
    assert (target / 'README').is_file()
    assert not subprocess.check_output(['git', 'status', '--porcelain'], cwd=target)
    spec = importlib.util.spec_from_file_location('simple', Path(__file__).resolve().parents[1] / 'worktree_simple.py')
    simple = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(simple)
    index = Path(subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-path', 'index'], cwd=target).decode().strip())
    os.utime(index, (time.time() - 90000,) * 2)
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=target).decode().strip()
    row = {'worktree': str(target), 'HEAD': head}
    with patch.object(simple, 'process_dirs', return_value=[]):
        assert simple.classify(row, [], head)['class'] == '可清', '部分取出的缺席路徑不能一律擋住'
        subprocess.run(['git', 'update-index', '--skip-worktree', 'README'], cwd=target, check=True)
        (target / 'README').write_text('hidden change')
        os.utime(index, (time.time() - 90000,) * 2)
        got = simple.classify(row, [], head)
        assert got['class'] == '保留', got
    print('部分取出：預覽、目標紀錄、排除與狀態通過')
