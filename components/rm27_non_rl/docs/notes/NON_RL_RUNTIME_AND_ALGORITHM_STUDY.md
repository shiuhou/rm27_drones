# RM27 Non-RL Runtime & Algorithm Study

研究日期 2026-12-10。讀者預設熟悉 C++，從實際 Python 呼叫鏈理解控制算法。

本次僅靜態閱讀程式與解析保存 JSON，新增這份文件。沒有執行 physics、PX4/native launch、solver、測試飛行或 scorer。實驗結果沿用原始保存記錄。既有 784 tests PASS 是上一輪紀錄，本輪未重跑。

## 1. 本次查核最重要的架構更正

**CONFIRMED** 存在兩條執行入口。共用 `asm2_integrated.run()` 建立 `FlightRuntime`；M19 native 實驗的入口則是 private `bench.run()`，建立 `PathController`、`FixedTargetLive` 和 `PrivateContinuation`。M19 重用共用 Reference、幾何、tracker screening 與規劃工具，但主迴圈沒有建立 `FlightRuntime`。

先前 `non_rl_complete_task_flow.md` 和對話把兩條路徑混合。讀 M19 時應以本文件及保存 executed sources 為準。特別更正下列內容。

| 先前描述 | 本次程式查核所得 |
|---|---|
| M19 由 FlightRuntime 管理全部 phase | M19 使用 PathController 與 private runner 的 flags/reference objects |
| M19 每次 query 執行 state_conditioned.search | M19 呼叫 parameters_for、parent_support，固定參數生成 C3→C4→C5，再完整 screen |
| 接觸事件後重新生成 recovery | M19 在接觸前 query 時已用 terminal 末端建立 scheduled C5 recovery，飛行中持續 feedback |
| PX4 執行收到的姿態目標 | M19 發送 CTBR，type_mask=128 忽略姿態；姿態誤差修正位於 Python，PX4 執行 rate/allocator/actuator chain |
| yaw 五階曲線 | HeadingSchedule 用七次多項式，yaw 到三階導數端點平滑，即 C3 |
| 整條鏈都已擺脫已知場景資料 | vehicle state 來自 PX4 ODOMETRY；target pose 使用 REGISTERED_STATIC_MAP 和初始化座標對齊 |
| 23.114 s query、23.164 s adoption | 真正 planner query 23.044 s、adoption 23.104 s；稍後時間屬 lease capture 的協定紀錄 |

**CONFIRMED** 本次比較八個 private runner 檔案與這趟 `executed_*.py`，逐位元相同。下文 private 行號可直接對應該次執行版本。共用模組行號指本次 checkout，不把它們自動視為歷史所有批次的原碼。

## 2. 先用 FlightRuntime 理解 runtime 的概念

初始化在 [asm2_integrated.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_integrated.py:161)，主更新在 [asm2_integrated.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_integrated.py:299)，直接模擬入口在 [asm2_integrated.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_integrated.py:865)。

**CONFIRMED** `FlightRuntime.__init__` 在一趟任務開始時建立 SensorEstimator、CapabilitySupervisor、ApproachTracker，依 config 選 Guidance 與 PostRecoveryContinuation。它保存 reference、pending_reference、event、hold_position、馬達命令歷史及 phase。這些欄位跨 tick 存活。

C++ 可把它理解為一個 mission object，成員包含 estimator、tracker、planner state 和 shared_ptr<Reference>。`self` 相當於 `this`，`__init__` 相當於 constructor。Python 類別不必先宣告成員型別，因此閱讀時要追蹤每個 `self.xxx` 的建立與賦值。

`receive(packets)` 將具有 delivery time 的感測包加入 pending queue。`update(now, geometry)` 消費已到期包、更新估測器、處理 impact、評估 capability，再依 phase 生成 command。`update` 一次只推進一個控制 tick；它本身沒有持續飛行的 while loop。

`asm2_integrated.run` 擁有 plant、sensor recorder、scorer 和迴圈。它把 packet 交給 runtime，取得 action/motor command，再推進 plant、保存 trace 和評分。這個入口直接設定 `plant.data.ctrl`，所以看到 FlightRuntime 並不等於正在跑 PX4 SITL。

```mermaid
flowchart TD
    A[asm2_integrated.run] --> B[FlightRuntime.__init__]
    A --> C[SensorRecorder packets]
    C --> D[FlightRuntime.receive]
    D --> E[FlightRuntime.update]
    E --> F[SensorEstimator and CapabilitySupervisor]
    E --> G[Guidance and state_conditioned search]
    E --> H[ApproachTracker]
    E --> I[Recovery and PostRecoveryContinuation]
    H --> J[Action and motor command]
    I --> J
    J --> K[Direct native plant stepping]
    K --> C
```

共用 runtime 的 `phase` 是可讀狀態字串。事件恢復、定時恢復與 guidance 分支受 config 控制。下圖概括可用分支，不能當作每趟都會經過所有節點的執行紀錄。

```mermaid
stateDiagram-v2
    [*] --> ALIGNMENT_FLIGHT
    ALIGNMENT_FLIGHT --> GUIDANCE: alignment and valid estimates
    GUIDANCE --> APPROACH: qualified reference adoption
    GUIDANCE --> GUIDANCE_EXIT: qualified exit path
    APPROACH --> SEPARATION: scheduled release or accepted event branch
    SEPARATION --> ATTITUDE_STABILIZATION
    ATTITUDE_STABILIZATION --> VELOCITY_RECOVERY
    VELOCITY_RECOVERY --> POSITION_HOLD
    POSITION_HOLD --> POST_RECOVERY_CONTINUATION: estimated readiness and adoption
```

**UNKNOWN** 這張共用狀態圖不能證明 M19 的接觸事件重新規劃能力。M19 的真實入口如下。

## 3. M19 一趟任務的物件生命週期

入口 [bench.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/bench.py:1279)，建立 controller [bench.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/bench.py:1347)，主迴圈 [bench.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/bench.py:1399)。

**CONFIRMED** `bench.run('path_inverse')` 讀取 registration、preflight 和 budget，檢查 source、binary、CPU affinity 與未使用配額。建立 BenchAircraft、PX4 Runtime、AcquiredState、PathController，後者建立 VectorInverse、FixedTargetLive 和 PrivateContinuation。

`with rt` 啟動並管理 PX4 process 的生命週期，可類比 C++ RAII。離開 context 時呼叫 `__exit__` 清理 process/socket。主迴圈每次先 `rt.step()` 接收 actuator output 並推進物理，再 `rt.receive()` 讀 MAVLink、`acquired.observe()` 保存訊息。啟動階段機體在空中 supported fixture 上等待初始化，解除 support 後開始自由飛行。影片不能作為地面起飛能力證據。

自由飛行每 4 ms 更新 nominal inverse 和 feedback，ODOMETRY 請求頻率 100 Hz，每五個 HIL tick 發一次 CTBR，即 20 ms／50 Hz。中間 tick 保存與使用上次實際發送命令；不能把每筆 computed request 都算成新發送的 MAVLink 命令。

```mermaid
flowchart TD
    B[bench.run] --> R[PX4 Runtime context]
    B --> P[PathController]
    P --> V[VectorInverse persistent state]
    P --> L[FixedTargetLive]
    P --> C[PrivateContinuation]
    R --> S[step and receive]
    S --> A[AcquiredState.observe / get]
    A --> PC[PathController.command]
    PC --> LU[FixedTargetLive.update]
    LU --> ES[entry_screen]
    ES --> Q[fixed_target_query.query]
    Q --> G[minco_terminal.generate]
    G --> T[C4 then C5 construction]
    T --> RE[construct_direct recovery]
    RE --> SC[full screening]
    SC --> AD[pending then adoption]
    PC --> CU[PrivateContinuation.update]
    PC --> N[path.nominal and VectorInverse.command]
    N --> FB[translation and attitude feedback]
    FB --> PK[PX4Adapter.packet]
    PK --> SEND[SET_ATTITUDE_TARGET at 50 Hz]
    SEND --> R
```

## 4. 資料結構與座標

取得狀態 [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:251)，Reference [asm2_contact_control.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_contact_control.py:114)，DeferredReference [minco_terminal.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/minco_terminal.py:153)。

| 資料 | 內容與用途 | C++ 對照 |
|---|---|---|
| VehicleState / projected estimate | 位置、速度、旋轉矩陣、body rate、timestamp、source/epoch | 帶有 provenance 的 struct |
| Observation | vehicle 和 target 的組合 | 兩個 state 的聚合 |
| Reference | trajectory、start、previous、blend、contact_preview，at(t) 回傳 p/v/a/jerk | 軌跡介面與不可變描述物件 |
| DeferredReference | previous 與 motion 依時間分派，保留原參考前綴 | Composite reference |
| PathReference / ReferencePath | 位置至五階導數、nominal attitude/rate/thrust、執行支撐期限 | Reference adapter |
| settings / receipt / result | dict 配置、證據與 gates | configuration/result struct，Python 執行期檢查 keys |
| pending | 尚未採用的時間、candidate、結果 | optional pending transaction |
| RateThrust | FLU body rate 和 collective force N | CTBR command struct |

**CONFIRMED** AcquiredState 經 `Telemetry → vehicle_from_monitor → project` 取得 PX4 ODOMETRY，要求 validity、source identity、clock epoch 和 timestamp semantic 一致。`diag(1,-1,-1)` 將 NED/FRD 軸向轉成 NWU/FLU。這一步只轉軸，不自動建立世界座標原點。

FixedTargetLive.release 另用 `initial_position_nwu_m - state.position` 保存一次 shift，把 PX4 local state 對到登記場景。目標板中心與法向在 FixedTargetLive.__init__ 從場景 scorer 的靜態幾何建立，source 為 REGISTERED_STATIC_MAP。因此當前是「估測機體狀態＋已知靜態目標幾何」。視覺目標定位、相機外參和未知起點的世界註冊尚待驗證。

```mermaid
flowchart LR
    M[MuJoCo physical state] --> S[Synthetic sensors]
    S --> E[PX4 estimator]
    E --> O[MAVLink ODOMETRY]
    O --> A[AcquiredState axis and time checks]
    A --> C[Planner and controller]
    MAP[Registered static plate geometry and fixture transform] --> C
    C --> P[CTBR packet]
    P --> PX[PX4 rate control and allocation]
    PX --> M
    M --> OFF[Saved truth and contact evaluation]
```

讀圖時須保留 synthetic sensor generation 使用物理狀態的事實。現在的光流／測距生成是模型路徑，尚未用渲染影像跑 VIO／綠燈與板面標誌辨識。

## 5. Reference 如何串成完整動作

lead-in 入口 [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:549)，moving-entry [moving_entry.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/moving_entry.py:23)，parent [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:301)，yaw [heading_schedule.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/heading_schedule.py:25)。

**CONFIRMED** PathController.release 取得當下估測狀態，建立 MovingEntryPath。這個物件內含四秒 lead-in 和其後的 PathReference tail，之後會被包成 terminal＋recovery successor，最後再被 continuation successor 替換。

| Reference | 起點與終點來源 | 時間與決策 |
|---|---|---|
| Lead-in | 當下估測 p/v → 相對位移 0.8 m、指定 entry velocity | 固定 4 s |
| Heading to entry | 當下 yaw → 進場方向 yaw | 隨 lead-in 的 4 s 平滑轉向 |
| Heading to plate | entry yaw → world/local X heading 0 | 固定 1.5 s，依賴登記場景軸向 |
| Parent tail | entry p/v → 設定 offset，末速度零 | 0.3 s constant-velocity prefix＋3.6 s motion |
| Terminal | 預測採用時狀態、parent prefix、板面末端條件 | 固定 family 參數，當趟生成及 screening |
| Recovery | 規劃 terminal 的末端導數 → normal/slope offset 位置、零導數 | 碰前建好 scheduled C5 successor |
| Continuation | recovery parent hold → 水平板面切向 4 cm | readiness 後生成，1 s motion＋1 s settling＋2 s hold |

**CONFIRMED** 四秒 entry 是參考設計的時間接縫，程式沒有在那裡等待「實測位置精確等於 entry point」。但後續 query admission 會檢查實測追蹤條件，所以它也不是毫無狀態檢查的定時播放。

M19 先等到 release＋6.004 s，然後在 send tick 執行便宜的 entry_screen，最晚到 release＋7.204 s。此例偏好預測速度 ≤0.1 m/s、tracking slack ≥0.5 mm，且 tracking、box、parent support 通過，才花一次完整 query。每趟最多一個 full query。這解釋了接觸前顯著減速的程式來源；視覺上「停頓」的精確速度極小值仍需逐幀查算，本文不把觀感當測量。

## 6. 從數學到 Python

### 6.1 多項式與平滑階數

C5 線性構造 [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:456)。

**CONFIRMED** 每個 axis 的三段七次曲線共 24 個係數，解 24 條等式。端點各指定 p 至五階導數，共 12 條；兩個內部接縫各匹配六階次，共 12 條。C5 指連續到五階導數，並非「五次多項式」。

對單段 normalized time u=(t−t0)/T，

$$p(t)=\sum_{k=0}^{7}c_k u^k,\qquad p^{(d)}(t)=T^{-d}\sum_{k=d}^{7}\frac{k!}{(k-d)!}c_k u^{k-d}.$$

`np.linalg.solve(A,b)` 是此固定邊界問題的線性解。沒有在這個函式裡搜尋任意 waypoint 或最佳 duration。條件數及端點／接縫殘差會被檢查。

HeadingSchedule 則使用

$$\psi(t)=\psi_0+\Delta\psi(35u^4-84u^5+70u^6-20u^7).$$

`atan2(sin Δψ,cos Δψ)` 取最短 yaw 角差。端點 yaw 一至三階導數為零。MovingEntryPath 同時對 heading 求導，避免只換 yaw 卻沿用不一致的 body rates。

### 6.2 Differential flatness 與 nominal inverse

姿態重建 [moving_entry.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/moving_entry.py:14)，PX4 nominal inverse [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:172)，實際 feedback [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:683)。

**CONFIRMED** 給定 reference 加速度 a 和 heading h，使用推力方向 b3=(a+g)/||a+g||，再用 b2=normalize(b3×h)、b1=b2×b3 建立 R=[b1 b2 b3]。由 R 的時間導數取 body rate，對應 ω=vee(RᵀṘ)。這是 flatness 相關的 reference reconstruction。

本段使用叉積正交基。**UNKNOWN** 僅憑已有 Hopf 理論學習不能把此 M19 實作命名為 Hopf controller；要另有具體 chart、映射與奇異點處理證據。

VectorInverse 的 torque 計算對應

$$\tau=J\dot\omega+\omega\times J\omega.$$

它使用 torque 導數、馬達時間常數、PX4 filter/PID model 反求 nominal rate request。`filter_state`、`integral`、`previous_yaw_target`、`steps` 都跨 tick 保存。若每拍重新建立 inverse，命令歷史就不再相同。

### 6.3 追蹤誤差如何變成 CTBR

M19 PathController.command 計算

$$a_{req}=a_{ref}+g+K_p(p_{ref}-\hat p)+K_v(v_{ref}-\hat v)+b_I.$$

本趟起始 translation gains 為 6、4。b_I 只在相應 opt-in path 啟用；free-flight feedback 與 continuation integral 的配置及歷史分開。

`requested_force` 在這裡的單位是 m/s²，變成 collective force 時才乘 mass。程式從當前旋轉到 desired rotation 的 quaternion 得到姿態修正 `2 * gains * quaternion[:3]`，再加到 nominal inverse 的 body-rate request。scheduled recovery scope 還可加入 rate-error damping。總推力則加上沿當前推力軸投影的修正。

Python 的 `@` 是矩陣乘法，`*` 通常是逐元素乘法。`state.rotation[:, 2]` 是旋轉矩陣第三 column，可對應 Eigen 的 `.col(2)`。`deepcopy(inverse)` 在 forecast/候選比較時保存真實 controller 的歷史；`probe = PathController.__new__(...)` 僅配置診斷物件，略過 constructor，讀這種程式要逐項確認必要欄位已填好。

**CONFIRMED** `approach_feedback.py.requirement` 提出 speed/height/lateral/duration 的受限調整建議。它屬規劃診斷層；M19 每拍的 PD/quaternion tracking 可直接在 PathController.command 找到。檔名的 feedback 並不足以判斷其控制層級。

## 7. Terminal query、adoption 與 authority

entry 與 adoption [fixed_target_live.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_live.py:164)，query [fixed_target_query.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_query.py:77)，共用 search [state_conditioned.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/state_conditioned.py:344)。

**CONFIRMED** M19 query 的 current state 經 parent reference 外推到 apply time。令 ep=p̂−pref(ts)、ev=v̂−vref(ts)，則預測 p(apply)=pref(apply)+ep+(apply−ts)ev，v(apply)=vref(apply)+ev。這是有限外推模型，不是觀測到的未來狀態。

實際生成鏈如下。terminal duration、alignment、collar widths 與 tail fractions 取自 registration。共用 `state_conditioned.search` 可搜尋多個 descriptor，但這趟 private query 沒有呼叫它。

```python
    counts['c3'] += 1
    c3 = minco_terminal.generate(observation, cfg, ctx['geometry'], tracker, parent,
        settings['terminal_duration_s'], 0.)
    counts['c4'] += 1
    c4_ref, _ = c4.construct_reference(c3)
    counts['c5'] += 1
    candidate = c5.construct_reference(c3, 'LOCAL_C5_COLLARS_OF_FRESH_QUERY_C4', collar=dict(
        reference=c4_ref, width_s=settings['collar_width_s'], parent_prefix_s=settings['parent_prefix_s'],
        tail_fractions=settings['tail_fractions']))
    followthrough=ctx['reg'].get('fixed_target_live',{}).get('contact_followthrough_s',0.)
```
隨後 refresh contact preview、construct_direct recovery，再檢查 entry、parent support、physical/family、tracking、parent scene、candidate scene、full inverse rate/motors、first command、recovery envelope/separation/scene 和 30 ms deadline。

**CONFIRMED** query 通過只形成 `pending=(apply,candidate,result)`。真正到 apply 的 send tick，重新驗 source/epoch/freshness、parent digest、candidate identity、tracking、motor history、parent support，並以同一份狀態與 inverse history 比較切換前後命令。rate 與 collective 差都要求 ≤1e−5，adoption 自身也有 30 ms gate。全通過才 `controller.path=local`。

```mermaid
stateDiagram-v2
    [*] --> SupportedInitialization
    SupportedInitialization --> ParentActive: acquired state and release
    ParentActive --> EntryScreen: registered time window
    EntryScreen --> ParentActive: screening rejected within window
    EntryScreen --> Query: screening passed
    EntryScreen --> Stopped: window expired
    Query --> Pending: all private gates passed
    Query --> Stopped: gate or deadline rejected
    Pending --> TerminalRecoveryReference: fresh adoption passed
    Pending --> Stopped: adoption rejected
    TerminalRecoveryReference --> WaitEstimatedHold: scheduled recovery progresses
    WaitEstimatedHold --> ContinuationPending: ready dwell and query passed
    ContinuationPending --> ContinuationActive: fresh adoption passed
    ContinuationActive --> Stopped: support expiry in this case
```

此圖是 M19 flags 和 references 的概念狀態圖；不是程式中具有全部同名 enum 的 state machine。例外會停止 harness，現有拒收結果尚未證明機體執行了可控退出。

**CONFIRMED** Control authority 分三件事看。Python 實際是否採用 reference 由 FixedTargetLive 決定；是否發送命令由 bench 的 cadence 決定；ContactLeaseCapture 保存 receiver snapshot、lease request/ACK/COMMIT 和少量 dispatch witness。它使用相對 now 的登記時間產生協定記錄，不能用這些時間取代 planner 的真實 query/adoption 時刻。

正式 authority gate 保持 false，private eligible 使用明列的物理／時序 gates。這是私有仿真執行範圍，沒有取得真機或共用正式控制權。

## 8. Recovery 和 continuation 的實際做法

恢復構造 [fixed_target_recovery.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_recovery.py:92)，續飛 readiness [fixed_target_continuation.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_continuation.py:82)，續飛 update [fixed_target_continuation.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_continuation.py:128)。

**CONFIRMED** construct_direct 在 query 中取 planned terminal 的末端 p 至五階導數作 head。終點位置用 `head[0] + normal_offset*n + slope_offset*down`，其餘導數設零，再解 C5 曲線與常值 hold。法向脫離、回正與制動可同時發展。這裡沒有根據實測撞擊後速度重新解整條 recovery。

這趟設定 normal offset 0.38 m、slope offset 0.15 m、duration 1.335353558 s。計畫 recovery start 24.258 s、stop 25.593354 s、hold support end 27.193354 s。真實接觸與恢復由 scorer 另外觀察，reference 時間與接觸事件時間不會完全一致。

飛行中 state feedback 仍持續修正命令。因此 scheduled reference 和 closed-loop tracking 可以同時成立。共用 FlightRuntime 的 EventAwareRecovery 是另一條 config 分支，不能把它的能力歸給此趟 M19。

PrivateContinuation.readiness 讀估測姿態、速度、角速度與模型頂點估測離板距離，且要求已到 planned recovery stop。連續滿足 recovery hold 後才生成 successor。query 和 adoption 都重新檢查 command continuity、rate/motor reserve、scene、box、speed、tilt、deadline。active 後用估測 goal error ≤10 mm 累積兩秒完成條件。

**CONFIRMED** 實驗結束還要求 contact monitor 的物理結果。估測器覺得已到目標與真實位置保持通過是兩個判斷。ReferencePath 的 guard 要求 `now + furthest_lead <= execution_horizon_s`，只剩數毫秒支撐時，20 ms 預覽仍可能被拒絕。

```python
    def check_execution_support(self, state_time, now, furthest_lead):
        if (not np.isfinite([state_time,now,furthest_lead]).all() or furthest_lead<0.
                or state_time<self.ancestry_start-1.e-9
                or now+furthest_lead>self.execution_horizon_s+1.e-9):
            raise ValueError('TERMINAL_REFERENCE_SUPPORT_EXPIRED')
```
## 9. Python 與真實 PX4 binary 的接口

[PX4Adapter.packet](/home/shiuhou/Projects/rm27_drones/components/rm27_drone_px4/rm27/autopilot/px4/control.py:14)，[Runtime.step](/home/shiuhou/Projects/rm27_drones/components/rm27_drone_px4/rm27/autopilot/px4/runtime.py:255)，[bench.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/bench.py:1555)。

**CONFIRMED** bench 呼叫 `adapter.packet(RateThrust(requested,force),t)`，沒有傳 rotation 參數。因此 adapter 選 type_mask=128，q 欄位被忽略，FLU rates 轉成 FRD rates，collective N 以 maximum collective 正規化成 thrust。封包經 `set_attitude_target_send` 送進 PX4。M19 的上層姿態 feedback 位於 Python；PX4 接受 body-rate setpoint 後運行 rate controller、control allocation 與 actuator output。

Runtime.step 與 Runtime.advance 將 HIL actuator controls 送回 plant。馬達動態、剛體 dynamics 和接觸 solver 決定下一時刻運動。接觸點速度的幾何關係是 vpoint=vCOM+R(ωbody×rbody)，再對板法向和切平面分解速度。這也是 COM 速度合格仍不足以保證接觸點速度合格的原因。

**UNKNOWN** SITL 的已登記 binary、模型與 sensor assumptions 對 160 g 真機的等效性尚未資格化。ForceMapping 的線性正規化不構成真實電機推力標定。

## 10. 用影片這一趟串起執行時間

**CONFIRMED** 以下來自保存 release.json、replan.json、contact_outcome.json。時間是 simulator clock，非影片播放秒數。

| 時間 s | 記錄事件 | 程式／資料 |
|---:|---|---|
| 16.020 | supported fixture release，建立 moving reference | PathController.release |
| 20.020 | nominal moving entry，實測速度 0.36154 m/s | native_results entry_observation |
| 21.520 | yaw-to-plate reference 的 1.5 s 段結束 | HeadingSchedule |
| 23.044 | PRIVATE_TERMINAL_PLAN | FixedTargetLive.update → query |
| 23.104 | PRIVATE_TERMINAL_ADOPT | fresh gates 通過，替換 path |
| 24.2340 | qualified rear pad 首觸 | contact_outcome.first |
| 24.2580 | scheduled recovery reference 開始 | query recovery receipt |
| 24.2802 | 最後一次保存接觸 | contact_outcome.last_contact_s |
| 24.5758 | 分離通過 | contact_outcome.separation_s |
| 25.3202–26.3202 | 一秒穩定恢復通過 | contact_outcome.recovery |
| 26.604 | continuation query | PrivateContinuation.update |
| 26.664 | continuation adoption | PRIVATE_CONTINUATION_ADOPT |
| 27.688 | continuation motion end | continuation plan |
| 30.684 | reference support 過期停止 | failure／last interval |

**CONFIRMED** 首觸法向速度約 0.054 m/s，切向約 0.135 m/s，姿態誤差 1.582°。全部接觸累積 2.5 ms，最長連續 2.3 ms；首末接觸相隔約46 ms，中間有離板。影片的半速回放不能拿來估計連續接觸時間。

## 11. M19 九案例能力與失敗地圖

**CONFIRMED** 表格由保存 native_results.json 逐列產生。六例 canonical 五個 Q 項 PASS；九例整趟 summary 都 FAIL。canonical Q_complete 的既定映射範圍不能取代另外登記的 continuation／2 s hold。

| 案例 | 實測 entry speed m/s | Contact/recovery | 保存的終止原因 |
|---|---:|---|---|
| angle_-45_speed_0.20 | 0.201717 | PASS | ValueError: TERMINAL_REFERENCE_SUPPORT_EXPIRED |
| angle_-45_speed_0.35 | 0.361541 | PASS | ValueError: TERMINAL_REFERENCE_SUPPORT_EXPIRED |
| angle_-45_speed_0.50 | 0.526383 | 未達成 | ValueError: ENTRY_WINDOW_EXPIRED |
| angle_+00_speed_0.20 | 0.199731 | PASS | ValueError: TERMINAL_REFERENCE_SUPPORT_EXPIRED |
| angle_+00_speed_0.35 | 0.354048 | PASS | ValueError: TERMINAL_REFERENCE_SUPPORT_EXPIRED |
| angle_+00_speed_0.50 | 0.496749 | 未達成 | ValueError: PRIVATE_LIVE_TERMINAL_QUERY_REFUSED |
| angle_+45_speed_0.20 | 0.217010 | PASS | ValueError: TERMINAL_REFERENCE_SUPPORT_EXPIRED |
| angle_+45_speed_0.35 | 0.365477 | 未達成 | RuntimeError: REQUESTED_RATE_BOUND |
| angle_+45_speed_0.50 | 0.518681 | PASS | ValueError: TERMINAL_REFERENCE_SUPPORT_EXPIRED |

**REPORTED** 既有 multidirectional_entry.md 的失敗診斷列出 −45°／0.50 的 61 次 entry screen 未過，最後 tracking slack −9.515 mm；0°／0.50 query 28.02 ms 內完成但 SPEED_TILT_VERTICAL_FORCE 失敗；+45°／0.35 nominal rate peak 5.93849 rad/s，加 feedback 後 request 達 6.01296 rad/s，超過 6 rad/s。這些細項本輪引用原診斷，沒有重算 solver 或飛行。

| 最早可定位層級 | 已知事實 | 下一個問題 |
|---|---|---|
| −45°／0.50 entry readiness | 等待窗口耗盡，tracking reserve 不足 | 父軌跡在可查詢窗口是否交付可用的 p/v/error 組合？ |
| 0°／0.50 terminal feasibility | query 時限通過，物理/family gate 失敗 | 當前末端時間／加速度與入場狀態的限制是哪項先耗盡？ |
| +45°／0.35 command execution | 首觸前 rate bound 拒收 | nominal inverse 留給 feedback 的餘量是否足夠？ |
| 其餘六例 continuation | 已通 contact/recovery，之後 support expiry | 估測目標誤差、actual 誤差、hold dwell 和 reference horizon 如何共同造成未完成？ |

**INFERENCE** 優先拆解六例 continuation 的 saved state/reference/error/dwell，並為三個首觸前失敗建立每拍 gate timeline。Reference expiry 是已確認的停止條件，但尚不足以把六例未完成都歸因於同一個 endpoint 算術錯誤。

**HYPOTHESIS** 將 nominal 與 feedback rate reserve 一起納入規劃，或由當前 state 調整父軌跡減速時程，可能擴展有效入口。需要明確候選與獨立驗證，本文沒有實作或試驗它們。

**UNKNOWN** 任意位置／速度的泛化、拒收後實際安全退出、視覺遺失／延遲下表現、新160 g機體的參數敏感度。六除九只是有限開發格點的結果，不能當任意起點成功機率。

## 12. 按模組學習的讀碼順序

| 程式入口 | 學習重點 |
|---|---|
| [asm2_integrated.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_integrated.py:161) — FlightRuntime | 物件生命週期、sensor queue、phase、pending reference；先認識共用入口 |
| [asm2_contact_control.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_contact_control.py:114) — Reference / ApproachTracker | at(t) 的 p/v/a/j contract，command 與 expected activation |
| [minco_terminal.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/minco_terminal.py:153) — DeferredReference | parent prefix 和 child motion 的時間分派與序列化 |
| [heading_schedule.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/heading_schedule.py:25) — HeadingSchedule | 七次 yaw、C3 端點、heading derivatives |
| [approach_feedback.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/approach_feedback.py:39) — approach_feedback.requirement | 將候選不足轉成有界規劃請求 |
| [state_conditioned.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/state_conditioned.py:344) — state_conditioned.search | 共用 descriptor 搜尋、deadline、候選與拒收 |
| [terminal_selection.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/terminal_selection.py:76) — terminal_selection.sampled_screen | 接觸點速度、姿態、force、rate、幾何約束 |
| [asm2_recoverability.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/asm2_recoverability.py:18) — asm2_recoverability | footprint_reserve 與 native_forecast 是不同成本／證據層 |
| [continuation.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/rm27_non_rl/continuation.py:36) — PostRecoveryContinuation | 共用 eligible/qualify/update，與 private continuation 比較 |

接著依 M19 真實調用次序讀以下 private 檔案。

| 入口 | 學習重點 |
|---|---|
| [bench.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/bench.py:1279) | process、clock、send cadence、資料保存與停止 |
| [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:530) | PathController persistent state 和主 command |
| [moving_entry.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/moving_entry.py:23) | lead-in、tail、heading 組合 |
| [state_path.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/state_path.py:456) | C5 線性方程與物理導數殘差 |
| [fixed_target_live.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_live.py:195) | query timing、pending、adoption |
| [fixed_target_query.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_query.py:77) | 一組新 candidate 的完整建構與資格檢查 |
| [terminal_c5.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/terminal_c5.py:632) | refresh_preview 的接觸幾何與 tracker demand |
| [fixed_target_recovery.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_recovery.py:92) | 碰前建立的 scheduled recovery |
| [fixed_target_continuation.py](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/runner/fixed_target_continuation.py:128) | 估測 readiness、續飛採用與 hold |

每個模組先寫下輸入單位與座標，再找誰建立物件、誰每拍呼叫、誰改成員。最後拿同一時刻的 command/reference/telemetry 對照公式。`dataclasses.replace` 類似複製 struct 後改欄位；它通常是淺複製。`deepcopy` 才複製巢狀狀態。`getattr/hasattr` 類似可選介面能力探測；不能因同名方法就推定相同狀態語義。

適合第一個手算練習是從 commands.jsonl.gz 取一筆 attitude_feedback，檢查 current_reference_pvaj、original_vehicle、position_error_m 和 correction_flu_rad_s。另一個練習是在 PRIVATE_TERMINAL_ADOPT 比較兩個 counterfactual 的 first-command 差。這些可由保存資料進行，無須啟動物理。

## 13. 共用與 private 的工程邊界

**CONFIRMED** 可重用的資料結構、場景檢查與共用 planner 位於 rm27_non_rl/。M19 的命令 inverse、query 排程、moving-entry 組合及 scheduled recovery 接線仍在 ignored private runner。`.agents/runs` 裡的執行快照是證據，不等於已正式整合的 component API。

**INFERENCE** 後續整合應先為 PathController.command、FixedTargetLive 的 source/history/adoption 邊界定義與共用 runtime 的等價條件，避免把不同 command semantics 合併成同一條接口。優先保留已驗證的 reference derivatives、heading consistency 和 source receipts。是否移入共用 component，要用真實 callers 與最小回歸決定。

**HYPOTHESIS** 新機體質量、慣量、motor tau、推力正規化或 filter/PID 差異會影響 VectorInverse 和 reserve。160 g 機體辨識可以與 saved-data 控制分析並行準備；數值應由飛行數據 owner 的量測交付。視覺接入還要處理 target relative pose 和 frame registration，僅替換 ODOMETRY 名稱不會完成視覺閉環。

本次 roadmap 建議保持討論身份。沒有變更活動 PLAN 的研究範圍、實驗配額、scorer 或正式接口。

## 14. 證據入口與查核方法

- [AGENTS.md](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/AGENTS.md)
- [SPEC.md](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/docs/SPEC.md)
- [DESIGN.md](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/docs/DESIGN.md)
- [plan_asm2_autonomous_handover_01.md](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/plans/plan_asm2_autonomous_handover_01.md)
- [native_results.json](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/native_results.json)
- [executed_registration.json](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/path_inverse/executed_registration.json)
- [release.json](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/path_inverse/release.json)
- [replan.json](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/path_inverse/replan.json)
- [contact_outcome.json](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/path_inverse/contact_outcome.json)
- [contact_lease_phase_history.json](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/m19_multidirection_01/angle_-45_speed_0.35/path_inverse/contact_lease_phase_history.json)
- [multidirectional_entry.md](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/docs/notes/multidirectional_entry.md)

**CONFIRMED** executed source 與 runner 的本輪比對如下。SHA-256 對應保存 executed 檔案。

| 模組 | 比對 | SHA-256 |
|---|---|---|
| bench.py | 相同 | `044aef6369f64e1e30d5cb56f35366731cc7c31006316a457e41cc133a1ba238` |
| state_path.py | 相同 | `430ced5821360066a9bfc3f40dd3af98a1fcc5925aea075708f2a3ee997cdc10` |
| fixed_target_live.py | 相同 | `616e60e7a2dd6c09fb9fd0e218cb600aecf86a7aed86c94f1a37386fbce39cb1` |
| fixed_target_query.py | 相同 | `0bd9ec5adb2c4a731a04065ef06755ce4bdf22353d9fd066535035e9f9cce7e3` |
| fixed_target_recovery.py | 相同 | `c2b58764debbb4f9fba5fcda76f8f952507f658e2d0149385a104f824fbc2410` |
| fixed_target_continuation.py | 相同 | `12cbec0037c69b3c33460157cccb4047a36b774d4e53f6bcfd62d43f44c4b184` |
| moving_entry.py | 相同 | `b9e1259e18a10a0416345f8496c79d89f73540635718ded0be13898308979bf1` |
| terminal_c5.py | 相同 | `e02f37af8b9ac5d68658a27fba7dfbc7712e2ff0b41aa8d5d737fe93117bd61f` |

**UNKNOWN** 其他未逐檔比較的歷史 sources 不在此一致性聲明內。本文件中的 Mermaid 經文字結構核對，尚未在本輪用圖形渲染器驗證。
