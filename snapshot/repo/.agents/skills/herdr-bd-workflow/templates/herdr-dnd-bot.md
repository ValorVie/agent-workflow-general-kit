---
name: herdr-dnd-bot
kind: process
status: prepared
start:
end:
running_check: dnd_bot.py
command: systemctl --user start herdr-dnd-bot.service
cwd: @PROJECT_ROOT@
---

勿擾 bot 與送達服務的登記。安裝不開勿擾，不因載入背景監控自動啟動。
開關與實際狀態以 `.background-task/dnd/state.json`、bot 心跳及 user unit 讀回為準。
由 execuser 執行，沒有 sudo、正式機、DB 或 SHAREDFS 寫入路徑。
完整操作見 `.agents/skills/herdr-bd-workflow/references/dnd.md`。
`herdr-dnd-deliver.path` 監看決定觸發檔；關閉後不送新項目。
