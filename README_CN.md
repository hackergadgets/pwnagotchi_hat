# Pwnagotchi HAT 用户指南

[English](README.md) · **简体中文**

Pwnagotchi HAT 为 Raspberry Pi Zero 系列提供 UPS 电池供电、双星座 GPS 定位、带定时开机的 RTC 时钟、双频 Wi-Fi / 蓝牙和 USB 扩展功能，适合随身携带与离线使用。

> **推荐环境**：**Raspberry Pi Zero 2 W** + **jayofelony Pwnagotchi `v2.9.5.8` 64 位（`arm64`）镜像**。

[5 分钟快速上手](#quick-start) · [硬件与装配](#hardware-assembly) · [USB 模式与连接](#usb-modes) · [日常使用](#daily-use) · [手动分步配置](#manual-setup) · [常见问题](#faq) · [进阶文档导航](#documentation-hub)

![Pwnagotchi HAT 整体展示图](image/pwnagotchi-hat-hero.jpg)

---

## 产品功能与兼容机型

- **UPS 供电**：向树莓派提供 5V 电源，支持边充边放、屏幕与 Web 电量/电压显示，以及软件关机后自动断电。
- **GPS 定位**：支持 GPS + 北斗或 GPS + GLONASS 双星座、有源天线与 PPS 输出（`GPIO6`）。通过内部 USB 串口（`/dev/pwnagotchi-gps`）连接，不占用树莓派 40 针硬件 UART（`GPIO14/15`），保留 UART 用于独立串口控制台。
- **双频 Wi-Fi / 蓝牙**：板载 M7921AU1 模块，支持 2.4 GHz / 5 GHz Wi-Fi 与外置双天线（蓝牙使用板载天线）。
- **四口 USB HUB**：内部占用两口（GPS 与无线模块），外部引出 USB-A 和 USB-C 各一口（两外设口合计电流上限 1A，建议单口不超过 500mA）。
- **RTC 时钟**：内置 PCF85063A 与可充电备用电池，支持离线计时和闹钟定时开机。

| 树莓派机型 | 已验证的 Pwnagotchi 镜像版本 | USB 模式切换方式 |
| --- | --- | --- |
| **Raspberry Pi Zero 2 W（推荐、本文演示）** | **`2.9.5.8` 64 位（本文演示）**；另已验证 `2.9.5.6`、`2.9.5.5`、`2.9.5.4`（64 位） | 硬件原生 OTG（无需额外守护进程） |
| Raspberry Pi Zero | `2.9.5.4`（32 位）；`2.9.5.6`（32 位） | 独立 USB 适配服务（见 [Zero USB 指南](docs/usb-zero-guide-cn.md)） |
| Raspberry Pi Zero W | `2.9.5.4`（32 位）；`2.9.5.6`（32 位） | 独立 USB 适配服务（见 [Zero USB 指南](docs/usb-zero-guide-cn.md)） |

**Zero、Zero W、Zero 2 W 共用同一套 HAT MCU 固件。**

---

<a id="hardware-assembly"></a>

## 硬件接口与装配

### 接口、按键与指示灯

两个 USB-C 接口用途不同，请按功能连接：

| 接口或标识 | 用途 |
| --- | --- |
| **供电 / OTG USB-C（`CHG-USB`）** | 给 HAT 供电与电池充电；OTG 模式下连接电脑通过 USB 网络登录 SSH / Web；进入 IAP 固件升级模式也使用此接口 |
| **HUB 扩展 USB-C / USB-A** | HUB 模式下连接外设（两扩展口合计限流 1A，建议单口 ≤ 500mA） |
| **JST-PH 电池接口** | 连接匹配的锂电池包，或连接选配的 18650 电池板 |
| **GPS / Wi-Fi 天线接口** | 1× GPS 有源天线接口；2× Wi-Fi 外置天线接口 |
| **`PWR` 按键** | 长按约 2 秒并松开以开机；开机状态下长按约 2 秒确认触发**无损安全关机**（I²C 通知树莓派先关机，MCU 默认延时 8 秒后断电，秒数可自定义并存 Flash 掉电记忆） |
| **`USB` 按键** | 长按并松开以切换 HUB / OTG 模式（切换约 8 秒）；断电后按住上电进入 [IAP 固件升级模式](docs/iap-firmware-update-cn.md) |
| **指示灯** | **绿灯**：电源（关机倒计时闪烁） · **蓝灯**：HUB 模式 · **黄灯**：OTG 模式 · **红灯**：电源反接报警（请立即断电纠正正负极！） |

![pwnagotchi-hat 背面接口图](image/board-02-annotated.jpg)
![pwnagotchi-hat 正面接口图](image/board-01-annotated.jpg)

### 装配步骤

> **装配前请务必断开电池与全部 USB 供电。**

1. 将 HAT 放在树莓派下方，对齐固定孔和弹簧针触点，用配套螺丝固定。
2. 接好 GPS 天线和 Wi-Fi 外置天线，确认线材不被螺丝或板件压迫。
3. *（选配）* 若使用显示屏，按显示屏说明安装在树莓派上方。
4. 接入 JST-PH 锂电池包，或将选配的 **18650 电池板** 固定在 HAT 下方并按极性装入匹配的 18650 电池。
5. 长按 `PWR` 约 2 秒并松开，等待树莓派启动。

![大致装配示意图](image/hardware-install-proview.jpg)
![实物安装侧面示意图](image/hat-install.jpg)
![电池 JST 接口供电示意](image/battery-in.jpg)
![18650 电池板安装示意图](image/18650-install.jpg)
![IPEX（U.FL）天线接线示意图](image/pcie-board.jpg)

---

<a id="quick-start"></a>

## 5 分钟快速上手

### 第一步：烧录 Pwnagotchi 镜像并启用 USB 网络

1. 从 [jayofelony Pwnagotchi v2.9.5.8 发布页](https://github.com/jayofelony/pwnagotchi/releases/tag/v2.9.5.8) 下载 `pwnagotchi-64bit-2.9.5.8.img.xz` 并烧录到 microSD 卡（Zero / Zero W 请按兼容表选择 32 位镜像）。
2. 在电脑上打开 microSD 卡启动分区（通常名为 `bootfs`），备份后核对 USB OTG 启动配置：
   - 在 `config.txt` 的有效 `[all]` 段中确认有 `dtoverlay=dwc2`（或 `dtoverlay=dwc2,dr_mode=otg`）：
     ```ini
     [all]
     dtoverlay=dwc2
     ```
   - **Pwnagotchi `v2.9.5.4+`（含 `v2.9.5.8`）**：镜像已内置并启用 `rpi-usb-gadget`（`rpi-usb-gadget-ics.service`），**无需**手动在 `cmdline.txt` 中追加 `modules-load=dwc2,g_ether`。
   - **仅未使用 `rpi-usb-gadget` 的旧版传统镜像**：在 `cmdline.txt` 原有单行中（通常在 `rootwait` 后加一个空格）加入 `modules-load=dwc2,g_ether`（保持单行，若已有 `modules-load=` 则合并模块列表）。
3. 安全弹出卡后开机，将 HAT 切到 **OTG 模式（黄灯）**，用支持数据传输的线连接 **供电 / OTG USB-C（`CHG-USB`）** 与电脑。
4. 通过 USB SSH 登录树莓派（演示镜像 USB Gadget SHARED 模式下通常为 `ssh pi@10.12.194.1`，详见 [USB 网络地址说明](#usb-network-addresses)）。

### 第二步：选择安装方式（在线 / GitHub 直下 ZIP / 纯离线 ZIP）

新版统一一键安装脚本（`install.sh`）全程只需通过 **USB OTG SSH 执行（无需焊接或连接串口）**。仓库已直接内置 `2.9.5.8` arm64 离线依赖包与 `IAP/` 升级工具，脚本会自动备份并安全补全 `config.txt` 和 `/etc/pwnagotchi/config.toml`（不覆盖已有配置）、自动识别本地离线包或联网 `apt` 安装依赖、编译安装 RTC 设备树、部署插件（`plugin/pwnagotchihat.py`）、配置 GPS 设备规则和 `power-shutdown`、让你选择安装 **长按 `PWR` 安全关机监听**（默认独立 `systemd` 服务，也可改选插件内置监听），并可**按需一键安装 MT7921 蓝牙原生 `dwc2` 持久化修复**及启用 Pwnagotchi 内置 `bt-tether` 插件。

| 使用场景 | 推荐路线 |
| --- | --- |
| **树莓派已共享网络 / 已联网** | **路线 A（`git clone`）** — 一条命令拉取，已内置离线依赖包与 IAP 工具，后续可用 `git pull` 一键更新 |
| **电脑下载、树莓派纯离线安装（最省心）** | **路线 B（GitHub 直接 Download ZIP）** — 点击 **Code → Download ZIP** 下载 `pwnagotchi_hat-main.zip`，已完整内置 `2.9.5.8` 离线依赖包与 IAP 软件，传到树莓派解压即装 |
| **需要固定版本号的发行归档** | **路线 C（Releases 归档包）** — 从 [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) 下载带校验和的 `PwnagotchiHat_Install_File.zip` 或独立 IAP / 依赖分包 |

#### 路线 A：在树莓派上 `git clone` 安装（树莓派可联网时）

在**树莓派终端**执行：

```bash
git clone --depth 1 https://github.com/hackergadgets/pwnagotchi_hat.git
cd pwnagotchi_hat
sudo bash ./install.sh --cn
```

#### 路线 B：GitHub 页面直接下载 ZIP（`Code → Download ZIP`，支持纯离线安装！）

1. 在电脑上直接下载 [`pwnagotchi_hat-main.zip`](https://github.com/hackergadgets/pwnagotchi_hat/archive/refs/heads/main.zip)（或在 [GitHub 仓库首页](https://github.com/hackergadgets/pwnagotchi_hat) 点击 **Code → Download ZIP**），通过 SFTP 传到树莓派（仓库已直接内置 `dependencies-2.9.5.8-trixie-arm64/` 离线依赖包与 `IAP/` 升级工具，**无需树莓派联网**）。
2. 在**树莓派终端**解压并执行同一条安装命令（脚本会自动检测并走离线安装）：

```bash
unzip pwnagotchi_hat-main.zip
cd pwnagotchi_hat-main
sudo bash ./install.sh --cn
```

#### 路线 C：GitHub Releases 归档包（带版本号与 SHA-256 校验）

1. 在电脑上从 [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) 下载 [`PwnagotchiHat_Install_File.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Install_File.zip)（与仓库内容一致，附带 `SHA256SUMS.txt`；也可单独下载 `PwnagotchiHat_IAP_Firmware_v3.zip` 或 `PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip`）。
2. 通过 SFTP 将 `PwnagotchiHat_Install_File.zip` 传入树莓派，解压并执行：

```bash
unzip PwnagotchiHat_Install_File.zip
cd PwnagotchiHat_Install_File
sudo bash ./install.sh --cn
```

*（向下兼容提示：执行 `sudo bash ./HG-install.sh` 与 `sudo bash ./install.sh --cn` 等效；如需英文提示运行 `sudo bash ./install.sh` 或 `sudo bash ./HG-install-en.sh`。运行 `sudo bash ./install.sh --help` 可查看 `--dry-run`、`--skip-config`、`--online`、`--offline`、`--keep-onboard-wifi` 等进阶参数。）*

### 第三步：重启并验证

1. 在脚本结尾提示重启时输入 `y`（或手动执行 `sudo reboot`）。
2. 重启后在浏览器打开 HAT 状态页（按实际 IP 替换）：
   ```text
   http://10.12.194.1:8080/plugins/pwnagotchihat
   ```
3. 确认页面正常显示电量、电压与充电状态。需要使用 HAT 外置双频 Wi-Fi 和室外 GPS 时，长按 `USB` 按键切到 **HUB 模式（蓝灯）**。

![Pwnagotchi HAT Web 电源状态页面](image/web-data.png)

> **首次使用可选配置**：若外接了墨水屏/LCD 或尚未初始化 Pwnagotchi 的 `[main]` 段，可编辑 `sudo nano /etc/pwnagotchi/config.toml` 按需配置 `[ui.display]`（`rotation = 0` 表示屏幕旋转，与 HAT 插件的 `rotation = false` 电量/电压轮换是两个不同选项）以及 `[main]` 中的 `name` 与 `whitelist`（切勿重复创建同名 TOML 段）。

---

<a id="usb-modes"></a>

## USB 模式切换与连接

| 模式 | 指示灯 | 适用场景 | 接线位置 |
| --- | --- | --- | --- |
| **HUB 模式** | 蓝灯 | 使用板载 GPS、HAT 外置 Wi-Fi/蓝牙及外接 USB 设备 | 外设接 HUB 扩展 USB-A / USB-C |
| **OTG 模式** | 黄灯 | 连接电脑或手机，通过 USB 网络登录 SSH、访问 Web 后台 | 数据线接供电 / OTG USB-C（`CHG-USB`） |

```mermaid
flowchart LR
    subgraph HUB_MODE["HUB 模式（蓝灯）"]
        PI_H["树莓派"] --> HUB_CHIP["HAT USB HUB"]
        HUB_CHIP --> RADIO["Wi-Fi / 蓝牙模块"]
        HUB_CHIP --> GPS_DEVICE["GPS（CH340）"]
        HUB_CHIP --> USB_A["HUB 扩展 USB-A"]
        HUB_CHIP --> USB_C["HUB 扩展 USB-C"]
    end
    subgraph OTG_MODE["OTG 模式（黄灯）"]
        PI_O["树莓派"] --> CHG["CHG-USB<br/>供电 / OTG USB-C"]
        CHG --> COMPUTER["电脑 / 手机<br/>USB 网络、SSH、Web、网络共享"]
    end
```

- 长按 `USB` 按键并松开即可切换；双灯同时亮或同时灭表示切换中（**约需 8 秒**），期间请勿连续反复按键。
- 两种模式共用同一条 USB 数据通路：切到 **HUB 会断开 USB SSH**；切到 **OTG 会断开 GPS、外置 Wi-Fi/蓝牙及 HUB 外设**。切换过程中需要保持终端不断线时，请使用独立 UART 串口（`GPIO14/15`）。

![pwnagotchi-hat hub 模式示意图](image/hub-mode.jpg)
![pwnagotchi-hat usb-c 模式示意图](image/usb-c-mode.jpg)

<a id="usb-network-addresses"></a>

### USB 网络地址速查与零串口快速稳定网络共享

在 **Zero 2 W + Pwnagotchi `v2.9.5.8`** 上，**无需接任何串口线**，仅靠读卡器 + USB OTG 线即可完成全部安装、联网共享与蓝牙配置：

| 镜像或 USB 网络方案 | 树莓派 USB 地址 | 电脑端设置 |
| --- | --- | --- |
| 64 位 `v2.9.5.4+`（`rpi-usb-gadget` SHARED 模式 — **默认、无需开 ICS**） | `10.12.194.1/28` | 保持**自动获取 IP（DHCP）**；直接 `ssh pi@10.12.194.1` 或 `ssh pi@pwnagotchi.local` |
| Windows 开启 ICS 共享网络（CLIENT 模式 — **树莓派可上网**） | 电脑 DHCP 分配（常见 `192.168.137.x`） | 直接 `ssh pi@pwnagotchi.local`，或用下方一行 PowerShell 查出精确 IP |
| 传统静态配置（`v2.9.5.3` / 32 位）或 Zero/Zero W 适配服务 | `10.0.0.2/24` | 手动设 `10.0.0.1` / `255.255.255.0`，默认网关和 DNS 留空 |

#### 让 Windows OTG 网络共享（ICS）快速稳定的要领（零串口）

1. **Windows 的 Raspberry Pi RNDIS 网卡必须保持「自动获取 IP」**：使用 `v2.9.5.8` + ICS 时不要手动填静态 IP，否则会干扰自动切换。
2. 在 Windows 打开 **网络连接（`Win+R` 输入 `ncpa.cpl`）** → 右键当前能上网的 Wi-Fi/以太网 → **属性 → 共享** → 勾选「允许其他网络用户通过此计算机的 Internet 连接来连接」→ 下拉选择 **Raspberry Pi USB Remote NDIS Network Device** 对应网卡并确定。
3. 约 5 秒内，树莓派上的 `rpi-usb-gadget-ics.service` 会检测到 Windows DHCP（`192.168.137.1`），自动将 `usb0` 从 `10.12.194.1` 切到 `192.168.137.x` 并获得完整三层外网与 DNS（实测 `ping 8.8.8.8` / Debian 源下载可达 60+ Mbps）。
4. **切到 ICS 后不盲猜 IP**：直接执行 `ssh pi@pwnagotchi.local`（镜像默认已开启 Avahi mDNS）；若系统未解析 `.local`，在 Windows PowerShell 运行一行命令即可秒查树莓派 IP：
   ```powershell
   Get-NetNeighbor -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.137.*' -and $_.State -ne 'Unreachable' }
   ```
5. **Windows 11 装了 WSL 2 / Docker / Hyper-V 时的 ICS 避坑（实测必看）**：
   - 若勾选共享后，Windows RNDIS 网卡虽然变成了 `192.168.137.1`，但树莓派拿不到 `192.168.137.x` 或 `ping 8.8.8.8` 不通，通常是 WSL 2 的 `hns`（Host Network Service）占用了 `SharedAccess` 导致 ICS 的 DHCP（`UDP 67`）与 NAT 转发未能启动。
   - **一键修复**：先确认没有正在使用的 WSL 终端，然后以**管理员身份运行 PowerShell** 执行：
     ```powershell
     Stop-Service -Name hns, icssvc, SharedAccess -Force -ErrorAction SilentlyContinue; Start-Service SharedAccess
     ```
     随后回到 `ncpa.cpl` 取消勾选一次共享点确定，再重新勾选并选择 RNDIS 网卡点确定，约 5 秒内树莓派即自动获得 `192.168.137.x` 并直通公网。
6. **切勿在 Pwnagotchi HAT 上运行 `sudo rpi-usb-gadget on`**：该命令会写入 `dtoverlay=dwc2,dr_mode=peripheral`，导致 HAT 的 HUB 模式失效。请始终保持 `dtoverlay=dwc2`（或 `dr_mode=otg`）。
7. **不折腾 Windows ICS 的 3 种替代方案**：
   - **首次安装软件**：不用开 ICS，直接连默认 `10.12.194.1` 通过 SFTP 传入 GitHub 直接下载的 `pwnagotchi_hat-main.zip`（已内置离线依赖包）或 Releases 归档包 `PwnagotchiHat_Install_File.zip` 一键安装；
   - **零管理员权限临时让 `git` / `apt` 联网（SSH 反向端口转发）**：如果电脑本机已运行本地 HTTP 代理（例如 `127.0.0.1:7897`），无需开 ICS 或管理员权限，直接执行 `ssh -R 7897:127.0.0.1:7897 pi@10.12.194.1`，连上树莓派后运行 `export http_proxy=http://127.0.0.1:7897 https_proxy=http://127.0.0.1:7897`，即可直接使用 `git clone` 和 `sudo -E apt update`（注：应用层代理仅转发 HTTP/HTTPS，不转发 ICMP `ping`）；
   - **日常 HUB 模式下上网与看后台**（边抓包边通过手机/电脑访问 Web/SSH）：使用 **Pwnagotchi 内置 `bt-tether` 插件 + 蓝牙共享网络**，详见 [MT7921 蓝牙与 `bt-tether` 指南](docs/bluetooth-lan-guide-cn.md)。
8. **Windows 开启系统代理时访问 Web UI 报 `502`**：如果电脑开着全局/系统代理，请将 `10.12.194.*`、`192.168.137.*`、`169.254.*` 和 `*.local` 加入代理绕过列表（终端调试 `curl.exe` 可加 `--noproxy "*"`）。

---

<a id="daily-use"></a>

## 日常使用：GPS、安全关机与 RTC 定时开机

### GPS 定位显示

连接 GPS 天线、切到 **HUB 模式（蓝灯）** 并移至室外上空无遮挡处等待定位：

- 屏幕显示 `-`：尚未取得有效定位。
- 显示经纬度与海拔：已取得实时定位。
- 数值后带小钟表图标：当前显示**最近一次历史有效位置**（数据已过期或 GPS 断开；同次开机内可跨服务重启恢复，重启或断电后清除）。

![GPS 屏幕显示数据示意图](image/display-data1.jpg)

### 安全关机（长按 `PWR` 按键 & `power-shutdown`）

#### 1. 长按 HAT `PWR` 物理按键安全关机（默认延时 8 秒，掉电记忆）

新版固件支持**长按 `PWR` 按键触发无损安全关机**，避免直接硬断电损坏 SD 卡数据：

1. 长按 HAT 上的 **`PWR`** 按键约 **2 秒** → 电源指示灯快闪确认；
2. MCU 立即置位 I²C 寄存器 `0x09 = 1` 并拉低 `Pi_INT`（`GPIO22`）通知树莓派，同时开始硬件倒计时（**默认 8 秒**，电源灯按 1 秒周期慢闪）；
3. 树莓派收到通知后立即执行系统关机（`systemctl poweroff` / `pwnagotchi.shutdown()`，Zero 2 W 通常 4–6 秒内完成刷盘停机）；
4. 倒计时结束后 HAT 再切断 5V 与电池电源（即使树莓派死机或未安装监听，8 秒后 HAT 仍会兜底断电）。

- **两种监听方式（安装时二选一，勿同时开启）**：
  - **独立 `systemd` 服务（安装脚本默认推荐）**：`pwnagotchihat-button-shutdown.service`，通过 I²C 轮询 `0x09`（不抢占 `GPIO22`），**即使停掉 `pwnagotchi` 服务也能响应按键安全关机**；
  - **Pwnagotchi 插件内置监听**：在 `/etc/pwnagotchi/config.toml` 的 `[main.plugins.pwnagotchihat]` 中设 `button_shutdown_enabled = true`（不新增后台服务，仅 Pwnagotchi 运行时生效）。
  - 安装脚本支持非交互指定：`sudo bash ./install.sh --cn --button-shutdown systemd`（或 `plugin`），也可加 `--shutdown-delay 10` 直接设定延时。
- **自定义延迟关机秒数（写入 MCU Flash 长期保存，重启/断电/跨固件升级不丢失）**：
  ```bash
  # 方式 1：使用配套命令查询 / 修改（自动落盘到 MCU Flash，0–255 秒）
  sudo pwnagotchihat-button-shutdown --get-delay
  sudo pwnagotchihat-button-shutdown --set-delay 10

  # 方式 2：直接通过 I2C 写入寄存器 0x14（例如改为 12 秒，MCU 空闲 200ms 后自动存 Flash）
  sudo i2cset -y 1 0x50 0x14 12 b
  ```
  *（若使用插件模式，也可在 `config.toml` 中设置 `button_shutdown_delay = 10`，插件启动时自动同步到 MCU。）*

#### 2. 命令行安全关机（`power-shutdown`）

在终端中也可以随时通过命令关机，树莓派正常停机后 HAT 会自动切断电源：

```bash
sudo power-shutdown          # 立即开始安全关机
sudo power-shutdown -s 300   # 等待 300 秒后再关机（等待期间 Ctrl+C 可取消）
```

*（延时参数请使用 `-s`，不支持 `--seconds`。再次开机长按 `PWR` 约 2 秒松开。）*

### RTC 校时与定时开机

首次使用确认系统时间准确后写入 RTC：

```bash
date
sudo hwclock -w -f /dev/rtc0
```

设置 5 分钟（300 秒）后自动开机并立即关机：

```bash
sudo rtcwake -m no -s 300 -d /dev/rtc0 && sudo power-shutdown
```

等待自动开机期间请保持主电池或外部供电不断开。

---

<a id="manual-setup"></a>

## 手动与单项功能配置（参考）

已完成 `sudo bash ./install.sh --cn` 的用户可跳过本节。以下命令均在仓库或解压目录内执行：

- **联网安装依赖（`2.9.5.8` arm64 / Debian 13 trixie）**：
  ```bash
  sudo apt update
  sudo apt install -y python3 device-tree-compiler i2c-tools util-linux util-linux-extra \
    usbutils iproute2 kmod python3-smbus python3-smbus2 python3-serial python3-rpi-lgpio
  ```
  *（不要同时安装与之冲突的 `python3-rpi.gpio`。）*
- **启动配置（`/boot/firmware/config.txt` 的 `[all]` 段）**：
  ```ini
  dtparam=i2c_arm=on
  dtoverlay=pcf85063a-custom
  dtoverlay=disable-wifi
  ```
- **仅安装插件**：`sudo install -D -m 0644 ./plugin/pwnagotchihat.py /etc/pwnagotchi/custom-plugins/pwnagotchihat.py`
- **仅编译安装 RTC 设备树**：`sudo dtc -@ -I dts -O dtb -o /boot/firmware/overlays/pcf85063a-custom.dtbo ./scripts/HG-pcf85063a.dts`
- **仅安装 GPS 设备名规则**：`sudo install -m 0644 ./scripts/99-pwnagotchi-gps.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=tty`
- **仅安装关机命令**：`sudo install -m 0755 ./scripts/power-shutdown /usr/local/bin/`
- **Zero / Zero W 独立 USB 服务**：按 [Zero USB 指南](docs/usb-zero-guide-cn.md) 核对前置条件后运行 `sudo bash ./scripts/usb-zero/install-usb-daemon.sh`。

---

<a id="faq"></a>

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| **红色防反接指示灯亮** | 立即断电，检查电池正负极与插头方向，纠正后再通电。 |
| **插件不显示或 Web 状态页打不开** | 核对插件路径与 `main.custom_plugins` 一致（`2.9.5.8` 默认 `/etc/pwnagotchi/custom-plugins`），确认 `enabled = true` 且 `config.toml` 无重复段。 |
| **USB SSH 连接不上** | 依次检查 `config.txt`（`dtoverlay=dwc2` 或 `dr_mode=otg`）、`CHG-USB` 数据线、OTG 模式（黄灯）、Windows RNDIS 驱动及 IP 地址（`v2.9.5.4+` 默认 `10.12.194.1` / `pwnagotchi.local`，无需手动加 `g_ether`；旧版 `v2.9.5.3` 为 `10.0.0.2`）。 |
| **Windows 开启 ICS 后拿不到 IP / `ping` 不通公网** | 常见于安装了 WSL 2 / Docker / Hyper-V 的 Windows 11：`hns` 占用了 `SharedAccess`。在管理员 PowerShell 运行 `Stop-Service -Name hns, icssvc, SharedAccess -Force -ErrorAction SilentlyContinue; Start-Service SharedAccess`，再在 `ncpa.cpl` 重新勾选一次共享即可。 |
| **改完配置后墨水屏卡在 `BT:Init` 不刷新** | 单独执行 `systemctl restart pwnagotchi` 会导致其与 `bettercap`（`127.0.0.1:8081`）失步，墨水屏在 `ui.fps = 0` 下停在初始帧。修改 `config.toml` 后请始终执行 `sudo systemctl restart bettercap pwnagotchi` 或 `sudo reboot`。 |
| **浏览器访问 `:8080` 报 `502 Bad Gateway`** | 本机开启了系统代理，将 `10.12.194.*`、`192.168.137.*`、`169.254.*` 和 `*.local` 加入代理绕过列表即可。 |
| **切到 HUB 后 SSH 断开** | 正常现象，因为 USB 数据通路已切走；切回 OTG 重连，或使用硬件 UART 独立串口。 |
| **GPS 无定位 / 显示 `-`** | 确认处于 HUB 模式（蓝灯）、天线已接牢、位于室外开阔处，且无其他程序占用 `/dev/pwnagotchi-gps`。 |
| **Wi-Fi 或蓝牙不可用** | 确认 HUB 模式（蓝灯）与天线连接，核对 `dtoverlay=disable-wifi` 与系统日志。 |
| **RTC 时间不准** | 先校准树莓派系统时间，再执行 `sudo hwclock -w -f /dev/rtc0` 写入 RTC。 |
| **根分区满 100%（`No space left on device`）** | 检查 `df -h /` 和 `du -sh /etc/pwnagotchi/backups`，Pwnagotchi 的 `auto-backup` 插件长期运行可能堆积大量备份文件，清理旧备份即可释放空间。 |

查看插件运行日志：

```bash
sudo journalctl -u pwnagotchi -b -n 50 --no-pager
```

遇到问题欢迎在 [GitHub Issues](https://github.com/hackergadgets/pwnagotchi_hat/issues) 提交反馈，请附上树莓派型号、Pwnagotchi 镜像版本、当前 USB 模式和脱敏后的日志（提交前隐去密码及个人精确坐标）。

---

<a id="documentation-hub"></a>

## 进阶文档导航

| 文档主题 | 简体中文 | English |
| --- | --- | --- |
| **GPIO 资源占用与 I²C 寄存器参考** | [docs/gpio-and-i2c-cn.md](docs/gpio-and-i2c-cn.md) | [docs/gpio-and-i2c.md](docs/gpio-and-i2c.md) |
| **GPS 实现链路与自定义插件接入** | [docs/gps-integration-cn.md](docs/gps-integration-cn.md) | [docs/gps-integration.md](docs/gps-integration.md) |
| **MCU IAP 固件升级教程** | [docs/iap-firmware-update-cn.md](docs/iap-firmware-update-cn.md) | [docs/iap-firmware-update.md](docs/iap-firmware-update.md) |
| **Raspberry Pi Zero / Zero W USB 适配服务指南** | [docs/usb-zero-guide-cn.md](docs/usb-zero-guide-cn.md) | [docs/usb-zero-guide.md](docs/usb-zero-guide.md) |
| **MT7921 蓝牙局域网（PAN）组网参考** | [docs/bluetooth-lan-guide-cn.md](docs/bluetooth-lan-guide-cn.md) | [docs/bluetooth-lan-guide.md](docs/bluetooth-lan-guide.md) |
| **离线依赖包详细说明** | [docs/offline-deps-cn.md](docs/offline-deps-cn.md) | [docs/offline-deps.md](docs/offline-deps.md) |

---

## 开源协议与闭源声明

- 本仓库公开的 Pwnagotchi 插件代码（`plugin/pwnagotchihat.py`）、安装脚本、设备树源码、配置工具、独立安全关机服务与文档均采用 **[MIT License](LICENSE)** 开源。
- `scripts/mt7921-bt-fix/` 目录中针对 Linux 内核 `btusb` 驱动的补丁与预编译内核模块沿用 Linux 内核的 **GPL-2.0** 协议（详见 [`scripts/mt7921-bt-fix/README.md`](scripts/mt7921-bt-fix/README.md)）。
- **硬件原理图、PCB 设计与 MCU 固件源码不开源**，不包含在本仓库中。本仓库 [`IAP/`](IAP/) 目录及 [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) 中附带的编译后 MCU IAP 固件二进制文件（`.bin` / `.hex`）与 WCH 烧录工具仅供官方 Pwnagotchi HAT 硬件用户进行固件更新使用。
