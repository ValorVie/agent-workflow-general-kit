# 寫死的值怎麼調

快照裡的腳本與設定是原樣收的，裝到新機器或新專案之前一定要調。調整分兩種：換字就能解決的，以及要改程式或連動好幾個檔的。這一頁兩種都寫。

位置都是對 `snapshot/` 裡的檔說的，用函式名、設定鍵或節名指。`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 做法

1. 先決定下一節那張表裡的每個值，一次問齊。
2. 把要用的檔從 `snapshot/repo/` 複製到新專案的對應位置。`snapshot/home/` 底下的都不要複製，見第 4 節。對應 `docs/04-install-order.md` 的 P1。
3. 複製完、還沒改任何值之前，先跑一次技能的自測，記下結果當基準。命令與前提在 `docs/12-verify-checklist.md` 第 2 節。
4. 照第 3 節與 `docs/11b-adjustments-optional.md` 處理要改程式的地方。這幾處不改也不會報錯，所以排在最前面。
5. 用 `tools/scan_hardcoded.py` 列出的清單逐處換字。先處理 kind 欄是「程式」與「設定與範本」的，不含來源專案的紀錄目錄：在 `snapshot/repo/` 的，複製過去的都要換；選用組沒有啟用時，那一組的檔照樣放著，裡面的值可以等啟用那一組時再換；在 `snapshot/home/` 的，那些檔不複製。在這個 kit 的根目錄執行：

   ```bash
   uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list \
     | awk -F'\t' '($2=="程式" || $2=="設定與範本") && $3 ~ /^snapshot\/repo\// && $3 !~ /^snapshot\/repo\/docs\/records\//'
   ```

   `--list` 逐筆印到標準輸出，Tab 分隔，第一列是欄名：`id` 是類別，`kind` 是檔案種類，`path`、`line` 是位置，`matched` 是命中的字，`text` 是那一行。工具只讀，不寫任何檔。
6. 再跑一次自測，和基準比。多出來的失敗，是測試拿寫死的值當輸入或預期造成的，把那幾筆測試一起改，見下面「測試要不要跟著改」。
7. 以上都做完才裝排程〔選用：排程與撈漏〕。對應 `docs/04-install-order.md` 的 P1a 到 P8。

各類寫死值的筆數、檔數與說明，不帶參數執行 `tools/scan_hardcoded.py` 當場印出；只看某一類，就在 `--list` 的輸出篩 `id` 欄。

### 技能的說明寫「不用改程式」，不要照做

`K/SKILL.md` 的「裝到新專案」一節寫「不用改程式；專案專屬的值都在兩個設定檔裡」。這句只對來源專案成立；裝到別的專案，第 3 節與 `docs/11b-adjustments-optional.md` 列的每一處都要改。

### 測試要不要跟著改

「文件」類的多半是例子，不影響行為。「測試」類的：任務編號的前綴在測試裡出現得最多，改了程式裡的前綴，拿 `acme-arch-` 開頭的編號當輸入的測試會跟著失敗，要一起換，篩 id 欄是 `task-prefix`、kind 欄是「測試」的列：

```bash
uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list | awk -F'\t' '$1=="task-prefix" && $2=="測試"'
```

其他類別多半只是假資料，換不換以第 6 步的結果為準。

原樣的自測只在來源機器上跑過：2026-12-10 把通用版的 `snapshot/repo/` 複製成一個只放了通用版快照的新 repo，跑整套自測，結果是通過 45、已知不過 19、不如預期 2。別的機器沒有人試過，怎麼判定見 `docs/12-verify-checklist.md` 第 2 節。基準本身有失敗時，把失敗的項目列給交辦的人，不要為了讓它通過去改測試。

## 1. 新專案要先決定的值

這個 repo 裡來源專案的名稱都是假名：品牌 `acme`（大寫 `ACME`）、GitHub 組織 `EXAMPLEORG`、正式主機 `app-host-<數字>`、執行帳號 `execuser`、第二個帳號 `repo_owner_acct`（連字號的寫法是 `repo-owner-acct`）、內網位址 `203.0.113.` 開頭。程式、測試、說明與路徑都換過，寫法一致，所以照下表去找、去換就可以；實際的名稱沒有收進這個 repo。

| 值 | 來源的值 | `scan_hardcoded.py` 的類別 |
|---|---|---|
| 專案的絕對路徑 | `/home/repo_owner_acct/acme-arch` | `repo-path` |
| 執行帳號與它的家目錄 | `execuser`、`/home/execuser` | `exec-account`、`home-path` |
| 有沒有第二個帳號共用同一個專案目錄〔選用：多帳號共用〕 | 有，`repo_owner_acct` | `second-account` |
| 專案名稱 | `acme-arch` | `project-name` |
| 任務編號的前綴 | `acme-arch-` | `task-prefix` |
| 使用者的時區 | `Asia/Taipei` | `timezone` |
| 這台機器的主機名 | `acme-manager` | `control-host` |
| 要保護、不讓代理自己動的主機與路徑 | 來源專案的正式主機與共用儲存 | `source-hosts`、`source-storage`、`source-ip` |
| GitHub 的組織，以及代理怎麼取得 token | 來源專案的組織；取 token 的工具沒有收進通用版 | `github-org` |
| Discord 的機器人、伺服器、頻道，以及憑證的名稱〔選用：Discord 通知〕 | 憑證名是 `discord-bot-token` | `discord-names`、`discord-id` |
| 行事曆〔選用：行事曆同步〕 | 來源專案正在用的；通用版換成了佔位字，見第 2 節 | `calendar-id` |
| 每個角色用哪個模型 | 見 `snapshot/repo/docs/agents/models.conf` | `model-names` |
| 排程單位名稱的前綴〔選用：排程與撈漏〕 | `acme-mon-`、`acme-beads-` | `unit-prefix` |
| Beads 伺服器的通訊埠與資料庫名稱，用伺服器模式時〔選用：Beads 伺服器〕 | `13307`、`acme_arch` | 沒掃進清單；通訊埠在 `snapshot/repo/tools/beads-server/acme-beads-server.service` 的 `ExecStart` 鍵，資料庫名稱在 `snapshot/repo/tools/beads-server/README.md` |
| Discord 憑證檔的位置〔選用：Discord 通知〕 | `~/.config/herdr-dnd/discord-bot-token.cred` | 路徑沒掃進清單，只掃到憑證名；在 `K/scripts/schedule-install.py` 的 `main()`，同帳號的專案共用 |

模型名要先確認新環境用得到；沒有的話，派工會在開代理那一步失敗，這是推論。

## 2. 換字就能解決的

`repo-path`、`home-path`、`project-name`、`control-host`、`timezone` 這幾類在設定與範本裡直接換掉就好。

`pinned-tool-path` 不要換字：排程單位裡的 `PATH` 是安裝當時從互動 shell 整段複製的，帶著版本號，用第 4 節的方式在新機器上重新產生。

`source-hosts`、`source-storage`、`source-ip` 在新專案沒有對應的東西時，整行或整段拿掉，不要留著空的主機名。

`discord-id`、`calendar-id` 是來源專案正在用的編號，不是憑證。一定要換：原樣留著時，機器人有權限就會發到來源專案的頻道、寫進來源專案的行事曆。通用版裡，行事曆的編號換成了佔位字；Discord 的三個 ID 在 `K/templates/dnd.toml` 是空的；`discord-id` 在通用版命中的是自測與 agy 測試資料裡的數字。

通用版換掉敏感值的檔列在 `NOT-VERBATIM.tsv`，kind 欄是「敏感值」的這五個：

| 檔 | 換成什麼 | 讀者要做什麼 |
|---|---|---|
| `snapshot/repo/tools/lead-monitors/beads-calendar-sync.json` | `calendars` 底下三個 `id` 換成 `<CALENDAR_ID_USER>`、`<CALENDAR_ID_DUE>`、`<CALENDAR_ID_WAIT>` | 啟用行事曆同步時換成自己的三個行事曆編號〔選用：行事曆同步〕 |
| `K/scripts/tests/monitor_selftest.py` | 17 到 20 位數的 Discord 頻道編號換成一個 18 位數的假值 | 自測的假值，不用換回 |
| `K/scripts/tests/fixtures/cc-v2-compact.json` | 個人信箱換成 `redacted@example.invalid` | 自測的資料，不用換回 |
| `snapshot/repo/docs/records/acme-arch-zjoxa.2/design-calendar-sync-r1.md` | 「使用者的決定」一節的引文（含個人信箱）換成一句轉述 | 設計稿，不影響行為，不用換回 |
| `snapshot/repo/skills-lock.json` | 拿掉一個第三方技能的條目 | 不用加回；要用哪些第三方技能由新專案自己決定 |

## 3. 要改程式或連動好幾個檔的

技能本文裡也有來源專案的段落，照原樣收、沒有改：`K/SKILL.md` 的「PR 合併清單」一節講的是來源的合併清單檔與 `/merge-deploy`，那支命令在來源專案那一層、這個 kit 沒有。新專案沒有那一層時把這一節當成不適用；要從目標專案的技能副本拿掉也可以，拿掉就寫進安裝紀錄的「和 kit 不同的地方」。技能目錄 `acme-agent-team` 的名稱帶著來源的字，內容是通用的，改名要連 `./.claude/skills/` 的連結與規則裡的引用一起改。

屬於選用組的六處寫在 `docs/11b-adjustments-optional.md`：通知模式、顧問聯絡的守門、長期監控與 Discord、行事曆同步、清理 worktree、監看框架。這一節寫其餘的。

### 任務編號的前綴

不改的話，各處多半不報錯，只是靜靜失效。現在至少五支程式寫死前綴：

| 位置 | 做什麼 | 不改會怎樣 |
|---|---|---|
| `K/scripts/agent-runs.py` 的 `claude_marker()` | 只接受 `acme-arch-` 開頭的 `lens-run` 任務編號 | 定時檢查每一輪列出「⚠ 子代理沒對應任務」 |
| `K/scripts/agent-runs.py` 的 `codex_marker()` | 把 Codex 的短標記補成 `acme-arch-` 開頭 | 同上。這一處在 `scan_hardcoded.py` 歸在 `project-name` 類 |
| `K/scripts/ask-card-guard.py` 檔頭的 `CARD` | 辨認決策卡卡號的正規式 | 主控每一則黃燈或紅燈的回報都被擋，附了卡號也一樣 |
| `K/scripts/start_guard.py` 檔頭的 `TASK` | 從派工的提示認出任務編號 | 認不出就不檢查，開工守門不動作。`herdr-watch-guard.py` 也載入它 |
| `K/scripts/worktree-create.py` 的 `main()` | 檢查任務編號的格式 | 每次都回「任務代號格式不正確」，建不了工作樹 |
| `K/scripts/beads-calendar-sync.py` 的 `short()`〔選用：行事曆同步〕 | 事件標題去掉前綴，長度寫死 9 | 標題帶著完整編號，只影響顯示 |

派子代理時提示的第一行單獨寫 `lens-run: <任務編號>`，前綴要和上表一致，見 `docs/15-glossary.md`。測試裡的也要一起換，見上面「測試要不要跟著改」。

決策卡卡號的長度也寫死了：`K/scripts/ask-card-guard.py` 檔頭 `CARD` 的正規式 `acme-arch-[a-z0-9]{4,}` 要求前綴後面至少 4 個字元。來源專案早期的頂層任務只有 3 個字元，例如 `acme-arch-8wh`，是任務少的時候發的；新專案一開始多半也是 3 個字元，這時要改成 `{3,}`，否則附了卡號還是被擋。這是從來源的編號推的，初始化之後開一件測試任務看實際長度再決定。正規式也不認 `.1` 這種子任務尾碼；`K/scripts/ask.py` 的 `create()` 與 `create_gate()` 開卡時不帶上層任務，所以回報附 `ask.py` 回傳的卡號就對。

裝完照 `docs/12b-verify-claude-code-hooks.md` 的「5. Claude Code 的 hook」裡「子代理對得到任務」與「決策卡的檢查認得新的前綴」兩列確認。

### 每件任務必填的專案欄位

`K/scripts/beads_waiting.py` 的 `add()` 要求每件任務有 `proj:` 開頭的標籤與 `milestone`、`origin` 兩個欄位，缺了定時檢查就警告。這是來源專案的慣例；不用就拿掉這一段或改成自己的欄位。

### 任務順序

`K/scripts/task-order.py` 照嚴重度、緊急度、日期算每件未結案任務的名次，開工檢查也靠它。要調的地方：

- 時區與上班日：`K/scripts/task-order.py` 檔頭的 `TZ` 與 `stamp()` 寫死 UTC+8；`workdays_between()` 與 `minus_workdays()` 只把週一到週五算成上班日，不排除國定假日。
- 線別：`K/scripts/task-order.conf` 的 `LANES`、`LANE_NAME_*`、`LANE_W_*` 是六條線的代號、名稱與比例，名稱是來源專案的業務；`K/scripts/task-order.py` 檔頭的 `CONF.update` 有同樣的預設。代號也寫在 `rules/issue-tracker.md` 的「建立任務時必填：專案、節點與來由」，改代號兩邊一起改。
- 設計稿：`K/scripts/task-order.py` 檔頭的說明引用它的路徑，見 `docs/10-project-setup.md` 的「守則文件放哪裡」。
- 子命令 `usage`：`K/scripts/task-order.py` 的 `codex_cost()` 讀 `~/.codex/sessions/` 算 Codex 的用量。

### 派工前的檢查

`K/scripts/herdr-watch-guard.py` 檔頭的 `ROLE_CONFIG`、`LEAD_MARK` 與 `claude_start_reason()`：讀專案的 `./docs/agents/models.conf`，只准 `MODEL_SENSITIVE_REPORT` 的模型在 Herdr 裡開 Claude；鍵不在時一律擋，檔案不在就不檢查。命令尾端加註解 `# herdr-claude: lead` 的放行，那是另開主控用的。所以拿掉 SENSITIVE 角色的專案，工作代理只能是 Codex 或 Agent 工具子代理。`K/scripts/herdr-watch-guard.py` 的 `main()` 另做開工檢查，靠 `start_guard.py`。

### 命令單的執行身分檢查

`K/scripts/ask.py` 的 `main()` 開命令單時，與 `K/scripts/ask-card-guard.py` 的 `stop()`，會呼叫專案的 `./tools/git-hooks/operator-login-check.py`。這支寫死來源專案的主機與帳號，通用版沒有收；`snapshot/repo/.beads/hooks/pre-commit` 呼叫它的那一行也已經拿掉，見 `NOT-VERBATIM.tsv`。找不到這支時兩處每次印一行警告後放行，要安靜就一起拿掉。

### 共用工作目錄的 git 守門

`snapshot/repo/.claude/hooks/shared-git-guard.py` 在共用工作目錄擋下 merge、rebase、換分支這類 git 命令時，`main()` 給的理由寫死「合併請參考 `./docs/records/acme-arch-h0tq4/merge.sh`」。那是來源專案的合併腳本，通用版沒有收，新專案照提示會找不到檔；擋的動作不受影響。新專案有自己的合併做法就把這半句改成指到它，沒有就拿掉。

### 專案設定

- `snapshot/repo/.claude/settings.json` 有 17 條 hook：
  - 來源的設定檔另有五條，通用版都拿掉了，見 `NOT-VERBATIM.tsv`：四條指向來源專案自己的腳本，一條指向 `advisor-contact-guard.py`〔選用：多個主控〕。啟用多個主控時把顧問那一條加回。
  - 2 條結尾沒有 `|| :`：SessionStart 的 `bd prime --hook-json` 與 PostToolUse 的 `pane-commit-hook.py`。指到的命令或腳本找不到時會出現失敗提示，不會擋住操作，見 `docs/07-harness-claude-code.md`。
  - `claudeMdExcludes` 排除的是來源專案的三個子目錄，通用版已經拿掉這個鍵。
  - `skillOverrides` 有 37 項，控制哪些技能只顯示名稱；新專案裝的技能不同時要重列。
  - `enabledPlugins` 與 `extraKnownMarketplaces` 是來源環境裝的外掛，通用版已經拿掉這兩個鍵。
- `snapshot/repo/.codex/config.toml`：來源的兩個 MCP 都不是工作流必要的，其中一個帶著來源專案的專案 ID。通用版已經拿掉這兩段，見 `NOT-VERBATIM.tsv`。
- `snapshot/repo/.codex/agents/` 的三個代理定義：模型名和 `models.conf` 不一致，見 `docs/14-known-issues.md`。
- `snapshot/repo/.beads/config.yaml`：不要複製這個檔。它的 `sync.remote` 指向來源專案的 GitHub repo，帶過去可能把新專案的任務資料同步到那裡。新專案的設定由 `bd init` 產生，再照 `docs/10-project-setup.md` 的「Beads」一節設定需要的鍵。
- `snapshot/repo/.beads/hooks/pre-commit` 在 `# --- END BEADS INTEGRATION` 那一行之前由 `bd` 產生，之後是手動加的段。來源有五段：群組可讀、命令單的執行身分檢查、agy 規則後段、Codex 規則檔長度、守門程式的測試；通用版拿掉前三段，留下後兩段，見 `NOT-VERBATIM.tsv`。拿掉的群組可讀屬於選用組「多帳號共用」，agy 規則後段屬於選用組「agy」，啟用時再加回。`post-merge` 也加了一段，提醒重新產生 `GEMINI.md`〔選用：agy〕。各段做什麼見 `docs/10-project-setup.md` 的「Beads」。hook 用 `bd hooks install` 重新產生，不要複製。
- git 的 `core.hooksPath` 在來源機器上是 `.beads/hooks` 的絕對路徑，新專案要重新設定。

### 小工具

- `snapshot/repo/tools/beads-jsonl-commit/commit-issues-jsonl.sh` 的 `repo`、`snapshot/repo/tools/agent-runs-retention/agent-runs-retention.service` 的 `WorkingDirectory` 與 `ExecStart`：專案路徑與 `uv` 的路徑〔選用：排程與撈漏〕。
- `snapshot/repo/tools/ops-overview/charm.sh` 的 `exec` 那一行：beads-lens 的位置與專案路徑〔選用：任務總覽〕。
- `snapshot/repo/tools/shims/bd` 與 `snapshot/repo/tools/git-hooks/staged-group-readable.sh`：只有多個帳號共用專案目錄時才需要。shim 要的 sudoers 規則在 `snapshot/repo/tools/shims/bd` 檔頭的註解〔選用：多帳號共用〕。

### 使用者不用中文時

程式的輸出、Discord 的訊息與守則文件都是中文，主控轉述時自己翻譯，不用改。要處理的是下面幾處：它們拿中文字判斷代理寫的內容，換了語言就對不上，而且不會報錯。清單是 `tools/scan_zh_logic.py` 掃出來、再由人挑的；來源專案的固定流程沒有收進通用版，裡面的判斷不列。

| 位置 | 它判斷什麼 | 換了語言會怎樣 |
|---|---|---|
| `K/scripts/dnd.py` 的 `REPORT_LINE` 與 `report_lines()`〔選用：Discord 通知〕 | 事件回報那一行的格式：三個全形的「｜」，最後一段以「要你：」開頭 | 勿擾模式仍會推通知，只在紀錄裡記一筆格式警告 |
| `K/scripts/dnd.py` 的 `report_options()`〔選用：Discord 通知〕 | 最後一段是不是「選 a／b，建議 a」這種寫法 | Discord 上的選項按鈕不出現，使用者只能回終端機選 |
| `K/scripts/dnd.py` 的 `report_options()` 裡比對選項的正規式〔選用：Discord 通知〕 | 選項清單裡，粗體選項後面標的「← 建議」 | 整份清單不被接受，按鈕不出現 |
| `K/scripts/beads_waiting.py` 的 `trigger()` | 任務留言裡的「觸發」兩個字，用來取出「觸發條件：…」後面的內容 | 定時檢查列等人的任務時，顯示最後一則留言的開頭，不是觸發條件 |
| `K/scripts/beads_waiting.py` 檔頭的 `WAIT_SAID` 與 `last_comment_waits()` | 最後一則留言有沒有「觸發條件」「交件」「等主控」這類字 | 用別的語言寫「在等人」的任務會被當成排隊中，定時檢查不會提醒補等人的標籤 |
| `K/scripts/beads_waiting.py` 的 `oline()` | 任務的 `origin` 欄位有沒有「使用者」三個字 | 每日清單的「來由是使用者、還沒開工」一段永遠是空的 |
| `K/scripts/beads_waiting.py` 的 `add()` | 任務的 `milestone` 欄位，只認「常態」或「名稱/前」「名稱/內」「名稱/後」 | 每件任務被警告一次。不用這套欄位就整段拿掉 |
| `K/scripts/dnd.py` 的 `classify()`〔選用：Discord 通知〕 | 任務的驗收條件裡有沒有「使用者確認」「使用者驗收」 | 勿擾模式下，要等使用者驗收的任務會被當成代理可以自己結案 |
| `snapshot/repo/.claude/hooks/advisor-contact-guard.py` 的 `main()`〔選用：多個主控〕 | 傳給顧問的訊息第一行是不是「聯絡情境：」加中文的情境 | 用別的語言寫，每一則都被擋 |
| `snapshot/repo/.claude/hooks/zh-reply-guard.py` | 回覆裡英文太多就擋下來要求重寫 | 每一則英文回覆都被擋。拿掉這支與掛它的那條 hook |

建議骨架不動、內容換語言：保留全形的「｜」「要你：」「選 a／b，建議 a」「← 建議」，留言照樣以「觸發條件：」開頭，驗收條件照樣寫「使用者確認」，其餘用使用者的語言寫。規則檔講這個格式的段落在 `rules/project-rules/2-workflow.md` 的「工作流覆寫」一節。要連這幾個字也換掉，就改程式並補自測，動之前問交辦的人。

## 4. 不要複製、要重新產生的

`snapshot/home/` 的排程單位與下面這幾種都是工具在來源機器上產生的，只供對照；新機器用同一個工具重新產生。排程單位列在 `INDEX.tsv` 的 H01、H02、H03、H08，`acme-mon-*` 那 10 個由 `monitor.py` 產生，其餘一樣不要複製。`snapshot/home/` 另有 2 個檔是技能來源清單，也只供對照。

| 東西 | 用什麼產生 |
|---|---|
| 定時檢查與每日清單的排程單位〔選用：排程與撈漏〕 | 技能的 `install-lead-timer.sh`，它會把安裝當下的 `PATH` 寫進單位檔 |
| 通知模式的三個排程單位〔選用：Discord 通知〕 | 技能的 `install-dnd.sh` |
| `acme-mon-*` 開頭的排程單位〔選用：排程與撈漏〕 | 技能的 `monitor.py`，依登記檔產生 |
| `.beads/hooks/` 的 git hook | `bd` |
| 規則檔裡標著 ai-dev 與 Beads 的兩種段落 | ai-dev 與 `bd setup` |
| `GEMINI.md`〔選用：agy〕 | `snapshot/repo/tools/git-hooks/agy-rules-tail.py --write` |
| `.agents/skills/beads/`、兩個 harness 的 hook 設定裡 Beads 的那幾條 | `bd setup codex` 與 `bd setup claude`。快照裡的也可以直接用；兩者怎麼並存見 `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」 |
| 三支 `herdr-agent-state.sh` | `herdr integration install` |

## 5. 規則文件裡來源專案的內容

通用版的 `rules/` 已經拿掉只講來源專案的節，來源的事件、主機與任務編號這類例子拿掉或換成不指名的說法與 `<…>` 佔位字。規則檔的素材 `rules/project-rules/` 怎麼組、裡面哪些段落要換，見 `docs/10-project-setup.md` 的「規則裡要換掉的內容」；守則裡還要調的是下面這幾類：

- 換成佔位字的來源環境值：裝的時候換成新環境的值，例如 `rules/agent-lifecycle/1-registry-and-inbox.md` 的 `<前綴>`、`<控制主機>`、`<執行帳號>`，`rules/lead-guide/1-role-and-handover.md` 的 `<beads-lens 的安裝目錄>`，`rules/lead-guide/2-self-checks.md` 的 `<遮帳密工具的路徑>`、`<專案根目錄>`，`rules/lead-guide/3-working-with-others.md` 的 `<專案前綴>`。命令裡的參數，例如 `bd show <id>` 的 `<id>`，照樣留著。
- 寫著「使用者 日期」的出處：規則不放使用者的原話，只留這一段，表示那條是哪一天定的。新專案的使用者不是同一位時，規則要不要留由新專案決定，出處拿掉。用 `scan_hardcoded.py --list` 篩 id 欄是 `source-user-decision`、path 欄以 `rules/` 開頭的列。
- 角色名稱表〔選用：多個主控〕：`rules/optional/multi-lead/lead-guide-6.md` 的「角色目前的名稱」表，名稱是 `<主控的名稱>`、`<顧問的名稱>` 佔位字；要和 `advisor-contact-guard.py` 的 `ADVISORS` 一致，見 `docs/11b-adjustments-optional.md` 的「顧問聯絡的守門」。
- 任務的分類前綴、專案與節點的名稱、六條線：`rules/issue-tracker.md` 的「查重與分類」「建立任務時必填：專案、節點與來由」「三個分類與順序」三節。專案與節點的名稱是 `<…>` 佔位字；分類前綴與六條線的代號照來源，線別要和 `K/scripts/task-order.conf` 一致，見第 3 節的「任務順序」。
- 兩個帳號共用登記簿與 Beads 的做法〔選用：多帳號共用〕：在 `rules/optional/shared-accounts/issue-tracker-accounts.md`，單帳號的機器可以整份略過；用的話換掉 `<專案>`、`<帳號一>`、`<帳號二>`、`<群組>`。
- 要聯絡人的標籤與要在會議上談的標籤：`rules/triage-labels.md` 的「要聯絡人的標籤」「要在會議上談的標籤」兩節，對象是來源專案的其他部門。
- 技能名稱：`acme-agent-team` 有收，名稱沿用；其他 `acme-` 開頭的技能通用版都沒有收。

逐行的位置用 `scan_hardcoded.py --list` 列出，篩 path 欄以 `rules/` 開頭的列。
