# 已知問題：文件、引用與沒有驗證的

這一份是 `docs/14-known-issues.md` 的後半。內容從來源提交 `90b16a6e` 的通用版快照寫起，之後每次同步只改有變的段落；寫「這一版」的地方指 `SOURCE.md` 記的那個提交。

`K/` 代表 `snapshot/repo/.agents/skills/herdr-bd-workflow/`。

## 原始文件互相矛盾的地方

快照是原樣收的，下面這些矛盾都還在。每一項寫了以哪一邊為準。

| 主題 | 一邊 | 另一邊 | 以哪邊為準 |
|---|---|---|---|
| 〔選用：排程與撈漏〕保險叫醒的間隔 | 設定檔的範本、設定說明、程式的預設值都是 4 小時 | `rules/optional/scheduling/agent-lifecycle-wake.md` 與 `K/templates/` 的三份範本 `herdr-daily-digest.md`、`herdr-fallback-check.md`、`background-task-README.md` 寫兩小時 | 設定檔。來源專案現行的設定把保險叫醒關掉了 |
| 〔選用：排程與撈漏〕Codex 的 crontab 備援 | 備援只排每天 09:00 的清單 | 正式的排程是 09:00 與 16:00 | 兩邊都是實際的行為；備援少一次 |
| 〔選用：Discord 通知〕勿擾模式範本裡的本機主機名 | 範本寫的是來源機器的舊名字 | 設定說明寫主機改名後要同步改 | 換成新機器的主機名 |
| 登記簿哪些檔進版本控制 | 技能文件一處寫只有說明檔與 `fallback.conf` | 同一份文件另一處寫等合併的 PR 清單也進 | 兩個都對，後者是後來加的 |
| 〔選用：Discord 通知〕勿擾模式的說明檔 | 開頭寫「待審查與實機驗證，不代表已安裝」 | 來源機器已經裝了那三個排程單位 | 已經在用 |
| Codex 子代理的任務標記 | `K/references/harness.md` 寫用子代理的名稱（`task_name`） | 程式解析的是子代理路徑裡以 `lr_` 開頭的那一段，見 `K/scripts/agent-runs.py` 的 `codex_marker()` | 程式 |
| 換班要不要寫交接文件 | 主控守則寫換班不另外寫，狀態都在任務系統 | 〔選用：多個主控〕重啟前存檔的技能要寫一份交接檔 | 兩種情境不同：換班不寫，重啟前寫 |
| 〔選用：多帳號共用〕擁有者帳號的 `~/.local/bin/bd` | 任務系統的守則寫任何帳號都不能留實體檔，見 `rules/optional/shared-accounts/issue-tracker-accounts.md` | 轉接腳本要呼叫的實體檔就在那裡 | 轉接腳本 |
| 〔選用：排程與撈漏〕連到「Claude 單次叫醒」那一節的連結 | `K/SKILL.md` 的「Claude 單次叫醒」一節裡的連結寫 `agent-lifecycle.md#claude-單次叫醒` | 那一節的標題是「Claude 單次叫醒（S9 修訂）」，現在在 `rules/optional/scheduling/agent-lifecycle-wake.md`，照標題算出來的錨點對不上 | 標題。這個連結在來源專案就是斷的；「S9」是來源一份設計稿裡的編號，設計稿沒有收 |

## 引用到沒有收的檔

快照裡的程式、設定與技能說明提到下面這些路徑，但它們沒有收進來。讀到時不要去找。清單由這個命令列出，在通用版的根目錄執行：

```bash
uv run --python 3.14 --no-project python tools/scan_missing_refs.py
```

這一版快照的結果是 38 個路徑：

| 被引用的路徑 | 個數 | 誰引用它 | 為什麼沒有收 |
|---|---:|---|---|
| `.background-task/` 底下的檔與目錄 | 20 | 技能的說明、腳本與範本，以及 `.claude/hooks/shared-git-guard.py` | 登記簿在執行時產生的檔與目錄。通用版的登記簿只收了 `fallback.conf`，說明檔的範本是 `K/templates/background-task-README.md`。其中 `pr-merge-queue.md` 與 `pr-merged` 是來源專案合併流程的資料 |
| `.beads/` 底下的 `issues.jsonl`、`events.jsonl`、`.env`、`dolt`、`redirect` | 5 | 技能的說明等 12 個檔、`.beads/config.yaml`、Beads 伺服器的說明檔 | Beads 執行時的資料與伺服器模式才有的檔，由 `bd` 自己產生 |
| 來源專案 docs/agents/ 底下的 5 份守則文件 | 5 | 技能的說明、`lead-restart-broadcast` 技能等 | 有收，但放在 `rules/`，對照表在 `docs/10-project-setup.md` |
| `.claude/projects`、`.claude/sessions` | 2 | `K/scripts/dnd.py` 等、顧問聯絡守門 | Claude Code 在家目錄 `~/.claude/` 底下的資料 |
| `.claude/settings.local.json` | 1 | agy 的轉接程式 | 每個人自己的本機設定 |
| `.codex/memories/extensions/ad_hoc/notes` | 1 | `K/scripts/dnd.py` | Codex 在家目錄的記憶資料 |
| 來源專案的 tools/git-hooks/operator-login-check.py | 1 | `K/scripts/ask-card-guard.py`、`K/scripts/ask.py` | 來源專案自己的命令單檢查。這兩支找不到它時放行：`ask.py` 開執行卡時印「警告：operator-login-check 無法執行，放行」；`ask-card-guard.py` 的警告被 hook 設定裡的 `2>/dev/null` 丟掉 |
| 來源專案 tools/github-app/ 目錄裡取權杖的腳本 | 1 | `K/scripts/worktree-sweep.py` | 見 `docs/14-known-issues.md` 的「取 GitHub App 權杖的工具沒有收」 |
| 來源專案的 tools/log-watch/watch.sh | 1 | `K/templates/background-task-README.md` | 範本裡當例子的來源專案工具 |
| `scripts/herdr-agents-status.sh` | 1 | `snapshot/repo/.background-task/fallback.conf` 開頭的註解 | 寫的是技能目錄裡的相對路徑，檔案在 `K/scripts/herdr-agents-status.sh`；掃描工具把它當成專案根目錄的路徑 |

掃描工具只認得幾個固定目錄開頭的路徑，也不掃 `rules/`。下面這些是它列不出來、讀說明與規則時會碰到的：

| 被引用的檔 | 誰引用它 | 為什麼沒有收 |
|---|---|---|
| 〔選用：Beads 伺服器〕來源專案的 tools/beads-server/switch.py、rollback.py | Beads 伺服器的說明檔 | 一次性的切換工具 |
| 來源專案的一份手冊 | `K/references/decision-cards.md` | 來源專案自己的手冊 |
| 〔選用：Discord 通知〕來源專案的 docs/plans/agents-dnd-mode/design.md | `K/references/dnd.md` 有一個指到它的連結，另有兩處寫「設計第 N 節」 | 來源專案的設計稿；要用的做法已經寫在 `K/references/dnd.md` 本身 |
| 技能 `custom-skills-doc-writer` | `rules/project-rules/1-general.md` 的「文件寫作」 | 不是主控工作流的一部分。它是家目錄層級的技能，來源列在 `snapshot/home/.agents/.skill-lock.json`，要用就照那份清單裝 |
| 來源專案一份紀錄目錄裡的合併腳本 `merge.sh` | `snapshot/repo/.claude/hooks/shared-git-guard.py` 的 `main()`：擋下共用工作目錄的 `git merge` 或 `rebase` 時，訊息寫「合併請參考」這支腳本 | 來源專案自己的合併做法。新專案把訊息裡那一句改成自己的合併做法，或拿掉那一句 |
| 設計稿同一個目錄裡的訪談、研究、事實整理、分析程式與上一份提案 | `snapshot/repo/docs/records/` 底下三份設計稿開頭的依據與內文的連結（任務順序、線別與開工檢查、叫醒的混合做法） | 來源專案的工作紀錄，留在來源專案 |

〔選用：排程與撈漏〕另外，監看框架的說明檔在來源專案那一層，通用版沒有收；它列的監看除了 `human-answers`，都是來源專案自己的。

## 其他要知道的

- **自測的測試資料比現役的版本舊。** 資料取自 Claude Code 2.1.304 與 Codex 0.163.0，見 `K/scripts/tests/fixtures/README.md` 的「固定事件來源」；來源機器 12/08 是 2.1.339 與 0.174.0。harness 改了 hook 的輸入格式時，自測不會發現。
- **技能分發工具可能改到專案的 hook 設定。** `snapshot/repo/.ai-dev-project.yaml` 把 `.claude` 與 `.codex` 列為它管理的目錄。同步時會不會覆寫 hook 設定，來源沒有寫。
- **同一支登記程式在兩個 harness 的時限不同。** Claude Code 給 30 秒，Codex 給 2 秒。Codex 上任務多的時候比較容易逾時而沒有登記；這是推論。

## 多個帳號共用時的提醒

〔選用：多帳號共用〕

`bd` 每次執行都會警告登記目錄 `.beads/` 的權限是 0770、建議改成 0700。兩個帳號共用同一個專案目錄時，不要照這個建議做，會讓另一個帳號讀不到。`snapshot/repo/tools/shims/bd` 會濾掉這條警告。單帳號的機器照 `bd` 的建議即可。

來源機器的擁有者帳號跑 `bd` 時仍會印出這條警告：它的 `PATH` 把真正的 `bd` 所在的 `~/.local/bin` 排在轉接腳本的目錄前面，跑到的是實體檔。功能上沒有差別，因為轉接腳本對擁有者本來就直接跑實體檔。新機器想讓擁有者也看不到警告，把轉接腳本的目錄排到前面。

來源的規則檔有一條「任何代理都不得改 `.beads` 的權限，也不得照工具的 0700 建議修正」，在 `rules/project-rules/2-workflow.md` 的「工作流覆寫」。那一條是為了兩個帳號共用寫的。單帳號的專案組規則檔時把它拿掉，否則規則和 `bd` 的建議互相矛盾，代理不知道該聽誰的。

## 自測的參考結果

核心裝完的驗收是整套自測，不挑 `--suite`：

```bash
uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/tests/selftest-all.py
```

判定不看結束碼。看結尾三行的數字與名單：在來源快照 `90b16a6e` 上的參考結果是 66 組，通過 45、已知不過 19、不如預期 2（`delivery`、`waiter-hybrid`，從 Claude Code 的 Bash 跑才會出現）。新環境的結果和這個參考不同的組才要查。檢查清單在 `docs/12-verify-checklist.md` 的「2. 技能的自測」。

- 量法：2026-12-10 在來源機器，把通用版的 `snapshot/repo/` 整份複製到暫存目錄、`git init` 並提交一次，當成一個只裝了通用版快照的新 repo，從 Claude Code 的 Bash 執行。結束碼 1，耗時 3 分 13 秒。
- 不如預期的 2 組都是子程序 `communicate()` 逾時。同一時間在來源專案跑這兩組，三次都一樣不過，來源專案已經有任務記著這件事，所以不是拆成通用版造成的。
- 已知不過的 19 組是 `selftest-all.py` 裡 `KNOWN_FAILURES` 列的那些，來源專案各有一件任務在追，名單隨快照原樣帶過來。

限制：

- 參考結果只在來源機器量過一次；別的機器、別的 harness 沒量過。
- 19 加 2 組裡有幾組測的是選用組的程式，它們不過不代表核心有問題，但也還沒有人把這 21 組逐一分成「核心」與「選用」。
- `--offline --with discord.py==2.7.1` 的那幾組要 uv 的快取裡有 `discord.py`。新機器沒有快取時這幾組會因為拿不到套件而不過；這一點未驗證。

## 這次同步沒有驗證的

- 只寫在記憶裡的工作習慣已經收成按需要才讀的 `rules/habits/`。它不是每輪載入的：新環境的代理要照專案規則裡的索引，做到那一類事之前才會讀到。來源在 2026-12-08 定的四條試行中的做法沒有收。
- 整套自測在通用版只實際跑過上一節那一次，只在來源機器、從 Claude Code 的 Bash 跑。通用版拿掉了只屬於來源專案那一層的兩組測試與對應的資料，那次改完只確認程式能編譯、清單沒有指到不存在的檔。
- 沒有 Codex 時要改派工守門與角色設定兩處，這個改法沒有人驗證過。
- Beads 的內嵌模式下，好幾個代理同時呼叫會不會互相擋，沒有人驗證過。
- 沒有 Discord 設定時核心照常運作，這是讀程式得到的結論，沒有實測。
- 選用的程式檔跟著技能目錄一起放，不啟用指的是不裝排程、不寫設定檔、不起機器人；核心的程式會匯入其中幾支，這也是讀程式得到的，沒有實際執行。
- `rules/habits/` 與各選用組 `habits.md` 的 200 條做法是從來源的記憶逐條改寫的，沒有人在新專案照著用過。標「代理記下的做法」的 97 條不是使用者定的，其中 36 條在 `rules/habits/11-tool-behaviors.md`，寫的是工具的行為，工具改版後可能不成立。
