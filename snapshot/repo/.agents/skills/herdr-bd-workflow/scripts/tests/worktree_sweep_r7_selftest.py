"""隔離假 repo：逐項核對所屬 repo；其他 repo 失敗不阻擋。"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

p = Path(__file__).resolve().parents[1] / 'worktree-sweep.py'
spec = importlib.util.spec_from_file_location('sweep_r7', p)
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)

# 只在暫存 repo 建立既有隔離資料，測舊資料到期規則；新入口不再隔離。
process_patch = patch.object(sweep.simple, 'process_dirs', return_value=[])
process_patch.start()
def seed_legacy(repo, main, rows):
    trash = Path(main) / '.cache/worktree-trash'
    trash.mkdir(parents=True, exist_ok=True)
    sweep.apply_locked(repo, main, rows, trash, 3, repo, main)


def git(path, *args):
    return subprocess.run(['git', *map(str, args)], cwd=path, capture_output=True, text=True, check=True).stdout.strip()


with tempfile.TemporaryDirectory(prefix='worktree-r7-') as temporary:
    root = Path(temporary)
    real_datetime = dt.datetime

    class FourDaysAgo(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - dt.timedelta(days=4)

    items = {}
    for name in ('A', 'B'):
        repo = root / ('repo-' + name)
        repo.mkdir()
        git(repo, 'init', '-b', 'master')
        git(repo, 'config', 'user.name', 'Fixture')
        git(repo, 'config', 'user.email', 'fixture@example.invalid')
        (repo / '.gitignore').write_text('.cache/\n')
        (repo / 'tracked').write_text(name)
        git(repo, 'add', '.'); git(repo, 'commit', '-m', 'base')
        candidate = root / ('candidate-' + name)
        git(repo, 'worktree', 'add', '-b', 'candidate-' + name, candidate)
        index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
        issues = [({'id': name, 'status': 'closed'}, str(candidate))]
        main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
        with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
            seed_legacy(repo, main, rows)
        item = next(p for p in (repo / '.cache/worktree-trash').iterdir() if p.is_dir() and p.name != '.deleting')
        assert sweep.manifest_path(item).is_file()
        items[name] = (repo, main, item)

    repo_a, main_a, item_a = items['A']
    repo_b, main_b, item_b = items['B']
    discovery = root / 'discovery'
    discovery.mkdir()
    config = {'repositories': [{'name': 'A', 'path': str(repo_a)}, {'name': 'B', 'path': str(repo_b)}], 'discovery_root': str(discovery)}
    real_run = sweep.run
    def unavailable_a_discovery(args, cwd, timeout=20, env=None):
        if Path(cwd).resolve() == repo_a.resolve():
            raise subprocess.CalledProcessError(1, args)
        return real_run(args, cwd, timeout=timeout, env=env)
    errors = []
    with patch.object(sweep, 'run', side_effect=unavailable_a_discovery):
        found = sweep.discover(config, errors)
    assert [name for name, _ in found] == ['A', 'B'] and errors
    bad_group = discovery / 'unreadable-group'
    bad_group.mkdir()
    real_iterdir = Path.iterdir
    def unreadable_group(path):
        if path == bad_group:
            raise PermissionError('fixture')
        return real_iterdir(path)
    group_errors = []
    with patch.object(Path, 'iterdir', unreadable_group):
        found = sweep.discover(config, group_errors)
    assert [name for name, _ in found] == ['A', 'B'] and group_errors
    def unreadable_root(path):
        if path == discovery:
            raise PermissionError('fixture')
        return real_iterdir(path)
    root_errors = []
    with patch.object(Path, 'iterdir', unreadable_root):
        found = sweep.discover(config, root_errors)
    assert [name for name, _ in found] == ['A', 'B'] and root_errors
    manifest_b = sweep.manifest_path(item_b)
    original_manifest = manifest_b.read_bytes()
    decoded = json.loads(original_manifest)
    assert decoded['version'] == 2 and decoded['owner_repo'] == str(repo_b.resolve())
    assert decoded['git_common_dir'] == str((repo_b / '.git').resolve())
    decoded['version'] = 1
    for key in ('owner_repo', 'git_common_dir', 'git_dir'):
        decoded.pop(key)
    manifest_b.write_text(json.dumps(decoded))
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo_b, main_b, [])
    assert item_b.is_dir(), 'legacy manifest without owner proof must be retained'
    manifest_b.write_bytes(original_manifest)
    pointer_b = (item_b / '.git').read_bytes()
    (item_b / '.git').write_bytes((item_a / '.git').read_bytes())
    real_worktrees = sweep.worktrees

    def unavailable_a(repo):
        if Path(repo).resolve() == repo_a.resolve():
            raise subprocess.CalledProcessError(1, ['git', 'worktree', 'list'])
        return real_worktrees(repo)

    with patch.object(sweep, 'worktrees', side_effect=unavailable_a), patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo_b, main_b, [])
    assert item_b.is_dir(), 'manifest and .git mismatch must retain B'
    config.update({'issues_repo': str(repo_b), 'log_root': str(repo_b), 'snapshot_dir': str(root / 'snapshots'),
                   'keep': 2, 'du_timeout_seconds': 10, 'review_alert_threshold': 100,
                   'auth_by_repo': {'A': {'mainline': 'local:master'}, 'B': {'mainline': 'local:master'}}})
    config_path = root / 'config.json'
    config_path.write_text(json.dumps(config))
    sweep.save_snapshot(config, [], [])
    with patch.object(sweep, 'run', side_effect=unavailable_a_discovery), patch.object(sweep, 'load_issues', return_value=[]), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sys, 'argv', ['sweep', '--daily', '--apply', '--config', str(config_path)]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert sweep.main() == 1
    log = next((repo_b / 'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
    assert str(item_a) in log and '所屬 repo 登記無法確認' in log
    assert item_a.is_dir() and item_b.is_dir()
    (item_b / '.git').write_bytes(pointer_b)
    invalid_registries = ([], [{'worktree': 'relative', 'HEAD': 'a' * 40}],
                          [{'worktree': str(repo_b)}], [{'worktree': str(repo_b), 'HEAD': 'invalid'}],
                          [{'worktree': str(root / 'other'), 'HEAD': 'a' * 40}])
    for invalid in invalid_registries:
        b_calls = []
        def invalid_b_registry(repo):
            if Path(repo).resolve() == repo_b.resolve():
                b_calls.append(1)
                if len(b_calls) > 1:
                    return invalid
            return real_worktrees(repo)
        with patch.object(sweep, 'worktrees', side_effect=invalid_b_registry), patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            assert sweep.apply(repo_b, main_b, []), 'invalid owner registry must be treated as unavailable'
        assert item_b.is_dir()
    alert = io.StringIO()
    with patch.object(sweep, 'worktrees', side_effect=unavailable_a), patch.object(sweep, 'load_issues', return_value=[]), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sys, 'argv', ['sweep', '--daily', '--apply', '--config', str(config_path)]), contextlib.redirect_stdout(alert), contextlib.redirect_stderr(io.StringIO()):
        assert sweep.main() == 1
        assert sweep.apply(repo_a, main_a, []), 'A registry failure must stop A cleanup'
    alert_lines = alert.getvalue().splitlines()
    assert alert_lines[-1].startswith('工作樹檢查：') and all(line.startswith('⚠') for line in alert_lines[:-1])
    assert item_a.is_dir() and not item_b.exists()
    log = next((repo_b / 'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
    assert str(item_a) in log and '所屬 repo 登記無法確認' in log
    print('R7: unrelated registry failure does not block B; A remains; mismatched .git is retained')

# 子模組的共用 Git 目錄位於父 repo 的 .git/modules；歸屬仍須正確判斷。
with tempfile.TemporaryDirectory(prefix='worktree-r7-submodule-') as temporary:
    root = Path(temporary)
    source = root / 'source'
    source.mkdir()
    git(source, 'init', '-b', 'master')
    git(source, 'config', 'user.name', 'Fixture')
    git(source, 'config', 'user.email', 'fixture@example.invalid')
    (source / '.gitignore').write_text('.cache/\n')
    (source / 'tracked').write_text('submodule')
    git(source, 'add', '.'); git(source, 'commit', '-m', 'base')
    parent = root / 'parent'
    parent.mkdir()
    git(parent, 'init', '-b', 'master')
    git(parent, 'config', 'user.name', 'Fixture')
    git(parent, 'config', 'user.email', 'fixture@example.invalid')
    git(parent, '-c', 'protocol.file.allow=always', 'submodule', 'add', source, 'module')
    git(parent, 'commit', '-am', 'submodule')
    repo = parent / 'module'
    candidate = root / 'candidate-submodule'
    git(repo, 'worktree', 'add', '-b', 'candidate-submodule', candidate)
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 10 * 86400,) * 2)
    issues = [({'id': 'submodule', 'status': 'closed'}, str(candidate))]
    main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
    real_datetime = dt.datetime
    class FourDaysAgo(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - dt.timedelta(days=4)
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
        seed_legacy(repo, main, rows)
    item = next(p for p in (Path(main) / '.cache/worktree-trash').iterdir() if p.is_dir() and p.name != '.deleting')
    record = json.loads(sweep.manifest_path(item).read_text())
    assert record['git_common_dir'] == str((parent / '.git/modules/module').resolve())
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert not item.exists()
    print('R7: submodule worktree ownership and expiry are verified')

# 單一隔離項目檢查失敗，不阻擋同 repo 中其他已確認安全的項目。
with tempfile.TemporaryDirectory(prefix='worktree-r7-item-failure-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Fixture')
    git(repo, 'config', 'user.email', 'fixture@example.invalid')
    (repo / '.gitignore').write_text('.cache/\n')
    (repo / 'tracked').write_text('fixture')
    git(repo, 'add', '.'); git(repo, 'commit', '-m', 'base')
    issues = []
    for name in ('first', 'second'):
        candidate = root / name
        git(repo, 'worktree', 'add', '-b', name, candidate)
        index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
        issues.append(({'id': name, 'status': 'closed'}, str(candidate)))
    main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
    real_datetime = dt.datetime
    class FourDaysAgo(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - dt.timedelta(days=4)
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
        seed_legacy(repo, main, rows)
    items = [p for p in (repo / '.cache/worktree-trash').iterdir() if p.is_dir() and p.name != '.deleting']
    assert len(items) == 2
    first, second = items
    real_nested = sweep.has_nested_git
    def one_unreadable(item):
        if item == first:
            raise OSError('fixture')
        return real_nested(item)
    with patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep, 'has_nested_git', side_effect=one_unreadable), contextlib.redirect_stdout(io.StringIO()):
        assert sweep.apply(repo, main, []), 'individual failure must still report failure'
    assert first.is_dir() and not second.exists()
    print('R7: one item failure does not block another eligible item')

# 從同 repo 的另一個工作樹執行時，紀錄必須指向穩定的主工作樹。
with tempfile.TemporaryDirectory(prefix='worktree-r7-caller-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Fixture')
    git(repo, 'config', 'user.email', 'fixture@example.invalid')
    (repo / '.gitignore').write_text('.cache/\n')
    (repo / 'tracked').write_text('fixture')
    git(repo, 'add', '.'); git(repo, 'commit', '-m', 'base')
    runner, candidate = root / 'runner', root / 'candidate'
    for path in (runner, candidate):
        git(repo, 'worktree', 'add', '-b', path.name, path)
        index = Path(git(path, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
    issues = [({'id': 'candidate', 'status': 'closed'}, str(candidate))]
    main, rows = sweep.scan(runner, issues, [runner], git(repo, 'rev-parse', 'master'), mainline='local:master')
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[runner]), contextlib.redirect_stdout(io.StringIO()):
        seed_legacy(runner, main, rows)
    item = next(p for p in (repo / '.cache/worktree-trash').iterdir() if p.is_dir() and p.name != '.deleting')
    record = json.loads(sweep.manifest_path(item).read_text())
    assert record['owner_repo'] == str(repo.resolve())
    print('R7: a secondary caller records the stable primary repo')
