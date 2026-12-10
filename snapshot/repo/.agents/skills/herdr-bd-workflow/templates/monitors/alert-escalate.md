---
name: alert-escalate
command: @PYTHON@ @SKILL@/scripts/monitor.py escalate
cwd: @PROJECT_ROOT@
interval: 1min
timeout: 60
owner_task: acme-arch-cd3d
expires: 2027-04-30
discord: self
---
## 為什麼需要

告警寫進去 10 分鐘還沒有任何 session 標已讀，這支監控把它轉到 Discord，附「沒有主控在處理」。沒有它，主控全不在時告警就沒人看到。

放進 `.background-task/monitors/` 前，把 `@PYTHON@`（uv 的 python 3.14 絕對路徑）、`@SKILL@`（技能目錄絕對路徑）、`@PROJECT_ROOT@` 換成實際值，再 `monitor.py apply --apply --reviewed`。
這支自己會發 Discord，所以登記 `discord: self`：它正常輸出的內容不會再轉一次。它「自己失敗」的告警照一般流程寫入（`discord_sent` 為否），沒人處理就由下一輪 `alert-escalate` 轉出；摘要印 stderr，沒事時不寫告警。
