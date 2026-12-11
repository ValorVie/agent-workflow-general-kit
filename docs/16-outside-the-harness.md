# 拿掉 harness 之後要有什麼

這一頁是總清單。它回答兩件事：這套工作流要 harness 提供什麼，以及 harness 以外還要有哪些東西、各自在哪裡、怎麼取得、少了會怎樣。要換一個 harness，或把工作流搬到另一個系統時，從這一頁開始對。

要換的不是 harness，而是任務系統或終端這幾層的工具時，先讀 `docs/00b-core-concepts-this-repo.md` 的對照表：最後一欄列出每一項要守住什麼。

harness 指執行代理的命令列工具。來源專案主要用 Claude Code 與 Codex，另外用 agy 當工作代理。`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 內容形式

這個 repo 對每一樣東西依形式處理；機器層只供對照。

| 形式 | 位置 | 處理 |
|---|---|---|
| 原樣或改過的原樣 | `snapshot/repo/` | 程式、設定與範本；差異見 `NOT-VERBATIM.tsv` |
| 規則 | `rules/` | 目標環境該有的規則 |
| 機器對照 | `snapshot/home/` | 只作對照，不複製安裝 |
| 另外安裝 | `docs/03-components.md` | 只列工具、技能及其用途 |

## harness 要提供的接點

工作流的程式靠下面這些接點和 harness 接在一起。換 harness 時逐列確認：新的 harness 有對應的做法，那一列的功能才有；沒有就要自己補，或接受少這項功能。

每個接點實際交換什麼，也就是輸入的欄位、回傳的格式、寫死的工具名稱與環境變數，以及第四種 harness 怎麼接，在 `docs/21-harness-contract.md`。這張表只列有哪些時機。

各 harness 的細節在 `docs/07-harness-claude-code.md`、`docs/08-harness-codex.md`、`docs/09-harness-agy.md`。來源專案自己整理的差異在 `K/references/harness.md`。

| 接點 | 工作流拿它做什麼 | Claude Code | Codex | agy |
|---|---|---|---|---|
| 自動載入規則檔 | 讓代理一開工就知道規矩 | `CLAUDE.md` | `AGENTS.md` | `AGENTS.md` 的前 24,000 bytes，後段由工具產生成 `GEMINI.md` |
| 載入技能 | 主控流程寫在技能裡 | 讀 `.claude/skills/`，要替每個技能建連結 | 直接讀 `.agents/skills/` | 讀 `.agents/skills/` 與家目錄的技能；技能太多時有的會被排除 |
| 開工的事件 | 登記這個 session；帶入任務系統的脈絡與待處理的收件匣 | 有；任務脈絡用 `bd prime --hook-json` | 有；任務脈絡用 `bd codex-hook` | 有，經轉接程式；任務脈絡另由 `beads-context.sh` 轉成 agy 的格式；接續舊對話時由下一列補跑 |
| 使用者送出訊息的事件 | 記錄活動；帶出到期的提醒 | 有 | 有設；程式印的提醒和 Claude Code 相同，Codex 會不會把它帶給模型沒有實測 | 用「每回合第一次呼叫模型」的事件代替 |
| 執行工具前的事件，可以擋下 | 守門：派工前要有背景監看與開工紀錄，以及來源專案自己的幾條 | 有 | 來源專案沒有設 | 有，經轉接程式 |
| 執行工具後的事件 | 記下排程的編號、把子代理連到任務、提交後關掉交件的窗格 | 有 | 只設了一條，用在中斷子代理之後 | 有，經轉接程式；訊息晚一步才到模型 |
| 回覆結束的事件，可以要求重寫，並拿得到最後一則回覆 | 檢查回覆的語言與決策卡；把事件行推到 Discord | 有 | 來源專案沒有設 | 有，經轉接程式 |
| 子代理開始與結束的事件 | 登記子代理，知道有沒有東西還在跑 | 有 | 有 | 沒有 |
| session 結束的事件 | 登記結束，定期檢查才不會把關掉的主控當成活著 | 有 | 有 | 沒有 |
| 壓縮對話前後的事件 | 壓縮後重新帶入任務系統的脈絡 | 來源專案沒有用 | 有 | 沒有 |
| session 編號放在環境變數 | 主控自己執行工作流的命令時，程式用它找到這個 session 的登記與收件匣。hook 的編號另外從事件的輸入來 | `CLAUDE_CODE_SESSION_ID` | `CODEX_THREAD_ID` | 沒有；hook 的編號由轉接程式從事件帶入 |
| 把訊息送進已經在跑的 session | 排程查到有事時叫醒主控 | 兩種做法並存，見下面 | `codex queue --thread` | 沒有，所以不當主控 |
| 背景命令結束時輸出回到對話 | 即時告警：監聽程式有新告警就結束，輸出變成新訊息 | 有 | 沒有查 | 沒有查 |
| 子代理工具，可以指定模型 | 調查與審查派給子代理 | 有 | 有，多代理功能 | 有自己的子代理與兩個角色定義；工具名稱不同，沒有對應的事件，工作流的守門與登記都接不到 |
| Herdr 認得這個 harness | 派工、監看、定期檢查都靠 Herdr 知道窗格裡的代理是忙是閒 | `herdr integration install claude` | `herdr integration install codex` | `herdr integration install antigravity-cli` |
| 主控之間互傳訊息 | 幾個主控互相交辦與告知 | 內建的訊息工具 | 別的主控經 Herdr 把訊息送進它的窗格 | 同 Codex |
| 用編號接回舊 session 的參數 | 交件被退回時接回原來的代理，不用重講背景 | `--resume` | `resume` | `--conversation` |
| 啟動時指定模型與推理強度 | 派工時照角色設定開代理 | 有 | 有 | 沒有查 |
| 對話紀錄檔的位置與格式 | 部分程式會讀，見下面 | 有 | 有 | 轉接程式讀它取最後一則回覆 |
| harness 自己的記憶 | 記憶寫三處的其中一處 | 專案對應的記憶目錄 | `~/.codex/memories/` | 沒有查 |
| hook 要先信任才會跑 | 沒信任時登記不會發生，這個 session 等於不存在 | 信任專案目錄 | 每個帳號逐條信任 | 沒有查 |

表裡「來源專案沒有設」的兩格：Codex 本身支不支援那兩種事件沒有查證。來源機器上 Codex 的信任紀錄裡出現過這兩種事件的名稱，所以可能支援。

幾個接點的補充：

- **事件的種類寫在哪裡。** Claude Code 的在 `snapshot/repo/.claude/settings.json`，Codex 的在 `snapshot/repo/.codex/hooks.json`，agy 的在 `snapshot/repo/.agents/hooks.json`。agy 的每個事件都交給同一支轉接程式，事件對照寫在 `snapshot/repo/.agents/hooks/claude-hooks-adapter.py` 檔案說明中的「事件對照」。
- **代理登記認得哪些 harness。** `K/scripts/agent-runs.py` 的 `main()`只接受 `claude-code`、`codex`、`agy` 三種。加第四種 harness 要改的地方不只這一處，全部列在 `docs/21-harness-contract.md` 的「harness 的名稱寫死的地方」。
- **接回舊 session 的參數寫死在一處。** `K/scripts/background-task.py` 的 `write_panes()`有四種命令列工具各自的參數，自動關窗格與接回都看它。
- **叫醒在 Claude Code 有兩種做法。** 一種是主控用內建的排程排下一次醒來。另一種是等待程式：帶 `asyncRewake` 的 hook 啟動一支在背景等的程式，有事時以結束碼 2 結束，harness 就叫醒 session。等待程式還在試行。兩種各看各的設定，可以同時開：
  - 等待程式看 session 的 `scope.conf` 有沒有 `FALLBACK_WAKE_MIN_GAP_MIN` 或 `FALLBACK_KEEPWARM_MIN` 這兩個鍵，有其中一個就啟用。判斷在 `K/scripts/inbox.py` 的 `waiter_enabled()`。
  - 排程那一種看 `FALLBACK_CLAUDE_DELIVERY`。預設值 `cron` 是照排；設成 `waiter` 才停掉它，只留等待程式。判斷在 `K/scripts/claude-wake.py` 的 `enabled()`，說明在 `K/references/settings.md` 的「代理、範圍與查漏」一節。
  - 所以預設值之下，只要 `scope.conf` 有那兩個鍵，兩種會並行。細節在 `docs/07-harness-claude-code.md` 的「叫醒」。
- **Codex 的叫醒是外部命令。** 排程直接執行 `codex queue`，位置在 `K/scripts/inbox.py` 的 `queue_pending()` 內的 `send()`。
- **讀對話紀錄檔的程式使用的格式不是公開介面。** harness 改版後要重新驗證：
  - `K/scripts/agent-runs.py` 的 `codex_meta()`讀 hook 給的紀錄檔路徑。
  - `K/scripts/task-order.py` 的 `codex_cost()`讀 `~/.codex/sessions/` 估 Codex 的用量。

## harness 以外的每一層

下面每一層都不是 harness 的一部分。由上而下大致是安裝的先後；確切的順序在 `docs/04-install-order.md`。

| 層 | 是什麼 | 處理方式與位置 | 少了會怎樣 | 說明 |
|---|---|---|---|---|
| 執行環境與命令列工具 | uv 與 Python 3.14、git、jq、systemd、GNU 的 `timeout` 等 | 另外安裝 | 所有 hook 與腳本都跑不起來；hook 大多寫成壞掉就放行，所以不會報錯 | `docs/03-components.md` |
| 任務系統 | Beads 的命令 `bd`，資料存在 Dolt 伺服器 | 另外安裝；設定用 `bd` 在新專案重新產生 | 流程不能運作 | `docs/04-install-order.md` 的「P7 的細節」 |
| 終端與代理狀態 | Herdr：開窗格跑代理、回報代理是忙是閒 | 另外安裝；介面設定收了一份對照 | 不能派工給窗格裡的代理，也沒有監看與定期檢查 | `docs/05-machine-linux.md` |
| 主控工作流技能 | 流程說明、腳本、範本、參考文件與自測 | 快照，在 `K/` | 這套工作流的核心 | `docs/01-overview.md` |
| 任務順序與開工檢查 | 照分類算每件任務的名次；沒有開工紀錄的任務不能派工 | 收了原檔：`K/scripts/task-order.py`、`K/scripts/task-order.conf`、`K/scripts/start_guard.py` 與兩份設計稿 | 回到靠人記先後；派工不檢查名次 | `docs/02-capabilities.md` |
| 規則檔與守則 | 專案規則、主控守則、任務系統、模型分工、腳本規則、審查範本 | 從來源原文刪改後分節收，在 `rules/` | 代理不知道規矩；只裝程式沒有用 | `docs/10-project-setup.md` |
| hook 設定與守門腳本 | 三個 harness 各自的 hook 設定，以及被呼叫的腳本 | 收了原檔：`snapshot/repo/.claude/`、`snapshot/repo/.codex/`、`snapshot/repo/.agents/hooks/` | 登記、守門、提醒都沒有 | 各 harness 的文件 |
| 其他技能與分發工具 | ai-dev 與它分發的兩個技能庫；用 npx 裝的第三方技能 | 另外安裝；來源清單收了三份 | 主控流程提到的幾個技能叫不到；其餘不影響流程 | `docs/03-components.md` 的「相依的 repo 與技能」 |
| 模型分工 | 每個角色用哪個模型與推理強度 | 收了原檔：`snapshot/repo/docs/agents/models.conf` | 不能照角色派工 | `docs/10-project-setup.md` |
| 排程與常駐程式 | 定期檢查、每日清單、監看框架、Beads 伺服器、Discord 機器人 | 產生排程的程式收了；來源機器的單位檔收一份對照 | 主控不會被叫醒；長期監看不會跑 | `docs/05-machine-linux.md` |
| 登記簿 | 專案裡的 `.background-task/`：session、收件匣、告警、監看登記 | 範本收了；執行狀態不收 | 程式沒有地方記狀態 | `docs/10-project-setup.md` |
| 記憶 | OpenViking 的伺服器與各 harness 的外掛 | 另外安裝 | 流程照樣運作，少的是跨 session 的記憶 | `docs/03-components.md` 的「沒有 OpenViking 時」 |
| 累積的記憶內容 | 來源主控被糾正後記下的做法、使用者的偏好、專案的背景，分在三處 | 記憶檔不收；通用的 200 條改寫後收進規則，核心 174 條在 `rules/habits/`、選用組 26 條在各組的 `habits.md`，業務專屬的只列主題 | 新環境的記憶是空的。沒接 `rules/habits/` 的索引時，這些做法代理不會照做 | `rules/habits/README.md`；業務專屬的主題在來源專案那一層 repo |
| 通知 | Discord 的機器人、伺服器與頻道 | 程式收了；機器人與頻道要人準備 | 沒有勿擾模式，告警與事件不會送到手機 | `docs/05-machine-linux.md` |
| 對外服務與憑證 | 依選用組準備的外部服務 | 不收憑證，只記用途與設定鍵 | 對應的功能不能用 | `docs/03-components.md` |
| 來源專案的固定流程 | 合併與部署、命令單執行身分檢查、客服流程 | ACME 層的說明與快照 | 通用版不含 ACME 流程 | ACME 層的 `ACME/docs/19-source-fixed-flows.md`、`ACME/docs/17-support-ticket-flow.md` |
| 兩個 harness 家目錄的設定 | 權限、外掛、模型、信任的目錄 | 機器層快照只供對照 | 新機器自己定 | `docs/18-machine-records.md` |
| 專案執行環境 | 來源專案的系統與連線 | ACME 層的機器紀錄 | 目標環境自己確認 | ACME 層的 `docs/18-machine-records.md` |

能力的角度在 `docs/02-capabilities.md`：每一項能力靠上面哪幾層、哪個 harness 有、少了會怎樣。

## 知道還缺的

這幾件事這個 repo 自己知道沒有，新系統會碰到：

- **安裝命令沒有被記下來。** 來源專案從來沒有在乾淨的機器上從零裝過。哪些命令沒有記，列在 `docs/03-components.md` 的第一節。
- **整套沒有在別的機器上裝過。** 這裡的安裝順序與檢查清單是對照程式寫的，沒有實測。
- **Mac 沒有排程的做法。** 排程只有 Linux 的 systemd 版本，缺口在 `docs/06-machine-mac.md`。
- **叫醒的做法還沒有定案。** 等待程式在試行。來源機器實際在用的兩條 hook 沒有提交，所以快照的設定檔裡沒有；來源專案的正式手冊也還只寫舊做法。見 `docs/14-known-issues.md`。
- **ACME 客服流程的限制**寫在 ACME 層客服流程文件；通用版不含該流程。
- **ACME 固定流程的實測限制**寫在 ACME 層固定流程文件。
- **來源機器有幾樣沒有讀到。** 第二個帳號的設定、共用儲存是不是掛載點、對外代理是哪個程序在聽。列在 `docs/18-machine-records.md`。
- **來源用的三種以外的 harness 沒有接過。** `docs/21-harness-contract.md` 是讀程式寫的，沒有拿第四種 harness 實測。
- **只寫在記憶裡的工作習慣另外收成一組。** 來源主控有一部分做法只存在記憶裡。通用的 200 條改寫後收進規則：核心 174 條在 `rules/habits/`、選用組 26 條在各組的 `habits.md`，不每輪載入，照專案規則裡的索引需要才讀；來源專案業務專屬的只列主題，在來源專案那一層 repo 的「只寫在記憶裡的工作習慣」一頁。
- **harness 改版可能讓接點失效。** 等待程式靠的 `asyncRewake` 與讀對話紀錄檔的程式，都要在升級後重新驗證。

## 搬到另一個系統時怎麼用這一頁

1. 照「harness 要提供的接點」逐列確認新的 harness，列出沒有對應做法的。把這張缺口表交給交辦的人，再往下做。新的 harness 不是來源用的那三種時，接著讀 `docs/21-harness-contract.md`：先決定寫轉接程式還是照同樣的格式給，再改那一頁列的幾處寫死的名稱。
2. 照「harness 以外的每一層」準備。順序與每一步的前提在 `docs/04-install-order.md`。
3. 只記錄的那幾層，讀 `docs/18-machine-records.md`，逐項決定新環境要不要有對應的東西。不要的，把引用它的 hook、規則與設定拿掉。
4. 來源專案的固定流程讀 ACME 層的說明，確認適用範圍與使用者授權。
5. 寫死的值照 `docs/11-adjustments.md` 換掉。
6. 照 `docs/12-verify-checklist.md` 逐項檢查。hook 大多寫成壞掉就放行，沒有報錯不代表有在動作；例外的 2 條在 `docs/07-harness-claude-code.md` 的「沒有 `|| :` 的 2 條」。

## 來源專案更新之後

同步的做法寫在來源專案的技能 `workflow-kit-sync`，這裡不重述。
