# Multidirectional entry development

## Implemented scope

**CONFIRMED** The approved front-side matrix is generated relative to the
plate normal. Development uses −45/0/+45 degrees and 0.20/0.35/0.50 m/s.
Confirmation uses −30/0/+30 degrees and 0.25/0.40/0.45 m/s. Initial yaw
follows travel, with roll/pitch within ±5 degrees.

The study uses a horizontal stand-off of 0.8061 m and height 1.195661 m.
Every native run starts from supported rest 0.8 m farther along its approach
ray, then flies a four-second acceleration predecessor to the nominated
entry. The controller consumes current PX4 estimates throughout.

**CONFIRMED** The old fixed-X attitude reconstruction has a 45-degree
reference seam for six oblique cases. A C3 heading schedule and a C5 position
predecessor eliminate that nominal seam. The heading aligns with travel at
entry, then transitions to the plate approach heading over 1.5 s. Nine
explicit-pose collision and nominal actuator screens pass. The original C4
predecessor's first-command rejection is retained in c4_lead_rejected.json.

**LIMITATION** Four-second lead-in, 1.5-second yaw alignment and 3.6-second
parent motion are chosen development-family timings. Runtime terminal query
selection uses the existing state-conditioned gates. Joint online selection
of all navigation/braking/yaw durations remains pending.

## Nine native development cases

**CONFIRMED** All nine cases consumed one launch each. Six achieved qualified
first contact, separation and the original one-second stable recovery.
All nine reached measured entry roll/pitch within ±5 degrees.

| Angle | Requested speed | Measured entry speed | Contact/recovery | Final native failure |
|---:|---:|---:|---|---|
| −45° | 0.20 | 0.202 | PASS | Reference support expiry during continuation |
| −45° | 0.35 | 0.362 | PASS | Reference support expiry during continuation |
| −45° | 0.50 | 0.526 | Unreached | Entry window expired |
| 0° | 0.20 | 0.200 | PASS | Reference support expiry during continuation |
| 0° | 0.35 | 0.354 | PASS | Reference support expiry during continuation |
| 0° | 0.50 | 0.497 | Unreached | Terminal physical/family gate rejected |
| +45° | 0.20 | 0.217 | PASS | Reference support expiry during continuation |
| +45° | 0.35 | 0.365 | Unreached | Requested body rate exceeded 6 rad/s |
| +45° | 0.50 | 0.519 | PASS | Reference support expiry during continuation |

Speeds are in m/s. These are measured achieved starts, with deviations from
their nominated speeds retained. This is one development initialization per
case. Confirmation and robustness remain **NOT_RUN**.

**CONFIRMED** Six canonical contact/recovery aggregates pass. Continuation
and exact goal hold remain incomplete, so the nine original whole-run
summaries remain FAIL. Total active contact time in successful cases ranges
from 1.1 to 12.9 ms, and longest contiguous contact from 1.1 to 9.3 ms.
Repeated contacts are retained, including cases whose first-to-last contact
window is longer than their active-contact duration.

## Failure mechanisms and next prerequisites

- **CONFIRMED** The −45°/0.50 case used its 61 entry screens without
  acceptance. Its final predicted entry speed was only 0.03190 m/s, but
  tracking slack was −9.515 mm. Tracking reserve was limiting.
- **CONFIRMED** The 0°/0.50 terminal query completed in 28.02 ms and failed
  SPEED_TILT_VERTICAL_FORCE under the original physical/family gate.
- **CONFIRMED** The +45°/0.35 query's nominal rate peak was 5.93849 rad/s.
  At the rejected command, pitch correction added 0.09459 rad/s and damping
  added 0.00853 rad/s. Command norm reached 6.01296 rad/s. Preserve the
  rejection and assess feedback reserve when choosing the terminal/recovery
  timing.
- **UNKNOWN** A physically completed safe exit after query rejection.
  The existing harness stops on rejection, so no safe-exit PASS is assigned.

**INFERENCE** Keep the continuous moving-entry and yaw implementation as a
development candidate. The requested domain remains unqualified. Resolve
tracking reserve, command headroom and executed exit behavior before freezing
the confirmation strategy. The 27-launch ceiling has consumed nine launches.
The declared confirmation/perception allocations total 15, leaving three
unallocated launches under that ceiling.

## Continuation endpoint and observed hold error

**CONFIRMED** All six contact/recovery passes also adopted the 4 cm
continuation. Their controller-side estimate stayed within 10 mm from the
planned motion end and met the 2 s estimate dwell. The physical hold was
incomplete in all six original runs. The table uses the final 501 saved
4 ms rows for the error ranges and all saved post-motion rows for the
longest sampled span. The original native hold verdict also requires
stability and contact-free intervals.

| Entry | Estimate goal error, final 2 s (mm) | Actual goal error, final 2 s (mm) | Longest sampled actual in-tolerance span (s) |
|---|---:|---:|---:|
| −45° / 0.20 m/s | 1.31–4.62 | 11.48–18.69 | 0 |
| −45° / 0.35 m/s | 1.68–5.44 | 15.88–21.68 | 0 |
| 0° / 0.20 m/s | 0.51–5.12 | 20.60–24.47 | 0 |
| 0° / 0.35 m/s | 0.56–3.99 | 15.77–20.93 | 0 |
| +45° / 0.20 m/s | 1.16–4.61 | 15.82–19.36 | 0 |
| +45° / 0.50 m/s | 1.09–5.49 | 8.11–15.93 | 0.372 |

**CONFIRMED** The position difference persists when PX4 ODOMETRY and
the saved actual pose are compared at the same sample timestamp in NWU,
using each run's release registration. Its norm is 12.04–24.41 mm over
the final 2 s across the six cases. The average X component is positive
in every case (12.05–23.14 mm). A smaller positive X difference of
4.99–8.17 mm was already present at terminal adoption before first contact.
See the [per-case receipt](../../.agents/runs/m19_continuation_endpoint_01/diagnosis/receipt.json)
and [hold plot](../../.agents/runs/m19_continuation_endpoint_01/diagnosis/hold_errors.png).

**INFERENCE** The controller follows the goal in the registered estimate
frame. The estimate-to-actual discrepancy limits physical goal hold. The
data leave the relative contributions of frame registration, flow/range
estimation and post-impact motion unresolved.

**CONFIRMED** The observed stop is a separate timing defect. The last
send tick occurs 4 ms before the registered reference end and demands the
full 20 ms forecast, which exceeds that end by 16 ms. The isolated
[private runner patch](../../.agents/runs/m19_continuation_endpoint_01/continuation_endpoint.patch)
provides 20 ms of screened constant reference for that forecast. It ends
assessment at the original deadline before building the next command.
The declared geometry, 4 cm motion, 1 s settling, 2 s dwell, 10 mm
threshold and contact evaluator are the original ones.

**CONFIRMED** Zero-physics replay reproduced the six baseline stops.
Both versions recomputed the same 22,080 saved rate and collective
commands exactly. The candidate passed all original adoption gates
and computed the previously refused dispatch in 6/6 cases. Its
continuation query and adoption took 8.72–11.41 ms, under the
30 ms limit. The new tick's largest rate was 0.0736 rad/s and
its minimum collective margin was 1.394 N. The guard still refuses
forecasts beyond finite support.

The replay reused each original accepted terminal candidate and reran
terminal adoption and continuation planning/adoption. It used saved
MAVLink ODOMETRY and issued-motor history. The stored MAVLink subset
reproduced the vehicle state fields except the receiver-wide message
counter. The last assessment tick used the latest saved estimate as a
software fixture because it falls 4 ms beyond the recorded stop. No
commands were transmitted. The six physical holds retain their original
INCOMPLETE records. Fresh native and full simulation regression are
**NOT_RUN**. Compilation and 17 focused zero-physics tests passed.
See the [replay receipt](../../.agents/runs/m19_continuation_endpoint_01/replay/receipt.json)
and [focused test log](../../.agents/runs/m19_continuation_endpoint_01/focused_tests.log).

Reproduce from the repository root with fresh output directories.

```sh
study=components/rm27_non_rl/.agents/runs/m19_continuation_endpoint_01
env OPENBLAS_NUM_THREADS=1 /home/shiuhou/venvs/mujoco/bin/python3 -B \
  "$study/check_continuation.py" diagnose --output "$study/diagnosis_review"
env PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  taskset -c 4,6 /home/shiuhou/venvs/mujoco/bin/python3 -B \
  "$study/check_continuation.py" replay --output "$study/replay_review"
```

## M19 OpenVINS and relative plate replay

**CONFIRMED — Input and timing.** The archived −45° / 0.35 m/s flight supplied
4,280 original 250 Hz HIL IMU windows and the poses for 330 virtual front-camera
frames. All exposure times match IMU window-end times on the original integer
clock. The aircraft was released at 16.020 s. Ahead of release, the rendering
uses the registered fixed support pose. Afterwards each image uses the exact
saved pose. The mock monocular camera is 640 × 480, 70° vertical FOV and tilted
down 12°. It uses the existing virtual mount translation and no modeled shutter
blur. A separate rolled-camera projection check agreed with rasterized centroids
within 0.185 px. The sealed input includes pixel bytes, IMU and calibration.
Truth poses are in a separate evaluation stream. The OpenVINS run directory
binds the executable and container to the pinned upstream `69488123…`.

**CONFIRMED — Estimator.** Both runs emitted 278 consecutive poses from 16.228 s,
208 ms after release. The primary returned 231 accepted visual-update frames.
Its first update was at 17.892 s, when the position error rose from 2.61 mm on
the preceding frame to 10.56 mm. The largest gap between accepted updates was
676 ms, from 23.976 to 24.652 s across contact. The longer-support trial adds
26 images and 338 IMU samples before the original input, with all 330 common
images and 4,280 common IMU payloads checked byte-for-byte or value-for-value.
It moved the first internal state time match from 15.604 to 14.252 s. First pose
publication and first accepted visual update stayed at the same times.

| Segment | PX4 flow/range/IMU P95 | OpenVINS P95 | Longer support P95 |
|---|---:|---:|---:|
| Moving entry | 5.46 mm | 53.76 mm | 56.11 mm |
| Terminal adoption to first contact | 7.45 mm | 9.07 mm | 12.61 mm |
| Separation to end of stable recovery | 13.58 mm | 8.41 mm | 12.40 mm |
| Last 2 s of camera recording | 19.44 mm | 9.50 mm | 14.34 mm |

Each VIO translation and yaw align once to the saved pose at the first published
timestamp for offline scoring. Scale is left at one. PX4 uses the registered
world translation and interpolates only between adjacent saved state sample
times (at most 16 ms apart). The receipt also includes comparison to the actual
controller inputs, which were 4–16 ms old. The archived flight was 19.82 mm
from the continuation goal at the final camera frame and its hold remains
INCOMPLETE. The lower VIO error measures localization on that same flight.

**CONFIRMED — Plate relative pose.** The registered 100 × 90 mm effective region
on the 27.5° plate supplies four ideal, labeled corner pixels gated for field
of view, front face, depth and occlusion. Planar PnP plus the camera-to-body
transform recovers the center and outward normal to numerical precision at all
120 valid frames. 202 images have a corner outside the image and 8 fail the
positive-depth check. The three valid windows are 17.216–20.960,
22.052–23.924 and 24.548–25.016 s. At first contact (24.234 s), the last direct
measurement is 310 ms old. Using only the last observed plate and subsequent
VIO pose changes gives 2.36 mm center and 0.62 mm plane error at the nearest
saved image (24.236 s). During the earlier yaw visibility break it reaches
19.65 mm center error. At the last image it is 12.73 mm after 5.616 s without
a new plate measurement. Accuracy of an actual pixel detector remains UNKNOWN.

**INFERENCE — Admission decision.** The recording and relative geometry pass
offline. The continuous VIO position candidate fails the offline suitability
check for a full-entry aiding trial. Its early position error peaks at 57.30 mm
against 5.78 mm maximum for the time-aligned PX4 baseline in that phase. More
stationary input does not resolve the excursion. Preserve the useful late
position estimates and target-relative checks for a staged aiding design.
The next preflight should pair image update support and uncertainty with the
independent PX4 state, then test how plate-pose age is carried during occlusion.
Both noncontact SITL cases are NOT_RUN. No physics or PX4 launch occurred,
and the programme remains at 9/27. Reconciliation, the 148 sensor/replay
tests, video decode, Python compile and diff checks pass.

The study directory is
[`.agents/runs/m19_vision_replay_01/`](../../.agents/runs/m19_vision_replay_01/).
See the [onboard camera video](../../.agents/runs/m19_vision_replay_01/onboard.webm),
[error and visibility plot](../../.agents/runs/m19_vision_replay_01/vision_evaluation.png),
and [numeric receipt](../../.agents/runs/m19_vision_replay_01/evaluation.json).
The initial independently rendered longer variant differed by one grayscale
level on a few pixels at 239 overlapping camera times. Its replay is retained as a rejected
pair in `openvins_replay_independent_pixels/`. The compared longer run uses the
original pixel data at every shared timestamp.

From the repository root, replay the stored sensor input to a new directory
and regenerate the paired metrics from the retained runs.

```bash
repo=$PWD
study="$repo/components/rm27_non_rl/.agents/runs/m19_vision_replay_01"
python=/home/shiuhou/venvs/mujoco/bin/python3
scratch=$(mktemp -d "$study/review.XXXXXX")
(
  cd "$repo/components/rm27_vio" || exit
  OPENBLAS_NUM_THREADS=1 taskset -c 4,6 "$python" -B -m tools.openvins.recording_replay \
    --recording "$study/camera_input/recording" \
    --parameters "$study/camera_input/parameters.json" \
    --estimator-config "$study/tuning.yaml" --runtime "$study/runtime.json" \
    --output "$scratch/openvins_replay" --rate 0 --timeout-s 180
)
OPENBLAS_NUM_THREADS=1 taskset -c 4,6 "$python" -B "$study/evaluate_replay.py" --output "$scratch"
```

From `components/rm27_vio`, run
`MUJOCO_GL=egl OPENBLAS_NUM_THREADS=1 taskset -c 4,6 "$python" -B "$study/make_recording.py" --output "$scratch/camera_input"`
to repeat the virtual capture. Use `--warmup-frames 74` for the longer
pre-render and `--extend-from PRIMARY PRERENDERED` to keep the identical
overlapping bytes. The [build receipt](../../.agents/runs/m19_vision_replay_01/build-manifest.json)
and VIO [headless build instructions](../../../rm27_vio/tools/openvins/headless/README.md)
identify the required PC runtime.

## 碰前視覺與 M19 的下一個候選

| 論文做法與實驗條件 | RM27 採納的研究方向 | 用什麼證據判斷 |
|---|---|---|
| Ji 等在跟隨平台後依指令進入停棲，以 VICON＋IMU 供應自機狀態，聯合調整軌跡時長、末端切向速度與推力。[Fast-Perching §V](https://arxiv.org/pdf/2203.01061) · [作者程式](https://github.com/ZJU-FAST-Lab/Fast-Perching/blob/d4c0a7e66d9fa9939171b01b96fb4a4fb7cb577b/src/traj_opt/src/traj_opt_perching.cc) | 讓 Non-RL 依當趟狀態選擇減速與轉姿時機。 | 比較同一起點的候選能否同時通過首觸速度、回授所需角速率、馬達餘量及碰後恢復檢查。 |
| Lu 等用 AprilTag 看平台、用動捕估自機。Normal-I 累積有效辨識才加速，失視後預測移動平台，讓策略知道已失視多久。[PerchRL v3 §III-C、IV-C2](https://arxiv.org/html/2606.03441v3) | RM27 的板固定。保存最後可靠的板心、法向與曝光時間，以自機位姿增量更新相對位置，重見時檢查預測與新觀測的差。 | 在不同姿態與失視時長下量板內、法向誤差，找出仍有接觸餘量的條件。 |
| Paneque 等用視覺慣性方法定位線、外部追蹤估自機。進場軌跡主動改善視角，末段降低視野代價，同時保留碰撞限制。恢復從名義停棲狀態規劃。[原文 §V–VI](https://arxiv.org/pdf/2202.06434) | 進場時多爭取可靠觀測，轉成機腹朝板姿態時容許已驗證的短暫失視。 | 分別量最後觀測至首觸的誤差、實際分離與回穩後重新觀測的時間，以及重新觀測能否改善續飛保持。 |
| Gao 等以粗相對 GPS 加精細視覺標誌定位目標，保留 DJI 自機定位。可視性實驗依末段姿態選前視或下視相機，再比較軌跡。[原文 §VII-D、VIII-A](https://bbbbigrui.github.io/pdf/yuman2023tro.pdf) | 讓綠燈提供搜尋方向，讓接觸面識別提供有尺度的幾何。以 RM27 的相機外參、入射角與航跡比較視野。 | 量碰前最後可靠定位的時刻，以及只看見部分板面時能否估準法向。理想四角回放和實際辨識各自記錄。 |

**已測。** 在 −45°／0.35 m/s 的 330 個原始相機時刻，只改虛擬鏡頭俯角，保持相同相機中心、內參與機身姿態。以正面、正深度和全部四角在畫面內為條件。12° 的逐幀結果與原含遮擋檢查的有效旗標全數相符。其他俯角只計理想針孔投影，未渲染、未檢查遮擋、模糊或辨識品質。角度是比較用假設。[重現投影](../../.agents/runs/m19_view_projection_01/project_views.py)

| 鏡頭下傾 | 四角同時入鏡 | 首觸時距上次四角入鏡 | 首觸時距上次板心入鏡 |
|---|---:|---:|---:|
| 12° | 120/330 | 310 ms | 258 ms |
| 45° | 137/330 | 830 ms | 206 ms |
| 90° | 0/330 | 無樣本 | 154 ms |

**建議實作，待驗。**

1. **先比較板面相對定位。** 沿用 `evaluate_replay.py` 的板面 PnP 和既有同趟 IMU、PX4、OpenVINS。綠燈提供搜尋方位，板面辨識提供有尺度的板心、法向、區域與曝光時間。把同一筆最後可見觀測分別用 PX4 和 OpenVINS 的位姿增量推到當前時刻。另做只信最後一筆相對位置的對照。按操作階段、失視長度、觀測角度報告法向／板內／姿態誤差與最壞樣本。只給估測器當時可取得的資料，真值留給評分。先在本例開發，再放到其他保存起點驗證。
2. **讓規劃器比較可見性與可恢復性。** 在私有 runner 的 `FixedTargetLive.entry_screen` 篩選查詢時機，在 `fixed_target_query.query` 篩選候選並於採用時重查。保留真實曝光時間、估測 epoch 與外參版本；靜態地圖原有的 `replace(self.target, timestamp=apply)` 不宜替相機觀測刷新時間。先用少數可行的 yaw 起始時機、減速時長與末段時長，沿各候選投影板面特徵，預估最後可靠觀測至首觸的間隔。把該間隔的誤差範圍與機腹接觸區餘量比對，同時檢查修正角速率、推力、淨空、碰後恢復和 30 ms 時限。採用前餘量不足時繼續引導或制動重看；採用後的短暫失視需由已驗證的末段與退出策略涵蓋。全程沿用現有接觸與保持評分。
3. **比較改動的效果。** 先固定航跡比較估測，再固定估測比較候選；航跡一旦改變，需新閉環模擬才能判斷飛行成敗。按原 DESIGN 的 ±3 mm、±1°、多 20 ms 延遲及採用前失視逐項施加。先驗證六個已通過接觸／恢復的案例與三個早期失敗，之後才進非接觸 SITL 配對。規則凍結後，以原確認集評估泛化。物理上的 4 cm 續飛、10 mm 內保持 2 s 與合格接觸／恢復分別報告。

## Hardware preparation

The integration input table and hardware migration checklist are in DESIGN.
The simulator still uses the source-identified 142 g model. The user's
160 g, 135 × 125 mm aircraft needs COM, inertia, geometry, actuator mapping
and firmware/parameter identity from the flight-data owner. Metric visual
plate pose, timestamps, uncertainty and marker/camera transforms remain
unqualified inputs.

The first hardware milestone is qualified first contact, subject to the
concrete post-contact handling arrangement and separately authorized flight.
M22 preparation is documented. Hardware execution remains NOT_RUN.

## Evidence and reproduction

The study root is components/rm27_non_rl/.agents/runs/m19_multidirection_01/.
It contains development.json, confirmation.json, perception_stress.json,
screen.json, heading_probe.json, moving_entry_probe.json, native_results.json
and native_approaches.png. Each angle/speed directory retains registration,
preflight, budget, native logs and original path_inverse streams.

Reusable code lives in rm27_non_rl/entry_scenarios.py and heading_schedule.py.
The private runner adds moving_entry.py and consumes its heading in nominal
commands and attitude feedback. Historical O18 remains the baseline source.

From the repository root, results can be summarized without new flight using

```sh
PYTHONPATH=.:components/rm27_non_rl:components/rm27_sim \
  /home/shiuhou/venvs/mujoco/bin/python3 \
  components/rm27_non_rl/.agents/runs/m19_multidirection_01/assess.py
```

**CONFIRMED** Focused contracts pass 163 tests. Full Non-RL regression passes
784 tests. Simulator/M3 and contact adapter regression passes 64 tests and
four subtests. Compilation and git diff --check pass.

## M20 分離後的定位回放

−45°／0.35 m/s 案例最後一次有效板面影像在 25.016 s。以這一幀為起點，到 30.632 s 共 109 個相機時刻。三種方法使用同一筆理想四角觀測。末幀距觀測 5.616 s，板心在機身座標的誤差分別為沿用原值 135.057 mm、PX4 位姿增量 36.045 mm、OpenVINS 增量 12.730 mm。此段 VIO 板心結果與原始回放逐樣本吻合。VIO 使用影像時刻輸出的離線解，不含實際傳輸延遲。

另以已註冊的固定板心反算自機位置。曝光時最新可用的 PX4 姿態樣本已有 16 ms，得到的自機初始位置偏差為 12.734 mm。等 4 ms 收齊包住曝光時刻的估測樣本，用曝光時刻的姿態初始化，偏差降至 2.831 mm。再以同一 VIO 位移推算，最後 2 s 相機資料的 39 筆自機位置誤差由 12.227–12.633 mm 變成 11.207–12.318 mm。這些數字是定位誤差；續飛目標誤差及原保持判定另行保存。真值僅用於事後計分與姿態敏感度核對。當趟的原運動未改變。

重現命令（從 Non-RL component 執行）：

```sh
/home/shiuhou/venvs/mujoco/bin/python3 .agents/runs/m20_recovery_estimation_01/compare.py
```

[逐幀結果](../../.agents/runs/m20_recovery_estimation_01/comparison.csv)。私有 runner 已套用既有的續飛尾端修正。閉環評估未執行。

六趟已回穩案例另以 PX4 原始取得時刻對齊，逐軸比對「自續飛採用後的估測位移」與同時段的實際位移。末 2 s 的逐趟最大位移差為 5.36–7.02 mm；改由 4 cm 移動結束後第一個估測樣本起算，為 3.32–4.36 mm。這是相對位移診斷，絕對位置基準仍需獨立量測。重現用同目錄的 `hold_displacement.py`。[六趟結果](../../.agents/runs/m20_recovery_estimation_01/hold_displacement.csv)

## M20 非接觸平移制動候選

私有候選在平地 3 m 平移任務的減速計算中使用當趟 PX4 速度在航線上的分量，保留原加速度、位置追蹤及起飛檢查。以舊非接觸航次 autonomy-first-flight-03 的 334 拍實際估測與時鐘回放，原版位置命令逐值重現。候選位置命令最大變化 6.856 mm。最後 20 cm 首次減速在兩版都是 14.716 s。離線命令差異不能判定實際位置保持改善。

預登記兩次非接觸 SITL（先基線、成功後候選）。兩個啟動前環境錯誤已保留，原因依序為已裝 Runtime 不支援 actuator_recorder、本地封裝遺漏 flow 模組。以當前本地 PX4 橋接程式完成一次原生基線啟動。數值光流／測距、無磁、外部視覺關閉；基線保持未解鎖，PREFLIGHT 在 5.006 s 失敗。末筆距離 0.02 m，設定要求至少 0.08 m。候選原生 NOT_RUN。保留原標準。與 M19 的空中入口及接觸案例各自記帳。

[候選差異](../../.agents/runs/m20_noncontact_brake_pair_01/candidate.patch) · [回放](../../.agents/runs/m20_noncontact_brake_pair_01/replay.json) · [原生基線](../../.agents/runs/m20_noncontact_brake_pair_01/baseline_flight_v3/summary.json)。從本目錄執行 `python3 -B .agents/runs/m20_noncontact_brake_pair_01/replay_brake.py` 可重現命令比較。

### M20 空中非接觸煞停速度對照

142 g 模型由空中支撐釋放，自行加速。每組兩趟共用相對停點，使用 PX4 光流／測距估測。固定版時長 1.2 s。自適應版依查詢當刻的前向速度與剩餘距離選時長，三組分別選了 1.565、1.059、0.927 s。用物理真值離線評分。以下每格為固定／自適應。

| 設定速度 m/s | 查詢實速 m/s | 持續低於或等於 0.12 m/s 所需秒數 | 最大前向過衝 mm | 末兩秒三維位置誤差 P95 mm |
|---|---|---|---|---|
| 0.20 | 0.213 / 0.212 | 0.872 / 1.060 | 2.80 / 5.19 | 13.46 / 11.82 |
| 0.50 | 0.501 / 0.500 | 0.876 / 0.808 | 0.06 / 0.50 | 14.27 / 12.07 |
| 0.80 | 0.804 / 0.799 | 0.868 / 0.740 | 2.63 / 3.32 | 13.82 / 17.46 |

6/6 完成 7 s 空中試驗，規劃用時 7.58–8.85 ms。0/6 通過 10 mm 內連續保持 2 s。六趟末兩秒平均高度均偏高 9.57–11.83 mm。保留固定版作基線。每條件只有一趟，下一步先對齊已存高度估測、實際高度與參考。此批未融合 VIO，未評估接觸任務。

離線重算可在本次[實驗目錄](../../.agents/runs/m20_fast_noncontact_brake_01/)使用 MuJoCo venv 的 Python 依序執行 `score.py` 與 `plot.py`。每趟的 registration、budget、原始 frames、replan 和 summary 均保存在各自子目錄。[實作差異](../../.agents/runs/m20_fast_noncontact_brake_01/candidate.diff) · [逐趟數據](../../.agents/runs/m20_fast_noncontact_brake_01/results.csv) · [速度與位置曲線](../../.agents/runs/m20_fast_noncontact_brake_01/stopping.png)

### M20 空中煞停的高度估測

六趟最後兩秒，控制器看到的平均高度偏差為 −1.25 至 +1.21 mm，實際則高出 9.58–11.86 mm。離線用當趟 PX4 測距相對釋放時的變化估算高度，六例的絕對誤差 P95 均下降（12.33–15.67 → 4.12–8.96 mm）。保留此方法作非接觸保持階段候選，閉環保持效果待驗。

每趟 501 個控制時刻。使用實際命令附帶的原始里程計來源時刻插值物理高度。分別以釋放時實際高度及規劃器的固定終點高度為零點，PX4 釋放時 local_position 與規劃零點相差至多 0.161 mm。末兩秒參考高度固定。候選使用 ULog distance_sensor 的發布時間，只取過去 0.5 秒平均，減去釋放前同長度的平均。沒有用真值校正，也沒有把輸出送進控制器。這是平坦地面近水平保持時的測距位移，對傾斜或地形變化未驗證。現有六趟仍為保持 0/6。下一次以固定時長做非接觸閉環對照，保留原三維 10 mm、2 s 門檻。

重算：用 MuJoCo venv 的 Python 執行 [replay.py](../../.agents/runs/m20_noncontact_height_01/replay.py)。[逐趟數據](../../.agents/runs/m20_noncontact_height_01/height.csv)
