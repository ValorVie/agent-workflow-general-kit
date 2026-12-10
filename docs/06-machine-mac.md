# Mac 的機器層

Mac 上這套流程只有一部分能用：規則、技能、任務系統、Herdr 的派工與監看都可以；所有靠排程自動發生的事都沒有實作。這一頁列出哪些能用、哪些是缺口，缺口只寫現況，不提供替代的實作。

來源專案沒有在 Mac 上跑過主控。下面的「能用」是照程式與文件讀出來的，沒有實測。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 能用的

| 能力 | 依據 |
|---|---|
| 規則檔、守則文件、技能 | 純文字，和系統無關 |
| `bd` 與任務流程 | 來源沒有寫 Mac 上的安裝方式；`bd` 本身不依賴 systemd |
| Herdr 的派工與背景監看 | `K/scripts/herdr-watch-agent.sh` 的 `child_cpu()`、`K/scripts/herdr-agents-status.sh` 的 `load_conf()` 與 `run_timeout()` 已經處理 Mac 與 Linux 的差異 |
| 登記簿的查詢與接手 | `K/scripts/background-task.py` 的 `own_ancestors()` 與 `cmd_list()`：沒有 `/proc` 時改問 `ps` |
| 手動跑一次定時檢查 | `bash .agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh`，唯讀 |
| 決策卡 | `ask.py` 只用到 `bd` |
| Claude Code 與 Codex 的專案 hook | 要先裝 GNU coreutils，見下面 |

## 缺口

| 缺的東西 | Linux 上怎麼做 | Mac 的狀況 |
|---|---|---|
| 定時檢查與每日清單的定時執行 | systemd 的 timer | 沒有實作。安裝程式只會產生 systemd 的單位檔 |
| 主控被定時叫醒 | timer 把提醒寫進收件匣，Claude Code 的排程去讀 | 沒有 timer 就沒有東西寫進收件匣。來源的規則是 timer 壞掉時由主控修好，不改成在對話裡重跑檢查 |
| 長期監控的排程 | `monitor_systemd.py` | 程式註解寫明只有 Linux 的轉接層，Mac 的 launchd 版本「之後補」。出處是 `K/scripts/monitor.py` 開頭的說明與 `transport()`。行事曆同步也是靠這個框架排的 |
| 告警轉 Discord | `systemd-creds` 解密機器人的 token | 註解寫明 Linux 專屬，Mac「之後補」。出處是 `K/scripts/monitor.py` 的 `send_discord()` |
| Claude Code 主控的等待程式 | 讀 `/proc` 判斷 hook 的新舊與開機編號 | `K/scripts/inbox.py` 的 `process_generation()`、`hook_generation()`、`update_waiter()` 沒有 Mac 的分支。這個叫醒方式在來源專案還在試行，Mac 上會怎樣沒有驗證 |
| 勿擾模式的機器人與送回決定 | 三個 systemd 單位，其中一個靠「目錄不空就觸發」 | 沒有實作，也沒有寫對應的做法 |
| Beads 的伺服器模式常駐 | systemd 的服務單位 | 沒有實作。安裝 Dolt 的命令也寫死 Linux 的檔名 |
| 每天提交 Beads 的匯出檔、封存執行紀錄 | systemd 的 timer | 沒有實作 |
| 代理執行紀錄裡的程序辨識 | 讀 `/proc` 取程序啟動時間 | `K/scripts/agent-runs.py` 的 `pid_start()` 與 `harness_pid()` 沒有 Mac 的分支。影響多大沒有查 |
| 清理 worktree | glibc 的 `renameat2`；讀 `/proc` 與 `pgrep` 找還在用的 worktree | `K/scripts/worktree-sweep.py` 的 `rename_noreplace()`，Mac 上不能用。`K/scripts/worktree_simple.py` 的 `process_dirs()` 要求 1 號程序是 systemd，不是就停 |

Codex 主控的 crontab 備援 `K/scripts/cron-install.py` 只用到 `crontab` 命令，Mac 上有機會能用。但它判斷「還沒有 crontab」是比對一句英文訊息，Mac 的訊息是否相同沒有查；而且它是備援，設計上在 timer 正常時會略過自己。

## 要先裝的東西

腳本假設 GNU 版的工具與新版的 bash。Mac 內建的是 BSD 版與 bash 3.2。

| 工具 | 哪裡用到 | Mac 內建的狀況 |
|---|---|---|
| `timeout` | `snapshot/repo/.claude/settings.json` 裡三條 hook；Beads 的 git hook；`snapshot/repo/.beads/hooks/pre-commit` 尾端呼叫 `codex-rules-limit.py` 的那一段 | 沒有。Beads 的 hook 找不到時會退回用 `perl`；呼叫 `codex-rules-limit.py` 的那一段沒有退路，印一行「沒有完成檢查，放行」的警告；Claude Code 那三條沒有退路，會因為「失敗就放行」而靜靜失效 |
| bash 4 以上 | `snapshot/repo/docs/agents/read-model-role.sh`、`snapshot/repo/tools/git-hooks/staged-group-readable.sh` | 內建 3.2 |
| `stat -c` | `snapshot/repo/tools/git-hooks/staged-group-readable.sh` 的 `fix()` | BSD 版的參數不同 |
| `sed -i` | `snapshot/repo/tools/lead-monitors/lib.sh` 的 `lm_seed()` | BSD 版的用法不同 |
| `du --max-depth`、`ionice` | `snapshot/repo/tools/lead-monitors/disk-usage-snapshot.py` 的 `snapshot()` | 沒有 |
| `shuf` | `snapshot/repo/docs/agents/review-templates/blind-docs.sh` | 沒有 |
| `realpath -m`、`date --iso-8601` | 選用技能 `prime-agent-delegate` 的腳本 | BSD 版不支援 |

這張表裡 `timeout` 最重要：沒有它，回覆語言的檢查與決策卡的檢查兩條 Stop hook，加上決策卡的檢查在每次執行 Bash 之後的那一條，都不會動作，而且不會有錯誤訊息。

## 在 Mac 上用這套流程的方式

照現況，Mac 適合兩種用法：

1. **當工作代理的機器。** 主控在 Linux，用 Herdr 把工作派到 Mac 上的代理。來源專案有一條這樣的線，目前暫停，工具沒有收，見 `docs/13-not-included.md`。
2. **手動的主控。** 沒有定時的定時檢查與叫醒，主控要自己定期跑 `herdr-agents-status.sh`，並靠使用者提醒。規則裡依賴排程的句子在這種用法下不成立，新專案的規則檔要改掉，例如「每 30 分鐘定時檢查」「每天 09:00 與 16:00 的清單」。

要讓 Mac 有和 Linux 同樣的能力，需要新寫這幾樣：定時檢查的排程的 launchd 版本、長期監控的 launchd 轉接層、機器人 token 的解密、勿擾模式的觸發方式、Beads 伺服器的常駐。這些在這個 kit 裡都沒有。
