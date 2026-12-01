# ASM2 132.6 g 飛行配置 v0.1.0

本版保留為歷史重現。使用者已確認目前總重採 **142 g（含線材與螺絲）**，沿用 ASM2 重心；
目前基準及重新辨識狀態見[配置說明](../../README.md)。以下數值與測試均屬舊的 132.6 g 配置。

沿用 ASM2 v1.0.0 的 CAD 外形和 3,522 個碰撞幾何，只替換飛行配置。網格直接引用，
不複製、不縮放；不改動共用索引或 142 g ASM2 預設。無氣動阻力、地效、電壓補償或控制器。

## 載入

從 `rm27_drones` 根目錄執行。`profile.xml` 是動力學覆寫，不是獨立場景。
`plant.py` 核對並引用已安裝的 ASM2 資產，輸出 MJCF 給現有 Sim 的 `view`。
檢視器的控制量是各顆**推力 N**，不是 0–1 指令；靜態懸停請載入 `hover` keyframe。

```bash
export PYTHONPATH=components/rm27_sim
scene=$(mktemp -d)/scene.xml
/home/shiuhou/venvs/mujoco/bin/python data/aircraft_models/quad-132p6g/models/v0.1.0/plant.py "$scene"
/home/shiuhou/venvs/mujoco/bin/python -m rm27_sim view "$scene"
```

重播 PX4 馬達指令時使用同目錄的 `plant.py`，由它負責濾波及指令轉推力：

```bash
PYTHONPATH=components/rm27_sim:data/aircraft_models/quad-132p6g/models/v0.1.0 \
  /home/shiuhou/venvs/mujoco/bin/python - <<'PY'
from plant import QuadPlant

plant = QuadPlant()
command = plant.hover_command
for _ in range(10000):
    plant.step(command)
print(plant.data.time, plant.data.qpos[:3])
PY
```

每次 `step()` 使用目前馬達狀態計算四顆推力，沿用 ASM2 的 0.1 ms 步長，並精確更新一階狀態至下一步。
重播時在兩筆指令間保持前一筆指令。若從停轉開始，先呼叫 `reset(hover=False)`。
`data.ctrl` 是剛施加的推力；`motor_state` 是步進後的狀態，時間相差一個步長。
不要在上游重複套用馬達延遲或偏航反扭矩；此入口也不是 ASM2 控制器／SITL 介面的替代品。

## CAD 與日誌座標核對

兩者均用 FLU，依實體角位配對，不按 ASM2 的零起始索引直接對齊。下表為
「CAD 中心減日誌力臂」，單位 mm。四顆的 Y 一致，水平最大差 1.5 mm，Z 統一相差約
1.445 mm。這不是對新配置重心的獨立量測；網格及 CAD 標記不動，動力學保留日誌力臂。
載入前核對來源 XML 雜湊及各軸差值；差值限額只用來守住本版已審閱的配對，不代表實機精度。

| PX4 馬達 | ASM2 CAD 站點 | ΔX | ΔY | ΔZ |
|---|---|---:|---:|---:|
| 1 右前 | `rotor_1` | 0 | 0 | +1.445 |
| 2 左後 | `rotor_3` | −1.5 | 0 | +1.445 |
| 3 左前 | `rotor_0` | +1.5 | 0 | +1.445 |
| 4 右後 | `rotor_2` | −1.5 | 0 | +1.445 |

幾何來源：[`asm2_isaac_proxy.xml`](../../../../shared_aircraft/v1.0.0/models/asm2_isaac_proxy.xml)，
SHA-256 `2356bc3f8372fe14002521a82d4a9533867c688f8ed3d13cf172c74e17905ae4`。

## 數值與來源

| 分類 | 數值與含義 |
|---|---|
| **歷史分析輸入** | 本版使用 0.1326 kg，電池為 520 mAh、2S、95C；使用者已確認目前總重應採含線材與螺絲的 0.142 kg。 |
| **日誌配置** | FLU（前、左、上）。PX4 順序：1 右前 CCW、2 左後 CCW、3 左前 CW、4 右後 CW，從上方看。力臂（m）依次為 `[0.0275,-0.041,0]`、`[-0.026,0.041,0]`、`[0.026,0.041,0]`、`[-0.026,-0.041,0]`；未獨立量測。 |
| **擬合** | 每顆獨立狀態 `s`，`ds/dt=(u-s)/0.0267`，`F(s)=0.5281s+0.3744s²` N，推力沿 `+z`。`u` 限在 `[0,1]`；曲線兩端與 0.9025 N 的形式上限不代表已量測的滿油門性能。 |
| **粗估** | `Kτ/Izz ≈ 27 (rad/s²)/N`，ESC 轉速交叉檢查；偏航留段 `R²≈0.26`。 |
| **歷史占位** | 本版重心放在原 ASM2 機身原點；`Ixx/Iyy/Izz = [1.0,1.3,2.0]×10⁻⁴ kg·m²`，對角矩陣。使用者已說明重量差來自線材與螺絲，現採 142 g 及原 ASM2 重心；本版占位慣量並非目前配置的驗證值。 |
| **換算** | `Kτ = 27 × Izz = 0.0054 N·m/N`，機身反扭矩依序為 `[-,-,+,+] Kτ F`，另由站點力臂自然產生 `r×F`。若更換 `Izz` 並希望保留同一偏航比例，須同步更新四顆 actuator 的 `gear`。 |
| **數值設定** | 沿用 ASM2 的 0.1 ms 步長、`implicitfast`、重力 9.81 m/s²；`hover` 是由總力與三軸力矩平衡求得的配平，不是飛行實測。 |

原始批次：[`2026-11-13_quad-132p6g_sysid`](../../../../flight_logs/data/2026-11-13_quad-132p6g_sysid/notes.md)
（本機資料，Git 忽略）。分析在 `artifacts/quad-132p6g/2026-11-13_sysid/`。
以下秒數相對各日誌第一筆 `actuator_motors`：

| 輸入 | SHA-256 | 擬合與驗證 |
|---|---|---|
| `1113_z.ulg` | `9b0f34b71bd88327e4e5bffa99861522ee8cdc0aee5a29a77a2ba4e4f3808e77` | 擬合 15.8–19.3、23.8–37.8；留段 19.5–21.8、11.8–15.3，總推力 RMSE 約 0.035、0.036 N。 |
| `1113_roll_pitch.ulg` | `b7ffb4ba451979e4a4d2d8597c9912bb19dd964945495aaa645131fc8d5304fc` | 11.8–21.8、29.8–45.8；留段 23.8–28.8、48.8–51.8。原版及 ESC 慣量結果不採用。 |
| `1113_yaw.ulg` | `123218c28e174313d6d2793ee479c3673c83301e78991f9489dc3b8a72d67ee4` | ESC 比值使用 52.8–61.8；留段 69.8–73.8。 |
| `result.html` | `6183e5d81608dfc6b71e720b14d0affcee6e7b6d4a1669494f70352285a80171` | 本機原版工具輸出；WASM SHA-256 `b35d52e054694bec34e6623fcf47b2c581d49e8875b16214c3d8a065a18511e2`。 |

先用於懸停及小幅姿態變化。Z 擬合段的四顆平均指令約 0.34–0.60；Z、橫滾／俯仰、偏航
擬合段電壓中位數分別約 7.90、7.58、7.25 V，本版不跨電壓校正。勿作為實機 PX4 設定。

## 本機驗證（2026-11-13）

MuJoCo 3.12.0 無視窗測試通過：`rm27_sim view` 可編譯產生的場景；已驗證網格引用、
地面接觸偵測、單馬達 FLU 力／力矩、四路一階響應與二次推力曲線，以及無控制器的
1 s 配平懸停。地面接觸僅驗證網格有參與碰撞，不代表接觸動態已校準；未重播實飛或驗證 SITL。
