# 离线依赖包说明（`v2.9.5.8` ARM64 / Debian 13 Trixie）

[返回主用户指南](../README_CN.md) · [English](offline-deps.md)

适用于 **Pwnagotchi `2.9.5.8`（Debian 13 `trixie`、`arm64`、Python 3.13）** 在树莓派**未联网 / 未开启网络共享（ICS）**时的纯离线依赖安装。

---

## 1. 获取方式（仓库已直接内置）

- **直接从 GitHub 仓库获取（最方便）**：本仓库已直接包含 [`dependencies-2.9.5.8-trixie-arm64/`](../dependencies-2.9.5.8-trixie-arm64/) 目录，无论使用 `git clone` 还是 GitHub **Code → Download ZIP**（`pwnagotchi_hat-main.zip`），解压后即可直接纯离线安装。
- **从 [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) 获取带版本号的归档包**：
  - 完整归档包：[`PwnagotchiHat_Install_File.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Install_File.zip)
  - 独立离线依赖分包：[`PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip)

所有历史离线修复（包括树莓派系统时间落后时的 `check-date=no` 兼容以及 `hwclock` 所需的 `util-linux-extra`）均已合并，无需额外补丁。

---

## 2. 安装方式

### 方式一：使用统一一键脚本（推荐）

确保 `dependencies-2.9.5.8-trixie-arm64/` 位于仓库或解压目录内（使用 `PwnagotchiHat_Install_File.zip` 时默认已在其中），直接执行：

```bash
sudo bash ./install.sh --cn
```

脚本会自动识别 `./dependencies-2.9.5.8-trixie-arm64/install-offline.sh` 并优先走离线安装。也可显式指定路径：`sudo bash ./install.sh --cn --offline --deps-dir /路径/dependencies-2.9.5.8-trixie-arm64`。

### 方式二：仅运行离线依赖安装器

```bash
sudo bash ./dependencies-2.9.5.8-trixie-arm64/install-offline.sh
```

**切勿**手工对 `pool/` 下全部 `.deb` 执行 `dpkg -i`。脚本会校验系统架构、Python ABI 和 `SHA256SUMS`，再通过临时本地 `file:` APT 源仅补齐缺失组件，不会改写系统原有软件源配置。

---

## 3. 包含的主要组件

| 用途 | 软件包 |
| --- | --- |
| RTC 设备树编译与动态覆盖 | `device-tree-compiler`、`libfdt1`、`raspi-utils-dt`、`libdtovl0` |
| I²C 工具与 HAT 电源板通信 | `i2c-tools`、`libi2c0`、`python3-smbus`、`python3-smbus2` |
| GPS 串口采集 | `python3-serial` |
| `RPi.GPIO` 兼容接口 | `python3-rpi-lgpio`、`python3-lgpio`、`liblgpio1` |
| RTC 与定时开机 | `util-linux-extra`（`hwclock`）、`util-linux`（`rtcwake`） |
| USB 与网络管理 | `usbutils`、`iproute2`、`kmod` |
| 系统辅助工具 | `raspi-config-core`、`unzip` |

> `python3-rpi-lgpio` 与 `python3-rpi.gpio` 冲突，请勿同时安装。

---

## 4. 验证与虚拟环境补包

检查系统 Python 依赖：

```bash
command -v dtc i2cdetect i2cset i2ctransfer hwclock rtcwake lsusb dtoverlay
python3 -c 'import smbus, smbus2, serial, RPi.GPIO; print("HAT dependencies OK")'
```

若 Pwnagotchi 服务运行在独立虚拟环境中且日志仍提示缺少 `serial`，可使用包内自带的 wheel 离线补装（将 `hat_python` 替换为服务实际使用的解释器路径）：

```bash
hat_python=/opt/pwnagotchi/bin/python
sudo "$hat_python" -m pip install --no-index --find-links ./dependencies-2.9.5.8-trixie-arm64/wheels pyserial==3.5
```

安装完成后，请校准系统时间再写入 RTC（`sudo hwclock -w -f /dev/rtc0`）。
