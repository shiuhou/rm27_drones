# Ver2 無人機仿真模型

2026-10-13：新版已成為 `components/rm_mjcf/rm27_drone_mjcf/` 的現行飛機模型。
保留使用者選定的 `jiangbao5.0／5-2`，刪除 3 系列框板，並加入頂板上方的
30 × 65 × 5 mm 核心板。動態版採用使用者提供的**含電池 150 g**，具有
六自由度、四路馬達、剛性碰撞代理及與靜態版一致的 CAD 外觀。

## 檔案與指令

| 位置 | 用途 |
|---|---|
| `rm_mjcf/rm27_drone_mjcf/visual/model.xml` | 新版靜態 CAD 外觀 |
| `rm_mjcf/rm27_drone_mjcf/dynamic/model.xml` | 可組合進場景的動態模型 |
| `rm_mjcf/rm27_drone_mjcf/dynamic/scene.xml` | 新版動態模型加地面，可查看碰撞與馬達控制 |
| `rm_mjcf/rm27_drone_mjcf/assets/` | 兩個入口共用的 8 組 OBJ 網格 |
| `rm_mjcf/rm27_drone_mjcf/model_info.json` | CAD 變換、30 個零件實例、模型參數與假設 |
| `rm_mjcf/rm27_drone_mjcf/legacy_v1/` | 原版外觀及 180 g 動力入口的完整保留版本 |
| `configs/drone_v2.json` | 新版 CAD 來源、使用者修改與工程估計 |
| `configs/scene_v2.json` | 新版飛機的獨立機庫／全場建置配置 |

在專案根目錄查看新版：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27 view rm_mjcf/rm27_drone_mjcf/dynamic/scene.xml
```

執行 13 秒 headless 真值回饋動作檢查；每次使用新的輸出目錄：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.integration.validate_drone_v2 --output artifacts/ver2-check-new
```

重建 runtime 候選與機庫場景：

```bash
/home/shiuhou/venvs/mujoco/bin/python -m rm27.integration.drone_v2 --output artifacts/ver2-runtime-new
/home/shiuhou/venvs/mujoco/bin/python -m rm27 build-dock --config configs/scene_v2.json --output artifacts/ver2-dock-new
```

匯出器僅建立新目錄；檢查通過後才將 `assets/`、`visual/`、`dynamic/`、
`model_info.json` 更新到 runtime 資產庫。模型庫是獨立 Git 倉庫，沒有將 CAD
原檔、轉換程式或實驗結果混入其中。移動新版飛機時需保留整個飛機套件，
因為 visual 與 dynamic 透過相對路徑共用 assets。

## 座標與致動器介面

機體座標為 +X 朝相機、+Y 朝左、+Z 向上。CAD 的 `(X,Y,Z)` 經原點平移後，
映射成 `(Z,X,Y)/1000`。外包絡約 **114 × 114 × 45 mm**；模型原點暫定為
重心，位於機體最低點上方 22.5 mm。這是仿真座標約定，尚未量測真實重心或飛控外參。

Body 名稱 `rm27_drone`；四路致動器 `rm27_drone_motor_0..3`。
`data.ctrl` 的單位是 **每顆旋翼的牛頓推力**。四顆旋翼 XY 座標依序為
`(+a,+a)、(+a,-a)、(-a,-a)、(-a,+a)`，`a=27.5 mm`，升力為 body +Z。
偏航力矩符號暫定 `+、−、+、−`，不代表已確認的硬體馬達編號或旋向。

每路上限 1.103625 N，馬達一階延遲 40 ms，偏航力矩／推力係數 0.018 m。
這些沿用先前工程估計，沒有因為 150 g 質量被當成新版實測推力。
水平平衡時每路為 **0.367875 N**；若需要直接重設到平衡狀態，需同時設定
`data.ctrl` 與濾波器狀態 `data.act`。

理想 gyro、accelerometer 與真值姿態 sensor 僅供模型使用，未加入實測雜訊、
延遲或視覺導航。root 的 `drone.add` 已可依 `configs/drone_v2.json` 組合多個
具獨立名稱的實例；這只提供模型介面，不代表多機控制能力。

## 物理模型的已知與假設

| 項目 | 依據 |
|---|---|
| 150 g 含電池總重 | 使用者 2026-10-13 回報；包含整機質量預算，未另加核心板重量 |
| 外觀與馬達中心距 | 原始 STEP 加使用者確認的框板刪除與核心板補件 |
| 重心 | 假設在 114 × 114 × 45 mm 外包絡中心高度 |
| 慣量 | 均勻外包絡長方體估計：`[0.0001877625, 0.0001877625, 0.0003249] kg m²` |
| 推力、延遲、偏航力矩 | 工程估計；沒有由 CAD 或總重識別出馬達性能 |
| 碰撞 | 246 個剛性代理，摩擦與接觸柔度為假設 |

CAD 視覺網格不參與碰撞。上下框採分段環與支撐條，支柱用圓柱，
中央設備用盒體；飛控按 37 mm 方板的 45° 裝配方向建立碰撞。
旋翼掃掠圓盤只供顯示，馬達中央圓柱可碰撞。
沒有把整副護框填成凸包，也沒有槳葉打擊、機架形變、風道效應或空氣阻力模型。
Viewer 的 group 2 是外觀，group 3 是碰撞代理，可切換比較。

## 驗證與證據

Runtime 候選：`artifacts/drone-v2-runtime-20261013-02/`。
檢查：`artifacts/drone-v2-check-20261013-02/summary.json`，`passed: true`。
正式安裝位置也已重跑，見 `artifacts/drone-v2-installed-check-20261013-01/summary.json`，
`passed: true`。Runtime 的 `provenance.json` 記錄生成器、配置與資產雜湊。
該檢查目錄另存 `model_and_collision.png`（外觀與碰撞代理對照）和
`flight_check.png`（位置追蹤曲線），均直接由 MuJoCo 模型及其軌跡產生。
模式為 **headless MuJoCo 真值回饋閉環**，沒有啟動 ArduPilot 或 PX4 SITL。

- 靜態／動態入口可編譯，移到臨時目錄後仍可從相對路徑載入。
- 確認 150 g、六自由度、四路致動器與 30 個指定 CAD 實例。
- 平衡推力懸停 2 秒，位置漂移為本次計算的 0 m。
- 四路馬達的滾轉、俯仰、偏航力矩方向與位置公式一致。
- 四個選定槳區射線保持暢通；這是有限取樣，不是全部間隙的 CAD 碰撞認證。
- 自由落下後能與地面接觸並停穩。
- 13 秒起飛、懸停、0.15 m 平移、返回、落地與關閉馬達，最大位置追蹤誤差
  約 **0.022965 m**，未出現馬達飽和，末段速度小於 `1e-9 m/s`。
- 根目錄測試 **128 passed**，其中包含新版多實例介面、幾何配置不匹配拒絕、
  顯式動力覆寫與護框空隙回歸檢查。

已成功建置 `artifacts/dock-v2-20261013-01/scene.xml`，使用新版機體與既有場地、
機庫來源；每側平面靜態間隙約 14.25 mm，機高比 40 mm 槽深高 5 mm。
同目錄 `summary.json` 為 `passed: true`：四個無動力實例經過 5 秒接觸沉降，
初始無接觸，末段停穩；最大接觸力約 0.3364 N、最大穿透約 0.3616 mm。
這不代表多控制器或多機飛行驗證。
這是幾何適配，沒有代表自主降落精度或機庫蓋板間隙驗證。

## 舊版實驗的界線

`configs/drone.json`、`configs/scene.json` 與既有實驗配置仍保留 180 g 研究基線；
`build-dock --config configs/scene_v2.json` 才明確選用新版。
現行模型庫的 `dynamic/model.xml` 和 `visual/model.xml` 已更新為 Ver2。
舊有 `micro-flight` 無顯式動力設定時仍只接受 180 g，避免把未驗證的新版直接
套用到歷史 SITL 閘門。新版目前通過的是模型級動作檢查，沒有重用或擴大舊版
機庫往返、撞擊恢復、SITL 或 G1 的成功聲明。
