# YR7635／RK3576＋RM27 V0 載板：重做手冊

2026-12-05 Asia/Shanghai：Type-C PD FUSB302 已依載板圖修正至硬體 I²C6。候選由 V0 無相機 FIT 基線離線建立，保留 I²C5 上的 `hym8563@51`／`mfd-gpio@20`，設定 I²C6 M0（GPIO0_A2/A5、1.8 V）並保留 GPIO2_B7 中斷；DT/FIT/hash/警告核對 PASS。rk1 寫入前完整 boot 備份與 64 MiB 分割區核對 PASS；寫入候選後讀回 SHA256 `002afbe4c4cae198a840e654eafc5a9ad8c40169e5a33796824afbd5a2d0bf61`，重啟後 `6-0022` 綁 `typec_fusb302`、Type-C `port0` 路徑指向 `i2c-6`、Wi-Fi/SSH 恢復。此只證明 DT 路由與 kernel 綁定，尚未以外接裝置驗證 PD／USB 資料；候選與 live 證據見 `artifacts/rk3576-usb-access/typec-i2c6-candidate/`。

2026-12-04 America/New_York：依使用者明確要求恢復OS04A10測試。五個歷史IP有界TCP檢查僅10.4.138.70回SSH；嚴格host-key登入PASS。由無相機基線0df83ba8…5395恢復原四線CAM0 boot339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，核分區/備份/目標完整hash，寫入及全讀回PASS，正常重啟後boot8f71aa23-e542-4509-b228-807863b5ebe7、SSH及完整hash PASS。開機probe及一次8-0036定點probe均ID000000/ret-5，未綁定；不是過往ID530441狀態。test pattern與取圖NOT_RUN，不能套用固定subdev4（現為CSI接收器）。目前實體是否已換回OS04A10/CAM0待使用者確認；未再改lane/PM/供電/IMU/時間/飛控。證據 artifacts/rk1-os04a10-config/restore-test-pattern-20261204.json。板端保持此OS04A10測試boot；AR0234仍為產品相機選擇，本次僅依授權暫時回測歷史模組。

以下記錄限較早測試時點。

2026-12-03 America/New_York 冷啟動對照完成：相機保持接著，板端完全斷電後上電，仍使用V0無相機boot基線0df83ba8…5395。UART6登入PASS，boot5e3a7d3a-6622-4b05-9e80-e02587494274；AR0234 module/I²C節點不存在。mmc2在400/300/200/187.5kHz四次初始化均Timeout，無wlan/IP；SoC單次41.615°C。這排除只由AR0234 driver執行或軟重啟殘留造成，支持相機接入與載板共用電源/電氣/接觸互動，仍非直接量測根因。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{baseline-camera-attached-cold-uart.txt,baseline-camera-attached-cold-summary.json}。下一步停止反覆改driver，量測相機接入前後3.3V、I²C上拉與Wi-Fi供電/RESET；相機身份與影格仍NOT_RUN。

2026-12-03 America/New_York 相機接著/停用配置對照：使用者裝回相機後boot88743764…7616、AR0234候選fb9d1a7b…ef970再現無wlan/SDIO四次初始化逾時及sensor probe -110；第一個SDIO逾時4.681秒早於driver載入7.581秒。核對64MiB分區、原始基線備份0df83ba8…5395和現候選回退副本後，僅boot還原V0無相機基線，寫入/全分區讀回PASS。systemctl reboot後bootfff7356d-6f41-40a6-988d-4d850f937b42、基線hash一致，無ar0234 module/8-0010節點，但SDIO仍四次初始化逾時、無wlan；UART6可登入，SoC單次48.999°C。這是軟重啟對照，不能排除接相機後的電氣/鎖存狀態延續；相機保持接著的基線冷啟動仍NOT_RUN，尚不能宣告載板設計故障。當前板端停留無相機配置，driver及候選映像保留。下一步保持相機接著，實體完全斷電再上電，從UART6核SDIO；此後才決定硬體量測。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{camera-reattached-uart.txt,baseline-control-write-uart.txt,baseline-camera-attached-uart.txt,baseline-camera-attached-summary.json}。

以下均為較早測試時點，當前boot以上述無相機基線為準。

2026-12-03 America/New_York 拔相機對照：使用者回報已拔相機並重新上電；UART6登入PASS，boot4b08d4d9-4e9f-4229-ba34-6491b949a5fa，完整boot仍fb9d1a7b…ef970（與接相機失敗時相同）。SDIO兩functions枚舉、wlan0連RM27-carrier-HKUSTGZ，IP10.4.138.70/22、MAC14:0a:02:3c:89:30；嚴格host-key之ssh -B wlp5s0 rk1成功exit0，同boot ID，當次未匹配SDIO timeout/crash。SoC單次35.153°C，不是受控溫度對比。支持相機接入與故障相關，但一次拔除加重啟仍不能排除間歇性啟動問題，未定位共用電源/電氣根因。未改配置。相機ID與影格仍未成功；下一步先核CAM0模組供電與pinout/電平並量測，不盲改Wi-Fi driver。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{no-camera-wifi-uart.txt,no-camera-wifi-summary.json}。

目前感測工作（2026-12-03 America/New_York）：AR0234 CAM0 驅動候選已原生建置，
兩線 boot 配置已寫入／讀回驗證，重啟後 UART6 登入提示返回。最新UART6已登入，候選boot hash一致；驅動已載入且解析2 lanes，但啟動及一次定點probe皆I²C timeout/-110，尚未取得sensor ID或完成binding；
不能宣稱相機接入或取像通過。重現入口見下方 [AR0234 CAM0](#ar0234-cam0-候選建置)。
以下接入狀態均限各自測試時點。

2026-12-03 America/New_York 09:56 最新接入：更換V0載板後，rk1=10.4.138.70、MAC尾碼89:30，boot0df83ba8…5395；UART6與7/7次SSH在180秒閒置觀察通過，SDIO/command-crash錯誤匹配0。上一MAC89:1c載板曾發生SDIO錯誤與命令佇列崩潰，長時穩定與硬體根因尚未資格化。AR0234尚未部署。證據`artifacts/camera-reference-frank-v1/local-access/new-carrier-retry-summary.json`。以下較早BLOCKED/暫停敘述限其測試時點。

2026-12-03 America/New_York 09:27 V0基線實測PASS（本次啟動/聯網範圍）：UART6以linaro成功登入，bootfff9915d-5878-441f-a56e-7dd8f7069cb2，boot完整hash0df83ba8…5395與Wi-Fi基線一致；SDIO兩functions已枚舉，wlan0已連RM27-carrier-HKUSTGZ並取得10.4.176.93/22。ssh -B wlp5s0 rk1在既有嚴格host key驗證下成功exit0，boot ID與UART6一致；無需改HostName。MAC14:0a:02:3c:89:1c，不同於前一載板紀錄89:30，實體載板/模組對應需保留區分，不能將前後差異全部歸因boot還原。SoC單次45.307°C，未作相同條件電流/熱點/長時溫度比較。未測相機、IMU或飛控，未再重啟。證據 artifacts/camera-reference-frank-v1/v0-baseline-check-20261203T142745Z/{uart6.txt,summary.json}。下一步維持此基線，先準備AR0234兩data-lane適配和最小身份probe，不一次混改IMU/時間/estimator；UART6仍為登入口。

2026-12-03 America/New_York 09:20：依使用者「直接寫入」授權，原開發板USB Maskrom已實見；驗證RAM loader441e825b…dd25後載入RAM，GPT核boot LBA32768..163839/64MiB，僅write-partition boot恢復V0 Wi-Fi基礎映像0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395，write/reset均exit0。ADB Linux返回boot bcac4a36-fe54-44c7-bbbc-288a726a5acd，完整boot分區SHA256與目標一致，還原/原開發板啟動PASS；NM/SSH/UART6 active，單次SoC53.615°C，無wlan（此carrier DT停用原板PCIe Wi-Fi），V0實際啟動/SDIO/SSH及可比電流溫度尚NOT_RUN。使用者回報正常電流電壓，未提供數字/CV或CC，非實測電源資格。本次遵最新指示未先新取完整備份，已有與寫前整分區hash339a2273…ccadd一致的本機cam0-native.img供回退；既有資料/配置未另新備份。只恢復boot，未重寫U-Boot/GPT/rootfs、未移除IMU程式/原始資料；rootfs內舊相機診斷檔仍保留，不能稱整個系統乾淨重裝。AR0234未加入，OS04A10專用boot改動已退出。證據 artifacts/camera-reference-frank-v1/baseline-restore-20261203T142042Z/{linux-check.txt,write-receipt.json,runtime.dtb}。下一步正常關機後斷電換V0，以UART6查SDIO/當次IP，再驗SSH；不要先加相機。

較早感測工作（2026-12-03 Asia/Shanghai）：依使用者要求暫停相機，先做不依賴
相機的 IMU 工作。ICM-45686 身份及首段 raw FIFO 記錄已實測，見下方
[IMU 診斷入口](#icm-45686-有界診斷)。OS04A10 步驟保留為歷史。

這是 2026-12-01 成功配置的重現入口，服務後續多塊新核心板／載板。
原因、失敗對照及原始證據見 [調試筆記](../../../docs/notes/rk3576_carrier_wifi.md)。
使用者已決定 Type-C 由硬體組重畫，現階段板端調試使用 SSH；本流程不再把
Type-C 修復作為軟體工作的前置。新硬體改版需重新核對 SDIO、GPIO 及 SBU 用途。

## 1. 適用範圍與輸入

| 項目 | 這次已驗證的配置 |
|---|---|
| 核心／系統 | YR7635 RK3576，Debian 12 arm64，Linux 6.1.141 |
| 載板 | `SCH_V0_2026-11-19.pdf`，BL-M8800DS2，SDMMC1_M1 |
| 實際晶片 | SDIO C8A1:0082／0182，驅動辨識 AIC8800D80，rev 7／sub_id 2 |
| SDIO | 4 bit、控制器讀回 50 MHz／3.30 V；不是實體電壓量測 |
| 使能 | GPIO0_C5，由 mmc-pwrseq 的 active-low reset 控制；GPIO0_C6 為圖紙 wake，未驗證喚醒 |
| 接入 | 原開發板 USB ADB／UART0；載板 UART6 與 Wi-Fi／SSH |

[reference.json](reference.json) 保存成功映像、原始 boot、SDK、RAM loader 的
完整 SHA256 及 18 項 DT 屬性差異。**kernel 版本字串相同不足以證明 BSP 相同**。
離線 builder 只接受已驗證原始 boot 的完整 hash；不同原始映像會拒絕，不能刪掉
檢查硬套。它也不能自動判斷載板改版，接線仍須對照實際圖紙。

SDK 原始包已另存 [硬體資料區](../../../data/hardware/aic8800_sdio/README.md)，
不再只依賴聊天附件。YR7635 vendor ZIP 位於本機
`data/hardware/yr7635_rk3576/raw/YR7635-RK3576.zip`，不要拿其他 RK3576／LPDDR4
板的 loader、DT 或接腳資料替代。原始包、完整映像與大型日誌不隨 Git clone 提供。

## 2. 每塊新核心板先建身份與恢復通路

1. 記錄每塊核心／載板的標籤、revision、OS 來源、kernel、boot hash、MAC、序號。
   每塊使用不同的備份目錄；本次 IP、USB 序號及 SSH host key 不套用到新板。
   使用者指定核心板依序命名 rk1、rk2、rk3、rk4；當前 rk1 對應
   `linaro@10.4.138.70`（2026-12-03 America/New_York 09:56 實測，已更新本機別名），工作站入口 `ssh rk1`。
   舊地址為10.4.178.206；新地址此前已由板端DHCP日誌證實，但每次上電仍須核當前租約。
   原開發板恢復時曾為 10.4.148.215；IP 需當次核對。名稱固定跟隨實體核心，
   DHCP IP 改變只更新 HostName；其餘名稱待實板接入後建立，不能共用 rk1 的 host key。
2. 先在匹配的原開發板確認可進 Linux，用 ADB 或原廠 DEBUG 接入。
   本次 DEBUG 是 **UART0／1500000 8N1**；載板 UART6 不是早期 boot console。
3. 在 Linux 查 GPT／分區、備份該板完整原始 boot、運行 DT、kernel config，
   將備份傳到 PC，核對兩端完整 SHA256。不能只備份 DTB。
4. 若是未裝系統的新核心，先依其匹配的原廠 Debian 安裝方法建立 Linux 基線。
   本工具只生成 boot 配置，不是完整 Debian／rootfs 刷機器；這次沒有重刷 rootfs
   或重寫 U-Boot，不能從這份記錄捏造全新空白 eMMC 的已驗證安裝流程。

本次 boot 為 `/dev/mmcblk0p3`、64 MiB、LBA 32768～163839；下次先查實際 GPT。
在**已確認的 boot 裝置**上備份，例如：

```sh
lsblk -o PATH,SIZE,PARTLABEL,MOUNTPOINTS
sudo sfdisk --dump /dev/mmcblk0
# 僅在上述輸出確認本板 boot 確為此分區後：
sudo dd if=/dev/mmcblk0p3 of=/var/tmp/original-boot.img bs=4M status=progress
sudo sha256sum /dev/mmcblk0p3 /var/tmp/original-boot.img
```

沒有 sudo 時，使用已獲授權的 ADB root shell 執行對應命令。備份和部署前保留
原廠 DEBUG 及 Maskrom 恢復能力，避免再次只靠 UART6 的沉默猜啟動失敗。

## 3. AIC SDK 建置與安裝

SDK 解包後原驅動在 `SDIO/driver_fw/driver/aic8800/`，韌體在
`SDIO/driver_fw/fw/`。保留原始 SDK，在獨立副本套用本目錄的
[rk3576-cfg80211.patch](rk3576-cfg80211.patch)：

```sh
# 在全新的 aic8800 驅動副本內；將 patch 路徑換成實際絕對路徑。
patch -p1 --dry-run < /absolute/repo/deploy/rk3576/carrier_v0/rk3576-cfg80211.patch
patch -p1 < /absolute/repo/deploy/rk3576/carrier_v0/rk3576-cfg80211.patch
```

本 BSP 的 cfg80211 通知 API 是五參數；SDK 按 kernel 版本猜成六參數，首次編譯
因此失敗。patch 用顯式 `RM27_RK3576_CSA_NOTIFY_5ARGS` 選擇，並非所有 6.1 通用修正。
換 BSP 時先檢查實際 headers／Module.symvers 和 API。

本次在板端副本成功原生建置：

```sh
make KDIR=/usr/src/linux-headers-6.1-rockchip ARCH=arm64 \
  CONFIG_AIC8800_BTLPM_SUPPORT=n \
  CONFIG_AIC_FW_PATH=/lib/firmware/rm27-aic8800-sdio \
  KCFLAGS=-DRM27_RK3576_CSA_NOTIFY_5ARGS
```

沿用 SDK 預設 `CONFIG_PLATFORM_UBUNTU=y` 的 generic Linux 路徑；不要打開指向
RK3566 Android 私有目錄的 `CONFIG_PLATFORM_ROCKCHIP`。所需 headers 必須對應
**新板正在運行**的 kernel；不能只因 uname 相同就混用其他板的 `.ko`。

Wi-Fi-only 安裝兩個模組：

```sh
# 在板端的已建置 driver 根目錄執行：
test "$(uname -r)" = 6.1.141
sudo install -d /lib/modules/6.1.141/extra/rm27-aic8800
sudo install -m 644 aic8800_bsp/aic8800_bsp.ko \
  aic8800_fdrv/aic8800_fdrv.ko /lib/modules/6.1.141/extra/rm27-aic8800/
```

把 SDK `fw/` 各 variant 目錄的檔案按原 basename 平鋪至 staging，先核對同名檔案
內容一致；有異內容衝突就停止，不能靠複製順序覆蓋。這個 SDK 共 86 個不同檔名，
本機已驗證 staging 在 `artifacts/rk3576-usb-access/aic-sdk/firmware-flat/`，
也保留 `firmware-flat.tar.gz`。把已核對的 86 檔安裝至
`/lib/firmware/rm27-aic8800-sdio/` 後執行：

```sh
sudo /sbin/depmod -a 6.1.141
/sbin/modinfo aic8800_bsp
/sbin/modinfo aic8800_fdrv
```

若 staging 已不在，用以下命令從原 SDK 重建；將兩個絕對路徑換成實際值，
輸出目錄必須尚未存在。先完整檢查同名衝突，再產生輸出：

```sh
python3 - /absolute/sdk/SDIO/driver_fw/fw /absolute/new-firmware-flat <<'PY'
from pathlib import Path
import hashlib, shutil, sys
source, output = map(Path, sys.argv[1:])
files = {}
for item in sorted(source.rglob('*')):
    if not item.is_file():
        continue
    digest = hashlib.sha256(item.read_bytes()).hexdigest()
    if item.name in files and files[item.name][1] != digest:
        raise SystemExit('Different contents for basename: ' + item.name)
    files[item.name] = (item, digest)
if len(files) != 86:
    raise SystemExit('Unexpected SDK firmware inventory; review before use')
output.mkdir(parents=True, exist_ok=False)
for name, (item, digest) in files.items():
    shutil.copyfile(item, output / name)
print('86 firmware files prepared')
PY
```

SDK 會依真實晶片選韌體；此次為 `8800d80_u02`，不要先按模組商品名硬選 DC/DW。
本次 88 個模組／韌體安裝 hash 均與主機核對成功，原始清單在
`artifacts/rk3576-usb-access/aic-sdk/board-results/installed-manifest.json`。
模組別名能在 SDIO 出現時自動載入，無需另外加強制 modprobe 開機服務。
Vendor rootfs 缺 modules.order／modules.builtin metadata 的 depmod 警告另記錄，
不要捏造檔案來消除警告。

## 4. 準備 UART6 登入

在 Linux 為 `serial-getty@ttyS6` 建立下列 drop-in：
`/etc/systemd/system/serial-getty@ttyS6.service.d/override.conf`。

```ini
[Service]
ExecStart=
ExecStart=-/usr/sbin/agetty -L -8 --noclear 115200 %I vt100
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now serial-getty@ttyS6.service
systemctl is-active serial-getty@ttyS6.service
```

實體連線每次斷電後更改。V0 J501 pin1=3.3V、pin2=GND、pin3=TX、pin4=RX，
仍須看實板 pin1 方向；ST-Link V2.1 TX→板 RX、RX→板 TX、GND→GND，**不接 3.3V**。
115200 8N1／無流控。之後若把 UART6 改接 PX4，先處理 getty 的串口占用。

2026-12-02 rk1 已完成此角色切換。經 SSH 在飛控線路確認前停用：

```sh
sudo systemctl disable --now serial-getty@ttyS6.service
systemctl is-active serial-getty@ttyS6.service   # 應為 inactive
systemctl is-enabled serial-getty@ttyS6.service # 應為 disabled
sudo fuser -v /dev/ttyS6                        # 尚未啟動通訊時應無占用
```

這不會改 UART0／ttyFIQ0 console。日後要恢復 UART6 登入，先斷開飛控，再透過
SSH `sudo systemctl enable --now serial-getty@ttyS6.service`；不能讓 getty 與
飛控程式同時使用 ttyS6。


飛控連線必須另做三線 TX／RX／GND harness，不能直接沿用舊 M3C 四芯電源線。
載板 J501 pin1 是 **3.3 V**，MicoAir UART 插座電源是 **5 V**，兩端電源腳均
留空；載板 TX→飛控 RXn、載板 RX→飛控 TXn、GND→GND，n 為實際空閒飛控
UART 編號。兩端 UART 編號不必相同。官方接口圖與逐腳表見
[接線核對](../../../docs/notes/rk3576_carrier_wifi.md#載板-uart6-與-micoair743v2-aio-35a-接線)。
2026-12-02 使用者確認舊線 5 V／GND 接反後 SSH 失聯；尚未驗證損壞。
先斷電拆除錯線、單獨恢復載板，再經 SSH 停用 getty，核對線路後接飛控。

## 5. 離線重建並啟用成功 boot

在 PC 的 repo 根目錄執行，指定傳回來的**完整原始 boot**和新的輸出目錄：

```sh
python3 deploy/rk3576/carrier_v0/build_boot.py \
  --original /absolute/new-board-backup/original-boot.img \
  --output /absolute/new-board-work/carrier-boot
```

只需 Python 標準庫，不連板、不寫分區；拒絕非匹配原始映像與既有輸出目錄。
輸出完整 64 MiB `carrier-stable-nodes.img`、DTB 和 validation JSON；映像必須為
`reference.json` 的 `0df83ba8…5395`。本工具已用原備份重建，與實板成功映像逐 byte 相同。

這裡保留原 FIT header／resource／kernel，固定 Linux DT 結構位置，啟用 SDIO M1、
50 MHz、no-1-8-v、GPIO0_C5 pwrseq；停用原廠 PCIe Wi-Fi、Bluetooth、panel、
兩顆占 GPIO 的相機，釋放 optional DP SBU GPIO。原位 padded `okay`／`fail`、
屬性改名是此 vendor U-Boot 的特定解法；不可改回普通 dtc 重編排而未重新測啟動。
這也不是最終 OS04A10／IMU 的完整 DTS，後續相機須按實際安裝另外接入。

將映像送到板端、再次核對 SHA256／檔案大小／實際 GPT 與備份後，才寫**該板 boot**。
本次確認為 p3 時的命令如下；不要貼到未核對分區的新板：

```sh
sudo dd if=/var/tmp/carrier-stable-nodes.img of=/dev/mmcblk0p3 \
  bs=4M conv=fsync status=progress
sudo sha256sum /dev/mmcblk0p3
```

先在原開發板保留 UART0 DEBUG 測啟動。成功後 `sync; sudo systemctl halt`，
看到 `System halted` 再斷開所有電源／Type-C，移核心到載板。本次 poweroff
曾自動重啟，命令返回成功不能代替停機日誌。

## 6. 載板聯網及驗收

1. UART6 登入，查 `/sys/bus/sdio/devices/*/uevent`。此次應見 C8A1:0082／0182、
   aicwf_sdio／aicbsp_sdio 及 wlan0；不同晶片 ID 記錄後重新配對驅動／韌體。
2. 查 `sudo dmesg`、`lsmod`、`sudo cat /sys/kernel/debug/mmc2/ios`；控制器初始化
   不等於卡枚舉，wlan0 存在不等於已連線。
3. 用 NetworkManager 建立／選擇**該板有效**的網路設定。此次有效 profile 名為
   `HKUSTGZ 1`、原綁 wlan1，因此在板內複製並改綁 wlan0：

```sh
# 僅適用已有此有效 profile 的板；新裝系統需另外配置自己的認證。
sudo nmcli connection clone 'HKUSTGZ 1' RM27-carrier-HKUSTGZ
sudo nmcli connection modify RM27-carrier-HKUSTGZ \
  connection.interface-name wlan0 connection.autoconnect yes \
  connection.autoconnect-priority 20
sudo nmcli -w 60 connection up RM27-carrier-HKUSTGZ ifname wlan0
ip -4 -br address show wlan0
```

若同名 carrier profile 已存在，核對後修改／啟用它，不反覆 clone。新板不要依賴
舊板 Wi-Fi 密碼、個人帳號、MAC 或 SSH 私鑰；不要整顆 eMMC 複製來複製身份。
本次 802.1X 認證成功後首輪 DHCP 曾超時，NM 重試後才取得租約。分開查
認證與 DHCP 日誌，不因一次 nmcli timeout 重刷 DT。

4. 取得該板當次 IP，確認路由、`sudo ping` gateway，從主機 SSH 驗證。
   新板 host key 須由 UART 等可信通路核對；本次舊 HostKeyAlias 只適用原核心。
   不使用 StrictHostKeyChecking=no 來掩蓋換板身份。
   若工作站同時有 Meta／VPN／多張網卡，指定實體 Wi-Fi 介面連線，例如
   `ssh -B wlp5s0 rk1`；這只選本地主機出口，不改板端路由。成功後再將實際
   出口與 IP 記入該核心的證據，避免把 TCP 建連誤當成已完成 SSH 登入。
5. 保存 boot ID／IP／profile，正常重啟一次。未人工 UART 登入就恢復驅動、
   Wi-Fi、SSH，且 boot ID 改變才算自動連線通過。

記錄每塊的實際 IP，不沿用本次 `10.4.178.206`。不要把 link bitrate 當吞吐量，
或將一次重啟通過當長時穩定、相機／IMU／VIO／飛行資格。

## 7. 失敗恢復與保留資料

能進 Linux 時還原**該板備份**到已核對的 boot 分區並讀回整分區 SHA256。
不能進 Linux 時，接原廠 UART0 定位啟動階段；按住 BOOT 上電進 Maskrom。
這次 `rkdeveloptool` 使用長命令語法：

```sh
rkdeveloptool ld
rkdeveloptool boot /absolute/yr7635-vendor-loader.bin
rkdeveloptool list-partitions
# GPT 可讀且 boot 身份正確後才執行：
rkdeveloptool write-partition boot /absolute/this-board-original-boot.img
rkdeveloptool reset
```

loader 僅載入 RAM，完整 hash 見 reference。來源為本次匹配 YR7635 buildroot
update.img 的 RKFW container offset 102、length 848377；先識別容器並核對 hash，
不能對另一個 update.img 盲套 offset。不執行 upgrade-loader、erase 或 GPT／rootfs 寫入。
loader 後第一個 GPT 查詢曾失敗、第二次成功；有效 GPT 出來前不寫入。
loader 高 LBA 讀取曾固定回 0xCC，不能拿這種讀回當完整備份或判定 eMMC 壞掉。
恢復 Linux 後用整分區 SHA256 才完成核對。

這次恢復工具與 udev 在 `artifacts/rk3576-usb-access/dt-tools/`、`recovery/`；
本機曾需使用者安裝 `70-rm27-rockchip.rules`，其他電腦需按自身 USB 權限處理。
不要假定通用 rkdeveloptool 各版本 CLI 相同。

保留 `artifacts/rk3576-usb-access/devboard-backup-20261201/`、`recovery/`、
`carrier-wifi-candidate/`、`aic-sdk/board-results/`、`aic-sdk/firmware-flat*`、
`boot-investigation/` 和 UART 原始日誌。這是本機恢復／證據集，不由 Git 保證保存；
換機時須另帶資料並核對 hash。實驗失敗映像不要誤當最終部署映像。

## 8. 本次整理的離線核對

2026-12-01：重建映像與實板成功映像逐 byte 相同；拒絕錯誤原始 boot、既有輸出
以及會停用 assertions 的 Python `-O`。證據在本機
`artifacts/carrier-v0-reproduce-6fvgmj4y/checks.json`。
從原 SDK 重新套 patch 後 `rwnx_main.c` 與實際成功建置副本一致；86 個韌體
平鋪結果與安裝來源逐檔相同，原 SDK archive SHA256／大小相符。
整理階段未再次修改板端配置；沒有 commit／push。


## AR0234 CAM0 候選建置

本入口只對應 V0／RK3576／6.1.141：CAM0 原生 I²C8_M1、CSI0、
`onnn,ar0234cs`、候選位址 `0x10`、data lanes `<1 2>`。身份預期是
16-bit big-endian register `0x3000` 的 `0x0A56`；彩色／黑白由 `0x31FE`
讀回判斷，不能靠圖紙或成功編譯認定。新模組不套用舊 OS04A10 的旋轉設定。

來源是 [DingWH03/ar0234_driver](https://github.com/DingWH03/ar0234_driver)
的 `fff153fe57d6a2b7b2fd13e217998063eabc9381`，路徑
`radxa_zero3/rk2410/drivers/media/i2c/ar0234.c`，原檔 SHA256
`672b7429befdf9bb81b6aedc18ac25d0a6405bb002a7cb3dbb2cc8a0029a4a75`。
兩線相關設定參考 [Kurokesu/ar0234-rpi-driver](https://github.com/Kurokesu/ar0234-rpi-driver)
的 `1eb3f7c3e112f0e7b38dd8ef9631756f7a6d609c`；兩份來源是第三方參考，
不代表 Frank-S 模組原廠資格。[本地 patch](ar0234-rk3576.patch) 保留 GPL 來源，
修正 PM 正回傳判定、reset／gain 錯誤覆蓋，補上兩線 45 MHz internal PIXCLK
的 manufacturer settings，限制為一個 1920×1080 RAW10 候選模式。
CSI link-frequency 450 MHz、transport pixel-rate 180 MHz、HTS 2448／VTS 2451
的約 30 fps 是計算設定，尚非實際輸出頻率或曝光時間。
模組 +3V3 輸入不當成已驗證的內部 AVDD／DVDD／DOVDD；此 patch 不假設可控
sensor rails、不使用 vendor 的假 PWDN regulator。

輸入必須是上述固定版本原檔與已驗 V0 Wi-Fi 基礎 boot（`0df83ba8…5395`）：

```sh
python3 deploy/rk3576/carrier_v0/prepare_ar0234.py \
  --source /absolute/pinned/ar0234.c \
  --baseline-boot /absolute/verified-v0-wifi-boot.img \
  --output /absolute/new-output-directory
```

builder 不接觸硬體，拒絕不符來源、非基線 boot、既有輸出及 Python `-O`。
輸出 `driver/`、`cam0-ar0234.{img,dtb}` 與 manifest；所有 DT node offsets、
符號及雙向 endpoint 會驗證，允許變更僅限 CAM0 的 I²C controller、sensor、
兩線 endpoint 與對應符號；Wi-Fi、kernel／resource、FIT header 均保持。

把 `driver/` 放入板端獨立工作區後原生建置：

```sh
make -C /usr/src/linux-headers-6.1-rockchip M=/absolute/staging/driver modules
/sbin/modinfo /absolute/staging/driver/rm27_ar0234.ko
```

本次 ARM64 編譯 PASS，模組 `vermagic=6.1.141 SMP mod_unload aarch64`。
GCC 12.2 與原 kernel GCC 10.3.1 不同的警告保留；建置通過不代替實際載入驗證。
模組 SHA256 `f469a0ed909d2e49daee1f97d5c233bb509b2d94b595142db17e35287facd2a6`，
候選 boot SHA256 `fb9d1a7b57a62e9abd894e5f0d86d92ba4ebd774694b9ba268d64b9ce93ef970`。
dtc 與基線同為 58 個 warnings，類別／數量相同，不是 warning-free。

本次經已授權操作安裝模組到 `/lib/modules/6.1.141/extra/rm27-ar0234/`，
於 `/var/tmp/rm27-ar0234-cam0-build-20261203/boot-before-ar0234.img` 保存完整
64 MiB 舊 boot 並核 hash，只寫 boot、立即完整讀回核對，再正常重啟。
板端 `/var/tmp/rm27-ar0234-cam0-build-20261203/activation-receipt.json` 與
PC `artifacts/camera-reference-frank-v1/ar0234-cam0-build/` 保存證據。
沒有重寫 U-Boot／GPT／rootfs 或飛控。回退使用上述完整基礎 boot；若 Linux
無法接入，沿用 §7 已驗的原開發板／Maskrom 恢復，不能猜映像或略過分區核對。

目前只驗過建置、離線配置、寫入／讀回及重啟登入提示。最新UART6已登入，I²C probe兩次皆timeout/-110；
實際 chip ID、module binding、runtime DT、media graph、有效影格都尚未驗證。
接回 UART6 後先讀這些狀態，身份通過才做有界首幀測試。

## CAM0 原生診斷狀態（2026-12-02，OS04A10 歷史）

目前rk1已啟用原生CAM0 boot `339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd`，原baseline為30f3f2c7…52ae。64MiB寫入讀回、V0正常重啟、Wi-Fi/SSH及Linux完整boot hash PASS。I2C8/0x36 OS04A10身份/綁定PASS；CAM1暫停。這是單板診斷配置，尚未納入正式Wi-Fi builder，不能作新板通用相機release。

有界首幀測試0bytes，CSI0接收ECC2錯誤且無frame DMA，影像FAIL；不要直接啟動無界錄製。先依[相機筆記](../../../docs/notes/openvins_camera_selection.md#給硬體組的-cam0-接線核對來源是-v0-圖紙未量測導通)核對模組pinout/差分對/lane與軟體模式。原始Bayer保留，倒裝預覽decode後轉180°，校準與算法必須顯式匹配取向。完整結果/候選建置/精確baseline寫入guard與回退位於ignored `artifacts/rk1-os04a10-config/`。原始與已驗boot、RAM-loader恢復路徑均保留，未寫U-Boot/GPT/rootfs或操作飛控。


## OS04A10 PM 修正與實板驗證

2026-12-02 最新續測：使用者確認與M3C參考是同款同批OS04A10，已恢復CAM0測試。原生6秒baseline、10秒4800=44→64→44單變量、6秒PHY唯讀取像均0bytes／DMA0；64無收益、已讀回確認還原44。PHY內部ready皆1、settle301/124符合720Mbps配置，仍不構成電氣訊號／lane順序資格。最後boot13237a71…e1c8、完整boot hash339a2273…ccadd；PM修正已重套且active，usage7→7、無新增假初始化錯誤，CIF idle／無採集consumer。未寫boot／DT、未改供電／lanes／飛控。H2影像FAIL，10秒有效錄製及180°預覽NOT_RUN；詳[續測筆記](../../../docs/notes/openvins_camera_selection.md#同款模組確認後的-cam0-續測2026-12-02)及 `artifacts/rk1-os04a10-config/reference-resume-summary.json`。收尾兩次8秒SSH逾時255、未登入，當前接入BLOCKED、boot／PM UNKNOWN；上述active／idle限最後成功測試。恢復後先核對boot／PM，不能假設模組仍載入。以下PM A/B數字保留為此前boot證據。

[os04a10-pm-return.patch](os04a10-pm-return.patch)針對Rockchip upstream develop-6.1 source snapshot SHA256 `f6ea165e0cf2b28e99c6ab207f396dccc4bd30a1a04bc202f763477a137f7bf4`。`pm_runtime_get_sync()`在裝置已啟用時可回正值，負回傳處理後先`ret=0`，避免成功值被OR進register-write錯誤。此source snapshot不是匹配整個實裝YR BSP的證明。

2026-12-02在rk1/V0原生CAM0影像鏈實測PM修正PASS：同boot 0f11a90d…0644、四線/2688×1520/BG10，修正前6秒2次init假錯、usage7→9；修正後兩次各6秒均0次假錯、usage9→9，graph不變。自然取圖PM回1被正確轉為s_power回0。兩次仍0bytes/DMA0/ECC2，因此影像FAIL，沒有H2完成或Camera+IMU資格。

本次使用可撤除的`rm27_os04a10_pm_fix` ftrace診斷module，只替換內建CAM0 s_power，保留原生模式/寄存器表、sensor綁定及media graph。載入前比對原生指令372bytes與所用struct offset，未寫boot或改DT/供電/lanes。卸載恢復原bug、重載恢復修正均PASS；該PM測試結束時module active、採集已停、probe已卸載。後續H3唯讀盤點已見新boot且該module不在，未重套。**只在本次開機有效，重啟失效**；未安裝自載或持久修改內建kernel，既有PM引用9未猜測清零。GCC12 vs原kernelGCC10警告保留，此module不是通用部署release。

本機證據/重現素材在ignored `artifacts/rk1-os04a10-config/driver-diagnostic/`：`rm27_os04a10_pm_fix.c/.ko`、`run_pm_native_pipeline.py`、`pm-native-pipeline.json`、`pm-runtime-final-state.json`、`pm-fix-manifest.json`。module SHA256 `4f5ecaf6c57f77a4b253234e74e1a9081eb84562a303937295e9a26cbbd6f521`。原始boot及kernel不變，完整boot SHA256仍339a2273…ccadd；熱重綁/晚載入sensor方案已停用。詳細欄位/負結果見[相機筆記](../../../docs/notes/openvins_camera_selection.md#供電與pm診斷的目前結論)。

持久修正需先取得匹配YR BSP source與原建置身份，核對s_power後套本補丁、重建內建driver並保留現有DT/網路/恢復路徑，再做重啟與有界單幀驗證。板端目前只有匹配headers，沒有完整source；不要以generic SDK替換核心或盲改kernel二進位。供電仍NOT_MEASURED，dummy regulator不足以判定模組內部缺電；無有效影格前不啟動無界錄製。

## ICM-45686 有界診斷

此工具在獨立 debug 目錄運行，不安裝到 `/opt/rm27`，不寫 boot/DT，也不自動
載入。它暫時解除空閒 UART3 及 DOWN 的 CAN1，借 GPIO3_A0/A1/A2/A3 建立
mode-3 GPIO SPI bus88／CS0，使用 spidev 和官方 TDK portable driver。退出時
停止 sensor FIFO／gyro／accel、卸載臨時 controller、恢復兩個 driver 及 pinmux。
INT1 GPIO2_D7／CS1 與飛控 UART6 都不操作。這不是持久 native SPI3 資格。

來源：TDK `motion.mcu.icm45686.driver@067ff921ab20df6a2f039d293e59d69b35f72c5b`
（保留原授權及 LICENSE）；Rockchip `kernel@9d0190d4722ae9a5be9de21fa2b3a3eb9db2bc0e`
的 GPL SPI GPIO driver 及 bitbang header，僅套本目錄的
[`imu-spi-gpio.patch`](imu-spi-gpio.patch)。URL／SHA256 固定在
[`prepare_imu_diagnostic.py`](prepare_imu_diagnostic.py)；不執行 SDK 的 HAL 範例空殼。

PC 準備一個新目錄，再傳到已確認的 rk1；既有 host key 檢查保持啟用：

```bash
python3 deploy/rk3576/carrier_v0/prepare_imu_diagnostic.py prepare artifacts/imu-build
scp -B -o BindInterface=wlp5s0 -o StrictHostKeyChecking=yes -r artifacts/imu-build rk1:/var/tmp/rm27-imu-build-next
ssh -B wlp5s0 -o StrictHostKeyChecking=yes rk1 'python3 /var/tmp/rm27-imu-build-next/prepare_imu_diagnostic.py build /var/tmp/rm27-imu-build-next'
```

板端須有當前 kernel 匹配的 headers（本板 `/usr/src/linux-headers-6.1-rockchip`）、
make／gcc／modinfo／Python 3.11。build 驗來源 hash、保存 native toolchain、module
vermagic 及 executable／module SHA256。當前 kernel 的 GCC10 與板端 GCC12 不同，
已有警告；首個診斷模組確已載入／採集／卸載通過，不推廣成任意 BSP ABI 保證。

以下是**待接入後驗證的新版入口**。每次 output 必須不存在；最多60秒／24,000筆／
8MiB SPI log（外加有界 FIFO／CSV），中斷保留部分資料。200或400Hz僅為請求值：

```bash
sudo python3 /var/tmp/rm27-imu-build-next/imu_diagnostic.py \
  --module /var/tmp/rm27-imu-build-next/rm27_imu_gpio_spi.ko \
  --capture /var/tmp/rm27-imu-build-next/icm45686_capture \
  --build-manifest /var/tmp/rm27-imu-build-next/build.json \
  --output /var/tmp/rm27-imu-run-next --seconds 30 --odr-hz 400
```

`run.json` 必須同時有 passed/restored/temporary_bus_removed=true，`raw/capture.json`
必須 complete=true、shutdown_rc=0。若卸載失敗，工具拒絕再綁定競爭的 pin owners，
保留失敗原因供排查。前置條件不符即停止，不自行停用忙碌的 UART3／CAN1 或修改 DT。
正式採用 native SPI3 時必須移除此臨時 controller，pinctrl 僅 CS0，保留 INT1。

將整個新 output 取回 PC；檔案是 root 私有時，可用 `sudo tar` 唯讀匯出，不需修改
原始資料。解碼及 SI 轉換由 Onboard 負責，再使用**既有 VIO IMU validator**：

```bash
python3 onboard/python/icm45686.py /path/to/run/raw artifacts/imu-audit \
  --epoch BOOT_UUID:UNIQUE_CAPTURE_ID
cd components/rm27_vio
/home/shiuhou/venvs/mujoco/bin/python -m rm27.perception.vision.localization.experiments.vio \
  --samples /absolute/path/to/artifacts/imu-audit/raw_imu.jsonl \
  --output /absolute/path/to/artifacts/imu-audit/vio-contract-audit.json
```

原始 FIFO／SPI bytes、原始16bit tick、寄存器讀回、軸向 counts、主機讀取起止時間均
保留。解碼器逐筆核 SPI→FIFO→CSV，驗範圍／ODR／時間設定再轉換；startup 不導出為
有效 SI。tick 回捲只做可稽核的連續性診斷，遇重複／大間隔拒絕硬接。主機讀取時間
不是採樣時間；nominal16µs tick 轉 ns 不增加精度，時間證據維持 CODE_SUPPORTED，
VIO clock_qualified=false。無硬體 sample counter／clipping flags，實體遺失和飽和未知。

已實測：boot83fae532…0c65，完整boot339a2273…ccadd。WHO_AM_I三次0xE9；
原型入口200Hz請求、5秒取得989筆／15,824bytes，排除15筆啟動樣本後974筆；
tick312/313、4次相符的回捲、無後續無效值／tick異常／FIFO-full觀察，還原PASS。
主機觀察197.9216Hz，平均 specific-force 模長9.78803m/s²；沒有確認物理靜止或做 bias／
noise 擬合。證據 `artifacts/rk1-noncamera/fifo-smoke-audit/summary.json` 及同目錄
`vio-contract-audit.json`。本輪之後SSH逾時，30秒／400Hz及新版原生建置尚未在板端執行；
不能把PC編譯／parser tests當作這些測試PASS。

H3仍需操作員完成分軸慢轉／姿態改變，建立 sensor→body 軸向與安裝證據；正式噪聲
實驗需獨立確認剛性固定、靜止／溫度／時長及方法。未確認前不加 `--stationary-confirmed`，
不將短窗統計當成校準。H4相機配對、外參、真資料OpenVINS及PX4融合仍未資格化。
