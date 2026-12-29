# RM27 Onboard — ROADMAP

## 主倉工作站 · 6edecde

機載程式沿用下列發布基準。離線重建未新增機載控制資格。

## 2026-12-28　Onboard 發布至 GitHub main

採用 `934981c` 上的兩筆程式提交。任務組合與離線驗證見 `29ab3f1`，ASM2 降落修正見 `175ce26`。隔離版含本機相依資料的 Onboard 測試 678 項通過。可攜檢查 32 項單元測試和 269 項 pytest 通過，另有一項依賴本機 reference-04 錄製，補齊後選測 270 項通過。六配方合成測試和九種故障反應符合預期。六份本機包設定預設皆關閉執行。

發布驗證保存在本機 `artifacts/reviews/onboard-main.Flp2xE3Z/`。下列各輪保留當時狀態及失敗紀錄。此次未重飛 PX4 模擬或真機，未變更 Non-RL、實機參數或部署。詳見[跨倉概況](../../../report.md)與[任務索引](../../MISSIONS.md)。

## 2026-12-27　接地後的降推時間與真機紀錄

唯讀重算 11 趟 ASM2 和 3 組單變數模擬對照，並篩查 30 份不重複的 MICOAIR_H743_V2 真機日誌。皆為 PX4 `d6f12ad`。ASM2 的 0.10 m/s 前饋使接地後的位置偏差緩慢增長。依垂直速度比例和積分控制計算，推力降至 0.10867 需 5.3244 秒，11 趟接地真值為 5.304–5.360 秒。按真機亦能觀察的近地低速時刻對齊，中位數為 5.340 秒。

三趟真機 AUTO_LAND 使用 0.30 m/s，從近地低速至重建低推力門檻 0.234，`move1`、`move2`、`12` 分別為 2.40、2.49、1.96 秒。真機有漏記且無物理接地真值，後兩趟有 kill，僅比較減推段。手飛與設定不同的舊紀錄另列。重算方法、原始雜湊、飛控事件與限制見本機 `artifacts/reviews/real-landing.pzfMQPBB/` 的 `README.md`、`inventory.csv`、`timeline.csv`、`results.json`、`verify.log`。沒有調參或新增實機驗收。

## 2026-12-27　ASM2 降落確認重驗

**完成。** 本次沿用主倉 `c923fe9` 加 G0–G6 工作目錄、PX4 v1.17.0 `d6f12ad`、ASM2 v1.0.0 和 MuJoCo 3.12.0。比對舊 `g5-o` 的 11 趟和新跑的同配方 11 趟，以 4 ms 模型真值判定最後一次接地，以 ULog 判定低推力、落地及上鎖，以機載 trace 判定 DONE。各段來自同一飛行的模擬時鐘，表中範圍為每段分別取極值。

| 階段 | 修正前，秒 | 修正後，秒 |
| --- | ---: | ---: |
| LAND 至最後接地 | 6.192–6.316 | 6.192–6.348 |
| 接地至推力指令首次達到低推力門檻 | 7.848–7.892 | 5.304–5.360 |
| 低推力至 PX4 確認落地 | 3.000–3.016 | 3.000–3.016 |
| 落地至自動上鎖 | 2.004–2.012 | 2.004–2.012 |
| 上鎖至程式收到兩項確認 | 0.044–0.184 | 0.032–0.200 |
| **LAND 至 DONE** | **19.148–19.352** | **16.648–16.800** |

接地後，位置目標繼續向下推進。PX4 Auto 的速度上限原為 `max(0.30, 1.2 × 0.30) = 0.36` m/s。約 2.6 秒後垂直速度需求受限，比例項停止增加，只剩積分項緩慢減推。用飛控參數估算，推力指令每秒再降 0.02317，預計接地後 7.869 秒才降到 0.10867。原 11 趟最大預測誤差 23 ms。這段時間垂直速度估計有效，未觸發缺少速度時的 8 秒後備判定。

只在 `asm2_mission.py` 私有實例把 `MPC_Z_VEL_MAX_DN` 設為 0.70 m/s。模型在低推力門檻前需要約 0.63 m/s 的內部需求，0.70 是足夠的最小 0.10 刻度。原生 LAND 下降速度保持 0.10 m/s。首次接地前 100 ms 的實際平均下降速度新舊均在 0.099–0.101 m/s，解鎖到離地均為 7.984–8.188 s。保留 PID、飛控落地判定、2 秒自動上鎖和機載 20 秒時限。同一模擬實例在其他大幅下降動作也會採用新上限。

PX4 啟動時量測到地形來源位元於 1.592 s 出現、1.600 s 消失。以測距作主要高度來源後，著陸階段的 `dist_bottom_valid` 仍為假，符合落地偵測器三倍確認時間的分支。將地面測距設定提前到啟動時，兩組仍各需 3.008 秒。保留原判定。

本輪隔離 KVM 共 44 趟，包含對照及預期失敗。正式六配方 11/11，30 段真值保持、6,009 筆決策及 5,998 筆位置輸出通過重驗。20 秒最小餘量由 0.648 增至 3.200 秒。LAND 後延遲兩種回報 1 秒的閉環對照，舊限制逾時，新限制 17.800 秒確認。另從 0.65 m、0.80 m 各測一趟，分別 17.200 和 18.852 秒。短暫中斷光流 0.4 秒任務通過，中斷 7 秒仍判失敗，僅送一次 LAND，最終上鎖。

本機證據在 `artifacts/reviews/asm2-landing.kTqMJ5CP/`。查 `summary.json`、`landing.png`、`reviewed/summary.json`、`extra.json`、`verified-flow.json` 和 `guest/out/`。機載 678 項、主倉 1,122 項及 1,181 項子測試通過。未修改共用模擬器、Non-RL、實機設定或機載控制程式。未部署或發布。

## 2026-12-27　Onboard G0–G6（降落改善前）

本機主倉 c923fe9 加工作目錄修改。範圍限 [機載任務](../../MISSIONS.md)、本機工具與模擬驗收。版本和所有批次保存在 `artifacts/reviews/onboard-g0-g6.QnL9spV4/`。下列路徑相對於該目錄。

| 目標 | 實作和驗收 |
| --- | --- |
| G0 基準 | 凍結原有工作目錄涉及的檔案，機載測試 584 過。保留 `baseline`、`before.sha256` 和 `hardware-index`。 |
| G1 收斂共用流程 | 板端與 SIH 共用 MAVLink 和檔案處理。五份原有配方與改動前的 1,884 筆快照、2,177 次模擬呼叫一致。見 `cli-release/compatibility`。 |
| G2 動作組合 | 單一決策器支援十種動作。新增相對移動、指定位置、變高、轉向及帶時限等待。見 [waypoints](../../../configs/rk3576/waypoints.json) 和 `observations-release/summary.json`。兩段等待需兩筆新觀測，錯誤身份會逾時，回放也保留失敗。 |
| G3 Non-RL 接口 | `cli-release/shadow/` 以 reference-04 的 150 筆既有估計輸入重算診斷與封包，全部相符。最大樣本年齡上界 76.769 ms。只讀回放，沒有連線或控制權。 |
| G4 本機入口 | [onboard/mission](../../mission) 統一調參、模擬、監看、比較、回放和打包。六配方及九種故障反應符合預期，保留八次預期的任務失敗。見 `cli-release/summary.json` 和 `quickstart/`。 |
| G5 ASM2 閉環 | `guest/out/g5-o/` 六配方 11/11 趟，30 段真值保持，6,011 筆決策及 6,000 筆位置輸出複核通過。見 `verified-asm2-o/summary.json`。綠燈使用合成方位角。 |
| G5 SIH 閉環 | `verified-sih-n/`、`verified-sih-p/` 兩批各六趟，反轉配方順序。往返 12/12，36 段真值最長連續合格時間各為 3.78–6.40 s，5,949 筆決策一致。SIH 沒有機載位置輸出收據。 |
| G6 回歸與使用 | `onboard-complete` 672 過，`root-complete` 1,113 過和 1,181 子測試過。無資產 CI 複本 263 過、reference-04 跳過一項，含紀錄的本機選測 264 過。六配方本機包校驗通過，執行均預設關閉。 |

SIH 早期 `g5-final-sih` 遠端真值只有 2.94 s，判定失敗。現版只在 SIH 驗證時調整模型的估計、跟隨參數和起點平均。每段額外收斂 3 s 後要求三維估計誤差 ≤ 5 cm 才啟動或重啟原計時。兩批共 12 個不同 ULog 的氣壓、GNSS 和磁力計飛行中最大間隔為 50、125、120 ms。起飛期測距最後融合年齡峰值可達 4.99 s，路線期最大 30 ms。部分 HOLD 仍有短暫超差，驗收要求在每段內找到連續合格 3 s 的真值。見 `g5-p-stats`、`g5-n-receipts.json` 和 `g5-p-receipts.json`。

首輪 `asm-2` 的完整 uORB 輪詢週期過長。已在收到完整回覆後提早查下一項，未延長融合有效期。`asm-4-custom` 只測得 2.98 s，僅在 ASM2 多保持 0.2 s，驗收仍需連續 3 s。`g5-final-asm2` 有兩趟在 LAND 自動雲台命令群後記到相同時間的狀態事件，原生 ULog 時鐘檢查拒收。固定 PX4 模擬子程序的 CPU 後重跑，沒有刪樣本。上列結果限模擬和離線，未發布、未部署、未操作實機。

`g5-o-landing.json` 記錄 ASM2 解鎖至離地 7.984–8.188 s，發出 LAND 至接觸地面 6.192–6.316 s，接觸至上鎖 12.852–12.900 s。PX4 上鎖後程序仍需收齊狀態，整段確認最長 19.352 s，距 20 s 超時僅餘 0.648 s。此為改善前的基準，重驗見本頁上方。上述時限、機載配置及真機參數均維持原值。

以 11 趟實測的確認時間單獨重放程式的降落判定，假設在第 20 秒準時檢查，只有最後確認額外延遲。延遲 500、650、750、1,000 ms 時，分別有 0、1、6、11 趟逾時。55 個案例均只發一次模擬 LAND，之後沒有位置輸出。這是模擬收件延遲的條件測試，無法預測真機發生率。見 `landing-window.json`。

故障注入另列。`guest/out/g5-q/` 截斷 20 筆合成光流時任務完成。截斷 350 筆時，機載程序在模擬時間 28.004 s 已偵測融合過期，當時 `cs_opt_flow` 和 `xy_valid` 仍為真。30.504 s 只發一次 LAND，之後沒有位置輸出。31.176 s 飛控發布水平位置和速度無效，31.188–34.332 s 進入 DESCEND 再返回 AUTO_LAND，49.248 s 上鎖。處置符合預期，任務仍失敗。見 `verified-flow-q.json` 和 `flow-events.json`。後者列切換時刻，前者列有記錄的失效樣本首末時刻。

## SIH 標準往返（先前結果）

2026-12-27　[完整往返入口](../../MISSIONS.md#完整往返驗證) 在本機原生 SIH quadx 以具名和自訂配方各通過一次閉環、回放和獨立真值核對。三段連續合格秒數分別為 3.20／5.60／4.44 與 5.98／3.34／5.82。僅限模擬器專用設定，額外收斂期 3 秒，原 0.15 m 與 3 秒判定維持。自訂版有短暫氣壓計逾時，未中斷測距高度融合或位置有效性。見主倉 artifacts/reviews/sih-drift.Ta83OBzd/khz-{roundtrip,custom}/summary.json。尚無重複可靠度或機載光流證據。

## 可組合位置動作（先前結果）

2026-12-27　五種位置動作已支援 JSON 和 Python 編排。主倉工作目錄 8731630，任務選測 160 項、主倉 997 項通過。四個舊配方模擬輸出一致。三段各停 3 秒的自訂往返在原生 PX4 SIH 三趟均超時。第三趟到達最後懸停，清理後確認模擬落地上鎖，仍未完成任務。未部署、未實飛。另測只在遠端停 3 秒的五動作序列（sih.A74WOYbW）。1,735 筆 SIH 收據與決策嚴格回放通過。97.85 秒請求降落，收到接受回覆，100 秒探針停止時尚未收到上鎖確認，之後 PX4 日誌和 ULog 顯示落地上鎖。保留原始 workflow_passed=false。決策層已通，完整閉環驗收仍未通過。

證據在主倉 artifacts/reviews/mission-actions.A2KCrlBd/。

## 往返 SIH 重驗（2026-12-11）

FAIL：MissionSteps + mission_sitl在新建SIH進程100 s未完成首個3 s停留，最長2.573 s；未前進或返回。清理後已落地上鎖。1kg/GPS SIH與板端光流／simple_hover起飛鏈不同，不能因此批准真機，也沒有證明爬升前饋。證據 `artifacts/flights/sitl/roundtrip-20261211.lraWnBD4/analysis.json`（總倉相對路徑），原始summary保留false。下一步隔離估測／控制鏈，原容差不變。

## 跨線同步快照（2026-12-10）

位置任務收斂與重審已有本地 81 PASS 記錄（simple_hover／mission_steps／visual_mission）；本次文件同步未重跑。四配方共用動作，終態與成功語意已修正；新版未部署，先前 roundtrip／green SIH 失敗未改寫。Non-RL 已有的保存參考與狀態／權限接口見[協作索引](../../../docs/INTEGRATION.md#onboard-non-rl-cooperation)。Non-RL O13 是預設關閉的 zero-physics 候選，並非本機位置任務或實飛控制已合格；接觸／恢復 consumer qualification 尚未完成。以下其他里程碑保留其具名範圍。

2026-12-05 Asia/Shanghai：H1 平台接入補充 PASS。依 V0 載板圖修正 Type-C PD FUSB302 的 DT 父控制器由 I²C5 改為硬體 I²C6（1.8 V、GPIO2_B7 IRQ、I²C6 M0 GPIO0_A2/A5）；保留 I²C5 RTC／GPIO 擴展器。候選離線 FIT 與警告／payload hash 驗證 PASS，rk1 寫入／全讀回／重啟後 Wi-Fi、SSH、`6-0022` 與 `typec_fusb302` 綁定 PASS。此結果只資格化軟體 I²C 路由與 kernel driver，不資格化外接 PD／USB 資料交易；Camera＋raw IMU／時間／標定／VIO 里程碑仍未提前。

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


**2026-12-03 America/New_York 更新：** 使用者已換成Frank-S V1圖示AR0234模組；圖紙22-pin／2-data-lane／1920×1080，實裝ID與模式未讀。H2新模組接入前置盤點，舊OS04A10四線配置不沿用；MCLK/NC及1.8V DOVDD對外I²C電平仍待證據。本輪嚴格SSH8秒逾時255，無板端變更；H3既有989筆／974有效raw結果保留。詳相機筆記「2026-12-03 新相機收件」，證據`artifacts/camera-reference-frank-v1/intake.json`。

以下為各歷史批次，當前相機選擇以上述使用者更新為準。


> **較早判定（2026-12-03 Asia/Shanghai）：相機USER_PAUSED，H3 raw smoke PASS／整體PARTIAL。** 本輪V0 boot83fae532…0c65，boot339a2273…ccadd不變；version/doctor PASS。ICM-45686 WHO_AM_I三次0xE9，暫時GPIO-SPI＋官方TDK HAL完成5秒／200Hz請求，989筆／15,824bytes，排除15筆啟動後974筆有效。SPI→FIFO→CSV／寄存器讀回／既有VIO IMU格式稽核及sensor關閉／pinmux還原PASS。tick312/313、4次相符回捲；主機delivery197.9216Hz，平均specific-force模長9.78803m/s²。沒有後續invalid或tick異常／FIFO-full觀察，但實體缺樣／飽和未知；名義16µs時鐘CODE_SUPPORTED，clock_qualified=false，軸向／安裝／noise未資格化。新版有界200/400Hz入口與hash來源已備，8 parser tests及PC嚴格C編譯PASS；新版native／30秒400Hz因SSH連線前逾時仍NOT_RUN。UART6未開啟，H10被動接收仍待接入；相機同步／標定／真資料VIO／融合未執行。沒有boot/DT、FC或發布變更。證據 `artifacts/rk1-noncamera/summary.json`；[實裝與資料限制](../../../docs/REAL_HARDWARE.md#rk1-actual-icm-45686-identity-and-raw-diagnostic--2026-12-03-asiashanghai)、[操作入口](../../../deploy/rk3576/carrier_v0/README.md#icm-45686-有界診斷)。
>
> 本輪機載回歸376 PASS／30 SKIP／1 FAIL／10 ERROR；後11項同為歷史Non-RL錄製鎖與當前HEAD的reference_codec.py hash不符，已獨立重現，未修改其他任務。新增IMU tests 8/8 PASS；整組回歸不是PASS。
>
> 以下為歷史各輪判定；其中的「當前／本輪」不覆寫上方最新非鏡頭工作狀態。


> **當前判定（2026-12-02）：使用者確認同款同批 OS04A10，恢復 H2-CAM0；影像仍 FAIL。** 本輪實板6秒baseline、10秒4800=44→64→44單變量、6秒PHY唯讀診斷均0bytes／DMA0、timeout124；A/B還原PASS，PM引用各boot內14→14／7→7。最後boot13237a71…e1c8，完整boot339a2273…ccadd不變；中途boot變化非本輪指令觸發、原因未知，暫時PM修正已重套且當前active。clock/data0～3內部ready均1、settle301/124符合720Mbps配置，仍ECC2；ready不能證明lane電氣品質。H3盤點為繼承證據、raw仍BLOCKED。沒有boot/DT/供電/lane/IMU/飛控變更；有效錄製及180°預覽NOT_RUN。下一步核對實際MIPI收發介面／波形與匹配BSP，不再無差別重試。證據 `artifacts/rk1-os04a10-config/reference-resume-summary.json`，詳[相機續測](../../../docs/notes/openvins_camera_selection.md#同款模組確認後的-cam0-續測2026-12-02)。
>
> **收尾接入再次BLOCKED：** 兩次各8秒SSH逾時255、未登入，目前boot／PM狀態UNKNOWN；上述active／idle是最後成功測試的觀察，不代表現在仍在線。失敗記於 `artifacts/rk1-os04a10-config/reference-resume-final-state.json`，未重刷／重啟。
>
> 此前H3判定（本輪未重跑）：**IMU唯讀盤點完成，raw採樣BLOCKED**。rk1 boot1ba7f65f…f871，SPI3停用且沒有sensor child/master/device；GPIO3_A0/A1由UART3占用、A2/A3由CAN1占用。SPI3預設CS1還會占圖紙INT1的GPIO2_D7，後續須僅CS0。未見ICM相容driver，唯一IIO為ADC，實裝晶片ID未讀。當輪沒有修改DT/boot或操作飛控。[硬體盤點](../../../docs/REAL_HARDWARE.md#rk1-imu-connection-inventory--2026-12-02)與 `artifacts/rk1-imu-inventory/summary.json` 保存證據。
>
> 上一boot的H2證據（2026-12-02）：H2-CAM0 **PM修正於原生取圖鏈PASS，影像FAIL**。同boot 0f11a90d…0644，四線/2688×1520/BG10：修正前6秒2次初始化假錯、PM usage7→9；暫時ftrace函式替換後兩次各6秒，0次假錯、usage9→9，graph不變；仍0bytes/DMA0、ECC2快照60598/59237。卸載/重載對照亦PASS。該驗證boot結束時PM修正module active，未寫boot；本輪新boot已不在，未重套；正式內建整合缺匹配BSP source。供電仍未實量，H2未完成。證據 `artifacts/rk1-os04a10-config/driver-diagnostic/{pm-native-pipeline,pm-runtime-final-state,pm-fix-manifest}.json`；來源補丁與限制見[載板操作手冊](../../../deploy/rk3576/carrier_v0/README.md#os04a10-pm-修正與實板驗證)。
>
> 以下各「最新／當前」為此前測試階段，當前狀態以上段為準。

> 當前再測：2026-12-02 使用者now try again後SSH已恢復（此前3次逾時為前一時段），新boot ID1a4c9770-e811-4932-9fc5-bfaee6e88368，完整boot hash339a2273…ccadd相同。相同4lane/2688×1520/BG10/non-HDR首幀8秒timeout124，仍0bytes/0幀；串流2秒快照ECC2=69154、DMA end全0。H2接入恢復PASS、影像FAIL、10秒錄製NOT_RUN。本輪未重啟或修改配置，未碰飛控；180°預覽仍無有效圖可產生。板端wall clock回報2026-04-27，與工作站日期不符，原始記錄保留並另加host觀察時間；不能作曝光/同步證據。最新證據 artifacts/rk1-os04a10-config/cam0-retry-20261202T124908Z.json；板端raw路徑/var/tmp/rm27-camera-diagnostic/cam0-capture/retry-20260427T194911Z.raw。下一步仍是硬體差分對/模組lane核對與軟體PM缺陷的獨立診斷，不能由ECC2單獨確診硬體故障。

> 本次重試：2026-12-02 使用者再要求try again：綁wlp5s0/嚴格host key對rk1=10.4.178.206連續3次SSH皆8秒連線逾時（exit255），未登入、未執行取圖，當前boot/相機狀態UNKNOWN；不能把本輪記為影像再度FAIL。工作站Wi-Fi為10.4.135.84/22，至目標路由存在；無法判定板端供電/租約/網路。H2本輪接入BLOCKED、取圖NOT_RUN；前輪同配置8秒0幀/ECC2=67414僅為繼承證據。本輪無板端變更。證據 artifacts/rk1-os04a10-config/cam0-retry-connect-20261202T124743Z.json。下一步確認rk1供電/Wi-Fi及目前IP，恢復SSH後重用retry_cam0.py；保留原host key，不刷boot、不操作UART6飛控。

> 再測：2026-12-02 再次依使用者要求重試CAM0：SSH嚴格驗證成功，新boot ID25817b59-5e50-49e8-b934-817f5251ec90（本輪未重啟）；完整boot hash仍339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，原生8-0036 driver仍綁定。相同4lane/2688×1520/BG10/non-HDR配置做8秒首幀採集，timeout124、0bytes/0幀；串流2秒快照見ECC2=67414、DMA end全0。這是新boot的counter快照，不與先前63265直接當錯誤速率比較。H2影像仍FAIL，尚無180°預覽或10秒有效錄製。本輪未改boot/driver/模式/飛控。證據 artifacts/rk1-os04a10-config/cam0-retry-20261202T123906Z.json；板端raw與JSON /var/tmp/rm27-camera-diagnostic/cam0-capture/retry-20261202T123906Z.*，raw為0bytes。

> 當前H2-CAM0：2026-12-02 H2-CAM0：原生I2C8/0x36讀得0x530441、os04a10 00.01.05綁定與CSI0 graph PASS；boot339a2273…ccadd已完整寫入/讀回，V0重啟/嚴格SSH/完整hash PASS（boot62ad3c98-f98c-487c-a068-f41f5e1d53d6），CAM1僅為隔離測試停用。2688×1520/BG10/non-HDR首幀12秒及兩次4/6秒有界診斷均0bytes/0幀，影像FAIL、10秒錄製NOT_RUN。串流中proc見MIPI ECC2=63265、DMA end全0，優先核對差分腳序/極性/接觸及模組實際lane；不是已證明硬體故障。一次完整I2C trace549次傳輸皆成功，包含0100=01；初始化錯誤不能直接當I2C斷路。實裝kernel反組譯另見s_power保留pm_runtime_get_sync正回傳參與錯誤判定的條件性缺陷，尚未量測該回傳/修改driver，與CSI錯誤因果未定。原始Bayer不旋轉；衍生預覽decode後轉180°，後續算法輸入與標定必須匹配，尚無可旋轉影格。證據 artifacts/rk1-os04a10-config/cam0-native-result.json。
> 以下「最新」引述按此前階段保留；當前判定以上述原生CAM0首幀診斷為準。

> 最新H2小步：CAM0以可撤除GPIO I2C控制通道讀0x530441身份PASS，暫時模組/adapter88已卸載，無boot改動。原生I2C8/CSI0影像NOT_RUN；CAM1前boot身份PASS、重接後本boot讀取FAIL，非雙路同時驗收。證據 artifacts/rk1-os04a10-config/cam0-temporary-probe-result.json。

> 最新：兩模組接入後CAM1/I2C9已Detected OV530441、driver綁定，晶片身份PASS；init registers寫入有錯、出圖未驗。CAM0/I2C8 disabled尚未測，隨後SSH逾時；H2仍PARTIAL/BLOCKED。證據 artifacts/rk1-os04a10-config/two-camera-first-check.json。

> 最新V0實測：修正版boot30f3f2c7…52ae的載板啟動/Wi-Fi/SSH PASS（rk1=10.4.178.206）；OS04A10身份讀取FAIL ID000000/ret-5、media無sensor，H2仍BLOCKED/取像NOT_RUN。probe期間24MHz與reset軟體切換可觀察，電氣連通未驗；待模組型號/pinout/接口核對。證據 artifacts/rk1-os04a10-config/carrier-return-result.json。

> 本輪補齊修正版原開發板 DEBUG UART0 完整啟動證據：DDR/U-Boot/Linux/Debian及ADB PASS，boot hash30f3f2c7…52ae；有周邊/無相機錯誤，未見Abort/panic。可換V0進H2實板probe，camera/時間/標定仍未驗。證據 artifacts/rk1-os04a10-config/uart0-boot-summary.json。

> 最新：相機修正版 30f3f2c7…52ae 在原開發板連續兩次正常重啟、完整 boot hash 與 ADB PASS；實裝 OS04A10 driver 已執行 probe（未接相機，ID讀取失敗）。已準備使用者斷電換回 V0 載板測試。載板 Wi-Fi／相機身份／取像仍待本配置實測，不作 H2 完成；詳見相機筆記及 artifacts/rk1-os04a10-config/checks.json。

> 最新恢復：rk1 已在原開發板透過 Maskrom 恢復原始 boot，Linux ADB／整分區 SHA256／doctor PASS，UART6 getty inactive。當前相機候選不再生效；V0 與相機仍待驗，根因未定位，不原樣重試。證據 artifacts/rk1-os04a10-config/recovery-result.json。

> 最新：GMAC0 衝突已在候選中修正；相機 boot 17932a13…6a43 已寫入並全分區讀回 PASS，重啟後 SSH 多次逾時，H2 BLOCKED／相機 probe NOT_RUN。loader／原始與成功 Wi-Fi boot 已核 hash；等待原開發板 USB 接入查啟動／恢復。新證據 artifacts/rk1-os04a10-config/activation-result.json；下面未部署的描述為先前階段。

> 2026-12-02 最新實測：rk1 下電重啟後 SSH 恢復，boot hash／備份一致，UART6 getty inactive。CAM1 reset GPIO3_A4 被 GMAC0 的 eth_clk0_25m 占用；既有相機候選不可部署，H2 BLOCKED。詳見相機筆記「上電後實讀」與 artifacts/rk1-os04a10-config/post-power-cycle-check.json。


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

- 2026-12-02：使用者澄清 OS04A10 為 22-pin 且已接，先前要求 22→15 轉接線不適用；明確要求配置。已核對並原樣保存 81,574-byte 參考 ZIP，23/23 manifest 大小／hash PASS（archive 24 檔），來源 data/hardware/os04a10_reference/。取用模式／時戳／完整性方法，灰度／KLT／測試／舊標定已有相同本機版本，不重複匯入；舊 MaixCAM2 高速／標定／PX4 結果不作 rk1 資格。依 V0／YR7635 pin table 修正 CAM1 reset=GPIO3_A4，移除會占 Wi-Fi pins 的原廠 PWDN／power。已做四-lane 診斷 boot 候選，hash 099baa94…a5af4；固定 node offsets、kernel/resource 逐 byte、FIT hashes、CSI 雙向 endpoint 及 dtc 解碼 PASS，58 warnings 與基線類別／數量相同。原成功 builder 未動。候選 artifacts/rk1-os04a10-config/，board_qualified=false；four-lane 與模組腳序仍未實證。板端成功 boot hash 曾讀回 0df83ba8…5395，但後續 SSH 查 GPIO／恢復通路兩次逾時，尚未部署或重啟。H2 PARTIAL／板端啟用 BLOCKED，恢復 SSH 後核對占用／模組腳序／備份與恢復再進 probe，不因候選離線通過宣稱相機可用。詳見 docs/notes/openvins_camera_selection.md「2026-12-02 參考包取用」。

- 2026-12-02 使用者最新回報已接相機後重新唯讀檢查：SSH 成功，boot ID 已變為 c76b9618-b812-456e-a42a-011369d49444。OS04A10 driver 仍為核心內建，但兩個 OS04A10 DT 節點均為 disable；沒有 OS04A10 I²C driver 綁定，10 個 media topology 均未見相機 sensor。IMX415 6-0037 仍 probe 失敗（ID 000000、ret -5），不是 OS04A10 實測身份。H2 取像 BLOCKED／NOT_RUN，不能用此結果判定相機壞掉。使用者先前更正原盤點時未裝相機，本次才回報接入；兩批不能當成已接相機的相同測試條件。下方插座依 PCB 走線與原理圖對應 CAM1／J321、CSI3／I2C9_M1，屬圖紙配對，未量測導通。證據 artifacts/rk1-camera-connected-20261202T090001Z/；沒有改 DT、重啟、控制 GPIO、取像或操作飛控。下一步核對模組完整型號、轉接線 pinout／lane 數與 CAM1 的 reset／MCLK／供電，再準備相機專用配置，不能只翻 status。

- **H2 相機接入：** 2026-12-02 H2 唯讀盤點完成，取像 BLOCKED。使用者確認 OS04A10 已接，實際插座／完整模組型號待補。rk1 同一 boot ID 23fb6447-e0c7-444a-959a-7b98fc94b052，65 個 video 節點、8 個 subdev、10 個 media topology；未見 sensor entity。CONFIG_VIDEO_OS04A10=y，但 i2c@2ac90000/os04a10_0@36 與 i2c@2ae80000/os04a10_3@36 的 status 均為 disable。原廠 imx415_3@37 為 okay、I²C 6-0037 未綁 driver，開機日誌 Unexpected sensor id(000000), ret(-5)。此為錯配／未配置線索，不是 OS04A10 已探測或硬體損壞證明。v4l2-ctl／media-ctl 可用；未取像、未設定模式，未改 DT／GPIO／服務或飛控。topology 首次 SSH timeout，重試成功；本機首次解析空 JSON 的錯誤已修正處理，不是板端故障。證據 artifacts/rk1-h2-inventory-20261202T082016Z/，summary.json passed=false 僅表示 H2 取像尚未通過。下一步取得實際 CSI 插座／模組接腳來源，核對 I²C／lanes／供電與控制腳，再準備可審閱配置；不盲目啟用原廠節點。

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

2026-12-02 H1 更新：使用者更正成功當次供電為 2S／520 mAh 電池；8 V／2 A 可調電源屬另一輪未連上且根因未定。經 UART6 取得 login，工作站以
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

接線收據（本機歷史路徑 `../../.agents/runs/autonomy_01/px4_planning_context.json`） **PASS**，SHA-256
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
後續三引擎固定輸入比較（本機歷史路徑 `../../.agents/runs/autonomy_01/mujoco_bvh_fix/comparison.json`）已完成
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

2026-11-28 使用者要求規劃「拿到新板後的調試順序」；2026-11-29 回報核心板已到、手飛與光流穩定，並詢問到完整任務的順序。2026-12-06 已完成一次實板 UART6／MAV1 的 921600 receive-only check；沿用 `onboard/.agents/plans/plan_sensor_pipeline_01.md` 管理感測管線進度，保留其原 P0／P1 證據，不改寫獨立首飛模擬計畫。

基本自主控制與真實感知可並行：前者沿 FF1，先板端接 PC SITL，再核對真飛控通訊與接管／失效退出，分段驗證依賴現有光流定位的起飛、短程移動與降落；後者沿下列感測順序。FF1 不以 VIO／SLAM／RL 完成作前提。真實 VIO 先旁路記錄，再驗證共同座標、時間、重置與 PX4 融合，之後重驗基本航段。目標感知須另有可信的板面相對幾何，才能進入非接觸接近／退出；指定姿態接觸、分離、飛行與估測恢復、同架次重獲仍逐級驗收。此處是依賴說明，詳細工作與執行範圍留在各既有計畫。

新板順序為：配置／板版及上電前供電核對 → 系統及安裝 → 相機 → raw IMU → 時間映射 → 固定安裝與標定 → 慢速配對資料的 PC 離線診斷 → 快慢比較 → ARM64 同資料回放／live → 並行健康及共同 body frame → 另定 PX4 融合與受控飛行。第一交付是可追溯 Camera＋IMU 記錄與 PC 報告；公開的[相機與地面試驗準備](../../../docs/notes/openvins_camera_selection.md#os04a10-地面試驗準備)保留資料要求與離線入口。

P2 仍 WAITING_HARDWARE、P3 PLANNED，P2／P3 正式數值 gate 在實際配置確認後、資格測試前確定；native pose adapter 仍 INVALID。921600 check 收到訊息且零發送，但因實測測距約 2 cm 低於 8 cm 光流下限、battery／ground／identity admission 未配置而拒絕通過；新板相機採集、標定、估測器、部署與飛行仍未完成，P6 NOT_AUTHORIZED 不變。下視未定、Schur USER_PAUSED，不以多相機／SLAM／訓練阻塞首個單目交付。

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
| ONB-FF1 | PARTIAL / 2026-12-06 | PC ASM2 142 g / 1 ms / flow-range，同腳本1 m→3 m→LAND/disarm 65.078 s；原門檻不變。新增 RK3576 `/dev/ttyS6 @921600`、MAV1 system 1/component 1 的 10 s receive-only check：3,075 訊息、0 發送、0 斷線／重連；近地 gate、測距 freshness、失效 `ABORT_LAND` 與 921600 UART tests 納入 onboard 回歸，`tests/onboard` 為 380 PASS／41 SKIP。證據 `artifacts/rk1-onboard-check-20261206/summary.json`；[日常入口](../../README.md)。 | check 因測距約 2 cm < 8 cm、battery／ground／identity admission 未配置而 FAIL（安全拒絕）；實測 `PRED_POS_HORIZ_REL` 未建立。舊1 kg SIH仍FAIL；真實日誌的辨識資料、慣量／力矩／真實flow、實體連線 qualification、無槳／系留與飛行未驗證。 |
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
