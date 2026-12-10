# 寫死的值怎麼調之二：選用組的程式

這一份接 `docs/11-adjustments.md` 第 3 節，寫屬於選用組的程式裡要改或連動好幾個檔的地方。沒有啟用的組，檔案照樣放著，可以等啟用時再改。做法、要先決定的值與換字的方式都在 `docs/11-adjustments.md`。

位置都是對 `snapshot/` 裡的檔說的，用函式名、設定鍵或節名指。`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 通知模式

〔選用：Discord 通知〕

- `K/templates/dnd.toml`：正式主機、受保護的路徑、唯讀包裝命令、可以放行的 PR 與兩組精確的例外，通用版已經改成佔位字或空的，格式寫在註解裡。`prod_hosts` 的 `prod-a`、`prod-b` 與 `protected_paths` 的 `secret-store` 是佔位的例子。還留著來源環境的值的是憑證檔的位置、`[policy]` 的 `local_host`、`local_accounts`、`worktree_roots`，以及 `[routing]` 的 `direct_push`。Discord 的三個 ID 是空的，要填。整份照新環境重寫，鍵名保留。可以自動放行的命令類別寫在 `K/templates/dnd.toml` 的 `[allowlist]` 的 `enabled`，以及 `[exceptions]` 底下註解標 X2 的 `ssh` 與標 X1 的 `[[exceptions.staging]]`。X1 是把檔分送到遠端的暫存目錄，X2 是遠端帳號的完整命令例外，格式寫在範本的註解與 `K/references/dnd.md`；A1～A6（含 A1b）與 W 的意思見 `docs/15-glossary.md`。
- `K/scripts/dnd.py` 的 `ask()`、`issue_request()`、`turn_on()`：Codex 的直接推送只准帳號 `execuser`。換成新機器的執行帳號。
- `K/scripts/dnd.py` 的 `display_time()`：顯示時間固定用臺灣時區。
- `K/scripts/dnd_policy.py` 的 `ssh_parts()`、`hard_hits()`、`classify()`：ssh 沒寫帳號時預設成來源專案的唯讀帳號；把來源專案的雲端唯讀命令當成唯讀。
- 連動：`K/scripts/tests/selftest-all.py` 的 `MUTANTS` 拿上面兩處的原文當「故意改壞」的樣本，要一起改，否則帶 `--mutants` 的自測會失敗。
- 沒有 Discord、不用勿擾模式時，不需要 `dnd.toml`：只有 `K/scripts/dnd.py` 的 `config()` 讀它。回覆結束時的 hook 呼叫 `stop_reports`，出處是 `K/scripts/agent-runs.py` 的 `hook()`；它先問 `K/scripts/dnd.py` 的 `enabled()`，讀不到狀態就當成沒開。這是讀程式得到的，沒有在缺設定檔的專案跑過。

## 顧問聯絡的守門

〔選用：多個主控〕

`snapshot/repo/.claude/hooks/advisor-contact-guard.py` 檔頭的 `ADVISORS`、`SITUATIONS`、`RULE_PREFIX` 寫死兩個角色名稱 `consultant`、`advisor-b`、四種聯絡情境，以及要到專案的 `./docs/agents/lead-guide.md` 找的規則開頭。用 `SendMessage` 傳給這兩個角色時，第一行沒寫「聯絡情境：」加情境就擋下。角色名稱不同時這支永遠不動作；要用就換成自己的，並和 `rules/optional/multi-lead/lead-guide-6.md` 的角色表一致。

`RULE_PREFIX` 在通用版是「- 顧問只在三種情境主動找」，和 `rules/optional/multi-lead/lead-guide-6.md` 那一條的開頭一致；自測 `test_advisor_contact_guard.py` 開頭找的也是同一串。這兩處和來源不同，記在 `NOT-VERBATIM.tsv`。規則那一條的開頭要是改了，這兩處要一起改：自測找不到那一行會失敗，而 `snapshot/repo/tools/git-hooks/guard-tests.tsv` 把守門程式對到這支自測，改到守門程式的提交會被 `pre-commit` 擋下。掛這支的 hook 已經從通用版的 `snapshot/repo/.claude/settings.json` 拿掉，啟用這一組時用 `addbacks/multi-lead/claude-settings.patch` 加回。

## 長期監控與 Discord

〔選用：排程與撈漏〕

- `K/scripts/monitor.py` 檔頭的說明與 `send_discord()`：說明文字寫著來源的機器人與頻道名稱；憑證名稱 `discord-bot-token` 要和通知模式的排程單位一致。頻道由 `discord_target()` 從 `dnd.toml` 的 `[discord]` 讀〔選用：Discord 通知〕。
- `K/scripts/monitor_systemd.py` 檔頭的 `PREFIX`：排程單位名稱的前綴 `acme-mon-`。沿用最省事。
- `K/scripts/monitor_systemd.py` 的 `install()`：單位名稱是 `worktree-sweep` 時，把來源機器上兩個部署金鑰的路徑寫進單位檔，見下面「清理 worktree」。
- `K/templates/monitors/alert-escalate.md` 檔頭的 `owner_task` 與 `expires`，`monitor-reconcile.md` 同樣兩個鍵：負責的任務編號與到期日是來源專案的。佔位字 `@PYTHON@`、`@SKILL@`、`@PROJECT_ROOT@` 也要換。

## 行事曆同步

〔選用：行事曆同步〕

`K/scripts/beads-calendar-sync.py` 把有日期的未結案任務單向同步到三個 Google 行事曆，選用。

- `K/scripts/beads-calendar-sync.py` 檔頭的 `DEFAULT_CONF`、`NOTE` 與 `desired()`：設定檔固定在專案的 `tools/lead-monitors/beads-calendar-sync.json`，快照裡是 `snapshot/repo/tools/lead-monitors/beads-calendar-sync.json`；事件說明的文字帶來源的主機名；時區沿用 `task-order.py` 的 UTC+8。
- 設定檔的三個行事曆編號、專案路徑、狀態目錄與 `gws` 的路徑都是來源機器的，`gws` 的路徑帶 Node 的版本號。三個行事曆編號在通用版是佔位字，見 `docs/11-adjustments.md` 第 2 節。
- 要先有 `gws` 與含行事曆範圍的 Google 登入，見 `docs/18-machine-records.md`。快照裡沒有它的監看登記範本。

## 清理 worktree

〔選用：排程與撈漏〕

- `K/scripts/worktree-sweep.py` 的常數 `CONFIG` 把設定檔固定在專案的 `tools/lead-monitors/worktree-sweep.json`，那份的值全是來源專案的路徑與 repo；快照裡是 `snapshot/repo/tools/lead-monitors/worktree-sweep.json`。
- `K/scripts/worktree-sweep.py` 的 `app_token()` 與 `fetch_upstream()` 只對來源專案的 GitHub 組織取 GitHub App 權杖，取權杖的工具沒有收進通用版。
- `K/scripts/worktree-sweep.py` 的 `apply()` 拿來源專案的絕對路徑決定要不要推備份分支。沒合併的工作樹怎麼備份、缺金鑰會怎樣，見 `docs/19-worktree-cleanup.md`。
- `K/scripts/worktree-sweep.py` 的 `ALLOWED` 列出可以直接清掉的目錄名，其中 `.codeindex` 是來源專案一個可以重建的索引目錄的代稱：換成自己可以重建的目錄或拿掉。`K/scripts/tests/worktree_multi_repo_selftest.py` 用同一個名稱，要一起改。

連動：`K/scripts/herdr-agents-status.sh` 出每日清單時，也就是帶 `--digest` 時，一定會呼叫 `worktree-sweep.py --digest`，在設定 `SWEEP` 的那一段。設定檔不存在或讀不了時，每日清單會多一行「⚠ 工作樹檢查失敗」，其餘內容照出。同一段另有兩個呼叫，只在目標專案放了來源專案那一層的程式時才執行：`./tools/merge-deploy/queue_health.py` 與 `./tools/ticket-flow/ticket_flow.py`，檔案存在才呼叫。只裝通用版時沒有這兩支，這兩段不會執行，不用處理。

請交辦的人選：不用就不放設定檔，接受那一行警告；要用就照下表自己寫。下表讀自程式，沒有在新專案試過。

| 鍵 | 用途 | 讀它的函式 |
|---|---|---|
| `repositories` | 要檢查工作樹的 repo，每個有 `name` 與 `path` | `discover()` |
| `discovery_root` | 另外去找工作樹的根目錄 | `discover()` |
| `issues_repo` | 讀任務狀態用的專案路徑 | `collect()` |
| `snapshot_dir`、`keep` | 快照放哪裡、留幾份 | `snapshots()`、`save_snapshot()` |
| `log_root` | 清理紀錄寫到哪個專案的 `./docs/records/worktree-sweep/` | `main()` |
| `du_timeout_seconds`、`status_timeout_seconds` | 量容量與查狀態的逾時秒數 | `collect()` |
| `review_alert_threshold` | 待看項目超過幾個就告警 | `main()` |
| `auth_by_repo` | 每個 repo 怎麼確認主線：`mainline` 寫本機分支，或用來源專案的 GitHub 組織取 token | `auth_for_repo()`、`collect()` |
| `push_by_repo` | 沒合併的工作樹推到哪裡備份、金鑰從哪個環境變數讀 | `main()` 傳給 `apply()` |

`--digest` 讀 `snapshot_dir` 裡最新的快照，快照由 `--snapshot` 或排程的 `--daily` 產生；還沒有快照時每日清單印什麼，沒有驗證。

## 監看框架

〔選用：排程與撈漏〕

- `snapshot/repo/tools/lead-monitors/lib.sh` 的 `LM_PY`：寫死一個 Linux 的 Python 路徑，可以用環境變數 `LEAD_MON_PYTHON` 蓋掉；同一支的 `LM_HOSTS` 預設是空的，要讀遠端主機的監看用 `LEAD_MON_HOSTS` 填主機清單。
- `disk-usage-snapshot.py` 的 `DIR`：預設目錄寫死來源專案的路徑，有環境變數可以蓋掉。`disk-usage-snapshot.py` 的檔頭說明與 `snapshot()` 另有主機名。

