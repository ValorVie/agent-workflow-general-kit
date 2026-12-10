"""整段回報的離線契約；沿用臨時登記簿與假的 Discord 發送端。"""
import unittest
from unittest.mock import AsyncMock, patch

import notify_fixes_selftest as fixtures

dnd, bot, SID = fixtures.dnd, fixtures.bot, fixtures.SID


class Blocks(unittest.TestCase):
    setUp = fixtures.Fixes.setUp
    reply = fixtures.Fixes.reply
    issued = fixtures.Fixes.issued
    worker = fixtures.Fixes.worker
    interaction = fixtures.Fixes.interaction
    click = fixtures.Fixes.click

    def line(self, color='🟡', task='task-1'):
        return color + f' [01:23] {task}（回報）｜舊→新｜下一步｜要你：處理'

    def notifications(self):
        return [dnd.read(p)['text'] for p in (dnd.root() / 'outbox').glob('report-*.json')]

    def test_each_report_keeps_own_paragraphs_and_removes_trailing_blanks(self):
        first = self.line() + '\n第一段\n\n  第二段保留縮排'
        second = self.line('🔴', 'task-2') + '\n另一件的說明'
        dnd.report_lines(SID, '前言不推\n' + first + '\n\n' + second + '\n\n  \n')
        self.assertCountEqual(self.notifications(), [first, second])

    def test_fenced_and_quoted_headers_are_body_not_boundaries(self):
        for index, fence in enumerate(('```', '~~~~')):
            line = self.line(task=f'task-{index}')
            body = '\n'.join([line, fence + 'text', self.line('🔴'), '內容', fence,
                              '> ' + self.line('🔴'), '尾段'])
            dnd.report_lines(SID, body)
            self.assertIn(body, self.notifications())
        self.assertEqual(len(self.notifications()), 2)

    def test_sensitive_notification_is_sent_verbatim(self):
        samples = ('password=synthetic-only', 'a@example.invalid', '192.0.2.1',
                   '-----BEGIN PRIVATE KEY-----', 'mfa.' + 'a' * 25, '@everyone @here <@999>')
        expected = []
        for index, sample in enumerate(samples):
            line = self.line(task=f'task-{index}-{sample}')
            body = line + '\n' + sample
            expected.append(body)
            dnd.report_lines(SID, body)
            self.assertIn(body, self.notifications())
        channel = self.worker()
        self.assertEqual(channel.send.await_count, len(samples))
        self.assertCountEqual([call.args[0] for call in channel.send.await_args_list], expected)
        for call in channel.send.await_args_list:
            self.assertFalse(call.kwargs['allowed_mentions'].everyone)
            self.assertFalse(call.kwargs['allowed_mentions'].roles)
            self.assertFalse(call.kwargs['allowed_mentions'].users)

    def test_sensitive_tail_keeps_body_until_existing_line_truncation(self):
        line = self.line()
        body = line + '\n' + '一般說明\n' * 600 + 'password=synthetic-tail'
        dnd.report_lines(SID, body)
        self.assertEqual(self.notifications(), [body])
        sent = self.worker().send.await_args.args[0]
        self.assertEqual(sent, dnd.limit_report_text(body))
        self.assertIn('一般說明', sent)
        self.assertTrue(sent.endswith('…（其餘內容在終端機）'))

    def test_body_changes_do_not_resend_plain_or_choice_report(self):
        line = self.line()
        dnd.report_lines(SID, line + '\n原說明')
        dnd.report_lines(SID, line + '\n新說明')
        self.assertEqual(self.notifications(), [line + '\n原說明'])
        req = self.issued(self.reply() + '\n原補充')
        dnd.report_lines(SID, self.reply() + '\n新補充')
        self.assertEqual(len(list((dnd.root() / 'requests').glob('*.json'))), 1)
        self.assertIn('原補充', bot.render(req))
        self.assertNotIn('新補充', bot.render(req))

    def test_choice_body_does_not_change_line_validation_or_option_format(self):
        text = self.reply() + '\n\n補充原因\n```text\n保留換行\n```'
        req = self.issued(text)
        self.assertEqual(req['content']['context'], text.splitlines()[0])
        self.assertEqual(set(req['content']), set(dnd.OPTION_KEYS))
        self.assertEqual(req['content']['reply_sha256'], dnd.policy.digest(text))
        self.assertIn('\n'.join(text.splitlines()[1:]), bot.render(req))
        self.assertTrue(self.click(req, 'o0')[0])

    def test_sensitive_choice_body_and_labels_are_sent_and_clicked_verbatim(self):
        text = self.reply().replace('先做離線驗證', 'password=synthetic-option') + '\na@example.invalid 192.0.2.1'
        req = self.issued(text)
        sent = self.worker().send.await_args.args[0]
        self.assertEqual(sent, bot.render(req))
        self.assertIn('a：password=synthetic-option', sent)
        self.assertIn('a@example.invalid 192.0.2.1', sent)
        accepted, interaction = self.click(req, 'o0')
        self.assertTrue(accepted)
        self.assertEqual(interaction.response.edited[-1]['content'], sent + '\n✅ 已選 a')
        decision = dnd.read(dnd.root() / 'decided' / (req['content']['req_id'] + '.json'))
        self.assertEqual(decision['selection_text'], 'password=synthetic-option')

    def test_sensitive_approval_fields_are_sent_verbatim(self):
        data = dict(self.data, context='password=synthetic-context', title='192.0.2.1',
                    recommendation='a@example.invalid')
        req = dnd.request(dnd.ask(SID, data)['req_id'])
        sent = self.worker().send.await_args.args[0]
        self.assertEqual(sent, bot.render(req))
        for value in ('password=synthetic-context', '192.0.2.1', 'a@example.invalid'):
            self.assertIn(value, sent)

    def test_truncation_preserves_whole_lines_and_exact_limit(self):
        note = '…（其餘內容在終端機）'
        self.assertEqual(dnd.limit_report_text('甲' * 2000), '甲' * 2000)
        self.assertEqual(dnd.limit_report_text('甲' * 2001), note)
        head = '甲' * (2000 - len(note) - 1)
        self.assertEqual(dnd.limit_report_text(head + '\n乙乙'), head + '\n乙乙')
        result = dnd.limit_report_text(head + '\n' + '乙' * 100)
        self.assertEqual(result, head + '\n' + note)
        self.assertEqual(len(result), 2000)
        self.assertEqual(dnd.limit_report_text(head + '甲\n' + '乙' * 100), note)

    def test_worker_plain_limit_counts_mention_and_does_not_split(self):
        self.c['discord']['mention_levels'] = ['yellow']
        self.c['discord']['user_id'] = '123456789012345678'
        prefix = '<@123456789012345678>\n'
        body = self.line() + '\n' + '一行完整說明\n' * 500
        dnd.report_lines(SID, body)
        channel = self.worker()
        channel.send.assert_awaited_once()
        text = channel.send.await_args.args[0]
        self.assertTrue(text.startswith(prefix + self.line() + '\n'))
        self.assertTrue(text.endswith('…（其餘內容在終端機）'))
        self.assertLessEqual(len(text), 2000)
        self.assertTrue(all(row in body.splitlines() for row in text.splitlines()[1:-1]))

    def test_worker_choice_limit_counts_options_and_mention_and_click_still_works(self):
        self.c['discord']['mention_levels'] = ['yellow']
        req = self.issued(self.reply() + '\n' + '一行完整補充\n' * 500)
        channel = self.worker()
        channel.send.assert_awaited_once()
        text = channel.send.await_args.args[0]
        self.assertTrue(text.startswith('<@123>\n' + self.reply().splitlines()[0] + '\n按鈕對應下列選項\n'))
        self.assertLessEqual(len(text), 2000)
        self.assertTrue(text.endswith('…（其餘內容在終端機）'))
        self.assertEqual(len(channel.send.await_args.kwargs['view'].children), 4)
        interaction = self.interaction(req)
        interaction.message.content = text
        posted = dnd.read(dnd.root() / 'posted' / (req['content']['req_id'] + '.json'))
        posted['text_sha256'] = bot.text_hash(text)
        dnd.save(dnd.root() / 'posted' / (req['content']['req_id'] + '.json'), posted)
        self.assertTrue(self.click(req, 'o0', interaction)[0])
        edited = interaction.response.edited[-1]['content']
        self.assertLessEqual(len(edited), 2000)
        self.assertTrue(edited.endswith('✅ 已選 a'))

    def test_untruncated_choice_total_includes_canonical_options(self):
        self.c['discord']['mention_levels'] = ['yellow']
        req = self.issued(self.reply() + '\n補充原因')
        channel = self.worker()
        text = channel.send.await_args.args[0]
        self.assertEqual(text, '<@123>\n' + bot.render(req))
        self.assertIn('按鈕對應下列選項\na：先做離線驗證\nb：等回終端機再安排', text)
        self.assertIn('補充原因', text)
        self.assertLessEqual(len(text), 2000)

    def test_forwarded_and_deferred_reports_keep_the_safe_block(self):
        body = self.line() + '\n需要留給主控的說明'
        with patch.object(dnd, 'source', return_value=('source', False)), patch.object(dnd, 'notify'):
            dnd.report_lines(SID, body)
        forwarded = next((dnd.root() / 'items' / SID).glob('*.json'))
        self.assertEqual(dnd.read(forwarded)['data']['text'], body)
        state = dnd.state()
        state['mode'] = 'dnd'
        dnd.save(dnd.root() / 'state.json', state)
        body = body.replace('task-1', 'task-2')
        dnd.report_lines(SID, body)
        deferred = next((dnd.root() / 'backlog').glob('*.json'))
        self.assertEqual(dnd.read(deferred)['text'], body)

    def test_render_reserves_prefix_and_decision_suffix_at_exact_boundary(self):
        req = self.issued()
        note = '…（其餘內容在終端機）'
        first = req['content']['context']
        # 讓正文截斷後剛好 2000 字元，提及與決定文字都必須另留空間。
        display_prefix = first + '\n按鈕對應下列選項\na：先做離線驗證\nb：等回終端機再安排\n\n'
        req['report_text'] = first + '\n' + '甲' * (2000 - len(display_prefix) - len(note) - 1) + '\n' + '乙' * 100
        self.assertEqual(len(bot.render(req)), 2000)
        for prefix, suffix in (('<@123>\n', ''), ('', '\n✅ 已選 a')):
            text = bot.render(req, prefix=prefix, suffix=suffix)
            self.assertLessEqual(len(text), 2000)
            self.assertTrue(text.startswith(prefix + first))
            self.assertTrue(text.endswith(note + suffix))

    def test_old_choice_without_display_metadata_keeps_original_render(self):
        req = self.issued()
        req.pop('report_text', None)
        text = bot.render(req)
        self.assertTrue(text.startswith(req['content']['context'] + '\n按鈕對應下列選項\na：先做離線驗證'))
        self.assertTrue(self.click(req, 'o1')[0])

    def test_green_header_ends_previous_block_without_being_pushed(self):
        first = self.line() + '\n待決說明'
        dnd.report_lines(SID, first + '\n' + self.line('🟢', 'done') + '\n已完成說明')
        self.assertEqual(self.notifications(), [first])

    def test_worker_reconciles_sensitive_long_choice_after_display_edit_fails(self):
        req = self.issued(self.reply() + '\npassword=synthetic-rewrite\n' + '一行完整補充\n' * 500)
        interaction = self.interaction(req)
        with patch.object(interaction.response, 'edit_message', AsyncMock(side_effect=OSError('synthetic edit failure'))):
            with self.assertRaises(OSError):
                self.click(req, 'o1', interaction)
        channel = self.worker()
        edited = channel.fetch_message.return_value.edit.await_args.kwargs['content']
        self.assertIn('password=synthetic-rewrite', edited)
        self.assertLessEqual(len(edited), 2000)
        self.assertTrue(edited.endswith('✅ 已選 b'))

    def test_render_keeps_sensitive_display_metadata_until_line_truncation(self):
        req = self.issued()
        req['report_text'] = self.reply() + '\npassword=synthetic-head\n' + '正常說明\n' * 500 + 'password=synthetic-tail'
        text = bot.render(req, suffix='\n✅ 已選 a')
        self.assertIn('password=synthetic-head', text)
        self.assertNotIn('password=synthetic-tail', text)
        self.assertLessEqual(len(text), 2000)
        self.assertTrue(text.endswith('…（其餘內容在終端機）\n✅ 已選 a'))


if __name__ == '__main__':
    unittest.main()
