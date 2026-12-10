"""代理登記簿。uv run --python 3.14 --no-project python agent-runs.py --help。
只記 id／狀態，不記簡報；hook 永遠 exit 0，錯誤記有限長度的訊息與來源。格式見 docs/agents/agent-lifecycle.md。
"""
import argparse
import datetime as dt
import fcntl
import functools
import json
import importlib
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

UTC = dt.timezone.utc


def now():
    return dt.datetime.now(UTC).isoformat()


def stamp(value):
    return dt.datetime.fromisoformat(value).astimezone(UTC)


@functools.lru_cache(maxsize=1)
def root():
    if os.environ.get("BACKGROUND_TASK_ROOT"):
        return Path(os.environ["BACKGROUND_TASK_ROOT"])
    here = Path.cwd()
    for parent in (here, *here.parents):
        git = parent / '.git'
        if not git.exists() and not git.is_symlink():
            continue
        try:
            if git.is_dir():
                return parent / '.background-task'
            line = git.read_text().strip()
            if not line.startswith('gitdir: ') or not line[8:] or '\n' in line:
                break
            gitdir = (parent / line[8:]).resolve(strict=True)
            value = (gitdir / 'commondir').read_text().strip()
            if not value or '\n' in value:
                break
            common = (gitdir / value).resolve(strict=True)
            if common.name == '.git' and common.is_dir():
                return common.parent / '.background-task'
        except (OSError, UnicodeError, ValueError, RuntimeError):
            pass
        break
    return next((p / ".background-task" for p in (here, *here.parents)
                 if (p / ".background-task").is_dir()), here / ".background-task")


def session(value=None):
    value = value or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_COMPANION_SESSION_ID")
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", value):
        raise ValueError("session id 不合法")
    return value


def mkdir(path):
    path.mkdir(parents=True, exist_ok=True)
    for p in (path, *path.parents):
        if not p.is_relative_to(root()):
            break
        if p.stat().st_uid == os.getuid():
            p.chmod(0o2775)


def pid_start(pid):
    try:
        return Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, ValueError, IndexError, TypeError):
        return None


def alive(row):
    pid = row.get("harness_pid")
    return not pid or bool(row.get("harness_pid_start") and pid_start(pid) == row["harness_pid_start"])


def append(sid, ev, **fields):
    path = root() / "runs" / (session(sid) + ".jsonl")
    mkdir(path.parent)
    data = (json.dumps(dict(v=1, ev=ev, ts=now(), session_id=sid, **fields), ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    if len(data) > 4000:
        raise ValueError("event 超過 4000 bytes")
    for _ in range(4):  # 初次開檔後最多重開三次。
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o664)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            opened = os.fstat(fd)
            try:
                current = os.stat(path)
            except FileNotFoundError:
                continue
            if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
                continue
            if opened.st_uid == os.getuid():
                os.fchmod(fd, 0o664)
            if os.write(fd, data) != len(data):
                raise OSError("short write")
            return
        finally:
            os.close(fd)
    raise OSError("事件檔持續變動，無法安全追加")


def events(sid=None):
    paths = [root() / "runs" / (session(sid) + ".jsonl")] if sid else sorted((root() / "runs").glob("*.jsonl"))
    rows, bad = [], 0
    for path in paths:
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
                if row.get("v") != 1 or row.get("ev") not in {"run_start", "run_link", "run_end", "session_start", "session_end", "session_activity", "session_stop"}:
                    raise ValueError("event")
                session(row["session_id"])
                stamp(row["ts"])
                rows.append(row)
            except (ValueError, AttributeError, KeyError, TypeError):
                bad += 1
    return rows, bad


def sessions(sid=None):
    result = {}
    for ev in events(sid)[0]:
        key = ev["session_id"]
        if ev["ev"] == "session_start":
            result[key] = dict(ev, active=True, last_activity=ev["ts"])
        elif key in result:
            if ev["ev"] == "session_stop":
                result[key]["last_stop"] = ev["ts"]
            result[key]["last_activity"] = ev["ts"]
            if ev["ev"] == "session_end":
                result[key]["active"] = False
    return result


def list_runs(sid=None, stale_hours=6, panes=True):
    rows, bad = events(sid)
    runs, links, ends = {}, {}, {}
    for ev in rows:
        key = (ev["session_id"], ev.get("run_id"))
        kind = ev["ev"]
        if kind == "run_link":
            links[key] = {k: ev[k] for k in ("task_ids", "marker") if k in ev}
            if key in runs:
                runs[key].update(links[key])
        elif kind == "run_start":
            first = runs.get(key, {}).get("started_at", ev["ts"])
            runs[key] = dict(harness=ev.get("harness", "manual"), session_id=key[0], kind=ev.get("kind", "subagent"),
                             run_id=key[1], parent_run_id=ev.get("parent_run_id"), agent_type=ev.get("agent_type", ""),
                             agent_path=ev.get("agent_path", ""), task_ids=ev.get("task_ids", []), marker=ev.get("marker", "pending"),
                             state="running", started_at=first, reopened_at=ev["ts"] if first != ev["ts"] else None,
                             ended_at=None, end_status=None, harness_pid=ev.get("harness_pid"), harness_pid_start=ev.get("harness_pid_start"))
            runs[key].update(links.get(key, {}))
        elif kind == "run_end" and key in runs:
            runs[key].update(state="ended", ended_at=ev["ts"], end_status=ev.get("status", "completed"))
        elif kind == "session_end":
            ends[key[0]] = ev["ts"]
    for row in runs.values():
        start = row["reopened_at"] or row["started_at"]
        if row["state"] == "running":
            ended = ends.get(row["session_id"])
            if ended and stamp(ended) >= stamp(start):
                row.update(state="ended", ended_at=ended, end_status="session_ended")
            elif not alive(row):
                row.update(state="ended", ended_at=now(), end_status="lost")
        row["stale"] = row["state"] == "running" and (dt.datetime.now(UTC) - stamp(start)).total_seconds() > stale_hours * 3600
        row["opt_in"] = (root() / "sessions" / row["session_id"] / "scope.conf").is_file()
    if panes:
        folders = [root() / "sessions" / session(sid)] if sid else sorted((root() / "sessions").glob("*"))
        for folder in folders:
            path = folder / "panes.tsv"
            if not path.is_file():
                continue
            for line in path.read_text().splitlines():
                cols = line.split("\t")
                if line.startswith("#") or len(cols) < 3 or (folder.name, cols[0]) in runs:
                    continue
                runs[(folder.name, cols[0])] = dict(harness="manual", session_id=folder.name, kind="pane", run_id=cols[0],
                    parent_run_id=None, agent_type="", agent_path="", task_ids=[cols[2]] if cols[2] else [], marker="lens-run" if cols[2] else "absent",
                    state="running", started_at=cols[3] if len(cols) > 3 else None, ended_at=None, end_status=None, stale=False,
                    opt_in=(folder / "scope.conf").is_file())
    return list(runs.values()), bad


def atomic(path, content):
    mkdir(path.parent)
    fd, name = tempfile.mkstemp(prefix=".writing-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), 0o664)
            f.write(content)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def fallback(sid, stale_hours=6, issues=None):
    # 沒有 opt-in 時連提醒狀態檔都不建。
    scope = root() / "sessions" / session(sid) / "scope.conf"
    result = dict(running_count=0, warnings=[], task_ids=[], unknown={})
    if not scope.is_file():
        return result
    rows, bad = list_runs(sid, stale_hours, panes=False)
    rows = [r for r in rows if r["kind"] == "subagent"]
    result["running_count"] = sum(r["state"] == "running" for r in rows)
    result["task_ids"] = sorted({t for r in rows if r["state"] == "running" for t in r["task_ids"]})
    seen_path = root() / "runs" / (sid + ".reported.json")
    try:
        seen = set(json.loads(seen_path.read_text()))
    except (OSError, ValueError):
        seen = set()
    ids = None
    if issues and Path(issues).is_file():
        ids = set()
        for line in Path(issues).read_text().splitlines():
            try:
                ids.add(json.loads(line)["id"])
            except (ValueError, KeyError, TypeError):
                pass
    if bad:
        result["warnings"].append(f"⚠ 登記簿壞行 {bad}")
    for r in rows:
        label = r["run_id"]
        if r["state"] == "running" and r["marker"] == "absent":
            result["warnings"].append(f"⚠ 子代理沒對應任務 {label}")
        if r["stale"]:
            result["warnings"].append(f"⚠ 子代理逾時 {label}")
        if ids is not None:
            for task in r["task_ids"]:
                if task not in ids and r["state"] == "running":
                    result["warnings"].append(f"⚠ id 不存在 {label} {task}")
        key = f'{label}:{r.get("reopened_at") or r["started_at"]}:{r["end_status"]}'
        if r["end_status"] in ("lost", "session_ended") and key not in seen:
            warning = f'⚠ 子代理狀態不明 {label} {r["end_status"]}'
            result["warnings"].append(warning)
            result["unknown"][key] = warning
    return result


def claude_marker(prompt):
    first = prompt.splitlines()[0] if isinstance(prompt, str) and prompt else ""
    match = re.fullmatch(r"lens-run: +(.+)", first)
    if not match:
        return [], "absent"
    text = match[1].split()
    if text == ["none"]:
        return [], "none"
    if text and all(re.fullmatch(r"acme-arch-[a-z0-9]+(?:[.]\d+)*", t) for t in text):
        return list(dict.fromkeys(text)), "lens-run"
    return [], "absent"


def codex_marker(agent_path):
    parts = agent_path.rsplit("/", 1)[-1].split("__")
    ids = []
    for part in parts:
        if part == "lr_none":
            return [], "none"
        match = re.fullmatch(r"lr_([a-z0-9]+(?:_\d+)*)", part)
        if match:
            ids.append("acme-arch-" + match[1].replace("_", "."))
    return list(dict.fromkeys(ids)), "lens-run" if ids else "absent"


def codex_meta(payload):
    # 只讀已知子代理 rollout 的第一行，不讀訊息、不掃使用者資料庫。
    with Path(payload["transcript_path"]).open() as f:
        raw = f.readline(1024 * 1024)
    meta = json.loads(raw)
    if meta.get("type") != "session_meta" or meta["payload"].get("id") != payload["agent_id"]:
        raise ValueError("子代理 session_meta 不相符")
    return meta["payload"]


def harness_pid(harness):
    if harness == "claude-code":
        value = os.environ.get("CLAUDE_PID")
        return int(value) if value and value.isdigit() else None
    # uv／shell 可能夾在中間；共用 app-server 不拿 daemon pid 當主控存活證據。
    # agy 沒有 session 結束事件，登記的 session 靠這個 pid 是否還活著判斷結束。
    binary = "agy" if harness == "agy" else "codex"
    pid = os.getppid()
    for _ in range(12):
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            name = Path(os.fsdecode(cmd[0])).name
            if name == binary:
                return None if b"app-server" in cmd else pid
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
            if pid <= 1:
                break
        except (OSError, ValueError, IndexError):
            break
    return None


def hook(payload, harness):
    sid = session(payload["session_id"])
    event = payload["hook_event_name"]
    pid = harness_pid(harness)
    base = dict(harness=harness, source=event)
    if event == 'Stop' and harness == 'claude-code':
        try:
            importlib.import_module('dnd').stop_reports(payload)
        except (OSError, ValueError, KeyError, TypeError) as error:
            hook_error(error, 'agent-runs:stop-reports', sid)
    if event == "SessionStart":
        append(sid, "session_start", **base, uid=os.getuid(), harness_pid=pid, harness_pid_start=pid_start(pid),
               lead_pane=os.environ.get("HERDR_PANE_ID", ""), workspace=os.environ.get("HERDR_WORKSPACE_ID", ""))
    elif event == "SessionEnd":
        append(sid, "session_end", **base)
    elif event == "UserPromptSubmit":
        inbox = importlib.import_module("inbox")
        if inbox.waiter_enabled(sid):
            inbox.cancel_waiter(sid)
        append(sid, "session_activity", **base)
    elif event == "Stop" and harness == "claude-code" and not payload.get("agent_id"):
        if importlib.import_module("inbox").waiter_enabled(sid):
            append(sid, "session_stop", **base)
    elif event == "SubagentStart" and harness == "codex":
        try:
            meta = codex_meta(payload)
            agent_path = meta["agent_path"]
            tasks, marker = codex_marker(agent_path)
            parent = meta.get("parent_thread_id")
        except (OSError, ValueError, KeyError, TypeError) as error:
            # rollout 尚未可讀仍登記；pending 不是 absent，不冒稱沒填標記。
            hook_error(error, "agent-runs:codex-meta", sid)
            agent_path, tasks, marker, parent = "", [], "pending", None
        append(sid, "run_start", **base, kind="subagent", run_id=payload["agent_id"], agent_type=payload.get("agent_type", ""),
               agent_path=agent_path, parent_run_id=parent if parent != sid else None, marker=marker,
               task_ids=tasks, harness_pid=pid, harness_pid_start=pid_start(pid))
        append(sid, "run_link", **base, run_id=payload["agent_id"], task_ids=tasks, marker=marker)
    elif event == "SubagentStart":
        append(sid, "run_start", **base, kind="subagent", run_id=payload["agent_id"], agent_type=payload.get("agent_type", ""),
               parent_run_id=payload.get("parent_agent_id"), marker="pending", harness_pid=pid, harness_pid_start=pid_start(pid))
    elif event == "SubagentStop":
        append(sid, "run_end", **base, run_id=payload["agent_id"], status="failed" if harness == "codex" and payload.get("last_assistant_message", "").startswith("This agent's turn failed.") else "completed")
    elif event == "PostToolUse":
        tool, inp, response = payload.get("tool_name"), payload.get("tool_input") or {}, payload.get("tool_response") or {}
        if isinstance(response, str):
            response = json.loads(response)
        if tool == "collaborationinterrupt_agent" and inp.get("target"):
            target = inp["target"]
            rows = [r for r in list_runs(sid, panes=False)[0] if r["state"] == "running" and
                    (r["agent_path"] == target or r["agent_path"].endswith("/" + target) or r["run_id"] == target)]
            if len(rows) == 1:
                append(sid, "run_end", **dict(base, source="PostToolUse:collaborationinterrupt_agent"), run_id=rows[0]["run_id"], status="stopped")
            elif len(rows) > 1:
                raise ValueError("interrupt target 不唯一")
        elif tool in ("Agent", "Task") and response.get("agentId"):
            tasks, marker = claude_marker(inp.get("prompt", ""))
            append(sid, "run_link", **dict(base, source="PostToolUse:" + tool), run_id=response["agentId"], task_ids=tasks, marker=marker)
        elif tool == "TaskStop" and inp.get("task_id"):
            append(sid, "run_end", **dict(base, source="PostToolUse:TaskStop"), run_id=inp["task_id"], status="stopped")
    if harness == "claude-code" and event == "SubagentStart" and (root() / "sessions" / sid / "scope.conf").is_file():
        wake = importlib.import_module("claude-wake")
        reminder = wake.reminder(sid, force_running=True)
        if reminder:
            atomic(root() / "sessions" / sid / "claude-wake-rearm.txt", reminder + "\n")
    context(payload, harness)


def context(payload, harness):
    sid, event = session(payload["session_id"]), payload["hook_event_name"]
    if event not in ("SessionStart", "UserPromptSubmit", "Stop"):
        return
    if not (root() / "sessions" / sid / "scope.conf").is_file():
        return
    inbox = importlib.import_module("inbox")
    with inbox.locked(sid, blocking=False) as path:
        if path is None or not inbox.opted_in(sid):
            return
        items = inbox.pending_locked(path)
        text, shown = [], []
        for row in items:
            if event == "SessionStart" or (event == "UserPromptSubmit" and inbox.delivery_due(row)):
                first = row.get("first_warning") or "有待處理項目"
                text.append(f'[自動排程，不是使用者訊息] inbox {row["kind"]} seq={row["seq_written"]}：{first}；讀 {row["path"]}，處理後執行檔頭 ack。')
                shown.append(row)
        if harness == "claude-code" and event in ("SessionStart", "UserPromptSubmit"):
            wake = importlib.import_module("claude-wake")
            monitor = dict(deadline=wake.time.monotonic() + 0.8)
            try:
                reminder = wake.reminder(sid, monitor=monitor)
                if reminder:
                    text.append(reminder)
            except (OSError, ValueError, KeyError, TypeError) as error:
                hook_error(error, "agent-runs:context", sid)
                text.append("⚠ Beads 時間來源或叫醒紀錄讀取失敗，嘗試改用 30 分鐘叫醒；請查 runs/hook-errors.log。")
                try:
                    reminder = wake.reminder(sid, force_running=True, monitor=monitor)
                    if reminder:
                        text.append(reminder)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    hook_error(error, "agent-runs:context-fallback", sid)
                    text.append("⚠ 下次叫醒未安排：30 分鐘叫醒也失敗，請查 runs/hook-errors.log。")
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(text)}}, ensure_ascii=False), flush=True)
            for row in shown:
                data = row if row['kind'] == 'card' else inbox.state(path, row["kind"])
                inbox.mark_presented(path, row["kind"], data, "hook")


def hook_error(error, entry="agent-runs:hook", sid=None):
    try:
        try:
            base = root()
            if not os.environ.get("BACKGROUND_TASK_ROOT") and not base.is_dir():
                base = Path(__file__).resolve().parents[4] / ".background-task"
        except OSError:
            base = Path(__file__).resolve().parents[4] / ".background-task"
        try:
            cwd = os.getcwd()
        except OSError:
            cwd = "<unavailable>"
        path = base / "runs" / "hook-errors.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.parent.stat().st_uid == os.getuid():
            path.parent.chmod(0o2775)
        record = dict(message=" ".join(str(error).splitlines())[:300], entry=entry,
                      session=str(sid or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID") or "")[:8], cwd=cwd)
        fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o664)
        try:
            os.write(fd, f"{now()} {type(error).__name__} {json.dumps(record, ensure_ascii=False)}\n".encode())
            if os.fstat(fd).st_uid == os.getuid():
                os.fchmod(fd, 0o664)
        finally:
            os.close(fd)
    except Exception:
        pass


def validate_archive_path(archive, folder=None):
    expected = archive.parent.resolve() / archive.name
    for path in (archive, folder):
        if path is None:
            continue
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
            raise SystemExit(f"封存停止：{path} 是符號連結或不是目錄")
    if archive.resolve() != expected:
        raise SystemExit(f"封存停止：封存根路徑超出範圍：{archive}")
    if folder is not None and folder.resolve().parent != expected:
        raise SystemExit(f"封存停止：日期目錄超出封存範圍：{folder}")


def prune(ended_days, open_days, archive_days, apply=False, sid=None):
    if any(not 0 <= x < float("inf") for x in (ended_days, open_days, archive_days)):
        raise ValueError("保留天數必須是有限的非負數")
    base = root() / "runs"
    archive = base / "archive"
    destination = archive / dt.date.today().strftime("%Y%m%d")
    validate_archive_path(archive, destination)
    paths = [base / (session(sid) + ".jsonl")] if sid else sorted(base.glob("*.jsonl"))
    counts = dict(已結束=0, 沒收尾=0, 執行中=0, 壞行檔=0)
    candidates = []
    current = dt.datetime.now(UTC)
    for path in paths:
        if not path.exists():
            continue
        try:
            session(path.stem)
        except ValueError:
            print(f"略過不合法檔名：{path.name}", file=sys.stderr)
            continue
        before = path.read_bytes()
        try:
            before.decode("utf-8")
        except UnicodeDecodeError:
            counts["壞行檔"] += 1
            print(f"⚠ {path.name} 壞行含無效 UTF-8，保留", file=sys.stderr)
            continue
        rows, bad = events(path.stem)
        if bad or not rows or any(row["session_id"] != path.stem for row in rows):
            counts["壞行檔"] += 1
            print(f"⚠ {path.name} 壞行 {bad or 1}，保留", file=sys.stderr)
            continue
        runs, _ = list_runs(path.stem, panes=False)
        if any(row["state"] == "running" for row in runs):
            counts["執行中"] += 1
            continue
        ended = next((row["ev"] for row in reversed(rows) if row["ev"] in ("session_start", "session_end")), None) == "session_end"
        category = "已結束" if ended else "沒收尾"
        counts[category] += 1
        scope = root() / "sessions" / path.stem / "scope.conf"
        if scope.is_file():
            continue
        days = ended_days if ended else open_days
        if (current - stamp(rows[-1]["ts"])).total_seconds() > days * 86400:
            candidates.append((path, before, rows[-1]["ts"]))
    orphans = []
    reported_paths = [base / (session(sid) + ".reported.json")] if sid else sorted(base.glob("*.reported.json"))
    for reported in reported_paths:
        name = reported.name.removesuffix(".reported.json")
        try:
            session(name)
            stat = reported.stat()
        except (ValueError, FileNotFoundError):
            continue
        if reported.is_file() and not reported.is_symlink() and not (base / (name + ".jsonl")).exists() and not (root() / "sessions" / name / "scope.conf").is_file() and current.timestamp() - stat.st_mtime > open_days * 86400:
            orphans.append((reported, stat))
    cutoff = dt.date.today() - dt.timedelta(days=archive_days)
    expired = []
    for folder in sorted(archive.glob("*")):
        if not re.fullmatch(r"[0-9]{8}", folder.name):
            continue
        try:
            date = dt.datetime.strptime(folder.name, "%Y%m%d").date()
        except ValueError:
            continue
        if date < cutoff:
            validate_archive_path(archive, folder)
            entries = list(folder.iterdir())
            if any(p.is_symlink() or not p.is_file() or not re.fullmatch(r"[A-Za-z0-9-]{8,64}\.(?:jsonl|reported\.json)", p.name) for p in entries):
                print(f"略過含陌生內容的封存：{folder}", file=sys.stderr)
                continue
            expired.append(folder)
    print("分類：" + "、".join(f"{k} {v}" for k, v in counts.items()))
    for path, _, _ in candidates:
        print(f"封存：{path.name}")
    for path, _ in orphans:
        print(f"封存孤立配對檔：{path.name}")
    for folder in expired:
        print(f"刪除封存：{folder}")
    print(f"候選{'（套用前）' if apply else '（預覽）'}：封存 {len(candidates)}，孤立配對檔 {len(orphans)}，刪除封存目錄 {len(expired)}")
    if not apply:
        return
    for path, before, last_ts in candidates:
        try:
            fd = os.open(path, os.O_RDONLY)
        except FileNotFoundError:
            print(f"略過已消失：{path.name}", file=sys.stderr)
            continue
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(f"略過鎖定中：{path.name}", file=sys.stderr)
                continue
            try:
                opened, current_path = os.fstat(fd), os.stat(path)
            except FileNotFoundError:
                print(f"略過已消失：{path.name}", file=sys.stderr)
                continue
            if (opened.st_dev, opened.st_ino) != (current_path.st_dev, current_path.st_ino) or path.read_bytes() != before:
                print(f"略過已變更：{path.name}", file=sys.stderr)
                continue
            rows, bad = events(path.stem)
            if bad or not rows or rows[-1]["ts"] != last_ts or path.read_bytes() != before:
                print(f"略過已變更：{path.name}", file=sys.stderr)
                continue
            reported = path.with_suffix(".reported.json")
            if os.path.lexists(destination / path.name) or os.path.lexists(destination / reported.name):
                print(f"略過目的地已存在：{path.name}", file=sys.stderr)
                continue
            validate_archive_path(archive, destination)
            mkdir(destination)
            validate_archive_path(archive, destination)
            if (root() / "sessions" / path.stem / "scope.conf").is_file():
                print(f"略過有 scope 的 session：{path.name}", file=sys.stderr)
                continue
            path.rename(destination / path.name)
            if reported.exists():
                validate_archive_path(archive, destination)
                reported.rename(destination / reported.name)
        finally:
            os.close(fd)
    for reported, previous in orphans:
        name = reported.name.removesuffix(".reported.json")
        try:
            current_stat = reported.stat()
        except FileNotFoundError:
            continue
        if reported.is_symlink() or not reported.is_file() or (current_stat.st_dev, current_stat.st_ino, current_stat.st_mtime_ns) != (previous.st_dev, previous.st_ino, previous.st_mtime_ns) or (base / (name + ".jsonl")).exists() or (root() / "sessions" / name / "scope.conf").is_file():
            print(f"略過已變更的孤立配對檔：{reported.name}", file=sys.stderr)
            continue
        if os.path.lexists(destination / reported.name):
            print(f"略過目的地已存在：{reported.name}", file=sys.stderr)
            continue
        validate_archive_path(archive, destination)
        mkdir(destination)
        validate_archive_path(archive, destination)
        reported.rename(destination / reported.name)
    for folder in expired:
        # 僅清除本登記簿的檔名；不追隨連結，也不刪除陌生內容。
        validate_archive_path(archive, destination)
        validate_archive_path(archive, folder)
        entries = list(folder.iterdir())
        if any(p.is_symlink() or not p.is_file() or not re.fullmatch(r"[A-Za-z0-9-]{8,64}\.(?:jsonl|reported\.json)", p.name) for p in entries):
            print(f"略過含陌生內容的封存：{folder}", file=sys.stderr)
            continue
        for p in entries:
            print(f"刪除：{p}")
        validate_archive_path(archive, destination)
        validate_archive_path(archive, folder)
        for p in entries:
            validate_archive_path(archive, destination)
            validate_archive_path(archive, folder)
            p.unlink()
        validate_archive_path(archive, folder)
        folder.rmdir()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for command in ("start", "end", "list", "prune", "hook", "fallback"):
        p = sub.add_parser(command)
        p.add_argument("--session")
        if command in ("start", "end"):
            p.add_argument("--run-id", required=True)
        if command == "start":
            p.add_argument("--kind", choices=("pane", "process"), required=True)
            p.add_argument("--task", action="append", default=[])
            p.add_argument("--pid", type=int)
        if command == "end":
            p.add_argument("--status", choices=("completed", "failed", "stopped", "session_ended", "lost"), default="completed")
        if command == "list":
            p.add_argument("--running", action="store_true")
            p.add_argument("--json", action="store_true")
        if command == "fallback":
            p.add_argument("--stale-hours", type=float, default=6)
            p.add_argument("--issues")
        if command == "prune":
            p.add_argument("--ended-days", type=float, default=1)
            p.add_argument("--open-days", type=float, default=3)
            p.add_argument("--archive-days", type=float, default=90)
            p.add_argument("--apply", action="store_true")
        if command == "hook":
            p.add_argument("--harness", required=True, choices=("claude-code", "codex", "agy"))
    a = ap.parse_args()
    if a.cmd == "hook":
        payload = json.load(sys.stdin)
        try:
            # agy 經 .agents/hooks/claude-hooks-adapter.py 跑 Claude Code 的設定，命令列寫的是 claude-code。
            hook(payload, "agy" if os.environ.get("ACME_HOOK_HARNESS") == "agy" else a.harness)
        except BaseException as error:
            hook_error(error, "agent-runs:hook", payload.get("session_id") if isinstance(payload, dict) else None)
    elif a.cmd == "start":
        append(session(a.session), "run_start", harness="manual", kind=a.kind, run_id=a.run_id, task_ids=a.task,
               marker="lens-run" if a.task else "none", harness_pid=a.pid, harness_pid_start=pid_start(a.pid))
        reminder = importlib.import_module("claude-wake").reminder(session(a.session))
        if reminder:
            print(reminder)
    elif a.cmd == "end":
        append(session(a.session), "run_end", run_id=a.run_id, status=a.status)
    elif a.cmd == "list":
        rows, bad = list_runs(a.session)
        if bad:
            print(f"⚠ 登記簿壞行 {bad}", file=sys.stderr)
        rows = [r for r in rows if not a.running or r["state"] == "running"]
        print(json.dumps(rows, ensure_ascii=False) if a.json else "\n".join(f'{r["session_id"]} {r["run_id"]} {r["state"]} {r["end_status"] or ""} {" ".join(r["task_ids"])}' for r in rows))
    elif a.cmd == "fallback":
        print(json.dumps(fallback(a.session, a.stale_hours, a.issues), ensure_ascii=False))
    elif a.cmd == "prune":
        prune(a.ended_days, a.open_days, a.archive_days, a.apply, a.session)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "hook":
        try:
            main()
        except BaseException as error:
            hook_error(error)
        sys.exit(0)
    main()
