# RM27 autonomous micro-UAV development

視覺組原碼閱讀與PC離線檢查由[視覺交付入口](docs/VISION_REVIEW.md)開始，
涵蓋RK3576 Tracking／綠燈、OpenVINS與Onboard；入口區分本機交付快照、Git已發布版本及尚未驗收的硬體能力（只看視覺組原碼可執行 `git submodule update --init -- components/rm27_tracking_rk3576 components/rm27_vio`）。

## 進度與工作入口（雙世代邊界）

| 世代／定位 | 狀態 | 工作位置／入口 |
|---|---|---|
| **現行主線（Ver2 150 g / ASM2 / PX4 / RK3576）** | **開發中** | 共用物理／場景見 [rm27_sim](https://github.com/shiuhou/rm27_sim)（`components/rm27_sim/`）；Non-RL 見 [rm27_non_rl](components/rm27_non_rl/README.md)；機載 Runtime 見 [onboard/](onboard/README.md)；PX4／RL／VIO／SLAM／Tracking 見各自 `components/` |
| **跨倉契約與交接** | **0.1.0-draft / G0** | [contracts/v0.1.0/](contracts/v0.1.0/README.md) 與 `rm27_exchange/`（[G0 交付](.agents/docs/G0_HANDOVER.md)） |
| **舊根基線（180 g / RMUC2026 / ArduPilot SITL S0）** | **已凍結相容基線** | `rm27/`（`micro-flight`、`route-flight` 轉發至 `rm27_sim`）；僅保留歷史重現與安全修復，不再新增仿真功能 |

[report.md](report.md) 是可單獨分享給 ChatGPT 的精簡跨倉庫研發快照（詳細逐日批次與完整歷史紀錄已歸檔至 [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md)）。它整理本地研發成果，**不表示本分支及全部 submodule pins 已發佈至遠端 `main`**。

環境與產物維護工具：
- `python -m rm27 doctor`：檢查 Python 依賴、submodule 初始化狀態、設定檔與契約完整性。
- `python -m rm27 artifacts-gc`：盤點並安全清理／壓縮重複的 `runtime_sources/`、大型未壓縮 `.jsonl` 與過期失敗產物（預設 dry-run，加 `--apply` 才寫入）。

## 開發與學習流程

本倉採用 **理解 → 規劃 → 實作 → 驗證 → 記錄 → 發布**。
使用者決定方向與學習節奏；ChatGPT 協助理解，Codex 核對工程事實並完成已授權工作。
完整方法與文件職責見 [engineering.md](.agents/docs/engineering.md)，
助手入口見 [AGENTS.md](AGENTS.md)，知識與附件閱讀見 [筆記索引](docs/notes/README.md)。
本機唯一活動計畫管理當前工作，正式文件維護已確認要求與可重現成果；
附件與討論不自動成為執行指令，Git 發布依使用者明確授權。

[六份共用技術契約](.agents/docs/contracts/README.md)與
[Phase 2 schemas](contracts/v0.1.0/README.md)維持 `0.1.0-draft / PROPOSED`；
[D1–D4](.agents/docs/contracts/PHASE3D_DECISIONS.md)已 ACCEPTED。
[Phase 4](.agents/docs/PHASE4_OFFLINE.md)與 [G0](.agents/docs/G0_HANDOVER.md)
已有具名離線適配、測試與接納證據；目前階段見 [ROADMAP](.agents/docs/ROADMAP.md)。
離線通過不代表跨機 runtime 或完整任務已驗收。

## RM27 Non-RL 與共用模擬器

研究線正式名稱為 **RM27 Non-RL**（2026-11-13）。目前分工：

```text
components/
├── rm27_non_rl/   # 傳統規劃、引導、估測與恢復
├── rm27_sim/      # 共用原生物理、場景、感測與回放
└── rm27_RL/       # RL 訓練與評估
```

[Non-RL 入口](components/rm27_non_rl/README.md) 是本地總倉擁有的 component，
尚未指定獨立遠端或版本庫；[共用模擬器](components/rm27_sim/README.md) 沿用原
`shiuhou/rm27_sim` 版本庫。舊 `components/rm_uav_mujoco` 保留為相容 symlink，
供凍結 RL、歷史證據及 source lock 使用，不另存實作。此拆分不增加飛行驗收結果。

**平台決定（2026-11-11）：RM27 全面轉向 RK3576，不再使用 M3C。**
既有 M3C VIO、Tracking、載板資料及驗證保留作歷史參考；新機載開發、部署及
驗收統一在 RK3576 上進行。見 [跨倉平台決定](docs/INTEGRATION.md#platform-decision--2026-11-11)
與 [總進度](report.md)。

**歷史資料範圍（2026-11-23）**：M3C、MaixCAM2／MaixCDK、AXMODEL 的平台程式、
模型、命令、標定與量測均保留供歷史查證；作者後續更新也不列為目前主線或等待依賴。
[歷史內容索引](docs/LEGACY_COMPONENTS.md)記錄原位置。
現行視覺入口為 [RK3576 Tracking](components/rm27_tracking_rk3576/README.md) 與
[Onboard](onboard/README.md)；Linux detector 的歷史來源與其現行驗證分開記錄。

## Robotics and autonomous-systems research

RM27 studies UAV visual perception and autonomous flight simulation, including
VO/VIO, detection, tracking, visual servoing, motion planning and reinforcement
learning. The user clarified this research positioning on 2026-11-12.
"Target contact plate" names the physical contact surface; the contact task studies prescribed-attitude
contact, separation and recovery. See the authoritative
[research positioning and terminology](docs/INTEGRATION.md#research-positioning).

## PDF-aligned current scope (2026-10-30)

Research source: `RM27 无人机组开发文档 (2).pdf`, SHA-256
`d4526f85248623ada0a7c64e120184c8b6838dae215593ea034ee6e8825c437e`.
The current research goal is for a UAV to identify a fixed target contact plate
through vision, then make controlled contact with a designated underside pad at a
prescribed attitude relative to the plate. The mission includes separation,
recovery of stable flight and state estimation, and visual reacquisition for
repeated contact in one sortie.
The complete RK3576 hardware and data chain remains unqualified.
Return-to-dock and precision landing below belong to historical baselines, not the
new season's mandatory deliverables. Traditional/RL allocation remains a research
choice. Detailed algorithms/hardware tasks are scheduled separately by the user.

Component responsibility: Cross-repository goals, contract ownership, version manifests, interface tests and owned target adapters. Simulation execution belongs to rm27_sim; carrier/power and dock work are coordinated here.

The 2026-10-30 cross-repo interface batch was synthetic/offline only. Later
Phase 4, G0, N1 and onboard results retain their own scopes and authorization;
see the ROADMAP and owning component evidence. The root coordinates shared
plans and the derived report; component contracts remain self-contained.

Interface contract and commands: [docs/INTEGRATION.md](docs/INTEGRATION.md#cross-repository-interface-acceptance).
`rm27_exchange` coordinates six independent JSONL workers. The local
`interface_worker.py` owns target adaptation: `kind: target` accepts the native
TargetEstimate v2 `estimate` (or null for loss) plus receiver `now_us`, then calls
UAVGuidance. It preserves prediction and accounts for transport age; `require_pose`
is refused for bearing-only input. It returns guidance state/command, rejection
reason and capability, never a fabricated range or contact-plate pose. No aircraft is actuated.
The tested assumptions and source identities are in `configs/interface_exchange.json`
and `configs/interface_sources.json`; acceptance evidence is indexed in [report.md](report.md).

日常研發由 [AGENTS.md](AGENTS.md) 進入；跨倉需求看 [SPEC](.agents/docs/SPEC.md)，
分工和接口看 [DESIGN](.agents/docs/DESIGN.md)，里程碑看 [ROADMAP](.agents/docs/ROADMAP.md)。
各現行元件有各自的三份文件，複雜任務則續用原本的本機活動計畫。

全倉庫與各 submodule 的進度、已驗證結果、限制及下一步，統一閱讀
[report.md](report.md)。這是可單獨上傳給 ChatGPT 的研究背景快照；里程碑改變時更新同一檔案。

## 目前開發入口

`python -m rm27 view` 預設查看新修補場地；`python -m rm27 build-dock --output artifacts/my-current-scene`
預設建立新場地＋四架 Ver2，滑台保持中央。場地選擇由 `configs/field.json` 管理，
場景設定為 `configs/scene_v2.json`。這是保留的 Ver2 dock 展示配置；
新共同驗證採 ASM2 v1.0.0（142 g），身份見 [共用機體索引](data/shared_aircraft/README.md)，
不能沿用 Ver2 的驗收結果。標靶動態展示在 `components/rm27_sim` 執行
`python -m rm27_sim.simulation.base_rail --speed 0.30`。
歷史回放、凍結基線及既有訓練結果保留原地圖；下文帶既有 artifacts 路徑的命令屬於歷史展示。
Sim 的獨立安裝 profile 列 MuJoCo 3.17.0；下列本機既有
`/home/shiuhou/venvs/mujoco` 實際為 3.12.0。各 run／MJB 使用原來版本，
不升級共用環境，也不宣稱兩版本動力學或二進位快取相容。
詳細安裝／入口見 [共用模擬器 README](components/rm27_sim/README.md)。

日常啟動與查看指令：[START_HERE.md](START_HERE.md)（繁體中文速查表）。

## Workspace navigation

Start with [START_HERE.md](START_HERE.md) for commands, then use the
[repository map](docs/REPOSITORY_MAP.md) to identify ownership. Cross-component work
belongs in `rm27_exchange/`, root adapters, `configs/`, `tests/` and `docs/`;
simulation and algorithms stay in their owning components, board runtime in
`onboard/`, and reusable runtime assets
are in the `components/rm_mjcf/` submodule. Generated output is kept under ignored `artifacts/` and is
catalogued in the [artifact index](docs/ARTIFACT_INDEX.md). The legacy and
SLAM workspace snapshots are independent research trees and are not part of
the normal root edit path.

RoboMaster 2027 simulation and research workspace. The green light above the target
contact plate is a visual landmark. The historical round-trip baseline includes
departure, plate contact, recovery and return to the assigned dock slot. Its
scope and evidence are indexed in [the milestone gates](docs/MILESTONES.md).

The root project owns integration and experiment configuration; existing
simulator and upstream repositories remain independently versioned. Read the
[integration contract and status](docs/INTEGRATION.md) first. The full directory
ownership and migration map is in [docs/REPOSITORY_MAP.md](docs/REPOSITORY_MAP.md).
The four development baselines are indexed in [baselines/](baselines/README.md):
RL, PX4, VIO and Tracking.
Evidence: [dock validation](docs/DOCK_VALIDATION.md) and
[preliminary base CAD inventory](docs/BASE_AUDIT.md).
Competition constraints and source hashes are tracked in the
[rulebook baseline](docs/RULEBOOK_BASELINE.md).
The base audit also includes commands for a separate static CAD preview.
Current real-aircraft parts and pending measurements are tracked in the
[real-hardware baseline](docs/REAL_HARDWARE.md). `docs/archive/chatgptre.md` is retained as
historical conversation context only and is not a current specification.

## Current integration

The current shared aircraft asset is **ASM2 v1.0.0 (142 g)**.
New MuJoCo work uses its **v0.1.0 collision proxy** from the
[shared aircraft catalog](data/shared_aircraft/README.md).
Existing Ver2 scenes retain their [150 g model and trial evidence](docs/DRONE_V2_SIMULATION.md).

- `configs/scene.json`: historical field revision, named H platform, dock placement and
  sequential mission contract.
- `configs/drone_v2.json`: 150 g CAD-based Ver2 vehicle; `configs/scene_v2.json`
  explicitly selects it for a fresh dock build. Dynamics and collision proxies are provisional.
- `configs/drone.json`: retained 180 g, 120 × 120 mm research proxy for existing experiments.
- `configs/real_hardware.json`: historical MicoAir flight controller and PX4 v1.17.0
  firmware and sensor inventory, with unresolved installation/log fields left explicit.
- `rm27/`: CAD audit, dock conversion, scene composition, preview and single-vehicle flight gate.
- `tests/`: dock geometry, four-vehicle settling, isolated flight-interface,
  live-view state-isolation, calibration, contact, route, policy and Ver2 model checks
  (128 passing on 2026-10-13).
- `artifacts/`: generated models, renders and local evidence (ignored).

The dock is placed on the red H platform by default. Four separate physical
vehicle proxies occupy its slots. A separate [single-vehicle flight gate](docs/MICRO_FLIGHT.md)
uses real ArduPilot SITL for takeoff, hover, return and landing, with simulation
truth assisting precision return. The scene builder itself is a static preview.
A separate Phase 4 research experiment now reaches physical base contact and recovery through actual ArduPilot SITL with truth-assisted ego state; EKF-only contact still fails. This does not complete the accepted dock-to-dock mission or four-instance integration.
A separate [provisional base target](docs/BASE_TARGET.md) adds a green marker
and collision test patch to the existing field base without replacing it.
The [S0 batch report](docs/S0_REPORT.md) records ten independent passing dock
flights. [Calibration workflow](docs/CALIBRATION_WORKFLOW.md) provides explicit
simulation dynamics profiles, read-only DataFlash intake and contact probes.
The [staging-route experiment](docs/CORRIDOR_REPORT.md) now reaches a point
in front of the base and returns to the dock using truth-assisted SITL guidance.
This run ends without plate contact and uses truth-assisted guidance.

```bash
python -m pip install -r requirements-integration.txt
python -m rm27 build-dock --output artifacts/my-dock-scene
python -m rm27 view artifacts/my-dock-scene/scene.xml
python -m rm27.integration.check_scene artifacts/my-dock-scene/scene.xml
MUJOCO_GL=egl python -m rm27.simulation.render artifacts/my-dock-scene/scene.xml
python -m rm27 micro-flight artifacts/my-dock-scene/scene.xml --output artifacts/my-flight --instance 31
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q
```

Add `--view` to `micro-flight` for a live MuJoCo window with flight status.
Viewing defaults to requested 1× speed; headless runs default to 5×.
Use `--speedup` to override. Closing the live window cancels the test.

Use a new build output directory. This machine uses
`/home/shiuhou/venvs/mujoco/bin/python`. CAD source expected at
`data/references/cad_raw/dock.STEP`; raw CAD is local and excluded from Git.
Generated XML references sibling field assets by absolute path and must be
rebuilt after moving the workspace. The converter deliberately rejects
unreviewed geometry changes rather than silently reusing obsolete colliders.

## Components and baselines

| Path | Role |
|---|---|
| `rm27/autopilot/baselines/mujoco_uav_ardupilot` | Verified G1 ArduPilot–MuJoCo baseline, commit `2369d7d` |
| `rm27/simulation/field/rmuc2026_battlefield_mjcf` | Historical upstream field; legacy scene pins `67c1327` |
| `rm27/simulation/legacy/mujoco_uav` | Standalone M0–M4 vehicle/control experiments, source-only |
| `research/astra` | Independent observation-only terminal-guidance research |
| `rm27/perception/` | Unified sensing layer: visual SLAM/localization, camera calibration, target recognition, guidance and simulator producers |
| `rm27/perception/vision/` | Perception interfaces and historical M3C/OS04A10 source and evidence |
| `docs/MIGRATION_PROVENANCE.md` | Source commits and migration records for code now under `rm27/` |
| `rm27/experiments/legacy_sitl` | Historical standalone SITL mission scripts; current root missions live under `rm27/` |

G1's historical field was `dcf1202`; its results do not certify the updated
field or the new 180 g vehicle. Each asset/controller version requires its own
regression evidence. The canonical ArduPilot dependency is under
`rm27/autopilot/vendor/`; archived PX4 and historical workspaces live outside
the repository root in `../rm27_drones_legacy/`.

For a new checkout, initialize needed components with `git submodule update --init`
and install the integration dependencies above. Ensure the field checkout is
at the revision pinned by `configs/scene.json`; builds fail on a mismatch.
Raw CAD and the rules,
photo and video supplied locally are separate source inputs; do not assume a
clone alone includes them. No hardware actuation is provided by the root CLI.

Existing research: [Astra](research/astra/README.md), [research journal](research/astra/docs/research_log.md),
[hardware evidence](research/astra/docs/hardware.md), [real experiment protocol](research/astra/docs/real_experiments.md).

The [whole-maneuver study](docs/WHOLE_MANEUVER_REPORT.md) jointly optimizes the
airborne dock-to-contact trajectory and recovery parameters, including early
thrust-direction preparation. It compares total time to held recovery against
the staged mission and transit-only time compression on the same RMUC plant.

The separate [aggressive contact/recovery laboratory](rm27/experiments/aggressive_contact/README.md)
executes continuous trajectories, physical bottom-bumper contact and recovery on
the root MuJoCo vehicle model, with paired parameter-search benchmarks. Its
[arena mission and v2 report](docs/AGGRESSIVE_CONTACT_V2_REPORT.md) reuse the
existing RMUC field and dock: airborne departure, blue-base contact, recovery,
and return near the dock, with a MuJoCo viewer. It uses truth state and direct
motor control; it does not advance the ArduPilot S2–S5 or real-flight acceptance gates.

当前研究新增 [Whole-Maneuver Teacher 报告](docs/WHOLE_MANEUVER_TEACHER_REPORT.md)：
完整场地三档连续进场／接触／恢复、同植物返航、240 次新留出比较、rate/thrust 代理与
320 条可审计 demonstrations。balanced 在本次 small/stress 各 24/24 通过，约 6.1 秒恢复确认；
仍为 truth-assisted MuJoCo 研究，未验证 SITL／视觉／真机。观看命令见 [START_HERE](START_HERE.md)。

[Whole-Maneuver Distillation](docs/WHOLE_MANEUVER_DISTILLATION_REPORT.md) 已实现并训练 BC、history、
纠偏数据和混合 student；纯动作网络在本轮未成功，learned reference + model feedback 在独立仿真测试中
保持主要 teacher 性能。包含可回放完整任务、checkpoint、数据划分、延迟／噪声 ablation 与 host runtime。

### Hybrid student Phase 3

[Architecture, ablations and deployment report](docs/HYBRID_STUDENT_DEPLOYMENT_REPORT.md):
1,698 new maneuver evaluations and a full-field round trip. On 72 fresh paired
trials, noisy 20 ms ego delay improves from 16/72 to 68/72 through causal state
propagation, analytic reference rates and model feedback. Small-noise success
remains 66/72; no claim of universal improvement. All 11 newly trained direct BC,
history and corrective MLP variants still fail their closed-loop validation.
The deployment API accepts timestamped estimates/covariance and emits body
rates + physical thrust; the MAVLink adapter is an offline prototype, with no
ArduPilot firmware or hardware validation. Root tests: 91 passed.

```bash
OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact.distillation.phase3 mission --config configs/contact_phase3/deployment_selected.json --output artifacts/phase3-mission-new
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/phase3-mission-01 --speed 1 --loop
```

The second command plays the actual recorded full-field mission. It does not
start a new closed-loop flight. [EGL motion GIF](artifacts/phase3-render-01/maneuver.gif).

### Hybrid policy Phase 4: actual firmware integration

[ArduPilot integration and estimator report](docs/HYBRID_POLICY_SITL_REPORT.md):
actual Guided/attitude/PID/mixer control on the existing full-field MuJoCo plant.
One nominal balanced maneuver passes with privileged ego state after disabling
firmware input shaping (7.47 mm contact error, 23.03 mm margin); the paired EKF
telemetry run hits the rim (82.72 mm error). This separates interface shaping
from the remaining localization gap. SITL uses synthetic GPS, which is not the
intended onboard navigation source. Six new interface tests pass; a final root
rerun and further SITL validation were blocked by an execution-environment fault.
No hardware validation or RL. Recorded flight viewing commands are in START_HERE.

### Estimator-aware maneuver Phase 5

[Estimator requirements, commitment and non-GPS EKF report](docs/ESTIMATOR_AWARE_HYBRID_MANEUVER_REPORT.md):
254 main MuJoCo episodes and 32 actual SITL flights. A synthetic external-navigation
source now feeds real ArduPilot EKF with GPS disabled; the independent sensor-seed
holdout passes 9/12 contact/recovery tasks. This is not a camera/VIO implementation.
A paired commitment guard avoids 12 uncertain attempts but sacrifices task
availability and cannot detect an unreported localization bias. Relative frame
alignment and persistent velocity/tilt errors matter more than position RMSE alone.
The combined-error validation passes 16/16 under its explicit simulation inputs.
Root tests: 104 passed. [Recorded non-GPS SITL maneuver](artifacts/phase5-render-01/maneuver.gif).

## Independent generic vision research (local setup)

`components/rm27_tracking_rk3576/` is the standalone generic acquisition/preprocessing
and offline replay baseline for future RK3576 Linux work. See its README for
build commands, reuse assessment and unverified hardware requirements. It is
a separately versioned repository at published revision
`1e59b3631e7cdf73ddf91c10c0e25cddcb5799b4`, with local documentation changes.
Its origin and `.gitmodules` URL are
`https://github.com/shiuhou/rm27_tracking_rk3576.git`. The existing parent gitlink
is moved to the new path locally; publication of this parent rename is pending.
Python imports remain `rm27_tracking` and the existing CLI names are preserved.
`rm27/perception/vision/rm27_tracking_m3c/` retains its third-party upstream
for historical reference and existing build provenance. It is no longer an active
platform line. Calibration and hardware measurements stay with their original setup.
The previously accepted six-worker interface snapshot does not include this new
component; its root target adapter has not been migrated into the generic pipeline.


## Shared real-camera test videos

[Shared video catalog](data/shared_vision/README.md) provides four user-supplied
real drone-camera MP4 fixtures, hashes, reported capture settings, decoding checks
and replay instructions. `data/shared_vision/` is a relative link to the shared
RM27 dataset, with one physical copy; videos are local data, not included in a
standalone clone. Keep derived test outputs separate from these inputs. See the
catalog for exposure-mapping and synchronized-IMU/timestamp limitations.

## Shared M3C and MaixCAM2 board references

Historical references only; current hardware work targets RK3576.

[Shared board catalog](data/shared_m3c_board/README.md) provides the user-supplied
M3C/MaixCAM2 schematics and 3D/mechanical files, with a SHA-256 manifest.
Use `data/shared_m3c_board/raw/` from this checkout; all local aliases share one
physical collection. Match the document to the actual board revision. Raw files
are local references supplied separately from Git clones; see the catalog for paths.
