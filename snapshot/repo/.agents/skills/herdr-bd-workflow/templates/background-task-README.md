# 背景監控登記簿

主控（Lead）在 harness 裡掛的背景監控，都先登記在這個目錄。harness 重開或換 session 時，照這裡把還要繼續的監控掛回去，不靠記憶。

**只有使用者要求「載入背景監控」時才讀這裡**，不在每次開 session 時自動載入。執行代理不接手別的 session。

只有本檔與 `fallback.conf` 進版本控制（例如 `.gitignore` 寫 `.background-task/*`、`!.background-task/README.md`、`!.background-task/fallback.conf`）；其他檔都是短期狀態。不放帳密，只寫腳本路徑和參數。目錄 2775、檔案 664。

工具與規則來自技能 herdr-bd-workflow（`{SKILL_DIR}`）。安裝時把本檔的 `{SKILL_DIR}` 換成技能目錄的路徑。

## 目錄結構

```text
.background-task/
├── README.md                     本檔
├── fallback.conf                 專案層兜底參數
├── global/<名稱>.md              每個 session 載入時都要掛的項目，例如 30 分鐘兜底排程
├── skill-sync/<技能>.json        技能與 OpenViking 同步的基準
└── sessions/<session uuid>/
    ├── <名稱>.md                 這個 session 自己的長時間監控
    ├── panes.tsv                 這個 session 派工中的 Herdr pane
    ├── scope.conf                這個 session 負責的 Beads 範圍
    └── HANDOFF.md                交接給別的 session 後才有
```

兜底參數只認 `FALLBACK_*=值` 的行，優先序：環境變數 > `sessions/<uuid>/scope.conf` > `fallback.conf` > 內建預設。鍵的意思見技能 SKILL.md「設定檔」。

## 項目檔格式

開頭是 YAML 頭，只寫單行 `鍵: 值`，**值後面不要加註解**；後面是 Markdown 說明。

```markdown
---
name: nightly-log-watch
kind: process
status: active
start: 2026-01-01 10:00
end: 2026-01-02 10:00
running_check: log-watch/watch\.sh .*nightly
command: bash tools/log-watch/watch.sh --state-dir .cache/log-watch/nightly --loop --hours {remaining_hours}
cwd: <專案根目錄>
---
## 為什麼需要
（任務摘要，有詳細文件就附連結。）

## 監控方法
（看什麼、多久一輪、出現什麼要處理、結果寫在哪。）
```

鍵的意思見技能的 `references/general.md`「登記簿格式」。

## 工具

在專案根目錄執行：

```bash
uv run --python 3.14 --no-project python {SKILL_DIR}/scripts/background-task.py list
uv run --python 3.14 --no-project python {SKILL_DIR}/scripts/background-task.py sessions
uv run --python 3.14 --no-project python {SKILL_DIR}/scripts/background-task.py adopt --from <舊 session uuid>
uv run --python 3.14 --no-project python {SKILL_DIR}/scripts/background-task.py pane-add <pane> --save <畫面檔> --bead <任務> --note <一句話>
uv run --python 3.14 --no-project python {SKILL_DIR}/scripts/background-task.py pane-rm <pane>
```

工具只列出要怎麼掛，**不會啟動任何程序或排程**；掛回前會先查是否已經在跑。

## 使用流程

1. **掛新的監控前**：先建項目檔或用 `pane-add` 登記，再掛背景程序或排程。
2. **監控結束**：項目檔改成 `status: done`；pane 收尾時跑 `pane-rm`。
3. **使用者要求載入背景監控時**：跑 `list`，照輸出把缺的掛回去；全新 session 先 `sessions` 給使用者挑，使用者指定舊 uuid 後才 `adopt`，再 `list`。

## 代理登記與 inbox

`runs/<session-id>.jsonl` 記所有 session 的代理事件；`inbox/<session-id>/` 記各主控未處理提醒、送達與 ack。只有有 scope.conf 的 session 收提醒；none 不提醒。timer 每輪依 uid 選 session，Codex 用 queue、Claude 用 CronCreate 單次叫醒（等待程式僅供加速）；收到自動排程不等於使用者批准。adopt 會搬 scope 與 inbox，更新 ack session；舊 waiter 仍在用或目的已有 scope／inbox 就停止。

檢查用 user timer，Claude 的 CronCreate 只讀 inbox 送達。用 claude-plan 同時檢查單次叫醒與每兩小時保險；保險先 CronList 核對，有單次叫醒就只回一行，漏掛才補排，不讀 inbox。FALLBACK_CLAUDE_DELIVERY 預設 cron；waiter 只用等待程式，channel 只預留介面、不啟動送達。先查 inbox.py timer-ok、systemctl --user 與 Linger；timer 故障先修復。全域安裝需要另有批准；installer 預覽不安裝。資料格式、信任、安裝與回復見 `docs/agents/agent-lifecycle.md`（匯入其他 repo 時依本地規則決定是否安裝）。

### Codex 上線時的信任

Lead 合併後，每個 Linux 帳號各自在 acme-arch 的 Codex TUI 打開 hook 畫面，逐條信任新增的 agent-runs.py 命令。新開 session，確認 runs/<session-id>.jsonl 實際出現 session_start，再測有標記／無標記／none 的子代理。沒有事件就先查專案與 hook 信任，不算已上線。信任紀錄由使用者操作，代理不修改 ~/.codex/config.toml。
