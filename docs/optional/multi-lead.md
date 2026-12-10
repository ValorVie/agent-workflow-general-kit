# 選用組：多個主控

目錄名 `multi-lead`。同一個專案同時有兩個以上的主控，或有顧問這類角色時才用；只有一個主控時不啟用，核心的流程不少任何東西。

## 多了什麼能力

啟用後多出主控之間怎麼分工與聯絡的規則、一條守門與一個技能。

| 能力 | 不啟用時 |
|---|---|
| 主控守則第 6 節：角色表、角色目前的名稱、怎麼找出其他主控、主控之間怎麼互動 | 只有一個主控，不需要 |
| 顧問聯絡守門：Claude Code 的主控傳訊息給顧問時，第一行沒寫「聯絡情境：」加四種情境之一就擋下 | 靠規則，沒有程式擋 |
| 重啟前各主控存檔：使用者要更新或重啟 Claude Code 前，通知所有主控保存進度、提醒各自的 Codex 代理、寫交接並提交 | 只有一個主控時，主控自己存檔就好 |

Claude Code 的主控之間用內建的訊息工具互傳，訊息進對方的收件匣；對 Codex 或 agy 的主控要經 Herdr 把訊息送進對方的窗格，見 `docs/07-harness-claude-code.md` 的「主控之間互傳訊息」。

## 要另外準備什麼

不用外部服務、帳號或金鑰。

- 每個主控是一個 harness 的 session；角色的名稱用 Herdr 分頁的名稱，見 `rules/optional/multi-lead/lead-guide-6.md` 的「角色目前的名稱」表下的說明。
- 顧問聯絡守門只在 Claude Code 有作用：它守的是 Claude Code 的 `SendMessage` 工具，Codex 與 agy 沒有這個工具，見 `docs/08-harness-codex.md` 的「少的守門」與 `docs/09-harness-agy.md` 的「從程式看，哪些 hook 在 agy 會跑」。
- 來源機器的家目錄設定開了實驗性的環境變數 `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS`；它是不是主控之間互傳訊息的開關，沒有查證，見 `docs/07-harness-claude-code.md` 的「主控之間互傳訊息」。

要使用者提供的：有哪些角色，每個角色現在叫什麼名稱。

## 安裝前要問使用者什麼

1. **要不要啟用這一組？** 只有一個主控、沒有顧問時不用。
2. **有哪些角色？** `rules/optional/multi-lead/lead-guide-6.md` 的「目前的角色」表只留主控與顧問兩列，其他角色要使用者自己定。
3. **每個角色現在叫什麼名稱？** 填進「角色目前的名稱」表的 `<主控的名稱>`、`<顧問的名稱>`。顧問的名稱也要寫進顧問聯絡守門的 `ADVISORS`，兩處不一致時守門永遠不動作，見 `docs/11b-adjustments-optional.md` 的「顧問聯絡的守門」。
4. **要不要顧問聯絡守門？** 只有 Claude Code 的主控用得到。要的話再問：四種聯絡情境「設計有問題」「反覆發生」「緊急」「使用者指定」要不要照用，它們寫死在守門程式的 `SITUATIONS`。
5. **主控用哪幾種 harness？** 決定主控之間用內建的訊息工具，還是經 Herdr 送進窗格。
6. **要不要重啟前存檔的技能？** 它是給 Claude Code 主控用的：使用者要重啟 Claude Code 前的廣播與交接。

## 用到哪些檔與設定

### INDEX.tsv 的列

| 列 | 內容 | 位置 |
|---|---|---|
| J04 | 記憶裡的做法，5 條 | `rules/optional/multi-lead/habits.md` |
| A07 | 主控守則第 6 節：角色表、名稱表、找出其他主控、主控之間互動 | `rules/optional/multi-lead/lead-guide-6.md` |
| C04 | 顧問聯絡守門與它的自測 | `snapshot/repo/.claude/hooks/advisor-contact-guard.py`、`snapshot/repo/.claude/hooks/test_advisor_contact_guard.py` |
| G03 | 重啟前各主控存檔 | `snapshot/repo/.agents/skills/lead-restart-broadcast/` |

### 規則

- `rules/optional/multi-lead/habits.md`：記憶裡的做法 5 條，要動到這一組時才讀。啟用時放成 `./docs/agents/habits/optional/multi-lead.md`，見 `rules/habits/README.md`。
- `rules/optional/multi-lead/lead-guide-6.md`：啟用時接在 `./docs/agents/lead-guide.md` 的第 5 節之後，見 `docs/10-project-setup.md` 的「守則文件放哪裡」。顧問聯絡守門與它的自測都讀這個位置的檔。
- 核心規則檔裡標了〔選用：多個主控〕的只有一條：`rules/project-rules/1-general.md` 的「文件寫作」說角色對應的名稱只寫在 `rules/optional/multi-lead/lead-guide-6.md` 的名稱表。不啟用時拿掉那半句。

### 要放的檔

- `./.claude/hooks/advisor-contact-guard.py` 與 `./.claude/hooks/test_advisor_contact_guard.py`，見 `docs/10-project-setup.md` 的「檔案對照」。
- `./.agents/skills/lead-restart-broadcast/`。

### 設定與 hook

在 `./.claude/settings.json` 的 `hooks.PreToolUse` 加回一組比對 `^SendMessage$` 的 hook，原文與位置在 `docs/07-harness-claude-code.md` 的「選用組的 hook」；拿掉了什麼記在 `NOT-VERBATIM.tsv` 的 `.claude/settings.json` 那一列。加回之後是 18 條。

守門程式檔頭的三個值：

| 值 | 用途 | 要不要改 |
|---|---|---|
| `ADVISORS` | 哪些收件人算顧問 | 換成自己顧問的名稱 |
| `SITUATIONS` | 四種聯絡情境 | 照第 4 題的答案 |
| `RULE_PREFIX` | 擋下時去 `./docs/agents/lead-guide.md` 找哪一行規則引用 | 不用改。通用版已經改成和 `rules/optional/multi-lead/lead-guide-6.md` 那一條一致；規則那一條的開頭要是改了，這個值和自測要一起改 |

## 啟用後怎麼確認

`docs/12-verify-checklist.md` 與 `docs/12b-verify-claude-code-hooks.md` 沒有這一組的檢查列，只在 12 的「9. 選用的功能」與「沒有現成檢查方法的」寫了沒有收。補在這裡：

| 檢查 | 命令或做法 | 預期 | 依據 |
|---|---|---|---|
| hook 指到的腳本在 | `docs/12b-verify-claude-code-hooks.md` 的「hook 指到的腳本都在」那一列的命令 | 沒有輸出 | 同一列 |
| 守門的自測 | 在新專案的根目錄執行 `uv run --python 3.14 --no-project python .claude/hooks/test_advisor_contact_guard.py` | 印出「ok：名稱、兩種 socket、完整情境值、例外與放行條件」，結束碼 0 | 自測檔最後的 `print`；結果見下面 |
| 守門會擋 | 在 Claude Code 的主控用內建訊息工具傳「你好」給一個顧問 | 被擋下，理由有收件人、規則原文與四種情境 | `snapshot/repo/.claude/hooks/advisor-contact-guard.py` 的 `main()` |
| 寫了情境會放行 | 同上，第一行改成「聯絡情境：緊急」 | 沒被擋 | 同上 |

2026-12-10 在 `snapshot/repo/` 的暫存複本跑守門的自測，結果是：

- 照原樣跑：不過，`FileNotFoundError`，因為複本裡沒有 `./docs/agents/lead-guide.md`。
- 用 `rules/lead-guide/` 的三份加 `rules/optional/multi-lead/lead-guide-6.md` 組出那個檔再跑：通過，印出上表的那一行。

守門與自測找規則的那一串，通用版已經改成和規則檔一致，記在 `NOT-VERBATIM.tsv`；來源的原字在同一天的測試裡找不到那一行。重啟前存檔的技能沒有自測，只能照它的「五、重啟後接回」實際走一次；來源沒有留下在新環境走過的紀錄。

## 已知的限制

- **守門、自測與規則那一條要一起改。** `snapshot/repo/tools/git-hooks/guard-tests.tsv` 把守門程式對到它的自測，Beads 的 `pre-commit` 會跑。自測到 `./docs/agents/lead-guide.md` 找規則那一行，找不到就失敗，提交會被擋。2026-12-10 在暫存複本實測過這個擋下。
- **不啟用時這兩個檔不要放。** 放了又改到它們，自測找不到主控守則第 6 節的那一條，提交一樣會被擋。沒有在新專案試過。
- **守門只看收件人的名稱。** 名稱不在 `ADVISORS` 裡就放行；名稱表改了沒有同步改程式時，守門不動作也不出聲。
- **Codex 與 agy 沒有這條守門。** 只能靠規則，見 `docs/14-known-issues.md` 的「Codex 比 Claude Code 少七種守門」「agy 不當主控」。
- **換班與重啟的交接寫法不同。** 守則寫換班不另外寫交接，重啟前存檔的技能要寫交接檔，見 `docs/14b-known-issues-docs-unverified.md` 的「原始文件互相矛盾的地方」。
- **和別組的關係。** 不需要別的組。
- **寫死的值。** 守門的三個值見上一節；角色名稱表見 `docs/11-adjustments.md` 的「5. 規則文件裡來源專案的內容」；守門擋下時的訊息是中文，見 `docs/11-adjustments.md` 的「使用者不用中文時」。自測裡也寫死了兩個顧問的名稱，改 `ADVISORS` 時要一起改。逐筆列出：在 kit 根目錄執行 `uv run --python 3.14 --no-project python tools/scan_hardcoded.py --list`，再用 `grep` 篩上表的路徑。
