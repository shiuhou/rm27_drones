# RM27 Onboard — SPEC

版本：1.1｜日期：2026-11-10｜狀態：需求基準；不代表程式已實作或板端已驗收。

本文件定義完整機載系統需求；本輪只執行 ROADMAP 的 **ONB-P0／ONB-P1**。這些編號不對應 RL 研究計劃的 Phase 0／1。

## 1. 目標與已確認選擇

依使用者 2026-11-12 澄清，Onboard 屬於機器人自主系統研究，涵蓋無人機視覺感知、自主飛行仿真與機載整合。「裝甲板」是目標物名稱，「撞擊」在任務描述中指指定相對姿態下的接觸。研究定位、術語及競賽資料的關係以[總倉整合文件](../../../docs/INTEGRATION.md#research-positioning)為準。

2026-11-11 起，RK3576 是唯一機載目標；M3C 不再部署或作為驗收平台。
既有 release 的軟體來源與量測按原配置保留。

建立可部署至 RK3576 的機載自主計算系統，支援：自主起飛 → 綠燈搜尋／Tracking → 導航與有效交接 → 敏捷接近及指定接觸 → 飛行與估計恢復 → 重新獲取目標。返庫、精確降落、自動補能不是本文件當前的必要賽季交付。

RK3576 負責高層感知、定位、決策與策略推理；獨立 MCU／PX4 保留姿態、角速度與執行器控制及失聯保護。不存在「RK3576 掉線就必定能懸停」的預設保證。

| 項目 | 已確認基準 |
|---|---|
| 原始碼與工程 | `rm27_drones` 總倉 → 根目錄 `onboard/` C++ 核心、Hybrid 子工程；既有 `rm27/` 保留原職責 |
| 打包與安裝 | `deploy/rk3576` → 板端 `/opt/rm27`；不另建獨立機載倉庫 |
| 開發方式 | PC 為源碼與正式配置基準；RK3576 運行、測試、Debug |
| 本輪相機 | USB UVC，目標 1080P；具體模組、格式及 FPS 待實際協商 |
| 本輪飛控 | PC 上的 PX4 SITL；板端 MAVLink／UDP、monitor-only |
| 使用者提供的板端快照 | RK3576、Debian 12、ARM64、kernel 6.1.141、約 3.8 GiB RAM、64 GB eMMC |
| 正式載板 | 尚未完成；前／下視相機、獨立 IMU、安裝與時序需另行驗證 |

板端快照不是重新稽核結果。未確認項保持未知；不得用舊 BOM 補齊。

## 2. 需求

### ONB-REQ-001 — 所有權與可移植性

源碼與正式文件在 PC 管理的總倉／component 中維護；算法不複製到 runtime。硬體差異隔離於 adapter 與配置，不散落設備路徑、IP、校準值。正式安裝不依賴總倉、原始碼工作區、訓練環境或開機下載 submodule。

### ONB-REQ-002 — Hybrid 工程

Onboard 為有真實功能的 C++ 核心工程；Python 可承擔工具及適合保留的 runtime／算法適配。不為語言統一重寫已驗證實現。各語言依賴均須可建置、打包與追溯；ROS 2、Docker、GPU／NPU 加速不作初版強制前置。

### ONB-REQ-003 — 部署與版本

部署包只收錄必要 executable、library、Python 組件、模型、資源與配置，以清單組裝。記錄 root／實際使用 component revisions、dirty 差異身份、toolchain／ABI、依賴、配置／模型 hash 及產物身份。受依賴的 BSP library 必須明確記錄，不默認全部可打包替換。

正式位置是 `/opt/rm27`；源碼、build、錄製資料在外部工作區。板端修正回傳 PC 後重建；不得原地修改已安裝 release。正式預設配置與本機覆寫分離，禁止將憑證、私鑰或 Wi-Fi 密碼寫入版本庫／manifest。

### ONB-REQ-004 — Frame 與時間來源

每幀可追溯 camera／source ID、stream epoch、application sequence、可取得的來源序號、尺寸／format／stride、buffer lifetime、原始時間與單位／clock domain／事件語義、host receipt、處理時間及 calibration ID。未知欄位明確標未知。

保存模式請求值與實際協商值。來源缺幀、應用主動跳幀、重啟是不同事件，分別計數；來源無法提供缺幀證據時不能報成零缺幀。接收時間不是曝光時間，改單位不會提高時間精度。

### ONB-REQ-005 — 目標感知

重用既有綠燈檢測／Tracking；每筆結果對應實際輸入幀，區分新量測、預測、失鎖與重新獲取。未標定相機只產生有依據的像素觀測；角度、距離與完整相對 pose 必須有相應校準／幾何來源。

目標觀測不等於自身定位，也不自動取得控制有效性。既有契約不支援某種觀測時，明確增加經審查的表示／adapter，不用有效的零向量補缺值。

### ONB-REQ-006 — 有界資料流與效能

佇列、影像緩衝、重試與記錄均有配置上限及可觀測計數。Tracking 可採 latest-frame；未來 IMU／VIO 採各自有序且可偵測遺失的策略。不可覆寫消費者正在使用的 buffer，也不可在卡頓後執行過期命令。

正常 monitor 路徑不因慢記錄、慢算法或非必要模組而無限阻塞。先量測 CPU／RSS、frame age、耗時分位數、queue depth、溫度與持續運行，再決定 affinity、優先級及硬體加速。

### ONB-REQ-007 — Runtime 與健康

提供可用的配置檢查、啟停、status、record／replay；doctor 不改設備配置。程序存活、鏈路存活、資料有效是不同狀態。重啟使相關資料 epoch 失效，不自動恢復舊控制命令或飛行任務。

未啟用的可選能力標 `NOT_CONFIGURED`；已啟用但必要輸入缺失應報錯／降級，不能假造成功。

### ONB-REQ-008 — 本輪 MAVLink 權限

ONB-P0／P1 預設 receive-only，可顯式允許 `HEARTBEAT`／`TIMESYNC`；不提供任意訊息透傳。禁止 arming、模式切換、飛行 setpoint、參數寫入、任務上傳及外部 ODOMETRY 注入。限制須在實際發送出口驗證，而非只檢查配置旗標。

來源 system/component、FC 原始時間、板端接收時間、各欄位 freshness／validity 分開保存。heartbeat 不能使所有遙測欄位自動有效。端點明確配置，不盲目廣播或掃描校園網。

### ONB-REQ-009 — 記錄與回放

重用可用記錄格式；保留 payload／資料引用、frame 身份、時序、結果、配置與版本的對應。錄製受時間／幀數及容量限制，不覆蓋原始資料；中斷／不完整記錄明確標記。

回放保留原始時間，另外記錄 replay 執行時間，不能把過期資料重標為即時。重現同一輸入順序與可比較結果；不承諾未驗證的跨平台逐 bit 相同。合成 fixture、dataset replay、真實 USB 與 SITL 證據必須分開。

### ONB-REQ-010 — 正式感測器與校準

後續載板接入需確認 Camera／IMU 的來源身份、採樣與裁剪模式、單位／軸向、樣本完整性、時鐘映射、曝光語義、內外參及 IMU-to-body 安裝。校準／配置變更產生新身份；未驗證的同步或校準不得填成有效值。

### ONB-REQ-011 — Localization

以固定版本 OpenVINS 為首個基線：host dataset → ARM64 同資料回放 → 真實配對資料與校準 → 真實離線 → live single-camera。SchurVINS 保留研究資產，不自動恢復為 runtime 預設。

輸出帶 frame、時間、品質／協方差、tracking status、有效性與 estimator epoch。輸出 pose 不等於可信定位；公開 dataset 成功不等於本機 Camera＋IMU VIO 成功。

### ONB-REQ-012 — State、Observation 與 Policy

未來 State／Observation Builder 須檢查來源時間、frame、品質、有效性與 epoch；有界插值／預測必須有明確方法。Policy artifact 定義 schema、欄位次序、normalization、action 單位、模型 hash 及適用機型；不能只因 shape 相同而相容。

RL 在 PC／伺服器訓練，RK3576 只推理。Navigation 在滿足經驗證的交接條件後才交給 Agile Policy；模型不可用時不得用假策略宣稱完成。

### ONB-REQ-013 — 控制權與恢復

後續只有 Flight Bridge 可以發布正常控制輸出；Navigation、Policy、Recovery 經同一 arbiter／safety gate。命令有來源、序號、frame、單位與 expiry，檢查數值、狀態與授權；外部 ODOMETRY 的 frame、時間、重置及 EKF 融合另行驗證。

姿態恢復、估計恢復與任務恢復分層。MCU 保持獨立保護，人工／緊急保護不能被 Onboard 繞過。開啟控制、HIL 與真機飛行需另行授權及相應驗收，本文件不授權這些操作。

### ONB-REQ-014 — 多相機、SLAM 與完整任務

前視 OS04A10、下視 OV9281 為目前候選方向；非重疊多相機須確認各自模型、時序與共同慣性狀態的融合，不等同傳統 Stereo。穩定單目後再驗證多相機與單路失效行為。

SLAM／重定位按任務收益選用，不與 VIO 競爭向 PX4 發送不連續位姿。重新定位經 frame／epoch／品質檢查後才使用。最終分別驗收搜尋、接近、指定接觸、恢復及重新獲取，不以單個算法指標代替完整任務。

## 3. 共通資料規則

內部使用 SI，Hamilton `wxyz`；`T_parent_child` 將 child 座標映射至 parent。沿用既有經確認的 frame 定義；轉換集中在 adapter，不散落符號翻轉。Linux monotonic、camera／IMU device clock、FC boot time、simulation time 在未驗證映射前不能直接相減；跨 epoch 的差分須拒絕。

真實 USB 影像和 SITL 狀態不是同一物理系統。兩者可同時測調度與通訊，但不能配成 VIO 或聲稱形成視覺閉環。OpenVINS 回放須用同一資料集配套的影像、IMU、校準與時間。

## 4. 當前階段驗收

### ONB-P0 — 工程與交付邊界

| Gate | 必要證據 |
|---|---|
| P0-A | C++ 子工程與必要 Hybrid 依賴能建置；最小安裝程式實際執行版本／配置診斷，不只是空入口。 |
| P0-B | `deploy/rk3576` 以安裝清單產生包；manifest 可對應實際源碼／依賴／配置／產物，不包含整個研發工作區。 |
| P0-C | ARM64 產物在板端 `/opt/rm27` 執行基本檢查，與源碼路徑脫離；缺庫／不相容 ABI 明確報錯。 |
| P0-D | 所有受本輪改動影響的 build／配置／打包測試通過，必要指令與環境可由受追蹤文件恢復。 |

缺板端權限／設備時可完成 host 與 staging 部分；P0-C 保持 NOT_RUN／BLOCKED，不能把 ONB-P0 全部標為已驗收。

### ONB-P1 — USB＋Tracking＋SITL Monitor

| Gate | 必要證據 |
|---|---|
| P1-A | RK3576 真實 USB 取像；模式、frame 身份、時間語義與丟棄計數可觀測；不靜默降低請求模式。 |
| P1-B | 既有綠燈算法實際處理影像；結果對應來源幀；目標出現、消失及重新獲取可檢查。未標定輸出限於像素觀測。 |
| P1-C | 板端收到 PC 真正 PX4 SITL 遙測；資料停更／重新連線能被識別；實際發送出口符合 ONB-REQ-008。 |
| P1-D | 慢算法、相機斷開、SITL 停止、worker 退出後，系統明確降級／停止／有界重試；無無限積壓、使用中 buffer 被覆寫、舊 epoch 資料被當新資料或遺留 worker。 |
| P1-E | 完成有界錄製與同資料回放，資料／結果／版本能關聯；不完整錄製不冒充完整資料。 |
| P1-F | 完成一次板端並行開發測試並報告耗時、queue、CPU／RSS／溫度；更新的部署包能在源碼工作區以外運行。 |

建議首輪用 60 秒錄製與 10 分鐘並行測試，這是開發檢查窗口，不是飛行可靠性門檻。容量、timeout、重試等執行上限在配置中於測試前確定。飛行級 FPS、latency、定位精度等門檻仍待任務／硬體量測，不能事後改標準遷就結果。

OpenVINS dataset replay 是可選並行交付，不是 P1 通過前提，也不能代替 P1-A／B／C。

## 5. 證據與來源

結果區分 PASS、FAIL、NOT_RUN、BLOCKED，至少記錄代碼／配置身份、執行環境、命令、輸入身份、結果與限制。進度在 ROADMAP，執行細節在活動 PLAN；本文件不維護第二份進度表。

本基準來自使用者的 `ONBOARD_ARCHITECTURE.md`、`engineering.md` 與後續已確認的根目錄 `onboard/`、PC／Onboard／deploy／`/opt/rm27` 分工。舊架構文件是來源，不繼續平行維護相同需求；實作前仍須核對本地程式和適用規則。

## 6. ONB-FF1 — 短程首飛程式審閱候選（2026-11-18）

使用者要求先寫第一版供審閱，並確認實機配置／健康／定位／基本飛行四項已完成；
這是使用者確認，不是本輪新量測。載板未到，可先使用開發板。最初授權為本機程式與離線測試；
後續使用者要求開發板對 PC SITL，開機並提供連線位址，範圍擴至隔離板端開發目錄、
雙向模擬遙測與 PC-only PX4 模擬任務。不包含真飛控參數／韌體操作、真機解鎖／飛行或正式安裝。
本項獨立於 P0/P1 monitor，不放寬 ONB-REQ-008 的原發送限制。

- 起飛至距起飛平面 1 m，沿起飛時機頭方向前進 3 m，保持初始航向，在同高終點正常 LAND。
  初始 PX4 位置參考點到地面的垂直高度必須顯式配置；不能把相對機體升高 1 m 冒稱離地 1 m。
- 任務給 PX4 local NED 位置與固定 yaw，不自寫姿態／馬達控制器，不依賴 sysid 的占位慣量。
- 軟體先檢查來源、各欄位 freshness、PX4 估計器旗標、RC、電池、地面及預檢狀態。
  Offboard 與 arming 分別等待實際遙測確認，無自動強制解鎖、重試解鎖或參數寫入。
- 航線參考有速度與加速度限制；到高與到點各連續穩定 3 s 才進下一階段。
  參考依實際跟隨程度減速，為 PX4 起飛反應保留跟蹤餘量；不因模擬失敗放寬偏差閾值。
  1 m／3 m、0.2 m/s、誤差與 timeout 均為待驗證任務候選，不是飛行資格。
- 模式被接管即停止控制，不自動重入。定位過期／重設、越界、電池低、超時或迴圈停頓中止任務。
  若仍有新鮮 heartbeat 且持有 Offboard，可請求正常 LAND；不能通訊時依賴 PX4 自身失聯保護。
  不以參數寫入、空中 DISARM、強制 DISARM 或重啟作為退出方式。
- 正常成功須看到落地及 disarmed。異常後即使落地，任務仍 FAIL；交給人工是 TAKEOVER，不算成功。
- CLI 預設方案與合成演練不開網路；check 零發送；run 同時要求明確執行選項、配置啟用、完整
  安裝高度／電池限值／端點及新紀錄目錄。提供 run 不代表已獲真機執行或板端部署授權。
- 初版 UDP 端點、SYS/COMP 及 receipt-time freshness 需驗證；不自動設定 stream rate。
  標準 LOCAL_POSITION_NED 沒有完整 reset counter，僅能檢出 boot/time regression、
  可觀測位置跳變及收到的 ODOMETRY reset；小幅平滑 reset 和延遲重送仍為限制。
  未驗收 transport、PX4 失效保護及來源時間映射前，不得升格為可飛版本。

驗收分層：本機 state-machine／實際 localhost MAVLink 封包測試；同腳本真實 PX4 SITL；
RK3576 開發板對 PC SITL；最終載板拆槳驗證；另行明確授權的分段飛行。
後四層未做時保持 NOT_RUN，不用合成理想跟隨代替物理模擬或真機證據。

## 7. PC 首飛準備批次（2026-11-23）

使用者授權八項依序實作及本機驗證，目標是可信的 State → 控制 → 失效退出鏈、獨立評價與可重現入口。延續 §6 原高度、距離、速度和退出門檻。模擬通過不等於實機資格；此批次不連 RK3576／4090、不操作真飛控、不發布。

| 順序 | 工作／驗收 |
|---|---|
| 1 | 修復可定位的懸停失敗原因；同一腳本於 PC SITL 上升 1 m、沿初始航向前進 3 m、LAND 且觀察落地與 disarm。 |
| 2 | 將既有數值光流＋測距來源接入上述任務與 142 g ASM2；保存模型身份，未校準慣量／力矩／感測器參數仍是候選。 |
| 3 | 斷訊、延遲、定位失效、重播及人工接管獨立測試；停止過期控制、正確退出或請求 LAND，失敗不得記成功。 |
| 4 | 沿用 ULog 分析入口，識別重複 hash、缺欄、缺段、連續可用區間；可讀取與適合指定辨識 profile 分開。 |
| 5 | 用已保存來源與 SITL 核對 firmware、typed 參數及腳本 hash；未配置或不符不得執行任務，保存逐次版本證據。 |
| 6 | 虛擬串口驗證 MAVLink 收發、碎片、斷線、重連及舊狀態失效；接線、電氣與真機串口另驗。 |
| 7 | 在乾淨隔離環境安裝、啟動與驗證，使用既有打包／測試入口；列出不隨包提供的模型、firmware 及資料。 |
| 8 | 同一既有影像／配對資料比較精度、延遲、丟幀與處理率；缺標註／真值明示，不藉此重啟已停止的算法研究。 |

共同評價必須區分 PASS、FAIL、NOT_RUN、BLOCKED，保留部分觀測及不完整執行的拒收。交付前清理確認可再生的暫存及本輪淘汰路徑，保留原始輸入、有意義的負結果與其他工作修改。
