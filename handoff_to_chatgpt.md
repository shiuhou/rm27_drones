# 視覺組 GitHub 協作交付 — 2026-11-26（America/New_York）

任務：使用者要求包含綠燈Tracking、VIO與Onboard的GitHub原碼入口，供視覺組同學讀寫；並選擇直接加入協作者。本review分支為codex/vision-team-review，Onboard在父倉shiuhou/rm27_drones，Tracking與VIO保持獨立Git子模組。研究定位為RK3576 UAV視覺感知、指定相對姿態受控接觸、分離與恢復；本次只發布原碼，不執行硬體或研究實驗。

原碼結構：onboard/{src,python}為C++ core及Python monitor/runtime；components/rm27_tracking_rk3576含綠燈detector/tracker與camera/pipeline/recording；components/rm27_vio含tools/openvins錄製／離線回放／headless原碼／固定upstream lock及精確patch；configs/rk3576、deploy/rk3576與tests/onboard供系統配置／建置／檢查。docs/VISION_REVIEW.md含結構圖、實際資料流、clone及feature branch／PR操作。SOURCE_MANIFEST只在另產生source-only包時存在，Git checkout直接以commit與gitlink識別。

子版本：Tracking a373bde444c5d5844928be689ef7db38ac84bf36；VIO 52d61673e7b5a6a2e6abd898d169d0ccd331151b，均已推到各自codex/vision-team-review。父倉從origin/astra/research19846d09承接必要Onboard／交付來源，更新Tracking路徑與這兩個gitlinks，未合併main、未force push。G0最新11檔與兩套凍結契約保持；原工作區HEAD／原stage及其他研究WIP保留，未自動同步無關修改。

本輪直接驗證：Tracking62PASS；VIO335PASS／10rosbag2_py依賴SKIP；父倉搭配從GitHub新clone的子版本，Onboard／portable契約／打包1272PASS／4raw缺項SKIP，0FAIL／0ERROR；native detector及Onboard建置、CTest13＋1、RGB protocol9、comparison9、P0 install／doctor均PASS。從Git候選產生source-only包、完整性與無Git P0建置PASS。沒有新執行native OpenVINS、RK3576或相機／IMU、SITL或飛行。前次本機435檔包曾通過獨立解包檢查，是繼承證據，不等於本review包含其無關WIP。

本次來源整理保留前次修正：Onboard明確SOURCE_MANIFEST模式處理無.git來源，保留development身份；VIO需要的PyYAML、原生wrapper／upstream69488123…／license／lock／3file精確patch；Tracking串流hash支援宣告的Python3.10 API。編譯依賴、OpenVINS完整upstream／binary／image、原始錄製／校準／SDK／模型／環境另取，不進Git。實際Python3.10 interpreter、fresh OS、真實Camera＋IMU同步／校準、body frame適配、live VIO與PX4融合／飛行未驗收；VIO adapter仍INVALID。SchurVINS維持USER_PAUSED，歷史M3C／MaixCAM2／AXMODEL不恢復。Tracking來源授權條款仍未確立，沒有擅自補license。

驗證入口／限制自包含於docs/VISION_REVIEW.md與各README；發布與測試收據在原工作區/home/shiuhou/Projects/rm27_drones/.agents/runs/vision_delivery/，Git clone不依賴這些本地資料。report.md同步本review範圍與版本；固定export為本檔。GitHub帳號尚未提供，因此Write邀請尚未建立；收到帳號後按使用者授權邀請三倉Write，使用者需接受邀請。沒有要求密碼／token或發送其他訊息。

下一步：同學clone review分支，視覺算法在對應子倉、Onboard在父倉開feature branch，測試後提PR。使用者提供GitHub帳號即可接續Write邀請；本次發布不授權硬體／部署／參數／韌體／飛行或Schur重啟。
