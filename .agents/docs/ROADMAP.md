# RM27 — ROADMAP

本表管理跨倉依賴和階段；各元件 ROADMAP 管理本身里程碑。
細節和門檻見 [SPEC](SPEC.md)，完整跨倉證據摘要見本地 [report.md](../../report.md)。
未列為活動計畫的研究仍由使用者安排。

| 節點 | 已有證據 | 尚待／依賴 |
|---|---|---|
| 視覺組原碼交付（2026-11-26） | Tracking／VIO／Onboard source-only 套件及[閱讀／PC 檢查入口](../../docs/VISION_REVIEW.md)；倉庫外解包完成具名測試與 Linux 建置 | 三倉main已發布（root40ebadf／Tracking8ac514f／VIOd78e3ab）；review快照保留，Write邀請待GitHub帳號。raw、native upstream／依賴與真實硬體資格另取／另驗 |
| 六份共用契約 Phase 1–4 | [Phase 1.1 凍結草案](contracts/README.md)、[Phase 2 schemas](../../contracts/v0.1.0/README.md)、Phase 3 稽核與 [D1–D4 決策](contracts/PHASE3D_DECISIONS.md)；[Phase 4 離線子集](PHASE4_OFFLINE.md)已有證據 | 契約／schema 未升版；runtime、canonical 四 Q evaluator 與完整 native feasibility 仍未資格化；不把歷史 readiness 判定當作目前所有工作均未開始 |
| G0 Scenario Admission | [G0](G0_HANDOVER.md)三筆錄製仿真估測通過具名 profile 接納、回放及本機 consumer 型別建立；歷史101項、後續具名重驗109項PASS；11檔closure於2026-11-18發布為19846d0 | 單一 family／dev，Dataset Readiness BLOCKED；舊 PX4 記錄不合格、完整 actuator／authority 歷史未建立，不能用相鄰 frame 補獨立資料 |
| 5060 N1 自主接管與敏捷接觸 | [N1 Roadmap](../../components/rm27_non_rl/.agents/docs/ROADMAP.md)：N1-A具名非接觸PASS；N1-B具名開發飛行已有terminal／replacement實際接管與部分限時query證據；G0 closure已發布，N1本機研究須分開核對 | N1-B仍FAIL／MODIFY：原8次及另批1次native額度均耗盡，零物理接觸；最近replacement未改善capture gap，完整恢復／四Q未資格化。兩次原獨立case未接管且未證實合格退出；之後已成exposed regression，不能再當held-out |
| 共用 Sim 分工 | `components/rm27_sim/` 沿用原模擬器版本庫；舊名為相容 symlink | 共用 physics／場景／感測／回放與 Non-RL 算法分開驗證；不改 RL 或凍結來源鎖 |
| 共用資料接口與可重建 | 2026-10-30 合成跨進程接口及隔離重建通過，見 [接口驗收](../../docs/MILESTONES.md#current-pdf-aligned-acceptance) | 結果不外推至實機、閉環或後續配置 |
| RK3576 runtime | ONB-P0／P1及ARCH軟體gates已有具名驗收，native OpenVINS adapter仍INVALID；詳見 [Onboard ROADMAP](../../onboard/.agents/docs/ROADMAP.md) | 正式相機與 IMU 資料、同步、標定及持續板端資源仍依 Onboard 里程碑 |
| 自主任務實作（2026-11-30） | 無羅盤診斷首飛及完整非接觸RGB視覺路線原生PC閉環PASS；原門檻與已知map／bearing分工，原生ODOMETRY被動採集／事件回放PASS，離線報告與外部fixture可用，見 [Onboard進度](../../onboard/.agents/docs/ROADMAP.md#自主任務實作進展2026-11-30) | 原場地碰撞計算0.159×即時、解鎖前FAIL；真近地profile預檢FAIL；RK3576未開機；VIO仍缺真標定／健康；既有接觸候選的估測／事件／直接motor接口未接PX4，原生漫反射鏡片重獲FAIL、明示燈亮18/22只屬影像回放。真機／live-view NOT_RUN，未發布 |
| PC 首飛準備（2026-11-23） | 同腳本142 g ASM2數值光流／測距SITL完成1 m→3 m→LAND；資料准入、異常退出、PTY、日誌品質及隔離安裝已有驗證，見 [Onboard](../../onboard/.agents/docs/ROADMAP.md) | 真實感測器／UART／飛行仍分開；影像速度候選無收益已撤回，辨識與獨立留出情境待研究；舊SIH失敗保留 |
| 共用模型與仿真 | 模型版本、場地與結果按 [共用機體索引](../../data/shared_aircraft/README.md) 及 Sim 證據管理 | 結果限於原模型、配置及測試場景 |
| 系統整合 | 依 [現行驗收](../../docs/MILESTONES.md#current-pdf-aligned-acceptance) 逐層累積證據 | 感測、控制和完整任務分開驗收；不得由單項結果推定整機通過 |

只在里程碑、依賴或正式判定改變時更新本表；單次工作與待辦留在對應本地計畫 §0。
N1 不等待或啟動 R9 訓練。共同 fixed-handover 與全導航能力比較須先有同身份、
按來源家族隔離的情境與評分證據；G0 離線通過不代表這些條件已全部成立。
