# 能力清單

核心不靠排程、Discord 或 OpenViking 就能開任務、確認契約、派工、審查與留紀錄。每列編號對應 `INDEX.tsv`；位置欄列主要入口，完整範圍以索引的 paths 欄為準。

## 核心

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| A01 | 專案規則的通用段：語言與寫作、四條行為準則、工作流路由、Ponytail、先問該不該存在 | `rules/project-rules/1-general.md` |
| A03 | 專案規則的工作流段：技能指標、階段報告、紀錄進 git、任務契約與確認、事件回報格式、工作包授權與停止條件、腳本原則、壓縮對話時保留什麼 | `rules/project-rules/2-workflow.md` |
| A04 | 專案規則裡由 bd 產生的兩段 | `rules/project-rules/3-beads-generated.md` |
| A06 | 主控守則：角色、上任與接手、三項自我檢查、跟使用者與代理互動、被糾正時怎麼更新守則 | `rules/lead-guide/` |
| A08 | 任務系統的規定：七項契約、等人的標籤與閘門、查重、必填欄位、三個分類與順序 | `rules/issue-tracker.md` |
| A10 | 模型協作指南：角色、輕中重分級、簡報六項、審查與終審、被擋時換人 | `rules/model-collaboration/` |
| A11 | 角色對模型的設定與讀取工具 | `snapshot/repo/docs/agents/models.conf`、`snapshot/repo/docs/agents/read-model-role.sh` |
| A12 | 模型派工觀察的記法、Codex 共同注意事項 | `rules/model-observations-format.md` |
| A14 | 腳本規則 | `rules/script-rules.md` |
| A15 | triage 標籤對照 | `rules/triage-labels.md` |
| A16 | 代理生命週期前半：登記、登記簿、提醒範圍、收件匣 | `rules/agent-lifecycle/` |
| A19 | 審查範本：流程、審查尺度、報告格式、讀者試讀 | `rules/review-templates/` |
| A21 | 工程用語對照 | `rules/engineering-terms.md` |
| A23 | 任務順序與分線的兩份設計稿 | `snapshot/repo/docs/records/acme-arch-zjoxa/design-task-order-r1.md`、`snapshot/repo/docs/records/acme-arch-zjoxa.3/design-lanes-and-start-check-r1.md` |
| A24 | 提交證據前遮掉憑證的工具 | `snapshot/repo/tools/evidence/redact_creds.py` |
| A25 | 接回代理原 session 的驗證依據 | `snapshot/repo/docs/records/acme-arch-ww1od/lead-verify-r1.md`、`snapshot/repo/docs/records/acme-arch-ww1od/lead-verify-pkg2-r1.md` |
| A26 | 開工時帶入的 Beads 工作脈絡 | `rules/beads-prime.md` |
| A27 | 審查範本的兩支腳本：文件盲評、派 Codex 做唯讀讀回 | `snapshot/repo/docs/agents/review-templates/blind-docs.sh`、`snapshot/repo/docs/agents/review-templates/codex-readback-exec.sh` |
| B01 | 主控工作流技能：說明、參考文件、範本、核心的腳本與自測 | `snapshot/repo/.agents/skills/herdr-bd-workflow/` |
| C01 | Claude Code 的專案設定檔 | `snapshot/repo/.claude/settings.json` |
| C02 | 回覆語言檢查 | `snapshot/repo/.claude/hooks/zh-reply-guard.py` |
| C03 | 共用工作目錄的 git 守門、記憶索引守門 | `snapshot/repo/.claude/hooks/shared-git-guard.py`、`snapshot/repo/.claude/hooks/test_shared_git_guard.py`、`snapshot/repo/.claude/hooks/memory-index-guard.py` |
| C06 | Claude Code 的子代理定義 | `snapshot/repo/.claude/agents/` |
| C07 | 提高推理強度的兩個技能 | `snapshot/repo/.claude/skills/think-deeper/`、`snapshot/repo/.claude/skills/think-max/` |
| C09 | 技能的連結與 ai-dev 的停用清單 | `snapshot/repo/.claude/skills/` |
| D01 | Codex 的專案設定、hook、代理定義 | `snapshot/repo/.codex/config.toml`、`snapshot/repo/.codex/hooks.json`、`snapshot/repo/.codex/agents/` |
| D03 | 規則檔長度檢查 | `snapshot/repo/tools/git-hooks/codex-rules-limit.py`、`snapshot/repo/tools/git-hooks/tests/test_codex_rules_limit.py` |
| F01 | Beads 的 git hook 與專案設定 | `snapshot/repo/.beads/hooks/`、`snapshot/repo/.beads/config.yaml` |
| F02 | 守門程式改動時跑它的測試 | `snapshot/repo/tools/git-hooks/guard-tests.py`、`snapshot/repo/tools/git-hooks/guard-tests.tsv`、`snapshot/repo/tools/git-hooks/tests/test_guard_tests.py` |
| F05 | bd 產生的說明與忽略清單 | 由 bd 在目標專案產生 |
| G01 | 多代理分工的安全規則 | `snapshot/repo/.agents/skills/acme-agent-team/` |
| G02 | Beads 的技能 | `snapshot/repo/.agents/skills/beads/` |
| G16 | 第三方技能的來源清單與 ai-dev 的專案設定 | `snapshot/repo/skills-lock.json`、`snapshot/repo/.ai-dev-project.yaml` |
| G18 | 第三方與另外安裝的技能 | `snapshot/repo/.agents/skills/` |
| H04 | Herdr 的介面設定 | `snapshot/home/.config/herdr/config.toml` |
| H05 | 家目錄層技能的來源清單 | `snapshot/home/` |
| I01 | 執行環境 | 另行安裝；見元件清單 |
| I02 | 任務系統與終端 | 另行安裝；見元件清單 |
| I03 | Claude Code | 另行安裝；見元件清單 |
| I04 | Codex | 另行安裝；見元件清單 |
| I05 | ai-dev 與它分發的技能庫 | 另行安裝；見元件清單 |

## 排程與撈漏

〔選用：排程與撈漏〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| A17 | 代理生命週期後半：單次叫醒、執行帳號、安裝與回復、備援 | `rules/optional/scheduling/` |
| A18 | 用 systemd 把監控工作投遞到 Codex | `rules/optional/scheduling/` |
| B09 | 定時檢查的本體與排程安裝 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/lead-tick.sh`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/install-lead-timer.sh` |
| B10 | 主控叫醒 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/claude-wake.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/inbox-wait.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/references/wake-and-cost.md` |
| B11 | 監看框架與告警 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/monitor.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/monitor_systemd.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/alert.sh` |
| B12 | 清理工作樹 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/worktree-sweep.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/worktree_simple.py` |
| G05 | 代理執行紀錄的每日封存 | `snapshot/repo/tools/agent-runs-retention/` |
| G06 | Beads 匯出檔每天提交 | `snapshot/repo/tools/beads-jsonl-commit/` |
| G09 | 監看框架的共用函式、決策卡回答後叫醒、磁碟快照、工作樹清理設定與登記範本。告警去重、只記統計的告警與監看框架的說明檔在來源專案那一層，通用版沒有收 | `snapshot/repo/tools/lead-monitors/lib.sh`、`snapshot/repo/tools/lead-monitors/` |
| G17 | 叫醒改成等待程式的設計與試行紀錄 | `snapshot/repo/docs/records/acme-arch-4nkcl/design-wake-hybrid-20261207.md`、`snapshot/repo/docs/records/acme-arch-4nkcl.1/trial-start-20261207.md`。叫醒問題的根因分析與提案留在來源專案，通用版不收 |
| G19 | 定時檢查的參數檔 | `snapshot/repo/.background-task/fallback.conf` |
| H01 | 定時檢查、每日清單、封存、匯出檔提交、監看的排程單位 | `snapshot/home/.config/systemd/user/` |
| I06 | systemd | 另行安裝；見元件清單 |

## Discord 通知

〔選用：Discord 通知〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| B13 | 通知模式、勿擾、Discord 機器人 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/dnd.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/dnd_policy.py`、`snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/dnd_bot.py` |
| H02 | Discord 機器人與送回決策的單位 | `snapshot/home/.config/systemd/user/` |
| I07 | Discord 的機器人、伺服器與頻道 | 另行安裝；見元件清單 |

## 多個主控

〔選用：多個主控〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| A07 | 主控守則第 6 節：角色表、名稱表、找出其他主控、主控之間互動 | `rules/optional/multi-lead/` |
| C04 | 顧問聯絡守門 | `snapshot/repo/.claude/hooks/advisor-contact-guard.py`、`snapshot/repo/.claude/hooks/test_advisor_contact_guard.py` |
| G03 | 重啟前各主控存檔 | `snapshot/repo/.agents/skills/lead-restart-broadcast/` |

## 多帳號共用

〔選用：多帳號共用〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| A09 | 任務系統規定的最後兩節：本機群組共用權限、單一執行帳號 | `rules/optional/shared-accounts/` |
| F03 | 提交前把檔補成群組可讀 | `snapshot/repo/tools/git-hooks/staged-group-readable.sh`、`snapshot/repo/tools/git-hooks/tests/staged-group-readable-selftest.sh` |
| G08 | 別的帳號經 sudo 執行 bd | `snapshot/repo/tools/shims/` |

## Beads 伺服器

〔選用：Beads 伺服器〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| G07 | Beads 的伺服器模式 | `snapshot/repo/tools/beads-server/README.md`、`snapshot/repo/tools/beads-server/acme-beads-server.service` |
| H03 | Beads 伺服器的單位 | `snapshot/home/.config/systemd/user/` |
| I09 | Dolt | 另行安裝；見元件清單 |

## 行事曆同步

〔選用：行事曆同步〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| B14 | 有日期的任務同步到 Google 行事曆 | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/beads-calendar-sync.py`、`snapshot/repo/tools/lead-monitors/beads-calendar-sync.json`、`snapshot/repo/docs/records/acme-arch-zjoxa.2/design-calendar-sync-r1.md` |
| H08 | 行事曆同步的排程單位 | `snapshot/home/.config/systemd/user/` |
| I10 | gws | 另行安裝；見元件清單 |

## OpenViking 記憶

〔選用：OpenViking 記憶〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| B15 | 技能目錄同步到 OpenViking | `snapshot/repo/.agents/skills/herdr-bd-workflow/scripts/sync-openviking.py` |
| I08 | OpenViking | 另行安裝；見元件清單 |

## agy

〔選用：agy〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| E01 | agy 的轉接程式、hook 設定、代理定義、規則後段的產生與檢查 | `snapshot/repo/.agents/hooks/`、`snapshot/repo/.agents/hooks.json`、`snapshot/repo/.agents/agents/` |
| E02 | agy 讀的規則後段 | 由目標專案的規則產生 |
| I11 | agy | 另行安裝；見元件清單 |

## 任務總覽

〔選用：任務總覽〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| G15 | 啟動任務總覽 | `snapshot/repo/tools/ops-overview/charm.sh` |
| I12 | beads-lens | 另行安裝；見元件清單 |

## 文件檢查器

〔選用：文件檢查器〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| A02 | 專案規則裡的 ASD-STE100 本機檢查 | `rules/optional/doc-checker/` |

## 其他代理工具

〔選用：其他代理工具〕

| 編號 | 能力或元件 | 位置 |
|---|---|---|
| G04 | 委派給另一個代理工具，與它載入 Beads 脈絡的擴充 | `snapshot/repo/.agents/skills/prime-agent-delegate/`、`snapshot/repo/.prime/` |

選用是是否啟用，不等於刪除共用程式；核心若匯入選用程式，仍保留該程式。每組的前置條件與確認方式見對應選用組入口。

## 守門與自測

`C03` 的共用工作目錄守門阻擋特定破壞性 Git 操作；對無法確定的命令拆解會放行，不能當成完整的 Git 權限控制。記憶索引守門限制新增或修改的提示語長度，其他寫入途徑不在它的檢查範圍。

`F02` 的守門測試程式按對照表選擇測試；`D03` 檢查 Codex 的專案規則檔讀取長度。`B01` 的 `shell_segments.py` 拆解命令供守門使用，`selftest_env.py` 建立自測子程序所需的最小環境。`G04` 的 `.prime/` 含 Beads 的代理工具擴充與測試，啟用屬於選用組「其他代理工具」。`A26` 的 Beads 工作脈絡放在規則檔，來源原檔不放入快照。

決策卡支援執行卡與已授權先做再回報；回覆由其他 session 記錄時會通知卡片所屬主控，投遞失敗需自行讀回。使用者沒有說過而由代理加入契約的條件，送確認時要逐條列出。

## 核心細項

以下補充 `B01` 所涵蓋的能力。Claude Code 與 Codex 在來源的 hook 設定不同；「規則」代表靠代理遵守，不能當成程式自動擋下。

| 編號 | 能力 | 位置與限制 |
|---|---|---|
| B01 | 依線別、嚴重度、緊急度及日期算任務名次；可手動搬動並記理由 | `K/scripts/task-order.py`、`K/scripts/task-order.conf`、`K/scripts/beads_waiting.py` |
| B01 | 開工檢查，沒有開工紀錄的任務不能派工 | `K/scripts/start_guard.py`、`K/scripts/herdr-watch-guard.py`；Claude Code 由 hook 擋，Codex 靠規則 |
| B01 | 建立決策卡、查重、記錄回答 | `K/scripts/ask.py`、`K/references/decision-cards.md`；執行卡支援 `onsite`、`nod`；已授權先做再回報需記回復方式，中途失敗狀態需先讀回 |
| B01 | 回報要使用者決定的事時檢查決策卡 | `K/scripts/ask-card-guard.py`；Claude Code 有 hook，Codex 靠規則 |
| B01 | 派工作代理並監看停手、卡住、批准及錯誤 | `K/scripts/herdr-watch-agent.sh`、`K/scripts/background-task.py` |
| B01 | 完成交件並提交後關窗格、記 session，退件時接回；完成檔只有 pane 時配同名報告 | `K/scripts/background-task.py` 的 `cmd_pane_close_delivered()`、`cmd_pane_record_session()`；不同 harness 的 hook 有差異 |
| B01 | 登記 session 與子代理的開始、結束及任務關聯 | `K/scripts/agent-runs.py`；實際事件支援見各 harness 文件 |
| B01 | 派工前確認監看與已交件窗格 | `K/scripts/herdr-watch-guard.py`；Claude Code 有 hook，Codex 靠規則 |
| A03、A24 | 將簡報、交件、審查及決定與工作一起留存，提交前處理憑證 | `rules/project-rules/2-workflow.md`、`snapshot/repo/tools/evidence/redact_creds.py` |
| A19、A27 | 唯讀審查、文件盲評與陌生讀者試讀 | `rules/review-templates/`、`snapshot/repo/docs/agents/review-templates/blind-docs.sh` |

## 自動提醒細項

〔選用：排程與撈漏〕

| 編號 | 能力 | 位置與限制 |
|---|---|---|
| B09、B10 | 定期檢查未接手工作、任務狀態與可派空位，並在固定時間產生清單 | `K/scripts/herdr-agents-status.sh`、`K/scripts/lead-tick.sh`；不啟用排程就不自動跑 |
| B10 | 叫醒主控讀收件匣 | `K/scripts/claude-wake.py`、`K/scripts/inbox.py`；等待程式 `K/scripts/inbox-wait.py` 在試行 |
| B11、G09 | 執行監看、告警及訂閱 | `K/scripts/monitor.py`、`snapshot/repo/tools/lead-monitors/`；依選用設定啟用 |
| B12、G05 | 整理工作樹與封存代理執行紀錄 | `K/scripts/worktree-sweep.py`、`snapshot/repo/tools/agent-runs-retention/`；先依目標環境檢查設定與授權 |

## 通知細項

〔選用：Discord 通知〕

| 編號 | 能力 | 位置與限制 |
|---|---|---|
| B13 | 一般、通知與勿擾模式，將決策送到 Discord | `K/scripts/dnd.py`、`K/scripts/dnd_policy.py`、`K/scripts/dnd_bot.py`；需要另備機器人與頻道 |

## 工作流接點

任務的 `meeting` 標籤見 `rules/triage-labels.md` 的「要在會議上談的標籤」；決策卡的執行卡判斷在 `K/scripts/ask.py` 的 `main()`。接回參數在 `K/scripts/background-task.py` 的 `write_panes()`；選用排程的環境設定在 `K/scripts/monitor_systemd.py` 的 `install()`。

## agy 的角色

〔選用：agy〕

agy 在來源的角色與記憶範圍見 `rules/model-collaboration/1-roles-tiers-models.md` 的「agy 的角色、聯絡與記憶」；以實際目標環境的規則和驗證為準。
