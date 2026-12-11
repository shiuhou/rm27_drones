# RK3576 V0 載板 Wi-Fi 適配記錄

2026-12-05 Asia/Shanghai：Type-C PD 控制器修正已在 rk1 實板完成。圖紙指定 USB_CC_SCL/SDA 在硬體 I²C6（1.8 V、GPIO2_B7 IRQ），而原 DT 將 FUSB302 放在 I²C5。離線候選只把 `fusb302@22` 移至 `/i2c@2ac90000`，I²C5 的 `hym8563@51`／`mfd-gpio@20` 保留，I²C6 使用 m0 pinctrl（GPIO0_A2/A5）。完整寫前備份 SHA256 `0df83ba8…5395`，候選完整 FIT SHA256 `002afbe4c4cae198a840e654eafc5a9ad8c40169e5a33796824afbd5a2d0bf61`；寫入、讀回、重啟後 hash／Wi-Fi／SSH PASS。live sysfs：`6-0022` → `typec_fusb302`，OF `/i2c@2ac90000/fusb302@22`，Type-C `port0` 位於 `platform/2ac90000.i2c/i2c-6/6-0022`；沒有 `5-0022`。UART6 getty 維持 inactive/disabled。這只證明軟體總線路由與 FUSB302 綁定，未做外接 Type-C 裝置的 PD／USB 資料交易測試。完整候選／備份／live 證據：`artifacts/rk3576-usb-access/typec-i2c6-candidate/`。

2026-12-03 America/New_York 冷啟動對照完成：相機保持接著，板端完全斷電後上電，仍使用V0無相機boot基線0df83ba8…5395。UART6登入PASS，boot5e3a7d3a-6622-4b05-9e80-e02587494274；AR0234 module/I²C節點不存在。mmc2在400/300/200/187.5kHz四次初始化均Timeout，無wlan/IP；SoC單次41.615°C。這排除只由AR0234 driver執行或軟重啟殘留造成，支持相機接入與載板共用電源/電氣/接觸互動，仍非直接量測根因。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{baseline-camera-attached-cold-uart.txt,baseline-camera-attached-cold-summary.json}。下一步停止反覆改driver，量測相機接入前後3.3V、I²C上拉與Wi-Fi供電/RESET；相機身份與影格仍NOT_RUN。

2026-12-03 America/New_York 相機接著/停用配置對照：使用者裝回相機後boot88743764…7616、AR0234候選fb9d1a7b…ef970再現無wlan/SDIO四次初始化逾時及sensor probe -110；第一個SDIO逾時4.681秒早於driver載入7.581秒。核對64MiB分區、原始基線備份0df83ba8…5395和現候選回退副本後，僅boot還原V0無相機基線，寫入/全分區讀回PASS。systemctl reboot後bootfff7356d-6f41-40a6-988d-4d850f937b42、基線hash一致，無ar0234 module/8-0010節點，但SDIO仍四次初始化逾時、無wlan；UART6可登入，SoC單次48.999°C。這是軟重啟對照，不能排除接相機後的電氣/鎖存狀態延續；相機保持接著的基線冷啟動仍NOT_RUN，尚不能宣告載板設計故障。當前板端停留無相機配置，driver及候選映像保留。下一步保持相機接著，實體完全斷電再上電，從UART6核SDIO；此後才決定硬體量測。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{camera-reattached-uart.txt,baseline-control-write-uart.txt,baseline-camera-attached-uart.txt,baseline-camera-attached-summary.json}。

以下均為較早測試時點，當前boot以上述無相機基線為準。

2026-12-03 America/New_York 拔相機對照：使用者回報已拔相機並重新上電；UART6登入PASS，boot4b08d4d9-4e9f-4229-ba34-6491b949a5fa，完整boot仍fb9d1a7b…ef970（與接相機失敗時相同）。SDIO兩functions枚舉、wlan0連RM27-carrier-HKUSTGZ，IP10.4.138.70/22、MAC14:0a:02:3c:89:30；嚴格host-key之ssh -B wlp5s0 rk1成功exit0，同boot ID，當次未匹配SDIO timeout/crash。SoC單次35.153°C，不是受控溫度對比。支持相機接入與故障相關，但一次拔除加重啟仍不能排除間歇性啟動問題，未定位共用電源/電氣根因。未改配置。相機ID與影格仍未成功；下一步先核CAM0模組供電與pinout/電平並量測，不盲改Wi-Fi driver。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{no-camera-wifi-uart.txt,no-camera-wifi-summary.json}。

2026-12-03 10:27 America/New_York：AR0234 CAM0 驅動在 RK3576 原生建置 PASS，2-lane 離線 DT 驗證 PASS；模組 f469a0ed…cd2a6、boot fb9d1a7b…ef970 已安裝／寫入並全分區讀回 PASS，64MiB V0 Wi-Fi 基礎 boot0df83ba8…5395 已另存板端回退。正常重啟後 UART6 登入提示返回，但隨後 ST-Link 從本機 USB 消失、SSH 逾時；新 boot/runtime DT、driver binding、實讀ID與影格尚未驗，H2仍PARTIAL。Wi-Fi mmc2逾時在套用相機配置前已存在，不歸因新候選。未改 IMU／時間鏈／estimator／飛控。建置及部署不代表 sensor/影像資格。證據 `artifacts/camera-reference-frank-v1/ar0234-cam0-build/summary.json`；可重現入口 `deploy/rk3576/carrier_v0/prepare_ar0234.py` 與同目錄 README「AR0234 CAM0 候選建置」。

2026-12-03 America/New_York 09:56：使用者再次更換V0載板後，本輪UART6與嚴格host-key SSH重試PASS。核心仍rk1，boot5133fcd6-9761-4da3-a7a3-475ce93c2ff2，Wi-Fi MAC14:0a:02:3c:89:30，當次IP10.4.138.70/22；完整boot分區hash0df83ba8…5395與既有V0 Wi-Fi基線一致。本機只更新rk1 HostName為10.4.138.70，保留IdentityFile/HostKeyAlias/StrictHostKeyChecking。180秒有界觀察共7次SSH全成功，同一boot與IP，uptime264.66→444.66秒，dmesg之sdio_err/cmd queue crashed/cmd timed-out匹配每次均0；7次片內溫度31.461°C。這是閒置連線短窗，非壓力、長時、供電或散熱資格。新載板與上一失敗載板MAC不同，結果支持載板/模組相關性，不能定位供電、reset、SDIO信號或韌體根因。本輪未改板端boot/DT/driver、未重啟；AR0234仍未部署或取像，CAM0接入為使用者此前確認，換板後未新驗。證據 artifacts/camera-reference-frank-v1/local-access/{new-carrier-retry-summary.json,new-carrier-stability-20261203T145352Z.json,uart6-new-carrier-20261203T145047Z.txt}。

本輪補記上一載板負結果：MAC89:1c、bootfff9915d…9cb2曾聯網，但uptime182.650秒開始SDIO IRQ ret=-16，186.640秒send_pkt fail-16，191.596秒cmd timed-out，445.708秒起cmd queue crashed；NM仍connected且保留IPv4，sshd仍監聽，不能當有效資料通路。綁wlp5s0仍SSH逾時；一般路由走Meta但綁定路由走實體Wi-Fi，未證明代理導致此失聯。一次有界卸載/重載fdrv+bsp失敗，fdrv回No such device，dummy probe -123；正常重啟至44c4c67a…0f70後仍未驗DHCP成功。其失敗不能被新載板成功抹去。證據 uart6-after-ssh-timeout-20261203T143944Z.txt、uart6-link-path.txt、uart6-aic-first-crash.txt、uart6-aic-reload.txt、uart6-aic-after-reload.txt、uart6-after-wifi-reboot.txt、uart6-recovery-dhcp.txt，均在上述local-access。

以下為較早測試時點的狀態，當前接入以上段為準。

2026-12-03 America/New_York 09:27 V0基線實測PASS（本次啟動/聯網範圍）：UART6以linaro成功登入，bootfff9915d-5878-441f-a56e-7dd8f7069cb2，boot完整hash0df83ba8…5395與Wi-Fi基線一致；SDIO兩functions已枚舉，wlan0已連RM27-carrier-HKUSTGZ並取得10.4.176.93/22。ssh -B wlp5s0 rk1在既有嚴格host key驗證下成功exit0，boot ID與UART6一致；無需改HostName。MAC14:0a:02:3c:89:1c，不同於前一載板紀錄89:30，實體載板/模組對應需保留區分，不能將前後差異全部歸因boot還原。SoC單次45.307°C，未作相同條件電流/熱點/長時溫度比較。未測相機、IMU或飛控，未再重啟。證據 artifacts/camera-reference-frank-v1/v0-baseline-check-20261203T142745Z/{uart6.txt,summary.json}。下一步維持此基線，先準備AR0234兩data-lane適配和最小身份probe，不一次混改IMU/時間/estimator；UART6仍為登入口。

2026-12-03 America/New_York 09:20：依使用者「直接寫入」授權，原開發板USB Maskrom已實見；驗證RAM loader441e825b…dd25後載入RAM，GPT核boot LBA32768..163839/64MiB，僅write-partition boot恢復V0 Wi-Fi基礎映像0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395，write/reset均exit0。ADB Linux返回boot bcac4a36-fe54-44c7-bbbc-288a726a5acd，完整boot分區SHA256與目標一致，還原/原開發板啟動PASS；NM/SSH/UART6 active，單次SoC53.615°C，無wlan（此carrier DT停用原板PCIe Wi-Fi），V0實際啟動/SDIO/SSH及可比電流溫度尚NOT_RUN。使用者回報正常電流電壓，未提供數字/CV或CC，非實測電源資格。本次遵最新指示未先新取完整備份，已有與寫前整分區hash339a2273…ccadd一致的本機cam0-native.img供回退；既有資料/配置未另新備份。只恢復boot，未重寫U-Boot/GPT/rootfs、未移除IMU程式/原始資料；rootfs內舊相機診斷檔仍保留，不能稱整個系統乾淨重裝。AR0234未加入，OS04A10專用boot改動已退出。證據 artifacts/camera-reference-frank-v1/baseline-restore-20261203T142042Z/{linux-check.txt,write-receipt.json,runtime.dtb}。下一步正常關機後斷電換V0，以UART6查SDIO/當次IP，再驗SSH；不要先加相機。

**2026-12-03 America/New_York：使用者回報V0異常發熱，熱點尚不確定；停止板端上電／網路重試。** 已要求實體斷電並移除可能供電路徑，但使用者尚未確認斷電；不能聲稱已斷電。實際溫度、輸入電壓／電流、熱點、當次外設與載板boot均未知。剛才唯一變更是工作站SSH HostName，未寫板端配置，改IP不會直接改變硬體功耗。離線比對最後在原開發板讀回DT與原始原開發板runtime DT，CPU/OPP/調壓/thermal/fan共187個相關節點0差異；這只排查相對原始DT的更動，不能驗證目前V0運行狀態、基線適配性、GPIO衝突、驅動或電源電氣。證據`artifacts/camera-reference-frank-v1/local-access/thermal-config-review.json`。下一步先由硬體端定位熱點、核本次供電及周邊，量測輸入電流、5V核心與3.3V外設軌；不因SSH逾時歸因IP、Wi-Fi或宣告板損壞，不繼續盲刷/調壓/停用溫控。

**2026-12-03 America/New_York 08:33：使用者已換回V0，rk1 HostName已更新為10.4.176.93；當次接入BLOCKED。** 本輪只改工作站`~/.ssh/config`的`Host rk1`內HostName，User/IdentityFile/HostKeyAlias=10.4.132.191/StrictHostKeyChecking=yes均保留，檔案權限600，`ssh -G rk1`解析PASS。`ssh -B wlp5s0`對新IP3次皆8秒timeout/255、無登入；同網卡有界TCP新舊IP各5秒皆逾時，ceo3060對新IP22亦5秒TCP逾時。新IP是此前板端syslog證實的租約，不能因此宣稱目前仍持有該地址、Wi-Fi已啟動或系統故障。當次boot/SDIO/SSID/DHCP/doctor均NOT_READ，未改板端網路或boot/DT、未重啟/串口/飛控操作。證據`artifacts/camera-reference-frank-v1/local-access/carrier-return-{new-ip,ssh-retries,tcp,ceo3060-tcp}.json`。

下方原開發板診斷與DHCP換址為此前測量，不代表本次V0已成功連線。

## 2026-12-03 原開發板 Wi-Fi 與 V0 DHCP 換址診斷

**2026-12-03 America/New_York：Wi-Fi接入診斷，部分原因已確認。** 本輪本機ADB root登入原開發板（使用者確認無相機），boot ID `941acb8b-873d-4cc3-87ae-d02398b0dba8`，kernel6.1.141，boot SHA256 `339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd`。原開發板確有AP6275P Wi-Fi；目前carrier專用DT明確把`pcie@2a200000`與`wireless-wlan`設為`fail`，原始備份為`okay`，不能說原開發板沒有Wi-Fi。NM/SSH active，AIC module檔及carrier自動連線profile仍在。板端syslog最後16MiB及kernel log最後8MiB已唯讀取回並記hash；依append順序可見AIC/V0先取`10.4.178.206`，後來三個有AIC啟動區段取`10.4.176.93`，SSID仍`HKUSTGZ`，最後一段有5個AP association目標。可確認後來的舊IP重試存在地址錯配；不等於解釋昨晚最早或所有逾時，也未證明AP roaming造成DHCP換址。新IP最後一筆原始UTC為2026-12-03T12:46:06Z（07:46:06 America/New_York）；原始RTC回跳保留，不按wall clock排序推因果。當前核心在原開發板，尚未在V0對新IP做SSH驗證，未改`~/.ssh/config`、boot/DT/driver或重啟。主證據`artifacts/camera-reference-frank-v1/local-access/wifi-address-findings.json`、`syslog-inputs.json`、`wifi-offline-review.json`。

下一可驗步：保持現有原開發板ADB，先使用上述已取回證據確認診斷；之後回V0時只驗當次SDIO/租約及`10.4.176.93`，沿用既有host key，成功驗身份才更新rk1的HostName。若要讓原開發板Wi-Fi重新工作，必須使用匹配原開發板的配置，不能因V0的既有PCIe停用推定網卡損壞。相機目前未接，不做AR0234取像；不操作UART6飛控。

以下為具名歷史批次，不能把原開發板與V0網卡混為同一測試配置。

**2026-12-03 Asia/Shanghai 非鏡頭工作接入：** rk1仍指linaro@10.4.178.206，嚴格
`ssh -B wlp5s0`第二次登入成功，boot83fae532-a45c-4edf-9e00-e482d3ca0c65，
完整boot339a2273…ccadd；doctor PASS。完成暫時IMU身份及5秒raw記錄並取回PC，
sensor off／臨時SPI bus移除／UART3+CAN1 pinmux還原PASS，UART6 getty inactive且未開埠。
其後SSH連續逾時、未登入，較長採集未執行；當前接入BLOCKED，供電／IP／網路原因未知，
不能把最後成功的清理狀態當作離線期間持續觀察。一次詢問使用者供電/Wi-Fi/IP，保留host key，
沒有改網路設定、重啟、寫boot/DT或重刷。接入收據 `artifacts/rk1-noncamera/access-followup.json`，
IMU證據及重現入口見[載板README](../../deploy/rk3576/carrier_v0/README.md#icm-45686-有界診斷)。
以下為各歷史批次的當時狀態。


更新：2026-12-01。本輪獲使用者授權安裝 AIC 驅動、修改載板配置及板端調試。原開發板與 V0 載板是不同測試配置；本記錄不將開發板結果當作載板 Wi-Fi 驗收。

**後續新板入口：** [重做手冊與離線工具](../../deploy/rk3576/carrier_v0/README.md)。
使用者已決定 Type-C 問題由硬體組重畫，後續軟體調試先使用 SSH；不再把 Type-C
列為當前軟體待修項。改版載板的 SDIO／GPIO／SBU 必須重新核對。

## 最新狀態

2026-12-02 相機續測時，嚴格host key／綁wlp5s0的SSH仍成功，rk1仍10.4.178.206；最後boot13237a71…e1c8、boot hash339a2273…ccadd。使用者確認同款同批OS04A10後，H2恢復；PM暫時修正重套PASS，但4800單變量及PHY讀回後仍0bytes／DMA0／ECC2。沒有改網路、boot、DT或UART6飛控；getty仍inactive。詳[相機續測](openvins_camera_selection.md#同款模組確認後的-cam0-續測2026-12-02)，證據 `artifacts/rk1-os04a10-config/reference-resume-summary.json`。但收尾再次連續兩次8秒SSH逾時255、均未登入，目前接入BLOCKED、boot／PM UNKNOWN；上列active／idle只屬最後成功測試。失敗證據 `artifacts/rk1-os04a10-config/reference-resume-final-state.json`。以下接入／候選描述為各自此前時段，不覆蓋這次狀態。

相機 CAM1 配置候選及參考包取用見 [相機筆記](openvins_camera_selection.md#2026-12-02-參考包取用)。
原廠 sensor GPIO2_B1/B2 與 V0 Wi-Fi SDIO 衝突；候選改 reset 為 GPIO3_A4、移除 power/PWDN，尚未部署；原成功 boot 不變。

- **最新 SSH 重連實測：** 2026-12-02 使用者剛接 UART6 至飛控後，依要求以 `ssh -B wlp5s0 rk1`、BatchMode=yes、StrictHostKeyChecking=yes、ConnectTimeout=8 連續測試 3 次，3/3 身份驗證及登入成功；hostname=linaro-alip、Linux 6.1.141 aarch64，boot ID 均為 `23fb6447-e0c7-444a-959a-7b98fc94b052`。三次 ttyS6 getty 均 inactive；遠端最後 systemctl 命令返回 3 表示 inactive，不是 SSH 失敗。證據 `artifacts/rk1-ssh-retry-20261202T081637Z/summary.json`，passed=true 僅指本次三次 SSH 核對。沒有開啟串口、修改服務或向飛控發送資料；飛控通訊、硬體完整性與長時穩定未驗證。

**2026-12-02 最新恢復：** `ssh -B wlp5s0 rk1` 已成功登入，IP 仍為 10.4.178.206，boot ID `23fb6447-e0c7-444a-959a-7b98fc94b052`。實讀確認 ttyS6 被 root agetty 占用；已透過 SSH 執行 `sudo systemctl disable --now serial-getty@ttyS6.service`，回讀 inactive／disabled，`fuser /dev/ttyS6` 無占用。kernel console 仍為 ttyFIQ0，未改 DT／bootargs／飛控參數，未向飛控發資料。UART6 現為供飛控通訊準備的空閒埠，不再提供 Linux 登入。接線改正後的飛控通訊及長時穩定仍未驗證；不能由 SSH 恢復推斷先前錯接沒有損壞。證據 `artifacts/rk3576-usb-access/boot-investigation/rk1-uart6-getty-disabled-20261202.txt`。

**2026-12-02 接線核對：使用者確認沿用舊 M3C 線，且飛控側 5 V／GND 接反；供電來源／線路未隨換 UART 改變。** 這是使用者回報的實際接線錯誤，可造成短路／異常供電，與接飛控後 SSH 失聯相符；尚無電壓量測或損壞判定。已要求斷電拆下舊線。下一步載板單獨恢復 SSH，再停用 ttyS6 getty，重製只接 TX／RX／GND 的通訊線後分階段驗證。不能只換回兩根電源線後直接沿用四芯：載板 J501 pin1 是 3.3 V，飛控 UART 插座帶 5 V，兩個電源腳均不接。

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

2026-12-02 使用者更正：成功連線當次為 2S／520 mAh 電池供電，8 V／限流 2 A
可調電源是先前未連上的另一輪；未量得啟動壓降／CC 限流，尚不能確認是 2 A 不足。
接回 UART6 後取得 Debian login；從工作站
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

## 可調電源建議（2026-12-02）

已再次核對 V0 原理圖第 6 頁：VIN_EXT 標示 5–8.4 V，分別降壓至核心 5 V
與外設 3.3 V。使用者已用 2S 電池成功供電。僅核心／載板台架、不運轉馬達時，
下一輪可採 8.0 V、限流 3.0 A 作啟動餘量測試設定；這不是實測整板需要 3 A，
也不是新的電源／BTB 通流驗收。設定不超過圖紙 8.4 V。觀察啟動時 CV／CC 與
電壓／電流顯示；若持續 CC 或板端壓降，先定位負載與線路，不繼續提高限流。
圖紙的 5.5 A 是 5 V 電源級設計目標，不是可調電源輸入電流設定。

SSH 遙測只見離線 USB-C power_supply（0 V／0 A），無已確認整板輸入電流感測；
SARADC 原始讀數未配對量測節點與分壓，不能拿來當 VIN_EXT。實際輸入由電源
面板／外接電表觀察；啟動瞬間短壓降可能需要 Min/Max 或示波器捕捉。

補充實測回報：使用者確認可調電源顯示 0.35–0.5 A、約 3 W；之後以
`ssh -B wlp5s0 rk1` 登入成功，boot ID `7b359dc6-b686-44e3-afb8-3dcd08aef133`。
因此目前穩態負載可先維持 8 V／限流 2 A，3 A 不再是必要設定；不能將先前
SSH 不通直接歸因於 2 A 不足。接飛控後又失聯與後續電源線接反回報分開記錄。

## 載板 UART6 與 MicoAir743v2-AIO-35A 接線

2026-12-02 取得並核對 [MicoAir 官方手冊](https://micoair.com/zh/docs/flight-controller/micoair743-aio-series/micoair743v2-aio-35a-manual)
的接口說明圖、供電規則及 PX4 串口映射，並對照 V0 原理圖第 5 頁。
核心板透過既有 BTB 連載板，串口從載板 J501 引出。載板 UART6 編號不要求飛控
也使用 UART6；飛控 UART6 預設 RC，不能因同名就直接占用。

以下以飛控未被其他外設占用的 **UART4／TELEM2** 為例，按功能接線，不按線色：

| 載板 J501（UART6／ttyS6） | 飛控 UART4 |
|---|---|
| pin1：+3V3_EXT | 留空，不能接 5 V／12 V／VBAT |
| pin2：GND | GND |
| pin3：TX，核心輸出 | RX4 |
| pin4：RX，核心輸入 | TX4 |
| 無對應電源連線 | 飛控 5 V 留空 |

載板接頭 GH1.25／4 pin，飛控 UART4 接頭 SH1.0／4 pin，並非同一腳序標準。
飛控另有 UART1／UART6 共用六針接頭；若使用其中空閒 UART1，就以 RX1／TX1
替代上表 RX4／TX4，仍只用該口 GND，不接 5 V。實際插座方向與舊線導通仍須
逐根核對，不由插頭外形或顏色推定。飛控 UART4 是官方文件映射；板上實際
PX4 target、使用中端口、baud 與 MAVLink 設定仍需讀取核對。

兩板由各自正確的電源入口供電；同一 2S／8 V 電源可按供電設計分路至載板
VIN_EXT 與飛控 VBAT，不能由 UART 電源腳互相供電；此接線並未驗收帶馬達負載。
先全部斷電移除錯線，載板單獨啟動，恢復 SSH 後將
`serial-getty@ttyS6.service` 停用並核對無占用，再接已確認的三線與上電的飛控。
停用 getty 解決串口角色衝突；它本身不是 SSH 失聯的已證實原因。

官方 HTML／接口圖與取得時間、SHA256：本機
`artifacts/rk3576-usb-access/vendor/micoair743v2-source.json`；同目錄保存
`micoair743v2-manual.html`、`micoair743v2-manual.txt`、`micoair743v2-pinout.webp`、
`micoair743v2-uart4-detail.png`。V0 對照為
`data/hardware/rk3576_carrier_v0/raw/SCH_V0_2026-11-19.pdf` 第 5 頁。
本輪沒有重新上電、改板端服務／飛控參數、發送飛控資料或判定硬體損壞。

## 2026-12-02 相機候選後原開發板恢復

2026-12-02 使用者將核心板接回原開發板後：USB 實見 2207:350e Maskrom，匹配 RAM loader hash 441e825b…dd25 核對後載入，GPT 確認 boot LBA32768..163839／64MiB；僅 write-partition boot 恢復原始備份並 reset，兩命令 exit0。Linux ADB 恢復，uid0／kernel6.1.141，boot ID 09e2893b-9d21-47d8-bd52-b91f4f2bb12c；Linux 內完整 boot 分區 SHA256=f4b93d7ca46566ba7fbc8541f1d080ade025616da52c39919130706373cd9338，與原始備份一致，恢復 PASS。UART6 getty inactive，doctor PASS，camera／tracking／MAVLink NOT_CONFIGURED。未寫 U-Boot／GPT／rootfs，未動飛控。這是原開發板恢復，不是 V0 載板資格；目前原始 boot 生效，成功載板 Wi-Fi boot 0df83ba8…5395 仍保留但未啟用。相機候選 17932a13…6a43 的載板重啟後 SSH 失聯仍未定位，禁止原樣重試；boot-stage console／模組 pinout 與 lanes 尚未取得，相機 probe／取像 NOT_RUN。證據 artifacts/rk1-os04a10-config/recovery-result.json、restore-original-boot.log。下一步先取得早期啟動日誌並復審候選最小差異；再次寫 boot 前需確保可同時觀察／恢復，不把離線 dtc PASS 當可啟動證明。

本輪恢復後網路：原開發板 wlan0 自動取得 10.4.148.215/22，以原 host key 嚴格驗證 SSH 成功，boot ID 與 ADB 相同。依固定核心命名只更新工作站 ~/.ssh/config 的 rk1 HostName（10.4.178.206→10.4.148.215），未改 HostKeyAlias／驗證政策；ssh -B wlp5s0 rk1 重測成功。手動啟用既有 HKUSTGZ 1/wlan1 profile 曾等15秒逾時，未將此逾時算整體網路失敗；當前成功為 wlan0。此 IP 是原開發板當輪租約，不保證換載板後不變。

## 2026-12-02 相機修正版啟動驗證／待換板

2026-12-02 已準備換回 V0 載板測相機：修正版 boot SHA256 30f3f2c76e2a7fbdf29e10861868b11277003e347c2277d5cd7363c0e3d652ae，原開發板連續兩次正常重啟 PASS（boot IDs cad5b0e1-00bb-44ab-98cb-50d3dce4382e、5a88b8b1-6b78-4a3c-adaa-d5aa21ba89dc），每次 Linux 完整 boot hash 一致，USB ADB 恢復，UART6 getty inactive。新發現及修正：改名 sensor 的 __symbols__ 有兩處舊路徑，已修正並查所有符號可解析；與上一失敗候選 DT 僅差兩處符號值。不能據不同載板上的結果認定舊失聯根因已完全定位。固定 node offsets、kernel/resource、FIT hashes、CSI endpoint、dtc 58 warning 類別數量均 PASS；7組關鍵 Wi-Fi/SDIO/USB-PHY/PCIe節點與成功載板 boot 相同。實裝 OS04A10 driver 00.01.05 已在 I2C9/0x36 執行四-lane probe，未接相機條件回報 ID000000/ret-5，尚非有效晶片身份。原開發板用載板 Wi-Fi pinmux 時沒有 WLAN，不當作載板失敗；當前接入為 USB ADB，不能宣稱 ssh rk1 可用。使用者表示可接 DEBUG UART0，但目前尚未實見串口，沒有 UART0 日誌。候選仍診斷配置；模組腳序、lanes、曝光／取像與載板重啟資格未驗。下一步正常關機後使用者斷電換核心回自製載板，相機接既有下方22pin口，先不接飛控，恢復 Wi-Fi後確認 IP／既有主機金鑰，再唯讀 probe；成功後單幀及約10秒有界採集。證據 artifacts/rk1-os04a10-config/{symbol-fix-validation.json,devboard-symbol-fix-boot.json,devboard-second-boot.json,checks.json}。

## 2026-12-02 修正版相機配置 UART0 啟動確認

2026-12-02 DEBUG UART0 實測：ST-Link /dev/serial/by-id/usb-STMicroelectronics_STM32_STLink_004000664A00000156313848-if02 出現。先開 UART0 1500000/8N1 唯讀記錄，再透過 USB ADB 正常 reboot；45.543秒擷取98,840bytes（上限2MiB，未截斷），raw SHA256 3456cddd5083d9aa8ef9eaa926e3e47127bf1cd6ff11ab7015e42d3b52ef8da0。完整見 LPDDR5 DDR／SPL／U-Boot／Starting kernel／Linux6.1.141／Debian12／root shell，USB ADB恢復；新boot ID66615fdd-7da6-48d3-befc-682cd09af9c5，完整boot hash仍30f3f2c7…52ae。採集窗未見Synchronous Abort或Kernel panic，但有dp/ufs等周邊fallback/錯誤及未接相機的ID000000/ret-5，非warning-free；這些訊息未阻止本輪Linux啟動，未逐項定位原因。UART6 getty仍inactive，未向UART0/UART6傳送命令（正常reboot走ADB）。當前修正版原開發板啟動含早期日誌PASS，可進斷電換V0載板測試；V0啟動／Wi-Fi／相機ID／取像仍NOT_RUN，不把新日誌當前一失聯候選根因。證據 artifacts/rk1-os04a10-config/{uart0-symbol-fix-boot.bin,uart0-symbol-fix-boot.txt,uart0-boot-summary.json}。

關機狀態更正：systemctl poweroff返回0後USB ADB仍存在，回讀boot ID變為b1dc017f-1373-4816-80aa-28ec37d5ce5c、uptime不足1分鐘、systemd無pending jobs，表示關機請求後又啟動；原因未定位，不能聲稱目前已關機。不再重試poweroff，換板前須由使用者實體移除供電。

## 2026-12-02 V0回接成功與相機probe負結果

2026-12-02 換回V0載板實測：最初兩個IP皆逾時，使用者隨後確認忘上電，不能記成板端故障。上電後以既有host key嚴格驗證SSH成功，rk1=10.4.178.206，boot ID7668dc1d-c679-47b4-89d3-d6b0de2c4085；完整boot分區hash=30f3f2c76e2a7fbdf29e10861868b11277003e347c2277d5cd7363c0e3d652ae。只更新工作站rk1 HostName回該IP。載板啟動／Wi-Fi／SSH PASS，本輪未改boot／重啟／飛控。OS04A10 driver00.01.05在I2C9/0x36四lane探測ID000000、ret-5；10個media graphs均無OS04A10 sensor，身份FAIL／取像NOT_RUN。一次明確sysfs bind請求返回ENODEV19，期間核心出現兩輪probe日誌；有界觀察見GPIO4_A1切cam_clk2m0-clk2、24MHz enable=1，GPIO3_A4 reset實讀低→高並在probe失敗後釋放。這是軟體狀態，不是時鐘／供電／排線的電氣量測；default pinstate警告不代表時鐘pinmux沒有執行。UART6 getty仍inactive。尚不能判模組壞／腳序相容／實際lanes或下方座身份。已向使用者詢問完整模組型號/購買來源與實際CAM0/CAM1或J301/J321標示，等輸入；下一步核對pinout/排線方向/插座，依需要量測3V3、MCLK/reset/I2C，不盲改DT、不直接錄影。證據 artifacts/rk1-os04a10-config/{carrier-return-ssh-probes.json,carrier-reprobe-observation.json,carrier-return-topology.json,carrier-return-result.json}。ST-Link被動12秒收到1481bytes關機文字，但實體端點未確認，不當載板本次boot證據。
