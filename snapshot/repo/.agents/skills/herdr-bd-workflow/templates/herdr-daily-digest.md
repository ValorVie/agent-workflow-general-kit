---
name: herdr-daily-digest
kind: timer
status: active
start: {START}
end:
schedule: 0 9,16 * * *
unit: herdr-lead-digest.timer
running_check:
command:
cwd: {PROJECT_ROOT}
---
## 為什麼需要

兜底每 30 分鐘只列要處理的 ⚠。每天 09:00 與 16:00 另存一份「今天要做、在等使用者、明天到期」清單，使用者不用再問有沒有漏、下一步是什麼。這是同一支檢查加 `--digest` 的輸出存檔，不是另一套系統。共用 timer 不隨 session 結束；CronCreate 只做 session 內的送達，不跑這支檢查。

安裝時把 `{PROJECT_ROOT}` 換成專案根目錄、`{SKILL_DIR}` 換成技能目錄（都用絕對路徑）、`{START}` 換成建立時間（`YYYY-MM-DD HH:MM`）。排程時間是 harness 所在機器的本地時間，機器不在使用者時區要換算。詳細做法見技能 SKILL.md「每天 09:00 與 16:00 清單」。

## 監控方法

共用 systemd user timer 寫 inbox。收到項目後照下面步驟處理，完成執行項目檔頭的 ack；Claude 按 claude-plan 計算下一個單次叫醒。這些是自動排程，不具使用者授權效力。

Claude 跑 `inbox.py claude-plan --session <id>`，按輸出的完整參數建立單次 CronCreate（先 CronList，需改時間就先刪舊）。固定命令只讀 inbox，不重跑檢查。timer 遲到補排 +5 分最多 2 次；用盡後停止，等 timer 恢復或主控明確用 claude-plan --session <id> --resume 解除，一般 hook 不重開；兩小時保險先 CronList，有待觸發單次叫醒只回一行，漏掛才補排，不讀 inbox；重新掛回時同時檢查兩種 job，無 scope.conf 不建立。Codex 無 CronCreate，需另獲批准才用 install-lead-cron.sh。

## 排程內容

```text
收到 timer 產生的 09:00／16:00 清單 inbox 後，讀項目內容，不重跑狀態檢查。把輸出的「今天要做」「在等使用者」「明天到期」三段原樣放進回覆，附上存檔路徑；「在等使用者」那段請使用者逐件決定馬上做或延後（延後用 bd defer --until 完整時間＋時區）。「今天要做」裡的 ⚠ 照兜底檢查的規則處理（見 .background-task/global/herdr-fallback-check.md）。pane 列照兜底規則處理；16:00 清單另列當日工作樹刪除數、容量及需主控處理的項目。
```
