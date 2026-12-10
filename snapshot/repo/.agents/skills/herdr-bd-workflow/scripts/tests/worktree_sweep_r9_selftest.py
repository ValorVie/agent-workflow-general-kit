import contextlib
import datetime as dt
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / 'worktree-sweep.py'
spec = importlib.util.spec_from_file_location('sweep_r9', TOOL)
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)

def git(repo, *args):
    return subprocess.run(['git', *map(str, args)], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

real_datetime = dt.datetime
class FourDaysAgo(real_datetime):
    @classmethod
    def now(cls, tz=None):
        return real_datetime.now(tz) - dt.timedelta(days=4)

for scenario in ('herdr_failure', 'in_use', 'late_in_use', 'manifest_changed'):
    with tempfile.TemporaryDirectory(prefix='worktree-r9-') as temporary:
        root = Path(temporary)
        repo = root / 'repo'
        repo.mkdir()
        git(repo, 'init', '-b', 'master')
        git(repo, 'config', 'user.name', 'Review')
        git(repo, 'config', 'user.email', 'review@example.invalid')
        (repo / '.gitignore').write_text('.cache/\n')
        (repo / 'tracked').write_text('complete source file')
        git(repo, 'add', '.')
        git(repo, 'commit', '-m', 'base')
        candidate = root / 'candidate'
        git(repo, 'worktree', 'add', '-b', 'candidate', candidate)
        index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 10 * 86400,) * 2)
        issues = [({'id': 'fixture', 'status': 'closed'}, str(candidate))]
        with patch.object(sweep.simple, 'process_dirs', return_value=[]):
            main, rows = sweep.scan(repo, issues, [], git(repo, 'rev-parse', 'master'), mainline='local:master')
        assert rows[0]['class'] == '可清'
        trash = repo / '.cache/worktree-trash'
        trash.mkdir(parents=True)
        # Build a legacy quarantine fixture directly; new apply never creates one.
        with patch.object(sweep.simple, 'process_dirs', return_value=[]), patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.dt, 'datetime', FourDaysAgo), contextlib.redirect_stdout(io.StringIO()):
            sweep.apply_locked(repo, main, rows, trash, 3, repo, main)
        original = next(p for p in trash.iterdir() if p.is_dir() and p.name != '.deleting')
        def partial_delete(name, *, dir_fd=None):
            os.unlink(name + '/tracked', dir_fd=dir_fd)
            raise OSError('fixture I/O failure after deleting one file')
        partial_delete.avoids_symlink_attacks = True
        with patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep.shutil, 'rmtree', partial_delete), contextlib.redirect_stdout(io.StringIO()):
            # R6: a legacy cleanup error is logged, not propagated to the new sweep.
            sweep.apply(repo, main, [])
        staged, = [p for p in (trash / '.deleting').iterdir() if p.is_dir()]
        assert not original.exists() and not (staged / 'tracked').exists()
        assert sweep.read_quarantine_manifest(staged, original, sweep.manifest_path(staged)) is not None
        real_read = sweep.read_quarantine_manifest
        reads = []
        def changed_record(path, *args, **kwargs):
            result = real_read(path, *args, **kwargs)
            if path == staged:
                reads.append(1)
                if len(reads) == 3:
                    return None
            return result
        panes = OSError('fixture Herdr unavailable') if scenario == 'herdr_failure' else ([staged] if scenario == 'in_use' else [])
        if scenario == 'late_in_use':
            pane_patch = patch.object(sweep, 'pane_dirs', side_effect=[[], [staged]])
        else:
            pane_patch = patch.object(sweep, 'pane_dirs', side_effect=panes) if isinstance(panes, Exception) else patch.object(sweep, 'pane_dirs', return_value=panes)
        record_patch = patch.object(sweep, 'read_quarantine_manifest', side_effect=changed_record) if scenario == 'manifest_changed' else contextlib.nullcontext()
        with pane_patch, record_patch, contextlib.redirect_stdout(io.StringIO()):
            try:
                sweep.apply(repo, main, [])
            except RuntimeError:
                pass
        assert staged.is_dir() and sweep.manifest_path(staged).is_file(), scenario
        assert not original.exists() and not (staged / 'tracked').exists(), scenario
        log = next((repo / 'docs/records/worktree-sweep').glob('*.md')).read_text()
        assert str(staged) in log and f'已搬回 `{original}`' not in log, scenario
        if scenario == 'manifest_changed':
            assert len(reads) >= 3
        print(scenario + ': incomplete staged item and manifest retained and listed')
