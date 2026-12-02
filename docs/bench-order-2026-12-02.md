# 板窗执行顺序单（2026-12-02）

> 配套 [`bench-sheet-2026-12-02.md`](bench-sheet-2026-12-02.md)：那份是逐条清单原文，
> 这份只排「先做哪个、怎么插线、什么时候算完」。
> 适用对象：7 个待 attest 工程（motor-speed 等硬件，不排）。
>
> **2026-12-02 复核（本机实跑）**：7 个工程 `physical_checklist.py --check` 全部
> `rc=1`、条目数 11/7/8/8/8/8/8，闸生效，拦在构建之前。

## 0. 一句话排法

按调试器分三个工位，**一次只连一块板**：

```
工位 A（CH32V307，WCH-LinkE 板载，单根 Type-C）
  A1 hello → A2 rtc → A3 selftest → A4 envmon
工位 B（ESP32，纯 USB）
  B1 esp32-hello(COM8) → B2 esp32s3-hello(COM3)
工位 C（STM32F103，ST-Link + RTT）
  C1 button-toggle
```

顺序理由：
- 同一工位内不换线、不换调试器，插拔成本最低；
- CH32 组把**外设最少、无已知故障**的放前面（hello 无外设 → rtc/selftest 不重接线 →
  envmon 要接四件外设且 DHT 还挂着），前面三块先把流程走顺、把账记上；
- envmon 的 verify **现在必然红**（DHT 未修），放最后，避免它拖住其他工程。

预计总耗时 **80–100 分钟**（不含 DHT 排障；DHT 若现场修，另加 20–40 分钟）。

## 1. 铁律（开工前读一遍）

1. **一次只连一块板**。CH32 的串口按 PnP 名 `WCH-Link SERIAL` 自动发现，两块同时插会
   直接报「匹配到多个端口」（`serial_port.py:41`）；ESP 的 COM8/COM3 是写死的。
2. **attest 只对确认过的实板签发**，不代签、不猜。
3. **attest 后 12 小时内跑 verify**（`attest_ttl_hours=12`）。隔天再来要重签。
4. 清单 JSON 改过 → 哈希变 → 旧 attest 自动作废，不用手工清。
5. 不要用 `--skip-physical` 蒙混；它只用于「只想看能不能编」，且会写进证据。
6. 每块板做完，verify 人读输出里必须看到 `[0] Physical: OK  attested ... items=N`。

## 2. 前置（不接板，5 分钟）

```bash
python D:/claude/tools/cc-ops/hw_preflight.py
python D:/claude-embed/embedded-toolkit/scripts/verify.py --doctor --strict
```

- preflight 末行 `RESULT: clear to open a hardware session` = 通过。
- 探针没插时输出 `no supported pyOCD probe could be opened` —— 对 CH32/ESP 工位这是**正常**的
  （它们不走 pyOCD），不要据此判红。
- 顺手确认没有别的窗口占着 ST-Link / WCH-Link（McuBuddy、OpenOCD、另一个 VS Code 调试会话）。

## 3. 工位 A：CH32V307 ×4

### A0 共同准备（只做一次）

- 板载 **WCH-LinkE**：一根 Type-C 同时承担烧录与串口，**不要再接 USB-TTL**。
- 串口链路：目标 `PA9/PA10`（USART1）→ 排针 J2 `pin 10 / pin 12`。
- **跳线帽**：J2 上 `CLK0↔CLK`、`DIO0↔DIO` 必须短接；不短接的表现是「找不到探针」
  （出处：`hw-projects/ch32v307-hello/docs/board-notes.md` 接线节）。
- 插上后确认系统里只有一个 `WCH-Link SERIAL`：
  ```powershell
  Get-PnpDevice -Class Ports | Where-Object FriendlyName -like "*WCH-Link*"
  ```
- 换板流程：拔 Type-C → 换板 → 插上 → 等 2 秒 → 跑该工程命令。

### A1 ch32v307-hello（7 条，约 8 分钟）

- 核对要点：通用六条 + `LOG-1`（日志走 WCH-Link 虚拟串口，不是外接 USB-TTL）。
- 基线：该板 2026-10-29 已真机验过（`docs/board-notes.md`），本次主要是确认接线没变。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/ch32v307-hello
# 期望被拦：exit 1、<1s、打印 7 条、构建未启动
python D:/claude-embed/embedded-toolkit/scripts/physical_checklist.py --project D:/claude-embed/hw-projects/ch32v307-hello --attest --note "对照 docs/board-notes.md 接线节 + 实物：J2 跳线帽在位、Type-C 单线、PA9/PA10 到 J2 pin10/12"
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/ch32v307-hello
# 期望 PASS：BOOT/CHIPID/SYSCLK 横幅，6s 采集窗
```

### A2 ch32v307-rtc（8 条，约 8 分钟）

- 核对要点：`LSE-1` 本板 LSE 不起振、固件**回退 LSI** —— 看到 `CLK source=LSI (LSE timeout)`
  是预期，不是故障；`BAT-1` 只在测掉电保持时才算，没装电池就在 note 里写明「未测保持」。
- 基线：2026-11-01 同一命令三连绿（`docs/board-notes.md`），4 条期望 pass。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/ch32v307-rtc
# 期望被拦 → 核对 → attest → 再 verify，期望 BOOT-01/BKP-01/RTC-01/FR-SAFE-01 全 pass
```

### A3 ch32v307-selftest（8 条，约 8 分钟）

- 核对要点：`IWDG-1` 一旦启动关不掉；`LOG-1` 自检结果全靠串口打印（CRC/FLASH/IWDG 行）。
- **设计内现象**：自检末尾会 `WWDG armed → EWI ok → 停喂 → WWDG 复位`，采集里看到复位
  属预期，别当成崩溃。
- 基线：2026-11-01 三连绿、7/7（`docs/board-notes.md`）。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/ch32v307-selftest
# 期望被拦 → 核对 → attest → 再 verify，期望 7 条全 pass
```

### A4 ch32v307-envmon（11 条，约 15 分钟 + DHT 诊断）

- 外设四件：DHT11（PB0，需上拉）、电位器（PA0）、蜂鸣器（PB1，低电平触发）、
  HC-05（PA2→模块 RXD、PA3←模块 TXD，9600，**TX/RX 必须交叉**）。
- **先做 DHT 万用表三步**（顺序别换）：
  1. DATA 对 GND 电平：起始前空闲应为高；`idle-low` 说明被拉死；
  2. VCC 实测 3.3V、GND 共地；
  3. 拔掉传感器再量 DATA 对 GND：仍为低 = 线短地/接错脚；变高 = 传感器钳地。
- **attest 与 verify 分开看**：清单核的是**接线**，接线确认无误就可以 attest；
  但 `expectations.json` 已含 B 批（`SENSOR-01`、`DHT-01`），所以 **DHT 修好前 verify 必红**。
  这不是新问题，记「A 批绿、B 批红」即可，不要为了变绿去删期望。
- 基线：2026-11-02 A 批 3/3 PASS（`docs/board-notes.md`）。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/ch32v307-envmon
# 期望被拦 → 三步测量 → 接线确认后 attest → 再 verify
# 期望：A 批 3 条 pass；B 批 2 条按 DHT 实际状态（修好前红）
```

## 4. 工位 B：ESP32 ×2（纯 USB，无探针）

### B0 共同准备

- **数据线不是充电线**；换线是最快的排除动作。
- COM 号写死在 config：`esp32-hello=COM8`、`esp32s3-hello=COM3`。插上先看设备管理器，
  号变了就改 `.workbench/config.json`（或换回原 USB 口），否则 flash/capture 会直接报错。
- 进下载模式：按住 BOOT 再点 EN（或反之）；esptool 报 connect 失败先做这一步。
- 一次只插一块（两块同时插会让 COM 号漂）。
- ⚠️ **本机 `esptool.exe` 入口损坏（F-262）**：`capture.reset` 默认 `esptool` 会在采集前
  静默失败（rc=1、零输出），表现为 `[4] Capture: ERROR 复位失败`。工程侧置
  `"reset": "none"`（烧录本身以 hard reset 收尾）即可；esp32s3-hello 已这么配。

### B1 esp32-hello（8 条，约 8 分钟）

- ⚠️ 上次 checkpoint 是 **2026-09-27 `fail`**（分支 `panic-f200-phaseb`），之后没有成功记录；
  本次是第一次用当前固件实跑，结果以命令输出为准，别预设它绿。
- 核对要点：`USB-1` 数据线、`DL-1` 下载模式。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/esp32-hello
# 期望被拦 → 核对 → attest → 再 verify；console 走 UART0@115200
```

### B2 esp32s3-hello（8 条，约 8 分钟）

- 核对要点：确认板子是 **ESP32-S3**（不是 C3/S2）；S3 的 USB-JTAG 与 UART 是两条路，
  确认 esptool 用的是哪条。
- 基线：2026-10-25 checkpoint `ok`（main 分支）。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/esp32s3-hello
```

## 5. 工位 C：STM32F103 button-toggle（ST-Link + RTT）

- 接线：ST-Link 四线 `3V3/GND/SWDIO/SWCLK`；**不需要 UART**，日志走 RTT（端口 19022，
  采集窗 90s）。
- 核对要点：
  - `KEY-1` PA0 按键，现接线为**按下接 3V3、内部下拉**（`KEY_PRESS_LEVEL=1`）；
    若改成接 GND，要同步改 `User/bsp_key.h`，否则现象是「按键一直按下」。
  - `LED-1` PC13 **低电平点亮**，按「亮/灭」判断，不按高低电平理解。
- 基线：2026-10-25 checkpoint 五步全 `ok`（master）。

```bash
python D:/claude-embed/embedded-toolkit/scripts/verify.py --project D:/claude-embed/hw-projects/stm32f103-button-toggle
# 期望被拦 → 核对 → attest → 再 verify，期望 FR-SYS-01/FR-KEY-01 pass
```

## 6. 停摆项（不排）

| 工程 | 原因 | 解锁条件 |
|---|---|---|
| stm32f103-motor-speed | 硬件未到货（pending-hardware），15 条清单 | 电机 + 驱动板到货后，接在工位 C 之后（同 ST-Link） |
| stm32f103-mpu6050-oled | 已验（11-17 双向 + 11-18 21/21） | 无需再做 |
| stm32f103-adc-oled | 已验（FR-ALERT-01 双侧真机） | 无需再做 |

## 7. 进度表（做一块勾一块）

| # | 工程 | 条目 | 拦(rc=1) | 核对 | attest | verify | 备注 |
|---|---|---|---|---|---|---|---|
| A1 | ch32v307-hello | 7 | ✅ 12-02 | ✅ | ✅ | ✅ PASS 3/3 17.7s | 12-02 完成 |
| A2 | ch32v307-rtc | 8 | ✅ 12-02 | ✅ | ✅ | ✅ PASS 4/4 16.9s | 12-02 完成；清单订正 LSE-1/BAT-1 |
| A3 | ch32v307-selftest | 8 | ✅ 12-02 | ✅ | ✅ | ✅ PASS 7/7 20.3s | 12-02 完成 |
| A4 | ch32v307-envmon | 11 | ✅ 12-02 | ⏭ | ⏭ | ⏭ | 12-02 **维护者决定跳过**（DHT 未修；B 批必红） |
| B1 | esp32-hello | 8 | ✅ 12-02 | ☐ | ☐ | ☐ | 上次 fail，勿预设绿 |
| B2 | esp32s3-hello | 8 | ✅ 12-02 | ✅ | ✅ | ✅ PASS 3/3 51.8s | 12-02 完成；端口改 COM4、reset=none（F-262） |
| C1 | stm32f103-button-toggle | 8 | ✅ 12-02 | ☐ | ☐ | ☐ | RTT 90s 窗 |

## 8. 失败分支（按顺序查，别跳步）

1. **被拦** → 正常。核对清单 → `--attest` → 重跑。
2. **attest 后又拦** → 12h TTL 到了，或清单被改过（哈希变）。重签。
3. **verify 跑起来但失败** → 先看 `steps.physical_checklist.status` 是否 `ok`（确认不是闸的问题），
   再按「供电 / 接触 / 枚举 → 固件」归因。
4. **找不到探针** → 先问「是不是你自己拔的线」→ 跳线帽/排针插偏 → 换线 → 最后才怀疑适配器。
5. **CH32 串口报「匹配到多个端口」** → 你插了两块板，拔掉一块。
6. **ESP 报无 COM 口** → 换数据线 → 进下载模式 → 查驱动。

## 9. 收尾（每块 30 秒）

- [ ] verify 输出确认 `[0] Physical: OK  attested ... items=N`
- [ ] 把 verdict 原文贴进该工程 `docs/board-notes.md`（推荐；没有该文件的工程新建一节）
- [ ] 本文件 §7 勾掉
- [ ] 全部做完后：`embedded-toolkit/CHANGELOG.md` 补一条（哪个工程、日期、items 数、verdict），
      并回填 `docs/board-acceptance-todo.md` §3

## 附：命令速查

```bash
TK=D:/claude-embed/embedded-toolkit
P=D:/claude-embed/hw-projects

# 看闸状态（rc=1 未确认 / rc=0 已确认或未配置）
python $TK/scripts/physical_checklist.py --project $P/<工程> --check; echo rc=$?

# 登记确认（note 必填：哪块板、按什么核对的）
python $TK/scripts/physical_checklist.py --project $P/<工程> --attest --note "<说明>"

# 全链
python $TK/scripts/verify.py --project $P/<工程>
```
