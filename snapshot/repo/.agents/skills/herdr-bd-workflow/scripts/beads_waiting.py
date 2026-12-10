"""讀 Beads 快照，檢查等人閘門、到期與狀態，或產生完整清單。

帶 --session 的每輪檢查在該 session inbox 保存上一輪狀態：等使用者和到期再問
只列新出現或剛到期的，其餘合計；專案欄位只在首次看到任務時提醒。--digest
不改狀態並列完整清單。無 --session 的離線用法不保存跨輪狀態。
"""
import argparse
import fcntl
import importlib
import itertools
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

USER_FLAGS = ("⚠ 等使用者", "⚠ 到期再問", "⚠ 逾期")
inbox = importlib.import_module("inbox")
WAIT_SAID = re.compile(r"觸發條件|交件|等\s*(Lead|主控|使用者)|待.{0,6}(終審|核對|決定)|等.{0,8}決定")


def task_order():
    """載入同目錄的 task-order.py（檔名有連字號，不能直接 import）。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("task_order", os.path.join(os.path.dirname(os.path.abspath(__file__)), "task-order.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def classified(issue):
    """三個分類都填了才算（task-order.py 的 sev、urg、cx）。"""
    m = issue.get("metadata")
    return (isinstance(m, dict) and str(m.get("sev")) in ("1", "2", "3", "4") and str(m.get("urg")) in ("1", "2", "3", "4")
            and str(m.get("cx")).upper() in ("S", "M", "L"))


def last_comment_waits(issue):
    """最後一則留言是不是寫著交件或在等人。有的話不能當成排隊中，要補標籤。
    工作流規定停手等人時留言「觸發條件：…」，這一句也算。"""
    cs = [c for c in (issue.get("comments") if isinstance(issue.get("comments"), list) else []) if isinstance(c, dict)]
    if not cs:
        return False
    last = max(cs, key=lambda c: str(c.get("created_at") or ""))
    return bool(WAIT_SAID.search(str(last.get("text") or "")))


def open_tasks(issues):
    return [i for i in issues if isinstance(i, dict) and i.get("id") and i.get("status") != "closed" and i.get("issue_type") != "gate"]


def owners(issue, ctx):
    """活著的明確主控優先；失效時按活著主控的 scope 判斷。重疊範圍保留雙方並由 inbox 提醒。"""
    meta = issue.get("metadata") or {}
    marker = str(meta.get("lead_session") or "").strip() if isinstance(meta, dict) else ""
    if marker in ctx.leads:
        return {marker}
    return {sid for sid, (_, settings) in ctx.leads.items()
            if in_scope(issue.get("id") or "", settings.get("FALLBACK_SCOPE_ROOTS", "").split())}


def ownership(issue, ctx):
    """舊的無 session CLI 保留原行為；正式兜底一定傳 --session。"""
    if not ctx.session:
        return "mine" if in_scope(issue.get("id") or "", ctx.roots) else "legacy"
    assigned = owners(issue, ctx)
    return "mine" if ctx.session in assigned else "other" if assigned else "unowned"


def unowned_age(issue, now):
    """擱置天數從最後更新起算；缺 updated_at 才用建立日，缺日期明說。"""
    updated = ts(issue.get("updated_at")) or ts(issue.get("created_at"))
    return "沒人負責、擱了 %d 天" % max(0, (now - updated).days) if updated else "沒人負責、擱置天數不明"


def notify_unowned(ctx):
    # 沒有任何活動主控開開關時寧可重複，不讓等使用者／逾期消失。
    return not ctx.unowned_leads or ctx.session in ctx.unowned_leads


def ts(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def trigger(issue):
    notes = [c.get("text") or "" for c in issue.get("comments") or []]
    texts = [t for t in notes if "觸發" in t]
    if texts:
        return texts[-1].split("觸發", 1)[1].lstrip("條件：: ").replace("\n", " ")[:70]
    return ("最後留言：" + notes[-1].replace("\n", " ")[:64]) if notes else "（沒有留言）"


def waiting_age(issue, now):
    comments = [c for c in issue.get("comments") or [] if "觸發" in (c.get("text") or "")]
    started = ts(comments[-1].get("created_at")) if comments else None
    started = started or ts(issue.get("updated_at")) or ts(issue.get("created_at"))
    return "已等 %d 天" % max(0, (now - started).days) if started else "已等時間不明"


def waiting_priority(issue, ctx):
    deadlines = [ts(issue.get("due_at"))]
    deadlines += [ts(other.get("due_at")) for other in ctx.by_id.values()
                  if other.get("issue_type") == "gate" and other.get("status") != "closed"
                  and issue.get("id") in blockers(other)]
    deadlines = [d for d in deadlines if d]
    comments = [c for c in issue.get("comments") or [] if "觸發" in (c.get("text") or "")]
    started = ts(comments[-1].get("created_at")) if comments else None
    return (not bool(deadlines), min(deadlines, default=datetime.max.replace(tzinfo=timezone.utc)),
            started or ts(issue.get("updated_at")) or ts(issue.get("created_at")) or ctx.now)


def in_scope(iid, roots):
    # 「!id」排除該任務與其子任務（另一個 session 接手的分支），排除優先於納入
    def under(r):
        return iid == r or iid.startswith(r + ".")
    if any(under(r[1:]) for r in roots if r.startswith("!")):
        return False
    return any(under(r) for r in roots if not r.startswith("!"))


def confirmed(issue):
    """使用者確認契約的紀錄要寫自己的 id，繼承來的標籤或 metadata 都不算。"""
    v = str((issue.get("metadata") or {}).get("contract_confirmed") or "")
    return v.startswith((issue.get("id") or "") + "@")


def blockers(issue):
    return [d.get("depends_on_id") for d in issue.get("dependencies") or [] if d.get("type") == "blocks"]


def parents(issue):
    """上層：parent-child 依賴，加上 id 去掉最後一段（bd create --parent 的 id 形狀）。"""
    iid = issue.get("id") or ""
    ps = {d.get("depends_on_id") for d in issue.get("dependencies") or [] if d.get("type") == "parent-child"}
    if "." in iid:
        ps.add(iid.rsplit(".", 1)[0])
    return ps - {None, iid}


def pane_stopped(pane, pane_status):
    """讀得到 Herdr、而且 pane 不在 working（不在清單也算停）；讀不到一律當沒停，不誤報。"""
    return pane_status is not None and pane_status.get(pane) != "working"


def read_pane_status(path=None):
    try:
        if path:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        else:
            result = subprocess.run([os.environ.get("HERDR_BIN", "herdr"), "agent", "list"],
                                    capture_output=True, text=True, check=True, timeout=10)
            data = json.loads(result.stdout)
        return {ag["pane_id"]: ag.get("agent_status") for ag in data["result"]["agents"]}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def gate_time(value):
    target = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if target.tzinfo is None:
        raise ValueError("time 閘門必須包含時區")
    return target


def check_cond(raw, pane_status, repo, cache, now=None):
    """gate_when：空白分隔的條件，全部成立才算成立。回傳 (成立?, 說明)；寫錯或查不到丟 ValueError。"""
    done, parts = True, []
    for tok in raw.split():
        kind, _, val = tok.partition(":")
        if kind == "merged":
            sha, _, ref = val.partition("@")
            if not re.fullmatch(r"[0-9a-fA-F]{7,40}", sha) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", ref):
                raise ValueError("要寫 merged:<commit>@<分支>：" + tok)
            if (sha, ref) not in cache:
                try:
                    cache[sha, ref] = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", sha, ref],
                                                     capture_output=True).returncode
                except OSError:
                    cache[sha, ref] = -1
            if cache[sha, ref] not in (0, 1):
                raise ValueError("git 查不到 " + tok)
            ok = cache[sha, ref] == 0
        elif kind == "time":
            target = gate_time(val)
            ok = target <= (now or datetime.now(timezone.utc))
        elif kind == "file":
            if not val.startswith("/"):
                raise ValueError("要寫絕對路徑：" + tok)
            ok = os.path.exists(val)
        elif kind == "pane" and val:
            ok = pane_stopped(val, pane_status)
        else:
            raise ValueError("看不懂：" + tok)
        done = done and ok
        parts.append(tok + ("（成立）" if ok else "（未成立）"))
    return done, " ".join(parts)


def cond_of(ctx, iid):
    """(成立?, 說明, 錯誤)；沒寫 gate_when 回 (None, "", None)。一輪只算一次。"""
    if iid not in ctx.conds:
        raw = str(((ctx.by_id.get(iid) or {}).get("metadata") or {}).get("gate_when") or "").strip()
        try:
            ctx.conds[iid] = (*check_cond(raw, ctx.pane_status, ctx.repo, ctx.git, ctx.now), None) if raw else (None, "", None)
        except ValueError as e:
            ctx.conds[iid] = (None, raw, str(e))
    return ctx.conds[iid]


def runnable(issue, status_of, roots, busy, now, label):
    """範圍內、有標籤、沒在等人、沒被擋、不是傘狀、沒人在做的任務（確認紀錄另外判斷）。"""
    iid = issue.get("id") or ""
    labels = issue.get("labels") or []
    if issue.get("status") not in ("open", "in_progress") or issue.get("issue_type") in ("gate", "epic"):
        return False
    if not in_scope(iid, roots) or label not in labels or iid in busy:
        return False
    if "waiting-lead" in labels or "ready-for-human" in labels:
        return False
    du = ts(issue.get("defer_until"))
    if du and du > now:
        return False
    if any(status_of.get(b) != "closed" for b in blockers(issue)):  # 不在匯出檔的也當擋住，與 classify 一致
        return False
    return not any(k.startswith(iid + ".") and v != "closed" for k, v in status_of.items())


def classify(issue, ctx):
    """回傳 (flag, 說明)；flag 為 None 表示略過，說明是略過原因。"""
    labels = issue.get("labels") or []
    now, status_of = ctx.now, ctx.status_of
    du = ts(issue.get("defer_until"))
    if du and du > now:
        if "waiting-lead" in labels and "ready-for-human" not in labels:
            without_defer = dict(issue, defer_until=None, due_at=None)
            flag, why = classify(without_defer, ctx)
            if flag == "⚠ 等Lead 已觸發":
                return flag, why
        return None, "延後到 " + issue["defer_until"]
    due = ts(issue.get("due_at"))
    if issue.get("issue_type") == "gate":
        met, what, err = cond_of(ctx, issue.get("id"))
        if err:
            return "⚠ 解析失敗", "gate_when " + err
        if met:
            return "⚠ 閘門條件已成立", what + "，還沒 resolve"
        if not due:
            return "⚠ 閘門缺預計", "里程碑卡沒有 --due，忘了 resolve 時不會報逾期"
        if due <= now:
            return "⚠ 閘門逾期", "預計 " + issue["due_at"] + " 前發生，還沒 resolve"
        return None, "閘門未到預計時間" + ("（條件 " + what + "）" if what else "")
    # 逾期與等使用者每輪都列，蓋過 waiting-lead 的閘門（使用者 10/17 定：不漏掉、讓決定不拖）
    if due and due <= now:
        return "⚠ 逾期", "期限 " + issue["due_at"] + " 已過；觸發：" + trigger(issue)
    if "ready-for-human" in labels:
        if du:
            return "⚠ 到期再問", "延後到 " + issue["defer_until"] + "，該再問使用者"
        return "⚠ 等使用者", "要使用者：" + trigger(issue)
    if "waiting-lead" in labels:
        blocks = blockers(issue)
        missing = [b for b in blocks if b not in status_of]
        if missing:
            return "⚠ 等Lead 缺閘門", "閘門 " + ",".join(map(str, missing)) + " 不在匯出檔；觸發：" + trigger(issue)
        # 里程碑卡的 gate_when 已成立、只是還沒 resolve：當閘門已開（卡本身另列「閘門條件已成立」）
        met_cards = [b for b in blocks if status_of[b] != "closed"
                     and ctx.by_id[b].get("issue_type") == "gate" and cond_of(ctx, b)[0]]
        open_blockers = [b for b in blocks if status_of[b] != "closed" and b not in met_cards]
        if open_blockers:
            return None, "等 " + ",".join(open_blockers) + " 結案"
        met, what, err = cond_of(ctx, issue.get("id"))
        if err:
            return "⚠ 解析失敗", "gate_when " + err
        if met is False:
            return None, "等條件 " + what
        pane = (issue.get("metadata") or {}).get("wait_pane")
        if pane and not pane_stopped(pane, ctx.pane_status):
            return None, "等 pane " + str(pane) + " 停手" + ("（讀不到 Herdr 狀態）" if ctx.pane_status is None else "")
        gates = (["時間到"] if du else []) + (["pane 已停"] if pane else []) + (["條件已成立"] if met else [])
        if blocks:
            gates.append("閘門 " + ",".join(met_cards) + " 條件已成立、還沒 resolve" if met_cards else "閘門已關")
        if not gates:
            return "⚠ 等Lead 缺閘門", "觸發：" + trigger(issue)
        return "⚠ 等Lead 已觸發", "／".join(gates) + "；觸發：" + trigger(issue)
    # 在跑的不列「到期重看」：常是先設重看時間再派工、派工後忘了清；給使用者的（上面三種）照列
    running = is_running(issue, ctx)
    if du:
        if running:
            return None, "在跑，略過到期重看（延後到 " + issue["defer_until"] + "）"
        return "⚠ 到期重看", "延後到 " + issue["defer_until"] + "，Lead 決定做、再延後或結案"
    return None, "在跑" if running else ""


def is_running(issue, ctx):
    """panes.tsv 登記這件的 pane，或 wait_pane 的 pane 在 working／blocked；讀不到 Herdr 時有 pane 就當在跑。
    waiting-lead 的 wait_pane 是閘門（等別人的 pane），不算這件在跑。"""
    if issue.get("id") in getattr(ctx, "run_tasks", set()):
        return True
    panes = [p for p, b in ctx.pane_beads if b == issue.get("id")]
    wp = (issue.get("metadata") or {}).get("wait_pane")
    panes += [wp] if wp and "waiting-lead" not in (issue.get("labels") or []) else []
    return bool(panes) and (ctx.pane_status is None or any(ctx.pane_status.get(p) in ("working", "blocked") for p in panes))


def state_flag(issue, ctx):
    """狀態不明：範圍內、未結案、不是 gate、classify 沒列的任務。"""
    iid, labels = issue.get("id") or "", issue.get("labels") or []
    if is_running(issue, ctx):
        return None, "在跑"
    du = ts(issue.get("defer_until"))
    if issue.get("issue_type") == "epic" or iid in ctx.open_parents:
        return None, "總覽型（底下還有未結案子任務）"
    if {"waiting-lead", "ready-for-human"} & set(labels) or du:
        return None, "等人或延後"
    status, own = issue.get("status"), ctx.label in labels and confirmed(issue)
    if own and status in ("open", "in_progress"):
        return None, "可派（契約已確認）"
    if ctx.label in labels and not own and runnable(issue, ctx.status_of, ctx.dispatch_roots, ctx.busy, ctx.now, ctx.label):
        return None, "列在契約未確認"
    waits = last_comment_waits(issue)
    if status == "open" and ctx.label not in labels and classified(issue) and not waits:
        held = [b for b in blockers(issue) if ctx.status_of.get(b) != "closed"]
        return None, "排隊中" + ("（被 " + ",".join(map(str, held)) + " 擋著）" if held else "")   # 照 task-order.py 的順序等空位
    miss = ["deferred 沒有重看日期"] if status == "deferred" else ([] if status in ("open", "in_progress") else ["狀態 " + str(status)])
    if ctx.label in labels and not own:
        miss.append(ctx.label + " 沒有自己 id 的確認紀錄")
    elif ctx.label not in labels:
        miss.append("沒有 waiting-lead／ready-for-human／" + ctx.label
                    + ("；最後一則留言寫著交件或在等人，補標籤" if waits and classified(issue) else ""))
    if status == "in_progress":
        miss.append("沒有 pane 在做")
    held = [b for b in blockers(issue) if ctx.status_of.get(b) != "closed"]
    if held:
        miss.append("被 " + ",".join(map(str, held)) + " 擋著")
    return "⚠ 狀態不明", "；".join(miss)


def build_ctx(a, issues, now):
    sid = getattr(a, "session", None)
    retained, errors = inbox.selected_sessions(now, inherit_env=False) if sid else ({}, [])
    leads = {s: (row, conf) for s, (row, conf) in retained.items()
             if row.get("active") and inbox.runs.alive(row)}
    settings = retained.get(sid, ({}, {}))[1]
    scope = a.scope_roots if a.scope_roots is not None else settings.get("FALLBACK_SCOPE_ROOTS", "")
    pane_status = read_pane_status(a.agents) if a.agents else None
    pane_beads = []
    for f in a.busy:
        try:
            pane_beads += [(c[0], c[2]) for c in (ln.rstrip("\n").split("\t") for ln in open(f, encoding="utf-8")
                                                  if not ln.startswith("#") and ln.count("\t") >= 2)]
        except OSError:
            pass
    run_tasks = set()
    if getattr(a, "runs", None):
        try:
            run_tasks = set(json.loads(Path(a.runs).read_text())["task_ids"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    by_id = {i.get("id"): i for i in issues}
    open_parents, scope_gates, roots = set(), set(), scope.split()
    for i in issues:
        try:
            iid = i.get("id") or ""
            if i.get("status") != "closed":
                open_parents |= parents(i)
            if in_scope(iid, roots):
                scope_gates.update(blockers(i))
        except (AttributeError, TypeError):
            pass  # 壞欄位略過；逐件檢查多半會列「解析失敗」，這筆的上層／後續判斷可能不完整
    raw_limit = os.environ.get("FALLBACK_TOP_LIMIT") or settings.get("FALLBACK_TOP_LIMIT") or ""
    top_limit = int(raw_limit) if raw_limit.isdigit() and int(raw_limit) > 0 else 10
    ctx = SimpleNamespace(
        now=now, by_id=by_id, status_of={k: v.get("status") for k, v in by_id.items()}, pane_status=pane_status,
        pane_beads=pane_beads, run_tasks=run_tasks, busy={b for _, b in pane_beads} | run_tasks, roots=roots, scope_gates=scope_gates, label=a.dispatch_label,
        repo=a.repo, git={}, conds={},
        open_parents=open_parents, session=sid, leads=leads, lead_errors=errors,
        unowned_leads={s for s, (_, c) in leads.items() if c.get("FALLBACK_UNOWNED", "").lower() == "yes"},
        top_limit=top_limit, followup_start=os.environ.get("FALLBACK_FOLLOWUP_START") or settings.get("FALLBACK_FOLLOWUP_START", ""))
    # 明確認領在 scope 外的任務也接受狀態檢查與可派提示；別人的任務在入口排除。
    ctx.dispatch_roots = roots + [i["id"] for i in issues if sid and ownership(i, ctx) == "mine" and not in_scope(i["id"], roots)]
    return ctx


def digest(rows, issues, ctx, name, dispatch):
    """每日清單：有任務填了分類時「順序最前面」置頂；接著是重要且卡住（P0／P1），其後是今天要做（主控欠的 ⚠、今天到期）、在等使用者、明天到期。回傳 Markdown。
    明天會到期的列在明天到期。"""
    now = ctx.now
    rows = sorted(rows, key=lambda r: (0, waiting_priority(ctx.by_id[r[1]], ctx)) if r[0] == "⚠ 等Lead 已觸發" else (1, ()))
    day1 = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    def item(f, iid, title, why):
        far = not ctx.session and ctx.roots and iid in ctx.by_id and not in_scope(iid, ctx.roots) and iid not in ctx.scope_gates
        return "- %s `%s` %s — %s%s" % (f, iid, (title or "")[:50], why, "（範圍外，只提醒）" if far else "")

    def unowned(iid):
        return ownership(ctx.by_id.get(iid) or {"id": iid}, ctx) == "unowned"

    todo = [item(*r) for r in rows if r[0] not in USER_FLAGS and not unowned(r[1])] + dispatch
    try:
        tom = task_order(); ranked = tom.rank(open_tasks(issues), now, tom.load_conf())
        positions = {r['id']: r['rank'] or 10**9 for r in ranked}
        lanes_order = {lane: n for n, lane in enumerate(tom.lanes(tom.load_conf()))}
        user_rows = sorted((r for r in rows if r[0] in USER_FLAGS and not unowned(r[1])),
                           key=lambda r: (lanes_order.get(tom.md(ctx.by_id.get(r[1]) or {}).get('lane'), 999), positions.get(r[1], 10**9)))
        user = [item(*r) for r in user_rows]
    except Exception:
        user = [item(*r) for r in rows if r[0] in USER_FLAGS and not unowned(r[1])]
    later, timed = [], []
    for i in issues:
        if i.get("status") == "closed" or ownership(i, ctx) in ("other", "unowned"):
            continue
        labels = i.get("labels") or []
        for field in ("defer_until", "due_at"):
            t = ts(i.get(field))
            if not t or t <= now or t > day1 + timedelta(days=1):
                continue
            human = field == "defer_until" and "ready-for-human" in labels
            if field == "due_at":
                kind = "里程碑預計" if i.get("issue_type") == "gate" else "期限"
            elif human:
                kind = "再問使用者"
            else:
                kind = "等Lead 時間閘門" if "waiting-lead" in labels else "延後到期重看"
            line = item(t.astimezone(now.tzinfo).strftime("%m/%d %H:%M"), i.get("id"), i.get("title"), kind)
            timed.append((t, later if t > day1 else user if human else todo, line))
    for _, bucket, line in sorted(timed, key=lambda x: x[0]):
        bucket.append(line)
    out = ["# 每日清單 %s" % now.strftime("%Y-%m-%d"), "",
           "產生 %s；範圍：%s。⚠ 的處理照技能 SKILL.md「兜底檢查」。" % (now.strftime("%Y-%m-%d %H:%M %z"), name or "（沒設）")]
    if ctx.session:
        other = sum(i.get("status") != "closed" and ownership(i, ctx) == "other" for i in issues)
        out += ["", "主控：%s；其他主控負責：%d 件" % (ctx.lead_names.get(ctx.session, ctx.session[:8]), other)]
    try:  # 已經有任務填了分類才列；順序由 task-order.py 當場算
        opens = open_tasks(issues)
        if opens:
            tom = task_order()
            conf = tom.load_conf()
            ranked = [r for r in tom.rank(opens, now, conf) if r["seg"] < 5]
            tom.lane_stats(opens, ranked, conf)
            def oline(r):
                far = "（別的主控）" if ownership(ctx.by_id.get(r["id"]) or {"id": r["id"]}, ctx) == "other" else ""
                return "- %d `%s` %s — %s｜嚴 %s 急 %s 複 %s｜%s｜等 %d 天%s" % (
                    r["rank"], r["id"], r["title"][:44], tom.SEG[r["seg"]], r["sev"] or "-", r["urg"] or "-", r["cx"] or "-", r["state"], r["waited"], far)
            top_n = [oline(r) for lane in tom.lanes(conf) for r in [x for x in ranked if x['lane'] == lane][:5]]
            asked = sorted((i for i in opens if "使用者" in str((i.get("metadata") or {}).get("origin") if isinstance(i.get("metadata"), dict) else "")
                            and i.get("status") != "in_progress" and i.get("id") in {r["id"] for r in ranked}),
                           key=lambda i: str(i.get("created_at") or ""))[:5]
            moved = [i for i in opens if tom.moved_by_others(i)]
            out += ['', '## 非使用者搬動', '', '；'.join('%s %s：%s' % (i['id'], tom.md(i).get('order_moved_by', '未記'), tom.md(i).get('order_reason', '未記')) for i in moved) or '無']
            urgent = [i for i in opens if tom.active_now(i, now)]
            def urgent_line(i):
                meta = tom.md(i)
                expiry = tom.now_expiry(i) if str(meta.get('now', '')).startswith(('4:', '4：')) else None
                until = expiry.astimezone(tom.TZ).strftime('%Y-%m-%d %H:%M') if expiry else meta.get('now_until', '未設')
                return '%s %s %s 到期 %s' % (i['id'], meta.get('now_by', '未記'), meta.get('now', ''), until)
            out += ["", "立刻：" + ('；'.join(urgent_line(i) for i in urgent) or '無')]
            out += ["", "## 各線順序", ""] + top_n
            missing_due = [r['id'] for r in ranked if r['seg'] == 1 and ownership(ctx.by_id.get(r['id']) or {'id': r['id']}, ctx) != 'other' and not tom.classified(ctx.by_id.get(r['id']) or {}, conf)]
            out += ['到期保底但沒分類：' + ('、'.join(missing_due) or '無')]
            out += ["", "來由是使用者、還沒開工、等最久的：" + ("、".join("`%s`（%s 開）" % (i["id"], str(i.get("created_at") or "")[:10]) for i in asked) or "沒有") + "。",
                    "還沒分類 %d 件。" % sum(not tom.classified(ctx.by_id.get(r["id"]) or {}, conf) for r in ranked)]
    except Exception as e:
        out += ["", "順序算不出來：%s" % type(e).__name__]
    stuck = []  # (priority, 最後更新, 行)：P0／P1 的沒人負責，或自己的延後／期限已過
    for i in issues:
        rel, prio = ownership(i, ctx), i.get("priority")
        if i.get("status") == "closed" or prio not in (0, 1) or rel not in ("mine", "unowned"):
            continue
        why, du, due = [], ts(i.get("defer_until")), ts(i.get("due_at"))
        if rel == "unowned":
            if du and du > now:
                continue  # 使用者延後過的，時間到才出現
            why.append(unowned_age(i, now))
        else:
            if du and du <= now:
                why.append("延後到 %s 已過" % i["defer_until"])
            elif i.get("status") == "deferred" and not du:
                why.append("延後沒有日期")
            if due and due <= now:
                why.append("期限 %s 已過" % i["due_at"])
        if why:
            stuck.append((prio, str(i.get("updated_at") or i.get("created_at") or ""),
                          item("P%d" % prio, i.get("id"), i.get("title"), "；".join(why))))
    stuck.sort(key=lambda x: x[:2])
    top = [x[2] for x in stuck[:ctx.top_limit]]
    if len(stuck) > ctx.top_limit:
        top.append("- 另有 %d 件，見下面各段" % (len(stuck) - ctx.top_limit))
    out += ["", "## 重要且卡住（%d）" % len(stuck), ""] + (top or ["- （沒有）"])
    for title, lines in (("今天要做", todo), ("在等使用者", user), ("明天到期", later)):
        out += ["", "## %s（%d）" % (title, len(lines)), ""] + (lines or ["- （沒有）"])
    if ctx.session:
        orphan_rows = {}
        for f, iid, title, why in rows:
            if unowned(iid):
                orphan_rows.setdefault(iid, []).append(f + " " + why)
        orphans = []
        for i in issues:
            if i.get("status") == "closed" or ownership(i, ctx) != "unowned":
                continue
            iid, du = i.get("id"), ts(i.get("defer_until"))
            upcoming = [field + " " + i[field] for field in ("defer_until", "due_at")
                        if (t := ts(i.get(field))) and now < t <= day1 + timedelta(days=1)]
            if du and du > now and not upcoming and iid not in orphan_rows:
                continue
            details = orphan_rows.get(iid, ["狀態：" + str(i.get("status"))]) + upcoming
            orphans.append(item("問使用者由誰接手", iid, i.get("title"), unowned_age(i, now) + "；" + "；".join(details)))
        if notify_unowned(ctx):
            out += ["", "## 沒人負責（%d）" % len(orphans), ""] + (orphans or ["- （沒有）"])
        else:
            names = "、".join(ctx.lead_names.get(s, s[:8]) for s in sorted(ctx.unowned_leads))
            out += ["", "## 沒人負責", "", "共 %d 件，由 %s 問使用者由誰接手。" % (len(orphans), names)]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", default=".beads/issues.jsonl")
    ap.add_argument("--agents")
    ap.add_argument("--session", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--now")
    ap.add_argument("--scope-roots", default=None)
    ap.add_argument("--scope-name", default="")
    ap.add_argument("--slots", type=int, default=0)
    ap.add_argument("--runs")
    ap.add_argument("--busy", nargs="*", default=[])
    ap.add_argument("--dispatch-label", default="agent-ready")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--digest", action="store_true")
    ap.add_argument("--digest-dir")
    ap.add_argument("--digest-extra", default="")
    a = ap.parse_args()
    now = ts(a.now) if a.now else datetime.now().astimezone()
    issues, lines, rows = [], [], []
    # 使用獨立鎖，避免兩個檢查同時讀取並覆蓋上一輪狀態。
    state_path = lock = None
    previous = {"seen": [], "human": {}}
    if a.session and not a.digest and not a.all:
        folder = inbox.folder(a.session)
        inbox.runs.mkdir(folder)
        state_path = folder / "beads-waiting.state.json"
        lock = (folder / ".beads-waiting.lock").open("a")
        if os.fstat(lock.fileno()).st_uid == os.getuid():
            os.fchmod(lock.fileno(), 0o664)
        fcntl.flock(lock, fcntl.LOCK_EX)
        if state_path.exists():
            previous = json.loads(state_path.read_text())
    seen = set(previous.get("seen", []))
    old_human = previous.get("human", {})
    human = {}
    suppressed = 0

    def add(line, flag, iid, title, why):
        """一列 ⚠ 同時進平常的輸出（lines）與每日清單（rows）。"""
        nonlocal suppressed
        if iid in ctx.by_id and ownership(ctx.by_id[iid], ctx) == "unowned":
            if not a.digest and not notify_unowned(ctx):
                return
            age = unowned_age(ctx.by_id[iid], now)
            line += "；" + age + "，問使用者由誰接手"
        if state_path and flag in ("⚠ 等使用者", "⚠ 到期再問"):
            key = flag + "|" + str((ctx.by_id.get(iid) or {}).get("defer_until") or "")
            human[iid] = key
            if old_human.get(iid) == key:
                suppressed += 1
                return
        lines.append(line)
        rows.append((flag, iid, title, why))

    bad_lines = []
    for n, line in enumerate(open(a.jsonl, encoding="utf-8"), 1):
        try:
            if line.strip():
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError("不是物件")
                issues.append(obj)
        except ValueError:
            bad_lines.append(n)
    ctx = build_ctx(a, issues, now)
    if ctx.session:
        agent_rows = None
        if a.agents:
            try:
                agent_rows = json.loads(Path(a.agents).read_text())["result"]["agents"]
            except (OSError, ValueError, KeyError, TypeError):
                agent_rows = []
        ctx.lead_names = inbox.lead_names(ctx.leads, agents=agent_rows)
    for n in bad_lines:
        add("⚠ 匯出檔壞行       第 %d 行不是 JSON" % n, "⚠ 匯出檔壞行", "第 %d 行" % n, "", "不是 JSON")
    for err in ctx.lead_errors:
        add("⚠ 主控設定讀取失敗 " + err["session_id"][:8], "⚠ 主控設定讀取失敗", err["session_id"][:8], "", err["error"])
    roots, name = ctx.roots, a.scope_name or " ".join(ctx.roots)
    pane_unavailable = False
    for i in issues:
        relation = ownership(i, ctx)
        if relation == "other":
            continue
        if relation == "unowned" and not a.digest and not notify_unowned(ctx):
            continue
        mine = relation == "mine"
        try:
            if mine and i.get("status") != "closed":
                pane = (i.get("metadata") or {}).get("wait_pane")
                if pane not in (None, "") and ctx.pane_status is None:
                    pane_unavailable = True
                elif pane not in (None, "") and (not re.fullmatch(r"w[0-9A-Za-z]+:p[0-9A-Za-z]+", str(pane)) or pane not in ctx.pane_status):
                    why = "wait_pane=" + str(pane)
                    add("%-16s %-22s %s" % ("⚠ wait_pane 指向已關閉的 pane", i.get("id"), why),
                        "⚠ wait_pane 指向已關閉的 pane", i.get("id"), i.get("title"), why)
            due, deferred = ts(i.get("due_at")), ts(i.get("defer_until"))
            if i.get("status") != "closed" and due and deferred and deferred > due - timedelta(hours=24):
                why = "延後到 %s；最晚完成 %s；延後晚於截止前 24 小時，前置齊了即派工" % (i["defer_until"], i["due_at"])
                add("%-16s %-22s %s  %s" % ("⚠ 截止前延後", i.get("id"), (i.get("title") or "")[:36], why),
                    "⚠ 截止前延後", i.get("id"), i.get("title"), why)
            if mine and i.get("status") != "closed" and i.get("issue_type") in ("task", "bug", "feature", "epic"):
                meta = i.get("metadata") or {}
                missing = []
                if not any(str(label).startswith("proj:") for label in i.get("labels") or []):
                    missing.append("proj:")
                milestone = meta.get("milestone")
                if milestone is None or (isinstance(milestone, str) and not milestone.strip()):
                    missing.append("milestone")
                elif milestone != "常態" and (not isinstance(milestone, str) or not re.fullmatch(r"[^/\s]+/(前|內|後)", milestone)):
                    missing.append("milestone（格式錯誤）")
                if not str(meta.get("origin") or "").strip():
                    missing.append("origin")
                if missing and not a.digest and (not state_path or i.get("id") not in seen):
                    why = "缺：" + "、".join(missing) + "；補現有任務：bd update <id> --add-label proj:… --set-metadata milestone=… --set-metadata origin=…"
                    add("%-16s %-22s %s  %s" % ("⚠ 缺專案欄位", i.get("id"), (i.get("title") or "")[:36], why),
                        "⚠ 缺專案欄位", i.get("id"), i.get("title"), why)
            if i.get("status") == "closed":
                meta = i.get("metadata") or {}
                start = ts(ctx.followup_start)
                closed = ts(i.get("closed_at"))
                ask = {}
                if start and closed and closed >= start and "human" in (i.get("labels") or []):
                    ask = meta.get("ask") or {}
                    if isinstance(ask, str):
                        ask = json.loads(ask)
                if ask.get("kind") == "decision":
                    followup = meta.get("followup")
                    flag = why = None
                    if meta.get("followup_pending"):
                        flag, why = "⚠ 後續留言待補", "用 ask.py followup 補送留言"
                    elif not followup:
                        flag, why = "⚠ 已回卡未寫後續", "用 ask.py followup 補上後續任務或理由"
                    elif isinstance(followup, list):
                        missing = [x for x in followup if x not in ctx.by_id]
                        if missing:
                            flag, why = "⚠ 後續任務不存在", "、".join(map(str, missing))
                    if flag:
                        add("%-16s %-22s %s  %s" % (flag, i.get("id"), (i.get("title") or "")[:36], why), flag, i.get("id"), i.get("title"), why)
                continue
            flag, why = classify(i, ctx)
            if not flag and mine and i.get("issue_type") != "gate":
                flag, why2 = state_flag(i, ctx)
                if flag or not why:
                    why = why2
        except Exception as e:  # 一筆壞資料不能讓整段消失
            flag, why = "⚠ 解析失敗", "%s %s" % (type(e).__name__, e)
        if flag and "waiting-lead" in (i.get("labels") or []):
            why += "；" + waiting_age(i, now)
        line = "%-16s %-22s %s  %s" % (flag or "略過", i.get("id"), (i.get("title") or "")[:36], why)
        if flag:
            add(line, flag, i.get("id"), i.get("title"), why)
        elif a.all and why:
            lines.append(line)
    if pane_unavailable:
        lines.append("Herdr 不可用，略過 wait_pane 檢查")
    dispatch = []
    if ctx.dispatch_roots:
        cand, unconfirmed = [], []
        for i in issues:
            if ownership(i, ctx) != "mine":
                continue
            try:
                if runnable(i, ctx.status_of, ctx.dispatch_roots, ctx.busy, now, a.dispatch_label):
                    (cand if confirmed(i) else unconfirmed).append(i)
            except Exception as e:
                add("⚠ 解析失敗         %s 可派判斷 %s" % (i.get("id"), type(e).__name__),
                    "⚠ 解析失敗", i.get("id"), i.get("title"), "可派判斷 " + type(e).__name__)
        for i in sorted(unconfirmed, key=lambda x: x.get("id")):
            add("⚠ 契約未確認      %-22s %s  有 %s 但沒有自己 id 的 contract_confirmed（可能繼承自上層）"
                % (i.get("id"), (i.get("title") or "")[:36], a.dispatch_label),
                "⚠ 契約未確認", i.get("id"), i.get("title"), "有 %s 但沒有自己 id 的確認紀錄" % a.dispatch_label)
        if cand:
            try:
                tom = task_order()
                ranked = tom.rank(open_tasks(issues), now, tom.load_conf()); conf = tom.load_conf()
                stats = tom.lane_stats(open_tasks(issues), ranked, conf)
                allowed = {i['id']: i for i in cand}
                available_rows = []
                for lane in tom.lanes(conf):
                    available = max(0, min(a.slots, stats[lane]['cap'] - stats[lane]['running']))
                    choices = list(itertools.islice((r for r in ranked if r['lane'] == lane and r['id'] in allowed and r['state'] in ('排隊中', '可派') and tom.classified(allowed[r['id']], conf) and (a.slots > 0 or r['seg'] in (0, 1) or tom.md(allowed[r['id']]).get('start_ok_at')) and tom.start_check(r['id'], open_tasks(issues), now, conf, ranked, stats)[0]), 3))
                    lines.append('  %s 還能開 %d 件：%s' % (lane, available, '、'.join(r['id'] for r in choices) or '無'))
                    dispatch.append('  - %s 還能開 %d 件：%s' % (lane, available, '、'.join(r['id'] for r in choices) or '無'))
                    available_rows.extend(choices)
                if available_rows:
                    lines.append("⚠ 有空位可派      還能再派 %d 個；%s 範圍可派 %d 件（照順序派；不派的要是四種理由之一）" % (a.slots, name, len(available_rows)))
                    dispatch.insert(0, "- ⚠ 有空位可派 還能再派 %d 個：" % a.slots)
                    for r in available_rows:
                        i = allowed[r['id']]
                        lines.append("  可派 P%-2s        %-22s %s" % (i.get('priority', '?'), i['id'], (i.get('title') or '')[:60]))
                else:
                    lines.append('可派               %s 範圍沒有可派任務' % name)
            except Exception as exc:
                lines.append('⚠ 線別順序計算失敗：' + type(exc).__name__)
        elif not cand:
            lines.append("可派               %s 範圍沒有可派任務；範圍外不主動派" % name)
    if not a.digest:
        try:
            tom = task_order(); conf = tom.load_conf(); opens = open_tasks(issues)
            ranked = tom.rank(opens, now, conf); tom.lane_stats(opens, ranked, conf)
            own = lambda r: ownership(ctx.by_id.get(r['id']) or {'id': r['id']}, ctx) == 'mine'
            missing = [r['id'] for r in ranked if own(r) and r['seg'] == 1 and not tom.classified(ctx.by_id.get(r['id']) or {}, conf)]
            no_start = [r['id'] for r in ranked if own(r) and r['state'] == '在跑' and r['seg'] != 5 and not tom.md(ctx.by_id.get(r['id']) or {}).get('start_ok_at')]
            lines.append('到期保底但沒分類：' + ('、'.join(missing) or '無'))
            lines.append('在跑但沒有開工紀錄：' + ('、'.join(no_start) or '無'))
            lines.append('沒有線別或分類：%d 件' % sum(ownership(i, ctx) == 'mine' and not tom.classified(i, conf) for i in opens))
        except Exception as exc:
            lines.append('⚠ 線別檢查失敗：' + type(exc).__name__)
        noreason = 0
        for i in open_tasks(issues):
            try:
                du = ts(i.get("defer_until"))
                if (du and du > now and ownership(i, ctx) == "mine" and not {"waiting-lead", "ready-for-human"} & set(i.get("labels") or [])
                        and not (i.get("metadata") or {}).get("wait_reason")):
                    noreason += 1
            except Exception:
                pass
        if noreason:
            lines.append("延後沒寫理由       %d 件：到期時改成排隊，或補 wait_reason 寫在等什麼" % noreason)
        waiting = [row for row in rows if row[0] == "⚠ 等Lead 已觸發"]
        waiting.sort(key=lambda row: waiting_priority(ctx.by_id[row[1]], ctx))
        ordered = [next(line for line in lines if line.startswith(row[0]) and line[16:].split()[0] == row[1]) for row in waiting]
        lines = ordered + [line for line in lines if line not in ordered]
        if suppressed:
            lines.append("⚠ 等使用者／到期再問 %d 件與上一輪相同；完整清單見 09:00／16:00" % suppressed)
        if state_path and not bad_lines and not ctx.lead_errors:
            seen.update(i.get("id") for i in issues if i.get("id") and ownership(i, ctx) == "mine")
            inbox.runs.atomic(state_path, json.dumps({"seen": sorted(seen), "human": human}, ensure_ascii=False) + "\n")
        if lines:
            print("\n".join(lines))
        return
    text = digest(rows, issues, ctx, name, dispatch)
    if a.digest_extra:
        text += "\n" + a.digest_extra.rstrip() + "\n"
    print(text, end="")
    if a.digest_dir:
        path = Path(a.digest_dir) / now.strftime("digest-%Y%m%d-%H%M.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if path.stat().st_uid == os.getuid():
            path.chmod(0o664)  # 群組共用，不用 600（和 background-task.py 的 write_text 同規則）
        print("（已存 %s）" % path)


if __name__ == "__main__":
    main()
