<!--
來源：docs/agents/issue-tracker.md（來源提交 90b16a6e）的最後兩節「本機群組共用權限」「單一執行帳號」。選用組：多帳號共用。
和來源不同的地方：來源專案的專案目錄、兩個帳號名稱與群組名稱換成 <專案>、<帳號一>、<帳號二>、<群組> 佔位字。
-->

## 本機群組共用權限

`<專案>/.beads` 由 `<帳號一>` 與 `<帳號二>` 透過 `<群組>`
群組共用，因此目錄採 `2770`、可執行檔採 `0770`，不使用只允許單一 owner 的
`0700`，也不得恢復為 world-writable 的 `2777`／`0777`。

`tools/shims/bd` 只過濾本 repo 已確認的 `0770` 單使用者建議；若權限變成其他
模式，或 `bd` 產生其他錯誤，訊息與退出碼仍須原樣保留。

shim 生效的前提是每個帳號的 `PATH` 都要指到它。Git hooks 呼叫的是裸 `bd`
而非絕對路徑，所以 hooks 會跟著 `PATH` 走。這個設定是 **per-account** 的，
不會因為某個帳號設好就全機生效——`<帳號一>` 在 `~/.zprofile` 與 `~/.zshrc`
前置了 shim 路徑，其他帳號必須各自設定，或在自己的 `~/.local/bin/bd` 放一個
指向 shim 的 symlink。

任何帳號的 `~/.local/bin` 底下不得留舊版 `bd` 實體檔。那會同時繞過 shim 的
帳號收斂與版本一致性，症狀是 `0770` 警告未被過濾，加上讀不到 manifest 的
permission denied。用 `type -a bd` 確認第一順位是 `tools/shims/bd`。

## 單一執行帳號

群組共用只解決目錄與既有檔案的存取，解決不了 bd 自己建立的檔案。Dolt 的
`noms/manifest` 與 bd 的 `*.gate.lock` 都以 `0600` 建立，owner 是當下執行 bd
的帳號，而 manifest 每次資料庫寫入都會被整個換掉。兩個帳號輪流用時，後寫的
人獨佔 manifest，另一個人下次開資料庫就是 permission denied。setgid 只傳遞
群組不傳遞 mode，POSIX default ACL 只能遮蔽不能放寬，因此目錄層級無解；上游
也明確不支援 cross-user shared root（`internal/workspacegate/gate.go:205`）。

因此 `tools/shims/bd` 會把所有執行收斂到 `BD_OWNER`（目前是 `<帳號一>`）。
本人執行時直接呼叫，其他帳號經 `sudo -n -u` 轉發。這需要對應的 sudo 規則；
沒有規則時 `sudo` 直接報錯，不會靜默退回會製造權限漂移的舊行為。

Agent 不得為了繞過這個機制改用 `/home/<帳號一>/.local/bin/bd` 絕對路徑，也
不得依既有規則對 `.beads` 執行 `chmod`、`chown` 或 `setfacl`。
