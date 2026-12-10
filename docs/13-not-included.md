# 沒有收的東西

來源專案裡和工作流有關、但這個 repo 沒有收的東西都列在這裡，每一項寫理由。來源專案的每個工作流元件，不是在 `snapshot/` 或 `rules/` 裡，就是在這一頁。

項目的去處與理由以 `INDEX.tsv` 為準；改過的快照列在 `NOT-VERBATIM.tsv`。

## 相依：另外安裝，不收原檔

這些是別人維護或由工具產生的東西，重新安裝就有。裝法在 `docs/03-components.md`。

| 項目 | 數量 | 怎麼取得 |
|---|---:|---|
| 第三方技能 | 48 個 | 來源與版本列在 `snapshot/repo/skills-lock.json`，用 npx 的技能安裝工具重裝。其中 `handoff`、`writing-for-agents`、`to-spec`、`to-tickets`、`triage`、`wayfinder`、`setup-matt-pocock-skills`、`safe-run` 這 8 個，來源專案的流程文件有提到 |
| `openspec-*` 技能 | 11 個 | 由 openspec 的命令列工具產生；只在使用者指定時才用 |
| `.claude/skills/` 底下的連結 | 68 個 | 自己建，做法在 `docs/07-harness-claude-code.md` 的「讓 Claude Code 看得到技能」。快照取檔時略過了所有連結。同一個目錄裡的實體檔 `think-deeper/`、`think-max/` 有收 |
| Herdr 替各 harness 裝的回報腳本 `herdr-agent-state.sh` | 來源機器裝了 6 種，工作流用到其中 3 種 | 執行 `herdr integration install <harness>` 產生，由 Herdr 管理 |
| agy 的設定目錄 `~/.gemini/config/` | — | 照 `docs/09-harness-agy.md` 的步驟安裝 |
| OpenViking 的用戶端目錄 `~/.openviking/` | — | 照 OpenViking 原廠的方式安裝 |
| ai-dev 的設定目錄 `~/.config/ai-dev/` | — | 安裝 ai-dev 後產生 |
| 任務總覽介面 beads-lens | — | 另一個獨立的 repo |
| 技能庫 ai-dev-skills、custom-skills | — | 另外兩個獨立的 repo，由 ai-dev 分發 |
| `GEMINI.md` | 1 個 | 由 `snapshot/repo/tools/git-hooks/agy-rules-tail.py` 從 `AGENTS.md` 產生，內容是規則檔超過 24,000 bytes 的後段。新專案組好自己的規則檔後重新產生，做法在 `docs/10-project-setup.md` 的「規則檔怎麼組」 |

## 只記錄，不收原檔

這些檔有金鑰，或內容全是來源環境的值。檔名、鍵名、用途與另一台機器要怎麼辦，寫在 `docs/18-machine-records.md`；值要調的地方寫在 `docs/11-adjustments.md`。

| 項目 | 理由 |
|---|---|
| 兩個 harness 家目錄的設定：`~/.claude/settings.json`、`~/.claude.json`、`~/.codex/config.toml` 等 | 有金鑰、登入狀態，以及個人的權限、模型與信任目錄 |
| `~/.claude/plugins/installed_plugins.json` | 內容是本機的安裝路徑；通用版只在 `docs/07-harness-claude-code.md` 列 OpenViking 那一項，來源機器裝的其餘外掛不抄 |
| `.background-task/dnd.toml` | 來源專案沒有把它放進版本控制；值是來源環境的主機、帳號與 Discord 的 ID。空白範本在技能的 `templates/dnd.toml` |
| Beads 的資料與連線設定 `.beads/metadata.json`、`.beads/dolt/` 等 | 來源專案自己的任務資料。連線設定的鍵寫在 `docs/04-install-order.md` 的「P7 的細節」 |
| `.beads-lens.json` | beads-lens 讀的專案設定，內容大半是來源專案各 session 的對照 |

## 不是主控工作流的一部分

| 項目 | 說明 |
|---|---|
| `acme-ai-docs-workflow` 技能 | 替 repo 補文件的流程。內容大致通用，但引用來源專案的路徑，也不是主控流程需要的 |
| `work-log-codex`、`work-log-claude` 技能 | 從 harness 的對話紀錄產生工作日誌。來源查不到 |

## 過期、停用或被取代的

| 項目 | 說明 |
|---|---|
| `INSTRUCTIONS.md` | 過期的規則檔，來源專案最後一次改它是 2026-10-31。來源專案的 ai-dev 設定 `snapshot/repo/.ai-dev-project.yaml` 的 `INSTRUCTIONS.md` 項目仍把它列為管理的檔 |
| 來源專案的 docs/agents/review-calibration.md | 檔案自己寫明已停用 |
| 來源專案的 tools/agents/ 的 4 個連結 | 只是指回技能的腳本；技能的路徑才是正確的位置 |
| `tools/ops-overview/` 的 `charm/` 與 `model/` | 舊的任務總覽，已經改用 beads-lens。啟動用的 `charm.sh` 有收 |
| `tools/beads-server/` 的切換與退回工具、測試，約 30 個檔 | 把 Beads 從內嵌模式切到伺服器模式的一次性工具，寫死了來源機器的主機與帳號。新專案直接用伺服器模式，用不到。說明檔與排程單位範本有收 |

來源專案的 `.agent/rules/master-rule.md` 已經刪掉；`GEMINI.md` 改成由程式產生，寫在第一節。

## 還沒有定案的

| 項目 | 說明 |
|---|---|
| 來源專案的 tools/agent-worker/，8 個檔 | 把只需要 repo 內容的 Codex 工作派到另一台 Mac 的容器裡跑。它只在來源專案的一個分支上，沒有合併；這條線目前暫停 |

## 執行時產生的東西

登記簿 `.background-task/` 底下的執行狀態都沒有收：各 session 的目錄、代理的執行紀錄、收件匣、告警紀錄、安裝紀錄、監看的畫面檔、作業確認紀錄。來源專案自己的登記檔也沒有收，因為它們已經和技能裡的範本不一樣；新專案用範本建立。登記簿只收了一個檔：定期檢查的參數 `fallback.conf`。

## agy 的調查紀錄

來源專案調查 agy 時的紀錄整個目錄都沒有收：設計、進度、實測結果，以及擷取的原始紀錄。原始擷取的有命令的輸出、代理逐段輸出的串流紀錄、上游文件與安裝程式的複本、探測用的腳本，內容帶著來源機器的片段，整批換成假名換不乾淨；設計與結果文件也寫著來源環境的細節。這個 repo 是公開的，所以整個目錄留在來源專案。讀者要知道的結論寫在 `docs/09-harness-agy.md`。

## 三處記憶

來源的記憶沒有收：Claude Code 自己的記憶、Beads 的記憶、OpenViking 的記憶。內容是來源使用者的決定與來源專案的業務細節。其中和工作流有關、而且規則與技能裡找不到條文的主題，列在來源專案那一層 repo 的「只寫在記憶裡的工作習慣」一頁。通用的做法共 200 條：核心 174 條在這個 repo 的 `rules/habits/`，選用組 26 條在各組的 `habits.md`；收的是改寫過的做法，不放使用者的原話，也不是記憶檔本身。來源在 2026-12-08 定的四條試行中的做法沒有收，見 `rules/habits/README.md` 的「沒有收的」。


## 快照差異

不是原樣的快照、改動與理由見 `NOT-VERBATIM.tsv`；寫死的值由 `tools/scan_hardcoded.py` 當場列出。
