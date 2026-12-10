import contextlib
import datetime as dt
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import stat
import tempfile
import time
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / 'worktree-sweep.py'
spec = importlib.util.spec_from_file_location('sweep_race', TOOL)
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)

# 只在暫存 repo 建立既有隔離資料，測舊資料到期規則；新入口不再隔離。
process_patch = patch.object(sweep.simple, 'process_dirs', return_value=[])
process_patch.start()
def seed_legacy(repo, main, rows):
    trash = Path(main) / '.cache/worktree-trash'
    trash.mkdir(parents=True, exist_ok=True)
    sweep.apply_locked(repo, main, rows, trash, 3, repo, main)

def git(repo, *args):
    return subprocess.run(['git', *map(str, args)], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

def init(repo):
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Review')
    git(repo, 'config', 'user.email', 'review@example.invalid')
    (repo / '.gitignore').write_text('.cache/\n')
    (repo / 'tracked').write_text('fixture')
    git(repo, 'add', '.')
    git(repo, 'commit', '-m', 'base')

real_datetime = dt.datetime
class FourDaysAgo(real_datetime):
    @classmethod
    def now(cls, tz=None):
        return real_datetime.now(tz) - dt.timedelta(days=4)

for scenario in ('nested_after_scan', 'replace_after_identity', 'replace_at_rename', 'replacement_after_stage', 'occupied_restore', 'restore_unavailable'):
    with tempfile.TemporaryDirectory(prefix='worktree-r8-race-') as temporary:
        root = Path(temporary)
        repo, other = root / 'repo', root / 'other'
        init(repo)
        init(other)
        candidate = root / 'candidate'
        git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
        index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
        issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
        main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
        assert rows[0]['class'] == '可清'
        with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
            seed_legacy(repo, main, rows)
        trash = repo / '.cache/worktree-trash'
        item = next(p for p in trash.iterdir() if p.is_dir() and p.name != '.deleting')
        real_nested, real_read = sweep.has_nested_git, sweep.read_quarantine_manifest
        called = []
        def nested_race(path):
            result = real_nested(path)
            if path != item or called:
                return result
            assert not result
            nested = path / 'nested'
            git(other, 'worktree', 'add', '-b', 'new-work', nested)
            (nested / 'operator-data').write_text('uncommitted recovery work')
            assert any(r['worktree'] == str(nested) for r in sweep.worktrees(other))
            called.append(str(nested))
            return result
        def identity_race(path, *args, **kwargs):
            record = real_read(path, *args, **kwargs)
            if path == item:
                called.append(1)
                if len(called) == 2:
                    path.rename(root / 'retained-original')
                    git(other, 'worktree', 'add', '-b', 'new-work', path)
                    (path / 'operator-data').write_text('uncommitted recovery work')
                    assert real_read(path) is None
            return record
        real_rename = os.rename
        staged_paths = []
        def rename_race(src, dst, *args, **kwargs):
            is_stage = kwargs.get('src_dir_fd') is not None and src == item.name and not called
            if not is_stage:
                return real_rename(src, dst, *args, **kwargs)
            if scenario == 'replace_at_rename':
                real_rename(item, root / 'retained-original')
                git(other, 'worktree', 'add', '-b', 'new-work', item)
                (item / 'operator-data').write_text('uncommitted recovery work')
                called.append(1)
                return real_rename(src, dst, *args, **kwargs)
            result = real_rename(src, dst, *args, **kwargs)
            staged = trash / '.deleting' / dst
            staged_paths.append(staged)
            if scenario == 'replacement_after_stage':
                git(other, 'worktree', 'add', '-b', 'new-work', item)
                (item / 'operator-data').write_text('uncommitted recovery work')
            else:
                if scenario == 'occupied_restore':
                    item.mkdir()
                git(other, 'worktree', 'add', '-b', 'new-work', staged / 'nested')
                (staged / 'nested' / 'operator-data').write_text('uncommitted recovery work')
            called.append(1)
            return result
        if scenario == 'nested_after_scan':
            kwargs = {'has_nested_git': nested_race}
        elif scenario == 'replace_after_identity':
            kwargs = {'read_quarantine_manifest': identity_race}
        else:
            kwargs = {}
        rename_patch = patch.object(sweep.os, 'rename', side_effect=rename_race) if scenario in {'replace_at_rename', 'replacement_after_stage', 'occupied_restore', 'restore_unavailable'} else contextlib.nullcontext()
        restore_patch = patch.object(sweep, 'rename_noreplace', side_effect=OSError('fixture unavailable')) if scenario == 'restore_unavailable' else contextlib.nullcontext()
        output = io.StringIO()
        test_patch = patch.multiple(sweep, **kwargs) if kwargs else contextlib.nullcontext()
        with patch.object(sweep, 'pane_dirs', return_value=[]), test_patch, rename_patch, restore_patch, contextlib.redirect_stdout(output):
            try:
                sweep.apply(repo, main, [])
            except RuntimeError:
                pass
        assert called and (item.exists() if scenario != 'restore_unavailable' else not item.exists()), (scenario, called, list(trash.iterdir()), next((repo / 'docs/records/worktree-sweep').glob('*.md')).read_text())
        assert stat.S_IMODE((trash / '.deleting').stat().st_mode) == 0o700
        if scenario == 'replacement_after_stage':
            assert staged_paths and not staged_paths[0].exists()
        if scenario == 'replace_at_rename':
            assert (root / 'retained-original').is_dir()
        if scenario in {'occupied_restore', 'restore_unavailable'}:
            assert staged_paths and (staged_paths[0] / 'nested/operator-data').read_text() == 'uncommitted recovery work'
            log = next((repo / 'docs/records/worktree-sweep').glob('*.md')).read_text()
            assert '原位置已佔用或無法安全搬回' in log
        else:
            preserved = item / 'nested' / 'operator-data' if scenario == 'nested_after_scan' else item / 'operator-data'
            assert preserved.read_text() == 'uncommitted recovery work'
        assert any('new-work' == r['branch'] and 'prunable' not in r for r in sweep.worktrees(other))
        print(scenario + ': retained registered worktree and untracked data')
print('All mutations and deletions were limited to this script temporary fixture repos.')

# 改名後才出現所屬 repo 登記或 pane 時，必須重新查出並搬回。
for signal in ('registry', 'pane'):
    with tempfile.TemporaryDirectory(prefix='worktree-r8-late-signal-') as temporary:
        root = Path(temporary)
        repo = root / 'repo'
        init(repo)
        candidate = root / 'candidate'
        git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
        index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
        issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
        main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
        with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
            seed_legacy(repo, main, rows)
        trash = repo / '.cache/worktree-trash'
        original = next(p for p in trash.iterdir() if p.is_dir() and p.name != '.deleting')
        moved = []
        real_rename, real_worktrees = os.rename, sweep.worktrees
        def after_rename(src, dst, *args, **kwargs):
            result = real_rename(src, dst, *args, **kwargs)
            if src == original.name and kwargs.get('src_dir_fd') is not None:
                moved.append(trash / '.deleting' / dst)
            return result
        def late_registry(path):
            entries = real_worktrees(path)
            if signal == 'registry' and moved:
                entries.append({'worktree': str(moved[0]), 'HEAD': 'a' * 40})
            return entries
        def late_pane(*args):
            return [moved[0]] if signal == 'pane' and moved else []
        with patch.object(sweep.os, 'rename', side_effect=after_rename), patch.object(sweep, 'worktrees', side_effect=late_registry), patch.object(sweep, 'pane_dirs', side_effect=late_pane), contextlib.redirect_stdout(io.StringIO()):
            try:
                sweep.apply(repo, main, [])
            except RuntimeError:
                pass
        assert moved and original.is_dir() and (original / 'tracked').read_text() == 'fixture'
        assert not moved[0].exists()
        print('late ' + signal + ': staged item restored intact')

# 模擬 rename 後中斷：有紀錄且身分相符者可續清，其餘殘留保留並列出。
with tempfile.TemporaryDirectory(prefix='worktree-r8-resume-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    init(repo)
    issues = []
    for name in ('resumable', 'invalid'):
        candidate = root / name
        git(repo, 'worktree', 'add', '-b', name, candidate)
        index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
        issues.append(({'id': name, 'status': 'closed'}, str(candidate)))
    main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
        seed_legacy(repo, main, rows)
    trash = repo / '.cache/worktree-trash'
    directory = trash / '.deleting'
    original_items = {p.name.rsplit('-', 1)[-1]: p for p in trash.iterdir() if p.is_dir() and p.name != '.deleting'}
    staged = {}
    for name, stage_name in [('resumable', 'a' * 32), ('invalid', 'b' * 32)]:
        original = original_items[name]
        dest = directory / stage_name
        os.link(sweep.manifest_path(original), sweep.manifest_path(dest))
        os.rename(original, dest)
        staged[name] = dest
    (staged['invalid'] / '.git').write_text('gitdir: /nonexistent/other\n')
    unknown = directory / ('c' * 32)
    unknown.mkdir()
    (unknown / 'operator-data').write_text('retain')
    lone_manifest = directory / (('d' * 32) + '.manifest.json')
    lone_manifest.write_text('{}')
    bad_item = directory / ('e' * 32)
    bad_item.mkdir()
    bad_manifest = sweep.manifest_path(bad_item)
    bad_manifest.mkdir()
    def refuse_delete(path, *, dir_fd=None):
        raise OSError('fixture deletion failure')
    refuse_delete.avoids_symlink_attacks = True
    with patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.shutil, 'rmtree', refuse_delete), contextlib.redirect_stdout(io.StringIO()):
        assert sweep.apply(repo, main, []), 'recovery deletion failure must report failure'
    assert staged['resumable'].is_dir()
    real_iterdir = Path.iterdir
    def entries_snapshot(path):
        entries = list(real_iterdir(path))
        if path == directory:
            entries.sort(key=lambda entry: (entry.name.endswith('.manifest.json'), entry.name))
        return iter(entries)
    with patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(Path, 'iterdir', entries_snapshot), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert not staged['resumable'].exists() and not sweep.manifest_path(staged['resumable']).exists()
    assert staged['invalid'].is_dir() and (unknown / 'operator-data').read_text() == 'retain' and lone_manifest.is_file()
    assert bad_item.is_dir() and bad_manifest.is_dir()
    log = next((repo / 'docs/records/worktree-sweep').glob('*.md')).read_text()
    assert str(staged['invalid']) in log and str(unknown) in log and str(lone_manifest) in log
    assert str(bad_item) in log and str(bad_manifest) in log
    assert f'保留待刪殘留 `{sweep.manifest_path(staged["resumable"])}`' not in log
    print('restart: valid staged item removed; invalid and unrecorded residuals retained and listed')

# 刪除已開始但失敗時，不把可能不完整的目錄當成完整項目搬回。
with tempfile.TemporaryDirectory(prefix='worktree-r8-partial-') as temporary:
    root = Path(temporary)
    repo = root / 'repo'
    init(repo)
    candidate = root / 'candidate'
    git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 10 * 86400,) * 2)
    issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
    main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
        seed_legacy(repo, main, rows)
    trash = repo / '.cache/worktree-trash'
    original = next(p for p in trash.iterdir() if p.is_dir() and p.name != '.deleting')
    def partial_delete(name, *, dir_fd=None):
        os.unlink(name + '/tracked', dir_fd=dir_fd)
        raise OSError('fixture partial deletion')
    partial_delete.avoids_symlink_attacks = True
    with patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.shutil, 'rmtree', partial_delete), contextlib.redirect_stdout(io.StringIO()):
        assert sweep.apply(repo, main, []), 'partial deletion must report failure'
    stages = [p for p in (trash / '.deleting').iterdir() if p.is_dir()]
    assert len(stages) == 1 and not original.exists() and sweep.manifest_path(stages[0]).is_file()
    assert (stages[0] / '.git').is_file() and not (stages[0] / 'tracked').exists()
    with patch.object(sweep, 'pane_dirs', return_value=[]), contextlib.redirect_stdout(io.StringIO()):
        sweep.apply(repo, main, [])
    assert not stages[0].exists()
    print('partial deletion: staged remainder retained, then safely resumed')

# 既有待刪目錄若權限不符或是符號連結，只拒絕，不改權限或追隨。
with tempfile.TemporaryDirectory(prefix='worktree-r8-mode-') as temporary:
    root = Path(temporary)
    trash = root / 'trash'
    trash.mkdir()
    directory = trash / '.deleting'
    directory.mkdir(mode=0o755)
    os.chmod(directory, 0o755)
    try:
        sweep.open_deleting(trash)
    except ValueError:
        pass
    else:
        raise AssertionError('existing public deleting directory must be rejected')
    assert stat.S_IMODE(directory.stat().st_mode) == 0o755
    directory.rmdir()
    outside = root / 'outside'
    outside.mkdir()
    (outside / 'data').write_text('retain')
    directory.symlink_to(outside, target_is_directory=True)
    try:
        sweep.open_deleting(trash)
    except OSError:
        pass
    else:
        raise AssertionError('deleting symlink must be rejected')
    assert (outside / 'data').read_text() == 'retain'
    print('deleting directory: wrong mode and symlink rejected without modification')
