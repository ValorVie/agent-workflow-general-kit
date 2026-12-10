<!--
來源：docs/agents/model-collaboration-guide.md（來源提交 90b16a6e）的 1.5 節。選用組：agy。第 1 節其他小節在 rules/model-collaboration/1-roles-tiers-models.md。
和來源不同的地方：標題的使用者決定拿掉決策卡的任務編號。
-->


### 1.5 agy 的角色、聯絡與記憶（使用者 2026-12-04）

- **角色**：agy（Antigravity CLI）只當使用者自己操作的 session，或主控經 Herdr 派的工作代理。不當主控、不自己派 Codex；`models.conf` 不加 Gemini 的角色，全域的代理定義維持停用。接法與限制見 kit 的 `docs/09-harness-agy.md`；調查紀錄留在來源專案。agy 每檔只讀 24,000 bytes，`GEMINI.md` 是程式產生的 `AGENTS.md` 後段：改了 `AGENTS.md` 跑 `uv run --python 3.14 --no-project python tools/git-hooks/agy-rules-tail.py --write` 並一起提交，提交 hook 會擋對不上的。改 agy 的設定後用單次問答讀回模型實際看到什麼，不以設定檔存在當作完成。
- **聯絡**：agy 沒有 `SendMessage`。agy 和主控之間用 Herdr 互傳：`herdr agent prompt <對方的 pane> "<訊息>"`。
- **記憶**：agy 沒有每次載入的記憶檔。「記憶寫三處」對 agy 是兩處：`bd remember` 與 OpenViking。
