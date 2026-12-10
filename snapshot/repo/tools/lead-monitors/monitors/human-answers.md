---
name: human-answers
command: @PYTHON@ @PROJECT_ROOT@/tools/lead-monitors/human_answers.py
cwd: @PROJECT_ROOT@
interval: 30s
accuracy: 1s
timeout: 25
owner_task: acme-arch-xhs3.3.4
fail_alert_after: 1
state_dir: @PROJECT_ROOT@/.cache/lead-monitors/human-answers
expires: 2026-11-12
---
## 為什麼需要

只讀 Beads 事件紀錄，將獨立決策卡的回答或略過送到卡片記載的主控；閘門關閉時送到被擋任務記載的主控。首次執行只建立基準；舊紀錄已裁切時提示補查。之後沿用檢查點，讀取失敗或未處理紀錄被截斷就停止並告警。啟用前需確認指定主控已掛 `alert.sh`，以及排程和 Beads 指向相同副本與分支。
