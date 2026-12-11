# RM27 Non-RL：接觸與恢復規劃兩輪文獻及原始碼調研

整理日期：2026-11-23。範圍：兩份使用者研究資料、兩輪原文／作者程式核對，以及與本機保存證據的對照；同日補入一次獲授權的 Septic／MINCO 離線實作結果。

本報告保存研究結論、修正與可重用知識，不取代 SPEC、DESIGN 或唯一活動 PLAN。§1–7 保留兩輪文獻階段的結論與原提案；當時尚未執行新候選。使用者後續批准的一次固定條件 MINCO 重建見 §8，結果為候選 NO_GO。其餘研究建議仍是提案，不授予新試驗預算；沒有新增物理積分、Native、訓練、硬體操作或 Git 發布。

## 1. 結論與研究定位

**目前最需要補的是「接觸前後共同可行的狀態選擇」、「現有控制器能實現的完整參考」，以及「接觸／分離事件的可觀測性」。沒有一篇已核對的工作可以直接搬入並替 RM27 完成這三項。**

研究目標保持：正常帶速導航 → 根據當前估測選擇接管 → 指定底面合格接觸 → 安全分離 → 穩定飛行至少一秒。導航可以調整速度、高度與距離，不要求回到固定點或先停住。末端規劃器應反向提供進場需求，舊成功軌跡只作比較基準。

兩份調研中的「短暫附著後彈離」不能直接加入正式任務：目前未建立黏附、鎖定或可預測被動反彈機制。低能量接觸也不等於數學上的零速度、零衝量。

優先順序：

1. **共同選擇可到達、也有餘量離開的接觸狀態。** 接觸姿態、角速度、平移速度與馬達狀態會同時影響兩側軌跡。
2. **改善生成器與控制器的相容性。** 七階曲線的低階連續不等於角加速度、馬達或近板點速合格。
3. **分清預定接觸、已觀測接觸與可開始分離。** 沒有可辨識的量測時，保留未知；不以排程或降低 IMU 門檻補成證據。

這些結論支持有限的模型與生成器研究，不支持直接更換正式 Recovery Controller、引入整套新 MPC 或轉入 RL 訓練。

## 2. 證據範圍與本機問題

### 2.1 兩輪各自增加了什麼

| 輪次 | 工作 | 得到的知識 | 未得到的資格 |
|---|---|---|---|
| 第一輪 | 對照文獻、作者倉庫、既有研究交接與 RM27 保存結果 | 建立方法與實際瓶頸的映射；分辨程式公開、可重現及適合本機三件事 | 沒有重現外部方法，沒有新 RM27 試驗 |
| 第二輪 | 審查後續研究稿與 MINCO 對照設計 | 修正 Fast-Perching 時間／終態、Powerline 依序求解、REFLEX 感測依賴；把對照改回實際非零速度與兩段七階聯立 | 文獻階段未執行 MINCO 比較；後續單案例實作另見 §8 |

§2 的本機數據均為**既有證據的讀取／整理**，不是文獻階段重測；§8 另列新增的實作與量測。程式靜態檢視不等於編譯、測試或效能重現。倉庫 HEAD 為 `9ea80518259173c15882ae8a3ab6059eb2643336`，另有大量既有 staged／unstaged／untracked 工作；HEAD 本身不能代表全部現行程式。

### 2.2 為何需要這些研究

| 本機保存證據 | 已知結果 | 對調研的意義 |
|---|---|---|
| `n1_b_direct_splice_native_retry_01` | 5.070 s 採用離線準備的 Direct C3 參考；早期 pitch travel 56.170° → 13.492°。6.675 s 已發分離命令，6.6814 s 才實際後接觸片首觸；局部接觸條件通過，但階段為 `SCHEDULED_SEPARATION_UNCONFIRMED`，完整首觸資格失敗。未記錄禁碰；6.8235 s 速度 0.950177 m/s 超過 0.95，未完成分離／一秒保持 | 已改善平順進場，但不能把它說成新直飛完整成功；軌跡與事件切換皆有未解問題。離線生成加即時採用檢查，也不是完整線上生成 |
| `n1_b_contact_release_01` | 分離時後接觸點仍閉合 0.03357 m/s；實際間隙約 0.205 mm，估測為 2.572 mm。命令感知濾波殘差首觸後 20 ms 峰 0.165 g、全部碰後峰 0.175 g，正常導航可達 0.276 g | 不能只降低 IMU 門檻；資料未過期不代表已觀測碰後狀態，絕對位置誤差也可能大於近板間隙 |
| `n1_b_second_septic_diagnosis_01` | 6.206472 s 接縫的 p/v/a/j 連續，但角加速度約 21.149 → 149.146 rad/s²，超過現行 96.9；後續近板點速另有獨立超限 | 接縫高階導數與段內近板速度是兩個問題；修一個不代表另一個消失 |
| `n1_b_second_septic_allocation_01` | 第二段入口／出口角加速度改善到 111.427／141.272，仍失敗；速度峰 0.994584 > 0.95；原 checker 近板切速 0.505852 > 0.25。另一項 5 ms 模型馬達反算範圍改善，但原完整資格未過 | 時間分配可把衝突轉移到別處。模型命令進 rail 不等於原 checker 通過、真實未飽和或可恢復 |

最後一批的近板轉動分量是在抵銷平移，不可沿用早期案例「旋轉必然加重點速」的解釋。接觸點速度應由同一座標系下的 `v_point = v_COM + omega × r` 計算，再扣目標點速度、分解法向與切向；COM 速度不能代替接觸點速度。

### 2.3 門檻與任務語義

- **0.95 m/s** 是現有試驗飛行包絡，不是目標撞擊速度，也不是已量測的機體物理極限。
- **5 mm** 在特定近板／幾何／回正檢查中使用，不是通用定位精度，也不能據此宣稱全程 swept clearance ≥ 5 mm。
- **8 cm** 是分離驗收；**1 s** 是穩定保持時間，不是整個機動必須一秒完成。
- **96.9 rad/s²** 來自現有追蹤器的參考變化限制，不能寫成已辨識的機體最大角加速度。
- **+0.010 m/s²／0.001 m/s 回升** 是歷史防再次前衝輪廓政策，非已證實物理極限。凍結 Direct C3 前綴已違反其整條曲線適用方式；只改後段不能解除前綴的 strict FAIL。
- **30 ms** 仍是現行完整查詢契約；不是每候選各有 30 ms，也不是普適物理期限。離線生成成本、查詢完整成本與採用時檢查成本必須分開。

本報告不修改門檻或政策範圍。來源與細分見 [現有門檻範圍筆記](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/docs/notes/planning_limit_scope.md)。有限板內偏離中心可影響品質，不自動等於任務失敗；沒有證據支持新增「必須精確打中心」條件。

## 3. 方法、原始碼與可重用性

### 3.1 Fast-Perching：借終態參數化，不借未驗證的恢復能力

原文 [P1] 及程式 [C1] 的變數包括時間、內部位置節點、末端推力與二維切向速度。終端位置跟隨目標位置／速度及接觸幾何偏置；末端推力方向由板面法向決定，末端 jerk 設為零。不是位置、姿態及全部速度任意自由選擇，也沒有把後續恢復成本納入共同最佳化。

可借用：`TrajOpt::generate_traj`、`objectiveFunc` 的末態變換、低維變數與梯度傳遞。需要當前起始狀態、目標位置／速度／法向及機體限制。目標方向已知不代表相機已估出它；RM27 現在使用登記靜態目標，不能寫成已完成視覺／VIO 接入。

作者報告首次規劃 **20 ms 內**、暖啟動重規劃約 **2 ms**；「Fast-Perching 通常需數秒至數十秒」是本次修正的重要誤讀。這些是作者條件下的成本，沒有量測 RM27 的完整 geometry、motor、freshness、authority 與 dispatch 路徑。暖啟動也不能讓舊參考的狀態取代實際估測。

`feasibleCheck` 僅以 10 ms 取樣檢查部分角速度及 `z < 0.1 m` 的高度下限，沒有完整 RM27 幾何、馬達與接觸資格。求解器返回成功不能代替獨立 checker。

**可用性：**作者公開程式，GPL-3.0；已讀相關實作，未編譯／重現。重用程式時需保留相應授權義務。E/F 已借用部分終態思想；不能把相同固定家族再跑一次稱為新架構。

### 3.2 GCOPTER／MINCO：可直接研究的七階聯立生成器

MINCO_S4NU [C2] 接收起終 `p/v/a/j`、內部位置及各段時間，聯立求得分段七階係數。其內部節點除 p/v/a/j 外，也聯立匹配 snap 及更高階導數。它與「兩段各自指定中間 p/v/a/j」有實質差異。

可借用：`setConditions`、`setParameters`、能量／係數與時間梯度介面。固定節點位置與時間時，是聯立曲線構造，不必先引入整套非線性軌跡最佳化。若要進一步選節點或時間，那是外層另一項設計，需另行界定。

**重要限制：**

- 現有 Septic 本來就是七階；這不是升高階數，也不是把兩段改成一段。
- 內部接縫相容不保證角加速度峰、馬達需求或近板速度下降；峰值可能移到段內或外部拼接處。
- 與凍結 Direct C3 前綴及接觸尾段的接縫不會自動取得同樣高階連續性。
- GCOPTER 的完整規劃器與 S4NU 函式庫應分開看。核對的 `gcopter.hpp` 使用速度、角速度、傾角與總推力等取樣懲罰；沒有自動提供個別馬達動態或連續全機幾何安全保證。
- 自由飛行曲線的平順條件不可跨真正碰撞強制套用：物理接觸可能造成速度跳變。

**可用性：**MIT；可隔離重用曲線生成與梯度，保留原 checker。文獻階段尚未在 RM27 重建候選或量測成本；§8 已完成一次固定條件重建，消除了該案例的內部 snap 跳變，但近板速度與板邊資格失敗，不能擴稱為完整接觸規劃修復。

### 3.3 Powerline Perching & Recovery：借跨段狀態，補反向可行性

原文 [P3] 與程式 [C3] 是先求進場，再以模型積分後的進場終態初始化恢復 NLP。狀態包含 p、q、v、omega 及四旋翼推力；控制含推力變化率。這是**依序串接**，不是恢復成本反向修改進場的聯合最佳化，也沒有接觸衝量重設。

可借用：`perch_recovery_planner.cpp` 的跨段狀態傳遞，以及 `generate_solver.m` 把推力放入狀態的方式。受限推力變化率不等於已辨識的一階馬達遲滯，不能直接替換 RM27 的 motor history。

論文採用外部定位；實驗機體約 0.8 kg、推重比約 4，與 ASM2 不同。原文將實驗重點限定在飛到 perching 姿態後返回安全位置，未提供實際附著、物理接觸或碰後恢復驗證。

Table I 進場生成 **432–1893 ms**、恢復生成 **221–1214 ms**；另一路 100 Hz NMPC tracker 不是整條規劃的速度。作者程式需 MATLAB、CasADi 與 FORCESPRO 授權／生成庫，不能僅因公開 wrapper 就視為完整開源可重現。

固定版本的恢復後檢還有迴圈索引遮蔽／未初始化使用問題；可借架構，不能原封不動沿用其 checker。這是靜態程式發現，不足以反推論文所有實驗無效。

**RM27 要補的設計：**讓離開可行性反過來限制可選的接觸狀態，並保留接觸衝量與估測不確定性。兩段名義參考接得上，只是必要條件，未證明碰後狀態仍落在可恢復區域。

### 3.4 TOPPQuad：時間配置的離線比較工具

原文 [P4] 研究固定空間路徑的時間參數化，納入剛體動力學及個別旋翼推力約束。作者倉庫 [C4] 同時包含最佳化版 TOPPQuad 與學習版 lbTOPPQuad；兩者的速度、資料依賴與保證不能混稱。

可參考 `TQ_trajectory.get_optimized_traj`／`set_cons`。需要路徑導數、質量、慣量及推力模型。適合判別「空間路徑有可能，但時間分配不合適」的假設；重新定時會改加速度、姿態及接觸點速度，不能假設原碰觸條件自動保持。

原文結論表示成本約**半分鐘量級**，問題非凸、不具一般完整性，且模型未納入阻力與馬達動態。核對程式雖有相鄰推力差限制，不能把它等同實測 motor lag。部分範例起終設為 hover，也不能直接用於 RM27 帶速接入。

**可用性：**已讀作者程式，未執行；未在所核對根目錄確認授權檔，直接移植前需確認授權。本文不沿用未逐項查證的「336 m 軌跡、數分鐘」細節，也不以外部成本承諾本機即時性。

### 3.5 Quad-LCD：學習控制器實際追蹤代價

原文 [P5] 從模擬追蹤資料學習成本，讓參考生成考慮現有控制器的可追蹤性。作者報告激進機動模擬 crash rate 相對基準下降約 **49%**，另有 Crazyflie 硬體飛行展示；不是 RM27 接觸恢復成功率，也沒有證明整個方法只解決飽和。

可參考 [C5] 的 `rotorpy_data.py`、`model_learning.py`／`training.py` 及 `RegularizedTrajectory`／reference modification。需要匹配機體、控制器、馬達響應與場景的追蹤資料；不能直接用 Crazyflie 權重代表 ASM2。原文模擬設定的 5 ms motor response 也不能當成 RM27 的辨識結果。

**可用性：**公開程式；`src/layered_quadrotor_control/LICENSE` 為 MIT，但不能僅由子目錄 license 推定所有根目錄檔案授權相同。README／範例仍有待補項目，尚未確認完整重現流程或 RM27 查詢成本。

優先借「生成器要為控制追蹤負責」的設計原則。可先用現有模型與保存命令檢驗需求，不因有學習工具就直接開始資料生成或訓練。學得的低成本不是硬安全資格。

### 3.6 雙四元數恢復：碰撞狀態跳變的理論補充

Gaucher 與 Zhang [P6] 以雙四元數處理耦合的剛體位姿、衝量重設與恢復。SO(3) 表示旋轉，SE(3) 包含旋轉與平移；單位雙四元數可表示 SE(3)，不應混寫成只在 SO(3) 上處理完整位姿。

作者報告 MuJoCo 對照中位置 RMSE 下降 **50.8–75.1%**、峰值動能下降 **68.7–85%**，對照是文中線性導納基準。硬體在環計算延遲相對矩陣版減少約 **24%**、相對位置加四元數版約 **20%**；不是同一基準的任意 20–24% 區間，也不是實機碰撞飛行成功率。

可研究的部分是線／角動量耦合與碰後狀態映射。需要接觸位置、碰前狀態及摩擦／衝量假設，文中的 impulse 模型亦有接觸型態適用範圍。表示法本身不會讓物理速度跳變消失，也不會自動改善感測或目前接觸前的 snap 衝突。

**可用性：**本輪未核實對應可直接重現的官方程式。另一篇「Dual-quaternion NMPC」不是此碰撞恢復工作的原始碼；不得混作已有實作依據。

### 3.7 s-ARQ：把接觸與恢復啟動分成兩個事件

原文 [P7] 使用彈性伸縮臂與測距量測壓縮量，再估接觸力。估力上穿 **25 N** 記錄碰撞，降回門檻以下才啟動恢復；不是「外部定位正常便觸發恢復」。恢復從當下位置、速度與姿態生成，退離距離與估計峰值力相關。

實驗以 **100 Hz VICON** 提供 odometry；降質定位用來模擬 VIO 誤差／延遲，不能說已使用真實 VIO。原文不支持「VICON 重置姿態」的描述。3 m/s 直撞 **10/10** 是特定樣本結果，不是一般成功率保證。

可借事件分層與恢復起點更新；25 N、彈性反彈、伸縮臂幾何均不直接適用於 142 g 底面輕觸。**本輪未核實對應官方可重現程式。**

### 3.8 REFLEX：政策觀測少，不等於整個系統無外部感測

原文 [P8] 的政策是 Dense → **GRU-32** → Dense，共 **6,916** 參數、100 Hz，不是 LSTM。13 維輸入包含機體比力、濾波角速度、估測重力方向與前次動作；政策不直接讀位置／速度，不等於系統不需要它們。

實驗以 motion capture 支援觸發、平移估測重初始化與交回正常控制的檢查。進入後約 0.30 s 重初始化速度、高度及水平位置，**姿態刻意不重設**以保持政策輸入連續。交權還需有效估測、姿態／角速度及 innovation 等條件，不能說固定時間一到便安全完成。

5.03 ± 0.09 m/s 實驗 **19/22** 恢復，原 PX4 對照 **1/14**；三次失敗發生在交回後。作者沒有以同一估測重初始化及交權邏輯、僅更換傳統恢復控制器作完整消融，因此不能把全部收益歸因於 RL。訓練取樣來自真實碰撞後狀態，碰撞本身並非完整模擬重現。

無可用即時或快取外部速度時，文中以零速度、1.5 m/s 標準差重初始化。這是原文明示的模型假設，不能移植成 RM27 的實測速度或已可信碰後初值；若評估類似過渡策略，仍需明示用途、期限及有效性。0.30 s 等固定時限亦不能直接移植。

可借能力門控與估測恢復；交權後持續監視則是其失敗案例指出、仍待補上的設計需求，不能寫成該文已完成。它未證明純 IMU 能辨識 RM27 輕觸，也未證明無外部輔助的完整恢復。**文中仍稱程式／資料將於接受後公開，本輪有限查核未核實可直接重現的官方倉庫；不據此斷言任何時間都不存在。**

## 4. 跨文獻學到的架構與證據邊界

### 4.1 進場與離開應透過可恢復狀態協調

下圖是研究目標，不是已安裝或已驗證的完整架構：

```mermaid
flowchart LR
    N[持續帶速導航與估測] --> H[依實際狀態評估接管]
    H --> I[接近軌跡與接觸終態選擇]
    I --> R[離開與制動可行性]
    R -->|所需姿態／速度／馬達餘量| I
    I -->|所需距離／速度／高度| N
    I --> G[完整限制與時序檢查]
    G --> C[連續採用與執行]
    C --> E[接觸證據及估測適用性]
    E --> O[分離、恢復與交權]
```

Fast-Perching 的終態變換與 Powerline 的跨段狀態可提供零件，但共同可恢復狀態選擇仍是 RM27 要建立的能力。即使 incoming／outgoing 的名義端點相同，真實碰撞仍可能改變速度、角速度與可用估測；必須另外界定碰後狀態範圍及恢復能力。

### 4.2 三種「成功」不可混稱

1. **指定部位幾何／工程接觸合格：**由現行 scorer 的適用條件判定。
2. **官方判定合格：**依使用者提供規則，須同時滿足事件時間及面累積衝量；具體門檻未知。
3. **工程接觸與恢復完整成功：**第 1 項加上無禁止接觸、安全分離及原標準穩定保持；官方事件資格另列，現仍 UNKNOWN。

本輪未取得並獨立逐頁核對官方 PDF。不得自行補成最小持續時間、所需衝量或官方最大加速度。

MuJoCo 的離散接觸力 N 不自動等於面上壓力場或實際裁判感測輸出；touch grid 也不會自動建立受力面積的校準。若 F 是力密度 N/m²，`∫∫F dS dt` 才得到 N·s，均勻時可近似 FST；若 F 已是總力 N，則時間積分為 FT，不能再乘面積。工程 scorer 保留代理性質，不替官方資格背書。

### 4.3 公開程式、可重現、適用是三道不同問題

下表保留文獻階段的查核範圍；後續僅 MINCO 的本機編譯與單案例重建已有 §8 的新證據。

| 對象 | 本輪核對到的狀態 | 本輪沒有取得的證據 |
|---|---|---|
| Fast-Perching／MINCO | 作者程式、具體函式及授權可核對 | 本機編譯、RM27 重現、完整線上預算 |
| Powerline | 公開模型及介面，存在商用 solver 依賴與靜態後檢問題 | 無依賴障礙的完整重現、接觸後可恢復性 |
| TOPPQuad | 作者最佳化程式可讀，與學習版區分 | 授權完整確認、ASM2 motor lag 與即時性 |
| Quad-LCD | 資料／學習／參考修正程式可讀，子目錄有 MIT | ASM2 訓練資料適用性、整套安裝重現及查詢成本 |
| 雙四元數／s-ARQ／REFLEX | 原文與假設可讀 | 本輪未核實對應完整可重現官方程式 |

## 5. 修正後的最小對照提案（原提案；已依 §8 執行一次）

以下保留獲授權前的設計與停止條件；當前執行結果及判定見 §8，不再將這項單案例對照列為 NOT_RUN。

### 5.1 要辨別的問題

**在相同保存案例的起終狀態、時間與中間位置下，讓內部導數由七階聯立條件決定，能否改善現有接縫／控制需求，而不犧牲接觸資格？**

這是「曲線參數化與中間導數選擇」的比較，不是單純提高階數或只改平滑度。固定案例是診斷工具，不成為自主接管的固定入口。

### 5.2 比較設計

- 先登記一筆已有保存案例及其 hashes，採原始係數作 A，不重跑舊求解。精確來源與採樣設定在未來實驗登記時確定，不事後挑成功案例。
- B 保留同一起終 `p/v/a/j`、分段時間、內部位置、凍結前綴及接觸尾段；採兩段 MINCO_S4NU 聯立構造。只讓內部 v/a/j 由聯立條件決定，不新增位置或時間搜尋。
- 保留實際非零初速與接觸終速；不改成零速度展示，不用示意時長，也不為了曲線漂亮先懸停。
- 一組案例、一個重建方案。建議首輪不做新 SLSQP、不啟動 Native 或控制器重寫；實際 CPU／評估預算須另行登記，本報告不建立可自動消耗的預算。

### 5.3 同一套比較量

1. p/v/a/j、snap 及更高階導數的內部單側接縫；外部前綴／尾段接縫另查。
2. force-frame 非奇異性、姿態往返、rate、angular acceleration 的端點與段內峰值。
3. 全近板時窗的接觸點法向／切向速度及其 COM／轉動分解；另列真正數學 crossing，不用單一好看的終點覆蓋窗口失敗。
4. 同一接管前估測、已發命令與實際 5 ms 時鐘初始化 motor history；接管後依各候選重新推算命令與馬達響應，不 reset，也不沿用原錄製的未來命令。不只看靜態推力上下限。
5. 原速度／姿態／動力／有限板邊／全機幾何檢查；取樣通過不宣稱連續掃掠體證明。
6. 生成、獨立完整檢查與總成本分開記。沒有實際完整線上路徑，就不宣稱符合 30 ms。

### 5.4 判讀與停止條件

- 若僅消除內部 snap 跳變，但段內 alpha、近板速度或其他原限制仍失敗，則本方案不能取得完整資格；保留衝突位置並停止追加參數。
- 若控制需求下降卻犧牲幾何、接觸或 motor 資格，不以平滑收益抵銷硬失敗。
- 若完整適用檢查通過，只能稱此案例的離線資格；實際採用、碰撞衝量、分離及一秒保持仍 NOT_RUN。
- 若因前綴政策衝突仍 strict FAIL，原判定保留。沒有任何後段重建可以修改已凍結的前綴歷史，無需另做一個「能否修復前綴」實驗。
- B 的中間導數與曲線形狀一起變動；改善不能全部歸因於連續階數。失敗也不能證明所有生成器無解或一定需要更遠起點。

**原提案決策：值得提議此小型離線對照。** §8 執行後仍沒有替換正式生成器或進入 Native 的依據。主線後續仍需在不同實際導航可達狀態上驗證接管與共同終態選擇。

## 6. 後續調研範圍

| 優先度 | 搜尋詞 | 希望找到的具體答案 |
|---|---|---|
| 高 | contact-aware trajectory optimization；recoverability／viability-based terminal sets | 哪些接觸前狀態在受限推力、幾何及碰後不確定性下仍能恢復；如何回饋導航 |
| 高 | controller-aware trajectory planning；actuator-aware planning；minimum-snap continuity | 參考如何反映現有追蹤器、motor lag、角加速度及內外接縫需求 |
| 高 | contact observability；hybrid state estimation；event-triggered recovery | 如何區分接觸前延遲資料、真正碰後觀測與可安全分離事件 |
| 中 | time-optimal path parameterization；incremental trajectory optimization | 在不更換任務條件下分辨路徑形狀與時序限制；完整查詢如何達到時限 |
| 後續條件式 | compliant aerial contact；tactile sensing；target-relative pose estimation | 接觸量測及可校準受力模型；真實目標位置／法向與視覺不確定性如何進規劃 |

CasADi、acados、FORCESPRO 是建模／求解工具，不能由工具名稱推論接觸可行性或延遲。反彈規劃、順應結構、觸覺陣列、真正 VIO 與視覺板姿態可保留為廣義調研支線；本輪未完成其官方程式逐項審查，也沒有採納硬體或新架構。

## 7. 來源、版本與追溯

### 7.1 原始論文（本輪閱讀版本，不聲稱為目前最新版本）

- [P1：Fast-Perching，arXiv:2203.01061v2](https://arxiv.org/html/2203.01061v2)
- [P2：GCOPTER／MINCO，arXiv:2103.00190](https://arxiv.org/abs/2103.00190)
- [P3：Powerline Perching & Recovery，arXiv:2202.06434v1](https://arxiv.org/html/2202.06434v1)
- [P4：TOPPQuad，arXiv:2309.11637v2](https://arxiv.org/html/2309.11637v2)
- [P5：Quad-LCD，arXiv:2505.10228v1](https://arxiv.org/html/2505.10228v1)
- [P6：Gaucher & Zhang，arXiv:2603.14698v3](https://arxiv.org/html/2603.14698v3)
- [P7：s-ARQ，arXiv:2305.14680v1](https://arxiv.org/html/2305.14680v1)
- [P8：REFLEX，arXiv:2610.15867v1](https://arxiv.org/html/2610.15867v1)

### 7.2 核對的作者程式

- [C1：Fast-Perching，`d4c0a7e66d9fa9939171b01b96fb4a4fb7cb577b`](https://github.com/ZJU-FAST-Lab/Fast-Perching/tree/d4c0a7e66d9fa9939171b01b96fb4a4fb7cb577b)：`src/traj_opt/src/traj_opt_perching.cc`，終態約 L119、`generate_traj` 約 L294、`feasibleCheck` 約 L833。
- [C2：GCOPTER，`e0444f6d47b84f972ced91746b05feb36ce1fd4f`](https://github.com/ZJU-FAST-Lab/GCOPTER/tree/e0444f6d47b84f972ced91746b05feb36ce1fd4f)：`gcopter/include/gcopter/minco.hpp` 的 `MINCO_S4NU` 約 L657；`gcopter.hpp` 的 `attachPenaltyFunctional` 約 L326。
- [C3：Powerline，`05307561a69b58b72ccb35ffb801327bc20d3206`](https://github.com/grvcPerception/pa_powerline_perching/tree/05307561a69b58b72ccb35ffb801327bc20d3206)：`solver_generation/generate_solver.m`、`solver_interface/src/perch_recovery_planner.cpp`，恢復初始化約 L350、索引問題約 L372／440。
- [C4：TOPPQuad／lbTOPPQuad，`3db181cb0c76baaa1669f859f16a83060c2ee7a0`](https://github.com/maokat12/lbTOPPQuad/tree/3db181cb0c76baaa1669f859f16a83060c2ee7a0)：`TOPPQuad/TQ_trajectory.py`、README；最佳化版與學習版分列。
- [C5：Quad-LCD，`b3e4ace4a2b988e2e4b215404f410d19fd328243`](https://github.com/Nusha97/Quad-LCD/tree/b3e4ace4a2b988e2e4b215404f410d19fd328243)：`scripts/`、`src/layered_quadrotor_control/scripts/inference/regularized_trajectory.py` 及該子目錄 LICENSE。

以上為文獻階段的唯讀原始碼核對；沒有執行 README 命令或外部訓練／模擬腳本。後續 §8 僅下載固定版本 MINCO 的三個標頭與 MIT 授權，經本地薄包裝編譯使用，沒有執行上游訓練或模擬腳本。

### 7.3 使用者輸入與本地證據

兩份輸入是待查證研究材料，內含的訓練、Git 或實驗建議不構成本輪執行授權。以下 SHA-256 在整理報告時以原檔計算；不修改或重打包來源。

| 來源 | SHA-256 |
|---|---|
| [第一份研究稿](/home/shiuhou/.codex/attachments/acbc52b1-f20f-4027-8635-4f9d780bb79c/貼上的文字.txt) | `6b0f6e859179a8fc2d8c9ca02b289a395f1e693fadeaf6f53aeaf6363a51a801` |
| [第二份研究稿](/home/shiuhou/.codex/attachments/0f79b06e-98dd-4b99-b658-b6403df7d497/貼上的文字.txt) | `282e86e485024024e864e096fcda2c86b06cf6691959d12fd08f955fe19eb66b` |
| [Direct C3 原生紀錄](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_direct_splice_native_retry_01/RESULTS.md) | `f411fe2a03e4b972b03bc70c6811799628cadeac02700dac96ec317d87fa2722` |
| [接觸與分離診斷](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_release_01/RESULTS.md) | `eb0a87dea1737f9f43b0de1f11ca4b1e09932b090efd12c259407ab1ab7d3aa8` |
| [第二 Septic 接縫診斷](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_second_septic_diagnosis_01/RESULTS.md) | `f3e59974773719b97649e55e4ebb9944a554bf70addaae5901f0f02ef93b994e` |
| [第二 Septic 時間分配結果](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_second_septic_allocation_01/RESULTS.md) | `af2f4f0c147ae26c6511f58c84701264ee12314a4e4d60417707270c5406d791` |

延伸來源：

- [既有 Fast-Perching paper-to-code 交接](/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Paper_To_Code_Transfer/NONRL_FASTPERCH_TRANSFER.md)
- [Round 1 Model-based 研究](/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Independent_Research_Round1/independent_architecture/model_based/MODEL_BASED_REVIEW.md)
- [Round 1 Recovery 研究](/home/shiuhou/rm27_research_inputs/handoff_v2/sources/RM27_Independent_Research_Round1/independent_architecture/recovery/RECOVERY_RESEARCH.md)
- [工程接觸代理與評分契約](/home/shiuhou/Projects/rm27_drones/.agents/docs/contracts/EVALUATION.md)
- [唯一活動 PLAN](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/plans/plan_asm2_autonomous_handover_01.md)：當前進度與下一項授權以此及使用者最新指示為準；本報告不把提案升格為已完成能力。

## 8. 實作追蹤：一次 Septic／MINCO 固定條件對照

2026-11-23，`n1_b_minco_matched_case_01`。**實作與核對 PASS；候選完整資格 FAIL／NO_GO，執行已停止。** MINCO 減少了本案例的角速度、角加速度與模型馬達需求，卻讓飛機的參考在尚未充分減速時更早進入近板區，並新增有限板邊越界。這是生成方法的局部收益與任務資格退化，不能以平滑抵銷接觸限制。

### 8.1 實際重用了什麼

A 直接讀回 `n1_b_second_septic_allocation_01/reference.json`，SHA-256 為 `d5830c32b1312f4a5ae8e5a822071a193273da395a97fc41b5b69b11c1b7cc9d`，沒有重跑原求解。B 使用 [C2] 固定版本的 MIT `MINCO_S4NU`，經薄 C++ 包裝與 Python 係數轉換，接回既有 Reference 和原 checker。這次沒有外層非線性最佳化、節點搜尋或新的 outgoing。

兩者保留 5.070 s 的採用時刻、至 5.575 s 的 Direct C3 前綴、主段真實非零起終 p/v/a/j、中間位置、側向全局 seed、兩段時間 0.661923874／0.301576341 s 及原 40 ms 尾段；終點同為 6.578500216 s。改變的是兩段七階的內部導數聯立與相應曲線形狀，不是提高階數，也不是換成零速度示範。

### 8.2 同條件結果與最早失敗

| 量 | A：保存 Septic | B：MINCO | 判讀 |
|---|---:|---:|---|
| 內部 snap 跳變 norm，m/s⁴ | 5700.822 | 約 9.45e−13 | 內部接縫改善；外部尾段接縫仍另查 |
| 主段角速度峰，rad/s | 7.7053 | 3.9031 | B 通過原 5.7 限制 |
| 主段解析角加速度峰，rad/s² | 145.8139 | 47.3238 | B 通過原 96.9 限制 |
| 主段速度峰，m/s | 0.994584 | 0.932269 | B 低於 0.95，但仍超原 0.8075 參考餘量限制 |
| 原 checker 近板切速峰，m/s | 0.505852 | 0.660529 | 兩者均超 0.25；B 惡化 |
| 原 checker 有限板邊最小餘量，mm | +8.275 | −4.027 | B 新增板界失敗，不是已發生物理禁碰 |
| 5 ms 未裁切模型命令範圍，N | 0.045652–0.949094 | 0.193599–0.480894 | 需求範圍收窄；非實際發送或量測命令 |
| 整條參考 pitch 累計變化，deg | 107.091 | 109.689 | 更平滑不等於轉動總量更少 |

主段角運動與速度使用同 0.5 ms 解析採樣加接縫單側端點；原 checker 的取樣與差分保留。原 strict 最早仍在凍結前綴約 5.288 s 違反 `FORWARD_REACCELERATION`；+.010 m/s²／.001 m/s 的政策及適用範圍未改。單看新主段，B 首先於約 **6.2205 s** 超過參考速度餘量（原 1 ms checker 為 6.221 s），並非原 0.95 m/s 飛行包絡超限。

同 1 ms 解析比較顯示，B 在 **6.427 s** 進入近板區，較 A 提早 12 ms，當時切向點速約 **0.663187 m/s**：沿板 COM 分量 `[0.621687, 0.005282] m/s`，轉動再加 `[0.041493, −0.002029] m/s`。這次轉動加重主要切向速度，不能沿用 A 的「轉動抵銷平移」解釋。B 在 **6.462 s** 開始板界違規。兩者數學 crossing 約 6.570302 s 的切速約 0.022868 m/s、法向約 0.005099 m/s 仍好，卻不能覆蓋較早近板窗口的失敗。

### 8.3 已驗證與尚未驗證的界線

- **構造／檢查 PASS：**143 項保存資料獨立核對與 8 個拒收測試通過；端點 p/v/a/j 最大誤差約 1.60e−13。這不是 143 趟飛行或完整任務成功。
- **感測／馬達來源：**使用 5.070 s 當時可得的保存合成感測估測、已發命令前綴至 5.065 s；各候選另推未來模型需求，不借舊錄製未來後綴、不補真值。`trusted=false`、未知 covariance、heading-history 與 authority 缺口保留。馬達初值明示為 `DECLARED_HOVER_AT_T0`，不是實測；5 ms inverse 最後約 3.500 ms 未覆蓋，不宣稱全程馬達合格。
- **幾何只做靜態取樣：**A/B 各兩套場景、每套 321 姿態，均未記錄 `first_forbidden`；整體掃描仍因缺 preview 的 `PREDICTED_EARLY_CONTACT` 拒收，涉及合法接觸片。沒有物理積分，不能稱新飛行無禁碰或連續掃掠安全。
- **計算成本：**一次上游線性構造核心 2.861 µs，含子程序啟動約 1.450 ms；原 checker A/B 約 0.897／1.024 s。快速構造不代表完整 30 ms 線上查詢合格，後者仍 NOT_RUN。總成本與預留範圍以本批 receipt／budget 為準。
- **未執行：**新 SLSQP、outgoing、物理積分、Native、GPU、硬體與 Git 發布皆為零；物理採用、接觸、分離與一秒保持仍 NOT_RUN。正式 Controller、Physics、Scorer、來源鎖與門檻保持。

本次否定的是「固定這組位置／時間，只聯立平滑內部導數就能完整合格」。它不證明 MINCO 全家族無解，也不證明需要擴大接管距離或放寬原門檻。可重用的是 MIT 曲線構造與已驗證的格式轉換；本候選不應接入正式 runtime 或申請 Native。下一項值得設計的問題是**近板進入、減速與有限板邊條件如何共同約束路徑／終態選擇**，而不是繼續只追求平滑或修小側偏；尚未授權或執行下一項實驗。

完整證據與重現入口：[RESULTS.md](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_minco_matched_case_01/RESULTS.md)、[單一 receipt](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_minco_matched_case_01/receipt.json)、[參考曲線比較圖（非飛行回放）](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_minco_matched_case_01/attempt01/reference_comparison.png)。

## 9. 實作追蹤：四變量接觸／恢復協同 MINCO

2026-11-23，`n1_b_contact_aware_minco_01`，承接 §8 後另獲授權的有界 CPU 實驗。**本次有限搜尋 NO_GO；沒有完整合格候選，不進入 Native。** 將恢復側限制回饋進場選擇，確實改變了所選時長與末速，也降低了名義離開速度負擔；但近板接觸點速度仍明顯超限，聯合候選另有機身幾何失敗。這不是只差一項小速度餘量，更不是已驗證接觸與恢復成功。

### 9.1 預登記設計與實際執行

沿用 §8 的固定版本 `MINCO_S4NU`、原 checker 及既有分段 outgoing 構造。只開四個變量：中間節點 forward／height 各 ±0.05 m、主段總時長 H∈[0.844, 1.266] s、末端 COM 沿板速度∈[0.04, 0.12] m/s。保留 5.070 s 採用時刻、Direct C3 至 5.575 s、實際起始 p/v/a/j、最終位置／a/j、兩段時間比例、40 ms 尾段及法向末速 0.001 m/s；改時長時，側向 seed 以同一起終 p/v/a/j 重建，不借未來感測。

本批 **C** 只以 incoming 違規量選擇，outgoing 仍構造並記錄；**D** 將 outgoing 限制加入同一組四變量的可行性目標。C/D 是本批比較分支，並非重跑歷史 Candidate C/D。兩者從同一 B 初始化，保留硬限制，不使用 slack；選擇限 initial、accepted iterate 與實際 solver 終點，沒有從探測點事後挑選成功樣本。

實際 **2 次 SLSQP、129 次設計評估（C 22／D 107）**，兩者皆以 status 8 結束，`solver_success=false`。完成三個候選的獨立完整資格檢查：`C_selected`、`D_selected`、數值略不同的 `D_solver_final`；共 6 次原 checker 與 12 次靜態場景掃描。三者原 strict 與另列的模型診斷資格全部 FAIL，沒有追加第三次 solve 或擴 bounds。

### 9.2 收益與仍然獨立存在的失敗

| 量 | C：只優化 incoming | D：incoming＋outgoing | 原限制／意義 |
|---|---:|---:|---|
| 所選中點 forward／height 偏移，m | +0.05／+0.05 | +0.05／+0.05 | 均到登記上界，不據此自動擴界 |
| 所選主段時長 H，s | 0.844000 | 0.939025 | 由同一 B 初值求得 |
| 最終 COM 沿板速度，m/s | 0.120000 | 0.080209 | 不是近板全時窗的接觸點速度 |
| incoming 主段解析速度峰，m/s | 0.847515 | 0.663361 | 參考餘量限 0.8075；C 失敗、D 通過 |
| incoming 主段解析 rate／alpha 峰 | 3.7078 rad/s／46.4578 rad/s² | 2.6936 rad/s／76.8286 rad/s² | 兩者均低於 5.7／96.9 |
| 原 checker 近板切向點速峰，m/s | 0.542459 | 0.608373 | 均高於 0.25；D 比 C 更差 |
| 1 ms 解析近板切向點速峰，m/s | 0.542870 | 0.608531 | 與原 checker 分開記錄 |
| 原 checker 有限板邊最小餘量，mm | +8.241 | +8.193 | 此項恢復為正，不覆蓋機身幾何失敗 |
| 原 screen 最小 precontact hull-plane gap，mm | +0.0500 | −0.0120 | D 另有機身平面穿越 |
| outgoing 獨立解析速度峰，m/s | 0.851452 | 0.808610 | D 下降，但仍超 0.8075 約 0.001110 |
| outgoing 獨立解析 rate／alpha 峰 | 5.6380 rad/s／89.8980 rad/s² | 5.6552 rad/s／92.1943 rad/s² | 通過，但 D 的控制餘量較小 |

以上主段及 outgoing 解析檢查採 0.5 ms 加接縫單側端點；近板點速解析採 1 ms。原 checker 保留自身採樣，不能混用數值把差異說成新 gate。

**最早失敗按適用範圍分列：**

- 原 strict 的凍結前綴仍於約 **5.288 s** 違反 `FORWARD_REACCELERATION`，+.010 m/s²／.001 m/s 政策未變。另列模型診斷只排除此歷史輪廓政策，不豁免其他失敗，也不取得 dispatch 權限。
- C 的新主段在 **6.1345 s** 首先超過 0.8075 m/s 參考速度餘量；原 checker 為 6.135 s。**6.316 s** 進近板區時切速已約 0.543 m/s。名義 outgoing 在 **6.619417 s** 再次超過參考速度餘量。
- D 的新主段速度、rate、alpha 通過，但 **6.376 s** 一進近板區就有約 0.609 m/s 的點速違規：主要沿板 COM 分量約 0.5385 m/s，轉動再加約 0.0700 m/s。後續法向速度範圍還出現負值，不能只用最終 0.001 m/s 閉合速度代表整段。
- D 另於 **6.444 s** 出現 body-plane gate 失敗；兩套有限幾何靜態掃描在約 **6.445 s** 同時記錄機身／錯誤表面的禁止配對，原場景配對為 `collision_0_570` 與 `rmuc2027_surface_35364`。這與近板點速是獨立限制，不能只修 outgoing 的 0.001110 m/s 差額就宣稱可行。它是參考姿態的靜態碰撞預測，並非新增 Native 中實際發生的禁碰。

數學 crossing 時 C／D 的底面切速分別約 0.082868／0.043077 m/s、法向均約 0.005099 m/s、底面板邊餘量約 8.300 mm；這些瞬時條件仍不能覆蓋先前 near-window 及 D 的機身失敗。

### 9.3 來源修正、模型與驗證邊界

第一次 producer 因 rate-limit 浮點值的嚴格相等斷言停止，當時 **0 solve／0 設計評估／0 物理步進**；改為 1e−12 的來源一致性容差後才執行兩次 solve，沒有改 rate 門檻。失敗 attempt01 保留，不當成不存在。

事後複核發現最終資格沒有直接合取 outgoing 的獨立密集角運動檢查，已修正實際資格路徑，將保存係數的 `*_outgoing_dense.json` 納入 `final_qualification.json`。原始結果不覆寫，沒有重新求解或再生成曲線；原本三個候選已因 incoming 失敗，修正後 NO_GO 不變。`source_correction.json`／diff 分開保存執行版本與修正版本，不能把事後修正冒稱為原 producer 已執行的程式。

保存資料獨立核對 **283 項 PASS**；原 21 個測試與最終 21 個選定測試合計 **24 個不同案例**，最終未重跑三個陽性生成案例以避免超出登記額度。這些證明構造、來源、計數及資格語義，不證明任務成功。

完整候選模型馬達 inverse 從同一 5.070 s 保存估測及命令前綴，延續至 9 s，使用原 5 ms 網格；C／D 未裁切命令範圍約 0.117887–0.749829 N／0.117791–0.750052 N。其末端覆蓋至 9 s，沒有 §8 的最後 3.5 ms 缺口，但仍是模型需求，沒有實際發送、馬達量測、接觸衝量或碰後估測。`trusted=false`、covariance 未知、heading-history FAIL 與缺少歷史 authority 保留；沒有補真值或借舊錄製未來後綴。

名義參考均留有 8 cm 分離及超過一秒的 hold 時長，C／D 分別約 1.850／1.753 s；這只表示數學參考的相應欄位通過，不能稱「已分離並飛穩」。新 Native、物理積分、GPU、硬體、commit／push 均為零；真實接觸、恢復與完整 30 ms 線上查詢仍 **NOT_RUN**。C／D 的 solve CPU 分別約 12.516／63.312 s，完整 producer 約 108 s；總計算與未單獨量測準備預留以本批 budget／receipt 為準，不能拿 MINCO 微秒級核心構造冒充線上規劃成本。

**學到的內容：**讓恢復需求反饋末端選擇有實際效果，卻未在本次有限家族中找到共同可行解。接縫不再是唯一或主要資格阻塞；近板進入與點速、機身相對板面的路徑，以及離開餘量仍須共同滿足。下一步應先利用保存候選辨別這些衝突需要哪一項最小設計變動，不能把本次局部搜尋 NO_GO 推成全域物理不可行，也不能直接擴搜尋或放寬門檻。本批至此停止。

來源：[預登記](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_aware_minco_01/registration.json)、[原始結果](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_aware_minco_01/attempt02/results.json)、[最終資格](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_aware_minco_01/attempt02/final_qualification.json)、[來源修正](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_aware_minco_01/source_correction.json)、[獨立核對](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_aware_minco_01/attempt02/independent_checks.json)、[比較圖（數學參考，非飛行）](/home/shiuhou/Projects/rm27_drones/components/rm27_non_rl/.agents/runs/n1_b_contact_aware_minco_01/attempt02/comparison.png)。

## 10. v3 實作追蹤：連續推力接縫能否修好真接觸後恢復？

2026-11-28 America/New_York。本次使用者明確委託自主實作、測試及隔離仿真。附件 v3 是研究輸入，歷史 A/B/C 不是本次活動計畫；原8次及單趟online帳目不改。本批登記於 `.agents/runs/n1_v3_continuous_recovery_01/registration.json`，唯一活動進度仍在原 PLAN §0。

本輪結論：**接縫命令改善，完整恢復退化，候選否決，不安裝正式控制器。** 單純平順化不是足夠的恢復設計；不表示所有連續力控制或可恢復接觸狀態不存在。

### 10.1 來源與實際可重現範圍

- ZIP與獨立MD主手冊一致：SHA-256 `135ab136ab5a43e8c4d3670d480cc90fafc88aa1296ae0699873b22622a0660a`。Repo `docs/control/`仍為v2；本輪讀附件v3，未覆寫共享手冊。已讀§4–10、§12–16及相關§18–21；文獻報告保留其作者核查身份，沒有聲稱重新讀完36篇原件。
- v3 §9/10提示完整平移／角運動／幾何及actuator邊界。另核對本地Powerline作者程式 `perch_recovery_planner.cpp:350` 的17維名義終點傳遞及Fast-Perching `traj_opt_perching.cc:139`的自由終端速度／推力與zero jerk；前者沒有真碰撞映射，後者以停棲為終點。本候選沒有移植其solver、碰撞半徑workaround或學習控制器。
- 最新online錄製的199個source/input身份與當前程式全相符，本輪實際hash核對PASS；它依然零接觸、6.7734s超速，不能因文件更新改判。
- `artifacts/asm2_handover/baseline_0/1`原始成功存在，原回報首觸3.7428s、分離4.435s、stable4.460–5.465s。同一seed、微小起點差、舊固定交接／感測控制profile，不能當現行遠距導航成功。**本輪完整記錄motor重播baseline_0碰到120wall秒上限，未完成、未保存新成功判定。** 原成功身份保留；沒有補造成功或重跑超額。
- 代表失敗 `straight_contact_r33_nominal_a` 以實際summary.case、原StraightRuntime .76s合成感測配準、.82s已存reference與實際motor前綴重建。從t0連續物理執行，現行估測器吃新生成／已送達感測，history／tracker／motor activation保留；1.87s後由現行恢復執行。**這是記錄輸入的恢復能力診斷，不是新自主導航／planner／G0接管資格，也不是從真值snapshot重啟。**
- 新baseline與原失敗412個共同控制tick的actual position逐值相同，motor最大差 `5e-16` N；全程原失敗確實重現。新A/B在release前374拍的actual position與issued motor逐值相同、首觸JSON完全相同。這個因果配對不包含歷史成功profile。

### 10.2 一個候選與匹配結果

基線1.87s將法向加速度約.5→6m/s²，同時由ApproachTracker切到feedback/recovery_motor_command。候選保留incoming tracker及其reference-rate／activation，首拍與now+dt lookahead完全延續，之後以原65ms尺度平滑已含位置／速度回饋的requested force，使用原5.7rad/s參考轉向限及原幾何函數；jerk取實際接受force的因果差分。它是一個feedback force表示，不是全局p/v積分軌跡。

| 同條件量 | 現行基線 | 隔離候選 |
|---|---:|---:|
| 指定rear pad合格首觸 | 1.842600s | 同一事件 |
| 首觸normal/tangent point speed | .071599/.043064m/s | 相同 |
| 首觸attitude error | 4.410617° | 相同 |
| 分離首拍max motor step | .661468N | .017266N |
| 首拍collective step | +.800932N | −.000208N |
| 首次允許轉向 | 1.930s | 1.955s |
| **相同2.035s速度** | .904381m/s | .932341m/s |
| 同拍normal/tangent速度 | .446041/.786735m/s | .494461/.790422m/s |
| 同拍tilt／body rate | 16.7365°／2.71665rad/s | 18.7575°／4.18116rad/s |
| 同拍separation proxy | .053597m | .033118m |
| 原SPEED最早停止 | 2.056400s | **2.039900s，更早16.5ms** |
| 正式停止時speed | .950141m/s | .950300m/s |
| 禁碰／secondary | 無／無 | 無／無 |
| 8cm分離／1s穩定／完整任務 | FAIL／FAIL／FAIL | FAIL／FAIL／FAIL |

停止端點的tilt、rate、position均未違規；最早正式失敗是原.95m/s SPEED。候選issued motor .168606–.608226N，0 rail、0明列motor clipping，不能把失敗歸為實際motor飽和。候選保住首拍平順卻延後25ms首次被允許轉向，2.035s仍有較大的向外速度、較少淨空及較高角速度。這支持**需要協調退離動量、角運動與制動時機**，不證明任一單因素已是唯一根因；此次同時改force過渡與executor，不能宣稱兩者已各自隔離。

接觸後沒有原1g detector事件，epoch仍0；這不是event-aware recovery的物理資格。候選34個恢復拍含：1拍incoming continuation、16拍明列**未認證model-release fallback**、17拍接受force方向通過原5mm fixed-COM旋轉查詢。fallback不是幾何PASS，原target的blend_weight／phase不是候選實際轉向權重；4拍tracker rate limiting不等於actual rate越界。保存姿態約5ms的pad/hull到註冊無限平面距離，不能代替有限全場景／連續掃掠或canonical四Q。

### 10.3 驗證、負結果與交付

- **PASS：** 最後7個不同CPU案例；首拍current/lookahead/motor state一致、force/jerk表示、幾何拒絕語義、clock gap、prefix command與scope拒收。375拍sensor prefix preflight，223個配準後tick皆valid。291項保存身份核對PASS；production／shared Sim原碼及歷史證據未改。原520 tests是繼承證據，本輪未跑全套。
- **FAIL保留：** 初次launch把scenario catalog當actual case，KeyError、零步進；第二次缺原StraightRuntime .76配準，在1.605s `SENSOR_ALIGNMENT_UNOBSERVABLE`停止。補齊同一歷史fixture上下文後才有最終配對；這是harness重建，不是兩次物理方法調參。所有4次launch均計帳。成功witness motor replay120s timeout另列，不算成功重現。分析首版不支援舊trace缺issued_ctbr，修為讀原trajectory.commands，原失敗及執行SHA保留。
- **記錄缺陷已明列：** 配對執行版prefix回傳計算中CTBR但實際施加的是存檔motor；raw trace不覆寫。分析只在prefix引用存檔真正CTBR並明標，suffix CTBR皆當時實發。交付harness已修正prefix CTBR、補summary／模型／感測輸入closure與unsupported event／invalid估測拒收；7tests覆蓋。**沒有用修後版本重跑Native**；執行SHA、修後SHA與可逆diff分開，不能說原版本已含此修正。
- **資源：** 新Native4/4已用完（含兩次不成功fixture啟動），parent累計105.580690wall秒，上限720；每趟≤9s／180wall。historical replay120s上限已達，未完成；分析3.304s、render2.525s，另有短CPU/preflight/check與未全面計時的閱讀／準備／收尾，不冒稱全task成本。0 optimizer、0新terminal queries、無grid、只有一個候選家族、候選演算法沒有改版調參。原8/8及online1/1帳保持不動。
- 原實驗程式、7tests、輸出config、模型身份、trajectory、sensor、contact、trace、source receipt、CSV、分析JSON、負結果與 `research_only.diff` 在 `.agents/runs/n1_v3_continuous_recovery_01/`。`contact_recovery_comparison.gif`為保存物理回放，`recovery_comparison.png`為實際telemetry；已視覺核對，並非sensor影像。

可重讀（repo根目錄）：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B components/rm27_non_rl/.agents/runs/n1_v3_continuous_recovery_01/analyze.py --check
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 /home/shiuhou/venvs/mujoco/bin/python -B -m pytest components/rm27_non_rl/.agents/runs/n1_v3_continuous_recovery_01/test_candidate.py -q
```

已執行的物理命令為 `experiment.py run baseline_complete_fixture baseline` 及 `experiment.py run candidate_a candidate`，使用相同檔案內固定source與各自 `_config.json`；現在ledger已耗盡，launcher拒絕新啟動。重建原執行版可反向套用 `review_logging_identity_fix.diff`，其原hash在budget與runtime receipts；新配置／額度必須另登記，這些命令不是追加仿真指令。

**保留：** 精確前綴、完整負結果、來源一致性檢查與可重用的物理診斷。**否決：** 本force smoothing+executor候選的正式安裝及恢復收益。**仍需證據：** 真正誤差補正capture、事件感測後恢復、有限場景掃掠、多起點完整成功與continuation。下一輪應從感測支持的接觸後state與actuator連續邊界出發，同時限制沿板／法向速度及角運動，讓恢復需求回饋incoming terminal選擇；先驗名義可行及失敗模型，再做小型匹配physical試驗，不改原gate、不照抄此次GT停止差值或僅擴平滑時間網格。本輪結案，無硬體、訓練、commit/push；Space/Vault沒有可用API／本地Vault，未同步。root並行report/export不動。


## 11. 長程研究：恢復 executor 與退離動量的交互作用（2026-11-30）

使用者已明確新增長程多批實作／優化／仿真授權；舊結案額度不再是全局上限，各原帳仍保留。Goal ACTIVE，完整正常入口與軟體整合尚未完成。本批先登記 `n1_long_recovery_01/registration.json`，不改原速度、角速度、接觸、5mm幾何、8cm分離、1s hold或deadline。

假設與實作：原recovery feedback把原參考jerk對應的5–12rad/s feedforward夾至1.2，再把總命令夾至3.2；機體尚未回正就累積沿板重力動量。沿板重力約4.529m/s²，A首觸到排程release有27.4ms，保存COM切速在1.845–1.870s已由.037617增至.152355m/s。這些是保存資料診斷，不是用GT作新的release觸發。只平滑首拍無法移除動量源。

新隔離候選把原 `clearance_limited_recovery` 選出的p/v/a/j直接交給同一incoming `ApproachTracker`，保留reference rate、command-derived activation、原angular/motor bounds及motor inverse。局部Taylor reference供一拍lookahead，沒有額外force smoothing，並非新全局軌跡或未來淨空證明。先做2executor×2退離加速度(6/3m/s²)，再以成功組合與同3m/s²原executor做兩組事前登記擾動。沒有改接觸偵測器；epoch0、無event，仍是schedule-driven recovery。

|記錄輸入開發案例|停止s|原scorer full|保存峰速m/s|保存峰率rad/s|恢復motor clipping拍|
|---|---:|---|---:|---:|---:|
|legacy6_recheck|2.0564|FLIGHT_ENVELOPE|0.947341|4.311453|0|
|tracker6|1.9878|FLIGHT_ENVELOPE|0.764714|5.753178|1|
|legacy3|2.0702|FLIGHT_ENVELOPE|0.949592|4.311453|0|
|tracker3|3.5300|PASS|0.822891|5.224071|3|
|legacy3_lateral|2.0735|FLIGHT_ENVELOPE|0.942393|4.311453|0|
|tracker3_lateral|3.5250|PASS|0.828659|5.209446|8|
|legacy3_latency|2.0718|FLIGHT_ENVELOPE|0.946001|4.311453|0|
|tracker3_latency|3.5300|PASS|0.825850|5.209755|4|

tracker6的真正native端點rate6.006489>6，而非速度FAIL；legacy6/3及其擾動是原.95 SPEED FAIL。tracker3在2.035s tilt8.481°、rate5.1545、speed.80150；相同normal3原executor tilt19.082°、rate2.3002、speed.85492。較低退離推力本身只略延超速，較強追蹤本身在normal6會rate超界；聯合配置才在此族建立恢復能力，不把任一單因素說成充分條件。

**M1局部PASS：** nominal tracker3合格首觸1.8426s，分離2.190，stable2.530–3.530；側移+1cm/seed231111分離2.190、stable2.525–3.525；translation latency20ms/seed231112分離2.195、stable2.530–3.530。三者無forbidden或secondary，原scorer joint_success=true；同三案例legacy3全FAIL。這是同一記錄命令來源族的3/3對0/3，不是三個獨立正常入口、不是留出泛化或G0／event-aware資格。保存峰值不取代native每0.1ms閘門，motor clipping完整記錄，不宣稱無飽和。

修後v3 harness的baseline重核與舊baseline412拍actual p、actual/issued motors逐值相同，接觸紀錄相同；7個原CPU harness tests重跑PASS。先前兩趟new wrapper的sources_after使用凍結dict，唯讀review發現後以完成後獨立逐hash查驗補核（差異0）；其後按凍結path重新hash。這是記帳修正，不重飛湊物理證據。各執行SHA、case/config、raw/trajectory/sensors/contact均保留。

本批8/8啟動完成，parent wall 478.991727s≤1440，每趟≤9s/180s，單一昂貴工作，無新optimizer。研究候選與分析位於 `.agents/runs/n1_long_recovery_01/`；`metrics.json`、各timeline CSV、`harness_recheck.json`、`mechanism_comparison.png`可審閱。這不是正式production replacement；舊無效平滑候選仍隔離否決。

下一步已登記並執行 `n1_long_capture_01`：完整t0在線正常dev入口，無記錄motor前綴。原三tick motor inverse留下約13.306ms離散lag；同保存incoming state代數核對one-tick命令.172856–.492529N且無rail只是必要條件。只改incoming inverse bandwidth，保留angular prediction horizon3dt；接scheduled recovery時恢復已驗3tick inverse，activation不reset，採用tracker3/normal3。原planner、state-conditioned MINCO、scene/tracking、30ms及各scorer gate保留。先看one-tick是否真的改善capture，不裝已有負證據的GT深度或生硬延後release。完整Goal仍ACTIVE，不因本批局部PASS結案。

重現命令（repo根）：`/home/shiuhou/venvs/mujoco/bin/python -B components/rm27_non_rl/.agents/runs/n1_long_recovery_01/analyze.py --plot` 重畫已存資料，不積分。每趟原命令／參數在budget.trials；8/8舊launcher拒絕續跑。下一批的單趟命令為 `.../n1_long_capture_01/experiment.py run LABEL --ticks 1 --case dev_nominal`，只按該批ledger排程，不能繞過正在執行工作而重複launch。


## 12. 正常入口：碰前動量、二次接觸與恢復制動（2026-11-30）

`n1_long_capture_01`完整t0在線、無記錄motor前綴，沿用目前合成感測／command-model估測、state-conditioned MINCO、完整scene與原scorer。所有六次合法開發啟動與失敗保存，不把同一nominal的原型／production一致性試驗算作獨立成功率。

|試驗|incoming／terminal|首觸s|最早限制／完整結果|
|---|---|---:|---|
|inverse1_dev|6/4，inverse1，原.075/.12|無|6.8316原SPEED FAIL|
|gains18_dev|18/8，inverse3，原.075/.12|6.5898合格|6.5903機身禁碰；full FAIL|
|normal065_dev|18/8，.065/.12|6.5856合格|front6.6241重觸，距rear末次33ms；full FAIL|
|normal065_slope08_dev|18/8，.065/.08|6.5857合格|分離6.920，stable7.350–8.355；原full PASS|
|production_nominal|正式opt-in，同上|6.5857合格|同full PASS；接線對照|
|production_height|正式opt-in，不同初態／seed|6.5517合格|分離6.920，stable7.315開始，但7.9836越原位置邊界；full FAIL|

末速欄為normal/slope m/s；兩個正式不同起點目前1/2 full PASS，都是development，不是留出泛化。首觸均非detector事件：epoch0、schedule-driven，不能稱event-aware或G0 contact authority。

物理診斷逐步改變方向：增益18/8修正原毫米追蹤落差並達首觸，卻以point normal/tangent .082987/.077273m/s在0.5ms後觸shell。此時間早於5ms控制tick；碰撞模型仍100µs implicitfast，plate solref [.004,1]、solver/geometry不變。只減normal到.065便移除機身禁碰，但rear衝量把pitch rate由.368推至約1.6rad/s；6.610 front inward .042415m/s幾乎全是旋轉，COM法向速只有−.000286。6.590 issued pitch torque已−9.249mNm，actual仍+1.332mNm，至6.600才反向；6.620 release的normal authority來不及避免front6.6241。降低slope到.08把實際首觸切速降至.034630，該趟無forbidden/secondary而恢復完成。這支持碰前動量與衝量後運動耦合，未證明任一指標充分或全球可行域。

低速不能直接塞入舊時間配置：原slow_neutral模型峰速.841598>.8075；tilt27.498<41、fz≥8.153>3，實為速度峰失敗。縮小slope會提高固定aligned尾段反推的主段終速；延長alignment反而更差。原四query與後續隔離／組合query都保存；saved-prefix screen不是physical adoption，最初兩組command probe使用6/4，後續才匹配18/8。cold完整query偶有>30ms，不冒稱timely資格。成功飛行實際5.280 query規劃23.723ms／整Runtime26.360ms，5.340真正採用，5.600也採用replacement。

正式程式最小接入：`ApproachTracker` incoming gain預設仍6/4；新配置可選18/8。`recovery_controller=approach_tracker`只接受scheduled incremental motor-recovery，沿用同一tracker的reference rate與activation，以當前clearance-selected tuple加一拍Taylor lookahead、明確6/4回傳motors一次。event／無效估測fail closed，未靜默換executor。兩個模組與既有測試的任務差異是 `production_integration.diff`，不包含使用者先前修改。production與原型1671拍最大p差2.29e−12m、issued motor差1.45e−11N；contact topology/reasons相同，但raw數值最大差5.83e−7，不能說逐值相同。

本批6/6 launch完成、parent705.655000345s≤1080，每趟9s/180s，單昂貴job，無optimizer。原raw/config/model/scene/source、trace/sensors/contacts、CSV、metrics、query screens、production_equivalence與capture_comparison.png都在該目錄。focused24PASS、元件631PASS、Sim/M3 51PASS+4subtests；最初Sim root collection缺legacy PYTHONPATH，修命令後PASS，未改測試。共同四Q仍缺raw normal/dist及完整coverage；N1-B noncontact prefix+brake、fault／留出／continuation另需有效證據。

**保留**direct tracker＋較小碰前動量的正式opt-in與nominal成功；**否決**inverse頻寬單改即足夠、較正表面即更安全、只減normal即充分等假設。**仍需證據**不同起點穩定與水平制動。height最後speed .091710、rate .107482仍越box，指向持續retreat目標晚制動，不能擴大box。已登記 `n1_long_braking_01`新8趟上限，先改scheduled retreat目標.30→.15，其餘保持；先height再nominal，有收益後freeze並驗兩個未曝光物理起點。既有失敗與ledger完整保留，Goal ACTIVE。

重讀原raw的分析可重用 `n1_long_recovery_01/analyze.py::analyze`，把HERE指向capture目錄；該函式只恢復保存state，不積分。後續物理命令沿用一個harness：
`.../n1_long_capture_01/experiment.py run brake15_height --batch-dir components/rm27_non_rl/.agents/runs/n1_long_braking_01 --ticks 3 --kp 18 --kv 8 --closing .065 --slope .08 --retreat .15 --production --case dev_height`。
只按新batch ledger執行；相同label不可重複。

## 13. 接觸時刻漂移與有利接觸衝量（2026-11-30）

`n1_long_braking_01`將retreat目標.30→.15，修正height後段退離過多；nominal/height均原full PASS，但早期峰速稍差。凍結後兩新physical starts為0/2 full FAIL，不能以之後development改進覆寫。offset.010令far合格首觸並full PASS；near仍SPEED。normal2/3/4皆無法解除，並非已證物理不可能。

near在release6.630至首次5mm gate6.710的80ms內，沿板速度增加.35976m/s；沿板重力4.529422m/s²單獨貢獻.36235m/s。增加normal4沒有提早gate，normal2反而晚10ms。因此總推力或單一法向加速度不是足夠解方。估測plane gap也不能跨入口可靠觸發：near/far/height估測先負、nominal則先觸時估測仍正；未安裝GT或gap觸發器。

|terminal批候選|機制／結果|結論|
|---|---|---|
|slope.06/alignment.03|t0導航無terminal，6.1394越navigation box|原完整資格仍拒收；不是物理全域無解|
|closing.067/offset.005|首觸6.6255晚release .5ms，後SPEED6.8046|微增closing未達預期提前量|
|offset.020|6.655 pitch rate−.47335→−.23770，rear scalar impulse.003220→.005030Ns；gate卻6.715，SPEED6.8044|角運動局部改善被更晚淨空抵消，停止offset grid|
|normal-release rate gain17→34|早期反轉較快被制止，但rear impulse.003220→0；gate6.715，SPEED6.7934|消除了有利接觸衝量，停止gain grid|

最後一項的6.655法向速度少.02292m/s，與失去的rear normal impulse/.142=.02267m/s相近；scalar impulse非完整向量動量分解，不能忽略摩擦或其他軸。改gain前七個保存估測＋前拍command activation probes逐值重建baseline motors，candidate無clipping；閉環仍失敗，正說明單拍可執行並非動作改善的證明。這些候選只留隔離harness供重現，未並入正式controller。

更早的原因是接觸時刻漂移。near/nominal/height解碼出的末端tail相同：6.580–6.620沿板參考速度−.065238→+.115938m/s；normal參考慢速靠近，所以毫米級誤差對應十幾毫秒時差。各首觸前最後保存拍如下，速度沿downhill有符號；normal residual為actual COM減reference沿板normal投影，GT僅用於離線診斷。

|來源／保存拍|actual/reference downhill m/s|normal residual mm|
|---|---:|---:|
|near6.625|+.173385/+.138586|+2.033|
|nominal6.585|+.002353/−.042591|−.953|
|height6.550|−.169502/−.200028|−3.851|

near與nominal首觸相差40.1ms，參考沿板速度差.18118、實際差.17103m/s。near的可用estimated normal residual在terminal期間多為+1–2.5mm；height則負偏。這支持測試法向36/12、切向仍18/8的terminal-only回饋，使用既有估測抑制追蹤分散，沒有依據作固定GT depth或指定精確首觸時間。該候選的實際結果以terminal批ledger和metrics為準，單拍probe不授予成功。

Sim scorer已增補raw pair/index/normal/dist及solver interval；這是completed implicitfast step留下的solver-stage幾何，並非endpoint重新計算。原active compressive predicate與rejected保持。delay20完成68044個interval，其中68000無active contact、44有contact，count/time一致；只證已完成prefix的觀測，非預定episode完成或continuous clearance。四Q仍不能由joint_success直接改名。


## 14. 新起點暴露的首觸後 rocking 與時鐘落差

36/12正式near、height、far通過原legacy full；凍結兩個新physical starts則完整接觸0/2，不能擴張為robustness。right完成原無接觸safeabort；left在合格rear首觸6.7506後24.1ms先hull禁碰，scheduled release到6.830，SPEED7.0311只是後果。碰前6.700已有truth/estimate normal residual−4.210/−4.986mm；不是terminal entry初始偏置。6.750 reference/truth/estimate pad gap4.637/.060/.499mm，實際碰板比reference plane crossing6.815早64.4ms。

64/16 critical bandwidth由6→8rad/s，257點p/v/a/j保持逐值相同，沒有incoming force caps；normalresidual減少，但rear首觸只延後19.6ms，rear→hull仍23.4ms。首觸vt .169219→.065775m/s、vn .089306→.069243；SPEED避免且分離成立，卻有persistent hull／secondary，正式仍FAIL。末態物理穩定不重寫原scorer。這排除只靠後段推力或speed gate就能解決的假設；下一個問題是接觸交換及因果退離時序。

研究IMU normal residual使用filtered accelerometer、估測姿態與issued-command一階馬達模型；須原reference窗口、有限pad投影及gap/normalalignment同時支持。它不是原1Gimpact事件，不授予epoch或新鮮碰後外部量測。1.5m/s²持續2ms CPUprobe在left6.800才發，晚於hull6.7936，故不消耗Native。調整為1m/s²且estimated gap≤0後，保存資料因果重放left6.780、far6.420，near不觸發；實際terminal-only Native在6.780因該residual提前release，首觸與64對照保持6.7702，但hull6.7953仍發生；峰速.794967、分離7.095不能覆蓋persistent禁碰與RECOVERY_DEADLINE8.775。更早一趟無terminal、原safeabort，機制NOT_ASSESSED。這排除了此閾值／模型／窗口能在該來源消除rocking的假設，不否定其他事件估測或恢復方法。保留 `n1_long_normal_capture_01` 的原raw與每個閾值身份。

穩定raw新增逐Native endpoint極值及held-context期限，不更動原stable/recovered。截止為gyro或translation gyro/accel/external的最早期限，含整數ns端點；它不證明步間連續極值或postimpactfreshness。canonical mapping與continuous clearance仍獨立未達。

較早零角速率尾段是下一個機制。exact保存descriptor的alignment .04→.06使end6.82保持、tail6.78→6.76，原producer、1msdense、5msscene、tracking、motor及continuity皆PASS；peakreference speed .736196→.789857仍小於.8075。固定end的.08被dynamicgate拒收，沒有Native。初probe曾使用20msscene及未normalized normal的角度，亦把1.2800000000000002寫成1.28；原檔保留，exact probe修正三項。真正baseline nominal angle在舊首觸僅.0843°，主要收益假設是更早零rate，不是消除約2° nominal誤差。

`alignment06_left`連續Native原legacy PASS8.440：rear6.5941、vt.238268/vn.122043、無forbidden/secondary，release6.680、分離6.985、stable7.435–8.440。保存峰速.944550、rate5.330327。此whole-controller配置同時改變導航／末端選擇：第一reference差5.140、command差5.145，5.08query由原deadline32.55ms變MOVING20.87ms，末端採用5.540→5.390。因此不能將full改善全歸於固定descriptor的20ms尾段；下一批先跑current .04left控制，再保護既有near/far/height。該單趟PASS不構成robustness或canonical四Q完成。


## 15. 有限 alignment 選擇與查詢排程

固定 .06／64/16 在 left/near/far/height 通過，但 nominal 無 terminal 且父參考過期。只有 nominal5.48 query-local brake PASS；5.68 已 BRAKE_PARENT_SUPPORT，不能沿用舊「兩拍均通過」文字。窄排程 heuristic 留出10ms調整時間，實際5.48 query23.192ms並採用MOVING，仍在後續BRAKE_DYNAMICS與tracking閘門失敗6.350。排程本身不足以完成任務。

同nominal5.28 acquired state、parent和actuator prefix，固定.06只MOVING，.04則terminal通過全部原check。因此將alignment作為同一有限狀態條件式搜索的參數。只在原entry box內展開[.06,.04]，short duration優先、同duration先preferred alignment跨leads再alternate；最多九候選及whole30ms保持。歷史tracking margin只用來分配計算時間，不證所有新terminal不可行；被擠掉descriptor明列未搜尋。

`n1_long_selection_01`四趟使用同sources／policy、從t0連續synthetic estimated閉環：

|來源|選擇alignment s|首觸 s|8cm分離 s|原一秒stable s|legacy full|
|---|---:|---:|---:|---|---|
|nominal|.04|6.5868|6.935|7.400–8.405|PASS|
|left|.06|6.5765|6.965|7.400–8.405|PASS|
|near|.06|6.4168|6.745|7.225–8.230|PASS|
|far|.04|6.4023|6.730|7.190–8.195|PASS|

四趟無forbidden/secondary，完整Native contact predicate與stable endpoint evidence完整finite、heldvalid均通過。總parent553.253567wall/720、4/4耗盡，CPU6/6。實際採用query24.507–28.328ms；先前CPU nominal31.087ms及Native早期query超時均被原30ms拒收，故不能宣稱穩健時限或WCET。所有原FAIL保留。此為四個exposed development starts，不是held-out可靠度、canonical四Q、G0contact authority、續飛指令或視覺重獲。新獨立可用配置`configs/asm2_alignment_selection_development.json`保留舊36/12/.04比較基線；receipt、metrics、四timeline、圖及raw在同batch。


後續 height 保護在5.28擴展搜尋耗盡時間，dispatch BRAKE後原safeabort、無接觸，不能從最初4/4推廣。相同descriptor邊界重用、全parent sampling短路、空segment跳過及query-local既算tracking重用皆保持候選數值／原gate；完整849tests＋1147subtests通過。schedule height/nominal/left原full3/3，但height仍曾有whole30.783ms拒收，成功來自下一次機會，非WCET證據。

凍結203份以下新續飛來源之前，另兩個本地未飛physical starts在同synthetic source family以202份來源凍結：far_right PASS8.290（contact6.523、分離6.860、stable7.285）；near_left無接觸，6.350父參考過期。保留 **1/2**，兩例往後皆exposed。near_left5.74實際採用tracking用量[4.503,4.476]mm超原[4.453,3.951]mm；離線truth的y用量4.473928mm亦超閾值。query的persistent-residual forecast比actual速度低[14.305,21.537,-12.737]mm/s；這指出entry tracking／forecast-adoption落差，並非接觸恢復能力不足或僅估測雜訊。6.34第二次採用再拒，checkedbrake支援也已不足。候選後續應處理可達entry與失敗後退出，不能放寬門檻。

## 16. 穩定後受控續飛的有界驗證

`n1_long_continuation_01`先登記兩趟12sim/240wall：延長stationary0對照，再4cm水平板面切向C3移動1s、保持1s並留有限settling1s。Runtime readiness只用送達估測與靜態geometry，原PH／tilt/rate/speed、全部頂點plane gap≥8cm連續1s；raw body rate保留causal sample clock，其他propagated channels代表now，原valid/epoch/held freshness不得升級。提案與exacttick採用均保留原dynamics、5ms scene、command continuity和whole30ms。執行同tracker及command-derived actuator history，解析reference與jerk，禁止控制區間超出已檢查end。

原legacy首個stable窗口及當時qualified verdict固定保存；續飛期間任一contact safety、envelope、估測／domain失效或timeout否決extended aggregate。新目標error≤1cm與separation是control endpoint檢查，speed/tilt/rate/height留每Native endpoint extrema及held validity；仍非canonical四Q、continuous swept proof、獨立來源或視覺重獲。當前結果以該batch receipt為準；接線後focused38與full854tests＋1147subtests通過。


續飛結果：原首control因parent240wall在raw寫出前timeout，NOT_ASSESSABLE；新診斷允許internal300／parent360wall，完成12sim但extendedFAIL。124個PH拍的IMU acquisition比rounded now多約1e-15s，被floatage<0誤判未來而resetready。改用既有time_ns，保留raw clocks，+100ns真正future仍拒；856tests＋1147subtests通過。此為時計相等修正，沒有提高freshness或安全容限。

|同凍結source/config，僅位移不同|legacy窗口s|proposal/adoption s|新hold s|最後目標誤差mm|extended|
|---|---|---|---|---:|---|
|stationary0|7.400–8.405|8.830/8.890|9.890–10.895|7.813790|PASS|
|切向4cm|7.400–8.405|8.830/8.890|9.890–10.895|7.815735|PASS|

兩趟無forbidden/secondary，source/freeze/stateobjects保持，總510.371827parentwall/720。contacts.json相同；第一issued差8.895、actual/truth/estimate差8.900，最後保存位置差y−40.003615mm。新hold各10050Native端點finite／heldvalid；4cm新hold峰速.022123m/s、rate.127414rad/s、tilt.592674°。既有接觸和恢復未因新增評分而重寫。`n1_long_continuation_clock_01`保存receipt、兩raw、metrics、timeline、已視覺核對comparison圖及production diff；公開opt-in config為`asm2_commanded_continuation_development.json`。保留這個局部續飛能力；不宣稱獨立來源可靠度、continuous-clearance、canonical四Q、G0contact或camera reacquisition。

下一個限制仍是near_left採用漂移。理想阻尼forecast更樂觀，已否決；相同6.28前綴的40ms lead在actual6.32通過全部原檢查14.261ms，但axis0只剩10.462µm，不是robustness。新terminal-only初次lead實作保留MOVING/BRAKE原forecast/apply時序和terminal-replan／continuation時序，仍需自身CPU及t0 Native，不能由保存context推斷飛行成功。


## 17. 新near-left接觸後速度失敗與末端狀態

40ms初次terminal lead在新near-left從t0閉環實際採用6.320，qualified首觸7.5974，無forbidden/secondary，但7.7635速度.950293>.95正式FAIL。首觸點切速.19139m/s；release7.610，首次允許回正7.685，尚未8cm分離／stable。原未採用、無contact的near-left失敗保留。新diagnostic經entryfeedback使command最早2.345、state2.350分歧，不能只歸因於20ms較早採用。

精確註冊downhill axis[-.887028434152,0,-.461714800505]，gravity投影4.529422m/s²。從trace解碼實際reference，7.595實際downhill速度.165897、reference.093291；normal位置誤差+1.461mm，normal速度−.064849與reference−.063533接近。release實際downhill.212665／normal−.029328；成功clock nominal.149969／+.010802。75ms後初gate時downhill.549754，actualthrust仍額外加downhill.624737m/s²；+150ms speed.939521。限制是碰前沿板餘量和接觸交換、淨空等待的共同結果，不能把單controller失敗稱物理不可行。

在相同6.28 live prefix比較1.6s-duration-first，兩alignment都被原SPEED_TILT_OR_VERTICAL_FORCE拒收，仍選1.28，無Native；24個內部time/knot probe皆原screen/scene/continuity/tracking PASS，但peakjerk29.611→最好29.421僅小幅，不為此送進飛行。現研究prescribed downhill contact velocity降低，保留原tail acceleration與各gate；結論以terminal_lead批原ledger和raw為準。


zero-knot後續結果修正初始假設：near-left sameprefix命令至6.320一致，改變interiorreference、61尾段p/v/a/j相同，原legacy fullPASS9.375。normal perror／首觸切速反而較差；contactorder與rearimpulse改變使不利pitch-back減少，接觸結束後.07704m/s速度收益與actualthrust積分差.07706相符。93750Native／stable10050endpoints完整finite/heldvalid，無forbidden/secondary；原FAIL保持。comparison圖已生成並視覺核對。

但相同zero-knot nominal保護發生首觸後4.3ms hull禁碰6.5743，正式FAIL，不能推廣。後續8.575 deadline是secondary持續否決stable的後果；不是晚段控制沒有穩定。因其同時採40mslead（原PASS60ms），先做originalknots＋40mslead同nominal control。下一個可測開發heuristic可用現有MINCO head/tail/main clocks之normal常速缺口g與既有inwardknot投影δ相比，coast已overrun超過額外inwardbias時移除bias，其餘保留；在已採用歷史ref能區分nearleft與knownsuccess，尚未驗證其他query或新閉環。不得用case名或GT選方法。


### 2026-11-30 contact-order方向校正與條件候選

原40/original首觸rear7.5974→front7.6008；40/zero則front7.6010→rear7.6246。故跨候選首觸變化是rear→front，zero趟內才是front→rear。原raw及分母保留；PLAN／handoff先前方向語句已校正。新coupled+schedule near-left為front7.6009→rear7.6247，rear法向force·dt .005460Ns；與舊unconditional40/zero在reference2.340／command2.345／state2.350已分歧，不能稱matched terminal-input。新凍結near_left／nominal／left三趟全原legacy fullPASS（9.375／8.405／8.440），總442.693213wall。這支持條件規劃development保留；near沒有觸發dense預算guard，不能聲稱該guard帶來成功或WCET。證據`n1_long_dense_schedule_01/receipt.json`及同步圖。


### 2026-11-30 near-left續飛位置保持失敗

新條件規劃near首段原legacy9.375PASS後，stationary續飛9.870採用、12.870checked reference到期FAIL，沒有禁碰/secondary或clipping。10.4–11.4mean estimated gravity-frame biasxy[−.019797,+.054173]m/s²與requestedPD[−.020359,+.054979]幾乎同一；mean y error−9.078mm，6/4需約9.03mm靜差，逼近1cm並受後續瞬態破壞hold。全部clock/readiness正常，actual與command-model馬達差很小；不是單憑noise或錯誤時鐘解釋。原nominal bias較小，不能外推。

選continuation-only18/8、.5s cubic onset，採用初拍仍6/4以保留命令一致；不改容差/horizon、不向runtime注入離線bias。相較integral，此法重用已實際運行的gain且無新積分狀態/antiwindup，若仍有DC offset再研究因果disturbance rejection。名義screen不預測gain ramp的全部閉環需求，必須看Native。證據`n1_long_near_continuation_01/receipt.json`/diagnosis.json；候選`n1_long_continuation_gain_01`。

18/8閉環matched對照保留原legacyPASS，extended仍FAIL12.870；首issued差9.875/actual9.880，contactsbytes同一，無clip。10.87–11.87 mean yerror8.783→3.424mm，最長估測hold.335→.900s，末actual18.31→12.85mm。晚窗v估測偏差與瞬態仍佔裕量；下一只調kp36、kv8/ramp.5保持，不降低門檻或延長支持。僅改registeredconfig，不再跑未受影響suite。新batch`n1_long_continuation_gain_02`。


### 2026-11-30 bounded integral連續續飛里程碑

18/8/.5s ramp＋ki12、accelbiascap.15令near-left stationary／4cm兩趟原legacy9.375及extended11.875均PASS，末trutherror8.432/8.482mm、後hold10.870–11.875，各10050native endpoints complete/finite/四heldvalid，無forbidden/secondary。相同source203/config只displacement不同，contactsbytes同一、issued首差9.875/actual9.880，最後saved y位移差40.167mm。對PD18 matchedprefix首差也9.875；Ipeaknorm.082274且無cap/freeze/motorclip，回授位置誤差因果估計可抵消大部分DC gravityframebias。raw/receipt/plots/diffs在`n1_long_continuation_integral_01`；是局部發展證據，不是canonicalcontinuousbound或任意長時間穩定性證明。

小角度源模型kr17、ka7的理想PD特徵s^4+17s^3+119s²+119kv*s+119kp；Routh要求kp<(7/17)kv(17−kv)。kv8時上限29.647，故36失穩方向與觀察一致；加入inverse等效motor10.61ms與15ms Padé外迴路delay的近似也呈增長模態。18/I12在近似中穩定但輕阻尼；不是實際估測器／非線性控制證明。未來延長保持或跨入口須新登記、保留原1s PASS，不把新stress需求改寫成舊判準。


後續 nominal 同18/8/I12的4cm跨入口保護亦extendedPASS10.895、後hold9.890–10.895、末actual7.538mm，仍為exposed source family。獨立hold2_v2診斷保留原legacy1s及所有10mm/readiness要求：18/8/I12最長estimated hold1.465s，12.340先因estimatedgoal10.0067mm重置，最終13.870 domainexpired。與原1s共同2375拍commands/actual/estimate/truth逐值相同，不是horizon造成前綴改變。原1s成功仍有效，但不能外推2s。

降低continuation kp18→12、kv8/I12保持，改善保存5ms actual peak10.371→9.443mm、estimated peak12.278→11.567mm、超標32→12ticks、最長estimatedhold1.840s，仍hold2FAIL；無Icap/freeze/issuedclip/readiness失效。12.715 external更新時estimatednorm9.363→10.462mm，而actual約9mm；共同positionerrorstd約1.2mm/axis、velocityerrorstd.011–.013m/s，sensor forcing亦限制剩餘裕量。kv8將速度誤差放大成約.09–.11m/s²，故下一單變量選kv6，保持I以抵消DC gravityframe/velocitybias；執行結果以PLAN與新batch原件為準。兩個hold2FAIL不能寫成降低原門檻，也不能把actual保存點<10mm升格continuous或estimated PASS。證據在`n1_long_integral_hold2_01`、`n1_long_integral_damping_01`的receipt／diagnosis與late_hold_comparison.png。


## 18. 續飛保持：速度估測誤差、增益與完整動作的交互作用

獨立hold2_v2並不改寫原1s驗收。near12/6/I12完成2s（12.875），而nominal同配置失敗（12.890），最長estimatedhold1.670s。原nominal18/8/I12只將hold1→2也失敗，最長1.595s；與舊1s共同2179拍完整estimate／actual／issued／truth／reference逐值相同，contacts bytes同一，晚窗失敗超出舊觀測終點。actual保存5ms peak9.779mm、estimated13.162mm，不能用actual端點達標取代estimated10mm門檻，也不能把新stress失敗叫做原1s能力回歸。

估測的外部15ms延遲已按acquisition重播；command-model只用於.88初始alignment。後續M3以R_core*f_acc+g推進，p/v外部修正彼此獨立(.5/.35)，位置innovation不修正速度。GyroFilterPhaseLead只改published姿態／rate，translation仍用core。對緩變加速度推進誤差a_bar，固定external週期Δ、gainα與query acquisition-age τ下，速度誤差的DC尺度約為 a_bar[(1−α)Δ/α+τ]；這是局部估算，不是估測誤差界。

同sensor的完整因果回放重建startup gyro、command-model alignment和phaselead，2578完整estimate逐值同原、47031packets及epoch/channels/alignment保持。alphaV .35→.5令10.89–11.89的y速度偏差−8.643→−6.503mm/s，hold velocity RMS逐軸小幅改善，但contact/recovery最大velocity error62.481→66.342mm/s。觀測性能改善不保證現有controller／planner的整趟能力改善：global .5從t0 Native在5.28的tracking yused4.4623>available3.9509mm（原3.0407）而失去原terminal；最終7.4496 front合格首觸後7.4573 hull禁碰、secondarytrue，晚hold未被評估。最終RECOVERY_DEADLINE9.450不能掩蓋更早物理失格。

因此global .5在現控制組合NO_GO，其production opt-in及專屬tests已精確撤回。研究要隔離晚段forcing，應從t0保留同一estimator，在因果actual續飛APPLIED之後，僅改boundary後的新external acquisitions；舊量測rewind仍用原gain，不能按currentquery時間改舊事件、重設history或拿舊run時間當新飛行觸發。這種phase限定是明列研究方法，不是預設估測器或正式完整能力。0physics此方法alpha.35全2578estimate逐值重建，alpha.5首差8.915、前接觸／恢復完全同；Native結果仍須依原raw評分。

原始證據：n1_long_integral_velocity_01、n1_long_integral_velocity_nominal_01、n1_long_integral_nominal_hold2_01、n1_long_velocity_observer_01及n1_long_velocity_observer_native_01。最後者global_gain_failure.png已視覺核對；所有歷史成功／失敗及其分母保留。

## 19. Execution-domain payload 與晚段估測假設（2026-11-30）

`n1_long_execution_projection_01`只裁合法request-time domain內不再執行的Deferred祖先，保留真正motion、ordinaryblend及完整livefingerprint／parent／preparedwrapper／ownership。savedMOVING24825→5687B、新建prefix31663→12525B，180/220點scalar/batchp/v/a/j及同state/history首2motor逐值同。舊prefix深層冗餘／不完整祖先保持不可評估，未冒稱重現。9/9完整30msquery仍FAIL；最終41.461/30.278/49.917ms，最後含約19.8msGC仍算deadline。保留payload成本收益，不稱WCET或在線資格。88focused／901full+1147subtests／47Sim+4subtestsPASS。

`n1_long_acceleration_observer_01`以同acq的1s raw inertialΔv與externalΔv比較，不假定stationary。gain0完整2578estimate精確。慢bias候選nominalhold yvRMS14.668→16.017mm/s、near12.484→11.653，窗口換號+.132→−.086→−.173m/s²，NO_GO Native；不能把它稱物理accelbias。相對filterdelayacc8.215/gyro3.118ms確有模型差異，但晚段約.0134m/s²量級不足解釋.173，不優先跑phase補償。

`n1_long_paired_translation_01`用source宣告noise建立固定2x2 gain，jointp/v innovation不疊加原修正。K[[.1107798,.0119242],[.4292721,.5061179]]來自50Hz、external.002m/.012m/s及q=2.5²/1600；白噪聲近似忽略coloredfilter／attitude誤差，非校準covariance。nominal／near的hold六軸p/vRMS皆改善，alignment／channels／epoch不變，首差只在actual續飛之後。兩個同controller、未中間調參的fullt0閉環nominal／near皆PASS新4cm/2s（11.895／12.875），原legacy保持。nominal同窗actual peak9.779→8.146mm、estimated13.162→8.383；near共同postmotion10.371→7.107／12.278→7.599。相比先前staged alphaV.5，nominal actual peak8.203→8.146mm、RMS4.838→4.862幾乎相當，額外2s通過主要來自position estimate準確／平滑改善；不能單獨歸因cross terms，K四項皆改。這是兩個exposed synthetic入口的局部閉環改善，不是heldout、continuous extrema或canonical四Q。原始產物在n1_long_paired_translation_native_01與n1_long_paired_translation_near_01。

## 20. 實際 PX4 內迴路與模型前饋（2026-11-30）

FC1 的 direct motor 比較具有合格首觸6.5868s、分離6.935s與legacy恢復；返回CTBR直接經P17 proxy則6.5419s先hull禁碰。保留angular feedforward而拿掉motor inverse的候選，在6.5965s同拍rear pad＋hull，首觸仍不合格，其後6.720s超tracker5.7rad/s上限。正確對齊5ms後，三者command-model activation與實際motor誤差皆≤2e−15N；未發現double update或motor reset。這些是本線模型上的方法取捨。RL交換資料維持其6/7 contact、0/7 recovery、不同collider/scorer及GT development身份，只作機制線索。

真正PX4 rate PID含P/I/D、gyro filtering及normalized allocation，與原P17／inertia torque proxy不同。用原Non-RL MJB（142g、3522colliders、100µs、40ms馬達）包裝既有PX4 Runtime，保持v1.17.0 binary與flow_no_mag profile，明示空中初始化支撐後單向釋放。控制只讀PX4 telemetry；真值限感測生成與獨立評分。4ms HIL／命令不同於Non-RL原5ms；此bench沒有接觸、起飛或正常入口資格。±.3rad/s step的既有response scorer PASS，steady RMS .04449rad/s，半幅104ms，顯示接觸規劃仍須考慮實際響應。

小角度、未飽和的pitch模型令實際力矩為`J*alpha`，原一階馬達需目標力矩`J*(alpha+tau*jerk)`；PX4未飽和pitch力矩為`G*(P*e+I*z-D*alpha)`。因此前饋滿足

`P*e + I*z = (J/G + D)*alpha_ref + (tau*J/G)*jerk_ref`，`z_dot=e`，`rate_sp=rate_ref+e`。

以每4ms零階保持精確更新這個逆模型積分，不讀取物理真值或假造PX4內部I。原模型body慣量`Jyy=.0001045570651kg·m²`、normalized分配`G=.08584187935N·m`、馬達tau=.04s，P=.014/I=.02/D=.0004來自實際參數讀回。共同CA_ROTOR_CT=6.5會在正規化抵消；不將其當作每顆最大物理推力。此近似省略感測濾波／transport、跨軸耦合、nonlinear I factor及原積分狀態，並非精確PX4反解。

新平滑參考`theta=.06*sin(pi*(t−1))^5`、1<t<3s，以解析rate/alpha/jerk對照原rate reference。相同44來源、878參數、模型與參考的兩趟5.004s，在1–3.5s共同625拍：actual rate RMSE .119924→.007943rad/s（−93.38%），telemetry .127510→.016565（−87.01%），angle .876285→.095318deg。peak speed .24524→.21922m/s，tilt3.610→3.692deg，均無飽和與ULog dropout。達到預登記雙RMS改善≥30%的研究保留條件。保存release physics欄位相同，但PX4全內部狀態未比對；excitation前因非同步程序已有最大75µm位置／.00093m/s速度差，不能稱同完整起始狀態的嚴格反事實。

原ULog也確認PWM輸出量化：`FunctionMotors`映射→`mixer_module.cpp` lroundf→PWMSim轉回normalized→HIL。step的48組同timestamp motor/output、192通道全部符合`1000+round(1000*u)`；另2組未配對。fraction每格.001，即每馬達1.103625mN，實際推力仍經40ms lag。這是SITL控制鏈的非線性，不能直接當作姿態或真機精度下限。兩對照保留原量化，未改韌體。

證據為`.agents/runs/n1_long_fc1_px4_response_01/`：`metrics.json`、`px4_step_response.png`、`px4_smooth_comparison.png`、`bench.py`與`implementation.diff`；有效平滑對照在`smooth/refreshed/`。NaN telemetry記錄失敗及中間共享檔更新造成的NOT_RUN分開保存；預先登記的完整分母在PLAN §0。下一步用未調參的轉姿時間檢驗模型補償，再回到實際terminal reference／state-conditioned採用；此局部改善不替代高傾角、首觸、分離、穩定恢復或既有N1-B驗收。


### 較快轉姿暴露的初始化缺陷與修正

固定原前饋係數，把同.06rad波形從2s縮為1.2s。初始baseline在release後3.048s因下降.500013m觸原高度界，未執行inverse。ULog定位到release前：PX4在in_air轉換的`terrain_control.cpp`以EKF2_MIN_RNG=.01初始化terrain，但本bench明示支撐高度約1.51m；range-height因此拒收500拍（12.672–17.664s）。16.072srelease時垂直innovation ratio1.403>1，舊navigation有效旗標仍在；光流修正錯誤HAGL時，估測向上而物理下降，altitudePD降低推力。此前refreshed兩成功也各有500拍同類拒收；其原pitch比較保持，不能稱合格導航初始化。

只修改私有bench釋放條件：已驗參數／arming／4s spool與原navigation保持，要求原生ESTIMATOR_STATUS經Runtime時間接收驗證、finite pos_vert_ratio∈[0,1)持續至少.5s、receipt gap/age≤.2s及fresh range/pose。這個pinned profile只有range height aiding；hagl_ratio全NaN，不能要求它有值。這是innovation settling檢查，非covariance、逐拍fusion或跨主機時鐘資格。新兩趟release18.368／18.360，各500拍拒收都在支撐期間，釋放後0拒收，無飛行中reset。

同1.2s參考新pair在1–2.7s425拍：telemetry rate RMS .252945→.051390rad/s（−79.68%）、actual .236352→.017832（−92.46%）、angle1.132820→.062122deg，speedpeak.139079→.120750m/s，max高度下降6.375／6.270mm；0sat/dropout/contact。44source/878參數相同，仍非完整firmware相同初態：excitation前p差≤.128mm、v≤.373mm/s；命令rate首次差1.004s。新註冊2/2完成；原fast1/2之FAIL與剩餘inverse NOT_RUN保持。程式／圖／raw位於同batch`smooth/height_ready`，原初始化失敗圖在`smooth/faster/smooth_baseline/height_diagnosis.png`。

原terminal需求遠高於此測試：nominal/near參考峰率2.33470/3.07836rad/s、傾角27.4978deg。兩段MINCO內部C6，但外接parent與alignedtail只C3；nominal/near aligned開始pitch alpha26.144/44.287→0rad/s²，一4ms實現時motor-lag inverse項約−22.75/−38.53rad/s，超原6rad/s guard。這是參考不連續的離散近似，不是物理角jerk實測或不可行證明。需要約束reference高階接縫或有界preview，不能直接把小幅成功接到舊terminal；既有接縫平滑恢復No-Go仍保留。


### 完整三軸 C4 末端構造：離線保留，尚未採用

固定nominal/near原1.28s、原midpoint與p/v/a/j邊界，兩個degree7多項式用5head+5tail+5內部C0–C4+1middleposition共16條件；head snap取既有parent，tail snap0。此構造不是原minimum-snap stationarity；真實identity保持新名，原forward-policy白名單皆拒收，不改名取得PASS。用既有Reference/DeferredReference全3D組合，避免只改forward/z卻留下lateral角加速度跳變。兩system condition5167.96/4956.02，snap殘差<7e−13，prefixexact、tail差≤2.9e−14，codec1282點逐值同。

原dense物理／scene／tracking／首拍commandcontinuity均通過；policy仍FAIL。nominal速峰.803484→.798079m/s、near.731752→.779744；代價是rate峰2.335→3.407、3.078→4.591rad/s。原directtracker motorauthority仍通過，但不代表PX4。4ms有限差分的單pitch逆模型request峰21.205→4.693、35.681→5.548rad/s；zero inverseI/無全姿態feedback只用於離線診斷。C4保留jerk有限跳變，tail一側jerk−621.014/−925.796→0，對精確inverse有+2.161/+3.222rad/s跳變；中央差分會平均，所以此數字不是連續上界或actualcommand資格。原始與候選、比較圖與review留同batch`terminal_c4/`。


### 大幅轉姿：非線性積分與 telemetry 時序

同初始化ready、固定coefficients下，.4rad/1.3s波形baseline1.624s先speed.950113超原.95；線性inverse1.568s也因.950990超速。無高度失效或飽和；1.564s線性inverse角3.404°對reference.246°、rate+.215對−.235rad/s。PX4 rate_control.cpp先用原I輸出，再以max(0,1−(e/rad400)^2)*Igain*e*dt更新／clamp；大誤差factor最低約.256。1.432s ULog轉FLU後actualI+.00008957、線性假設−.00601633，差值相當於P命令+.43614rad/s；同已發command只用reference計非線性I−.00016126較接近實際。稀疏Ilog／filter／transport未逐拍重建，不歸因全部誤差。

只將inverseI更新改成原Euler／errorfactor／讀回limit，source-derived qcmd峰5.4901<6，新`smooth/nonlinear`完整5.004s，speedmax.920779、tilt23.7026°、0sat/dropout/contact與釋放後range拒收。舊兩largeFAIL保持。原共同1–1.56s140拍physicalRMS.164598→.106181改善35.49%，receipt-time telemetry.272537→.347666惡化27.57%，因此預登記雙改善≥30%仍FAIL；完整有界不等於candidate retention。fullmotion角RMSE.777934°、尾段約.7°角偏與水平漂移仍在，無attitude/horizontalfeedback，非terminal qualification。

原碼／ULog／wire離線診斷顯示40Hz/250Hz二階gyro低通可重現ULog（RMS殘差.000551/.000575rad/s、groupdelay約5.25ms），但MAVLink有不同接收相位：動態精確值配對38/47 linear packet其receipt−ratepub全0ms，35/49 nonlinear全4ms；ATTITUDE_QUATERNION time_boot_ms其實來自vehicle_attitude，rate另外複製最新vehicle_angular_velocity，不能拿packet戳當gyro acquisition。ULog對同filterreference RMS .154539→.105009（改善32.05%）支持物理改善，但posthoc分析不翻原驗收。下一批需預先分清physical／filter-domain／receipt-domain，處理殘留姿態與terminal feedback。raw、metrics、圖、integral_diagnosis及receipt_timing_diagnosis在同batch`smooth/nonlinear`；程式diff為`current_implementation.diff`，全部production/scorer保持。


### 姿態回授、濾波與命令保持：來源模型形成可用的下層候選

2026-11-30接續固定`.4rad/1.3s`轉姿，共新增5次PX4 native、各5.004s，原MJB／參數／停止界不變。控制只讀PX4 telemetry；沒有使用RL policy、teacher／checkpoint或GT設計輸入。空中初始化fixture與單一reference family都保持原限定，未執行本段contact／separation／recovery。

姿態回授用canonical `(q_est^-1 q_ref)` 的`2imag`，乘實際readback roll/pitch6、yaw2.8，按ATTITUDE_QUATERNION的attitude publication比較reference。來源SimulatorMavlink將HIL_SENSOR clock設為PX4 monotonic，因此這個本地profile可對齊發布時鐘；不將它推廣成跨機age proof，也不用packet中的rates外推姿態。nominal inverse的filter/I只跟已知reference，沒有把量測差分或actual I塞入控制。

單加feedback將motion angle RMS從.777934降到.448410deg，但filter-rate惡化且tailtiltRMS.212089>.2，仍NO_GO。尾端真pitch均值.200317deg、估測.000125deg；同source時間的bias−.200011deg，publication−sample為0，不能用調時間消除此bias。

原碼VehicleAngularVelocity先以F40二階filter原地改data，再差分並過20Hz AlphaFilter（alpha=.3345111707）。ULog Dgyro對`LPF20(diff(F40(actual)))`殘差約.022rad/s²，對直接raw差分約1.7，支持這條鏈。Reference-only逆模型改為`omega_cmd=F40(omega_ref)+(J/G*(alpha_ref+tau*jerk_ref)+D*D20_ref−I_nom)/P`，保持來源nonlinear I更新。但filter-only反而退化，因為先前省略filter的相位提前部分抵消了未補的命令採用延遲。

Attitude run六個共同ULog時點、filter_lead九點：用前一4ms command、實際filtered rate/Dgyro及扣回本拍更新的I重建torque，殘差≤2.22e−9 normalized；用當前command差至約.005。MAVLink setpoint同tick發布不代表rate loop同tick採用。由此固定一拍已知reference預覽（不掃時間），才使同模型控制改善。

| 方案 | motion angle RMS deg | filter-domain rate RMS rad/s | tail tilt RMS deg | 預登記判定 |
|---|---:|---:|---:|---|
| 原nonlinear nominal inverse | .777934 | .090252 | .712571 | 原receipt／physical雙改善FAIL保留 |
| 加quaternion P | .448410 | .114380 | .212089 | FAIL |
| 再納入F40／D20，無preview | .619909 | .145074 | .182938 | FAIL |
| 加固定4ms reference preview，250Hz送出 | .248375 | .054430 | .198804 | 限定PASS／保留 |
| 直接降為50Hz、每20ms只取首命令 | 1.062162 | .243422 | .210941 | FAIL |
| 50Hz發送未來5個nominal4ms命令的均值 | .241910 | .049919 | .196637 | 限定PASS／保留 |

Motion窗1–2.8s、450個physicsframe／180個ULog sample；tail4–5s／250frame。不是所有列共用同一retention gate：每次registration先記具體假設與比較；50Hz兩候選嚴格用相同判定，相對250Hz best兩RMS不可惡化>20%、tail≤.2、原完整bounds與20ms實際send。舊receipt-domain FAIL未事後改成filter-domain PASS。

50Hz均值是既知nominal命令在20ms常值空間的離散最小平方投影，不是未來量測或真實非線性PID的精確反解。每次send只在copy預算四個未來reference步，livefilter/I每真4ms進一次，當前attitude correction最後加入。251send／1000held明確記錄；只讀review重算1251computed和全部projection逐值相同、live state未受forecast改動。249個ULog setpoint精確匹配，另外2筆log未取樣不等於丟包。

Best50Hz峰速.906445m/s、rate request norm5.065921rad/s、0保存motor-bound saturation與ULog dropout。tail最大tilt.285760deg、尾速.100319m/s；RMS通過不是逐點≤.2deg、穩健保持或水平制動。兩最佳候選距tail門檻都很近，尚無獨立入口資格。

同批`terminal_c4/current_demand`重用兩保存曲線，0新solve／physics。持續的nominal reference prefix從.88s開始，C4末段request峰4.578468/5.609919rad/s，tail command有限跳變2.161162/3.221822。完整3D、actual PX4 I/filter與adoption仍未知。原MINCO alpha接縫跳變要求impulse；新的one-sided regular取樣排除了impulse，所以其3.0356/5.6286不能當有限continuous需求或合格證明。C4原family/admission FAIL不改。

程式／配置／原件在`.agents/runs/n1_long_fc1_px4_response_01/`，研究實作`bench.py`、分析`analyze.py`、累積`current_implementation.diff`、best `smooth/sender50_mean/`及比較圖。5次新launch總435.603wall；所有來源執行前後一致。Shared first_flight由owner更新至b302df，但Aircraft AST與原f250bb相同，本段新freeze後才跑，沒有重飛不受影響舊證據。Onboard已有實際ODOMETRY/time proof/RateHandover/50Hz CTBR；任意terminal、完整history與contact authority尚缺，下一步在私有research組合actual-state路徑，不改共享接口去掩蓋缺項。


### 實際 ODOMETRY、完整三軸逆模型與帶速制動

2026-11-30本段新增4次Native：首趟座標描述有誤而主動中止，之後2次局部進場對照、1次實際帶速重規劃均有界完成。共345.027wall。所有新增功能只在`n1_long_fc1_px4_response_01/bench.py`、`state_path.py`、`terminal_c4.py`與`analyze.py`，沒有改production/shared接口、firmware、scorer或RL；不是RL checkpoint/teacher的Non-RL複製。

完整模型使用body-fixed FLU慣量J，保留Jxz=−4.832242025e−6kgm²，以及由原allocator來源推得G≈diag(.085841877,.085841879,.079461)Nm。CA_METHOD=2的multirotor實際選SequentialDesaturation，roll/pitch共用正規化尺度，yaw不同。名義torque為`J alpha + omega × J omega`，馬達目標加`tau_motor × torque_dot`；torque_dot保留body分量交叉項。三軸reference使用F40/D20及原nonlinear I；yaw另有2Hz torque AlphaFilter，alpha=.047859787，必須先逆該輸出filter。沒有讀取實際firmware I或真實actuator state充作控制狀態。RP+collective與加入yaw後的nominal motor界都檢查；實際回授及量化仍由Native驗證。

使用真正MAVLink ODOMETRY→原Onboard Telemetry/VehicleState→私有軸轉換，source acquisition、epoch、reset與未知covariance保持。PX4估測高度原點不等於sensor產生器的世界原點；首趟固定平移的frame宣稱不成立，1.752s/437frames後Agent主動停止，原FAIL保存。修正為零平移的PX4 local NWU；局部waypoint相對當趟取得p/v設定。離線只比較相對release位移，不將truth offset餵回控制，也不稱已取得physical target registration。

首組新路徑為0.65/0.15/0.08m局部進場及制動，3.2s動作、最後1s保持。全3D姿態由thrust frame的Taylor derivatives直接算body omega/alpha/jerk，沒有跨接縫差分或差分量測。平移使用既有6/4力回授，quaternion P乘實際讀回gain；50Hz命令是5個已知4ms nominal命令均值加當前feedback。完整模型history從支撐期開始，每4ms只更新一次。

| local_frame指標 | Rate feedforward | Full model inverse |
|---|---:|---:|
| 動作完整3D姿態RMS | .619904deg | .244719deg |
| 全5s位置RMS | 11.434mm | 10.456mm |
| 動作窗位置RMS | 11.816mm | 9.677mm |
| 尾1s最大位置誤差 | 12.228mm | 13.243mm |
| 尾1s最大速度 | .008241m/s | .007106m/s |
| 尾1s最大tilt | .417910deg | .127156deg |

兩趟path/原body bounds皆PASS，但嚴格配對retention仍FAIL：878參數只有CAL_BARO1_OFF不同，baseline −.046875Pa、inverse0。來源是啟動1s後的relative barometer calibration。ULog兩趟vehicle_air_data全438/448筆都選baro0(device6620172)，baro height融合全關、release後range height開；仍不能排除secondary voter/status與param notification的間接效應，因此不為舊gate加例外。數值改善可報告，尚非全部參數一致的正式改善證明。

帶速採用診斷使用這趟真實取得的p/v，在約.54m/s時選`p + v × (lead + .5T)`制動終點。C4兩段曲線即使p/v/a/j/snap連續，角jerk可跳；中間接縫的yaw逆模型命令理想跳變約−31.895rad/s。兩個4ms完整模型需求峰33.449/31.651，超6rad/s；24ms保留parent只能使採用第一個20ms命令完全相同，不能修後續尖峰。兩候選NO_GO，沒有為它們啟動Native。原1ns取樣將snap自然演進誤判為C4殘差；精確單側係數補查≤4.5e−16，原記錄及rate/time失敗保持。

新C5構造是3個等長septic，共24係數；6個head、6個tail、兩接縫各6條件，位置至五階導數連續，無中間waypoint或自由參數搜尋。保持同取得狀態、同1.2s與同24ms parent interval，名義rate request峰降至1.199507rad/s、tilt8.662deg，首命令exact。完整scalar檢查159.086ms仍FAIL；批次計算polynomial/rotation/rigid-body/線性filter，I保持逐拍原律，將相同檢查降至8.801ms。321拍命令最大差1.23e−14rad/s、末模型狀態同。時窗包括構造、名義需求、接縫及gates；獨立parity assertions屬事後軟體驗證，不是runtime工作。這仍不是含scene/source/authority的完整N1-B query資格。

最後`state_path/live_brake`在新Native當趟release+2.004s取得moving state，17.855ms生成並檢查C5制動，release+2.064s實際採用、2.088s離開parent；模型history保留，當前取得狀態下首rate/collective命令差皆0。5.004s/1251frames、251send/1000held、來源固定、無飽和/dropout/contact。峰speed .550044m/s、tilt9.125278deg、request1.255591rad/s。按實際ADOPT後的reference評分，全段位置RMS12.977mm，尾1s最大位置21.414mm、速度.013541m/s、tilt.212881deg，私有local path/hold及實際採用gates皆PASS。保持是4ms取樣、251點覆蓋4–5s，不是所有100µs物理步的獨立continuous hold證書。

保留：full3D reference inverse、C5帶速制動與批次需求檢查作私有研究候選；原23deg波形best50Hz仍保留自己的範圍。否決：C4帶速制動的實際需求界、原嚴格878參數配對，以及兩個離線序列化/array-bool失敗（均已修正且各自記帳）。仍需證據：獨立起點／擾動、較大轉姿、正常Onboard入口與target/frame/predecessor/actuator history、真正terminal採用和接觸、分離、恢復。正式G0 noncontact authority、舊C4 terminal family FAIL與canonical完整任務缺口保持，Goal ACTIVE。

重現入口沿用`analyze.py --batch-dir .../state_path/local_frame`或`.../state_path/live_brake`；圖與metrics在相同目錄。每趟原始wire MAVLink、frames/commands、ULog、完整readback、executed sources與replan events都在其`path_*`目錄。離線brake保存於`state_path/brake_audit/`，scalar/vector及失敗帳各有registration/budget；舊label不得重用。`current_implementation.diff`保存bench累積差異與新state_path實作；本地研究文件與原件不代表Git發布。


### 末端動量、數值感測與原生步進接線

2026-11-30後段以actual PX4 ODOMETRY重新規劃完整轉姿／40ms對齊／回正／制動／1s保持。末端normal、downslope速度和27.498deg姿態固定；以進場動量求轉姿時間及末端thrust，位置先由積分產生，因此這是虛擬平面運動，還未滿足固定實體目標的位置約束。C5 acceleration transition避免yaw inverse的高階接縫需求；現可用進場為上坡[1,0,.520513]m desired offset，約.92m/s，在1.904s取得實際state，60ms後採用並保留24ms parent。完整nominal return採用前一起檢查，首50Hz命令等值、history無reset、私有query約24ms；不冒稱scene/authority完整N1-B通過。

原range producer向世界下方射線，卻宣稱bodydown mounting；PX4再乘cos，27.5deg時保存pose的高度低估可達226.246mm。私有bodyray修正經1251保存pose核對slant×cos與vertical差≤2.22e−16，wire仍1cm量化。原flow右端4ms矩形積分另造成+2ms有效中心偏移；僅deterministic pixel/gyro改梯形積分，原noise draws、quality、20ms封包及時間戳不變，解析兩packet誤差<1e−14。GT只用於sensor generation與離線評分。

|同虛擬末端任務|末端位置mm／姿態deg|全段位置RMS mm|尾1s最大位置mm|acquired z誤差峰mm|原hold|
|---|---:|---:|---:|---:|---|
|原vertical range|14.505／.710684|68.859|139.096|135.286|FAIL|
|bodydown ray|10.245／.190334|36.673|73.250|73.969|FAIL|
|再加trapezoid flow|8.331／.252277|22.111|42.547|43.383|FAIL|
|再改EKF prediction4ms|6.845／.382261|27.118|55.562|60.206|FAIL|

四趟terminal kinematics均PASS，但位置保持原30mm界全部FAIL。這些是不同sensor/estimator配置的閉環機制對照，不是同完整firmware初態的反事實。前兩sensor改進的878readbacks相同；4ms候選只有EKF2_PREDICT_US及衍生_HASH_CHECK不同，原equal gate不增例外。所有模型3522colliders／142g／100µs／40msmotor、binary、停止界保持。

中途flow_integral另有1次pre-release FAIL，4.939wall、t=.5573，7076contacts造成MuJoCo stack overflow。根因是共享Runtime新選batch API，繼承的Aircraft.batch繞過Bench逐native支撐與contact observer。私有Bench override現逐步調base.batch(1)並執行原observer；160steps總.016s的舊single對新Runtime dispatch完整integrationstate exact，注入第二步contact立即stop。沒有增加stack或改model。之後flow_integral_dispatch完整88.736wall，cadence89.211wall；raw及失敗分母都保存。

1.9–2.8s各45個packet顯示trapezoid使flowgyro對真中點RMS .040359→.007117rad/s，raw LOS近似誤差.003218→.001508；PX4gyro_bias加入後LOS仍.003385。aid戳早4ms，但實際fuse距packet中心±2ms，不能擅自補timestamp。4ms候選的refgyro端點RMS下降，flow−refgyro差僅.124641→.118692，bias .003068→.003075不降且hold惡化，因此否決該candidate並撤除currentbench專用override。尚不能將全部漂移歸因prediction interval，也不靠改gain/門檻製造成功。

證據在同run根目錄`state_path/terminal_primitive/{native,body_range,flow_integral,flow_integral_dispatch,ekf_cadence}`，各有原件／executed sources／registration/budget；`ekf_cadence/fusion_comparison.json`、各`metrics.json`、`terminal_timeline.png`及`estimator_timeline.png`是派生分析。重現用既有`analyze.py --batch-dir <batch>`；timing函數在同檔，原始wire/ULog保持。當前保留bodyray+trapezoid及逐步observer修復，否決EKF4ms；末端固定目標約束、真正常導航同場景capture、實際contact/分離/恢復均待驗。共享scene mapper與actuator journal已實作但各自證據不構成同一正常入口，不嫁接flat state與native scene。


### 固定實體目標：局部 C5 與尾段時間分配（2026-12-01）

這次接回原 registered target，重用 nominal5.34／near6.32 的合法 saved estimated contexts，未讀 future trace，也未把虛擬板面移到候選終點。先前固定endpoint p/v/normal、只釋放總T與terminal thrust的三段C5局部解雖request5.32744通，speed.944427>.8075，且比alignment早.302s穿越板，hull−3.945mm／edge−139.168mm／接觸姿態29.125deg／tangent1.01224；原七項dense、scene及tracking FAIL保留。這只否決該次局部解。原registration的「unchanged alignment tail」及圖「time preserved」誤標；實際固定endpoint p/v/orientation與alignment時長，總T／加速度改變。原件未改，此處更正。

回到已保住幾何的C4 bulk，首、中、尾以局部C5 collar連接。near原parent在6.345結束，departure6.344不後移；保留24msparent。三段各等分的collar會放大位置五階導數，經40ms motor lead及2Hz yaw逆濾波產生命令尖峰。首段由120→320ms後需求17.028→4.126，尾段則80/120/240ms為7.492/8.565/8.375，不能推論越長越好。40ms尾構造因原1e−7導數殘差門檻拒收（未留collar index，不能確證發生段）；60ms尾構造有效但需求10.130，yaw約−8.760。失敗與未跑nominal分母保留。

固定head320／inner120／tail240ms，僅以2個自由度選尾段三septic的時間比例，每段≥15%。仍固定tail外界p至五階、endpoint、板面及總時長；內部形狀會改，並非純時間重參數化。一次DE solver seed2701、4iter／50unique evaluations／3.515wall，選[.646131415,.191781580,.162087005]。solver結果不作驗收；以下由原獨立dense／scene／full3D model再查。

| 離線對照 | near需求峰 rad/s | nominal需求峰 rad/s |
|---|---:|---:|
| 原C4完整三軸需求 |13.569107|4.583174|
| 同head320/inner120/tail240、尾等分 |8.374646|未另構造|
| 尾分時候選，near調參後凍結驗nominal |5.613538|4.584435|
| 4ms時鐘偏移0/1/2/3ms的最大值 |5.614998|4.584435|

候選兩例原geometry、tracking、scene、舊tracker continuity皆通；首50Hz rate/collective差0，near motor margin.250208。精確knots、endpoint、codec及C5導數條件通。原FORWARD_POLICY_FAMILY_MISMATCH仍FAIL；沒有family白名單、Native、PX4當趟採用、qualified contact或恢復新增證據。兩例同族development，非heldout。phase檢查從相同reference起點零名義history重新積分4ms模型，並非真實firmware不同相位飛行或連續時間證書。

實作僅private state_path.c5_pieces新增可選fractions，default=None與原archived版本兩組coeff/residual逐值相同；terminal_c5沿用harness，新增分開collar寬度、tail分時搜尋及sampling_diagnosis。固定target optimizer的normal改明確copy以免輸入原地污染；未重跑已有效的負結果。

原件在同run的terminal_c5/{fixed_target_thrust,collars_split_240_120_240,collars_split_320_120_040,collars_split_320_120_060,tail_timing,tail_timing_nominal}。最後兩批保留executed_state_path與executed_terminal_c5、registration/budget、reference、dense/fullmodel JSON及NPZ；tail_timing另有default_parity.json、sampling_diagnosis.json和tail_timing_comparison.png。

保留局部collar及尾分時作離線候選；否決上述具體超限候選，不推論全族／物理無解。下一步需以實際PX4當趟state、已知target/frame與同趟parent/history生成並採用，以及完整回正／制動／接觸後驗證。現行正式family只接受C3 MINCO，C5不能假冒該身份；正式family/interface/authority變更須具體review，獨立私有研究繼續。


### 光流 bias 異常值暫停的閉環辨識（2026-12-01）

原bodyrange＋trapezoid下，PX4 gyro0 single-sample FIFO先前/本拍平均，再由VehicleIMU積分；flow物理gyro則直接積分，動態差不等於真正sensor bias。原`.99/.01`更新將差值截為±.1rad/s後仍加入bias。隔離PX4研究worktree只把超界該軸更新暫停，保留原係數與界；原乾淨binary及Runtime.source/etc不變，private bench顯式選hash鎖定新executable。未改shared verifier，也沒有真機或發布。新binary `49850cf536b87930cf06fb4aeedbfc90899c8ac55d6ce002809cccbc5d8b3785`；source/patch及binary於run後三項hash重驗均符合registration，Python sources_unchanged欄不涵蓋firmware本身。

`state_path/terminal_primitive/gyro_bias_freeze`唯一新Native90.359wall／5.004s／1251frames、878readbacks與flow_integral_dispatch全部相同、無飽和/dropout、正常退出。原虛擬末端姿態.098628deg／位置8.677mm PASS；RMS21.754mm，尾1s位置41.162mm仍超原30mm，hold FAIL（baseline42.547mm）。acquiredz41.355mm（baseline43.383）。實際1136筆三軸bias遞推float32重建逐值相同；45筆動態窗口freeze20筆，biasRMS.003068→.001106、以保存floor幾何獨立計算compLOS RMS.003439→.001705下降50.4%。它修正了具體bias效應，但不足以解釋／修復主要剩餘高度誤差。保留機制結果，未promote為保持修復；不混稱完整同初態反事實。

候選有明確限制：持續真正bias> .1rad/s不會學習。實際函數body＋Vector3f編譯檢查小bias收斂、異常逐軸freeze、回復後按.99^1000收斂與大bias不學；初始測試任意4e−6norm界比解析decay略小，修成與解析解1e−8一致，程式與原驗收門檻均未放寬。build初次缺gz payload後唯讀重用現有依賴，無新下載。資料／patch／build receipt與所有失敗留在上述batch；research worktree `/home/shiuhou/.codex/worktrees/rm27-flow-bias-freeze/PX4-Autopilot`，HEAD d6f12ad、未commit。

下一個診斷焦點是range/flow的高度融合。原range不含獨立noise，僅1cm量化；但實際range R=.087–.106m²，getRngVar包含Pzz(.068–.088)＋noise²＋sfe²range²，不能只把它當.1m感測noise或盲調參。需查明state covariance加入R與Hagl聯合更新的數學及來源意圖，尚未認定上游bug。


### 回正時間、脈衝與姿態路徑的共同限制（2026-12-01）

在PX4 actual-ODOMETRY／bodyray＋trapezoid／range_joint_variance研究鏈，側向27.498deg虛擬末端的.36s回正名義request5.910rad/s，約.091rad/s姿態回授耗盡6rad/s界。前段turn已留下約1deg超調；平移修正反而減少該回授，估測差約.1deg，馬達無飽和。只加長回正降低角需求，卻增加沿原加速度方向的脈衝：.40s名義速度.994m/s；.372/.368的Native各在.952259/.950032m/s觸原.95界。這些失敗不證明恢復不可能。

把回正與制動共同構造：以當次進場方向定義的負downslope作小制動加速度，並允許兩段quintic acceleration非等分（導數接縫係數按(h1/h2)^d縮放），保持位置至五階連續。固定原terminal條件與1.2s停止段，90個離線候選選T=.467557s、braking=.819389m/s²、firstfraction=.285080；側向Native末端及原一秒保持全通，tail26.995mm/.042287m_s/1.400868deg。名義/actual history、參數與原停止界均保存；同完整初態反事實尚未建立。

凍結此方法的斜向query1.82 preflight仍失敗：名義turn22.491rad/s且yaw22.459，motor nominal margin仍正。這提示姿態參考與yaw逆動態是另一個方向相關限制，不能靠回正成功略過。查原姿態構造、yaw torque低通與完整耦合需求後再決定改法。證據：同run range_validation/return_comparison.json、feedback_diagnosis.json、lateral_return_shape與diagonal_shape_frozen。所有結果只屬局部非接觸、同族development，沒有新接觸或全任務成功。


### 斜向 yaw 需求：逆濾波放大與固定終態的限制（2026-12-01）

凍結側向成功方法後，斜向reference peak yaw request22.459367rad/s可拆為filtered rate−.390633、rigid torque/P−2.815677、motor lead/P+3.238771、yaw LPF inverse+22.263883與integral+.163023。2Hz離散alpha≈.0478598，差分逆增益19.8944；LPF項中rigid-target差分5.765515、motor-lead差分16.498368。逐拍／batch一致與獨立解析fixture未找到符號或導數錯誤。這是reference-only需求診斷，不是實際馬達飽和或物理不可行證據。

固定world-X構造改成minimum-tilt/Hopf會使這個27.498deg斜向完整terminal attitude變3.42611deg（繞bodyZ）；法向相同不等於原任務姿態相同。因此本輪保留完整終態。5個turn分時最小turn15.324829rad/s、return仍約17.7；部分yaw逆濾波weights .1/.2/.3也全超6（turn7.061399/7.371131/7.699277）。最後以每phase δ=256s⁴(1−s)⁴[a+b(2s−1)]作內部body-Z旋轉，邊界δ至三階0，保留fullR/ω/α/jerk；144eval DE最佳16.082474，60eval SLSQP最佳16.066665，仍FAIL。只否決這些具體basis/搜索，不證明所有姿態路徑不可行。

無效runtime選項與optimizer已撤，保留原fullinverse／heading與側向coupled return；全部0Native。原始證據在同run的state_path/terminal_primitive/range_validation/{diagonal_yaw_diagnosis,diagonal_turn_shape,diagonal_yaw_regularized,diagonal_spin,diagonal_spin_refine}。refine保存完整executed sources；可用其default DE相容重現coarse，但不是coarse當時的源碼副本。

### 從較早query重建固定目標末端，與採用當拍替換的區別（2026-12-01）

原nominal5.34/near6.32 saved-context替換不能證明較早query可生成。新fresh_terminal_query.py只讀5.28/6.28前綴，從當前descriptors及對應MOVING父參考的原arrival hint生成C3→freshC4→凍結C5collars；不讀後採用係數或未來觀測。nominal hint5.08有效至5.28，near hint5.48過期，不刷新為其他未採用query。名義lead60ms、near normal-coast策略lead40ms由當拍邏輯導出，predicted observation與activation同時交給preview/dense/tracking/continuity。保持widths[.32,.12,.24]與tailfractions[.646131415,.191781580,.162087005]、24ms父前綴。

兩例C5名義4ms request峰4.584435/5.613538rad/s，原物理screen、tracking、terminal scene與continuity通，family mismatch維持FAIL；首50Hz nominal rate/collective差0。near fresh C4仍13.569107rad/s FAIL。C3平滑側採樣未包括低階接縫的impulse，因此它的有限峰值不足以證明完整inverse可執行。這也提醒不能只由圖上最大值排名方法。

獨立review補出query→apply的父參考scene缺項，兩例0新構造補驗皆PASS，分存lead_scene.json；原結果不覆寫。near離開父參考6.344，父有效域到6.345，只餘1ms，不能隨意增加prefix。新構造identity明示FRESH_QUERY，不修改歷史SAVED。全部使用歷史legacy estimator前綴和reference-only PX4名義模型，非actual-PX4 history重建，沒有接觸／派送authority或完整30ms資格。產物在同run terminal_c5/fresh_query/{nominal,near}，包括reference、完整result、demand.npz、comparison.png、executed source。兩context共9.042wall，補parent scene8.266wall；0新physics。保留作下一步當趟接線基礎。

### 同場景 PX4 進場：地形、光流與高度來源不能混為一個量（2026-12-01）

`n1_long_fc1_px4_response_01/state_path/fixed_target_*`把local prefix移到距固定板可達的明示支撐點[10.65,0,1.195661]，維持原.5m水平位移／3.2s path、25deg/.95m_s/6rad_s與2m/.5m envelope。最早失敗不是控制器沒有推力，而是range-height把台面變化當高度：地面−.31m、台頂+.199m，垂直與bodyray跨邊時刻不同，slant近似差最大.476528m，query z估測偏−.518337m；控制器依錯誤高度爬升，在+2.972s觸原+.5m界。原FAIL、742raw frames與saved-pose ray診斷保留。

分開height與terrain：baro為高度reference，conditional range在本試驗實際只融合terrain（baro_hgt1/rng_hgt0/rng_terrain1），flow仍需要range推算尺度。RNG_CTRL=0連terrain啟動也會關閉，先前提案在Native前撤回，不能當作「僅停range height」方法。實際用BARO_CTRL1/HGT_REF0/RNG_CTRL1/HMAX1；原baro noise3.5m使尾位置196.061mm FAIL。數值pressure原sigma.002hPa約為.016651m，匹配BARO_NOISE=.02m、量測生成完全相同後，原10local gates全通，尾24.414mm。

但原flow用world-vertical ray/cos tilt，range用bodyray，在台邊並不看同一表面。修正數值central-pinhole深度為bodyray並保留原噪聲draws／clock／trapezoid，尾誤差降7.581mm、RMS6.456mm，原10gates仍全通。兩趟全部readbacks相同、初始化狀態不同，支持私有模型修正的機制與局部能力，非同完整初態反事實或真相機資格。4解析wire fixtures包括初始與packet邊界無效端點：梯形同時含兩端點，quality必跨packet保留previous_valid；此錯在Native前修正。不能用「當前sample有效」代表整個積分區間有效。

新shadow從同趟ODOMETRY、已發motor prefix和完整parent生成固定板C3/C4/凍結C5。固定R=I只屬同向synthetic fixture，平移由宣告support減release source-time position一次校準；沒有yaw fit／runtime aircraft truth／後驗校正。不能把world-X完整姿態構造當成yaw-covariant。activation為command一階模型，非直接讀實際motor state；原source與epoch保留，unknown channel timestamps／authority仍unknown。

固定query+2.304s的C5 request約4.76469rad/s、scene與其他物理項通，但原tracking gate未通。matched-baro與centralflow的slope used為20.851→5.734mm、原available4.453mm；normal12.297→4.177mm、原available5mm。Source→apply預測72/76ms包括12/16ms age，時序沒有算錯；預測稍減deficit，非造成FAIL。central source的x residual7.709mm＝實際tracking.369mm＋估測偏7.340mm，沿板physical−1.408mm＋estimate7.854mm。不能靠提高position gain追逐估測偏差，或把normal項超標一概稱高度問題。

原PX4時序：MAVLink receiver用接收時鐘，flow終點到EKF中點再扣半個EKF步長；本趟flow aid sample比endpoint早14ms。range/flow在延遲fusion域，aid發布晚於sample約152–158ms；flow用filtered terrain且同次EKF先flow後range。packet distance是endpoint、只在獨立range缺失超1s時fallback；改成區間平均不能解這次問題。range HAGL在台邊sample+1.65/+1.69/+1.73s的預測lag約79.6/48.9/12.7mm，全部range/flow融合無reject。原R約.0125m²，而數值range只有1cm量化；因此下一個有限對照是RNG_NOISE=.01m（官方下限、高於量化sigma2.89mm）與SFE0，不改sensor、terrain process、controller或門檻。這是模擬模型匹配，不是硬體noise建議，結果由後續原gates判斷。

重現材料：RUN的bench.py／fixed_target_shadow.py／analyze.py；四趟`state_path/fixed_target_comparison.json/png`保存原參數差、ULog flags、source-time誤差分解及原輸入hash，0physics。Family mismatch保持FAIL，shadow是離線預測／legacy5ms surrogate＋4ms nominal inverse，非actual PX4 terminal adoption或qualified contact。完整任務仍未完成。

測距噪聲對照已完成：1Native91.130wall、1251frames，原10local gates全通，RMS4.885mm、tail8.773mm/.021091m_s/.596398deg；tail位置較central7.581mm略退但原30mm界仍通。相同query shadow的slope used2.798mm、normal3.329mm都通原界，C5request4.764706rad/s；family仍FAIL、未派送。range lag21.7/11.8/−.27mm、flags仍baro1/rnghgt0/rngterrain1/flow1，兩readback改動符合預登記。保留私有數值模型匹配，不外推硬體。

一次相同前綴的offline cost profile與原六組完整數值結果逐值相同：4.435wall含profiler，主要cold scene setup約1.4s以上；C4構造31.906ms包含1282逐點scalar/codec研究驗證，C5構造15.922ms。三dense28.575ms／三demand84.241ms／五scene17.982ms並非single-query計時。接線時應常駐不變geometry與連續nominal history，分清representation研究測試和每query物理殘差／密集screen，但全部正式source/scene/authority與30ms gates仍須驗；不能刪門檻換取時間。證據在state_path/fixed_target_range_noise/diagnosis.json及fixed_target_runtime_profile/{cost.prof,cost_summary.json}。


### 單一C5 query：時間分支與名義控制歷史（2026-12-01）

同場景range_noise前綴tracking已通，但離線三候選的冷啟動成本不是runtime。新singlequery分離representation研究回歸，保留每次構造殘差／接縫與原dense、scene、source/history、完整inverse／motor／首命令檢查。20個相同exposed query全部30ms FAIL；最新pre-scene26.692–27.944ms，candidate scene被共同deadline截斷，不能把約30.09ms稱為完成query成本，也不是完整N1-B qualification。

第一個free state的source timestamp在release前4ms。PathReference在起點前線性回溯，通用polynomial卻夾起點；兩種表示的值域語義不能因採用相同係數就視為相同。ReferencePath用明示predecessor保留這個歷史，缺ancestry拒收；端點後保持constant acceleration，不轉成零速hover。修復後575個實際commands request差≤1.28647e−14rad/s、force≤4.44089e−16N；beforequery4584steps、今拍reference now+4ms只推進一次。command-derived motor activation、continuous reference-only inverse與真firmware內部狀態仍是三種不同證據。

DeferredReference mixed-grid先算整個child再覆寫parent，深C5有12個motion pieces，造成無用評估。改為每分支僅處理所屬時間，保留<=departure規則；獨立舊sampler及scalar、exact/nextafter knots、亂序／重複、空grid和tail核對通，C5局部12次median1.879→.906ms，C3無改善。批次inverse將三軸非線性I遞推改scalar算術，保留先輸出後限幅；非零history、attenuation、empty、single、實際正負clamp皆通。完整forecast7組陣列與cross逐值相同，194項相關測試PASS。兩者有局部效率收益，兩批8query仍全超時；未宣稱整體改善或新控制能力。

query保存原30ms拒收且無dispatch。若後續接formal C5，不能只擴family whitelist：其forward_axis=None是現codec表示約束，真axis在construction_receipt；須明確驗證其來源及幾何語義，仍報原+.010/.001 shape與各物理gate，不偽裝成C3。來源／當拍state／parent／actuator history與authority須在apply重核。下一步以現版本profile決定收益，不沿用舊profile猜測或削減幾何采樣。原始資料：n1_long_fc1_px4_response_01/state_path/fixed_target_single_query*、共用fixed_target_query_timing.json/png；最新來源原樣保存，早期七份恢復源碼以source_recovery.json記錄事後hash驗證身份。


## 2026-12-02：碰前推力建立比碰後補救更早介入（M1受控實驗）

本段是新的Native物理證據，前文歷史研究及負結果不變。left原首觸6.8009s、5.6ms後hull禁碰，原排程6.83s才恢復；40ms馬達延遲使事後處理來不及影響最早禁碰。原RECOVERY_DEADLINE還受永久secondary latch限制，不能單憑此判定無法回正。

在同模型、同實際命令前綴與保存末端參考下，只在APPROACH用reference時鐘提前40ms、20ms smoothstep沿板法向加1.5m/s²，原force/rate/motor bounds與6.83恢復不變。實際6.78開始；首觸點法向速度降低13.5%，接觸法向力積分降低22.5%，無hull禁碰。修正後同exposed案例兩次原local joint_success通過：separation7.135、legacy1s完成8.540、4cm continuation與2s保持完成12.095，final2.584mm。這仍是recorded prefix→preplanned reference estimated closed loop，不是online導航、跨起點robustness、PX4或實機資格。

研究wrapper第一次使用instance closure，使continuation複製tracker時誤用live instance；保留兩筆原軟體失敗。改unbound class dispatch並測deepcopy隔離後，修正前後至9.03物理前綴逐值同；只有受影響後段補驗。此例說明控制器probe須有獨立activation/rate history，不能讓外層instrumentation破壞原continuity測試。

保持角速度餘量僅.00675rad/s，模型墊／殼突出量小，單fixture成功不構成接觸可行域。下一研究價值是將碰前致動要求回饋末端規劃並測時序／估測偏差，不能直接把40ms常數當通用策略。完整配置、五次分母、原始資料與命令見[本輪紀錄](../../.agents/runs/m1_left_contact_recovery_01/README.md)；唯一進度仍在活動PLAN §0。


## 2026-12-02：M2 禁碰部位與碰撞近似查核

原scorer按body／contact-patch身份拒收，不代表實物損傷。147/230與後方合法接觸條同屬rk3576_body底部橫條；patch由最低平面自動抽取並擠出50µm。接觸附近proxy147截面角比原CAD左界外伸.327907mm，至原表面最近.162844mm且在外側，獨立幾何計算核實；實際MJB/OBJ誤差僅2.97e−9m。這是已確認局部額外覆蓋，不是本趟真實無碰的反事實證明，亦非230全體量測。優先檢查幾何可信度，不先放寬禁碰或用controller補償未驗證proxy邊界。原始FAIL、未校準接觸模型和V3的profile邊界保持。

完整標註與載荷：`../../.agents/runs/m2_state_conditioned_entry_01/geometry_review/README.md`；無新物理步。

## 2026-12-03：M2適用範圍與事件分支的局部避免

絕對導航速度請求與速度cap須區分。request.50當趟末端vx.469009m/s的baseline/candidate皆完整
接觸恢復續飛；候選6.415才生效，首觸已在6.4135，不能將首觸成功歸功於「碰前」補償。
未調參的request.52及中等斜向四趟全部未接觸、完成原無接觸退出；保留0/4完整任務外推結果。

事後追加request.48的實際末端vx.308761、vz−.047705，非新的高速入口。兩版補償前1356列
state/estimate/commands/motors逐值同，6.78介入後candidate改變載荷：首觸後相同10ms法向
衝量.016125→.012019N·s，峰力4.166→3.594N；首觸點法向速度反而略高。原filtered accel
對固定hover殘差峰1.131→.929g，未改1g事件規則；baseline事件送達6.8188後因既有未支援
guard停止，candidate原件無impact包，完整分離／恢復／4cm目標／2.005s保持通過。固定再跑
一次2419列逐值同，final2.583mm。局部保留候選，但「避免觸發」與「能處理事件」是兩種能力；
不能用guard停止證明物理不可恢復，也不能用未校準閾值的小margin外推硬體。

導航父參考時間與查詢wall budget也須同時保留：下一拍fresh retry不增加同拍30ms預算；
最後普通query先檢查BRAKE並保留派送餘量，可避免繼續試接觸直到無航跡可用。新凍結四趟
確認的是原退出流程，非接觸成功。M2結案為局部改善可重現與明確適用限制，未自動啟動M3。
來源：`../../.agents/runs/m2_state_conditioned_entry_01/README.md`及各批完整分母；歷史結果不變。

## 2026-12-05：M4 共用接觸出口方案（PROPOSED，未實施／未批准）

私有PX4試驗已證明當趟規劃、合格首觸、分離與1秒恢復保持能連續完成；它仍沒有共用接觸
authority。現行 `rm27_exchange/handover.py` 的 live profile 明定 `NONCONTACT_DEVELOPMENT_ONLY`，
`NonRLHandoverGate` 管 reference 與直接馬達 allocator；不能把現有租約改標為接觸／PX4控制。
這是 M4 剩餘的正式接口工作，與增加私有試驗不同。使用者及 SPEC 要求重大共用接口變更先審查。

建議批准的實作範圍是**新增、明示、僅限本機仿真的接觸接管 profile**：

1. Receiver 預先註冊 `CONTACT_RECOVERY_SIMULATION_ONLY` 新scope；使用獨立identity及明示
   `trusted=False`。舊NONCONTACT profile、歷史驗收與硬體接口不改；舊租約絕不能驅動接觸。
2. 沿用 `HandoverProtocol` 的 REQUEST／ACCEPT／ACK／expiry／epoch revocation；新增獨立
   contact reference ownership，適用已選定的target、完整terminal/recovery/continuation reference
   及執行期間。未ACK、來源或父參考變更、超時、租約過期皆不得派送；不合成hover退路。
3. 接到已有 `DirectCTBR` 與PX4 `ForceMapping` 出口；Non-RL擁有reference/CTBR產生，PX4擁有
   rate loop與allocation。綁定binary、參數、軸轉換、thrust mapping、command cadence及命令推算
   馬達歷史，禁止將native直接馬達adapter當成等價PX4內環。單一有效控制擁有者，每拍核對。
4. 新研究來源只主張實際ODOMETRY sample timestamp、host receipt、epoch、100ms sample-age及
   3s host TTL；每個informative channel acquisition/covariance仍UNKNOWN，不合成數值，不宣稱
   M3 raw-impact anchor、校準可信狀態或實機資格。需新註冊schema/extension明確表示這個限制；
   原嚴格channel/raw-time入口仍拒收缺失資料。此項是新研究profile的語義決策，不能暗改舊契約。
5. 碰撞與任務驗收仍用 `rm27.contact_outcome.v1`，原phase、速度、姿態、錯面、空間、分離及
   保持門檻不變。評分器只單向讀控制與native狀態，不能替控制器提供接觸或回穩觸發訊號。
6. 驗證先測舊profile不變、新profile拒絕錯scope／target／epoch／parent／history／overlap／expired
   ACK及mutation，再在相同私有物理配置做一次有完整租約記錄的連續PX4試驗。舊私有PASS不回填
   新租約，也不因接口測試通就宣告整個M4/M5完成；仍需完整動作、續飛與適用範圍證據。

本方案不含實機、參數寫入硬體、訓練、外部服務或發布。預計修改所有權為root Exchange的profile／
adapter及相關tests、Non-RL的派送接線，必要schema只新增有版本的研究extension；不更改既有
schema定義的原含義。原始物理證據在 `n1_long_fc1_px4_response_01/state_path/contact_followthrough_01`。
在批准前只繼續現有授權的私有研究，正式scope維持不可執行。


## 2026-12-05：完整私有 PX4 任務後的 M5 canonical audit

`contact_hold_integral_01` 已在同一趟連續仿真完成 qualified contact、separation、stable recovery、4 cm continuation 與 2 s hold；`summary.json` 和 `contact_outcome.json` 是 PASS。這證明 private `rm27.contact_outcome.v1` 執行鏈可完成完整動作。

M5 仍未正式完成：該趟的 `private_contact.formal_authority` 為 false，Exchange live scope 仍是 `NONCONTACT_DEVELOPMENT_ONLY`，而 Phase 3D canonical `ContactEvaluator` 尚未有對這份保存 PX4 trace 的 lossless conformant adapter。因此 Q_contact、Q_clearance、Q_separation、Q_stable、Q_complete 在 canonical evaluator 中都保持 `NOT_RUN_CANONICAL_MAPPING`；私有 scorer 的 PASS 不改名、不回填。完整 gap audit 在 `.agents/runs/n1_long_fc1_px4_response_01/state_path/contact_hold_integral_01/m5_canonical_authority_gap.json`。

M4/M5 的最小正式方案仍是上一節的新增、版本化、僅限本機仿真的接觸租約 scope，配合 receiver-owned ACK/expiry/epoch/parent/history/mutation checks、canonical evaluator adapter/conformance tests，再以一趟新租約記錄的仿真驗收。這是共用 authority/interface 變更，未獲批准前不實作、不改舊 NONCONTACT scope。

本輪先完成不改 shared authority 的 raw-trace 對照器：
`state_path/contact_hold_integral_01/m5_canonical_mapping_audit.json`。它對
`frames.jsonl.gz`、`contacts.json`、private `contact_outcome.json`、
`summary.json` 及 registration 做 hash/結構檢查，逐項列出 private scorer 結果、
canonical mapping status、coverage 和阻塞原因。結果是 Q_contact、Q_clearance、
Q_separation、Q_stable、Q_complete 全部 `BLOCKED`，而不是把 private PASS
改名為 canonical PASS；其中 clearance 的主要缺口是保存輸出沒有可供 canonical
消費的逐 physics interval forbidden/continuous-clearance stream。腳本執行與
assertions 均通過。這只收斂 M5 審查證據，未修改 Exchange scope 或 evaluator。

另外以同一份輸入生成 `m5_blocked_evaluation_candidate.json`：它符合現有
`EpisodeEvaluationResult` schema，並通過 semantic aggregation；五個 Q 都是
明確 `BLOCKED`、coverage 不完整、私有 identity 保留。這個檔案只作 adapter
conformance witness，不能當成 canonical flight result。

## 2026-12-05：碰後阻尼、數值氣壓模型與位置保持的不同限制

在原ASM2／PX4／outcome-v1鏈中，僅以同sample的估測body-rate error加回授，不能由無碰撞安穩
推論碰後恢復。whole-flight gain.3試驗漏觸（最小保存pad-plane gap+.985mm），但只在規劃恢復
起點用40ms smoothstep啟用.3的版本，實際合格接觸、離板、原1s穩定保持通過。保存相同估測
輸入時碰前commands逐值不變；不同初始化的實際飛行並非exact-prefix pair。排程不是碰撞偵測。

後段高度下降的原因可直接對照原始來源：SensorProducer只有hydrostatic pressure＋.002hPa
噪聲，沒有下洗壓力；PX4在近板時啟用ground-effect，`EKF2_GND_EFF_DZ=4`把負baro innovation
置零。rawbaro仍隨實際高度下降，估測卻維持原高度。只在此數值感測profile設DZ=0後，實際
接觸／恢復仍通，末高度對目標由−30.5mm改善至+1.42mm，晚期零innovation75/77變0/77。
這是仿真感測假設與估測器處理的一致性修正，不能當成實機地面效應參數建議。

橫移後位置保持仍有兩層：6/4→10/6、200ms漸入的continuation gain，使估測追蹤RMS
11.15→4.48mm，但實際RMS10.41→10.49mm，原1cm／2s完整驗收仍FAIL。前一趟的末實際
誤差7.83mm不等於連續2s保持；新一趟末誤差14.90mm，估測卻認為已完成。此gain保留為
未升格的局部追蹤候選，不宣稱完整任務改善；沒有以GT偏移補償目標或放寬gate。

另一機制是旋轉／平移時下視射線跨越不同高度結構，EKF地形距離與感測不一致。某次恢復
rawdepth1.020m時EKF預測.614m，raw.246m時預測.628m，對應flow換算速度偏差；有效光流
仍被融合。光流噪聲參數已有.05rad/s程式floor，調更小參數不能解決距離尺度。停止後，僅
flow速度不能觀測已累積的絕對水平位移；需先避免錯誤累積，或引入有明示來源的目標觀測。
此處還不是上游bug或所有flow-only控制不可能的證明，下一步應查range validity／地形更新
與視線幾何，而非繼續加大controller gain。

原件集中在`../../.agents/runs/n1_long_fc1_px4_response_01/state_path/`的
`contact_rate_damping_01`、`contact_recovery_damping_01`、`contact_baro_deadzone_01`及
`contact_hold_tracking_01`。每趟有原命令、實際motor state、PX4 ULog、native事件與分項判定；
`contact_rate_damping_01/analyze.py <batch>`重現比較圖及氣壓診斷。這些都是同族開發試驗，
formal authority仍false，不代表M4正式接線或M5完成。所有原FAIL、模型與數值門檻保持。


## 2026-12-05：合格接觸窗口、轉姿時機與恢復動量必須一起規劃

HEIGHT-BEFORE-FLOW私有韌體（完整height fusion後才flow，含baro次序）編譯及26原EKF測試通過，
但實際229.306wall的連續飛行漏觸，不能由後段較小定位誤差宣稱碰後改善。原模型360個pad頂點
顯示最小間隙+2.705mm；預定恢復開始時估測已進板約3.955mm，而實際仍在板外，法向位置估測差
約6.625mm。相對各自恢復起點−79ms，參考間隙同為4.155mm；兩趟實際間隙差4.244mm中，COM
追蹤差約3.845mm，姿態差約.399mm。不同初始化／接管時間，不稱完全同狀態因果配對。

原.065m/s法向速度在1.5m/s²退離加速度下只有1.408mm停止距離，接觸結果對幾毫米誤差敏感。
提高速度與深度要同步提早對齊：.1m/s／3mm例的拒收是首觸前20ms墊面間隙差106.4µm超原50µm，
不是機殼先碰或tracker需求。另.1m/s／2mm例雖把整個名義穿越延長92.6→177ms，原允許首觸時窗
卻35.97→32.48ms；增加部分在恢復開始後，不能當合格接觸窗口。所有原判定保持。

.11m/s／4mm／70ms對齊／1m/s²normalacc可通原terminal物理條件。重配恢復終點／時間後，
名義速度.9247m/s、request5.7518rad/s也通，但真實模型的collision-only查詢確認20.498948s
機殼proxy01與非目標35380重疊，非保守checker誤報。幾何清空必須與回正時機共同處理。

純法向推力prefix能延後旋轉、部分候選清空幾何，但27.5°對齊期間仍受約4.53m/s²沿板重力；
75ms增加約.34m/s沿板速度。20ms升降還與40ms馬達逆模型衝突，出現負／過大collective。
放慢40/25/40ms脈衝可改善馬達界，卻未改善速度／rate問題：同5參數重配最佳仍1.3356m/s、
8.2409rad/s。該試驗分支已撤回、patch和原始負結果保留。兩個prefix的4/5階數值接縫另未達
原C5殘差要求，不能當合格接縫；p/v/a/j保存曲線已單獨核對。下一方向是讓推力方向隨淨空形成
同步回正制動，給恢復中間狀態更多自由度，並保留原接觸／空間／致動／deadline門檻；這不是
固定順序的普遍不可行證明。

證據：本機活動目錄n1_long_fc1_px4_response_01/state_path/contact_range_before_flow_01與
contact_window_01。後者21queries（含1診斷）、444數值評估、679collision-only poses，0Native。

## 2026-12-05：M5 private interval-stream adapter retry-02

在不改 Exchange formal authority 或任何 contact/recovery threshold 的前提下，補上
`GreenGuidance.strict_clearance` 的整合初始化，並修正 simulator-owned adapter 對 private
PX4 outcome 欄位的映射：當 top-level boolean/time 缺席時，使用
`contact_outcome.separation_s`、`contact_outcome.recovery.passed` 和
`contact_outcome.recovery.start_s`；明示 top-level 欄位仍優先。focused state/contact/adapter
regression 為 297 passed，adapter-only 為 5 passed。

新登記 `state_path/contact_m5_native_adapter_02/` 先以 0 physics preflight 通過，再執行唯一一趟
native `path_inverse`。同一 142 g ASM2/MuJoCo/PX4 private configuration 下，20.4227 s qualified
contact、20.7575 s separation、21.4474–22.4474 s stable recovery、4 cm continuation 及
23.868–25.868 s 2 s hold 通過，endpoint error 5.983 mm。`path_inverse/contact_intervals.jsonl.gz`
有 258680/258680 連續 native intervals，scope 是
`ALL_REGISTERED_COLLISION_GEOMETRY`，metric 是
`CONTINUOUS_NATIVE_COLLISION_PREDICATE`，frame/clock 為 `RM27_NWU_FLU` /
`MUJOCO_NATIVE_LOCKSTEP`，SHA-256 為
`d033ddd3d803024d8f989f7a31b1e30fd2ed2f82e8fdb7eeb11941cec79ae057`。

`canonical_evaluation.json` 通過 schema validation，Q_contact、Q_clearance、Q_separation、
Q_stable、Q_complete 全部 PASS。這是完整 receiver-owned stream 的 canonical-shaped private
simulation mapping evidence；registration 仍是 `CONTACT_RECOVERY_SIMULATION_ONLY`、
`truth_for_control=false`、`formal_authority=false`，不能稱作硬體、正式 source-family authority
或 shared deployment qualification。retry-01 的 attribute failure、canonical_stream_01 的
estimator failure、canonical_stream_02 的 rate failure 及歷史 `contact_hold_integral_01` 均保留。

### 2026-12-05：adapter identity correction and private lease witness

事後 audit 發現上述舊 `canonical_evaluation.json` 的 Q PASS 使用了 generic synthetic template 的
metadata/provenance/identities，而且把 native `RM27_NWU_FLU` 直接放進 canonical `NED/FRD` record；
這不符合 D3 的明示 frame registration 要求。保留該檔案作 template-v1 歷史產物，不把它當最新
lossless mapping。

`components/rm27_sim/rm27_sim/evaluation/contact_adapter.py` 現在要求 receiver-side
`frame_registration.json`，明確綁定 `RM27_NWU_FLU → RM27_NED_FRD`、同一
`MUJOCO_NATIVE_LOCKSTEP`、epoch 0、`[0,25.868]` validity interval，對接觸點與法向量做註冊的
axis-only world transform。缺少 registration 時 Q 全部 fail-closed；adapter 同時保留
retry-02 的 run/source/model/geometry/profile/scorer/simulator/controller/allocator/config identity、
估測與 synthetic lineage、contact-simulation extension 及 `formal_authority=false`。

新輸出 `canonical_evaluation_lossless_v2.json` 以該 frame registration 通過 schema 與 semantic
aggregation，五項 Q 均 PASS；stream 仍為 258680 contiguous rows，SHA
`d033ddd3d803024d8f989f7a31b1e30fd2ed2f82e8fdb7eeb11941cec79ae057`。本輪 focused state/contact/
adapter regression 為 **298 passed**，contact handover contract 為 **6 passed**。

`private_lease_witness.json` 現為 `PRIVATE_SIMULATION_IDENTITY_PASS_AUTHORITY_BLOCKED`：identity、
frame、stream 與 canonical Q mapping PASS，但 `phase_records=[]`、`admitted_snapshot=false`、
`formal_authority=false`。retry-02 native trace 沒保存 receiver-owned EstimatedState Snapshot 或
REQUEST/ACK/COMMIT/CLOSE phase history；因此它仍是可重現的 receiver-owned simulation evidence，
不是 formal/shared authority。這是 M4/M5 正式出口尚未完成的唯一明確缺口；補上需把 protocol 真正
接進新的受控 bench/registration，不能由事後 witness 冒稱已發生。

### 2026-12-05：receiver-owned lease retry-03

新登記 `state_path/contact_m5_native_lease_03/` 在同一 ASM2／PX4／感測／scorer 身份下完成 0-physics
preflight 與唯一一趟 native `path_inverse`。20.3559 s 合格首觸、20.6942 s 分離、21.4074–22.4074 s
穩定恢復通過；後續 4 cm continuation 因 `TERMINAL_REFERENCE_SUPPORT_EXPIRED` 未完成，故不能稱
完整任務 PASS。這保留了接觸到恢復的正證據，也保留續航失敗的原始原因。

`contact_lease_witness.json` 以 admitted `EstimatedState` 保存真正的
`REQUEST → ACCEPT → ACK → COMMIT → DISPATCH ×4 → CLOSE`；stream 為 268040/268040 rows，SHA
`7b525a3ddea164be013a2177d59b53337d24ee8c4663b1c8df8cec606871bd49`。lease audit PASS，但 scope 仍是
`CONTACT_RECOVERY_SIMULATION_ONLY`、`truth_for_control=false`、`formal_authority=false`。adapter 的
五項 Q 是 canonical mapping PASS，其中 Q_complete 不包含失敗的 continuation hold；不得把它寫成
完整飛行能力或 shared/hardware qualification。

### 2026-12-05：實機 ULog 可視化

唯讀解析 `data/flight_logs/data/2026-11-18_asm2-142g_1115_2/1115_2.ulg`，產出
`artifacts/real-flight-visualization-1115_2/real-flight-1115_2.html` 與 `.png`。來源是 ASM2 142 g、
MicoAir H743 V2、PX4 v1.17.0，130.240225 s／36879 samples，SHA-256
`c40f5a0497d5989000c8b7a1f2dc1aff5e2e1a5b4a7ac7a095912486c56c4ff9`。圖只顯示實機位置、速度、姿態、
馬達命令、range/flow quality 及 estimator innovation；該 ULog 沒有目標接觸、分離或恢復 scorer
事件，因此是硬體遙測觀察，不是本輪接觸任務證據。
