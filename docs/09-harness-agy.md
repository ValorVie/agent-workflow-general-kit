# agy

〔選用：agy〕

agy 是 Google 的 Antigravity 命令列工具，用的是 Gemini 的模型。來源專案在 2026-12-04 把它補到能跑 Claude Code 的專案 hook、讀得到完整的規則檔、登記得到 session。它在來源專案的角色是：只當使用者自己操作的 session，或主控經 Herdr 派的工作代理，不當主控，也不自己派工。出處是 `rules/optional/agy/model-collaboration-agy.md` 的「1.5 agy 的角色、聯絡與記憶」。

依據是來源專案在 11/28 做的檢查與設計，以及 12/04 分兩階段做的事與實測。那些調查紀錄留在來源專案，通用版不收；讀者要知道的結論都寫在這一頁。來源機器的 agy 是 1.5.23，Herdr 對它的整合名稱是 `antigravity-cli`，版本 v4。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 專案裡要放的檔

| 檔 | 內容 |
|---|---|
| `.agents/hooks.json` | agy 的專案 hook 設定，兩組：`beads-context` 帶入 Beads 的脈絡，`claude-hooks` 執行 Claude Code 的專案 hook |
| `.agents/hooks/beads-context.sh` | 開工與每回合第一次呼叫模型時帶入 Beads 的脈絡 |
| `.agents/hooks/claude-hooks-adapter.py` | 轉接程式，見下一節 |
| `.agents/hooks/fixtures/`、兩支 `test_*` | 轉接程式與帶入脈絡的自測 |
| `.agents/agents/reviewer.md`、`standard_builder.md` | 兩個代理定義，從 `.claude/agents/` 對應的兩個定義轉成 agy 的格式。沒有寫模型 |
| `GEMINI.md` | 規則檔的後段，由程式產生，見「規則檔」 |
| `tools/git-hooks/agy-rules-tail.py` | 產生與檢查 `GEMINI.md` 的程式 |

`.agents/hooks.json` 的命令寫 `./hooks/…`，從寫法看是以 `.agents/` 為起點的相對路徑。原文都在 `snapshot/repo/` 底下的同名路徑。

兩個代理定義的來源改了之後要手動重新轉一次，沒有檢查會提醒。

## 轉接程式

`snapshot/repo/.agents/hooks/claude-hooks-adapter.py` 讓 agy 執行 `.claude/settings.json` 與 `settings.local.json` 裡的命令型 hook。做法寫在檔頭的說明：

1. agy 從標準輸入送事件。轉接程式把它轉成 Claude Code 的事件格式。
2. 找出 Claude Code 設定裡對得上這個事件與工具名稱的 hook，同時執行。
3. 把每支 hook 的結果照 Claude Code 的規則讀，再轉回 agy 的格式。

所以 Claude Code 之後在同樣這幾種事件新增的 hook，agy 不用另外登記就會跟著跑。

### 事件對照

| agy 的事件 | 轉成 Claude Code 的 | 說明 |
|---|---|---|
| SessionStart | SessionStart | 只在全新對話觸發，接續舊對話不觸發 |
| PreInvocation | UserPromptSubmit | 只取每回合第一次呼叫模型那一次。session 登記簿裡還沒有這個 agy 程序時，補跑一次 SessionStart，這是為了接續的對話 |
| PreToolUse、PostToolUse | 同名 | 工具名稱照對照表換 |
| Stop | Stop | 最後一則回覆從對話紀錄檔讀 |
| PostInvocation | 沒有對應 | 用來送出 PostToolUse 留下的訊息 |

agy 沒有 session 結束、子代理開始與結束、壓縮對話這幾種事件，Claude Code 掛在這幾個時機的 hook 在 agy 不會跑。

工具名稱的對照在 `TOOLS` 這張表：`run_command` 對 `Bash`，`read_file` 對 `Read`，`write_file` 對 `Write`，`edit_file` 對 `Edit`，`search_web` 對 `WebSearch`。agy 列目錄與搜尋都走 `run_command`，所以 Claude Code 掛在 `Bash` 的守門都會套用。agy 沒有 `Agent`、`Task`、`SendMessage` 這幾個工具，掛在它們上面的 hook 在 agy 沒有對象。

### 從程式看，哪些 hook 在 agy 會跑

| Claude Code 的 hook | 在 agy |
|---|---|
| 登記 session 與活動：`agent-runs.py` | 會跑。登記成 `agy` 這一種，見 `K/scripts/agent-runs.py` 的 `main()` 裡 `--harness` 的選項 |
| 派工前確認有掛監看，以及送工作給 Herdr 窗格時的開工檢查：`herdr-watch-guard.py` | 會跑 |
| 派子代理時的開工檢查：`start_guard.py` | 不會，agy 沒有 `Agent` 工具 |
| 共用工作目錄的 git 守門：`shared-git-guard.py` | 會跑，掛在 `Bash` |
| 記憶索引守門：`memory-index-guard.py` | 會跑，掛在 `Write` 與 `Edit` |
| 〔選用：多個主控〕顧問聯絡守門 | 不會，agy 沒有 `SendMessage` |
| 提交後關窗格、決策卡檢查、收件匣提醒 | 會跑 |
| 回覆語言檢查 | 會跑 |
| 開工帶入 Beads：`bd prime --hook-json` | 轉接程式跳過這一條，見 `SKIP_COMMANDS`；改由 `beads-context.sh` 處理 |

哪些有實測，見「實測紀錄」。

### 和 Claude Code 不一樣的地方

- **PreToolUse 沒有意見時什麼都不印。** 印 `{}` 會被 agy 當成拒絕。Claude Code 的 hook 回「放行」也當成沒有意見，否則會跳過使用者自己的權限詢問。
- **PostToolUse 不能帶訊息給模型。** 轉接程式先存起來，下一個 PostInvocation 再送。
- **要擋下動作時回 `{"decision": "deny"}`。** 回覆結束時要模型重寫，回 `{"decision": "continue"}`。
- **agy 的 hook 是同步的。** 只有命令一種，執行時代理停住等它。
- **每支 hook 最多跑 20 秒。** `DEFAULT_HOOK_TIMEOUT` 的預設值，可以用環境變數 `AGY_ADAPTER_HOOK_TIMEOUT` 調；設定裡的時限比較短就用設定的，見 `matching_commands()`。`.agents/hooks.json` 給整個轉接程式 30 秒。Claude Code 設定裡的 `async` 與 `asyncRewake` 不理會，一律同步執行。
- **出錯就放行。** 一支 hook 出錯只算它沒有意見，其他 hook 的拒絕照樣生效；轉接程式自己出錯就放行，錯誤寫在 `~/.cache/agy-claude-hooks/errors.log`。
- **轉接程式要 `uv` 與 Python 3.14。** `beads-context.sh` 要 `jq` 與 `bd`。執行身分是開 agy 的那個帳號。

### 帶入 Beads 的脈絡

`bd prime --hook-json` 只產生 Claude Code、Gemini CLI、Codex 的格式，沒有 agy 的；Beads 官方也沒有 agy 版。`snapshot/repo/.agents/hooks/beads-context.sh` 用 `jq` 把同一段文字轉成 agy 的格式。

- 全新對話一定帶。
- 每回合第一次呼叫模型時，這筆對話沒帶過，或距離上次超過 120 分鐘，就再帶一次。120 分鐘由環境變數 `BEADS_AGY_REFRESH_MIN` 調。
- agy 沒有壓縮對話的事件，壓縮之後最多要等這段時間才會重新帶入。
- 子代理的對話不帶。

## 規則檔

agy 讀專案的 `AGENTS.md` 與 `GEMINI.md`、`.agent/rules/` 底下的檔，以及家目錄的 `~/.gemini/GEMINI.md`。每個檔只讀前 24,000 bytes，在上限內最後一個換行截斷；所有規則合計另有約 20,000 token 的預算。

來源專案的 `AGENTS.md` 在來源提交 `90b16a6e` 是 34,819 bytes，超過上限。來源的做法是讓 `GEMINI.md` 只放 `AGENTS.md` 被截掉的後段，兩個檔接起來就是全文：

- `snapshot/repo/tools/git-hooks/agy-rules-tail.py` 產生這個後段。用法寫在檔頭的說明：不帶參數是檢查，`--write` 重新產生，`--staged` 檢查暫存區。
- 來源的 `.beads/hooks/pre-commit` 尾端有一段：`AGENTS.md` 或 `GEMINI.md` 進暫存區而兩者對不上時，擋下提交。檢查程式自己壞掉只提醒、不擋。通用版的 `snapshot/repo/.beads/hooks/pre-commit` 拿掉了這一段的註解與那一行，記在 `NOT-VERBATIM.tsv`；啟用 agy 時在尾端加回：暫存區有這兩個檔的修改時執行 `agy-rules-tail.py --staged`，結束碼 42 印出訊息並擋下，其他非 0 的結束碼只印警告。
- `snapshot/repo/.beads/hooks/post-merge` 尾端的 `GEMINI.md` 提醒：合併之後檢查兩個檔對不對得上，對不上就提醒，不擋。通用版的 `snapshot/repo/.beads/hooks/post-merge` 拿掉了這一段的註解與那一行，記在 `NOT-VERBATIM.tsv`；啟用 agy 時在尾端加回：執行 `agy-rules-tail.py`，輸出導到標準錯誤，結束碼一律當成 0。不加回的理由見 `docs/14-known-issues.md` 的「連動的地方」。
- 規則檔用了 `@[標籤](路徑)` 這種引用時，程式直接報錯。agy 是展開引用之後才算 24,000 bytes，這支程式算不出正確的後段。
- 後段加上檔頭也超過 24,000 bytes 時同樣報錯，所以 `AGENTS.md` 最多大約 48,000 bytes。

`GEMINI.md` 沒有收進快照。新專案組好自己的 `AGENTS.md` 之後，用 `--write` 產生。`AGENTS.md` 在 24,000 bytes 以內時，產生的 `GEMINI.md` 只有兩行檔頭。

來源原本手寫的舊 `GEMINI.md` 與 `.agent/rules/master-rule.md` 已經換掉與刪除。新專案不要留其他手寫的 agy 規則檔，agy 會一起讀。

## 家目錄的設定

這些在來源機器上做，不在專案裡。逐條的命令與改回的方法寫在來源專案的調查紀錄，通用版不收；下表是每一項的做法與要注意的地方，改之前先備份原設定檔。

| 做了什麼 | 怎麼做 | 要注意的 |
|---|---|---|
| 安裝四個外掛 | 對 Claude Code 外掛快取裡的目錄執行 `agy plugin install <目錄>` | 外掛裡的 hook 不會被轉換格式 |
| 加 MCP 伺服器 | `agy mcp add …` | 來源加的是來源專案自己的程式碼索引，新專案換成自己要的 |
| 〔選用：OpenViking 記憶〕安裝 OpenViking 的 agy 版 | 原廠安裝程式加 `--harness antigravity` | 會重寫 `~/.openviking/ovcli.conf`，先備份。不要把網路上的安裝腳本直接接給 shell 執行：先下載成檔、讀過、記下雜湊再執行。原廠的入口現在是兩段，第一段再下載真正的安裝程式 |
| 權限的放行與禁止清單 | 寫在 `~/.gemini/antigravity-cli/settings.json`，來源放行 30 條、禁止 13 條 | 禁止寫入 `/etc` 的那一條讓 agy 的沙盒連憑證檔都讀不到，所有命令都失敗，錯誤是 `exebox: cannot configure TLS root`；拿掉後恢復 |
| 全域技能改讀 `~/.agents/skills` | 把 `~/.gemini/skills` 的舊版搬走 | 技能太多時，說明比較長的會被排除在清單外，而且沒有提示 |
| 停用用不到的全域技能 | `ai-dev toggle --target agy --type skills --name <名稱> --disable` | 改完要重開 agy |
| 全域代理定義 | 舊的 67 個搬走；轉換好的 74 個裝成外掛但停用 | 74 個全部啟用會超過額度，把兩個工作流技能擠出清單 |
| 全域規則 | `~/.gemini/GEMINI.md` 拿掉叫 agy 使用它沒有的工具那一段 | |

單次問答模式在沒有放行規則時不能呼叫 MCP 的工具，放行的寫法是 `mcp(<伺服器>/<工具>)`。來源沒有放行會把程式碼送到外部服務的 MCP。

## 實測紀錄

都在來源機器的 agy 1.5.23 上做。

| 項目 | 結果 | 出處 |
|---|---|---|
| 〔選用：OpenViking 記憶〕OpenViking 帶入記憶、看得到 28 個工具 | 單次問答與互動模式都通過 | 來源的 12/04 實測紀錄 |
| 全新對話帶入 Beads 的脈絡 | 單次問答與互動模式都通過 | 同上 |
| 來源專案的列舉守門擋下命令、無害的命令照常執行 | 單次問答通過 | 同上 |
| 英文回覆被要求改成中文 | 單次問答通過 | 同上 |
| 新對話登記 1 筆，接續後變 2 筆 | 單次問答通過 | 同上 |
| 讀得到 `AGENTS.md` 的後段 | 單次問答與互動模式都通過 | 同上 |
| 轉接程式的自測 34 項 | 通過 | 同上 |
| 用原本的 session 接回 | Herdr 窗格的互動接回通過，參數 `--conversation <編號>` | `K/references/harness.md` 的「代理 session 與接回」一節 |

沒有實測紀錄的：

- 收件匣提醒、決策卡檢查、提交後關窗格三支，只確認會被執行、沒有報錯，沒有做出會觸發它們的情況。
- 派工前確認有掛監看、送工作給 Herdr 窗格時的開工檢查，在 agy 上找不到實測紀錄。共用工作目錄的 git 守門與記憶索引守門是 12/04 之後才加的，也沒有在 agy 上測過。
- 互動模式下的接續舊對話、守門擋下命令、中文回覆檢查。
- 〔選用：OpenViking 記憶〕回合結束把對話存進 OpenViking，沒有到伺服器端讀回。
- 〔選用：排程與撈漏〕等待程式的兩條 hook 還沒有提交。提交之後，從程式看轉接程式會把它們當一般 hook 同步執行、最多 20 秒；agy 的 session 沒有在範圍設定寫那兩個鍵，等待程式會立刻結束。

## 11/28 列的七項

第一版寫「還沒做的七項」。12/04 的狀態：

| 項目 | 現在 |
|---|---|
| 〔選用：OpenViking 記憶〕記憶：安裝 OpenViking 的 agy 版 | 做了 |
| 規則檔：讓 agy 讀到一份完整的現行規則 | 做了，見「規則檔」 |
| hook 第一包：轉接層、開工帶入 Beads、來源專案的列舉守門、回覆語言檢查 | 做了，都有實測 |
| hook 第二包：登記程式認得 agy | 做了，有實測 |
| hook 第三包：決策卡檢查、收件匣提醒、派工前確認有掛監看 | 經轉接會執行，沒有觸發測試 |
| 收尾調查：權限放行清單、全域技能的版本、重複的技能、外掛的代理定義 | 做了，見「家目錄的設定」 |
| 流程規則：主控之間怎麼互傳、agy 怎麼派工、記憶寫幾處 | 寫進來源規則，見下一節 |

## 現在怎麼用 agy

來源規則的三點，在 `rules/optional/agy/model-collaboration-agy.md` 的「1.5 agy 的角色、聯絡與記憶」：

- **角色。** 只當使用者自己操作的 session，或主控經 Herdr 派的工作代理。不當主控、不自己派 Codex；`models.conf` 不加 Gemini 的角色。
- **聯絡。** agy 沒有 `SendMessage`，和主控之間用 Herdr 互傳：`herdr agent prompt <對方的窗格> "<訊息>"`。
- **記憶。** agy 沒有每次自動載入的記憶檔，「記憶寫三處」對 agy 是兩處：`bd remember` 與 OpenViking。

派工的步驟和派 Codex 相同：開窗格、掛監看、送工作，見 `docs/08-harness-codex.md` 的「當工作代理」。

〔選用：排程與撈漏〕定時檢查只列設定 `FALLBACK_AGENT_KINDS` 裡的代理種類，範本與來源的值都是 `codex claude`，所以跑 agy 的窗格停手或卡住時，定時檢查不會列出它。出處是 `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh` 讀 `FALLBACK_AGENT_KINDS` 的那一行，沒有設定時的預設值也是 `codex claude`。要列出 agy，把它在 Herdr 裡的種類名稱加進這個設定。從 `K/scripts/background-task.py` 的 `RESUME_ARGS` 與 `cmd_pane_record_session()` 看，Herdr 回報的種類名稱是 `agy`；沒有用 `herdr agent list` 確認。派工前確認有掛監看的那條 hook 不分代理種類，對 agy 的窗格一樣會檢查。

## 補不起來的

- **沒有 session 結束的時機。** 只能看 agy 的程序還在不在，見 `K/scripts/agent-runs.py` 的 `harness_pid()`。
- **沒有子代理的時機。** agy 自己開的子代理登記不到。
- **沒有壓縮對話的時機。** 壓縮後的 Beads 脈絡靠 120 分鐘重帶一次。
- **主控之間的訊息。** agy 的訊息工具只能找自己開的子代理，要找別的主控只能經 Herdr。
- **沒有控制技能清單的設定。** Claude Code 的 `skillOverrides` 在 agy 沒有對應。
- **沙盒裡的 `bd` 與 `ssh`。** 第一次會失敗，agy 自己改成在沙盒外再跑一次才成功。
- **單次問答遇到要詢問的動作。** 整回合停下來，結束碼卻是 0，不能只看結束碼。
- **被排程叫醒。** 來源沒有設計，因為 agy 不當主控。

〔選用：OpenViking 記憶〕OpenViking 原廠的 agy 版也比 Claude Code 版少幾項：壓縮前保存、session 結束的處理、子代理的對話、狀態列等。

## 要人做的事

- 登入 agy。來源沒有寫步驟。
- 第一次在專案目錄開 agy 時信任這個目錄。沒有信任時，接回會停在信任畫面。
- 〔選用：OpenViking 記憶〕安裝 OpenViking 的 agy 版，照「家目錄的設定」那一列的做法。
- 有些外掛的金鑰從環境變數讀，不寫進 agy 的設定檔。
- 執行 `herdr integration install antigravity-cli`。
