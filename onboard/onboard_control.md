# RK3576 光流控制与首飞流程

本文记录 RM27 当前使用 RK3576、飞控光流与测距的地面验证流程。OS04A10 和 RK3576 ICM-45686 暂不参与这条路径。本文中的“自动任务”是后续阶段，当前 `onboard/` 的板端验收仍以 monitor-only 为边界；任何真实解锁、起飞、降落或 MAVLink setpoint 发送，都需要单独的明确授权和现场安全流程。


[任務設計、指令、即時狀態與資料位置](MISSIONS.md)

## 光流任務索引

| 用途 | 程式 | 設定或驗證 |
|---|---|---|
| 原地起降與懸停 | [simple_hover.py](python/simple_hover.py) | [ground_flow_hover.json](../configs/rk3576/ground_flow_hover.json) |
| 起飛、直線前進與降落 | [同一任務程式](python/simple_hover.py) | [forward_hover.json](../configs/rk3576/forward_hover.json) |
| 靜態光流與融合觀測 | [flow_static.py](python/flow_static.py) | 比對測距、品質與融合時間戳 |
| 任務狀態機回歸測試 | [test_simple_hover.py](../tests/onboard/test_simple_hover.py) | mock MAVLink |

## 当前链路

```text
飞控光流 + 测距
        │
        ├─ 飞控 EKF2 / 本地位置估计
        │
        └─ 飞控 GPS1（USART3）/ MAV1
             │ 921600 8N1
             │
        rk1 UART6 (/dev/ttyS6)
```

实际串口线序：

```text
rk1 UART6_TX → 飞控 GPS1（USART3）RX
rk1 UART6_RX ← 飞控 GPS1（USART3）TX
GND          ↔ GND
```

接收器和光流使用飞控自己的接口：接收器为 UART1／UART6，光流为 UART4。不要把这些设备与 rk1 的 UART6 混接。串口是 3.3 V TTL，不能接 RS-232 电平；TX 与 RX 必须交叉。

## 1. 上电前检查

确认飞控、rk1、光流、测距和遥控器安装牢固。螺旋桨拆下进行首次软件检查。遥控器保持在手边，并准备一个独立的 Kill／急停开关。

遥控器至少配置三段飞行模式开关：

```text
位置 1：STABILIZED
位置 2：ALTITUDE
位置 3：POSITION
```

实际通道号必须在 MicoConfigurator 的遥控器页面通过移动开关确认，不能凭通道编号猜测。另设独立 Kill／急停开关。自动任务开关可以后续加入，第一次测试先用地面端 receive-only 检查。

## 2. 飞控端确认

用 USB 连接飞控，在 MicoConfigurator 的“消息 → 终端”打开 NSH，逐条执行：

```text
ver hw
param show MAV_1_CONFIG
param show MAV_1_MODE
param show SER_GPS1_BAUD
mavlink status
```

目标值：

```text
MAV_1_CONFIG = 201
MAV_1_MODE   = 2
SER_GPS1_BAUD = 921600
```

`mavlink status` 应显示 MAV1 使用 `/dev/ttyS2 @921600`。飞控端不应把 `/dev/ttyS3` 的其他设备流量误认为 rk1；来源必须用拔插对照或 rk1 的实际串口进程确认。

## 3. rk1 串口确认

```bash
ssh rk1
ls -l /dev/ttyS6
sudo fuser -v /dev/ttyS6
sudo stty -F /dev/ttyS6 921600 cs8 -cstopb -parenb -ixon -ixoff -crtscts -raw
```

先做 10 秒原始读取，不能发控制命令：

```bash
sudo timeout 10 dd if=/dev/ttyS6 bs=1 status=none 2>/dev/null | hexdump -C
```

## 4. 部署 onboard receive-only 检查

仓库已有 MAVLink 实现，不需要刷入飞控固件：

```text
onboard/python/first_flight.py
onboard/python/first_flight_mavlink.py
onboard/python/telemetry.py
```

它们在 rk1 上是 Python 程序，通过 `/dev/ttyS6` 访问飞控。程序配置示例：

```json
{
  "transport": "serial",
  "device": "/dev/ttyS6",
  "baud": 921600,
  "system": 1,
  "component": 1,
  "reconnect_s": 0.5
}
```

当前已验证的临时部署目录是 `/var/tmp/rm27-onboard/`。receive-only 检查命令：

```bash
PYTHONPATH=/var/tmp/rm27-onboard/pymavlink:/var/tmp/rm27-onboard/python \
python3 /var/tmp/rm27-onboard/python/first_flight.py check \
  --config /var/tmp/rm27-onboard/config.json \
  --seconds 10
```

`check` 不发送 heartbeat、参数、模式、解锁或 setpoint。它只报告接收到的状态；如果 `received=0`，先修串口链路，不能进入飞行流程。

## 5. 光流地面资格

运行有界检查并保存输出：

```bash
PYTHONPATH=/var/tmp/rm27-onboard/pymavlink \
python3 /var/tmp/rm27-onboard/flow_check.py
```

检查以下消息持续更新：

```text
OPTICAL_FLOW_RAD
DISTANCE_SENSOR
ATTITUDE
LOCAL_POSITION_NED
ESTIMATOR_STATUS
SYS_STATUS
```

静止时应满足：光流 quality 稳定大于 0，测距在有效范围内，水平／垂直速度接近 0，估计器状态没有失效，通信错误为 0。当前一次 15 秒记录已经看到 32 个 `OPTICAL_FLOW_RAD`、32 个 `DISTANCE_SENSOR`、95 个 `LOCAL_POSITION_NED`，并保存为 [flow-check.json](../artifacts/rk1-flow-ground-20261206/flow-check.json)。这只是地面数据资格，不能替代飞行资格。

## 6. 真实自动任务前的人工接管流程

遥控器始终保持可用。正常接管顺序：

```text
AUTO → POSITION → ALTITUDE → STABILIZED
```

位置估计失效时直接切 `ALTITUDE`；高度控制也不可信时切 `STABILIZED`。确认姿态后手动降落并 disarm。Kill／急停只在无法通过模式切换恢复、或飞机已经威胁人员和设备时使用，因为它会停止电机并可能导致坠落。

## 7. 首次光流自动起降的建议阶段

首次真实任务只做：

```text
解锁 → 自动起飞 0.5–1.0 m → 原地悬停 3–5 s → 自动降落 → disarm
```

不要把“前进 3 m”、视觉任务或高速运动放入第一次测试。建议阶段：

1. 无桨检查所有软件、遥控器模式和 Kill 开关。
2. 有桨但固定／系留，验证模式切换和降落路径。
3. 开阔、无人、低高度完成原地起飞—悬停—降落。
4. 保存飞控日志、参数导出、rk1 接收记录和环境描述。

当前仓库的 `first_flight_mavlink.py` 是任务候选入口，不是已经批准的真机自动飞行服务。`configs/rk3576/first_flight.json` 默认 `execution_enabled:false`、`link:null`，因此不会意外执行真实任务。光流首飞使用以已配置地面参考计算的近地过渡准入：低于 `0.15 m` 时要求 起飞前已着地且三轴速度模长在配置容许值内、`POS_HORIZ_REL`、新鲜、为正且在传感器声明量程内的测距；贴地 2 cm 可满足测距条件，光流适用下限仍为 8 cm；在 `0.15 m` 边界及以上必须有 `PRED_POS_HORIZ_REL`。已持有控制权时任一条件失效会立即停止位置输出并进入 `ABORT_LAND`；预检阶段只拒绝启动。执行入口同时强制要求 battery limit、ground reference、921600 端点及显式飞控 identity admission，未知现场值保持未配置，不能由 check 自动学习。只有在光流地面资格、遥控器接管、飞控 failsafe 和现场安全条件全部独立通过后，才可建立专门的真机配置并执行。

## 当前已验证与限制

已验证：

- rk1 与飞控双向 MAVLink，115200 8N1。
- 飞控收到 rk1 `sysid=255, compid=191` heartbeat。
- rk1 能解析飞控 heartbeat、姿态、光流、测距、本地位置和估计器消息。
- 当前光流地面记录中通信错误为 0。

仍未验证：

- 真实自动起飞、悬停和降落。
- 飞控在目标场地的光流位置保持品质。
- 现场遥控器模式开关和 Kill 开关的实际通道行为。
- 任何 OS04A10、RK3576 IMU、VIO 或外部视觉定位链路。

