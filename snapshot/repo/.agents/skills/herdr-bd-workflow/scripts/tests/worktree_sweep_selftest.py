"""在暫存 Git repo 驗證清理分類、保護與舊隔離資料。"""
import contextlib
import datetime as dt
import fcntl
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

TOOL = Path(os.environ.get('SWEEP_TEST_TOOL', Path(__file__).resolve().parents[1] / 'worktree-sweep.py'))
spec = importlib.util.spec_from_file_location('sweep', TOOL)
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)


def git(repo, *args, env=None):
    return subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True,
                          env={**os.environ, **(env or {})}, text=True).stdout.strip()


def test():
    with tempfile.TemporaryDirectory(prefix='worktree-sweep-test-') as tmp:
        root = Path(tmp); repo = root / 'repo'; repo.mkdir()
        git(repo, 'init', '-b', 'master')
        git(repo, 'config', 'user.email', 'test@example.invalid')
        git(repo, 'config', 'user.name', 'Test')
        (repo / '.gitignore').write_text('.cache/\n.venv/\n')
        (repo / 'tracked').write_text('initial\n')
        git(repo, 'add', '.')
        git(repo, 'commit', '-m', 'initial')
        head = git(repo, 'rev-parse', 'HEAD')
        names = ('merged', 'recent', 'pane', 'dirty', 'env', 'assume', 'skip', 'ignored')
        paths = {name: root / name for name in names}
        for name, path in paths.items():
            git(repo, 'worktree', 'add', '-b', name, str(path))
            index = Path(git(path, 'rev-parse', '--git-path', 'index'))
            os.utime(index, (time.time() - 90000,) * 2)
        os.utime(Path(git(paths['recent'], 'rev-parse', '--git-path', 'index')), None)
        (paths['dirty'] / 'tracked').write_text('changed\n')
        os.utime(paths['dirty'] / 'tracked', (time.time() - 90000,) * 2)
        (paths['env'] / '.env').write_text('fixture')
        git(paths['assume'], 'update-index', '--assume-unchanged', 'tracked')
        git(paths['skip'], 'update-index', '--skip-worktree', 'tracked')
        for name in ('assume', 'skip'):
            (paths[name] / 'tracked').write_text('hidden change')
            os.utime(Path(git(paths[name], 'rev-parse', '--git-path', 'index')), (time.time()-90000,)*2)
        (paths['ignored'] / '.venv').mkdir()
        (paths['ignored'] / '.venv' / 'file').write_text('rebuildable')
        issues = [({'id': name, 'status': 'open'}, str(path)) for name, path in paths.items()]
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[paths['pane']]):
            main, rows = sweep.scan(repo, upstream=head, mainline='local:master')
            by_name = {Path(row['worktree']).name: row for row in rows}
            for name in ('merged', 'dirty', 'ignored'):
                assert by_name[name]['class'] == '可清', by_name[name]
            for name in ('recent', 'pane', 'env', 'assume', 'skip'):
                assert by_name[name]['class'] == '保留', by_name[name]
            assert 'assume-unchanged' in by_name['assume']['reason']
            assert 'skip-worktree' in by_name['skip']['reason']
            assert all(path.is_dir() for path in paths.values()), '預覽不得異動'
            assert not sweep.apply(repo, main, [by_name['merged']])
            assert not paths['merged'].exists() and git(repo, 'branch', '--list', 'merged') == 'merged'
            assert not list((repo / '.cache/worktree-trash').glob('*-merged'))
            assert paths['dirty'].is_dir() and paths['skip'].is_dir()
            with patch.object(sweep, 'load_issues', side_effect=ValueError('export failed')):
                try:
                    sweep.scan(repo, upstream=head, mainline='local:master')
                except ValueError:
                    pass
                else:
                    raise AssertionError('Beads 讀取失敗必須停止')
    print('classification and direct cleanup: PASS')


def regression():
    with tempfile.TemporaryDirectory(prefix='worktree-sweep-regression-') as tmp:
        root=Path(tmp); repo=root/'repo'; repo.mkdir()
        git(repo, 'init', '-b', 'master')
        git(repo, 'config', 'user.email', 'test@example.invalid'); git(repo, 'config', 'user.name', 'Test')
        (repo/'tracked').write_text('fixture'); git(repo,'add','.'); git(repo,'commit','-m','base')
        trash=repo/'.cache/worktree-trash'; trash.mkdir(parents=True)
        unknown=trash/'20000101-000000-unknown'; unknown.mkdir(); (unknown/'evidence').write_text('keep')
        with patch.object(sweep,'pane_dirs',return_value=[]):
            assert not sweep.apply(repo,repo,[])
        assert (unknown/'evidence').read_text() == 'keep'
        log=next((repo/'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
        assert str(unknown) in log and '無可核對隔離紀錄' in log
        with (trash/'.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                sweep.apply(repo,repo,[])
            except RuntimeError as exc:
                assert '正在執行' in str(exc)
            else:
                raise AssertionError('並行清理必須被鎖擋下')
    print('legacy preservation and lock: PASS')


def test_existing_branch_records_remain_visible():
    with tempfile.TemporaryDirectory(prefix='sweep-existing-') as tmp:
        root = Path(tmp); repo = root / 'repo'; repo.mkdir()
        git(repo, 'init', '-b', 'master')
        git(repo, 'config', 'user.email', 'test@example.invalid'); git(repo, 'config', 'user.name', 'Test')
        record = Path('docs/records/acme-arch-test/branch.md')
        (repo / record).parent.mkdir(parents=True)
        (repo / record).write_text('base')
        git(repo, 'add', '.'); git(repo, 'commit', '-m', 'base')
        candidate = root / 'candidate'
        git(repo, 'worktree', 'add', '-b', 'candidate', str(candidate))
        (candidate / record).write_text('branch evidence')
        git(candidate, 'commit', '-am', 'branch evidence')
        row = {'worktree': str(candidate), 'class': '保留', 'issues': []}
        original_resolve = Path.resolve
        def fixture_resolve(path, *args, **kwargs):
            if str(path) == '/home/repo_owner_acct/acme-arch':
                return original_resolve(repo)
            return original_resolve(path, *args, **kwargs)
        with patch.object(Path, 'resolve', fixture_resolve), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.simple, 'process_dirs', return_value=[]):
            assert not sweep.apply(repo, repo, [row])
        assert (candidate / record).read_text() == 'branch evidence'
        assert not git(candidate, 'status', '--porcelain')
        sparse = subprocess.run(['git', 'sparse-checkout', 'list'], cwd=candidate, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert sparse.returncode != 0, '既有工作樹不得啟用部分取出'
    print('existing branch records remain visible: PASS')


def refresh_head():
    for eligible in (False, True):
        with tempfile.TemporaryDirectory(prefix="sweep-refresh-") as tmp:
            main, work, trash = (Path(tmp) / name for name in ("main", "work", "trash"))
            for path in (main, work, trash):
                path.mkdir()
            old = {"worktree": str(work), "HEAD": "a" * 40, "branch": "before", "class": "可清", "upstream": "u", "mainline_ref": "ref", "issues": []}
            changed = old | {"HEAD": "b" * 40, "branch": "after", "class": "可清" if eligible else "保留"}
            mainrow = {"worktree": str(main)}
            with patch.object(sweep, "worktrees", side_effect=[[mainrow, old], [mainrow, old], [mainrow, changed], [mainrow]]), \
                 patch.object(sweep, "recover_deleting", return_value=False), \
                 patch.object(sweep, "current_mainline", return_value=("ref", "u")), \
                 patch.object(sweep, "load_issues", return_value=[]), patch.object(sweep, "pane_dirs", return_value=[]), \
                 patch.object(sweep, "classify", side_effect=lambda row, *args: row), \
                 patch.object(sweep, "quarantine_owner", return_value=(main, main / ".git", main / ".git/worktrees/test")), \
                 patch.object(sweep.os, "rename") as rename, patch.object(sweep, "run", return_value=b""), \
                 patch.object(sweep, "save_quarantine_manifest") as save, contextlib.redirect_stdout(io.StringIO()):
                try:
                    sweep.apply_locked(main, main, [old], trash, 3, main, main)
                except RuntimeError:
                    assert not eligible
                if eligible:
                    assert save.call_args.args[2] == changed["HEAD"]
                else:
                    rename.assert_not_called()
    print("head refresh: PASS")


if __name__ == '__main__':
    test()
    regression()
    test_existing_branch_records_remain_visible()
    refresh_head()
