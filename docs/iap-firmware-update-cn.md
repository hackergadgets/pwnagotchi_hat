# MCU IAP 固件升级教程

[返回主用户指南](../README_CN.md) · [English](iap-firmware-update.md)

IAP 用于通过 USB 更新 HAT 板载 CH32L103 MCU 的 APP 固件。**日常安装 Pwnagotchi 插件通常无需刷写 MCU。**

> **安全提示**：请仅刷写从本仓库 [`IAP/`](../IAP/) 目录、[GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) 或官方公告获取的、明确适用于 Pwnagotchi HAT 的 BIN / HEX 固件。MCU 固件源码不开源，仓库与 Releases 仅提供编译后的官方升级文件。

---

## 仅按键进入 IAP + 长按无损关机（APP v3 最新版）

当前 APP v3（`pwnagotchi-hat-usb-autonomous-v3-physical-iap-app`）包含两项核心特性：
- 仅保留**完全断电后按住 `USB` 按键上电**的物理 IAP 进入方式（寄存器 `0x16` 为只读 `0`，禁用旧版 I²C 远程进入）；
- 支持**长按 `PWR` 按键无损安全关机**（通过 `0x09 = 1` + `Pi_INT` 通知树莓派先关机，MCU 按精确 1 秒/单位倒计时后断电，默认 `8` 秒并存内部 Flash 长期记忆）。

已在使用的旧固件设备刷入此 APP 即可生效（无需重刷 IAP 引导程序）。

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin` | 19,040 字节 | `E8AEC1A80E709B37C46D7A5F2B415951D0C2AAAE331EA1792B0B895B98857A99` |
| `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.hex` | 53,610 字节 | `7523169EDB7C72693520BDD934DDEF326D09ADFBB4A58104279C9EB387904742` |

---

## 1. 准备升级文件与 Windows 环境

1. 升级文件已**直接内置在 GitHub 仓库的 [`IAP/`](../IAP/) 目录**中（克隆仓库或点击 **Code → Download ZIP** 解压即可看到）；也可从 [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) 单独下载 [`PwnagotchiHat_IAP_Firmware_v3.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_IAP_Firmware_v3.zip)（约 70 KB）或完整包 [`PwnagotchiHat_Install_File.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Install_File.zip)，在 **Windows 电脑**解压。
2. 找到 `WCHMcuIAP_WinAPP.exe` 和 `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin`。
3. 准备 IAP USB 设备 `1a86:55e0` 驱动及 **32 位 `CH375DLL.DLL`**（该工具为 32 位程序）。可从 [WCH 官方 CH372DRV 驱动与 DLL 包](https://www.wch-ic.com/downloads/CH372DRV_ZIP.html)获取。
4. 使用支持数据传输的 USB-C 线连接 **`CHG-USB`（供电 / OTG USB-C）** 与 Windows 电脑；HUB 扩展 USB-C 不用于 MCU 升级。

---

## 2. 按键进入 IAP 模式

1. 先让树莓派正常关机（`sudo power-shutdown`），然后断开**电池与全部 USB 供电**，确保 MCU 完全断电。
2. **先按住 HAT 的 `USB` 按键**，再通过 `CHG-USB` 接入电脑数据线上电。
3. 上电后继续按住至少约 **2 秒** 再松开（未满 2 秒松开会进入普通 APP）。
4. 松开后**电源灯与 HUB 灯交替闪烁**，Windows 应识别到 `1a86:55e0` 设备。

> 进入 IAP 后不要继续按住 `USB`（再次长按约 2 秒会触发复位/关机）。若 RTC 闹钟信号持续有效，可能优先启动 APP，请先清除闹钟状态再重试。

---

## 3. 使用 Windows 工具下载 APP

1. 确认 HAT 已进入 IAP 模式后运行 `WCHMcuIAP_WinAPP.exe`。
2. 将「下载接口」选择为 **USB**，点击「**1.查找设备**」并选中识别到的 HAT。
3. 点击「**2.指定下载文件**」，选择 `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin`。
4. 点击「**3.程序下载**」，保持供电和数据连接稳定，等待提示「**IAP下载成功**」。
5. 写入结束后 MCU 会断开升级 USB 并在约 1 秒后复位进入新 APP；若树莓派未自动开机，长按 `PWR` 约 2 秒松开开机。

![IAP 下载示意图](../image/IAP-en-illustrate.png)

工具无需填写基址或芯片型号，配套 IAP 固定写入 APP 运行槽（`[0x08004000, 0x0800A000)`）。界面中的「进入IAP」按钮不能替代上述物理按键步骤。

---

## 4. 退出、重试与恢复

- **尚未开始擦写时**：长按 `PWR` 约 1 秒可复位退出，或完全断电后不按 `USB` 重新上电。
- **写入中断时**：写入过程中切勿拔线；若下载失败，可重新按键进入 IAP 再次选择同一有效 `.bin` 下载。
- 该 `.bin` 仅是起始于 `0x08004000` 的 **APP 镜像**，不能当作从 `0x00000000` 开始的整片固件使用。若 IAP 引导程序本身损坏，需外部烧录器恢复。
