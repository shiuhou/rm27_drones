# RM27　RK3576 機載任務與 ASM2 降落修正　2026-12-28

## 發布範圍

本次將機載任務編排與驗證工具發至 GitHub main。基底為 `934981c`，任務實作為 `29ab3f1`，ASM2 修正為 `175ce26`。本次只發布原始碼、設定、測試、CI 和說明。工作站保留同期 Non-RL、Tracking、硬體資料、原始日誌和研究用模擬資產。沒有更動子倉版本、操作硬體、寫入飛控或部署。

任務從 [onboard/mission](onboard/mission) 進入。配方放在 [configs/rk3576](configs/rk3576)，動作在 [actions.py](onboard/python/actions.py)，步驟執行在 [mission_steps.py](onboard/python/mission_steps.py)。十種動作可組成懸停、前進、往返、自訂、航點和綠燈前停留任務。機載程式透過 PX4 Offboard 發送位置目標。Non-RL 目前只讀回放，未取得飛行控制權。[操作索引](onboard/MISSIONS.md)列出試跑、回放、比較和打包方法。

## 本次重驗

- 隔離副本補齊本機 PX4 轉接程式、原生偵測器和錄製後，Onboard 測試 678 項全過。可攜 CI 本機重現通過 32 項單元測試、269 項 pytest。缺少 reference-04 的一項跳過，補入本機錄製後同組 pytest 270 項全過。測試另有 jsonschema 舊介面棄用警告。
- 六條合成任務通過。九種故障反應都符合預期，其中八次原任務仍失敗。六份設定預設關閉執行，本機包清單 SHA-256 為 `d384012609a6e490edd57d6a296aeac802de52ce6322d0fcba9a3827046c6af3`。
- 發布證據保存在工作站 `artifacts/reviews/onboard-main.Flp2xE3Z/`。可核對 `onboard-full.log`、`ci-final.log`、`final-with-fixtures.log`、`final-routes/` 和 `final-faults/`。遠端執行狀態見 [GitHub Actions](https://github.com/shiuhou/rm27_drones/actions/workflows/offline-checks.yml)。

## 先前閉環與日誌證據

以下結果來自 12 月 27 日的工作目錄。此次發布核對程式版本和測試，沒有重跑飛行。詳細條件與失敗紀錄見 [Onboard 路線圖](onboard/.agents/docs/ROADMAP.md)。

- G0–G6 的五套舊配方對照了 1,884 筆快照及 2,177 次模擬呼叫。Non-RL reference-04 只讀回放 150 筆一致。原生 PX4 SIH 的具名與自訂往返共 12/12 趟通過。每段要求水平、高度真值誤差同時各不超過 0.15 m 且連續至少 3 秒，先前 2.94 秒的結果保留失敗。證據在 `artifacts/reviews/onboard-g0-g6.QnL9spV4/`。
- 在 MuJoCo 3.12.0、ASM2 v1.0.0 和 PX4 `d6f12ad` 的模擬中，接地後向下速度需求原本受限。[模擬入口](rm27/experiments/asm2_mission.py) 將該實例的 `MPC_Z_VEL_MAX_DN` 從 0.30 改為 0.70 m/s，保留慢降前饋 0.10 m/s 和 20 秒超時。六套任務的 11 趟重驗全部通過，從請求降落至確認落地上鎖最慢由 19.352 降至 16.800 秒。光流中斷 7 秒仍判任務失敗。綠燈使用合成方位，沒有相機辨識驗收。見 `artifacts/reviews/asm2-landing.kTqMJ5CP/`。
- ASM2 持續接地至低推力的中位數為 5.324 秒。30 份不重複真機 ULog 中，三趟可比較的 AUTO_LAND 從近地低速至重建低推力門檻分別為 2.40、2.49、1.96 秒。真機缺物理接地真值，三趟有漏記，兩趟後段有停機操作。無法由此推定真機接地至自動上鎖時間。見 `artifacts/reviews/real-landing.pzfMQPBB/`。

下一個決策是是否另行安排 RK3576 板端驗證。現有證據不足以推定實機可靠度或把 ASM2 模擬參數移至飛控。
