# Beads 伺服器切換與退回手冊

2026-10-28 已依本手冊在 acme-arch 完成正式切換（11:36～11:41，`switch.py --apply --reviewed` 279 秒），驗收通過，紀錄見 `docs/records/acme-arch-yofa/stage-report-3.md`。之後任何套用（退回、再次切換）仍須先取得對應批准。工具只允許指定的離線 Docker 副本，或 `ctl-host-old` 上由 `execuser` 執行、解析後為 `/home/repo_owner_acct/acme-arch` 的目標。進度與證據見 `docs/records/acme-arch-yofa/report-exec-r1.md`。

目的是讓原本由每個 `bd` 程序自行開啟的資料庫，改由本機 Dolt 伺服器集中管理。測試限定原生 Dolt 備份與還原，不用 JSONL 代替；原內嵌樹與備份必須保留。

## 操作身分與前置條件

實際操作由 `ctl-host-old` 的 `execuser` 在一般 shell 執行；切換及退回腳本、`bd` 和 systemd user service 都使用這個帳號，不降權、不使用 sudo。其他帳號使用 `tools/shims/bd` 時會依其設定切到 `execuser`。須先通過審查、取得安裝與實際套用所需批准，並與其他主控約定所有 `bd` 停用的空檔；避開 2026-10-28 02:00～05:00。

三個套用入口共用同一套目標判斷：離線 Docker 副本須是 `/experiment/repo` 且只有 loopback 網路；正式目標須符合指定主機、帳號、解析後 repo 路徑，且不在容器內。正式主機另以 `/usr/bin/systemd-detect-virt --container` 確認非容器；結果不明、程式不存在或檢查失敗就拒絕。預覽不執行此套用判斷，預覽成功不代表正式套用前置條件已通過。

相依工具包括 `bd` 1.3.1、Dolt 2.6.1、Git、`getfacl`、`setfacl`、`cp`、`du`、`systemctl`、`uv` 和 Python 3.14。服務範本固定 `127.0.0.1:13307`，資料在目標 `.beads/dolt`，`UMask=0007`。正式服務已於 2026-10-28 安裝在 `/home/execuser/.config/systemd/user/acme-beads-server.service`，內容與本目錄範本相同，狀態 active、enabled，`Linger=yes`。重新安裝或修改時，操作人把 `acme-beads-server.service` 放到自己的 systemd user unit 目錄、執行 `systemctl --user daemon-reload` 與 `systemctl --user enable acme-beads-server.service`，安裝前後核對範本內容並讀回 `Linger`。

## 工具行為

- `switch.py` 預設預覽；套用須同時加 `--apply --reviewed`。它記錄權限基線，鎖定 Beads 工作區，在獨立 repo 製作 Dolt 備份並還原到伺服器，保留舊內嵌樹，再核對資料及權限。狀態、備份和操作紀錄寫入 `--state` 指定的同一檔案系統目錄；原生備份及完整成功的狀態紀錄各預設保留五份，可用 `--keep` 調整。
- `rollback.py --immediate` 預設預覽；只在指紋顯示伺服器資料未變時退回保留的原樹。它在停服務前持久保存檢查點，重跑時核對檔案身分、停止後的伺服器資料指紋及 metadata，再依現狀接續。中斷時先停止所有 `bd`，保留狀態目錄及兩邊資料，用同一條立即退回命令續跑；任何檢查點、資料或身分漂移都會停止。
- `rollback.py --after-write` 先備份伺服器，再於 `.beads` 外的狀態目錄重建內嵌樹；暫存目錄複製目標的 default ACL，對重建樹中與舊樹同名的檔案套用原 ACL 與模式，核對後才移入 `.beads`。這是為維持原路徑權限的替代做法；ACL 調整限於受檢查的暫存樹，不對目標 `.beads/**` 執行 chmod／chown／setfacl。搬入、寫 metadata、停服務及搬走伺服器資料前各保存檢查點；中斷後保留全部資料，以同一命令續跑並核對檢查點與檔案身分。不要刪除或修改目標權限來強行通過。
- `prepare-reswitch.py` 在事後退回完成、服務 `inactive` 且 `disabled` 時，先核對保留原樹無程序使用，再把原樹封存至該次退回紀錄；預設只預覽，套用須加 `--apply --reviewed`。它記錄路徑、inode 與權限，若資料樹含 gate 檔或核對失敗則停止；中斷後保留現狀，使用相同套用命令續跑。
- 模式切換的原 metadata 使用相同 inode 寫入，以保留既有擁有者及 ACL；這不是原子寫入。工具先持久保存原內容，並在變更前印出退回命令。立即退回遇到寫入中斷時，只接受可由檢查點所記錄的原內容與目標內容逐段寫入形成的狀態；不符合便停止。

切換時在備份副本、事後退回時在伺服器資料庫，工具都會在工作區鎖內先執行 `bd dolt commit`；沒有待提交變更時接受成功的 no-op。這可能建立 Dolt 提交並改變歷史，正式執行須包含相應資料庫寫入批准。提交後保存包含 branches、HEAD、staged、working、資料表與結構的完整指紋；備份期間或還原後有任一差異即停止。

切換時原有路徑的 owner、group、mode、ACL 要一致；新增只接受 BD_OWNER、群組 1005 的 `dolt/**` 與 BD_OWNER、群組 1005、`0600` 的 `*.gate.lock`。`*.gate.lock` 例外的依據是專案單一 `bd` 執行帳號規則。新資料樹內 Dolt 預設的其他人權限位元記錄在清單，不因此停止；`.beads`、`embeddeddolt`、`dolt` 根目錄仍須是 `2770`，其他人沒有權限，且具基線 default ACL。立即退回的既有路徑逐項一致，唯一允許新增的是 `.beads/` 頂層由 BD_OWNER 擁有、`0600` 的一般 `*.gate.lock`；事後退回另檢查保留舊樹、非資料檔及新資料樹的權限。任何不符都停止，不能忽略或透過 chmod／chown／setfacl 修改 acme-arch `.beads/**`。

gate 檔不可刪除或改名：`flock` 鎖住的是 inode（檔案身分），刪除後重建同名檔可能讓程序各自鎖住不同 inode。依同版 [bd 的 workspacegate/gate.go](https://github.com/gastownhall/beads/blob/c1c4b642ac1c08d8c828007a1c2f96e47e43ef7c/internal/workspacegate/gate.go#L9) 保留既有 gate；含 gate 檔的舊備份與狀態紀錄也不清理。

備份和伺服器初始化使用的獨立 repo 放在狀態目錄下的 `yofa-scratch-*`，其位置固定，不隨 `current` 封存改名；`current/scratch-id` 記錄對應名稱。這些 repo 本身會建立 gate 檔，所以 scratch 目錄不自動刪除，可能持續占用空間；保管與清理須由 Lead 另行決定。若待搬移的資料樹或完成紀錄內出現 gate 檔，工具停止而不搬移該樹。

伺服器模式若關閉 Dolt auto-commit，Git 同步前先執行 `bd dolt commit`；之前的本機 bare repo 試驗中，直接 push 回傳成功，但另一端沒有讀到未提交變更。這是同步建議，不是本輪推送授權。

## 測試狀態

權限比對、備份保留、資料指紋、預覽及閘門有個別自測。隔離複本使用測試替身模擬 `systemctl`，因此不能視為真正的 systemd 整合驗證。完整端到端與強制中斷的實測結果，以交件報告及證據為準。

Dolt 原生備份放在 `/home/execuser/.local/state/acme-beads-yofa/backups`；切換預檢使用資料大小三倍再加 1 GiB，事後退回另預檢，建立退回紀錄前至少須剩 1 GiB。成功後清理由本工具標記且超過保留數量的備份，先列出名稱，並保護本次回復需要的備份；若原生備份含 `.dolt/` 鎖檔或無法檢查，停止清理。

完成的狀態紀錄也在成功後按切換時間保留最新 `--keep` 份；已完成切換的 `current` 算一份且必定保留。只刪符合名稱、專用標記、目標及成功紀錄的整個目錄。`current`、失敗或未完成的嘗試、缺少新標記的舊紀錄、含 gate 檔或正在被程序使用的紀錄都保留，因此實際數量可能超過上限。工具以 `fuser` 或 `lsof` 檢查每個待刪紀錄；兩者都沒有、程序資訊讀不到或檢查出錯就警告並停止該批清理。清理前先列出目錄，並再次檢查使用狀態。此檢查受程序與掛載命名空間、系統權限及檢查後新程序開檔的時差限制；操作期間應維持所有相關程序停用，不能僅憑退出碼推論其他命名空間沒有程序使用。

## 人工保管與容量

每次作業完成後及安排下一次作業前，由 `execuser` 與 Lead 清點 `/home/execuser/.local/state/acme-beads-yofa` 下的 `yofa-scratch-*`、`current`、`completed-*`、未完成嘗試及備份，記錄時間、操作者、目錄名稱、用途、大小與可用空間。`--keep` 不是總數上限：含 gate、未完成或無法判定使用狀態的目錄均保留。空間不足時先停下並安排容量，不為湊數刪資料；作業前仍須通過腳本自己的空間預檢。

規劃保管或經授權處理個別目錄時，先停用相關工作，確認其完整路徑與用途，由操作者在相關程序所處的命名空間檢查：可用 `lsof +D <目錄>`，或對目錄及其每一個路徑逐一執行 `fuser`，並記下時間、帳號、工具、結果與仍開啟的程序。任一程序資訊讀不到、工具缺少、檢查報錯或無法涵蓋其他命名空間，就保留整個目錄。經核准後以整個目錄為保管單位，核對備份與還原需要，再決定保存位置及期限；實際外移或刪除須有相應授權。不可刪除或改名任何 `*.gate.lock`，也不可為了處理整個目錄而繞過此限制。

## 正式操作步驟

以下所有命令都在 `ctl-host-old` 的一般 shell，以 `execuser` 執行；兩帳號驗收另依下節指定。路徑以審查通過、合併後的 `/home/repo_owner_acct/acme-arch` 為準。開始前取得安裝、切換及資料庫寫入所需批准；本手冊、Lead 決定與預覽都不是批准。

### 1. 確認空檔與身分

通知所有其他主控停止 `bd`、兜底腳本及讀取 Beads 的常駐工具，逐一記錄其停止確認及時間；確認所有相關程序與其他命名空間都已停用，直到驗收結束才恢復。不要只憑程序查詢結果推斷其他人已停止；有未回覆者、未知程序或不可見的命名空間就停下。避開 2026-10-28 02:00～05:00。

在 `ctl-host-old` 以 `execuser` 執行，確認主機、使用者及群組；容器檢查須輸出 `none`，退出碼為 1。程序查詢退出碼 1 表示該視圖沒有同名程序，其他錯誤要釐清：

```bash
/usr/bin/hostname -s
/usr/bin/whoami
/usr/bin/id
/usr/bin/systemd-detect-virt --container
/usr/bin/pgrep -a -x bd
/usr/bin/which bd dolt systemctl git getfacl setfacl
```

確認帳號實際具備群組 `1005`，且可使用下列相依命令：`/home/execuser/.local/bin/bd` 1.3.1、`/home/execuser/.local/bin/uv`、Python 3.14、`/usr/bin/git`、`/usr/bin/getfacl`、`/usr/bin/setfacl`、`/usr/bin/fuser` 或 `/usr/bin/lsof`、`/usr/bin/systemctl`、`/usr/bin/cp`、`/usr/bin/du`。工具呼叫子程序時使用 PATH；核對上述查詢指向預期執行檔，若 `dolt` 尚未安裝，先完成第 2 步再重新核對。依操作帳號實際權限確認狀態目錄可用；不修改 `.beads/**` 的 owner、group、mode 或 ACL。

在 `ctl-host-old` 以 `execuser` 讀回 Linger 與 unit；Linger 須為 `yes`。unit 若已存在，先核對來源及用途，不覆蓋或逕行停止：

```bash
/usr/bin/loginctl show-user execuser -p Linger
/usr/bin/systemctl --user show acme-beads-server.service --property=LoadState --property=ActiveState --property=UnitFileState --property=FragmentPath
```

### 2. 取得並核對 Dolt 2.6.1

2026-10-28 改用 2.6.1：隔離測試用的是 2.6.0。bd 1.3.1 內建的 Dolt 是 2026-08 的版本，測試時已是跨版本組合（含事後退回由伺服器備份還原回內嵌）；2.6.1 是 2.6.0 三天後的修補版，內容為 SQL 引擎修正與儲存層記憶體修正（日誌寫入緩衝改按需配置、GC 封存字典去重），見官方 release 說明。工具程式沒有綁定 Dolt 版本。

取得安裝批准後，在 `ctl-host-old` 以 `execuser` 建立專用暫存目錄，下載官方 release 與 release API 的資產資訊：

```bash
dolt_stage=$(/usr/bin/mktemp -d /home/execuser/.local/state/acme-beads-dolt-2.6.1.XXXXXX) &&
  [[ -n "$dolt_stage" && -d "$dolt_stage" ]] &&
  /usr/bin/printf '暫存目錄：%s\n' "$dolt_stage" &&
  /usr/bin/curl -fLsS https://api.github.com/repos/dolthub/dolt/releases/tags/v2.6.1 -o "$dolt_stage/release.json" &&
  /usr/bin/curl -fLsS https://github.com/dolthub/dolt/releases/download/v2.6.1/dolt-linux-amd64.tar.gz -o "$dolt_stage/dolt-linux-amd64.tar.gz"
```

兩次下載都須成功。原先保存的 GitHub release asset digest 是 `sha256:5fcbc6f4f7152617b8b122855155e05b0785f595a96e8966fac63e104b3e7610`；它是官方 API 的 asset digest，不是獨立雜湊檔。以下在 `ctl-host-old` 以 `execuser` 比對本次官方 digest、紀錄值與下載檔，全部一致才取出指定執行檔。任何錯誤、digest 缺失或不一致都停止：

```bash
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B -c 'import hashlib,json,sys; want="5fcbc6f4f7152617b8b122855155e05b0785f595a96e8966fac63e104b3e7610"; data=json.load(open(sys.argv[1],encoding="utf-8")); assets=[a for a in data["assets"] if a["name"]=="dolt-linux-amd64.tar.gz"]; assert len(assets)==1 and assets[0].get("digest")=="sha256:"+want; assert hashlib.file_digest(open(sys.argv[2],"rb"),"sha256").hexdigest()==want; print("release digest 與下載檔一致")' "$dolt_stage/release.json" "$dolt_stage/dolt-linux-amd64.tar.gz" && /usr/bin/tar -xzf "$dolt_stage/dolt-linux-amd64.tar.gz" -C "$dolt_stage" --strip-components=2 dolt-linux-amd64/bin/dolt
```

在 `ctl-host-old` 以 `execuser` 安裝；若目的地已存在或是符號連結，停止並核對，不覆蓋。安裝後比較執行檔內容與版本；保留暫存目錄直到核對與保管完成。

```bash
if [[ -e /home/execuser/.local/bin/dolt || -L /home/execuser/.local/bin/dolt ]]; then
  /usr/bin/printf 'dolt 已存在，停止並核對\n'
else
  dolt_candidate=$(/usr/bin/mktemp /home/execuser/.local/bin/.acme-dolt-2.6.1.XXXXXX) && [[ -n "$dolt_candidate" && -f "$dolt_candidate" ]] && /usr/bin/install -m 0755 "$dolt_stage/dolt" "$dolt_candidate" && /usr/bin/ln -T -- "$dolt_candidate" /home/execuser/.local/bin/dolt && /usr/bin/rm -- "$dolt_candidate" && /usr/bin/cmp "$dolt_stage/dolt" /home/execuser/.local/bin/dolt && /home/execuser/.local/bin/dolt version
fi
```

若原本已有執行檔，不執行上述安裝分支；核對版本及與已驗證執行檔的內容一致後才能繼續。暫存檔與目的地同目錄，`ln` 不覆蓋已出現的目的地；失敗後保留並核對精確暫存路徑。替換既有執行檔需另定備份、回復及適用授權。

### 3. 預覽與準備狀態目錄、服務

在 `ctl-host-old` 以 `execuser` 執行只預覽命令。狀態目錄不必因預覽而先建立：

```bash
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/switch.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa
```

預覽讀取目標 metadata、目錄身分及 `/proc` 程序資訊，並印出「退回程序可見性：通過」或「未通過；不得套用」。它不執行 `bd`，因此不會因預覽觸發 `export.auto`、改寫 `issues.jsonl` 或開啟 Dolt 鎖。若已是 server 模式，還會讀狀態紀錄並呼叫 PATH 中的 `systemctl` 讀服務 PID；它不直接連 Dolt。`-B` 避免 Python 在工具目錄寫 bytecode，uv 自身仍可能使用使用者快取與暫存檔；本次沒有對真實 repo 執行預覽，詳見 `docs/records/acme-arch-yofa/evidence-r1/r2c/preview-analysis.txt`。預覽沒有執行全部套用檢查；不符或讀不到就停止。

切換、兩種退回及再次切換準備會在異動前檢查程序可見性，持有工作區 gate 鎖並用 `fuser` 或 `lsof` 檢查資料樹；工具不存在或檢查失敗就停止。切換前要求現有 `.beads.gate.lock` 可供鎖定；若不存在，停止並交 Lead 查明，不自行刪除或改名 gate。服務運行時，退回預檢只排除經身分、命令與監聽埠核對的服務 MainPID；停服務後仍重新確認服務 inactive／failed、MainPID 為 0 且資料樹無人使用。

不論程序屬於哪個帳號，只要 `fd` 讀不到，便改查 `comm` 與 `cmdline`：存活程序看起來是 `bd` 或 `dolt` 時拒絕，名稱讀不到也拒絕；`fd` 權限不足且可確認為殭屍時予以略過，其他帳號的名稱仍先受檢查。執行帳號的 `fd` 可讀時仍完整檢查 `fd`、`maps`、`cwd`、`root` 與 `exe`；其他帳號的程序仍會檢查名稱。這依賴本機所有 `bd` 都經 shim 以 `execuser` 執行（其他帳號透過 `sudo -u execuser`），Dolt 由同帳號的 systemd user service 啟動：執行一般程式經正常 execve 後預期可傾印，工具可讀取其 `fd` 並由 `fuser`／`lsof` 查到。Lead 已在現場確認 `execuser` 執行的 `bd` 可讀 `fd`；另一帳號經 shim 的情況仍須在正式驗收讀回。任何帳號若把不可讀的 `bd` 或 Dolt 改名執行，名稱判斷可能無法辨識。程序與掛載命名空間、檢查後再開檔的時差也有限制，仍須依前述協調停用所有相關工作。Lead 需在現場一般 shell 預覽並核對結果。

三個入口若發現下方驗收函式列出的任何選庫環境變數已設定（包含空值），會列出名稱並停止，不印出值；目標 `.beads/.env` 或 `.beads/redirect` 存在時也停止。先查明來源並由操作者處理，不可讓 `bd` 選到其他資料庫。

取得相應批准後，在 `ctl-host-old` 以 `execuser` 準備狀態目錄。這裡保存原 metadata、伺服器樹和作業副本，不能放在 `.cache`；必須與 `.beads` 同檔案系統，owner 是 `execuser`、group 是 `1005`、mode 是 `2770`。若目錄已存在或是符號連結，停止並核對，不覆蓋：

```bash
if [[ -e /home/execuser/.local/state/acme-beads-yofa || -L /home/execuser/.local/state/acme-beads-yofa ]]; then
  /usr/bin/printf '狀態目錄已存在，停止並核對\n'
else
  /usr/bin/install -d -m 2770 -g 1005 /home/execuser/.local/state/acme-beads-yofa
fi
/usr/bin/stat -c '%n %u:%g %a' /home/execuser/.local/state/acme-beads-yofa
/usr/bin/df -P /home/repo_owner_acct/acme-arch/.beads /home/execuser/.local/state/acme-beads-yofa
```

取得 unit 安裝批准後，在 `ctl-host-old` 以 `execuser` 安裝經審查範本；若目的地已存在或是符號連結，停止並核對：

```bash
if [[ -e /home/execuser/.config/systemd/user/acme-beads-server.service || -L /home/execuser/.config/systemd/user/acme-beads-server.service ]]; then
  /usr/bin/printf 'unit 已存在，停止並核對\n'
else
  unit_candidate=$(/usr/bin/mktemp /home/execuser/.config/systemd/user/.acme-beads-server.XXXXXX) && [[ -n "$unit_candidate" && -f "$unit_candidate" ]] && /usr/bin/install -m 0644 /home/repo_owner_acct/acme-arch/tools/beads-server/acme-beads-server.service "$unit_candidate" && /usr/bin/ln -T -- "$unit_candidate" /home/execuser/.config/systemd/user/acme-beads-server.service && /usr/bin/rm -- "$unit_candidate" && /usr/bin/cmp /home/repo_owner_acct/acme-arch/tools/beads-server/acme-beads-server.service /home/execuser/.config/systemd/user/acme-beads-server.service && /usr/bin/systemctl --user daemon-reload && /usr/bin/systemctl --user enable acme-beads-server.service
fi
```

候選檔與 unit 位於同一目錄；若目的地在檢查後出現，`ln` 會失敗而不覆蓋。中途失敗時保留並核對候選檔與 unit，不能當成安裝成功。

在 `ctl-host-old` 以 `execuser` 讀回，確認 unit 是 `enabled` 且服務是 `inactive`；先釐清 failed 或其他狀態，不自行強行啟動：

```bash
/usr/bin/systemctl --user is-enabled acme-beads-server.service
/usr/bin/systemctl --user is-active acme-beads-server.service
```

### 4. 套用與驗收

確認所有主控停用、空間檢查及上述前置條件通過，並取得正式套用及必要資料庫寫入批准後，在 `ctl-host-old` 以 `execuser` 執行：

```bash
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/switch.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa --apply --reviewed
```

保存輸出及 `/home/execuser/.local/state/acme-beads-yofa/current/operations.log`。工具會印出失敗時的立即退回命令；`切換讀回與權限檢查通過` 表示腳本內檢查完成，仍須完成下節正式驗收。任何步驟失敗先停止，保留狀態、原樹與備份，依下方退回條件處理。

## 正式切換後驗收

此版本須經審查、合併，安裝及切換也須具備適用授權。切換完成後，繼續保持其他主控停止使用，記錄主機、時間、帳號與每項讀回；以下資料庫測試寫入須先取得使用者明確批准，Lead 決定不算使用者批准。

在 `ctl-host-old` 的 Bash 中，`execuser` 與 `repo_owner_acct` 各自在自己的 shell 定義以下檢查函式；它先拒絕選庫環境變數，再進入目標 repo 並讀回工作區及 Dolt 身分。`bd where --json` 與 `bd dolt show --json` 是 bd 1.3.1 提供的命令；只要位置、資料庫、連線或讀回結果不符就停止。`dolt show` 回報的是選定的設定與伺服器連線探測，不能單獨證明資料內容；仍須完成下方跨帳號資料讀回及實際程序連線驗收。shell 函式只供本次驗收使用，不修改設定檔。

```bash
yofa_verify_target() {
  local yofa_name yofa_where yofa_dolt
  for yofa_name in BEADS_DIR BEADS_DB BD_DB BEADS_DOLT_SERVER_DATABASE BEADS_DOLT_SERVER_HOST BEADS_DOLT_SERVER_PORT BEADS_DOLT_PORT BEADS_DOLT_SERVER_SOCKET BEADS_DOLT_SERVER_MODE BEADS_DOLT_SHARED_SERVER BEADS_DOLT_PROXIED_SERVER BEADS_DOLT_DATA_DIR BEADS_SHARED_SERVER_DIR BEADS_CENTRAL_CONFIG BEADS_PROXIED_SERVER_CONFIG BEADS_PROXIED_SERVER_ROOT_PATH BD_BACKEND BD_DATABASE_BACKEND BD_DOLT_HOST BD_DOLT_PORT BD_DOLT_SHARED_SERVER BD_DOLT_DATA_DIR BD_DOLT_DATABASE BD_DOLT_MODE BD_DOLT_SERVER_HOST BD_DOLT_SERVER_PORT BD_DOLT_SERVER_SOCKET BD_DOLT_SOCKET BD_DOLT_PROXIED_SERVER BEADS_DOLT_AUTO_START BEADS_DOLT_CREDENTIAL_COMMAND BEADS_PRODUCTION_PORT BEADS_SKIP_IDENTITY_CHECK BEADS_TEST_MODE BEADS_TEST_SERVER; do
    if [[ -v "$yofa_name" ]]; then /usr/bin/printf '已設定 %s，停止\n' "$yofa_name"; return 1; fi
  done
  cd /home/repo_owner_acct/acme-arch || return 1
  /usr/bin/pwd -P || return 1
  [[ "$(/usr/bin/pwd -P)" == /home/repo_owner_acct/acme-arch ]] || return 1
  yofa_where=$(/home/repo_owner_acct/acme-arch/tools/shims/bd --readonly where --json) || return 1
  yofa_dolt=$(/home/repo_owner_acct/acme-arch/tools/shims/bd --readonly dolt show --json) || return 1
  /home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B -c 'import json,sys; w=json.loads(sys.argv[1]); d=json.loads(sys.argv[2]); assert w.get("path")=="/home/repo_owner_acct/acme-arch/.beads" and not w.get("redirected_from"); assert d.get("backend")=="dolt" and d.get("database")=="acme_arch" and d.get("embedded") is False and d.get("host")=="127.0.0.1" and d.get("port")==13307 and d.get("connection_ok") is True; print("工作區、資料庫 acme_arch 與 127.0.0.1:13307 已讀回")' "$yofa_where" "$yofa_dolt"
}
```

在 `ctl-host-old` 以 `execuser` 執行；記錄工作目錄及結果：

```bash
yofa_verify_target
```

在 `ctl-host-old` 以 `repo_owner_acct` 執行；先在此帳號的 Bash 定義同一函式，再記錄工作目錄及結果。shim 會降至 `execuser` 執行 `bd`，但不會替呼叫者切換目錄：

```bash
yofa_verify_target
```

正式驗收時，另在 `repo_owner_acct` 透過 shim 執行 `bd` 的同時，由 `execuser` 找到該 `bd` 的 PID，讀回 `/proc/<PID>/fd` 是否可列出；記錄帳號、PID、時間與結果。未捕捉到程序或 `fd` 讀不到就停止並交 Lead。

兩個帳號都通過後，以下每次直接 `bd`／shim 的驗收與設定讀回，先在同一 shell 再執行此函式；函式或讀回失敗就停止。測試寫入前另取得使用者批准。

1. 指定兩個實際使用帳號，各以自己的身分透過 `/home/repo_owner_acct/acme-arch/tools/shims/bd` 完成獲批准的測試寫入，並由另一帳號讀回同一筆資料；記錄命令、退出碼、資料及帳號。shim 會讓非 `BD_OWNER` 帳號經 sudo 以 `BD_OWNER` 執行；核對兩次的實際執行身分。在命令執行期間由 `BD_OWNER` 以 `/usr/bin/ss -tnp` 讀取連線與程序，記錄兩次實際遠端 host／port 是否為 `127.0.0.1:13307`；若命令太快而沒有捕捉到連線，延長觀察或採用可查證的程序連線紀錄，讀不到就不放行。
2. 以實際使用身分執行 `/home/repo_owner_acct/acme-arch/tools/shims/bd --readonly export` 到指定的驗收檔，確認成功並核對內容；另讀回 `/home/repo_owner_acct/acme-arch/.beads/issues.jsonl` 的更新時間及內容，與剛才核准的測試資料核對新鮮度。匯出成功不等於既有 JSONL 已更新。
3. 執行 `/home/repo_owner_acct/acme-arch/.agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh`，核對輸出的 Beads 段可讀且與實際任務一致；執行 `/home/execuser/beads-lens/beads-lens --repo /home/repo_owner_acct/acme-arch --snapshot`，確認成功並抽查資料一致。
4. 以 `/home/repo_owner_acct/acme-arch/tools/shims/bd config get dolt.auto-commit` 或該版本可讀回實際值的對應命令記錄 auto-commit；執行 `/usr/bin/systemctl --user is-active acme-beads-server.service` 與 `/usr/bin/systemctl --user is-enabled acme-beads-server.service`，分別確認 `active` 與 `enabled`。
5. 先取得測試寫入及 Git 操作的適用批准，在不影響工作分支的臨時工作樹觸發實際使用、會呼叫 `bd` 的 Git hook（例如以核准的空 commit 觸發 pre-commit）；沿用現場實際 hook 路徑與 shim，不用測試替身。記錄 hook 名稱、執行帳號、退出碼及 stderr，並以可查證的程序連線紀錄讀回它實際連到 `127.0.0.1:13307`。僅有 commit 成功不夠：hook 可能因逾時、未初始化或找不到 `bd` 而跳過；未觀察到呼叫與連線、出錯或被跳過都不放行。測試 commit 留在臨時工作樹，不 push；清理按其授權及專案規則處理。

取得適用批准後，在 `ctl-host-old` 以 `execuser` 執行以下讀回。驗收匯出檔若已存在或是符號連結就停止、不覆蓋；`bd` 即使以 readonly 查詢仍可能開啟資料庫及鎖，並寫出指定的匯出檔。

```bash
yofa_verify_target && if [[ -e /home/execuser/.local/state/acme-beads-yofa/acceptance-export.jsonl || -L /home/execuser/.local/state/acme-beads-yofa/acceptance-export.jsonl ]]; then
  /usr/bin/printf '驗收匯出檔已存在，停止並核對\n'
  /usr/bin/false
else
  /home/repo_owner_acct/acme-arch/tools/shims/bd --readonly export -o /home/execuser/.local/state/acme-beads-yofa/acceptance-export.jsonl
fi &&
/usr/bin/stat -c '%n %y %s' /home/repo_owner_acct/acme-arch/.beads/issues.jsonl /home/execuser/.local/state/acme-beads-yofa/acceptance-export.jsonl &&
/usr/bin/bash /home/repo_owner_acct/acme-arch/.agents/skills/herdr-bd-workflow/scripts/herdr-agents-status.sh &&
/home/execuser/beads-lens/beads-lens --repo /home/repo_owner_acct/acme-arch --snapshot &&
yofa_verify_target && /home/repo_owner_acct/acme-arch/tools/shims/bd config get dolt.auto-commit &&
/usr/bin/systemctl --user is-active acme-beads-server.service &&
/usr/bin/systemctl --user is-enabled acme-beads-server.service
```

以上全數通過且驗收紀錄經 Lead 確認後，才恢復其他主控使用。任何項目失敗或讀不到就保持停用、保存證據並交 Lead；退回前依是否已有寫入選擇相應路徑。

### 5. 失敗時退回

先停止所有相關 `bd` 並保留整個狀態目錄、原樹、伺服器樹及備份。伺服器指紋與切換完成時一致、沒有後續寫入，才使用立即退回；資料已變則立即退回會拒絕。服務為 `inactive` 或 `failed`、MainPID 為 0 時，工具會先確認資料樹未被程序使用，再離線核對完整指紋；沒有 `fuser`／`lsof`、程序資訊讀不到或資料漂移都會停止。

取得相應批准後，在 `ctl-host-old` 以 `execuser` 先預覽，再執行立即退回：

```bash
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/rollback.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa --immediate &&
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/rollback.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa --immediate --apply --reviewed
```

已有伺服器寫入時，使用事後退回以保留該資料。它會明確執行 Dolt commit，須取得相應資料庫寫入批准；服務停止或資料狀態不符其前置條件時停止並交 Lead 判斷。

取得相應批准後，在 `ctl-host-old` 以 `execuser` 先預覽，再執行事後退回：

```bash
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/rollback.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa --after-write &&
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/rollback.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa --after-write --apply --reviewed
```

任一退回中斷時保留所有資料與紀錄，用同一套用命令續跑；檢查點、身分、指紋或權限漂移則停止並交 Lead。成功會印出完成訊息，服務已 disable；在 `ctl-host-old` 以 `execuser` 讀回服務狀態與紀錄，確認沒有 active 程序且為 disabled：

```bash
/usr/bin/systemctl --user is-active acme-beads-server.service
/usr/bin/systemctl --user is-enabled acme-beads-server.service
```

立即退回後再次切換前，經批准重新 enable。事後退回後須先在服務 inactive／disabled 時封存保留原樹；先預覽，再以相同條件套用。若狀態為 failed，先釐清服務問題及取得適用授權，不把 failed 當成可封存的 inactive。

取得相應批准後，在 `ctl-host-old` 以 `execuser` 執行：

```bash
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/prepare-reswitch.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa &&
/home/execuser/.local/bin/uv run --offline --python 3.14 --no-project /home/execuser/.local/share/uv/python/cpython-3.14.6-linux-x86_64-gnu/bin/python3.14 -I -B /home/repo_owner_acct/acme-arch/tools/beads-server/prepare-reswitch.py --repo /home/repo_owner_acct/acme-arch --state /home/execuser/.local/state/acme-beads-yofa --apply --reviewed &&
/usr/bin/systemctl --user enable acme-beads-server.service &&
/usr/bin/systemctl --user is-enabled acme-beads-server.service
```

原樹會封存在該次 `/home/execuser/.local/state/acme-beads-yofa/completed-*/reswitch-saved-tree`；中斷以同一封存套用命令續跑，不能自行刪除或改名 gate。確認封存完成、服務 enabled 而仍 inactive 後，才依第 4 步再次切換。

### 6. 通知其他主控

正式驗收全數通過、Lead 放行後，告知其他主控：`bd` 改連本機 Dolt 伺服器 `127.0.0.1:13307`，service 名稱是 `acme-beads-server.service`。本次唯讀設定檔於 2026-10-27 顯示 `export.auto: true`；驗收時須重新讀回設定檔值，並逐一核對各主控執行環境是否以 `BD_EXPORT_AUTO` 覆寫。`bd config get export.auto` 讀的是 YAML 值，不能單憑它宣稱各程序的實際生效值；有覆寫或無法確認就記為待釐清，另核對 `issues.jsonl` 新鮮度。將已確認的值通知他們，不自行更改設定。

在 `ctl-host-old` 以 `execuser` 查看服務狀態及實際 export 設定；查詢 Beads 前須在批准與停用協調範圍內：

```bash
/usr/bin/systemctl --user status acme-beads-server.service
yofa_verify_target && /home/repo_owner_acct/acme-arch/tools/shims/bd config get export.auto
/usr/bin/printenv BD_EXPORT_AUTO
```

`printenv` 退出碼 1 表示該 shell 未設定此變數；其他主控須在各自實際執行 `bd` 的環境檢查，不能用這個 shell 的結果代替。

若 server 模式的 `dolt.auto-commit` 實際值是 off，Git 同步前先按適用批准執行以下命令；同步與 push 仍需各自具備適用授權。

在 `ctl-host-old` 以 `execuser` 執行：

```bash
yofa_verify_target && /home/repo_owner_acct/acme-arch/tools/shims/bd dolt commit
```
