# B1 / C1 上板操作单（2026-12-03）

> **状态（2026-12-19）**：C1 `stm32f103-button-toggle` 已验收通过（8 条 → attest →
> verify **3/3 PASS** 90.8s，`hardware_validated`，记录见工程仓 `docs/board-notes.md`）；
> **B1 `esp32-hello` 不再可验**——维护者告知初代 ESP32（CH340）板已无，现场只枚举到
> ESP32-S3 的 FTDI 口 COM3（esptool `chip_id` 实测 `ESP32-S3 (QFN56) rev v0.2`，
> MAC `e0:72:a1:d2:68:d8`，与 `esp32s3-hello` 记录一致）。

> 对象：[`bench-order-2026-12-02.md`](bench-order-2026-12-02.md) §7 剩下的两块 ——
> **B1 esp32-hello**（工位 B）与 **C1 stm32f103-button-toggle**（工位 C）。
> 不含 A4 envmon（维护者已决定跳过）与 motor-speed（硬件未到货）。
> 口径：**只看 `verify.py` 的 verdict + 物理操作实测**，不看 review、不看单测；
> 一次只连一块板，attest 只对确认过的实板签发。

## 0. 速查

| | B1 esp32-hello | C1 stm32f103-button-toggle |
|---|---|---|
| 工位 | B（纯 USB，无探针） | C（ST-Link + RTT） |
| 端口 | `COM8`（config 写死） | SWD 四线；RTT 19022 |
| 构建 | IDF（`builder=idf`，超时 900s） | gcc + Makefile（`target=button-toggle`） |
| 采集 | UART 115200，**15s** | RTT，**90s** |
| 清单 | 8 条 | 8 条 |
| 期望 | FR-BOOT-01 / FR-TICK-01 / FR-SAFE-01 | FR-SYS-01 / FR-KEY-01 / FR-SAFE-01 |
| 人工动作 | 进下载模式（BOOT+EN） | **90s 窗内按 ≥1 次键** |
| 预计 | ~8 分钟 | ~8 分钟 |

## 1. 开工前（不接板，5 分钟）

```powershell
python <d-claude-root>\tools\cc-ops\hw_preflight.py
python <toolkit>\scripts\verify.py --doctor --strict
```

- preflight 末行 `RESULT: clear to open a hardware session` = 通过。
- **B1 不走 pyOCD**，探针没插时 preflight 报 `no supported pyOCD probe could be opened` 属正常；
  C1 才需要 ST-Link 在位。
- 确认没有别的窗口占着 ST-Link（McuBuddy / OpenOCD / 另一个 VS Code 调试会话）。

## 2. B1：esp32-hello

### 2.1 接线与前置

- 被测板 = **初代 ESP32**（CH340 或 CP210x），一根 USB 线同时供烧录与串口。
- **配置写死 `COM8`**（`.workbench/config.json` 的 `flash.port` / `capture.port`）；
  设备管理器里不是 COM8 就换回原 USB 口，或改 config 两处端口。
- 数据线不是充电线；换线是最快的排除动作。
- 清单里 **`CON-2`（调试口四线）对 ESP32 不适用**——没有 SWD，attest 的 `--note` 里写明。
- 基线提醒：**上次 checkpoint 是 2026-09-27 `fail`**（分支 `panic-f200-phaseb`），
  本次是当前固件第一次实跑，**结果以命令输出为准，别预设绿**。

### 2.2 `capture.reset` 要不要改回 `esptool`？

**不用改，保持默认。** 依据：

- 该工程 config 里**没有 `capture.reset` 键**，`esp_runtime.py:244` 的默认就是 `"esptool"`。
- F-262 已把复位命令从 `esptool ...` 改成 `python -m esptool ...`（commit `2c76903`），
  并有用例 `test_esptool_reset_uses_python_module_entry` 钉住命令形态。
- **但该修复只在 host 用例里验过**，B1 正好是它的首次真机验证。

失败兜底：若 `[4] Capture: ERROR 复位失败`，先跑 `python -m esptool version` 确认入口可用；
仍红则临时置 `"reset": "none"`（烧录本身以 hard reset 收尾），并在 board-notes 记
「F-262 修复真机未过，已回退 none」——**这是结论，不是绕过**。

### 2.3 命令（三步）

```powershell
$TK = "<toolkit>"
$P  = "<workspace>\hw-projects\esp32-hello"

# 1) 先确认闸会拦：期望 rc=1、<1s、打印 8 条、构建未启动
python $TK\scripts\verify.py --project $P

# 2) 对实物核对 8 条后登记（note 必填）
python $TK\scripts\physical_checklist.py --project $P --attest --note "对照 physical-checklist.json 8 条 + 实物：<板型号>，USB 数据线，COM8 枚举正常，可进下载模式；CON-2（SWD 四线）对 ESP32 不适用"

# 3) 全链：期望 BOOT/TICK/SAFE 3/3，采集 15s
python $TK\scripts\verify.py --project $P
```

只看闸状态不改状态：`python $TK\scripts\physical_checklist.py --project $P --check; echo rc=$?`

### 2.4 判红分支

| 现象 | 先查 |
|---|---|
| 无 COM 口 | 数据线 → 驱动（CH340/CP210x）→ 下载模式 |
| esptool connect 失败 | 按住 BOOT 再点 EN 进下载模式；再看端口是否被别的工具占 |
| 构建失败 | `machine.json` 的 `esp_idf_path` 指向 `<toolchains>\vendor\esp-idf`（v5.4.4）；本工程不要求 5.5 |
| 采集空 | 波特率 115200；串口线是否接在 UART0（TX/RX 交叉） |

## 3. C1：stm32f103-button-toggle

### 3.1 接线与前置

- ST-Link 四线：`3V3 / GND / SWDIO / SWCLK`；**不需要 UART**，日志走 RTT。
- 按键接 **PA0，按下为高**（另一端接 3V3、内部下拉，`User/bsp_key.h:16-17`
  的 `KEY_PRESS_LEVEL = 1U`）；若你改成接 GND，要同步改这个宏，否则现象是「一直按下」。
- 板载 LED 在 **PC13，低电平点亮**——按「亮/灭」判断，别按高低电平理解。
- 采集窗 **90s**（config `capture.duration_sec=90`；`verify.py` 的 `--timeout`
  缺省时优先用它，不用手加参数）。

### 3.2 命令（三步）

```powershell
$TK = "<toolkit>"
$P  = "<workspace>\hw-projects\stm32f103-button-toggle"

# 1) 期望 rc=1、<1s、打印 8 条
python $TK\scripts\verify.py --project $P

# 2) 核对后登记
python $TK\scripts\physical_checklist.py --project $P --attest --note "对照 physical-checklist.json 8 条 + 实物：ST-Link 四线在正确排针，PA0 按键接 3V3（按下高），PC13 LED 低电平点亮"

# 3) 全链：期望 FR-SYS-01 / FR-KEY-01 / FR-SAFE-01 全 pass
python $TK\scripts\verify.py --project $P
```

**第 3 步开始采集后，90s 窗内必须按至少 1 次键**（FR-KEY-01 要求 `TGL [0-9]{4}` 四位计数），
按完看 LED 翻转。不按 = 必红，且是预期内的红。

### 3.3 判红分支

| 现象 | 先查 |
|---|---|
| 找不到探针 | **先问「是不是你自己拔的线」** → 四线插偏一格 → 换线 → 最后才怀疑适配器 |
| RTT 连不上（`SEGGER RTT` 未找到） | 固件是否启用 RTT；`openocd.cfg`；19022 是否被别的会话占 |
| 按键无反应 | 按下电平与 `KEY_PRESS_LEVEL` 是否一致（接 GND 要改成 `0U`） |
| LED 行为像反的 | PC13 是低电平点亮，按亮/灭判断 |

## 4. 收尾（每块 30 秒）

- [ ] verify 输出里确认 `[0] Physical: OK  attested ... items=N`
- [ ] **两工程目前都没有 `docs/` 目录**，需新建 `docs/board-notes.md` 贴 verdict 原文
- [ ] `bench-order-2026-12-02.md` §7 对应行勾掉
- [ ] `docs/board-acceptance-todo.md` §3 状态列更新（B1/C1 → ✅）
- [ ] `CHANGELOG.md` 补一条（哪个工程、日期、items 数、verdict）

## 5. 两条现状提醒

1. **两个工程仓已在 2026-12-03 推送并规范化署名**：11-17 的物理清单提交已上远端
   （esp32-hello 新 HEAD `988e542`、button-toggle `203734d`；全历史由
   `Claude Code <embedded-dev@local>` 重写为 xujiujiu0628，tree 零差异，旧 SHA 不再解析）。
2. B1 完成后，若 F-262 真机通过，可把 `esp32s3-hello` 的 `"reset": "none"` 改回缺省，
   少一处临时兜底——这一步单列，别和 B1 混在同一次改动里。
