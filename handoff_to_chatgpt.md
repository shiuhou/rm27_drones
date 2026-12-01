# RM27 自主任務暫停與程式審查交接

## UART6 串口登入已配置（2026-12-01，America/New_York）

依使用者「配一下」，透過原開發板 USB ADB 為 `/dev/ttyS6` 建立專用 `/etc/systemd/system/serial-getty@ttyS6.service.d/override.conf`：

```ini
[Service]
ExecStart=
ExecStart=-/usr/sbin/agetty -L -8 --noclear 115200 %I vt100
```

執行 daemon-reload 與 enable --now，修正參數後 restart。本機 vendor 的共享 getty template 是直接 root shell，本次 ttyS6 專用覆寫改用正常 agetty 登入，不修改共享 template／UART0。linaro 帳號有密碼，未讀取或更改密碼。

首個 --local-line=always 參數不被板端 agetty 接受，曾重啟且保持 9600；已改為支援的 -L，移除 noreset。最終直接核對服務 enabled／active，agetty PID 4169、運行超過 1 分鐘、NRestarts=0；stty 實際 115200、cs8、無 parity、1 stop bit、無 RTS/CTS 或 XON/XOFF。原 ttyFIQ0／USB gadget 仍 active。未修改 bootargs、DT、韌體或重啟整板；未做實體 UART／ST-Link 收發驗證。

Linux 啟動後 UART6 可提供登入，帳號 linaro、使用既有密碼；這不是 DDR／U-Boot／kernel early console 遷移。ST-Link VCP 端設 115200 8N1 無流控，板 TX→VCP RX、板 RX→VCP TX、GND 共地；只接匹配電平，不接供電腳。正式角色若將 UART6 用於 PX4 通訊，須先停用此 getty，避免兩個程式爭用。

撤回本次設定：`sudo systemctl disable --now serial-getty@ttyS6.service`，刪除本次專用 override.conf 後 `sudo systemctl daemon-reload`；不刪除其他覆寫。尚未 commit／push。下一步是 USB 轉串口實接驗證，成功後再換載板對照。

## 串口 console 實測核對（2026-12-01，America/New_York）

使用者接回原開發板並要求查詢。USB ADB 序號 25424509c9c7cb95 登入成功；同時嘗試舊 IP SSH 回報 Connection refused，以下結果來自 USB ADB。僅唯讀，未修改板端。

`/proc/cmdline` 為 `earlycon=uart8250,mmio32,0x2ad40000 console=ttyFIQ0`；`/proc/consoles` 確認 ttyFIQ0 啟用。Device Tree fiq-debugger 的 serial-id=0、baudrate=1500000，pinctrl phandle 指向 uart0m0-xfer；debugfs 確認 GPIO0_D4／D5 被 fiq-debugger 佔用。serial0 alias 指向 0x2ad40000。標準 serial0 node 雖 disabled，FIQ console 已實際啟用，不代表 UART0 沒工作。chosen/stdout-path 不存在。

UART6 node 0x2ad90000 為 okay，pinctrl 為 uart6m0-xfer（GPIO4_A6／A4），debugfs 與 dmesg 確認 ttyS6 驅動已綁定；與自製載板原圖的 UART6_M0 接線方向相符。它目前不是 kernel console，也未在本輪取得物理 UART 收發證據。Linux earlycon 與正常 console 均使用 UART0；未擷取 DDR loader／U-Boot 的實際串口輸出，不能把 Linux 核對當成所有早期階段的證明。

結論：UART6 安靜不能判斷板子未啟動。若要沿現有 UART6 插座提供 Linux 登入／啟動後診斷，需另行配置 ttyS6 的登入服務；這不會自動搬移 DDR／U-Boot／kernel 全部日誌。本輪只查詢，不啟用服務、不改 bootargs／DT 或重啟。

自製載板接入對照（2026-11-30，America/New_York）：使用者回報已換板。主機僅見前一台 Rockchip 裝置斷線，lsusb 無 2207 裝置、ADB 清單為空；額外監看 USB 事件 20 秒無新增事件，原 IP 10.4.134.105 的 SSH 連線逾時。先前原開發板 ADB 成功保留；新載板目前 USB 接入未成功，尚不能區分核心未啟動、USB 接線／CC／VBUS 或系統與載板配置不匹配。未改板端設定，未重提電容項；下一個有判別力的證據為匹配調試 UART 的啟動日誌及供電／啟動狀態，不能把 UART6 直接當 boot console。

原開發板 USB 對照（2026-11-30，America/New_York）：使用者確認目前接的是開發板。本輪主機 ceopc 枚舉到 2207:0006 Rockchip rk3xxx，序號 25424509c9c7cb95；以 adb -s 指定該 USB 序號成功執行 hostname／uname／id／ip，讀到 linaro-alip、Linux 6.1.141 ARM64，USB shell 為 root。UDC 為 configured／high-speed；Wi-Fi IP 10.4.134.105，SSH 同時成功。這證明目前原開發板的 USB ADB 通路可用，不是自製 V0 載板驗收，也未證明兩次測試的線材／電腦埠完全相同。板端未改設定。下一步以相同線材和主機埠對照自製載板，斷電換板後再核對 USB 枚舉／ADB；Wi-Fi 適配仍待確認。

## 自製載板 USB／Wi-Fi 接入準備（2026-11-30）

本輪透過 `linaro@10.4.134.105`、匹配舊主機金鑰完成唯讀檢查：主機 `linaro-alip`，Linux 6.1.141 ARM64，Device Tree model 為 YR-rk3576。尚未確認已換上自製載板，不能視為新載板實測。

USB ADB 已配置 `USB_FUNCS=adb`，usb-gadget.service 開機啟用、adbd 正在運行，gadget 綁定 `23000000.usb`；USB0 為 otg，FUSB302 在 i2c 2-0022。UDC 當時為 `not attached`。本機已從 Google 官方下載 Platform Tools，ADB 37.0.3 可執行，路徑 `artifacts/rk3576-usb-access/platform-tools/adb`；`adb devices -l` 尚無裝置，USB 接入未驗證。板端配置未修改。

現有 Wi-Fi 是 `wl` 驅動、DT 指定 ap6275p，wlan1 連上 HKUSTGZ；兩個保存的 HKUSTGZ profile 分別綁 wlan0／wlan1 且 autoconnect=yes。在 /lib/modules、/usr/lib/modules、/lib/firmware、/vendor 的搜尋未找到 AIC／8800 驅動與韌體；不據此證明所有位置均不存在。自製載板圖紙為 BL-M8800DS2／SDIO，不能承諾搬板後自動連線，需核對驅動／DT／實裝。

使用者選擇也可直接 Type-C 接 shiuhou 工作站。下一步是使用者完成斷電換板、按硬體供電方案上電並接資料線後，檢查 USB 枚舉 → ADB shell → Wi-Fi 介面／連線 → IP → SSH。目前不重啟、關機、刷機、改 DT 或啟動飛控。電容項仍依硬體組回覆無需處理。

新增 ZIP 已定位為 `data/hardware/yr7635_rk3576/raw/YR7635-RK3576.zip`（使用者訊息中的 yr3576 為路徑誤記）；只列出相關成員並取出兩份指南到 ignored artifacts，未執行包內工具或刷入映像。包內有 YR7635 核心／主板規格與參考設計，完整配對審查待接續；不能再概括為未收到 YR7635 文件。

## 自主任務 main 發布完成（2026-11-30）

使用者後續授權「push，能推main就推main」，已在隔離worktrees完成三倉非強制快進發布並核對遠端SHA：
- root：`a1c5ff54c5c67caaef7c028fb53d3d06d9edee37`。
- Sim：`1a1efa1d7b9cd9f1b26b3bbd9394b4a2d0a5f226`。
- PX4：`27869732bda43128a27412b5902e376bbf5e3ff4`。

root釘選上述兩個component；未推送新的遠端工作分支。原dirty checkout分支、index、來源WIP和原始證據保持；
發布版排除未驗證batch候選、goal前JSON/deepcopy效能改動及無關研究。普通Reference必要owner來源保留原SHA，
發布版planning serializer避開未發布runner且拒絕複合Reference；原工作檔未被這些發布調整覆寫。

發布檢查：root332個不同測試PASS＋34subtests／38SKIP（執行顯示340，8項報告測試重複選入不重算）；
Sim219PASS／1SKIP；PX443PASS＋wheel／隔離安裝smokePASS。額外舊契約5項實際FAIL，為3項缺原始日誌／錄製、
2項缺RL專用interpreter，對應資格BLOCKED；未改弱測試。新閉環SITL、live-view及硬體NOT_RUN。
長程goal已由使用者清除，本次只是獨立發布，不恢復實驗；batch仍是原本機未資格化候選。


更新：2026-11-30 Asia/Shanghai。使用者明確將長程 goal 設為 **PAUSED**，並要求「完成手上的工作，檢查 goal 以來寫的代碼是否冗餘」。已停止自主推進，root＋三個 subagent 完成另外指定的只讀冗餘審查；沒有新測試、物理比較或飛行。RK3576 開發板關機，未重試 SSH。所有來源仍為本機 WIP，沒有 commit／push／部署／真機韌體、參數或操作變更。

研究目標保持：ASM2 142 g（含線材與螺絲）＋PX4＋RK3576，原首飛 1 m 高、沿起飛機頭方向前進 3 m、固定 yaw、同平面降落。長期路線為視覺取得目標接觸板、受控接觸、分離、恢復飛行與估測及重獲。現有數值模擬資格不能轉為真機資格，綠燈標記與接觸板分開。

## 審查結論

**確有可收斂冗餘，但沒有發現平行控制器或重複的整套任務生命週期。** 歸屬依 `onboard/.agents/runs/autonomy_01/baseline.json`、`before/`、原活動 PLAN 及實際 callers 核對，不把整個 dirty HEAD diff 當成本 goal 新增。涵蓋機載任務／reference／時鐘／傳輸、PX4／Sim fixture、G0 規劃接點與診斷產物；非全倉所有研究程式的審計。細項與恢復接點只維護在 `onboard/.agents/plans/PLAN.md` §0。

| 項目 | 實際證據與建議 |
|---|---|
| 待驗證候選已接主路徑 | `components/rm27_drone_px4/rm27/autopilot/px4/runtime.py:324` 會自動使用 `components/rm27_sim/rm27_sim/autopilot/first_flight.py:700` 新 batch。軟體檢查已 2 Sim＋7 PX4 PASS，但 native 等價／效能比較 **NOT_RUN（0/160 steps）**，不是已隔離或已資格化的改進。下次來源版執行前須完成驗證或撤回候選。凍結 wheel 未受影響。 |
| 多餘任務雜湊計算 | Sim `first_flight.py:845` 先組 route payload／hash，`:974` 在首次發布 config 前必定重算覆蓋；只需保留座標登記後的一次。 |
| 重複來源讀取 | `rm27_exchange/px4_planning_scene.py:200` 已驗全部來源，`:270` 呼叫的 helper 又在 `:79` 讀同 145 個 native 來源，該錄製共 97,424,829 bytes。應收斂同一呼叫鏈，獨立入口仍需驗證，無須隱藏 cache。fresh-run 馬達 journal 收尾也讀兩次；獨立重評價的核對不能刪。 |
| 可縮短的條件分支 | `onboard/python/first_flight_mavlink.py:423` 和 `first_flight_identity.py:46` 以四條分支傳既有 API 可選參數，可直接傳具名參數。UDP／serial 新增 TIMESYNC 排程和 native adapter 的 navigation-flags 判定亦有小幅重複，可共用單一函式，無須框架。 |
| 舊診斷入口會覆寫收據 | `onboard/.agents/runs/autonomy_01/native_performance.py:78` 直接覆寫同名 JSON，腳本只產生最初 200 steps，現有收據另含後續 60 steps 及 collision inventory。不可當完整重現入口直接重跑；原證據保留。 |

三種 Mission 實際共用 `Mission`／`operate`，兩種率任務共用 `RateHandover`；`SavedReferenceTracker` 消費原 Non-RL `ApproachTracker`，這些拆分有實際職責。G0 離線預測重算是獨立一致性核對，不能為合併兩行公式而取消。失敗 Python／C 碰撞 filters 沒有 production 引用，其來源與唯一 FAIL 證據及後續重用 helper 綁定，應保留。三個 wheel 是不同凍結版本；`before/` 是原有 WIP 歸屬證據。15 個 `.pyc` 共 244,908 bytes 可再生，但此次未刪。MuJoCo source 約 187 MB、build 約 84 MB，candidate `.so` 仍 symlink 到 build，不能整批刪除。此次審查沒有修改上述程式或資料，僅同步既有記錄。

## 暫停時已完成與未完成的工作

**PASS：被動規劃 context／靜態場景接點。** `px4_planning_inputs.py` 將同 capture 原 native state／TIMESYNC proof、決策時刻預測、原 parent reference 和實際 motor prefix 接為明示離線輸入；模型 activation 非旋翼量測，未知 delivery 不補造。Run04 trace1131／saved8.89 s 使用 8,932 applications，四顆 activation 約 0.34871 N，施加中的 4 ms 區間正確拒絕單值。`SceneClearance` 接受 compiled model／明示 body／私有 static pose／world transform，`px4_planning_scene.py` 綁來源與 plate／lamp。另一份 native01 靜態檢查從 7,308 geoms 建成 3,750 query geoms、保留 15 pads／25 target+backings；沒有將 Run04 飛機接到 native01。真正 terminal query **BLOCKED／NOT_RUN**，仍缺同 target 場景的 reference capture。收據 `onboard/.agents/runs/autonomy_01/px4_planning_context.json` SHA `816371b6f417523975b1f9de679e7d97e16abb5637e2d5bcad9a75fe3800d318`。

相關驗證為分次檢查：完整 snapshot／consumer 47 tests＋157 subtests PASS；前置 carriage servo 導致 HIL index 不等 actuator ID 的新案例先 FAIL，修正後受影響 3 tests＋6 subtests PASS。31 個 distinct geometry 案例 PASS（先 27，再修正舊測試替身後 4）；scene 10 PASS。只有 Non-RL 一行測試 harness 接受額外 context 參數，沒有更動其核心／研究 plan 或啟動 producer。

**效能改善有證據，但原 1 ms 資格 FAIL。** 官方 MuJoCo BVH commit `ad247ce0c8b852a004e3b4cac0ad3b7dbd1fae63` 的六行修正在隔離同 flag build 的 80 步配對中，使完整 step＋forward 平均 5.867369→1.312395 ms、P95 6.488479→1.359745 ms，快 4.4707 倍；狀態／有序接觸／力全部 exact。三 engine 共 240 steps。原 wheel worker 收尾錯認 native timer 必須 null，原 process pointer 未記錄，故原 FAIL 保留；後兩 worker 的載入／callback 核對 PASS，不能回補舊證據。比較收據 SHA `775eaff6d07ad6e555a1bdb58b893162d5e563263e0f2537d7dce9ff886ac354`。共用 venv／registry／firmware未改，引擎未正式採用。

接續的 4-substep batch 候選已完成程式與上述 9 個軟體檢查，最終比較 driver 審查尚未完成，暫停前沒有啟動物理比較、沒有結果檔。候選保留四次原 1 ms mj_step，只在 4 ms application 末端 refresh；ImageRuntime 逐步接觸觀測及 ContactPlant 保留原路。該設計預計可省重算，但現在仍不能宣稱收益或等價；`compare_mujoco_batch.py` 是 19,679-byte 未執行診斷。沒有新 SITL、live-view 或硬體工作。

繼承且未重跑的 Run04 headless flat numerical flow_no_mag **PASS**：任務 51.663473 s，原 4 cm／1 s＋2 s hold，39 樣本最大三維誤差 8.703478 mm <10 mm；167 native decisions／proof、16,727 actual motor applications完整；全 armed flow/range，ULog 0 dropout，正常 landed/disarmed。原 1 cm 數值近地假設仍在；真 MTF 範圍的停地 aiding FAIL、原場地 stale_position FAIL、接觸事件／恢復與實機資格未解。原完整首飛 1 m／3 m 和簡化視覺 PASS 只限各自具名配置。新跨機因板關機 BLOCKED。

root `9ea8051`／PX4 component `539ce74`／Sim `8821440`，firmware clean v1.17.0 `d6f12ad1c4`、原首飛 config SHA `972472833fe0cb6110277e7a603784d41d15db4b2b0ea14be6e681eac5b2d869` 不變。下一步是使用者決定恢復後完成／撤回 pending batch，再按上述具體清單做小幅收斂，不能自動恢復長程試驗。下方硬體尾段逐 byte 保留，屬另一任務。

## RK3576 V0 附件歸位與 RM27 任務里程碑

更新：2026-11-30（America/New_York）。最新使用者轉述硬體組「电容不用管」：已解除電容項的待辦／上電阻塞，不再追查或安排更換；這是硬體組回覆，不是新增實測結果。先前使用者要求「先放倉庫對的位置，有什麼衝突之後再解決」。本輪完成三份 RK3576 V0 原始附件的倉庫內存檔、索引與完整性核對，已知圖紙差異延後處理。下方保留既有 M0～M9 任務層里程碑及繼承證據；它們不取代正式 ONB 編號、驗收門檻或活動計畫，不授權執行。

## 本輪資料交付

固定入口為 `data/hardware/rk3576_carrier_v0/README.md`；同目錄 `manifest.json` 保存原附件路徑、大小與完整 SHA-256，`raw/` 收錄 `SCH_V0_2026-11-19.pdf`、`20261129-225257.jpeg`、`20261129-225247.jpeg`。共 **3 檔、1,144,620 bytes**，副本與原附件逐位核對一致，原附件保留不動。原 PDF SHA-256 仍為 `34b05bdf2384efbba77e5db1a4080ca087121a70714c7e27406a3e1942638af4`。

沿用總倉硬體資料慣例，raw 是 Git 忽略的本機資料，README／manifest 可版本管理；本輪沒有 commit／push，GitHub clone 不會自動取得原始附件。已同步 `docs/REAL_HARDWARE.md`、`docs/REPOSITORY_MAP.md`、原感測計畫 §0、`report.md` 與本固定交接檔。`RK3576/` 的既有 vendor 手冊及歷史 M3C 資料保留原位置。

先前發現的 5 V「3×47 µF 備註／3×10 µF 圖值」、3.3 V「S0 備註／S3 使能接線」及 YR7635 核心配對缺項，保留於 `docs/REAL_HARDWARE.md`，電容項現依硬體組回覆無需處理，其餘按使用者要求延後解決；本輪未重新判讀、修圖或上電。資料歸位完成不代表硬體驗收。

## 起點與最終目標

使用者已確認目前配置的基本手飛／光流穩定，作為 M0 基線。最新本地感測計畫另記錄實板已到但尚未通電，H0 PARTIAL；圖紙指向 YR7635 核心與 ICM-45686，實裝、完整型號、供電差異及最終載荷仍待核對。這些是本輪閱讀到的既有記錄，沒有重新檢查實物或日誌。

現行平台為 RK3576＋PX4，VIO 首個基線為 OpenVINS。目標是視覺取得固定目標接觸板的有效相對估計，以指定相對姿態和機身指定接觸墊受控接觸，分離、恢復穩定飛行及估測，再於同一架次重新取得目標並重複。綠燈只是視覺標記；光點方位不等於板面距離／姿態。M3C 等為歷史；返庫精降、多機及完整 SLAM 不是這條任務路線的必要前置。

## 任務里程碑

| 編號 | 里程碑 | 完成條件 | 目前證據範圍 |
|---|---|---|---|
| M0 | 穩定手飛基線 | 基本濾波／PID、光流飛行穩定；保存相符韌體、參數、安裝與日誌 | 飛行表現由使用者確認；資料封存及最終載荷覆蓋未於本輪核對 |
| M1 | 新核心板與整機可運行 | 實物／供電問題釐清，上電啟動、系統、散熱、儲存與日誌正常；新增裝機載荷的影響已複驗 | 新板未通電；H0 PARTIAL |
| M2 | 核心板—飛控鏈路可用 | 先 RK3576→PC SITL，再真飛控台架，核對遙測、座標、時間、控制權、接管及失聯退出 | 本機 fixture 已有軟體結果；新板鏈路待驗，歷史開發板證據不移植 |
| M3 | 光流基本自主任務 | 在確認條件下完成起飛、停穩、短程移動、停穩、LAND 與 observed disarm；能正確退出異常 | 具名 PC 診斷條件 PASS；真近地範圍案例 FAIL，實機待驗 |
| M4 | 真實 Camera＋IMU 資料鏈 | 正確 raw 資料、來源時間／軸向／單位、固定安裝與相符標定，能錄製及回放 | 新板真實資料鏈待驗 |
| M5 | 真實 VIO 可用與融合 | PC 離線→RK3576 回放／live→旁路記錄→座標／時間／reset／品質驗收→PX4 融合與基本飛行複驗 | 幾何轉換已有軟體結果；真實資料、品質、融合與飛行仍待驗 |
| M6 | 完整非接觸視覺任務 | 搜尋／辨識、對準、接近、保持有依據的間距、退出與重獲；目標丟失處理可驗證 | 具名 PC 合成標記＋已知地圖條件 PASS；真實板面估計與實機待驗 |
| M7 | 單次完整接觸循環 | 指定接觸墊／姿態合法接觸、無禁止接觸，完成分離及飛行／估測恢復 | 完整 PX4／實機接續尚未資格化；既有 Non-RL 局部證據有限定條件 |
| M8 | 同架次重複任務 | 恢復後重獲目標，再完成第二個完整循環；中間不人工重設任務或估測 | 待驗；兩個循環只是整合里程碑 |
| M9 | 任務可靠性 | 依事先確認的任務條件、樣本數與成功標準，評估不同起點、光照、電量、遮擋／擾動，保留全部失敗與分母 | 尚未形成完整實機可靠性證據；本輪未指定新數值門檻 |

依賴關係：M1 後，M2／M3 與 M4／M5 可並行。M6 的早期視覺對準可使用已驗收的光流定位，只有需要 VIO 的部分才依賴 M5。接觸／恢復的模擬研究可同步進行；M7 的實機採用則需相符感知、動力、幾何與 PX4 控制接口資格。M7 完整循環通過後再驗 M8，之後依 M9 判定可靠性。眼下直接下一個硬體里程碑是 M1；近期自主能力交付是 M3，感知資料交付是 M4。

## 既有查讀與繼承結果

前批里程碑整理讀取 `report.md`、兩份 Onboard 活動計畫與固定交接；以下保留其繼承結果。本輪存檔只核對資料目錄慣例、原附件／副本、索引與受影響文件，未重新執行或審閱自主實作。

最新報告記錄以下結果，均為繼承證據，本輪沒有重跑或重新核對原始 artifact：

- `artifacts/autonomy-first-flight-03/summary.json`：無羅盤、1 cm 診斷光流的 headless 原生閉環 65.223 s 完成既有 1 m→3 m→LAND／disarm；非真機近地或絕對航向資格。
- `artifacts/autonomy-first-flight-mtf/summary.json`：8 cm 光流下限條件在 5.157 s 以 `preflight:navigation_invalid` 退出，未解鎖。保留此 FAIL，不被 M0 的使用者手飛回報或診斷 profile 成功覆蓋。
- `artifacts/autonomy-visual-02/summary.json`：完整非接觸視覺閉環 74.888 s，891 幀／875 有效 bearing；距離來自已知地圖＋PX4 位置，並使用簡化發光標記與 1 cm 診斷光流，非純視覺定位或實機驗收。
- native VIO 原生四元數與安裝／世界幾何轉換已有軟體檢查；不能繼續概括為完全沒有轉換實作。缺少真實 tracking health／covariance、時序與標定時仍 INVALID／UNKNOWN，live 融合未資格化。
- 原場景鏡片重獲回放 0/22 FAIL；僅改 renderer emission 的配對條件為 18/22，均無物理步進，不能升格為接觸後控制資格。完整接觸接續仍有估測、事件及直接馬達→PX4 接口缺口。

## 交付、驗證與授權

本輪修改限於上述資料副本、metadata、raw 忽略規則及相關入口／摘要。驗證包含三檔逐位與 SHA-256／大小核對、manifest 完整性、相對連結及 Git 忽略範圍。其他任務的活動計畫、硬體 JSON、正式 SPEC／ROADMAP、程式及 Git HEAD／index 保留。M0～M9 沒有新增能力驗收、任務預算或發布狀態。

新程式測試、headless／live-view、閉環 SITL、影像回放、上電、採集、標定、部署與真機飛行均 NOT_RUN；沒有新的定量實驗結果。本輪不擴大其他活動任務的授權，也不執行 Git 發布。

本次存檔已完成；電容項無需處理，其餘圖紙差異由使用者後續安排，未解項不作存檔阻塞。恢復硬體調試時再沿原感測計畫核對 M1 的實物與首次上電前提；既有本機自主實作仍由其原活動計畫管理。參考：`docs/REAL_HARDWARE.md`、`onboard/.agents/docs/ROADMAP.md`、`docs/MILESTONES.md`、`docs/INTEGRATION.md`；這份派生清單不替代各處正式驗收與證據。
