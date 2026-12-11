# OS04A10 遷移參考包

使用者於 2026-12-02 提供 `RK3576_OS04A10_RM27_reference_20261202.zip`，
原檔位於 `raw/`，身份見 [manifest.json](manifest.json)。附件來源保留；raw 不進 Git。
已核對內部 manifest 23 筆大小／SHA256，archive 共 24 檔（manifest 自身未自列）。

此包是 MaixCAM2／M3C 歷史資料及工具，不含 RK3576 DTS、driver binary、模組 pinout、
原始影像或新板驗收。當前取用與限制見 [相機筆記](../../../docs/notes/openvins_camera_selection.md#2026-12-02-參考包取用)。
現行工具在 `components/rm27_slam/tools/maixcam2/`，VIO 以 owning component 現行入口為準；
不複製舊標定或重開歷史平台部署。
