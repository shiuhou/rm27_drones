# 視覺工作站 · 從封存來源離線重建

適用 Linux x86_64、CPython 3.12，需 venv、CMake、C++17、OpenCV 4 開發套件及既有系統動態庫。以下命令不連接板子、攝影機或飛控。使用者交付的是主倉與子倉的指定工作樹內容，各檔案以清單為準。比較版本請同時檢查父倉 HEAD、索引 gitlink、元件 HEAD 和來源雜湊。Tracking 0.4.0 使用本提交釘選的原始碼。

## 從 GitHub 取得對應版本

```bash
git clone https://github.com/shiuhou/rm27_drones.git
cd rm27_drones
git submodule update --init -- components/rm27_tracking_rk3576 components/rm27_vio components/rm27_sim components/rm_mjcf
git submodule status -- components/
```

請使用父倉指定的版本，避免以 `--remote` 混用後來的元件。ASM2 v1.0.0 在 MJCF 子倉，獨立於工作站原碼壓縮檔。下方離線重建完成後，回到主倉根目錄並使用建置環境核對機體。

```bash
"$tmp/build/env/bin/python" -IB deploy/vision_lab/verify_model.py
```

預期有 3,539 份清單檔案、3,536 個幾何、3,522 個碰撞幾何、4 個致動器，質量 142 g。只載入模型，沒有推進物理。這項核對不驗證感測器、接觸或飛行能力。

## 產生來源與依賴

在齊備的開發工作樹執行。完整研發來源另需 Sim、VIO、Tracking 子倉與主倉維護的 Non-RL。已收到來源和依賴的使用者可以直接跳到下一節。

```bash
out=$(mktemp -d)
python3 -B deploy/prepare_vision_review.py --lab --out "$out/bundle"
python3 -m pip download --require-hashes --only-binary=:all: \
    -r "$out/bundle/source/deploy/vision_lab/linux-cp312.lock" -d "$out/bundle/wheels"
echo "$out/bundle"
```

## 在接收端重建

在含有壓縮檔、SHA256SUMS 和 wheels/ 的目錄執行。先用可信來源核對外部雜湊，清單只能驗證內容一致性。每次指定全新輸出位置，原始封存保持唯讀。

```bash
sha256sum -c SHA256SUMS
tmp=$(mktemp -d)
tar -xzf rm27-vision-review.tar.gz -C "$tmp"
env -i PATH=/usr/bin:/bin HOME="$tmp" LANG=C.UTF-8 \
    "$tmp/rm27-vision-review/deploy/vision_lab/rebuild.sh" "$PWD/wheels" "$tmp/build"
(cd "$tmp/build" && sha256sum -c wheels.sha256)
echo "$tmp/build"
```

```mermaid
flowchart TD
    S["工作樹匯出包"] --> V["核對來源、模式和檔案集合"]
    V --> B["在新目錄組裝六個專案 wheel"]
    W["依賴 wheel 及 SHA-256 鎖"] --> E["全新 venv 離線安裝"]
    E --> VIO["獨立檢驗 VIO 來源"]
    VIO --> B
    B --> I["在工作樹外檢查匯入來源與合成案例"]
    V --> C["另在副本編譯 Tracking C++"]
    C --> T["CTest 和合成影像自檢"]
    I --> T
    T --> H["再核對原始來源"]
```

- [rebuild.sh](rebuild.sh) 在工作副本建置。輸出中的 env/ 是本機虛擬環境，dist/ 是六份 wheel，runtime/ 是本機編譯的 Tracking 程式、動態庫和自檢。wheels.sha256 可比較兩個建置目錄的 Python 包。
- VIO 的原始碼測試在安裝主倉之前執行。兩者共用 `rm27` 名稱，若已安裝主倉，請使用全新環境重建。缺少 `rosbag2_py` 時另列跳過項，沒有驗證 ROS 2 傳輸。
- [wheel.toml](wheel.toml) 定義額外的工作站套件。它收錄 vision_lab、VIO 的定位資料與時序程式和 Tracking 回放輔助程式。Tracking 演算法由獨立的 rm27-tracking wheel 提供。其餘套件為主倉整合、Sim、接觸物理和 Non-RL。所有本機套件一併由同一份來源建置，禁止混用同版本號的舊 wheel。
- [依賴鎖](linux-cp312.lock) 只覆蓋這個主機設定的 Python 第三方依賴。若系統套件、指令集或 Python 版本不同，請另立設定驗證。此包未包含原始影片、真實飛行資料、場地資產、歷史原生 OpenVINS 執行檔或 ARM64 工具鏈。實際閉環、PX4、板端時間與精度須另驗。
