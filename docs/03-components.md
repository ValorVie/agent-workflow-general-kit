# 元件、版本與要先準備的東西

這一頁列出要裝哪些工具、來源機器上用的是哪個版本、哪些東西要人先準備好，以及少了 OpenViking 時會少什麼。

文件裡的 `K/` 代表主控工作流技能的根目錄 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。來源機器上只記錄、沒有收原檔的設定，例如兩個 harness 家目錄的設定檔、憑證目錄、對外連線，寫在 `docs/18-machine-records.md`。

## 來源專案沒有記下的事

來源專案從來沒有在乾淨的機器上從零裝過一次，所以下面這些命令沒有被記下來：

- 安裝 uv、Python 3.14、`bd`、Herdr、Claude Code、Codex、gh、jq、`gws` 的命令。
- 建立共用群組、把帳號加進群組、寫入 sudoers 的命令。
- 啟用 linger 的命令。linger 是讓使用者層級的排程在登出後繼續跑的設定。
- 新專案初始化 Beads 並直接使用伺服器模式的命令，以及安裝 Beads 的 git hook、設定 `core.hooksPath` 的命令。

安裝時照各工具官方的說明做，做完用下一節的版本對照。不要從這個 repo 的內容去猜命令；找不到官方說明時停下來問交辦的人。

這個 repo 裡關於官方來源的線索：`rules/project-rules/3-beads-generated.md` 的「Rules」一節有 Beads 文件的網址；它講同步概念，不是安裝說明。ai-dev 與技能庫的線索寫在本頁「相依的 repo 與技能」。

Beads 的初始化雖然沒有現成的命令，`bd` 自己的說明訊息裡有參數，整理在 `docs/04-install-order.md` 的「P7 的細節」。那一節也寫了 `bd setup` 會動哪些檔。

## 工具與版本

除 discord.py 取自鎖檔外，其餘已列版本是 2026-12-10 在來源機器上讀到的。來源機器是 Debian 13。最低版本只有兩個有依據，其餘沒有測過更舊的版本能不能用。這張表只列和工作流有關的工具；個人工具不列，環境裡其他會用到的工具在 `docs/18-machine-records.md`。

| 工具 | 來源機器的版本 | 誰需要它 | 備註 |
|---|---|---|---|
| uv | 0.12.3 | 所有 hook、腳本、排程單位 | 全部用 `uv run --python 3.14` 執行 |
| Python | 3.14.6 | 同上 | 來源機器的系統 Python 是 3.13.5，不能用 |
| `bd` | 1.3.4 | 任務系統 | git hook 的標記還是 1.3.1 產生的 |
| Dolt | 2.6.1 | Beads 的伺服器模式 | 安裝步驟在 `snapshot/repo/tools/beads-server/README.md` 「取得並核對 Dolt」一節，寫的是 Linux 的檔名 |
| Herdr | 0.9.5 | 派工、監看、定期檢查 | 單一執行檔，來源機器放在 `~/.local/bin/herdr`，用 `herdr update` 自己更新。它的說明訊息給的入門網址是 `https://herdr.dev/agent-guide.md`；技能的來源是 `https://github.com/herdrdev/herdr.git`。支援哪些 harness 見 `docs/21-harness-contract.md` |
| systemd | 257 | 所有排程；Discord 憑證的解密 | 使用者層級的憑證解密要 256 以上，出處是 `K/references/dnd.md` 「安裝前先預覽」一節 |
| Claude Code | 2.1.341 | 主控 | 自測的測試資料取自 2.1.304。來源機器是原生安裝：`~/.local/bin/claude` 連到 `~/.local/share/claude/versions/` 底下的版本 |
| Codex | 0.175.0 | 執行與審查的工作代理；也可以當主控 | 自測的測試資料取自 0.163.0。只用 Claude Code 的機器也要裝，見下面的提醒。來源機器是獨立發行版：`~/.local/bin/codex` 連到 `~/.codex/packages/standalone/releases/` 底下的版本 |
| agy | 1.5.23 | 選用 | 只當使用者的 session 或被派的工作代理，見 `docs/09-harness-agy.md`。單一執行檔，在 `~/.local/bin/agy`；下載來源沒有記錄 |
| git | 2.47.3 | Beads 同步、worktree、git hook | |
| gh | 2.95.0 | 選用的 GitHub 工作流程 | ACME 層的 PR 與工單用途見 ACME 元件說明 |
| jq | 1.7 | 技能的 shell 腳本 | 來源機器讀回版本 |
| perl、ps、cksum、pgrep | 沒有記版本 | 技能的 shell 腳本 | 清單在 `K/references/general.md` 「herdr-watch-agent.sh」與「herdr-agents-status.sh」兩節 |
| curl、openssl | 沒有記版本 | 選用監看框架與外部服務 | Discord 發送見 `K/scripts/monitor.py` 的 `send_discord()`；ACME 的用途另見 ACME 層元件說明 |
| GNU coreutils 的 `timeout` | 沒有記版本 | 三條 Claude Code 的 hook、Beads 的 git hook | Mac 預設沒有 |
| shellcheck | 0.10.0 | 來源的腳本規則要求跑 ShellCheck | |
| ripgrep | 16.0.0 | 代理搜尋檔案 | |
| discord.py | 2.7.1 | Discord 機器人；11 組自測 | 版本鎖在 `K/scripts/dnd_bot.py.lock` |
| Node | v26.12.1 | 用 npx 安裝第三方技能；執行 `gws` | 用 nvm 安裝。`~/.local/bin/node` 是連到 nvm 底下 v26.12.1 的符號連結。工作流的腳本本身不用 Node |
| npm | 11.20.0 | 安裝 `gws` 與 npx 技能 | nvm 的 v26.12.1 附帶的 |
| `gws` | 0.22.5 | 行事曆同步 | npm 全域安裝的套件 `@googleworkspace/cli`，在 nvm 的 v26.12.1 底下。行事曆同步的設定 `snapshot/repo/tools/lead-monitors/beads-calendar-sync.json` 寫死它的絕對路徑 |
| ai-dev | 1.2.9 | 分發技能與規則檔 | 用 uv tool 安裝；目標環境自行確認來源 |

提醒：安裝排程的程式會檢查 `uv`、`herdr`、`bd`、`codex` 四個命令都找得到，少一個就停。出處是 `K/scripts/schedule-install.py` 的 `main()`。

## 要人先準備的東西

代理不能替人做這些事。沒有的時候，在對應的步驟停下來說明缺什麼。步驟編號對應 `docs/04-install-order.md`。表裡只寫位置與鍵名；來源機器上每個檔誰讀、另一台機器怎麼辦，見 `docs/18-machine-records.md`。

| 東西 | 用在哪一步 | 放在哪裡 | 沒有時不能用的能力 |
|---|---|---|---|
| Claude Code、Codex、agy 的帳號登入 | 機器層 | 各 harness 自己的登入流程 | 那個 harness 整個不能用 |
| 管理者權限 | M6 | sudoers 規則的內容在 `snapshot/repo/tools/shims/bd` 的 sudoers 註解 | 多個帳號共用同一個專案。單帳號的機器不需要 |
| 要不要啟用 linger 的決定 | M7 | 無 | 登出後排程會停 |
| 安裝家目錄排程與改全域設定的同意 | M5、A2～A8 | 無 | 排程類的能力全部 |
| 在 Codex 的介面裡信任專案的 hook | A9 | 每個帳號自己操作 | Codex 的 session 不會被登記，定期檢查看不到它 |
| Discord 的機器人、私人伺服器、頻道 | A5、A6b | 機器人只開看頻道、發訊息、讀歷史訊息三個權限 | 勿擾模式、告警轉 Discord |
| Discord 的使用者 ID、伺服器 ID、頻道 ID | P6、A5、A6b | `.background-task/dnd.toml` 的 `[discord]` 段 | 同上 |
| Discord 機器人的 token | A5 | 加密後放在 `~/.config/herdr-dnd/discord-bot-token.cred`，由使用者自己在終端機輸入 | 同上 |
| OpenViking 的伺服器與金鑰 | A10 | 環境變數 `OPENVIKING_URL`、`OPENVIKING_API_KEY`，或 `~/.openviking/ovcli.conf`、`~/.openviking/personal.env` | 見下一節 |
| `gws` 的登入與權限範圍 | 選用 | `gws` 自己的登入流程 | 行事曆同步 |
| Google 行事曆 | 選用 | 編號寫在行事曆同步設定的 `calendars` | 把有日期的任務同步到行事曆 |
| Beads 用內嵌模式還是伺服器模式 | P7 | 新專案的 `.beads/metadata.json` | 見 `docs/04-install-order.md` 的「P7 的細節」 |
| Beads 要同步到哪個遠端 | P7 | 新專案 `.beads/config.yaml` 的 `sync.remote`，由 `bd` 寫入 | 跨機器同步任務資料。不要沿用快照裡來源專案的值 |
| 新專案是不是 git 的工作目錄、要不要有遠端 | P0 | 無 | Codex 的 hook、Beads 的 git hook、每天提交匯出檔 |
| 每個角色用哪個模型 | P1a | `snapshot/repo/docs/agents/models.conf` | 派工。來源的設定用到三家的模型，要先確認新環境用得到 |

金鑰與 token 的值不寫進任何檔，文件與設定只寫位置和鍵名。

## 沒有 OpenViking 時

〔選用：OpenViking 記憶〕

整套流程還能運作，少的是記憶這一塊。

- **會少的**：
  - 「記憶寫三處」剩兩處：harness 自己的記憶，以及 Beads 的記憶。
  - Claude Code 與 Codex 的 OpenViking 外掛不能用。有這個外掛時，每則提示會自動附上相關的記憶摘要；沒有時要自己用 `bd memories <關鍵詞>` 查。
  - 技能同步到 OpenViking 的腳本 `K/scripts/sync-openviking.py` 找不到連線設定會直接停。
- **不受影響的**：任務、派工、監看、定期檢查、排程、登記簿、決策卡、長期監控。這些程式都不讀 OpenViking。
- **連線設定的兩個檔**：`~/.openviking/ovcli.conf` 是 JSON，鍵名 `account`、`api_key`、`plugin`、`url`、`user`。`~/.openviking/personal.env` 是環境變數檔，鍵名 `OPENVIKING_CREDENTIAL_SOURCE`、`OPENVIKING_URL`、`OPENVIKING_ENDPOINT`、`OPENVIKING_API_KEY`、`OPENVIKING_ACCOUNT`、`OPENVIKING_USER`。兩個檔誰優先，來源沒有寫。
- **規則要跟著改**：規則裡寫「每則記憶同時寫三處」，沒有 OpenViking 的專案要改成兩處，否則代理每次都會嘗試寫入而失敗。原本列的五處在新快照都還在，前四處是「寫三處」：
  - `rules/project-rules/3-beads-generated.md` 「Rules」一節。
  - `rules/lead-guide/1-role-and-handover.md` 「主控守則：怎麼當好主控」一節。
  - `rules/lead-guide/3-working-with-others.md` 「被糾正時」一節。
  - 第五處是 `rules/lead-guide/1-role-and-handover.md` 「上任、接手或對話被壓縮之後」一節，叫 Codex 的主控從 `bd memories` 和 OpenViking 取記憶；拿掉 OpenViking 那半句。
  - 新快照多一處：`rules/model-collaboration/1-roles-tiers-models.md` 「agy 的角色、聯絡與記憶」一節說 agy 的「寫三處」是 `bd remember` 與 OpenViking 兩處。沒有 OpenViking 時 agy 只剩 `bd remember`。
- **前兩處在產生器的區塊裡**：`bd setup` 產生的兩個區塊是 `rules/project-rules/3-beads-generated.md` 「Rules」與「Session Completion」一節，前兩處各在其中一個。句子提到 OpenViking，不是 `bd` 的預設文字，是來源專案改過的。新專案用 `bd setup` 產生這兩個區塊時多半不會有這一句；手動加進去之後重跑 `bd setup` 會不會被蓋掉，沒有驗證。重跑之後要讀回這一句還在不在。

## 相依的 repo 與技能

這些不在這個 repo 裡。來源專案沒有把它們的安裝命令寫進工作流的文件。

| 東西 | 是什麼 | 來源機器上的位置與這個 repo 裡的線索 |
|---|---|---|
| ai-dev | 把共用的技能與規則檔段落投射到各 harness 的設定目錄 | 用 uv tool 安裝，設定目錄 `~/.config/ai-dev/`。`snapshot/repo/.ai-dev-project.yaml` 列出它在專案裡管理的檔與投射的目標 |
| 技能庫 `ai-dev-skills` | ai-dev 分發的第一方技能 | 來源機器放在家目錄的 `ai-dev-skills/`，網址 `https://github.com/ValorVie/ai-dev-skills` |
| 技能庫 `custom-skills` | 第二個技能庫；ai-dev 本身、Claude Code 的一個外掛來源與狀態列腳本也在這裡 | `~/.config/custom-skills`，網址 `https://github.com/ValorVie/custom-skills.git`；ai-dev 用 uv tool 從這個網址安裝，出處是來源機器上 uv 的安裝紀錄 |
| 家目錄層級的技能 18 個 | 寫作、研究、Herdr 操作等通用技能，裝在 `~/.agents/skills/` | 來源清單 `snapshot/home/.agents/.skill-lock.json`：`ValorVie/ai-dev-skills` 11 個、`github/awesome-copilot` 3 個，`anthropics/skills`、`affaan-m/everything-claude-code`、`herdrdev/herdr`、`vercel-labs/skills` 各 1 個 |
| ai-dev 讀的 npx 技能清單 | ai-dev 照它執行 `npx skills add` | `snapshot/home/.config/ai-dev/npx-skills.yaml`：4 個來源共 16 個技能，安裝到 claude-code、codex、gemini-cli、opencode、antigravity 五種 harness 的全域目錄。上一列的 18 個多出 `herdr` 與 `find-skills`，不是經這份清單裝的 |
| 專案層第三方技能 48 個 | 一般開發、寫作、訪談等技能 | `snapshot/repo/skills-lock.json` 有每個技能的來源 repo、路徑與雜湊。用什麼命令照這份清單安裝，來源沒有寫 |
| beads-lens | 看任務總覽的介面 | 執行檔在家目錄的 `~/beads-lens/beads-lens`，不在 `PATH` 上，來源是 GitHub 的 `ValorVie/beads-lens`；2026-12-10 讀回，這個 repo 在 GitHub 上還沒有任何分支，要用得另外向擁有者取得。`snapshot/repo/tools/ops-overview/charm.sh` 是啟動它的一行命令 |
| OpenViking 的用戶端與各 harness 的外掛 | 記憶 | Claude Code 的外掛來源是本機目錄 `~/.openviking/marketplaces/openviking-claude`；Codex 的外掛從 GitHub 的 `volcengine/OpenViking` 取 `examples/codex-memory-plugin`。agy 的安裝方式照原廠的說明，來源專案當時擷取的複本沒有收 |

48 個專案層第三方技能的來源和第一版相同：`mattpocock/skills` 24 個、`addyosmani/agent-skills` 13 個、`wshobson/agents` 2 個，另外 9 個來源各 1 個。主控的流程文件直接提到的只有 8 個，名單在 `docs/13-not-included.md`；其餘 40 個不裝也不影響主控的流程。

beads-lens 不是必要的：技能的腳本都不呼叫它，沒有它主控的流程照樣運作。它讀專案根目錄的 `.beads-lens.json`，這個檔沒有收。已知的鍵是 `task_order`，beads-lens 用它執行 `task-order.py lanes --json` 取得任務的順序；檔裡其餘大半是來源專案 session 的對照，鍵名沒有記錄。

`.ai-dev-project.yaml` 把 `.claude`、`.codex`、`AGENTS.md`、`CLAUDE.md` 都列為 ai-dev 管理的檔。ai-dev 同步時會不會改到專案的 hook 設定，來源沒有寫；用 ai-dev 的專案在同步後要比對一次 hook 設定。

## 新增元件

`K/scripts/shell_segments.py` 提供 shell 命令拆解，`K/scripts/selftest_env.py` 提供自測子程序環境；共用工作目錄守門與記憶索引守門在 `snapshot/repo/.claude/hooks/`。`snapshot/repo/tools/git-hooks/guard-tests.py` 按 `guard-tests.tsv` 選擇自測；`snapshot/repo/tools/git-hooks/codex-rules-limit.py` 檢查規則讀取長度。`snapshot/repo/.prime/` 是其他代理工具選用組的 Beads 擴充。Beads 的開工脈絡由 `rules/beads-prime.md` 提供，來源原檔不收入快照。
