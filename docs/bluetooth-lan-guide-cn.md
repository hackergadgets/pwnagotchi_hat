# Pwnagotchi：MT7921 蓝牙原生 `dwc2` 修复与内置 `bt-tether` 指南（零串口、跨重启持久）

[返回主用户指南](../README_CN.md) · [English](bluetooth-lan-guide.md)

本指南教你如何在 **Raspberry Pi Zero 2 W** 上启用 HAT 板载的 **MT7921（`0e8d:7961`）蓝牙**，并直接接入 **Pwnagotchi 内置的 `bt-tether` 插件**（支持 Android、iPhone 和 Windows 蓝牙共享网络）——**全程无需串口线，且完全不影响 HAT 的 HUB ↔ OTG 硬件切换**：

- **保留原生 `dwc2` 切换功能**：绝不切 `dwc_otg`，日常在 HUB（Wi-Fi / 蓝牙 / GPS）和 OTG（USB SSH / Web）之间反复切换均可自动恢复。
- **跨重启永久生效**：将修复后的 22 KB `btusb.ko.xz` 安装到 `/lib/modules/$(uname -r)/updates/`（不修改系统原版模块），每次开机自动生效。
- **零串口完成全部操作**：只需通过 **USB OTG SSH（`10.12.194.1`）** 和 HAT 的 `USB` 按键即可完成驱动安装与首次蓝牙配对。
- **真机实测基准**：Raspberry Pi Zero 2 W + jayofelony Pwnagotchi `2.9.5.8` 64 位（`arm64`）、内核 `6.18.39+rpt-rpi-v8`、BlueZ 5.82。已通过冷重启自启、`bt-tether` Web 页面（`/plugins/bt-tether`）、`l2ping`（0% 丢包）、`mt7921u`（`wlan0mon`）+ GPS 并发运行以及完整 HUB → OTG → HUB 往返恢复验证。

---

## 1. 安装持久化原生 `dwc2` 蓝牙修复（通过 OTG SSH 执行）

### 方式 A：在一键安装脚本中勾选（最省心，推荐）

通过 USB OTG SSH（`ssh pi@10.12.194.1`）运行 `sudo bash ./install.sh --cn`，在步骤 `[6/7]` 询问是否安装 **MT7921 蓝牙持久化修复** 与启用 **`bt-tether`** 时直接回车（选 **`Y`**）即可。官方 `v2.9.5.8`（`6.18.39+rpt-rpi-v8`）使用仓库内置的 22 KB 预编译模块，**离线不到 1 秒即可装完**！

### 方式 B：单独安装 / 其他内核从源码编译 / 一键还原

在仓库目录内通过 OTG SSH 执行：

```bash
# 官方 v2.9.5.8 内核（6.18.39+rpt-rpi-v8）离线自动秒装：
sudo bash ./scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh --auto --disable-onboard-bt

# 若运行其他内核版本，指定匹配当前 uname -r 的 btusb.c 源码目录编译安装：
sudo bash ./scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh \
  --source-dir /你的匹配内核btusb源码目录 \
  --disable-onboard-bt

# 随时可一键卸载覆盖模块，还原系统原版 btusb：
sudo bash ./scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh --remove
```

`--disable-onboard-bt` 会在 `/boot/firmware/config.txt` 的 `[all]` 段安全追加 `dtoverlay=disable-bt`，确保 `hci0` 始终对应 HAT 的 MT7921 外置蓝牙。

---

## 2. 使用 Pwnagotchi 内置 `bt-tether` 连接手机或电脑（零串口）

Pwnagotchi `v2.9.5.8` 内置了全新重构的 **`bt-tether`** 插件，自带 Web 管理页（`/plugins/bt-tether`）、`KeyboardDisplay` 自动配对确认代理、`fast_dhcp` 极速拿 IP 以及掉线自动重连。

由于 MT7921 蓝牙工作在 **HUB 模式**（此时 USB OTG SSH 断开），首次配对只需用我们提供的零串口一次性助手即可搞定：

1. 先查看你的 **手机或 Windows 电脑的蓝牙 MAC 地址**（格式如 `AA:BB:CC:DD:EE:FF`）。
2. 在 **USB OTG SSH** 终端中运行一次零串口配对助手并重启：
   ```bash
   sudo bash ./scripts/mt7921-bt-fix/bt-pair-on-hub.sh AA:BB:CC:DD:EE:FF MyPhone
   sudo reboot
   ```
   *（脚本会自动在 `/etc/pwnagotchi/config.toml` 中启用 `[main.plugins.bt-tether]`，并设置一个配对成功后自动清理的一次性任务。）*
3. 在你的手机（或 Windows 电脑）上：
   - 打开 **蓝牙**，并停留在 **蓝牙设置界面**（保持可被发现状态）；
   - 打开 **蓝牙网络共享**（Android：*设置 → 个人热点 → 蓝牙网络共享*；iPhone：*打开个人热点*；Windows：*移动热点 → 通过蓝牙共享*）。
4. 确认 HAT 处于 **HUB 模式（蓝灯）**（重启后默认即进入 HUB 模式）。
5. 约 30 秒内，手机/电脑会弹出 **6 位数字配对确认框**，点击 **配对** 即可（树莓派端已由 `bt-tether` 自动确认！）。
6. 再等待约 15 秒：`bt-tether` 会自动信任该设备、连接蓝牙 NAP、通过 DHCP 获取 IP（`bnep0`）、自动删除一次性助手，并在 Pwnagotchi 屏幕上直接显示 **`BT` 状态与 IP 地址**！

### 日常通过浏览器管理（`/plugins/bt-tether`）

配对连接成功后，在 **HUB 模式**（`wlan0mon` 正常抓包的同时）直接通过手机或电脑浏览器即可访问：

- Pwnagotchi 主界面：`http://<蓝牙IP>:8080/`
- HAT 电量与 GPS 页面：`http://<蓝牙IP>:8080/plugins/pwnagotchihat`
- 内置蓝牙管理后台：**`http://<蓝牙IP>:8080/plugins/bt-tether`**（可在线扫描/配对新设备、断开、一键测试外网连通性）
- 蓝牙 SSH 登录：`ssh pi@<蓝牙IP>`

此后每次重启——或切到 OTG 用完 USB SSH 再切回 HUB——`bt-tether` 都会自动重连你已信任的手机或电脑！

### `config.toml` 配置参考（`[main.plugins.bt-tether]`）

```toml
[main.plugins.bt-tether]
enabled = true
auto_reconnect = true
fast_dhcp = true
mac = "AA:BB:CC:DD:EE:FF"   # 优先连接的蓝牙设备 MAC（可选）
```

> **重要提示**：手动修改 `/etc/pwnagotchi/config.toml` 后，请务必执行 `sudo systemctl restart bettercap pwnagotchi`（或直接 `sudo reboot`），**不要**单独执行 `systemctl restart pwnagotchi`——单独重启会导致 `pwnagotchi` 连不上 `bettercap`（`127.0.0.1:8081`），电子墨水屏会在 `ui.fps = 0` 下一直定格在初始的 `BT:Init`。

### Windows 10/11 电脑通过蓝牙共享网络与管理（实测步骤）

除 Android / iPhone 手机外，也可以在 **HAT 保持 HUB 模式（MT7921 5 GHz Wi-Fi 正常抓包的同时）** 直接将树莓派通过蓝牙 PAN 连接到 Windows 电脑：

1. **查询 Windows 蓝牙 PAN 网卡的 MAC 地址**（PowerShell）：
   ```powershell
   Get-NetAdapter | Where-Object { $_.InterfaceDescription -like 'Bluetooth Device (Personal Area Network)*' } |
     Format-Table Name, MacAddress, Status -AutoSize
   ```
   将 `MacAddress` 中的 `-` 改为 `:`（例如 `58:02:05:B4:AC:37`）即可传入上面的 `bt-pair-on-hub.sh` 或填入 `config.toml`。
2. **开启 Windows 蓝牙网络共享（激活蓝牙 NAP 角色）**：
   - 打开 **设置 → 网络和 Internet → 移动热点**，将「共享我的 Internet 连接」打开，并选择通过 **蓝牙** 共享（或开启移动热点激活蓝牙 NAP）。
   - 若需要树莓派通过 Windows 蓝牙拿到 **DHCP 地址（`192.168.137.x`）并直通公网**，可在 `ncpa.cpl` 中将当前上网网卡共享给 **`蓝牙网络连接`**（若 Windows 11 装了 WSL 2 / Docker 导致 `SharedAccess` 死锁或报 `0x80040201`，请先以管理员身份运行 `Stop-Service -Name hns, icssvc, SharedAccess -Force -ErrorAction SilentlyContinue; Start-Service SharedAccess` 再在 `ncpa.cpl` 中勾选共享）。
3. **仅靠移动热点直连管理（未开 ICS 时的链路本地模式）**：
   - 即使不配置 `ncpa.cpl` ICS，只要开启 Windows 移动热点并完成配对，树莓派 `bt-tether` 连接后，Windows 的 **`蓝牙网络连接`** 会自动变为 `Up` 并分配链路本地地址（APIPA，例如 `169.254.x.y/16`）；树莓派 `bnep0` 处于同网段 `169.254.x.z/16` 时，Windows 即可直接通过蓝牙访问 **SSH（`22`）** 与 **Web 后台（`:8080`）**，且不影响树莓派的 5 GHz Wi-Fi 抓包与 GPS。
   - 查看 Windows 端蓝牙网卡 IP：
     ```powershell
     Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -like '*蓝牙*' -or $_.InterfaceAlias -like '*Bluetooth*' } |
       Format-Table InterfaceAlias, IPAddress, PrefixLength -AutoSize
     ```
4. **Windows 系统代理避坑**：若电脑开着系统代理，访问 `http://<蓝牙IP>:8080` 可能会被代理拦截返回 `502 Bad Gateway`；将 `169.254.*`、`192.168.137.*` 加入代理绕过列表（终端可用 `curl.exe --noproxy "*"`）即可正常打开。

---

## 3. 原版 `btusb` 在 `dwc2` 下失效的技术根因

[`scripts/mt7921-bt-fix/btusb-mt7921-dwc2.patch`](../scripts/mt7921-bt-fix/btusb-mt7921-dwc2.patch) 仅针对 `0e8d:7961` 修复了 BCM2837 `dwc2` 下的三个问题：

1. **ACL 发送端点修正**：跳过命令专用 Bulk OUT `EP 0x01`，选用真正的 ACL TX `EP 0x02`。
2. **消除 `dwc2` 周期中断卡死**：`EP 0x81` 中断 URB 由 260 字节（`HCI_MAX_EVENT_SIZE`）改为单包 `wMaxPacketSize`（16 字节），并将 `bInterval` 从 `1`（125 µs）放宽至 `4`（1 ms），根除 `dwc2_hc_halt() Channel can't be halted` 及 `Opcode 0x0c03` / `0x0c56` 超时。
3. **释放 ISO-over-Interrupt 通道**：跳过抢占 LE Audio 专用的 Interface 2（`EP 0x8a`），消除 `command 0xfd98 tx timeout` 并释放稀缺的 `dwc2` 硬件宿主通道。

---

## 4. 进阶：手动配置 Windows 静态 IP 蓝牙局域网（不依赖 DHCP）

若某些 Windows 环境下蓝牙共享未自动分配 DHCP，可使用 NetworkManager 建立持久化静态 IP 连接：

1. 先按第 2 节或 `bluetoothctl` 完成与 Windows 配对并开启 Windows **通过蓝牙共享网络**，在 PowerShell 查询 Windows 蓝牙 PAN 网卡 IP（例如 `192.168.138.1/24`）：
   ```powershell
   Get-NetAdapter | Where-Object {$_.InterfaceDescription -like 'Bluetooth Device (Personal Area Network)*'} |
     Format-Table Name,ifIndex,MacAddress,Status
   Get-NetIPAddress -AddressFamily IPv4 | Format-Table InterfaceAlias,IPAddress,PrefixLength
   ```
2. 在树莓派创建持久化 NetworkManager 配置：
   ```bash
   sudo nmcli connection add type bluetooth \
     con-name pwnagotchi-bt-pan \
     bluetooth.type panu \
     bluetooth.bdaddr 58:02:05:B4:AC:37 \
     ipv4.method manual \
     ipv4.addresses 192.168.138.2/24 \
     ipv4.never-default yes \
     ipv6.method disabled \
     connection.autoconnect yes
   sudo nmcli -w 45 connection up pwnagotchi-bt-pan
   ```
3. 在 Windows PowerShell 验证：`ssh pi@192.168.138.2` 及 `http://192.168.138.2:8080/plugins/pwnagotchihat`。

---

## 5. 常见问题

| 现象 | 处理方法 |
| --- | --- |
| `btusb` 版本不含 `-mt7921-dwc2` | 检查 `modinfo btusb`，确认 `depmod -a` 成功且 `df -h /` 有剩余空间，然后重启 |
| 手机未弹出配对框 | 确认手机已开启蓝牙共享网络、停留在蓝牙设置页（可发现状态）且 HAT 处于 **HUB 模式（蓝灯）** |
| 需要取消尚未完成的一次性配对任务 | 执行 `sudo bash ./scripts/mt7921-bt-fix/bt-pair-on-hub.sh --cancel` |
| 出现两个蓝牙控制器（`hci0` / `hci1`） | 确认 `/boot/firmware/config.txt` 的 `[all]` 段有 `dtoverlay=disable-bt` 并重启 |
| 重启后配对记录丢失 | 检查 `df -h /`；若 `/etc/pwnagotchi/backups` 把根分区占满，清理旧备份即可 |
| 改完 `config.toml` 屏幕卡在 `BT:Init` | 不要单独重启 `pwnagotchi`；执行 `sudo systemctl restart bettercap pwnagotchi` 或 `sudo reboot` 恢复 |
| Windows 浏览器打开蓝牙 Web UI 报 `502` | 将 `169.254.*`、`192.168.137.*` 加入 Windows 系统代理绕过列表（终端可用 `curl.exe --noproxy "*"`） |
| 需要切回 OTG 用 USB SSH | 直接按 HAT 的 `USB` 按键切换即可，切回 HUB 后 MT7921 蓝牙与 `bt-tether` 自动恢复 |

如需通过 I²C 核对 HAT USB 通路状态（`0x03`、`0x12`、`0x17`、`0x18`），见 [GPIO 与 I²C 参考](gpio-and-i2c-cn.md#i2c-registers)。
