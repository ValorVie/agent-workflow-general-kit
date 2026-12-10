# 選用組：agy

目錄名 `agy`。啟用之後，Google 的 Antigravity 命令列工具 agy 成為第三種 harness，只當使用者自己操作的 session 或主控經 Herdr 派的工作代理；不啟用時用 Claude Code 與 Codex，核心不少任何東西。

這一組的主要說明是 `docs/09-harness-agy.md`；這一頁只列要問什麼、要放哪些檔、怎麼確認，細節指過去。

## 多了什麼能力

啟用後 agy 能跑 Claude Code 的專案 hook、讀得到完整的規則檔、登記得到 session。

- 轉接程式把 agy 的事件轉成 Claude Code 的格式，執行 `./.claude/settings.json` 裡的命令型 hook；Claude Code 之後新增的同種事件 hook，agy 不用另外登記就跟著跑。見 `docs/09-harness-agy.md` 的「轉接程式」。
- 開工與每回合第一次呼叫模型時帶入 Beads 的脈絡，見同一份的「帶入 Beads 的脈絡」。
- 規則檔超過 24,000 bytes 時，`GEMINI.md` 放 `AGENTS.md` 被截掉的後段，兩個接起來是全文，見同一份的「規則檔」。
- 兩個代理定義：審查與依設計執行，從 `.claude/agents/` 轉成 agy 的格式。
- 不啟用時：用 Claude Code 或 Codex 當工作代理，沒有要替代的動作。

## 要另外準備什麼

要 agy 本身與它的登入。

- agy，來源機器是 1.5.23，單一執行檔，下載來源沒有記錄，見 `docs/03-components.md` 的「工具與版本」。
- Herdr 認得 agy：`herdr integration install antigravity-cli`，見 `docs/04-install-order.md` 的 M5。
- 來源機器在家目錄另外做了外掛、MCP、權限清單、全域技能、全域代理定義、全域規則幾件事，見 `docs/09-harness-agy.md` 的「家目錄的設定」。哪幾件要做，看新環境要什麼。

要使用者提供的，依據是 `docs/09-harness-agy.md` 的「要人做的事」：

1. 登入 agy。來源沒有寫步驟。
2. 第一次在專案目錄開 agy 時信任這個目錄。沒有信任時，接回會停在信任畫面。
3. 有些外掛的金鑰從環境變數讀，要使用者自己設。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 問的時候一起說：agy 只當使用者的 session 或工作代理，不當主控、不自己派工，理由在 `docs/14-known-issues.md` 的「agy 不當主控」。
2. **規則檔 `AGENTS.md` 會不會超過 24,000 bytes？** 超過時才需要 `GEMINI.md` 與產生它的程式；`AGENTS.md` 最多大約 48,000 bytes，再大程式會報錯。見 `docs/10-project-setup.md` 的「檔案對照」裡 `agy-rules-tail.py` 那一列。
3. **定時檢查要不要列出 agy 的窗格？** 有啟用選用組「排程與撈漏」時才問。預設只列 `codex claude`，要列 agy 就改 `FALLBACK_AGENT_KINDS`，見 `docs/09-harness-agy.md` 的「現在怎麼用 agy」。
4. **家目錄要做哪幾件？** 列出「家目錄的設定」那張表給使用者選。其中加 MCP 伺服器、權限清單都會影響 agy 能讀寫什麼。
5. **要不要 OpenViking 的 agy 版？** 要的話先啟用選用組「OpenViking 記憶」；安裝會重寫 `~/.openviking/ovcli.conf`，先備份。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J07 | 記憶裡的做法，3 條 | `rules/optional/agy/habits.md` |
| E01 | 轉接程式、hook 設定、代理定義、規則後段的產生與檢查。設計、進度與實測的紀錄留在來源專案，通用版不收，結論寫在 `docs/09-harness-agy.md` | `snapshot/repo/.agents/hooks/`、`snapshot/repo/.agents/hooks.json`、`snapshot/repo/.agents/agents/`、`snapshot/repo/tools/git-hooks/agy-rules-tail.py`、`snapshot/repo/tools/git-hooks/tests/test_agy_rules_tail.py` |
| E02 | agy 讀的規則後段 `GEMINI.md` | 沒有收；由 `agy-rules-tail.py --write` 從 `AGENTS.md` 產生 |
| I11 | agy | 另行安裝 |

### 規則

- `rules/optional/agy/habits.md`：記憶裡的做法 3 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/agy.md`，見 `rules/habits/README.md`。
- `rules/optional/agy/model-collaboration-agy.md`：「1.5 agy 的角色、聯絡與記憶」。啟用時接進 `./docs/agents/model-collaboration-guide.md` 的第 1 節，見 `docs/10-project-setup.md` 的「守則文件放哪裡」。
- 核心規則檔裡沒有標〔選用：agy〕的條。

### 要放的檔

專案裡的位置與用途見 `docs/09-harness-agy.md` 的「專案裡要放的檔」：`./.agents/hooks.json`、`./.agents/hooks/`、`./.agents/agents/`、`./tools/git-hooks/agy-rules-tail.py` 與它的測試、`./GEMINI.md`。新專案不要留其他手寫的 agy 規則檔，agy 會一起讀。

### hook

- agy 的專案 hook 設定是 `./.agents/hooks.json`，兩組：帶入 Beads 的脈絡、執行 Claude Code 的專案 hook。
- Beads 的 git hook 要加回兩段，拿掉了什麼記在 `NOT-VERBATIM.tsv` 的 `.beads/hooks/pre-commit` 與 `.beads/hooks/post-merge` 兩列，做法在 `docs/09-harness-agy.md` 的「規則檔」。來源的原文如下；`bd hooks install` 重新產生 hook 之後要再加一次。

`./.beads/hooks/pre-commit`，來源放在補群組可讀那一段之後、`codex-rules-limit.py` 那一段之前：

```bash
if git diff --cached --name-only --no-renames -- AGENTS.md GEMINI.md 2>/dev/null | grep -q .; then _agy_rules_output=$(timeout -k 1s 10s uv run --python 3.14 --no-project python "$(dirname "$0")/../../tools/git-hooks/agy-rules-tail.py" --staged 2>&1); _agy_rules_status=$?; if [ "$_agy_rules_status" -eq 42 ]; then printf '%s\n' "$_agy_rules_output" >&2; exit 1; elif [ "$_agy_rules_status" -ne 0 ]; then echo >&2 '警告：agy-rules-tail 無法執行或逾時，放行'; fi; fi
```

`./.beads/hooks/post-merge`，放在尾端：

```bash
timeout -k 1s 10s uv run --python 3.14 --no-project python "$(dirname "$0")/../../tools/git-hooks/agy-rules-tail.py" >&2 || :
```

### 設定

- `FALLBACK_AGENT_KINDS`：第 3 題。
- 家目錄：`~/.gemini/antigravity-cli/settings.json` 的權限清單、`~/.gemini/GEMINI.md` 等，見 `docs/09-harness-agy.md` 的「家目錄的設定」。

## 啟用後怎麼確認

照 `docs/12-verify-checklist.md` 的「8. agy 的 hook」整節：轉接程式的自測、帶入 Beads 的自測、規則檔的後段、轉接沒有出錯、agy 看得到什麼。同一份的「9. 選用的功能」底下「agy」也指到這一節。

那一節沒有涵蓋的一項：

| 檢查 | 命令 | 預期 | 依據 |
|---|---|---|---|
| 產生後段的程式自測 | `uv run --python 3.14 --no-project python tools/git-hooks/tests/test_agy_rules_tail.py` | 最後一行「全部通過」，結束碼 0 | `snapshot/repo/tools/git-hooks/guard-tests.tsv` 把 `agy-rules-tail.py` 對到這支自測；2026-12-10 在 `snapshot/repo/` 的暫存複本跑過一次，結果如左 |

## 已知的限制

- **守門在 agy 上只確認會執行。** 派工守門與開工檢查在 agy 上沒有實測紀錄，見 `docs/12-verify-checklist.md` 的「沒有現成檢查方法的」。
- **沒有 session 結束、子代理與壓縮對話的事件，沒有 `Agent` 與 `SendMessage` 工具。** 見 `docs/14-known-issues.md` 的「agy 不當主控」與 `docs/09-harness-agy.md` 的「補不起來的」。
- **不當主控。** 排程叫醒 agy 的做法來源沒有設計，見 `docs/21-harness-contract.md` 的「主控怎麼被叫醒」。
- **不加回 `post-merge` 那一段也行，但加回之後沒有 `GEMINI.md` 的專案每次合併都會被提醒。** 見 `docs/14-known-issues.md` 的「連動的地方」。
- **代理定義要手動重新轉。** `.claude/agents/` 的來源改了之後，沒有檢查會提醒。
- **和別組的關係。** 不需要別的組。OpenViking 的 agy 版要「OpenViking 記憶」；定時檢查列出 agy 的窗格要「排程與撈漏」。
- **寫死的值。** 轉接程式的測試資料裡有來源環境的值，是測試用的樣本，不是要執行的設定；要執行的只有 `./.agents/` 底下的檔與 `agy-rules-tail.py`。`GEMINI.md` 不要複製，要重新產生，見 `docs/11-adjustments.md` 的「4. 不要複製、要重新產生的」；家目錄的值見 `docs/09-harness-agy.md` 的「家目錄的設定」。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩 `.agents/hooks`、`.agents/agents`、`agy-rules-tail`。
