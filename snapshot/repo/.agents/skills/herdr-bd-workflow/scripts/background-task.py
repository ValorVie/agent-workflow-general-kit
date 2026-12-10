"""背景監控登記簿 .background-task/ 的查詢與維護；也供兜底與叫醒唯讀檢查。

用法（在專案根目錄或它的子目錄，uv run --python 3.14 --no-project python <技能目錄>/scripts/background-task.py ...）：
  list [--session S]                 列全域層與本 session 該掛回的監控：在跑的標出來、缺的印命令；
                                     過了結束時間的項目自動改 status: done（只改登記檔，不動程序）
  sessions                           列所有 session 子目錄：未完成項目數、pane 數、交接紀錄
  adopt --from OLD [--session S]     全新 session 接手舊 session：未完成項目與 pane 搬到本 session，舊目錄寫 HANDOFF.md
  pane-add PANE --save FILE --bead ID [--note TEXT] [--session S]   登記派工中的 pane（同 pane 重登會覆蓋）
  pane-rm PANE [--session S]         收尾時刪掉 pane
  process-add NAME --command CMD --cwd DIR [--session S | --global]   登記程序並產生 watch_uid
  process-uid NAME [--session S | --global]   補 UID 與命令標記；已補過就沿用
session 預設取 $CLAUDE_CODE_SESSION_ID，再退 $CODEX_THREAD_ID、$CODEX_COMPANION_SESSION_ID。
登記簿位置：$BACKGROUND_TASK_ROOT；沒設就從目前目錄往上找第一個 .background-task/（都找不到就用目前目錄的）。
工具不啟動任何程序或排程：Claude Code 的背景 shell 與 CronCreate 只能由 harness 自己建，這裡只印要怎麼掛。
格式見 .background-task/README.md。相依：ps、herdr（$HERDR_BIN 可換，給自測用）。
"""
import argparse
import contextlib
import fcntl
import hashlib
import datetime as dt
import json
import importlib
import math
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path



def commands(text):
    lexer = shlex.shlex(text.replace("\\\n", ""), posix=True, punctuation_chars=";&|()<>\n")
    lexer.whitespace = " \t\r"
    lexer.commenters = ""
    lexer.whitespace_split = True
    parts = list(lexer)
    segments, current = [], []
    comment = False
    for part in parts:
        if comment and part != "\n":
            continue
        if part.startswith("#"):
            comment = True
            continue
        if part in (";", "&&", "||", "|", "\n"):
            comment = False
            if not current:
                continue
            segments.append(current)
            current = []
        elif part and all(c in ";&|()<>" for c in part):
            return []
        else:
            current.append(part)
    if current:
        segments.append(current)
    return segments


def git_commit(args):
    if not args or Path(args[0]).name != "git":
        return False
    i = 1
    while i < len(args):
        if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"):
            i += 2
        elif args[i].startswith(("--git-dir=", "--work-tree=", "--namespace=", "--config-env=", "-C", "-c")):
            i += 1
        else:
            break
    return i < len(args) and args[i] == "commit"

def find_root():  # 和 sync-openviking.py 的 registry_root 同一規則，改一邊要改另一邊
    if os.environ.get("BACKGROUND_TASK_ROOT"):
        return Path(os.environ["BACKGROUND_TASK_ROOT"])
    here = Path.cwd()
    return next((d / ".background-task" for d in (here, *here.parents) if (d / ".background-task").is_dir()),
                here / ".background-task")


ROOT = find_root()
# 提示用的監看腳本路徑：跟呼叫時的目錄走（從 symlink 叫就印 symlink 那一層），不解析成技能目錄
WATCH = Path(__file__).absolute().parent / "herdr-watch-agent.sh"
HERDR = os.environ.get("HERDR_BIN", "herdr")
TIME_FMT = "%Y-%m-%d %H:%M"
PANE_HEADER = "# pane\tsave\tbead\tadded\tnote\n"
UUID_RE = r"[0-9A-Za-z-]{8,64}"


def env_session():
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_COMPANION_SESSION_ID")


def checked_session(sid, what="session uuid"):
    if not sid or not re.fullmatch(UUID_RE, sid):
        sys.exit(f"{what} 不合法或找不到：{sid!r}（請帶 --session <uuid>）")
    return sid


def make_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    for p in [path, *path.parents]:
        if not p.is_relative_to(ROOT):
            break
        if p.stat().st_uid == os.getuid():
            p.chmod(0o2775)


def write_text(path, text):
    make_dir(path.parent)
    path.write_text(text)
    if path.stat().st_uid == os.getuid():
        path.chmod(0o664)


def read_item(path):
    text = path.read_text()
    m = re.match(r"---\n(.*?)\n---\n?(.*)", text, re.S)
    if not m:
        return None
    meta = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith((" ", "#")):
            meta[key.strip()] = value.strip()
    return meta, text


def set_status(path, text, status):
    write_text(path, re.sub(r"(?m)^status:.*$", f"status: {status}", text, count=1))


def run_out(*cmd, timeout=2):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return result.stdout if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def own_ancestors(deadline=None):
    # 呼叫者的 shell 命令列若剛好含 pattern 字串也會命中，要排除自己這一串上層程序
    pids, pid = set(), os.getpid()
    while pid > 1 and str(pid) not in pids:
        pids.add(str(pid))
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            try:  # macOS 沒有 /proc，改問 ps
                remaining = deadline - time.monotonic() if deadline is not None else 2
                if remaining <= 0:
                    break
                pid = int((run_out("ps", "-o", "ppid=", "-p", str(pid), timeout=remaining) or "").strip())
            except ValueError:
                break
    return pids


def ps_snapshot(monitor, timeout=None):
    if "table" not in monitor:
        remaining = monitor["deadline"] - time.monotonic() if timeout is None else timeout
        monitor["table"] = run_out("ps", "-A", "-ww", "-o", "pid=,args=", timeout=remaining) if remaining > 0 else None
    return monitor["table"]


def process_pids(meta, scope, table, deadline=None, mine=None):
    if table is None:
        return None
    uid = meta.get("watch_uid")
    # scope 是 session id 或 global；同 UID 也不能借用另一個 session 的程序。
    try:
        pattern = r"(?<![\w-])" + re.escape(f"watch-uid={scope}:{uid}") + r"(?![\w:.-])" if uid else meta.get("running_check", "")
        marker = re.compile(pattern)
    except re.error:
        return None
    mine = own_ancestors(deadline) if mine is None else mine
    pids = []
    for line in table.splitlines():
        if deadline is not None and time.monotonic() >= deadline:
            return None
        parts = line.strip().split(None, 1)
        if pattern and len(parts) == 2 and (pid := parts[0]).isdigit() and pid not in mine and marker.search(parts[1]):
            pids.append(pid)
    return pids


def check_processes(sid, at=None, monitor=None):
    monitor = monitor if monitor is not None else dict(deadline=time.monotonic() + 0.8)
    at = (at or dt.datetime.now().astimezone()).astimezone().replace(tzinfo=None)
    root = find_root()
    rows = []
    for scope, folder in (("global", root / "global"), (sid, root / "sessions" / sid)):
        for path in sorted(folder.glob("*.md")):
            item = read_item(path)
            if not item or item[0].get("kind") != "process" or item[0].get("status") != "active":
                continue
            meta = item[0]
            try:
                end = dt.datetime.strptime(meta["end"], TIME_FMT) if meta.get("end") else None
                if end and end <= at:
                    continue
                invalid = False
            except ValueError:
                end, invalid = None, True
            rows.append(dict(path=path, meta=meta, scope=scope, invalid=invalid,
                             remaining=math.ceil((end - at).total_seconds() / 3600) if end else None))
    if rows:
        table = ps_snapshot(monitor)
        mine = own_ancestors(monitor["deadline"])
        for row in rows:
            pids = None if row["invalid"] or time.monotonic() >= monitor["deadline"] else process_pids(
                row["meta"], row["scope"], table, monitor["deadline"], mine)
            row.update(pids=pids, status="unknown" if pids is None else "running" if pids else "missing")
    return rows


def process_warnings(sid, at=None):
    lines = []
    for row in check_processes(sid, at):
        if row["status"] == "running":
            continue
        meta = row["meta"]
        state = "監控沒在跑" if row["status"] == "missing" else "監控無法確認（程序查詢失敗、逾時或登記時間無效）"
        command = meta.get("command", "")
        if row["remaining"] is not None:
            command = command.replace("{remaining_hours}", str(row["remaining"]))
        lines += [f"⚠ {state}：{row['scope']}/{row['path'].stem}",
                  f"  cwd: {meta.get('cwd', '')}", f"  command: {command}"]
    return "\n".join(lines)


def herdr_agent(pane):
    out = run_out(HERDR, "agent", "get", pane)
    try:
        agent = json.loads(out)["result"]["agent"]
        return agent.get("agent_status", "?"), agent.get("name") or ""
    except (TypeError, ValueError, KeyError):
        return "查不到", ""


def is_watched(watchers, pane, name):
    keys = "|".join(re.escape(k) for k in (pane, name) if k)
    return any(re.search(rf"herdr-watch-agent\.sh ({keys})( |$)", line) for line in watchers.splitlines())


def read_panes(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            rows.append((line.split("\t") + [""] * 5)[:5])
    return rows


def write_panes(path, rows):
    write_text(path, PANE_HEADER + "".join("\t".join(r) + "\n" for r in rows))


# 可自動關的 CLI 與接回參數；只放 Herdr pane 互動接回實測過的（acme-arch-ww1od）。
RESUME_ARGS = {"codex": "resume ", "claude": "--resume ", "grok": "-r ", "agy": "--conversation "}


@contextlib.contextmanager
def panes_lock(path):
    # 讀改寫 panes.tsv 前先拿同一把鎖：派工登記、監看自動關、提交後檢查可能同時改同一個檔。
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a") as lock:
        deadline = time.monotonic() + 30
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("panes_lock")
                time.sleep(0.05)
        yield


def report_items(folder, now, table):
    for path in sorted(folder.glob("*.md")):
        parsed = read_item(path)
        if not parsed:
            print(f"  ? {path.name}：沒有 YAML 頭，略過")
            continue
        meta, text = parsed
        name, kind = meta.get("name", path.stem), meta.get("kind", "?")
        if meta.get("status") != "active":
            continue
        end, remaining = meta.get("end"), None
        if end:
            try:
                left = (dt.datetime.strptime(end, TIME_FMT) - now).total_seconds()
            except ValueError:
                print(f"  ? {path.name}：end「{end}」不是 {TIME_FMT}，略過")
                continue
            if left <= 0:
                set_status(path, text, "done")
                print(f"  [{kind}] {name}：已過結束時間 {end}，登記改成 done，不用掛")
                continue
            remaining = math.ceil(left / 3600)
        if kind == "timer":
            print(f"  [timer] {name}：先查 inbox.py timer-ok、systemctl --user 與 Linger；Claude 用 claude-plan 單次叫醒，Codex 由 queue 送達，見 {path}")
            continue
        if kind == "cron":
            print(f"  [cron] {name}  排程 {meta.get('schedule', '?')}：用 CronList 確認；沒有就 CronCreate，prompt 見 {path}")
            continue
        pids = process_pids(meta, folder.name, table)
        span = f"，剩 {remaining} 小時（到 {end}）" if remaining else ""
        if pids:
            print(f"  [{kind}] {name}{span}：在跑（pid {' '.join(pids)}），不用動")
            continue
        cmd = meta.get("command", "")
        if "{remaining_hours}" in cmd and remaining is None:
            print(f"  ? {path.name}：命令要 {{remaining_hours}} 但沒寫 end，略過")
            continue
        cmd, cwd = cmd.replace("{remaining_hours}", str(remaining)), meta.get("cwd")
        state = "無法確認（程序查詢失敗）" if pids is None else "沒在跑"
        print(f"  [{kind}] {name}{span}：{state} → 先查原因，再用 run_in_background 掛回：")
        print(f"      {'cd ' + cwd + ' && ' if cwd else ''}{cmd}")


def active_count(sdir):
    n = 0
    for path in sdir.glob("*.md"):
        parsed = read_item(path)
        n += bool(parsed and parsed[0].get("status") == "active")
    return n


def cmd_list(args):
    now = dt.datetime.now()
    sid = checked_session(args.session or env_session())
    monitor = dict(deadline=time.monotonic() + 0.8)
    table = ps_snapshot(monitor)
    print(f"== 全域層 {ROOT / 'global'}")
    report_items(ROOT / "global", now, table)
    sdir = ROOT / "sessions" / sid
    print(f"== session {sid}")
    if (sdir / "HANDOFF.md").exists():
        print(f"  這個 session 已交接出去：{(sdir / 'HANDOFF.md').read_text().strip()}")
    report_items(sdir, now, table)
    # pgrep -af 只有 Linux 會印命令列（macOS 的 -a 是含祖先程序）；改用 POSIX ps
    watchers = "\n".join(l for l in (table or "").splitlines()
                          if re.search(r"herdr-watch-agent\.sh", l))
    for pane, save, bead, added, note in read_panes(sdir / "panes.tsv"):
        status, name = herdr_agent(pane)
        if is_watched(watchers, pane, name):
            hint = "有監看，不用動"
        elif status == "working":
            hint = f"在跑沒監看 → run_in_background：bash {shlex.join([str(WATCH), pane, '--save', save])}"
        else:
            hint = "停手沒人接 → 讀畫面與報告接手，收尾 pane-rm"
        print(f"  [pane] {pane}  herdr={status}  {bead}  {note}：{hint}")
    others = sorted(d.name for d in (ROOT / "sessions").glob("*")
                    if d.is_dir() and d.name != sid and not (d / "HANDOFF.md").exists()
                    and (active_count(d) or read_panes(d / "panes.tsv")))
    if others:
        print(f"== 其他 session 還有未完成登記（不接手，要接用 adopt --from）：{' '.join(others)}")
    reminder = importlib.import_module("claude-wake").reminder(sid, monitor=monitor)
    if reminder:
        print(reminder)


def cmd_sessions(args):
    current = env_session()
    for sdir in sorted((ROOT / "sessions").glob("*")):
        if not sdir.is_dir():
            continue
        handoff = (sdir / "HANDOFF.md").read_text().strip() if (sdir / "HANDOFF.md").exists() else ""
        mark = "（本 session）" if sdir.name == current else ""
        print(f"{sdir.name}{mark}  未完成 {active_count(sdir)}  pane {len(read_panes(sdir / 'panes.tsv'))}  {handoff}")


def cmd_adopt(args):
    old_id = checked_session(args.old, "--from")
    old_inbox = ROOT / "inbox" / old_id
    with contextlib.ExitStack() as stack:
        dnd = None
        if (ROOT / "dnd" / "state.json").exists():
            dnd = importlib.import_module("dnd")
            # adopt 的登記簿可能由 cwd 選出，勿擾必須使用同一個目錄。
            dnd.registry_root = lambda: ROOT
            if not stack.enter_context(dnd.locked(blocking=False)):
                sys.exit("勿擾狀態正在使用，請稍後再接手")
            dnd.state()  # 搬移前檢查狀態檔格式
        if old_inbox.exists():
            # 與 timer 整輪、單項讀寫、舊 waiter 互斥；有人使用就先停，避免搬到一半仍寫舊目錄。
            for path in (ROOT / "inbox/.tick.lock", old_inbox / ".lock", old_inbox / "waiter.lock"):
                lock = stack.enter_context(path.open("a"))
                if os.fstat(lock.fileno()).st_uid == os.getuid():
                    os.fchmod(lock.fileno(), 0o664)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    sys.exit("舊 inbox 正在使用，先停止等待程式或等本輪 tick 結束再接手")
        sid = checked_session(args.session or env_session())
        if sid == old_id:
            sys.exit("--from 就是本 session，不用接手")
        if not (ROOT / "sessions" / old_id).is_dir():
            sys.exit(f"找不到 {ROOT / 'sessions' / old_id}")
        try:
            # ponytail: 目的 session 目錄還不存在就不鎖它，避免驗證失敗前先建出空目錄；
            # 上限是接手同時有人對全新 session 首次 pane-add，機率極低，需要時改成鎖放在 sessions/ 層。
            paths = [ROOT / "sessions" / old_id / "panes.tsv"]
            if (ROOT / "sessions" / sid).is_dir():
                paths.append(ROOT / "sessions" / sid / "panes.tsv")
            for path in sorted(paths):
                stack.enter_context(panes_lock(path))
            adopt(args, dnd)
        except TimeoutError:
            sys.exit("panes_lock 等待逾時，沒有接手")


def adopt(args, dnd=None):
    sid = checked_session(args.session or env_session())
    old_id = checked_session(args.old, "--from")
    old, new = ROOT / "sessions" / old_id, ROOT / "sessions" / sid
    if old_id == sid:
        sys.exit("--from 就是本 session，不用接手")
    if not old.is_dir():
        sys.exit(f"找不到 {old}")
    if (old / "HANDOFF.md").exists():
        sys.exit(f"{old} 已交接過：{(old / 'HANDOFF.md').read_text().strip()}")
    items = [p for p in sorted(old.glob("*.md")) if (m := read_item(p)) and m[0].get("status") == "active"]
    clash = [p.name for p in items if (new / p.name).exists()]
    if (old / "scope.conf").exists() and (new / "scope.conf").exists():
        clash.append("scope.conf")
    if clash:
        sys.exit(f"本 session 已有同名項目，停止、什麼都沒搬：{', '.join(clash)}")
    old_inbox, new_inbox = ROOT / "inbox" / old_id, ROOT / "inbox" / sid
    if old_inbox.exists() and new_inbox.exists():
        sys.exit("本 session 已有 inbox，停止、什麼都沒搬")
    # 先驗完所有命令再搬；UID 與命令同時更新，新的登記不能借用舊 session 程序。
    renewed = {}
    for path in items:
        meta, text = read_item(path)
        if meta.get("kind") == "process":
            renewed[path] = with_uid(meta, text, sid, renew_from=old_id)
    if old_inbox.exists():
        make_dir(new_inbox.parent)
        old_inbox.rename(new_inbox)
        for kind in ("fallback", "digest"):
            path = new_inbox / f"{kind}.md"
            if path.exists():
                text = re.sub(rf"(?m)^(ack:.*?--session ){re.escape(old_id)}(?= )", rf"\g<1>{sid}", path.read_text(), count=1)
                # 移動期間持有鎖，寫新檔再 rename，讀者不會看見半行 ack。
                tmp = path.with_suffix(".adopting")
                write_text(tmp, text)
                tmp.replace(path)
    make_dir(new)
    if (old / "scope.conf").exists():
        (old / "scope.conf").rename(new / "scope.conf")
    for path in items:
        if path in renewed:
            importlib.import_module("agent-runs").atomic(new / path.name, renewed[path])
            path.unlink()
        else:
            path.rename(new / path.name)
    moved = [p.name for p in items]
    old_panes = read_panes(old / "panes.tsv")
    if old_panes:
        rows = {r[0]: r for r in read_panes(new / "panes.tsv")}
        rows.update({r[0]: r for r in old_panes})
        write_panes(new / "panes.tsv", list(rows.values()))
        write_panes(old / "panes.tsv", [])
        moved += [r[0] for r in old_panes]
    summary = ", ".join(moved) or "沒有未完成項目"
    if dnd:
        state = dnd.state()
        if state.get("lead_session") == old_id:
            state["lead_session"] = sid
            dnd.save(ROOT / "dnd" / "state.json", state)
            print(f"已轉移勿擾主控：{old_id} → {sid}")
    write_text(old / "HANDOFF.md", f"{dt.datetime.now():{TIME_FMT}} 交接給 {sid}：{summary}\n")
    print(f"已搬到 {new}：{summary}")


def cmd_pane_add(args):
    sid = checked_session(args.session or env_session())
    bd = os.environ.get("BD_BIN", "bd")
    common = subprocess.run(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], capture_output=True, text=True)
    lock_dir = (Path(common.stdout.strip()) if common.returncode == 0 else ROOT.resolve()) / 'lead-owner-locks'
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / hashlib.sha256(args.bead.encode()).hexdigest()).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = subprocess.run([bd, "--readonly", "show", args.bead, "--json"], capture_output=True, text=True, check=True)
        issue = json.loads(result.stdout)[0]
        owner = (issue.get("metadata") or {}).get("lead_session")
        if not owner:
            subprocess.run([bd, "update", args.bead, "--set-metadata", "lead_session=" + sid], check=True)
        elif owner != sid:
            print(f"⚠ {args.bead} 的 lead_session 是 {owner}，與派工主控 {sid} 不同。", file=sys.stderr)
    path = ROOT / "sessions" / sid / "panes.tsv"
    clean = lambda s: re.sub(r"[\t\r\n]+", " ", s or "")
    with panes_lock(path):
        rows = [r for r in read_panes(path) if r[0] != args.pane]
        rows.append([clean(args.pane), clean(args.save), clean(args.bead), dt.datetime.now().astimezone().isoformat(timespec="seconds"), clean(args.note)])
        write_panes(path, rows)
    print(f"已登記 {args.pane} → {path}")
    reminder = importlib.import_module("claude-wake").reminder(path.parent.name)
    if reminder:
        print(reminder)


def cmd_pane_rm(args):
    path = ROOT / "sessions" / checked_session(args.session or env_session()) / "panes.tsv"
    with panes_lock(path):
        rows = read_panes(path)
        write_panes(path, [r for r in rows if r[0] != args.pane])
    print(f"{'已刪' if any(r[0] == args.pane for r in rows) else '本來就沒有'} {args.pane}")


def pane_autoclose_enabled():
    value = os.environ.get("PANE_AUTOCLOSE")
    if value is None:
        config = ROOT / "fallback.conf"
        if config.is_file():
            for line in config.read_text().splitlines():
                match = re.fullmatch(r"\s*PANE_AUTOCLOSE\s*=\s*([01])\s*(?:#.*)?", line)
                if match:
                    value = match.group(1)
    return value != "0"


def cmd_pane_record_session(args):
    if not pane_autoclose_enabled():
        return
    sid = checked_session(args.session or env_session())
    rows = read_panes(ROOT / "sessions" / sid / "panes.tsv")
    row = next((r for r in rows if r[0] == args.pane), None)
    if not row or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", row[2]):
        return
    try:
        agent = json.loads(sys.stdin.read() if args.agent_stdin else run_out(HERDR, "agent", "get", args.pane))["result"]["agent"]
        session = (agent.get("agent_session") or {}).get("value")
        harness = agent.get("agent")
        if agent.get("pane_id") != args.pane or harness not in RESUME_ARGS or not session or not re.fullmatch(UUID_RE, session):
            return
        cwd = Path(agent["cwd"]).resolve(strict=True)
        top = run_out("git", "-C", str(cwd), "rev-parse", "--show-toplevel")
        if not top:
            return
        folder = Path(top.strip()) / "docs" / "records" / row[2]
        if not folder.is_dir():
            folder = Path.cwd() / "docs" / "records" / row[2]
        if not folder.is_dir():
            return
        record = folder / "agent-sessions.tsv"
        resume = RESUME_ARGS[harness] + session
        with record.open("a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            lines = f.read().splitlines()
            if any(len(parts := line.split("\t")) >= 7 and parts[1] == "dispatched" and parts[4] == session and parts[6] == args.pane for line in lines):
                print("SESSION_RECORDED")
                return
            if not lines:
                f.write("time\tevent\tname\tharness\tsession\tcwd\tpane\tdone\tresume\n")
            f.write("\t".join([dt.datetime.now().astimezone().isoformat(timespec="seconds"), "dispatched", agent.get("name") or "", harness, session, str(cwd), args.pane, "", resume]) + "\n")
            print("SESSION_RECORDED")
    except (OSError, ValueError, KeyError, TypeError):
        return


def delivered_after(repo, path, registered):
    """交件檔沒附時間時，用檔案本身判斷它是不是 registered 之後交的。照順序判斷：
    寫入時間不晚於 registered 回 False，有沒有提交都一樣；寫入較晚但還沒進 HEAD 回 None，沒有判定；
    進了 HEAD 而 registered 之後沒有提交回 False，git 逾時或失敗也算這一種；其餘回 True。"""
    if dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone() <= registered:
        return False
    rel = str(path.relative_to(repo))
    if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", "HEAD:" + rel], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        return None
    # ponytail: --since 只為了不翻完整個歷史。提交時間倒序時查不到；這個檔最後一次提交離現在超過兩週左右，
    # 翻到它會超過 run_out 的 2 秒。兩種都當成舊的，結果是不關；pane 一直留著的話，每次檢查每份各等 2 秒，
    # 4 份就用完 herdr-watch-guard 的 8 秒。要解就不靠提交時間認輪次（acme-arch-ww1od.4）。
    committed = run_out("git", "-C", str(repo), "log", "-1", "--format=%cI", "--since=" + registered.isoformat(timespec="seconds"), "--", rel)
    try:
        return dt.datetime.fromisoformat((committed or "").strip()) > registered
    except ValueError:
        return False


def cmd_pane_close_delivered(args):
    if not pane_autoclose_enabled():
        return
    sid = checked_session(args.session or env_session())
    path = ROOT / "sessions" / sid / "panes.tsv"
    rows = read_panes(path)
    selected = [r for r in rows if not args.pane or r[0] == args.pane]
    if args.pane and not selected:
        print(f"PANE_KEPT pane={args.pane} reason=not_registered")
    for row in selected:
        pane, _, bead, added, _ = row
        def kept(reason):
            print(f"PANE_KEPT pane={pane} reason={reason}")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", bead):
            kept("missing_bead"); continue
        try:
            result = subprocess.run([HERDR, "agent", "get", pane], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            kept("herdr_query_failed"); continue
        if result.returncode:
            listing = run_out(HERDR, "pane", "list")
            try:
                panes = json.loads(listing)["result"]["panes"]
                if not isinstance(panes, list) or any(not isinstance(item, dict) or not item.get("pane_id") for item in panes):
                    raise ValueError("invalid pane list")
                if any(item["pane_id"] == pane for item in panes):
                    kept("herdr_query_failed"); continue
                if args.apply:
                    with panes_lock(path):
                        write_panes(path, [r for r in read_panes(path) if r != row])
                print(f"PANE_GONE pane={pane}")
            except TimeoutError:
                kept("lock_timeout")
            except (TypeError, ValueError, KeyError):
                kept("herdr_query_failed")
            continue
        try:
            agent = json.loads(result.stdout)["result"]["agent"]
            if agent["pane_id"] != pane:
                raise ValueError("pane mismatch")
            if agent.get("agent_status") not in ("idle", "done"):
                kept("not_idle_or_done"); continue
            harness = agent.get("agent")
            session = (agent.get("agent_session") or {}).get("value")
            cwd = Path(agent["cwd"]).resolve(strict=True)
            if session == sid:
                kept("own_session"); continue
            if harness not in RESUME_ARGS or not session or not re.fullmatch(UUID_RE, session):
                kept("missing_session_or_unsupported_harness"); continue
            registered = dt.datetime.fromisoformat(added)
            if registered.tzinfo is None:
                registered = registered.astimezone()
                registered += dt.timedelta(minutes=1) - dt.timedelta(microseconds=1)
            candidates = []
            for base in (cwd, Path.cwd()):
                top = run_out("git", "-C", str(base), "rev-parse", "--show-toplevel")
                if top:
                    repo = Path(top.strip()).resolve()
                    folder = repo / "docs" / "records" / bead
                    candidates.extend((repo, f) for f in sorted(folder.glob("*.done")))
                    if (folder / ".done").is_file():
                        candidates.append((repo, folder / ".done"))
            chosen = None
            matched = []
            for repo, done in dict.fromkeys(candidates):  # 代理和呼叫者在同一個 repo、或沒有檔名的 .done，同一份會列兩次
                try:
                    values = dict(line.split("=", 1) for line in done.read_text().splitlines() if "=" in line)
                    if values.get("pane") == pane:
                        # 第 4 格：True 是這一輪的；False 是舊的，別的 repo 的同一份跟著算舊；None 沒有判定（有寫 time=，或還沒提交）
                        matched.append((repo, done, values, None if "time" in values else delivered_after(repo, done, registered)))
                except (OSError, UnicodeError, ValueError):
                    continue
            # 同一份完成檔（相對路徑相同）在任何一個看得到的 repo 是舊的，就整份算舊：上一輪的交件被 cherry-pick、
            # 或複製到另一個工作樹再提交時，那一份的寫入與提交時間都是新的。
            # ponytail: 舊的那一份要在某個看得到的 repo 被判成 False 才擋得住（搬走了、或沒提交又被碰過就分不出來），
            # 同名報告也不跨 repo 比；擋不住的結果是早關。要根治就在 pane-add 記下這一輪的完成檔路徑（acme-arch-ww1od.4）。
            stale = {done.relative_to(repo) for repo, done, _, recent in matched if recent is False}
            for repo, done, values, recent in matched:
                try:
                    if "time" in values:
                        finished = dt.datetime.fromisoformat(values["time"])
                        if finished.tzinfo is None or finished <= registered:
                            continue
                    elif recent is not True or done.relative_to(repo) in stale:
                        continue
                    if "report" in values:
                        report = (repo / values["report"]).resolve(strict=True)
                    else:
                        # 同名的 .md 是工具猜的：上一輪的報告、指到別份已提交檔案的連結都可能同名。所以看這個路徑本身，
                        # 不像 report= 那樣 resolve()，而且它也要是這一輪寫入並提交的。
                        report = done.with_suffix(".md")
                        if report.is_symlink() or not report.is_file() or not delivered_after(repo, report, registered):
                            continue
                    if not report.is_relative_to(repo / "docs" / "records" / bead):
                        continue
                except (OSError, ValueError):
                    continue
                for f in (done, report):
                    rel = f.relative_to(repo)
                    if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", "HEAD:" + str(rel)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
                        break
                    # --no-optional-locks：共用工作目錄裡不佔 index.lock，別的 session 同時 git add、commit 才不會失敗
                    status = subprocess.run(["git", "-C", str(repo), "--no-optional-locks", "status", "--porcelain", "--", str(rel)], capture_output=True, text=True)
                    if status.returncode or status.stdout:
                        break
                else:
                    chosen = (repo, done); break
            if not chosen:
                kept("no_committed_recent_delivery" if matched else "no_matching_done"); continue
            repo, done = chosen
            resume = RESUME_ARGS[harness] + session
            if not args.apply:
                print(f"PANE_READY pane={pane} bead={bead} harness={harness} session={session} resume={shlex.quote(resume)}")
                continue
            with panes_lock(path):
                current = json.loads(run_out(HERDR, "agent", "get", pane))["result"]["agent"]
                if row not in read_panes(path) or current.get("pane_id") != pane or current.get("agent_status") not in ("idle", "done") or (current.get("agent_session") or {}).get("value") != session:
                    kept("changed_before_close"); continue
                record = repo / "docs" / "records" / bead / "agent-sessions.tsv"
                close = subprocess.run([HERDR, "pane", "close", pane], capture_output=True, text=True, timeout=5)
                if close.returncode:
                    kept("close_failed"); continue
                with record.open("a+") as f:
                    fcntl.flock(f, fcntl.LOCK_EX)
                    if f.tell() == 0:
                        f.write("time\tevent\tname\tharness\tsession\tcwd\tpane\tdone\tresume\n")
                    f.write("\t".join([dt.datetime.now().astimezone().isoformat(timespec="seconds"), "closed", agent.get("name") or "", harness, session, str(cwd), pane, str(done.relative_to(repo)), resume]) + "\n")
                    f.flush(); os.fsync(f.fileno())
                rows = [r for r in read_panes(path) if r != row]
                write_panes(path, rows)
            print(f"PANE_CLOSED pane={pane} bead={bead} harness={harness} session={session} resume={shlex.quote(resume)}")
        except TimeoutError:
            kept("lock_timeout")
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            kept("invalid_or_unavailable_data")


def with_uid(meta, text, scope, renew_from=None):
    uid = meta.get("watch_uid") or uuid.uuid4().hex
    if not re.fullmatch(r"[0-9a-f]{32}", uid):
        sys.exit("watch_uid 格式無效")
    if renew_from:
        uid = uuid.uuid4().hex
    command = meta.get("command", "")
    marker = f"watch-uid={scope}:{uid}"
    previous = f"watch-uid={renew_from}:{meta.get('watch_uid')}" if renew_from else marker
    if not command:
        sys.exit("登記缺 command")
    if "watch-uid=" in command:
        if not command.endswith(" # " + previous):
            sys.exit("命令已有其他 UID 標記，停止以免誤認程序")
        command = command[:-len(previous)] + marker
    else:
        command += " # " + marker
    text = re.sub(r"(?m)^command:.*$", lambda _: "command: " + command, text, count=1)
    if "watch_uid" in meta:
        return re.sub(r"(?m)^watch_uid:.*$", "watch_uid: " + uid, text, count=1)
    return text.replace("---\n", "---\nwatch_uid: " + uid + "\n", 1)


def cmd_process(args):
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z_.-]*", args.name):
        sys.exit("項目名稱不合法")
    scope = "global" if args.global_scope else checked_session(args.session or env_session())
    folder = ROOT / "global" if args.global_scope else ROOT / "sessions" / scope
    path = folder / (args.name + ".md")
    if args.cmd == "process-add":
        if path.exists():
            sys.exit("已有同名登記；補 UID 請用 process-uid")
        meta = dict(name=args.name, kind="process", status="active", start=f"{dt.datetime.now():{TIME_FMT}}",
                    end=args.end or "", running_check=args.running_check or "", command=args.command,
                    cwd=args.cwd, notify=args.notify or "")
        if any("\n" in value or "\r" in value for value in meta.values()):
            sys.exit("登記欄位只接受單行")
        if args.end:
            try:
                dt.datetime.strptime(args.end, TIME_FMT)
            except ValueError:
                sys.exit(f"end 必須是 {TIME_FMT}")
        text = "---\n" + "".join(f"{key}: {value}\n" for key, value in meta.items()) + "---\n"
    else:
        item = read_item(path) if path.is_file() else None
        if not item or item[0].get("kind") != "process":
            sys.exit("找不到 process 登記")
        meta, text = item
    text = with_uid(meta, text, scope)
    if not path.exists() or path.read_text() != text:
        write_text(path, text)
    print(f"已登記 {path}\n  cwd: {meta.get('cwd', '')}\n  command: {read_item(path)[0]['command']}\n只更新登記，不啟動程序；先查原監看結束原因再掛回。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("--session"); p.set_defaults(func=cmd_list)
    p = sub.add_parser("sessions"); p.set_defaults(func=cmd_sessions)
    p = sub.add_parser("adopt"); p.add_argument("--from", dest="old", required=True); p.add_argument("--session"); p.set_defaults(func=cmd_adopt)
    p = sub.add_parser("pane-add"); p.add_argument("pane"); p.add_argument("--save", required=True); p.add_argument("--bead", required=True)
    p.add_argument("--note"); p.add_argument("--session"); p.set_defaults(func=cmd_pane_add)
    p = sub.add_parser("pane-rm"); p.add_argument("pane"); p.add_argument("--session"); p.set_defaults(func=cmd_pane_rm)
    p = sub.add_parser("pane-record-session"); p.add_argument("pane"); p.add_argument("--session"); p.add_argument("--agent-stdin", action="store_true"); p.set_defaults(func=cmd_pane_record_session)
    p = sub.add_parser("pane-close-delivered"); p.add_argument("pane", nargs="?"); p.add_argument("--session"); p.add_argument("--apply", action="store_true"); p.set_defaults(func=cmd_pane_close_delivered)
    for command in ("process-add", "process-uid"):
        p = sub.add_parser(command); p.add_argument("name")
        scope = p.add_mutually_exclusive_group()
        scope.add_argument("--session"); scope.add_argument("--global", dest="global_scope", action="store_true")
        if command == "process-add":
            p.add_argument("--command", required=True); p.add_argument("--cwd", required=True)
            p.add_argument("--end"); p.add_argument("--running-check"); p.add_argument("--notify", choices=("self",))
        p.set_defaults(func=cmd_process)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
