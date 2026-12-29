# RM27 integrated development contract

工作站 T28 直接調用組件，T29 回放錄製資料。以下交換契約依具體入口適用。請先查[實際資料流](../.agents/docs/DESIGN.md)與[版本表](REPOSITORY_MAP.md)。

## Shared technical contracts — frozen draft and scoped implementation

The main repository owns the [six shared technical contract drafts](../.agents/docs/contracts/README.md)
for State, Dynamics, Geometry, Control, Evaluation and Feasibility. The reviewed
`0.1.0-draft / PROPOSED` documents and Phase 2 schemas remain frozen.
[D1–D4](../.agents/docs/contracts/PHASE3D_DECISIONS.md) are ACCEPTED; approved
[Phase 4 offline adapters](../.agents/docs/PHASE4_OFFLINE.md) and
[G0](../.agents/docs/G0_HANDOVER.md) have scoped implementation evidence.
Existing source locks and experiment gates remain in force. The Phase 1.1 index
is its historical review record, not a claim that Phase 2 is still unapproved.
Current milestones are in the [ROADMAP](../.agents/docs/ROADMAP.md).

## RM27 Non-RL and shared simulation — 2026-11-13

The traditional research line is formally **RM27 Non-RL**. Current ownership:

| Component | Responsibility | Version ownership |
|---|---|---|
| `components/rm27_non_rl/` | Traditional ASM2 planning, guidance, state estimation and recovery | Parent-owned local component; no independent remote, repository or branch assigned |
| `components/rm27_sim/` | Shared native physics, scene composition, synthetic sensing, native scoring and replay | Existing `shiuhou/rm27_sim` repository, relocated locally |
| `components/rm27_RL/` | RL training and evaluation | Existing RL repository and frozen checkpoints unchanged |

Non-RL consumes shared simulation interfaces; shared simulation must not import
Non-RL or RL algorithms. The authoritative native scorer and physics remain in
Sim, independent of the evaluated policy or planner. Estimation algorithms and
recovery decisions belong to Non-RL; synthetic measurement generation belongs to
Sim. A layout migration does not qualify new sensing, contact or recovery results.

`components/rm_uav_mujoco` remains a compatibility symlink to `rm27_sim` for
immutable historical evidence, RL configuration and source-lock paths. Preserve
the contents and identities of historical interface locks and accepted profiles;
do not rewrite their paths or hashes to present a new interface qualification.
Existing source-locked root adapters retain their behavior. Historical path names
below remain reproduction references, not current implementation ownership.

R3.1–R3.2 is a historical local baseline. Current N1 work consumes G0 snapshots
and uses separately scoped navigation, terminal screening and native-adoption
evidence; the [Non-RL ROADMAP](../components/rm27_non_rl/.agents/docs/ROADMAP.md)
and owning activity plan identify completed runs and exhausted budgets. N1-A
non-contact handover PASS does not establish N1-B qualified contact or complete
recovery. VIO, hardware and any new experiment retain their own admission gates.

<a id="onboard-non-rl-cooperation"></a>
## Onboard ↔ Non-RL 協作入口

文件對照日期：2026-12-10。本節集中「去哪裡找、誰擁有、怎樣接」，不另立 runtime 或任務計畫。
需求與驗收仍在兩邊 SPEC，進度由各自 ROADMAP／活動計畫維護；引用過往結果不表示此次重新驗證。

### 先讀對方哪些內容

| 閱讀者 | 最短閱讀路徑 | 需要理解的內容 |
|---|---|---|
| Non-RL 開發者 | [Onboard 任務索引](../onboard/MISSIONS.md) → [DESIGN](../onboard/.agents/docs/DESIGN.md) → [ROADMAP](../onboard/.agents/docs/ROADMAP.md) | 起飛／前進／返回／降落、實際發送控制量、前饋、接管及結果語意；不要把 `DONE` 當成任務成功 |
| Onboard 開發者 | [Non-RL README](../components/rm27_non_rl/README.md) → [DESIGN](../components/rm27_non_rl/.agents/docs/DESIGN.md) → [ROADMAP](../components/rm27_non_rl/.agents/docs/ROADMAP.md) → [O13](../components/rm27_non_rl/docs/notes/o13_free_flight_tracking_replay.md) | 規劃／引導／估測／接觸恢復的所有權、候選是否預設啟用、實際輸出量與未通過項 |
| 整合與評價者 | [六份契約](../.agents/docs/contracts/README.md) → [G0](../.agents/docs/G0_HANDOVER.md) → 下表現有接線 | frame／clock／epoch、來源身份、權限及來源可追溯性；物理與算法評價仍由 owning component 負責 |

### 已有程式與可復用範圍

| 現有入口 | 方向與用途 | 可直接使用的範圍／限制 |
|---|---|---|
| [MissionSteps / Hold / MoveTo](../onboard/python/mission_steps.py) | Onboard 純位置任務決策，可供 Non-RL 離線比較動作順序 | 標準庫、無串口副作用；輸入本地 NED 位置與秒，輸出位置目標／降落決策。不是動力學控制器，不提供接觸控制或完整 G0 Snapshot |
| [simple_hover](../onboard/python/simple_hover.py) | 板端任務生命週期與 MAVLink adapter | 四配方共用核心；PX4 位置／速度前饋、接管、LAND；不可把 Non-RL 的推力或馬達輸出直接塞入此位置接口 |
| [vehicle_from_monitor](../onboard/python/runtime_adapters.py) → [adapt_px4_state](../rm27_exchange/px4_handover.py) | Onboard 取得狀態 → 共用估測／交接邊界 | 接線已存在；需原始取得時間、TIMESYNC proof、來源／模型身份、frame／clock／epoch、COM／FRD 等明示註冊。轉換本身不授予控制權 |
| [reference_tracking](../onboard/python/reference_tracking.py) → [reference_codec](../components/rm27_non_rl/rm27_non_rl/reference_codec.py)、[ApproachTracker](../components/rm27_non_rl/rm27_non_rl/asm2_contact_control.py) | Onboard 已調用 Non-RL 保存參考與追蹤器 | `load_candidate` / `SavedReferenceTracker` 保留來源 hash、模型與時間身份。候選原始資料可能不在工作樹；缺失時不能補造 |
| [ReferenceMission](../onboard/python/reference_mission.py) | 經既有 first_flight 生命週期測保存參考 | 明示 loopback SITL 候選，與 simple_hover 是不同控制鏈；不是已部署的接觸／恢復任務 |
| [NonRLHandoverGate](../rm27_exchange/non_rl_navigation.py)、[HandoverProtocol](../rm27_exchange/handover.py) | 總倉協調 Non-RL 接納、前任退出與交接 | 依具名 registration/scope；非接觸、私有接觸仿真及硬體權限不能互換 |
| [contact_lease_runtime](../components/rm27_non_rl/rm27_non_rl/contact_lease_runtime.py) | Non-RL receiver-owned 記錄／快照／lease witness | 私有仿真交接記錄，不是機載起飛或馬達控制入口 |

簡單動作可以共用，控制器不強行合併。Non-RL 擁有規劃／引導／估測／接觸恢復算法；
Onboard 擁有板端生命週期與通信；`rm27_exchange` 擁有跨邊界適配；Sim 擁有物理、感測生成與獨立評價。
Non-RL 不為方便而複製 MAVLink 啟動器；Onboard 不複製 ApproachTracker 或 Non-RL 參考解碼器。
Sim 不反向依賴上述任務算法。

### 進度與證據對照

| 工作線 | 本次可讀到的狀態 | 不可推導的結論 |
|---|---|---|
| Onboard 簡化任務 | 上一輪本地驗證記錄 81 PASS：四配方、終態、應變返航不算成功、前饋等；此次只核對源碼／文件，未重跑測試。見 [任務索引](../onboard/MISSIONS.md) | 未部署本輪重構；此前 roundtrip/green SIH summary 均 false，不能宣稱往返或綠燈真機合格 |
| Non-RL O5／O11／O13 | [component export](../components/rm27_non_rl/handoff_to_chatgpt.md) 記錄 O5 scoped private complete-action、O11 wrong-surface FAIL；O13 是預設關閉的自由飛行回饋與 zero-physics replay | O13 尚無 native 改善證據；不能把約束內的輸出差異說成真實追蹤誤差改善，或搬其增益上實機 |
| 跨線接線 | 已有狀態 adapter、保存參考 tracker、交接協議，源碼入口見上表 | simple_hover 目前沒有調用 Non-RL 控制器；新 MissionSteps 不是完整接觸／恢復／重獲流程 |

Non-RL 的 ignored 活動計畫 `components/rm27_non_rl/.agents/plans/plan_asm2_autonomous_handover_01.md`
在本工作樹缺失；此處只引用現存正式文件及 component export，不聲稱掌握其他工作樹的最新預算或活動狀態。
兩邊都缺乏已資格化的真實視覺觀測接線；在校準、時間與來源完整前不能以地圖或仿真真值補齊。

### 想互相調用時怎樣開始

1. 先選上表已有接口；簡單動作、保存參考、狀態交接、控制權交接是不同層級。
2. 固定 caller/callee 版本與輸入資料。位置用 m、時間用 s；NED/FRD、四元數順序、COM／感測器原點與時鐘要依對應契約明示。普通 tuple/JSON 不能自行升格成合格狀態。
3. 先在 owning tests 檢查純函數／記錄回放，再安排對應的物理或平台測試。通過下方軟體檢查不授權起飛，也不改變已有 native 實驗分配。
4. 有效修正留在擁有者的模組；只在 `rm27_exchange` 加必要適配，不為新任務各複製一套 runtime。

從總倉根目錄可選擇相關軟體檢查（本次文件更新未執行）：

```bash
# 純位置任務與板端 mock 生命週期
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/onboard/test_mission_steps.py tests/onboard/test_simple_hover.py -q
# 保存參考與跨元件協議；候選資料／Sim 依賴須存在，缺失不當作成功
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/onboard/test_reference_mission.py tests/contracts/test_handover_protocol.py tests/contracts/test_contact_lease_runtime.py -q
```

### 每次交付應同步什麼

- owning SPEC／DESIGN：只寫已採納的接口或行為；不要將建議寫成已完成。
- owning ROADMAP：結果、驗證層級、來源／版本與未解問題；另一邊只放連結和接入影響，不複製完整試驗史。
- 總倉 [report.md](../report.md)：跨線快照；本節維持可調用接口與導航。新來源或依賴改變時，核對受影響 consumer。
- 總倉 [ChatGPT export](../handoff_to_chatgpt.md) 與 [Non-RL export](../components/rm27_non_rl/handoff_to_chatgpt.md) 各自維護。跨線文件更新不覆寫另一個活動任務的實驗紀錄、唯一計畫或預算。

## Platform decision — 2026-11-11

**RK3576 is the only active RM27 onboard platform. M3C will not be used.**
This user decision replaces the former M3C/RK3576 parallel research plan across
all RM27 repositories. New hardware selection, onboard development, deployment
and platform acceptance target RK3576. Host and simulation workflows remain
available for development and verification.

M3C hardware, SDK-dependent deployment, and platform-specific VIO and Tracking
research are retired from the active roadmap. Retain their source revisions,
recordings, calibration, failures, documentation and reproduction paths as
historical references. Software reused on RK3576 keeps its provenance and
requires evidence on RK3576; M3C measurements do not qualify it. The existing
RK3576 Onboard P1 detector was a Linux build from the historical M3C Tracking
source and did not run on an M3C board. Current detector ownership is
`components/rm27_tracking_rk3576/detector/`; the original P1 source identity and
acceptance scope remain historical evidence.

User clarification, 2026-11-23: M3C, MaixCAM2/MaixCDK and AXMODEL
platform-specific source, SDKs, models, deployment commands, calibration and
results are historical material. Later updates from that upstream do not
become an active RM27 work item or a dependency to wait for. Preserve original
paths and evidence; see the [historical inventory](LEGACY_COMPONENTS.md).
The RK3576-owned portable Linux detector and its verified interfaces remain
current code with historical provenance; this classification changes no
runtime, frozen source lock or acceptance result.

## Research positioning

User clarification, 2026-11-12. RM27 is a robotics and autonomous-systems
research project covering UAV visual perception and autonomous flight simulation,
including visual odometry, VIO, object detection and tracking, visual servoing,
motion planning and reinforcement learning. This project is strictly focused on
civil and academic robotics, autonomous flight, and aerial physical interaction.
Competition scene layouts provide simulation benchmark context; the research
objectives are defined here.

In this project, "target contact plate" (legacy asset key: `armor_surface`)
names the designated contact surface. "Impact" or "collision" in task
descriptions refers to the UAV making contact with that surface at a prescribed
relative attitude, followed by separation and recovery of flight and state
estimation. Document the actual contact geometry,
velocity, forces and outcomes when available, with assumptions and unknowns
identified. Research terminology alone establishes neither physical safety nor
successful validation. Experiment permissions, hardware limits and evidence
requirements remain governed by the applicable task and engineering documents.

### Current research terminology — 2026-11-13

Use the following functional names in new research prose and current task
descriptions. The user identifies these objects as research props for measuring
controlled contact and recovery.

| Historical asset/code key | Current prose name | Meaning in this research |
|---|---|---|
| `base` | 接觸試驗台 / contact-test structure | Scene structure supporting the contact plate and visual marker |
| `hit_module` | 接觸判定模組 / contact-evaluation module | Evaluates contact events and success/failure criteria; native simulation scoring is not evidence of an installed hardware sensor |
| `armor_plate` | 目標接觸板 / target contact plate (接觸面) | Designated physical surface for underside contact |
| 綠燈 / guidance lamp | 綠色視覺標記 / green visual marker | Localization cue; not the contact surface |
| 撞擊任務 / impact mission | 指定姿態接觸與恢復試驗 / prescribed-attitude contact and recovery trial | Approach, physical contact, separation and stable-flight recovery |

Record actual contact velocity, force/impulse, contact pairs and outcomes. Keep
unintended collisions and forbidden contacts explicit; "contact" does not turn
a failed collision into a qualified result. Low energy is an experiment condition
to document and evaluate, not a consequence of the chosen name.

This is a prose terminology change, not an asset or API migration. Preserve
`base`, `armor`, `impact` identifiers, file paths, original rulebook quotations,
asset provenance and frozen result files so that existing evidence remains
reproducible. Attribute historical competition terminology when discussing its
source; use the functional terms above for the current research task.

## Current season direction — user PDF, 2026-10-30

The user-designated research source is **RM27 无人机组开发文档 (2).pdf**,
SHA-256 `d4526f85248623ada0a7c64e120184c8b6838dae215593ea034ee6e8825c437e`.
Within the research positioning above, the current contact-task goal is for a UAV
to identify the target object (historically named the armor plate) through
vision, approach it and make controlled contact with the designated underside pad
at a prescribed attitude relative to the plate. After contact, the UAV separates,
recovers stable flight and state estimation, and visually reacquires the plate for
another contact in the same sortie. The green light is a visual landmark. The
registered target contact plate is the contact surface. The onboard platform is RK3576,
with forward/downward cameras as the intended configuration. Current user-selected
flight hardware, received logs and remaining camera/IMU/carrier/calibration
unknowns are recorded in [REAL_HARDWARE](REAL_HARDWARE.md). PX4 has separate
packet, PC SITL and historical flight-log evidence; none qualifies the complete
RK3576 estimation/control chain or final camera installation.

Return-to-dock precision landing, automatic replenishment, full-field online mapping
without demonstrated task benefit, moving-target interception and simultaneous
multi-vehicle cooperation are not current mandatory deliverables. Historical
implementations and results remain valid only for their original configurations.
VIO supplies continuous estimates; SLAM/relocalization studies task recovery and
map-assisted search. Traditional/RL allocation remains open. Normal contact recovery
has priority over extreme failure recovery. Algorithms and hardware experiments
are scheduled separately by the user.

This section supersedes conflicting current-direction wording below; dated
experiments describe their own historical scope, not new platform qualification.

Vision-based acceptance requires the controller to use a valid plate-relative
estimate derived from vision. Record the observation source and score contact,
separation and recovery independently. Ground-truth-assisted and synthetic-estimate
simulations are separate engineering baselines. A light or bearing observation
alone does not establish the plate pose.

Current development field selection is `configs/field.json` (verified RMUC2027
moving-base runtime bundle), with `configs/scene_v2.json` as the default scene.
The target holds center unless commanded. Historical scenes, replay hashes,
frozen G1 and existing training runs retain their original maps. Scene loading
and unpowered settling do not qualify routes, SITL flight or visual guidance
on the new terrain. See the simulator README for current entry points.

## Historical accepted objective (2026-09-12; retained baseline)

Develop inside this root project with a unified entry point, while retaining
independently versioned simulator and third-party repositories. First establish
one vehicle's repeatable complete mission under the gates in
[MILESTONES.md](MILESTONES.md), then expand quantity. Existing four parked
proxies remain available; multi-controller scheduling is deferred.
The selected vehicle takes off, contacts the
intended blue armor below the green dart-guidance lamp, stabilizes after the
impact, returns to its assigned slot, lands and disarms before the next vehicle
is released. A failed sortie stops the sequence. The green round light is a
localization marker, not the contact target. Moving-dart interception is a later
research objective, not this gate.

User-provided references: `data/references/images/base.jpg`, `simtohit.mp4` (29 s), the September 9
RM2027 preliminary rules PDF, `data/references/cad_raw/base2.STEP` and
`data/references/cad_raw/dock.STEP`. No inference of successful physical interception is made
from the reference video. Its frames have been sampled for context only.

## Component ownership

The PDF-aligned responsibilities are:

| Component | Current responsibility | 2026-10-30 interface profile / separate boundary |
|---|---|---|
| rm27_drones | System goals, shared contracts, compatible versions and acceptance | Coordinator, source/config locks, owned target adapter and reconstruction |
| rm27_sim | Shared Physics, scenes, simulation execution and sensor sources | Native state serializer and CTBR motor mapping; no physical flight |
| rm27_non_rl | Traditional ASM2 planning, guidance, estimation and recovery; parent-owned local component | Not a new worker in the frozen accepted interface profile |
| rm27_RL | Observations/actions, policy learning and independent evaluation | Existing Contact observation/action conversion and untrained inference |
| rm27_drone_px4 | Firmware-facing estimation/control interfaces | Native ODOMETRY/CTBR packet conversion; no firmware execution |
| rm27_vio | Continuous camera–IMU estimation, timing and calibration | Native localization serialization; no backend/data promotion |
| rm27_slam | Local maps, relocalization and map-assisted reacquisition | Native localization/scale/epoch serialization; no map recovery claim |
| rm_mjcf | Versioned assets, frames and parameter provenance | Hash/frame/source audit only; old Ver2 remains separate from new platform |
| rm27_tracking_rk3576 | Image acquisition, preprocessing, timestamp provenance, recording, replay and the Linux green-marker detector/tracker for RK3576 research | Provides RGB pixel observations through `detector/`; Python imports remain `rm27_tracking`. Separate from the accepted six-worker profile |
| rm27_tracking_m3c | Historical source and reproduction checkout at `rm27/perception/vision/rm27_tracking_m3c/`; no active M3C platform work | Retains the `blademaster679/maixcam2_dart_vision` upstream and source provenance of the existing P1 Linux detector |

Carrier/power integration and dock launch authorization/presence/departure interfaces
are coordinated by the parent; their hardware implementation is separately assigned
by the user. The following implementation-layout notes retain legacy adapters.


`components/rm27_sim/packages/physics/` owns the reusable
`rm27-contact-physics` package (MuJoCo/NumPy/SciPy only). `components/rm27_RL/`
consumes it and owns training environments, rewards, policies and RL Docker.
`components/rm27_sim/rm27_sim/` owns shared simulation execution, scene
composition, synthetic sensing, SITL interfaces and viewers, independent of
Non-RL/parent/RL algorithms. `components/rm27_non_rl/` owns the traditional
ASM2 planning, guidance, estimation and recovery research.
Root `rm27/` retains compatibility adapters and non-simulation integration. Historical
root mission physics remains frozen until an explicitly verified consumer
migration; the package relocation alone does not replace those algorithms.


Simulation composition, asset audit and mission runtime live in `rm27_sim`
inside the simulator component. Old root imports delegate to that implementation.
`configs/` owns selected assets and placements. `artifacts/` contains generated,
ignored run outputs. Source CAD remains external to generated models.
`components/rm_mjcf/` is the runtime asset repository. The canonical local native
verification aircraft is ASM2 v1.0.0 (142 g), with D1 hash-pinned geometry/profile
identity in the [shared catalog](../data/shared_aircraft/README.md). Ver2 (150 g)
and older aircraft remain explicit historical configurations. Model conversion
and checks live in Sim; a common name does not establish geometry equivalence.

`rm27/autopilot/baselines/mujoco_uav_ardupilot/` supplies the verified G1 bridge
and regression baseline. `rm27/simulation/field/rmuc2026_battlefield_mjcf/`
supplies historical field geometry. Current field selection uses `configs/field.json`.
`research/astra/` remains an independent observation-only research package.
Current sensing belongs to VIO/SLAM/RK3576 Tracking, with system runtime in
`onboard/`. `rm27/perception/` retains target/guidance adapters, synthetic
producers and historical integrations. The old `maixcam2_dart/` and
`visual_guidance/` names are migration provenance, not current entry points.
ArduPilot remains an external dependency for its historical SITL studies.

This organization was selected over merging all repositories (unnecessary
history and ownership changes) or continuing separate ad-hoc launch scripts
(no shared scene, asset or mission contract).

## Coordinates and replaceable assets

Shared State/Control exchange uses registered NED/FRD, SI units and Hamilton
`[w,x,y,z]`. Native world origins, headings and clocks must be registered explicitly;
unknown/stale mappings block control use. See [D3](../.agents/docs/contracts/PHASE3D_DECISIONS.md#d3--frame-and-clock-registry)
and [Phase 4](../.agents/docs/PHASE4_OFFLINE.md). Native MuJoCo scenes use +Z up;
the historical bridge interprets its own registered world as NWU. This is not
a universal mapping for all sources. In the dock baseline, CAD uses mm and +Y up; map CAD
`(X,Y,Z)` to local dock `(X,-Z,Y)/1000`. Dock origin is bottom center.
Placement is computed from the named platform collision top surface and its
orientation, not from a repeated hard-coded world coordinate. Default red H
platform is an integration choice; it is configurable, not a rules assertion.

Slot centers are at local `(±0.07375, ±0.07375, 0.16)` m. Numbering is
lexicographic X then Y, independent of any team-specific meaning of "front".
Each cavity is 142.5 × 142.5 × 40 mm. Yaw and team platform are configurable.

Every future base adapter must expose `base_frame`, `marker_center`,
`armor_center`, `armor_normal`, and an actual armor collision region. Photograph
colors identify user intent but cannot supply metric coordinates. Target
geometry and contact surface must be audited from STEP before flight.

## Vehicle provenance

Current canonical verification identity is ASM2 v1.0.0 / proxy v0.1.0 (142 g),
as specified by D1. Real 142 g configuration, earlier 132.6 g system-identification
logs, and the historical Ver2 model are separate evidence sources; consult
[REAL_HARDWARE](REAL_HARDWARE.md) and the aircraft-model catalog. Matching mass
does not qualify inertia, actuators, geometry or sensor calibration.

Historical Ver2 aircraft (2026-10-13): user-reported **150 g including battery**,
Ver2 CAD envelope approximately 114 × 114 × 45 mm, selected `jiangbao5.0／5-2`
and added 30 × 65 × 5 mm top core board. `configs/drone_v2.json` and
`configs/scene_v2.json` select it explicitly. The runtime dynamic/visual entries
in `components/rm_mjcf/rm27_drone_mjcf/` have been replaced; prior entries remain in `legacy_v1/`.
COM, inertia, propulsion and contact parameters remain engineering estimates.
See [Ver2 model validation](DRONE_V2_SIMULATION.md); no historical mission result
is transferred to this vehicle. The paragraphs below describe the retained
180 g research proxy used by existing `configs/drone.json` experiments.

The earlier user inventory reported 1103 9600KV motors, 2-inch propellers, approximately 180 g mass;
120 × 120 mm temporary outer footprint is authorized. The integration proxy
uses four 50.8 mm propeller disks, centers `(±30, ±30)` mm and a 120 mm guard
rail envelope. It is a replaceable geometric/mass model, not calibrated hardware.
The rail cage does not establish the rulebook's full-enclosure requirement.

Inertia is estimated from a 40 × 30 × 20 mm central box plus four 8 g motor
point masses. Central mass includes all other vehicle mass as an approximation.
Thrust/weight 2.5, 40 ms motor lag and yaw torque coefficient 0.018 are explicit
engineering assumptions. Voltage, battery, actual thrust, inertia and controller
gains have not been measured. No G1 flight success transfers to this new plant.

G1's 1 kg vehicle has ~436 mm propeller width. Existing M4-A propellers span
~146.9 mm, despite its 120 mm *diagonal motor spacing*. Neither fits a 142.5 mm
slot as-is. New vehicle static clearance is 11.25 mm per side; this does not
establish return-to-slot accuracy or propeller-wall aerodynamic behavior.

The user-selected flight stack is MicoAir743v2-AIO-35A, PX4 v1.17.0 and
MTF-02P optical flow/range. GNSS and compass are excluded from current navigation
(user clarification 2026-10-31); the old M10G-5883 entry is historical. Real ULogs
and parameter exports have been received, but exact installed build, matching
configuration, mounting and calibration still require evidence. The named 142 g
PC optical-flow/range SITL result is documented in [Onboard ROADMAP](../onboard/.agents/docs/ROADMAP.md);
its provisional numerical sensors are not calibrated physical MTF-02P inputs.
See [REAL_HARDWARE](REAL_HARDWARE.md) for current provenance and remaining gates.

The RM2027 preliminary mass-size relation gives a maximum dimension of about
116.3 mm at 180 g. The current 120 mm proxy is therefore a useful simulation
envelope but is not provisionally rule-compliant at that mass. At 120 mm, the
same preliminary formula gives 175.5 g. Actual ready-to-fly mass and maximum
dimension must be measured, and the formal rules supersede this preview.

## Historical round-trip mission interface and acceptance stages

One shared MuJoCo model must ultimately contain all four physical vehicles.
Each ArduPilot instance needs unique ports, state, actuator mapping and origin.
Only the coordinator advances physics once all required motor inputs are
available. Four independent world simulations do not constitute this mission.

Per-sortie states: PARKED → TAKEOFF → HOLD → APPROACH → IMPACT_RUN →
VALID_IMPACT → RECOVER → RETREAT → RETURN → LAND → DISARM → COMPLETE. Any
timeout, wrong surface, unsafe attitude, unrecovered post-impact motion or
communication fault transitions to FAILED and blocks the next launch. Success
required actual contact with the designated plate, controlled post-contact flight,
then a stable landing in the assigned slot and disarmed telemetry. Proximity,
a geometric touch and teleporting the vehicle back do not count.

The historical high-speed hypothesis was separate from the low-speed gate used
in that baseline. RMUC 2026 armor documentation gives greater than
10 m/s as the 42 mm projectile detection threshold, while the RM2027 preview
says aerial-robot impact causes projectile damage but does not define its speed
or classification. The 2026 projectile threshold is retained as rulebook
context and does not set an acceptance value for the current contact study.

Acceptance stages and batch criteria are maintained in
[MILESTONES.md](MILESTONES.md): S0 repeatability, S1 contact measurement,
S2 recovery, S3 sensor-only navigation, S4 visual return, S5 complete single
mission reliability, then S6 quantity expansion. S2 may use truth to isolate
physics; S5 must join recovery and sensor/vision guidance in the same system.
Separate demonstrations cannot be combined into a full-mission pass.

## Historical G1 / dock baselines and status

The following results retain their original dock/G1 scope. Current ASM2, G0, N1
and onboard milestones are maintained in the [ROADMAP](../.agents/docs/ROADMAP.md).

Frozen G1 commit: `2369d7d207818160e2d140b16118a53f99491b66`, field `dcf1202`.
Current development field: `67c13270e213cf3f69da2619e349eed273432330`.
These are different environments. Restore/pin the old field in a separate
checkout for old-baseline reproduction; do not label a new-field test as the
original G1 run. New geometry invalidates previous corridor assumptions.

Implemented: root scene config, dock CAD conversion and geometric checks,
static field placement, four physical vehicle proxies, scene viewer command,
and a separate visual-only base STEP preview (see [base audit](BASE_AUDIT.md)).
The [single-vehicle flight gate](MICRO_FLIGHT.md) passed twice with real
ArduPilot SITL: 0.6 m takeoff, ten-second hover, 0.12 m offset, return to slot 1,
physical landing and automatic disarm. All four bodies share one world; the
other three retain zero motor input. Precision return uses simulation truth
and an external position loop. This validates the bounded dock maneuver only.

The separate [staging-route experiment](CORRIDOR_REPORT.md) has now completed
two truth-assisted SITL transits to a point 0.6 m outside the provisional armor
and back to the assigned slot. The final contact segment and recovery are not
part of those runs. Static surface clearance does not certify real geometry.

Those dock runs did not implement base collision/semantic integration, a
base-contact sortie, four-controller coordination, camera perception, interception
or charging. Later contact, perception and independent interception studies have
separate evidence and do not retroactively complete the G1/dock mission.
The `build-dock` output describes its static scene; flight
evidence is generated separately by `python -m rm27 micro-flight`.

## Historical vision hardware selection

The former provisional onboard vision stack was Sipeed M3C 自研視覺核心板
with OS04A10. The historical camera/recognition implementation is retained in
`rm27/perception/vision/rm27_tracking_m3c/`; the old `maixcam2_dart`
checkout is source history only.
See [REAL_HARDWARE.md](REAL_HARDWARE.md#historical-m3c-onboard-vision-selection) for the
OS04D10 reference-baseline distinction and calibration/transport unknowns.
This historical selection does not define a current hardware or acceptance gate.

## Cross-repository interface acceptance

The 2026-10-30 user-authorized batch was `SYNTHETIC_INTERFACE_ONLY`.
This section preserves its commands, source locks and acceptance scope; later
Phase 4/G0/N1/onboard work does not inherit or replace that qualification.
The root `rm27_exchange` package is the offline coordinator, separate from the
legacy `rm27.integration` compatibility redirect. Each component runs its own
`python -m interface_worker` in its own cwd/interpreter. The owned target worker
lives at the root. Workers never import another repository's `rm27` namespace.
Sim's Physics package remains independent of RL and the parent implementation.

### Contract and ownership

JSON Lines over stdin/stdout is a local acceptance transport, not the final vehicle
bus. stdout contains replies only; diagnostics go to stderr. Request fields are
`version: 1`, `source: coordinator`, increasing integer `seq`, `kind`,
`input_kind: synthetic`, and `payload`. Replies preserve request kind/sequence,
identify the worker, and contain `ok` plus payload or a typed error. This initial
endpoint intentionally refuses real/recorded qualification labels; it cannot
promote synthetic fixtures into physical evidence. Hello reports Python, package
versions and actual loaded module files. Execution uses no PYTHONPATH overrides.

- VIO/SLAM own `LocalizationEstimate` serialization, including clock evidence,
  metric/unknown scale, valid/initialized/tracking flags and localization epoch.
  Backend observations with unknown fields remain unknown; no estimator is started.
- PX4 reconstructs its local native type and executes `OdometryAdapter`, or
  `PX4Adapter` with explicit test force mapping. MAVLink2 packets are encoded and
  decoded locally, never transmitted. The simulation-only admission exception is
  restricted to `mujoco_simulation`; `flight_qualified` stays false.
- The owned target adapter uses upstream-compatible `TargetEstimate` v2 and
  existing `UAVGuidance`. It adds transport time to visual measurement age and
  rejects future measurements. Prediction remains identified; bearing does not
  imply range, armor normal or pose. A requested full pose is refused.
- Sim uses native `VehicleEstimate`, `RateThrust` and `apply_proxy`; RL uses the
  existing contact_world_v1 observation, `NormalizedCTBR` and a fixed-seed untrained
  ActorCriticPolicy. No learning or physics flight is performed. This is the old
  Contact proxy's interface profile, not Ver2 or RK3576 flight qualification.
- The coordinator's `Session` owns receiver admission and routes successful
  commands to both real adapters. Envelopes carry source, sequence, clock, time,
  epoch and configuration/source identity. Routed message kinds are
  `localization`, `control` and `recovery`; calling another route with the wrong
  message kind is refused. Old/future/duplicate data, unknown clock,
  mismatched identity, peer failure and invalid recovery events revoke admission.
  A fresh control packet also fails if the last accepted localization has expired.
  Identity hashes cover both configuration and the complete source-lock content.
  Only one controller holds the current generation. Epoch change and control
  handover invalidate old tokens. Re-admission requires native localization
  acceptance; a synthetic MISSION_RECOVERY notification alone cannot re-arm it.
  Refusal is not a simulated hover command or proof of physical failsafe behavior.

### Reproducible profile and limits

`configs/interface_exchange.json` selects test assumptions, versions and hashed
inputs; `configs/interface_sources.json` pins the actual integration sources.
Ver2 and fixed-base field XML/metadata are identity references only in this batch;
the interface snapshot is not a standalone full-field flight asset distribution.
Sim 3.17 and historical RL Physics 3.12 remain isolated. The shared Physics package
still declares 3.12; installing its source with `--no-deps` in the Sim endpoint is
an explicit interface-only experiment, not general 3.17 physics certification.
No historical training lock or shared environment is changed.

For the **current checkout**, run the native comparison from the root with
CPython 3.12, uv and the retained local
`.agents/runs/pdf-interface-alignment/local-rebuild/` bundle. The bundle and
its wheelhouse are local inputs. The test verifies the manifest, rebuilds the
six environments offline in a temporary directory, runs the frozen baseline,
then checks the current sources against `configs/interface_sources_current.json`.
It requires the same 35 results and all six sample payloads. The current lock
includes the strict JSON reader. The original source lock remains frozen.
A pre-existing `RM27_EXCHANGE_ENVS` explicitly selects prepared environments
whose editable modules must resolve inside this checkout.

```bash
env -u RM27_EXCHANGE_ENVS PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  /home/shiuhou/venvs/mujoco/bin/python -m pytest tests/test_interface_exchange.py -q
```

The following historical commands require the **matching frozen workspace**
and its six prepared interpreters under ENVS. A current tree with different
source bytes must fail the historical preflight.

```bash
python3 -m rm27_exchange --envs /absolute/ENVS --output /new/result
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 RM27_EXCHANGE_ENVS=/absolute/ENVS \
  /absolute/ENVS/sim/bin/python -m pytest tests/test_interface_exchange.py -q
python3 -m rm27_exchange.bundle --envs /absolute/ENVS \
  --summary /new/result/summary.json --output /new/interface-bundle
cd /new/interface-bundle
python3 bootstrap.py --envs /new/rebuilt-envs --output /new/rebuilt-result
```

The builder packages only loaded/local source modules, required tiny configs,
contracts, tests and identity inputs; it records original Git revisions, parent
pins, dirty states and exact source hashes. It never stages or publishes changes.
External wheels cover the required installed dependency closure and are pinned
and hashed; optional training telemetry is omitted. The builder can reuse already
downloaded wheels via `--wheel-cache /local/wheels`. Bootstrap requires Linux x86_64 CPython
3.12 and `uv`, verifies all hashes, creates new environments, installs only from
the bundled wheelhouse, and reruns the same native interface acceptance. It does
not depend on the original checkout or existing editable installs. Rebuild equality
compares semantic outputs and tests; absolute interpreter/module paths will differ.

PASS covers interface exchange, refusals, process boundaries and local reconstruction.
VIO/SLAM algorithm performance, trained policy success, contact/damage, complete
flight, firmware SITL, RK3576 performance and real hardware remain NOT_RUN here.

### Verified batch (2026-10-30)

The current source/config profile passed 35 native integration checks plus seven
interface tests in the original and independently reconstructed directories.
The offline reconstruction used six new environments and an empty uv cache;
semantic outputs matched and no native module/editable install referred back to
the original checkout. See [the progress/evidence index](../report.md) for exact
versions, source identity, scope and local package location. The package is an
allowlisted interface snapshot, not a complete clone or flight-scene distribution.
