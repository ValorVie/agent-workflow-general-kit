#!/usr/bin/env python3
"""把 Beads 裡有日期的未結案任務單向同步到 Google 行事曆，給使用者看任務安排。

Beads 是唯一來源，行事曆只是顯示：在行事曆上改的東西，下一輪會被蓋回去。
不掛在任何「寫 Beads」的動作上；每次執行都重新讀 Beads、算出行事曆該有的樣子，再和行事曆對帳。

執行身分：acme-manager 的 execuser。Beads 只讀（bd list）。行事曆只動設定檔列出的那幾個、而且帶自己標記的事件。
預設只印計畫，--apply 才寫行事曆。sync 的訊息全部走 stderr、stdout 不印東西：排程用 monitor.py run 跑，
它把 stdout 的每一行都當成一則告警；失敗靠結束碼讓它連續幾輪後告警。細節寫在狀態目錄的 last-error.txt。

用法：
  uv run --python 3.14 --no-project beads-calendar-sync.py sync [--apply] [--full] [--allow-shrink]
  uv run --python 3.14 --no-project beads-calendar-sync.py selftest
設定：tools/lead-monitors/beads-calendar-sync.json。設計：docs/records/acme-arch-zjoxa.2/design-calendar-sync-r1.md。
結束碼：0 正常；1 行事曆讀寫中斷、讀回不符、事件編號被別的事件佔用或沒料到的錯誤；2 gws 要重新登入；
        3 讀 Beads 失敗、清單核對不過或被防呆擋下（這幾種都不動行事曆）。
        跑到一半狀態目錄不見（排程已撤除）時，不管原本是哪一種都停手回 0。
"""
import argparse, base64, collections, datetime as dt, fcntl, hashlib, json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
DEFAULT_CONF = os.path.join(REPO, "tools", "lead-monitors", "beads-calendar-sync.json")
CALS = ("user", "due", "wait")           # 要你做的、到期日、延後與等主控
OPEN = ("open", "in_progress", "deferred", "blocked")
RETRY_REASONS = ("rateLimitExceeded", "userRateLimitExceeded", "backendError", "internalError")
NOTE = "由 acme-manager 單向同步自 Beads。在這裡改的東西會被蓋回去；要改請改 Beads 的任務。"


class AuthError(Exception):
    pass


class Foreign(Exception):
    """要寫的事件編號已經被不是這支工具建立的事件佔用。"""


def say(*a):
    print(*a, file=sys.stderr)


def retired(conf):
    """排程被撤除時狀態目錄會被刪。已經在跑的這一輪一看到就停手、回 0：不再寫、不算失敗、不把目錄建回來。"""
    if os.path.isdir(conf["state_dir"]):
        return False
    say("狀態目錄不在了：排程已撤除，這一輪停手")
    return True


def fail(conf, rc, summary, detail=""):
    """失敗時 stderr 只印固定的摘要，外部工具的原文寫進狀態目錄的檔案：monitor.py 會把 stderr 的尾巴放進告警。"""
    if retired(conf):
        return 0
    path = os.path.join(conf["state_dir"], "last-error.txt")
    try:                                         # 不建目錄：狀態目錄不在代表排程被撤除了，不把它建回來
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), 0o600)         # 裡面有外部工具的錯誤原文，只給自己讀（狀態目錄是群組可讀的）
            f.write("%s\n%s\n%s\n" % (dt.datetime.now(dt.timezone.utc).isoformat(), summary, detail))
    except OSError:
        pass
    say("%s；細節在 %s" % (summary, path))
    return rc


def task_order():
    """載入同目錄的 task-order.py（檔名有連字號，不能直接 import）。不經 beads_waiting，免得帶進用不到的模組。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("task_order", os.path.join(HERE, "task-order.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def eid(task, field):
    """行事曆事件編號只收 a-v 與 0-9；同一件任務同一個欄位永遠得到同一個編號。"""
    return base64.b32hexencode(("%s|%s" % (task, field)).encode()).decode().lower().rstrip("=")


def short(task):
    return task[9:] if task.startswith("acme-arch-") else task


def event(task, field, day, title, desc):
    return {"summary": title[:240], "description": desc + "\n\n" + NOTE,
            "start": {"date": day.isoformat()}, "end": {"date": (day + dt.timedelta(days=1)).isoformat()},
            "transparency": "transparent", "reminders": {"useDefault": False}, "status": "confirmed",
            "extendedProperties": {"private": {"src": "beads", "task": task, "field": field}}}


def sig(e):
    """這支工具管的欄位的指紋。要寫的內容和行事曆回傳的事件用同一個算法，所以比的是行事曆上實際的內容，
    不是事件自己帶的記號：有人在行事曆上改了標題或日期，這裡就會不一樣。"""
    pr = (e.get("extendedProperties") or {}).get("private") or {}
    rows = [e.get("summary"), e.get("description"), (e.get("start") or {}).get("date"), (e.get("end") or {}).get("date"),
            e.get("transparency"), e.get("status"), (e.get("reminders") or {}).get("useDefault"),
            (e.get("reminders") or {}).get("overrides") or [],      # 有人加了自訂提醒要看得出來；空的和沒有這一欄算一樣
            pr.get("src"), pr.get("task"), pr.get("field")]
    return hashlib.sha1(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:16]


def desired(issues, now, conf, to):
    """算出三個行事曆該有的事件。回傳 {行事曆代號: {事件編號: 內容}} 與給摘要用的計數。"""
    tz = to.TZ
    today = now.astimezone(tz).date()
    day = lambda s: (to.ts(s).astimezone(tz).date() if to.ts(s) else None)
    cards = [i for i in issues if i.get("issue_type") == "gate" and "human" in (i.get("labels") or [])]
    tasks = [i for i in issues if i.get("issue_type") != "gate"]
    by = {i["id"]: i for i in tasks}
    rows = to.rank(tasks, now=now, conf=to.load_conf())
    info = {r["id"]: r for r in rows}
    carded = {(to.md(c).get("source_task") or "") for c in cards}
    out = {k: {} for k in CALS}
    cut = int(conf.get("description_chars", 800))

    def put(cal, task, field, d, title, lines, body_text=""):
        text = "\n".join(lines) + ("\n\n" + body_text.strip()[:cut] if body_text and body_text.strip() else "")
        out[cal][eid(task, field)] = event(task, field, d, title, text + "\n\nbd show " + task)

    def user_day(d):
        """要使用者做的事過期了還沒做，就留在今天那一格，不然看今天的行程會看不到。"""
        return (today, "逾期%d天｜" % (today - d).days) if d < today else (d, "")

    for c in cards:
        d = day(c.get("due_at")) or day(c.get("defer_until"))
        if not d:
            continue
        ask = to.md(c).get("ask") if isinstance(to.md(c).get("ask"), dict) else {}
        kind = "執行" if ask.get("kind") == "execution" else "決定"
        show, late = user_day(d)
        lines = ["要你%s的卡｜原定 %s" % (kind, d.isoformat()), "來源任務 %s" % (to.md(c).get("source_task") or "沒寫")]
        if ask.get("recommended"):
            lines.append("建議 %s" % ask["recommended"])
        put("user", c["id"], "card", show, "%s%s｜%s｜%s" % (late, kind, short(c["id"]), c.get("title") or ""), lines, c.get("description") or "")

    for i in tasks:
        r = info.get(i["id"]) or {}
        st = r.get("state") or "?"
        d_defer, d_due = day(i.get("defer_until")), day(i.get("due_at"))
        # 名次不寫進每個事件：前面結案一件，後面每一件的名次都會變，等於整個行事曆重寫。名次只放在「今天的安排」
        head = ["狀態 %s｜嚴重 %s 緊急 %s 複雜 %s" % (st, r.get("sev") or "-", r.get("urg") or "-", r.get("cx") or "-")]
        title = "%s｜%s" % (short(i["id"]), i.get("title") or "")
        mine = st == "等使用者" and i["id"] not in carded     # 有決策卡的由卡代表，不重複放
        if d_defer and mine:
            show, late = user_day(d_defer)
            put("user", i["id"], "defer", show, late + title, head + ["等你；原定 %s 再問" % d_defer.isoformat()])
        elif d_defer and (st.startswith("延後") or st == "等主控"):
            put("wait", i["id"], "defer", d_defer, title, head + ["延後到 %s 再看" % d_defer.isoformat()])
        if d_due and mine and not d_defer:
            show, late = user_day(d_due)
            put("user", i["id"], "due", show, late + "到期｜" + title, head + ["等你；到期日 %s" % d_due.isoformat()])
        elif d_due:
            put("due", i["id"], "due", d_due, "到期｜" + title, head + ["到期日 %s" % d_due.isoformat()])

    # 今天的安排：沒有日期的工作在行事曆上看不到，用每天一筆補上
    line = lambda r: "%s %s" % (short(r["id"]), (by[r["id"]].get("title") or "")[:60])
    running = [r for r in rows if r["state"] == "在跑"]
    queue = [r for r in rows if r["state"] in ("可派", "排隊中") and r.get("rank")]
    undated = [r for r in rows if r["state"] == "等使用者" and r["id"] not in carded
               and not by[r["id"]].get("defer_until") and not by[r["id"]].get("due_at")]
    undated_cards = [c for c in cards if not (c.get("due_at") or c.get("defer_until"))]
    waiting_user = len(out["user"]) + len(undated) + len(undated_cards)
    top = int(conf.get("queue_top", 10))
    lines = ["同步確認到 %s" % now.astimezone(tz).strftime("%m/%d %H 時"), "",
             "在跑 %d 件" % len(running)] + ["- " + line(r) for r in running[:40]]
    lines += ["", "排隊最前面 %d 件（共 %d 件）" % (min(top, len(queue)), len(queue))]
    lines += ["%d. %s（%s）" % (r["rank"], line(r), r["state"]) for r in queue[:top]]
    lines += ["", "等你、沒有日期 %d 件" % (len(undated) + len(undated_cards))]
    lines += ["- " + line(r) for r in undated[:40]] + ["- 卡 %s %s" % (short(c["id"]), (c.get("title") or "")[:60]) for c in undated_cards[:20]]
    key = eid("today", today.isoformat())
    out["user"][key] = event("today", "today", today,
                             "今天的安排｜在跑 %d、排隊 %d、等你 %d" % (len(running), len(queue), waiting_user), "\n".join(lines))
    counts = {k: len(v) for k, v in out.items()}
    counts.update(open_issues=len(issues), cards=len(cards), running=len(running), queue=len(queue))
    return out, counts


def fingerprint(want):
    rows = sorted((cal, e, sig(b)) for cal, evs in want.items() for e, b in evs.items())
    return hashlib.sha1(json.dumps(rows).encode()).hexdigest()


def plan(want, have, today, keep_days):
    """want：desired() 的結果；have：{行事曆代號: {事件編號: {sig, field, day}}}。回傳要寫的與要刪的。"""
    cutoff = (today - dt.timedelta(days=keep_days)).isoformat()
    ups = [(cal, e, b) for cal, evs in want.items() for e, b in evs.items()
           if (have.get(cal, {}).get(e) or {}).get("sig") != sig(b)]
    dels = []
    for cal, evs in have.items():
        for e, a in evs.items():
            if e in want.get(cal, {}):
                continue
            if a.get("field") == "today" and (a.get("day") or "") >= cutoff:
                continue                    # 前幾天的「今天的安排」留著當紀錄，過了保留天數才刪
            dels.append((cal, e))
    return ups, dels


def shrink_blocked(dels, have, ratio):
    """任何一個行事曆要刪掉的達到它現有的一半就擋（正好一半也擋）。逐個行事曆看，不看總數。
    這是第二道：第一道是 read_issues() 的件數核對。大量任務同時結案或延後日同時到期也會被擋，
    那時由人確認後加 --allow-shrink 跑一次。"""
    for cal, evs in have.items():
        n = sum(1 for c, _ in dels if c == cal)
        if n and n >= len(evs) * (1 - ratio):
            return True
    return False


# ---- 以下會碰到外面：bd 與 gws ----

def bd_json(repo, *args):
    r = subprocess.run(["bd", *args, "--json"], capture_output=True, text=True, cwd=repo, timeout=120)
    if r.returncode:
        raise RuntimeError("bd %s 失敗：%s" % (args[0], r.stderr.strip()[-300:]))
    return json.loads(r.stdout)


def read_issues(repo, bd=bd_json, tries=2):
    """讀未結案的任務與閘門，並在讀清單之前、之後各查一次各狀態的件數（bd count）。三者有一個不一樣就當成沒讀到：
    清單不完整時，少掉的任務會被當成結案而從行事曆刪掉，或從「今天的安排」消失。只在讀完之後查一次不夠：
    清單漏了一件、同時另一件剛好結案，數字會湊巧對上。期間剛好有人改任務也會對不上，所以重讀一次。"""
    def counts():
        g = bd(repo, "count", "--by-status")
        g = g.get("groups") if isinstance(g, dict) else None
        if not isinstance(g, list) or not all(isinstance(x, dict) for x in g):
            return None
        return {x.get("group"): x.get("count") for x in g if x.get("group") in OPEN and x.get("count")}
    why = ""
    for _ in range(tries):
        before = counts()
        issues = bd(repo, "list", "--status", ",".join(OPEN), "--limit", "0", "--include-gates")
        after = counts()
        if before is None or after is None or not isinstance(issues, list) or not all(isinstance(i, dict) for i in issues):
            why = "回應的格式不對"
            continue
        got = dict(collections.Counter(i.get("status") for i in issues))
        ids = [i.get("id") for i in issues]
        if got == before == after and all(ids) and len(set(ids)) == len(ids):
            return issues
        why = "清單 %s、讀之前的件數 %s、讀之後的件數 %s、編號重複或空白 %d" % (got, before, after, len(ids) - len(set(i for i in ids if i)))
    raise RuntimeError("Beads 清單和件數統計對不上：" + why)


def bd_show(repo, ids):
    r = subprocess.run(["bd", "show", *ids, "--json"], capture_output=True, text=True, cwd=repo, timeout=120)
    return r.stdout, r.stderr


def still_open(repo, ids, show=bd_show, chunk=40):
    """ids 裡現在仍未結案的任務。read_issues() 的清單和件數是兩次查詢，中間有人改任務時可能件數剛好相同、成員不同；
    所以刪事件之前，清單裡沒有的任務要逐件問：查得到而且已經不是未結案狀態，或 bd 明說找不到，才算真的不在了。
    哪一件沒有明確答案就丟錯，不當成不在了。全部找不到時 bd 回的是 {"error": …}、結束碼 1，所以不看結束碼、看內容。"""
    alive = []
    for n in range(0, len(ids), chunk):
        part = ids[n:n + chunk]
        out, err = show(repo, part)
        try:
            rows = json.loads(out) if out.strip() else []
        except ValueError:
            rows = []
        seen = {r.get("id"): r.get("status") for r in rows if isinstance(r, dict)} if isinstance(rows, list) else {}
        for i in part:
            if isinstance(seen.get(i), str) and seen[i]:
                if seen[i] in OPEN:
                    alive.append(i)
            elif "Issue %s not found" % i not in err:
                raise RuntimeError("bd show 沒有回答 %s 的狀態" % i)
    return alive


class Gws:
    def __init__(self, path, cwd=None, tries=5):
        self.path, self.cwd, self.tries, self.calls, self.pause = path, cwd, tries, 0, time.sleep
        self.env = dict(os.environ, PATH=os.path.dirname(path) + os.pathsep + os.environ.get("PATH", ""))

    def run(self, cmd):
        # cwd 指到狀態目錄：gws 遇到空的回應（例如 delete）會在目前目錄寫一個空的 download.html（12/06 實測）
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=self.env, cwd=self.cwd)
        return p.stdout, p.stderr, p.returncode

    def call(self, *args, params=None, body=None, ok=()):
        """回傳 (資料, 錯誤碼)。ok 裡列出的錯誤碼當成正常結果回傳，其餘錯誤丟出例外。"""
        cmd = [self.path, "calendar", *args]
        if params is not None:
            cmd += ["--params", json.dumps(params, ensure_ascii=False)]
        if body is not None:
            cmd += ["--json", json.dumps(body, ensure_ascii=False)]
        for n in range(self.tries):
            self.calls += 1
            try:
                out, err, rc = self.run(cmd)
            except subprocess.TimeoutExpired:          # 逾時也重試：寫入其實成功的話，重試會走 409／update 那條路
                out, err, rc = "", "逾時 120 秒", 1
            i = out.find("{")
            try:
                d = json.loads(out[i:]) if i >= 0 else {}
            except json.JSONDecodeError:
                d = None
            if not isinstance(d, dict):
                d = {"error": {"code": 0, "reason": "badOutput", "message": out[:200]}}
            e = d.get("error") if isinstance(d.get("error"), dict) else None
            if not e and rc:                           # 結束碼不是 0 就是失敗，就算 stdout 看起來像正常的回應
                e = {"code": 0, "reason": "badExit", "message": "結束碼 %d：%s" % (rc, err.strip()[-200:])}
            if not e:
                return d, None
            code, reason, msg = e.get("code"), str(e.get("reason")), str(e.get("message"))
            if code == 401 or "invalid_grant" in msg or "authError" in reason:
                raise AuthError(msg[:200])
            if code in ok:
                return d, code
            if code in (429, 500, 502, 503, 504) or reason in RETRY_REASONS or reason in ("badOutput", "badExit"):
                if n < self.tries - 1:
                    self.pause(min(2 ** (n + 1), 30))
                continue
            raise RuntimeError("gws %s 失敗：%s %s %s" % (" ".join(args), code, reason, msg[:160]))
        raise RuntimeError("gws %s 重試 %d 次仍失敗：%s %s" % (" ".join(args), self.tries, code, reason))

    def list_own(self, cal_id):
        got, tok = {}, None
        while True:
            prm = {"calendarId": cal_id, "privateExtendedProperty": "src=beads", "maxResults": 2500, "showDeleted": False, "singleEvents": False}
            if tok:
                prm["pageToken"] = tok
            d, _ = self.call("events", "list", params=prm)
            if d.get("kind") != "calendar#events" or not isinstance(d.get("items"), list):
                raise RuntimeError("行事曆清單的回應不完整，不當成空的")     # 當成空的會以為事件都不見了
            for x in d["items"]:
                pr = (x.get("extendedProperties") or {}).get("private") or {}
                got[x["id"]] = {"sig": sig(x), "field": pr.get("field"), "task": pr.get("task"), "day": (x.get("start") or {}).get("date")}
            tok = d.get("nextPageToken")
            if not tok:
                return got

    def upsert(self, cal_id, e, body, listed):
        """listed：這個事件現在列得出來（清單只列帶自己標記的）。列不出來的先 insert，省一次呼叫。
        insert 回 409 表示編號已經有事件：先讀它，三個標記都和要寫的相同才用 update 救回來；證明不了是自己的就不碰。
        已刪除的事件官方只保證留著 id（Events 資源 status 欄的說明；12/06 實測剛刪除時標記還在）。標記不見的
        已刪除事件證明不了歸屬，一樣不碰：那一筆會每輪以失敗結束，由人處理。"""
        if not listed:
            _, code = self.call("events", "insert", params={"calendarId": cal_id}, body=dict(body, id=e), ok=(409,))
            if code != 409:
                return
            old, _ = self.call("events", "get", params={"calendarId": cal_id, "eventId": e})
            key = lambda x: tuple(((x.get("extendedProperties") or {}).get("private") or {}).get(k) for k in ("src", "task", "field"))
            if key(old) != key(body):
                raise Foreign(e)
        _, code = self.call("events", "update", params={"calendarId": cal_id, "eventId": e}, body=body, ok=(404,))
        if code == 404:
            self.call("events", "insert", params={"calendarId": cal_id}, body=dict(body, id=e))

    def delete(self, cal_id, e):
        self.call("events", "delete", params={"calendarId": cal_id, "eventId": e}, ok=(404, 410))


def load_conf(path):
    return json.load(open(path, encoding="utf-8"))


def save_json(path, data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def cmd_sync(a, conf, read=read_issues, gws=None, alive=still_open):
    """read、gws、alive 三個參數只給自測換掉外面那幾樣用。"""
    to = task_order()
    now = (to.ts(a.now) if a.now else None) or dt.datetime.now(dt.timezone.utc)   # 沒帶時區的當 UTC
    today = now.astimezone(to.TZ).date()
    state_path = os.path.join(conf["state_dir"], "state.json")
    lock_path = os.path.join(conf["state_dir"], "lock")
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say("上一輪還在跑，這一輪不做")
        return 0
    try:
        state = json.load(open(state_path, encoding="utf-8")) if os.path.exists(state_path) else {}
    except ValueError:                           # 狀態檔壞了就當第一次，這一輪整個重對
        state = {}
    if a.input and a.apply:
        say("--input 只能預覽：從檔案來的任務清單沒辦法核對完不完整")
        return 3
    try:
        issues = json.load(open(a.input, encoding="utf-8")) if a.input else read(conf["issues_repo"])
    except Exception as e:                       # 讀不到或核對不過，行事曆一筆都不動
        return fail(conf, 3, "讀 Beads 失敗或清單核對不過，行事曆沒有動", e)
    want, counts = desired(issues, now, conf, to)
    fp = fingerprint(want)
    last_full = to.ts(state.get("last_full"))
    full_due = not last_full or (now - last_full).total_seconds() >= float(conf.get("full_reconcile_hours", 6)) * 3600
    if a.apply and not a.full and not full_due and state.get("fp") == fp:
        say("沒有變：%s" % json.dumps(counts, ensure_ascii=False))
        return 0
    missing = [k for k in CALS if not conf["calendars"][k].get("id")]
    if missing:
        return fail(conf, 3, "設定檔缺行事曆編號，行事曆沒有動", missing)
    g = gws or Gws(conf["gws"], conf["state_dir"])
    done = 0
    ids = {k: conf["calendars"][k]["id"] for k in CALS}
    keep = int(conf.get("today_keep_days", 14))
    try:
        have = {k: g.list_own(ids[k]) for k in CALS}
        ups, dels = plan(want, have, today, keep)
        say("Beads %s｜行事曆現有 %s｜要寫 %d 筆、要刪 %d 筆" % (
            json.dumps(counts, ensure_ascii=False), {k: len(v) for k, v in have.items()}, len(ups), len(dels)))
        if shrink_blocked(dels, have, float(conf.get("shrink_guard_ratio", 0.5))) and not a.allow_shrink:
            return fail(conf, 3, "防呆：有一個行事曆要刪掉的事件達到它現有的一半，可能是 Beads 讀到的不完整。沒有動行事曆；確認無誤後手動加 --allow-shrink 跑一次",
                        "\n".join("%s 現有 %d 筆、要刪 %d 筆" % (k, len(have[k]), sum(1 for c, _ in dels if c == k)) for k in CALS))
        listed = {i.get("id") for i in issues}
        doubt = sorted({have[c][e].get("task") for c, e in dels if have[c][e].get("field") != "today"} - listed - {None})
        if doubt and not a.input:                # 要刪的事件，任務不在清單裡：逐件向 Beads 查證，仍未結案就是清單漏了
            try:
                missed = alive(conf["issues_repo"], doubt)
            except Exception as e:
                return fail(conf, 3, "查不到要刪的事件所屬任務的現況，行事曆沒有動", e)
            if missed:
                return fail(conf, 3, "Beads 清單漏了 %d 件仍未結案的任務，行事曆沒有動" % len(missed), "\n".join(missed))
        if not a.apply:
            for cal, e, b in ups[:12]:
                say("  寫 %-4s %s %s" % (cal, b["start"]["date"], b["summary"][:70]))
            for cal, e in dels[:8]:
                say("  刪 %-4s %s %s" % (cal, have[cal][e].get("day"), e[:24]))
            say("預覽結束，沒有寫入。加 --apply 才寫")
            return 0
        t0, cap, budget = time.monotonic(), int(conf.get("max_writes_per_run", 800)), float(conf.get("run_budget_seconds", 1200))
        if ups or dels:
            save_json(state_path, dict(state, fp=""))     # 動手前先作廢上次的指紋：中途斷掉或沒寫完，下一輪一定整輪重對
        touched, foreign = set(), []
        for kind, item in [("u", x) for x in ups] + [("d", x) for x in dels]:
            if done >= cap or time.monotonic() - t0 > budget:
                break
            if retired(conf):
                return 0
            try:
                if kind == "u":
                    g.upsert(ids[item[0]], item[1], item[2], item[1] in have[item[0]])
                else:
                    g.delete(ids[item[0]], item[1])
            except Foreign:
                foreign.append("%s %s" % (item[0], item[1]))
            done += 1
            touched.add(item[0])
        if foreign:
            return fail(conf, 1, "有 %d 個事件編號被不是這支工具建立的事件佔用，沒有改它們" % len(foreign), "\n".join(foreign))
        left = len(ups) + len(dels) - done
        if left:
            say("這一輪寫了 %d 筆，還剩 %d 筆，下一輪接著做" % (done, left))
            return 0
        for k in touched:                                 # 讀回：這一輪寫過的行事曆再列一次，用實際內容對帳，還有差就算失敗
            have[k] = g.list_own(ids[k])
        ups2, dels2 = plan(want, have, today, keep)
        if ups2 or dels2:
            return fail(conf, 1, "讀回不符：還有 %d 筆要寫、%d 筆要刪" % (len(ups2), len(dels2)),
                        "\n".join(["寫 %s %s" % (c, e) for c, e, _ in ups2[:50]] + ["刪 %s %s" % x for x in dels2[:50]]))
        save_json(state_path, {"fp": fp, "last_full": now.isoformat(), "counts": counts, "wrote": done, "api_calls": g.calls})
    except (RuntimeError, OSError) as e:         # OSError：找不到 gws 執行檔、狀態目錄在呼叫中途被刪（gws 的 cwd 就是它，fail 會認出來）；登入失效由 main 接
        return fail(conf, 1, "行事曆讀寫中斷，下一輪會重對", e)
    say("完成：寫了 %d 筆，讀回相符，呼叫 %d 次，%.0f 秒" % (done, g.calls, time.monotonic() - t0))
    return 0


def selftest():
    to = task_order()
    now = dt.datetime(2026, 12, 7, 2, 0, tzinfo=dt.timezone.utc)        # 台灣 12/07 10:00
    conf = {"queue_top": 2, "description_chars": 50}

    def t(i, labels=(), status="open", defer=None, due=None, typ="task", **m):
        return dict(id=i, title="標題" + i, status=status, created_at="2026-12-01T00:00:00Z", defer_until=defer, due_at=due,
                    labels=list(labels), metadata=dict(m), issue_type=typ, description="內文" * 100, dependencies=[])
    issues = [
        t("acme-arch-a", ["ready-for-human"], defer="2026-12-09T01:00:00Z"),                       # 等你、有日期、沒有卡
        t("acme-arch-b", ["ready-for-human"], defer="2026-12-09T01:00:00Z"),                       # 等你、有卡
        t("acme-arch-card1", ["human"], typ="gate", due="2026-12-05T01:00:00Z", source_task="acme-arch-b", ask={"kind": "decision", "recommended": "a"}),
        t("acme-arch-c", ["waiting-lead"], defer="2026-12-08T01:00:00Z", due="2026-12-10T17:00:00Z"),
        t("acme-arch-d", defer="2026-12-20T01:00:00Z"),                                            # 一般延後
        t("acme-arch-e", defer="2026-12-01T01:00:00Z"),                                            # 延後日過了，回到排隊，不放
        t("acme-arch-f", status="in_progress"),                                                    # 在跑、沒日期
        t("acme-arch-g", ["ready-for-human"]),                                                     # 等你、沒日期
        t("acme-arch-timer", typ="gate", defer="2026-12-08T01:00:00Z"),                            # 不是給人的閘門，不放
        t("acme-arch-h", ["ready-for-human"], due="2026-12-06T15:00:00Z"),                         # 等你、只有到期日、已過
    ]
    want, counts = desired(issues, now, conf, to)
    ok = []
    def check(name, cond):
        ok.append(cond)
        print("%s %s" % ("通過" if cond else "失敗", name))
    u, d_, w = want["user"], want["due"], want["wait"]
    check("事件編號只有 a-v 與 0-9", all(set(e) <= set("abcdefghijklmnopqrstuv0123456789") and 5 <= len(e) <= 1024 for c in want.values() for e in c))
    check("等你、沒有卡的任務放在要你做的", eid("acme-arch-a", "defer") in u and u[eid("acme-arch-a", "defer")]["start"]["date"] == "2026-12-09")
    check("有卡的任務不重複放", eid("acme-arch-b", "defer") not in u and eid("acme-arch-b", "defer") not in w)
    check("過期的卡留在今天並標逾期", u[eid("acme-arch-card1", "card")]["start"]["date"] == "2026-12-07" and u[eid("acme-arch-card1", "card")]["summary"].startswith("逾期2天｜決定｜"))
    check("等主控的延後日放第三個、到期日放第二個", eid("acme-arch-c", "defer") in w and eid("acme-arch-c", "due") in d_ and d_[eid("acme-arch-c", "due")]["start"]["date"] == "2026-12-11")
    check("一般延後放第三個", eid("acme-arch-d", "defer") in w)
    check("延後日已過、回到排隊的不放", eid("acme-arch-e", "defer") not in w)
    check("不是給人的閘門不放", not any("timer" in base64.b32hexdecode(e.upper() + "=" * (-len(e) % 8)).decode() for c in want.values() for e in c))
    check("等你只有到期日：放要你做的、不放到期日", eid("acme-arch-h", "due") in u and eid("acme-arch-h", "due") not in d_ and u[eid("acme-arch-h", "due")]["start"]["date"] == "2026-12-07")
    today_ev = u[eid("today", "2026-12-07")]
    check("今天的安排列出在跑、排隊與等你沒日期", "在跑 1 件" in today_ev["description"] and "g 標題acme-arch-g" in today_ev["description"] and "排隊最前面 1 件" in today_ev["description"])
    card_desc = u[eid("acme-arch-card1", "card")]["description"]
    check("說明欄會截斷任務內文", "內文" * 25 in card_desc and "內文" * 26 not in card_desc)
    check("名次只寫在今天的安排，不寫進每個事件", not any("名次" in b["description"] for c in want.values() for e, b in c.items() if e != eid("today", "2026-12-07")))
    check("同樣的輸入指紋相同", fingerprint(want) == fingerprint(desired(issues, now, conf, to)[0]))
    later = now + dt.timedelta(minutes=30)
    check("同一個小時內重跑指紋不變", fingerprint(want) == fingerprint(desired(issues, later, conf, to)[0]))
    check("改了任務指紋就變", fingerprint(want) != fingerprint(desired(issues[:-1], now, conf, to)[0]))
    today = dt.date(2026, 12, 7)
    row = lambda x: {"sig": sig(x), "field": x["extendedProperties"]["private"]["field"], "day": x["start"]["date"]}
    have = {c: {e: row(x) for e, x in evs.items()} for c, evs in want.items()}
    check("行事曆和該有的一樣時不動", plan(want, have, today, 14) == ([], []))
    have["wait"]["zzgone"] = {"sig": "x", "field": "defer", "day": "2026-12-01"}
    have["user"][eid("today", "2026-12-01")] = {"sig": "x", "field": "today", "day": "2026-12-01"}
    have["user"][eid("today", "2026-11-01")] = {"sig": "x", "field": "today", "day": "2026-11-01"}
    c_due = eid("acme-arch-c", "due")
    have["due"][c_due] = row(dict(d_[c_due], summary="有人在行事曆上改了標題"))        # 標記都還在，只有內容被改
    ups, dels = plan(want, have, today, 14)
    check("行事曆上的標題被手改，比實際內容看得出來", [(c, e) for c, e, _ in ups] == [("due", c_due)])
    have["due"][c_due] = row(dict(d_[c_due], start={"date": "2026-12-20"}, end={"date": "2026-12-21"}))
    check("行事曆上的日期被手改也看得出來", [(c, e) for c, e, _ in plan(want, have, today, 14)[0]] == [("due", c_due)])
    have["due"][c_due] = row(dict(d_[c_due], reminders={"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]}))
    check("行事曆上被加了自訂提醒也看得出來", [(c, e) for c, e, _ in plan(want, have, today, 14)[0]] == [("due", c_due)])
    check("空的提醒清單和沒有這一欄算一樣", sig(dict(d_[c_due], reminders={"useDefault": False, "overrides": []})) == sig(d_[c_due]))
    check("任務不在了的刪掉、近期的今天的安排留著、太舊的刪", sorted(dels) == sorted([("wait", "zzgone"), ("user", eid("today", "2026-11-01"))]))
    real = {"user": dict.fromkeys(map(str, range(149))), "due": dict.fromkeys(map(str, range(99))), "wait": dict.fromkeys(map(str, range(430)))}
    n_dels = lambda cal, n: [(cal, str(i)) for i in range(n)]
    check("某一個行事曆要刪掉一半以上會被擋，就算總數還過半", shrink_blocked(n_dels("wait", 430), real, 0.5))
    check("一次結掉幾十件不會被擋", not shrink_blocked(n_dels("user", 60), real, 0.5) and not shrink_blocked(dels, have, 0.5))
    small = {"user": dict.fromkeys("abcd"), "due": dict.fromkeys("abc"), "wait": {}}
    check("小的行事曆也擋：3 筆刪 2 筆、4 筆正好刪一半", shrink_blocked(n_dels("due", 2), small, 0.5) and shrink_blocked(n_dels("user", 2), small, 0.5))
    check("刪不到一半不擋", not shrink_blocked(n_dels("user", 1), small, 0.5))

    def raises(exc, fn):
        try:
            fn()
        except exc:
            return True
        return False
    L = [dict(id="a", status="open"), dict(id="b", status="deferred")]
    C = lambda **k: {"groups": [{"group": g, "count": n} for g, n in k.items()]}
    def bd(*answers):                                  # 假的 bd：照順序回 count、list、count，再一輪…
        it = iter(answers)
        return lambda repo, *args: next(it)
    C2, C3 = C(open=1, deferred=1), C(open=2, deferred=1)
    check("清單和讀之前、讀之後的件數都相符才算讀到", read_issues(".", bd=bd(C(open=1, deferred=1, closed=9), L, C2)) == L)
    check("清單少了一件就當成沒讀到", raises(RuntimeError, lambda: read_issues(".", bd=bd(C2, L[:1], C2, C2, L[:1], C2))))
    check("查詢之間剛好有人改任務，重讀一次就好", read_issues(".", bd=bd(C2, L[:1], C2, C2, L, C2)) == L)
    check("編號重複不算完整", raises(RuntimeError, lambda: read_issues(".", bd=bd(C3, L + L[:1], C3, C3, L + L[:1], C3))))
    check("件數統計的格式不對不算完整", raises(RuntimeError, lambda: read_issues(".", bd=bd([], L, [], {}, L, {}))))
    R = [dict(id="a", status="in_progress"), dict(id="b", status="in_progress")]      # 審查 r3 A01：清單漏了 a，b 在讀之後的件數查詢前結案
    check("清單漏了一件、另一件剛好結案讓讀之後的件數對上，也不算完整",
          raises(RuntimeError, lambda: read_issues(".", bd=bd(C(in_progress=2), R[1:], C(in_progress=1), C(in_progress=2), R[1:], C(in_progress=1)))))
    check("讀之前就少、讀之後才補上的也不算完整", raises(RuntimeError, lambda: read_issues(".", bd=bd(C(in_progress=1), R[1:], C(in_progress=2), C(in_progress=1), R[1:], C(in_progress=2)))))
    shown = lambda rows, err="": (lambda repo, ids: (json.dumps(rows), err))
    check("向 Beads 查證：仍未結案的會被指出來，已結案的不算", still_open(".", ["a", "b"], show=shown([dict(id="a", status="open"), dict(id="b", status="closed")])) == ["a"])
    check("向 Beads 查證：bd 明說找不到的算不在了", still_open(".", ["a", "x"], show=shown([dict(id="a", status="closed")], "Issue x not found\n")) == [])
    check("向 Beads 查證：全部找不到時 bd 回的是錯誤物件，照樣看得懂", still_open(".", ["x"], show=shown({"error": "no issues found"}, "Issue x not found\n")) == [])
    check("向 Beads 查證：哪一件沒有答案就算失敗，不當成不在了", raises(RuntimeError, lambda: still_open(".", ["a", "b"], show=shown([dict(id="a", status="closed")]))))
    check("向 Beads 查證：回應不是 JSON 也算失敗", raises(RuntimeError, lambda: still_open(".", ["a"], show=lambda repo, ids: ("壞掉", ""))))

    class Fake(Gws):                                   # 不連外：只換掉起 gws 的那一步，重試與錯誤判斷走真的 call()
        def __init__(self, script):
            self.script, self.log, self.tries, self.calls, self.path, self.pause = script, [], 3, 0, "gws", lambda s: None
        def run(self, cmd):                            # 錯誤格式照 12/06 實測：{"error": {"code", "message", "reason"}}
            self.log.append(cmd[3])
            x = self.script.pop(0) if self.script else None
            if x is None:
                return "{}", "", 0
            if isinstance(x, tuple):                   # (stdout, 結束碼)
                return x[0], "", x[1]
            return json.dumps({"error": {"code": x, "reason": "rateLimitExceeded" if x == 403 else "x", "message": "m"}}), "", 1
    B = event("t", "f", today, "s", "d")
    ours, theirs = (json.dumps({"extendedProperties": B["extendedProperties"], "status": "cancelled"}), 0), (json.dumps({"summary": "別人建的"}), 0)
    f = Fake([None]); f.upsert("c", "e", B, False)
    check("列不出來的事件直接 insert", f.log == ["insert"])
    f = Fake([409, ours, None]); f.upsert("c", "e", B, False)
    check("insert 回 409：先讀它，是自己建過的才用 update 救回", f.log == ["insert", "get", "update"])
    f = Fake([409, theirs])
    check("insert 回 409 而那個事件不是自己的：不碰它", raises(Foreign, lambda: f.upsert("c", "e", B, False)) and f.log == ["insert", "get"])
    f = Fake([409, (json.dumps({"id": "e", "status": "cancelled"}), 0)])
    check("已刪除而且標記都不見的事件證明不了歸屬：不碰它", raises(Foreign, lambda: f.upsert("c", "e", B, False)) and f.log == ["insert", "get"])
    other = json.dumps({"status": "cancelled", "extendedProperties": {"private": {"src": "beads", "task": "別件", "field": "f"}}})
    f = Fake([409, (other, 0)])
    check("已刪除但標記是別件任務的：不碰它", raises(Foreign, lambda: f.upsert("c", "e", B, False)) and f.log == ["insert", "get"])
    f = Fake([None]); f.upsert("c", "e", B, True)
    check("列得出來的事件只用 update", f.log == ["update"])
    f = Fake([404, None]); f.upsert("c", "e", B, True)
    check("update 回 404 就 insert", f.log == ["update", "insert"])
    f = Fake([410]); f.delete("c", "e")
    check("刪除已經不在的事件不算錯", f.log == ["delete"])
    f = Fake([403, None]); f.delete("c", "e")
    check("被限流會重試", f.log == ["delete", "delete"])
    f = Fake([403, 403, 403])
    check("重試用完就算失敗", raises(RuntimeError, lambda: f.delete("c", "e")) and len(f.log) == 3)
    check("沒列在可接受名單的錯誤會丟出來", raises(RuntimeError, lambda: Fake([400]).delete("c", "e")))
    check("401 會報成要重新登入", raises(AuthError, lambda: Fake([401]).delete("c", "e")))
    empty = json.dumps({"kind": "calendar#events", "items": []})
    check("空的清單是正常結果", Fake([(empty, 0)]).list_own("c") == {})
    f = Fake([(empty, 1)] * 3)
    check("結束碼不是 0 時，就算輸出像正常清單也算失敗", raises(RuntimeError, lambda: f.list_own("c")) and len(f.log) == 3)
    check("清單的回應缺 items 不當成空的", raises(RuntimeError, lambda: Fake([("{}", 0)]).list_own("c")))

    class Mem(Gws):                                    # 記憶體裡的假行事曆，給整輪 cmd_sync 用
        def __init__(self):
            self.store, self.tries, self.calls, self.path, self.pause, self.writes, self.drop = {}, 2, 0, "gws", lambda s: None, 0, False
        def run(self, cmd):
            method, prm = cmd[3], json.loads(cmd[cmd.index("--params") + 1])
            body = json.loads(cmd[cmd.index("--json") + 1]) if "--json" in cmd else None
            cal = self.store.setdefault(prm["calendarId"], {})
            err = lambda code: (json.dumps({"error": {"code": code, "reason": "x", "message": "m"}}), "", 1)
            mine = lambda v: ((v.get("extendedProperties") or {}).get("private") or {}).get("src") == "beads"
            if method == "list":
                return json.dumps({"kind": "calendar#events", "items": [dict(v, id=k) for k, v in cal.items() if mine(v) and v.get("status") != "cancelled"]}), "", 0
            self.writes += method != "get"
            if method == "insert":
                if body["id"] in cal:
                    return err(409)
                if not self.drop:
                    cal[body["id"]] = {k: v for k, v in body.items() if k != "id"}
                return "{}", "", 0
            e = prm["eventId"]
            if e not in cal:
                return err(404)
            if method == "get":
                return json.dumps(dict(cal[e], id=e)), "", 0
            cal[e] = body if method == "update" else dict(cal[e], status="cancelled")
            return "{}", "", 0

    import contextlib, io, shutil
    def sync(tmp, mem, read, full=False, alive=lambda repo, ids: []):
        a = argparse.Namespace(now="2026-12-07T02:00:00+00:00", apply=True, full=full, allow_shrink=False, input=None)
        c = dict(conf, state_dir=tmp, calendars={k: {"id": k} for k in CALS}, issues_repo=".", gws="gws")
        out, err = io.StringIO(), io.StringIO()
        os.makedirs(tmp, exist_ok=True)                # 正式執行時由 main() 建
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cmd_sync(a, c, read=read, gws=mem, alive=alive)
        fp = json.load(open(os.path.join(tmp, "state.json"))).get("fp") if os.path.exists(os.path.join(tmp, "state.json")) else None
        return rc, out.getvalue(), err.getvalue(), fp
    n_want = sum(len(v) for v in want.values())
    with tempfile.TemporaryDirectory() as tmp:
        m = Mem()
        rc, out, err, fp = sync(tmp, m, lambda repo: issues)
        check("整輪：第一次同步寫齊、讀回相符、記下指紋", rc == 0 and sum(len(v) for v in m.store.values()) == n_want and fp == fingerprint(want))
        check("整輪：stdout 一個字都不印", out == "" and "完成" in err)
        calls = m.calls
        rc, out, err, _ = sync(tmp, m, lambda repo: issues)
        check("整輪：沒有變就不連行事曆", rc == 0 and out == "" and "沒有變" in err and m.calls == calls)
        m.store["due"][c_due]["summary"] = "手改的標題"
        rc, out, err, _ = sync(tmp, m, lambda repo: issues, full=True)
        check("整輪：行事曆上被手改的，完整對帳會改回來", rc == 0 and m.store["due"][c_due]["summary"] == d_[c_due]["summary"])
        m.store["due"][c_due]["status"] = "cancelled"
        rc, out, err, _ = sync(tmp, m, lambda repo: issues, full=True)
        check("整輪：行事曆上被刪掉的，完整對帳會救回來", rc == 0 and m.store["due"][c_due]["status"] == "confirmed")
        w, calls = m.writes, m.calls
        def boom(repo):
            raise RuntimeError("Beads 清單和件數統計對不上")
        rc, out, err, fp2 = sync(tmp, m, boom)
        check("整輪：Beads 核對不過就完全不碰行事曆", rc == 3 and out == "" and m.calls == calls and fp2 == fp)
        less = [i for i in issues if i["id"] != "acme-arch-c"]      # 清單少一件、件數統計還是原本的：走真的 read_issues 比對
        cnt = {"groups": [{"group": g, "count": n} for g, n in collections.Counter(i["status"] for i in issues).items()]}
        fake_bd = lambda repo, *args: less if args[0] == "list" else cnt
        rc, out, err, fp2 = sync(tmp, m, lambda repo: read_issues(repo, bd=fake_bd))
        check("整輪：清單比件數統計少一件，經過真的核對後完全不碰行事曆", rc == 3 and out == "" and m.calls == calls and fp2 == fp and "核對不過" in err)
        run_id = next(i["id"] for i in issues if i["status"] == "in_progress" and not i.get("defer_until") and not i.get("due_at"))
        less2 = [i for i in issues if i["id"] != run_id]             # A01 整輪：漏掉一件只出現在「今天的安排」的在跑任務，讀之後的件數湊巧對上
        cnt2 = {"groups": [{"group": g, "count": n} for g, n in collections.Counter(i["status"] for i in less2).items()]}
        seq = iter([cnt, less2, cnt2, cnt, less2, cnt2])
        rc, out, err, fp2 = sync(tmp, m, lambda repo: read_issues(repo, bd=lambda repo, *args: next(seq)))
        check("整輪：漏掉的任務沒有自己的事件、讀之後的件數又湊巧對上，也完全不碰行事曆", rc == 3 and m.calls == calls and fp2 == fp and "核對不過" in err)
        rc, out, err, fp2 = sync(tmp, m, lambda repo: [i for i in issues if i["id"] != "acme-arch-c"])
        check("整輪：有行事曆要刪掉一半以上就整輪不寫", rc == 3 and out == "" and m.writes == w and fp2 == fp
              and "要刪" in open(os.path.join(tmp, "last-error.txt"), encoding="utf-8").read())
        new = t("acme-arch-n", ["ready-for-human"], defer="2026-12-09T01:00:00Z")
        m.store["user"][eid("acme-arch-n", "defer")] = {"summary": "別人建的事件"}
        rc, out, err, fp2 = sync(tmp, m, lambda repo: issues + [new])
        check("整輪：編號被別的事件佔用時不改它，並以失敗結束", rc == 1 and out == "" and m.store["user"][eid("acme-arch-n", "defer")] == {"summary": "別人建的事件"} and fp2 == "")
    with tempfile.TemporaryDirectory() as tmp:                       # 件數相同、成員不同：清單漏了仍開著的 a
        m = Mem()
        rc, out, err, fp = sync(tmp, m, lambda repo: issues)
        a_ev, w, asked = eid("acme-arch-a", "defer"), m.writes, []
        less = [i for i in issues if i["id"] != "acme-arch-a"]
        def open_a(repo, ids):
            asked.append(ids)
            return ["acme-arch-a"]
        rc, out, err, fp2 = sync(tmp, m, lambda repo: less, alive=open_a)
        check("整輪：清單漏了仍未結案的任務，查證後整輪不寫、它的事件還在", rc == 3 and out == "" and m.writes == w and fp2 == fp
              and asked == [["acme-arch-a"]] and m.store["user"][a_ev]["status"] == "confirmed")
        def broken(repo, ids):
            raise RuntimeError("bd show 沒有回答")
        rc, out, err, fp2 = sync(tmp, m, lambda repo: less, alive=broken)
        check("整輪：查證不了也整輪不寫", rc == 3 and m.writes == w and fp2 == fp)
        rc, out, err, fp2 = sync(tmp, m, lambda repo: less)
        check("整輪：查證後確定已結案的任務，事件照常刪掉", rc == 0 and m.store["user"][a_ev]["status"] == "cancelled")
        m.store["due"][c_due]["reminders"] = {"useDefault": False, "overrides": [{"method": "popup", "minutes": 10}]}
        rc, out, err, _ = sync(tmp, m, lambda repo: less, full=True)
        check("整輪：行事曆上被加的自訂提醒，完整對帳會清掉", rc == 0 and "overrides" not in m.store["due"][c_due]["reminders"])
    with tempfile.TemporaryDirectory() as tmp:                       # 排程被撤除：狀態目錄在寫到一半時被刪
        state = os.path.join(tmp, "s")
        class Yank(Mem):
            def run(self, cmd):
                r = Mem.run(self, cmd)
                if self.writes == 2 and os.path.exists(state):
                    shutil.rmtree(state)
                return r
        y = Yank()
        rc, out, err, _ = sync(state, y, lambda repo: issues)
        check("整輪：狀態目錄被刪掉後停手，不再寫、不把目錄建回來", rc == 0 and y.writes == 2 and not os.path.exists(state) and "停手" in err)
    with tempfile.TemporaryDirectory() as tmp:                       # 同上，但目錄是在一次 gws 呼叫進行中被刪：下一次起 gws 會因為 cwd 不在而丟 FileNotFoundError
        state = os.path.join(tmp, "s")
        class YankMid(Mem):
            def run(self, cmd):
                if self.writes == 2 and not os.path.exists(state):
                    raise FileNotFoundError(2, "No such file or directory", state)
                r = Mem.run(self, cmd)
                if self.writes == 2 and os.path.exists(state):
                    shutil.rmtree(state)
                return r
        y = YankMid()
        rc, out, err, _ = sync(state, y, lambda repo: issues)
        check("整輪：狀態目錄在 gws 呼叫中途被刪，接到錯誤後停手、不把目錄建回來、不寫錯誤檔", rc == 0 and y.writes == 2 and not os.path.exists(state) and "停手" in err)
    with tempfile.TemporaryDirectory() as tmp:                       # 同上，目錄在最後一筆寫入時被刪：讀回與存狀態檔都不能把它建回來
        state = os.path.join(tmp, "s")
        class YankLast(Mem):
            def run(self, cmd):
                r = Mem.run(self, cmd)
                if self.writes == n_want and os.path.exists(state):
                    shutil.rmtree(state)
                return r
        y = YankLast()
        rc, out, err, _ = sync(state, y, lambda repo: issues)
        check("整輪：狀態目錄在最後一筆寫入時被刪，不存狀態檔、不把目錄建回來", rc == 0 and y.writes == n_want and not os.path.exists(state) and "停手" in err)
    with tempfile.TemporaryDirectory() as tmp:                       # 同上，而且讀回不符要記錯誤：寫錯誤檔也不能把目錄建回來
        state = os.path.join(tmp, "s")
        y = YankLast(); y.drop = True
        rc, out, err, _ = sync(state, y, lambda repo: issues)
        check("整輪：狀態目錄被刪掉後讀回不符，停手回 0、不把目錄建回來", rc == 0 and not os.path.exists(state) and "已撤除" in err)
    with tempfile.TemporaryDirectory() as tmp:                       # 審查 r3 B01：Beads 查詢進行中目錄被刪、查詢又失敗
        state, y = os.path.join(tmp, "s"), Mem()
        def gone_read(repo):
            shutil.rmtree(state)
            raise RuntimeError("bd 連不上")
        rc, out, err, _ = sync(state, y, gone_read)
        check("整輪：讀 Beads 時狀態目錄被刪而且查詢失敗，停手回 0、不碰行事曆、不把目錄建回來", rc == 0 and y.calls == 0 and not os.path.exists(state) and "已撤除" in err)
    with tempfile.TemporaryDirectory() as tmp:                       # B01 另一例：最後一次列行事曆時目錄被刪，列回來的又正好碰到刪除門檻
        state = os.path.join(tmp, "s")
        class YankList(Mem):
            armed = 0
            def run(self, cmd):
                r = Mem.run(self, cmd)
                if cmd[3] == "list" and self.armed:
                    self.armed -= 1
                    if not self.armed:
                        shutil.rmtree(state)
                return r
        y = YankList()
        sync(state, y, lambda repo: issues)
        w, y.armed = y.writes, len(CALS)
        rc, out, err, _ = sync(state, y, lambda repo: [])
        check("整輪：列行事曆時狀態目錄被刪、接著碰到刪除門檻，停手回 0、不寫、不把目錄建回來", rc == 0 and y.writes == w and not os.path.exists(state) and "已撤除" in err)
        os.makedirs(state)
        rc, out, err, _ = sync(state, y, lambda repo: [])
        check("整輪：目錄還在時碰到刪除門檻照舊回 3", rc == 3 and y.writes == w)
    with tempfile.TemporaryDirectory() as tmp:
        m = Mem(); m.drop = True
        rc, out, err, fp = sync(tmp, m, lambda repo: issues)
        check("整輪：行事曆沒有真的寫進去時，讀回不符、不記成已寫入", rc == 1 and out == "" and fp == "" and os.path.exists(os.path.join(tmp, "last-error.txt")))
    print("%d 項，%s" % (len(ok), "全部通過" if all(ok) else "有失敗"))
    return 0 if all(ok) else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", default=DEFAULT_CONF)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sync"); p.add_argument("--apply", action="store_true"); p.add_argument("--full", action="store_true")
    p.add_argument("--allow-shrink", action="store_true"); p.add_argument("--input"); p.add_argument("--now")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    conf = load_conf(a.config)
    os.makedirs(conf["state_dir"], exist_ok=True)   # 只在這裡建：之後目錄不在就代表排程被撤除。建不起來直接丟錯，不經 fail()
    try:
        return cmd_sync(a, conf)
    except AuthError as e:
        return fail(conf, 2, "gws 的登入失效，要重新登入（見記憶 gws-calendar-scope-and-login）", e)
    except Exception:
        import traceback
        return fail(conf, 1, "沒料到的錯誤", traceback.format_exc())


if __name__ == "__main__":
    sys.exit(main())
