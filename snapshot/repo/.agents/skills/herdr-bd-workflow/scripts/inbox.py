"""監控 inbox：write／ack／status／timer-ok／tick。只在有 scope.conf 的 session 送達。
uv run --python 3.14 --no-project python inbox.py --help；排程入口 lead-tick.sh。
"""
import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import importlib
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

runs = importlib.import_module("agent-runs")
KINDS = ("fallback", "digest", "dnd")
DELIVERY_LEASE_SECONDS = 60


def folder(sid):
    return runs.root() / "inbox" / runs.session(sid)


def opted_in(sid):
    return (runs.root() / "sessions" / runs.session(sid) / "scope.conf").is_file()


def waiter_enabled(sid):
    scope = runs.root() / "sessions" / runs.session(sid) / "scope.conf"
    if not scope.is_file():
        return False
    return any(re.match(r"\s*FALLBACK_(?:WAKE_MIN_GAP_MIN|KEEPWARM_MIN)=", line) for line in scope.read_text().splitlines())


def process_generation():
    pid = os.getpid()
    return (int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]), pid)


def hook_generation():
    """以 Claude 啟動 hook 的子程序時間排序，避免較晚獲得 CPU 的舊 hook 反超。"""
    pid = os.getpid()
    own = process_generation()
    while pid > 1:
        stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        parent = int(stat[1])
        if parent <= 1:
            break
        try:
            cmd = Path(f"/proc/{parent}/cmdline").read_bytes().split(b'\0')[0]
            if Path(os.fsdecode(cmd)).name == 'claude':
                return (int(stat[19]), pid)
        except (OSError, IndexError):
            break
        pid = parent
    return own


def waiter_generation_now():
    import time
    return (time.clock_gettime_ns(time.CLOCK_BOOTTIME) * os.sysconf('SC_CLK_TCK') // 1_000_000_000, os.getpid())


def waiter_owner(sid):
    path = folder(sid) / 'waiter.owner'
    if not path.exists():
        return None
    return json.loads(path.read_text()).get('owner')


def update_waiter(sid, generation, owner, *, cancel=False):
    path = folder(sid)
    runs.mkdir(path)
    target = path / 'waiter.owner'
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    generation = (generation, 0) if isinstance(generation, int) else tuple(generation)
    with (path / "waiter.registration.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            previous = json.loads(target.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            previous = {}
        if previous.get('boot') == boot:
            old = previous['generation']
            old = (old, 0) if isinstance(old, int) else tuple(old)
            # ponytail: 同一 tick 以 Linux 循環 PID 排序；上限是一個 tick 內分配半個 PID 空間，超過需改用系統事件序列。
            pid_max = int(Path('/proc/sys/kernel/pid_max').read_text())
            delta = (generation[1] - old[1]) % pid_max
            newer = generation[0] > old[0] or (generation[0] == old[0] and 0 < delta < pid_max // 2)
            if not newer and not (cancel and generation == old):
                return False
        runs.atomic(target, json.dumps(dict(boot=boot, generation=generation, owner=owner)) + '\n')
        return True


def register_waiter(sid, generation, owner):
    return update_waiter(sid, generation, owner)


def cancel_waiter(sid, generation=None):
    return update_waiter(sid, hook_generation() if generation is None else generation, 'cancelled', cancel=True)


def eligible(sid, kind):
    if kind != "dnd":
        return opted_in(sid)
    dnd = importlib.import_module("dnd")
    return any((dnd.root() / "items" / runs.session(sid)).glob("*.json"))


@contextlib.contextmanager
def locked(sid, blocking=True):
    path = folder(sid)
    runs.mkdir(path)
    with (path / ".lock").open("a") as lock:
        if os.fstat(lock.fileno()).st_uid == os.getuid():
            os.fchmod(lock.fileno(), 0o664)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield None
            return
        yield path


def state(path, kind):
    p = path / f"{kind}.state.json"
    if not p.exists():
        return dict(seq_written=0, hash_written="", seq_delivered=0, delivered_at=None, delivered_via=None, seq_acked=0, acked_at=None)
    return json.loads(p.read_text())


def save(path, kind, data):
    runs.atomic(path / f"{kind}.state.json", json.dumps(data, ensure_ascii=False) + "\n")


def warning_hash(body):
    lines = []
    count, warning = 0, False
    first_waiting = ''
    for line in body.splitlines():
        if line.startswith("⚠") or line.startswith("- ⚠"):
            count += 1
            warning = True
        elif not (warning and line[:1].isspace() and line.strip()):
            warning = False
            continue
        # 只消去呈現用時間與經過時間，保留截止日期、任務 id、數量與其他實質欄位。
        line = re.sub(r"\[\d{2}:\d{2}(?::\d{2})?\]", "[time]", line)
        line = re.sub(r"(?:elapsed|age)=\d+(?:\.\d+)?[smh]", "elapsed=<time>", line)
        line = re.sub(r"(?:已跑|經過)\s*\d+(?:\.\d+)?\s*(?:分鐘|小時|秒)", "經過<time>", line)
        if not first_waiting and line.removeprefix('- ').startswith('⚠ 等Lead 已觸發'):
            first_waiting = line.removeprefix('- ').strip()
        lines.append(line.strip())
    return hashlib.sha256(("\n".join(sorted(lines)) + "\n首筆:" + first_waiting).encode()).hexdigest(), count


def write(sid, kind, body, *, receipts=None, card_id=None):
    with locked(sid) as path:
        if kind == 'card':
            if not card_id or not re.fullmatch(r'[A-Za-z0-9.-]+', card_id):
                raise ValueError('卡號格式不合法')
            directory = path / 'card'
            runs.mkdir(directory)
            seq = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + card_id + '-' + secrets.token_hex(6) + '.md'
            target = directory / seq
            ack_cmd = shlex.join(['uv', 'run', '--python', '3.14', '--no-project', 'python', str(Path(__file__).resolve()), 'ack', '--session', sid, '--kind', 'card', '--seq', seq])
            text = f'kind: card\nseq: {seq}\ncreated: {runs.now()}\nack: {ack_cmd}\n{body}\n'
            temporary = directory / ('.' + seq + '.tmp')
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as output:
                    output.write(text)
                os.link(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
            return {'seq_written': seq, 'path': str(target)}
        data = state(path, kind)
        target = path / f"{kind}.md"
        digest, count = warning_hash(body)
        if kind == "fallback":
            runs.atomic(path / "latest-fallback.txt", body)
            if count == 0:
                target.unlink(missing_ok=True)
                return data
            fresh = not target.exists() or data["seq_acked"] == data["seq_written"] or digest != data["hash_written"]
            seq = data["seq_written"] + 1 if fresh else data["seq_written"]
        elif kind == "dnd":
            seq = data["seq_written"] + 1
        else:
            now = dt.datetime.now()
            seq = int(now.strftime("%Y%m%d") + ("16" if now.hour >= 16 else "09"))
            if data["seq_written"] >= seq:
                return data
        warnings = [line.removeprefix('- ').strip() for line in body.splitlines() if line.startswith(('⚠', '- ⚠'))]
        first = next((line for line in warnings if line.startswith('⚠ 等Lead 已觸發')), warnings[0] if warnings else '')
        if kind == "fallback":
            previous = {}
            if data["seq_written"] > data["seq_delivered"] and target.exists():
                previous = data.get("pending_warnings", {})
                if not previous:
                    old_lines = target.read_text().splitlines()
                    old_since = data.get("pending_since") or next((line[9:] for line in old_lines if line.startswith("created: ")), runs.now())
                    previous = {warning_hash(line.removeprefix("- ").strip())[0]: old_since for line in old_lines if line.startswith(("⚠", "- ⚠"))}
            now = runs.now()
            warning_times = {warning_hash(line)[0]: previous.get(warning_hash(line)[0], now) for line in warnings}
            data["pending_warnings"] = warning_times
            data["pending_since"] = min(warning_times.values(), key=runs.stamp)
        elif seq != data["seq_written"]:
            data["pending_since"] = runs.now()
        elif not data.get("pending_since") and data["seq_written"] > data["seq_delivered"] and target.exists():
            data["pending_since"] = next((line[9:] for line in target.read_text().splitlines() if line.startswith("created: ")), runs.now())
        data.update(seq_written=seq, hash_written=digest, warn_count=count, first_warning=first)
        if kind == "fallback":
            data["unknown_keys"] = [key for key, warning in runs.fallback(sid)["unknown"].items() if warning in body.splitlines()]
        ack = shlex.join(["uv", "run", "--python", "3.14", "--no-project", "python", str(Path(__file__).resolve()), "ack", "--session", sid, "--kind", kind, "--seq", str(seq)])
        receipt_header = 'receipts: ' + json.dumps(receipts, sort_keys=True) + '\n' if kind == 'dnd' and receipts is not None else ''
        text = f"kind: {kind}\nseq: {seq}\ncreated: {runs.now()}\nwarn_count: {count}\nhash: {digest}\nack: {ack}\n{receipt_header}\n{body}\n"
        runs.atomic(target, text)
        save(path, kind, data)
        for old in (path / "done").glob("*.md"):
            if dt.datetime.now().timestamp() - old.stat().st_mtime > 7 * 86400:
                old.unlink()
        return data


def ack(sid, kind, seq):
    with locked(sid) as path:
        if kind == 'card':
            if not re.fullmatch(r'\d{8}T\d{12}Z-[A-Za-z0-9.-]+-[0-9a-f]{12}\.md', str(seq)):
                raise ValueError('卡片收件匣序號格式不合法')
            target = path / 'card' / seq
            if not target.is_file():
                raise ValueError('卡片收件匣項目不存在')
            target.unlink()
            (path / 'card' / (seq + '.state.json')).unlink(missing_ok=True)
            return
        seq = int(seq)
        data = state(path, kind)
        if seq == data["seq_acked"] and seq > 0:
            return
        if seq != data["seq_written"] or seq <= 0:
            raise ValueError("seq 已變；請先讀目前項目")
        if kind == "fallback" and data.get("unknown_keys"):
            seen_path = runs.root() / "runs" / (sid + ".reported.json")
            seen = set(json.loads(seen_path.read_text())) if seen_path.exists() else set()
            runs.atomic(seen_path, json.dumps(sorted(seen | set(data["unknown_keys"]))))
        source = path / f"{kind}.md"
        if source.exists():
            runs.mkdir(path / "done")
            source.rename(path / "done" / f"{seq}-{kind}.md")
        now = runs.now()
        if seq > data['seq_delivered']:
            data.update(seq_delivered=seq, delivered_at=now, delivered_via='waiter-ack' if data.get('waiter_attempt_seq') == seq else 'ack')
        data.update(seq_acked=seq, acked_at=now)
        save(path, kind, data)


def pending(sid, due_only=False, blocking=True):
    path = folder(sid)
    if not path.is_dir():
        return []
    with locked(sid, blocking) as held:
        if held is None:
            return []
        return pending_locked(path, due_only)


def pending_locked(path, due_only=False):
    """caller 已持有該 session 的 .lock。"""
    result = []
    for item in sorted((path / 'card').glob('*.md')):
        try:
            state_file = item.with_name(item.name + '.state.json')
            card_state = json.loads(state_file.read_text()) if state_file.exists() else {}
            if not isinstance(card_state, dict):
                raise ValueError('狀態不是物件')
            modified = item.stat().st_mtime
        except (OSError, ValueError) as exc:
            print(f'收件匣卡片讀取失敗：{item.name} {exc}', file=sys.stderr)
            continue
        delivered = card_state.get('delivered', False)
        if not due_only or not delivered:
            result.append(dict(card_state, kind='card', path=str(item), seq_written=item.name,
                               seq_delivered=item.name if delivered else '', seq_acked='',
                               pending_since=dt.datetime.fromtimestamp(modified, dt.timezone.utc).isoformat()))
    for kind in KINDS:
        if kind == "dnd" and not eligible(path.name, kind):
            continue
        data = state(path, kind)
        if data["seq_written"] > data["seq_acked"] and (path / f"{kind}.md").is_file():
            if not due_only or data["seq_written"] > data["seq_delivered"]:
                result.append(dict(data, kind=kind, path=str(path / f"{kind}.md")))
    return result


def mark_delivered(path, kind, data, via):
    data.pop("reminded_at", None)
    data.update(seq_delivered=data["seq_written"], delivered_at=runs.now(), delivered_via=via)
    save(path, kind, data)


def delivery_due(row, at=None):
    if row['kind'] == 'card':
        return not row.get('delivered', False)
    last = row.get("reminded_at") or row.get("delivered_at")
    return row["seq_written"] > row["seq_delivered"] or bool(last and ((at or dt.datetime.now(runs.UTC)) - runs.stamp(last)).total_seconds() >= 1800)


def mark_presented(path, kind, data, via):
    if kind == 'card':
        item = Path(data['path'])
        if item.exists():
            runs.atomic(item.with_name(item.name + '.state.json'), json.dumps({'delivered': True, 'delivered_at': runs.now(), 'delivered_via': via}))
        return
    if data["seq_written"] > data["seq_delivered"]:
        mark_delivered(path, kind, data, via)
    else:
        data["reminded_at"] = runs.now()
        save(path, kind, data)


def deliver(sid, kind, seq, via, send, blocking=True, claim_owner=None, lease_until=None, confirmed=True):
    if kind == 'card':
        owner = claim_owner or secrets.token_hex(16)
        with locked(sid, blocking) as path:
            if path is None or not eligible(sid, kind):
                return False
            row = next ( (r for r in pending_locked(path, True) if r['kind'] == 'card' and r['seq_written'] == seq), None)
            if row is None:
                return False
            item = Path(row['path'])
            state_file = Path(row['path'] + '.state.json')
            card_state = json.loads(state_file.read_text()) if state_file.exists() else {}
            at = dt.datetime.now(runs.UTC)
            claim = card_state.get('claim')
            if claim and runs.stamp(claim['until']) > at:
                return False
            until = lease_until or (at + dt.timedelta(seconds=DELIVERY_LEASE_SECONDS)).isoformat()
            if runs.stamp(until) <= at:
                return False
            body = item.read_text()
            runs.atomic(state_file, json.dumps({'claim': {'owner': owner, 'until': until}}))
        try:
            send(body)
        except BaseException:
            with locked(sid) as path:
                if state_file.exists() and json.loads(state_file.read_text()).get('claim', {}).get('owner') == owner:
                    state_file.unlink()
            raise
        with locked(sid) as path:
            if not item.exists() or not state_file.exists() or json.loads(state_file.read_text()).get('claim', {}).get('owner') != owner:
                return False
            saved = {'delivered': confirmed}
            if not confirmed:
                saved.update(waiter_attempt_seq=seq, waiter_attempt_at=runs.now())
            runs.atomic(state_file, json.dumps(saved))
        return True
    owner = claim_owner or secrets.token_hex(16)
    with locked(sid, blocking) as path:
        if path is None or not eligible(sid, kind):
            return False
        data = state(path, kind)
        if seq != data["seq_written"] or seq <= max(data["seq_delivered"], data["seq_acked"]) or not (path / f"{kind}.md").exists():
            return False
        at = dt.datetime.now(runs.UTC)
        claim = data.get('delivery_claim')
        if claim and runs.stamp(claim['until']) > at:
            return False
        until = lease_until or (at + dt.timedelta(seconds=DELIVERY_LEASE_SECONDS)).isoformat()
        if runs.stamp(until) <= at:
            return False
        body = (path / f"{kind}.md").read_text()
        data['delivery_claim'] = dict(owner=owner, seq=seq, until=until)
        save(path, kind, data)
    try:
        send(body)  # 外部 queue／callback 不持收件匣鎖。
    except BaseException:
        with locked(sid) as path:
            data = state(path, kind)
            if (data.get('delivery_claim') or {}).get('owner') == owner:
                data.pop('delivery_claim')
                save(path, kind, data)
        raise
    with locked(sid) as path:
        data = state(path, kind)
        if (data.get('delivery_claim') or {}).get('owner') != owner:
            return False
        data.pop('delivery_claim')
        if seq == data['seq_written']:
            data.pop('reminded_at', None)
        if not confirmed:
            data.update(waiter_attempt_seq=seq, waiter_attempt_at=runs.now())
        elif seq > data['seq_delivered']:
            data.update(seq_delivered=seq, delivered_at=runs.now(), delivered_via=via)
        save(path, kind, data)
    return True


def heartbeat(backup=False):
    return runs.root() / "inbox" / f".{ 'cron' if backup else 'timer' }-heartbeat-{os.getuid()}"


def timer_ok(minutes=40):
    try:
        age = (dt.datetime.now(runs.UTC) - runs.stamp(heartbeat().read_text().strip())).total_seconds()
        health = heartbeat().with_suffix(".json")
        complete = not health.exists() or json.loads(health.read_text()).get("status") == "ok"
        return complete and 0 <= age <= minutes * 60
    except (OSError, ValueError):
        return False


PATROL_KEYS = frozenset({"FALLBACK_ALERT_REPEAT_CAP", "FALLBACK_ALERT_PATROL_MIN",
                         "FALLBACK_ALERT_ALWAYS_WAKE", "FALLBACK_ALERT_PATROL_PATTERNS"})


def conf(sid, inherit_env=True):
    values = {}
    for path in (runs.root() / "fallback.conf", runs.root() / "sessions" / sid / "scope.conf"):
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            m = re.fullmatch(r"\s*(FALLBACK_[A-Z_]+)=(.*)", line)
            if m and m[1] not in PATROL_KEYS:
                parts = shlex.split(m[2], comments=True)
                values[m[1]] = " ".join(parts)
    if inherit_env:
        values.update({k: v for k, v in os.environ.items() if k.startswith("FALLBACK_") and k not in PATROL_KEYS})
    return values


def selected_sessions(now=None, inherit_env=True):
    """inbox 留存名單：同 uid、有 scope.conf、24 小時內有活動；任務歸屬另檢查 active 與 runs.alive。只讀。"""
    now = now or dt.datetime.now(runs.UTC)
    selected, errors = {}, []
    for sid, row in runs.sessions().items():
        if row.get("uid") != os.getuid() or not (runs.root() / "sessions" / sid / "scope.conf").is_file():
            continue
        if (now - runs.stamp(row["last_activity"])).total_seconds() > 24 * 3600:
            continue
        try:
            selected[sid] = (row, conf(sid, inherit_env=inherit_env))
        except (OSError, ValueError) as error:
            errors.append(dict(session_id=sid, stage="config", error=type(error).__name__))
    return selected, errors


def lead_names(selected, agents=None, workspaces=None, tabs=None):
    """主控只顯示 Herdr 名稱；讀不到時退回 session 前 8 碼，不顯示 pane 編號。"""
    def listing(kind, key):
        try:
            p = subprocess.run([os.environ.get("HERDR_BIN", "herdr"), kind, "list"],
                               capture_output=True, text=True, errors="replace", timeout=10)
            return json.loads(p.stdout)["result"][key] if p.returncode == 0 else []
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            return []
    if not selected:
        return {}
    agents = listing("agent", "agents") if agents is None else agents
    if not agents:
        return {sid: sid[:8] for sid in selected}
    workspaces = listing("workspace", "workspaces") if workspaces is None else workspaces
    tabs = listing("tab", "tabs") if tabs is None else tabs
    ws = {w.get("workspace_id"): w.get("label") for w in workspaces}
    tab = {t.get("tab_id"): t.get("label") for t in tabs}
    names = {}
    for sid, (row, _) in selected.items():
        agent = next((a for a in agents if (a.get("agent_session") or {}).get("value") == sid
                      or (row.get("lead_pane") and a.get("pane_id") == row["lead_pane"])), {})
        parts = [ws.get(agent.get("workspace_id")), tab.get(agent.get("tab_id")),
                 agent.get("label") or agent.get("name") or agent.get("terminal_title_stripped") or agent.get("terminal_title")]
        parts = [re.sub(r"w[0-9A-Za-z]+:p[0-9A-Za-z]+", "", str(p)).strip() for p in parts if p]
        names[sid] = "／".join(dict.fromkeys(p for p in parts if p)) or sid[:8]
    return names


def claude_delivery(sid):
    """Claude 送達方式的選擇介面；channel 只保留設定，尚無送達器。"""
    mode = conf(sid).get("FALLBACK_CLAUDE_DELIVERY", "cron")
    if mode not in ("cron", "waiter", "channel"):
        raise ValueError("FALLBACK_CLAUDE_DELIVERY 必須是 cron、waiter 或 channel（尚未實作）")
    return mode


def overlap(a, b):
    def included(key, roots):
        return any(not r.startswith("!") and (key == r or key.startswith(r + ".")) for r in roots) and not any(
            r.startswith("!") and (key == r[1:] or key.startswith(r[1:] + ".")) for r in roots)
    return any(included(r, a) and included(r, b) for r in a + b if not r.startswith("!"))


def waiter_faults(idle_seconds, heartbeat_seconds, overdue_seconds):
    result = set()
    if idle_seconds > 600 and heartbeat_seconds > 180:
        result.add("stale")
    if overdue_seconds > 2700:
        result.add("overdue")
    return result


def check_waiter(sid, name, row, agent, now=None):
    """單一主控的外部檢查；通知成功後才記錄，恢復時清除。"""
    now = now or dt.datetime.now(runs.UTC)
    path = folder(sid)
    runs.mkdir(path)
    alert_path = path / "waiter.alert.json"
    alert = json.loads(alert_path.read_text()) if alert_path.exists() else {}
    def age_file(filename):
        try:
            return max(0, (now - runs.stamp((path / filename).read_text().strip())).total_seconds())
        except FileNotFoundError:
            return float("inf")
    idle = agent and agent.get("agent_status") in ("idle", "done")
    idle_base = row.get("last_stop") or row.get("ts")
    idle_age = max(0, (now - runs.stamp(idle_base)).total_seconds()) if idle and idle_base else 0
    overdue = 0
    for item in pending(sid, due_only=True):
        since = item.get("pending_since")
        if not since:
            # 舊版狀態沒有時間，採現存項目檔的建立欄位。
            first = Path(item["path"]).read_text().splitlines()
            since = next((line[9:] for line in first if line.startswith("created: ")), None)
        if since:
            overdue = max(overdue, (now - runs.stamp(since)).total_seconds())
    faults = waiter_faults(idle_age, age_file("waiter.heartbeat"), overdue)
    previous = set(alert.get("sent", []))
    if agent is None and "stale" in previous:
        faults.add("stale")  # 查不到主控狀態不是恢復，避免恢復查詢後重複通知。
    alert["sent"] = sorted(previous & faults)
    runs.atomic(alert_path, json.dumps(alert) + "\n")
    fresh = faults - previous
    details = []
    for fault in sorted(fresh):
        detail = (f"閒置 {int(idle_age // 60)} 分鐘，等待程式存活檔 {int(age_file('waiter.heartbeat') // 60)} 分鐘未更新"
                  if fault == "stale" and age_file("waiter.heartbeat") != float("inf") else
                  f"閒置 {int(idle_age // 60)} 分鐘，沒有等待程式存活檔" if fault == "stale" else
                  f"到期項目已 {int(overdue // 60)} 分鐘未確認送達")
        details.append(detail)
    if details:
        importlib.import_module("monitor").send_discord(f"⚠ {name}：{'；'.join(details)}。到該主控輸入任何一句話，停下後等待程式會重新啟動；仍未恢復請檢查 hook 與 waiter.error。")
        alert["sent"] = sorted(set(alert["sent"]) | fresh)
        runs.atomic(alert_path, json.dumps(alert) + "\n")


def tick(kind, backup=False):
    if backup and timer_ok():
        print("timer 正常，略過")
        return
    path = runs.root() / "inbox"
    runs.mkdir(path)
    # 序列化整輪，避免 systemd 與 crontab 同時執行造成重送。
    with (path / ".tick.lock").open("a") as lock:
        if os.fstat(lock.fileno()).st_uid == os.getuid():
            os.fchmod(lock.fileno(), 0o664)
        fcntl.flock(lock, fcntl.LOCK_EX)
        selected, errors = selected_sessions()
        waiter_errors = []
        older_waiters = {}
        if kind == "fallback":
            for sid, row in runs.sessions().items():
                if sid in selected or row.get("uid") != os.getuid() or not row.get("active") or not runs.alive(row):
                    continue
                try:
                    if not waiter_enabled(sid):
                        continue
                    settings = conf(sid, inherit_env=False)
                    if settings.get("FALLBACK_LEAD_HARNESS", row.get("harness")) == "claude-code":
                        older_waiters[sid] = (row, settings)
                except (OSError, ValueError) as error:
                    waiter_errors.append(dict(session_id=sid, stage="waiter-config", error=type(error).__name__))
        agents = []
        if kind == "fallback" and (older_waiters or any(waiter_enabled(sid) and row.get("active") and runs.alive(row) and settings.get("FALLBACK_LEAD_HARNESS", row.get("harness")) == "claude-code" for sid, (row, settings) in selected.items())):
            try:
                result = subprocess.run([os.environ.get("HERDR_BIN", "herdr"), "agent", "list"], capture_output=True, text=True, timeout=10, check=True)
                agents = json.loads(result.stdout)["result"]["agents"]
                (path / '.waiter-check-errors.json').unlink(missing_ok=True)
            except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                waiter_errors.append(dict(session_id="all", stage="waiter-agent-list", error=type(error).__name__))
        dnd = importlib.import_module("dnd")
        dnd_warnings = []
        if dnd.needs_maintenance():
            try:
                dnd_warnings = dnd.maintenance(kind)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
                dnd_warnings = ["⚠ 勿擾維護失敗：" + type(error).__name__ + "；請在終端機檢查"]
        names = None
        for sid, (row, settings) in selected.items():
            stage = "status"
            try:
                cmd = ["bash", os.environ.get("FALLBACK_STATUS_BIN", str(Path(__file__).with_name("herdr-agents-status.sh"))), "--session", sid]
                if kind == "digest":
                    cmd.append("--digest")
                env = dict(os.environ, **settings, BACKGROUND_TASK_ROOT=str(runs.root().resolve()))
                # 不繼承另一主控的 pane／session；timer 每輪明確選 session。
                for key in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_COMPANION_SESSION_ID", "HERDR_ACTIVE_FILE", "HERDR_PANE_ID", "HERDR_WORKSPACE_ID"):
                    env.pop(key, None)
                env["HERDR_PANE_ID"] = row.get("lead_pane", "")
                env["HERDR_WORKSPACE_ID"] = row.get("workspace", "")
                p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", env=env, timeout=180)
                body = p.stdout
                if kind == "fallback":
                    background = importlib.import_module("background-task")
                    warnings = background.process_warnings(sid)
                    if warnings:
                        body += "\n" + warnings + "\n"
                if dnd.enabled() and sid == dnd.state().get("lead_session") and dnd_warnings:
                    body += "\n勿擾健康\n" + "\n".join(dnd_warnings) + "\n"
                if p.returncode:
                    errors.append(dict(session_id=sid, stage="status", error=f"exit={p.returncode}"))
                    body += f"\n⚠ 兜底腳本失敗 exit={p.returncode}\n"
                for other, (_, other_settings) in selected.items():
                    if other != sid and overlap(settings.get("FALLBACK_SCOPE_ROOTS", "").split(), other_settings.get("FALLBACK_SCOPE_ROOTS", "").split()):
                        if names is None:
                            names = lead_names(selected)
                        body += f"\n⚠ 主控範圍重疊：{names[other]}\n"
                write(sid, kind, body)
                if kind == "fallback" and waiter_enabled(sid) and row.get("active") and runs.alive(row) and settings.get("FALLBACK_LEAD_HARNESS", row.get("harness")) == "claude-code":
                    stage = "waiter-check"
                    agent = next((agent for agent in agents if (agent.get("agent_session") or {}).get("value") == sid), None)
                    if names is None:
                        names = lead_names(selected, agents=agents)
                    try:
                        check_waiter(sid, names[sid], row, agent)
                        (folder(sid) / 'waiter.check-errors.json').unlink(missing_ok=True)
                    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                        waiter_errors.append(dict(session_id=sid, stage="waiter-check", error=type(error).__name__))
                # 送達器在 S6 接入；主控不在仍保存最新 inbox，resume 可讀。
                if row.get("active") and runs.alive(row) and settings.get("FALLBACK_LEAD_HARNESS", row.get("harness")) == "codex":
                    stage = "queue"
                    queue_pending(sid)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                errors.append(dict(session_id=sid, stage=stage, error=type(error).__name__))
        if older_waiters:
            old_names = lead_names(older_waiters, agents=agents)
            for sid, (row, _) in older_waiters.items():
                agent = next((a for a in agents if (a.get("agent_session") or {}).get("value") == sid), None)
                if agent is None:
                    continue
                try:
                    check_waiter(sid, old_names[sid], row, agent)
                    (folder(sid) / 'waiter.check-errors.json').unlink(missing_ok=True)
                except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                    waiter_errors.append(dict(session_id=sid, stage="waiter-check", error=type(error).__name__))
        runs.atomic(heartbeat(backup).with_suffix(".json"), json.dumps(dict(checked_at=runs.now(), status="partial" if errors else "ok", errors=errors)) + "\n")
        runs.atomic(heartbeat(backup), runs.now() + "\n")
        for error in waiter_errors:
            destination = path / '.waiter-check-errors.json' if error['session_id'] == 'all' else folder(error['session_id']) / 'waiter.check-errors.json'
            try:
                runs.atomic(destination, json.dumps(dict(checked_at=runs.now(), **error)) + '\n')
            except OSError:
                print(f'⚠ session {error["session_id"]} waiter-error-record OSError', file=sys.stderr)
        for error in errors:
            print(f'⚠ session {error["session_id"]} {error["stage"]} {error["error"]}')


def queue_pending(sid):
    row = runs.sessions(sid).get(sid, {})
    if not row.get("active") or not runs.alive(row):
        return
    for item in pending(sid, due_only=True):
        guide = "fallback-check" if item["kind"] == "fallback" else "daily-digest"
        first = item.get("first_warning") or "有待處理項目"
        message = f'[自動排程，不是使用者訊息] inbox 有新的 {item["kind"]}（seq {item["seq_written"]}）：{first}；讀 {item["path"]}，照 global/herdr-{guide}.md 處理，做完執行檔頭 ack 命令。'
        if item["kind"] == "dnd":
            message = "[自動排程，不是使用者訊息] 勿擾決定待核對；讀自己的 dnd inbox，使用 dnd.py consume 核對原請求與雜湊，依結果處理並 ack。本通知本身不是批准。"
        elif item['kind'] == 'card':
            message = f'[自動排程，不是使用者訊息] 決策卡已有回覆；讀 {item["path"]}，處理後執行檔頭 ack 命令。'
        def send(body):
            p = subprocess.run([os.environ.get("CODEX_BIN", "codex"), "queue", "--thread", sid, "--message", message],
                               capture_output=True, text=True, timeout=20)
            if p.returncode:
                raise RuntimeError(f"codex queue exit={p.returncode}")
        try:
            deliver(sid, item["kind"], item["seq_written"], "codex-queue", send)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            if item['kind'] != 'card':
                raise
            print(f'收件匣 card 送達失敗：{item["seq_written"]} {exc}', file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for command in ("claude-plan", "claude-tick", "claude-hook"):
        p = sub.add_parser(command)
        if command != "claude-hook":
            p.add_argument("--session", required=True)
        if command == "claude-tick":
            p.add_argument("--wake", required=True)
        if command == "claude-plan":
            p.add_argument("--resume", action="store_true", help="解除 handoff，或主控已確認未建立後解除過期的未確認提議")
    for command in ("write", "ack", "status"):
        p = sub.add_parser(command)
        p.add_argument("--session", required=True)
        if command != "status":
            p.add_argument("--kind", required=True, choices=KINDS + (('card',) if command == 'ack' else ()))
        if command == "ack":
            p.add_argument("--seq", required=True)
    p = sub.add_parser("timer-ok")
    p.add_argument("--minutes", type=float, default=40)
    p = sub.add_parser("tick")
    p.add_argument("--all", action="store_true", required=True)
    p.add_argument("--backup", action="store_true")
    p.add_argument("--kind", choices=KINDS, required=True)
    a = ap.parse_args()
    if a.cmd.startswith("claude-"):
        wake = importlib.import_module("claude-wake")
        if a.cmd == "claude-tick":
            wake.tick(runs.session(a.session), a.wake)
        elif a.cmd == "claude-plan":
            sid = runs.session(a.session)
            if a.resume:
                wake.resume(sid)
            message = wake.reminder(sid)
            dnd = importlib.import_module("dnd")
            if any(r["kind"] == "dnd" for r in pending(sid)):
                message = (message or "") + "\n🌙 勿擾有待處理項目；讀自己的 dnd inbox，先 consume 核對，處理後 ack。"
            if message:
                print(message)
        else:
            payload = json.load(sys.stdin)
            if payload.get("agent_id"):
                return 0
            sid = runs.session(payload["session_id"])
            message = wake.post_tool(payload)
            if not message:
                response = payload.get("tool_response") or {}
                force = payload.get("tool_name") in ("Agent", "Task") and isinstance(response, dict) and bool(response.get("agentId"))
                monitor = dict(deadline=wake.time.monotonic() + 0.8)
                try:
                    message = wake.reminder(sid, force_running=force, monitor=monitor)
                except (OSError, ValueError, KeyError, TypeError) as error:
                    runs.hook_error(error, "inbox:claude-hook", sid)
                    message = "⚠ Beads 時間來源或叫醒紀錄讀取失敗，嘗試改用 30 分鐘叫醒；請查 runs/hook-errors.log。"
                    try:
                        fallback = wake.reminder(sid, force_running=True, monitor=monitor)
                        if fallback:
                            message += "\n" + fallback
                    except (OSError, ValueError, KeyError, TypeError) as error:
                        runs.hook_error(error, "inbox:claude-hook-fallback", sid)
                        message += "\n⚠ 下次叫醒未安排：30 分鐘叫醒也失敗，請查 runs/hook-errors.log。"
            if message:
                print(json.dumps(dict(hookSpecificOutput=dict(hookEventName=payload["hook_event_name"], additionalContext=message)), ensure_ascii=False), flush=True)
    elif a.cmd == "write":
        write(runs.session(a.session), a.kind, sys.stdin.read())
    elif a.cmd == "ack":
        ack(runs.session(a.session), a.kind, a.seq)
    elif a.cmd == "status":
        print(json.dumps(pending(runs.session(a.session)), ensure_ascii=False))
    elif a.cmd == "timer-ok":
        healthy = timer_ok(a.minutes)
        print("timer 正常，略過" if healthy else "⚠ timer heartbeat 過期或不存在")
        return 0 if healthy else 1
    elif a.cmd == "tick":
        tick(a.kind, a.backup)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "claude-hook":
        try:
            main()
        except BaseException as error:
            runs.hook_error(error, "inbox:claude-hook")
        sys.exit(0)
    sys.exit(main())
