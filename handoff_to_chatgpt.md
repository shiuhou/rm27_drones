# RK3576 rk1／UART6 飛控接入交接

**2026-12-02 接續：SSH ACCESS BLOCKED；使用者確認 rk1=linaro@10.4.178.206，飛控接 UART6（非 USB）。** 本工作站預設經 Meta，SSH exit 255／對端關閉；`ssh -B wlp5s0` 8 s 逾時，SO_BINDTODEVICE=wlp5s0 的 TCP 8.008 s 逾時。沒有經身份驗證的板端登入，不能判定飛控通訊成功。歷史 `serial-getty@ttyS6` 配置會與 UART6 飛控爭用，當前服務狀態尚未讀取；恢復 SSH 後先唯讀查 `systemctl is-active serial-getty@ttyS6`、串口占用及實際 baud／接線，再決定必要的串口角色切換，不直接啟動 reader。沒有發送飛控指令、修改參數、注入定位、改 DT、重刷或重啟。證據 `artifacts/rk1-access-20261202T065328Z/summary.json` 為本輪工具結果轉錄，非封包擷取。H1 仍 PARTIAL／接入 BLOCKED；後續 Camera＋raw IMU／PC OpenVINS 目標不變。

本輪沿用 onboard/.agents/plans/plan_sensor_pipeline_01.md 的 §0，不新增計畫。RM27 是 UAV 視覺與自主系統研究，當前第一交付仍為來源／時間／標定可追溯的 Camera＋raw IMU 記錄，以及 PC 離線 OpenVINS 診斷。順序保持系統→相機→IMU→時間→標定→PC 離線→快慢比較→RK3576 replay/live→並行及共同座標→另定 PX4 融合／受控飛行；接上飛控不代表授權融合或飛行。

繼承證據：V0 載板 Debian 12 ARM64、kernel 6.1.141，AIC8800D80 SDIO Wi-Fi／SSH／單次重啟自動連線歷史 PASS；UART6 曾配置 115200 8N1 getty，UART0／1500000 為原開發板 DEBUG。這些不是本輪重驗，UART6 的登入 baud 也不證明飛控 baud。來源 docs/notes/rk3576_carrier_wifi.md、deploy/rk3576/carrier_v0/README.md 及 artifacts/rk3576-usb-access/。Type-C 交硬體組改版。

本輪實際動作：核對本機狀態、既有計畫、三種指定 IP 的有界連線與本機路由；保留 StrictHostKeyChecking=yes／既有 HostKeyAlias，沒有登入板端。主機 wlp5s0 是 10.4.135.84/22，預設到目標走 Meta 198.18.0.2。失敗無法區分 rk1 在線狀態、網路隔離或其他連通問題；不將 Meta 認定唯一根因。已確認 IP 無需再要求使用者重報。

紀錄時 root HEAD 039170c3ec858fea7532e97ca70ae6dfa510d4af；本次沒有 commit／push，既有 dirty 工作及其他任務提交保留。僅更新原計畫、筆記、ROADMAP、report 與本固定 export，保存有界診斷摘要。文件差異及摘要檢查，不跑飛行或算法測試。

剩餘限制：飛控型號／協定／baud／當前 getty 占用及資料輸出都尚未實讀。OS04A10、原理圖 ICM-45686 實裝／raw producer、曝光與採樣時間、clock mapping、標定和真資料 VIO 仍未資格化。不以飛控遙測冒充獨立 raw IMU，不以 host receipt 或影片 FPS 冒充採樣／曝光。下一個有判別力輸入是可用的網路接入路徑；登入後先查 ttyS6 角色及占用，避免兩個程序爭用。
