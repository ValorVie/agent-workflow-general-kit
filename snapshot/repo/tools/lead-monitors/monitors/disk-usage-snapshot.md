---
name: disk-usage-snapshot
command: /home/execuser/.local/share/uv/python/cpython-3.14-linux-x86_64-gnu/bin/python3.14 -I /home/repo_owner_acct/acme-arch/tools/lead-monitors/disk-usage-snapshot.py snapshot
cwd: /home/repo_owner_acct/acme-arch
schedule: *-*-* 01:37:00
timeout: 10800
owner_task: acme-arch-l2ro0.1
fail_alert_after: 2
state_dir: /home/repo_owner_acct/acme-arch/.cache/lead-monitors/disk-usage-snapshot
expires: 2027-05-11
---
## 為什麼需要

負責人：ACME 主控。使用者 11/11 要求每晚自動記錄一次各目錄用量。每晚以 execuser 跑 du（深度 4，不跨檔案系統）及工作樹盤點存快照，各保留 14 份；根磁碟可用空間低於 50G 印告警。問「容量用在哪」時跑 `disk-usage-snapshot.py diff` 比最近兩份，幾秒內有答案。只讀量測、只寫自己的快照目錄。
