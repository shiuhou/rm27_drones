# RM27 全倉庫研發進度與研究背景

> 本檔為主倉庫指定之跨倉庫總覽（可單獨分享給 ChatGPT），只保留現行基線、最新結論、已知限制與缺口；歷史逐日批次與詳細附錄已歸檔至 [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md)。

## 最新進展摘要（截至 2026-11-18）

- **G0 共用 Navigation → Handover（2026-11-18）：** 已實作 `rm27_exchange/` Snapshot、登錄准入檢查、`HandoverProtocol`（`REQUEST/ACCEPT/ADJUST/ABORT/ACK/TIMEOUT`）、Scenario Set v1 與跨程序測試。相同 Snapshot 可於各自既有環境建立 RL／Non-RL 原生資料型別（僅合成離線型別驗證，未執行策略、控制器或物理）。三筆真實導航移動紀錄與九筆 ULog 姿態保留來源與缺項，**完整 Handover Dataset 仍 `BLOCKED`**。80 項 Contract／G0 測試在原配置本機環境全過，歷史 full-worker 回歸仍被既有 source lock 阻塞；詳見 [.agents/docs/G0_HANDOVER.md](.agents/docs/G0_HANDOVER.md)。
- **RM27 Non-RL（2026-11-14）：** 協同七階減速與 6 趟原生配對（`straight_contact_03`–`08`）達成進場與合格首觸 PASS（1.8426 s 後底片首觸，法向 ~0.07160、切向 ~0.04306 m/s），但皆在 2.0454–2.0702 s 觸發原 0.95 m/s 速度上限終止，**連續恢復 FAIL**。追加 `straight_contact_09_diagnostic`（2.0 m/s 診斷上限）證實 0.95 m/s 是配置上限而非物理極限（2.0564 s 峰值 1.032029 m/s、2.215 s 降回限額內、2.650 s 符合原穩定條件），但 2.9056 s 越過原 x 下界 10.8861 m 而停止（僅觀察到 0.2556 s 穩定段），**正式任務仍 FAIL、完整 1 秒恢復未證實**。唯一進度在 `components/rm27_non_rl/.agents/plans/plan_asm2_autonomous_handover_01.md` §0。
- **共用契約 Phase 2（2026-11-13）：** `contracts/v0.1.0/` 包含 6 份 Draft 2020-12 schema 與 39 份合成樣本，離線結構與合成語義驗證 PASS（18 正例通過、10 結構與 11 語義反例拒絕）；消費端執行期相容性仍待驗證。
- **ASM2 共用模型（2026-11-11 / 11-14）：** ASM2 v1.0.0（142 g，簡化版 3,522 碰撞幾何／15 接觸片）已登記至 `data/shared_aircraft/`；另 ASM2 132.6 g `quad-132p6g` v0.1.0 完成 5 個留段開迴路重播（17.8 s），世界垂直加速度 RMSE 9.65–14.94 m/s²，尚未重現多秒實機響應。
- **Onboard／Tracking（2026-11-11 – 11-14）：** **RK3576 是唯一現行機載平台，M3C 停止使用**；`ONB-ARCH-02` 軟體 Gates A–J ACCEPTED；`ONB-NAV-01`（PC live/replay 航向收斂至 0.0971°、保持 5.004 s，定位仍用 GT-generated ODOMETRY）與 `ONB-PERCEPTION-02`（RK3576 720p 60.084 s／1,281 幀，19 幀人工覆核中 16 幀零候選、Recall/F1 為 0，3 幀補充樣本 IoU 0.933–0.990）均為 `PARTIAL`。

---

## 1. 先讀這一頁

現行研究目標（2026-11-11 使用者澄清）是**無人機透過視覺辨識定位目標裝甲板，以相對板面的指定姿態用機腹接觸片受控接觸，接觸後分離並恢復穩定飛行與狀態估測，再以視覺重新辨識目標**。綠燈提供定位線索，實體接觸面是登記的裝甲板。單次接觸與恢復先分開驗收，同架次重複接觸是後續整合里程碑。

目前不是一套已完成真機驗證的系統，而是多條研發線各自取得有限證據：

| 研發線 | 已有能力／結果 | 還不能宣稱 |
|---|---|---|
| 跨倉契約與 G0 Handover | 六份 `0.1.0-draft` schema、離線適配器、`HandoverProtocol` 與原生型別建構（合成）通過 | 真實導航資料集就緒（`BLOCKED`）、執行期閉環相容或實機精度 |
| 新場地 + Ver2 仿真（Sim） | 零推力起步、原生機庫起飛、完整場地繞行，到裝甲前保持前飛的交接狀態；三個名義速度通過 | 已在新場地完成指定姿態接觸、恢復、返航與落庫 |
| RM27 Non-RL（ASM2） | 連續感測估算管線與帶速交接、進場及合格首觸 PASS | 完整 1 秒撞後穩定恢復、無特權可靠恢復或真機感測 |
| RL | 獨立 `state_flight_working_v1` PPO baseline 通過 Hover 19/19、±0.20 m Shift 4/4；E0／E1-A BPTT 工程接口通過 | 新 Ver2 受控接觸已學會（Stage 1-A 0/19）、多 seed 穩健或直接 body-rate 內環 |
| PX4 | 真實 PX4 v1.17 SITL；舊 150 g proxy 單次完整圖像引導任務與 Ver2 短程起降各 1/1 | Ver2 新場地完整任務、真實 VIO 或實機部署 |
| VIO / SLAM | OpenVINS 路線與 PC 候選診斷；RK3576 KLT 前端量測 | 相機–IMU 時序標定通過（`VIO-P`/`S0` 仍 `PARTIAL`）、板端完整 SLAM 實時 |
| Tracking / Onboard | 1.3 m 視覺閉環停距（PC/SITL，合成定位）、RK3576 `ONB-ARCH-02` 軟體架構 PASS | RK3576 實板綠燈召回率（`ONB-PERCEPTION-02` 抽樣 Recall 0）、15–25 m 捕獲或端到端延遲 |
| MJCF | 飛機／機庫／場地資產、3,522 簡化碰撞與可動基地滑台 | 可見幾何全部具有經驗證碰撞，或材料參數已實測 |

**最重要的閱讀原則：不同飛機、場地、控制器、導航輸入、驗收門檻的成功不能相加成完整能力。** 仿真真值不是相機定位；錄製輸入精確回放不是另一次獨立閉環飛行；動畫不是物理驗證。

## 2. 證據標記與整理原則

- **本次核對**：直接讀取現有檔案、Git 狀態或結果 JSON。
- **既有紀錄**：引自原報告或活動計畫的歷史結果；更早期的批次紀錄見 [歸檔快照](docs/archive/report_history_2026_11.md)。
- **工程假設**：為建模或研究指定的值，不是實測。
- **未完成／未知**：沒有相應證據，或原驗收仍未通過。

## 3. 倉庫架構與在哪裡工作

以工作區根目錄為基準：

| 本地位置 | GitHub repository | 職責 |
|---|---|---|
| 根目錄 | `shiuhou/rm27_drones` | 跨組件契約（`contracts/`、`rm27_exchange/`）、版本釘選、整合 CLI（`rm27/`）與歷史研究 |
| `components/rm27_RL/` | `shiuhou/rm27_RL` | 訓練環境封裝、reward、policy、訓練／評估、RL Docker |
| `components/rm27_non_rl/` | 總倉擁有的本地 component | RM27 Non-RL 傳統規劃、引導、估測與恢復 |
| `components/rm27_sim/` | `shiuhou/rm27_sim` | 共用原生物理（`packages/physics/`）、場景、合成感測、scorer、viewer 與回放（`rm_uav_mujoco` 為兼容 symlink） |
| `components/rm27_drone_px4/` | `shiuhou/rm27_drone_px4` | PX4 固件介面、SITL、估計器與飛行任務整合 |
| `components/rm27_vio/` | `shiuhou/rm27_vio` | OpenVINS、相機／IMU、時序、定位驗證 |
| `components/rm27_slam/` | `shiuhou/rm27_slam` | 局部地圖、失鎖重定位及地圖輔助重新搜尋（單目研究基線） |
| `components/rm_mjcf/` | `CosmosMount/rm_mjcf` | 可重用 MJCF 與 runtime meshes／場地資產 |
| `components/rm27_tracking/` | `shiuhou/rm27_tracking_rk3576` | RK3576 通用影像採集、預處理、時鐘來源與回放 |
| `rm27/perception/vision/maixcam2_dart_vision` | `blademaster679/maixcam2_dart_vision` | 歷史 M3C Tracking 來源、回放及既有 P1 detector 建置來源 |

主倉庫另外保留 ArduPilot、`ardupilot_gazebo`、舊 RMUC2026 場地與凍結 G1 baseline（`rm27/autopilot/baselines/`）等 submodule。`baselines/` 僅作為研發線交接與證據索引。

## 4. 主倉庫任務與硬體基線

### 4.1 機型與場地

- **現行開發場景（Ver2）：** 使用者報告含電池 **150 g**（`configs/drone_v2.json`），CAD 約 114 × 114 × 45 mm，另加 30 × 65 × 5 mm 核心板包絡；開發場地為可動基地（`rmuc2027_moving_base_mjcf`）。
- **歷史根基線（180 g / RMUC2026）：** `configs/drone.json` 與 `configs/scene.json` 保留給舊 180 g（120 × 120 mm）與靜態場地重現。
- **共用 ASM2：** `data/shared_aircraft/` 指向 `components/rm_mjcf/rm27_asm2_mjcf`（142 g v1.0.0／簡化碰撞 v0.1.0）；機庫來源 `dock.STEP`，`base2.STEP` 目前僅作視覺審核。

### 4.2 已知與未知

- **飛控與動力：** 歷史清單為 1103 9600KV、2 吋槳、MicoAir743v2-AIO-35A、MTF-02P；使用者於 2026-10-31 明確 **同時排除 GNSS 與羅盤導航**，並提供電池規格 **2S／520 mAh／95C**（實機重量、內阻與真實電壓曲線待量測；`1031.param` 設 `BAT1_CAPACITY=470` 為 90% 保守容量設定）。
- **機載運算與視覺（2026-11-11 決議）：** **RK3576 + OS04A10** 為唯一現行平台，M3C 停止使用。
- **未校準工程假設：** 質心、慣量、推力曲線、40 ms 馬達時間常數、單馬達 1.103625 N 上限、0.018 m 偏航係數與剛性接觸參數仍屬估計值，不可直接寫入真機飛控。已有之 `1018.param` / `2026_10_18_px4.ulg` 仍待完整實機對應與環境核對。

### 4.3 驗收層級

- 根 `docs/MILESTONES.md`：`S0`（歷史 ArduPilot 10/10 真值輔助短程起降）`passed`、`S1` `partial`、`S2–S5` `pending`、`S6` `deferred`。
- 根級恢復門檻（角速率 ≤30°/s、速度 ≤0.3 m/s、保持 1 s）與局部 impact study 門檻不同，不可混用同名編號。
- 「>10 m/s」來自 RMUC2026 42 mm 彈丸規則，**不是已確認的 RM2027 無人機撞擊要求**。

## 5. Sim：目前最前沿的進度

### 5.1 新完整場地：已到移動交接，尚未撞擊

Ver2 從新場地負 XY 原生機庫零推力沉降 0.5 s 後起飛，升至 2.3 m、外繞、下降，到達裝甲前約 `(9.9561, 0, 1.579)` m 的持續前飛交接位置（headless、MuJoCo truth feedback、工程控制器）。`full_field_approach_ground_v1` 與 `repeat` 兩份摘要內容 SHA-256 相同，均通過三個名義速度（0.5 / 1.0 / 1.5 m/s）：

| 名義速度 | 全段時間 | 最後 0.5 s 最大位置誤差 | 最後 0.5 s 最大速度誤差 | 全程最大傾角 |
|---|---:|---:|---:|---:|
| 0.5 m/s | 33.60 s | 1.030 mm | 0.000245 m/s | 3.244° |
| 1.0 m/s | 19.05 s | 4.679 mm | 0.002443 m/s | 14.587° |
| 1.5 m/s | 14.20 s | 23.982 mm | 0.024979 m/s | 22.978° |

限制：支承仍依賴 CAD 未包含的 9 mm 工程底球（z = −44.5 mm），尚未進入觸板，碰撞檢查為 1 ms 取樣而非連續掃掠。

### 5.2 歷史局部接觸與恢復

- 局部凹槽試驗台 `mission_v2` 達成 soft/hard 各 20/20 名義重啟 + 50/50 物理擾動（共 140/140）；原 `mission_v1` 僅各 22/50。但局部凹槽平台與固定初始姿態不等於新完整場地任務。
- 下一個整合缺口：從 1 m/s 交接完整狀態接入新場地已登記裝甲面，串接接觸、脫離、恢復、重獲目標與二次接觸。

## 6. RL：自主末端控制研究

工作位置 `components/rm27_RL/`。現行主線為 **PerchRL-style Two-Stage PPO**（先從固定平台前穩定懸停接管學會自主接觸，後續再做處理後視覺／定位微調，不模仿 teacher action）。

- **基礎飛行突破（2026-11-05）：** `state_flight_working_v1`（PPO 輸出推力與小角度姿態經固定姿態迴路轉為 CTBR）在獨立非接觸 flight probe 通過 **Hover 19/19、±X/±Y 0.20 m Shift 4/4**（名義物理單 seed baseline）。
- **受控接觸與直接 CTBR 難點：** Stage 1-A（β=1 與 β=0.1）均為 **0/19**；State Flight Probe A/B/C（直接 CTBR PPO）皆 **0/23**（對照組傳統 PD 5/5），只讀診斷指出策略存在未學會閉環位置糾偏與推力／偏置問題。
- **可微物理支線（E0 / E1-A）：** E0 解析代理在 5–640 ms 窗口與 MuJoCo 一致性通過；E1-A 80 ms 短窗口 BPTT 完成 3 次 actor / 6 次 critic 最小更新（工程 PASS、I4 任務 0/9；E1-B 尚未執行）。
- **歷史指標參考：** G2 informed reset 達三 seed 9/9、8/9、9/9（各自 heldout 50/50），但跨 seed 與 curriculum（X15–X18）仍不穩；詳見 [歸檔快照](docs/archive/report_history_2026_11.md#二rl-stage-1-aflight-probee0e1-a-詳細診斷紀錄2026-11-02-至-2026-11-05)。

## 7. PX4：固件遷移與 SITL 狀態

以組件的 `PX4_MIGRATION_CLOSEOUT.md`、`PX4_VER2_TRIAL.md` 為準。使用真實 PX4 v1.17（`d6f12ad1`）、HIL bridge、EKF2、Offboard、LAND 與自動 disarm：

| 路徑 | 既有結果 | 限制 |
|---|---|---|
| 舊 150 g proxy 完整任務 | 圖像進場、低速觸板、恢復、AprilTag 回庫、降落停槳，162.952 s 單次成功 | 1/1 非可靠性批次；2–3 g 相機未計入；非 Ver2 |
| Ver2 短程 SITL | 起飛、10 s hover、0.12 m 平移、LAND／disarm，79.896 s 單次成功 | synthetic ODOMETRY→EKF2，非真實 VIO 或基地任務 |

較激進的 teacher/hybrid holdout 僅 1/14 與 9/14，不可拿低速圖像名義 PASS 宣稱高速接觸已移植。

## 8. VIO 與 SLAM

- **VIO（`components/rm27_vio/`，OpenVINS 主線）：** VIO-P 與 S0 仍 **`PARTIAL`**。candidate04 診斷已定位 ULog overwrite 缺口，但 11,788 積分平均 196.33 Hz 且仍有缺口，未達 ≥200 Hz 與 1 cm 驗收；相機–IMU 外參與時偏、曝光／PTS 語義與板端資料仍待補齊。
- **SLAM（`components/rm27_slam/`）：** 獨立單目起步包；板端 KLT 稀疏前端可達 ~29.33 FPS（336×190）或 ~10.09 FPS（672×380），**不代表完整 SLAM 後端實時性**；後端記憶體、尺度穩定性與飛行可用性仍未知。

## 9. Tracking 與 Onboard 視覺

現行 Tracking 平台為 **RK3576**（`components/rm27_tracking/`、`shiuhou/rm27_tracking_rk3576`）；舊 M3C 結果僅作歷史參考。

- **PC / PX4 SITL 視覺閉環（2026-11-08）：** `visual-standoff-hangar-top-1p3m-001` 從機庫承托面起飛 1.3 m，將原生 MuJoCo RGB 送入舊 P1 `GreenLightDetector::process()` 修正航向並於綠燈前停距 **1.012175 m**（連續合格 5.004 s）。但**定位仍依賴靜態地圖與合成 ODOMETRY**，且開頭 23.3–30.0 s（距離約 12.66 m、目標 1–2 px）有連續未確認幀，不能視為連續追蹤品質 PASS。
- **RK3576 實板診斷（2026-11-12 – 11-14）：** `ONB-PERF-02/06` 量到並行 VIO 回放即出現 50 ms 超期，無風扇 116 s 達 70.23°C；`ONB-PERCEPTION-02` 原生 720p 實拍 60 s 人工覆核中，16 幀抽樣因局部綠色支撐不足全部遭外觀驗證拒絕（Recall 0），10–25 m 與遮擋資格為 `NOT_RUN`。更多早期錄製與四片真片回放數據見 [歸檔快照](docs/archive/report_history_2026_11.md#三trackingpx4-sitlsim-相機資料鏈歷史紀錄2026-10-29-至-2026-11-08)。

## 10. MJCF 與可動基地

新場地來自 `rmuc2027_mjarena`（`ffd1eb7` 系列），藍方綠燈、上裝甲與支架沿滑台移動（±0.3005 m 行程），下方斜裝甲固定。表面幾何對齊審核誤差裝甲 <0.001 mm、燈 <0.058 mm；薄殼在 5 m/s 有限步長下仍可有約 5 mm 穿透。四架 Ver2 靜置 2500 steps 最大穿透約 0.2314 mm，不代表多機協同能力。

## 11. 歷史研究重點摘要

- **S0 與走廊：** 舊 180 g ArduPilot S0 10/10 名義短程起降通過；走廊兩次完整往返（~594 s）最大路線偏差 ~14.5 mm（真值輔助、不含觸板）。
- **Teacher 與蒸餾：** 純 action BC/DAgger 閉環 0/18；有效架構為「學習 B-spline reference + 模型 feedback/recovery」。Phase 4 真 ArduPilot EKF 接觸誤差 82.72 mm 撞 rim 失敗；Phase 5 synthetic external-nav→EKF holdout 達 9/12。
- **飛鏢攔截與動畫：** `research/Darts/` 與概念動畫為運動學／簡化研究，不等同實機攔截或物理穩定性證據。

## 12. 優先研究問題與目前缺口

1. **ASM2 Non-RL 撞後連續恢復：** 解決離板分離時序與速度包絡矛盾，驗證無 GT 特權之撞後估測與 1 秒穩定恢復。
2. **支承與接觸件合理性：** 實物底部件尺寸與停放支承需對齊真實 CAD，避免依賴仿真底球。
3. **動力辨識：** 以實飛 `.BIN`/`.ulg` 與推力台量測辨識質量、慣量、推力、40 ms lag 與 yaw 係數。
4. **RL Stage 1 受控接觸：** 在固定懸停起點上解決探索尺度、reward 信用分配與合法接觸幾何問題。
5. **RK3576 導航與目標觀測：** 修復綠燈外觀濾波低召回率、完成 15–25 m 距離測試、Camera–IMU 外參與時鐘標定及散熱／CPU 排程驗證。
6. **PX4 固件整合：** 在同一 Ver2 機型與場地上逐步以真實 VIO／追蹤取代合成 ODOMETRY。
7. **可重複性與擾動：** 保留所有失敗樣本與固定門檻，區分名義重複、擾動測試與錄製回放。

## 13. Git、本地資料與 GitHub 的差距

- **分支／子模組狀態：** 主倉庫工作區包含尚未全面同步遠端 `main` 的研發提交（如 `astra/research` 上的 G0 契約與 Non-RL 拆分），而獨立 clone 預設不會自動初始化 submodule，亦不含 `artifacts/`、CAD、原始日誌、checkpoints 與虛擬環境。
- **兼容性說明：** `components/rm_uav_mujoco` 保留為指向 `rm27_sim` 的相容 symlink；`data/shared_aircraft` 指向 `components/rm_mjcf/rm27_asm2_mjcf`（需先初始化 `rm_mjcf` 並確認 payload hash）。

## 14. 以後如何維護這份報告

- **固定總覽位置就是根目錄 `report.md`，持續更新同一檔案，不新增 `report-v2` 類編號副本。**
- 各研發線詳細進度與待辦仍由所屬 repo 的活動計畫 `§0` 維護；詳細歷史逐日診斷移至 `docs/archive/`，保持 `report.md` 精簡且可單獨分享給 ChatGPT。
- 每項結論須清楚標示機型／場地、導航／控制來源、分母與失敗案例，區分實測與工程假設。

## 15. 來源索引與可重現邊界

| 主題 | 主要來源 |
|---|---|
| 全局範圍／啟動／職責 | [README.md](README.md)、[START_HERE.md](START_HERE.md)、[AGENTS.md](AGENTS.md)、[docs/INTEGRATION.md](docs/INTEGRATION.md)、[docs/REPOSITORY_MAP.md](docs/REPOSITORY_MAP.md) |
| 契約與 G0 交付 | [contracts/v0.1.0/README.md](contracts/v0.1.0/README.md)、[.agents/docs/contracts/README.md](.agents/docs/contracts/README.md)、[.agents/docs/G0_HANDOVER.md](.agents/docs/G0_HANDOVER.md)、[.agents/docs/PHASE4_OFFLINE.md](.agents/docs/PHASE4_OFFLINE.md) |
| 里程碑與硬體基線 | [docs/MILESTONES.md](docs/MILESTONES.md)、[docs/REAL_HARDWARE.md](docs/REAL_HARDWARE.md)、[configs/real_hardware.json](configs/real_hardware.json)、[configs/drone_v2.json](configs/drone_v2.json) |
| Non-RL／Sim／RL／PX4／VIO／SLAM／Tracking | `components/rm27_non_rl/README.md`、`components/rm27_sim/README.md`、`components/rm27_RL/README.md`、`components/rm27_drone_px4/README.md`、`components/rm27_vio/HANDOFF.md`、`components/rm27_slam/docs/STATUS.md`、`components/rm27_tracking/README.md` |
| 歷史批次紀錄與舊 Hash 清單 | [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md) |
