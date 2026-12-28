# RM27 單鏡頭感知實驗 · 從機庫看見固定接觸面

**2026-12-28 · [T28 最新結果](#t28-固定板面碰撞失視與重新定位)**　同一開發起點的三個版本均合格接觸及分離，第三版完成穩定、續飛及兩秒保持。[比較圖](t28_recovery.png)可直接查看。舊四趟的結果獨立保留。

## T8–25　原感知研究與四趟全場試驗

2026-12-27　工作站合成研究，Tracking T8–T25。先看[機載與外部同步影片](../../artifacts/vision_lab_t8_01/figures/mission04/field.webm)、[視角圖](../../artifacts/vision_lab_t8_01/figures/ar0234.png)和[換格式前後](../../artifacts/vision_lab_t8_01/figures/transport92.png)。影像和原始檔在本機忽略目錄 `artifacts/vision_lab_t8_01/`，下文以 `X` 代表。離線分享包 `RM27_AR0234_perception_review.zip` 解壓後開啟 `index.html`。

**結論**　目前最早可能卡在離開機庫。遠處綠燈只有約 4×3 像素，視野、取樣相位和色度解析度都會改變識別。幾何校正和局部色度重建有幫助，仍會把同形假燈當作真燈。固定板的中心圖案能獨立估姿。四趟全場開發有兩趟合格首觸，沒有一趟完成分離。所有觀測來自新合成資料。實機、實板時限、真實標定與最終圖案均未驗收。

## 1　到底用了哪個鏡頭

[使用者最新規格表與來源雜湊](openvins_camera_selection.md)給出 AR0234，1920×1080，3.62 mm，F/2.8，**水平 92°、對角 100°**。以水平角換算 `fx = fy = 960 / tan(46°) = 927.061 px`，主點 (959.5, 539.5)。等像距直線投影推得垂直 60.44°，對角 99.83°。差異保留。12° 指機身水平時的安裝下傾角。這些都不能代替原生模式標定。

- [optics.py](../../rm27/experiments/vision_lab/optics.py) 是新場景入口。各趟 `mission01–04/optics.json` 全幅均核對為 92°。舊 `legacy112` 的 112° 水平、120° 對角假設及 T8–13 早期壓測分開保存。無標記的舊合成機庫資料必須明示 `--legacy112`，禁止推測鏡頭。
- [共享攝影機](../../components/rm27_tracking_rk3576/docs/notes/shared_camera.md#t16)保留全幅，定位支路先做面積縮放到 640×480 再灰階。兩個方向分別縮放焦距，以 `(c+0.5)·s−0.5` 換主點，得到 (309.020, 412.027, 319.5, 239.5)。同範圍縮圖會丟小目標。四趟 T14 的板面定位與 OpenVINS 都涵蓋 92°，**綠燈搜尋只用中央 640×480，約 38°**（`lamp_crop=true`）。後續全幅找燈的結果來自離線對照。
- **安裝取捨**　[同一組全場靜態視角](../../artifacts/vision_lab_t8_01/figures/ar0234.png)中，距板水平 35 cm、高於板心 25 cm 時，12° 俯角截掉圖案下緣。保持位置改為 20°，或保持 12° 改到高於板心 16 cm，都能看全。這是視野比較，未證明這兩條進場軌跡可行。
- **誤用視場角的代價**　取 01 在 23 s 後 61 張中的 47 張可估姿影像。名義內參下板心位置誤差 P95 為 0.88 mm。單改水平角至 90° 或 94°，同 47 張變成 31.18 或 28.67 mm。若誤用 112°，只剩 22 張可解，配對 P95 從 0.91 變成 256.35 mm。單改印刷黑邊 80→82 mm 則為 23.88 mm。見 `mission01-optics/summary.json`，實際鏡頭誤差未知。

## 2　從影像到任務的分工

| 問題 | 路徑與方法 | 這一層能決定甚麼 |
|---|---|---|
| 如何離開機庫 | [像素提取](../../components/rm27_tracking_rk3576/detector/main/include/dart/chroma_marker.hpp)、[追蹤](../../components/rm27_tracking_rk3576/detector/main/include/dart/pixel_tracker.hpp) | 只接受當前量測。滑座上的綠燈只核對出發朝向。距板 1 m 時，滑座從 −30 到 +30 cm 使燈心移約 544 px。 |
| 如何辨認停機位 | [DockTags](../../rm27/perception/dock_tags.py) | 暫用 AprilTag 36h11 ID 27，外黑框 80 mm，含留白 100 mm。只標記機庫。尺寸或相機未知時不能聲稱公尺位姿。 |
| 如何找到固定板 | [FixedGraphic](../../rm27/perception/planar_target.py)、[PrintedEdge](../../rm27/perception/graphic_strip.py) | 由獨立中心圖案解位姿。暫用另一個已知非對稱圖案，黑邊 80 mm，外留白每邊 10 mm。沒有讀取燈條位置。場地仍可渲染側邊條，未驗收最終無燈條外觀。 |
| 如何維持位置 | [Observer](../../rm27/experiments/vision_lab/flight_observer.py)、[PlateLocal](../../rm27/experiments/vision_lab/plate_local.py) | 同一張 BGR 圖送 OpenVINS 和辨識，按曝光時間對齊 IMU。固定板一旦有有效量測，使用局部相對位移。失視及慣性橋接各有時限。 |
| 如何檢查可信度 | [光流視窗](../../rm27/perception/flow_window.py)、[field_health](../../rm27/experiments/vision_lab/field_health.py) | 40 Hz 下視影像和測距代理只做一致性診斷。03 巡航 700 個時刻，25→100 ms 視窗可用且一致 179→418，該子集速度誤差 P95 0.151→0.138 m/s。未融合，未模擬特定 MTP-M2P 韌體。 |
| 誰判定飛行結果 | [FieldRoute](../../rm27/experiments/vision_lab/field_route.py)、[離線物理評分](../../rm27/experiments/vision_lab/flight_eval.py) | IMU 只給碰撞相符事件。註冊接觸部位、速度與持續時間來自封存物理紀錄。16 格板未進評分。 |

**機庫與鏡頭位置**　現有機位模型淨寬約 142.5 mm，機體包絡約 145 mm。依使用者指示改在臨時 300×300×2 mm 頂面，朝向固定板，航向約 4.726°，沒有改原 CAD。[停放與回望](../../artifacts/vision_lab_t8_01/figures/parking.png)比較兩光心，位置相對機身向前、向左、向上。原位 (+60,0,+8) mm，抬高版 (+30,0,+25) mm。停放與正上方兩版都看不到腳下 ID 27。離頂 32 cm，後退 50、60、80、100 cm 的四個靜態擺位均可見。其餘 99 個離地擺位可解姿態分別為 37、34。實際回庫流程仍待驗。

重建相同的 50 個飛行姿態，固定板完整估姿從 30 增到 34 張，最後可見由 25.55 延至 25.80 s。[安裝比較](../../artifacts/vision_lab_t8_01/figures/mount.png)顯示兩個任務的取捨。暫不固定光心，也不據此要求加裝鏡頭。

## 3　四趟機庫全場開發

**證據界線**　[工作站實驗](../../rm27/experiments/vision_lab/flight.py)使用完整場地、ASM2 v1.0.0、142 g、種子 41、20 Hz 相機、200 Hz IMU、真實 OpenVINS 程式、假設影像延遲 50 ms。沒有 PX4 SITL、硬體、外部 odom 或真值控制。渲染和產生感測器用到模擬狀態。飛行結束後才用物理紀錄評分。出發方向與大致走廊長度是先驗，未證明可從任意機位自主導航。長走廊超出舊短入口空間框，`rm27.contact_outcome.v1` 只作私有診斷，`formal_authority=false`。舊門檻與歷史結果未更新。

**04 時間線**　2.50 s 離開靜止段。5.50 s 估測穩定且綠燈方向差 <8°、距最後曝光 ≤150 ms，才沿預設走廊出發。23.00 s 固定圖案合格，按當下位置、速度規劃至板前 335 mm、上方 155 mm 的交接參考。24.94 s 查詢末段，4.81 ms 算完，25.00 s 採用。26.0586 s 首觸，26.060 s IMU 觸發釋放。碰前接近門檻開始隔離，到釋放後 150 ms，隔離期間曝光或送達的視覺校正均不進控制，OpenVINS 內部仍運算。IMU 偏置與振動適用性未經實機檢查。

| 趟次 | 測試變化 | 首觸法向／切向 m/s | 首段／合計 ms | 最大法向退距 | 最早限制與結果 |
|---|---|---:|---:|---:|---|
| 01 | 原光心，未提前用固定板局部定位 | 0.170／0.417 | 3.0／13.5 | 8.14 mm | 切向超 0.25，不合格。後續 26.055 s 視覺過期。 |
| 02 | 抬高光心，換軌後才啟用局部位置校正 | 未觸板 | 未觸板 | 未進入 | 24.94 s 末段不可行，預計交接距板 402.78 mm。 |
| 03 | 自 23.00 s 認出板時就使用局部位置 | 0.06889／0.01498 | 20.6／20.6 | 25.19 mm | 合格。26.295 s 估測速度約 0.964，超 0.95 m/s。 |
| 04 | 釋放初段加入重力補償、轉姿前饋和碰後局部圖案 | 0.06889／0.01498 | 18.9／18.9 | 56.26 mm | 合格。26.355 s 視覺支持過期，分離未達。 |

- 02、03 的前 4601 筆感測及物理紀錄相同。02 的固定板在 VIO 座標向前漂 66.26 mm，候選峰速 0.81008／0.87587 均超出 0.8075 m/s。03 預計距板 335.07 mm，規劃 4.73 ms。四次查詢都在 30 ms 內，樣本不足以驗收尾延遲。
- 03、04 的前 5213 筆感測與物理紀錄相同，26.060 s 後命令分岔。均為 `contact_rear_000` 首觸 `rmuc2027_surface_35365`。離線板面法向衝量為 0.01203、0.01131 N·s。04 機上只觀測到約 15 ms 的 IMU 訊號，真實機身部位和接觸時長無法由此確認。
- **物理碰板 3/4，合格首觸 2/4，已錄區間淨空 4/4，分離 0/3 觸板趟，穩定、續飛及保持均未到達，完整 0/4。** 分離須連續 30 ms 無接觸且淨空代理 ≥80 mm。04 最高 56.74 mm。表中退距量的是從首觸起的位移。穩定要求在 2 s 內開始 1 s 連續窗口，傾角 ≤10°、角速率 ≤0.5236 rad/s、速度 ≤0.30 m/s、高度損失 ≤0.30 m。實際穩定恢復距離 UNKNOWN。

## 4　碰後怎麼失視，又救回了哪一張

[第 04 趟的影像與淨空](../../artifacts/vision_lab_t8_01/figures/recovery92.png)　最後可用 VIO 曝光為 25.80 s。26.25 s 局部圖案在 26.30 s 送達，暫時支援慣性推進。26.30 s 的下一張圖因輪廓破碎把頂角配錯 78.46 px，遭幾何檢查拒絕。26.35 s 拍攝的圖要到 26.40 s 才能用，已錯過停止時刻。

- **T18**　合併共線輪廓短段，仍要求既有鎖定、兩個真頂角、至少六個可見墨色角點和圖案驗證。120 個擺位排除 7 個穿模。完整圖案、原局部、修正局部分別解出 34、59、62/113。只用 04 的封存像素重算，至索引 5269 相同，26.30 s 曝光在 26.35 s 被接納，停止時圖齡 55 ms。VIO 仍失效，沒有後續飛行可證明會分離。
- **T19b**　僅在高噪時先濾波找框，回原像素解位姿，以最後的單應矩陣重算 1.8 px 內點。三組噪聲由 0 增至 61、60、62/113，對應異圖未出位姿。03 完整圖案仍為 106/525。固定平滑只剩 96/525，否決。11 px 水平模糊曾由 35 降到 34，需保留反例。

## 5　同一張圖為何會有不同結果

**定位啟動**　[T16 與 T17](../../artifacts/vision_lab_t8_01/figures/startup92.png)將 03 的同一批 525 張圖和 IMU 重播。先灰階再縮圖會改變像素取整，本例已上升時在 2.60、2.65、2.70 s 仍做零速更新。只在研究設定 `parked_imu_clahe` 停用視差單獨放行，保留速度及慣性檢查。交接時速度差 0.267→0.009 m/s，4.355–7.450 s 的失效窗消失。名義順序的首次可用時刻卻從 3.30 延到 3.50 s，六種合成擾動的位置 P95 三好三壞。候選保留，未改上游預設。

**T23 標定**　[Rectifier](../../rm27/experiments/vision_lab/rectification.py)讀取 [Tracking 棋盤標定](../../components/rm27_tracking_rk3576/src/rm27_tracking/calibrate.py)的五係數。當前 OpenVINS 在 `ov_msckf/src/core/VioManagerOptions.h` 第 243–250 行只使用四個。研究入口拒絕把五個直接寫入定位模型。先以完整係數對原生彩圖去畸變，再按同一組視線分流。三組合成棋盤各 30 張，接受 30、29、30 張，保留校驗 6、5、6 張。以下只比較同一批合成的 03 挑選畫面，不能推算真實鏡頭誤差。

| 鏡頭假設 | 去畸變目標 | 640×480 截去 k3 的投影差 P95 | 固定板原名義內參 → 修正，配對位置 P95 |
|---|---|---:|---:|
| 無畸變 | 92° 邊界超出擬合來源，另記 88° | 0.13 px | 0.89→2.80 mm，47 對 |
| 第一組合成畸變 | 92° | 6.96 px | 12.87→2.72 mm，47 對 |
| 第二組合成畸變 | 92° | 6.10 px | 11.09→1.00 mm，42 對，修正後 47 張可解 |

投影差以同一五係數擬合和截斷版比較 33×19 條視線。三組各 47 次全幅與縮圖逐幀配對相符。無畸變組提醒了另一個風險，標定板 RMS 小仍可能誤估邊緣，不能偷偷裁掉視野。未用這三個標定重飛。

**T20–T25 綠燈**　[全幅對裁切](../../artifacts/vision_lab_t8_01/figures/view92.png) 在機庫附近 54 個燈心入鏡的擺位，縮小全圖 0、原生中央裁切 15、原生全幅 35、全幅加視角修正和填充篩選 45。每個擺位五張，僅第 5 張直接中心在登記投影 3 px 內計命中。包含升高 45 cm。另 32 個來自同 CAD 的不同航向與滑座位置，沒有獨立飛行分母。

| 彩色取樣 | 03 起飛段直接量測 / 110 | 5.50 s 最新量測年齡 | 機庫命中 / 54 | 另組 / 32 | 移動小燈 / 64 |
|---|---:|---:|---:|---:|---:|
| BGR3 | 80 | 150 ms | 45 | 23 | 33 |
| YUYV 原解碼 → 亮度引導 | 22→88 | 800→100 ms | 32→43 | 14→23 | 60→32 |
| NV12 原解碼 → 亮度引導 | 3→91 | 1800→50 ms | 31→38 | 11→18 | 32→31 |
| GREY 對照 | 0 | 無量測 | 0 | 0 | 0 |

- [T25 重建](../../components/rm27_tracking_rk3576/detector/tools/video_replay/chroma_reconstruction.py)在原生格點用局部亮度變化估計色差，只給綠燈檢測。兩種彩色輸入在 5.50 s 都重新滿足時效及角度要求。整圖橫、直各移一個像素後，NV12 直接量測只剩 20/110。外觀一致的假燈仍被誤認 60/64。保留可選版本，禁止把方向提示當作固定板定位。
- **T24 定位**　BGR3、YUYV、NV12、GREY 各有 106/525 張能估固定板完整姿態。前三者按相同慣性啟動配置跑 OpenVINS，首次有效均為 3.50 s，之後 4560 筆均有效。位置 P95 210、163、228 mm，速度 P95 0.0216、0.0332、0.0222 m/s。三者來自同一條軌跡。未驗證真實 ISP、板端吞吐或定位精度。

## 6　怎麼核對

主倉 `c923fe9`、Tracking `374d5cc`、Sim `99db717`、VIO `d1975d3`、模型 `907d628`，均以上述工作樹及保存快照為準。原始輸出見 `X/missionNN/{registration,optics,gates,route,result}.json`、`camera/`、`sensor_packets.jsonl`、`observations.jsonl`、`decisions.jsonl` 和 `native/`。離線結果在 `missionNN-eval/evaluation.json`。早期來源用 `locked-t8-src`，T17、T21、T22 分別核對 `locked17`、`locked21`、`locked22` 裡的版本，後續工作樹已有更新。其餘見 `check19b`、`regress22`、`lens23`、`transit24`、`color25`。下列指令讀取已存資料，另開輸出，不啟動飛行或重跑 OpenVINS。

```bash
cd /home/shiuhou/Projects/rm27_drones
export X="$PWD/artifacts/vision_lab_t8_01"
T="$PWD/components/rm27_tracking_rk3576"
P=/home/shiuhou/venvs/mujoco/bin/python
export PYTHONPATH="$PWD:$T/src:$T/detector/tools/video_replay:$PWD/components/rm27_non_rl:$PWD/components/rm27_sim"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
W="$(mktemp -d "$X/check.XXXXXX")"
bash "$X/verify-archive22.sh"
"$P" -m rm27.experiments.vision_lab.relative_check "$X/mission04" "$W/edge" --reacquire
cmp "$W/edge/delivery.jsonl" "$X/reacquire04-fixed/delivery.jsonl"
"$P" -m rm27.experiments.vision_lab.field_health "$X/mission03" "$X/dev17-nominal-original/observations.jsonl" "$W/vio" --check
cmp "$W/vio/health.json" "$X/dev17-nominal-original/diagnostic/health.json"
"$P" -m pytest -q tests/test_perception_lab.py tests/test_vision_lab_field.py
```

**已核對**　主倉感知 32 項、Tracking Python 120 項與 CTest 13 項通過。QEMU 的 RGB、色差、感知測試分別 11、5、21 項通過。T25 出發段 440 筆跨架構狀態相同，中心差 ≤0.001 px。工作樹 `git diff --check` 通過。既有暫存的 `data/hardware/yr7635_rk3576/` 有空白告警，未更動。T14 四次私有開發與 T17 共 24 次估測核對已結案。

## 7　下一次需要的真實資料

先在桌面確認新模組是彩色或單色、實際輸出尺寸、裁切、色度取樣和時間戳。靜止拍攝遠燈開關、移動滑座、同色干擾與新印刷圖案，保留原始影像和曝光資訊。再用棋盤覆蓋邊角，另量相機與 IMU 外參和時鐘偏差。同一份影像同步比較原解碼與候選、定位連續性、板端延遲和丟幀。若只有灰階，保留圖案與定位研究，綠色身份無法由這一路確認。新 CAD 和真實圖案到位前，不固定安裝位置或購置第二鏡頭。

## T28 固定板面、碰撞失視與重新定位

**範圍**　工作站開發組。舊 04 的 1,597 個輸出雜湊核對通過。在隔離主倉與選定元件版本上，重新執行離線物理評估，與原 `mission04-eval/evaluation.json` 逐位元相同。04 的最後 VIO 修正曝光 25.800 s，局部圖案 26.250 s，下一張角點失配，在 26.355 s 失去支持。T18 已修正部分截斷輪廓。這次一併使用，無單一改動的因果結論。

**實作**　[flight](../../rm27/experiments/vision_lab/flight.py) 新增研究選項 `--lock-plate`。沿用 [FieldRoute](../../rm27/experiments/vision_lab/field_route.py) 採用的固定圖案中心與法線。最後進場的遮蔽窗口由上一刻間隙或計畫剩餘時間觸發，直到 IMU 釋放決策後 150 ms。[PlateLocal](../../rm27/experiments/vision_lab/plate_local.py) 保存固定座標，按 5 ms 的偏差修正 IMU 中點積分姿態、速度和位移。遮蔽中的在途影像和新曝光均不准入控制，OpenVINS 仍在背景處理。恢復可見後按曝光時的相機姿態驗算中心和法線。局部圖案須已有鎖定，原位移 55 mm、法線 12°、最長 500 ms 及 VIO 停更時直接觀測 100 ms 限制不變。第一張一致觀測可支持短時推算，兩張相鄰的 20 Hz 觀測確認後才用圖案修正位置。綠燈、機庫標籤、下視光流均不提供板面位置。

**重跑**　以下預設 dev03，不使用影像快取。沿用上節的 `P`、`X`、`PYTHONPATH`，需要原始 T8 的完整場景、臨時屋頂、探針與對應 Docker 映像、Tracking 的 `artifacts/t7_vio_latency_01/pack/profile`、Sim 的 ASM2 v1.0.0 外部模型和場地資產。Git 發布程式、測試、文件和比較圖，這些本機資產需另備。原 OpenVINS 探針 SHA-256 為 `fe04ff975cc8abe74dadc949955af960f0c92ae0e5fe71081a5f4e68d6e41d6e`，RGB 為 `70482efa59a3ca244582452571c48e416e593678d1b8fa81ac6f34ac2a6da738`。新建 RGB 在 04 全部 527 個到達幀的綠燈來源類型和中心與舊檔相同。機體 142 g、固定場地與既知機庫朝向、單前視 92°、12° 下傾、80 mm 替代圖案。未啟用外部里程計、GT 控制、16 格、PX4、硬體或正式驗收。

```bash
export MUJOCO_GL=osmesa LP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH="$PYTHONPATH:$PWD/components/rm27_sim/packages/physics/src"
W=$(mktemp -d "$PWD/artifacts/t28.XXXXXXXX")
L=rm27.experiments.vision_lab
# dev01 使用 flags=()，dev02 使用 flags=(--plate-velocity)
flags=(--plate-velocity --settled-brake)
taskset -c 10,11 "$P" -m "$L.relative_check" "$X/mission04" "$W/replay" --reacquire --lock-plate
taskset -c 10,11 "$P" -m "$L.flight" "$X/field1" "$X/roof" "$X/observed1/observed" \
  "$X/rgb/dart_rgb_stream" "$W/run" --mission --local --entry-local --release-lead \
  --printed-edge --lock-plate "${flags[@]}" --mount raised --startup parked_clahe --pitch 12 --width 1920 --seed 41
taskset -c 10,11 "$P" -m "$L.flight_eval" "$X/field1" "$X/roof" "$W/run" "$W/eval"
taskset -c 10,11 "$P" -m "$L.relative_check" "$W/run" "$W/check" --check-lock
```

**dev01**　冷啟動，啟用鎖定與重捕。25.900–26.210 s 隔離視覺修正。62 筆 IMU 控制刻，機體座標下的板心相對誤差最大 4.15 mm。26.300 s 收到第一幀，26.350 s 確認。首觸 26.0582 s，法向 0.06990、沿板 0.01655 m/s，第一段 10.9 ms，共兩段 18.6 ms。26.421 s 通過分離，最大法向退距 139.29 mm。26.300–26.800 s 持續取得 11 個圖案位置，但 OpenVINS 沒有符合當前幀要求的視覺修正。26.800 s 速度誤差達 0.091 m/s，26.805 s 缺少新速度依據而終止。合格接觸、淨空和分離通過，穩定和完整未過，續飛保持未達。

**dev02**　另加 `--plate-velocity`。接觸面固定，若圖案中心在積分座標中漂移，就用相反的漂移速度校正機體速度。只在 VIO 過期且已重定位的圖案＋IMU 路徑使用。三個連續曝光跨度 100 ms，中點偏離直線 ≤5 mm、速度修正量 ≤0.15 m/s。更新後清空窗口；使用末張曝光時間，與 VIO 的時間分開記。500 ms 速度依據可由新量測更新，沒有把舊 VIO 重新標成可用。VIO 停更仍須 ≤100 ms 的直接圖案。參數屬本次開發假設。第二次從機庫重新積分，為節省重繪，25 s 前使用 dev01 同場景的曝光快取，每刻重跑感測處理、規劃、控制和動力學，IMU、測距或馬達指令有任一不一致即中止。25 s 起重新渲染。冷啟動命令不依賴快取。非獨立起點。

**dev02 結果與 dev03 假設**　四次速度更新，26.950 s 首次恢復可用 VIO，26.421 s 已通過物理分離。到 27.650 s，估計機腹間隙約 192 mm，估計法向速度只有 −0.00042 m/s。共用恢復程式遇到任何朝板運動都回到離板姿態，這時俯仰角速度命令變成 −3.19 rad/s。27.670 s 實際角速度已升到 0.709 rad/s，超過穩定窗的 0.524 rad/s。28.285 s 超時，最大退距 230.78 mm。該次已通過接觸、淨空與分離，穩定、完整未過，未達續飛保持。

**dev03**　僅在 dev02 的 `flight` 命令另加 `--settled-brake`，重新積分，重用 dev02 的 27.5 s 前影像，使用同樣的逐刻相符檢查。[FieldRoute.recover](../../rm27/experiments/vision_lab/field_route.py) 在離板後已進入 RECOVERY、退飛速度計畫已結束（1.20 s）、估計速度／角速度／傾角滿足原穩定限制時，才另查全機淨空。以涵蓋所有機身與接觸墊頂點的半徑 81.11 mm 計算保守距離，扣除 30 ms 朝板位移及重力加最大推力的加速度餘量，仍達 80 + 5 mm 才延續原有回正煞停參考。近板、快速移動與未完成分離沿用共用保護。這是估計模型下的局部判斷，沒有改動共用控制器或物理評分。回放 dev02 前 5,530 個輸出不變，在 27.650 s 首次分岔，全機距離下界 124.6 mm。

**dev03 結果**　機上判定 `SENSOR_HOLD_WITH_EVENT`。獨立評估從封存的 55,350 個物理區間重建接觸與恢復。三個開發版本同起點、同種子，換版依據前一趟失敗。合格首觸、淨空、分離各 3/3，穩定與 Q_complete 各 1/3。續飛、保持只有 1 趟到達且通過。這是逐步開發的分母，不能估計定版成功率。舊 04 另列，不混入 T28。

| 版本 | 首觸／淨空 | 分離 | 穩定／Q_complete | 續飛／保持 | 終止時刻與原因 |
|---|---|---|---|---|---|
| 歷史 04 | 通過 | 未過 | 未達／未過 | 未達 | 26.355 s，缺直接圖案 |
| dev01 | 通過 | 通過 | 未過 | 未達 | 26.805 s，無新速度依據 |
| dev02 | 通過 | 通過 | 未過 | 未達 | 28.285 s，煞停又觸發離板姿態 |
| dev03 | 通過 | 通過 | 通過 | 通過 | 31.285 s，保持結束 |

![四版本撤離、速度和估計誤差對照](t28_recovery.png)

- 跨場後 23.000 s 進入局部進場，24.940 s 規劃耗時 2.001 ms（限 30 ms），25.000 s 接軌。25.900–26.210 s 控制不採用視覺更新。62 個時刻相對板心向量誤差最大 4.154 mm，速度誤差最大 0.0314 m/s。這次只測 310 ms 的隔離。
- 26.0582 s 機腹後墊 `contact_rear_000` 首觸 `rmuc2027_surface_35365`，法向 0.06990 m/s（設定 0.075），切向 0.01655 m/s，姿態誤差 5.259°。首段 10.9 ms，兩段共 18.6 ms。26.060 s IMU 報告相符事件，比物理首觸晚 1.8 ms。機上無法據此確認接觸部件或真實時長。16 格板面未接入。
- 26.300 s 收到首張一致觀測，26.350 s 確認。四次板面速度修正把 26.800 s 的機體座標速度誤差由 dev01 的 0.0912 降至 0.0194 m/s。26.950 s OpenVINS 恢復可用。重捕確認後的 988 筆板心相對誤差 P95 為 5.96 mm，最大 8.98 mm。以起飛點與固定航向計的原始 VIO 末端誤差達 277.96 mm，兩種誤差分屬不同參考系。仍需研究長程漂移。
- 26.4210 s 按 80 mm 間隙等條件確認分離。26.7837–27.7837 s 持續穩定，開始時沿法向已撤離 14.04 cm。27.650 s 起煞停保護共使用 28 個控制刻。27.785–29.285 s 續飛 72.89 mm，整段最大法向退距 26.40 cm。兩個退距均相對首觸時質心，不能當成機腹淨空。
- 29.285–31.285 s 在板面座標定義的目標周圍連續保持 2 秒。5 ms 取樣的最大位置誤差 4.71 mm、最高速 0.0068 m/s，末端誤差 4.44 mm。物理驗收採原生步長。整趟使用既有 `PRIVATE_FIELD_DIAGNOSTIC` 和 `rm27.contact_outcome.v1`。既有長場地模式在末段前不套起點 2 m 短程框，`legacy_short_entry_box=false`，其餘場地包線通過。Q_complete 只涵蓋接觸與恢復，續飛和保持分列。

**復核與交接**　工作站目錄 `artifacts/vision_lab_t28_01/`，每趟可查看 `devNN/{registration,gates,route,result}.json`、`decisions.jsonl`、`observations.jsonl`、`native/seal.json`、`devNN-eval/evaluation.json` 和 `devNN-check/lock.json`。dev03 評分 SHA-256 為 `0ce940cba3795db5b64f410add11cd1d7b1b39a54f94d8ea6acfad81ebd28c6c`。隔離主倉程式 `bd936bd`，Tracking `bfd713d`，Sim `7f934dd`。離線重評 04 和三趟新紀錄各自逐位元相符。以保留的 VIO 輸出、辨識、IMU 和來源狀態重播，三趟 5,362／5,658／6,258 筆馬達指令、階段和停止原因全部吻合。這項重播不重新計算 OpenVINS。

感知與場地 41 項、Tracking 120 項 Python 和 13 項 CTest、Sim 2 項通過。主倉 Onboard 與契約選測 301 通過、1 因無本地 reference-04 影片跳過。固定 142 g 模型、單一替代圖案、合成前視和 IMU。下視光流僅診斷。下一步鎖住 dev03，改變起點和曝光、遮蔽長度、重捕時的錯誤角點，辨別正確續飛、主動拒絕和錯誤重捕。尚未驗證新相機、160 g、PX4、真實時限或同趟第二輪。
