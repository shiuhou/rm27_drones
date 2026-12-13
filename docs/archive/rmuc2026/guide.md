# RMUC2026 歷史指南

[封存清單與環境](README.md) · [現行開發](../../../START_HERE.md)

以下收錄封存前主倉 README 和快速啟動的原文。文中的「目前」和測試數字均指原研究時期。
所有指令從倉庫根目錄執行。舊輸出目錄只供讀取，重跑請用新目錄。
舊指令中的預設設定可能已變更，`build-dock` 現在預設採用 `scene_v2.json`，`base_target` 預設採用 RMUC2027。
請勿用這些預設輸出替代 RMUC2026 的已鎖定場景。
先核對封存頁的依賴與雜湊，再判斷能否重現。

## 早期機庫與 S0 基線

The dock is placed on the red H platform by default. Four separate physical
vehicle proxies occupy its slots. A separate [single-vehicle flight gate](../../../docs/MICRO_FLIGHT.md)
uses real ArduPilot SITL for takeoff, hover, return and landing, with simulation
truth assisting precision return. The scene builder itself is a static preview.
A separate Phase 4 research experiment now reaches physical base contact and recovery through actual ArduPilot SITL with truth-assisted ego state; EKF-only contact still fails. This does not complete the accepted dock-to-dock mission or four-instance integration.
A separate [provisional base target](../../../docs/BASE_TARGET.md) adds a green marker
and collision test patch to the existing field base without replacing it.
The [S0 batch report](../../../docs/S0_REPORT.md) records ten independent passing dock
flights. [Calibration workflow](../../../docs/CALIBRATION_WORKFLOW.md) provides explicit
simulation dynamics profiles, read-only DataFlash intake and contact probes.
The [staging-route experiment](../../../docs/CORRIDOR_REPORT.md) now reaches a point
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

獨立測試場地（只有機庫、支柱、現用藍方基地與地面）：

```bash
python -m rm27 view artifacts/isolated-dock-base-20260916-v6/scene.xml
```

重建：`python -m rm27 build-isolated --output artifacts/isolated-new`
此場景沒有飛機；基地塔身仍是視覺模型，碰撞範圍見 [獨立場景說明](../../../docs/ISOLATED_SCENE.md)。

完整場地、機庫與四架靜態飛機：

```bash
python -m rm27 view artifacts/dock-final/scene.xml
```

加入基地綠燈與測試接觸片的場景：

```bash
python -m rm27 view artifacts/base-target-v4/scene.xml
```

Viewer 只用來查看場景，不會自動開始飛行。

## 單機短程起降

```bash
RM27_RUN="artifacts/micro-flight-$(date +%Y%m%d-%H%M%S)"
python -m rm27 micro-flight artifacts/dock-final/scene.xml \
  --output "$RM27_RUN" --instance 31 --view
python -m json.tool "$RM27_RUN/summary.json"
```

流程：起飛、懸停、短距離平移、返回、降落及停槳。省略 `--view` 可在終端快速執行。這個任務使用 MuJoCo 真值輔助精準返回。

## 飛往基地前等待點並返回

```bash
RM27_ROUTE="artifacts/route-$(date +%Y%m%d-%H%M%S)"
python -m rm27 route-flight artifacts/base-target-v4/scene.xml \
  --audit artifacts/corridor-reviewed/summary.json \
  --output "$RM27_ROUTE" --instance 43 --view
python -m json.tool "$RM27_ROUTE/summary.json"
```

這是低速、真值輔助的非接觸往返，約 594 秒物理時間。省略 `--view` 可無視窗執行。

分析路線或驗證馬達輸入重播：

```bash
python -m rm27.experiments.analyze_route "$RM27_ROUTE" --output "${RM27_ROUTE}-analysis"
python -m rm27.simulation.replay_micro_flight "$RM27_ROUTE"
```

重新生成基地目標場景：

```bash
RM27_BASE="artifacts/base-target-$(date +%Y%m%d-%H%M%S)"
python -m rm27.integration.base_target artifacts/dock-final/scene.xml --output "$RM27_BASE"
python -m rm27 view "$RM27_BASE/scene.xml"
```

## 查看已有結果

```bash
python -m json.tool artifacts/s0-batch-01/summary.json
python -m json.tool artifacts/route-flight-reviewed/summary.json
xdg-open artifacts/route-analysis-03-fixed/route.png
```

不要按資料夾名稱判斷成功；以 `summary.json` 中的 `passed: true` 為準。

## 接觸與恢復研究摘要

The [whole-maneuver study](../../../docs/WHOLE_MANEUVER_REPORT.md) jointly optimizes the
airborne dock-to-contact trajectory and recovery parameters, including early
thrust-direction preparation. It compares total time to held recovery against
the staged mission and transit-only time compression on the same RMUC plant.

The separate [aggressive contact/recovery laboratory](../../../rm27/experiments/aggressive_contact/README.md)
executes continuous trajectories, physical bottom-bumper contact and recovery on
the root MuJoCo vehicle model, with paired parameter-search benchmarks. Its
[arena mission and v2 report](../../../docs/AGGRESSIVE_CONTACT_V2_REPORT.md) reuse the
existing RMUC field and dock: airborne departure, blue-base contact, recovery,
and return near the dock, with a MuJoCo viewer. It uses truth state and direct
motor control; it does not advance the ArduPilot S2–S5 or real-flight acceptance gates.

当前研究新增 [Whole-Maneuver Teacher 报告](../../../docs/WHOLE_MANEUVER_TEACHER_REPORT.md)：
完整场地三档连续进场／接触／恢复、同植物返航、240 次新留出比较、rate/thrust 代理与
320 条可审计 demonstrations。balanced 在本次 small/stress 各 24/24 通过，约 6.1 秒恢复确认；
仍为 truth-assisted MuJoCo 研究，未验证 SITL／视觉／真机。观看命令见下方 Teacher 章节。

[Whole-Maneuver Distillation](../../../docs/WHOLE_MANEUVER_DISTILLATION_REPORT.md) 已实现并训练 BC、history、
纠偏数据和混合 student；纯动作网络在本轮未成功，learned reference + model feedback 在独立仿真测试中
保持主要 teacher 性能。包含可回放完整任务、checkpoint、数据划分、延迟／噪声 ablation 与 host runtime。

### Hybrid student Phase 3

[Architecture, ablations and deployment report](../../../docs/HYBRID_STUDENT_DEPLOYMENT_REPORT.md):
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
start a new closed-loop flight. [EGL motion GIF](../../../artifacts/phase3-render-01/maneuver.gif).

### Hybrid policy Phase 4: actual firmware integration

[ArduPilot integration and estimator report](../../../docs/HYBRID_POLICY_SITL_REPORT.md):
actual Guided/attitude/PID/mixer control on the existing full-field MuJoCo plant.
One nominal balanced maneuver passes with privileged ego state after disabling
firmware input shaping (7.47 mm contact error, 23.03 mm margin); the paired EKF
telemetry run hits the rim (82.72 mm error). This separates interface shaping
from the remaining localization gap. SITL uses synthetic GPS, which is not the
intended onboard navigation source. Six new interface tests pass; a final root
rerun and further SITL validation were blocked by an execution-environment fault.
No hardware validation or RL. Recorded flight viewing commands are in the Phase 4 section below.

### Estimator-aware maneuver Phase 5

[Estimator requirements, commitment and non-GPS EKF report](../../../docs/ESTIMATOR_AWARE_HYBRID_MANEUVER_REPORT.md):
254 main MuJoCo episodes and 32 actual SITL flights. A synthetic external-navigation
source now feeds real ArduPilot EKF with GPS disabled; the independent sensor-seed
holdout passes 9/12 contact/recovery tasks. This is not a camera/VIO implementation.
A paired commitment guard avoids 12 uncertain attempts but sacrifices task
availability and cannot detect an unreported localization bias. Relative frame
alignment and persistent velocity/tilt errors matter more than position RMSE alone.
The combined-error validation passes 16/16 under its explicit simulation inputs.
Root tests: 104 passed. [Recorded non-GPS SITL maneuver](../../../artifacts/phase5-render-01/maneuver.gif).

## 獨立場景與全場回放

整段 maneuver（機庫上方 → 接觸 → 恢復確認），全局軌跡直接準備接觸姿態：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact maneuver --parameters configs/contact_maneuver_early_pose.json --view --output "artifacts/maneuver-view-$(date +%Y%m%d-%H%M%S)"
```

已跑通 nominal 約 7.10 秒；更快版本使用 `configs/contact_maneuver_fast.json`，約 5.67 秒，
但 stress 留出集有一次禁碰。比較與限制見 [整段 maneuver 報告](../../../docs/WHOLE_MANEUVER_REPORT.md)。
計時從空中初態到恢復保持完成，不含起飛／返航／降落。以下 `arena` 入口仍可觀看原往返任務。

獨立 aggressive contact / recovery 研究（MuJoCo 真值、直接馬達控制，非 SITL 任務）：

```bash
python -m rm27.experiments.aggressive_contact episode --output artifacts/contact-my-demo
python -m json.tool artifacts/contact-my-demo/summary.json
```

包含連續進場、底部接觸件與傾斜板的物理接觸、脫離及恢復；從空中初始狀態開始。

完整現有 RMUC 場地的閉環任務（機庫上方 → 藍方基地接觸 → 恢復 → 返回機庫上方），
在有桌面的終端貼上下面**一整行**即可觀看：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact arena --view --output "artifacts/contact-arena-$(date +%Y%m%d-%H%M%S)"
```

Space 暫停，V 切換全場／跟隨視角；`--speed 0.5` 慢速，去掉 `--view` 為 headless。
需要本機已有的 `artifacts/dock-final/scene.xml` 及其場地／機庫資產；不會重新生成假場地。
這是空中起始、return-near-dock，沒有起飛／精準降落／停槳，也不是 SITL 或真機驗收。
重看已驗證的 v2 記錄（播放已存狀態，不是新一次閉環飛行）：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/contact-arena-selected-v2-20260923 --speed 0.5 --loop
```

每次新實驗使用新目錄。更多批次比較、參數選擇、恢復區域與回放命令見
[研究模組說明](../../../rm27/experiments/aggressive_contact/README.md)及
[v2 場地／魯棒性報告](../../../docs/AGGRESSIVE_CONTACT_V2_REPORT.md)。

## Whole-Maneuver Teacher：完整场地进场、接触与返航

最新 [Teacher 报告](../../../docs/WHOLE_MANEUVER_TEACHER_REPORT.md) 包含三档速度／余量比较、
rate/thrust 代理、dataset 与证据。balanced 从机库附近空中初态到保持恢复约 6.1 秒；
当前依然是 MuJoCo truth + motor controller，未验证 ArduPilot SITL 或真机。

先生成一次完整往返（新 output 目录），再在本机桌面观看录制状态：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact teacher-return --parameters configs/contact_teacher_balanced.json --output artifacts/teacher-my-demo
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/teacher-my-demo --speed 1 --loop
```

`Space` 暂停，`V` 切换全场／跟随；`1` 跟随、`2` 全场、`6` 镜头第一视角。每条命令整行粘贴，不要在 `-m` 后断行。
这包含 departure → physical bottom contact → separation → held recovery → return-near-dock；
起点已经在空中，尚无起飞／精准落库。已有录制可用 `artifacts/teacher-return-01/balanced`。

直接从镜头位置观看这段已有录制：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/teacher-return-01/balanced --camera fpv --speed 1 --loop
```

[第一视角 MP4](../../../artifacts/teacher-return-fpv-20260927-v2/first_person.mp4) 已离屏生成。
相机依据 CAD 前端小圆柱端面与向下 20° 轴向；CAD 到 Teacher 简化机体的对齐仍是展示假设，
不是实机外参标定。位置、朝向与假设记录在 `configs/contact_fpv_camera.json`；
`--fovy 60` 调整垂直视野，`--camera-config PATH` 指定另一份安装配置。
完整说明见 [Teacher 第一视角](../../../docs/WHOLE_MANEUVER_TEACHER_REPORT.md#镜头第一视角回放2026-09-27)。

重新导出第一视角视频（新目录）：

```bash
MUJOCO_GL=egl /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact render-maneuver --input artifacts/teacher-return-01/balanced --output artifacts/teacher-fpv-new --camera fpv --speed 1
```

## Whole-Maneuver Distillation：观看实际 student

[Distillation 报告](../../../docs/WHOLE_MANEUVER_DISTILLATION_REPORT.md) 记录了新数据、BC/history/DAgger 的负结果，
以及有效的 **learned reference + model feedback** 混合 student。它不是已成功的纯神经控制器。
本轮 hybrid 理想观测 72/72、synthetic noisy 70/72；额外 10 ms ego delay 下明显退化。

直接观看已跑通的 noisy 完整往返回放：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/distill-mission-03 --speed 1 --loop
```

重新运行一条闭环任务（使用新 output 目录）：

```bash
OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact.distillation mission --policy artifacts/distill-spline-01/policy.npz --profile noise_filtered --output artifacts/distill-my-demo
```

`Space` 暂停，`V` 切换视角。任务为空中出发→接触→恢复→model-based return-near-dock；
没有精确降落、SITL、真实视觉或硬件验证。student actor 不读 MuJoCo contact truth。

## Hybrid Student Phase 3：延遲觀測、完整場地接觸與返航

本輪已完成的完整任務：50 Hz synthetic ego estimates、10 ms delay、10% dropout，
機庫上方出發 → 底部接觸 → 恢復 → 返回機庫附近，共20.014秒。
詳見 [Phase 3 report](../../../docs/HYBRID_STUDENT_DEPLOYMENT_REPORT.md)。沒有SITL或真機驗證。

直接在MuJoCo viewer看這次實際飛行（整行貼上；這是記錄狀態播放）：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/phase3-mission-01 --speed 1 --loop
```

重新計算閉環並保留新結果（output目錄必須尚不存在）：

```bash
OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact.distillation.phase3 mission --config configs/contact_phase3/deployment_selected.json --output artifacts/phase3-mission-new
```

完成後把viewer的`--input`改為新目錄即可。
無桌面環境可看 [完整動作GIF](../../../artifacts/phase3-render-01/maneuver.gif)；
[閉環比較圖](../../../artifacts/phase3-results-01/paired_trajectory.png)顯示舊hybrid在20 ms延遲下的恢复振盪。

## Phase 4：真实 ArduPilot 固件控制接触实验

[结果、接口语义及限制](../../../docs/HYBRID_POLICY_SITL_REPORT.md)。已完成一个真值辅助的 nominal 接触／脱离／恢复；EKF 遥测版本仍先碰边框。不是完整机库往返，也不是视觉或真机验证。

观看已记录的通过样本（完整 RM 场地；按 V 切换总览，Space 暂停）：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/phase4-unshaped-truth-01/evaluation/flight --speed 1 --loop
```

观看失败的 EKF 样本：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/phase4-unshaped-telemetry-01/evaluation/flight --speed 1 --loop
```

以上是与原飞行状态完全匹配的已记录马达输入回放，不启动新的 SITL。
重新运行实际固件闭环（只使用本机 SITL；输出目录必须尚不存在）：

```bash
OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact.flight_control.sitl --mode maneuver --observation truth --action-layer attitude --parameters configs/contact_phase4/attitude_unshaped.parm --instance 45 --duration 9 --output artifacts/phase4-truth-new
```

把 observation 改成 telemetry 可复现当前 EKF 接触误差；必须另选输出目录。参数文件仅用于这个仿真植物，不能直接用于真实飞控。当前研究采用空中初始化 fixture 和固定目标地图；尚未接入真实 VIO／光流或视觉目标。

## 歷史基線：Phase 5 無 GPS EKF 接觸／恢復

[完整報告與精度要求](../../../docs/ESTIMATOR_AWARE_HYBRID_MANEUVER_REPORT.md)。真實 ArduPilot SITL 已使用合成外部定位測量、關閉 GPS；actor 讀取 EKF 遙測。留出測試 9/12 通過，尚未接入真實相機／VIO，也不是完整機庫往返。

直接觀看已記錄的通過樣本（Space 暫停，V 切換全場／跟隨）：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/phase5-sitl-externalnav-01/evaluation/flight --speed 1 --loop
```

這是與原飛行狀態核對過的馬達輸入回放，不啟動新的飛行。[完整動作 GIF](../../../artifacts/phase5-render-01/maneuver.gif)。

重新跑實際固件閉環（僅本機 SITL；每次使用新的 output 目錄）：

```bash
OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact.flight_control.sitl --mode maneuver --observation telemetry --action-layer attitude --parameters configs/contact_phase5/externalnav.parm --study configs/contact_phase5/externalnav.json --instance 47 --duration 9 --output artifacts/phase5-externalnav-new
```

這些參數只用於模擬，沒有真機標定。失敗 trial 保留且退出碼非零；主動中止也不算接觸任務成功。

精度／不確定性 batch：

```bash
OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact.flight_control.sensitivity --config configs/contact_phase5/guard_holdout.json --output artifacts/phase5-guard-new
```

batch 的 `summary.json: passed` 表示執行完整；每個 trial 的 `passed` 和 `safe_abort` 分別表示接觸成功與安全中止，不可混算。
