# harness 要提供的介面

工作流的腳本是照 Claude Code 的 hook 格式寫的。別的 harness 要接上來，要嘛照同樣的格式給輸入、收回傳，要嘛寫一支轉接程式。這一頁列出腳本實際讀什麼、回什麼、認哪些工具名稱與環境變數，以及第四種 harness 要改哪裡。

`docs/16-outside-the-harness.md` 的接點表講的是「要有哪些時機」，這一頁講的是「每個時機交換什麼」。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。內容是讀來源提交 `90b16a6e` 的程式得到的，沒有拿第四種 harness 實測過。

## 兩條路

- **寫轉接程式。** 建議走這一條。來源專案接 agy 就是這樣做的，agy 屬於選用組「agy」：一支程式把 agy 的事件轉成 Claude Code 的格式，執行 `snapshot/repo/.claude/settings.json` 裡對得上的 hook，再把結果轉回 agy 的格式。程式是 `snapshot/repo/.agents/hooks/claude-hooks-adapter.py`：輸入的轉換在 `to_claude()`，輸出的解讀在 `interpret()`，工具名稱的對照在開頭的 `TOOLS`。照它改成自己 harness 的欄位名稱，hook 呼叫的那些守門與登記腳本不用改。
- **照 Claude Code 的格式給。** harness 的 hook 本來就送同樣的欄位、認同樣的回傳時，直接用 `snapshot/repo/.claude/settings.json`。

兩條路都還有程式要改或要設定，見下面「登記成哪一種 harness」與「harness 的名稱寫死的地方」。

## 登記成哪一種 harness

hook 命令用 `agent-runs.py hook --harness <名稱>` 登記 session，名稱寫在設定檔的命令裡。`K/scripts/agent-runs.py` 的 `main()` 裡，`--harness` 只收 `claude-code`、`codex`、`agy`；同一段只在環境變數 `ACME_HOOK_HARNESS` 是 `agy` 時改登記成 agy。所以第四種 harness 不管走哪一條路，照原樣都會登記成 `claude-code`。有兩種處理方式：

- **不改程式，就當成 `claude-code`。** 轉接程式執行 hook 之前，把環境變數 `CLAUDE_PID` 設成 harness 那個程序的編號。程式用它判斷 session 還在不在，出處是 `K/scripts/agent-runs.py` 的 `harness_pid()`；不設的話登記的程序編號是空的。代價是程式會做四件只給 Claude Code 做的事，列在「harness 的名稱寫死的地方」的最後一列。
- **改程式，加一個名稱。** 要改三處：`K/scripts/agent-runs.py` 的 `main()` 裡 `--harness` 的名單、同一段 `ACME_HOOK_HARNESS` 的對照、`harness_pid()` 找程序的那一段。只改名單不夠：`harness_pid()` 把 `claude-code` 與 `agy` 以外的名稱都當成 Codex，往上找名叫 `codex` 的程序。

## 輸入：hook 從 stdin 收到的 JSON

每個事件都是一個 JSON 物件，從 stdin 進來。

| 事件 | 腳本會讀的欄位 | 讀的地方 |
|---|---|---|
| 全部 | `session_id`：只收英數與連字號，8～64 個字元。`hook_event_name`。 | `K/scripts/agent-runs.py` 的 `session()`、`hook()` |
| 全部 | `cwd`：專案的目錄。幾支守門拿它當工作目錄去查任務；合併監看程式後的提醒沒有它會出錯 | `K/scripts/start_guard.py` 的 `main()`；`K/scripts/ask-card-guard.py` 的 `merge_notice()`；`K/scripts/pane-commit-hook.py` 的 `main()` |
| 全部 | `agent_id`：這個事件發生在子代理裡才有。腳本靠它跳過子代理，工具前後與回覆結束的事件都要帶 | `K/scripts/inbox.py` 的 `main()`；`K/scripts/ask-card-guard.py` 的 `stop()` 與 `merge_notice()`；`snapshot/repo/.claude/hooks/zh-reply-guard.py` 的 `main()` |
| `SessionStart` | `source`：腳本不讀。hook 設定的比對規則會拿它比對，例如 Codex 的設定用 `startup`、`resume`、`clear` | `snapshot/repo/.codex/hooks.json` |
| `UserPromptSubmit` | 工作流的腳本只用共同欄位 | — |
| `PreToolUse` | `tool_name`、`tool_input`。執行命令的工具要有 `tool_input.command`；開子代理的工具要有 `tool_input.prompt`；寫檔的工具要有 `tool_input.file_path`，加上 Write 的 `content` 或 Edit 的 `old_string`、`new_string`、`replace_all` | `K/scripts/start_guard.py` 的 `main()`；`snapshot/repo/.claude/hooks/shared-git-guard.py` 的 `main()`；`snapshot/repo/.claude/hooks/memory-index-guard.py` 的 `check()` 與 `result_text()` |
| `PostToolUse` | 上面兩個，加 `tool_response`。可以是物件，也可以是 JSON 字串。執行命令的工具，回應裡要有 `stdout`；腳本另外看 `exitCode`、`interrupted`、`is_error` 判斷命令有沒有成功 | `K/scripts/agent-runs.py` 的 `hook()`；`K/scripts/ask-card-guard.py` 的 `merge_notice()` |
| `Stop` | `last_assistant_message`：這一輪最後一則回覆的全文。`stop_hook_active`：這一輪是不是被 hook 要求重寫後的那一輪 | `snapshot/repo/.claude/hooks/zh-reply-guard.py` 的 `main()`；`K/scripts/ask-card-guard.py` 的 `stop()` |
| `SubagentStart`、`SubagentStop` | `agent_id`、`agent_type`、`parent_agent_id`。Codex 另外要 `transcript_path`，程式讀那個檔的第一行 | `K/scripts/agent-runs.py` 的 `codex_meta()`、`hook()` |
| `SessionEnd` | 只用到共同欄位 | `K/scripts/agent-runs.py` 的 `hook()` |

子代理的事件沒有也能運作，少的是「哪件任務有子代理在跑」的登記。`SessionEnd` 沒有時，程式靠 harness 的程序還在不在判斷 session 結束了沒有。

## 輸出：hook 怎麼回

| 要做的事 | 腳本印到 stdout 的內容 | 出處 |
|---|---|---|
| 帶一段文字給模型 | `{"hookSpecificOutput": {"hookEventName": "<事件>", "additionalContext": "<文字>"}}` | `K/scripts/agent-runs.py` 的 `context()` |
| 擋下一個工具呼叫 | `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "<理由>"}}` | `K/scripts/start_guard.py` 的 `main()` |
| 回覆結束時要求重寫 | `{"decision": "block", "reason": "<理由>"}` | `snapshot/repo/.claude/hooks/zh-reply-guard.py` 的 `main()`；`K/scripts/ask-card-guard.py` 的 `stop()` |
| 沒有意見 | 什麼都不印，結束碼 0 | 大部分的 hook |

結束碼的意思，照轉接程式 `interpret()` 的解讀：

- 結束碼 2 是擋下，理由在 stderr。
- 其他非零的結束碼當成沒有意見。
- 結束碼 0 而且 stdout 不是 JSON 時，`SessionStart` 與 `UserPromptSubmit` 的輸出整段當成給模型的文字。

設定檔裡還有兩個 hook 的屬性要 harness 支援：

- `async`：在背景跑，不等它結束，也擋不了任何事。
- `asyncRewake`：在背景跑；它以結束碼 2 結束時，harness 把輸出當成新訊息、叫醒閒置的 session。等待程式靠它，見 `docs/07-harness-claude-code.md` 的「叫醒」。沒有對應能力的 harness 不能用等待程式。

Codex 的 hook 設定在 `snapshot/repo/.codex/hooks.json`。Codex 送進來的欄位、認不認得上面的回傳格式，來源沒有留下紀錄。程式對 Codex 與 Claude Code 印的內容相同。

## 寫死的工具名稱

hook 設定用正規式比對工具名稱，程式裡也直接比對。harness 的工具名稱不同時，在轉接程式裡對照成下面的名字。

| 名稱 | 用來做什麼 | 設定的位置 | 程式的位置與要求 |
|---|---|---|---|
| `Agent`、`Task` | 開子代理 | `snapshot/repo/.claude/settings.json` 的 `matcher`：`PreToolUse` 的 `^(Agent\|Task)$`、`PostToolUse` 的 `^(Agent\|Task\|TaskStop)$` 與 `inbox.py claude-hook` 那一組 | `K/scripts/start_guard.py` 的 `main()` 讀 `tool_input.prompt`。`K/scripts/agent-runs.py` 的 `hook()` 要回應裡有 `agentId`，而且要和子代理開始事件的 `agent_id` 是同一個編號，任務才連得到子代理 |
| `TaskStop` | 停掉子代理 | 同上 `PostToolUse` 的 `^(Agent\|Task\|TaskStop)$` | `K/scripts/agent-runs.py` 的 `hook()` 讀 `tool_input.task_id` |
| `Bash` | 執行命令 | 同上 `PreToolUse` 的 `^Bash$` 與 `^(Bash\|Grep\|Glob)$`，`PostToolUse` 的 `^Bash$` 與 `inbox.py claude-hook` 那一組 | 各守門讀 `tool_input.command` |
| `Grep`、`Glob` | 搜尋 | 同上 `PreToolUse` 的 `^(Bash\|Grep\|Glob)$` | 共用工作目錄的 git 守門比對到這兩個工具，但只檢查 `Bash`，這兩個直接放行 |
| `SendMessage` | 傳訊息給別的 session | 啟用選用組「多個主控」時加回的 `PreToolUse` 的 `^SendMessage$` | 只有選用組「多個主控」的顧問聯絡守門用到，它讀 `tool_input.to` 與 `tool_input.message` |
| `Write`、`Edit` | 寫檔 | 同上 `PreToolUse` 的 `^(Write\|Edit)$`，`PostToolUse` 的 `inbox.py claude-hook` 那一組 | `PreToolUse` 是記憶索引守門，讀的欄位見上面的輸入表。`PostToolUse` 那一條在工具執行後檢查下一次叫醒排了沒有，沒排就提醒；只有單次叫醒鏈用到 |
| `CronCreate`、`CronDelete`、`CronList` | session 內的排程 | 同上 `PostToolUse` 的 `inbox.py claude-hook` 那一組 | `K/scripts/claude-wake.py` 的 `post_tool()`：`CronCreate` 的輸入要和程式提議的參數完全相同，回應要有 `recurring` 與 8 個十六進位字元的 `id`；`CronDelete` 的回應要有 `id`；`CronList` 的回應要有 `jobs`，每筆有 `id`、`prompt`、`cron` |
| `collaborationinterrupt_agent` | Codex 中斷子代理 | `snapshot/repo/.codex/hooks.json` | `K/scripts/agent-runs.py` 的 `hook()` 讀 `tool_input.target` |

`CronCreate` 那一組只有單次叫醒鏈用到，屬於選用組「排程與撈漏」。harness 沒有 session 內的排程時，主控要用別的方式叫醒，見下面「主控怎麼被叫醒」。

## 環境變數

| 變數 | 誰設的 | 腳本拿它做什麼 | 位置 |
|---|---|---|---|
| `CLAUDE_CODE_SESSION_ID`、`CODEX_THREAD_ID`、`CODEX_COMPANION_SESSION_ID` | harness | 主控自己執行工作流的命令時，沒有帶 session 編號就從這三個變數依序找 | `K/scripts/agent-runs.py` 的 `session()`；`K/scripts/background-task.py` 的 `env_session()`；`K/scripts/herdr-agents-status.sh` 開頭設 `SID` 的那一行；`K/scripts/herdr-watch-agent.sh` 開頭設 `SID` 的那一行。`K/scripts/inbox.py` 的 `tick()` 在排程裡把它們清掉 |
| `CLAUDE_PROJECT_DIR` | harness；轉接程式也會設 | hook 命令用它組腳本的路徑；有的腳本自己也讀 | `snapshot/repo/.claude/settings.json` 的各條命令；`K/scripts/ask-card-guard.py` 的 `stop()`、`missing_card()`、`record_block()`；`K/scripts/herdr-watch-guard.py` 的 `main()` |
| `CLAUDE_PID` | Claude Code | 判斷 harness 的程序還在不在 | `K/scripts/agent-runs.py` 的 `harness_pid()` |
| `ACME_HOOK_HARNESS` | 轉接程式 | 值是 `agy` 時，登記成 agy | `K/scripts/agent-runs.py` 的 `main()` |
| `HERDR_PANE_ID`、`HERDR_WORKSPACE_ID`、`HERDR_TAB_ID` | Herdr | 開工時記下主控在哪個窗格；派工守門用窗格與分頁判斷是不是在分割主控自己的分頁 | `K/scripts/agent-runs.py` 的 `hook()`；`K/scripts/herdr-watch-guard.py` 的 `main()` |
| `HERDR_SOCKET_PATH` | Herdr | 安裝排程時寫進單位檔，排程才找得到 Herdr | `K/scripts/schedule-install.py` 的 `main()` |
| `HERDR_BIN`、`CODEX_BIN`、`HERDR_ACTIVE_FILE` | 使用者，選用 | 前兩個換掉 `herdr`、`codex` 這兩個命令的位置；第三個換掉派工中清單的位置，沒設就用這個 session 的 `panes.tsv` | `K/scripts/background-task.py` 開頭的 `HERDR`；`K/scripts/inbox.py` 的 `queue_pending()`；`K/scripts/herdr-agents-status.sh` 開頭設 `ACTIVE` 的那一行 |

第四種 harness 沒有自己的 session 編號變數時，hook 這一邊不受影響，因為編號從 stdin 的 `session_id` 來。受影響的是主控手動執行的命令：每一個都要自己帶 session 編號，或在上面四處各加一個變數名稱。

## harness 的名稱寫死的地方

這幾處轉接程式幫不上，加一種 harness 要改程式或設定。

| 位置 | 寫死什麼 | 不改會怎樣 |
|---|---|---|
| `K/scripts/agent-runs.py` 的 `main()` | 登記用的名稱只有三個 | 見上面「登記成哪一種 harness」 |
| `K/scripts/agent-runs.py` 的 `harness_pid()` | 判斷 harness 還活著：`claude-code` 讀 `CLAUDE_PID`；其他一律往上找名叫 `codex` 或 `agy` 的父程序 | 找不到程序時，程式把 session 當成還活著，出處是同一個檔的 `alive()`。這個 harness 又沒有 `SessionEnd` 的話，關掉的 session 會一直被當成還在：定時檢查繼續替它寫提醒，也繼續把它算成負責的主控 |
| `K/templates/scope.conf` 的 `FALLBACK_LEAD_HARNESS` 與它上面一行的註解 | 主控的 harness 只有 `claude-code` 與 `codex` 兩個值，預設是前者 | 見下面「主控怎麼被叫醒」 |
| `K/scripts/background-task.py` 的 `RESUME_ARGS`，`cmd_pane_record_session()` 與 `cmd_pane_close_delivered()` 讀它 | 接回舊 session 的命令列參數。鍵是 Herdr 回報的代理名稱，來源有 `codex`、`claude`、`grok`、`agy` 四個 | 交件後自動關窗格不會關這種代理的窗格，退件也接不回原來的 session。要加的鍵是 Herdr 的 `agent get` 回報的名稱，不是登記用的名稱 |
| `K/scripts/herdr-agents-status.sh` 開頭的說明與設 `KINDS` 的那一行 | 定時檢查預設只列 `codex` 與 `claude` 兩種代理 | 這種代理停住了不會被列出來。用設定鍵 `FALLBACK_AGENT_KINDS` 加，不用改程式 |
| `K/scripts/herdr-watch-guard.py` 的 `claude_start_reason()` | 派工前的模型檢查只看 `herdr agent start --kind claude` 這種命令 | 在 Herdr 開別種代理當工作代理時，沒有模型檢查 |
| `K/scripts/schedule-install.py` 的 `main()` | 安裝定時檢查的排程前一定要找得到 `codex` 這個命令 | 不用 Codex 的機器，排程安裝會停在這裡 |
| `K/scripts/agent-runs.py` 的 `hook()` 與 `context()` | 四件只在登記成 `claude-code` 時才做的事：回覆結束時把事件行推到 Discord、記下這一輪停了、子代理開始時提醒重排叫醒、開工與使用者送出訊息時提醒排下一次叫醒 | 登記成別的名稱時這四件都不做。登記成 `claude-code` 時四件都做，叫醒的提醒要照下一節關掉 |

Herdr 回報的代理名稱和登記用的名稱是兩套：Claude Code 在 Herdr 叫 `claude`，登記時叫 `claude-code`。agy 在 `herdr integration` 裡叫 `antigravity-cli`，接回參數的鍵卻是 `agy`。`K/references/harness.md` 的「代理 session 與接回」寫 agy 的接回在 Herdr 的窗格裡測過，所以 Herdr 的 `agent get` 回報的應該是 `agy`；這次沒有另外查證。

## 主控怎麼被叫醒

〔選用：排程與撈漏〕

定時檢查把提醒寫進收件匣之後，怎麼讓閒置的主控去讀，每種 harness 不一樣。

| 主控的 harness | 做法 | 位置 |
|---|---|---|
| Claude Code | 主控用 `CronCreate` 排下一次醒來，或用等待程式 | `K/scripts/claude-wake.py`；`K/scripts/inbox-wait.py` |
| Codex | 排程執行 `codex queue --thread <session 編號> --message <文字>`，把訊息排進那個 session | `K/scripts/inbox.py` 的 `tick()` 與 `queue_pending()` |
| agy | 沒有做。來源專案不讓 agy 當主控 | `docs/09-harness-agy.md` |

第四種 harness 當主控時，範圍設定裡的 `FALLBACK_LEAD_HARNESS` 這樣填：

- **有外部命令能把一則訊息送進指定的 session。** 在 `K/scripts/inbox.py` 的 `tick()` 判斷 `FALLBACK_LEAD_HARNESS` 是 `codex` 的那一段照 Codex 的寫法加一個分支與一個新的值，`FALLBACK_LEAD_HARNESS` 填那個值。
- **沒有這種命令。** 留 `claude-code`，另外把 `FALLBACK_CLAUDE_DELIVERY` 設成 `channel`。`K/templates/scope.conf` 裡 `FALLBACK_CLAUDE_DELIVERY` 上面的註解寫這個值不建排程、不啟動等待程式，收件匣與 hook 照舊。提醒只在開工與使用者送出訊息時出現，閒置時叫不醒。這種 harness 當工作代理可以，當主控會漏掉沒有人在場時到期的事。這一點是讀範本的說明得到的，沒有實測。
- 不要只留預設值，也不要把這個鍵刪掉。兩種情況程式都會把它當成用排程叫醒的 Claude Code，在 hook 的輸出裡叫它建一個它沒有的排程；刪掉時會退回登記的名稱，出處是 `K/scripts/claude-wake.py` 的 `enabled()`。

## Herdr 與任務系統也要認得這個 harness

- **Herdr。** 派工、監看、定時檢查都靠 Herdr 知道窗格裡的代理是忙是閒。Herdr 用 `herdr integration install <harness>` 替每種 harness 裝一條回報狀態的 hook。Herdr 不支援的 harness，窗格的狀態讀不到，只能靠交件完成檔知道做完了沒有。Herdr 0.9.5 的 `herdr integration status` 列出 18 種：`pi`、`omp`、`claude`、`codex`、`copilot`、`devin`、`droid`、`kimi`、`opencode`、`kilo`、`hermes`、`qodercli`、`qwen`、`cursor`、`mastracode`、`antigravity-cli`、`grok`，以及標成實驗性的 `letta`。來源機器裝了其中 6 種：`claude`、`codex`、`antigravity-cli`、`grok`、`pi`、`opencode`。
- **Beads 的開工脈絡。** Claude Code 用 `bd prime --hook-json`，Codex 用 `bd codex-hook <事件>`，兩者印的格式不同。agy 是另外寫一支 `snapshot/repo/.agents/hooks/beads-context.sh` 把內容轉成 agy 的格式，並處理「接續舊對話不會觸發開工事件」。第四種 harness 照這一支改。

## 接上之後先驗這幾件

`docs/12-verify-checklist.md` 的檢查是照三種 harness 寫的。別的 harness 先驗下面五件，再照那一頁能套用的部分做。

1. 開一個 session，`.background-task/runs/` 底下出現這個 session 的紀錄檔，第一筆是 `session_start`，`harness_pid` 不是空的。空的表示沒有照「登記成哪一種 harness」處理。
2. 建好這個 session 的 `scope.conf`，在收件匣放一個到期的項目，送出一則訊息：模型看得到那段提醒。
3. 派一個提示第一行帶任務標記、但任務沒有開工紀錄的子代理：被擋下，理由提到 `task-order.py start`。任務編號的前綴要先改成自己的，不然這條守門對不到任何任務，見 `docs/11-adjustments.md` 的「任務編號的前綴」。
4. 讓模型用英文回一大段：被要求用繁體中文重寫，而且只要求一次。使用者不用中文時這條守門要拿掉，見 `docs/11-adjustments.md` 的「使用者不用中文時」。
5. 關掉 session，或等程序結束：定時檢查不再把它當成還在。

任何一件沒有反應時，先看 `.background-task/runs/hook-errors.log`。hook 的命令結尾多半寫成壞掉就放行，不會自己報錯。
