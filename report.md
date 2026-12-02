# RM27 全倉庫研發進度與研究背景

> 本檔為主倉庫指定之跨倉庫總覽（可單獨分享給 ChatGPT），保留現行基線、最新結論（截至 2026-12-02）、已知限制與缺口；全部逐日實驗批次、原始 SHA-256 清單與詳細收據已逐字封存於 [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md)。

## 最新進展摘要（2026-11-26 ～ 2026-12-01）

- **2026-12-02 接續：SSH ACCESS BLOCKED；使用者確認 rk1=linaro@10.4.178.206，飛控接 UART6（非 USB）。** 本工作站預設經 Meta，SSH exit 255／對端關閉；`ssh -B wlp5s0` 8 s 逾時，SO_BINDTODEVICE=wlp5s0 的 TCP 8.008 s 逾時。沒有經身份驗證的板端登入，不能判定飛控通訊成功。歷史 `serial-getty@ttyS6` 配置會與 UART6 飛控爭用，當前服務狀態尚未讀取；恢復 SSH 後先唯讀查 `systemctl is-active serial-getty@ttyS6`、串口占用及實際 baud／接線，再決定必要的串口角色切換，不直接啟動 reader。沒有發送飛控指令、修改參數、注入定位、改 DT、重刷或重啟。證據 `artifacts/rk1-access-20261202T065328Z/summary.json` 為本輪工具結果轉錄，非封包擷取。H1 仍 PARTIAL／接入 BLOCKED；後續 Camera＋raw IMU／PC OpenVINS 目標不變。

- **rk1 當前接入核對（2026-12-01，本次實測）：** `ssh rk1` 仍解析 linaro@10.4.178.206 並保留嚴格主機金鑰驗證，但預設經 Meta 路由，在遠端 SSH banner 前關閉（exit 255），未完成登入。實體 Wi-Fi 綁定 SSH 約 8 s／SO_BINDTODEVICE TCP 6 s 均逾時，不能確認目前 IP／在線狀態，也未定位板子離線、租約變更或跨子網隔離。證據 `artifacts/rk1-access-20261201T141250Z/summary.json`（BLOCKED／passed=false）。歷史成功保留；H1 PARTIAL／當前接入 BLOCKED，取得供電／可信 IP 後先唯讀核對系統與已安裝 release／doctor，再單獨盤點相機。第一交付仍為 Camera＋raw IMU 記錄及 PC OpenVINS，沒有 PX4 注入或飛行授權。
- **RK3576／V0 自製載板實測點亮、UART6 與 AIC8800 Wi-Fi／SSH 重啟驗收（2026-11-30 ～ 12-01）：**
  - **V0 自製載板 + YR7635 核心板（`rk1`）實測 PASS：** 透過 UART6（`115200 8N1`）登入 Debian 12 / Linux 6.1.141；`BL-M8800DS2` SDIO 枚舉（`C8A1:0082`／`0182`，驅動辨識 `AIC8800D80`，4-bit 50 MHz、`GPIO0_C5` 使能）、`aic8800_bsp`/`aic8800_fdrv` 自動載入、`wlan0` Wi-Fi 聯網及工作站 `ssh rk1`（當次 `10.4.178.206`）實測通過，且單次載板正常重啟後無需人工介入即恢復 Wi-Fi 與 SSH（boot ID 確認變更）。
  - **工具化與硬體邊界：** Type-C 決定交由硬體組改版重畫，現階段軟體調試以 SSH／UART6 為主；離線可重現 boot DTB 修補工具已收斂至 [deploy/rk3576/carrier_v0/](deploy/rk3576/carrier_v0/README.md)（重建映像與實板成功映像逐 byte 相同），AIC SDK 清單存於 [data/hardware/aic8800_sdio/](data/hardware/aic8800_sdio/README.md)，完整調試紀錄見 [docs/notes/rk3576_carrier_wifi.md](docs/notes/rk3576_carrier_wifi.md)。長時網路穩定度、吞吐量與相機／IMU／VIO 仍待測。
- **自主任務 `main` 發布與本機閉環／效能邊界（2026-11-30）：**
  - 經授權已完成三倉非強制快進發布至遠端 `main`（root `a1c5ff5`、Sim `1a1efa1`、PX4 `2786973`；發布檢查 root 332 PASS、Sim 219 PASS、PX4 43 PASS）。
  - 本機閉環（142 g ASM2、PX4 v1.17 SITL、無 GNSS／羅盤）：無羅盤首飛 `autonomy-first-flight-03` **PASS**（65.223 s，穩定窗最大 XY 5.083 cm）、簡化標記非接觸視覺任務 `autonomy-visual-02` **PASS**（74.888 s）、保存參考 `autonomy-reference-03`/`04` **PASS**（4 cm／1 s 運動 + 2 s 保持最大三維誤差 7.940 mm／8.703 mm，167/167 被動決策視圖與 G0 准入通過）；但 `mtf_no_mag` 近地預檢 **FAIL**（停地 ray ~1.986 cm 低於 8 cm 下限），原場地 `autonomy-visual-native-01` 因碰撞耗時（約 0.159× 即時）於解鎖前 `stale_position` **FAIL**。
  - 原場地碰撞加速候選：Python 凸面過濾（6.956 ms vs 5.010 ms）、原生 C callback（4.886 ms）與官方六行 BVH 修正（5.867→1.312 ms，P95 1.360 ms）均仍超出 `<1 ms` 預算，**即時性皆 FAIL、未採用**；被動規劃輸入與場景幾何接線 PASS，但缺同趟兼具 PX4 狀態與原生目標場景之錄製，真正 terminal search 仍 **BLOCKED**（歷史細節見 [Onboard ROADMAP](onboard/.agents/docs/ROADMAP.md)）。
- **RM27 Non-RL Candidate F 與單一 C5 Query 計時界線（2026-11-19 ～ 12-01）：**
  - 新增 `candidate_f.py`、`terminal_selection.py`、`arrival_selection.py`、`continuation.py`、`minco_terminal.py` 等離線與診斷模組；固定目標前綴 `fixed_target_range_noise` 通過既有 10 個 local gates，但正式 family **FAIL**、authority unavailable，且單一 C5 query 五批共 20 次相同 exposed query 全數超出 30 ms deadline **FAIL**（完整 pre-scene 工作 26.692–27.944 ms，scene 階段遭截斷；詳見 [components/rm27_non_rl/handoff_to_chatgpt.md](components/rm27_non_rl/handoff_to_chatgpt.md)）。
- **視覺組 `main` 交付與三倉 Review 修正（2026-11-26 ～ 11-27）：**
  - 視覺協作基線已交付（入口見 [docs/VISION_REVIEW.md](docs/VISION_REVIEW.md)），並於本地完成 R1–R11 審查收斂：Tracking 編碼影片回放強制撤銷控制角度有效性（`safe_for_control=0`）、精簡編譯單元（40→7）；VIO 明確 OpenVINS 主線並將歷史 Schur/M3C 來源歸檔至 `archive/`；父倉統一 RK3576 所有權並將舊定位 v1 移至 `rm27/legacy/localization_v1/`。真實 Camera+IMU 同步標定、RK3576 live 性能與 VIO 融合資格仍未驗收（adapter 保持 `INVALID`）。
- **工作區收斂與維護工具（2026-12-01）：**
  - 根倉庫與 8 個開發子模組已在本地分支完成分批提交並整合 `python -m rm27 doctor`、`python -m rm27 artifacts-gc`（已將本機 `artifacts/` 內 172 個 `.jsonl` 無損壓縮為 `.jsonl.gz`，釋放約 9.05 GB 空間並支援透明回放讀取）、契約 Schema 快取、`.devcontainer/`、離線 GitHub Actions 與工作區審查／衛生 Skills（`.agents/skills/`）。

---

## 1. 先讀這一頁

現行研究目標（2026-11-11 使用者澄清）是**無人機透過視覺辨識定位目標裝甲板，以相對板面的指定姿態用機腹接觸片受控接觸，接觸後分離並恢復穩定飛行與狀態估測，再以視覺重新辨識目標**。綠燈提供定位線索，實體接觸面是登記的裝甲板；單次接觸與恢復先分開驗收，同架次重複接觸是後續整合里程碑。

| 研發線 | 已有能力／結果 | 還不能宣稱 |
|---|---|---|
| 跨倉契約與 G0 Handover | 六份 `0.1.0-draft` schema、`HandoverProtocol`、PX4 被動狀態／決策投影與原生型別建構通過 | 真實跨機線上交接、完整 Handover Dataset 就緒或接觸控制權轉移 |
| 新場地 + Ver2／ASM2 仿真（Sim） | 原生機庫起飛與外繞交接（0.5/1.0/1.5 m/s 名義速度 PASS）；簡化場景 PX4 閉環通過 | 新完整場地即時 PX4 SITL（碰撞步耗 >1 ms FAIL）、新場地受控觸板與返航落庫 |
| RM27 Non-RL（ASM2） | 連續感測估算管線、進場與合格首觸 PASS；Candidate F 離線架構與固定目標前綴診斷建立 | 正式 family 通過、30 ms C5 query 時限達標（20/20 FAIL）或完整 1 秒撞後無特權恢復 |
| RL | 獨立 `state_flight_working_v1` PPO 通過 Hover 19/19、±0.20 m Shift 4/4；E0／E1-A 工程接口通過 | Ver2 受控接觸已學會（Stage 1-A 0/19）、多 seed 穩健或直接 body-rate 內環 |
| PX4 與 Onboard | 真實 PX4 v1.17 SITL；142 g ASM2 無羅盤首飛、簡化視覺停距與 4 cm 保存參考保持（<9 mm）PASS | MTF 近地起飛預檢、原場地即時閉環、真實 VIO 融合或實機自主飛行 |
| VIO / SLAM | OpenVINS 離線／回放管線與幾何轉換測試 PASS；板端 KLT 前端幀率量測 | 相機–IMU 時序與外參標定通過（`VIO-P`/`S0` 仍 `PARTIAL`，adapter `INVALID`）、板端完整 SLAM 實時 |
| Tracking / RK3576 硬體 | PC/SITL 1.3 m 視覺停距、C++ 綠燈檢測器重構、V0 載板（`rk1`）UART6 + AIC8800 SDIO Wi-Fi／SSH 與單次重啟自動重連 PASS | V0 載板改版 Type-C、長時網路穩定、OS04A10／ICM-45686 實板接入、實拍高召回率與 15–25 m 捕獲 |
| MJCF | ASM2 142 g（3,522 簡化碰撞／15 接觸片）、機庫與可動基地滑台資產 | 可見幾何全部具備經驗證碰撞，或接觸／材料參數已實測 |

**最重要的閱讀原則：不同飛機、場地、控制器、導航輸入、驗收門檻的成功不能相加成完整能力。** 仿真真值不是相機定位；錄製輸入精確回放不是另一次獨立閉環飛行；單趟診斷通過不替代擾動與重複性驗收。

## 2. 證據標記與整理原則

- **本次核對**：直接讀取現有檔案、Git 狀態或結果 JSON。
- **既有紀錄**：引自原報告或活動計畫的歷史結果；完整逐日明細見 [歸檔快照](docs/archive/report_history_2026_11.md)。
- **工程假設**：為建模或研究指定的值，不是實測。
- **未完成／未知**：沒有相應證據，或原驗收仍未通過。

## 3. 倉庫架構與在哪裡工作

| 本地位置 | GitHub repository | 職責 |
|---|---|---|
| 根目錄 | `shiuhou/rm27_drones` | 跨組件契約（`contracts/`、`rm27_exchange/`）、機載整合（`onboard/`、`deploy/`）、版本釘選、維護 CLI（`rm27/`）與共用資料索引（`data/`） |
| `components/rm27_RL/` | `shiuhou/rm27_RL` | 訓練環境封裝、reward、policy、訓練／評估、RL Docker |
| `components/rm27_non_rl/` | 總倉擁有的本地 component | RM27 Non-RL 傳統規劃、Candidate F、引導、估測與撞後恢復 |
| `components/rm27_sim/` | `shiuhou/rm27_sim` | 共用原生物理（`packages/physics/`）、場景、合成感測、scorer、viewer 與回放（`rm_uav_mujoco` 為相容 symlink） |
| `components/rm27_drone_px4/` | `shiuhou/rm27_drone_px4` | PX4 固件介面（`rm27_px4_sitl`）、SITL、光流／測距設定與飛行任務整合 |
| `components/rm27_vio/` | `shiuhou/rm27_vio` | OpenVINS 主線、相機／IMU 錄製回放、時序與定位驗證（SchurVINS 暫停封存） |
| `components/rm27_slam/` | `shiuhou/rm27_slam` | 局部地圖、失鎖重定位及地圖輔助重新搜尋（單目研究基線） |
| `components/rm_mjcf/` | `CosmosMount/rm_mjcf` | 可重用 MJCF（含 `rm27_asm2_mjcf`）與 runtime meshes／場地資產 |
| `components/rm27_tracking_rk3576/` | `shiuhou/rm27_tracking_rk3576` | RK3576 影像採集、C++ 綠燈檢測器、預處理與影片回放 |
| `rm27/perception/vision/rm27_tracking_m3c` | `blademaster679/maixcam2_dart_vision` | 歷史 M3C Tracking 來源與回放對照（M3C 硬體已停用） |

主倉庫另保留 ArduPilot、`ardupilot_gazebo`、舊 RMUC2026 場地與凍結 G1 baseline（`rm27/autopilot/baselines/`）等 submodule；根層 `rm27/` 仿真模組已改為轉發至 `rm27_sim` 的相容入口。

## 4. 主倉庫任務與硬體基線

- **機型與場地：** 現行開發採用 ASM2 **142 g**（`data/shared_aircraft/` → `components/rm_mjcf/rm27_asm2_mjcf`）與 Ver2 **150 g**（`configs/drone_v2.json`）及可動基地（`rmuc2027_moving_base_mjcf`）；舊 **180 g / RMUC2026**（`configs/drone.json`、`configs/scene.json`）凍結供歷史重現。另 `data/aircraft_models/quad-132p6g/` 保存 132.6 g 實飛參數辨識對照模型。
- **感測與運算邊界：** **同時排除 GNSS 與磁羅盤**；唯一現行機載計算機為 **RK3576（YR7635 核心 + 自製 V0 載板）+ OS04A10**，飛控為 MicoAir743v2-AIO-35A + MTF-02P，電池規格 2S／520 mAh／95C；使用者回報手飛與基本光流表現已調穩（尚待對應量化日誌與全載荷複驗）。
- **未校準工程假設：** 模擬慣量、推力曲線、40 ms 馬達時間常數、偏航係數與接觸剛度仍屬工程估計，**禁止直接複製進真機飛控參數**。
- **驗收層級：** 根 `docs/MILESTONES.md` 維持 `S0`（歷史 ArduPilot 10/10 真值輔助短程起降）`passed`、`S1` `partial`、`S2–S5` `pending`、`S6` `deferred`；根級 1 s 穩定恢復門檻與局部實驗門檻不可混用。

## 5. 優先研究問題與目前缺口

1. **rk1 系統接入與 Camera＋raw IMU 基線：** 先確認當前供電／可信 IP 與 SSH；沿既有 H1→H6 順序完成系統、相機、raw IMU、時間、標定及 PC OpenVINS。Type-C 留硬體改版；PX4 地面融合及受控飛行另行安排，不提前進入 FF1。
2. **原場地碰撞即時性與跨場景錄製缺口：** 解決 3,522 碰撞幾何在原生完整場地超出 1 ms 步長預算的問題，並取得同趟兼具 PX4 狀態與原生目標場景的閉環資料以解鎖 terminal search。
3. **ASM2 Non-RL 撞後恢復與 30 ms Query 收斂：** 壓低單一 C5 query pre-scene／scene 計算耗時至 30 ms 內，解決離板速度上限與無特權撞後 1 秒穩定恢復矛盾。
4. **RK3576 真實感知管線（H0～H10）：** 完成可追溯 Camera + raw IMU 同步採集、外參／時偏標定、PC→板端 OpenVINS 驗證，並改善實拍綠燈檢測召回率與原生鏡片重獲能力。
5. **RL 受控接觸與動力系統辨識：** 突破 Stage 1-A 受控接觸探索瓶頸，並以實飛日誌與推力台量測收斂動力參數。

## 6. Git、本地資料與維護約定

- **本地提交與遠端狀態：** 本機 `astra/research` 與各開發子模組已收斂全部本地研究與維護提交，但**未經使用者明確指令不會自動 `git push`**；遠端 `main` 仍以已授權發布之快照（如 `a1c5ff5`）為準。原始大型附件（`RK3576/`、`data/hardware/*/raw/`、影片、CAD、`artifacts/`、`.agents/plans/`、`.agents/runs/`）皆由 `.gitignore` 隔離於本地。
- **維護與驗證指令（使用 `/home/shiuhou/venvs/mujoco/bin/python`）：**
  - 環境與契約健檢：`python -m rm27 doctor`
  - 根測試套件：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q`
  - Non-RL 測試套件：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest components/rm27_non_rl/tests -q`
  - 產物空間治理：`python -m rm27 artifacts-gc --prune-runtime-sources --compress-jsonl`（預設 dry-run）
- **報告更新原則：** 固定維護根目錄 `report.md`（不建立編號副本）；里程碑變更時同步更新對應章節與日期，並將冗長逐日收據下沉至 `docs/archive/`。

## 7. 來源索引

| 主題 | 主要來源 |
|---|---|
| 全局範圍／啟動／職責 | [README.md](README.md)、[START_HERE.md](START_HERE.md)、[AGENTS.md](AGENTS.md)、[docs/INTEGRATION.md](docs/INTEGRATION.md)、[docs/REPOSITORY_MAP.md](docs/REPOSITORY_MAP.md) |
| 視覺交付與機載系統 | [docs/VISION_REVIEW.md](docs/VISION_REVIEW.md)、[onboard/README.md](onboard/README.md)、[handoff_to_chatgpt.md](handoff_to_chatgpt.md) |
| 契約與 G0 交付 | [contracts/v0.1.0/README.md](contracts/v0.1.0/README.md)、[.agents/docs/G0_HANDOVER.md](.agents/docs/G0_HANDOVER.md)、[.agents/docs/PHASE4_OFFLINE.md](.agents/docs/PHASE4_OFFLINE.md) |
| 里程碑與硬體基線 | [docs/MILESTONES.md](docs/MILESTONES.md)、[docs/REAL_HARDWARE.md](docs/REAL_HARDWARE.md)、[configs/real_hardware.json](configs/real_hardware.json)、[docs/notes/rk3576_carrier_wifi.md](docs/notes/rk3576_carrier_wifi.md) |
| 各組件入口 | [rm27_non_rl](components/rm27_non_rl/README.md)、[rm27_sim](components/rm27_sim/README.md)、[rm27_RL](components/rm27_RL/README.md)、[rm27_drone_px4](components/rm27_drone_px4/README.md)、[rm27_vio](components/rm27_vio/README.md)、[rm27_slam](components/rm27_slam/README.md)、[rm27_tracking_rk3576](components/rm27_tracking_rk3576/README.md) |
| 完整歷史逐日紀錄與 SHA-256 | [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md) |
