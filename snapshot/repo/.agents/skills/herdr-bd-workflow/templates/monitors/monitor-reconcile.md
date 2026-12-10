---
name: monitor-reconcile
command: @PYTHON@ @SKILL@/scripts/monitor.py reconcile
cwd: @PROJECT_ROOT@
schedule: *-*-* 04:17:00
timeout: 120
owner_task: acme-arch-cd3d
expires: 2027-04-30
---
## 為什麼需要

每天清點一次：監控到期前 3 天提醒、過期自動撤除、孤兒 systemd 檔自動刪、登記了卻沒裝或停擺的告警、清掉超過保留天數的舊告警。

放進 `.background-task/monitors/` 前，把 `@PYTHON@`、`@SKILL@`、`@PROJECT_ROOT@` 換成實際值，再 `monitor.py apply --apply --reviewed`。
結果寫成來源 `monitor-reconcile` 的告警，要有 session 的 `FALLBACK_ALERT_SOURCES` 訂閱它才看得到。
