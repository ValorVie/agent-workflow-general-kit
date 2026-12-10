---
name: herdr-bd-workflow
description: 主控（Lead）用Beads（bd）管任務、用Herdr派工給其他代理的整套工作流：開工前的任務契約與確認紀錄、子任務不繼承標籤、未結案任務只准6種狀態（在跑、等主控、等使用者、延後、可派、排隊中）與task-order.py的順序、等人標籤waiting-lead／ready-for-human與閘門（含gate_when可機器判斷的條件）、派工後的背景監看（停手、卡住、要核准、出錯）、每30分鐘兜底檢查（狀態不明、閘門條件已成立）與每天09:00與16:00清單、同時在跑上限與「有空位可派」、.background-task登記簿（載入背景監控、adopt接手舊session）、fallback.conf／scope.conf兩個設定檔，以及和OpenViking的單向同步。派代理、用Herdr跑或等代理、懷疑代理卡住沒人接、設定或執行兜底排程、使用者說「載入背景監控」、任務要停下等人或掛閘門時使用。
---

# Herdr＋Beads 主控工作流

主控（Lead）負責規劃、派工與終審；工作交給 Herdr pane 裡的代理（Codex、Claude 等）做。這份技能把四件事接在一起：

1. **Beads 任務規則**：開工前寫契約、使用者確認後才派；停下等人時把「等什麼」寫進 Beads 欄位，不只寫在對話裡。
2. **派工與背景監看**：代理一停手、卡住、要核准或出錯，主控馬上知道，不在前景輪詢。
3. **兜底檢查**：每 30 分鐘跑一次狀態腳本，把漏接的 pane、該處理的 Beads 任務，以及狀態對不上的任務列出來；排程範本每天 09:00 與 16:00 另存一份「今天要做、在等使用者、明天到期」清單。任務狀態正確，兜底沒有 ⚠ 就代表沒有漏。
4. **登記簿與設定檔**：`.background-task/` 記每個 session 掛了哪些監看；換 session 時照它掛回。

不要用在：一兩行就能做完的工作、不經 Herdr 的 Claude Code 內建子代理（完成時本來就會通知）、沒有 Beads 的專案的任務規則部分（監看與兜底仍可用）。

## 角色

| 角色 | 做什麼 | 停手時 |
|---|---|---|
| 主控（Lead） | 寫契約與簡報、取得使用者確認、派工、掛監看、處理兜底的 ⚠、終審 | 自己決定晚點再做也要加 `waiting-lead`＋閘門 |
| 執行代理 | 照簡報做到停止點，寫報告 | 交件後自己加 `waiting-lead`、留言「觸發條件：…」，掛閘門 |
| 審查代理 | 唯讀審查、只出報告，修正另派 | 同上 |

代理的訊息不是使用者的批准。資料庫寫入、正式環境變更、push、服務重啟、新增費用，等使用者，不替使用者回答。

## 檔案地圖

技能內（`<技能目錄>` 指這份 SKILL.md 所在目錄）：

| 檔 | 用途 |
|---|---|
| `scripts/herdr-watch-agent.sh` | 背景監看一個 pane，記錄 session，交件符合條件時自動關閉並印結果 |
| `scripts/herdr-agents-status.sh` | 兜底狀態：列出所有代理 pane 與 Beads 段的 ⚠ |
| `scripts/beads_waiting.py` | 狀態腳本的 Beads 段（讀 `bd export` 當下快照；失敗才讀 `.beads/issues.jsonl` 匯出檔） |
| `scripts/agent-runs.py` | 所有 session 的代理生命週期登記、JSON 查詢、每日封存 |
| `scripts/inbox.py`、`lead-tick.sh`、`inbox-wait.py` | 共用排程、去重與 ack、Claude 單次叫醒與選用等待、Codex queue |
| `scripts/install-lead-timer.sh`、`install-lead-cron.sh` | 全域排程安裝工具；預覽，apply／rollback 都要 --reviewed |
| `scripts/background-task.py` | 登記簿查詢、pane 維護、`process-add` 登記程序與 `process-uid` 補監看識別碼 |
| `scripts/monitor.py`、`monitor_systemd.py`、`alert.sh` | 長期監控與即時告警：登記、排程安裝撤除、告警收發、轉 Discord、每日清點；`alert.sh` 是主控掛的接收器 |
| `templates/monitors/` | 兩個 core 監控（`alert-escalate`、`monitor-reconcile`）的登記檔範本 |
| `scripts/sync-openviking.py` | 本機技能目錄單向同步至 OpenViking |
| `scripts/beads-calendar-sync.py` | 有日期的未結案任務單向同步到 Google 行事曆給使用者看；日期只改 Beads，不用另外通知它，設定在 `tools/lead-monitors/beads-calendar-sync.json` |
| `scripts/tests/` | 各腳本自測；`selftest-all.py` 一次跑完，`--mutants` 加做改壞檢查 |
| `templates/` | `fallback.conf`、`scope.conf`、登記簿 README、兜底排程與每日清單排程項目檔的範本 |
| `references/general.md` | 通用層細節：bd 指令、閘門、腳本輸出、登記簿格式（任何主控都適用） |
| `references/harness.md` | harness 層（共用 user timer、inbox、背景等待與掛回）與 Codex 的 queue 送達與共用 timer |
| `references/settings.md` | 全部可調設定的預設、影響、一句話改法與存放位置 |
| `references/wake-and-cost.md` | 調整 Claude 叫醒間隔、關閉保險與減少無人時的消耗 |
| `scripts/dnd.py`、`dnd_policy.py`、`dnd_bot.py` | 通知模式、動作描述分類與 Discord 按鈕 |
| `scripts/install-dnd.sh`、`templates/systemd-dnd/` | 勿擾專用安裝／回復，與既有 timer 分開記錄 |
| `references/dnd.md`、`templates/dnd.toml` | 勿擾操作、批准核對與設定範本 |

專案內：

```text
<專案根目錄>/.background-task/
├── README.md                  登記簿說明（範本：templates/background-task-README.md）
├── fallback.conf              專案層兜底參數（範本：templates/fallback.conf）
├── pr-merge-queue.md          待合併 PR 清單，分專案（見「PR 合併清單」）
├── pr-merged/                 已合併 PR 紀錄，每個專案一個 CSV
├── global/<名稱>.md            每個 session 都要掛的項目，例如兜底排程（範本：templates/herdr-fallback-check.md、herdr-daily-digest.md）
├── skill-sync/<技能>.json      sync-openviking.py 的基準（上次同步時每個檔的雜湊）
└── sessions/<session uuid>/
    ├── panes.tsv              本 session 派工中的 pane
    ├── scope.conf             本 session 的派工範圍（範本：templates/scope.conf）
    ├── digest-<YYYYMMDD-HHMM>.md   每日清單（--digest 產生）
    ├── <名稱>.md              本 session 自己的長時間監控
    └── HANDOFF.md             交接給別的 session 後才有
```

## 裝到新專案

1. 把本技能放到專案（例如 `.agents/skills/herdr-bd-workflow/`）或使用者層的技能目錄。
2. 建 `.background-task/`（目錄 2775、檔案 664，群組共用時才不會擋到別人），放入 `templates/` 的 `background-task-README.md`（改名 `README.md`，把 `{SKILL_DIR}` 換成技能目錄）與 `fallback.conf`，依專案改值。
3. 把 `templates/herdr-fallback-check.md` 與 `templates/herdr-daily-digest.md` 放到 `.background-task/global/`，把 `{PROJECT_ROOT}`、`{SKILL_DIR}` 換成絕對路徑。
4. 版本控制只收 `README.md` 與 `fallback.conf`，例如 `.gitignore` 寫 `.background-task/*`、`!.background-task/README.md`、`!.background-task/fallback.conf`。
5. 跑自測：`uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/selftest-all.py`。

不用改程式；專案專屬的值（上限、範圍、匯出檔路徑）都在兩個設定檔裡。

## 流程

### 決策卡

回覆裡有 🟡 或 🔴 就要附開著的決策卡卡號；不需要使用者處理的事用 🟢（使用者 11/06）。依 [決策卡格式與去重](references/decision-cards.md) 開卡、回答與查重。來源任務的等主控閘門已開時先處理交件；確須先問，用 `--ask-first` 寫理由。卡片的通知只在監看及主控接收端啟用並驗證後可用。

### PR 合併清單

所有以本專案為工作目錄的專案，PR 都記在 `.background-task/pr-merge-queue.md`，不另開決策卡（使用者 2026-11-19）。

- 清單依專案分節，每節寫 GitHub repo、本機路徑、合併命令與合併後要做的事。
- PR 審完、測完、CI 全綠，開 PR 的主控就把它寫進該專案的「可以合併」，內容包括脈絡、審查結論、做過的測試與核准的完整 head。CI 沒全綠的放「還不能合併」，並寫原因。對主線能不能合只問 GitHub 的 `mergeable`（UNKNOWN 就重問），彼此的先後與衝突只看合併計畫，不手寫、不自己下 git（使用者 12/07 在 5licp 選 a）。
- 合併由使用者下 `/merge-deploy`。合併後從「可以合併」刪掉，在 `.background-task/pr-merged/<owner>__<repo>.csv`（每個專案一個檔，欄位 pr、內容、合併時間、讀回）加一列；清單本身只留 CSV 路徑，平常不讀 CSV，要查舊 PR 才開（使用者 2026-11-19）。
- 回報使用者時只寫「清單有幾支可以合併」並附路徑，用 🟢，不開卡。清單是 git 追蹤的檔，改完跟紀錄一起 commit。

### 1. 開工前：任務契約與確認紀錄

1. 先查重、讀現有證據，只做唯讀調查；建草稿任務，不認領、不加 `agent-ready`。
2. 寫好契約交使用者確認：交付、為什麼現在做、可改與不可改、規格在哪、真正的阻塞依賴、驗收與停止條件、派工方式（誰做、用哪個模型、為什麼）。沒有回覆不算同意。
3. 使用者確認後，留言記範圍，再加標籤與確認紀錄、認領：

```bash
bd comments add <id> '<日期>：使用者確認的契約範圍'
bd update <id> --add-label agent-ready --set-metadata contract_confirmed=<id>@<YYYY-MM-DD>
bd update <id> --claim
```

- 確認紀錄的值寫**任務自己的 id**。兜底只認這個紀錄，不只看標籤：從上層繼承來的紀錄 id 對不上，就不算確認。
- 開子任務一律 `bd create --parent <上層> --no-inherit-labels ...`。bd 預設繼承上層標籤，上層有 `agent-ready` 時，使用者沒看過的子任務也會帶上。
- 範圍、授權、驗收或停止條件有實質改變：先 `bd update <id> --remove-label agent-ready`，改契約後重新確認。
- `description` 寫現況全貌（目標與原因、背景與證據路徑、已定決策附日期與使用者原話、範圍內外、停在哪與下一步），方向或決策一改就 `bd update <id> --body-file <檔>` 整段改寫；留言只往後加歷程與等人訊號（使用者 2026-10-28）。舊任務下次動到再改寫。細節見 `docs/agents/issue-tracker.md`「`description` 寫現況全貌，留言只記歷程」。

### 2. 派工（Herdr 只派 Codex 與 SENSITIVE 系列）

先跑 `task-order.py start <任務>`，過了才派；派工守門會擋沒開工紀錄的任務。再讀 `docs/agents/model-collaboration-guide.md` 與 `docs/agents/models.conf`，照角色表的「啟動方式」欄選路：

- **Herdr pane**：Codex 角色（EXEC、REVIEW、REVIEW_HIGH），以及 SENSITIVE_REPORT（Claude CLI）、SENSITIVE_FALLBACK（Grok CLI），模型照設定檔。SENSITIVE 2026-11-24 起和 INVESTIGATE 同模型，改用 Agent 工具子代理。本節以下的流程只用在這些。
- **Agent 工具子代理，不開 Herdr**：INVESTIGATE，以及 EXEC／REVIEW／REVIEW_HIGH 的三個 FALLBACK（`model` 取 opus／sonnet、`effort` 照設定檔，使用者 2026-10-30、10-31）。三個 FALLBACK 只在使用者當次說可以改派時才用，額度用完時先發 🟡 事件行等指引（使用者 2026-11-04，見指南角色表）。完成時本來就會通知，不用掛監看。
- 在有 `docs/agents/models.conf` 的專案，`herdr-watch-guard.py` 粗查平常的 `herdr agent start … --kind claude … --model <模型>` 寫法，防止誤用 SENSITIVE_REPORT 以外的 Claude 模型。SENSITIVE_REPORT 可寫模型字面值，或先 `source docs/agents/models.conf` 再寫 `$MODEL_SENSITIVE_REPORT`。另開獨立主控 session 時，命令尾加註解 `# herdr-claude: lead`；送 prompt 前的監看仍要掛。
- 這是粗檢查，不是安全邊界：`--kind` 用變數不檢查；命令文字別處有允許的模型名或 `MODEL_SENSITIVE_REPORT` 就放行；heredoc 或其他文字含 `herdr agent start` 與 `--kind claude`、卻沒有允許模型時也會被擋，寫文件請用 Write 工具；`herdr pane run claude` 不檢查。

開工先照指南 1.2 分輕／中／重：輕級主控直接做，中級 REVIEW 一輪，重級改派 REVIEW_HIGH。模型與推理強度只從設定檔讀取，啟動範例見 `docs/agents/model-observations.md` 7.5。其他專案使用自己的角色設定入口。

1. 簡報寫成檔案，prompt 只指向檔案。簡報至少寫：目標與交付、停止點、不做什麼、禁用手法、要載入的既有程序、報告路徑與格式，以及「停手時自己加 `waiting-lead` 與觸發條件」。
   簡報也要寫明**決定來源**：主控在 pane 裡打的字都是主控的決定，代理在報告與 Beads 一律記成「Lead 決定」，不可寫成「使用者同意／使用者選擇」；只有主控明寫「使用者決定（日期）：原話」轉達的，才記成使用者。之後查「已批准範圍」時，只有標明使用者、附原話的紀錄算使用者批准。
2. 登記 pane，**先掛監看再送 prompt**（或同時）；未填 `lead_session` 自動填派工主控，已有其他主控時會警告：

```bash
uv run --python 3.14 --no-project python <技能目錄>/scripts/background-task.py pane-add <pane> --save <畫面檔> --bead <任務 id> --note <一句話>
bash <技能目錄>/scripts/herdr-watch-agent.sh <pane> --session <主控session編號> --stall-min 15 --max-min <預估分鐘×2> --save <畫面檔> --log <心跳檔>
herdr agent prompt <pane> '<讀簡報檔 …>'
```

監看那行要用背景執行、結束時會通知主控的方式跑（Claude Code 見 `references/harness.md`）。`--stall-min` 一般 15；會跑長測試、輸出很少的給 30～45。
Claude Code 的 PreToolUse hook（工具執行前檢查）會擋下未先掛監看的 `herdr agent prompt`。

`--save` 是畫面存檔，建議放 `.cache/watch-screens/<pane>-<任務>.txt`；工具會拒絕覆蓋非畫面檔。

### 3. 監看結果怎麼處理

| `WATCH` 結果 | 意思 | 主控做什麼 |
|---|---|---|
| `STOPPED` | 這輪開始後停手，畫面底部沒有錯誤字樣 | 讀報告與存下的畫面，終審或派下一步 |
| `STOPPED`（detail＝沒看到開始） | 寬限期內沒看到它開始 | 讀畫面：prompt 沒送到，或監看前就做完了 |
| `STOPPED_ERROR` | 停手，畫面底部有斷線、額度、context 用完等字樣 | 讀畫面找原因；外掛更新或斷線多半要重開代理 |
| `BLOCKED` | 在問問題或要核准 | 讀畫面看它問什麼，判斷後才回答；涉及使用者決定的不代答 |
| `STALLED` | working 但畫面與子程序 CPU 都 N 分鐘沒動 | 讀心跳與畫面：合法的長等待就加大 `--stall-min` 重掛；真卡住就中斷處理 |
| `UNKNOWN`／`GONE`／`TIMEOUT` | 狀態判斷不出／程序沒了／超過時限 | 讀畫面與 `herdr agent get <pane>`，必要時重開 |

`herdr agent wait` 不能單獨當等待：它抓不到 unknown 與卡在 working，也會把上一輪的 done 當成停手。回報「還在跑」前，先 `herdr agent get <pane>` 實查一次狀態。

### 4. 停下等人：標籤、觸發條件、閘門

停下來等人時當下就在 Beads 標記，留言寫「觸發條件：…」：

- `waiting-lead`：等主控放行、回答或決定下一步；主控自己決定晚點再做也算。
- `ready-for-human`：等使用者決定或執行。留言寫要使用者做什麼。

在專案根目錄以主控或執行代理自己的帳號寫入：

```bash
bd update <id> --add-label waiting-lead
bd comments add <id> '觸發條件：<接手條件>'
bd update <id> --add-label ready-for-human
bd comments add <id> '要使用者：<決定或執行的事>'
```

接手後移除對應標籤；執行代理交件後自己標記並掛閘門。

`waiting-lead` 一定要掛至少一個閘門，閘門都開了兜底才會列出來：

| 閘門 | 設法 | 何時開 |
|---|---|---|
| 時間 | `bd update <id> --defer '<YYYY-MM-DDTHH:MM:SS+時區>'`；狀態若被改成 deferred，再 `bd update <id> --status in_progress` | 時間到 |
| 里程碑或任務 | `bd dep add <id> <閘門卡或任務 id>` | 擋它的全部結案 |
| pane | `bd update <id> --set-metadata wait_pane=<pane id>` | 那個 pane 不在 working |
| 條件 | `bd update <id> --set-metadata gate_when='<條件>'` | 條件成立 |

里程碑閘門是一張 `bd gate` 卡，多件任務共用，一定要設預計時間（`--due`）；建立用 `bd gate create --type=human --blocks <第一件任務> --title <名稱> --reason <解除方式>`，發生後用 `bd gate resolve <閘門>`。時間用含時區的 `YYYY-MM-DDTHH:MM:SS+時區`，寫入後用 `bd show <id> --json` 讀回。等使用者但沒有期限的，請使用者給一個「這之前不再提」的時間，用 `bd defer <id> --until '<時間>'` 記；到期後兜底會再列出來問。指令細節見 `references/general.md`。

**可機器判斷的閘門寫進 `gate_when`**：里程碑卡或 `waiting-lead` 任務的 metadata 寫條件，兜底自己判斷事件發生了沒有，不靠主控記得 resolve。空白分隔多個條件＝全部成立才算成立：

| 條件 | 寫法 | 成立 |
|---|---|---|
| commit 已合進分支 | `merged:<commit>@<分支>`，例 `merged:1a2b3c4d@master` | `git merge-base --is-ancestor` 成立（在專案根目錄查） |
| 檔案存在 | `file:<絕對路徑>`（路徑不能有空白） | 檔案存在，例如交件報告 |
| pane 停了 | `pane:<pane id>` | pane 不在 working；讀不到 Herdr 時當沒成立 |
| 時間到了 | `time:<ISO8601含時區時間>`，例 `time:2026-10-21T07:30:00+08:00` | 到該時間才成立，兜底與單次叫醒共用 |

- 里程碑卡條件成立、卡還沒 resolve：卡列 `⚠ 閘門條件已成立`；等它的 `waiting-lead` 任務把這張卡當成已開，其他閘門也開了就列 `⚠ 等Lead 已觸發`；即使任務尚在延後也列，並顯示等候時間。
- 寫錯、git 查不到 commit 或分支：列 `⚠ 解析失敗`，不會靜默略過。

### 任務的 6 種合法狀態

本 session 範圍（`scope.conf` 的 `FALLBACK_SCOPE_ROOTS`）內每件未結案任務，只能是下面 6 種之一；兜底每輪檢查，對不上就列出來，直到更正。下一步從狀態算出來，不另做推播。

| 狀態 | 怎麼判斷 |
|---|---|
| 在跑 | `panes.tsv` 登記這件（`pane-add --bead`）、或 `wait_pane` 的 pane 正在 working／blocked（`waiting-lead` 的 `wait_pane` 是閘門，不算在跑）；讀不到 Herdr 時有登記就當在跑 |
| 等主控 | `waiting-lead`＋至少一個閘門（缺閘門另列 `⚠ 等Lead 缺閘門`） |
| 等使用者 | `ready-for-human` |
| 延後 | 有 `defer_until`（重看時間）。status 是 deferred 卻沒有日期不算；沒寫 `wait_reason` 的每輪印件數 |
| 可派 | open／in_progress＋`agent-ready`＋自己 id 的 `contract_confirmed` |
| 排隊中 | open、沒有可派標籤、線別與三個分類（`lane`、`sev`、`urg`、`cx`）都填了、最後一則留言不是交件或在等人；照 `task-order.py list --by-lane` 那條線的順序等空位 |

- 總覽型任務（epic，或底下還有未結案子任務）不列「狀態不明」，狀態看它的子任務。里程碑卡做閘門與截止前延後的檢查。
- 沒設範圍也沒有任務明確標記歸自己的 session 不做狀態不明檢查；其他檢查先依下節的主控歸屬分流。

### 5. 兜底檢查（每 30 分鐘）

**先按主控歸屬分流**：任務 metadata 的 `lead_session` 存完整 session 編號，優先於
各主控 `scope.conf` 的 `FALLBACK_SCOPE_ROOTS`。沒標記才按根任務與 `!id` 排除判斷。
inbox 保留同 uid、有 `scope.conf`、24 小時內有活動的紀錄，供之後 resume 讀回。
**仍能負責任務**還須登記的 `active=true` 且既有 `runs.alive()` 判定程序存活。
`session_end` 或程序消失的主控即使仍有近期紀錄，也不能當任務 owner 或無主轉告者。
標記指向不能負責的 session 時，退回活著主控的範圍判斷；都對不上才視為沒人負責；失效轉告者的開關不計入，
若沒有其他能負責的主控開啟，就退回各活動主控都列。範圍重疊時雙方仍列，另提示主控協調。

認領時由主控在專案根目錄、用自己的帳號寫入；交還或結案時清掉，讀回確認：

```bash
bd update <id> --set-metadata lead_session=<完整 session 編號>
bd update <id> --set-metadata lead_session=
bd show <id> --json
```

歸別的活動主控的任務，每 30 分鐘 Beads 段一律不列（`--all` 也不列）；每日清單只
合計成「其他主控負責：N 件」，不列任務明細。顯示主控時用 Herdr 工作區名／分頁名／
session 名稱；讀不到時用 session 前 8 碼，不顯示窗格編號。

由使用者指定一個轉告主控，在它的 `sessions/<uuid>/scope.conf` 加
`FALLBACK_UNOWNED=yes`；交還時刪掉這行或改 `FALLBACK_UNOWNED=no`。
沒人負責的任務只在開關開啟的主控列，等使用者／到期再問只列新出現或剛到期的，逾期仍每輪列，附「沒人負責、
擱了 N 天」（從最後更新起算，缺更新日才用建立日）。若沒有任何活動主控開啟，退回
各主控都列，避免漏掉。每日清單另有「沒人負責」
一段附天數；未開關的主控只看到未歸屬件數與轉告主控名稱。這個開關只放各 session 的設定檔。

轉告主控先查明確主控，沒有或不確定就問使用者：

1. 任務留言或 commit 寫明某個 session 正在處理，且該主控仍活著；或任務歸本 session 已 adopt（接手登記）的前任主控：直接用 `bd update <id> --set-metadata lead_session=<完整 session>` 寫入負責主控，並在任務留言寫明依據。
2. 沒有或不確定：問使用者三選一「由我接、交給哪個主控、延後到某日」。收到回覆後才照做：接手或轉交就寫入對應的 `lead_session`；延後就用 `bd update <id> --defer '<日期>'`。完成後用 `bd show <id> --json` 讀回確認。

共用 systemd user timer 每 30 分鐘寫各 session inbox；主控收到後處理與 ack。開啟方式見 `references/harness.md`；安裝與資料格式見 `docs/agents/agent-lifecycle.md`。手動唯讀檢查可在根目錄跑：

```bash
bash <技能目錄>/scripts/herdr-agents-status.sh
```

只處理 ⚠ 的列；沒有任何 ⚠ 就只回一行。

| 列 | 處置 |
|---|---|
| `⚠ 停手沒人接` | 本 session 登記的 pane 停了、沒有監看：讀畫面與報告接手，確認自動關閉結果 |
| `⚠ 在跑沒監看` | working 且沒監看，只有「派工中=yes」或「派工中=no 且有名稱」才列；用背景執行重掛 `herdr-watch-agent.sh`。派工中=other、派工中=no 且無名稱只列 ok |
| `⚠ 監控沒在跑`／`⚠ 監控無法確認` | 先讀原監看的 log，或查程序查詢失敗的原因；確認後才照附帶的 `cwd`（執行目錄）與 `command`（命令）掛回。工具不自動重掛。 |
| `⚠ 子代理沒對應任務` | 補第一行 lens-run 或 Codex task_name；none 不提醒；不擋派工 |
| `⚠ 子代理逾時` | 讀輸出判斷是否仍工作；只提醒，不自動結束 |
| `⚠ 子代理狀態不明` | 主控已結束或程序不在，讀紀錄接手；每次開始週期只列一次 |
| `⚠ unknown` | 讀畫面判斷 |
| `派工中=other` | 別的 session 登記的 pane：只回報，不接手 |
| `⚠ 超過同時上限` | 不再派新工，等收官 |
| `⚠ 等Lead 已觸發` | 閘門都開了：照觸發條件接手；做完移除 `waiting-lead`，還要等就換新閘門 |
| `⚠ 等Lead 缺閘門` | 補一個閘門 |
| `⚠ wait_pane 指向已關閉的 pane` | 範圍內未結案任務的 wait_pane 不是 wN:pN 格式，或不在 Herdr 完整 pane 清單；延後也每輪列。已不在等代理就 `bd update <id> --set-metadata wait_pane=`，還在等就改指正確 pane。Herdr 不可用時只列一次略過，不誤報關閉。 |
| `⚠ 閘門逾期`／`⚠ 閘門缺預計` | 事件發生了就 `bd gate resolve`，沒發生就改 `--due`；沒填就補 |
| `⚠ 等使用者`／`⚠ 逾期`／`⚠ 到期再問` | 等使用者與到期再問只逐件列新出現或剛到期的，其餘合計；逾期每輪列。完整清單在 09:00／16:00 |
| `⚠ 到期重看` | 主控決定做、再延後或結案，處理完清掉或重設 defer。在跑的（見「5 種合法狀態」）不列 |
| `⚠ 閘門條件已成立` | 里程碑卡的 `gate_when` 成立了：`bd gate resolve <卡>`；條件寫錯就改 `gate_when` |
| `⚠ 狀態不明` | 範圍內任務不在 6 種狀態，說明欄寫缺什麼（沒標籤、deferred 沒日期、`agent-ready` 沒確認紀錄、被誰擋著）：補一個狀態——`waiting-lead`＋閘門、`ready-for-human`、`bd update <id> --defer '<重看時間>'`，填三個分類讓它排隊，或交使用者確認契約；沒有下一步就結案。延後只給真的在等的時間或事件，不拿來消提醒 |
| `⚠ 有空位可派` | 同時在跑低於上限、本 session 範圍內有可派任務：照列出的順序派工（分類過的照 `task-order.py`，沒分類的照優先度） |
| `⚠ 契約未確認` | 只有 `agent-ready`、沒有自己 id 的確認紀錄：交使用者確認，或拿掉 `agent-ready` |
| `⚠ 缺專案欄位` | 範圍內未結案 task／bug／feature／epic 建立時必填 `proj:<專案>` 標籤、metadata `milestone=<節點>/<前\|內\|後>`（或 `常態`）、`origin=<一行來由>`；子任務也要明寫。建立後第一輪缺欄位或節點格式錯就提醒一次；gate 卡不檢查，其他判斷照常。acme-arch 的專案與節點名稱見 `docs/agents/issue-tracker.md`「建立任務時必填」。 |
| `⚠ 截止前延後` | 截止型任務必填 `--due`：要使用者批准或要推樹的預設節點前一天，其他為節點時間。`--defer` 只等前置，齊了就能派工；未結案任務的延後時間晚於截止前 24 小時，每輪列出；先按主控歸屬分流，再檢查範圍與在跑都不能隱藏的情況。改截止或延後時間。 |
| `⚠ 設定值錯誤`／`⚠ 解析失敗`／`⚠ 匯出檔壞行` | 修設定檔、`gate_when`，或查 `.beads/issues.jsonl` 那一筆 |
| `⚠ 匯出檔可能過舊` | `bd export` 失敗或逾時，這輪改讀匯出檔（附檔案時間），結果可能落後最後幾筆寫入：下一輪再看；連續出現就查 bd（資料庫忙、版本不認 `--readonly`） |

### 每天 09:00 與 16:00 清單

同一支檢查加 `--digest`，Beads 段改印「今天要做、在等使用者、明天到期」三段，並存成 `digest-<YYYYMMDD-HHMM>.md`：

```bash
bash <技能目錄>/scripts/herdr-agents-status.sh --digest
```

| 段 | 內容 |
|---|---|
| 順序最前面 | 有任務分類過才印：不是使用者搬的搬動、「立刻」的每一件，再照線列各線前幾名、來由是使用者而且等最久的 5 件、還沒分類的件數 |
| 今天要做 | 主控欠的 ⚠（等使用者類以外的全部），加上今天稍後到期的延後、時間閘門、期限、里程碑預計 |
| 在等使用者 | `⚠ 等使用者`、`⚠ 到期再問`、`⚠ 逾期`，加上今天稍後到期的 `ready-for-human` 延後 |
| 明天到期 | 明天（本地日期）到期的延後、時間閘門、期限、里程碑預計 |

- 使用者延後、還沒到期的不列，照「這之前不再提起」。
- 清單列自己的 ⚠ 與到期項目；別的主控只合計件數，沒人負責另列一段並附天數。不帶 `--session` 的離線舊介面保留「（範圍外，只提醒）」。
- 存檔目錄是 `FALLBACK_DIGEST_DIR`，沒設就存本 session 的 `.background-task/sessions/<uuid>/`；找不到時只印不存。16:00 清單列工作樹當日刪除數、容量與需主控處理的保留項目。新工作樹用 `scripts/worktree-create.py` 部分取出。檔案 664。
- 排程登記在 `.background-task/global/herdr-daily-digest.md`（範本 `templates/herdr-daily-digest.md`），`kind: timer`、unit `herdr-lead-digest.timer`。排程時間是主機的本地時間，機器不在使用者時區要換算。

### 6. 上限與「有空位可派」

- 同時在跑＝working＋blocked 的代理 pane 數，加本 opt-in session 仍在跑的子代理，不含主控自己。未登記無名稱與別 session 登記的 pane 仍計入；上限在 `FALLBACK_WORKING_CAP`。
- 只派**歸本 session** 的任務：活著主控的 `lead_session` 優先，沒標記或主控失效時看 `sessions/<uuid>/scope.conf` 的 `FALLBACK_SCOPE_ROOTS`（根任務 id，含它底下的子任務）。沒設範圍又沒明確認領時不提示可派。
- 可派＝範圍內、open／in_progress、有派工標籤＋自己 id 的確認紀錄、沒在等人、沒延後、擋它的都結案、底下沒有未結案子任務、沒有 pane 或子代理在做。

### 7. 收尾

- 交件完成檔寫 `pane=<pane 編號>`，由主控在簡報寫死派出去的那個 pane，不叫代理讀 `$HERDR_PANE_ID`（`agent start --pane` 開的代理會帶到主控自己的值，12/04 資安監控實測）；交件且提交後由監看或提交後 hook 關閉並移除登記；`PANE_KEPT` 查原因，`PANE_CLOSED` 已關。確實無法關閉時才用 `background-task.py pane-rm <pane>` 移除登記並在任務留言寫原因。完成檔只寫 `pane=` 這一行時，報告檔要和它同名（`review-r1.done` 配 `review-r1.md`）；不同名就加一行 `report=<從 repo 根目錄算的路徑>`。
- 放行或接手後移除 `waiting-lead`／`ready-for-human`，完成就 `bd close <id> --reason '…'`。

### 8. 登記簿與「載入背景監控」

需要檢查封存候選或在排程外清理時，先手動執行 `agent-runs.py prune` 預覽；套用、保留規則與找回方式見 [agent-lifecycle.md](../../../docs/agents/agent-lifecycle.md#封存與找回)。

- 掛任何長時間監控或排程**之前**，先登記（項目檔或 `pane-add`）。
- 程序用 `background-task.py process-add` 登記，既有登記用 `process-uid` 補 `watch_uid`（監看識別碼）；命令會附上 `# watch-uid=<session或global>:<uid>`。掛監看時須完整保留標記，登記與補 UID 都不啟動程序。參數見 [通用層細節](references/general.md#background-taskpy)。
- 每輪兜底與叫醒 hook 自動唯讀檢查本 session 和全域層的 active process。UID 找不到就提醒；程序查詢失敗列「無法確認」，兩者都保留近期叫醒，包含 `notify: self`。沒有 UID 的舊登記沿用 `running_check`；done 或已到結束時間的不列。
- 使用者說「載入背景監控」時才進行人工掛回流程，不在每次開 session 時自動掛回：
  0. 訂閱了告警（`scope.conf` 有 `FALLBACK_ALERT_SOURCES`）的 session，要掛 `alert.sh`，並用 `process-add` 登記（見「長期監控與即時告警」）。
  1. 先依 `references/harness.md` 查 timer 與 heartbeat，Claude 用 claude-plan 印出單次 CronCreate 參數，Codex 確認 queue；timer 異常先修復，不在 Claude 對話重跑檢查。再跑 `background-task.py list`，照輸出掛回缺的監看，在跑的不要重掛。
  2. 同一個 session 續開（uuid 不變）直接 `list`。
  3. 全新 session：先 `sessions` 給使用者挑，使用者指定舊 uuid 後先備份舊 session 登記，再 `adopt --from <舊 uuid>`（一併搬 inbox；目的衝突就停），再 `list`。adopt 會替 active process 產生新 UID 並更新命令標記；照新 session 的命令掛回，不沿用舊命令。命令或標記無法安全更新時，在搬移前停止；工具不結束舊程序或自行重掛。

### 長期監控與即時告警

要長期盯的東西（超過幾小時、不該跟著 session 生死）不要掛在 session 底下，改成兩段：systemd 排程跑監控，異常寫一行告警；主控 session 只掛一支 `alert.sh` 等告警。原本的 inbox 仍是排程式收件，不動。

1. **登記**：在 `.background-task/monitors/<名稱>.md` 寫登記檔（範本在 `templates/monitors/`）。欄位：`command`、`cwd`、`interval`（例 `10min`）或 `schedule`（systemd OnCalendar 寫法）二選一、`timeout`、`owner_task`（負責的 Beads 任務）、`expires`（YYYY-MM-DD，必填，沒有永久監控）、`discord`（`self`＝監控自己會發 Discord，升級轉發跳過；預設 `none`）、`fail_alert_after`（連續失敗幾次寫「監控自己失敗」，預設 3）、`state_dir`（選填，監控自己的可重建狀態目錄；`retire` 時一併刪，但只在解析後的實際路徑位於 `<專案根目錄>/.cache/` 底下、不是 symlink、也不是 `.cache` 本身時才刪，其餘只印警告；相對路徑以專案根目錄為準）。**監控的介面：stdout 每個非空行＝一則告警；結束碼 0＝監控正常跑完（不論有沒有發現異常）；非 0＝監控自己失敗**（連續達 `fail_alert_after` 次才寫「監控自己失敗」，也會算進停擺）。摘要與除錯訊息印 stderr，不要印 stdout。「發現異常就回 1」的程式搬進來時要改成印異常行並回 0。另有選填 `stale_after`（例 `8d`）：多久沒成功就報停擺；沒寫時 interval 型用 3 個間隔、schedule 型用 2 天，**每週跑一次的監控一定要設 `stale_after`**。
2. **安裝**：`uv run --python 3.14 --no-project python <技能目錄>/scripts/monitor.py apply`（預覽）；確認後加 `--apply --reviewed`。產生 `acme-mon-<名稱>.service/.timer`（使用者層 systemd，不用 root，檔頭有標記）。
3. **訂閱**：在 session 的 `scope.conf` 寫 `FALLBACK_ALERT_SOURCES="<監控名稱> <監控名稱>"`（`*` 全收）。要看到清點結果，也要訂閱 `monitor-reconcile`。
4. **接收**：主控用 Bash `run_in_background` 跑 `BACKGROUND_TASK_ROOT=<專案根目錄>/.background-task bash <技能目錄>/scripts/alert.sh <session uuid>`（第一次掛要明寫登記簿目錄，不要靠目前所在目錄；找不到這個 session 的 scope.conf 時會直接結束並說明）。有未讀告警就印出並結束＝叫醒主控；處理完照印出的命令 `monitor.py ack --session <uuid> --seq <N>...`，再重掛 `alert.sh`。重掛前漏的告警會一併補讀。同一個 session 同時只會有一支。
5. **沒人處理**：告警寫入超過 `FALLBACK_ALERT_ESCALATE_MIN`（預設 10）分鐘沒有任何 session 標過已讀（換 session、adopt 都不影響），`alert-escalate` 監控會轉到 Discord，開頭寫「沒有主控在處理」。`discord: self` 或 `--discord-sent` 的告警不轉。
6. **撤除**：任務結案時 `monitor.py retire <名稱>`（預覽）／`--apply --reviewed`，一次清掉 systemd 檔、登記檔、狀態檔與各 session 的訂閱；告警紀錄照保留天數輪替。
7. **到期與孤兒**：`monitor-reconcile` 每天跑一次：到期前 3 天寫告警（要續就改登記檔的 `expires`）；過期自動撤除；有標記的 `acme-mon-*` 檔卻沒有登記檔就刪（別的登記簿目錄的 unit，看它記的目錄裡還有沒有 `monitors/<名稱>.md`，目錄整個不在也算沒有）；此外，目前登記簿沒有 `monitors/` 時 reconcile 整個停止；沒裝、沒在跑、停擺都寫告警；清掉超過保留天數的舊告警。沒有標記的 `acme-mon-*` 檔不碰，只在 `status` 列出。

`monitor.py status` 看全部監控、到期日、上次結果、訂閱與未讀數。設定鍵見 [settings.md](references/settings.md)。登記簿目錄以 unit 檔裡記的路徑為準：`reconcile` 只處理標記目錄＝目前登記簿目錄的 unit，別的目錄（worktree、測試）的不碰；目前目錄沒有 `monitors/` 時 `apply`、`retire`、`reconcile` 直接停止。要在別的目錄操作，先設 `BACKGROUND_TASK_ROOT` 指到正確的 `.background-task`。目前只有 Linux 轉接層，Mac launchd 之後補。

## 設定檔

### 三種通知模式

[通知操作與批准核對](references/dnd.md)說明切換與收尾；[可調設定總表](references/settings.md)集中列出預設、影響、一句話改法與存放位置。一般 normal 不推，通知 notify 推 🟡🔴，勿擾 dnd 只推 🔴；🟢 都留本機。通知與勿擾必須指定到期，屆時按一般模式處理，由下一輪兜底交累積清單。

兩種訊息來源套同一規則：`ask` 的批准請求預設黃燈，批准請求帶批准／拒絕按鈕；Lead 回報行由既有 Claude Stop hook 自動擷取最後回覆，Codex／手動用 `dnd.py report-lines`。明確列出選項的黃／紅回報行，每項一顆按鈕再加「回終端機再說」；其餘純通知沒有按鈕。相同回報行與相同選項不重送。紅燈批准須有緊急理由；黃燈可附 deadline，接近截止預設 60 分鐘時另建紅燈，保留原請求雜湊與編號。

勿擾黃燈與通知模式的逾時黃燈進累積清單，代理不自行決定。手動、到期或切換結束模式後，清單寫回各發訊主控 inbox；回一般後仍可讀取。例行每日摘要保存本機，不推 Discord。

依使用者 2026-10-24 要求，通知與勿擾已移除工具執行前攔截。通知內文、選項及決定回寫照原文顯示，超過 2000 字元的回報在完整行截斷。動作描述分類、按鈕驗證、token 管線及正式操作邊界保留；細節見[通知操作](references/dnd.md)。

選項只接受同一回覆中一個明確問題與唯一 a／b 清單；完整格式見[通知操作](references/dnd.md#回報行選項格式)。格式不明、多題、缺漏／重複或含程式碼區塊一律退純通知。選項結果回到原主控 inbox，consume 後等同針對該行的使用者終端機回覆；「回終端機再說」只記錄、清除按鈕並保留待決問題，不選方案。

只認設定的使用者 ID、內容與按鈕雜湊、有效期限及每則單次處理；`consume` 仍須核對提交旗標和 accepted 稽核。一般 Lead 訊息只記為 Lead 決定。

只認 `FALLBACK_*=值` 的行，不當 shell 執行。優先序：環境變數 > `sessions/<uuid>/scope.conf` > `fallback.conf` > 內建預設。

| 鍵 | 預設 | 意思 |
|---|---|---|
| `FALLBACK_LEAD_HARNESS` | session 登記值 | `claude-code`／`codex`，決定送達介面 |
| `FALLBACK_WAKE_RUNNING_MIN` | 30 | Claude 有未自帶通知的工作，或 active 監看缺席／無法確認時的單次叫醒間隔（1～1440 分鐘） |
| `FALLBACK_INSURANCE` | on | Claude 保險叫醒開關；off 提示刪除舊 job，殘留保險回合略過 |
| `FALLBACK_INSURANCE_HOURS` | 4 | 保險間隔（小時），只接受 24 的正因數；不合法警告並退回 4 |
| `FALLBACK_RUN_STALE_HOURS` | 6 | 子代理逾時門檻，只提醒、不結束 |
| `FALLBACK_WORKING_CAP` | 10 | 同時在跑上限 |
| `FALLBACK_AGENT_KINDS` | `codex claude` | 要列的代理種類 |
| `FALLBACK_BEADS_JSONL` | `.beads/issues.jsonl` | Beads 匯出檔（新鮮快照失敗時才讀） |
| `FALLBACK_FRESH_EXPORT` | 1 | 先 `bd --readonly export` 取當下快照；0＝直接讀匯出檔 |
| `FALLBACK_EXPORT_TIMEOUT` | 60 | `bd export` 最多等幾秒 |
| `FALLBACK_DIGEST_DIR` | 空 | 每日清單存哪個目錄；空＝本 session 的 `sessions/<uuid>/` |
| `FALLBACK_DISPATCH_LABEL` | `agent-ready` | 可派任務要有的標籤 |
| `FALLBACK_SCOPE_ROOTS` | 空 | 本 session 負責的根任務 id（空格分隔）；空＝不提示可派、不做狀態檢查 |
| `FALLBACK_SCOPE_NAME` | 空 | 可派段顯示的範圍名稱 |
| `FALLBACK_UNOWNED` | no | 本 session 轉告沒人負責的任務；只有 yes 開啟，全都沒開則各主控都列 |

專案層的值放 `fallback.conf`；各 session 的範圍放 `scope.conf`，不要放進專案層。
歸屬與轉告開關直接讀各主控的設定檔；計時器注入目前主控的環境變數不覆蓋其他主控的設定。

## 自測與改壞檢查

```bash
uv run --python 3.14 --no-project python <技能目錄>/scripts/tests/selftest-all.py --mutants
```

改了腳本就跑 `selftest-all.py`；既有改壞檢查可用 `--mutants` 執行。新增判斷保留最小可跑的行為檢查。

## 和 OpenViking 同步

本機 git 內的技能目錄是來源；OpenViking 不同的檔由本機覆寫，遠端多出的檔刪除。本機缺少 `SKILL.md` 時停止。預設只預覽，`--apply` 才寫遠端：先備份並核對遠端，寫入後逐檔讀回，成功才更新基準；伺服器重排 `SKILL.md` 時比較內容，不改本機。執行方式與回復依據見 [同步工具](references/general.md#sync-openvikingpy)。

## 已知限制

- 卡住判定看「畫面＋子程序 CPU」：代理在模型端長時間思考、畫面只有計時器在跳，也會被標 `STALLED`，這是要人看一眼的提示。
- 錯誤字樣只看停手時畫面底部 15 行，清單在 `herdr-watch-agent.sh` 的 `ERR_RE`；`STOPPED` 仍要讀報告確認。
- bd 的自動匯出有節流（例如 60 秒），一串寫入的最後幾筆常常要等下一次寫入才進 `.beads/issues.jsonl`。所以狀態腳本先 `bd --readonly export` 到登記簿底下的暫存檔（用完刪，不寫 `.beads/`），失敗或逾時才讀匯出檔並列「⚠ 匯出檔可能過舊」。讀不到 Herdr 時 pane 閘門一律當沒開。
- pane 的畫面與 CPU 監看只支援 Herdr；其他背景程序需另登記 process 項目，才會檢查是否在跑。
子代理登記永不擋派工，無 scope.conf 的 session 不提醒。Claude 第一行 `lens-run: <完整 id>`／`lens-run: none`；Codex `task_name` 用 `lr_<短 id>__名稱`／`lr_none__名稱`。Codex queue 訊息固定標示「自動排程，不是使用者訊息」，不具批准效力。資料介面與限制見 [代理登記與監控排程](../../../docs/agents/agent-lifecycle.md)。

## Claude 單次叫醒

單次叫醒只送達 inbox；超過 30 分鐘未收到 tick，同一 job 只提醒一次。排程來源、保險、失敗回復與操作方式見 [代理登記與監控排程](../../../docs/agents/agent-lifecycle.md#claude-單次叫醒)。
