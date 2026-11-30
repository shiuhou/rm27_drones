# RM27 Onboard — ROADMAP

版本：1.1｜更新：2026-11-26｜ONB-P0／P1 原驗收保留；新增視覺組 source-only 交付建置支援，未擴大硬體資格。

本文件只管理 **ONB** 機載工程里程碑。RL 計劃等待新 CAD／暫停正式 Contact Training，不阻塞本文件的 ONB-P0／ONB-P1。完整需求見 [SPEC.md](SPEC.md)，設計見 [DESIGN.md](DESIGN.md)。

## 1. 當前基線


### 自主任務本機交付（2026-11-30）

本次發布獨立任務腳本、原生狀態與 TIMESYNC、離線報告、被動 G0／規劃輸入及配套 Sim／PX4 接口；
原 142 g、1 m／初始機頭方向 3 m／固定 yaw 的首飛配置保持不變。
長程 goal 已由使用者清除；本次只按後續指示發布，不恢復實驗或板端工作。

| 證據類別 | 保存的結果與限制 |
|---|---|
| Headless 閉環 SITL | `artifacts/autonomy-first-flight-03`：65.223 s 首飛 PASS；`autonomy-visual-02`：74.888 s 非接觸視覺路線 PASS。使用數值 flow/range 與診斷下限，非真實感測資格。 |
| 保存參考的閉環 SITL | `autonomy-reference-04`：51.663473 s，2.008146 s 保持窗、39 個樣本最大三維誤差 8.703478 mm；167/167 決策原生狀態及 proof 完整，16,727 段馬達施加紀錄。PASS 僅限此固定純 roll 候選的取樣保持。 |
| 負結果 | `autonomy-first-flight-mtf`：真實近地下限導致地面 navigation_invalid，FAIL／未解鎖。`autonomy-visual-native-01`：原場地性能導致 stale_position，FAIL。reference-01／02 的時鐘與滾轉失敗保留。 |
| 離線回放／幾何 | 167 決策被動投影、Run04 同源輸入與獨立 native01 靜態幾何檢查 PASS；兩份場景不可拼成同一捕獲。真正 terminal query BLOCKED／NOT_RUN，缺同目標場景記錄。 |
| 性能診斷 | 隔離 MuJoCo BVH 修正平均 5.867369→1.312395 ms，80 成對端點／接觸／力一致；原 <1 ms gate 仍 FAIL，未採用引擎。後續 batch 候選 0/160 步、NOT_RUN，不納入發布。 |
| Live-view／RK3576／真機 | 本輪 NOT_RUN；板未開機，跨機工作 BLOCKED。真 VIO 校準／健康、近地策略、接觸與恢復均未由軟體檢查取得資格。 |

上述是原工作區保存的歷史實驗結果，不是發布 checkout 重跑。原始 ULog、圖像、模型與
hash-pinned Non-RL 記錄留本機且不隨 Git 交付；重現需另備這些輸入，缺項應 BLOCKED／SKIP。
執行入口及來源限制見 [README](../../README.md)。發布驗證只跑相關軟體／套件檢查。


板端已確認為 YR-rk3576、Debian 12／ARM64、kernel 6.1.141。ONB-P0 版本與配置診斷通過。ONB-P1 通過 UVC、綠燈像素追蹤、SITL 跨機監看與錄製回放。

已固定：總倉根目錄下 `onboard/`、C++ 核心 Hybrid、PC Source of Truth、`deploy/rk3576` 打包、`/opt/rm27` 正式安裝；ONB-P1 使用 USB 相機和 PC PX4 SITL，採 monitor-only。

2026-11-26 視覺交付整理：補齊 README 的原碼導讀、資料流、依賴與 VIO `INVALID` 邊界；
明確選用的 source-manifest 模式解決沒有 `.git` 的交付包在 build-info 失敗的問題。
在所有 Git workspace 外的乾淨原碼副本驗證 P0 configure／build、CTest 1/1、Runtime install、
已安裝 version／doctor PASS；285 個本機測試 PASS、6 SKIP（2 需 detector binary、4 需原始錄製）。
manifest 來源身份核對與變造原碼拒收 PASS，新增驗證在既有 `test_verify_pc.py`。
證據為總倉 `artifacts/vision-review-onboard.d0f2tp9l/{original_no_git,verified}.json`；
這是主機軟體與 source-only 可重建性結果，非新板端／實拍／PX4 融合或飛行結果，沒有 commit／push。


本次隔離發布驗證：Onboard／PX4 adapter／scene 共 **332 個不同測試 PASS、34 subtests PASS、38 SKIP**
（pytest 執行顯示340 PASS，其中報告檔的8項因命令重複選入，不重算獨立案例）。SKIP 為缺原始
候選／camera／VIO 記錄或 PC detector。額外舊契約檢查實際有5項 FAIL，原因分別是3項缺 ULog／
歷史導航錄製、2項缺 RL 專用 interpreter，對應資格 **BLOCKED**；未改弱測試或記為PASS。
Sim **219 PASS／1歷史資料SKIP**；PX4 **43 PASS**、wheel建置／隔離安裝／namespace smoke PASS。
本次沒有重跑 headless閉環、live-view 或硬體飛行（NOT_RUN）。

發布依賴：Sim `1a1efa1d7b9cd9f1b26b3bbd9394b4a2d0a5f226`、
PX4 `27869732bda43128a27412b5902e376bbf5e3ff4`，均直接發布main；父倉gitlink固定這兩個commit。

## 2. 里程碑與依賴

| Milestone | 交付能力 | 依賴／驗收邊界 | 狀態 |
|---|---|---|---|
| **ONB-P0** | 局部核對、C++ 子工程、最小診斷入口、ARM64 打包／安裝 | SPEC P0-A～D；不是完整 Runtime 或相機驗收 | ACCEPTED |
| **ONB-P1** | USB／回放＋真正 Tracking＋SITL telemetry＋Runtime、記錄與故障處理 | P0 基礎；SPEC P1-A～F；無控制權、無感測器融合 | ACCEPTED |
| **ONB-FF1**（獨立候選） | 1 m 起飛／初始航向前進 3 m／LAND 任務腳本審閱版 | SPEC §6–7；本機 ASM2 光流／測距 SITL 完成；未接入 P0/P1，實機資格分開 | PARTIAL |
| **ONB-VR**（並行） | 固定 OpenVINS 的 ARM64 配對資料集回放 | P0 基礎及已有 runner／dataset；不依賴正式載板，不代替實機 VIO | PARTIAL |
| **ONB-ARCH-02** | Typed State／Observation、producer adapters、被動Navigation／Policy／Arbitration、健康及確定性事件回放 | ARCH-02-A～J軟體Gates通過；實際VIO轉換、SITL接線、硬體及飛行資格分開驗證 | ACCEPTED |
| **ONB-P2** | 正式載板 Camera／獨立 IMU adapter、資料品質、記錄與時空校準 | 載板、最終感測器及安裝；各感測器先分別驗證 | WAITING_HARDWARE |
| **ONB-P3** | 真實單相機＋IMU 的 OpenVINS 離線及 live 基線 | P2 可信資料／校準＋固定 estimator；證明初始化、連續性、失鎖及性能 | PLANNED |
| **ONB-P4** | State／Observation、Navigation／Handover、Policy adapter、控制仲裁與恢復監督的 replay／SITL 整合 | P1 契約與適用的算法／模型；可先用一致仿真來源，不要求先有 P3 | PLANNED |
| **ONB-P5** | 前視＋下視非重疊 Multi-Camera VIO；按需評估地圖／重定位 | 穩定單目與兩路真實資料；各相機模型／時序、單路退化及基線比較 | PLANNED |
| **ONB-P6** | 真實定位／PX4 融合、控制接口、MCU 保護與受控飛行 | P3、P4、選定感測器組合與整機條件；另行授權 | NOT_AUTHORIZED |
| **ONB-P7** | 視覺辨識定位目標裝甲板→交接→指定姿態下以機腹接觸片受控接觸→分離→恢復飛行與估測→重新辨識 | P6、具備驗收的機體與策略／控制器；同一架次保持狀態連續 | PLANNED |

P2、P3、P5、P6 的正式數值門檻，需由最終配置、任務與量測在相應資格測試前確定。SLAM 是有收益才採用的選項，不要求完成完整在線地圖後才能推進其他模組。

## 3. 現在如何推進

2026-11-23 使用者授權 PC 八項準備工作，需求見 [SPEC §7](SPEC.md#7-pc-首飛準備批次2026-11-23)。唯一活動計畫延續 `onboard/.agents/plans/PLAN.md`；P0/P1 已驗收記錄保留於原計畫。

主線順序為首飛失敗診斷 → 142 g 光流／測距接入 → 異常退出；日誌品質、版本准入與虛擬串口可獨立推進。最後驗證隔離安裝及同輸入影像回放改善並清理暫存。本輪已完成並停止：第1–7項在明示PC範圍通過，第8項回放通過但優化未達成，候選已撤回。實體感測器、接線與飛行仍分開驗證。

## 4. 本輪退出與不包含的能力

P0 通過：可獨立建置與打包機載產物，ARM64 最小診斷在正式安裝位置執行，無總倉源碼運行依賴。

P1 通過：板端真實 USB／Tracking 與跨機 SITL 遙測共同運行，資料身份、有效性、故障與資源可觀測，錄製可回放，更新包可部署，傳輸出口不發送禁止訊息。

未具備實體輸入時可交付 host／staging 子成果，但整個 P1 不因此通過。P1 不證明真實 VIO、自主飛行、接觸恢復、最終載板性能或飛行可靠性。

## 5. 狀態與證據維護

里程碑狀態使用 `PLANNED / IN_PROGRESS / PARTIAL / ACCEPTED / BLOCKED`；單項測試使用 `PASS / FAIL / NOT_RUN / BLOCKED`。`ACCEPTED` 必須對應必要 gates，不能由測試總數推定。

在以下表格原地更新簡短摘要，不新增逐輪報告。詳細命令、診斷與當前步驟在 PLAN；正式重現入口留在 README／deploy 說明和可追溯產物中，不能只有本地 PLAN 才能使用。

| 節點 | 最新狀態／日期 | 代碼、配置與證據身份 | 未驗證項 |
|---|---|---|---|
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
