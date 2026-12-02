# PX4 自主任務：資料搜查與 RM27 採用建議

查閱日期：2026-11-30（Asia/Shanghai）。本輪工作是公開資料搜查、原碼核對和學習筆記；下方建議尚未採入正式需求，也沒有執行新仿真、上板或飛行。來源優先採 PX4／MAVLink 官方文件及原作者專案；論壇作問題線索，不代替版本相符的原碼與測試。

## 先回答現在的方向是否合適

**適合。首飛保留「RK3576 執行任務，PX4 負責估測和飛行控制」的分工，以本地位置 Offboard 完成起飛、沿初始機頭方向移動及降落。** 官方已提供這條路線的控制介面、測試範例、失效處理和日誌工具。現在最有價值的工作是把它們接到既有驗證流程，而不是為了自主飛行先重寫控制器或改用另一套中介軟體。

本倉當前目標是 142 g ASM2（含線與螺絲、COM 沿用 ASM2）、離起飛地面 1 m、沿起飛機頭方向前進 3 m、保持航向、同平面降落。RK3576 是現行平台。較長期目標是視覺接近目標接觸板、指定姿態接觸、分離恢復與重新取得；精準回機庫不是這次首飛的必需項。

## 版本與本機證據

- 本機 PX4 原碼為 `d6f12ad1c4f70ad3230afd7d86e971421e02fef4`，`git describe` 是 `v1.17.0`，此次檢查其 tracked worktree 無差異。現存 SITL binary SHA-256 為 `6dd3602f0f57355688f255c9fc0458fc35504f562e0e9bbf2cd4f8db2b76fdf8`。
- 官方 [latest release API](https://api.github.com/repos/PX4/PX4-Autopilot/releases/latest) 此次回傳 [v1.18.0](https://github.com/PX4/PX4-Autopilot/releases/tag/v1.18.0)，發布時間為 2026-11-24。這是版本差異提示，不是升級建議；新文件／範例不能自動當作本機 v1.17 的實際行為。
- 查讀的 PX4 user guide 對應 commit `2fa62338099f18fc3092197e856615eca94d2975`。文件中的 `main` 網址方便閱讀；本地收據保存內容雜湊及對應固定原碼網址。文件仍含歷史段落，關鍵條件另對照本機 pinned 原碼。
- 本機已有 `artifacts/first-flight-flow-20261128/summary.json` 的 headless 閉環 PASS：任務 65.109815 s，實際觀察 landed／disarmed。這是繼承結果，本輪只核讀。該 profile 仍有模擬羅盤及 1 cm 光流下限，不能視為無羅盤、MTF-02P 近地 8 cm 過渡已通過。
- `artifacts/first-flight-rk3576-ready/verification.json` 記錄既有候選包 94 項測試 PASS；本輪未重跑。預設配置仍 `execution_enabled=false`，真機 link、離地參考偏移、電壓下限及身份准入待匹配實物。
- 新載板／飛控身份與相機、IMU 實際安裝尚未由本輪確認；歷史 MicoAir AIO 表格不等於新硬體。ULog 來源及 142 g 更正沿用 [flight-log intake](../../data/flight_logs/README.md)，本輪沒有重新辨識或上傳日誌。

## 直接影響首飛的查證結果

### 1. 自主任務不一定使用 PX4 的 Mission 模式

官方 [Mission 模式](https://docs.px4.io/main/en/flight_modes_mc/mission.html) 要求全域 3D 位置估計。這個估計可以來自 GNSS，也可以是已設全域原點的本地估計；因此「Mission 必須裝 GPS」也不精確。你的短程相對位移，適合先使用 [Offboard](https://docs.px4.io/main/en/flight_modes/offboard.html) 本地位置目標，無需先建立經緯度航線。

「向前 3 m」不能直接當成 NED 的 X 加 3。現有腳本用起飛時的 yaw，把終點算為 `x0 + 3*cos(yaw0)`、`y0 + 3*sin(yaw0)`，並固定 yaw；這符合使用者指定的相對方向。NED 的 Z 向下，1 m 地面高度另需飛控參考點與地面的偏移，不能直接抄範例的 `z=-1`。

**Landing 與 Mission 的要求要分開查。** [Land 專頁](https://docs.px4.io/main/en/flight_modes_mc/land.html) 說明需要有效本地位置、無需全域位置；本機 [mode requirements](https://raw.githubusercontent.com/PX4/PX4-Autopilot/d6f12ad1c4f70ad3230afd7d86e971421e02fef4/src/modules/commander/ModeUtil/mode_requirements.cpp) 可查各模式的實際要求。External Position 文件中「所有 auto modes 都需要 global」的概括不能拿來覆蓋這個差異，也不能據此推斷失去本地定位後 LAND 仍能正常定點降落。

### 2. Offboard 的生命訊號和任務完成是兩件事

[官方 Offboard 文件](https://docs.px4.io/main/en/flight_modes/offboard.html) 要求持續超過 2 Hz 的訊號，並在切入前已持續超過 1 s；失去訊號後按 `COM_OF_LOSS_T` 及相關失效配置處理。MAVLink 的 setpoint 串流本身承擔這個作用，ROS 2 則有獨立 `OffboardControlMode`。一般 MAVLink HEARTBEAT 持續到達，不等於 Offboard setpoint 健康。

現有腳本設定 20 Hz、預送 1.5 s，可保留並測試實際排程及中斷。正式完成應觀察到點後穩定、LAND 模式、landed 與 disarmed；發出命令或收到 ACK 不能代替完成。

[MAVSDK Offboard 指南](https://mavsdk.mavlink.io/main/en/cpp/guide/offboard.html) 明確說範例的計時等待可改用遙測／感測條件，並提供位置、速度及組合 setpoint。其 [Python 位置範例](https://github.com/mavlink/MAVSDK-Python/blob/main/examples/offboard_position_ned.py) 此次查讀仍等待 `global_position`／`home_position`，用固定 `sleep`，且有無 GPS 時 `offboard.stop()` 轉 HOLD 可能拒絕的註解。它適合學介面，不能直接取代本倉的首飛腳本；目前也沒有因使用 pymavlink 而必須遷移 MAVSDK。

### 3. 光流＋測距能支援無 GNSS；無羅盤還要獨立驗證

[Optical Flow](https://docs.px4.io/main/en/sensor/optical_flow.html) 定義的是向下影像與距離提供的速度估計；MAVLink 對應 `OPTICAL_FLOW_RAD` 和 `DISTANCE_SENSOR`。它不是場地內永久不漂移的絕對座標，也不是對目標物的識別。

[EKF2 說明](https://docs.px4.io/main/en/advanced_config/tuning_the_ecl_ekf.html) 涵蓋融合條件、航向來源、延遲與創新量。光流品質、距離有效範圍、安裝方向與旋轉補償均需對照。無 GNSS 不會自動解決 yaw 的初始化與漂移；文件描述的「靠 GNSS 速度在移動後估 yaw」不適用於排除 GNSS 的配置。

另一方面，本機 [optical_flow_control.cpp](https://raw.githubusercontent.com/PX4/PX4-Autopilot/d6f12ad1c4f70ad3230afd7d86e971421e02fef4/src/modules/ekf2/EKF/aid_sources/optical_flow/optical_flow_control.cpp) 的啟動條件不能簡化為「沒有羅盤就一定不能融合」。本輪結論是：**無羅盤的局部航向、定位有效性、起飛過渡與短時間漂移，必須在相符配置中驗證；既有帶羅盤 PASS 不能代替。** 不能靠關掉 arming check 證明完成。

### 4. 失效驗證已有官方工具，而且能比單次成功提供更多資訊

- [Failsafe State Machine Simulation](https://docs.px4.io/main/en/config/safety_simulation.html)：在瀏覽器切換 RC、定位、Offboard 等條件，觀察選擇哪個動作。它使用 PX4 失效決策碼，但不是物理飛行；網頁跟隨新版，要驗證 v1.17 可用其支援的本地入口固定版本。
- [Simulate Failsafes](https://docs.px4.io/main/en/simulation/failsafes.html)：明確提醒 SITL 為方便使用，預設可能停用部分 failsafe。模擬完成一次，不代表實機的保護配置已被測到。
- [Failure Injection](https://docs.px4.io/main/en/debug/failure_injection.html)：列出感測器中斷、卡值、延遲等測試概念；文件也明說依 simulator 和 failure 類型支援，可能回傳 unsupported。自有 MuJoCo bridge 不能只因 CLI 列出 optical_flow 就宣稱已注入故障；要確認 PX4 實際收到的資料、融合與模式變化。
- [MAVSDK Integration Testing](https://docs.px4.io/main/en/test_and_ci/integration_testing_mavsdk.html) 及本機同版本的 [Offboard 測試](https://raw.githubusercontent.com/PX4/PX4-Autopilot/d6f12ad1c4f70ad3230afd7d86e971421e02fef4/test/mavsdk_tests/test_multicopter_offboard.cpp)：可借用測試組織、到點條件、逾時與等候 disarm 的方法。範例自身的 RC 例外、全域原點及機體設定不是我們要直接採用的參數。

此外，RC 搖桿是否能退出 Offboard 取決於配置；官方指出 stick override 預設並未對 Offboard 啟用。不能把「遙控器有連線」等同「任何時候推桿都會接管」。應用模式切換及實際參數／遙測做獨立驗證。[來源](https://docs.px4.io/main/en/flight_modes/offboard.html)

## 首飛之後：值得借用哪些研究資源

| 來源 | 值得學／借用的部分 | 對 RM27 的採用邊界 |
|---|---|---|
| [PX4 基本概念](https://docs.px4.io/main/en/getting_started/px4_basic_concepts.html)、[架構](https://docs.px4.io/main/en/concept/architecture.html)、[控制圖](https://docs.px4.io/main/en/flight_stack/controller_diagrams.html) | 分清任務、估測、位置／姿態／角速度控制與 actuator 的責任 | 先理解現在的命令送到哪一層；首飛不需要自己重寫內環 |
| [PX4 External Position](https://docs.px4.io/main/en/ros/external_position_estimation.html)、[MAVLink ODOMETRY](https://mavlink.io/en/messages/common.html#ODOMETRY) | 外部位姿、座標系、協方差、時間與 reset 的介面 | OpenVINS 輸出必須通過機身 frame／時序轉換；目前 native adapter 仍 INVALID。未知 covariance 不能當成零誤差 |
| [OpenVINS 標定教程](https://docs.openvins.com/gs-calibration.html)、[Kalibr camera–IMU](https://github.com/ethz-asl/kalibr/wiki/camera-imu-calibration) | 相機內參、相機與 IMU 外參、時間偏移及 noise；OpenVINS 頁面還有完整影片示範 | 沿用已排定的新板 H0–H10 流程。手持資料可先做；靜態時偏不能修復所有 jitter／時鐘漂移／rolling shutter |
| [OpenVINS 評估](https://docs.openvins.com/eval-metrics.html) | ATE、RPE、RMSE、估測一致性 | 有獨立真值才能報對應精度；軌跡連續、圖看起來合理及能初始化均不足以證明準確 |
| [Flight Log Analysis](https://docs.px4.io/main/en/log/flight_log_analysis.html)、[pyulog](https://github.com/PX4/pyulog)、[Flight Review](https://review.px4.io/) | 估測／控制 setpoint 對比、震動、topic／參數／版本與 dropout；PlotJuggler 可保存重用圖表 layout | 在既有 intake 上擴充任務報告，光流及測距診斷走這條線；本輪沒有上傳任何私人 ULog |
| [sysid.tools](https://sysid.tools/)、[作者論文](https://arxiv.org/abs/2404.07837) | 含馬達延遲的推力、慣量、扭矩辨識，供模型控制與 RL 使用 | 官網要求質量、馬達位置／方向和有足夠激勵的 log；不是光流／測距標定器。維持 142 g 與 COM 身份，負慣量或旋轉重播失敗不能靠增加仿真次數消除 |
| [PX4 ROS 2 Control Interface](https://docs.px4.io/main/en/ros2/px4_ros2_control_interface.html) | 外部 mode 註冊、mode executor、健康要求、切換與失效交回 | 值得作較長期任務組合的設計參考；頁面仍標 experimental。需匹配 PX4／px4_msgs／library，首飛不以遷移它為前提 |
| [Agilicious](https://github.com/uzh-rpg/agilicious) | 模組化估測／規劃／控制、MPC／INDI 與飛行實驗架構 | 不等於 PX4／RK3576 的現成套件，也不是我們機體的驗證。README 指向專屬 academic-use license，移植前要核對具體條款 |
| [Flightmare](https://github.com/uzh-rpg/flightmare) | 渲染與動力學分離、多感測器及快速訓練的介面設計 | 借用實驗與軟體設計；保留既有 rm27_sim 及共同 ASM2，沒有因此新增第二套正式機體 |
| [safe-control-gym](https://github.com/utiasDSL/safe-control-gym) | 同一環境比較傳統控制與學習控制，明示約束和參數／輸入擾動 | 很適合借用公平比較及模型不確定性測試；其 PyBullet 任務不等於 PX4 完整任務驗收 |
| [EGO-Planner-Swarm](https://github.com/ZJU-FAST-Lab/ego-planner-swarm) | 之後需要障礙物場景時，學習局部建圖與在線軌跡規劃 | 主線 quick start 仍是 ROS 1／catkin；README 另指 ROS 2 分支。需定位與環境感測，不能只接光流模組就取得避障能力；單機簡單首飛不需要 swarm |

### 不宜直接當作現成方案的材料

1. [PX4-Avoidance](https://github.com/PX4/PX4-Avoidance) README 開頭明示 **currently not maintained**。仍可研究其方法，但不建議把它當新專案的無成本安裝捷徑。本輪未查得足夠證據宣稱 GitHub 的 archived 狀態。
2. 舊 MAVROS／Gazebo Classic 教程的 PX4、ROS、EKF 參數及模型名稱可能不同；[官方 Gazebo 模型頁](https://docs.px4.io/main/en/sim_gazebo_gz/vehicles.html) 明確說新版與 Classic 的模型不互換。官方 X500 可隔離測試傳輸／介面，但不能取代 142 g 模型驗證。
3. 論文展示的高成功率、RL reward、理想真值下控制或網頁設定，不會直接成為 RM27 的硬體證據。接觸研究尤其要保持相同模型、觀測、初態分布、控制限制與獨立評分，並保留所有失敗分母。

## 建議的學習與實作順序

這是調研後的優先順序提案，不替代各元件現有 PLAN 或授權新實驗。

| 階段 | 要回答的問題 | 可先在 PC 完成的交付 | 之後仍需的實物證據 |
|---|---|---|---|
| A：首飛可理解、可診斷 | 為何可以進 Offboard？失去狀態或接管後會做什麼？ | 以現有腳本／ASM2 完成無羅盤及近地 profile 對照、故障案例矩陣、任務時間線與獨立評分；準備 RK3576→PC 路由 | 相符韌體／參數、真鏈路、起飛過渡、RC 接管與分階段飛行 |
| B：完整視覺非接觸任務 | 能否看到目標、接近、停在指定間距，失去目標時合理退出？ | 同一架次的「起飛→尋找→接近→停住→退出／落地」；分別標明理想 observation、合成影像及真錄影來源，評估漏檢、延遲、估測 reset | 新板 Camera＋raw IMU、時間／標定、Tracking／VIO 性能及 PX4 融合 |
| C：算法研究可公平比較 | 新規劃／控制方法到底改善了什麼？ | 共用場景、來源族隔離、固定基線、擾動及計算時間；模型參數不確定範圍與失敗診斷 | 實際動力、電池／馬達反應與估測誤差；全機 142 g 配置一致性 |
| D：接觸與恢復的完整串接 | 接近、交接、接觸、恢復及重新取得能否在同一次連續任務完成？ | 消費既有 Non-RL／RL 工作的候選、接回 Onboard 仲裁與 Sim 獨立 scorer；先量化各階段失效 | 接觸模型與結構／感測恢復證據，經獨立授權的實機驗證 |

**最值得先做的三個軟體成果**：① 首飛／失效案例自動報告；② ULog＋任務事件的統一診斷頁；③ 一條完整的視覺非接觸仿真任務。它們既服務首飛，也能成為較後期 VIO、Non-RL 和 RL 的共同驗證基礎。不需要為此先啟動大型訓練。

已有工作應直接沿用：首飛 `onboard/python/first_flight*.py`、現存 UDP／serial 及身份准入、Onboard 被動 State／Observation／Arbitration、ULog quality intake、共用 Sim／六份契約。不要重新建一套平行框架；新板感測 H0–H10 與 Non-RL 近期恢復研究各有獨立活動任務，本輪沒有替代或重啟它們。

## 學習入口與社群求助

第一次閱讀只需先走：**基本概念 → Offboard → Optical Flow／EKF2 對應章節 → Failsafe → 日誌分析**。每次拿現有首飛腳本或一份已知 ULog 對照一個問題，例如「目標點何時到達」「模式為何改變」「flow 是否真正融合」；比一次讀完整套 PX4 文件容易形成可驗證理解。

官方 [Support](https://docs.px4.io/main/en/contribute/support.html) 建議先用 [PX4 Discuss](https://discuss.px4.io/)；[Community Q&A](https://docs.px4.io/main/en/contribute/dev_call.html) 也對新參與者開放。本輪搜尋光流／無羅盤問題，結果包含 2020–2024 年的配置與案例，因此只採為檢索線索。提問可準備：PX4 commit、board、感測器及安裝方向、模式轉換時間、最小重現、參數差異和相關 log 圖。本輪沒有代你發帖、聯絡他人或上傳資料。

## 本輪驗證與限制

| 項目 | 狀態 | 證據／限制 |
|---|---|---|
| 資料搜查及關鍵版本核對 | PASS | 實際讀取官方／作者頁面；本地來源清單記錄 URL、擷取時間、SHA-256。PX4 Markdown 與固定 docs tree 的 Git blob 核對 |
| 本機模式要求、flow 條件與既有配置核對 | PASS | pinned PX4 原碼、mission source、disabled config、既有 summary／verification；不是新飛行驗收 |
| 本輪文件連結、引用與差異檢查 | PASS | 39 個引用網址可讀；3 個 GitHub 顯示頁遇 503，已改為同 commit 的可讀 raw source，並與本機原碼逐位元比較。最終收據見 verification.json |
| Component 程式測試 | NOT_RUN | 本輪只新增學習筆記，沒有 production code／介面變更 |
| Headless 物理模擬／live-view／閉環 SITL／錄製重播 | NOT_RUN | 各類均未新增執行；舊結果保留原證據範圍 |
| RK3576／飛控／真機飛行 | NOT_RUN | 未連線、刷機、改參數、解鎖或操作裝置 |

本地查閱收據：`.agents/runs/px4-autonomy-research/sources.json`；工作區基線及最終文件檢查與它放在同一目錄。部分 GitHub API 查詢遇到 rate limit，部分猜測的 branch／README 路徑為 404；已改用可核讀的官方原文或固定本地源碼，未將失敗連結當作肯定證據。這是針對當前工程問題的一輪資源調查，不是宣稱完整覆蓋全部文獻或重現上述論文。
