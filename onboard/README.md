# RM27 Onboard

## 與 Non-RL 協作

[雙向閱讀、現有調用接口與進度對照](../docs/INTEGRATION.md#onboard-non-rl-cooperation)。
新位置任務核心與 Non-RL 接觸／恢復控制器屬不同層級；已有 reference_tracking 與 rm27_exchange 接線可復用，先核對接口及驗證範圍。

**RK3576 是唯一機載平台（2026-11-11）。** 不再使用 M3C 硬體。
現行 Linux detector 與影像管線由 `components/rm27_tracking_rk3576/` 提供；
既有 P1 的歷史建置來源依該 release manifest 保留，M3C 不是新建置的部署依賴。

機載子工程位於總倉 `onboard/`。需求、設計和階段見
[SPEC](.agents/docs/SPEC.md)、[DESIGN](.agents/docs/DESIGN.md)、
[ROADMAP](.agents/docs/ROADMAP.md)。下列 PC 命令從總倉根目錄執行。


## 位置任務快速入口

先執行 `onboard/mission list` 和 `onboard/mission check custom`，再用 `onboard/mission simulate custom`。三條命令都在電腦上執行。修改 [custom.json](../configs/rk3576/custom.json) 的動作順序，或參考 [waypoints.json](../configs/rk3576/waypoints.json) 組合航向、定點與高度變化。

[任務設計、調參、即時狀態與資料位置](MISSIONS.md) · [閉環驗證](MISSIONS.md#本機-px4-閉環驗證) · [唯讀 Non-RL 參考回放](MISSIONS.md#non-rl-互相參考與接入)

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
slot 的深度、組裝耗時及被動仲裁結果。資料 age 須使用相同 clock domain／epoch，
或下述有效的顯式時鐘映射。像素、狀態、遙測與 estimator 各有獨立缺失原因。

模組為 `onboard/python/runtime_contracts.py`、`runtime_state.py`、
`runtime_adapters.py`、`runtime_interfaces.py`、`runtime_coordinator.py` 與
`runtime_events.py`。既有 `monitor.py` 管理啟停與發布，算法沿用 component。
接口採 SI、具名 frame、Hamilton WXYZ 及明確角速度 frame。
Observation context 僅接受有限字串標籤，Ground Truth 留在 evaluation 紀錄。
Navigation／Policy 協議及仲裁目前產生被動提案，SITL readiness 限於軟體接口。
同步 Policy timeout 屬協作式檢查，搶占阻塞推理需要後續隔離整合。

PX4 monitor 可被動接收 `ODOMETRY`、`ESTIMATOR_STATUS`、`HEARTBEAT`，由
`vehicle_from_monitor(status)` 直接產生同一原生時間戳的 VehicleState。
位置／線速度為 local NED，角速度保留 body FRD；quality=0 不代表健康，仍須新鮮且同 epoch 的估測旗標。
原生流一旦出現，不因過期而回退拼接舊 position／attitude；reset 清除舊狀態。
未映射 PX4 與主機時鐘時，主機時間評估仍為 `TIME_INCOMPATIBLE`，此接入不取得控制權。

可選的 PX4–host 時鐘映射預設停用。在 `telemetry.allow_tx` 明確允許 `TIMESYNC`，
並提供完整的 `telemetry.timesync` 五個欄位才啟用；只允許發送不會自動建立映射。

| 欄位 | 明確宣告的限制或假設 |
|---|---|
| `request_interval_s` | 主機發送同步請求的最小間隔 |
| `max_rtt_s` | 可接受的請求至回覆時間上限 |
| `valid_for_s` | 每次接受回覆後，映射可用的主機時間窗口 |
| `source_quantum_ns` | 每次原生時鐘讀值的絕對誤差上界；包含回覆與待映射樣本各自的誤差 |
| `max_rate_error_ppm` | 相對時鐘速率誤差上界，按來源時鐘秒計算 |

限制須滿足 `0 < max_rtt_s <= request_interval_s <= valid_for_s <= 30`。
三筆相關且互相一致的回覆才產生有效 `ClockMapping`；原生 ODOMETRY 時戳及 epoch
保留在 `SynchronizedTimestamp`，不改寫為接收時間。`timestamp_age` 提供 age 區間；
StateBuilder 以最大 age 檢查 TTL，狀態的 `age_s` 是區間中點。缺失、過期或跨 epoch
的映射不能使資料有效，來源時鐘不連續會清除舊位置與健康，等待新資料和重新同步。
映射到期後須重新取得三筆一致回覆，仍核對到期前的偏移歷史。Runtime sidecar 保存
`channel_reset`，回放會重現清除事件。
本機仿真診斷使用的 0.2 s／0.010 s／0.5 s、4,000,000 ns／10,000 ppm
依序對應上表；它們是顯式仿真假設，不是硬體設定、量測精度或 Camera–IMU 同步資格。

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
串口可明確配置 `transport:"serial"`、絕對 `device`、`baud`、`system`、`component` 和 `reconnect_s`。光流首飛候選使用 `921600`；配置中的 `component` 是飛控 autopilot（通常為 `1`），不是 rk1 自己發送 heartbeat 使用的 component `191`。
不掃描設備或網路、不猜飛控 ID。串口只完成 Linux 虛擬 PTY 驗證；實際接線和電氣另驗。
設定好端點後，沒有 `admission` 的 `check` 仍為零發送：

```bash
python3 onboard/python/first_flight.py check --config configs/rk3576/first_flight.json --seconds 5
```

PX4 須已向此端點發布 `HEARTBEAT`、`LOCAL_POSITION_NED`、`ATTITUDE`、
`ESTIMATOR_STATUS`、`EXTENDED_SYS_STATE`、`SYS_STATUS`、`RC_CHANNELS` 及
`DISTANCE_SENSOR`。啟用光流近地准入時，測距以獨立 receipt／freshness 保存，
低於 0.15 m 起飛前要求已著地且速度在容許值內，整段要求 `POS_HORIZ_REL` 及新鮮有效的正測距。
未配置 `admission` 時 check 不要求訊息、不設定 stream rate、不改參數、不發 heartbeat。
帶 `admission` 時僅增加 AUTOPILOT_VERSION／指定 PARAM_VALUE 的讀取請求，結果為 `read_request_identity_check`。
預設接收 age 上限：位置／姿態 0.5 s、估計器 1.5 s、RC 1 s、heartbeat／地面／電池 2.5 s。
預檢需 disarmed、地面、靜止、POSCTL；PX4 預檢與 RC health 位元、位置／速度估計旗標須存在且有效。
在 0.15 m 邊界及以上必須有 `PRED_POS_HORIZ_REL`；控制權已取得後任一准入失效會立即請求 `LAND` 並進入 `ABORT_LAND`。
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

### 本機任務診斷與分開啟動（2026-11-30）

`python onboard/python/mission_report.py RUN_DIR` 將已保存的 summary、trace、truth及ULog融合摘要
生成單檔 `report.html`；沒有網路或控制輸出。估測／物理真值、來源時鐘與第一個已記錄失敗分開顯示。
fixture 可加 `--report-script onboard/python/mission_report.py`，於任務退出後自動生成。

首飛 fixture 的 `--external-mission --fixture-host PC_IP --mission-host MISSION_IP` 只啟動PC物理及PX4，
輸出READY及 `RUN_DIR/mission-config.json` 後，另一程序使用同一份已准入設定執行：

```bash
python onboard/python/first_flight.py run --config RUN_DIR/mission-config.json \
  --execute --output RUN_DIR/mission
```

同機使用兩端127.0.0.1；跨機使用已確認可達的兩個明確IPv4地址，並把設定和相符來源交給任務主機。
回收任務的summary／trace到原 `RUN_DIR/mission` 後，執行
`python -m rm27_sim.autopilot.first_flight --assess-output RUN_DIR`。
跨主機monotonic尚無時間映射，物理停穩評價顯示BLOCKED；不拿兩台機器的時間直接相減。
本輪開發板SSH timeout；使用者確認未開機，新的RK3576執行尚未完成。這些命令只描述已隔離的SITL。

`--profile flow_no_mag` 在原控制基線移除模擬磁量測和磁融合，保留1cm診斷光流下限；
`--profile mtf_no_mag` 使用8cm光流下限與獨立2cm–6m測距範圍。
前者已完成本機1m→3m→LAND；後者在地面以navigation_invalid拒絕起飛。
不能用診斷profile的成功代替真實近地策略。
新增profile需要重建PX4元件wheel。從總倉建立獨立套件目錄，保留共用venv：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m pip wheel ./components/rm27_drone_px4 \
  --no-deps --no-build-isolation --wheel-dir artifacts/px4-sitl-autonomy
/home/shiuhou/venvs/mujoco/bin/python -m pip install --no-deps \
  --target artifacts/px4-sitl-autonomy/runtime \
  artifacts/px4-sitl-autonomy/rm27_px4_sitl-0.1.0-py3-none-any.whl
```

下方新的視覺命令以PYTHONPATH選擇這個套件。其他fixture命令也可使用同樣前綴。
建置契約見 [PX4元件說明](../components/rm27_drone_px4/README.md#reusable-local-px4-sitl-transport)。

### 完整非接觸視覺任務候選

`visual_mission.py` 重用首飛的健康、控制權、epoch、跟蹤偏差與降落流程，新增
起飛／懸停→獲取→對準→接近→觀察3s→退回→降落。
已知固定標記在local NED `(3,0,-1)`，法向 `(-1,0,0)`，前方1m的停穩點為 `(2,0,-1)`；
此為明示模擬地圖。影像只提供方位，距離來自已登錄地圖及PX4位置。
觀測須為同主機擷取monotonic時間，0.3s內有效且連續兩幀；失效凍結前進，持續20s則中止降落。
每個來源epoch、序號、擷取時間和五份任務程式／完整配置皆進入身份與紀錄。

以下從總倉執行，需使用包含新profile的PX4套件以及已建置的**PC x86-64** detector。
板端aarch64執行檔不能在PC直接執行。原生場景的綠色鏡片偵測仍須獨立驗證：

```bash
PYTHONPATH="$PWD/artifacts/px4-sitl-autonomy/runtime" MUJOCO_GL=egl \
  PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  -m rm27_sim.autopilot.first_flight \
  --aircraft components/rm27_sim/data/shared_aircraft/aircraft.json \
  --firmware components/rm27_drone_px4/artifacts/deps/PX4-Autopilot \
  --mission onboard/python/visual_mission.py --config configs/rk3576/first_flight.json \
  --profile flow_no_mag --instance 84 --output artifacts/visual-mission-new \
  --visual-detector components/rm27_tracking_rk3576/detector/build/video-replay/dart_rgb_stream \
  --vision-config configs/rk3576/nav_sim_green.conf \
  --report-script onboard/python/mission_report.py
```

此入口保留相機雜湊、預覽、detector結果和方位紀錄，預設不存大量原始RGB影像。
相機／標記是模擬配置，原生PX4只融合數值光流與測距；沒有VIO、接觸控制或實機部署資格。

`--scene native` 可組合原場地走廊、原綠色鏡片與同一 ASM2；`--marker-light` 明示合成燈亮條件。
地面放置取有限機體範圍的實際凸碰撞支撐，避免中心射線漏掉原地面接縫。
地圖在任務啟動前，以宣告的起飛位置及新鮮、未解鎖的 PX4 local origin 固定註冊；
傾斜板面停距取法向有向距離，懸停高度不變，物理評價另按原場地座標計算。
目前原場地完整閉環 **FAIL**：約0.159倍即時速度，碰撞計算拖慢遙測，解鎖前以 `stale_position` 停止。
保留 [失敗報告](../artifacts/autonomy-visual-native-01/report.html)；不能把平面診斷場景的 PASS 移植到原場地。
HTML 對缺少或過期位置顯示 unavailable，並分列原場地與合成照明來源。

原生場地鏡片的「燈亮」回放可明示使用
`OnboardRecording(..., marker_light={"geom_name":"visual_116", "emission":1.0})`。
此選項預設關閉，僅修改該幀指定渲染幾何的發光值，原模型材質、幾何和物理不變；
frame metadata與summary記錄原值、新值及合成光照來源。不能把它當作實體燈的光度校準。
本輪同22幀原漫反射條件0檢出；明示燈亮後18幀確認（每段先2幀追蹤初始化）。

### 保存參考的 PX4 追蹤候選

`python/reference_mission.py` 重用首飛的起飛、保持、健康／接管檢查和 LAND。
先在 `RATE_HANDOVER` 發送零角速度與固定懸停推力，等待 PX4 心跳反映姿態控制層釋放，
最多 1 s；確認後才啟動 `REFERENCE` 的運動時鐘及軌跡 CTBR。它讀取 Non-RL 已保存的
`paired_nominal_hold2` 在 8.89 s 採納的完整參考及其 ancestry：原座標 −Y 4 cm、運動 1 s、
保持 2 s。參考一次註冊到宣告的懸停目標與初始 yaw；控制器不讀真值或在飛行中重新配準。
本機候選為 50 Hz，原紀錄為 200 Hz；重用 `ApproachTracker`，設定其步長為 0.02 s，
以現有 API 指定平移增益 `(2,2)`，姿態增益仍為 7。明示的
`reference.rate_adapter.profile=asm2_px4_roll_reference_inverse_v1` 將原解析參考率經固定
PX4／ASM2 roll 模型的有界逆濾波器預算，飛行中只加上參考前饋差量；表在開啟傳輸前生成，
涵蓋完整 1 s 運動及 2 s 保持，不移動參考時鐘。捨棄原馬達輸出，不重播原估測器、延續段
增益調度或積分補償，也不繼承接觸／恢復成功。此模型只適用保存的純 roll 參考。

輸入要求原生 PX4 ODOMETRY、同 epoch 的估測健康、NED 位置／速度及 body FRD 角速度。
原始取得時間不變，TIMESYNC 僅附上主機 age 區間；送命令前再次要求最大 age ≤ 原候選 0.09 s。
本次 `reference.timesync` 的五項明示假設為請求間隔 0.2 s、RTT 上限 **0.05 s**、有效期 0.5 s、
每次來源讀值誤差上界 4,000,000 ns、速率誤差上界 10,000 ppm；欄位語義見上方 Runtime 表。
它們不代表量得的時鐘精度。至少三筆一致回覆才准入；最多保留 7 筆原始量測，選擇完整 age
區間已在 0–90 ms 內的最新一筆，避免把剛收到、時間區間仍觸及未來的資料直接送入控制。
同一筆資料不換時間戳或續期；最新健康、映射或 epoch 失效立即清除待用資料，無合格資料即退出。
通過上述檢查後，以名義 age 做常速度／常 body-rate 推算，原始取得時間及映射完整保留，
派生時間、預測方法和 age 區間另記。名義 age 仍含時間不確定性，並非新量測或已證明的誤差界。
輸出限明確啟用的 127.0.0.1 UDP，角速度向量範數 ≤ 5.7 rad/s，
總推力 0–4.4145 N 依保存模型轉為 0–1；50 Hz 指令 0.04 s 後失效，不適用真機串口。

本機已準備的配置和含 `control.py` 的隔離套件位於忽略的活動資料夾；它們不隨 clone 交付。
備妥原始 Non-RL 紀錄、相符 owning source／模型和固定 PX4 build 後，可從總倉以新 output 啟動：

```bash
PYTHONPATH="$PWD/onboard/.agents/runs/autonomy_01/handover_runtime/site-packages:$PWD/components/rm27_non_rl:$PWD/components/rm27_sim/packages/physics/src" \
  PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  -m rm27_sim.autopilot.first_flight \
  --aircraft data/shared_aircraft/aircraft.json \
  --firmware components/rm27_drone_px4/artifacts/deps/PX4-Autopilot \
  --mission onboard/python/reference_mission.py \
  --config onboard/.agents/runs/autonomy_01/reference-config.json \
  --profile flow_no_mag --instance 87 --max-wall-s 150 --output artifacts/autonomy-reference-new
```

fixture 核對實際本機 binary、機體 registry／metadata、1 ms physics／50 Hz control 與模型身份，
產生帶完整身份准入的 `mission-config.json`，再啟動 `reference_mission.py run --execute`；
81 個明示參數只讀回核對，包含模型依賴的 PID、濾波與 allocator。來源、設定、模型、參數或
adapter hash 不符即拒絕。`rate_adapter` 同時包含 `model_identity` 及其 `model_sha256`；
不能省略對應參數准入，亦不能把本機 binary 檢查當成遠端 binary 的證明。首趟
[reference-01](../artifacts/autonomy-reference-01/report.html) **FAIL**：原生時鐘區間觸及未來，
沒有 CTBR 輸出，中止後落地。量測選取修正後的
[reference-02](../artifacts/autonomy-reference-02/report.html) 送出 64 筆 CTBR，全部時間准入合格
（決策最大 age 62.084 ms），但滾轉振盪使傾角超過原 20° 限制，46.321 s 中止並確認落地停槳。
整趟仍 **FAIL**，原 2 s／1 cm 保持窗未完成而 **BLOCKED**。中止後物理傾角仍升至 40.236°；
最終落地不構成即時停止或恢復資格，見[原始響應圖](../artifacts/autonomy-reference-02/control_response.png)。這不支持採用該追蹤候選；
需先釐清原直接馬達控制與 PX4 角速度迴路的響應差異。光流／測距融合 PASS、ULog 0 dropout。
新的 [reference-03](../artifacts/autonomy-reference-03/report.html) 在上述明示介面下 **PASS**：
51.681 s 完整起降，16 筆交接零率及 150 筆軌跡 CTBR。原 2 s 保持窗實際涵蓋 2.008224 物理秒，
39 個取樣的最大三維誤差 **7.939863 mm**，低於原 10 mm；全 armed 光流／測距融合、原端點
保持及落地停槳 PASS，ULog 0 dropout。模型、韌體與 PID 未改。81 個參數及 9 份任務來源
核對通過；相關 adapters／mission／transport／Sim 檢查合計 163 PASS。此前兩趟 FAIL 保留，
本次只建立這份保存參考的取樣末端保持資格，不能推論三軸、接觸、跨機或真機性能。
原始 [ULog／時間證據覆核](../artifacts/autonomy-reference-03/reference_response_diagnosis.json)
及[曲線圖](../artifacts/autonomy-reference-03/reference_response.png)另存：150/150 軌跡指令逐值匹配，
控制層在首非零指令前 124 ms 釋放；150/150 原始時間 proof 重建 PASS，最大 age 上界
84.700 ms < 90 ms。16 筆交接零率未保存完整 mapping proof，其完整回放為 BLOCKED，
不與上述 150 筆混算。保持誤差按約 52 ms 取樣，不能保證取樣之間連續滿足 1 cm。
Sim 在原參考的 2 s 保持窗獨立檢查 1 cm 三維誤差及物理／主機時長；後續 SETTLE 的 15 cm
首飛容差不能代替這項結果。這是取樣末端保持資格，未驗整條曲線、接觸、恢復或硬體。
原 `configs/rk3576/first_flight.json` 的 1 m／3 m、停用預設及 P0／P1 發送邊界保持原定義。

### PX4 狀態的被動交接

[`rm27_exchange/px4_handover.py`](../rm27_exchange/px4_handover.py) 將原生 typed
`VehicleState` 交給既有 G0：先用 `native_clock_registration(vehicle, decision, id)`
登記原 TIMESYNC proof，再以 `adapt_px4_state(...)` 配合接收方明示的模型、來源、COM、
座標與 epoch 產生 `EstimatedState`。原生奈秒時間和 proof 保存在 extension；G0 浮點秒
只增加表示所需的捨入界，不修改原 90 ms 門檻。接收方仍須提供真實來源的 lineage、
`HandoverRegistry` 及 Snapshot 登記，再呼叫原 `admit_snapshot`／`project_estimated_values`。
此接點沒有控制出口，也不建立估測精度或接觸資格。

既有 reference-03 的[被動交接收據](../artifacts/autonomy-reference-03/passive_handover_receipt.json)
與[完整 Snapshot](../artifacts/autonomy-reference-03/passive_handover.jsonl)可檢視：150 次參考控制中，
124 次能精確配對 ULog `estimator_odometry`（106 個不同樣本），准入及轉成 Non-RL 世界／FLU
資料 **PASS**；26 次無同 timestamp 樣本，保持 **BLOCKED**。這是原日誌重建，不是原始
MAVLink 封包擷取；沒有用真值補齊。舊 16 次 neutral handover 的完整 proof 仍缺失。
terminal planning **BLOCKED**：該平面紀錄沒有目標板登記、完整已施加馬達歷史及 activation，
取得時刻狀態也未資格化為規劃器要求的決策時刻狀態；未呼叫規劃搜尋或發送新指令。

後續 `ReferenceMission` trace 在 neutral／reference 決策保存完整 `native_selected_state`
和 `decision_stamp`；重用樣本不更新 proof。Sim fixture 另在實際 HIL 施加處保存
`actuator_commands.jsonl`：含從 t=0 開始的零輸出、每次完整施加區間、原 FC 時戳、馬達順序及
normalized→N 映射。它記錄指令，非量得的旋翼狀態。完整性另比對寫入紀錄和關檔後內容。
新的 [reference-04 閉環](../artifacts/autonomy-reference-04/report.html) **PASS**：
51.663473 s 完整任務，原 2 s 保持窗涵蓋 2.008146 物理秒，39 個樣本最大三維誤差
8.703478 mm < 10 mm。**167/167** 次決策（17 neutral＋150 reference）直接保存完整
原生 VehicleState／proof，全部 G0 准入及投影通過；147 個不同樣本、20 次原樣重用。
最大 age 上界 76.769 ms < 90 ms，不再依靠稀疏 ULog 重建選中狀態。
16,727 段完整施加紀錄（8 startup zero＋16,719 HIL）連續覆蓋 0–66.908 物理秒，
檔案完整性與原生來源核對通過。數值 flow/range、原 firmware／PID／142 g 模型不變。
這證明此趟在啟用紀錄後仍符合原任務界限，沒有分離量測紀錄本身的額外耗時。

完整馬達 prefix 現已可用；由原 `ApproachTracker.activation_at` 消費實際指令可得到
明示的模型推算。決策落在一次施加過程中時，保留整個 4 ms 物理區間；若用了決策後才
完成的該段紀錄，只屬離線重建；其他決策也未記錄 observer publication／delivery，均不能
聲稱當時機載已取得馬達歷史。

新增 `rm27_exchange.handover_consumers.project_px4_decision_values(snapshot, registry, decision=...)`
將原已准入的 ESTIMATED Snapshot 投影為明示的 **PREDICTED 被動視圖**：代表時刻用原 host
決策時鐘，保留原取得時間／proof，不延長單樣本 clock registration 或原 90 ms 界限。
原送達時間仍未知；`delivery_s` 只表示該狀態在決策前已被選中的可用上界。
[整合診斷](../artifacts/autonomy-reference-04/capture_diagnosis.json) 實跑 **167/167** 視圖，
其中 150 份與任務保存的預測比較，最大數值差 3.55e-15；這不是物理預測精度。
相關軟體 **45 tests＋151 subtests PASS**。資料仍無 covariance、控制權或量得的馬達狀態。

`rm27_exchange.px4_planning_inputs.prepare_px4_planning_inputs(...)` 已把同一錄製的
決策視圖、原始 parent reference、nominal reference rate 與完整已施加 motor prefix 接成
既有 Non-RL context。時間明示為 `saved_start + host - host_start`；原 native 時間／proof 不改。
只接受決策落在兩次施加之間的確定物理端點，4 ms 重疊區間拒絕。HIL 四路和 MuJoCo
actuator ID 分開，支援場景前置的 carriage servo。5 ms 名義模型、20 ms PX4 控制與兩套
回授增益的差異保留，沒有把模型計算當作實際 PX4 內迴路。

`rm27_exchange.px4_planning_scene.attach_native_scene(...)` 則綁定**同一錄製**的原場地、
目標板及 world registration。shared Sim `SceneClearance` 可直接接受 compiled model、
明示 aircraft body、私有場地姿態與查詢座標轉換，不需改名機體或重設真實模擬狀態。
原目標清單含兩側試驗台；接點重現來源裁切，保存正 X 的 17 個表面及 8 個背板，
只排除已證明位於原走廊外的 16 個負 X 表面。目標板與燈分開，未知 map covariance 保持 null。

[本機整合收據](.agents/runs/autonomy_01/px4_planning_context.json) 實跑 Run04 第 1131 行，
接入 8,932 次完成施加的歷史；overlap 與缺目標拒絕均通過。另對原 native 場景獨立編譯，
核對 3,522 個機體 collider、15 個接觸片及 25 個目標／背板幾何。兩份錄製未混用；
**真正 terminal query 尚未執行**，下一份必須在含目標的同場景取得 PX4 參考飛行資料。
原命令權限、馬達 observer delivery 及 PX4／direct-motor 控制資格另限制線上執行。

本機 `handover_runtime/site-packages` 已另建含 callback 的隔離 PX4 wheel；原
`reference_runtime/site-packages` 保留作舊證據來源，不能用它執行新版 fixture。
其他 checkout 依 [PX4 套件步驟](../components/rm27_drone_px4/README.md#reusable-local-px4-sitl-transport)
重新建置目前 source，安裝至新的隔離 target，再令 `PYTHONPATH` 指向該處。

### 小幅角速度響應診斷

`python/rate_response_mission.py` 共用首飛生命週期和上述交接判斷，在 1 m 懸停後執行固定
2.6 s 的小幅 roll 指令：零 0.25 s、+0.1 rad/s 0.4 s、−0.1 rad/s 0.8 s、+0.1 rad/s 0.4 s、
零 0.75 s，之後回原懸停點、保持、正常降落。交接前後要求傾角 ≤0.5°、速度 ≤0.03 m/s；
沿用原 20°／0.6 m 中止界。姿態層釋放是固定 PX4 的心跳狀態證據，不是指令 ACK，另由 ULog 核對。

這個入口不讀 Non-RL 參考，沒有位置／姿態外迴路回授；它用固定重力補償推力分離角速度響應。
明示 `rate_response` 設定綁定 preset、142 g registry／metadata、最大推力和 PX4 adapter SHA；
和 visual／reference 配置互斥，仍只允許本機 loopback 執行。封包 `time_boot_ms=0` 表示未指定，
離線評價用同一 ULog 的率設定發布時間和角速度取得時間，不能把波形相位差稱作傳輸延遲。
平台首 0.2 s 後 RMSE ≤0.05 rad/s、各平台方向正確、half-change response <0.4 s、
末零段第 0.25–0.75 s 的 RMS ≤0.05 rad/s 是這個診斷的門檻，與保存參考的 1 cm 保持分開。

本機已準備的停用配置位於 `onboard/.agents/runs/autonomy_01/rate-response-config.json`，不隨 clone 交付。
備妥上節相同的固定 PX4 build／隔離套件及 ASM2 資產後，從總倉以全新 output 執行：

```bash
PYTHONPATH="$PWD/onboard/.agents/runs/autonomy_01/handover_runtime/site-packages" \
  PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python \
  -m rm27_sim.autopilot.first_flight \
  --aircraft components/rm_mjcf/rm27_asm2_mjcf/aircraft.json \
  --firmware components/rm27_drone_px4/artifacts/deps/PX4-Autopilot \
  --mission onboard/python/rate_response_mission.py \
  --config onboard/.agents/runs/autonomy_01/rate-response-config.json \
  --profile flow_no_mag --instance 88 --max-wall-s 150 --output artifacts/autonomy-rate-response-new
```

fixture 的 PASS 只涵蓋生命週期、端點與融合；實際率響應須讀獨立 ULog 診斷。
這不構成 4 cm 參考、接觸恢復、真感測器或硬體資格。

本機 `autonomy-rate-response-01` 已完整執行 52.123 s，生命周期、獨立率響應、融合及落地停槳
均 PASS；三段平台 RMSE 0.01468／0.01874／0.02036 rad/s，半幅響應 112–136 ms，物理峰傾角 2.33°。
見[原始結果](../artifacts/autonomy-rate-response-01/summary.json)、
[獨立 ULog 評價](../artifacts/autonomy-rate-response-01/rate_response_diagnosis.json)及
[響應圖](../artifacts/autonomy-rate-response-01/rate_response.png)。局部評價入口為
`python onboard/.agents/runs/autonomy_01/rate_response_diagnosis.py artifacts/autonomy-rate-response-01`；
使用上方同一 Python 環境。原始證據不重寫，輸出為獨立 JSON／PNG；ULog 0 dropout。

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
