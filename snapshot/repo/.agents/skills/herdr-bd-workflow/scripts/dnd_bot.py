# /// script
# requires-python = ">=3.14"
# dependencies = ["discord.py==2.7.1"]
# ///
"""送通知、收固定按鈕及文字框回覆；不讀聊天文字，不執行命令。服務身分 execuser。

啟動前由 unit 解密、經 stdin 傳入 token；讀取失敗直接停止，不接受命令列 token。
"""
import datetime as dt
import hashlib
import logging
import re
import discord
from dnd_policy import digest
from discord.ext import tasks
from dnd import (root, read, save, config, state, enabled, request, valid_id,
                 exclusive, journal, runs, route_allowed, locked, message_text, committed, expire_requests, should_enqueue,
                 should_push, push_budget, defer_request, defer_item, escalate_requests, escalation_ready, rows, limit_report_text,
                 notification_request, system_event, ensure_mode_start_notice, expire_mode_notice, valid_reply, REPLY_MAX_CHARS)

CUSTOM = re.compile(r"dnd1:(r[a-z2-7]{10}):([ar]):([0-9a-f]{16})\Z")
OPTION_CUSTOM = re.compile(r'dnd2:(r[a-z2-7]{10}):(o(?:[0-9]|1[0-9]|2[0-3])|t):([0-9a-f]{16})\Z')
TEXT_CUSTOM = re.compile(r'dnd3:(r[a-z2-7]{10}):(b):([0-9a-f]{16})\Z')
MODAL_CUSTOM = re.compile(r'dnd3:(r[a-z2-7]{10}):(m):([0-9a-f]{16})\Z')
LABELS = {"approve": "✅ 已批准", "reject": "❌ 已拒絕", "expire": "⌛ 已逾時；黃燈列入累積清單，未獲批准不執行", "cancel": "↩ 已取消，請回終端機"}
LABELS.update(terminal='↩ 已記錄：回終端機再說，尚未選擇方案')
LABELS.update(text='已文字回覆')


def text_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def components_hash(components):
    rows = []
    for row in components:
        row = row.to_dict() if hasattr(row, 'to_dict') else row
        if not isinstance(row, dict) or row.get('type') != 1 or set(row) - {'type', 'id', 'components'}:
            raise ValueError('未知按鈕列')
        buttons = []
        for item in row['components']:
            if not isinstance(item, dict) or item.get('type') != 2 or set(item) - {'type', 'id', 'style', 'label', 'custom_id', 'disabled'}:
                raise ValueError('未知按鈕元件')
            buttons.append(dict(type=2, style=item['style'], label=item['label'], custom_id=item['custom_id'], disabled=item.get('disabled', False)))
        rows.append(buttons)
    return digest(rows)


def custom_id(req, action):
    return f'dnd1:{req["content"]["req_id"]}:{action}:{req["content_sha256"][:16]}'


def option_custom_id(req, action):
    return f'dnd2:{req["content"]["req_id"]}:{action}:{req["content_sha256"][:16]}'


def text_custom_id(req, action='b'):
    return f'dnd3:{req["content"]["req_id"]}:{action}:{req["content_sha256"][:16]}'


def decision_label(decision):
    if decision['decision'] == 'option':
        return f'✅ 已選 {decision["selection"]}'
    return LABELS[decision['decision']]


def render(req, prefix='', suffix=''):
    text = message_text(req)
    if req['content']['v'] in (2, 3):
        text = limit_report_text(text, 2000 - len(prefix) - len(suffix))
    return prefix + text + suffix


def mentions(c, level):
    return discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(int(c["discord"]["user_id"]))]
                                   if level in c["discord"].get("mention_levels", []) else False, replied_user=False)


async def click(interaction, value, c=None, at=None, *, reply_text=None):
    c = c or config()
    at = at or dt.datetime.now(runs.UTC)
    matched = CUSTOM.fullmatch(value) or OPTION_CUSTOM.fullmatch(value) or TEXT_CUSTOM.fullmatch(value) or MODAL_CUSTOM.fullmatch(value)
    text_reply = bool(TEXT_CUSTOM.fullmatch(value) or MODAL_CUSTOM.fullmatch(value))
    opening = bool(TEXT_CUSTOM.fullmatch(value))
    submitted = bool(MODAL_CUSTOM.fullmatch(value))
    rid = matched[1] if matched else "invalid"
    async def refuse(reason):
        try:
            journal("audit", dict(event="rejected", req_id=rid, interaction_id=str(interaction.id), reason=reason))
        except OSError:
            logging.warning("勿擾稽核不可寫；拒絕點擊，請回終端機")
        sender = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
        await sender(reason, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
        return False
    if not matched:
        return await refuse("按鈕格式不符")
    if submitted != (reply_text is not None):
        return await refuse('文字回覆格式不符')
    if str(interaction.user.id) != c["discord"]["user_id"]:
        return await refuse("無權限")
    if c["discord"].get("channel_id"):
        if str(interaction.guild_id) != c["discord"]["guild_id"] or str(interaction.channel_id) != c["discord"]["channel_id"]:
            return await refuse("頻道或伺服器不符")
    elif interaction.guild_id is not None:
        return await refuse("只接受私訊")
    try:
        req = request(rid)
        option = req['content']['v'] == 2
        if not text_reply and (option != bool(OPTION_CUSTOM.fullmatch(value)) or req['content']['v'] == 3):
            return await refuse('按鈕種類不符')
        selected = None
        if option and not text_reply and matched[2] != 't':
            index = int(matched[2][1:])
            if index >= len(req['content']['options']):
                return await refuse('選項不存在')
            selected = req['content']['options'][index]
        posted = read(root() / "posted" / (rid + ".json"), {})
        if posted.get("status") != "posted" or interaction.message is None or str(interaction.message.id) != posted.get("message_id"):
            return await refuse("訊息編號不符")
        if req["content_sha256"][:16] != matched[3] or text_hash(interaction.message.content) != posted["text_sha256"]:
            return await refuse("內容雜湊不符")
        if req["content"]["terminal_only"]:
            return await refuse("這件要回終端機")
        expected_view = view(req)
        expected = {components_hash(v.to_components() if v else []) for v in (expected_view, view(req, reply=False), view(req, legacy=True))}
        if posted.get('components_sha256') not in expected or components_hash(interaction.message.components) != posted.get('components_sha256'):
            return await refuse('按鈕元件不符')
        if text_reply and (posted['components_sha256'] != components_hash(expected_view.to_components()) or
                           option and len(req['content']['options']) > 23):
            return await refuse('此訊息沒有文字回覆按鈕')
        if at >= runs.stamp(req["content"]["expires_at"]) or not enabled():
            return await refuse("已逾時或勿擾已關閉")
        if submitted and not valid_reply(reply_text):
            return await refuse('回覆必須含非空白文字，且不得超過 1,000 字')
        decision = dict(req_id=rid, session=req["content"]["session"], content_sha256=req["content_sha256"],
                        decision="approve" if matched[2] == "a" else "reject", at=at.isoformat(),
                        interaction_id=str(interaction.id), message_id=posted["message_id"], commit_status='needs_review')
        if submitted:
            decision.update(decision='text', reply_text=reply_text)
        elif option:
            decision.update(decision='option' if selected else 'terminal', selection=selected['key'] if selected else None,
                            selection_text=selected['label'] if selected else None)
        with locked(blocking=not text_reply) as held:
            if not held:
                return await refuse('另一個決定正在處理，請稍後再按')
            if not enabled():
                return await refuse("勿擾已關閉")
            if not escalation_ready(req):
                return await refuse('原請求未確認失效，升級尚未完成')
            if opening:
                if (root() / 'decided' / (rid + '.json')).exists():
                    return await refuse('此訊息已處理，請回終端機')
                modal = ReplyModal(text_custom_id(req, 'm'))
            else:
                if not exclusive(root() / "decided" / (rid + ".json"), decision):
                    return await refuse('此訊息已處理，請回終端機' if option else "已決定")
                if option and not text_reply and not selected:
                    defer_request(req)
                fields = dict(decision='text', reply_sha256=digest(reply_text)) if submitted else (
                    dict(decision=decision['decision'], selection=decision['selection']) if option else {})
                journal("audit", dict(event="accepted", req_id=rid, interaction_id=str(interaction.id),
                                      content_sha256=req["content_sha256"], message_id=posted["message_id"], **fields))
                decision['commit_status'] = 'committed'
                save(root() / 'decided' / (rid + '.json'), decision)
                try:
                    save(root() / "deliver-queue" / rid, {})
                except OSError:
                    sender = interaction.followup.send if submitted else interaction.response.send_message
                    await sender('決定已記錄，送達稍後補；請等待 worker 對帳。', ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
                    return True
    except (OSError, ValueError, KeyError, TypeError):
        return await refuse("記錄失敗，決定未生效；請回終端機核對")
    if opening:
        await interaction.response.send_modal(modal)
        return True
    # 決定已持久保存；Discord 更新失敗由 worker 對帳補回，不改寫決定。
    suffix = "\n" + decision_label(decision)
    text = limit_report_text(interaction.message.content, 2000 - len(suffix)) if option or text_reply else interaction.message.content
    edit = interaction.edit_original_response if submitted else interaction.response.edit_message
    await edit(content=text + suffix, view=None, allowed_mentions=discord.AllowedMentions.none())
    posted.update(updated_at=runs.now())
    save(root() / "posted" / (rid + ".json"), posted)
    journal("audit", dict(event="updated", req_id=rid, message_id=posted["message_id"]))
    return True


class DecisionButton(discord.ui.DynamicItem[discord.ui.Button], template=CUSTOM):
    def __init__(self, value, label="決定", style=discord.ButtonStyle.secondary, row=None):
        super().__init__(discord.ui.Button(label=label, custom_id=value, style=style), row=row)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match[0], item.label, item.style)

    async def callback(self, interaction):
        await click(interaction, self.item.custom_id)


class OptionButton(DecisionButton, template=OPTION_CUSTOM):
    pass


class TextButton(DecisionButton, template=TEXT_CUSTOM):
    pass


class ReplyModal(discord.ui.Modal):
    def __init__(self, value):
        super().__init__(title='回覆主控', custom_id=value)
        self.add_item(discord.ui.Label(text='回覆內容', component=discord.ui.TextInput(
            custom_id='reply_text', style=discord.TextStyle.paragraph, required=True, max_length=REPLY_MAX_CHARS)))
        # 統一由 on_interaction 依樣板分派，不註冊會隨重啟消失的 modal callback。
        self.stop()

    async def on_submit(self, interaction):
        await interaction.response.defer()
        text = ''
        try:
            rows = interaction.data['components']
            if len(rows) != 1:
                raise ValueError('文字框欄位數不符')
            field = rows[0]['component'] if rows[0]['type'] == 18 else rows[0]['components'][0]
            if rows[0]['type'] not in (1, 18) or rows[0]['type'] == 1 and len(rows[0]['components']) != 1:
                raise ValueError('文字框元件不符')
            if field['type'] != 4 or field['custom_id'] != 'reply_text':
                raise ValueError('文字欄位不符')
            text = field['value']
        except (KeyError, TypeError, ValueError, IndexError):
            pass  # 共用驗證入口會拒絕空白或不合法的文字。
        return await click(interaction, self.custom_id, reply_text=text)


def view(req, legacy=False, reply=True):
    if req["content"]["terminal_only"]:
        return None
    result = discord.ui.View(timeout=None)
    text_reply = reply and not legacy
    if req['content']['v'] == 2:
        for index, option in enumerate(req['content']['options']):
            label = option['key']
            if label == req['content'].get('recommended_key'):
                label += '（建議）'
            if legacy and 'recommended_key' not in req['content']:
                label = (option['key'] + '：' + option['label'])[:80]
            result.add_item(OptionButton(option_custom_id(req, 'o' + str(index)), label, discord.ButtonStyle.primary, row=index // 5))
        result.add_item(OptionButton(option_custom_id(req, 't'), '回終端機再說', row=len(req['content']['options']) // 5))
        if text_reply and len(req['content']['options']) <= 23:
            result.add_item(TextButton(text_custom_id(req), '輸入回覆', row=(len(req['content']['options']) + 1) // 5))
        return result
    if req['content']['v'] == 1:
        for action, label, style in [("a", "批准", discord.ButtonStyle.success), ("r", "拒絕", discord.ButtonStyle.danger)]:
            result.add_item(DecisionButton(custom_id(req, action), label, discord.ButtonStyle.secondary if legacy else style))
    if text_reply:
        result.add_item(TextButton(text_custom_id(req), '輸入回覆'))
    return result


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.none(), allowed_mentions=discord.AllowedMentions.none())
        self.settings = config()

    async def setup_hook(self):
        self.add_dynamic_items(DecisionButton, OptionButton, TextButton)
        self.worker.start()
        self.heartbeat.start()

    async def on_interaction(self, interaction):
        if interaction.type == discord.InteractionType.modal_submit and MODAL_CUSTOM.fullmatch(interaction.data.get('custom_id', '')):
            await ReplyModal(interaction.data['custom_id']).on_submit(interaction)

    async def destination(self):
        c = self.settings["discord"]
        if c.get("channel_id"):
            channel = await self.fetch_channel(int(c["channel_id"]))
            if str(getattr(channel, "guild", None).id) != c["guild_id"]:
                raise ValueError("設定頻道不屬於設定伺服器")
            return channel
        return await (await self.fetch_user(int(c["user_id"]))).create_dm()

    @tasks.loop(seconds=5)
    async def worker(self):
        await self.wait_until_ready()
        try:
            expire_requests()
            escalate_requests()
            destination = await self.destination()
            # 關閉後只清除舊按鈕；不發送新請求。off 等待此對帳至多 60 秒。
            for path in (root() / "decided").glob("*.json"):
                try:
                    decided = read(path)
                    req = request(path.stem)
                    if decided.get('content_sha256') != req['content_sha256'] or decided.get('session') != req['content']['session']:
                        continue
                    if not committed(decided):
                        continue
                    item = root() / 'items' / req['content']['session'] / path.name
                    trigger = root() / 'deliver-queue' / path.stem
                    if should_enqueue(req, decided['decision']) and not any(p.exists() for p in (trigger, root() / 'failed' / path.stem, item, item.parent / 'done' / item.name)):
                        save(trigger, {})
                    posted_path = root() / "posted" / path.name
                    posted = read(posted_path, {})
                    if posted and not posted.get("updated_at"):
                        message = await destination.fetch_message(int(posted["message_id"]))
                        await message.edit(content=render(req, suffix="\n" + decision_label(decided)),
                                           view=None, allowed_mentions=discord.AllowedMentions.none())
                        posted.update(updated_at=runs.now())
                        save(posted_path, posted)
                        journal("audit", dict(event="updated", req_id=path.stem, message_id=posted["message_id"]))
                except (OSError, ValueError, KeyError, TypeError, discord.DiscordException) as error:
                    journal("audit", dict(event="reconcile_error", error=type(error).__name__, item=path.stem))
            for path in sorted((root() / "outbox").glob("*.json")):
                try:
                    entry = read(path)
                    if not enabled() and not entry.get('mode_change'):
                        continue
                    if entry["kind"] == "request":
                        rid = valid_id(entry["req_id"])
                        req = request(rid)
                        if not escalation_ready(req):
                            continue
                        posted_path = root() / "posted" / (rid + ".json")
                        if posted_path.exists() or (root() / "decided" / (rid + ".json")).exists():
                            path.unlink()
                            continue
                        if not route_allowed(req["content"], self.settings):
                            journal("audit", dict(event="route_rejected", req_id=rid))
                            continue
                        if not should_push(req['content']['level']):
                            if req['content']['level'] == 'yellow':
                                defer_request(req)
                            path.unlink()
                            continue
                        if runs.stamp(req["content"]["expires_at"]) <= dt.datetime.now(runs.UTC):
                            continue
                        level = req["content"]["level"]
                        if not push_budget(level, self.settings):
                            continue
                        prefix = f'<@{self.settings["discord"]["user_id"]}>\n' if level in self.settings["discord"].get("mention_levels", []) else ""
                        text = render(req, prefix=prefix)
                        if (root() / "sending" / (rid + ".json")).exists():
                            continue  # 健康檢查會回報；不猜測重送，也不擋住其他事件。
                        # 送出前記 sending。若送出後、保存前程序中止，禁止猜測重送，交終端機查核。
                        save(root() / "sending" / (rid + ".json"), dict(at=runs.now()))
                        buttons = view(req)
                        message = await destination.send(text, view=buttons, allowed_mentions=mentions(self.settings, level))
                        save(posted_path, dict(status="posted", message_id=str(message.id), channel_id=str(message.channel.id),
                                               text_sha256=text_hash(text), components_sha256=components_hash(buttons.to_components() if buttons else []), at=runs.now()))
                        (root() / "sending" / (rid + ".json")).unlink()
                        journal("audit", dict(event="posted", req_id=rid, message_id=str(message.id)))
                    elif entry["kind"] in {"summary", "system", "notification"}:
                        level = entry.get("level", "green")
                        if entry['kind'] == 'system' and entry.get('notification_id') and read(
                                root() / 'posted' / (valid_id(entry['notification_id']) + '.json'), {}).get('status') == 'posted':
                            path.unlink()
                            continue
                        if entry['kind'] == 'notification' and any(row.get('event') == 'posted' and row.get('item') == path.stem for row in rows('audit')):
                            path.unlink()
                            continue
                        if entry['kind'] == 'notification' and not route_allowed(entry, self.settings):
                            journal('audit', dict(event='route_rejected', item=path.stem))
                            continue
                        if not entry.get('mode_change') and not should_push(level):
                            if entry['kind'] == 'notification' and level == 'yellow':
                                defer_item(entry['notification_id'], entry['session'], entry['text'], entry['at'])
                            path.unlink()
                            continue
                        if not push_budget(level, self.settings):
                            continue
                        prefix = f'<@{self.settings["discord"]["user_id"]}>\n' if level in self.settings["discord"].get("mention_levels", []) else ""
                        sending = root() / 'sending' / path.name
                        text = prefix + entry['text']
                        rejected = root() / 'rejected' / path.name
                        rejection = read(rejected, {}) if entry.get('mode_change') else {}
                        if rejection and sending.exists() and rejection.get('sending') == read(sending):
                            sending.unlink()
                        if sending.exists():
                            continue
                        if rejection:
                            if rejection.get('payload_sha256') == text_hash(text):
                                # 內容錯誤要等修正；權限等問題最多每分鐘重試一次。
                                if rejection.get('status') in {400, 413, 422} or not rejection.get('at') or (dt.datetime.now(runs.UTC) - runs.stamp(rejection['at'])).total_seconds() < 60:
                                    continue
                            rejected.unlink()
                        reply_req = notification_request(entry, path.stem, self.settings) if level in {'yellow', 'red'} and entry['kind'] != 'summary' and not entry.get('mode_change') else None
                        save(sending, dict(at=runs.now()))
                        if entry['kind'] == 'notification':
                            text = limit_report_text(text)
                        buttons = view(reply_req) if reply_req else None
                        try:
                            message = await destination.send(text, view=buttons, allowed_mentions=mentions(self.settings, level))
                        except discord.HTTPException as error:
                            if entry.get('mode_change') and error.status in {400, 401, 403, 404, 405, 413, 422, 429}:
                                save(rejected, dict(payload_sha256=text_hash(text), sending=read(sending), status=error.status, at=runs.now()))
                                sending.unlink()
                                journal('audit', dict(event='mode_rejected', item=path.stem, status=error.status))
                            raise
                        if reply_req:
                            save(root() / 'posted' / (reply_req['content']['req_id'] + '.json'), dict(status='posted',
                                 message_id=str(message.id), channel_id=str(message.channel.id), text_sha256=text_hash(text),
                                 components_sha256=components_hash(buttons.to_components()), at=runs.now()))
                        if entry.get('mode_change'):
                            save(root() / 'posted' / (valid_id(entry['notification_id']) + '.json'), dict(status='posted',
                                 message_id=str(message.id), channel_id=str(message.channel.id), at=runs.now(), updated_at=runs.now()))
                        journal('audit', dict(event='posted', item=path.stem))
                        if entry["kind"] == "summary":
                            summary_path = root() / "summaries" / (entry["day"] + ".json")
                            summary = read(summary_path)
                            summary["sent_at"] = runs.now()
                            save(summary_path, summary)
                        # 先移除待送，再清 sending；中途停止不能把同一行再送一次。
                        path.unlink()
                        sending.unlink()
                        continue
                    else:
                        raise ValueError("未知 outbox 類型")
                    path.unlink()
                except (OSError, ValueError, KeyError, TypeError, discord.DiscordException) as error:
                    journal("audit", dict(event="outbox_error", error=type(error).__name__, item=path.stem))
        except (OSError, ValueError, KeyError, TypeError, discord.DiscordException) as error:
            journal("audit", dict(event="worker_error", error=type(error).__name__))
            logging.warning("勿擾發送或更新失敗（%s）；查 audit 與終端機健康報告", type(error).__name__)

    @tasks.loop(seconds=60)
    async def heartbeat(self):
        ensure_mode_start_notice()
        expire_mode_notice()
        if not enabled():
            return
        save(root() / "bot-heartbeat.json", dict(at=runs.now(), connected=self.is_ready(), latency=self.latency if self.is_ready() else None))
        heartbeat = read(root() / "timer-heartbeat.json", {})
        stale = not heartbeat or (dt.datetime.now(runs.UTC) - runs.stamp(heartbeat["at"])).total_seconds() > 4200
        incident = root() / "incidents" / "timer.json"
        if stale:
            system_event('timer', '🔴 勿擾系統：timer 心跳超過 70 分鐘，請回終端機檢查')
        elif not stale:
            incident.unlink(missing_ok=True)


def main():
    try:
        # fd 0 是 stdin；這個 context 會關閉底層描述元。
        with open(0, encoding="utf-8") as stream:
            token = stream.read().strip()
        if not token or len(token.splitlines()) != 1:
            raise ValueError("bot 憑證必須是單行非空值")
        # Intents.none() 的 gateway 按鈕接收須由 Lead 真實實測；若未收到，查 audit，不能當批准。
        Bot().run(token, log_handler=None)
    except (OSError, ValueError, discord.DiscordException) as error:
        logging.error("勿擾 bot 無法啟動（%s）；檢查 stdin 憑證、gateway、Intents.none() 與頻道權限", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    raise SystemExit(main())
