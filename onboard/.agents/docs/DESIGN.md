# RM27 Onboard — DESIGN

版本：1.2｜日期：2026-11-12｜狀態：實作設計基準，軟體及硬體驗證範圍分別依 ROADMAP 與活動 PLAN。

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

OpenVINS 使用獨立 C++ estimator runner。當前 monitor 透過 typed snapshot 接入其來源資料，並組裝 State／Observation 與被動 Control Arbiter。Mission／Recovery Supervisor 留在後續階段。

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

`TIMESYNC` 的 offset／RTT／有效區間只服務已驗證的時鐘映射，不等於 Camera–IMU 同步。測試需包含 timeout、來源重啟及 forbidden-message 在 socket 出口被阻止；只測旗標不夠。

未來受控輸出另行接入 Control Arbiter、command lease／expiry 與 MCU failsafe 驗收。本輪沒有 live-control profile。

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
processing completion 保留各自語義。不同時間域保持 `TIME_INCOMPATIBLE`。

Vehicle v1 的 `frame` 為 parent，位置與線速度在該 frame 表示。
`orientation_wxyz` 使用 Hamilton WXYZ，旋轉方向為 body FRD 到 parent；
PX4 adapter 沿用本地 `msg/versioned/VehicleAttitude.msg` 及
`ATTITUDE_QUATERNION.hpp` 的 FRD→NED 來源語義。可選 covariance 為 row-major
6×6 pose tangent covariance，順序為 parent frame 的 x/y/z 與小角度 x/y/z，
單位依元素為 m²、m·rad、rad²。未知 covariance 保持 null。
角速度有值時要求獨立 `angular_velocity_frame`。Perception 保留來源幀身份、像素、尺寸、原始時間及
可選接收／處理完成時間。未知值與未知 covariance 使用 `null`。
OpenVINS adapter 保留 `openvins_G`、原生整數 dataset timestamp 與位置／速度，
其原生 JPL quaternion 到共同姿態的映射仍待資格驗證，因此該 VIOState
以 `INVALID` 和具體 reason 呈現，原生 quaternion 留在來源紀錄。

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
CombinedState／Observation／仲裁／健康轉移等衍生事件。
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

待完成的資格驗證包括最終載板驅動／IMU／校準、OpenVINS 姿態與共同 frame 映射、受控 SITL 出口整合，以及實際工作負載下的資源與時限。USB mode、跨機 endpoint、ARM64 toolchain／依賴與配置上限依現有部署說明及各輪證據核對。軟體選擇只在影響架構時更新本文件；具體值歸配置，測試流水歸 PLAN。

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
