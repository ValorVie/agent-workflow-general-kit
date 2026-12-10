"""Claude 單次叫醒：只從 Beads 匯出檔及登記簿算時間，不執行狀態檢查。
由 inbox.py claude-plan／claude-tick 與專案 hook 呼叫；不自行建立外部排程。
"""
import contextlib
import datetime as dt
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

inbox = importlib.import_module("inbox")
runs = inbox.runs
waiting = importlib.import_module("beads_waiting")
background = importlib.import_module("background-task")
watch_guard = importlib.import_module("herdr-watch-guard")


def interval(settings, key, default, maximum, divides_day=False):
    try:
        value = int(settings.get(key, str(default)))
        if not 1 <= value <= maximum or (divides_day and 24 % value):
            raise ValueError(key)
        return value
    except ValueError:
        print(f"⚠ {key} 不合法，改用預設 {default}。", file=sys.stderr)
        return default


def insurance_hours(sid):
    settings = inbox.conf(sid)
    mode = settings.get("FALLBACK_INSURANCE", "on")
    if mode == "off":
        return None
    if mode != "on":
        print("⚠ FALLBACK_INSURANCE 不合法，改用預設 on。", file=sys.stderr)
    return interval(settings, "FALLBACK_INSURANCE_HOURS", 4, 24, divides_day=True)


def has_running(sid, reasons=None, monitor=None):
    reasons = reasons if reasons is not None else []
    rows = [row for row in runs.list_runs(sid)[0] if row["state"] == "running"]
    unwatched_runs = [row for row in rows if row["kind"] != "pane"]
    if unwatched_runs:
        reasons.extend(dict(reason="run", run_id=row["run_id"]) for row in unwatched_runs)
        return True
    if not rows:
        return False
    deadline = monitor["deadline"] if monitor is not None else time.monotonic() + 0.8
    stage, target = "ps", None
    run_ids = sorted(row["run_id"] for row in rows)
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            reasons.append(dict(reason="watch-budget", stage=stage, run_ids=run_ids, timed_out=True))
            return True
        if monitor is None:
            targets = watch_guard.watched_targets(timeout=min(2, remaining))
        else:
            table = background.ps_snapshot(monitor, timeout=remaining)
            if table is None:
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired("ps", remaining)
                raise OSError("ps unavailable")
            args = "\n".join(parts[1] for line in table.splitlines() if len(parts := line.strip().split(None, 1)) == 2)
            targets = watch_guard.watched_targets(timeout=min(2, remaining), table=args)
        watched = {target for target in targets if re.fullmatch(r"[^:\s]+:[^:\s]+", target)}
        for target in targets - watched:
            if all(row["run_id"] in watched for row in rows):
                break
            stage = "herdr"
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                reasons.append(dict(reason="watch-budget", stage=stage, target=target, run_ids=run_ids, timed_out=True))
                return True
            pane = json.loads(watch_guard.output(["herdr", "agent", "get", target], timeout=min(2, remaining)))["result"]["agent"]["pane_id"]
            if not isinstance(pane, str) or not pane:
                raise ValueError("pane_id")
            watched.add(pane)
        # ponytail: 預算只限制還要做的查詢；成功核對的監看不因之後跨時限而作廢。
        missing = sorted(set(run_ids) - watched)
        reasons.extend(dict(reason="unwatched-pane", run_id=pane) for pane in missing)
        if not missing:
            reasons.append(dict(reason="panes-watched", run_ids=run_ids))
        return bool(missing)
    except Exception as error:
        # 沿用守門腳本解析 ps；ps／Herdr 不可讀時保守保留叫醒。
        reasons.append(dict(reason="watch-error", stage=stage, target=target, run_ids=run_ids,
                            error=type(error).__name__, timed_out=isinstance(error, subprocess.TimeoutExpired)))
        return True


def session_dir(sid):
    return runs.root() / "sessions" / runs.session(sid)


def load(sid):
    path = session_dir(sid) / "claude-wake.json"
    return json.loads(path.read_text()) if path.exists() else {}


def save(sid, data):
    runs.atomic(session_dir(sid) / "claude-wake.json", json.dumps(data, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def locked(sid):
    runs.mkdir(session_dir(sid))
    with (session_dir(sid) / ".claude-wake.lock").open("a") as lock:
        if os.fstat(lock.fileno()).st_uid == os.getuid():
            os.fchmod(lock.fileno(), 0o664)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def identity(sid):
    row = runs.sessions(sid).get(sid, {})
    return [row.get("uid"), row.get("harness_pid"), row.get("harness_pid_start") or row.get("ts")]


def enabled(sid):
    return inbox.opted_in(sid) and inbox.conf(sid).get("FALLBACK_LEAD_HARNESS", runs.sessions(sid).get(sid, {}).get("harness", "claude-code")) == "claude-code" and inbox.claude_delivery(sid) == "cron"


def timer_finished(sid, timer_at):
    try:
        finished = runs.stamp(inbox.heartbeat().read_text().strip()) >= runs.stamp(timer_at)
        health = inbox.heartbeat().with_suffix(".json")
        if health.exists():
            finished = finished and not any(error.get("session_id") == sid for error in json.loads(health.read_text()).get("errors", []))
        return finished
    except (OSError, ValueError):
        return False


def paused(sid, data):
    return data.get("status") == "handoff" and (data.get("expiry_count", 0) >= 3 or not timer_finished(sid, data["timer_at"]))


def resume(sid, at=None):
    """只供主控明確執行 claude-plan --resume；一般 hook 不解除停止。"""
    if not enabled(sid):
        return
    at = at or dt.datetime.now().astimezone()
    with locked(sid) as held:
        if held:
            data = load(sid)
            if data.get("status") == "handoff":
                data.update(status="resumed", resumed_at=runs.now(), retry_count=0, expiry_count=0)
                save(sid, data)
            offered = data.get("proposal") or {}
            if not data.get("job_id") and data.get("status") in ("offered", "retry-offered") and offered.get("identity") == identity(sid) and runs.stamp(offered["at"]) <= at:
                # 主控已依提示確認沒有建立，才解除未確認提議；不撤除已登記的延後叫醒。
                data.update(offered, job_id=None, status="missing", deleted_at=at.isoformat(),
                            delete_reason="主控 --resume 確認未建立")
                save(sid, data)


def fallback_after(at):
    target = at.replace(second=0, microsecond=0)
    while target <= at or target.minute not in (14, 44):
        target += dt.timedelta(minutes=1)
    return target


def next_wake(sid, at, force_running=False, recover=False, monitor=None):
    """at 必須含時區；輸出名義時間與實際 CronCreate 時間。"""
    settings = inbox.conf(sid)
    monitor = monitor if monitor is not None else dict(deadline=time.monotonic() + 0.8)
    if "observation" not in monitor:
        reasons = []
        running = force_running or has_running(sid, reasons, monitor=monitor)
        for row in background.check_processes(sid, at, monitor=monitor):
            if row["status"] != "running" or row["meta"].get("notify") != "self":
                running = True
                reasons.append(dict(reason="process", item_id=row["path"].stem,
                                    scope=row["scope"], status=row["status"]))
        monitor["observation"] = running, reasons
    running, observed = monitor["observation"]
    running = force_running or running
    reasons = ([dict(reason="forced")] if force_running else []) + list(observed)
    dnd = importlib.import_module("dnd")
    requests = dnd.pending_requests(sid)
    running = running or bool(requests)
    if requests:
        reasons.append(dict(reason="dnd-pending", request_ids=[r["content"].get("req_id") for r in requests]))
    try:
        runs.atomic(session_dir(sid) / "claude-wake-audit.json",
                    json.dumps(dict(at=at.isoformat(), running=running, running_reason=reasons), ensure_ascii=False) + "\n")
    except OSError as error:
        print(f"⚠ 叫醒稽核寫入失敗（{type(error).__name__}），本次略過稽核。", file=sys.stderr)
    if running and not recover:
        minutes = interval(settings, "FALLBACK_WAKE_RUNNING_MIN", 30, 1440)
        nominal, reason = at.replace(second=0, microsecond=0) + dt.timedelta(minutes=minutes), "running"
        timer = fallback_after(at)
        wake = nominal.replace(second=0, microsecond=0)
        if wake.minute in (0, 30):
            wake -= dt.timedelta(minutes=1)
    else:
        candidates = []
        source = Path(settings.get("FALLBACK_BEADS_JSONL", str(runs.root().resolve().parent / ".beads/issues.jsonl")))
        if not source.is_absolute():
            source = runs.root().resolve().parent / source
        for line in source.read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                raise ValueError("Beads 匯出檔的任務格式不合法")
            if row.get("status") == "closed" or "ready-for-human" in (row.get("labels") or []) or not waiting.in_scope(row["id"], settings.get("FALLBACK_SCOPE_ROOTS", "").split()):
                continue
            for field, advance in (("defer_until", 0), ("due_at", 24)):
                if row.get(field):
                    target = runs.stamp(row[field]).astimezone(at.tzinfo) - dt.timedelta(hours=advance)
                    if target > at or recover:
                        candidates.append((target, field + ":" + row["id"]))
            for condition in str((row.get("metadata") or {}).get("gate_when") or "").split():
                if condition.startswith("time:"):
                    target = waiting.gate_time(condition[5:]).astimezone(at.tzinfo)
                    if target > at or recover:
                        candidates.append((target, "gate_when:" + row["id"]))
        digest = runs.root() / "global/herdr-daily-digest.md"
        item = background.read_item(digest) if digest.is_file() else None
        if item and item[0].get("status") == "active":
            # 先算本地日期與鐘面時間，再由 OS 取得目標日期的偏移，避免沿用當下 DST。
            local_now = at.astimezone().replace(tzinfo=None)
            target = next((local_now.replace(hour=h, minute=0, second=0, microsecond=0)
                           for h in (9, 16) if local_now.replace(hour=h, minute=0, second=0, microsecond=0) > local_now),
                          (local_now + dt.timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0))
            candidates.append((target.astimezone(), "daily-digest"))
        old = load(sid)
        if recover and old.get("status") in ("missing", "handoff", "resumed") and old.get("identity") == identity(sid) and runs.stamp(old["at"]) <= at:
            # 遺失的在跑保險／清單保留原 timer 時刻；任務時間則以上面的現行 Beads 為準。
            if old.get("reason") == "running" or (old.get("reason") == "daily-digest" and item and item[0].get("status") == "active"):
                candidates.append((runs.stamp(old["nominal"]).astimezone(at.tzinfo), old["reason"]))
        if not candidates:
            return None
        nominal, reason = min(candidates)
        timer = nominal if reason == "daily-digest" else fallback_after(nominal)
        if recover and reason == "running":
            timer = runs.stamp(old["timer_at"])
        wake = timer + dt.timedelta(minutes=2)
    expiries = [runs.stamp(r['content']['expires_at']) for r in requests if not r.get('deferred') and r['content'].get('v') != 3]
    if expiries:
        expiry = min(expiries)
        expiry_timer = fallback_after(expiry)
        expiry_wake = expiry_timer + dt.timedelta(minutes=2)
        if expiry_wake < wake:
            nominal, timer, wake, reason = expiry, expiry_timer, expiry_wake, "dnd-expiry"
    if wake <= at:
        wake = at.replace(second=0, microsecond=0) + dt.timedelta(minutes=1)
        if wake.minute in (0, 30):
            wake += dt.timedelta(minutes=1)
    return dict(at=wake.isoformat(), nominal=nominal.isoformat(), timer_at=timer.isoformat(), reason=reason, retry_count=0)


def proposal(sid, at, force_running=False, recover=False, monitor=None):
    monitor = monitor if monitor is not None else dict(deadline=time.monotonic() + 0.8)
    plan = next_wake(sid, at, force_running, monitor=monitor)
    if recover:
        overdue = next_wake(sid, at, force_running, recover=True, monitor=monitor)
        if overdue and (plan is None or runs.stamp(overdue["at"]) < runs.stamp(plan["at"])):
            plan = overdue
    if plan is None:
        return None
    return parameters(sid, plan)


def parameters(sid, plan):
    token = hashlib.sha256(json.dumps([sid, identity(sid), plan], sort_keys=True).encode()).hexdigest()[:16]
    command = shlex.join(["uv", "run", "--python", "3.14", "--no-project", "python", str(Path(__file__).with_name("inbox.py").resolve()), "claude-tick", "--session", sid, "--wake", token])
    instruction = "讀 inbox、處理並 ack。" if inbox.conf(sid).get("FALLBACK_INSURANCE", "on") == "off" else "單次叫醒才讀 inbox、處理並 ack；保險回合只補漏排，不讀 inbox。"
    prompt = f"[自動排程，不是使用者訊息；zrbw-wake:{sid}:{token}] 執行固定命令 `{command}`。{instruction}只照輸出行動或建立單次叫醒，不重跑狀態檢查、不 sleep。"
    # CronCreate 欄位依主機本地時區解讀；所有來源（含 UTC 到期及重試）都在此轉換。
    wake = dt.datetime.fromisoformat(plan["at"]).astimezone()
    return dict(plan, token=token, identity=identity(sid), params=dict(cron=f"{wake.minute} {wake.hour} {wake.day} {wake.month} *", prompt=prompt, recurring=False))


def unconfirmed(plan, kind, sid):
    next_step = f"確認不存在後執行 inbox.py claude-plan --session {sid} --resume 取得新提議" if kind == "叫醒" else "沒有就重新執行 claude-plan 取得新提議"
    return f"⚠ {kind}提議 {plan['at']} 未確認建立，停止重提；交主控先 CronList 確認；有就沿用，{next_step}。"


def delayed(sid, data, at):
    return bool(data.get("job_id") and data.get("status") == "armed" and data.get("identity") == identity(sid)
                and runs.stamp(data["at"]) <= at)


def delayed_message(data, at):
    if at - runs.stamp(data["at"]) > dt.timedelta(minutes=30):
        return f"⚠ 單次叫醒 {data['job_id']} 延後超過 30 分鐘仍未收到 tick；先 CronList 確認，有就沿用，沒有就重新執行 claude-plan 取得新提議。"
    return f"單次叫醒 {data['job_id']} 延後中；等 claude-tick 收到已登記的 token，不重建。"


def delayed_once(sid, data, at):
    if at - runs.stamp(data["at"]) <= dt.timedelta(minutes=30):
        return delayed_message(data, at)
    key = [data.get("job_id"), data.get("token"), data.get("identity")]
    if data.get("delayed_reminded_job") == key:
        return ""
    data["delayed_reminded_job"] = key
    save(sid, data)
    return delayed_message(data, at)


def propose(sid, at=None):
    if not enabled(sid):
        return None
    at = at or dt.datetime.now().astimezone()
    with locked(sid) as held:
        if not held:
            return None
        data = load(sid)
        if paused(sid, data):
            return None
        if delayed(sid, data, at):
            return None
        offered = data.get("proposal")
        if not data.get("job_id") and offered and data.get("status") in ("offered", "retry-offered") and offered.get("identity") == identity(sid):
            return offered
        plan = proposal(sid, at)
        data["proposal"] = plan
        data.pop("proposal_withdrawn_at", None)
        save(sid, data)
        return plan


def once_reminder(sid, at=None, force_running=False, recover=False, monitor=None):
    if not enabled(sid):
        return ""
    at = at or dt.datetime.now().astimezone()
    with locked(sid) as held:
        if not held:
            return ""
        data = load(sid)
        if paused(sid, data):
            return ""
        if delayed(sid, data, at):
            return delayed_once(sid, data, at)
        plan = proposal(sid, at, force_running, recover=(recover or data.get("status") in ("missing", "handoff", "resumed")) and not force_running, monitor=monitor)
        offered = data.get("proposal")
        if not data.get("job_id") and offered and data.get("status") in ("offered", "retry-offered") and offered.get("identity") == identity(sid):
            # ponytail: 未確認就固定同一 token；過期只警示主控排查，不直接重建舊 cron 日期。
            if runs.stamp(offered["at"]) <= at:
                return unconfirmed(offered, "叫醒", sid)
            plan = offered
        if plan is None or (data.get("job_id") and data.get("identity") == identity(sid) and runs.stamp(data["at"]) <= runs.stamp(plan["at"])):
            if data.get("job_id") and offered and offered.get("token") != data.get("token") and not data.get("proposal_withdrawn_at"):
                # 保留提議只為辨識遲到的建立回應；原有叫醒仍有效，不再要求刪建。
                data["proposal_withdrawn_at"] = at.isoformat()
                save(sid, data)
            return ""
        data["proposal"] = plan
        data.pop("proposal_withdrawn_at", None)
        if not data.get("job_id"):
            data["status"] = "retry-offered" if plan.get("retry_count") else "offered"
        save(sid, data)
        remove = '先 CronDelete ' + json.dumps(dict(id=data["job_id"])) + '，成功後再建立；' if data.get("job_id") and data.get("identity") == identity(sid) else ""
        return remove + "CronCreate " + json.dumps(plan["params"], ensure_ascii=False)


def insurance_proposal(sid, at):
    hours = insurance_hours(sid)
    if hours is None:
        return None
    cron = f"16 */{hours} * * *"
    target = at.replace(minute=16, second=0, microsecond=0)
    while target <= at or target.hour % hours:
        target += dt.timedelta(hours=1)
    plan = parameters(sid, dict(at=target.isoformat(), nominal=target.isoformat(), timer_at=fallback_after(at).isoformat(), reason="insurance", retry_count=0))
    # 循環保險不跟每次規劃時間改 token；同一主控程序的 CronList 可以補回漏登記。
    token = hashlib.sha256(json.dumps([sid, identity(sid), "insurance", cron]).encode()).hexdigest()[:16]
    plan["params"]["prompt"] = plan["params"]["prompt"].replace(plan["token"], token)
    plan.update(token=token)
    plan["params"].update(cron=cron, recurring=True)
    return plan


def insurance_reminder(sid, at):
    if not enabled(sid):
        return ""
    with locked(sid) as held:
        if not held:
            return ""
        data = load(sid)
        old = data.get("insurance") or {}
        plan = insurance_proposal(sid, at)
        if plan is None:
            data.update(insurance_proposal=None, insurance_offer_count=0)
            save(sid, data)
            return "保險已關閉：CronDelete " + json.dumps(dict(id=old["job_id"])) if old.get("job_id") and old.get("identity") == identity(sid) else ""
        if paused(sid, data):
            return ""
        if old.get("job_id") and old.get("identity") == identity(sid) and old.get("params") == plan["params"] and at - runs.stamp(old["created_at"]) < dt.timedelta(days=6):
            return ""
        offered = data.get("insurance_proposal") or {}
        count = data.get("insurance_offer_count", 0)
        if count and offered.get("identity") == identity(sid) and offered.get("params") == plan["params"]:
            plan = offered
        else:
            count = 0
        if count >= 3:
            return unconfirmed(plan, "保險", sid)
        data.update(insurance_proposal=plan, insurance_offer_count=count + 1)
        save(sid, data)
        remove = "先 CronDelete " + json.dumps(dict(id=old["job_id"])) + "，成功後再建立；" if old.get("job_id") and old.get("identity") == identity(sid) else ""
        return remove + "CronCreate " + json.dumps(plan["params"], ensure_ascii=False)


def reminder(sid, at=None, force_running=False, monitor=None):
    at = at or dt.datetime.now().astimezone()
    return "\n".join(text for text in (once_reminder(sid, at, force_running, monitor=monitor), insurance_reminder(sid, at)) if text)


def post_tool(payload):
    """依實測原生 PostToolUse 成功回應綁定／撤除；登記失敗不攔工具。"""
    sid = runs.session(payload["session_id"])
    if not enabled(sid):
        return ""
    tool, params, response = payload.get("tool_name"), payload.get("tool_input") or {}, payload.get("tool_response") or {}
    if tool == "CronCreate" and "zrbw-wake:" not in params.get("prompt", ""):
        return "這個排程不是叫醒用的；要提醒的事改掛 Beads（waiting-lead＋延後時間，任務放進 scope.conf）；排程只在這個 session 有效，內容會留在對話脈絡中，直到對話被壓縮。"
    if isinstance(response, str):
        response = json.loads(response)
    with locked(sid) as held:
        if not held:
            return ""
        data = load(sid)
        messages = []
        for key, plan in (("once", data.get("proposal")), ("insurance", data.get("insurance_proposal"))):
            target = data if key == "once" else data.setdefault("insurance", {})
            consumed = key == "once" and plan and data.get("status") == "fired" and data.get("token") == plan["token"]
            if tool == "CronCreate" and plan and params == plan["params"] and response.get("recurring") is plan["params"]["recurring"]:
                job = response.get("id")
                if not isinstance(job, str) or len(job) != 8 or not all(c in "0123456789abcdef" for c in job):
                    raise ValueError("CronCreate 回應沒有合法 job id")
                if key == "once" and (paused(sid, data) or consumed or data.get("proposal_withdrawn_at")):
                    messages.append("⚠ 叫醒已處理、提議已收回或補排已停止，移除遲到的建立項：CronDelete " + json.dumps(dict(id=job)))
                    continue
                if target.get("job_id") and target.get("identity") == identity(sid) and target["job_id"] != job:
                    messages.append("⚠ 已有待觸發叫醒，移除重複新項：CronDelete " + json.dumps(dict(id=job)))
                else:
                    target.update(plan, job_id=job, created_at=runs.now(), status="armed")
                    if key == "insurance":
                        data["insurance_offer_count"] = 0
                        target["expires_at"] = (runs.stamp(target["created_at"]) + dt.timedelta(days=7)).isoformat()
            elif tool == "CronDelete" and target.get("job_id") and params.get("id") == target["job_id"] and response.get("id") == target["job_id"]:
                target.update(job_id=None, status="deleted", deleted_at=runs.now(), delete_reason="CronDelete 成功")
            elif tool == "CronList" and isinstance(response.get("jobs"), list):
                jobs = response["jobs"]
                if plan:
                    matches = [job for job in jobs if job.get("prompt") == plan["params"]["prompt"] and job.get("cron") == plan["params"]["cron"]]
                    if key == "insurance":
                        data["insurance_offer_count"] = 0
                    if key == "once" and data.get("proposal_withdrawn_at"):
                        messages += ["⚠ 提議已收回，移除遺留項：CronDelete " + json.dumps(dict(id=job["id"])) for job in matches]
                        matches = []
                    if key == "once" and (paused(sid, data) or consumed):
                        messages += ["⚠ 叫醒已處理或補排已停止，移除遺留項：CronDelete " + json.dumps(dict(id=job["id"])) for job in matches]
                        continue
                    if key == "once" and not matches and not target.get("job_id") and data.get("status") in ("offered", "retry-offered"):
                        target.update(plan, job_id=None, status="missing", deleted_at=runs.now(), delete_reason="CronList 已確認未建立")
                    if matches and not target.get("job_id"):
                        target.update(plan, job_id=matches[0]["id"], created_at=runs.now(), status="armed")
                        if key == "insurance":
                            target["created_at"] = (dt.datetime.now(runs.UTC) - dt.timedelta(days=6)).isoformat()
                    messages += ["⚠ 重複叫醒：CronDelete " + json.dumps(dict(id=job["id"])) for job in matches if job["id"] != target.get("job_id")]
                if target.get("job_id") and not any(job.get("id") == target["job_id"] for job in jobs):
                    target.update(job_id=None, status="missing", deleted_at=runs.now(), delete_reason="CronList 已確認不存在")
                    if key == "once":
                        target["expiry_count"] = target.get("expiry_count", 0) + 1
                        if target["expiry_count"] >= 3:
                            target.update(status="handoff", handoff_reason="單次叫醒連續確認遺失，兩次補排用盡")
                            messages.append("⚠ 單次叫醒連續確認遺失，已補排 2 次；停止補排，交主控查叫醒鏈，查明後用 claude-plan --resume 解除。")
        save(sid, data)
        return "\n".join(messages)


def tick(sid, token, at=None):
    if not enabled(sid):
        return
    at = at or dt.datetime.now().astimezone()
    with locked(sid) as held:
        if not held:
            return
        data = load(sid)
        insurance = data.get("insurance") or {}
        offered = data.get("insurance_proposal") or {}
        if token == offered.get("token") and offered.get("identity") == identity(sid) and not (insurance.get("job_id") and insurance.get("token") == token and insurance.get("identity") == identity(sid)):
            if insurance_hours(sid) is None:
                return
            data["insurance_offer_count"] = 3
            save(sid, data)
            print(unconfirmed(offered, "保險", sid), flush=True)
            return
        if token == insurance.get("token") and insurance.get("job_id") and insurance.get("identity") == identity(sid):
            if insurance_hours(sid) is None:
                return
            last = insurance.get("last_fire")
            if last and (at - runs.stamp(last)).total_seconds() < 60:
                return
            insurance["last_fire"] = at.isoformat()
            save(sid, data)
            if data.get("job_id") and data.get("identity") == identity(sid):
                message = delayed_once(sid, data, at) if delayed(sid, data, at) else ""
                print(message or "已有待觸發的單次叫醒；保險略過，不讀 inbox。", flush=True)
                return
            repair = True
        else:
            repair = False
            active = data if data.get("job_id") else data.get("proposal") or {}
            if not data.get("job_id") and data.get("status") not in ("offered", "retry-offered"):
                return
            if token != active.get("token") or active.get("identity") != identity(sid):
                return
            data.update(active, job_id=None, status="fired", fired_at=runs.now(), expiry_count=0)
            save(sid, data)
            if not timer_finished(sid, data["timer_at"]):
                count = data.get("retry_count", 0)
                if count >= 2:
                    data.update(status="handoff", handoff_reason="timer 尚未完成，兩次補排用盡")
                    save(sid, data)
                    print("⚠ timer 心跳仍早於排定時間，已補排 2 次；停止補排，交主控查 timer。", flush=True)
                else:
                    if at < runs.stamp(data["timer_at"]):
                        target = fallback_after(at) + dt.timedelta(minutes=2)
                    else:
                        target = at.replace(second=0, microsecond=0) + dt.timedelta(minutes=5)
                    if target.minute in (0, 30):
                        target += dt.timedelta(minutes=1)
                    plan = parameters(sid, dict(at=target.isoformat(), nominal=data["nominal"], timer_at=data["timer_at"], reason=data["reason"], retry_count=count + 1))
                    data.update(proposal=plan, status="retry-offered")
                    data.pop("proposal_withdrawn_at", None)
                    save(sid, data)
                    print("⚠ timer 心跳早於排定時間，補排 " + str(count + 1) + "/2；CronCreate " + json.dumps(plan["params"], ensure_ascii=False), flush=True)
                return
    if repair:
        text = once_reminder(sid, at, recover=True)
        print(text or ("⚠ 補排已停止，交主控查明後解除；保險不讀 inbox。" if paused(sid, load(sid)) else "沒有可排的下一次叫醒；保險略過，不讀 inbox。"), flush=True)
        return
    runs.append(sid, "session_activity", harness="claude-code", source="claude-tick")
    with inbox.locked(sid) as path:
        if not inbox.opted_in(sid):
            return
        for row in inbox.pending_locked(path):
            if not inbox.delivery_due(row, at):
                continue
            try:
                print("[自動排程，不是使用者訊息]\n" + Path(row["path"]).read_text(), flush=True)
            except (OSError, UnicodeError) as error:
                if row['kind'] != 'card':
                    raise
                print(f'收件匣 card 讀取失敗：{row["seq_written"]} {error}', file=sys.stderr)
                continue
            current = row if row['kind'] == 'card' else inbox.state(path, row["kind"])
            inbox.mark_presented(path, row["kind"], current, "claude-cron")
    text = reminder(sid, at)
    print(text or "沒有在跑代理或排定時間；不排新的單次叫醒，保險依設定處理，等對話或派工 hook 重新檢查。", flush=True)
