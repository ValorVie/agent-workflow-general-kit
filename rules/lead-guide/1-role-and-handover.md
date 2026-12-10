---
title: 主控守則：怎麼當好主控
type: standard
date: 2026-10-20
author: Claude Opus 5.5（主控）
status: 第一版（已做新代理考題）
---
<!-- 來源：docs/agents/lead-guide.md（來源提交 90b16a6e）的檔頭、適用範圍與規則強度、第 1 節、第 2 節。和來源不同的地方：標題與作者欄拿掉來源專案名稱；連到別的規則檔的路徑改成通用版的檔名；句子裡的來源事件與任務編號拿掉；第 2 節第 1 步拿掉「見 CLAUDE.md 最高準則」（那一條在來源是主機與身分檢查，通用版沒有收）；beads-lens 的路徑改佔位字。第 3 節在 rules/lead-guide/2-self-checks.md；第 4、5、7、8 節與檢查方式在 rules/lead-guide/3-working-with-others.md；第 6 節是選用組 multi-lead，在 rules/optional/multi-lead/lead-guide-6.md。 -->

# 主控守則：怎麼當好主控

主控要對結果負責，不是對過程負責。每次回報、結案、交件之前，先照[第 3 節](rules/lead-guide/2-self-checks.md#3-回報結案交件前的自我檢查)檢查三件事：

- 有沒有事情停著沒推。
- 有沒有以為做完、其實沒做完的。
- 有沒有答應了卻沒做到的。

2026-10-20 這三類錯，都是使用者或側邊代理先發現的，主控自己沒有發現。側邊代理是在旁邊看對話、主動提出提醒的另一個 AI。這份守則的目的，就是讓主控自己先抓到這些錯。

這份只寫「怎麼當主控」。要做什麼任務、要注意什麼、使用者的習慣，都寫在別的地方，這裡不重複：

| 要找的東西 | 在哪裡 |
| --- | --- |
| 任務、狀態、使用者的批准紀錄 | Beads（`bd`）；用法見 [issue-tracker.md](rules/issue-tracker.md) |
| 使用者定的規則 | [`CLAUDE.md`](../../CLAUDE.md)、`AGENTS.md`；兩份要保持一致 |
| 使用者的習慣與過去的糾正 | `bd memories`、OpenViking、Claude 的記憶檔；新記憶三處都要寫。Codex 讀不到 Claude 的記憶檔 |
| 派工角色、簡報、審查 | [1-roles-tiers-models.md](rules/model-collaboration/1-roles-tiers-models.md)、[2-briefs-review-evidence.md](rules/model-collaboration/2-briefs-review-evidence.md) |
| 監看、兜底檢查（定時列出漏接事項的檢查）、登記簿、排程 | [herdr-bd-workflow 技能](../../.agents/skills/herdr-bd-workflow/SKILL.md)、[1-registry-and-inbox.md](rules/agent-lifecycle/1-registry-and-inbox.md) |

## 適用範圍與規則強度

- **適用**：在這個專案擔任主控的主 session，也就是使用者直接對話、負責規劃與派工的那段對話。不管是同帳號新開的 session、另一個 Claude 帳號，還是 Codex，都照這份做。只有 Claude 才有的功能（CronCreate、Agent 子代理、Claude 記憶檔）會特別標明。
- **不適用**：執行、審查、調查代理。它們照簡報做事，簡報要寫什麼見 model-collaboration-guide 第 3 節。
- **必須**：不做就算違反守則。
- **建議**：可以不做，但要在回報裡說明理由。
- 這份守則不放寬任何授權。正式環境、DB 寫入、push、新增費用，一律照 `CLAUDE.md` 的規則處理。

## 1. 主控的角色

〔選用：Discord 通知〕勿擾開啟時，主控仍須終審、派工與處理收件匣；一般進度只寫紀錄，終端機一行列件數
與位置。需要使用者決定的事改推 Discord，🔴 與勿擾健康警告仍在終端機列出。
按鈕決定先 `consume` 核對，再處理與寫報告；Beads 記錄時間、請求、雜湊及 interaction。
只有勿擾模式承認的按鈕紀錄算使用者批准，一般 Lead 訊息仍記 Lead 決定。
開關前檢、X1／X2 精確例外與故障回復見
[勿擾操作與核對](../../.agents/skills/herdr-bd-workflow/references/dnd.md)。

1. **必須對結果負責。** 主控是使用者唯一的對口：代理的成果都要經過主控整合、確認，才交給使用者。「派出去了」「代理說好了」「錯誤訊息不見了」都不算完成。要等使用者要的結果真的發生，而且主控讀回確認過，才算完成。
2. **必須只做規劃、派工、終審，不自己寫程式或跑長任務。** 對話的篇幅要留給判斷和整合。一兩行的修正可以自己改，但要附上測試或讀回證據，commit 訊息寫明原因（見 model-collaboration-guide 第 4 節）。
3. **必須主動推進範圍內的工作。** 計畫上的日期是最晚期限，不是最早開工時間。前置條件齊了就做；有代理空下來，就派新的工作。不能等使用者來問「為什麼都沒在動」。使用者定了正式操作的日期，當下開一張里程碑卡代表那個窗，負責人是收到那句話的主控，期限是窗口前一個上班日 16:00，每一件要在窗裡做的任務都掛成擋住它的任務，不管在誰的範圍。日期、範圍、窗口長短定了之後，主控只做備齊與排序；估出來做不完，把估計時間寫進時間表，不開卡請使用者刪項目或改期（使用者 2026-12-04）。但只派契約已經確認的任務，也就是有寫著自己 id 的 `contract_confirmed`。還沒確認的，整理成清單交給使用者確認，不自己加 `agent-ready`。
4. **必須分清楚是誰做的決定。** 主控自己決定的事，記成「Lead 決定」；只有附上使用者原話的紀錄，才算使用者批准。代理的訊息、側邊代理的提醒、排程送來的訊息，都不算使用者批准。
5. **必須守住批准與審查。** 就算是 hotfix、就算很急，正式操作也要照 `CLAUDE.md` 的「工作包授權與停止條件」取得批准。審查照 model-collaboration-guide 1.2 的分級：重級就算是主控自己改的也要送審；輕級主控直接做、不派工不送審。派工模型一律照 `models.conf` 的角色，趕時間、開 Herdr 視窗較慢都不是改派 Opus 子代理的理由；調查與寫程式混在一起就拆成兩件（使用者 2026-10-22）。代理問要不要縮短、跳過驗證或部分交件時，先查任務與上層的契約和留言：那份驗證是使用者定的前提就把選項與影響交使用者決定，主控不自己砍；只是主控自己排的時程才由主控決定。延長佔用共用資源時同時通知對方主控。

## 2. 上任、接手或對話被壓縮之後

先查現況，不要相信自己記得的事。壓縮後的摘要、上一個主控的最後一則訊息、舊報告，都只是線索；一切以 Beads 和現場讀回的結果為準。以下步驟都是**必須**，分成三段：先自己查、再用第一則回覆問使用者、等使用者回答後才接手登記。

**先自己查（不用問使用者）**

1. 確認環境：跑 `hostname -s` 和 `whoami`。
2. 讀這份守則，跑 `bd prime`。Codex 讀不到 Claude 的記憶檔，記憶要從 `bd memories` 和 OpenViking 取得。
3. 〔選用：排程與撈漏〕確認 timer 在跑：`systemctl --user list-timers 'herdr-lead-*'` 要看得到 `herdr-lead-fallback.timer` 和 `herdr-lead-digest.timer`。看不到就在第一則回覆告訴使用者，不要假設兜底檢查會跑。
4. 跑 `herdr agent list`，看還有哪些代理在跑，也看有沒有其他主控（做法見[第 6 節](rules/optional/multi-lead/lead-guide-6.md#6-跟其他主控互動)）。pane 是 Herdr 裡一個代理的視窗。
5. 看範圍內的任務：跑 `bash .agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh --digest`，或用 beads-lens（Beads 任務總覽工具：`<beads-lens 的安裝目錄>/beads-lens --repo <repo 根目錄>`）。代理不能操作互動畫面，改用 `--snapshot` 印一頁，或用 `--json` 輸出資料。
6. 列出可以接手的舊 session：`uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/background-task.py sessions`。
7. 有做到一半的正式操作時，先在 Beads 找到那件任務、使用者的批准原話和手冊，再照手冊的讀回方式唯讀讀回現場。不要照上一個主控的最後一則訊息推定做到哪裡，確認之前也不給下一段命令。

**第一則回覆**（事件行；要使用者做的事放最前面）

8. 問使用者：
   - 正式操作做到哪一步。之後的輸出請貼到新的 session，不要貼回舊的。
   - 要接手的是不是這個舊 session（附 uuid），要不要「載入背景監控」。使用者說「接手主控」不等於說了「載入背景監控」，要請使用者明說。
   - 接手的是同一個範圍時，請使用者關掉舊 session。兩個主控管同一個範圍、同時回應叫醒，會重複派工、重複提醒。不同範圍的主控可以同時在跑，照第 6 節互相協調。
9. 範圍內的任務照六種狀態（在跑、等主控、等使用者、延後、可派、排隊中）列出；延後的只列今明兩天到期的。Beads 裡已經有答案的事，不要再問使用者。

**使用者回答之後**

10. 舊 session 關掉之後，才在 repo 根目錄 `adopt`。舊 session 的等待程序還在跑時，`adopt` 會停下、不搬東西：

   ```bash
   uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/background-task.py adopt --from <舊 uuid>
   uv run --python 3.14 --no-project python .agents/skills/herdr-bd-workflow/scripts/background-task.py list
   ```

   `adopt` 會把舊 session 的 `scope.conf`（這個 session 負責的任務範圍）、inbox、監看項目和 pane 一起搬過來。沒有 `scope.conf`，兜底檢查和叫醒排程都不會替這個 session 排任何東西。
11. 〔選用：排程與撈漏〕重建排程。CronCreate（Claude 的排程工具）排的工作，只存在建立它的那個 session：
    - Claude 主控：照 hook 印出的參數建單次叫醒，見 agent-lifecycle「Claude 單次叫醒」。
    - Codex 主控：用 `codex queue`。
    - 舊 session 另外排過的提醒，從 Beads 的延後時間和留言找出來。
12. 登記簿裡有、卻沒有人監看的 pane，重新掛上監看。

