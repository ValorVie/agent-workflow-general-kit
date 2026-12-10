<!-- 來源：docs/agents/model-observations.md 的第 1 節與第 7.5 節；移除累積觀察、來源案例與來源環境批准，規則路徑改通用版；7.5 節兩個條目的開頭近似使用者原句，改成做法句。 -->

# 模型派工觀察與回測

這份文件記錄每次派工交件的結果，用來觀察各模型的傾向，並決定簡報要怎麼寫。這裡寫的是觀察，不是定論：樣本少的時候只能當提醒，要累積一段時間、回頭驗證過，才寫成派工規範（使用者 2026-10-27）。

角色與模型的設定只看 `models.conf`；角色分工、升級條件與 10/26 以前的模型觀察見 `rules/model-collaboration/1-roles-tiers-models.md`。

## 1. 每次交件記一筆

代理交件、Lead 覆核和審查都結束後，在派工紀錄表加一列。欄位：

| 欄位 | 寫什麼 |
| --- | --- |
| 日期、任務 | Beads 編號與一句話說明 |
| 角色／模型 | 例如 EXEC／terra xhigh |
| 類型 | 程式工具、資料統計、文件改寫、文件新寫、調查寫作 |
| 輪數 | 交件幾次才通過 |
| 退回原因 | 每一輪歸一類，見下表 |
| 審查結果 | 審查者與必改、建議改的數量 |
| 紀錄 | `docs/records/` 下的路徑 |

退回原因分五類。回測時只有 C 類算模型的問題，其他類不能拿來評斷模型：

| 分類 | 意思 | 例子 |
| --- | --- | --- |
| A 簡報或需求 | 主控沒寫清楚、寫錯，或使用者途中擴大需求 | 簡報說「各 repo」，工具就把整個家目錄走了一遍 |
| B 環境 | 權限、沙盒、外部服務的限制 | git 拒絕讀擁有者不同的 repo |
| C 模型缺陷 | 簡報寫了，代理沒做到或做錯 | 只修被點名的那一處，同類的地方沒改 |
| D 正確停手 | 碰到簡報沒涵蓋的狀況，停下來問 | 發現備份裡有不能重建的證據，停下來不刪 |
| E 多做 | 加了使用者沒要、正式現況也沒有證據支持的檢查、停止條件、步驟或保護 | 一行可改回的變更寫成腳本加後端狀態停止條件 |

### 7.5 Codex 共同注意事項（harness 層）

- 走 Herdr，不走 `codex exec` 黑盒。長任務跑數小時、中途會 blocked 等人，看得到畫面才知道它卡在哪、問什麼。
- 長時 Codex session 在跑時，不要另起新的 codex 程序（含 `codex exec` 終審）。新程序啟動會更新外掛快取目錄，舊 session 的 hook 路徑失效，每個工具呼叫都印 `Hook failed`（只影響記憶記帳，不擋工具，重啟 session 才恢復）。
- Herdr 版面與開窗：慣例：**一個任務一個 tab**（`--label` 用任務代號加短名，例如 `<任務>-<短名>`），左 pane 執行、右 pane 審查（`pane split --direction right`）；只有一個代理就一 tab 一 pane。**一個 tab 最多兩個 pane**（使用者 2026-10-19）：第三個代理一律開新 tab，不再 split；已超過的用 `herdr pane move <pane> --new-tab`（或 `--tab <tab> --split right` 併到只有一個 pane 的 tab）拆開，pane 編號不變、監看不斷，但 move 會搶焦點，搬完要 `herdr tab focus <原本的 tab>` 切回。代理用 `agent start <名稱>` 命名成 `<任務>-exec`／`<任務>-review`。開窗一律 `--no-focus`，不搶使用者焦點。只關自己開的 tab。**任務交件、報告寫進檔案、Lead 處理完（合併、轉派或結案）就關那個 pane，不必等使用者看過**（使用者 2026-10-19）。後續需要同一位代理時開新 pane 接回原 session，接不回才開全新 session。使用者開的窗一律不關。主控的 tab 只放主控：開代理窗用 `herdr tab create`，不對主控自己的 pane 下 `pane split`（使用者 2026-10-29）。`herdr agent prompt` 與 `pane send-text` 各自單獨一個 Bash 呼叫，寫檔、留言、commit 放另一個：守門程式擋下時整條命令都不會跑。
- Codex 啟動時明確傳入角色設定，不依賴 `~/.codex/config.toml` 的預設值。以下 Bash 範例從專案根目錄讀設定；EXEC 改成 REVIEW 或 REVIEW_HIGH 就是審查角色，審查另加 `-s read-only`。啟動後用 `herdr agent read <名稱> --source visible` 核對模型與推理強度，再送簡報。

```bash
role_values=$(bash docs/agents/read-model-role.sh EXEC) || exit
mapfile -t role_values <<<"$role_values"
herdr agent start "任務-exec" --kind codex --pane "<執行-pane>" -- \
  -m "${role_values[0]}" -c "model_reasoning_effort=\"${role_values[1]}\"" -c daybreak=false
```

非 SENSITIVE 角色一律加 `-c daybreak=false`（使用者 2026-10-25）：任一 Codex 視窗打 `/daybreak` 會寫回全域 `~/.codex/config.toml` 的 `daybreak`，之後別的視窗收到簡報時，sol／astra 只會回「Daybreak support for model … could not be confirmed」就停下，畫面和狀態看起來像已做完。送出簡報後讀回畫面，看到這句就在該視窗送 `/daybreak` 關掉再重送。

需要現場唯讀讀回時，用 `<唯讀讀回啟動工具>`，預設讀 REVIEW；符合升級條件加 `--high` 讀 REVIEW_HIGH。先預覽，人工核對目標後才加 `--run`。
- 開新 Codex 程序前先看 `herdr agent list`：新程序啟動時可能刷新外掛快取目錄，讓**進行中**的 Codex session 每次工具呼叫都印 Hook failed（只壞記憶記帳，不擋工具，見 `codex-plugin-refresh-breaks-running-hooks` 記憶）。有長任務在跑時，盡量等它 idle 再開新窗；開了就在回報裡註明。
- Codex 一再斷線就關掉重開（使用者 2026-10-13 定）：同一個 session 第二次 `stream disconnected`（OpenAI 端）就不再叫它接續，主 session 自己砍掉重開，不用問。做法：先 `herdr agent read <pane> --source recent-unwrapped --lines 300` 存到簡報目錄留紀錄，`ps` 確認它開的背景測試有沒有還在跑，唯讀看 worktree 的 `git log`／`git status`；然後 `herdr pane close <舊 pane>`，在同一個 tab `pane split` 開新 pane、`agent start <名稱>-2`，送一份接續簡報。接續簡報要寫清楚：原簡報路徑與共同規則、已 commit 的雜湊、未 commit 的檔案與它做到哪、哪些測試證據有效哪些不算（斷線中途的不算）、範圍變更、每做完一件就 commit。完整上下文都在簡報檔，不需要舊 session 的記憶。
- Codex 出現失敗時先重開（使用者 2026-10-15）：畫面出現 `Hook failed／hook exited with code 1` 或其他莫名失敗，很高機率是外掛自動更新讓進行中 session 的 hook 路徑失效（見 `codex-plugin-refresh-breaks-running-hooks` 記憶），不是任務本身出錯。等它做到能停的點（commit、報告寫完、閒置），照上一條的砍掉重開程序重開，不讓它帶著壞 hook 接下一件。工作中的 pane 讀不到捲動歷史，存畫面改用 `--source visible`。
- 使用者指定了窗口就用指定的；對照看分頁名稱（`herdr tab list`）與 `herdr agent list` 的 pane_id，不只看終端標題（10/12 曾因此差點拿錯 pane）。
- Codex 的 session 紀錄不含 hook 的 stderr。查 hook 問題要看外掛目錄的時間。
- 新開的 Codex 畫面跳「N hooks need review」或 `hook approval required`：主控自己處理。選 `1. Review hooks` 逐一看 Source，全是 `openviking-memory@openviking` 就備份 `~/.codex/config.toml` 後按 `t` 信任；不選「Continue without trusting」、不丟給使用者，有不認識的來源才停下問（使用者 2026-11-27）。
- 畫面停在 `Selected model is at capacity`：送「繼續」，每次在 `.cache/watch-screens/capacity-resume.log` 記一行；同一個 pane 30 分鐘內超過 5 次才用 🟡 問使用者，每個代理分開算（使用者 2026-10-26）。出現「Conversation interrupted」緊接「Service tier set to default」是服務層切換，也是送「繼續」。
