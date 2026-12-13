# RM27 主倉分批交付　2026-12-13

本次整理 RM27 的離線驗證、機載位置任務及歷史仿真。範圍由主倉 `95cbd88` 開始，含使用者同意的必要前置修改，不含其他研究、硬體文件、子倉更新、部署或飛行。

- `23d5a7c`、`6d3f7e7`、`6a3a118` 提供獨立安裝、證據核對與任務來源時間的前置支援。`c102ba2` 修正座標重置判斷、降落回覆及回放收件核對。被動預檢只回報收到的資料，不代表完整任務准入。見 onboard/MISSIONS.md。
- `cd3f236` 補齊 CI 依賴和檢查。`efd485f` 以錄製身分隔離舊版來源。`788ec6c` 分開兩代場景。`3af2758` 和 `c55e513` 核對訊息及跨程序重建，保留原鎖。見 docs/INTEGRATION.md。
- `8c37c8b` 集中歷史指南，依賴原路徑的匯入與測試留在原位。docs/archive/rmuc2026/SHA256SUMS 的 137 項通過。原始碼壓縮包及本機資料只留在原工作區。

本機發布副本通過 32 項契約、151 項 CI 選測及 187 項擴展測試。原 18 項亦獨立重驗，有重疊，不能加總。首次按固定子倉版本補入錄製與場景後，原 18 項僅 6 項通過，2 項失敗、10 項準備錯誤。原因為固定版缺 ASM2 目錄和歷史場地路徑失效。補上本機 ASM2 版本與素材、將舊絕對路徑映射到原場地，並以唯讀掛載保留離線包的目錄邊界後通過。沒有更改雜湊或放寬測試。先前工作目錄全測 976 項通過涉及其他修改，不能推論全新 clone 能直接重現。後續若要跨機驗證，需另處理模型、場地和私有錄製的交付來源。未執行閉環、硬體測試或部署。

# 工作樹提交與保留主倉工作 — 2026-12-11

使用者授權整理、提交f8b0工作樹，安全整合 /home/shiuhou/Projects/rm27_drones 的 astra/research，不覆蓋既有修改。兩者起點ca79f4c；源分支codex/rk3576-mission-integration-20261211。研究、硬體、機載和共用文件分組提交；舊實驗刪除為開始時已存在的狀態，已與主repo比對，同時保存備份，不新增原始資料刪除。

主repo123個變更檔與源工作樹135個變更檔已備份到源工作樹.agents/runs/merge-delivery-20261211（tar、manifest、diff、status）；Git refs/backup/rm27-main-before-20261211保存主倉WIP樹。主倉Non-RL有O14–O18等更晚內容，必須保留。子模組dirty內容不碰、gitlinks不更新；ignored日誌保持原位。

本輪驗證：Onboard 450 PASS／45 SKIP，Non-RL五個受影響測試檔430 PASS。廣域onboard+contracts初跑22 FAIL／587 PASS／55 SKIP／59 ERROR，含缺少ignored原始資料及來源身份／契約斷言，沒有以縮小範圍冒充全倉通過。原始SITL FAIL如下，沒有重新飛行或部署。

發布結果：00b44c5、bd69656、d08181b、b5b51d0 四個提交已快轉合入主repo astra/research；該分支之後並行收到Non-RL的50599af，已保留。13個預演衝突以保留既有主repo程式／測試及文件增量處理；主repo原first_flight與測試仍為未提交覆蓋，並未以源分支版本覆寫。新增simple_hover／MissionSteps已交付。
保留驗證通過：主repo檔案樹與解衝突後快照一致，子模組dirty狀態不變；備份後出現的M20交接段落也從實際stash還原。refs/backup/rm27-main-at-merge-20261211與stash d8c8a403b4237cb2393d1339d371fdd41619112a保持可回復；詳見.agents/runs/merge-delivery-20261211/verification.json及resolutions.json。
合併後檢查：Non-RL六測試檔433 PASS；機載五測試檔188 PASS／1 FAIL。失敗為既有reference_codec來源SHA與保存候選不符，reference_tracking、reference_codec和該test在合併前後byte-identical；未改來源鎖。沒有遠端push、硬體操作或新實飛。

下面保留本輪提交前最後的測試與資料交付內容，避免發布記錄取代實驗結論。

# RM27 往返SITL與架次資料保存 — 2026-12-11

## 本次任務
使用者要求執行下一步往返SITL，並詢問日誌、參數及結果在倉庫內的位置。本輪實際執行一次新進程PX4 SIH閉環，未操作RK1、未部署或更改真機參數。

## 實際測試與結果
配置configs/rk3576/roundtrip.json：相對起點升0.60m，停3s，沿初始設定航向前進1.2m、參考速度0.4m/s，停3s、返回、停3s、LAND。入口onboard.python.mission_sitl，共用MissionSteps，但使用獨立純位置起飛，不是simple_hover的高度斜坡／前饋。PX4 binary版本d550969466、1.17.0；原生SIH quadx質量1kg，模擬GPS/baro/mag，不是ASM2 142g或光流RK1。
唯一設定修改SIM COM_RC_IN_MODE=4以無RC模擬；MPC_TKO_RAMP_T=3、MPC_THR_HOVER=.5保持airframe值。端點127.0.0.1:14540，無硬體通訊。
實際結果FAIL，原summary passed=false。11.210s進入RECIPE/HOLD_HOME；到100s probe外層上限仍未連續合格3s，最長2.572964s。recipe期間水平估計相對目標最大偏差1.250158m、高度偏差0.261053m。未進入前進或返回，因此不能宣稱往返通過。數值為估計追蹤偏差，不是groundtruth物理誤差；未隔離感測噪聲／控制響應／對齊因素。
probe finally送LAND後另讀PX4 listener，確認landed=true、arming_state=1（上鎖）；清理結果另存，不覆寫原summary。該owned PX4程序已停止。trace mode UNKNOWN是pymavlink字串解析，另讀PX4實際nav_state=14／OFFBOARD；不能把UNKNOWN當作飛控沒有進入Offboard。

## 證據與來源
架次根目錄：artifacts/flights/sitl/roundtrip-20261211.lraWnBD4/
- mission/config.json、trace.jsonl、summary.json：當次配置與原始probe結果。
- log/2026-12-11/05_38_15.ulg：原始PX4日誌，logger關檔約25.6MB。
- px4-params.txt、px4-params-after.txt：param show -a完整可讀快照。
- px4-initial-parameters.json：ULog保存的901個initial parameters，不假稱與完整show快照相同或是可匯入.params。
- firmware.txt、sources.json、run.json：版本、source hash、環境與SIM-only修改。
- cleanup-landed.txt、cleanup-status.txt：任務退出後落地上鎖確認。
- analysis.json：衍生統計；manifest.json：保存檔案大小與SHA256。
原始param export嘗試不受此PX4 CLI支持，改用show -a並保留ULog參數；沒有偽造地面站匯出檔。

## 儲存規範
新架次按artifacts/flights/real與sitl分開，每趟唯一目錄。實機建議rk1/存config/trace/summary，px4/存原始ULog及地面站完整參數，另存run.json、sources、analysis、manifest。板端仍只先留部署目錄flight.*，目前沒有自動把RK1、ULog、參數一起同步回本地；缺失項必須明示。artifacts被Git忽略，不會隨push備份。舊資料未搬動。
規範更新onboard/MISSIONS.md；結果同步report.md、Onboard ROADMAP和唯一活動PLAN §0。

## 未驗證與下一步
81項軟體測試為前輪證據，此次沒有重跑；本輪實際是一次FAIL閉環。沒有新版實飛／光流／板端前饋驗證。下一步應選匹配控制與估測鏈的fixture，先核對估計、真值與位置setpoint的時序／frame，不能放寬原容差以取得PASS。Non-RL接觸／恢復與真實視覺接線仍不在此測試範圍。
