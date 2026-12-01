# YR7635／RK3576＋RM27 V0 載板：重做手冊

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
   `linaro@10.4.178.206`，工作站入口 `ssh rk1`。名稱固定跟隨實體核心，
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
