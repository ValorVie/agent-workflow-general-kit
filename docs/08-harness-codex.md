# Codex

Codex 在這套流程裡主要當工作代理：主控經 Herdr 開一個窗格，讓它做執行或審查。它也可以當主控，但比 Claude Code 少六種守門，啟用選用組「多個主控」時再少一種，叫醒的方式也不同。這一頁兩種用法都寫。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。來源機器的 Codex 在 2026-12-10 讀到是 0.175.0。

## 專案裡要放的檔

| 檔 | 內容 |
|---|---|
| `.codex/config.toml` | 開啟 hook 與多代理；`[agents]` 設同時最多 15 個執行緒、深度 1；最上層的 `project_doc_max_bytes` 設成 65536，是 Codex 讀 `./AGENTS.md` 的位元組上限。來源的檔另外設了兩個和工作流無關的 MCP，通用版的快照已經拿掉，見 `NOT-VERBATIM.tsv` |
| `.codex/hooks.json` | 10 條 hook。`bd setup codex` 也會寫這個檔裡 Beads 的 hook，兩者怎麼並存見 `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」 |
| `.codex/agents/` 的三個定義 | 輕量執行、標準執行、唯讀審查。模型名和角色設定不一致，見下面 |
| `./AGENTS.md` | 規則檔 |
| `tools/git-hooks/codex-rules-limit.py` | 提交前檢查 `./AGENTS.md` 有沒有超過 `project_doc_max_bytes`：超過就擋，到九成先提醒。由 `.beads/hooks/pre-commit` 呼叫，自測是 `tools/git-hooks/tests/test_codex_rules_limit.py` |

Codex 直接從 `.agents/skills/` 讀技能，不需要另外的連結。

`config.toml` 一定要有 `[features]` 的 `hooks = true`，否則 `hooks.json` 不會生效。

`project_doc_max_bytes` 沒寫時是 32,768。`./AGENTS.md` 超過上限的部分 Codex 直接截掉，不報錯；這個數字與截斷的行為出自來源在 Codex 0.174.0 的實測，寫在 `snapshot/repo/tools/git-hooks/codex-rules-limit.py` 的檔頭。

這三樣在 11/28 到 12/08 之間沒有改過。12/08 之後到來源提交 `90b16a6e`，`.codex/config.toml` 多了 `project_doc_max_bytes`，`hooks.json` 與三個定義沒有改。Claude Code 那邊 11/28 到 12/08 之間多了六條 hook，12/08 之後又多了兩條守門，Codex 一條都沒有跟上，差別列在「比 Claude Code 少的」。

## 10 條 hook

10 條裡有 6 條執行 `agent-runs.py`，命令用 `$(git rev-parse --show-toplevel)` 找專案的根目錄，所以專案要是 git 的工作目錄，而且要在裡面啟動 Codex；這 6 條的時限是 2 秒。另外 4 條執行 `bd codex-hook`，沒有設時限。

| 時機 | 執行什麼 | 做什麼 |
|---|---|---|
| 開工 | `bd codex-hook SessionStart` | 帶入 Beads 的脈絡 |
| 開工 | `agent-runs.py hook --harness codex` | 登記這個 session；把收件匣帶進對話 |
| 使用者送出訊息 | `bd codex-hook UserPromptSubmit` | 重新整理 Beads 的脈絡 |
| 使用者送出訊息 | `agent-runs.py hook` | 記錄活動 |
| 壓縮對話前 | `bd codex-hook PreCompact` | 檢查 Beads 的脈絡 |
| 壓縮對話後 | `bd codex-hook PostCompact` | 重新帶入 Beads 的脈絡 |
| 子代理開始 | `agent-runs.py hook` | 登記子代理並連到任務 |
| 子代理結束 | 同上 | 登記結束；最後一句是失敗訊息時記成失敗 |
| 中斷子代理之後 | 同上 | 把那個子代理記成被停掉 |
| session 結束 | 同上 | 登記結束 |

原文在 `snapshot/repo/.codex/hooks.json`。

## 比 Claude Code 少的

來源專案只替 Codex 設了上面 10 條，沒有「執行命令前」與「回覆結束」的 hook，「執行命令後」也只用來接中斷子代理那一種。所以 Claude Code 掛在這三個時機的東西，Codex 都沒有。

Codex 有沒有這些時機：家目錄 `config.toml` 的 hook 信任紀錄裡還留著 `pre_tool_use`、`post_tool_use`、`stop` 的舊紀錄，表示這個版本的 Codex 認得這幾個時機。Codex 的命令工具叫什麼、送給 hook 的格式和 Claude Code 一不一樣，沒有查。要自己補守門之前，先查 Codex 的官方文件並實測。

### 少的守門

守門指會擋下動作的 hook。通用版的設定裡有六種，選用組「多個主控」再加一種。

| 守門 | Claude Code 用哪一支 | Codex 當主控時怎麼補 |
|---|---|---|
| 派工前確認有掛背景監看 | `K/scripts/herdr-watch-guard.py` | 靠規則與自己留意 |
| 開工檢查：任務沒有開工紀錄就不能派子代理或送工作給 Herdr 窗格 | `K/scripts/start_guard.py`；`herdr-watch-guard.py` 的 `main()` 呼叫 `start_guard.safe_check()` 的那一段 | 靠規則。派工前自己跑 `task-order.py start <任務>`，它在任務上寫開工紀錄；守門檢查的就是這筆紀錄，見 `K/scripts/start_guard.py` 的 `check()`。命令出處是 `K/scripts/task-order.py` 的 `main()` |
| 決策卡的檢查 | `K/scripts/ask-card-guard.py` | 靠規則：要使用者決定的事一定開卡 |
| 回覆語言的檢查 | `.claude/hooks/zh-reply-guard.py` | 靠規則 |
| 共用工作目錄的 git 守門：主工作目錄不跑 `pull`、`switch`、`merge`、`rebase`、`stash`、`checkout` | `.claude/hooks/shared-git-guard.py` | 靠規則：要換分支、合併或暫存時另開工作樹 |
| 記憶索引守門：Claude Code 記憶索引每則提示語的長度 | `.claude/hooks/memory-index-guard.py` | 不適用。它守的是 Claude Code 自己的記憶目錄，Codex 不寫那裡 |
| 顧問聯絡守門：傳給顧問的訊息第一行要寫聯絡情境。選用組「多個主控」 | `.claude/hooks/advisor-contact-guard.py` | 沒有。它守的是 Claude Code 的 `SendMessage`，Codex 沒有這個工具，主控之間經 Herdr 傳話 |

### 其他差異

| 少的東西 | Codex 當主控時怎麼補 |
|---|---|
| 收件匣的提醒 | 由排程直接把訊息送進來，見下一節 |
| 提交之後自動關掉已交件的窗格 | 監看在代理停手時會關一次，見 `K/scripts/herdr-watch-agent.sh` 的 `finish` 函式；提交之後沒有 hook 再檢查，要自己跑 `background-task.py pane-close-delivered --session <主控的 session 編號> --apply`。這是 hook 執行的同一個命令，見 `K/scripts/pane-commit-hook.py` 的 `main()` |
| 等待程式：session 閒置時叫醒它 | 不適用，Codex 用 `codex queue` 收訊息。等待程式是 Claude Code 的試行做法，屬於選用組「排程與撈漏」，見 `docs/07-harness-claude-code.md` |
| 回覆結束時自動把事件行推到 Discord | 選用組「Discord 通知」。手動執行 `dnd.py report-lines --session <編號> --input <文字檔>`，出處是 `K/references/harness.md` 的「回報行與累積清單」 |
| 合併監看程式後的提醒 | 沒有 |
| 主控之間的內建訊息工具 | 選用組「多個主控」。別的主控經 Herdr 把訊息送進它的窗格，再讀回畫面確認 |
| 讀 Claude Code 的記憶檔 | 從 Beads 的記憶與 OpenViking 取 |

## 當主控時怎麼被叫醒

〔選用：排程與撈漏〕

Codex 沒有內建的排程，但有一個命令可以從外部把訊息送進既有的對話。排程每一輪會對登記成 Codex 的主控執行 `codex queue --thread <編號> --message <訊息>`。

- 主控的範圍設定要寫 `FALLBACK_LEAD_HARNESS="codex"`。
- 只有主控還活著才送：有開工的登記、沒有更新的結束登記、程序對得上。已經結束的 session，提醒留在收件匣，下次接回時由開工的 hook 帶出。
- 訊息固定以「自動排程，不是使用者訊息」開頭。
- 執行檔的位置可以用環境變數 `CODEX_BIN` 換。出處是 `K/scripts/inbox.py` 的 `tick()` 與 `queue_pending()`。
- 排程壞掉時的備援是 crontab，要使用者另外同意才裝，見 `docs/04b-install-order-accounts-sessions.md` 的 A4。來源的備援只排了 09:00 的清單，沒有排 16:00 的。來源機器的主控是 Claude Code，沒有裝這個備援。

短期的監控也可以用臨時的排程把固定訊息送回 Codex，做法在 `rules/optional/scheduling/codex-queue-systemd-monitoring.md`。

## 當工作代理

主控派工給 Codex 的步驟在 `K/SKILL.md` 與 `rules/model-collaboration/2-briefs-review-evidence.md`，大意是：

1. 先替任務跑 `task-order.py start <任務>`，留下開工紀錄。
2. 把簡報寫成檔案。
3. 用 Herdr 開一個窗格並啟動 Codex，模型與推理強度照 `./docs/agents/models.conf` 裡那個角色的設定。
4. 先在背景掛 `herdr-watch-agent.sh` 監看那個窗格，並用 `background-task.py pane-add` 登記。
5. 再用 `herdr agent prompt` 送出工作。
6. 代理做完把交件寫成檔案後停手；監看叫醒主控，並把代理的 session 編號記進任務目錄的 `agent-sessions.tsv`。交件與報告提交之後，窗格自動關掉。

主控是 Claude Code 時，第 4 步沒做，第 5 步會被 hook 擋下。送出的工作第一行寫了任務標記 `lens-run: <任務>`，或內文寫了 `docs/records/<任務>/` 的路徑時，第 1 步沒做也會被擋，判斷方式在 `K/scripts/start_guard.py` 的 `marked_tasks()` 與 `dispatch_tasks()`。窗格要開在新的分頁；用 `herdr pane split` 分割主控自己的分頁會被擋。

交件被退回時，主控開一個新窗格，用原本的 session 接回，Codex 的參數是 `resume <編號>`，唯讀審查在編號後面加 `-s read-only`。各 harness 的接回參數與驗證狀態在 `K/references/harness.md` 的「代理 session 與接回」。

## 代理定義的模型名

`.codex/agents/` 的三個定義寫死了模型：兩個執行用的是 `gpt-6-luna`，審查用的是 `gpt-6.1-sol`，見各檔的 `model` 鍵。`snapshot/repo/docs/agents/models.conf` 的執行角色是 `gpt-6.1-terra`，在 `MODEL_EXEC`；審查角色是 `gpt-6.2-sol`，在 `MODEL_REVIEW`。

來源的指南說模型只看 `models.conf`，而且現行的派工是主控經 Herdr 開 Codex 時直接指定模型，不經過這三個定義。新專案要嘛把定義改成和 `models.conf` 一致，要嘛不放這三個檔。

`models.conf` 的調查角色寫的是 Claude Code 的子代理。主控是 Codex 時這個角色要怎麼開，來源沒有寫。

## 家目錄的設定

`~/.codex/config.toml` 可能有金鑰，原檔沒有收；檔名、鍵名與另一台機器要怎麼辦，詳細的在 `docs/18-machine-records.md`。和這套流程有關的段落如下；值是個人的設定，來源機器的值不抄：

| 段落 | 內容 |
|---|---|
| 頂層 | 模型與審核方式。審核可以交給自動審核 |
| `[auto_review]` | 一段 `policy` 文字，是自動審核判斷要不要核准時照的規則 |
| `[features]` | 開 hook、記憶、目標、`prevent_idle_sleep`；`[features.multi_agent_v2]` 開新版多代理 |
| `[projects]` | 信任的目錄 |
| `[permissions.…]` | 自訂的檔案與網路權限 |
| `[mcp_servers]`、`[marketplaces]`、`[plugins]` | 外掛與 MCP；選用組「OpenViking 記憶」的外掛在這裡 |
| `[hooks.state]` | 每條 hook 的信任紀錄 |
| `[[skills.config]]` | 每筆關掉一個技能 |

同時執行緒的上限有兩個數字，在不同的段落：

- 家目錄 `[features.multi_agent_v2]` 的 `max_concurrent_threads_per_session`。
- 專案 `snapshot/repo/.codex/config.toml` 的 `[agents]` 底下同名的鍵是 15。

兩個鍵在不同段落，實際生效的是哪一個沒有驗證。

`~/.codex/hooks.json` 只有一條，開工時回報代理狀態給 Herdr，由 `herdr integration install codex` 產生。

`~/.codex/rules/` 是 Codex 的放行規則：寫在裡面的命令可以在沙盒外執行，不用每次問。通用版沒有要裝的放行規則。規則的寫法是 `prefix_rule`。

## 不用 Codex 時

來源的執行與審查都交給 Codex，所以沒有 Codex 的環境要改兩處，選用組「排程與撈漏」另有一處。下面是讀程式得到的，沒有人照這樣裝過。

- **派工守門。** `K/scripts/herdr-watch-guard.py` 的 `claude_start_reason()`：主控用 Herdr 開 Claude 的代理時，只放行兩種情況，一是模型等於 `models.conf` 的 `MODEL_SENSITIVE_REPORT`，二是命令帶著 `# herdr-claude: lead` 這個註解；其他一律擋下，訊息是「Herdr 只開 Codex 與 SENSITIVE_REPORT」。要讓 Herdr 開 Claude 當執行或審查的代理，得改這個函式放行的條件。目標專案沒有 `./docs/agents/models.conf` 時這項檢查不做。
- **角色設定。** `snapshot/repo/docs/agents/models.conf` 的 `MODEL_EXEC`、`MODEL_REVIEW`、`MODEL_REVIEW_HIGH` 是 Codex 的模型，註解寫明這三個角色由 Herdr 開 Codex。要改成目標環境有的模型，並一起改 `rules/model-collaboration/1-roles-tiers-models.md` 裡說哪個角色用哪種方式開的段落。調查角色 `MODEL_INVESTIGATE` 本來就是 Claude Code 的子代理，不用改。
- 〔選用：排程與撈漏〕**排程安裝。** `K/scripts/schedule-install.py` 的 `main()` 在安裝定時檢查的排程前一定要找得到 `codex` 這個命令，見 `docs/21-harness-contract.md`。
- **可以不做的。** `./.codex/` 不用放；`docs/04b-install-order-accounts-sessions.md` 的 A9 跳過；不啟用排程時 Codex 本身也不用裝。`K/SKILL.md` 的「2. 派工」整節寫的是 Herdr 開 Codex，照原樣留著，實際做法以改過的守門與 `models.conf` 為準，並把差別寫進安裝紀錄的「和 kit 不同的地方」。

## 要人做的事

- 登入 Codex。來源沒有寫步驟。
- 每個帳號在 Codex 的介面裡逐條信任專案的 hook。沒有信任就不會有開工的登記，這個 session 等於不存在。hook 的命令改過要重新信任。代理不去改家目錄的設定來繞過這一步。
- 要用臨時排程送訊息時，先確認 linger 已啟用，見 `rules/optional/scheduling/codex-queue-systemd-monitoring.md`。這是選用組「排程與撈漏」。
- 執行 `herdr integration install codex`。
