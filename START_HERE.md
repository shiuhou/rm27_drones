> 共用仿真入口為 `components/rm27_sim`；傳統規劃、引導、估測與恢復研究
> 正式稱 **RM27 Non-RL**，入口為 `components/rm27_non_rl`。在 Sim 目錄執行
> `python -m rm27_sim --help`；資產設定與新命令見該 repo 的 README。
> 下列既有 root 仿真命令保留為相容轉接；歷史研究命令仍按原說明使用。
> 舊 `components/rm_uav_mujoco` 為相容 symlink，保留凍結證據及 RL 路徑。

# RM27 快速啟動

[任務設計、指令、即時狀態與資料位置](onboard/MISSIONS.md)


RK3576 真機懸停、直線前進與光流觀測的程式、設定和測試入口見[光流任務索引](onboard/onboard_control.md#光流任務索引)。

機載平台已統一為 RK3576（2026-11-11）；M3C、MaixCAM2／MaixCDK、AXMODEL
內容均為[歷史資料](docs/LEGACY_COMPONENTS.md)（2026-11-23 明確分類），原路徑保留供查證。
機載入口見 [Onboard](onboard/README.md)，平台決定見 [整合契約](docs/INTEGRATION.md#platform-decision--2026-11-11)。

## 目前開發入口

`python -m rm27 view` 預設查看新修補場地；`python -m rm27 build-dock --output artifacts/my-current-scene`
預設建立新場地＋四架 Ver2，滑台保持中央。場地選擇由 `configs/field.json` 管理，
場景設定為 `configs/scene_v2.json`。這是保留的 Ver2 dock 展示配置；
新共同驗證採 ASM2 v1.0.0（142 g），身份見 [共用機體索引](data/shared_aircraft/README.md)，
不把 Ver2 的結果轉移到 ASM2。標靶動態展示在 `components/rm27_sim` 執行
`python -m rm27_sim.simulation.base_rail --speed 0.30`。
歷史回放、凍結基線及既有訓練結果保留原地圖；下文帶既有 artifacts 路徑的命令屬於歷史展示。
Sim 的獨立安裝 profile 列 MuJoCo 3.17.0；下列本機既有
`/home/shiuhou/venvs/mujoco` 實際為 3.12.0。各 run／MJB 使用原來版本，
不升級共用環境，也不宣稱兩版本動力學或二進位快取相容。
詳細安裝／入口見 [共用模擬器 README](components/rm27_sim/README.md)；
自主接管研究見 [RM27 Non-RL README](components/rm27_non_rl/README.md)。

目前主線是單架無人機透過視覺辨識定位目標接觸板（接觸面），以指定姿態用機腹接觸片受控接觸，接觸後分離並恢復穩定飛行與狀態估測。完整視覺閉環仍待驗證。

## 先看這裡

- **日常開發與測試：** 跨倉介接在 `rm27_exchange/`，板端 runtime 在 `onboard/`；
  根目錄 `rm27/` 保留整合／相容入口，算法、仿真在各 owning component；
  目前里程碑見 [ROADMAP](.agents/docs/ROADMAP.md)，總進度見 [report.md](report.md)
- **目前規格與結果：** `docs/INTEGRATION.md`、`docs/MILESTONES.md`、`docs/REAL_HARDWARE.md`
- **模型資產：** `components/rm_mjcf/`；共用模型轉換與場景組裝在 `components/rm27_sim/`
- **研究程式：** `research/`；研究輸出在 `artifacts/`
- **目錄地圖：** [docs/REPOSITORY_MAP.md](docs/REPOSITORY_MAP.md)
- **產物索引：** [docs/ARTIFACT_INDEX.md](docs/ARTIFACT_INDEX.md)
- **四條研發基線：** [baselines/](baselines/README.md)

舊 worktree、混合 VIO 實驗與已退役的研究副本已移到
`/home/shiuhou/Projects/archive/`；除非正在做歷史資料核對，不要把它們當成目前主線修改。

## 每次開機

```bash
cd /home/shiuhou/Projects/rm27_drones
source /home/shiuhou/venvs/mujoco/bin/activate
python -m rm27 doctor
python -m rm27 --help
```

> **[RMUC2026 歷史實驗](docs/archive/rmuc2026/README.md)**　180 g 舊場景、S0、`micro-flight`、`route-flight`、Teacher、Distillation 與 Phase 3–5 的[原指令和限制](docs/archive/rmuc2026/guide.md)已集中歸檔。

清理本地膨脹的 `artifacts/` 可先跑 `python -m rm27 artifacts-gc --prune-runtime-sources --compress-jsonl`（預設 dry-run）。

所有指令都在 repo 根目錄執行。不需要啟動 IsaacLab，也不需要設定 `PYTHONPATH`。

## 查看場景

歷史 Ver2 飛機（150 g、5 系列框板、頂部核心板），可動且有碰撞代理：

```bash
python -m rm27 view components/rm_mjcf/rm27_drone_mjcf/dynamic/scene.xml
```

13 秒 headless 真值回饋起飛／懸停／平移／返回／落地檢查：

```bash
python -m rm27.integration.validate_drone_v2 --output artifacts/ver2-check-new
```

每次使用新 output。新版機庫場景以
`python -m rm27 build-dock --config configs/scene_v2.json --output artifacts/ver2-dock-new`
建置。這些是 Ver2 模型檢查，不能替代 ASM2 或目前 PX4 首飛驗收。
完整介面與限制：[DRONE_V2_SIMULATION.md](docs/DRONE_V2_SIMULATION.md)。

舊版 STEP 飛機：單台放在機庫一號位（歷史靜態外觀）：

```bash
python -m rm27 view artifacts/cad-drone-dock-20260916-v3/scene.xml
```

結構判讀、尺寸與重建指令：[CAD_DRONE.md](docs/CAD_DRONE.md)。

## 重建機庫場景

以下使用現行預設設定。歷史場景請先核對 [RMUC2026 封存清單](docs/archive/rmuc2026/README.md)。

只有 CAD、場地版本或配置改變時才需要重建：

```bash
RM27_SCENE="artifacts/dock-$(date +%Y%m%d-%H%M%S)"
python -m rm27 build-dock --output "$RM27_SCENE"
python -m rm27.integration.check_scene "$RM27_SCENE/scene.xml"
python -m rm27 view "$RM27_SCENE/scene.xml"
```

## 測試

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q
```

只在首次配置或依賴改變時安裝：

```bash
python -m pip install -r requirements-integration.txt
```

## 常見錯誤

| 問題 | 處理方式 |
|---|---|
| `No module named rm27` | 回到 repo 根目錄，重新執行「每次開機」三行指令。 |
| 輸出目錄已存在 | 使用新的時間戳目錄，保留舊實驗證據。 |
| `Address already in use` | 確認沒有同一測試仍在執行，或改用另一個 `--instance`。 |
| Viewer 無法開啟 | 在本機桌面終端執行；SSH 環境只跑無視窗測試。 |

## 詳細文件

| 內容 | 文件 |
|---|---|
| Milestone 與驗收條件 | [docs/MILESTONES.md](docs/MILESTONES.md) |
| 專案架構與責任邊界 | [docs/INTEGRATION.md](docs/INTEGRATION.md) |
| 歷史 S0 單機短程飛行結果 | [docs/MICRO_FLIGHT.md](docs/MICRO_FLIGHT.md) |
| 歷史基地路線與安全走廊 | [docs/CORRIDOR_REPORT.md](docs/CORRIDOR_REPORT.md) |
| 真機硬件與待確認資料 | [docs/REAL_HARDWARE.md](docs/REAL_HARDWARE.md) |
| `.BIN`、動力與接觸校準 | [docs/CALIBRATION_WORKFLOW.md](docs/CALIBRATION_WORKFLOW.md) |

`docs/archive/chatgptre.md` 只作歷史參考；當前規格以最新指示、原始 CAD／日誌、官方資料及可重現測試為準。
