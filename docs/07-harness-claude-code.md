# Claude Code

Claude Code 是三個 harness 裡唯一能當完整主控的。通用版的專案設定有 17 條 hook，主控能被排程或等待程式叫醒；裝了選用組「多個主控」時，主控之間能互傳訊息。這一頁列出它要放哪些設定、每條 hook 做什麼，以及它做不到的事。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 專案裡要放的檔

| 檔 | 內容 |
|---|---|
| `.claude/settings.json` | 17 條 hook、技能清單的設定。來源在 `snapshot/repo/.claude/settings.json`，是改過的原樣：只掛核心的 hook，和來源不同的地方記在 `NOT-VERBATIM.tsv`。`bd setup claude` 也會寫這個檔裡 Beads 的 hook，兩者怎麼並存見 `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」 |
| `.claude/hooks/` | 4 支 hook 與 3 支自測，整個目錄都收在 `snapshot/repo/.claude/hooks/`，逐支說明在下一張表。其中顧問聯絡守門與它的自測屬於選用組「多個主控」 |
| `.claude/agents/reviewer.md`、`standard-builder.md` | 兩個子代理的行為與工具範圍。都沒有指定模型，模型由主控開子代理時指定 |
| `.claude/skills/` | 指向 `.agents/skills/` 的連結，讓 Claude Code 看得到技能。連結沒有收，要自己建，見「讓 Claude Code 看得到技能」 |
| `./CLAUDE.md` | 規則檔，內容要和 `./AGENTS.md` 一致。組法在 `docs/10-project-setup.md` |

其餘被 hook 呼叫的腳本都在技能的 `scripts/` 裡。

`.claude/hooks/` 底下每一支：

| 檔 | 做什麼 | 通用或綁來源專案 |
|---|---|---|
| `zh-reply-guard.py` | 主控的回覆以英文為主時擋下，要求用中文重寫 | 通用，但綁中文。使用者不用中文時拿掉，見 `docs/11-adjustments.md` 的「使用者不用中文時」 |
| `shared-git-guard.py` | 在共用工作目錄執行 `git pull`、`git switch`、`git merge`、`git rebase`、`git stash`、`git checkout` 時擋下，要求改到另開的工作樹做。共用工作目錄指 repo 的主工作目錄，另開的工作樹不擋。`merge`、`rebase` 帶 `--abort` 或 `--quit`、`stash list`、`stash show`、`checkout` 帶 `--` 也不擋 | 通用。擋下時的提示指到來源專案的一支合併腳本，見「17 條 hook」的補充 |
| `memory-index-guard.py` | 用 Write 或 Edit 寫 Claude Code 記憶目錄的索引 `MEMORY.md` 時，這次新增或改過的條目提示語超過 60 字就擋下；沒擋時提醒三件事：這次新增了條目、索引超過 17,500 字元、索引列到的記憶檔 `expires` 已過 | 通用。兩個數字是使用者定的，寫在程式開頭的 `CAP` 與 `WARN_CHARS` |
| `advisor-contact-guard.py` | 選用組「多個主控」。用內建訊息工具傳給顧問角色的 session 時，第一行沒寫「聯絡情境：」加四種情境之一就擋下 | 做法通用；角色名稱、四種情境與規則行的開頭寫死在 `snapshot/repo/.claude/hooks/advisor-contact-guard.py` 開頭的 `ADVISORS`、`SITUATIONS`、`RULE_PREFIX`，要換成新專案的 |
| `test_advisor_contact_guard.py`、`test_shared_git_guard.py`、`test_memory_index_guard.py` | 上面三支的自測 | 跟著被測的那支 |

## 讓 Claude Code 看得到技能

技能放在 `.agents/skills/`，Claude Code 讀的是 `.claude/skills/`，所以每個要讓 Claude Code 用的技能都要在 `.claude/skills/` 有一個同名的連結。少了這一步，主控不會知道 `herdr-bd-workflow` 的流程，只剩規則檔裡的指標。

來源專案的做法是相對路徑的符號連結：

```
.claude/skills/<技能名稱> -> ../../.agents/skills/<技能名稱>
```

新專案替每個放進 `.agents/skills/` 的技能建一個同樣形狀的連結，並把連結提交進版本控制。用相對路徑，換了專案的位置才不會斷。

依據與沒有查的地方：

- 這個形狀讀自來源專案的版本庫：來源提交 `90b16a6e` 的 68 個連結裡 63 個是上面這種相對路徑，5 個是絕對路徑，絕對的那 5 個都是沒有收的技能。
- `.claude/skills/` 另有 15 個實體目錄，不是連結：11 個 `openspec-*`、`work-log-claude`、`merge-deploy`，以及收進快照的 `think-deeper`、`think-max`，在 `snapshot/repo/.claude/skills/`。`think-deeper` 把這一輪的推理強度升到 xhigh；`think-max` 升到 max，只有使用者能叫；`merge-deploy` 綁來源專案，通用版沒有收。這兩個要照原樣複製目錄，不是建連結。
- 沒有連結的技能，Claude Code 的技能清單裡不會有它。來源的規則檔也這樣寫：說某個技能「Claude Code 沒有連結」，要直接讀 `.agents/skills/` 底下的說明檔。那一條講的是來源專案自己的技能，通用版的 `rules/project-rules/2-workflow.md` 沒有收。
- 這些連結是誰建的，來源沒有記。`herdr-bd-workflow` 的連結出自把技能加進來源專案的那一次提交；第三方技能的連結是不是安裝工具建的，沒有查。
- 照這個做法在新專案建連結，沒有實測過。建完開一個新的 session，確認技能清單裡有 `herdr-bd-workflow`。

家目錄另有一層：`~/.claude/skills/` 是個人層級的技能，可以連到家目錄的 `~/.agents/skills/`，也可以是實體目錄。那不是工作流必要的，清單在 `docs/18-machine-records.md`。

## 17 條 hook

通用版的設定有 17 條，引用 9 支腳本，快照裡都有。來源專案的設定有 22 條，通用版拿掉了 5 條：`advisor-contact-guard.py` 屬於選用組「多個主控」，寫在下面「選用組的 hook」；另外 4 條是來源專案自己的流程，通用版不收。

條數這樣數，在這個 kit 的根目錄執行：

```bash
uv run --python 3.14 --no-project python -c 'import json; d = json.load(open("snapshot/repo/.claude/settings.json")); print(sum(len(g["hooks"]) for v in d["hooks"].values() for g in v))'
```

大部分的 hook 用 `uv run --python 3.14 --no-project python` 執行，結尾是 `|| :`，腳本找不到或壞掉時放行、不出聲。有 2 條結尾沒有 `|| :`，壞掉時的反應不一樣，見下一節。

| 時機 | 執行什麼 | 做什麼 | 少了這條會怎樣 |
|---|---|---|---|
| 開工 | `bd prime --hook-json` | 把 Beads 的工作方式帶進對話 | 代理不知道任務系統的規矩 |
| 開工 | `agent-runs.py hook` | 登記這個 session；把待處理的收件匣與下一次叫醒的提議帶進對話 | 定時檢查看不到這個主控 |
| 子代理開始 | 同上 | 登記子代理開始 | 子代理在跑時不會安排叫醒 |
| 子代理結束 | 同上 | 登記子代理結束 | 子代理一直被當成還在跑 |
| 開子代理之前 | `start_guard.py` | 提示第一行 `lens-run:` 列的任務沒有開工紀錄時擋下。開工紀錄是 `task-order.py start` 通過後寫進任務的 `start_ok_at`；任務已結案、或有一件沒結案的子任務有開工紀錄，也算有。第一行沒有 `lens-run:`、內文寫了 `docs/records/<任務>/` 的路徑而那件任務沒有開工紀錄時，不擋，只在對話裡提醒。查詢出錯時警告並放行 | 沒跑開工檢查的任務也能派子代理 |
| 執行命令前 | `herdr-watch-guard.py` | 對沒掛背景監看的窗格送工作時擋下；用 Herdr 開 Claude 代理時檢查模型；`herdr agent prompt` 的任務沒有開工紀錄時擋下；本主控有已交件、還沒關的窗格時，先要求關掉再派；用 `herdr pane split` 分割主控自己的分頁時擋下，要求代理開在新的分頁。擋下時記一行到 `.background-task/watch-guard-blocks.jsonl`，分割分頁的記到 `pane-split-blocks.jsonl`，不記命令與提示詞 | 派工後可能沒有人等結果；沒開工紀錄的任務也能經 Herdr 派 |
| 執行命令、搜尋、列檔之前 | `shared-git-guard.py` | 共用工作目錄的 git 守門，擋法見上一張表。只看執行命令，擋下時記一行到 `.background-task/shared-git-blocks.jsonl` | 共用工作目錄裡可以跑會動到別的 session 修改的 git 命令 |
| 寫檔之前 | `memory-index-guard.py` | 記憶索引的守門，擋法見上一張表。其他檔一律不管 | 記憶索引的條目可以一直變長 |
| 執行命令後 | `pane-commit-hook.py` | 命令裡有 `git commit` 時，對本主控已交件的窗格執行 `background-task.py pane-close-delivered --apply`：交件檔與報告都已提交的窗格就關掉，並把代理的 session 編號記進任務目錄的 `agent-sessions.tsv` | 交件後才提交的窗格不會馬上關；要等下一次經 Herdr 派工時被要求關 |
| 執行命令後 | `ask-card-guard.py` | 合併了監看程式之後，提醒重掛告警監聽並通知其他主控 | 沒有提醒 |
| 開子代理或停子代理後 | `agent-runs.py hook` | 把子代理連到它的任務；提示第一行要寫 `lens-run: <任務編號>`，說明在 `docs/15-glossary.md` | 子代理對不到任務 |
| 多種工具之後 | `inbox.py claude-hook` | 記下排程的編號、補登記、提示刪掉重複的排程、提議下一次叫醒 | 單次叫醒沒有登記，無法沿用或發現遺失 |
| session 結束 | `agent-runs.py hook` | 登記結束 | 已經關掉的主控仍被當成活著 |
| 使用者送出訊息 | `agent-runs.py hook` | 記錄活動；把到期的收件匣帶進對話；開了等待程式的 session，取消舊的等待程式 | 使用者說話時不會帶出到期的提醒 |
| 回覆結束 | `zh-reply-guard.py` | 主控的回覆英文單字超過 25 個而且占一半以上時，要求重寫 | 不檢查語言 |
| 回覆結束 | `ask-card-guard.py` | 回覆裡有要使用者決定的行、卻沒有附開著的決策卡卡號時擋下；回覆裡事件行的時間和現在差超過 3 分鐘時也擋，要求先跑 `date '+%H:%M'` 再改 | 要人決定的事可以不開卡；事件行的時間可以是估的 |
| 回覆結束 | `agent-runs.py hook` | 從回覆擷取事件行，裝了選用組「Discord 通知」時推到 Discord；開了等待程式的 session，記下停下的時間 | 通知與勿擾模式收不到這個主控的事件 |

這張表是對照設定的原文與被呼叫的腳本整理的；設定的原文在 `snapshot/repo/.claude/settings.json` 的 `hooks` 鍵。

補充：

- 子代理自己的回覆不檢查。兩條「回覆結束」的守門看到是子代理就略過。
- `agent-runs.py hook` 與 `inbox.py claude-hook` 出錯時把訊息寫到 `.background-task/runs/hook-errors.log`。懷疑 hook 沒有動作時先看這個檔。
- 專案裡沒有 `./docs/agents/models.conf` 時，`herdr-watch-guard.py` 不檢查模型。
- `herdr-watch-guard.py` 開頭就載入 `start_guard.py` 與 `shell_segments.py`，見 `K/scripts/herdr-watch-guard.py` 檔頭的 `import`。兩支缺一支，整個派工守門靜靜失效，連監看也不檢查。`background-task.py` 只在檢查已交件的窗格時另起程序執行，不在時印警告、照樣檢查監看。
- `shell_segments.py` 把命令照 shell 的引號與分隔符拆成幾段，不展開變數、不執行。`herdr-watch-guard.py` 與 `shared-git-guard.py` 都用它；拆不確定的那一段一律放行。
- `shared-git-guard.py` 開頭也從技能的 `scripts/` 載入 `shell_segments.py`，技能目錄不在時這條守門靜靜失效。它擋下時的理由寫在 `main()` 的 `reason`，指到來源專案的一支合併腳本，那支沒有收進這個 kit；新專案照自己的合併做法改這段文字。
- `start_guard.py` 只認來源專案的任務編號，正規式是 `K/scripts/start_guard.py` 開頭的 `TASK`。前綴沒改時它對不到任何任務，一律放行，見 `docs/11-adjustments.md` 的「任務編號的前綴」。`agent-runs.py` 的 `claude_marker()` 與 `codex_marker()` 也只認同一個前綴，見同一節。
- `ask-card-guard.py` 開頭就載入技能的 `dnd.py`，缺了整支靜靜失效；決策卡的檢查另外呼叫 `bd`，`bd` 不在時只有這一項放行。回覆結束的三項檢查共用 2.5 秒，是程式開頭的 `STOP_TIMEOUT_SECONDS`，時間用完的項目略過。命令單的身分檢查呼叫目標專案的 `./tools/git-hooks/operator-login-check.py`，結束碼 42 才擋，見 `K/scripts/ask-card-guard.py` 的 `stop()`；那支程式綁來源專案，通用版沒有收，檔案不在時印警告後放行。
- 交件後自動關窗格的開關是 `PANE_AUTOCLOSE`，預設開，設成 `0` 就關，讀法在 `K/scripts/background-task.py` 的 `pane_autoclose_enabled()`。

### 選用組的 hook

〔選用：多個主控〕

啟用這一組時，在 `.claude/settings.json` 的 `hooks.PreToolUse` 加回下面這一組，位置照來源專案：放在 `^Bash$` 的 `herdr-watch-guard.py` 那一組之後。原文以來源專案的同一個檔為準。

```json
{"matcher": "^SendMessage$", "hooks": [{"type": "command", "command": "uv run --python 3.14 --no-project python \"$CLAUDE_PROJECT_DIR/.claude/hooks/advisor-contact-guard.py\" || :", "timeout": 10}]}
```

| 時機 | 執行什麼 | 做什麼 | 少了這條會怎樣 |
|---|---|---|---|
| 傳訊息之前 | `advisor-contact-guard.py` | 傳給顧問角色時沒寫聯絡情境就擋下，並引用規則行 | 主控可以隨時打擾顧問 |

加回之後是 18 條。

## 沒有 `|| :` 的 2 條

這 2 條在腳本不見時不會靜靜放行，但都不會擋住操作。

| 設定的位置 | 命令 | 壞掉時會怎樣 |
|---|---|---|
| `SessionStart` 的第一組 | `bd prime --hook-json` | `bd` 沒裝時開工會出現 hook 失敗的提示，不擋 |
| `PostToolUse` 比對 `^Bash$` 的第一組 | `pane-commit-hook.py` | 腳本不在時回 2，每次執行命令後把錯誤訊息交給模型，不擋。`background-task.py` 不在時是一般的 hook 失敗提示 |

位置指 `snapshot/repo/.claude/settings.json` 的 `hooks` 鍵底下的事件。`uv` 沒裝時命令找不到，各條都只出現失敗提示。結束碼 2 在各事件的意思取自 Claude Code 的官方 hook 文件 <https://code.claude.com/docs/en/hooks>；「腳本不在時 Python 回 2」是 Python 的行為，在來源機器用 uv 執行過確認。

## 叫醒

〔選用：排程與撈漏〕

Claude Code 沒有辦法從外部把一則訊息打進已經在跑的 session，所以要由 session 自己安排被叫醒。來源專案有兩種做法並存：單次叫醒鏈是已提交的設定在用的；等待程式在試行。

### 單次叫醒鏈

〔選用：排程與撈漏〕

- 排程定時把定時檢查的結果寫進收件匣；主控用 Claude Code 內建的排程功能，在排程之後兩分鐘醒來讀收件匣。
- 要排什麼由程式算：執行 `inbox.py claude-plan --session <session 編號>`，照輸出建立排程。
- 排程只活在建立它的 session 裡。換了 session 要重新建立；使用者說「載入背景監控」時做這件事。
- 另有一個「保險」的循環排程，用來補漏排。來源專案的現行設定是關著的；間隔的預設值，設定檔寫 4 小時，有幾份文件寫 2 小時，見 `docs/14-known-issues.md`。
- 完整的說明在 `K/references/harness.md` 與 `K/references/wake-and-cost.md`，設定鍵在 `K/references/settings.md`。這三份都還沒有寫等待程式。

### 等待程式

〔選用：排程與撈漏〕

等待程式是 `K/scripts/inbox-wait.py`。它由帶 `asyncRewake` 的 hook 在 session 開工與每次回覆結束時啟動。`asyncRewake` 是 Claude Code 的 hook 欄位：hook 在背景跑，以結束碼 2 結束時，把它的輸出送進 session 並叫醒它，session 閒著也一樣。

- 每 20 秒看一次收件匣，並更新 `.background-task/inbox/<session 編號>/waiter.heartbeat`，見 `K/scripts/inbox-wait.py` 的 `wait()`。
- 有到期的項目，而且距離上次停下滿 `FALLBACK_WAKE_MIN_GAP_MIN` 分鐘，就把項目印出來並以結束碼 2 結束，叫醒主控。
- 沒有到期的項目，而且滿 `FALLBACK_KEEPWARM_MIN` 分鐘，就送一個「只回一個字」的保溫回合。保溫是讓 session 的快取不過期，下一次真的有事時比較省。同一段閒置最多保溫 36 小時。判斷在 `K/scripts/inbox-wait.py` 的 `decision()`。
- 只有 session 自己的 `scope.conf` 寫了上面兩個鍵其中一個，hook 啟動的等待程式才會動，判斷在 `K/scripts/inbox.py` 的 `waiter_enabled()`。技能範本 `K/templates/fallback.conf` 開頭也有這兩個鍵，但只寫在 `fallback.conf` 不會啟動；那裡的值只當預設。
- 30 分鐘一次的定時檢查另外看每個 Claude 主控：閒置超過 10 分鐘而且存活檔超過 3 分鐘沒更新，或到期項目 45 分鐘沒送達，就發 Discord，見 `K/scripts/inbox.py` 的 `waiter_faults()` 與 `check_waiter()`。
- 等待程式自己出錯時寫 `waiter.error`，並以結束碼 2 叫醒主控報錯，見 `K/scripts/inbox-wait.py` 的 `main()` 的錯誤處理。所以腳本不在時也會每次停下就被叫醒一次。先確認腳本與 `uv` 都在，再加 hook。
- `FALLBACK_CLAUDE_DELIVERY` 預設 `cron`。設成 `waiter` 時單次叫醒鏈不再排，只剩等待程式，見 `K/scripts/claude-wake.py` 的 `enabled()`。

已提交的設定裡沒有這兩條 hook。來源專案只加在一台機器的工作目錄，沒有提交，所以快照的設定檔裡沒有。要試的話自己在 `.claude/settings.json` 的 `SessionStart` 與 `Stop` 各加一組：

```json
{
  "hooks": [{"type": "command", "command": "uv run --python 3.14 --no-project python \"$CLAUDE_PROJECT_DIR/.agents/skills/herdr-bd-workflow/scripts/inbox-wait.py\"", "asyncRewake": true, "timeout": 86400}]
}
```

再在要試的主控 session 的 `scope.conf` 加 `FALLBACK_WAKE_MIN_GAP_MIN=30` 與 `FALLBACK_KEEPWARM_MIN=55`，這是來源試行用的值。改回的方法是刪掉這兩組 hook、拿掉 `scope.conf` 的兩行。

試行的狀況：來源專案從 2026-12-07 起在一個主控試行，單次叫醒鏈照舊並行當對照，預定 2026-12-10 09:00 讀回結果，再決定要不要刪掉單次叫醒鏈。到來源提交 `90b16a6e` 為止，來源專案沒有提交讀回的紀錄。怎麼開、怎麼改回、試行看什麼，寫在 `snapshot/repo/docs/records/acme-arch-4nkcl.1/trial-start-20261207.md` 的「試行開始（12/07 14:09）」；設計與兩個數字的取捨在 `snapshot/repo/docs/records/acme-arch-4nkcl/design-wake-hybrid-20261207.md` 的「設計」一節與「b 的具體做法」。

## 主控之間互傳訊息

〔選用：多個主控〕

Claude Code 的主控之間用內建的訊息工具互傳：先列出其他 session，再送訊息；訊息進對方的收件匣，不會打進對方的輸入框。規則在 `rules/optional/multi-lead/lead-guide-6.md`。傳給顧問角色的訊息由 `advisor-contact-guard.py` 檢查。

來源機器在家目錄的設定裡開了一個實驗性的環境變數 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS`。它是不是這個功能的開關是推論，沒有查證。

對 Codex 或 agy 的主控不能用這個方式，要經 Herdr 把訊息送進對方的窗格。

## 技能清單的設定

`.claude/settings.json` 有兩個設定控制模型看得到哪些技能：

- `skillListingBudgetFraction` 設成 0.02，是使用者指定的值，限制技能清單佔用的上下文。
- `skillOverrides` 有 37 項：11 個設成只有使用者能呼叫，26 個設成只顯示名稱。

新專案裝的技能不一樣時，這 37 項要照自己的技能重列。agy 沒有對應的設定。

## 家目錄的設定

家目錄的 `~/.claude/settings.json` 沒有收，因為有金鑰。和這套流程有關的鍵列在下面；值是個人的設定，來源機器的值不抄，新機器自己定：

| 鍵 | 內容 | 和工作流的關係 |
|---|---|---|
| `env` | 環境變數；外掛的金鑰也放在這裡 | 上面說的實驗性變數在這裡；另有 `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS` |
| `permissions` | 預設的權限模式，以及放行、拒絕、要詢問的清單 | 個人的設定，新機器自己定。拒絕清單可以擋讀金鑰類的檔 |
| `model`、`effortLevel`、`modelSettings` | 主控用的模型與推理強度；`modelSettings` 可以替各個模型設推理強度與自動壓縮的門檻 | 主控的模型不放在 `models.conf` |
| `statusLine` | 狀態列的腳本 | 無關 |
| `enabledPlugins`、`extraKnownMarketplaces` | 外掛的開關與外掛的來源 | 見下一節 |
| `hooks` | 開工時回報代理狀態給 Herdr | 由 `herdr integration install claude` 產生 |
| 其餘的鍵 | 例如 `awaySummaryEnabled`、`cleanupPeriodDays`、`feedbackDrafts`、`idleCompaction`、`showTurnDuration`、`skipDangerousModePermissionPrompt`、`spinnerTipsEnabled`、`switchModelsOnFlag`、`theme`、`tui`、`verbose` | 介面與個人偏好 |

登入狀態、專案的信任與使用者層的 MCP 伺服器存在 `~/.claude.json`。工作流不需要使用者層的 MCP 伺服器。

Claude Code 自己的記憶放在 `~/.claude/projects/<由專案路徑轉成的名稱>/memory/`。規則要求的「記憶寫三處」其中一處就是這裡。

這些檔的鍵名與另一台機器要怎麼辦，在 `docs/18-machine-records.md`。

## 外掛

〔選用：OpenViking 記憶〕

和工作流直接有關的外掛只有 OpenViking 的那一個，屬於選用組「OpenViking 記憶」；其餘外掛是個人的工具，工作流用不到。

| 外掛 | 版本 | 開關 | 用途 |
|---|---|---|---|
| `openviking-memory` | 0.7.32 | 啟用 | 記憶：每則提示附上相關的記憶摘要 |

OpenViking 的外掛來源是本機目錄 `~/.openviking/marketplaces/openviking-claude`，要先照 OpenViking 原廠的方式把外掛取到本機，再登記成來源。

## 要人做的事

- 登入 Claude Code、信任專案目錄。來源沒有寫步驟。
- 安裝並登入 OpenViking 的外掛，如果要用選用組「OpenViking 記憶」。
- 執行 `herdr integration install claude`。

## 做不到的事

- 外部的排程或程式不能把一則訊息直接打進正在跑的 session。等待程式是從 session 自己的 hook 啟動，在 session 閒著時用結束碼 2 叫醒它；來源在 Claude Code 2.1.337 實測過這個機制，但整套做法還在試行，見「叫醒」。
- 內建的排程、背景監看、子代理、等待程式都只活在建立它們的 session；session 關掉就沒有了。
