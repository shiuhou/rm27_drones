# RM27 Non-RL 研究路線修正評估與分階段計劃（`plan_from_gemini.md`）

> **修訂說明**：本版納入對公開論文／GitHub 原碼的覆核修正，將「待驗證的研究假設」與「已實證事實」嚴格分開，並改採**單一變因、單一飛行里程碑**的推進方式（不同時重構四套系統）。

---

## 一、現狀與技術判斷（區分「已實證」與「待驗證」）

### 1. 目前本機已實證的能力與邊界
- **估測與感測除錯（已有飛行數據）**：修正飛越接觸試驗台時 range-height 台階跳變、baro/range 噪聲模型匹配與 central-ray optical flow 後，`fixed_target_range_noise` 在模擬非接觸前綴達成 RMS `4.885 mm`、並首次通過固定接觸板 `tracking_margin`（但沿接觸面可用餘量 `4.453 mm` 中已用 `2.80 mm`、法向 `5.0 mm` 中已用 `3.33 mm`，餘量仍然很窄）。
- **單一 C5 query 延遲（本機桌機最新實測，尚屬離線記錄前綴）**：經熱路徑優化後，`fixed_target_single_query_hotpath` 4/4 次在 **28.145–28.263 ms** 內跑完完整 query（含 `pre-scene` 21.86–22.03 ms 與 `parent_scene`/`candidate_scene` 約 6.2 ms），全過 30 ms deadline。
  - **重要界線**：這是**桌機 x86 上單一固定候選**的離線測試，僅餘約 1.8 ms 裕度；**不代表在 RK3576 或多候選搜尋下也能進 30 ms**。
- **尚未跨過的門檻**：尚未在真實正在飛的 PX4 閉迴路裡執行「當趟 query → `apply` 重檢 → 實際切換採用（`ADOPT`）→ 減速停穩」，更尚未進行實體接觸與恢復。

### 2. 對先前方案中五個假設的修正與降級

| 項目 | 先前過滿的寫法（已收回） | 核對原碼與論文後的真實定位 |
|---|---|---|
| **C++ / MINCO** | 「換上就能 2–4 ms 包辦全部」 | [`ZJU-FAST-Lab/Fast-Perching`](https://github.com/ZJU-FAST-Lab/Fast-Perching) 報告的是 Jetson Xavier NX 上首次 <20 ms、熱啟動 ~2 ms，且 [`traj_opt_perching.cc`](https://github.com/ZJU-FAST-Lab/Fast-Perching/blob/master/src/traj_opt/src/traj_opt_perching.cc) 印出的優化時間僅含優化器本身（未含完整事後幾何/場景安檢）；[`minco.hpp`](https://github.com/ZJU-FAST-Lab/Fast-Perching/blob/master/src/traj_opt/include/traj_opt/minco.hpp) 仍須處理高階導數連續性，也不會自動解決與 PX4 內部模型歷史的接縫。**語言加速（C++）與軌跡公式替換（單階段 MINCO）必須分開量測收益。** |
| **偏航／姿態解耦** | 「換 Hopf 就能把 22 rad/s 壓到 1–2 rad/s」 | 22.46 rad/s 是特定斜向候選的請求；且 `Fast-Perching` 的 `grad_cost_omega_yaw()` 目前在原碼中為 TODO（直接回傳 `false`），不能拿來當已驗證方案。應先固定同一條位置軌跡，只替換姿態／heading 規則做對照實驗，並同步驗證相機視野與接觸幾何是否仍成立。 |
| **INDI 控制** | 「換 INDI 就不用高階軌跡、直接解決 40 ms lag」 | *Tal & Karaman (TCST 2021, [arXiv:1809.04048](https://arxiv.org/pdf/1809.04048))* 的 INDI **依然需要 jerk 與 snap 前饋**，且實驗搭配了馬達轉速量測／閉環轉速控制。RM27 目前是模型前饋＋位置／速度／姿態回授（非純開迴路）；若在 `RateThrust` 外面套 INDI 並不會取代 PX4 內環 PID／濾波。若要做力矩／馬達層 INDI，屬於正式控制架構變更，列為後續獨立候選，不作為接觸恢復的前置綁定條件。 |
| **接觸面相對估測** | 「移植 TrajPlanARPL 即可徹底免疫高度誤差」 | [`arplaboratory/TrajPlanARPL`](https://github.com/arplaboratory/TrajPlanARPL) 的 [`apriltag_utils.cpp`](https://github.com/arplaboratory/TrajPlanARPL/blob/main/ros_traj_gen_utils/src/pub_sub/apriltag_utils.cpp) 仍是藉機體 odometry 把參考標籤轉回世界座標，並非現成的表面相對 VI-EKF。且 RM27 相機若僅觀測到單一綠燈中心，無法單靠它定出距離、接觸面法向與完整相對姿態；必須先釐清相機實際可觀測量與幾何先驗，目標應定為「**減少對特定世界座標誤差的依賴**」。 |
| **接觸觀測與恢復** | 「GMO 4–8 ms 必抓到、200–300 ms 退 10–15 cm 必恢復、加 2–4 mm 泡棉就解決」 | [`BioMorphic-Intelligence-Lab/colliding-drone`](https://github.com/BioMorphic-Intelligence-Lab/colliding-drone) 依賴分佈式觸覺感測；*Patnaik et al. ([arXiv:2105.12273](https://arxiv.org/abs/2105.12273))* 與 *Liu & Karydis (ICRA)* 依賴真實機構彈簧阻尼。純 IMU 動量觀測（250 Hz 僅代表 4 ms 更新率，不代表 4 ms 必能分辨接觸與噪聲）沒有保證 4–8 ms 準確辨識；且接觸後若盲目立刻回正，已知可能讓槳框掃回接觸板。**此處採納「事件觸發＋接觸後狀態更新＋依淨空安排恢復控制」的原則，所有時間／距離與是否清零積分器均作為待比較的候選，不預先承諾。** |

---

## 二、務實的推進原則與下一階段里程碑

> **核心原則**：每次只改一個層級，拿到可檢驗的飛行結果再決定下一步；**不把多個尚未實測的新估測器／控制器／觀測器同時塞進同一個里程碑。**

### Milestone 1（當前優先）：固定接觸板場景下「在線重規劃 → 實際切換 → 非接觸制動停穩」
**本里程碑只交付這件事**（不引入新估測器、INDI 或接觸觀測器）：
1. **前置**：釐清／處理主倉外部衝突並完成第 2 步（C5 family + `forward_axis` 契約與 codec）全套測試。
2. **閉迴路接線**：將已在 30 ms 內跑完的 `fixed_target_query` 接進 `PathController._replan` 與 `bench.py`（即時 40 ms 馬達 activation 累積、`release` 平移校準、`apply` 時刻 fresh-state 重檢）。
3. **驗收產物**：使用當趟 PX4 狀態，在 30 ms 內完成檢查、實際 `ADOPT` 切換並完成**非接觸制動與保持**，產出回放、關鍵曲線與 gates 簡報供審查。

### 後續獨立候選 Milestones（依實際瓶頸逐項 A/B 驗證，不捆綁）

- **Milestone 2a（計算與規劃分離評估）**
  - 先用 C++（`pybind11`）加速現有必要計算核，單獨量測在桌機與 RK3576 上的實際耗時降幅；
  - 再獨立對照「單階段 MINCO 時空優化」vs「C3→C4→C5」，檢驗是否真能同時改善餘量與維持對 PX4 歷史的接縫連續性。

- **Milestone 2b（姿態生成與偏航解耦微實驗）**
  - **固定同一條位置軌跡**，只比較不同姿態／heading 生成方式：比較原始參考角速率、經馬達與 2 Hz yaw 濾波放大後的 request、相機視野包絡，以及接觸幾何是否仍合格，再決定改姿態構造、時間分配還是控制層。

- **Milestone 3（計畫接觸試驗模式與接觸後狀態更新）**
  - **不直接拔掉碰撞中止條件**：建立明示的「計畫接觸試驗模式」，僅允許指定下表面接觸墊（underside pad）在預期窗口內發生合格接觸，**持續對機體／非接觸部位碰撞、錯時機碰撞與二次碰撞保持拒收與中止**。
  - 在此基礎上，獨立 A/B 比較「事件觸發＋接觸後狀態更新＋依淨空離板／回正控制」候選（含動量／外力殘差觀測器能否在實測噪聲下穩定區分接觸 vs 擾動）。

- **Milestone 4（視 Milestone 1–3 實測缺口決定是否啟動）**
  - 若實測證明「飛越接觸試驗台剩餘估測偏差」仍是最大卡點：先盤點 Onboard 相機實際可觀測量，再設計與實測減少世界座標高度依賴的接觸面相對估測。
  - 若實測證明 PX4 內環對 40 ms lag 與接觸後擾動是主要限制：再單獨開立控制層變更提案（如轉速回饋／INDI 或力矩層介面）做對照比較。
