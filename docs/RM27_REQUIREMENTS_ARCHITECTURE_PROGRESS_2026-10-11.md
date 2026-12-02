# RM27 完整需求、實現架構與研究進展總報告

整理日期：2026-10-11。範圍：從最初 aggressive-contact 構想、whole-maneuver、teacher／student，到飛控整合、第一視角約束與目前可核查的 PX4 工作。

這份文件把三類內容分開：**使用者的原始需求、截至本次核查的實際成果、作者建議的後續實現方案**。它是依據本對話與現存文件重新整理的完整總報告，不是假稱找回了一份逐字原始規格。早期長訊息有截斷處，未補造其中未見內容。

本次只做文件與證據核對，沒有重新訓練、執行飛行、修改飛控參數或重跑測試。引用的通過數來自歷史實驗與此次讀取的產物；不把它們寫成本次重新驗證的結果。

## 1. 最重要的結論

最初的目標一直是：**從機庫出發後，整段位置、速度、姿態與推力就為指定部位接觸和接觸後恢復服務；同時動作必須適合真實感知與飛控。**

目前已經有兩條實質成果線：

1. **高動態控制研究線**：六自由度 MuJoCo、底部 bumper 物理接觸、全場 continuous maneuver、恢復、返航、teacher、資料集、純 BC 與 hybrid 比較、ArduPilot SITL，以及視野約束的軌跡搜尋。其主要優勢是快、可分析、可重現；尚未完成真實視覺與目前目標飛控下的高速可靠全任務。
2. **PX4 完整任務工程線**：另一個工作區已接通 PX4、當次飛行影像、native OpenVINS、EKF2、影像裝甲定位、接觸推斷、恢復、AprilTag 返庫、LAND 與自動停槳。名義完整任務 V3 的獨立啟動批次為 **20/20**。但這是另一套低速控制器、150 g 模型及不同接觸設計；不能視為原本高速底部 bumper teacher 的部署成功。

最關鍵的未完成項是：**把高動態、指定底部接觸、視野保持和真實飛控動態結合為同一套可驗收的策略。** 現在不能把兩條線各自的最佳結果直接拼接成一個已完成系統。

近期使用者看到 FPV 後指出的問題完全成立：能碰到、能恢復，不表示航向合理、畫面穩定、綠燈持續可見，或 SLAM／光流容易工作。這些應進入飛行規劃和驗收，而不是只在最後看影片時才發現。

## 2. 最初需求的完整重建

### 2.1 任務鏈

最終單機任務是：

```text
機庫授權 → 起飛／離庫 → 连續進場 → 建立接觸姿態和速度
→ 指定接觸件先碰裝甲 → 脫離 → 恢復 → 返庫定位
→ 指定機位降落 → 自動停槳
```

優先完成單機可靠性，之後才擴展多機。四架靜態模型同時在場不等於已有四套飛控協同。綠燈是定位／引導標記，真正碰的是裝甲；不是撞綠燈，也不是動態飛鏢攔截。

最初允許先做 virtual contact plane，但後續已進展到真實 MuJoCo 接觸。這個允許簡化的條件不代表最終可以省略物理接觸、錯誤部位碰撞、二次碰撞或恢復判定。

### 2.2 希望的飛行形態

使用者不接受「升高—停住—水平移動—停住—下降—再停住」式 waypoint 動作，也不接受先普通慢速導航，再在最後幾十公分接一段突然的 aggressive primitive。

希望整段進場本身就是 maneuver：起步後連續加速，曲線逐步彎向裝甲，速度和推力方向共同演變，提前完成主要姿態準備。軌跡可以是多項式、樣條或其他表示，不要求幾何圓弧。

關鍵直覺是：**接觸前速度仍朝向裝甲，但推力可以已經朝向制動／離板所需方向。** 這需要共同設計加速度、姿態、馬達狀態和接觸時刻，不能把姿態當成不影響飛行的動畫。

### 2.3 指定接觸部位

原始偏好是底部或靠近重心作用線的專用接觸結構，而不是機臂、保護罩邊緣、相機或電池隨機撞擊。

其研究假設是減少偏心衝量與撞後角速度；但「底部一定最好」從來不是已證明事實。需要比較接觸點、力線、柔順性、摩擦、反彈、切向滑移、掃掠體積及二次接觸。

機械更改也有重量與外廓代價。早期 180 g、120 mm 模型是暫定工程模型，不是競賽合規證明。最初前瞻公式為 `y = -0.001225 x + 0.3225`，正式規則與實測外廓優先；不能用仿真通過替代合規審查。

### 2.4 最近明確補充的視野要求

使用者親自觀看第一視角後增加了非常重要的約束：

- 航向應符合飛行與感知需要，不能長時間以不合用的倒退姿態飛行。
- 綠燈不應頻繁上下出畫；只改善 yaw 不能解決 pitch 導致的垂直畫面偏移。
- 需要優化整條飛行路線和姿態，以減少大幅上下變化、急轉與畫面不連續。
- 視覺、SLAM、光流由使用者的視覺工作線負責；此研究線專注讓飛行行為適合那些系統。
- RL／policy 是可用手段，真正需求是更好的運動策略；不是要求一定做端到端網路，也不是永久禁止學習方法。

這個分工意味著：控制側要接收明確的視野、延遲、品質合約並據此設計動作；不應擅自重做視覺系統，也不能宣稱幾何 FOV 指標就是 SLAM 性能。

### 2.5 研究與工程交付要求

每輪應有可執行程式、配置、實際命令、測試、完整 trial、機器可讀結果和失敗案例。必須在現有 plant／場景／入口內工作，保留穩定 baseline，不另造脫節 toy environment。

方法可以改，但要同 plant、同條件、同 evaluator 公平比較。train／validation／holdout 依完整 episode 和 physical draw 分離，同軌跡鄰幀不可跨 split。失敗不能刪，process 成功退出不能當任務成功。

未知 AUW、COM、慣量、推力曲線、motor lag 和接觸材料應標記為假設並可配置，不因真機參數缺失而停止仿真，也不因仿真有效而把假設改稱實測。

## 3. 為什麼這是一個聯合動力學問題

四旋翼的主要平移動力學是：

\[
 m\ddot p=fRe_3-mge_3.
\]

因此機體推力軸受所需加速度限制。固定相機又跟著機體旋轉，所以軌跡加速度、機身俯仰、視野和馬達能力互相耦合。

真正接觸的是機體上的接觸件：

\[
 p_c=p+Rr_c,\qquad v_c=v+R(\omega\times r_c).
\]

質心位置準確不保證接觸點準確；質心速度不大也不代表接觸件沒有高速掃向目標。撞後角動量還與接觸力線相關。在世界衝量為 J、機身慣量為 I 時，簡化衝量模型可寫成：

\[
 v^+=v^-+J/m,\qquad
 \omega^+=\omega^-+I^{-1}(r_c\times R^TJ).
\]

因此要共同處理三件事：

1. 以正確部位進入有效區域，並保有足夠幾何餘量。
2. 接觸前準備有利的速度、推力、角速度與馬達狀態。
3. 接觸後迅速離板，不發生其他部位或二次碰撞，且回到可控狀態。

加上視野後，還要避免為了精確接觸而產生視覺系統根本跟不上的中途姿態。

## 4. 本次核查的工作區與證據

| 工作區 | 分支／定位 | 主要角色 |
|---|---|---|
| `/home/shiuhou/Projects/rm27_drones` | `astra/research`；HEAD `da396bef63ce51476a71af4b9b70abdda03eed0b` | 本對話原 aggressive-contact 研究與本報告所在位置 |
| `/home/shiuhou/Projects/rm27_drones_px4` | `codex/px4-v1.17-migration`；本次 HEAD 見證據 manifest | 後續 PX4、影像任務、返庫與失效研究 |

兩個工作區都有未提交修改。原工作區大量研究程式／配置／報告仍為 untracked；單靠 HEAD 不能重建目前研究。產物內的 source snapshot、binary hash、配置及模型引用才是對應實驗的依據。本次未合併兩個工作區、未提交、未修改第三方或視覺程式。

本次證據快照在 [manifest.json](../artifacts/requirements-progress-report-20261011-01/manifest.json)。它記錄讀取的主要文件、程式與 summary SHA-256，以及兩工作區 Git 狀態；並保存選定 summary 的原始副本。進行中的批次之後可能變動，報告引用的是此次快照，不是假設目錄名稱代表完成。

證據分層：

| 標籤 | 本報告含義 |
|---|---|
| 已實現 | 可定位到程式／配置，不代表跑過 |
| 已執行 | 有保存的實際 run |
| 已測試 | 通過明確軟體檢查，不代表飛行通過 |
| 仿真驗證 | 指定模型、條件、門檻下通過 |
| SITL 驗證 | 真實飛控韌體在模擬閉環，仍不是硬體 |
| 真機驗證 | 需要實機量測／飛行；本報告未找到完整 aggressive-contact 真機驗證 |

## 5. 已實現：局部 contact／recovery 與 v2

### 5.1 基礎實驗能力

現有 `rm27/experiments/aggressive_contact/` 建立了六自由度微型機、連續七次參考、幾何回授、四馬達動態、底部球形 bumper、物理 armor patch 與禁止接觸 rim。

支援初態／物理參數擾動、recovery runner、phase transition、接觸事件、separation、恢復保持、速度與姿態門檻、飽和與失敗分類。trial 保存 trajectory、control、actual state、event、physical draw、來源快照及 summary。

已有 actor／evaluator 分界：獨立 evaluator 可以讀 MuJoCo 真值，研究 actor 的真值使用則按實驗明確標示。後續逐步加入 causal contact detector、合成估計及真實飛控遙測。

### 5.2 v1 的重要反例

使用者提供的上一輪統計為 small 擾動 baseline 43/64、recoverability-aware 49/64；2× stress 則為 28/64 和 26/64。它首先暴露出：只優化撞後動態可能犧牲接觸位置餘量。

後續 v2 用新的留出種子和兩種 patch 朝向重新測量；不能把不同 cohort 的數字拼成一條性能成長曲線。完整場地 patch 的結果為：

| 方法 | small | stress |
|---|---:|---:|
| nominal | 55/64 | 26/64 |
| frozen v1 | 45/64 | 21/64 |
| actuator-only | 62/64 | 50/64 |
| adaptive nominal | 64/64 | 64/64 |
| robust v2 | 64/64 | 64/64 |

馬達 lag 與有效推力／質量失配是重要瓶頸。簡單的命令歷史 actuator observer，加上 bounded effective thrust/mass adaptation，就已非常強。scenario-selected v2 改善接觸餘量與恢復品質，但未證明成功率優於 adaptive baseline。

這不是已辨識真機參數：observer 的時間常數和 nominal mixer 仍是模型假設；有效推重比估計也不是分別量測質量與推力。

### 5.3 場地整合

全場復用現有 RMUC MJCF、dock、micro-UAV 與 root target composition，未重建假場地。機庫來源仍是 `dock.STEP`；退休的 whole-field STEP 不應重新啟用。

真實碰撞 patch 與基地 visual mesh 必須分開。`base2.STEP` 視覺模型不自動具有完整碰撞语義。現有表面／走廊 audit 有自己的時間區間、取樣和幾何範圍，不等於整座基地與任何飛行路徑都已認證。

v2 已跑通空中機庫附近出發、碰藍方基地、恢復、返回機庫附近。當時約 32 s 的任務仍是 transit＋terminal skill，沒有證明停槳起飛、精準降落和視覺導航已接在這條 aggressive chain 中。

## 6. 已實現：Whole-Maneuver 與 Teacher

### 6.1 全程聯合參數化

`maneuver.py` 使用三段七次多項式，在內部位置節點聯合求解速度、加速度與 jerk，最小化積分 squared snap。內部節點不要求 hover，p/v/a/j 連續。

外層搜尋各段時間、節點位置、高度、制動距離、terminal velocity／specific thrust、瞄準偏置、retreat／lift 等參數，再用實際 MuJoCo rollout 評價接觸與恢復。

提前對準段由 `a = alpha*n - g*ez` 定義；因此姿態是動力學結果，不是疊加的旋轉動畫。接觸衝量處允許物理狀態跳變，恢復仍採事件驅動回授。

這是有限候選的參數化 scenario optimization，不是全局最短時間證明，也不是自由形式的完整 hybrid direct collocation。

### 6.2 真正的提速證據

以下時間均從機庫上方空中初態到恢復確認，包含同樣的 1 s 穩定保持，不含起飛、返航和落地：

| 方法 | small 成功 | small 時間中位數 | stress 成功 | stress 時間中位數 |
|---|---:|---:|---:|---:|
| staged v2 | 24/24 | 14.944 s | 24/24 | 14.855 s |
| 只壓縮 transit | 24/24 | 8.867 s | 24/24 | 8.856 s |
| global fast | 24/24 | 5.768 s | 23/24 | 5.679 s |
| global early-pose | 24/24 | 7.103 s | 24/24 | 7.101 s |

early-pose 的 small 姿態準備提前量約 0.405 s，原 staged 只有 0.0185 s；接觸前 0.5 s 姿態誤差中位數由 45.88° 降到 7.63°。fast 消除了原來慢速交接造成的停滯，但 stress 有一次正確首次接觸後仍發生禁止接觸。

重要負結果：contact-only 與 recovery-aware 在該次候選集選中了同一候選。提速證據屬於整段軌跡／時間／導數優化，不應全歸因於 recoverability cost。

### 6.3 三檔 teacher

後续 teacher study 保留相同回授與判據，提供 conservative、balanced、aggressive 三個操作點：

| 方法 | small／stress 成功 | small／stress 恢復確認時間 |
|---|---|---|
| adaptive nominal staged | 24/24、24/24 | 15.025／15.154 s |
| robust v2 staged | 24/24、24/24 | 14.850／14.908 s |
| conservative teacher | 24/24、24/24 | 7.659／7.679 s |
| balanced teacher | 24/24、24/24 | 6.056／6.111 s |
| aggressive teacher | 24/24、23/24 | 5.471／5.547 s |

balanced 是當時時間與餘量的合理折中，不是對未來任何相機或飛控的通用最優值。24 次樣本的全通過不代表真實可靠率 100%。

### 6.4 Recoverability model 的實際價值

已嘗試利用恢復資料建立可查詢模型，包含 actuator state 的版本也有實作。它未成為可靠的安全判定器：報告的 failure audit 中，0.8 閾值仍把 159 個失敗中的 78 個判為可恢復，也錯拒部分成功。

prefix rollout＋模型篩選保留了 oracle 最佳候選，但總計算收益為負。現階段應保留它為研究／排序工具，不能把其分數當成硬安全證書。若繼續做，必須對假陽性、支持域、接觸後分布與實際節省計算逐項驗證。

## 7. 已實現：資料集、BC、DAgger 與 Hybrid Student

### 7.1 資料與分割

teacher 資料保存任務、初態、目標、reference、action、true state、actuator state、接觸前後狀態、事件、cost、結果及來源 hash，並區分 privileged-only 欄位。

distillation 沒有直接把舊 240 條 holdout 當訓練。新資料為 48 train、18 validation，依完整 physical draw 與 mode 分组；另有 24 條 student 自主失敗並由 teacher 標籤的軌跡，以及 24 條 teacher intervention 軌跡。干預成功不是自主 student 成功。

### 7.2 純 BC 的結果與合理解釋

曾測試單幀 MLP、短歷史 MLP、DAgger、corrective data、noise augmentation 和不同網路大小。第一輪最終純 BC 為 0/72；後续多個變體在各自 validation 中仍為 0/18。

不能由此推出「純模仿永遠不適合飛行」。較準確的結論是：**目前資料、動作表示、網路與訓練方式沒有學到足夠的局部穩定回授。**

證據包括：

- expert-state action MSE 不大，閉環卻在接觸前很早就偏離。
- 固定 validation 例中 BC 約 0.535 s 超過 teacher 10 cm，history 約 0.460 s；不是都等碰撞才失敗。
- 後續近鄰分析發現 BC/history 大量時間離開 expert 訓練狀態範圍。
- 局部擾動測試顯示網路動作變化沒有保留 teacher 的糾偏響應。
- 更大網路降低離線誤差，沒有提高自主任務成功。
- 加入已經遠離有效飛行範圍的 DAgger 狀態，未自動創造一個全局救機 oracle。

這些支持 distribution shift／feedback mismatch 的解釋，但不是唯一因果機制的完備證明。

### 7.3 Hybrid 的準確架構

目前有效架構不是常被概括的 `u = u_model + Δu_network`。準確形式是：

\[
 (p_r,v_r,a_r,j_r)=s_\theta(t,mode),\quad
 u=\mathrm{Projection}\{C(\hat x,\hat f,\hat\rho,r,\hat c)\}.
\]

其中 `s_theta` 是由 teacher references 擬合的 degree-5 B-spline；`C` 是模型位置／姿態回授、馬達補償、有效推重比適應；`c_hat` 是 causal 接觸估計。碰撞後使用估計狀態建立恢復錨點。

學習部分主要學名義參考，穩定性主要由模型回授提供。原版共有 621 個 learned coefficients、checkpoint 約 7.8 KB；不是一個已端到端學會恢復的神經控制器。

原 teacher 本來就能在線快速查詢多項式。沒有證明 spline student 比直接保存 teacher reference 更快、更小或更值得部署。已有的正面證據是結構化 imitation 能保留性能，而不是整個控制系統被神奇壓縮。

### 7.4 第一輪獨立測試

| 方法 | 聯合成功 |
|---|---:|
| Teacher | 72/72 |
| Pure BC | 0/72 |
| Hybrid，理想估計 | 72/72 |
| Hybrid，合成小噪聲 | 70/72 |
| Hybrid，小噪聲＋10 ms delay | 59/72 |

若另要求至少 8 mm margin，後兩項為 69/72、57/72。三檔 mode 共用部分 physical draws，所以不能把 72 episodes 都當獨立實體樣本。

這些計數評的是 maneuver，不是 72 次完整返庫降落。另有 noisy balanced full-field return demo，但其返航仍是模型控制器接管。

## 8. 已實現：Hybrid 解釋、時間補償與部署 API

Phase 3 做了更完整的消融與 1,698 次研究閉環評價。配對小樣本中：移除位置／速度回授為 0/12；單獨關閉 motor-lag compensation 為 6/12；teacher reference 與 learned reference 都為 12/12。這讓模型回授與 actuator timing 的重要性變得清楚。

新增動態狀態傳播、取得時間／控制時間分離、portable motor observer、解析姿態變化率、基於宣告速度 covariance 的接觸閾值。

其中一個重要修正是排除 actor 隱藏依賴：舊 wrapper 曾把使用 plant 即時 gyro 計算出的 motor command 回填 observer，新版改由 actor 自己的估計推算。改進不能只看表面 API 沒有 qpos，而要核查內部資料流。

新 cohort 的結果：

| 條件 | 原 hybrid | 改進 hybrid |
|---|---:|---:|
| 小噪聲，無 delay | 66/72 | 66/72 |
| 小噪聲＋10 ms | 60/72 | 65/72 |
| 小噪聲＋20 ms | 16/72 | 68/72 |
| 中噪聲＋10 ms | 0/72 | 62/72 |
| 小噪聲，50 Hz estimate，10 ms，10% dropout | 未做同一最終對照 | 68/72 |

同一 cohort 的 teacher 為 70/72；不同於先前 72/72，並不矛盾。20 ms 的改善有較強證據，10 ms 的配對區間仍跨零。改進後仍有邊緣／錯誤部位接觸，不能把剩餘缺口全交給 recovery residual。

`DeploymentPolicy` 已可接 `VehicleObservation`、reset-time `TargetEstimate`、actuator estimate 等抽象，而不是直接要求 MjData。動作研究合約是 FLU body rates（rad/s）與 collective force（N），再由 adapter 處理飛控座標與推力語義。

host i5-14400 的完整 standalone API benchmark 曾測得 median 約 596 μs、p99 約 758 μs；不含物理步進與封包傳輸。這不是 M3C 性能，也不是硬即時保證。程序峰值記憶體約 118 MiB，不能只報 checkpoint 幾 KB。

## 9. 已實現：ArduPilot 真實韌體閉環

### 9.1 從 proxy 到真實控制器

Phase 4 不再只是 rate-P proxy，而是實際 ArduCopter Guided／姿態／PID／mixer 閉環到 MuJoCo，並接收 SITL sensor 和 EKF 遙測。

研究發現：符合 MAVLink 封包格式不代表動態等价。Guided rate 路徑包含姿態目標積分；姿態輸入 shaping 也會改變跟蹤。

同一 nominal balanced 的診斷結果：

| 介面／觀測 | 接觸位置誤差 | margin | 任務 |
|---|---:|---:|---|
| rate＋thrust，truth | 82.62 mm | −24.40 mm | 失敗 |
| shaped attitude，truth | 126.91 mm | −99.04 mm | 失敗 |
| unshaped attitude，truth | 7.47 mm | 23.03 mm | 通過 |
| unshaped attitude，EKF telemetry | 82.72 mm | −27.58 mm | 失敗 |

這是單次 nominal 介面干預，不是可靠性 benchmark。仿真參數不能複製上真機。

### 9.2 無 GPS 合成外部導航

Phase 5 建立 timestamped 合成外部位置／速度 → ArduPilot EKF3 → telemetry → hybrid → 真實飛控的鏈路，12 次 sensor-seed 留出為 9/12。12 次都恢復，但其中三次接觸任務失敗。

來源是 MuJoCo 生成的合成量測，不是已實作的相機、光流或 VIO。這些 SITL 試驗也不是完整返庫落地驗收。

### 9.3 誤差與中止機制

測試顯示相對註冊、持續速度 bias 和姿態 bias 一起影響接觸。0.05 m/s 持續縱向速度 bias 可帶來約 2–3 cm 接觸偏差；ego／target 共同座標平移則可能抵消。這不支持把全球絕對位置精度當成唯一指標。

已有 uncertainty commitment guard 與連續制動參考。24-case 留出中，固定策略完成 11/24；guard 完成 6/24 並安全中止 12/24。安全中止不能當接觸成功。對未申報的大 bias，guard 仍失敗。

早期直接切換固定 hover 的中止曾達 133.4° tilt，後改為連續制動降到約 33°。這個失敗特別說明「遇事 hover」不是一般安全策略。

## 10. 使用者 FPV 回饋與綠燈可見性研究

### 10.1 已做的控制側改進

新增 heading／return 方向處理、flight-quality metrics 與 whole-path smooth search；綠燈中心來自 base target，marker offset 不再跟著 armor 矩形的面內旋轉錯位。

最新已保存的 marker-aware study 跑了 171 次閉環，包括 design、validation、holdout 與 demo。holdout 是 **每方法 32 次：small 16＋stress 16；三方法合計 96 次**。原 marker 報告有一句寫成每 scale 32，與 summary 不符；本報告採實際 summary。

| nominal 指標 | baseline | marker-aware smooth |
|---|---:|---:|
| 接觸時間 | 4.481 s | 6.800 s |
| 恢復確認時間 | 6.065 s | 8.345 s |
| 完整錄製任務時間 | 20.065 s | 25.780 s |
| 最高進場速度 | 6.130 m/s | 4.360 m/s |
| pre-contact jerk RMS | 9.140 m/s³ | 5.353 m/s³ |
| 最大高度 | 3.256 m | 2.399 m |
| 遠距離 marker footprint 出 FOV 時間比例 | 36.82% | 12.19% |
| 垂直角偏移 RMS | 26.47° | 19.69° |
| 水平角偏移 RMS | 5.98° | 9.61° |
| contact margin | 25.24 mm | 19.80 mm |

每方法 small／stress 都各 16/16 通過原接觸／恢復／返航門檻；**這不等於視野門檻通過**。selected nominal 的最差視角餘量仍為負，遠段仍有 0.79 s footprint 不完整可見。

接觸時間增加約 52%；相對已修正返航朝向的 heading-only，完整任務由 23.50 s 增到 25.78 s。不能把原 baseline 的倒退返航與新方案的正向轉身額外時間都歸因於進場優化。

此外新方案仍有約 0.31 s 的中段低速時間，未完全滿足「整段不停滯且高速流暢」。它是有用折中，不是最終最優動作。

### 10.2 本次程式核查新發現的限制

本次是報告工作，以下問題尚未修改或重跑；但不能在總報告中隱去：

1. `look_at_marker` 在 `heading_yaw is None` 時設定一次 heading，之後不自動逐幀更新。因此更準確是「初始 marker-derived heading」，不能稱為連續 look-at controller。
2. `marker_geometry()` 以 armor normal 建圓盤平面；而 `base_target.json` 有獨立 `marker_normal=[1,0,0]`，與 armor normal 不同。圓盤 footprint 尚未完全忠實於實際 marker geom。
3. 隨機試驗的 proxy 會隨 perturbed target 推算 marker offset；場景中 marker 幾何是否同步變動，需要逐 trial 核對。當前不能把 proxy 與渲染中的綠燈逐像素等同。
4. 中心＋8 周邊點只是離散採樣，不是圓盤完全包含於視錐的嚴格證明。用解析圓盤極值或足夠邊界檢查更合適。
5. `smooth_flight.reference_metrics()` 的姿態預篩用 `frame(acc+g)`，未完整複製所有 heading 行為。最終有真閉環驗證，但 reference 排名不宜當成精確視野預測。
6. FOV 取自未實測的 CAD／顯示假設；未包含遮擋、曝光、模糊、rolling shutter、pixel size 或真實 detector。綠燈可見也不能代表整幅影像的 SLAM 特徵足夠。

因此最新數字的正確描述是：**在現有幾何代理下，較慢軌跡改善了垂直偏移與出 FOV 比例。** 不能宣稱已將實際視覺追蹤丟失率降到 12.2%。

## 11. 截至目前另一工作區的 PX4 成果

### 11.1 為何必須另外記錄

原 root 的 `PX4_MIGRATION_RESEARCH.md` 只描述靜態研究；本次 `git worktree list` 找到 `rm27_drones_px4`，其後續實現和產物比原 root 更新。所以「PX4 尚未建立後端」已不適合作為整個專案至今狀態。

但新工作區不是本對話原有 dirty root 的自動替換；它有自己的分支、配置、模型和未提交修改。本報告僅唯讀核查，沒有介入那條線的執行或更動。

PX4 v1.17.0 pin 為 `d6f12ad1c4f70ad3230afd7d86e971421e02fef4`。目前 full-mission target profile 是 150 g；該工作區記錄使用者後來確認 150 g 包含 2S 450 mAh、M3C、OS04A10 和線材。新增向下返庫相機估計 2–3 g 尚未計入，安裝後 AUW 未實測。原 180 g 模型仍用於歷史比較，不可悄悄改寫舊研究的質量。

### 11.2 已核查的名義完整任務

現存 `px4-image-nominal-batch-03-resume-01/summary.json` 明確 `passed:true`、20/20，內容包含：

```text
起飛／懸停 → 已審查走廊 → 當次影像目標辨識與位置估計
→ 低速接觸 → IMU 推斷事件 → 恢復 → 返回
→ 指定 AprilTag 重新獲取與對準 → LAND → 自動停槳
```

估計鏈使用當次 rendered images／IMU 跑 native OpenVINS，送入 EKF2；像素辨識和飛控 telemetry 驅動任務。光流／測距部分仍包含數值感測模型。這已超過只用 synthetic pose 的接口測試，但不等於真相機／M3C 已驗證。

該批次最大獨立物理落位 XY 誤差約 3.482 mm，p95 3.469 mm，最大接觸推斷延遲 7 ms。另有 `px4-image-nominal-v3-native-membership-01` 20/20，檢查每次恢復的 3,100 個連續 1 ms 狀態位於指定 V4 recovery corridor。該證據只適用指定幾何、姿態／volume 條件，不是全場任意運動的通用碰撞保證。

原批次曾被中斷，resume 驗證 frozen hashes，對已完成飛行補完獨立評分，只啟動缺少的案例，沒有重試失敗來湊成功。部分 process return code 不可取得而留 null，報告由實際 flight／ULog／VIO／surface records 支持。

### 11.3 不同接觸定義是重要差距

低速 PX4 full mission 使用 guard-tip／保護結構的指定幾何與影像對準，與原「底部 bumper」不是同一件事。另一 S2 低速 batch 首次接觸紀錄可見 guard geoms 與 armor；法向接近速度約 0.03 m/s 量級。

所以它證明完整軟體鏈和該接觸方案能在仿真運作，不證明最初偏好的底部專用結構、aggressive attitude 和動量管理已部署。這是需要明確回到原需求處理的範圍偏移，不能因新 batch 通過就默認使用者已接受機械接觸方案改變。

相機方案也不同：較新的任務為了可見性研究改過模擬安裝角與 FOV；原 marker study 用 20° 下視假設。兩者不能不做外參／視野對齊就比較「哪條軌跡視覺更好」。

### 11.4 原 aggressive teacher 遷移仍未通過

在維持 180 g comparison plant 的 PX4 contact research 中：

- 舊 student development 為 0/6 任務成功，另有一次安全中止。
- frozen teacher holdout v1 為 **1/14** 任務成功，nominal **0/8**，另有一次安全中止；summary 明確 `passed:false`。
- 原始報告記錄新的 conservative reference fitting 留出為 9/14、nominal 7/8，仍未通過其研究驗收。

常見失敗包括正確底部首次接觸之後又碰非指定區域、edge、wrong-first-contact、recovery timeout 與包絡超限。這說明真實飛控動態和整個接觸掃掠仍是問題，單次 development 通過不能替代留出。

### 11.5 故障與擾動尚未完成

本次保存的 `px4-image-conditions-batch-01` 快照為：required 50、已記錄 18、成功 14、未處理失敗 4、`passed:false`。這是**讀取當下的進行中快照**，不是最終 50-case 結論。既然該門檻要求至少 48 完整成功且其餘必須妥善終止，已不能將此版本宣称合格。

另有短返庫 temporary blackout／stale image／wrong ID、Offboard loss、永久相機丟失的局部測試；它們的通過範圍不能擴展成完整路線、失去導航、碰撞後所有故障都安全。

noise development 還暴露 native covariance 數值失敗；孤立修正通過某段 recorded input，不表示新閉環已穩定。這些問題仍應留在視覺／PX4 工程線自己的驗收中。

## 12. 現有軟體資產如何重用

| 類別 | 原 root 主要檔案／目錄 | 可重用內容與限制 |
|---|---|---|
| 任務／場景 | `arena.py`、`configs/contact_arena.json` | 既有全場組合、機庫／基地／微型機；依賴本機 raw assets |
| Plant／模型 | `model.py`、root drone integration | 六自由度、馬達與接觸；參數多為假設 |
| 回授控制 | `control.py` | geometric feedback、actuator observer、adaptation；部署需對應飛控動態 |
| 全局 maneuver | `maneuver.py` | continuous p/v/a/j 與 early alignment |
| Teacher | `teacher.py`、`teacher_return.py` | 離線搜尋、操作點、同 plant 返航 |
| 恢復研究 | `recovery.py`、`recoverability.py` | empirical recovery map、查詢模型及失敗 audit |
| 示範資料 | `teacher_data.py`、`distillation/dataset.py` | episode schema、特權標籤、split／hash |
| Student | `distillation/spline.py`、`network.py`、`policy.py` | reference fitting、純 BC 負結果、hybrid |
| 部署合約 | `distillation/deployment.py`、`teacher_interface.py` | observation／action 抽象、時間處理、adapter |
| 飛控研究 | `flight_control/` | AP SITL、合成估計、quality guard、延遲與誤差分解 |
| FPV／飛行品質 | `fpv.py`、`flight_quality.py`、`smooth_flight.py` | 第一視角回放與幾何代理搜尋；限制見第 10 節 |
| 後續 PX4 | 另一工作區 `rm27/autopilot/px4/` | 真實 PX4 backend、影像全任務、返庫與 LAND |

generated artifacts 被 Git 忽略，純 clone 不保證具有模型、checkpoint、資料集與場地 raw assets。報告中的路徑是本機可核查位置，不是自包含發布包。

## 13. 我認為應該採取的實現方向

以下是**建議設計，尚未全部實現**。目標是回到原始使用者需求，不以新增演算法名稱取代驗收。

### 13.1 保留三層結構

```text
離線 whole-maneuver teacher／optimizer
  聯合選擇路線、時間、接觸狀態、視野及恢復參數
                    ↓
在線 maneuver policy／reference generator
  根據估計、品質和任務進度調整有限維度參考
                    ↓
模型回授＋實際飛控內環
  明確姿態／角速度／推力語義、飽和與故障處理
```

teacher 可以使用 privileged rollout 求解；online actor 只能使用真機可取得的估計與歷史。獨立 scorer 永遠不參與 actor decision。

對目前固定場景，先保留可解釋的多項式／樣條＋模型 feedback。若學習有價值，優先讓 policy 選時間縮放、路徑形狀、reference correction 或 commitment，而非重新學全部馬達穩定控制。

### 13.2 將視野明確放進整段問題

應共同最佳化：總時間、曲線／速度分布、jerk、yaw／pitch 動態、推力／馬達狀態、接觸 margin、post-contact safety，並加入相機幾何。

對可靠追蹤，單純「綠燈中心在 FOV」還不夠。控制側適合提供以下可配置指標：

| 指標 | 意義 |
|---|---|
| 投影中心與安全邊界 | 距離畫面邊緣保有餘量，而非剛好在內 |
| 最大連續不可見時間 | 長時間丟失通常比相同總量的短缺口更難處理 |
| 投影角速度／像素速度 | 避免雖在畫面內但掃得太快 |
| 可見目標尺寸 | 太遠時幾個像素不代表可靠定位 |
| 身體角速度、角加速度 | 給光流／特徵追蹤及曝光約束一個控制側代理 |
| 近板遮擋與碰撞段策略 | 接觸前最後瞬間是否允許失視，必須明確定義 |
| 對相機外參／FOV 的敏感性 | 尚未標定時提供多個假設情境，避免只對一個猜測最優 |

真實 camera intrinsics／extrinsics 最終仍需要，但不必等它們才做全部控制研究。現在可以用明確假設與敏感性掃描，等視覺端提供標定後替換。不能任意更改虛擬相機角度，讓同一條壞路線看起來比較好。

### 13.3 不用任意大權重掩蓋任務失敗

建議先設定硬性驗收：指定首碰、無禁止／二次接觸、可恢復、場地淨空、有效推力與角速度包絡。對滿足基本條件的候選，再比較時間、視野餘量、能耗與平順性。

如果所有快速候選都失視，應明確畫出速度—可見性—接觸餘量 trade-off，而不是不斷提高視野 cost 得到越來越慢的 hover-like 路線。

輸出 conservative／balanced／aggressive 操作點；同時記錄總不可見時間、最長不可見段、完整速度曲線與接觸狀態。標籤不代表所有指標都單調更安全。

### 13.4 對現在最有效的研究次序

1. **先修正／核對控制側評分基礎**：marker normal、rendered geometry 一致性、時變 yaw、圓盤邊界、失視連續時長和初始化姿態。這是為了避免訓練在錯的 reward 上變強。
2. **固定相機／接觸結構與飛控後端的比較合約**：180 g bumper teacher 與 150 g guard-tip mission 必須分開；要比較時再建立共同模型，不能直接跨模型排名。
3. **whole-path 搜尋加入速度下界／時間預算**：保持非停滯進場，在同一時間預算內比較幾何和姿態，而不只是慢下來。
4. **將候選放進實際 PX4 動態驗證**：先完成姿態／rate／推力響應辨識，再比較同 reference 的 tracking 和 impact；後端 delay／shaping 不可用一個理想 rate-P 代替。
5. **針對主導失敗擴充 demonstrations**：偏離 reference、晚制動、margin 變小、接觸事件延遲等狀態都應涵蓋；oracle 也要能處理那些狀態。
6. **再決定學習形式**：若固定 spline family 已足夠，就保留；若需要 state-conditioned adaptation，再蒸餾該調整器。只有反覆出現可學且未被模型補償的 gap，才投入 RL。

這個次序不要求接管使用者的 SLAM 工作。視覺端只需提供接口與可接受的運動／時序範圍，控制側先把自身可驗證部分做好。

### 13.5 什麼時候值得用 RL

RL 值得測試的情形包括：參考調整規則難以手寫、未知動態造成可重複偏差、接觸事件下需要狀態依賴的離板／制動策略，以及有限 observation history 能提供可利用的信息。

建議 actor 輸出受限 reference／trajectory parameter correction，保留內層控制。reward 核心應是有效指定首碰、足夠 margin、脫離、無二次碰撞、恢復，並加入時間和視野。若只獎勵碰到，可能學出傷害本機或出畫的動作。

目前沒有證據支持「加 PPO 就能解決」。同樣也沒有證據支持永久否定 RL。合理決策是：建立真實 reward／interface 後，用相同條件比較 model-based search、ILC／reference adaptation、hybrid imitation 和 bounded residual learning。

## 14. 建議的下一輪驗收矩陣

這是後續工作提案，不是新增已完成的實驗。

| 比較軸 | 最少應保留的對照 |
|---|---|
| 路線 | 原 balanced、現 smooth、固定時間預算的新 whole-path |
| 動作生成 | 原 teacher reference、learned reference、state-conditioned correction（若實作） |
| 後端 | direct motor 上限、明確 proxy、實際目標飛控；不可混合通過數 |
| 相機 | 固定外參／FOV 主比較；另做假設敏感性 |
| 接觸 | 原底部 bumper、其他結構只能作獨立 co-design 分支 |
| 擾動 | initial state、thrust/mass、motor lag、target registration、observation age |
| outcome | 完成接觸＋恢復、完整返庫、合格中止、未處理失敗分開 |

需要保留的圖與資料：3D／側視路徑、FPV、速度／加速度／jerk、姿態／角速度、總推力／actuator state、投影中心／邊界、可見性時間線、contact point／margin、event timeline、失敗分類、source hash。

真正有說服力的新結果應是：**在相同相機和接觸規格下，比現 smooth 更快，仍保持視野餘量與可靠接觸；並且在實際飛控後端保留這個優勢。** 若沒有做到，就保留負結果，不以成功 demo 取代公平比較。

## 15. 原始目標完成度

| 原始需求 | 截至本次的狀態 |
|---|---|
| 在現有 repo 真正寫程式並跑實驗 | 已大量實現與執行 |
| 六自由度接觸＋恢復 | 已在研究 MuJoCo 通過指定條件 |
| 底部／指定結構首次接觸 | 原研究 bumper 已有；PX4 full mission 的 guard-tip 不可視為同項替代 |
| 整段進場是 maneuver | 已有全局連續參考與顯著提速 |
| 提前建立姿態和制動推力 | 已有 early-pose 定量比較 |
| 接觸與恢復聯合最佳化 | 參數化 whole-rollout 已有；自由形式整段 post-impact 最佳化未完成 |
| recovery map／可查詢模型 | 已有；預測與計算收益不足，不能當安全證書 |
| 可訓練 student／資料集／API | 已有；有效的是 hybrid reference＋feedback |
| 純 BC／history／DAgger 成功部署 | 沒有，目前多組負結果 |
| 真實飛控介面 | AP SITL 有局部成功與失敗；PX4 backend 已存在，高動態驗收未過 |
| 完整返庫、降落、停槳 | 原研究只 return-near；PX4 另一低速影像任務已有 nominal 20/20 |
| 綠燈持續可見、上下偏差小 | 部分改善，仍出 FOV；代理與實際幾何尚有問題 |
| 更快且平順、可跟蹤的最優動作 | 尚未完成，未證明全局最優 |
| 視覺閉環 | 原 aggressive 未完成；PX4 低速仿真影像鏈已接通 |
| M3C 即時部署 | 未完成 runtime／硬體鏈路資格驗證 |
| 真機 aggressive contact | 未驗證 |
| 裁判有效判傷 | 未建立可驗證等價關係 |
| 所有擾動與故障安全 | 未完成，最新條件 batch 仍失敗／未結束 |

## 16. 常用入口與證據位置

### 16.1 原研究的 FPV 回放

必須先進入對應工作區，否則在 `~/Projects` 執行會找不到 `rm27`。以下是已保存狀態回放，不是新閉環飛行：

```bash
cd /home/shiuhou/Projects/rm27_drones
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact view --input artifacts/marker-smooth-flight-study-20260930-final/demo/smooth/seed-None-scale-1.0 --camera fpv --speed 1 --loop
```

影片：[marker-aware FPV](../artifacts/marker-smooth-fpv-20260930-final/first_person.mp4)。

### 16.2 原 whole-maneuver 新閉環入口

以下為既有介面的复現命令，本次沒有執行；output 必須不存在：

```bash
cd /home/shiuhou/Projects/rm27_drones
/home/shiuhou/venvs/mujoco/bin/python -m rm27.experiments.aggressive_contact maneuver --parameters configs/contact_maneuver_early_pose.json --output artifacts/whole-maneuver-new-run
```

### 16.3 PX4 後續線

請使用另一工作區的 [START_HERE.md](/home/shiuhou/Projects/rm27_drones_px4/START_HERE.md) 和 [PX4_IMAGE_MISSION.md](/home/shiuhou/Projects/rm27_drones_px4/docs/PX4_IMAGE_MISSION.md)。不要在原 root 混用另一工作區的 module／配置，也不要把後續工作區的未提交代碼視為已合併到本分支。

### 16.4 主要報告索引

| 報告 | 應查內容 |
|---|---|
| [AGGRESSIVE_CONTACT_REPORT.md](AGGRESSIVE_CONTACT_REPORT.md) | 最初局部接觸與恢復 |
| [AGGRESSIVE_CONTACT_V2_REPORT.md](AGGRESSIVE_CONTACT_V2_REPORT.md) | 場地、actuator、stress 瓶頸 |
| [WHOLE_MANEUVER_REPORT.md](WHOLE_MANEUVER_REPORT.md) | 整段優化與提前姿態 |
| [WHOLE_MANEUVER_TEACHER_REPORT.md](WHOLE_MANEUVER_TEACHER_REPORT.md) | 三檔 teacher、surrogate、資料與接口 |
| [WHOLE_MANEUVER_DISTILLATION_REPORT.md](WHOLE_MANEUVER_DISTILLATION_REPORT.md) | BC／hybrid、資料、closed-loop benchmark |
| [HYBRID_STUDENT_DEPLOYMENT_REPORT.md](HYBRID_STUDENT_DEPLOYMENT_REPORT.md) | Phase 3 消融、時間補償、部署 API |
| [HYBRID_POLICY_SITL_REPORT.md](HYBRID_POLICY_SITL_REPORT.md) | Phase 4 真實 AP 韌體介面 |
| [ESTIMATOR_AWARE_HYBRID_MANEUVER_REPORT.md](ESTIMATOR_AWARE_HYBRID_MANEUVER_REPORT.md) | Phase 5 誤差、guard、無 GPS synthetic nav |
| [MARKER_VISIBILITY_CONTROL_REPORT.md](MARKER_VISIBILITY_CONTROL_REPORT.md) | FPV 回饋後的視野／平順折中；修正解讀見本報告第 10 節 |
| [PX4_MIGRATION_STATUS.md](/home/shiuhou/Projects/rm27_drones_px4/docs/PX4_MIGRATION_STATUS.md) | 後續工作區工程狀態 |
| [PX4_CONTACT_RESEARCH.md](/home/shiuhou/Projects/rm27_drones_px4/docs/PX4_CONTACT_RESEARCH.md) | 高動態 PX4 遷移失敗與 fitting |
| [PX4_IMAGE_MISSION.md](/home/shiuhou/Projects/rm27_drones_px4/docs/PX4_IMAGE_MISSION.md) | 低速影像完整任務 |
| [PX4_IMAGE_CONDITIONS.md](/home/shiuhou/Projects/rm27_drones_px4/docs/PX4_IMAGE_CONDITIONS.md) | 擾動、時間戳、故障與未通過 gate |

## 17. 本次報告核查與仍需注意的事

本次讀取原需求對話、目前 root README／INTEGRATION／REAL_HARDWARE、上述階段報告、marker/control 相關程式與配置，以及另一 PX4 工作區最新報告；對關鍵 summary 讀取 scope／passed／count，保存來源 hash 和副本。

沒有逐一重播全部歷史 trial，也沒有將兩工作區目前所有程式重新測試。歷史 82、91、104、122 tests 等數字對應不同時期；PX4 報告中的 427 passed／5 skipped 又是另一工作區的歷史 test run，不能加總成一個「本次全部通過」數字。

已有文件中部分早期結論過時，例如「從未 SITL」「PX4 尚未實現」；有些 `passed` 只代表 runner 或 decoder 成功，必須看 scope。主 README 的速度／判傷研究想法也不能轉化成已確定 RM2027 裁判閾值。當前接觸試驗的速度遠不能自動證明裁判傷害。

目前最值得保留的研究結論是：**可解釋模型回授＋整段參考最佳化已能帶來很大性能收益；真正限制部署的，是幾何與視野、接觸瞬態、估計時間和實際飛控動態能否同時被處理好。**

最值得繼續的具體工作是：在固定相機與底部接觸規格下，建立正確的視野評分和實際 PX4 動態模型，搜尋一條不靠大幅減速維持視野的 whole maneuver，再用獨立留出判斷它是否真的優於現有 balanced／smooth。這才直接回應使用者最初要的飛行動作，也能給後續 policy／RL 一個值得學習且可部署的目標。
