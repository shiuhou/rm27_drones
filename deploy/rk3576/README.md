# RK3576 P0／P1 部署

YR7635／自製 V0 載板的系統接入與 AIC SDIO Wi-Fi 配置，先看
[新板重做手冊](carrier_v0/README.md)。這是 BSP／硬體準備，與下列 Onboard
應用程式部署分開；現階段使用 SSH，Type-C 由硬體組改版。

## 在 PC 建置與 staging

先按 [Onboard README](../../onboard/README.md) 完成主機測試。交叉編譯使用
AArch64 Linux C++17 工具鏈及相容板端 ABI 的 sysroot。Debian 12 x86_64
可用 Bookworm 的 `g++-aarch64-linux-gnu` 與 `libjsoncpp-dev:arm64`
（APT 已啟用 arm64 套件來源）。明確指定 ARM64 依賴路徑，並使用新 build 目錄。

視覺組收到的 source-only review 包不是 ARM64 部署包。沒有 `.git` 時，
configure 必須顯式加 `-DRM27_SOURCE_MANIFEST="$PWD/SOURCE_MANIFEST.json"`，
由建置工具核對交付原碼並保留來源 revision／manifest hash；身份一律為 development。
重現需保留完整原碼包和 manifest，不能用 source-inputs 子集冒充完整 Git checkout。
PC 閱讀、主機建置與測試不需要執行本頁後面的板端 install 或啟動 service。

```bash
mkdir -p artifacts
work=$(mktemp -d "$PWD/artifacts/onboard-arm64.XXXXXX")
cmake -S onboard -B "$work/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/deploy/rk3576/aarch64-linux-gnu.cmake" \
  -DJSONCPP_INCLUDE_DIR=/usr/include/jsoncpp \
  -DJSONCPP_LIBRARY=/usr/lib/aarch64-linux-gnu/libjsoncpp.so
python3 deploy/rk3576/release.py package --build "$work/build" --out "$work/package"
```

替換 `CMAKE_TOOLCHAIN_FILE` 可使用已配對的其他 ARM64 sysroot。ARM64 Linux
原生建置可省略交叉工具鏈，源碼仍由 PC 管理。每個 build 目錄同時只執行一次建置或打包。

[install.cmake](install.cmake) 是 Runtime 安裝清單。打包會重建目標、透過
CMake 安裝至新的 `package/staging/`，核對 ELF64/AArch64、RPATH／RUNPATH、
配置內容與來源雜湊，並記錄動態載入器和依賴。staging 包含以下三個檔案。

| 路徑 | 用途 |
|---|---|
| `bin/rm27-onboard` | C++ 診斷執行檔 |
| `configs/onboard.json` | 版本預設配置 |
| `manifest.json` | 版本、建置來源、依賴、ABI、payload SHA-256 與模式 |

同目錄的 `rm27-onboard-arm64-*.tar.gz` 只包含上述三檔，外部 `.sha256`
校驗整包。development 版本另外保留 PC 端的
`*-source-inputs.tar.gz`，對應 manifest 的輸入檔案雜湊，含本輪新增／修改的
建置輸入。重現時取 manifest 記錄的根 revision，再覆蓋相對路徑相同的輸入；
自訂 toolchain 置於封存的 `toolchain/` 下，依其路徑與實際工具鏈重建。
編譯器和 JsonCpp 由建置環境供應。P0 不依賴 component runtime 或模型。

## 板端安裝與檢查

用已有 SSH 目的地傳送部署包、`.sha256` 以及
[release.py](release.py) 到板端暫存區。板端需要 Python ≥ 3.8 執行安裝，
以及 manifest 的 ELF 載入器、共享庫與符號版本。標準 Bookworm 範例動態
連結 JsonCpp，對應套件為 `libjsoncpp25`。按實際 manifest 核對依賴，
沿用板端既有系統庫與 BSP。

從板端暫存區使用具備 `/opt/rm27` 寫權限的帳號執行。將下列 `archive`
換成傳入的確切檔名。

```bash
archive='rm27-onboard-arm64-onboard-<release-id-suffix>.tar.gz'
sha256sum -c "$archive.sha256"
python3 ./release.py install "$archive"
cd /tmp
/opt/rm27/current/bin/rm27-onboard --version
/opt/rm27/current/bin/rm27-onboard doctor
```

安裝器驗證 manifest、檔案 hash 與模式，在暫存 release 中實際執行版本與
doctor 檢查，通過後才切換 `/opt/rm27/current`。同一包可重跑。若 ELF
載入器、庫或 ABI 有問題，錯誤包含 loader／程序的失敗原因。留存上一個
可用 release 供回退。正式執行時只需要安裝內容和系統依賴。
`install --prefix PATH` 可用於 ARM64 隔離驗證；PC staging 由
`package` 產生。有效的板端 Debug 修正須回 PC 重建再部署。

## ONB-P1 監看部署

RK3576 是唯一機載部署平台。後續 build 從 `components/rm27_tracking_rk3576/`
取得 Python 影像管線和 Linux detector。已驗收 P1 依原 release manifest 與
封存源碼重現。

P1 使用 Debian 12 的 `python3-opencv`、`python3-numpy` 和板端 OpenCV C++
庫。驗證版本為 OpenCV 4.6.0、NumPy 1.24.2。PC 管理建置輸入，板端可用
獨立暫存工作區原生編譯 detector，再將執行檔取回 PC 組裝。

1. 在隔離的 ARM64 建置工作區保留 Tracking 元件 `detector/` 的相對布局。
   從元件根目錄使用 Debian 12 ARM64 OpenCV 開發檔建置 `dart_rgb_stream`，
   取回 PC。manifest 記錄同一 Tracking 元件的 revision、輸入和 ELF hash。

   ```bash
   cmake -S detector/tools/video_replay -B detector/build/video-replay -DCMAKE_BUILD_TYPE=Release
   cmake --build detector/build/video-replay --target dart_rgb_stream
   ```

2. 從固定的 `pymavlink==2.4.49` wheel 取
   `pymavlink/dialects/v20/common.py` 與該 wheel 的
   `pymavlink-2.4.49.dist-info/licenses/COPYING`，分別保存成
   `rm27_mavlink.py`、`pymavlink-COPYING`。版本與取用檔案的 SHA-256
   由 build input 及 manifest 識別。生成的 dialect 可獨立載入，純 Python CRC
   可用於沒有 fastcrc 的板端。
3. 以相同 ARM64 CMake 命令建置，另加
   `-DRM27_MONITOR=ON -DRM27_DETECTOR_BINARY="$detector_elf" -DRM27_MAVLINK_DIR="$dialect_dir"`。
   沿用 `release.py package` 與 `release.py install`。啟用 release 前會執行
   基本診斷與 `check-monitor`。正式執行不需要板端建置目錄。

核對 PC 交付包和板端實際安裝時，可用下列指令。先在 PC 的包目錄核對封存檔，
再在 RK3576 從 release 目錄核對 ELF 和 manifest 所列的 payload。

```bash
sha256sum -c "$archive.sha256"
tar -tzf "$archive"
```

```bash
release=$(readlink -f /opt/rm27/current)
cd "$release"
bin/rm27-onboard --version
bin/rm27-onboard check-monitor
for elf in bin/rm27-onboard bin/dart_rgb_stream; do
  readelf -h -l -d "$elf"
  ldd "$elf"
done
dpkg-query -W libc6 libopencv-core406 libopencv-imgproc406 python3-opencv python3-numpy
python3 - <<'PYVERIFY'
import hashlib
import json
from pathlib import Path

manifest = json.loads(Path("manifest.json").read_text())
print(manifest["release_id"], manifest["build"]["revision"])
print(json.dumps(manifest["build"]["components"], indent=2))
for name, entry in manifest["files"].items():
    digest = hashlib.sha256(Path(name).read_bytes()).hexdigest()
    if digest != entry["sha256"]:
        raise SystemExit(f"payload hash mismatch: {name}")
print(f"Verified {len(manifest['files'])} payload files")
PYVERIFY
```

PC 上的 PX4 SIH 可使用既有 `px4_sitl_default` build。下面的 instance
使用 system ID 22，將 `$board_ip` 設成已確認的 RK3576 端點。先在 PC
使用獨立 `$sitl_run` 目錄啟動模擬器，再從另一個 shell 加入專用鏈路。

```bash
PX4_SIM_MODEL=sihsim_quadx PX4_SIM_SPEED_FACTOR=1 \
  "$px4_build/bin/px4" "$px4_build/etc" -w "$sitl_run" -i 21 -d
"$px4_build/bin/px4-mavlink" --instance 21 start \
  -u 14680 -o 14681 -t "$board_ip" -r 20000 -m onboard
"$px4_build/bin/px4-mavlink" --instance 21 stream -u 14680 -s ATTITUDE -r 10
"$px4_build/bin/px4-mavlink" --instance 21 stream -u 14680 -s LOCAL_POSITION_NED -r 5
"$px4_build/bin/px4-mavlink" --instance 21 stream -u 14680 -s SYSTEM_TIME -r 2
```

在板端本機配置設定 `bind=["板端 IPv4",14681]`、
`peer=["PC IPv4",14680]`、`system=22`、`component=1`。保持模擬來源與
實體相機分離。前景操作見 [Onboard README](../../onboard/README.md#onb-p1-monitor)。

P1 release 在 `share/rm27-monitor.service` 提供 systemd unit。
它需要 `/etc/rm27/monitor.json` 的本機配置，結果保存在
`/var/lib/rm27-monitor/` 各次執行的目錄。需要服務時可將 unit 複製到
`/etc/systemd/system/` 後用 `systemctl daemon-reload`、
`systemctl start rm27-monitor` 操作。部署時不啟動服務。
