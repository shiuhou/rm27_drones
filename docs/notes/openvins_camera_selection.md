# RK3576 單目 OpenVINS：相機與鏡頭選型筆記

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
