# RK3576 V0 載板 Wi-Fi 適配記錄

更新：2026-12-01。本輪獲使用者授權安裝 AIC 驅動、修改載板配置及板端調試。原開發板與 V0 載板是不同測試配置；本記錄不將開發板結果當作載板 Wi-Fi 驗收。

**後續新板入口：** [重做手冊與離線工具](../../deploy/rk3576/carrier_v0/README.md)。
使用者已決定 Type-C 問題由硬體組重畫，後續軟體調試先使用 SSH；不再把 Type-C
列為當前軟體待修項。改版載板的 SDIO／GPIO／SBU 必須重新核對。

## 最新狀態

**2026-12-02 接續：SSH ACCESS BLOCKED；使用者確認 rk1=linaro@10.4.178.206，飛控接 UART6（非 USB）。** 本工作站預設經 Meta，SSH exit 255／對端關閉；`ssh -B wlp5s0` 8 s 逾時，SO_BINDTODEVICE=wlp5s0 的 TCP 8.008 s 逾時。沒有經身份驗證的板端登入，不能判定飛控通訊成功。歷史 `serial-getty@ttyS6` 配置會與 UART6 飛控爭用，當前服務狀態尚未讀取；恢復 SSH 後先唯讀查 `systemctl is-active serial-getty@ttyS6`、串口占用及實際 baud／接線，再決定必要的串口角色切換，不直接啟動 reader。沒有發送飛控指令、修改參數、注入定位、改 DT、重刷或重啟。證據 `artifacts/rk1-access-20261202T065328Z/summary.json` 為本輪工具結果轉錄，非封包擷取。H1 仍 PARTIAL／接入 BLOCKED；後續 Camera＋raw IMU／PC OpenVINS 目標不變。

**2026-12-01 接續實測：目前 SSH 未恢復。** 預設 `ip route get 10.4.178.206`
走 `Meta`／198.18.0.2；SSH 雖顯示 TCP established，但在遠端 banner 前關閉，
尚未進入 host-key 驗證，不能把這次 TCP 成功歸因於 rk1。工作站實體 Wi-Fi
為 10.4.135.84/22；指定 `oif wlp5s0` 的路由經 10.4.135.254。
綁來源介面的 SSH（8 s）與 SO_BINDTODEVICE=wlp5s0 的 TCP（6 s）均逾時。
尚不能區分板子供電／IP 變更／跨子網隔離；不將 Meta 判成唯一根因。
需先取得當前供電與可信 IP，再以原主機金鑰驗證接入；不掃描網段、不改 DT 或重刷。
證據 `artifacts/rk1-access-20261201T141250Z/summary.json`；下面成功紀錄是歷史基線，非本輪登入結果。

核心板已由使用者換回 **V0 自製載板**。UART6／115200 8N1 正常登入 Debian 12 / Linux 6.1.141；BL-M8800DS2 的 SDIO 枚舉、驅動自動載入、Wi-Fi 聯網及 SSH 已實測 PASS。一次載板正常重啟後，無需人工登入即恢復 Wi-Fi 與 SSH，boot ID 已確認改變。當次 DHCP IP **10.4.178.206/22**，SSID HKUSTGZ；IP 可能隨租約／網路改變。

最終 boot SHA256：`0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395`，載板已整分區核對。先前同一映像在原開發板連續兩次正常啟動，ADB 可用；原廠 PCIe Wi-Fi 已停用，不能沿用舊 IP。載板 USB-C／ADB 本輪未見裝置，不列為修復成功；Wi-Fi／SSH 通路在該歷史批次可使用，目前狀態以上方接續實測為準。

SDIO `2a320000.mmc` 完成 probe、建立 `mmc2`，pwrseq 綁定成功。debugfs 確認 GPIO2_A6/A7/B0/B1/B2/B3 均為 SDMMC1_M1，GPIO0_C5 由 sdio-pwrseq 管理，無先前 pin conflict。載板 `/sys/kernel/debug/mmc2/ios` 讀回 50 MHz、4 bit、3.30 V signal voltage（為控制器狀態，不代替實體電壓量測）；SDK 日誌所寫 feature 150 MHz 不能當實際 bus clock。

## 載板聯網實測

- SDIO functions：`C8A1:0082` → `aicwf_sdio`，`C8A1:0182` → `aicbsp_sdio`。驅動辨識 AIC8800D80，chip rev 7／FDRV chip_sub_id 2，成功載入 SDK 的 `8800d80_u02` 韌體並建立 wlan0。
- 原 `HKUSTGZ` profile 缺有效認證設定，啟用失敗；有效 `HKUSTGZ 1` 原綁 wlan1。以 root nmcli clone 成 `RM27-carrier-HKUSTGZ`，僅將 interface 改為 wlan0、autoconnect=yes、priority=20。原兩份 profiles 保留；憑證沿用板內設定，沒有匯出密碼。
- 初次有效 profile 的 30 s 命令等待超時，日誌顯示 EAP 成功但首輪 DHCP 未取得租約；NetworkManager 自動重試後取得 10.4.178.206。不把第一輪超時當作驅動失敗或永久 DHCP 故障。
- 實測連線 5240 MHz、當次 signal −49 dBm；三次 gateway ping 全部成功。主機以既有 HostKeyAlias `10.4.132.191`、StrictHostKeyChecking=yes、BatchMode=yes 成功 SSH，未停用 host key 驗證。
- 重啟前 boot ID `45866bd1-438f-4b0b-8717-3ece7c410ed5`，重啟後 `9a937428-f48a-4932-b741-663a161a34a0`；同 IP、同 carrier profile，自動載入兩個模組，ssh／UART6 getty active。這是短時連線與單次重啟證據，未測吞吐、長時穩定或相機／IMU／VIO。

使用者命名（2026-12-01）：這塊核心板固定稱 **rk1**，本機登入入口為 **`ssh rk1`**，
對應 `linaro@10.4.178.206`。設定於工作站 `/home/shiuhou/.ssh/config`，沿用該核心
既有 HostKeyAlias `10.4.132.191` 並啟用嚴格主機金鑰驗證。rk3576 舊別名保留。
後續新核心板依序 rk2、rk3、rk4；這些名稱尚未配 IP，也未建立空的 SSH 設定。
名稱綁定實體核心板，不隨 DHCP IP 或更換載板重新編號；IP 變更時更新 HostName。
SSH config 是本機設定，其他電腦使用前需自行配置並核對主機金鑰。
命名後 `ssh -G rk1` 已核對解析為上述帳號／IP／金鑰設定；本輪實連 TCP 22 成功，
但對端在 SSH banner／金鑰交換前關閉連線，未完成此次登入。這不覆寫前述已成功
登入／重啟驗收的歷史證據；當前連線狀態需下次接入再核對，ST-Link 目前亦已拔除。

2026-12-02 使用者以 8 V／2 A 供電重試，接回 UART6 後取得 Debian login；從工作站
Wi-Fi 介面以 `ssh -B wlp5s0 rk1` 成功登入。唯讀 H1 核對確認 Debian 12 arm64、
kernel 6.1.141、wlan0／AIC SDIO 仍在、SSH／NetworkManager／UART6 getty active，
以及 `/opt/rm27/current/bin/rm27-onboard doctor` PASS。板端 doctor 仍報 camera、
tracking、MAVLink transport `NOT_CONFIGURED`，下一步按感測管線進 H2 相機盤點。

## 驅動與韌體

換板前已執行 `sync; systemctl halt`，DEBUG 實錄 `reboot: System halted` 且 ADB 斷線，之後由使用者斷電換板。先前 `systemctl poweroff` 後曾自動重啟；不能僅以命令成功返回判定關機完成。

使用者提供 AIC SDK V5.0_2026_0509_2195ae36，原始 7z SHA256 `13022e0b48c19d1dba946a19733611084eef81b900a2d36cde7ad14ee57040fa`。原始附件未修改。SDIO 包含多種晶片韌體，不以包名推定實板晶片修訂版。

板端安裝 `aic8800_bsp.ko`、`aic8800_fdrv.ko` 到 `/lib/modules/6.1.141/extra/rm27-aic8800/`；86 個韌體檔位於 `/lib/firmware/rm27-aic8800-sdio/`。88 個安裝檔 SHA256 已與 PC 核對。bsp 載入/卸載、fdrv 依賴與 vermagic、實際載板硬體綁定及重啟自動載入均 PASS。未安裝藍牙模組或強制開機載入服務，已 depmod；現有模組別名自動載入即可工作。

匹配 headers 位於 `/usr/src/linux-headers-6.1-rockchip`，具有 kernel.release 6.1.141 與 Module.symvers。SDK 在 cfg80211_ch_switch_started_notify 的六參數分支與此 BSP 五參數標頭不合；獨立建置副本加入 `RM27_RK3576_CSA_NOTIFY_5ARGS`，原 SDK 保留。

板端 `/var/tmp/rm27-aic-sdk-20261201/driver` 成功重建命令：

```sh
make KDIR=/usr/src/linux-headers-6.1-rockchip ARCH=arm64 \
  CONFIG_AIC8800_BTLPM_SUPPORT=n \
  CONFIG_AIC_FW_PATH=/lib/firmware/rm27-aic8800-sdio \
  KCFLAGS=-DRM27_RK3576_CSA_NOTIFY_5ARGS
```

使用 generic Linux 分支；不套用 SDK RK3566 Android 絕對路徑。Vendor 系統缺 modules.order/modules.builtin/modules.builtin.modinfo，depmod 有對應警告；不捏造這些檔案。普通帳號 PATH 不含模組工具，使用 `/sbin/modprobe`、`/sbin/modinfo`。

## 啟動失敗與實測隔離

初版候選在 V0 載板及原開發板均無 UART6 登入。原版 boot 還原後恢復。取得原開發板 DEBUG/UART0、1500000 8N1 實體日誌後完成對照：

1. **只重封裝、所有 payload 回原版：PASS。** `repacked-original-dt.img` SHA256 `454771f6a9a1a5dfaef4bc927b0db97b3f61d0c1f7ce70d102b8d7363a790934`。正常進 Debian，排除「重新封裝必然無法開機」的假設。
2. **原失敗候選重現：FAIL，在核心啟動前。** U-Boot 校驗 kernel/fdt 成功，載入 Linux DTB 後 UFS 初始化出現 `cannot ioremap for hci system control register`、`Synchronous Abort`。原 resource DTB 與 Linux DTB 的 UFS 節點偏移相差 4 bytes，符合 U-Boot 切換 DT 後裝置節點引用失效的線索。
3. **resource 與 FIT DT 同步候選：FAIL。** 提前在原廠 U-Boot DRM 顯示初始化發生 Synchronous Abort，顯示原廠顯示初始化亦不能直接接受此載板 DT。此候選已撤回，不能部署。
4. **保留所有 DT 節點位置、U-Boot 原 resource：PASS。** 同樣 Linux 語義改動改用固定結構位置的 binary patch 後正常進 Debian；再由日誌查出 PCIe、DP SBU、原廠相機造成 SDIO pin conflict，逐項修正。最終 SDIO 控制器與 pwrseq 初始化成功。

以上確認了失敗階段與有效修正，但沒有板端匹配 U-Boot ELF，未把 call trace 符號化到精確程式行。不能將 firmware hash 正確當作可啟動證據。

## 最終配置與重建

圖紙指定 SDMMC1_M1、4 bit、3.3V、最高 50 MHz、GPIO0_C5 使能、GPIO0_C6 喚醒，無外部 32kHz；VCCIO4 實際電壓仍需硬體量測。

正式重現入口為 `deploy/rk3576/carrier_v0/build_boot.py`，原始實驗腳本
`artifacts/rk3576-usb-access/carrier-wifi-candidate/stable_node_fit.py` 保留作證據。
前者直接從 hash 匹配的原始 boot 擷取 DT，不依賴聊天或固定 artifacts 路徑：

- 原 DT 結構區、所有 node offsets、phandles、既有字串位置保留；只原位更新屬性值。啟用時以 NUL 補足原 status 長度，停用時使用同長的 `fail`（Linux 視為 unavailable），避免插入屬性導致偏移移動。
- 原位將 SDR104 空屬性名稱改為 no-1-8-v；新屬性名稱只附加到字串區，不移動結構區。50 MHz、M1 pinmux、pwrseq 控制 GPIO0_C5。
- 停用 Linux 原廠 wireless-wlan、wireless-bluetooth、DSI panel、PCIe0 及兩個占用 SDIO reset/pwdn GPIO 的原廠 sensor 節點。PCIe0 原本與 pwrseq 共用 wifi-poweren pinctrl，必須釋放。
- PHY 的 sbu1/sbu2 GPIO 屬性改成 RM27 unused 名稱，使 optional GPIO 消費者不占用 SDIO D0/D1。V0 原理圖明示 SBU 未使用；USB PHY 本身保留。停用兩個原廠 sensor 才能避免 D3/CMD 被 probe 強制切回 GPIO。
- 原 FIT 標頭、resource、kernel、各 payload offsets 保留，只更新 FIT fdt payload、長度與 SHA256。三個 payload hashes 全部驗證。原 kernel/resource 位元組保持一致。

最終 `carrier-stable-nodes.dtb` 300011 bytes，完整 `carrier-stable-nodes.img` 67108864 bytes，共 18 項屬性差異。板端 staging：`/var/tmp/rm27-aic-sdk-20261201/carrier-stable-nodes.img`。這是載板 Wi-Fi 準備配置，不是完整相機、IMU、USB-C 或飛行資格。

## 備份、恢復與證據

完整原始 boot：`artifacts/rk3576-usb-access/devboard-backup-20261201/boot.img`，SHA256 `f4b93d7ca46566ba7fbc8541f1d080ade025616da52c39919130706373cd9338`。板端副本 `/var/tmp/rm27-aic-sdk-20261201/original-boot.img`。GPT boot 起點 32768、長度 131072 個 512-byte sector；每次仍須讀實際 GPT 核對，不把固定數字套到另一塊核心板。

原開發板 Maskrom 恢復已實測：從使用者 YR7635 ZIP buildroot update.img 擷取 loader（SHA256 `441e825beddc6b0f6ede712c5f664fcad6935be7205574e494e9cd28dc97dd25`），只載入 RAM，再 write-partition boot。沒有更新 bootloader、擦除 GPT 或 rootfs。Loader 對較高 LBA 讀取固定回 0xCC，不能拿來當完整備份；恢復 Linux 後整分區 SHA256 與原備份完全一致。載入 loader 後首次 GPT 查詢曾失敗、再次讀取正常；寫入前須核對有效 GPT。

本機 ignored 證據根：`artifacts/rk3576-usb-access/`，不隨 clone 分發：

- `uart0-debug-20261201-194630.bin`：DEBUG 原始串口日誌，涵蓋原版、封裝對照、失敗與修正版啟動。
- `boot-investigation/failed-candidate-uboot.txt`、`synced-resource-display-crash.txt`：兩次具體 U-Boot 錯誤。
- `boot-investigation/stable-nodes-final-board-check.txt`：最終 boot hash、服務、mmc2/pwrseq/pinmux。
- `boot-investigation/final-repeat-board-check.txt`、`final-repeat-boot.txt`：同一最終映像第二次正常重啟的板端核對及 DEBUG 日誌。
- `carrier-uart6-20261201-201804.bin`：換載板後登入、SDIO IDs、profile 適配及聯網診斷的原始串口記錄。
- `boot-investigation/carrier-first-dmesg.txt`、`carrier-first-check.txt`：真實模組／韌體辨識、mmc2 ios、聯網配置與重啟前 boot ID；普通帳號 ping 曾因缺 cap_net_raw 失敗，之後以 sudo 執行。
- `boot-investigation/carrier-reboot-request.txt`、`carrier-reboot-check.txt`：sudo gateway ping 3/3、正常重啟及不同 boot ID 下自動連線／SSH／模組恢復。
- `carrier-wifi-candidate/stable-nodes-validation.json`：最終身份與差異；同目錄保留各對照映像與建置腳本。
- `aic-sdk/board-results/`：驅動初次失敗/修正後成功日誌、ARM64 模組及安裝核對。
- `recovery/`：Maskrom 還原日誌；`devboard-backup-20261201/`：原版備份。

沒有 commit 或 push。V0 載板 SDIO device ID、驅動載入、Wi-Fi 取得 IP 與 SSH 已有上述實板證據；USB-C 由硬體組改版，長時網路與後續感測器資格待測。
