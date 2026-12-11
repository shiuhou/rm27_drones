# RK3576 單目 OpenVINS：相機與鏡頭選型筆記

2026-12-04 America/New_York：依使用者明確要求恢復OS04A10測試。五個歷史IP有界TCP檢查僅10.4.138.70回SSH；嚴格host-key登入PASS。由無相機基線0df83ba8…5395恢復原四線CAM0 boot339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，核分區/備份/目標完整hash，寫入及全讀回PASS，正常重啟後boot8f71aa23-e542-4509-b228-807863b5ebe7、SSH及完整hash PASS。開機probe及一次8-0036定點probe均ID000000/ret-5，未綁定；不是過往ID530441狀態。test pattern與取圖NOT_RUN，不能套用固定subdev4（現為CSI接收器）。目前實體是否已換回OS04A10/CAM0待使用者確認；未再改lane/PM/供電/IMU/時間/飛控。證據 artifacts/rk1-os04a10-config/restore-test-pattern-20261204.json。板端保持此OS04A10測試boot；AR0234仍為產品相機選擇，本次僅依授權暫時回測歷史模組。

以下記錄限較早測試時點。

2026-12-03 K230商家參考核讀：快速上手及use-sensor預設GC2093，已讀頁面未提供Frank-S AR0234專用driver/模組電氣規格。diagram §2.11之CSI圖（2024-09-20/V1.0）顯示預設CSI2/FPC7 pin22=3.3V、20=SCL、21=SDA，R48/R49各4.7k上拉3.3V；pin17=MCLK1、18=CAM2_RST、19=GND。CSI0/1採相反的connector pad編號（3.3V=pin1），不可直接按編號套模組端或V0；須依接點/排線方向對應。網頁明載每口2lane、22pin/0.5mm並稱相容Pi Zero/5，但不構成Frank-S可直接V0證據；既有Frank-S圖pin18=MCLK/NC、19=NC與K230預設CSI2控制腳標籤不同，仍需模組實際版本確認。停用相機配置而接著模組的對照僅區分故障是否依賴相機啟用：失敗不需driver參與也能發生；成功只顯示啟用路徑相關，不能單憑此排除負載/供電硬體問題。尚未執行此對照，未改板端。原始網頁/圖片及hash：artifacts/camera-reference-frank-v1/k230-reference/manifest.json。

來源：[快速上手](https://wiki.lckfb.com/zh-hans/lushan-pi-k230/quick-start.html)、[相機接口](https://wiki.lckfb.com/zh-hans/lushan-pi-k230/image-recog/use-sensor.html)、[原理圖 §2.11](https://wiki.lckfb.com/zh-hans/lushan-pi-k230/open-source-hardware/diagram.html#_2-11-csi-interface)。

2026-12-03 10:27 America/New_York：AR0234 CAM0 驅動在 RK3576 原生建置 PASS，2-lane 離線 DT 驗證 PASS；模組 f469a0ed…cd2a6、boot fb9d1a7b…ef970 已安裝／寫入並全分區讀回 PASS，64MiB V0 Wi-Fi 基礎 boot0df83ba8…5395 已另存板端回退。正常重啟後 UART6 登入提示返回，但隨後 ST-Link 從本機 USB 消失、SSH 逾時；新 boot/runtime DT、driver binding、實讀ID與影格尚未驗，H2仍PARTIAL。Wi-Fi mmc2逾時在套用相機配置前已存在，不歸因新候選。未改 IMU／時間鏈／estimator／飛控。建置及部署不代表 sensor/影像資格。證據 `artifacts/camera-reference-frank-v1/ar0234-cam0-build/summary.json`；可重現入口 `deploy/rk3576/carrier_v0/prepare_ar0234.py` 與同目錄 README「AR0234 CAM0 候選建置」。

以下舊敘述限其原測試時點。

最新使用者規格覆寫：AR0234模組HFOV **112°**、DFOV **120°**，優先於Frank-S圖上的92°／100°。這是使用者確認的規格，尚非內參／畸變標定實測。


## 2026-12-03 新相機收件：Frank-S V1／AR0234（America/New_York）

使用者回報已換成附件所示相機。已全文擷取並目視核對單頁圖：AR0234、1920×1080、
22-pin，僅MDN0/MDP0及MDN1/MDP1兩組data pair，MCN/MCP為clock；11～17及19腳NC，
18腳MCLK/NC、20 SCL、21 SDA、22 +3V3。鏡頭EFL3.62、F/2.8、DFOV100°、HFOV92°。
圖列晶片DVDD1.2V／AVDD2.8V／DOVDD1.8V，未提供模組電源電路或I²C電平轉換證據。
不能由22腳3.3V推定外部SCL/SDA耐3.3V；V0的3.3V上拉需匹配模組實際電路。
18腳MCLK/NC不能確定內建晶振或所需外部時鐘；17腳NC不能沿用舊reset接法假設。
圖紙未給I²C地址／初始化表、實際FPS／pixel format或彩色/黑白variant。

這是新的相機身份與H2接入前置資料，不是OS04A10取像失敗的修復證據；舊四線配置及
寄存器表不適用。已完成的獨立ICM-45686採集證據保留。下一步先核實際CAM口、可信SSH、
AR0234 driver與chip ID，再準備匹配兩線模式，取得單幀後才有界錄製。新安裝方向未知，
舊鏡頭的180°設定不自動套用。未修改DT/boot、驅動或取圖，亦未操作飛控。
本次嚴格`ssh -B wlp5s0 rk1`8秒逾時exit255，未登入；driver/ID/影像皆NOT_RUN。
附件原檔 `/home/shiuhou/.codex/attachments/27258528-e916-4aa8-8b76-2f7ed1b932ca/Frank-S..V1.pdf`，
153981bytes，SHA256 `9a0fd7b5683b02add22b0a7c4fcb7f6f38c3a5a29226c13b3cc1a638be488615`。
擷取／渲染與收件證據 `artifacts/camera-reference-frank-v1/`；檔名V1與圖框2018-5-24/A
是來源標示，未驗證實裝模組revision。


查閱日期：2026-11-24，America/New_York。這是依官方感測器／模組文件與本機
固定版本原碼整理的選型建議，不是採購決定、硬體相容性或實測驗收。

**目前方向（2026-11-25）：先備妥現有 OS04A10 的 OpenVINS 地面試驗。**
使用者明確澄清「先做好準備」，本輪只整理流程／資料要求，不連硬體、不採集或回放。
OV9281 黑白全域快門保留為替代選型建議，未要求換相機。USB UVC 模組可作 PC
資料鏈候選；最終機載模組仍須依 RK3576 BSP、同步／時間證據、重量與供電選定。
[現行 Tracking 紀錄](../../components/rm27_tracking_rk3576/README.md#rk3576-camera-evidence-and-first-boot)
已記載使用者選定前視 OS04A10、下視未定；這不證明實際安裝或 VIO 相容性。
本筆記不變更該選擇，也不自動要求增加第二台相機。

## Rolling shutter 對目前 OpenVINS 的影響

OS04A10 是 rolling-shutter 感測器：各列在不同時刻曝光。運動時，影像內部可能
出現傾斜、彎曲或局部幾何不一致；單一相機姿態難以同時解釋所有特徵。
可能影響特徵追蹤、幾何篩選及狀態估計，但影響大小取決於實際讀出時間、
運動、場景深度與鏡頭，不能由感測器名稱推算本專案誤差。

例：**假設**全幅逐列讀出時間為 10 ms、相機角速度為 100°/s，首末列之間的
旋轉約為 `100°/s × 0.010 s = 1°`。這是說明機制的工程算例，
不是 OS04A10 的已知讀出時間、RM27 量測或定位誤差。

目前固定 OpenVINS `69488123ed9362dd44b6f28e7f4680abbff1442b` 的
[特徵投影](https://github.com/rpng/open_vins/blob/69488123ed9362dd44b6f28e7f4680abbff1442b/ov_msckf/src/update/UpdaterHelper.cpp#L323)
按影格時間取同一 IMU 姿態 clone，再投影各特徵；沒有依影像列位置調整觀測時刻。
[時間校準選項](https://github.com/rpng/open_vins/blob/69488123ed9362dd44b6f28e7f4680abbff1442b/ov_msckf/src/state/StateOptions.h#L52)
是 camera–IMU 的共同時間偏移，不能代替逐列讀出模型。已核對本機固定安裝的
`UpdaterHelper.cpp`、`StateOptions.h` 與其 manifest hash，兩檔與原始來源一致；
在 `ov_core`、`ov_msckf`、`ov_init`、`config` 中未找到 rolling-shutter/readout
觀測模型或配置，僅找到 spline 論文引用。因此不能宣稱這個 pin 已補償 OS04A10
的 rolling shutter，也不應將單純幾何內參校準當成讀出補償。

縮短曝光可減少運動模糊，未必縮短首末列的讀出時間。Global shutter 同時曝光，
可避免上述逐列幾何差異，**仍會有曝光期間的運動模糊**；它也不自動解決
Camera–IMU 時鐘偏移／漂移、曝光時間戳、傳輸延遲或掉幀。

## 候選與實際模組

| 候選 | 官方文件可確認的內容 | 本專案選用考量 |
| --- | --- | --- |
| **OV9281／OV9282** | 黑白 global shutter、1280×800、3 µm、感測器全幅最高 120 fps、2-lane MIPI／DVP、支援 frame synchronization | 優先評估 OV9281 的完整模組與鏡頭。感測器最高速率、同步功能不保證模組的輸出速率或引出同步接腳；兩型號也不能僅憑相似規格互換模組。 |
| **Arducam B0332：OV9281 USB UVC** | 製造商連結的產品頁目前列 MJPG 1280×800 最高 **100 fps**、全幅 YUY2 **10 fps**、70° 水平視野 M12 鏡頭、38×38 mm、USB 5 V／最大 200 mA；有外部觸發接腳 | 可作 PC bring-up 候選。網址／舊標題仍含「120fps」，以當前格式表與實際協商模式核對。鏡頭頁面註明不可直接互換，對焦範圍列 1 m 至無限遠；不要當成最終機載鏡頭組合。USB／MJPG 的時間與影像品質仍待實測。 |
| **Sony IMX296；Raspberry Pi GS 模組為一例** | 該模組 1456×1088／60 fps、3.45 µm、global shutter、C/CS mount；模組約 38×38×19.8 mm、34 g，另選鏡頭；有官方外部觸發說明 | 可作替代評估，尤其有供應商能提供匹配 RK3576 的模組／BSP 時。Pi 模組是彩色相機，不能當成 OV9281 黑白模組；尺寸、重量、接線與鏡頭須計入設計。 |
| **onsemi AR0144CS** | 1280×800、3 µm、global shutter、官方參數表列 60 fps，存在彩色／黑白料號 | 不列為新設計首選：此次查閱產品頁標示 Last Shipments，個別料號狀態包含 Lifetime、Obsolete、Last Shipments。若已有成熟模組與支援，先確認確切料號、供貨與生命週期；不能一概說所有 AR0144 都已停產。 |

B0332 的官方觸發文件列出 F／G 接腳、0–3.3 V 上升緣、至少 2 µs 高電位，
並描述 Linux V4L2 控制方式。文件標題／網址含 OV9282，但支援表將 **B0332**
列為 **OV9281**，應按 SKU、板版與韌體核對。此處只引用能力，沒有進行接線或設定。

Pi IMX296 模組的 XTR 是 **1.8 V**；部分裝有 Q2 的板版還需要移除 R11。
這說明其觸發路徑有官方文件，並不代表可直接接 RK3576 GPIO。兩種模組的
觸發能力也都**不是已量測的曝光時間戳**：仍需保留觸發事件／相機／IMU 的
時間來源、延遲與對應不確定度。

MIPI 模組的 Raspberry Pi／Jetson 支援不能移作 RK3576 支援證據。RK3576 仍需
匹配 carrier 接腳、供電、時鐘、CSI lanes、sensor driver、device tree、BSP、
輸出格式與必要 ISP 設定；UVC 也仍需實測實際模式、時間語義與吞吐。
依[硬體文件](../REAL_HARDWARE.md#rk3576-vendor-references-ddr5-only)，只採用
LPDDR5 CV00／MV12 參考，不由此推定已安裝板版。

## 鏡頭怎麼選

感測器決定快門、像素及介面；鏡頭決定視野、進光、焦距與可對焦範圍。
不能只選感測器而忽略鏡頭，也不能由相同焦距推定不同感測器的視野相同。

- **水平視野約 80–100°** 可作首輪 VIO 設計估計，兼顧可追蹤場景範圍與像素分布；
  這不是需求或驗收門檻。需用實際解析度／裁切、場景與相機朝向比較；廣角並非
  自動不適用，但要有匹配的投影／畸變模型與校準。不要混用水平與對角視野。
- 優先固定焦距、可手動對焦並鎖定的鏡頭；影像圈覆蓋感測器，機械固定能抗振。
  M12 或 C/CS 是機械介面，不是光學品質保證。固定 focus、裁切及解析度後再校準；
  自動對焦、變焦或電子防抖造成幾何變動時，需要重新確認校準有效性。
- 約 F2 可作光線與景深評估起點，並非指定光圈。以實際照明、曝光／增益、
  運動模糊及最近／最遠工作距離決定；不能保證大光圈同時有足夠景深。
- 完整模組的視野比單獨焦距數字更值得先核對。例如 Waveshare OV9281-110
  文件列 2.1 mm／F2.2、**93° 水平、110° 對角**、手動對焦；其 Raspberry Pi
  CSI 支援不等於 RK3576 相容，也尚未確認模組引出同步腳。
- Pi GS 官方 6 mm 鏡頭在 IMX296 上只有 **45° 水平**，16 mm 只有 **17.8°**；
  名稱含「wide-angle」不代表適合本案初始 VIO 視野。更廣鏡頭需另核對影像圈、
  畸變、最近對焦、體積與實際視野，不能直接套用別的感測器鏡頭表。

目前先準備讓現有 OS04A10 試 VIO，實際模組與安裝仍待核對；若另評估 global shutter，
先要求供應商給出**完整模組＋鏡頭＋目標系統支援＋同步／時間資料**，而非只給
感測器名稱。原始同步／標定證據尚未齊備前，不能升格為真實 VIO 或飛行能力。

## OS04A10 地面試驗準備

更新日期：2026-11-25，America/New_York。這是待硬體與資料就緒後使用的流程；
文件準備完成不代表實際採集器、同步、標定或 OS04A10 VIO 已通過。
沿用[既有離線入口](../../components/rm27_vio/tools/openvins/README.md#sealed-camera--imu-recording--offline-diagnostics)，
不修改 OpenVINS 算法或新增 rolling-shutter 補償。

### 錄製前需要定案的資料

| 項目 | 未來採集時要保存的內容 | 現況 |
| --- | --- | --- |
| 相機與安裝 | 實際 OS04A10 模組／鏡頭、焦點、模式／裁切、原始尺寸、固定安裝及設定版本 | 實際硬體／模式未確認；不用舊 M3C 校準代填 |
| 相機資料 | 逐幀影像、原始序號、曝光／採樣時間及語義、clock、曝光／增益；讀出時間未知就保留未知 | 不能從 MP4 標稱 FPS 反推實際曝光時間 |
| IMU 資料 | 實際型號／驅動／軸向、raw gyro rad/s、raw specific force m/s²、逐樣本採樣時間／clock／序號／飽和 | 獨立 IMU 及採集方式未定；不用飛控姿態代替 |
| 時間關係 | 相機與 IMU clock 身份；若不同，保存來源時間及有證據的 mapping、offset／drift 與不確定度 | 到達時間與採樣時間分開，不能只把兩個檔案開頭對齊 |
| 校準與參數 | 同鏡頭／模式內參、camera→IMU 外參、時偏、IMU 噪聲／內部校準及其來源 hash | 完成實際標定後才能作 VIO 輸入；初始化靜止段不等於正式噪聲校準 |
| 採集到封存 | 相機／IMU原始來源→既有 sealed recording，保留來源／frame／epoch／序號與全部樣本 | 待最終 sensor／BSP 實作或核對 recorder／bridge；離線 runner 已完成 |

現有共用四片 MP4 的感測器／平台／鏡頭未確認，也沒有配對 IMU 或匹配校準；
既有 RK3576 USB 開發相機錄製及 EuRoC 公共資料各自保留原身份。
本次有限範圍的文件核對沒有找到可直接執行本試驗的已確認 OS04A10＋IMU 實拍資料。
來源見[共用影片清單](../../data/vision/real_camera_exposure/manifest.json)及
[Onboard里程碑](../../onboard/.agents/docs/ROADMAP.md)；沒有重新解碼或重跑它們。

### 待執行的地面錄製順序

相機與 IMU 應裝在同一剛性組件；未來以手持方式運動，無需先飛行。
選固定照明、有遠近紋理的場景，固定鏡頭焦點、解析度／裁切及曝光／增益策略，
將實際設定保存。每次換鏡頭、焦點、模式或安裝，都重新核對標定的適用性。

| 錄製 | 建議安排 | 目的 |
| --- | --- | --- |
| A：慢速 | 起始靜止約10秒→平滑平移＋多軸轉動約20–30秒→停止約10秒 | 先確認資料可用、初始化和持續視覺更新；不只原地旋轉，以保留平移視差 |
| B：較快 | 使用同一場景／設定／安裝，保留相同起止靜止段，較快重複相近路線 | 觀察快速運動時的扭曲、模糊、更新中斷與停止後狀態；由實際 gyro 描述角速度 |

以上時間只是首輪錄製建議，不是驗收門檻、IMU噪聲標定長度或已量測的動作速度。
A／B 各自保存完整原始資料、一次連續 clock／epoch 與完整分母，不把成功短片段
挑出來代表整段。校準資料與用來評估的 A／B 資料分開保存；不以評估結果反填假標定。

### 錄完以後的入口與觀察項目

先核對 raw payload、序號／時間順序、實際取樣間隔／掉樣、曝光時間語義及 IMU
覆蓋範圍；unknown資料可以稽核，但不能自動升為有資格的 VIO 輸入。
實際 recorder／bridge 產生既有 sealed recording 並補齊證據後，先作不執行的預檢：

```bash
# 從 components/rm27_vio 執行；以下絕對路徑由實際資料決定。
python -m tools.openvins.recording_replay --prepare-only \
  --recording /absolute/sealed-recording \
  --parameters /absolute/measured-imu-gravity-parameters.json \
  --estimator-config /absolute/reviewed-estimator-tuning.yaml \
  --output /absolute/new-ground-precheck
```

預檢通過後才按既有工具說明另開新 output 做離線回放；這輪未執行上述命令。
比較 A／B 的初始化前綴、pose 缺口、accepted visual-update frames、完整覆蓋、
有限狀態及處理耗時；觀察停止段是否仍明顯漂移或跳動。位移／姿態輸出沿用原生
OpenVINS frame，不當作已驗證的機身／PX4 frame。

目前報告可提供上述離線連續性與耗時；動作速度需由同趟 raw gyro 分析，畫面扭曲／
模糊需配合原圖檢視。沒有獨立參考時不報定位精度。若 B 比 A 差，仍須區分
模糊、時鐘／時偏、掉樣、紋理與逐行讀出，不能僅憑快慢差異認定 rolling shutter
就是唯一原因。不新增任意 PASS 數值，也不降低原有契約／標定要求。

## 官方來源

以下網頁於上述日期直接查閱；Pi 網站回傳 403，改讀其官方 documentation GitHub 原稿。
模組頁速率與生命週期是查閱當時的廠商聲明，未由本專案硬體重現。

- [OMNIVISION OV9281](https://www.ovt.com/products/ov9281/)、[OV9282](https://www.ovt.com/products/ov9282/)。
- [Arducam 官方 USB 外部觸發說明](https://docs.arducam.com/UVC-Camera/Appilcation-Note/External-Trigger-Mode/OV2311-Global-Shutter/)。
- [官方說明所連結的 B0332 產品頁](https://www.uctronics.com/arducam-120fps-global-shutter-usb-camera-board-1mp-720p-ov9281-uvc-webcam-module-with-low-distortion-m12-lens.html)。
- [Arducam UVC Linux 操作說明](https://docs.arducam.com/UVC-Camera/USB2-UVC-Camera-Kit/Quick-Start-Guide/Linux/)。
- [Waveshare OV9281-110 模組／鏡頭規格](https://www.waveshare.com/ov9281-110-camera.htm)。
- [Pi 官方 GS、外部觸發與鏡頭原稿](https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/accessories/camera/global-shutter-camera.adoc)。
- [Pi 官方相機硬體規格原稿](https://github.com/raspberrypi/documentation/blob/master/documentation/asciidoc/accessories/camera/hardware-specification.adoc)。
- [onsemi AR0144CS 產品與料號生命週期](https://www.onsemi.com/products/sensors/image-sensors/ar0144cs)。

本次只做來源與原碼核對；沒有採購、硬體連線、採集、驅動／韌體修改或新增實驗。

## 2026-12-02 參考包取用

使用者提供 `RK3576_OS04A10_RM27_reference_20261202.zip`（81,574 bytes，
SHA256 `d6d69d0b527468fc4baa1aa733b6fb484556e86ad9dff3e321533736049cfac2`）。
[原包目錄與 manifest](../../data/hardware/os04a10_reference/README.md) 保存未修改副本，
原附件也保留。24 個檔案中，內部 manifest 自列以外的 23 筆大小及 SHA256 全部一致。
這是內容完整性核對，不是包內歷史實驗的重新驗證。

| 內容 | 本次取用與邊界 |
|---|---|
| 模式、裁切與 binning 研究 | 取用「sensor 實際窗口／lane／HTS／VTS 與 ISP 輸出尺寸分開讀回」的方法。歷史 1344×760@180、640×360@360 與 buffer 結果屬 MaixCAM2／Axera；不搬寄存器表或宣稱 RK3576 支援。 |
| 灰度準備及 KLT | prepare_gray.py、frontend_bench.cpp 及其 Python 測試與 `components/rm27_slam/` 現有檔逐 byte 相同，沿用 owning component，不新增副本或依賴。離線灰度沒有曝光時間，KLT 不產生 VIO 位姿。 |
| 歷史幾何標定 | 包內 calibration_result.json 與現有範例逐 byte 相同。27 fit／7 同會話 validation、RMS 約 0.150498 px 只是原光學／模式的繼承記錄；不得套到本次模組／focus 或當 Camera–IMU 外參。 |
| VIO 資料語義 | 保留採樣、發布、接收時間分離；FIFO／積分 delta／HIGHRES_IMU 不自動等同瞬時 raw IMU。沿現行 VIO sealed-recording 入口，不匯入另一套契約或套用歷史 >=200 Hz／1 cm 數值。 |
| 舊 PX4 接線與 adapter | 舊 ttyS2、115200、M3C 埠及 ODOMETRY Stage A/B 只供歷史；不套到 rk1 的 UART6，不授權注入。OpenVINS adapter 文件與本機僅換行差異；資料契約本機另有舊 SchurVINS 優先段，與最新使用者方向不符，不據此改回 estimator 選擇。 |
| 模組接腳／RK3576 BSP | 包中沒有模組 pinout、RK3576 DTS、driver binary 或 IQ；不能補足硬體相容性驗證。22-pin 是接點數，不證明模組端與載板腳序相同。 |

### 當前 CAM1 配置分析

V0 原理圖第 1／3 頁加 YR7635 核心 pin table 對應：CAM1 SCL/SDA 為
J2-5/6＝GPIO1_B5/B4＝I2C9_M1；RESET_N 為 J2-47＝GPIO3_A4；
MCLK 為 J2-53＝GPIO4_A1＝CAM_CLK2_OUT_M0。來源圖與擷取資料留在
`artifacts/rk1-h2-connector-check/`。PCB 截圖缺可讀 J321 文字，先前下方座對應
CAM1 的結論依走線判讀，仍不是實板導通量測。

原廠 I2C9 OS04A10 節點 reset=GPIO2_B1、PWDN=GPIO2_B2，會占用載板
SDMMC1_M1 的 Wi-Fi 接腳；不能只啟用原節點。原廠 MCLK pinctrl 已是 GPIO4_A1。
Rockchip develop-6.1 的 os04a10.c 參考快照含 2/4-lane 模式、24 MHz XCLK、
chip ID 0x530441；上游 snapshot URL/hash 已保存，但未證明等於實裝 BSP 原碼。

已在 ignored `artifacts/rk1-os04a10-config/` 做出四-lane 診斷候選，
由已驗證 boot hash 0df83ba8…5395 產生。使用原 I2C9 四-lane 節點的固定空間，
改為 os04a10@36、修正 reset、移除未接出的 power/PWDN、配對接收端 endpoint，
停用無關 I2C6 IMX415，避免動到 Wi-Fi。模組／鏡頭名稱標為診斷／未知。
四-lane 是待測候選，不由接點數推定已驗證 lanes。

離線核對通過：所有 node offsets 保留（sensor 在等長空間內改名）、kernel/resource
逐 byte 不變、三項 FIT payload hashes、其他 DT 屬性不變、endpoint 雙向及 lane 配對。
dtc 解碼 exit 0；58 項 warning 類別及數量與原成功 DT 相同，沒有宣稱 warning-free。
候選 boot SHA256 `099baa94a79795e85d8d8cb05bb6efce57a512835fa8052d75df2588826a5af4`。
原 Wi-Fi builder／reference.json 完全保留，不把候選替換成已驗證基線。

本輪曾實讀板端 boot hash 仍為成功 0df83ba8…5395，之後 SSH 查 GPIO／恢復通路
的查詢逾時，尚未取得當前 GPIO 占用與可用恢復通路。因此候選未寫入、未重啟，
相機 probe／取像／模式／曝光／色彩／時序仍 NOT_RUN；下一步恢復 SSH 並核對
模組接腳相容性、GPIO 占用及備份／恢復，才啟用診斷候選並讀 chip ID。

### 上電後實讀：reset 與乙太網路時鐘衝突

2026-12-02 下電再上電後，本輪多次 SSH 登入成功（嚴格 host key、綁 wlp5s0），boot ID f76e1f8b-8e50-4d4e-90aa-4af184fdabe3，kernel 6.1.141。boot 分區與板端成功備份 SHA256 同為 0df83ba8…5395，原始備份 f4b93d7c…338 亦符合；UART6 getty inactive。OS04A10 仍 disabled／未綁定。新發現：CAM1 RESET_N 對應 GPIO3_A4（pin100）實際被 2a220000.ethernet 的 ethm0-clk0-25m-out 占用；I2C9_M1 已配置，GPIO4_A1 未占用、camera clocks enable=0。原候選的離線格式 PASS 不涵蓋此占用，現標記不可部署；沒有改 DT、GPIO、網路服務、boot 或飛控。H1 接入恢復，H2 因 reset pinmux 衝突及模組腳序／恢復通路未確認仍 BLOCKED。下一小步核對 V0 Ethernet 用途，制定只解除衝突腳位的配置後重驗候選，確認模組 pinout／恢復能力再啟用；不以 end0 DOWN 推定硬體未使用。證據 artifacts/rk1-os04a10-config/post-power-cycle-check.json（工具輸出轉錄）。

### GMAC0 修正及相機 boot 啟用結果

2026-12-02 相機 boot 啟用後：已在本次開機暫時 unbind GMAC0，實讀 GPIO3_A4 釋放且 SSH 保持；修正候選永久停用 GMAC0，GMAC1／Wi-Fi 未改。候選 SHA256 17932a13ecbefdb4023b8691afe33c7d08298e6c937f8644bae30fbd1a636a43，固定所有 node offsets、kernel/resource、FIT hashes、CSI 雙向 endpoint、dtc 解碼與 58 warning 類別數量檢查 PASS。使用者先說無恢復通路，後更正原開發板可用；依持續的相機配置授權，板端寫 boot 並完整 64 MiB 逐 byte 讀回 PASS，已送正常重啟。重啟後多次 SSH exit255／8秒逾時，尚無新 boot ID，不能斷言 boot crash／相機故障；probe／取像 NOT_RUN。H2 BLOCKED，當前 boot 已是相機候選，不能再說未部署。原始 boot、成功 Wi-Fi boot 與匹配 RAM loader 的 SHA256 均重新核對，rockusb 目前無裝置。使用者要求準備好再接板；已準備，下一步斷電換原開發板 USB 接工作站，先查開機／ADB，再按需要恢復原始或成功 Wi-Fi boot，禁止盲刷 rootfs／U-Boot。證據 artifacts/rk1-os04a10-config/{activation-result.json,post-activation-probes.json,activate_camera.py,candidate-validation.json,checks.json}。未操作 UART6 飛控、IMU／時間／estimator，沒有 commit／push。

本機 dtc 不在 PATH，首次直接呼叫 exit127；改用既有 dt-tools/root/usr/bin/dtc 後解碼成功。GMAC0 runtime unbind 是可撤回的局部診斷；本輪已重啟，不能據前次占用回讀聲稱新 boot 的 GPIO 狀態。V0 圖紙將 J2-47 配給 CAM1_RESET_N、未見 GMAC0 接口，且 SSH route 實讀走 wlan0，據此限制變更只停用 GMAC0，沒有因 end0 DOWN 而推定用途。

### 原開發板恢復驗證

2026-12-02 使用者將核心板接回原開發板後：USB 實見 2207:350e Maskrom，匹配 RAM loader hash 441e825b…dd25 核對後載入，GPT 確認 boot LBA32768..163839／64MiB；僅 write-partition boot 恢復原始備份並 reset，兩命令 exit0。Linux ADB 恢復，uid0／kernel6.1.141，boot ID 09e2893b-9d21-47d8-bd52-b91f4f2bb12c；Linux 內完整 boot 分區 SHA256=f4b93d7ca46566ba7fbc8541f1d080ade025616da52c39919130706373cd9338，與原始備份一致，恢復 PASS。UART6 getty inactive，doctor PASS，camera／tracking／MAVLink NOT_CONFIGURED。未寫 U-Boot／GPT／rootfs，未動飛控。這是原開發板恢復，不是 V0 載板資格；目前原始 boot 生效，成功載板 Wi-Fi boot 0df83ba8…5395 仍保留但未啟用。相機候選 17932a13…6a43 的載板重啟後 SSH 失聯仍未定位，禁止原樣重試；boot-stage console／模組 pinout 與 lanes 尚未取得，相機 probe／取像 NOT_RUN。證據 artifacts/rk1-os04a10-config/recovery-result.json、restore-original-boot.log。下一步先取得早期啟動日誌並復審候選最小差異；再次寫 boot 前需確保可同時觀察／恢復，不把離線 dtc PASS 當可啟動證明。

Maskrom 是本輪接入時實際模式，不證明相機候選必然在 BootROM 失敗；沒有該候選的 UART0 早期日誌，不能宣稱已知 boot failure 根因。

### 符號引用修正與原開發板兩次啟動

2026-12-02 已準備換回 V0 載板測相機：修正版 boot SHA256 30f3f2c76e2a7fbdf29e10861868b11277003e347c2277d5cd7363c0e3d652ae，原開發板連續兩次正常重啟 PASS（boot IDs cad5b0e1-00bb-44ab-98cb-50d3dce4382e、5a88b8b1-6b78-4a3c-adaa-d5aa21ba89dc），每次 Linux 完整 boot hash 一致，USB ADB 恢復，UART6 getty inactive。新發現及修正：改名 sensor 的 __symbols__ 有兩處舊路徑，已修正並查所有符號可解析；與上一失敗候選 DT 僅差兩處符號值。不能據不同載板上的結果認定舊失聯根因已完全定位。固定 node offsets、kernel/resource、FIT hashes、CSI endpoint、dtc 58 warning 類別數量均 PASS；7組關鍵 Wi-Fi/SDIO/USB-PHY/PCIe節點與成功載板 boot 相同。實裝 OS04A10 driver 00.01.05 已在 I2C9/0x36 執行四-lane probe，未接相機條件回報 ID000000/ret-5，尚非有效晶片身份。原開發板用載板 Wi-Fi pinmux 時沒有 WLAN，不當作載板失敗；當前接入為 USB ADB，不能宣稱 ssh rk1 可用。使用者表示可接 DEBUG UART0，但目前尚未實見串口，沒有 UART0 日誌。候選仍診斷配置；模組腳序、lanes、曝光／取像與載板重啟資格未驗。下一步正常關機後使用者斷電換核心回自製載板，相機接既有下方22pin口，先不接飛控，恢復 Wi-Fi後確認 IP／既有主機金鑰，再唯讀 probe；成功後單幀及約10秒有界採集。證據 artifacts/rk1-os04a10-config/{symbol-fix-validation.json,devboard-symbol-fix-boot.json,devboard-second-boot.json,checks.json}。

相機實測前不採用舊內參或高fps聲明。driver 的缺 PWDN 與 dummy dovdd/dvdd 訊息不能單獨認定硬體供電正確；V0 模組3V3直供的圖紙與實際模組穩壓／腳序仍分別核對。

### DEBUG UART0 完整啟動記錄

2026-12-02 DEBUG UART0 實測：ST-Link /dev/serial/by-id/usb-STMicroelectronics_STM32_STLink_004000664A00000156313848-if02 出現。先開 UART0 1500000/8N1 唯讀記錄，再透過 USB ADB 正常 reboot；45.543秒擷取98,840bytes（上限2MiB，未截斷），raw SHA256 3456cddd5083d9aa8ef9eaa926e3e47127bf1cd6ff11ab7015e42d3b52ef8da0。完整見 LPDDR5 DDR／SPL／U-Boot／Starting kernel／Linux6.1.141／Debian12／root shell，USB ADB恢復；新boot ID66615fdd-7da6-48d3-befc-682cd09af9c5，完整boot hash仍30f3f2c7…52ae。採集窗未見Synchronous Abort或Kernel panic，但有dp/ufs等周邊fallback/錯誤及未接相機的ID000000/ret-5，非warning-free；這些訊息未阻止本輪Linux啟動，未逐項定位原因。UART6 getty仍inactive，未向UART0/UART6傳送命令（正常reboot走ADB）。當前修正版原開發板啟動含早期日誌PASS，可進斷電換V0載板測試；V0啟動／Wi-Fi／相機ID／取像仍NOT_RUN，不把新日誌當前一失聯候選根因。證據 artifacts/rk1-os04a10-config/{uart0-symbol-fix-boot.bin,uart0-symbol-fix-boot.txt,uart0-boot-summary.json}。

### V0 載板回接：啟動通過，相機身份尚未取得

2026-12-02 換回V0載板實測：最初兩個IP皆逾時，使用者隨後確認忘上電，不能記成板端故障。上電後以既有host key嚴格驗證SSH成功，rk1=10.4.178.206，boot ID7668dc1d-c679-47b4-89d3-d6b0de2c4085；完整boot分區hash=30f3f2c76e2a7fbdf29e10861868b11277003e347c2277d5cd7363c0e3d652ae。只更新工作站rk1 HostName回該IP。載板啟動／Wi-Fi／SSH PASS，本輪未改boot／重啟／飛控。OS04A10 driver00.01.05在I2C9/0x36四lane探測ID000000、ret-5；10個media graphs均無OS04A10 sensor，身份FAIL／取像NOT_RUN。一次明確sysfs bind請求返回ENODEV19，期間核心出現兩輪probe日誌；有界觀察見GPIO4_A1切cam_clk2m0-clk2、24MHz enable=1，GPIO3_A4 reset實讀低→高並在probe失敗後釋放。這是軟體狀態，不是時鐘／供電／排線的電氣量測；default pinstate警告不代表時鐘pinmux沒有執行。UART6 getty仍inactive。尚不能判模組壞／腳序相容／實際lanes或下方座身份。已向使用者詢問完整模組型號/購買來源與實際CAM0/CAM1或J301/J321標示，等輸入；下一步核對pinout/排線方向/插座，依需要量測3V3、MCLK/reset/I2C，不盲改DT、不直接錄影。證據 artifacts/rk1-os04a10-config/{carrier-return-ssh-probes.json,carrier-reprobe-observation.json,carrier-return-topology.json,carrier-return-result.json}。ST-Link被動12秒收到1481bytes關機文字，但實體端點未確認，不當載板本次boot證據。

### 舊板作模組診斷對照：接腳與電壓

2026-12-02 使用者詢問能否以M3C接同一相機作反查；只作模組診斷對照，不恢復歷史平台開發。已讀shared_m3c_board README/manifest，核對原始M3C378C PDF hash9403bdbd7130fa28ca8b39ff6e14844465d029b625710b9c9231ac91fd79f33d及MaixCam2 379C PDF hashb1a04ea929e1880eec5ecb6ee35064ca4b6cd53cb9785f046efcfbef4961a625。MaixCam2 379C第5頁已渲染目視確認FPC5：17RESET_N、18MCLK、19GND（R318接地/R319 DVP選項）、20SCL、21SDA、22 3V3，控制腳編號與V0圖紙一致。重要電氣差異：該379C圖相機側CAM_SCL/SDA為1V8上拉、經MOS轉SoC側3V3；V0相機I2C圖紙為直接3V3上拉。不能因此認定實際模組一定只容許1V8或已受損；但22pin腳數／控制腳相同不足以證明電氣相容。手上舊板實際378C/379C/3.0版本未確認，不能把379C圖紙自動當使用者M3C實測。下一步可由使用者斷電後將同一模組／同一排線接已知可用舊板，利用原有取像功能確認ID及一張影像；若成功，僅縮小相機/線材故障範圍，仍須核對V0實際接口與電壓。尚未接入或操作M3C，也未改rk1。來源及衍生檔 artifacts/rk1-os04a10-config/{m3c-reference-schematic.txt,maixcam2-reference-schematic.txt,maixcam2-camera-reference.png}。

### 兩模組接入後：CAM1 晶片身份首次通過

2026-12-02 使用者回報兩個MIPI口均接OS04A10、懷疑先前未插緊，要求讀另一口。SSH首次成功，新boot ID b88dab97-24c0-4faf-ab9e-6eb11c2eef2c；本次CAM1/I2C9 9-0036已實讀Detected OV530441 sensor、driver00.01.05綁定，csi2-dphy3匹配sensor，身份PASS。這更新先前無回應狀態，但未隔離是否接觸、模組更換或重啟造成；不能單憑此認定唯一根因，也不能把同型號兩個模組混成同一身份。日誌有多次could not set init registers，出圖仍NOT_RUN。另一CAM0圖紙I2C8_M1（J2-8/12=GPIO1_C6/C7）、reset J2-48=GPIO3_B7、MCLK J2-57=GPIO3_D7/CAM_CLK0_OUT_M0；目前I2C8控制器DT disabled、無adapter，不能把原廠I2C6上的OS04A10節點當另一口已測。後續兩次及一次重試SSH逾時，無法取得kernel headers/clock/pinctrl當前資訊；已詢問使用者是否正在插拔/重啟並請保持供電排線。另一口ID NOT_RUN／接入BLOCKED，尚未寫boot、重啟、建立臨時driver或操作飛控。已盤點另一口接口而未做盲目全bus掃描。新證據 artifacts/rk1-os04a10-config/two-camera-first-check.json（當輪工具輸出轉錄）。下一步恢復SSH，核對GPIO54/55/111/127與I2C8所有權，優先評估可撤除的短時ID探測；若需boot配置仍必須保留成功CAM1與網路／恢復能力，不能只翻原廠status。

### CAM0 控制通道晶片身份通過：不改 boot 的暫時探測

2026-12-02 使用者更正「CAM0才對」後完成CAM0身份實測PASS：當前boot ID d9653e48-1010-40fb-b105-948f2236f03d，boot映像仍30f3f2c7…52ae。原生I2C8控制器disabled且沒有adapter，為避免重寫boot，以已驗V0接腳GPIO1_C6=54/SCL、GPIO1_C7=55/SDA建立暫時GPIO open-drain I2C adapter88（不是原生I2C8），GPIO3_B7=111 reset、GPIO3_D7=127 CAM_CLK0_OUT_M0／24MHz。載入前四腳全unclaimed、模組匹配kernel6.1.141；只對0x36/0x300a做一次兩訊息transfer，ret=2，讀得0x530441，CAM0 OS04A10晶片身份PASS。工具立即rmmod成功，adapter88消失、四腳回unclaimed、SSH與相同boot ID保持、UART6 getty inactive；未寫boot、重啟或操作飛控。模組原碼/二進位及結果保存在artifacts/rk1-os04a10-config/{rm27_cam0_probe.c,rm27_cam0_probe.ko,Makefile.cam0-probe,cam0-temporary-probe-result.json}，板端編譯在/var/tmp/rm27-cam0-probe。native GCC12與kernelGCC10有compiler warning，但本輪模組載入/讀取/卸載均通過，非正式runtime。這是控制通道身份，不是native I2C8／CSI四lane／driver綁定／出圖資格；原生I2C8仍未啟用。CAM1在前一boot b88dab97…ef2c曾成功讀0x530441並綁driver；使用者重接後這個boot CAM1又回ID000000/ret-5，不能宣稱本次兩路同時成功，也未證明接觸為唯一原因。下一步沿H2準備CAM0原生I2C8_M1與CSI0取像配置，保留現有boot/網路恢復與固定offset約束；先單路有界取像，不混入IMU/時間/estimator。

臨時模組用pinctrl選CAM_CLK0_OUT_M0，clk framework設定/開啟24MHz，GPIO低電位輸出／高電位改input釋放，形成open-drain傳輸；SCL/SDA線高時不主動推高。只操作圖紙明確的四腳，請求前逐一確認未占用，沒有全bus掃描，沒有寫sensor配置表。載入成功仍屬out-of-tree診斷，卸載不清除kernel taint歷史；不把此記錄當正式部署。

## H2-CAM0 原生接入與首幀診斷

### 供電與PM診斷的目前結論

2026-12-02，本次接續僅修PM。前三次SSH逾時，使用者回報done後嚴格host key登入恢復；boot `0f11a90d-e250-45d9-bc13-63f2afc20644`，原生os04a10綁定8-0036，boot完整SHA256仍`339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd`。同一開機、四線/2688×1520/BG10/non-HDR，以實際video0取圖做PM前後比較：

| 實際取圖（每次上限6秒） | 初始化假錯 | PM引用前→後 | 影格/bytes | 2秒ECC2快照 |
|---|---:|---:|---:|---:|
| 原生未修正 | 2 | 7→9 | 0 / 0 | 59727 |
| 修正後第一次 | 0 | 9→9 | 0 / 0 | 60598 |
| 修正後第二次 | 0 | 9→9 | 0 / 0 | 59237 |

三次皆timeout124，DMA end全0。ECC2為各次串流快照，不據此比較速率或宣稱改善。修正版自然採集確實遇到PM成功回傳1，s_power最終回0；graph在整組測試前後逐字一致。**PM整合PASS，影像FAIL**；PM缺陷不是零幀的唯一原因。來源/結果/環境/各檔hash在ignored `artifacts/rk1-os04a10-config/driver-diagnostic/{pm-native-pipeline,pm-runtime-final-state,pm-fix-manifest}.json`。

根因與持久修正：`pm_runtime_get_sync()`的正值表示已啟用成功，原碼將它OR進register-write結果，導致假錯、不設定power_on並多留PM引用。[三行補丁](../../deploy/rk3576/carrier_v0/os04a10-pm-return.patch)在負回傳處理後`ret=0`，保留原註冊/模式/寄存器表。補丁針對upstream develop-6.1 source snapshot SHA256`f6ea165e0cf2b28e99c6ab207f396dccc4bd30a1a04bc202f763477a137f7bf4`；相同版本號不證明完整BSP來源相同。

本輪整合方法：不再熱重綁或晚載入sensor，保留內建driver與完整media graph。利用核心已有ftrace能力，暫時替換該CAM0的s_power為帶相同修正的source函式，仍用原生cur_mode/global_reg_list。載入前核對原生函式+8至+380的372bytes與所用struct欄位offset；不手寫kernel指令、不修改boot/DT/供電/lanes。`rm27_os04a10_pm_fix.ko` SHA256`4f5ecaf6c57f77a4b253234e74e1a9081eb84562a303937295e9a26cbbd6f521`，原碼/runner在同一證據目錄。GCC12.2與kernel原GCC10.3.1有警告，這是單板診斷驗證，並非正式BSP release。

撤回/重套也實測PASS：idle卸載後原生callback on1/off0、guard引用10→11；probe只清掉新增漏留1與自有guard，回9。重載後on0/off0、guard引用10→10，移除guard回9。該PM測試結束時只留PM fix module active，probe已卸載、CIF idle、video0無使用者、UART6 getty inactive。既有9個引用未猜測強制清零。這項修正只對該次開機生效，未安裝自載、未寫進內建kernel；後續H3盤點已確認新boot無該module，未重套。正式持久整合仍缺匹配YR BSP完整source，板端只有headers，不能以generic HZ SDK替換整套kernel。

供電仍未量測：晶片所需電壓、模組輸入/內部穩壓、載板實際輸出各需證據。V0圖紙22pin僅給+3V3_EXT；DT的vcc_mipidcphy0只有fixed-regulator名稱，無GPIO/電壓值/vin-supply，不能代表實量AVDD，dummy DOVDD/DVDD亦不等於實體缺電。YR原板2.8/1.8/1.2V屬另一套設計，未盲接V0。使用者已確認排線/接線並拒絕追問模組來源，停止重問；下一步以相機電源實量或取得精確BSP source處理各自依賴，不恢復全案規劃。原始Bayer保留，倒裝預覽decode後180°；目前沒有有效圖可旋轉或做10秒有效錄製。

繼承但本輪未重跑的證據：四線test pattern6秒0bytes、ID530441/0100=01/5080及50c0=80/ECC2快照65875；兩線8秒0bytes/DMA0、frame amount=-1/ECC2=0，未過且已撤回。熱重綁曾async EBUSY/舊node ENODEV並有sysfs/regulator警告；診斷compatible晚載入能讀ID但未連PHY graph，兩條路都未採用。此前journal無panic/Oops，不能把SSH中斷後新boot說成已知driver crash。詳細繼承證據 `artifacts/rk1-os04a10-config/software-diagnosis-result.json`。

下列段落按此前測試時序保留：

2026-12-02 使用者now try again後SSH已恢復（此前3次逾時為前一時段），新boot ID1a4c9770-e811-4932-9fc5-bfaee6e88368，完整boot hash339a2273…ccadd相同。相同4lane/2688×1520/BG10/non-HDR首幀8秒timeout124，仍0bytes/0幀；串流2秒快照ECC2=69154、DMA end全0。H2接入恢復PASS、影像FAIL、10秒錄製NOT_RUN。本輪未重啟或修改配置，未碰飛控；180°預覽仍無有效圖可產生。板端wall clock回報2026-04-27，與工作站日期不符，原始記錄保留並另加host觀察時間；不能作曝光/同步證據。最新證據 artifacts/rk1-os04a10-config/cam0-retry-20261202T124908Z.json；板端raw路徑/var/tmp/rm27-camera-diagnostic/cam0-capture/retry-20260427T194911Z.raw。下一步仍是硬體差分對/模組lane核對與軟體PM缺陷的獨立診斷，不能由ECC2單獨確診硬體故障。

2026-12-02 使用者再要求try again：綁wlp5s0/嚴格host key對rk1=10.4.178.206連續3次SSH皆8秒連線逾時（exit255），未登入、未執行取圖，當前boot/相機狀態UNKNOWN；不能把本輪記為影像再度FAIL。工作站Wi-Fi為10.4.135.84/22，至目標路由存在；無法判定板端供電/租約/網路。H2本輪接入BLOCKED、取圖NOT_RUN；前輪同配置8秒0幀/ECC2=67414僅為繼承證據。本輪無板端變更。證據 artifacts/rk1-os04a10-config/cam0-retry-connect-20261202T124743Z.json。下一步確認rk1供電/Wi-Fi及目前IP，恢復SSH後重用retry_cam0.py；保留原host key，不刷boot、不操作UART6飛控。

2026-12-02 再次依使用者要求重試CAM0：SSH嚴格驗證成功，新boot ID25817b59-5e50-49e8-b934-817f5251ec90（本輪未重啟）；完整boot hash仍339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，原生8-0036 driver仍綁定。相同4lane/2688×1520/BG10/non-HDR配置做8秒首幀採集，timeout124、0bytes/0幀；串流2秒快照見ECC2=67414、DMA end全0。這是新boot的counter快照，不與先前63265直接當錯誤速率比較。H2影像仍FAIL，尚無180°預覽或10秒有效錄製。本輪未改boot/driver/模式/飛控。證據 artifacts/rk1-os04a10-config/cam0-retry-20261202T123906Z.json；板端raw與JSON /var/tmp/rm27-camera-diagnostic/cam0-capture/retry-20261202T123906Z.*，raw為0bytes。

2026-12-02 H2-CAM0：原生I2C8/0x36讀得0x530441、os04a10 00.01.05綁定與CSI0 graph PASS；boot339a2273…ccadd已完整寫入/讀回，V0重啟/嚴格SSH/完整hash PASS（boot62ad3c98-f98c-487c-a068-f41f5e1d53d6），CAM1僅為隔離測試停用。2688×1520/BG10/non-HDR首幀12秒及兩次4/6秒有界診斷均0bytes/0幀，影像FAIL、10秒錄製NOT_RUN。串流中proc見MIPI ECC2=63265、DMA end全0，優先核對差分腳序/極性/接觸及模組實際lane；不是已證明硬體故障。一次完整I2C trace549次傳輸皆成功，包含0100=01；初始化錯誤不能直接當I2C斷路。實裝kernel反組譯另見s_power保留pm_runtime_get_sync正回傳參與錯誤判定的條件性缺陷，尚未量測該回傳/修改driver，與CSI錯誤因果未定。原始Bayer不旋轉；衍生預覽decode後轉180°，後續算法輸入與標定必須匹配，尚無可旋轉影格。證據 artifacts/rk1-os04a10-config/cam0-native-result.json。

### 給硬體組的 CAM0 接線核對（來源是 V0 圖紙，未量測導通）

CAM0 原生控制通道已實讀晶片ID；MIPI接收器在串流中有ECC2錯誤但0幀，應分開核對高速資料線。下表是載板預期腳序，必須與**手上OS04A10模組廠商的實際pinout**比對，不能僅因22pin或同感測器型號認定相容。倒裝鏡頭的180°影像取向不會造成MIPI封包ECC錯誤。

| CAM0 FPC腳 | V0預期信號 | 核心BTB腳 |
|---|---|---|
| 2 / 3 | D0 N / P | J1-42 / J1-41 |
| 5 / 6 | D1 N / P | J1-44 / J1-43 |
| 8 / 9 | CLK N / P | J1-46 / J1-45 |
| 11 / 12 | D2 N / P | J1-48 / J1-47 |
| 14 / 15 | D3 N / P | J1-50 / J1-49 |
| 1,4,7,10,13,16,19 | GND | GND |
| 17 | RESET_N | J2-48 / GPIO3_B7 |
| 18 | MCLK | J2-57 / GPIO3_D7 |
| 20 / 21 | SCL / SDA | J2-8 / J2-12 |
| 22 | 3V3 | +3V3_EXT |

先實體斷電，核對兩端pin1與接點面、同面/異面排線是否符合插座，再用導通檢查逐對確認lane次序與N/P、相鄰短路和接觸。不要帶電插拔或依照片視覺上下推定pin1。確認模組究竟引出2或4 lanes，以及模組板是否有lane重排/電平轉換；當前軟體是4 lanes候選。需要量測時先確認模組供電與I/O規格，再用合適工具檢查MCLK/RESET及MIPI clock/data；萬用表不能驗證高速MIPI品質。舊MaixCam2圖紙I2C1V8和V0圖3V3的差異仍待實物規格，沒有因此要求盲改電壓。

原圖與對照來源：data/hardware/rk3576_carrier_v0/raw/SCH_V0_2026-11-19.pdf（SHA256 34b05bdf2384efbba77e5db1a4080ca087121a70714c7e27406a3e1942638af4），artifacts/rk1-h2-connector-check/{schematic.txt,yr-core-spec.txt}。ECC2=63265只是採樣時的counter，不是錯誤速率或接線故障確診。軟體解碼/PHY配置、模組模式及訊號完整性仍是候選原因。

本次候選以I2C6/I2C8等長根節點名與控制器資源交換，在原有四lane sensor槽位安放OS04A10；全部node offsets、symbols、FIT hash、kernel/resource與保護網路節點檢查通過。dtc59 warnings，基線58；新增一項停用I2C6 status字串padding告警（kernel本輪確實未建立I2C6 adapter），其他類別數量相同。其餘原廠重複disabled sensors/graph警告保留，不當warning-free。僅一輪V0重啟通過，未驗長期穩定。產物build_cam0_native.py、activate_cam0.py、cam0-native.img均在ignored artifacts/rk1-os04a10-config；正式Wi-Fi builder未改。


## M3C 單幀 RAW 對照附件（2026-12-02，僅離線參考）

使用者提供`m3c_raw_20261202.zip`（4,752,270 bytes，SHA256 `91c00cac1da2f6f9c2ed60081e3576f4b496d33113ee66be91c2f4b506611d03`）。本次只離線讀取，SHA256SUMS的10/10檔校驗PASS；未執行附件命令或操作任何板子，H2維持暫停，H3 IMU盤點/阻塞未改。來源README將採集日期記為2026-12-02 Asia/Shanghai，保留原時區。

包內來源記錄：MaixCAM2 `maixcam2-e1fa`、自研V1.1 FPC2、I2C7/0x36、ID530441，MaixPy Camera.read_raw/VIN IFE保存一幀。sample.raw為5,107,200 bytes，2688×1520、RGGB10 packed、stride3360 bytes，尺寸運算及sample.json所列hash一致；未在本次解碼/目視驗證場景。MIPI狀態快照ErrorStatus0/1、ErrorCount、ResetCount均0；屬附件記錄，非本次連板重測。

可用線索：該來源配置能以4條data lanes取得單幀，MCLK記錄24MHz，CSI DT=0x2b、linear。AXERA DataLaneMap `[3,1,4,0]`、ClkLane `[2,5]`是其接收器編號，不能照抄RK3576的data-lanes；DataRate=80缺enum/單位說明，不能當80Mbps。來源RGGB與rk1先前SBGGR/BG10不同，恢復相機工作時可核對實際flip/Bayer，但這不能解釋CSI ECC。

身份/供電限制：包內沒有模組序號或同一顆/同一排線證據，不能用本檔判定rk1相機模組已通過。README所述FPC2-22=3.3V引用未隨包提供的`maixcam2_dart_servo/docs/CAMERA_V1_1.md`，不是相機端或內部rail實量；設備樹未列供電也不證明不需AVDD/DOVDD/DVDD。沒有IMU樣本、採樣時戳、Camera–IMU映射或標定，不能資格化RK3576或VIO，亦不恢復M3C部署。

原ZIP保留於使用者附件；逐檔hash/數量/模式與界限記於ignored `artifacts/m3c-raw-reference-20261202/intake.json`，無重複匯入舊平台runtime。

## 同款模組確認後的 CAM0 續測（2026-12-02）

使用者其後確認兩邊是同款、同批購買的 OS04A10，並明確要求恢復相機測試；上節「H2暫停」是附件初次審閱時的狀態。這不建立同一顆實體／同一排線身份，也不把M3C單幀當作V0資格。本輪沒有再操作M3C或IMU。

rk1=10.4.178.206，嚴格host key／綁wlp5s0的SSH成功；原生CAM0/I2C8仍讀530441。boot f5fb0a86…f860，重套已驗PM暫時修正後，6秒取一幀timeout124／0bytes，PM usage14→14、正回傳1已歸零，未新增初始化假錯。串流讀回0100=01、3012=41、4800=44、4837=0e；模式2688×1520、HTS寄存器732、VTS3248（與附件相同），四lane／RAW10，沒有另改幀率。video0的native stride為3584、size5447680；不可把Axera packed stride3360直接套用。

來源比較：`sipeed/maix_ax620e_sdk_msp@71ca5afe0b7db721c1c95a7488db6d9223060365` 的 `OS04A10_4lane_2688x1520_10bit_Linear_30fps` 與Rockchip表的PLL、lane及4837設定相同；差異包含曝光、Bayer/offset、3743及4800。Axera表4800=64，rk1實讀44；同一Axera來源的高速crop路徑會覆寫44，因此不能說所有來源模式都用64，或宣稱該來源就是附件使用的binary。未整包移植driver，也沒有改Bayer／crop來嘗試修ECC。下載來源和逐檔hash在 `artifacts/rk1-os04a10-config/reference-source/source-manifest.json`，vendor檔只留ignored artifacts；Rockchip來源是develop-6.1下載快照，尚非精確YR BSP版本。

單變量實驗僅在串流中將4800=44→64→44，均讀回確認；總採集上限10秒／1幀。結果timeout124、0bytes／DMA全0；baseline ECC2快照31267→69613，64階段108506→186303，還原44後222475，均不作不同boot間錯誤率比較。receiver frame amount曾為2，但無DMA及payload，不算收到有效圖。usage14→14、V4L2 controls完全一致、44還原PASS。這排除的是本次runtime單寄存器改法的直接收益；未測pre-stream鎖存，4800 bit5語義仍未核實，不宣稱排除所有clock問題。

接收端診斷前觀察到新boot13237a71…e1c8，未發出重啟命令、原因未知；完整boot hash仍 `339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd`。重套暫時PM修正後，從已核DT位址2b020000／27c80000以 `/dev/mem` O_RDONLY、PROT_READ只讀PHY和CSI host指定狀態，不寫接收器。兩個串流中樣本：clock/data0～3 enable+ready都是0x3，clock settle0x301、四lane settle0x124，對應來源720Mbps表；host N_LANES=3（四lane），PHY_STATE原值3f0／7b00，未在缺少匹配TRM解碼時猜測其電氣含義。**PHY_READY是內部狀態，不是有效MIPI資料、lane順序或訊號品質證明。** 6秒首幀仍timeout124／0bytes／DMA0，ECC2快照67285→142566，usage7→7。首次讀回因BSP不存在sysfs resource檔提前停止；一次同名重跑被raw覆寫保護擋下，未取像，改新產物名後才成功讀回；失敗未隱藏。

H2仍PARTIAL／IMAGE FAIL，有效10秒錄製、Tracking、180°預覽均未執行。當前PM修正只留本boot active，native sensor保持綁定、CIF idle、無video/subdev consumer，UART6 getty inactive；未寫boot/DT或改供電、lanes、IMU、時鐘、estimator／飛控。原生raw未收到，無圖可旋轉。下一步應核對實際MIPI收發介面／波形與匹配BSP；不要由ready或dummy regulator認定供電正常／異常，也不要保留無收益的64變更。AVDD/DOVDD/DVDD、MCLK實量仍缺。

收尾接入核對又連續兩次各8秒SSH逾時、exit255，未能登入；當前boot／PM狀態UNKNOWN、ACCESS BLOCKED。上述active／idle等狀態限最後成功測試，不宣稱現在在線。未再啟動採集或下重啟命令；先恢復SSH、核對boot／暫時PM狀態，才繼續後續診斷。證據 `artifacts/rk1-os04a10-config/reference-resume-final-state.json`。

主證據 `artifacts/rk1-os04a10-config/reference-resume-summary.json`；原始 `reference-resume-f5fb0a86.json`、`mipi-control-ab-f5fb0a86.json`、`phy-readback-13237a71-b.json` 及失敗結果在同目錄，含bounded命令、register/readback、controls、boot／來源／工具hash。上一節附件intake保留當時的原始判讀，不回寫為後來硬體實測。
