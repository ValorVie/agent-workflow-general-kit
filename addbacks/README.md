# 啟用選用組時要加回的段落

通用版的 `snapshot/` 為了讓核心單獨能用，從來源的幾個檔拿掉了屬於選用組的段落。這個目錄把每一段原樣存成 patch，啟用那一組時照著加回目標專案。拿掉了什麼、為什麼，記在 `NOT-VERBATIM.tsv`。

## 每個 patch 加回什麼

| patch | 選用組 | 目標專案的檔 | 加回的內容 |
|---|---|---|---|
| `shared-accounts/pre-commit.patch` | 多帳號共用 | `./.beads/hooks/pre-commit` | 尾端 3 行：提交前把進暫存區的檔補成群組可讀，呼叫 `tools/git-hooks/staged-group-readable.sh` |
| `agy/pre-commit.patch` | agy | `./.beads/hooks/pre-commit` | 尾端 2 行：`AGENTS.md` 或 `GEMINI.md` 進暫存區時跑 `tools/git-hooks/agy-rules-tail.py --staged`，兩個檔對不上就擋下提交 |
| `agy/post-merge.patch` | agy | `./.beads/hooks/post-merge` | 尾端 2 行：合併之後跑 `agy-rules-tail.py`，對不上只提醒 |
| `multi-lead/claude-settings.patch` | 多個主控 | `./.claude/settings.json` | `PreToolUse` 多一組 `SendMessage` 的 hook，呼叫 `.claude/hooks/advisor-contact-guard.py` |

每個 patch 是「通用版快照裡的那個檔」到「加回這一段之後」的 unified diff，路徑從目標專案的根目錄算。

## 怎麼加回

1. 在目標專案的根目錄先試 `git apply --check <patch>`，過了再 `git apply <patch>`。
2. 套不上時不要硬套。打開 patch，把 `+` 開頭的行照下面的位置手動加進去，其他行不動。
3. 加回之後照那一組在 `docs/optional/` 的入口檢查。

套不上最常見的原因是同一個檔已經加回過另一段：三個 patch 都改 `pre-commit` 的尾端，位置相鄰，第二個就對不上前後文。`pre-commit` 是 `bd hooks install` 重新產生的，`bd` 的版本和來源不同時前後文也會對不上。

`settings.json` 的 patch 只在這個檔還沒被動過時用。它帶 25 行前後文，檔被別的 patch 或手動改過就會套不上，這是故意的：各事件底下的段落長得很像，前後文短的時候 `git apply` 會把 hook 加到錯的事件底下而且不報錯。2026-12-10 實測過這個錯：先加回這一組、再套來源專案那一層的設定 patch，`UserPromptSubmit` 的一條被放進 `SessionEnd`。套不上時照 `docs/07-harness-claude-code.md` 的「選用組的 hook」寫的事件與設定段手動加，加完數各事件的條數。

## `pre-commit` 尾端各段的順序

`# --- END BEADS INTEGRATION` 那一行之後，來源的順序如下。通用版留著第 4、5 段。

| 順序 | 段落 | 在哪個 kit |
|---|---|---|
| 1 | 群組可讀：一行註解加兩行 | 這個 kit 的 `shared-accounts/pre-commit.patch` |
| 2 | 命令單的執行身分檢查：一行 | 來源專案那一層的 kit |
| 3 | agy 的規則後段：一行註解加一行 | 這個 kit 的 `agy/pre-commit.patch` |
| 4 | Codex 規則檔長度 `codex-rules-limit.py` | 通用版快照已經有 |
| 5 | 守門程式的測試 `guard-tests.py` | 通用版快照已經有 |

`pre-commit` 與 `post-merge` 由 `bd hooks install` 產生，重新產生之後尾端的段落會不見，要照這張表再加一次。

## 驗證過的範圍

2026-12-10 在暫存目錄用通用版快照實際套用過：

- 四個 patch 各自單獨套在通用版快照上，`git apply --check` 都過。
- `agy/post-merge.patch` 套完之後和來源提交逐位元組相同。
- `multi-lead/claude-settings.patch` 和來源專案那一層的設定 patch，兩個都套在同一個檔時，不管誰先，第二個都套不上，要手動加。
- 兩個 `pre-commit` 的 patch，在同一個檔已經加回另一段之後套不上，要照上面的順序手動加。

沒有驗證的：加回之後各段在目標專案實際執行的結果；`bd hooks install` 重新產生之後再加回的流程。
