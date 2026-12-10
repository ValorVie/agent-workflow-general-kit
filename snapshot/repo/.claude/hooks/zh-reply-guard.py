"""Stop hook：主 session 的回覆以英文為主時擋下，要求改用繁體中文重寫；任何錯誤都放行。

使用者 2026-11-14 要求從根本避免回覆變成英文。
記憶規則擋不住語言漂移，所以在送出前檢查。
"""
import json
import re
import sys

# ponytail: 用「中日韓字數」對「英文單字數」的比例判斷，不做語言辨識；
# 程式碼、路徑、網址、識別字先去掉。上限：中英各半的回覆可能放行，夠用再說。
CODE = re.compile(r'```.*?```|`[^`\n]*`', re.S)
NOISE = re.compile(r'https?://\S+|[\w./~-]*/[\w./-]+|\b[\w-]+\.[a-z]{2,4}\b|\b[a-z]+[-_][\w-]+\b|\b[0-9a-f]{7,}\b')
CJK = re.compile(r'[㐀-鿿]')
WORD = re.compile(r'\b[A-Za-z]{2,}\b')
MIN_WORDS = 25        # 英文單字少於這個數，不管（短句、純識別字）
MAX_WORD_SHARE = 0.5  # 英文單字數 ÷（英文單字數＋中文字數）超過這個值就擋


def english_heavy(text: str) -> bool:
    body = NOISE.sub(' ', CODE.sub(' ', text))
    words = len(WORD.findall(body))
    if words < MIN_WORDS:
        return False
    return words / (words + len(CJK.findall(body))) > MAX_WORD_SHARE


def main():
    try:
        payload = json.load(sys.stdin)
        if payload.get('hook_event_name') != 'Stop' or payload.get('agent_id') or payload.get('stop_hook_active'):
            return
        text = payload.get('last_assistant_message')
        if isinstance(text, str) and english_heavy(text):
            print(json.dumps(dict(decision='block', reason='這則回覆主要是英文。使用者規則：一律用繁體中文回覆。請用繁體中文重寫整則回覆，識別字、路徑、命令保留原文。'), ensure_ascii=False))
    except Exception:  # noqa: BLE001
        return


def self_test():
    en = ('Both alerts came from the same scanner, and the ban is already in place. '
          'Nothing needs a decision from you right now. The next wake-up is at 16:02 and the listener is re-hung. ' * 2)
    zh = '這次叫醒時收件匣沒有新事項，下一次單次叫醒排在 16:02。目前沒有要你決定的事。'
    mixed = ('🟢 [12:18] 設定檢查多了一條｜已上線｜要你：不用\n- `example-client1`、`tool` 讀 '
             '`path=section/a*`、`section/b` 會提醒；merge 0a1b2c3d，紀錄 docs/records/example-task-1/deploy.md。')
    ids = 'ok example-task-2 docs/records/x.md `example_tool.py add --days 7` 198.51.100.25 ban-label-example'
    assert english_heavy(en)
    assert not english_heavy(zh)
    assert not english_heavy(mixed)
    assert not english_heavy(ids)
    print('self-test ok')


if __name__ == '__main__':
    self_test() if sys.argv[1:] == ['--self-test'] else main()
