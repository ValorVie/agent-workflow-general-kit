# 已知問題

這些是來源專案現況就有的問題與陷阱，照原樣裝會一起帶過去。每一項寫現象、依據與安裝時該怎麼處理。第一版取快照前逐檔清查時列出，第二版對照 2026-12-08 的快照重新核對過；這一版對照來源提交 `90b16a6e`（2026-12-10）的通用版快照再核對一次，已經修掉的拿掉了。只在來源專案自己的流程或來源機器才成立的問題不列在這裡。這一份超過一個檔的大小上限，後半在 `docs/14b-known-issues-docs-unverified.md`。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 會讓保護靜靜失效的

### hook 自己壞掉時多半放行，而且不出聲

Claude Code 的 17 條專案 hook 裡有 15 條的命令結尾是 `|| :` 或 `2>/dev/null || :`，見 `snapshot/repo/.claude/settings.json`。少裝一個工具、路徑寫錯、Python 版本不對時，這 15 條守門全部失效，畫面上看不出來。

處理：裝完照 `docs/12b-verify-claude-code-hooks.md` 逐條確認每支 hook 真的有跑。

### 拿掉腳本卻留著 hook，可能每個動作都被擋

另外 2 條結尾沒有 `|| :`：`bd prime --hook-json` 與 `pane-commit-hook.py`。來源專案另外 3 條沒有 `|| :` 的 hook 屬於它自己的合併與部署流程，通用版的設定檔已經拿掉。

只刪掉腳本、沒有刪設定裡那一行時，Python 找不到檔案會以結束碼 2 結束，而 Claude Code 把 hook 的結束碼 2 當成擋下。`pane-commit-hook.py` 掛在 Bash 命令跑完之後，命令已經執行，擋不了；從程式推論，每個 Bash 命令之後模型都會多收到一段找不到檔案的錯誤。這一點沒有實測，逐條的說明在 `docs/07-harness-claude-code.md` 的「沒有 `|| :` 的 2 條」。

處理：不裝的腳本，連同 `.claude/settings.json` 裡呼叫它的 hook 一起刪。

### 寫死的任務編號前綴

來源專案的任務編號前綴寫死在工作流的五支程式、六個地方。沒有改的話，除了建工作樹會報「任務代號格式不正確」，其餘都沒有錯誤訊息：子代理對不到任務，主控每一則要人決定的回報都被擋一次，開工檢查認不得新專案的任務而直接放行。

位置是 `K/scripts/` 的 `agent-runs.py` 兩處（`claude_marker()`、`codex_marker()`）、`ask-card-guard.py` 的 `CARD`、`start_guard.py` 的 `TASK`、`worktree-create.py` 的 `main()`，以及行事曆同步這一組的 `beads-calendar-sync.py` 的 `short()`。每一處做什麼、怎麼改、測試要不要跟著改，寫在 `docs/11-adjustments.md` 的「任務編號的前綴」，這裡不重寫。

處理：逐處換成新專案的前綴。`tools/scan_hardcoded.py --list` 會逐筆列出前綴出現的位置。

### 決策卡的檢查不認 3 個字元的卡號

`K/scripts/ask-card-guard.py` 的 `CARD` 正規式要求前綴後面至少 4 個字元。來源專案的頂層任務編號有 3 個字元的，看起來是任務少的時候發的。來源專案現在發的卡號是 5 個字元，所以沒有碰到；新專案一開始的編號多半是 3 個字元，附了卡號還是每一則都被擋。後半句是推論。

處理：初始化 Beads 之後開一件測試任務看編號的長度，再改那個數字。位置在 `docs/11-adjustments.md` 的「任務編號的前綴」。

### 技能的說明寫「不用改程式」

`K/SKILL.md` 的「裝到新專案」一節寫「不用改程式；專案專屬的值都在兩個設定檔裡」。這句只對來源專案成立，原因與處理寫在 `docs/11-adjustments.md` 的「技能的說明寫「不用改程式」，不要照做」。

### 幾處程式用中文字判斷

〔選用：Discord 通知〕〔選用：排程與撈漏〕

勿擾模式與定時檢查有幾處拿中文字判斷代理寫的內容：事件回報那一行的格式、選項清單裡的「← 建議」、任務留言裡的「觸發」、驗收條件裡的「使用者確認」。使用者不用中文、把這些字翻譯掉之後，不會有任何錯誤訊息。最明顯的現象是 Discord 上的選項按鈕不見了；最不明顯的是勿擾模式下，要等使用者驗收的任務被當成代理可以自己結案。

處理：位置與建議的做法在 `docs/11-adjustments.md` 的「使用者不用中文時」。

### 排程單位裡的 `PATH` 是從互動 shell 整段複製的

〔選用：排程與撈漏〕〔選用：Discord 通知〕

來源機器上的單位檔帶著 `nvm` 的 `v26.10.0` 與 `cpython-3.14.2` 這類路徑，12/08 讀回時現役的版本已經是 Node `v26.12.1` 與 Python 3.14.6。舊目錄還在，所以現在能跑；工具升級後把舊目錄清掉，排程就會失敗。來源提交 `90b16a6e` 收的單位檔仍是這樣。

依據：`snapshot/home/.config/systemd/user/` 的 `herdr-dnd-bot.service` 與 `herdr-dnd-deliver.service` 兩種舊路徑都有；`herdr-lead-tick@.service` 的 Python 已經是 3.14.6，只有 Node 的路徑是舊的。

處理：不要複製這些單位檔，在新機器上重新產生；工具升級後也要重新產生一次。

### 取 GitHub App 權杖的工具沒有收

〔選用：排程與撈漏〕

來源專案取 GitHub App 權杖的腳本放在來源專案的 tools/github-app/ 目錄，通用版沒有收。通用版裡還呼叫它的是清理工作樹的 `K/scripts/worktree-sweep.py`，在 `app_token()`，而且只對來源專案的 GitHub 組織取權杖。

處理：要用清理工作樹時，新專案要有自己取權杖的方式，再換掉路徑與組織名稱。改法在 `docs/11b-adjustments-optional.md` 的「清理 worktree」。

## 三個 harness 不一樣的地方

### Codex 比 Claude Code 少七種守門

Codex 的專案 hook 只有兩類：帶入 Beads 的脈絡，以及登記代理的執行紀錄，11/28 之後沒有改過。下面七種只有 Claude Code 有：派工前確認有掛監看、開工檢查、決策卡的檢查、回覆語言的檢查、共用工作目錄的 git 守門、記憶索引守門，以及選用組「多個主控」的顧問聯絡守門。

依據：`snapshot/repo/.codex/hooks.json` 對照 `snapshot/repo/.claude/settings.json`；顧問聯絡守門在 `NOT-VERBATIM.tsv` 記的拿掉的 hook 裡。

處理：用 Codex 當主控時，這幾件事要靠規則與人工留意。逐項的補法，以及提交後關窗格、等待程式這些不算守門的差異，在 `docs/08-harness-codex.md` 的「比 Claude Code 少的」。

### agy 不當主控

〔選用：agy〕

12/04 之後，agy 經轉接程式執行 Claude Code 的專案 hook，登記程式也認得它，見 `K/scripts/agent-runs.py` 的 `main()`。仍然有三個缺口：

- 沒有 session 結束、子代理與壓縮對話的事件。
- 沒有 `Agent` 與 `SendMessage` 工具，派子代理時的開工檢查與顧問聯絡守門在 agy 沒有對象。
- 定時檢查預設不列 agy 的窗格，要改設定 `FALLBACK_AGENT_KINDS`。

幾條守門在 agy 上只確認會執行，沒有觸發測試。

處理：照來源的做法，agy 只當使用者的 session 或被派的工作代理。細節與實測紀錄在 `docs/09-harness-agy.md`。

### Codex 代理定義的模型名和角色設定不一致

`snapshot/repo/.codex/agents/` 的三個定義寫的是 `gpt-6-luna` 與 `gpt-6.1-sol`；`snapshot/repo/docs/agents/models.conf` 寫的執行角色是 `gpt-6.1-terra`，審查角色是 `gpt-6.2-sol`。來源專案的規則說模型只看 `models.conf`，所以代理定義那邊多半是沒跟著更新；這一點是推論。

處理：新專案以 `models.conf` 為準，代理定義改成一致。

## 叫醒的做法在換

〔選用：排程與撈漏〕

Claude Code 主控的叫醒，12/08 有兩種做法並存。單次叫醒鏈是已提交的設定在用的；等待程式 `K/scripts/inbox-wait.py` 從 12/07 起在一個主控試行，預定 12/10 讀回後才決定要不要拿掉單次叫醒鏈。到來源提交 `90b16a6e` 為止，已提交的設定仍然只有單次叫醒鏈。兩種做法見 `docs/07-harness-claude-code.md`。下面幾件照原樣裝會踩到：

- **啟動等待程式的兩條 hook 沒有提交。** 它們只在來源機器的工作目錄，快照裡沒有。要試行，照 `snapshot/repo/docs/records/acme-arch-4nkcl.1/trial-start-20261207.md` 自己加。
- **兩個設定鍵沒有說明。** `FALLBACK_WAKE_MIN_GAP_MIN`、`FALLBACK_KEEPWARM_MIN` 在技能的說明與 `rules/` 的守則都查不到，只在程式、範本與上面那份紀錄裡出現。
- **寫在範本裡不會啟用。** 技能範本 `K/templates/fallback.conf` 加了這兩個鍵。從程式看，等待程式要不要動只看 session 的 `scope.conf`，見 `K/scripts/inbox.py` 的 `waiter_enabled()`；`fallback.conf` 裡的值只在已經啟用之後提供數字，見同一支的 `conf()`。這一點沒有執行驗證。
- **正式手冊只寫單次叫醒鏈。** `rules/optional/scheduling/agent-lifecycle-wake.md` 與 `K/references/wake-and-cost.md` 沒有寫由 hook 啟動的等待程式；前者的「Claude 單次叫醒（S9 修訂）」一節把 `inbox-wait.py` 寫成手動掛的選用加速器。

處理：新專案先只裝單次叫醒鏈。要試等待程式時，鍵寫在 session 的 `scope.conf`，並把上面兩個鍵的用途補進自己的守則。

## 只有 Linux 能用的

排程只有 systemd 的使用者層級版本；Discord 機器人的憑證靠 `systemd-creds` 解密；另外有幾支腳本用了 Linux 才有的介面或 GNU 版的命令。Mac 上這些沒有對應的實作。

逐項的清單與處理方式在 `docs/06-machine-mac.md`。

## 文件大小

### 規則檔超過會被截斷的大小

來源專案的 `CLAUDE.md` 與 `AGENTS.md` 在來源提交 `90b16a6e` 各 34,819 bytes。agy 每個規則檔只讀前 24,000 bytes；來源用程式產生的 `GEMINI.md` 補上後段，agy 兩個檔一起讀就是全文，做法在 `docs/09-harness-agy.md` 的「規則檔」。Codex 讀規則檔的上限是 `.codex/config.toml` 的 `project_doc_max_bytes`，沒寫時是 32,768 bytes；來源設成 65536，並由 `tools/git-hooks/codex-rules-limit.py` 在提交前檢查，超過就擋下，到九成先提醒。

處理：新專案的規則檔要拆。這個 repo 的 `rules/project-rules/` 已經分成三份，組法在 `docs/10-project-setup.md`。

### 幾份原始文件很大

讀的時候要分段，不要假設一次讀得完。

| 檔 | 大小 |
|---|---:|
| `snapshot/repo/.agents/skills/herdr-bd-workflow/SKILL.md` | 42,488 bytes |
| 〔選用：Discord 通知〕同一個技能的 `references/dnd.md` | 38,781 bytes |
| 〔選用：Beads 伺服器〕`snapshot/repo/tools/beads-server/README.md` | 33,872 bytes |

### 規則檔裡有兩段內容重複的 Beads 說明

`rules/project-rules/3-beads-generated.md` 的兩段都是 `bd setup` 產生的，內容大半相同。這是產生器的行為，不要手動合併，下次產生又會回來。

來源專案規則檔裡的這兩段已經是舊版：12/08 在來源專案執行 `bd setup claude --check` 與 `bd setup codex --check`，兩個都回報規則檔的段落「已安裝但過期」。新專案不要手抄這兩段，讓 `bd setup` 產生現行的版本。

〔選用：OpenViking 記憶〕來源的這兩段裡各有一句「記憶寫三處」，提到 OpenViking。那不是 `bd` 的預設文字，是來源專案加進產生器區塊裡的；通用版的 `rules/project-rules/3-beads-generated.md` 已經把這一句改成寫兩處。新專案重新產生這兩段時多半不會有這一句；手動加回去之後再跑 `bd setup` 會不會被蓋掉，沒有驗證。處理方式在 `docs/03-components.md` 的「沒有 OpenViking 時」。

## 註解與文件已經過期

下面這些檔寫著「尚未安裝」或「候選」，實際上來源機器已經裝好並啟用。照字面讀會誤以為不用裝。「實際」一欄是 12/08 在來源機器讀回的。

| 檔 | 寫的 | 實際 |
|---|---|---|
| 〔選用：Beads 伺服器〕`snapshot/home/.config/systemd/user/acme-beads-server.service` 開頭的註解 | 草稿，尚未安裝或啟用 | 已啟用、在跑 |
| 〔選用：排程與撈漏〕`snapshot/repo/tools/beads-jsonl-commit/README.md` 開頭的說明 | 候選工具，不安裝 | 排程已啟用 |
| 〔選用：排程與撈漏〕`snapshot/repo/tools/agent-runs-retention/README.md` 開頭的說明 | 尚未安裝 | 排程單位已存在 |
| 〔選用：Beads 伺服器〕`snapshot/repo/tools/beads-server/README.md` 的「操作身分與前置條件」 | `bd` 1.3.1 | 現役是 1.3.4 |

## 程式在、排程沒有裝的

〔選用：排程與撈漏〕

這一項是一週的試點，登記的到期日過了之後就停了，來源專案還沒決定要不要繼續。

| 能力 | 程式 | 現況 |
|---|---|---|
| 決策卡被回答後，叫醒負責的主控 | `snapshot/repo/tools/lead-monitors/human_answers.py` | 沒有登記、沒有排程；登記範本 `snapshot/repo/tools/lead-monitors/monitors/human-answers.md` 的到期日是 2026-11-12 |

處理：能力清單裡這一項標成「選用」。要用的話照監看框架的方式登記，並自己定到期日。

## 連動的地方

- 〔選用：排程與撈漏〕**每日清單一定會呼叫清理 worktree 的檢查。** 沒有把 `worktree-sweep.py` 的設定處理好，每日清單會多一行失敗的警告。見 `docs/11b-adjustments-optional.md` 的「清理 worktree」。
- **自測用寫死的值當樣本。** `selftest-all.py` 的 `MUTANTS`（故意改壞的測試）有兩列引用 `dnd.py` 裡含時區與帳號名的原文行。改了那兩處，樣本要一起改。
- 〔選用：排程與撈漏〕**安裝排程時會檢查四個工具都在。** `K/scripts/schedule-install.py` 的 `main()` 檢查 `uv`、`herdr`、`bd`、`codex`；只用 Claude Code 的機器也要裝 `codex`，否則安裝會停。
- **`post-merge` 尾端的 `GEMINI.md` 提醒只在啟用 agy 時加回。** 來源的 `.beads/hooks/post-merge` 尾端每次合併都跑 `tools/git-hooks/agy-rules-tail.py`。通用版的 `pre-commit` 與 `post-merge` 都拿掉了 agy 那一段，記在 `NOT-VERBATIM.tsv`。留著的話，目標專案有這支程式而沒有 `GEMINI.md` 時，它算出來該有的 `GEMINI.md` 至少有兩行檔頭，和不存在的檔對不上，所以每次合併都印「AGENTS.md 與 GEMINI.md 對不上」；沒有放這支程式時，`uv` 找不到檔案的錯誤一樣會印出來。兩種都只提醒、不擋。這是讀程式得到的，沒有實測。

## 一個帳號只能替一個專案裝排程

〔選用：排程與撈漏〕

排程單位的名稱是固定的，內容卻寫著專案的路徑，安裝程式又不覆蓋已經存在的單位。同一個帳號替第二個專案安裝時會停下來。Beads 伺服器的單位名稱與通訊埠、Discord 的憑證檔也都是每個帳號只有一份。說明與依據在 `docs/04-install-order.md` 的「一個帳號只能替一個專案裝排程」；這是從程式讀出來的，沒有實測。

## Beads 的初始化沒有人驗證過

新專案怎麼初始化 Beads、直接用伺服器模式行不行，來源沒有留下步驟，也沒有人試過。這是安裝時最可能卡住的一步。讀得到的參數與建議的做法在 `docs/04-install-order.md` 的「P7 的細節：Beads」。

為了往下走而複製快照裡的 `.beads/config.yaml` 是最危險的捷徑：它的同步遠端 `sync.remote` 指向來源專案的 GitHub repo。

〔選用：Beads 伺服器〕用伺服器模式時，`bd init` 和伺服器誰先誰後也沒有答案。來源的伺服器由排程單位啟動，資料放在專案的 `.beads/dolt`，而這個目錄要等 `bd init` 才有。同一個帳號帶第二個專案、又要伺服器模式時，這是第一個會卡住的地方。

`bd init` 預設就會安裝 git hook、產生規則檔與兩個 harness 的設定，不必等到 `bd setup`。副本要在 `bd init` 之前留。

`bd setup` 和複製進來的檔怎麼並存，同樣沒有人驗證過。它會寫規則檔、兩個 harness 的 hook 設定與 Beads 技能，而快照裡這幾樣已經帶著 Beads 的內容。讀得到的事實與跑之前要留的副本，在同一份說明的「`bd setup` 會動哪些檔」。

## 其他已知問題

原始文件互相矛盾的地方、引用到沒有收的檔、自測的參考結果與這次同步沒有驗證的，寫在 `docs/14b-known-issues-docs-unverified.md`。
