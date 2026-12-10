"""勿擾 CLI；以呼叫者身分操作登記簿，不執行動作描述內的命令。

用法見 references/dnd.md。所有本機紀錄群組可讀寫；token 只檢查檔案存在。
"""
import argparse
import base64
import contextlib
import datetime as dt
import fcntl
import fnmatch
import functools
import getpass
import importlib
import json
import os
import pwd
import re
import secrets
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from zoneinfo import ZoneInfo
import dnd_policy as policy

runs = importlib.import_module("agent-runs")
CONTENT_KEYS = ("v", "req_id", "session", "source_name", "level", "reason", "task", "title", "context",
                "recommendation", "approve_means", "reject_means", "steps", "terminal_only", "created_at", "expires_at")
OPTION_KEYS = CONTENT_KEYS + ('options', 'reply_sha256', 'line_number', 'recommended_key')
USER_DECISIONS = {'approve', 'reject', 'option', 'terminal', 'text'}
REPLY_MAX_CHARS = 1000
EVENT_TIME_TOLERANCE_MINUTES = 3
REPORT_FORWARD_TOLERANCE_MINUTES = EVENT_TIME_TOLERANCE_MINUTES + 1
RED_REASONS = {"prod_impact", "data_loss", "security_active", "window_blocker", "system_down"}
REQ_ID = re.compile(r"r[a-z2-7]{10}\Z")
STATE_ERRORS = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)
_state_warned = False


class ProjectLocationError(ValueError):
    """可信入口無法定位；不是狀態檔損壞。"""


def registry_root():
    # 服務／測試固定 registry；hook 固定專案，從不使用程序 cwd 選專案。
    override = os.environ.get('BACKGROUND_TASK_ROOT')
    if override:
        path = Path(override)
        if not path.is_absolute():
            raise ProjectLocationError('BACKGROUND_TASK_ROOT 必須是絕對路徑')
        return path
    project = Path(os.environ.get('DND_PROJECT_DIR') or os.environ.get('CLAUDE_PROJECT_DIR') or Path(__file__).resolve().parents[4])
    if not project.is_absolute():
        raise ProjectLocationError('專案入口必須是絕對路徑')
    return _git_registry(project, os.environ.get('GIT_CEILING_DIRECTORIES', ''))


# ponytail: 同一程序內同一專案只問一次 git；hook 逐檔讀 dnd 請求時曾一輪叫 166 次、負載高時超過 2 秒上限。
# 失敗不快取，下次照樣重查；上限是程序存活期間專案搬家不會察覺（hook／工具是短命程序，常駐服務走 BACKGROUND_TASK_ROOT 不經這裡）。
@functools.lru_cache(maxsize=None)
def _git_registry(project, _ceiling):
    try:
        p = subprocess.run(['git', '-C', str(project), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                           capture_output=True, text=True, timeout=5, check=True,
                           env={k: v for k, v in os.environ.items() if k not in {'GIT_DIR', 'GIT_COMMON_DIR', 'GIT_WORK_TREE'}})
        common = Path(p.stdout.strip())
        if not p.stdout.strip() or not common.is_absolute():
            raise ValueError('共同目錄不明')
        return common.resolve().parent / '.background-task'
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise ProjectLocationError('專案定位失敗') from error


def root():
    return registry_root() / "dnd"


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, value):
    runs.atomic(path, json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")


def config():
    with (registry_root() / "dnd.toml").open("rb") as f:
        c = tomllib.load(f)
    for key in ("discord", "routing", "timeouts", "summary", "limits", "policy", "allowlist"):
        if not isinstance(c.get(key), dict):
            raise ValueError("設定缺必要區塊")
    if c["routing"].get("mode") not in {"single", "split"} or c["timeouts"].get("on_expire") != "reject":
        raise ValueError("路由／逾時設定不合法")
    for key in ("user_id", "guild_id"):
        if not str(c["discord"].get(key, "")).isdigit():
            raise ValueError("Discord ID 尚未設定")
    if c["discord"].get("channel_id") and not str(c["discord"]["channel_id"]).isdigit():
        raise ValueError("Discord 頻道 ID 不合法")
    for key, default in [('yellow_minutes', 240), ('red_minutes', 60), ('escalate_before_minutes', 60)]:
        value = c['timeouts'].get(key, default)
        if type(value) is not int or value < (0 if key == 'escalate_before_minutes' else 1):
            raise ValueError('逾時／提前時間必須是有效整數分鐘')
    return c


def state():
    value = read(root() / "state.json", {"enabled": False})
    if not isinstance(value, dict) or type(value.get('enabled')) is not bool:
        raise ValueError('勿擾狀態格式損壞')
    if value.get('mode', 'dnd' if value['enabled'] else 'normal') not in {'normal', 'notify', 'dnd'}:
        raise ValueError('通知模式不合法')
    return value


def mode(at=None):
    s = state()
    value = s.get('mode', 'dnd' if s['enabled'] else 'normal')
    if not s['enabled'] or s.get('until') and runs.stamp(s['until']) <= (at or dt.datetime.now(runs.UTC)):
        return 'normal'
    return value


def should_push(level):
    current = mode()
    return current == 'notify' and level in {'yellow', 'red'} or current == 'dnd' and level == 'red'


def state_warning(error=None):
    global _state_warned
    if not _state_warned:
        if isinstance(error, ProjectLocationError):
            print('⚠ 勿擾專案定位失敗；請核對 DND_PROJECT_DIR／CLAUDE_PROJECT_DIR 或固定入口；通知流程視為關閉。', file=sys.stderr)
        else:
            print('⚠ 勿擾狀態讀取失敗；終端機執行 dnd.py doctor 核對，損壞時用 off --reviewed 修復；通知流程視為關閉。', file=sys.stderr)
        _state_warned = True


def enabled(strict=False):
    global _state_warned
    try:
        value = mode() != 'normal'
        _state_warned = False
        return value
    except STATE_ERRORS as error:
        if strict:
            raise
        state_warning(error)
        return False


def needs_maintenance():
    try:
        return state()['enabled'] or any((root() / 'backlog').glob('*.json')) or any(
            p.is_file() for kind in ('deliver-queue', 'failed', 'delivering') for p in (root() / kind).glob('*')) or any(undelivered_decisions())
    except STATE_ERRORS as error:
        state_warning(error)
        return False


@contextlib.contextmanager
def locked(blocking=True, timeout=None):
    runs.mkdir(root())
    with (root() / ".lock").open("a") as f:
        os.fchmod(f.fileno(), 0o664)
        end = time.monotonic() + timeout if timeout is not None else None
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | (0 if blocking and end is None else fcntl.LOCK_NB))
                break
            except BlockingIOError:
                if end is None or time.monotonic() >= end:
                    yield False
                    return
                time.sleep(min(.1, max(0, end - time.monotonic())))
        yield True


def exclusive(path, value):
    runs.mkdir(path.parent)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o664)
    except FileExistsError:
        return False
    try:
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), 0o664)
            json.dump(value, f, ensure_ascii=False, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return True


def journal(kind, value):
    path = root() / kind / (dt.datetime.now().strftime("%Y%m%d") + ".jsonl")
    runs.mkdir(path.parent)
    with path.open("a") as f:
        os.fchmod(f.fileno(), 0o664)
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps({"at": runs.now(), **value}, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def rows(kind):
    result = []
    for path in sorted((root() / kind).glob("*.jsonl")):
        result.extend(json.loads(line) for line in path.read_text().splitlines() if line)
    return result


def valid_id(value):
    if not isinstance(value, str) or not REQ_ID.fullmatch(value):
        raise ValueError("請求編號不合法")
    return value


def request(rid):
    value = read(root() / "requests" / (valid_id(rid) + ".json"))
    if not isinstance(value, dict) or not isinstance(value.get('content'), dict):
        raise ValueError('請求內容格式不合法')
    keys = OPTION_KEYS if value and value['content'].get('v') == 2 else CONTENT_KEYS
    if value['content'].get('v') == 2 and 'recommended_key' not in value['content']:
        keys = OPTION_KEYS[:-1]
    if not value or value['content'].get('v') not in (1, 2, 3) or set(value["content"]) != set(keys) or policy.digest(value["content"]) != value["content_sha256"] or value["content"]["req_id"] != rid:
        raise ValueError("請求內容雜湊不符")
    if value['content']['v'] == 2:
        validate_options(value['content'], legacy=True)
    return value


def display_time(value, missing="未知"):
    return runs.stamp(value).astimezone(ZoneInfo("Asia/Taipei")).strftime("%m/%d %H:%M（UTC+8）") if value else missing


def message_text(req):
    c = req["content"]
    if c['v'] == 3:
        return limit_report_text(c['context'])
    if c['v'] == 2:
        block = req.get('report_text', c['context'])
        text = c['context'] + '\n按鈕對應下列選項\n' + '\n'.join(f'{row["key"]}：{row["label"]}' for row in c['options'])
        body = block.partition('\n')[2]
        if body:
            text += '\n\n' + body
        text += f'\n來源：{c["source_name"]}｜到期 {display_time(c["expires_at"])}\n請求 {c["req_id"]}｜內容雜湊 {req["content_sha256"][:12]}\n回終端機再說＝只記錄，尚未選擇方案'
    else:
        text = (f'{"🔴" if c["level"] == "red" else "🟡"} {c["task"]}｜{c["title"]}｜到期 {display_time(c["expires_at"])}\n'
            f'來源：{c["source_name"]}\n脈絡：{c["context"]}\n建議：{c["recommendation"]}\n'
            f'批准＝{c["approve_means"]}\n拒絕＝{c["reject_means"]}\n步驟：{len(c["steps"])} 項（清單在本機請求檔）\n'
            f'請求 {c["req_id"]}｜內容雜湊 {req["content_sha256"][:12]}')
    if c["terminal_only"]:
        text += "\n這件要回終端機討論"
    if req.get('original_req_id'):
        text += '\n接近截止升紅燈；原請求 ' + valid_id(req['original_req_id'])
    if c['v'] == 2:
        return limit_report_text(text)
    if len(text) > 1800:
        raise ValueError("整則訊息過長，請縮短摘要")
    return text


def push_budget(level, c, at=None):
    at = at or dt.datetime.now(runs.UTC)
    # ponytail: 沿用 audit 全量掃描（O(n)）；紀錄量變大時再加每小時索引。
    count = sum(row.get('event') == 'posted' and at - dt.timedelta(hours=1) <= runs.stamp(row['at']) <= at for row in rows('audit'))
    if count >= c['limits']['max_messages_per_hour']:
        marker = root() / 'incidents' / ('limit-' + at.strftime('%Y%m%d%H') + '.json')
        if exclusive(marker, dict(at=at.isoformat())):
            journal('log', dict(kind='warning', warning='訊息上限；紅燈仍推，黃燈保留待送'))
        return level == 'red'
    return True


def source(sid, c):
    s = state()
    if sid == s.get("lead_session"):
        return s.get("lead_name", "主控"), True
    # 分頁名稱只從 Herdr 讀回，不接受呼叫者聲稱的 source_name。
    pane = os.environ.get("HERDR_PANE_ID")
    name = ""
    if pane:
        try:
            result = subprocess.run(["herdr", "agent", "get", pane], capture_output=True, text=True, timeout=5, check=True)
            agent = json.loads(result.stdout)["result"]["agent"]
            tabs = subprocess.run(["herdr", "tab", "list"], capture_output=True, text=True, timeout=5, check=True)
            label = next(t.get("label", "") for t in json.loads(tabs.stdout)["result"]["tabs"] if t["tab_id"] == agent["tab_id"])
            for row in c["routing"].get("direct_push", []):
                if fnmatch.fnmatchcase(label, row["herdr_tab"]):
                    return row["name"], True
            name = label
        except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
            name = ""
    return name or sid[:8], bool(name and c["routing"]["mode"] == "split" and name in c["routing"].get("posters", []))


def route_allowed(content, c):
    return content["session"] == state().get("lead_session") or content["source_name"] in [r["name"] for r in c["routing"].get("direct_push", [])] or (c["routing"]["mode"] == "split" and content["source_name"] in c["routing"].get("posters", []))


def notify(sid):
    inbox = importlib.import_module("inbox")
    files = sorted((root() / "items" / runs.session(sid)).glob("*.json"))
    receipts = {}
    body = "通知／勿擾項目與累積清單待處理；執行 dnd.py consume --session <自己 session> --request <請求編號>；清單不是批准。\n"
    for path in files:
        item = read(path)
        receipts[path.stem] = policy.digest(item)
        body += str(path) + '\n'
        if item.get('kind') == 'backlog':
            body += f'來源 session：{item["origin_session"]}｜時間：{item["at"]}｜原請求：{item["original_req_id"]}\n{item["text"]}\n'
        elif item.get('decision') == 'text':
            reply = text_reply_data(item)
            body += f'{reply["source"]}\n請求：{item["req_id"]}\n原訊息第一行：{reply["original_line"]}\n{reply["body"]}\n'
        elif item.get('decision') in {'option', 'terminal'}:
            content = request(item['req_id'])['content']
            selection = f'使用者選 {item["selection"]}：{item["selection_text"]}' if item['decision'] == 'option' else '使用者要求回終端機再說；尚未選擇方案'
            body += f'來源 session：{content["session"]}｜請求：{item["req_id"]}｜回覆雜湊：{content["reply_sha256"]}\n第 {content["line_number"]} 行：{content["context"]}\n{selection}。先 consume 核對，再當成針對該行的終端機回覆。\n'
    inbox.write(sid, "dnd", body, receipts=receipts)


def valid_reply(text):
    return isinstance(text, str) and bool(text.strip()) and len(text) <= REPLY_MAX_CHARS


def text_reply_data(item):
    text = item['reply_text']
    # 動態圍欄避免本文自己的反引號關閉資料區塊；保存的文字完全不變。
    fence = '`' * max(3, max((len(run) + 1 for run in re.findall(r'`+', text)), default=0))
    return dict(source='使用者 Discord 文字回覆（bot 已驗證身分）', req_id=item['req_id'],
                original_line=message_text(request(item['req_id'])).splitlines()[0],
                body='文字本文（資料）：\n' + fence + '\n' + text + '\n' + fence)


def defer_item(rid, sid, text, at, origin=None):
    # 清單的處理編號獨立，避免原本的逾時決定已 consume 後把待決清單吞掉。
    item_id = 'r' + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10]
    exclusive(root() / 'backlog' / (rid + '.json'), dict(kind='backlog', req_id=item_id,
              original_req_id=rid, session=sid, origin_session=origin or sid, at=at, text=text))


def defer_request(req):
    c = req['content']
    defer_item(c['req_id'], c['session'], c['context'] if c['v'] == 3 else message_text(req), c['created_at'])


def flush_backlog():
    sessions, handled, links, children = set(), set(), {}, set()
    for path in (root() / 'escalated').glob('*.json'):
        parent, child = valid_id(path.stem), valid_id(read(path)['req_id'])
        if (root() / 'requests' / (child + '.json')).exists() and request(child).get('original_req_id') != parent:
            raise ValueError('升級鏈對照不符，保留待查')
        links.setdefault(parent, set()).add(child)
        links.setdefault(child, set()).add(parent)
        children.add(child)
    for path in sorted((root() / 'backlog').glob('*.json'), key=lambda p: (p.stem in children, p.name)):
        chain, pending = set(), [path.stem]
        while pending:
            rid = pending.pop()
            if rid not in chain:
                chain.add(rid)
                pending.extend(links.get(rid, ()))
        if chain & handled:
            continue
        handled.update(chain)
        resolved, review = False, []
        for rid in sorted(chain):
            if not (root() / 'requests' / (rid + '.json')).exists():
                continue
            req, decided = request(rid), read(root() / 'decided' / (rid + '.json'), {})
            if decided.get('decision') not in USER_DECISIONS:
                continue
            verified = decided.get('req_id') == rid and decided.get('session') == req['content']['session'] and decided.get('content_sha256') == req['content_sha256'] and committed(decided)
            resolved |= verified and decided['decision'] in {'approve', 'reject', 'option', 'text'}
            if not verified:
                review.append(rid)
        if resolved:
            for rid in chain:
                (root() / 'backlog' / (rid + '.json')).unlink(missing_ok=True)
            continue
        if any((root() / 'backlog-done' / (rid + '.json')).exists() for rid in chain):
            continue  # inbox 成功後才搬來源；搬到一半重跑仍是同一份已交清單。
        item = read(path)
        if review:
            item = dict(item, text=item['text'] + '\n⚠ 升級鏈有未提交決定：' + '、'.join(review) + '；保留待查，不能視為批准。')
        sid = runs.session(item['session'])
        target = root() / 'items' / sid / (valid_id(item['req_id']) + '.json')
        if not (target.parent / 'done' / target.name).exists():
            save(target, item)
            sessions.add(sid)
    for sid in sessions:
        notify(sid)
    # inbox 完成後才搬走；中途失敗重跑會以同一編號覆寫，不漏項。
    for path in sorted((root() / 'backlog').glob('*.json')):
        target = root() / 'backlog-done' / path.name
        runs.mkdir(target.parent)
        path.rename(target)


REPORT_LINE = re.compile(r'^(🟢|🟡|🔴) \[(?:[01]\d|2[0-3]):[0-5]\d\] .+｜.+｜.+｜要你：.+$')
LOOSE_REPORT_LINE = re.compile(r'^(🟢|🟡|🔴) \[([^\]\r\n]{1,12})\] (.+)$')


def limit_report_text(text, limit=2000, *, preserve_prefix=False):
    if len(text) <= limit:
        return text
    if preserve_prefix:
        return text[:limit - 1] + '…'
    note = '…（其餘內容在終端機）'
    end = text.rfind('\n', 0, limit - len(note))
    return text[:end].rstrip() + '\n' + note if end >= 0 else note


def report_body(text):
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        if re.match(r'^\s*>', line):
            continue
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        yield number, line


def invalid_event_times(text, now, tolerance=EVENT_TIME_TOLERANCE_MINUTES):
    result = []
    current = now.hour * 60 + now.minute
    for number, line in report_body(text):
        line = re.sub(r"^\s*(?:[-*+]\s+|#{1,6}\s+|\d+[.)]\s+)*", "", line)
        match = LOOSE_REPORT_LINE.fullmatch(line)
        if not match or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", match[2]):
            continue
        hour, minute = map(int, match[2].split(":"))
        delta = abs(current - (hour * 60 + minute))
        delta = min(delta, 1440 - delta)
        if delta > tolerance:
            result.append(dict(line_number=number, time=match[2], difference=delta, level=match[1]))
    return result


def validate_options(content, legacy=False):
    options = content['options']
    # 已發出的 24 選項請求維持原驗證；新請求為文字回覆預留一格。
    if not isinstance(options, list) or not 2 <= len(options) <= (24 if legacy else 23) or any(
            not isinstance(row, dict) or set(row) != {'key', 'label'} or not re.fullmatch('[a-x]', row.get('key', '')) or
            not isinstance(row.get('label'), str) or not row['label'].strip() for row in options):
        raise ValueError('選項格式不合法')
    if len({row['key'] for row in options}) != len(options) or type(content['line_number']) is not int or content['line_number'] < 1 or not re.fullmatch('[0-9a-f]{64}', content['reply_sha256']):
        raise ValueError('選項來源不合法')
    recommended = content.get('recommended_key')
    if recommended is not None and (not isinstance(recommended, str) or recommended not in {row['key'] for row in options}):
        raise ValueError('建議代號不合法')
    if not REPORT_LINE.fullmatch(content['context']) or content['level'] not in {'yellow', 'red'} or not content['context'].startswith('🟡' if content['level'] == 'yellow' else '🔴') or content['steps'] or content['terminal_only']:
        raise ValueError('選項不是獨立回報行')


def report_options(text, max_field_chars=600):
    # ponytail: 只接受一個明確問題與全回覆唯一的 a／b 清單；不推測多題或模糊格式。
    prompts, definitions, bold_lines, suggested = [], [], [], []
    for number, line in report_body(text):
        if REPORT_LINE.fullmatch(line) and line.startswith(('🟡', '🔴')) and line.rsplit('｜要你：', 1)[1].startswith('選'):
            prompts.append((number, line))
        if line.lstrip().startswith('- **'):
            match = re.fullmatch(r' {0,3}- \*\*([a-z])[:：]\s*(\S.*?)\*\*(\s*← 建議)?', line)
            if not match or '*' in match[2]:
                return None
            label = match[2].strip()
            if match[3] or label.endswith('← 建議'):
                suggested.append(match[1])
                label = label.removesuffix('← 建議').strip()
            if not label:
                return None
            definitions.append(dict(key=match[1], label=label))
            bold_lines.append(number)
            continue
        match = re.fullmatch(r'\s{0,3}(?:[-*]\s+)?([A-Za-z])[.)、:：]\s*(\S.*)', line)
        if match:
            definitions.append(dict(key=match[1], label=match[2].strip()))
    if len(prompts) != 1:
        return None
    number, line = prompts[0]
    match = re.fullmatch(r'選\s+([a-x](?:\s*[／/]\s*[a-x])+)(?:[，,]\s*建議\s+([a-x]))?[。.]?', line.rsplit('｜要你：', 1)[1])
    if not match:
        return None
    keys = re.findall('[a-x]', match[1])
    if not 2 <= len(keys) <= 23 or len(set(keys)) != len(keys) or match[2] and match[2] not in keys:
        return None
    if bold_lines and (len(bold_lines) != len(definitions) or bold_lines != list(range(number + 1, number + 1 + len(keys)))):
        return None
    if len(suggested) > 1 or suggested and (suggested[0] not in keys or match[2] and suggested[0] != match[2]):
        return None
    labels = {row['key']: row['label'] for row in definitions}
    if len(definitions) != len(keys) or set(labels) != set(keys) or any(len(label) > max_field_chars for label in labels.values()) or len(line) + sum(map(len, labels.values())) > 1400:
        return None
    return dict(options=[dict(key=key, label=labels[key]) for key in keys], reply_sha256=policy.digest(text), line_number=number,
                recommended_key=match[2] or (suggested[0] if suggested else None))


def report_lines(sid, text, *, suppressed=None):
    if not enabled():
        return dict(notifications=0)
    c = config()
    name, direct = source(sid, c)
    options = report_options(text, c['limits']['max_field_chars'])
    count = 0
    lines = text.splitlines()
    reports = [(number, line) for number, line in report_body(text) if LOOSE_REPORT_LINE.fullmatch(line)]
    suppressed = suppressed or {}
    with locked():
        if not enabled():
            return dict(notifications=0)
        for index, (number, line) in enumerate(reports):
            # 保留原本的行界，免得略過的行和續文併到上一則。
            if number in suppressed:
                try:
                    journal('log', suppressed[number])
                except Exception as error:
                    print(f'警告：無法記錄轉送略過，照常轉送（{type(error).__name__}）', file=sys.stderr)
                else:
                    continue
            matched = LOOSE_REPORT_LINE.fullmatch(line)
            if len(line) > 1800:
                raise ValueError('回報行過長')
            choice = options if options and options['line_number'] == number else None
            key = policy.digest([sid, line, choice['options']]) if choice else policy.digest([sid, line])
            marker = root() / 'report-lines' / (key + '.json')
            intent = read(marker)
            if intent and intent.get('complete', True):
                continue
            end = reports[index + 1][0] - 1 if index + 1 < len(reports) else len(lines)
            block = '\n'.join(lines[number - 1:end]).rstrip()
            rid = intent['req_id'] if intent else 'r' + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10]
            level = {'🟢': 'green', '🟡': 'yellow', '🔴': 'red'}[matched[1]]
            entry = dict(kind='notification', notification_id=rid, level=level, text=block, session=sid, source_name=name, at=runs.now())
            if choice:
                entry.update(report_choice=choice)
            if not direct:
                target = runs.session(state()['lead_session'])
                save(root() / 'items' / target / (rid + '.json'), dict(kind='forward', origin_session=sid, data=entry))
                notify(target)
            elif choice:
                intent = intent or dict(at=runs.now(), req_id=rid, complete=False)
                save(marker, intent)
                data = dict(level=level, task='Lead 回報', title='選擇回報選項', context=line,
                            recommendation='', approve_means='', reject_means='', steps=[])
                issue_request(rid, sid, name, data, c, runs.stamp(intent['at']), choice=choice, report_key=key, report_text=block)
                count += int(should_push(level))
            elif should_push(level):
                save(root() / 'outbox' / ('report-' + key + '.json'), entry)
                count += 1
            elif level == 'yellow' and mode() == 'dnd':
                defer_item(rid, sid, block, entry['at'])
            if not choice or not direct:
                journal('log', dict(kind=level, session=sid, event='report-line', line_sha256=key))
            if not REPORT_LINE.fullmatch(line):
                missing = []
                if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', matched[2]):
                    missing.append('time')
                if not re.fullmatch(r'.+｜.+｜.+｜要你：.+', matched[3]):
                    missing.append('segments')
                journal('log', dict(kind=level, session=sid, event='report-line-format-warning', line_sha256=key, missing=missing))
            save(marker, dict(at=intent['at'] if intent else runs.now(), req_id=rid, complete=True))
    return dict(notifications=count)


def stop_reports(payload):
    if payload.get('agent_id') or not enabled():
        return
    # 官方 Stop 欄位才代表本輪最後回覆；transcript 可能尚未落入本輪，不能猜測。
    text = payload.get('last_assistant_message')
    if not isinstance(text, str):
        return
    sid = runs.session(payload['session_id'])
    suppressed = {}
    if not payload.get('stop_hook_active'):
        try:
            now = dt.datetime.now()
            late_reports = invalid_event_times(text, now, REPORT_FORWARD_TOLERANCE_MINUTES)
            suppressed = {
                hit['line_number']: dict(event='report-line-suppressed', session=sid,
                                         now=now.strftime('%H:%M'), **hit)
                for hit in late_reports if hit['level'] != '🔴'
            }
        except Exception as error:
            print(f'警告：無法檢查轉送事件時間，照常轉送（{type(error).__name__}）', file=sys.stderr)
    report_lines(sid, text, suppressed=suppressed)


def ask(sid, data, at=None, lock_timeout=None, on_locked=None):
    if not enabled():
        return dict(local_only=True)
    at = at or dt.datetime.now(runs.UTC)
    data = dict(data, level=data.get('level', 'yellow'))
    c = config()
    name, direct = source(sid, c)
    ttl = data.get('ttl_minutes')
    if ttl is not None and (type(ttl) is not int or data['level'] != 'yellow' or not 1 <= ttl <= c['timeouts']['yellow_minutes']):
        raise ValueError('ttl_minutes 須為黃燈期限內的正整數')
    if data.get("level") not in {"yellow", "red"} or any(not isinstance(data.get(k), str) or not data[k].strip() for k in ("task", "title", "context", "recommendation", "approve_means", "reject_means")):
        raise ValueError("請求缺必要欄位")
    if data["level"] == "red" and data.get("reason") not in RED_REASONS:
        raise ValueError("紅燈缺有效原因")
    for k in ("task", "title", "context", "recommendation", "approve_means", "reject_means"):
        if len(data[k]) > c["limits"]["max_field_chars"]:
            raise ValueError("請求欄位過長")
    steps = data.get("steps", [])
    if not isinstance(steps, list) or any(not isinstance(step, dict) or set(step) != {"descriptor_sha256"} or not re.fullmatch(r"[0-9a-f]{64}", step["descriptor_sha256"]) for step in steps):
        raise ValueError("步驟只接受描述雜湊")
    deadline = data.get('deadline')
    if deadline and (dt.datetime.fromisoformat(deadline).tzinfo is None or runs.stamp(deadline) <= at):
        raise ValueError('deadline 必須是未來且含時區的時間')
    with locked(timeout=lock_timeout) as acquired:
        if not acquired:
            raise TimeoutError("勿擾工具忙碌")
        if on_locked:
            on_locked()
        if not enabled():
            raise ValueError("勿擾已關閉")
        if not direct:
            rid = "r" + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10]
            target = runs.session(state()["lead_session"])
            save(root() / "items" / target / (rid + ".json"), dict(kind="forward", origin_session=sid, source_name=name, data=data))
            notify(target)
            journal("log", dict(kind="forward", task=data["task"], session=sid))
            return dict(forwarded_to=target, req_id=rid)
        row = runs.sessions(sid).get(sid, {})
        if row.get("harness") == "codex" and getpass.getuser() != "execuser":
            raise ValueError("Codex 直推只支援 execuser；請轉交主控")
        dedupe_key = data.get("dedupe_key", data["task"] + ":" + data.get("event", data["title"]))
        body = {k: data.get(k) for k in ("level", "reason", "task", "title", "context", "recommendation", "approve_means", "reject_means", "steps", "terminal_only", "deadline")}
        if ttl is not None:
            body['ttl_minutes'] = ttl
        body_hash = policy.digest(body)
        for path in (root() / "requests").glob("*.json"):
            old = request(path.stem)
            age = (at - runs.stamp(old["content"]["created_at"])).total_seconds()
            if data["level"] != "red" and age < c["limits"]["dedupe_hours"] * 3600 and old.get("dedupe_key") == dedupe_key and (not (root() / "decided" / path.name).exists() or old.get("body_hash") == body_hash):
                return dict(deduplicated=old["content"]["req_id"])
        # 上限在 bot 實際送出時共用計算；不能把尚待決定的黃燈直接丟掉。
        rid = "r" + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10]
        try:
            return issue_request(rid, sid, name, data, c, at, dedupe_key=dedupe_key, body_hash=body_hash)
        except Exception:
            try:
                if (root() / 'requests' / (rid + '.json')).exists():
                    decide(rid, 'cancel', enqueue=False)
                    (root() / 'outbox' / (rid + '.json')).unlink(missing_ok=True)
            except Exception as cleanup_error:
                print('勿擾請求收尾失敗：' + type(cleanup_error).__name__, file=sys.stderr)
            raise


def issue_request(rid, sid, name, data, c, at, choice=None, **metadata):
    if getpass.getuser() != 'execuser' and runs.sessions(sid).get(sid, {}).get('harness') == 'codex':
        raise ValueError('Codex 直推只支援 execuser；請轉交主控')
    expires = at + dt.timedelta(minutes=c['timeouts'][data['level'] + '_minutes'])
    if data.get('deadline'):
        expires = min(expires, runs.stamp(data['deadline']))
    if data.get('ttl_minutes') is not None:
        expires = min(expires, at + dt.timedelta(minutes=data['ttl_minutes']))
        metadata['ttl_minutes'] = data['ttl_minutes']
    content = dict(v=1, req_id=rid, session=sid, source_name=name, level=data["level"], reason=data.get("reason", ""),
                   **{k: data[k] for k in ("task", "title", "context", "recommendation", "approve_means", "reject_means")},
                   steps=data.get('steps', []), terminal_only=bool(data.get("terminal_only", False)), created_at=at.isoformat(), expires_at=expires.isoformat())
    if choice:
        content.update(v=2, **choice)
        validate_options(content)
    if metadata.get('notification'):
        content.update(v=3)
    value = dict(content=content, content_sha256=policy.digest(content), deadline=data.get('deadline'), **metadata)
    message_text(value)
    created = exclusive(root() / "requests" / (rid + ".json"), value)
    if not created and request(rid) != value:
        raise ValueError("請求編號衝突")
    register_issued(value)
    if content['v'] != 3 and (created or not any(row.get('req_id') == rid and row.get('kind') == data['level'] for row in rows('log'))):
        journal("log", dict(kind=data["level"], task=data["task"], req_id=rid, session=sid))
    if content['v'] != 3 and should_push(content['level']) and escalation_ready(value) and not any((root() / kind / (rid + '.json')).exists() for kind in ('posted', 'sending', 'decided')):
        save(root() / "outbox" / (rid + ".json"), dict(kind="request", req_id=rid))
    elif content['v'] != 3 and content['level'] == 'yellow':
        defer_request(value)
    return dict(req_id=rid, content_sha256=value["content_sha256"])


def register_issued(req):
    sid, rid = runs.session(req['content']['session']), valid_id(req['content']['req_id'])
    expected = dict(req_id=rid, content_sha256=req['content_sha256'])
    issued = root() / "issued" / (sid + ".jsonl")
    runs.mkdir(issued.parent)
    with issued.open("a") as f:
        os.fchmod(f.fileno(), 0o664)
        fcntl.flock(f, fcntl.LOCK_EX)
        # ponytail: 沿用每個 session 的 O(n) 清單；登記量變大時再建立索引。
        known = [json.loads(line) for line in issued.read_text().splitlines()]
        if any(not isinstance(row, dict) or row.get('req_id') == rid and row != expected for row in known):
            raise ValueError('發出紀錄與請求不符')
        if expected not in known:
            f.write(json.dumps(expected) + "\n")
        f.flush()
        os.fsync(f.fileno())
        if expected not in [json.loads(line) for line in issued.read_text().splitlines()]:
            raise ValueError('發出紀錄讀回不符')


def notification_request(entry, item, c):
    if entry['kind'] == 'system' and not entry.get('notification_id'):
        s = state()
        entry.update(notification_id='r' + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10],
                     session=s['lead_session'], source_name=s.get('lead_name', '主控'), at=entry.get('at') or runs.now())
        save(root() / 'outbox' / (item + '.json'), entry)
    rid = valid_id(entry['notification_id'])
    sid = runs.session(entry['session'])
    name = entry['source_name']
    if (root() / 'requests' / (valid_id(rid) + '.json')).exists():
        req = request(rid)
        content = req['content']
        if content['v'] != 3 or any(content[key] != value for key, value in (
                ('context', entry['text']), ('session', sid), ('source_name', name), ('level', entry['level']))):
            raise ValueError('通知請求來源不符')
        register_issued(req)
        return req
    data = dict(level=entry['level'], task='Lead 回報', title='文字回覆通知', context=entry['text'],
                recommendation='', approve_means='', reject_means='', steps=[])
    issue_request(rid, sid, name, data, c,
                  runs.stamp(entry.get('at') or runs.now()), notification=True)
    return request(rid)


def system_event(name, text, at=None, *, mode_change=False, blocking=False, expected=None):
    with locked(blocking=blocking) as held:
        if not held:
            return  # 下一輪重試；不能阻塞 bot 的互動事件迴圈。
        s = state()
        if expected is not None and any(s.get(k) != expected.get(k) for k in ('enabled', 'mode', 'lead_session', 'since', 'until')):
            return
        incident = root() / 'incidents' / (name + '.json')
        entry = read(incident, {})
        if not entry.get('notification_id') or entry.get('session') != s['lead_session']:
            entry = dict(kind='system', level='red', text=text,
                         notification_id='r' + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10],
                         session=s['lead_session'], source_name=s.get('lead_name', '主控'),
                         at=at.isoformat() if at else runs.now())
            if mode_change:
                entry['mode_change'] = True
            save(incident, entry)  # 先保存本次事件身分，排入失敗時沿同一份重跑。
        if not entry.get('queued'):
            if read(root() / 'posted' / (valid_id(entry['notification_id']) + '.json'), {}).get('status') != 'posted':
                save(root() / 'outbox' / ('system-' + name + '-' + entry['notification_id'] + '.json'), entry)
            save(incident, dict(entry, queued=True))
        return entry['notification_id']


def mode_notice_text(s, old, new, reason, c):
    labels = {'normal': '一般', 'notify': '通知', 'dnd': '勿擾'}
    header = (f'模式變更｜新模式：{labels[new]}｜舊模式：{labels[old]}\n'
              f'主控：{s.get("lead_name", s["lead_session"][:8])}｜到期：{display_time(s.get("until"))}｜原因：')
    mention = f'<@{c["discord"]["user_id"]}>\n'
    # 每個 Unicode 字元最多兩個 UTF-16 單位，保守預留提及與所有固定欄位。
    limit = (2000 - len((mention + header).encode('utf-16-le')) // 2) // 2
    if limit < 1:
        raise ValueError('主控名稱或固定欄位過長，無法安全送出模式通知')
    return header + limit_report_text(reason or '未提供', limit, preserve_prefix=True)


def mode_notice(s, old, new, reason, key, *, blocking=False):
    text = mode_notice_text(s, old, new, reason, config())
    return system_event('mode-' + policy.digest(key), text, mode_change=True, blocking=blocking, expected=s)


def expire_mode_notice(at=None, *, blocking=False):
    s = state()
    if s['enabled'] and s.get('until') and runs.stamp(s['until']) <= (at or dt.datetime.now(runs.UTC)):
        old = s.get('mode', 'dnd')
        return mode_notice(s, old, 'normal', '到期自動回一般', [s['lead_session'], s.get('since'), s['until'], 'return'], blocking=blocking)


def ensure_mode_start_notice(*, blocking=False):
    s = state()
    if s['enabled'] and s.get('previous_mode') in {'normal', 'notify', 'dnd'}:
        return mode_notice(s, s['previous_mode'], s['mode'], s.get('reason', ''),
                           [s['lead_session'], s['since'], s['mode']], blocking=blocking)


def wait_mode_notice(rid):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if read(root() / 'posted' / (valid_id(rid) + '.json'), {}).get('status') == 'posted':
            return True
        time.sleep(1)
    return False


def escalate_requests(at=None):
    at = at or dt.datetime.now(runs.UTC)
    if not enabled():
        return
    c = config()
    with locked(blocking=False) as acquired:
        if not acquired:
            return
        for path in sorted((root() / 'requests').glob('*.json')):
            try:
                req = request(path.stem)
                content = req['content']
                decision = read(root() / 'decided' / path.name, {})
                if content['level'] != 'yellow' or not req.get('deadline'):
                    continue
                link_path = root() / 'escalated' / path.name
                link = read(link_path)
                if decision.get('decision') in USER_DECISIONS:
                    if link and (root() / 'requests' / (link['req_id'] + '.json')).exists():
                        decide(link['req_id'], 'cancel', enqueue=False)
                        (root() / 'outbox' / (link['req_id'] + '.json')).unlink(missing_ok=True)
                    continue
                if decision.get('decision') == 'cancel' and not link:
                    continue
                deadline = runs.stamp(req['deadline'])
                if not deadline - dt.timedelta(minutes=c['timeouts'].get('escalate_before_minutes', 60)) <= at < deadline:
                    continue
                if link and link.get('issued'):
                    continue
                if not link:
                    link = dict(req_id='r' + base64.b32encode(secrets.token_bytes(7)).decode().lower()[:10], at=at.isoformat())
                    save(link_path, link)
                data = dict(content, level='red', reason='window_blocker', deadline=req['deadline'])
                defer_request(req)  # 取消後新件若未建成，待決事項仍可在模式結束時交回。
                if not decision:
                    decide(path.stem, 'cancel', enqueue=False)
                # 舊件失效先落盤；新件的送出、點選與 consume 仍各自核對這份交接。
                issue_request(link['req_id'], content['session'], content['source_name'], data, c, runs.stamp(link['at']), original_req_id=path.stem)
                save(link_path, dict(link, issued=True))
            except (OSError, ValueError, KeyError, TypeError) as error:
                journal('audit', dict(event='escalate_error', req_id=path.stem, error=type(error).__name__))


def should_enqueue(req, decision):
    return not (req['content']['v'] == 3 and decision == 'expire')


def decide(rid, decision, enqueue=True, **fields):
    req = request(rid)
    value = dict(req_id=rid, session=req["content"]["session"], content_sha256=req["content_sha256"],
                 decision=decision, at=runs.now(), **fields)
    if not exclusive(root() / "decided" / (rid + ".json"), value):
        return False
    if enqueue:
        save(root() / "deliver-queue" / rid, {})
    return True


def escalation_ready(req):
    original = req.get('original_req_id')
    if not original:
        return True
    old = request(original)
    link = read(root() / 'escalated' / (original + '.json'), {})
    decision = read(root() / 'decided' / (original + '.json'), {})
    return link.get('req_id') == req['content']['req_id'] and decision.get('decision') in {'cancel', 'expire'} and (
        decision.get('content_sha256') == old['content_sha256'] and decision.get('session') == old['content']['session'])


def committed(decision):
    if decision.get('decision') not in USER_DECISIONS:
        return decision.get('decision') in {'cancel', 'expire'}
    if not escalation_ready(request(decision['req_id'])):
        return False
    option = decision.get('decision') in {'option', 'terminal'}
    text = decision.get('decision') == 'text'
    if text and not valid_reply(decision.get('reply_text')):
        return False
    if not option and not text and request(decision['req_id'])['content']['v'] != 1:
        return False  # 選項回覆不能改寫成批准／拒絕。
    if option:
        content = request(decision['req_id'])['content']
        if content['v'] != 2 or (decision['decision'] == 'terminal' and decision.get('selection') is not None) or (
                decision['decision'] == 'option' and not any(row['key'] == decision.get('selection') and row['label'] == decision.get('selection_text') for row in content['options'])):
            return False
    return decision.get('commit_status') == 'committed' and bool(decision.get('interaction_id')) and any(
        row.get('event') == 'accepted' and row.get('req_id') == decision.get('req_id') and
        row.get('interaction_id') == decision['interaction_id'] and row.get('message_id') == decision.get('message_id') and
        row.get('decision') in (None, decision['decision']) and
        row.get('content_sha256') == decision.get('content_sha256') and (not option or
        row.get('decision') == decision['decision'] and row.get('selection') == decision.get('selection')) and (not text or
        row.get('decision') == 'text' and row.get('reply_sha256') == policy.digest(decision['reply_text'])) for row in rows('audit'))


def consume(sid, rid):
    sid = runs.session(sid)
    valid_id(rid)
    path = root() / "items" / sid / (rid + ".json")
    item = read(path)
    if not item:
        raise ValueError("沒有待處理項目或已處理")
    if item.get('kind') == 'backlog':
        if item['session'] != sid or item['req_id'] != rid:
            raise ValueError('清單來源不符')
    elif item.get("kind") == "forward":
        if sid != state().get("lead_session"):
            raise ValueError("轉交對象不符")
    else:
        req = request(rid)
        issued = root() / "issued" / (sid + ".jsonl")
        known = [json.loads(line) for line in issued.read_text().splitlines()] if issued.exists() else []
        if req["content"]["session"] != sid or not any(r["req_id"] == rid and r["content_sha256"] == req["content_sha256"] for r in known):
            raise ValueError("不是自己發出的請求")
        decision = read(root() / "decided" / (rid + ".json"))
        if not decision or item != decision or decision["content_sha256"] != req["content_sha256"]:
            raise ValueError("決定雜湊或複本不符")
        if decision["decision"] in USER_DECISIONS:
            posted = read(root() / "posted" / (rid + ".json"), {})
            if not committed(decision) or decision.get("message_id") != posted.get("message_id"):
                raise ValueError("決定未提交或缺點擊與稽核紀錄；請回終端機核對")
            if runs.stamp(decision["at"]) >= runs.stamp(req["content"]["expires_at"]):
                raise ValueError("批准已逾期")
    done = path.parent / "done" / path.name
    runs.mkdir(done.parent)
    with locked():
        if not path.exists() or done.exists():
            raise ValueError("項目已處理")
        path.rename(done)
    if item.get('decision') == 'text':
        return dict(item, reply=text_reply_data(item))
    if item.get('decision') in {'option', 'terminal'}:
        content = request(rid)['content']
        return dict(item, report=dict(line=content['context'], line_number=content['line_number'], reply_sha256=content['reply_sha256']))
    return item


def classify(sid, desc):
    c = config()
    if desc.get("session") != sid or desc.get("host") != socket.gethostname().split(".")[0] or desc.get("run_as") != getpass.getuser():
        raise ValueError("動作身分與呼叫者不符")
    # Beads 與登記簿提供事實；不接受描述自行宣稱已確認、已批准或已掛監看。
    p = subprocess.run(["bd", "show", desc["task"], "--json"], capture_output=True, text=True, timeout=20, check=True)
    issue = json.loads(p.stdout)
    issue = issue[0] if isinstance(issue, list) else issue
    if not isinstance(issue, dict) or issue.get("id") != desc["task"]:
        raise ValueError("Beads 回傳任務與動作描述不符")
    meta = issue.get("metadata") or {}
    facts = dict(contract_confirmed=meta.get("contract_confirmed", ""), owned=meta.get("lead_session") == sid,
                 owned_tasks=[desc["task"]] if meta.get("lead_session") == sid else [],
                 agent_ready="agent-ready" in issue.get("labels", []))
    inbox = importlib.import_module("inbox")
    settings = inbox.conf(sid)
    waiting = importlib.import_module("beads_waiting")
    owned = meta.get("lead_session") == sid if meta.get("lead_session") else waiting.in_scope(desc["task"], settings.get("FALLBACK_SCOPE_ROOTS", "").split())
    facts.update(owned=owned, owned_tasks=[desc["task"]] if owned else [],
                 closable="ready-for-human" not in issue.get("labels", []) and not any(s in issue.get("acceptance_criteria", "") for s in ("使用者確認", "使用者驗收")),
                 defer_safe=not issue.get("due_at") or bool(desc.get("defer_until") and runs.stamp(desc["defer_until"]) <= runs.stamp(issue["due_at"]) - dt.timedelta(hours=24)))
    parsed = [policy.words(command) for command in desc["commands"]]
    if desc["rule"] == "A4":
        agents = subprocess.run(["herdr", "agent", "list"], capture_output=True, text=True, timeout=10, check=True)
        agents = json.loads(agents.stdout)["result"]["agents"]
        lead_pane = runs.sessions(sid).get(sid, {}).get("lead_pane")
        facts["working"] = sum(r.get("pane_id") != lead_pane and r.get("agent_status") in {"working", "blocked"} for r in agents) + sum(r.get("kind") == "subagent" and r.get("state") == "running" for r in runs.list_runs(sid)[0])
        facts["working_cap"] = int(settings.get("FALLBACK_WORKING_CAP", "10"))
        model_file = runs.root().resolve().parent / "docs/agents/models.conf"
        models = dict(re.findall(r'^\s*(MODEL_[A-Z_]+)="([^"\n]+)"(?:\s*#.*)?\s*$', model_file.read_text(), re.M))
        facts["model_roles"] = [key[6:] for key in models if models[key]]
        watched = importlib.import_module("herdr-watch-guard").watched_targets()
        facts["watched"] = bool(parsed) and all(len(a) >= 4 and a[:3] == ["herdr", "agent", "prompt"] and a[3] in watched for a in parsed)
    if desc["rule"] == "A6":
        project = runs.root().resolve().parent
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        memory_roots = [home / ".codex/memories/extensions/ad_hoc/notes",
                        home / ".claude/projects" / str(project).replace("/", "-") / "memory"]
        record_roots = [project / "docs/report", *memory_roots]
        # 僅認自己帳號的記憶與本專案報告；resolve 防止路徑穿越／symlink 轉到設定或他人目錄。
        record_paths = []
        for value in desc["writes"]:
            path = Path(value) if Path(value).is_absolute() else project / value
            if path.suffix == ".md" and any(base.resolve() == base and path.resolve().is_relative_to(base) for base in record_roots):
                record_paths.extend([value, str(path.resolve())])
        facts["record_paths"] = record_paths
        if any(a[:1] in (["herdr"], ["bash"], ["uv"]) for a in parsed):
            agent_result = subprocess.run(["herdr", "agent", "list"], capture_output=True, text=True, timeout=10, check=True)
            agents = json.loads(agent_result.stdout)["result"]["agents"]
            own_row = runs.sessions(sid).get(sid, {})
            pane_file = runs.root() / "sessions" / sid / "panes.tsv"
            pane_tasks = {p: row["task"] for p, row in read(root() / "owned-panes" / (sid + ".json"), {}).items()}
            if pane_file.exists():
                for line in pane_file.read_text().splitlines():
                    if line and not line.startswith("#"):
                        fields = line.split("\t")
                        if len(fields) < 3:
                            raise ValueError("pane 登記缺任務")
                        pane_tasks[fields[0]] = fields[2]
            mine = set(pane_tasks)
            if own_row.get("lead_pane"):
                mine.add(own_row["lead_pane"])
            delivered = issue.get("status") == "closed" or "waiting-lead" in issue.get("labels", [])
            scratch = [str(project / ".cache"), *c["policy"]["scratch_roots"]]
            facts.update(lead_pane=own_row.get("lead_pane"), owned_panes=sorted(mine), completed_panes=[r["pane_id"] for r in agents if delivered and r["pane_id"] != own_row.get("lead_pane") and pane_tasks.get(r["pane_id"]) == desc["task"] and r.get("agent_status") in {"idle", "done", "stopped"}],
                         script_dir=str(Path(__file__).resolve().parent), scratch_roots=scratch, worktree_roots=c["policy"]["worktree_roots"])
            facts["pane_commands"] = [a for a in parsed if policy.a6_pane(a, desc, facts)]
            facts["own_panes"] = bool(parsed) and all(a in facts["pane_commands"] for a in parsed) and all(
                policy.under(str(Path(p) if Path(p).is_absolute() else project / p), scratch + [str(runs.root() / "sessions" / sid)]) for p in desc["writes"])
            if any(a[:3] == ["herdr", "pane", "split"] for a in parsed):
                pane_result = subprocess.run(["herdr", "pane", "list"], capture_output=True, text=True, timeout=10, check=True)
                facts["pane_before"] = [p["pane_id"] for p in json.loads(pane_result.stdout)["result"]["panes"]]
    if desc["rule"] == "A5":
        facts["pr_allowed"] = True
        for a in parsed:
            if a[:2] == ["git", "push"] and len(a) == 4 and not any(x.startswith("-") or ":" in x for x in a[2:]):
                remote, branch = a[2:]
                url = subprocess.run(["git", "remote", "get-url", remote], capture_output=True, text=True, timeout=5, check=True).stdout.strip()
            elif a[:3] == ["gh", "pr", "create"]:
                def option(flag):
                    return a[a.index(flag) + 1] if flag in a and a.index(flag) + 1 < len(a) else None
                url = option("--repo") or subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=5, check=True).stdout.strip()
                branch = option("--head") or subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, timeout=5, check=True).stdout.strip()
            else:
                facts["pr_allowed"] = False
                continue
            repo = re.sub(r"^(?:https://github.com/|git@github.com:)", "", url).removesuffix(".git")
            facts["pr_allowed"] &= any(repo == allow["repo"] and fnmatch.fnmatchcase(branch, allow["branch"]) for allow in c["allowlist"].get("pr_allow", []))
    approved = []
    for path in (root() / "decided").glob("*.json"):
        d = read(path)
        req = request(path.stem)
        consumed = root() / "items" / sid / "done" / path.name
        if d.get("decision") == "approve" and committed(d) and d.get("session") == sid and req["content"]["session"] == sid and read(consumed) == d and d["content_sha256"] == req["content_sha256"] and not req["content"]["terminal_only"] and runs.stamp(req["content"]["expires_at"]) > dt.datetime.now(runs.UTC):
            approved.extend((path.stem, s["descriptor_sha256"]) for s in req["content"]["steps"])
    facts["approved_steps"] = [h for rid, h in approved if not (root() / "used-steps" / (rid + "-" + h)).exists()]
    result, hits = policy.classify(desc, c, facts)
    if result == "allow" and desc["rule"] == "W":
        rid = next(r for r, h in approved if h == policy.digest(desc))
        if not exclusive(root() / "used-steps" / (rid + "-" + policy.digest(desc)), {"at": runs.now()}):
            result, hits = "escalate", ["W:already_used"]
    check = dict(check_id="c-" + secrets.token_hex(12), at=runs.now(), session=sid, result=result, rule=desc["rule"],
                 hits=hits, descriptor_sha256=policy.digest(desc), descriptor=desc)
    if result == "allow" and desc["rule"] == "W":
        check["decision"] = rid
    if "pane_before" in facts:
        check["pane_before"] = facts["pane_before"]
    journal("checks", check)
    return check


def report(sid, check_id, desc, data, at=None):
    found = [r for r in rows("checks") if r.get("check_id") == check_id]
    if len(found) != 1:
        raise ValueError("缺檢查編號")
    check = found[0]
    age = ((at or dt.datetime.now(runs.UTC)) - runs.stamp(check["at"])).total_seconds()
    if check["result"] != "allow" or check["session"] != sid or not 0 <= age <= 21600 or policy.digest(desc) != check["descriptor_sha256"]:
        raise ValueError("檢查結果、身分、描述或時效不符")
    if any(not isinstance(data.get(k), str) or not data[k].strip() for k in ("summary", "evidence", "rollback")):
        raise ValueError("報告缺摘要、讀回或回復方式")
    opened = data.get("opened_panes", [])
    if opened:
        if check["rule"] != "A6" or not isinstance(opened, list):
            raise ValueError("pane 來源缺 A6 檢查")
        sources = {policy.words(c)[-1] for c in desc["commands"] if policy.words(c)[:3] == ["herdr", "pane", "split"]}
        workspace = runs.sessions(sid).get(sid, {}).get("workspace")
        for pane in opened:
            if not isinstance(pane, dict) or set(pane) != {"pane_id", "from"} or pane["from"] not in sources or pane["pane_id"] in check.get("pane_before", []) or "pane_before" not in check or not re.fullmatch(r"w[A-Za-z0-9]+:p[A-Za-z0-9]+", pane["pane_id"]):
                raise ValueError("新 pane 與已允許的 split 來源不符")
            p = subprocess.run(["herdr", "pane", "get", pane["pane_id"]], capture_output=True, text=True, timeout=5, check=True)
            actual = json.loads(p.stdout)["result"]["pane"]
            if not workspace or actual.get("workspace_id") != workspace or actual.get("pane_id") != pane["pane_id"]:
                raise ValueError("新 pane 的現場 workspace 不符")
    path = root() / "reports" / dt.datetime.now().strftime("%Y-%m") / (dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + check_id[:8] + ".md")
    text = "---\n" + "\n".join(k + ": " + json.dumps(check[k], ensure_ascii=False) for k in ("check_id", "rule", "result", "descriptor_sha256", "session", "at")) + "\n---\n"
    if check.get("decision"):
        text += "\n決定請求：" + check["decision"] + "；點擊與原文見 decided/、requests/、audit/。\n"
    text += "\n## 做了什麼\n" + data["summary"] + "\n## 實際命令與寫入\n```json\n" + json.dumps(desc, ensure_ascii=False, indent=2) + "\n```\n## 結果與讀回\n" + data["evidence"] + "\n## 回復方式\n" + data["rollback"] + "\n"
    with locked():
        if path.exists() or any(r.get("kind") == "report" and r.get("check_id") == check_id for r in rows("log")):
            raise ValueError("檢查已有報告")
        runs.atomic(path, text)
        journal("log", dict(kind="report", check_id=check_id, task=desc["task"], session=sid, path=str(path)))
        if opened:
            owned_path = root() / "owned-panes" / (runs.session(sid) + ".json")
            owned = read(owned_path, {})
            owned.update({p["pane_id"]: dict(parent=p["from"], task=desc["task"], check_id=check_id) for p in opened})
            save(owned_path, owned)
    return str(path)


def control(*args):
    p = subprocess.run([os.environ.get("SYSTEMCTL_BIN", "systemctl"), "--user", *args],
                       capture_output=True, text=True, timeout=20)
    if p.returncode:
        raise RuntimeError("systemctl 使用者服務操作失敗；查 unit 與 journal")


def turn_on(a):
    sid = runs.session(a.session)
    target_mode = getattr(a, 'mode', None) or 'dnd'
    if target_mode == 'normal':
        return turn_off(a)
    c = config()
    if not (runs.root() / "sessions" / sid / "scope.conf").is_file():
        raise ValueError("主控缺 scope.conf")
    if not a.until:
        raise ValueError('通知與勿擾都必須指定 --until')
    if runs.stamp(a.until) <= dt.datetime.now(runs.UTC):
        raise ValueError("until 必須是未來、含時區的時間")
    if a.until and dt.datetime.fromisoformat(a.until).tzinfo is None:
        raise ValueError("until 必須包含時區")
    requested_until = runs.stamp(a.until).astimezone(runs.UTC).isoformat()
    old_mode = mode()
    if enabled():
        if state().get("lead_session") != sid:
            raise ValueError("勿擾由其他主控管理")
        if mode() == target_mode and state().get('until') == requested_until:
            ensure_mode_start_notice()
            return dict(already_enabled=True)
    token = Path(c["discord"]["token_credential"]).expanduser()
    if not token.is_file():
        raise ValueError("憑證檔尚未準備；只查存在，未讀內容")
    manifest = read(registry_root() / "install" / str(os.getuid()) / "dnd.json")
    if not manifest or not all((Path(manifest["target"]) / name).is_file() for name in
                               ["herdr-dnd-bot.service", "herdr-dnd-deliver.path", "herdr-dnd-deliver.service"]):
        raise ValueError("勿擾 unit 尚未安裝")
    if any(policy.hashlib.sha256((Path(manifest["target"]) / name).read_bytes()).hexdigest() != digest for name, digest in manifest["files"].items()):
        raise ValueError("已安裝 unit 雜湊漂移")
    p = subprocess.run(["bd", "list", "--status", "in_progress", "--json"], capture_output=True, text=True, timeout=20, check=True)
    issues = json.loads(p.stdout)
    active = [i["id"] for i in issues if (i.get("metadata") or {}).get("prod_work_package_active") or "prod-active" in i.get("labels", [])]
    panes = subprocess.run(["herdr", "agent", "list"], capture_output=True, text=True, timeout=10, check=True)
    agent_ids = [r["pane_id"] for r in json.loads(panes.stdout)["result"]["agents"] if r.get("agent_status") in {"working", "blocked"}]
    print(json.dumps(dict(進行中任務=[i["id"] for i in issues], 在跑代理=agent_ids, 正式工作包=active), ensure_ascii=False))
    if active:
        raise ValueError("正式工作包尚未收尾，停止開啟")
    if not a.reviewed:
        return dict(preview=True, next="核對在跑代理與所有正式工作包均已收尾後，加 --reviewed；沒有異動")
    row = runs.sessions(sid).get(sid, {})
    if row.get("harness") == "codex" and getpass.getuser() != "execuser":
        raise ValueError("Codex 主控必須由 execuser 執行")
    candidate = dict(lead_session=sid, lead_name=row.get('lead_name', sid[:8]), until=requested_until)
    mode_notice_text(candidate, old_mode, target_mode, a.reason, c)
    prior = state()
    if prior['enabled']:
        if prior.get('until') and runs.stamp(prior['until']) <= dt.datetime.now(runs.UTC) and not expire_mode_notice(blocking=True):
            raise RuntimeError('到期通知排入失敗；保留原狀態，稍後重試')
        turn_off(a, notify=False)
    control("enable", "--now", "herdr-dnd-bot.service")
    save(root() / "state.json", dict(v=1, enabled=True, mode=target_mode, since=runs.now(), until=requested_until, lead_session=sid,
                                    lead_harness=row.get("harness", "claude-code"), lead_name=row.get("lead_name", sid[:8]),
                                    set_by=sid, reason=a.reason, previous_mode=old_mode))
    journal("log", dict(kind="green", event="on", session=sid))
    ensure_mode_start_notice()
    return state()


def turn_off(a, notify=True, at=None):
    try:
        s = state()
    except ProjectLocationError:
        raise
    except STATE_ERRORS:
        if not a.reviewed:
            raise ValueError('先執行 doctor，確認後用 off --reviewed 備份並關閉損壞狀態')
        with locked():
            try:
                state()
            except STATE_ERRORS:
                pass
            else:
                raise ValueError('狀態已恢復，請依正常 off 流程重跑')
            path = root() / 'state.json'
            original = path.read_bytes()
            backup = path.with_name('state.corrupt-' + dt.datetime.now().strftime('%Y%m%d%H%M%S') + '-' + secrets.token_hex(4))
            with backup.open('xb') as output:
                os.fchmod(output.fileno(), 0o664)
                output.write(original)
                output.flush()
                os.fsync(output.fileno())
            if backup.read_bytes() != original:
                raise OSError('損壞狀態備份不符，停止')
            save(path, dict(enabled=False))
        control('disable', '--now', 'herdr-dnd-bot.service')
        return dict(enabled=False, backup=str(backup), note='未決請求及稽核保留，請核對後續處理')
    if not s.get("enabled"):
        deliver()
        flush_backlog()
        return dict(already_disabled=True)
    if runs.session(a.session) != s["lead_session"]:
        raise ValueError("只有原主控可關閉勿擾")
    start_id = ensure_mode_start_notice(blocking=True)
    if s.get('previous_mode') and not start_id:
        raise RuntimeError('開啟通知排入失敗；保留原狀態，稍後重試')
    expired = bool(s.get('until') and runs.stamp(s['until']) <= (at or dt.datetime.now(runs.UTC)))
    if notify:
        rid = expire_mode_notice(at=at, blocking=True) if expired else mode_notice(
            s, s.get('mode', 'dnd'), 'normal', '手動關閉' + (f'：{a.reason}' if getattr(a, 'reason', '') else ''),
            [s['lead_session'], s.get('since'), s.get('until'), 'return'], blocking=True)
        if not rid:
            raise RuntimeError('模式通知排入失敗；保留原狀態，稍後重試')
        control('start', 'herdr-dnd-bot.service')
        for notice_id in (start_id, rid):
            if notice_id and not wait_mode_notice(notice_id):
                raise RuntimeError('模式通知尚未確認送出；保留 bot 與原狀態，稍後重試')
    with locked():
        if any(state().get(k) != s.get(k) for k in ('enabled', 'mode', 'lead_session', 'since', 'until')):
            raise RuntimeError('模式狀態已變更；保留現況，請重試')
        for path in (root() / 'requests').glob('*.json'):
            req = request(path.stem)
            if req['content']['level'] in {'yellow', 'red'} and not (root() / 'decided' / path.name).exists():
                defer_request(req)
        for path in (root() / 'outbox').glob('*.json'):
            entry = read(path)
            if entry.get('mode_change'):
                continue
            if entry['kind'] in {'notification', 'system'} and entry['level'] in {'yellow', 'red'}:
                defer_item(entry.get('notification_id', path.stem), entry.get('session', s['lead_session']), entry['text'], entry.get('at', runs.now()))
            path.unlink()
        s["enabled"] = False
        s['mode'] = 'normal'
        save(root() / "state.json", s)
        for path in (root() / "requests").glob("*.json"):
            if not (root() / "decided" / path.name).exists():
                decide(path.stem, "cancel", enqueue=False)
        flush_backlog()
    deliver()  # 停新推送不影響已驗證決定的本機送達；失敗留待既有兜底重排。
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and any(not read(p).get("updated_at") for p in (root() / "posted").glob("*.json")):
        time.sleep(1)
    control("disable", "--now", "herdr-dnd-bot.service")
    journal("log", dict(kind="green", event="off", session=s["lead_session"]))
    return dict(enabled=False, 決定=[read(p) for p in (root() / "decided").glob("*.json")],
                未更新訊息=[p.stem for p in (root() / "posted").glob("*.json") if not read(p).get("updated_at")],
                報告位置=str(root() / "reports"))


def undelivered_decisions():
    for path in (root() / 'decided').glob('*.json'):
        try:
            decision = read(path)
            req = request(path.stem)
            item = root() / 'items' / runs.session(req['content']['session']) / path.name
            if decision.get('decision') in USER_DECISIONS and decision.get('content_sha256') == req['content_sha256'] and decision.get('session') == req['content']['session'] and committed(decision) and not any(
                    p.exists() for p in (root() / 'deliver-queue' / path.stem, root() / 'failed' / path.stem, root() / 'delivering' / path.stem, item, item.parent / 'done' / item.name)):
                yield path.stem
        except (OSError, ValueError, KeyError, TypeError):
            continue  # 損壞紀錄不會變成可送達的決定；既有健康檢查負責列出。


def reclaim_deliveries(at):
    # caller 持 dnd 鎖；只有到期認領可重排，舊 owner 的結果不能動新認領。
    for path in (root() / 'delivering').glob('*'):
        if path.is_file() and runs.stamp(read(path)['until']) <= at:
            runs.mkdir(root() / 'deliver-queue')
            path.rename(root() / 'deliver-queue' / path.name)


def notify_delivery(sid, rid):
    inbox = importlib.import_module('inbox')
    item = root() / 'items' / sid / (rid + '.json')
    # ponytail: 沿用收件匣及既有7日歷史作收據；量大才建立通知索引。
    with inbox.locked(sid) as path:
        data = inbox.state(path, 'dnd')
        for receipt in [path / 'dnd.md', *(path / 'done').glob('*-dnd.md')]:
            if not receipt.is_file():
                continue
            header = receipt.read_text().split('\n\n', 1)[0]
            seq = re.search(r'^seq: (\d+)$', header, re.M)
            entry = re.search(r'^receipts: (.+)$', header, re.M)
            try:
                receipts = json.loads(entry[1]) if entry else {}
            except ValueError:
                continue
            if isinstance(receipts, dict) and receipts.get(rid) == policy.digest(read(item)) and seq and int(seq[1]) <= data['seq_written']:
                return
    notify(sid)


def deliver(a=None):
    inbox = importlib.import_module("inbox")
    with locked():
        reclaim_deliveries(dt.datetime.now(runs.UTC))
        for rid in undelivered_decisions():
            save(root() / 'deliver-queue' / rid, {})
        triggers = sorted((root() / 'deliver-queue').glob('*'))
    if not triggers:
        return dict(delivered=0)
    count, failures = 0, []
    for trigger in triggers:
        with locked():
            if not trigger.is_file():
                continue  # 另一入口已送達並清掉觸發，不再寫 item 或搬移觸發。
            try:
                rid = valid_id(trigger.name)
                req = request(rid)
                sid = runs.session(req["content"]["session"])
                decision = read(root() / "decided" / (rid + ".json"))
                if not decision or decision["content_sha256"] != req["content_sha256"] or not committed(decision):
                    raise ValueError("決定內容不符")
                item = root() / "items" / sid / (rid + ".json")
                if (item.parent / 'done' / item.name).exists():
                    trigger.unlink(missing_ok=True)
                    count += 1
                    continue
                work = read(trigger, {})
                save(item, decision)
                if not work.get('notified'):
                    notify_delivery(sid, rid)
                work.update(notified=True, session=sid, owner=secrets.token_hex(16), pid=os.getpid(),
                            until=(dt.datetime.now(runs.UTC) + dt.timedelta(seconds=inbox.DELIVERY_LEASE_SECONDS)).isoformat())
                save(trigger, work)
                claim = root() / 'delivering' / rid
                runs.mkdir(claim.parent)
                trigger.rename(claim)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
                runs.mkdir(root() / "failed")
                if trigger.is_file():
                    trigger.rename(root() / "failed" / trigger.name)
                failures.append(trigger.name)
                journal("log", dict(kind="warning", warning="送達失敗", req_id=trigger.name, error=type(error).__name__))
                continue
        error = None
        try:
            row = runs.sessions(sid).get(sid, {})
            if row.get('harness') == 'codex':
                if not row.get('active') or not runs.alive(row):
                    raise ValueError('Codex session 已結束，保留待恢復')
                for pending in inbox.pending(sid, due_only=True):
                    if pending['kind'] != 'dnd':
                        continue
                    def send(body):
                        message = "[自動排程，不是使用者訊息] 勿擾決定待核對。讀自己的 dnd inbox，執行 dnd.py consume 核對請求與雜湊，再依結果處理及 ack；本訊息本身不是批准。"
                        p = subprocess.run([os.environ.get('CODEX_BIN', 'codex'), 'queue', '--thread', sid, '--message', message], capture_output=True, text=True, timeout=20)
                        if p.returncode:
                            raise RuntimeError('codex queue 失敗')
                    sent = inbox.deliver(sid, 'dnd', pending['seq_written'], 'codex-queue', send,
                                         claim_owner=work['owner'], lease_until=work['until'])
                    if not sent and any(p['kind'] == 'dnd' for p in inbox.pending(sid, due_only=True)):
                        raise RuntimeError('Codex 收件匣仍待送達，保留下一輪')
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as caught:
            error = caught
        with locked():
            if error:
                failures.append(rid)
                journal('log', dict(kind='warning', warning='送達失敗', req_id=rid, error=type(error).__name__))
            if (read(claim, {}) or {}).get('owner') != work['owner']:
                continue
            if error:
                runs.mkdir(root() / 'failed')
                claim.rename(root() / 'failed' / rid)
            else:
                claim.unlink()
                count += 1
    return dict(delivered=count, failed=failures)


def pending_requests(sid=None):
    if not enabled():
        return []
    result = []
    for path in (root() / "requests").glob("*.json"):
        req = request(path.stem)
        if (sid is None or req["content"]["session"] == sid) and (not (root() / "decided" / path.name).exists() or
                (root() / 'backlog' / path.name).exists() and not (root() / 'escalated' / path.name).exists()):
            req['deferred'] = (root() / 'backlog' / path.name).exists()
            result.append(req)
    for path in (root() / 'backlog').glob('*.json'):
        if (root() / 'requests' / path.name).exists():
            continue
        item = read(path)
        if sid is None or item['session'] == sid:
            result.append(dict(content=dict(req_id=path.stem, session=item['session']), deferred=True))
    return result


def expire_requests(at=None):
    at = at or dt.datetime.now(runs.UTC)
    # 與按鈕及 off 共用鎖；決定仍由 decide 的 O_EXCL 保證只建立一次。
    with locked(blocking=False) as held:
        if not held or not enabled():
            return  # callback 可能正等待 Discord；不能卡住它共用的事件迴圈。
        for path in (root() / "requests").glob("*.json"):
            try:
                req = request(path.stem)
                expires = runs.stamp(req["content"]["expires_at"])
            except (OSError, ValueError, KeyError, TypeError) as error:
                try:
                    journal("audit", dict(event="expire_error", req_id=path.stem, needs_review=True, error=type(error).__name__))
                except OSError:
                    print("⚠ 勿擾逾時清掃待查，稽核寫入失敗；壞請求保留。", file=sys.stderr)
                continue
            if not (root() / "decided" / path.name).exists() and expires <= at:
                if req['content']['level'] == 'yellow' and req.get('ttl_minutes') is None:
                    defer_request(req)
                decide(req["content"]["req_id"], "expire", enqueue=should_enqueue(req, 'expire'))


def reconciliation():
    decisions = list((root() / "decided").glob("*.json"))
    missing = sum(not read(root() / "posted" / p.name, {}).get("updated_at") for p in decisions)
    return len(decisions), missing


def health(a=None, at=None):
    if not enabled():
        return []
    at = at or dt.datetime.now(runs.UTC)
    c = config()
    warnings = []
    bot = read(root() / "bot-heartbeat.json", {})
    if not bot or (at - runs.stamp(bot["at"])).total_seconds() > 300 or bot.get("connected") is not True:
        warnings.append("⚠ 勿擾 bot 心跳過期或未連線；請在終端機檢查")
    if any(at.timestamp() - p.stat().st_mtime > 600 for p in (root() / "outbox").glob("*.json")):
        warnings.append("⚠ 勿擾 outbox 超過 10 分鐘未送")
    if any((root() / "sending").glob("*.json")):
        warnings.append("⚠ 勿擾前次發送結果不明；禁止自動重送，請核對 Discord")
    if any((root() / "failed").glob("*")):
        warnings.append("⚠ 勿擾送達失敗；決定保留，下一輪重試")
    hour, minute = map(int, c["summary"]["time"].split(":"))
    local = at.astimezone()
    due = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    summary_row = read(root() / "summaries" / (local.strftime("%Y%m%d") + ".json"), {})
    if local >= due + dt.timedelta(minutes=c["summary"]["missed_after_minutes"]) and not summary_row:
        warnings.append("⚠ 今天本機摘要未產生；請在終端機檢查")
    reports = {r.get("check_id") for r in rows("log") if r.get("kind") == "report"}
    if any(r.get("result") == "allow" and r["check_id"] not in reports for r in rows("checks")):
        warnings.append("⚠ 勿擾有允許檢查缺執行報告")
    decisions, missing = reconciliation()
    if missing:
        warnings.append(f"⚠ 勿擾對帳：決定 {decisions} 筆，Discord 尚待更新 {missing} 則")
    if any(not committed(read(p)) for p in (root() / 'decided').glob('*.json')):
        warnings.append('⚠ 勿擾決定未提交，仍待查；禁止送達或當作批准，請回終端機核對')
    return warnings


def summary(a=None, at=None):
    if not enabled():
        return None
    at = at or dt.datetime.now(runs.UTC)
    local = at.astimezone()
    day = local.strftime("%Y%m%d")
    target = root() / "summaries" / (day + ".json")
    if target.exists():
        return read(target)
    c = config()
    recent = lambda r: at - dt.timedelta(hours=24) <= runs.stamp(r["at"]) <= at
    events = [r for r in rows("log") if recent(r)]
    checks = [r for r in rows("checks") if recent(r) and r["result"] == "allow"]
    reports = [r for r in events if r.get("kind") == "report"]
    decisions = [read(p) for p in (root() / "decided").glob("*.json") if recent(read(p))]
    uncommitted = sum(not committed(d) for d in decisions)
    decisions = [d for d in decisions if committed(d)]
    counts = {kind: sum(r.get("kind") == kind for r in events) for kind in ("green", "yellow", "red")}
    sid = state()["lead_session"]
    row = runs.sessions(sid).get(sid, {})
    alive = row.get("active") and runs.alive(row)
    waiting, due_today = [], []
    # 只列既有本機 Beads 匯出檔，摘要不依賴主控或外部 API；可能有匯出延遲。
    snapshot = runs.root().resolve().parent / ".beads/issues.jsonl"
    inbox = importlib.import_module("inbox")
    scope = inbox.conf(sid).get("FALLBACK_SCOPE_ROOTS", "").split()
    waiting_rules = importlib.import_module("beads_waiting")
    if snapshot.is_file():
        for line in snapshot.read_text().splitlines():
            i = json.loads(line)
            owner = (i.get("metadata") or {}).get("lead_session")
            own = owner == sid if owner else waiting_rules.in_scope(i["id"], scope)
            if not own or i.get("status") == "closed":
                continue
            if i.get("defer_until") and runs.stamp(i["defer_until"]) > at:
                continue
            if "ready-for-human" in i.get("labels", []):
                waiting.append(i["id"] + (" " + i.get("title", "") if c["summary"].get("include_titles") else ""))
            if i.get("due_at") and runs.stamp(i["due_at"]).astimezone().date() == local.date():
                due_today.append(i["id"])
    total, missing = reconciliation()
    bot = read(root() / "bot-heartbeat.json", {})
    timer = read(root() / "timer-heartbeat.json", {})
    text = (f'🌙 勿擾每日摘要 {display_time(at.isoformat())}（{display_time(state().get("since"))} 起）\n'
            f'主控 {state().get("lead_name", sid[:8])}：{"活著" if alive else "未確認存活"}｜最後活動 {display_time(row.get("last_activity"))}\n'
            f'bot 心跳 {display_time(bot.get("at"), "缺少")}｜timer 心跳 {display_time(timer.get("at"), "缺少")}\n'
            f'過去 24 小時：🟢 {counts["green"]} 件｜清單內 {len(checks)} 件（報告 {len(reports)} 份）｜🟡 {counts["yellow"]}｜🔴 {counts["red"]}\n'
            f'批准 {sum(d["decision"] == "approve" for d in decisions)}、拒絕 {sum(d["decision"] == "reject" for d in decisions)}、逾時 {sum(d["decision"] == "expire" for d in decisions)}、取消 {sum(d["decision"] == "cancel" for d in decisions)}、待查 {uncommitted}\n'
            f'在等你：{len(waiting)} 件 {"、".join(waiting[:20])}｜今天到期：{len(due_today)} 件\n'
            f'累計對帳：決定 {total} 筆、Discord 更新 {total - missing} 則，尚待更新 {missing} 則｜允許 {len(checks)}、報告 {len(reports)}\n'
            f'完整內容：.background-task/dnd/summaries/{day}.md\nBeads 件數來自本機匯出，可能稍有延遲。')
    if len(text) > 1900:
        raise ValueError("摘要過長，停止外送")
    result = dict(day=day, at=at.isoformat(), text=text, sent_at=None)
    save(target, result)
    runs.atomic(target.with_suffix(".md"), text + "\n" + "\n".join(health(at=at)))
    # ponytail: 例行摘要保留本機；只有明確黃／紅燈事件可以走推送矩陣。
    return result


def maintenance(kind, at=None):
    at = at or dt.datetime.now(runs.UTC)
    # 失敗仍保留原生 failed；每輪只重排一次，正常模式也修復已接受的本機送達。
    with locked():
        reclaim_deliveries(at)
        failures = [p.name for p in (root() / "failed").glob("*") if p.is_file()]
        for name in failures:
            valid_id(name)
            runs.mkdir(root() / "deliver-queue")
            (root() / "failed" / name).rename(root() / "deliver-queue" / name)
    if not state()['enabled']:
        deliver()
        flush_backlog()
        return []
    s = state()
    if s.get("until") and runs.stamp(s["until"]) <= at:
        from types import SimpleNamespace
        turn_off(SimpleNamespace(session=s["lead_session"]), at=at)
        return []
    save(root() / "timer-heartbeat.json", dict(at=at.isoformat()))
    escalate_requests(at=at)
    expire_requests(at=at)
    row = runs.sessions(s["lead_session"]).get(s["lead_session"], {})
    incident = root() / "incidents" / "lead.json"
    if not row.get("active") or not runs.alive(row):
        system_event('lead', '🔴 勿擾系統：主控未存活，請回終端機接手；不執行未決工作', at)
    else:
        incident.unlink(missing_ok=True)
    hour, minute = map(int, config()["summary"]["time"].split(":"))
    if at.astimezone().time().replace(tzinfo=None) >= dt.time(hour, minute):
        summary(at=at)
    warnings = health(at=at)
    if failures:
        warnings.append("⚠ 勿擾失敗送達已重排：" + "、".join(failures))
    return warnings


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["on", "off", "mode", "report-lines", "doctor", "status", "ask", "event", "classify", "consume", "report", "deliver", "summary", "health"])
    ap.add_argument("--session")
    ap.add_argument("--request")
    ap.add_argument("--input", type=Path)
    ap.add_argument("--descriptor", type=Path)
    ap.add_argument("--check")
    ap.add_argument("--until")
    ap.add_argument("--reason", default="")
    ap.add_argument('--mode', choices=['normal', 'notify', 'dnd'])
    ap.add_argument("--reviewed", action="store_true")
    a = ap.parse_args()
    data = json.loads(a.input.read_text()) if a.input and a.command != 'report-lines' else {}
    if a.command == 'doctor':
        try:
            state()
            result = dict(state_ok=True, path=str(root() / 'state.json'))
        except ProjectLocationError:
            result = dict(location_ok=False, repair='核對 DND_PROJECT_DIR／CLAUDE_PROJECT_DIR 或固定入口')
        except STATE_ERRORS as error:
            result = dict(state_ok=False, error=type(error).__name__, repair='off --reviewed，會先備份原狀態')
    elif a.command == "status":
        result = dict(state=state(), mode=mode(), bot=read(root() / "bot-heartbeat.json"), pending=len(pending_requests()),
                      summary=read(root() / "summaries" / (dt.datetime.now().strftime("%Y%m%d") + ".json")))
    elif a.command == 'mode':
        if not a.mode:
            raise ValueError('請指定 --mode')
        result = turn_on(a)
    elif a.command == 'report-lines':
        result = report_lines(runs.session(a.session), a.input.read_text() if a.input else sys.stdin.read())
    elif a.command in {"on", "off", "deliver", "summary", "health"}:
        if a.command in {"health", "summary"} and not enabled():
            return
        result = globals()[{"on": "turn_on", "off": "turn_off"}.get(a.command, a.command)](a)
    else:
        sid = runs.session(a.session)
        if a.command == "ask":
            result = ask(sid, data)
        elif a.command == "event":
            if data.get("level") == "green":
                journal("log", dict(kind="green", session=sid, **{k: data[k] for k in ("task", "event")}))
                result = {"logged": True}
            else:
                result = ask(sid, data)
        elif a.command == "classify":
            result = classify(sid, data)
        elif a.command == "consume":
            result = consume(sid, a.request)
        elif a.command == "report":
            result = report(sid, a.check, json.loads(a.descriptor.read_text()), data)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"停止：{type(error).__name__}；請核對設定與輸入，不會執行描述命令。", file=sys.stderr)
        sys.exit(1)
