# AIC8800 SDIO SDK 原始資料

使用者提供的 SDK V5.0_2026_0509_2195ae36 已從聊天附件原樣保存至本目錄的
`raw/aic8800d_linux_sdk_V5.0_2026_0509_2195ae36.7z`，29,222,387 bytes。
完整 SHA256／來源見 [manifest.json](manifest.json)。原附件保留，未修改原始包。

此 SDK 已用於 YR7635／RM27 V0 載板、Debian 12／Linux 6.1.141 的 SDIO Wi-Fi。
實板驅動辨識 AIC8800D80，不由商品名推定晶片；藍牙未驗證。
重做時從 [載板操作手冊](../../../deploy/rk3576/carrier_v0/README.md) 開始；
SDK patch、kernel headers、DT 接腳與每塊新板身份仍須配對。

`raw/` 由 Git 忽略，不隨 clone 提供；取得相同原始包後核對 manifest。
驅動來源與韌體保持 SDK 自身授權，不將 vendor 全包複製進源碼倉庫。
