# 共用真實相機測試影片

這裡是 RM27 各研究倉庫共用的影片資料入口，原始資料僅存一份。
來源為使用者放在 `/home/shiuhou/Projects/` 頂層的四段 MP4；使用者說明為
真實無人機相機錄製、使用不同曝光。此次保留原檔名與原始位元組，未轉碼或縮放。
原本 Projects 頂層的四個檔名仍可使用，現在是指向原檔的相對符號連結。

權威檔案索引是 [manifest.json](real_camera_exposure/manifest.json)：包含完整
原檔名、大小、SHA-256、使用者提供的設定、解碼環境、實際解碼幀數與抽樣像素雜湊。
這是**編碼影片資料目錄**，並非 rm27_tracking 的 original-payload recording manifest。
回放時請傳入 MP4 路徑。

## 影片與曝光資訊

四段影片均由 OpenCV/FFMPEG 回報 **1344×760、H.264、標稱 180 FPS**。
已以單解碼執行緒順序讀取至 EOF，合計 **45,462 幀**；每段的實際讀取數均與
OpenCV 回報幀數相符，且每幀尺寸一致。這是主機解碼檢查，不是感測器效能驗收。
下表秒數以回報幀數／標稱 FPS 計算，不代表已驗證的物理拍攝時間。
搬移後 SHA-256 再次核對；每段另通過現有 RK3576 共用 runner 的 8 幀
回放與 320×240 灰階處理。十個研究 checkout 均已實際開啟同一份資料。

| 影片／檔名關鍵字 | 解碼幀數 | 標稱秒數 | 逐檔曝光 | SHA-256 前綴 |
|---|---:|---:|---|---|
| [clip01 (037e73f1)](real_camera_exposure/raw/file_v3_00172_037e73f1-eea4-4d17-8111-eadd29e25eag_b19d514a-c6c6-4dc4-9a6b-facf6c517789.mp4) | 5,505 | 30.583 | 未知 | `a4e31cad92a6` |
| [clip02 (0b6dad32)](real_camera_exposure/raw/file_v3_00172_0b6dad32-fcd7-466c-bf53-9c998c7914fg_6b22803e-a6c0-470f-ac72-42a309b43b2b.mp4) | 17,987 | 99.928 | 未知 | `0bf919e303e1` |
| [clip03 (3206089d)](real_camera_exposure/raw/file_v3_00172_3206089d-91c1-4fd8-b269-ce242c09fc8g_1d32aeff-f7f4-4cc0-a925-b0b75a67ed39.mp4) | 10,079 | 55.994 | 未知 | `73b4d9f4214e` |
| [clip04 (554afd26)](real_camera_exposure/raw/file_v3_00172_554afd26-7cb2-4e5c-964d-cb67b7ec675g_b60f9f9b-be44-439f-8544-cb9c1f1ce06f.mp4) | 11,891 | 66.061 | 未知 | `9e48db1149ff` |

使用者確認本批曝光值為 **1500、2500、2500、3000 μs**，均為 **LCG、1× 增益**。
使用者已忘記檔名與曝光的對應，因此每段的 `exposure_us` 保留 `null`；上述數值
僅記作整批資訊。不要依檔名順序或畫面亮度替影片指定曝光值。
相機／感測器型號、鏡頭、所屬 M3C／RK3576 平台及收到前的轉傳／轉碼歷程仍未知。
不能因解析度相同就套用既有 OS04A10 的標定或硬體結果。

## 各倉庫如何找到資料

本機整合倉庫、Tracking M3C／RK3576、VIO 主工作樹／M3C 工作樹、SLAM、PX4、RL、
Sim 與 MJCF 均有統一入口 **`data/shared_vision/`**，指向此目錄；各倉庫 README
與 AGENTS 已加入說明。這些相對連結適用目前的 RM27 工作區配置。
實際共用位置為 `/home/shiuhou/Projects/rm27_drones/data/vision/`。
單獨 clone 或換電腦時需另外取得原始檔，依 manifest 比對 SHA-256 並重建本機連結；
Git 不包含 MP4。既有 `rm27/perception/vision/video/0921.mp4` 是另一筆歷史資料，
此次未移動或改寫。

從 RK3576 Tracking 倉庫根目錄使用現有回放入口，例如：

```bash
export RM27_VISION_DATA_ROOT="$PWD/data/shared_vision"
PYTHONPATH=src /home/shiuhou/venvs/mujoco/bin/python -m rm27_tracking.replay \
  "$RM27_VISION_DATA_ROOT/real_camera_exposure/raw/file_v3_00172_037e73f1-eea4-4d17-8111-eadd29e25eag_b19d514a-c6c6-4dc4-9a6b-facf6c517789.mp4" \
  --config configs/replay.json --out artifacts/shared-video-clip01
```

環境變數僅用於這個命令的路徑展開；其他模組仍需明確傳入影片路徑。
輸出目錄必須是新的目錄，衍生影像、特徵、日誌與效能結果留在各自忽略的 `artifacts/`，
不要寫入、覆蓋或轉碼這裡的來源檔。原始 `raw/` 已由 owning repository 忽略；
小型資料說明與 manifest 可獨立版本管理。本次未 commit、push 或上傳影片。

## 適用測試與證據邊界

可用於一般相機解碼、影像前處理、離線回放與視覺前端回歸測試。
沒有隨附同步 IMU、匹配的相機標定、逐幀曝光時間戳、感測器序號或真值軌跡；
因此 VIO 可測相機端資料流，但目前不構成合格的同步 Camera+IMU 測試集，
也不能量測 VIO 定位精度或原始感測器丟幀。
影片標稱 FPS、解碼幀序及合成回放時間均不代表已驗證的曝光時刻、硬體同步或
camera-to-output 延遲。主機回放結果與 M3C／RK3576 實板結果分開記錄。
