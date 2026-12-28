# RK3576 任務設計與操作索引

修改任務先查下表。相同控制流程用設定檔區分；有不同控制輸入、狀態或驗收指標，再建立任務實作。表中的距離是相對起點，時間單位為秒。設計值、PX4 估計值與外部實測在報告中各列一欄。

## 任務目錄

| 任務與入口 | 輸入、座標與行為 | 驗收要看什麼 |
|---|---|---|
| [原地懸停設定](../configs/rk3576/ground_flow_hover.json) · [simple_hover.py](python/simple_hover.py) | 光流＋ToF；鎖定起點本地 NED 的 XY，相對升高 0.60 m，容差帶內計時 10 s，再 LAND | 實際高度帶、連續停留時間、降落及上鎖 |
| [直線前進設定](../configs/rk3576/forward_hover.json) · 共用上述程式 | 同一爬升流程；起點停 3 s，沿起飛前 yaw 推進 XY 目標 1.2 m，參考速度 0.40 m/s，到點停 3 s 後 LAND | 前進與側向位移、實際速度、終點水平誤差（程式容差 0.15 m）、兩段定高及落地 |
| [roundtrip](../configs/rk3576/roundtrip.json) | 升高 0.60 m，前進 1.20 m 後返回，去回 0.40 m/s | 起點、遠端及返航後各連續保持 3 s，確認自動降落和上鎖 |
| [自訂動作](../configs/rk3576/custom.json) · [編排方法](#修改任務與通用動作) | 位置起飛、懸停、前進、返回、降落，按陣列順序執行 | 核對每段目標、連續停留、返航誤差與降落確認 |
| [waypoints](../configs/rk3576/waypoints.json) | 自訂路線範例，朝北 0.8 m，改高至 0.9 m，轉 90°，沿新航向前進 0.5 m，經東側點轉回再返航 | 各段 NED、轉角誤差、三段連續保持和返回時的高度 |
| [green_standoff](../configs/rk3576/green_standoff.json) | 依帶時戳的絕對方位角確認指定目標，按地圖法線在燈前停留並返航 | 觀測身份、新鮮度、方向、失鎖應變及停距。模擬地圖只驗證決策和控制 |
| [兩段式懸停](../configs/rk3576/simple_hover.json) / [推力斜坡](../configs/rk3576/ramp_hover.json) | 歷史對照設定；先送姿態與推力，符合交接條件才送位置目標 | 分開量測推力開始、首次離地、融合與交接時間 |
| [first_flight](python/first_flight.py) | 另一套首飛／初始航向平移流程，具 plan、demo、check、run | 依自己的 [設定](../configs/rk3576/first_flight.json)、准入及軌跡判準解讀 |
| [visual_mission](python/visual_mission.py) | 校準後的方位角、本地 NED 地圖及首飛生命週期 | 方位角時效、座標一致性及路線結果；獨立記錄驗證環境 |
| [reference_mission](python/reference_mission.py) / [rate_response_mission](python/rate_response_mission.py) | loopback SITL；分別研究參考軌跡追蹤和滾轉角速度響應 | 參考與實際響應、時間對齊、SITL 版本 |

新增設定或任務時，在同一列或連結的專項規格寫明：控制來源、座標與單位、階段及進出條件、計時重置條件、接管與失效動作、成功證據和最近驗證層級。規格歸 [SPEC](.agents/docs/SPEC.md)，模組所有權歸 [DESIGN](.agents/docs/DESIGN.md)。

## 在電腦上改配方、測試和比較

從總倉根目錄執行 [onboard/mission](mission)。這個入口沒有實飛命令。可直接用下列命令檢查修改，保留正式 JSON 原值。路線名稱也可以換成自行保存的 JSON 路徑。

```bash
P=/home/shiuhou/venvs/mujoco/bin/python
"$P" onboard/mission list
"$P" onboard/mission check custom --set actions.2.speed=0.35
mkdir -p artifacts/flights/offline
work=$(mktemp -d "$PWD/artifacts/flights/offline/review.XXXXXXXX")
"$P" onboard/mission simulate custom --output "$work/base"
"$P" onboard/mission simulate custom --set actions.2.speed=0.35 --output "$work/slower"
"$P" onboard/mission compare "$work/base" "$work/slower"
"$P" onboard/mission monitor "$work/base"
"$P" onboard/mission replay "$work/base" --output "$work/replay"
"$P" onboard/mission batch --output "$work/routes"
"$P" onboard/mission batch --faults --output "$work/faults"
"$P" onboard/mission report "$work/faults/brief-flow"
```

- `check` 只驗證配置和展開執行順序。陣列下標從 0 開始。多次 `--set` 可同時調整動作數值、具名路線的距離、速度、高度、停留或任務時限。沒有永久寫回。
- `simulate` 用理想跟隨和記憶體 MAVLink，適合先查邏輯和輸出。`--observe green_1` 給條件等待一個合成觀測。`batch` 覆蓋上表六個配置。`batch --faults` 檢查預期反應，另存 `mission_passed`。九種 `simulate --fault` 值為 `brief-flow`、`flow-loss`、`frame-reset`、`takeover`、`heartbeat-loss`、`low-battery`、`tilt`、`landing-denied` 和 `visual-loss`。最後一項用 green_standoff。短暫中斷應能完成，其餘八種保留任務失敗。
- 每次先印出新目錄。另一個終端用 `onboard/mission monitor <目錄> --follow` 只讀追加中的 trace，顯示階段變化、光流、等待原因、電壓和相對高度。可在 SIH 初始化期間啟動，最多等待 30 s 開檔。結束後去掉 `--follow` 即可重看。
- `report` 和 `compare` 讀單趟目錄，列出階段耗時、初段回降、前饋最大變化與撤除次數、位置估計偏差。`peak_xy_phase` 標明全程最大水平追蹤誤差在哪個動作出現，`peak_hold_xy_error_m` 單列停留階段的最大誤差。外層有獨立真值驗收時另列實際停留、轉角誤差及離地和落地耗時。缺資料的測項留空或顯示問號。兩個結果的參數差異精確到動作序號。
- 比較模擬結果請傳入包含 `mission/` 的整趟目錄。外層清單校驗通過並收錄唯一 ULog 時，`px4_armed_modes` 和 `px4_failsafe` 會列出解鎖期間的 PX4 模式變化與失效保護，補上兩次心跳之間的切換。ULog 缺資料或掉包時失效保護狀態顯示未知，原任務結論保留。
- `replay` 核對位置決策和收據。新地面位置記錄附 `reference_format=position-v1`，逐筆重建送交傳輸層的目標、航向、垂直速度前饋與時間，檢查發出 LAND 的那一刻停止位置輸出。舊資料若只有決策則 `compared_setpoints=0`。判定 PX4 實際執行仍需 ULog。終端會分列原任務和決策回放結果。例如降落請求遭拒時，即使決策完全重現，原任務仍然失敗。回放摘要保留 `original_run_passed` 及 `original_reason`，提供外層目錄可保留獨立真值的結論。
- 重播會列出比對一致的決策和位置輸出筆數。若等待觀測逾時，重播可以逐筆相符，決策終態仍為 FAIL 且退出碼為 1。遇到比對不符則直接報錯，不印出一致結果。

## 指令與真機狀態

現有懸停和前進共用以下 CLI。從倉庫根目錄可離線查看介面：

```bash
python3 onboard/python/simple_hover.py check --help
python3 onboard/python/simple_hover.py run --help
```

| 操作 | 現有介面與效果 |
|---|---|
| 校驗部署 | 板端啟動器支援 `--verify`，檢查部署檔案與 Python 依賴。啟動器無參數會進入實飛流程。 |
| 基本狀態 | `simple_hover.py check --config <設定> --seconds 5`；只收 MAVLink，結束時印出快照。`telemetry_ready` 表示基本遙測判定。完整准入未評估時 `preflight` 為 null。 |
| 即時光流 | 在有該腳本及 pymavlink 的板端目錄執行下方指令。每秒一列 JSON；會向 PX4 查詢 uORB，只在未解鎖時做靜態觀測。 |
| 乾跑 | `simple_hover.py run --config <設定> --output <新目錄>`；收集遙測、輸出 trace 與摘要。 |
| 任務執行 | 同一 run 介面加 `--execute` 且執行設定啟用才會送控制。每次使用獨立輸出目錄。 |
| 離線 | [mission_report.py](python/mission_report.py) 讀取 first_flight 格式；分析 simple_hover 時使用該架次 trace、summary、PX4 ULog。 |

```bash
python3 -u flow_static.py --height-cm 0 --seconds 25 | tee "flow-static-$(date +%Y%m%d-%H%M%S).jsonl"
```

`--height-cm` 是操作者輸入的試驗標籤。畫面上的 `tof_m` 才是飛控回傳的測距。確認 `armed`、ToF、品質、`cs_opt_flow`、`xy_valid`，並觀察多筆 `time_last_fuse` 是否推進。靜態觀測結束並釋放 UART6 後再啟動其他串口工具。

### 共用啟動器與即時畫面

在總倉根目錄建立全新本機包，逐份檢查清單、配方及 Python 依賴。此步只寫本機檔案。

```bash
P=/home/shiuhou/venvs/mujoco/bin/python
"$P" onboard/mission bundle
```

在包內使用 `./mission <hover|forward|roundtrip|green_standoff|custom|waypoints> <動作>`。執行環境須提供 Python 3、pymavlink、pyserial、flock 和 fuser。沿用板端本地 pymavlink 時先設定其 PYTHONPATH。每次打包會包含六份目錄內的正式配置，臨時的 `--set` 僅作用於該次電腦測試。

| 動作 | 行為 |
|---|---|
| verify | 核對清單及依賴，顯示任務和版本，不開串口 |
| status | 25 秒即時監看；收到未解鎖心跳時才發送 uORB 讀取查詢。每秒顯示讀數、樣本年齡、准入等待原因與該組原因的持續時間。結束時按完整地面准入回傳退出碼 |
| check | 被動接收 5 秒並輸出基本快照，退出碼 0 表示基本遙測通過 |
| dry-run | 建立架次目錄、設定與版本清單，記錄被動遙測，退出碼同 check |
| run --execute | 明確選擇實飛。任務自身顯示每秒摘要，模式與階段改變時立即顯示；同一串口只由該任務持有 |

被動 `check`、乾跑和舊入口 `hover_check.py` 共用遙測與時效檢查。`preflight_status=NOT_EVALUATED` 表示未做完整准入，`preflight_blockers` 列出當前缺項。舊入口需與 `simple_hover.py`、`mission_mavlink.py`、`mission_log.py`、`actions.py`、`mission_steps.py` 放在一起。完整地面准入請看 `status`。執行摘要保留最初的判定和 `admitted_at_s`，以本次任務起始為零。明確要求執行但設定停用時會在開串口前退出，退出碼 2。

歷史板端 start-hover / start-forward 使用舊介面。此共用入口須由新部署包提供。終端與 trace 共用任務程序，不需要另一個 UART 讀取者。

## 程式、資料與可收斂的重複項

| 位置 | 放什麼 |
|---|---|
| onboard/python/、configs/rk3576/、tests/onboard/ | 任務實作、版本化設定、mock 與離線回歸案例。 |
| deploy/rk3576/ | 發布工具與安裝規則。現場 start-hover / start-forward 在板端暫存部署目錄；新包採用 [mission](../deploy/rk3576/mission)。 |
| 板端部署目錄下 `flight.*/` | 本次 config.json、trace.jsonl、summary.json、sources.json、SHA256SUMS 和 manifest.json。保留終端顯示的完整目錄名。 |
| `artifacts/flights/offline/`、`artifacts/flights/sitl/` | 電腦端預設輸出，以 UTC、命令或後端、路線和隨機後綴區分。指定 `--output` 時用新的目錄，若已存在就拒絕覆寫。 |
| `artifacts/flights/real/` | 每次實測收回整個架次目錄，加上原始 PX4 ULog、完整參數、軟體版本、硬體資料和操作註記。RK1 任務相對時間和 PX4 開機時間分別保留，以共同事件或 PX4 時戳配對。 |
| docs/notes/、report.md | 可復用的診斷方法及跨元件摘要；原始二進制證據留在資料目錄。 |

共用啟動器負責版本校驗、依賴、串口占用和每架次目錄建立。板端和 SIH 共用 [mission_mavlink](python/mission_mavlink.py) 的模式解析、心跳、位置發送、降落請求和回覆記錄。[mission_log](python/mission_log.py) 保存生效配置和來源雜湊。地面融合確認、飛行中的短暫失效容忍、任務成功驗收各有獨立判定。

從輸入到輸出的調用關係見[任務架構](MISSION_DESIGN_DRAFT.md)。

## 新配方的離線入口

roundtrip 與 green_standoff 使用 mission_steps 的同一組保持、移動和返回步驟。simple_hover 保留起飛准入與降落確認，CLI 可選對應設定。green_standoff 的執行入口另外要求 --observation 指向原子更新的 JSON，欄位為 target_id、captured_s（RK1 單調時間）、bearing_rad（本地 NED 絕對方位角）、frame（local_ned）。producer 負責校準與時鐘映射。尚未接上真實 Tracking producer。

```bash
python3 -m onboard.python.mission_replay --config configs/rk3576/roundtrip.json --input inputs.jsonl --output artifacts/roundtrip-replay-new
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/onboard/test_mission_steps.py tests/onboard/test_simple_hover.py -q
```

回放每列要求 t、pos_ned、home_ned、yaw、position_valid、reset_counter、mode、armed、advance。最後兩項及 position_valid 必須為布林值。可帶 visual 觀測，須明列 frame。時間嚴格遞增，離線決策證據最大間隔 100 ms，home 和參考 yaw 固定。歷史 trace 缺欄會拒收。從已起飛狀態開始，LAND 表示發出降落決策，落地上鎖由連線 runtime 確認。測試中的位置響應是簡化運動學，SITL 結果另行記錄。

同趟紀錄含連續的 `recipe_record` 時，可用下列命令核對每一刻的步號、時間、階段、目標、原因與終止判斷。保留配方啟動時的 home_reset_counter。四個位置配方都要求有效的起點計數，持續讀取最新世代。已知起點後若計數失效，可用明確的 `reset_counter=null` 和 `position_valid=false` 回放失敗決策。

`--recorded-trace` 在決策區段要求 `trace_format` 為 `onboard-v1` 或 `sih-v1`，核對位置來源、時間、模式及解鎖狀態。機載資料的外層相對秒和內層單調秒須保持固定差值，`xy_reset_counter` 也須與決策一致。來源缺失或混用時拒收。舊檔可對具備上述輸入的資料使用一般決策回放，此時 `receipt_check=NOT_EVALUATED`。回放的 `passed` 只表示配方決策成功且通過所選核對，降落、傳輸及獨立物理結果另核。

機載紀錄中的 `position_source_ms` 是位置樣本的 PX4 開機毫秒，與主機決策時間分開。重複位置樣本不能延長資料有效期。來源時間或決策時間間隔超過 100 ms 時，有來源的保持計時重新開始。SIH 的 `position_time_boot_ms` 在新樣本到達時推進配方，`held_position_sample` 只記錄重讀。缺來源時間的歷史回放無法確認雙時鐘保持。實作分工見[位置任務架構](../docs/notes/runtime_research/04_ARCHITECTURE_REVIEW.md)。

```bash
python3 -m onboard.python.mission_replay --recorded-trace --config "$run/config.json" --input "$run/trace.jsonl" --output artifacts/decision-check-new
```

### 本機 PX4 閉環驗證

用獨立 Linux 環境，先確認沒有其他 PX4 工作。兩個後端均會檢查本機進程，發現其他 PX4 就退出。保持其他研究的程序和工作目錄原狀。以下需要已建置的 PX4 v1.17.0、pyulog、pymavlink 和現有本機資產。ASM2 另需 MuJoCo 3.12.0、共享 ASM2 及含 `flow_no_mag` 的 PX4 Python 套件。韌體來源目錄下需有 `build/px4_sitl_default/`。

```bash
P=/home/shiuhou/venvs/mujoco/bin/python
export RM27_PX4_SOURCE="$PWD/components/rm27_drone_px4/artifacts/deps/PX4-Autopilot"
export PYTHONPATH="$PWD/artifacts/exports/ceo5060-px4-asm2-20261202/runtime:$PWD/components/rm27_sim"
"$P" onboard/mission sitl roundtrip --backend asm2 --repeat 3
"$P" onboard/mission sitl waypoints --backend asm2
"$P" onboard/mission sitl green_standoff --backend asm2 --synthetic-map
"$P" onboard/mission sitl custom --backend sih --repeat 3
```

**ASM2** 在 loopback 跑真實 Hover 生命週期、MAVLink 和 PX4 uORB 查詢。共享模擬器提供 142 g 機體、1 ms 物理步、4 ms HIL、合成光流與測距。無羅盤的診斷配置允許 1 cm 光流下限，模擬地面測距量化為 2 cm。此結果僅適用於該模型。地圖選項用 PX4 估計位置生成合成方位角，沒有相機或 Tracking 實測。驗收時再讀 FLU／NWU 真值並轉成 NED。真值不回流控制。

每個保持動作在 ASM2 額外留 0.2 s 觀測餘量，覆蓋半開區間兩端各一個 100 ms 決策間隔，實機設定預設為 0。獨立評分只用該段真值，水平和垂直各 ≤ 0.15 m 且連續達原定秒數。轉向末端真值誤差 ≤ 5°。同時核對 ULog 光流融合、位置、控制模式、降落上鎖和逐筆輸出回放。讀 `summary.json` 的 `truth_holds`、`truth_motion`、`fusion` 和 `passed`。每趟保留 `model.json`、`truth.jsonl`、`parameters.txt`、`px4/`、`mission/`、`replay/` 及清單。

**SIH** 用 PX4 內建 1 kg quadx 與 GNSS，適合檢查相同決策在另一套模擬動力學下的表現。只接受原版 roundtrip 和 custom。

兩個後端透過 Linux CPU affinity 讓新 PX4 子程序在允許列表內的第一個 CPU 執行，減少鎖步期間多核排程對感測發布及事件記錄的影響。啟動端隨即恢復原本的 CPU 範圍。多趟結果依序放在 `trial-001/` 等子目錄。最外層批次只有每一趟都通過才成功。

報表的 `initial_wait_s` 從爬升指令開始，到第一次允許推進配方為止。SIH 從 CLIMB 開始，包含首次保持前的收斂時間。ASM2 用機載起飛決策，另列從解鎖至模型離地的 `arm_to_lift_s`。比較飛行時請分開看這兩段時間。

**ASM2 降落時間**　用 `onboard/mission compare <舊架次> <新架次>` 比較相同配方。從首次進入 LAND 算起，`descent_s` 量到模型最後一次接地，`contact_to_disarm_s` 量接地至飛控上鎖。兩者相加得到 `land_to_disarm_s`。`land_to_confirmation_s` 量到程式收到落地和上鎖兩項確認，缺任一項就不報完成時間。光流失效也可能觸發降落，任務是否完成另看 `passed`。

此後端在解鎖前設定並讀回 `EKF2_MIN_RNG` 和 `MPC_Z_VEL_MAX_DN`。後者為 0.70 m/s，讓接地後的位置誤差能繼續降低推力。實際著陸指令仍由 `MPC_LAND_SPEED=0.10` m/s 決定。這個上限也適用於該模擬實例的 Offboard 垂直控制。查看 `parameters.txt` 和 ULog 核對生效值，`px4/launch.json` 只列啟動值。實機與 SIH 不套用此設定。

#### 完整往返驗證

需要直接指定編譯目錄時沿用以下入口。一次只啟動一個本機 SIH 程序，UDP 固定在 loopback。改用 `--recipe custom` 可檢查等價的七動作序列。

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.sih_roundtrip \
  --firmware artifacts/exports/ceo5060-px4-asm2-20261202/firmware \
  --recipe roundtrip --output "artifacts/sih-roundtrip-$(date +%Y%m%d-%H%M%S)"
```

匯出目錄是本機資產。也可指定含 `bin/px4`、`bin/px4-param` 和 `etc/` 的 `build/px4_sitl_default`。入口固定核對 10040 quadx 的參數與往返路線。先讓模擬 GNSS 初始化 20 秒，再由探針在解鎖前的 26 秒預送期間平均不同時間戳的位置，第一次請求模式前鎖定起點。事後依收據重建起點。各 HOLD 額外留 3 秒供控制器收斂，再按原配方連續計滿 3 秒。探針總時限 100 秒，配方時限 90 秒。預設單獨啟動探針時仍為 2 秒預送、0 秒額外收斂。

模擬器參數集中在 [sih_roundtrip.py](../rm27/experiments/sih_roundtrip.py) 的 `PROFILE`，配合 SIH 注入的 IMU 和 GNSS 噪聲、測距高度及姿態響應，僅透過本次 PX4 子程序環境傳入。勿套用到實機。

在這個 SIH 驗證入口，收斂期結束後，估計位置到目標的三維距離須先進入 0.05 m 才啟動保持計時。這讓計時起點保有估計誤差餘量。計時中沿用原有水平與垂直各 0.15 m 的要求。離開容差或保持中斷後，重新等估計位置回到 0.05 m 內再完整計時。這項起算條件只在探針有設定額外收斂時間時生效。

完整結果讀最外層 `summary.json` 的 `passed` 和 `truth_hold_s`。必須同時通過流程、逐筆回放、原生模式與落地上鎖檢查、三段模擬真值。真值以解鎖前最後一筆為物理起點，沿模擬北向前進 1.2 m，再返回同一點。在各自的 HOLD 時窗內分別要求水平誤差 ≤ 0.15 m、高度相對 0.60 m 的誤差 ≤ 0.15 m，兩者同時連續 ≥ 3 秒。超過 100 ms 的真值缺口、記錄掉包或飛行中位置重置均拒收。真值只在 PX4 結束後讀取。保存 `mission/`、`replay/`、`log/`、`px4.log`、`px4-params.txt` 及 `manifest.json`。任一層失敗都保留原目錄。

同一份 SIH 摘要中的 `max_sensor_gap_ms` 指跨越解鎖期間的最大發布間隔。依本機 PX4 v1.17.0 的 `EKF/common.h`、`VehicleMagnetometer.cpp`，氣壓、GNSS、磁力計分別檢查 200、500、300 ms。即使三段真值通過，有缺口的架次也不列為本輪完整通過。

`max_range_fusion_age_ms` 以 `estimator_aid_src_rng_hgt` 每次發布的時間減去 `time_last_fuse`。`launch` 取解鎖到首次 HOLD 前的最大值，`route` 取首次 HOLD 到 LAND 前的最大值。讀這項可分辨 EKF 旗標持續啟用時，有多久沒有新的測距融合。它只描述有記錄的樣本，實際懸停仍以獨立真值驗收。

#### 單獨檢查流程與歷史證據

單獨執行探針時，`mission/summary.json` 的 `passed` 和 `workflow_passed` 只反映估測與流程。新紀錄預設 `independent_physical_assessment=NOT_RUN`。對保存 manifest 的往返診斷包，在主倉執行 `python3 -m rm27.experiments.sih_review "$bundle"` 離線核對起點保持必要條件。退出 1 表示必要條件失敗，2 表示資料不足，0 也不授予完整任務通過。重算歷史三趟均不足 3 秒，未達實機前驗收。

使用已建置的 PX4 SITL 和 SIH quadx，工作目錄放獨立 artifacts 子目錄。測試腳本固定使用 127.0.0.1:14540，產生同一份 mission_steps 決策並透過 MAVLink 送入 PX4。

```bash
PX4_SIM_MODEL=sihsim_quadx /tmp/rm27-mission-sitl-build/bin/px4 -d /tmp/rm27-mission-sitl-build/etc -w /absolute/new/sitl-workdir
python3 -m onboard.python.mission_sitl --config configs/rk3576/roundtrip.json --output artifacts/roundtrip-sitl-new
python3 -m onboard.python.mission_sitl --config configs/rk3576/green_standoff.json --output artifacts/green-sitl-new
```

兩條測試依序執行。green_standoff 在此入口使用合成地圖方位角，真實 Tracking 影片測試另存 targets.jsonl。本輪 SIH 使用其原生模擬狀態估測，位置步驟由同一決策核心產生；起飛與降落傳輸由 SITL probe 負責，與板端 UART/uORB 准入測試分開記錄。暫存 PX4 建置需自行保留或重建。

## 修改任務與通用動作

從 [custom.json](../configs/rk3576/custom.json) 開始，直接編輯 `actions` 即可改順序或獨立調整每段。範例升高 0.60 m，停 3 s，向前 1.20 m，停 3 s，返回起點，停 3 s，最後降落。去回參考速度均為 0.40 m/s。設定預設停用執行。

| JSON 動作 | Python 動作 | 參數與效果 |
|---|---|---|
| `takeoff` | `Takeoff(height=0.6)` | 相對起點升高的公尺數，NED 目標為起點 Z 減去高度 |
| `hold` | `Hold(seconds=3)` | 在上一個目標連續停留指定秒數，每段獨立計時 |
| `forward` | `MoveForward(distance=1.2, speed=0.4)` | 從上一段目標沿當前指令航向前進，轉向前採起飛時航向，距離用 m，參考速度用 m/s |
| `move_relative` | `MoveRelative(forward=0.5, right=-0.2, speed=0.3)` | 相對上一目標，前、右為正。用上一段指令航向轉到 NED |
| `move_to` | `MoveTo(north=0.8, east=0, speed=0.3)` | 北、東相對起點，維持前段高度。多點可展開 `*waypoints([(0.8,0),(0.8,0.5)], 0.3)` |
| `change_altitude` | `ChangeAltitude(height=0.9, speed=0.15)` | 高度相對起點，維持 XY，速度單位 m/s |
| `rotate_yaw` | `RotateYaw(degrees=90, rate_deg_s=30)` | 相對當前指令航向，順時針為正，角度絕對值大於 0 且 ≤ 180°。到位須有實測航向，誤差 ≤ 5° |
| `wait_until` | `WaitUntil(target_id="green_1", timeout_s=5)` | 在當前位置等待同名 local_ned 觀測，取樣時刻須晚於進入本步，最長樣本年齡 0.3 s。連續兩步須有兩幀。逾時請求降落並記失敗 |
| `return_home` | `ReturnHome(speed=0.4)` | 回到原始起點的 XY 及起飛目標高度，保持當前指令航向。限速適用於三維路徑 |
| `land` | `Land()` | 在當前位置要求降落，交由共用生命週期確認回覆、落地及上鎖 |

每條序列只在開頭起飛一次、末尾降落一次。中間可以省略、重複或重新排列。每段停留都要明寫。兩次前進會累加距離，返回固定回到原始起點。前進與返回都限制每步參考位移，實際速度由 PX4 和飛行條件決定。自訂任務到點需水平誤差與高度誤差各不超過 0.15 m。離開容差、資料時間斷續或光流暫停會重新計時。任務仍受 `mission_timeout_s` 約束。

也可用 [actions.py](python/actions.py) 組出同一份 JSON。以下在倉庫根目錄執行，只在本機校驗並列印計畫，不開串口、不寫入檔案。

```bash
python3 - <<'PY'
import json
from pathlib import Path
from onboard.python.actions import Takeoff, Hold, MoveForward, ReturnHome, Land, sequence
from onboard.python.mission_steps import validate

cfg = json.loads(Path("configs/rk3576/custom.json").read_text())
cfg["actions"] = sequence(
    Takeoff(height=0.6), Hold(seconds=3),
    MoveForward(distance=1.2, speed=0.4), Hold(seconds=3),
    ReturnHome(speed=0.4), Hold(seconds=3), Land(),
)
for phase, action in validate(cfg).steps:
    print(phase, action)
PY
```

`custom` 使用地面光流位置起飛。保持 `position_takeoff` 和 `ground_flow_takeoff` 為 true。所有數值須有限，距離、高度、速率和時長為正。帶方向位移可有正負，禁止全零相對位移。不能混用具名配方的路線欄位。修改後重新打包並執行 `./mission custom verify`。記錄的 `subphase` 以序號區分重複動作，例如 `HOLD_1`、`HOLD_3`。

原有 `hover`、`forward`、`roundtrip`、`green_standoff` 保留設定與記錄格式。具名配方使用 `target_height_m`、`hover_s`，前進任務另讀 `forward_distance_m` 和 `forward_speed_m_s`。原地 hover 只按高度帶計時。綠燈觀測與失鎖應變留在專用配方。

[mission_steps.py](python/mission_steps.py) 共用順序推進、停留計時及移動限速。[simple_hover.py](python/simple_hover.py) 保留預檢、光流監控、接管、MAVLink 與落地確認。短暫光流失效時，水平動作暫停，垂直目標與前饋沿既有策略處理。

### 重審後的結果語意與設定清理

`DONE` 與 `landed_disarmed` 表示已收到請求後的新落地及上鎖回報。只有配方成功（`recipe_completed`）、`land_ack` 為接受、未觀察到降落期間控制權轉移（`landing_interrupted=false`）且已確認落地上鎖時，`mission_completed` 才為真。拒絕、未收到 ACK 或僅收到進行中回覆，都不能認定自動降落成功。
找不到視覺目標而返航、超時或失效降落會保留原因，執行退出碼為非零；決策回放同樣不把應變返航當成功。
核心的降落終態固定，後續樣本不會重新開始動作。正常轉換按動作序號推進，視覺失鎖返航保留獨立應變路徑。

四份現行位置起飛設定已刪除不生效的 climb_thrust_init、climb_thrust_max、climb_timeout_s、transition_distance_m。
它們只屬於歷史姿態爬升設定，位置起飛不再要求填寫。green_standoff 的目的地由地圖與 stand_off_m 決定，
因此不再要求或提供無效的 forward_distance_m；forward_speed_m_s 仍為其水平參考速度。
位置起飛的爬升前饋曲線在 actions.Takeoff，原有數值保持不變。

## Non-RL 互相參考與接入

[協作入口](../docs/INTEGRATION.md#onboard-non-rl-cooperation) 說明狀態、保存參考與控制量的所有權。接觸／恢復算法留在 Non-RL。以下命令只讀既有 N1 凍結來源與 reference-04 原時鐘記錄，用現成追蹤器與 PX4 轉換器重算診斷和封包，不開連線、沒有控制權。

```bash
P=/home/shiuhou/venvs/mujoco/bin/python
archive="$PWD/artifacts/exports/ceo5060-px4-asm2-20261202"
PYTHONPATH="$archive/runtime" "$P" onboard/mission shadow "$archive/evidence/reference-04"
```

須有 `reference_tracking.DEFAULT_CANDIDATE` 指向的本機凍結資料。比對只涵蓋保存的 50 Hz REFERENCE 段和交接邊界，保留原輸入身份、時鐘、世代及年齡界限。成功表示重算與記錄一致，無法推論目前 Non-RL 研究版本或 RK3576 的即時效能。

## 架次資料保存約定

新架次統一放總倉 `artifacts/flights/`。本機入口預設在 `offline/`（離線）和 `sitl/`（閉環模擬）按 UTC、後端、任務與唯一 ID 建立新目錄。`--output` 只接受新路徑。實機歸檔放 `real/`。舊 artifacts 和板端 flight.* 保留原位。

實機收回後建議內容：

```text
artifacts/flights/real/<日期-任務-唯一ID>/
  rk1/config.json        # 當趟真正生效設定，非後來修改的範例
  rk1/trace.jsonl
  rk1/summary.json
  px4/flight.ulg         # PX4 原始日誌，不修改
  px4/parameters.params # 地面站完整參數匯出，保留原檔格式
  run.json              # 板／韌體、機重、電池、槳、感測器、環境、操作註記
  sources.json          # 腳本、設定、韌體來源身份／hash
  analysis.json         # 衍生評價；不覆寫原始summary
  manifest.json         # 收集檔案大小與SHA256
```

共用啟動器在部署目錄下建立 `flight.*/`，保存 config.json、trace.jsonl、summary.json、SHA256SUMS、sources.json 與 manifest.json。中途斷電可能沒有完整摘要和清單。收回時應連同原始資料一起保留。檔案不會自動同步回 Git 倉庫。
PX4 ULog與完整參數也不會由這個啟動器自動下載。需從RK1及飛控分別收回；缺檔在run.json標明缺失，不能宣稱已完整保存。
設定來源維持 `configs/rk3576/`，每趟副本只為重現。版本化說明與結論留 `onboard/MISSIONS.md`／`report.md`；大型原始資料留 ignored artifacts，不會隨Git push備份。

SIH 完整入口保存 `<run>/mission/{config.json,sources.json,trace.jsonl,summary.json,manifest.json}`、PX4 原生 `<run>/log/<date>/*.ulg`、
`px4-params.txt`、`px4.log`、`probe_source.py`、`replay/`、`summary.json`（含韌體 SHA256）與 `manifest.json`。
ULog內的initial_parameters另可導出JSON，與地面站.params格式不同，不假稱可以直接匯入飛控。
`summary.passed` 必須實讀；目錄名、飛行落地或有日誌均不等於任務成功。
