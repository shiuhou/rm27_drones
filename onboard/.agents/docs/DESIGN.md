# RM27 Onboard — DESIGN

## 現行任務工具 · 主倉 6edecde

```mermaid
flowchart TD
    A["onboard/mission"] --> B["mission_cli"]
    B --> C["mission_replay 回放"]
    B --> D["mission_bench 測試"]
    B --> E["mission_bundle 建包"]
    B --> F["ASM2 或 SIH 仿真"]
```

[回放](../../python/mission_replay.py) 檢查任務決策。[建包](../../../deploy/rk3576/mission_bundle.py) 交付程式與配方。這些分支各自有輸入和輸出，不構成自動起飛流程。

[任務入口](../../mission) 和 [任務編排](../../python/mission_cli.py) 屬於機載工程。[感知回放](../../../rm27/experiments/vision_lab/board_replay.py) 不持有本組命令權。

版本：1.3｜建立：2026-11-12｜文件對齊：2026-11-30｜狀態：實作設計基準，軟體及硬體驗證範圍分別依 ROADMAP 與活動 PLAN。

需求以 [SPEC.md](SPEC.md) 為準；進度以 [ROADMAP.md](ROADMAP.md) 為準。以下工程路徑相對 `rm27_drones` 根目錄。實際檔案按需要建立，不把目錄樹當成功條件。

## 1. 原始碼、構建與目標機

```text
PC / rm27_drones
├── AGENTS.md                      既有總倉工作入口，保留
├── onboard/                       機載 C++ 核心、必要 Hybrid runtime
│   ├── AGENTS.md
│   ├── .agents/docs/              SPEC / DESIGN / ROADMAP
│   ├── .agents/plans/             唯一活動計劃，本地忽略
│   ├── CMakeLists.txt
│   ├── include/                   C++ 公開接口
│   ├── src/
│   ├── python/                    僅在確有 Python runtime 時建立
│   └── tools/                     必要開發／分析工具
├── rm27/                          既有 Python／整合功能，保留原職責
├── components/                    算法所有者；只取本輪實際依賴
├── configs/rk3576/                profile 與正式預設配置
├── deploy/rk3576/                 install targets、打包及安裝
└── tests/onboard/                 共用回歸／整合／目標板測試
             │
             └── ARM64 package → RK3576 /opt/rm27
```

`onboard/` 是源碼子工程，不是新增 Git 倉庫或 Python package 子目錄；CMake 入口為 `onboard/CMakeLists.txt`，測試仍在總倉 `tests/onboard/`。公開執行入口使用下文的 `rm27-onboard`，不要求以既有 `rm27` Python package 啟動新工程。

視覺組 source-only review 包保留此相對布局，但不攜帶 `.git`。
CMake 的顯式 `RM27_SOURCE_MANIFEST` 對應 `release.py build-info --source-manifest`，
使用 `rm27.vision-review-source/1` manifest 核對交付檔案、模式、必要輸入與來源身份。
所有路徑限制在 source root 的 regular files，拒絕 symlink；來源 revision 與實際輸入 hash
分別保留，export 一律是 development，另記 `source_kind`／manifest SHA-256。
未指定該選項時沿用 Git checkout 的既有身份邏輯，不從所在路徑自動猜測來源模式。
這只支援原碼審閱／建置，不增加 runtime 模組、感測器資格或控制權。

總倉可很大，機載建置依賴圖必須小。以 CMake target／package 的明確依賴與 install 清單取代「整倉複製後刪東西」。不引入訓練、場地、CAD、舊飛控基線作為機載啟動依賴，也不依賴開發者的絕對源碼路徑。

C++17＋CMake 是無既有合適入口時的初版預設；使用既有相容構建方式亦可。PC 主導開發，ARM64 可先在板端獨立工作區原生編譯，再逐步增加 PC／CI 交叉構建。原生編譯不改變源碼權威。

### V0 IMU bring-up diagnostic

Before persistent SPI3/BSP integration is qualified, the explicitly invoked
carrier debug tool may temporarily provide CS0-only GPIO SPI. It guards UART3/
CAN1 ownership, leaves INT1/UART6 alone, stops sensor acquisition, removes the
controller and restores pinmux at exit; it never writes boot/DT. This adapter
is not auto-installed or selected as the production runtime producer.
`onboard/src/icm45686_capture.c` implements the Linux HAL for the pinned TDK
portable C driver and bounded raw FIFO capture. `onboard/python/icm45686.py`
checks the SPI/FIFO/CSV/configuration chain and exports the existing VIO raw
IMU schema; VIO's own validator remains the contract authority. Raw device
ticks and host read intervals are separate. Unknown acquisition timing,
clipping/sample-loss counters and sensor→body transform remain unqualified.
Sources, licenses, byte/time bounds and commands live in the
[carrier README](../../../deploy/rk3576/carrier_v0/README.md#icm-45686-有界診斷).

## 2. 初版運行分工

```text
USB / Recorded Frames → Capture → Tracking → 像素觀測與健康資訊
                                           ↘
PC PX4 SITL ── MAVLink/UDP → Flight Bridge → Monitor / Recorder
                                  ↑              ↑
                         Runtime 管理啟停、配置與健康
```

| 邏輯元件 | 初版責任與語言安排 |
|---|---|
| Capture | USB／recorded source、frame metadata、有界 buffer。C++ 為新性能敏感實現的優先選擇；已有符合契約的實現先適配，不先重寫。 |
| Tracking worker | 調用 owning component 的真正 detector／tracker，保持其現有語言；不在 Onboard 寫第二套算法。 |
| Flight Bridge | 獨立於慢視覺工作；整理 SITL 遙測與資料 freshness。既有 adapter 優先，否則可採 pymavlink。 |
| Runtime／Monitor | 配置、生命週期、健康與摘要；可採 Python，不逐幀透過主程序搬運整張影像。 |
| Recorder | 重用既有格式與 recorder；是否獨立程序由已存在實現與 backpressure 需求決定。 |

這是邏輯邊界，不要求第一版建立固定數目的 service。Capture／Tracking 可先同一 vision worker 內運行；當跨程序消費影像時才引入影像 IPC。保留重工作與 Bridge 的故障隔離，不先建立 SLAM、Policy、Recovery 空程序。

OpenVINS 使用獨立 C++ estimator runner。當前 monitor 已有 native pose 的 typed adapter，
可選顯式安裝／世界註冊完成原生姿態到共同 body frame 的座標換算；實測校準及追蹤健康仍須資格化，
輸出維持 `INVALID / UNKNOWN`，不形成可控制的 VIO 狀態。
Runtime 組裝 State／Observation 與被動 Control Arbiter；獨立 FF1 任務入口見下文。
完整 Mission／Recovery Supervisor 留在後續階段。

## 3. 接口與唯一來源

先定位已有 `Frame`、像素觀測、`TargetEstimate`、`LocalizationEstimate` 等權威定義與依賴，再包成小 library／package 或 adapter。沒有必要時不修改語義；需要增加 metadata／觀測種類時，使用明確版本與相容測試，不複製出兩份同名契約。

| 資料 | 初版必要內容 |
|---|---|
| Frame | source／camera ID、sequence、stream epoch、image reference、format／尺寸／stride、時間與 flags、calibration ID（可未知） |
| 像素目標觀測 | 輸入 frame 身份、中心／bbox、來源影像尺寸、量測或預測、track state、分數／不確定性來源；角度與距離各自有效性 |
| VehicleState | system/component、FC boot／來源 epoch、原始與接收時間；姿態、位置、速度等欄位各自 validity／age |
| Health | 程序狀態、最近心跳、最近有效資料、丟棄／錯誤／重啟次數、可用資源指標 |

完整長期契約見 SPEC 的定位、Observation 與控制需求；本輪不猜 Policy vector 維度、正式 IMU 參數或校準值。

內部 frame 與既有契約一致，使用 SI、Hamilton `wxyz`、`T_parent_child`。PX4 FRD／NED 的轉換集中在一個受測 adapter；尚未轉換的值保留其原始 frame 標記。

### 時間與 freshness

原始時間、接收、發布及處理完成時間分開保存。只有 clock／epoch 可比較時才計算差值；否則只報本機接收後 age，標記端到端 sensor latency 未知。相機重連、FC 重啟及 replay 重新開始都需重新識別來源 epoch。

不得把實體 USB 影像與 SITL 的姿態／IMU 組成融合輸入。SITL 暫停、加速或 clock 重置不能被當成真實時鐘連續性。

### IPC 與影像所有權

小訊息優先重用等效 transport；需要新跨語言 IPC 時，預設 Protobuf＋有明確 framing／大小限制的 Unix domain socket。schema 只有一份，C++／Python 從它產生 binding。

跨程序影像用固定容量 shared-memory pool／ring，metadata 傳 offset、尺寸、stride、slot generation 與 frame 身份，不傳程序虛擬地址。必須有明確跨程序同步、獲取／釋放和崩潰回收規則。Tracking 可跳過舊幀，不能覆寫仍被使用的 slot；重啟後舊引用失效。不要求未經測量的「零拷貝」。

## 4. USB、算法及記錄路徑

依可識別裝置身份選相機，禁止盲取第一個 `/dev/video*`。記錄 requested 與 negotiated mode；不支援要求時報錯／明確提出替代模式，不靜默降規。

已有 V4L2／decode／record pipeline 符合要求時沿用。綠燈移植優先隔離平台取像、顯示或推理 SDK；算法本體與必要 binding 在 owning component 維護。generic processor 只能做管線 smoke test，不算 detector 接入完成。
P1 以 RK3576 Tracking 的 `CameraSource`、`BufferedSource`、`RecordingWriter`
和 `RecordingSource` 為資料入口。視覺子程序持有相機和佇列，以有大小與時間
上限的 RGB pipe 調用同一 RK3576 Tracking 元件 `detector/` 的 Linux C++ 程序。
已驗收 P1 的歷史建置輸入另見 release 封存。RGB stream 在實拍模式明確標記
receipt 時間。Onboard 只採用像素
結果，MAVLink/UDP 留在獨立的監看程序。

未校準 USB 相機輸出像素觀測；保留偵測與預測差別，結果 timestamp 指向輸入幀而非完成時間。未知協方差不填零，未知 bearing／distance 不填有效值。

`run` 預設只記錄有界結果／事件，不持續同步寫完整原始影像。`record` 使用有時間及容量上限的資料採集 profile。既有 recorder 若同步寫入，保留其限制並單獨評測，不能宣稱不影響低延遲運行；需要並行全量錄製時才實作有界 writer／backpressure 改善。

回放保留原始資料身份與時間，同時建立新的 replay receipt timeline。損壞／不完整資料須可識別；合成影像測試與實拍檢測結果分開。

## 5. MAVLink Monitor

PX4 SITL／simulator 運行在 PC，板端只運行 Bridge。端點、peer 身份及 transport 在配置中指定；SITL 端需將遙測送到可達的板端地址，不能假定 localhost 預設可跨機使用。

預設零發送；必要時只顯式允許 `HEARTBEAT`／`TIMESYNC`。所有寫入經單一檢查出口，不暴露 raw passthrough，也不允許以一般 `COMMAND_LONG` 繞過。需要調整遙測流時先在 PC SITL 端配置，不自行擴大板端權限。

`timesync.py` 預設停用，需 `allow_tx` 包含 `TIMESYNC` 且提供五項完整 policy；欄位見
[README](../../README.md#onb-arch-02-runtime-基礎)。接收端先驗證 peer／system／component，
同步器至多保留一筆待回覆請求，核對 echo、來源 epoch 與 RTT。三筆回覆須具有符合配置速率上界的
共同可行偏移歷史才有效；輸出仍保留最近一次交換的完整邊界，不以樣本數宣稱誤差縮小。
`source_quantum_ns` 是每次原生讀值的絕對誤差上界，`max_rate_error_ppm` 是按來源時鐘秒
宣告的相對速率上界；協議使用 nanoseconds 不代表這些假設已量測。offset／RTT／有效區間
不等於 Camera–IMU 同步。測試包含 timeout、來源重啟及 forbidden-message 在 socket 出口被阻止。

P0／P1 monitor 沒有 live-control profile。獨立 FF1 候選已有具名任務與發送出口，
尚未接入完整 Control Arbiter；其本機 SITL 與真機資格分別驗收，不擴大 monitor 的 allowlist。

## 6. 配置、生命週期與調度

初版 profiles：

| Profile | 資料與用途 |
|---|---|
| `host_replay` | 固定錄製／fixture，供 host 真實資料路徑測試 |
| `rk_usb_sitl` | 真實 USB＋獨立 PC SITL，供板端 monitor 整合 |
| `vio_replay`（可選） | 同一配對資料集的影像＋IMU＋校準，供 OpenVINS ARM64 回放 |

P1 使用完整的本機 JSON profile，由受追蹤的 `configs/rk3576/monitor.json` 衍生。執行時保存配置與 hash。必要未知值阻止該能力啟用；未配置的可選能力不影響其他來源。

公開 CLI 為 `rm27-onboard`。P0 的 C++17 程式使用 JsonCpp 驗證最小 receive-only JSON 配置，
提供 `doctor`／`--version`。Python 標準庫處理建置身份及部署，不是診斷執行檔的依賴。
P0 預設從執行檔所在 release 讀取配置；`--config` 可指定一份完整配置。P1 提供 `run / status / stop / record / replay`。部署包提供選用的 systemd unit；
systemd 管頂層 runtime，runtime 管視覺程序。部署時不啟動服務。

Runtime 狀態先用 `STARTING / RUNNING / DEGRADED / STOPPING / FAILED`。重啟有上限及 backoff 配置，舊資料作廢；正常停止要釋放設備、緩衝與子程序。使用普通排程建立基線，不先設固定核心、即時 priority 或 mandatory NPU。

### 被動健康快照 v1

`onboard/python/monitor.py` 的 `ModuleHealth`／`SystemHealth` 經現有
`status.json` 與 `samples.jsonl` 發布。覆蓋 monitor、vision worker 與
telemetry receiver，沿用 `status_interval_s`，查詢只更新記憶體中的顯示結果。
現有相機、detector 與 tracker 共用 vision worker，其程序可用性、資料新鮮度及
逐幀算法有效性分別呈現。`runtime_coordinator.py` 在同一發布週期內組裝
State／Observation、被動仲裁與可選錄製；VIO 接受版本化 snapshot，
Navigation／Policy 的配置狀態與實際算法可用性分開。

```mermaid
flowchart LR
    V[Existing vision worker status] --> M[Existing passive monitor]
    T[Existing UDP receiver status] --> M
    M --> S[status.json and samples.jsonl]
    S --> Q[Read-only status query]
```

| 欄位 | v1 定義 |
|---|---|
| `schema_version` | 固定 `1`，查詢拒絕未知版本。舊 P1 沒有該欄位的狀態沿用原查詢行為。 |
| `evaluated_monotonic_ns` | 本次評估的 Linux monotonic ns，不作曝光或完整鏈路 latency。 |
| `clock_domain`／`clock_epoch` | `linux_monotonic` 與本機 `/proc/sys/kernel/random/boot_id`。 |
| `modules.<name>.state` | `NOT_CONFIGURED / STARTING / LIVE / STALE / FAILED / STOPPED`。 |
| `runtime_available` | 採樣時模組執行環境可用，與最近資料是否有效分開。查詢另檢查 supervisor PID／start ticks。 |
| `last_update_monotonic_ns`／`update_clock_epoch` | 原始更新時間及其 boot 身份。不同 boot 不計算 age。缺值使用 `null`。 |
| `update_semantics` | monitor 為 `status_publication`，vision 為 `input_frame_receipt`，telemetry 為 `px4_heartbeat_receipt`。 |
| `age_s`／`freshness_limit_s` | 以相同 clock／boot 計算秒，`0 <= age < limit` 才新鮮。未來時間報 FAILED，age 為 `null`。 |
| `error` | 明確失敗原因，未知或無錯誤使用 `null`。 |

monitor publication TTL 為 `max(3, 3 * status_interval_s)` 秒，vision 沿用
既有 3 秒，telemetry 沿用配置 `ttl_s`。各遙測欄位仍分別按原 receipt 評估，
heartbeat 不能使缺少或過期欄位恢復有效。vision 的正常缺失觀測與資料管線健康獨立。

查詢時父程序存在但 publication 過期會顯示 DEGRADED，父程序退出或 boot
身份不符會顯示 FAILED，相關快取值失效。來源單獨過期也會降級，即使 monitor
本身仍 LIVE。`stop` 在 pidfd 發送前核對新增 boot 身份及既有 PID start ticks。
正常停止後，無既有錯誤的已配置 module 顯示 STOPPED。查詢保留原 `status.json`／`samples.jsonl`，
歷史狀態不會被查詢時鐘重寫。

相同序列化健康快照、固定評估時鐘與固定程序可用性可得到相同查詢結果。
來源事件、評估時鐘及衍生結果由下述 sidecar 保存，回放重新計算 State、
Observation、仲裁及健康轉移。具體執行與驗證結果見活動 PLAN。

### Runtime contracts 與組裝

| 實作 | 責任 |
|---|---|
| `onboard/python/runtime_contracts.py` | v1 `SourceIdentity`、`Timestamp`、`VehicleState`、`VIOState`、`PerceptionMeasurement`、`TelemetryState` 及嚴格序列化。 |
| `onboard/python/runtime_state.py` | 每個 channel 一個 latest-value slot 的 `StateBuilder`、`CombinedState`、結構化 `Observation` 與 `ObservationBuilder`。 |
| `onboard/python/runtime_adapters.py` | 現有 vision／telemetry、NAV-01 影像及原生 OpenVINS pose 的來源適配。 |
| `onboard/python/runtime_interfaces.py` | Navigation／Policy 協議、schema／健康／期限驗證及確定性的 `PassiveArbiter`。 |
| `onboard/python/runtime_coordinator.py` | 同一監看週期內 ingest、admission、評估、健康轉移、被動提案及快取新鮮度重評估。 |
| `onboard/python/runtime_events.py` | 有界版本化 event sidecar、來源身份／完整性驗證及確定性回放。 |

來源身份包含 id、epoch、sequence 與 kind。State Builder 按 channel 檢查來源、
序號、時間與 frame，來源切換使用明確 reset；來源 epoch 內 clock 或時間語義
改變會被拒絕。四個 slot 彼此保留獨立 validity、age 及缺失原因。
`VALID / STALE / INVALID / NOT_INITIALIZED / SOURCE_UNAVAILABLE / TIME_INCOMPATIBLE`
為共同狀態。時間差以相同 clock domain／epoch 為前提，來源時間與 receipt、
processing completion 保留各自語義。不同時間域沒有有效顯式映射時保持 `TIME_INCOMPATIBLE`。

原生 PX4 樣本可使用 `SynchronizedTimestamp` 保留原始時間，附上不可變 `ClockMapping`：
來源／主機 epoch、`h0_ns` 請求、`fc_ns` 原生回覆、`h2_ns` 接收、誤差假設、到期時間及 revision。
對來源樣本 `S`，令 `q=source_quantum_ns`、`r=max_rate_error_ppm/1e6`，主機取得時間區間為
`[S+h0-fc-w, S+h2-fc+w]`，其中 `w=2q+ceil((abs(S-fc)+2q)*r)`。
兩個讀值的量化誤差及其時間間隔上的漂移都計入，沒有用 RTT 中點代替誤差邊界。
`timestamp_age` 回傳 nominal／minimum／maximum；`age_s` 保存 nominal，TTL 判定使用 maximum。
映射過期、epoch 不符或區間觸及未來皆不能輸出有效 channel。

已觀察到的來源時鐘倒退或偏移歷史不一致，使 Telemetry 增加一次 epoch，清除舊欄位、健康及映射；
此 epoch 表示連續資料段，不宣稱每次都是實體重開機。重複未配對回覆不再次增加 epoch。
單筆 RTT 拒收只丟棄該回覆，既有映射仍受原有效期約束。到期使映射失效並重新要求三筆一致回覆，
但保留最後一次交換與可行偏移歷史供連續性檢查；到期不代表可以接受任意新偏移。
Monitor 觀察到 epoch 變化時立即
呼叫 `RuntimeCoordinator.reset_channel`，即使 adapter 尚無新樣本，也不得保留舊有效 VehicleState。
重新取得三筆一致回覆後仍須新 epoch 的位置與估測健康，不能重綁舊樣本。

Vehicle v1 的 `frame` 為 parent，位置與線速度在該 frame 表示。
`orientation_wxyz` 使用 Hamilton WXYZ，旋轉方向為 body FRD 到 parent；
PX4 adapter 沿用本地 `msg/versioned/VehicleAttitude.msg` 及
`ATTITUDE_QUATERNION.hpp` 的 FRD→NED 來源語義。可選 covariance 為 row-major
6×6 pose tangent covariance，順序為 parent frame 的 x/y/z 與小角度 x/y/z，
單位依元素為 m²、m·rad、rad²。未知 covariance 保持 null。
角速度有值時要求獨立 `angular_velocity_frame`。Perception 保留來源幀身份、像素、尺寸、原始時間及
可選接收／處理完成時間。未知值與未知 covariance 使用 `null`。

`Telemetry` 接收 PX4 原生 `ODOMETRY`，`vehicle_from_monitor` 以同一封包的位置、四元數與速度
組裝 VehicleState，保留 `timestamp_sample` 的 boot-us 語義。有效 pose 限已登記的 LOCAL_NED；
線速度依 `child_frame_id` 保留於 parent 或由 BODY_FRD 旋轉至 parent，角速度始終標為 body FRD。
原生 covariance 對角資料與未知項留在接收紀錄，不能補成完整矩陣；VehicleState covariance 保持 null。
`quality=0` 表示未知，仍須同 epoch、新鮮且時間相容的 `ESTIMATOR_STATUS` 導航旗標。
`reset_counter` 改變或來源時間倒退使相關快取與健康失效；Telemetry／FlightLink 共用一次 epoch 重置，
不接受重置前的健康資料。原生來源另帶 `:odometry` 身份；一旦收到便不以舊的分離欄位補救失效，
已准入來源切換須顯式重置 StateBuilder。此為接收端適配，不增加 ODOMETRY 發送或控制權。

`vio_from_native_pose` 預設保留 `openvins_G`、原生整數 dataset timestamp 與位置／速度，
不提供未註冊的 body orientation。可選 `registration` 明示 ID、source ID／epoch、clock epoch、
parent frame、`q_parent_from_G_wxyz`／`p_G_in_parent_m`、
`q_imu_from_body_wxyz`／`p_body_in_imu_m`；body 固定為 FRD，兩個旋轉均為 Hamilton child→parent。
固定 OpenVINS `69488123…` 的 JPL `R_I_from_G` 使用負叉積項，因此原始 quaternion 重排為 WXYZ
後即為 Hamilton `R_G_from_I`，不取共軛。姿態按 parent←G←I←body 組合，位置加上旋轉後的安裝位移。
registration SHA-256 納入輸出來源身份，校準或世界註冊改變不能靜默延續原 StateBuilder stream。

時間仍是 `dataset_camera` 的原始整數 nanoseconds；傳入的 source epoch 表示呼叫端 session，
不是已量得的 native reset count，也不把 camera-to-IMU offset 當作 host clock mapping。
原生 CSV 沒有角速度，非零安裝位移所需的旋轉速度項不可補造，body 線速度因此為 null。
零位移時只旋轉原生線速度。所有這類換算仍保留 `INVALID / UNKNOWN`、null covariance／角速度，
解析案例或既有 dataset row 的換算檢查不替代實測安裝、時鐘與 tracking health 資格。

Observation 由各 channel、validity masks、data ages、既有 SystemHealth 與
明確單位組成。context 僅接受有限的 mode／source／experiment／run_id／platform／
recording_id／configuration_id 字串標籤，每值至多 128 字元，建立後唯讀。
Ground Truth 的 `source.kind` 保持 evaluation 專用，State／Observation admission
會拒絕該來源。NAV-01 像素與 GT-assisted 狀態分開保存。

NavigationCommand 宣告 frame、位置／yaw、來源、產生時間與 expiry。
PolicyIdentity 宣告 artifact 身份、支援的 Observation schema 及必要有效 channel。
Policy 呼叫採同步協作式 timeout，執行返回後檢查耗時，阻塞實作的搶占隔離仍待後續整合。
PassiveArbiter 檢查來源、clock、frame、有效性與期限，依明確優先序選擇提案，
衝突或缺失時產生 `CONFLICT_HOLD`／`NO_AUTHORITY`。其輸出維持被動資料，
future SITL readiness 的證據限於軟體接口及測試。

### 有界 Runtime event 錄製與回放

`run --runtime-record` 開啟 sidecar，`record` 同時使用既有影像 recorder。
sidecar 在同一 output 目錄保存 `runtime-events.jsonl` 與
`runtime-events-manifest.json`，monitor 上限為 16 MiB／10,000 events，
單筆上限 1 MiB。它記錄來源契約、評估時間、health／context／提案輸入與
CombinedState／Observation／仲裁／健康轉移等衍生事件。來源清除以非衍生 `channel_reset`
保存 channel、原因與觀察時間；回放在相同順序清除 slot 與 admission 快取後才處理後續評估。
manifest 保存配置、數量、位元組數及 SHA-256，完成語義為應用程式寫入完成。
容量或寫入失敗保留 incomplete 及 reason，runtime 續行並公開 recording error。

`replay-events --out DIR` 在原評估時間重算衍生事件，核對順序、身份與 payload。
影像回放繼續使用既有 `replay --input` 入口。status 查詢重評估快取有效性時，
保留原 publication timestamp 與磁碟紀錄，當前 age／查詢時鐘另列。
上述模組沿用 `deploy/rk3576/install.cmake` 的 Runtime 安裝清單。

## 7. 部署布局與建置身份

```text
/opt/rm27/
├── releases/<release-id>/
│   ├── bin/
│   ├── lib/
│   ├── share/
│   ├── configs/                   該版本預設值
│   ├── venv/                      僅需要 Python runtime 時建立
│   └── manifest.json
└── current -> releases/<release-id>

/userdata/rm27/
├── workspaces/                    板端 Debug／源碼鏡像，不是正式唯一源碼
├── build/
└── data/                          recordings / runs
```

`/opt/rm27` 是正式安裝位置；`/userdata` 布局使用前確認掛載與權限。PC／staging 使用可配置 prefix。板端本機覆寫放 release 外，例如 `/etc/rm27/local.yaml`；此路徑是設計預設，可配置且不得含入共享憑證。

`deploy/rk3576` 只組裝被 install 清單選中的產物，檢查 ARM64、動態 library／ABI 與配置，提供清楚的 stage／install 動作。安裝不帶入 `.git`、源碼、build、訓練依賴、大資料集或仿真資產。必要資源不得依賴 build tree 或 PC 的 library 搜尋路徑。

需要 Python 時於目標安裝路徑建立環境，安裝固定 artifact；不直接搬運 PC venv。使用單一、可追溯的 OpenCV 來源，避免 pip 套件覆蓋 BSP 版本。初版不為打包更換 kernel／驅動。

Manifest 記錄實際使用的 root／component revision、gitlink 差異、依賴與 toolchain／ABI、配置／模型／必要校準 hash、檔案清單。dirty build 同時保存可恢復的差異身份（包含必要新增檔案），標 development；不能只記 commit。

包 hash 記在外部校驗檔／發布記錄，manifest 記 payload 清單與 hash，避免要求包內 manifest 自我包含整包 hash。板端 run metadata 再記錄實際 kernel／BSP／板型與當次安裝包身份；未知值不猜測。

切換 `current` 前停止當前測試並檢查新包，不在實體飛行中更新。保留前一個已驗證 release 僅作明確部署回退，不永久累積無用版本。沒有權限時只完成 staging 並報阻塞，不能假裝已安裝 `/opt/rm27`。

板端 Debug 變更保留其基線與差異，回傳 PC 審查、測試、再重建；不直接改 release。正式運行必須在源碼工作區不可用時仍成立。

## 8. 文件銜接與未決事項

本文件承接 `ONBOARD_ARCHITECTURE.md` 的設計內容，工程位置以本版根目錄 `onboard/` 為準；SPEC 承接需求，ROADMAP 承接階段。來源文件標明新權威入口後保留來源身份，不繼續平行更新三套內容，也不擅自刪除原件。

待完成的資格驗證包括最終載板驅動／IMU／校準、OpenVINS 實測 body／世界註冊及追蹤健康、
完整 Runtime／仲裁器的受控出口整合，以及實際工作負載下的資源與時限。
FF1 的獨立 ASM2／PX4 光流測距出口已有本機成功證據，不能再統稱所有 SITL 控制都未接通。
USB mode、跨機 endpoint、ARM64 toolchain／依賴與配置上限依現有部署說明及各輪證據核對。
軟體選擇只在影響架構時更新本文件；具體值歸配置，測試流水歸 PLAN。

## 9. ONB-NAV-01 非接觸視覺航向研究入口

`onboard/python/research.py` 是 PC checkout 的研究組裝入口，`live` 直接呼叫
Sim owner `rm27_sim.autopilot.visual_heading.run`，`replay` 呼叫既有
`vision_validation.verify`。配置在 `configs/rk3576/nav_heading*_sim.json`，
`nav_sim_green.conf` 固定仿真相機與既有 detector 的對應幾何。
此入口的 Python／MuJoCo／PX4 依賴留在 PC，ARM64 正式 monitor 的安裝清單沿用既有定義。
Live 使用配置位元組快照做 admission 與實際執行，輸出保留有效配置及 SHA 身份。

本輪選用已存在的 pixel-heading 航向對準，位置參考固定，挑戰場景另有宣告的
小幅側移測試參考。Mounted camera 隨 MuJoCo 機體更新，RGB 經原有 C++ detector，
Sim owner 接受有幀身份、simulation-state 時間、有效新量測及來源 PX4 姿態的像素。
Pinhole 為 640×480、70° 垂直視角、零畸變，fx=fy 約 342.7555，主點
(319.5,239.5)，mount 沿既有 FLU→FRD→NED 轉換。量測提供水平 bearing，
不估算目標距離。Detector 原始像素 covariance 保留 null／invalid。

`VisualMeasurement` 帶 source stream epoch、sequence、timestamp、expiry 及像素。
來源和當前 PX4 state 各自核對健康、receipt freshness 及 source timing，影像 clock、
frame、尺寸、sequence 或時間不符即拒絕。單調幀身份避免重用舊結果。
失去量測或超過 0.3 秒時保持已發佈航向，資料重獲後恢復受限更新，yaw rate 上限
30°/s。輸出宣告 local NED、m、rad、來源及 expiry，失效保持原因寫入 setpoint。
現有 runtime 維持容量一的 latest image/result queue 和有界 timeout／recording。

位置穩定與姿態估計使用 MuJoCo truth-generated ODOMETRY 經 PX4 EKF2。
這項定位假設與影像驅動的航向修正一併宣告。獨立 scorer 可讀 scene truth，
heading admission 和 setpoint 的資料路徑由來源隔離測試核對。評分真值、camera
world pose 及目標世界位置不能填補缺失像素。純感測 VO／VIO 導航、跨機完整閉環、
板端 servo 與飛行資格保留未完成。

回放維持 RGB SHA、epoch／sequence／timestamp、處理順序與 deterministic detector
結果一致性，量測的主機執行耗時在比較中顯式排除。回放涵蓋影像處理結果，
離線重算整條 PX4 控制歷史仍待實作。`research_metrics.py` 從原始有界日誌整理
simulation-time age 和 host-monotonic 階段耗時，fresh command 與 held-reference
age 分開統計。Exposure-to-output、缺失的獨立 preprocessing 及 PC thermal 讀值保留 null。

## ONB-FF1 首飛任務候選

`python/first_flight.py` 擁有獨立的任務狀態機、嚴格配置、參考軌跡與 plan/demo CLI；
`python/first_flight_mavlink.py` 是其唯一控制發送出口，重用既有 `Telemetry` 的 UDP、
peer/source/CRC 過濾與 heartbeat epoch 行為。它以獨立子類限制正常 ARM、Offboard、
無指定經緯度的正常 LAND 與 local NED position/yaw；基類及現有 monitor allowlist 不變。
此為新開發候選，不接入 P1、systemd 或既有 Runtime 安裝包，不宣稱完整 Flight Arbiter 整合。

流程為 PREFLIGHT → PRIME → OFFBOARD → ARM → TAKEOFF → HOLD → FORWARD → SETTLE → LAND。
記錄初始 local 位置、yaw 與 epoch，NED 目標為
`[x0+3*cos(yaw0), y0+3*sin(yaw0), z0+initial_reference_height_m-1]`。
PRIME 持續送初始位置供 Offboard admission，兩次命令確認均以後續 heartbeat 為準。
位置參考沿段以限速／限加速度推進，到點後用 PX4 估計位置、速度與固定航向連續判定穩定。
參考速度還按剩餘跟蹤餘量煞停，規劃提前量使用最大跟蹤誤差的一半，避免起飛 spool-up
期間只按時間推進目標；原最大偏差及超時仍獨立檢查。ARM 發出前要求靜止、地面及預檢健康，
發出後維持位置、等待 armed heartbeat，不將較新的位置／狀態誤當成尚未發送 ARM。
這些參考限幅不是實體機體速度／加速度的保證。

PX4 1.17 的 `ESTIMATOR_CONST_POS_MODE` 亦會在正常停地時出現，不單獨作拒絕依據；
同時要求有效位置／速度與 `ESTIMATOR_PRED_POS_HORIZ_REL`（該版表示水平 aiding active），
並拒絕 GPS_GLITCH／ACCEL_ERROR。預解鎖取 SYS_STATUS 的 PREARM health 位元，
該版不在 present／enabled 發布此位元。解讀依對應 PX4 原碼及實際 SIH 封包驗證，
不能由這項修正推定其他版本或實機已驗收。

計時採接收端 monotonic，分欄位 TTL；FC timestamp 只在同 topic 比較，不能相減當端到端延遲。
斷訊／不良迴圈不補發積壓 setpoints；輸出還須通過短 expiry。正常 LAND 等待 PX4 切入，
短暫保持末端位置；已進 LAND 後不再送位置。異常使用 ABORT_LAND，不發過期位置或強制停轉。
人工模式優先，TAKEOVER 不重入。第一次 Ctrl+C 請求有界正常降落；第二次直接退出，
傳輸／記錄例外僅能 best-effort 請求 LAND，落地未確認必須明示，獨立 PX4 failsafe 仍不可省略。

plan/demo 不讀實機；demo 為理想合成狀態跟隨且落地即時完成，並不模擬控制器或飛行動力。
check 使用相同解碼；無admission時零發送，有admission時只發版本／具名參數讀取請求。
run 必須具備明示admission，不從輸入自動推斷 SITL 或硬體身份。
有界 20 Hz JSONL（8 MiB 上限）及摘要保留配置、源碼 SHA、狀態、階段與指令；
nonfinite 只在紀錄中標 null，在 runtime admission 中仍判無效。

### PC 首飛資料完整性（2026-11-23）

`first_flight_identity.py` 負責已知來源的 firmware metadata、typed參數子集、任務設定與腳本hash准入，
由現有MAVLink出口使用；缺項、不符、過期、epoch或來源改動均失效。串口為同一出口的Linux transport，
保留parser處理分片，斷線清空狀態與identity、換epoch；重連不恢復原任務。控制allowlist及P0/P1權限不變。
每topic的最小receipt−source差只檢查相對積壓／跳變，不假定絕對時鐘已同步。LAND先驗epoch再判完成。

每筆trace保存真實 `evaluated_monotonic_s`，以及step前的 `settle_started_monotonic_s`；summary保存
`started_monotonic_s`。這些是事件時間記錄，不能用較早的sensor receipt替代決策時間。
Sim的 `rm27_sim.autopilot.first_flight` 擁有本機PX4／ASM2／數值flow-range的有界生命週期；
原導航腳本在另一進程執行。獨立取樣檢查採相同誤差和穩定時長，分列時鐘覆蓋、原生落地接觸、
ULog armed期間融合與版本證據；沒有完整資料就不通過。此檢查不取代四Q evaluator或連續碰撞驗證。

### 無羅盤來源與分離執行

PX4 component 擁有 `flow_no_mag`／`mtf_no_mag`；兩者沿用同一 flow 控制基準，停用磁場發布並設定
`SYS_HAS_MAG=0`、`EKF2_MAG_TYPE=5`。前者的 0.01 m flow 下限是數值診斷條件；後者的 0.08 m
flow 下限與 0.02–6 m 測距邊界是規格候選，須保留原始 ray 的近地無效性，不能用厘米量化把無效值變有效。
它們都不是已量測的 MTF-02P 安裝性能；相對 yaw 與絕對 heading 資格分開。既有 `flow`／`mtf` 結果按原 profile 保留。

Sim fixture 的預設仍啟動本機任務子程序；`--external-mission` 僅發布帶唯一 admission ID 的
`mission-config.json`／`mission_ready`，讓同一腳本獨立執行。明示 fixture／mission IP，觀察
armed→landed／disarmed 並保留日誌尾段，wall timeout 有界。匯入外部 `mission/summary.json`／
`trace.jsonl` 後以 `--assess-output` 核對配置、來源及證據。同主機 loopback 才共用 monotonic；
跨主機物理評價回報 `cross_host_decision_clock_not_mapped`，不能把兩端時間直接相減。板端可達性及部署另驗。

### 離線任務報告

`python/mission_report.py RUN_DIRECTORY` 從保存的任務／fixture 結果產生單一 `report.html`，
以內嵌 SVG 顯示高度、軌跡及時間線，列出融合、版本、缺失與異常原因。它不開啟通訊或重跑任務；
缺少原始時刻時不推定失敗時間。Sim 可顯式指定 `--report-script` 在證據完成後呼叫它，
報告生成狀態與飛行／物理評價分開，不加入控制迴圈。
定位曲線、初始高度基準與時間線的可用性共同要求有限位置、`navigation_valid`，以及有限的
position receipt／決策時間且 age 在保存的 `state_ttl_s` 內；失效樣本留空，不畫預設零位置。
報告從 `model.json` 與擷取摘要分列原生場地保留範圍、接觸地面／測距面及合成燈設定／實際渲染紀錄，
不把原生幾何或 renderer-only emission 當作實機校準；只更新 HTML，保留任務摘要與 ULog。

### 完整非接觸 VisualMission

`python/visual_mission.py run` 以共同 mission 配置加完整 `visual` 區塊執行。它繼承 `Mission` 的
健康、控制權、參考限幅、超時與 LAND 規則，只擴展路線；`operate` 的 mission／before_step hooks
共用 `FlightLink` 迴圈。HOLD 後依序 ACQUIRE → ALIGN → APPROACH → OBSERVE → RETREAT →
SETTLE → LAND；ALIGN 有獨立評估週期。到登記停距觀察後退回原懸停位置，原 FF1 固定 yaw 航線保持獨立。

`visual.target_map` 明示 local NED 的目標位置 `c`、單位 front normal `n` 與正 stand-off `d`。
法向可傾斜，但水平分量不可退化；`begin_route` 固定原懸停高度 `z_h`，求有向平面距離的交點：
`g_z=z_h`，`g_xy=c_xy+n_xy*(d-n_z*(z_h-c_z))/(n_x²+n_y²)`。
水平航程仍受既有 `distance_m` 限制，不能沿法向改變懸停高度。

原生 Sim 場景在任務前以宣告的起飛世界基準 `W0` 及新鮮、disarmed 的 PX4 本地基準 `L0`
凍結註冊：`L=L0+B(W-W0)`，`B=diag(1,-1,-1)`；法向只乘 `B`。
原始世界標記、地面及註冊保存於 `model.json`，最終 local map 納入 admission hash，飛行中不以真值重配準。
獨立評價從原始世界平面與地面計算停距、懸停及落地參考，核對地圖註冊與取樣滑台靜止；
取樣一致性不代表連續靜止或完整場地碰撞驗證。

`visual.input` 明示 bind／peer、source ID、epoch、`linux_monotonic` 及本機 boot ID；第一版限
127.0.0.1。UDP packet 帶 schema version、同一來源／時鐘、sequence、`captured_monotonic_s`
與絕對 NED `bearing_rad`（無目標為 null）。接收端限制每包 2048 bytes／每 tick 32 包，拒絕錯誤來源、
時鐘、重播與過期／未來資料；0.3 s TTL 及兩筆不同新幀的確認由 VisualMission 管理。
失鎖立即凍結位置參考、重新獲取逾 20 s 按共同規則中止；epoch 改變鎖住視覺任務，不自動重入。
Yaw 只依有效 bearing，以既有 30°/s 上限對準；到點連續觀察 3 s，像素大小不作距離。

`first_flight_identity.py` 對視覺入口驗證既有四份首飛來源加 `visual_mission.py`，並對完整
`{mission, visual}` canonical JSON 計算任務 hash。地圖或輸入來源改變必須重新建立 admission。
trace 保留輸入計數、`visual_observation`、yaw setpoint、reference／goal 及既有決策時間；
Sim 的 `visual_sensor.py` 擁有 RGB renderer／既有 detector 與 capture 時 PX4 估計姿態配對，
只傳 bearing，不把 renderer 真值姿態或目標位置送進影像觀測。停距使用登記地圖，仍非純視覺定位。
總體視覺評價還要求感測 producer 的完整性結果；完整閉環結果依實際 artifact／ROADMAP，不能由接口或單元檢查代替。

### 接觸／恢復的接續邊界

後續接觸／恢復消費既有 Non-RL／RL 候選；Onboard 不複製規劃器或訓練控制器。
交接前須核對 142 g 模型、有效狀態／frame／clock／epoch、命令語義及唯一控制出口。
已有直接馬達、排程接觸或合成估測的局部案例，不能直接改標為 PX4 或真實感測閉環。
接觸後估測恢復、影像重新獲取及完整重複任務仍分別驗收；保存狀態的相機回放只提供可見性證據。

`python/reference_mission.py` 是這個邊界的第一個獨立路線擴展，重用 Mission 與 `operate`：
TAKEOFF → HOLD → RATE_HANDOVER → REFERENCE → SETTLE → LAND。RATE_HANDOVER 發送零角速度及
固定 `mg/cos(entry tilt)` 推力，確認交接後才啟動 REFERENCE 的軌跡時鐘。`reference_tracking.py` 有界讀取原 trace（壓縮 8 MiB、
解壓 32 MiB、每列 256 KiB、10,000 列），核對 trace、config、experiment identity、實際載入的
owning source、ASM2 142 g registry／metadata，再呼叫原 `reference_from_record` 保留 ancestry。
只採 8.89 s 的 −Y 4 cm／1 s＋2 s hold；參考支援至 12.89 s，執行只涵蓋原紀錄至 11.89 s。

令 `B=diag(1,-1,-1)`、`C=Rz(initial_yaw)B`、`h` 為原首飛的懸停 NED 目標、`p0` 為保存起點。
固定註冊為 `p_saved=p0+Cᵀ(p_ned-h)`、`v_saved=Cᵀv_ned`、
`R_saved_flu=CᵀR_ned_frd B`、`omega_flu=B omega_frd`；參考則為 `h+C(p_ref_saved-p0)`。
時間只將 controller evaluation 對齊為 `8.89 + host_now - route_start`；座標轉換後的原量測仍保存
PX4 acquisition 秒及完整 typed stamp／source。控制用的派生狀態另按原映射的名義 age 推算：
`p_pred=p+v*age`、`R_pred=R*Exp(omega_body*age)`，速度及角速度保持，明示預測方法、表徵時間、
age 上下界與原始取得時間。名義 age 不是已量精確延遲；預測不更新原量測或其映射，不延長 90 ms
准入，不以真值重新配準，也不產生一個冒充新量測的 SynchronizedTimestamp。

明示的本機 roll 介面候選保留 `ApproachTracker.command`，以現有 `translation_gains` API 指定
`(2,2)`，attitude gain 仍為 7；固定 50 Hz／`control_dt_s=0.02`，原 200 Hz 設定不改。
額外前饋僅來自保存參考的解析 acceleration／jerk，沿用 owning helper 的 signed world rate。
固定 PX4 PID／allocator、原 ASM2 慣量／40 ms motor 與 gyro filters 構成 roll rate 模型 `G(s)`，
以 `F(s)=Q(s)/G(s)`、`Q=(1+0.02s)^-2` 預算有界參考率；兩極點由兩個既定 control ticks 選定，
不是把量得的 112 ms 動態響應當作傳輸延遲。解鎖前以 1 ms reference grid／FOH 計算整段及保持尾部，
運行中只按原 elapsed time 取值，再將名義 world roll 的差量轉入派生 body frame 加到原 CTBR。
它不平移軌跡時間、不改參考 p/v/a 或 collective 的計算公式；回授與狀態推算仍會改變實際推力值。
只支持這份純 roll 參考，不能把模型套用到獨立 pitch／yaw 需求；總率／推力原限制保持。
原 motor lead 輸出僅記診斷，PX4 擁有 rate loop／allocation；原延續段增益調度、積分補償和
研究 estimator 明示 NOT_REPLAYED。線性預測只用來選候選，實際資格依獨立 Sim 評分。

`observe` 透過既有 `vehicle_from_monitor`／`timestamp_age` 核對原生狀態、frame、body rate、健康及
時鐘映射；有界保留 `ceil(max_age * rate_hz)+2` 筆（本配置 7 筆）原始狀態及其首次映射，
按原取得時間選取完整 age 區間在 0–0.09 s 的最新一筆。只有觸及未來的時間不確定性可以等待；
最新健康／映射失效立即清空。依來源與取得時間去重，保留來源時間高水位，不能用新映射讓重複
資料續期或回填已失效的待用資料。每次控制前再次核對最大 age ≤ 0.09 s。來源／clock epoch 或語義改變、取得時間倒退、
主機控制 tick 重複／倒退皆拒收，異常沿用共同中止流程。`reference.timesync` 要求 §5 同一五項
policy；本次值為 interval 0.2 s、max RTT 0.05 s、validity 0.5 s、每讀值誤差 4 ms、rate bound
10,000 ppm，僅為顯式本機假設。`FlightLink` 只在 execute＋明示 CTBR limit＋127.0.0.1 UDP
時新增 SET_ATTITUDE_TARGET／mask 128；既有 PX4 adapter 將 FLU rates 轉 FRD，總推力除以
4.4145 N，出口核對有限值、5.7 rad/s 向量範數、0–1 thrust、SYS/COMP 及兩 tick expiry。

完整 `reference` 區塊包含候選路徑／trace SHA、registry、位移／時長／容差、五項 timesync policy
及 PX4 control adapter SHA，與 mission 一起納入 admission；來源清單為原四份加 reference_mission、
reference_tracking、timesync、runtime_adapters、runtime_contracts。模型專用介面另綁定明示 profile、
固定 binary／registry／metadata 與 PID／filter／allocator 的唯讀參數期望；沿用 IdentityAdmission，
不新增參數寫入路徑。為完整列出模型依賴，單一參數准入的有界容量由 64 增至 96，其他任務的
實際參數集合與飛行門檻不變。fixture 的本機 binary hash 核對不是 MAVLink 對遠端 binary 的證明。
結束時重核來源與候選輸入。
Sim 僅讀保存多項式資料核對端點，依初始物理位置及 yaw 獨立評價原保持窗的 1 cm 三維誤差、
物理／主機 2 s 覆蓋，不讀 Non-RL 控制器來產生預期結果；後續寬容差 SETTLE 不替代這項資格。
這只評價取樣末端保持，並非整條曲線追蹤、連續碰撞或原接觸／恢復重播；執行與使用入口見 README。

被動交接重用 `rm27_exchange/px4_handover.py` 與原 G0，沒有新增控制器／規劃器。
`ReferenceMission` 在每次 RATE_HANDOVER／REFERENCE 決策保存當次 selected VehicleState
及 typed decision；不從下一次 receipt 重建，重複樣本的原 proof 不變。
Exchange 明示接收方模型、來源、COM、保存世界到 PX4 local NED 的註冊，先保留原
acquisition-time kinematics，再交給原 schema／Snapshot／admission／native projection。
TIMESYNC 整數 proof 在每次適配核對，G0 affine clock 只額外保守包住浮點表示誤差。
此原生狀態不冒充決策時刻 PREDICTED；未知 covariance／actuator／target 仍未知。
另有 scoped `project_px4_decision_values`，先重新核對原 snapshot 與 native evidence，才回傳
host-clock PREDICTED 被動視圖。原 snapshot 的取得時刻及單樣本 clock registration 保持；
定速／定 body-rate 推算沿原 90 ms 界，記錄原 decision／horizon／age bounds，不聲稱物理誤差界。
原 delivery 未記錄；可用時間上界取原「選中該樣本」的 decision，與原送達量測明確區分。
此視圖不改通用 `project_native`，也不是已准入的新 G0 Snapshot 或 runtime 控制資格。
既有 `px4_planning_inputs` 將此被動視圖轉到原 saved-reference 時鐘，綁定同一 capture 的
summary／trace／model／actual motor journal，並保留 parent polynomial 和原 nominal rate。
完整命令 prefix 從宣告零 activation 以原 `activation_at` 計算；重疊施加區間不產生 scalar。
Scene adapter 另外驗證同一 capture 的原目標／場地來源與裁切，轉換靜態幾何到 saved world，
重用 Sim `SceneClearance`、既有 ContactScorer 靜態綁定及 Non-RL geometry 工具；不步進、
不讀 aircraft truth、不修改 parent 或 controller。真正候選搜尋仍使用既有 GreenGuidance。

實際馬達紀錄由 PX4 Runtime 的可選 `actuator_recorder` 在每次既有 `advance` 完成後提供，
Sim fixture 從新建 MjData 的 t=0 保存 startup zero 及全部 HIL 施加區間、FC 原時戳、
host 邊界、馬達順序和 normalized→force-target 映射。宣告的零初始 activation 不是量測；
不從 CTBR 逆算馬達或讀旋翼真值補 EstimatedState。Sim owns 有界檔案和關檔完整性，
不能把發送紀錄或只有磁碟 checksum 當成完整施加 prefix。此資料供後續控制模型驗證，
尚不等於 Non-RL 5 ms direct-motor 的 activation／時序／authority 接口。

`first_flight.RateHandover` 由兩個明確的本機 CTBR 任務共用，只判定狀態，不發命令。
固定 PX4 v1.17 的 HEARTBEAT 將 `vehicle_control_mode.flag_control_attitude_enabled` 映射到
STABILIZE bit；要求先有新鮮 armed OFFBOARD／STABILIZE=1，發出第一筆 rate 指令後再收到
同 epoch、STABILIZE=0、AUTO/MANUAL=0 的新心跳。這是姿態控制層釋放狀態，不是封包 ACK；
SITL 另從 ULog 核對 position／attitude=false、rates=true。最長等待 `min(command_timeout_s, 1 s)`，
失效沿共同 ABORT_LAND；不重發 OFFBOARD，不以等待固定時間冒充確認。ATTITUDE_TARGET 的姿態
時戳／推力可能仍來自舊姿態設定，因此不把它作交接證明。

`rate_response_mission.py` 是獨立的固定小幅 roll 診斷，沿用同一 Mission／operate／輸出出口。
它不消費保存軌跡、不使用 Non-RL 或真值。142 g registry／metadata／adapter 以 SHA 綁定；
交接前後要求 tilt≤0.5°、speed≤0.03 m/s，釋放後執行 2.6 s 的 ±0.1 rad/s 對稱指令，
然後回原懸停點 SETTLE、LAND。`time_boot_ms=0` 明示未指定，不充當主機與 FC 的時鐘映射；
響應評價使用同一 ULog 內的率設定發布時戳與角速度取得時戳。`rate_response` 設定及入口來源
納入 admission，和 reference／visual 互斥；生命週期／物理端點與角速度響應分開判定。

原生鏡片回放的明示燈亮條件由Sim現有 `replay.onboard_camera.apply_marker_light` 管理。
`OnboardRecording(..., marker_light={geom_name, emission})` 預設為None；啟用後在update_scene後
以model geometry ID／objtype精確定位，只改該MjvGeom.emission，不修改MJB、model材質或物理。
每幀及summary保存原／新發光值與合成光照來源；它是一項可選渲染假設，不是相機／實體燈校準。

## 位置任務步驟

`mission_steps.py` 的 `MissionSteps.decide(RecipeInput)` 回傳 Decision 與該刻記錄，四種具名配方和自訂序列共用同一路徑。
- `PositionStream` 驗證同一 PX4 世代的位置時間。重複樣本不刷新年齡，逆行或同刻衝突使該來源失效。
- `Hover` 保留主機時間及位置來源時間。有來源時兩者都須滿足保持時長。SIH 的 `SihRecipe` 只消費新樣本，主機時間另驗收件間隔。無來源的舊資料不能證明來源連續。
- `mission_replay.replay_trace` 先核對外層收據，再逐刻比對決策。獨立物理證據留在主倉 `rm27/experiments/sih_review.py`。
- `rm27/experiments/sih_roundtrip.py` 擁有本機 SIH 參數、啟停與完整往返驗收。探針只讀 MAVLink 估計值，額外收斂期透過現有 advance 輸入表達。結束後核對 ULog 原生狀態與三個 HOLD 時窗內的真值，資料不回流到控制器。
- `actions.py` 定義十種不可變動作。sequence 將 Python 動作轉為 JSON 陣列，parse 負責欄位、數值及起降順序。waypoints 只展開 MoveTo 序列。[動作表](../../MISSIONS.md#修改任務與通用動作) 列出單位和座標。
- `mission_steps.validate` 把具名 ROUTES 或自訂 actions 編為 Plan。具名起飛沿用原 HOLD_HOME 期間的垂直准入，自訂則明示 TAKEOFF。MissionSteps 按序號進入動作，鎖定當段水平目標，避免逐刻累加距離。
- `mission_steps.Hold` 為每架次獨立的雙時鐘計時器，按 actions.Hold 設定連續合格停留時間，`MoveTo` 管理有界位置參考推進；均不持有串口或發送命令。
- `MissionSteps` 管理目的地、動作轉換與視覺觀測准入。
- `simple_hover.py` 擁有預檢、模式、解鎖、起飛、接管及 LAND 確認。Hover 只在初段組合 Takeoff 的垂直參考。首次改高後，三軸目標都由 MissionSteps 推進。轉向沿用同一出口，目標 yaw 和實測 yaw 分列。
- `mission_mavlink.py` 集中 PX4 心跳模式、位置封包、uORB 回覆欄位和降落確認。發送權和連線由呼叫方持有。地面位置模式用完整回覆縮短輪詢週期至 0.25 s，未完成仍等 0.45 s，保留原 TTL。拒絕重複發布和不合理融合時刻。
- `mission_log.py` 在新目錄保存配置、來源雜湊、摘要與清單。`mission_replay` 讀取 JSONL，在獨立狀態中重建決策與位置輸出，無連線。
- `onboard/mission` 導向 `mission_cli.py`。本機合成測試、報告和保存參考比對分屬 mission_bench、mission_metrics、mission_shadow。打包交由 deploy/rk3576/mission_bundle.py，板端包只含飛行所需的任務核心、傳輸、記錄、回放、啟動器與配置。
- `rm27/experiments/asm2_mission.py` 用既有 Sim Aircraft 和 PX4 Runtime 驅動同一個 Hover。按 HIL 時鐘發送，獨立記錄真值，結束後評分。純位置任務不取用視覺。green_standoff 只在明示合成地圖時注入方位角。
- ASM2 只在私有模擬實例啟動時套用量化地面測距和垂直速度上限。設定與讀回任一失敗就不建立 Hover。接地真值用於分析降落耗時，控制器仍由 PX4 判斷落地與上鎖。見[機載任務說明](../../MISSIONS.md#本機-px4-閉環驗證)。

hover/forward 舊決策分支已移除。已部署舊 JSON 未含 recipe 時，只按 forward_distance_m 解析一次任務種類，
不另保留執行器；現行設定明示 recipe。歷史姿態起飛設定仍有使用與回歸責任，保留其爬升控制，
進入位置階段後也共用上述動作。未整合 first_flight 等獨立研究入口，亦未抽取其他腳本的遙測讀取器。

Decision.success 僅在正常路線完成時成立，land 表示降落決策；MissionSteps 保存終態。
視覺失鎖的應變返航保留 failure 原因。replay、SIH probe 消費 success；板端 mission_completed
還要求生命週期 DONE，CLI 按此回傳退出碼。Hold、MoveTo、ACQUIRE 的正常轉換均呼叫 next_step，
由同一 Plan 依序取出動作，異常返航另行顯式處理。validate_config 僅要求當前起飛策略的必要控制設定。

## 跨線接口索引

與 Non-RL 的所有權、實際調用鏈和控制量差異集中在[協作入口](../../../docs/INTEGRATION.md#onboard-non-rl-cooperation)。位置動作不直接承接接觸控制；保存參考復用既有 reference_tracking，狀態／權限交接復用 rm27_exchange，不再複製追蹤器。
