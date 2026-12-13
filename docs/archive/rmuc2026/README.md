# RMUC2026 實驗封存

2026-12-13 · 主倉 `95cbd88` 加封存時的工作目錄修改 · Python 3.12 / MuJoCo 3.12.0

[歷史指令與結果](guide.md) · [實驗說明](../../../rm27/experiments/aggressive_contact/README.md) · [其他歷史項目](../../LEGACY_COMPONENTS.md) · [現行入口](../../../START_HERE.md)

這裡保存 180 g 機型的接觸與恢復實驗，包括獨立場景、全場、Teacher、Distillation、Phase 3–5。
早期機庫 S0 與路線的指令也在指南中，實作仍由 Sim 管理。新研究由
[Non-RL](../../../components/rm27_non_rl/README.md) 和 [Sim](../../../components/rm27_sim/README.md) 維護。

## 範圍與依賴

- [清單](SHA256SUMS)逐檔記錄封存時的程式、設定、11 份測試、8 份研究報告及研究依賴檔。包含歸檔前已修復的場景選擇。歷史批次的精確版本仍以各自保存的 provenance、輸入及來源快照為準。
- 保留 `rm27/experiments/aggressive_contact/` 原路徑。機載傳輸測試直接匯入 `teacher_interface.RateThrust`，`model.py` 依檔案位置尋找根目錄，`evidence.py` 以原路徑收集來源和 Git 差異。
- 場景使用 [RMUC2026 設定](../../../components/rm27_sim/configs/base_target_rmuc2026.json)。現行 `configs/base_target.json` 指向 RMUC2027。請保持兩者分開。共用 Sim 封存時位於 `99db717` 加本機修改，`components/rm_uav_mujoco` 為相容連結。
- [場地設定](../../../configs/contact_arena.json)鎖定場地版本 `67c13270e213cf3f69da2619e349eed273432330` 和兩份場景 XML。完整場景另需 `artifacts/dock-final/scene.xml`、機庫匯出及場地網格與材質。獨立場景需 `artifacts/isolated-dock-base-20260916-v6/scene.xml`。舊 XML 含絕對路徑，移機時須逐項核對。缺件或指紋不符時先找回原件。
- 歷史渲染、資料集、checkpoint、訓練及 SITL 所用韌體與參數依各報告保留。這些資產、原始 CAD、完整場地及錄製未收進原始碼包。模擬結果限於原機型與原場景。

本次封存核對了清單 137 項及兩份場景 XML。完整主倉相關測試 74 項通過。
空目錄解包測試 73 項通過，原有全場組裝測試因缺少本機場景跳過。未重跑歷史訓練、SITL 或實飛。

## 在完整主倉驗證

從主倉根目錄執行。校驗失敗時先檢視差異，保留原清單。測試結果須查看跳過項，缺少全場 XML 時原有組場測試會跳過。

```bash
set -e
P=/home/shiuhou/venvs/mujoco/bin/python
sha256sum --check --quiet docs/archive/rmuc2026/SHA256SUMS
"$P" -m rm27.experiments.aggressive_contact --help
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$P" -m pytest -p no:cacheprovider -q -rs tests/test_aggressive_contact.py tests/test_contact_*.py
```

## 從本機原始碼包獨立核對

本機封存包位於忽略的 `artifacts/`，另帶有當時的 Sim Python 來源和相容轉接檔，保留相對連結。從主倉執行以下命令，在新目錄檢查包內檔案與不依賴原場地的測試。完整場地組裝需在具備上述原始資產的主倉核對。封存包不含 Git 歷史或 Python 環境。指南中的文件連結以完整主倉為準。

```bash
(
  set -e
  cd artifacts/reviews/archive-20261213.95RCbZ5X
  sha256sum -c rmuc2026-source.tar.gz.sha256
  out=$(mktemp -d)
  tar -xzf rmuc2026-source.tar.gz -C "$out"
  cd "$out"
  sha256sum --check --quiet docs/archive/rmuc2026/SHA256SUMS
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /home/shiuhou/venvs/mujoco/bin/python -m pytest -p no:cacheprovider -q -rs tests/test_aggressive_contact.py tests/test_contact_*.py
)
```
