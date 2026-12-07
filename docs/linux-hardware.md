# Linux 真机链路：操作模板（F-031 / F-032）

> **状态：模板，不是验收记录。** 本仓 CI 在 Linux 上跑全量测试套、离线工具与
> sim-demo 无板闭环；**真机烧录/采集只在 Windows 上验收过**（README「已知限制」
> F-031）。本文件给出 Linux 上把链路跑起来的标准步骤与已知坑位，等有 Linux
> 真机环境时按此执行并把结果回填 CHANGELOG，即可把 F-031 推到闭合。

## 1. udev 规则（ST-Link / CMSIS-DAP / 串口桥）

OpenOCD 需要非 root 访问 USB 探针。把下面内容存为
`/etc/udev/rules.d/99-openocd.rules`：

```
# ST-Link V2 / V2-1 / V3
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="3748", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="374b", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="374e", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="3752", MODE="0666"
# CMSIS-DAP (DAPLink 常见 VID/PID)
SUBSYSTEM=="usb", ATTR{idVendor}=="0d28", ATTR{idProduct}=="0204", MODE="0666"
# CH340 / CH343 (ESP32 开发板板载 USB 串口)
SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="7523", MODE="0666"
SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="55d4", MODE="0666"
# FTDI FT232
SUBSYSTEM=="usb", ATTR{idVendor}=="0403", ATTR{idProduct}=="6001", MODE="0666"
# ESP32-S3 板载 USB-JTAG/Serial
SUBSYSTEM=="usb", ATTR{idVendor}=="303a", ATTR{idProduct}=="1001", MODE="0666"
```

生效：

```bash
sudo cp 99-openocd.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger
```

验证探针可见（拔插后执行）：

```bash
lsusb | grep -Ei "st-link|0483:|0d28:0204|303a:1001"
```

串口用户组（只用串口、不用探针时）：

```bash
sudo usermod -aG dialout "$USER"   # 重新登录后生效
```

> `MODE="0666"` 是开发机上的省事写法；多人共用机器建议改成
> `GROUP="plugdev", MODE="0660"` 并把用户加入 `plugdev`。

## 2. OpenOCD 连通性

```bash
openocd -f interface/stlink.cfg -f target/stm32f1x.cfg \
        -c "init; targets; shutdown"
```

期望输出里出现 `stm32f1x.cpu` 与 `Examined` 字样。探针被占用/权限不足时
OpenOCD 会报 `Error: open failed` 或 `LIBUSB_ERROR_ACCESS`——先查 udev 规则
是否 reload，再查是否有残留 openocd 进程：

```bash
pgrep -a openocd
```

## 3. 闭环 verify（STM32F103，RTT 采集）

前提：`machine.json` 里 `gcc_path` / `make_exe` / `openocd_exe` 填 Linux 下的
绝对路径（`machine.example.json` 是模板；`machine.json` 不入库）。

```bash
python scripts/doctor.py --json
python scripts/verify.py --project /abs/path/to/stm32f103-xxx --json
```

RTT 后端要求工程 `.workbench/config.json` 里 `capture.backend = "rtt"`，且
`openocd_exe` 指向带 RTT 支持的 OpenOCD（发行版包通常自带 `rtt` 命令）。
采集失败时先手工验证：

```bash
openocd -f interface/stlink.cfg -f target/stm32f1x.cfg \
        -c "init; rtt setup 0x20000000 0x2000 \"SEGGER RTT\"; rtt start; exit"
```

## 4. ESP32 链路

```bash
python -m pip install esptool
python -m esptool version
python -m esptool --port /dev/ttyUSB0 chip_id
```

`verify.py` 的 ESP 后端要求 `machine.json` 填 `esp_idf_path` / `esp_tools_dir`，
`capture.backend = "uart"` 时建议 `open_before_reset: true`（CDC 类适配器丢
banner 的根因，见 F-262）。串口权限不足会报 `Permission denied`——回到 §1
的 `dialout` 组。

## 5. 真机 CI（hw-smoke）的 Linux runner

`.github/workflows/hw-smoke.yml` 当前固定：

```yaml
runs-on: [self-hosted, windows]
```

要接 Linux 真机 runner，需要维护者在本机注册一个带 `linux` + `hw` 标签的
self-hosted runner，并把上面一行改成：

```yaml
runs-on: [self-hosted, linux, hw]
```

仓库变量 `HW_RUNNER_READY` / `HW_VERIFY_PROJECT` 的门控语义不变。**本仓未配置
Linux runner，这一节是接入说明，不是现状。**

## 6. 已知缺口

- 上述 udev VID/PID 取自各上游项目文档的常见值，未在本仓 Linux 环境逐一实测。
- Linux 真机烧录/采集的端到端验收（含 RTT 与 ESP32 UART）尚无本仓记录；
  完成一次后请在 CHANGELOG 记 F-031 的验收证据（工程名、板型、命令、结果）。
- `serial_mux`（F-032）依赖 `socat`，Linux 上可用；Windows 上会明确返回
  `socat_missing`——直连物理串口即可满足 verify 全链，不经 mux 层。
