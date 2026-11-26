# RM27 Onboard

**RK3576 是唯一機載平台（2026-11-11）。** 不再使用 M3C 硬體。
既有 P1 在 RK3576 執行，其 Linux detector 仍使用歷史 M3C Tracking 來源；
此平台決定沒有改動該 release、建置依賴或驗收範圍。

機載子工程位於總倉 `onboard/`。需求、設計和階段見
[SPEC](.agents/docs/SPEC.md)、[DESIGN](.agents/docs/DESIGN.md)、
[ROADMAP](.agents/docs/ROADMAP.md)。下列 PC 命令從總倉根目錄執行。

## 視覺組原碼導讀與本機審閱

Onboard 是總倉的系統整合程式，連同 `deploy/rk3576/`、`configs/rk3576/`、
`tests/onboard/` 交付；綠燈算法與 OpenVINS 工具分別由 Tracking、VIO 元件維護。
建議按實際資料流閱讀：

| 入口 | 要看什麼 |
|---|---|
| [`src/main.cpp`](src/main.cpp) | C++ CLI、配置診斷、已安裝 runtime 的呼叫邊界 |
| [`python/vision.py`](python/vision.py) 與 [Tracking](../components/rm27_tracking_rk3576/README.md) | UVC／錄製影像經 Tracking 管線送進 C++ detector，逐幀像素、預測／量測及缺失身份 |
| [`python/monitor.py`](python/monitor.py)、[`telemetry.py`](python/telemetry.py) | worker 啟停、狀態、錄製／回放與 MAVLink 欄位 freshness；monitor 預設不發送 |
| [`python/runtime_adapters.py`](python/runtime_adapters.py)、[`runtime_state.py`](python/runtime_state.py)、[`runtime_coordinator.py`](python/runtime_coordinator.py) | producer → 有時間／frame／epoch 的 State／Observation → 被動仲裁與事件回放 |
| [VIO 離線入口](../components/rm27_vio/tools/openvins/README.md) 與 `vio_from_native_pose` | 配對 Camera＋IMU 的 OpenVINS 輸出；原生 JPL 姿態／共同機身 frame 尚未資格化，adapter 明確輸出 `INVALID` |

因此，綠燈像素不是自身 VIO，收到 PX4 遙測也不表示 VIO 已送入 PX4。
`first_flight*.py` 是另有執行選項與准入檢查的任務候選；
`research.py` 是依賴 `rm27_sim`／PX4／模型的 PC 仿真適配。原碼可以審閱，
它們不屬於下列 P0 診斷建置的執行內容。實拍 VIO、PX4 融合和真機飛行仍需各自驗收。

Linux 主機的 P0 建置只需下列系統依賴及四個相對目錄 `onboard/`、
`deploy/rk3576/`、`configs/rk3576/`、`tests/onboard/`。
Python runtime／監看測試另需 Tracking 的 `src/`、OpenCV、NumPy、pytest 和
`pymavlink==2.4.49`；完整 `verify_pc.py` 還需要總倉 `rm27_exchange/`、
`contracts/v0.1.0/`、`tests/contracts/` 及其小型 fixtures，依賴固定在
[`requirements-pc.txt`](requirements-pc.txt)。原始影片／IMU／ULog、外部 OpenVINS
source/build、BSP/sysroot、相機校準、PX4 firmware 和 Sim 資產須另行提供，
不隨原碼交付；缺少原始記錄的測試保持 SKIP／NOT_RUN。

Linux 主機需要 Git、CMake ≥ 3.19、C++17 編譯器、JsonCpp 開發檔、
Python ≥ 3.8 和 GNU binutils。範例使用 Ninja。Debian 套件為
`git cmake g++ libjsoncpp-dev python3 binutils ninja-build`。
Python 用於記錄建置身份、測試、打包和安裝，執行檔本身不需要 Python。

```bash
mkdir -p artifacts
host_build=$(mktemp -d "$PWD/artifacts/onboard-host.XXXXXX")
cmake -S onboard -B "$host_build" -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build "$host_build"
"$host_build/rm27-onboard" --version
"$host_build/rm27-onboard" doctor --config configs/rk3576/onboard.json
ctest --test-dir "$host_build" --output-on-failure
```

收到不含 `.git` 的視覺原碼交付包時，先保留完整相對目錄及
`SOURCE_MANIFEST.json`，在 configure 命令加上
`-DRM27_SOURCE_MANIFEST="$PWD/SOURCE_MANIFEST.json"`。
這是明確選用的 source-export 模式：每次建置會核對 manifest 中的原碼 hash、
大小、模式與路徑，並確認必要 build inputs 均被涵蓋；不接受越界路徑或 symlink。
建置身份保留來源 revision，固定標為 `development`，另記錄
`source_kind=working_tree_export` 和 manifest SHA-256；它不是該 Git commit 的乾淨建置。
一般 Git checkout 仍用上面的原命令。修改已封存原碼後必須重新產生 manifest；
要重現 source-export 建置需保留完整交付包，僅有 runtime 執行檔或輸入子集不足以重建它。

版本資訊含版本號、架構、
Git HEAD、clean／development 和建置輸入 SHA-256。P0 配置是完整 JSON 檔，
目前只接受 `schema_version: 1`、`profile: rk3576_p0`、
`mavlink_mode: receive_only`。Doctor 檢查配置結構與內容，可選能力會顯示
`NOT_CONFIGURED`。診斷退出碼為 `0` 通過、`1` 配置失敗、`2` 命令列用法錯誤。

安裝後預設使用該 release 的 `configs/onboard.json`，從可執行檔位置解析；
可用 `doctor --config FILE` 驗證 release 之外的完整本機配置。
ARM64 打包及安裝命令見 [RK3576 部署說明](../deploy/rk3576/README.md)。

## PC 日常離線驗證

```bash
python3 onboard/verify_pc.py --python /path/to/python3.12 --out artifacts/pc-check-001
# 不含 .git 的交付包，明確附上來源 manifest：
python3 onboard/verify_pc.py --python /path/to/python3.12 --out artifacts/pc-check-export \
  --source-manifest "$PWD/SOURCE_MANIFEST.json"
# 已備妥原始 ULog、Navigation recordings 與登錄的 ASM2 檔案時：
python3 onboard/verify_pc.py --python /path/to/python3.12 --out artifacts/pc-check-002 --with-recordings
```

入口建立全新 venv，依 [固定 PC 依賴](requirements-pc.txt) 安裝，執行首飛／虛擬串口、
控制接口、Schema／語義和 Handover 協議測試，再沿用 CMake／CTest／Runtime install
驗證主機版 P0 從安裝位置啟動。可用 `--wheelhouse DIR` 完全從既有 wheels 安裝。
未提供 wheelhouse 時，首次安裝需要 Python 套件索引或本機 pip 快取。
現有 Python 環境不變；完成後刪除臨時 venv／建置目錄，保留測試摘要、JUnit 結果及
小型 P0 staging。既有輸出目錄會拒絕覆寫。Linux 串口測試使用標準函式庫 PTY，無須硬體。

這是乾淨 Python 環境及本機安裝檢查；上述系統建置套件仍須另行提供。PX4、MJCF、
影片／Camera＋IMU 資料、校準及各研究環境不隨此入口安裝。可選錄製測試的缺檔或
來源 hash 不匹配保留原失敗，不改鎖檔。P0 staging 不包含首飛腳本或 Monitor／ARM64
部署資格；通過不代表完成 SITL、真機或完整任務驗收。

## ONB-P1 Monitor

P1 release 在既有 C++ CLI 上提供 `run`、`status`、`stop`、`record` 和
`replay`。安裝後先執行 `rm27-onboard check-monitor` 檢查依賴。
從 release 外部使用一份本機 `monitor.json`。正式範本的 `camera` 與
`telemetry` 預設為 `null`，可個別啟用。

- `camera` 指定 `device` 為 `/dev/v4l/by-id/` 的 UVC 取像節點，並填入
  `width` 和 `height`。用 `v4l2-ctl -d "$device" --list-formats-ext`
  核對支援模式後再選填 `fourcc` 和 `fps`。明確要求的模式不匹配即報錯。
  當前綠燈配置使用 1920×1080，選擇其他尺寸時需提供相符的
  `--green-config`。錄製前固定相機及照明設定。
- `telemetry` 指定 `bind` 和 `peer`，各為 `["IPv4", port]`，以及
  `system`、`component`、`ttl_s`。peer 為 PC SITL 來源，bind 為 RK3576
  接收端。預設零發送。只有顯式列入 `allow_tx` 的 `HEARTBEAT` 或 `TIMESYNC`
  可以經過發送出口。USB 和 SITL 結果分開記錄。
- 綠燈輸出使用來源幀像素。狀態、直接量測、預測和缺失分開；每筆結果帶
  application sequence、來源序號及 stream epoch。V4L2 clock flags 與 receipt
  分別記錄。即使驅動回報 SOE，也保留 `unverified`，未校準時不輸出實體角度與位姿。
  每次打開 UVC 時讀回白平衡狀態和驅動色溫。白平衡讀值與曝光控制讀值
  均未與個別畫面同步。
- 每次執行使用新的資料目錄。`samples.jsonl` 記錄有界健康、資料 age、
  queue、CPU ticks、RSS 與 thermal 讀數。`status.json` 提供當前狀態。
  錄製會同步寫入原始 payload，慢處理可能造成相機來源掉幀。
  監看的 `vision.json` 是最新狀態快照：首幀、每個狀態發布間隔內至多一次
  （間隔不超過一秒），正常結束時補寫最後一幀。錄製／回放的逐幀結果仍寫入 `frames.jsonl`。
  `record_max_bytes` 限制 payload，幀數和時間另外限制結果及狀態檔。
  `record` 只接受至多 60 秒的 profile。中斷的錄製保留不完整標記。

```bash
cli=/opt/rm27/current/bin/rm27-onboard
"$cli" run --config "$monitor_config" --out "$run_dir"
# 另一個 shell
"$cli" status --out "$run_dir"
"$cli" stop --out "$run_dir"
"$cli" record --config "$record_config" --out "$record_dir"
"$cli" replay --input "$record_dir/vision/recording" --out "$replay_dir"
```

用 `v4l2-ctl -d "$device" -C white_balance_automatic,white_balance_temperature`
取得拍攝前白平衡。若要做色溫比較，在固定照明下同時拍白紙或灰卡與綠燈，
保留設定讀回、原始樣本及恢復值。這次 icSpring 的 5100 K 結果屬當次場景，
正式配置範本維持不寫相機控制。

回放保留原始時間，另建 replay receipt timeline。回放摘要記錄原錄製
manifest 和 detector 配置的 hash。部署及 SITL 命令見
[RK3576 部署說明](../deploy/rk3576/README.md#onb-p1-監看部署)。

## 被動健康查詢 v1

開發版沿用原 `run/status/stop` 入口，在 `status.json` 和 `samples.jsonl`
加入 `system_health`。沿用 monitor、vision worker 和 telemetry receiver，
並呈現 camera／perception／tracking、State／Observation、可選 VIO 及錄製狀態。
各模組分別顯示程序可用性、原始更新時間、boot 身份、age、TTL、狀態及錯誤。
未配置顯示 `NOT_CONFIGURED`，正常缺失觀測不會使 vision worker 判為失敗。

`status` 會核對 supervisor PID／start ticks、boot 和 publication freshness。
程序仍存在但停止發布時顯示 `DEGRADED`，退出或 clock 身份不符顯示 `FAILED`。
查詢會使過期快取失效，保留磁碟上的原始證據。Linux monotonic receipt
與 status publication 的差值只作應用監看，曝光端到端 latency 仍未知。

主機回歸使用既有測試檔。`RM27_TEST_MONITOR` 可指定隔離 staging 的實際 CLI，
跨架構測試需在相應設備上執行。未提供 detector 時相關兩項測試顯示 SKIP。

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/onboard/test_p1.py -q -rs

RM27_TEST_MONITOR="$staging/bin/rm27-onboard" \
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -m pytest tests/onboard/test_p1.py -q -rs
```

新健康功能需重新經過既有 CMake Runtime install 清單進入 staging。
ONB-ARCH-02 的軟體 Gates 與硬體驗證範圍見 ROADMAP 及既有活動 PLAN。

## ONB-ARCH-02 Runtime 基礎

開發版在既有監看發布週期內產生 `status.json` 的 `runtime` 欄位，包含
CombinedState、Observation、admission 結果、各來源算法 validity、四個 latest-value
slot 的深度、組裝耗時及被動仲裁結果。資料 age 只在相同 clock domain／epoch
時計算。像素、狀態、遙測與 estimator 各有獨立缺失原因。

模組為 `onboard/python/runtime_contracts.py`、`runtime_state.py`、
`runtime_adapters.py`、`runtime_interfaces.py`、`runtime_coordinator.py` 與
`runtime_events.py`。既有 `monitor.py` 管理啟停與發布，算法沿用 component。
接口採 SI、具名 frame、Hamilton WXYZ 及明確角速度 frame。
Observation context 僅接受有限字串標籤，Ground Truth 留在 evaluation 紀錄。
Navigation／Policy 協議及仲裁目前產生被動提案，SITL readiness 限於軟體接口。
同步 Policy timeout 屬協作式檢查，搶占阻塞推理需要後續隔離整合。

使用隔離候選的 CLI 與新的 output 目錄。`monitor_config` 使用既有完整 profile，
按本輪資料來源配置 camera／telemetry。以下候選需由 Runtime install 清單產生。

```bash
cli="$candidate/bin/rm27-onboard"
"$cli" check-monitor
"$cli" run --config "$monitor_config" --out "$run_dir" --runtime-record
# 另一個 shell
"$cli" status --out "$run_dir"
"$cli" stop --out "$run_dir"
# run 正常結束後，以錄製的評估時間重算 typed runtime 結果。
"$cli" replay-events --out "$run_dir"
```

`--runtime-record` 在 run output 中保存 `runtime-events.jsonl` 及
`runtime-events-manifest.json`，上限為 16 MiB／10,000 events，單筆至多 1 MiB。
來源身份、時間、順序、配置與 SHA-256 一起核對。容量／寫入錯誤使錄製標記
incomplete 並公開 reason，其餘監看繼續。`record` 自動加入同一 sidecar，
影像錄製繼續沿用原容量／時間限制。完成標記代表應用程式寫入完成。

VIO snapshot 由已部署 runner／資料 adapter 產生完整 v1 VIOState JSON，
使用原始來源時間、frame 及有效性，以 atomic replace 發布。單檔上限 64 KiB。
沿用同一 CLI 可選加入以下參數。

```bash
"$cli" run --config "$monitor_config" --out "$vio_run_dir" \
  --runtime-record --vio-state "$vio_snapshot"
```

OpenVINS native adapter 保留原生 dataset clock／`openvins_G` 資料。
JPL quaternion 及 frame 映射尚待資格驗證，其 typed VIOState 因此呈現 INVALID
及原因。各時鐘獨立，USB、dataset 與 PX4 的資料相容性依契約檢查。
status 對停住、退出、跨 boot 或過期 runtime 重新評估有效性，
保留原 publication timestamp 與磁碟證據。

受影響的軟體測試可由總倉根目錄執行，硬體量測另依活動 PLAN。

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest \
  tests/onboard/test_runtime_state.py tests/onboard/test_runtime_interfaces.py \
  tests/onboard/test_runtime_adapters.py tests/onboard/test_runtime_events.py \
  tests/onboard/test_runtime_coordinator.py tests/onboard/test_runtime_monitor.py tests/onboard/test_p1.py -q -rs
```

## ONB-NAV-01 非接觸航向對準

PC 研究入口重用既有 MuJoCo mounted camera、C++ detector、PX4 SITL 及其馬達物理回路。
位置穩定採 truth-generated ODOMETRY 經 PX4 EKF2，影像提供水平航向修正。
本輪使用靜態綠色仿真標記，啟用 heading profile。Nominal 為 15° 起始航向，
blackout profile 包含小幅側移及 1 秒合成鏡頭遮擋。相機固定 640×480 @10 simulation Hz。
真實 RK3576 原生 720p USB 保持獨立被動觀測來源。

由總倉根目錄執行，先依 Sim component README 準備其 Python、MuJoCo、PX4 ELF
及 RK3576 Tracking 元件的原生 detector。下列路徑使用 PC 建置的 ELF，
其 SHA 與當次結果一起記錄。

```bash
cd /home/shiuhou/Projects/rm27_drones
PY=/home/shiuhou/venvs/mujoco/bin/python
DETECTOR="$PWD/components/rm27_tracking_rk3576/detector/build/video-replay/dart_rgb_stream"
FIRMWARE="$PWD/components/rm27_drone_px4/artifacts/deps/PX4-Autopilot"
RUN="$PWD/onboard/.agents/runs/onb-nav-01/manual-live"
MUJOCO_GL=egl PYTHONPATH=components/rm_uav_mujoco/packages/physics/src \
  "$PY" onboard/python/research.py live \
  --config configs/rk3576/nav_heading_sim.json \
  --firmware-source "$FIRMWARE" --instance 86 \
  --detector "$DETECTOR" --detector-config configs/rk3576/nav_sim_green.conf \
  --output "$RUN"

MUJOCO_GL=egl "$PY" onboard/python/research.py replay \
  --recording "$RUN/flight/camera/recording/manifest.json" \
  --expected-results "$RUN/vision/results.jsonl" \
  --detector "$DETECTOR" --detector-config configs/rk3576/nav_sim_green.conf \
  --output "$PWD/onboard/.agents/runs/onb-nav-01/manual-replay"
```

每次選擇尚不存在的 output 和未被占用的 instance。遮擋測試改用
`configs/rk3576/nav_heading_blackout_sim.json` 及另一 output／instance。
相機最多 550 幀／512 MiB，simulation 上限 55 秒、flight wall 上限 240 秒，
場景準備時間另計。Sim runtime 將 MAVLink endpoint 綁定 127.0.0.1，獨立工作目錄管理 SITL。

`summary.json` 保存源碼／配置／detector／firmware 身份、獨立物理評分及回放結果，
`metrics.json` 分開列 capture／processed wall FPS、simulation FPS、P50／P95／P99、
age、queue 及資源。完整命令 CPU 包含建場景與自動回放，live parent 資源另列。
`render_complete_to_local_udp_send_fresh_command` 的起點是 rendering 完成，終點為
本機 UDP send 返回。保持失效命令時的舊參考 age 另列，曝光端延遲未知。
回放核對原始像素及 detector 結果，沒有離線重建全部 PX4 指令。

本輪兩個 PC 場景通過，板端正式 P1 通過 10 秒原生720p 被動短測，所取樣結果均 LOST。
尚無本輪真實目標驗收、ARM64 servo 或跨機閉環。正式 P1 release 保持原身份，
本輪不新增 ARM64 安裝產物。整體狀態與實測值見既有 ROADMAP。

## 首飛任務第一版：離地 1 m → 初始機頭方向 3 m → LAND

入口為 `onboard/python/first_flight.py`，配置為
`configs/rk3576/first_flight.json`。這是供審閱的獨立開發候選，沒有加入既有
P0/P1 monitor、systemd 或 ARM64 發布包。只使用 PX4 自己的定位與內迴路，
不使用 sysid 占位慣量、相機、VIO 或任何模擬真值來補定位。

在總倉執行以下兩個命令，均不開啟通訊、不控制設備：

```bash
/home/shiuhou/venvs/mujoco/bin/python onboard/python/first_flight.py plan \
  --config configs/rk3576/first_flight.json
/home/shiuhou/venvs/mujoco/bin/python onboard/python/first_flight.py demo \
  --config configs/rk3576/first_flight.json
```

`plan` 顯示配置、未填項、目標公式及階段。`demo` 用**合成狀態理想跟隨參考**，
以初始 NED `(10,-2,-0.04)`、機頭東向展示目標 `(10,1,-1)`，最後同平面降落。
示例安裝高度 0.04 m、最低電壓 7 V 都只用於這個合成演練；不是實機測量或建議電池限值。
演練的 LAND 為即時合成回覆，沒有飛行控制器、物理模擬或真實 PX4 firmware；
`passed` 只代表狀態流程完成，不能算 SITL／載板／真機 PASS。

預設高度 1 m、距離 3 m、垂直／前進參考速度 0.2 m/s、加速度 0.2 m/s²，
到高與到點各穩定 3 s。速度／加速度限制作用於參考，不保證實機反應。
啟動時保存機頭方向，保持整段相同 yaw；高度使用
`初始 local z + 初始位置參考點離地高度 - 目標離地高度`，終點地面假設與起點同高。

### 配置與唯讀檢查

原配置刻意保留 `execution_enabled:false`、`link:null`、
`initial_reference_height_m:null`、`min_battery_voltage_v:null`。
安裝高度是 PX4 local position 所代表的機體參考點在落地時距起飛平面的高度，
不是光流感測器量程下限。實機最低電壓須依電池與已審查條件填入。

UDP `link` 沿用 `bind:[IPv4,port]`、`peer:[IPv4,port]`、`system`、`component`。
串口可明確配置 `transport:"serial"`、絕對 `device`、`baud`、`system`、`component` 和 `reconnect_s`。
不掃描設備或網路、不猜飛控 ID。串口只完成 Linux 虛擬 PTY 驗證；實際接線和電氣另驗。
設定好端點後，沒有 `admission` 的 `check` 仍為零發送：

```bash
python3 onboard/python/first_flight.py check --config configs/rk3576/first_flight.json --seconds 5
```

PX4 須已向此端點發布 `HEARTBEAT`、`LOCAL_POSITION_NED`、`ATTITUDE`、
`ESTIMATOR_STATUS`、`EXTENDED_SYS_STATE`、`SYS_STATUS`、`RC_CHANNELS`。
未配置 `admission` 時 check 不要求訊息、不設定 stream rate、不改參數、不發 heartbeat。
帶 `admission` 時僅增加 AUTOPILOT_VERSION／指定 PARAM_VALUE 的讀取請求，結果為 `read_request_identity_check`。
預設接收 age 上限：位置／姿態 0.5 s、估計器 1.5 s、RC 1 s、heartbeat／地面／電池 2.5 s。
預檢需 disarmed、地面、靜止、POSCTL；PX4 預檢與 RC health 位元、位置／速度估計旗標須存在且有效。
缺失或來源不符會明示失敗，不能由 heartbeat 推斷全部狀態有效。

### 致動入口與退出行為

`run` 有真實 MAVLink 致動能力；它同時要求 `--execute`、配置
`execution_enabled:true`、已填安裝高度／電池限值／端點及新的 `--output`。
另外必須提供已審查的 `admission`：`profile_id`、`firmware`、typed `parameters`、
`source_sha256`、`mission_sha256`、`timeout_s`。欄位校驗及雜湊工具見
`first_flight_identity.py`；期望值來自已核對來源，不能從現場飛控自動學習成准入標準。
核對不符／逾期時拒絕啟動或退出任務，保存實際觀測。這是版本metadata和具名參數子集核對，
不是完整飛控binary認證。原SIH失敗與新ASM2光流測試分別保留，均不直接給予真機資格。
提供程式碼不等於已授權真機執行，仍需相應情境的明確授權。

流程為預檢 → 1.5 s setpoint 預送 → 請求 Offboard → 遙測確認 → 請求正常 ARM →
遙測確認 → 起飛 → 穩定 → 前進 → 停穩 → 正常 LAND → 看到落地及 disarmed。
命令不自動重試；模式被接管即停止，不自行重入 Offboard。
參考會按實際跟隨程度減速，使用最大跟蹤誤差的一半保留起飛反應餘量；原 0.6 m
最大偏差未放寬。ARM 發出後等待實際 armed heartbeat，不重套發出前的靜止條件。
資料過期／epoch 變更／明顯座標跳變、姿態／跟蹤偏差、電池低、超時或迴圈停頓會中止；
仍持有 Offboard 且鏈路可用時請求 LAND，異常後落地仍判任務 FAIL。
失去通訊依賴 PX4 本身已核對的失效保護。沒有強制解鎖、空中 DISARM、參數寫入或重啟。
第一次 Ctrl+C 在仍持有控制時請求降落並有界等待；第二次直接退出。
傳輸／磁碟錯誤僅能 best-effort 請求 LAND，未確認落地不會報成功。

UDP 及未簽名 MAVLink 的來源／CRC 過濾不是身份認證；只能用於受控可信鏈路。
LOCAL_POSITION_NED 沒有完整 reset epoch；第一版檢查可見位置不連續、來源時間倒退，
另監看同來源 ODOMETRY reset counter（若有）。接收端另以每個topic最小接收時間差檢查積壓、倒退、突跳；重連清空狀態、身份與epoch，
LAND期間也先核對epoch。未知的首次固定延遲、小幅平滑reset及無訊息支持的時鐘原點仍無法證明；
不能將相對延遲guard當作完整時鐘同步或估測器重設檢測。加速仿真不可直接當作正常秒速時鐘。
現有 P0/P1 發送限制、正式包與硬體狀態保持原資格。

2026-11-18 歷史首飛軟體為61 PASS、Onboard 255 PASS／2 SKIP；當時身份尚未接入runner。
現行runner已保存 `identity_admission`、`firmware_identity`、`parameter_snapshot` 與來源一致性。
歷史 SIH fixture 另行保存實際 firmware、參數、ULog 與來源 SHA，不能當成 runner 已完成身份准入。

### RK3576 對 PC SIH 實測（2026-11-18）

SSH 以使用者提供的新位址恢復，保留原主機金鑰核對。僅在板端新 `/var/tmp` 目錄執行候選，
正式 P1 release manifest 前後相同。PC 使用 PX4 v1.17.0／`d6f12ad1c4`、instance 21／ID 22，
內建 SIH 通用 **1 kg** 四旋翼及模擬 GPS／baro／IMU；不是 132.6 g 辨識模型，也不是光流定位。
模擬 RC 由 PC loopback 輸入 PX4，板端只收 PX4 自行產生的狀態，不偽造健康遙測。

| 實測範圍 | 結果 |
|---|---|
| PC 本機／RK3576 跨機遙測預檢 | PASS；兩者發送均為 0，板端最後 5.03 s 收 1,563 訊息 |
| PC 同腳本 headless 閉環任務 | FAIL；38.46 s 結束，tracking_deviation，中止並落地、自動 disarm |
| RK3576 跨機 headless 閉環任務 | FAIL；23.96 s 進入 HOLD，31.34 s tracking_deviation，41.78 s 落地、自動 disarm；未進入 FORWARD |
| live-view／光流測距專用條件／最終載板／真機飛行 | NOT_RUN |

61 項軟體測試包含實際 PX4 旗標語義、ARM 確認延遲及起飛時參考煞停。
最終板端取樣迴圈最大間隔 68.7 ms，未觸發 250 ms 限制；這不是網路或感測器端到端延遲。
通用 SIH 的位置保持尚未滿足任務；根因未確定，不能由本次失敗判定真機光流或開發板有問題。
獨立 ULog 真值顯示板端試飛最大高度約 1.342 m，不能將估計器到高宣稱為真值精確 1 m。
當前證據是[本機 review.json](../artifacts/first-flight-sih.w1icu0hq/review.json)；
早期旗標／ARM 等待／跟蹤失敗保留在 `artifacts/first-flight-sih.5htympj8/`。
以上為2026-11-18歷史結果；本機新ASM2與軟體故障驗證沿下方入口，真機資格仍未通過。

run 的新 output 保存至多 8 MiB 的 `trace.jsonl` 及配置／來源 SHA／階段／結果摘要。
不覆蓋原日誌；no-link plan/demo 預設只印出結果。

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/onboard/test_first_flight.py -q
```

### PC ASM2 光流／測距首飛驗證

沿用 Sim 的原生 ASM2 1.0.0／142 g 模型、數值光流／測距產生器及固定 PX4 v1.17.0，
只建立localhost連線。無GPS／外部定位注入；truth僅作感測器生成與獨立記錄。
選用模型既有 `free_flight_dt_s=0.001`，與0.1ms接觸profile分別標識。
`EKF2_MIN_RNG` 依模型停地高度及DISTANCE_SENSOR厘米編碼設定為0.02m；它是停地預期讀數，
不是感測器最小量程，更不是實機安裝校準。此參數也需通過執行前准入。
慣量為CAD估計、推力／力矩／電機lag及理想地面光流仍未實機校準。

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27_sim.autopilot.first_flight \
  --aircraft components/rm27_sim/data/shared_aircraft/aircraft.json \
  --firmware components/rm27_drone_px4/artifacts/deps/PX4-Autopilot \
  --mission onboard/python/first_flight.py --config configs/rk3576/first_flight.json \
  --output artifacts/first-flight-flow-new
```

需先安裝 Sim、`rm27-px4-sitl`、pyulog，並提供已登錄的ASM2資產和固定PX4 build；
一般PC離線測試入口不自動下載或建置這些輸入。輸出需用新目錄。runner有界啟動／清理自己的
模擬器，以已知build與profile產生任務准入設定，保存ULog、truth、指令／狀態trace、完整參數、
模型與程式hash。`summary.json` 分列任務結果、取樣物理核對及融合作用證據；不完整資料不能PASS。
數值光流不等於真實影像光流；此入口不使用相機或VIO，也不驗證接觸或完整四Q任務。
