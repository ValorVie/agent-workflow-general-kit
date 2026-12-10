# Linux 的機器層

Linux 是這套流程唯一完整支援的系統。這一頁補充 `docs/04-install-order.md` 沒有展開的部分：有哪些排程、它們的陷阱、Beads 的伺服器模式，以及多個帳號共用一個專案時要多做什麼。

來源機器是 Debian 13，x86_64，systemd 257，互動 shell 是 zsh。它對外連線走本機的 HTTP 代理：shell 裡設了大寫的 `HTTP_PROXY`、`HTTPS_PROXY`、`NO_PROXY`。新機器不一定需要代理；細節與另一台機器要怎麼辦，見 `docs/18-machine-records.md`。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 排程

〔選用：排程與撈漏〕

所有排程都是 systemd 的使用者層級單位，放在 `~/.config/systemd/user/`，用 `systemctl --user` 管理，不需要管理者權限。時間照主機的時區算；來源機器是臺灣時間。

| 單位 | 什麼時候跑 | 做什麼 | 怎麼裝 |
|---|---|---|---|
| `herdr-lead-fallback.timer` | 每小時的 14 分與 44 分 | 定時檢查，結果寫進每個主控的收件匣 | `install-lead-timer.sh` |
| `herdr-lead-digest.timer` | 每天 09:00 與 16:00，錯過會補跑 | 每日清單 | 同上 |
| `herdr-lead-tick@.service` | 被上面兩個觸發 | 執行 `lead-tick.sh --all --kind <種類>` | 同上 |
| `herdr-dnd-bot.service` | 開啟通知或勿擾模式時常駐 | Discord 機器人。屬於選用組「Discord 通知」 | `install-dnd.sh`；安裝時不會啟動它 |
| `herdr-dnd-deliver.path` 與 `.service` | 佇列目錄裡有東西時 | 把使用者在 Discord 的決定送回發起的 session。屬於選用組「Discord 通知」 | 同上 |
| `acme-mon-alert-escalate` 的 `.service` 與 `.timer` | 每分鐘 | 告警 10 分鐘沒人處理就轉 Discord | `monitor.py apply` |
| `acme-mon-monitor-reconcile` | 每天 04:17 | 核對登記的監看與實際的排程是否一致 | 同上 |
| `acme-mon-worktree-sweep` | 每天 05:00 | 清理舊的 worktree，選用。沒合併的先推到備份分支再刪；單位檔多了三個環境變數 `ACME_BASE_ARCHIVE_KEY`、`ACME_ARCHIVE_KEY`、`ACME_ARCHIVE_KNOWN_HOSTS`，指向推送用的部署金鑰與主機驗證檔。哪個 repo 用哪一把金鑰，寫在 `snapshot/repo/tools/lead-monitors/worktree-sweep.json` 的 `key_env` | 同上 |
| `acme-mon-disk-usage-snapshot` | 每天 01:37 | 磁碟用量快照，選用 | 同上 |
| `acme-mon-beads-calendar-sync` | 每 2 分鐘 | 把有日期的未結案任務單向同步到 Google 行事曆，選用，屬於選用組「行事曆同步」。要 `gws` 已登入 | 同上 |
| `agent-runs-retention` | 每天 04:30 | 封存代理的執行紀錄 | 照說明檔手動複製 |
| `acme-beads-jsonl-commit` | 每天 09:00 | 把 Beads 的匯出檔提交進 git，不推送 | 照說明檔手動複製 |
| `acme-beads-server.service` | 常駐 | Beads 的資料庫伺服器。屬於選用組「Beads 伺服器」 | 照說明檔手動複製 |

來源機器上這些單位的原樣在 `snapshot/home/.config/systemd/user/`，只用來對照，不要複製去裝。`acme-mon-` 開頭的都是 `monitor.py` 產生的。行事曆同步的時間取自 `snapshot/home/.config/systemd/user/acme-mon-beads-calendar-sync.timer` 的 `OnCalendar` 鍵；三個部署金鑰的環境變數寫死在 `K/scripts/monitor_systemd.py` 的 `install()`，只有名稱是 `worktree-sweep` 的單位會帶。

## 排程的三個陷阱

〔選用：排程與撈漏〕

1. **`PATH` 是安裝當下的複本；快照裡的單位檔這一行已經換成簡短的例子。** 安裝程式把執行安裝的那個 shell 的 `PATH` 整段寫進單位檔，包含帶版本號的 Python 與 Node 路徑。Python 或 Node 升級、舊目錄被清掉之後，排程會找不到執行檔。升級後要回復再重裝一次。出處是 `K/scripts/schedule-install.py` 的 `main()` 替換 `@PATH@` 的地方，與 `K/scripts/monitor_systemd.py` 的 `install()`。
2. **登出後會停。** 沒有啟用 linger 時，使用者登出，使用者層級的 systemd 可能跟著停。查詢用 `loginctl show-user "$USER" -p Linger`。要不要啟用由使用者決定。來源機器是 `Linger=yes`。
3. **裝好不等於有在送。** 安裝程式的自測用的是假的 `systemctl`。裝完要等下一輪，確認心跳檔 `.background-task/inbox/.timer-heartbeat-<uid>` 有更新、主控真的被叫醒。檔名由 `K/scripts/inbox.py` 的 `heartbeat()` 決定。檢查方法在 `docs/12-verify-checklist.md`。

## Beads 的伺服器模式

〔選用：Beads 伺服器〕

來源專案讓 Beads 的資料庫由一個常駐的 Dolt 伺服器管理，監聽 `127.0.0.1:13307`。來源寫的理由是讓原本由每個 `bd` 程序自己開啟的資料庫改成集中管理，出處是 `snapshot/repo/tools/beads-server/README.md` 開頭、第一個二級標題之前的說明；好幾個代理同時執行 `bd` 時不會互相擋，是從這句話推的。

- 排程單位的範本 `snapshot/repo/tools/beads-server/acme-beads-server.service` 的 `WorkingDirectory` 與 `ExecStart` 兩個鍵寫死來源專案的路徑。範本開頭的註解寫「草稿，尚未安裝」，那句已經過期。
- 說明檔有 33,872 bytes，大部分在講怎麼從舊模式切換過來，新專案用不到。要讀的是「操作身分與前置條件」一節的概要、「2. 取得並核對 Dolt 2.6.1」一節安裝 Dolt、「3. 預覽與準備狀態目錄、服務」一節後段安裝單位。切換與退回的工具沒有收。
- `bd` 每次執行時會同步匯出一份 `.beads/issues.jsonl`；定時檢查在讀不到即時資料時會改讀這一份。

`bd` 預設是內嵌模式，不需要這個伺服器。新專案用哪一種、直接用伺服器模式行不行，沒有人驗證過；讀得到的參數與建議的做法在 `docs/04-install-order.md` 的「P7 的細節」。同一台機器上第二個專案要用伺服器模式時，單位名稱與通訊埠都要換。

## 多個帳號共用同一個專案

〔選用：多帳號共用〕

來源機器上有兩個 Linux 帳號共用同一個專案目錄與同一個 Beads 資料庫。單帳號的機器整節跳過。

| 要做的 | 內容 | 出處 |
|---|---|---|
| 共用群組 | 兩個帳號都加入同一個群組 | 來源的群組與權限寫在 `rules/optional/scheduling/agent-lifecycle-wake.md` 的「執行帳號與共用路徑」一節 |
| 登記簿的權限 | 目錄 2775、檔案 664 | `K/references/general.md` 的「權限」一節 |
| `bd` 只由一個帳號執行 | 其他帳號經轉接腳本用 `sudo` 換成那個帳號執行；那個帳號自己執行時，轉接腳本直接跑實體檔 | `snapshot/repo/tools/shims/bd` 檔尾判斷 `id -un` 是不是 `BD_OWNER` 的那一段 |
| sudoers 規則 | 讓其他帳號可以不輸入密碼、以那個帳號的身分執行 `bd` | `snapshot/repo/tools/shims/bd` 檔頭的「前置條件」註解 |
| 其他帳號的 `PATH` | 把轉接腳本排在真正的 `bd` 前面 | `rules/optional/shared-accounts/issue-tracker-accounts.md` 的「本機群組共用權限」一節 |
| 提交前把檔案補成群組可讀 | 接在 Beads 的 `pre-commit` hook 後面。通用版的 `snapshot/repo/.beads/hooks/pre-commit` 已經拿掉呼叫它的那一段，啟用這一組時加回，拿掉了什麼記在 `NOT-VERBATIM.tsv` | `snapshot/repo/tools/git-hooks/staged-group-readable.sh` |
| 每個帳號各裝自己的定時檢查的排程 | 排程靠帳號的 uid 分辨該送給誰 | `rules/optional/scheduling/agent-lifecycle-wake.md` 的「合併後安裝與回復」一節 |

四個提醒：

- `bd` 會警告 `.beads/` 的權限是 0770、建議改成 0700。共用時不要照做，另一個帳號會讀不到。轉接腳本會把這一句警告濾掉。
- 擁有 `bd` 的帳號不一定要走轉接腳本。來源機器上擁有者帳號的 `PATH` 是 `~/.local/bin` 排第一、轉接腳本的目錄排在很後面，所以它直接跑實體檔，每次會印出上面那句 0770 警告。功能沒有差別，因為轉接腳本對擁有者也是直接跑實體檔。規則檔 `rules/optional/shared-accounts/issue-tracker-accounts.md` 的「本機群組共用權限」一節說擁有者在 shell 設定裡把轉接腳本排在前面，和來源機器的現況不符。
- 同一節有兩句話互相牴觸：最後一段說任何帳號的 `~/.local/bin` 不能留 `bd` 的實體檔，但轉接腳本要呼叫的實體檔就放在擁有者帳號的那個位置，見 `snapshot/repo/tools/shims/bd` 的 `BD_REAL` 變數。照轉接腳本實際的寫法為準。
- 來源機器上只有一個帳號裝了定時檢查的排程，另一個沒有裝。

## Discord 機器人的憑證

〔選用：Discord 通知〕

機器人的 token 用 `systemd-creds` 加密後放在磁碟上，用的時候解密、經管線或記憶體交給程式，不寫成明文檔。

- 加密由使用者自己在終端機做，命令在 `K/references/dnd.md` 的「安裝前先預覽」一節。代理不經手 token。
- 憑證的名稱是 `discord-bot-token`，在三個地方要一致：加密的命令、機器人的排程單位、`K/scripts/monitor.py` 的 `send_discord()`。
- 使用者層級的解密需要 systemd 256 以上。

## 其他只在 Linux 才成立的假設

寫給要把這套搬到別的 Linux 發行版的人。Mac 上各自缺什麼，見 `docs/06-machine-mac.md`。

- 腳本假設 GNU 版的工具：`timeout`、`stat -c`、`sed -i`、`du --max-depth`、`date --iso-8601`、`realpath -m`、`shuf`，以及 util-linux 的 `ionice`。
- 讀 `/proc`：`K/scripts/agent-runs.py` 的 `pid_start()` 與 `harness_pid()` 取程序的啟動時間；`K/scripts/inbox.py` 的 `process_generation()`、`hook_generation()`、`update_waiter()` 替等待程式判斷新舊；`K/scripts/worktree_simple.py` 的 `process_dirs()` 要求 1 號程序是 systemd，再用 `pgrep` 與 `/proc/<pid>/cwd` 找還在用的 worktree。
- `K/scripts/worktree-sweep.py` 的 `rename_noreplace()` 用 glibc 的 `renameat2`。
- `snapshot/repo/tools/lead-monitors/lib.sh` 的 `LM_PY` 寫死 x86_64 的 Python 路徑，其他架構要用環境變數 `LEAD_MON_PYTHON` 蓋掉。
- 安裝 Dolt 的命令寫死 `dolt-linux-amd64.tar.gz`。
