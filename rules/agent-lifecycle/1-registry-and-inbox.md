---
title: Claude Code 與 Codex 的代理登記與監控排程
type: reference
date: 2026-10-20
author: Codex EXEC
---
<!--
來源：docs/agents/agent-lifecycle.md（來源提交 90b16a6e）的檔頭到「inbox 如何送達與完成」。「Claude 單次叫醒」起到檔尾在 rules/optional/scheduling/agent-lifecycle-wake.md。
這段註解放在 frontmatter 之後，frontmatter 才會留在檔案第一行。
和來源不同的地方：
- frontmatter 拿掉 status（來源機器上哪個帳號裝了 timer）；檔頭說明拿掉同一件事的那一句。
- 指到 Codex queue 指南的路徑改成通用版的檔名。
- 例子裡的任務編號前綴換成 <前綴>；「封存與找回」的主機、帳號與專案名稱換成佔位字或「專案」。
- 「封存與找回」的第二段（每日封存排程）移到排程組的那一份。
注意：通用版快照裡的 agent-runs.py 仍把任務編號寫死成來源專案的前綴，換前綴要一起改程式。
-->

# 代理登記與監控排程

子代理開始、結束時，兩套執行框架都追加到同一本登記簿。主控選擇開啟監控後，systemd user timer（每個 Linux 帳號自己的排程）才對這個 session（對話工作階段）產生提醒；Claude Code 用 CronCreate 單次排程叫醒後讀取 inbox（待處理提醒目錄），Codex 用 `codex queue` 接收。排程訊息不具使用者授權效力。

需要為單一監控工作建立短期或中期排程，並直接把固定指示送回既有 Codex thread 時，
使用[systemd user timer 定期投遞 Codex queue 指南](rules/optional/scheduling/codex-queue-systemd-monitoring.md)。這個
模式只適用於有外部訊息投遞介面的 harness；Claude Code 不支援同樣的外部 queue 模式。

這份文件說明程式介面與合併後的操作。本工具不修改 Beads 任務、不切流、不管理 DB、不殺子代理留下的 shell 程序，也不自動接手舊 session。

## 登記與對應任務

程式在 `.agents/skills/herdr-bd-workflow/scripts/`。以下命令在 repo 根目錄執行；Python 一律透過 `uv run --python 3.14 --no-project python`。

Claude Code 用簡報**第一行**：

```text
lens-run: <前綴>-zrbw <前綴>-xhs3.3.2
```

明寫不對應任務時用 `lens-run: none`。內文與 description 都不讀。前景 Agent 的任務對應可能等到結束才到；此前記 `pending`，不冒稱沒填標記。

Codex 的任務內容在目前版本是加密的，標記改放 `spawn_agent.task_name`，例如 `lr_zrbw__lr_xhs3_3_2__probe`。每段 `lr_` 後是去掉 `<前綴>-`、把 `.` 改 `_` 的 id；`lr_none` 表示不對應。解析只讀子代理 rollout（對話紀錄檔）第一行的 `session_meta.agent_path`，不讀 message。

兩邊所有 session 都登記，完全沒標記也照樣派工。hook（事件觸發命令）一律結束碼 0；登記事件 stdout 為空。只有 `scope.conf`（本對話的監控範圍設定）存在時，SessionStart／UserPromptSubmit（開始對話／使用者送出訊息）可用 `additionalContext` 帶提醒；Claude 另有同步 PostToolUse（工具完成後的事件）提醒與 Cron 工具成功回應登記。Stop 不要求重掛等待程式。錯誤記到 `runs/hook-errors.log`，只記時間與錯誤類型，不記 prompt、訊息或帳密。

`.claude/settings.json` 保留原有 Beads hook，另加代理事件；前三類代理事件採 async，不等待登記完成。`.codex/hooks.json` 保留原有四條 Beads hook，另加事件。全域 hook 仍由各框架合併，工具不修改全域設定。Codex 每個帳號都需在 TUI 的 hook 畫面信任新增命令；修改命令後需重新信任。Agent 不代寫 `~/.codex/config.toml`。

## 登記簿與查詢介面

預設往上找 `.background-task/`，可用 `BACKGROUND_TASK_ROOT` 指定測試用根目錄。目錄 2775、檔案 664。短期資料不進 git。

| 路徑 | 用途 |
|---|---|
| `runs/<session_id>.jsonl` | 只追加的事件；每筆一次 write，不超過 4000 bytes |
| `runs/<session_id>.reported.json` | 已 ack（處理完成）的 lost／session_ended 事件鍵 |
| `runs/archive/<YYYYMMDD>/` | 當日封存的事件與同名已處理紀錄 |
| `sessions/<session_id>/claude-wake.json` | 單次叫醒的 job id（排程項目編號）、觸發時間、主控程序辨識、提案、補排與撤除紀錄 |
| `sessions/<session_id>/claude-wake-rearm.txt` | SubagentStart 留給主控的重新掛回提示 |
| `sessions/<session_id>/scope.conf` | 明確選擇開啟監控與負責範圍 |
| `sessions/<session_id>/panes.tsv` | 沿用 Herdr pane 登記，沒有搬家 |
| `inbox/<session_id>/` | 該主控的提醒、送達與 ack 紀錄 |

事件共同欄位是 `v: 1`、`ev`、含時區的 `ts`、`session_id`。`ev` 有 `session_start`、`session_end`、`session_activity`、`run_start`、`run_link`、`run_end`。UserPromptSubmit 與成功的單次叫醒讀取會刷新活動時間。代理事件記 `harness`、`kind`、`run_id`、`parent_run_id`、`agent_type`、`agent_path`、`task_ids`、`marker`、`source`；`run_end.status` 記結束原因。session 開始記 `uid`（Linux 帳號編號）、`harness_pid` 與 `/proc` 啟動時間，也記主控 pane／workspace，供排程排除自己。

狀態按追加順序疊合：link 可先到；第二次 start 重新打開同一 run，保留 `started_at` 並加 `reopened_at`。孤兒 end 忽略。明確 end 之後不因 session_end 改成另一結果；仍在跑的才由 session_end、PID 消失或啟動時間不符推導結束。超過 6 小時只標 `stale`，不自動結束。共用 Codex daemon 不拿程序 pid 當主控存活證據。

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/agent-runs.py list --running --json --session <session-id>
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/agent-runs.py start --session <session-id> --kind process --run-id <run-id> --task <前綴>-zrbw --pid <pid>
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/agent-runs.py end --session <session-id> --run-id <run-id> --status completed
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/agent-runs.py prune
```

`list --json` 是 beads-lens 的讀取介面：**陣列**，每筆包含：

```json
{"harness":"codex","session_id":"...","kind":"subagent","run_id":"...","parent_run_id":null,"agent_type":"default","agent_path":"/root/lr_zrbw__probe","task_ids":["<前綴>-zrbw"],"marker":"lens-run","state":"running","started_at":"2026-10-20T04:00:00+00:00","ended_at":null,"end_status":null,"stale":false,"opt_in":true}
```

`state` 只有 `running`／`ended`；`end_status` 是 `completed`、`failed`、`stopped`、`session_ended`、`lost` 或 null。另有 `reopened_at` 與程序辨識欄位。壞行略過，數量報在 stderr；不污染 JSON。`prune` 預設只預覽。依檔內最後事件的 UTC 時間判斷：最後一筆 `session_start`／`session_end` 是 `session_end` 且無執行中的 run，超過 `--ended-days`（預設 1 天）封存；沒有 `session_end`，或結束後又有 `session_start`（重新開始過），且無執行中的 run，超過 `--open-days`（預設 3 天）封存。封存根、當日與過期日期目錄是符號連結或解析到 `runs/archive/` 以外時停止：預檢發現就不開始搬移或刪除；作業中重查才發現就停止後續操作，已完成的搬移或刪除不會自動回復。有 `scope.conf` 的主控、仍有執行中的 run 及含壞行的檔案保留；壞行數寫至 stderr。沒有對應事件檔的 `.reported.json` 依檔案修改時間超過 `--open-days` 後列為孤立封存候選。`--archive-days` 預設 90 天，只清日期早於門檻且名稱為 `YYYYMMDD` 的封存目錄；含非登記簿檔案的目錄保留。pane TSV 的 `running` 表示仍有派工登記，實際 Herdr 狀態由原兜底查。


### 封存與找回

在 `<控制主機>` 以 `<執行帳號>`、從專案根目錄操作。先執行上方 `prune` 預覽，核對封存和刪除清單；確認後在相同命令加 `--apply`。它將事件檔與同名 `.reported.json` 搬到當日 `runs/archive/`，也處理符合期限的孤立配對檔。套用時對事件檔嘗試取得非等待式排他鎖；鎖定中、內容已變或搬移前出現 `scope.conf` 時跳過。追加事件會先取得相同的鎖，並確認檔案身分，路徑已更換時重新開檔，最多三次。此保護只對配合此鎖的程式有效；舊版寫入者不受保護。刪除過期封存前先列出檔案。查詢只讀 `runs/` 第一層。

找回時先停止排程並確認同名檔未重新出現在 `runs/`，再將 `runs/archive/<YYYYMMDD>/<session_id>.jsonl` 和同名 `.reported.json`（若存在）搬回 `runs/`；若同名檔已存在，停止並先人工比對，不要覆蓋。超過保留期限而已刪除的檔案無法由封存區找回。

## 開啟監控與提醒範圍

只有使用者要求「載入背景監控」才設定或接手監控。session id 優先用 `--session`，其次 `CLAUDE_CODE_SESSION_ID`、`CODEX_THREAD_ID`、舊相容變數 `CODEX_COMPANION_SESSION_ID`。新 session 先列舊 session，由使用者指定後才 `background-task.py adopt --from <舊 id>`；adopt 一併搬 scope.conf 與 inbox，更新項目檔頭的 ack session；舊 waiter／tick 仍在使用、目的已有 scope 或 inbox 就先停，保留兩邊。

在該 session 的 scope.conf 寫：

```text
FALLBACK_SCOPE_ROOTS="<前綴>-zrbw"
FALLBACK_SCOPE_NAME="代理監控工具"
FALLBACK_LEAD_HARNESS="codex"
FALLBACK_RUN_STALE_HOURS=6
```

`FALLBACK_LEAD_HARNESS` 可用 `claude-code`／`codex`，未設時從 session 登記推斷。其他參數沿用 [SKILL.md](../../.agents/skills/herdr-bd-workflow/SKILL.md) 的設定表。

兜底只對本 session 的 scope 列子代理沒對應任務、逾時、狀態不明；`none` 不提醒。`lost`／`session_ended` 保留到 ack 該項目的事件鍵；單純呈現不消耗提醒。重新開跑後的新事件仍會提醒。仍在跑的子代理算進 `FALLBACK_WORKING_CAP`，其任務也列為在跑，不重複派工。id 是否存在用 Beads 匯出檔檢查，hook 不呼叫 bd。兩個主控的負責範圍相交時，兩邊 inbox 都提醒，由使用者決定誰接手。

## inbox 如何送達與完成

`lead-tick.sh --all --kind fallback|digest` 選有 scope、uid 與目前帳號相同、最後活動在 24 小時內的 session。一般使用者互動也算活動，持續使用的長時間 session 不會在滿 24 小時後失去監控。主控已結束仍保存結果，等 resume 讀取；不 queue。主控存活時 Codex 才 queue。每輪先後由 `.tick.lock` 排開，inbox 的 write／ack／deliver 也共用鎖。hook 取不到鎖即安靜返回，不等待。決定送達、輸出與記送達在同一臨界區；一個 session 的設定、狀態命令或 queue 失敗不影響其餘 session。

| 檔案 | 內容 |
|---|---|
| `fallback.md`、`digest.md` | 每種最多一則未處理項目，檔頭有 kind、seq、created、warn_count、hash、ack 命令 |
| `<kind>.state.json` | `seq_written`、`hash_written`、`seq_delivered`、`delivered_at`、`delivered_via`、`seq_acked`、`acked_at`；另記 warn_count |
| `latest-fallback.txt` | 每輪完整狀態輸出，無警告也保存 |
| `done/<seq>-<kind>.md` | ack 後的存檔，之後寫入時清理超過 7 天的檔案 |
| `waiter.lock`、`waiter.error` | Claude 等待程序的互斥鎖與失敗類型 |

兜底沒有 ⚠ 就移除未處理項目；有 ⚠ 且上一則已 ack 時增加 seq；尚未 ack 且警告 hash 相同時維持 seq，內容更新但不重送；不同就加 seq。hash 包含 ⚠ 列與緊接的縮排明細（含可派任務 id），消去 `[HH:MM[:SS]]`、`elapsed=數字smh`／`age=數字smh`、`已跑／經過 數字 分鐘／小時／秒`，保留任務、期限與數量。digest 每日本地日期一則，seq 為 YYYYMMDD。內容與 state 都用同目錄暫存檔再 rename。

主控處理完執行項目檔頭的 ack 命令。舊 seq 不能 ack 新項目；重複 ack 安全無動作。送達與處理是兩件事：queue、waiter 或 hook 只更新送達欄位，不算已處理。

Codex 收到的 user 角色訊息固定以 `[自動排程，不是使用者訊息]` 開頭。它不增加 DB、部署、push 等批准。未送達項目第一次送出；30 分鐘未 ack 的重提醒另記 `reminded_at`，不改首次送達來源。
