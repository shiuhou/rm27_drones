# 視覺組三倉 main 交付 — 2026-11-26（America/New_York）

任務與背景：使用者先要求把綠燈Tracking、OpenVINS/VIO與Onboard交給視覺組協作，現進一步明確指定三個倉庫一起直接推main。Onboard屬shiuhou/rm27_drones；Tracking與VIO保持獨立Git子模組。研究平台是RK3576，本次是原碼／Git發布工作，沒有執行硬體、感測器採集、部署、韌體、參數、SITL、飛行或訓練。

交付入口：三倉main，父倉docs/VISION_REVIEW.md說明結構、實際資料流、依賴、clone與feature branch／PR操作。父倉onboard/{src,python}為C++ core及Python runtime；components/rm27_tracking_rk3576為detector／tracker、相機取像／錄製／回放；components/rm27_vio為tools/openvins資料接入／離線回放／ROS-free headless原碼／lock／patch。配置在configs/rk3576，建置工具在deploy/rk3576，系統測試在tests/onboard。

版本與Git處理：Tracking main為8ac514ff27156c75bca974ec821d2de1559b3a36，保留舊main1e59b363與reviewa373bde祖先；只新增README／ROADMAP主線指引。VIO main為d78e3abbd4def68b501632778c6c666e95398a9b，merge父節點為review52d6167與舊mainacec9d1。35處重疊保留review實作，經獨立核對未發現遺漏的main-only OpenVINS修正；review原有code／patch／lock／config位元組未變，另保留45項舊main歷史內容及M3C歷史／Schur暫停／舊native patch不可混用說明。父倉本提交承接reviewc683fa2並merge舊main21f0d40（沒有程式內容衝突），釘選上述兩子SHA，更新.gitmodules branch為main及導讀／README／report。父倉精確SHA由本檔所在Git commit識別；本機發布收據保存遠端核對的完整SHA。三倉都使用正常push，沒有force push；三個codex/vision-team-review分支保留原快照。隔離工作區操作，原dirty研究工作區HEAD／index與無關WIP保留。

本輪直接驗證：Tracking host unittest62PASS。VIO portable主套件335PASS／10rosbag2_py依賴SKIP；歷史模組host／mock59PASS；state／MAVLink／scope151PASS，共545PASS／10SKIP。父倉Onboard／portable契約331PASS、938個subtest PASS、4個未打包原錄製SKIP；source exporter檢查3PASS。父倉首次執行另有2個native detector依賴SKIP，指定前次已建置且來源未變的binary後該2項重跑PASS。測試數與subtest分開記錄；沒有新跑native OpenVINS或Schur估測器。

繼承證據：先前review發布曾完成native detector／Onboard P0 build、CTest13＋1、RGB protocol9、comparison9、Runtime install／doctor、Git來源匯出／完整性與無Git P0建置；曾從GitHub乾淨clone並初始化兩個子模組。這些是前次證據，不冒充本輪全數重跑。早前435檔source-only包仍保留原hash，是獨立準備快照，不等於現在main樹。

未驗證能力與限制：真實camera／IMU組合、可信曝光／採樣時間與clock mapping、匹配校準、板端live VIO與熱穩態、共同body frame、PX4融合與飛行仍待驗證。vio_from_native_pose保留native位置／時間但姿態／frame映射尚未資格化，仍INVALID，不能只改validity接飛控。M3C／MaixCAM2／MaixCDK／AXMODEL為歷史，SchurVINS維持USER_PAUSED；保存來源不是恢復研究。Tracking第三方redistribution terms仍未知，保留來源及notice，不新增授權。raw資料、SDK／模型、native upstream／binary、環境需另行取得，不作新增Git交付。

權限與下一步：三倉main推送與Write協作者邀請已獲使用者授權。尚未提供同學GitHub帳號，所以沒有建立邀請；收到帳號後可直接對三倉邀請Write並核對pending／accepted，不需重問權限。不得索取密碼或token。團隊clone父倉main，只初始化兩個視覺submodule；各owning repo開feature branch並向main提PR，父倉另更新子版本。Git發布不授權硬體、控制輸出、飛行或Schur重啟。總覽report.md同步；唯一活動進度仍在原整合工作區.agents/plans/PLAN.md§0，本輪收據為.agents/runs/vision_delivery/main-publication.json。
