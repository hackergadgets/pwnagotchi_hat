# Pwnagotchi HAT 2.9.5.8 ARM64 离线依赖包

适用于已安装的 Pwnagotchi **2.9.5.8**：**Debian 13（trixie）、arm64、Python 3.13**。这是 HAT 的系统依赖补充包，配合完整 HAT 安装目录使用。

[English](README-EN.md)

本目录已直接内置在 GitHub 仓库及 `PwnagotchiHat_Install_File.zip` 中（同时在 GitHub Releases 提供独立分包 `PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip`）。旧版离线修补内容已合并到本文件夹，包括本地仓库时间兼容处理和 `util-linux-extra`，无需额外下载或覆盖补丁。

## 安装

保持整个 `dependencies-2.9.5.8-trixie-arm64` 目录（含 `pool/`、`Packages`、`Release` 与 `SHA256SUMS`）位于仓库根目录，在树莓派终端进入仓库根目录直接执行统一安装脚本（会自动检测并优先走离线安装）：

```bash
sudo bash ./install.sh --cn
```

若仅需单独安装系统依赖，也可直接运行：

```bash
sudo bash ./dependencies-2.9.5.8-trixie-arm64/install-offline.sh
```

依赖安装器会检查系统版本、架构与 Python ABI，并核对文件 SHA-256。它只安装检查中缺少的组件；已有工具和可正常导入的 Python 模块会保留。APT 使用本文件夹的临时本地软件源解析依赖，不需要互联网，也不改写系统软件源配置。这个本地源设置了 `check-date=no`，设备时间落后时也能读取已校验的离线仓库。若遇到包冲突，安装会停止，不自动移除现有软件。

`pool/` 中包含所需依赖的递归 `Depends` / `Pre-Depends` 包，以及部分系统基础库，供 APT 按需选择。请使用上面的入口，不要将整个目录中的 `.deb` 一次性强制安装。

## 主要组件

| 组件 | 软件包 |
| --- | --- |
| RTC 设备树编译与动态覆盖 | `device-tree-compiler`、`libfdt1`、`raspi-utils-dt`、`libdtovl0` |
| I2C 命令和电源板通信 | `i2c-tools`、`libi2c0`、`python3-smbus`、`python3-smbus2` |
| GPS 串口 | `python3-serial` |
| `RPi.GPIO` 兼容接口 | `python3-rpi-lgpio`、`python3-lgpio`、`liblgpio1` |
| RTC 时间与定时开机工具 | `util-linux-extra`（`hwclock`）、`util-linux`（`rtcwake`） |
| USB 检查、网络和模块管理 | `usbutils`、`iproute2`、`kmod` |
| I2C 系统配置与 ZIP 解压 | `raspi-config-core`、`unzip` |

官方 2.9.5.8 镜像使用 `rpi-lgpio` 提供 GPIO 接口，因此本包沿用该方案。`python3-rpi.gpio` 与 `python3-rpi-lgpio` 不能同时安装。旧目录 `i2c-packages/` 中的 `armhf` 包不适用于这台 ARM64 设备。

## 遇到仓库时间错误

旧版安装器可能报 `Release file ... is not valid yet`。这表示树莓派系统时间早于本地仓库的生成时间。新版只对本次临时 `file:` 源关闭日期检查，索引和软件包 SHA-256 检查继续生效，系统其他软件源不受影响。

已有旧版依赖目录时，使用统一 ZIP 解压出的完整 `dependencies-2.9.5.8-trixie-arm64` 文件夹更新，再重新执行 `sudo bash ./install-offline.sh`。保持安装脚本、本地索引、`pool/` 和 `SHA256SUMS` 来自同一个完整版本。

本地源的兼容处理不会校准系统时间。安装成功后，可在联网时启用时间同步，或在断网时手动设置实际时间；确认系统时间正确后再按用户指南写入 RTC。

## 检查安装结果

```bash
command -v dtc i2cdetect i2cset i2ctransfer hwclock rtcwake lsusb dtoverlay
python3 -c 'import smbus, smbus2, serial, RPi.GPIO; print("HAT dependencies OK")'
```

以上检查针对系统 Python。若插件日志仍提示缺少 `serial`，而上述检查通过，需检查 Pwnagotchi 服务实际使用的 Python 环境：

```bash
sudo systemctl cat pwnagotchi
head -n 1 "$(command -v pwnagotchi)"
```

本包另附 `wheels/pyserial-3.5-py2.py3-none-any.whl`，供独立虚拟环境离线安装。先将下面的 `hat_python` 改为服务实际使用的虚拟环境 Python 绝对路径，再在本依赖目录内执行：

```bash
hat_python=/opt/pwnagotchi/bin/python
sudo "$hat_python" -m pip install --no-index --find-links ./wheels pyserial==3.5
```

这里的虚拟环境路径只是示例；系统 Python 依赖由上面的离线安装器管理。

## 文件与来源

- `manifest.json`：每个 `.deb` 的包名、版本、架构、下载 URL 和官方索引 SHA-256。
- `SHA256SUMS`：传输后完整性校验清单。
- `Packages`、`Packages.gz`、`Release`：本地 APT 索引。
- `wheels/manifest.json`：额外 pyserial wheel 的来源与 SHA-256。

`.deb` 来自 [Debian trixie](https://deb.debian.org/debian/dists/trixie/)、[Debian trixie-security](https://security.debian.org/debian-security/dists/trixie-security/) 和 [Raspberry Pi trixie](https://archive.raspberrypi.com/debian/dists/trixie/)。下载文件逐一核对官方包索引中的大小与 SHA-256，索引同时与对应 `InRelease` 的 SHA-256 对照。额外 wheel 来自 [PyPI pyserial 3.5](https://pypi.org/project/pyserial/3.5/)。
