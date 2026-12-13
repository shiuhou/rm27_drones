# RK3576 任務設計與操作索引

修改任務先查下表。相同控制流程用設定檔區分；有不同控制輸入、狀態或驗收指標，再建立任務實作。表中的距離是相對起點，時間單位為秒。設計值、PX4 估計值與外部實測在報告中各列一欄。

## 任務目錄

| 任務與入口 | 輸入、座標與行為 | 驗收要看什麼 |
|---|---|---|
| [原地懸停設定](../configs/rk3576/ground_flow_hover.json) · [simple_hover.py](python/simple_hover.py) | 光流＋ToF；鎖定起點本地 NED 的 XY，相對升高 0.60 m，容差帶內計時 10 s，再 LAND | 實際高度帶、連續停留時間、降落及上鎖 |
| [直線前進設定](../configs/rk3576/forward_hover.json) · 共用上述程式 | 同一爬升流程；起點停 3 s，沿起飛前 yaw 推進 XY 目標 1.2 m，參考速度 0.40 m/s，到點停 3 s 後 LAND | 前進與側向位移、實際速度、終點水平誤差（程式容差 0.15 m）、兩段定高及落地 |
| [兩段式懸停](../configs/rk3576/simple_hover.json) / [推力斜坡](../configs/rk3576/ramp_hover.json) | 歷史對照設定；先送姿態與推力，符合交接條件才送位置目標 | 分開量測推力開始、首次離地、融合與交接時間 |
| [first_flight](python/first_flight.py) | 另一套首飛／初始航向平移流程，具 plan、demo、check、run | 依自己的 [設定](../configs/rk3576/first_flight.json)、准入及軌跡判準解讀 |
| [visual_mission](python/visual_mission.py) | 校準後的方位角、本地 NED 地圖及首飛生命週期 | 方位角時效、座標一致性及路線結果；獨立記錄驗證環境 |
| [reference_mission](python/reference_mission.py) / [rate_response_mission](python/rate_response_mission.py) | loopback SITL；分別研究參考軌跡追蹤和滾轉角速度響應 | 參考與實際響應、時間對齊、SITL 版本 |

新增設定或任務時，在同一列或連結的專項規格寫明：控制來源、座標與單位、階段及進出條件、計時重置條件、接管與失效動作、成功證據和最近驗證層級。規格歸 [SPEC](.agents/docs/SPEC.md)，模組所有權歸 [DESIGN](.agents/docs/DESIGN.md)。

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

從倉庫根目錄準備獨立部署包（本機操作）：

```bash
mkdir -p artifacts
bundle=$(mktemp -d "$PWD/artifacts/mission.XXXXXXXX")
cp deploy/rk3576/mission onboard/python/{simple_hover,mission_steps,mission_replay}.py configs/rk3576/{ground_flow_hover,forward_hover,roundtrip,green_standoff}.json "$bundle/"
(cd "$bundle" && sha256sum mission *.py *.json > SHA256SUMS)
```

在包內使用 `./mission <hover|forward|roundtrip|green_standoff> <動作>`。執行環境須提供 Python 3、pymavlink、pyserial、flock 和 fuser；沿用板端本地 pymavlink 時先設定其 PYTHONPATH。

| 動作 | 行為 |
|---|---|
| verify | 核對清單及依賴，顯示任務和版本，不開串口 |
| status | 25 秒即時監看；收到未解鎖心跳時才發送 uORB 讀取查詢。每秒顯示讀數、樣本年齡、准入等待原因與該組原因的持續時間。結束時按完整地面准入回傳退出碼 |
| check | 被動接收 5 秒並輸出基本快照，退出碼 0 表示基本遙測通過 |
| dry-run | 建立架次目錄、設定與版本清單，記錄被動遙測，退出碼同 check |
| run --execute | 明確選擇實飛。任務自身顯示每秒摘要，模式與階段改變時立即顯示；同一串口只由該任務持有 |

被動 `check`、乾跑和舊入口 `hover_check.py` 共用遙測與時效檢查。`preflight_status=NOT_EVALUATED` 表示未做完整准入，`preflight_blockers` 列出當前缺項。舊入口需與 `simple_hover.py`、`mission_steps.py` 放在一起。完整地面准入請看 `status`。執行摘要保留最初的判定和 `admitted_at_s`，以本次任務起始為零。明確要求執行但設定停用時會在開串口前退出，退出碼 2。

歷史板端 start-hover / start-forward 使用舊介面。此共用入口須由新部署包提供。終端與 trace 共用任務程序，不需要另一個 UART 讀取者。

## 程式、資料與可收斂的重複項

| 位置 | 放什麼 |
|---|---|
| onboard/python/、configs/rk3576/、tests/onboard/ | 任務實作、版本化設定、mock 與離線回歸案例。 |
| deploy/rk3576/ | 發布工具與安裝規則。現場 start-hover / start-forward 在板端暫存部署目錄；新包採用 [mission](../deploy/rk3576/mission)。 |
| 板端部署目錄下 flight.*/ | 本次 config.json、trace.jsonl、summary.json。保留終端顯示的完整目錄名。 |
| artifacts/ 下每架次獨立目錄 | 建議從板端收回上述三件，與原始 PX4 ULog、雜湊、腳本版本、操作註記共同保存。RK1 任務相對時間和 PX4 開機時間分別保留，以共同事件或 PX4 時戳配對。 |
| docs/notes/、report.md | 可復用的診斷方法及跨元件摘要；原始二進制證據留在資料目錄。 |

共用啟動器集中版本校驗、依賴檢查、串口占用檢查和每架次目錄建立。後續可對照 flow_static、hand_monitor 與 simple_hover 的 uORB 查詢、時戳解析與欄位過期規則，以錄製資料測試後再抽共用讀取器。保留每個任務自己的控制輸出和准入語意。地面融合確認、飛行中的短暫失效容忍、任務成功驗收是三個不同判定，應各自命名和測試。

後續離線實作的資料流、批次與驗收例見[任務架構草稿](MISSION_DESIGN_DRAFT.md)。

## 新配方的離線入口

roundtrip 與 green_standoff 使用 mission_steps 的同一組保持、移動和返回步驟。simple_hover 保留起飛准入與降落確認，CLI 可選對應設定。green_standoff 的執行入口另外要求 --observation 指向原子更新的 JSON，欄位為 target_id、captured_s（RK1 單調時間）、bearing_rad（本地 NED 絕對方位角）、frame（local_ned）。producer 負責校準與時鐘映射。尚未接上真實 Tracking producer。

```bash
python3 -m onboard.python.mission_replay --config configs/rk3576/roundtrip.json --input inputs.jsonl --output artifacts/roundtrip-replay-new
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/onboard/test_mission_steps.py tests/onboard/test_simple_hover.py -q
```

回放每列要求 t、pos_ned、home_ned、yaw、position_valid、reset_counter、mode、armed、advance。最後兩項及 position_valid 必須為布林值。可帶 visual 觀測，須明列 frame。時間嚴格遞增，離線決策證據最大間隔 100 ms，home 和參考 yaw 固定。歷史 trace 缺欄會拒收。從已起飛狀態開始，LAND 表示發出降落決策，落地上鎖由連線 runtime 確認。測試中的位置響應是簡化運動學，SITL 結果另行記錄。

同趟紀錄含連續的 `recipe_record` 時，可用下列命令核對每一刻的步號、時間、階段、目標、原因與終止判斷。保留配方啟動時的 home_reset_counter。四個位置配方都要求有效的起點計數，持續讀取最新世代。已知起點後若計數失效，可用明確的 `reset_counter=null` 和 `position_valid=false` 回放失敗決策。

`--recorded-trace` 在決策區段要求 `trace_format` 為 `onboard-v1` 或 `sih-v1`，核對位置來源、時間、模式及解鎖狀態。機載資料的外層相對秒和內層單調秒須保持固定差值，`xy_reset_counter` 也須與決策一致。來源缺失或混用時拒收。舊檔可對具備上述輸入的資料使用一般決策回放，此時 `receipt_check=NOT_EVALUATED`。回放的 `passed` 只表示配方決策成功且通過所選核對，降落、傳輸及獨立物理結果另核。

機載紀錄中的 `position_source_ms` 是位置樣本的 PX4 開機毫秒，與主機決策時間分開。重複位置樣本不能延長資料有效期。來源時間或決策時間間隔超過 100 ms 時，有來源的保持計時重新開始。SIH 的 `position_time_boot_ms` 在新樣本到達時推進配方，`held_position_sample` 只記錄重讀。缺來源時間的歷史回放無法確認雙時鐘保持。實作見 [mission_steps.py](python/mission_steps.py) 和 [mission_replay.py](python/mission_replay.py)。

```bash
python3 -m onboard.python.mission_replay --recorded-trace --config "$run/config.json" --input "$run/trace.jsonl" --output artifacts/decision-check-new
```

### PX4 SIH 驗證入口

SIH 的 `passed` 和 `workflow_passed` 只反映估測與流程。新紀錄預設 `independent_physical_assessment=NOT_RUN`。對保存 manifest 的往返診斷包，在主倉執行 `python3 -m rm27.experiments.sih_review "$bundle"` 離線核對起點保持必要條件。退出 1 表示必要條件失敗，2 表示資料不足，0 也不授予完整任務通過。重算歷史三趟均不足 3 秒，未達實機前驗收。

使用已建置的 PX4 SITL 和 SIH quadx，工作目錄放獨立 artifacts 子目錄。測試腳本固定使用 127.0.0.1:14540，產生同一份 mission_steps 決策並透過 MAVLink 送入 PX4。

```bash
PX4_SIM_MODEL=sihsim_quadx /tmp/rm27-mission-sitl-build/bin/px4 -d /tmp/rm27-mission-sitl-build/etc -w /absolute/new/sitl-workdir
python3 -m onboard.python.mission_sitl --config configs/rk3576/roundtrip.json --output artifacts/roundtrip-sitl-new
python3 -m onboard.python.mission_sitl --config configs/rk3576/green_standoff.json --output artifacts/green-sitl-new
```

兩條測試依序執行。green_standoff 在此入口使用合成地圖方位角，真實 Tracking 影片測試另存 targets.jsonl。本輪 SIH 使用其原生模擬狀態估測，位置步驟由同一決策核心產生；起飛與降落傳輸由 SITL probe 負責，與板端 UART/uORB 准入測試分開記錄。暫存 PX4 建置需自行保留或重建。

## 修改任務與通用動作

四種任務已共用 [mission_steps.py](python/mission_steps.py)。不新增任務副本、不引入插件／繼承框架。

| 要改什麼 | 唯一負責位置 |
|---|---|
| 高度、停留時間 | 各任務 JSON 的 `target_height_m`、`hover_s`（每個停留點都使用該時長） |
| 前進距離、水平參考速度 | `forward_distance_m`、`forward_speed_m_s`；速度是參考推進速度，不是保證實際速度 |
| 任務種類 | JSON 的 `recipe`：hover／forward／roundtrip／green_standoff |
| 步驟順序 | mission_steps 的 `ROUTES`；目前是具名配方，並非任意 JSON 動作語言 |
| 到點等待與計時 | `Hold` 與 MissionSteps 的到點條件；原地只查高度，移動任務同時查 XY |
| 向目的地移動 | `MoveTo`；前進、返回、視覺停距共用 |
| 起飛、垂直前饋、降落及接管 | simple_hover 的共用生命週期；本次未調整爬升速度／推力參數 |

短暫光流失效時，水平動作暫停、停留計時重置；垂直目標與前饋沿既有策略處理。
相對舊新配方分支，現在進入路線時也保留垂直前饋。歷史姿態起飛的懸停離開高度帶後改為重計。
本次為本地 mock／運動學驗證，未部署、未實飛；先前 SIH 未完成結果仍有效，不能以此重構宣稱已通過。

### 重審後的結果語意與設定清理

`DONE` 與 `landed_disarmed` 表示已收到請求後的新落地及上鎖回報。只有配方成功（`recipe_completed`）、`land_ack` 為接受、未觀察到降落期間控制權轉移（`landing_interrupted=false`）且已確認落地上鎖時，`mission_completed` 才為真。拒絕、未收到 ACK 或僅收到進行中回覆，都不能認定自動降落成功。
找不到視覺目標而返航、超時或失效降落會保留原因，執行退出碼為非零；決策回放同樣不把應變返航當成功。
核心的降落終態固定，後續樣本不會重新開始動作。正常轉換皆讀 ROUTES；視覺失鎖返航為明示的異常轉換。

四份現行位置起飛設定已刪除不生效的 climb_thrust_init、climb_thrust_max、climb_timeout_s、transition_distance_m。
它們只屬於歷史姿態爬升設定，位置起飛不再要求填寫。green_standoff 的目的地由地圖與 stand_off_m 決定，
因此不再要求或提供無效的 forward_distance_m；forward_speed_m_s 仍為其水平參考速度。
爬升前饋數值尚在 simple_hover 中，未聲稱所有控制參數均已外置；本次不改其數值。

## Non-RL 互相參考與接入

[協作入口](../docs/INTEGRATION.md#onboard-non-rl-cooperation) 說明哪些動作能離線復用、哪些狀態與保存參考接口已接通，以及為何位置 setpoint 與 RateThrust／馬達輸出不能直接互換。接觸／恢復算法留在 Non-RL；本頁四任務不宣稱包含其控制鏈。

## 架次資料保存約定

新架次統一放總倉 `artifacts/flights/`，按 `real/`（實機）與 `sitl/`（模擬）分開；每次新建唯一目錄，不覆寫前一趟。舊 artifacts 與板端 flight.* 保留原位，不能因整理而遺失原始證據。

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

板端目前只先產生部署目錄下的 `flight.*/config.json、trace.jsonl、summary.json`；它們不會自動同步回Git倉庫。
PX4 ULog與完整參數也不會由這個啟動器自動下載。需從RK1及飛控分別收回；缺檔在run.json標明缺失，不能宣稱已完整保存。
設定來源維持 `configs/rk3576/`，每趟副本只為重現。版本化說明與結論留 `onboard/MISSIONS.md`／`report.md`；大型原始資料留 ignored artifacts，不會隨Git push備份。

SIH目前使用 `<run>/mission/{config.json,trace.jsonl,summary.json}`、PX4原生 `<run>/log/<date>/*.ulg`，
並保存 `px4-params.txt`（param show -a完整可讀快照）、`firmware.txt`、`run.json`、`sources.json`、`analysis.json` 與 `manifest.json`。
ULog內的initial_parameters另可導出JSON，與地面站.params格式不同，不假稱可以直接匯入飛控。
`summary.passed` 必須實讀；目錄名、飛行落地或有日誌均不等於任務成功。
