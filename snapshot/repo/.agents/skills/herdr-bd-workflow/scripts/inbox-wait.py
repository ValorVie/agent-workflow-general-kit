"""Claude asyncRewake hook 的收件匣等待程式。"""
import argparse
import fcntl
import importlib
import json
import os
import secrets
import signal
import sys
import time

inbox = importlib.import_module("inbox")
runs = inbox.runs


def receives(sid):
    return inbox.opted_in(sid) or inbox.eligible(sid, "dnd")


def decision(due, elapsed, gap, keepwarm, warm_elapsed):
    if due and elapsed >= gap * 60:
        return "deliver"
    if not due and keepwarm is not None and elapsed >= keepwarm * 60 and warm_elapsed < 36 * 3600:
        return "keepwarm"
    return "wait"


def minutes(settings, key, default, empty=False):
    value = settings.get(key, str(default))
    if empty and value == "":
        return None
    maximum = 1430 if empty else 1440
    if not value.isdecimal() or not 0 <= int(value) <= maximum or (empty and int(value) == 0):
        raise ValueError(f"{key} 必須為 {'空值或 1' if empty else '0'}～{maximum} 的整數")
    return int(value)


def manual_wait(sid, interval):
    """既有手動加速器：stdout 為工具結果，勿擾專用收件者也可使用。"""
    if not receives(sid) or inbox.claude_delivery(sid) == "channel":
        return 0
    generation = inbox.process_generation()
    path = inbox.folder(sid)
    runs.mkdir(path)
    with (path / "waiter.lock").open("a") as lock:
        if os.fstat(lock.fileno()).st_uid == os.getuid():
            os.fchmod(lock.fileno(), 0o664)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("已有等待程式，本次結束", flush=True)
            return 0
        owner = secrets.token_hex(16)
        if not inbox.register_waiter(sid, generation, owner):
            return 0
        while receives(sid) and inbox.claude_delivery(sid) != "channel":
            if inbox.waiter_owner(sid) != owner:
                return 0
            delivered = False
            for row in inbox.pending(sid, due_only=True):
                def send(body):
                    print("[自動排程，不是使用者訊息]\n" + "\n".join(body.splitlines()[:60]), flush=True)
                    print("處理 → 執行檔頭 ack；主控由 CronCreate 單次叫醒，需要加速時才重掛等待程式。", flush=True)
                delivered |= inbox.deliver(sid, row["kind"], row["seq_written"], "waiter", send, confirmed=False)
            if delivered:
                return 0
            if not inbox.timer_ok(70):
                print("⚠ 排程 timer 沒在跑，先恢復 timer；CronCreate 只負責讀 inbox 送達，不重跑檢查。", flush=True)
                return 0
            time.sleep(interval)
    return 0


def wait(sid, interval, automatic=False, generation=None):
    if (automatic and not inbox.waiter_enabled(sid)) or not receives(sid) or inbox.claude_delivery(sid) == "channel":
        return 0
    generation = (inbox.hook_generation() if automatic else inbox.waiter_generation_now()) if generation is None else generation
    path = inbox.folder(sid)
    runs.mkdir(path)
    settings = inbox.conf(sid)
    gap = minutes(settings, "FALLBACK_WAKE_MIN_GAP_MIN", 30)
    warm = minutes(settings, "FALLBACK_KEEPWARM_MIN", 55, empty=True)
    started = time.time()
    owner = secrets.token_hex(16)
    if not inbox.register_waiter(sid, generation, owner):
        return 0
    with (path / "waiter.lock").open("a") as lock:
        while True:
            if inbox.waiter_owner(sid) != owner:
                return 0
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(min(interval, 1))
        (path / "waiter.error").unlink(missing_ok=True)
        warm_file = path / "waiter.keepwarm.json"
        while True:
            if inbox.waiter_owner(sid) != owner:
                return 0
            if (automatic and not inbox.waiter_enabled(sid)) or not receives(sid) or inbox.claude_delivery(sid) == "channel":
                return 0
            runs.atomic(path / "waiter.heartbeat", runs.now() + "\n")
            now = time.time()
            activity = next((event["ts"] for event in reversed(runs.events(sid)[0]) if event["ev"] == "session_activity" and event.get("source") == "UserPromptSubmit"), None)
            data = json.loads(warm_file.read_text()) if warm_file.exists() else {}
            if activity and data.get("activity") != activity:
                data = {}
                warm_file.unlink(missing_ok=True)
            rows = inbox.pending(sid, due_only=True)
            action = decision(bool(rows), now - started, gap, warm, now - data.get("since", now))
            if action == "deliver":
                delivered = False
                ready = [row for row in rows if row.get('waiter_attempt_seq') != row['seq_written'] or not row.get('waiter_attempt_at') or now - runs.stamp(row['waiter_attempt_at']).timestamp() >= 1800]
                with (path / "waiter.registration.lock").open("a") as registration:
                    fcntl.flock(registration, fcntl.LOCK_EX)
                    if inbox.waiter_owner(sid) != owner:
                        return 0
                    for row in ready:
                        def send(body):
                            print("[自動排程，不是使用者訊息]\n" + "\n".join(body.splitlines()[:60]), file=sys.stderr, flush=True)
                            print("處理後執行檔頭 ack。", file=sys.stderr, flush=True)
                        delivered |= inbox.deliver(sid, row["kind"], row["seq_written"], "waiter", send, confirmed=False)
                if delivered:
                    warm_file.unlink(missing_ok=True)
                    return 2
            elif action == "keepwarm":
                with (path / "waiter.registration.lock").open("a") as registration:
                    fcntl.flock(registration, fcntl.LOCK_EX)
                    if inbox.waiter_owner(sid) != owner:
                        return 0
                    if inbox.pending(sid, due_only=True):
                        continue
                    if not data:
                        runs.atomic(warm_file, json.dumps(dict(since=now, activity=activity)) + "\n")
                    print("[自動保溫，不是使用者訊息] 沒有待辦，請只回一個字，不執行任何工具。", file=sys.stderr, flush=True)
                    return 2
            time.sleep(interval)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session")
    ap.add_argument("--poll-seconds", type=float, default=20)
    a = ap.parse_args()
    sid = None
    try:
        payload = {} if a.session else json.load(sys.stdin)
        if payload.get("agent_id"):
            return 0
        sid = runs.session(a.session or payload["session_id"])
        if a.poll_seconds <= 0:
            raise ValueError("poll-seconds 必須 > 0")
        def terminated(signum, frame):
            raise RuntimeError(f"收到訊號 {signum}")
        signal.signal(signal.SIGTERM, terminated)
        if a.session:
            return manual_wait(sid, a.poll_seconds)
        return wait(sid, a.poll_seconds, automatic=True)
    except Exception as error:
        detail = str(error) if isinstance(error, ValueError) and str(error).startswith(("FALLBACK_WAKE_MIN_GAP_MIN ", "FALLBACK_KEEPWARM_MIN ")) else type(error).__name__
        if sid:
            try:
                runs.atomic(inbox.folder(sid) / "waiter.error", runs.now() + " " + detail + "\n")
            except OSError:
                pass
        print(f"⚠ inbox 等待程式失敗：{detail}；請檢查 waiter.error，修復後送一句話重啟。", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
