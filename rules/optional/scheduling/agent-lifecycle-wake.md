<!--
來源：docs/agents/agent-lifecycle.md（來源提交 90b16a6e）的「Claude 單次叫醒」起到檔尾，加上「封存與找回」的第二段（每日封存排程）。選用組：排程與撈漏。檔頭到「inbox 如何送達與完成」在 rules/agent-lifecycle/1-registry-and-inbox.md。
和來源不同的地方：
- 「執行帳號與共用路徑」「合併後安裝與回復」的控制主機、兩個帳號、群組、uid 編號換成佔位字；拿掉來源機器上哪個帳號已經安裝、哪個還沒裝的句子。
- 「合併後安裝與回復」「驗證與界線」裡的專案名稱改成「專案」。
-->

### 封存與找回

每日排程候選檔及安裝、驗證和移除方式見 [封存排程說明](../../tools/agent-runs-retention/README.md)。排程名稱為 `agent-runs-retention.timer`，可用 `systemctl --user status agent-runs-retention.timer` 查排程及 `journalctl --user -u agent-runs-retention.service` 查上次結果。

## Claude 單次叫醒（S9 修訂）

排程範本設定 systemd timer 每小時 :14／:44 跑兜底、09:00 與 16:00 跑每日清單並寫入 inbox；現場是否已安裝以讀回為準。CronCreate 只叫醒主控執行固定命令，不重跑檢查，也不 sleep。這項單次設計是使用者 2026-10-20 13:0x 確認；timer 完成後才叫醒與兩次補排上限是 Lead 13:1x 決定。

主控在有 scope 的 session 執行下列命令，依輸出那一行完整參數呼叫 CronCreate。`recurring:false` 表示只觸發一次；Python 不自行呼叫外部排程工具。

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/inbox.py claude-plan --session <session-id>
```

每次算下一個時間：

- 有登記在跑的代理、子代理、pane 或未到期的背景監看：30 分鐘後叫醒；落在 :00／:30 時提前 1 分鐘避開框架偏移。
- 沒有在跑：從 scope 內 Beads 的 `defer_until`、`due_at` 前 24 小時、`gate_when` 的 `time:<ISO8601含時區時間>`，以及已登記且 active 的每日清單取最早時間。`ready-for-human`、結案及 scope 排除的任務不列入。
- 兜底事項取該時間之後第一個 :14／:44，再加 2 分鐘；每日清單取最近的 09:00 或 16:00 加 2 分鐘。沒有上述來源就不排下一個單次叫醒。

| 事項 | 等待 timer 的時刻 | CronCreate 時刻 |
|---|---|---|
| 07:30 讀回 | 07:44 | 07:46 |
| 09:00／16:00 清單 | 09:00／16:00 | 09:02／16:02 |

時間只從 Beads 與登記簿取得；對話裡尚未寫進 Beads 的「之後要做」不會產生排程。Beads 來源是 `FALLBACK_BEADS_JSONL` 指定的匯出檔，預設 repo 的 `.beads/issues.jsonl`；匯出落後時，時間規劃也可能落後。hook 不呼叫 bd。每日時間依主機本地時區，跨日會計算隔天清單。

單次 Cron prompt 執行 `inbox.py claude-tick --session <id> --wake <token>`。命令核對本 session、主控程序啟動時間及 token（本次叫醒的識別碼），列未處理內容與 ack 命令，再算下一個叫醒。重複的單次 token 不再處理。若帳號的 timer 心跳早於預期 timer 時刻，命令只印一行、補排 5 分鐘後的單次叫醒，最多 2 次；整點／半點順延 1 分鐘避開偏移。仍未完成就停止補排、交主控查 timer。

單次叫醒在 inbox 的共用鎖內先判斷是否需要首次送達。waiter／hook 剛送過的同一 seq 不重印；未 ack 且距上次送達或重提醒至少 30 分鐘，才再次列出。重提醒只記 `reminded_at`，保留首次送達來源與時間；下一次的 30 分鐘從這次提醒算起。

兩次補排用盡會留下 `status=handoff`。SessionStart、UserPromptSubmit、派工登記、claude-plan、保險及 PostToolUse 都尊重停止狀態；遲到的 CronCreate／CronList 不能恢復舊 job，會提示刪除。帳號心跳到達原預期 timer 時刻且該 session 沒有檢查失敗時才自動恢復；或由主控查明後明確執行 `inbox.py claude-plan --session <id> --resume`，留下 `resumed_at` 再開始新週期。一般 hook 不帶 --resume。

單次 job 超過預定時間 30 分鐘仍未收到 tick，PostToolUse 對同一個 job 只提醒一次，請主控用 CronList 確認；有就沿用，確認遺失才補排。

同時最多一個待觸發的單次叫醒。建立前先 CronList；有相同 prompt 就沿用，已有較早叫醒就不再建。派工後需要提早時，輸出先 CronDelete 舊 job、成功後才 CronCreate 新 job 的完整指示。同步 PostToolUse 依原生 CronCreate／CronDelete 成功回應記錄 job id；漏登記可由 CronList 讀回補上。意外建立第二個 job 時，hook 印出刪除重複新項目的指示，保留原 job 紀錄。這些提醒不攔截工具。

SessionStart、UserPromptSubmit、pane-add、手動 process start 與背景監看項目登記後會重新檢查。SubagentStart 登記仍保持 stdout 空白，只留提示檔；同步的父對話 PostToolUse（Agent／Task 等）把確切 CronCreate 參數帶回主控，避免提示送到子代理。主控重開、程序啟動辨識不同時，舊紀錄失效，先核對並移除舊 job。單次項目不套用循環排程的期限；兩小時保險另在建立後第 6 天提醒續建。

框架把忙碌時到期的 prompt 排到回合結束後，單次項目執行後自刪；整點或半點可能提前，所以本工具避開這兩個分鐘。參考 [Claude Code 官方排程說明](https://code.claude.com/docs/en/scheduled-tasks)。實機送達與離線測試證據分別記在實作報告，不以文件說明代替實測。

使用者 13:2x 另確認每兩小時保險：`16 */2 * * *`、`recurring:true`。保險 prompt 先 CronList，讓 PostToolUse hook 核對實際排程，再執行同一支 claude-tick：已有本主控待觸發的單次叫醒就只回一行；沒有才依 next_wake 補排，無時間來源就只回一行。保險回合不讀 inbox、不改送達或 ack。單次 job 觸發後會自刪，因此單次 prompt 不先 CronList，以免清掉這次仍須處理的登記。

補漏不只找未來時間：現行 scope 內仍未結案、未交使用者的到期事項，即使 defer、截止前 24 小時或時間閘門已過，仍排近期單次叫醒。遺失的每日清單與在跑保險沿用同一主控的叫醒紀錄；已結案／排除／交使用者的任務不靠舊紀錄重建。例如 07:46 的 job 遺失，08:16 保險改排 08:17，由這個單次 job 讀 inbox；若落在 :00／:30 再順延 1 分鐘。handoff 尚未解除時保險仍不補排。

整個 session 的單次與保險各最多一個；`claude-wake.json` 的 `insurance` 分開記 job id、程序辨識與預計到期時間。第 6 天先刪舊再續建；若只從 CronList 找回保險、無法確認原建立時間，先換新，不假定還有 7 天。所有重新掛回的提醒同時檢查兩種 job；沒有 scope.conf 不建立。

兩小時是保險的排程週期，框架偏移與主控忙碌仍可能延後，不能當成送達硬上限；單次排程與真正 channel 送達的取捨留給 Lead 後續驗收。

`inbox-wait.py` 降為選用加速器：有新內容就提早喚醒，不影響單次排程。啟動、每輪與送出前都檢查 scope；關閉 scope 就安靜退出，不消耗送達標記。Stop 不再提醒重掛它。

`scope.conf` 的 `FALLBACK_CLAUDE_DELIVERY` 由共用選擇介面 `inbox.claude_delivery(session)` 讀取，Codex queue 不用這個設定。

| 值 | 行為 |
|---|---|
| `cron`（預設） | 單次叫醒＋兩小時保險；可另掛 waiter 加速 |
| `waiter` | 只用既有等待程式，不提示建立 CronCreate |
| `channel` | 預留 Claude Code Channels 介面，尚未實作；不建立 CronCreate、不啟動 waiter，inbox 與 hook 保留 |

選擇 channel 不會送出訊息、呼叫 Channels API 或確認已處理；未知設定值會報錯。切換前先以 CronList 核對並移除舊 job、停止舊 waiter；設定不會代刪框架內的既有排程。Channels PoC 另案處理，本輪只保留介面與設定開關。

## 執行帳號與共用路徑

以下都在 `<控制主機>` 本機執行，沒有 SSH、sudo root 或降權步驟。`<帳號一>` 與 `<帳號二>` 都是 `<群組>` 成員；各自在自己的登入環境執行。user timer 是使用者帳號的定時程序，不會轉成 root。表內路徑相對專案根目錄，`<uid>` 是該帳號的數字識別碼。

| 入口 | 實際身分 | 讀取 | 寫入 |
|---|---|---|---|
| systemd user timer → lead-tick.sh → inbox tick | 安裝並啟動該 user timer 的帳號；只選自己 uid 的 session | 技能程式、scope.conf、Beads 唯讀匯出、Herdr 狀態 | `.background-task/inbox/<session>/`、`.background-task/inbox/.timer-heartbeat-<uid>` 與健康紀錄；狀態腳本暫存檔與每日清單 |
| Claude／Codex hook | 啟動該 TUI 的帳號 | 專案 hook 設定、事件 payload、scope、登記簿、inbox；Codex 另讀事件指定的 rollout | `.background-task/runs/`、session 叫醒紀錄、inbox 送達／重提醒標記 |
| Claude 固定命令 claude-tick | 執行 CronCreate 的 Claude session 帳號 | 該 session 叫醒紀錄、同帳號 timer 心跳、Beads 匯出、inbox | 同 session 叫醒紀錄、活動時間與送達標記；不自行建立外部排程 |

共用登記簿目錄使用 `<群組>`、2775，檔案使用 `<群組>`、664；狀態腳本暫存檔優先放登記簿目錄並設 664，結束刪除。每個帳號都要用自己的身分驗證程式可讀、目錄可穿越與可寫，以及自己產生的 heartbeat／inbox 可讀寫；只用另一帳號或 root 查 mode 不算實際帳號驗證。全域 hook 信任與 user timer 安裝仍須另有批准。

## 合併後安裝與回復

這一段會改使用者全域設定，須由 Lead 確認批准範圍後執行。`<帳號一>`、`<帳號二>` 各自安裝自己帳號的 timer；uid 篩選避免重複送，安裝 manifest 與備份按 `.background-task/install/<uid>/` 分開。

1. Lead 合併並保留既有 hook，使用者各自在 Codex TUI 信任新增 hook。開新 session，確認 `runs/<id>.jsonl` 有 session_start 與 uid，先做 scratch 煙霧，再在專案開 opt-in session 驗收。
2. 以目標 Linux 帳號確認 `command -v uv herdr bd codex`、PATH、HERDR_SOCKET_PATH、`systemctl --user is-system-running`、`loginctl show-user "$USER" -p Linger`。Linger=no 時先交使用者決定；不自行啟用 linger。
3. 在實際 repo 根目錄預覽 `bash .agents/skills/herdr-bd-workflow/scripts/install-lead-timer.sh`。核對帳號、目標目錄、repo 路徑與三個 unit。
4. 取得全域設定批准後，以同一命令加 `--apply --reviewed` 安裝。它只接受前態不存在的 unit；既有未知 unit、symlink、SHA 或狀態漂移都停。manifest 記前態 absent 與每個已寫檔的 SHA，不覆蓋其他工具的設定。
5. 查 `systemctl --user status herdr-lead-fallback.timer herdr-lead-digest.timer`、`journalctl --user -u 'herdr-lead-tick@*'`，等下一輪確認 `.background-task/inbox/.timer-heartbeat-<uid>`、session inbox、實際喚醒、ack。兩 timer 用同一 `herdr-lead-tick@.service` 範本，分別傳 fallback／digest。digest 設 Persistent=true 補跑；實際安裝後才算驗證排程環境。
6. 回復：同一 installer 加 `--rollback --apply --reviewed`，先 `disable --now` 兩個 timer，再刪 manifest 雜湊相符的自有 unit、daemon-reload。漂移時停下人工判斷。成功後保留 `.rolled-back.json` 稽核紀錄；不刪 inbox 或其他服務。

任一 apply 回應失敗就先保存 manifest 與 log、唯讀查目前狀態。timer 部分安裝可依 manifest 回復；crontab 回應不明不要盲目重送。不要刪掉備份硬闖。

## timer 失效時的備援

心跳依執行帳號分開：`.timer-heartbeat-<uid>`；旁邊的同名 `.json` 記本輪 ok／partial、失敗 session、階段與錯誤類型。部分失敗仍記時間，但 timer-ok 回不健康。Claude 的 CronCreate 只讀 inbox；timer 故障時由主控修復，不改成在對話重跑檢查。

Codex 沒有 CronCreate。另獲使用者全域設定批准後，才預覽與套用 `install-lead-cron.sh [--apply --reviewed]`。它先保存原 crontab 與 SHA，只新增兩行帶 `--backup` 的 lead-tick；timer 正常時備援略過。備援只更新 `.cron-heartbeat-<uid>`，避免被自己誤判成 timer。回復用 `--rollback --apply --reviewed`；整份 crontab 有新改動就停止，原表備份不輸出到 log。

## 驗證與界線

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/tests/selftest-all.py --mutants
```

固定 payload 來自本任務真實 Claude Code 2.1.304／Codex 0.163.0 實測，來源記在 tests/fixtures/README.md。自測與改壞版能證明離線行為；scratch 實測、專案信任後實測、timer 實際安裝是分開的驗收。自動壓縮、`/clear` 的等待程序處置、共用 daemon 細節、核准畫面的 queue 行為仍需現場證據，不能用重播推定。
