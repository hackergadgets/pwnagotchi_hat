# GPS 实现链路与自定义插件接入指南

[返回主用户指南](../README_CN.md) · [English](gps-integration.md)

本文说明 [`plugin/pwnagotchihat.py`](../plugin/pwnagotchihat.py) 的 GPS 采集与缓存实现，方便自定义 Pwnagotchi 插件或外部程序安全读取定位数据，避免多进程抢占串口。

---

## 1. `/dev/pwnagotchi-gps` 别名如何产生

[`scripts/99-pwnagotchi-gps.rules`](../scripts/99-pwnagotchi-gps.rules) 会安装到 `/etc/udev/rules.d/99-pwnagotchi-gps.rules`：

```udev
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", SYMLINK+="pwnagotchi-gps", MODE="0660", GROUP="dialout"
```

在 HUB 模式下 Linux 枚举板载 CH340 串口（`1a86:7523`）时，`udev` 自动创建固定软链接 `/dev/pwnagotchi-gps` 指向实际 `/dev/ttyUSBn`（权限 `0660`，所属组 `dialout`）。检查映射：

```bash
ls -l /dev/pwnagotchi-gps
readlink -f /dev/pwnagotchi-gps
```

若同时接入多个同型号 CH340 设备，请细化 `udev` 规则以避免别名冲突。

---

## 2. GPS 数据流向

```mermaid
flowchart TD
    GPS["GPS 模块输出 NMEA 报文"] --> USB["CH340 → HAT USB HUB"]
    USB --> DEVICE["/dev/ttyUSBn<br/>别名 /dev/pwnagotchi-gps"]
    DEVICE --> READER["GPSManager 后台线程<br/>pyserial，默认 9600 / 8N1"]
    MODE["通过 I²C 读取 HAT USB 模式"] -. "HUB 状态有效时允许采集" .-> READER
    READER --> PARSER["校验并解析 GPGGA / GNGGA"]
    PARSER --> FIX["GPSFix：当前与最近有效定位"]
    FIX --> STATUS["ps.status().gps"]
    STATUS --> SCREEN["屏幕显示"]
    STATUS --> WEB["Web 状态页"]
    STATUS --> CUSTOM["同进程自定义插件"]
    FIX --> CACHE["/run/pwnagotchihat/gps-last-fix.json"]
```

- 采集优先尝试 `gps_serial_port`（`/dev/pwnagotchi-gps`）；开启 `gps_autodiscovery = true` 时还会探测 `/dev/serial/by-id/*` 和 `/dev/ttyUSB*`，仅选用输出校验正确 GGA 报文的端口。
- 切到 OTG 模式后 HUB 断开，插件关闭串口并在恢复 HUB 后自动重连。
- 超过 `gps_stale_timeout`（默认 5 秒）无新有效定位时 `gps.fix` 置为 `None`，`gps.last_fix` 仍保留同次开机内最近一次有效位置。

---

## 3. 同进程自定义 Pwnagotchi 插件读取实时定位

同一 Pwnagotchi 进程内的其他插件可直接读取已加载的 `pwnagotchihat` 实例，**无需也不应再次打开 GPS 串口**：

```python
import time
import pwnagotchi.plugins as plugins


def read_hat_gps():
    hat = plugins.loaded.get("pwnagotchihat")
    server = getattr(hat, "ps", None)
    if server is None:
        return None

    gps = server.status().gps
    if gps is None or gps.fix is None:
        return None

    fix = gps.fix
    age = time.monotonic() - fix.received_at
    if not 0 <= age <= server.config.gps_stale_timeout:
        return None

    return {
        "latitude": fix.latitude,
        "longitude": fix.longitude,
        "altitude_m": fix.altitude_m,
        "satellites": fix.satellites,
        "hdop": fix.hdop,
        "utc_time": fix.utc_time,
        "age_seconds": age,
    }
```

### 常用字段说明

| 字段 | 含义 |
| --- | --- |
| `gps.fix` | 当前有效定位（失效或断开时为 `None`） |
| `gps.last_fix` | 同次开机内最近一次有效定位（可能为历史数据） |
| `latitude` / `longitude` | 十进制度数（南纬、西经为负） |
| `altitude_m` | 海拔高度（米） |
| `satellites` | GGA 报文中的卫星数量 |
| `hdop` | 水平精度因子（无量纲，不是米数误差） |
| `utc_time` | GGA 报文中的 UTC 时间（不含日期） |
| `received_at` | `time.monotonic()` 接收时刻，用于计算数据年龄（非 Unix 时间戳） |

---

## 4. 独立进程读取最近位置缓存

插件获得有效定位后会原子写入 `/run/pwnagotchihat/gps-last-fix.json`（目录默认权限 `0700`）：

```bash
sudo cat /run/pwnagotchihat/gps-last-fix.json
```

独立程序读取时须核对：
1. `version == 1`。
2. `boot_id` 与 `/proc/sys/kernel/random/boot_id` 一致。
3. `time.monotonic() - fix["received_at"]` 在业务允许的新鲜度范围内。

> **注意**：该文件保存的是**最近一次有效定位缓存**，失去定位时不会立即清空；若业务需要确认当前仍在实时定位，优先使用同进程 `gps.fix`。

---

## 5. 接入限制与注意事项

- 保持单一采集端独占 `/dev/pwnagotchi-gps`（与底层 `/dev/ttyUSBn` 为同一设备，不能同时打开共享数据流）。
- 当前插件**未内置 `gpsd` 服务**，**不自动向 Bettercap 同步坐标**，**不提供 JSON HTTP API**，也**不自动生成握手配套的 `.gps.json`**。如需为握手包记录坐标，请基于上面的 `read_hat_gps()` 编写适配插件。
- 正式版已装配 R22 将 GPS PPS 引至 `GPIO6`（物理 31 脚）；如需 Linux PPS 授时，请另行启用 PPS 驱动与授时软件。
