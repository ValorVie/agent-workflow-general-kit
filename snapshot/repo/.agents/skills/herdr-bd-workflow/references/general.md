# 通用層細節

這份是任何主控都適用的部分：Beads 指令、閘門、Herdr 指令、各腳本的參數與輸出、登記簿格式。harness 專屬的做法（排程、背景執行）在 `harness.md`。

## Beads 指令

### 契約、確認、子任務

```bash
# 確認前只建草稿：不認領、不加 agent-ready
bd create --type=task --title '[分類] 一句話任務' --description '…'

# 使用者確認後
bd comments add <id> '<日期>：使用者確認的契約範圍'
bd update <id> --add-label agent-ready --set-metadata contract_confirmed=<id>@<YYYY-MM-DD>
bd update <id> --claim

# 子任務：一律不繼承上層標籤
bd create --parent <上層 id> --no-inherit-labels --type=task --title '…'

# 範圍實質改變：先拿掉標籤，改契約後重新確認
bd update <id> --remove-label agent-ready
```

`agent-ready` 只表示契約已確認，不代表任何高風險操作已獲批准。

### 等人與閘門

規則與命令見 [主控工作流](../SKILL.md#4-停下等人標籤觸發條件閘門)。

## Herdr 指令

```bash
herdr agent list                                   # 所有代理（JSON，含 pane_id、agent、agent_status、workspace_id）
herdr agent get <pane>                             # 單一代理狀態：.result.agent.agent_status
herdr agent read <pane> --source visible --lines 40   # 目前畫面；blocked 時用 visible
herdr agent read <pane> --source recent-unwrapped --lines 80
herdr agent prompt <pane> '<文字>'                  # 送 prompt；已 blocked 時會被拒
```

狀態值：`idle`、`working`、`blocked`、`done`、`unknown`。

## 腳本參考

### herdr-watch-agent.sh

```text
bash herdr-watch-agent.sh <pane 或代理名> [--stall-min 15] [--max-min 360] [--interval 60] [--start-grace 120] [--save 畫面檔] [--log 心跳檔]
```

- 結束時印一行：`WATCH <結果> pane=… status=… detail=… hook_failed=… at=HH:MM:SS`。結果見 SKILL.md「監看結果怎麼處理」。
- 只讀：`herdr agent get／read`、`herdr pane process-info`、`ps`；不送鍵。
- 卡住判定＝拿掉計時器、轉圈字元與狀態列後的畫面沒變，而且代理底下子孫程序的 CPU 沒增加，連續 `--stall-min` 分鐘。
- 只有看過 working 或 `completion_seq` 變了，才把 idle／done 當這輪停手；`--start-grace` 秒內沒看到開始，回報「沒看到開始」。
- 相依：herdr、bash、perl、ps、cksum。自測環境變數：`HERDR_BIN`、`HERDR_WATCH_STALL_SEC`、`HERDR_WATCH_MAX_SEC`、`HERDR_WATCH_CPU_CMD`。

### herdr-agents-status.sh

```text
bash herdr-agents-status.sh [--all] [--digest] [workspace]
```

- 在專案根目錄執行（登記簿與匯出檔都相對於目前目錄，或用 `BACKGROUND_TASK_ROOT`、`FALLBACK_BEADS_JSONL` 指定）。
- workspace 預設 `$HERDR_WORKSPACE_ID`；呼叫者自己的 pane（`$HERDR_PANE_ID`）不列。
- 每個代理 pane 一列：標記、pane、名稱、種類、狀態、`監看=yes|no`、`派工中=yes|no|other`、最後一行畫面。
- 派工中清單：`$HERDR_ACTIVE_FILE`，沒設就用 `.background-task/sessions/<session uuid>/panes.tsv`；uuid 取 `$CLAUDE_CODE_SESSION_ID`，再退 `$CODEX_COMPANION_SESSION_ID`。
- 接著印「同時在跑」一行，再接 Beads 段（有匯出檔才有）。`--all` 讓 Beads 段連略過的任務也列，附原因。
- Beads 段先跑 `timeout <FALLBACK_EXPORT_TIMEOUT> bd --readonly export -o <暫存檔>`（暫存檔在登記簿底下，結束時刪；`$BD_BIN` 可換成假 bd 自測），成功就讀快照；失敗或逾時讀 `FALLBACK_BEADS_JSONL` 並印「⚠ 匯出檔可能過舊」附檔案時間。`FALLBACK_FRESH_EXPORT=0` 關掉。`bd export` 預設輸出和自動匯出同一形狀（含 comments、dependencies、metadata、gate 卡；不含記憶與基礎設施類）。
- `--digest`：Beads 段改印每日清單（今天要做、在等使用者、明天到期），存到 `FALLBACK_DIGEST_DIR`（沒設就是本 session 目錄）的 `digest-<YYYYMMDD-HHMM>.md`，檔案 664。找不到 session uuid 又沒設目錄時只印不存。
- 相依：herdr、pgrep、timeout、bd、python 3（有 uv 時用 `uv python find 3.14`）。

### beads_waiting.py

由狀態腳本呼叫，也可單獨跑：

```text
python beads_waiting.py [--session 完整編號] [--all] [--jsonl PATH] [--agents PATH] [--now ISO]
                        [--scope-roots "ID ID" --scope-name 名稱 --slots N --busy panes.tsv... --dispatch-label L]
                        [--repo DIR] [--digest [--digest-dir DIR]]
```

只讀匯出檔，不逐件呼叫 bd（資料庫忙時一件要很久）；`merged:` 條件會跑 `git merge-base`，同一組 commit 與分支一輪只查一次。每一種 ⚠ 的判定與字詞清單寫在檔頭說明與開頭的常數。

正式兜底傳 `--session`，先按 `lead_session`／各主控 scope.conf 分流；歸別人的每輪不列，
每日只合計件數，沒人負責另列一段並附天數。認領、交還與 `FALLBACK_UNOWNED` 開關見
SKILL.md「兜底檢查」。不帶 session 的離線舊介面保留下列格式。
inbox 的近期保留紀錄供 resume 讀回；任務 owner／無主轉告者還須 `active=true` 且
`runs.alive()` 判定程序存活，已結束或程序消失的主控不再壓掉其他活動主控的提醒。

每日清單格式：

```markdown
# 每日清單 2026-10-18

產生 2026-10-18 09:00 +0800；範圍：<FALLBACK_SCOPE_NAME>。⚠ 的處理照技能 SKILL.md「兜底檢查」。

## 今天要做（2）

- ⚠ 閘門條件已成立 `<id>` <標題> — merged:1a2b3c4d@master（成立），還沒 resolve
- 10/18 14:00 `<id>` <標題> — 等Lead 時間閘門

## 在等使用者（1）

- ⚠ 等使用者 `<id>` <標題> — 要使用者：…

## 明天到期（0）

- （沒有）

```

### background-task.py

```text
uv run --python 3.14 --no-project python background-task.py list [--session S]
                                                       sessions
                                                       adopt --from <舊 uuid> [--session S]
                                                       pane-add <pane> --save <檔> --bead <任務> [--note <一句話>] [--session S]
                                                       pane-rm <pane> [--session S]
                                                       process-add <名稱> --command <命令> --cwd <目錄> [--notify self] [--running-check <正規式>] [--end 'YYYY-MM-DD HH:MM'] [--session S | --global]
                                                       process-uid <名稱> [--session S | --global]
```

- 登記簿位置：`$BACKGROUND_TASK_ROOT`；沒設就從目前目錄往上找第一個 `.background-task/`。
- `list` 只印要怎麼掛，不啟動任何程序或排程；過了結束時間的項目會改成 `status: done`。
- `adopt` 撞名時什麼都不搬；已交接過的不能再接。
- adopt 前備份舊 session 登記；工具先驗證所有 active process 的命令與 UID 標記，再搬移。每筆 process 會產生新 UID、改為新 session 標記，以新目錄內的命令掛回；不沿用舊命令，也不自動結束舊程序。缺 command 或標記不符時，在搬移前停止。回復時還原備份，並先查明舊程序狀態。
- `process-add` 建立 `<名稱>.md`，產生隨機的 `watch_uid`（監看識別碼），同名登記已存在就停止；`process-uid` 補既有 process 的 UID，重跑沿用原 UID。兩者只寫登記，不啟動程序。
- 掛監看時完整使用輸出的命令，保留尾端 `# watch-uid=<session或global>:<uid>`。程序查詢比對完整範圍與 UID，排除查詢者本身及其祖先程序；同 UID 的另一個 session 不算本 session 的監看。標記所在的 shell 必須維持存活，不能用會移除標記的 `exec` 替換；實際環境看不到標記就停止並查原因。
- 操作登記簿使用主控所在主機及自己的帳號；`cwd` 是之後啟動監看的目錄。補 UID 前備份該項目檔；回復時還原備份。補完先讀原監看結束原因，再決定是否重掛，工具不自動結束舊程序。
- 每輪兜底寫收件匣前檢查本 session 與 `global/` 的 active process：缺席列「⚠ 監控沒在跑」，查詢失敗列「⚠ 監控無法確認」，附目錄與命令；在跑、done 或已到 `end` 的項目不列。此檢查不改登記檔，人工 `list` 仍保留到期改 done 的行為。
- UID 與舊 `running_check` 都比對同一次 `ps -A -ww -o pid=,args=` 的命令欄位；`-ww` 避免 `COLUMNS` 截斷命令列。`running_check` 使用 Python `re` 的正規式語法，不再呼叫 pgrep；無效正規式列「無法確認」。舊登記若用了 pgrep 專用語法，須先調整。hook 的 pane、process、復原規劃與錯誤備援共用 0.8 秒查詢預算，未能查明就保守提醒。

### sync-openviking.py

```text
uv run --python 3.14 --no-project python sync-openviking.py [--skill-dir DIR] [--name NAME] [--target-uri URI]
                                                          [--baseline FILE] [--backup-dir DIR] [--backup-keep N]
                                                          [--apply]
```

- 結束碼：0 完成或預覽完；1 錯誤。
- 基準預設 `<登記簿>/skill-sync/<名稱>.json`；以本機為準，遠端多出的檔刪除。本機缺少 `SKILL.md` 時停止。
- `--apply` 前檢查備份空間、備份完整遠端並核對雜湊；寫完逐檔讀回。讀回失敗不更新基準，以備份還原。成功後只保留同一遠端、同一技能最新 `--backup-keep` 份（預設 5），不刪本次備份；無法確認目標的舊備份不刪。
- 用到的 OpenViking HTTP API：`GET /api/v1/skills/{name}?include_files=true&include_integrity=true`（列檔與 sha256）、`GET /api/v1/content/download`（讀原始位元組）、`POST /api/v1/resources/temp_upload`＋`POST /api/v1/skills`（安裝）、`DELETE /api/v1/fs`（刪單檔）。請求要帶非預設的 User-Agent，否則可能被前端擋成 403。
- 只能用 MCP、拿不到金鑰時的做法：MCP 的 `add_skill` 給本機目錄路徑，會回一個帶一次性 token 的上傳網址；把技能目錄壓成 zip（排除點檔與 `__pycache__`）POST 上去即安裝。這條路只能推，不能讀雜湊，所以推完要用 MCP `read` 讀回核對，再手動更新基準。

## 登記簿格式

### 項目檔（`global/` 與 `sessions/<uuid>/` 底下的 `.md`）

開頭是 YAML 頭，只寫單行 `鍵: 值`，值後面不加註解；後面是 Markdown 說明（為什麼需要、監控方法）。

| 鍵 | 意思 |
|---|---|
| `name` | 項目名稱 |
| `kind` | `process`＝背景執行的監控程式；`cron`＝harness 排程 |
| `status` | `active` 需要持續運作；`done` 不用再啟動 |
| `start`／`end` | 預計開始、結束（本地時間 `YYYY-MM-DD HH:MM`）；沒有結束時間就留空，過了 `end` 會自動改 `done` |
| `watch_uid` | 程序監看的隨機識別碼，由 `process-add`／`process-uid` 產生；優先用它與 session／global 範圍查 `ps -A -ww -o pid=,args=` |
| `running_check` | 沒有 UID 的舊登記使用的 Python `re` 正規式，比對同一次 ps 的命令欄位；cron 留空 |
| `command` | 監控命令，保留工具附加的 UID 標記；`{remaining_hours}` 換成到 `end` 剩下的小時數（無條件進位），用了就一定要寫 `end` |
| `notify` | `self` 表示監看結束會自己通知；只有確認程序仍在跑時，叫醒判定才排除它，見 [叫醒來源](wake-and-cost.md#什麼監看可以標成自己通知) |
| `cwd` | 執行目錄 |
| `schedule` | 只有 cron 用，例如 `14,44 * * * *`；排程 prompt 放在正文「## 排程內容」 |

### panes.tsv

每行一個派工中的 pane，tab 分隔：`pane`、`save`（監看存畫面的檔）、`bead`（任務 id）、`added`（登記時間）、`note`。第一行是 `#` 開頭的欄名。只有登記在本 session 的 pane 停手了才標「停手沒人接」。

### 權限

目錄 2775、檔案 664：主控與其他帳號用同一個群組共用時，600／700 會擋住別人。不放帳密，只寫腳本路徑和參數。
