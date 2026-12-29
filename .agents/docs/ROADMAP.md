# RM27 — ROADMAP

## 工作站發布與驗收 · 2026-12-29

[工作站基準 6edecde](https://github.com/shiuhou/rm27_drones/commit/6edecde) · [Offline Checks](https://github.com/shiuhou/rm27_drones/actions/runs/52427763266) · [版本與責任表](../../docs/REPOSITORY_MAP.md) · [重建方法](../../deploy/vision_lab/README.md)

2026-12-29 發布回收驗證涵蓋七個子倉釘選、830 份工作站來源、六個專案 wheel 與 53 個實驗模組。主機 Tracking 80 項、工具 10 項、CTest 13 項和 VIO 336 項通過，缺 rosbag2_py 跳過 10 項。另有 56 項選測，範圍重疊。上述本機驗證與 GitHub CI 分開。ASM2 v1.0.0 核對 3,539 份檔案並載入 142 g 機體，零物理步進。先前 897 份來源的未發布工作樹快照包含其他開發內容，兩份清單不可互換。

同一套實驗入口仍需各自的影像、IMU、標定與原生執行檔。這次文件修訂沒有新增飛行、板端或感測效能結果。下一個整合決策取決於實機同步與計算延遲證據。

## Onboard / Non-RL 文件協作（2026-12-10）

已建立[雙向協作索引](../../docs/INTEGRATION.md#onboard-non-rl-cooperation)，兩邊 README／DESIGN／ROADMAP 互相可達。現有調用與候選接口分開，進度來源及本地缺失明示。這是文件同步，不是新的平台／接觸驗收；Onboard 軟體測試與 Non-RL 回放／native 結果保留各自範圍。

2026-12-05 America/New_York：依使用者要求先停用相機路徑、準備飛控台架。由OS04A10 boot339a2273…ccadd切回已保存V0無相機基線0df83ba8…5395，分區尺寸/目前hash/目標hash核對後寫入及全讀回PASS；UART6 serial-getty先disable/now，避免與已接飛控的MAVLink搶占。重啟後boot5a032376-b56c-4738-8c5a-a8556da61fcb，wlan0=10.4.138.70/22，SDIO AIC8800D80枚舉與firmware ready、SSH PASS；getty disabled/inactive。對/dev/ttyS6設定115200 8N1無流控後被動5秒讀取0 bytes，未取得MAVLink心跳，不能宣稱飛控已連通；可能仍需核飛控供電、TX/RX/GND、baud或飛控端串口設定。未發送任何飛控控制/參數/定位訊息。證據為本次SSH輸出及既有boot hashes；下一步先做有界MAVLink被動接收診斷，不啟動自動飛行。

2026-12-04 America/New_York：依使用者明確要求恢復OS04A10測試。五個歷史IP有界TCP檢查僅10.4.138.70回SSH；嚴格host-key登入PASS。由無相機基線0df83ba8…5395恢復原四線CAM0 boot339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，核分區/備份/目標完整hash，寫入及全讀回PASS，正常重啟後boot8f71aa23-e542-4509-b228-807863b5ebe7、SSH及完整hash PASS。開機probe及一次8-0036定點probe均ID000000/ret-5，未綁定；不是過往ID530441狀態。test pattern與取圖NOT_RUN，不能套用固定subdev4（現為CSI接收器）。目前實體是否已換回OS04A10/CAM0待使用者確認；未再改lane/PM/供電/IMU/時間/飛控。證據 artifacts/rk1-os04a10-config/restore-test-pattern-20261204.json。板端保持此OS04A10測試boot；AR0234仍為產品相機選擇，本次僅依授權暫時回測歷史模組。

以下記錄限較早測試時點。

2026-12-03 America/New_York 冷啟動對照完成：相機保持接著，板端完全斷電後上電，仍使用V0無相機boot基線0df83ba8…5395。UART6登入PASS，boot5e3a7d3a-6622-4b05-9e80-e02587494274；AR0234 module/I²C節點不存在。mmc2在400/300/200/187.5kHz四次初始化均Timeout，無wlan/IP；SoC單次41.615°C。這排除只由AR0234 driver執行或軟重啟殘留造成，支持相機接入與載板共用電源/電氣/接觸互動，仍非直接量測根因。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{baseline-camera-attached-cold-uart.txt,baseline-camera-attached-cold-summary.json}。下一步停止反覆改driver，量測相機接入前後3.3V、I²C上拉與Wi-Fi供電/RESET；相機身份與影格仍NOT_RUN。

2026-12-03 America/New_York 相機接著/停用配置對照：使用者裝回相機後boot88743764…7616、AR0234候選fb9d1a7b…ef970再現無wlan/SDIO四次初始化逾時及sensor probe -110；第一個SDIO逾時4.681秒早於driver載入7.581秒。核對64MiB分區、原始基線備份0df83ba8…5395和現候選回退副本後，僅boot還原V0無相機基線，寫入/全分區讀回PASS。systemctl reboot後bootfff7356d-6f41-40a6-988d-4d850f937b42、基線hash一致，無ar0234 module/8-0010節點，但SDIO仍四次初始化逾時、無wlan；UART6可登入，SoC單次48.999°C。這是軟重啟對照，不能排除接相機後的電氣/鎖存狀態延續；相機保持接著的基線冷啟動仍NOT_RUN，尚不能宣告載板設計故障。當前板端停留無相機配置，driver及候選映像保留。下一步保持相機接著，實體完全斷電再上電，從UART6核SDIO；此後才決定硬體量測。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{camera-reattached-uart.txt,baseline-control-write-uart.txt,baseline-camera-attached-uart.txt,baseline-camera-attached-summary.json}。

以下均為較早測試時點，當前boot以上述無相機基線為準。

2026-12-03 America/New_York 拔相機對照：使用者回報已拔相機並重新上電；UART6登入PASS，boot4b08d4d9-4e9f-4229-ba34-6491b949a5fa，完整boot仍fb9d1a7b…ef970（與接相機失敗時相同）。SDIO兩functions枚舉、wlan0連RM27-carrier-HKUSTGZ，IP10.4.138.70/22、MAC14:0a:02:3c:89:30；嚴格host-key之ssh -B wlp5s0 rk1成功exit0，同boot ID，當次未匹配SDIO timeout/crash。SoC單次35.153°C，不是受控溫度對比。支持相機接入與故障相關，但一次拔除加重啟仍不能排除間歇性啟動問題，未定位共用電源/電氣根因。未改配置。相機ID與影格仍未成功；下一步先核CAM0模組供電與pinout/電平並量測，不盲改Wi-Fi driver。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{no-camera-wifi-uart.txt,no-camera-wifi-summary.json}。

2026-12-03 最新實測：UART6 115200成功登入rk1，boot ID 371a25cc-3c3b-46d2-ae30-6cc51df9b1b6；完整boot SHA256 fb9d1a7b…ef970與AR0234候選一致。rm27_ar0234已載入，運行DT的I²C8對應2acb0000，驅動解析2 data lanes；啟動probe及一次定點重新probe均在I²C控制器報timeout（ipd0x00/state3），sensor probe -110，未完成driver binding或chip ID識別。drivers_probe寫入exit0僅表示請求受理，不是probe成功。單幀NOT_RUN，H2仍PARTIAL；未進入MIPI串流，不能歸因lane/畫面格式。無wlan且mmc2初始化逾時，SSH最後已知IP仍逾時。SoC單次45.307°C。未改boot/driver配置，未重啟。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{uart6-retry-latest.bin,runtime-detail-uart.txt,runtime-reprobe-uart.txt}。下一步核相機端3.3V、I²C SCL/SDA電位/波形與模組地址/時鐘條件；目前不能區分供電、電氣或路由原因。

以下舊敘述限其原測試時點。

2026-12-03 America/New_York 09:56 最新接入：更換V0載板後，rk1=10.4.138.70、MAC尾碼89:30，boot0df83ba8…5395；UART6與7/7次SSH在180秒閒置觀察通過，SDIO/command-crash錯誤匹配0。上一MAC89:1c載板曾發生SDIO錯誤與命令佇列崩潰，長時穩定與硬體根因尚未資格化。AR0234尚未部署。證據`artifacts/camera-reference-frank-v1/local-access/new-carrier-retry-summary.json`。以下較早BLOCKED/暫停敘述限其測試時點。

2026-12-03 America/New_York 發熱回報：使用者稱V0異常熱、位置未知；已要求斷電但未確認，停止硬體連線重試。電壓/電流/溫度/現boot未知；離線187個CPU/OPP/調壓/溫控/風扇節點相對原始DT無變更，不構成V0電氣或runtime資格。先定位熱點與量供電，證據`artifacts/camera-reference-frank-v1/local-access/thermal-config-review.json`。

2026-12-03 America/New_York 接入更新：使用者已回V0，本機rk1 HostName改10.4.176.93並保留嚴格host key；3次8秒SSH皆timeout255，本機新舊IP及ceo3060新IP TCP22皆逾時。當次boot/SDIO/租約NOT_READ，接入BLOCKED；需取得當次租約/可登入console。此前原開發板ADB成功、AP6275P被carrier DT停用及V0 syslog地址變更證據仍保留，不能冒充本次V0在線。主證據`artifacts/camera-reference-frank-v1/local-access/carrier-return-new-ip.json`。


本表管理跨倉依賴和階段；各元件 ROADMAP 管理本身里程碑。
細節和門檻見 [SPEC](SPEC.md)，完整跨倉證據摘要見本地 [report.md](../../report.md)。
未列為活動計畫的研究仍由使用者安排。

| 節點 | 已有證據 | 尚待／依賴 |
|---|---|---|
| 視覺組原碼交付（2026-11-26） | Tracking／VIO／Onboard source-only 套件及[閱讀／PC 檢查入口](../../docs/VISION_REVIEW.md)；倉庫外解包完成具名測試與 Linux 建置 | 三倉main已發布（root40ebadf／Tracking8ac514f／VIOd78e3ab）；review快照保留，Write邀請待GitHub帳號。raw、native upstream／依賴與真實硬體資格另取／另驗 |
| 六份共用契約 Phase 1–4 | [Phase 1.1 凍結草案](contracts/README.md)、[Phase 2 schemas](../../contracts/v0.1.0/README.md)、Phase 3 稽核與 [D1–D4 決策](contracts/PHASE3D_DECISIONS.md)；[Phase 4 離線子集](PHASE4_OFFLINE.md)已有證據 | 契約／schema 未升版；runtime、canonical 四 Q evaluator 與完整 native feasibility 仍未資格化；不把歷史 readiness 判定當作目前所有工作均未開始 |
| G0 Scenario Admission | [G0](G0_HANDOVER.md)三筆錄製仿真估測通過具名 profile 接納、回放及本機 consumer 型別建立；歷史101項、後續具名重驗109項PASS；11檔closure於2026-11-18發布為19846d0 | 單一 family／dev，Dataset Readiness BLOCKED；舊 PX4 記錄不合格、完整 actuator／authority 歷史未建立，不能用相鄰 frame 補獨立資料 |
| 5060 N1 自主接管與敏捷接觸 | [N1 Roadmap](../../components/rm27_non_rl/.agents/docs/ROADMAP.md)：N1-A具名非接觸PASS；N1-B具名開發飛行已有terminal／replacement實際接管與部分限時query證據；G0 closure已發布，N1本機研究須分開核對 | N1-B仍FAIL／MODIFY：原8次及另批1次native額度均耗盡，零物理接觸；最近replacement未改善capture gap，完整恢復／四Q未資格化。兩次原獨立case未接管且未證實合格退出；之後已成exposed regression，不能再當held-out |
| 共用 Sim 分工 | `components/rm27_sim/` 沿用原模擬器版本庫；舊名為相容 symlink | 共用 physics／場景／感測／回放與 Non-RL 算法分開驗證；不改 RL 或凍結來源鎖 |
| 共用資料接口與可重建 | 2026-10-30 合成跨進程接口及隔離重建通過，見 [接口驗收](../../docs/MILESTONES.md#current-pdf-aligned-acceptance) | 結果不外推至實機、閉環或後續配置 |
| RK3576 runtime | ONB-P0／P1及ARCH軟體gates已有具名驗收；2026-12-03 V0 ICM-45686身份與5秒raw smoke PASS（989筆／974有效），H3整體PARTIAL；詳見 [Onboard ROADMAP](../../onboard/.agents/docs/ROADMAP.md) | AR0234候選建置／部署完成，ID與影格等待UART6 USB接入；IMU clock/body/noise與長窗未資格化，native OpenVINS adapter仍INVALID；同步、標定及持續資源依原里程碑 |
| 自主任務實作（2026-11-30） | 無羅盤診斷首飛及完整非接觸RGB視覺路線原生PC閉環PASS；原門檻與已知map／bearing分工，原生ODOMETRY被動採集／事件回放PASS，離線報告與外部fixture可用，見 [Onboard進度](../../onboard/.agents/docs/ROADMAP.md#自主任務實作進展2026-11-30) | 原場地碰撞計算0.159×即時、解鎖前FAIL；真近地profile預檢FAIL；RK3576未開機；VIO仍缺真標定／健康；既有接觸候選的估測／事件／直接motor接口未接PX4，原生漫反射鏡片重獲FAIL、明示燈亮18/22只屬影像回放。真機／live-view NOT_RUN，未發布 |
| PC 首飛準備（2026-11-23） | 同腳本142 g ASM2數值光流／測距SITL完成1 m→3 m→LAND；資料准入、異常退出、PTY、日誌品質及隔離安裝已有驗證，見 [Onboard](../../onboard/.agents/docs/ROADMAP.md) | 真實感測器／UART／飛行仍分開；影像速度候選無收益已撤回，辨識與獨立留出情境待研究；舊SIH失敗保留 |
| 共用模型與仿真 | 模型版本、場地與結果按 [共用機體索引](../../data/shared_aircraft/README.md) 及 Sim 證據管理 | 結果限於原模型、配置及測試場景 |
| 系統整合 | 依 [現行驗收](../../docs/MILESTONES.md#current-pdf-aligned-acceptance) 逐層累積證據 | 感測、控制和完整任務分開驗收；不得由單項結果推定整機通過 |

只在里程碑、依賴或正式判定改變時更新本表；單次工作與待辦留在對應本地計畫 §0。
N1 不等待或啟動 R9 訓練。共同 fixed-handover 與全導航能力比較須先有同身份、
按來源家族隔離的情境與評分證據；G0 離線通過不代表這些條件已全部成立。
