#!/usr/bin/env python3
"""工作樹清理預覽；需 Git、Herdr、Beads 與 Python 3.14。

在 acme-manager 由 execuser 執行；預設預覽，--apply 才清理；--daily 另需 --apply。
已合併且閒置 24 小時可刪，未合併且閒置 7 天先推 archive 分支並讀回。
未提交內容先依既有遮罩規則檢查；推送或檢查失敗則保留。舊隔離區到期仍處理。
回復以保留的原分支或 archive 分支重建；被忽略的檔案不備份。
"""
import argparse
import importlib.util
import concurrent.futures
import contextlib
import ctypes
import errno
import glob
import time
import uuid
from urllib.parse import urlsplit
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import stat
import shutil
import subprocess
import sys

_spec = importlib.util.spec_from_file_location("worktree_simple", Path(__file__).with_name("worktree_simple.py"))
simple = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(simple)

ALLOWED = {"__pycache__", ".pytest_cache", ".venv", ".mypy_cache", ".ruff_cache", ".codeindex"}
ENV = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}


def run(args, cwd, timeout=20, env=None):
    return subprocess.run(args, cwd=cwd, env=ENV if env is None else env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, timeout=timeout).stdout


def worktrees(repo):
    data = run(["git", "worktree", "list", "--porcelain", "-z"], repo)
    result = []
    for block in data.split(b"\0\0"):
        fields = block.strip(b"\0").split(b"\0")
        if not fields or not fields[0]:
            continue
        row = {}
        for field in fields:
            key, _, value = os.fsdecode(field).partition(" ")
            row[key] = value
        row["branch"] = row.get("branch", "").removeprefix("refs/heads/")
        result.append(row)
    if result:
        common = Path(os.fsdecode(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], repo)).strip()).resolve()
        if Path(result[0]["worktree"]).resolve() == common:
            root = os.fsdecode(run(["git", "-C", str(common), "rev-parse", "--show-toplevel"], repo)).strip()
            result[0]["worktree"] = str(Path(root).resolve())
    return result


def load_issues(repo):
    raw = run(["bd", "--readonly", "export"], repo)
    issues = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not issues or any(not isinstance(i, dict) or not i.get("id") or not i.get("status") for i in issues):
        raise ValueError("Beads 匯出為空或格式不完整")
    return [(i, json.dumps(i, ensure_ascii=False)) for i in issues]


def pane_dirs(repo):
    paths = []
    for kind, key in (("pane", "panes"), ("agent", "agents")):
        obj = json.loads(run(["herdr", kind, "list"], repo))
        rows = obj["result"][key]
        if not isinstance(rows, list):
            raise ValueError("Herdr 清單格式錯誤")
        for row in rows:
            if not row.get("cwd") and not row.get("foreground_cwd"):
                raise ValueError("Herdr pane 缺少工作目錄")
            for name in ("cwd", "foreground_cwd"):
                if row.get(name):
                    if not Path(row[name]).is_absolute():
                        raise ValueError("Herdr 工作目錄不是絕對路徑")
                    paths.append(Path(row[name]).resolve())
    return paths


def classify(row, issues, panes, now, upstream=None, status_timeout=60):
    result = simple.classify(row, panes, upstream, now)
    path = row['worktree']
    result['issues'] = [(issue['id'], issue['status']) for issue, text in issues if path in text]
    return result


def safe_git_stderr(raw):
    # Only fixed diagnostics leave the process; arbitrary stderr can contain credentials.
    text = os.fsdecode(raw or b"")
    known = (
        "Write access to repository not granted",
        "The requested URL returned error: 403",
        "The requested URL returned error: 401",
        "Authentication failed",
        "Repository not found",
        "Permission denied (publickey)",
        "Bad owner or permissions",
        "Could not resolve hostname",
        "Could not resolve host",
        "Could not resolve proxy",
        "Could not read from remote repository",
        "Host key verification failed",
        "Connection timed out",
        "Connection refused",
        "cannot lock ref",
    )
    matched = [item for item in known if item.lower() in text.lower()]
    return "; ".join(matched) if matched else "未辨識錯誤，詳細內容已隱藏"


STORE_HELPER = '!f() { if test "$1" = get; then git credential-store get; fi; }; f'
APP_HELPER = '!f() { if test "$1" != get; then return 0; fi; protocol= host= path=; while IFS= read -r line && test -n "$line"; do case "$line" in protocol=*) protocol=${line#protocol=} ;; host=*) host=${line#host=} ;; path=*) path=${line#path=} ;; esac; done; if test "$protocol" = https && test "$host" = github.com; then case "$path" in [Ee][Xx][Aa][Mm][Pp][Ll][Ee][Oo][Rr][Gg]/*) printf \'username=x-access-token\\npassword=%s\\n\' "$ACME_WORKTREE_TOKEN" ;; esac; fi; }; f'


def app_token(organization):
    if organization != "EXAMPLEORG":
        raise ValueError("不支援的 GitHub App 組織")
    helper = Path(__file__).resolve().parents[4] / "tools/github-app/acme-ops-token.sh"
    try:
        result = subprocess.run([str(helper), organization], env=ENV, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=90, check=True)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError("GitHub App token 取得失敗") from None
    try:
        token = result.stdout.strip().decode("ascii")
    except UnicodeDecodeError:
        raise RuntimeError("GitHub App token 格式錯誤") from None
    if not re.fullmatch(r"[!-~]{20,4096}", token):
        raise RuntimeError("GitHub App token 格式錯誤")
    return token


def fetch_upstream(repo, auth=None):
    auth = auth or {"type": "store"}
    method = auth.get("type")
    ref = os.fsdecode(run(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], repo)).strip()
    if ref not in {"refs/remotes/origin/master", "refs/remotes/origin/main"}:
        raise ValueError("origin/HEAD 不是 master 或 main")
    args = ["git", "-c", "credential.helper="]
    fetch_env = ENV.copy()
    target = "origin"
    if method in {"acme-ops", "store"}:
        remote = os.fsdecode(run(["git", "remote", "get-url", "origin"], repo)).strip()
        try:
            url = urlsplit(remote)
            host = url.hostname
            port = url.port
        except ValueError:
            raise ValueError("Git remote 網址格式不合法") from None
        if method == "acme-ops":
            organization = auth.get("organization")
            if url.scheme != "https" or host != "github.com" or port not in (None, 443) or not url.path.lstrip("/").lower().startswith("exampleorg/") or organization != "EXAMPLEORG" or url.query or url.fragment:
                raise ValueError("GitHub App 僅可用於 EXAMPLEORG 的 GitHub HTTPS repo")
            fetch_env["ACME_WORKTREE_TOKEN"] = app_token(organization)
            args += ["-c", "credential.useHttpPath=true", "-c", "credential.helper=" + APP_HELPER]
        else:
            args += ["-c", "credential.helper=" + STORE_HELPER]
            username = auth.get("username")
            if username:
                if not re.fullmatch(r"[A-Za-z0-9_-]+", username):
                    raise ValueError("Git 認證帳號格式不合法")
                args += ["-c", "credential.username=" + username]
        if url.scheme == "https" and (method == "acme-ops" or url.username is not None or url.password is not None):
            if not host or url.query or url.fragment or port not in (None, 443):
                raise ValueError("Git HTTPS remote 網址格式不合法")
            target = url._replace(netloc=host).geturl()
    elif method != "ssh":
        raise ValueError("未設定此 repo 的 fetch 認證")
    args += ["fetch", "--no-tags", target]
    if target != "origin":
        branch = ref.removeprefix("refs/remotes/origin/")
        args.append(f"+refs/heads/{branch}:{ref}")
    try:
        run(args, repo, timeout=180, env=fetch_env)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"git fetch origin 失敗 rc={exc.returncode}；stderr：{safe_git_stderr(exc.stderr)}") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError("git fetch origin 超過 180 秒") from None
    return os.fsdecode(run(["git", "rev-parse", "--verify", ref + "^{commit}"], repo)).strip()


def resolve_mainline(repo, settings):
    mainline = settings.get("mainline", "remote")
    if mainline == "remote":
        return fetch_upstream(repo, settings)
    if mainline not in {"local:master", "local:main"}:
        raise ValueError("主線設定不合法")
    ref = "refs/heads/" + mainline.removeprefix("local:")
    return os.fsdecode(run(["git", "rev-parse", "--verify", ref + "^{commit}"], repo)).strip()


def current_mainline(repo, mainline):
    if mainline == "remote":
        ref = os.fsdecode(run(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], repo)).strip()
        if ref not in {"refs/remotes/origin/master", "refs/remotes/origin/main"}:
            raise ValueError("遠端主線指向不合法")
    elif mainline in {"local:master", "local:main"}:
        ref = "refs/heads/" + mainline.removeprefix("local:")
    else:
        raise ValueError("主線設定不合法")
    head = os.fsdecode(run(["git", "rev-parse", "--verify", ref + "^{commit}"], repo)).strip()
    return ref, head


def configured_timeout(config, key, default):
    value = config.get(key, default)
    if type(value) is not int or not 1 <= value <= 3600:
        raise ValueError(key + " 必須是 1 至 3600 秒的整數")
    return value


def scan(repo, issues=None, panes=None, upstream=None, status_timeout=60, mainline="remote"):
    trees = worktrees(repo)
    if not trees:
        raise ValueError("沒有工作樹")
    issues = load_issues(repo) if issues is None else issues
    panes = pane_dirs(repo) if panes is None else panes
    upstream = fetch_upstream(repo) if upstream is None else upstream
    ref, observed = current_mainline(repo, mainline)
    if observed != upstream:
        raise RuntimeError("掃描前主線已變動")
    now = dt.datetime.now().timestamp()
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(trees) - 1))) as pool:
        rows = list(pool.map(lambda row: classify(row, issues, panes, now, upstream, status_timeout), trees[1:]))
    for row in rows:
        row["upstream"] = upstream
        row["mainline_ref"] = ref
        row["status_timeout"] = status_timeout
        row["mainline"] = mainline
    return trees[0]["worktree"], rows


def summary(rows, digest=False, log_root=None):
    clear = [r for r in rows if r['class'] == '可清']
    if digest:
        lines = ['## 工作樹清理', '', f'- 預覽可清 {len(clear)} 件。']
        if log_root:
            log = Path(log_root) / 'docs/records/worktree-sweep' / ('sweep-' + dt.date.today().strftime('%Y%m%d') + '.md')
            if log.is_file():
                text = log.read_text(encoding='utf-8')
                deleted = re.findall(r'^- 已刪 `[^`]+`；備份 HEAD `[^`]+`；(\d+|None) KiB。$', text, re.M)
                lines.append(f"- 今日已刪 {len(deleted)} 個，容量 {sum(int(x) for x in deleted if x != 'None')} KiB；未知容量不計。")
                lead = [line for line in text.splitlines() if line.startswith(('- 保留', '- 待看'))]
                lines.extend(lead or ['- 沒有列出需主控處理的項目。'])
            else:
                lines.append('- 今日清理紀錄不存在，刪除數與需主控處理項目未知。')
        return '\n'.join(lines) + '\n'
    return '\n'.join(f"{r['class']}\t{r['worktree']}\t{r.get('branch') or '(detached)'}\t{r['HEAD']}\t{r['issues']}\t{r['reason']}" for r in rows) + '\n'


def mainline_descends_from(repo, previous, current):
    """Fail closed unless the scanned commit remains an ancestor."""
    if not previous or not current:
        return False
    result = subprocess.run(['git', 'merge-base', '--is-ancestor', previous, current], cwd=repo,
                            env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    return result.returncode == 0


def mainline_unchanged_or_ahead(repo, mainline, expected_ref, previous):
    ref, current = current_mainline(repo, mainline)
    return ref == expected_ref and mainline_descends_from(repo, previous, current)


def apply(repo, main, candidates, issues_repo=None, log_root=None, push_settings=None):
    """Apply only explicitly selected candidates; preserve old quarantine expiry."""
    issues_repo = issues_repo or repo
    log_root = log_root or main
    legacy_failed = False
    failed = False
    trash = Path(main) / ".cache/worktree-trash"
    if trash.is_symlink() or not trash.parent.resolve().is_relative_to(Path(main).resolve()):
        raise ValueError("隔離區位置不安全")
    trash.mkdir(parents=True, exist_ok=True)
    with (trash / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("另一個工作樹清理正在執行") from None
        # No new entries are sent to quarantine; process legacy expiry only.
        try:
            apply_locked(repo, main, [], trash, 3, issues_repo, log_root)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            legacy_failed = True
            legacy_log = Path(log_root) / "docs/records/worktree-sweep" / ("sweep-" + dt.date.today().strftime("%Y%m%d") + ".md")
            legacy_log.parent.mkdir(parents=True, exist_ok=True)
            warning = f"- 待看：舊隔離區檢查失敗（{type(exc).__name__}）；繼續檢查新工作樹。"
            print(warning, file=sys.stderr)
            with legacy_log.open("a", encoding="utf-8") as out:
                out.write(warning + "\n")
        log = Path(log_root) / "docs/records/worktree-sweep" / ("sweep-" + dt.date.today().strftime("%Y%m%d") + ".md")
        with log.open("a", encoding="utf-8") as out:
            for old in candidates:
                if old["class"] != "可清":
                    continue
                try:
                    raw = next((r for r in worktrees(repo)[1:] if r["worktree"] == old["worktree"]), None)
                    ref, upstream = current_mainline(repo, old.get("mainline", "remote"))
                    if not raw or raw.get("HEAD") != old["HEAD"] or ref != old.get("mainline_ref") or not mainline_descends_from(repo, old.get("upstream"), upstream):
                        raise RuntimeError("工作樹登記或主線已變動")
                    if has_nested_git(Path(raw['worktree'])):
                        raise RuntimeError('工作樹包含巢狀 Git')
                    head = simple.execute(repo, raw, lambda: pane_dirs(issues_repo), upstream,
                                          Path(main).resolve() == Path('/home/repo_owner_acct/acme-arch').resolve(),
                                          lambda: mainline_unchanged_or_ahead(repo, old.get('mainline', 'remote'), ref, old.get('upstream')),
                                          push_settings)
                    out.write(f"- 已刪 `{old['worktree']}`；備份 HEAD `{head}`；{old.get('size_kib')} KiB。\n")
                except simple.PushDenied:
                    out.write(f"- 保留 `{old['worktree']}`：備份推送未完成，等待推送設定或金鑰確認。\n")
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    failed = True
                    out.write(f"- 保留 `{old['worktree']}`：{type(exc).__name__}；{str(exc) if isinstance(exc, (ValueError, RuntimeError)) else '命令失敗'}。\n")
                out.flush()
    return legacy_failed or failed


def manifest_path(item):
    return item.parent / (item.name + ".manifest.json")


def pending_path(item):
    return item.parent / (item.name + ".manifest.pending")


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)



def git_common_dir(repo):
    return Path(os.fsdecode(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], repo)).strip()).resolve()


def gitdir_pointer(worktree):
    fd = os.open(Path(worktree) / ".git", os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 16384:
            raise ValueError("工作樹 Git 指標不是一般檔案")
        data = source.read(16385)
    lines = data.splitlines()
    if len(lines) != 1 or not lines[0].startswith(b"gitdir: ") or b"\0" in lines[0]:
        raise ValueError("工作樹 Git 指標格式不合法")
    target = Path(os.fsdecode(lines[0][len(b"gitdir: "):]))
    if not target.is_absolute():
        target = Path(worktree) / target
    return target.resolve()


def quarantine_owner(repo, worktree):
    common = git_common_dir(repo)
    actual_common = git_common_dir(worktree)
    gitdir = Path(os.fsdecode(run(["git", "rev-parse", "--absolute-git-dir"], worktree)).strip()).resolve()
    if common != actual_common or gitdir.parent != common / "worktrees" or gitdir_pointer(worktree) != gitdir:
        raise ValueError("工作樹 Git 指標與所屬 repo 不符")
    return Path(repo).resolve(), common, gitdir


def save_quarantine_manifest(item, original, head, expected_stat, owner_repo, common, gitdir):
    current = item.lstat()
    if not stat.S_ISDIR(current.st_mode) or (current.st_dev, current.st_ino) != (expected_stat.st_dev, expected_stat.st_ino):
        raise ValueError("隔離目錄身分與搬移前不符")
    if gitdir_pointer(item) != gitdir or gitdir.parent != common / "worktrees":
        raise ValueError("隔離項目 Git 指標與所屬 repo 不符")
    data = {"version": 2, "original": str(Path(original).absolute()),
            "quarantine": str(item.absolute()), "head": head, "time": item.name[:15],
            "device": current.st_dev, "inode": current.st_ino,
            "owner_repo": str(owner_repo), "git_common_dir": str(common), "git_dir": str(gitdir)}
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    pending_fd = os.open(pending_path(item), flags, 0o600)
    os.close(pending_fd)
    sync_directory(item.parent)
    fd = os.open(manifest_path(item), flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=True)
        out.flush()
        os.fsync(out.fileno())
    sync_directory(item.parent)
    pending_path(item).unlink()


def read_quarantine_manifest(item, original=None, record_file=None):
    original = item if original is None else original
    if not re.fullmatch(r"\d{8}-\d{6}-.+", original.name):
        return None
    try:
        if record_file is None and (pending_path(original).exists() or pending_path(original).is_symlink()):
            return None
        record_path = manifest_path(item) if record_file is None else record_file
        fd = os.open(record_path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "r", encoding="utf-8") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 16384:
                return None
            data = json.load(source)
        current = item.lstat()
        stamp = dt.datetime.strptime(original.name[:15], "%Y%m%d-%H%M%S")
        source = data.get("original")
        owner_repo, common, gitdir = (data.get(key) for key in ("owner_repo", "git_common_dir", "git_dir"))
        if (not all(isinstance(value, str) and Path(value).is_absolute() for value in (owner_repo, common, gitdir)) or
                Path(gitdir).resolve().parent != Path(common).resolve() / "worktrees" or
                gitdir_pointer(item) != Path(gitdir).resolve()):
            return None
        if (data.get("version") != 2 or not isinstance(source, str) or
                not Path(source).is_absolute() or data.get("quarantine") != str(original.absolute()) or
                data.get("time") != original.name[:15] or
                not isinstance(data.get("head"), str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", data["head"]) or
                not stat.S_ISDIR(current.st_mode) or
                data.get("device") != current.st_dev or data.get("inode") != current.st_ino or
                (record_file is None and (pending_path(original).exists() or pending_path(original).is_symlink()))):
            return None
        return stamp, owner_repo, common, gitdir, current.st_dev, current.st_ino, data["head"]
    except (OSError, ValueError, TypeError, AttributeError):
        return None



def report_unrecorded_trash(repo, out, main=None, include_recorded=False):
    main = Path(main) if main is not None else Path(worktrees(repo)[0]["worktree"])
    trash = main / ".cache/worktree-trash"
    if trash.is_symlink() or not trash.parent.resolve().is_relative_to(main.resolve()):
        out.write(f"- 保留 `{trash}`：隔離區位置無法確認。\n")
        return
    if not trash.exists():
        return
    if not trash.is_dir():
        out.write(f"- 保留 `{trash}`：隔離區不是目錄。\n")
        return
    report_deleting_residual(trash, out)
    for item in trash.iterdir():
        if item.name == ".deleting":
            continue
        if item.is_symlink():
            out.write(f"- 保留 `{item}`：無可核對隔離紀錄。\n")
        elif item.is_dir():
            if read_quarantine_manifest(item) is None:
                out.write(f"- 保留 `{item}`：無可核對隔離紀錄。\n")
            elif include_recorded:
                out.write(f"- 保留 `{item}`：所屬 repo 登記無法確認或主線檢查失敗。\n")


def has_nested_git(item):
    # 只掃隔離項目本身；看到巢狀 Git、跨檔案系統或逾時即保留。
    root = item.resolve()
    device = item.stat().st_dev
    deadline = time.monotonic() + 60
    pending = [item]
    while pending:
        if time.monotonic() > deadline:
            raise RuntimeError("隔離項目內容檢查逾時")
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                if time.monotonic() > deadline:
                    raise RuntimeError("隔離項目內容檢查逾時")
                if entry.name == ".git" and Path(entry.path).parent != root:
                    return True
                if entry.is_dir(follow_symlinks=False):
                    if entry.stat(follow_symlinks=False).st_dev != device:
                        return True
                    pending.append(Path(entry.path))
    return False


def quarantine_in_use(repo, item, issues_repo, record, check_nested=True):
    target = item.resolve()
    _, owner_repo, common, gitdir = record[:4]
    if git_common_dir(repo) != Path(common).resolve() or git_common_dir(Path(owner_repo)) != Path(common).resolve():
        raise RuntimeError("所屬 repo 無法核對")
    if gitdir_pointer(item) != Path(gitdir).resolve():
        raise RuntimeError("隔離項目的 Git 指標與紀錄不符")
    panes = pane_dirs(issues_repo)
    if any(p == target or target in p.parents for p in panes):
        return True
    registry = worktrees(Path(owner_repo))
    if not registry:
        raise RuntimeError("所屬 repo 工作樹登記為空")
    paths = []
    for row in registry:
        path_text = row.get("worktree")
        head = row.get("HEAD")
        if (not isinstance(path_text, str) or not Path(path_text).is_absolute() or
                ("bare" not in row and (not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head)))):
            raise RuntimeError("所屬 repo 工作樹登記不完整")
        paths.append(Path(path_text).resolve())
    if Path(owner_repo).resolve() not in paths:
        raise RuntimeError("所屬 repo 主工作樹不在登記清單")
    for path in paths:
        if path == target or target in path.parents:
            return True
    return has_nested_git(item) if check_nested else False



def open_deleting(trash):
    directory = trash / ".deleting"
    created = False
    try:
        os.mkdir(directory, 0o700)
        created = True
        sync_directory(trash)
    except FileExistsError:
        pass
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if created:
            # 父目錄可能繼承 setgid；只修正本次建立的私有目錄。
            os.fchmod(fd, 0o700)
        info = os.fstat(fd)
        path_info = directory.lstat()
        if (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700 or info.st_dev != trash.stat().st_dev or
                (info.st_dev, info.st_ino) != (path_info.st_dev, path_info.st_ino)):
            raise ValueError("待刪目錄的身分、權限或檔案系統不符")
        return directory, fd
    except BaseException:
        os.close(fd)
        raise


def rename_noreplace(source, destination):
    libc = ctypes.CDLL(None, use_errno=True)
    func = getattr(libc, "renameat2", None)
    if func is None:
        raise OSError(errno.ENOSYS, "無法安全恢復：缺少 renameat2")
    func.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    func.restype = ctypes.c_int
    if func(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def staged_origin(staged, trash):
    try:
        fd = os.open(manifest_path(staged), os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "r", encoding="utf-8") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 16384:
                return None
            data = json.load(source)
        value = data.get("quarantine")
        if not isinstance(value, str):
            return None
        path = Path(value)
        if not path.is_absolute() or path.parent != trash.absolute() or not re.fullmatch(r"\d{8}-\d{6}-.+", path.name):
            return None
        return path
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def report_deleting_residual(trash, out):
    directory = trash / ".deleting"
    if not directory.exists() and not directory.is_symlink():
        return
    try:
        directory, fd = open_deleting(trash)
        try:
            for item in directory.iterdir():
                out.write(f"- 保留待刪殘留 `{item}`：尚未完成核對。\n")
        finally:
            os.close(fd)
    except (OSError, ValueError):
        out.write(f"- 保留 `{directory}`：待刪目錄無法安全讀取。\n")


def restore_staged(staged, original, out):
    try:
        rename_noreplace(staged, original)
    except OSError:
        out.write(f"- 保留待刪項目 `{staged}`：原位置已佔用或無法安全搬回。\n")
        return False
    # 不覆蓋原紀錄；若它消失，只用排他連結恢復原紀錄。
    try:
        try:
            os.link(manifest_path(staged), manifest_path(original), follow_symlinks=False)
        except FileExistsError:
            pass
        old = manifest_path(original).stat(follow_symlinks=False)
        staged_record = manifest_path(staged).stat(follow_symlinks=False)
        if stat.S_ISREG(old.st_mode) and (old.st_dev, old.st_ino) == (staged_record.st_dev, staged_record.st_ino):
            manifest_path(staged).unlink()
        else:
            out.write(f"- 保留待刪紀錄 `{manifest_path(staged)}`：原紀錄不一致。\n")
        sync_directory(original.parent)
        sync_directory(staged.parent)
    except OSError:
        out.write(f"- 保留待刪紀錄 `{manifest_path(staged)}`：紀錄恢復未完成。\n")
    out.write(f"- 已搬回 `{original}`；本輪不刪。\n")
    return True


def finish_staged(repo, staged, original, expected, out, issues_repo, deleting_fd, restore_allowed):
    deletion_started = False
    record = read_quarantine_manifest(staged, original, manifest_path(staged))
    if record is None or (expected is not None and record != expected):
        out.write(f"- 保留 `{staged}`：待刪項目的紀錄或身分不符。\n")
        if restore_allowed:
            restore_staged(staged, original, out)
        return "error"
    try:
        # ponytail: .deleting 是工具私有目錄；若有人在此建立工作樹仍有窗口，需跨程序鎖或 Git 配合才能封死。
        if quarantine_in_use(repo, staged, issues_repo, record):
            out.write(f"- 保留 `{staged}`：仍為工作樹、pane 在用或含巢狀 Git。\n")
            return "retained" if not restore_allowed or restore_staged(staged, original, out) else "error"
        if quarantine_in_use(repo, staged, issues_repo, record, check_nested=False):
            out.write(f"- 保留 `{staged}`：所屬登記或 pane 已變動。\n")
            return "retained" if not restore_allowed or restore_staged(staged, original, out) else "error"
        if read_quarantine_manifest(staged, original, manifest_path(staged)) != record:
            out.write(f"- 保留 `{staged}`：待刪紀錄或目錄身分已變動。\n")
            if restore_allowed:
                restore_staged(staged, original, out)
            return "error"
        if not shutil.rmtree.avoids_symlink_attacks:
            raise RuntimeError("平台不支援安全的 fd 刪除")
        out.write(f"- 準備刪除待刪項目 `{staged}`。\n")
        out.flush()
        deletion_started = True
        shutil.rmtree(staged.name, dir_fd=deleting_fd)
        # 原位置可能已被新工作樹使用；只移除與待刪紀錄同 inode 的舊紀錄。
        try:
            if not os.path.lexists(original):
                old = manifest_path(original).stat(follow_symlinks=False)
                staged_record = manifest_path(staged).stat(follow_symlinks=False)
                if stat.S_ISREG(old.st_mode) and (old.st_dev, old.st_ino) == (staged_record.st_dev, staged_record.st_ino):
                    manifest_path(original).unlink()
        except FileNotFoundError:
            pass
        manifest_path(staged).unlink()
        sync_directory(original.parent)
        sync_directory(staged.parent)
        out.write(f"- 已刪除待刪項目 `{staged}`。\n")
        return "deleted"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        out.write(f"- 保留或待查 `{staged}`：待刪檢查失敗（{type(exc).__name__}）。\n")
        if restore_allowed and not deletion_started and staged.is_dir() and not staged.is_symlink():
            restore_staged(staged, original, out)
        return "error"


def stage_expired(repo, item, record, out, issues_repo):
    directory, deleting_fd = open_deleting(item.parent)
    try:
        trash_fd = os.open(item.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except BaseException:
        os.close(deleting_fd)
        raise
    staged = directory / uuid.uuid4().hex
    linked = False
    try:
        os.link(manifest_path(item), manifest_path(staged), follow_symlinks=False)
        linked = True
        sync_directory(directory)
        if read_quarantine_manifest(item) != record:
            out.write(f"- 保留 `{item}`：搬入待刪前紀錄或身分已變動。\n")
            manifest_path(staged).unlink()
            return False
        os.rename(item.name, staged.name, src_dir_fd=trash_fd, dst_dir_fd=deleting_fd)
        sync_directory(item.parent)
        sync_directory(directory)
        return finish_staged(repo, staged, item, record, out, issues_repo, deleting_fd, True) == "deleted"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        out.write(f"- 保留或待查 `{item}`：搬入待刪失敗（{type(exc).__name__}）。\n")
        if staged.is_dir() and not staged.is_symlink():
            restore_staged(staged, item, out)
        elif linked and not os.path.lexists(staged):
            # 私有目錄內僅移除本次剛建立的紀錄硬連結。
            try:
                manifest_path(staged).unlink()
            except OSError:
                pass
        return False
    finally:
        os.close(trash_fd)
        os.close(deleting_fd)


def recover_deleting(repo, trash, out, issues_repo, cutoff):
    directory, deleting_fd = open_deleting(trash)
    failed = False
    try:
        for staged in directory.iterdir():
            if not os.path.lexists(staged):
                continue
            if staged.name.endswith(".manifest.json"):
                item = directory / staged.name.removesuffix(".manifest.json")
                if staged.is_symlink() or not staged.is_file():
                    out.write(f"- 保留待刪殘留 `{staged}`：紀錄不是一般檔案。\n")
                elif not os.path.lexists(item):
                    out.write(f"- 保留待刪殘留 `{staged}`：找不到對應目錄。\n")
                continue
            if not re.fullmatch(r"[0-9a-f]{32}", staged.name) or staged.is_symlink() or not staged.is_dir():
                out.write(f"- 保留待刪殘留 `{staged}`：名稱或型態不符。\n")
                continue
            original = staged_origin(staged, trash)
            record = read_quarantine_manifest(staged, original, manifest_path(staged)) if original else None
            if record is None:
                out.write(f"- 保留待刪殘留 `{staged}`：無可核對隔離紀錄或身分不符。\n")
                continue
            if record[0] >= cutoff:
                out.write(f"- 保留待刪殘留 `{staged}`：尚未到期。\n")
                continue
            if finish_staged(repo, staged, original, record, out, issues_repo, deleting_fd, False) == "error":
                failed = True
    finally:
        os.close(deleting_fd)
    return failed


def apply_locked(repo, main, candidates, trash, keep_days, issues_repo, log_root):
    log = Path(log_root) / "docs/records/worktree-sweep" / ("sweep-" + dt.date.today().strftime("%Y%m%d") + ".md")
    log.parent.mkdir(parents=True, exist_ok=True)
    moved = []
    failed = False
    with log.open("a", encoding="utf-8") as out:
        existing = [r["worktree"] for r in worktrees(repo)[1:] if "prunable" in r]
        if existing:
            report_unrecorded_trash(repo, out, main=main, include_recorded=True)
            raise RuntimeError("已有其他待 prune 的工作樹，停止隔離")
        recovery_failed = recover_deleting(repo, trash, out, issues_repo, dt.datetime.now() - dt.timedelta(days=keep_days))
        moved_paths = []
        for old in candidates:
            if old["class"] != "可清":
                continue
            # 每次只重查這一筆，避免其他工作樹延長檢查到搬移的時間。
            trees = worktrees(repo)
            raw = next((r for r in trees[1:] if r["worktree"] == old["worktree"]), None)
            mainline = old.get("mainline", "remote")
            try:
                ref, upstream = current_mainline(repo, mainline)
                if ref != old.get("mainline_ref") or upstream != old.get("upstream"):
                    raise ValueError("主線已變動")
                row = classify(raw, load_issues(issues_repo), pane_dirs(issues_repo), dt.datetime.now().timestamp(), upstream, old.get("status_timeout", 60)) if raw else None
                if current_mainline(repo, mainline) != (ref, upstream):
                    raise ValueError("主線已變動")
            except (OSError, ValueError, subprocess.SubprocessError):
                failed = True
                out.write(f"\n- 路徑 `{old['worktree']}`；待看：主線已變動或無法確認。\n")
                out.flush()
                continue
            if not row or row["class"] != "可清" or row["HEAD"] != old["HEAD"] or row.get("branch") != old.get("branch"):
                failed = True
                out.write(f"\n- 路徑 `{old['worktree']}`；待看：清理前狀態已改變。\n")
                out.flush()
                continue
            path, branch, head = row["worktree"], row.get("branch"), row["HEAD"]
            # ponytail: 隔離只用同檔案系統 rename；/tmp 等其他檔案系統的工作樹只列待看、不算失敗，由人手動 git worktree remove。
            try:
                other_fs = Path(path).lstat().st_dev != trash.stat().st_dev
            except OSError:
                other_fs = False
            if other_fs:
                out.write(f"\n- 路徑 `{path}`；待看：和隔離區不在同一個檔案系統，不搬；要清請手動 `git worktree remove`。\n")
                out.flush()
                continue
            # 隔離前重新讀取登記與分類，使用最新 HEAD。
            try:
                raw = next((r for r in worktrees(repo)[1:] if r["worktree"] == path), None)
                row = classify(raw, load_issues(issues_repo), pane_dirs(issues_repo), dt.datetime.now().timestamp(), upstream, old.get("status_timeout", 60)) if raw else None
                if not row or row["class"] != "可清" or current_mainline(repo, mainline) != (ref, upstream):
                    raise ValueError("隔離前狀態已改變")
                branch, head = row.get("branch"), row["HEAD"]
            except (OSError, ValueError, subprocess.SubprocessError):
                failed = True
                out.write(f"\n- 路徑 `{path}`；待看：隔離前狀態已改變或無法確認。\n")
                out.flush()
                continue
            dest = trash / (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + Path(path).name)
            out.write(f"\n- 路徑 `{path}`；分支 `{branch or '(detached)'}`；HEAD `{head}`；任務 `{row['issues']}`；預計隔離 `{dest}`；")
            out.flush()
            try:
                if (dest.exists() or dest.is_symlink() or manifest_path(dest).exists() or manifest_path(dest).is_symlink() or
                        pending_path(dest).exists() or pending_path(dest).is_symlink()):
                    raise FileExistsError("隔離路徑或紀錄已存在：" + str(dest))
                identity = Path(path).lstat()
                if not stat.S_ISDIR(identity.st_mode):
                    raise ValueError("工作樹不是實體目錄")
                owner_repo, common, gitdir = quarantine_owner(Path(main), path)
                if current_mainline(repo, mainline) != (ref, upstream):
                    raise ValueError("主線已變動")
                os.rename(path, dest)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                failed = True
                out.write("待看：無法搬到隔離區：" + str(exc) + "\n")
                out.flush()
                print(path + "：待看：無法搬到隔離區：" + str(exc))
                continue
            moved.append((branch, head))
            moved_paths.append(path)
            try:
                save_quarantine_manifest(dest, path, head, identity, owner_repo, common, gitdir)
            except (OSError, ValueError) as exc:
                failed = True
                out.write("待看：已隔離但紀錄建立失敗，禁止到期刪除：" + str(exc) + "\n")
                out.flush()
                continue
            outcome = f"隔離於 `{dest}`；恢復：`git worktree add <新路徑> {branch or head}`，再從隔離區搬回需要的檔案"
            out.write(outcome + "\n")
            out.flush()
            print(path + "：" + outcome)
        if moved:
            unexpected = [r["worktree"] for r in worktrees(repo)[1:] if "prunable" in r and r["worktree"] not in moved_paths]
            if unexpected:
                raise RuntimeError("發現其他待 prune 的工作樹，停止 prune 與過期清理")
            run(["git", "worktree", "prune"], repo)
        for branch, head in moved:
            out.write(f"- 分支 `{branch or '(detached)'}` 保留；HEAD `{head}`。\n")
        cutoff = dt.datetime.now() - dt.timedelta(days=keep_days)
        expiry_failed = recovery_failed
        for item in trash.iterdir():
            if item.name == ".deleting":
                continue
            if item.is_symlink():
                out.write(f"- 保留 `{item}`：無可核對隔離紀錄或項目為符號連結。\n")
                continue
            if not item.is_dir():
                continue
            record = read_quarantine_manifest(item)
            if record is None:
                out.write(f"- 保留 `{item}`：無可核對隔離紀錄。\n")
                continue
            if record[0] >= cutoff or failed:
                continue
            try:
                if quarantine_in_use(repo, item, issues_repo, record):
                    out.write(f"- 保留 `{item}`：仍為工作樹或 pane 正在使用。\n")
                    continue
                # 巢狀目錄檢查可能耗時，刪除前重讀所屬登記與 pane。
                if quarantine_in_use(repo, item, issues_repo, record, check_nested=False):
                    out.write(f"- 保留 `{item}`：仍為工作樹或 pane 正在使用。\n")
                    continue
                # 重讀紀錄與 inode，避免檢查期間目錄被替換。
                if read_quarantine_manifest(item) != record:
                    out.write(f"- 保留 `{item}`：隔離紀錄或目錄身分已變動。\n")
                    expiry_failed = True
                    continue
                if not stage_expired(repo, item, record, out, issues_repo):
                    expiry_failed = True
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                expiry_failed = True
                out.write(f"- 保留或待查 `{item}`：到期檢查失敗（{type(exc).__name__}）。\n")
                out.flush()

        if failed or expiry_failed:
            raise RuntimeError("部分工作樹狀態已變動、隔離失敗或到期檢查失敗")



CONFIG = Path(__file__).resolve().parents[4] / "tools/lead-monitors/worktree-sweep.json"


def discover(config, errors=None):
    errors = errors if errors is not None else []
    repos = [(entry["name"], Path(entry["path"])) for entry in config["repositories"]]
    seen = set()
    found = []
    # superpowers stores one worktree per child of each repository directory.
    root = Path(config["discovery_root"])
    try:
        if not root.is_dir():
            raise OSError("工作樹根目錄不可讀")
        groups = sorted(root.iterdir())
    except OSError:
        errors.append("superpowers 工作樹根目錄不可讀")
        groups = []
    for group in groups:
        if not group.is_dir() or group.is_symlink():
            continue
        try:
            candidates = sorted(group.iterdir())
        except OSError:
            errors.append("工作樹目錄不可讀：" + str(group))
            continue
        for candidate in candidates:
            if not candidate.is_dir() or candidate.is_symlink() or not (candidate / ".git").is_file():
                continue
            try:
                top = os.fsdecode(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], candidate)).strip()
                common = Path(top).resolve()
                root_path = str(common.parent) if common.name == ".git" else os.fsdecode(run(["git", "-C", str(common), "rev-parse", "--show-toplevel"], candidate)).strip()
                repos.append(("superpowers/" + group.name, Path(root_path)))
            except (OSError, subprocess.SubprocessError):
                errors.append("無法反查工作樹：" + str(candidate))
    for name, repo in repos:
        try:
            common = git_common_dir(repo)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            errors.append(name + "：repo 無法讀取（" + type(exc).__name__ + "）")
            found.append((name, repo.resolve()))
            continue
        if common not in seen:
            seen.add(common)
            found.append((name, repo.resolve()))
    return found


def auth_for_repo(repo, config):
    common = Path(os.fsdecode(run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], repo)).strip()).resolve()
    for name, candidate in discover(config):
        try:
            candidate_common = git_common_dir(candidate)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if common == candidate_common:
            auth = config.get("auth_by_repo", {}).get(name)
            if auth:
                return auth
            break
    raise ValueError("未設定此 repo 的 fetch 認證")


def measured(row, name, timeout):
    row["repo"] = name
    path = Path(row["worktree"])
    row["size_kib"] = None
    row["commit_time"] = None
    row["merged"] = None
    if row.get("reason") == "主工作樹" or ".cache/baselines" in str(path):
        return row
    try:
        row["commit_time"] = os.fsdecode(run(["git", "show", "-s", "--format=%cI", row["HEAD"]], path)).strip()
        if row.get("upstream"):
            result = subprocess.run(["git", "merge-base", "--is-ancestor", row["HEAD"], row["upstream"]], cwd=path, env=ENV, timeout=20)
            if result.returncode not in (0, 1):
                raise ValueError("合併判斷失敗")
            row["merged"] = result.returncode == 0
        size = run(["nice", "-n", "19", "ionice", "-c3", "du", "-xsk", "--exclude=*/.cache/baselines", "--", str(path)], path, timeout=timeout)
        row["size_kib"] = int(size.split(b"\t", 1)[0])
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        row["class"] = "待看"
        row["reason"] = "量測或查詢失敗：" + type(exc).__name__
    return row


def collect(config):
    issues_repo = Path(config["issues_repo"])
    issues, panes = load_issues(issues_repo), pane_dirs(issues_repo)
    all_rows, errors = [], []
    status_timeout = configured_timeout(config, "status_timeout_seconds", 60)
    du_timeout = configured_timeout(config, "du_timeout_seconds", 60)
    for name, repo in discover(config, errors):
        try:
            trees = worktrees(repo)
            if not trees:
                raise ValueError("沒有工作樹")
            fetch_ok = True
            try:
                auth = config.get("auth_by_repo", {}).get(name)
                if not auth:
                    raise ValueError("未設定此 repo 的 fetch 認證")
                mainline = auth.get("mainline", "remote")
                upstream = resolve_mainline(repo, auth)
                _, rows = scan(repo, issues, panes, upstream, status_timeout, mainline)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                fetch_ok = False
                diagnostic = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
                errors.append(name + "：主線檢查失敗（" + diagnostic + "）")
                print(errors[-1], file=sys.stderr)
                auth_error = any(text in diagnostic for text in ("403", "401", "Authentication failed", "Permission denied (publickey)", "GitHub App token"))
                reason = "fetch 認證失敗" if auth_error else "主線檢查失敗"
                rows = [r | {"class": "待看", "reason": reason, "issues": [], "upstream": None} for r in trees[1:]]
            rows.insert(0, trees[0] | {"class": "保留", "reason": "主工作樹", "issues": [], "upstream": None})
            for row in rows:
                row["repo_path"] = str(repo)
                row["fetch_ok"] = fetch_ok
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                all_rows.extend(pool.map(lambda row: measured(row, name, du_timeout), rows))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            errors.append(name + "：讀取工作樹失敗（" + type(exc).__name__ + "）")
    for error in errors:
        if error.startswith("無法反查工作樹："):
            path = error.split("：", 1)[1]
            row = {"repo": "superpowers/無法反查", "repo_path": "", "worktree": path,
                   "branch": "", "HEAD": "", "class": "待看", "reason": error,
                   "issues": [], "upstream": None, "commit_time": None, "merged": None, "size_kib": None}
            try:
                size = run(["nice", "-n", "19", "ionice", "-c3", "du", "-xsk", "--exclude=*/.cache/baselines", "--", path], Path(path), timeout=du_timeout)
                row["size_kib"] = int(size.split(b"\t", 1)[0])
            except (OSError, ValueError, subprocess.SubprocessError):
                row["reason"] += "；容量未知"
            all_rows.append(row)
    return all_rows, errors


def snapshots(config):
    return sorted(glob.glob(str(Path(config["snapshot_dir"]) / "worktrees-*.json")))


def save_snapshot(config, rows, errors):
    directory = Path(config["snapshot_dir"])
    directory.mkdir(parents=True, exist_ok=True)
    if config["keep"] < 1:
        raise ValueError("快照保留份數必須大於零")
    target = directory / ("worktrees-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    tmp = target.with_suffix(".tmp")
    with tmp.open("x", encoding="utf-8") as out:
        json.dump({"created": dt.datetime.now().isoformat(), "rows": rows, "errors": errors}, out, ensure_ascii=False)
    os.replace(tmp, target)
    for old in snapshots(config)[:-config["keep"]]:
        Path(old).unlink()
    return target


def list_snapshot(config, repo_filter):
    files = snapshots(config)
    if not files:
        raise ValueError("沒有工作樹快照")
    data = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
    rows = [r for r in data["rows"] if not repo_filter or r["repo"] == repo_filter or r["repo"].startswith(repo_filter + "/")]
    rows.sort(key=lambda r: r.get("size_kib") if r.get("size_kib") is not None else -1, reverse=True)
    print("快照：" + files[-1])
    for r in rows:
        print(f"{r['size_kib']} KiB\t{r['repo']}\t{r['class']}\t{r['worktree']}\t{r.get('branch') or '(detached)'}\t最後 commit {r['commit_time']}\t已合併 {r['merged']}\t{r['reason']}")
    total = sum(r["size_kib"] or 0 for r in rows if r["class"] == "可清")
    print(f"可清合計：{total} KiB；大小未知的項目不計入")
    for error in data["errors"]:
        print("待看：" + error)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--snapshot", action="store_true", help="收集多 repo 快照")
    ap.add_argument("--list", action="store_true", help="列出最新快照")
    ap.add_argument("--repo", help="篩選快照 repo 名稱")
    ap.add_argument("--daily", action="store_true", help="每日預覽；加 --apply 才執行")
    ap.add_argument("--config", type=Path, default=CONFIG)
    args = ap.parse_args()
    try:
        os.nice(19)
        run(["ionice", "-c3", "-p", str(os.getpid())], Path.cwd())
        if args.snapshot or args.list or args.daily:
            if sum((args.snapshot, args.list, args.daily, args.digest)) != 1 or (args.apply and not args.daily):
                raise ValueError("模式只能選一個")
            config = json.loads(args.config.read_text(encoding="utf-8"))
            config["snapshot_dir"] = os.environ.get("DISK_SNAP_DIR", config["snapshot_dir"])
            config["keep"] = int(os.environ.get("DISK_SNAP_KEEP", config["keep"]))
            if args.list:
                list_snapshot(config, args.repo)
                return 0
            if args.daily:
                files = snapshots(config)
                if not files:
                    raise ValueError("尚無夜間快照，停止清理")
                prior = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
                if dt.datetime.fromisoformat(prior["created"]).date() != dt.date.today():
                    raise ValueError("今日快照缺少，停止清理")
            rows, errors = collect(config)
            if args.snapshot:
                target = save_snapshot(config, rows, errors)
                print(f"工作樹快照 {target}：{len(rows)} 筆", file=sys.stderr)
            else:
                log = Path(config["log_root"]) / "docs/records/worktree-sweep" / ("sweep-" + dt.date.today().strftime("%Y%m%d") + ".md")
                log.parent.mkdir(parents=True, exist_ok=True)
                with log.open("a", encoding="utf-8") as out:
                    out.write("\n## 每日檢查 " + dt.datetime.now().isoformat(timespec="seconds") + "\n")
                    for row in rows:
                        out.write(f"- {row['class']} `{row['repo']}` `{row['worktree']}`：{row['reason']}；{row['size_kib']} KiB。\n")
                    for error in errors:
                        out.write("- 待看：" + error + "\n")
                if args.apply:
                    registry_errors = []
                    registered = discover(config, registry_errors)
                    for error in registry_errors:
                        if error not in errors:
                            errors.append(error)
                            with log.open("a", encoding="utf-8") as out:
                                out.write("- 待看：" + error + "\n")
                    for name, repo in registered:
                        candidates = [r for r in rows if r["repo_path"] == str(repo)]
                        if not candidates or any(not r.get("fetch_ok", False) for r in candidates):
                            try:
                                with log.open("a", encoding="utf-8") as out:
                                    report_unrecorded_trash(repo, out, main=repo, include_recorded=True)
                            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                                errors.append(name + "：隔離清單檢查失敗（" + type(exc).__name__ + "）")
                            continue
                        try:
                            main_path = worktrees(repo)[0]["worktree"]
                            with contextlib.redirect_stdout(sys.stderr):
                                legacy_failed = apply(repo, main_path, candidates, config["issues_repo"], config["log_root"], config.get("push_by_repo", {}).get(name, {}))
                            if legacy_failed:
                                errors.append(name + "：工作樹清理或舊隔離區檢查失敗")
                        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                            errors.append(name + "：隔離失敗（" + type(exc).__name__ + "）")
                            with log.open("a", encoding="utf-8") as out:
                                out.write("- 待看：" + errors[-1] + "\n")
                                try:
                                    report_unrecorded_trash(repo, out, main=repo, include_recorded=True)
                                except (OSError, ValueError, subprocess.SubprocessError):
                                    out.write("- 待看：無法列出該 repo 的隔離項目。\n")
            reviews = sum(r["class"] == "待看" for r in rows)
            if args.daily:
                for error in errors:
                    print("⚠ " + " ".join(str(error).splitlines()))
                retained = sum(r["class"] == "保留" for r in rows)
                # ponytail: the monitor turns every stdout line into an alert, so a clean run prints nothing; the counts stay in the daily log.
                if errors:
                    print(f"工作樹檢查：保留 {retained}，待看 {reviews}，錯誤 {len(errors)}；詳見紀錄 {log}")
            elif errors or reviews >= config["review_alert_threshold"]:
                print(f"工作樹檢查：錯誤 {len(errors)}，待看 {reviews}；請查看快照或紀錄")
            return 1 if errors else 0
        repo = Path.cwd()
        config = json.loads(args.config.read_text(encoding="utf-8"))
        settings = auth_for_repo(repo, config)
        upstream = resolve_mainline(repo, settings)
        main, rows = scan(repo, upstream=upstream, status_timeout=configured_timeout(config, "status_timeout_seconds", 60), mainline=settings.get("mainline", "remote"))
        if args.apply:
            name = next((name for name, candidate in discover(config) if git_common_dir(candidate) == git_common_dir(repo)), '')
            if apply(repo, main, rows, push_settings=config.get("push_by_repo", {}).get(name, {})):
                return 1
        else:
            print(summary(rows, args.digest, config.get("log_root")), end="")
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        print("⚠ 工作樹檢查失敗，停止清理：" + " ".join(str(exc).splitlines()), file=sys.stdout if args.daily or args.snapshot else sys.stderr)
        if args.daily:
            print("工作樹檢查：未完成；請處理上述錯誤")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
