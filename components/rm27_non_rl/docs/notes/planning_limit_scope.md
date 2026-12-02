# N1 規劃上限的來源、合理性與適用範圍

本次核對日期：2026-11-19。使用者已接受有目的的分段、減速及適度再加速；外觀不夠流暢或不是單調減速，不應單獨等同任務失敗。以下是規則審查與設計建議，**不是已修改的runtime政策**。原評分、門檻、controller、模型與歷史FAIL均保留。

核對對象為當前state-conditioned路徑、最新6條已保存constrained參考及其原始來源config。不是對全倉所有數字的完整認證。當前能力進度只在活動PLAN §0；本文件保存可重用的規則判讀。

## 限制分類與處置

| 限制／實際值 | 來源與目前作用範圍 | 合理性判斷與建議 |
|---|---|---|
| 正向加速度≤+.010 m/s²、速度回升≤.001 m/s | `asm2_contact_control._plan_profile`在forward_braking啟用時檢查整條參考，包含parent混合；2026-11-13為避免二次前衝加入 | **輪廓政策，不是物理極限。** 不宜作所有導航→末端的通用安全判據。建議限於明確選擇的單調制動輪廓及其合法邊界，其他階段記錄回升量／目的，不據此單獨否決。尚未修改接受邏輯。 |
| inverse-arrival代價+.008 m/s²、.0008 m/s回升 | `arrival_selection`內比上述硬gate再嚴20%的soft residual目標 | 若調整輪廓政策，必須同步檢查此上游代價；只移除下游gate仍會把引導需求拉向單調輪廓。不能把soft target誤認成第二套物理上限。 |
| 角加速度96.9 rad/s² | `ApproachTracker`: rate_gain 17/s × reference_rate 5.7rad/s；預檢拒絕，控制器每5ms亦限制reference_rate改變≤.4845rad/s | **現有追蹤器的參考變化限制，非實測飛機最大角加速度。** 必須暫保留相容性檢查；若要改，需比較原限速後reference、FF、torque/mixer及motor command，不能只提高validator數字。超限不等於已測得馬達飽和或物理不可行。 |
| reference rate5.7／任務rate6.0rad/s | .95×任務包絡6；tracker限制target rate及reference，runtime另檢查實際角速度 | 5%為規劃／控制裕度，6是任務包絡。均非已校準硬體極限；不能由此推出任意角速度方向／torque都可達。保留任務值；裕度需靠實際跟蹤誤差驗證。 |
| 每旋翼0–1.103625N、lag40ms | shared plant metadata、mixer及MJCF的ctrlrange/filterexact；controller inverse lead也使用 | **當前模擬模型的硬命令範圍／響應假設。** 不可為候選通過而改；metadata明標PROVISIONAL Ver2，不能稱真機已辨識能力。可達torque還依collective、慣量、當前motor activation、軸向而變，不是單一alpha常數。 |
| 任務總速.95m/s | source config；runtime實際COM速度包絡／停止與正式FAIL | 已約定的試驗安全／任務包絡，非物理最大速度或不可恢復邊界。保留正式判定。歷史超速診斷不會改變這個要求。 |
| reference總速.8075m/s | .85×.95；原planner與獨立screen檢查參考速度 | 15%工程裕度，不是另一條物理極限；本次六案全通過，並非本次阻塞。不先改；未有誤差分布證明15%恰當。 |
| 實際tilt46°／reference41°／垂直specific thrust>3m/s² | config包絡、planner減5°及`acc+gravity`的z分量 | 包絡與規劃餘量分開。3的單位是m/s²，不是N；不是motor推力極限。需按姿態控制與垂直可控性驗證，現6案未受此阻塞。 |
| 接觸點法速0–.4、切速≤.25m/s；姿態18°、表面法線20° | native ContactScorer在有承載的原生接觸對上，使用接觸前完整速度及ω×r；planner將部分要求延伸到near窗口 | **保留原首觸評分數值。** 不可把COM速度等同接觸點速度，也不可把首觸閾值套到遠端整段飛行。近板預測擴展有提前防護價值，但應獨立命名／報告，不說成已發生首觸FAIL。 |
| full-surface gap span≤.00005m，碰前20ms | `surface_window`對整個底面所有最低頂點檢查；不是原native first-contact scorer條目 | **50µm名義貼合輪廓要求**，不是已驗證感測精度／接觸安全必要條件。使用者不要求前後片同時承載；建議將貼合程度作品質目標，只有證明與合格首觸／禁碰相關的部分才保留硬gate。此為設計建議，原gate尚未移除。不能用它與3mm估測stress的數值差直接推論矛盾，兩者分別是名義幾何與擾動。 |
| 5mm近板窗口 | `contact_planning.contact_lead_clearance_m`選出需檢查點速度／姿態的參考時刻 | **檢查啟動距離，不是接觸事件，也不是要求底面永遠離板5mm。** 維持警戒作用；與實際首觸結果分列。 |
| 5mm plane error／5mm最大penetration | native scorer兩個不同容差；plane error還被tracking normal allowance重用 | 保留原評分；不是允許機身任意穿透。將同數值重用為估測殘差預算是額外模型假設，不能說已校準confidence。 |
| 5mm leveling clearance | 原離板回正gate對估測姿態至目標姿態的plane clearance，包含incremental分支 | 明示工程餘量，非全場景連續安全證明。保留這個scope，不能縮小以躲避幾何問題；不應把固定COM旋轉掃掠當所有平移＋旋轉路徑的物理必要條件。 |
| 全機有限幾何／禁止pair | 原碰撞資產、native scorer；SceneClearance靜態保守hull查詢 | 保留禁止pair、有限板邊及真實幾何。**現SceneClearance檢查dist≤0，不是對全軌跡驗證5mm距離。** 有preview時預設只查到near-window起點+5ms；傳更晚end_at仍取min，不能延長這個內建截斷。早期PASS不是完整機動淨空證明。 |
| footprint stress：0.5°、3mm、.022m/s、40ms | `footprint_reserve`短期gravity coast、有限底面與估測／姿態擾動假設 | 明標ASSUMED_STRESS_NOT_CALIBRATED。不是航向誤差界、confidence或可恢復集合；不能為通過而縮stress。tracking需扣當前真實估測殘差，不再額外追求零側偏。 |
| 8cm分離、1s穩定保持 | runtime評估；保持還需tilt≤10°、rate≤.5236rad/s、speed≤.3m/s、altitude loss≤.3m及無secondary | **任務成功定義**，保留。這些穩定態條件不能套到整段敏捷接觸；.3m/s不是全程速度上限。2s recovery deadline目前約束穩定開始時刻，1s hold另驗證，不應錯說必須在2s內完成全部保持。 |
| 30ms完整query、5ms控制、200ms查詢、60/110/160ms lead | 目前架構與已批准時序契約 | 目前仍是正式計算契約，非物理極限。重新評估建議將30ms效能目標與依ACK／apply／資料／parent窗口決定的hard拒收分離；正式值尚未修改。不能按每候選重開預算，混合與parent有效期仍須覆蓋全接續。見下節期限重新評估。 |
| .85–1.6s duration bounds、原節點／混合長度 | 本輪候選family與既有搜尋配置 | 搜尋／架構選擇，非所有飛行可能性。有限family無解只能報該family無解。先查哪個時間段限制動作，再有界驗證，不靠無限制拉長時間。 |
| 本輪vx下界min(起末正速度)約.0691m/s | 隔離constrained診斷求解中的實驗約束，至aligned前 | 不是正式任務驗收數字。使用者接受分段後，不把「看起來慢」當FAIL；仍要分辨任務所需帶速與任意曲線回擺。沿斜面尾段可有world-x負速度，不新增全程vx≥0。 |

## 用現有六條資料核對範圍

只重建保存係數，沒有新候選／optimizer／physics。`n1_b_limit_scope_01/review.py`比較解析角速度與原獨立差分角速度的近板點速，重現之前最大值至1e-8m/s內。

| 案例／時長 | 首次超.25的參考時刻s | plane crossing sample s | near窗口最大切速m/s | scope |
|---|---:|---:|---:|---|
|4.560 / 1.28|5.919063|5.994005|.268041|碰前near窗口超限|
|4.560 / 1.60|無|6.314000|.244946|此項PASS|
|4.760 / 1.28|6.019063|6.094005|.268769|碰前near窗口超限|
|4.760 / 1.60|6.341000|6.414000|.257537|碰前near窗口超限|
|4.960 / 1.28|6.215066|6.294005|.291380|碰前near窗口超限|
|4.960 / 1.60|6.540050|6.614004|.263858|碰前near窗口超限|

五案超限均發生在碰前近板窗口，並非post-impact假想延伸造成；解析與差分都支持此結果。但六案first-plane-support及碰前20ms全底面最大切速約.1237m/s，都低於.25。**「near警戒窗口拒絕」不等於「已測得首觸切速超限」。** 本次沒有原生首觸。

4.760/1.60原5ms preview通過，1ms獨立near檢查仍有.25754超限；不能以較稀疏口徑翻案。所有原FAIL保留，時間域不同的最大值分開報告。

角加速度六案97.423–108.835>96.9，峰在aligned接縫附近；只表示超現追蹤器參考限制，尚未計算被early return擋住的完整inverse-motor demand，不能宣稱馬達一定超限。即使不以shape／alpha直接定性物理失敗，五案仍有near檢查FAIL，唯一near PASS案有tracking reserve FAIL；沒有可自動升格合格的候選。

## 建議的修改優先序與驗收

1. **先修規則語義／分類。** 分段及有目的的再加速可接受。將全程單調shape約束與任務安全分離；下次接線若落地，必須同時改generator的目標、inverse-arrival residual、原validator與獨立screen的scope，保留legacy結果比較，不能只刪一個early return。單調制動profile的必要假設及parent混合窗口需明示。
2. **再驗證96.9的控制相容性，不直接上調。** 從同一保存參考量測原reference rate limiter造成的誤差，列出限幅前後姿態／rate、慣量與mixer要求、motor lag與command bounds。由這些證據決定是需要重新安排姿態轉換，還是現reference limiter過於保守。現在沒有實證替代alpha上限。
3. **分開首觸評分與提前警戒。** 保留native .4/.25等條件；5mm near、50µm全底面span與20ms全貼合各自標註政策來源。若重設窗口／貼合gate，需證明接觸位置、點速度、有限板邊及完整禁止body幾何不退化，不能用只有名義endpoint可行取代。
4. **最後才評估沒有被證據指向的margin。** .8075速度、41° tilt、stress等目前不是主要阻塞，不先掃參數。0.95任務速度、禁止碰撞、8cm／1s等正式驗收維持。

本輪完成規則審查與已存資料核對，沒有修改runtime邏輯或值。具體新controller／模型／schema修改與新Native不是本次審查的自動後續。規則尚未正式改版前，歷史及現行候選資格仍按原標準。

## 原始來源

- `rm27_non_rl/asm2_contact_control.py`：`_plan_profile`、`surface_window`、`preview`、`ApproachTracker.reference_demand/command`。
- `rm27_non_rl/arrival_selection.py`：inverse代價與`tracking_margin`；`terminal_selection.py`：獨立near窗口、shape、motor檢查。
- `rm27_non_rl/asm2_integrated.py`：實際包絡、leveling、separation與hold評估。
- shared Sim `simulation/asm2.py`：有承載contact scorer；`simulation/clearance.py`：有限場景取樣查詢。
- shared aircraft `aircraft.json`、`v1.0.0/models/plant.json`、`asm2_isaac_proxy.xml`：模型身份、provisional provenance及actuator限制。
- `.agents/runs/n1_b_state_feedback_01/dev01/config.json`：本次實際配置；`n1_b_constrained_motion_01/results.json/analysis.json`：六案原值。
- `.agents/runs/n1_b_limit_scope_01/results.json`：本審查重現值、逐檔hash、積分攔截與保存核對；`review.py`一次性producer。


## 30 ms期限重新評估：效能目標與可採用窗口

30ms是固定的完整query預算；5ms是控制週期，200ms是查詢週期，60/110/160ms是相對query start的候選生效提前量。這些值不可互相替代。未找到30ms由機體物理上限或實測硬體最壞執行時間推導的依據。

當前native runner在同一thread呼叫FlightRuntime.update，結束後才推進MuJoCo；求解wall時間不會同步推進simulation time。因此「超30ms」目前是計算契約違反，不是延遲飛行的物理證據。即使query20ms，若真實控制也被同thread阻塞，仍不能聲稱滿足5ms控制週期。要驗實時可用性，需讓控制／感測持續前進並明確建模規劃結果延遲送達。

使用原保存G0包的邏輯重放顯示：query .960s、apply1.020s、ACK截止1.015s；結果或ACK於query後31/34/40/45/50ms完成，量化至下一5ms tick後仍可按原協議預留交接。54ms完成量化為55ms，已錯過ACK。這不是允許把deadline直接改成50ms：該分析沒有通訊、排程抖動或重檢耗時，且只有原三個dev來源。

原snapshot最老量測.940s，到1.020s age80ms，在90ms上限內只餘約10ms；較晚資料處理不等於能任意延後參考起點。延後apply須重新檢查timestamp／預測／父reference混合、authority與freshness，必要時重新生成候選。交接時必須用當下可取得且有效的state，原snapshot仍是歷史邊界，不能偷偷刷新其量測時間。

建議將30ms記為效能目標；硬拒收依預定ACK／apply窗口、原計畫有效期、父參考及祖先的完整混合支援、控制權和估測適用性決定，另扣有證據的交付／排程餘量。硬期限內超效能目標者單列「時序有空間、效能未達標」，不要直接等同物理失敗；超窗者拒絕候選。是否能繼續舊參考或制動退出，必須有該時刻的有效性與已驗證路徑，不能把拒收或停止模擬稱作安全退出。

這是重新評估的設計建議，非已落地runtime；原30ms判定和全部歷史FAIL不變。來源為`asm2_integrated.run`、`PendingPlan`／`parent_support`、`GreenGuidance.moving_support`及原`HandoverProtocol`，逐案重放結果在`.agents/runs/n1_b_deadline_review_01/results.json`。


## 2026-11-24：明確的MINCO家族scope決策

上表保留2026-11-19審查來源。現在新增明確opt-in：
`green_guidance.contact_feedback.forward_policy=CONTACT_FEEDBACK_PHYSICAL_GATES`，
且feedback enabled及候選MINCO generator/construction必須完全吻合。
`planning_policy.forward_policy`在原producer與獨立screen共用；完整parent曲線
+.010m/s²／.001m/s的峰值、margin及legacy FAIL仍記錄，舊家族／預設原hard政策
不變。這是輪廓政策scope修正，不是放寬speed、motor、rate、tracking、幾何或contact
安全門檻；未知家族／policy fail closed，歷史FAIL不能回填成PASS。
新MINCO線性構造與回饋不使用舊inverse soft residual；舊inverse caller保持原式。
本批證據與實際限制只在PLAN §0及`n1_b_query_allocation_01`，不在此複製進度。
