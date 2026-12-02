# 板窗核对单（2026-12-02）

> 配套：[`bench-order-2026-12-02.md`](bench-order-2026-12-02.md) —— 上板当天的执行顺序
> （按调试器分工位、一次只插一块板、每块板的前置与预期结果）。本文件是逐条清单原文。

> 用途：把 8 个「清单已写、未对实物核对」的工程一次过完。
> 结论先行：**2026-12-02 已确认闸对 8 个工程全部生效**（逐个 `verify.py` 实跑均
> `rc=1`，Step 0 拦在构建之前，不碰板、不烧录）。引脚事实已与代码逐条对照，
> 本次修正 4 处 `source` 行号偏一行（envmon 3 处、selftest 1 处）。
>
> 纪律（铁律）：**核对由人做**；`--attest` 只能对确认过的实板签发，不代签。
> 每个工程走：`verify`（应被拦）→ 照下表逐条核对 → `--attest --note "..."` →
> `verify`（应放行）。
>
> 已经验过的不用再做：`stm32f103-mpu6050-oled`（11-17 双向 + 11-18 21/21）、
> `stm32f103-adc-oled`（FR-ALERT-01 双侧真机）。
>
> 不建清单的两个工程（设计如此，闸按 `not_configured` 跳过）：
> `ch32v307-examples`（编译级样例集、引脚随例变化、README 明写「未做硬件验收」）、
> `f103-core-board`（硬件设计工程：`.eprj3`/`pcb`/`sch`，不是固件工程）。

## 通用六条（每个工程都要过）

| id | 类别 | 核对 |
|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器或外部电源），外设与 MCU 共地 |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件先整排重插 |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没插偏一格 |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；SCL/SDA、TX/RX 按丝印核对 |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器 |
| DEV-1 | 器件 | 被测外设能自检：屏有画面 / 传感器能读 ID / 指示灯正常 |

ESP32 两个工程把 CON-2 换成 USB/下载模式相关条目（见各自小节）。

---

## 1. ch32v307-envmon（11 条）

关注点：DHT11 / 蜂鸣器 / 电位器 / HC-05 / 日志串口

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| DHT-1 | 极性 | DHT11：DATA→PB0（单总线，需上拉），VCC=3V3、GND 共地。 | User/pin_map.h:20-21 |
| BUZ-1 | 极性 | MH-FMD 蜂鸣器：信号→PB1，低电平触发（BUZZ_LEVEL_ON=0）。 | User/pin_map.h:24-27 |
| POT-1 | 极性 | 电位器：中间抽头→PA0（ADC1_IN0），两端→3V3/GND。 | User/pin_map.h:14-17 |
| HC05-1 | 极性 | HC-05：PA2(USART2_TX)→模块 RXD，PA3(USART2_RX)←模块 TXD，9600 8N1。TX/RX 必须交叉。 | User/pin_map.h:7-11 |
| LOG-1 | 器件 | 日志与 HardFault 指纹走 USART1 直写；确认 USB-TTL 接在 USART1 那一侧。 | User/ch32v30x_it.c:44-75 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/ch32v307-envmon" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 2. ch32v307-hello（7 条）

关注点：仅日志串口（无外设）

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| LOG-1 | 器件 | 日志走串口（capture 后端见 .workbench/config.json），确认 USB-TTL 接在给日志的那一路。 | .workbench/config.json:capture |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/ch32v307-hello" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 3. ch32v307-rtc（8 条）

关注点：LSE 晶振 / 备份电池

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| LSE-1 | 器件 | 32.768kHz 晶振与负载电容在位；本板实测 LSE 不起振时固件回退 LSI，看到走 LSI 不一定是 bug。 | User/main.c:16-29 |
| BAT-1 | 器件 | VBAT 备份电池装好（若测掉电保持），否则断电后时间丢失是预期行为。 | RTC 备份域语义 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/ch32v307-rtc" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 4. ch32v307-selftest（8 条）

关注点：IWDG / 日志串口

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| IWDG-1 | 器件 | 自检含 IWDG 段：一旦启动无法关闭，确认喂狗窗口与复位预期，别在调试中途被看门狗打断。 | User/main.c:92 |
| LOG-1 | 器件 | 自检结果全部靠串口打印（CRC/FLASH/IWDG 行），确认日志串口接对。 | User/main.c:47-112 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/ch32v307-selftest" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 5. esp32-hello（8 条）

关注点：USB 数据线 / 下载模式

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| USB-1 | 接触 | USB 线是数据线不是充电线；换线是最快的排除动作。 | esptool 无 COM 口 |
| DL-1 | 拔线 | 烧录需要进下载模式：按住 BOOT 再点 EN（或反之）；esptool 报 connect 失败先做这一步。 | esptool 复位序列 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/esp32-hello" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 6. esp32s3-hello（8 条）

关注点：目标芯片型号 / USB-JTAG 与 UART 两条路

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| USB-1 | 接触 | 确认板子是 ESP32-S3（不是 C3/S2）；USB 数据线，必要时用板载 USB 口而非 UART 桥。 | sdkconfig CONFIG_IDF_TARGET |
| DL-1 | 拔线 | 进下载模式：BOOT+EN 组合；S3 的 USB-JTAG 与 UART 是两条路，确认 esptool 用的是哪条。 | esptool 复位序列 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/esp32s3-hello" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 7. stm32f103-button-toggle（8 条）

关注点：按键极性 / PC13 LED 低电平点亮

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | 调试口四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| KEY-1 | 极性 | 按键接 PA0；固件两种读法都在（上拉/下拉两套），确认按键按下的电平与固件配置一致。 | User/bsp_key.h:16-17 |
| LED-1 | 极性 | 板载 LED 在 PC13，低电平点亮——按「亮/灭」判断行为，不要按高低电平。 | User/bsp_led.h:16-17, User/bsp_led.c:37 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/stm32f103-button-toggle" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```


## 8. stm32f103-motor-speed（15 条）

⚠️ **硬件未到货（pending-hardware），核对前先确认电机与驱动板已到**

关注点：电机驱动 / 编码器 / 遥测 / 按键 / OLED

| id | 类别 | 核对 | 出处 |
|---|---|---|---|
| PWR-1 | 供电 | 3V3 轨实测 3.3V±0.15V（调试器供电或外部电源），外设与 MCU 共地。 | — |
| CON-1 | 接触 | 杜邦线逐根轻拉不脱；读不到器件时先整排重插一次再查代码。 | — |
| CON-2 | 接触 | SWD 四线（3V3/GND/SWDIO/SWCLK）在正确排针上，没有插偏一格。 | — |
| POL-1 | 极性 | 每个模块 VCC/GND 没接反；I2C 的 SCL/SDA、串口的 TX/RX 按模块丝印核对。 | — |
| PROBE-1 | 拔线 | 没有别的窗口/会话/工具占着同一个调试器；连不上时先问人有没有拔线，再查环境，最后才怀疑适配器。 | — |
| DEV-1 | 器件 | 被测外设本身能自检：屏有画面、传感器能读 ID、模块指示灯正常。 | — |
| PWM-1 | 极性 | 电机驱动 PWM：TIM1_CH1 → PA8（20 kHz）。 | docs/board-notes.md:31 |
| DIR-1 | 极性 | 方向控制 AIN1/AIN2 → PB13/PB14；两者不可同时为高。 | docs/board-notes.md:32 |
| STBY-1 | 极性 | 急停 STBY → PB12，须为高电平驱动才使能。 | docs/board-notes.md:33 |
| ENC-1 | 器件 | 编码器 A/B → PB6/PB7（TIM4 编码器模式 + EXTI6 于 A；PB 全 5V 容忍，不可接 PA0–PA7）；线序 A/B 反接只影响方向符号。 | docs/board-notes.md:34；spec §4 引脚耐压 |
| UART-1 | 器件 | 遥测 USART1 TX/RX → PA9/PA10，115200 8N1；USB-TTL 的 RX 接 PA9。 | docs/board-notes.md:35 |
| KEY-1 | 极性 | 按键 K1/K2/K3 → PB0/PB1/PB15；上电默认电平须与固件假设一致。 | docs/board-notes.md:37 |
| I2C-1 | 极性 | OLED 软件 I²C：SCL=PB8、SDA=PB9，模块 VCC=3V3、GND 共地。 | User/MyI2C.c:17-19 |
| LED-1 | 器件 | 状态灯 PC13（板载），用「亮/灭」判断，不按高低电平理解。 | User/main.c:49,55 |
| PWR-2 | 供电 | 电机电源与 MCU 电源分开供电并共地；先确认电机电源电压与驱动板额定一致。 | docs/board-notes.md 供电段 |

核对完登记（把 `<workspace>` 换成本机工程根）：
```bash
python scripts/physical_checklist.py --project "<workspace>/hw-projects/stm32f103-motor-speed" --attest --note "<按什么核对的，例：对照 docs 接线表 + 实物>"
```

