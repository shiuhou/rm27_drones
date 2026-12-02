# Real-flight log intake

Place original real-aircraft evidence under `data/flight_logs/data/`. That directory
is ignored by Git so large logs and location data are not committed by accident.
Keep this README tracked; generated analysis should go under `artifacts/`.
Keep a raw PX4 parameter export with the matching log, or in its own dated batch
when no matching log is known. Preserve original filenames. For a system
identification batch, keep the unmodified tool export and any input settings with
the relevant raw evidence, and reference each input batch if multiple logs were
used. Record filenames, SHA-256, fitting and held-out time ranges, tool version
if available, and any manual overrides in the batch notes. Keep reusable fitting
scripts with the analysis that owns them, or archive a one-off script with its
batch for replay. An adopted simulation profile belongs with the specific
[aircraft model](../aircraft_models/quad-132p6g/README.md).

Historical M600 SITL/Gazebo logs are grouped under
`data/flight_logs/data/m600_sitl/`. They are simulator evidence, not real-flight
logs, and must not be used as hardware measurements.

Recommended layout for one flight:

```text
data/flight_logs/data/YYYY-MM-DD_short-description/
├── original.ulg
├── parameters.param
├── notes.md
└── video.mp4                 # optional
```

Do not convert, rename internally or edit the original PX4 `.ulg`. A useful
`notes.md` records aircraft mass, battery, propeller, exact MTF variant,
PX4 version/build hash and board target, flight modes, indoor/outdoor conditions, floor and lighting,
maneuver order, abnormalities and video synchronization cue.

Historical ArduPilot `.BIN` files remain read-only evidence. The DataFlash
inventory workflow remains separate from the PX4 ULog workflow below.

Before analysis, record SHA-256:

```bash
cd /home/shiuhou/Projects/rm27_drones
sha256sum data/flight_logs/data/YYYY-MM-DD_short-description/original.ulg
```

The first analysis is read-only. It may propose simulation calibration values;
it must not write parameters to the real flight controller. See
[`docs/REAL_HARDWARE.md`](../../docs/REAL_HARDWARE.md) for the expected hardware
and fields still awaiting evidence.

The read-only inventory command and simulation profile workflow are documented
in [CALIBRATION_WORKFLOW.md](../../docs/CALIBRATION_WORKFLOW.md).

## sysid.tools 完整流程：主要辨識入口

### 目前 142 g：1115_2.ulg

使用者確認 142 g 含線材與螺絲，沿用 ASM2 重心及 CAD；新清單為
`asm2-142g-1115_2-sysid-tools.json` 和 `asm2-142g-1115_2-identification.json`。
已完成原網站辨識與凍結結果的探索性留段驗證；[完整報告](../../artifacts/asm2-142g/2026-11-18_1115_2/report.md)
與[原始批次說明](data/2026-11-18_asm2-142g_1115_2/notes.md)記錄來源及限制。
本批三軸慣量為正，總推力 459 個原生留段樣本 RMSE 0.04358 N、R² 0.8493；姿態重現仍 FAIL。
加速度僅約 20 Hz，原 25 ms 資料 gate 為 BLOCKED，沒有降低門檻；不是已校準的實機模型。

從總倉根目錄重跑原網站到新的輸出目錄：

```bash
PLAYWRIGHT_MODULE=/tmp/rm27-sysid-browser/node_modules/playwright/index.mjs \
CHROMIUM_PATH=/home/shiuhou/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome \
node components/rm27_sim/rm27_sim/experiments/sysid_tools_browser.mjs \
  data/flight_logs/asm2-142g-1115_2-sysid-tools.json --out artifacts/asm2-142g/NEW_SYSID_RUN
```

可用前次保存的 `webapp/` 作 `SYSID_SOURCE_DIR`，仍執行原 JavaScript／WASM 計算。
使用凍結的原網站結果進入新驗證入口，**不再用 Python 重新擬合**：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27_sim.experiments.sysid_log_validation \
  data/flight_logs/asm2-142g-1115_2-identification.json \
  --sysid-run artifacts/asm2-142g/2026-11-18_1115_2/sysid-tools \
  --out artifacts/asm2-142g/NEW_VALIDATION
```

它在記憶體載入既有 142 g 共用 CAD、保持原重心，分別比較原 CAD 全慣量和網站對角慣量，
兩組都使用凍結的網站推力、時常及反扭矩係數；不改共用模型或舊 v0.1.0。
加速度只在原生時間戳評總推力，插值僅供探索性圖表；馬達／角速度／姿態仍守原 25 ms 缺訊檢查。
另檢查既有完整資料 gate，缺資料時明列 BLOCKED。輸出五段 CSV、原生推力 CSV、圖、兩個 XML、
4 s 無控制器脈衝示範與 summary；`passed` 僅表示流程執行／來源完整性，不代表模型準確性。
此入口只做無視窗記錄輸入重播；live-view、PX4 閉迴路 SITL 與真機均未執行。

### 歷史 132.6 g 流程

**目前重量更正：採 142 g，含線材與螺絲，沿用 ASM2 重心與 CAD 質量分布。**
詳見[目前配置與歷史分析的區別](../aircraft_models/quad-132p6g/README.md)。下列兩份
`quad-132p6g-*.json`、v0.1.0、命令與已有結果均保留為 **132.6 g 歷史重現**；
不能直接當作 142 g 的辨識或仿真驗證。142 g 的本次結果與資料 gate 限制見上節。

`quad-132p6g-sysid-tools.json` 定義原網站輸入（FLU CAD 力臂、132.6 g、反扭矩方向）、
推力曲線階數、時間常數掃描、`2Izz/(Ixx+Iyy)` 的假設比例和三組選段用途。
它引用 `quad-132p6g-identification.json` 的原始日誌、SHA-256、擬合時間與保護清單，
不依賴歷史 artifacts 裡的算法。

共用 Sim 的 `sysid_tools_browser.mjs` 在 Chromium 執行 **原頁面＋原 JavaScript／WASM**：
模型設定 → 本機選檔 → 解碼 ULog → 推力選段 → 掃描時間常數及推力曲線 →
橫滾／俯仰慣量 → 按比例外推 Izz → 偏航係數。只在 HTML 入口添加物件引用與監聽器以自動操作、
擷取結果；不改網站數值算法。日誌不往伺服器送出，非 GET 網路請求會被阻擋。

本機已驗證的環境為 Node 18、Playwright 1.58.2 和既有 Chromium；Playwright 安裝在
隔離的 `/tmp/rm27-sysid-browser`，沒有加入 Python 環境。需要時先安裝：

```bash
npm install --prefix /tmp/rm27-sysid-browser --no-audit --no-fund playwright@1.58.2
PLAYWRIGHT_MODULE=/tmp/rm27-sysid-browser/node_modules/playwright/index.mjs \
CHROMIUM_PATH=/home/shiuhou/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome \
node components/rm27_sim/rm27_sim/experiments/sysid_tools_browser.mjs \
  data/flight_logs/quad-132p6g-sysid-tools.json --out artifacts/quad-132p6g/NEW_SYSID_RUN
```

其他機器需配置自己的 Chromium 路徑，或讓 Playwright 使用已安裝的瀏覽器。
網站下載不穩定時，可加上 `SYSID_SOURCE_DIR=ABSOLUTE_PATH_TO_PREVIOUS_RUN/webapp`，
從已保存的原網站資產快取啟動；仍核對 WASM 並重跑原網站全部計算，不是讀回舊辨識結果。
本次驗證的快取入口為 `artifacts/quad-132p6g/2026-11-18_sysid-tools-complete-verified/webapp/`。
輸出必須為新目錄；保留網站來源及雜湊、模型和選段設定、四張步驟截圖、原結果 JSON、
報告與完成判定。網頁本身沒有完整的結果下載入口，JSON 是從原頁面事件擷取，不能冒稱下載的官方檔。
Izz 是比例假設的外推；若 Ixx 為負，後續 K_tau 即使算出數字也不採用，不用占位值掩蓋失敗。
新日誌需更新批次 SHA、檔案和擬合／留段，再指定各角色對應的檔案；不盲套舊秒數。
目前 runner 使用本 manifest 的預選區段，選段品質仍需人工審核。

### 把這次 sysid.tools 結果接到仿真

在總倉根目錄執行：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27_sim.experiments.sysid_motor_demo \
  --profile data/aircraft_models/quad-132p6g/models/v0.1.0/plant.py \
  --sysid-result artifacts/quad-132p6g/2026-11-18_sysid-tools-complete-verified/raw-result.json \
  --view
```

這是 **4 秒開迴路物理示範**：從 35 cm 空中懸停開始，1.0–1.4 s 總配平推力增加 8%，
1.4–1.8 s 減少 8% 以減速，再回到配平推力。四顆馬達仍經過指令→一階延遲→推力曲線→
MuJoCo。沒有起飛／姿態／位置控制器，可能有少量漂移；不是日誌重播或真機精度驗收。
加 `--mode hover` 可只保持配平；移除 `--view` 可無視窗執行。

本批採用原網站的推力 `T(u)=0.5281299189u+0.3744113023u²` N／顆與 `τ=26.6667 ms`。
歷史示範的輸入質量是 0.1326 kg；目前配置已更正為 0.142 kg。該示範慣量沿用 v0.1.0 占位值、重心沿用該版原點假設、偏航沿用
`Kτ/Izz≈27` 的暫用換算、力臂沿用該版日誌座標。原網站負 Ixx 及其後續慣量／偏航結果
不載入。這些替換只發生在記憶體，不改 v0.1.0 或 142 g 預設，也不將候選升版。

每次自動建立 `artifacts/quad-132p6g/sysid-demo_<UTC時間>/`，保存實際採用值／假設、
來源 SHA-256、來源不變檢查、100 Hz 軌跡 CSV 與原結果副本。可用 `--output 新目錄` 指定位置。
`summary.json` 的 `passed` 代表執行及檔案完整性；`model_accuracy_status` 仍為 `NOT_QUALIFIED`。
後續要測懸停／航線控制，需把相同的馬達介面接入控制器；直接打開 MJCF 看外形不會執行這個延遲模型。

## PX4 ULog：輔助分析與留段重播（不是 sysid.tools）

實作由共用 Sim 的 `rm27_sim.experiments.ulog_identification` 維護，不依賴
歷史 `artifacts/` 裡的腳本。只讀原始資料，不寫飛控、不自動採用模型候選。
需要 Python 3.12、MuJoCo 資產與 `pyulog`、SciPy、Matplotlib；Sim 的可選依賴為
`pip install -e 'components/rm27_sim[ulog]'`。本機使用既有 MuJoCo venv。

先在總倉根目錄，以這批三份日誌跑完整流程：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27_sim.experiments.ulog_identification run \
  data/flight_logs/quad-132p6g-identification.json \
  --out artifacts/quad-132p6g/NEW_RUN_DIRECTORY
```

輸出目錄必須尚未存在，避免覆蓋證據。清單路徑以清單所在目錄為基準；保存的
`manifest.json` 會解析成絕對路徑，可在同一台機器另選輸出目錄重跑。

新 `.ulg` 的接入步驟：

1. 將原檔放入新的日期批次，不改原檔；記錄實裝重量、電池、槳和飛行動作。
2. 執行 `python -m rm27_sim.experiments.ulog_identification inspect PATH_TO_NEW.ulg`，
   查看 SHA-256、PX4 版本、topic、可用飛行區間和參數。總日誌最大缺訊不代表選段內也缺訊。
3. 複製本目錄的 `quad-132p6g-identification.json` 作為新批次清單，更新檔案路徑、
   SHA-256、實際質量和每份日誌的 `fit`／`validation` 秒數。秒數從第一筆
   `actuator_motors.timestamp` 算起。`fit_thrust: true` 只給適合估總推力的軸向飛行段。
   同一 `.ulg` 的選段不得重疊或共用端點，至少保留 0.3 s 空中前置資料，不能沿用舊秒數。
4. 原飛行配置、ESC 對應和馬達位置都需確認；不一致時先明示修訂配置，不繞過拒絕檢查。
   目前入口針對這套四軸／`QuadPlant` 配置，**不是任意飛機的自動辨識器**。
5. 用新清單執行 `run`。先只讀擬合段辨識共同推力曲線／有效時常、逐顆指令＋電壓→RPM，
   再凍結 `fitted.json`；之後才做留段評分。不從留段挑參數。

每次產生 `inventory.json`、`fitted.json`、`summary.json`、`report.md`，及每段的
CSV、響應曲線和 `_motors.png`。CSV 包含指令、電壓、實測／預測 RPM、各候選推力及力矩。
原版、只換 CAD 力臂、擬合曲線、實測 RPM 和 CAD 慣量假設分列，不能混稱為只餵指令的重播。
ESC 仍未直接量到各顆推力；重心／分馬達推力不可單憑這批日誌唯一分離。

`summary.json` 的 `passed: true` 只代表離線流程完成、資料檢查及來源雜湊通過，
不是模型準確或真機資格；`model_accuracy_status: NOT_QUALIFIED` 和
`candidate_promoted: false` 另列。這個本地擬合器不取代原版 sysid.tools 匯出，
有效時常可能因擬合器與取樣方法不同而不同；不覆寫原有 26.7 ms。
