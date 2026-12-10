"""隔離的 Git 儲存庫驗證遠端主線合併判斷。"""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
import json
import contextlib
import io
import sys
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('sweep', Path(__file__).resolve().parents[1] / 'worktree-sweep.py')
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)
process_patch = patch.object(sweep.simple, 'process_dirs', return_value=[])
process_patch.start()

# stderr 可能含網址與 token；只可輸出已知的安全診斷字樣。
message = b"remote: Write access to repository not granted.\nfatal: unable to access 'https://user:SECRET-TOKEN@example.invalid/repo': The requested URL returned error: 403\n"
diagnostic = sweep.safe_git_stderr(message)
assert 'Write access to repository not granted' in diagnostic and '403' in diagnostic
assert 'SECRET-TOKEN' not in diagnostic and 'example.invalid' not in diagnostic
assert sweep.safe_git_stderr(b'unknown SECRET-TOKEN line') == '未辨識錯誤，詳細內容已隱藏'
assert sweep.configured_timeout({'status_timeout_seconds': 60}, 'status_timeout_seconds', 60) == 60
for invalid in (0, -1, '60', True, 3601):
    try:
        sweep.configured_timeout({'status_timeout_seconds': invalid}, 'status_timeout_seconds', 60)
    except ValueError:
        pass
    else:
        raise AssertionError('invalid timeout must fail closed')

def git(path, *args):
    return subprocess.run(['git', *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    remote, repo = root / 'remote.git', root / 'repo'
    subprocess.run(['git', 'init', '--bare', '--initial-branch=master', str(remote)], check=True, capture_output=True)
    subprocess.run(['git', 'clone', str(remote), str(repo)], check=True, capture_output=True)
    git(repo, 'config', 'user.name', 'Test')
    git(repo, 'config', 'user.email', 'test@example.invalid')
    (repo / 'tracked').write_text('base')
    (repo / '.gitignore').write_text('.codeindex\n.local.sample.env\n')
    git(repo, 'add', 'tracked', '.gitignore'); git(repo, 'commit', '-m', 'base'); git(repo, 'push', 'origin', 'master')
    git(repo, 'worktree', 'add', '-b', 'merged', str(root / 'merged'))
    (root / 'merged' / 'tracked').write_text('merged')
    git(root / 'merged', 'commit', '-am', 'merged')
    git(repo, 'push', 'origin', 'merged:master')
    git(repo, 'fetch', 'origin')
    git(repo, 'symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/master')
    git(repo, 'worktree', 'add', '-b', 'unmerged', str(root / 'unmerged'))
    (root / 'unmerged' / 'tracked').write_text('unmerged')
    git(root / 'unmerged', 'commit', '-am', 'unmerged')
    for name in ('merged', 'unmerged'):
        index = Path(git(root / name, 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 90000, time.time() - 90000))
    rows = {Path(r['worktree']).name: r for r in sweep.worktrees(repo)}
    with patch.object(sweep, 'fetch_upstream', side_effect=AssertionError('local mainline must never fetch')):
        assert sweep.resolve_mainline(repo, {'mainline': 'local:master'}) == git(repo, 'rev-parse', 'master')
    (root / 'merged' / '.codeindex').mkdir()
    (root / 'merged' / '.codeindex' / 'index').write_text('rebuildable')
    issue = ({'id': 'm', 'status': 'closed'}, str(root / 'merged'))
    assert sweep.classify(rows['merged'], [issue], [], time.time(), 'refs/remotes/origin/master')['class'] == '可清'
    (root / 'merged' / '.codeindex' / 'index').unlink()
    (root / 'merged' / '.codeindex').rmdir()
    (root / 'merged' / '.codeindex').write_text('not a directory')
    assert sweep.classify(rows['merged'], [issue], [], time.time(), 'refs/remotes/origin/master')['class'] == '可清'
    (root / 'merged' / '.codeindex').unlink()
    (root / 'index-target').mkdir()
    (root / 'merged' / '.codeindex').symlink_to(root / 'index-target', target_is_directory=True)
    assert sweep.classify(rows['merged'], [issue], [], time.time(), 'refs/remotes/origin/master')['class'] == '可清'
    (root / 'merged' / '.codeindex').unlink()
    (root / 'merged' / '.codeindex').mkdir()
    (root / 'merged' / '.codeindex' / 'index').write_text('rebuildable')
    (root / 'merged' / '.local.sample.env').write_text('fixture')
    assert sweep.classify(rows['merged'], [issue], [], time.time(), 'refs/remotes/origin/master')['class'] == '保留'
    (root / 'merged' / '.local.sample.env').unlink()
    for name, expected in [('merged', '可清'), ('unmerged', '保留')]:
        issue = ({'id': name, 'status': 'closed'}, str(root / name))
        got = sweep.classify(rows[name], [issue], [], time.time(), 'refs/remotes/origin/master')
        assert got['class'] == expected, got
    (root / 'merged' / 'tracked').write_text('dirty')
    assert sweep.classify(rows['merged'], [({'id': 'm', 'status': 'closed'}, str(root / 'merged'))], [], time.time(), 'refs/remotes/origin/master')['class'] == '保留'
    assert sweep.classify(rows['merged'], [], [root / 'merged'], time.time(), 'refs/remotes/origin/master')['class'] == '保留'
    discovery = root / 'superpowers'
    discovery.mkdir()
    parent = root / 'parent'
    parent.mkdir()
    git(parent, 'init', '-b', 'master')
    git(parent, 'config', 'user.name', 'Test')
    git(parent, 'config', 'user.email', 'test@example.invalid')
    git(parent, '-c', 'protocol.file.allow=always', 'submodule', 'add', str(remote), 'module')
    git(parent, 'commit', '-am', 'submodule')
    group = discovery / 'module'
    group.mkdir()
    git(parent / 'module', 'worktree', 'add', '-b', 'linked', str(group / 'linked'))
    config = {'repositories': [{'name': 'fixture', 'path': str(repo)}], 'discovery_root': str(discovery),
              'issues_repo': str(repo), 'snapshot_dir': str(root / 'snapshots'), 'log_root': str(repo),
              'keep': 2, 'du_timeout_seconds': 10, 'review_alert_threshold': 10, 'auth_by_repo': {'fixture': {'type': 'store'}}}
    discovered = sweep.discover(config)
    assert ('superpowers/module', parent / 'module') in discovered
    assert sweep.worktrees(parent / 'module')[0]['worktree'] == str(parent / 'module')
    config['discovery_root'] = str(root / 'empty-discovery')
    Path(config['discovery_root']).mkdir()
    assert sweep.auth_for_repo(root / 'merged', config) == {'type': 'store'}
    issues = [({'id': name, 'status': 'closed'}, str(root / name)) for name in ('merged', 'unmerged')]
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]):
        collected, errors = sweep.collect(config)
        assert not errors, errors
        indexed = {Path(r['worktree']).name: r for r in collected}
        assert indexed['merged']['class'] == '保留'
        assert indexed['unmerged']['class'] == '保留'
        assert indexed['merged']['size_kib'] is not None and indexed['merged']['merged'] is True
        snap = sweep.save_snapshot(config, collected, errors)
        assert len(json.loads(snap.read_text())['rows']) == 3
        sweep.save_snapshot(config, collected, errors)
        sweep.save_snapshot(config, collected, errors)
        assert len(sweep.snapshots(config)) == 2
        sweep.save_snapshot(config, collected + [collected[0] | {'repo': 'fixture-extra'}], errors)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sweep.list_snapshot(config, 'fixture')
        listing = out.getvalue()
        assert '最後 commit' in listing and '已合併' in listing and '可清合計' in listing
        assert 'fixture-extra' not in listing
        absent = root / 'absent-config.json'
        absent.write_text(json.dumps({**config, 'snapshot_dir': str(root / 'no-snapshot')}))
        daily = subprocess.run([sys.executable, str(sweep.__file__), '--daily', '--config', str(absent)], capture_output=True, text=True)
        assert daily.returncode != 0 and len(daily.stdout.splitlines()) == 2
        assert daily.stdout.splitlines()[0].startswith('⚠') and daily.stdout.splitlines()[1].startswith('工作樹檢查：')
        assert (root / 'merged').exists() and (root / 'unmerged').exists()
        git(root / 'merged', 'restore', 'tracked')
        index = Path(git(root / 'merged', 'rev-parse', '--git-path', 'index'))
        os.utime(index, (time.time() - 90000, time.time() - 90000))
        daily_config = root / 'daily-config.json'
        daily_config.write_text(json.dumps(config))
        output = io.StringIO()
        with patch.object(sys, 'argv', ['worktree-sweep.py', '--daily', '--config', str(daily_config)]), contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            assert sweep.main() == 0
        assert (root / 'merged').exists() and (root / 'unmerged').exists()
        with patch.object(sys, 'argv', ['worktree-sweep.py', '--daily', '--apply', '--config', str(daily_config)]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            assert sweep.main() == 0
        assert not (root / 'merged').exists() and (root / 'unmerged').exists()
        assert '每日檢查' in next((repo / 'docs/records/worktree-sweep').glob('sweep-*.md')).read_text()
        assert git(repo, 'branch', '--list', 'merged') == 'merged'
        assert not list((repo / '.cache/worktree-trash').glob('*-merged'))
        with patch.object(sweep, 'fetch_upstream', side_effect=RuntimeError('git fetch origin 失敗；The requested URL returned error: 403')), contextlib.redirect_stderr(io.StringIO()):
            denied, denied_errors = sweep.collect(config)
        assert denied_errors and next(r for r in denied if r['worktree'] == str(root / 'unmerged'))['reason'] == 'fetch 認證失敗'
        assert all(r['fetch_ok'] is False for r in denied)
        def measurement_failure(row, name, timeout):
            return row | {'repo': name, 'class': '待看', 'reason': '量測失敗', 'size_kib': None}
        with patch.object(sweep, 'fetch_upstream', side_effect=RuntimeError('fetch 403')), patch.object(sweep, 'measured', side_effect=measurement_failure), patch.object(sweep, 'apply') as apply_fn, patch.object(sys, 'argv', ['worktree-sweep.py', '--daily', '--apply', '--config', str(daily_config)]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            assert sweep.main() == 1
            apply_fn.assert_not_called()
        git(repo, 'remote', 'set-url', 'origin', str(root / 'missing.git'))
        diagnostics = io.StringIO()
        with contextlib.redirect_stderr(diagnostics):
            collected, errors = sweep.collect(config)
        assert errors and all(r['class'] != '可清' for r in collected)
        assert 'git fetch origin 失敗 rc=128' in errors[0] and 'git fetch origin 失敗 rc=128' in diagnostics.getvalue()
        assert 'missing.git' not in diagnostics.getvalue()
# 本機主線在預覽後倒退時，移動前必須重新判斷。
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / 'repo'
    repo.mkdir()
    git(repo, 'init', '-b', 'master')
    git(repo, 'config', 'user.name', 'Test')
    git(repo, 'config', 'user.email', 'test@example.invalid')
    (repo / 'file').write_text('base')
    git(repo, 'add', 'file'); git(repo, 'commit', '-m', 'base')
    base = git(repo, 'rev-parse', 'master')
    candidate = root / 'candidate'
    git(repo, 'worktree', 'add', '-b', 'candidate', str(candidate))
    (candidate / 'file').write_text('merged')
    git(candidate, 'commit', '-am', 'change')
    git(repo, 'merge', '--ff-only', 'candidate')
    index = Path(git(candidate, 'rev-parse', '--git-path', 'index'))
    os.utime(index, (time.time() - 90000, time.time() - 90000))
    issues = [({'id': 'closed', 'status': 'closed'}, str(candidate))]
    with patch.object(sweep, 'load_issues', return_value=issues), patch.object(sweep, 'pane_dirs', return_value=[]), patch.object(sweep, 'fetch_upstream', side_effect=AssertionError('local mainline must never fetch')):
        local_head = sweep.resolve_mainline(repo, {'mainline': 'local:master'})
        main, rows = sweep.scan(repo, issues, [], local_head, 75, 'local:master')
        assert rows[0]['class'] == '可清' and rows[0]['status_timeout'] == 75
        git(repo, 'update-ref', 'refs/heads/master', base)
        with contextlib.redirect_stdout(io.StringIO()):
            sweep.apply(repo, main, rows)
        assert candidate.is_dir()

# App token 僅傳給 fetch 子程序，不得放入命令參數或診斷。
secret = 'TEST_TOKEN_SHOULD_NEVER_APPEAR_IN_ARGUMENTS'
calls = []
def fake_run(args, cwd, timeout=20, env=None):
    calls.append((args, env))
    if args[:4] == ['git', 'remote', 'get-url', 'origin']:
        return b'https://fixture:FAKE_URL_PASSWORD@github.com/EXAMPLEORG/example.git\n'
    if 'symbolic-ref' in args:
        return b'refs/remotes/origin/master\n'
    if 'rev-parse' in args:
        return b'0123456789012345678901234567890123456789\n'
    return b''
with patch.object(sweep, 'run', side_effect=fake_run), patch.object(sweep, 'app_token', return_value=secret):
    sweep.fetch_upstream(Path('/tmp'), {'type': 'acme-ops', 'organization': 'EXAMPLEORG'})
assert all(secret not in str(args) and 'FAKE_URL_PASSWORD' not in str(args) for args, _ in calls)
fetch = next((args, env) for args, env in calls if 'fetch' in args)
assert fetch[1]['ACME_WORKTREE_TOKEN'] == secret
assert 'https://github.com/EXAMPLEORG/example.git' in fetch[0]
assert '+refs/heads/master:refs/remotes/origin/master' in fetch[0]
assert any('credential.helper=' == arg for arg in fetch[0])
with patch.object(sweep.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'fake.token-with.punctuation_12345', b'')):
    assert sweep.app_token('EXAMPLEORG') == 'fake.token-with.punctuation_12345'
with patch.object(sweep.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'fake-secret-\xff-value', b'')):
    try:
        sweep.app_token('EXAMPLEORG')
    except RuntimeError as exc:
        assert 'fake-secret' not in str(exc)
    else:
        raise AssertionError('invalid token must fail safely')
with patch.object(sweep, 'run', return_value=b'https://github.com/Other/repo.git'), patch.object(sweep, 'app_token') as token_fn:
    try:
        sweep.fetch_upstream(Path('/tmp'), {'type': 'acme-ops', 'organization': 'EXAMPLEORG'})
    except ValueError:
        pass
    else:
        raise AssertionError('App token must not go to another organization')
    token_fn.assert_not_called()
with tempfile.TemporaryDirectory() as home_dir:
    env = {**os.environ, 'HOME': home_dir, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
    env['ACME_WORKTREE_TOKEN'] = 'fixture.token-1234567890'
    for helper in (sweep.STORE_HELPER, sweep.APP_HELPER):
        args = ['git', '-c', 'credential.helper=', '-c', 'credential.helper=' + helper, 'credential', 'approve']
        subprocess.run(args, input=b'protocol=https\nhost=example.invalid\nusername=fixture\npassword=fake\n\n', env=env, check=True)
        assert not (Path(home_dir) / '.git-credentials').exists()
# App token 不可提供給不同主機或組織，即使 Git 收到轉址。
with tempfile.TemporaryDirectory() as home_dir:
    env = {**os.environ, 'HOME': home_dir, 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0', 'ACME_WORKTREE_TOKEN': 'fake.fixture.token-123456789'}
    args = ['git', '-c', 'credential.helper=', '-c', 'credential.helper=' + sweep.APP_HELPER, '-c', 'credential.useHttpPath=true', 'credential', 'fill']
    for host, path, should_succeed in [('github.com', 'EXAMPLEORG/repo.git', True), ('example.invalid', 'EXAMPLEORG/repo.git', False), ('github.com', 'OTHER/repo.git', False)]:
        result = subprocess.run(args, input=f'protocol=https\nhost={host}\npath={path}\n\n'.encode(), env=env, capture_output=True)
        assert (result.returncode == 0) == should_succeed
        if not should_succeed:
            assert b'password=' not in result.stdout
print('multi repo selftest: PASS')
