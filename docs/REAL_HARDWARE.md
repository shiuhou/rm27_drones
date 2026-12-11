# Real-aircraft configuration and hardware evidence

2026-12-03 10:27 America/New_York current camera: user-selected Frank-S V1 AR0234, CAM0, drawing 22-pin/two data lanes/1920×1080; user-reported HFOV112°/DFOV120° are not calibrated intrinsics. The matching-BSP driver and diagnostic boot have been built and deployed with readback, but actual chip ID, monochrome/color revision, external electrical interface and frames remain unqualified. See [AR0234 build/deployment evidence](notes/openvins_camera_selection.md). Earlier OS04A10 selection/results are historical.

## Current direction and configuration identities

As of 2026-11-11, RK3576 is the only active RM27 onboard platform; M3C is no
longer in use for the project. The user PDF specifies RK3576 BTB (reported 4 GB /
32 GB) and forward/downward cameras as the intended configuration. Existing
RK3576 monitor acceptance does not qualify the complete onboard sensor chain or aircraft. Carrier, camera sensor/mode/synchronization, independent IMU, flight
MCU, power/thermal budget, total mass and dynamics need separate verification.
The former MicoAir AIO is not the planned new controller; PX4 remains the selected
software direction. The machine-readable real_hardware.json and the 150 g table
below describe the historical inventory, not an assertion that new hardware is deployed.

**Current mass clarification (user confirmed 2026-11-18): 142 g including wires
and screws, with COM taken from ASM2.** The earlier 132.6 g identification input
and 150 g Ver2 inventory retain their own source identities. Do not mix their
parameters or claim that all three configurations have the same calibration.
The [aircraft-model catalog](../data/aircraft_models/quad-132p6g/README.md)
records the correction and the historical directory name.

**User update recorded 2026-11-29 (America/New_York):** basic filter/PID tuning
and manual flight, including optical-flow-assisted flight, are reported stable;
the RK3576 core board has arrived. Accept this as the user's current flight
baseline. This discussion did not independently inspect flight logs or hardware.
The received board/carrier revision, installed firmware/parameter identity,
camera/IMU completeness and whether the demonstrated flight includes the final
onboard payload remain unspecified. If installation changes mass, COM, power
or vibration, check the affected flight behavior with that configuration before
autonomous flight; do not require repeating the whole tuning process without
evidence of a regression. Core-board receipt does not qualify the final sensor
chain or transfer earlier development-board acceptance to this unit.

**Intake clarification recorded 2026-11-30 (Asia/Shanghai):** the user reports
the physical board has arrived and has not been powered. The supplied V0
schematic and two PCB CAD screenshots are reviewed below; they do not identify
the actual fitted components, core revision or assembly quality. First power-on
remains pending the matching core specification and power/BOM checks.

The RK3576 development board has already supported the named P0/P1 monitor and
ARM64 dataset-replay checks in the [Onboard ROADMAP](../onboard/.agents/docs/ROADMAP.md).
The complete final carrier/sensor installation remains unqualified. Front
OS04A10 and downward OV9281 are candidate directions, with camera/IMU timing,
calibration and mounting still requiring evidence.

Historical inventory: hardware configuration recorded on 2026-09-12; firmware selection updated
by the user on 2026-10-10 to **PX4 v1.17.0**. Installed build, parameters, sensor
ports and orientations require matching original PX4 ULogs (`.ulg`), parameter
exports and physical-installation evidence. ULogs and a separate parameter table
have since been received; receipt alone does not qualify the current installation. The
machine-readable counterpart is [`configs/real_hardware.json`](../configs/real_hardware.json).
Aircraft update on 2026-10-13: the user supplied Ver2 CAD and reported **150 g
including battery**. CAD structure and the new simulation model are documented
in [CAD_DRONE_V2.md](CAD_DRONE_V2.md) and [DRONE_V2_SIMULATION.md](DRONE_V2_SIMULATION.md).

## M3C and MaixCAM2 shared board references

These files are retained as historical references, not current RM27 hardware inputs.

User-supplied schematics and mechanical/CAD references are catalogued in
[the shared board index](../data/shared_m3c_board/README.md), with original filenames,
byte sizes and SHA-256 in `data/shared_m3c_board/manifest.json`. The canonical local
collection is `data/hardware/maixcam2_m3cboard/`; ten local checkouts expose
it at `data/shared_m3c_board/`. Raw files are local inputs excluded from Git.

The filenames distinguish `SCH_M3C_378C.pdf`, `SCH_MaixCam2_379C.pdf`, matching
378C/379C 3D folders, and a separate `MaixCAM2_3.0.step`; `BL-M8800DS2.pdf` is an
additional supplied reference. Use the matching source for carrier pinout, wiring
or geometry review. Filename/revision labels alone do not establish which board is
installed or confirm IMU bus/DRDY, camera timing, mass or mechanical fit. M3C and
MaixCAM2 variants remain separate from the RK3576 references below.

The original `/home/shiuhou/Projects/Maixcam2_m3cboard/` entry remains a relative
link to the raw directory. On 2026-11-03, all ten source files were hash-verified
after relocation and read through every checkout alias. This is reference-file
integrity/access verification; hardware qualification is unchanged.

## RK3576 vendor references (DDR5 only)

The user requested DDR5-only reference selection. Local vendor files are under
`RK3576/` at the integration repository root; they are currently untracked and
are not available merely by cloning the GitHub repositories. For board-specific
work, use `RK3576/01_硬件手册/硬件手册_新版（LPDDR5_CV00)/`:

- `01_产品规格书/`: core-board and evaluation-board specifications.
- `02_产品硬件说明书/`: hardware design guide.
- `03_核心板资料/`: core-board dimensions and connector pin table.
- `04_底板资料/`: MV12 schematic, dimensions and pin table.

Vendor revision mapping comes from
`RK3576/01_硬件手册/README (用户设计底板前先看此说明）.txt`:
LPDDR5 CV00 pairs with MV12; LPDDR4 CV02 pairs with MV01, and their connector
pinouts differ. Do not substitute LPDDR4 documents. This is a documentation
selection, not verification of the actual purchased/installed board revision.
Generic material in `RK3576/03_文档教程/` requires separate board/SDK-version
matching before use. The full manuals and hardware/data chain have not been
qualified by this documentation update.

Each component's `AGENTS.md` points here for relevant hardware/deployment tasks.
Standalone clones must obtain the references separately and report missing
inputs; do not copy the raw collection into every component or infer dimensions,
pin assignments, power limits or sensor support without the matching evidence.

## RK3576 V0 carrier intake (2026-11-30)

Evidence status: document review only; physical board received/unpowered is a
user report. All six schematic pages and both PCB CAD screenshots were visually
reviewed. The screenshots are design views, not photographs of the assembled
board. Byte-for-byte copies are now stored in
[`data/hardware/rk3576_carrier_v0/`](../data/hardware/rk3576_carrier_v0/README.md),
with an original-source, size and SHA-256 manifest; the supplied attachments
remain unchanged. Raw payloads are local inputs excluded from Git clones.
On 2026-11-30 (America/New_York), the user requested storage first and deferred
resolution of the discrepancies below. They do not block this file intake.

| Supplied source | SHA-256 |
|---|---|
| `SCH_V0_2026-11-19.pdf`, six pages | `34b05bdf2384efbba77e5db1a4080ca087121a70714c7e27406a3e1942638af4` |
| `20261129-225257.jpeg`, PCB CAD view | `7472ec6b4c8db4b3751039fd0c2f21ffe3ef0dbd02ddfad101e86e22dd95a442` |
| `20261129-225247.jpeg`, PCB CAD view | `3919cffa430e1da54f947707d98af8e0bdbef59488eda79a9f194cf1c04358b3` |

### Intended hardware shown in the schematic

| Sheet | Drawing evidence | Bring-up implication and unresolved evidence |
|---|---|---|
| 1, core | Title identifies **YR7635 / RK3576**. J4 is the core specification's J3; its pins 36–41 carry `+5V_CORE`. Other `CORE_*` rails are supplied by the core. | Actual core model/revision and its matching specification are missing. The stored LPDDR5 CV00/MV12 references do not establish YR7635 compatibility. Do not merge core rails with `+3V3_EXT`. The drawing itself flags a USB TX2 polarity discrepancy with an unavailable core document; resolve against that source. |
| 2, USB-C | Self-powered device design; `USB_VBUS` goes to detection, not `VIN_EXT` or `+5V_CORE`. | USB-C alone is not the board power input in this drawing. USB networking, recovery and console support depend on the actual BSP/configuration. |
| 3, cameras | Two 22-pin, four-lane CSI-2 connectors: CAM0/CSI0/I2C8_M1 and CAM1/CSI3/I2C9_M1; external 3.3 V supply and I2C pullups. | Check the actual OS04A10 module, I/O voltages, FPC orientation/pin mapping, MCLK and BSP. A matching connector count does not establish compatibility. No explicit camera-to-IMU synchronization wire is shown. |
| 4, Wi-Fi | BL-M8800DS2 via SDMMC1_M1; Bluetooth unused. | Module fitment, driver/firmware and RF layout are unverified; do not assume an initial SSH route. |
| 5, IMU | U501 **ICM-45686**, SPI3_M0 (SCK GPIO3_A0, MOSI GPIO3_A1, MISO GPIO3_A2, CS0 GPIO3_A3); INT1 to GPIO2_D7. VDD/VDDIO use `+3V3_EXT`. Pin 9 INT2/FSYNC/CLKIN is NC. | This identifies the intended IMU, not the fitted part or a working raw-data producer. Verify identity, driver, FIFO/sample timestamps, interrupt configuration and axes. INT1 wiring alone does not prove timing; missing FSYNC wiring does not by itself rule out VIO. |
| 5, UART | UART6_M0 on J501: 1=`+3V3_EXT`, 2=GND, 3=core TX, 4=core RX. | Confirm the physical pin orientation, I/O level and BSP console assignment. UART6 is not established as the boot console; pin 1 is not USB 5 V. |
| 6, power | CN2 pins 1/2=GND, 3/4=`VIN_EXT` in the drawing. TPS566238P supplies nominal 5 V; TPS62903 supplies nominal 3.3 V. | The stated 5–8.4 V input range and 5.5 A power-stage target are design claims, not measured board limits or first-power settings. Confirm actual connector orientation and populated parts. |

### rk1 IMU connection inventory — 2026-12-02

Read-only inspection on V0, boot `1ba7f65f-b9bb-47d8-bb10-b3c8f77af871`,
confirmed kernel 6.1.141 and full boot hash
`339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd`.
In this inventory the schematic ICM-45686 had **not** been identified on the bus;
the later bounded probe/capture below supersedes that identity status. SPI3
(`/spi@2ad20000`) is disabled with no sensor child; Linux has no SPI masters,
SPI devices or spidev nodes in this configuration.

| Schematic IMU signal | Pin | Observed pinmux owner |
|---|---|---|
| SCK | GPIO3_A0 | UART3, `2ad60000.serial` |
| MOSI | GPIO3_A1 | UART3, `2ad60000.serial` |
| MISO | GPIO3_A2 | CAN1, `2ac10000.can` |
| CS0 | GPIO3_A3 | CAN1, `2ac10000.can` |
| INT1 | GPIO2_D7 | Unclaimed |

UART3 and CAN1 are enabled and bound. ttyS3 has no reader and its getty is
inactive in this snapshot; CAN1 appears as Linux `can0`, DOWN/STOPPED. Those
states do not release pinmux or prove the peripherals are physically unused.
SPI3's default pinctrl also requests **CS1 on GPIO2_D7**, conflicting with the
schematic IMU INT1. A later configuration must use CS0 only and preserve INT1;
simply enabling SPI3 with its defaults is insufficient.

Rockchip SPI, spidev and IIO support are built in, but no ICM/INV SPI driver
or matching IMU module was found; the available ST LSM6DSX driver does not
establish ICM-45686 support. The sole IIO device is `2ae00000.adc`, not an IMU.
Inventory is complete; chip identity is NOT_READ and raw sampling is BLOCKED
by bus/pinmux/driver integration. This does not diagnose a failed physical IMU.
No register access, driver load, DT/boot write, reboot or FC access occurred.

Evidence: ignored `artifacts/rk1-imu-inventory/summary.json`, the original
421,491-byte inventory JSON (SHA256
`e2d801f8b8966743283a36bd7b69919afa15b94ac323e7683a7183eeda9fec8e`),
its live DTB and `pin-owners-followup.json`; hashes are listed in the summary.
The live FDT includes bootloader fixups and has a different hash from the
on-disk DTB; the three relevant SPI3/UART3/CAN1 nodes match the saved baseline.
Camera work is paused. This new boot has no temporary camera PM fix module;
the preceding boot's successful PM tests remain historical evidence.

### rk1 actual ICM-45686 identity and raw diagnostic — 2026-12-03 Asia/Shanghai

On V0 boot `83fae532-a45c-4edf-9e00-e482d3ca0c65`, the unchanged full boot hash
was `339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd`.
Three GPIO-CDEV WHO_AM_I reads and three temporary kernel GPIO-SPI reads
returned **0xE9**, identifying the fitted ICM-45686 on the schematic CS0 wiring.
UART3 had no consumer/getty and CAN1 was DOWN; only their drivers were
unbound temporarily, then rebound. INT1 GPIO2_D7/CS1 and FC UART6 were untouched.

A pinned official TDK driver with a real Linux spidev HAL acquired **989 FIFO
packets / 15,824 bytes in a bounded 5-second window** at requested 200Hz,
±4g / ±2000deg/s, low-noise mode, ODR/4 filtering, normal 16-byte packets.
Register readback and SPI→FIFO→CSV consistency passed. The 15 startup packets
were preserved and excluded from the 974 valid SI exports. There were no
post-startup invalid values, anomalous tick intervals or observed FIFO-full
status events. All packet headers were 0x68; tick increments 312/313 and four
counter decreases were consistent with wrapping. Sensor shutdown, temporary
controller removal and exact pinmux restoration passed.

The **host delivery rate was 197.9215538Hz**, despite nominal device tick cadence
of 200Hz. A receipt fit gave 1.010567 host seconds per nominal device second;
this is not a qualified oscillator drift or sample→host mapping. The nominal
16µs tick conversion retains CODE_SUPPORTED evidence and the existing VIO
validator reports clock_qualified=false. Hardware sample loss/clipping remain
unknown without appropriate counters/flags. Mean specific-force magnitude was
9.78802995m/s²; no operator-confirmed stationarity, bias/noise calibration,
physical axis test, body transform or Camera–IMU timing is established.

Evidence: `artifacts/rk1-noncamera/{imu-id-83fae532,kernel-spi-id-83fae532,fifo-smoke-83fae532}.json`,
raw `fifo-smoke-83fae532/`, and `fifo-smoke-audit/{summary,vio-contract-audit}.json`.
Sources/build/reproduction and limitations are in the
[carrier README](../deploy/rk3576/carrier_v0/README.md#icm-45686-有界診斷).
Native SPI3 remains disabled; this is a reversible debug adapter, not persistent
BSP integration. The prototype wrapper's unused requested_half_period_us=10
field is inherited metadata; kernel SPI requested 1MHz, actual SCK was not measured.
A bounded 30-second/400Hz follow-up and the new provenance-aware wrapper are
prepared but NOT_RUN on hardware: subsequent SSH attempts timed out before login.
Camera work is paused by the user; no camera/boot/DT/FC change or reboot occurred.

### Power review notes and disposition

1. **Core/carrier identity and supply path.** Obtain the fitted core model/revision
   and matching BTB pin table. The drawing estimates six J4 power contacts at
   0.3 A/contact (1.8 A arithmetic sum); that is not an independently verified
   connector rating or a qualified current path. Regulator capability does not
   establish connector, trace or thermal capacity.
2. **5 V output capacitors, sheet 6.** The note requires C605–C607 as three
   47 µF capacitors, but the circuit labels C1/C2/C3 as three 10 µF capacitors.
   TI's TPS566238 datasheet, SLUSDQ7B p.16, Table 7-2, recommends **44–220 µF
   effective output capacitance**, including DC-bias effects, for the listed
   5 V application. The three drawn parts total only 30 µF nominal before
   derating. This preserves the earlier drawing review, not an observed failure.
   **Disposition, 2026-11-30 (America/New_York):** the user relayed the hardware
   team's response, “电容不用管” (no action needed on the capacitors). Remove this
   item from the assistant's open actions and power-on blockers; no further
   capacitor investigation or replacement is planned. This is a reported hardware
   decision, not a new measurement or verification of the fitted capacitance.
3. **3.3 V enable, sheet 6.** U602.EN is wired to `CORE_3V3_S3`; the footer says
   `CORE_3V3_S0`. Resolve the intended rail and actual startup/shutdown sequence
   against the core specification and PCB netlist. For a carrier-only test, define
   EN's state before powering: TPS62903 §7.3.5 requires a terminated EN, with an
   internal pulldown active only while disabled. Do not assume a disconnected
   core provides a valid enable signal or jumper independent supply rails.

Two settings were checked against TI rather than reported as defects:
TPS566238 EN may float to enable the converter (§6.4.3, p.14);
TPS62903 MODE=26.1 kΩ selects VSET operation (Table 7-1, p.10), and an open
FB/VSET selects 3.3 V (Table 7-2, p.11). These component settings do not validate
the assembled regulators, layout or load transients.

Official sources: [TPS566238 datasheet](https://www.ti.com/lit/ds/symlink/tps566238.pdf)
and [TPS62903 datasheet](https://www.ti.com/lit/ds/symlink/tps62903.pdf).
Reviewed local copies and page renders are under
`artifacts/rk3576-sensor-bringup/sch-v0-20261119-review/`.

First-power preparation proceeds from assembly/BOM/pinout checks and unpowered
rail/ground measurements, to a carrier-only supply check with defined enable
states, then the matched core, then individual peripherals. Select input and
current-limit settings only after confirming the fitted hardware, expected
startup load and available instruments. Save meter readings and, when available,
startup/ripple traces; a DC reading alone does not qualify supply transients.
The specific core revision, available multimeter/current-limited supply/scope,
assembly photographs and final BOM remain missing. There are no new board
measurements, boot logs, synchronized recordings or VIO results from this review.

## Historical Ver2 aircraft inventory (150 g, 2026-10-13)

| Item | Recorded information | Evidence status |
|---|---|---|
| Ready-to-fly mass | 150 g including battery | User reported 2026-10-13 |
| Envelope | approximately 114 × 114 × 45 mm | Ver2 CAD plus user-requested top core board; physical envelope not independently measured |
| Motors | 1103 9600KV | User reported |
| Propellers | 2 inch | User reported; model/blade count pending |
| Battery | 2S, 520 mAh, 95C label | User reported 2026-10-31; brand/model and measured voltage unknown; discharge capability not measured |
| Flight controller | MicoAir743v2-AIO-35A | User reported |
| Firmware | PX4 v1.17.0 | User selected on 2026-10-10; installed build verification pending |
| Flow/range sensor | MTF-02P | User confirmed |
| GNSS/compass | M10G-5883 retained as historical inventory; neither GNSS nor compass is used | User correction 2026-10-31; physical installation and firmware settings not verified |

These recorded values superseded earlier candidates for that Ver2 configuration.
The later 142 g mass clarification is recorded above; it does not independently
verify every motor, propeller or installation detail for a new assembly.

## Flight controller

The manufacturer's current manual identifies an STM32H743VIH6 MCU, BMI088 and
BMI270 IMUs, SPL06 barometer, microSD logging and an integrated four-channel
35 A Bluejay ESC. The selected real-aircraft firmware is PX4 v1.17.0; its exact
board target and installed build remain to be verified. The manufacturer
manual's `MicoAir743v2` target describes ArduPilot and does not identify the
PX4 target. The manufacturer specifies a 45° physical installation for
the AIO, but the aircraft's actual orientation parameter must be read from its
parameter set before interpreting body axes. Do not infer it from the board
manual alone.

Official source:
[MicoAir743v2-AIO-35A manual](https://micoair.cn/zh/docs/flight-controller/micoair743-aio-series/micoair743v2-aio-35a-manual).

## Optical flow and rangefinder

The selected sensor is **MTF-02P**. MTF-02 and MTF-02P combine downward optical flow and ranging over a 3.3 V LVTTL
UART, nominally at 115200 baud and 50 Hz. Manufacturer specifications relevant
to modeling are:

| Property | MTF-02 | MTF-02P |
|---|---:|---:|
| Nominal range at stated reflectivity/light | 0.02–2.5 m | 0.02–6 m |
| Range field of view | 20° | 2° |
| Mass | 1.0 g | 1.5 g |
| Minimum optical-flow distance | 8 cm | 8 cm |
| Optical-flow field of view | 42° | 42° |
| Nominal data rate | 50 Hz | 50 Hz |

The manual quotes 2 cm ranging accuracy from 0.02–2 m under its stated target
reflectivity, and optical-flow operation above 60 lux. Those are manufacturer
conditions, not measured aircraft performance. Sensor orientation, surface
texture, lighting and vibration must accompany log analysis.

Official source:
[MTF-02/02P manual](https://micoair.cn/zh/docs/sensors/sensors/mtf-02-02p-sensors).

## GPS and compass

The M10G-5883 uses a u-blox M10/m10050 receiver and QMC5883L compass. The
manufacturer lists 5 Hz navigation, NMEA/UBX, a 20 × 20 × 8 mm package and
7 g mass. On 2026-10-31 the user clarified that the compass is not used either.
Neither GNSS nor compass is part of the intended navigation solution. Preserve
this module as historical inventory; its physical removal and actual firmware
settings have not been verified. Current mission/navigation design must not
depend on GNSS position/velocity or compass heading. Historical logs and frozen
baselines retain their original sensor configuration and evidence scope.

Official source:
[MicoAir GPS module manual](https://micoair.cn/zh/docs/gps-rtk/gps).

## Relationship to simulation and identification

The current shared simulation baseline is **ASM2 v1.0.0, 142 g**; the PC FF1
optical-flow/range profile uses its registered 1 ms free-flight timestep.
Historical Ver2 dock builds retain the reported 150 g model in
`configs/scene_v2.json`, and 180 g root experiments retain their own identities.
The following remain estimates or separately fitted candidates rather than a
fully calibrated real-aircraft model:

- inertia tensor;
- maximum thrust and thrust curve;
- motor/ESC response time;
- yaw torque per unit thrust;
- aerodynamic drag and ground/guard effects;
- IMU noise, bias, vibration and timing;
- barometer, optical-flow and rangefinder error models;
- controller gains suitable for the real aircraft.

The simulation's millimetre dock return uses MuJoCo truth in its outer guidance
loop. It is not evidence of MTF, GPS, vision or real-aircraft landing accuracy.
The frozen G1 and legacy dock flight gates use ArduPilot SITL. The later
ASM2/PX4 optical-flow/range FF1 mission has a separate recorded PC success;
neither result establishes real-flight performance.
Never write `configs/micro_hover.parm` directly to the real flight controller.

## Received flight evidence and remaining intake gaps

PX4 ULogs, the `1031.param` table and sysid.tools exports are already catalogued
in [the flight-log intake](../data/flight_logs/README.md). The current 142 g
`1115_2.ulg` batch has completed exploratory identification and held-out replay,
with attitude reproduction still FAIL and the unchanged 25 ms acceleration-data
gate BLOCKED. The software quality check and the existing original inputs remain
usable; they do not establish a validated model.

Keep every received `.ulg` byte-for-byte unchanged. Retain historical ArduPilot
`.BIN` files as separate read-only evidence. Record hashes and associate each
flight with its own configuration. Remaining companion evidence includes:

- complete PX4 parameter export;
- PX4 version, build hash and board target;
- per-log takeoff configuration, component masses and COM source, including the 142 g correction;
- battery cell count/capacity and propeller model/blade count;
- sensor port and physical orientation;
- flight mode, indoor/outdoor setting, floor surface and lighting;
- short description of each maneuver and any synchronized video.

Initial analysis will inspect IMU clipping/noise/vibration, attitude target and
response, motor output, hover throttle, battery voltage/current, estimator
innovations, range height and flow quality/velocity. GNSS or compass messages,
if present in historical logs, remain diagnostic evidence; neither is an
intended navigation dependency.
One log may constrain several model parameters, but it cannot uniquely identify
every thrust, inertia, drag and latency term. Results must label direct
measurements separately from fitted or unresolved values.

The local intake convention is documented in
[`data/flight_logs/README.md`](../data/flight_logs/README.md). Raw data belongs under the
Git-ignored `data/flight_logs/data/`; analysis artifacts belong under `artifacts/`.

## Historical material

[`docs/archive/chatgptre.md`](archive/chatgptre.md) is a conversation archive from an earlier
agent and may contain obsolete hardware candidates, plans and completion claims.
Use it only to locate ideas or possible sources. The evidence order is defined
in the root [`AGENTS.md`](../AGENTS.md); current user statements, raw data and
primary sources take priority.

## Historical M3C onboard-vision selection

Historical selection: **Sipeed M3C 自研視覺核心板 + OS04A10**.
This selection was retired on 2026-11-11 and does not specify an RK3576 camera.
Exact board revision, lens, camera calibration, mounting transform, actual frame
rate, capture-to-control latency and flight-controller transport remain unknown.
Do not substitute the OS04D10 reference configuration for this selected sensor.

Development reference: https://github.com/blademaster679/maixcam2_dart .
Local checkout inspected at `f4c153ff7a8f367c7bd6c470e01719d33b359647`.
Its README uses OS04A10 full-field 1344×760@180fps as the development main
mode. Capture rate is distinct from detection/control rate; actual M3C
performance and calibration remain unverified. OS04D10 is historical reference,
not the selected hardware.

The historical candidate interface was `TargetEstimate` JSON v2, carrying timestamps,
measurement age, tracking state, predicted/measured status, `safe_for_control`,
marker/armor observations, camera-frame line of sight and optional pose.
A future adapter must validate freshness and frame conventions and respect
`safe_for_control`; green-marker detection alone does not establish armor
position, metric range or valid flight guidance. UART/CAN integration remains
listed as future work in that historical README. Current Linux Tracking and
Onboard use their own documented adapters; the separate PC visual-heading
experiment is recorded in the Onboard ROADMAP. It does not qualify real
vision-to-PX4 control or turn the historical M3C stack into an active dependency.

## Separately supplied parameter table (2026-10-31)

The original `1031.param` is retained locally at
`data/flight_logs/data/2026-10-31_parameter-intake/1031.param` (ignored raw evidence).
Its SHA-256 is `55033df048b9a8c38305c82faa70d48ff6a82ee611f9eb28f2b0b9f6bb074219`; it contains 961 unique name/value entries.
This is the separately supplied table recorded in `configs/real_hardware.json`, not independent proof of export
completeness, exact firmware build or current device state.

The user reports a **2S 520 mAh 95C** battery. The export records
`BAT1_N_CELLS=2`, but **`BAT1_CAPACITY=470`**. Retain both facts; the capacity
setting is intentional: the user confirmed a conservative capacity budget of
approximately 90% of the 520 mAh label (90% is 468 mAh; configured as 470 mAh).
This is not a configuration error or a measurement of usable capacity. No
parameter was edited or written to hardware. 95C is a reported rating, not
measured current capability.

Other raw values include `EKF2_GPS_CTRL=0`, `EKF2_MAG_TYPE=5`,
`GPS_1_CONFIG=0`, `GPS_2_CONFIG=0`, `SYS_HAS_GPS=0` and `SENS_BOARD_ROT=0`.
They are recorded as exported values; the table alone does not verify physical
mounting, sensor behavior or firmware identity. The user's intended navigation
continues to exclude GNSS and compass. Full provenance and selected values are
in `configs/real_hardware.json`; historical intake requirements above retain
their context, while this section records the newly received evidence.
