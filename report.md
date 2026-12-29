## 2026-12-28　Tracking T28 單前視合成閉環

## 工作站發布與驗收

[工作站基準 6edecde](https://github.com/shiuhou/rm27_drones/commit/6edecde) · [Offline Checks](https://github.com/shiuhou/rm27_drones/actions/runs/52427763266) · [版本與責任表](docs/REPOSITORY_MAP.md) · [重建方法](deploy/vision_lab/README.md)

2026-12-29 發布回收驗證涵蓋七個子倉釘選、830 份工作站來源、六個專案 wheel 與 53 個實驗模組。主機 Tracking 80 項、工具 10 項、CTest 13 項和 VIO 336 項通過，缺 rosbag2_py 跳過 10 項。另有 56 項選測，範圍重疊。上述本機驗證與 GitHub CI 分開。ASM2 v1.0.0 核對 3,539 份檔案並載入 142 g 機體，零物理步進。先前 897 份來源的未發布工作樹快照包含其他開發內容，兩份清單不可互換。

同一套實驗入口仍需各自的影像、IMU、標定與原生執行檔。這次文件修訂沒有新增飛行、板端或感測效能結果。下一個整合決策取決於實機同步與計算延遲證據。

[重定位與飛行比較](docs/notes/perception_lab.md#t28-固定板面碰撞失視與重新定位)　主倉 `bd936bd`、Tracking `bfd713d`、Sim `7f934dd`。舊 04 在分離前中止。T28 三版從同一起點與種子出發，均達合格接觸、淨空和分離。dev01 缺新速度依據，dev02 在煞停時重啟離板，只有 dev03 完成穩定、續飛和 2 秒保持。封存物理記錄確認法向首觸 0.06990 m/s，首段 10.9 ms，兩段共 18.6 ms。分離距首觸 362.8 ms，725.5 ms 後進入一秒穩定窗，最大法向退距 26.40 cm，最終定位誤差 4.44 mm。機上只推斷事件，無法確認接觸墊或物理時長。

25.900–26.210 s 以 IMU 短時推算，26.350 s 確認重定位。原始 VIO 在起點座標的末端誤差為 278 mm，板面相對定位並未解決長程漂移。工作站目錄 `artifacts/vision_lab_t28_01/`。隔離版本重播 dev03 的 6,258 筆控制輸出相符。適用於 142 g ASM2、臨時機庫屋頂、替代圖案、已知起始朝向與單一場景。長場地評分不套舊起點 2 m 框，無 GT 或外部里程計供控制。未接 PX4、真機、實體鏡頭或 16 格評分，尚待跨起點驗證。

## 2026-12-28　Onboard 發布至 GitHub main

這批提交以 `934981c` 為基底。`29ab3f1` 加入十種可組合位置任務動作、共用任務入口、回放和閉環驗證。`175ce26` 修正 ASM2 模擬下降速度限制，保留 20 秒降落確認上限。使用方法見[任務索引](onboard/MISSIONS.md)，提交及遠端測試狀態以 [main 歷史](https://github.com/shiuhou/rm27_drones/commits/main/)和 [GitHub Actions](https://github.com/shiuhou/rm27_drones/actions/workflows/offline-checks.yml)為準。

本次在隔離副本重跑 Onboard 測試，補齊原生模組和錄製後 678 項全過。可攜環境 32 項單元測試與 269 項 pytest 通過，缺少 reference-04 的一項跳過。本機補齊後同組 pytest 270 項全過。另驗證六套合成任務及九種故障反應，八個故障情境仍判原任務失敗。六份設定預設皆關閉執行。本機紀錄位於 `artifacts/reviews/onboard-main.Flp2xE3Z/`。

下方為各輪當時的結果。這輪沿用先前的 PX4 閉環和真機紀錄分析，沒有新增飛行、部署或寫入飛控。發布範圍排除 Non-RL 的同期修改、硬體資料、原始日誌和子倉版本變更。

## 2026-12-27　ASM2 與真機降推對照

本輪重讀同版 PX4 v1.17.0 `d6f12ad` 的既有紀錄。ASM2 慢降前饋為 0.10 m/s。接地後位置目標仍向下移，垂直速度迴路逐漸降低推力。11 趟從持續接地至推力指令降到 0.10867 的中位數為 5.324 秒，比例與積分項的近似計算為 5.3244 秒。將模擬下降速度上限從 0.70 再提高至 1.50 m/s 的既有對照，這段只差 16 ms。

30 份不重複真機 ULog 中，12 份有 AUTO_LAND，3 份設定為 0.30 m/s。由飛控記錄的近地垂直速度接近零算起，`move1`、`move2`、`12` 的推力指令分別經 2.40、2.49、1.96 秒持續降至重建門檻 0.234。ASM2 按同一觀測方法為 5.34 秒。真機無物理接地真值，三份均有漏記。只有 `move1` 的後段未見 kill，近地停穩後約 5.42 秒才記到 landed，7.68 秒後四路電調持續回報零轉速。

本機證據在 `artifacts/reviews/real-landing.pzfMQPBB/`，含 `README.md`、`inventory.csv`、`timeline.csv`、`results.json` 與 `landing-comparison.png`。獨立重算兩表、結果及圖逐位元一致。這次只分析既有資料，未改控制程式、參數或 Non-RL，未新增飛行或部署。

## 2026-12-27　ASM2 降落確認

**六配方全部重新通過，從 LAND 到收到落地與上鎖確認最慢 16.800 秒。** 原本最慢 19.352 秒，20 秒上限維持不變。11 對相同任務逐趟縮短 2.448–2.652 秒。解鎖至離地時間和實際接地速度均接近原值。

原本接地後，PX4 位置控制器的向下速度需求被限制在 0.36 m/s，推力指令約 7.86 秒才降到落地判定門檻。現在只調整 [ASM2 本機模擬入口](rm27/experiments/asm2_mission.py) 的 `MPC_Z_VEL_MAX_DN`，從 0.30 改為 0.70 m/s。接地後約 5.32 秒達到同一門檻。慢降指令維持 0.10 m/s，PX4 的約 3 秒落地確認和 2 秒自動上鎖均保留。這個上限同時作用於該模擬實例的其他下降指令。

主倉 `c923fe9` 加工作目錄，沿用 PX4 v1.17.0 `d6f12ad`、MuJoCo 3.12.0 和 ASM2 v1.0.0。私有 KVM 共跑 44 趟，包含 11 趟正式重驗和 33 趟對照、診斷與故障試驗。正式重驗 30 段真值保持、6,009 筆決策與 5,998 筆輸出通過。狀態回報延遲 1 秒，舊設定超時、新設定 17.800 秒完成。光流中斷 7 秒仍判任務失敗並上鎖。0.80 m 單趟確認需 18.852 秒，較高終點需另驗餘量。

[詳細結果](onboard/.agents/docs/ROADMAP.md) 和本機 `artifacts/reviews/asm2-landing.kTqMJ5CP/` 的 `summary.json`、`landing.png`、`guest/out/`、`final-sources.sha256` 對應本次驗收。主倉 1,122 項測試和 1,181 項子測試通過。沒有改動 Non-RL、共享 Sim、飛控韌體或實機參數。未部署、未發布。以下 G0–G6 的 19 秒結果保留作修正前基準。

## 2026-12-27　Onboard G0–G6　組合任務與閉環驗證

本輪在主倉 `c923fe9` 和既有工作目錄完成 [Onboard 任務入口](onboard/MISSIONS.md)。十種動作用一個步驟索引，傳輸與記錄各自共用。既有五配方 1,884 個快照及 2,177 次模擬呼叫與原版一致。`mission_shadow.py` 只讀 Non-RL 已凍結的 reference-04，重算 150 筆診斷和封包一致，未接管輸出。未改 Non-RL。以下均為本輪本機複核，無真機或發布。

| 範圍 | 實測結果 | 證據 |
| --- | --- | --- |
| 理想跟隨與故障反應 | 六配方 6/6，九個故障反應 9/9，當中八次原任務失敗保留 | `cli-release/`、`observations-release/` |
| PX4 SIH 原生 quadx | 具名和自訂往返各六趟，12/12。36 段最短連續合格 3.78 s，5,949 筆決策一致 | `verified-sih-n/`、`verified-sih-p/` |
| PX4 與 ASM2 v1.0.0 | 六配方 11/11，30 段真值保持，6,011 次決策和 6,000 次位置輸出重現 | `verified-asm2-o/`、`g5-o-landing.json` |
| 主倉回歸 | 1,113 過及 1,181 子測試過。Onboard 單跑 672 過。無資產 CI 複本 263 過及 1 跳過，含本機紀錄選測 264 過 | `root-complete`、`onboard-complete`、`ci-release`、`ci-release-selected` |

[驗收與保留失敗](onboard/.agents/docs/ROADMAP.md) 詳列兩套模型的限制。PX4 v1.17.0 `d6f12ad` 在隔離 KVM 執行。SIH 往返仍需三段真值水平和高度誤差同時各 ≤ 0.15 m 且連續 ≥ 3 s。先前遠端僅 2.94 s 的試驗保留失敗。ASM2 用 MuJoCo 3.12.0 合成光流和測距，綠燈用模擬方位，未驗證相機。`g5-q` 額外注入光流中斷，0.4 s 任務完成，7 s 原任務失敗、只送一次 LAND。ULog 記錄短暫 DESCEND 並最終上鎖。ASM2 從 LAND 到程序收到落地上鎖確認最慢 19.352 s，20 s 時限餘量 0.648 s。建議先在模擬中量化落地判定與回覆延遲。

證據目錄 `artifacts/reviews/onboard-g0-g6.QnL9spV4/` 的 `summary.json` 彙總驗收，`final-sources.sha256` 核對本輪版本。未部署、未寫飛控，沒有真機性能結論。以下為歷次結果。

## 2026-12-27　PX4 SIH 水平漂移與完整往返

本機主倉工作目錄，開始時為 8731630，期間主倉前進到 c923fe9（Non-RL 文件）。[完整驗證入口](onboard/MISSIONS.md#完整往返驗證) 使用原生 SIH quadx 10040、GNSS、IMU 和測距高度參考。兩份原配方各完成一次閉環往返。起飛至 0.60 m，北向位置參考以 0.40 m/s 前進 1.20 m，再返回起點，自動降落並上鎖。表中時間為各自 HOLD 內，水平和高度真值誤差同時各 ≤ 0.15 m 的最長連續秒數。原需求每段 ≥ 3 秒。另在每個 HOLD 給控制器 3 秒收斂才啟動原計時器，故實際停留更長。

| 配方 | 起點 | 遠端 | 返回 | 一致決策 | 探針耗時 |
| --- | ---: | ---: | ---: | ---: | ---: |
| roundtrip | 3.20 | 5.60 | 4.44 | 531 | 45.337 s |
| custom | 5.98 | 3.34 | 5.82 | 523 | 45.364 s |

先前失敗架次 sih.qNcFP9Vf 在首段 HOLD 的側向指令沒有變化，真值 Y 相對起點的均方根偏差為 0.888 m。舊配置下 SIH 有推力時的 IMU 噪聲和估計器配置不匹配，位置目標固定仍產生實際側移。新模擬設定與起點鎖定方式下，兩次偏差為 0.101、0.083 m。兩趟均無 ULog 缺包、飛行中位置重置或 failsafe。自訂版模擬氣壓計在解鎖前和飛行中各逾時一次，測距高度融合、飛行中 XY 與 Z 有效旗標均保持。

證據在主倉 `artifacts/reviews/sih-drift.Ta83OBzd/` 的 `khz-roundtrip`、`khz-custom` 以及 `rms-output`。對照組 `pair-*` 的流程與回放雖通過，返回真值僅 2.44 和 2.16 秒，保留失敗。本機位置相關選測 177 過，主倉全測 1,002 過及 1,181 子測試過。僅驗證上述 SIH 樣本，未推論重複成功率、ASM2、機載光流或實飛能力。未部署。以下保留較早各輪結果。

## 2026-12-27　機載位置動作組合

[自訂序列](configs/rk3576/custom.json) 支援起飛、懸停、前進、返回及降落。共用 [任務核心](onboard/python/mission_steps.py)，原配方的輸入與動作名稱維持相容。[操作說明](onboard/MISSIONS.md#修改任務與通用動作) 包含 Python 與 JSON 用法。主倉 8731630 加工作目錄，160 項任務選測、997 項主倉測試與 1,181 個子測試通過。選測包含在全測中。四個舊配方合成輸入重驗 1,459 筆快照、1,686 次模擬 MAVLink 呼叫一致。

在本機 PX4 原生 SIH quadx 測試三段各停 3 秒的自訂往返，三趟均達外層 100 秒時限。SIH 心跳記錄已改用機載主模式解析，第三趟 1,757 筆決策收據都顯示 OFFBOARD，返回後 706 筆有 613 筆水平超過 0.15 m，未完成末段連續停留。清理後 PX4 已落地上鎖，任務仍為失敗。三趟以相同記錄輸入對照舊往返決策共 5,338 筆，目標、降落及成功旗標均一致。資料位於 `artifacts/reviews/mission-actions.A2KCrlBd/`。未驗證真實光流與實機，未部署。

另測只在遠端停 3 秒的五動作序列（sih.A74WOYbW）。1,735 筆 SIH 收據與決策嚴格回放通過。97.85 秒請求降落，收到接受回覆，100 秒探針停止時尚未收到上鎖確認，之後 PX4 日誌和 ULog 顯示落地上鎖。保留原始 workflow_passed=false。決策層已通，完整閉環驗收仍未通過。

## 2026-12-13　任務修復、CI 和 RMUC2026 封存

主倉從 `95cbd88` 整理到 `8c37c8b`，分開提交前置依賴、位置配方與預檢、封裝、回放、跨程序與舊場景修復。[任務說明](onboard/MISSIONS.md)區分被動觀測、決策回放和落地證據。[RMUC2026 封存](docs/archive/rmuc2026/README.md)保留原路徑和 137 項檔案清單。

本機隔離副本完成 32 項契約測試和 151 項 CI 選測。掛入原始素材後，原 18 項及擴展的 187 項回歸都通過，兩組有重疊。僅按 Git 指標取得的 `rm_mjcf` 缺 ASM2 目錄，場景 XML 含舊絕對路徑。重驗使用本機 `907d628` 的 ASM2 目錄及 v1.0.0 資料、舊場景路徑對應、原始錄製與離線重建包。未變更 gitlink，未發布原始資料。先前 976 項全測屬含其他修改的工作目錄。這次未重跑完整主倉、SITL 或真機。

## 主倉整合結果（2026-12-11）

f8b0整理為研究00b44c5、硬體bd69656、機載d08181b、文件b5b51d0並已合入主repo astra/research。並行Non-RL提交50599af保留。主repo既有first_flight／測試等未提交版本與dirty子模組未覆寫，新增簡化任務已加入；Git備份refs/backup/rm27-main-at-merge-20261211與stash保留。合併後433項Non-RL PASS；機載188 PASS／1 FAIL（既有保存參考source SHA不符，相關三檔與合併前完全相同）。這是提交與整合交付，不宣稱全倉測試、SITL或真機合格；未push。

## 工作樹整理與主倉整合準備（2026-12-11）

本輪使用者明確授權提交f8b0工作樹並合併主repo，保留原有修改。源分支 codex/rk3576-mission-integration-20261211；研究／硬體／機載／文件分組提交。主repo既有123個檔案變更已建立Git備份refs/backup/rm27-main-before-20261211與本地tar/hash快照；dirty子模組不操作。Non-RL已有主repo較新工作，整合時保留，不以舊工作樹覆寫。
驗證：Onboard完整450 PASS／45 SKIP；Non-RL五個受影響測試檔430 PASS。較廣onboard+contracts初跑22 FAIL／587 PASS／55 SKIP／59 ERROR（含subtest計數）；契約失敗包含缺歷史錄製資料及來源身份／契約斷言，未宣稱全倉綠燈。詳細輸出在.agents/runs/merge-delivery-20261211。本輪提交不改變既有SITL FAIL或實飛資格，不推送遠端。

## 往返 SIH 實測（2026-12-11）

新版MissionSteps由mission_sitl送入PX4 SIH，結果FAIL：100 s內未完成第一段3 s HOLD_HOME，連續在原水平／高度0.15 m容差內最長2.573 s，沒有MOVE_OUT／MOVE_HOME。recipe期間最大水平估計誤差1.250 m、高度誤差0.261 m；其根因尚未隔離，不冒充實機物理誤差。超時清理LAND後另外確認落地上鎖，原始summary passed=false不改寫。PX4 d550969466／1kg SIH GPS原生模型，SIM COM_RC_IN_MODE=4；非142g ASM2、非RK1光流。probe獨立起飛，因此沒有驗證simple_hover板端爬升前饋。
證據 架次（本機歷史路徑 `artifacts/flights/sitl/roundtrip-20261211.lraWnBD4/analysis.json`）：trace／summary／config、ULog、參數／firmware／來源與manifest俱存。資料保存規範見onboard/MISSIONS.md；本輪無硬體、部署、飛控真機參數修改。

## Onboard ↔ Non-RL 文件同步（快照 2026-12-10）

本次完成雙向閱讀／接口索引：[docs/INTEGRATION.md](docs/INTEGRATION.md#onboard-non-rl-cooperation)。兩邊 README、AGENTS、DESIGN、ROADMAP 及任務／倉庫地圖均可到達；實際程式調用以 reference_tracking→Non-RL tracker／codec、PX4 state adapter、G0 protocol 為入口，MissionSteps 為獨立純位置動作，不假稱已接接觸／恢復控制。
本次驗證限文件連結、符號與內容一致性，未重跑飛行或算法測試。下方81 PASS為先前本地軟體證據；Non-RL O13採現存筆記／export記錄，default-off／zero-physics，native改善未驗證；ignored活動計畫在此工作樹缺失，沒有推定其他工作樹最新狀態。未改程式、參數、部署、實驗預算或component export。

## 任務架構重審與修正（2026-12-10）

本次先重現3個FAIL：未取得視覺目標返航仍報成功、降落失敗決策可被後續樣本恢復、ROUTES未控制移動後正常轉換。已修正並擴充回歸，simple_hover／mission_steps／visual_mission合計81 PASS。終態固定，Decision.success、summary.mission_completed與降落確認分開；replay與SIH probe同樣採用成功語意。四份位置起飛JSON刪除4個未生效姿態爬升鍵，視覺配方刪除未使用的固定前進距離。未改爬升速度／前饋數值，未部署／實飛／重跑SIH。下方72 PASS為前次收斂紀錄。

## RK3576 任務架構收斂（快照 2026-12-10）

本次核驗：72 項目標測試 PASS（simple_hover、mission_steps、visual_mission）。hover／forward／roundtrip／green_standoff 共用 MissionSteps；Hold、MoveTo 與 ROUTES 集中停留、移動和順序，移除 simple_hover 舊 forward/hover 計時分支及新配方獨立發送出口。保留共用垂直參考／前饋，新增四配方經 Hover.tick 的 mock MAVLink 全流程與交接前饋測試。歷史姿態起飛的懸停離帶後改為重計；不是全行為無差異重構。設定與修改入口見 onboard/MISSIONS.md。

本次未部署、未實飛、未重跑 SIH。繼承證據：artifacts/mission-implementation/roundtrip-sitl、green-sitl 的 passed 均 false；真實影片曾處理 120 幀（58 量測、58 預測），來源校準／同步仍未資格化。本次不改寫這些負結果，也未完成真實 Tracking producer。四任務本地軟體路徑統一不代表真機資格。

# RM27 全倉庫研發進度與研究背景

10 cm 分段爬升已接入 first_flight，rk1 臨時部署 /var/tmp/rk1-flow-integrated.gbZvnpjV。第二次板端 check 即時 cs_opt_flow=False、xy_valid=True，旗標新鮮度通過；整體仍因 rc_unavailable、system_unhealthy、px4_prearm_not_healthy 未通過。配置 execution_enabled=false。尚無新版飛行或閉環驗收。證據 artifacts/rk1-flow-integrated-xdiWyJ42/recheck.json。

log100.ulg 手飛 Position 對照（時間相對 ULog 起點）：5.421 s 向下測距 2 cm；7.258 s cs_opt_flow=True；7.420 s 首筆超過 10 cm 的測距為 20 cm，xy_valid=True；7.445 s 光流 aid source 回報 fused=True。最高已記錄 90 cm，30.410 s 回到 6 cm，30.497 s cs_opt_flow=False。跨越附近測距樣本相隔約 2 秒，無法定出融合瞬間的原始距離。log103 自動任務未觀測到相同過渡。原檔 SHA256 6f8ba1ebccbb545bcb3bc303116a64455d6f2fa7861eaf085cc350449d9d76dd。本次僅分析，未改機載程式或飛控設定。

log103.ulg：1532.802 s local_position_invalid、offboard_control_signal_lost 同筆成立，1532.813 s failsafe/ALTCTL。位置型 Offboard 訊息最後在 1532.800842 s；RC 未失聯、使用者模式意圖維持 OFFBOARD。EKF 光流融合全段未啟動，離地偵測至保護前的 3 筆向下測距均 0.02 m。1536.905 s 著地，1538.910 s 落地鎖定。原因定位至水平位置失效，近地測距不變的物理原因仍未查明。原檔 SHA256 e1497389311d6832c8d01a1a11c1e82fec0c18f1eccd80e0e09f77149b078141。

操作者確認沒有主動切換 Altitude。任務最後觀測到 ALTCTL，觸發來源尚未判定。

操作者目測首次系留任務確有離地，高度估計不足 10 cm。TAKEOFF 期間向下測距記錄維持 2 cm；相對 TAKEOFF 首筆 NED z，最大估計上升 0.3 cm，最大指令上升 31.3 cm。8.95 秒 ALTCTL 原因待確認。

首次真機系留自動任務於 2.97 秒進入 TAKEOFF，8.95 秒飛控回報 ALTCTL，任務進入 TAKEOVER。測距最高 0.02 m，未證實升高至 0.5 m；未進入 HOLD 或 LAND。事後唯讀確認 POSCTL、已著地、已鎖定。退出 Offboard 的觸發來源尚待飛控 ULog 與現場操作核對。證據 artifacts/tether-result-co9F4z23/summary.json、trace.jsonl。

0.5 m 原地任務軟體閉環驗收通過。同版本 PX4、MuJoCo 數值光流與動態測距，任務在 40.70 秒 COMPLETE，飛控回報著地且已鎖定。先前固定 2 cm 測距的 SIH 試驗因追蹤偏差中止，原因未獨立隔離。真機地面預檢、CH5 切換已驗證；系留負載電壓與水平定點由使用者確認。現場可安排首次系留自動起降測試；尚無實際自動飛行結果。本次未啟動真機。證據 artifacts/flow-mission-2qJ7Jn2r/flow/summary.json。

使用板端修正版的 0.5 m 原地任務配置進行合成狀態機驗證：正常流程 COMPLETE；在 0.21 m 移除心跳後 FAILED/stale_heartbeat，停止輸出；只移除位置時送出一次 LAND 並以 stale_position 結束。理想跟隨輸入，未執行物理模擬或真機起降。既有 SIH 另行證實控制流中斷後轉 Position。證據 artifacts/rk1-mission-replay-m8Z8SJta/result.json。完整修正版與 PX4 的閉環起降尚待驗證。

同版本 PX4 d6f12ad1c4 本機 SIH、模擬 GPS 與有效遙控，COM_OF_LOSS_T=1、COM_OBL_RC_ACT=0。模擬起飛後中斷 Offboard 串流，1.26 秒後收到已解鎖 Position 心跳，5 秒觀測結束仍在 Position。真機光流及系留未驗證。證據 artifacts/sih-loss-MAh0Dy4e/result。

拆槳鎖定實測：CH5 高檔 2006，65.637 秒確認 OFFBOARD 並停止位置串流，6.032 秒後仍回報 OFFBOARD。無 STALE 或 RESET。原始記錄 artifacts/rk1-loss-audit-dQXYbdAF/log。PX4 d6f12ad1c4 的 failsafe/framework.cpp 在未解鎖時回傳 Action::None，因此此次完成鎖定觀測，解鎖條件下的失聯保護仍待驗證；先在同版本 SITL 驗證。

2026-12-08 拆槳、鎖定台架以配置的心跳逾時 2.5 秒測試 CH5。29.84 秒通道值 2006，30.16 秒回報 OFFBOARD；32.26 秒通道值 982，33.12 秒回報 POSCTL，台架停止輸出，共 530 個位置目標。地面模式交還 PASS；控制串流中斷、空中接管及系留動力未驗證。原始記錄 artifacts/rk1-ch5-config-AqnM0NfA/log。

已將貼地起飛前判定改為新鮮著地回報與速度模長 ≤ 0.12 m/s。首飛相關測試 108 通過、1 跳過。板端 check 收到 2910 包，結果 ['vehicle_not_stationary']；全程未執行飛行。證據 artifacts/rk1-landed-check-Ru2fqmME/result.json。系留動力、接管及失聯驗證仍未執行。

2026-12-08 拆槳連續訂閱 PX4 estimator_status_flags instance 0，收到完整 12 筆（靜止 4、非靜止 8），相鄰來源樣本間隔 0.094–1.005 秒。操作者確認量測期間機體沒有移動；8 筆 False 是飛控旗標讀值，不能據此認定機體曾移動。本次未致動，仍未放行；系留動力、接管與失聯測試未執行。證據 artifacts/rk1-rest-stream-OuR569kU/stream.jsonl。

2026-12-08 首飛未放行。rk1 在獨立暫存目錄透過固定的 MAVLink shell listener 查詢實際靜止旗標，單次 check 收 3626 包，身份與當下預檢 PASS。後續 20 秒拆槳觀測（前 3 秒不計）253 次取樣中有 22 次缺少有效靜止證據。尚未證明連續解鎖前准入。使用者確認系留動力、遙控接管及失聯降落尚未測試。未執行 run --execute。原始結果 artifacts/rk1-rest-check-U7wY2Cxo/recheck.json、stability-final.json。

2026-12-08 重試：嚴格 SSH 主機金鑰比對成功。rk1 的 /dev/ttyS6 設回 921600 後，透過既有 MAVLink shell 查詢 PX4 estimator_status_flags，收到 cs_vehicle_at_rest=True、cs_in_air=False、cs_rng_hgt=True，PX4 報告這筆資料距查詢時約 0.952 秒。證據 artifacts/rk1-rest-read-6NNhFRnM/listener.txt。這是一次真機診斷讀取，任務程式仍缺連續、有來源及時效檢查的靜止輸入。未解鎖或執行飛行。

2026-12-08 無槳可調電源量測。使用者量得貼地飛控參考高度 10 mm。原地候選配置 0.5 m、水平 0 m、最低 6.6 V、execution_enabled=false；與原始 config.json 分開。最新板端 check 收 2559，發 10 個身份讀取請求，韌體與 MAV_SYS_ID 比對 PASS；預檢唯一錯誤 near_ground_at_rest_required。手抬記錄按 10 mm 基準和首筆 NED z 重算，達 0.15 m 的估計器封包 flags 計數 {303: 10}。供電電壓 7.877–8.081 V。實機起飛、系留動力測試均未執行。證據 artifacts/rk1-ground-check-k42eXCQ3/measured-result.json、measured-check.json、lift.jsonl。

2026-12-08 工作樹已將近地靜止要求限於起飛前至 ARM 確認，TAKEOFF 起繼續檢查相對水平位置及有效測距。onboard 測試 376 通過、45 跳過；本輪未部署，尚待無槳／系留驗證。

2026-12-08 使用既有 SSH 主機金鑰連上 rk1（10.4.136.86）。UART6 921600 唯讀檢查：板端既有程式收到 1688 包；工作樹候選版在獨立暫存目錄收到 1455 包，兩次均發送 0 包。候選版拒絕原因 near_ground_at_rest_required, ground_reference_not_configured。電池門檻 6.6 V，identity profile 缺失，水平任務仍為 3 m。飛控端截圖曾顯示靜止，rk1 尚缺獨立即時靜止訊號。首飛未放行。證據 artifacts/rk1-rx-PLwKe768/live.json 和 candidate.json。

2026-12-08 首飛暫停。rk1 唯讀 check 收 3274、發 0、電池 8.03 V，地面參考缺失，身份 profile 未設，水平任務距離仍為 3 m。匹配 commit d6f12ad1c4 的 ESTIMATOR_STATUS.hpp 直接輸出 solution_status_flags，EstimatorStatus.msg 的 bit 7 為 constant position，真實靜止旗標另列 CS_VEHICLE_AT_REST。尚無實際起降資格。證據 artifacts/rk1-preflight-4NZ7wgI5/live.json。

本輪在工作樹修正 MAVLink 靜止誤判。CONST_POS_MODE 單獨出現時拒絕貼地准入；尚缺能持續取得飛控 cs_vehicle_at_rest 的板端來源。補齊鎖定版本的 PX4 adapter 後，tests/onboard 共 376 passed、45 skipped。SSH（含綁定 Wi-Fi）逾時，ADB 無裝置，本輪未部署、未執行真機 check 或飛行。


2026-12-08 真機地面零點與身份核對。rk1 以修正版重播本次唯讀地面快照，測試偏移 0 m，鎖定 local NED z=-0.0210831 m。連續三個地面視窗有兩個缺 at-rest，連續鎖定資格未通過；無指令發送。先前 AUTOPILOT_VERSION 的 uid2 與 12月5日 log101.ulg 的 sys_uuid 相符，版本 1.17.0、提交前綴 d6f12ad1c4 對應。正式身份與地面參考配置仍未寫入。證據 artifacts/rk1-ground-zero-haw3U6rk/。


2026-12-08 用放平後的地面快照離線替換電壓：6.599 V 觸發 battery_voltage_low，6.600/6.601 V 通過電池項。離線 OFFBOARD 已解鎖情境進 ABORT_LAND，產生 land 請求。地面零點只在測試中以 0 m 偏移鎖定起始 NED z，後續位置變化 1 cm 時保持固定；板端仍未配置。真機只查詢飛控版本，收到系統/組件 1/1 的 AUTOPILOT_VERSION，vendor/product 7052/54。身份白名單尚未獨立核准。沒有實機低壓、降落或負載驗證。證據 artifacts/rk1-low-voltage-XKPp3OWb/{replay,identity}.json。


2026-12-08 rk1 地面電池門檻。依使用者指定，將板端 /var/tmp/rm27-onboard/config.json 的 min_battery_voltage_v 設為 6.6 V（2S 整包）。以貼地修正版臨時入口做 8 秒唯讀 check，電池 8.009 V，sent=0，剩餘 CHECK 原因為 ground_reference_not_configured。獨立身份檢查仍回報 identity_profile_missing。本次驗證上電時的門檻讀取，未測負載下低壓反應。證據 artifacts/rk1-battery-check-iIGeZDHN/live.json。


2026-12-08 放平並連接遙控後，經 Wi-Fi SSH 在 rk1 做 12 秒 receive-only check。收到 3898，程序發送 0，斷線 0。final_state 為 POSCTL、已落地、未解鎖、RC/prearm/system 正常、傾角 0.72°、電池 7.99 V。距離讀數有效 2 cm，現行近地判定引用 8 cm 光流下限。三項 CHECK 原因為近地距離、低電壓門檻未配置、地面參考未配置。身份 profile 仍缺。當時 USB ADB 未枚舉。證據 /home/shiuhou/Projects/rm27_drones/artifacts/rk1-level-check-YBfaSeTT/check-ssh.json。


2026-12-08 載板首飛前唯讀檢查。ttyS6 921600，飛控 sys/comp 1/1，12 秒收 3894、發 0、斷線 0，CHECK 未通過。未解鎖且在地面，傾角約 24.9°，RC 與 POSCTL 未確認，PX4 prearm/system health 未過。電池 8.021 V，電壓門檻及地面參考未配置，identity profile 缺少。另取 10 秒，光流 quality 45–49、距離 2–3 cm，各 100 筆，RC_CHANNELS 0。此輪驗證接收方向，未測反向或致動。證據 /home/shiuhou/Projects/rm27_drones/artifacts/rk1-ground-check-J8lGLwgL/{check.txt,flow.json}。下一項為保持未解鎖、水平與遙控器接通後複測。


2026-12-08 V0 載板接入實測。rk1 冷上電後經 USB ADB 讀回完整 boot 002afbe4c4cae198a840e654eafc5a9ad8c40169e5a33796824afbd5a2d0bf61，FUSB302 在 I²C6 綁定，UDC configured。wlan0 取得 10.4.136.86，嚴格主機金鑰 SSH 與 ADB 同為 boot ID 90739f02-86c8-4966-a7a5-990299c75d0f。臨時載入 cam0_clock.ko 後，GPIO3_D7 pinctrl 選上 CAM0，Linux 時鐘為 24000000 Hz、enable count 1，兩介面實測仍可用。模組僅本次啟動有效。未量測接頭波形或取像，未操作飛控。來源、編譯與板端讀數見 /home/shiuhou/Projects/rm27_drones/artifacts/rk3576-usb-access/typec-i2c6-candidate/carrier-live-KyNRfLQE/。


2026-12-08 在原廠開發板單獨測載板 Type-C/Wi-Fi 映像。重啟後由 UART0 在 Linux 6.1.141 核對完整 boot SHA256 002afbe4c4cae198a840e654eafc5a9ad8c40169e5a33796824afbd5a2d0bf61，boot ID 68051901-2382-41f5-b7de-ac2ce05dfadd。I²C6 的 6-0022 已綁定，port0 存在，USB gadget 綁定 23000000.usb，UDC 為 not attached，主機 ADB 未枚舉。未重現合併候選的 U-Boot Data abort。現有基線已留在 rk1。下一步在 V0 載板測此相同映像的 USB 和 Wi-Fi，之後再單獨驗證 CAM0 時鐘。未測飛控、相機或載板。本次證據 /home/shiuhou/Projects/rm27_drones/artifacts/rk3576-usb-access/typec-i2c6-candidate/devboard-control-etinYRWo。


## 2026-12-07 rk1 開發板恢復

載板合併映像 566902a6 在開發板的 U-Boot 報 Data abort，PC 4028249c。已經 Maskrom 僅恢復 64 MiB boot，Linux 6.1.141 讀回原廠 SHA256 f4b93d7ca46566ba7fbc8541f1d080ade025616da52c39919130706373cd9338。開發板 USB ADB 與 Wi-Fi SSH 在同一 boot ID 通過。載板 USB 資料、Wi-Fi 與相機 MCLK 並用仍待驗證。原始證據在 /home/shiuhou/Projects/rm27_drones/artifacts/rk3576-usb-access/recovery/devboard-restore-MIuqk8gG/ 與同一 artifacts/rk3576-usb-access 下的 debug-coldboot-ymrucR2Q.bin。


2026-12-05 Asia/Shanghai：Type-C PD 控制器修正已完成實板驗收。依載板圖紙，FUSB302 應在硬體 I²C6（1.8 V；USB_CC_SCL/SDA；GPIO2_B7 中斷），原 DT 卻置於 I²C5。以 V0 無相機基線 `0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395` 建立並離線驗證候選，只移動 `/i2c@2ac50000/fusb302@22` 至 `/i2c@2ac90000/fusb302@22`，保留 I²C5 的 RTC／GPIO 擴展器；I²C6 使用 `i2c6m0-xfer`（GPIO0_A2/A5）。DT 語義差異、FIT hash、kernel/resource 保留及 dtc 警告 971/971 均 PASS。先備份 rk1 原 boot（64 MiB，SHA256 `0df83ba8…5395`），寫入候選後全讀回 SHA256 `002afbe4c4cae198a840e654eafc5a9ad8c40169e5a33796824afbd5a2d0bf61`，重啟後 Wi-Fi／SSH 恢復；`6-0022` 實際綁定 `typec_fusb302`，OF 路徑和 `/sys/class/typec/port0` 均指向 `2ac90000.i2c/i2c-6`，`5-0022` 不存在。UART6 getty 維持 disabled/inactive，沒有飛控參數或控制訊息變更。這完成軟體路由與 driver 綁定驗證，不等同外接 Type-C 裝置的 PD／USB 資料功能已驗收；相機、IMU 時間鏈、VIO 與飛行仍按原計畫。

2026-12-05 America/New_York：依使用者要求先停用相機路徑、準備飛控台架。由OS04A10 boot339a2273…ccadd切回已保存V0無相機基線0df83ba8…5395，分區尺寸/目前hash/目標hash核對後寫入及全讀回PASS；UART6 serial-getty先disable/now，避免與已接飛控的MAVLink搶占。重啟後boot5a032376-b56c-4738-8c5a-a8556da61fcb，wlan0=10.4.138.70/22，SDIO AIC8800D80枚舉與firmware ready、SSH PASS；getty disabled/inactive。對/dev/ttyS6設定115200 8N1無流控後被動5秒讀取0 bytes，未取得MAVLink心跳，不能宣稱飛控已連通；可能仍需核飛控供電、TX/RX/GND、baud或飛控端串口設定。未發送任何飛控控制/參數/定位訊息。證據為本次SSH輸出及既有boot hashes；下一步先做有界MAVLink被動接收診斷，不啟動自動飛行。

2026-12-04 America/New_York：依使用者明確要求恢復OS04A10測試。五個歷史IP有界TCP檢查僅10.4.138.70回SSH；嚴格host-key登入PASS。由無相機基線0df83ba8…5395恢復原四線CAM0 boot339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，核分區/備份/目標完整hash，寫入及全讀回PASS，正常重啟後boot8f71aa23-e542-4509-b228-807863b5ebe7、SSH及完整hash PASS。開機probe及一次8-0036定點probe均ID000000/ret-5，未綁定；不是過往ID530441狀態。test pattern與取圖NOT_RUN，不能套用固定subdev4（現為CSI接收器）。目前實體是否已換回OS04A10/CAM0待使用者確認；未再改lane/PM/供電/IMU/時間/飛控。證據 artifacts/rk1-os04a10-config/restore-test-pattern-20261204.json。板端保持此OS04A10測試boot；AR0234仍為產品相機選擇，本次僅依授權暫時回測歷史模組。

以下記錄限較早測試時點。

2026-12-03 America/New_York 冷啟動對照完成：相機保持接著，板端完全斷電後上電，仍使用V0無相機boot基線0df83ba8…5395。UART6登入PASS，boot5e3a7d3a-6622-4b05-9e80-e02587494274；AR0234 module/I²C節點不存在。mmc2在400/300/200/187.5kHz四次初始化均Timeout，無wlan/IP；SoC單次41.615°C。這排除只由AR0234 driver執行或軟重啟殘留造成，支持相機接入與載板共用電源/電氣/接觸互動，仍非直接量測根因。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{baseline-camera-attached-cold-uart.txt,baseline-camera-attached-cold-summary.json}。下一步停止反覆改driver，量測相機接入前後3.3V、I²C上拉與Wi-Fi供電/RESET；相機身份與影格仍NOT_RUN。

2026-12-03 America/New_York 相機接著/停用配置對照：使用者裝回相機後boot88743764…7616、AR0234候選fb9d1a7b…ef970再現無wlan/SDIO四次初始化逾時及sensor probe -110；第一個SDIO逾時4.681秒早於driver載入7.581秒。核對64MiB分區、原始基線備份0df83ba8…5395和現候選回退副本後，僅boot還原V0無相機基線，寫入/全分區讀回PASS。systemctl reboot後bootfff7356d-6f41-40a6-988d-4d850f937b42、基線hash一致，無ar0234 module/8-0010節點，但SDIO仍四次初始化逾時、無wlan；UART6可登入，SoC單次48.999°C。這是軟重啟對照，不能排除接相機後的電氣/鎖存狀態延續；相機保持接著的基線冷啟動仍NOT_RUN，尚不能宣告載板設計故障。當前板端停留無相機配置，driver及候選映像保留。下一步保持相機接著，實體完全斷電再上電，從UART6核SDIO；此後才決定硬體量測。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{camera-reattached-uart.txt,baseline-control-write-uart.txt,baseline-camera-attached-uart.txt,baseline-camera-attached-summary.json}。

以下均為較早測試時點，當前boot以上述無相機基線為準。

2026-12-03 America/New_York 拔相機對照：使用者回報已拔相機並重新上電；UART6登入PASS，boot4b08d4d9-4e9f-4229-ba34-6491b949a5fa，完整boot仍fb9d1a7b…ef970（與接相機失敗時相同）。SDIO兩functions枚舉、wlan0連RM27-carrier-HKUSTGZ，IP10.4.138.70/22、MAC14:0a:02:3c:89:30；嚴格host-key之ssh -B wlp5s0 rk1成功exit0，同boot ID，當次未匹配SDIO timeout/crash。SoC單次35.153°C，不是受控溫度對比。支持相機接入與故障相關，但一次拔除加重啟仍不能排除間歇性啟動問題，未定位共用電源/電氣根因。未改配置。相機ID與影格仍未成功；下一步先核CAM0模組供電與pinout/電平並量測，不盲改Wi-Fi driver。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{no-camera-wifi-uart.txt,no-camera-wifi-summary.json}。

2026-12-03 最新實測：UART6 115200成功登入rk1，boot ID 371a25cc-3c3b-46d2-ae30-6cc51df9b1b6；完整boot SHA256 fb9d1a7b…ef970與AR0234候選一致。rm27_ar0234已載入，運行DT的I²C8對應2acb0000，驅動解析2 data lanes；啟動probe及一次定點重新probe均在I²C控制器報timeout（ipd0x00/state3），sensor probe -110，未完成driver binding或chip ID識別。drivers_probe寫入exit0僅表示請求受理，不是probe成功。單幀NOT_RUN，H2仍PARTIAL；未進入MIPI串流，不能歸因lane/畫面格式。無wlan且mmc2初始化逾時，SSH最後已知IP仍逾時。SoC單次45.307°C。未改boot/driver配置，未重啟。證據 artifacts/camera-reference-frank-v1/ar0234-cam0-build/{uart6-retry-latest.bin,runtime-detail-uart.txt,runtime-reprobe-uart.txt}。下一步核相機端3.3V、I²C SCL/SDA電位/波形與模組地址/時鐘條件；目前不能區分供電、電氣或路由原因。

以下舊敘述限其原測試時點。

2026-12-03 America/New_York 09:56：使用者再次更換V0載板後，本輪UART6與嚴格host-key SSH重試PASS。核心仍rk1，boot5133fcd6-9761-4da3-a7a3-475ce93c2ff2，Wi-Fi MAC14:0a:02:3c:89:30，當次IP10.4.138.70/22；完整boot分區hash0df83ba8…5395與既有V0 Wi-Fi基線一致。本機只更新rk1 HostName為10.4.138.70，保留IdentityFile/HostKeyAlias/StrictHostKeyChecking。180秒有界觀察共7次SSH全成功，同一boot與IP，uptime264.66→444.66秒，dmesg之sdio_err/cmd queue crashed/cmd timed-out匹配每次均0；7次片內溫度31.461°C。這是閒置連線短窗，非壓力、長時、供電或散熱資格。新載板與上一失敗載板MAC不同，結果支持載板/模組相關性，不能定位供電、reset、SDIO信號或韌體根因。本輪未改板端boot/DT/driver、未重啟；AR0234仍未部署或取像，CAM0接入為使用者此前確認，換板後未新驗。證據 artifacts/camera-reference-frank-v1/local-access/{new-carrier-retry-summary.json,new-carrier-stability-20261203T145352Z.json,uart6-new-carrier-20261203T145047Z.txt}。

本輪補記上一載板負結果：MAC89:1c、bootfff9915d…9cb2曾聯網，但uptime182.650秒開始SDIO IRQ ret=-16，186.640秒send_pkt fail-16，191.596秒cmd timed-out，445.708秒起cmd queue crashed；NM仍connected且保留IPv4，sshd仍監聽，不能當有效資料通路。綁wlp5s0仍SSH逾時；一般路由走Meta但綁定路由走實體Wi-Fi，未證明代理導致此失聯。一次有界卸載/重載fdrv+bsp失敗，fdrv回No such device，dummy probe -123；正常重啟至44c4c67a…0f70後仍未驗DHCP成功。其失敗不能被新載板成功抹去。證據 uart6-after-ssh-timeout-20261203T143944Z.txt、uart6-link-path.txt、uart6-aic-first-crash.txt、uart6-aic-reload.txt、uart6-aic-after-reload.txt、uart6-after-wifi-reboot.txt、uart6-recovery-dhcp.txt，均在上述local-access。

以下為較早測試時點的狀態，當前接入以上段為準。

2026-12-03 America/New_York 09:27 V0基線實測PASS（本次啟動/聯網範圍）：UART6以linaro成功登入，bootfff9915d-5878-441f-a56e-7dd8f7069cb2，boot完整hash0df83ba8…5395與Wi-Fi基線一致；SDIO兩functions已枚舉，wlan0已連RM27-carrier-HKUSTGZ並取得10.4.176.93/22。ssh -B wlp5s0 rk1在既有嚴格host key驗證下成功exit0，boot ID與UART6一致；無需改HostName。MAC14:0a:02:3c:89:1c，不同於前一載板紀錄89:30，實體載板/模組對應需保留區分，不能將前後差異全部歸因boot還原。SoC單次45.307°C，未作相同條件電流/熱點/長時溫度比較。未測相機、IMU或飛控，未再重啟。證據 artifacts/camera-reference-frank-v1/v0-baseline-check-20261203T142745Z/{uart6.txt,summary.json}。下一步維持此基線，先準備AR0234兩data-lane適配和最小身份probe，不一次混改IMU/時間/estimator；UART6仍為登入口。

2026-12-03 America/New_York 09:20：依使用者「直接寫入」授權，原開發板USB Maskrom已實見；驗證RAM loader441e825b…dd25後載入RAM，GPT核boot LBA32768..163839/64MiB，僅write-partition boot恢復V0 Wi-Fi基礎映像0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395，write/reset均exit0。ADB Linux返回boot bcac4a36-fe54-44c7-bbbc-288a726a5acd，完整boot分區SHA256與目標一致，還原/原開發板啟動PASS；NM/SSH/UART6 active，單次SoC53.615°C，無wlan（此carrier DT停用原板PCIe Wi-Fi），V0實際啟動/SDIO/SSH及可比電流溫度尚NOT_RUN。使用者回報正常電流電壓，未提供數字/CV或CC，非實測電源資格。本次遵最新指示未先新取完整備份，已有與寫前整分區hash339a2273…ccadd一致的本機cam0-native.img供回退；既有資料/配置未另新備份。只恢復boot，未重寫U-Boot/GPT/rootfs、未移除IMU程式/原始資料；rootfs內舊相機診斷檔仍保留，不能稱整個系統乾淨重裝。AR0234未加入，OS04A10專用boot改動已退出。證據 artifacts/camera-reference-frank-v1/baseline-restore-20261203T142042Z/{linux-check.txt,write-receipt.json,runtime.dtb}。下一步正常關機後斷電換V0，以UART6查SDIO/當次IP，再驗SSH；不要先加相機。

2026-12-03 UART6唯讀基線核對：當次boot分區SHA256 339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，與此前成功載板boot一致。debugfs GPIO0_C5由sdio-pwrseq持有，GPIO2_A6/A7/B0/B1/B2/B3由2a320000.mmc占用、功能SDMMC1_M1，未見這組pin ownership衝突。枚舉失敗後mmc2 ios clock0/power off，GPIO21 reset out lo ACTIVE LOW；這是失敗後狀態，不能認定reset一直未釋放或實體電源缺失。結合本輪CMD timeout，下一個有判別力步驟為核本塊新載板Wi-Fi供電、WL_REG_ON/reset及SDIO CLK/CMD實體波形/連通，或在同映像下比較已知成功載板；不因驅動未載而盲改driver/DT。未寫GPIO、rescan、重啟或刷機。證據 artifacts/camera-reference-frank-v1/local-access/uart6-sdio-baseline.txt。

2026-12-03 本輪UART6重試PASS：linaro以使用者指定的一個空格密碼成功登入，無需重設。載板當次boot86aee4f7-f682-425d-bcde-bc54c283b3a9，Linux6.1.141；ip只有lo/can0/end1，無wlan；NetworkManager active，/sys/bus/sdio/devices空，lsmod無AIC匹配，dmesg中mmc2在400/300/200/187.5kHz初始化皆Timeout sending command。故本次Wi-Fi阻塞位於SDIO裝置枚舉之前/階段，不是單純DHCP地址變更；仍未定位供電/reset/接觸/硬體或DT根因。片內thermal_zone0單次61.922°C，不代表外部熱點量測。未重啟、未改DT/驅動/網路/飛控配置，UART6目前已登入。證據 artifacts/camera-reference-frank-v1/local-access/uart6-retry-20261203T141136Z.txt、uart6-wifi-current.txt。下一步核對本次boot/DT身份與成功載板基線，再檢查SDIO供電/reset，避免盲刷。

2026-12-03 更正：使用者說「空白鍵」指一個space，先前助手誤解成零字元密碼；先前登入拒絕不能否定使用者提供的密碼。本輪嘗試時先遇到既有登入60秒逾時並重現login提示，後續有界讀取未再收到密碼提示，因此未送出space密碼、未完成認證，不能宣稱space密碼錯誤；未重設帳號或密碼。串口當前互動回應需再查。證據 artifacts/camera-reference-frank-v1/local-access/carrier-uart6-login-space{,-cr}.txt。

2026-12-03 UART6登入補驗：依使用者提供之空白密碼，以linaro登入；板端中文密碼提示後送空白，實際回覆「登录错误」並返回使用者名稱提示。登入FAIL，尚未執行任何板端shell命令；不猜測其他密碼。等待正確帳號/密碼。證據 artifacts/camera-reference-frank-v1/local-access/carrier-uart6-login{,-empty}.txt。

2026-12-03 本輪換回載板：UART6 115200 8N1 被動10.044秒收到95bytes，含清晰 Debian GNU/Linux 12 linaro-alip ttyS6 與 login 提示，串口接收通路PASS，尚未登入。ADB devices為空；嚴格主機金鑰驗證的一次SSH至此前租約10.4.138.70仍連線逾時255，當次IP/Wi-Fi狀態未知。未向串口寫入，未改配置或重啟。已詢問linaro登入密碼，以便從console唯讀查當次IP/SDIO。證據 artifacts/camera-reference-frank-v1/local-access/carrier-uart6-20261203T140613Z.json 與同名bin。

2026-12-03（本輪，原開發板）：依使用者要求經本機 ADB 啟用並持久化 serial-getty@ttyS6；enabled/active PASS，agetty PID3002，115200 8N1、無硬體流控，保留既有實際登入 override。boot ID93e36683-1351-4638-aefe-ded5a9c97b4d。ST-Link 115200 被動10.049秒收到184bytes亂碼、0writes，未見有效登入提示，端到端console尚未PASS；實際接UART6或原開發板DEBUG UART0仍需區分，後者1500000。未重啟、未改boot/DT/網路/飛控；UART6現在為登入口，接飛控前必須停用getty。證據 artifacts/camera-reference-frank-v1/local-access/uart6-enable-{before,after}.txt、uart6-enabled-passive.{json,bin}。下一步斷電換載板後，從UART6取得當次IP/SDIO狀態；不沿用舊租約推斷在線。

2026-12-03 America/New_York 08:57：使用者最新更正已換另一塊載板，核心仍rk1；MAC89:1c→89:30不可當同一Wi-Fi模組漂移證據。新載板此前日誌/保存租約確認HKUSTGZ成功、10.4.138.70。本次使用者換回新載板後，按約定僅1次`ssh -B wlp5s0 -o HostName=10.4.138.70 rk1`，保留StrictHostKeyChecking及HostKeyAlias，8.0106秒timeout255、未登入、沒有板端命令執行。當次IP/boot/溫度/SDIO未知，不能由舊租約宣稱在線或斷定Wi-Fi故障；沒有更改本機rk1既有HostName10.4.176.93，僅命令列覆寫測試。證據`artifacts/camera-reference-frank-v1/local-access/new-carrier-ssh-20261203T135742Z.json`。AR0234未部署、相機未驗、未改boot/DT、未重啟或操作飛控。

以下較早紀錄中的「目前」限其測試時點。

2026-12-03 America/New_York 08:44：使用者回報ST-Link接V0 UART6。本機實見0483:374b、固定序號004000664A00000156313848、/dev/ttyACM0；115200 8N1被動10.0468秒得0bytes，serial writes=0，未取得板端登入/啟動/溫度/IP。UART6 getty先前為飛控停用，零輸出不能判定停機/損壞。異常發熱位置及斷電狀態仍未確認；未要求為採集維持供電或重啟。證據`artifacts/camera-reference-frank-v1/local-access/uart6-passive-20261203T134452Z.json`與對應原始bin。

**2026-12-03 America/New_York：使用者回報V0異常發熱，熱點尚不確定；停止板端上電／網路重試。** 已要求實體斷電並移除可能供電路徑，但使用者尚未確認斷電；不能聲稱已斷電。實際溫度、輸入電壓／電流、熱點、當次外設與載板boot均未知。剛才唯一變更是工作站SSH HostName，未寫板端配置，改IP不會直接改變硬體功耗。離線比對最後在原開發板讀回DT與原始原開發板runtime DT，CPU/OPP/調壓/thermal/fan共187個相關節點0差異；這只排查相對原始DT的更動，不能驗證目前V0運行狀態、基線適配性、GPIO衝突、驅動或電源電氣。證據`artifacts/camera-reference-frank-v1/local-access/thermal-config-review.json`。下一步先由硬體端定位熱點、核本次供電及周邊，量測輸入電流、5V核心與3.3V外設軌；不因SSH逾時歸因IP、Wi-Fi或宣告板損壞，不繼續盲刷/調壓/停用溫控。

以下連線狀態是發熱回報前的測試，不能推論當前板端狀態。

**2026-12-03 America/New_York 08:33：使用者已換回V0，rk1 HostName已更新為10.4.176.93；當次接入BLOCKED。** 本輪只改工作站`~/.ssh/config`的`Host rk1`內HostName，User/IdentityFile/HostKeyAlias=10.4.132.191/StrictHostKeyChecking=yes均保留，檔案權限600，`ssh -G rk1`解析PASS。`ssh -B wlp5s0`對新IP3次皆8秒timeout/255、無登入；同網卡有界TCP新舊IP各5秒皆逾時，ceo3060對新IP22亦5秒TCP逾時。新IP是此前板端syslog證實的租約，不能因此宣稱目前仍持有該地址、Wi-Fi已啟動或系統故障。當次boot/SDIO/SSID/DHCP/doctor均NOT_READ，未改板端網路或boot/DT、未重啟/串口/飛控操作。證據`artifacts/camera-reference-frank-v1/local-access/carrier-return-{new-ip,ssh-retries,tcp,ceo3060-tcp}.json`。

繼承證據：原開發板本機ADB曾可登入、boot339a2273…ccadd；carrier DT停用原開發板AP6275P/PCIe，因此原板Wi-Fi未枚舉。板端原始syslog確認V0同SSID HKUSTGZ曾由10.4.178.206改取10.4.176.93；AP roaming觀察與換址因果及最早失聯原因仍未確定。相機目前是否已接未新確認，上一次使用者確認是在原開發板、無相機。

下一可驗步：取得V0這次上電的實際DHCP租約或可登入console，保持既有host key後驗SSID/SDIO/IP/boot/hash；不能用UART6 getty已停用的被動安靜推定停機，也不能猜另一個IP或盲刷。若取得新地址，只更新rk1 HostName。AR0234與IMU/時間鏈任務不因連線測試通過資格。

目前相機為AR0234，圖紙22pin/2-lane/1920×1080，實裝ID/模式與標定未驗。H3既有989筆/974有效IMU raw smoke成果保留，Camera+IMU時間鏈與VIO未資格化。

以下為其他工作與具名歷史批次；各段「目前」只對應其日期與測試身份。

### 2026-12-02 ceo5060 → 4090 唯讀 SITL 匯出

按使用者要求提供既有環境，未新增仿真／硬體操作或Git發布。
正式本機交付檔：`artifacts/exports/ceo5060-px4-asm2-20261202.tar.gz`（40,832,393 bytes），
SHA256 `e061312474015cecb934b0c6e57945dc6311ae21b99a60dd9380fa3b36e93da4`。
含README、三倉具名已發布來源、Run04實際bridge/wheel、v1.17.0韌體bin/etc／啟動檔、
完整參數listing與ULog初始／變更參數、ASM2 142g模型、原始ULog及9種原時鐘CSV。
匯出43個PX4軟體tests PASS，原7份capture／9份mission／4份bridge／3540模型來源hash PASS；
壓縮包內5152個manifest條目逐一核對PASS。接收端4090下載／ABI／啟動及contact接線NOT_RUN。
此包為50Hz CTBR／1ms physics／4ms HIL，與4090的200Hz／0.1ms須明確核對；
Runtime仍需clean pinned firmware Git checkout；binary有ROS Jazzy gz動態庫依賴，詳README。
未向另一session發送訊息或代執行；原工作區WIP／firmware／參數／日誌保持。

> 本檔為主倉庫指定之跨倉庫總覽（可單獨分享給 ChatGPT），保留現行基線、最新結論（截至 2026-12-06 Asia/Shanghai）、已知限制與缺口；全部逐日實驗批次、原始 SHA-256 清單與詳細收據已逐字封存於 [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md)。

## 最新進展摘要（2026-11-26 ～ 2026-12-06）

- **RM27 Non-RL M5 增量（2026-12-05，本次核對）：** 新增獨立 `CONTACT_RECOVERY_SIMULATION_ONLY` lease admission／phase contract tests，並在 simulator integrated native path 保存每個 physics step 的 contact interval stream；新 adapter 對缺失或僅 target-geometry clearance 的輸入保持 `BLOCKED`。contract／adapter／sim focused checks PASS；既有私有 PX4/MuJoCo 完整動作 PASS、formal authority false、硬體遙測可視化與接觸恢復證據分開保存。入口與限制見 [Non-RL handoff](components/rm27_non_rl/handoff_to_chatgpt.md) 及活動 PLAN §0。

- **最新非鏡頭工作：H3 實裝身份及 raw smoke PASS，完整感測器資格仍 PARTIAL。** 使用者2026-12-03要求完成除鏡頭外任務，相機再次暫停。rk1嚴格SSH恢復後在V0 boot83fae532…0c65實讀ICM-45686 WHO_AM_I三次0xE9；完整boot339a2273…ccadd不變，version/doctor PASS。可卸載GPIO-SPI＋官方pinned TDK HAL做5秒200Hz請求錄製：989筆／15,824bytes，排除15筆啟動後974筆，SPI→FIFO→CSV與範圍／時序寄存器、既有VIO raw IMU格式稽核PASS；sensor關閉／module卸載／UART3及CAN1 pinmux完整還原。tick312/313、4次相符回捲，後續invalid／tick異常／FIFO-full觀察皆0；實體遺失與硬體飽和未知。主機delivery197.9216Hz，specific-force模長平均9.78803m/s²，不能把nominal200Hz或receipt fit當已同步採樣。時間CODE_SUPPORTED／clock_qualified=false，未確認靜止或完成body軸向／noise標定。新版200/400Hz有界入口／來源hash及PC檢查已備，8 parser tests PASS；後續SSH逾時使新版native／30秒400Hz／UART6被動接收NOT_RUN，最新接入BLOCKED。未改相機、boot/DT、飛控／estimator或發布。詳[實測與限制](docs/REAL_HARDWARE.md#rk1-actual-icm-45686-identity-and-raw-diagnostic--2026-12-03-asiashanghai)與[重現入口](deploy/rk3576/carrier_v0/README.md#icm-45686-有界診斷)，總證據 `artifacts/rk1-noncamera/summary.json`。

- **RK3576 onboard 921600 receive-only check（2026-12-06）：** 暫存部署 `/var/tmp/rm27-onboard/` 已更新為本輪 `first_flight.py`／`first_flight_mavlink.py`，端點固定 `/dev/ttyS6 @921600`、飛控 `system=1/component=1`。10 秒 `check` 收到 3,075 MAVLink 訊息、`sent=0`、斷線／重連均 0，transport PASS；整體 check **FAIL（預期拒絕）**，因實測測距 0.02 m 低於 MTF-02P 光流下限 0.08 m，且 battery limit、ground reference、identity admission 尚未配置。最後狀態 `at_rest=true`、`PRED_POS_HORIZ_REL=false`、`navigation_valid=false`。沒有執行 `run --execute`，不構成解鎖／飛行資格。證據 `artifacts/rk1-onboard-check-20261206/summary.json`、`remote_identity.txt`；程式／SPEC 已加入 0.15 m 過渡准入與失效即 `ABORT_LAND`。

本輪 onboard 回歸 `tests/onboard` 為 380 PASS／41 SKIP／0 FAIL；跳過項包含缺少的歷史 Non-RL candidate、未安裝 detector／rate adapter 與相關 native fixture。這個結果只覆蓋 host 測試，不替代 RK3576 check 或真機資格。

以下相機續測／早期IMU盤點是歷史具名結果，「本輪／目前」以各段日期與boot為限；最新狀態以上段為準。


- **H2-CAM0已恢復，PM修正及單變量還原PASS，影像仍FAIL。** 2026-12-02，使用者確認與M3C參考是同款同批OS04A10；本輪rk1嚴格SSH、ID530441、四線原生graph可用。6秒baseline、10秒4800=44→64→44、6秒PHY唯讀取像均timeout124／0bytes／DMA0。64寫入及44還原讀回PASS，PM usage各boot內14→14／7→7，未新增初始化假錯。clock/data0～3內部ready皆1、settle301/124符合720Mbps配置，但ECC2仍增加（最後6秒測試的兩個快照67285／142566）；ready不證明訊號品質。最後boot13237a71…e1c8，boot hash339a2273…ccadd未變；中途觀察到boot變化、未下重啟指令，原因未知。當前暫時PM修正active、不持久；採集已停，未改boot/DT/供電/lanes/IMU/飛控。H3 raw仍BLOCKED（本輪未重跑），有效錄製／180°預覽／VIO未資格化。下一步核對實際MIPI收發介面／波形及匹配BSP。收尾又兩次8秒SSH逾時255、未登入，目前接入BLOCKED、boot／PM UNKNOWN；上述active／idle限最後成功測試，未再採集或重啟。主證據 `artifacts/rk1-os04a10-config/reference-resume-summary.json`，詳[相機續測](docs/notes/openvins_camera_selection.md#同款模組確認後的-cam0-續測2026-12-02)。

- **此前H3 IMU唯讀盤點完成，raw採樣仍BLOCKED（本輪未重跑）。** 2026-12-02，rk1 boot1ba7f65f…f871、kernel6.1.141、boot339a2273…ccadd。SPI3停用、無sensor child，Linux SPI master/device皆0；圖紙SCK/MOSI的GPIO3_A0/A1被UART3占用，MISO/CS0的A2/A3被CAN1占用。INT1 GPIO2_D7當次未占，但SPI3預設CS1也會要求此腳，後續須僅CS0。ttyS3無reader/getty inactive、can0 DOWN仍不釋放pinmux；未因此假定硬體未使用。未見ICM相容driver/IMU module，唯一IIO是ADC，晶片ID未讀、gyro/accel樣本0。該輪沒有DT/boot/driver變更或飛控操作，亦未重套相機PM修正；上述H2續測才重套。IMU後續仍須先做SPI3/CS0/INT1及周邊釋放的離線方案，再有界讀ID。詳[硬體盤點](docs/REAL_HARDWARE.md#rk1-imu-connection-inventory--2026-12-02)，證據 `artifacts/rk1-imu-inventory/summary.json`。

- **H2-CAM0：PM假錯已在原生取圖鏈修正驗證；仍無有效影格。** 2026-12-02，同boot 0f11a90d…0644，四線/2688×1520/BG10：修正前6秒2次初始化假錯、PM引用7→9；暫時ftrace替換s_power，將PM成功正回傳歸零，修正後兩次各6秒皆0次假錯、引用9→9，media graph一致。兩次仍0bytes/DMA0、ECC2快照60598/59237，故PM不是無影像的唯一原因。卸載恢復原bug、重載恢復修正的回呼對照PASS。該PM驗證boot結束時修正module active；本輪H3已是新boot且不在，未重套；boot仍339a2273…ccadd，未寫入，未改DT/供電/lanes。正式內建修正缺匹配BSP source，供電實量仍缺。無影格可做180°預覽或有效錄製；未推進IMU/VIO/飛控。補丁 `deploy/rk3576/carrier_v0/os04a10-pm-return.patch`；證據 `artifacts/rk1-os04a10-config/driver-diagnostic/{pm-native-pipeline,pm-runtime-final-state,pm-fix-manifest}.json`，詳[相機筆記](docs/notes/openvins_camera_selection.md#供電與pm診斷的目前結論)。

以下CAM0條目保留此前批次證據；目前狀態以上述PM整合實測為準。

- **最新CAM0重試：接入恢復、影像仍FAIL。** 2026-12-02 使用者now try again後SSH已恢復（此前3次逾時為前一時段），新boot ID1a4c9770-e811-4932-9fc5-bfaee6e88368，完整boot hash339a2273…ccadd相同。相同4lane/2688×1520/BG10/non-HDR首幀8秒timeout124，仍0bytes/0幀；串流2秒快照ECC2=69154、DMA end全0。H2接入恢復PASS、影像FAIL、10秒錄製NOT_RUN。本輪未重啟或修改配置，未碰飛控；180°預覽仍無有效圖可產生。板端wall clock回報2026-04-27，與工作站日期不符，原始記錄保留並另加host觀察時間；不能作曝光/同步證據。最新證據 artifacts/rk1-os04a10-config/cam0-retry-20261202T124908Z.json；板端raw路徑/var/tmp/rm27-camera-diagnostic/cam0-capture/retry-20260427T194911Z.raw。下一步仍是硬體差分對/模組lane核對與軟體PM缺陷的獨立診斷，不能由ECC2單獨確診硬體故障。

- **當前CAM0重試接入受阻：** 2026-12-02 使用者再要求try again：綁wlp5s0/嚴格host key對rk1=10.4.178.206連續3次SSH皆8秒連線逾時（exit255），未登入、未執行取圖，當前boot/相機狀態UNKNOWN；不能把本輪記為影像再度FAIL。工作站Wi-Fi為10.4.135.84/22，至目標路由存在；無法判定板端供電/租約/網路。H2本輪接入BLOCKED、取圖NOT_RUN；前輪同配置8秒0幀/ECC2=67414僅為繼承證據。本輪無板端變更。證據 artifacts/rk1-os04a10-config/cam0-retry-connect-20261202T124743Z.json。下一步確認rk1供電/Wi-Fi及目前IP，恢復SSH後重用retry_cam0.py；保留原host key，不刷boot、不操作UART6飛控。

- **CAM0本輪再測仍無影像：** 2026-12-02 再次依使用者要求重試CAM0：SSH嚴格驗證成功，新boot ID25817b59-5e50-49e8-b934-817f5251ec90（本輪未重啟）；完整boot hash仍339a22734f044370d3ca948dbc8991135a83cbd0e81641dae51b3ccde47ccadd，原生8-0036 driver仍綁定。相同4lane/2688×1520/BG10/non-HDR配置做8秒首幀採集，timeout124、0bytes/0幀；串流2秒快照見ECC2=67414、DMA end全0。這是新boot的counter快照，不與先前63265直接當錯誤速率比較。H2影像仍FAIL，尚無180°預覽或10秒有效錄製。本輪未改boot/driver/模式/飛控。證據 artifacts/rk1-os04a10-config/cam0-retry-20261202T123906Z.json；板端raw與JSON /var/tmp/rm27-camera-diagnostic/cam0-capture/retry-20261202T123906Z.*，raw為0bytes。

- **目前H2-CAM0：原生身份PASS、影像FAIL。** 2026-12-02 H2-CAM0：原生I2C8/0x36讀得0x530441、os04a10 00.01.05綁定與CSI0 graph PASS；boot339a2273…ccadd已完整寫入/讀回，V0重啟/嚴格SSH/完整hash PASS（boot62ad3c98-f98c-487c-a068-f41f5e1d53d6），CAM1僅為隔離測試停用。2688×1520/BG10/non-HDR首幀12秒及兩次4/6秒有界診斷均0bytes/0幀，影像FAIL、10秒錄製NOT_RUN。串流中proc見MIPI ECC2=63265、DMA end全0，優先核對差分腳序/極性/接觸及模組實際lane；不是已證明硬體故障。一次完整I2C trace549次傳輸皆成功，包含0100=01；初始化錯誤不能直接當I2C斷路。實裝kernel反組譯另見s_power保留pm_runtime_get_sync正回傳參與錯誤判定的條件性缺陷，尚未量測該回傳/修改driver，與CSI錯誤因果未定。原始Bayer不旋轉；衍生預覽decode後轉180°，後續算法輸入與標定必須匹配，尚無可旋轉影格。證據 artifacts/rk1-os04a10-config/cam0-native-result.json。

以下CAM0 disabled／未取像等描述為此前測試階段，非當前boot狀態。

- **CAM0 晶片身份 PASS（含另一次開機重測）：** 之後使用者要求重讀，新boot274f21ff…e865再次讀0x530441、transfer=2且清理PASS；證據 cam0-repeat-probe-result.json。 依使用者更正，利用V0 CAM0實際四腳做一次可撤除探測，0x36/0x300a讀得0x530441，24MHz／reset控制與讀取成功；模組/adapter已卸載、腳位釋放、無boot改動。這是GPIO I2C adapter88控制通道診斷，原生I2C8/CSI/影像尚未驗；不能算兩路同時出圖。當前CAM1重接後ID又失敗，前一boot成功證據保留。詳見 artifacts/rk1-os04a10-config/cam0-temporary-probe-result.json。

- **OS04A10 首次身份 PASS：** 使用者重新接入兩顆相機後，CAM1/I2C9讀到OV530441、driver綁定與csi2-dphy3匹配（boot b88dab97…ef2c）。有init registers寫入失敗，出圖NOT_RUN；不能認定接觸為唯一根因。另一口CAM0實際為I2C8_M1，目前controller disabled、ID未測；隨後SSH逾時，等接入恢復，不再盲改boot。證據 artifacts/rk1-os04a10-config/two-camera-first-check.json。

- **相機接口參考差異（圖紙核對，非電測）：** MaixCam2 379C第5頁FPC5的17/18/20/21/22控制腳與V0相同，但相機側I2C上拉為1.8V，V0圖紙為3.3V。這是待核對的電氣差異，不能推定手上模組規格/損壞或舊板版本；可用同一相機和排線在舊板做診斷對照，尚未執行。詳見相機筆記「舊板作模組診斷對照」。

- **V0 回接實測：** 修正版30f3f2c7…52ae在自製載板啟動、Wi-Fi/嚴格SSH PASS，rk1回10.4.178.206。OS04A10在I2C9/0x36讀ID000000/ret-5，10個media graphs無sensor；24MHz時鐘與reset切換僅軟體狀態已觀察，未電測。H2仍BLOCKED/身份FAIL/取像NOT_RUN，待模組pinout、排線及接口核對，未再改boot。證據 artifacts/rk1-os04a10-config/carrier-return-result.json。

- **換板前電源狀態：** poweroff請求後觀察到新boot，板子並未保持關機；原因未定位。已停止重試關機，換板須由使用者實體斷電。

- **修正版 UART0 啟動驗證：** 1500000/8N1 唯讀45.543秒、98,840bytes記錄含DDR→U-Boot→Linux→Debian/root shell；ADB及boot hash30f3f2c7…52ae核對PASS，UART6 getty inactive。日誌有周邊／未接相機錯誤但無觀察到Abort/panic；原開發板驗證，可換V0載板測試，非相機資格。證據 artifacts/rk1-os04a10-config/uart0-boot-summary.json。

- **相機配置可進入換板測試（原開發板啟動驗證）：** 2026-12-02 已準備換回 V0 載板測相機：修正版 boot SHA256 30f3f2c76e2a7fbdf29e10861868b11277003e347c2277d5cd7363c0e3d652ae，原開發板連續兩次正常重啟 PASS（boot IDs cad5b0e1-00bb-44ab-98cb-50d3dce4382e、5a88b8b1-6b78-4a3c-adaa-d5aa21ba89dc），每次 Linux 完整 boot hash 一致，USB ADB 恢復，UART6 getty inactive。新發現及修正：改名 sensor 的 __symbols__ 有兩處舊路徑，已修正並查所有符號可解析；與上一失敗候選 DT 僅差兩處符號值。不能據不同載板上的結果認定舊失聯根因已完全定位。固定 node offsets、kernel/resource、FIT hashes、CSI endpoint、dtc 58 warning 類別數量均 PASS；7組關鍵 Wi-Fi/SDIO/USB-PHY/PCIe節點與成功載板 boot 相同。實裝 OS04A10 driver 00.01.05 已在 I2C9/0x36 執行四-lane probe，未接相機條件回報 ID000000/ret-5，尚非有效晶片身份。原開發板用載板 Wi-Fi pinmux 時沒有 WLAN，不當作載板失敗；當前接入為 USB ADB，不能宣稱 ssh rk1 可用。使用者表示可接 DEBUG UART0，但目前尚未實見串口，沒有 UART0 日誌。候選仍診斷配置；模組腳序、lanes、曝光／取像與載板重啟資格未驗。下一步正常關機後使用者斷電換核心回自製載板，相機接既有下方22pin口，先不接飛控，恢復 Wi-Fi後確認 IP／既有主機金鑰，再唯讀 probe；成功後單幀及約10秒有界採集。證據 artifacts/rk1-os04a10-config/{symbol-fix-validation.json,devboard-symbol-fix-boot.json,devboard-second-boot.json,checks.json}。

- **rk1 當前接入：** 原開發板恢復後 SSH 已以原 host key 通過；目前 rk1=linaro@10.4.148.215，工作站只更新 HostName。USB ADB 同時可用，原始 boot 整分區 hash 已驗證。

- **rk1 原開發板恢復 PASS（本輪實測）：** 2026-12-02 使用者將核心板接回原開發板後：USB 實見 2207:350e Maskrom，匹配 RAM loader hash 441e825b…dd25 核對後載入，GPT 確認 boot LBA32768..163839／64MiB；僅 write-partition boot 恢復原始備份並 reset，兩命令 exit0。Linux ADB 恢復，uid0／kernel6.1.141，boot ID 09e2893b-9d21-47d8-bd52-b91f4f2bb12c；Linux 內完整 boot 分區 SHA256=f4b93d7ca46566ba7fbc8541f1d080ade025616da52c39919130706373cd9338，與原始備份一致，恢復 PASS。UART6 getty inactive，doctor PASS，camera／tracking／MAVLink NOT_CONFIGURED。未寫 U-Boot／GPT／rootfs，未動飛控。這是原開發板恢復，不是 V0 載板資格；目前原始 boot 生效，成功載板 Wi-Fi boot 0df83ba8…5395 仍保留但未啟用。相機候選 17932a13…6a43 的載板重啟後 SSH 失聯仍未定位，禁止原樣重試；boot-stage console／模組 pinout 與 lanes 尚未取得，相機 probe／取像 NOT_RUN。證據 artifacts/rk1-os04a10-config/recovery-result.json、restore-original-boot.log。下一步先取得早期啟動日誌並復審候選最小差異；再次寫 boot 前需確保可同時觀察／恢復，不把離線 dtc PASS 當可啟動證明。

- **最新相機配置啟用／待恢復檢查：** 2026-12-02 相機 boot 啟用後：已在本次開機暫時 unbind GMAC0，實讀 GPIO3_A4 釋放且 SSH 保持；修正候選永久停用 GMAC0，GMAC1／Wi-Fi 未改。候選 SHA256 17932a13ecbefdb4023b8691afe33c7d08298e6c937f8644bae30fbd1a636a43，固定所有 node offsets、kernel/resource、FIT hashes、CSI 雙向 endpoint、dtc 解碼與 58 warning 類別數量檢查 PASS。使用者先說無恢復通路，後更正原開發板可用；依持續的相機配置授權，板端寫 boot 並完整 64 MiB 逐 byte 讀回 PASS，已送正常重啟。重啟後多次 SSH exit255／8秒逾時，尚無新 boot ID，不能斷言 boot crash／相機故障；probe／取像 NOT_RUN。H2 BLOCKED，當前 boot 已是相機候選，不能再說未部署。原始 boot、成功 Wi-Fi boot 與匹配 RAM loader 的 SHA256 均重新核對，rockusb 目前無裝置。使用者要求準備好再接板；已準備，下一步斷電換原開發板 USB 接工作站，先查開機／ADB，再按需要恢復原始或成功 Wi-Fi boot，禁止盲刷 rootfs／U-Boot。證據 artifacts/rk1-os04a10-config/{activation-result.json,post-activation-probes.json,activate_camera.py,candidate-validation.json,checks.json}。未操作 UART6 飛控、IMU／時間／estimator，沒有 commit／push。

- **rk1 重新上電與 H2 新阻塞（本輪實測）：** 2026-12-02 下電再上電後，本輪多次 SSH 登入成功（嚴格 host key、綁 wlp5s0），boot ID f76e1f8b-8e50-4d4e-90aa-4af184fdabe3，kernel 6.1.141。boot 分區與板端成功備份 SHA256 同為 0df83ba8…5395，原始備份 f4b93d7c…338 亦符合；UART6 getty inactive。OS04A10 仍 disabled／未綁定。新發現：CAM1 RESET_N 對應 GPIO3_A4（pin100）實際被 2a220000.ethernet 的 ethm0-clk0-25m-out 占用；I2C9_M1 已配置，GPIO4_A1 未占用、camera clocks enable=0。原候選的離線格式 PASS 不涵蓋此占用，現標記不可部署；沒有改 DT、GPIO、網路服務、boot 或飛控。H1 接入恢復，H2 因 reset pinmux 衝突及模組腳序／恢復通路未確認仍 BLOCKED。下一小步核對 V0 Ethernet 用途，制定只解除衝突腳位的配置後重驗候選，確認模組 pinout／恢復能力再啟用；不以 end0 DOWN 推定硬體未使用。證據 artifacts/rk1-os04a10-config/post-power-cycle-check.json（工具輸出轉錄）。

- **OS04A10 參考取用與配置候選：** 2026-12-02：使用者澄清 OS04A10 為 22-pin 且已接，先前要求 22→15 轉接線不適用；明確要求配置。已核對並原樣保存 81,574-byte 參考 ZIP，23/23 manifest 大小／hash PASS（archive 24 檔），來源 data/hardware/os04a10_reference/。取用模式／時戳／完整性方法，灰度／KLT／測試／舊標定已有相同本機版本，不重複匯入；舊 MaixCAM2 高速／標定／PX4 結果不作 rk1 資格。依 V0／YR7635 pin table 修正 CAM1 reset=GPIO3_A4，移除會占 Wi-Fi pins 的原廠 PWDN／power。已做四-lane 診斷 boot 候選，hash 099baa94…a5af4；固定 node offsets、kernel/resource 逐 byte、FIT hashes、CSI 雙向 endpoint 及 dtc 解碼 PASS，58 warnings 與基線類別／數量相同。原成功 builder 未動。候選 artifacts/rk1-os04a10-config/，board_qualified=false；four-lane 與模組腳序仍未實證。板端成功 boot hash 曾讀回 0df83ba8…5395，但後續 SSH 查 GPIO／恢復通路兩次逾時，尚未部署或重啟。H2 PARTIAL／板端啟用 BLOCKED，恢復 SSH 後核對占用／模組腳序／備份與恢復再進 probe，不因候選離線通過宣稱相機可用。詳見 docs/notes/openvins_camera_selection.md「2026-12-02 參考包取用」。

- **OS04A10 接入後重查：** 2026-12-02 使用者最新回報已接相機後重新唯讀檢查：SSH 成功，boot ID 已變為 c76b9618-b812-456e-a42a-011369d49444。OS04A10 driver 仍為核心內建，但兩個 OS04A10 DT 節點均為 disable；沒有 OS04A10 I²C driver 綁定，10 個 media topology 均未見相機 sensor。IMX415 6-0037 仍 probe 失敗（ID 000000、ret -5），不是 OS04A10 實測身份。H2 取像 BLOCKED／NOT_RUN，不能用此結果判定相機壞掉。使用者先前更正原盤點時未裝相機，本次才回報接入；兩批不能當成已接相機的相同測試條件。下方插座依 PCB 走線與原理圖對應 CAM1／J321、CSI3／I2C9_M1，屬圖紙配對，未量測導通。證據 artifacts/rk1-camera-connected-20261202T090001Z/；沒有改 DT、重啟、控制 GPIO、取像或操作飛控。下一步核對模組完整型號、轉接線 pinout／lane 數與 CAM1 的 reset／MCLK／供電，再準備相機專用配置，不能只翻 status。

- **H2 相機接入：** 2026-12-02 H2 唯讀盤點完成，取像 BLOCKED。使用者確認 OS04A10 已接，實際插座／完整模組型號待補。rk1 同一 boot ID 23fb6447-e0c7-444a-959a-7b98fc94b052，65 個 video 節點、8 個 subdev、10 個 media topology；未見 sensor entity。CONFIG_VIDEO_OS04A10=y，但 i2c@2ac90000/os04a10_0@36 與 i2c@2ae80000/os04a10_3@36 的 status 均為 disable。原廠 imx415_3@37 為 okay、I²C 6-0037 未綁 driver，開機日誌 Unexpected sensor id(000000), ret(-5)。此為錯配／未配置線索，不是 OS04A10 已探測或硬體損壞證明。v4l2-ctl／media-ctl 可用；未取像、未設定模式，未改 DT／GPIO／服務或飛控。topology 首次 SSH timeout，重試成功；本機首次解析空 JSON 的錯誤已修正處理，不是板端故障。證據 artifacts/rk1-h2-inventory-20261202T082016Z/，summary.json passed=false 僅表示 H2 取像尚未通過。下一步取得實際 CSI 插座／模組接腳來源，核對 I²C／lanes／供電與控制腳，再準備可審閱配置；不盲目啟用原廠節點。

- **rk1 接飛控後 SSH 重測：** 2026-12-02 使用者剛接 UART6 至飛控後，依要求以 `ssh -B wlp5s0 rk1`、BatchMode=yes、StrictHostKeyChecking=yes、ConnectTimeout=8 連續測試 3 次，3/3 身份驗證及登入成功；hostname=linaro-alip、Linux 6.1.141 aarch64，boot ID 均為 `23fb6447-e0c7-444a-959a-7b98fc94b052`。三次 ttyS6 getty 均 inactive；遠端最後 systemctl 命令返回 3 表示 inactive，不是 SSH 失敗。證據 `artifacts/rk1-ssh-retry-20261202T081637Z/summary.json`，passed=true 僅指本次三次 SSH 核對。沒有開啟串口、修改服務或向飛控發送資料；飛控通訊、硬體完整性與長時穩定未驗證。

- **rk1 SSH 恢復／UART6 角色切換（2026-12-02）：** 已嚴格驗證主機金鑰登入 10.4.178.206，實讀 agetty 占用 ttyS6 後停用 serial-getty@ttyS6，回讀 inactive／disabled、串口無占用。Wi-Fi 保持 UP；接線更正後飛控通訊未測，不能宣稱硬體無損。證據與操作見 [載板筆記](docs/notes/rk3576_carrier_wifi.md)。

- **2026-12-02 飛控接線核對：** 使用者確認沿用舊 M3C 線且 5 V／GND 接反，換 UART 時供電來源不變。已核對 MicoAir743v2-AIO-35A 官方接口圖與 V0 J501：僅 TX／RX 交叉加 GND 三線，載板 3.3 V 與飛控 5 V 均留空。已要求斷電拆除錯線；尚未驗證短路位置或損壞，未改飛控參數。先載板單獨恢復 SSH，再停用 ttyS6 getty 並按實際空閒飛控 UART 配線；詳見 [接線記錄](docs/notes/rk3576_carrier_wifi.md#載板-uart6-與-micoair743v2-aio-35a-接線)。

- **rk1 三次接入重測：** 2026-12-02 使用者剛把 UART6 接上飛控後，依要求以 ssh -B wlp5s0、BatchMode=yes、StrictHostKeyChecking=yes、ConnectTimeout=8 連續測試 rk1 三次：0/3 登入成功，均 exit 255／TCP connect timeout，耗時 8.013、8.007、8.013 s。板端命令均未執行，沒有開啟 UART 或發送飛控資料，當前 getty 狀態未知。先前 H1 SSH／doctor 成功證據保留；本輪只是目前接入失敗，不能證明 UART 接線是原因。證據 artifacts/rk1-ssh-repeat-20261202T074054Z/summary.json（passed=false）。

- **2026-12-02 接續：SSH ACCESS BLOCKED；使用者確認 rk1=linaro@10.4.178.206，飛控接 UART6（非 USB）。** 本工作站預設經 Meta，SSH exit 255／對端關閉；`ssh -B wlp5s0` 8 s 逾時，SO_BINDTODEVICE=wlp5s0 的 TCP 8.008 s 逾時。沒有經身份驗證的板端登入，不能判定飛控通訊成功。歷史 `serial-getty@ttyS6` 配置會與 UART6 飛控爭用，當前服務狀態尚未讀取；恢復 SSH 後先唯讀查 `systemctl is-active serial-getty@ttyS6`、串口占用及實際 baud／接線，再決定必要的串口角色切換，不直接啟動 reader。沒有發送飛控指令、修改參數、注入定位、改 DT、重刷或重啟。證據 `artifacts/rk1-access-20261202T065328Z/summary.json` 為本輪工具結果轉錄，非封包擷取。H1 仍 PARTIAL／接入 BLOCKED；後續 Camera＋raw IMU／PC OpenVINS 目標不變。

- **rk1 當前接入核對（2026-12-01，本次實測）：** `ssh rk1` 仍解析 linaro@10.4.178.206 並保留嚴格主機金鑰驗證，但預設經 Meta 路由，在遠端 SSH banner 前關閉（exit 255），未完成登入。實體 Wi-Fi 綁定 SSH 約 8 s／SO_BINDTODEVICE TCP 6 s 均逾時，不能確認目前 IP／在線狀態，也未定位板子離線、租約變更或跨子網隔離。證據 `artifacts/rk1-access-20261201T141250Z/summary.json`（BLOCKED／passed=false）。歷史成功保留；H1 PARTIAL／當前接入 BLOCKED，取得供電／可信 IP 後先唯讀核對系統與已安裝 release／doctor，再單獨盤點相機。第一交付仍為 Camera＋raw IMU 記錄及 PC OpenVINS，沒有 PX4 注入或飛行授權。
- **RK3576／V0 自製載板實測點亮、UART6 與 AIC8800 Wi-Fi／SSH 重啟驗收（2026-11-30 ～ 12-01）：**
  - **V0 自製載板 + YR7635 核心板（`rk1`）實測 PASS：** 透過 UART6（`115200 8N1`）登入 Debian 12 / Linux 6.1.141；`BL-M8800DS2` SDIO 枚舉（`C8A1:0082`／`0182`，驅動辨識 `AIC8800D80`，4-bit 50 MHz、`GPIO0_C5` 使能）、`aic8800_bsp`/`aic8800_fdrv` 自動載入、`wlan0` Wi-Fi 聯網及工作站 `ssh rk1`（當次 `10.4.178.206`）實測通過，且單次載板正常重啟後無需人工介入即恢復 Wi-Fi 與 SSH（boot ID 確認變更）。
  - **工具化與硬體邊界：** Type-C 決定交由硬體組改版重畫，現階段軟體調試以 SSH／UART6 為主；離線可重現 boot DTB 修補工具已收斂至 [deploy/rk3576/carrier_v0/](deploy/rk3576/carrier_v0/README.md)（重建映像與實板成功映像逐 byte 相同），AIC SDK 清單存於 [data/hardware/aic8800_sdio/](data/hardware/aic8800_sdio/README.md)，完整調試紀錄見 [docs/notes/rk3576_carrier_wifi.md](docs/notes/rk3576_carrier_wifi.md)。長時網路穩定度、吞吐量與相機／IMU／VIO 仍待測。
- **自主任務 `main` 發布與本機閉環／效能邊界（2026-11-30）：**
  - 經授權已完成三倉非強制快進發布至遠端 `main`（root `a1c5ff5`、Sim `1a1efa1`、PX4 `2786973`；發布檢查 root 332 PASS、Sim 219 PASS、PX4 43 PASS）。
  - 本機閉環（142 g ASM2、PX4 v1.17 SITL、無 GNSS／羅盤）：無羅盤首飛 `autonomy-first-flight-03` **PASS**（65.223 s，穩定窗最大 XY 5.083 cm）、簡化標記非接觸視覺任務 `autonomy-visual-02` **PASS**（74.888 s）、保存參考 `autonomy-reference-03`/`04` **PASS**（4 cm／1 s 運動 + 2 s 保持最大三維誤差 7.940 mm／8.703 mm，167/167 被動決策視圖與 G0 准入通過）；但 `mtf_no_mag` 近地預檢 **FAIL**（停地 ray ~1.986 cm 低於 8 cm 下限），原場地 `autonomy-visual-native-01` 因碰撞耗時（約 0.159× 即時）於解鎖前 `stale_position` **FAIL**。
  - 原場地碰撞加速候選：Python 凸面過濾（6.956 ms vs 5.010 ms）、原生 C callback（4.886 ms）與官方六行 BVH 修正（5.867→1.312 ms，P95 1.360 ms）均仍超出 `<1 ms` 預算，**即時性皆 FAIL、未採用**；被動規劃輸入與場景幾何接線 PASS，但缺同趟兼具 PX4 狀態與原生目標場景之錄製，真正 terminal search 仍 **BLOCKED**（歷史細節見 [Onboard ROADMAP](onboard/.agents/docs/ROADMAP.md)）。
- **RM27 Non-RL Candidate F 與單一 C5 Query 計時界線（2026-11-19 ～ 12-01）：**
  - 新增 `candidate_f.py`、`terminal_selection.py`、`arrival_selection.py`、`continuation.py`、`minco_terminal.py` 等離線與診斷模組；固定目標前綴 `fixed_target_range_noise` 通過既有 10 個 local gates，但正式 family **FAIL**、authority unavailable，且單一 C5 query 五批共 20 次相同 exposed query 全數超出 30 ms deadline **FAIL**（完整 pre-scene 工作 26.692–27.944 ms，scene 階段遭截斷；詳見 [components/rm27_non_rl/handoff_to_chatgpt.md](components/rm27_non_rl/handoff_to_chatgpt.md)）。

- **RM27 Non-RL NR-0 評價契約稽核（2026-12-05）：** 以既有 simulator contact adapter、`rm27.patch_exclusive.v1` legacy scorer 與 opt-in `rm27.contact_outcome.v1` 完成六案例契約矩陣；focused checks **11 passed / 285 semantic subtests passed**。這只驗證 schema/semantic mapping 與 fail-closed 行為，沒有改 scorer threshold、controller、authority、native budget、RL 或硬體路徑。target-only、missing stream 與 malformed/incomplete evidence 仍為 `BLOCKED`；incidental aircraft-part contact 依新 profile 僅診斷，不自動判死。下一步為 O2 離線 contact-window sensitivity map，先不擴大 native 批次。
- **RM27 Non-RL O2 接觸窗口敏感度（2026-12-05）：** 以既有 `contact_m5_native_adapter_02` 與 `contact_m5_native_lease_03` 的 recorded-prefix/native interval stream 做 68-row 離線 map；**0 physics / 0 native launch**。保存 active contact window 約 **6.2 ms／3.9 ms**，±1 mm 法向偏差按保存首觸速度等效為約 16–21 ms 時序偏差而離窗；±10° 姿態偏置仍過 gate，±20° 先撞 `ATTITUDE`。切向 patch frame 與 raw estimator age 缺失，分別 `BLOCKED`／`UNKNOWN`；未改 scorer、controller、authority、native budget 或硬體資格。續接候選先處理 continuation reference-support expiry。
- **RM27 Non-RL O7 exact-state pair（2026-12-06）：** 兩個私有 branch 均通過 0-physics preflight 與 recorded-estimator prefix smoke；baseline native 在 release 到第一 recorded row 的 source transition 於 `16.024 s` fail，endpoint-cap branch 在 `19.144 s` 的既有 query 以 `recovery_scene=false` 與 `31.080 ms > 30 ms` fail。兩趟各一 native 已消耗、無接觸／分離／恢復結果，final audit=`FAIL_NATIVE_PAIR_NOT_ISOLATED`；不支持 endpoint-cap 因果、不改 shared/default 或 scorer。詳 [O7 note](components/rm27_non_rl/docs/notes/o7_exact_state_pair.md)、[Non-RL handoff](components/rm27_non_rl/handoff_to_chatgpt.md) 與活動 PLAN §0。
- **視覺組 `main` 交付與三倉 Review 修正（2026-11-26 ～ 11-27）：**
  - 視覺協作基線已交付（入口見 [docs/VISION_REVIEW.md](docs/VISION_REVIEW.md)），並於本地完成 R1–R11 審查收斂：Tracking 編碼影片回放強制撤銷控制角度有效性（`safe_for_control=0`）、精簡編譯單元（40→7）；VIO 明確 OpenVINS 主線並將歷史 Schur/M3C 來源歸檔至 `archive/`；父倉統一 RK3576 所有權並將舊定位 v1 移至 `rm27/legacy/localization_v1/`。真實 Camera+IMU 同步標定、RK3576 live 性能與 VIO 融合資格仍未驗收（adapter 保持 `INVALID`）。
- **工作區收斂與維護工具（2026-12-01）：**
  - 根倉庫與 8 個開發子模組已在本地分支完成分批提交並整合 `python -m rm27 doctor`、`python -m rm27 artifacts-gc`（已將本機 `artifacts/` 內 172 個 `.jsonl` 無損壓縮為 `.jsonl.gz`，釋放約 9.05 GB 空間並支援透明回放讀取）、契約 Schema 快取、`.devcontainer/`、離線 GitHub Actions 與工作區審查／衛生 Skills（`.agents/skills/`）。

---

## 1. 先讀這一頁

現行研究目標（2026-11-11 使用者澄清）是**無人機透過視覺辨識定位目標接觸板（接觸面），以相對板面的指定姿態用機腹接觸片受控接觸，接觸後分離並恢復穩定飛行與狀態估測，再以視覺重新辨識接觸面**。綠燈提供定位線索，實體接觸面是登記的接觸板；單次接觸與恢復先分開驗收，同架次重複接觸是後續整合里程碑。

| 研發線 | 已有能力／結果 | 還不能宣稱 |
|---|---|---|
| 跨倉契約與 G0 Handover | 六份 `0.1.0-draft` schema、`HandoverProtocol`、PX4 被動狀態／決策投影與原生型別建構通過 | 真實跨機線上交接、完整 Handover Dataset 就緒或接觸控制權轉移 |
| 新場地 + Ver2／ASM2 仿真（Sim） | 原生機庫起飛與外繞交接（0.5/1.0/1.5 m/s 名義速度 PASS）；簡化場景 PX4 閉環通過 | 新完整場地即時 PX4 SITL（碰撞步耗 >1 ms FAIL）、新場地受控觸板與返航落庫 |
| RM27 Non-RL（ASM2） | 連續感測估算管線、進場與合格首觸 PASS；Candidate F 離線架構與固定目標前綴診斷建立 | 正式 family 通過、30 ms C5 query 時限達標（20/20 FAIL）或完整 1 秒撞後無特權恢復 |
| RL | 獨立 `state_flight_working_v1` PPO 通過 Hover 19/19、±0.20 m Shift 4/4；E0／E1-A 工程接口通過 | Ver2 受控接觸已學會（Stage 1-A 0/19）、多 seed 穩健或直接 body-rate 內環 |
| PX4 與 Onboard | 真實 PX4 v1.17 SITL；142 g ASM2 無羅盤首飛、簡化視覺停距與 4 cm 保存參考保持（<9 mm）PASS | MTF 近地起飛預檢、原場地即時閉環、真實 VIO 融合或實機自主飛行 |
| VIO / SLAM | OpenVINS 離線／回放管線與幾何轉換測試 PASS；板端 KLT 前端幀率量測 | 相機–IMU 時序與外參標定通過（`VIO-P`/`S0` 仍 `PARTIAL`，adapter `INVALID`）、板端完整 SLAM 實時 |
| Tracking / RK3576 硬體 | PC/SITL 1.3 m 視覺停距、C++ 綠燈檢測器重構、V0 載板（`rk1`）UART6 + AIC8800 SDIO Wi-Fi／SSH 與單次重啟自動重連 PASS | V0 載板改版 Type-C、長時網路穩定、OS04A10／ICM-45686 實板接入、實拍高召回率與 15–25 m 捕獲 |
| MJCF | ASM2 142 g（3,522 簡化碰撞／15 接觸片）、機庫與可動基地滑台資產 | 可見幾何全部具備經驗證碰撞，或接觸／材料參數已實測 |

**最重要的閱讀原則：不同飛機、場地、控制器、導航輸入、驗收門檻的成功不能相加成完整能力。** 仿真真值不是相機定位；錄製輸入精確回放不是另一次獨立閉環飛行；單趟診斷通過不替代擾動與重複性驗收。

## 2. 證據標記與整理原則

- **本次核對**：直接讀取現有檔案、Git 狀態或結果 JSON。
- **既有紀錄**：引自原報告或活動計畫的歷史結果；完整逐日明細見 [歸檔快照](docs/archive/report_history_2026_11.md)。
- **工程假設**：為建模或研究指定的值，不是實測。
- **未完成／未知**：沒有相應證據，或原驗收仍未通過。

## 3. 倉庫架構與在哪裡工作

| 本地位置 | GitHub repository | 職責 |
|---|---|---|
| 根目錄 | `shiuhou/rm27_drones` | 跨組件契約（`contracts/`、`rm27_exchange/`）、機載整合（`onboard/`、`deploy/`）、版本釘選、維護 CLI（`rm27/`）與共用資料索引（`data/`） |
| `components/rm27_RL/` | `shiuhou/rm27_RL` | 訓練環境封裝、reward、policy、訓練／評估、RL Docker |
| `components/rm27_non_rl/` | 總倉擁有的本地 component | RM27 Non-RL 傳統規劃、Candidate F、引導、估測與撞後恢復 |
| `components/rm27_sim/` | `shiuhou/rm27_sim` | 共用原生物理（`packages/physics/`）、場景、合成感測、scorer、viewer 與回放（`rm_uav_mujoco` 為相容 symlink） |
| `components/rm27_drone_px4/` | `shiuhou/rm27_drone_px4` | PX4 固件介面（`rm27_px4_sitl`）、SITL、光流／測距設定與飛行任務整合 |
| `components/rm27_vio/` | `shiuhou/rm27_vio` | OpenVINS 主線、相機／IMU 錄製回放、時序與定位驗證（SchurVINS 暫停封存） |
| `components/rm27_slam/` | `shiuhou/rm27_slam` | 局部地圖、失鎖重定位及地圖輔助重新搜尋（單目研究基線） |
| `components/rm_mjcf/` | `CosmosMount/rm_mjcf` | 可重用 MJCF（含 `rm27_asm2_mjcf`）與 runtime meshes／場地資產 |
| `components/rm27_tracking_rk3576/` | `shiuhou/rm27_tracking_rk3576` | RK3576 影像採集、C++ 綠燈檢測器、預處理與影片回放 |
| `rm27/perception/vision/rm27_tracking_m3c` | `blademaster679/maixcam2_dart_vision` | 歷史 M3C Tracking 來源與回放對照（M3C 硬體已停用） |

主倉庫另保留 ArduPilot、`ardupilot_gazebo`、舊 RMUC2026 場地與凍結 G1 baseline（`rm27/autopilot/baselines/`）等 submodule；根層 `rm27/` 仿真模組已改為轉發至 `rm27_sim` 的相容入口。

## 4. 主倉庫任務與硬體基線

- **機型與場地：** 現行開發採用 ASM2 **142 g**（`data/shared_aircraft/` → `components/rm_mjcf/rm27_asm2_mjcf`）與 Ver2 **150 g**（`configs/drone_v2.json`）及可動基地（`rmuc2027_moving_base_mjcf`）；舊 **180 g / RMUC2026**（`configs/drone.json`、`configs/scene.json`）凍結供歷史重現。另 `data/aircraft_models/quad-132p6g/` 保存 132.6 g 實飛參數辨識對照模型。
- **感測與運算邊界：** **同時排除 GNSS 與磁羅盤**；唯一現行機載計算機為 **RK3576（YR7635 核心 + 自製 V0 載板）+ OS04A10**，飛控為 MicoAir743v2-AIO-35A + MTF-02P，電池規格 2S／520 mAh／95C；使用者回報手飛與基本光流表現已調穩（尚待對應量化日誌與全載荷複驗）。
- **未校準工程假設：** 模擬慣量、推力曲線、40 ms 馬達時間常數、偏航係數與接觸剛度仍屬工程估計，**禁止直接複製進真機飛控參數**。
- **驗收層級：** 根 `docs/MILESTONES.md` 維持 `S0`（歷史 ArduPilot 10/10 真值輔助短程起降）`passed`、`S1` `partial`、`S2–S5` `pending`、`S6` `deferred`；根級 1 s 穩定恢復門檻與局部實驗門檻不可混用。

## 5. 優先研究問題與目前缺口

1. **rk1 系統接入與 Camera＋raw IMU 基線：** 先確認當前供電／可信 IP 與 SSH；沿既有 H1→H6 順序完成系統、相機、raw IMU、時間、標定及 PC OpenVINS。Type-C 留硬體改版；PX4 地面融合及受控飛行另行安排，不提前進入 FF1。
2. **原場地碰撞即時性與跨場景錄製缺口：** 解決 3,522 碰撞幾何在原生完整場地超出 1 ms 步長預算的問題，並取得同趟兼具 PX4 狀態與原生目標場景的閉環資料以解鎖 terminal search。
3. **ASM2 Non-RL 撞後恢復與 30 ms Query 收斂：** 壓低單一 C5 query pre-scene／scene 計算耗時至 30 ms 內，解決離板速度上限與無特權撞後 1 秒穩定恢復矛盾。
4. **RK3576 真實感知管線（H0～H10）：** 完成可追溯 Camera + raw IMU 同步採集、外參／時偏標定、PC→板端 OpenVINS 驗證，並改善實拍綠燈檢測召回率與原生鏡片重獲能力。
5. **RL 受控接觸與動力系統辨識：** 突破 Stage 1-A 受控接觸探索瓶頸，並以實飛日誌與推力台量測收斂動力參數。

## 6. Git、本地資料與維護約定

- **本地提交與遠端狀態：** 本機 `astra/research` 與各開發子模組已收斂全部本地研究與維護提交，但**未經使用者明確指令不會自動 `git push`**；遠端 `main` 仍以已授權發布之快照（如 `a1c5ff5`）為準。原始大型附件（`RK3576/`、`data/hardware/*/raw/`、影片、CAD、`artifacts/`、`.agents/plans/`、`.agents/runs/`）皆由 `.gitignore` 隔離於本地。
- **維護與驗證指令（使用 `/home/shiuhou/venvs/mujoco/bin/python`）：**
  - 環境與契約健檢：`python -m rm27 doctor`
  - 根測試套件：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q`
  - Non-RL 測試套件：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest components/rm27_non_rl/tests -q`
  - 產物空間治理：`python -m rm27 artifacts-gc --prune-runtime-sources --compress-jsonl`（預設 dry-run）
- **報告更新原則：** 固定維護根目錄 `report.md`（不建立編號副本）；里程碑變更時同步更新對應章節與日期，並將冗長逐日收據下沉至 `docs/archive/`。

## 7. 來源索引

| 主題 | 主要來源 |
|---|---|
| 全局範圍／啟動／職責 | [README.md](README.md)、[START_HERE.md](START_HERE.md)、[AGENTS.md](AGENTS.md)、[docs/INTEGRATION.md](docs/INTEGRATION.md)、[docs/REPOSITORY_MAP.md](docs/REPOSITORY_MAP.md) |
| 視覺交付與機載系統 | [docs/VISION_REVIEW.md](docs/VISION_REVIEW.md)、[onboard/README.md](onboard/README.md)、[handoff_to_chatgpt.md](handoff_to_chatgpt.md) |
| 契約與 G0 交付 | [contracts/v0.1.0/README.md](contracts/v0.1.0/README.md)、[.agents/docs/G0_HANDOVER.md](.agents/docs/G0_HANDOVER.md)、[.agents/docs/PHASE4_OFFLINE.md](.agents/docs/PHASE4_OFFLINE.md) |
| 里程碑與硬體基線 | [docs/MILESTONES.md](docs/MILESTONES.md)、[docs/REAL_HARDWARE.md](docs/REAL_HARDWARE.md)、[configs/real_hardware.json](configs/real_hardware.json)、[docs/notes/rk3576_carrier_wifi.md](docs/notes/rk3576_carrier_wifi.md) |
| 各組件入口 | [rm27_non_rl](components/rm27_non_rl/README.md)、[rm27_sim](components/rm27_sim/README.md)、[rm27_RL](components/rm27_RL/README.md)、[rm27_drone_px4](components/rm27_drone_px4/README.md)、[rm27_vio](components/rm27_vio/README.md)、[rm27_slam](components/rm27_slam/README.md)、[rm27_tracking_rk3576](components/rm27_tracking_rk3576/README.md) |
| 完整歷史逐日紀錄與 SHA-256 | [docs/archive/report_history_2026_11.md](docs/archive/report_history_2026_11.md) |

## H2-CAM0 原生接入與首幀診斷

2026-12-02 H2-CAM0：原生I2C8/0x36讀得0x530441、os04a10 00.01.05綁定與CSI0 graph PASS；boot339a2273…ccadd已完整寫入/讀回，V0重啟/嚴格SSH/完整hash PASS（boot62ad3c98-f98c-487c-a068-f41f5e1d53d6），CAM1僅為隔離測試停用。2688×1520/BG10/non-HDR首幀12秒及兩次4/6秒有界診斷均0bytes/0幀，影像FAIL、10秒錄製NOT_RUN。串流中proc見MIPI ECC2=63265、DMA end全0，優先核對差分腳序/極性/接觸及模組實際lane；不是已證明硬體故障。一次完整I2C trace549次傳輸皆成功，包含0100=01；初始化錯誤不能直接當I2C斷路。實裝kernel反組譯另見s_power保留pm_runtime_get_sync正回傳參與錯誤判定的條件性缺陷，尚未量測該回傳/修改driver，與CSI錯誤因果未定。原始Bayer不旋轉；衍生預覽decode後轉180°，後續算法輸入與標定必須匹配，尚無可旋轉影格。證據 artifacts/rk1-os04a10-config/cam0-native-result.json。

RK3576 任務本輪驗收補記：兩個 SIH summary 均為 false，閉環驗收未完成。第二趟 probe 的 home 可能在上一趟未上鎖時建立，已修正啟動前等待條件，尚待重跑。影片觀測未具備校準的 NED 方位角。詳細限制見 handoff_to_chatgpt.md。
