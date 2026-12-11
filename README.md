# agent-workflow-general-kit

這個 repo 收的是一套「一個人帶多個 AI 代理工作」的做法：流程、設定、腳本與說明。它寫的是裝好之後該有的樣子，以及怎麼在新機器、新專案裝出同樣的能力。內容取自一個實際在用的專案，拿掉了那個專案自己的業務規範，可以當任何類型 repo 的底。

這套做法背後的概念寫在 `docs/00-core-concepts.md`，和用哪一種工具無關。這個 repo 的工具是那些概念的一種做法：現有的工具守得住同樣的概念時，不必換成這裡的；`docs/00b-core-concepts-this-repo.md` 列出這個 repo 用什麼守住每一項、換工具時要守住什麼。

讀這個 repo 的主要是 AI 代理。人把 repo 交給代理，代理照說明安裝並調整設定。這裡沒有一鍵安裝的腳本：每個目標環境不一樣，由代理讀完之後照目標環境動手。

## 現在的狀態

2026-12-10 開始發布；每次同步改了什麼寫在 `CHANGELOG.md`。還沒有在乾淨的機器上實際裝過。

- 內容對到來源專案的哪一個提交、什麼時候同步的，寫在 `SOURCE.md`。
- 分成核心與選用。核心不用問就裝；選用分 11 組，安裝的代理一組問使用者一次，要才啟用。清單在下面「核心」與「選用組」兩節。
- 來源專案自己的流程不在這裡，例如客服工單、合併與部署。它們在另一個 repo `agent-workflow-kit`，疊在這個 repo 上面；只要這套做法、不要來源專案的流程時，不需要那個 repo。
- 腳本與設定是原樣收的，裡面寫死了來源機器的路徑、帳號與主機名。裝到別處之前一定要調，做法在 `docs/11-adjustments.md`；逐筆的清單用 `tools/scan_hardcoded.py --list` 當場列出。
- 規則檔不放來源使用者的原話，只留「使用者 日期」，表示那條是哪一天定的。給別人用時怎麼處理，見 `docs/10-project-setup.md` 的「規則裡要換掉的內容」。
- 支援的系統是 Linux 與 Mac。排程只有 Linux 的 systemd 版本，Mac 的缺口寫在 `docs/06-machine-mac.md`。
- 三個 harness 的完成度不同。harness 指的是執行代理的命令列工具，這裡是 Claude Code、Codex 與 agy。Claude Code 最完整；Codex 少好幾種守門；agy 是選用組，經轉接程式執行 Claude Code 的 hook，只當工作代理，不當主控。
- 來源的做法是 Claude Code 當主控、Codex 當執行與審查的代理。派工守門只准 Herdr 開 Codex 的代理，所以 Codex 算核心。沒有 Codex 時要改哪兩處寫在 `docs/08-harness-codex.md` 的「不用 Codex 時」，那個改法沒有人驗證過。

這個 repo 是公開的，來源專案的名稱在整個 repo 都換成了假名，內容與檔名、路徑都換。換的是這幾類名稱：品牌、公司的 GitHub 組織、主機與帳號、專案與 repo、內部代號、位址。品牌寫成 `acme`（大寫 `ACME`），公司的 GitHub 組織寫成 `EXAMPLEORG`，兩個帳號名寫成 `execuser` 與 `repo_owner_acct`，位址換成保留給文件用的位址。所以這裡看到的 `acme-arch` 是來源專案、`acme-arch-` 是它的任務編號前綴、`ACME 層` 是疊在通用版上面的來源專案那一層。假名在程式、測試與說明裡寫法一致，各類的假名與要換成什麼，照 `docs/11-adjustments.md` 的「1. 新專案要先決定的值」去找、去換就可以。`snapshot/repo/` 的檔因此不和來源逐位元組相同：差別只有這些名字，核對時要帶替換表，替換表放在來源專案、不在這裡。

## 讀的順序

要安裝的代理照這個順序讀。每份文件都在 24,000 bytes 以內；超過的拆成帶 `b` 的第二份。

| 順序 | 文件 | 內容 |
|---|---|---|
| 1 | `AGENTS.md` | 在這個 repo 裡工作的規則 |
| 2 | `docs/00-core-concepts.md` | 這套工作流背後的 12 項概念，和工具無關 |
| 3 | `docs/01-overview.md`、`docs/00b-core-concepts-this-repo.md` | 這套工作流是什麼、名詞、repo 的地圖；第二份接著寫這個 repo 用什麼守住每一項概念、給不了哪幾項 |
| 4 | `docs/16-outside-the-harness.md` | 總清單：工作流要 harness 提供什麼、harness 以外有哪幾層、每一層怎麼處理 |
| 5 | `docs/02-capabilities.md` | 能力清單：每項能力靠哪些元件、少了會怎樣 |
| 6 | `docs/03-components.md` | 要裝的工具與版本、要人先準備的東西 |
| 7 | `docs/optional/README.md` | 11 個選用組的總表；使用者要哪一組，再讀那一組的 `docs/optional/<目錄名>.md` |
| 8 | `docs/04-install-order.md`、`docs/04b-install-order-accounts-sessions.md` | 安裝順序；第二份是帳號層的排程與每個 session 要做的事 |
| 9 | `docs/05-machine-linux.md` 或 `docs/06-machine-mac.md` | 機器層怎麼裝 |
| 10 | `docs/07-harness-claude-code.md`、`docs/08-harness-codex.md`、`docs/09-harness-agy.md` | 用到哪個 harness 就讀哪一份。三種都不是的，讀 `docs/21-harness-contract.md`：腳本和 harness 之間交換什麼、第四種 harness 怎麼接 |
| 11 | `docs/10-project-setup.md` | 新專案要放哪些檔、規則檔怎麼組、`rules/` 的檔放回新專案時叫什麼 |
| 12 | `docs/11-adjustments.md`、`docs/11b-adjustments-optional.md` | 寫死的值怎麼調；第二份是選用組的 |
| 13 | `docs/12-verify-checklist.md`、`docs/12b-verify-claude-code-hooks.md` | 裝完怎麼檢查；第二份是 Claude Code 的 hook |

兩份講來源機器，用來決定新環境要不要有對應的東西：`docs/18-machine-records.md` 是來源機器上只記錄、沒有收原檔的設定；`docs/19-worktree-cleanup.md` 是清理舊工作樹的排程，屬於選用組「排程與撈漏」。

另外幾份是參考：`docs/13-not-included.md` 列出沒有收的東西與理由；`docs/14-known-issues.md` 列出已知問題與處理方式，`docs/14b-known-issues-docs-unverified.md` 列出文件的狀態、自測的參考結果與這次沒有驗證的事；`docs/15-glossary.md` 是名詞表；`addbacks/README.md` 說明啟用選用組時要加回哪幾段。

安裝前至少把 `docs/14-known-issues.md` 的前兩節讀過。那裡列的幾件事照原樣裝不會報錯，但保護不會動作。

## 核心

核心是這個 repo 的流程的主體，拿掉任何一項，流程就不成立。流程背後的概念在 `docs/00-core-concepts.md`，不用這裡的工具時要守住什麼在 `docs/00b-core-concepts-this-repo.md`。每一項靠哪些檔，在 `docs/02-capabilities.md` 的「核心」與 `INDEX.tsv` 裡 `dest` 是「通用核心」的列。

- **開工前確認契約。** 需要追蹤的工作先寫成任務契約，使用者確認之後才動手；確認紀錄寫在任務上。機器擋的是另一件事：沒有開工紀錄的派工，開工檢查看的是任務順序與線別，不看契約有沒有確認。契約確認靠規則；啟用選用組「排程與撈漏」時，定時檢查會列出標了可開工、卻沒有確認紀錄的任務，只警告、不擋。
- **每件工作留紀錄。** 簡報、交件報告、審查與主控的決定都寫進目標專案的紀錄目錄，跟工作一起提交。
- **任務系統。** 用 Beads 管任務；未結案的任務只有六種狀態，等人的事當下就標記；任務有線別、順序與開工檢查。
- **主控派工。** 主控負責範圍、派工、整合與終審；執行與審查交給別的代理，用 Herdr 開窗格、掛背景監看。
- **輕、中、重分級與審查。** 分級決定形式與審查的上限；模型與推理強度只寫在一個設定檔。
- **決策卡與事件回報。** 要使用者決定的事開成卡，附選項與建議；回報用固定的一行格式。
- **守門與自測。** 回覆語言、決策卡、派工監看、開工檢查、共用工作目錄的 git 操作各有 hook；每支守門有自測，提交前會跑。
- **寫作與腳本規則。** 專案規則檔的素材、腳本規則、審查範本、工程用詞。

## 選用組

每一組一行，這張表是選用組的總表。安裝的代理逐組問使用者要不要啟用，一組問一次。細節在 `docs/optional/<目錄名>.md`，固定六節：多了什麼能力、要另外準備什麼、安裝前要問使用者什麼、用到哪些檔與設定、啟用後怎麼確認、已知的限制。

選用指的是要不要啟用。主控工作流技能的目錄整個隨核心放，選用組的程式檔也在裡面，核心的程式會 import 其中幾支。不啟用的組不裝排程、不寫那一組的設定檔、不啟動機器人、不把那一組的 hook 掛進設定檔。

| 選用組 | 目錄名 | 多了什麼 | 要另外準備 |
|---|---|---|---|
| 排程與撈漏 | `scheduling` | 每 30 分鐘的定時檢查、每天兩份清單、主控叫醒、監看框架與告警、清理工作樹、執行紀錄封存、Beads 匯出檔每天提交 | systemd，只有 Linux 有。一個帳號只能替一個專案裝排程 |
| Discord 通知 | `discord` | 三種通知模式、勿擾、決策從手機回答、告警轉 Discord | Discord 的機器人、伺服器與頻道 |
| 多個主控 | `multi-lead` | 角色表與名稱表、主控之間互動、顧問聯絡守門、重啟前各主控存檔 | 不用；只有一個主控時用不到 |
| 多帳號共用 | `shared-accounts` | 提交前補群組可讀、別的帳號經 sudo 執行 `bd`、任務系統規定的最後兩節 | 不用；兩個帳號共用同一個專案時才要 |
| Beads 伺服器 | `beads-server` | Beads 的伺服器模式 | Dolt |
| 行事曆同步 | `calendar-sync` | 有日期的任務同步到 Google 行事曆 | `gws` 與 Google 登入 |
| OpenViking 記憶 | `openviking` | 記憶的第三處、技能目錄同步到 OpenViking | OpenViking |
| agy | `agy` | 第三種 harness，只當工作代理 | agy |
| 任務總覽 | `overview-tui` | 啟動 beads-lens | beads-lens，另一個 repo |
| 文件檢查器 | `doc-checker` | ASD-STE100 本機檢查 | 標準 PDF 與檢查器 |
| 其他代理工具 | `agent-delegate` | 委派給另一個代理工具 | 來源查不到這個工具 |

規則檔裡屬於選用組的內容有兩種放法：整節屬於選用組的，拆成 `rules/optional/<目錄名>/` 底下的檔；嵌在一節裡的單一條留在原處，開頭標 `〔選用：<組名>〕`。說明文件裡屬於選用組的節，在標題下一行標同樣的記號；表格的列與清單的項標在開頭。沒有啟用那一組時，標了記號的條不放進目標專案的規則，標了記號的步驟不做。

通用版的快照為了讓核心單獨能用，從幾個檔拿掉了屬於選用組的段落。啟用 `shared-accounts`、`agy`、`multi-lead` 三組時要加回，原樣與做法在 `addbacks/README.md`。

## 安裝紀錄

安裝的代理裝完之後，在目標專案留一個紀錄檔 `./docs/agents/workflow-kit-install.md`。之後更新時靠它知道裝的是哪一版、啟用了什麼。格式是一張表加一段：

```markdown
# 工作流安裝紀錄

| 項目 | 值 |
|---|---|
| 通用版的來源提交 | `<SOURCE.md 的來源提交，40 個字元>` |
| 來源專案那一層的來源提交 | `<那個 repo 的 SOURCE.md 的來源提交>`；沒有用就寫「沒有」 |
| 安裝或上次更新的日期 | <YYYY-MM-DD> |
| 啟用的選用組 | <目錄名，逗號分隔>；沒有就寫「沒有」 |
| 主控的 harness | <claude-code 或 codex> |

## 沒有照說明做的地方

- <哪一步、實際怎麼做、為什麼>；沒有就寫「沒有」
```

## 更新已經裝過的環境

1. 讀目標專案的 `./docs/agents/workflow-kit-install.md`，取得上次的來源提交與啟用的選用組。
2. 讀這個 repo 的 `CHANGELOG.md`。來源提交就是版本：從上次的來源提交之後的每一筆，照「已經照這個 kit 裝過的環境要做的事」逐筆做。只做核心與已啟用的選用組的條目。
3. 條目寫到的檔，拿這個 repo 現在的內容和目標專案比對再改。目標專案自己改過的地方不要蓋掉；拿不準的列給交辦的人。
4. 照 `docs/12-verify-checklist.md` 檢查受影響的部分，然後更新安裝紀錄。

## 最容易裝錯的七個地方

這七處是沒有背景的代理讀完之後，最可能做錯而且看不出來的。它們來自來源專案前兩版的三輪試讀。

1. **程式裡寫死的值。** 任務編號的前綴寫在程式裡，技能自己的說明卻寫「不用改程式」。決策卡的檢查另外寫死了卡號至少 4 個字元，新專案一開始的編號多半只有 3 個。兩處不改都不會報錯。見 `docs/11-adjustments.md` 的「3. 要改程式或連動好幾個檔的」。
2. **Beads 的初始化。** 來源沒有留下步驟，也沒有人驗證過；用伺服器模式時，初始化和伺服器誰先誰後也沒有答案。不要為了往下走而複製快照裡的 Beads 設定檔。見 `docs/04-install-order.md` 的「P7 的細節：Beads」。
3. **產生器會回頭改檔。** `bd init` 與 `bd setup` 會寫規則檔與兩個 harness 的 hook 設定，和複製進來的檔怎麼並存沒有人驗證過。所以副本在 `bd init` 之前留，規則檔排在 Beads 之後才組。見同一節。
4. **規則檔裡來源使用者的批准、同意與出處。** `rules/` 的每一句都是來源專案的使用者對來源專案說的。常設批准與同意新專案不能沿用；「使用者 日期」這類出處在同一位使用者自己用時照留。原則與最容易漏的幾處在 `docs/10-project-setup.md` 的「規則裡要換掉的內容」。
5. **Claude Code 看不到技能。** 技能放好之後還要建連結，連結沒有收。見 `docs/07-harness-claude-code.md` 的「讓 Claude Code 看得到技能」。
6. **使用者不用中文。** 有幾處程式拿中文字判斷代理寫的內容。把事件回報的格式翻譯掉之後，Discord 上的選項按鈕會不見，而且不報錯。見 `docs/11-adjustments.md` 的「使用者不用中文時」。
7. **同一個帳號帶第二個專案。** 排程單位的名稱是固定的，一個帳號只能替一個專案裝。交辦的人有這個打算時，一開始就告訴他。見 `docs/04-install-order.md` 的「一個帳號只能替一個專案裝排程」。

另外一件是分成核心與選用之後才有的：**主控怎麼被叫醒還沒有定案。** 來源專案正在試行新做法，新舊並存，試行用的兩條 hook 不在快照的設定檔裡。見 `docs/07-harness-claude-code.md` 的「叫醒」。

## 目錄

| 路徑 | 內容 | 可以手改嗎 |
|---|---|---|
| `docs/` | 說明文件；`docs/optional/` 是每個選用組的入口 | 可以 |
| `rules/` | 規則檔在目標專案該有的內容，從來源的原文刪改；選用組整節的規則在 `rules/optional/<目錄名>/` | 來源的規則有變才改，做法在來源專案的技能 `workflow-kit-sync` |
| `rules/SECTIONS.tsv` | 來源規則文件每一節的去處與它在 kit 裡的檔 | 同步時維護 |
| `rules/habits/` | 記憶裡的做法：來源專案只寫在記憶裡、規則沒有條文的 174 條，分 10 個主題，不每輪載入；怎麼放進目標專案寫在它的 `README.md`。選用組的在 `rules/optional/<目錄名>/habits.md` | 可以；來源的記憶有變時同步維護 |
| `snapshot/repo/` | 來源的程式、設定、範本、測試，保留來源的相對路徑 | 不行，同步時從來源提交重新導出 |
| `snapshot/home/` | 來源機器家目錄裡的排程單位檔與設定，只用來對照，安裝時不複製 | 不行，來源機器上的檔有變才換 |
| `addbacks/` | 啟用選用組時要加回的段落，存成 patch | 同步時維護 |
| `tools/` | 檢查工具與它們的設定；來源專案那一層的 repo 也用這裡的 | 可以 |
| `INDEX.tsv` | 每個項目的去處與理由 | 同步時維護 |
| `NOT-VERBATIM.tsv` | `snapshot/` 裡和來源不同的檔，各列一行 | 同步時維護 |
| `CHANGELOG.md` | 每次同步改了什麼、裝過的環境要做什麼 | 同步時維護 |
| `SOURCE.md` | 內容對到來源專案的哪個提交 | 同步時維護 |

## 相依的東西

下面這些不在這個 repo 裡，安裝時另外取得。來源與裝法在 `docs/03-components.md`。

- 至少一種 harness。來源用 Claude Code 當主控、Codex 當工作代理；不用 Codex 的機器，裝選用組「排程與撈漏」時也要有 `codex` 這個命令，不然排程安裝會停住，見 `docs/03-components.md`。
- 四個核心元件：Beads 管任務，Herdr 管終端分頁與代理狀態，Claude Code 與 Codex 是代理本身，見 `docs/01-overview.md` 的「核心工具與記憶」。沒有 Beads 或 Herdr，這個 repo 的流程不能照原樣運作；沒有 Codex 時要改的地方見 `docs/08-harness-codex.md` 的「不用 Codex 時」。要改用別的工具時，先讀 `docs/00b-core-concepts-this-repo.md` 的對照表，要守住的是最後一欄；`snapshot/` 的程式是照這四個工具寫的，換了多半要自己重做。
- 技能的分發工具 ai-dev，以及它分發的技能庫。
- 專案層的第三方技能：來源裝了 48 個，列在 `snapshot/repo/skills-lock.json`。流程文件提到的只有 8 個，名單在 `docs/13-not-included.md`；其餘由使用者在新專案自己挑。
- 選用組各自要準備的東西，見上面的表與 `docs/optional/`。

## 檢查這個 repo 本身

```bash
uv run --python 3.14 --no-project python tools/kit_check.py verify --source <來源專案的路徑>
uv run --python 3.14 --no-project python tools/check_doc_refs.py
```

第一支檢查：快照的每個檔都有 `INDEX.tsv` 的列涵蓋、和來源提交逐位元組相同或列在 `NOT-VERBATIM.tsv`、說明文件沒有超過 24,000 bytes、沒有用行號引用，以及敏感值。它要讀來源專案的 git 紀錄，所以只能在有來源專案的機器上跑；來源專案那一層的 repo 放在旁邊時一起檢查。第二支檢查說明文件裡用反引號引用的路徑是否存在，不需要來源專案。
