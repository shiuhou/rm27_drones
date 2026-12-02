# RM27 Onboard — ROADMAP


## 自主任務 main 發布完成（2026-11-30）

使用者後續授權「push，能推main就推main」，已在隔離worktrees完成三倉非強制快進發布並核對遠端SHA：
- root：`a1c5ff54c5c67caaef7c028fb53d3d06d9edee37`。
- Sim：`1a1efa1d7b9cd9f1b26b3bbd9394b4a2d0a5f226`。
- PX4：`27869732bda43128a27412b5902e376bbf5e3ff4`。

root釘選上述兩個component；未推送新的遠端工作分支。原dirty checkout分支、index、來源WIP和原始證據保持；
發布版排除未驗證batch候選、goal前JSON/deepcopy效能改動及無關研究。普通Reference必要owner來源保留原SHA，
發布版planning serializer避開未發布runner且拒絕複合Reference；原工作檔未被這些發布調整覆寫。

發布檢查：root332個不同測試PASS＋34subtests／38SKIP（執行顯示340，8項報告測試重複選入不重算）；
Sim219PASS／1SKIP；PX443PASS＋wheel／隔離安裝smokePASS。額外舊契約5項實際FAIL，為3項缺原始日誌／錄製、
2項缺RL專用interpreter，對應資格BLOCKED；未改弱測試。新閉環SITL、live-view及硬體NOT_RUN。
長程goal已由使用者清除，本次只是獨立發布，不恢復實驗；batch仍是原本機未資格化候選。


版本：1.1｜更新：2026-12-01（America/New_York）｜V0 已啟動且有 UART6／Wi-Fi 歷史驗收；當前 SSH 接入受阻、正式感測器未資格化；P0／P1 原驗收保留。

本文件只管理 **ONB** 機載工程里程碑。RL 計劃等待新 CAD／暫停正式 Contact Training，不阻塞本文件的 ONB-P0／ONB-P1。完整需求見 [SPEC.md](SPEC.md)，設計見 [DESIGN.md](DESIGN.md)。

## 1. 當前基線

2026-12-02：使用者確認 rk1 IP 未變、飛控接 UART6；本工作站 SSH／實體網卡直連仍失敗。
H1 接入 BLOCKED，飛控通信 NOT_RUN；恢復後須先核對歷史 ttyS6 getty 占用。

2026-12-01 接續檢查：rk1 預設連線經主機 Meta 路由，在 SSH banner 前關閉；
實體 Wi-Fi 綁定對照逾時，未完成登入或驗證當前 IP。H1 接入 BLOCKED；
尚待供電／可信 IP 與網路路徑確認。證據 `artifacts/rk1-access-20261201T141250Z/summary.json`；
沒有變更板端。歷史成功不等同目前在線。

2026-12-01 載板接入更新：V0 自製載板上 UART6、AIC8800D80 SDIO Wi-Fi／SSH
及一次正常重啟後自動連線實測 PASS。使用者將 Type-C 問題交硬體組改版，現階段
調試走 SSH；相機／IMU／VIO 與長時網路資格各自待測。解法、實板證據及新核心板
重做入口見 [適配記錄](../../../docs/notes/rk3576_carrier_wifi.md) 和
[操作手冊](../../../deploy/rk3576/carrier_v0/README.md)。離線 builder 已重建出與
成功映像逐 byte 相同的 boot，僅接受該原始 BSP hash；不把這批結果套用到其他硬體。

2026-12-02 H1 更新：rk1 以 8 V／2 A 供電後經 UART6 取得 login，工作站以
`ssh -B wlp5s0 rk1` 恢復 SSH。Debian 12／kernel 6.1.141、network／SDIO／SSH
和 `rm27-onboard doctor` 已唯讀核對；camera／tracking／MAVLink 仍
`NOT_CONFIGURED`。下一步只進 H2 相機身份／driver／模式盤點。

板端已確認為 YR-rk3576、Debian 12／ARM64、kernel 6.1.141。ONB-P0 版本與配置診斷通過。ONB-P1 通過 UVC、綠燈像素追蹤、SITL 跨機監看與錄製回放。

以上是原開發板的具名證據。2026-11-29 使用者回報新核心板已到，基本濾波／PID 及包含光流的手飛表現穩定；接受為目前飛行基線，本輪未重驗。新板版／載板、正式相機／IMU、安裝與最終載荷仍待核對，不能將原開發板或 PC 結果直接轉作新配置驗收。硬體來源與未知項見 [REAL_HARDWARE](../../../docs/REAL_HARDWARE.md)。

2026-11-30 補充：使用者確認實板尚未通電。六頁 V0 原理圖與兩張 PCB CAD 圖已核對；圖紙指定 YR7635／ICM-45686 SPI3＋INT1，FSYNC NC。核心實際版別、BOM、供電電容與 S0／S3 使能差異、量測工具及啟動 console 尚待確認，見 [V0 收件核對](../../../docs/REAL_HARDWARE.md#rk3576-v0-carrier-intake-2026-11-30)。本輪沒有硬體量測或程式執行，H0 只完成文件部分。

已固定：總倉根目錄下 `onboard/`、C++ 核心 Hybrid、PC Source of Truth、`deploy/rk3576` 打包、`/opt/rm27` 正式安裝；ONB-P1 使用 USB 相機和 PC PX4 SITL，採 monitor-only。

2026-11-26 視覺交付整理：補齊 README 的原碼導讀、資料流、依賴與 VIO `INVALID` 邊界；
明確選用的 source-manifest 模式解決沒有 `.git` 的交付包在 build-info 失敗的問題。
在所有 Git workspace 外的乾淨原碼副本驗證 P0 configure／build、CTest 1/1、Runtime install、
已安裝 version／doctor PASS；285 個本機測試 PASS、6 SKIP（2 需 detector binary、4 需原始錄製）。
manifest 來源身份核對與變造原碼拒收 PASS，新增驗證在既有 `test_verify_pc.py`。
證據為總倉 `artifacts/vision-review-onboard.d0f2tp9l/{original_no_git,verified}.json`；
這是主機軟體與 source-only 可重建性結果，非新板端／實拍／PX4 融合或飛行結果，沒有 commit／push。

### 自主任務實作進展（2026-11-30）

長程 goal 現為 **PAUSED**（使用者指示）。另行要求的 goal 以來冗餘審查完成，沒有為此更改程式或執行測試；可收斂項及歸屬證據保存在唯一 PLAN §0。最後 4-substep batch 候選已有 2 Sim＋7 PX4 軟體檢查 PASS，實際 native 比較 **NOT_RUN／0 of 160 steps**；工作樹會自動進入候選路徑，必須當作待驗證 WIP，不能沿用舊資格。無活動模擬、板端或硬體工作。

**被動 planning context 與獨立原場地幾何接線 PASS；真正 terminal query 仍 BLOCKED。**
`px4_planning_inputs.py` 已將同一 reference-04 的決策視圖、原 parent、nominal reference rate
及實際 motor prefix 接成離線輸入。實錄 trace 第 1131 行、saved clock 8.89 s 使用 8,932 段
已完成施加區間，四顆模型 activation 約 0.34871 N；4 ms 施加中的決策拒絕輸出單值。
原 ESTIMATED Snapshot／proof 不變，另列 PREDICTED、trusted=false 的規劃視圖及明示 host→saved clock；
原 90 ms 界、未知 observer delivery 均保留。5 ms／18、8 的 nominal tracker 與實際 PX4
20 ms／2、2 控制鏈分開，不以此建立執行資格。

`SceneClearance` 已接受明示 compiled model／aircraft body、私有靜態場景姿態及世界轉換；
`px4_planning_scene.py` 綁定同一 capture 的來源、板面與座標。獨立讀取 native01 原場景後，
7,308 個原 geometry 建成 3,750 個保守查詢 geometry，保留 15 個 pad 及 17 個正 X 板面＋
8 個背板；全場清單另外 16 個負 X 板面由原 selector／來源邊界證明在走廊外。
global mapping、原 physical scene 均未改。這一項沒有 vehicle context；未把 Run04 狀態
接到 native01。Run04 平地缺目標，native01 未完成參考飛行，故真正搜尋仍缺同 capture 資料。

[接線收據](../../.agents/runs/autonomy_01/px4_planning_context.json) **PASS**，SHA-256
`816371b6f417523975b1f9de679e7d97e16abb5637e2d5bcad9a75fe3800d318`；
Run04 summary `f6610a0c…`、native01 summary `49968fac…`／scene `8db952b5…` 分列保存。
此前完整 Snapshot／consumer **47 tests＋157 subtests PASS**；其後修正前置滑台 servo
使 actuator ID 不等於 HIL index 的接線錯誤，最終受影響 **3 tests＋6 subtests PASS**。
幾何為 **31 個不同案例 PASS**（先 27 PASS／4 舊 harness 簽名失敗，修正後該 4 PASS），
場景綁定 **10 tests PASS**；不是合併重跑的總數。此接線診斷 commands／physics steps／
truth vehicle inputs 均為 0；本輪沒有新飛行、live-view、板端或硬體執行。

前一步 **reference-04 紀錄閉環 PASS**：任務51.663473s，原4cm／1s＋2s保持，39樣本最大
3D8.703478mm、保持2.008146物理秒。167次原生VehicleState／proof（17neutral＋150reference）
完整記錄且全部G0准入／投影PASS，147unique＋20原樣reuse，age upper≤76.769ms。
16,727段actualmotorapply prefix（8startupzero＋16,719HIL）連續覆蓋0–66.908s，bytes／SHA、
4ms區間／FC時序、馬達順序與模型來源核對PASS。原81參數／firmware／142g模型不變，
全armed flow/range融合、0dropout及落地停槳PASS。捕獲時未重跑前步 recorder／mission tests；新決策視圖測試見上段；
新的證據為 `artifacts/autonomy-reference-04/summary.json`、完整原trace和actuator journal。
完整 prefix、被動 decision-time 視圖及 context 接點已完成；同場景可搜尋資料、線上 availability 和 PX4 執行資格仍分別未完成。
單趟啟用紀錄仍過原門檻不等於量得紀錄開銷；live-view、原場地新閉環、board及硬體NOT_RUN。
原場地先前一組 160-step 固定輸入物理比較：凸面剔除的 Python callback 候選 **FAIL**，
5.010405→6.956464 ms／step（慢約39%），儘管 80 組配對狀態／接觸／力完全相同。
隨後獨立 C callback 比較同樣 160 steps、狀態／接觸／力逐值一致，4.965669→4.885774 ms，
單趟僅快約 1.6%，仍超過 1 ms，**即時性 FAIL、未採用**。
零積分因果診斷共 12 次 collision calls：拒絕全部 143 候選後仍保留 97.61% wall／
97.55% COL_NARROW 耗時，將主成本定位至回呼前的 BVH／OBB 搜尋；reject-all 只作非物理診斷。
證據為 `onboard/.agents/runs/autonomy_01/{convex_floor_filter_native,collision_stage_timing}.json`。
後續[三引擎固定輸入比較](../../.agents/runs/autonomy_01/mujoco_bvh_fix/comparison.json)已完成
240 steps：同 flags 重建基線與官方六行 BVH 修正候選的完整 step＋forward 均值為
5.867369→1.312395 ms，P95 為 6.488479→1.359745 ms，快 4.4707 倍。
80 組配對 state／contact／force 逐值相同，與保存 wheel rows 亦相同；重建及修正版的
載入／callback 身份核對 PASS。原 wheel 收尾因未記錄原生 timer pointer 而 FAIL 的證據
仍保留，不能事後補證；整體及小於 1 ms 門檻仍 **FAIL、未採用**。比較收據 SHA-256
`775eaff6d07ad6e555a1bdb58b893162d5e563263e0f2537d7dce9ff886ac354`。
原 native01 飛行 **FAIL** 不變，沒有新增 PX4 native 場景閉環；後續 4-substep 批次避免
重複 dynamics 的方案目前只作源碼閱讀，尚無新量測。

先前本機小步完成 PX4→G0 的被動狀態接點。既有 reference-03 ULog 的 124/150 次
原生 timestamp 精確配對（106 個不同樣本）通過原 G0 准入、Non-RL 座標投影；
26 次缺失樣本保持 BLOCKED，沒有插值／真值補齊。一次真正 Non-RL StateSample 建構
PASS，但 sensor trust／runtime control 未提升。這是日誌重建，非原始封包擷取。
證據為 `artifacts/autonomy-reference-03/passive_handover_receipt.json`／`passive_handover.jsonl`。
terminal search 未執行：target、完整馬達 prefix／activation、decision-time 狀態及 PX4
與 direct-motor 控制邊界仍 BLOCKED。新版 ReferenceMission 保存完整 selected 原生狀態及
decision；PX4 Runtime／Sim fixture 記錄完整施加區間，關檔比對發出 bytes/digest，
可拒絕前綴遺失與等長內容毀損。必要檢查 163 PASS（G0 32、mission 27、PX4 45、Sim 59；
另有 113 subtests），新的隔離 wheel 六份 module 與來源相同。未新增閉環／live-view／板端／
硬體試驗；記錄耗時未量測。開發板關機不重試 SSH，原首飛配置、韌體與舊 run03 證據不變。

保存參考的取樣末端保持首次 **PASS**：`artifacts/autonomy-reference-03`，本機 headless
閉環 51.681 s COMPLETE，16 筆交接零率＋150 筆軌跡 CTBR。原 4 cm／1 s＋2 s 參考不變，
原保持窗 2.008224 物理秒、39 樣本、最大三維誤差 7.939863 mm < 10 mm；端點、全 armed
光流／測距融合及落地停槳 PASS，ULog 0 dropout。採用明示 roll 介面的 reference-only
有界逆前饋、2/2 平移增益及保留原時間證據的短期狀態推算；未改 firmware／PID／模型。
81 個唯讀參數、實際本機 binary／model 與 9 份任務來源核對通過，6 份原證據 hash 相符；
owned 程序／5 端口已釋放。相關 adapter 48、mission 27、transport 35、Sim 53，合計
163 PASS，focused 10 是 48 的子集。這只驗收這份參考的取樣保持，不建立任意三軸、完整曲線、
接觸／恢復或真機資格。原 reference-01／02 FAIL 保留；跨機、live-view、硬體 NOT_RUN。
獨立 `reference_response_diagnosis.json/png` 核對 150/150 命令原生匹配與時間 proof PASS，
最大 age 上界 84.700 ms；首非零指令前 124 ms 已有 rate-only ownership。16 neutral
handover actions 因未保存完整 proof，其完整回放為 BLOCKED。52 ms 物理取樣只支持取樣保持；
原 codec 的全曲線診斷最大 10.340 mm，未當作原 terminal gate 或連續時間資格。

控制層交接與小幅率診斷已通過一趟本機 headless 閉環：
`artifacts/autonomy-rate-response-01`，任務 52.123 s COMPLETE，17 筆交接零率＋130 筆診斷命令。
新 `RateHandover` 要求同 epoch 的發送後心跳確認姿態層釋放；ULog 核對實際 rate-only flags
在首非零指令前 388 ms 成立。三段平台 RMSE 0.01468／0.01874／0.02036 rad/s、半幅響應
112／112／112／136 ms、回零 RMS 0.00203 rad/s，預註冊診斷門檻皆 PASS。物理峰傾角 2.330°，
最大水平偏移 0.152793 m；原端點保持、全 armed 融合及落地停槳 PASS，ULog 0 dropout。
來源／6 份 fixture 證據一致，5 owned ports 已釋放。相關 mission／transport 128 PASS、
新入口 7 PASS、Sim 評分 43 PASS。這是 ±0.1 rad/s roll 的單趟診斷，非傳輸延遲辨識；
該趟單軸診斷本身不資格化保存參考；後續獨立 1 cm 保持見上段。跨機、live-view、硬體 NOT_RUN。

保存參考接入 PX4 的首趟 `artifacts/autonomy-reference-01` **FAIL**：45.505 s 中止後確認
落地／disarmed，原生時間區間在第一個 REFERENCE 控制 tick 觸及未來，CTBR 命令為 0。
因此率控制 **NOT_RUN**、原 1 cm 保持評分 **BLOCKED**；光流／測距融合 PASS、ULog 0 dropout。
接點已改成最多 7 筆原樣量測的有界選取；原時鐘假設、90 ms 年齡上限、參考及精度門檻不變。
針對性行為 17 PASS（50 Hz 案例修正前 FAIL）；報告 8 PASS。複驗 `autonomy-reference-02`
已實際執行 64 筆 CTBR，時間准入 64/64 PASS、最大 age 62.084 ms，但進入滾轉振盪，
23.091° 遙測傾角觸發原 20° 限制；46.321 s 中止後落地停槳。整趟 **FAIL**，原 2 s／1 cm
保持窗仍 **BLOCKED**。PX4 rate/thrust 傳輸已實跑，候選追蹤未合格；直接馬達／高頻狀態與
PX4 控制響應不能互相代替。兩趟來源、原始失敗、獨立診斷與報告保存，融合均 PASS、ULog 0 dropout。

與上方載板收件工作分開，本輪原生PC無畫面閉環已有兩個新PASS：`flow_no_mag`首飛65.223s完成1m→3m→LAND；完整非接觸視覺任務74.888s完成獲取／對準／停距／退回／LAND，875有效bearing／891幀，原穩定及偏差門檻不變。兩者物理、全armed融合、來源檢查PASS，ULog dropout0。證據為總倉 `artifacts/autonomy-first-flight-03/summary.json`、`artifacts/autonomy-visual-02/summary.json`，各有單檔HTML報告。

真實近地下限profile `mtf_no_mag` 仍FAIL：地面flow quality0，`preflight:navigation_invalid`、未解鎖，見 `artifacts/autonomy-first-flight-mtf/summary.json`。使用者確認開發板未開機，先完成本機工作；跨機執行BLOCKED。原生VIO增加顯式幾何registration，但健康與時鐘同步未補足，仍INVALID／UNKNOWN。接觸／恢復使用既有Non-RL/RL候選的接口缺口與原生鏡片重獲0/22分開記錄；相同22狀態僅明示燈亮渲染後18/22（各段2幀確認），只算合成光照回放，不算完整任務。既有相機新增可選marker_light，預設與物理保持不變，27相機＋2 producer相關檢查PASS。

首飛／傳輸／視覺104 PASS，ALIGN修正後8 PASS；PX440 PASS、Sim recording30 PASS、camera28 PASS、report5 PASS（分組有重疊）。Live-view／真機NOT_RUN；沒有韌體、真機參數、部署或Git發布。[接口範圍](SPEC.md#8-自主任務六階段接口範圍2026-11-30)與[日常入口](../../README.md#完整非接觸視覺任務候選)。

同日續作：原生ODOMETRY被動接入及事件回放已由實際PC SITL驗證，150快照／148有效已解鎖狀態，body FRD角速度保留、TX0；主機視圖仍TIME_INCOMPATIBLE，實際reset轉換未發生。證據為 `onboard/.agents/runs/autonomy_01/native_odometry_instance85/summary.json`。同趟原1m／3m任務65.074s PASS；最新視覺診斷路線74.886s PASS，見總倉 `artifacts/autonomy-first-flight-odometry`、`artifacts/autonomy-visual-odometry`。
原場地接入則FAIL：已修正有限機腹範圍的地面接縫支撐、傾斜板面停距及固定座標註冊，但native碰撞計算僅0.159×即時，解鎖前stale_position退出；`artifacts/autonomy-visual-native-01`保留完整失敗。多執行緒／固定滑台無收益、lazy forward不足，未採用。報告補上缺失位置及合成光照披露，門檻未放寬。

PX4–host 明示時鐘映射續作 **PASS（本機未解鎖診斷）**：`onboard/.agents/runs/autonomy_01/native_timesync_instance86_verified/summary.json`，18 s／180快照，157筆原生時間完整保留；4筆暖機拒收→108筆有效→45筆同步到期拒收。最後5s僅停止新請求，原生資料仍有效；4ms讀值誤差／10000ppm是假設，非時鐘精度實測。事件494 source／540 derived回放PASS，ULog0dropout且全disarmed，owned程序exit0／5端口釋放。先前同名無verified採集因退出helper的lockstep等待timeout判FAIL，原結果保留；改由Runtime唯一owner結束程序後重跑通過。
同時補齊無位置樣本時的即時reset、可回放channel_reset及不連續時鐘段失效；映射到期保留連續性依據並要求三筆新回覆。P1／transport／adapters／monitor112 PASS、2既有detector條件SKIP；state／coordinator／monitor91 PASS，event22 PASS（重疊不相加），舊592／888事件仍可回放。正式安裝、跨機、live-view與硬體NOT_RUN。原場地libccd比較5.205ms／步對native5.095ms無收益，未採用，原場地FAIL不變。

## 2. 里程碑與依賴

| Milestone | 交付能力 | 依賴／驗收邊界 | 狀態 |
|---|---|---|---|
| 視覺組 main 交付（2026-11-26） | 父倉 `40ebadf`、Tracking `8ac514f`／VIO `d78e3ab` 的具名發布快照 | 保存的發布收據記錄乾淨 GitHub clone、P0 build／CTest 1/1／staging／doctor 通過；非本輪重新查詢遠端，亦非全部本地 WIP 已發布 | ACCEPTED（具名交付範圍） |
| **ONB-P0** | 局部核對、C++ 子工程、最小診斷入口、ARM64 打包／安裝 | SPEC P0-A～D；不是完整 Runtime 或相機驗收 | ACCEPTED |
| **ONB-P1** | USB／回放＋真正 Tracking＋SITL telemetry＋Runtime、記錄與故障處理 | P0 基礎；SPEC P1-A～F；無控制權、無感測器融合 | ACCEPTED |
| **ONB-FF1**（獨立候選） | 1 m 起飛／初始航向前進 3 m／LAND 任務腳本審閱版 | SPEC §6–7；本機 ASM2 光流／測距 SITL 完成；未接入 P0/P1，實機資格分開 | PARTIAL |
| **ONB-VR**（並行） | 固定 OpenVINS 的 ARM64 配對資料集回放 | P0 基礎及已有 runner／dataset；不依賴正式載板，不代替實機 VIO | PARTIAL |
| **ONB-ARCH-02** | Typed State／Observation、producer adapters、被動Navigation／Policy／Arbitration、健康及確定性事件回放 | ARCH-02-A～J軟體Gates通過；實際VIO轉換、SITL接線、硬體及飛行資格分開驗證 | ACCEPTED |
| **ONB-P2** | 正式載板 Camera／獨立 IMU adapter、資料品質、記錄與時空校準 | V0 已啟動且有 UART6／Wi-Fi 歷史驗收；當前 SSH 受阻，正式相機／IMU／時間／標定仍待驗 | PARTIAL（感測器資格未完成） |
| **ONB-P3** | 真實單相機＋IMU 的 OpenVINS 離線及 live 基線 | P2 可信資料／校準＋固定 estimator；證明初始化、連續性、失鎖及性能 | PLANNED |
| **ONB-P4** | State／Observation、Navigation／Handover、Policy adapter、控制仲裁與恢復監督的 replay／SITL 整合 | P1 契約與適用的算法／模型；可先用一致仿真來源，不要求先有 P3 | PLANNED |
| **ONB-P5** | 前視＋下視非重疊 Multi-Camera VIO；按需評估地圖／重定位 | 穩定單目與兩路真實資料；各相機模型／時序、單路退化及基線比較 | PLANNED |
| **ONB-P6** | 真實定位／PX4 融合、控制接口、MCU 保護與受控飛行 | P3、P4、選定感測器組合與整機條件；另行授權 | NOT_AUTHORIZED |
| **ONB-P7** | 視覺辨識定位目標裝甲板→交接→指定姿態下以機腹接觸片受控接觸→分離→恢復飛行與估測→重新辨識 | P6、具備驗收的機體與策略／控制器；同一架次保持狀態連續 | PLANNED |

P2、P3、P5、P6 的正式數值門檻，需由最終配置、任務與量測在相應資格測試前確定。SLAM 是有收益才採用的選項，不要求完成完整在線地圖後才能推進其他模組。

## 3. 現在如何推進

2026-11-28 使用者要求規劃「拿到新板後的調試順序」；2026-11-29 回報核心板已到、手飛與光流穩定，並詢問到完整任務的順序。本輪更新基線與規劃說明，沒有實板接入。沿用 `onboard/.agents/plans/plan_sensor_pipeline_01.md` 管理感測管線進度，保留其原 P0／P1 證據，不改寫獨立首飛模擬計畫。

基本自主控制與真實感知可並行：前者沿 FF1，先板端接 PC SITL，再核對真飛控通訊與接管／失效退出，分段驗證依賴現有光流定位的起飛、短程移動與降落；後者沿下列感測順序。FF1 不以 VIO／SLAM／RL 完成作前提。真實 VIO 先旁路記錄，再驗證共同座標、時間、重置與 PX4 融合，之後重驗基本航段。目標感知須另有可信的板面相對幾何，才能進入非接觸接近／退出；指定姿態接觸、分離、飛行與估測恢復、同架次重獲仍逐級驗收。此處是依賴說明，詳細工作與執行範圍留在各既有計畫。

新板順序為：配置／板版及上電前供電核對 → 系統及安裝 → 相機 → raw IMU → 時間映射 → 固定安裝與標定 → 慢速配對資料的 PC 離線診斷 → 快慢比較 → ARM64 同資料回放／live → 並行健康及共同 body frame → 另定 PX4 融合與受控飛行。第一交付是可追溯 Camera＋IMU 記錄與 PC 報告；公開的[相機與地面試驗準備](../../../docs/notes/openvins_camera_selection.md#os04a10-地面試驗準備)保留資料要求與離線入口。

P2 仍 WAITING_HARDWARE、P3 PLANNED，P2／P3 正式數值 gate 在實際配置確認後、資格測試前確定；native pose adapter 仍 INVALID。新板調試、採集、標定、估測器、部署與飛行均未在本次執行，P6 NOT_AUTHORIZED 不變。下視未定、Schur USER_PAUSED，不以多相機／SLAM／訓練阻塞首個單目交付。

2026-11-23 使用者授權 PC 八項準備工作，需求見 [SPEC §7](SPEC.md#7-pc-首飛準備批次2026-11-23)。唯一活動計畫延續 `onboard/.agents/plans/PLAN.md`；P0/P1 已驗收記錄保留於原計畫。

該 PC 批次的順序為首飛失敗診斷 → 142 g 光流／測距接入 → 異常退出；日誌品質、版本准入與虛擬串口可獨立推進。最後驗證隔離安裝及同輸入影像回放改善並清理暫存。本輪已完成並停止：第1–7項在明示PC範圍通過，第8項回放通過但優化未達成，候選已撤回。實體感測器、接線與飛行仍分開驗證。

## 4. 本輪退出與不包含的能力

P0 通過：可獨立建置與打包機載產物，ARM64 最小診斷在正式安裝位置執行，無總倉源碼運行依賴。

P1 通過：板端真實 USB／Tracking 與跨機 SITL 遙測共同運行，資料身份、有效性、故障與資源可觀測，錄製可回放，更新包可部署，傳輸出口不發送禁止訊息。

未具備實體輸入時可交付 host／staging 子成果，但整個 P1 不因此通過。P1 不證明真實 VIO、自主飛行、接觸恢復、最終載板性能或飛行可靠性。

## 5. 狀態與證據維護

里程碑狀態使用 `PLANNED / IN_PROGRESS / PARTIAL / ACCEPTED / BLOCKED`；單項測試使用 `PASS / FAIL / NOT_RUN / BLOCKED`。`ACCEPTED` 必須對應必要 gates，不能由測試總數推定。

在以下表格原地更新簡短摘要，不新增逐輪報告。詳細命令、診斷與當前步驟在 PLAN；正式重現入口留在 README／deploy 說明和可追溯產物中，不能只有本地 PLAN 才能使用。

| 節點 | 最新狀態／日期 | 代碼、配置與證據身份 | 未驗證項 |
|---|---|---|---|
| 視覺組 main 交付 | PASS / 2026-11-26 | 保存的 `.agents/runs/vision_delivery/main-publication.json`（總倉根目錄）記錄上述三個 commit、乾淨 clone 與主機 P0 檢查。Git checkout 與 source-only manifest 模式分別驗證。 | 未由發布推定真實感測器、live VIO、PX4 融合或飛行資格；目前遠端 HEAD 需另行查詢。 |
| ONB-FF1 | PARTIAL / 2026-11-23 | PC ASM2 142 g / 1 ms / flow-range，同腳本1 m→3 m→LAND/disarm 65.078 s；原門檻不變。任務、獨立物理取樣、全armed融合、45項typed參數准入PASS；時鐘偏差範圍1.966 ms。94首飛測試、61 Sim測試PASS；隔離環境228 tests +1115 subtests、CTest/P0安裝PASS。完整證據見 `onboard/.agents/runs/onb-ff1/pc_preparation/summary.json`；[日常入口](../../README.md)。 | 舊1 kg SIH仍FAIL；真實日誌的辨識資料BLOCKED。影像回放PASS但兩個速度候選無收益已撤回，16個均勻可見樣本無確認檢出；UART僅PTY。慣量/力矩/真實flow、獨立留出可靠性、實體連線與飛行未驗證。 |
| ONB-P0 | ACCEPTED / 2026-11-11 | P0-A～D PASS。ARM64 development release `onboard-b1b76836c6820dd238e493a8`，根基線 `651f8a2`，包 SHA-256 `4f37b7b612e26d59975485d11b3f70ada030424394ee9e3b94edbc9e00f9fa95`。已在 YR-rk3576 的 `/opt/rm27` 安裝並從 `/tmp` 通過版本與 doctor 檢查。 | P0 無剩餘驗收項。 |
| ONB-P1 | ACCEPTED / 2026-11-11 | P1-A～F PASS。Release `onboard-b5f24de264ad6e8980579e2e` 部署至 YR-rk3576。實拍 1080p MJPG、綠點遮擋再取得、PX4 SIH UDP、60 秒錄製回放、故障隔離及 600 秒並行通過。平均處理 6.40 fps，P95 239 ms，板端送出 0。 | 正式感測器色彩／幾何／時序校準與 VIO 依後續階段。 |
| ONB-VR | PARTIAL / 2026-11-12 | ROS-free OpenVINS `6948812` 的 ARM64 runner 已在 RK3576 完成 EuRoC 配對資料 0.5×／1× 回放及 PERF-07 的 1× 並行短窗。ONB-VIO-02 增加 V1_03_difficult 原解析度前綴和分段量測。 | 1× 連續期限、真實相機／IMU 同步及最終載板資格。 |
| ONB-PERF-03 | 診斷完成 / 2026-11-11 | 保留 P1 與 PERF-01 `onboard-5027f43fd98cf7c2010e0715`；未修改 production 或新增 release。ARM64 同一錄製前 24 幀重測 P1→PERF-01 processing 4.80→6.12 FPS；PERF-01 外觀驗證／積分影像填寫／粗候選排名 P50 為 81.48／36.99／30.00 ms。四組回放各 24 幀的像素／觀測一致，另固定時間戳完整非耗時輸出 72/72 一致，PC CTest 13/13 PASS。 | 本輪沒有已驗證的新優化。短窗與先前 40 幀／live 數值不可直接比較；風扇狀態與室溫未確認，不作熱資格或正式相機準確率聲明。 |
| ONB-PERF-06 | PARTIAL / 2026-11-12 | Lite 原生 720p MJPG 30 FPS 開發短窗吞吐 28.17 FPS。40 cm、5100 K 兩解析度均有有效量測，但同一 1080p 錄製縮到 720p 後未確認目標。配對 latency trace 定位首幀同步預覽對舊短測 P95 的影響。752×480 與 640×480 EuRoC 1× 各 488／600 視覺更新，均有 50 ms 超期。風扇下 32 秒 A～E 完成，E 最高 48.08°C、板端發送 0。 | 720p 標註識別、1× deadline、最終機載散熱及長時間資源驗收。 |
| ONB-PERF-07 | CPU 診斷完成 / 2026-11-12 | 17 個固定輸入短窗補齊 RK3576 Vision／detector 的 TID 盤點。VIO 以 4 OpenCV threads 保留預設排程基線。CPU7 detector／CPU4–6 VIO 候選把 1× 超期由 96／101 降至 67／67，關閉全 proc 取樣後方向一致，但感知丟幀增加。A53 單核 detector 約 15.3 FPS。 | 1× 50 ms deadline、候選全載與最終載板 scheduling／持續散熱待驗。 |
| ONB-VIO-02 | 板端回放候選已驗證 / 2026-11-12 | 固定 EuRoC 1× 共 28 個 600 幀短窗。保留 200 目標特徵／4 OpenCV threads／預設排程。候選 `6f58c0bc…` 顯式略過 headless 視覺化重三角化，Easy 50 ms 超期 110／119→39／45，Difficult 99→43，姿態與逐幀校正一致。 | 仍有 50 ms 超期。待最終相機／IMU、機載散熱及並行長測。 |
| ONB-PERCEPTION-02 | PARTIAL / 2026-11-14 | 原P1 detector與隔離ARCH候選，720p三份錄製298幀像素／身份／時間回放、292筆live一致。無錄製USB短窗capture29.818／effective16.691 FPS，drops66、峰39.769°C。隔離診斷ARM與原ELF82/82非耗時輸出一致，實際68 full-image／14 ROI，collection P50 59.587／5.545ms。22個AI暫定可見樣本中17零候選、1候選未確認、4確認，R0.1818；bbox均在multiscale矩形內。派生constant／blackout及原時間凍結影像狀態回歸PASS。本機 Tracking 元件整合 PASS，Onboard 從同一元件取得取像、錄製、回放與 C++ detector。新 PC ELF 與原 P1 重建相同，1,281 幀與 19 幀計分一致。ARM64 本機 staging 沿用 P1 detector ELF。 | 216 新幀待標註。22 幀歷史樣本的離線互動覆核頁、原始 JPEG 與覆核圖已備，使用者回報歷史覆核完成，待匯出 CSV，正式 PR／定位品質 BLOCKED。RK3576 原生 720p Auto WB 移動採集 60.084 s，1,281 幀、原版／診斷回放一致，1,275 幀零候選；19 幀人工覆核已計分。16 幀等時抽樣均可見且全畫面搜尋零候選，Precision 未定義、Recall／F1 為 0。3 幀確認檢出的補充樣本中心誤差 0.98–1.72 px、IoU 0.933–0.990。10 m 距離資格待實測對應。10／15／20／25 m、真負樣本、真實遮擋／出入 FOV 與再捕獲率 NOT_RUN。PC 以原 P1 封存源碼回放與既有 RK3576 結果 1,281/1,281 非計時一致。16 幀框內精算通過的 1,560 個峰值全被外觀檢查拒絕，15 幀最常見拒因為局部綠色支撐不足。光源、曝光、白平衡的各自影響待驗，最終 OS04A10／載板 NOT_RUN。 |
| ONB-ARCH-02 | ACCEPTED / 2026-11-12 | Completion軟體Gates A～J通過。host195 PASS加真實producer組合1 PASS，Tracking48 PASS／60 subtests，P0 CTest1/1；ARM先前完整176 PASS，final受影響60 PASS加真實producer組合1 PASS。候選 `onboard-270b7715312332f3d852a3ed` 隔離安裝23 payload，正式P1 17 payload及manifest完整。USB短測原生720p MJPG30，capture29.795／effective15.001 FPS、processing P95 63.258ms、峰溫38.846°C、LOST；25 source／53 derived events重建PASS。證據 `onboard/.agents/runs/onb-arch-02/`，來源為根651f8a2加manifest封存dirty輸入。 | 軟體接口驗收。USB來源clock未映射、native OpenVINS JPL／frame轉換及真實live資格未完成；SITL新接線、實際RM27 Policy、持續機載資源與飛行資格NOT_RUN。短測含啟動，未作性能改善結論。 |
| ONB-NAV-01 | PARTIAL / 2026-11-12 | PC checkout `research.py live/replay` 實際調用既有 rendered camera→C++ detector→pixel heading→隔離 PX4 SITL→motors→MuJoCo。名義場景末端誤差 0.0971°，5.004 s 持續保持；遮擋／小幅側移場景重獲 0.256 s，黑畫面接受 0、stale yaw 變更 0。298／424 幀錄製，282／407 筆真正 detector 回放一致。RK3576 正式 P1 10.0066 s 原生 1280×720 MJPG30，被動取像29.80、有效處理15.69 FPS，峰溫40.692°C，release payload未變。 | Hover定位仍GT-generated ODOMETRY經PX4，沒有純感測VIO、ARM64 servo、跨機完整視覺閉環或飛行資格。本輪USB取樣均LOST，真實目標驗收未完成。PC約0.63× real-time，PC thermal與child live RSS未知。回放尚未離線重建全部PX4控制歷史。 |

需求改變更新 SPEC，方案改變更新 DESIGN，milestone 改變更新本文件；不讓 PLAN 的臨時安排默默變成新的正式需求。總倉已有 overview 時只同步受本次影響的摘要，不複製本表作另一份權威狀態。
