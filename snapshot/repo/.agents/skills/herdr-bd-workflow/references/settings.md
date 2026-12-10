---
title: 代理通知、叫醒與兜底的可調設定
type: reference
date: 2026-10-24
author: Codex EXEC
status: 待 Lead 審查
---

# 可調設定總表

要改設定時，可以直接把表內的句子告訴 Lead（主控）。Lead 核對授權後修改對應設定；這不是新增自然語言設定命令。下表列的是程式與範本的預設值，**本次未讀取現役 `dnd.toml`，不代表目前正在使用的值**。

`dnd.toml` 是 `.background-task/dnd.toml`，通知設定檔；`state.json` 是同目錄下 `dnd/state.json`，記錄模式與到期。`fallback.conf` 是 `.background-task/fallback.conf`，專案的兜底參數；`scope.conf` 是 `.background-task/sessions/<session>/scope.conf`，只影響該主控。這些檔案都當資料解析，不執行其中的文字。

## 模式與時間

| 名稱／設定鍵 | 預設值 | 改了會怎樣 | 可以這樣請 Lead 改 | 存在哪裡 |
| --- | --- | --- | --- | --- |
| 模式 `mode` | `normal`，一般 | 一般不推；`notify` 通知推 🟡🔴；`dnd` 勿擾只推 🔴；🟢 都不推 | 開通知模式到明天九點 | `state.json`，用 `dnd.py mode --mode … --until …` |
| 模式到期 `until` | 一般為空；通知、勿擾必填未來含時區時間 | 到點立即停止新推送；下一輪兜底結束模式並交累積清單 | 勿擾開到 10 月 27 日九點 | `state.json`；既有半小時兜底 timer 收尾 |
| 開啟理由 `reason` | 空字串 | 只改本機紀錄的原因 | 開勿擾，理由寫連假 | `state.json`，`--reason` |
| 單次叫醒 `FALLBACK_WAKE_RUNNING_MIN` | 30 分鐘；1～1440 | 有未自帶通知的工作或待決請求時，多久回來讀收件匣 | 單次叫醒改成 55 分鐘 | `fallback.conf`／`scope.conf` |
| 保險叫醒 `FALLBACK_INSURANCE` | `on` | `off` 停止補漏排；已有工作由主控照提示刪除 | 關閉保險叫醒 | `fallback.conf`／`scope.conf`，Claude 原生排程 |
| 保險間隔 `FALLBACK_INSURANCE_HOURS` | 4 小時；接受 1、2、3、4、6、8、12、24 | 改變補漏排間隔，不改兜底 | 保險叫醒改成每六小時 | 同上 |
| 黃燈按鈕 `timeouts.yellow_minutes` | 240 分鐘 | 通知模式的批准／選項按鈕多久失效；失效後黃燈進清單，未批准不執行 | 黃燈按鈕改成兩小時 | `dnd.toml`；bot（Discord 通知程式）每 5 秒、兜底備援清掃 |
| 紅燈按鈕 `timeouts.red_minutes` | 60 分鐘 | 緊急批准／選項的有效期；若另有截止，取較早時間 | 紅燈按鈕改成三十分鐘 | `dnd.toml` |
| 提前升紅燈 `timeouts.escalate_before_minutes` | 60 分鐘；非負整數 | 黃燈附 `deadline` 且尚未決定，接近截止時另建紅燈，只升一次 | 提前兩小時把未決黃燈升成紅燈 | `dnd.toml`；缺鍵也用 60 |
| 單件截止 `deadline` | 無 | 限該請求；須是未來且含時區時間；不會延長既有按鈕期限 | 這件明天十點前要決定 | `ask` 的輸入 JSON、不可改寫的請求檔 |
| 逾時相容鍵 `timeouts.on_expire` | 固定 `reject` | 保留舊設定可載入；不代表黃燈任務結束，黃燈仍累積 | 保留逾時不執行，黃燈等我回來 | `dnd.toml`；其他值拒收 |
| 兜底頻率 | 每 30 分鐘，`:14`／`:44` | 改變查漏、模式到期收尾與備援清掃的頻率 | 兜底改成每小時 | `herdr-lead-fallback.timer` 的 `OnCalendar`；改排程須按安裝授權處理 |
| 每日清單時間 | 主機本地 09:00、16:00 | 改變各主控收到完整清單的時間 | 每日清單改到上午十點 | `herdr-lead-digest.timer` 的 `OnCalendar` |
| 本機摘要 `summary.time` | 主機本地 `09:00` | 下一輪兜底在此時間後產生摘要；例行摘要不推 Discord | 本機摘要也改到上午十點 | `dnd.toml`；不會自動改每日清單 timer |
| 摘要遲到 `summary.missed_after_minutes` | 15 分鐘 | 超過時間仍無本機摘要時，在終端機警告 | 摘要晚半小時再提醒 | `dnd.toml` |
| 摘要標題 `summary.include_titles` | `false` | `true` 會在本機摘要列任務標題 | 摘要只列任務代號 | `dnd.toml` |

## 推送

bot 在啟動時讀取 Discord、routing 與 limits；修改後須由 Lead 核對授權再重新啟動 bot。截止升級則在下一輪重新讀設定。本頁不會自動重啟服務。

| 名稱／設定鍵 | 預設值 | 改了會怎樣 | 可以這樣請 Lead 改 | 存在哪裡 |
| --- | --- | --- | --- | --- |
| 每小時上限 `limits.max_messages_per_hour` | 20 則 | 兩種來源共用實際送出上限；黃燈保留待送，紅燈超限仍推並留警告 | Discord 每小時最多十則 | `dnd.toml` |
| 重複判斷 `limits.dedupe_hours` | 6 小時 | 同任務／事件、未決或相同內容的黃燈請求不重送；紅燈不受此窗限制 | 相同請求十二小時內不要重送 | `dnd.toml`；回報行另按 session＋完整行永久去重；有選項時另綁完整選項內容 |
| 欄位長度 `limits.max_field_chars` | 600 字元 | 請求欄位超限就拒收；整則請求上限 1800 仍保留 | 每個請求欄位限制四百字 | `dnd.toml` |
| 發訊路由 `routing.mode` | `single` | 主控與既有直推特例可發；`split` 另接受 posters。不是通知模式的開關 | 維持只由主控發訊 | `dnd.toml` |
| 分流名單 `routing.posters` | `[]` | split 下可直發的 Herdr 分頁名 | 讓指定分頁也能直接通知 | `dnd.toml` |
| 直推特例 `routing.direct_push` | 名稱 `codex-aux`，分頁 `codex-aux*` | 保留獨立通知來源；其他來源仍先轉交主控 | 保留 codex-aux 直推 | `dnd.toml` |
| Discord 使用者 `discord.user_id` | 空，須本人提供 | 只有該 ID 可按批准／拒絕 | 把批准者設成我提供的 ID | `dnd.toml` |
| 私人伺服器 `discord.guild_id` | 空，須本人提供 | 限定按鈕有效的伺服器 | 改到我提供的私人伺服器 | `dnd.toml` |
| 頻道 `discord.channel_id` | 空；空表示私訊 | 指定通知頻道；不開文字指令 | 改到我提供的測試頻道 | `dnd.toml` |
| 手機提及 `discord.mention_levels` | `["red", "yellow"]` | 指定哪些已符合推送規則的訊息提及本人；不擴大推送範圍 | 只在紅燈提及我 | `dnd.toml` |
| 憑證位置 `discord.token_credential` | `~/.config/herdr-dnd/discord-bot-token.cred` | 改 bot 服務的密文來源；須同步安裝設定。token 由本人輸入 | 把密文憑證改放我指定的位置 | `dnd.toml`、bot unit；代理不讀內容 |

## 長期監控與告警

告警設定由 `monitor.py` 讀，優先序是：同名環境變數 → `fallback.conf` → 程式預設；除了下列巡檢四鍵及 `FALLBACK_ALERT_SOURCES`，寫在 session 的 `scope.conf` 不會生效。`FALLBACK_ALERT_SOURCES` 例外，它是每個 session 自己的訂閱，只讀該 session 的 `scope.conf`（再退到 `fallback.conf`），不吃環境變數。巡檢四鍵只讀個別 session 的 `scope.conf`，不讀 `fallback.conf` 和環境變數；上限設為 0 時關閉巡檢分級。

監看工具需要立即推送 Discord 時，將告警行送到 `monitor.py alert --source <來源> --push` 的標準輸入。共用管道先記錄告警，再透過 ACME-Ops bot 發送；成功才標記已送。退出碼 3 表示告警已寫入但推送或標記失敗，未被標已讀的告警由 `escalate` 依既有門檻補送；其他非零退出碼表示未確認寫入，呼叫端須保留資料。工具不應自行讀取 Discord webhook。

| 設定鍵 | 預設值 | 改了會怎樣 | 可以這樣請 Lead 改 | 存在哪裡 |
|---|---|---|---|---|
| `FALLBACK_ALERT_SOURCES` | 空（不訂閱） | 這個 session 收哪些告警來源；`*` 全收 | 這個主控只收 example-watch-b | `scope.conf` |
| `FALLBACK_ALERT_REPEAT_CAP` | 0 | 同來源同樣式前 60 分鐘已有此數量時改成巡檢；0 關閉整個巡檢分級 | `3` | `scope.conf` |
| `FALLBACK_ALERT_PATROL_MIN` | 60 分鐘 | 巡檢最早等待時間 | `60` | `scope.conf` |
| `FALLBACK_ALERT_ALWAYS_WAKE` | 空 | 重複上限不套用的來源，空白分隔 | `example-watch-a` | `scope.conf` |
| `FALLBACK_ALERT_PATROL_PATTERNS` | 空 | 來源或文字包含的巡檢字串，空白分隔；一律叫醒來源優先 | `每日摘要` | `scope.conf` |
| `FALLBACK_ALERT_ESCALATE_MIN` | 10 分鐘 | 告警沒人標已讀多久後轉 Discord | 轉發改 15 分鐘 | `fallback.conf` |
| `FALLBACK_ALERT_POLL_SEC` | 3 秒 | `alert.sh` 多久看一次告警檔 | 改 5 秒 | `fallback.conf` |
| `FALLBACK_ALERT_EXPIRY_WARN_DAYS` | 3 天 | 監控到期前幾天寫續期告警 | 改 5 天 | `fallback.conf` |
| `FALLBACK_ALERT_RETENTION_DAYS` | 30 天 | 告警、已讀、已轉紀錄保留天數 | 改 14 天 | `fallback.conf` |
| `FALLBACK_ALERT_DISCORD_DNDTOML` | 空（＝`<登記簿目錄>/dnd.toml`） | 轉發用 ACME-Ops bot 發到該檔 `[discord]` 的 `channel_id`（#acme-ai），bot 憑證讀 `token_credential`、用 `systemd-creds --user decrypt` 解開，token 只在記憶體、不印 | 轉發改讀另一份 dnd.toml | `fallback.conf` |

## 代理、範圍與查漏

此表的 `FALLBACK_*` 優先序為同名環境變數 → `scope.conf` → `fallback.conf` → 程式預設。不合法值依各參數既有規則警告，叫醒參數退回預設。

| 設定鍵 | 預設值 | 改了會怎樣 | 可以這樣請 Lead 改 | 存在哪裡 |
| --- | --- | --- | --- | --- |
| `FALLBACK_WORKING_CAP` | 10 | 限正在執行（working）與等待處理（blocked），不含主控 | 同時在跑最多六個代理 | `fallback.conf`／`scope.conf` |
| `FALLBACK_LEAD_HARNESS` | session 登記值 | 選 Claude 或 Codex 的送達入口 | 這個主控用 Codex 送達 | `scope.conf` |
| `FALLBACK_CLAUDE_DELIVERY` | `cron` | 選單次＋保險；waiter 是等待程式；channel 只預留 | 維持 Claude 單次叫醒 | `scope.conf` |
| `FALLBACK_RUN_STALE_HOURS` | 6 小時 | 子代理超時只提醒，不結束 | 代理跑四小時就提醒 | `fallback.conf`／`scope.conf` |
| `FALLBACK_AGENT_KINDS` | `codex claude` | 改兜底列出的代理種類 | 只列 Codex 代理 | 同上 |
| `FALLBACK_BEADS_JSONL` | `.beads/issues.jsonl` | 新鮮匯出失敗時讀這個被動匯出檔 | 備援匯出檔改到指定路徑 | 同上 |
| `FALLBACK_FRESH_EXPORT` | `1` | 0 直接讀匯出檔，資料可能落後 | 每次優先取新鮮快照 | 同上 |
| `FALLBACK_EXPORT_TIMEOUT` | 60 秒 | 控制新鮮匯出的最長等待 | 匯出最多等三十秒 | 同上 |
| `FALLBACK_DIGEST_DIR` | 空，放各 session 目錄 | 改每日清單的保存位置 | 清單放指定目錄 | 同上 |
| `FALLBACK_DISPATCH_LABEL` | `agent-ready` | 改可派任務必備標籤；不取代契約確認 | 維持 agent-ready | 同上 |
| `FALLBACK_SCOPE_ROOTS` | 空 | 限定本 session 負責的根任務；空不提示可派 | 這個主控只負責指定任務 | 只放 `scope.conf` |
| `FALLBACK_SCOPE_NAME` | 空 | 改範圍顯示名稱 | 這個範圍叫通知工具 | 只放 `scope.conf` |
| `FALLBACK_UNOWNED` | `no` | yes 由本主控轉告沒人負責的任務 | 由這個主控轉告無主任務 | 只放 `scope.conf` |

## 動作分類與長期授權

下列鍵都在 `dnd.toml`；變更需先核對使用者授權。完整陣列與 argv（逐一命令參數）見[範本](../templates/dnd.toml)，不能把簡寫當成新增批准。

| 設定鍵 | 範本預設值 | 改了會怎樣 | 可以這樣請 Lead 改 |
| --- | --- | --- | --- |
| `policy.local_host` | `ctl-host-old` | 改本機分類條件；控制主機已改名 `acme-manager`（舊名 `ctl-host-old`），而 dnd 目前只比對這個值與 hostname 是否相同，改名後要同步改成新名（需使用者確認） | 本機目標改成我指定的測試主機 |
| `policy.local_accounts` | `execuser`、`repo_owner_acct` | 改本機允許帳號 | 核對後新增指定本機帳號 |
| `policy.prod_hosts` | `prod-a`、`prod-b`，是佔位字，換成自己的正式主機 | 改正式主機判斷 | 核對後把指定主機列為正式主機 |
| `policy.protected_paths` | secret-store、`.env`、`*.cred`，完整樣式見範本 | 改受保護路徑辨識，不擴大讀取授權 | 把指定路徑加進保護名單 |
| `policy.governance_paths` | CLAUDE.md、AGENTS.md、docs/agents、.claude、.codex、.beads、DND 資料與設定 | 改動作描述的治理寫入分類範圍 | 把指定規則檔加進分類範圍 |
| `policy.scratch_roots` | `.cache/`、`/tmp/claude-*` | 改允許暫存範圍；相對路徑只是字面比對 | 增加我指定的暫存目錄 |
| `policy.worktree_roots` | `/home/repo_owner_acct/acme-arch` | 改本機工作區範圍 | 核對後增加指定工作區 |
| `policy.selftests` | `[]` | 明列可執行的完整自測參數 | 核對後加入指定離線自測 |
| `policy.openobserve_queries` | `[]` | 明列唯讀查詢參數 | 核對後加入指定查詢 |
| `policy.readonly_wrappers` | `[]` | 明列唯讀包裝命令 | 核對後加入指定唯讀 wrapper |
| `allowlist.enabled` | A1、A1b、A2、A3、A4、A5、A6、W | 啟停既有分類規則；不放寬規則本身 | 停用我指定的規則 |
| `allowlist.pr_allow` | `[]` | 改允許推送目標；仍受專案規則限制 | 核對後改允許的測試分支樣式 |
| `exceptions.commands` | `[]` | 完整 argv 例外；不接受字首 | 核對使用者授權後加入完整命令 |
| `exceptions.ssh` | `[]`，格式見範本的註解 | 改 SSH 主機、帳號、argv 與 branch_pattern 的精確核對 | 核對後修改測試部署例外 |
| `exceptions.staging` | 沒有，格式見範本的註解 | 改分送暫存目標與來源；不允許執行上傳檔 | 核對後修改分送暫存範圍 |

操作與停止點見[通知模式與批准核對](dnd.md)；叫醒的實際排程與快取限制見[叫醒來源與消耗](wake-and-cost.md)。本頁不修改現役設定、不安裝 timer，也不替使用者批准新的操作。

明確選項回報沿用黃／紅按鈕時效，沒有新增可調鍵。新回報解析範圍固定為一題、2～23 個 a～x 選項；連同「回終端機再說」及「輸入回覆」最多 25 顆、5 列。格式不符或超過 23 項退純通知，只保留「輸入回覆」；已發出的舊 24 選項訊息維持原核對。「回終端機再說」不選方案，問題留待處理。文字回覆固定上限 1,000 字、必填，沒有可調設定；兩個時點都依現行 `discord.user_id`、頻道與黃／紅期限核對。完整格式與結果送達見[回報行選項](dnd.md#回報行選項格式)及[文字回覆](dnd.md#文字回覆)。
