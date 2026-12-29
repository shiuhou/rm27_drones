# RM27 — SPEC

## 工作站交付驗收

依[來源及釘選](../../docs/REPOSITORY_MAP.md)取得元件。按[重建步驟](../../deploy/vision_lab/README.md)驗證來源清單、安裝後匯入與獨立測試。另以 [verify_model.py](../../deploy/vision_lab/verify_model.py) 核實機體。分列尚未執行與跳過項。L1 單輪接觸、分離、穩定、續飛與保持，以及 L2 同趟重捕再完成第二輪，須各有連續任務證據。

本文件管理跨倉需求與驗收索引。各元件的需求由該元件 SPEC 維護。

| 需求 | 驗收依據 |
|---|---|
| 研究線正式名稱為 RM27 Non-RL，與共用 Sim、RL 分工 | [Non-RL 與共用模擬器契約](../../docs/INTEGRATION.md#rm27-non-rl-and-shared-simulation--2026-11-13)；維持原生 physics/scorer、凍結來源及 RL 邊界，不因遷移新增成功聲明 |
| 5060 N1：主動帶速引導、按狀態選擇接管、接觸與恢復的連續閉環 | [Non-RL N1 需求與分階段驗收](../../components/rm27_non_rl/.agents/docs/SPEC.md#n1-research-scope-and-acceptance)；導航可達、模型可行與實際控制能力分開，固定交接比較與完整導航比較分開 |
| 機載平台統一為 RK3576；M3C、MaixCAM2／MaixCDK、AXMODEL 為歷史參考 | [平台決定](../../docs/INTEGRATION.md#platform-decision--2026-11-11)與[歷史索引](../../docs/LEGACY_COMPONENTS.md)；保留來源與重現路徑，舊平台及其後續上游更新不列為現行開發或等待依賴；實板結果限於原來配置 |
| 機器人自主系統研究定位、任務範圍與排除項 | [研究定位與術語](../../docs/INTEGRATION.md#research-positioning)、[研究方向](../../docs/INTEGRATION.md#current-season-direction--user-pdf-2026-10-30) 與 [現行驗收](../../docs/MILESTONES.md#current-pdf-aligned-acceptance)；詳細門檻由原文件維護 |
| 跨倉資料接口可驗證並可重建 | [跨倉接口驗收](../../docs/INTEGRATION.md#cross-repository-interface-acceptance)；固定來源、依賴及配置，區分合成、回放、SITL 與實板 |
| PC 首飛準備：可信 State→控制→失效退出、獨立證據與重現 | [Onboard SPEC §7](../../onboard/.agents/docs/SPEC.md#7-pc-首飛準備批次2026-11-23)；八項本機工作，實板／飛行與完整任務分開驗收 |
| 機載 runtime 及部署限制 | [Onboard SPEC](../../onboard/.agents/docs/SPEC.md)；感測器與控制驗收按各階段及授權執行 |
| 視覺組原碼交付包含現行 RK3576 Tracking、VIO 與 Onboard | [視覺交付入口](../../docs/VISION_REVIEW.md)；按選定來源逐檔驗證，明示元件所有權及是否含未提交內容，能在無 Git metadata 的副本完成具名 PC 檢查；原始資料、native upstream、硬體與發布資格分開 |

[六份共用契約](contracts/README.md)維持 Phase 1.1 凍結草案，
[Phase 2 schemas](../../contracts/v0.1.0/README.md)仍為 `0.1.0-draft / PROPOSED`。
[D1–D4](contracts/PHASE3D_DECISIONS.md)已批准；[Phase 4](PHASE4_OFFLINE.md)和
[G0](G0_HANDOVER.md)只建立其各自範圍的本機離線適配與接納證據。
N1 重用這套契約、註冊與 Snapshot，不另建附件所示的三份平行契約，不把離線接納
視為資料分布、runtime、物理可行性或完整四 Q 評分資格。原模型與評分門檻不變。

文件架構：[DESIGN](DESIGN.md) 說明分工，[ROADMAP](ROADMAP.md) 管理里程碑。
