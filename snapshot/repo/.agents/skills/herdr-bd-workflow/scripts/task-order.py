#!/usr/bin/env python3
"""任務順序：照嚴重度、緊急度、日期算出每件未結案任務的名次。只存輸入，不存名次。

用法：uv run --python 3.14 --no-project python task-order.py <list|why|classify|restore|move|now|changes|usage|selftest>
設計：docs/records/acme-arch-zjoxa/design-task-order-r1.md。可調的值在同目錄 task-order.conf（KEY=值）。
"""
import argparse, csv, datetime as dt, fcntl, glob, json, math, os, shlex, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = dt.timezone(dt.timedelta(hours=8))
CONF = dict(W_SEV=10, W_URG=8, DATE_MAX=12, AGE_MAX=4, AGE_CAP_DAYS=30,
            WAIT_CAP_4=1, WAIT_CAP_3=0, WAIT_CAP_2=0, LEAD_S=1, LEAD_M=2, LEAD_L=4,
            USAGE_ALERT=1.5, CX_BUDGET_L=3000000, CHANGES_DAYS=3)
CONF.update(LANES='fix,feature,product,security,infra,tooling', START_WINDOW=3, NOW_USER_DAYS=0,
            LANE_NAME_fix='ACME 修復與工單', LANE_NAME_feature='ACME 新功能', LANE_NAME_product='新產品',
            LANE_NAME_security='資安', LANE_NAME_infra='基礎設施', LANE_NAME_tooling='內部工具')
OPEN = "open,in_progress,deferred,blocked"
OWNED = ("sev", "urg", "cx", "cls_at", "cls_by", "order_before", "order_after", "order_moved_at", "order_moved_by", "order_reason",
         "order_until", "now", "now_at", "now_by", "now_until", "now_cleared_at", "start_ok_at", "start_ok_by", "start_ok_why")
SEG = ["立刻", "到期保底", "等太久保底", "照分數", "還沒分類", "總覽"]


def load_conf(path=None):
    c = dict(CONF)
    path = path or os.path.join(HERE, "task-order.conf")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = (s.strip() for s in line.split("=", 1))
                if k in c or k == 'SLOTS' or k.startswith(('LANE_NAME_', 'LANE_W_')):
                    try:
                        c[k] = float(v) if '.' in v else int(v)
                    except ValueError:
                        c[k] = v
    return c


def ts(s):
    """Beads 的時間字串轉成有時區的 datetime；沒有時區的當 UTC。"""
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def workdays_between(a, b):
    """a 到 b 之間有幾個上班日（週一到週五）。ponytail: 國定假日沒算，要準就接辦公日曆。"""
    if not a or not b or b <= a:
        return 0
    d, n = a.astimezone(TZ).date(), 0
    end = b.astimezone(TZ).date()
    while d < end:
        d += dt.timedelta(days=1)
        n += d.weekday() < 5
    return n


def minus_workdays(t, n):
    d = t
    while n > 0:
        d -= dt.timedelta(days=1)
        n -= d.astimezone(TZ).weekday() < 5
    return d


def md(i):
    m = i.get("metadata")
    return m if isinstance(m, dict) else {}


def deps(i, kind):
    """這件任務的相依裡，指定種類的對象。欄位壞掉時當成沒有。"""
    d = i.get("dependencies")
    return [x["depends_on_id"] for x in (d if isinstance(d, list) else []) if isinstance(x, dict) and x.get("type") == kind and x.get("depends_on_id")]


def level(i, key):
    try:
        v = int(md(i).get(key))
        return v if 1 <= v <= 4 else None
    except (TypeError, ValueError):
        return None


def date_term(due, now, c):
    """Taskwarrior 的到期曲線：14 天以外 0.2，逾期 7 天以上 1.0，中間線性。"""
    if not due:
        return 0.0
    over = (now - due).total_seconds() / 86400
    f = 1.0 if over >= 7 else (((over + 14) * 0.8 / 21) + 0.2 if over >= -14 else 0.2)
    return round(f * c["DATE_MAX"], 2)


def state_of(i, open_ids, now):
    """沒在跑的理由，照設計第 1 節的四種。"""
    labels, st = (i.get("labels") if isinstance(i.get("labels"), list) else []), i.get("status")
    if "ready-for-human" in labels:          # 帶等人標籤的不算在跑，就算狀態是 in_progress
        return "等使用者"
    if "waiting-lead" in labels:
        return "等主控"
    if st == "in_progress":
        return "在跑"
    du = ts(i.get("defer_until"))
    if du and du > now:
        return "延後：" + str(md(i).get("wait_reason") or "沒寫理由")
    held = [d for d in deps(i, "blocks") if d in open_ids]
    if held:
        return "被擋住：" + ",".join(held[:3])
    if st == 'blocked':
        return '被擋住：狀態 blocked'
    return "可派" if "agent-ready" in labels else "排隊中"


def rank(issues, now=None, conf=None):
    """回傳照順序排好的列。每列：id、seg（第幾段）、score、parts（各項分數）、state。"""
    c, now = conf or CONF, now or dt.datetime.now(dt.timezone.utc)
    by = {i["id"]: i for i in issues}
    blocked_by = {}                       # 任務 → 被它擋住的任務
    for i in issues:
        for d in deps(i, "blocks"):
            if d in by:
                blocked_by.setdefault(d, []).append(i["id"])
    parents = {d for i in issues for d in deps(i, "parent-child")}
    rows = {}
    for i in issues:
        sev, urg = level(i, "sev"), level(i, "urg")
        cx = str(md(i).get("cx") or "").upper()[:1]
        cx = cx if cx in ("S", "M", "L") else None
        due = ts(i.get("due_at")) if md(i).get('due_source') else None
        since = ts(md(i).get("cls_at")) or ts(i.get("created_at"))
        parts = {}
        if sev and urg and cx:               # 三個分類都填了才算已分類
            age = min((now - since).total_seconds() / 86400 / c["AGE_CAP_DAYS"], 1) if since else 0
            parts = {"嚴重度": sev * c["W_SEV"], "緊急度": urg * c["W_URG"], "日期": date_term(due, now, c),
                     "等了多久": round(max(age, 0) * c["AGE_MAX"], 2)}
        state = state_of(i, by, now)
        running = state == "在跑"
        latest = minus_workdays(due, c["LEAD_" + (cx or "L")]) if due else None      # 沒填複雜度照「大」算，寧可早提醒
        cap = c.get("WAIT_CAP_%d" % max(sev or 0, urg or 0)) or None      # 0 代表這一級不設
        waited = workdays_between(since, now) if parts else 0
        if i["id"] in parents:          # 底下還有沒結案的子任務：工作在子任務，上層不排名次
            seg = 5
        elif active_now(i, now):
            seg = 0
        elif latest and now >= latest and not running:
            seg = 1
        elif cap is not None and waited > cap and not running and md(i).get('lane') in lanes(c):
            seg = 2
        else:
            seg = 3 if parts and md(i).get('lane') in lanes(c) else 4
        rows[i["id"]] = dict(id=i["id"], seg=seg, score=round(sum(parts.values()), 2), parts=parts, latest=latest,
                             over=waited - (cap or 0), waited=waited, sev=sev, urg=urg, cx=cx,
                             created=i.get("created_at") or "", title=i.get("title") or "", state=state)

    def inherit(k, seen=()):               # 擋住別人：拿被擋任務裡最高的分數加 0.01
        r = rows[k]
        best = r["score"]
        for kid in blocked_by.get(k, []):
            if kid not in seen:
                best = max(best, inherit(kid, seen + (k,)) + 0.01)
        return round(best, 2)
    for k, r in rows.items():
        eff = inherit(k)
        if r["parts"] and eff > r["score"]:
            r["parts"]["擋住別人"] = round(eff - r["score"], 2)
            r["score"] = eff
    keyf = {0: lambda r: r["created"], 1: lambda r: (r["latest"], r["created"]), 2: lambda r: (-r["over"], r["created"]),
            3: lambda r: (-r["score"], r["created"]), 4: lambda r: r["created"], 5: lambda r: r["created"]}
    base = []
    for seg in range(5):
        base += sorted((r for r in rows.values() if r["seg"] == seg), key=keyf[seg])
    # 手動搬動。被搬的與基準都要在名次內；「立刻」與總覽不能搬，也不能被排到「立刻」前面。
    valid = {}
    for i in issues:
        m, k = md(i), i["id"]
        before, after = m.get("order_before"), m.get("order_after")
        anchor = before or after
        if not anchor or rows[k]["seg"] == 5:
            continue
        until = ts(m.get('order_until'))
        if anchor == 'TOP' and (not until or until < now):
            continue
        if anchor not in ("TOP", "BOTTOM") and (anchor == k or anchor not in rows or rows[anchor]["seg"] == 5):
            continue
        valid[k] = (anchor, bool(before), str(m.get("order_moved_at") or ""))

    def loops(k):                          # 沿著基準走回自己：這一串都不套
        seen, a = set(), k
        while a in valid:
            if a in seen:
                return True
            seen.add(a)
            a = valid[a][0]
        return False
    valid = {k: v for k, v in valid.items() if not loops(k)}
    out = [r for r in base if r["id"] not in valid]
    placed = set()

    def place(k):                          # 先放好基準，再放自己，被搬的才會跟著基準走
        if k in placed:
            return
        placed.add(k)
        anchor, before, _ = valid[k]
        if anchor in valid:
            place(anchor)
        me = rows[k]
        pos = 0 if anchor == "TOP" else len(out) if anchor == "BOTTOM" else out.index(rows[anchor]) + (0 if before else 1)
        me["moved"] = ("排在 %s 前面" if before else "排在 %s 後面") % anchor
        out.insert(pos, me)
    for k in sorted(valid, key=lambda k: (valid[k][2], k)):
        place(k)
    for n, r in enumerate(out, 1):
        r["rank"] = n
    for r in sorted((r for r in rows.values() if r["seg"] == 5), key=keyf[5]):
        r["rank"] = None                   # 總覽不排名次，放在清單最後
        out.append(r)
    return out


def now_expiry(issue):
    until = ts(md(issue).get('now_until'))
    if not until and not md(issue).get('now_until'):
        marked = ts(md(issue).get('now_at'))
        if marked:
            until = dt.datetime.combine(marked.astimezone(TZ).date(), dt.time.max, TZ)
    return until


def active_now(issue, now):
    value = str(md(issue).get('now') or '')
    if not value:
        return False
    until = now_expiry(issue)
    return not value.startswith(('4:', '4：')) or bool(until and until >= now)


def moved_by_others(issue):
    m = md(issue)
    return bool(m.get('order_moved_at') and '使用者' not in str(m.get('order_moved_by') or ''))


def lanes(conf):
    return [x.strip() for x in str(conf['LANES']).split(',') if x.strip()]


def classified(issue, conf):
    return (md(issue).get('lane') in lanes(conf) and level(issue, 'sev') and level(issue, 'urg')
            and str(md(issue).get('cx') or '').upper() in ('S', 'M', 'L'))


def slot_count(conf):
    if 'SLOTS' in conf:
        return int(conf['SLOTS'])
    path = os.path.join(os.getcwd(), '.background-task', 'fallback.conf')
    try:
        for line in open(path, encoding='utf-8'):
            key, sep, value = line.strip().partition('=')
            if sep and key == 'FALLBACK_WORKING_CAP':
                fields = shlex.split(value, comments=True)
                return int(fields[0]) if len(fields) == 1 else 10
    except FileNotFoundError:
        pass
    return 10


def occupied(issue, row):
    # 占位＝已開工、現在做得下去：在跑，或有開工紀錄而狀態是可派／排隊中（開工到認領之間、做到一半放回排隊）。
    # 等使用者、等主控、延後、被擋住、總覽不占。只看算出來的狀態：延後到期後 Beads 的 status 仍是 deferred，不會改回 open。
    return row['seg'] != 5 and (row['state'] == '在跑' or
           (row['state'] in ('可派', '排隊中') and bool(md(issue).get('start_ok_at'))))


def preliminary(row, issue, rows, by, conf):
    meta = md(issue)
    if row['seg'] == 5:
        return False, '總覽任務，請對子任務開工', []
    if meta.get('start_ok_at'):
        return True, '已有開工紀錄', []
    if not classified(issue, conf):
        return False, '還沒分類：需填線別與嚴重度、緊急度、複雜度', []
    if row['seg'] == 0:
        return True, '立刻', []
    if row['cx'] == 'L' and not meta.get('cx_approved'):
        return False, '複雜度大，尚未批准', []
    if row['state'] not in ('排隊中', '可派'):
        return False, row['state'], []
    lead = meta.get('lead_session') or ''
    eligible = [r for r in rows if r['lane'] == row['lane'] and r['rank'] and
                classified(by[r['id']], conf) and r['state'] in ('排隊中', '可派') and
                (r['seg'] == 0 or r['cx'] != 'L' or md(by[r['id']]).get('cx_approved')) and
                (md(by[r['id']]).get('lead_session') or '') == lead and not md(by[r['id']]).get('start_ok_at')]
    ahead = [r['id'] for r in eligible[:eligible.index(row)]]
    if len(ahead) >= int(conf['START_WINDOW']):
        return False, '線內負責人的開工名次超過範圍', ahead
    return True, '符合開工條件', ahead


def lane_stats(issues, rows, conf):
    by_id = {i['id']: i for i in issues}
    result = {lane: {'running': 0, 'ready': 0, 'cap': 0, 'unclassified': 0} for lane in lanes(conf)}
    for row in rows:
        i = by_id[row['id']]; lane = md(i).get('lane')
        row['lane'] = lane if lane in result else None
        row['lane_rank'] = None
        if lane not in result or row['seg'] == 5:
            continue
        s = result[lane]
        s['unclassified'] += not bool(classified(i, conf))
        s['running'] += occupied(i, row)
    for row in rows:
        if row['lane'] and row['seg'] != 5:
            issue = by_id[row['id']]
            if not md(issue).get('start_ok_at') and not occupied(issue, row) and preliminary(row, issue, rows, by_id, conf)[0]:
                result[row['lane']]['ready'] += 1
    active = [lane for lane, s in result.items() if s['running'] or s['ready']]
    weights = {lane: float(conf.get('LANE_W_' + lane, 1)) for lane in active}
    total = sum(weights.values())
    for lane in active:
        result[lane]['cap'] = max(1, math.ceil(slot_count(conf) * weights[lane] / total))
    counts = {lane: 0 for lane in result}
    for row in rows:
        lane = row['lane']
        if lane and row['rank']:
            counts[lane] += 1
            row['lane_rank'] = counts[lane]
    return result


def start_check(task, issues, now, conf, rows=None, stats=None):
    rows = rows if rows is not None else rank(issues, now, conf)
    stats = stats if stats is not None else lane_stats(issues, rows, conf)
    by = {i['id']: i for i in issues}
    row = next((r for r in rows if r['id'] == task), None)
    if not row or by[task].get('status') in ('closed', 'tombstone'):
        return False, '任務不存在或已結案', []
    i = by[task]
    ok, reason, ahead = preliminary(row, i, rows, by, conf)
    if not ok or reason in ('立刻', '已有開工紀錄'):
        return ok, reason, ahead
    running = sum(occupied(by[r['id']], r) for r in rows)
    lane = stats[row['lane']]
    if row['seg'] != 1 and (lane['running'] >= lane['cap'] or running >= slot_count(conf)):
        return False, '線別或總空位已達上限', ahead
    return True, reason, ahead


def bd_json(args):
    r = subprocess.run(["bd", "--readonly", *args, "--json"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("bd 失敗：" + r.stderr.strip()[-300:])
    return json.loads(r.stdout)


def load(path=None):
    if path:
        return json.load(open(path, encoding="utf-8"))
    return bd_json(["list", "--status", OPEN, "--limit", "0"])


def bd_set(task, pairs, unset=(), comment=None):
    cmd = ["bd", "update", task]
    for k, v in pairs.items():
        cmd += ["--set-metadata", "%s=%s" % (k, v)]
    for k in unset:
        cmd += ["--unset-metadata", k]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("寫入 %s 失敗，已停：%s" % (task, r.stderr.strip()[-300:]))
    if comment:
        result = subprocess.run(["bd", "comments", "add", task, comment], capture_output=True, text=True)
        if result.returncode:
            sys.exit('附加欄位已寫入，但留言失敗：' + task)


def stamp():
    return dt.datetime.now(TZ).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def fmt(r):
    cls = "%s/%s/%s" % (r["sev"] or "-", r["urg"] or "-", r["cx"] or "-")
    return "%4s  %-22s %-6s %6.2f  %-7s %3d天  %-14s %s" % (r["rank"] or "—", r["id"], SEG[r["seg"]], r["score"], cls, r["waited"],
                                                         r["state"][:14], r["title"][:44] + ("｜" + r["moved"] if r.get("moved") else "") + ("｜因為擋住別人往前" if "擋住別人" in r["parts"] else ""))


def cmd_list(a, c):
    issues = load(a.input)
    rows = rank(issues, conf=c)
    stats = lane_stats(issues, rows, c)
    if a.lead:
        keep = {i["id"] for i in issues if md(i).get("lead_session") == a.lead}
        rows = [r for r in rows if r["id"] in keep]
    if a.lane:
        rows = [r for r in rows if r['lane'] == a.lane]
    if a.state:
        rows = [r for r in rows if r['state'].startswith(a.state)]
    if a.by_lane:
        rows = ([r for lane in lanes(c) for r in [x for x in rows if x['lane'] == lane][:a.top]] +
                [r for r in rows if not r['lane']][:a.top])
    elif a.top is not None:
        rows = rows[:a.top]
    if a.json:
        print(json.dumps([{k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in r.items()} for r in rows], ensure_ascii=False))
    else:
        for lane, s in stats.items():
            print('%s %s：在跑 %d／上限 %d，可開工 %d，還沒分類 %d' % (lane, c.get('LANE_NAME_' + lane, lane), s['running'], s['cap'], s['ready'], s['unclassified']))
        print("名次  任務                   段     分數    嚴/急/複 等了   狀態           標題")
        previous = object()
        for r in rows:
            if a.by_lane and r['lane'] != previous:
                print('線別：' + (r['lane'] or '沒有線別'))
                previous = r['lane']
            print('%s 線 %s 線內 %s' % (fmt(r), r['lane'] or '-', r['lane_rank'] or '-'))


def cmd_lanes(a, c):
    issues = load(a.input)
    now = dt.datetime.now(dt.timezone.utc)
    rows = rank(issues, now, c)
    stats = lane_stats(issues, rows, c)
    by = {i['id']: i for i in issues}
    result = []
    for row in rows:
        if row['rank'] is None:
            continue
        i = by[row['id']]; meta = md(i)
        item = dict(row, seg_name=SEG[row['seg']], occupied=occupied(i, row), now_active=active_now(i, now))
        for key in ('start_ok_at', 'start_ok_by', 'start_ok_why', 'now', 'now_by', 'now_until', 'order_moved_by', 'order_reason', 'order_moved_at', 'order_before', 'order_after'):
            item[key] = meta.get(key)
        if active_now(i, now):
            item['now_until'] = now_expiry(i)
        result.append(item)
    data = {'generated_at': now.astimezone(TZ).isoformat(),
            'slots': {'occupied': sum(occupied(by[r['id']], r) for r in rows), 'cap': slot_count(c)},
            'lanes': [dict(lane=lane, name=c.get('LANE_NAME_' + lane, lane), occupied=s['running'], cap=s['cap'], ready=s['ready'], unclassified=s['unclassified']) for lane, s in stats.items()],
            'rows': result,
            'moved_by_others': [dict(id=i['id'], title=i.get('title', ''), by=md(i).get('order_moved_by'), reason=md(i).get('order_reason'), at=md(i).get('order_moved_at')) for i in issues if moved_by_others(i)],
            'now': [dict(id=i['id'], title=i.get('title', ''), fact=md(i).get('now'), by=md(i).get('now_by'), until=now_expiry(i)) for i in issues if active_now(i, now)]}
    print(json.dumps(data, ensure_ascii=False, default=lambda x: x.isoformat()))


def cmd_why(a, c):
    issues = load(a.input); rows = rank(issues, conf=c); lane_stats(issues, rows, c)
    r = next((r for r in rows if r["id"] == a.task), None)
    if not r:
        sys.exit("未結案清單裡沒有 " + a.task)
    i = next(i for i in issues if i['id'] == a.task)
    print('線別：%s；線內名次：%s；開工紀錄：%s' % (r['lane'] or '未填', r['lane_rank'] or '—', md(i).get('start_ok_at') or '沒有'))
    if r["rank"] is None:
        return print("%s 是總覽：底下還有沒結案的子任務，不排名次；狀態：%s" % (r["id"], r["state"]))
    print("%s 第 %d 名，在「%s」這一段；狀態：%s" % (r["id"], r["rank"], SEG[r["seg"]], r["state"]))
    for k, v in r["parts"].items():
        print("  %-6s %6.2f" % (k, v))
    print("  合計   %6.2f%s" % (r["score"], "；最晚開工 " + r["latest"].astimezone(TZ).strftime("%m/%d %H:%M") if r["latest"] else ""))
    if r.get("moved"):
        print("  手動搬動：" + r["moved"])


def classify_todo(rows, cur):
    """分類表的每一列對到現在未結案的任務才寫；回傳（要寫的、略過的原因）。"""
    todo, skipped = [], []
    for r in rows:
        tid, new = r.get("id"), {k: (r.get(k) or "").strip() for k in ("sev", "urg", "cx")}
        if tid not in cur:
            skipped.append((tid, "不在未結案清單"))
        elif not (new["sev"] in ("1", "2", "3", "4") and new["urg"] in ("1", "2", "3", "4") and new["cx"] in ("S", "M", "L")):
            skipped.append((tid, "欄位不合格 sev=%(sev)r urg=%(urg)r cx=%(cx)r" % new))
        elif any(str(md(cur[tid]).get(k)) != v for k, v in new.items()):
            todo.append((tid, new))
    return todo, skipped


def restore_plan(backup, live):
    """備份裡每件還沒結案的任務，把這支工具會寫的欄位改回備份當時的值。回傳 [(任務, 要設的, 要清的)]。"""
    cur, plan = {i["id"]: i for i in live}, []
    for old in backup:
        now_i = cur.get(old.get("id"))
        if not now_i:
            continue
        was, has = md(old), md(now_i)
        put = {k: was[k] for k in OWNED if k in was and str(has.get(k)) != str(was[k])}
        drop = [k for k in OWNED if k not in was and k in has]
        if put or drop:
            plan.append((old["id"], put, drop))
    return plan


def backup_dir():
    d = os.path.join(os.getcwd(), ".cache", "task-order")
    os.makedirs(d, exist_ok=True)
    return d


def cmd_classify(a, c):
    if a.apply and a.input:
        sys.exit("--apply 一律讀現在的 Beads，不能和 --input 一起用")
    rows = list(csv.DictReader(open(a.file, encoding="utf-8"), delimiter="\t"))
    cur = {i["id"]: i for i in load(a.input)}
    todo, skipped = classify_todo(rows, cur)
    for tid, why in skipped:
        print("略過 %s：%s" % (tid, why))
    print("要寫入 %d 件（輸入 %d 列，未結案 %d 件）" % (len(todo), len(rows), len(cur)))
    if not a.apply:
        return print("這是預覽；加 --apply 才寫入")
    path = os.path.join(backup_dir(), "backup-%s-%d.json" % (dt.datetime.now(TZ).strftime("%Y%m%dT%H%M%S%f"), os.getpid()))
    with open(path, "x", encoding="utf-8") as f:        # 不覆蓋既有備份
        json.dump(list(cur.values()), f, ensure_ascii=False)
    print("備份：%s；中途失敗用 restore 這個檔還原" % path)
    done = 0
    for n, (task, new) in enumerate(todo, 1):
        if n % 50 == 1 and n > 1:                        # 批次寫入期間有任務結案就不寫
            live = {i["id"] for i in load()}
        elif n == 1:
            live = set(cur)
        if task not in live:
            print("略過 %s：寫入期間已結案" % task)
            continue
        bd_set(task, dict(new, cls_at=stamp(), cls_by=a.by))
        done += 1
        if n % 50 == 0:
            print("已處理 %d／%d" % (n, len(todo)))
    for old in sorted(glob.glob(os.path.join(backup_dir(), "backup-*.json")))[:-5]:   # 全部寫完才清舊備份，留 5 份
        os.remove(old)
    print("寫入完成 %d 件" % done)


def cmd_restore(a, c):
    plan = restore_plan(json.load(open(a.file, encoding="utf-8")), load())
    print("要還原 %d 件" % len(plan))
    for task, put, drop in plan[:10]:
        print("  %s 設回 %s；清掉 %s" % (task, put or "無", drop or "無"))
    if not a.apply:
        return print("這是預覽；加 --apply 才寫入")
    for task, put, drop in plan:
        bd_set(task, put, unset=drop)
    print("還原完成 %d 件" % len(plan))


def cmd_move(a, c):
    anchor, key = (a.before, "order_before") if a.before else (a.after, "order_after")
    seg = {r["id"]: r["seg"] for r in rank(load(), conf=c)}
    for who, tid in (("要搬的任務", a.task), ("基準任務", anchor)):
        if tid in ("TOP", "BOTTOM") and who == "基準任務":
            continue
        if tid not in seg:
            sys.exit("%s不在未結案清單：%s" % (who, tid))
        if seg[tid] == 5:
            sys.exit("%s是總覽，不能搬動：%s" % (who, tid))
    if anchor == a.task:
        sys.exit("不能把任務排在自己前後")
    if anchor == 'TOP' and not a.until:
        sys.exit('排到最前面需要 --until 到期日')
    if anchor != 'TOP' and a.until:
        sys.exit('--until 只適用排到 TOP')
    until = end_of_day(a.until) if a.until else None
    bd_set(a.task, dict({key: anchor, "order_moved_at": stamp(), "order_moved_by": a.by, "order_reason": a.reason}, **({'order_until': until} if until else {})),
           unset=["order_after" if a.before else "order_before"] + ([] if until else ['order_until']),
           comment="順序：%s 搬到 %s %s。理由：%s（%s）" % (a.task, anchor, "前面" if a.before else "後面", a.reason, a.by))
    print("已記錄")


def cmd_now(a, c):
    if a.task not in {i["id"] for i in load()}:
        sys.exit("不在未結案清單：" + a.task)
    if a.clear:
        bd_set(a.task, {"now_cleared_at": stamp()}, unset=["now"], comment="順序：離開「立刻」（%s）" % a.by)
    else:
        if a.fact not in (1, 2, 3, 4) or not a.evidence:
            sys.exit("要給 --fact 1～4 與 --evidence 一句事實與出處")
        until = end_of_day(a.until or (dt.datetime.now(TZ).date() + dt.timedelta(days=int(c['NOW_USER_DAYS']))).isoformat()) if a.fact == 4 else None
        bd_set(a.task, dict({"now": "%d：%s" % (a.fact, a.evidence), "now_at": stamp(), 'now_by': a.by}, **({'now_until': until} if until else {})), unset=[] if until else ['now_until'],
               comment="順序：進「立刻」，條件 %d：%s（%s）" % (a.fact, a.evidence, a.by))
    print("已記錄；記得發事件行通知使用者")


def cmd_changes(a, c):
    days = a.days if a.days is not None else c["CHANGES_DAYS"]
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    for i in load(a.input):
        m = md(i)
        for key, what in (("order_moved_at", "搬動"), ("now_at", "進立刻"), ("now_cleared_at", "離開立刻")):
            t = ts(m.get(key))
            if t and t >= cut:
                print("%s %s %s %s %s" % (t.astimezone(TZ).strftime("%m/%d %H:%M"), what, i["id"], m.get('order_moved_by', '') if what == '搬動' else m.get('now_by', ''), m.get("order_reason") if what == "搬動" else (m.get("now") or "")))


def end_of_day(value):
    try:
        return dt.datetime.combine(dt.date.fromisoformat(value), dt.time(23, 59, 59), TZ).isoformat()
    except ValueError:
        sys.exit('日期須為 YYYY-MM-DD')


def cmd_start(a, c):
    if a.input and not a.dry_run:
        sys.exit('--input 只可搭配 --dry-run')
    if a.dry_run:
        return start_locked(a, c, None)
    root = os.environ.get('BACKGROUND_TASK_ROOT')
    if not root:
        common = subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], text=True).strip()
        root = os.path.join(os.path.dirname(common), '.background-task')
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, 'task-order-start.lock'), 'a', encoding='utf-8') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        start_locked(a, c, root)


def start_locked(a, c, root):
    issues = load(a.input)
    now = dt.datetime.now(dt.timezone.utc)
    ok, reason, ahead = start_check(a.task, issues, now, c)
    issue = next((i for i in issues if i['id'] == a.task), {})
    if not ok and not ahead and issue:
        rows = rank(issues, now, c)
        index = next((n for n, row in enumerate(rows) if row['id'] == a.task), 0)
        ahead = [r['id'] for r in rows[:index] if r['rank'] and md(next((i for i in issues if i['id'] == r['id']), {})).get('lane') == md(issue).get('lane')][-3:]
    if root:
        try:
            if ok and not md(issue).get('start_ok_at'):
                bd_set(a.task, dict(start_ok_at=stamp(), start_ok_by=a.by, start_ok_why=reason), comment='開工檢查通過：%s（%s）' % (reason, a.by))
        except SystemExit:
            with open(os.path.join(root, 'task-order-start.jsonl'), 'a', encoding='utf-8') as f:
                f.write(json.dumps(dict(at=stamp(), task=a.task, lane=md(issue).get('lane'), ok=False, reason='寫入失敗'), ensure_ascii=False) + '\n')
            raise
        with open(os.path.join(root, 'task-order-start.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(dict(at=stamp(), task=a.task, lane=md(issue).get('lane'), ok=ok, reason=reason), ensure_ascii=False) + '\n')
    print(('可以開工：' if ok else '不能開工：') + reason)
    if ahead:
        print('前面的任務：' + '、'.join(ahead))
    if not ok:
        print('請等候、先做前面的任務，或請使用者點名。')
    if not ok:
        sys.exit(1)


def codex_cost(session):
    """ponytail: 只算 Codex，取未快取輸入加輸出；Claude 的用量沒有算，要算就再讀 ~/.claude/projects。"""
    last = None
    for f in glob.glob(os.path.expanduser("~/.codex/sessions/*/*/*/*%s*.jsonl" % session)):
        for line in open(f, encoding="utf-8", errors="replace"):
            if '"token_count"' in line:
                try:
                    tot = ((json.loads(line).get("payload") or {}).get("info") or {}).get("total_token_usage")
                except ValueError:
                    continue
                last = tot or last
    return (last["input_tokens"] - last.get("cached_input_tokens", 0) + last["output_tokens"]) if last else 0


def cmd_usage(a, c):
    path = os.path.join("docs", "records", a.task, "agent-sessions.tsv")
    if not os.path.exists(path):
        sys.exit("沒有 " + path)
    sids = {r["session"] for r in csv.DictReader(open(path, encoding="utf-8"), delimiter="\t") if r.get("harness") == "codex" and r.get("session")}
    used = sum(codex_cost(s) for s in sids)
    i = next((i for i in bd_json(["show", a.task]) if i.get("id") == a.task), {})
    budget = int(md(i).get("cx_budget") or c["CX_BUDGET_L"])
    print("%s：%d 個 Codex session，用量 %.2f 百萬；預估 %.2f 百萬；%s" % (a.task, len(sids), used / 1e6, budget / 1e6,
          "超過預估 %.1f 倍，該停下來回報" % c["USAGE_ALERT"] if used > budget * c["USAGE_ALERT"] else "在預估內"))


def selftest():
    now = dt.datetime(2026, 12, 4, 4, 0, tzinfo=dt.timezone.utc)      # 週五 12:00 台北
    c = dict(CONF)

    def t(i, sev=None, urg=None, cx=None, due=None, created="2026-12-04T00:00:00Z", status="open", deps=(), **m):
        cx = None if m.pop("nocx", False) else (cx or ("S" if sev else None))
        meta = {k: v for k, v in dict(sev=sev, urg=urg, cx=cx, lane='fix', due_source='自測' if due else None, **m).items() if v is not None}
        return dict(id=i, title=i, status=status, created_at=created, due_at=due, metadata=meta, labels=[],
                    dependencies=[dict(depends_on_id=d, type="blocks") for d in deps])
    assert date_term(now + dt.timedelta(days=20), now, c) == 2.4
    assert date_term(now, now, c) == 8.8
    assert date_term(now - dt.timedelta(days=9), now, c) == 12
    assert date_term(None, now, c) == 0
    assert workdays_between(dt.datetime(2026, 12, 4, tzinfo=TZ), dt.datetime(2026, 12, 8, tzinfo=TZ)) == 2      # 週五到週二：週一、週二
    assert minus_workdays(dt.datetime(2026, 12, 7, 1, tzinfo=TZ), 4).astimezone(TZ).strftime("%m/%d") == "12/01"
    base = [t("a", 4, 1), t("b", 2, 4), t("c", 3, 3), t("d"), t("e", 1, 1)]
    assert [r["id"] for r in rank(base, now, c)] == ["c", "b", "a", "e", "d"], [r["id"] for r in rank(base, now, c)]
    # 嚴重度 4 等超過 1 個上班日沒開工 → 等太久保底，排到照分數的前面
    old = [t("a", 4, 1, created="2026-12-01T00:00:00Z"), t("c", 3, 3)]
    assert [(r["id"], r["seg"]) for r in rank(old, now, c)] == [("a", 2), ("c", 3)]
    # 立刻最前；沒分類最後
    r = rank(base + [t("n", 1, 1, now="1：測試")], now, c)
    assert r[0]["id"] == "n" and r[-1]["id"] == "d"
    assert r[-1]["seg"] == 4 and r[0]["seg"] == 0
    # 到期保底：12/07 01:00 截止、複雜度大 → 最晚開工 12/01，現在已過 → 排在照分數的前面
    r = rank(base + [t("w", 1, 1, "L", due="2026-12-06T17:00:00Z")], now, c)
    assert r[0]["id"] == "w" and r[0]["seg"] == 1
    # 同一件在跑就不進保底
    r = rank(base + [t("w", 1, 1, "L", due="2026-12-06T17:00:00Z", status="in_progress")], now, c)
    assert next(x for x in r if x["id"] == "w")["seg"] == 3
    # 等太久保底：緊急度 3、分類後等 6 個上班日（上限 5）
    c5 = dict(c, WAIT_CAP_3=5)
    r = rank(base + [t("h", 2, 3, cls_at="2026-11-26T00:00:00Z")], now, c5)
    assert r[0]["id"] == "h" and r[0]["seg"] == 2
    assert next(x for x in rank(base + [t("h", 2, 3, cls_at="2026-11-30T00:00:00Z")], now, c5) if x["id"] == "h")["seg"] == 3
    # 上限是 0 代表這一級不設：同一件不進保底
    assert next(x for x in rank(base + [t("h", 2, 3, cls_at="2026-11-26T00:00:00Z")], now, c) if x["id"] == "h")["seg"] == 3
    # 總覽：底下還有沒結案的子任務，不排名次、放最後；子任務照常排
    kid = t("k", 4, 3); kid["dependencies"] = [dict(depends_on_id="p", type="parent-child")]
    r = rank(base + [t("p", 4, 3), kid], now, c)
    assert r[-1]["id"] == "p" and r[-1]["seg"] == 5 and r[0]["id"] == "k"
    assert r[-1]["rank"] is None and [x["rank"] for x in r[:-1]] == list(range(1, len(r))), "總覽沒有名次，其餘連號"
    # 總覽不能當搬動的基準，也不能被搬
    r = rank(base + [t("p", 4, 3, order_before="TOP", order_moved_at="1"), kid, t("x", 1, 1, order_after="p", order_moved_at="2")], now, c)
    assert r[-1]["id"] == "p" and "moved" not in next(z for z in r if z["id"] == "x")
    # 搬動可以越過「立刻」
    r = rank(base + [t("n", 1, 1, now="1：測試"), t("x", 1, 1, order_before="n", order_moved_at="1")], now, c)
    assert [z["id"] for z in r][:2] == ["x", "n"], [z["id"] for z in r]
    # 被搬的跟著基準走：先讓 e 排在 a 前面，再讓 a 排到 c 前面 → e、a、c
    r = rank([t("c", 3, 3), t("b", 2, 4), t("a", 4, 1, order_before="c", order_moved_at="2"), t("e", 1, 1, order_before="a", order_moved_at="1")], now, c)
    assert [z["id"] for z in r] == ["e", "a", "c", "b"], [z["id"] for z in r]
    # 互相當基準的不套
    r = rank([t("c", 3, 3, order_before="e", order_moved_at="1"), t("e", 1, 1, order_before="c", order_moved_at="2")], now, c)
    assert [z["id"] for z in r] == ["c", "e"]
    # 三個分類缺一個就是還沒分類；有截止時間時照「大」算最晚開工
    r = rank(base + [t("h", 4, 4, nocx=True)], now, c)
    assert next(z for z in r if z["id"] == "h")["seg"] == 4 and r[0]["id"] == "c"
    r = rank(base + [t("h", 4, 4, nocx=True, due="2026-12-09T17:00:00Z")], now, c)       # 12/10 01:00 截止，往前 4 個上班日是 12/04 01:00
    assert r[0]["id"] == "h" and r[0]["seg"] == 1
    # 帶等人標籤的 in_progress 不算在跑：過了最晚開工一樣進到期保底
    w = t("w", 1, 1, "L", due="2026-12-06T17:00:00Z", status="in_progress"); w["labels"] = ["ready-for-human"]
    r = rank(base + [w], now, c)
    assert r[0]["id"] == "w" and r[0]["seg"] == 1 and r[0]["state"] == "等使用者"
    # 分類表：只寫未結案、欄位合格、值有變的
    cur = {"a": t("a", 4, 1), "b": t("b")}
    todo, skipped = classify_todo([dict(id="a", sev="4", urg="1", cx="S"), dict(id="b", sev="2", urg="2", cx="M"), dict(id="gone", sev="1", urg="1", cx="S"),
                                   dict(id="b", sev="9", urg="1", cx="S"), dict(id="b", sev=None, urg="1", cx="S")], cur)
    assert todo == [("b", {"sev": "2", "urg": "2", "cx": "M"})] and [x[0] for x in skipped] == ["gone", "b", "b"], (todo, skipped)
    # 還原：改回備份的值，備份裡沒有的清掉，別的欄位不碰，已結案的不動
    old = [t("a", 4, 1, keep="x"), t("b"), t("z", 1, 1)]
    new = [t("a", 2, 2, keep="y", cls_at="t"), t("b", 3, 3, order_before="a")]
    plan = restore_plan(old, new)
    assert plan == [("a", {"sev": 4, "urg": 1}, ["cls_at"]), ("b", {}, ["sev", "urg", "cx", "order_before"])], plan
    # 壞日期不讓整次排名退出
    assert rank([t("c", 3, 3, cls_at="不是日期", due="也不是")], now, c)[0]["id"] == "c"
    # 擋住別人：e 擋住 c，e 的分數拉到 c 之上
    r = rank([t("c", 3, 3, deps=["e"]), t("e", 1, 1), t("b", 2, 4)], now, c)
    assert [x["id"] for x in r] == ["e", "c", "b"], [x["id"] for x in r]
    # 手動搬動：e 排到 c 前面；基準不存在時不套
    r = rank(base[:4] + [t("e", 1, 1, order_before="c", order_moved_at="2026-12-04T01:00:00Z")], now, c)
    assert [x["id"] for x in r][:2] == ["e", "c"]
    r = rank(base[:4] + [t("e", 1, 1, order_before="zzz", order_moved_at="2026-12-04T01:00:00Z")], now, c)
    assert [x["id"] for x in r] == ["c", "b", "a", "e", "d"]
    r = rank(base[:4] + [t("e", 1, 1, order_before="TOP", order_moved_at="x", order_until="2026-12-05T00:00:00+08:00"), t("n", 1, 1, now="4：點名", now_until="2026-12-05T00:00:00+08:00")], now, c)
    assert [x["id"] for x in r][:2] == ["e", "n"]
    # 壞欄位不能讓整支壞掉
    assert [x["id"] for x in rank([dict(id="z", status="open", dependencies="oops", labels="x", metadata="y"), t("c", 3, 3)], now, c)] == ["c", "z"]
    # 狀態：延後沒寫理由要看得出來
    i = t("x", 2, 2); i["defer_until"] = "2026-12-20T00:00:00Z"
    assert state_of(i, {"x"}, now) == "延後：沒寫理由"
    i["metadata"]["wait_reason"] = "prod-window"
    assert state_of(i, {"x"}, now) == "延後：prod-window"
    assert state_of(t("y", deps=["x"]), {"x", "y"}, now).startswith("被擋住")
    import runpy
    runpy.run_path(os.path.join(HERE, 'tests', 'lanes_start_selftest.py'))
    print("selftest 通過")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("--top", type=int); p.add_argument("--lead"); p.add_argument("--json", action="store_true"); p.add_argument("--input"); p.add_argument('--lane'); p.add_argument('--by-lane', action='store_true'); p.add_argument('--state')
    p = sub.add_parser('lanes'); p.add_argument('--json', action='store_true', required=True); p.add_argument('--input')
    p = sub.add_parser("why"); p.add_argument("task"); p.add_argument("--input")
    p = sub.add_parser("classify"); p.add_argument("file"); p.add_argument("--apply", action="store_true"); p.add_argument("--by", default="顧問"); p.add_argument("--input")
    p = sub.add_parser("move"); p.add_argument("task"); g = p.add_mutually_exclusive_group(required=True); g.add_argument("--before"); g.add_argument("--after")
    p.add_argument("--reason", required=True); p.add_argument("--by", default="主控"); p.add_argument('--until', help='只適用排到 TOP 的到期日期 YYYY-MM-DD')
    p = sub.add_parser("now"); p.add_argument("task"); p.add_argument("--fact", type=int); p.add_argument("--evidence"); p.add_argument("--clear", action="store_true"); p.add_argument("--by", default="主控"); p.add_argument('--until')
    p = sub.add_parser('start'); p.add_argument('task'); p.add_argument('--dry-run', action='store_true'); p.add_argument('--input'); p.add_argument('--by', default='主控')
    p = sub.add_parser("changes"); p.add_argument("--days", type=int); p.add_argument("--input")
    p = sub.add_parser("usage"); p.add_argument("task")
    p = sub.add_parser("restore"); p.add_argument("file"); p.add_argument("--apply", action="store_true")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "selftest":
        return selftest()
    {"list": cmd_list, "lanes": cmd_lanes, "why": cmd_why, "classify": cmd_classify, "move": cmd_move, "now": cmd_now, "changes": cmd_changes, "usage": cmd_usage, "restore": cmd_restore, 'start': cmd_start}[a.cmd](a, load_conf())


if __name__ == "__main__":
    main()
