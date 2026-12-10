"""monitor.py 的 Linux 排程轉接層：使用者層 systemd（不用 root）。介面見 monitor.py 開頭註解。
產生的檔第一行有固定標記；列出與刪除只認有標記的 acme-mon-* 檔，沒標記的只回報。
環境變數：MONITOR_UNIT_DIR（預設 ~/.config/systemd/user）、SYSTEMCTL_BIN（預設 systemctl），自測用假的。
"""
import importlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

runs = importlib.import_module("agent-runs")
MARK = "# generated-by: herdr-bd-workflow monitor.py"
PREFIX = "acme-mon-"
ROOT_PREFIX = "# root: "
BAD = set('\n\r\x00%"\\ ')


def unit_dir():
    return Path(os.environ.get("MONITOR_UNIT_DIR") or Path.home() / ".config/systemd/user")


def ctl(*args, check=True):
    p = subprocess.run([os.environ.get("SYSTEMCTL_BIN", "systemctl"), "--user", *args], capture_output=True, text=True)
    if check and p.returncode:
        raise RuntimeError(f"systemctl {' '.join(args)} rc={p.returncode} {p.stderr.strip()[:200]}")
    return p


def unit_paths(name):
    return [unit_dir() / f"{PREFIX}{name}.service", unit_dir() / f"{PREFIX}{name}.timer"]


def root_text():
    return str(runs.root().resolve())


def header():
    return f"{MARK}\n{ROOT_PREFIX}{root_text()}\n"


def unit_root(path):
    lines = path.read_text().splitlines()
    return lines[1][len(ROOT_PREFIX):] if len(lines) > 1 and lines[1].startswith(ROOT_PREFIX) else None


def own(path, root=None):
    """有標記、而且標記的登記簿目錄就是目前這個目錄（或指定的目錄）；別的目錄（worktree、測試）的 unit 不算自己的。"""
    return marked(path) and unit_root(path) == (root or root_text())


def marked(path):
    return path.is_file() and not path.is_symlink() and path.read_text().startswith(MARK + "\n")


def write(path, text):
    if path.exists() and not own(path):
        raise ValueError(f"既有 unit 不是這個登記簿目錄產生的（未標記或標記的目錄不同），不覆蓋：{path}")
    if path.exists() and path.read_text() == text:
        return False
    fd, tmp = tempfile.mkstemp(prefix=".writing-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return True


def install(name, exec_argv, interval=None, schedule=None, description="", accuracy=None):
    if any(c in a for a in exec_argv for c in BAD) or any(c in BAD - {" "} for c in (description or "") + str(runs.root())):
        raise ValueError("路徑或參數含 systemd 不支援字元，停止")
    # OnActiveSec 相對 timer 啟動：裝完或開機後 1 分鐘第一次跑；OnBootSec 對重裝的同名 timer 實測不排程
    when = f"OnActiveSec=1min\nOnUnitActiveSec={interval}" if interval else f"OnCalendar={schedule}"
    if accuracy:
        if not re.fullmatch(r"[1-9]\d*(?:s|sec|min|m|h|d)", accuracy):
            raise ValueError("accuracy 不合法")
        when += f"\nAccuracySec={accuracy}"
    path_env = os.environ.get("PATH", "")
    if any(c in BAD - {" "} for c in path_env):
        raise ValueError("PATH 含不支援字元，停止")
    archive_env = ''
    if name == 'worktree-sweep':
        archive_env = ('Environment="ACME_BASE_ARCHIVE_KEY=/home/execuser/.config/example-secrets/archive-key-a"\n'
                       'Environment="ACME_ARCHIVE_KEY=/home/execuser/.config/example-secrets/archive-key-b"\n'
                       'Environment="ACME_ARCHIVE_KNOWN_HOSTS=/home/execuser/.config/example-secrets/archive-known-hosts"\n')
    service = (f"{header()}[Unit]\nDescription={description or name}\n\n[Service]\nType=oneshot\n"
               f'Environment="BACKGROUND_TASK_ROOT={runs.root().resolve()}"\nEnvironment="PATH={path_env}"\n{archive_env}ExecStart={" ".join(exec_argv)}\n')
    timer = (f"{header()}[Unit]\nDescription={description or name}\n\n[Timer]\n{when}\nPersistent=true\n"
             f"Unit={PREFIX}{name}.service\n\n[Install]\nWantedBy=timers.target\n")
    unit_dir().mkdir(parents=True, exist_ok=True)
    changed = write(unit_paths(name)[0], service) | write(unit_paths(name)[1], timer)
    if changed:
        ctl("daemon-reload")
    ctl("enable", "--now", f"{PREFIX}{name}.timer")
    if changed:
        ctl("restart", f"{PREFIX}{name}.timer")  # 內容變了要重新排程


def remove(name, root=None):
    ctl("disable", "--now", f"{PREFIX}{name}.timer", check=False)
    # 不 stop service：撤除可能就是這個監控自己的 run 在做（到期自動撤除），stop 會把它自己殺掉
    ctl("disable", f"{PREFIX}{name}.service", check=False)
    gone = False
    for p in unit_paths(name):
        if p.parent == unit_dir() and own(p, root):  # 只刪有標記、標記目錄相符、在 unit 目錄內的檔
            p.unlink()
            gone = True
    if gone:
        ctl("daemon-reload")
    ctl("reset-failed", f"{PREFIX}{name}.service", f"{PREFIX}{name}.timer", check=False)


def installed():
    names = {m[1] for p in unit_dir().glob(PREFIX + "*") if own(p) and (m := re.fullmatch(PREFIX + r"(.+)\.(service|timer)", p.name))}
    return {n: ctl("is-active", f"{PREFIX}{n}.timer", check=False).stdout.strip() == "active" for n in sorted(names)}


def foreign():
    return sorted(p.name for p in unit_dir().glob(PREFIX + "*") if not marked(p))


def elsewhere():
    """有標記、但屬於別的登記簿目錄的檔（只回報，不碰）。"""
    return sorted(f"{p.name}（{unit_root(p)}）" for p in unit_dir().glob(PREFIX + "*") if marked(p) and not own(p))


def elsewhere_units():
    """別的登記簿目錄的監控 {名稱: 目錄}；reconcile 用它判斷那個目錄還在不在。"""
    return {m[1]: unit_root(p) for p in unit_dir().glob(PREFIX + "*") if marked(p) and not own(p) and unit_root(p)
            and (m := re.fullmatch(PREFIX + r"(.+)\.(service|timer)", p.name))}
