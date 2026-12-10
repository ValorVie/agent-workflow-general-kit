# 裝完的檢查清單

安裝命令沒有報錯不代表裝好了。這套流程的 hook 大多寫成「自己壞掉就放行、不出聲」，所以每一項都要用下面的方法確認真的有在運作。通用版的 Claude Code 專案設定檔有 17 條 hook，例外的 2 條沒有 `|| :`：`bd prime --hook-json` 與執行 `pane-commit-hook.py` 的那一條，見 `docs/07-harness-claude-code.md`。來源用的三種以外的 harness，先做 `docs/21-harness-contract.md` 最後一節的五件。

命令裡的 `<技能>` 代表新專案裡的 `.agents/skills/herdr-bd-workflow`。出處欄的 `K/` 代表這個 repo 的 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。標了 `〔選用：<組名>〕` 的節與列，只在裝了那一組時檢查；組的清單在 `docs/04-install-order.md` 的「核心與選用」。

這一頁的檢查方法都取自來源專案的文件與腳本。來源專案沒有在全新的機器上照這份清單走過一次。

## 1. 工具

| 檢查 | 命令 | 預期 |
|---|---|---|
| 安裝排程的程式會檢查的四個命令都找得到 | `command -v uv herdr bd codex` | 四行路徑。這四個是安裝程式的檢查項目，和 `docs/01-overview.md` 說的四個核心元件不是同一件事 |
| Python 版本 | `uv run --python 3.14 --no-project python --version` | 3.14 開頭 |
| Herdr 認得每個 harness | `herdr integration status` | 用到的 harness 都顯示是現行版本 |
| GNU 的 `timeout` | `command -v timeout` | 有路徑。沒有的話三條 hook 會靜靜失效 |

## 2. 技能的自測

| 檢查 | 命令 | 預期 | 出處 |
|---|---|---|---|
| 全部自測 | `uv run --python 3.14 --no-project python <技能>/scripts/tests/selftest-all.py`，整套跑，不挑 `--suite` | 不看結束碼，看結尾的「通過 N 組」「已知不過 N 組」與它底下的名單，以及最後一行。參考結果見表下 | `K/SKILL.md` 的「裝到新專案」 |
| 自測加上故意改壞的檢查 | 同上，加 `--mutants` | 每一行「改壞」都是「抓到」。讀程式的結果：已知不過的組裡有 16 組帶改壞檢查，它們的改壞前副本會先不過，印 `FAIL 改壞前副本` 並算進不如預期，所以最後一行不會是「全部符合預期」。這一點沒有實跑過 | `K/SKILL.md` 的「自測與改壞檢查」 |

參考結果：通過 45、已知不過 19、不如預期 2，結束碼 1。不如預期的 2 組是 `delivery` 與 `waiter-hybrid`，都是子程序逾時，從 Claude Code 的 Bash 跑才會出現；同一時間在來源專案跑這兩組也一樣不過，所以不是拆成通用版造成的。已知不過的 19 組是 `selftest-all.py` 的 `KNOWN_FAILURES` 列的那些，名單隨快照原樣帶過來。新環境的結果和這個參考不同的組才要查。這是主控在來源機器、用只放了通用版快照的新 repo 跑的一次，來源提交 `90b16a6e`；別的機器、別的 harness 沒有量過。21 組裡有幾組測的是選用組的程式，它們不過不代表核心有問題；這 21 組還沒有人逐一分成核心與選用。

- 整套自測共 66 組。通用版比來源少兩組只屬於 ACME 層的測試，見 `NOT-VERBATIM.tsv` 裡 `selftest-all.py` 那一列。選用組的程式檔隨技能目錄一起放，所以只裝核心時也是整套跑。
- 自測跑兩次：複製完、還沒改任何值時跑一次當基準；換完寫死的值再跑一次，和基準比。順序在 `docs/11-adjustments.md` 的「做法」。
- 有 11 組自測要用到 discord.py 2.7.1，而且命令帶著 `--offline`，所以 uv 的快取裡要先有這個套件。出處是 `K/scripts/tests/selftest-all.py` 的 `SUITES`。新機器沒有快取時這幾組會因為拿不到套件而不過；這一點沒有實測。怎麼先放進快取，來源沒有寫；uv 一般的做法是先在連得上網路時，不加 `--offline` 執行一次同樣帶 `--with discord.py==2.7.1` 的命令。這是 uv 的行為，不是來源驗證過的步驟，要連到套件庫，做之前先告知交辦的人。
- 基準本身就有失敗時，把失敗的項目列給交辦的人，不要為了通過去改測試。先和上面的參考結果比。
- 基準那一次是在登記簿與 Beads 都還沒建立時跑的。自測目錄頂層有 66 個檔，連測試資料共 85 個。頂層的 66 個裡，45 個自己建暫存目錄；另外 21 個沒有用暫存目錄，其中一個是已知失敗的基準檔 `known-failure-baselines.json`，這次沒有逐個確認它們需不需要專案裡已經有登記簿或 Beads。基準有失敗時，先分清楚是缺登記簿、缺 `bd`，還是程式真的壞了。
- 換完值之後才出現的失敗，先看 `docs/11-adjustments.md` 的「測試要不要跟著改」與各節的「連動」說明。
- 自測用的是假的排程命令與假的 Herdr，通過只代表程式邏輯沒壞，不代表排程有在送。
- 開工檢查與自動關窗格的兩支自測 `lanes_start_selftest.py`、`pane_close_selftest.py` 已經在整套自測的清單裡，第 5 節的命令可以單獨再跑一次，第 5 節在 `docs/12b-verify-claude-code-hooks.md`。agy 轉接程式的兩支自測不在清單裡，在第 8 節。

## 3. 任務系統與登記簿

| 檢查 | 命令 | 預期 | 出處 |
|---|---|---|---|
| Beads 指向這個專案 | `bd --readonly where --json` | 路徑是新專案的 `.beads` | `snapshot/repo/tools/beads-server/README.md` 的「正式切換後驗收」 |
| Beads 沒有連到來源專案的遠端 | 讀新專案的 `.beads/config.yaml` 裡的 `sync.remote` | 是空的，或是交辦的人指定的遠端；不是來源專案的 repo | `docs/04-install-order.md` 的「P7 的細節」 |
| 任務編號的前綴 | 開一件測試任務，看它的編號 | 前綴和 `docs/11-adjustments.md` 的「任務編號的前綴」改進程式的一致 | 同上 |
| 任務編號的長度 | 看同一件測試任務的編號，數前綴後面有幾個字元 | 少於 4 個時，`ask-card-guard.py` 的 `CARD` 正規式裡的 `{4,}` 已經改成對應的數字 | `docs/11-adjustments.md` 的「任務編號的前綴」 |
| `bd setup` 沒有重複加 hook | `bd setup claude --check`、`bd setup codex --check`；另外比對跑 `bd setup` 前後的 `.claude/settings.json` 與 `.codex/hooks.json` | 每一項都顯示已安裝；Beads 的 hook 在兩個設定檔裡各只有一份 | `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」 |
| 規則檔的大小與內容 | 量 `AGENTS.md` 與 `CLAUDE.md` 的大小；用表下的命令在兩個檔裡搜尋來源專案的值 | 都在 24,000 bytes 以內。命中的只剩「使用者 日期」這類出處，也就是 `source-user-decision` 那一類；組規則檔時要換的佔位字都已換掉 | `docs/10-project-setup.md` 的「規則裡要換掉的內容」 |
| 匯出檔有在更新 | `bd config get export.auto`；改一件測試任務後等一分鐘，看 `.beads/issues.jsonl` 的修改時間 | 值是 `true`；檔案存在而且時間有更新。定時檢查與每天的提交都讀這個檔 | `docs/04-install-order.md` 的「P7 的細節」 |
| 〔選用：Beads 伺服器〕用伺服器模式時：連線設定 | `bd --readonly dolt show --json`；另外讀 `.beads/metadata.json` | 後端是 dolt；`dolt_mode` 是 `server`，通訊埠是自己選的那一個 | `snapshot/repo/tools/beads-server/README.md` 的「正式切換後驗收」 |
| 〔選用：Beads 伺服器〕用伺服器模式時：伺服器在跑 | `systemctl --user is-active <單位名稱>` 與 `is-enabled`；來源的單位名稱是 `acme-beads-server.service` | `active`、`enabled` | 同上 |
| git hook 指到 Beads 的 hook | `git config --get core.hooksPath` | 新專案裡的 `.beads/hooks` | `docs/04-install-order.md` 的「P7 的細節」 |
| 〔選用：多帳號共用〕多帳號時轉接腳本排在前面 | `type -a bd` | 第一個是 `tools/shims/bd` | `rules/optional/shared-accounts/issue-tracker-accounts.md` 的「本機群組共用權限」一節 |
| 登記簿讀得到 | `uv run --python 3.14 --no-project python <技能>/scripts/background-task.py list` | 只印出要怎麼掛監看，不會啟動任何程序 | `K/templates/background-task-README.md` |
| 〔選用：排程與撈漏〕手動跑一次定時檢查 | `bash <技能>/scripts/herdr-agents-status.sh` | 沒有問題時只回一行 | `K/SKILL.md` 的「5. 兜底檢查（每 30 分鐘）」 |

搜尋規則檔的命令，在新專案的根目錄執行，`<kit>` 換成這個 repo 的位置：

```bash
grep -nP -f <(grep -v '^#' <kit>/tools/hardcoded-patterns.tsv | cut -f2) AGENTS.md CLAUDE.md
```

## 4. 排程

〔選用：排程與撈漏〕

| 檢查 | 命令 | 預期 | 出處 |
|---|---|---|---|
| 定時檢查與每日清單的排程 | `systemctl --user status herdr-lead-fallback.timer herdr-lead-digest.timer` | 兩個都啟用，有下一次的時間 | `rules/optional/scheduling/agent-lifecycle-wake.md` 的「合併後安裝與回復」 |
| 排程真的有跑 | `uv run --python 3.14 --no-project python <技能>/scripts/inbox.py timer-ok` | 回報排程正常，結束碼 0；心跳過期或不存在時結束碼 1 | `K/scripts/inbox.py` 的 `main()` 裡 `timer-ok` 那一段 |
| 排程的執行紀錄 | `journalctl --user -u 'herdr-lead-tick@*'` | 沒有錯誤 | 同第一列 |
| 安裝程式重跑 | 再執行一次同一個安裝命令 | 回報已完成、狀態相符、不需要異動 | `K/scripts/schedule-install.py` 的 `main()` |
| 長期監控 | `uv run --python 3.14 --no-project python <技能>/scripts/monitor.py status` | 每個監控的到期日、上次的結果、排程在運行、訂閱與未讀數 | `K/SKILL.md` 的「長期監控與即時告警」 |
| 〔選用：Discord 通知〕通知模式 | `uv run --python 3.14 --no-project python <技能>/scripts/dnd.py status`；狀態不對時把 `status` 換成 `doctor` | 模式與到期時間正確，機器人的心跳正常 | `K/references/dnd.md` |
| 每天提交 Beads 匯出檔 | `systemctl --user list-timers --all acme-beads-jsonl-commit.timer`；自測 `bash tools/beads-jsonl-commit/self-test.sh` | 有下一次的時間 | `snapshot/repo/tools/beads-jsonl-commit/README.md` |
| 封存執行紀錄 | `systemctl --user list-timers agent-runs-retention.timer` | 有下一次的時間 | `snapshot/repo/tools/agent-runs-retention/README.md` |
| linger | `loginctl show-user "$USER" -p Linger` | `Linger=yes` | `rules/optional/scheduling/codex-queue-systemd-monitoring.md` 的「建立前檢查」 |

排程第一次裝好之後，要等到下一個 14 分或 44 分，確認這三件事都發生：心跳檔 `.background-task/inbox/.timer-heartbeat-<uid>` 更新、主控的收件匣出現項目、主控真的被叫醒並處理。

## 5. Claude Code 的 hook

在 `docs/12b-verify-claude-code-hooks.md`：基本的 hook、開工檢查、交件後自動關窗格三組。

## 6. Codex 的 hook

| 檢查 | 怎麼看 | 預期 | 出處 |
|---|---|---|---|
| hook 已經被信任 | 在 Codex 的介面裡看 hook 的清單 | 10 條都是已信任 | `K/templates/background-task-README.md` 的「Codex 上線時的信任」 |
| session 有被登記 | 開一個新的 session，看 `.background-task/runs/<session 編號>.jsonl` | 有一筆 `session_start` | 同上 |
| 〔選用：排程與撈漏〕當主控時收得到排程的訊息 | `codex queue --help` | 有 `--thread` 與 `--message` 兩個參數 | `rules/optional/scheduling/codex-queue-systemd-monitoring.md` |

## 7. 等待程式

〔選用：排程與撈漏〕

等待程式在來源還是試行，只有照 `docs/07-harness-claude-code.md` 的「叫醒」自己加了兩條 hook 才檢查這一節。兩支自測 `waiter_hybrid_selftest.py`、`waiter_review_selftest.py` 已經在第 2 節的全部自測裡。

| 檢查 | 怎麼看 | 預期 | 出處 |
|---|---|---|---|
| hook 在 | 讀 `.claude/settings.json` 的 `SessionStart` 與 `Stop` | 各有一組執行 `inbox-wait.py` 的 hook，帶 `"asyncRewake": true` | `trial-start-20261207.md` 的「試行開始（12/07 14:09）」 |
| 這個 session 有開 | 讀 `.background-task/sessions/<session 編號>/scope.conf` | 有 `FALLBACK_WAKE_MIN_GAP_MIN` 或 `FALLBACK_KEEPWARM_MIN`。只寫在 `fallback.conf` 不算 | `K/scripts/inbox.py` 的 `waiter_enabled()` |
| 等待程式活著 | 主控停下之後，看 `.background-task/inbox/<session 編號>/waiter.heartbeat` | 裡面的時間大約每 20 秒更新一次；同一個目錄沒有 `waiter.error` | `K/scripts/inbox-wait.py` 的 `wait()`、`main()` 的 `--poll-seconds`、`terminated()` |
| 有事時會叫醒 | 等下一輪定時檢查把項目寫進收件匣，再等滿 `FALLBACK_WAKE_MIN_GAP_MIN` 分鐘，期間不要對主控說話 | 主控自己開始一個回合，開頭是「[自動排程，不是使用者訊息]」 | `K/scripts/inbox-wait.py` 的 `wait()` 與 `send()` |
| 沒事時保溫 | 收件匣沒有到期項目，閒置滿 `FALLBACK_KEEPWARM_MIN` 分鐘 | 主控收到「[自動保溫，不是使用者訊息] 沒有待辦，請只回一個字，不執行任何工具。」 | `K/scripts/inbox-wait.py` 的 `send()` |
| 出錯時會報 | 看主控有沒有收到「⚠ inbox 等待程式失敗」 | 沒有。收到時讀同目錄的 `waiter.error` | `K/scripts/inbox-wait.py` 的 `terminated()` |

外部檢查在等待程式停擺時發 Discord，判斷在 `K/scripts/inbox.py` 的 `waiter_faults()`。在真機上怎麼故意讓它觸發，來源沒有寫。

## 8. agy 的 hook

〔選用：agy〕

agy 經轉接程式執行 Claude Code 的專案 hook。用 agy 時檢查這一節。

| 檢查 | 怎麼看 | 預期 | 出處 |
|---|---|---|---|
| 轉接程式的自測 | `uv run --python 3.14 --no-project python .agents/hooks/test_claude_hooks_adapter.py` | 最後一行「全部通過」，結束碼 0 | `snapshot/repo/.agents/hooks/test_claude_hooks_adapter.py` 檔頭的說明 |
| 帶入 Beads 的自測 | `bash .agents/hooks/test_beads_context.sh` | 最後一行「全部通過」，結束碼 0 | `snapshot/repo/.agents/hooks/test_beads_context.sh` 檔頭的說明 |
| 規則檔的後段 | `uv run --python 3.14 --no-project python tools/git-hooks/agy-rules-tail.py` | 結束碼 0。42 表示 `GEMINI.md` 和 `AGENTS.md` 的後段對不上，加 `--write` 重新產生 | `snapshot/repo/tools/git-hooks/agy-rules-tail.py` 檔頭的「用法」 |
| 轉接沒有出錯 | 開一個 agy session 說一句話，再看 `~/.cache/agy-claude-hooks/errors.log` | 不存在，或沒有新的內容 | `snapshot/repo/.agents/hooks/claude-hooks-adapter.py` 檔頭的說明與 `STATE_DIR` |
| agy 看得到什麼 | 開一個 agy session，請它一次列出看得到的技能、規則檔、MCP 工具與子代理（來源有一支讀回腳本，通用版沒有收） | 技能清單裡要有 `herdr-bd-workflow`，`AGENTS.md` 與 `GEMINI.md` 都要是全文載入 | `docs/09-harness-agy.md` |

## 9. 選用的功能

每個選用組一小節。決定要用那一組時才檢查；設定檔裡是來源的值，用之前先換掉。

### 排程與撈漏

第 4、7 節，以及第 3、5、6 節標了這一組的列；第 5 節在 `docs/12b-verify-claude-code-hooks.md`。

### Discord 通知

第 4 節標了這一組的列。

### 行事曆同步

要 `gws` 與 Google 行事曆的登入。

| 檢查 | 怎麼看 | 預期 | 出處 |
|---|---|---|---|
| 自測 | `uv run --python 3.14 --no-project python <技能>/scripts/beads-calendar-sync.py selftest` | 最後一行是幾項、全部通過，結束碼 0 | `K/scripts/beads-calendar-sync.py` 的 `selftest()` |
| 設定是新專案的 | 讀 `tools/lead-monitors/beads-calendar-sync.json` | 三個行事曆編號已從佔位字 `<CALENDAR_ID_USER>`、`<CALENDAR_ID_DUE>`、`<CALENDAR_ID_WAIT>` 換成新的；`issues_repo`、`state_dir` 與 `gws` 的路徑都是新專案的 | `K/scripts/beads-calendar-sync.py` 檔頭的 `DEFAULT_CONF` |
| 預覽 | `uv run --python 3.14 --no-project python <技能>/scripts/beads-calendar-sync.py sync`，不加 `--apply` | 計畫印在標準錯誤，標準輸出沒有東西，結束碼 0。2 表示 `gws` 要重新登入；3 表示讀 Beads 失敗或被防呆擋下 | `K/scripts/beads-calendar-sync.py` 檔頭的說明 |

行事曆的自測已經在第 2 節的全部自測裡。

### Beads 伺服器

第 3 節標了這一組的兩列。

### 多帳號共用

第 3 節標了這一組的列。

### agy

第 8 節。

### 多個主控、OpenViking 記憶、任務總覽、文件檢查器、其他代理工具

這份清單沒有收這幾組的檢查，列在最後一節。

## 10. 走一輪

上面都過了之後，用一件小任務把流程走一遍。這是最能發現漏裝的方法；來源專案沒有把它寫成自動的測試。

1. 開一件測試用的任務，寫契約，加上可以開工的標籤。
2. 把簡報寫成檔案，派給一個工作代理，掛背景監看。
3. 等代理交件，確認主控被叫醒。
4. 讓主控停手等人：在任務上掛等使用者的標籤與一個時間的閘門。
5. 開一張決策卡並回答，確認主控接著做。有開勿擾模式時，這一步在 Discord 上做：確認訊息底下有選項按鈕，按一個，主控收到答案。沒有按鈕多半是事件回報那一行的格式不符，見 `docs/11-adjustments.md` 的「使用者不用中文時」。
6. 等下一輪定時檢查，確認這件任務有被掃到。
7. 結案，確認紀錄寫進 `docs/records/<任務編號>/`。

## 沒有現成檢查方法的

- 〔選用：多帳號共用〕共用群組與 sudoers 的設定是否正確。
- 〔選用：排程與撈漏〕Codex 的 crontab 備援裝好後，心跳檔 `.cron-heartbeat-<uid>` 應該長什麼樣。
- 〔選用：agy〕agy 上的守門實際擋不擋得下。轉接程式有自測，但來源只留下回覆語言、來源專案自己的一條守門與代理登記在 agy 上的實測；派工守門與開工檢查在 agy 上沒有實測紀錄。
- 〔選用：排程與撈漏〕等待程式的外部檢查在真機上怎麼觸發。
- Mac 上的任何一項。
- 〔選用：排程與撈漏〕監看框架的自測入口。監看框架的說明檔與它寫的自測腳本在來源專案那一層，沒有收；收進來的只有兩支個別的測試。
- 多個主控、OpenViking 記憶、任務總覽、文件檢查器、其他代理工具這五組：第 9 節沒有它們的檢查，各自的確認方式寫在 `docs/optional/` 那一組入口的「啟用後怎麼確認」。
