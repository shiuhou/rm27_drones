# rm27_drones 倉庫治理索引

## 2026-12-13 實驗歸檔

主倉 main `95cbd88` 加現有修改。見[歷史項目 H01–H05](../../docs/LEGACY_COMPONENTS.md)。
H01 [RMUC2026](../../docs/archive/rmuc2026/README.md) 已原位封存，137 項校驗通過，來源包解壓後 73 項通過，全場組裝需本機 XML，主倉含該項 74 項通過。清單與程式保留原身分，後續如有差異先調查來源。H02–H05 保留有回歸、校準、交付或歷史依賴的入口及原件。未清理任何歷史資產。

## 巡檢基準

- 2026-11-28，5060 工作區，Git 根目錄為本倉。分支 `astra/research`，HEAD `9ea80518259173c15882ae8a3ab6059eb2643336`。本機記錄顯示落後 `origin/astra/research` 一個提交。
- 初查記錄 8 個 worktree，包含 2 個標為 prunable 的記錄。主工作樹同時有已暫存、未暫存及未追蹤變更。Git 索引有 13 個 gitlink。各變更的擁有者仍待確認。
- 已查根目錄規範、Git 狀態、worktree、gitlink、根層資產大小與歷史資產文件。元件內容、各個產物的依賴和還原能力，以及交付環境均待查。

## 資產保留策略

| 資產 | 處置 | 依據 |
|---|---|---|
| 原始資料、參數匯出及其來源紀錄 | KEEP | 按根目錄規範保存原始證據及完整性資訊。[AGENTS.md](../../AGENTS.md) |
| M3C、MaixCAM2 與 AXMODEL 的歷史資源 | KEEP | 按既有歷史清冊保留原位與可追溯路徑。[歷史清冊](../../docs/LEGACY_COMPONENTS.md) |
| `artifacts/` | UNKNOWN | 初查約 25 GiB。先按任務來源、目前引用、是否仍有寫入、是否有可驗證副本逐項判斷。容量是目錄佔用量。 |
| `.pytest_cache/` | REGENERATE | 根目錄快取已清除，測試可重新生成。 |
| 已登記的 worktree | KEEP 待查 | 先核對路徑、分支和工作歸屬，再評估標為 prunable 的登記。 |

## 2026-11-28 清理紀錄

- 清除兩筆指向已消失路徑的 worktree 登記（docs-pr、tracking-main）。兩筆提交仍可從本機的 `origin/main` 引用取得。處理後共有 6 筆 worktree 登記，0 筆標為 prunable。
- 清除根目錄 `.pytest_cache/` 和 PDF 介面驗證的六套舊虛擬環境 `.agents/runs/pdf-interface-alignment/envs/`，刪除前合計佔用 1,319,297,024 bytes（約 1.23 GiB）。清理前核對重建包 106 個來源檔和 46 個封裝檔的 SHA-256。已保留重建包與原驗證結果，本輪未執行重建。

## 下次接續

`artifacts/base-preview-v2` 仍由 BASE_AUDIT 引用。走廊報告引用 `route-flight-reviewed` 和 `route-flight-03`。若使用者希望評估歸檔，先核對原始輸入、依賴、可重建性及副本；待用途釐清再提刪除。

## 2026-11-30 自主任務程式冗餘審查

使用者暫停長程 goal，另外要求檢查該 goal 以來的程式。root 與三代理只讀核對 `onboard/.agents/runs/autonomy_01/baseline.json`、`before/`、實際入口與引用，沒有把其他任務的 dirty WIP 算入。本次涵蓋機載任務／時鐘／傳輸、PX4／Sim fixture、G0 規劃接點及本任務產物；不代表全倉稽核。具體 AUD-01～06、保留理由與暫停接點留在原 `onboard/.agents/plans/PLAN.md` §0，對外摘要為 `handoff_to_chatgpt.md`。

確認少量可收斂的重複運算／I/O／分支，沒有整套平行控制器。未驗證 batch 已接到工作樹呼叫路徑，物理比較仍 NOT_RUN；舊 `native_performance.py` 不是其現有收據的完整重現入口，不得直接覆寫。不同 frozen wheels、失敗證據與 `before/` 歸屬快照 KEEP；15 個 `.pyc` 為可再生清理候選，實際未刪。候選 engine symlink 依賴 MuJoCo build，不能整目錄刪除。沒有修改 production、Git index／HEAD 或執行測試；恢復 goal 需使用者指示。

## 2026-12-11 f8b0 任務交付與主倉保留

使用者授權提交與整合。工作樹分支codex/rk3576-mission-integration-20261211，四個功能／文件提交00b44c5、bd69656、d08181b、b5b51d0已快轉至主repo astra/research。並行50599af保持。
主repo123個原變更檔與源135個變更檔已保存tar／hash／diff；實際stash時新增的M20段落亦保留。13檔預演衝突經解決，主repo原first_flight程式／測試仍作未提交覆蓋；本次沒有操作dirty子模組或gitlinks。備份refs/backup/rm27-main-before-20261211、refs/backup/rm27-main-at-merge-20261211和stash d8c8a403b4237cb2393d1339d371fdd41619112a KEEP，不在本次刪除。
本地核對與解衝突紀錄位於f8b0的.agents/runs/merge-delivery-20261211；原始飛行證據保持artifacts，不提交大檔、不刪源工作樹。Source Onboard450 PASS／45 SKIP、Non-RL430 PASS；主repo目標回歸Non-RL433 PASS、機載188 PASS／1既有source-lock FAIL。廣域契約缺資料／source identity失敗未掩蓋。沒有push；後續若清理備份須另核對當時工作與保留需求。
