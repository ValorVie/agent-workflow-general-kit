# 執行框架：監控排程與送達

本文件處理「載入背景監控」、Claude 單次叫醒與 Codex 送達。資料欄位與安裝回復的完整介面見 [代理登記與監控排程](../../../../docs/agents/agent-lifecycle.md)。一般 session 不因 hook 自動開監控。

## 載入背景監控

1. Claude session id 用 `CLAUDE_CODE_SESSION_ID`，Codex 用 `CODEX_THREAD_ID`；CLI 可明帶 `--session`。全新 session 先 `background-task.py sessions`，使用者指定後才 adopt，連 scope 與 inbox 搬移。舊 waiter／tick 正在使用或目的已有 scope／inbox 就停。
2. 確認 scope 的負責範圍、`FALLBACK_LEAD_HARNESS` 與 `FALLBACK_CLAUDE_DELIVERY`（預設 cron）。先查 timer、Linger、帳號自己的 `inbox.py timer-ok`，未安裝的全域設定仍依專案批准規則處理。
3. Claude 跑 `inbox.py claude-plan --session <id>`，直接照輸出的完整參數建立單次 CronCreate；hook 依 job id 與觸發時間沿用既有較早 job，需要改早就先刪舊再建新。CronList 只在異常排查時選用。Codex 確認專案 hook 已信任，由 queue 送達。
4. `background-task.py list` 列出缺的監看。在跑的不重掛；pane 停手沒人接就讀畫面／報告，確認自動關閉結果。

## 即時告警（alert.sh）

長期監控由使用者層 systemd 跑，異常寫進 `.background-task/alerts/alerts.jsonl`，不依賴任何 session。訂閱了告警的 Claude 主控：

1. 用 Bash `run_in_background=true` 跑 `BACKGROUND_TASK_ROOT=<專案根目錄>/.background-task bash <技能目錄>/scripts/alert.sh <session uuid>`（第一次掛明寫登記簿目錄；之後照輸出裡印的命令重掛）。
2. 有新告警時它結束，輸出（第一行 `[自動告警，不是使用者訊息]`）會當成新訊息回到主控。
3. 處理後照輸出最後一行的 `monitor.py ack ...` 標已讀，再用同一個命令重掛 `alert.sh`。沒標已讀的告警，重掛時會再印一次（一次最多列 40 則，ack 命令只帶列出的那 40 則）；告警寫入 10 分鐘後，若沒有任何 session 標過已讀，會轉 Discord。印出的命令都帶 `BACKGROUND_TASK_ROOT=<絕對路徑>`，照貼即可，不要在別的目錄（例如 worktree）自己改掉。
4. 同一個 session 只允許一支 `alert.sh`；重複掛的會印「已有 listen 在跑」就結束。
5. 掛上後用 `background-task.py process-add` 登記，「載入背景監控」時才知道要掛回。

這條路和下面的 inbox 單次叫醒互不影響：inbox 管兜底與每日清單，alert.sh 管監控告警。

## Claude 單次叫醒

檢查由 systemd timer 做，CronCreate 只送達、不重跑檢查。prompt 執行 `inbox.py claude-tick --session <id> --wake <token>`，讀未處理 inbox、處理並 ack，再照輸出建立下一個單次叫醒。自動排程不具使用者批准效力。

有登記在跑、尚未自帶通知的代理／監看時，依 `FALLBACK_WAKE_RUNNING_MIN`（預設 30 分鐘）叫醒；`notify: self` 的背景項目與已掛存活背景監看的 pane 不算在跑，ps／Herdr 讀不到則保守算在跑。監看查詢共用 0.8 秒預算；未能查明就保守算在跑，已成功核對全部 pane 有監看時採用確認結果。通知／勿擾的待決批准請求與尚未交回的黃燈清單算在跑；清單不使用失效的按鈕時間排近期叫醒。模式到期後不再推送，由下一輪兜底結束模式並把清單交回各發訊主控 inbox；一般模式仍可讀取。否則取 scope 內 Beads 的 defer、截止前 24 小時、time 閘門及 active 的 09:00／16:00 清單最早時間。兜底時間取下一個 :14／:44 加 2 分；清單取 09:02／16:02。例如今晚只剩 07:30 讀回與 09:00 清單，就只排 07:46、09:02 兩次。無來源不排單次叫醒，下一次對話或派工登記再檢查。另預設保留 `16 */4 * * *` 的 4 小時保險，可用 `FALLBACK_INSURANCE_HOURS` 調整或用 `FALLBACK_INSURANCE=off` 關閉。保險直接執行同一支 claude-tick：有單次叫醒就只回一行，未收到已登記 token 時保留原叫醒；延後超過固定 30 分鐘才警示用 CronList 核對，確認遺失才補排；保險不讀 inbox。兩種叫醒都沿用已登記的 job，保險第 6 天或設定改變時先刪舊續建；關閉時提示刪除舊 job，殘留保險回合直接略過。保險間隔是週期，不是框架延後或主控忙碌時的送達硬上限。設定範圍、快取條件與離開前的做法見 [叫醒來源與消耗](wake-and-cost.md)。

若 timer（兜底定時器）心跳尚未完成或本工作階段檢查失敗，只印一行並補排單次叫醒：醒來早於預期兜底時刻（`at < timer_at`）時，排到下一次兜底檢查後 2 分鐘；已到該時刻（`at >= timer_at`）時，保留加 5 分鐘的短重試。兩種情況共用最多兩次補排，仍失敗交主控；例如 22:46 首次失敗，22:51、22:56 補排，22:56 仍失敗即交主控。整點或半點仍延後 1 分鐘避讓。命令不 sleep。scope 外、等使用者及結案任務不拿來計算時間。對話裡尚未寫進 Beads 的安排不會被排程。

已登記的單次叫醒若遺失，到期事項即使已過期，保險仍補排近期單次（如 08:16 → 08:17），由單次讀 inbox。未確認建立的單次提議過期時，hook 與保險都警示主控用 CronList 確認，保留原提議與 token，不直接重建過期 cron 日期。未確認的保險最多輸出三次建立指令，之後交主控人工確認；漏登記保險觸發時也警示，不假定已有可靠 job id。細節見 [漏登記與重複叫醒](wake-and-cost.md#漏登記與重複叫醒怎麼處理)。

cron 與 hook 共用首次送達及 30 分鐘未 ack 重提醒門檻，waiter 剛送過不重印。handoff（停止補排、交主控）分兩種：timer 遲到補排兩次用盡後，timer 恢復或主控明確執行 `inbox.py claude-plan --session <id> --resume` 才重開週期；已登記叫醒連續過期補排兩次仍失敗，則必須主控查明後明確執行 `--resume`，timer 健康也不自動重開。

SessionStart／UserPromptSubmit 與父對話 PostToolUse 提示重建，同時檢查單次與保險；pane-add、process start、背景監看登記也會提醒。SubagentStart 只留提示檔、保持登記 stdout 空白，由父對話 PostToolUse 帶回完整參數。CronCreate／CronDelete 成功回應自動記 job id；CronList 只在異常排查時補回漏登記或確認漏掛。主控程序啟動時間改變時，hook 依程序身分區分舊 job，照新提示處理。

等待程式是選用加速器，Stop 不再要求重掛。無 scope 的 session 不輸出提醒；移除 scope 後 waiter 安靜退出，不改送達序號。

`FALLBACK_CLAUDE_DELIVERY=cron` 用單次＋保險、waiter 可另作加速；設為 waiter 則只用等待程式。channel 只預留介面，尚未實作，不建立 CronCreate、不啟動 waiter，仍留 inbox／hook。切換前須先清除舊 job／停止舊 waiter；設定不代刪外部排程。Codex queue 不受此設定影響。

## Codex 送達

主控有 session_start、沒有較新 session_end，且可用的程序辨識相符才 queue；共用 daemon 只看 session 事件。已結束 session 留 inbox，resume hook 帶出，不累積 queue。

queue 的 user 角色訊息固定以 `[自動排程，不是使用者訊息]` 開頭。不得用 Herdr prompt 模擬鍵盤注入，避免併進使用者草稿。專案 hook 由每個帳號在 TUI 信任，代理不修改全域設定。內建子代理的標記用 task_name，不能靠加密 message。

Codex 沒有 CronCreate。timer 故障時，只在全域設定已獲批准後才使用 `install-lead-cron.sh` 備援；它跑相同 lead-tick，不更換送達規則。pane 背景監看可以寫結果檔，主控醒來時讀 WATCH 結果，不取代 queue。

## 回報行與累積清單

既有 Claude Stop hook 呼叫 `agent-runs.py hook`，依 `last_assistant_message` 擷取最後一則回覆內符合格式的事件行；不讀舊 transcript。通知模式推黃／紅，勿擾只推紅，同一 session 同一完整行不重送。Codex 與人工用 `dnd.py report-lines --session <id> --input <文字檔>`。明確選項回報行會有選項按鈕與「回終端機再說」，沒有選項時仍為純通知；它不把 Discord 聊天文字當指令。

勿擾黃燈與通知模式按鈕逾時的黃燈留在 backlog。模式結束時，每個來源收到自己的清單，附原編號、來源 session、時間與內容；清單有獨立的 consume 處理編號。inbox 的 dnd 類別依本機待處理項目送達，不再依模式是否開啟而隱藏。通知與勿擾已移除工具執行前攔截；動作描述分類與批准核對保留。通知、選項及決定回寫照原文顯示，超長回報仍在完整行截斷。設定位置見[總表](settings.md)，完整流程見[通知操作](dnd.md)。

選項決定沿用同一條 deliver／queue／consume 鏈，主控收件匣列原回覆雜湊、行號、原行及實際選項。consume 核對後，主控當成針對該行的終端機回覆；「回終端機再說」只記錄、尚未選方案，問題仍保留。v2 選項與 v1 批准請求隔開，不能拿選項紀錄直接當成 W 工作包批准。格式與不確定時的處理見[選項格式](dnd.md#回報行選項格式)。

模式切換或到期時，未送的黃／紅事件交回本機 inbox；已接受的選擇繼續送達原 session，不因回一般而清除觸發。缺少送達觸發可由決定檔補建，failed 在正常模式仍由既有兜底重排。Stop 與人工入口都排除反引號／波浪號程式碼區塊及引用，正文回報保留原行號。Lead 的粗體列點只接受緊接單一事件行的完整選項，細節見上述格式文件。

命令列 `dnd.py deliver` 在一般／到期模式也會執行本機送達；`health`／`summary` 仍依原模式限制。命令列、結束模式與兜底只在本機寫入／認領時持共用鎖，與 consume 協調已處理檢查；queue 及其他外部 callback 不持共用鎖或收件匣鎖。外送採 60 秒可回收認領，結果需核對 owner，失敗仍進 failed 等下一輪重排；收件匣只標記送出的序號，後來的新序號仍待送。已完成的本機通知不重做。清單核對整條升級鏈，已決不再待決、未決只交一項；未成功提交的決定保留並標待查。

## 代理 session 與接回

監看第一次讀到 Herdr 的 `agent_session.value` 時，把 session 編號寫進任務目錄的 `agent-sessions.tsv`。完成檔和報告提交後，符合條件的 pane 會自動關閉；`PANE_KEPT` 表示未關，須查結果行原因。設 `PANE_AUTOCLOSE=0` 可停用自動關閉與備援。

| CLI | 接回參數 | 驗證狀態 |
| --- | --- | --- |
| Codex | `resume <編號>`；審查加 `-s read-only` 放在編號後 | Herdr pane 互動接回已測（含 read-only），見 `docs/records/acme-arch-ww1od/lead-verify-r1.md`、`lead-verify-pkg2-r1.md` |
| Claude Code | `--resume <編號>` | Herdr pane 互動接回已測，Herdr 送第一句話後可讀 session 編號 |
| Grok | `-r <編號>` | Herdr pane 互動接回已測，Herdr 可讀 session 編號 |
| agy | `--conversation <編號>` | Herdr pane 互動接回已測，Herdr 可讀 session 編號；cwd 未信任時會停在信任畫面 |

接回由主控建立新 pane，重新帶角色模型與推理強度；獨立審查用全新 session。`acpx` 不進派工流程：實測 Codex 要設 `CODEX_PATH=/home/execuser/.local/bin/codex` 才使用本機版本，安靜輸出時模型拒絕仍可能回傳結束碼 0，不能只看結束碼。
