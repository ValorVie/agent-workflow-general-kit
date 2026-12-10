# 記憶裡的做法

<!-- 來源：來源專案的三處記憶，2026-12-10 讀的內容；分類與改寫的紀錄在來源專案。這份是手寫維護的，同步時逐條判斷。 -->

這一組是來源專案的使用者糾正過、或代理踩過之後記下來的做法。它們在來源專案只寫在記憶裡，規則與技能裡沒有對應的條文，所以另外收成這一組。
核心有 174 條，分成下面幾份；選用組另有 26 條，放在各組自己的目錄。

## 怎麼用

- **不是每一輪都載入。** 規則檔只放下面「放進專案規則的索引」那一小段；做到那一類事之前，才打開對應的那一份讀。
- **放在哪裡。** 這個目錄的檔放到目標專案的 `./docs/agents/habits/`，檔名照舊；選用組的 `habits.md` 在啟用那一組時放到 `./docs/agents/habits/optional/<目錄名>.md`。
- **兩種出處。** 每一條下面寫出處。標「代理記下的做法」的是代理自己的檢討或工具的行為，使用者沒有逐字講過，可信度低一級，和實際情形不合時以實際為準；寫使用者與日期的是來源專案的使用者講過的，原話留在來源專案的紀錄，不放進這個 kit。
- **新專案怎麼看待。** 這些做法是來源專案的使用者對來源專案定的。做法本身換專案仍然成立的才收進來，但新專案的使用者沒有講過這些話：照做是合理的預設，使用者有不同的說法時以他的為準，並把那一條改掉。
- **第 9、10 份是特定情境才讀的判斷原則**：資安、商業與收費。專案沒有這類事就不用讀。

## 放進專案規則的索引

把下面這一段接在專案規則檔手寫的部分後面，路徑照實際放的位置改：

```markdown
## 記憶裡的做法

下面幾份不是每輪載入；做到那一類事之前先讀對應的一份（`docs/agents/habits/`）。

- `01-tasks-dispatch-agents.md`（任務、派工與代理）：寫簡報、派代理、設計守門或監看之前。
- `02-verification-delivery-evidence.md`（驗證、交件與證據）：說「做完了」、核對代理的交件、定驗收方式之前。
- `03-reporting-and-asking.md`（向使用者回報與提問）：回報進度、開決策卡、問使用者問題之前。
- `04-design-and-fix-method.md`（設計與修正的方法）：寫設計、修問題、決定修在哪一層之前。
- `05-git-records-memory.md`（git、紀錄、記憶與暫存）：提交、寫紀錄、寫記憶、清暫存之前。
- `06-writing.md`（文字的寫法）：寫報告、文件、對外稿、命令單之前。
- `07-principles-general.md`（判斷原則：和產品無關的）：要替使用者做取捨、排順序、評估要不要做的時候。
- `09-principles-security.md`（判斷原則：資安）：處理資安事件、評估弱點、寫資安相關的對外說明時才讀。
- `10-principles-business-pricing.md`（判斷原則：商業與收費）：評估功能要不要做、要不要收費、怎麼定價時才讀。
- `11-tool-behaviors.md`（工具的行為與坑）：用到那個工具、或工具的結果和預期不一樣的時候。
```

## 有哪些

| 檔 | 主題 | 條數 | 什麼時候讀 |
| --- | --- | ---: | --- |
| `rules/habits/01-tasks-dispatch-agents.md` | 任務、派工與代理 | 8 | 寫簡報、派代理、設計守門或監看之前 |
| `rules/habits/02-verification-delivery-evidence.md` | 驗證、交件與證據 | 26 | 說「做完了」、核對代理的交件、定驗收方式之前 |
| `rules/habits/03-reporting-and-asking.md` | 向使用者回報與提問 | 14 | 回報進度、開決策卡、問使用者問題之前 |
| `rules/habits/04-design-and-fix-method.md` | 設計與修正的方法 | 13 | 寫設計、修問題、決定修在哪一層之前 |
| `rules/habits/05-git-records-memory.md` | git、紀錄、記憶與暫存 | 6 | 提交、寫紀錄、寫記憶、清暫存之前 |
| `rules/habits/06-writing.md` | 文字的寫法 | 22 | 寫報告、文件、對外稿、命令單之前 |
| `rules/habits/07-principles-general.md` | 判斷原則：和產品無關的 | 28 | 要替使用者做取捨、排順序、評估要不要做的時候 |
| `rules/habits/09-principles-security.md` | 判斷原則：資安 | 7 | 處理資安事件、評估弱點、寫資安相關的對外說明時才讀 |
| `rules/habits/10-principles-business-pricing.md` | 判斷原則：商業與收費 | 8 | 評估功能要不要做、要不要收費、怎麼定價時才讀 |
| `rules/habits/11-tool-behaviors.md` | 工具的行為與坑 | 42 | 用到那個工具、或工具的結果和預期不一樣的時候 |

選用組的：

| 檔 | 選用組 | 條數 |
| --- | --- | ---: |
| `rules/optional/scheduling/habits.md` | 排程與撈漏 | 8 |
| `rules/optional/discord/habits.md` | Discord 通知 | 3 |
| `rules/optional/multi-lead/habits.md` | 多個主控 | 5 |
| `rules/optional/shared-accounts/habits.md` | 多帳號共用 | 2 |
| `rules/optional/openviking/habits.md` | OpenViking 記憶 | 3 |
| `rules/optional/agy/habits.md` | agy | 3 |
| `rules/optional/calendar-sync/habits.md` | 行事曆同步 | 1 |
| `rules/optional/agent-delegate/habits.md` | 其他代理工具 | 1 |

## 沒有收的

- 來源專案在 2026-12-08 定的四條試行中的做法沒有收：兩類決定先做再回報、每天兩份清單、三種燈號、正式機操作改成使用者點頭而代理執行。程式還沒做完，等切換之後的同步再判斷。
- 對外說法的策略與部分資安判斷原則留在來源專案那一層，沒有收。
- 規則或技能裡已經有條文的，不重複放在這裡；來源專案業務專屬的，在來源專案那一層 repo 的「只寫在記憶裡的工作習慣」一頁列主題。
- 這一組沒有人在新專案照著用過；哪幾條換了專案不適用，要用過才知道。
