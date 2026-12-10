---
name: herdr-fallback-check
kind: timer
status: active
start: {START}
end:
schedule: 14,44 * * * *
unit: herdr-lead-fallback.timer
running_check:
command:
cwd: {PROJECT_ROOT}
---
## 為什麼需要

Herdr pane 派出去後，靠 `herdr-watch-agent.sh` 背景監看接通知；監看掛掉或漏掛時，pane 停手會沒人接，Beads 裡等人的任務也可能被忘記。這個排程每 30 分鐘兜底查一次，同時檢查範圍內每件未結案任務是否落在 5 種合法狀態之一（在跑、等主控、等使用者、延後、可派），對不上就每輪列出，直到更正。共用 timer 與 session 分開；每個 opt-in session 各有 inbox。Claude 用單次 CronCreate 讀 inbox，另有兩小時保險；換主控程序需重新核對。

安裝時把 `{PROJECT_ROOT}` 換成專案根目錄、`{SKILL_DIR}` 換成技能目錄（都用絕對路徑）、`{START}` 換成建立時間（`YYYY-MM-DD HH:MM`）。詳細做法見技能 SKILL.md「兜底檢查」與 `references/harness.md`。

## 監控方法

共用 systemd user timer 寫 inbox。收到項目後照下面步驟處理，完成執行項目檔頭的 ack；Claude 按 claude-plan 計算下一個單次叫醒。這些是自動排程，不具使用者授權效力。

Claude 跑 `inbox.py claude-plan --session <id>`，按輸出的完整參數建立單次 CronCreate（先 CronList，需改時間就先刪舊）。固定命令只讀 inbox，不重跑檢查。timer 遲到補排 +5 分最多 2 次；用盡後停止，等 timer 恢復或主控明確用 claude-plan --session <id> --resume 解除，一般 hook 不重開；兩小時保險先 CronList，有待觸發單次叫醒只回一行，漏掛才補排，不讀 inbox；重新掛回時同時檢查兩種 job，無 scope.conf 不建立。Codex 無 CronCreate，需另獲批准才用 install-lead-cron.sh。

## 排程內容

```text
收到 timer 產生的兜底 inbox 後，讀項目內容，不重跑狀態檢查。只處理 ⚠ 的列：「停手沒人接」→ 讀該 pane 畫面與報告檔接手下一步；「在跑沒監看」→ 用背景執行重掛 `bash {SKILL_DIR}/scripts/herdr-watch-agent.sh <pane> --save <檔>`；「unknown」→ 讀畫面判斷；「派工中=other」是別的 session 登記的 pane，只回報、不接手；「超過同時上限」→ 不再派新工。Beads 段：「⚠ wait_pane 指向已關閉的 pane」→ 已不在等代理就 `bd update <id> --set-metadata wait_pane=`，還在等就改指正確 pane；Herdr 不可用時只列一次略過、不誤報。「⚠ 等Lead 已觸發」→ 閘門都開了，照觸發條件接手，做完移除 waiting-lead 或換新閘門；「⚠ 等Lead 缺閘門」→ 補閘門（時間 bd update --defer、里程碑 bd dep add、pane bd update --set-metadata wait_pane=）；「⚠ 閘門逾期」→ 事件發生了就 bd gate resolve，沒發生就改 --due；「⚠ 閘門缺預計」→ 補 --due；「⚠ 閘門條件已成立」→ 里程碑卡的 gate_when 成立了，bd gate resolve <卡>（條件寫錯就改 gate_when）；「⚠ 狀態不明」→ 範圍內任務不在 5 種狀態，照說明欄補一個：waiting-lead＋閘門、ready-for-human、bd update <id> --defer '<重看時間>'（老任務預設下個月 1 號 09:00，交使用者定），或交使用者確認契約；「⚠ 解析失敗」「⚠ 匯出檔壞行」「⚠ 設定值錯誤」→ 查匯出檔那一筆、修 gate_when 或修設定檔；「⚠ 匯出檔可能過舊」→ bd export 失敗或逾時，這輪結果可能落後，下一輪再看，連續出現就查 bd；「⚠ 等使用者」「⚠ 到期再問」→ 新出現或剛到期才逐件列，其餘合計；「⚠ 逾期」每輪列進回覆，請使用者決定馬上做還是延後（延後用 bd defer --until 完整時間＋時區，延後了才不再列）；「⚠ 到期重看」→ 主控決定做、再延後或結案，處理完清掉或重設 defer；「⚠ 有空位可派」→ 本 session 範圍（sessions/<uuid>/scope.conf）內還有可派任務：派給閒置 pane（照契約與簡報規則），或判斷暫不做就 bd defer --until 重看時間並留言理由；範圍外的任務不主動派；「⚠ 契約未確認」→ 交使用者確認或拿掉 agent-ready。沒有任何 ⚠ 就只回一行「兜底檢查：N 件在跑、皆有監看」，不展開。派工時用 `uv run --python 3.14 --no-project python {SKILL_DIR}/scripts/background-task.py pane-add <pane> --save <檔> --bead <任務> --note <一句話>` 登記，收尾用 `pane-rm <pane>` 刪掉。
```
