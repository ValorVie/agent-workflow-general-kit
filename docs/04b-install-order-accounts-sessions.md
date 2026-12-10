# 安裝順序之二：帳號的排程與主控 session

這一頁接著 `docs/04-install-order.md`，做完它的第三層才做這一頁。步驟編號、`K/` 的意思與〔選用：<組名>〕的標法都和那一頁相同；核心與選用的分法見那一頁的「核心與選用」。

## 第二層之二：每個帳號做一次，需要專案已經放好

這些排程單位會寫進專案的路徑，所以排在專案層之後。

| 步驟 | 做什麼 | 命令在哪 | 回復 |
|---|---|---|---|
| A9 | 用 Codex 時：在 Codex 的介面裡逐條信任專案的 hook | `K/templates/background-task-README.md` 的「Codex 上線時的信任」 | 使用者自己操作：在目標專案開 Codex，輸入 `/hooks` 逐條看過再信任，這個入口寫在 `rules/project-rules/3-beads-generated.md`。範本那一節寫的專案名是來源的。hook 的命令改過就要重新信任 |
| A2 | 〔選用：Beads 伺服器〕用伺服器模式、而且伺服器由外部管理時：裝 Beads 伺服器的排程單位，只在擁有 Beads 資料的那個帳號做。它和 P7 誰先誰後沒有人驗證過，見 `docs/04-install-order.md` 的「P7 的細節」 | `snapshot/repo/tools/beads-server/README.md` 的「操作身分與前置條件」與「3. 預覽與準備狀態目錄、服務」 | 停用這個單位的步驟來源沒有寫 |
| A3 | 〔選用：排程與撈漏〕裝定時檢查與每日清單的排程 | 先預覽 `bash .agents/skills/herdr-bd-workflow/scripts/install-lead-timer.sh`，同意後加 `--apply --reviewed`。步驟在 `rules/optional/scheduling/agent-lifecycle-wake.md` 的「合併後安裝與回復」一節 | 同一支加 `--rollback --apply --reviewed` |
| A4 | 〔選用：排程與撈漏〕主控是 Codex 時：裝 crontab 的備援 | `install-lead-cron.sh`，用法同上 | 同上；整份 crontab 有別的新改動時會停 |
| A5 | 〔選用：Discord 通知〕勿擾模式：使用者輸入機器人的 token 並加密，再裝三個排程單位 | `K/references/dnd.md` 的「安裝前先預覽」與「已安裝舊範本時升級」；安裝是 `install-dnd.sh` | 先 `dnd.py off`，再用 `install-dnd.sh --rollback --apply --reviewed` |
| A6a | 〔選用：排程與撈漏〕核心監控之一：每天對帳，清掉過期與沒有登記的監控 | 範本 `K/templates/monitors/monitor-reconcile.md`，換掉佔位字後放進 `.background-task/monitors/`，再跑 `monitor.py apply`，同意後加 `--apply --reviewed` | `monitor.py retire <名稱>`，同意後加 `--apply --reviewed` |
| A6b | 〔選用：排程與撈漏、Discord 通知〕核心監控之二：告警 10 分鐘沒人處理就轉 Discord | 範本 `K/templates/monitors/alert-escalate.md`，做法同上 | 同上 |
| A7 | 〔選用：排程與撈漏〕每天把 Beads 的匯出檔提交進 git | `snapshot/repo/tools/beads-jsonl-commit/README.md` 的「審查合併後安裝」 | 同一份說明的「停用與回復」 |
| A8 | 〔選用：排程與撈漏〕每天封存代理的執行紀錄 | `snapshot/repo/tools/agent-runs-retention/README.md` 的「代理登記簿每日封存排程」裡安裝的那一段 | 同一份說明裡「要停用時」開頭的那一段 |
| A11 | 〔選用：行事曆同步〕把有日期的任務同步到 Google 行事曆 | 要先登入 `gws`、自己建好行事曆、改 `tools/lead-monitors/beads-calendar-sync.json`，再照 A6a 的做法登記成監控。設計與保護在 `design-calendar-sync-r1.md`，屬於 `INDEX.tsv` 的 B14 列 | 同一份設計稿「還原」一節的三步 |
| A12 | 〔選用：排程與撈漏〕來源專案還在試行：Claude Code 主控改用等待程式叫醒 | `.claude/settings.json` 加兩段 hook，session 的 `scope.conf` 加兩個鍵；`trial-start-20261207.md`，屬於 `INDEX.tsv` 的 G17 列 | 同一份紀錄的「回復」 |
| A13 | 〔選用：agy〕用 agy 時：放 agy 的專案設定並信任專案目錄 | `docs/09-harness-agy.md` | 同一份文件 |

A3 的前提：`uv`、`herdr`、`bd`、`codex` 都找得到；在 Herdr 的窗格裡、已經登入的 shell 執行，因為安裝程式會把當下的 `PATH` 與 `HERDR_SOCKET_PATH` 寫進單位檔。不在 Herdr 的窗格裡執行，socket 路徑會是空的。

沒有 Discord 時：跳過 A5 與 A6b，A6a 照裝。兩份監控範本各自獨立，A6a 不需要 Discord；它的結果寫成告警，要主控訂閱了才看得到，見 L4。

多個帳號共用一個專案時，每個帳號各裝自己的 A3；排程靠帳號的 uid 分辨該送給誰。

## 第四層：每個主控 session 做一次

使用者說「載入背景監控」時才做，出處是 `K/SKILL.md` 的「8. 登記簿與「載入背景監控」」。

| 步驟 | 做什麼 | 命令在哪 |
|---|---|---|
| L1 | 建這個 session 的範圍設定 `sessions/<session 編號>/scope.conf` | 範本 `K/templates/scope.conf` |
| L2 | 認領任務 | `K/SKILL.md` 的「5. 兜底檢查（每 30 分鐘）」裡認領的那一段；不啟用排程也要認領，開工檢查會讀任務上的 `lead_session` |
| L3 | 〔選用：排程與撈漏〕主控是 Claude Code 時：排下一次叫醒 | `inbox.py claude-plan --session <session 編號>`，照輸出建立排程。見 `docs/07-harness-claude-code.md` |
| L4 | 〔選用：排程與撈漏〕訂閱長期監控的告警並在背景等告警 | `K/SKILL.md` 的「長期監控與即時告警」第 3 步「訂閱」與下一步 |
| L5 | 把背景監看掛回來；全新的 session 可以接手舊 session | `background-task.py list`、`sessions`、`adopt --from <舊編號>`，出處是 `K/SKILL.md` 的「8. 登記簿與「載入背景監控」」 |
| L6 | 〔選用：Discord 通知〕切換通知模式 | `K/references/dnd.md` 的「切換、查看、回一般」 |
| L7 | 〔選用：排程與撈漏〕主控是 Codex 時：在範圍設定寫 `FALLBACK_LEAD_HARNESS="codex"` | `rules/agent-lifecycle/1-registry-and-inbox.md`；讀這個鍵的是 `K/scripts/inbox.py` 定時送提醒的那一段與 `K/scripts/claude-wake.py` |

沒有範圍設定的 session 不會收到任何提醒。主控是 Claude Code 時，叫醒的排程只活在那個 session 裡；換了 session 要從 L1 重做。

## 裝完之後

照 `docs/12-verify-checklist.md` 逐項檢查。安裝命令沒有報錯不代表裝好了。

這一頁只排工作流本身。來源機器上另外有的東西，例如對外服務的憑證、網頁伺服器，記在 `docs/18-machine-records.md`；不在上面的步驟裡，要不要有對應的東西由交辦的人決定。
