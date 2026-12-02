# M3C 與 MaixCAM2 共用載板資料

**歷史資料（2026-11-11）**：RM27 已停止採用 M3C，現行機載平台為 RK3576。
保留原始檔案、校驗值與共用入口供查證。
2026-11-23 再次明確分類：M3C／MaixCAM2 平台內容均為歷史資料；下列接線、
工具與命令只描述舊版本，不作 RK3576 開發、部署或等待依賴。

使用者提供的載板參考資料，供 RM27 各研究倉庫共同讀取。
原始 PDF、STEP、DXF 與 SolidWorks 檔案集中在 `raw/`，共 **11 個檔案**，
合計 **207,345,690 bytes**；逐檔大小與完整 SHA-256 見 [manifest.json](manifest.json)。
本目錄是共用來源；衍生模型、量測結果與註記存放在各使用倉庫的 `artifacts/`。

## 原始資料索引

下列分組與版本僅按原檔名辨識：`378C` 為 M3C 標籤、`379C` 為 MaixCAM2 標籤，
另有 `MaixCAM2_3.0.step`。這些型號與日期不等於已確認手上實板的版本。
`BL-M8800DS2.pdf` 是同批附件，具體適用關係需查看原文件。

| 原始檔案 | Bytes | SHA-256 前綴 |
|---|---:|---|
| [3D_M3C_378C_2025-09-16/3D_M3C_378C_2025-09-16.DXF](raw/3D_M3C_378C_2025-09-16/3D_M3C_378C_2025-09-16.DXF) | 3,033,348 | `e99ad5c5808a` |
| [3D_M3C_378C_2025-09-16/3D_M3C_378C_2025-09-16.step](raw/3D_M3C_378C_2025-09-16/3D_M3C_378C_2025-09-16.step) | 26,007,107 | `c88dd6eb4c33` |
| [3D_MaixCAM2_2025-11-24/MaixCAM2_3.0.step](raw/3D_MaixCAM2_2025-11-24/MaixCAM2_3.0.step) | 56,305,665 | `cc9149d3dc8f` |
| [3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.DXF](raw/3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.DXF) | 6,442,464 | `97f0608ba133` |
| [3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.SLDASM](raw/3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.SLDASM) | 35,433,950 | `060c6ab631d1` |
| [3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.SLDDRW](raw/3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.SLDDRW) | 7,894,575 | `fa2346e024c3` |
| [3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.step](raw/3D_MaixCam2_379C_2025-09-16/3D_MaixCam2_379C_2025-09-16.step) | 65,800,172 | `0e8eecabbf3e` |
| [BL-M8800DS2.pdf](raw/BL-M8800DS2.pdf) | 1,409,265 | `0ce7de48e7e1` |
| [SCH_M3C_378C.pdf](raw/SCH_M3C_378C.pdf) | 1,811,305 | `9403bdbd7130` |
| [SCH_MaixCam2_379C.pdf](raw/SCH_MaixCam2_379C.pdf) | 1,827,975 | `b1a04ea929e1` |
| [ICM-42688-P/ICM-42688-P_DS-000347_Rev1.2.pdf](raw/ICM-42688-P/ICM-42688-P_DS-000347_Rev1.2.pdf) | 1,379,864 | `4d7c04e3e86f` |

2026-11-03 追加使用者提供的 ICM-42688-P 晶片規格書，原附件名為
`C1850418_姿态传感器-陀螺仪_ICM-42688-P_规格书_WJ56255.PDF`。
文件為 **DS-000347、Revision 1.2、2020-04-19，109 頁**，首頁標示 pre-production。
這是晶片的介面／暫存器參考，沒有自研載板的實際接線或修訂對應；
晶片支援 DRDY／FSYNC／CLKIN，不代表載板已接出或採集程式已使用。
附件原檔與共用副本的完整 SHA-256 一致，先前 10 個原始檔保持不變。

## 既有自研板 ICM 接線與採集程式

既有 [ICM 工具 README](../../../rm27/perception/vision/rm27_tracking_m3c/tools/imu_icm42688/README.md)
明確記錄「適配本專案自研底板的 SPI1」：`/dev/spidev1.0`，
**A0=MOSI、A1=MISO、A2=CS0、A4=SCK**。同目錄 `spi.py`／`stress.py`
已有 SPI mode 0、WHO_AM_I、16-byte FIFO 與原始資料保存實作。
這些是歷史接線與程式入口；歷史重現仍須核對原板修訂、Linux pinmux／
裝置持有者及當時部署位置，不能套用至 RK3576。

現有程式輪詢 FIFO，未使用 DRDY／FSYNC；未見自研板 INT1／INT2 的 SoC GPIO 對應。
資料表描述晶片功能，不能補出載板走線。此版 §12.7 另規定 FIFO 時間間隔
的縮放條件（內部時鐘例為 ×32/30），VIO 時間映射不能只依名義 1 µs 解析度。
舊程式會修改 pinmux／暫存器並清 FIFO，並非唯讀盤點工具；本次未執行它。

## 各倉庫取用方式

十個 RM27 研究 checkout 都提供相同的相對入口：
**`data/shared_m3c_board/README.md`** 與 **`data/shared_m3c_board/raw/`**。
這些本機符號連結指向同一份資料，沒有為各 repo 複製大型檔案。

| Checkout 相對總倉的位置 | 共用入口 |
|---|---|
| `.` | `data/shared_m3c_board/` |
| `components/rm27_RL` | `data/shared_m3c_board/` |
| `components/rm27_drone_px4` | `data/shared_m3c_board/` |
| `components/rm27_slam` | `data/shared_m3c_board/` |
| `components/rm27_tracking_rk3576` | `data/shared_m3c_board/` |
| `components/rm27_vio` | `data/shared_m3c_board/` |
| `components/rm_mjcf` | `data/shared_m3c_board/` |
| `components/rm_uav_mujoco` | `data/shared_m3c_board/` |
| `rm27/perception/vision/rm27_tracking_m3c` | `data/shared_m3c_board/` |
| `../rm27_vio-m3c` | `data/shared_m3c_board/` |

總倉實際位置：`/home/shiuhou/Projects/rm27_drones/data/hardware/maixcam2_m3cboard/`。
原入口 `/home/shiuhou/Projects/Maixcam2_m3cboard/` 已保留為指向 `raw/` 的相對連結，
原本各檔案路徑仍可使用。2026-11-03 整理時逐檔核對搬移前後 SHA-256。

從任一上述 checkout 根目錄，直接使用：

```text
data/shared_m3c_board/raw/SCH_M3C_378C.pdf
data/shared_m3c_board/raw/SCH_MaixCam2_379C.pdf
data/shared_m3c_board/raw/ICM-42688-P/ICM-42688-P_DS-000347_Rev1.2.pdf
data/shared_m3c_board/raw/3D_M3C_378C_2025-09-16/3D_M3C_378C_2025-09-16.step
```

原始 `raw/` 由總倉 Git 忽略，小型 README 與 manifest 可獨立版本管理。
本機連結適用目前的目錄配置；單獨 clone 或換電腦時需另行取得原始資料，
依 manifest 核對後重建連結。僅 clone 程式碼不會取得這批 PDF／CAD。
原始檔案保持不變；需要其他修訂時，以新的有來源版本保存，不覆蓋此批。

## 硬體參考範圍

本批涵蓋 M3C 與 MaixCAM2 的不同參考資料，請按實際載板版本選用。
RK3576 研究可取用作設計參考，但不能直接套用接腳、電源或機構尺寸。
這次完成的是資料集中、完整性與可讀性核對；沒有從原理圖推定實板接線，
也沒有確認 ICM-42688-P 的 bus／DRDY、相機同步、質量、慣量或裝配狀態。
相關硬體事實需配對正確文件與實物另行核對。
