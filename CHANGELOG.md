# Changelog

格式约定: 每条含发现编号（代管期 findings 编目）与证据 commit。当前版本以
`VERSION` 文件为准（`wb_common.toolkit_version()` 读取）。

## Unreleased

> 口径: v0.13 封袋之后、尚未进版本封袋的账目。版本号仍以 `VERSION` 为准，
> 封袋时才 bump；每条附证据 commit。

- **F-286 (docs, 验收): C1 stm32f103-button-toggle 真机验收通过 — 8 条清单 → attest → verify 3/3 PASS**（2026-12-19；工程仓记录 commit `ca82058`）:
  **过程**: `hw_preflight.py` 输出 `RESULT: clear to open a hardware session`
  （ST-Link `78009E001431363534313541`）→ 首次 `verify.py` 被 F-250 物理闸拦下
  （rc=1、构建未启动、打印 8 条清单）→ 维护者对实物逐条核对 8 条后 `--attest`
  （`items=8`，TTL 12h）→ 全链复验：Build 0 error / 0 warning、Flash
  `Verified OK`、Capture RTT 31 行 90.8s、Verify `FR-SYS-01` / `FR-KEY-01` /
  `FR-SAFE-01` **3/3 PASS**；`status=ok`、`evidence=hardware_validated`、
  `elapsed_sec=93.8`、rc=0。
  **采集原文**: boot 横幅 + `TGL 0001`~`TGL 0027`（27 次按键计数无跳号）；
  `capture.warning` 静默 58.4s 属预期（固件只在按键确认时打印）。
  **回填**: 工程仓 `docs/board-notes.md`（`ca82058`）；本仓
  `docs/board-acceptance-todo.md` §3 与 `docs/bench-order-2026-12-02.md` §7 的 C1 行。
  **边界**: 仅 verify 全链验收，未跑 `release.py` G0–G3 发布门禁；B1 esp32-hello
  **不再可验**（维护者 2026-12-19 告知初代 ESP32/CH340 板已无，现场只枚举到
  ESP32-S3 的 FTDI COM3，esptool `chip_id` 实测 `ESP32-S3 (QFN56) rev v0.2`、
  MAC `e0:72:a1:d2:68:d8`；三份板窗文档已回填 ⏭）。

- **F-285 (test, coverage): 补 F-282~F-284 未覆盖路径 — CI 覆盖率门禁 92%→94%**（证据 commit `5927bad`）:
  **背景**: F-282~284 新增 819 条语句、196 条未覆盖，`coverage-gate` 掉到
  92% < 棘轮下限 93（run `50478197052`，其余 11 job 已绿）。
  **改动**: 只补测试，不动实现——`toolchain_selfcheck`（校验/tar/链接/穿越/缓存/
  探测/回填错误/CLI 文本输出）、`serial_runtime`（state 源/`_pid_alive`/
  `resolve_actor`/`hello_session` 分支）、`serial_mux`（握手分片/超长控制行/
  recv 超时与 OSError/只读幂等/状态输出）、`serial_send`/`serial_log`（mux
  写锁失败/解码回退/信号停循环/写错误出口）、`diag_bundle`（审计坏行/板卡异常/
  machine 缺失/默认输出路径）、`wb_common`（板卡档案校验错误分支/`load_json_object`）。
  另修 `test_zip_slip_rejected` 假绿（下载器没换坏包，实际解的是好 zip）与
  `test_every_cli_imports_under_isolated_mode` 对应的自引导用例。
  **验证（本地）**: `python -m unittest discover -s tests` 2574 例 OK (skipped=4)；
  `ruff check scripts tests` 全绿；`coverage report --include="scripts/*"` →
  **11006 stmts / 624 miss = 94.33%**（补测前 11006 / 824 = 92.51%）。
  **边界**: 门禁下限暂维持 93 未上调（待 CI 实跑数确认后再按棘轮纪律决定是否升 94）。

- **F-284 (feat, profile): 板卡一等实体 + 工具链受控自检/SHA-256 安装 + doctor 脱敏诊断包**（证据 commit `9f111af`）:
  **背景**: 芯片参考 (`data/*-ref.json`) 与 `machine.json` 之间缺一层"这块板是
  什么"的稳定描述; 工具链靠手工配置、无完整性校验; 故障取证靠人肉收集, 易夹带
  本机路径与凭据。
  **改动**:
  ① `wb_common`: 板卡档 `config/boards/<board_id>.json` (六段 `board_id`/
     `name`/`chip`/`probe`/`uart`/`pins`/`docs`), 新增 `load_board` /
     `list_boards` / `board_path` / `board_from_workspace` / `resolve_chip_ref`;
     板卡档携带 `evidence` 键即拒绝加载 (证据只能由 verify 产生);
     `load_machine` / `load_ref` 契约不变。
  ② `toolchain_selfcheck`: `install_toolchain` 固定版本 + SHA-256, 暂存目录解压,
     ZIP 越界 / tar 链接条目拒绝, 校验失败目标目录不落; 只写
     `~/.embedded-toolkit/toolchains/`, **不改 PATH**; `check_toolchain` 四态
     (ok/missing/placeholder/skipped); `backfill_machine_json` 只改指定键;
     新增 CLI (`--install/--backfill/--json`) 与 `etk-toolchain` 入口。
  ③ `diag_bundle` + `verify --doctor --bundle [PATH]`: 打包 doctor / machine /
     serial_mux 审计摘要 / board / env / last_failure, 文本统一脱敏
     (`<home>` / `<user>` / `<redacted>`), 返回 path + sha256。
  ④ `mcp_server`: doctor 增 `bundle` 布尔参数。
  **验证口径（诚实登记）**: 板卡一等实体、受控工具链自检/SHA-256 安装与
  doctor --bundle 脱敏诊断包**已由纯 mock 套件与 CLI 冒烟实证**——
  `python -m unittest discover -s tests` 2489 例 OK (skipped=4)、
  `ruff check scripts tests` 全绿; **本分支未推送, CI 未触发**; **真机待实测**。
  **边界**: 板卡档尚未驱动 verify 自动选参 (探针/串口仍走工程 config.json);
  工具链未做真实上游网络安装 (仅本地假下载验证 SHA/解压/清理/回填);
  `--bundle` 尚未用真实故障现场人工审阅。
  **补记（2026-12-19）**: 推送 master + 全部 tag 后 CI run `50477197272` 红于
  `test_every_cli_imports_under_isolated_mode`（`toolchain_selfcheck.py` 缺
  F-236/F-274 同款 `_SCRIPTS_DIR` 自引导）→ 修复 commit `ec2290b`。

- **F-283 (feat, serial): ai/human/system 三角色审计 + 人工干预 G2 阻断**（证据 commit `44cf271`）:
  **背景**: Phase 1 的 observer/controller 只解决"谁能写", 没解决"谁写了";
  人工在采集窗内敲串口会把人工输出混进自动验证证据。
  **改动**:
  ① `serial_mux`: 每次连接由服务端分配 `session_id`; 三角色 `ai/human/system`
     (非法 actor → `hello_denied/bad_actor`); 所有写尝试落
     `write_audit.jsonl` (`ts/epoch/session_id/actor/role/accepted/bytes/sha256`),
     会话开/握手/关落 `session_audit.jsonl`; 控制帧只回发送者。
  ② `serial_runtime`: `resolve_actor()` (环境变量 `EMBEDDED_TOOLKIT_ACTOR`
     优先)、`hello_session()`; `serial_send` 以 human 身份申请 controller。
  ③ `serial_log`: mux 下建立 observer 会话并写 `<output>.meta.json` 旁车。
  ④ `esp_runtime.step_capture_uart`: 采集窗内读审计档, human 已接受写入 →
     `human_intervention` / `human_session_id` / `human_write_count`。
  ⑤ `verify`: 采集元数据提升到最终结果顶层。
  ⑥ `release` G2: `human_intervention=True` 硬拦, 无豁免旗标; 四档 evidence
     枚举不变 (板子确实跑过, 问题在"纯净自动化"前提)。
  ⑦ `mcp_server`: `actor` 入参在 `plan_tool_call` 与 `_validate_param` 双重
     拒绝; 子进程强制 `EMBEDDED_TOOLKIT_ACTOR=ai`; 新增只读 `serial_status`。
  **验证口径（诚实登记）**: 三角色审计、人工介入标记与 G2 阻断**已由纯 mock
  套件实证**——`python -m unittest discover -s tests` 2458 例 OK (skipped=4)、
  `ruff check scripts tests` 全绿；**本分支未推送，CI 未触发**；**真机 COM 口
  尚待实测**（真实串口下的 session 归属、采集窗边界与人工写入检测均未上板）。
  **边界**: 人工检测依赖 mux 与 verify 同一 workspace 的审计档; 直连串口无法
  检测; 只有已接受写入计入。

- **F-282 (feat, serial): Windows 原生 TCP serial_mux、写仲裁与断线只读锁定**（证据 commit `0703eb3`）:
  **背景**: F-032 的 socat 硬依赖使 mux 在 Windows 整体不可用; verify 的 UART
  采集与 serial_monitor 会抢同一物理 COM 口。
  **改动**:
  ① `serial_mux.start_mux` 不再因缺 socat 早退——Windows / 无 socat 环境走
     原生 TCP 模式 (`mode:"tcp"`, 只起 serve 进程), 有 socat 的 POSIX 保持
     `mode:"pty"` 双开口; state.json 增 `mode` / `state` / `closed_at`。
  ② 客户端角色: 缺省 `observer` (纯字节流兼容), `\x00LYNX1 {"role":"controller"}`
     握手申请独占写锁; 同一时刻仅一个 controller, 非持锁写入回
     `write_rejected` 控制帧 (不静默丢弃); `serial_send` 经 `claim_controller`
     自动申请。
  ③ 读循环死亡 → 会话不可逆 `read_only`: 向所有客户端广播 `session_closed`
     边界事件 (ISO8601 `at`), append 到
     `.workbench/logs/serial/mux_events.jsonl`, state 标 closed, 关串口句柄后
     按既有 F-097 路径非零退出; 重连数据不混入旧会话。
  ④ `esp_runtime.step_capture_uart` 检测到匹配的活跃 mux 时改经 `socket://`
     订阅 (结果带 `mux:true` / `reset:"skipped_mux"`), 不与 serial_monitor
     抢物理口; 无活跃 mux 时直连路径逐字节不变。
  ⑤ `failure_context` 的 missing 提示按 `capture.method` 生成
     (uart / rtt / semihosting / sim), 不再对 UART 后端谎称 "Semihosting OK"。
  **验证口径（诚实登记）**: Windows 原生 TCP serial_mux、写仲裁与断线只读
  锁定**已由纯 mock 套件实证**——`python -m unittest discover -s tests` 2440
  例 OK (skipped=4)、`ruff check scripts tests` 全绿；**本分支未推送，CI 未
  触发**；**真机 COM 口尚待实测**（收/发、断线重连、写锁竞争均未上板）。
  真机复测命令: `python scripts/serial_mux.py start --port COMx --baudrate
  115200` + 另开 `python scripts/serial_monitor.py`。
  **边界**: PTY 模式行为未改（仅 mock 覆盖）；裸 TCP 写入者现在必须先握手
  申请 controller，否则被显式拒绝（有意行为变更）。

## 0.13 — 2026-12-09（CHANGELOG 归档 · Keil 退役桥移除 · verify 五模块拆分与解耦 · ruff E/F/I/UP/B 扩展 · wb_common 原子写与共享原语收口 · 测试语义化重命名 · README 同步 · pin-mapping LQFP48 补全）

> 封袋定义: 自 v0.12 标签（tag 对象 b20ee84, 2026-12-02）之后落入本账本的
> 全部账归入 0.13——含 F-260~F-281 及本版重构/治理工作（PR #6~#16 等）。
> 账目物理位置说明（F-092 单堆制 + 零删承诺）: F-260~F-265 由 v0.12 后新开的
> Unreleased 段原样归入；F-266~F-281 原为 v0.12 封袋后提交，按 0.12 封袋定义
> （仅 F-247~F-259）归位到本版，内容零删零改、仅归类。核对以 git 锚点为准、
> 勿以本文件行位置为准。
> 锚点口径: v0.12 tag 对象 b20ee84（封袋 commit, 2026-12-02）。
> 证据口径: 本版为内部质量/治理批次（lint 扩展、模块拆分、原语收口、数据补全、
> 文档与测试整理），无新增真机门禁；真机基线沿用 0.12。

### 本版要点（v0.12 之后的重构与治理）

- **CHANGELOG 归档（docs）**: v0.11 及更早历史流水账按版本迁入 `docs/changelog/`（v0.8-v0.11 / v0.6-v0.7 / v0.1-v0.5-legacy，append-only、字节级零删），根账本仅留 Unreleased/最新版+索引；`mcp_server` 去重复 import、路径卫生钉补通用兜底。证据 commit `e6241c9`。
- **Keil 退役桥移除（refactor）**: 删除 `_keil_bridge_paths`/`DEFAULT_KEIL_ARCHIVE`/`KEIL_BRIDGE_DIR` 与 `step_build/step_analyze` 的 keil 分支，`builder="keil"` 改为未知后端显式报错；仅支持 `gcc|idf`。证据 commit `e377a77`。
- **verify.py 五模块拆分（refactor）**: 按口径 A 拆为 `verify_preflight/build/backend/judge/report`，`verify.py` 1969→1388 行；CLI/退出码/结构化输出不变。证据 commit `8812334`。
- **verify_* 反向耦合解除（refactor）**: 子模块去除 `import verify as _v`，改由 `verify.py` 显式注入原语/运行时状态；移除 `__main__→verify` 别名；收回分层临时豁免。证据 commit `318be1d`。
- **ruff 规则扩展与存量清零（lint）**: `select` 扩展为 `E/F/I/UP/B`；安全修复 I/UP 存量、清除全部 UP030/UP031（1 处正则模板保留 `# noqa`）、清零 11 处 flake8-bugbear 命中且无新增豁免。证据 commit `ee64715` / `2134ed0` / `6e7dc61` / `ed2a08b`。
- **wb_common 原子写与共享原语收口（fix/refactor）**: `atomic_write_json` 对 `os.replace` 瞬时 `PermissionError` 有界重试并在失败时清理 `.tmp`；新增 `run_git`/`load_json_object` 收口 release/release_audit/evidence_export/physical_checklist 重复 helper（保留 stdlib-only 与 F-029 分层边界）。证据 commit `64e585a` / `b5359f6`。
- **tests 语义化重命名（chore）**: 11 个工单号命名测试文件改为语义化 `tests/test_<功能>.py`，用例总数 2424 不变。证据 commit `35755e9`。
- **README 结构同步（docs）**: 脚本数 47→54、补 `verify_*` 五子模块、补 `docs/changelog/` 归档索引。证据 commit `2476cfb`。
- **pin-mapping LQFP48 补全（feat）**: `data/pin-mapping-f103.json` 扩展 `source_types` 支持 CubeMX MCU DB 权威出处，补 USART/I2C/SPI/TIM/ADC 共 12 外设 38 行（合计 42 行），与 ref/gen-maps 38/38 交叉验证无冲突。证据 commit `81aba6b`。

- **F-260 (ci, flake): `test_pump_drains_without_blocking_writer` 在 coverage-gate 抖动一次 — ready 15s 超时，rerun 通过**（本条即记账 commit）:
  **现象**: v0.12 封袋后首跑 CI run `46831084103`，coverage-gate job 单红：
  `test_openocd_startup_wait.StderrPumpDrainTests.test_pump_drains_without_blocking_writer`
  的 `self.assertTrue(ready)` 为 False —— 15s 内没等到子进程 stderr 的
  `Listening on port 3333` 行；同 run 其余 8 个 job 绿、本地同测试通过
  （全量 2354 passed）。
  **处置**: `gh run rerun 46831084103 --failed` 后 coverage-gate 绿、run 结论
  success；tag 与 Release 按「九 job 全绿」落，Release 正文如实写明 rerun。
  **未做**: 未定位根因（怀疑覆盖率插桩下子进程启动 + 管道排空在负载下变慢，
  15s 窗偏紧）；**只出现一次，不据此改阈值**——按量化纪律，单次数据不下
  结论，复现第二次再处置。
  **复测**: `python -m pytest tests/test_openocd_startup_wait.py -q`（本地）与
  `gh run rerun <id> --failed`（CI）。

- **F-261 (docs, 隐私收口): v0.7 Support purge 状态核查 + 裁定接受残留；runner 名 5 位后缀占位化**（本条即记账 commit）:
  **核查（2026-12-02）**: 用 `gh api` 按 09-28 重写 map 的旧 SHA 探测——`005379b…` /
  `05c9f2f…` 仍返 `200 OK`，伪 SHA 返 `422`（排除误判），即 GitHub 侧旧对象仍可达、
  **Support purge 从未发生**。抽查旧对象内容：仅到本机目录名级别
  （`<d-claude-root>\vendor\…`、`<python>\python.exe`、`<local-workspace>\…`），
  author 邮箱早在 09-01 已洗成 `@users.noreply.github.com`，差异 blob 与旧 CHANGELOG
  中本机用户名计数 0——**无凭证、无邮箱**。
  **裁定（维护者 2026-12-02，选项 B）**: 接受残留，不做 Support purge（内容已无凭证/
  邮箱，继续追收益低）。本条即销账记录，不再列为待办。
  **顺带（选项 C）**: 当前 `CHANGELOG` F-249 条目里的 runner 名把本机 5 位数字后缀再次
  写公开（`926f435` 引入），已中性化为 `desk-<uid>`（账目零删承诺不变，仅片段占位；
  原文以 git 历史 `926f435` 为锚）。runner 本身不改名（避免重新 config 致短暂掉线）。
  **注**: 0.8 封袋注记「41 处 SHA 引用零可达」是**本地**口径（重写后本地对象已删），
  远端不成立——以本条实测为准。

- **F-262 (fix, 采集): IDF 环境 `esptool.exe` 静默退出 1，`capture.reset=esptool` 必红 — 复位命令改走 `python -m esptool`**（2026-12-02，**已修**）:
  **现象**: esp32s3-hello 换到板载 USB-JTAG（COM4）后，全链在 `[4] Capture` 报
  `复位失败 (端口被占/板子未上电?)`，错误尾巴只有 export.ps1 的激活日志；
  `--no-build --no-flash` 同样复现，排除构建/烧录。
  **根因（实测）**: `D:\toolchains\vendor\esp-idf-tools\python_env\idf5.4_py3.14_env\Scripts\esptool.exe`
  **静默退出 1、输出 0 字节**（`esptool.exe --help` 同样 rc=1/0 字节）；
  同一环境 `python -m esptool version` 正常（`esptool.py v4.12.0`，rc=0）。
  capture 复位路径（`esp_runtime.step_capture_uart` → `run_idf_`）调用的正是 `esptool ...`。
  **本轮处置（工程侧，非工具侧）**: esp32s3-hello 的 `.workbench/config.json` 置
  `capture.reset: "none"`（flash 本身以 hard reset 收尾），全链 PASS：75 行、3/3、51.8s；
  配置变更入工程仓。
  **修复（2026-12-02 收工前补）**: `esp_runtime.step_capture_uart` 的复位命令由
  `esptool ...` 改为 `python -m esptool ...`（export.ps1 已把 venv 的 python 前置到
  PATH）；新增用例 `test_esptool_reset_uses_python_module_entry` 钉住命令形态。
  工程侧 esp32s3-hello 可改回 `capture.reset=esptool`（缺省值），不再需要 `none` 兜底。
  影响面：本机所有 `capture.reset=esptool` 的 ESP 工程；esp32-hello 待上板复验。

- **F-263 (feat, 构建): 工程级 IDF 覆盖 `idf.path` / `idf.tools_path` — 一台机器跑两个 IDF 大版本**（本条即记账 commit）:
  **背景**: s3-xiaozhi 依赖 `78/esp-ml307 3.6.5` / `78/uart-eth-modem 0.3.5`，要求
  `idf>=5.5.2`；`machine.json esp_idf_path` 指向 v5.4.4（esp32s3-hello 等按它验过，
  不能全局改），原 `resolve_idf_path()` 只读全局键 → CMake 阶段版本求解失败。
  **改动**: `resolve_idf_path(override=None)` / `_idf_env(tools_path=None)` /
  `run_idf(..., idf_path=, tools_path=)` 三处接工程覆盖；`step_build_idf` /
  `step_flash_esptool` / `step_capture_uart` 从 `.workbench/config.json` 的
  `idf.path` / `idf.tools_path` 透传；`verify.py` 两个调用点补 `idf_cfg`。
  **缺省仍回落 machine.json，存量工程零变化。**
  **工程侧**: `s3-xiaozhi/.workbench/config.json` 置 5.5 两键，端口 COM3→COM4。
  **验证（host）**: 新增 6 条用例（export 脚本选择 / tools 覆盖 / build·flash·capture
  透传 / 复位命令形态）；全量 `python -m pytest -q` → **2361 passed, 4 skipped**。
  **验证（真机，构建已证 / 烧录待复测）**: 经工具链 `step_build_idf` 实跑 s3-xiaozhi：
  IDF 5.5.4、0 error / 3 warning、产出 `build/xiaozhi.bin` 2.6MB；
  随后 `step_flash_esptool` 因 **COM4 消失**（板子被拔/未枚举，`Could not open COM4`）
  失败——环境原因，非代码。复测：插回板子后跑 `verify.py --project <workspace>/robot-platform/s3-xiaozhi`。

- **F-264 (docs, 运维): 真机 runner 自启核验 — 持久化从「未拍板」转为「已落地并复核」**（本条即记账 commit）:
  **背景**: F-249 条目里「自托管 runner 当前离线 / 持久化方案未拍板」是 11-18 当时口径
  （原文已标「当时口径，已被上段取代」）。2026-12-02 17:13 本机配了登录计划任务，
  但未入账；v0.12 对外通报仍沿用旧口径，需要一条可核的现状记录。
  **核验（2026-12-03）**: 三条证据——
  ① `gh api repos/xujiujiu0628/embedded-toolkit/actions/runners`: `desk-<uid>`
  `status=online`、`busy=false`、labels `self-hosted/Windows/X64`，**单实例、无重复注册**；
  ② 计划任务 `ActionsRunnerAutoStart`: 创建 2026-12-02 17:13:56，`State=Running`，
  LastRun 2026-12-03 08:57:01，LastResult `267009`（`0x41301` = 任务正在运行，非错误码），
  动作 `wscript.exe //B "D:\actions-runner\run-hidden.vbs"`（隐藏窗口，脚本内 30s 延迟）；
  ③ 当日 listener 日志 `_diag/Runner_20261203-005709-utc.log`: `01:00:23Z Listening for Jobs`，
  `01:23:40Z` 会话过期自动重建（正常自愈）；进程 `D:\actions-runner\bin\Runner.Listener.exe` 在场。
  仓库变量三件齐全（`HW_RUNNER_READY=true` / `HW_VERIFY_PROJECT` / `HW_MACHINE_JSON`）。
  **边界（如实分层）**: `online` 只证明能派活，不等于链路复验——`hw-smoke.yml` 仅
  `workflow_dispatch`；上一次真机 job 仍是 11-18 run `44230680308`（worker 日志
  `Job result after all job steps finish: Succeeded`），此后无 dispatch 记录。
  复验需插 ST-Link + adc-oled 板，并在采集窗内把 PA5 旋过 3V。
  **复测**: `gh api repos/xujiujiu0628/embedded-toolkit/actions/runners --jq '.runners[]|[.name,.status,.busy]'`；
  `Get-ScheduledTaskInfo -TaskName ActionsRunnerAutoStart`。

- **F-265 (fix, 采集): stderr 泵 EOF 腾位逐出队头 — 就绪行丢失（F-260 症状同形，确定性复现）**（本条即记账 commit）:
  **发现**: 复核 F-260（12-02 coverage-gate 单次 `test_pump_drains_without_blocking_writer`
  15s 超时）时用真子进程（40001 行）确定性复现：消费者缺席 → 子进程写满队列后
  退出 → 泵收尾 `q.get_nowait()` 逐出**队头**（正是 `Listening on port 3333`），
  排空后 `has_ready=False`。旧注释「收尾路径, 无早期行风险」不成立。
  **影响**: `wait_server_ready` 在「进程吐完就绪行后立即退出」形态下只能等满 timeout
  返回 False；真 OpenOCD 常驻时不触发，故长期潜伏。
  **修复**: EOF 腾位改为丢「最新」（`q.queue.pop()`，持 `q.mutex`），
  与 F-166「丢最新」逐出策略同口径；队头就绪行保留。
  **验证**: 新增 `test_eof_keeps_ready_line_when_consumer_absent`（红→绿：
  修复前确定性失败，修复后通过）；`tests/test_openocd_startup_wait.py` 12 passed；
  全量 2362 passed / 4 skipped / 528 subtests。
  **F-260 关系（如实分层）**: 症状同形（ready 15s 超时）但**未证明**
  12-02 那次即走此路径（CI 单次、无现场）；F-260 保持观察，不据此改阈值，
  本条按独立缺陷修复。

- **F-266 (docs+test, 卫生): 已知限制状态对齐 + 路径脱敏机检加通用兜底与注入缝**（本条即记账 commit）:
  **漂移**: README「已知限制」仍挂着三条已闭合项——F-232（锁面收口）、
  F-233（`rm_lookup --pins ""`）、GAP-F-20（共享向量命名，F-225 已收口）。
  该区自称"已闭合项不留本区"，实况自相矛盾，会把已修的问题读成现存限制。
  **处置**: 三条整段移除（处置史在各条目，信息零丢失）；`OPENSOURCE_READY.md`
  顶部把"2026-09-01 历史快照"写进标题行，并按 `gh api repos/xujiujiu0628/
  embedded-toolkit` 实测补记 2026-12-07 复查：`has_discussions=false`、
  `security_and_analysis` 无 private vulnerability reporting 条目——两项是
  GitHub 网页端设置，代码 PR 无法代劳。
  **机检加固**: `tests/test_source_hygiene_paths.py` 原模式只钉旧工作区根
  字面量与纯数字用户名，换台机器/换块盘即漏网。新增两条**形态兜底**：① 任意
  盘符 + `Users` / `Documents and Settings` 目录（要求前后都是单分隔符——
  源码里转义后的双分隔符叙述不误红）；② POSIX `/home/<name>/` 与
  `/Users/<name>/`，`runner`（GitHub Actions 固定用户名）显式放行。私有仓库名
  没有可推导形态，硬编码真值等于把敏感词公开，故只提供注入缝
  `ETK_EXTRA_PRIVATE_PATTERNS`（分号分隔正则串）：未设=空表、默认行为不变，
  非法正则立刻抛 `ValueError` 并点名变量，不静默忽略。
  **复审修复（2026-12-07）**: 删 WB-05 条目时误把同段两条**仍开放**的
  限制一并删掉（UART 补丁发布门禁脆弱性、贡献者两坑）；已原样恢复。
  接线钉改为子进程重导入后检查 `FORBIDDEN`（原实现只比长度，自证）；
  注释里写明 `.py` 中「被转义的双分隔符字面量」是继承自模式 1 的已知盲区。
  **顺带**: F-1 条目的 personal-dir 叙述字面量改为 `<sep>` 占位（原文以 git
  历史为锚，F-261 同口径）；否则新兜底会命中账目段自己的描述。
  **测试**: `python -m unittest tests.test_source_hygiene_paths
  tests.test_failure_hints` → 16/16 OK。

- **F-267 (ci+pack, 打包): 可选依赖收口 + 安装形态跨平台冒烟 job**（本条即记账 commit）:
  **缺口**: `pyproject.toml` 只有硬依赖 `pyserial`; MCP SDK 一直只在
  `requirements-mcp.txt` 里, `pip install -e ".[mcp]"` 不可用。Console 入口与
  py-modules 清单虽有静态钉 (F-236), 但"装完之后真的能跑"没有任何机检——
  源码树 `python scripts/xxx.py` 全绿掩盖了安装形态的漏件。
  **处置**: ① `[project.optional-dependencies]` 新增 `mcp`（与
  `requirements-mcp.txt` 逐条同步, 新钉双向比对）与 `dev`（ruff/coverage）;
  ② `ci.yml` 新增 `package-smoke` job（ubuntu + windows, py3.12）：
  `pip install -e ".[mcp]"` → 8 个 `etk-* --help` 逐条跑 → `import mcp_server`
  并断言 `main` 可调用; ③ 清掉 `coverage-gate` 两条多余的
  `--omit="*/legacy/*"`（`scripts/legacy/` 已无受跟踪 .py, 参数是死配置）。
  **本地实证（2026-12-07）**: 临时 venv `pip install -e ".[mcp]"` rc=0；
  8 个入口 `--help` 全 rc=0；`import mcp_server` → `callable(main)=True`。
  **测试**: `python -m unittest tests.test_pyproject_manifest` → 5/5 OK
  （新增 `OptionalDependencyManifestTests` 两条）。

- **F-268 (fix+test, CLI): 22 个入口统一在 argparse 之前切 UTF-8 —— Windows 控制台 help 乱码/UnicodeEncodeError 收口**（本条即记账 commit）:
  **现象（实测）**: PowerShell 里 `python scripts/serial_mux.py --help`，中文
  描述整段乱码；同类入口在 cp936 控制台打印中文 help 会 UnicodeEncodeError
  rc=1。此前 verify/release/gcc_build 各自写了一份 `sys.stdout.reconfigure`
  咒语，其余 22 个 `main()` 没有——逐脚本各写一份必然漂移。
  **处置**: 所有含模块级 `main()` 的脚本统一在 `argparse` 之前调用
  `wb_common.force_utf8_streams()`（F-157 收编版，本次补 `errors="replace"`：
  终端编不出的字符降级为替代符，不让一个字符把整段诊断输出变成 traceback）。
  新增静态钉 `tests/test_cli_utf8.py`：AST 扫每个 `main()`，既查"有没有调"，
  也查"调用行号早于 parse_args"。
  **实证（2026-12-07）**: 修复前 `serial_mux --help` 在 PowerShell 下乱码；
  修复后同一命令在 PowerShell 与 Git Bash 下中文均正常。未设
  `PYTHONIOENCODING` 的条件下 22 个入口逐个 `--help` rc=0（`mcp_server` 因
  本机 mcp 2.x 按 F-256 设计拒绝启动，与本次无关）。
  **CRLF 项**: 复核后无改动——hooks 行为测试本就以 `newline="\n"` 写夹具并
  显式 `core.autocrlf=false`，不受 Windows 全局 autocrlf 影响。
  **测试**: `python -m unittest tests.test_cli_utf8` → 3/3 OK。

- **F-269 (refactor, tests): 62 个工单编号测试文件按被测模块归并成 39 个模块测试文件**（本条即记账 commit）:
  **动机**: tests/ 里 `test_f237_*`～`test_f246_*` 共 62 个文件按"哪张工单"
  而不是"测哪个模块"组织，找某模块的测试要翻工单号；同模块的补测散落在
  3~6 个文件里。
  **做法**: 单模块文件整文件并入 `<模块>.py`；跨模块的 8 个文件按测试类
  拆分到各自模块（类所需的模块级 helper 随类走）。合并脚本按 AST 取顶层
  语句，重名（`_FakeProc` / `_cfg` / `ROOT` 等 13 组）用 token 级改名解决，
  源文件 docstring 转注释保留出处。
  **守恒证据**: 合并前后用 AST 逐类计数——HEAD 2320 个 `test*` 方法，合并后
  2323（= 2320 + 本次新增 `test_cli_utf8` 3 条），零丢失；全量
  `unittest discover` 2379 例 OK（skipped=4）。ruff 与
  `coverage_lint --strict` 全绿；`test_stub_ratchet` 快照零变动（62 个源
  文件本来就没有全局打桩条目）。
  **文件面**: tests/ 184 → 144 个 .py。目标文件按模块命名（如
  `test_openocd_gdb.py`、`test_serial_mux.py`、`test_verify.py`），合并来源
  在文件内以 `# ── merged from tests/<原名> ──` 标注。
  **自查修复**: 首轮合并把 `test_hw_lease.CrashRecoveryTests` 误判为启动引导
  （该类体内含 `sys.path.insert` 的子进程片段）而漏并；AST 计数对账发现后
  收窄判定（仅模块级语句才算引导）并单独重跑，测试数守恒。

- **F-270 (fix+test, 数据面): feedback_db 跨进程锁 — WB-05 N-1 收口（并发落账零丢失）**（本条即记账 commit）:
  **缺陷**: `log_event` 的"事件 ID 查重 → 事件文件落盘 → 主索引读改写"
  三步无锁。`atomic_write_json` 只防撕裂、不防丢更新：两个进程各自 load 旧
  索引、各自 append，后写覆盖先写；同秒 ID 查重两侧都判"未占用"，事件文件
  互相覆盖而索引指向幸存那条。`update_calibration` 同为无锁读改写。
  **修法**: 复用 `wb_common.file_lock`（F-232 已收口的 fcntl/msvcrt 字节锁 +
  30s 超时，不降级），`log_event` 三步收进同一临界区；`update_calibration`
  用独立哨兵；锁序恒为 feedback_db → calibration，不成环。事件详情文件改走
  `atomic_write_json`；该函数补 `flush` + `fsync` 再 `os.replace`（replace
  原子但不等数据落盘）。
  **测试**: 新增 `ConcurrentLogEventTests` —— 6 线程 × 3 事件与 8 进程 × 2
  事件两条真跑钉，断言 total_events / 索引条数 / 唯一 ID / 事件文件数四方
  相等。
  **RED 实证（2026-12-07）**: 把 `feedback_db.file_lock` 换成
  `contextlib.nullcontext`（模拟修复前无锁）后线程用例立刻失败
  （`PermissionError: 另一个程序正在使用此文件`）—— 说明钉确实咬得住并发
  丢更新，而不是恒绿摆设；恢复锁后 33/33 OK。
  **复审修复（2026-12-07）**: ① 加锁前不再调用会 `sys.exit` 的
  `_feedback_dir()`——改为 `_project_feedback_dir()` 返回 None 时退化为
  不加锁（真正的落盘路径仍会给出同样的报错），修掉「陌生人 clone 下
  纯逻辑单测被 exit 1 打死、CI 五个 job 全红」的回归；新增回归钉
  `CalibrationWithoutProjectRootTests`。② 删除 `return eid` 后的重复死代码。
  ③ 模块 docstring 的「无锁、单会话假设」说明同步改写。
  **顺带**: `test_d1_valid_outcomes_still_has_no_calibration_weight` 原来取函数后 1200 字符做断言窗，加锁缩进后窗口不够；改为切到下一个顶层 `def`（钉意不变，判定面反而更严）。

- **F-271 (docs+test, 跨平台): Linux 真机模板 + pin-mapping 交叉校验；GAP-F-21 补数裁定**（本条即记账 commit）:
  **F-031**: 新增 `docs/linux-hardware.md` —— udev 规则（ST-Link / CMSIS-DAP /
  CH340 / FTDI / ESP32 USB-JTAG）、OpenOCD 连通性、RTT 与 ESP32 采集、
  hw-smoke Linux runner 接入说明；README 已知限制条目加指针。文档明确写
  **模板、非验收记录**，避免把"操作说明"读成"已在 Linux 验过"。
  **F-032**: `serial_mux --help` 增加平台限制 epilog（PTY 层依赖 socat、
  仅 Linux/macOS；Windows 返回 `socat_missing`；verify 可直连串口不经 mux）。
  Windows 侧原有 `socat_missing` 可行动报错保持不变。
  **GAP-F-21 裁定（2026-12-07）**: 任务书设想的"从 stm32f103xg.h / 参考手册
  寄存器定义提取引脚复用表"不成立——CMSIS 头只有寄存器定义、无引脚复用表；
  本机无 DS5319；st.com 对 curl 返回 567、对 WebFetch 返回 503。按仓规
  "无出处不入册"，数据维持 CAN 四行，不按记忆硬造；数据档
  `_meta.completion_gap` 写明补数三步（逐行页码引文 → QUOTE_LEDGER
  行数+指纹 → 交叉校验）。
  新增 `tests/test_pin_mapping_crosscheck.py` 把"已入册行必须自洽"钉死：
  外设存在性（对 ref.json peripherals）、LQFP48 封装边界、关系表信号一致
  （有 `_relationships.pins` 的外设逐行比对，CAN 无关系表只做前两条）、
  gen-maps `tim_ch_pins` 与 ref 关系表 TIM2-4 十二对逐脚互证。补数落地时
  这些检查自动生效。
  **复审修复（2026-12-07）**: 交叉校验里 `checked` 的恒真断言改为
  `assertEqual(checked, 0)`（钉住「当前只有 CAN」的现状，补数后必须同步改），
  否则该检查会永远静默通过。
  **测试**: `python -m unittest tests.test_pin_mapping
  tests.test_pin_mapping_crosscheck` → 24/24 OK。

- **F-272 (fix+test, verify): 预检/门禁早退统一走 `_output` —— `--json` 不再零字节、`--junit-xml` 必落盘**（H-2）:
  `_prepare_context`（无工程根/配置非法/ESP 混配/legacy 空断言/版本不足）、`_run_pipeline`（期望清单非法/物理清单 blocked）、`_run_flash_step`/`_run_capture_step`（设备锁占用/HIL 门禁拒绝）共 10 处直接 `print(stderr)+sys.exit`，绕过唯一出口，`--json` 下 stdout 0 字节、JUnit 不落盘。改抛 `PreflightError(SystemExit)`（保留退出码与既有 `assertRaises(SystemExit)` 预期），`main()` 先于 `SystemExit` 捕获并走 `_output`。退出码不变（1=预检/2=锁或 HIL）。新增 `tests/test_verify_preflight_envelope.py`（4 条子进程端到端 + 3 条单测）。连带订正 `test_esp_config_failfast` 里"stdout 必空"的旧契约断言（那正是本单要消灭的缺陷）。
- **F-273 (fix+test, expectations): `patterns` 非法正则 + `record` 并存不再抛未捕获异常**（H-3）:
  `item_rule_errors` 已在 E5 记非法正则，`record` 分支又直接 `re.compile(pats[0])` 取命名组 → `re.PatternError` 崩掉 lint。改为编译失败跳过命名组比对（只留 E5）。新增 `tests/test_expectations_rule_errors.py`。
- **F-274 (fix+test, CLI): `mcp_server`/`fault_lint`/`physical_checklist`/`mutation` 补 `-I` 自引导**（H-4）:
  `python -I <script> --help` 报 `ModuleNotFoundError: wb_common`。补 `_SCRIPTS_DIR` 自引导（F-236 同款）。新增 `tests/test_pyproject_manifest.IsolatedModeSmokeTests` 扫全部 CLI 入口。
- **F-275 (fix+test, release): G3 回滚恢复覆盖前的旧记录；foreign 判定改精确路径**（M-1）:
  旧 `_rollback()` 无条件 `os.remove(rec_p)`，覆盖历史记录后回滚会连带删旧账。改为写前缓存旧字节、回滚恢复。foreign 过滤原用 `endswith` 后缀匹配，会让 `backup/.workbench/releases/<tag>.json` 误判为预期内；改为 `_porcelain_path()` 解析真实路径精确比对。新增 `tests/test_release_rollback.py`。
- **F-276 (fix+test, physical_gate): `physical_gate_failed` 触发失败现场落盘；workspace 兜底 + 隐藏子进程**（M-2）:
  `verify.py` 仅对 `fail/timing_fail` 存现场，`physical_gate_failed` 的 failure_context 分支成半死路径 → 并入判定。`physical_gate.step_physical_gate` 的 `workspace=None` 先兜底 `os.getcwd()`（原 `os.path.join(None,…)` 抛 TypeError）；`Popen` 补 `**hidden_subprocess_kwargs()`。新增物理门控兜底/静态钉用例。
- **F-277 (fix+test, hooks+lint): hooks 只拦新增代码行；fault_lint R4 整词匹配**（M-3）:
  `block-malloc.sh` 对整段 diff grep，删除 `malloc`/注释提到都误拦 → 改为只看 `^+` 新增行并排除注释；`block-hal-delay` 注释过滤覆盖缩进注释。`fault_lint` 通信模块正则无词界，`scan.c` 的 `can` 误报 R4 → 加分隔符锚定。新增 hooks 删除/注释放行与 fault_lint `scan.c` 阴性用例。
- **F-278 (fix+test, tests): 清零 pytest 线程未捕获异常告警**（M-4）:
  `test_serial_control_lines._FakeServerSock` 缺 `accept()`，`_accept_loop` 抛 `AttributeError`。补 `accept()` 抛 `OSError` 让循环体面退出；全量 pytest 归零告警。
- **F-279 (refactor, 清理): 收编重复实现 / 删死代码 / 删多余 reconfigure / esp 边界结构化**（M-5）:
  `sha256_file_or_none` 收编 verify 与 esp_runtime 双份实现；删 `verify` 里 build_has_errors 不可达分支；`handoff_guard` 去重复 `_git` 调用、`release_audit` 去未用变量；删 release/fault_lint/physical_checklist 里多余的手写 `reconfigure`；`esp_runtime` 的 `build_timeout`/`flash.timeout` 非法值改返回结构化 error、`run_idf` 缺 powershell 时返回结构化错误而非裸 `FileNotFoundError`。新增对应单测。
- **F-280 (docs, 测试卫生): 归并文件重复注记清理**（L-1）:
  F-269 归并后，新目标文件顶部模块 docstring 与首个 `# ── merged from … ──` 段内容重复。按"注释块 == 模块 docstring"判定自动清理 21 个文件里的重复块（代码零变更）。本地 ignored 产物（build/ 等）按仓库"build 产物不清理"约定保留，未动。
- **F-281 (docs+ci, 打包): `pip install .` 定位收窄为"仅支持 `pip install -e .`"**（H-1，维护者选路线 B）:
  `pip install .` 装成独立 wheel 后 `TOOLKIT_ROOT` 指向 `site-packages/Lib`，`data/`、`machine.example.json`、入口子进程全失效（已实测 rc=1）。按路线 B：README 删掉 `pip install .` 用法并加显式说明、已知限制加一条；CI `package-smoke` 增真实命令冒烟（`etk-rm-lookup --list`、`etk-gen-periph …`）；新增 README 契约钉禁止再宣传非可编辑安装。真要支持独立安装须走路线 A（数据随包 + `python -m` 子进程，F-168 暂缓）。
## 0.12 — 2026-12-02（物理检查清单闸 · 故障路径静态闸与故障注入模板 · hw-smoke 真机 CI 首跑全绿 · RTT 静默显式化 · Renode I2C 从机 spike · MCP SDK 版本闸）

> 封袋定义: 自 v0.11 标签（commit 16e3c0b, 2026-11-02）之后落入本账本的
> 全部账归入 0.12——F-247~F-259 共 13 笔 / 40 个 commit。账目物理位置说明
> （F-092 单堆制 + 封袋不搬账=零删承诺）: 本节即 0.11 封袋时新开的
> Unreleased 段原样归入，未搬位未删行。核对以 git 锚点为准、勿以本文件
> 行位置为准（0.11/0.10/0.9 封袋注记先例同式）。
> 锚点口径: v0.11 tag 对象 19d8bdc，peel 16e3c0b（封袋 commit, 2026-11-02）。
> 锚值经 git rev-parse / git ls-remote 对远端亲取，不抄记忆。
> 证据口径: 本轮**新增真机门禁**（不是纯内部质量批次）——F-250 物理清单闸
> 首验在 mpu6050-oled：11-17 未确认被拦（564ms exit 1，构建未启动）→ 人工
> 核对 11 条 → `--attest` → 全链 PASS；11-18 换电池后 **21/21 PASS、
> evidence=hardware_validated**（工程仓 tag v0.11 @ `66e0034`，版本线与工具库
> 独立；记录 `.workbench/releases/v0.11.json`）。F-249 的 FR-ALERT-01 在本地
> （11-17）与 hw-smoke CI（run `44230680308`，11-18 exit 0）两侧真机确认。
> 未验证（如实分层）: F-255 的两工程真机（只经 host 替身与静态闸）——F-254 已于
> 11-18 真机 A/B 验证，见该条；
> Renode 时钟拉伸不可测；F-253 的 RTT 环指针自动修复未做。

- **F-247 (ci, 补账): hw-smoke 真机 runner 启用两笔 — machine.json 注入 + 自托管 runner 改用本机 Python**:
  **① 注入步骤**（`3371aef`）: 新增 Provision 步骤，由仓库变量
  `HW_MACHINE_JSON` 指向本机源文件复制进 `GITHUB_WORKSPACE`；未设置即
  `Write-Error` + exit 1（不让 doctor 拿占位值静默失败）。同时修潜伏缺陷：
  verify 步骤条件读 `vars.HW_VERIFY_PROJECT`、命令却读
  `$env:HW_VERIFY_PROJECT`——仓库变量不会自动进环境，旧版恒为空、verify
  落回 checkout 根、判据错位（workflow 从未跑过，故一直未暴露）。
  **② 本机 Python**（`3dd8452`）: 自托管 runner 上 `actions/setup-python`
  取版本时 Node 报 `unable to verify the first certificate`（不认本机
  MITM CA），改为直接使用本机 Python 并断言 >=3.10；工具链版本核对仍由
  machine.json + `doctor --strict` 负责。
  **实测**: run 41474633453 注入与 doctor 通过，verify 落到
  `hw-projects/stm32f103-adc-oled`，因 `FR-ALERT-01`（>3V 物理输入未接）
  exit 1。两笔此前只存在于 git 历史、未入账，本条补记（F-234 教训：
  状态类事实以 CHANGELOG 为准，漏记即断链）。
- **F-248 (fix+docs): 自审收口 — hw-smoke 公开日志本机路径脱敏 + 证据步骤归因 + README 结构节校正**（`7e1ec93`）:
  **① 路径脱敏**: Provision 步骤的仓库变量改走 `env:` 映射，脚本内不再
  内联 `${{ vars.* }}`——Actions 回显的是展开后的整段脚本，实测 run
  41474633453 的公开 Job Log 写入了 `D:\...\machine.json`（与
  SENSITIVE_FINDINGS F-2 的工作区根脱敏纪律冲突）；日志输出只留 basename。
  **② 归因订正**: 证据步骤的 `else` 分支原一律打印「HW_VERIFY_PROJECT 未
  设置」，注入/doctor 失败同样命中（2026-11-02 15:42 实测变量已设置却仍
  如此归因）；现区分「变量未设置」与「已配置但前置步骤失败」。
  **③ README 结构节**: 补 `examples/`、`docs/`、`spikes/`、`.github/`、
  `pyproject.toml`、`requirements.txt`、`machine.example.json`；`legacy/`
  描述由「空目录」更正为「仅存说明文件」；`scripts/` 例数改为实测 47。
  **验证**: 全套回归全绿（`OK (skipped=4)`）、`ruff check scripts tests`
  零告；`tests/test_workflows_valid.py` 与 `test_version_single_source.py`
  单跑通过。

- **F-249 (ci, decision): FR-ALERT-01 处置定为「人工值守 + 30s 采集窗」— 不改为 xfail，也不固定接 3V3**（`16b5c59`）:
  **背景**: run 41474633453 的唯一红项是 FR-ALERT-01（契约要求采样 >3.0V 时
  打印 `ALERT HIGH mv=<n>`，固件按 `mv > 3000U` 触发）；捕获窗内 16 行采样
  最高 2849mV，未越阈值。同一运行其余 4 条全 pass、`post_reset: ok`、
  `evidence: hardware_validated`——链路本身通，只缺物理输入。
  **决策**（维护者 2026-11-04 选定 B）: workflow_dispatch 由人工值守触发，
  采集窗内把 PA5 电位器旋过 3V。理由: 保留原契约语义（可变输入 + 超压告警），
  不把用例降级为固定 3V3；不改 xfail——四态模型下 XPASS 判红，手动旋过反而红。
  **落地**: hw-smoke.yml 的 verify 步骤显式 `--timeout 30`（缺省 10s 对人工
  操作太紧）并在步骤开头打印操作提示；固件、expectations 契约与工程
  config.json 零改动。
  **残余风险**: 无人值守 dispatch 仍会红——这是 B 的已知代价，靠流程约束而非
  代码兜底；若日后改为定期自动跑，需重新处置（改台架接线或换用例）。
  **实测（2026-11-17 20:22，本地真机）**: 按 B 的口径手工值守跑通——
  `verify.py --project .../stm32f103-adc-oled --timeout 30`，采集窗内把 PA5 电位器
  旋过 3V，**Verdict PASS 5/5，FR-ALERT-01 通过**。原文证据：
  `ADC raw=4062 mv=3273 (3.27 V)` / `ALERT HIGH mv=3273`、
  `ADC raw=4079 mv=3287` / `ALERT HIGH mv=3287`。
  说明契约与固件都对，此前唯一的红确实是缺物理输入。
  **2026-11-18 CI dispatch 实跑（run `44210548997`）**: runner 重新注册（agentId 22,
  `desk-<uid>` online）+ 仓库变量迁到 `<d-claude-root>\...` 后，hw-smoke 首次
  从 checkout 一路跑到 verify：`doctor --strict` / Provision machine.json /
  `fault_lint --strict` 全绿。**唯一红项仍是 FR-ALERT-01**：
  `pattern 未命中: 'ALERT HIGH mv=(\d+)'`，采集窗内无人值守旋 PA5 —— 与 B 的
  残余风险逐字吻合。此前两次 dispatch 分别卡在 GitHub checkout 网络抖动
  （`Recv failure` / `curl 52`）与探针未插（doctor SWD `open failed`）；这两条是
  环境问题，不是 workflow 缺陷。**结论：CI 链路已通；红=物理输入缺，不是代码。**
  **仍未做**（当时口径，已被上段取代）: hw-smoke 的 CI 运行（自托管 runner 当前离线），本结论只覆盖本地手工值守。
  **最终 CI 全绿（2026-11-18，run `44230680308`）**: 人工值守把 PA5 停过 3V 后重跑 dispatch，hw-smoke **exit 0** —— checkout/Python/Provision/`doctor --strict`/verify(5/5, FR-ALERT-01 pass)/evidence export 全过，判定原文 `"status": "ok"`、`"evidence": "hardware_validated"`。F-249 的决策 B 至此在本地与 CI 两侧都得到真机确认。

- **F-250 (feat, 物理层): verify.py Step 0 物理检查清单闸 — 接线未核对不进烧录**（`d81479a`）:
  **背景**: 物理故障最难排除、也最容易先入为主——2026-08-26/27 两次把「用户
  自己拔的线」写成「克隆 ST-Link 间歇失联」（第二次还是抄了自己旧记忆的结论）。
  此前「接线核过了」没有任何机械检查，全靠自觉。
  **判据**: 清单 `<工程>/.workbench/physical-checklist.json`（工程资产，条目
  带 `why`/`source`）+ 确认记录 `.workbench/state/physical-attest.json`（运行时
  状态，`state/` 已忽略）。三种失效在 build 之前拦（exit 1）: 没确认过 / 清单
  内容哈希变了 / 超 TTL（默认 12h）。哈希按规范化 JSON 算——改缩进不作废，
  改条目作废。
  **放行口**: 未配置清单的工程 skipped + 原因（不打断存量工程与 CI）；
  `--skip-physical` 记 `skipped_by_flag`（跳过不静默）；sim 后端不适用；闸自身
  异常降级 skipped + 原因（闸坏掉不该拖死流水线，但必须留痕）。
  **首例**: stm32f103-mpu6050-oled 11 条（6 通用 + 5 专属），引脚事实取自
  `User/MyI2C.c:16-19`、`User/key/key.c:31-32`、`User/adc_brt.c:6`、
  `User/ir/ir_rx.c:4` 与 `docs/FSD.md`，不凭记忆填。
  **验证**: 新增 `tests/test_physical_checklist.py` 15 例；全量 2289 passed /
  2 failed，两红为 `test_f244_mcp.py` 的环境问题（本机新版 mcp SDK 的
  `Server` 无 `list_tools`），已在干净 HEAD worktree 复现同样两红、非本次引入；
  `test_esp_config_failfast` 两条 golden 随新增 `steps.physical_checklist`
  更新（reason 用正斜杠，避免平台分隔符焊进金面）。真机实跑: 未确认状态
  0.46s 内 exit 1，构建未启动。
  **当时未做（板不在身边）**: 真机端到端未跑。复测: 先被拦一次 →
  `physical_checklist.py --attest --note "..."` → verify 全链 PASS（沿用
  v0.10 的 13/13 基线）。
  **实测（2026-11-17 20:12，板到位后首验）**: 未确认状态 `verify` 564ms `exit 1`、
  构建未启动（`.workbench/build/` 无当日产物）；人工逐条核对 11 条后 `--attest`，
  重跑通过 Step 0（`[0] Physical: OK  attested 20:12:29 by user  items=11`），
  同会话第二次未再问。全链 build/flash/capture 全绿（capture 476 行 RTT），
  期望 **14 PASS / 3 MISSING**——缺的三条全是遥控器项（FR-IR-02/03/04），
  原因=**遥控器无电未验证**，非固件缺陷（FR-IR-01 `[IR] init pin=PB12` 通过，
  接收电路本身正常）。
  **物理输入的可引用证据**（`.workbench/build/last_failure.json` 内 44030 字符捕获）:
  `[KEY] SHORT state=1`×5、`[KEY] LONG state=4`×1、
  `[CAL] done gx=-6.37 gy=-0.20 gz=-0.56`×1、`[STATE=3 last=`×15。
  **复测（换电池后）**: `verify.py --project ... --timeout 40`，窗口内按
  MODE→旋转→硬降，期望 17/17。

- **F-251 (feat, 故障路径): 静态闸 R1-R3 + R4 告警 + 故障注入模板 — 「不写错误恢复」在 CI 里红**（`37726d5`）:
  **背景**: 我只写 happy path。初始化写得顺，掉电、从机不应答、总线被钳死、
  超时回退、错误上报很弱，通常由真机先撞出来。这一层此前没有任何机械检查。
  **静态闸** `scripts/fault_lint.py`（退出码 1 可直接当门禁）:
  R1 对外总线调用返回值被丢弃（I2C/SPI/UART/CAN；取值函数、赋值右值、函数定义
  都不算）；R2 无界忙等（条件含调用/寄存器 + 循环体空转 + 无 tick/CNT 判据）；
  R3 ISR 内阻塞（HAL_Delay / while(1) / HAL_MAX_DELAY）；R4 告警——有通信模块
  却没有故障注入用例，`--strict` 升级为 error。压制写
  `fault-lint:ignore R<n> — 理由`，**理由为空按违规计数**（闸自己的防腐）。
  **模板** `templates/fault_injection/`: HAL 形状的故障垫片 + 五条用例
  （NACK / SCL 钳低 / 时基冻结 / 数据 0xFF / 正常路径）。时基冻结那条专门钉
  「超时只依赖 tick」：时基不动时再大的 timeout 也不会超时。
  **校准（11 个真工程实测）**: 首轮误报三种——Tetris_HardDrop 的搜索循环、
  WCH vendor 时钟轮询（envmon 33 条里 28 条在 Peripheral/src 与 Debug/）、
  Fault_Puts 的故障上下文轮询；逐条修掉后 8/11 工程零 error，剩余 9 条均为真洞
  （ch32v307-examples 7 条 USART/ADC 空转、rtc 1 条、mpu6050 的 HAL_SPI_Init
  返回值被丢弃）。
  **模板自检（host，无需板子）**: MSYS2 gcc 16.1.0 下好实现 GREEN 5/5；
  `-DDEMO_NO_ERROR_HANDLING` 的 happy-only 版本 RED 4 failure(s)，且正常路径
  仍 PASS——证明用例不是"全红"。
  **验证**: 新增 `tests/test_fault_lint.py` 17 例；`ruff check scripts tests`
  零告；pyproject py-modules 同步。
  **未做**: 未接进任何 workflow。接上会让现有工程立刻红（R4 + 上述 9 条），
  接不接、接在哪个工程属维护者决定；CI 片段写在模板 README。

  **推广（同日）**: 其余 8 个 verify 驱动工程的清单落地 —— ch32v307-envmon 11 条
  （引脚事实取自 `User/pin_map.h:6-27`）、hello 7、rtc 8（含本板 LSE 不起振走
  LSI）、selftest 8（IWDG 关不掉）、esp32-hello 8、esp32s3-hello 8、
  stm32f103-adc-oled 9（含 FR-ALERT-01 必须把电位器旋过 3.0V 的物理前提）、
  button-toggle 8；各工程仓分别提交（`8a70b6a`/`eb07621`/`6f5dc08`/`8abb8e6`/
  `c14ab5f`/`b7997f5`/`2b06a40`/`3e36897`）。verify 实跑：esp32-hello 与
  ch32v307-envmon 均在第 0 步被拦（约 0.5s，未构建）。
  **墓碑（2026-12-03）**: 两工程仓署名规范化（全历史重写为 xujiujiu0628）后，
  `c14ab5f` → `988e542`（esp32-hello）、`3e36897` → `203734d`（button-toggle），
  旧 SHA 已不可解析；tree 逐枚相同、内容零差异。其余六个工程仓未动。

- **F-252 (ci): hw-smoke 接入故障路径静态闸 — 烧板之前先过 R1-R3**（`7f03c47`）:
  **落点**: `.github/workflows/hw-smoke.yml` 在 doctor 之后、真机 verify 之前插入
  `python scripts/fault_lint.py --project "$env:HW_VERIFY_PROJECT"`，只在仓库
  变量指定了真机工程时执行。
  **判据取舍**: 暂不带 `--strict` —— 当前冒烟工程 adc-oled 是 0 error / 1 warn
  （R4：还没有故障注入用例），本地实跑 rc=0；带 `--strict` 是 rc=1，等该工程
  补上 `fault_shim_` 用例后再升级为错误。
  **纪律**: 只输出工程内相对路径，不把本机绝对路径写进公开 Job Log（F-248 同款）。
  **风险与预期**: 若 HW_VERIFY_PROJECT 指向的工程有 R1-R3 缺陷（例：mpu6050 的
  `HAL_SPI_Init` 返回值被丢弃，实测 rc=1），CI 会在烧板前红 —— 这是本闸的本意，
  不是误报。
  **验证**: `tests/test_workflows_valid.py` 3 例通过；本地对 adc-oled 实跑 rc=0、
  对 mpu6050 实跑 rc=1。

- **F-253 (fix, 采集): RTT 静默显式报出 + 轮询 100→10ms — 「4 行也算 ok」的误判收口**（`a5cbdb9`）:
  **背景**: 2026-11-17 真机排障，采集长期只回启动 4 行却报 `status=ok`，我据此
  判定"固件卡死"并查了一轮 —— 真实原因在固件侧（点阵自检 64 颗 LED 全亮把供电/
  调试链路拉垮，见 mpu6050-oled 工程 `9b7c27f`），但**工具把静默当正常**才是让
  误判成立的那一环。
  **改动**: ① 窗口结束前静默 ≥2s 且有数据 → `steps.capture` 带 `stall_sec` +
  `warning`，verify 人读输出直接打 `>>>` 行；② `rtt polling_interval` 100→10ms，
  降低目标侧在两次轮询之间写满 512B 上行环的概率；③ `_stall_seconds()` 抽成纯函数，
  新增 6 例单测（含阈值边界 + 轮询上限钉）。
  **判据链留档**（这条比改动本身值钱）: `g_millis`/`s_last_rtt_tick` 在走 ⇒ 固件没死；
  RTT 控制块 `RdOff(93) > WrOff(89)` ⇒ 环指针死锁、写入被整条跳过；关掉 RTT、
  轮询 10/100ms 结果一致 ⇒ 与采集侧无关；`resume` 后 1.0s 链路通 / 1.5s 失联，
  拔点阵 VCC 后 1.5/3/6s 全通 ⇒ 根因是供电负载。**环指针死锁是后果，不是原因。**
  **未做**: 自动修复环指针（需跨进程写目标内存，且根因在固件侧）。

- **F-254 (feat, 故障路径): adc-oled 的 ADC 超时不再当有效值 + `--strict` 收口**（`fb4b719`）:
  **发现**: 做 F-252 的 R4 收口时看到 `BSP_ADC_ReadRaw()` 调 `HAL_ADC_PollForConversion`
  后**不看返回值**，直接返回 `HAL_ADC_GetValue()` —— 转换超时时读的是上次的陈旧值，
  上层拿它算电压、还可能误触发 FR-ALERT-01。R1 规则此前把 ADC 排除在"对外总线"
  之外（那是对的），所以这条洞只能靠故障用例发现。
  **工程侧**（`4d9368f`）: 新增 `BSP_ADC_ReadRawChecked()`（超时返回 -1、不写出结果、
  Stop 释放），旧接口保留为兼容壳；main 改为保留上次数值 + 1s 一条
  `[ADC] timeout, hold last`；新增 `tests/test_fault_adc.c` + `tests/stub/`
  最小 HAL 替身（`fault_shim_adc_timeout/value/polls/stops`），9 例断言。
  **工具侧**: `.github/workflows/hw-smoke.yml` 的 fault_lint 步骤升级 `--strict`
  —— 本机对 adc-oled 实测 `0 error / 0 warn`、`--strict` rc=0。
  **验证**: host 用例 9/9；`make` 0 warning；`tests/test_workflows_valid.py` 3 例通过。
  **真机 A/B（2026-11-18，回填）**: 用临时副本注入强制超时（`inject_ok_count>=5` 后
  `return -1`），同一注入固件只换 `main.c` 做 A/B —— **改动前**: `[ADC] timeout, hold last`
  与 `ADC raw=3450 mv=2780 (2.78 V)` 交替出现，陈旧值满足 `FR-ADC-02`；**改动后**: 仅
  `timeout` 行，零条 `ADC raw=`、零条 `ALERT HIGH`。收尾重烧正式固件后正常路径
  **5/5 PASS**。方法与原始输出见 `stm32f103-adc-oled/README.md`「故障路径：ADC 超时怎么验」
  （记录 commit `ba24a12`，2026-11-18）。注入代码不入库；拔 PA5 抽头验不出来（只是悬空
  漂移码值，转换仍成功），必须注入 EOC 不来。

- **F-255 (feat, 故障路径): fault_lint R1 覆盖 ADC 层 — 「闸看不见被测代码」收口**（`4f4c2ca`）:
  **发现**: 2026-11-18 对 adc-oled 做无上下文审计（`tools/audit-contract` 三值
  findings 门禁）时，审计员指出 `HAL_ADC_ConfigChannel/Start/Stop`、
  `HAL_ADCEx_Calibration_Start` 的返回值被丢弃，而 `fault_lint --strict`
  仍 rc=0 —— R1 的调用白名单只匹配 I2C/SPI/UART/CAN，闸的视野不覆盖本次
  改动所在的层。"闸报绿"被当成了"故障路径已收口"的证据，属证据边界的过度解读。
  **工具侧**（`4f4c2ca`）: `COMM_CALL` 增加 `ADCEx|ADC` 分支（ADCEx 在前，
  避免被 ADC 前缀截断）；R1 语义由"通信调用"扩到"通信/外设调用"；补 5 条
  边界用例（Start / ConfigChannel+Stop / ADCEx 必须报，GetValue 与赋值不报），
  TDD 红 3 失败 → 绿 22 全过。
  **校准（12 个 hw-projects，old→new）**: 新增命中仅 2 工程 9 条
  （adc-oled +4、mpu6050-oled +5），其余 10 个零影响。
  **工程侧**: 两个工程已按新闸补齐返回值检查 —— adc-oled（`3d662c0`，
  4 处含 RCCEx 分频）、mpu6050-oled（`3aca003`，5 处含校准下线）。
  **验证**: adc-oled `make test` 10/10+7/7、`make` 0 warning、
  `fault_lint --strict` `ERROR 0 WARN 0`；mpu6050 `make test`
  25/25+33/33+35/35、0 warning、R1 归零（R4 为其既有债）。
  **未验证**: 两工程真机 —— 本次只改返回值检查，行为在错误路径上，未烧板。

- **F-256 (fix, MCP): SDK 探测从「能 import」升到「API 可用」+ requirements 钉 <2 — 装了 mcp 2.x 不再拖到 build_server 才崩**（`399cc52`）:
  **发现**: 2026-12-02 v0.12 封袋前跑全量，`test_f244_mcp.py` 两例恒红
  （`test_try_import_sdk_reports_missing` / `test_main_exits_two_without_sdk`）。
  表面是测试写死了「本机未装 SDK」（模块 docstring 原话），实际暴露产品缺陷：
  本机 mcp 2.3.0 已装 → `try_import_sdk` 返回 True → `build_server()` 在
  `@app.list_tools()` 处 AttributeError。**import 成功不等于 API 可用。**
  **证据**: mcp 2.3.0 实测 `dir(mcp.server.Server)` 只剩
  `add_request_handler / create_initialization_options / run / server_info …`，
  无 `list_tools / call_tool`（2.x 移除了装饰器 API）。
  **改动**: ① `try_import_sdk` 增加 API 探测——`Server.list_tools` 缺席返回
  「版本不兼容」+ 装法，不再让 server 起来再崩；② `requirements-mcp.txt`
  由 `mcp>=1.0` 钉为 `mcp>=1.0,<2`；③ 测试改 `sys.modules` 替身
  （`None`=未装、`SimpleNamespace`=已装），新增「2.x 形状判红」「1.x 形状
  放行」两例，**不再依赖本机装没装**。
  **验证**: `test_f244_mcp` 15 passed、`test_mcp_server` 36 passed、
  `ruff` 零告；真实环境探测输出「版本不兼容」而非崩溃。

- **F-257 (spike, 仿真): Renode F103 平台 + MPU6050 I2C 从机端到端打通 — 仿真判定后端可行性验证**（12 笔 spike 提交，`c379cf2`→`dc95bf3`）:
  **范围**: `spikes/renode-f103-spike/`——真机 ELF 装进 Renode 的 STM32F103
  平台，RTT 输出可解。可行性三条件（C# 外设）：Roslyn 内建、插件契约、类型
  解析；`.repl` 三坑（无注释、多行脚本须最后、1.17 无 `Miscellaneous.DWT`）；
  程序化 GPIO 接线（IronPython `Connect`）与端口覆盖语义（继承覆盖免去 20+
  处连线改动）。
  **从机三修**（`dc95bf3`，逐事件打点定位）: ① 端口单写者 `State[]` 不是
  线与——主控写 1 会覆盖从机压的 0，改为从机持 `drivingLow`、拉低期间每个
  总线事件先抬后压重新压低；② 读地址 ACK 槽没占拍——首个数据位被当 ACK
  吃掉、整字节左移一位（历史 `0xD0→0x10` 即此），改 `readAckPhase`（第 9 个
  下降沿才释放并同拍输出 bit7）；③ 读完成 ACK 判早一拍——`0x68` 读成
  `0x69`，改 `readAckPending`（释放后下一个上升沿才判主控 ACK/NACK）。
  **验证（同会话各跑两次）**: CPU 钩子 `ReceiveByte` 修前 `0x69` / 修后
  `0x68`；RTT 由 `[BOOT] MPU6050 init FAIL` 变 `[BOOT] MPU6050 OK @ 0x68`；
  6 条配置写逐条对上；14 字节 burst 逐字节一致、多轮一致；NACK 注入报一次
  `[DIAG] MPU6050_UpdateEuler FAIL` 不挂死。
  **未做（边界）**: 时钟拉伸不可测——固件不回读 SCL，仿真侧没有可观测面。

- **F-258 (fix, 门禁): 串口控制线 / 破坏性擦除 / 台账写失败 + HardFault 行号 + 配置摘要 — 对标 agentic-hil 五项收口**（`a640e11`）:
  ① **串口开口即释放 DTR/RTS**：`serial_runtime.release_control_lines` 成单一
  出口，直连 / mux / serial_mux 服务三个开口点全覆盖（ESP 链 F-177 早有，
  STM32/CH32 的 UART 链没有——CH340 板开端口即复位）。
  ② **openocd_run 破坏性动作闸**：`erase --mode mass` 需 `--allow-mass-erase`，
  raw 含 `mass_erase / unlock / lock / option_* / ob_*` 需 `--allow-raw`；闸在
  解析参数后、碰探针前，按词匹配避免 `block` 误伤（physical_checklist 只挂
  verify Step 0，此前单独调 openocd_run 可整个绕过）。
  ③ **HardFault 增加 DWARF 行号**。
  ④ **verify 报告写入配置摘要**：`config_attestation`
  （path/sha256/file_sha256/diverged_from_file）——既有 `contract_hashes` 只有
  判定时刻一个值，看不出跑的过程中配置被改过。
  ⑤ **台账写失败进发布门禁**：`append_audit_entry` 返回写入结果并留痕，出口写
  `result["audit"]`（仅失败时）；`release.run_gates` 新增 G2 台账门，
  `audit.ok is False` 直接拦、不设豁免；evidence 不降级（板子确实跑过，改
  static 是假话）。
  **验证**: 新增 5 文件 33 例、改 3 个既有测试；全量 3 failed / 2344 passed，
  三红为既有环境问题（mcp SDK 已装 ×2、CHANGELOG 裸路径 ×1），非本批引入。

- **F-259 (fix, ci): 裸机器路径脱敏 + 生成器烟测 stub 补 `__WFI` — CI 五红归因**（`b6b1069`）:
  ① `test_no_bare_workspace_root_in_tracked_files` 命中 `CHANGELOG.md`（926f435
  引入）、`docs/board-acceptance-todo.md` 22 处、`spikes/renode-f103-spike/README.md`
  3 处裸工作区根 → 按仓内既有占位约定改为 `<d-claude-root>` / `<toolkit>` /
  `<workspace>`，**未动 EXEMPT_FILES**（F-218 撤销豁免的决定不变）；README
  运行段补「占位需替换为本机路径」。
  ② `syntax-smoke case='systick-1k'`：`gen_periph.py` 生成 `__WFI()` 而烟测
  CMSIS stub 无该定义——用例 09-08 就已存在、11-04 仍绿，11-18 变红是 CI 的
  arm-gcc 换代把 implicit declaration 从警告升成 error 才照出的契约缺口；
  stub 补一行 `#define __WFI()`。


## 历史版本归档索引

> 为控制根账本体积，`v0.11` 及更早的历史流水账已按版本归档至 `docs/changelog/`。
> 根目录本文件仅保留 `Unreleased` 与 `v0.12`。以下为归档文件索引（内容按原顺序
> 整段搬迁、账目零删；权威原始版本以 git 历史为准）。
>
> 变更纪律不变：状态类事实（遗留项是否闭合）仍以 `CHANGELOG` 为唯一权威，
> 归档只是物理切片，不改变条目编号（`F-xxx` / `GAP-x`）或证据 commit 指向。

- [`docs/changelog/v0.8-v0.11.md`](docs/changelog/v0.8-v0.11.md) — v0.11 / v0.10 / v0.9 / v0.8
- [`docs/changelog/v0.6-v0.7.md`](docs/changelog/v0.6-v0.7.md) — v0.7 / v0.6
- [`docs/changelog/v0.1-v0.5-legacy.md`](docs/changelog/v0.1-v0.5-legacy.md) — v0.5 / v0.4 / v0.3 / v0.2 / v0.1.x 及早期 `## Unreleased — 2026-09-xx` 未封袋账目段
