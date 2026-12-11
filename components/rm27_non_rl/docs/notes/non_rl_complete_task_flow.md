# RM27 Non-RL 完整任務流程與程式分工

本文用一趟完整的「多方向進場 → 接觸 → 分離 → 穩定恢復 → 續飛」任務，說明 RM27 Non-RL 如何運作，以及每一階段由哪些程式負責。

本文以 M19 native development run 的 `angle_-45_speed_0.35` 為具體例子。這趟使用 142 g 歷史模擬機體、27.5° 目標板、PX4 SITL 和 native 物理模擬。影片是保存姿態的回放，不是實機攝影。

## 1. 先看完整資料流

```text
實驗設定與初始條件
        ↓
PX4 SITL 初始化與起飛
        ↓
PX4 estimator / odometry / IMU
        ↓
Non-RL FlightRuntime
        ├─ lead-in / moving-entry reference
        ├─ yaw reference
        ├─ state-conditioned terminal query
        ├─ terminal candidate screening
        ├─ active reference tracking
        ├─ contact event and phase handoff
        ├─ separation / attitude / velocity recovery
        └─ continuation / hold
        ↓
PX4 低層姿態、角速度、推力與馬達控制
        ↓
MuJoCo/native dynamics、碰撞與感測資料
        └─ 下一個控制 tick
```

Non-RL 產生的是導航和控制參考。PX4 執行低層飛行控制。物理模擬器執行機體運動並產生感測輸入。三者在每個控制週期形成閉環。

控制期間使用 PX4 SITL 的 estimator/telemetry。物理引擎真值只用於離線碰撞評分、接觸幾何核對和影片渲染，不直接餵給 Non-RL 控制器。

## 2. 一趟任務的具體設定

M19 的 `angle_-45_speed_0.35` 由該案例的 `registration.json` 固定以下條件：

- approach angle：相對目標板法線 `-45°`
- nominated entry speed：`0.35 m/s`
- moving-entry lead-in：`4.0 s`
- yaw at moving entry：`-45°`
- moving-entry offset：沿進場射線約 `0.8 m`
- entry height：約 `1.20 m`
- terminal duration：`1.15 s`
- terminal apply lead：`0.06 s`
- contact/recovery scorer：`rm27.contact_outcome.v1`

這些值是這批 development family 的實驗設定。它們讓案例可重現，不代表控制器永遠只能飛到一個固定點。

案例來源：

- `components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/registration.json`
- `components/rm27_non_rl/docs/notes/multidirectional_entry.md`

## 3. 階段一：任務初始化與正常飛行

### 做什麼

系統讀取場景、機體、PX4 binary、controller source identity、目標板幾何和案例初始條件。PX4 SITL 啟動後，模擬器把機體放在指定的 supported-rest 狀態。

這個起始位置是研究案例的初始化條件。控制器開始運作後，仍要從 PX4 estimator/odometry 取得當前狀態。

### 程式分工

- 案例矩陣和初始位置由 `rm27_non_rl/entry_scenarios.py` 的 `entry_matrix(...)` 定義。
- native case registration、scene identity、PX4 identity 和 gates 保存在該 case 的 `registration.json`。
- native runner 的啟動、PX4 telemetry、控制 tick 和產物保存由 M19 private runner 的 `bench.py`、`state_path.py` 和 `fixed_target_live.py` 串接。
- 一般 Non-RL runtime 的 phase、reference 和 handoff 由 `rm27_non_rl/asm2_integrated.py` 的 `FlightRuntime` 管理。

## 4. 階段二：lead-in / moving-entry

### 做什麼

系統不把機體瞬間放到進場速度。它先從取得的當前 state 建立約四秒的連續 lead-in reference：

1. 從當前位置和速度開始。
2. 用 C5 polynomial pieces 把位置、速度、加速度和 jerk 平滑連到 nominated entry state。
3. 讓水平速度逐步接近 `0.35 m/s`。
4. 同時把 yaw 從當前姿態平滑轉到進場方向。
5. 在 lead-in 結束時得到指定的 entry position、entry velocity 和 heading。

影片中 yaw 修正後看起來有短暫停頓，主要是因為此時速度已經降低，且 reference 同時在做方向對齊和進場減速。程式沒有另外插入一個固定 hover wait。

### 程式分工

- `components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/moving_entry.py`
  - `MovingEntryPath.__init__(...)` 讀取當前 state 和 moving-entry settings。
  - `c5_pieces(...)` 建立從目前 state 到 entry state 的 lead-in 曲線。
  - `derivative_samples(...)` 在每個時間點提供 position 到 jerk 的 reference。
  - `nominal(...)` 根據 reference 和 heading 計算 nominal rotation、body rates、angular acceleration、jerk 和 collective thrust。
  - `desired_rotation(...)` 將期望力向量和 heading 轉成姿態 reference。
- `components/rm27_non_rl/rm27_non_rl/heading_schedule.py`
  - `HeadingSchedule` 使用平滑 yaw polynomial。
  - `derivatives(...)` 提供 yaw、yaw rate、yaw acceleration 和 yaw jerk。
  - `heading_series(...)` 將 yaw 轉成水平 heading 的時間序列。
- `components/rm27_non_rl/rm27_non_rl/asm2_integrated.py`
  - `FlightRuntime` 保存 active reference、phase 和 handoff 狀態。
  - runtime 每個 tick 取得 estimator state，將 reference 交給 guidance/tracking 層。

### approach 是否已經開始

lead-in 不是單純「飛到某一個固定座標就切換」。entry position 是這批實驗用來統一比較的 nominal condition，但 runtime 還要繼續使用當前 estimator state、reference progress 和各項 gates。最後的 terminal approach 由後面的 state-conditioned query 決定。

## 5. 階段三：normal approach 與狀態追蹤

### 做什麼

moving-entry 結束後，系統沿著 parent reference 接近目標板。每個控制 tick 都用當下的 PX4 state 與 reference 追蹤誤差產生控制命令。

此時系統持續檢查：

- position and velocity tracking error
- attitude and body-rate limits
- force and motor reserve
- target geometry and clearance
- reference 剩餘時間
- terminal query 是否還能在 deadline 內完成

### 程式分工

- `rm27_non_rl/asm2_contact_control.py`
  - 定義 `Reference`、tracker 和 reference-to-command 介面。
  - 將期望 position/velocity/acceleration/attitude 轉成控制輸入。
- `rm27_non_rl/approach_feedback.py`
  - 處理進場追蹤 feedback。
- `rm27_non_rl/green_guidance.py`
  - 處理 guidance layer 和 guidance state。
- `rm27_non_rl/asm2_integrated.py`
  - 在 `FlightRuntime` 內串接 state、guidance、tracker 和 phase transition。

這一段的輸出仍然是 Non-RL 的高層參考與控制命令，低層姿態和馬達閉環由 PX4 執行。

## 6. 階段四：terminal query 與 terminal candidate

### 什麼時候查詢

當 parent reference 進入需要最後進場的時間範圍，或現有 reference 已不能安全支援接觸時，`FlightRuntime` 會啟動 terminal replanning。

它不是盲目在固定時間切換。查詢使用當前 estimator state、現有 parent reference、目標板幾何和接觸預覽。若 current state 不符合可行條件，候選會被拒絕。

### terminal query 做什麼

1. 讀取當前 position、velocity、attitude 和估測狀態。
2. 保留 parent reference 的可連接 prefix。
3. 搜尋 terminal duration、alignment 和末端條件。
4. 建立 C3/C4/C5 candidate。
5. 預測接觸時間、接觸速度和姿態。
6. 執行 scene clearance、speed、tilt、body-rate、motor reserve 和 deadline checks。
7. 將結果記錄成 accepted 或 rejected query。
8. accepted candidate 經過 apply lead 後才 adoption。

### 程式分工

- `rm27_non_rl/asm2_integrated.py`
  - runtime 決定何時進行 terminal query。
  - 保存 parent reference、pending reference、query result 和 adoption time。
  - 通過後將 candidate 交給 active reference handoff。
- `rm27_non_rl/state_conditioned.py`
  - `search(...)` 根據當前 state 和 parent reference 搜尋 state-conditioned terminal parameters。
  - `terminal_progress_reason(...)` 檢查 reference progress 和 handoff 是否仍合法。
  - `validate_local_contact_execution(...)` 等邏輯檢查候選執行條件。
- `rm27_non_rl/terminal_selection.py`
  - 提供 candidate screening、sampled safety checks 和 terminal admission logic。
- M19 private runner 的 `fixed_target_query.py`
  - 保存這次 native study 的 query harness。
  - 將 query timing、candidate receipt、rejection reason 和 preflight 結果寫入 run directory。
- M19 private runner 的 `terminal_c5.py`
  - 建立和驗證 C5 terminal family。
- M19 private runner 的 `terminal_c4.py`
  - 保留 C4 terminal family 的比較和歷史診斷。

這趟 `angle_-45_speed_0.35` 的 query 約在 `23.114 s` 發出，約 `23.119 s` 接受，約 `23.164 s` commit。之後 active reference 才進入最後進場。

## 7. 階段五：terminal approach

### 做什麼

terminal candidate 被採用後，系統進入最後進場。這一段通常同時完成：

- 進一步減速
- 把機體姿態對齊板面法向
- 讓機腹接觸點進入有效區域
- 將法向和切向速度壓到接觸規範內
- 維持推力、角速度和馬達餘量

這裡的目標是可行的接觸狀態和軌跡，不是單一機體中心座標。接觸是否合格由 surface identity、contact geometry、normal/tangential speed、attitude 和任務 scorer 一起判定。

### 程式分工

- terminal candidate 由 `state_conditioned.py`、`terminal_selection.py` 和 `terminal_c5.py` 產生。
- active reference adoption 和 phase transition 由 `asm2_integrated.py` 管理。
- reference tracking 和 command generation 由 `asm2_contact_control.py`、`approach_feedback.py` 完成。
- PX4 SITL 執行 attitude controller、rate controller、thrust allocation 和 actuator output。

## 8. 階段六：首次接觸與接觸判定

### 這趟實際結果

這趟第一個合格接觸約在 `24.234 s`：

- 接觸部位：`contact_rear_000`
- surface：註冊目標板 surface
- normal speed：約 `0.054 m/s`
- tangent speed：約 `0.135 m/s`
- attitude error：約 `1.58°`
- surface normal error：約 `1.41°`

### 程式分工

- native simulator 產生 contact intervals、contact point、force 和 solver pair。
- `components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/path_inverse/contact_outcome.json` 保存該趟 contact evidence。
- 共用 contact outcome/scorer 使用 `rm27.contact_outcome.v1`。
- `asm2_integrated.py` 根據 contact event、估測狀態和 phase gate 啟動 recovery handoff。
- `contact_lease_runtime.py` 和 run-specific lease records 保存導航與 recovery reference 的 ownership handoff。

接觸面以外的機體部件接觸會保留為診斷事件。是否算任務失敗仍由任務接觸條件和飛行結果決定，沒有額外自行增加部件黑名單。

## 9. 階段七：separation 與 recovery

### 做什麼

接觸後，系統不直接跳回普通導航，而是依序完成：

```text
contact
  ↓
separation
  ↓
attitude stabilization
  ↓
velocity recovery
  ↓
position hold
```

控制器根據目前接觸後 state、板面 normal、速度、姿態和接觸事件建立受限恢復參考。它需要先離開板面，再把姿態和速度帶回可控範圍，最後維持穩定 hold。

### 程式分工

- `rm27_non_rl/asm2_integrated.py`
  - phase machine。
  - 接收 contact event。
  - 切換 `SEPARATION`、`ATTITUDE_STABILIZATION`、`VELOCITY_RECOVERY` 和 `POSITION_HOLD`。
  - 監控 recovery elapsed time、speed 和姿態條件。
- `rm27_non_rl/asm2_recoverability.py`
  - 提供 recoverability checks 和恢復可行性條件。
- M19 private runner 的 `fixed_target_recovery.py`
  - 保存這批 native run 的 recovery reference 和 runtime adapter。
- `rm27_non_rl/continuation.py`
  - 在 recovery hold 後建立 continuation reference。

這趟接觸後通過 canonical contact/recovery，但後續 continuation hold 沒有完成，因此整趟 original whole-run summary 仍是 FAIL。

## 10. 階段八：continuation 與任務完成

### 做什麼

position hold 達標後，系統可以建立一段短距離 continuation reference。這一段用當前 hold state 作為 parent，規劃小幅水平位移，並檢查：

- parent support 是否仍存在
- first command 是否連續
- nominal rate 和 motor margin
- speed、tilt、box 和 scene clearance
- reference support 是否覆蓋整個 hold 時間

如果 continuation reference 過期、支援時間不足或末端 hold 未完成，contact/recovery 仍可單獨通過，但 whole task 會保持 FAIL。

### 程式分工

- `rm27_non_rl/continuation.py` 建立 continuation trajectory 和 continuation gates。
- `asm2_integrated.py` 負責 continuation adoption、phase 和 timeout。
- `fixed_target_continuation.py` 是 M19 native runner 的 continuation adapter。
- scorer 分開記錄 canonical Q_contact、Q_clearance、Q_separation、Q_stable、Q_complete，以及 continuation/2 s hold。

## 11. Runtime 與 PX4 的邊界

### Non-RL runtime 負責

- 使用估測狀態建立和切換 reference。
- 決定何時開始 terminal query。
- 決定 candidate 是否符合 state-conditioned gates。
- 輸出期望位置、速度、加速度、姿態、body rates 和 collective thrust。
- 管理 contact、recovery 和 continuation phase。

### PX4 SITL 負責

- 接收 Non-RL 輸出的高層控制目標或 command。
- 執行姿態控制和角速度控制。
- 執行推力分配和馬達輸出。
- 產生 PX4 estimator、odometry、IMU 和其他 telemetry。

### MuJoCo/native simulator 負責

- 使用馬達輸出更新機體動力學。
- 執行機體與 27.5° 斜板的碰撞。
- 產生 contact events 和 physical telemetry。
- 提供離線真值給 scorer 和 renderer。

## 12. 之後接入視覺時的接口

視覺應該進入狀態和目標觀測層，不應跳過這些 phase 直接操控馬達。理想接口要攜帶：

- measurement timestamp
- camera-to-body transform
- target plate position
- target plate normal
- valid contact region
- observation covariance / quality
- target lost or stale state

接入視覺後，`FlightRuntime`、terminal query 和 recovery 的分工可以保留。需要替換的是目前理想化的 state/target source，並加入觀測延遲、掉幀、VIO drift、光流品質和標誌誤檢的 gates。

## 13. 可重現與證據位置

本趟完整證據位於：

`components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/`

重要產物包括：

- `registration.json`：案例設定與 source identity
- `preflight.json`：執行前 identity 和 gates
- `native.log`：native runtime log
- `path_inverse/commands.jsonl.gz`：命令和 reference stream
- `path_inverse/telemetry.jsonl.gz`：telemetry stream
- `path_inverse/contact_outcome.json`：接觸、分離和 recovery 結果
- `path_inverse/contact_lease_phase_history.json`：導航到 recovery 的 ownership handoff
- `visualization/flight.webm`：可在 VS Code 預覽的身體回放
- `visualization/flight.mp4`：H.264 版本回放

研究結果、限制和九個 development cases 的總結位於：

`components/rm27_non_rl/docs/notes/multidirectional_entry.md`

## 14. 目前能力界線

這套流程已經可以在 PX4 SITL/native physics 中展示連續進場、合格接觸、分離和短暫穩定恢復。M19 的九個 cases 中有六個完成 canonical contact/recovery，完整 continuation/hold 仍未全部通過。

目前的 development matrix 仍是有限的 `-45°/0°/+45° × 0.20/0.35/0.50 m/s`。它證明代表性條件下的連續流程，不代表任意初始位置、任意速度或視覺誤差下都能成功。

真機移植前還需要完成真機 160 g、135 × 125 mm 機體的質量、重心、慣量、幾何、推力和 PX4 parameter identity，並先完成光流、VIO、板面標誌和時間同步的獨立驗證。
