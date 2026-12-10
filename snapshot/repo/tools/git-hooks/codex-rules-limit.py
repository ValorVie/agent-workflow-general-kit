#!/usr/bin/env python3
"""讓 Codex 讀到完整的 AGENTS.md。

Codex 讀專案規則檔有位元組上限：`.codex/config.toml` 最上層的 project_doc_max_bytes，
沒寫時是 32,768。超過的部分直接截掉，不報錯。這支在提交前拿 AGENTS.md 的大小比這個
上限：超過就擋下，到九成先提醒。

出處是 Codex 0.174.0 的實測，紀錄與腳本在 docs/records/acme-arch-djasj/：檔案剛好等於
上限時讀得完，多 1 byte 就被截；上限 0 是完全不讀；這個鍵的值寫錯或設定檔語法錯時，
Codex 自己會報錯、起不來，所以那種情況這支只說原因、不擋。

用法（在 repo 根目錄，任何帳號，只讀不寫）：
  uv run --python 3.14 --no-project python tools/git-hooks/codex-rules-limit.py           檢查工作目錄
  uv run --python 3.14 --no-project python tools/git-hooks/codex-rules-limit.py --staged  提交前檢查暫存區

結束碼：0 沒超過，到九成時印一行提醒；42 超過上限，要處理。其他結束碼代表沒有完成
檢查，例如設定檔讀不懂，提交 hook 只提醒、不擋。

合併與 cherry-pick 不跑 pre-commit，兩個各自沒超過的提交合起來可能超過。所以 hook 在
「上一個提交改過這兩個檔」時也會跑這支：超過而這次提交沒有改它們，就印警告、結束碼 0。

ponytail: 只算根目錄的 AGENTS.md。Codex 從子目錄啟動時，根目錄到那個子目錄沿路的
AGENTS.md 合起來算同一個上限、根目錄的先讀；要保護子目錄那幾份，改成把沿路的檔加總。
"""
import subprocess
import sys
import tomllib
from pathlib import Path

DEFAULT_LIMIT = 32_768  # Codex 沒寫 project_doc_max_bytes 時用的值
WARN_TENTHS = 9  # 到上限的十分之幾開始提醒
SOURCE, CONFIG, KEY = "AGENTS.md", ".codex/config.toml", "project_doc_max_bytes"
NEEDS_ACTION = 42


def configured_limit(config):
    """.codex/config.toml 的內容，沒有這個檔給 None → 設定檔寫的上限；沒寫回 None。"""
    value = tomllib.loads(config.decode()).get(KEY) if config is not None else None
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError(f"{KEY} 不是 0 以上的整數")  # 不印出值：填錯的可能是別的東西
    return value


def verdict(size, configured):
    """AGENTS.md 的大小與設定檔寫的上限 → (要不要擋, 給提交的人看的訊息或 None)。"""
    limit = DEFAULT_LIMIT if configured is None else configured
    if size > limit:
        fix = (
            f"{CONFIG} 沒有 {KEY} 這一行，所以是 Codex 的預設值。主線有這一行：這個分支沒有就先把主線合進來，被拿掉了就放回去。"
            if configured is None
            else "先精簡 AGENTS.md，CLAUDE.md 要跟著改。這個上限是使用者定的，要調高先問使用者。"
        )
        return True, (
            f"AGENTS.md 有 {size:,} bytes，超過 Codex 讀專案規則檔的上限 {limit:,}，多 {size - limit:,} bytes。"
            f"超過的部分 Codex 代理讀不到，也不會報錯。{fix}"
        )
    # 空檔不提醒；少了 size 這個條件，上限 0 而且空檔時下面算百分比會除以零
    if size and size * 10 >= limit * WARN_TENTHS:
        return False, (
            f"提醒：AGENTS.md 有 {size:,} bytes，已到 Codex 讀取上限 {limit:,} 的 {size * 100 // limit}%，"
            f"離上限還剩 {limit - size:,} bytes，超過就會被截掉。加新條文前先精簡。"
        )
    return False, None


def staged(name):
    """暫存區裡這個檔的內容；不在暫存區回 None。git 自己出錯就丟例外。"""
    listed = subprocess.run(["git", "ls-files", "--stage", "--", name], capture_output=True, check=True)
    if not listed.stdout.strip():
        return None
    return subprocess.run(["git", "show", f":{name}"], capture_output=True, check=True).stdout


def working(name):
    """工作目錄裡這個檔的內容；沒有這個檔回 None。"""
    return Path(name).read_bytes() if Path(name).is_file() else None


def main(argv):
    read = staged if "--staged" in argv else working
    source, config = read(SOURCE), read(CONFIG)
    if source is None:
        return 0
    try:
        blocked, message = verdict(len(source), configured_limit(config))
    except ValueError as error:  # 包含 TOML 語法錯與不是 UTF-8
        print(f"算不出 Codex 的讀取上限，沒有檢查 AGENTS.md 的大小：{CONFIG} 讀不懂（{error}）", file=sys.stderr)
        return 2
    # 這次提交沒有改這兩個檔：超過是先前沒經過這項檢查的提交帶進來的，例如合併與 cherry-pick 不跑 pre-commit。
    # 出聲但不擋，下一次提交多半是不相干的人。
    if "--staged" in argv and subprocess.run(["git", "diff", "--cached", "--quiet", "--", SOURCE, CONFIG], capture_output=True).returncode == 0:
        if blocked:
            print(f"警告：這次提交沒有改 AGENTS.md 或上限，所以不擋；超過是先前的提交帶進來的，多半是合併。請現在處理，或告訴主控。{message}", file=sys.stderr)
        return 0
    if message:
        print(message, file=sys.stderr)
    return NEEDS_ACTION if blocked else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
