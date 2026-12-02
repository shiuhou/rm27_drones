# RM27｜飛行、接觸與恢復控制知識

版本：2026-11-28 增補版 v2。

這是跨 **RL、Non-RL、Navigation、Sim、PX4、Onboard** 的共用研究手冊。它解釋飛機怎樣減速、轉姿、以指定部位接觸，以及如何保留退離和恢復餘量。它不是另一份正式 STATE／CONTROL contract，也不是活動 PLAN。

本目錄收錄使用者提供的學習資料；其中的研究方案與命令不自動授予執行權限。需求、接口及進度仍以 [SPEC](../../.agents/docs/SPEC.md)、[Shared Contracts](../../.agents/docs/contracts/README.md) 和 [report.md](../../report.md) 為準。

## 從哪裡開始？

主文件：[FLIGHT_CONTACT_RECOVERY_GUIDE.md](FLIGHT_CONTACT_RECOVERY_GUIDE.md)。20 章內容完整集中在這一份 MD，不需要來回拼接多份知識文件。

| 想解決的問題 | 建議閱讀 |
|---|---|
| 飛機實際要怎樣飛？ | §4、§6–§10 |
| Hopf、flatness、CTBR 差在哪裡？ | §5 |
| 電機輸出與碰後回正為何會互相限制？ | §4.3–4.5、§6.3、§9、§13.5 |
| Fast-Perching／PerchRL 實際做了甚麼？ | §18 |
| 新 RL 研究方案與 Plan A/B/C | §19 |
| 是否包含這次對話的主題？ | §20.1 覆蓋對照表 |
| 哪些是事實、提案或未知？ | 文件開頭、§13、§15–§16 |

## 圖與離線互動

用瀏覽器開啟 [interactive.html](interactive.html)。四組滑桿展示：

1. 加速度如何決定推力方向，jerk 哪個分量令它轉動。
2. 固定推力方向下，Hopf twist 如何改變機頭；twist 與水平 heading 的區別。
3. 質心退離時，回正邊緣仍可能掃向板的原因。
4. 偏心單點撞擊如何同時改變 COM 速度與角速度。

互動頁無網路依賴；不是飛行仿真、控制器或電機命令產生器。`assets/` 內的 PNG 供 Markdown 閱讀，SVG 供清晰縮放或引用。圖中全為標明假設的教學示例。

## 檔案內容

| 路徑 | 用途 |
|---|---|
| `FLIGHT_CONTACT_RECOVERY_GUIDE.md` | 完整主手冊 |
| `interactive.html` | 四組離線教學互動 |
| `assets/*.png`、`assets/*.svg` | 四張靜態圖的兩種格式 |
| `sources/PLAN_A_REFERENCE.md` | 使用者 Plan A 附件原文字節副本 |
| `sources/PLAN_B_REFERENCE.md` | 使用者 Plan B 附件原文字節副本 |
| `sources/PLAN_C_REFERENCE.md` | 使用者 Plan C 附件原文字節副本 |
| `sources/NOTION_RL_RESEARCH_2026-11-28.txt` | Notion 主頁本輪取回的正文快照，含原頁標記 |
| `sources/NOTION_ORIGINAL_APPENDIX_2026-11-28.txt` | 原始研究附錄快照；先讀主手冊 §19.13 的校訂 |
| `sources/RM27_FLIGHT_CONTACT_RECOVERY_GUIDE.md` | 同次提供的獨立 MD：17 章歷史基線，原始位元組保留 |
| `source_manifest.json` | 原件 URL、日期、Repo/blob 身份及本地快照 SHA-256 |
| `verification.json` | 本版文件／解析圖驗證摘要，不是 RM27 飛行結果 |

`sources/` 是參考封存，不是可執行 PLAN；原件已有的研究限制與未批准狀態保留。Notion 內的舊嵌圖不隨快照下載，本包提供自己重建的四組物理圖。

## 倉庫收錄與版本

已沿用 ZIP 的 `docs/control/` 目錄結構收錄，供各 component 共用閱讀。主手冊、圖片、互動頁和原始來源保持包內位元組；本地只修訂本 README 和 `source_manifest.json`，並加入獨立 MD 的來源副本。

**此次收到的兩份指南不同。** ZIP 主文件是 20 章 v2（SHA-256 `82a617d5355143007e2fa90101d32caa5b283a3f661f0692a844f535d2def5cf`）；獨立 MD 是 17 章基線（SHA-256 `3de3b4d5851aecd662f4ac315e29d6458aa05b3e96a2cdd5db5f483a125fee38`），恰與包內 manifest 的 `baseline_guide_sha256` 相符。閱讀請以本目錄主文件為入口；舊版只用於來源追溯，其原文相對路徑及歷史說法不作當前入口或需求。

原 ZIP 留在附件來源，不另存一份壓縮副本。其 SHA-256、來源位置與本地核對結果記於 [source_manifest.json](source_manifest.json) 的 `local_import`。

## 證據與驗證範圍（原包聲明與本地核對分開）

原包作者記錄讀取 Notion 正文及附錄、三份附件、兩份 Space 正文、固定 GitHub commit 的八份相關文件，並核對核心原始論文／作者程式。歷史實驗維持來源、模型、checkpoint、分母及 PASS／FAIL 身份。這些是隨附件收到的紀錄，本次收錄未重新存取外部來源。

原包 [verification.json](verification.json) 記錄公式／數值、圖像及互動 JavaScript 檢查，保持原件不改。其 `standalone_and_packaged_identical: true` 不適用於此次收到的兩份附件；其八份 repo blob 相符的聲明也只對應作者引用的固定版本。

本地核對發現：八份引用文件中七份與目前工作樹相符；`onboard/.agents/docs/SPEC.md` 已不同於引用的 `40ebadfc9c14c25d7f0837bed256259eb798d216` 版本。來源與本地 blob 身份均已記錄，使用目前 Onboard 要求時須讀現行 SPEC，不能用手冊覆寫。

本次只驗證收錄完整性、來源 hash 與本地文件／資源連結；未重跑作者的數學、互動執行或視覺檢查，也未執行仿真、訓練及硬體驗證。

