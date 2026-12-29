# 感知實驗的程式入口

[重建工作站](../../../deploy/vision_lab/README.md) · [任務狀態圖](../../README.md) · [Tracking](../../../components/rm27_tracking_rk3576/README.md)

```text
vision_lab/
├── flight.py                   T28 工作站任務排程
├── board_replay.py             T29 已存影像及 IMU 回放
├── flight_observer.py          整合同曝光結果，決定交付與隔離
├── runtime/                    即時感測處理，兩個入口共用
│   ├── startup.py              靜止初始化與起飛前設定
│   ├── fusion.py               影像准入、感測時鐘與融合
│   └── observation.py          量測轉成可記錄的資料
├── plate_local.py              碰撞前後的固定板局部參考
├── field_route.py              任務階段、參考採用與恢復
├── flight_sensors.py           感測生成與仿真紀錄
├── flight_eval.py              結束後讀取紀錄及輸出判定
└── evaluation/
    ├── evidence.py             讀取封存的逐列紀錄
    ├── sensing.py              驗證影像重捕、時間對齊和定位誤差
    └── physical.py             驗證封存身分、接觸、恢復及續飛
```

```mermaid
flowchart TD
    A["T28 感測封包"] --> O["Observer"]
    B["T29 已存資料"] --> T["TimedObserver"]
    O --> R["runtime · 每趟獨立狀態"]
    T --> R
    R -->|T28| D["FieldRoute 任務決策"]
    R -->|T29| L["回放時序統計"]
    D --> F["封存任務與感測紀錄"]
    P["仿真物理紀錄"] --> X["evaluation · 退出後讀取"]
    F --> X
    X --> S["感知與物理判定分列"]
```

箭頭表示資料用途。T29 採用 T28 的階段時刻，沒有重新飛行。感測更新用 [Perception](runtime/fusion.py)，不需要啟動原生程序或匯入物理評分。既有 [estimate](estimate.py) 和 [flight_eval](flight_eval.py) 命令保留。改幾何或辨識演算法時回到 Tracking。新增實驗不要從離線評分讀狀態。
