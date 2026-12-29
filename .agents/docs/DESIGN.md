# RM27 — DESIGN

## 現行程式與可觀測結果

```mermaid
flowchart TD
    M["MJCF 機體與場地"] --> S["Sim 物理與合成感測"]
    S -->|T28 影像及 IMU| A["Observer 與感測估計"]
    A --> F["FieldRoute 調用 Non-RL"]
    F -->|本次仿真控制| S
    S -->|封存後| E["flight_eval 分列感知與物理結果"]
    B["已存影像、IMU、階段時間"] -->|T29| C["TimedObserver 回放"]
    C --> D["重捕與時序統計"]
```

[flight.run](../../rm27/experiments/vision_lab/flight.py) 直接組裝 Sim、Observer 和 FieldRoute。[T29](../../rm27/experiments/vision_lab/board_replay.py) 沿用錄製時序，不向飛控送命令。[N1](../../rm27_exchange/non_rl_navigation.py) 另有交換與交接路徑。[程式目錄](../../rm27/experiments/vision_lab/README.md) 列出共用運算與評分模組。

## 機載目標 · 整合尚未驗收

```mermaid
flowchart TD
    I["相機與 IMU 時間對齊"] --> T["Tracking 固定板觀測"]
    I --> V["VIO 狀態"]
    T --> G{"時效、座標與來源有效？"}
    V --> G
    G -->|通過| P["任務決策與 Non-RL 規劃"]
    P --> O["Onboard 控制權與命令檢查"]
    O --> X["PX4"]
    G -->|失效| H["按階段拒收或安全退出"]
```

真實取像、標定、失視退化、命令權交接與板端延遲須分別驗證。詳見 [Onboard 設計](../../onboard/.agents/docs/DESIGN.md)。

總倉負責跨元件接口、配置及驗收協調。系統分工、資料定義及傳輸約束保留在
[整合契約](../../docs/INTEGRATION.md)；既有入口與版本邊界見
[倉庫地圖](../../docs/REPOSITORY_MAP.md)。

| 工作區 | 實際入口 |
|---|---|
| 總倉整合 | [rm27/](../../rm27/)、[rm27_exchange/](../../rm27_exchange/)、[configs/](../../configs/)、[tests/](../../tests/) |
| 機載 runtime | [onboard/](../../onboard/)，C++ 實作在 `onboard/src/`、Python 在 `onboard/python/`，測試在 `tests/onboard/`；見 [Onboard DESIGN](../../onboard/.agents/docs/DESIGN.md) |
| 工作站交付 | 加上 `--lab` 收錄 Non-RL、Sim 和接觸物理來源。MJCF 模型由子倉另行提供，見[建置與驗證](../../deploy/vision_lab/README.md) |
| 視覺原碼交付 | `deploy/prepare_vision_review.py` 依明確 source 清單收錄 Tracking／VIO／Onboard 工作樹，產生逐檔 manifest 與本機壓縮包；保留原元件所有權，不替換 Git 發布或平台驗收。入口見 [VISION_REVIEW](../../docs/VISION_REVIEW.md) |
| RM27 Non-RL | `components/rm27_non_rl/` 擁有傳統 ASM2 規劃、引導、估測與恢復；目前為總倉擁有的本地 component，未指定獨立遠端 |
| 仿真及物理 | `components/rm27_sim/` 擁有共用原生物理、場景、合成感測與回放；MJCF 擁有模型與來源；Sim 不反向依賴 Non-RL 或 RL 算法 |
| RL | `components/rm27_RL/` 擁有訓練與評估；消費共用模型與物理接口，既有 checkpoint、種子與訓練／評估分離維持 |
| 估計、影像及飛控 | VIO、SLAM、Tracking、PX4 各自維護算法與適配器；總倉只維護共用邊界與驗收 |

舊 `components/rm_uav_mujoco` 為指向 `rm27_sim` 的相容 symlink，保留歷史證據、RL 及來源鎖定路徑，不是第二套 Sim。既有 source-locked root adapters 保持原介面。

State／Dynamics／Geometry／Control／Evaluation／Feasibility 的跨倉定義集中在
[contracts/](contracts/README.md)，與 Phase 2 schemas 維持 `0.1.0-draft / PROPOSED`；[D1–D4](contracts/PHASE3D_DECISIONS.md)已 ACCEPTED。物理、幾何、
模擬分配與獨立評分由 Sim 維護，實飛分配由 `rm27_drone_px4` 負責；Non-RL／RL
各自擁有控制器／動作適配，保留各自內部算法。

N1 的導航／末段雙向回饋與候選接管沿用 Non-RL 的
[既有架構](../../components/rm27_non_rl/.agents/docs/DESIGN.md#n1-integration-boundary)。
總倉 `rm27_exchange` 的 [G0 Snapshot／protocol／scenario admission](G0_HANDOVER.md)
重用 [Phase 4 frame／clock／identity registrations](PHASE4_OFFLINE.md)。
`rm27.handover/1` 是既有契約的應用封套，不是第七份契約或新的 runtime 標準。
邊界保持 NED／FRD、Hamilton `[w,x,y,z]`；內部 FLU 透過具名註冊轉換。
Non-RL 決定 ACCEPT／ADJUST／ABORT，Sim 獨立判定物理與四 Q 結果；
介面接納不代替估測信心、馬達狀態或物理分支狀態完整性。
PX4 的被動 kinematic adapter 位於 `rm27_exchange/px4_handover.py`，消費 Onboard 原始
VehicleState／TIMESYNC proof 及接收方登記，沿原 G0 產生具來源的 Snapshot。
它不接管飛控，也不把 CTBR 送出紀錄偽裝成完整 applied-motor prefix；後者由 PX4 Runtime
實際施加 callback 及 Sim 的有界 recorder 保存。規劃的 target／prediction／activation
與控制鏈差異仍由原 Non-RL 接口檢查，不能以 kinematic admission 通過取代。
N1-A的可選live simulation接線由總倉 `rm27_exchange/non_rl_navigation.py`
消費該封套及原adapter，Non-RL提供FlightRuntime／GreenGuidance hooks；
只容許[具名非接觸開發scope](G0_HANDOVER.md#n1-a-bounded-live-simulation-integration)，
不提升recorded資料的runtime trust、不把integration放入共用Sim核心。
N1 與 R9 只共用身份、情境及評分語義，不共用 planner／trainer 或互當 teacher；
本機 N1 規劃不依賴連線 4090。

文件職責與六步工作流程統一由 [engineering.md](engineering.md) 維護；
正式決定寫回 owning SPEC／DESIGN，里程碑在 ROADMAP，當前工作在唯一的本地 PLAN §0。
新任務預設 `.agents/plans/PLAN.md`；已有命名計畫續用原路徑，不複製活動進度。
學習與研發知識沿用 `docs/notes/`，見 [筆記索引](../../docs/notes/README.md)。
專題契約、歷史證據及各元件 source/test layout 保留原位置。

Onboard 與 Non-RL 的具體雙向入口、已有調用鏈及同步責任見[協作索引](../../docs/INTEGRATION.md#onboard-non-rl-cooperation)；保留原算法／系統／適配／仿真所有權，不新增第二個整合 runtime。
