import contextlib
import datetime as dt
import shutil
import stat
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / 'worktree-sweep.py'
spec = importlib.util.spec_from_file_location('sweep_review', TOOL)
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

with tempfile.TemporaryDirectory(prefix='worktree-r6-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Review')
    git(repo, 'config', 'user.email', 'review@example.invalid')
    (repo / 'tracked').write_text('base')
    git(repo, 'add', 'tracked')
    git(repo, 'commit', '-m', 'base')
    base = git(repo, 'rev-parse', 'HEAD')
    remote = root / 'remote.git'
    git(repo, 'init', '--bare', '--initial-branch=master', remote)
    git(repo, 'remote', 'add', 'origin', remote)
    git(repo, 'push', 'origin', 'master')
    git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/master')
    candidate = root / 'candidate'
    git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
    (candidate / 'tracked').write_text('candidate change')
    git(candidate, 'commit', '-am', 'candidate change')
    git(repo, 'push', 'origin', 'candidate:master')
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 90000,) * 2)
    issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
    upstream = sweep.fetch_upstream(repo)
    main, rows = sweep.scan(repo, issues, [], upstream)
    assert rows[0]['class'] == '可清'
    git(remote, 'update-ref', 'refs/heads/master', base)
    git(repo, 'fetch', 'origin')
    result = subprocess.run(['git', 'merge-base', '--is-ancestor', rows[0]['HEAD'], 'origin/master'], cwd=repo)
    assert result.returncode == 1
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        assert sweep.apply(repo, main, rows), 'R1: changed remote mainline must stop quarantine'
    assert candidate.is_dir()
    assert not list((repo / '.cache/worktree-trash').glob('*-candidate'))
    print('R1: changed remote mainline is retained')
    candidate_head = git(candidate, 'rev-parse', 'HEAD')
    git(repo, 'update-ref', 'refs/remotes/origin/master', candidate_head)
    main, rows = sweep.scan(repo, issues, [], candidate_head)
    git(repo, 'update-ref', 'refs/remotes/origin/main', candidate_head)
    git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/main')
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        assert sweep.apply(repo, main, rows), 'R1: changed mainline ref must stop quarantine even at same commit'
    assert candidate.is_dir()
    git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/master')
    main, rows = sweep.scan(repo, issues, [], candidate_head)
    tree = git(candidate, 'rev-parse', 'HEAD^{tree}')
    advanced = git(repo, 'commit-tree', tree, '-p', candidate_head, '-m', 'forward')
    git(repo, 'update-ref', 'refs/remotes/origin/master', advanced)
    assert subprocess.run(['git', 'merge-base', '--is-ancestor', candidate_head, advanced], cwd=repo).returncode == 0
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        assert not sweep.apply(repo, main, rows), 'mainline advancing must allow cleanup'
    assert not candidate.exists()
    git(repo, 'worktree', 'add', candidate, 'candidate')
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 90000,) * 2)
    git(repo, 'update-ref', 'refs/remotes/origin/master', candidate_head)
    main, rows = sweep.scan(repo, issues, [], candidate_head)
    def advance_during_nested_check(*args):
        git(repo, 'update-ref', 'refs/remotes/origin/master', advanced)
        return False
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep, 'has_nested_git', side_effect=advance_during_nested_check), contextlib.redirect_stdout(io.StringIO()):
        assert not sweep.apply(repo, main, rows), 'mainline advancing during checks must allow cleanup'
    assert not candidate.exists()
    git(repo, 'worktree', 'add', candidate, 'candidate')
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 90000,) * 2)
    foreign = repo / '.cache/worktree-trash/20000101-000000-manual-recovery'
    git(repo, 'worktree', 'add', '-b', 'manual-recovery', foreign)
    (foreign / 'operator-data').write_text('not created by sweep')
    discovery = root / 'discovery'
    discovery.mkdir()
    config = {'repositories': [{'name': 'fixture', 'path': str(repo)}],
              'discovery_root': str(discovery), 'issues_repo': str(repo),
              'log_root': str(repo), 'snapshot_dir': str(root / 'snapshots'),
              'keep': 14, 'review_alert_threshold': 100,
              'auth_by_repo': {'fixture': {'mainline': 'local:master'}}}
    config_path = root / 'config.json'
    config_path.write_text(json.dumps(config))
    sweep.save_snapshot(config, [], [])
    output = io.StringIO()
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[foreign]), patch.object(sweep.sys, 'argv', ['sweep', '--daily', '--apply', '--config', str(config_path)]), contextlib.redirect_stdout(output):
        assert sweep.main() == 0
    assert foreign.is_dir() and (foreign / 'operator-data').read_text() == 'not created by sweep'
    log = next((repo / 'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
    assert 'pane 或程序工作目錄在內' in log
    assert output.getvalue() == ''
    assert '無可核對隔離紀錄' in log
    before = log.count('無可核對隔離紀錄')
    missing = root / 'missing'
    saved = root / 'saved-missing'
    git(repo, 'worktree', 'add', '-b', 'missing', missing)
    os.rename(missing, saved)
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[foreign]), patch.object(sweep.sys, 'argv', ['sweep', '--daily', '--apply', '--config', str(config_path)]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert sweep.main() == 1
    log = next((repo / 'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
    assert log.count('無可核對隔離紀錄') > before and foreign.is_dir()
    os.rename(saved, missing)
    before = log.count('無可核對隔離紀錄')
    config['auth_by_repo']['fixture'] = {'type': 'store'}
    config_path.write_text(json.dumps(config))
    with patch.object(sweep, 'fetch_upstream', side_effect=RuntimeError('fetch 403')), patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[foreign]), patch.object(sweep.sys, 'argv', ['sweep', '--daily', '--apply', '--config', str(config_path)]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        assert sweep.main() == 1
    log = next((repo / 'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
    assert log.count('無可核對隔離紀錄') > before and foreign.is_dir()
    print('R2: unrecorded worktree and untracked data are retained')
    assert git(repo, 'branch', '--list', 'candidate').endswith('candidate')
    print('CONTROL: candidate branch is retained; all operations used isolated local fixture repos')

# 真正由工具隔離的目錄：pane 或重新註冊時保留，解除後才能到期清除。
with tempfile.TemporaryDirectory(prefix='worktree-r6-owned-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Review')
    git(repo, 'config', 'user.email', 'review@example.invalid')
    (repo / '.gitignore').write_text('.cache/\n')
    (repo / 'tracked').write_text('fixture')
    git(repo, 'add', '.'); git(repo, 'commit', '-m', 'base')
    candidate = root / 'owned'
    git(repo, 'worktree', 'add', '-b', 'owned', candidate)
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 10 * 86400,) * 2)
    issues = [({'id': 'owned', 'status': 'closed'}, str(candidate))]
    current = git(repo, 'rev-parse', 'master')
    main, rows = sweep.scan(repo, issues, [], current, mainline='local:master')
    assert rows[0]['class'] == '可清'
    real_datetime = dt.datetime
    class FourDaysAgo(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return real_datetime.now(tz) - dt.timedelta(days=4)
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
        seed_legacy(repo, main, rows)
    trash = repo / '.cache/worktree-trash'
    item = next(p for p in trash.iterdir() if p.is_dir() and p.name != '.deleting')
    assert sweep.manifest_path(item).is_file() and item.is_dir()
    manifest = sweep.manifest_path(item)
    backup = manifest.with_suffix('.fixture-backup')
    manifest.rename(backup)
    manifest.symlink_to(backup.name)
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir(), 'symlink manifest must not authorize deletion'
    manifest.unlink(); backup.rename(manifest)
    holding = trash / 'fixture-holding'
    item.rename(holding)
    item.mkdir()
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir() and holding.is_dir(), 'replaced directory must not be deleted'
    item.rmdir(); holding.rename(item)
    visible = [False]
    def becomes_used(_item):
        visible[0] = True
        return False
    with patch.object(sweep, 'pane_dirs', side_effect=lambda _: [item] if visible[0] else []), patch.object(sweep, 'has_nested_git', side_effect=becomes_used), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir(), 'pane appearing during inspection must prevent expiry'
    visible[0] = False
    original_worktrees = sweep.worktrees
    def newly_registered(path):
        result = original_worktrees(path)
        if visible[0]:
            result.append({'worktree': str(item / 'new-worktree'), 'HEAD': 'a' * 40})
        return result
    with patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep, 'worktrees', side_effect=newly_registered), patch.object(sweep, 'has_nested_git', side_effect=becomes_used), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir(), 'registration appearing during inspection must prevent expiry'
    with patch.object(sweep, 'pane_dirs', return_value=[item / 'inside']), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir()
    other = root / 'other-repo'
    other.mkdir()
    git(other, 'init', '-b', 'master')
    git(other, 'config', 'user.name', 'Review')
    git(other, 'config', 'user.email', 'review@example.invalid')
    (other / 'tracked').write_text('nested fixture')
    git(other, 'add', '.'); git(other, 'commit', '-m', 'base')
    nested = item / 'nested-worktree'
    git(other, 'worktree', 'add', '-b', 'nested', nested)
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert nested.is_dir(), 'nested registered worktree must be retained'
    git(other, 'worktree', 'remove', nested)
    old_pointer = (item / '.git').read_bytes()
    (item / '.git').unlink()
    git(item, 'init', '-b', 'other-main')
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir(), 'registered worktree must be retained'
    shutil.rmtree(item / '.git')
    (item / '.git').write_bytes(old_pointer)
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert not item.exists() and not sweep.manifest_path(item).exists()
    assert git(repo, 'branch', '--list', 'owned') == 'owned'
    print('R2: recorded isolation expires only after pane and worktree protections clear')

# 紀錄寫入失敗時保留已隔離資料，後續也不得憑名稱刪除。
with tempfile.TemporaryDirectory(prefix='worktree-r6-record-error-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Review')
    git(repo, 'config', 'user.email', 'review@example.invalid')
    (repo / '.gitignore').write_text('.cache/\n')
    (repo / 'tracked').write_text('fixture')
    git(repo, 'add', '.'); git(repo, 'commit', '-m', 'base')
    candidate = root / 'candidate'
    git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 10 * 86400,) * 2)
    issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
    current = git(repo, 'rev-parse', 'master')
    main, rows = sweep.scan(repo, issues, [], current, mainline='local:master')
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep, 'save_quarantine_manifest', side_effect=OSError('fixture')), contextlib.redirect_stdout(io.StringIO()):
        try:
            seed_legacy(repo, main, rows)
        except RuntimeError:
            pass
        else:
            raise AssertionError('manifest failure must report failure')
    item = next(p for p in (repo / '.cache/worktree-trash').iterdir() if p.is_dir() and p.name != '.deleting')
    assert (item / 'tracked').read_text() == 'fixture' and not sweep.manifest_path(item).exists()
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert item.is_dir()
    print('R2: failed manifest leaves isolated data retained')

# 即使紀錄內容已寫出，目錄同步失敗時 pending 也必須阻止之後刪除。
with tempfile.TemporaryDirectory(prefix='worktree-r6-sync-error-') as temporary:
    root = Path(temporary)
    item = root / '20000101-000000-fixture'
    item.mkdir()
    (item / 'data').write_text('fixture')
    identity = item.lstat()
    fake_common = root / 'repo/.git'
    fake_gitdir = fake_common / 'worktrees/fixture'
    (item / '.git').write_text('gitdir: ' + str(fake_gitdir) + '\n')
    real_fsync = os.fsync
    dir_calls = []
    def fail_second_dir_sync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            dir_calls.append(1)
            if len(dir_calls) == 2:
                raise OSError('fixture directory sync failure')
        return real_fsync(fd)
    with patch.object(sweep.os, 'fsync', side_effect=fail_second_dir_sync):
        try:
            sweep.save_quarantine_manifest(item, str(root / 'original'), 'a' * 40, identity, root / 'repo', fake_common, fake_gitdir)
        except OSError:
            pass
        else:
            raise AssertionError('sync failure must be reported')
    assert item.is_dir() and sweep.manifest_path(item).is_file()
    assert sweep.read_quarantine_manifest(item) is None
    print('R2: unfinished manifest never authorizes expiry')
