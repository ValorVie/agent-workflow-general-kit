# 選用組：其他代理工具

目錄名 `agent-delegate`。啟用之後，主控可以把一件範圍明確的工作委派給本機的 Prime Agent，並讓它開工時帶入 Beads 的脈絡；不啟用時用 Claude Code、Codex 當工作代理，核心不少任何東西。

## 多了什麼能力

啟用後多一個委派用的技能，以及給 Prime Agent 的一個擴充。

- 技能 `prime-agent-delegate`：先寫委派契約，再用包裝腳本跑一次有範圍、有證據的委派。包裝腳本預設只做預檢，`--apply` 才執行；證據寫到指定的目錄。它不安裝能力、不停背景程序、不回復候選工作區的修改。依據是 `snapshot/repo/.agents/skills/prime-agent-delegate/SKILL.md` 的「Choose the narrowest interface」與包裝腳本的檔頭。
- 這個技能只在使用者明確要求時用，模型不會自己叫它：檔頭寫 `disable-model-invocation: true`，`agents/openai.yaml` 寫 `allow_implicit_invocation: false`。
- 擴充 `.prime/agent/extensions/beads.ts`：在 Prime Agent 裡呼叫 `bd prime`，把專案的工作脈絡帶進對話。
- 不啟用時沒有要替代的動作。

## 要另外準備什麼

要另外裝 Prime Agent，這個 kit 沒有收，來源也沒有記下從哪裡取得。

- Prime Agent 0.7.1 以上，執行檔名稱 `prime-agent`。版本寫在包裝腳本 `run-prime-delegate.sh` 檔頭的 Requirements，執行檔名稱是同一支的 `prime_bin`。
- Bash 4 以上與 GNU coreutils 的 `date`、`realpath`、`sha256sum`，同一處的 Requirements。
- 擴充 `beads.ts` import 套件 `@earendil-works/pi-coding-agent` 的型別；它的自測 `beads.test.mjs` 用 Node 的內建測試執行。來源機器的 Node 是 v26.12.1，見 `docs/03-components.md` 的「工具與版本」。
- Prime Agent 要用的模型供應商與帳號，包裝腳本用 `--provider`、`--model`、`--thinking` 指定。

要使用者提供的：Prime Agent 的安裝與登入，以及要用的供應商與模型。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 問的時候一起說：Prime Agent 要使用者自己取得，`INDEX.tsv` 的 G04 列寫「來源查不到」。
2. **Prime Agent 裝好了沒有？版本是多少？** 低於 0.7.1 時包裝腳本不保證能用。
3. **用哪個供應商、模型與推理強度？** 包裝腳本必填。
4. **委派的工作區放在哪裡？** 技能要求用隔離的 clone、worktree 或可丟棄的目錄，平行的候選不能共用可寫的工作區，見技能的「Build the contract first」。
5. **證據目錄放在哪裡？** 要在候選工作區之外。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J09 | 記憶裡的做法，1 條 | `rules/optional/agent-delegate/habits.md` |
| G04 | 委派給另一個代理工具，與它載入 Beads 脈絡的擴充 | `snapshot/repo/.agents/skills/prime-agent-delegate/`、`snapshot/repo/.prime/` |

### 規則

- `rules/optional/agent-delegate/habits.md`：記憶裡的做法 1 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/agent-delegate.md`，見 `rules/habits/README.md`。

這一組沒有別的規則檔；核心規則檔裡也沒有標〔選用：其他代理工具〕的條。委派的權限邊界寫在技能本身的「Keep the authority boundary」。

### 要放的檔

- `./.agents/skills/prime-agent-delegate/`：說明、契約範本 `references/contract-template.md`、包裝腳本與它的自測、`agents/openai.yaml`。
- `./.prime/agent/extensions/beads.ts` 與 `beads.test.mjs`。
- 見 `docs/10-project-setup.md` 的「檔案對照」。

### 設定、排程與 hook

- 這一組沒有排程，也不用在 Claude Code 或 Codex 的設定加 hook。
- Prime Agent 怎麼載入 `./.prime/` 底下的擴充，來源沒有寫。

## 啟用後怎麼確認

`docs/12-verify-checklist.md` 與 `docs/12b-verify-claude-code-hooks.md` 沒有這一組的檢查列，只在 12 的「9. 選用的功能」與「沒有現成檢查方法的」寫了沒有收。補在這裡：

| 檢查 | 命令 | 預期 | 依據 |
|---|---|---|---|
| 包裝腳本的自測 | `bash .agents/skills/prime-agent-delegate/scripts/test-run-prime-delegate.sh` | 印出 `run-prime-delegate.sh self-test: pass`，結束碼 0 | 2026-12-10 在 `snapshot/repo/` 的暫存複本跑過一次，結果如左。它用 `/bin/true`、`/bin/false` 當假的 Prime，不啟動 Prime Agent |
| 擴充的自測 | `node --test .prime/agent/extensions/beads.test.mjs` | 4 項通過、0 項失敗 | 同一次，用 Node v26.12.1 跑 |
| Prime Agent 在 | `command -v prime-agent` | 有路徑 | 包裝腳本的 `prime_bin` |
| 預檢 | `run-prime-delegate.sh` 帶齊必填參數、不加 `--apply` | 只做預檢，不建立任何檔 | 包裝腳本的 `usage()` |

兩支自測都不碰真的 Prime Agent，通過只代表腳本的邏輯沒壞。

## 已知的限制

- **Prime Agent 的來源與安裝方式沒有記錄。** `docs/04-install-order.md` 的「核心與選用」表寫「來源查不到這個工具」；程式裡讀得到的只有版本下限與執行檔名稱。
- **擴充怎麼被 Prime Agent 載入沒有驗證。**
- **技能的說明是英文。** 和這套流程其他文件的語言不同；用中文的專案要不要翻譯，由交辦的人決定。
- **和別組的關係。** 不需要別的組。
- **寫死的值。** 技能本身沒有來源環境的路徑；說明的例子用的是 `/absolute/path/to/...`。`scan_hardcoded.py` 只在別的檔裡列出這個技能的名稱。
