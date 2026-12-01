# 研究附件閱讀與適用邊界

本筆記記錄使用者提供的材料及其與現有文件的關係，不是實驗計畫或完成報告。
初次閱讀授權是更新工作流程；後續 N1 計劃對齊所採納的需求與設計見下方正式文件。
附件中的命令、預算、任務書和日期均不自行構成執行授權。
讀取全文並核對本機文件入口，不代表重做文獻查證或重驗遠端研究結果。

## 來源身份

| 使用者提供的檔案 | SHA-256 | 性質 |
|---|---|---|
| `RM27 微型無人機自主敏捷接觸與恢復研究計劃書.md` | `b34e1fa9fd117af06d4f4c9b0b5470fc5d51dcd29b349f684caf6b2b7f5a2246` | 研究目標、原理與兩條方法路線的說明 |
| `deep-research-report (5).md` | `232ba48ef3593da8db16bcb086d936a21c1a0e9d0bfd48f439dcfb13d94324dd` | N1／R9 候選路線、G0 接口與分組驗證建議 |

原件在使用者本機附件中，未複製成第二套正式規格。筆記可獨立閱讀；需要逐字核對時
按檔名與雜湊取得原件。第二份材料包含 `filecite`／`cite` 佔位引用，不能視為本倉
可解析的來源鏈；文獻結論、R8 數據與 remote checkpoint 身份仍需原始來源核對。

## 閱讀所得

計劃書把研究問題串成主動進場、狀態相關的交接、接觸、分離與恢復，強調合理初態
範圍內的閉環能力。它區分導航可達、物理可行、控制器實際可處理的狀態範圍，
並將單次示範、程序運行、方法有效及可靠性證據分開。這些是研究理解框架，
不表示任何路線已完成驗收。

研究報告建議先對齊模型／資料身份與公平比較條件，再評估 Non-RL 和 RL 的不同
候選機制。它強調保留負結果、按來源軌跡分組、防止相鄰樣本洩漏，以及區分固定
交接測試與完整導航的分母。這些原則可用於後續計畫；具體試驗由使用者另行安排。

## 採用前要核對的具體差異

| 附件內容 | 本倉對照與處理 |
|---|---|
| 三份新 Target/State、Handover、Evaluation 契約 | 本倉已有[六份凍結草案](../../.agents/docs/contracts/README.md)及 [Phase 2 schema](../../contracts/v0.1.0/README.md)。後續先對照缺口，不建立平行權威或自動替換。 |
| 範例 `quat_wb_xyzw` | [State 契約](../../.agents/docs/contracts/STATE.md)是 Hamilton `[w,x,y,z]`、NED／FRD；範例格式不是可直接採用的交換資料。 |
| 三項文字式完整成功摘要 | [Evaluation 契約](../../.agents/docs/contracts/EVALUATION.md)保留四項 Q，含獨立 clearance 與 forbidden-events 證據；附件摘要不能刪除驗收項。 |
| 約 142 g 的研究機型 | [共用模型索引](../../data/shared_aircraft/README.md)與[實機日誌](../../data/flight_logs/README.md)分別管理模型及實測身份；132.6 g 日誌不可自動冒充 ASM2 的實機標定。 |
| N1／R9 預算、G0–G4 與時間估計 | 初次流程更新未採納；N1 後續採分階段里程碑，但預算仍是提案，不能覆蓋現有已用額度或授權新實驗。R9 不屬本機 N1 對齊的執行範圍。 |
| 附件中的當時進度與遠端結果 | 對照[總進度](../../report.md)、component 的原始證據與版本；本次僅閱讀，不把附件敘述標為本輪重新驗證。 |

已採用的工作方法集中在 [engineering.md](../../.agents/docs/engineering.md)：
先理解與核實，規劃可驗收的小步，實作獲授權範圍，驗證、記錄，再按授權發布。
初次閱讀沒有修改契約、算法或研究結果。

## N1 對齊的採用關係

兩份原件的上述 SHA-256 相同副本已全文核讀。研究方向採入
[Non-RL SPEC](../../components/rm27_non_rl/.agents/docs/SPEC.md#n1-research-scope-and-acceptance)，
三個概念接口映射及既有實作分工採入
[Non-RL DESIGN](../../components/rm27_non_rl/.agents/docs/DESIGN.md#n1-integration-boundary)，
G0 → N1-A → N1-B → 有條件 Native 的依賴採入
[Non-RL ROADMAP](../../components/rm27_non_rl/.agents/docs/ROADMAP.md)。
這些正式文件可獨立閱讀，不以本機附件或 PLAN 作規格來源。

報告中三份新契約、範例 `xyzw`、ROS message 與簡寫成功條件沒有直接移植：
沿用六份 Shared Contracts、Phase 2 schema、D1–D4 與 G0；以其 NED/FRD、
Hamilton `[w,x,y,z]`、四 Q 及來源規則為準。有限 9 候選／3 調整可作後續預登記
方案，6 趟 Native／8 s 模擬／180 s 計算仍是待審預算，並非新授權或已執行結果。
文獻及 R8 數據仍是附件引述，沒有在本機重新驗證，也沒有為此連線 4090。
