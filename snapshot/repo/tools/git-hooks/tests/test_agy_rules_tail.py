#!/usr/bin/env python3
"""agy-rules-tail.py 的自測。

用法：uv run --python 3.14 --no-project python tools/git-hooks/tests/test_agy_rules_tail.py
"""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("tail", Path(__file__).resolve().parents[1] / "agy-rules-tail.py")
tail = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tail)

line = "規則一行\n".encode()  # 13 bytes
small = line * 10
assert tail.expected(small) == tail.HEADER, "沒超過上限時 GEMINI.md 只有檔頭"

big = line * 3000  # 39,000 bytes
out = tail.expected(big)
kept = big[: len(big) - (len(out) - len(tail.HEADER))]
assert kept + out[len(tail.HEADER):] == big, "前段加後段要等於全文"
assert len(kept) <= tail.LIMIT and kept.endswith(line[:-1]) is False and kept.count(b"\n") == len(kept) // len(line), "在行尾截，而且前段不超過上限"
assert len(big) - len(kept) - (len(out) - len(tail.HEADER)) == 0

exact = b"a" * (tail.LIMIT - 1) + b"\n"
assert tail.expected(exact) == tail.HEADER, "剛好等於上限不算超過"

for bad, why in ((line * 6000, "後段超過上限要報錯"), (line * 3 + "見 @[規則](docs/x.md)\n".encode(), "用了展開式引用要報錯")):
    try:
        tail.expected(bad)
    except tail.Unsupported:
        pass
    else:
        raise AssertionError(why)
assert tail.expected(line + "先確認 @docs/example.md 文件\n".encode()) == tail.HEADER, "沒有方括號的 @ 寫法不算引用"
print("全部通過")
