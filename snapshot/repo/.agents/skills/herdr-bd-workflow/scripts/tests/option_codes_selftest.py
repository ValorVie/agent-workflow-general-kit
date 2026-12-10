"""選項代號顯示、建議欄位與舊訊息相容性；全部使用臨時登記簿。"""
import copy
import unittest

import report_options_selftest as fixtures

dnd, bot, SID = fixtures.dnd, fixtures.bot, fixtures.SID


class Codes(unittest.TestCase):
    setUp = fixtures.Options.setUp
    reply = fixtures.Options.reply
    issued = fixtures.Options.issued
    interaction = fixtures.Options.interaction
    click = fixtures.Options.click

    def labels(self, req, legacy=False):
        return [button['label'] for row in bot.view(req, legacy=legacy).to_components() for button in row['components']]

    def test_recommendation_from_prompt_or_bold_marker(self):
        prompt = self.reply().splitlines()[0].removesuffix('，建議 a')
        for text, expected in ((self.reply(), 'a'), (self.reply().replace('建議 a', '建議 b'), 'b'),
                               (self.reply().replace('，建議 a', ''), None),
                               (prompt + '\n- **a：先做離線驗證** ← 建議\n- **b：等回終端機再安排**', 'a'),
                               (prompt + '\n- **a：先做離線驗證**\n- **b：等回終端機再安排 ← 建議**', 'b')):
            with self.subTest(text=text):
                self.assertEqual(dnd.report_options(text)['recommended_key'], expected)

    def test_labels_only_codes_and_recommendation(self):
        req = self.issued()
        self.assertEqual(self.labels(req), ['a（建議）', 'b', '回終端機再說', '輸入回覆'])
        self.assertEqual(self.labels(req, legacy=True), self.labels(req)[:-1])
        self.assertEqual(req['content']['recommended_key'], 'a')
        self.assertEqual(set(req['content']), set(dnd.OPTION_KEYS))
        self.assertEqual(dnd.request(req['content']['req_id']), req)

    def test_no_recommendation_uses_plain_codes(self):
        req = self.issued(self.reply().replace('，建議 a', ''))
        self.assertIsNone(req['content']['recommended_key'])
        self.assertEqual(self.labels(req), ['a', 'b', '回終端機再說', '輸入回覆'])

    def test_full_labels_precede_long_explanation_even_when_definitions_are_before_report(self):
        prompt = self.reply().splitlines()[0]
        a, b = '甲' * 600, '乙' * 600
        req = self.issued('a. ' + a + '\nb. ' + b + '\n' + prompt + '\n' + '完整補充說明\n' * 500)
        text = bot.render(req)
        choices = '按鈕對應下列選項\na：' + a + '\nb：' + b
        self.assertIn(choices, text)
        self.assertLess(text.index(choices), text.index('完整補充說明'))
        self.assertLessEqual(len(text), 2000)
        self.assertTrue(text.endswith('…（其餘內容在終端機）'))
        self.assertEqual(self.labels(req), ['a（建議）', 'b', '回終端機再說', '輸入回覆'])

    def test_recommendation_is_hash_bound_and_custom_id_format_unchanged(self):
        req = self.issued()
        content = req['content']
        original_hash = req['content_sha256']
        self.assertEqual(original_hash, dnd.policy.digest(content))
        self.assertEqual(bot.option_custom_id(req, 'o0'), f'dnd2:{content["req_id"]}:o0:{original_hash[:16]}')
        changed = copy.deepcopy(req)
        changed['content']['recommended_key'] = 'b'
        self.assertNotEqual(dnd.policy.digest(changed['content']), original_hash)
        path = dnd.root() / 'requests' / (content['req_id'] + '.json')
        dnd.save(path, changed)
        with self.assertRaises(ValueError):
            dnd.request(content['req_id'])
        dnd.save(path, req)
        accepted, interaction = self.click(req, 'o0')
        self.assertTrue(accepted)
        self.assertTrue(interaction.response.edited[-1]['content'].endswith('✅ 已選 a'))
        self.assertEqual(dnd.read(dnd.root() / 'decided' / path.name)['selection_text'], content['options'][0]['label'])

    def test_invalid_recommendations_rejected_even_with_recomputed_hash(self):
        req = self.issued()
        path = dnd.root() / 'requests' / (req['content']['req_id'] + '.json')
        for value in ('z', '', 1, [], {}):
            with self.subTest(value=value):
                changed = copy.deepcopy(req)
                changed['content']['recommended_key'] = value
                changed['content_sha256'] = dnd.policy.digest(changed['content'])
                dnd.save(path, changed)
                with self.assertRaises(ValueError):
                    dnd.request(path.stem)

    def legacy_request(self):
        req = self.issued()
        req['content'].pop('recommended_key', None)
        req['content_sha256'] = dnd.policy.digest(req['content'])
        dnd.save(dnd.root() / 'requests' / (req['content']['req_id'] + '.json'), req)
        return req

    def test_old_request_without_field_displays_codes_and_accepts_new_buttons(self):
        req = self.legacy_request()
        self.assertEqual(dnd.request(req['content']['req_id']), req)
        self.assertEqual(self.labels(req), ['a', 'b', '回終端機再說', '輸入回覆'])
        self.assertIn('按鈕對應下列選項\na：先做離線驗證\nb：等回終端機再安排', bot.render(req))
        self.assertTrue(self.click(req, 'o1')[0])

    def test_already_posted_legacy_full_label_buttons_still_validate(self):
        req = self.legacy_request()
        interaction = self.interaction(req)
        components = bot.view(req, legacy=True).to_components()
        self.assertEqual([button['label'] for row in components for button in row['components']],
                         ['a：先做離線驗證', 'b：等回終端機再安排', '回終端機再說'])
        interaction.message.components = components
        interaction.message.content = interaction.message.content.replace('按鈕對應下列選項\n', '')
        path = dnd.root() / 'posted' / (req['content']['req_id'] + '.json')
        posted = dnd.read(path)
        posted.update(text_sha256=bot.text_hash(interaction.message.content), components_sha256=bot.components_hash(components))
        dnd.save(path, posted)
        self.assertTrue(self.click(req, 'o0', interaction)[0])

    def test_old_legacy_long_labels_keep_existing_eighty_character_cut(self):
        prompt = self.reply().splitlines()[0]
        req = self.issued(prompt + '\na. ' + '甲' * 600 + '\nb. ' + '乙' * 600)
        req['content'].pop('recommended_key', None)
        self.assertEqual(self.labels(req, legacy=True)[:2], [('a：' + '甲' * 600)[:80], ('b：' + '乙' * 600)[:80]])


if __name__ == '__main__':
    unittest.main()
