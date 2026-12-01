# RM27 Non-RL 研究路線深度評估與重新規劃建議（`plan_from_gemini.md`）

> **撰寫立場**：暫時抽離既有倉庫包袱與歷史補丁，純粹從 **142 g 微型四軸、1103 9600KV / 2 吋槳、40 ms 馬達延遲、27.5° 傾斜下表面接觸板（有效區域約 90×100 mm）、PX4 飛控＋機載 RK3576** 的物理與工程本質出發，對照學界與開源界已驗證的做法，提出如果是主導這條 Non-RL 研究線，會如何重構技術方案與推進順序。

---

## 一、對現有任務目標與架構的直白診斷

### 1. 任務本身完全適合 Non-RL，但現有實作正在「逆著物理硬解」
要讓 142 g 無人機完成 **「視覺導引逼近 → 30 ms 內動態重規劃 → 敏捷接觸（First Contact）→ 分離（Separation）→ 穩定恢復（Recovery）」**，傳統模型控制（Model-based）其實比 RL 更有天然優勢——因為接觸幾何、馬達推力極限、姿態對齊門檻都非常明確，且必須能在起飛或切換前**確定性拒收危險軌跡**。

但從目前程式鏈（`minco_terminal.py` / `terminal_c4.py` / `terminal_c5.py` / `state_path.py` / `bench.py`）的實測瓶頸來看，現有架構累積了四個**結構性痛點**，導致我們花了大量力氣在修補「副產物」：

1. **用「多段串接補丁」取代「單階段時空優化」，又用純 Python 重算多次檢查**
   - 目前流程是先算兩段式 C3（`minco_terminal`），再硬套 C4 解端點 snap，再套 3-collar C5 接縫，最後在 Python 裡連續跑 4 次不同密度的採樣檢查（`refresh_preview` 5 ms、`sampled_screen` 1 ms、`nominal_brake_screen` 4 ms、`SceneClearance` 5 ms）。
   - 雖然經過熱路徑向量化與剪枝已能從 >30 ms 壓到 **~28.2 ms**，但仍只夠算 **1 組固定候選參數**、在桌機上只剩 **~1.8 ms 餘量**；放到機載 ARM（RK3576）幾乎沒有多候選搜尋或調適時間的空間。

2. **用「精密開迴路逆模型」去硬頂 PX4 內環 PID ＋ 2 Hz Yaw 濾波 ＋ 40 ms 馬達延遲**
   - `VectorInverse` 必須在軌跡上求到 **jerk / snap（四、五階導數）**，再反推 PX4 的角速率雙二階濾波、PID 積分飽和與 2 Hz yaw 低通濾波器（`MC_YAW_TQ_CUTOFF = 2.0 Hz`），才能猜出該送什麼 `RateThrust` 給 PX4。
   - 結果就是：只要目標稍微斜向（需要一點偏航耦合），2 Hz yaw 逆濾波立刻炸出 **22.46 rad/s** 的極端角速率請求；只要機身慣量、馬達時間常數或氣動力有一點點誤差，就全部變成追蹤殘差或觸發 `6 rad/s` 保護。

3. **末段高度與位置過度依賴「地面參考系全域 EKF2」，飛越試驗台必然產生估測跳變**
   - 飛機逼近板子時會飛越「地面 −0.31 m → 試驗台頂面 +0.199 m」的半公尺落差。依賴 baro + range terrain + optical flow 的全域 EKF2，對「自己離地面多高」這件事天然容易受台階與地形濾波延遲影響（即便修正 central-ray flow 與 range 噪聲模型後，理想模擬下 `tracking_margin` 沿板可用餘量也只剩 `4.45 mm` 中已用掉 `2.80 mm`）。
   - 實機上，只要有 1–2° 視覺偏航誤差或風擾，這不到 `2 mm` 的餘量非常危險。

4. **「接觸瞬間」與「撞後恢復」缺乏即時物理衝量觀測，只能靠事前預測與計時硬切**
   - 碰撞持續時間只有幾毫秒到十幾毫秒。只靠預設 `earliest_window` 或單純 IMU 門檻，很容易漏抓首次接觸、延遲切換，或讓撞前位置積分項（integral）在撞後繼續發散，導致翻車（這也是為什麼 RL 雖能 6/7 撞上，卻 0/7 能恢復）。

---

## 二、值得直接對標的論文與開源技術棧（已實查確認）

| 技術痛點 | 推薦論文與開源參考 | 可直接借鏡的核心作法 |
|---|---|---|
| **1. 傾斜面敏捷接觸軌跡 & <5 ms 即時重規劃** | **Fast-Perching**（Ji et al., *IROS 2022*, [`ZJU-FAST-Lab/Fast-Perching`](https://github.com/ZJU-FAST-Lab/Fast-Perching)）＆ **MINCO**（Wang et al., *T-RO 2022*, [`ZJU-FAST-Lab/GCOPTER`](https://github.com/ZJU-FAST-Lab/GCOPTER)） | 用 C++（Eigen）實作帶狀矩陣 $O(N)$ MINCO 求解器，將位置、傾角、推力、角速度與空間包絡直接放進單一無約束時空優化，**毫秒級**同步輸出最佳接觸時間 $T$ 與軌跡，不再需要 `C3 → C4 → C5` 三層疊加修補。 |
| **2. 傾斜目標視覺伺服與機載估測** | **Aggressive / Robust Active Visual Perching on Inclined Surfaces**（Mao, Li, Nogar, Kroninger, Loianno — NYU ARPL, *IROS / T-RO*, [`arplaboratory/TrajPlanARPL`](https://github.com/arplaboratory/TrajPlanARPL)）；**Vision-based Landing on Moving Platform**（Falanga et al., UZH RPG, *SSRR*） | **目標相對座標系估測（Target-Relative VIO / IBVS）**：末段進入目標視距後，直接以「板子上綠燈相對機體的位置／速度」搭配高頻 IMU 融合，**不經由地面高度與全球座標做兩次轉換**，徹底免疫飛越桌面時的 range-terrain 台階跳變。 |
| **3. 解決 40 ms 馬達延遲與 PX4 內環逆模型脆弱** | **Agilicious**（UZH RPG, [`uzh-rpg/agilicious`](https://github.com/uzh-rpg/agilicious)）＆ **INDI + Differential Flatness**（Tal & Karaman, *IEEE TCST 2021*, arXiv:1809.04048） | 用 **INDI（增量非線性動態反演）** 取代高階 jerk/snap 開迴路逆濾波：直接用濾波後的 IMU 角加速度與馬達指令增量做閉迴路角加速度控制，加上明確的**一階馬達時間常數前饋補償**，天然抗慣量誤差、螺旋槳氣動阻力與碰撞前瞬態擾動。 |
| **4. 碰撞偵測、接觸衝量辨識與撞後恢復** | **A Tactile Feedback Approach to Path Recovery After High-Speed Impacts**（[`BioMorphic-Intelligence-Lab/colliding-drone`](https://github.com/BioMorphic-Intelligence-Lab/colliding-drone)）；**Impact-Resilient Quadrotor Design & Recovery Control**（Liu & Karydis, *ICRA*）；**Collision Recovery Control of a Foldable Quadrotor**（Patnaik et al., arXiv:2105.12273） | ① 引入 **廣義動量觀測器（Generalized Momentum Observer）**，利用 IMU 比力＋陀螺＋馬達估算推力即時算出外力 $\hat{f}_{\text{ext}}$ 與外力矩 $\hat{\tau}_{\text{ext}}$，在 **4–8 ms（1–2 拍）內** 精準抓到物理接觸與法向方向；② 接觸後立刻切斷撞前積分與跟蹤曲線，切換至「法向離板推力＋快速姿態回正」混合恢復模式；③ 若實機允許，建議接觸模組增加 **2–4 mm 微順應緩衝（compliance）**，拉長碰撞時間並大幅降低角速度衝擊。 |

---

## 三、如果是主導這條線：理想的目標系統架構

如果目標是做一套「模擬跑得通、上到 RK3576＋真機也打得準、撞完還飛得回來」的 Non-RL 系統，建議收斂成四個乾淨模組：

1. **座標與狀態（末段與地面解耦）**
   - 遠距離進場（>1.5 m）：維持 Onboard 導引（光流 / VIO / 距離）。
   - 末段重規劃視窗（<1.5 m）：建立 **Plate-Relative Local Estimator**——以綠燈／目標板座標系為原點，融合相機目標觀測與 IMU 預積分，直接輸出相對 $(p_{\text{rel}}, v_{\text{rel}}, R_{\text{rel}})$。**台階高度變化與氣壓計漂移不再進入末段誤差預算。**

2. **規劃器（C++ 單階段 MINCO ＋ Yaw 解耦）**
   - 把 `minco_terminal` 與 `sampled_screen` 的核心幾何／動力學求值移到 C++（`pybind11` 封裝，供 Python 實驗與 RK3576 共用），目標單次重規劃（含 1 ms 安檢）壓到 **2–4 ms**。
   - **消除假性 22 rad/s 偏航請求**：棄用強制鎖死 world-X 的姿態投影，改用 **Hopf Fibration / 最小旋轉偏航投影**（或只要求目標接觸法向軸對齊，放開不必要的滾轉/偏航強耦合），讓斜向進場時偏航角速率保持在 1–2 rad/s 以內。

3. **控制層（短期修正 PX4 介面，中期走向 INDI / Direct Motor）**
   - **短期（沿用 PX4 `RateThrust`）**：關閉或解耦不必要的激進 yaw 追蹤需求，保留一階馬達滯後前饋，但讓位置／姿態外環在接觸前 50 ms 內保持低增益平滑。
   - **中期（真正解決 40 ms lag 與抗撞能力）**：在 PX4 韌體層或直控層導入 **INDI（搭配 40 ms 馬達反演模型）**，直接把抗干擾能力從「依賴高精度 5 階多項式」轉成「靠高頻 IMU 實測角加速度即時補齊」。

4. **接觸偵測與恢復狀態機（Hybrid Impact-Recovery FSM）**
   - 運行 250 Hz **廣義動量觀測器**：
     $$\hat{f}_{\text{ext}} = K_I \left( m v - \int (m g + R T_{\text{est}} + \hat{f}_{\text{ext}})\, dt \right)$$
     一旦沿板法向衝量特徵超過門檻，**1–2 tick 內確認「已觸碰」**（不再依賴容易錯過的靜態時間窗）。
   - **觸碰瞬間行為切換**：歸零位置積分器 → 停止追蹤撞前末段參考 → 執行 **200–300 ms 離板回正曲線（沿板外法向 $+n$ 加速退開 10–15 cm ＋ 姿態歸零）** → 姿態誤差與角速率收斂後切回定點懸停。

---

## 四、務實的四階段執行計劃（銜接現有基礎）

> 原則：**先拿到會飛會切的閉迴路結果，再重構最痛的瓶頸，不要在離線數字上無止境原地打轉。**

### Phase 1：讓現有 PX4 模擬真正接管並飛起來（1 週內）
- **目標**：打破目前只跑「離線回放前綴」的僵局。
- **行動**：
  1. 先解掉主倉目前的外部 merge 衝突，把已寫好的 **C5 family + `forward_axis` 修復** 全套測試跑通。
  2. 把已壓進 **~28.2 ms** 的 `fixed_target_query` 接進 `bench.py` 與 `PathController._replan`：
     - **階段 1a（非接觸安全切換）**：設離板前安全目標，驗證飛行中 `< 30 ms` 規劃 → `apply` 時刻 fresh 重檢 → `ADOPT` 無縫切換 → 減速停穩。
     - **階段 1b（真板首次接觸數據）**：解除 `BenchAircraft` 「一碰即報 `UNPLANNED_NATIVE_CONTACT` 判失敗」的限制，改由 `ContactScorer` 記錄真板碰撞時的位置、速度、姿態與誤差。

### Phase 2：C++ 核加速 ＋ 偏航解耦（第 2–3 週）
- **目標**：把重規劃從「桌機 28 ms 擦邊」壓到 **桌機 < 4 ms / RK3576 < 10 ms**，並解掉斜向進場的 22 rad/s 偏航死結。
- **行動**：
  1. 將 MINCO 線性求解與 1 ms 物理安檢（含 `_minimum_support` 與動態對齊）寫成輕量 C++/`pybind11` 模組，預留同時評估 3–5 組 $(T, \text{offset})$ 候選的算力餘量。
  2. 改為 **最小旋轉 / 接觸軸對齊優先** 的參考姿態生成，驗證斜向軌跡不再觸發 `6 rad/s` 保護，並支持更平滑的進場角。
  3. 用 `ZJU-FAST-Lab/Fast-Perching` 的無約束時空優化思路對照評估「直接 1 階段 MINCO」能否取代「C3→C4→C5 三層補丁」。

### Phase 3：抗干擾控制（INDI）＋ 動量觀測接觸恢復（第 4–6 週）
- **目標**：在 **PX4 + MuJoCo 全碰撞環境** 裡跑通完整 **「飛近 → 接觸 → 分離 → 穩定懸停」**（目標：對齊並超越 RL 的 6/7 接觸、解決 0/7 恢復）。
- **行動**：
  1. 實作 **動量／外力觀測器（Momentum Observer）** 做毫秒級接觸辨識與法向估計，取代純計時或脆弱單點閾值。
  2. 設計 **Hybrid 離板回正控制器**：觸發接觸後立刻歸零撞前誤差積分，執行法向分離與最小時間回正。
  3. 實作並 A/B 對照 **INDI（或改良 PX4 內環＋馬達滯後前饋）**，評估在存在隨機感測噪聲與接觸衝量下的恢復成功率。
  4. 評估在模擬與 Onboard 端加入 **Target-Relative VI-EKF**（末段直接對齊目標板，擺脫 baro/terrain 台階跳變依賴）。

### Phase 4：RK3576 板載基準 ＋ 首次實體接觸驗證（上機前）
- **目標**：完成安全可控的首次實體接觸試驗，並將實機資料回饋修正模型。
- **行動**：
  1. 在真實 **RK3576** 上實測 C++ 規劃＋視覺相對估測的端到端延遲與抖動（要求 P99 < 15 ms，且預留通訊 timeout fallback brake）。
  2. 依 `SPEC.md` 首次實體範圍，對接 Onboard 真實狀態交接與「撞擊後立刻可切回手動 RC／安全退開」的硬體保護邏輯。
  3. 同步評估接觸模組機械端增加 **2–4 mm 輕量緩衝結構** 的可行性，降低實機首飛槳葉／機臂受損風險並提高分離恢復裕度。

---

## 五、一句話總結

**把時間花在「讓控制和規劃順著物理走」：**
1. 用 **C++ 單階段 MINCO + 最小偏航解耦** 拿回算力與斜向自由度；
2. 用 **INDI + 馬達滯後補償** 取代脆弱的高階開迴路逆算；
3. 用 **Target-Relative 估測** 消滅飛越桌面的高度誤差；
4. 用 **廣義動量觀測器 + 混合離板回正** 解決真正困難的碰撞後恢復。
