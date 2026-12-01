# RK3576 V0 載板 Wi-Fi 適配記錄

更新：2026-12-01。本輪獲使用者授權安裝 AIC 驅動、修改載板配置及板端調試。原開發板與 V0 載板是不同測試配置；本記錄不將開發板結果當作載板 Wi-Fi 驗收。

## 最新狀態

目前核心板裝在原開發板上，**已啟用載板專用配置**。最終 boot SHA256：`0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395`。同一最終映像已連續兩次正常重啟進 Debian 12 / Linux 6.1.141，ADB 可用，UART6 getty 與 SSH 服務 active。原廠 PCIe Wi-Fi 被載板配置停用，因此不能沿用原 Wi-Fi IP 作為本次連線狀態。

SDIO `2a320000.mmc` 完成 probe、建立 `mmc2`，pwrseq 綁定成功。debugfs 確認 GPIO2_A6/A7/B0/B1/B2/B3 均為 SDMMC1_M1，GPIO0_C5 由 sdio-pwrseq 管理，無先前 pin conflict。原開發板不含載板 BL-M8800DS2 模組，尚未取得該模組 SDIO ID，Wi-Fi 驅動綁定／聯網 **NOT_RUN**。下一步正常關機、斷電換回載板，ST-Link 接 UART6，115200 8N1，觀察 SDIO 枚舉與實際晶片版本。

## 驅動與韌體

使用者提供 AIC SDK V5.0_2026_0509_2195ae36，原始 7z SHA256 `13022e0b48c19d1dba946a19733611084eef81b900a2d36cde7ad14ee57040fa`。原始附件未修改。SDIO 包含多種晶片韌體，不以包名推定實板晶片修訂版。

板端安裝 `aic8800_bsp.ko`、`aic8800_fdrv.ko` 到 `/lib/modules/6.1.141/extra/rm27-aic8800/`；86 個韌體檔位於 `/lib/firmware/rm27-aic8800-sdio/`。88 個安裝檔 SHA256 已與 PC 核對。bsp 載入/卸載 PASS；fdrv 依賴與 vermagic 檢查 PASS，實際載板硬體綁定待測。未安裝藍牙模組或強制開機載入服務，已 depmod。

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

`artifacts/rk3576-usb-access/carrier-wifi-candidate/stable_node_fit.py` 從原 boot/DTB 重建最終映像：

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
- `carrier-wifi-candidate/stable-nodes-validation.json`：最終身份與差異；同目錄保留各對照映像與建置腳本。
- `aic-sdk/board-results/`：驅動初次失敗/修正後成功日誌、ARM64 模組及安裝核對。
- `recovery/`：Maskrom 還原日誌；`devboard-backup-20261201/`：原版備份。

沒有 commit 或 push。下一個驗收是 V0 載板上 SDIO device ID、驅動載入、Wi-Fi 取得 IP 與 SSH；仍需實板證據。
