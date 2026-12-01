# RM27 Non-RL 長程研究交接（2026-12-01，單一 C5 query 突破 30ms 並正式落檔）

Goal **ACTIVE，未完成**。目前保留的同場景固定目標前綴仍是 `fixed_target_range_noise`：原10個local gates與固定目標tracking通過，正式family FAIL、authority unavailable、這條固定目標鏈實際C5採用／接觸／恢復 NOT_RUN。前五批共20次query均在30ms deadline FAIL（另兩批query前軟體回歸FAIL、各0次，原件保留）；**本輪新增 `fixed_target_single_query_hotpath` 經 hot-path 數值等價優化後，4/4 次相同 exposed query 全數在 30ms 內完成並通過 `candidate_scene`（`pre-scene` `21.857–22.027ms`、總 `query_wall_ms` `28.145–28.263ms`）**。575拍原控制前綴及完整名義forecast保持等價，6個相關測試檔（含 `test_asm2_contact.py`）`416 passed`。0新增Native／physics／非線性solver；所有作業已結束。五趟既有Native資格與失敗保留。

Repo `/home/shiuhou/Projects/rm27_drones`，`astra/research`／HEAD `9ea80518259173c15882ae8a3ab6059eb2643336`及原有大量WIP保留。下文 RUN = `components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01`，各batch在RUN的 `state_path/`。唯一PLAN為component `.agents/plans/plan_asm2_autonomous_handover_01.md` §0；此為派生交接。root report/export留給並行owner。

使用者最新貼文全文已讀，是對較早live_brake的研究建議，非新SPEC或必行方法順序。v3與RL交換包亦是來源；本線沒有使用RL policy／teacher／checkpoint控制，RL的BC6/7接觸、0/7恢復保持獨立分母。Space／Vault沒有可用連接，使用本地材料。已核相關AGENTS／engineering／SPEC／DESIGN。現行SPEC把首次實體試驗的qualified first contact與長程完整恢復分開；本次沒有實機資格或操作。

## 本checkpoint：保留物理檢查的單一 query

已讀最新貼文全文。其C5／高階導數與馬達延遲的判讀支持已有局部機制，但貼文主要評述較早live_brake；不是本次新指令、正式規格或必行方法順序。本線依實際瓶頸決策，沒有採用RL policy／teacher／checkpoint。原live_brake成功與現在固定板query仍未採用是不同案例。

`RUN/fixed_target_query.py`從實際記錄的PX4 ODOMETRY、合法父參考、已發motor prefix與連續名義模型產生一次C3→C4→凍結C5。query內檢查source id/kind/epoch、timestamp semantic、parent digest、history endpoint/steps，再預測apply狀態；保留構造condition／endpoint／exact seams、preview、原1ms dense／tracking、完整4ms inverse／motor bounds、同history首50Hz命令、原5ms parent及candidate scene、serialization及單一絕對30ms deadline。沒有future observation或dispatch，authority始終False，family仍真實拒收。

研究用1282點codec／scalar回歸移到query外，原`construct()`仍預設執行它；每次`construct_reference()`保留構造殘差與物理接縫檢查。PathController將已知參考的四個forecast拍批次求值，當前model仍只推進一次，逐拍motor bounds未減少。Taylor cross使用既有三分量算術。最新`DeferredReference.samples()`對mixed grid只計算各分支負責的時間；VectorInverse批次方法以三軸scalar算術保留nonlinear integral的先輸出後更新與限幅，避免每拍建立小array。沒有提高多項式階數、放寬scorer或改動正式接口。

| query batch | 實際queries | 完整pre-scene工作 | 觀測總wall（scene可能已截斷） | 完整30ms |
|---|---:|---:|---:|---|
| single_query |4|42.847–44.013ms|45.064–46.342ms|0/4|
| single_query_batched／checked |各0|prefix回歸FAIL|未開始query|NOT_RUN|
| single_query_history |4|27.629–32.055ms|30.086–33.975ms|0/4|
| single_query_cross |4|26.520–27.527ms|30.073–30.095ms|0/4|
| single_query_partition |4|28.536–29.703ms|30.581–31.634ms|0/4|
| single_query_integral |4|26.692–27.944ms|30.081–30.117ms|0/4|
| single_query_hotpath |4|21.857–22.027ms|28.145–28.263ms（完整scene PASS）|4/4|

表中batch位於RUN/state_path/fixed_target_*。每批各1冷context、最多4queries／C3C4C5各4、180wall、0Native／physics／非線性solver。最新 `single_query_hotpath` 透過葉節點 `brentq`、全域包圍 `_minimum_support`、trace 姿態角、`preview()`/`VectorInverse` 改用 `_minimum_support`/`_cross3`、預計算多項式導數權重、展開 4 階 Taylor 級數及去除 `ReferencePath`/`nominal_brake_screen` 重複求值，在不刪減採樣點或門檻的前提下把 4/4 次相同 exposed query 壓進 30ms；仍為同一 exposed 來源，不是新初態或 robustness。前五批 20 次 FAIL 與兩個 0-query FAIL 原件保持。

發現並修正兩項具體接線錯誤：inverse=False forecast分支曾把整個4×3陣列當單拍rate，已修成逐row，與原scalar controller fixture完全相同；首free state的source time比release早4ms，原PathReference線性回溯而通用codec polynomial夾起點。ReferencePath現以明示predecessor保留before-start語義，沒有已知ancestry則拒收，亦保留terminal constant-acceleration tail而非虛構hover。修復前prefix request差8.873e−6rad/s／collective1.379e−5N的兩個0query FAIL保留。

修復後575拍實際controlprefix最大request差1.28647e−14rad/s、collective4.44089e−16N；nominal prefix差≤4.72e−16，before-query4584steps，model不被forecast修改。release只support，首free dispatch+4ms對應reference+8ms，query模型處理now+4ms恰好一次，沒有重置history。partition／integral的7組完整forecast NPZ與cross逐值相同。舊sampler獨立oracle、scalar `.at()`、亂序／重複／exact knots及nextafter／空grid／尾段均通；C5 mixed-grid12次微計時median1.879→.906ms，C3無改善。inverse的360拍old/new局部測量約2.17→.33ms，4組batch/scalar加1組實際正負clamp驗證通，不外推整體runtime。最終194項guidance／codec／state-conditioned tests PASS、11個本次涉及Python語法通。沒有重跑未受影響的飛行或全倉驗收。

前三個有query批次的原頂層construction counter為0，是舊三候選diagnostic-loop欄；實際分母由各query_results證實，原件未覆寫。current已補query計數與中斷保存，最新兩批頂層各4/4/4核對通。早期漏存helper的七份不同executed bytes由保留來源與patch恢復且逐一匹配原result SHA，`source_recovery.json`明示事後重建，不冒稱原始捕獲；最新兩批直接保存hash集合內全部executed來源。

保留：數值等價、局部與 `single_query_hotpath` 的 4/4 完整 30ms＋scene PASS（同一 exposed source）、失敗前綴修復及來源／歷史 guard。否決：任何實際採用、接觸／恢復資格、正式 family/authority 或泛化 robustness 主張。原五趟 Native、前 20 次 30ms FAIL 與全部歷史 scorer／failure／gates 保持。

## 新增的實際能力與失敗

此前支撐點離實體板約2.46m，超出本地2m envelope；不能把virtual terminal成功直接接到固定板。新同場景fixture明示支撐位姿 `[10.65,0,1.1956609949410892]`／identity attitude／零速度，局部path位移 `[.5,0,−.03]`、delay.3s、duration3.2s，完整5s飛行。原25deg/.95m_s/6rad_s/2m水平/.5m垂直/no-contact停止界與hold gates未改。沒有新C5 dispatch或碰撞。

| batch／唯一改動 | Native與原local判定 | RMS位置 | 尾1s最大位置／速度／tilt |
|---|---|---:|---|
| fixed_target_capture：原range height | 1/1；+2.972s垂直+.501452m超界，FAIL；82.674wall |170.017mm（未完成）|NOT_RUN |
| fixed_target_baro：baro height、conditional range |1/1；有界完成，但hold FAIL；81.352wall|116.956mm|196.061mm／.047569m_s／.993834deg|
| fixed_target_baro_noise：BARO_NOISE=.02m |1/1；原10gates PASS；81.033wall|24.189mm|24.414mm／.041805m_s／1.218848deg|
| fixed_target_central_flow：body-ray central-pinhole flow深度 |1/1；原10gates PASS；81.276wall|6.456mm|7.581mm／.028879m_s／1.095122deg|
| fixed_target_range_noise：RNG_NOISE=.01m、SFE=0 |1/1；原10gates PASS；91.130wall|4.885mm|8.773mm／.021091m_s／.596398deg|

最後四趟各1251個4ms frame／5.004s，無觀測飽和、ULog dropout、接觸，source hashes皆不變。每batch預登記1Native、45sim/5free/300internal/360parentwall、preflight180與analysis180，0solver/GPU，昂貴job串行。五趟不是同完整初始化狀態反事實；baro_noise與central_flow全部parameter readbacks相同，range_noise僅兩個預登記range參數及其hash改變。全部原raw、preflight、失敗及executed sources保留。

## 物理／估測因果

初始FAIL：vertical ray約+1.436s先跨到試驗台，body-down ray+1.588s才跨；最大vertical/cos與真bodyray slant差.476528m。地面−.31m、台頂約+.199m。原range-height融合282/282、無reject，把台面上升混入飛行高度；query2.304時acquired z估計偏−.518337m，末約−.618274m。控制器依其估測增加推力，上升超界。這些真值只供離線診斷，從未回饋controller或後驗座標校正。

baro profile為 `EKF2_BARO_CTRL=1,HGT_REF=0,RNG_CTRL=1,RNG_A_HMAX=1`。四趟baro試驗free-flight全段實際flags為baro_hgt1/rng_hgt0/rng_terrain1/optflow1/optflow_terrain1；不是假設conditional range永遠terrain-only。曾提議RNG_CTRL0，被原碼查出也會阻止terrain啟動，在Native前修正；原proposal/preflight存range_disabled_not_run，沒有這設定的飛行。

原numerical pressure sigma=.002hPa，近本高度解析轉換.016651m，而原BARO_NOISE=3.5m。只把EKF measurement noise匹配為.02m，保留生成噪聲，修復主要高度tracking；這是模擬校準，不是硬體baro推薦。

原數值flow用vertical ray/cos tilt，range用bodyray，台邊看見不同表面。`CentralRayFlowRange`改為central-pinhole bodyray深度，仍非rendered image或camera footprint平均。原producer每拍只呼叫一次，保留noise draws、20ms packet與原時鐘；只以差分把deterministic rectangle換成正確bodyray trapezoid。packet distance保留當前endpoint值，不能把它誤當flow區間平均。4個真producer/wire fixtures（常深、深度邊、初始無效、packet邊界無效）全通，誤差≤1.09e−19；review發現並在Native前修正previous endpoint validity，跨packet保存。全部0physics。

中央光流修正後query source-time：x物理tracking+.369mm、估測偏差+7.340mm、觀測residual+7.709mm；沿板估測+7.854mm、物理tracking−1.408mm。原baro_noise同query則x估測+37.457mm／物理tracking−11.632mm。先有估測偏差再有控制制動落後，現有證據不支持先提高位置gain。

ULog另見台面過渡range預測HAGL落後量測約79.6/48.9/12.7mm（各aid sample相對release約1.65/1.69/1.73s）。flow移到積分midpoint再扣EKF半步，range/flow在延遲融合域；flow使用filtered terrain，且同次EKF更新先flow後range。不能把發布時刻的dist_bottom直接比當前物理depth。新對照 `fixed_target_range_noise`保留上述全部設定，只令RNG_NOISE=.01m、SFE=0，對應原1cm量化而無隨機/比例噪聲；.01高於量化sigma2.89mm且為官方下限。原10gates全通，tracking首次通，range lag相同sample窗口降到21.7/11.8/−.27mm，flags確認仍baro1/rnghgt0/rngterrain1/flow1。保留此私有候選；尾位置由7.581增至8.773mm但仍低於原30mm，不能稱所有指標都改善。正式family與完整任務未通。比較raw/hash在該batch diagnosis.json。

## 從 actual PX4 前綴生成固定目標 C5

新 `RUN/fixed_target_shadow.py`只讀註冊query前綴（release+2.304s），apply+60ms、parent保留24ms，T1.28／alignment.04／slope offset−.008，沿用凍結collars[.32,.12,.24]與tailfractions[.646131415,.191781580,.162087005]。每context1C3→1C4→1C5、3full-demand screens、180wall、0physics/solver；原capture失敗後shadow明示NOT_RUN，額度未轉用。

| shadow來源 | C5 nominal request peak | slope used／available | normal used／available | 判定 |
|---|---:|---:|---:|---|
| baro |4.764780rad/s|見raw，FAIL|見raw|tracking FAIL、family FAIL|
| matched baro noise |4.764706|20.851／4.453mm|12.297／5mm|tracking FAIL、family FAIL|
| central flow |4.764693|5.734／4.453mm|4.177／5mm|tracking FAIL、family FAIL|
| matched range noise |4.764706|2.798／4.453mm|3.329／5mm|tracking PASS、family FAIL|

其餘原dense物理項、entry flightbox／parent support／parent及terminal scene／surrogate continuity通，nominal首50Hz rate/collective差0。wall3.815/3.677/3.714/3.636s是完整離線診斷，非30ms runtime。baro原runner少明示entry/support，已由獨立supplement補驗、原result未覆寫；current runner已包含。

座標來源是本fixture明示同向軸R=I，平移只由declared support減release ODOMETRY原source-time位置校準一次；不從runtime truth取值、不fit yaw、不後驗refit。完整父多項式樹平移，1001點PVAJ parity通。保留release attitude residual，沒有把完整world-X姿態構造假冒yaw協變。這不是正常導航、視覺定位或通用target registration。

Motor initialization從[0,max]區間用實際已發force prefix／40ms一階模型推進，2.304s後區間寬<1e−10，apply預測只hold最後已知command；非量測馬達activation。raw source id/epoch/estimator-reset/clock保持；private screen分類SENSOR_ESTIMATE不是新權威。future timestamp明示prediction，姿態hold。source→apply跨度72/76ms包括12/16ms sample age，未找到時序錯置。`tracking_input_scope`補明本gate吃的是predicted apply residual，非未來觀測。

三種history保持分開：actual issued-force的activation模型、legacy5ms/direct-motor ApproachTracker surrogate、4ms reference-only PX4 inverse。舊surrogate continuity不是actual PX4採用。正式family/source/authority、channel acquisition/covariance與完整30ms仍未建立；沒有擴大白名單或繞過拒收。

## 沿用的能力與負結果

- `state_path/live_brake`已有actual ODOMETRY→三軸控制→帶速C5重規劃採用→1s採樣保持；private planning17.855ms、首命令差0、尾21.414mm/.013541m_s/.212881deg。兩個凍結方向／query新例亦通。舊baseline/inverse因CAL_BARO1_OFF的嚴格參數pair FAIL保持。
- `state_path/terminal_primitive/range_validation/lateral_return_shape`耦合回正與制動通過virtual terminal＋13local gates；T=.467557、braking=.819389、split=.285080，尾26.995mm/.042287m_s/1.400868deg。斜向yaw22.459rad/s及turnsplit／partialinverse／body-Z spin各具體負例保留；無效runtime選項已撤，非物理無解證明。
- `terminal_c5/fresh_query/{nominal,near}`從歷史legacy estimated prefix5.28/6.28 fresh生成C5，request4.584435/5.613538；物理/scene/tracking通、familyFAIL。這不是新PX4當趟接觸證據。parent-lead scene另補PASS，原件不覆寫。
- 歷史paired observer nominal11.895／near12.875有qualified contact、separation、legacy recovery和4cm續飛＋2s hold；left首觸後hullFAIL。FC1 direct曾首觸／分離／legacy恢復後continuationFAIL。接縫平滑降低命令跳變但未改善恢復。各自model/source/scorer/分母保持，沒有移植資格到新鏈。

## 程式、產物、重現與下一步

模型142g／3522colliders／100µs implicitfast／40ms motor，MJB SHA256 `637dfcb15f4babe8921bbf8075f23adf5c00bb51a754fbf41777d1a521b55904`。既有range-joint-variance firmware binary `68af9d737d4b67e75cfd1e50d054439c6b30eefbb66f2f92524adb6f06f630cd`，位於 `/home/shiuhou/.codex/worktrees/rm27-range-joint-variance/PX4-Autopilot`；本次未改firmware。baseline binary和兩個替代research patches分別保留，不表示同時啟用。

修改包含RUN的bench.py、state_path.py、terminal_c4.py／terminal_c5.py、fixed_target_shadow.py／fixed_target_query.py及既有分析工具；component 端另修改 minco_terminal.py（mixed-grid 分支求值）、terminal_selection.py（sampled_screen 葉節點 brentq、全域包圍 _minimum_support 與 trace 姿態角）、asm2_contact_control.py（preview 改用 _minimum_support/_cross3、_SEPTIC_POWERS 及 demand 改用 _cross3），test_guidance_c3.py 擴充相關既有回歸。shared runtime whitelist、正式接口、scorer和RL未改。未commit/push、無訓練／硬體／外部付費資源。重用原gates/preflight，並實跑 6 個相關測試檔（含 test_asm2_contact.py）`416 passed`。

原件：各batch的path_inverse含frames/commands/telemetry/ULog、完整readbacks、executed sources；fixed_target_shadow含result/reference/demand.npz；初始與central batch有scene_height_diagnosis.json/png。共用四趟圖與參數/flags/source-time分解為 `state_path/fixed_target_comparison.json/png`（.923wall/0physics、全部inputs_unchanged）。其中baro_noise與central_flow readbacks完全相同，全部初始化狀態未相同。原失敗資料不覆寫。

從repo root，設定：

```bash
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH=components/rm27_sim:components/rm27_sim/packages/physics:components/rm27_non_rl:.
RUN=components/rm27_non_rl/.agents/runs/n1_long_fc1_px4_response_01
PY=/home/shiuhou/venvs/mujoco/bin/python
```

已登記、尚未消耗的batch依次用 `$PY -B "$RUN/bench.py" preflight --batch-dir <batch>`、`timeout --signal=TERM --kill-after=15s 360s $PY -B "$RUN/bench.py" path_inverse --batch-dir <batch>`、`$PY -B "$RUN/analyze.py" --batch-dir <batch>`、`$PY -B "$RUN/fixed_target_shadow.py" --batch-dir <batch>`。不得重用已啟動arm或shadow目錄；新重現先在同PLAN登記新空batch。可按保存命令重算分析；ray/comparison工具拒絕覆寫已有衍生結果。

計時診斷 `state_path/fixed_target_runtime_profile`額外1context、C3/C4/C5各1／3screens／0physics，4.435wall含profiler；六組完整結果與原shadow逐值相同。cold scene XML1.140s、MJB兩載入.262s、geometry.200s；C4構造31.906ms（含1282逐點scalar與codec研究檢查）、C5構造15.922ms、三dense screens28.575ms、三demand84.241ms、五scene checks17.982ms。這些是帶instrumentation的離線成本，不能相加當完整runtime30ms。cost.prof/cost_summary.json保存原profile與數值parity，後補的重複啟動拒絕檢查0physics/0construction且原profile hash未變。

單一 C5 query kernel 在 `single_query_hotpath` 已壓進 30ms（28.145–28.263ms），但尚只消費 recorded prefix，真正當趟呼叫／apply fresh rechecks／terminal exit 尚未接線，execution_horizon 只為 metadata。下一步：（第 2 步）提出正式 C5 family＋`forward_axis`＋`authority` 的 reviewable proposal（codec 現不允許無 `forward_segments` 單帶 `forward_axis`，須保留原 `+.010/.001` legacy shape 報告及所有物理 gates，不能假冒 C3、改 LEGACY 或以 `axis=None` 繞過）；（第 3 步）將 `fixed_target_query` 接進 `PathController._replan` 與 `bench.py` live 模擬（即時 40 ms 馬達 activation 累積、`release` 平移對齊與預編譯 geometry/clearance、`apply` 重檢與暫時非接觸減速/停穩退出）。正常 Onboard 入口、正式 target/frame 與 authority、完整 N1-B 30ms、canonical 四 Q coverage、同一趟 qualified contact→separation→stable recovery 尚未完成。重大正式接口變更先做具體 reviewable proposal；既有私有研究授權繼續，不逐候選等待批准。

單一query重現沿用上述環境及runner：先依PLAN登記新的空query batch（同registration格式），再執行 `$PY -B "$RUN/fixed_target_shadow.py" --batch-dir "$RUN/state_path/fixed_target_range_noise" --query-dir <new-registered-query-batch>`。既有八個query batch均已結案，不能直接重用。可核對各batch registration.json、fixed_target_shadow/{query_results.json,result.json,executed_*.py,nominal_forecast.npz}；`partition`/`integral` 根目錄另有 sampling_parity／inverse_parity／forecast_parity。原 `state_path/fixed_target_query_timing.json/png` 保留為 `hotpath` 之前的 7-batch 衍生比較，原timing／FAIL原件保持。尾部兩個互斥歷史firmware patch逐byte保持，本次未改firmware。
