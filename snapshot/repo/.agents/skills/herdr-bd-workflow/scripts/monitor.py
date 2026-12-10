"""長期監控與即時告警（共用層，只用標準函式庫，不碰 systemd）。
uv run --python 3.14 --no-project python monitor.py --help

兩段式：排程（systemd）跑監控 → 異常寫一行進 alerts/alerts.jsonl → 主控掛 alert.sh（listen）即時收；
沒人標已讀就由 escalate 轉 Discord。原本的 inbox 是排程式收件，這裡不動它。

資料都在 BACKGROUND_TASK_ROOT（沒設就找 .background-task/）：
  monitors/<名稱>.md          登記檔（frontmatter：name command cwd interval|schedule timeout owner_task expires discord fail_alert_after state_dir）
  monitors/state/<名稱>.json  上次執行、連續失敗、到期提醒；可重建
  alerts/alerts.jsonl 與 acks.jsonl、escalated.jsonl  只往後加；reconcile 依保留天數清舊行
  sessions/<sid>/scope.conf   FALLBACK_ALERT_SOURCES="名稱 名稱"（* 全收）＝這個 session 訂閱哪些告警
可調值寫在 fallback.conf：FALLBACK_ALERT_ESCALATE_MIN / POLL_SEC / EXPIRY_WARN_DAYS / RETENTION_DAYS / DISCORD_DNDTOML，見 references/settings.md。

排程轉接層介面（Linux 是 monitor_systemd.py；Mac launchd 之後補同介面的檔，這裡不用改）：
  install(name, exec_argv, interval=None, schedule=None, description="")  安裝或更新並啟用，等冪
  remove(name)                  停用並刪掉自己產生（有標記）的檔，等冪
  installed() -> {name: bool}   標記的登記簿目錄＝目前目錄的已安裝監控與是否在跑（別的目錄的不算自己的）
  foreign() -> [檔名]           名稱像 acme-mon-* 卻沒有標記的檔（只回報不碰）
  elsewhere() -> [說明]         有標記但屬於別的登記簿目錄的檔（status 回報）
  elsewhere_units() -> {名稱: 目錄}  同上；reconcile 看那個目錄的 monitors/<名稱>.md 還在不在，不在就是孤兒
  remove(name, root=None)       root 給別的登記簿目錄時，只刪標記是那個目錄的檔
  unit_paths(name) -> [Path]    這個監控會用到的檔（預覽用）

執行身分：呼叫者本人（execuser），使用者層 systemd；不用 root。轉發 Discord 用 ACME-Ops bot（憑證與頻道讀 dnd.toml 的 [discord]），token 只在記憶體、經 stdin 給 curl，不印。
"""
import argparse
import contextlib
import ctypes
import collections
import datetime as dt
import fcntl
import fnmatch
import importlib
import json
import os
import re
import shutil
import shlex
import subprocess
import struct
import sys
import tempfile
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python -I 不會自動加腳本目錄
runs = importlib.import_module("agent-runs")
inbox = importlib.import_module("inbox")
bt = importlib.import_module("background-task")

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
SOURCE_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
DEFAULTS = dict(FALLBACK_ALERT_ESCALATE_MIN="10", FALLBACK_ALERT_POLL_SEC="3", FALLBACK_ALERT_EXPIRY_WARN_DAYS="3",
                FALLBACK_ALERT_RETENTION_DAYS="30", FALLBACK_ALERT_QUIET_SEC="6", FALLBACK_ALERT_MAX_WAIT_SEC="20",
                FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS="24",
                FALLBACK_ALERT_DISCORD_DNDTOML="")  # 空＝<登記簿目錄>/dnd.toml
UNITS = {"s": 1, "sec": 1, "min": 60, "m": 60, "h": 3600, "d": 86400}
FAIL_ALERT_INTERVAL = dt.timedelta(minutes=60)  # 持續失敗要再次提醒，同時避免每輪告警


# ---------------------------------------------------------------- 基本工具

def now():
    return dt.datetime.now().astimezone()


def iso(t):
    return t.isoformat(timespec="seconds")


def setting(key):
    return inbox.conf("-").get(key) or DEFAULTS[key]


def number(key, kind=int):
    try:
        return kind(setting(key))
    except ValueError:
        return kind(DEFAULTS[key])


def transport():
    return importlib.import_module("monitor_systemd")  # ponytail: 只有 Linux；Mac 加檔後在這裡依平台選


def mon_dir():
    return runs.root() / "monitors"


def need_monitors_dir():
    """登記簿目錄沒有 monitors/ 通常是在錯的目錄跑；停下來，不刪任何東西。"""
    if not mon_dir().is_dir():
        raise ValueError(f"登記簿目錄 {runs.root().resolve()} 沒有 monitors/，可能在錯的目錄；設 BACKGROUND_TASK_ROOT 指到正確的 .background-task 再跑")


def alerts_dir():
    return runs.root() / "alerts"


@contextlib.contextmanager
def locked(path, blocking=True):
    runs.mkdir(path.parent)
    with path.open("a") as lock:
        if os.fstat(lock.fileno()).st_uid == os.getuid():
            os.fchmod(lock.fileno(), 0o664)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        yield True


def log(*args):
    """監控自己的摘要印 stderr（進 journal）；stdout 每行都會被 run 當成告警。"""
    print(*args, file=sys.stderr)


ROWS_CACHE = {}
# listen 是單一程序；未啟動 listen 的 CLI 每次直接讀取，避免狀態跨命令。
LISTEN_CACHE = None
INOTIFY_MASK = 0x00000002 | 0x00000004 | 0x00000008 | 0x00000100 | 0x00000200 | 0x00000040 | 0x00000080 | 0x00000400 | 0x00000800



def rows(path):
    """壞行（寫一半被殺）略過，不讓一行壞掉擋住全部。"""
    out = []
    try:
        st = path.stat()
        signature = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        # ponytail: 同 inode、大小及奈秒時間的改寫會漏讀；寫入走追加或原子替換，若改寫方式改變則改用內容比對。
        if path in ROWS_CACHE and ROWS_CACHE[path][0] == signature:
            return ROWS_CACHE[path][1]
        for line in path.read_text(encoding="utf-8").splitlines():
            with contextlib.suppress(ValueError):
                row = json.loads(line)
                if isinstance(row, dict):
                    out.append(row)
        ROWS_CACHE[path] = (signature, out)
    except FileNotFoundError:
        ROWS_CACHE.pop(path, None)
    return out


def append(path, items):
    """呼叫者持有 alerts/.lock。前一次若被殺在半行，先補換行，壞行只壞自己。"""
    runs.mkdir(path.parent)
    data = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode()
    if path.exists() and path.stat().st_size and path.read_bytes()[-1:] != b"\n":
        data = b"\n" + data
    with path.open("ab") as f:
        if os.fstat(f.fileno()).st_uid == os.getuid():
            os.fchmod(f.fileno(), 0o664)
        f.write(data)


def rewrite(path, items):
    runs.atomic(path, "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))


# ---------------------------------------------------------------- 告警

def add_alerts(source, texts, discord_sent=False, *, target_session=None, event_key=None, manual_delivery=False):
    if not SOURCE_RE.fullmatch(source):
        raise ValueError("source 不合法")
    texts = [t.strip()[:2000] for t in texts if t.strip()]
    if not texts:
        return []
    if target_session is not None:
        target_session = runs.session(target_session)
        if len(texts) != 1:
            raise ValueError("指定主控時每次只寫一則告警")
    if event_key is not None and (not target_session or len(texts) != 1):
        raise ValueError("event_key 需搭配單一主控與告警")
    with locked(alerts_dir() / ".lock"):
        path = alerts_dir() / "alerts.jsonl"
        existing = rows(path)
        if event_key and any(r.get("event_key") == event_key for r in existing):
            return []
        seq = max([r.get("seq", 0) for r in existing] + [0])
        items = [dict(seq=seq + i + 1, at=iso(now()), source=source, text=t, discord_sent=discord_sent) for i, t in enumerate(texts)]
        if manual_delivery:
            for item in items:
                item['manual_delivery'] = True
        if target_session:
            items[0]["target_session"] = target_session
        if event_key:
            items[0]["event_key"] = event_key
        append(path, items)
    return items


def subscribed(sid, source):
    sources = shlex.split(inbox.conf(sid, inherit_env=False).get("FALLBACK_ALERT_SOURCES", ""))
    # ponytail: fnmatch patterns so per-run sources like release-<hash>-<time> can be subscribed as release-*.
    return any(fnmatch.fnmatchcase(source, s) for s in sources)


def subscribers(source):
    base = runs.root() / "sessions"
    return [p.parent.name for p in sorted(base.glob("*/scope.conf")) if subscribed(p.parent.name, source)]


def normally_receives(sid, row):
    return row.get("target_session") == sid if row.get("target_session") else subscribed(sid, row["source"])


def handoff(row, done, current, minutes, hours, start=None):
    if row["seq"] in done:
        return False
    try:
        age = current - (start if start is not None else dt.datetime.fromisoformat(row["at"]))
    except (KeyError, ValueError, TypeError):
        return False
    return dt.timedelta(minutes=minutes) <= age <= dt.timedelta(hours=hours)


def unread(sid):
    sources = None

    def receives_source(source):
        nonlocal sources
        if sources is None:
            sources = shlex.split(inbox.conf(sid, inherit_env=False).get("FALLBACK_ALERT_SOURCES", ""))
        return any(fnmatch.fnmatchcase(source, s) for s in sources)

    acks = rows(alerts_dir() / "acks.jsonl")
    done = {a["seq"] for a in acks if a.get("session") == sid}
    others_acks = [a for a in acks if not a.get("patrol") or a.get("session") == sid]
    anyone = {a.get("seq") for a in others_acks}
    first_ack = {}
    for ack in others_acks:
        with contextlib.suppress(KeyError, ValueError, TypeError):
            at = dt.datetime.fromisoformat(ack["at"])
            seq = ack["seq"]
            if seq not in first_ack or at < first_ack[seq]:
                first_ack[seq] = at
    eligible = (runs.root() / "sessions" / sid / "scope.conf").is_file()
    current, minutes, hours = now(), number("FALLBACK_ALERT_ESCALATE_MIN"), number("FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS")
    history = rows(alerts_dir() / "alerts.jsonl")
    starts = patrol_view(history)[1]
    return [r for r in history if r["seq"] not in done and
            not (r["seq"] in first_ack and handoff(r, set(), first_ack[r["seq"]], minutes, hours, starts.get(r["seq"]))) and
            ((r.get("target_session") == sid if r.get("target_session") else receives_source(r["source"]))
             or (eligible and handoff(r, anyone, current, minutes, hours, starts.get(r["seq"]))))]



def patrol_settings(sid):
    """四個鍵只讀個別 scope；不得繼承 fallback 或環境。"""
    values = {}
    path = runs.root() / "sessions" / sid / "scope.conf"
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"\s*(FALLBACK_ALERT_(?:REPEAT_CAP|PATROL_MIN|ALWAYS_WAKE|PATROL_PATTERNS))=(.*)", line)
        if match:
            values[match[1]] = match[2]
    cap = int(" ".join(shlex.split(values.get("FALLBACK_ALERT_REPEAT_CAP", "0"), comments=True)))
    if cap == 0:
        return 0, 60, [], []
    values = {key: " ".join(shlex.split(value, comments=True)) for key, value in values.items()}
    minutes = int(values.get("FALLBACK_ALERT_PATROL_MIN", "60"))
    if cap < 0 or minutes <= 0:
        raise ValueError("巡檢設定不合法")
    return cap, minutes, shlex.split(values.get("FALLBACK_ALERT_ALWAYS_WAKE", "")), shlex.split(values.get("FALLBACK_ALERT_PATROL_PATTERNS", ""))


def alert_shape(text):
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?:/\d+)?\b", "<ip>", text)
    text = re.sub(r"\b[0-9a-f:]{6,}(?:/\d+)?\b", "<ip6>", text)
    text = re.sub(r"host='[^']*'", "host=<h>", text)
    text = re.sub(r"country='[^']*'", "country=<c>", text)
    text = re.sub(r"referer_host='[^']*'", "referer_host=<r>", text)
    text = re.sub(r"[\w.-]+\.(?:com|tw|net|shop|store|io|co|cloud|org|me|asia|cc|xyz)(?:\.tw)?\b", "<dom>", text)
    return re.sub(r"\d+", "N", text)


def patrol_levels(sid, history, *, strict=False, settings=None):
    """依 seq 的歷史告警判斷，任何分級錯誤都叫醒。"""
    try:
        cap, _, always, patterns = settings if settings is not None else patrol_settings(sid)
        if not cap:
            return {}
        counts = collections.defaultdict(collections.deque)
        levels = {}
        for row in sorted((r for r in history if isinstance(r.get("seq"), int)), key=lambda r: r["seq"]):
            try:
                source, text = row["source"], row["text"]
                stamp = dt.datetime.fromisoformat(row["at"])
                key = (source, alert_shape(text))
                queue = counts[key]
                while queue and stamp - queue[0] > dt.timedelta(minutes=60):
                    queue.popleft()
                levels[row["seq"]] = source not in always and (any(pattern in source or pattern in text for pattern in patterns)
                                     or (cap > 0 and len(queue) >= cap))
                queue.append(stamp)
            except Exception:
                if strict:
                    raise
                levels[row.get("seq")] = False
        return levels
    except Exception:
        if strict:
            raise
        return {}



def handoff_starts(history):
    """只記有巡檢訂閱者的起點；單一 session 出錯不影響其他 session。"""
    starts = {}
    for scope in sorted((runs.root() / "sessions").glob("*/scope.conf")):
        try:
            sid = scope.parent.name
            cap, minutes, _, _ = patrol_settings(sid)
            if not cap:
                continue
            levels = patrol_levels(sid, history)
            sources = shlex.split(inbox.conf(sid, inherit_env=False).get("FALLBACK_ALERT_SOURCES", ""))
            for row in history:
                try:
                    if not levels.get(row["seq"], False):
                        continue
                    if row.get("target_session"):
                        receives = row["target_session"] == sid
                    else:
                        receives = any(fnmatch.fnmatchcase(row["source"], s) for s in sources)
                    if receives:
                        start = dt.datetime.fromisoformat(row["at"]) + dt.timedelta(minutes=minutes)
                        seq = row["seq"]
                        if seq not in starts or start < starts[seq]:
                            starts[seq] = start
                except (KeyError, ValueError, TypeError, OverflowError):
                    continue
        except Exception:
            continue
    return starts


def listen_cache_open():
    """監聽 scope 的變動；不支援時退回逐輪讀取，確保即時看到變更。"""
    state = {"fd": -1, "watch": {}, "files": {}, "configs": {}, "version": 0, "view": None}
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        state.update(fd=fd, libc=libc)
        listen_cache_refresh(state)
    except Exception:
        if state["fd"] >= 0:
            os.close(state["fd"])
        state["fd"] = -1
    return state


def listen_cache_refresh(state):
    root = runs.root()
    sessions = root / "sessions"
    scopes = sorted(sessions.glob("*/scope.conf"))
    watched = [root, sessions] + [p for p in sessions.iterdir() if p.is_dir()]
    state["watch"] = {}
    for directory in watched:
        wd = state["libc"].inotify_add_watch(state["fd"], os.fsencode(directory), INOTIFY_MASK)
        if wd < 0:
            raise OSError(ctypes.get_errno(), "inotify_add_watch")
        state["watch"][wd] = directory
    files, configs = {}, {}
    fallback = root / "fallback.conf"
    try:
        st = fallback.stat()
        fallback_signature = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    except FileNotFoundError:
        fallback_signature = None
    for scope in scopes:
        st = scope.stat()
        signature = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, fallback_signature)
        cached = state["files"].get(scope)
        if cached and cached[0] == signature:
            entry = cached
        else:
            try:
                settings = patrol_settings(scope.parent.name)
                sources = (shlex.split(inbox.conf(scope.parent.name, inherit_env=False).get("FALLBACK_ALERT_SOURCES", ""))
                           if settings[0] else [])
                entry = (signature, settings, sources)
            except Exception:
                entry = (signature, None, [])
        files[scope] = entry
        if entry[1] and entry[1][0]:
            configs[scope.parent.name] = (entry[1], entry[2])
    state.update(files=files, configs=configs, version=state["version"] + 1, view=None)


def listen_cache_check(state):
    if state["fd"] < 0:
        state["view"] = None
        return
    try:
        # 一輪只做一次非阻塞讀取；事件佇列溢出也會觸發完整重新讀取。
        data = os.read(state["fd"], 65536)
    except BlockingIOError:
        return
    except OSError:
        os.close(state["fd"])
        state["fd"] = -1
        state["view"] = None
        return
    offset = 0
    changed = False
    root = runs.root()
    while offset + 16 <= len(data):
        wd, mask, _, length = struct.unpack_from("iIII", data, offset)
        name = os.fsdecode(data[offset + 16:offset + 16 + length].split(b"\0", 1)[0])
        offset += 16 + length
        directory = state["watch"].get(wd)
        if (mask & 0x0000C000 or directory is None or not name
                or (directory == root and name in {"fallback.conf", "sessions"})
                or directory == root / "sessions"
                or (directory not in {root, root / "sessions"} and name == "scope.conf")):
            changed = True
    if changed:
        try:
            listen_cache_refresh(state)
        except OSError:
            os.close(state["fd"])
            state["fd"] = -1
            state["view"] = None


def patrol_view(history):
    """同一份歷史在一輪中只分級一次，listen 與 render 共用。"""
    state = LISTEN_CACHE
    if state is None or state["fd"] < 0:
        return {}, handoff_starts(history), {}
    view = state["view"]
    if view is not None and view[0] is history:
        return view[1]
    levels_by_sid, starts = {}, {}
    for sid, (settings, sources) in state["configs"].items():
        levels = patrol_levels(sid, history, settings=settings)
        levels_by_sid[sid] = levels
        for row in history:
            try:
                if not levels.get(row["seq"], False):
                    continue
                receives = (row["target_session"] == sid if row.get("target_session")
                            else any(fnmatch.fnmatchcase(row["source"], s) for s in sources))
                if receives:
                    start = dt.datetime.fromisoformat(row["at"]) + dt.timedelta(minutes=settings[1])
                    seq = row["seq"]
                    if seq not in starts or start < starts[seq]:
                        starts[seq] = start
            except (KeyError, ValueError, TypeError, OverflowError):
                continue
    result = (levels_by_sid, starts, state["configs"])
    state["view"] = (history, result)
    return result


def patrol_minutes(sid):
    try:
        return patrol_settings(sid)[1]
    except Exception:
        return 60


def cmd_alert(a):
    if getattr(a, 'manual_on_unknown', False) and not a.push:
        raise ValueError('--manual-on-unknown 需要 --push')
    items = add_alerts(a.source, sys.stdin.read().splitlines(), a.discord_sent, manual_delivery=getattr(a, 'manual_on_unknown', False))
    print(f"寫入 {len(items)} 則告警")
    if not a.push or not items:
        return 0
    try:
        chunks, chunk = [], []
        for item in items:
            if len(item["text"]) > 1900:
                raise ValueError("告警超過 Discord 長度上限")
            if chunk and sum(len(r["text"]) + 1 for r in chunk) + len(item["text"]) > 1900:
                chunks.append(chunk)
                chunk = []
            chunk.append(item)
        if chunk:
            chunks.append(chunk)
        for chunk in chunks:
            send_discord("\n".join(r["text"] for r in chunk))
            with locked(alerts_dir() / ".lock"):
                path = alerts_dir() / "alerts.jsonl"
                seqs = {r["seq"] for r in chunk}
                current = [row.copy() for row in rows(path)]
                for row in current:
                    if row.get("seq") in seqs:
                        row["discord_sent"] = True
                rewrite(path, current)
    except Exception as exc:  # noqa: BLE001 告警已寫入，未送或標記失敗交給 escalate
        print(f"告警已寫入，推送或標記失敗：{type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        return 3
    return 0


def cmd_ack(a):
    sid = runs.session(a.session)
    history = rows(alerts_dir() / "alerts.jsonl")
    known = {r["seq"] for r in history}
    seqs = a.seq
    if a.patrol_through is not None:
        levels = patrol_levels(sid, history)
        seqs = [r["seq"] for r in unread(sid) if r["seq"] <= a.patrol_through and levels.get(r["seq"], False)]
    bad = [s for s in seqs if s not in known]
    if bad:
        raise ValueError(f"告警 seq 不存在：{bad}")
    with locked(alerts_dir() / ".lock"):
        append(alerts_dir() / "acks.jsonl", [dict(seq=s, session=sid, at=iso(now()), **({"patrol": True} if a.patrol_through is not None else {})) for s in seqs])
    print(f"已標已讀：{seqs}")


def render(sid, items):
    if LISTEN_CACHE is not None and LISTEN_CACHE["fd"] >= 0 and LISTEN_CACHE["view"] is not None:
        levels_by_sid, starts, _ = LISTEN_CACHE["view"][1]
        levels = levels_by_sid.get(sid, {})
    else:
        history = rows(alerts_dir() / "alerts.jsonl")
        levels = patrol_levels(sid, history)
        starts = handoff_starts(history)
    patrol = [r for r in items if levels.get(r["seq"], False)]
    shown = [r for r in items if not levels.get(r["seq"], False)][:40]
    seqs = " ".join(str(r["seq"]) for r in shown)
    root = f"BACKGROUND_TASK_ROOT={runs.root().resolve()}"
    others = {x.get("seq") for x in rows(alerts_dir() / "acks.jsonl") if x.get("session") != sid and not x.get("patrol")}  # adopt 換 session 後，舊 session 已處理的要註明
    minutes, hours = number("FALLBACK_ALERT_ESCALATE_MIN"), number("FALLBACK_ALERT_HANDOFF_MAX_AGE_HOURS")
    current = now()
    head = ["[自動告警，不是使用者訊息]"] + [f"#{r['seq']} [{r['at'][11:16]}] {r['source']}：{r['text']}" + ("（已由其他 session 處理）" if r["seq"] in others else f"（超過 {minutes} 分鐘沒人處理，轉給你）" if not normally_receives(sid, r) and handoff(r, others, current, minutes, hours, starts.get(r["seq"])) else "") for r in shown]
    if len(items) - len(patrol) > 40:
        head.append(f"另有 {len(items) - len(patrol) - 40} 則未列出，ack 上面這 {len(shown)} 則後重掛，會顯示其餘")
    if patrol:
        groups = collections.defaultdict(list)
        for row in patrol:
            try:
                groups[(row["source"], alert_shape(row["text"]))].append(row)
            except Exception:
                groups[(row["source"], row["text"])].append(row)
        for (source, shape), group in groups.items():
            times = sorted(r["at"] for r in group)
            head.append(f"巡檢 {source}：{shape}；{len(group)} 則；{times[0]} 至 {times[-1]}；例：" + " / ".join(r["text"] for r in group[:3]))
        head.append(f"巡檢確認 → env {root} uv run --python 3.14 --no-project python {HERE}/monitor.py ack --session {sid} --patrol-through {max(r['seq'] for r in patrol)}")
    if shown:
        head.append(f"處理完 → env {root} uv run --python 3.14 --no-project python {HERE}/monitor.py ack --session {sid} --seq {seqs}；"
                    f"再重掛 → env {root} bash {HERE}/alert.sh {sid}（背景執行）")
    elif patrol:
        head.append(f"再重掛 → env {root} bash {HERE}/alert.sh {sid}（背景執行）")
    return "\n".join(head)


def cmd_listen(a):
    global LISTEN_CACHE
    previous = LISTEN_CACHE
    LISTEN_CACHE = listen_cache_open()
    try:
        return _cmd_listen(a)
    finally:
        if LISTEN_CACHE["fd"] >= 0:
            os.close(LISTEN_CACHE["fd"])
        LISTEN_CACHE = previous


def _cmd_listen(a):
    sid = runs.session(a.session)
    scope = runs.root() / "sessions" / sid / "scope.conf"
    if not scope.is_file():
        print(f"找不到 {scope}：登記簿目錄可能不對（目前看的是 {runs.root().resolve()}）。"
              f"第一次掛要寫 BACKGROUND_TASK_ROOT=<專案根目錄>/.background-task；或這個 session 還沒訂閱告警", file=sys.stderr)
        return 1
    poll = a.poll_sec or number("FALLBACK_ALERT_POLL_SEC", float)
    with locked(alerts_dir() / f".listen-{sid}.lock", blocking=False) as got:
        if not got:
            print("這個 session 已有 listen 在跑，本次結束")
            return
        end = time.monotonic() + a.timeout if a.timeout else None
        quiet = number("FALLBACK_ALERT_QUIET_SEC", float)
        maximum = number("FALLBACK_ALERT_MAX_WAIT_SEC", float)
        if not 0 < quiet <= 3600:
            quiet = float(DEFAULTS["FALLBACK_ALERT_QUIET_SEC"])
        if not 0 < maximum <= 3600:
            maximum = float(DEFAULTS["FALLBACK_ALERT_MAX_WAIT_SEC"])
        if not 0 < poll <= 3600:
            poll = float(DEFAULTS["FALLBACK_ALERT_POLL_SEC"])
        started = changed = None
        seen = set()
        while True:
            listen_cache_check(LISTEN_CACHE)
            items = unread(sid)
            now_mono = time.monotonic()
            if items:
                view = LISTEN_CACHE["view"] if LISTEN_CACHE["fd"] >= 0 else None
                if view is None:
                    history = rows(alerts_dir() / "alerts.jsonl")
                    levels = patrol_levels(sid, history) if LISTEN_CACHE["fd"] < 0 else {}
                    interval = patrol_minutes(sid) if levels else 60
                else:
                    levels_by_sid, _, configs = view[1]
                    levels = levels_by_sid.get(sid, {})
                    interval = configs[sid][0][1] if sid in configs else 60
                wakes = [r for r in items if not levels.get(r["seq"], False)]
                due = [r for r in items if levels.get(r["seq"], False) and now() - dt.datetime.fromisoformat(r["at"]) >= dt.timedelta(minutes=interval)]
                if not wakes and not due:
                    started = changed = None
                    seen = set()
                    if end and now_mono >= end:
                        print("逾時，沒有新告警")
                        return
                    time.sleep(poll)
                    continue
                ids = {item["seq"] for item in wakes or due}
                if started is None:
                    started = changed = now_mono
                elif ids - seen:
                    changed = now_mono
                seen = ids
                if now_mono - changed >= quiet or now_mono - started >= maximum:
                    print(render(sid, items), flush=True)
                    return
                time.sleep(min(poll, quiet - (now_mono - changed), maximum - (now_mono - started)))
                continue
            started = changed = None
            seen = set()
            if end and now_mono >= end:
                print("逾時，沒有新告警")
                return
            time.sleep(poll)


# ---------------------------------------------------------------- Discord 轉發

def discord_target():
    """bot 憑證路徑與頻道 id 讀勿擾工具的 dnd.toml [discord]（同一個真相來源，不另抄）。"""
    path = Path(os.path.expanduser(setting("FALLBACK_ALERT_DISCORD_DNDTOML") or str(runs.root() / "dnd.toml")))
    cfg = tomllib.loads(path.read_text(encoding="utf-8")).get("discord", {})
    channel, cred = str(cfg.get("channel_id", "")), cfg.get("token_credential", "")
    if not re.fullmatch(r"\d{5,25}", channel) or not cred:
        raise RuntimeError(f"{path} 的 [discord] 缺 channel_id 或 token_credential")
    return channel, os.path.expanduser(cred)


def send_discord(text):
    """用 ACME-Ops bot 發到 dnd.toml 的頻道（#acme-ai）。token 只放記憶體：不寫檔、不進參數列、不印。
    ponytail: systemd-creds 是 Linux 專屬，Mac 之後補（解密函式換掉即可）。
    執行檔可用 SYSTEMD_CREDS_BIN／CURL_BIN 覆寫，自測用假的。"""
    channel, cred = discord_target()
    got = subprocess.run([os.environ.get("SYSTEMD_CREDS_BIN", "systemd-creds"), "--user", "decrypt", "--name=discord-bot-token", cred, "-"],
                         capture_output=True, text=True, check=False)
    token = got.stdout.strip()
    if got.returncode != 0 or not re.fullmatch(r"[A-Za-z0-9._-]{20,200}", token):
        raise RuntimeError(f"bot 憑證解密失敗 rc={got.returncode}")  # 不帶 stderr／stdout，避免帶出內容
    with tempfile.TemporaryDirectory(prefix="mon-") as tmp:
        payload = Path(tmp) / "payload.json"
        payload.write_text(json.dumps({"content": text[:1900], "allowed_mentions": {"parse": []}}, ensure_ascii=False), encoding="utf-8")
        # 網址與 Authorization 標頭經 stdin 傳給 curl，不出現在程序參數列
        done = subprocess.run([os.environ.get("CURL_BIN", "curl"), "-sS", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "20",
                               "-H", "Content-Type: application/json", "--data-binary", f"@{payload}", "-K", "-"],
                              input=f'url = "https://discord.com/api/v10/channels/{channel}/messages"\nheader = "Authorization: Bot {token}"\n',
                              capture_output=True, text=True, check=False)
    if done.returncode != 0 or not re.fullmatch(r"2\d\d", done.stdout.strip()):
        raise RuntimeError("Discord 送出失敗：" + (done.stderr or done.stdout).replace(token, "<token>")[:160])


def cmd_escalate(a):
    minutes = number("FALLBACK_ALERT_ESCALATE_MIN")
    # 任何 session 標過已讀就算處理過（intent.md：「沒有 session 標已讀」）；每輪各檔只讀一次
    done = {e.get("seq") for e in rows(alerts_dir() / "escalated.jsonl")} | {x.get("seq") for x in rows(alerts_dir() / "acks.jsonl")}
    due = []
    history = rows(alerts_dir() / "alerts.jsonl")
    starts = handoff_starts(history)
    for r in history:
        if r.get("discord_sent") or r.get("manual_delivery") or r["seq"] in done:
            continue
        start = starts.get(r["seq"]) or dt.datetime.fromisoformat(r["at"])
        if now() - start < dt.timedelta(minutes=minutes):
            continue
        due.append(r)
    chunks, cur = [], []
    for r in due:
        start_at = starts.get(r["seq"])
        display_at = iso(start_at)[11:16] if start_at else r["at"][11:16]
        line = f"⚠ 沒有主控在處理（告警 #{r['seq']}，{display_at} 起超過 {minutes} 分鐘）{r['source']}：{r['text']}"
        if len(line) > 1900:
            suffix = "…（已截斷）"
            line = line[:1900 - len(suffix)] + suffix
        if cur and sum(len(text) + 1 for _, text in cur) + len(line) > 1800:
            chunks.append(cur)
            cur = []
        cur.append((r["seq"], line))
    if cur:
        chunks.append(cur)
    sent = 0
    for chunk in chunks:
        try:
            send_discord("\n".join(line for _, line in chunk))
        except Exception as exc:  # noqa: BLE001 送失敗不標已轉，下一輪重送
            print(f"轉發 Discord 失敗：{type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
            break
        with locked(alerts_dir() / ".lock"):
            append(alerts_dir() / "escalated.jsonl", [dict(seq=s, at=iso(now())) for s, _ in chunk])
        sent += len(chunk)
    log(f"待轉 {len(due)} 則，已轉 {sent} 則")
    return 0 if sent == len(due) else 1


# ---------------------------------------------------------------- 登記檔與狀態

def parse_seconds(text):
    m = re.fullmatch(r"(\d+)\s*(s|sec|min|m|h|d)", text or "")
    if not m or int(m[1]) <= 0:
        raise ValueError(f"interval 不合法：{text!r}（例：10min、1h）")
    return int(m[1]) * UNITS[m[2]]


def load(name):
    if not NAME_RE.fullmatch(name):
        raise ValueError(f"監控名稱不合法：{name!r}")
    path = mon_dir() / f"{name}.md"
    item = bt.read_item(path) if path.is_file() else None
    if not item:
        raise ValueError(f"找不到登記檔或格式不對：{path}")
    meta = item[0]
    if meta.get("name") != name:
        raise ValueError("登記檔 name 與檔名不符")
    if not meta.get("command"):
        raise ValueError("缺 command")
    if bool(meta.get("interval")) == bool(meta.get("schedule")):
        raise ValueError("interval 與 schedule 要二選一")
    if meta.get("interval"):
        meta["interval_sec"] = parse_seconds(meta["interval"])
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta.get("expires", "")):
        raise ValueError("expires 必填，格式 YYYY-MM-DD")
    meta["stale_sec"] = parse_seconds(meta["stale_after"]) if meta.get("stale_after") else (3 * meta["interval_sec"] if meta.get("interval") else 2 * 86400)
    if meta.get("accuracy"):
        parse_seconds(meta["accuracy"])
    meta["expires_date"] = dt.date.fromisoformat(meta["expires"])
    meta["timeout_sec"] = int(meta.get("timeout") or 300)
    meta["fail_after"] = int(meta.get("fail_alert_after") or 3)
    meta["self_discord"] = meta.get("discord", "none") == "self"
    meta["path"] = path
    return meta


def registered():
    return sorted(p.stem for p in mon_dir().glob("*.md"))


def state_path(name):
    return mon_dir() / "state" / f"{name}.json"


def state(name):
    with contextlib.suppress(OSError, ValueError):
        return json.loads(state_path(name).read_text())
    return {}


def save_state(name, st):
    runs.atomic(state_path(name), json.dumps(st, ensure_ascii=False))


def run_load_failed(name, exc):
    """登記檔壞了也不能無聲：累計失敗，達 fail_alert_after 寫一次告警，恢復（load 成功）後歸零。"""
    if not NAME_RE.fullmatch(name):
        raise exc
    path, after = mon_dir() / f"{name}.md", 3
    with contextlib.suppress(OSError, ValueError, TypeError):
        after = int((bt.read_item(path) or ({},))[0].get("fail_alert_after") or 3)
    st = state(name)
    st.update(last_start=iso(now()), last_end=iso(now()), last_rc=2, fails=st.get("fails", 0) + 1)
    if st["fails"] == after:
        add_alerts(name, [f"{name} 登記檔解析失敗：{exc}"], False)
    save_state(name, st)
    raise exc


def cmd_run(a):
    try:
        m = load(a.name)
    except ValueError as exc:
        run_load_failed(a.name, exc)
    st = state(a.name)
    st["last_start"] = iso(now())
    try:
        p = subprocess.run(m["command"], shell=True, cwd=m.get("cwd") or None, capture_output=True, text=True, timeout=m["timeout_sec"])
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as exc:
        rc, out, err = 124, "", f"逾時 {m['timeout_sec']} 秒"
        out = (exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
    except OSError as exc:
        rc, out, err = 127, "", f"{type(exc).__name__}: {exc}"
    st.update(last_end=iso(now()), last_rc=rc)
    add_alerts(a.name, out.splitlines(), m["self_discord"])
    if rc == 0:
        st.update(fails=0, last_ok=st["last_end"])
        st.pop("last_fail_alert", None)
    else:
        st["fails"] = st.get("fails", 0) + 1
        last_alert = st.get("last_fail_alert")
        if st["fails"] >= m["fail_after"] and (not last_alert or
                dt.datetime.fromisoformat(st["last_end"]) - dt.datetime.fromisoformat(last_alert) >= FAIL_ALERT_INTERVAL):
            add_alerts(a.name, [f"監控自己失敗：{a.name} 連續 {st['fails']} 次結束碼非 0（最近 rc={rc}）{err.strip()[-200:]}"], False)
            st["last_fail_alert"] = st["last_end"]
    if m["path"].exists():  # 命令把自己撤除了（到期自動撤除）就不能再寫回狀態檔
        save_state(a.name, st)
    return 0 if rc == 0 else 1


# ---------------------------------------------------------------- 安裝、撤除、清點

def cmd_apply(a):
    need_monitors_dir()
    names = [a.name] if a.name else registered()
    t = transport()
    for name in names:
        m = load(name)
        if m["expires_date"] < now().date():
            print(f"略過 {name}：已過期 {m['expires']}，reconcile 會撤除")
            continue
        argv = [sys.executable, str(HERE / "monitor.py"), "run", name]  # systemd 要絕對路徑；monitor.py 只用標準函式庫
        when = f"每 {m['interval']}" if m.get("interval") else f"排程 {m['schedule']}"
        print(f"{'安裝' if a.apply else '預覽'}：acme-mon-{name}（{when}；到期 {m['expires']}；負責 {m.get('owner_task', '?')}）")
        if a.apply:
            t.install(name, argv, interval=m.get("interval"), schedule=m.get("schedule"), description=f"監控 {name}", accuracy=m.get("accuracy"))
    if not a.apply:
        print("預覽，沒有異動；確認後加 --apply --reviewed")


def unsubscribe(name):
    for p in sorted((runs.root() / "sessions").glob("*/scope.conf")):
        lines, changed = p.read_text().splitlines(), False
        for i, line in enumerate(lines):
            m = re.fullmatch(r"(\s*FALLBACK_ALERT_SOURCES=)(.*)", line)
            tokens = " ".join(shlex.split(m[2], comments=True)).split() if m else []
            if name in tokens:
                keep = [s for s in tokens if s != name]
                lines[i], changed = f'{m[1]}"{" ".join(keep)}"', True
        if changed:
            try:
                runs.atomic(p, "\n".join(lines) + "\n")
            except OSError as exc:
                print(f"⚠ 訂閱沒拿掉：{p}（{exc}）", file=sys.stderr)


def state_dir_of(name):
    """登記檔選填欄位 state_dir（監控自己的可重建狀態目錄）；沒有或讀不到回 None。"""
    path = mon_dir() / f"{name}.md"
    item = bt.read_item(path) if path.is_file() else None
    return (item[0].get("state_dir") or "").strip() or None if item else None


def remove_state_dir(raw, say=print):
    """只在實際路徑位於 <專案根目錄>/.cache/ 底下、不是 symlink、也不是 .cache 本身時才刪；其餘只印警告。"""
    project = runs.root().resolve().parent
    path = Path(raw)
    path = path if path.is_absolute() else project / path
    cache = project / ".cache"
    if not os.path.lexists(path):
        return
    real = path.resolve()
    if path.is_symlink() or real == cache.resolve() or cache.resolve() not in real.parents or not real.is_dir():
        say(f"⚠ state_dir 沒刪（不在 {cache}/ 底下、是 symlink 或不是目錄）：{path}")
        return
    shutil.rmtree(real)
    say(f"已刪狀態目錄：{real}")


def retire(name, apply, say=print):
    if not NAME_RE.fullmatch(name):
        raise ValueError(f"監控名稱不合法：{name!r}")
    need_monitors_dir()
    t = transport()
    targets = [*t.unit_paths(name), mon_dir() / f"{name}.md", state_path(name)]
    state_dir = state_dir_of(name)
    say(f"{'撤除' if apply else '預覽撤除'} {name}：{', '.join(str(p) for p in targets)}"
        + (f"、狀態目錄 {state_dir}（在 .cache 底下才刪）" if state_dir else "") + "，並從各 session 訂閱拿掉；告警紀錄保留")
    if not apply:
        say("預覽，沒有異動；確認後加 --apply --reviewed")
        return
    t.remove(name)
    if state_dir:
        remove_state_dir(state_dir, say)
    for p in (mon_dir() / f"{name}.md", state_path(name)):
        if p.parent in (mon_dir(), mon_dir() / "state"):
            p.unlink(missing_ok=True)
    unsubscribe(name)


def cmd_retire(a):
    retire(a.name, a.apply)


def purge(days):
    cutoff = now() - dt.timedelta(days=days)
    with locked(alerts_dir() / ".lock"):
        path = alerts_dir() / "alerts.jsonl"
        old = rows(path)
        keep = [r for r in old if dt.datetime.fromisoformat(r["at"]) >= cutoff]
        if len(keep) != len(old):
            rewrite(path, keep)
        seqs = {r["seq"] for r in keep}
        # acks／escalated 跟著告警走：告警清掉後 seq 可能重用，留著舊的會讓新告警被當成已讀
        for fn in ("acks.jsonl", "escalated.jsonl"):
            p = alerts_dir() / fn
            r = rows(p)
            if p.exists() and any(x.get("seq") not in seqs for x in r):
                rewrite(p, [x for x in r if x.get("seq") in seqs])
    return len(old) - len(keep)


def cmd_reconcile(a):
    need_monitors_dir()
    t, out, today = transport(), [], now().date()
    warn_days = number("FALLBACK_ALERT_EXPIRY_WARN_DAYS")
    present = registered()
    live = t.installed()
    for name in present:
        try:
            m = load(name)
        except ValueError as exc:
            out.append(f"登記檔壞了：{name}（{exc}）")
            continue
        left = (m["expires_date"] - today).days
        st = state(name)
        if left < 0:
            retire(name, True, say=log)
            out.append(f"{name} 已過期（{m['expires']}），已自動撤除（systemd 檔、登記檔、狀態、訂閱）。負責任務 {m.get('owner_task', '?')}")
            continue
        if left <= warn_days and st.get("expiry_warned") != m["expires"]:
            out.append(f"{name} 將在 {m['expires']} 到期，要續就改登記檔 expires（負責任務 {m.get('owner_task', '?')}）")
            st["expiry_warned"] = m["expires"]
            save_state(name, st)
        if name not in live:
            out.append(f"{name} 有登記檔但沒安裝，執行 apply 才會跑")
        elif not live[name]:
            out.append(f"{name} 已安裝但排程沒在跑")
        limit = m["stale_sec"]
        last = st.get("last_ok") and dt.datetime.fromisoformat(st["last_ok"]) or dt.datetime.fromtimestamp(m["path"].stat().st_mtime).astimezone()
        if name in live and (now() - last).total_seconds() > limit:
            out.append(f"{name} 停擺：上次成功 {iso(last)}，超過 {limit // 60} 分鐘沒成功跑")
    orphans = sorted(n for n in live if n not in present)
    for name in orphans:
        t.remove(name)
    if orphans:
        out.append("孤兒 systemd 檔（沒有登記檔）已刪：" + "、".join(f"acme-mon-{n}" for n in orphans))
    # 別的登記簿目錄的 unit：那個目錄裡沒有 monitors/<名稱>.md（目錄整個不在也算）就是孤兒；
    # 目前登記簿沒有 monitors/ 時 need_monitors_dir() 已整個停止
    gone = {n: r for n, r in t.elsewhere_units().items() if not (Path(r) / "monitors" / f"{n}.md").exists()}
    for name, root in gone.items():
        t.remove(name, root)
    if gone:
        out.append("孤兒 systemd 檔（記的登記簿目錄已沒有登記檔）已刪：" + "、".join(f"acme-mon-{n}（{r}）" for n, r in sorted(gone.items())))
    orphans += sorted(gone)
    add_alerts("monitor-reconcile", out)
    purged = purge(number("FALLBACK_ALERT_RETENTION_DAYS"))
    log(f"清點完成：監控 {len(present)} 個，寫告警 {len(out)} 則，孤兒 {len(orphans)} 個，清舊告警 {purged} 則")


def cmd_status(a):
    t = transport()
    live = t.installed()
    alerts = rows(alerts_dir() / "alerts.jsonl")
    for name in sorted(set(registered()) | set(live)):
        try:
            m, st = load(name), state(name)
            print(f"{name}：到期 {m['expires']}，上次 {st.get('last_end', '-')} rc={st.get('last_rc', '-')} 連續失敗 {st.get('fails', 0)}，"
                  f"排程 {'運行中' if live.get(name) else '沒在跑' if name in live else '未安裝'}，訂閱 {','.join(subscribers(name)) or '無'}")
        except ValueError as exc:
            print(f"{name}：{'孤兒（沒有登記檔）' if name in live else exc}")
    for f in t.foreign():
        print(f"未標記的 acme-mon 檔（不碰）：{f}")
    for f in t.elsewhere():
        print(f"別的登記簿目錄的 acme-mon 檔（不碰）：{f}")
    base = runs.root() / "sessions"
    for p in sorted(base.glob("*/scope.conf")):
        sid = p.parent.name
        print(f"session {sid}：未讀告警 {len(unread(sid))}")
    print(f"告警共 {len(alerts)} 則")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("alert", help="stdin 每個非空行寫成一則告警")
    s.add_argument("--source", required=True)
    delivery = s.add_mutually_exclusive_group()
    delivery.add_argument("--discord-sent", action="store_true", help="這則已由來源自己送過 Discord，不再轉發")
    delivery.add_argument("--push", action="store_true", help="立刻透過 ACME-Ops bot 發送；失敗保留未送狀態")
    s.add_argument("--manual-on-unknown", action="store_true", help="停用自動重送；推送結果未知由人核對")
    s.set_defaults(fn=cmd_alert)
    s = sub.add_parser("run", help="systemd 呼叫：執行登記檔的命令並記錄")
    s.add_argument("name")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("listen", help="alert.sh 呼叫：有未讀就印出並結束")
    s.add_argument("--session", required=True)
    s.add_argument("--poll-sec", type=float, default=0)
    s.add_argument("--timeout", type=float, default=0, help="秒；0＝一直等")
    s.set_defaults(fn=cmd_listen)
    s = sub.add_parser("ack")
    s.add_argument("--session", required=True)
    group = s.add_mutually_exclusive_group(required=True)
    group.add_argument("--seq", type=int, nargs="+")
    group.add_argument("--patrol-through", type=int)
    s.set_defaults(fn=cmd_ack)
    sub.add_parser("escalate", help="超過門檻沒人標已讀的告警轉 Discord").set_defaults(fn=cmd_escalate)
    sub.add_parser("reconcile", help="每天清點：到期、孤兒、停擺、保留期限").set_defaults(fn=cmd_reconcile)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    for cmd, fn, arg in (("apply", cmd_apply, "?"), ("retire", cmd_retire, None)):
        s = sub.add_parser(cmd, help="預設只預覽；--apply --reviewed 才異動")
        s.add_argument("name", nargs=arg)
        s.add_argument("--apply", action="store_true")
        s.add_argument("--reviewed", action="store_true")
        s.set_defaults(fn=fn)
    a = ap.parse_args(argv)
    if getattr(a, "apply", False) and not a.reviewed:
        ap.error("apply 必須同時 --reviewed")
    return a.fn(a) or 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(f"停止：{error}", file=sys.stderr)
        sys.exit(1)
