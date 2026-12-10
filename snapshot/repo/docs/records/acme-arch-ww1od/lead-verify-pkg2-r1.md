# acme-arch-ww1od.1 第二包主控實測與合併（2026-12-03 13:2x）

代理交件 `report-exec-pkg2-r1.md`（status=blocked：agy、Claude Code 在測試 tab 停在信任畫面，因 `herdr tab create` 的 cwd 是 `/`）。主控改在已信任的 acme-arch 目錄補測。

| 設計第 6 節 | 結果 | 證據 |
|---|---|---|
| 1. 互動接回 | Codex 通過（第一包）；Grok 通過（代理，WILLOW739）；Claude Code 通過（MAPLE-58，`--resume a6692162-…`）；agy 通過（CEDAR-71，`--conversation 0699c327-…`） | 各接回 pane 畫面回答原代號 |
| 2. Herdr 讀 session 編號 | 四種都讀得到：codex、claude、grok、agy（`source=herdr:antigravity_cli`） | `herdr agent get` 的 `agent_session` |
| 3. 編號出現時機 | Codex、Claude、agy：送第一句話後才有；Grok 不確定 | 啟動後讀 agent_session 為空，送話後有值 |
| 4. Codex 審查唯讀接回 | `resume <編號> -s read-only -m … -c …` 可用，畫面顯示 Read Only，接回後答 ZEBRA-42 | w8:pXV 畫面 |
| 5. 關 pane 收不收背景程序 | shell 直接啟動的背景程序會隨 pane 關閉結束（代理實測）；代理自己啟動的這次沒取得 PID，未觀察到殘留 `sleep 600`。不改派工簡報 | `ps`、`pgrep` |
| 6. tab 最後一個 pane 關掉 | tab 一起消失（`tab_not_found`），監看不受影響 | 代理實測 |

另：`herdr tab create` 預設 cwd 是 `/`，未信任目錄的 Claude／agy 會停在信任畫面。派工照現行做法在已有 tab 用 `herdr pane split`，或開新 tab 後先 cd 到工作目錄。

## 程式

- 代理 071e3b2b：Grok 加入。主控 529bae80：agy 加入；可自動關的 CLI 與接回參數集中成 `RESUME_ARGS` 一處；接回參數表照實測更新。拿掉 agy 時 `pane_close_selftest.py` 失敗（反證）。自測 pane_close、panes_lock、process_watch、background_task、watch_guard 通過。
- 規範文件：`references/harness.md` 本輪新增 3 行、刪除 3 行，淨增 0。

## 還沒做

- 12/04 第一個工作天讀回：`agent-sessions.tsv` 有哪些自動關、有沒有誤關或誤擋。
