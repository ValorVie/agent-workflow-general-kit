# 新專案怎麼設定

這一頁說明新專案裡要放哪些檔、各自從這個 kit 的哪裡來，以及規則檔怎麼組。順序照 `docs/04-install-order.md` 的第三層。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。新專案裡的位置一律寫成 `./` 開頭，從新專案的根目錄算；不帶 `./` 的路徑是這個 kit 裡的路徑。

## 檔案對照

左欄是新專案裡的位置，沿用來源專案的路徑。技能的文件與程式用這些路徑互相引用，換了位置連結會斷。中欄是這個 kit 裡的出處：原樣收的檔在 `snapshot/repo/<來源路徑>`，規則在 `rules/`；機器層只用來對照的檔在 `snapshot/home/`，不放進專案。「編號」對到 `INDEX.tsv` 的 `id` 欄。「綁來源」表示內容寫死了來源專案的 repo、主機、頻道或編號，放之前要照 `docs/11-adjustments.md` 換掉或拿掉。

| 新專案的位置 | 從哪裡來 | 必要嗎 | 編號 |
|---|---|---|---|
| `./.agents/skills/herdr-bd-workflow/` | `K/` 整個目錄 | 必要。選用組的程式也在這個目錄裡，檔案一律放，選用的是要不要啟用 | B01；選用的 B09～B15 |
| 　其中 `scripts/task-order.conf` | 跟著 `K/` 來 | 必要：任務順序、開工檢查與每日清單讀它。六條線的名稱是來源專案的 | B01 |
| `./.agents/skills/beads/` | `snapshot/repo/.agents/skills/beads/`，或用 `bd setup codex` 重新產生 | 必要 | G02 |
| `./.agents/skills/lead-restart-broadcast/` | 同名目錄 | 選用組「多個主控」：有多個主控時必要 | G03 |
| `./.agents/skills/acme-agent-team/` | 同名目錄。通用版的 `SKILL.md` 已經拿掉來源專案的兩節，見 `NOT-VERBATIM.tsv` | 必要 | G01 |
| `./.agents/skills/prime-agent-delegate/`、`./.prime/` | 同名目錄 | 選用組「其他代理工具」 | G04 |
| `./.agents/hooks.json`、`./.agents/hooks/`、`./.agents/agents/` | `snapshot/repo/.agents/` 同名的檔與目錄 | 選用組「agy」：用 agy 時必要，見 `docs/09-harness-agy.md` | E01 |
| `./AGENTS.md`、`./CLAUDE.md` | 自己組，素材在 `rules/project-rules/`，見下一節。排在 Beads 初始化之後，對應 `docs/04-install-order.md` 的 P9 | 必要 | A01、A03、A04；選用的 A02 |
| `./.beads/PRIME.md` | `rules/beads-prime.md`，拿掉檔頭的註解；見下面的「Beads」一節 | 必要 | A26 |
| `./docs/agents/` 的守則文件 | `rules/`，加上 `snapshot/repo/docs/agents/review-templates/` 的兩支腳本；見「守則文件放哪裡」 | 必要 | A06～A10、A12、A14～A19、A21、A27 |
| `./docs/agents/models.conf`、`./docs/agents/read-model-role.sh` | `snapshot/repo/docs/agents/` | 必要；模型名要換 | A11 |
| `./.claude/settings.json`、`./.claude/agents/` | `snapshot/repo/.claude/`。通用版的設定檔只掛通用的 hook，拿掉了什麼記在 `NOT-VERBATIM.tsv` | 用 Claude Code 時必要，見 `docs/07-harness-claude-code.md` | C01、C06 |
| `./.claude/hooks/` | `snapshot/repo/.claude/hooks/`，7 個檔 | 用 Claude Code 時必要。其中 `advisor-contact-guard.py` 與它的測試屬於選用組「多個主控」；通用版的 `.claude/settings.json` 沒有掛它，啟用那一組時加回；不啟用時這兩個檔不要放 | C02、C03、C04 |
| `./.claude/skills/think-deeper/`、`think-max/` | `snapshot/repo/.claude/skills/` 同名目錄 | 必要：升高這一輪的推理強度。實體檔，不是連結 | C07 |
| `./.claude/skills/` 的連結 | 自己建，做法在 `docs/07-harness-claude-code.md` 的「讓 Claude Code 看得到技能」 | 用 Claude Code 時必要 | C09 |
| `./.codex/` | `snapshot/repo/.codex/`。通用版的 `config.toml` 拿掉了來源專案自己的兩個 MCP，見 `NOT-VERBATIM.tsv` | 用 Codex 時必要，見 `docs/08-harness-codex.md` | D01 |
| `./tools/git-hooks/` 的 `codex-rules-limit.py`、`guard-tests.py`、`guard-tests.tsv` 與它們的測試 | `snapshot/repo/tools/git-hooks/` | 必要：由 `pre-commit` 呼叫。前者在 `AGENTS.md` 超過 Codex 讀得到的上限時擋下提交，後者在守門程式改動時跑它的測試 | D03、F02 |
| `./.beads/` | 由 `bd` 初始化產生，不要複製快照裡的；見下面的「Beads」一節 | 必要 | F01、F05 |
| `./.background-task/` | 用技能的範本建立，見 `docs/04-install-order.md` 的 P2～P6 | 必要 | B01、G19 |
| `./tools/agent-runs-retention/`、`./tools/beads-jsonl-commit/` | `snapshot/repo/tools/` 同名目錄 | 選用組「排程與撈漏」 | G05、G06 |
| `./tools/beads-server/` | 同名目錄，只有說明檔與排程單位範本 | 選用組「Beads 伺服器」：用伺服器模式時 | G07 |
| `./tools/lead-monitors/` | 同名目錄 | 選用組「排程與撈漏」：要寫自己的長期監控、想沿用它的共用函式時；兩支核心監控 A6a、A6b 不需要它。`worktree-sweep.json` 另外被每日清單讀取，見 `docs/11-adjustments.md` 的「清理 worktree」；`beads-calendar-sync.json` 是行事曆同步的設定，屬於選用組「行事曆同步」、綁來源，通用版已把三個行事曆編號換成佔位字 | G09、B14 |
| `./tools/git-hooks/agy-rules-tail.py` | `snapshot/repo/tools/git-hooks/` | 選用組「agy」：用 agy、而且規則檔超過 24,000 bytes 時必要，見下一節 | E01 |
| `./tools/git-hooks/staged-group-readable.sh`、`./tools/shims/` | 同名的檔與目錄 | 選用組「多帳號共用」：只有多個帳號共用時 | F03、G08 |
| `./tools/ops-overview/charm.sh` | 同名的檔 | 選用組「任務總覽」 | G15 |
| 遮憑證的小工具 | `snapshot/repo/tools/evidence/redact_creds.py` | 必要；放到固定的位置，例如 `./tools/evidence/`，守則的佔位字 `<遮帳密工具的路徑>` 換成它，見「守則文件放哪裡」 | A24 |
| 設計稿 | `snapshot/repo/docs/records/` 底下的任務目錄：任務順序、分線、接回代理；等待程式屬於選用組「排程與撈漏」，行事曆同步屬於選用組「行事曆同步」。agy 的設計紀錄留在來源專案，通用版不收 | 必要：守則與程式用原路徑引用，見「守則文件放哪裡」 | A23、A25；選用的 G17、B14 |
| `./skills-lock.json`、`./.ai-dev-project.yaml` | `snapshot/repo/` | 用同一套技能分發工具時 | G16 |
| `./docs/records/` | 空目錄 | 必要：過程紀錄放這裡 | 無 |

複製之後照 `docs/11-adjustments.md` 換掉寫死的值。逐筆的清單用 `tools/scan_hardcoded.py --list` 列出來。

## 規則檔怎麼組

規則檔是 harness 每次開工自動載入的檔。兩個原則：每一份在 24,000 bytes 以內；`AGENTS.md` 與 `CLAUDE.md` 的內容保持一致。

保持一致有兩種寫法。來源專案是兩份內容相同的完整檔。這個 kit 自己用的是另一種：`CLAUDE.md` 只寫一行 `@AGENTS.md`，讓 Claude Code 引入 `AGENTS.md`。新專案兩種都可以；用產生器的專案要留意，ai-dev 與 `bd setup` 會直接把內容寫進這兩個檔，而且 `bd setup claude` 與 `bd setup codex` 各寫一個檔，見 `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」。

來源專案的規則檔有 34,819 bytes，超過上限。來源替兩種 harness 處理了這件事：

- agy 每個規則檔只讀前 24,000 bytes，但同一個目錄的 `AGENTS.md` 與 `GEMINI.md` 都會讀，所以 `GEMINI.md` 不再是手寫的規則，而是 `snapshot/repo/tools/git-hooks/agy-rules-tail.py` 產生的 `AGENTS.md` 後段，兩個檔合起來是全文。`.beads/hooks/pre-commit` 在 `AGENTS.md` 或 `GEMINI.md` 進暫存區時檢查兩者一致，不一致就擋下提交；`post-merge` 只提醒。
- Codex 讀 `AGENTS.md` 的上限是 `.codex/config.toml` 最上層的 `project_doc_max_bytes`，沒寫時是 32,768，來源設成 65536。`pre-commit` 呼叫 `codex-rules-limit.py`，`AGENTS.md` 超過這個上限就擋下提交，到九成先提醒。

下面是建議的組法，不是來源驗證過的做法。

### 素材

| 檔 | 大小 | 內容 | 怎麼來的 |
|---|---:|---|---|
| `rules/project-rules/1-general.md` | 11,427 bytes | 回覆語言、四條行為準則、工作流路由、文件寫作、少寫程式的原則、先問該不該存在 | 來源規則檔從開頭到「先問該不該存在」一節；ai-dev 標記之間的部分由 ai-dev 產生，「先問該不該存在」是手寫的 |
| `rules/project-rules/2-workflow.md` | 11,715 bytes | 技能與守則的指標、階段報告與紀錄、任務系統的覆寫規則、工作包授權、腳本原則、壓縮對話時要保留什麼 | 手寫 |
| `rules/project-rules/3-beads-generated.md` | 4,258 bytes | 兩段 Beads 的說明 | `bd setup` 產生 |
| `rules/optional/doc-checker/asd-ste100.md` | 1,033 bytes | 文件寫作的本機 ASD-STE100 檢查，選用組「文件檢查器」 | 手寫 |

前三份加起來是 27,400 bytes，含檔頭註記，超過上限。每份開頭有一段這個 kit 加的來源註記，組規則檔時拿掉。而且用了 ai-dev 與 `bd setup` 的專案，產生器會自動把大約 9,000 與 4,100 bytes 的內容寫進規則檔，手寫的部分能用的空間大約只有 10,800 bytes。

### 建議的組法

規則檔手寫的部分由 `rules/project-rules/` 的 `1-general.md`、`2-workflow.md` 依序組成，專案自己的規則另外寫一段接在後面；`bd setup` 產生的段落留在它寫的位置，`3-beads-generated.md` 只用來對照。之後照 kit 更新時只換前兩段，不蓋掉專案自己的那一段；專案的規則另寫一段、更新時不蓋掉，這個做法是使用者 2026-10-20 確認的。啟用選用組「文件檢查器」時，`rules/optional/doc-checker/asd-ste100.md` 接在三個檔之後、專案自己的那一段之前。其他選用組的規則是守則，放法見「守則文件放哪裡」。

1. 規則檔只留每一輪都要遵守的規則，以及指向其他文件的指標。
2. 第二份裡篇幅大、不是每一輪都用到的段落，搬到 `./docs/agents/` 底下的一份文件，規則檔只留一句指標。適合搬的是「工作包授權與停止條件」與任務系統的細節。
3. 組好之後量大小，確認在上限以內。
4. 用 agy 時，不要留來源專案的 `GEMINI.md`。規則檔在 24,000 bytes 以內就不需要它；超過的話用 `agy-rules-tail.py --write` 從新專案的 `AGENTS.md` 重新產生，並把 `pre-commit` 與 `post-merge` 那兩段檢查一起裝上，見下面的「Beads」一節。

不用 ai-dev 的專案，把第一份當成手寫的規則自己刪減。第三份不手抄的理由見 `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」。

### 規則裡要換掉的內容

通用版的 `rules/` 已經拿掉來源專案的內容：只講來源專案的節、來源的事件與主機這類例子，以及來源專案的批准、同意與常設授權。使用者的原話不放，只留「使用者 日期」，表示那條是哪一天定的。組新專案的規則檔時，一定要調的有兩樣：

- **`<…>` 佔位字。** 來源環境的值在 kit 裡換成了佔位字，例如 `rules/optional/doc-checker/asd-ste100.md` 的兩個本機路徑，以及 `rules/optional/shared-accounts/issue-tracker-accounts.md` 的 `<專案>`、`<帳號一>`、`<帳號二>`、`<群組>`。逐一換成新環境的值。格式說明裡本來就有的 `<id>`、`<任務編號>`、`<pane>` 這類寫法不是佔位字，照留。
- **專案自己的那一段。** 新專案自己的規則寫在這一段，位置見上面的組法。新專案要有自己的批准或同意，由新專案的使用者另外給，也寫在這一段。

規則檔與守則裡指到別的規則檔時，寫的是這個 kit 裡的檔名，例如 `rules/issue-tracker.md`。放進新專案時換成新專案裡的位置，對照在下一節。

下面幾處要看新專案裝了什麼、啟用了哪些選用組再調。只列最容易漏的：

| 位置 | 內容 | 新專案怎麼處理 |
|---|---|---|
| `rules/project-rules/1-general.md` 的 ai-dev 區塊開頭與結尾標記 | ai-dev 管理的區塊 | 不用 ai-dev 就拿掉這兩行。用 ai-dev 的專案，這個區塊由它產生，不要手抄 |
| 同一份的「Language」一節 | 規定用繁體中文；提到第三方技能 `humanizer-zh-tw` | 不用中文就整節改寫成自己的語言規則；用中文的留下，拿掉沒裝的技能 |
| 同一份的「文件寫作」一節 | 引用技能 `custom-skills-doc-writer`。它沒有收，也不在專案層的清單 `snapshot/repo/skills-lock.json` 裡；它是家目錄層級的技能，來源列在 `snapshot/home/.agents/.skill-lock.json` | 沒有裝那個技能就拿掉引用它的兩條 |
| `rules/project-rules/2-workflow.md` 的「工作流覆寫」 | 「Beads 是唯一的任務系統」這條規則，中間夾著 Matt skills 的對應方式 | 規則本身留下；沒有裝 Matt skills 就拿掉那半句 |
| `rules/project-rules/1-general.md` 的「AI 工作流路由」、`2-workflow.md` 的「工作流覆寫」 | 三套第三方技能怎麼選用：Matt skills、Superpowers、OpenSpec | 沒有裝這幾套就拿掉；有裝的留下選用規則 |
| `2-workflow.md` 的「工作流覆寫」 | 任何代理都不得改 `.beads` 的權限 | 只有啟用選用組「多帳號共用」時才留。單帳號的專案拿掉，否則會和 `bd` 自己建議的權限互相矛盾，見 `docs/14-known-issues.md` |
| `2-workflow.md` 的「最高準則」 | 標題沿用來源，底下只剩四條通用的規則 | 換成合適的標題，或把四條併到別的節 |
| 同上，「過程紀錄進 git」那一條 | `./docs/report/` 是來源專案放正式報告的目錄 | 要不要沿用，問交辦的人 |
| `2-workflow.md` 的「工作流覆寫」 | 主控給使用者的事件回報格式。勿擾模式的程式靠格式裡的幾個中文字與全形符號判斷 | 使用者不用中文時不要直接翻譯，見 `docs/11-adjustments.md` 的「使用者不用中文時」 |
| `2-workflow.md` 的「工作包授權與停止條件」 | 例子裡的正式環境、資料庫、正式流量 | 做法通用；例子換成自己的，或整節搬到 `./docs/agents/` |
| `2-workflow.md` 的「執行腳本設計與驗證原則」 | 「zsh 安全」三個字。來源控制主機的互動 shell 是 zsh | 新機器的 shell 不是 zsh 就拿掉，說明在 `rules/script-rules.md` |
| 提到定時檢查與每日清單的句子 | 在 Mac 上或沒有啟用選用組「排程與撈漏」時不成立 | 改掉，見 `docs/06-machine-mac.md` 的「在 Mac 上用這套流程的方式」 |

## 守則文件放哪裡

技能的文件用 `./docs/agents/<檔名>` 引用守則。`rules/` 裡有些守則為了大小被拆成好幾份，選用組的節也拆到 `rules/optional/<目錄名>/`。放回新專案時有兩種做法：

- **合回原檔名。** 把同一份守則的分檔照順序接起來，拿掉每份開頭的來源註記，存成原檔名。選用組的檔只在啟用那一組時接；每個檔的檔頭註解寫它來自來源的哪一節，照那一節的位置接回去。連結與錨點都不用改，但檔案會超過 24,000 bytes，代理要分段讀。
- **維持分檔。** 把分檔放進以守則為名的子目錄，並在原檔名的位置放一頁索引，列出每個分檔的內容。指到整份檔的連結不用改；指到某一節的連結會斷，要改成指到分檔。

建議第一種。守則不是自動載入的規則檔，24,000 bytes 的上限管不到它；合回去之後一個連結都不用改。

指到某一節的連結有 4 個：

| 連結寫在哪 | 指到哪一節 | 那一節在哪個分檔 |
|---|---|---|
| `K/SKILL.md` 的「8. 登記簿與「載入背景監控」」一節 | `agent-lifecycle.md#封存與找回` | `rules/agent-lifecycle/1-registry-and-inbox.md` 的「封存與找回」 |
| `snapshot/repo/tools/agent-runs-retention/README.md` 開頭的說明 | 同上 | 同上 |
| `K/SKILL.md` 的「Claude 單次叫醒」一節 | `agent-lifecycle.md#claude-單次叫醒` | `rules/optional/scheduling/agent-lifecycle-wake.md` 的「Claude 單次叫醒（S9 修訂）」。這個連結在來源專案就對不上，見 `docs/14-known-issues.md` |
| `K/references/decision-cards.md` 的「決策卡格式與去重」一節 | `lead-guide.md#4-跟使用者互動` | `rules/lead-guide/3-working-with-others.md` 的「4. 跟使用者互動」 |

| 技能引用的路徑 | 對應的 `rules/` 檔 |
|---|---|
| `./docs/agents/lead-guide.md` | `rules/lead-guide/` 的三份；啟用選用組「多個主控」時加 `rules/optional/multi-lead/lead-guide-6.md` |
| `./docs/agents/issue-tracker.md` | `rules/issue-tracker.md`；啟用選用組「多帳號共用」時加 `rules/optional/shared-accounts/issue-tracker-accounts.md`，啟用選用組「Discord 通知」時加 `rules/optional/discord/issue-tracker-dnd-approvals.md` |
| `./docs/agents/model-collaboration-guide.md` | `rules/model-collaboration/` 的兩份，3.3 節講定時檢查的那一點屬於選用組「排程與撈漏」，標在原處；啟用選用組「agy」時加 `rules/optional/agy/model-collaboration-agy.md` |
| `./docs/agents/agent-lifecycle.md` | `rules/agent-lifecycle/1-registry-and-inbox.md`；啟用選用組「排程與撈漏」時加 `rules/optional/scheduling/agent-lifecycle-wake.md` |
| `./docs/agents/model-observations.md` | `rules/model-observations-format.md`；只有記錄的格式，內容從空的開始 |
| `./docs/agents/script-rules.md` | `rules/script-rules.md` |
| `./docs/agents/triage-labels.md` | `rules/triage-labels.md` |
| `./docs/agents/engineering-terms.md` | `rules/engineering-terms.md` |
| `./docs/agents/codex-queue-systemd-monitoring.md` | `rules/optional/scheduling/codex-queue-systemd-monitoring.md`，選用組「排程與撈漏」 |
| `./docs/agents/review-templates/` | `rules/review-templates/` 的三份，加上 `snapshot/repo/docs/agents/review-templates/` 的兩支腳本 |

技能的文件還引用了一份沒有收的來源手冊，在 `K/references/decision-cards.md`。新專案把引用它的那一句拿掉。

這一版的守則內容有三處和程式連動：

- 任務系統：`rules/issue-tracker.md` 的「建立任務時必填：專案、節點與來由」一節要每件任務填線別 `lane` 與三個分類 `sev`、`urg`、`cx`，缺一個就排在「還沒分類」、不能開工。線別與分數的定義在兩份設計稿，引用的路徑是 `./docs/records/acme-arch-zjoxa/design-task-order-r1.md` 與 `./docs/records/acme-arch-zjoxa.3/design-lanes-and-start-check-r1.md`，快照裡都有。新專案把設計稿放在同樣的路徑，或把引用改到自己的位置。`K/scripts/task-order.py` 開頭的說明也引用第一份。
- 主控守則多了開工前跑 `task-order.py start`。Claude Code 的 `K/scripts/start_guard.py` 與 `K/scripts/herdr-watch-guard.py` 會擋沒有開工紀錄的派工。
- 腳本規則 `rules/script-rules.md` 改寫過：strict mode 改成固定三行開頭，每個檢查寫成 `條件 || die`。

守則文件要換掉的字樣和規則檔相同，見上一節。最容易漏的一處不在 `rules/`：`K/templates/background-task-README.md` 的「Codex 上線時的信任」一節寫著來源專案的名稱。

## 登記簿

`.background-task/` 用技能的範本建立，不要複製來源專案的。步驟在 `K/SKILL.md` 的「裝到新專案」一節。

- 範本在 `K/templates/`：說明檔、`fallback.conf`、`scope.conf`、`dnd.toml`、兩份排程的登記、兩份核心監控的登記。
- `fallback.conf` 是定時檢查的參數，新專案從範本 `K/templates/fallback.conf` 開始。來源專案現行的值在 `snapshot/repo/.background-task/fallback.conf`，和範本不同的地方：
  - 保險叫醒 `FALLBACK_INSURANCE`：範本是 `on`，來源關掉了。
  - `FALLBACK_WAKE_RUNNING_MIN`：範本是 30，來源是 55。
  - 來源多一個鍵 `FALLBACK_TOP_LIMIT=10`。來源另有一個打開工單檢查的鍵，通用版已經從這個檔拿掉，記在 `NOT-VERBATIM.tsv`。
  - 範本多三個 `FALLBACK_ALERT_` 開頭的鍵，以及 `PANE_AUTOCLOSE=1` 和等待程式的 `FALLBACK_WAKE_MIN_GAP_MIN`、`FALLBACK_KEEPWARM_MIN`。這兩個等待程式的鍵寫在 `fallback.conf` 不會讓等待程式啟動：`K/scripts/inbox.py` 的 `waiter_enabled()` 只讀 session 的 `scope.conf`。這是讀程式得到的，沒有執行驗證。叫醒的兩種做法見 `docs/07-harness-claude-code.md`。
- 每個鍵的意思在 `K/references/settings.md`。
- 登記簿底下的東西幾乎都不進版本控制。`.gitignore` 的寫法：

```
.background-task/*
!.background-task/README.md
!.background-task/fallback.conf
```

## Beads

- 初始化的參數、兩種模式與沒有人驗證過的地方，見 `docs/04-install-order.md` 的「P7 的細節」。這一步要停下來問人。預設是內嵌模式；伺服器模式屬於選用組「Beads 伺服器」，見 `docs/05-machine-linux.md` 的「Beads 的伺服器模式」。
- `.beads/` 底下的檔都由 `bd` 產生，只有下面的 `PRIME.md` 例外。快照裡的 `snapshot/repo/.beads/config.yaml` 與 `hooks/` 只用來對照，不要複製：設定檔帶著來源專案的同步遠端。
- 開工時帶入的工作脈絡放在 `./.beads/PRIME.md`，內容以 `rules/beads-prime.md` 為準，拿掉檔頭的註解。`bd prime` 讀到這個檔時用它取代預設的說明，記憶照樣接在後面，讀自 `bd prime --help`。Claude Code 的 SessionStart hook 執行 `bd prime --hook-json` 帶入它。這份內容指到 `./docs/agents/issue-tracker.md`，所以任務系統的守則要放在那個位置。
- 設定檔 `config.yaml` 裡來源專案用到的鍵只有五個：同步的遠端 `sync.remote`、自動匯出 `export.auto`、允許 git 操作 `no-git-ops`、事件日誌 `events-journal`、開工時帶入的記憶上限 `prime.max-memories`。其中 `export.auto` 這套流程一定要開，來源的值是 `true`，理由在 `docs/04-install-order.md` 的「P7 的細節」。記憶上限設成 1，是因為來源專案累積了三百多則記憶，全部帶入會超過 hook 的輸出上限；新專案一開始記憶很少，可以先不設，請交辦的人決定。用 `bd config set <鍵> <值>` 設定；這個命令的寫法讀自 `bd init --help` 裡的例子。
- 連線的模式、主機與通訊埠不在 `config.yaml`，在 `.beads/metadata.json`。
- 任務編號的前綴在初始化時決定，要和 `docs/11-adjustments.md` 第 3 節改的地方一致。
- git hook 由 `bd hooks install` 產生。來源專案在兩個 hook 的尾端手動加了幾段。通用版的 `snapshot/repo/.beads/hooks/pre-commit` 尾端留兩段，都是核心：`AGENTS.md` 或 `.codex/config.toml` 有改時跑 `codex-rules-limit.py`，以及跑 `guard-tests.py`。來源另外三段已經從通用版拿掉，記在 `NOT-VERBATIM.tsv`：多帳號共用時把檔案補成群組可讀，屬於選用組「多帳號共用」；`AGENTS.md` 與 `GEMINI.md` 一致的檢查，屬於選用組「agy」；以及一段來源專案自己的檢查。來源的 `post-merge` 尾端在合併後提醒重新產生 `GEMINI.md`，屬於選用組「agy」，通用版也拿掉了。新專案只加用得到的段落，重新產生 hook 之後再加一次。
- `bd setup` 會寫規則檔，也會寫兩個 harness 的 hook 設定與 Beads 技能。它動哪些檔、跑之前要留什麼副本，見 `docs/04-install-order.md` 的「`bd setup` 會動哪些檔」。

## 過程紀錄

這套流程規定每件任務的簡報、交件、審查與主控的決定都寫成檔案、跟著工作一起提交，位置是 `docs/records/<任務編號>/`。規則在 `rules/project-rules/2-workflow.md`。新專案先建好 `./docs/records/`。

## 設定完之後

照 `docs/04b-install-order-accounts-sessions.md` 繼續做帳號層的排程，再照 `docs/12-verify-checklist.md` 檢查。
