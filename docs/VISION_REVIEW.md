# 視覺組程式交付：Tracking、OpenVINS、Onboard

[Tracking 0.4 與 ASM2 工作站重建](../deploy/vision_lab/README.md) · [T28 和 T29 的共用感測與離線驗收](../rm27/experiments/vision_lab/README.md)

這份入口供視覺組閱讀與在 Linux PC 上離線檢查目前 RK3576 原碼。
下方三倉清單用於輕量原碼審閱。完整工作站另取 Sim 和 MJCF，版本由[父倉釘選](REPOSITORY_MAP.md)決定。`codex/vision-team-review`保留先前審閱快照。Git checkout以commit及子模組釘選識別版本；
另產生的source-only包以 `SOURCE_MANIFEST.json` 逐檔核對。這是原碼審閱版本，真實相機／IMU、板端 live VIO、
PX4 融合與飛行各有自己的驗收；本入口不啟動它們。

## GitHub 結構與協作

```text
rm27_drones/                         # 父倉：Onboard與整合
├── onboard/                        # C++ core／Python monitor與runtime
├── components/
│   ├── rm27_tracking_rk3576/        # 獨立Tracking倉庫（submodule）
│   └── rm27_vio/                   # 獨立VIO倉庫（submodule）
├── configs/rk3576/                  # 配置
├── deploy/rk3576/                   # 建置／打包／安裝工具
├── tests/onboard/                  # 系統測試
└── docs/VISION_REVIEW.md            # 本入口
```

先clone父倉，再只初始化視覺所需的兩個submodule：

```bash
git clone https://github.com/shiuhou/rm27_drones.git
cd rm27_drones
git submodule update --init -- components/rm27_tracking_rk3576 components/rm27_vio
```

子模組預設停在父倉釘選的detached commit，適合重現。開始修改前，在實際擁有檔案的倉庫建feature branch，例如：

```bash
# 改綠燈或取像：
git -C components/rm27_tracking_rk3576 switch -c work/green-review
# 改VIO：
git -C components/rm27_vio switch -c work/vio-review
# 改Onboard或整合：
git switch -c work/onboard-review
```

同學獲Write權限後，可在對應倉庫commit／push自己的分支，再向該倉的
`main`提PR。子倉提交確定後，父倉再另行更新gitlink；
父倉commit不會自動提交子倉內容。不具Write權限時，可先fork對應倉庫再提PR。
只改Tracking／VIO算法時，亦可直接clone該獨立倉庫的main，不必取得全部整合倉。
三個倉庫的日常協作入口是`main`；先前review分支保留，不會隨main自動更新。

## 從哪裡開始讀

| 責任區 | 開始位置 | 接著看 |
|---|---|---|
| 綠燈偵測／追蹤 | [Tracking README](../components/rm27_tracking_rk3576/README.md) | `detector/main/src/green_detector_core.cpp`、`green_detector.cpp`、`target_fusion.cpp`，以及 `detector/tools/video_replay/rgb_stream.cpp` |
| 取像與錄製 | [Tracking Python](../components/rm27_tracking_rk3576/src/rm27_tracking/) | `camera.py` → `pipeline.py` → `runtime.py`、`recording.py`；配置在該元件 `configs/` |
| Camera＋IMU 離線 VIO | [OpenVINS 入口](../components/rm27_vio/tools/openvins/README.md) | `recording.py` → `recording_replay.py` → `headless/main.cpp`／`audit.cpp`；`headless/upstream.lock.json` 與 patch 記錄 native 依賴 |
| 系統監看與資料接入 | [Onboard README](../onboard/README.md) | `src/main.cpp` → `python/monitor.py`、`vision.py`、`telemetry.py` → `runtime_adapters.py`、`runtime_coordinator.py` |
| 型別、時間、狀態與有效性 | [Onboard DESIGN](../onboard/.agents/docs/DESIGN.md) | `onboard/python/runtime_contracts.py`、`runtime_state.py`、`runtime_interfaces.py`；`contracts/v0.1.0/` 與 `rm27_exchange/` 是共用契約／離線接線 |
| 建置與部署程式 | [部署 README](../deploy/rk3576/README.md) | `onboard/CMakeLists.txt`、`deploy/rk3576/install.cmake`、`release.py`、`verify_pc.py`；本次只使用 PC 建置與 staging |

兩個元件目錄均有 `.agents/docs/{SPEC,DESIGN,ROADMAP}.md`，分別維護需求、接口與實際資格。
`rm27/perception/` 在套件中保留相關整合／相容程式與歷史文件，當前算法責任仍按上表。
`onboard/python/first_flight.py` 是另有明確執行入口的任務程式；閱讀它不代表應執行飛控操作。

## 目前實際資料流

```mermaid
flowchart LR
    C[相機影像] --> A[Tracking CameraSource／pipeline]
    A --> D[Linux RGB 綠燈 detector／tracker]
    D --> V[Onboard vision worker]
    V --> R[runtime_adapters／Coordinator]
    P[PX4 telemetry] --> T[Onboard telemetry]
    T --> R
    S[sealed Camera＋IMU recording] --> O[VIO recording adapter]
    O --> H[ROS-free OpenVINS headless]
    H --> Q[離線診斷報告／native poses]
    Q -. 原生pose適配仍INVALID .-> R
    R --> M[狀態／Observation／被動監看]
```

綠燈直接像素量測、預測與缺失分別保留，不能將預測當成本幀偵測。
採樣／曝光時間、host receipt、clock epoch 與序號也分開保存。
`vio_from_native_pose()` 目前保留 native OpenVINS 位置與時間，但共同 body frame／JPL 姿態映射
尚未資格化，因此仍輸出 `INVALID`；不能只改 validity 就給 PX4 使用。
此圖中 VIO 是錄製輸入的離線路徑，不表示已接通相機＋IMU live loop。

## 套件內容與版本身份

以下為選用的source-only壓縮包；GitHub協作可直接使用上面的Git checkout。產生入口（先初始化兩個子模組；輸出必須是新目錄）：

```bash
python3 deploy/prepare_vision_review.py --out artifacts/vision-delivery-new
```

輸出為 `source/`、`rm27-vision-review.tar.gz` 與 `SHA256SUMS`。
交付包的來源清單同時收錄 Git 已追蹤與本機未提交的選定原碼，
並記錄總倉、Tracking、VIO 的原分支／HEAD／dirty 身份及父倉 gitlink。
套件不攜帶 `.git`、活動 plans/runs、SDK／模型、外部 upstream checkout、build/binary、
虛擬環境、原始影片／Camera＋IMU／飛行 log／CAD／板卡手冊或個人資料 symlink。
來源型別與體積採明確限制，遇到未知 payload 會拒絕匯出，不能悄悄漏掉它。

收到後，先核對傳輸與原碼完整性，再開始安裝或修改：

```bash
sha256sum -c SHA256SUMS
tar -xzf rm27-vision-review.tar.gz
cd rm27-vision-review
python3 deploy/prepare_vision_review.py --verify .
```

驗證會拒絕檔案缺失、多出檔案、symlink、內容／大小／mode 不符。
之後自行修改或在原碼目錄新增環境／cache，會使這份完整性檢查不再通過。
建置與環境請放在原碼目錄外。套件內 `SOURCE_MANIFEST.json` 是此快照的內容清單，
不是新的 Git commit、上游簽名或飛行 release。

## PC 離線檢查

主機基線為 Linux／Python 3.12，原生部分需要 Git、CMake ≥3.19、Ninja、C++17、
JsonCpp 與 OpenCV 4 開發套件。Python OpenCV 和原生 OpenCV 是不同依賴。
完整系統依賴與各元件最低版本以其 README 為準；不因本機測試通過就推定另一台電腦已具備它們。

在解包根目錄，可使用原碼目錄外的獨立環境：

```bash
python3.12 -m venv ../vision-review-venv
. ../vision-review-venv/bin/activate
python -m pip install -r onboard/requirements-pc.txt
python -m pip install -r components/rm27_vio/requirements.txt
export PYTHONDONTWRITEBYTECODE=1
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
```

Tracking Python host tests：

```bash
PYTHONPATH=components/rm27_tracking_rk3576/src \
  python -m unittest discover -s components/rm27_tracking_rk3576/tests -v
```

Linux detector 與 RGB stream 原生建置：

```bash
cmake -S components/rm27_tracking_rk3576/detector/tools/video_replay \
  -B ../vision-detector-build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build ../vision-detector-build
cmake -S components/rm27_tracking_rk3576/detector/tests -B ../vision-detector-tests -G Ninja
cmake --build ../vision-detector-tests
ctest --test-dir ../vision-detector-tests --output-on-failure
```

VIO 的資料接入與離線工具測試（不需 dataset／ROS／native binary）：

```bash
cd components/rm27_vio
python -m pytest tests/test_openvins_recording.py tests/test_openvins_recording_replay.py \
  tests/test_sensor_inputs.py tests/test_openvins_runtime.py \
  tests/test_openvins_projection.py tests/test_openvins_faults.py -q -p no:cacheprovider
cd ../..
```

缺少 `rosbag2_py` 的測試會明示 SKIP，不能算 ROS transport 已驗收。

Git checkout可直接建置P0：

```bash
cmake -S onboard -B ../vision-onboard-build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build ../vision-onboard-build
ctest --test-dir ../vision-onboard-build --output-on-failure
```

若使用無Git的source-only壓縮包，才需要明確傳入來源清單；仍保留development身份：

```bash
cmake -S onboard -B ../vision-onboard-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DRM27_SOURCE_MANIFEST="$PWD/SOURCE_MANIFEST.json"
cmake --build ../vision-onboard-build
ctest --test-dir ../vision-onboard-build --output-on-failure
cmake --install ../vision-onboard-build --prefix "$PWD/../vision-onboard-staging" --component Runtime
../vision-onboard-staging/bin/rm27-onboard --version
../vision-onboard-staging/bin/rm27-onboard doctor \
  --config ../vision-onboard-staging/configs/onboard.json
```

這是 P0 core／本機安裝檢查，不是啟用相機或飛控。需要從全新 Python 環境重驗具名 portable
協議與安裝時，Git checkout使用 `python onboard/verify_pc.py --out ../vision-pc-check`；
source-only包才加 `--source-manifest SOURCE_MANIFEST.json`。
Monitor 需要額外產生 MAVLink dialect 與提供 detector binary，按 Onboard README 的 PC-only 說明操作；
不能拿 P0 build 成功代替 Monitor 或 ARM64 驗收。

## 原生 OpenVINS 與資料如何取得

目前使用 ROS-free OpenVINS commit `69488123ed9362dd44b6f28e7f4680abbff1442b`。
本次交付包含 `tools/openvins/headless/` 的 wrapper 原碼、原上游 license、
upstream lock 與精確 patch，來源曾存於歷史命名的工作目錄；它們的來源路徑仍保留可追溯性。
原始 OpenVINS checkout、編譯依賴、既有可執行檔與容器映像需要另外取得／建置。
**只 clone 未修改的上游不等於重建同一個帶診斷的 runner**。
先讀 [headless README](../components/rm27_vio/tools/openvins/headless/README.md)，
再按 lock 核對 source archive、patch 與 prepared hashes。這裡的來源整理不代表本輪新跑過估測器。

實拍資料需要同一剛性 camera／IMU 的逐張影像、逐筆 raw gyro／specific force、可信時間、
clock mapping、匹配模式的內參／外參／IMU噪聲與來源hash；
普通 MP4 加飛控姿態 log 不能直接替代。
[資料契約](../components/rm27_vio/rm27/perception/vision/docs/RM27_VIO_DATA_CONTRACT.md)、
[錄製入口](../components/rm27_vio/tools/openvins/README.md)與
[OS04A10 準備](notes/openvins_camera_selection.md)描述實際缺項。
共享真實影片只交付 [catalog／manifest](../data/vision/README.md)，原檔需另取；
它們沒有配對 IMU，不構成合格 VIO dataset。

## 團隊審閱與元件責任

| owning repository | main的內容 |
|---|---|
| `shiuhou/rm27_tracking_rk3576` | detector／tracker、Python 採集與回放、配置、測試、來源說明 |
| `shiuhou/rm27_vio` | OpenVINS 錄製／診斷入口、native wrapper／lock／patch、資料契約與測試 |
| `shiuhou/rm27_drones` | Onboard、配置、部署程式、系統接口、交付入口與元件 gitlink |

同學可用Git checkout或source-only包讀原碼、重跑具名離線檢查；回饋時帶commit或manifest hash。
按上方說明在各自owning repo提交feature branch，子倉提交確定後再更新父倉釘選。
把整包複製成父倉普通檔案會失去原本的元件邊界，不作為發布方法。
本次依使用者指示將原碼整合到三個倉庫的`main`，保留原main與review歷史，沒有force push。協作者邀請／接受狀態與程式版本分開記錄。
第三方檔案保留既有來源與 license；尚未確立的 redistribution terms 不由本文件補授權。

RK3576 是唯一現行平台。M3C／MaixCAM2／MaixCDK／AXMODEL 為歷史來源，
SchurVINS 研究保持使用者暫停，未因收錄歷史程式而恢復執行。
真實同步／校準、板端 live 性能／熱穩態、共同 body frame、PX4 融合與飛行仍按原門檻分別驗收。
