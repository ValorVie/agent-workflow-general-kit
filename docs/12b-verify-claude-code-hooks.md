# 裝完的檢查清單之二：Claude Code 的 hook

這一頁是 `docs/12-verify-checklist.md` 的第 5 節，因為大小拆出來。`<技能>`、`K/` 與〔選用：<組名>〕的意思和那一頁相同。

## 5. Claude Code 的 hook

開一個新的 Claude Code session，依序確認。

| 檢查 | 怎麼看 | 預期 |
|---|---|---|
| 看得到技能 | 請主控列出它看得到的技能 | 清單裡有 `herdr-bd-workflow`。沒有的話回去看 `docs/07-harness-claude-code.md` 的「讓 Claude Code 看得到技能」 |
| 開工帶入 Beads | 開工後的第一則回覆之前 | 對話裡有 Beads 的工作方式說明 |
| session 有被登記 | 看 `.background-task/runs/<session 編號>.jsonl` | 有一筆 `session_start` |
| hook 沒有出錯 | 看 `.background-task/runs/hook-errors.log` | 不存在，或沒有新的內容 |
| 回覆語言的檢查會動 | `uv run --python 3.14 --no-project python .claude/hooks/zh-reply-guard.py --self-test` | 印出 `self-test ok`。使用者不用中文、已經拿掉這條 hook 的專案略過這一列，改確認 `.claude/settings.json` 裡沒有掛它 |
| 決策卡的檢查會動 | 請主控回一行帶黃燈、但不附卡號的事件行 | 被擋下並要求補卡號；`.background-task/ask-card-blocks.jsonl` 多一筆 |
| 決策卡的檢查認得新的前綴 | 開一張決策卡，請主控回一行帶黃燈、附上這張卡號的事件行 | 沒有被擋。附了卡號還被擋，是 `ask-card-guard.py` 的 `CARD` 正規式裡的前綴沒有改，或卡號比正規式要求的 4 個字元短 |
| 派工前的檢查會動 | 對一個沒有掛監看的窗格執行 `herdr agent prompt` | 被擋下 |
| 子代理對得到任務 | 開一個子代理，提示第一行寫 `lens-run: <任務編號>`，再看執行紀錄 | 有一筆把子代理連到那個任務的紀錄。手動跑定時檢查時沒有「⚠ 子代理沒對應任務」；有的話是 `agent-runs.py` 的 `claude_marker()` 寫死的來源前綴沒有改，Codex 那邊的 `codex_marker()` 也把編號補成同一個前綴 |
| 〔選用：排程與撈漏〕排程的登記 | 照 `inbox.py claude-plan` 的輸出建立排程後 | hook 記下排程的編號；之後列出排程時不會提示重複 |
| hook 指到的腳本都在 | 在新專案的根目錄執行下面的命令 | 沒有輸出。印出「缺」的那一條，要嘛補上腳本，要嘛連 hook 一起拿掉 |

```bash
grep -o '\$CLAUDE_PROJECT_DIR/[^"\\]*\.py' .claude/settings.json | sed 's|\$CLAUDE_PROJECT_DIR/||' | sort -u |
  while read -r f; do test -f "$f" || echo "缺 $f"; done
```

這一項最先做。有 `|| :` 的 hook 指到的腳本缺了會靜靜放行，守門等於沒裝；沒有 `|| :` 的 2 條缺了會出現失敗提示、不擋操作，說明在 `docs/07-harness-claude-code.md`。在通用版的快照上跑，9 支都在，含共用工作目錄的 git 守門與記憶索引守門。

回覆語言、決策卡、派工前這三種檢查最容易靜靜失效。任何一列沒有反應，先查 `uv`、`timeout` 與腳本的路徑，再查 `docs/11-adjustments.md` 的「要改程式或連動好幾個檔的」有沒有改。

開工檢查：

| 檢查 | 怎麼看 | 預期 | 出處 |
|---|---|---|---|
| 自測 | `uv run --python 3.14 --no-project python <技能>/scripts/tests/lanes_start_selftest.py` | 印出 `lanes_start_selftest OK`。換了任務編號的前綴之後，這支裡寫死的編號要跟著改 | `K/scripts/tests/lanes_start_selftest.py` 的 `issue()` 與 `result()` |
| 沒有開工紀錄會被擋 | 開一件測試任務，不跑開工檢查；開一個子代理，提示第一行寫 `lens-run: <任務編號>` | 被擋下，理由是「<任務編號> 沒有開工紀錄，請先執行 task-order.py start」。沒被擋時先看前綴有沒有改 | `K/scripts/start_guard.py` 的 `main()` |
| 經 Herdr 派工也會被擋 | 對一個掛了監看的窗格執行 `herdr agent prompt <窗格> "lens-run: <任務編號> …"` | 被擋下，理由同上 | `K/scripts/herdr-watch-guard.py` 的 `main()` |
| 開工檢查通過後放行 | `uv run --python 3.14 --no-project python <技能>/scripts/task-order.py start <任務編號>`，再開同一個子代理 | 印出「可以開工：」加理由；任務的 metadata 多了 `start_ok_at`；`.background-task/task-order-start.jsonl` 多一筆；子代理沒被擋。印「不能開工：」時照理由補線別與分類 | `K/scripts/task-order.py` 的 `start_locked()` |

`start_guard.py` 查 Beads 出錯時印「⚠ 開工紀錄檢查失敗」並放行，所以 `bd` 壞了這一項也不會擋。

交件後自動關窗格：

| 檢查 | 怎麼看 | 預期 | 出處 |
|---|---|---|---|
| 自測 | `uv run --python 3.14 --no-project python <技能>/scripts/tests/pane_close_selftest.py` | 印出 `pane close selftest PASS` | `K/scripts/tests/pane_close_selftest.py` |
| 開關是開的 | 環境變數與 `.background-task/fallback.conf` 裡的 `PANE_AUTOCLOSE` | 沒有設，或是 `1`。設成 `0` 時下面兩列什麼都不印 | `K/scripts/background-task.py` 的 `pane_autoclose_enabled()` |
| 交件找得到 | 派一件工作，代理交件後，在主控提交之前與之後各跑一次 `uv run --python 3.14 --no-project python <技能>/scripts/background-task.py pane-close-delivered --session <主控的 session 編號>` | 提交前印 `PANE_KEPT pane=… reason=no_committed_recent_delivery`；提交後印 `PANE_READY pane=… bead=…` | `K/scripts/background-task.py` 的 `cmd_pane_close_delivered()` |
| 提交後自動關 | 主控在 Claude Code 裡用 `git commit` 提交交件檔與報告 | 那個窗格被關掉；`docs/records/<任務編號>/agent-sessions.tsv` 多一列 `closed`，最後一欄是接回那個代理的命令 | `K/scripts/pane-commit-hook.py` 的 `main()`、`K/scripts/background-task.py` 的 `cmd_pane_close_delivered()` |

找得到交件的條件：窗格用 `background-task.py pane-add` 登記在這個主控底下；代理的狀態是閒置或完成；任務目錄有 `.done` 或 `*.done` 交件完成檔，內容有 `pane=` 那個窗格。`time=` 有寫時要帶時區而且晚於登記時間；沒寫時，交件完成檔要是登記之後寫入並提交的。`report=` 有寫時指到的報告要在 `docs/records/<任務編號>/` 底下；沒寫時用同名的 `.md`，它也要是登記之後寫入並提交的。交件完成檔與報告都已提交、沒有未提交的修改。印 `PANE_KEPT` 時，`reason=` 後面就是不符合的那一條；完全找不到對得上窗格的完成檔時是 `no_matching_done`。

