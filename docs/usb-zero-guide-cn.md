# Raspberry Pi Zero / Zero W USB 模式切换适配指南

[返回主用户指南](../README_CN.md) · [English](usb-zero-guide.md)

**适用于 Raspberry Pi Zero / Zero W 的软件 USB 角色适配方案。**

> **Raspberry Pi Zero 2 W 无需安装本服务。** 所有支持的树莓派共用同一套 HAT 通用自主切换 MCU 固件（协议版本 `3`）。Zero 2 W 原生支持硬件 OTG/HUB 切换；Zero / Zero W 则通过本独立后台守护进程（`pwnagotchihat-usb.service`）只读跟随 MCU 状态，自动配置 Linux DWC2 角色、RNDIS USB 网卡和静态 IP（默认 `10.0.0.2/24`）。

---

## 1. 两种模式说明

| 模式 | 适用场景 | 切换效果 |
| --- | --- | --- |
| **USB-C / Device（OTG）** | 连接电脑通过 USB 网络登录 SSH / Web | Windows 出现 Raspberry Pi RNDIS 网卡；树莓派默认 IP `10.0.0.2/24` |
| **HUB / Host** | 使用板载 GPS、外置 Wi-Fi/蓝牙及 HUB 扩展口 | 下游外设枚举；通过 USB-C 建立的 SSH 会断开 |

---

## 2. 开始前准备（请通过独立 UART 串口操作）

> **重要提示**：首次安装、切换测试及卸载请使用**独立硬件 UART 串口控制台（`GPIO14/15`，115200 8N1）**，因为切换 USB 角色会断开 USB SSH。

1. 检查系统依赖与硬件状态：
   ```bash
   command -v python3 dtc dtoverlay ip systemctl udevadm
   python3 -c 'import importlib.util; assert importlib.util.find_spec("smbus2") or importlib.util.find_spec("smbus")'
   sudo modprobe i2c-dev dwc2 libcomposite
   sudo systemctl start sys-kernel-config.mount
   sudo i2ctransfer -y 1 w1@0x50 0x19 r1
   ls -l /sys/bus/platform/drivers/dwc2/
   ```
   - `0x19` 必须返回 **`0x03`**（通用自主切换协议 v3 固件）。
   - `dwc2` 目录下应存在已绑定的 `*.usb` 控制器。
2. 确认 `/boot/firmware/config.txt`（旧系统为 `/boot/config.txt`）的 `[all]` 段包含：
   ```ini
   [all]
   dtparam=i2c_arm=on
   dtoverlay=dwc2,dr_mode=otg
   enable_uart=1
   ```
3. 安装前需通过串口停用冲突的旧 USB 方案（如 `cmdline.txt` 中的 `g_ether`、`rpi-usb-gadget-ics.service` 或其他自定义 `configfs` gadget），否则安装器会主动中止保护系统。

---

## 3. 一键安装服务

在克隆或解压后的仓库根目录内，通过**独立串口终端**执行：

```bash
sudo bash ./scripts/usb-zero/install-usb-daemon.sh
```

*（提示：在 Zero / Zero W 上运行主脚本 `sudo bash ./install.sh --cn` 时，也会自动检测并询问是否安装此服务。）*

安装成功将输出：

```text
INSTALLED: service enabled and active; MCU protocol=3
```

检查服务状态与日志：

```bash
sudo systemctl status pwnagotchihat-usb --no-pager -l
sudo journalctl -u pwnagotchihat-usb -n 20 --no-pager
```

---

## 4. 切换到 USB-C 并连接 Windows

1. 用数据线将 `CHG-USB` 连接电脑，在串口执行切换命令（或长按物理 `USB` 按键）：
   ```bash
   sudo i2cset -y 1 0x50 0x12 0x01
   ```
   等待约 **8 秒** MCU 物理切换及 Windows RNDIS 枚举完成。
2. 在树莓派检查 `ip -br address show usb0` 应显示 `10.0.0.2/24`。
3. 在 Windows 打开 **Raspberry Pi USB Remote NDIS Network Device** 的 IPv4 属性：
   - **IP 地址**：`10.0.0.1`
   - **子网掩码**：`255.255.255.0`
   - **默认网关 / DNS**：留空
4. 在 Windows PowerShell 测试连接：
   ```powershell
   ping 10.0.0.2
   ssh pi@10.0.0.2
   ```

需要通过命令切回 HUB 模式时执行：`sudo i2cset -y 1 0x50 0x12 0x00`。

---

## 5. 配置文件（`/etc/pwnagotchihat-usb.conf`）

修改前先备份（`sudo cp -a /etc/pwnagotchihat-usb.conf /etc/pwnagotchihat-usb.conf.bak`）。调整 IP 或 MAC 前请先通过串口切到 HUB 模式，改完重启 `pwnagotchihat-usb` 再切回 USB-C。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `max_speed` | `full-speed` | 设备端已验证的 12 Mbps 兼容配置（不会限制 HUB 外设速度） |
| `ipv4` | `10.0.0.2/24` | Windows 端需配置同网段不同地址 |
| `dev_addr` / `host_addr` | 留空 | 根据树莓派序列号稳定自动生成 MAC |
| `overlay_dir` | `/usr/local/share/pwnagotchihat/overlays` | 保持默认勿改 |

---

## 6. 卸载

通过**独立串口终端**执行（USB SSH 会断开）：

```bash
sudo bash ./scripts/usb-zero/install-usb-daemon.sh --remove
```

脚本会备份文件到 `/var/backups/pwnagotchihat-usb-setup.*`，切回 HUB 并停止卸载服务与 gadget，保留 Pwnagotchi 配置和底层启动参数。

---

## 7. 常见问题

| 现象 | 检查与处理 |
| --- | --- |
| `0x19` 返回值不是 `0x03` | 检查 I²C 连通性，并确认 MCU 已刷写 APP v3 固件 |
| 报 `g_ether` / `rpi-usb-gadget-ics` 冲突 | 通过独立串口停用原 USB 网络方案后重试 |
| Windows 出现网卡但 ping 不通 | 核对 `10.0.0.1/24` 与 `10.0.0.2/24` 设置及网段冲突 |
| 日志显示 `USB preparation failed` | 查看 `sudo journalctl -u pwnagotchihat-usb -n 50 --no-pager` 排查原因后重新请求目标模式 |
