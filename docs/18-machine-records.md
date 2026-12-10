# 來源機器上只記錄的設定

這一頁記錄來源機器上那些沒有收原檔、只記下設定的東西。另一台機器不用照抄，要的是知道有這些東西、各自做什麼、缺了會怎樣。來源專案的使用者不要把這些設定寫成腳本，所以這裡只寫檔名、鍵名、不是金鑰的值與用途，新機器照各工具自己的方式設定。

內容是 2026-12-08 12:46 在來源機器上唯讀讀回的。來源機器是 Debian 13，x86_64，主要帳號的互動 shell 是 zsh。表裡寫「沒有驗證」的，是讀回時讀不到或沒有去讀的。憑證的值、個人信箱與主機的 IP 都不寫。

這一頁只收和來源專案無關的部分。來源專案的憑證目錄、主機與雲端的連線、sudo 規則、執行環境、專屬的 MCP 與放行規則，記在 ACME 層的機器紀錄。

每張表的欄位：是什麼、來源機器上的位置或值、誰用到它、另一台機器要怎麼辦、缺了會怎樣。

## 1. Claude Code 的家目錄設定

`~/.claude/settings.json` 有金鑰，沒有收。專案層的設定與 hook 見 `docs/07-harness-claude-code.md`。

| 是什麼 | 位置或值 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| 頂層鍵 | `~/.claude/settings.json` 有 20 個頂層鍵。和工作流有關的值：`model` 是 `claude-fable-5-2`、`effortLevel` 是 `high`、`cleanupPeriodDays` 是 90。其餘多是介面設定 | 主控 | 主控的模型寫在這裡，不在 `models.conf`；自己選 | 用 Claude Code 的預設模型 |
| `modelSettings` | 12 個模型各自的 `effortLevel` 與 `autoCompactWindow`，例如 `claude-opus-5-5` 是 `high`、480000 | 主控；壓縮對話的門檻 | 照自己用的模型設 | 用預設的壓縮門檻 |
| `permissions` | `defaultMode` 是 `auto`；有放行與拒絕清單，拒絕清單擋金鑰類的檔 | 所有 Claude Code 的 session | 個人的設定，自己定 | 代理讀得到金鑰檔；權限詢問的次數不同 |
| `env` | 實驗功能的開關，例如 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS`，以及外掛的設定。外掛的金鑰也放在 `env`，值不收 | 外掛；實驗功能 | 用到同樣的外掛才設 | 那些外掛不能用 |
| `hooks` | 只有 1 條 `SessionStart`，執行 `~/.claude/hooks/herdr-agent-state.sh session` | Herdr | 用 `herdr integration install claude` 產生 | Herdr 看不到這個 session 的狀態 |
| `statusLine` | 執行 `~/.config/custom-skills` 裡的狀態列腳本，`refresh` 是 300 | 介面 | 不需要 | 沒有狀態列 |
| 外掛 | 和工作流有關的只有 `openviking-memory`；其餘是個人工具 | 記憶與個人工具 | 只裝 `openviking-memory` | 見 `docs/03-components.md` 的「沒有 OpenViking 時」 |
| 外掛來源 | OpenViking 的來源是本機目錄 `~/.openviking/marketplaces/openviking-claude` | 安裝外掛 | 照 OpenViking 原廠的方式裝 | 裝不到外掛 |
| 家目錄層級的技能 | `~/.claude/skills/` 有 29 項：18 個連結指向 `~/.agents/skills/` 裡的同名技能，11 個是實體目錄 | Claude Code | 替 `~/.agents/skills/` 裡要用的技能建連結 | Claude Code 看不到家目錄層級的技能 |
| `~/.claude.json` | 約 120 個鍵，多是介面狀態。和工作流有關的是使用者層的 MCP、每個專案的信任狀態與登入狀態 | Claude Code | 登入與信任照 Claude Code 自己的流程 | 不能用；專案會再問一次信任 |
| 記憶目錄 | `~/.claude/projects/<專案路徑轉成的名稱>/memory/`，188 個檔 | 「記憶寫三處」的其中一處 | Claude Code 自己建 | 新機器從空的記憶開始 |
| 其他 | `~/.claude/agents/` 是空的，舊的 70 個子代理定義在 2026-12-05 移到別的目錄停用；`~/.claude/CLAUDE.md` 是空檔；沒有 `settings.local.json`；有個人的快捷鍵設定 | 無 | 不需要 | 不影響 |

## 2. Codex 的家目錄設定

`~/.codex/config.toml` 有個人的信任目錄與權限設定，沒有收。專案層的設定見 `docs/08-harness-codex.md`。

| 是什麼 | 位置或值 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| 頂層 9 個鍵 | `model` 是 `gpt-6.2-sol`、`model_reasoning_effort` 是 `high`、`service_tier` 是 `default`、`model_context_window` 是 872000、`model_auto_compact_token_limit` 是 500000、`approval_policy` 是 `on-request`、`approvals_reviewer` 是 `auto_review`、`default_permissions` 指向來源自己命名的權限設定檔、`daybreak` 是 `false` | 所有 Codex 的 session | 自己選。派工時指定的模型與強度以 `models.conf` 為準 | 用 Codex 的預設值 |
| 權限設定檔 | `[permissions.<名稱>]`，有 `filesystem` 與 `network` 兩組鍵 | 沙盒的檔案與網路權限 | 可以寫自己的權限設定檔 | 用預設沙盒 |
| 自動審核 | `[auto_review]` 的 `policy` 是自動審核照的規則文字 | `approvals_reviewer = auto_review` 時代為判斷核准 | 照自己的環境寫 | 每次要核准都問人 |
| `[features]` | `prevent_idle_sleep`、`hooks`、`memories`、`goals` 都開；`[features.multi_agent_v2]` 開，`max_concurrent_threads_per_session` 是 6 | hook、記憶、多代理 | `hooks` 一定要開。專案層的 `.codex/config.toml` 另把同時執行緒設成 15，兩層誰優先沒有驗證 | 沒有 `hooks` 時專案的 hook 全部不動 |
| 信任的目錄 | `[projects]` 有 23 個 | 專案信任 | Codex 開專案時自己問 | 每個專案問一次 |
| 外掛 | `[marketplaces]` 4 個來源；`[plugins]` 啟用 `openviking-memory` 與 `jev-review`，停用另外兩個 | 記憶 | 和工作流有關的只有 OpenViking | 少記憶摘要 |
| hook 的信任紀錄 | `[hooks.state]` 26 筆，包含家目錄、專案與 OpenViking 外掛的 hook。家目錄 `hooks.json` 改小之後的舊紀錄還留著 | Codex 判斷 hook 能不能跑 | 每個帳號在介面裡逐條信任 | 見 `docs/08-harness-codex.md` |
| 技能開關 | `[[skills.config]]` 88 筆，全部 `enabled = false` | 關掉不用的技能 | 照自己裝的技能決定 | 技能清單較長 |
| 家目錄的 hook | `~/.codex/hooks.json` 只有 1 條 `SessionStart`，執行 `~/.codex/herdr-agent-state.sh session` | Herdr | 用 `herdr integration install codex` 產生 | Herdr 看不到 Codex 的狀態 |
| 其他 | `~/.codex/prompts/` 有 10 個 OpenSpec 的 prompt；`~/.codex/superpowers/` 是一個技能庫的 git checkout，`~/.agents/skills/superpowers` 連到它；`~/.codex/memories/` 是 Codex 自己的記憶；`~/.codex/instructions.md` 1,905 bytes，沒有讀內容；登入資料在 `~/.codex/auth.json`，沒有讀 | 個人與 Codex 本身 | 不需要照搬 | 不影響工作流 |

## 3. 其他家目錄設定

| 是什麼 | 位置或值 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| 家目錄層級的技能 | `~/.agents/skills/` 有 28 項，其中 2 個是連結。18 個在來源清單裡，清單收在 `snapshot/home/.agents/.skill-lock.json`。另有 10 個主控的流程不會叫到的技能 | Claude Code 經第 1 節的連結讀；其他 harness 怎麼讀沒有驗證 | 照清單裝，見 `docs/03-components.md` | 少通用的寫作與研究技能 |
| Herdr 與各 harness 的連接 | `herdr integration status` 列出 claude v11、codex v10、antigravity-cli v4，另外裝給 pi、opencode、grok 三種 | Herdr 讀代理狀態 | 只裝用得到的 harness | Herdr 看不到那種代理的狀態 |
| Herdr 的設定 | `~/.config/herdr/config.toml` 收在 `snapshot/home/.config/herdr/config.toml`；同目錄其餘是執行中的狀態檔 | Herdr | 用 Herdr 自己產生 | 用預設介面 |
| 〔選用：Discord 通知〕Discord 機器人的 token | `~/.config/herdr-dnd/discord-bot-token.cred`，用 `systemd-creds` 加密 | 勿擾模式、告警轉 Discord；ACME 層的工單 issue 工具也讀它 | 使用者自己加密，見 `docs/05-machine-linux.md` | 這幾種能力停 |
| 〔選用：OpenViking 記憶〕OpenViking | `~/.openviking/` 有連線設定 `ovcli.conf`、`personal.env`，外掛的來源目錄，以及 OpenViking repo 的本機 checkout | 記憶外掛、技能同步 | 照原廠方式裝；鍵名見 `docs/03-components.md` | 少記憶 |

## 4. 憑證

金鑰不收，新機器自己準備。和工作流有關的有：Discord 機器人的加密 token、OpenViking 的兩個連線檔、Codex 的登入檔，以及清理排程推送封存用的部署金鑰；部署金鑰怎麼帶入見 `docs/19-worktree-cleanup.md`。

## 5. 對外連線

| 是什麼 | 位置或值 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| 本機 HTTP 代理 | shell 與互動的 zsh 都設了大寫的 `HTTP_PROXY`、`HTTPS_PROXY`、`NO_PROXY`，小寫的沒有設，指向本機的代理 | 認得大寫變數的命令列工具 | 不需要代理就不設。來源的排程不走代理：2026-12-08 讀回，使用者層 systemd 的環境與單位檔都沒有代理變數；同一台機器不設代理直接連 GitHub 也連得到。新環境一定要經代理才能連外時，排程發 Discord、查 GitHub、同步行事曆都會失敗，要在單位檔或使用者層 systemd 的環境加上代理變數；程式裡沒有這個設定 | 依網路環境而定 |
| 〔選用：行事曆同步〕`gws` 的登入 | OAuth 2.0，用 `client_secret.json` 登入，權杖加密存在系統的金鑰圈 | 行事曆同步；ACME 層另有工具用它 | 使用者自己登入，至少要行事曆範圍。`client_secret.json` 是在自己的 Google Cloud 專案建的 OAuth 用戶端；行事曆的 API 要在那個專案啟用 | 行事曆同步以結束碼 2 停下，表示 `gws` 要重新登入 |
| `gh` | 沒有登入任何主機；沒有 `GH_TOKEN`、`GITHUB_TOKEN`，也沒有 `~/.config/gh` | GitHub 的存取都改用 GitHub App 的權杖，取權杖的工具在 ACME 層 | 可以改用 `gh` 自己的登入，但工具都寫成向權杖腳本要權杖 | 見 ACME 層機器紀錄的「憑證目錄」 |

## 6. sudo 規則

主要帳號用 `sudo -n -l` 讀到的規則裡，和通用版有關的只有下面一條；其餘幾條是來源專案的，記在 ACME 層的機器紀錄。這些是來源機器的管理者設定，新機器要有管理者權限才能加。

| 是什麼 | 規則 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| 〔選用：多帳號共用〕`bd` 的規則 | 規則內容在 `snapshot/repo/tools/shims/bd` 檔頭「前置條件」那段註解：讓另一個帳號免密碼以擁有者身分執行 `bd`，並替 `bd` 設 `secure_path`。主要帳號讀得到 `secure_path` 那一行；另一個帳號那一條要用那個帳號讀，沒有驗證 | 多帳號共用 Beads | 只有多帳號時加 | 另一個帳號跑 `bd` 會直接報錯 |

## 7. 個人與系統的排程

工作流的排程在 `docs/05-machine-linux.md`。下面是同一台機器上其他的排程，都不屬於工作流。

| 是什麼 | 位置或值 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| crontab | 另有兩條與工作流無關的 crontab | 來源專案 | 不用建 | 不影響工作流 |
| Codex 主控的 crontab 備援 | 沒有裝。來源機器的主控是 Claude Code，符合「只有 Codex 主控才裝」的條件 | — | 主控是 Codex 時才裝 | 見 `docs/04-install-order.md` |
| 來源專案的業務排程 | `~/.config/systemd/user/` 裡，除了工作流的單位，另有來源專案自己的排程 | 來源專案 | 不用建 | 不影響工作流 |
| 個人常駐服務 | 另有幾個個人常駐服務，與工作流無關。`gnome-keyring-daemon` 也在跑，`gws` 的權杖存在它管的金鑰圈 | 個人工具；金鑰圈是 `gws` 要的 | 金鑰圈要有 | 不影響 |
| 系統附帶 | 系統附帶的排程與工作流無關 | 系統 | 跟著發行版 | 不影響 |

## 8. MCP

來源專案專屬的 MCP 記在 ACME 層的機器紀錄。下面兩項和來源專案無關。

| 是什麼 | 位置或值 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| Claude Code 帳號層的連接器 | 登入的帳號帶來的連接器，session 裡看得到雲端硬碟、文件、試算表這幾種工具。不存在這台機器上，有哪些沒有逐一查 | 工作流不用它們；放文件到雲端硬碟走的是 `gws` | 不用設 | 不影響工作流 |
| Codex 家目錄的 MCP | `[mcp_servers]` 有 2 個個人選用的 MCP | 個人工具 | 個人選用 | 不影響工作流 |

## 9. 環境會用到的其他工具

這些和工作流無關，但來源環境的技能或排程會用到。來源專案的業務才用到的工具記在 ACME 層的機器紀錄。

| 是什麼 | 版本或位置 | 誰用到 | 另一台機器 | 缺了會怎樣 |
|---|---|---|---|---|
| tmux | 3.5a | 工作流沒有用到 | 不需要 | 不影響 |
| herdr-core | `~/.local/bin/herdr-core`，版本 0.1.17，`hc` 是它的連結 | 用途沒有查。快照裡的腳本、規則與技能都沒有提到它 | 工作流不需要 | 不影響工作流 |

## 10. 讀不到或沒有驗證的

- 本機代理是哪個程序在聽：讀不到別的帳號的程序，沒有驗證。
- Codex 的登入檔、外掛的設定檔、`~/.codex/instructions.md` 與 OpenViking 連線檔的值：沒有讀，只確認存在或讀鍵名。
- 外掛的安裝紀錄同一個外掛有多筆時，只取第一筆。
- OpenViking 伺服器在哪裡、連不連得上：沒有查。
- 另一個帳號的家目錄設定、排程與 `PATH`：沒有查。
- 單位檔 `PATH` 的完整值：讀回時只檢查了舊版本目錄有沒有出現。快照裡的單位檔有完整值。
