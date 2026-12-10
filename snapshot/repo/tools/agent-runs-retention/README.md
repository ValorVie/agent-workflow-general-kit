# 代理登記簿每日封存排程

這是待 Lead 審查的候選排程，尚未安裝。它由 ctl-host-old 的 `execuser` user systemd（該帳號的服務管理器）執行，讀寫 acme-arch 的 `.background-task/runs/`，不改 hook 或 Beads。每日 04:30 起隨機延後最多 15 分鐘；錯過時由 Persistent 補跑。封存和保留規則、預覽與找回方式見 [代理登記與監控排程](../../docs/agents/agent-lifecycle.md#封存與找回)。session 結束狀態依最後一筆 `session_start`／`session_end` 判定；最後是 start 代表已重新開始，採沒收尾的預設三天門檻。

啟用前，確認所有寫入 `runs/` 的程式都已換成審過的新版，事件檔寫入端使用檔案鎖；包含每個實際使用的 checkout、hook 與已載入舊程式的長時間程序。逐一在實際執行的 checkout 根目錄核對以下入口：

```bash
rg -n 'agent-runs.py|runs\.append\(|runs\.atomic\(|\.reported\.json' .claude/settings.json .codex/hooks.json .agents/skills/herdr-bd-workflow/scripts/agent-runs.py .agents/skills/herdr-bd-workflow/scripts/claude-wake.py .agents/skills/herdr-bd-workflow/scripts/inbox.py
grep -l 'flock' .agents/skills/herdr-bd-workflow/scripts/agent-runs.py
```

已知事件入口包括 Claude／Codex hook、`agent-runs.py start`／`end` 與 `claude-wake.py`；`inbox.py` 另寫 `.reported.json`，該配對檔沒有共用事件檔鎖。檢查其他部署或自訂入口，必要時更新或停止仍載入舊版的程序。`grep` 只確認檔案有該字串，不證明執行中的程序已換版，也不表示配對檔有鎖；無法確認時不要啟用。

Lead 完成審查後，先在實際 repo 根目錄執行 `uv run --offline --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/agent-runs.py prune`，核對所有候選及過期目錄，再決定是否啟用。確認 `uv`、Python 3.14、目錄存取、`systemctl --user is-system-running` 與 user linger 狀態。若 unit 已存在，先停止並備份原檔；確認碰撞、權限或回復前提不明時停止。

以 `execuser` 安裝：將本目錄的 `.service` 和 `.timer` 複製到 `~/.config/systemd/user/`，執行 `systemctl --user daemon-reload` 和 `systemctl --user enable --now agent-runs-retention.timer`。用 `systemctl --user status agent-runs-retention.timer` 和 `systemctl --user list-timers agent-runs-retention.timer` 確認下一次時間；`journalctl --user -u agent-runs-retention.service` 查看實際執行結果。安裝不等於第一次封存已成功。

要停用時執行 `systemctl --user disable --now agent-runs-retention.timer`，移除這次安裝的兩個 unit，若事先有舊檔則還原，然後 `systemctl --user daemon-reload`。已封存的紀錄依上方文件找回；已刪除的過期封存不能以停用排程還原。設定或執行失敗時查看 journal 並停止，勿自行覆蓋檔案。
