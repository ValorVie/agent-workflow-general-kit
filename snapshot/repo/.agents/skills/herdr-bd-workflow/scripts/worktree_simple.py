"""工作樹簡化清理的判定與套用。只供 worktree-sweep.py 呼叫。"""
import datetime as dt
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
import uuid

PREFIX = 'refs/heads/archive/worktree/'
ENV = {**os.environ, 'GIT_OPTIONAL_LOCKS': '0', 'GIT_TERMINAL_PROMPT': '0'}


class PushDenied(Exception):
    pass


def git(path, *args, env=None, timeout=90):
    return subprocess.run(['git', *args], cwd=path, env=env or ENV, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout).stdout


def process_dirs():
    if Path('/proc/1/comm').read_text().strip() != 'systemd':
        raise RuntimeError('無法確認主機程序命名空間')
    # ponytail: only the invoking execuser user's processes and Herdr panes are in scope;
    # other users' processes are not checked, per Lead decision r1.
    result = subprocess.run(['pgrep', '-u', str(os.getuid())], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=20)
    if result.returncode not in (0, 1):
        raise RuntimeError('無法列出程序')
    paths = []
    for pid in result.stdout.splitlines():
        if not pid.isdigit():
            raise RuntimeError('程序清單格式錯誤')
        try:
            paths.append(Path(os.readlink('/proc/' + pid.decode('ascii') + '/cwd')).resolve())
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return paths


def busy(path, panes):
    path = path.resolve()
    return any(p == path or path in p.parents for p in [*panes, *process_dirs()])


def files(path):
    status = git(path, 'status', '--porcelain=v1', '-z', '--untracked-files=all')
    # Porcelain rename entries contain a second NUL-terminated path.
    entries = status.split(b'\0')
    changed, i = [], 0
    while i < len(entries) and entries[i]:
        entry = entries[i]
        if len(entry) < 4:
            raise ValueError('git status 格式不完整')
        changed.append(os.fsdecode(entry[3:]))
        if b'R' in entry[:2] or b'C' in entry[:2]:
            i += 1
            if i >= len(entries) or not entries[i]:
                raise ValueError('git status 更名紀錄不完整')
            changed.append(os.fsdecode(entries[i]))
        i += 1
    untracked = git(path, 'ls-files', '--others', '--exclude-standard', '-z').split(b'\0')
    ignored = git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z').split(b'\0')
    risky = re.compile(r'(^|/)(?:\.env(?:\..*)?|[^/]+\.env|[^/]+\.(?:pem|key))$', re.I)
    if any(risky.search(os.fsdecode(name)) for name in untracked + ignored if name):
        raise ValueError('未追蹤或忽略檔含環境設定或金鑰檔名')
    if len(changed) > 500:
        raise ValueError('變更檔案超過 500 個')
    return changed


def classify(row, panes, upstream, now=None):
    path = Path(row['worktree'])
    result = dict(row, issues=[])
    def keep(reason):
        return result | {'class': '保留', 'reason': reason}
    try:
        if '.cache/baselines' in str(path) or 'locked' in row or 'prunable' in row or not path.is_dir():
            return keep('baseline、鎖定或工作樹不可讀')
        if busy(path, panes):
            return keep('pane 或程序工作目錄在內')
        if not upstream:
            return keep('無法確認主線')
        merged = subprocess.run(['git', 'merge-base', '--is-ancestor', row['HEAD'], upstream],
                                cwd=path, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode
        if merged not in (0, 1):
            return keep('無法判斷合併狀態')
        index = Path(os.fsdecode(git(path, 'rev-parse', '--path-format=absolute', '--git-path', 'index')).strip())
        now = now or time.time()
        flags = git(path, 'ls-files', '-v', '-z').split(b'\0')
        if any(entry and entry[:1].islower() for entry in flags):
            return keep('index 含 assume-unchanged')
        # Sparse checkout normally skips absent paths. A present skipped path may
        # hide modified data, whether the flag was manual or left by sparse checkout.
        for entry in flags:
            if entry.startswith(b'S '):
                skipped = path / os.fsdecode(entry[2:])
                if skipped.exists() or skipped.is_symlink():
                    return keep('index 含有實體檔案的 skip-worktree')
        changed = files(path)
        age = 86400 if merged == 0 else 7 * 86400
        if now - index.stat().st_mtime <= age:
            return keep('index 最近有變動')
        if merged and now - int(git(path, 'show', '-s', '--format=%ct', row['HEAD']).strip()) <= age:
            return keep('最後提交未超過 7 天')
        # ponytail: plumbing diff-files does not refresh the index; porcelain diff rewrites it and makes execute() see "index 最近有變動".
        unstaged = set(git(path, 'diff-files', '--no-renames', '--name-only', '-z').split(b'\0')) - {b''}
        for name in changed:
            try:
                if now - (path / name).lstat().st_mtime <= 86400:
                    return keep('未提交檔最近 24 小時有變動')
            except FileNotFoundError:
                if os.fsencode(name) in unstaged:
                    return keep('未暫存的刪除無法確認最後異動時間')
                # Staged deletions and rename sources use the already checked index age.
                continue
        if changed:
            read_entries(path)
        return result | {'class': '可清', 'reason': '已合併' if not merged else '未合併，須先推送讀回',
                         'merged': not merged, 'dirty': bool(changed)}
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return keep('檢查失敗：' + (str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__))


# Same detection rules as tools/evidence/redact_creds.py.
NAME = r'[A-Za-z0-9_\-]*(?:token|secret|password|passwd|api_?key|apikey|sessid|session_id|signature)[A-Za-z0-9_\-]*'
PAT = re.compile(r'(?i)(' + NAME + r'(?:=(?=[^&\s"\t])|%(?:25)*3d))((?<==)[^&\s"\t#]+|(?<!=)(?:(?!%(?:25)*2[36])[^&\s"#\t])+)')
BAD = re.compile(r"(?i)'|%(?:25)*2[27]|%(?:25)*20|\bsleep|select|union|/\*|\.\./|<")
OPAQUE = re.compile(r'^[A-Za-z0-9%._:~@$\-+/=()!*]{12,}$')


def credential_hit(data):
    text = data.decode('utf-8', 'surrogateescape')
    return any(OPAQUE.match(m.group(2)) and not BAD.search(m.group(2)) for m in PAT.finditer(text))


def read_entries(path):
    """Read and scan every changed file without writing Git objects."""
    changed = files(path)
    staged = set(git(path, 'diff', '--cached', '--name-only', '-z').split(b'\0')) - {b''}
    if git(path, 'ls-files', '--unmerged', '-z'):
        raise RuntimeError('index 有尚未解決的衝突')
    staged_data = []
    for raw_name in staged:
        name = os.fsdecode(raw_name)
        exists = subprocess.run(['git', 'cat-file', '-e', ':' + name], cwd=path, env=ENV,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        if exists.returncode == 0:
            size = int(git(path, 'cat-file', '-s', ':' + name).strip())
            if size > 256 * 1024 * 1024 or sum(map(len, staged_data)) + size > 256 * 1024 * 1024:
                raise RuntimeError('待掃描內容超過 256 MiB')
            data = git(path, 'show', ':' + name)
            if credential_hit(data):
                raise RuntimeError('暫存內容命中帳密規則')
            staged_data.append(data)
        elif exists.returncode != 128:
            raise RuntimeError('無法讀取暫存內容')
    entries = []
    total = sum(map(len, staged_data))
    if total > 256 * 1024 * 1024:
        raise RuntimeError('待掃描內容超過 256 MiB')
    for name in dict.fromkeys(changed):
        item = path / name
        try:
            st = item.lstat()
        except FileNotFoundError:
            entries.append((name, None, None))
            continue
        if stat.S_ISLNK(st.st_mode):
            data, mode = os.fsencode(os.readlink(item)), '120000'
        elif stat.S_ISREG(st.st_mode):
            if st.st_size + total > 256 * 1024 * 1024:
                raise RuntimeError('待掃描內容超過 256 MiB')
            with item.open('rb') as handle:
                data = handle.read(256 * 1024 * 1024 + 1)
                after = os.fstat(handle.fileno())
            if (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
                raise RuntimeError('掃描期間檔案變動')
            mode = '100755' if st.st_mode & 0o111 else '100644'
        else:
            raise RuntimeError('不支援的檔案類型')
        total += len(data)
        # ponytail: in-memory scan is bounded; split oversized backups manually.
        if total > 256 * 1024 * 1024:
            raise RuntimeError('待掃描內容超過 256 MiB')
        if credential_hit(data):
            raise RuntimeError('待備份內容命中帳密規則')
        entries.append((name, mode, data))
    return entries, bool(staged)


def snapshot(path):
    entries, staged = read_entries(path)
    stage_tree = git(path, 'write-tree').strip().decode('ascii') if staged else None
    with tempfile.TemporaryDirectory(prefix='worktree-index-') as tmp:
        env = {**ENV, 'GIT_INDEX_FILE': str(Path(tmp) / 'index')}
        git(path, 'read-tree', 'HEAD', env=env)
        for name, mode, data in entries:
            if mode is None:
                git(path, 'update-index', '--force-remove', '--', name, env=env)
            else:
                obj = subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=path, env=env,
                                     input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     timeout=90, check=True).stdout.strip().decode('ascii')
                git(path, 'update-index', '--add', '--cacheinfo', mode, obj, name, env=env)
        return git(path, 'write-tree', env=env).strip().decode('ascii'), stage_tree


def remote(path, arch, settings=None):
    env = ENV.copy()
    if arch or settings is not None:
        key = os.environ.get(settings.get('key_env', ''))
        known = os.environ.get(settings.get('known_hosts_env', ''))
        if not key or not known or not Path(key).is_file() or not Path(known).is_file():
            raise ValueError('未設定專用推送金鑰或主機驗證檔')
        import shlex
        env['GIT_SSH_COMMAND'] = 'ssh -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -i ' + shlex.quote(key) + ' -o UserKnownHostsFile=' + shlex.quote(known)
        target = settings.get('target')
        if not target:
            raise ValueError('未設定推送目標')
        return target, env
    git(path, 'remote', 'get-url', 'origin')
    return 'origin', env


def execute(repo, row, pane_fn, upstream, arch=False, guard=lambda: True, push_settings=None):
    path = Path(row['worktree'])
    fresh = classify(row, pane_fn(), upstream)
    if fresh['class'] != '可清' or fresh['HEAD'] != row['HEAD']:
        raise RuntimeError('清理前狀態已變動：' + fresh['reason'])
    branch = PREFIX + path.name
    git(path, 'check-ref-format', branch)
    head = row['HEAD']
    tree = None
    original_ref = 'refs/heads/' + row['branch'] if row.get('branch') else ''
    original_remote = None
    if not arch and not fresh['dirty'] and not fresh['merged'] and original_ref.startswith('refs/heads/'):
        actual_ref = subprocess.run(['git', 'symbolic-ref', '-q', 'HEAD'], cwd=path, env=ENV,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
        if actual_ref.returncode == 0 and actual_ref.stdout.strip().decode('utf-8') == original_ref:
            expected = (head + '\t' + original_ref).encode()
            try:
                try:
                    target, env = remote(path, False, push_settings) if push_settings else remote(path, False)
                except ValueError:
                    target, env = remote(path, False)
                if git(path, 'ls-remote', '--refs', target, original_ref, env=env, timeout=90).strip() == expected:
                    original_remote = (target, env, original_ref, expected)
            except (OSError, subprocess.SubprocessError):
                if push_settings is None:
                    raise
    if not arch and not original_remote and (fresh['dirty'] or not fresh['merged']) and push_settings is not None and not push_settings.get('enabled', False):
        raise PushDenied()
    if fresh['dirty']:
        tree, stage_tree = snapshot(path)
        existing = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', branch], cwd=path, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if existing.returncode == 0:
            saved = existing.stdout.strip().decode('ascii')
            saved_tree = git(path, 'show', '-s', '--format=%T', saved).strip().decode('ascii')
            saved_parent = git(path, 'show', '-s', '--format=%P', saved).strip().decode('ascii')
            expected_parent = head
            if stage_tree and stage_tree != tree:
                parent_tree = git(path, 'show', '-s', '--format=%T', saved_parent).strip().decode('ascii')
                parent_parent = git(path, 'show', '-s', '--format=%P', saved_parent).strip().decode('ascii')
                if parent_tree != stage_tree or parent_parent != head:
                    raise RuntimeError('備份分支已存在且內容不同')
                expected_parent = saved_parent
            if saved_tree != tree or saved_parent != expected_parent:
                raise RuntimeError('備份分支已存在且內容不同')
            head = saved
        elif existing.returncode == 1:
            if stage_tree and stage_tree != tree:
                head = git(path, 'commit-tree', stage_tree, '-p', head, '-m', '備份暫存變更').strip().decode('ascii')
            head = git(path, 'commit-tree', tree, '-p', head, '-m', '備份工作樹未提交變更').strip().decode('ascii')
            git(path, 'update-ref', branch, head, '0' * len(head))
        else:
            raise RuntimeError('無法查詢備份分支')
    elif not fresh['merged'] and not original_remote:
        existing = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', branch], cwd=path, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if existing.returncode == 0 and existing.stdout.strip().decode('ascii') != head:
            saved = existing.stdout.strip().decode('ascii')
            ancestor = subprocess.run(['git', 'merge-base', '--is-ancestor', head, saved], cwd=path, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            if ancestor.returncode != 0:
                raise RuntimeError('備份分支已存在且內容不同')
        if existing.returncode == 1:
            git(path, 'update-ref', branch, head, '0' * len(head))
        elif existing.returncode != 0:
            raise RuntimeError('無法查詢備份分支')
    # Dirty trees are backed up remotely even if their original HEAD was merged.
    if (fresh['dirty'] or not fresh['merged']) and not original_remote:
        try:
            target, env = remote(path, arch, push_settings)
            before_tags = git(path, 'ls-remote', '--tags', target, env=env, timeout=90)
            remote_head = git(path, 'ls-remote', '--refs', target, branch, env=env, timeout=90).split()
        except (OSError, ValueError, subprocess.SubprocessError):
            if not arch and push_settings is not None:
                raise PushDenied() from None
            raise
        backed_up = False
        if remote_head:
            if len(remote_head) != 2 or remote_head[1].decode('ascii') != branch:
                raise RuntimeError('遠端分支讀回格式錯誤')
            remote_oid = remote_head[0].decode('ascii')
            if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', remote_oid):
                raise RuntimeError('遠端分支識別不合法')
            if remote_oid != head:
                # An explicit temporary ref and empty refmap avoid all remote.*.fetch mappings.
                temporary_ref = 'refs/worktree-sweep/tmp/' + uuid.uuid4().hex
                try:
                    git(path, '-c', 'fetch.writeCommitGraph=false', 'fetch', '--no-tags',
                        '--no-write-fetch-head', '--refmap=', target, f'{branch}:{temporary_ref}', env=env, timeout=180)
                    fetched = git(path, 'rev-parse', '--verify', temporary_ref + '^{commit}').strip().decode('ascii')
                    if fetched != remote_oid:
                        raise RuntimeError('遠端封存分支在讀回期間變動')
                except (OSError, subprocess.SubprocessError):
                    if not arch and push_settings is not None:
                        raise PushDenied() from None
                    raise
                finally:
                    git(path, 'update-ref', '-d', temporary_ref)
            contains = subprocess.run(['git', 'merge-base', '--is-ancestor', head, remote_oid], cwd=path, env=ENV,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            if contains.returncode not in (0, 1):
                raise RuntimeError('無法確認遠端是否包含本機提交')
            backed_up = contains.returncode == 0
        if not backed_up:
            try:
                git(path, '-c', 'push.followTags=false', '-c', 'push.recurseSubmodules=no', '-c', 'remote.origin.mirror=false', 'push',
                    '--no-follow-tags', '--no-mirror', '--no-recurse-submodules', target,
                    f'{head}:{branch}', env=env, timeout=180)
            except (OSError, subprocess.SubprocessError) as exc:
                message = (getattr(exc, 'stderr', None) or b'').lower()
                if not arch and (push_settings is not None or b'write access to repository not granted' in message or b'permission denied' in message or b'error: 403' in message or b'http 403' in message or b'returned error: 403' in message):
                    raise PushDenied() from None
                raise
            try:
                remote_head = git(path, 'ls-remote', '--refs', target, branch, env=env, timeout=90).split()
            except (OSError, subprocess.SubprocessError):
                if not arch and push_settings is not None:
                    raise PushDenied() from None
                raise
            if len(remote_head) != 2 or remote_head[0].decode('ascii') != head or remote_head[1].decode('ascii') != branch:
                raise RuntimeError('遠端讀回不一致')
            if git(path, 'ls-remote', '--tags', target, env=env, timeout=90) != before_tags:
                raise RuntimeError('遠端 tag 在推送期間變動，停止清理')
    if not guard() or busy(path, pane_fn()):
        raise RuntimeError('刪除前主線變動或發現 pane 或程序在內')
    current = git(path, 'rev-parse', 'HEAD').strip().decode('ascii')
    if current != row['HEAD'] or (tree is not None and snapshot(path) != (tree, stage_tree)) or (tree is None and files(path)):
        raise RuntimeError('刪除前工作樹內容已變動')
    if not guard() or busy(path, pane_fn()):
        raise RuntimeError('刪除前主線變動或發現 pane 或程序在內')
    if original_remote:
        target, env, original_ref, expected = original_remote
        if git(path, 'ls-remote', '--refs', target, original_ref, env=env, timeout=90).strip() != expected:
            raise RuntimeError('刪除前遠端分支已變動')
    git(repo, 'worktree', 'remove', '--force', '--', str(path), timeout=180)
    return head
