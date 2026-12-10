<!--
來源：docs/agents/issue-tracker.md（來源提交 90b16a6e）的「操作映射」底下「勿擾中的批准紀錄」一節。選用組：Discord 通知。
和來源不同的地方：設計稿的引用改成指 herdr-bd-workflow 技能的 `references/dnd.md`。上一層的「操作映射」標題與其他小節在 rules/issue-tracker.md。
-->

### 勿擾中的批准紀錄

依勿擾模式的使用者決定（做法見 herdr-bd-workflow 技能的 `references/dnd.md`），經核對的 Discord
按鈕與使用者原話同等效力，範圍限內容雜湊綁定的該則請求。Beads 留言必須包含：
「使用者 Discord 按鈕（時間、請求編號、內容雜湊前 12 碼、interaction 編號）：
批准／拒絕『請求摘要』；報告 <路徑>」。先用 `dnd.py consume` 核對，再依決定處理；
H 類批准後仍由使用者回終端機。Lead 的派工與回覆仍是 Lead 決定。
清單內自行處理另記規則、檢查編號與報告。完整程序見
[勿擾操作與核對](../../.agents/skills/herdr-bd-workflow/references/dnd.md)。
