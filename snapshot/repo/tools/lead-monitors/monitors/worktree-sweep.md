---
name: worktree-sweep
command: /usr/bin/env ACME_BASE_ARCHIVE_KEY=/home/execuser/.config/example-secrets/archive-key-a ACME_ARCHIVE_KEY=/home/execuser/.config/example-secrets/archive-key-b ACME_ARCHIVE_KNOWN_HOSTS=/home/execuser/.config/example-secrets/archive-known-hosts /usr/bin/nice -n 19 /usr/bin/ionice -c3 /home/execuser/.local/share/uv/python/cpython-3.14-linux-x86_64-gnu/bin/python3.14 -I /home/repo_owner_acct/acme-arch/.agents/skills/herdr-bd-workflow/scripts/worktree-sweep.py --daily --apply
cwd: /home/repo_owner_acct/acme-arch
schedule: *-*-* 05:00:00
timeout: 10800
owner_task: acme-arch-l2ro0.3
fail_alert_after: 1
state_dir: /home/repo_owner_acct/acme-arch/.cache/lead-monitors/worktree-sweep
expires: 2027-05-11
---
每日在夜間快照後依設定確認主線：遠端主線先 fetch，本機主線直接讀取，不 fetch。重新檢查合併與安全狀態後，依規則備份或直接清理並寫紀錄；舊隔離資料仍依三天期限檢查。當日快照缺少或主線檢查失敗時停止該範圍。此檔為待審範本，尚未安裝。
