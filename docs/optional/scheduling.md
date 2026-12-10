# 選用組：排程與撈漏

目錄名 `scheduling`。啟用之後，主控不在場時也有定時檢查替它看漏掉的事，並把它叫醒；不啟用時核心照樣能開任務、確認契約、派工、審查與留紀錄，只是每一項檢查都要有人手動跑。

`K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。技能整個目錄隨核心安裝，這一組的程式檔本來就在；不啟用指的是不裝 systemd 的排程單位與 crontab、不寫這一組的設定、不掛這一組的 hook。

## 多了什麼能力

啟用後由 systemd 的使用者層級排程定時做下面幾件事。右欄是不啟用時的替代做法。

| 能力 | 排程 | 不啟用時 |
|---|---|---|
| 定時檢查：狀態不明的任務、條件已成立的閘門、可派的空位，結果寫進每個主控的收件匣 | 每小時的 14 分與 44 分 | 手動跑 `bash .agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh` |
| 每日清單 | 每天 09:00 與 16:00 | 同一支加 `--digest`，寫法見 `rules/lead-guide/1-role-and-handover.md` 的「2. 上任、接手或對話被壓縮之後」 |
| 叫醒閒置的主控去讀收件匣：Claude Code 用單次叫醒鏈或試行中的等待程式，Codex 用 `codex queue` | 跟著定時檢查 | 沒有替代。主控只在使用者送出訊息時處理事情 |
| 監看框架：把 `./.background-task/monitors/` 的登記檔產生成排程，告警、訂閱 | 每個監控自己定 | 沒有替代 |
| 每天清理工作樹，沒合併的先推到備份分支 | 每天 05:00 | 程式可以手動跑；設定與金鑰見 `docs/19-worktree-cleanup.md` |
| 每天封存代理的執行紀錄 | 每天 04:30 | 不封存，紀錄一直留在登記簿 |
| 每天把 `./.beads/issues.jsonl` 提交進 git，不推送 | 每天 09:00 | 手動提交，`INDEX.tsv` 的 G06 列寫的就是這個做法 |
| 主控是 Codex 時，crontab 的備援；用暫時的 systemd 排程把監控工作送進 Codex 的對話 | 見規則檔 | 沒有替代 |

各排程的單位名稱與時間在 `docs/05-machine-linux.md` 的「排程」。能力的細項在 `docs/02-capabilities.md` 的「排程與撈漏」與「自動提醒細項」。

## 要另外準備什麼

不用外部服務與帳號，要的是 Linux 的 systemd 與幾個指令。

- systemd 的使用者層級，來源機器是 257，見 `docs/03-components.md`。Mac 沒有對應的做法，見 `docs/06-machine-mac.md`。
- `uv`、`herdr`、`bd`、`codex` 四個指令都找得到。安裝程式在 `K/scripts/schedule-install.py` 的 `main()` 檢查這四個；只用 Claude Code 的機器也要裝 Codex，否則安裝會停。
- GNU 的 `timeout`，見 `docs/12-verify-checklist.md` 的「1. 工具」。
- 安裝要在 Herdr 的窗格裡、已經登入的 shell 執行，因為安裝程式把當下的 `PATH` 與 `HERDR_SOCKET_PATH` 寫進單位檔，見 `docs/04b-install-order-accounts-sessions.md` 的 A3 之後那一段。
- 要用清理工作樹的推送備份時：每個 repo 一把部署金鑰與一個主機驗證檔，以及取 GitHub App 權杖的方式。通用版沒有收取權杖的工具，見 `docs/14-known-issues.md` 的「取 GitHub App 權杖的工具沒有收」。

要使用者提供的：

1. 要不要啟用 linger。沒有啟用時登出後排程會停，代理不自己啟用。
2. 用清理工作樹的推送備份時，金鑰與主機驗證檔的位置。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 這一組會在使用者的帳號裝常駐的排程。問的時候一起說兩件事：一個 Linux 帳號只能替一個專案裝這組排程，見 `docs/04-install-order.md` 的「一個帳號只能替一個專案裝排程」；只有 Linux 能用。
2. **這個帳號是不是已經替別的專案裝過排程？** 單位名稱是固定的，安裝程式遇到不是自己裝的同名單位會停。裝過的話只能換帳號，或只讓其中一個專案有排程。
3. **要不要啟用 linger？** 決定權在使用者，見 `docs/04-install-order.md` 的 M7。
4. **主控用哪一種 harness？** Claude Code 的主控用單次叫醒鏈；Codex 的主控要在範圍設定寫 `FALLBACK_LEAD_HARNESS="codex"`，並決定要不要裝 crontab 的備援。備援要使用者另外同意，見 `docs/04b-install-order-accounts-sessions.md` 的 A4 與 L7。
5. **要不要試等待程式？** 來源專案還在試行，快照的設定沒有它的 hook。建議先只裝單次叫醒鏈，理由在 `docs/14-known-issues.md` 的「叫醒的做法在換」。
6. **要裝哪幾個每天的排程？** 執行紀錄封存（A8）、匯出檔提交（A7）、清理工作樹、磁碟用量快照各自獨立，可以只裝一部分。清理工作樹要先決定第 7 題。
7. **清理工作樹要不要推備份？** 每日清單一定會呼叫清理工作樹的檢查；不放設定檔時每日清單會多一行「⚠ 工作樹檢查失敗」。請使用者選：不用就接受那一行警告；要用就照 `docs/11b-adjustments-optional.md` 的「清理 worktree」自己寫設定，並準備金鑰。
8. **長期監控的單位名稱前綴要不要換？** 預設 `acme-mon-`，沿用最省事，見 `docs/11-adjustments.md` 的「1. 新專案要先決定的值」。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J02 | 記憶裡的做法，8 條 | `rules/optional/scheduling/habits.md` |
| A17 | 代理生命週期後半：單次叫醒、執行帳號、安裝與回復、備援 | `rules/optional/scheduling/agent-lifecycle-wake.md` |
| A18 | 用 systemd 把監控工作送進 Codex 的對話 | `rules/optional/scheduling/codex-queue-systemd-monitoring.md` |
| B09 | 定時檢查的本體與排程安裝 | `K/scripts/herdr-agents-status.sh`、`K/scripts/lead-tick.sh`、`K/scripts/install-lead-timer.sh`、`K/scripts/install-lead-cron.sh`、`K/scripts/schedule-install.py`、`K/templates/systemd/` 等 |
| B10 | 主控叫醒 | `K/scripts/claude-wake.py`、`K/scripts/inbox-wait.py`、`K/references/wake-and-cost.md` |
| B11 | 監看框架與告警 | `K/scripts/monitor.py`、`K/scripts/monitor_systemd.py`、`K/scripts/alert.sh`、`K/templates/monitors/` |
| B12 | 清理工作樹 | `K/scripts/worktree-sweep.py`、`K/scripts/worktree_simple.py` |
| G05 | 執行紀錄的每日封存 | `snapshot/repo/tools/agent-runs-retention/` |
| G06 | Beads 匯出檔每天提交 | `snapshot/repo/tools/beads-jsonl-commit/` |
| G09 | 監看框架的共用函式、決策卡回答後叫醒、磁碟快照、工作樹清理設定與登記範本。告警去重、只記統計的告警與監看框架的說明檔在來源專案那一層，通用版沒有收 | `snapshot/repo/tools/lead-monitors/` |
| G17 | 叫醒改成等待程式的設計與試行紀錄 | `snapshot/repo/docs/records/acme-arch-4nkcl.1/trial-start-20261207.md` 與同一件任務的一份設計 |
| G19 | 定時檢查的參數檔，來源專案正在用的值 | `snapshot/repo/.background-task/fallback.conf` |
| H01 | 來源機器上的排程單位，只用來對照 | `snapshot/home/.config/systemd/user/` |
| I06 | systemd | 另行安裝 |

`B10`、`B11` 的幾支檔被核心的程式 import，所以不啟用也要放著，理由寫在 `INDEX.tsv` 那兩列的 reason 欄。

### 規則

- `rules/optional/scheduling/habits.md`：記憶裡的做法 8 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/scheduling.md`，見 `rules/habits/README.md`。
- `rules/optional/scheduling/agent-lifecycle-wake.md`：啟用時接在 `./docs/agents/agent-lifecycle.md` 的核心那一份後面，接法見 `docs/10-project-setup.md` 的「守則文件放哪裡」。
- `rules/optional/scheduling/codex-queue-systemd-monitoring.md`：放成 `./docs/agents/codex-queue-systemd-monitoring.md`。
- 核心規則檔裡標了〔選用：排程與撈漏〕的條，不啟用時拿掉或改寫：
  - `rules/lead-guide/1-role-and-handover.md` 的「2. 上任、接手或對話被壓縮之後」：確認 timer 在跑、重建排程兩條。
  - `rules/lead-guide/2-self-checks.md` 的「3.1 有沒有事情停著沒推」一條，「3.3 有沒有答應了卻沒做到」兩條。
  - `rules/lead-guide/3-working-with-others.md` 的「檢查方式與維護」裡「自動檢查」那一條。
  - `rules/model-collaboration/2-briefs-review-evidence.md` 的「3.3 審查與終審」第一條底下的第 3 點。
- 規則檔裡提到定時檢查與每日清單的句子，沒有啟用時不成立，見 `docs/10-project-setup.md` 的「規則裡要換掉的內容」。

### 設定檔與鍵

| 檔 | 做什麼 | 依據 |
|---|---|---|
| `./.background-task/fallback.conf` | 定時檢查的參數。用技能範本 `K/templates/fallback.conf` 當底，不要照抄 G19 那一份，理由在「已知的限制」 | `K/SKILL.md` 的「裝到新專案」 |
| `./.background-task/global/` 的兩份登記檔 | 定時檢查與每日清單的登記，範本是 `K/templates/herdr-fallback-check.md`、`K/templates/herdr-daily-digest.md`，換掉 `{PROJECT_ROOT}`、`{SKILL_DIR}`、`{START}` | `docs/04-install-order.md` 的 P3 |
| `./.background-task/monitors/` | 長期監控的登記檔放這裡；沒有這個目錄時 `monitor.py` 直接停 | `docs/04-install-order.md` 的 P5 |
| `./.background-task/sessions/<session 編號>/scope.conf` | 主控是 Codex 時寫 `FALLBACK_LEAD_HARNESS="codex"`；試等待程式時寫 `FALLBACK_WAKE_MIN_GAP_MIN`、`FALLBACK_KEEPWARM_MIN` | `docs/04b-install-order-accounts-sessions.md` 的 L7；`docs/07-harness-claude-code.md` 的「等待程式」 |
| `./tools/lead-monitors/worktree-sweep.json` | 清理工作樹的設定，每日清單也讀它 | `docs/11b-adjustments-optional.md` 的「清理 worktree」 |

### 排程

- 定時檢查與每日清單：`install-lead-timer.sh`，先預覽，同意後加 `--apply --reviewed`；回復加 `--rollback --apply --reviewed`。步驟在 `rules/optional/scheduling/agent-lifecycle-wake.md` 的「合併後安裝與回復」。
- Codex 主控的 crontab 備援：`install-lead-cron.sh`，用法同上。
- 兩支核心監控：範本 `K/templates/monitors/monitor-reconcile.md` 與 `K/templates/monitors/alert-escalate.md`，放進 `./.background-task/monitors/` 後跑 `monitor.py apply`。告警轉 Discord 那一支另外要選用組「Discord 通知」，見 `docs/optional/discord.md`。
- 執行紀錄封存與匯出檔提交：照 `snapshot/repo/tools/agent-runs-retention/README.md`、`snapshot/repo/tools/beads-jsonl-commit/README.md` 手動複製單位檔。
- 單位不要從 H01 複製，要在新機器重新產生，見 `docs/11-adjustments.md` 的「4. 不要複製、要重新產生的」。

### hook

- 已提交的設定不用加 hook。核心的 `inbox.py claude-hook` 已經在 Claude Code 的設定裡，見 `docs/07-harness-claude-code.md` 的「17 條 hook」。
- 單次叫醒鏈用 Claude Code 內建的排程工具 `CronCreate`，見 `docs/21-harness-contract.md` 的「寫死的工具名稱」。
- 要試等待程式時，自己在 `./.claude/settings.json` 的 `SessionStart` 與 `Stop` 各加一組帶 `asyncRewake` 的 hook，原文在 `docs/07-harness-claude-code.md` 的「等待程式」。
- Codex 與其他 harness 怎麼被叫醒：`docs/08-harness-codex.md` 的「當主控時怎麼被叫醒」、`docs/21-harness-contract.md` 的「主控怎麼被叫醒」。

## 啟用後怎麼確認

照下面這些檢查列，不在這裡重寫：

- `docs/12-verify-checklist.md` 的「4. 排程」整節，以及表下「排程第一次裝好之後」那一段：要等到下一個 14 分或 44 分，確認心跳檔更新、收件匣出現項目、主控真的被叫醒。
- 同一份「3. 任務系統與登記簿」的「手動跑一次定時檢查」、「6. Codex 的 hook」的「當主控時收得到排程的訊息」。
- 有試等待程式時，同一份的「7. 等待程式」。
- `docs/12b-verify-claude-code-hooks.md` 的「排程的登記」那一列。
- 同一份 12 的「10. 走一輪」第 3、6 步：主控被叫醒、下一輪定時檢查掃到測試任務。

那兩份沒有寫成檢查列的，補在這裡。依據是 2026-12-10 把 `snapshot/repo/` 複製到暫存目錄後，在 Linux 上從 Claude Code 的 Bash 跑一次；只跑過這一次：

| 檢查 | 命令 | 結果 |
|---|---|---|
| 決策卡回答後叫醒 | `uv run --python 3.14 --no-project python tools/lead-monitors/test_human_answers.py` | `Ran 8 tests`、`OK`，結束碼 0 |
| 磁碟用量快照 | `bash tools/lead-monitors/test_disk_usage_snapshot.sh` | 印 `PASS`。程式裡有兩次 `sleep 61`，要等兩分鐘以上 |

`docs/12-verify-checklist.md` 的「沒有現成檢查方法的」說監看框架只收了兩支個別的測試；上表就是那兩支。

## 已知的限制

- **一個帳號只能替一個專案裝。** 單位名稱固定、內容寫著專案路徑；從程式讀出來的，沒有實測。見 `docs/14-known-issues.md` 的「一個帳號只能替一個專案裝排程」。
- **單位檔的 `PATH` 是安裝當下的複本。** 工具升級、舊目錄清掉後排程會找不到執行檔，要重新安裝。見 `docs/05-machine-linux.md` 的「排程的三個陷阱」。
- **裝好不等於有在送。** 安裝程式與自測用的是假的 `systemctl` 與假的 Herdr。
- **叫醒的做法在換。** 等待程式的 hook 沒有提交，兩個設定鍵沒有寫進守則，只寫在 `fallback.conf` 不會啟用。見 `docs/14-known-issues.md` 的「叫醒的做法在換」。
- **G19 的參數檔是來源專案正在用的值。** 新專案從技能範本 `K/templates/fallback.conf` 開始，兩者的差別見 `docs/10-project-setup.md` 的「登記簿」。來源多的一個工單檢查開關已經從通用版的這個檔拿掉，記在 `NOT-VERBATIM.tsv`。
- **告警去重與只記統計的告警不在通用版。** 這兩支程式與它們的測試在來源專案那一層；快照裡沒有別的程式呼叫它們。新專案要告警去重，自己寫。
- **決策卡回答後叫醒的試點已停。** 登記範本的到期日已過，見 `docs/14-known-issues.md` 的「程式在、排程沒有裝的」。
- **清理工作樹綁來源專案。** 設定檔的值、取權杖的組織、推送判斷都是來源的，見 `docs/11b-adjustments-optional.md` 的「清理 worktree」與 `docs/19-worktree-cleanup.md`。
- **用中文字判斷。** 定時檢查看任務留言裡的「觸發」，翻譯掉不會報錯，見 `docs/14-known-issues.md` 的「幾處程式用中文字判斷」。
- **有幾處文件互相矛盾**，例如保險叫醒的間隔、Codex 備援只排 09:00，見 `docs/14b-known-issues-docs-unverified.md` 的「原始文件互相矛盾的地方」。
- **和別組的關係。** 這一組不需要別的組。選用組「行事曆同步」要靠這一組的監看框架排程；「Discord 通知」的告警轉送要這一組；多個帳號共用時每個帳號各裝自己的定時檢查。
- **寫死的值。** 改法在 `docs/11b-adjustments-optional.md` 的「長期監控與 Discord」「清理 worktree」「監看框架」，以及 `docs/11-adjustments.md` 的「1. 新專案要先決定的值」「4. 不要複製、要重新產生的」「小工具」。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩上表的路徑。
