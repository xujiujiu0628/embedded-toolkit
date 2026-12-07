# Changelog

格式约定: 每条含发现编号（代管期 findings 编目）与证据 commit。当前版本以
`VERSION` 文件为准（`wb_common.toolkit_version()` 读取）。

## Unreleased

> 口径: v0.12 封袋之后、尚未进版本封袋的账目。版本号仍以 `VERSION` 为准，
> 封袋时才 bump；每条附证据 commit。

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

## 0.11 — 2026-11-02（可安装形态与 `-I` 修复 · 覆盖率棘轮 38→93（实测 95%）· CI 3.10/Windows 平台差异收口）

> 封袋定义: 自 v0.10 标签（commit 3cea333, 2026-11-01）之后落入本账本的
> 全部账归入 0.11——F-236~F-246 共 11 笔 / 22 个 commit（末笔 fcb27fa 为
> 第五轮 CI 修复、九个 job 全绿）。账目物理位置说明（F-092 单堆制 + 封袋
> 不搬账=零删承诺）: 本节即 0.10 封袋时新开的 Unreleased 段原样归入，未
> 搬位未删行。核对以 git 锚点为准、勿以本文件行位置为准（0.10/0.9 封袋
> 注记先例同式）。
> 锚点口径: v0.10 tag 对象 4b51a0c，peel 3cea333（封袋 commit, 2026-11-01）。
> 锚值经 git rev-parse / git ls-remote 对远端亲取，不抄记忆。
> 证据口径: 本轮为工具库内部质量批次，**无新增真机门禁**；真机基线沿用
> 0.10 的 G1 真人时序 13/13 hardware_validated（记录在工程仓 a82ffbd,
> tag v0.10）。CI: run 41467433030 九 job 全绿（ubuntu/windows ×
> Python 3.10/3.12 + coverage-gate 实测 TOTAL 95% ≥ 地板 93）。

- **F-236 (feat): 可安装形态与隔离模式入口自引导 — pyproject.toml / `etk-*` console 入口 / `python -I` 修复**:
  **可安装面**: ① 新增 `pyproject.toml`（setuptools>=77；`package-dir={""="scripts"}` +
  `py-modules` 平铺 47 个模块，**不搬目录**，README 中全部 `python scripts/xxx.py`
  用法保持原样；`dynamic.version` 读 `VERSION`，版本唯一事实源不变；依赖仅
  `pyserial>=3.5`）；② 8 个 `etk-*` console 入口（verify / release / release-audit /
  gcc-build / expectations-lint / gen-periph / rm-lookup / hardfault）。
  **隔离模式修复**: ③ Python 3.11+ 的 `-I` 隐含 `-P`，脚本目录不再进 `sys.path[0]`，
  25 个入口脚本补显式自引导（`_SCRIPTS_DIR` 块）——修复前
  `python -I scripts/verify.py --help` 报 `ModuleNotFoundError: No module named 'wb_common'`，
  修复后 rc=0；`gcc_build.py` 原引导只插 `parents[1]`（工具库根）而非 `scripts/`，
  隔离模式下同样失效，本轮一并订正为双目录插入。
  **钉与账**: ④ 新增 `tests/test_isolated_mode.py`（8 入口在 `-I` 下跑 `--help`，
  stderr 不得出现 ModuleNotFoundError）与 `tests/test_pyproject_manifest.py`
  （`py-modules` ↔ `scripts/*.py` 双向相等 + console 目标确有顶层 `def main` +
  `etk-` 前缀 + 版本源为 `VERSION`）；⑤ `.gitignore` 补 `*.egg-info/`；
  README 增「安装方式（可选）」节。
  **验证**: 全套 1578 例全绿（1574 + 4）、`ruff check scripts tests` 零告；
  临时 venv 内 `pip install -e .` 与 `pip install .` 两种装法各实测
  `etk-verify --help` 通过、`importlib.metadata.version` 读出 `0.10`。
  **已提交**: 54a3092（可安装面）+ c29727f（隔离修复）；**未 bump VERSION**；
  **未发布 PyPI**（F-168 继续挂起）。

- **F-237 (test+ci): 覆盖率棘轮校准 38→73 — 实测 75%，补测五模块并抓出 GDB 线程解析丢行**:
  **棘轮校准**: ① CI `--fail-under` 由 38 升到 73（2026-11-02 实测 TOTAL 75%，
  windows 3.14、有 machine.json + arm-gcc；CI 条件模拟 = 移走 machine.json +
  PATH 去 ARM 工具链，两者只差 14 行，故留 2 点平台余量）。旧值系 2026-09-08
  的 40%，落后实测 34 点，棘轮实际失效。
  **补测批次（只碰纯逻辑/可 mock，不接真机）**: ② `tests/test_f237_gdb_common.py`
  （命令构造/输出解析/假 GDB 子进程，13%→96%）；③ `tests/test_f237_svd_to_json.py`
  （CLI 全出口 + dimElementGroup 数组偏移，63%→86%）；④
  `tests/test_f237_cube_usercode.py`（diff/main/空目录分支，58%→69%）；⑤
  `tests/test_f237_phase_minus_one.py`（占用表三态 + BLOCKED 退出码，63%→84%）；
  ⑥ `tests/test_f237_feedback_db.py`（stats/similar/calibrate，68%→85%）；
  ⑦ `tests/test_f237_cli_inprocess.py` —— `coverage run` 默认不追踪子进程，
  子进程 CLI 用例不计入报告，故对 CLI 另加进程内 `main()` 层（argv 直接赋值 +
  finally 恢复，避免 `test_stub_ratchet` 新增 B 式全局打桩）。
  **真 bug**: ⑧ `openocd_gdb_common._parse_threads` 用 `line.strip()` 吃掉
  未选中线程行首的空格标记，导致只解析当前线程、其余线程整行丢失；改
  `rstrip()` 并留回归钉（`ParseThreadsTests`）。
  **验证**: 全套 1684 例全绿（新增 106 例）；TOTAL 72%→75%（9447 语句，
  未覆盖 2643→2326）；`ruff check scripts tests` 零告；`test_stub_ratchet`
  快照零新增。**未 bump VERSION**；提交锚点按封袋口径回填。

- **F-238 (test+ci): 覆盖率 75%→82%，串口/OpenOCD 八模块补测 + 棘轮 73→80**:
  **补测批次（假串口 / 假 socket / 假 OpenOCD，不接真机）**: ①
  `tests/test_f238_serial_hex.py`（读循环/空闲冲刷/退出冲刷/错误出口，28%→96%）；
  ② `tests/test_f238_serial_send.py`（发送/重复/等响应/写失败，30%→92%）；
  ③ `tests/test_f238_serial_monitor.py`（行切分/过滤 fail-closed/CRLF，28%→89%）；
  ④ `tests/test_f238_serial_scan.py`（芯片映射/空列表/Mux 信息，42%→96%）；
  ⑤ `tests/test_f238_serial_mux.py`（端口探测/状态/停止/CLI 派发，37%→50%）；
  ⑥ `tests/test_f238_openocd_itm.py`（参数解析/build_openocd_cmd/trace 循环/五错误出口，32%→94%）；
  ⑦ `tests/test_f238_openocd_telnet.py`（地址与寄存器解析/IAC/连接重试/execute_action
  全动作/print_result，44%→84%）；⑧ `tests/test_f238_openocd_gdb.py`（辅助函数/
  main 错误面/server 就绪/one-shot 解析，58%→76%）。
  **棘轮**: ⑨ CI `--fail-under` 73→80（实测 82%，留 2 点平台余量）。
  **过程教训**: ⑩ 进程内 main() 测试若把 workspace 指到 `tempfile.gettempdir()`，
  成功路径的 `save_project_config` 会在系统临时根建 `.workbench/`，污染所有
  "无工程根"用例（本轮 5 例假失败实锤：`test_wb_common` / `test_duration_profile` /
  `test_feedback_db` / F-237 两例）；已改为每用例独立 TemporaryDirectory 并屏蔽写回。
  **验证**: 全套 1811 例全绿（新增 127）；TOTAL 75%→82%（9447 语句，未覆盖
  2326→1725）；`ruff check scripts tests` 零告；`test_stub_ratchet` 快照零新增。
  **未提交**；未 bump VERSION。

- **F-239 (test+ci): 覆盖率 82%→84%，六模块补测 + 棘轮 80→82**:
  **补测批次**: ① `tests/test_f239_duration_profile.py`（真数据路径/文本报告/
  legacy 告警，60%→89%）；② `tests/test_f239_expectations_lint.py`（main 的
  --path/--project/cwd 发现与三种 verdict，67%→94%）；③ `tests/test_f239_rm_lookup.py`
  （关系查询全分支/format_rel_result/--rel/--list/帮助，71%→89%）；④
  `tests/test_f239_coverage_lint.py`（文本报告 + main 进程内，71%→91%）；
  ⑤ `tests/test_f239_cube_usercode.py`（backup/restore 落盘与冲突提示进程内，
  69%→74%）；⑥ `tests/test_f239_serial_runtime.py`（配置优先级/自动扫描/
  连接骨架/mux 探测，64%→87%）。
  **棘轮**: ⑦ CI `--fail-under` 80→82（实测 84%，留 2 点平台余量）。
  **验证**: 全套 1867 例全绿（新增 56）；TOTAL 82%→84%（9447 语句，未覆盖
  1725→1515）；`ruff check scripts tests` 零告；`test_stub_ratchet` 快照零新增。
  **未提交**；未 bump VERSION。

- **F-240 (test+ci): 覆盖率 84%→85%，工具链小模块补测 + 棘轮 82→83**:
  **补测批次**: ① `tests/test_f240_mutation.py`（`_run_verify_cli` 的 JSON/非 JSON
  两条路径、`_emit` 三态、"还原后 verify 自身失败"分支，74%→82%）；②
  `tests/test_f240_hw_lease.py`（元数据缺失/损坏/非对象、冲突文案、CLI
  status/acquire/release，75%→93%）；③ `tests/test_f240_doctor.py`（报告渲染
  drift/missing 注记、strict 退出码、gcc 配置错误行与 SWD 三态，72%→92%）；
  ④ `tests/test_f240_openocd_gdb.py`（legacy 模式、gdb_exe 三级解析、run 子命令、
  文本输出与 exe 缺失出口，76%→89%）；⑤ `tests/test_f240_cube_extract.py`
  （初始化/循环/头文件提取器主路径，74%→84%）。
  **棘轮**: ⑥ CI `--fail-under` 82→83（实测 85%，留 2 点平台余量）。
  **验证**: 全套 1916 例全绿（新增 49）；TOTAL 84%→85%（9447 语句，未覆盖
  1515→1389）；`ruff check scripts tests` 零告；`test_stub_ratchet` 快照零新增。
  **未提交**；未 bump VERSION。

- **F-241 (test+ci): 覆盖率 85%→88%，hardfault/串口服务/发布审计补测 + 棘轮 83→86**:
  **补测批次**: ① `tests/test_f241_hardfault.py`（main live 路径/--raw/
  --fault-text/--no-probe/人读报告，61%→87%）；② `tests/test_f241_serial_mux_server.py`
  （服务 run 成败/accept/serial/client 循环/广播/关闭/读循环死亡留痕，50%→73%）；
  ③ `tests/test_f241_serial_log.py`（默认输出路径/--console/--max-size/summary，
  78%→92%）；④ `tests/test_f241_openocd_run.py`（main 校验链与结果封装/flash
  落账，72%→79%）；⑤ `tests/test_f241_release_audit.py`（approve 四前置/幂等/
  回填 + main 路由，78%→90%）。
  **棘轮**: ⑥ CI `--fail-under` 83→86（实测 88%，留 2 点平台余量）。
  **验证**: 全套 1961 例全绿（新增 45）；TOTAL 85%→88%（9447 语句，未覆盖
  1389→1152）；`ruff check scripts tests` 零告；`test_stub_ratchet` 快照零新增。
  **未提交**；未 bump VERSION。

- **F-242 (test+ci): 覆盖率 88%→89%，mux 启动链/OpenOCD 命令面/CLI 路由补测 + 棘轮 86→87**:
  **补测批次**: ① `tests/test_f242_serial_mux_start.py`（start_mux 十条分支：
  socat 缺失/已在运行/僵尸清理/配置缺失/无端口/TCP 未就绪/PTY 早退/链接未建/
  成功落账/异常回收，73%→82%）；② `tests/test_f242_openocd_run_helpers.py`
  （build_action_commands 全动作 + infer_mass_erase + parse_output 六类解析，
  79%→94%）；③ `tests/test_f242_cli_mains.py`（mutation / handoff_guard /
  fsd_coverage 的 main 路由与退出码，82%/82%/80%→95%/96%/93%）。
  **棘轮**: ④ CI `--fail-under` 86→87（实测 89%，留 2 点平台余量）。
  **验证**: 全套 1992 例全绿（新增 31）；TOTAL 88%→89%（9447 语句，未覆盖
  1152→1031）；`ruff check scripts tests` 零告；`test_stub_ratchet` 快照零新增。
  **未提交**；未 bump VERSION。

- **F-243 (test+ci): 覆盖率 89%→90%，openocd_runtime/gcc_build/phase 补测 + 棘轮 87→88**:
  **补测批次**: ① `tests/test_f243_openocd_runtime.py`（`load_local_config`
  调用栈推断、`resolve_param` 的 machine/path/default 三级回落、
  `emit_stream_record` JSON/文本、`swd_probe` 成功/失败/超时/异常四态，
  80%→88%）；② `tests/test_f243_phase_and_gcc.py`（phase 人读输出；
  gcc_build 的 `_run_make` 三动作 + wch 工具变量注入、`main` 的 toolchain
  失败与预检缺工具两条出口、`_makefile_vars` 的 `:=`/`?=`、日志指标缺失
  回落，gcc 80%→93% / phase 84%→91%）。
  **棘轮**: ③ CI `--fail-under` 87→88（实测 90%，留 2 点平台余量）。
  **验证**: 全套 2019 例全绿（新增 27）；TOTAL 89%→90%（9447 语句，未覆盖
  1031→970）；`ruff check scripts tests` 零告；`test_stub_ratchet` 快照零新增。
  **未提交**；未 bump VERSION。

- **F-244 (test): 覆盖率 90%→92% — 全仓剩余模块批量补测（13 文件）**:
  `verify`（run_py/step_build·analyze 的 keil 桥/信封/预检）、`openocd_telnet`
  main 九条校验与错误出口、`runtime_common`（state 锁判据/原子写/openocd
  目标解析）、`svd_to_json`（中断/寄存器属性/人读）、`cube_usercode`（编码
  回落/备份回收）、`feedback_db`（目录解析/损坏重建/ID）、`mcp_server`
  （参数校验/计划层/子进程透传）、`openocd_runtime`（配置/命令/进程启停）、
  `rm_lookup`（pin-mapping 校验/互斥提示）、`release`（G0 拒绝条件）、
  `serial_mux`（启动链/失败回收）、`serial_runtime`（配置/连接骨架）、以及
  `physical_gate`/`capture_sim`/`serial_monitor`/`duration_profile` 零散分支。
  **验证**: 全套 2167 例全绿；TOTAL 90%→92%；ruff 零告；ratchet 零新增。

- **F-245 (test): 覆盖率 92%→94% — 尾部模块收口（8 文件）**:
  `hardfault`（符号表两版式/诊断文本/捕获读取）、`cube_usercode`（自定义
  main 提取注入/落盘回滚）、`feedback_db`+`mcp_server`（find_similar/校准
  导出 + build_server 用假 SDK 驱动）、`serial_mux`（服务循环/关闭异常/
  serve 子命令）、`verify`（构建/烧录派发、早退落账、信封现场、命令超时、
  审计落盘失败、人读输出）、`wb_runtime`/`failure_context`/`evidence_export`/
  `release_audit` 尾部。
  **验证**: 全套 2229 例全绿；TOTAL 92%→94%；ruff 零告；ratchet 零新增。

- **F-246 (test+ci): 覆盖率 94%→95% — 收掉全部低于 92% 的模块 + 棘轮 88→93**:
  ① `tests/test_f246_runtime_common2.py`（原子写失败清理/锁归还四态/陈旧锁
  回收/损坏隔离失败）；② `tests/test_f246_capture_rtt.py`（cfg 非法/启动即
  退出/重试回收）；③ `tests/test_f246_release_gates.py`（gate1 解析与超时/
  gcc 版本回落/run_gates 十分支）；④ `tests/test_f246_verify_buildstep.py`
  （build_has_errors / build_failed 早退、--no-build 产物读取）；
  ⑤ `tests/test_f246_verify_judgement.py`（HardFault marker/auto/失败/异常、
  物理门控 TIMING_FAIL、manifest/legacy 判定、空捕获兜底）；
  ⑥ 连同 F-244/F-245 的 `duration_profile`/`coverage_lint` 边界。
  **棘轮**: CI `--fail-under` 88→93（实测 95%，留 2 点平台余量）。
  **验证**: 全套 2279 例全绿（三批新增 152）；TOTAL 90%→95%（9447 语句，
  未覆盖 970→477）；**47/47 模块全部 ≥92%**；ruff 零告；ratchet 零新增。
  **未提交**；未 bump VERSION。

## 0.10 — 2026-11-01（CH32V307 / WCH RISC-V 后端正式接入 · 工具链派发与 openocd 目标统一解析 · 端口自动发现与先开串口再复位 · sequence 严格单调断言 · 变异枪原语 · 终审 SHOULD-FIX 六条收口）

> 封袋定义: 自 v0.9 标签（commit 5343b11, 2026-10-29）之后落入本账本的
> 全部账归入 0.10——含本节起手的 F-235 一笔发现 / 23 个 commit（7 Task
> 分支合并 + 终审 SHOULD-FIX 六条收口，末笔 d4f2ae8 为合并提交）。
> 账目物理位置说明（F-092 单堆制 + 封袋不搬账=零删承诺）: 本节即 0.9 封袋时
> 新开的 Unreleased 段原样归入，未搬位未删行。核对以 git 锚点为准、
> 勿以本文件行位置为准（0.9/0.8/0.7 封袋注记先例同式）。
> 锚点口径: v0.9 tag 对象 f499d75，peel 5343b11（封袋 commit，2026-10-29）。
> 锚值经 git rev-parse / git ls-remote 对远端亲取，不抄记忆。

- **F-235 (feat+fix, 七 commit + 真机收尾): CH32V307 后端接入 — 工具链派发 / openocd 统一解析 / 端口发现 / open_before_reset / sequence 断言 / 变异枪 + 工程侧迁移真机发布**:
  **工具库面（六项）**: ① `gcc.toolchain` 派发（arm 缺省逐字节不变 / wch =
  MounRiver `riscv-wch-elf-`，CC/OBJCOPY/SIZE 绝对路径注入 make，缺键点名不
  静默回落）；② openocd exe+cfg 统一解析器 `resolve_openocd_target`（wch 走
  MounRiver OpenOCD + 单文件 `wch-riscv.cfg`，flash / G0.5 / post_reset / 复位
  同源）；③ `capture.port` 支持 `auto:<描述子串>`（pyserial description/hwid
  大小写不敏感子串匹配，0/多命中拒绝并列现场，解析结果仍过端口白名单）；
  ④ `capture.open_before_reset`（先开串口再复位，CDC 类适配器 Windows 不缓存
  字节的丢 banner 根治；与 `reset=esptool` 配置期显式互斥）；⑤ `sequence`
  期望断言（`{"pattern", "strict", "min_count"}` 全量抽值严格单调，texts/
  patterns/sequence 三选一，lint E15 码随判据走）；⑥ `scripts/mutation.py`
  变异枪（改一处→指定 id 必红→字节级还原→必复绿；读 `steps.verify.results`，
  legacy 工程显式拒绝）。
  **工程侧收尾（真机两修）**: ⑦ `esp_runtime` capture.reset=openocd 的复位
  目标原恒取 arm 链（machine.openocd_exe + cfg=None），对 RISC-V 目标必失败
  —— 改经 `resolve_openocd_target` 按 toolchain 分流（arm 调用形态不变）；
  ⑧ `gcc_build._makefile_vars` 的 TARGET 正则原只认 `KEY =`，`TARGET :=`
  落空致产物名被猜成 main.hex、烧录前报 hex 不存在 —— 赋值算符收 `:=`/`?=`。
  **文档/体检收口（评审挂账）**: README 期望判据改三选一；gcc_build 模块
  docstring/argparse 补 wch；doctor 对 wch 工程报 `wch_*` 三键状态且工具行/
  探测选 wch 键（arm 报告逐字节不变）。
  **发布记录 tools.gcc 分流（v0.1 发布实锤的缺陷，事后修复+披露）**:
  `release.build_record` 的 tools.gcc 此前恒按 arm 探测（machine.gcc_path +
  arm-none-eabi-gcc），toolchain=wch 的工程构建用 riscv-wch-elf-gcc 12.2，
  记录却落 arm 版本串（`arm-none-eabi-gcc.exe (GNU Arm Embedded Toolchain
  10.3-2021.10)`），属工具链证据失真。修后经 `resolve_toolchain` 按工程
  gcc.toolchain 派发探测；wch 缺键 unknown 点名、绝不回落 arm 冒充。**披露**:
  已封袋的 v0.1 发布记录（工程仓 `.workbench/releases/v0.1.json`，commit
  `b1d466e` 落档） carries 该 stale arm 串——按零删承诺不改历史，本条即勘误
  锚；修复向前生效。
  **真机与发布锚点**: CH32V307 试点工程 `hw-projects/ch32v307-hello` 迁入
  toolkit 全链（toolchain=wch / auto 端口 / sequence / HardFault 指纹，工程仓
  master `f83167a`）：verify 三期望 3/3 PASS（evidence=hardware_validated），
  mutation bite OK，拔探针 G0.5 fail-closed（报"SWD 预检失败 (环境未备?)"
  退出 1），正式发布 `G0~G2 全过`，tag `v0.1`（peel=`f83167a`），发布记录
  commit `b1d466e`，release_audit CLEAN。
  **终审续账（2026-10-30，`fix/f235-should-fix` 五 commit）**: 最终整支评审的
  SHOULD-FIX-SOON 六条全闭 —— ① E15 补 `sequence.pattern` 捕获组检查（坏模式
  从"真机才炸"提前到 lint）；② mutation 报错区分 legacy 与"判定前失败"并点名
  实际 status（原一律说"没有 id 级断言"）；③ mutation 的 `red_ids` 计入 `xpass`
  （严格红不再误报"未变红"）；④ `--doctor --project` 遇非对象 config.json 报
  `gcc=fail` 行而非裸 AttributeError；⑤ `requirements.txt` 串口族清单补
  `serial_port.py`；⑥ 预检补探 `objcopy`/`size`（缺哪个点哪个名，arm/wch 共用）。
  新增 6 例行为测试，全量 1574 绿。

## 0.9 — 2026-10-29（三号复审全链收口 + 判定链四项 fail-closed · 三样例首次真机验收三笔纠错 · CI 假绿根治与统一异常信封 · 锁面/构建预算/采集后端三面收口 · KB 外设 desc 22 条补齐）

> 封袋定义: 自 v0.8 标签（commit 96faef5, 2026-10-08）之后落入本账本的
> 全部账归入 0.9——含本节起手的 F-212~F-234 共 23 笔发现 / 43 个 commit
> （末笔 63d8acc 系 F-234 证据锚注记，与 e0d80b6 同属一笔，不另计账）。
> 账目物理位置说明（F-092 单堆制 + 封袋不搬账=零删承诺）: 本节即 0.8 封袋时
> 新开的 Unreleased 段原样归入，未搬位未删行；**F-213~F-217 五笔的账目物理
> 位置在下方 0.8 节内**（`### 0.8 封袋后补账 — F-213~F-217`，F-220 于
> 2026-10-04 补入，commit 4f9a546），按零删承诺不挪位。核对以 git 锚点为准、
> 勿以本文件行位置为准（0.8/0.7/0.6 封袋注记先例同式）。
> 锚点口径: v0.8 tag 对象 2a3303ad，peel 96faef5（封袋 commit，2026-10-08）。

- **F-234 (fix+ci+contract): 判定链四项 fail-closed 收口 + 现役工程负断言补齐（`e0d80b6`）**:
  **① 物理门控 fail-closed**: 启用 `physical_gate` 后 `probe_error` /
  `insufficient_samples` 不再只附告警沿用文本 PASS，而是整体
  `physical_gate_failed`；同步把 `physical_gate_failed` 纳入进度台账合法状态、
  失败现场归因与 JUnit 合成 `PHYSICAL-GATE` 失败行，避免报告面板与退出码
  互相矛盾。**② 非有限数值**: `capture_group` 提取值经 `math.isfinite`
  检查，`nan`/`±inf` 判 FAIL（配置边界侧的 NaN 守卫此前已在，运行值侧缺失）。
  **③ doctor 严格模式**: 新增 `--doctor --strict`，`warn`/`fail` 任一存在
  退出 1，`skipped` 仍豁免；默认诊断模式保持恒退出 0。`hw-smoke.yml` 的
  环境预检改走 strict，未接探针时不再可能冒烟为绿。**④ legacy 空断言**:
  无 `expectations.json` 且 `expect`/`expect_patterns` 皆空、又未加
  `--require-tgl` 时，在构建/烧录前拒绝，堵住任意输出的 vacuous PASS。
  **⑤ 现役工程**: STM32 四工程、ESP 两工程与 robot-platform 三工程补齐
  `no-fatal`/`FR-SAFE-01` 负断言（HardFault、ESP panic、brownout、Rebooting
  等）；esp32-hello / esp32s3-hello 由 legacy 迁移到 expectations manifest；
  MPU6050 的 FSD 补 `FR-SAFE-01` 需求出处，消除孤儿断言。
  九份清单全部 `expectations_lint` CLEAN；MPU6050 `fsd_coverage` 仅余既有
  NFR-01~04 提醒（无 C1 孤儿/无 C3 漂移）。
  验证: 新回归在 HEAD 基线副本上先红（物理门控 3 红、非有限值 3 红、
  legacy 空断言 2 红、doctor strict 3 红），修复后转绿；`sim-demo`
  QEMU 端到端 `status=ok / evidence=simulation_validated`；Ruff E/F 全绿；
  `coverage_lint --strict` 零未覆盖文件；完整 unittest **1488 例
  OK（skipped=9）**。
  真机验收 (2026-10-25): `doctor --strict` 通过 (SWD 探到 stm32f1x.cpu)；
  ADC+OLED 工程 build/flash/RTT 采集 **5/5 PASS**（含新增 FR-SAFE-01）；
  MPU6050 工程修正接线后 `MPU6050 OK @ 0x68`，35s 人工采集窗
  **12/12 PASS**（含 SHORT/LONG/CAL/STATE=3 与 FR-SAFE-01）；
  button-toggle 工程 build/flash/RTT 采集 **3/3 PASS**（TGL 计数 25 行）。
  诚实边界: MPU6050 首轮全链的 post_reset 曾报一次 `init mode failed`
  （不影响当轮 verdict）；随后单独复测 `reset_target` 已成功，判断为
  ST-Link 释放/重连的瞬时故障，仍建议板窗多做一次全链复跑。
  button-pa1 因硬件无法接 PA1 且无独立验证价值，经维护者 2026-10-25
  裁定整目录删除，不保留 archive 副本。
  ESP32-S3 真机 (2026-10-25): `esp32s3-hello` 的旧路径 build 缓存导致首轮
  build_failed，`--rebuild` fullclean 后 idf build **0 errors / 0 warnings**；
  修正 UART 接线后 esptool 识别 **ESP32-S3 QFN56 rev0.2 / 8MB PSRAM**
  (MAC e0:72:a1:d2:68:d8) 并烧录成功，UART 采集 79 行，
  **3/3 PASS**（BOOT/TICK/FR-SAFE-01），evidence=hardware_validated。
  前一次 `Download mode successfully detected, but getting no sync reply`
  系硬件 TX 路径，修正接线后消失。

- **F-212 (data+test, kb): 外设 desc 22/55 空串补齐 — 沿 SVD derivedFrom 继承祖先描述 + 两条回归钉（09 复审 L-1 候补票）**:
  根因: 数据面从 ST 官方 SVD 继承，而**这 22 个外设在 SVD 中本身就没有
  `<description>`**——逐条比对两空集合完全一致（ADC3/DMA2/GPIOB~G/I2C2/
  SPI2/SPI3/TIM3·4·5·7·8·11·12·13·14/USART2/USART3）。非继承丢失，是源端即空；
  09 复审 L-1 记的"账面 desc=55"口径即**键在场而值为空串**。
  处置: 沿 SVD `derivedFrom` 继承链取 **ref.json 自身**祖先的 desc 补齐，
  22/22 全有锚、零弃登。取自身而非 SVD 原文的理由：SVD 原文带换行缩进，且
  USART1 已被人工归一为单行"Universal Sync/Async Receiver Transmitter"——
  照抄 SVD 会让同族三兄弟不一致（库内既有反例：ADC1「12-bit successive
  approximation ADC」vs ADC2「Analog to digital converter」几乎同构却刻意
  不同）。去重后仅 10 个不同取值，全部落在本库既有词汇表内。
  `_meta.updated` 随动 2026-08-12→2026-10-02；`peripheral_count`=55 未动
  （无测试断言 `updated`，有守卫断言 `peripheral_count`）。写入前后验 JSON
  `indent=1` 往返字节级还原（sha 一致）才落笔，改面精确 23 行。
  测试: tests/test_kb_hygiene 新增 `PeripheralDescCoverageTests` 两例
  （无空串 / 无占位符）。变异枪实录：清空 TIM12 + I2C1 塞 `TBD` → **恰 2 红**，
  还原后 10 例全绿。**刻意不钉"同族兄弟 desc 必相同"**——该规则在本库本就不成立
  （ADC1≠ADC2 反例），钉上去会挡住未来合理的描述分化；继承规则是入库时的一次性
  推导，不该被反写成断言。
  未核实项（诚实披露）: RM0008 对 TIM12/13/14 的**功能分类**（是否列为 basic
  timer）本轮**未取到**——st.com 被网络策略挡、Web 检索无返回。本笔 desc 采用
  SVD 结构锚（三者派生自 TIM9/TIM10，含 CC 通道），**不按未经核实的功能分类
  改写**；后续若拿到 RM0008 原文，与此锚不符再单开账订正。
  〔10-18 已由 **F-227** 销账: RM0008 Rev 21 §16 三处原文将 TIM9~14 归为
  **general-purpose**（目录/§16.1 正文 p.425/Figure 146·147）——与本锚一致，
  不订正；basic 另族 §17（TIM6/7），当时「是否列 basic」疑虑不成立。〕

- **F-223 (fix+docs, examples): can/rtc/iwdg 三样例首次真机验收 — 真机钓出两处「host 自证」错并订正（RTC RTCSEL 枚举值 / CAN MSR INAK 位号），修复后真机复验绿**:
  背景: 三样例此前只有编译级 + host mock 证据; 本轮板窗 (2026-10-08, ST-Link +
  F103C8T6 Blue Pill) 首次上硅, 按先红后绿取证 (buggy 版先烧录取证 → 修复 →
  复验)。
  **缺陷 1 — f103-rtc RTCSEL 枚举值写反** (`f103_regs.h`):
  `RCC_BDCR_RTCSEL_LSE` 原为 `(2UL << 8)` = RTCSEL=10b; 双源核实 —
  RM0008 RCC_BDCR / ST CMSIS (`stm32f103xb.h`: `RCC_BDCR_RTCSEL_LSE=0x100`,
  `RCC_BDCR_RTCSEL_LSI=0x200`) 一致为 **01b=LSE / 10b=LSI**——原值实为 LSI
  编码, 注释「10b=LSE」与 host 期望 `BDCR==0x8203` 互相自证 (F-213 自证同族)。
  真机实证: buggy 版 BDCR=0x8203 (LSI) 且 RTC 全链停摆——样例从未使能 LSION
  → 选中时钟源无时钟: CNT/DIV 冻结于复位值、RSF=0; 修复 (01b) + 备份域复位
  (BDRST, 注意 F1 上 BDCR 写入受 PWR_CR.DBP 写保护) 后: BDCR=0x8103,
  CRL=0x29 (RSF/RTOFF=1), CNT 10 秒 +10 = 精确 1Hz (LSE 32768/32768)。
  **缺陷 2 — f103-can INAK 位号错** (`main.c` 两处等待 + mock):
  原 `can_wait_msr_bit(1UL << 1, ...)` 等 SLAK 而注释写明「bit1=INAK」;
  双源核实 — ref.json `CAN.MSR` 与 CMSIS (`CAN_MSR_INAK_Pos=0`) 一致为
  **bit0=INAK / bit1=SLAK**。真机实证: buggy 版 MCR=0x10003 (只写了 INRQ)、
  MSR=0xC01 (INAK=1 硬件已应答, 码等的 SLAK=0 永不置位)、BTR=0x01230000
  复位值原封 —— 初始化序列从未走完; 修复后 MCR=0x1001A、MSR INAK=0、
  BTR=0x005A0003 逐位 = 500kbps 配置 (BRP=3/TS1=10/TS2=5)。
  **对照项 f103-iwdg 全绿** (无缺陷): PR=2/RLR=250 回读与真值锚逐字节一致
  (行前反汇编核对 IWDG 基址 0x40003000; `str` 序列 = 0x5555/PR/RLR/0xAAAA/
  0xCCCC); 4s 稳态 IWDGRSTF=0; 停喂 500ms → IWDGRSTF=1 活性实证。操作注记:
  openocd `stm32f1x.cfg` examine 会置 `DBGMCU_CR.DBG_IWDG_STOP`, 活性测试
  须先清该位 (否则停喂不咬)。
  修复面: `f103_regs.h` RTCSEL=01b + 双源注记 / `f103-can/main.c` 两等待与
  mock 改正 bit0 / `f103-rtc/main.c` host 期望 0x8203→0x8103 —— 订正后的
  host 钉即防回归钉 (回退任一即 mock 红)。三例 README「硬件验收」行由
  「未做」更新为真机 PASS 记录。
  诚实边界: ① CAN 验收范围=初始化时序 (无收发与总线伙伴; 500k 系配置值
  非总线波形级) —— 终态 SLAK=1 = 进入 Sleep (MCR.SLEEP 为复位默认, 样例
  未退出, 最小样例范围内如实登记未改)。② RTC 判 1Hz 系 10s 计数比对,
  非示波器级。③ IWDG 活性判据=停喂必复位且 <500ms, 非精确 100ms 测量。

- **F-224 (fix+docs, hygiene): file_lock 常驻哨兵 `.workbench/*.lock` 的 .gitignore 覆盖缺口收口 — 三工程同修 + 新工程模板随动（v0.8 发布 G0 首绊钓出）**:
  背景: F-219 给 config.json 读改写引入跨进程 file_lock（`wb_common.file_lock`），
  其设计明言 **"不删哨兵文件"**（0 字节常驻——删了会让并发者各自新建不同 inode
  而锁不到同一把锁）。哨兵自此成为**设计永久物**，但入库边界未随动：
  2026-10-08 v0.8 板窗发布 G0「工作树不干净」**首绊**于
  `.workbench/config.json.lock`（`??` 未跟踪非 ignore）。现场排查先分辨
  "真僵尸 vs 设计常驻"——**是后者**：锁体是 OS 级文件锁（msvcrt/flock，随进程
  消亡），文件本身按设计常驻；被绊的只是树净检查，**误删哨兵反而破坏并发锁
  语义**。
  暴露面按**代码路径核查**（非猜测；承 F-218 教训五"同一原则还有哪些角落"）：
  哨兵仅由两个写入方产生——`save_skill_section`（openocd/serial 后端写回
  config.json）与 `merge_gcc_config`（gcc 构建写回）→ **仅 gcc+openocd/serial
  路径工程**；ESP 侧 esp_runtime/verify 不触 save_skill_section（grep 零命中），
  四 ESP/robot 工程 .workbench **实证零哨兵** → 不在本票范围，登记备查
  （若未来 ESP 路径引入 config 写回须随动）。
  修复: mpu6050-oled（`e1aa8f1`，板窗现场）· adc-oled（`a444097`）·
  button-toggle（`d8e2ad3`）三工程 .gitignore 补 `.workbench/*.lock`（工程仓
  纯本地记录，不推远端）。**归属注（三号复审 L-5）**: 上述三个 SHA 属兄弟仓
  `stm32f103-{mpu6050-oled,adc-oled,button-toggle}`，**不在本仓对象库**——
  `git cat-file` 查不到属正常，勿按"幽灵 commit"归因；新工程模板随动——esp32s3 pilot spec 的 `.gitignore`
  模板块补该行 + F-224 增补注；F103 侧 de-facto 模板=「照抄 adc-oled」
  （spec 原文即此约定），同修即随动。
  **教训**: 新增常驻副作用文件（锁哨兵/缓存/状态旁车）时，必须同步问
  **"入库边界随动了吗"** —— 是 F-218 教训五的镜像面：**新增机制 ≠ 边界已随动**；
  且树净被绊时先分辨"真僵尸 vs 设计常驻"，再看是修边界还是清文件。

- **F-170 结案 (docs): OpenOCD cfg 参数化真机回归门禁兑现 — 维护者裁定以两次真机发布轮全链为回归证据（2026-10-08）**:
  F-170 行权单已合入 2026-09-20 合并链，唯一未兑现项 = "合入门禁 =
  维护者真机全链回归"（唤起条件"第二 ARM 板型/F-031"未满足系行权缘由，
  非欠账本体）。本轮裁定：**2026-09-28 v0.7 与 2026-10-08 v0.8 两次发布轮
  G0~G3 全链（release.py → verify.py → OpenOCD flash + RTT 采集）11/11
  全绿**，且两轮均走 `resolve_openocd_cfg` 单一事实源默认路径（未配置
  interface_cfg/target_cfg 新键）= "默认行为逐字节不变"承诺的真机实证，
  计入回归兑现。新键真机实测不欠账——唤醒条件"第二 ARM 板型接入"满足时
  随行。README「已知遗留」同笔结案（"待真机回归合入"口径收口）。

- **F-225 (fix+test+data, gen): GAP-F-20 收口 — 共享向量 TIM 向量名统一发射 CMSIS 实名（TIM1 同步升级为 xg 口径 merged 名）**:
  病灶（F-191 P 面 P-1 登记）：`gen_timer_int` 向量名逻辑仅对 TIM1 特判，
  TIM9/12/13/14 发射 naive 名（`TIM9_IRQHandler`/`TIM9_IRQn`）。两环境
  实测定性（2026-10-08）：
  ① **样例工厂（生成物第一消费现场）**：`f103-common/f103_regs.h` 明言
  "无 HAL/LL/CMSIS 依赖" + `startup.c` 向量表用 CMSIS 实名——无别名区
  兜底，naive 名是**孤儿符号**：编译链接全绿、ISR 永不执行。链接级实证：
  实名 extern 探针引用 naive 生成物 → `undefined reference`（四定时器
  逐一见红）；
  ② 全 CMSIS 工程：ST 头 "painless codes migration" 别名区
  （`stm32f103xb.h:10207` 族 / `stm32f103xg.h:11908` 族）把 naive 名映射
  到实名——`arm-none-eabi-gcc -E` 逐名实测旧名侥幸绑定（故历轮 CMSIS 侧
  未暴露；样例工厂侧才是病灶现场）。
  处置：gen-maps 增 `tim_irq_name` 域（11 TIM 实名，与 ref.json
  `_relationships.<P>.irq.name` 逐字互证，源锚 stm32f103xg.h；
  `examples/f103-common/startup.c` 向量表第三源核对）+ `gen_timer_int`
  单点改查表（handler 名由 IRQn 名去后缀派生）；**TIM1 由 `TIM1_UP_*`
  升级为 xg 口径 `TIM1_UP_TIM10_*`**——旧名在无 CMSIS 样例环境同为孤儿
  （startup.c 向量 25 即 merged 名），F-086 原钉随之订正（原病灶
  `TIM1_IRQHandler`/`TIM1_IRQn 不存在`不回退）。未登记名维持 naive
  fallback（库态 `.get` 缺省语义不变，CLI 层另有入口闸）。实名在样例
  工厂与 CMSIS 两环境均绑定，是两环境通吃的唯一形态。
  钉：新增 `test_f225_shared_vector_naming`（发射面字符串钉恒跑 + 样例
  环境**链接绑定双向钉**：实名探针必须链接通过 / naive 探针必须链接
  失败）；`test_genmaps_ref_crosscheck` 增 `tim_irq_name` 互证类（逐键 ×
  ref.json + 键集与 tim_irq 对齐 + 类级补齐）；`test_gen_interrupt_safety`
  TIM1 旧钉订正。CI：syntax-smoke job 并入新模块（该 job 已装 arm 工具
  链；放 unittest 矩阵会因缺工具链整体 skip = 没钉）。
  咬合实录：变异枪（数据层 TIM9 实名→naive）恰 5 红、还原全绿；实现
  期间 handler 派生一次写错（IRQn 后缀未替换）被全套钉当场咬红 19 项。

- **F-226 (fix+test, svd): WB-05 L-3 收口 — SVD 位域三风格统一解析（lsb/msb 收编 + 派生回填不再缺省 0）**:
  病灶：① 主路径只认 `<bitRange>` / `<bitOffset>`+`<bitWidth>`，
  `<lsb>`/`<msb>` 风格字段静默丢弃；② 基字段回填（register derivedFrom）
  只认 bitOffset/bitWidth 且缺省 `offset=0/width=1` —— bitRange/lsb-msb
  风格的基字段被静默写成 "bit 0"（多条还会在 key "0" 上互相覆盖），
  **不是回填失败，是编造错误位域**（比丢弃更危险）。
  处置：新增 `_field_bit_key()` 三风格统一解析（lsb>msb 畸变返回 None）；
  主路径与回填路径共用同源；回填无法解析时 stderr 响亮告警 + 跳过，
  不产出默认位 0。**范围声明**：主路径"完全无位置信息"的畸变字段维持
  原跳过语义（未扩面，故主路径不加告警 —— 该面系数据省略而非编造）。
  钉：新增 `test_f226_svd_bitfield_styles`（主路径 lsb/msb 解析 + 回填
  三风格真实位域 + 不可解析告警跳过 + 覆盖不回填防误伤）；变异枪
  （lsb/msb 分支禁用）恰 3 红、还原全绿；既有 SVD 相关模块
  （f195/f198/p2/zero_coverage）78 例回归全绿。
  未核实项：现网 `data/stm32f103-ref.json` 是否已被旧行为影响，需 SVD
  源文件（不在仓内）扫风格分布才能定论 —— 本轮修解析器能力面，存量
  核实留待下次导入时顺带实测。

- **README 重构（docs-only，2026-10-18，无工单号）**: 对标高星开源 README 范式
  整体重组（一句话定位 + Highlights + 最快可跑路径前置；800 行 → 529 行）。
  按 F-034 文档同步纪律移出本文件此前长期违反的**已闭合项处置/划修史复制**
  ——唯一权威在本 CHANGELOG 对应条目（F-169/F-188/F-190/F-193~F-201 等），
  README「已知限制」此后只登记**今天仍存在**的限制 + 指针，「路线图」只登记
  未闭合项。显式保留：README 三枚钉（信任边界节及机制表 `gcc.project`/
  `sim.exe` 与告警语义——`test_readme_trust_boundary`；「VERSION … 当前 0.8」
  标注——`test_version_single_source`；「5 分钟上手」第 1/2 步公示值 = 契约
  fixture——`test_contract_fixtures`），以及 F-034 历史实录不可变段（RTT/ESP/
  `verify --json` 节选逐字保留，`toolkit_version: "0.2"` 与哈希不改写）。
  验证：全套 1447 例绿（skipped=9，随环境变化，以实跑为准）。

- **F-227 (docs, kb): RM0008 TIM12/13/14 功能分类销账 — F-212「未核实项」清空，desc 锚与手册一致维持（纯账本零代码）**:
  取证: ST 官方 RM0008 **Rev 21**（1136 页，2021-02 编制——与本仓 IWDG PR 收口笔
  所引「RM0008 Rev 21 表 96」同版同源）三处原文互咬：目录与节题「General-purpose
  timers (TIM9 to TIM14)」；§16.1 首句 "The TIM9 to TIM14 general-purpose timers
  consist of a 16-bit auto-reload counter driven by a programmable prescaler."
  （p.425）；Figure 146/147 框图题「General-purpose timer block diagram (TIM9 and
  TIM12)/(TIM10/11/13/14)」。旁证：memory map 将 TIM12/13/14 与 TIM9/10/11 同段
  呈现（0x4000_1800~27FF），basic timers 系另一节 §17（TIM6/TIM7），advanced 系
  TIM1/TIM8——F-212 当时的疑虑「RM0008 是否把 TIM12/13/14 列为 basic」**不成立**。
  结论: ref.json TIM12/13/14 现 desc "General purpose timer"（F-212 沿 SVD
  derivedFrom 链自祖先继承）与手册分类**一致，不开订正票**；F-212「不按未核实
  分类改写」的处置经原文验证正确。本笔纯账本，data/代码零动。

- **F-228 (fix+test+docs, review-closeout): 三号复审「必修三笔」清尾 — M-1 `idf` 段类型兜底 / L-1 模板 `.lock*` 加宽 / L-2 层 2 外层预算裕量（票面来源：三号复审报告 WB-20261018-04 §二 M-1·L-1·L-2 与 §五裁决表第 1~3 行）**:
  **M-1（Medium）`release._idf_build_budget` 对非 dict `idf` 段抛裸 AttributeError**：
  病灶: 旧写法 `(cfg.get("idf") or {}).get("build_timeout", ...)` 只兜 **falsy**
  段 (None / {} 退成 {})，手编或半成品工程把段写成 `"idf": "oops"`（拼错形态，
  非罕见）或数组时是 truthy 非 dict → `AttributeError: 'str' object has no
  attribute 'get'`；而调用点 gate1 在 `subprocess.run` 的 `try` **之外**，异常
  一路穿透 run_gates → main（release 无统一信封），报错不可归因，与
  F-204/F-216 立的"显式点名，禁裸 traceback"正面冲突（判据 fail-closed，不产生
  假发布，故记 M 不记 H）。
  处置: 段类型非法 = 读不到内层预算 → 退回 `IDF_BUILD_TIMEOUT_DEFAULT_S`（900s）。
  六形态对照（三号复审实测表）：`"oops"` / `[1, 2]` 由 RAISED 改为 900（**前两行
  变化**）；`None`→900、`{"build_timeout":"abc"}`→900、`0`→None、`-3`→None（**后
  四行不变**）。
  钉: `tests/test_release.py` 新增 `Gate1NonDictIdfSectionTests` 三例（非 dict 四
  形态退默认 / 六形态表逐行复现 / gate1 全链不崩且外层按默认预算+裕量抬）；探针
  helper `_ws_with_config` 上提到 `_Gate1OuterProbe` mixin 供两组共用（不留第二
  份副本，同 F-029 纪律）。
  红绿自证: 变异枪 = 把 `if not isinstance(idf, dict):` 换成 `if idf is None:`
  （即修前"只兜 falsy、truthy 非 dict 必抛"的形态）→ 全模块
  `Ran 37 / FAILED (errors=8)`，8 处**全部**落在新钉区（4 + 2 + 2 个 subTest，
  `'str'/'list' object has no attribute 'get'` 逐条在案），既有 34 例全绿；还原
  后 `Ran 3 / OK`，文件 sha256 逐字节复得 `3b51d38c…`。

  **L-1（Low）F-224 哨兵边界未覆盖 F-215 CAS 的 `.claim` 旁车**：
  病灶: `*.lock` 要求文件名**以** `.lock` 结尾，而 CAS 把陈旧锁挪成
  `state.json.lock.<pid>.claim`——「归还失败」（`os.link` 抛错）与「进程在 rename
  后被杀」两种情形会永久留下该旁车；一旦残留，工程仓 `git status --porcelain`
  非空 → release G0「工作树不干净」**再次首绊**（与 v0.8 板窗同一形态，且出现在
  "回收一把陈旧锁"这种与发布无关的路径上，归因成本高）。
  处置: 新工程模板 `.workbench/*.lock` → `.workbench/*.lock*`（一条模式覆盖锁与
  claim），spec 的 F-224 说明段同句订正 + 追加 F-228 订正段（写明机理与"新增机
  制 ≠ 边界已随动"入账口径）。**三工程仓 .gitignore 已随修**
  （mpu6050-oled `55157aa` / adc-oled `069cc9f` / button-toggle `e8e89d5`；工程
  仓纯本地记录、不推远端），本仓侧只此模板半笔，未出仓。
  自证（仓外临时 git 库，不触碰任何工程仓）: 从 spec 文本取出模板 .gitignore 跑
  `git check-ignore -v --no-index` 双态——**新模板**三条探针全 rc=0
  （`.lock` / `.lock` / `.lock.9999.claim` 均命中 `.workbench/*.lock*`）；
  **旧模板**（F-224 原值）前两条 rc=0、`state.json.lock.9999.claim` **rc=1 未忽
  略** —— 红态即三号复审 L-1 的逐字复现。

  **L-2（Low）verify 层 2 外层预算取内层等号，零裕量**：
  病灶: `timeout=max(60, hardfault_budget_s())` 实测取到 186 =
  `OPENOCD_DIAG_BUDGET_S`，而内层 186s 只统计"3×60 子进程超时 + 2×3 重试间隔"，
  **不含**解释器启动、模块导入、寄存器解析与 JSON 序列化；三次全超时的最坏路径
  上外层仍会先杀，拿回的还是"verify 超时"——F-219 专为可辨识性加的
  `[HF-DIAG-TIMEOUT]` 哨兵文本永远出不来（该票想买的东西只在"第 2、3 次尝试成
  功"的路径上买到了）。
  处置: `scripts/verify.py` 新增 `HARDFAULT_OUTER_MARGIN_S = 30`，调用点改为
  `max(60, hardfault_budget_s() + HARDFAULT_OUTER_MARGIN_S)`（生效 216s）；
  **内层 `hardfault.py` 零动**（`OPENOCD_DIAG_BUDGET_S` 仍 186）。取 30 而不复用
  `IDF_OUTER_MARGIN_S=120` 的理由：层 2 子进程无产物落盘、无台账写回
  （`hardfault.py` 零文件写，grep 实测），收尾面远小于构建步。
  钉: `tests/test_f222_fourth_review_fixes.py` 判据由「等号」改为「大于」——①形态
  钉不再接受 `timeout=max(60, hardfault_budget_s())`（等号形态判红），且新增"ast
  取到的**调用点原文表达式**必须含裕量常量"；②新增
  `test_outer_budget_strictly_exceeds_inner`：用 ast 取出
  `subprocess.run(hf_cmd, …, timeout=…)` 的 timeout 表达式原文 eval 求值，断言
  外层 > 内层（不是测试自己重算常量，故回退调用点即转红）。既有
  `test_helper_reads_real_module_constant` 与兜底 186 等于 9 例断言零改。
  红绿自证: 变异枪 = 调用点退回等号形态 → `Ran 11 / FAILED (failures=2)`，红钉恰
  两条，首条报 `AssertionError: 186 not greater than 186`（L-2 本体逐字复现）；
  还原后 `Ran 11 / OK`，文件 sha256 逐字节复得 `b9127bd8…`。

  会计口径: 三笔全在 fail-closed / fail-soft 面，**无判据翻转、无假发布风险**；本
  单不含任何"修已经对的东西"。未核实项: CI 十 job 远端面未亲验（本地全量 + ruff
  为凭）。
  验证: 全套 **1451** 例绿（`skipped=9`，随环境变化以实跑为准）= 基线 1447 + 本
  单新钉 4（`Gate1NonDictIdfSectionTests` 3 + L-2 追加 1）。

- **F-229 (docs, contract): 0.8 后对外契约面变更补账 — 四笔一次列清 + `toolkit_min_version` 统一评估（三号复审 L-4；09-27 N-2 同族复发）**:
  背景: 三号复审 `grep -n "契约变更\|toolkit_min_version"` 在本批账段
  （F-212 起）零命中 —— CONTRIBUTING「契约变更三件套」第 2/3 条在本批
  一次都没执行。四处实质结论均为"增量/只读消费 → 无需上调"，但"没做"与
  "做了结论是无需"在审计上不等价。
  **契约变更清单（四笔）**:
  1. **F-216** verify 失败信封新增 `status="internal_error"` / `error` /
     `error_type` / `traceback` / `agent_hint` 键（`--json` 消费方可见）——
     **纯增量**: 旧消费方按既有键读取不受影响，新键只在异常路径出现；
     钉 = `ExceptionEnvelopeTests` 4 例。
  2. **F-221** `release_audit` 退出码 0/1/2 三档语义被机检固化——
     **语义收紧（钉既有行为、不改取值）**: 0=clean/warned、1=存在 fail 项、
     2=用法/环境错误；钉 = `D2ExitCodeContractTests`。
  3. **F-225** `gen_periph` 生成物向量名由 naive 改为 CMSIS 实名——
     **生成代码即契约**: 下游已粘贴的旧名需手工更新；本仓样例与 SVD 消费面
     已同步，钉 = `test_f225_shared_vector_naming`（syntax-smoke job）。
  4. **F-209** MCP 注册表 schema histogram `string 10→11` —— **只读元数据**:
     注册表供 agent 自描述，消费方按字段名取值；钉 = 快照断言。
  **`toolkit_min_version` 评估: 不上调**。理由: 四笔中三笔对旧工程零影响；
  唯一可能影响下游的 F-225 是**新生成**的代码，既有工程里的旧名仍可编译
  运行，且本仓从未承诺生成物跨版本逐字稳定（GAP 系列明示）。工程侧兼容
  闸门因此无需空转。**裁定: 补账，不改任何行为**；证据面 = 上述四组既有钉。
  同单文档面: **L-5** F-224 三个 SHA 补兄弟仓归属注（本仓对象库不可达≠
  幽灵 commit）；**L-6** README 回填三处仍成立的结构陈述（后端行为隔离 /
  门禁失败即回滚 / 失败现场诚实化）+ 设计支点改"四个"；**N-4** 旧锚核对
  口径收窄为"09-28 重写涉及的旧锚"（更早旧 SHA 既不在 map 内也不可达）。

- **F-230 (fix+test+docs, hygiene): 三号复审「登记档」收口 — L-3 两钉改仓内可执行 / N-1 文本钉转 AST / N-2·N-3 注释订正 / N-5 引用块断行 / N-6 死代码清理；N-7~N-10 登记**:
  **L-3（两枚钉结构性不可执行）**: 原 `tests/test_d1_d2_contracts_f220.py`
  读 `~/.claude/skills/feedback-log/SKILL.md`（机外资产）与
  `examples/sim-demo/.workbench/feedback/feedback_db.json`（未被跟踪档）——
  CI/干净克隆上 100% skip，等于没钉。处置: ①两字段分工改钉**仓内 fixture**
  `tests/fixtures/d1_feedback_contract.md`（判据载体入仓）；②落库扫描抽
  `_d1_scan_feedback_db()`，档不存在时回 `("absent", "D1-DATA-ABSENT")` 并由
  测试写 stderr —— "没有数据"从静默 skip 变成可审计输出；新增
  `test_scan_reports_absent_explicitly` 让该判据本身在 CI 咬合。
  **N-1（文本钉自我命中）**: `assertIn("hardfault_budget_s()", src)` 被
  `def hardfault_budget_s()` 自我满足。改用 AST `_called_names()` 判"存在
  调用"；变异枪实测 = 调用点改字面量 216（保留 def）→ 本钉转红，还原后绿。
  **N-2**: `hw_lease.release()` docstring 首行"解锁 → 关 fd → 清旁车"改为
  "清旁车 → 解锁 → 关 fd（F-222 改序）"，与实现及下方长注释一致。
  **N-3**: `hardfault_budget_s()` docstring 订正 runpy 理由——两者都执行
  模块级代码，真差别是 runpy 不进 `sys.modules`（前提=模块级零 IO，F-054）。
  **N-5**: `SENSITIVE_FINDINGS.md` 引用块内空行补 `>`，表格不再被截断。
  **N-6**: `runtime_common.py` CAS 认领处删除永不触发的 `except OSError`
  （`_lock_identity` 内部已把 OSError 兜成 None）。
  **登记（本单不改）**: N-7 `file_lock` 无超时 / N-8 `releases/*.json` 双写入方
  无共用锁 / N-9 CAS 依赖 `os.link` 硬链且失败静默 → 合一张"锁面收口"票；
  N-10 `rm_lookup --pins ""` rc=0。四项均入 README「已知限制」。
  验证: 全套 **1452** 例绿（`skipped=9`）= 基线 1451 + 净增 1（L-3 三例替换
  原两例：原 skill 钉移除、新增 fixture/absent/committed 三例）；ruff 全绿；
  N-1 变异枪亲放亲还、`git status` 还原后零改动。

- **F-231 (feat+test, backend): `capture.backend=uart` 复位方式可配置 — `esptool`（默认）/ `openocd` / `none`；STM32 工程不再被 ESP 专属参数拦**:
  背景: F-174 的 uart 采集后端把复位硬编码为
  `esptool --after hard_reset chip_id`，并对 `capture.chip` 做 ESP 白名单
  校验。这对 f103-body 的结构性不适配在于：它的证据线是 USART2→串口桥，
  复位应由 ST-Link/OpenOCD 做，而旧路径要么假报 chip 非法，要么把 STM32
  当 ESP 复位。
  处置: `cap_cfg["reset"]` 三选一（缺省 `esptool` 保持旧行为逐字不变）：
  1. `esptool` — 原路径保留（含 chip 白名单）；
  2. `openocd` — 复用 `openocd_runtime.reset_target`（`cfg=None` 走
     `resolve_openocd_cfg` 单一事实源），exe 取 `machine.json:openocd_exe`
     （与 capture_rtt/capture_semihosting/hardfault 同源）；缺键/异常收成
     可读 error，不让裸 traceback 穿透；
  3. `none` — 调用方已自行复位，直接采集。
  非 esptool 模式**跳过 `chip` 白名单**（ESP 专属参数不该拦 STM32 工程）。
  **消费面收口（本轮实测发现）**: `runtime_common.esp_backend_mode` 原先把
  `capture.backend=uart` **无条件**当 ESP 标记，而 verify 入口的 GAP-F-19
  fail-fast 正以它为闸——STM32 工程配 uart 采集会在任何构建/烧录前 exit 1，
  F-231 等于不可用（后端单测全绿也照不出这一层）。处置: 该标记收窄为
  "`reset` 缺省或 `esptool`"形态（`_uart_capture_is_esp`，取值归一
  strip+lower 与 esp_runtime 同口径）；`reset=openocd|none` 不再触发 ESP
  闸。老配置不写 `reset` 时行为逐字节不变；反向钉保留（不写 reset / 显式
  esptool 仍是 ESP 标记，混配 fail-fast 不松动）。
  **契约变更**: `.workbench/config.json` 的 `capture` 段新增可选键
  `reset`（`esptool`|`openocd`|`none`，缺省 `esptool`）——纯增量，旧配置
  零影响；`toolkit_min_version` **不上调**（同 F-229 口径：只增可选键，
  工程侧兼容闸门无需空转）。
  测试: `StepCaptureUartResetModeTests` 4 例（openocd 不调用 esptool /
  none 两者都不调 / 未知模式落白名单报错 / openocd 复位失败短路且错误可读）
  + GAP-F-19 两层 3 例（`esp_backend_mode` 单测两例：STM32 放行含大小写归一、
  老标记反向钉；`MixedConfigFailFastTests` 主流程一例：reset=openocd 时
  build/flash 真被调用且 stderr 无 GAP-F-19）。
  验证: 全套 **1459** 例绿（`skipped=9`）= 基线 1452 + 本单新钉 7；
  `ruff` 全绿。棘轮新增 3 处桩（`serial.Serial` / `time.sleep` /
  `time.time` 各 +1），按源出现点计数并带注（4 例复用同一 `_run` 组合）。
  **未亲验（诚实披露）**: `reset=openocd` 需 ST-Link 在位，本轮无硬件，
  仅单测覆盖；首次真机验收并入 f103-body 板窗。

- **F-232 (fix+test+docs, hygiene): 锁面收口 — N-7 有界等待 / N-8 发布记录共用锁 / N-9 CAS 归还失败不再静默（三号复审同族一张票）**:
  **N-7 无限阻塞**: `wb_common.file_lock` 原先只有 `blocking` 开关，阻塞态
  等锁无上限——持锁方挂起会把所有构建/写回一起拖停。处置: 新增
  `timeout`（默认 `FILE_LOCK_TIMEOUT_S = 30.0`），到期抛 `TimeoutError` 并
  **点名哨兵路径**。超时口径刻意**不降级**无锁执行：`state_write_lock`
  保护的是可再生 state.json（降级只丢一次更新），而 `file_lock` 保护的是
  config.json / 发布记录这类唯一事实源，无锁并发写=静默丢更新，宁可响亮
  失败。实现为统一的非阻塞轮询（Windows msvcrt 只锁一次、POSIX flock
  LOCK_NB），跨平台语义一致；`timeout=None` 保留旧无限等待作为显式选择，
  `blocking=False` 语义逐字不变。
  **N-8 双写入方无共用锁**: `releases/<tag>.json` 由 `release.py` G3 落盘
  （整份写）与 `release_audit.py --approve`（读-改-写）两处写入，各锁各的
  = 没锁（F-222 同族）。处置: 哨兵路径单点派生 `release_record_lock_path()`
  → `.workbench/releases.<tag>.json.lock`（落在 .workbench 根下，被各工程
  既有 `.workbench/*.lock*` ignore 行罩住，releases/ 保持"只有记录"）；
  `finalize` 的锁面罩住整段 G3 序列（记录落盘→复核→打 tag→必要时回滚），
  `approve_record` 罩住"读记录→审计→回填"整段。为防没抄 ignore 行的工程
  被自己的锁文件判成 foreign 而回滚，foreign 过滤同时豁免记录与哨兵两条
  相对路径。
  **N-9 归还失败静默**: CAS 第③步归还他人活锁依赖 `os.link`，FAT/exFAT/
  部分 SMB 不支持硬链时抛 OSError，与"目标已存在"共用同一个
  `except OSError: pass` —— 活锁被晾在 `.claim`、`lock_path` 空出，
  后续进程照常 O_EXCL 建锁 = 双持锁，且现场零线索。处置: 抽
  `_restore_claimed_lock()` 三分支——`FileExistsError` 让路（设计内，
  不告警）/ 其它 OSError 落 stderr 告警并走 rename 退路（先探目标不存在
  再搬）/ 成功删 claim。`state_write_lock` 改调此 helper（AST 形态钉防
  回退成手写 os.link）。
  测试: `tests/test_lock_surface_f232.py` 10 例（超时真跑计时 <5s / 报错
  点名哨兵 / blocking=False 回归 / lock_path 落点 / 哨兵不进 releases/ /
  两侧 file_lock 必带 lock_path（AST 形态钉）/ approve 真等共享锁（线程
  并发）/ 硬链不可用告警+退路 / 让路不覆盖活锁 / state_write_lock 走
  helper（AST））。变异枪三发实测: ①超时上限 +10s → 计时钉红（实测
  10.21s 未小于 5.0）；②approve 侧改回裸 `file_lock(rec_p)` → 并发钉与
  AST 钉双红；③归还失败改回静默 → 退路钉红；三枪还原后全绿。
  打桩形态: 首版用 `mock.patch("os.link")` 被 `test_stub_ratchet` 咬出
  A 式新增违规，改写为 F-184 钦定形态（模块引用替换
  `mock.patch.object(runtime_common, "os", _OsWithoutLink(...))`）——棘轮
  快照零变动。
  验证: 全套 **1469** 例绿（`skipped=9`）= 基线 1459 + 本单新钉 10；
  `ruff` 全绿。

- **F-233 (fix+test, cli): `--pins ""` 用法错误改回 rc=2 — 空值不再绕过分支落 help（三号复审 N-10，F-230 登记）**:
  **缺陷**: `rm_lookup.py --pins ""` 里空串是 falsy，`if args.pins and ...`
  整段分支被绕过，落到"无查询词 → print_help() → return"，进程退出码 0
  —— 一条敲错的命令看起来像成功。同脚本的 `--pins` 缺值（argparse 层）
  本来就回 2，唯独"给了空值"这一空档漏判。
  **口径裁决**: ① **显式给 `--pins` 但值为空串/纯空白 = 非法参数 → 2**
  （对齐 `release_audit` 已钉住的"用法/环境错误 → 2"）；② **未给 `--pins`**
  （`args.pins is None`）行为不变——无查询词仍 help + 0，"未给参数"与
  "非法参数"是两回事；③ **给了非空查询但查无此项仍 rc 0**（"查询无果不是
  错误"是 F-199 既定契约，不在本票翻动面）。
  **实现**: 判据收为 `_pins_query_invalid()`（只判"给了却等于没给"）；
  两处守卫——`main()` 在 **分支路由之前** 拦（否则 `--list --pins ""`
  会先跑 --list，非法参数被"同级互斥先执行前者"的提示盖过去仍回 0），
  `run_pins_mode()` 库面自守（函数直调路径，驱动先例 test_rm_lookup_pins
  不新增打桩）。
  **影响面**: MCP `rm_lookup` 工具的 `pins` 参数若传空串，现在得到用法
  错误而非静默 help；合法调用（不传 / 传非空）零变化。
  测试: `PinsEmptyValueUsageErrorTests` 6 例（库面空串=2 / 纯空白=2 /
  真进程空串=2 且 stdout 无"未入册"无 pin-mapping 头 / 真进程纯空白=2 /
  `--list --pins ""` 仍=2 / 回归钉裸调用 help+0）。变异枪两发实测:
  ①撤掉 main 拦截 → 2 红；②撤掉库面守卫 → 2 红；还原后 29 例全绿。
  验证: 全套 **1475** 例绿（`skipped=9`）= F-232 基线 1469 + 本单新钉 6；
  `ruff` 全绿。

## 0.8 — 2026-10-02（v0.7 无上下文对抗复审 H/M/L 整改十笔全闭 · 公开仓脱敏回归 + 全史身份碎片清洗 + addr2line 定位面两债清偿 + MCP --pins 接线 + stdout 泄漏两处清尾）

> 封袋定义: 自 v0.7 标签（commit 5099ef7, 2026-09-27）之后落入本账本的
> 全部账归入 0.8——含本节起手的 F-202~F-211（v0.7 无上下文对抗复审 H/M/L
> 整改十笔 + F-211 全史身份碎片清洗，共 11 commits；末笔 b8e22d4 系 F-211
> 前向修账，不另计账）。账目物理位置在版本史区块之后系追加式传统所致
> （F-092 单堆制），核对以 git 锚点为准、勿以本文件行位置为准（0.7/0.6
> 封袋注记先例同式；封袋不搬账=零删承诺）。
> 锚点口径: F-211 以 filter-repo 重写全史 461 提交，本文件内**一切重写前的
> 旧 SHA 均已失效**（含 0.7 注记所引 v0.6 锚 9828f9b，现行对应 fbf925d；
> 封袋时实测本文件 41 处 SHA 引用零可达）。核对 **09-28 重写涉及**的旧锚查
> `docs/history-rewrite-20260928-commit-map.txt`（旧→新对照，F-211 入仓件）；
> 更早（0.3/0.4 期）的旧 SHA 既不在该 map 内也不可达——按三号复审 N-4
> 口径如实收窄，不冒充可核对。

- **F-202 (fix+test, hygiene): 公开仓脱敏回归清洗 8 处 + 扫描钉三族扩面 (v0.7 无上下文复审 H-1)**:
  根因: F-175 自述回归缺口（"守卫只拦提交时点不拦叙述"）复发——09-19 后
  账目/规格/夹具再带私有工作区根路径 ×4（CHANGELOG F-200 节两处 + 样例
  工厂状态表两处）、本机用户名叙述 ×1（test_f200 _same_path docstring）、
  机器绝对路径 ×3（pclk_golden `_meta.cli` 两条 + arch-facts `source_root`
  + CHANGELOG F-178 节 Python 路径）；F-089 原钉单模式（仅旧工作区根一种
  形态）且只扫 .py/.md，.json 夹具/数据档面全漏。
  处置: 8 处中性化为 `<local-workspace>`/`<python>`/`<toolkit>`/
  `<local-checkout>` 占位——CHANGELOG 三处属**身份碎片隐私例外**：账目
  本体零删（封袋零删承诺不变），仅机器可识别片段占位，原文以 git 历史
  f9d0e6d 为锚，本条即留痕；test_source_hygiene_paths 扫描模式扩三族
  （旧工作区根 F-089 原式 / 私有工作区名路径形态 / 用户主目录用户名形态，
  后两族 chr 码构造防自扫描命中）+ 扫描面 +.json + 新增 CHANGELOG 身份
  碎片窄域钉（模式 1 账目豁免不含身份面——账目完整性不构成公开维护者
  私有布局的理由）。凭证面（token/私钥/内网 IP/非 noreply 邮箱）复审已
  实证全树+全史零命中，本票不涉。
  测试: test_source_hygiene_paths 4 例（三族 tracked 扫描 + 豁免最小性 +
  CHANGELOG 窄域）转绿；test_gen_pclk_param（金矩阵逐字节比对不受 _meta
  占位影响）/ test_ref_arch_facts / test_f200_panic_symbolize 随动全绿；
  全树敏感词复扫零命中。
- **F-203 (fix+test, robustness): rm_lookup/gen_periph main 入口 force_utf8_streams 收编 (v0.7 复审 M-2, F-195 T1 同族清尾)**:
  根因: F-195 修了 hardfault/handoff_guard/release_audit 三处 UTF-8 咒语
  缺失, 但 MCP 包装的 rm_lookup/gen_periph 未收编——mcp_server.run_planned_call
  固定以 utf-8 解码子进程输出, 中文 Windows (cp936) 管道下子进程写 GBK
  字节: `--pins CAN` 人读表头/未入册文案全 U+FFFD, JSON source 字段
  `web:DS5319:§3:...` 的 § 字节级损坏; gen_periph 生成代码中文注释同病。
  处置: 两脚本 main() 首行 `force_utf8_streams()` (F-157 收编版, 一行);
  生成文本/输出内容零变化 (只动编码不动内容, 黄金母版契约零扰)。
  测试: test_f195_robustness_misc 新增 ForceUtf8RmLookupPinsTests (人读面
  + JSON source 反查逐字) ×2 + ForceUtf8GenPeriphPipeTests ×1, 修前 3 红
  实录 (U+FFFD 断言), 修后全绿; test_rm_lookup_pins (22) /
  test_gen_periph (65) 零扰动。
- **F-204 (fix+test, robustness): --pins 载入面必需键校验 — 缺消费键显式点名 (v0.7 复审 M-3)**:
  根因: `load_pin_mapping` 只校验"条目是 dict", 消费面 `format_pins_result`
  直取 `row['function'/'column'/'source']` 三键——结构合法但缺键的档
  (手编/外来/半成品) 修前一路漏到 format 面裸 `KeyError: 'column'`,
  与本模块"显式点名, 禁裸 traceback"自述矛盾 (F-192 --recipe 同族,
  F-199 的 18 例测试无此形态); 仓内真档键全在, 属潜伏面。
  处置: 载入面逐条目校验 `_PIN_REQUIRED_KEYS` 三键, 缺键即
  `PinMappingError` 点名文件/外设.脚/缺键名 (F-198 T2 同式), CLI 报错面
  rc=1 Error 行; 真档消费零变化。
  测试: test_rm_lookup_pins 新增 2 例 (缺 column 载入面点名 / CLI
  rc=1 无 traceback), 真档过新门 20 例全绿。
- **F-205 (docs, readme): 测试口径与退役特性两处文档漂移同步 (v0.7 复审 M-1+M-4)**:
  M-1: README 快速开始节 "末行 `OK (skipped=1)` 即通过" 与任何可复现环境
  都对不上 (复审实测: 裸环境 skipped=21 / 维护者满配自述 skipped=6), 且
  "1325 例"依赖 make+arm-gcc 在场——样例工厂动态生成例 (样例数+MOCK 哨兵
  数) 在工具链不在场时**整类不出现而非 skip**。改口径: "例数与 skipped 数
  随环境变化, 末行 OK 即通过" + tests/test_sample_factory.py 模块注记写明
  缺席面机制 (类级 skip 只覆盖静态用例, 动态挂载分支整类缺席)。
  M-4: README 特性节"构建错误知识库自生长 (五重门控防污染)"与生态位第 6
  条仍把 Keil 期能力当在册特性——该能力已随 Keil 退役区拆 archive
  (verify.py/wb_common 自述, "五重门控"scripts/ 无对应实现), 结构节有诚实
  注记但两处未随动。改口径: "修复事件校准链 (feedback_db)" + 退役挂账
  形态说明, 与结构节对齐。零代码变化。
- **F-206 (fix+test, cleanup): 复审清尾捆 — esp elf 路径收容 / 死正则删除 / --pins 与 ref 档解耦 (v0.7 复审 L-1+L-4+L-5)**:
  L-4: `_symbolize_impl` 对 state.json 记录的绝对路径 elf_file,
  `os.path.join` 直接采纳 (workspace 收容被绕过, 可引仓外任意档进符号化;
  信息面只读无实害) — 加收容校验: normpath+normcase 后必须仍位于
  workspace 下, 越界/绝对路径 → `elf_path_escape` fail-soft 点名 (理由码
  封闭集 +1, 判据链零动); `..` 越界同式收容。
  L-1: `_FRAME_UNKNOWN_RE` 死代码删除 (定义后零消费, 与兜底分支语义重复;
  误删事故自纠一笔: 同块 _FRAME_SEG_RE/_FRAME_NO_DWARF_RE 为在用正则,
  提交前完整性核对恢复)。
  L-5: rm_lookup main 修前无条件先 `load_ref()` 再进分支 — ref 档缺失/
  损坏连带 `--pins` 不可用 (两数据面零依赖); 改 --pins 提前分流 (同级
  互斥语义不变), `--list/--recipe/--rel` 与 `--pins` 同给时 stderr 显式
  提示 (修前静默按序取前者)。
  测试: 4 例先红实录 (git stash 撤修实测全红) 后绿 — 影子 wb_common 注入
  load_ref 抛错真 subprocess (零 mock/patch, F-200 A6 假壳先例同式) /
  绝对路径与 .. 越界各收容 / 同给提示; test_rm_lookup_pins +
  test_f200_panic_symbolize 全绿。
- **F-207 (fix, test-hygiene): 全量套件 stdout 泄漏源定位与修复 (v0.7 复审 L-7)**:
  根因: CaptureTimeoutTests 两例直调 `verify._finish_capture_timeout(...,
  as_json=True)` 未接 stdout——库函数按契约打 verify 结果 JSON, 测试面
  漏到真实 stdout; 全量跑时因 stdout 块缓冲/父端摘要行时序差, JSON 在
  "OK" 摘要后才显形 (Python -u 无缓冲保序实测定位到 test 名)。
  处置: 两例 redirect_stdout 接住, 顺手把"as_json 输出面在 stdout"升级
  为断言 (assertIn capture_failed)——泄漏面从"没人管"变"有人钉"。
  库行为零变化 (真实调用面本就该打印)。定位方法注记: PYTHONUNBUFFERED=1
  + -v + stdout/stderr 同文件保序, 找 JSON 行号向上最近 test 名即漏源。
  测试: test_verify_failure_paths 27 例全绿, 全量跑真实 stdout 零 verify
  JSON 残留。
- **F-208 (fix+test, esp): addr2line 定位面两债清偿 — 版本语义比较 + 平台自适应工具名 (v0.7 复审 L-2+L-3, 收 F-201 遗留裁决)**:
  L-2: 多版本目录选择修前取版本段**字典序**最大 — esp-9.4.0 与
  esp-14.2.0 并存实测选中 esp-9 (字符串 "9">"14"); F-201 T3 遗留裁决
  "现网单版本无实害, 扩集须先改语义比较" 本票兑现: 数字段按数值比较
  (元组序), 无数字段 (-1, seg) 垫底, 同数值前缀由 seg 串行决胜 (日期段
  单调原钉行为不变); 跨命名方案 (esp-2022r1 年份制 vs 版本制) 数值序即
  所得, 不承诺跨方案语义序 (docstring 原边界保留)。
  L-3: `_ADDR2LINE_GLOB` 修前恒以 `.exe` 结尾 — POSIX 生产面 glob 恒空
  → `addr2line_not_found` (CI 绿由 addr2line_exe 注入面掩盖); 改平台
  自适应 basename (Windows .exe / POSIX 无后缀), 与测试假壳 _mk_fake_
  addr2line 的平台分支同源口径。
  测试: LocateAddr2lineTests 改语义钉 — 跨主版本反例 (esp-9 vs esp-14)
  修前红实录, 修后绿; _mk_tools 夹具与单版本断言随平台 basename 随动
  (POSIX CI 面对齐, 本机 Windows 仅能实证 L-2 先红, L-3 的 POSIX 红态
  由 CI ubuntu 实证); test_f200_panic_symbolize 40 例全绿, ruff 零告。
- **F-209 (feat+test, mcp): rm_lookup MCP 面补 pins 参数 — F-199 CLI 消费面进 MCP 注册表 (v0.7 复审 L-9 面滞后收口)**:
  根因: F-199 接线的 `--pins` CLI 消费面未进 mcp_server 注册表 (仅
  query/recipe/rel) — README 未承诺故非违约, 属"AI agent 第一接口"面
  滞后; 本票收口: rm_lookup 工具 += pins 参数 (string, --pins 旗标,
  上游 _no_leading_dash 白名单拒旗标注入, 与 query/recipe 同式)。
  随手补一笔 F-206 提示面缺口: 位置参数 query 与 --pins 同给按优先级
  仅执行 --pins, 修前 query 被静默忽略 — stderr 显式提示 (与
  --list/--recipe/--rel 同给提示同纪律)。
  测试: test_mcp_server +2 (pins 计划投影旗标对 / pins 旗标注入拒绝);
  test_rm_lookup_pins +1 (query+pins 同给提示); test_mcp_registry_shape
  快照随动 (schema histogram string 10→11, 无旗标快照零变化); MCP 面仍
  六工具。README MCP 节只列工具名不枚举参数, 无漂移面。
- **F-210 (fix, test-hygiene): stdout 泄漏同族清尾 — serial_log 四例 (F-207 延伸)**:
  F-207 定位方法复用 (PYTHONUNBUFFERED=1 保序): 全量跑另见 4 行
  `"status": "ok"` JSON 残留 — test_serial_log_record._run_log 直调
  `serial_log.main()` 且带 --json, 输出面漏到真实 stdout。帮手单点
  redirect_stdout 接住 (一改护四例), 断言面零变化。
  测试: test_serial_log_record 4 例全绿, ruff 零告; 全量跑真实 stdout
  零 JSON 残留。
- **F-211 (change, hygiene): git filter-repo 全史身份碎片清洗 + 两出库文件历史抹除 + commit-map 入仓 (v0.7 复审 L-6)**:
  背景: 复审 H-1 前向清洗只保未来——旧 blob (≤f9d0e6d) 仍含私有工作区
  路径/机器路径/用户名叙述; 根提交 machine.json (工具链本机路径) 与已删
  token_stats.py (模型计费语境) 也在全史可达。经维护者拍板执行全史重写。
  处置: `git filter-repo --replace-text/--replace-message` 八条规则
  (工作区根→<d-claude-root> · 另一私有工作区名→<local-workspace> ·
  解释器路径双形态→<python> · 工具安装路径双形态→<openocd-install> ·
  "用户名 <uid> 无短长名差"→"用户名(已脱敏) 无短长名差"; 源串一律按
  占位符指代, 规则条数与双形态配对关系未变)
  + `--invert-paths` 出库 machine.json 与 scripts/token_stats.py
  全史轨迹; 设计内保留项: 大写形式的工作区名叙述一处 (F-087 账目事实,
  当时判为"非路径非身份碎片"; **F-218-附四经拍板撤销该保留**——既然该词
  小写形态已定为脱敏规则的替换对象, 仓内即不得再存其任一明文形态, 保留
  即脱敏半截。此处与 F-087 标题两处均已占位化)。全部 461 提交 SHA 重写,
  **账本文内旧 SHA 锚点自此失效**, 新旧对照锚 =
  docs/history-rewrite-20260928-commit-map.txt (旧→新全量映射入仓);
  提交信息体内的 SHA 引用由 filter-repo 自动同步 (release(0.7) 信息内
  v0.6 锚已自洽); 重写前全史 bundle 备份于仓外 (%TEMP%,
  etk-pre-rewrite.bundle)。远端尚未 force-push——**GitHub 侧旧对象在
  GC 前仍可按旧 SHA 访问**, 彻底清除需 force-push 后联系 GitHub 支持
  或删库重建 (维护者决策面, 不在本票)。
  验证: pickaxe 八项敏感串全史全零 + machine.json/token_stats.py 全史
  零轨迹 + tags v0.2~v0.6 重写后完好 + 树净; 全量回归 1283 绿
  (skipped=21) + ruff 零告; 本票为 461 提交重写后的首笔新账。
- **F-218 (fix, regs-layout + release-gate): BKP DR_HI 静默前移一字修复 + 双钉; G1 外层超时罩过 idf 构建预算 (三号复审 H-1 + 对 F-215 的反驳)**:
  **BKP 布局 (三号复审 High-1)**: `examples/f103-common/f103_regs.h` 的
  `BKP_TypeDef` 把高密度的 `RESERVED13[2]` 写成单个 `RESERVED1`, 致
  DR11..DR42 整段**前移一字**: `DR_HI[0]` 落进保留区 (真值 0x40, 头里
  0x3C)、`DR_HI[31]` 落 0xB8 (真 DR42@0xBC), 实测 `sizeof`=0xBC (应 0xC0)。
  典型 B 类静默: 写保留区不报错, 备份域读回全错。**根因可考**——真值锚
  注释指向 `stm32f100xb.h` (值线), 该文件 BKP 定义到 CSR 即止, **根本没有
  DR11 之后的布局**, 按"CSR 后跟一个保留字"外推即得错值; 改锚高密度
  `stm32f103xe.h:246`。ref.json (DR11 绝对 0x40006C40) 一直是对的。
  旧钉没拦住的原因: 逐名比对跳过数组成员, 定点钉只钉了 RTCCR/CR/CSR。
  **补钉两枚 (均先见红再修)**: ①`CrossCompilerStaticAssertTests.PINS`
  加 `("BKP_TypeDef","DR_HI",0x40)`; ②新增 `SIZE_PINS` 数组成员**长度**
  钉 + `_size_assert_probe`——`offsetof` 只问起始偏移、逐名比对整体跳过
  数组, 于是 `DR_HI[32]` 被写成 `[31]` 时两道钉照样全绿, 长度根本无人
  过问 (评审未提, 本轮自查发现, 与 H-1 同源)。含 BKP 整体 0xC0、NVIC
  截断边界 0x3F0、CAN F 14 组。变异验证: 退回错布局两枚钉均转红。
  **G1 外层超时 (对 F-215 的反驳, 成立)**: F-215 将此耦合定性为
  "张冠李戴: idf.build_timeout 在 release.py 从未被引用"——引用关系属实,
  但耦合是**嵌套**而非引用的: 外层 600s 罩整个 verify 子进程, 而 verify
  内部 ESP 构建步预算 900s。`--rebuild` 对 ESP 是 fullclean+build, 合法
  耗时落在 600~900s 时内层未超而外层先杀, 报"verify 重跑超时"——把一次
  正常偏慢的构建误归为外层超时, 归因误导且无从分辨。修法
  `outer = max(600, timeout+60, idf_build_timeout+120)`; 判 `builder=="idf"`
  而非 `esp_backend_mode`——后者含 `flash.backend=esptool`/
  `capture.backend=uart` 两标记, 混配时亦为真, 但那两条路不走
  `step_build_idf`、无内层预算可罩, **抬错对象同样是错**。STM32 路径逐
  字节不变 (实测无 config / gcc / esptool-only / 坏值四种情形外层仍
  600s); 门禁侧读非数值 build_timeout 退回默认而非裸抛 (esp_runtime 侧
  裸抛 ValueError 仍是 F-174 T3 欠账, 本票不动)。
  **顺带**: 抽 `_Gate1OuterProbe` mixin 供 F-215/F-218 两组共用探针——否则
  多一处全局打桩要进 stub ratchet 豁免裁决, 棘轮快照零改动零新增豁免;
  订正 release.py 里 F-215 "从未被引用故无关"这句错判 (**未被引用 ≠ 无关**,
  正是误判源头)。
  测试: 全量 1372 绿 (skipped=9) + ruff 零告; 两处修复各自变异验证可拦。
  未修项留账见下条 (三号复审"明确未修")。
- **F-218-附 (doc, 诚实订正): SENSITIVE_FINDINGS「终验零残留」对当前树不实, 已改为分项现状**:
  该报告第 34 行「终验零残留」是对 F-1/F-2 两笔在 2026-09-01 处置时点的
  结论, 随仓演进已不再成立, 但正文未随之更新——**文档在陈述一个不成立的
  结论, 比残留本身更危险**。本轮实测当前工作树 (被跟踪文件) 分项现状:
  ① **用户名 F-1: 仍为零** (结论成立);
  ② **工作区根路径 F-2: 原 1 处, 本轮已脱敏** (在 F-211 条目内: 那里
  记载 replace-text 规则时把待替换的敏感串本身写了出来。**该处并非遗漏,
  而是落在 F-202 显式豁免面内**——`test_source_hygiene_paths.py` 的
  `EXEMPT_FILES={"CHANGELOG.md"}` 对模式 1 豁免, 理由是 F-069 记账纪律
  「以本段为准/不改旧段」、事后擦写会断证据链。本轮**经维护者拍板推翻该
  豁免并完成脱敏**, 理由是同一文件 22-24 行的原则「账目完整性不构成公开
  维护者私有工作区布局的理由」与豁免条款自相矛盾, 实现应向原则看齐。
  脱敏后规则条数/双形态配对/461 提交重写/commit-map 锚等账目事实**一字未
  损**, 源串改由占位符指代。**注意: 模式 1 在 CHANGELOG 中现已归零, 该
  豁免条款自此不再被任何内容触发**——见下方待办, 是否收窄豁免待决);
  ③ **工具链安装路径 (F-2 范围外, 原报告未覆盖)**: `machine.json` 未被
  跟踪 (已 gitignore, 符合预期); `scripts/svd_to_json.py:16,445,462` 原
  硬编码 Keil Pack 安装路径三处, **本轮已改为 `<keil-pack-root>` 占位**
  (三处均为 docstring 来源清单 / stderr 提示文案, 非配置项亦非功能路径,
  故不抽 machine.json——本机工具链路径的唯一合法源已是 machine.json,
  提示文案无需引入新配置面)。
  定性: ①②为 PII/信息暴露级, ③为工具安装路径暴露, 均非凭证级泄漏
  (凭证类 12 项模式仍全零, 该结论未受影响)。
  **本轮续做 (F-218-附三)**: 模式 1 豁免经拍板**收窄为空集**并补钉——
  `EXEMPT_FILES` 由 `{"CHANGELOG.md"}` 改为 `set()`, 断言同步改钉空集。
  理由: ①脱敏后模式 1 全仓 (含 CHANGELOG) 零命中, 豁免已无触发对象,
  留着即死条款; ②F-202 原豁免理由「事后擦写会断证据链」**未被证实**——
  实测账目完整性未受损 (规则条数/双形态配对/461 重写/commit-map 锚全
  保留), 而豁免本身与本文件「账目完整性不构成公开维护者私有工作区布局
  的理由」原则冲突。**现账目段与普通文件同标准**: 日后任何账目段写机器
  路径即红。变异验证: 豁免改回 CHANGELOG → 空集钉转红; CHANGELOG 内
  塞裸工作区根 → 主扫描钉转红 (**撤销前该处被豁免罩着必绿**)。
  **反向开门票**: 若未来确需为某文件开模式 1 豁免, 须在本表追加并**同时
  记账推翻 F-218 撤销决定的理由**——撤销豁免与新增豁免同属显式决策, 均
  不得静默。
- **F-218-附四 (doc, 三号复审新发现): 撤销"大写形式工作区名"保留项 — 全仓清零该词明文**:
  三审对照四笔整改后提的唯一新发现: F-211 段脱敏后, 段内「设计内保留项」
  声明的大写形式私有工作区名仍以明文留存——**而该保留项的原始理由
  ("非路径非身份碎片", F-087 时代口径) 与 F-218-附二推翻模式1豁免所用的
  同一条原则直接冲突**。这不是漏网, 是推翻豁免时未顺手覆盖到的角落。
  处置 (经拍板, **两处**): ①F-211 段保留项说明占位化(保留"曾保留一处、
  现已撤销"的账目事实, 不断言"从未保留"); ②F-087 条目标题占位化为
  `<external-audit-platform>`, 保留其**审计来源角色**(派单平台暂不可用)。
  **WB-B1 / 简报 WB-20260909-01 等批次代号刻意保留**: 核对全仓 23+18+11+
  9+8+4 处 WB- 编号为审计批次编号体系(日期式/分类式), 属对账本可追溯性
  的事实记录, 非身份碎片——与"裸提工作区名"不同层, 不在脱敏范围。
  自查抓到一处自污染: 首次改写时我在撤销说明里复述了该词的规则映射形态,
  等于本段自己成了新的明文残留——已改为"该词小写形态已定为脱敏规则的
  替换对象", 不复述。**这正是 F-218 教训三(写"已脱敏"说明时复述待脱敏
  串 = 自污染)的当场复发, 距写下教训不足两轮。**
  终检: 该词大小写+模糊形态全仓零命中; 四类机器路径仍全零; 编码零替换
  字符。**注: 模式 2 (私有工作区名) 至今无机检能力**——`_PRIVATE_WS_PATTERNS`
  为空表, 任意仓名无通用形态, 已在测试模块登记为已知缺口。本笔靠人工复审
  发现, 属该缺口的一例实证, 不因清零而假装缺口已闭。
- **三号复审「明确未修」清单 (F-218 结案留账, 供下轮选做)**:
  ① `gen_adc` CH16/17 缺 `CR2.TSVREFE` — `gen_periph.py` 本轮零改动,
  未修未入账 (上轮建议立项); ② README 信任边界 ("勿对不受信工程跑
  verify / MCP run_verify") 未加; ③ 路径残留见上条 F-218-附;
  ④ D 档六条弱点的**现状 (F-219/F-221/F-222 三轮收口)**: `gcc_build`
  config RMW 无锁 / mcp stdin 未接 DEVNULL **F-219 已修**;
  `feedback_db` PASS 灌水与 `release_audit` 退出语义两条**经影响面评估后
  撤案/改判**, F-221 补上机检钉; **hardfault 层 2 预算错配与 `hw_lease`
  meta 旁车竞态两条由四审查出"上轮只做了一半"、F-222 补齐本体**
  (详见 F-219 与 F-222 两条)。**D 档六条至此全部有结论, 无悬空欠账。**
  另注: F-213~F-217 已于 **F-220** 补入本表 (见下四条), 兑现本条承诺;
  skipped 24 vs 上轮 21 的差额为本机缺 host gcc 的 3 个运行探针 (交叉
  编译路径已补位)。

- **F-219 (fix+docs, 四笔): gen_adc CH16/17 补 TSVREFE + README 信任边界 + D 档三条纯代码修复**:
  ① **gen_adc CH16/17 缺 `CR2.TSVREFE`**: 旧版 `CR2 = 1` 只置 ADON,
  CH16(VREFINT)/CH17(温度传感器) 内部通路未使能 → **转换照常完成、EOC
  照常置位、读回恒 0**(B 类静默)。真值锚官方 `stm32f103xe.h`
  `ADC_CR2_TSVREFE_Pos=23`; 且**F1 无独立 VREFEN 位**(官方头文件零命中,
  ref.json 位登记一致) → 改 bit23 而非补一个不存在的 VREFEN(按 F2/F4
  惯例补之即凭空写位)。外部通道 CH0~15 逐字节不变, 各有钉。
  ② **README 信任边界 (L-3)**: 核实 `gcc.project` 决定跑哪个 Makefile
  (可含任意 shell recipe)、`capture.sim.exe` 直接是任意二进制 → 对不受信
  工程跑 verify/MCP `run_verify` **等同于以调用者权限执行对方指定的任意
  命令**, 设备锁/bounded argv/白名单**均不覆盖此条**。写为 MCP 节下独立
  小节 + 机制表; 配 4 例钉, 含**反向过期钉**(gcc_build 若不再读
  `gcc.project`, 该节表述即失效转红, 防文档陈旧吓人)。
  ③ **D3 `gcc_build` config RMW 无锁** → 新增 `wb_common.file_lock`
  跨进程 OS 级字节锁。**原子写只防撕裂不防丢更新**: 两进程各自 load 旧值、
  各改、各 `os.replace`, 后写覆盖先写。锁走 `<target>.lock` 旁路哨兵
  (**不锁目标文件本身** —— replace 换 inode, 锁随之失效; **哨兵不删**
  ——删了并发者各建新 inode 互斥失效)。互斥性用 **6 个真进程**验证丢更新,
  不用 mock。
  ④ **D5 MCP stdin 未接 DEVNULL**: server 跑在 stdio transport 上, 其
  stdin 是 JSON-RPC 帧通道; 子进程继承后任何 `read()` 会**吞掉下一个请求
  帧**, 表现为 client 无响应而错栈指向"工具超时"。有 stdin 通道时仍走 PIPE。
  ⑤ **D6 `hw_lease` meta 截断写** → 改走 `atomic_write_json`。截断写窗口内
  读者可读到半截 JSON, `_read_meta` 捕获后返 None —— 而**"读不到 meta"在
  本模块的语义是「无人持有」**, 故并发获取期间 `holder_info()` 会把真实
  持有者误报为无人, 冲突提示失效(最坏: 两进程都以为对方没持有而双双写入)。
  **D4 hardfault 层 2** 预算显式化 + 超时哨兵见 **F-222**(四审查出上轮
  只做了显式化、错配本体未修)。
  测试: 新增 30 例; stub_ratchet 新增两处 B 式打桩按纪律登记入快照
  (计数 2, 已注明是哪个测试方法共用), 未改判据、未用豁免。
- **F-222 (fix, 四审新发现三件): verify 层2 外层预算错配本体 + hw_lease meta 删除时序 + save_skill_section 补锁**:
  四审对照 F-218~F-221 后提三件, **全部核实为真**。共同病灶:
  **账目按"我改了什么"写, 不按"缺陷的本体在哪"核** —— 于是"改善了一部分"
  被记成"已修复"。这与 F-221 那次 D1 误判同族, 但那次是**判断**层面,
  这次是**记账**层面。
  ① **D4 错配本体 (四审唯一实质项)**: F-219 只把 `hardfault.py` 内的
  3×60+2×3=186s 显式化为 `OPENOCD_DIAG_BUDGET_S`, **却没动
  `verify.py:1279` 的外层 `timeout=60`** —— 于是**在 verify 链路里层 2
  必然被外层掐死在第 1 次尝试**, 3 次重试从未跑到第二遍; 改善只惠及独立
  运行 `hardfault.py` 的场景。账目却写了"已修复"。**属实**。
  修法: verify 层 2 的 `timeout` 改 `max(60, hardfault_budget_s())`, 引用
  常量而非重写 186(两处各写一份必然漂移)。预算取值用 `runpy` 读常量而
  **不 import**(import 会执行模块级代码且污染 import 缓存), 读不到退兜底
  186 并配钉防副本漂移。
  ② **B8a meta 误删竞态仍在**: `hw_lease.py` 解锁后**无条件
  `os.remove(meta_file)`**, A 释放与 B 写新 meta 交错时会删掉 B 的旁车。
  账目"meta 旁车竞态已修复"比修的宽(只修了截断写)。**属实**。
  **修法与首版不同**: 我第一版是**整行删掉 `os.remove`**, 被既有
  `tests/test_hw_lease.py` **打回 5 例** —— 因为 `holder_info()` 以
  「meta 存在」判定「有持有者」(多处断言 release 后旁车已清), 留着会让
  **陈旧 meta 冒充活锁**。既有契约是对的, 错的是**删除时机**。
  改为 **`os.remove` 移到解锁之前**: B 只有在 A 解锁后才可能 acquire,
  而 A 的删除已在解锁前完成 → 不存在"A 删在 B 写之后"的交错。
  **教训: 我第一版的"修法"把自己的推断当成了缺陷本体, 没查既有契约** ——
  与 D1 那次同型, 但这次既有测试直接把它挡住了。
  ③ **`save_skill_section` 对 config.json 的 RMW 仍无锁**: 与 D3
  **同一目标文件**的同类竞态, 四审"同类残留顺带一提"属实。已收编:
  `runtime_common` 从 `wb_common` 导入**同一把** `file_lock`(锁必须按目标
  文件由**全部写入方**共用, 两处各加各的等于没加)。F-020 损坏拒写契约
  不回归, 有钉。
  补钉 `tests/test_f222_fourth_review_fixes.py`(10 例), 变异验证三处各自
  转红(D4 退回 60s / B8a 退回 unlock-then-remove 旧序 / save_skill 去锁)。
  **形态钉的踩坑记录(值一条)**: 三处形态钉首版全部**假红**——断言字符串
  命中了我自己写的**说明文字**。依次踩了四个坑: ①文本扫描命中注释;
  ②手写字符串扫描把字面量 `"meta_file": meta_file` 误判成注释起点;
  ③改用 `tokenize` 后 `" ".join` 抹平行结构致 split 失配; ④只取 `lineno`
  丢掉多行调用的**续行**(`timeout=max(...)` 正在续行上)。最终用 **AST
  按 `lineno..end_lineno` 取整段 + 查调用节点**。**教训: 形态钉必须查语法
  树而非文本**——文本搜索对"文档解释代码"的仓天然误报。
  全量 1423 绿 (skipped=9, 基线 1413 + 10); ruff 零告。
- **F-221 (test, D1/D2 契约): feedback_db outcome 语义与 release_audit 退出码补机检 + D1 撤案纠错**:
  F-219 留账的 D 档最后两条。经**影响面评估后两笔都只补钉、不改行为**,
  且D1 的原指控被证伪并撤案。
  **D1 撤案 —— 「PASS 事件灌水」不成立**: `update_calibration`
  (`feedback_db.py:237-242`) 只认 `fixed`/`still_broken`/`false_positive`
  三个归宿类取值, `pass`/`fail` **落不进任何计数器**; `by_pipeline`
  计数(`:189-190`) 只看 pipeline 名不看 outcome; 落库文件
  `examples/sim-demo/.workbench/feedback/feedback_db.json` **未被跟踪**
  (`.gitignore:47` 命中), 既有 7 条事件 `outcome` **全为 `fixed`, 零条
  `pass`**。**无数据可迁移、无自动化消费方、无灌水路径。**
  我此前判断「改则动既有落库数据、需重算校准」**是错的**——错因是
  **没读 feedback-log skill 就下结论**: skill 明文要求
  `verify_result: "pass"` 与 `outcome: "fixed"` 配对出现, 即
  **`pass` 是 `verify_result` 字段的取值(验证结果), 而 `outcome` 是另一个
  字段(诊断归宿)** —— 我把两个字段的取值混为一谈了。这是本仓「没核实就
  断言」病灶的第四次复发(F-215 二手摘要 / F-216 推断当实测 / F-217 H-4
  措辞升级), 但**最轻**: 未造成代码伤害, 只是差点让错判进账本。
  **根因与前三笔同: 凭字段名猜语义, 不看消费方。**
  补钉(钉语义分工, 防后续改坏): ①真跑 `update_calibration` 喂
  fixed/pass/fail/未知值, 断言**只有 `fixed` 进 `entry["fixed"]`**
  (行为钉, 非源码断言); ②真跑 `log_event` 断言 `by_pipeline` 计数与
  outcome 无关; ③钉住 `pass`/`fail` 与归宿类**不重叠**; ④钉住 skill
  实际用法同时记两个字段(分工前提); ⑤钉住落库数据零条 `pass`
  ——若将来真出现, 本例转红提醒**重新评估而非沿用撤案结论**。
  复核中另发现 `valid_outcomes` 含第七个成员 **`reported`**
  (`feedback_db.py:157`, fresh_check 已交付语义), 已补入测试取值域。
  **D2 补钉 —— `warned → 0` 是有意设计, 非疏漏**: `release_audit.py:32`
  **已明文声明**「0 = clean/warned, 1 = 存在 fail 项, 2 = 用法/环境错误」,
  但该契约**零机检**——只活在注释里, 改代码前不会坏、改之后也不会被发现坏。
  故钉而**不改**: 五例覆盖 `warned→0`(核心, 防后人误当 bug 改掉)/
  `failed→1` / 用法错误`→2` / approve 成功`→0` / approve 失败`→1`。
  **退出码走真子进程而非 mock sys.argv + 直接调 main**: ①`sys.argv` 是
  stub_ratchet 判定的 B 式全局打桩(新增即红), 本组不新增该欠账;
  ②退出码本是**进程级**契约, 直接调 main 拿到的是 return 值, 与
  `sys.exit()` 后的实际 code 之间隔一层包装, 恰是D2 这类"退出语义"
  问题的要害所在。
  变异验证: D1 令 `pass` 计入 `fixed` → 红; D2 令 `warned` 退 1 → 红。
  **仍未修**: 若将来真要改 `warned` 的退出码(例如让 warn 也阻断发布),
  须先裁决影响面(有无外部流水线消费该码)再动, 本组钉会随之更新。

### 0.8 封袋后补账 — F-213~F-217 (F-220, 2026-10-04)

> **补账说明**: F-213~F-217 五笔于 2026-10-03 合并入 master
> (区间 `15d9980..bf230f6`, **16 commits**, 21 文件 +1675/−122), 当时按
> 「release 封账」惯例未即时入表; F-218 那笔顺带做了两件事后, 此处补齐。
> **事实一律 git 亲取**(commit 区间/diffstat/CI run 锚), 不抄记忆。
> 复审发现数按各票处置当轮记录, 与记忆条目交叉核对后一致。

- **F-213 (fix, examples): 三处结构体布局纠错 + 四样例逻辑错 + 流水线三纪律缺口**:
  `795e8b5` + `c1dde3d` 两笔, 8 文件 +229/−70。
  **三处手写结构体与真值不符**(`f103_regs.h`): NVIC 五数组连续排列 →
  补四段保留间隙 (ICER 原落 0x20 应0x80 / IP 原落 0xA0 应 0x300);
  CAN 滤波器区 −0x20 且组数 28 应为 **14**(只修偏移的话 `F[28][2]` 会从
  0x240 铺到 0x2FF, **越过外设末端 0x70 字节**, 把静默错位换成越界踩踏);
  BKP 的 RTCCR-CR-CSR 归位到 DR10 与 DR11 之间 (不在 DR[42] 之后)。
  典型 B 类静默: 真机写保留区不报错, 而 host mock 以同一错布局重定向静态
  内存, **结构上无法自证**——正是本仓要消灭的失败模式。
  **四样例逻辑错**: can/rtc/iwdg 三例 + F-087 同族的 gen_gpio 上拉实为
  下拉、gen_systick delay_ms 永久挂死、gen_adc 无 ADCPRE。
  **流水线三纪律**: 脱敏口径 (chr 码自证 → 形态匹配)、陈旧锁回收改真 CAS
  (记 st_dev/st_ino → rename → 校验搬走的正是那把 → `os.link` 原子归还;
  `os.replace` 是无条件移动不是 CAS)、G1 外层超时不得由采集超时支配。
  真值锚 CMSIS `core_cm3.h:340-355`(NVIC) / `stm32f100xb.h:178-194`(BKP)。
  注: F-213 的 BKP 布局**只修对了一半**——DR11 之后的外推锚错了文件族,
  由 F-218 补齐(见该条), 属同一区域的二次缺陷。
- **F-214 (test+fix, ci): 结构体偏移断言钉 + CI 假绿根治 + 口径归一层**:
  6 笔, 含 `2c1714c` 新增 `tests/test_struct_layout.py` (429 行)
  与 `b07a293` 误提交嵌套克隆的清退。
  钉法: 生成 C 片段用 `offsetof()` 取**编译器的答案**再与 ref.json 比对
  (解析 C 语法会在多行声明/数组维度/嵌套结构体上出错, offsetof 不会)。
  **口径归一是本钉头号成本**: ref.json 与头文件非同一表达口径, 朴素比对
  自带 **48 个假阳性**(该数在 F-213 首笔 `795e8b5` 提交信息里即已点出并
  声明"需先做基址/键名归一, 否则另批", 本票正是那"另批")——四类差异
  (BKP 基址 +4 / CAN 剥 `CAN_` 前缀 / GPIO 只用 GPIOA / TIM 只比两侧
  共有成员) 各带出处集中声明。
  **CI 假绿三连坑**: `test_real_repo_contract_fixtures_stable` 连红三轮,
  每轮失败形态都不同—— ① `invalid object name 'master'` (actions/checkout
  在 PR 上只检出 PR 分支, 而 oracle 硬编码 `git show master:<path>`)
  ② 改了测试侧 oracle 没碰产品侧, **失败换了个脸** ③ 仍只改测试侧,
  根在 `doctor._detect_default_branch()`。真根链三层缺一即断: 产品侧
  fail-silent(探测失败返 `"unknown"` → oracle 静默返空 dict → 漂移检测整段
  消失无痕迹) + CI 浅克隆无 `origin/HEAD` + **引用名 ≠ 分支名**
  (`refs/remotes/origin/master` 存在但 `master` 不存在, 我返了裸分支名丢了
  "远端"限定)。**该比对在 CI 上从未真正执行, 是长期假绿**——是我开 PR 才暴露。
  CI 动作全锚 40 位 SHA (F-181/L-2), 只锚定不升级。
  事故: `git add -A` 把 CI 模拟用的嵌套克隆 (`ci2/` `repo/`) 当 **gitlink**
  带进 `20e6edf`, git 只warning 没拦住 → `b07a293` `git rm --cached` 清退。
- **F-215 (fix, 订正 F-213 三处): IWDG PR=7 / G1 外层超时 / 锁回收 CAS / 门面恒真**:
  5 笔。三处 High: ①据二手摘要判定 `IWDG PR=7` 是 Reserved 并**钉成回归
  测试**, 经 RM0008 Rev 21 表 96 原文复核 `PR=7` 是 `/256` 的冗余别名无
  `/512` —— **把错误结论钉成断言比不改更坏**, 它会阻止未来正确的修复;
  ②G1 的 `--timeout` 是**采集超时**不是总预算, `outer=timeout+60` 把默认
  路径上限从 600s 收紧到 70s, 反向回归 (注: 该处耦合的另一半——外层罩不过
  内层 ESP 构建预算——由 F-218 补齐); ③`_parse_header_members` 三处缺陷
  叠加只捕获每个结构体首成员, 19 条断言全是"首成员偏移 == 0x00"而
  **任何 C 结构体首成员偏移恒为 0**, 19 → **178 条可比**。
  连带修出结构体 `DR2[32]` 与 ref.json 的 `DR2`(第二个备份寄存器) 撞名,
  按名比对把数组首元素错配到 `DR2`(0x4) 上 → 改名 `DR_HI`。
  **规律: 提高比对能力会立刻暴露此前被掩盖的数据问题——修工具本身往往连带
  修出一批真实缺陷。**
- **F-216 (fix, verify): 统一异常信封 + 期望正则烧录前预编译校验**:
  `7a5e43f` 一笔, 3 文件 +300/−2。异常路径 (ESP 配置缺失 / `--project`
  指错 / legacy 非法正则) 此前绕过失败信封, 裸 traceback。
- **F-217 (fix+test, verify): 复审返工 C-1 假防线 / C-2 绕过信封 / H-4 错误叙事 + 测试污染根治**:
  `a3550ff`(2 文件 +238/−98) + `bf230f6`(1 文件 +33/−3), 合计
  2 文件 +271/−101。
  **C-1 是假实现**: manifest 侧我读 `manifest.get("items")`, 而真实 schema
  是 `expectations` (`expectations.py:184` 强制 "须为含非空 expectations 数组
  的 JSON 对象") —— 实测真实 schema + 坏正则
  **未被拦截**, 只有我发明的 `items` 形态才被拦。修法不是改键名而是
  **删掉手写解析、复用 `load_expectations()`** (既有单一事实源, 已含正则判据);
  我那 141 行有相当一部分在重复实现别人已有的东西, 而且实现错了。
  **C-2 新分支的 `sys.exit(1)` 绕过我自己刚建的信封**: `SystemExit` 被
  `main()` 的 `except SystemExit: raise` 显行放行, 结构上够不着; 实测
  `--json` 下 **stdout 零字节**——正是本单要消灭的"最该报错时机器可读性归零"。
  **H-4同一个病第三次复发**: 我在commit 里写"实测最糟形态: 裸 traceback
  且**退出码 0**", 用 `git show 153ef96:scripts/verify.py` 实跑三种变体
  **全部 EXIT=1** —— 与F-215 High-1(二手摘要当权威)、F-216 是同一病灶:
  **没核实就断言, 措辞从"二手"变成"实测"但病灶相同**。
  **测试污染**: 新测试一直往**真实仓库**写 `last_failure.json`。根因是
  `wb_common.py:11` 的 `TOOLKIT_ROOT` 由**脚本自身路径**推导, cwd 隔离无效、
  TMPDIR 无效 → 唯一干净解法是**复制 scripts/ 树到沙箱再跑子进程**;
  加污染钉后**立刻抓到我自己**(第一版只加 cwd 隔离时仍被写)。

**区间 CI 锚**: `153ef96` run `37117783272` 10/10 绿 / `bf230f6` run
`37130097154` 全绿。**仍缺真机验收**——can/rtc/iwdg 的修复只经真值锚 +
反汇编 + 变异枪 + 对抗复审, 未过真机或 QEMU; B 类修复的最终闭环仍需板窗
(与 v0.8 tag 归 G0.5 一并排期)。

## 0.7 — 2026-09-27（净仓换血转公开 + ESP 三后端闭环与发布链收口 + 样例工厂二期 + KB 数据面全量修复 + 护栏棘轮与外派 14 单·整批复审两轮）

> 封袋定义: 自 v0.6 标签（commit 9828f9b, 2026-09-15）之后落入本账本的
> 全部账归入 0.7——含本节起手的 F-173~F-177，与**文末 09-19 起的日期账群**
> （F-170 提前行权 / 样例工厂两期 / F-178~F-201）。账目物理位置在版本史
> 区块之后系追加式传统所致（F-092 单堆制），核对以 git 锚点为准、勿以
> 本文件行位置为准（0.6 封袋注记先例同式；封袋不搬账=零删承诺）。

- **F-177 (fix, capture): uart 采集在 CH340/CP210x 桥接板上 0 行——开口即释放 DTR/RTS (2026-09-19 凌晨, 初代 esp32 补票真机钓出)**:
  根因: pyserial 打开串口默认断言 DTR/RTS; 初代 ESP32 开发板的自动下载
  三极管电路把该断言组合等价于把 EN 拉低——芯片被按在复位里过完整个采集
  窗, build/flash 全 OK 而 `lines=0` 静默 FAIL。F-174 未触达: S3 试点板
  同为 USB-UART 桥(补票时枚举 VID:PID=0403:6001, FTDI; 原判"原生 CDC"系
  凭记忆"USB 直连"措辞推断, 勘误见下), 该桥电路对 pyserial 断言双线组合
  不拉低 EN——真机实证旧代码在该板上一向有行; 踩坑是 CH340 板的极性组合
  恰好相反。真机诊断两段同口实验: A 默认开(=verify 当时行为) 4s 0 行 →
  B 释放 dtr/rts 后 63 行自 `rst:0x1 (POWERON_RESET)` 首行起。
  处置: `step_capture_uart` 开口后立即释放 DTR/RTS, 不支持设控制线的设备
  吞掉(CDC 无操作)——桥接板"断言→释放"本身就是一次 POWERON 复位, 顺带
  给出确定起点(两次真机复验均 72 行自首行收齐)。
  测试: 执行序钉(open→dtr=False→rts=False→首 readline, 撤旧代码红/新代码
  绿) + CDC 不支持容错钉; 全量 906 绿 + ruff 零告。
  真机复验: esp32-hello 连续 2× 全链 PASS(72 行/次, 双 expect 命中;
  `chip_id` 在初代片上 "ESP32 has no Chip ID. Reading MAC instead." 为
  预期回落, rc=0 不断流程)。
  S3 真机回归 ✅ **同日补票闭合**(09-19 板到): esp32s3-hello verify 2×
  PASS, 74 行/次双 expect 命中——F-177 对两种桥电路极性均实证兼容。
  教训两笔(承 F-174 口径): ① **同一后端的下一芯片族≠同一电气特性**——
  capture 类代码"真机验过"只对那块板成立, 第二块板补票才兑现路径覆盖;
  ② **电路层结论以现场枚举(VID:PID)为锚**——"USB 直连"措辞不是电气通路
  证据, 本票初判"S3 原生 CDC"即因此出形, 登记别太乐观再兑现。
- **F-176 (fix, CI): coverage-gate 缺 requirements 安装——F-174 合入即现形**:
  根因: F-174 分支未推过, 其测试从未在 CI 跑; `step_capture_uart` 内部
  `import serial` (pyserial, requirements.txt 声明件), 本地"已装环境"全绿而
  coverage-gate (F-084 设计只装 coverage) 连爆 3 例 ModuleNotFoundError/断言
  漂移。处置: coverage-gate 补 `pip install -r requirements.txt`——**套件跨 job
  等价**优先于最小安装 (unittest 四金丝雀本就装 requirements, 棘轮/失败面不该随
  job 依赖差异漂移)。教训重演 F-164 口径: **分支"本地全绿"≠"CI 全绿"**——新增
  依赖面的分支, 合入前应经 draft PR 让 CI 真跑一次; 至少台账显式标注"CI 未验"。
- **F-175 (chore, 仓级): 脱敏换血与转公开 (2026-09-18, 秋招准备)**:
  公开前全仓复检发现——09-01 两轮重写后, 新增提交把 `<user-home>` 绝对路径带回
  CHANGELOG 引文与 docs 计划 (F-2 纪律回归, 防回归缺口: 守卫只拦提交时点不拦
  叙述), 且 10 个 commit 以个人 QQ 邮箱为 author (署名漂移)。处置: filter-repo
  多 pass——`--replace-text`(blobs/paths) + `--mailmap`(旧邮箱必须 `<old@x>`
  尖括号形态, 裸地址静默整行忽略) + `--message-callback`(实测本版本 replace-text
  不覆盖 commit message; 回调变量名是 `message` 非 `msg`, 写错即 NameError 崩
  fast-import)。全部失败形态零报错——**执行日志绿不是判据, blob/message/身份
  三通道独立复扫才是** (322 revs 复扫零命中收口; ghp_/github_pat_ 命中系
  SENSITIVE_FINDINGS 模式表自身, 良性)。重写后全量 898+6 绿 + 真机中性背书
  (esp32s3-hello status=ok, post_reset=skipped, F-174 台账)。
  ⚠ **新坑记录 (filter-repo 第四坑)**: `refs/pull/*/head` 不可变——9 个已合并 PR
  把重写前旧历史钉死原仓, force-push/删分支均无法触及, 公开即成挖掘通道。处置经
  用户批准: **净仓换名**——旧仓改 `embedded-toolkit-legacy-archive` (私有归档),
  新建同名仓承接干净历史 (master+5 tags+5 Releases+14 topics 搬运), README 徽章
  路径零变更, CI 当日绿, 2026-09-18 转 Public。凡有 PR 历史的仓转公开前, 先
  `git ls-remote | grep refs/pull` 评估, 别等收官才发现。
  证据链: 重写前全量 commit 图 bundle 备份 (维护者 archive 区登记, 旧短 hash 账目
  一律以其为回放映射源); 复检报告在维护者 reports/ (仓外)。

- **F-174 (feat, 合入收口 2026-09-18): ESP32-S3 最小闭环——三后端 idf/esptool/uart**:
  09-16 板到唤起 [[multi-mcu-tooling-roadmap]] (决策史见 esp32 挂账记忆)。新
  `scripts/esp_runtime.py` + verify 三派发点各加一分支 (`builder=idf` 经 idf.py
  build / `flash.backend=esptool` 经 idf.py flash, flash_args 单一事实源 /
  `capture.backend=uart` esptool chip_id 确定性复位 + pyserial 定时窗);
  **缺省路径逐字节回归钉**全绿 (不配置 = 行为与今日完全一致, F-150 先例同构)。
  - 真机: esp32s3-hello 全链双 PASS (74 行 capture, expect 双靶命中) + 负路径 4/4
    (错 port/错 expect/占口/panic 标记); 真机钓出 host 不可见 2 真 bug——Git Bash
    的 MSYSTEM/MSYS 继承被 IDF export 拒激活 (`_idf_env` 清除) + IDF 5.4 内置
    esptool v4 拒 dash 形式 `--after hard-reset` (通吃下划线集)。教训入册:
    封装外部工具链的 mock 单测过 ≠ 通路过, 真机首跑必留调试预算。
  - 终审#2 (sonnet, 包 f17a29c..6dda398): 修后可合 → 修复波 I-1 `_esp_backend_mode`
    三标记 OR 闸 (post_reset/hardfault 层 2 双路抑制——09-16 双 PASS 属 ST-Link
    失联碰巧无害) + port/chip 白名单 (合入前置票: port 拼 PS 命令串的注入面,
    COMn//dev tty 形态白名单 + shell 元字符拒收, chip 归一+有限集) + I-2/I-3/minor×2;
    scoped re-review 判可合入, 撤销实验实证 14 例双向钉非空洞 (撤任一闸红点精确,
    判据恒真时 STM32 回归 3 红)。
  - 真机收口 (09-18, 销双挂账): ESP 快验 **post_reset=skipped** (闸兑现, 全链零触
    OpenOCD) + 全链 status=ok; STM32 回归 adc-oled 4/4 matched **post_reset=ok**
    (缺省路径零破坏的反向真机证明)。merge 后全量 898+6+282 绿复跑落账。
  - 仍挂 (deferred 全裁"可留"或后续票): F-174a state.json 无锁写 / F-174b bin glob /
    N-3 空捕获提示语 ESP 措辞 / N-4 physical_gate 入 `_esp_backend_mode` 闸。
    非目标未做: WiFi/BLE、probe-rs、xiaozhi 接入、panic 符号化。

- **F-173 (docs) 叙事层正名——产品名 arbiter 入 README，仓名不动**:
  走读介绍时发现名实脱节——`embedded-toolkit` 暗示的是一只可挑拣使用的零件盒，
  而 0.5 之后内核已长成判定链（G1 门禁拒绝、证据分级、哈希锚都是裁判属性不是
  工具属性），名字停在演化起点（0.1~0.4 纯工具期）。处置: README 头部加代号
  arbiter + 命名沿革注记——只动叙事层，仓名/tag/GitHub 地址/CI 徽章/机器路径全部
  不变（钉在"发布锚点不可变"同一纪律上）。教训: 改名与封袋注记同层——人看的可改，
  机器用的不动。

## 0.6 — 2026-09-15（总工单 v2 全量 + 治理三件套 + 无板闭环 + 真机全链收口）

> 封袋定义: 自 v0.5 标签（commit 2d75209, 2026-09-10）之后落入本账本的
> 全部 Unreleased 节归入 0.6（账本时间线与 v0.5 tag 有交叠——0.5 节封袋
> 写于 tag 前, 核对以 git 锚点为准, 勿以本文件行位置为准）。
> 封袋区间内 F 号大体范围 F-094~F-172。要点导览:
> - **总工单 v2 全量**（F-117~F-166）: Claude 侧 P0/P1/P2 + z code 侧
>   A/B/C/N/D 系列合流（分工变更致 F-134~144 空置）; 终审退回代修 F-161
> - **治理三件套**: F-112 expectations 负断言（prohibited_outcomes 进机器）
>   / F-113 fsd_coverage 需求↔断言对账（欠条与豁免两级不混用）
>   / F-145 hw_lease 机器级设备锁（探针互斥, OS 放锁）
> - **无板闭环与接入面**: F-150 qemu sim 后端（examples/sim-demo 即跑）
>   / mcp_server 六工具有界包装（白名单校验, 不给 agent 任意 shell）
> - **互锁链与取证加固**: F-109 SCB 粘滞位真机取证 / F-115~116 RTT 工程
>   HardFault 闭环补齐 / F-155+F-163 N-3 构造性标记双消费面 / F-127 写锁
> - **生成器时钟树参数化**: F-110/F-111 --hclk 单入口 + APB 标准分频推导
>   （846 例逐字节兼容实证）
> - **CMSIS 浅裁三树**（F-169b）+ 三工程真机全链收口: adc-oled 4/4、
>   mpu6050-oled 11/11、button-toggle 2/2（09-13~15, 含人工交互项）
> - **封袋当日收编**: F-171 采集窗纪律五条入 README / F-172 openocd_run
>   CLI 烧录标记不可达修复（封袋前走读钓出, 真机复验 status: ok）
> - 质量面: 测试 325→860, CI 六 job（ubuntu×windows 矩阵/coverage 棘轮/
>   ruff/零覆盖 strict/syntax-smoke/sim-demo+test-reporter）

- **F-172 (B 类缺陷) openocd_run CLI 烧录构造性标记永不可达，fix+tests+真机复验**:
  0.6 封袋前走读发现——`openocd_run.py flash` 恒判 `action_incomplete` 假红
  （`programmed: true, verified: true, rc: 0` 俱在却拒收）。双根因: ① builder
  把 `program … verify reset exit` 做成**单字符串内嵌 exit**，标记装配处
  "摘尾部门闩"只 pop 列表元素、摘不掉字符串内嵌者，`echo MARK` 落在 OpenOCD
  退出之后永不执行; ② 既有 mock 钉 `assertEqual(cmd[-1], "echo MARK…")`
  钉的是"装配意图"而非"OpenOCD 执行序"，恰好掩盖此缺陷（verify.step_flash
  在 F-163 已改 "-c program / -c MARK / -c exit" 拆序先例，CLI 面未同步）。
  处置: flash 串去内嵌 exit（reset 保留）+ 装配处门闩收敛（pop 尾部
  exit/shutdown → echo MARK → exit）; 测试订正为执行序钉（门闩后不得有动作
  命令 + erase 重排钉 + flash/erase 双 action subTest）。真机复验: mpu6050-oled
  CLI flash `status: ok`（programmed/verified 俱真）; 全量 860 绿（+2 新钉）。
  教训: **构造性证据链自身也要有构造性测试**——判据"标记在场"依赖命令执行
  序，测试须钉执行序而非装配意图; 双消费面（verify/CLI）共享判据时须共享
  顺序先例。


- **F-169 (清账) R7 历史遗留处置=登记永久 FAILED 语义，docs（README 已知遗留节）**:
  挂账自 F-114（"重锚注记 or 永久 WARN 并登记"二选一）。**根因今日拿到构造性
  证据**：mpu6050-oled v0.5 记录 `contracts.config_sha256`=2d3f57cbc999.. 经
  实测 = git_head(422e45f) blob 的 **LF→CRLF 往返哈希**（逐字节精确复现,
  blob 原样 sha=062cca37.. ≠ 记录值）——发布发生在工作树 CRLF 时代、入库定在
  eol=lf 之后, 字节错位纯属行尾切换历史遗留, 无内容差异、非篡改。
  **处置=不重锚不改记录**: 发布记录是防篡改审计锚, 为消警告回填哈希与 R1~R8
  设计目的直接冲突（改记录者可得工具帮助篡改, 本末倒置）; expectations 侧
  本就一致（blob-match）, 错位面仅此一键。后续对该记录跑 release_audit
  预期 R7 FAILED=登记语义（HANDOFF §6-2.5 同口径, 勿当新伤）; 工程记录本体
  零改动。

- **F-169b (联动销账) 三工程 CMSIS 浅裁施工 + RTT e2e 复验全绿**: 用户拍板浅裁
  三在役树（删 Lib/DSP/NN/RTOS*/Core_A/Core/docs, Makefile 引用面零触达, 各
  工程浅裁 commit 799b7ee/7e5052b/6954775）; 门禁=clean rebuild 0W0E ×3 +
  size 三元组逐字节一致 + adc-oled 真机链复验: 首跑 build/flash/capture 全 ok
  (evidence=hardware_validated, FR-ALERT-01 缺属旋钮未过阈如实判定), 拧满复跑
  **4/4 全 pass**（raw=4095 mv=3300, bf_20260914_223109 落账）。vendor
  stm32f103-cmsis-seed（18M）建立防胖拷贝复发, 顶层 README 登记。教训:
  ST-Link 掉线先问一句"是不是你拔了"——本笔实为**维护者自己拔的**（事后
  澄清）, 我归因"克隆片间歇失联"是抢答; 判别法不变: 软件面排查前先过物理
  面一问（与既有 stlink-clone-intermittent 记忆同款纪律）。回收 ~150M;
  工程仓已推 origin（adc-oled/button-toggle）。深度记忆见
  [[cmsis-drivers-slimming]] 已执行态。
- **F-171 (09-15 板前收口) 采集窗纪律五条入 README + 三工程人工项全闭合，docs（README 5 分钟上手节后）**：
  ① 五条纪律（窗口在烧录后才开 / 自持窗命令模板 / 连拍优于单点 / 判 fail 先查动作 /
  SWD 连不上先过物理面）收编 toolkit 单点事实源，勿工程各抄——源自当日
  mpu6050-oled 11/11（含 4 项人工交互一窗全收）与 button-toggle 冒烟 2/2
  （TGL 152 行）排障三次现形的教训；button-toggle PA0 极性翻高有效适配现接线
  （工程仓 a538701→93bef5e，README 漂移首例自查联动 HANDOFF §6-4.5 私约条文）。
  ② 同日教训两笔入工程账：全链 verify 的"开跑"通知必须发在窗口真开后
  （09-10 发布门禁老坑第三次现形）；探针读电平先对照用户当下动作再定性
  （"3V3 断路"误判被用户一句"我没有按下"纠正，[[stlink-clone-intermittent]] 变体）。
- **F-170 (挂账裁决单) L-2/L-6 结案 + L-4/cfg 收口改暂缓，docs（零行为改动，
  spec: embedded-handoff `docs/superpowers/specs/2026-09-14-f170-ledger-
  adjudication-design.md` 2026-09-14 批准; F-035 复审按 F-167/168/169 先例豁免）**:
  ① **L-2 结案（不修）**: OpenOCD 无时间戳前缀形态（14 条噪声正则全部实机
  照抄, F-106 测试 9 形态钉在场）——推测项判死; 正文行首恰撞锚定词=可预期
  误滤（概率≈0, 未来真出现按新事故立项）, 裁决入 failure_context.py 头注。
  ② **L-6 结案（不改）**: lint 无清单=配置错误 exit 1 / coverage 无 FSD=合法
  存量 SKIPPED exit 0——**不对称恰是正确建模**, HANDOFF §6 第 3 步判据依赖
  它, 改齐即塌方; 退出码语义分工入两脚本 docstring。③ **L-4 改暂缓**:
  今日消费方扫描（evidence_export/junit_xml/release/release_audit/tests 全量
  grep）零引用实证, 仅 verify 早退路径内部消费 legacy `missing: expect`
  （合法）。唤起条件 = 下一次契约整理工单顺路（回显置空+契约钉翻转+CHANGELOG
  契约变更段, 一个 commit 级）。④ **cfg 收口改暂缓**: 唤起条件 = 第二板型
  接入或 F-031 窗口（README 同步改口径）。验收: 全量 unittest 复跑零红
  （防注释措辞被测试内文断言引用——F-108 教训面）; push 后 CI 绿。
- **F-168 (清尾) D-2 分发形态立项状态改暂缓，docs（README 生态位节）**:
  总工单 v2 收官后唯一剩余工单级欠账 D-2（PyPI/uvx/插件分发形态 spike）经
  维护者评估降级: 当前无外部用户、git clone 自用形态满足全部在役工作流,
  且其服务对象"开源推广"本身是未行权期权——无验收人的体验工程不排产。
  README 措辞"已立项未实施"→"暂缓 (2026-09-14)", 登记唤起条件 = 决定对外
  推广 toolkit 之日, 届时仍按原风险点 (包数据定位策略) 先 spike 再立项。
  与 F-124 纪律一致性: 状态如实, 既不超前宣传也不藏账。

- **F-167 (清尾三笔) arXiv 引用撤销 + ADC-02 期望正则对齐 + FSD 退役残项勾销，docs(+工程仓联动)**:
  ① **arXiv:2509.09970 核实并撤销**（README 已落地/立项方向节）: 09-14 经
  WebSearch 实证该编号解析为 **Ultra-R1: RL for Reasoning in Unified
  Multimodal Models**（文本生成图像推理, cs.CL）——与嵌入式闭环验证完全无关,
  系 D-3 点名登记时的编号错误, 当年 arxiv.org 不可达照录未验所致。README
  措辞改单条引用 (闭环评测论文保留) + 如实记撤销; 本仓不引不实来源。
  ② **ADC-02 期望正则对齐**（联动, 改动在 stm32f103-adc-oled 工程仓
  `.workbench/expectations.json`）: 固件 `Format_Raw4` 对 raw<1000 输出右对齐
  前导空格（`ADC raw= 105`）, 原 pattern `raw=\d+` 隐含 raw≥1000 才命中
  (Task 5 真机复验发现)。改 `raw=\s*\d+`, 六形态正则实测全对 (含低值/零值/
  高值/两类坏行反例)。**生效验证挂下次真机 run** (本笔为静态对齐)。
  → **同日销**: ST-Link 重连后真机 verify, FR-ADC-02 于旋钮低位
  (raw= 105 前导空格形态) **首次命中 pass** (evidence=hardware_validated);
  工程仓 commit 19f9a21。ALERT-01 判 fail 属旋钮未拧过阈预期语义 (min=3000)。
  ③ **FSD 退役残项勾销**（记录性, 改动在已退役 blink 归档之外无代码触点）:
  blink 时代 5 项账面——FR-TGL-07 计数回绕 / FR-IMU-04 yaw 漂移 (两项 host
  pending) + FR-UI-04 渲染周期 / FR-SRV-03 PWM 实测 / FR-OLED-04 全屏刷新
  耗时 (三项 bench, 需示波器/逻辑分析仪)——载体工程 stm32f103-blink 已于
  09-03 退役 (archive zip 封存 FSD), 需求未被在役工程 (adc-oled 4 项契约 /
  mpu6050-oled 自有 FR 体系) 承接, 判定语义不随工程迁移。处置 = 正式作废
  登记 (记忆账本 fsd-template-stm32 行同步), 非欠账: bench 三项的测量手段
  议题 (时序测量) 归 mpu6050-oled 自己的 bench 项一并再议。

- **F-166 (CI 矩阵复绿) py3.10 双腿红——evidence_export PEP701 降级 + stderr pump 逐出策略根因修，fix+test+docs，scripts/openocd_runtime.py / tests/test_evidence_export.py / tests/test_openocd_startup_wait.py / CHANGELOG**:
  PR #9 (ci-stabilize-20260914) CI 观测: 除计时噪声外 py3.10 双腿自
  F-151 起从未绿过（ubuntu-3.10 另有一枚确定性红被计时噪声掩盖，F-165
  消噪后显形）。随本 PR 一并修复（Task 5 远端复绿终判的组成部分）。
  ① **(a) test_evidence_export.py:93 PEP701 嵌套同引号 f-string**：
  `f"...{r"D:\local\other"}..."` 双引号套双引号是 py3.12+ (PEP701) 才
  合法的语法，仓库地板声明 py3.10 (ci.yml matrix 含 3.10) 下 SyntaxError
  ——63dbb78 (F-151) 引入。修复: 提为模块常量 `_WIN_OTHER` 后普通插值。
  全仓扫描结论: 对仓库全部 115 个 .py（scripts/ tests/ 及根目录, AST 级
  JoinedStr 插值表达式扫描——内含反斜杠 / 复用外层同种引号 / 换行三类
  3.10 拒收形态, 检测器用已知违例的修复前文件反向校验命中），
  **零残留**；gen_periph.py 的 `{{` 双写是转义非 PEP701，安全。
  ② **(b) openocd_runtime stderr pump 丢最旧→丢最新（真缺陷，非测试
  兼容）**：旧策略"满队列 get_nowait 腾位再塞"在**启动即爆发刷日志**
  （首批 >maxsize=1000 行、consumer 尚未就位）时恰好逐出队头
  `Listening on port ...` 就绪行 → wait_server_ready 永等不到 ready →
  ubuntu-3.10 `test_pump_drains_without_blocking_writer` 15s 确定性超时
  红（PR #8 起即红）。新策略: 满队列直接丢弃当前行（丢最新）——就绪/
  Error 关键行全在流头部，丢最新只截断洪水后段；排空活性与内存上界
  （"长会话内存不增长"）不变。EOF 哨兵收尾路径保留腾位逐出——该路径
  进程流已关，无早期行风险，且必须保 EOF 送达否则消费端空转等哨兵。
  影响面: wait_server_ready / wait_itm_ready 全体消费方
  （openocd_gdb / openocd_telnet / openocd_itm 三入口）统一受益于此修，
  无接口变更。
  ③ **回归钉** `StderrPumpDrainTests.test_startup_firehose_keeps_ready_line_alive`:
  `_FirehoseProc(3000)`（3×maxsize 爆发 + 永久沉默尾巴, 与真 gdb server
  启动形态同构——刻意不立即 EOF: 有限迭代器收尾"腾位保 EOF"同样逐出一行
  队头, 修复后代码也保不住就绪行, 那就不是存活服务稳态的判别器）。两层断言:
  队列层钉"保住的必须是流头部一段"（head=Listening, 次行=drain line 0,
  保留数恰=maxsize 的有界性同钉），端到端层真调 `wait_server_ready` 必须
  ready=True。**flip 红证**: 临时回退为丢最旧，本钉红（head 实测
  `drain line 2000 ...` ≠ Listening），已复原，flip 未入任何 commit。
  既有钉冲突排查: 全仓 grep "丢最旧/pump/逐出" 仅命中本单新改文本，
  无任何先钉锁死旧逐出契约（F-123 历史条目里的"满丢最旧保活性"是当年
  账目，append-only 保护区不回写，以本条为契约更正）。
  ④ **验证**: 聚焦 23 例绿（startup_wait 11 + evidence_export 12）; 全量 858 OK (skipped=6)（+1 新钉）; ruff
  scripts/tests 干净; F-089 卫生钉绿。本机 py3.14 无法编译级证明 3.10
  兼容, 以 AST 扫描 + flip 红证 + CI 矩阵实测（Task 5 push 后）为终判。
  - **终判回填（2026-09-14）**：✅ CI 矩阵实测通过——PR #9 run 34816266924
    （head 2695cf7）py3.10 双腿（ubuntu+windows）首次转绿，10/10 checks
    全绿；pump 排空钉与 evidence_export 导入钉在 3.10 上均绿，(a)(b)
    两修同时生效实证（本条目即本单三笔 F-164/165/166 的合并终判凭据）。

- **F-165 (预置债销账) CI 计时脆弱钉去墙钟化——两枚钉改注入假时钟，零真实等待，test+docs，tests/test_runtime_contract.py / tests/test_state_write_lock.py / README / CHANGELOG**:
  F-162 副产物登记的计时脆弱钉（ubuntu 降解钉翻车 + windows 实测
  999<1000）两枚一并收口（(a) 段先行落 431b37c，本条记账覆盖 (a)+(b)）。
  ① **(a) test_runtime_contract ser 版耗时钉**：旧版喂 `time.time()-1.0`
  再赌 `elapsed_ms>=1000`——墙钟下界断言，CI NTP 微调回拨即 999；改注入
  假 `datetime`（未来固定 epoch），耗时逐字 `==1000` 零容差，墙钟回潮即红。
  ② **(b) test_state_write_lock 降解钉**：旧版真 `sleep(0.05)`+真 0.5s
  超时+`elapsed>=0.4` 墙钟下界 = ubuntu/py3.12 抖动源；改 patch
  `runtime_common.time`（模块级 `import time`，`time.time()`/`time.sleep()`
  均经模块属性调用可注入）+ `_state_lock_is_stale=False`，零真实等待。
  节拍钉实测 **11 跳**非简报预估的 10 跳：deadline 判定先于 sleep 且
  IEEE754 累加使 10 跳后 t=1000.4999999999995 差 5e-13 未及线，第 11 跳
  越线 break——节拍语义不变（轮询直到虚拟 deadline），全平台确定可逐字
  钉死。降解路径三重行为钉：放行恰好一次 / stderr"降级"留痕 / 外来锁
  **不被删除**（finally 仅 acquired=True 时 unlink，runtime_common.py:201-206）。
  `_STATE_LOCK_THREADS.acquire(timeout)` 走真 C 层 threading 不经假 time，
  单线程测试无竞争瞬拿，不受影响。
  ③ **偷取钉在场确认**：`test_stale_lock_is_stolen`（超龄锁 unlink 重取）
  在场且不受本改造影响（降解钉的 `_state_lock_is_stale=False` patch 为
  with 域内局部，不泄漏）——未补新钉，总数 857 不变。
  ④ **验证**：聚焦 7 例绿；全量 857 OK (skipped=6)；ruff 通过。
  - 终判边界：本条为 host 层证据（Windows），远端复绿（ubuntu/py3.12
    降解钉 + windows 耗时钉在新 CI 上连续绿）以 F-164/F-165 合并 PR 的
    CI 全绿为终判（挂本计划 Task 5）。
  - **终判回填（2026-09-14）**：✅ PR #9 run 34816266924 全绿——ubuntu/py3.12
    降解钉与 windows 耗时钉均在 CI 连续绿（py3.10 双腿同 run 经 F-166 复绿）。
  - 顺路收尾（前序任务审查裁定）：F-164 条目搬 Unreleased 堆绝对顶部
    （latest-on-top，位置搬迁非文本重写）并在卫生自纠子条归因处补
    "（95d66de 引入）"；(a) 段 t0 注释订正——1.8e9 实为 2027-01，旧注
    "2026-09 附近"失实，改"未来固定 epoch, 远离 pre-epoch 边界"。

- **F-164 (预置债 D-3 候选闭合) gcc_build 预检平台化 shutil.which — 去 .exe 硬编码，ubuntu sim-demo 速败根因闭合，fix+test+docs，gcc_build.py / tests/test_gcc_build.py / README / CHANGELOG**:
  F-162 副产物登记的 sim-demo job ubuntu `build_failed`（errors=-1，190ms
  速败；该 job 自 F-150 入仓起从未真跑过 CI，本地全绿，登记时根因未查、
  非 F-162/F-163 引入——此处照录原登记以保留追溯）根因查明并闭合。
  ① **根因**：`gcc_build.py` main() 预检写死 `arm-none-eabi-gcc.exe` 字面量
  ——ubuntu runner 上二进制无 `.exe` 后缀必败，预检报 `gcc_path invalid`
  速败（errors=-1 即未经 make 的预检出口）；② **替换判定**：两条路径检查
  统一 `shutil.which`（gcc 查裸名 `arm-none-eabi-gcc` +
  `path=machine["gcc_path"]`；make 查 `machine["make_exe"]` 全路径/裸名）
  ——nt 下 which 自动试 PATHEXT（.exe）与旧判定等价，POSIX 查存在+可执行位；
  `not machine.get(...)` 空值短路措辞原样保留（空配置仍直接判 invalid，
  不进 which，语义不漂移）；③ **4 枚钉**（PrecheckPlatformPortableTests）：
  三枚行为 mock 钉（gcc 查无→报 gcc_path invalid / gcc 有 make 查无→只报
  make_exe invalid / 双命中→不再报 precheck）+ 一枚 F-159 同款 AST 形态钉
  （main() 源码不得再含 `.exe` 字符串字面量，防回潮）；红基线 4 例全红转绿
  （先死于 `module 'gcc_build' has no attribute 'shutil'`——恰证旧码无 which
  路径），本文件全量 13 例 OK；④ **Windows 等价活证据**：
  `python scripts/gcc_build.py build --project examples/sim-demo --json`
  实测 `"status": "ok"`、`metrics` 0 errors 0 warnings，PATHEXT 等价性在
  真机跑通；全量套 857 OK (skipped=6)；⑤ **README 销账**：F-162 副产物
  （预置债 D-3 候选）条目改写为"已闭合（F-164, 2026-09-14）"。
  - 追加（F-089 卫生自纠，commit 0352665）：本单计划文档（随 95d66de 入库）
    自指行含裸机器路径字面量（95d66de 引入），违反其自身宣布的 F-089 规约，被
    `test_source_hygiene_paths` 扫描钉拦截判红；实现者按最小措辞修复合规入账。
  - 终判边界：本条为 host 层（Windows 活证据 + 行为/形态钉）证据，ubuntu
    远端复绿以 F-164/F-165 合并 PR 的 CI 全绿为终判（挂本计划 Task 5）。
  - **终判回填（2026-09-14）**：✅ PR #9 run [34816266924](https://github.com/xujiujiu0628/embedded-toolkit/actions/runs/34816266924)（head 2695cf7）10/10 checks 全绿——sim-demo job 转绿实证本修生效。

- **F-162 (审核遗留 M-4) CI 接线：sim-demo job 产 JUnit + test-reporter 消费，ci+docs，.github/workflows/ci.yml / README / CHANGELOG**:
  `verify.py --junit-xml` 旗标自 F-147 起仅有单测层可解析性证据，从未被真实
  GitHub Actions reporter 消费（M-4 指出的"产物无人吃"洞）。本条接线：
  ① sim-demo verify 步骤加 `--junit-xml build/junit-sim.xml`（`build/` 已被
  .gitignore 覆盖，产物不入库）；② 新增 `dorny/test-reporter` 消费步骤，
  **SHA 锁定** `a43b3a5f7366b97d083190328d2c652e1a8b6aa2`（= v3.0.0；解引用
  核验命令 `gh api repos/dorny/test-reporter/git/tags/<tag-object-sha>`，
  供应链纪律：升级走 CHANGELOG、只升不降）；③ job 级显式最小权限
  `contents: read / checks: write / pull-requests: read`。两个决策：
  `if: always()` 让失败运行的 XML 也被消费（M-4 要验证的正是 reporter
  吃得下四态混合产物）；`continue-on-error: true` 防 reporter 自身故障把
  CI 判红掩盖真因。本地钉：qemu 11.1.0 全链 verify exit=0，
  `build/junit-sim-local.xml` 产出且 `xml.etree.ElementTree.parse` 通过
  （4 testcase：3 passed + 1 skipped）。销账判定由人盯首个真实 PR 的
  "Sim Verify Results" 检查（README M-4 条目暂标"闭合中"，PR 复验通过后
  收尾 commit 改"已闭合"并回填检查名/URL）。
  - 追加（收尾，2026-09-13）：reporter 步骤显式 `fail-on-error: false`
    （dorny 默认 true 会把"消费"误升为"门禁"——产物含失败态属预期，
    门禁由 verify 步骤本身负责）。
  - 实吃销账记录：PR #8 run 34755875069（https://github.com/xujiujiu0628/
    embedded-toolkit/actions/runs/34755875069）——**失败态产物消费成功**，
    日志 `Using test report parser 'java-junit'` + check run "Sim Verify
    Results" 摘要 "0 passed, 1 failed and 4 skipped"，四态映射逐条正确
    （FR-SYS-01/FR-TGL-01/FR-ADC-01/FR-FUTURE-1 skipped + preflight
    failed），`if: always()` 设计在真实数据上得证；M-4 闭合。
  - 订正（fresh-checker M-1/M-2, 2026-09-13, append-only——上行走措辞失实
    就地订正如下）：① 上行"check run 'Sim Verify Results'"**不实**——
    v3.0.0 默认 `use-actions-summary: true` 走摘要模式（只写
    GITHUB_STEP_SUMMARY，从不 `checks.create`），实证：该 run 远端
    check-runs 列举 18 条无 Sim Verify。首吃证据成立本体收窄为：run
    34755875069 日志中 java-junit 解析 + 四态映射（摘要模式）；check run
    形态待复观。② 本 run 销账所用配置系**修订前配置**（`fail-on-error`
    当时默认 true，步骤判绿靠 continue-on-error 兜底）；终态配置（新增
    `use-actions-summary: false` 显式贴 spec "PR 页面出现检查结果" 原意 +
    `fail-on-error: false`）尚未被远端执行——复观挂终态配置 push 后下轮，
    M-4 状态相应回退为"闭合中"（README 同步）。
  - 预置债两笔（同 run 暴露，均非本条引入，登记 README 已知遗留）：
    ① sim-demo job 在 CI ubuntu runner 上 build_failed（errors=-1，
    190ms；该 job 自 F-150 入仓从未真跑过 CI，本地全绿，根因待查，
    D-3 候选）；② 计时脆弱钉抖动——test_state_write_lock 超时降解钉
    （ubuntu/py3.12）与 test_runtime_contract `elapsed_ms>=1000` 钉
    （windows，实测 999<1000），F-159 加固残余边界。
  - 复观记录（2026-09-13, append-only, M-4 终态定稿）：终态配置
    （`use-actions-summary: false` + `fail-on-error: false`）已获远端执行——
    PR #8 run 34762552201（head 20e350d）产出 check run "Sim Verify Results"
    （check 103737895345，https://github.com/xujiujiu0628/embedded-toolkit/
    runs/103737895345）：已创建且通过，输出摘要 "0 passed, 1 failed and
    4 skipped"（失败态产物被消费，`checks.create` 生效）。check run 形态成立，
    与首吃（run 34755875069 日志解析，摘要模式）构成双形态证据；sim-demo job
    本体仍红属预置 ubuntu build_failed 债（上行 ①），不阻塞本 check 结论。
    fresh-checker M-1/M-2 残余勾销，README M-4 改"已闭合"。

- **F-163 (总工单遗留 L-4) verify.step_flash 接入 N-3 构造性标记 — rc=0 且标记在场才算烧成，feat+test+docs，openocd_run.py / verify.py / tests/test_openocd_n3_marker.py / tests/test_verify_failure_paths.py / README / CHANGELOG**:
  L-4 登记的 N-3 覆盖洞闭合（F-155 只覆盖 openocd_run 的 flash/erase，
  `verify.step_flash` 直连 openocd `program` 的高频真机路径不经该链）。
  ① **共享件抽取**：`openocd_run.ACTION_DONE_CMD` 公开别名 +
  `marker_present()` 纯函数（缺席判定单实现，无双漂移）；② **cmd 串尾
  echo**：`program {hex} verify` 后接 `-c ACTION_DONE_CMD -c exit`——
  exit 截胡时标记 echo 不会在场，"脚本没跑完"获得构造性证据；reset 不再
  挂在 program 串内，由主流程 post_reset（F-129）与 capture 会话各自
  reset halt 起点负责；③ **缺席判定**：rc=0 但 stdout+stderr 无标记 →
  `action_incomplete` error 拒绝按成功入账（构造性证据优先于退出码，
  与 openocd_run 同款判据；OpenOCD 日志走 stderr，校验拼接同款第 305 行
  `combined` 口径）；④ 测试：红基线三例（rc0+标记 ok / rc0 无标记拒 /
  rc≠0 旧契约不变）转绿，共享件三钉在 test_openocd_n3_marker。真机复验
  待 Task 5（本条为 host 层证据；`program` 拆序后 halt 态衔接结论回填此条）。
  - 追加（M-4a, 审核 Minor 即时收口）：`_run_flash_step` attempts 消费端
    补 message 回退——旧 `flash.get("stderr", get("stdout", ""))` 对
    message-only 错误 dict（action_incomplete / 无 hex）恒得空串，根因在
    最终 JSON 隐身；改为 stderr/stdout 缺席时回退读 message，
    `attempts[].message` 现在能看见 `action_incomplete` 字样
    （测试钉 FlashAttemptsMessageFallbackTests，fail-closed 行为不变）。
  - 真机复验 2026-09-13（L-4 销账，Task 5）：adc-oled 在位闭环——
    flash 带标记 PASS（attempt 1 即成、无 retry，`** Verified OK **` 后
    `MARK_ACTION_DONE` 在场）、capture rtt 91 行 ok、post_reset=ok、
    evidence=hardware_validated。反证抽查一次：临时删除 cmd 中
    `ACTION_DONE_CMD` 段重跑，flash 即报
    `action_incomplete: 构造性标记缺席`（rc=0 无标记被拒入账），
    证实标记判定在真机路径生效；`git checkout` 还原后工作树干净，
    破改态未进任何 commit。ALERT/ADC-02 两项因旋钮未拧满
    （mv≈105<3000，且低电压 raw 为空格右对齐不匹配 `\d+`）FAIL，
    属 09-13 已知人工交互缺口非本工单回归（两次运行
    expectations_sha256 一致，capture/verify 路径 F-163 未触碰）。
  - 边界说明（fresh-checker L-1, append）：上文"reset 由 post_reset 与
    capture 起点负责"仅覆盖正常收尾链——capture 失败早退路径
    （`verify.py` sim/rtt/semihosting 三处失败 `sys.exit(1)` 及
    `_finish_capture_timeout` 收尸出口，行号锚 917/944/978 系当次快照）
    不做复位，目标滞留 halt 残留态；下一轮 run 经 capture 起点
    `reset halt`（或直接烧录）自愈，非累积性状态污染，属已知可接受边界。

- **F-161 (审核退回 M-1/M-2/M-3/M-4/M-5/L-1~L-5) fresh-checker 终审处置，fix+test+docs，hw_lease.py / test_hw_lease.py / CHANGELOG / README**:
  终审"通过但有保留" (C0 H0 M5 L5)。① **M-1**: `hw_lease.release()` 对
  "合法 int 但失效 fd"裸抛 OSError 违反恒返回 dict 契约——`_unlock_byte`
  改返回 bool、release 捕获后报 ok=False 说明"fd 失效→OS 已随 close 放锁、
  重取无碍"（verify 收尾 8 出口不得 traceback）; ② **M-2**: release 删锁
  本体文件引入"旧 inode 持锁者+新 inode 获取者"共持窗口 (OS 锁锁 inode
  不锁路径)——锁本体改为留置不删 (代码注释自证"文件留置无害", 删除操作
  恰多余), meta 旁车照清; 测试随契约: 新 M-1/M-2 两钉 +
  `test_winner_holds_lock...` 的"锁文件已清理"断言翻转重取钉。终审 M-2
  为静态推理未实测复现, 本钉为结构性消除; ③ **M-5**: CHANGELOG 16 处
  `@ 本条 commit` 占位符按 git 对账回填真实短 hash (F-145=17232a5 …
  F-160=bbe9295, 顺序以条目内文号为准); ④ **M-3**: README 路线图补
  D-3 点名的学术引用登记 (arXiv:2509.09970 编号照录, 内容本机网络不可达
  如实标"未核实"); ⑤ **M-4/L-4**: 已知遗留两条入账 (junit reporter 实吃
  未验证 / verify.step_flash 不经 N-3 标记链); ⑥ **L-1/L-2/L-3/L-5**:
  节标题 T9 重复笔误修正 + 号段跳空注记 + lint E2 缺 id 标签
  `expectations[0]`→`<idx 0>` 漂移登记 (行为等价, 文本无消费方, 不再改
  回以免牵动逐字钉) + 交接文档"9 例 hooks 失败"与实测 7 例全过的精度差
  记账。终审全文与复现命令见桌面《Claude审核交接文档》§9 回填。

- **F-154 (T10/P2-6) 红基线 22 钉转绿 — 边角缺陷打包实现，fix+test，serial_monitor / physical_gate / svd_to_json / rm_lookup / duration_profile / openocd_telnet / openocd_run / openocd_gdb / openocd_itm / capture_semihosting / serial_mux / serial_runtime / runtime_common**:
  F-133 红基线 (tests/test_p2_edge_pack.py, 16 用例 22 断言) 逐条实现:
  **a** `serial_monitor.emit_line` 过滤器异常 fail-closed + stderr 告警
  (旧 except pass = 坏过滤器全放行污染监控输出); **b** `physical_gate`
  expected<=0 前置守卫 — 碰子进程前短路返回 probe_error (旧版除零使
  deviation 恒 0 恒绿); **c** `svd_to_json` 删 `resolve_derived_from` 死
  函数 + `merge_into_ref` 不再硬编码覆写 `_meta.version/updated` (ref
  语义版本与是否跑过 SVD 同步无关); **d** `rm_lookup.format_result` 增
  显式 ref_data 参数 (库态调用不再 NameError), `--list` 的 peripherals
  裸下标改 `.get` 链; **e** `duration_profile` 工程根发现收编
  `wb_common.find_project_root` (本地 while 上溯简版缺双布局兜底);
  **f** `openocd_telnet`: 新增 `parse_hex_addr` (地址必须 0x 前缀十六
  进制, 十进制 "134217726" 曾被 int(x,16) 静默误读) + 地址类动作在启动
  OpenOCD 前显式解析, 非法 → invalid_address 错误契约; **--exe 缺省
  None 走 resolve_param 链 (cli>config.exe>machine.json>PATH, 旧
  default="openocd" 使配置永不生效 — 行为变更)** + gdb/telnet 端口缺省
  None 读工程配置 (openocd 段 gdb_port/telnet_port), 非整数 →
  invalid_config 契约; **g** `openocd_run` operation_mode 非数字 →
  invalid_config JSON 错误契约 exit 1 (旧版裸 ValueError traceback;
  附带 output_json 的 reconfigure 加 StringIO 重定向守卫); **h** 三入口
  `ROOT_DIR=parents[2]` 无效锚清除 (指向仓外 D:\ 层, 插 sys.path 从不
  命中); **i** `capture_semihosting`+`serial_mux` Popen 补
  `hidden_subprocess_kwargs()` (Windows 不弹控制台窗; serial_runtime
  增补该再导出); **j** `save_json_file` 写失败 finally 清 .tmp 残骸;
  **k** `get_serial_config` 注解修正 `tuple[dict | None, dict]`。
  验收 = 22 钉全绿 + 全量回归 (合流时 Claude 复审重点抽查项)。
  （zc/hardware @ 4e7ccd2，待审）
- **F-155 (T8v2/N-3) openocd 构造性标记法 — flash/erase 完整性证据，feat+test，openocd_run.py / tests/test_openocd_n3_marker.py (新)**:
  OpenOCD 克隆适配器偶发打印吓人文案 (Error:/Warn: 行) 但脚本实际完整跑完
  ——旧"退出码 + 措辞嗅探"两头吃亏。flash/erase 命令串尾追加
  `echo MARK_ACTION_DONE`, 只有脚本真跑到底标记才在场; **成功 = exit 0
  且标记在场**, exit 0 但标记缺席 → `action_incomplete` 拒绝按成功入账
  (构造性证据优先于退出码); 失败措辞行收集进 `details.backend_warnings`
  (截尾 10 行) **不改判**; probe/targets 只读动作不上标记 — rc!=0 +
  jtag_tap/core 实证的既有豁免原样保留 (F-090 契约不动)。在 F-154 的
  f/g/h 改动之上叠加 (同文件, 顺序按任务清单 T8 在 T10 之后)。
  测试 `tests/test_openocd_n3_marker.py` 5 例 (三条验收 mock 钉: 标记在
  串尾且成功 / 措辞行留痕不改判 / exit 0 无标记 → action_incomplete;
  rc!=0 → command_failed 不变; probe 反向钉), test_hw_lease 假 openocd
  输出补标记 (夹具随契约同步)，先红后绿。
  （zc/hardware @ c28812c，待审）
- **F-156 (T9v2/P2-1) serial 族剩余收编 — 规范输出/公共骨架/状态映射/扫描去重，refactor+test，serial_runtime / serial_monitor / serial_hex / serial_send / serial_log / serial_scan / openocd_runtime / openocd_run / openocd_gdb / openocd_itm / openocd_telnet**:
  ① **output_json 规范版**: serial_runtime 新增 `output_json` (indent=2,
  原 send/log/scan 本地副本形态) 与 `output_jsonl` (紧凑单行, 原
  monitor/hex JSON Lines 形态) — 两种字节形态不可互替, 五入口本地副本
  删除改 import, 身份钉+逐字节钉锁死 (实测 reconfigure+print 与 buffer
  直写在真实 stdout 字节一致, 取 print 形兼容测试缝; output_json 自
  runtime_common 再导出列表移除, F811 清零); ② **公共骨架**:
  `resolve_serial_config` (取配置→失败分流→写回确认配置) +
  `connect_serial` (开串口+mux 警告) — 四工具 85% 同文块删除, fail 回调
  注入各家 error_exit 签名差异, mux 警告文案经 mux_warn 参数化
  (monitor/hex/log 与 send 的文案差异保留); monitor 的正则编译等中间步
  原顺序保留; ③ **PARITY_MAP ×4 死码删除** (monitor/hex/send/log 模块级
  定义零引用; open_serial_port 内功能性本地映射保留); ④ **_state_lookup
  ×3.5 收编 openocd_runtime.state_lookup** — run/gdb/itm 三份逐字拷贝 +
  telnet 内联第四份合并为超集单实现 (gdb 的 gdb_port/telnet_port/
  elf_file/debug_file + run 的 flash_file 并入, 各入口按需取键), 四入口
  `_state_lookup` 改别名 (调用面不变); ⑤ **serial_scan** 本地 40 行扫描
  副本删除改委托 `serial_runtime.scan_serial_ports` (load_chip_map 保留
  — test_zero_cov_finish 钉在; 错误态 ports None→[] 收敛, main 只判 err
  行为不变)。
  测试: 新 `tests/test_serial_dedup.py` 12 例 (身份钉×2/字节钉×2/死码×1/
  scan 委托×1/骨架×6) + test_openocd_dedup 补四入口 _state_lookup 身份
  钉; 共享测试缝迁移: test_serial_log_record 改 patch
  resolve_serial_config/connect_serial, test_zero_cov_finish 的 scan
  错误态断言与 hex json-mode 假 stdout 随收编更新 (共享测试文件改动
  记账); 全量 840 例仅 9 例本机 WSL 环境失败 (CI ubuntu 正常)。
  （zc/hardware @ 4aead90，待审）
- **F-157 (T10b/P2-3) 双源收敛 — 判据/时间戳/哈希/原子写/咒语五族归一，refactor+test，expectations.py / expectations_lint.py / wb_common.py / runtime_common.py / verify.py / hardfault.py / feedback_db.py / release.py / release_audit.py / gen_periph.py / phase_minus_one.py / rm_lookup.py / coverage_lint.py / duration_profile.py / fsd_coverage.py**:
  ① **expectations E2~E8+E12/E13 双写收敛**: 新增
  `expectations.item_rule_errors(item)` 单一判据源 (check_forbidden_fields
  同款 (code,core) 模式), loader (首条 raise) 与 lint (全量收集) 双消费方
  拼接各自的 label 形态 — 消息文本逐字保持; E2 id 重复 (跨条目) 与 E9
  min>max (结构矛盾) 仍归 lint 专项 (loader 不查的语义分工不变);
  ② **now_iso 三份收编**: verify/hardfault/feedback_db 的 UTC+8 硬编码
  本地版删除, 统一 runtime_common 共享版 (`datetime.now().astimezone()`)
  ——**时区口径变化: UTC+8 固定 → 本机本地时区** (checkpoint_ledger:10-12
  有账; 本机即 +08:00 零可见变化, 非 +08 时区机器上新台账时间戳随本地
  时区), CHANGELOG 记账; ③ **sha256_file ×2 收编** wb_common (release/
  release_audit); ④ **load_ref ×3 收编** wb_common (gen_periph/
  phase_minus_one/rm_lookup, REF_PATH 同迁); ⑤ **原子写行尾统一**:
  runtime_common.save_json_file 补 newline="\n" 与
  wb_common.atomic_write_json LF 口径对齐 (此前 Windows CRLF/LF 两套,
  注释固化 + 收敛); ⑥ **feedback_db 改 wb_common.atomic_write_json**
  (save_feedback_db/save_calibration; F-014 .corrupt 兜底保留) +
  test_writeback_guards 新增 FeedbackDbAtomicWriteGuardTests (损坏读 →
  .corrupt 现场 → 原子写回 → 零 tmp 残骸); ⑦ **UTF-8 reconfigure 咒语 ×5
  收编** `wb_common.force_utf8_streams` (coverage_lint/duration_profile/
  expectations_lint/feedback_db/fsd_coverage; StringIO 无 reconfigure 静默
  跳过)。
  测试: test_writeback_guards +1 类 (feedback_db 原子写卫兵) — 其余靠
  既有 841 例全量回归零语义漂移钉死 (lint E1~E13 消息、loader 报错文案、
  发布记录字节全部原样)，先红后绿。
  （zc/hardware @ f382438，待审）
- **F-158 (T11/P2-4) gen_periph 数据外置 + phase_minus_one 占用表外置，refactor+test，data/stm32f103-gen-maps.json (新) / gen_periph.py / phase_minus_one.py**:
  ① **gen_periph 数据外置**: GPIO_BASE/GPIO_CLOCK_BIT/GPIO_CR_OFFSET/
  GPIO_MODE_MAP (CNF:MODE)/TIM_CH_PINS/TIM_CLOCK_BIT/TIM_BUS/
  TIM_IRQ(函数内 irq_map)/I2C_CLOCK_BIT/SPI_CLOCK_BIT/SPI_BAUD_DIV/
  I2C_SPEED_MODES 十二张表外置 `data/stm32f103-gen-maps.json` — 生成器
  纯逻辑, 数据单一事实源; 载入后还原与旧字面量完全相同的内存形态
  (tuple 键/整型键/元组值: JSON "TIM2:1"→("TIM2",1), "100000"→100000,
  list→tuple), 全部调用点与 argparse choices 零改动。**硬验收: 黄金母版
  生成物逐字节不变** — test_gen_periph 黄金钉与语法烟测 67 例原样全绿
  即证。② **phase_minus_one 占用表外置**: 仓内硬编码 FIXED_PINS (维护者
  adc-oled 专属引脚占用, 数据走私) 删除, 改读工程
  `.workbench/fixed_pins.json`; **缺省 (文件不在场) 跳过冲突检查不报错**
  (check_pin_conflicts 第三参 None → OK+skipped 说明); check_pin_conflicts
  未用 ref 参清除; run_check 死参 features (解析即弃) 删除, --features
  CLI 旗标同删 (从未参与判定); run_check 增 workspace 形参 (main 经
  find_project_root 注入)。测试: test_zero_coverage_pure 的 pin_conflict
  用例改传占用字典 + 新增 skip 分支钉, run_check 冒烟调用随签名更新
  (共享测试文件改动记账)。
  （zc/hardware @ d18cbee，待审）
- **F-159 (T12/P2-7) 测试套加固 — 三处易碎钉根治，test，test_gcc_build.py / test_verify_failure_paths.py / test_serial_mux_lifecycle.py**:
  ① `test_gcc_build_source_uses_ms_conversion` 文本钉 ("* 1000" 子串匹配)
  **AST 化**: 遍历 gcc_build.py 的 make_timing Call 节点, 断言实参子树含
  Mult×1000 BinOp — 换行/空格/写法漂移不再假红假绿 (行为钉
  test_timing_ms_is_milliseconds_not_seconds 兜底不变); ②
  `test_verify_failure_paths` 两处 argv 位置索引 `call_args.args[0][3]`
  → 按值定位 `cmd[cmd.index("--log") + 1]` — feedback_db 命令行参数顺序
  调整不再误读; ③ `test_serial_mux_lifecycle` 端口 29876/29877 硬编码 →
  `serial_mux.find_free_port()` 动态空闲口 + 死亡标记 setUp 先清 +
  addCleanup 兜底 — 全局 tempdir (tempfile.gettempdir()/serial_mux/) 的
  跨运行残留不再假绿/假红。
  （zc/hardware @ 3ec908b，待审）
- **F-160 (T13/P1-4) verify.py main() 拆分 — 550 行编排分解为九段纯接线，refactor，verify.py**:
  B-1/N-1/N-2/C-1/N-4/N-3 全部进仓后的行为零变更重构 (机械块级搬移, 零改
  写): `main()` 瘦身为 parse→doctor 分流→pipeline 三行接线; 新增九段 —
  `_parse_args` (argparse 装配) / `_run_doctor` (诊断分支) /
  `_prepare_context` (工程根发现+配置/版本装载) / `_run_build_step`
  (build+analyze+重试) / `_run_flash_step` (设备锁+flash+重试) /
  `_run_capture_step` (sim/rtt/semihosting 三后端分派) / `_run_judgement`
  (HardFault 检测+物理门控+四态判定+顶层 status) / `_finalize_run`
  (post_reset+租约释放+失败现场+落账+checkpoint+唯一出口) / `_run_pipeline`
  (编排骨架串接)。早退 sys.exit 语义、exit 0/1/2 契约、_JUNIT_OUT 与
  WORKSPACE 模块级状态、全部步骤函数调用面原样保留。
  **硬验收**: ① 全量 842 例零测试文件修改仍全绿 (仅本机 WSL 缺席的 9 例
  hooks 环境失败, CI ubuntu 正常); ② `--json` 输出逐字段结构一致 —
  sim-demo 端到端实跑比对拆分前后顶层/steps/capture/verify 键集合与
  status/evidence/records/post_reset 值完全相同。顺手收 verify.py --doctor
  帮助文本 "四键→三键" 一行 (F-131 拆挂项; doctor.py 侧 F-131 已改)。
  （zc/hardware @ bbe9295，待审）

- **F-145 (T1/B-1 v2 修订) 机器级设备锁 — OS 级文件锁 + 用户目录 device-locks，feat+test+docs，hw_lease.py (新) / verify.py / openocd_run.py**:
  同一探针/板子同时只被一个 agent 占用——这是 P1-3 (F-127 state 写锁) 的
  功能级答案: state 锁防数据竞争, 设备锁防硬件资源竞争 (两个并发 verify 抢
  ST-Link, 后者烧到一半被前者复位)。设计按总工单 v2 修订三点: ① 锁本体 =
  OS 级文件锁 (Windows `msvcrt.locking` / POSIX `fcntl.flock`, 非阻塞独占
  1 字节), **进程崩溃 = OS 自动释放, 不做 PID 探活 (F-117: Windows os.kill
  是 TerminateProcess) 不做 mtime 超期回收** (OS 锁无泄漏, 无需兜底);
  ② 锁位置 = 机器级用户目录 `%USERPROFILE%\.embedded-toolkit\device-locks\
  <device>.lock` (同一台机两份 clone 互斥), 元数据 acquired_at/pid/token/
  purpose/workspace 写同名 `.meta.json` 旁车 (崩溃残留由下次成功获取覆写);
  ③ 冲突 fail-fast → error 含 `resource_busy` 并点名持有者 purpose +
  acquired_at, `--lease-wait N` (verify/openocd_run 双 CLI + acquire(wait=N))
  有界等待 (0.2s 轮询)。接入点: verify flash+capture 段全程持有 (胜利方
  flash 执行瞬间锁在场; 正常出口 / flash_failed / capture 三处失败早退 /
  HIL 守卫拒绝 / capture 超时 (_finish_capture_timeout 新增 lease kwarg) /
  HIL capture 守卫拒绝共七类出口全释放), openocd_run flash/erase 动作粒度
  acquire→subprocess→finally 释放 (probe/reset 只读不抢), 默认设备名
  "stlink" 两工具同名互斥, `ETK_DEVICE_LOCK_DIR` 支持多环境重定向。
  hw_lease.py CLI (status/acquire) 供人工排查; release 子命令如实说明
  "OS 锁只认持锁 fd, 不能跨进程代放"。README 工程契约节补设备锁段。
  测试 `tests/test_hw_lease.py` 18 例: 验收五条 (获取含旁车字段 / 冲突
  fail-fast 点名持有者 / 正常释放可重取 / **真实 subprocess 持锁再 kill
  后立即可重取** / 与 F-127 state 锁共存互不干扰) + 伪造 lease dict 不可
  释放 / 有界等待成败两侧 / 设备名命名空间 / 环境重定向 / verify 集成
  四钉 (一成一败, 败方 exit 2 报错可行动) / openocd_run 集成四钉
  (flash/erase 上锁, probe 零 acquire, resource_busy code)，先红后绿;
  全量 743 例仅本机 WSL 缺席的 9 例 hooks 环境失败 (CI ubuntu 正常)。
  （zc/hardware @ 17232a5，合流待协调）
- **F-146 (T2/A-1 v2 retro-fit) evidence 命名对齐 AEL 四档 + 发布记录 fidelity 契约 + approve 批准回填，feat+test+docs，verify.py / release.py / release_audit.py / README**:
  F-128 落地的三档证据分级按总工单 v2 修订对齐 agentic-embedded-lab 的
  claim+fidelity 五级命名 (裁剪 model_dependent): `real-hardware` →
  `hardware_validated`、`simulator` → `simulation_validated`、`static` 不变,
  新增第四档 `production_approved`——**一次性切换不留别名** (仓内无外部
  消费方, 行为变更由本条目与 README 注记说明迁移)。verify.py 新增
  EVIDENCE_LEVELS 四档元组; production_approved 不由 verify 产出, 是
  release_audit 新增 `--approve <tag>` 在发布后对 hardware_validated 记录的
  人工批准回填——record 必须 ① 存在可解析 ② R1~R8 审计无 fail ③ 现有
  evidence == hardware_validated (仿真/静态/已豁免记录不配"投产"), 通过后
  原子写 (F-022 同款 tmp+replace): evidence 翻转 + `production_approved_at`
  批准留痕 + fidelity_boundaries 追加批准声明, signature 保持留空不假装
  已签; R8 对 production_approved 缺批准留痕 = fail (手工改值视同篡改),
  带留痕 = pass。release.py: G2 门措辞同步新命名; 发布记录补 fidelity
  契约字段——`fidelity_boundaries` 按证据等级落"证明了什么/没证明什么"
  边界声明 (默认值表 _FIDELITY_BOUNDARIES, 显式传入胜出)、`limitations`
  缺省空列表 (不虚报)、`signature` 留空占位。release_audit 模块定位从
  "只读"改为"默认只读, --approve 唯一写路径" (模块 docstring 同步)。
  README 证据分级表改四档 + 迁移说明 + fidelity 字段说明。
  测试: test_verify_evidence +1 例 (EVIDENCE_LEVELS 四档契约 + verify
  运行永不产出 approved), test_release +2 例 (fidelity 契约默认/自定义),
  test_release_audit +6 例 (approved 缺留痕 fail / 带留痕 clean / approve
  回填主路径含 signature 不动 / 非真机证据拒绝 / 篡改记录拒绝 / 幂等),
  既有 evidence 字面量全量改名 (9+6+4 处); 全量 752 例仅本机 WSL 缺席的
  9 例 hooks 环境失败 (CI ubuntu 正常)。
  （zc/hardware @ 2d3e9b4，合流待协调）
- **F-147 (T3/N-1) verify --junit-xml JUnit 报告旁路，feat+test+docs，junit_xml.py (新) / verify.py**:
  CI 测试面板只认 JUnit XML — verify 的四态判定与 preflight 拒绝此前在
  GitHub Actions test report 里不可见。新增 `scripts/junit_xml.py` (生成
  逻辑全部住这里, 纯函数可测), verify.py 只做最小接线 (argparse + 唯一
  出口汇点 _output, 模块级 _JUNIT_OUT 由 main 设置): 映射契约按总工单
  v2 N-1 全文——expectations 逐条 → testcase; pass → 直认; fail →
  `<failure type="fail">`; xpass → `<failure type="xpass">` (XPASS 判红,
  文案提示翻转 xfail); **xfail 未翻转 → `<skipped>`** (欠条不是通过,
  报告不计失败, 文档明写); lint/preflight 拒绝 (build/flash/capture 失败
  等没跑到判定的状态) → 期望清单逐条 skipped (ID 从 workspace 的
  expectations.json 现读) + 一条 preflight `<error>` case 点名 status/error;
  **只写实测时间** (testsuite time = elapsed_sec 正数才写, testcase 不编造
  per-case 时长); 父目录自动创建; 写失败不抛 — result 记 `junit_xml_error`
  且**拉低退出码** (ok 判定 + 报告没落盘 = exit 1, CI 必须知情报告缺失);
  早退运行同样经 _output 出报告 (preflight 形态)。
  测试 `tests/test_junit_xml.py` 15 例: 四态映射 / preflight 全 skipped+
  error / 无期望仍留 error case / XML 可解析+计数正确 (failures=2 含
  xpass, skipped=1) / 特殊字符 id 转义不破格式 / time 只在实测时写 /
  父目录自动创建落盘可解析 / 写失败错误信封 / main 端到端 / 写失败拉低
  退出码; 全量 762 例仅本机 WSL 缺席的 9 例 hooks 环境失败 (CI ubuntu
  正常)。
  （zc/hardware @ 0f89c69，合流待协调）
- **F-148 (T4/N-2) 期望判定三件套 — 行终止符防早判 / ordered 按序 / record 命名捕获组，feat+test+docs，expectations.py / expectations_lint.py / verify.py**:
  ① **行终止符语义 (防早判)**: "未终止的值超时才判"——判定发生在采集窗
  超时后, 全文 (含未终止尾行) 参与匹配; 当存在已终止前缀而命中避开它
  (值只落在未终止尾行) 时, 结果行标注 `unterminated_hit: true` (值可能
  在窗口关闭瞬间被截断, "mv=319" 实为 3192 前缀, 数值断言消费方谨慎采信),
  **状态不变零回归** (全文无任何终止行时不标注——半主机收尾常无换行, 无
  相对信号可归因; 该语义取舍登记, 主控可否决)。② **ordered: true 按序
  命中**: texts 依次 find(自上一命中末尾)、patterns 依次
  re.search(output, pos)(自上一 match.end()); 默认 False 既有"任意位置
  命中"逐字节不变; capture_group 数值断言仍作用于 patterns[0] 首个
  match。③ **record 命名捕获组**: patterns[0] 全量匹配 (finditer), 每次
  匹配一行 {组名: 值} — 行级 results[*].records + verify 顶层 `records`
  平铺数组 ([{id, 组名: 值}, ...]); 与 capture_group/min/max **互斥**
  (全量记录 vs 首匹配定界, 二选一), loader 四重校验 (非空字符串数组/
  仅与 patterns 搭配/互斥/命名组须在 patterns[0] 定义) 抛
  ExpectationError, lint 新增 **E12** (record 同判据) 与 **E13** (ordered
  须为布尔), 判据单一事实源不另起分叉。
  测试 `tests/test_expectations_f148.py` 17 例 (独立文件—避免与 P2-3
  双写收敛的共享测试冲突面): 尾行标注/无终止行不标注/截断值仍按数值边界
  fail/标注不翻四态 (含 xfail+尾行命中仍 XPASS 红)/ordered 文本与正则
  顺序成败/无 ordered 键零回归/ordered×capture_group/records 行级+顶层
  平铺/多命名组/无命中空数组/loader-lint 校验×6 (先红后绿);
  test_verify_expectations 的 master 基线钉按新增 records 聚合键同步
  (共享测试文件改动登记)。全量 782 例仅本机 WSL 缺席的 9 例 hooks 环境
  失败 (CI ubuntu 正常)。
  （zc/hardware @ 500bbcf，合流待协调）
- **F-149 (T5/C-1 spike) qemu-system-arm 跑 STM32F103 可行性 — 结论 GO，docs，spikes/c1-qemu-spike/ (新, 可回放现场)**:
  实测环境 QEMU 11.1.0 (Windows x64, winget `SoftwareFreedomConservancy.QEMU`
  一键装; **CI 安装路径: ubuntu `apt-get install qemu-system-arm`**) +
  arm-none-eabi-gcc 10.3.1。机器模型 `-M stm32vldiscovery` (STM32F100,
  Cortex-M3) 确认在 QEMU 支持列表 (另一 M-profile 选项仅 olimex-stm32-h405,
  Cortex-M4)。三个实验 (spikes/c1-qemu-spike/ 可回放):
  ① printf 全文采集 ✓ — semihosting SYS_WRITE0 (`-semihosting-config
  enable=on,target=native`) 输出走 **stderr** (与 OpenOCD semihosting 采集
  stdout+stderr 合并的既有口径一致); ② 超时行为 ✓ — 固件自旋时外部 kill,
  部分输出仍完整可采 (对齐 F-003 归因纪律: 采集超时是工具故障不是程序无
  输出); **关键发现: M-profile 旧 SYS_EXIT(0x18) 被 qemu 无声忽略, 进程
  永不退出** — 必须 SYS_EXIT_EXTENDED(0x20) (r1 指向 64 位
  {ADP_Stopped_ApplicationExit, 0} 内存块) 才干净退出, sim 后端模板与
  C-1 实现须用 0x20, 自旋固件依赖外部 timeout; ③ 附加: USART1 直写 DR
  转发到 `-serial stdio` 的 **stdout** (qemu 不 gate RCC 时钟位) — UART
  备选通道可行。Renode 未测 (本机未装): qemu 通路已证足, 方案定为
  **qemu-system-arm + semihosting 单一后端** (不引 Renode 双方案)。
  结论 **GO** → T6 立项: capture_sim.py 驱动 qemu, method="sim",
  evidence="simulation_validated" (不进发布门禁, F-146 呼应)。
  （zc/hardware @ 335b57e，合流待协调）
- **F-150 (T6/C-1) capture.backend: "sim" — 无板全链路闭环，feat+test+docs，capture_sim.py (新) / verify.py / examples/sim-demo (新) / ci.yml / machine.example.json / .gitignore**:
  基于 F-149 spike GO 结论, qemu-system-arm + semihosting 单一方案 (不引
  Renode)。新增 `scripts/capture_sim.py`: 命令形态 `-M <machine> -kernel
  <elf> -semihosting-config enable=on,target=native -nographic -no-reboot`
  (spike 实证); exe 解析链 config capture.sim.exe > machine.json **qemu_exe
  (新可选键, 模板已注)** > PATH > 缺省名; 控制流契约与 capture_semihosting
  同款 (成功返回 (stdout, stderr) / 超时 SimTimeout 携 proc 不收尸 / 异常
  原样抛), communicate 双管道排空 + stdin DEVNULL (F-123 readline 地雷不在
  本路径); qemu 缺席的 WinError 2 裸抛改为点名 exe+解析来源的可行动报错。
  verify.py 分派: backend=sim → flash 步骤 skipped (带 reason), 内核 =
  config capture.sim.kernel > 构建 details.elf_file (--no-build 走
  state.json last_build), 缺内核/文件不在场 → capture_failed 早退;
  capture method="sim"、evidence="simulation_validated" (F-146 四档直接
  生效); **不持 F-145 设备锁、不跑 F-046 HIL 守卫、不落 HIL 台账** (sim 非
  硬件步骤, CI 可并行); post_reset 自动 skipped; 判定逻辑零改动——同一份
  expectations 四态判定, F-148 record 命名捕获组在 sim 下照常提取。
  _finish_capture_timeout 参数化 method/tool (sim 超时复用 F-003 收尸/
  归因出口, OpenOCD 口径逐字节不变)。**CI 大奖**: examples/sim-demo
  (微型 Makefile 工程 + 自带 .workbench 契约, 四态齐备含 F-148 record)
  + ci.yml 新 `sim-demo` job (apt 装 qemu-system-arm + gcc-arm-none-eabi →
  写 CI machine.json → 端到端 verify)——"陌生人克隆"路径第一次覆盖
  build→capture→judge 闭环判定链。施工实录: -O1 下固件 fault 进不完整
  向量表 (HardFault 向量取到 .text 字节被当指令执行 → qemu 报 Unsupported
  SemiHosting SWI 0xdeadbeef), 补全向量表 + 模板定 -O0 后端到端绿;
  .gitignore 为 sim-demo 的 .workbench 契约文件开白名单 (state/build 仍
  不入库)。README: 5 分钟上手加"无板闭环"路径, 证据表更新, 工具速查补行。
  验收: 本机 Windows 真跑端到端绿 (build 0.3s → qemu 0.4s → 四态判定
  status=ok, evidence=simulation_validated, records=[{id: FR-ADC-01,
  mv: "3192"}]); 真机路径回归零影响 (791 例仅 9 例本机 WSL 环境失败);
  文档明写 sim 证据不进发布门禁 (README 证据表 + G2 契约)。
  测试 `tests/test_capture_sim.py` 9 例 (解析链×3/命令形态+stdin DEVNULL/
  SimTimeout 携 proc/端到端 green 钉 flash-skip+method+evidence+零锁/
  缺内核 capture_failed/sim-demo 契约 lint+四态齐备)，先红后绿。
  （zc/hardware @ a6c277f，合流待协调）
- **F-151 (T7/N-4) evidence_export — verify 结果/发布记录 → GITHUB_STEP_SUMMARY，feat+test+docs，evidence_export.py (新) / ci.yml**:
  CI 测试页要人话摘要 — verify --json / 发布记录渲染成 Markdown 判定报告
  (四态表 ✅/❌/⏭/❌ + record 提取值 + F-146 fidelity 字段 + junit 报错
  留痕 + 采集输出前 500 字符折叠块), 写入 GITHUB_STEP_SUMMARY (追加语义);
  环境变量不在场/写失败时回落 --out (缺省 job-summary.md)——**if: always()
  安全**: 输入缺失/非法 JSON 只 exit 2/1 报错不抛 traceback, CI 失败运行
  的摘要步骤不会把绿变红。脱敏统一走 `redact()`: Windows 盘符路径与
  POSIX 家目录族 → `<path>` (workspace 根/TOOLKIT_ROOT → `<toolkit>`,
  长前缀先替换), **machine.json 内容从不被读取** — 摘要可能进公开 CI 页
  (SENSITIVE_FINDINGS 脱敏口径)。ci.yml sim-demo job 接入实际用法
  (`tee verify-result.json` + `if: always()` 摘要步骤) 作文档示范。
  测试 `tests/test_evidence_export.py` 12 例: 渲染×3 (四态标记/record 值/
  junit 报错/发布记录含批准留痕与签名占位) / 脱敏×3 (双平台路径/长前缀
  优先/machine.json 键值零进入红线钉) / 降级落盘×3 (无 env 回落/GH 追加
  语义/GH 写失败回落并留痕) / CLI×3 (端到端脱敏输出/非法 JSON exit 2 无
  traceback/缺失输入 exit 2)，先红后绿; 全量 803 例仅 9 例本机 WSL 环境
  失败 (CI ubuntu 正常)。
  （zc/hardware @ 63dbb78，合流待协调）
- **F-152 (T8/D-1) 真机 CI 冒烟 workflow — self-hosted runner 门控，feat+test，hw-smoke.yml (新) / tests/test_workflows_valid.py (新)**:
  新增 `.github/workflows/hw-smoke.yml`: `workflow_dispatch` 手动触发 +
  `if: vars.HW_RUNNER_READY == 'true'` 仓库变量门控 — **仓库未配置真机
  runner 时永不运行**, 主 CI (ci.yml) 零影响。内容: self-hosted windows
  runner 上 doctor 环境矩阵 (含 SWD 连通性) → 仓库变量 `HW_VERIFY_PROJECT`
  在场时对指定真机工程跑完整闭环 verify (schedule origin, F-046 审计
  口径; 未设置则仅 doctor 冒烟——真机工程不在仓内, 指向由维护者配置) →
  F-151 evidence_export 摘要 (if: always())。与主 CI sim-demo job 的分工
  文档化: sim 无板闭环在主 CI, 真机 hardware_validated 证据走本 workflow。
  验收: 双 workflow `yaml.safe_load` 本地校验通过 (施工中修掉两处
  "name/run 值含 ': ' 被 YAML 当映射"错误——一处在本文件, 一处在 F-151
  的 ci.yml machine.json 步骤); 回归钉 `tests/test_workflows_valid.py`
  3 例 (双文件可解析 / 门控契约钉含 `on:`→True 的 YAML 1.1 坑 / 主 CI
  六 job 清单完整; pyyaml 缺席环境自动 skip——CI 各 job 零第三方依赖
  纪律不破)，先红后绿。
  （zc/hardware @ 012691b，合流待协调）
- **F-153 (T9/D-3) README 生态位与路线图更新，docs，README.md**:
  新增"生态位"短节: 同类一句带过 (agentic-hil 的 MCP+租约+plan 门禁 /
  AEL 的仿真控制面与 claim+fidelity / pytest-embedded、Renode 的仿真判定
  后端 / hardci、jlink-mcp 的分发路径), 强调本仓独有链路——需求→判定→
  发布门禁→事后审计→知识沉淀的完整治理链六点 (四态判定+XPASS 判红 /
  FSD 对账 / G0-G3+R1-R8 证据四档门禁审计 / feedback 校准 / 寄存器知识库
  +代码生成 / 构建错误知识库)。路线图重构为两节: "已落地/立项方向"登记
  MCP 接口 (F-130 落地)、无板仿真闭环 (F-150 落地+spike F-149)、分发形态
  (PyPI/uvx/插件——**已立项未实施**, 风险点=包数据定位策略)、真机 CI 冒烟
  (F-152 门控形态), 各带调研来源; "已知遗留"节保持 F-031/F-032 等既有
  编目不动。措辞逐条对仓内实际能力核对过 (mcp_server.py / capture_sim.py /
  hw-smoke.yml 均在库), 禁止超前宣传 (F-124 纪律): 分发形态如实标"未实施"。
  （zc/hardware @ 482ba5d，合流待协调）

## Unreleased — 2026-09-12（F-117~ 第三方审查工单第一批 P0 逐条清账）

- **F-117 处置（工单 P0-1 is_mux_alive Windows 杀进程，fix+test，serial_runtime.py / serial_mux.py）**:
  `os.kill(pid, 0)` 在 Windows 上非探活——CPython 对非 CTRL 类信号一律
  `TerminateProcess`，每次开串口（`open_serial_port → get_mux_info → is_mux_alive`）
  都会无条件杀掉被探测的 mux 进程；PID 不存在时 OpenProcess 失败抛 SystemError
  穿透 `(ProcessLookupError, PermissionError)` 捕获面。修复: Windows 分支改
  TCP 连通性探测（`connect_ex(("127.0.0.1", tcp_port)) == 0` 即存活，mux 本就是
  本机 TCP 服务），POSIX 保留原语义。`serial_mux.py:449-459` 的逐字拷贝删除，
  改 import 共享实现（收编方向见工单 P2-1，本项完成 is_mux_alive 一半）。
  当前被 mux 的 socat Linux 门掩蔽、`--no-pty` 落地后即爆，属提前拆弹。
  测试 `tests/test_mux_alive_probe.py` 6 例: Windows 零 os.kill / 死端口 False /
  缺 tcp_port False / POSIX 双 pid os.kill / 身份钉 `serial_mux.is_mux_alive IS serial_runtime.is_mux_alive`。
- **F-118 处置（工单 P0-6 EXC_RETURN 解码索引错误，fix+test，hardfault.py）**:
  `diagnose` 旧实现 `idx = lr & 0xF` 配 4 项表——合法值 0xFFFFFFF1/F9/FD 分别
  落 1/9/13，最常见的 0xFFFFFFF9（返回 Thread/MSP）恒落 "unknown"，0xFFFFFFF1
  被错标。修复: 按 ARMv7-M 语义 bit3(返回模式)/bit2(返回堆栈) 取
  `idx = (lr>>2)&3` 映射回 F1/F5/F9/FD，文案改为"返回到哪"口径，保留值 F5
  （M3 上 Handler+PSP 非法组合）显式标注不再静默 unknown。
  测试 `ExcReturnDecodeTests` 4 例（F1/F9/FD/F5，先红 4 后绿）。
- **F-119 处置（工单 P0-4 gen_adc 通道域校验，fix+test，gen_periph.py）**:
  `gen_adc` 对 ch 零校验——`--ch 20` 写 SMPR1 保留位（硬件静默无效），负数
  生成负位移 C 代码（UB）；且 adc 分支是 `main()` 里唯一裸 `print` 出口
  （F-103 的 `_emit` ERROR→exit 1 收敛漏网），错误产出恒退 0。修复: 库级
  `0<=ch<=17` 显式 ERROR（仿 gen_pwm F-103 三连守卫），CLI 改走 `_emit`，
  16/17 内部通道（vrefint/temp）合法放行并生成"无需外部引脚"注记，
  `--ch` help 同步 ADC 范围（不设 choices: PWM 1-4 / ADC 0-17 共用参数，
  choices 取交集会伤另一侧）。测试 `GenAdcTests` +4 例（越界/边界/内部注记/
  CLI exit 1，先红 4 后绿）+ `test_adc_type_requires_pin` 等既有钉零改动。
- **F-120 处置（工单 P0-2 JSON 模式失败退出码为 0，fix+test，openocd_run/gdb/telnet + serial_mux）**:
  执行失败的 JSON 出口只 output_json 不退出（run `return`、gdb/telnet 落
  if/elif/else 后隐式退 0、mux main 全程无退出码），而同文件早段校验失败
  JSON 分支是 exit(1)——同一契约自相矛盾，机器消费方按 rc 判成败会漏报。
  统一为 `output_json(result); sys.exit(0 if status=="ok" else 1)` 覆盖四脚本
  执行结果出口（telnet 本地 `output_json` 拷贝暂留，收编在工单 P2-1 方向
  一并处理; 早段校验出口本就正确、零改动）。注: mux `stop` 未运行按既有
  契约是 error（not_running）→ 现在退 1，属契约统一而非回归; 全仓无
  subprocess 依赖 mux 退出码, verify.py 不在此列。
  测试 `tests/test_json_exit_code_contract.py` 8 例: 进程内 mock 驱动 main,
  error→1 / ok→0 正反各钉（先红 4 后绿），gdb 用假 proc 覆盖"真跑失败"分支。
- **F-121 处置（工单 P0-3 gdb server 启动失败孤儿进程，fix+test，openocd_gdb.py）**:
  finally 旧条件 `command != "server"` 不区分"启动失败"与"常驻服务正常退出"
  ——server 模式 ready 未达成（超时但进程仍活）时 sys.exit(1) 穿过 finally
  也不 cleanup，OpenOCD 留存独占 ST-Link。修复: `server_ready` 标志区分两态，
  仅 ready 成功的常驻 server 跳过 cleanup，启动失败经 SystemExit 照常回收。
  测试 `tests/test_gdb_server_orphan_cleanup.py` 3 例: 启动失败必 cleanup /
  ready 成功不回归 / 非 server 模式原行为零改动（先红 2 后绿）。
- **F-122 处置（工单 P0-5 gen_pwm TIM1 缺 BDTR.MOE 永远无输出，fix+test，gen_periph.py）**:
  TIM1 为高级定时器，MOE=0 时 OC 输出被硬件强制关闭（RM0008 §17.4.23）——
  旧版生成时钟/GPIO/PSC/ARR/CCR/CCMR/CCER/CR1 全套唯独缺 BDTR.MOE，编译通过
  但永远无波形（B 类静默缺陷）。TIM1 是合法输入（TIM_BUS F-077 认真处理 APB2、
  gen_timer_int 处理 TIM1 向量），故按工单推荐方案 a 补齐: timer==TIM1 追加
  `TIM1->BDTR |= (1<<15)`，TIM2~4 无 BDTR 寄存器不得误加。语法烟测的 stub
  契约本就含 BDTR 成员，`pwm-tim1-apb2` 用例即覆盖 TIM1 输出。templates/docs
  无引用（grep 零命中）。测试 `GenPwmTests` +2 例（TIM1 有 MOE / TIM2~4 反向
  钉无 BDTR，先红 1 后绿）+ 烟测 67 例全绿（本机 arm-none-eabi-gcc 在场实跑）。
- **F-123 处置（工单 P0-7 wait_server_ready 阻塞 readline 使 timeout 失效 + 长会话不排空 stderr，fix+refactor+test，openocd_runtime/gdb/telnet/itm/run）**:
  三份拷贝（gdb/telnet/itm 的 wait_server_ready）同病——`proc.stderr.readline()`
  在"进程存活但沉默"时无限阻塞，外层 while-timeout 永不可达（timeout 形同虚设）;
  且 gdb server 常驻与 itm 主循环 ready 后无人再读 stderr，OpenOCD 刷日志填满
  管道缓冲（~64KB）后自身阻塞→全链死锁。收编为 openocd_runtime 单实现（正解
  同 capture_rtt daemon 排空先例）: `_start_stderr_pump` daemon 线程把 stderr
  灌入有界队列（满丢最旧保活性），主循环 `q.get(timeout=0.1)` 非阻塞轮询墙钟
  真超时; `wait_server_ready`（gdb/telnet 口径）与 `wait_itm_ready`（itm 口径:
  全行收集/critical 即时否决/1s grace——契约原样保留）分立，itm 的 error: 词表
  与 server 版不同属真分叉不强并。同批收编 `build_openocd_cmd`（gdb/telnet/run
  三副本→参数化单实现, run 传 gdb_port=telnet_port=None 关端口行输出与旧副本
  逐元素一致; itm 扩展版 F-029 裁决保留本地）、`cleanup`（gdb/itm 逐字副本 +
  telnet cleanup_proc→单实现+别名）、itm 的 start_openocd_server 第三份逐字副本。
  四入口本地定义全删改 import 再导出。测试: 新 `tests/test_openocd_startup_wait.py`
  10 例（timeout 真生效×2 / server 口径语义×4 / itm 口径×3 / 真子进程 3.2MB 灌
  stderr 排空不死锁×1——末项即"长会话死锁"的直接回归钉）+ `test_openocd_dedup.py`
  补三件套身份钉与 itm 入 start_server 钉名单。
- **F-124 处置（工单 P1-1 CI 增加 Windows 矩阵，change，ci.yml）**:
  四个 job 全跑 ubuntu-latest，而 README 宣称"Windows 为主要开发/真机平台"
  与"Win/Linux 全绿"——CI 从未在 Windows 验证过，Windows 专属测试
  （test_verify_failure_paths 的 CREATE_NEW_PROCESS_GROUP 钉）恒 skip，宣传
  与事实矛盾。unittest job matrix 扩为 os:[ubuntu, windows]×py[3.10,3.12]
  （fail-fast:false 已有, 每平台注入 PYTHONIOENCODING/PYTHONUTF8 防中文
  stderr 在 ANSI 代码页上乱码/报错）。syntax-smoke 暂留 ubuntu（arm-none-eabi
  安装脚本平台专属, 工单允许后续再扩）。.gitattributes 现仓已有, checkout
  行尾归一行为两平台一致。**注: 本笔在 Windows runner 上的首跑属"立此存照"
  ——若暴露存量 Windows-only 失败, 按 F 编号记账修复, 不回头降级矩阵。**
- **F-125 处置（工单 P1-2 测试类定义在 unittest.main() 之后，fix，test_gcc_build.py）**:
  `MakeTimingScaleTests`（F-099 回归钉）定义在 :84-85 的 `unittest.main()`
  之后——单文件直跑时该类不被收集, 钉形同虚设。`__main__` 块挪至文件尾并
  注记原因。全仓扫描（grep 行号序比对）: 其余文件均无同类问题
  （test_release.py 无 main 块属 collect 友好而非缺陷）。验收:
  `python tests/test_gcc_build.py` 实跑 **Ran 9** 且 OK（修复前旧文件实跑
  Ran 7——两个 F-099 钉缺席）。
- **F-126 处置（工单 P1-5 CI 引入 ruff lint 门禁，change，ruff.toml / ci.yml / 30 文件清理）**:
  仓库从未有 lint/类型检查。起步: `ruff.toml` 选默认 E/F、白名单登记四项
  纯风格存量债（E501 行宽 491 / E741 19 / E701 15 / E402 3——sys.path
  bootstrap 启动模式属标准用法）；正确性类逐条处置——F541 ×136 安全自动修
  （`f"{{}}"` → 字面 `{{` 的转义行为经 gen_periph 全套母版钉验证不变）、
  F401 基线 44 处: 死 import 删除 35 处（capture_rtt.os / verify.hashlib / duration_profile.statistics（P2-6 顺带提前做一条）/ serial_runtime.signal
  / 四入口冗余再导出 / 六串口工具 Path 等——删前逐一 grep 确认无 mod.X
  属性面消费方; verify.py F-041/055/058/059 再导出有 test_doctor/test_fixture_doctor/
  test_checkpoint_ledger 钉消费, 余 9 处补 noqa: F401 声明再导出契约）、
  F841 ×9 死局部量删除
  （gen_periph.nss_port / telnet.start_time / serial_runtime.local_cfg /
  svd_to_json.incr+merged / handoff_guard.commit / verify 测试块 analyze_result）、
  F811 ×1 test_serial_mux_lifecycle 尾部重复 import 删除。ci.yml 新增 lint job
  （astral-sh/ruff-action@v3, `ruff check scripts tests`）。验收: 本地 ruff
  All checks passed + 全量 **653 例零测试文件语义改动仍全绿**（清理纯减法）。
- **F-127 处置（工单 P1-3 state.json 读改写竞态丢更新，fix+test，runtime_common.py / serial_mux.py / serial_runtime.py）**:
  F-019 的原子替换只防撕裂不防丢更新——serial_mux start 的"取快照 → 起子进程
  等数秒 → 旧快照整体覆盖落盘"与 `update_state_entry` 的无锁 RMW 互相静默回滚
  对方写入（两个工具同时 update 不同 category 同丢）。修复: 新增
  `runtime_common.state_write_lock`——O_CREAT|O_EXCL lockfile + 超时重试 +
  finally 删除，进程内 threading 锁与跨进程 lockfile 双层（lockfile 只辨进程
  不辨线程）; 陈旧锁回收只认超龄（Windows 不做 PID 探活, F-117 教训: os.kill
  在 Windows 是 TerminateProcess 不是探活; POSIX 用信号 0 真探活）+ holder==本
  pid 不回收防线程误拆; 等锁超时向 stderr 诚实告警后降级无锁执行（state.json
  是可再生缓存, 工具卡死比丢一次更新更糟），绝不改判定绝不阻塞。四处 RMW 收编
  持锁读最新再改: `update_state_entry`、serial_mux start 的僵尸清理与落盘、
  stop/status 清理路径、`get_mux_info` 探活失败清理。测试
  `tests/test_state_write_lock.py` 7 例: 双线程交错 update 双存活（写盘窗口
  拉宽复现旧竞态）/ 锁文件建删 / holder pid / 超龄锁秒抢 / 超时降级 stderr
  留痕 / mux mutate 不回滚他人条目 / 读改写调用序钉（先红后绿——红灯由
  no-lock 桩实测双更新必丢其一）。
- **F-131 处置（工单 P2-2 Keil 退役清扫收尾，fix+test+change，6 文件）**:
  ① `doctor.py` `_DOCTOR_KEYS` 移除 `uv4_exe`（与 machine.example.json
  "仓内零 Keil 引用"对齐; `load_machine`/doctor 按下标取键，旧 machine.json
  残留该键自动容忍——本机 machine.json 实测含 uv4_exe, 行为零变化只是不再
  进报告），`test_doctor` 三处键集钉同步 + 新增"旧键无害"反向钉；
  ② `failure_context.py` build_failed agent_hint 的 "ARMCC V5 C90
  incompatibility" 换 GCC 诊断语境（-Wall/C23/链接脚本越界）；
  ③ `gen_periph.py` gen_usart printf 重定向从 Keil Microlib
  `int fputc(int, FILE*)` 改 newlib 系统桩 `int _write(int fd, char*, int)`
  （fputc 在 GCC/newlib-nano 下 printf 根本不调用——重定向静默失效;
  `_write` 形态经 arm-none-eabi-gcc -fsyntax-only 四变体实测选定，含
  `#include <unistd.h>` 落在生成块内/函数体内两态）, 母版钉
  `test_gen_periph:169` 同步为 `_write` 正钉 + `fputc` 反向钉；
  ④ `gcc_build.py` artifacts 键表删死键 `axf_file`（Keil 产物, gcc details
  从不产出, elf_file 才是 GCC 侧主产物）；
  ⑤ `cube_to_keil.py` 改名 `cube_usercode.py`（git mv, 工具与 Keil 无关——
  服务 CubeMX 重生成的 USER CODE 保全）: docstring 第 4 步 "Keil 编译验证"
  改 GCC 验证、PROJECT_ROOT 锚从 `parents[1]` 死锚仓根改
  `wb_common.find_project_root` 懒解析（import 期零 IO 零 exit, 纯函数
  `extract_user_code/_dedent` 可安全 import; 命令入口 `_bind_roots()` 发现
  失败体面 exit 1 + 中文指引），`test_zero_cov_finish`/
  `test_coverage_lint_reachability` 引用同步（alias import 保留旧符号面）。
  ⑥ `machine.example.json` _help 与 doctor 实际口径核对后更新（三键预检 +
  uv4_exe 旧键容忍声明）; doctor.py/verify.py 帮助文本"四键→三键"
  **拆挂**——verify.py 是并行会话在改文件（F-128~130 工单二），单行文案
  修复并入 P1-4（verify 重构）一起做，避免搅动他人在制品。
  测试: 定向 13 模块（doctor/gen_periph/smoke/gcc_build/zero_cov/
  reachability/failure_hints/hooks/machine_fallback 等）全绿。
- **F-132 处置（工单 P2-5 文档漂移同步，docs+fix，hooks-install.md / test_hooks_behavior.py）**:
  ① `docs/hooks-install.md` "已知限制（F-096 登记, 修复待拍板）"节改写为
  "F-096 已修复"事实态（hooks 三脚本 2026-09-09 已 --cached 优先+工作树
  回落, 金丝雀组已翻转改名）；② `test_hooks_behavior.py` 模块 docstring
  从"行为记录+缺陷登记, 不是回归钉"改写为回归钉口径（与 :110 翻转注记
  对齐）；③ :74 注释 typo "System32\x08sh.exe"（写注释时 `\b` 被转义层吃掉
  成退格控制符）修为可见文本 `System32\bash.exe`——F-053 同款教训的又一例,
  docstring/注释含 `\b` 一律用 raw 字符串或双写。
- **F-133 登记（工单 P2-6 边角缺陷打包，test-only 红基线，实现移交 zc/hardware）**:
  `tests/test_p2_edge_pack.py` 16 用例 22 钉先红入账覆盖 a~k——a 过滤
  fail-closed / b 物理门 expected<=0 守卫 / c svd_to_json 死函数+meta 覆写 /
  d rm_lookup format_result 参数化 / e duration_profile 共享根发现 /
  f telnet 地址显式解析 / g operation_mode JSON 契约 / h 三入口 ROOT_DIR 死锚 /
  i Popen 平台守卫 / j save_json_file tmp 残骸 / k serial_runtime 注解。
  j 项设计注记: 真实落盘 + os.replace 失败制造 tmp（mock write_text 不落盘
  是假绿陷阱——已修）。基线实跑 **16 例全红（15 failures + 7 errors 含 subTest）**;
  实现与转绿由 zc/hardware 完成（桌面《zcode 任务清单 v2》T0 项），本条待合流补账。

## Unreleased — 2026-09-12（工单二: GitHub 同类项目借鉴落地）

- **F-128 (工单二 A-1) verify --json 证据分级字段 evidence，feat+test+docs，verify.py / release.py / release_audit.py**:
  借鉴 agentic-embedded-lab 的 claim+fidelity 概念（"仿真通过永不升级为硬件等价
  声明"）。verify 结果 JSON 顶层新增 `evidence` 字段，三档取值:
  `real-hardware`（capture 后端 rtt/semihosting 实跑）/ `simulator`（sim 后端,
  C-1 预留, 方法映射表落位即生效）/ `static`（仅构建+lint、capture 未跑成——
  build/flash 失败早退与 capture_failed 一律 static, 不给"差一点就是真机"的
  模糊地带）。实现取 main() 唯一出口汇点 `_output` 统一落字段（八处出口零
  逐点改动）, 判据 = steps.capture 实际后端, 判定 verdict 与证据等级正交。
  release.py: G1 结果透传 evidence 入发布记录; G2 新增证据等级门——非
  real-hardware 拒绝发布, `--allow-non-hardware-evidence` 显式豁免并以
  `evidence_waiver: true` 留痕入档（旧版 verify 无 evidence 键按 static 拦）。
  release_audit.py: 新增 **R8** 证据等级一致性——缺 evidence（R8 之前旧记录）
  警告; 非 real-hardware 且无豁免留痕 fail（防门禁被绕过/记录被篡改）; 有豁免
  留痕警告可见; real-hardware 带豁免留痕按字段矛盾警告。README 效果预览的
  0.2 真机实录按 F-034 诚实化原则不加字段、以加注补当前输出契约（含三档表）。
  测试 `tests/test_verify_evidence.py` 14 例（三档映射/未知 method 落 static/
  四态判定×真机与 sim 正交/早退出口不缺键/main() 成功线端到端/--no-flash 不
  降级）+ test_release 7 例（G2 证据门拦 sim/缺键按 static 拦/豁免旗标留痕/
  build_record 透传与缺省 static）+ test_release_audit 5 例（R8 四分支+static
  拦截），先红后绿; 全量 660→686 全绿（仅本机 WSL 缺席的 9 例 hooks 环境失败,
  CI ubuntu 正常）。
- **F-129 (工单二 A-2) verify 判定结束后硬件自恢复 post reset，feat+test+docs，openocd_runtime.py / verify.py**:
  借鉴 agentic-hil 的失败自恢复——"板子状态不留给下一次运行"。旧行为判定后
  无论红绿都不复位目标, 超时/卡死场景留下挂着断点或半初始化外设的板子污染
  下一次 verify。新增共享函数 `openocd_runtime.reset_target(exe, cfg)`:
  `openocd -f <cfg> -c init -c "reset run" -c shutdown` 形态, cfg 缺省与
  step_flash 同款 stlink+stm32f1x（exe 由调用方经既有 resolve 链取好传入,
  本函数不读 machine.json 保持纯函数）; 判据沿 swd_probe 内容口径
  （"shutdown command invoked" 在场且无 "init mode failed"——克隆适配器偶发
  非零退出不否决）。verify.py 正常路径判定结束后调用: flash 实际发生
  (steps.flash.status=="ok") 且 capture.post_reset 非 false 才触发, 结果落
  顶层 `post_reset`: "ok"|"failed"|"skipped"——复位失败仅 stderr 告警, 绝不
  改判 verdict; --no-flash / flash 未跑成 / 无判定的早退出口 (build/flash/
  capture_failed) 一律 skipped 不触发。6 处既有 main() 驱动测试补 reset_target
  mock（本机有真 openocd+ST-Link, 测试零触硬件纪律）。README config 片段补
  post_reset 键说明。测试 `tests/test_verify_post_reset.py` 13 例
  （reset_target 内容判据×7 含超时/OSError/非零退出容忍; main 流: FAIL 判决
  后复位被调 / 绿也复位 / 复位失败 verdict 不变 / --no-flash / post_reset:
  false / flash 失败早退不复位且无字段），先红后绿。
- **F-130 (工单二 A-3) MCP server 包装现有工具，feat+test+docs，mcp_server.py (新) / hardfault.py**:
  借鉴 agentic-hil / hardci / jlink-mcp 的第一接口形态: agent 经有界 MCP 工具
  使用本工具库, 不再靠 shell 拼装。新增 `scripts/mcp_server.py` (stdio
  transport) 六工具: run_verify / lint_expectations / gen_peripheral /
  rm_lookup / diagnose_hardfault / doctor。两条铁律第一版守住 (agentic-hil
  安全设计): ① 工具 = 对现有脚本的子进程调用透传, 零业务逻辑复制 (CLI 仍是
  唯一事实源, 注册表单一数据结构, 测试钉"每个工具映射的脚本真实存在"); ②
  入参白名单校验——未知键拒绝、值以 "-" 开头拒绝 (flag 注入)、整数边界/正则
  逐项校验、bool 显式类型检查 (True 不得冒充 ch=1)、工程根必须存在
  .workbench/config.json (不给文件系统探测面), **不给 agent 任意 shell**。
  架构: plan_tool_call (纯计划层, 校验→argv/stdin/cwd/timeout) + 
  run_planned_call (子进程透传, F-120 后 returncode 判 ok, JSON 结果与
  stderr 尾巴透传, 本层不加工语义)。MCP SDK 可选依赖 requirements-mcp.txt
  单列, 缺失时给可行动报错 (指向安装命令, 注明其余工具零依赖不受影响);
  仓根 .mcp.json.example 模板入库 (.mcp.json 已在 .gitignore, 照抄
  machine.json 模板惯例)。hardfault.py 新增 `--no-probe` 仅解析通道
  (MCP diagnose_hardfault 底座): 跳过 OpenOCD 现场读取, 仅用 --fault-text
  层 1 [HF] PC=/LR= 行出 fault_site+符号解析, 状态诚实标 parsed_text_only
  / no_fault_marker, 无 live 寄存器不伪装完整诊断。README 新增"MCP 接入"节
  (含 Claude Code .mcp.json 配置示例) + 工具速查表补两行。
  测试 `tests/test_mcp_server.py` 27 例 (注册表完整性/工程守卫×4/参数白名单
  ×6/分发计划×5/mock 子进程透传与错误透传×4/SDK 缺失文案×2/--no-probe
  专项×3 含"绝不触 run_openocd_diag"安全钉)，先红后绿。

## Unreleased — 2026-09-10（F-103~F-107 P3 清账第一轮：边界报错泛化 / 迁移告警 / ID 唯一性 / 过滤收窄 / 文档回填）

- **F-103 处置（审计 P3 数值边界组，fix+test，gen_periph.py）**: 四项
  "静默产出错误配置"统一改为显式 ERROR（F-086 报错路线泛化）——
  ① `gen_systick` LOAD 无 24 位上限（`--freq 2` → 35999999 > 0xFFFFFF
  被硬件截断; 实测边界: 最低可表 5Hz, freq≤4 报错）;
  ② `gen_usart` 低波特率 mantissa 越 12 位域（RM0008 §27.5.5 BRR
  DIV_Mantissa=bit[15:4]; USART2@300 报错, @600 起有效, 1200 反向钉不误伤）;
  ③ `gen_pwm` `ch≥5` 写 CCR5 保留位硬件静默无效 + `duty∉[0,100]` +
  `freq≤0` 除零 → 三连前置校验;
  ④ `gen_gpio` 未知 mode 静默降级 0x3 推挽（旧测试 `weird-mode` 契约
  翻转为 ERROR 钉; 既有契约测试先红后绿）+ `--mode` 加 argparse
  choices（mode_map 提为模块级 `GPIO_MODE_MAP` 单一事实源, 两处判据
  永不漂移）。新增 CLI 退出码钉: 全部 ERROR 出口经新 `_emit()` 收敛
  （exit 1, F-086 timer-int 通道行为不变——subprocess 反向钉全程保持）。
  测试 `NumericBoundaryTests` 5 例 + 契约翻转 1 例。
- **F-104 处置（审计 P3 expectations 静默失效，change+test，verify.py）**:
  `.workbench/expectations.json` 存在时 `config.verify.expect`/
  `expect_patterns` 整体不参与判定曾是**静默**行为——双配工程改 expect
  的人得不到反馈。manifest 模式检测到被遮蔽的 legacy 配置即向 stderr 打
  迁移告警（只告警不改判定）。测试 4 例（触发 + 双反向钉: 单配 manifest
  与纯 legacy 工程不得被噪音骚扰）落 `ExpectationsMigrationWarningTests`。
- **F-105 处置（审计 P3 feedback_db 同秒覆盖，fix+test，feedback_db.py）**:
  事件 ID 秒级粒度, 同秒两笔落账 → 后者覆盖前者 events/<eid>.json,
  主索引却记两条。`log_event` 自动 ID 冲突时追加 `-2`/`-3` 序号（显式
  传入 ID 尊重调用方不改名; 首笔 ID 格式不变向后兼容）。测试
  `SameSecondEventIdTests` 2 例（固定时间戳三连落账 ID 互异 + 三笔详情
  互不覆盖在盘; 显式 ID 反向钉）。
- **F-106 处置（审计 P3 capture 黑名单误杀，fix+test，failure_context.py）**:
  `_filter_capture_lines` 第二层从**子串包含**黑名单收窄为**行首锚定
  正则**白名单化噪声形态——固件正文含 "GDB"/"http://"/"dropped" 不再被
  整行误删（旧 `xPSR:`/`Info :`/`Warn :` 裸串项与 `_LOG_PREFIX_RE`
  重叠, 随收口删除; 正则 IGNORECASE 兼容大小写变体）。测试 2 例
  （5 行含噪声词正文全保 + 9 种真实 OpenOCD banner 行首形态全滤）。
- **F-107 处置（审计 P3 文档卫生，docs×3）**: ① README「多 MCU 评估——
  见 docs 档案」悬空指针（docs/ 已迁出仅剩 hooks-install.md）→ 改为直接
  陈述（暂缓+esptool/probe-rs 路线保留前置项清单）; ② OPENSOURCE_READY
  快照回填——F-3 行 ⏳→✅（经 F-026 落地 tempfile 化）、handoff 分支行
  补处置去向（F-070 + 09-09 tag 删除）、第五节加 F-107 实况注（118 受
  跟踪文件/0.5 材料/502 基线, 快照原貌保留不删）; ③ SENSITIVE_FINDINGS
  F-3 "尚未拍板"补处置结果段（与文件头 F-026 指向收口一致）。
- 测试 **502 → 515 collected**（净 +13 用例，F-108 按复审 M-1 订正口径——
  首记 "+7" 系 collected 502 与 passed 509 混减的机械错误; `git grep -c
  "def test_"` 两 revision 实测 504→517）, subtests 另计 207; 全量
  **509 passed, 6 skipped** 实跑绿; `coverage_lint --strict` 未覆盖清单
  保持 0。仍挂账（本轮未动）: 时钟树参数化 `--pclk`（架构增强非缺陷）、
  SCB CFSR/HFSR 粘滞位（需真机取证）、0.5 真机门禁（等板子）。

## Unreleased — 2026-09-11（F-110 gen_periph --hclk 时钟树参数化：P3 架构增强项落地）

- **F-110 处置（审计 P3「时钟树前提硬编码」，feature，Orchestrator 亲执行;
  spec: embedded-handoff `docs/superpowers/specs/2026-09-11-f110-hclk-param-design.md`）**:
  新增单一入口 `--hclk <MHz>`（默认 72, 合法域 [2,72], 越界经 `_emit`
  ERROR→exit 1——F-103 边界纪律）, 按 F103 **标准 APB 分频假设**
  （HPRE=1/PPRE2=1/PPRE1=2, CubeMX 复位默认）推导：APB2=hclk、
  APB1=hclk//2（floor）、TIM2~4 内核=APB1×2=hclk（RM0008 §7.3.7 双倍
  特性抵消）、SysTick=hclk。八常数点收敛到单一事实源 `apb_clock_mhz`：
  usart 三目 72/36、systick 72000000×3 处、pwm/timer-int 默认参
  （`tim_clk_mhz: 72→None`, 优先级契约: 显式 tim_clk > hclk 推导）、
  i2c `pclk1=36`、spi `SPI_CLOCK_BIT` 表内频率字面量退化为总线归属、
  adc ADCPRE 从固定 /6 改**自动选最小合规分频**（/2~/8 中首个 ≤14MHz,
  KB 明文上限; hclk=72 还原 /6 逐字节不变）。
  **兼容性核心性质（测试证明非口头）**: 缺省 72 时七个生成器输出与
  master `ef6ffa0` 逐字节一致（DefaultCompatTests 显式传 72 == 缺省 ×7
  + 既有四测试文件零修改全绿——首记"81 例"系手加漏数 syntax_smoke 3 例,
  实测 84, 由 F-111/M-2 订正; 教训升级见 F-111 段）; 非默认实样钉 hclk=8 手算值
  （USART1@115200→BRR 0x0045 / USART2→0x0023 / SysTick LOAD=7999 /
  I2C CR2=4 / ADC /2=4MHz / timer-int ARR=110）+ 奇数 hclk floor 注释
  如实（PCLK1=4MHz 不伪装 4.5）+ gpio 类型不受 hclk 校验波及。
  **登记不做**: RCC/SystemInit 生成器（审计原文伴生项, 独立议题）;
  链条检查点（读工程核对实际 hclk）——参数化消除"无法表达", 不消除
  "不声明就默认", 前提已在 CLI help 与本段双重声明。
  测试 +14 例（`test_gen_hclk_param.py`, 含 subtests 15）, 全量
  **533 passed, 6 skipped**; coverage_lint --strict 未覆盖清单保持 0。

## Unreleased — 2026-09-11（F-111 fresh-checker 复审 F-110：H-1 floor 粉饰修复 + M×4 + L 钉补齐）

- **复审结论**（对象 `cbb3c9f`, 分支 pclk-param-20260910）: **通过但有保留**
  ——Critical 0 / High 1 / Medium 4 / Low 4。**核心兼容声称获最强证实**:
  基线双模块 846 例同入参逐字节对比 0 差异（含全部数字插值文案与
  ERROR 路径）; 变异探针 4 组敏感度确认。
- **H-1 处置（ADCPRE floor 粉饰越限，fix+test）**: `pclk2 // div <= 14`
  改精确比较 `pclk2 <= 14 * div`——旧式把 hclk∈{29,57,58,59} 的 14.25~
  14.75MHz 越限选档并显示 "14MHz 合规"（B 类静默, 恰犯本仓自定义缺陷
  类型——**且是 Orchestrator 自审时点名的疑点, 复审坐实**）。显示层同步
  诚实化: 非整除档输出真值两位小数（29→"/4 7.25MHz"、57→"/6 9.50MHz"）。
  72/8/56/28 整除场景选档与显示逐字节不变（兼容契约延伸, `28→/2 恰 14`
  边界同钉）。新钉 `AdcExactBoundTests`。
- **M-1 处置（spec-实现域分歧，docs）**: spec「合法域 1≤hclk≤72」与实现
  [2,72] 分歧——实现取 2 有防御理由（hclk=1→pclk1=0 产出 0MHz 总线）,
  按"实现优于 spec"回改 spec（含理由注记）, 状态行同步"已实施"。
- **M-2 处置（记账数字不实，docs）**: 上一段"既有四测试文件零修改 81 例
  全绿"——实测四文件为 **84** 例（58+14+9+3, 首记漏数 syntax_smoke 3 例;
  F-108 刚自首过同类口径错误又复发, **教训升级: 计数必须跑 --co 实测,
  禁止手加**）。本段即订正。
- **M-3 处置（域校验只在 CLI 层，fix+test）**: F-103 惯例是生成器函数内
  返回 ERROR, hclk 校验却写在 main()——库直调 `gen_systick(1000, 0)`
  绕过守卫产出 `LOAD = -1` 伪合法代码。`_hclk_error()` 下沉全部 7 个
  涉时钟生成器（CLI 层保留, 两层互补）; `tim_clk<=0` 同族入域
  （旧病 tim_clk=0 → ARR=-1 一并收口）。钉 `LibraryDomainTests`。
- **M-4 处置（spec §6 三处声明只兑现 1/3，docs+test）**: 生成物侧——
  `_hclk_precondition_note()` 在非默认 hclk 时注入横幅前提注（HPRE/
  PPRE 假设 + 异常分频指引）, **hclk=72 不注入**保兼容契约; README
  gen_periph 行补 --hclk/--tim-clk 说明。钉 `PreconditionNoteTests`
  （7 生成器 ×有/无注记两态）。
- **L-1 处置（tick 文案失真，fix）**: timer-int 溢出 ERROR 恒写 "1MHz
  tick", tim_clk=8 下实际 111111Hz → 文案随 tim_clk 计算, 72 下逐字节
  不变。L-2/L-3 处置（CLI 缺省钉 + spec 承诺缺失钉补齐）:
  `CliDefaultAndMissingPinsTests`——CLI 不传 --hclk == 显式 72（堵
  "CLI default 单独改错全绿"盲区, 9 处默认 72 的漂移面钉住行为）、
  usart --hclk 8 subprocess 钉、pwm PSC=7@8MHz 钉。
- **登记不做（L-1 附带发现, 基线既有）**: timer-int 非整除 target_hz
  的名义频率注（如 8MHz 下 ARR=110 实际 1001Hz 注释仍写 1kHz）——
  72MHz 下同样存在（target 非 tim_clk 因子时）, 属 gen_timer_int 固定
  PSC 设计的固有近似, 与 hclk 参数化正交, 挂账。
- 测试 +9 例（F-111 组）, 全量 **542 passed, 6 skipped**;
  coverage_lint --strict 未覆盖清单保持 0; 既有四生成器测试文件
  继续零修改。
- **P3 挂账剩余**: 仅 fresh-checker 复审 L-2（行首噪声词正文）/ L-3
  （显式 ID 覆盖）/ L-4（manifest 回显 legacy expect）三登记项。

## Unreleased — 2026-09-11（F-112 expectations 负断言：prohibited_outcomes 进机器）

- **F-112 处置（互锁链加固 A2，feature+test+docs，Orchestrator 亲执行;
  spec: embedded-handoff `docs/superpowers/specs/2026-09-11-negative-assertion-schema-design.md`
  2026-09-11 批准）**: FSD 模板的灵魂字段 `prohibited_outcomes` 此前只活在
  文本层、靠人审兜底（"去掉 Must NOT happen 契约就只是描述"——模板 294 行
  的论断一直缺一环兑现）。本单补上：expectations 条目级新增
  `forbidden_texts` / `forbidden_patterns`（与 texts/patterns 正交），
  **求值优先律**：捕获全文任一命中 → 该条目无条件 FAIL，先于正向匹配、
  亦先于 XPASS/XFAIL（spec §2 五行走查全钉）——"靠重启恢复的重连"这类
  假阳性从此有机器出口。
  - `expectations.py`: 新纯函数 `check_forbidden_fields`（结构+自杀配置判据
    单一事实源，loader 与 lint 共用——F-029 惯例）+ `_forbidden_hit`
    （子串/正则双形态；**不**自动注入 MULTILINE/锚定——尊重调用方正则完全
    控制权，强制会重演 L-2 误杀面，F-106 教训）+ `evaluate_expectations`
    头部负断言短路；loader 违规抛 ExpectationError（与 E 系列同源不漂移）。
  - `expectations_lint.py`: 新规则 **E10**（forbidden 结构/非法正则）+
    **E11**（同串并存 texts 与 forbidden_texts 永远 FAIL 的复制错→ERROR；
    xfail 条目配负断言语义错位疑点→WARNING）。docstring/计数文案随动
    （E1~E9→E1~E11）。
  - `verify.py`: import 面再导出两新符号（wire 兼容手法）；判定/JSON 契约
    形状不变 → **release G1/G2 自动继承负断言拦截，零改动**；
    `contract_hashes` 哈希算文件字节，负断言版本锚定天然成立。
  - `templates/fsd-template-stm32.md` §4.1 补机器落地映射段：可机检项→
    forbidden 字段；不可机检项保留人审面并注明理由——与豁免登记同一诚实
    哲学，不存在第三条路（沉默）。
  - 测试 +16 例（F-112 组；`ForbiddenAssertionTests` 10 例 = 优先律 5 +
  兼容基线 1 + loader 4 + lint 侧 E10/E11 新 6 例中归本组另计——原记
  "11 例（4+1+4）"系手加错误, F-114/H-3 按 --co 实测订正:
  `test_verify_expectations` 24→34、`test_expectations_lint` 21→27,
  `grep -c "def test"` 与 `--co` 双口径吻合）, 全量
  **558 passed, 6 skipped** 为该分支时点值（终值见 F-114 段）;
  coverage_lint --strict 未覆盖清单保持 0。
  - 向后兼容契约：无新键旧清单零行为变化（逐字段基线钉）；三现役工程
    不强制回填。mpu6050-oled 示范（FR-MPU-02 配
    `forbidden_patterns: ["\\[DIAG\\] MPU6050_UpdateEuler FAIL"]`）随真机
    回归窗口收口（板子在场时执行，本地不假验）。
- 全量套件 **558 passed, 6 skipped, 248 subtests**（F-110/111 基线 542/6 +
  净增 16 例 + 口径注：本条为 pytest collected 计, unittest discover 口径
  在 CI 实跑同步复核; F-108 教训——计数先统一口径再落账）。

## Unreleased — 2026-09-11（F-113 fsd_coverage 对账器：FSD↔expectations 最后一道手工缝焊上机器）

- **F-113 处置（互锁链加固 A1，feature+test+docs，Orchestrator 亲执行;
  spec: embedded-handoff `docs/superpowers/specs/2026-09-11-fsd-coverage-reconciler-design.md`
  2026-09-11 批准）**: 考题从 FSD 抄进考卷（expectations.json）此前纯人肉,
  漏抄/多抄/同 ID 异义全部沉默。新工具 `scripts/fsd_coverage.py`（纯函数
  三件套 parse_fsd/load_waived/diff + 薄 IO, lint 同款退出码 0/1/2）三判:
  **C1** 孤儿断言（无 FSD 出处）ERROR / **C2** FR 需求欠账（无断言无豁免）
  ERROR / **C3** 豁免不完备（缺 reason/孤儿豁免）ERROR + 双侧 ID/标题对照表
  （语义漂移"必须过目"面——v1 如实声明不判语义等价）。expectations 顶层
  新增 `waived` 数组（豁免登记, loader 对未知顶层键宽容 → 旧清单零影响）;
  **xfail（欠条）与 waived（豁免）两级语义分界写进模板 §4.3 与 README 契约段**。
- **首跑红→整改→绿（对 mpu6050-oled 实扫, 三类问题全部现形）**:
  C1 `FR-BOOT-01` 孤儿断言 → FSD 补录需求（source: existing-implementation
  回填, 附模板 §2 规则 1 裁决注记）; C2 FR-OLED-03/FR-KEY-03/FR-PWR-01/02
  四条欠账 → 5 条 waived 登记（bench-manual/物理观察, 证据指向 releases
  v0.5）; **同 ID 异义 `FR-OLED-02`**（FSD=10Hz 刷新 vs expectations=关屏
  节流, v0.5 判绿实际按后者）→ FSD 侧 FR-DISP-02 新编号迁出原义 +
  FR-OLED-02 对齐现义并留 superseded 注记（新增编号不回收, ID 稳定纪律）。
  整改后: mpu6050-oled WARN（exit 0, NFR×4 提醒）; button-toggle/adc-oled
  SKIPPED（无 FSD, 存量如实）。
- **首跑实证的两处设计修正（登记于 spec 外, 以本段为准）**: ① NFR 无断言
  从 ERROR 降 WARNING——NFR 多为性能/构建约束天然不走 capture 断言, 一刀切
  判死即制造假红（mpu6050 NFR×4 即现场）; ② 输入不可得（无 FSD/无 manifest）
  从 ERROR 改 **SKIPPED**——legacy 工程"无对账面"是现状非事故, 谎红会让
  HANDOFF 换回秒检对存量工程不可用; 但如实进 warnings, 不假装通过（教训 #9
  的反向应用: 沉默兜底与谎红同罪, 诚实标注边界即可）。
- 豁免随发布档案锚定: 采用 contracts 文件哈希方案——waived 数组并入
  expectations.json, 其改动使 `expectations_sha256` 变化, 在**下一次
  release** 的 G1 契约哈希与新记录绑定现形（F-114/M-5 订正本段原叙:
  原写"release_audit R7 与 git_head blob 比对现形"错位——R7 锚定的是
  发布时点的记录 vs 当时 git_head, 既有 v0.5 记录对事后 waived 改动
  **永远不可见**; 机制无漏洞但现形点在下次发版, 措辞以本句为准）;
  **不**在 G3 记录加 waived 字段（门禁面不扩, spec §4"待定不做"落定）。
- 挂接: HANDOFF-AGENT.md §6 换回第 3 步扩为 lint+fsd_coverage 连招
  （私仓 paired commit）; README 速查表 + 工程契约段 + FSD 模板 §4.3。
- 测试 `tests/test_fsd_coverage.py` **19 例**（--co 实测, F-111 教训: 计数
  跑实测禁手加: 解析 5 + 三判 8 + 宽容 2 + 端到端 3 + SKIPPED 钉 1）;
  全量套件本段首记 **561 passed（collected 567）为 F-113 分支时点值**——
  F-112 系 merge 才入树, 该数字**不含** F-112 的 +16 例, 原文"含 F-112
  合入/堆叠合并后终值"失实, F-114/H-3 订正: merge 后实测 **577 passed,
  6 skipped（collected 583）**; coverage_lint --strict 静态可达 0 未覆盖保持。
- **真机面**: 零（纯离线判定层）; FR-MPU-02 负断言示范随下次板前窗口
  verify 回归收口（F-112 段同约）。

## Unreleased — 2026-09-12（F-116 fresh-checker 复审 F-115：H-1 误归因根治 + M×4 处置 + 两工程收编）

- **复审结论**（对象 `b508898..b19d160`, 无上下文审计员 impl 模式）:
  **通过但有保留** C0/H1/M4/L5（落账 fc_20260912_005711）。核心定性:
  B1 主判据（marker 触发/fault_type/status/exit）**成立**——但
  "层 2 `resolved.pc=main+670` 命中"是**误归因**: halt 现场 xPSR=0x01000003
  的 IPSR=3 铁证 CPU 停在 handler 自旋内, live PC 不可能在 main;
  static 函数不进 map → "最近前导全局符号"兜底把 handler 地址吞成 main+N
  （审计实跑 resolve_address 复现: 0x08001400→main+856）。真实故障点
  只活在层 1 `[HF] PC=/LR=` 行里, 而层 2 从不读它——**未来任何真故障的
  层 2 头条都会指向 handler 自己**。
- **H-1 处置（fix+test+真机半）**: ① 模板 handler 体改
  `wb_hardfault_body` **非 static**（保 used）→ 进 map 全局符号, live PC
  如实命名; nm 实证两工程均落 `T wb_hardfault_body`。② hardfault.py 新增
  `parse_hf_site` 纯函数 + `--fault-text`（文件/stdin）→ 解析层 1 现场行,
  经 resolve_address 出 `fault_site{pc,pc_sym,lr,lr_sym,live_pc_note}`
  （live PC 与故障现场**分开呈现**, IPSR≠0 时附注）; verify marker 路径
  自动把 captured_text 从 stdin 递进去（`"[HF] PC=" in text` 才传,
  empty_fallback 面行为零变化）。③ 人读输出增 "Fault Site (层 1 压栈帧)"
  段。测试: test_hardfault_fault_site.py 13 例（解析 6 + 模板契约 6 +
  编译探针 1）+ 装配钉升级 2 例。
- **M-1（模板中文注释违反 spec §3.1 "纯 ASCII"）**→ 全模板注释重写为
  ASCII 英文（grep -P 字节级 0 非 ASCII + -Os -Wall -Wextra 真编译复核）;
  工具链中立理由本就在 spec 手里, 无偏离可登。
- **M-2（模板烟测两档皆缺）**→ TemplateContractTests 静态契约钉
  （marker/非 static/VALID 门控/printf 禁区/不清粘滞位）+
  TemplateCompileProbeTests 真编译器探针（which 定位, 缺则 skip 如实;
  本机 arm-gcc 10.2021.10 实绿, CI syntax-smoke 双档齐）。
- **M-3（adc-oled 未回填未挂账）**→ 已回填并 commit `969a618`
  （clean 重建 0e0w, text 9268→10404 +1136B handler; 配对括号法删桩——
  首轮 Allman 风格锚点截错炸出编译红, 当场回滚重做, 未伤及既有账）。
  既有脏项（My_OLED 回写等）**分毫未碰**。mpu6050 模板同步 commit
  `68b6f3b`。正常运行真机回归随复验一并补。**新账**: adc-oled 无
  .gitattributes（autocrlf 警告复现 v0.5 行尾漂移坑的前置条件）——挂
  "新工程入库照此办理"清单。
- **M-4（"text 29644B 与 0.5 基线一致"两头不对）**→ 订正: 29644 =
  0.5 基线 28580B + handler 增量 ~1064B（接线纯增量, "一致"是错的
  自洽声明）。F-115 段④已改写。
- **L 处置**: L-1 装配钉升级 `count('"trigger": hf_trigger')==3`（error
  分支漏装配不再假绿; 仍是源码级, 行为面由真机背书——如实）+ 新增
  `--fault-text` 装配钉; L-4 BFAR/MMFAR 按 BFARVALID(b15)/MMARVALID(b7)
  门控输出 `(valid)/(INVALID)`（E000ED38 伪装地址现象根除此）; L-5 模板
  头声明 STKERR 垃圾帧与 lockup 极限。**挂账**: L-2（RTT 半行截断使
  marker 失效的窗口——旧判据同险非新引入, 缓冲 512B 实测 9 行未触顶,
  登记 spec R1 伴生项）、L-3（8/8 补验 primary 落盘件在会话 tool-results,
  仓内以 checkpoint+feedback 事件为账, 成功路径不留原始文本是设计使然）。
- **真机复验（2026-09-12 板前完成, ST-Link 重连后）**——H-1 修复获端到端铁证:
  ① 注入复验: `fault_site = {pc: 0x0800100A → **main+198**, lr →
  My_OLED_Update+33, live_pc_note}`——真实故障点第一次被**正确**归因到
  main 内注入行（对照 F-115 时段的假命中"main+670"）; live PC 如实报
  `wb_hardfault_body+368`（非 static 后 handler 地址自带真名）。
  ② mpu6050 反向: 回退注入烧正式固件后 hardfault step 缺席、5/8
  （KEY×2+OLED-02 属人工动作期望）。③ adc-oled 回填后正常运行回归:
  hardfault 零误挂 + 3/4（FR-ALERT-01 需窗口内拧电位器过 3.0V, 人工轮
  未及配合, 与 KEY 同类交用户自持窗补验, `! ...verify.py --no-build
  --no-flash --json --timeout 40` 随时可跑）。板子已恢复 mpu6050 正式
  固件（Verified OK）。**真人期望窗自持纪律第三次印证**（09-10 门禁/
  昨日 8/8/本轮 ALERT）——工具侧不再代发"现在开始按"。
- 测试 +16 例（13+2 装配钉 +1 skip 编译探针口径注）, 全量
  **609 passed, 6 skipped, 248 subtests（collected 615, --co 实测）**;
  coverage_lint --strict 0 未覆盖保持。

## Unreleased — 2026-09-11（F-115 RTT 工程 HardFault 闭环补齐：C 级 RTT 现场 + verify 触发归因）

- **F-115 处置（互锁链真机断点 B1，feature+test+docs+真机，Orchestrator 亲执行;
  spec: embedded-handoff `docs/superpowers/specs/2026-09-11-rtt-hardfault-coverage-design.md`
  2026-09-11 批准）**: 层 1 C 级 handler 建于 semihosting（无 host 即 BKPT
  halt），RTT 成默认后端后两现役工程退化为"烧过但空捕获→层 2 兜底猜"——
  招牌诊断在默认路径下缺一半。补:
  - `templates/hardfault_rtt.c`（新）: naked 入口 EXC_RETURN bit2 甄别
    MSP/PSP（blink 成熟手法移植非重写）→ `SEGGER_RTT_WriteString` 输出
    `=== HARDFAULT ===` + `[HF] CFSR/BFAR/PC/LR + 位域解码` 纯整数格式
    （nano 浮点教训）；只读不清粘滞位（F-109 分工：保位留证据，清位归工具）;
    `for(;;) nop` 自旋保现场（不复位，OpenOCD 层 2 halt 取同一现场）。
    `_hardfault_body` 加 `__attribute__((used))`（仅被 naked asm 引用，
    -O2 会优化丢符号——自查修正）；位域一律 CFSR 绝对位号（MFSR0-7/
    BFSR8-15/UFSR16-31，自查修正: 早期按字节拆传把 UNALIGNED 位号错位）。
  - `scripts/verify.py`: 新纯函数 `_hardfault_trigger(text, capture_empty,
    flash_ran)` → "marker"|"empty_fallback"|None，三处 steps.hardfault
    dict 落 `trigger` 字段（诊断触发链后端无关，判据零改动；主/兜底路径
    从此可事后审计，教训 #9 落点）。map 发现 F-005 已 build/优先，零改。
  - 测试 `tests/test_verify_hardfault_trigger.py` 7 例（标记优先律/兜底/
    不触发/大小写敏感防误触/病态同帧归因 + 装配点行为钉）。
- **真机验收（板子在场，mpu6050-oled，全 GCC）**——B1 核心判据达成:
  ① 故障注入（main 循环 `*(volatile int*)0=1` → 真 BusFault, F-109"伪造
  被硬件拒须造真故障"照办）: RTT 现场捕获
  `=== HARDFAULT ===` + `[HF] CFSR=00010400 HFSR=40000000` + PC/LR 行;
  verify `trigger=marker` → fault_type `BusFault (IMPRECISERR)`、层 2
  `PC resolved=main+670`、整体 status=hardfault、退出码 1（主路径坐实，
  不再空捕获兜底）。② 反向: 恢复正式固件后 460~693 行正常 RTT 输出
  **零 HARDFAULT 字样 + hardfault step 不出现**（handler 不误挂）。
  ③ F-112 联动: FR-MPU-02 forbidden_patterns 真机每轮 PASS 无误杀。
  ④ clean rebuild→flash(Verified OK)→capture→verify 全链绿（text 29644B =
  0.5 基线 28580B + handler 增量 ~1064B；本句原写"与 0.5 基线一致"失实，
  F-116/M-4 订正——接线是纯增量，"一致"从两个读法都不对）。
  **教训**: openocd program 路径在
  Git Bash 下须正斜杠 `D:/...`（`/d/...` 与带反斜杠 `D:\...` 均被 tcl 吞
  分隔符 → couldn't open，首两次烧录白跑——与仓内既有"bash 命中 WSL stub"
  同族: 子进程参数经几层 shell 解析要逐层核）。
- **真机面三条按键期望补验闭合（用户自持采集窗，`verify --no-build
  --no-flash --timeout 90`）**: **8/8 pass、零 xfail、零 hardfault step**
  （capture rtt 715 行/90s，FR-KEY-01/02 与 FR-OLED-02 于真实
  短按/长按/关屏/唤醒序列下全绿；F-112 负断言 FR-MPU-02 同轮 PASS）——
  B1+F-112+F-113 三单真机收口证据齐。此前多轮 FAIL 根因=回合制指令与
  用户按键窗口对不齐（非固件/工具缺陷，三轮对照数据已证：无按键时
  [DIAG] PA0=0 恒定），用户自跑一次即过——**流程教训：真人输入期望的
  验收窗必须交给用户自持，AI 不得代发"现在开始按"的回合制协调**。
  （F-115 段初稿"FR-OLED-02 已 waived"为误记，自查更正：waived 五条为
  DISP-02/OLED-03/KEY-03/PWR-01/02，KEY-01/02/OLED-02 均为在场断言——
  H-3 计数/记账教训的当日复发当日截获。）
- 全量套件 **595 passed, 6 skipped, 248 subtests**（含 F-115 +7; collected
  口径 CI 复跑同步核; F-112 三犯教训: merge 前后分栏不混记）; coverage_lint
  --strict 静态可达 0 未覆盖保持。F-035: B1 待 fresh-checker 复审后合 master。

## Unreleased — 2026-09-11（F-114 fresh-checker 复审 F-112/F-113：H×3 全修 + M×2 修 + 挂账登记）

- **复审结论**（对象 fsd-coverage-20260911 分支 `7ef99b0..d3e6720`, 无上下文
  审计员 impl 模式）: **通过但有保留**——C0 / H3 / M7 / L6, "需收口后方可
  视为完成"。落账 fc_20260911_155323+0800（adc-oled, target 写明真实审核对象）。
- **H-1 处置（fsd_coverage 损坏输入裸 traceback，fix+test）**: 三探针实证
  （非法 JSON / 条目缺 id / 顶层数组 → JSONDecodeError/KeyError/AttributeError
  裸崩, 违背自宣"退出码对齐 lint 0/1/2"契约）。修复: `reconcile` 顶层非 dict
  报 C0; `normalize_expectations` 损坏条目报 C0 不 KeyError; `_read_project`
  捕获 JSONDecodeError → fatal → verdict=error。**语义分界**: 输入**缺失**
  =SKIPPED（存量现状）, 输入**损坏**=ERROR（坏文件必须响）——沉默兜底与
  谎红同罪的第三面: 裸崩同罪。钉 4 例。
- **H-2 处置（对照表双侧 desc 未实现，fix+test）**: spec §2"v1 对漂移的全部
  承诺"初版只落 FSD 侧标题、孤儿断言不进表。修复: rows 并入 `exp_desc`
  （缺侧 `—`）+ `forbidden` 列（顺带兑现 F-112 spec §9.5）+ 孤儿断言独立成行
  （`orphan=True, fsd_title=—`）——最需过目的对象此前恰好缺席; 人读输出双列
  并排 `FSD: 标题 ⇐ 断言: desc ⛔负`。docstring/模板改真。钉 3 例
  （双侧并排/孤儿成行/负断言列）。
- **H-3 处置（CHANGELOG 计数失实，docs）**: ① F-113 段"561（collected 567,
  含 F-112 合入, 终值）"——561 为 F-112 merge 前分支时点值, merge 后未复跑
  全量却标终值（**验证纪律反例入账: 证据先于声称, merge 后必重跑**）;
  实测订正 577/583。② F-112 段"ForbiddenAssertionTests 11 例（4+1+4）"
  明细与总数互斥——实测 `-k Forbidden` 10 例, 订正并改明细。F-108 同类
  三犯, 教训升级落记忆: **分支时点数与 merge 后终值必须分栏记, 手加即错**。
- **M-2 处置（waived 校验三薄弱，fix+test）**: C3 补 `evidence` 必填
  （spec 原文条款兑现, mpu 五 waiver 本就齐填——掩盖了规则缺失）;
  新 `validate_waived`: 非法项/重复 id 报 C3 不静默吞（"豁免登记写坏"本身
  必须响）; `load_waived` 保留为宽容映射函数并注明分工。
- **M-3 处置（E11 自杀配置盲区，fix+test）**: spec F-112 §3.3 原文
  "texts/**patterns** 完全相同"初版只做 texts 侧——patterns×forbidden_patterns
  同串零成本字面比对却放行。补齐双侧, 钉 1 例。
- **M-1 顺手落地（spec §2 条款非登记项）**: `.workbench/config.json`
  `fsd_path` 字段覆盖默认 `docs/FSD.md`（现役三工程无该字段全走默认,
  零行为变化）。M-4/M-6 登记为**实现立场**入 fsd_coverage docstring
  （Must/Should 分级 → FR/NFR 前缀替代; C1 孤儿豁免不可 waive——孤儿豁免
  本身即 C3, spec 字面勘误, 以 docstring+本段为准）。
- **L 组**: L-1 check_forbidden_fields 返回 (code,msg) 元组, lint 不再文案
  子串嗅探路由（文案一改即静默错码的雷拆了）+ 码路由钉 1 例; L-3 HANDOFF
  §6"两工程 CLEAN"改"不得为 ERROR（SKIPPED 属预期）"（私仓 paired）;
  L-4 parse_fsd docstring"如实报重复"与实现不符 → 措辞订正（判权归规格
  审读, 对账以去重集为准）。**挂账**: L-2 余项（tests/fixtures 补 forbidden
  样例 / MULTILINE 锚定示范钉 / 内联基线与 spec"逐字节"措辞差）、L-6
  （lint 无清单 exit 1 vs coverage SKIPPED exit 0 的不对称——连招双腿语义
  本就不同, 倾向不改, 复审议）。
- **新取证（审计附带, 非本单造成）**: `release_audit --project
  stm32f103-mpu6050-oled --tag v0.5` 实测 **R7 FAILED**——config.json 记录
  哈希=发布时工作树 CRLF, git_head blob=LF（422e45f"autocrlf=false+eol=lf"
  提交使发布字节与入库字节永久错位的**历史遗留**）。挂账处置: 重算 v0.5
  记录哈希（重锚注记 provenance）或接受 R7 该记录永久 WARN 并登记;
  处置前 HANDOFF §6-2.5 对该工程预期 FAILED 勿当新伤。
- 测试 +16 例（fsd_coverage 19→28 口径注: 本段实测 `--co` 数为准, 分类明细
  见文件内注释; lint +2; 其中 test_fsd_coverage 终值 28 例）, 全量
  **588 passed, 6 skipped, 248 subtests（collected 594, --co 实测）**;
  coverage_lint --strict 0 未覆盖保持; mpu6050-oled 对账 WARN（exit 0）
  复跑不变。
- **M-7 收口（paired, 工程仓）**: stm32f103-mpu6050-oled FSD/expectations
  整改 + toolkit F-112~114 内容以工程仓 commit 入档（HEAD 21afb15 之上,
  本地不 push——该仓无远端）; v0.5 发布记录不重开（其 R7 历史错位另账）。

## Unreleased — 2026-09-10（F-109 SCB 粘滞位真机取证结案 + hardfault 读后清除）

- **取证（0.5 门禁收官后趁板子在连, 真机 xPack OpenOCD 0.12 + F103C8T6）**:
  审计 P3 推测项"SCB CFSR/HFSR 粘滞位未清（推测项，需真机验证）"结案——
  T-A 复位后全 1 写清除读回 0（目标本就干净, 不构成置位证据）;
  T-B mww 直接注入 UFSR 位被硬件拒绝（故障位只能真故障置位——探针设计
  教训: 伪造残值不可行, 须制造真故障）;
  T-C1 制造真故障（reg pc 0x0800ff00 跳已擦除 flash → 升级 HardFault,
  handler while(1) halt 现场）读得 CFSR=0x00010000 / HFSR=0x40000000,
  多次 halt 重复读到同值 → **粘滞坐实**;
  T-C2 按位写 1 清除读回 0 → **W1C 有效**。
  **误诊路径实证**: 现场 halt 下连续两次跑旧版 hardfault.py, 第二次把
  上一轮已报告的同一故障位再次归因（UsageFault UNDEFINSTR）——跨运行
  陈旧位误诊从推测升级为实录。
- **处置（fix+test, hardfault.py）**: 诊断序列改"读→报告→W1C 清→复核":
  `run_openocd_diag` 首读后追加 `mww <addr> 0xFFFFFFFF` + 二次 `mdw`
  （清除全 1 安全——粘滞位写 1 才清、写 0 无副作用, 且 T-C2 后按位/全 1
  等效实测）; BFAR/MMFAR 不清（普通 R/W, CFSR VALID 位清后其值即声明
  失效）。解析层新增 `parse_mdw_all_values`（同址多读按序取, 首值诊断、
  末值 residual, 单次读不虚构）+ `sticky_hygiene`（cleared True/False/
  None 三态如实报告）; JSON 增 `sticky_hygiene` 字段, 可读输出增粘滞位
  复核行。**设计修正（相对任务单原文）**: 不在固件 handler 侧写清位——
  handler 保位即保留崩溃现场证据, 清位职责归诊断工具。
- **闭环验证（真机）**: halt 现场跑新工具 → 诊断 UNDEFINSTR +
  `sticky_hygiene.cleared=true (0x00010000→0x0)`; 同场再跑 → **no_fault**
  （旧版此处会误报）; 完毕 reset run 交还板子正常运行。
- 测试 +8 例 `tests/test_hardfault_sticky_clear.py`（命令序列顺序钉:
  读<清<复读 ×2 + BFAR/MMFAR 反向钉不列入清除; residual 解析三态;
  hygiene 报告三态）, 先红（7 failed）后绿。全量 **519 passed, 6 skipped**;
  coverage_lint --strict 未覆盖清单保持 0。
- **P3 挂账剩余**: `--pclk` 参数化（架构增强）、复审 L-2/3/4 登记项。

## Unreleased — 2026-09-10（F-108 fresh-checker 复审处置：M×3 + L-1 修复，L-2/3/4 挂账）

- **复审结论**: F-103~107 分支 `p3-clearance-20260910`（`902d563`）经
  无上下文对抗复审 **通过但有保留**——Critical 0 / High 0 / Medium 3 /
  Low 4; 五条声称的实现与边界全部实测成立, 变异探针 5/5 对应用例变红。
- **M-1 处置（计数失实, docs）**: 见上一段订正（502→515 collected /
  净 +13; 首记 +7 为口径混减机械错误）。
- **M-2 处置（"全部 ERROR 出口收敛"言过其实, fix+test）**: gen_i2c 2 个 +
  gen_spi 1 个**既有** ERROR 出口（F-103 前已存在）仍 `print` 直出 rc=0。
  i2c/spi 分发点接入 `_emit`, 现字面成立——gen_periph 全部 11 个 ERROR
  分支收敛 exit 1。新钉 `test_i2c_spi_error_exits_converged_to_emit_f108`
  3 subtests（I2C9 外设名 / speed=1MHz 非法 / SPI9）。
- **M-3 处置（README cfg 计数陈旧, docs）**: "verify 7 / release 2 /
  hardfault 2" 是 F-034 时代快照, release 已随 F-041 下沉
  `openocd_runtime`; 按实测更新为 6 脚本各一对
  `interface/stlink.cfg`+`target/stm32f1x.cfg`（grep 全量取证）。
- **L-1 处置（零值报错不对称, fix+test）**: systick `--freq 0`、usart
  `--baud 0`、timer-int `--period-ms 0` 曾裸 ZeroDivisionError traceback
  （rc 同为 1 但非可诊断输出, 与 F-103 泛化精神不符）→ 补 `<=0` 前置
  校验与 gen_pwm 对齐。钉 `test_zero_input_structured_error_f108` 4 例。
- **F-108 全量**: **511 passed, 6 skipped, 214 subtests**（Git Bash 实跑绿;
  注: 同套 hooks 行为测试在 PowerShell 下 9 红——`git diff` 输出行尾随
  core.autocrlf 漂移命中既有"Windows 测试基建"教训面, 以 Git Bash/CI 为
  权威口径, 登记不另修）。`coverage_lint --strict` 未覆盖清单保持 0。
- **挂账登记（复审确认非本轮缺陷）**:
  L-2 = 行首恰为噪声词的固件正文仍被 F-106 正则整行删（行首锚定的内在
  取舍, 半主机正文以 OpenOCD banner 词开头概率低; 时间戳前缀噪声行为
  推测项, 无实机日志佐证）;
  L-3 = 显式 ID 冲突仍覆盖（测试钉死的调用方契约）+ 自动 ID
  check-then-write TOCTOU 窗口（单机单会话场景风险低）;
  L-4 = manifest 模式 result JSON 仍回显 legacy `expect` 数组（基线
  同然, 非本轮引入, 消费方误读风险留待 0.5 契约整理时一并处置）。

## Unreleased — 2026-09-09（F-095 build_has_errors 死分支激活：失败语义区分）

- **F-095 处置（F-088 登记项 / 维护者拍板选项 A，fix，Orchestrator 亲执行）**:
  F-088 实测 `build_has_errors`（verify.py 主流程）为死分支——analyze 返回
  error 时不 break 出 build 重试循环 → 循环耗尽后恒走 build_failed 早退，
  两后端（gcc/keil）均不可达 583 行。维护者拍板: **analyze error 直接
  break**（编译器跑通但产物有错时重试同源码大概率仍 error, 纯耗预算）+
  循环后按 `analyze.status` 分流: error → `build_has_errors`
  （`Build has N error(s)`），否则 `build_failed`（`Build failed after N
  attempt(s)`）——两种失败语义（"跑通但有错" vs "没跑成"）对 AI 消费方
  可区分。验证类早退同样落台账（F-047 纪律延续）。S4 钉由"现实行为
  build_failed"翻转为"build_has_errors"，先红后绿（修复前新断言红）。
  全量 476 绿（478−2: S4 与 test_verify_main_success_path 的两例因语义
  分流整合为单例断言）。

## Unreleased — 2026-09-09（F-100~F-102 批次 6 收官：禁令机检 / CI 烟测 / 零覆盖清零）

- **F-100 处置（审计 P1-10 / WB-C6，test+ci）**: CONTRIBUTING 三条"可机检
  禁令"落为 `tests/test_layering_gates.py`（3 例, AST 静态扫描）——① 低层
  (Layer 0/0.5/1) 禁 import Layer 2；② 生产脚本禁 import verify；③ legacy/
  禁新增 runtime_common。红探验证: 向 wb_common 注入违规 import → 机检红 →
  还原绿。**登记**: openocd_gdb_common 实为"gdb 族共享件"（只被 openocd_gdb
  消费, 自身 import openocd_runtime）——CONTRIBUTING 分层图"三 runtime"
  未列它属图示遗漏, 机检按 Layer 1 归类并注释登记, Layer 1 族内互引放行。
  `coverage_lint --strict` 接入 CI（coverage-lint job）。
- **F-101 处置（审计 P2-11 / WB-C6，ci）**: ci.yml 新增 syntax-smoke job
  （ubuntu 装 gcc-arm-none-eabi）——语法烟测此前只在 Windows 本地跑,
  ubuntu 恒 skip, 生成器语法回归在 CI 上零防线; 现在 CI 三 job 变四 job。
- **F-102 处置（审计 P1-8 / WB-C7，test）**: 零覆盖收官——serial_hex
  （hex_dump/emit_chunk）、serial_monitor（include/exclude 过滤）、
  serial_scan（芯片映射+体面失败）、serial_log（text/csv/json 三格式
  落盘+引号转义+非法 UTF-8 hex 兜底+duration 停止）、serial_send
  （payload hex/文本×行尾）、cube_to_keil（USER CODE 块提取+_dedent）
  共 24 例纯 host 逻辑测试。**coverage_lint 未覆盖清单 6 → 0**,
  `--strict` 门禁转绿; 反向钉（P2-12）按"覆盖提升即移钉"纪律全部移除。
  施工实录: serial_hex.output_json 写 sys.stdout.buffer（text 层
  redirect_stdout 拦不住）——测试须替换整个 stdout 对象; serial_log.main()
  成功路径无显式 return（返回 None 非 0, mock 断言别假设退出码 0）。
  全量 **502 绿**（479+24−1 合并 S4）。

## Unreleased — 2026-09-09（F-096 hooks 漏报修复：判据加 --cached 优先【拍板 A】+ 工程卫生收尾）

- **F-096 处置（F-093 登记项 / 维护者拍板选项 A，fix，Orchestrator 亲执行）**:
  三条 C 铁律 hook（block-malloc / block-hal-delay-in-logic /
  warn-volatile-missing）的 `git diff -U0 -- <files>` 比对工作树 vs index,
  真实 pre-commit 时刻（staged 且工作树一致）恒空 → **三条 hook 全部恒
  exit 0 形同虚设**（F-093 金丝雀实测）。拍板 A = 判据改
  `{ git diff --cached -U0 -- $files; git diff -U0 -- $files; }` 双路合并
  （--cached 命中即拦, 未命中再查工作树——工作树路径的有效性此前已由
  探针钉住, 保留）。金丝雀组按承诺翻转为修复钉
  `StagedContentDetectionTests`（staged malloc/HAL_Delay → exit 2,
  staged 缺 volatile → 提醒; 先红后绿）。
- **工程卫生收尾（拍板 A）**: 远端 4 个 `handoff-*` 过程 tag 删除
  （handoff-start/round1/r2-close/pre-handoff, 指向 commit 全部 master
  可达、零独有内容, 本地同步删）; 远端 tag 终态 = v0.2/v0.3/v0.4。
- 全量 478 绿。

## Unreleased — 2026-09-09（F-097~F-099 批次 5：serial_mux 泄漏 / KB 补全 / 元数据三连修）

- **F-097 处置（审计 P1-3 / WB-A，fix+test，Orchestrator 亲执行）**:
  serial_mux 两处生命周期缺陷——① start_mux 的 wait_for_tcp_server 失败
  分支直接 return, 已启动的 serve 进程(p1)成孤儿独占真实串口 → 失败/异常
  分支统一回收 _mux_procs(terminate+wait+kill 兜底); ② _serial_read_loop
  异常静默 stop_event → 死因零留痕 → stderr 留痕 +
  `%TEMP%/serial_mux/serve_<port>.failed` 失败现场 + `os._exit(1)`（父进程
  早已返回, 非零退出码是唯一可见信号）。回归钉
  `tests/test_serial_mux_lifecycle.py`（3 例: 泄漏回收/死亡现场/正常关闭
  不误报）。**P2-12 反向钉按"覆盖提升即移钉"纪律移除 serial_mux 条目**
  （test_coverage_lint_reachability 原 assertIn 移除, cube_to_keil 仍保留）。
  - 变异: 撤 terminate 分支 → 泄漏测试红 → 还原绿。

- **F-098 处置（审计 P1-7 / WB-B，data，Orchestrator 亲执行）**:
  KB 实例级残缺补全——用 svd_to_json 从 Keil DFP 2.2.0 SVD 提取 4 个残缺
  实例的**全量寄存器表**合并（手工语义字段 desc/available_on_c8 保留）:
  TIM2 8→20 / USART1 4→7 / ADC1 5→20 / RCC 5→10（新增 36 寄存器）。
  NVIC.irqs 7→11（补 TIM1 四中断 24~27: BRK_TIM9/UP_TIM10/TRG_COM_TIM11/CC,
  命名按 RM0008 + CMSIS）。_relationships 补 **TIM1** 条目（APB2/base/
  clock rcc_bit=11——F-077 是代码补丁, 本条补数据根因; CH1~CH4=PA8~PA11;
  irq 契约形态 number=25/name=TIM1_UP_TIM10_IRQn, 完整表在
  TIM1.interrupts）。dma 字段**宁缺毋假**不写（RM0008 表未逐项核对）。
  - svd_to_json「FULL 一字不动」机制未改——本次是数据内容补全, 非管道
    变更; 残缺实例的"手工语义"仅 desc, 无丢失风险。

- **F-099 处置（审计 P2-4/P2-5/P1-11 / WB-C，fix+test，Orchestrator 亲执行）**:
  三个元数据缺陷打包——
  ① gcc_build timing_ms 秒当毫秒（P2-4）: 调用改 `(t-t0)*1000`
  （openocd_gdb 同款口径）; 性质钉（250ms 操作 elapsed_ms≥200）+ 静态钉
  （make_timing 调用必须带 *1000）。
  ② 三脚本 stdout 强制 UTF-8（P2-5）: coverage_lint/duration_profile/
  feedback_db 的 main() 加 F-025 先例的 `reconfigure(encoding="utf-8")`
  ——GBK 控制台下 ensure_ascii=False 中文不再崩/乱码（负向实测通过）。
  ③ coverage-data 测试组 GBK 必红修复（P1-11）: 四处 subprocess +
  _generate_coverage_data 的 env 补 `PYTHONIOENCODING=utf-8`
  （test_feedback_db.py:17-19 先例）。全量 479 绿。

## Unreleased — 2026-09-09（F-093 hooks 行为探针 + 安装文档 + F-096 漏报缺陷登记）

- **F-093 处置（审计 P2-9 / 批次 3 WB-C3，test+docs，Orchestrator 亲执行）**:
  hooks/ 三条 C 铁律此前仅过 `bash -n`，判据行为无任何测试。处置:
  1. **行为探针** `tests/test_hooks_behavior.py`（7 例，真实 git 仓 fixture +
     直接执行脚本）: 工作树路径（dirty worktree）下 malloc/HAL_Delay 阻断、
     volatile 提醒、非 .c/.h 放行均验证有效；**金丝雀组**（Canary）钉住
     staged 场景的现实行为（见下）。
  2. **⚠️ 新缺陷登记 F-096（hooks/ 是禁区，只登记不修复）**: 三条 hook 共用
     的 `git diff -U0 -- <files>` 比对的是**工作树 vs index**——真实 pre-commit
     时刻（staged 且工作树一致）该 diff 为空 → **三条 hook 全部恒 exit 0，
     形同虚设**（金丝雀实测）。修复选项: A. 判据加 `--cached`（最小）；
     B. pre-commit framework（重）。交维护者拍板。
  3. **安装文档** `docs/hooks-install.md`: 方式 A（单文件）+ 方式 B
     （core.hooksPath + 分发器，三条共存）+ F-096 限制声明。
  - **施工实录（三条 Windows 坑，测试基建类）**: ① subprocess 的裸 `"bash"`
    被 CreateProcess 命中 `System32\bash.exe`（WSL stub）→ 输出 UTF-16 错误
    且 exit 1——`shutil.which` 沿 PATH 找到的是 Git bash，但 CreateProcess 的
    安全搜索顺序不同，**外部脚本调用一律用绝对路径**；② 测试仓未关
    `core.autocrlf` 时全局 true 的行尾漂移会让 hook 内 grep 失灵——fixture
    仓必须显式 `autocrlf=false`；③ env 覆盖 `HOME` 会让 Git bash 初始化
    异常——隔离 git 配置用 `GIT_CONFIG_GLOBAL` 而非 HOME。
  - 全量 478 绿（471+7）。

## Unreleased — 2026-09-09（F-092 CHANGELOG 账本结构整理：单堆 + 去重指针）

- **F-092 处置（审计 P2-7 / 批次 3 WB-C2，docs，Orchestrator 亲执行）**:
  审计实测的三类账本结构债处置:
  1. **双堆收敛**: 尾部孤段（0.1.x 历史段之后的 F-078~084 共 7 段 / 110 行）
     整体搬入顶部 Unreleased 堆末尾（F-070 段之前）——**此后全文件无任何
     Unreleased 段位于已发布段（0.1.x/0.2/0.3/0.4）之后**（结构验证进本段）。
  2. **重复记账去重 ×2（留指针不删账）**: F-054 在「0.4 复核收口」段与
     「防腐方案 §3.3」段双记（内容同源、前者更完整: 306 全绿/收口链/AGENTS
     同步），后者改指针**以彼段为准**；F-062「登记+处置」与「处置」双记
     同法。指针行均标 F-092 可追溯。**未采信方案（记账）**: 直接删除重复段
     ——违反 append-only 账本纪律，断链风险大于整洁收益。
  3. **段标题失实**: 审计指「0.4 复核收口」段标题写 F-051~053 正文记到
     F-062——核实该段正文实际含 F-051/052/053/054/055~062 处置链，标题
     **不改**（append-only；本行登记事实，读者以正文为准）。
  - 结构终态: Unreleased 36 段全部位于 4 个已发布段（0.1.x/0.2/0.3/0.4）
    之前，顶部按时间新段在上；全文件 47 段。
  - 全量 471 绿（账本搬运不触碰代码/测试）。

## Unreleased — 2026-09-09（F-091 openocd 家族同源符号收敛：先钉后拆）

- **F-091 处置（审计 P2-1 / 批次 3 WB-C1，refactor，Orchestrator 亲执行）**:
  审计实测的家族内同源重复——`resolve_openocd_params` 在 openocd_gdb /
  openocd_run / openocd_telnet **三份逐字节相同**（sha1 9bd9af729c ×3）+
  openocd_itm 一份 +27 行扩展变体；`start_openocd_server` 在 gdb/itm 两份
  逐字节相同（bbe8f0aad8）+ telnet 差一行 docstring。**全部无 F-029 要求的
  「独立契约：…」留份 docstring、无账目裁决、无测试钉**——F-029 整车收口
  时只处理了 wb/serial 两族，openocd 家族是漏网（检查面再次只到"处理过的"）。
  处置 = 按先钉后拆三步:
  1. **先钉**: `tests/test_openocd_dedup.py`（7 例）——身份钉（三消费方
     符号 `is` runtime 同一对象，再导出非拷贝）+ 行为钉（CLI > project_config
     > state 三级优先 ×4 边界）；
  2. **后拆**: canonical 实现落 `openocd_runtime`（Layer 1 正确落点），
     gdb/run/telnet 三份副本删除，消费方 `from openocd_runtime import`
     再导出保持 `openocd_gdb.resolve_openocd_params` 调用面不变；净删 ~223 行；
  3. **留份裁决**: itm 的 tpiu/traceclk/pin_freq 扩展**不强行统一**——
     扩展字段是 ITM 特有需求，强并会迫使 Layer 1 runtime 携带 ITM 专属
     知识（分层违例）；变体特征钉 `test_itm_variant_not_unified` 固化
     "扩展键存在 + 主五参同源"。telnet 版 start_openocd_server 多的
     docstring 并入 canonical 版。
  - 全量 471 绿（464+7）。

## Unreleased — 2026-09-09（F-090 静默失败面修复：telnet 三 action 失败检查 + 烧录判据收紧）

- **F-090 处置（审计 WB-B2 / 简报 WB-20260909-04，fix+test，Orchestrator 亲执行）**:
  两处"失败被当成功"路径（审计 P1-1/P1-2）——
  **A. openocd_telnet 三 action 无失败语义检查**（write-mem/bp/rbp 查了，
  halt/reg/read-mem 漏查——同族不一致即遗漏非设计）:
  - halt: `halt` 响应 + reg 链路全部接入 `has_command_error`；**`halted:True`
    硬编码消除**——由 reg 响应推导（报错/pc 读不到 = 未确认暂停，summary 如实
    说"halt 已发送但未确认暂停"）；reg 链路本身失败 → status=error。
  - reg: 逐寄存器检查，空响应/报错/无法解析均计入 reg_errors；**全空 → error**
    （旧版"读取到 0 个寄存器"仍 ok）；部分失败 → ok 但 summary/details 如实
    带 errors（不谎报全量）。
  - read-mem: 接入 has_command_error + 空数据返回检查（非法地址 → error，
    不产出"读取成功+空 memory"假结果）。
  **B. 烧录成功判据 fail-open 移除**: verify.run_cmd 的
  `or 'verified' in stdout` 与 openocd_run 的 `action=="flash" and parsed.verified`
  （rc!=0 时）两处豁免删除——判据只信 returncode。理由: OpenOCD 日志实际走
  stderr（stdout 恒空），该豁免几乎只在异常时被 "not verified" 类文本误中；
  probe/targets 的 rc!=0 豁免保留（部分版本 probe 成功时 rc 仍非零，有
  jtag_tap/core 实证支撑，非纯文本子串匹配）。
  - 回归钉 `tests/test_openocd_telnet_failfast.py`（10 例: 三 action 负向 +
    正向不回归 + run_cmd 判据），假 Telnet 连接/假 proc，不碰真机。
  - 施工实录: 测试 fixture 的寄存器响应格式须与 parse_reg_single 真实格式
    一致（"r0 (/32): 0x0"，冒号形态解析不出）——**mock fixture 从实现的真实
    解析函数反向构造**，不凭想象；空响应在 has_command_error 之外（它只认
    错误关键词），"连接断=静默"也须视为读取失败。
  - 全量 464 绿（452+12: F-090 10 例 + F-089 扫描钉 2 例已在上一 commit 计入）。

## Unreleased — 2026-09-09（F-089 公开仓裸机器路径中性化 + 静态扫描钉）

- **F-089 处置（审计 WB-B5 / 简报 WB-20260909-03，fix+test，Orchestrator 亲执行）**:
  F-067b 自订"路径全部中性化、不允许新 commit 再回写机器路径"，但 legacy/README
  与 handoff_guard docstring 等仍带 `<d-claude-root>` 形态（F-069 二审 H-1 只查了
  `.github/`，漏了其余 tracked 文件——**检查面写成"上次查过的面"而非"全部面"是
  本次根因**）。处置两件:
  1. **中性化 15 处**（CHANGELOG 8 处历史账目段除外）: legacy/README ×8、
     README ×3、CONTRIBUTING ×1、SENSITIVE_FINDINGS ×1、handoff_guard
     docstring ×1。占位词按语境分两类: 工作区根 → `<d-claude-root>`
     （F-067b 既有惯例）; 私有仓指称 → `<维护者私有仓>`（指称对象是"哪个仓"
     而非路径本身）。handoff_guard 仅动 docstring 字符串，判据逻辑零改动。
  2. **静态扫描钉** `tests/test_source_hygiene_paths.py`（2 例）: 扫 git
     ls-files 的 .py/.md，断言零命中 `D:[\/]claude`（大小写不敏感、双分隔符）;
     先红后绿（临时放回一处 → 红 → 还原 → 绿）。**豁免 = {CHANGELOG.md}**:
     历史账目段属 append-only 保护区，路径是账目的一部分，事后擦写会断证据链
     （F-069 记账纪律）——豁免是显式决策并有最小性钉防静默扩大。
  - 施工实录: ① heredoc 传输层吞反斜杠把正则字符集变未闭合（PatternError）——
    含反斜杠的内容一律 chr(92) 构造（F-067b 教训第 2 条再验证）; ② 正则字符集
    内 `\]` 会转义闭括号，双反斜杠+斜杠才合法; ③ 红证注入后 `git checkout --
    README.md` 把已完成的中性化一并还原——checkout 恢复的是 HEAD 全文件，
    注入验证要在提交后做或用精确行还原。
  - 全量绿。
## Unreleased — 2026-09-09（F-088 verify 主流程失败/重试分支集成测试 + 死分支登记）

- **F-088 处置（审计 WB-B6 / 简报 WB-20260909-02，test，Orchestrator 亲执行）**:
  P0-1（F-085）漏网的根因是主流程「build 成功线」零覆盖。F-085 已补 happy path，
  本批扩面到**失败与重试分支**：新增 `tests/test_verify_mainflow_retry.py`（6 例，
  S1~S6），全部真实驱动 main()（临时 workspace + 步骤 mock + 真实台账/失败现场落盘断言）：
  S1 flash 重试耗尽 → flash_failed + last_failure.json（`.workbench/build/`，
  failure_context.py:70 实证路径）+ 早退落台账；S2 flash 第 3 次重试成功 → ok 且
  step_durations 含 flash；S3 build 重试耗尽 → build_failed；S4 analyze error 现实行为；
  S5 rtt capture 失败 → capture_failed + 失败现场；S6 HIL 守卫 exit 2。
  **⚠️ 新发现登记（超出原审计清单，按"只登记不修复"禁线处理）**：
  `build_has_errors` 分支（verify.py:583）**gcc/keil 两后端均不可达**——analyze
  error 不会 break 出 build 重试循环 → 循环耗尽后必走 build_failed 早退（543-556）。
  S4 用例钉住现实行为，修复死分支时翻转。处置选项：① 删死分支；② analyze error
  时 break 改判 build_has_errors（保留"产物存在但有错"语义）。交维护者拍板。
  **施工实录（三条 mock 教训）**：① `_slow(_flash)` 把函数对象当静态 result →
  flash.get AttributeError——带副作用的 mock 不能再被"静态返回值"包装器包一层；
  ② `mock.patch("verify.time.sleep")` 换的是**全局 time 模块**的 sleep（verify.time
  IS time），测试自用的 `_slow` 睡眠一并被吞 → duration_sec 全 0——改用
  perf_counter 自旋等待；③ last_failure.json 实际落 `.workbench/build/`（不是
  feedback/）。全量 452 绿（446+6）。

## Unreleased — 2026-09-09（F-087 生成器三连修：gpio 上拉 / systick Handler / adc 分频）

- **F-087 处置（审计 WB-B1 / 简报 WB-20260909-01，fix，Orchestrator 亲执行——<external-audit-platform> 暂不可用）**:
  三个生成器各一处缺陷（来源：2026-09-08 全项目审计 P1-4/P1-5/P1-6）——
  **① gen_gpio 上拉实为下拉（B 类静默）**: `in-pullup` 只写 CRL/CRH（CNF=10/MODE=00），
  而 RM0008 该模式下上下拉方向由 ODR 决定、复位 ODR=0 → 实际是下拉，与标签相反。
  处置 = `in-pullup` 追加 `ODR |= (1UL << n)`；其他模式零波及（反向钉
  `test_non_pull_modes_do_not_touch_odr_f087`）。`in-pulldown` 同族语义**本仓无此模式**，
  已在简报声明"只报告不实施"——报告结论：mode_map 无 pulldown 条目，无需处置。
  **② gen_systick 的 delay_ms 永久挂死（fail-loud）**: Handler 空体（仅注释）而
  delay_ms 依赖 tick_ms 递增 → 首次调用即死循环。处置 = Handler 体补 `tick_ms++`
  （F-080 同族不变量："ISR 必须推进被等待的标志"）；伴随约束 tick_ms 声明提前到
  Handler 之前（生成物是可独立编译片段，先用后声明编译即失败，钉
  `test_tick_ms_declared_before_handler_f087`）。
  **③ gen_adc 无 ADCPRE 配置（与仓内 KB 自相矛盾）**: 默认 /2 → 36MHz 超出
  `f103_known_issues.json` 明文的 14MHz 上限。处置 = 先清后置 CFGR 位 15:14 = 10b
  （ADCPRE=/6 = 12MHz），`|=` 保留其他位（钉 `test_adclock_prescaler_set_within_14mhz_limit_f087`
  断言无整体赋值）。
  - 先红: 6 例新增断言全红（ODR×2 / tick_ms×2 / ADCPRE×2）；修复后绿。
  - 变异验证 ×3: 撤 ODR → 2 红；撤 tick_ms++ → 1 红；撤 ADCPRE → 2 红；各自还原绿。
  - **施工教训（烟测拦截）**: ② 首版把 `delay_ms` 定义搬进片段时**漏了它的收尾 `}`**——
    F-078 语法烟测（arm-gcc -fsyntax-only）当场拦截 `expected declaration or statement
    at end of input`。这正是 F-078 建闸的价值实证：语法烟测抓的是"人眼与单测都看不出
    的结构错误"。初版单测 `assertIn("tick_ms", handler_body)` 也被注释字面量骗过
    （"F-087: 必须递增"注释含 tick_ms），改为 `assertRegex(tick_ms\+\+)` 语义断言——
    **断言要钉行为不要钉字面量**。
  - 全量 446 绿（439+7 新例）；语法烟测全绿（arm-gcc 在场）。

## Unreleased — 2026-09-08（F-086 gen_timer_int 双 C 类缺陷修复）

- **F-086 处置（审计 WB-A2 / 简报 WB-20260908-04，fix）**: gen_timer_int
  两项 C 类静默缺陷——
  **缺陷 1（向量名）**: TIM1 产出 `TIM1_IRQHandler` / 注释 `TIM1_IRQn`，
  CMSIS 事实为 `TIM1_UP_IRQHandler` / `TIM1_UP_IRQn`（bit25 = TIM1_UP）；
  生成物编译链接都不报错（弱默认处理函数接管）→ ISR 永不执行，真机表象
  "卡死/无反应"。修法 = 按定时器分派向量名（TIM1 → UP 变体，TIM2~4 常规
  命名不动，TIM9/10/11 兜底语义不变）。
  **缺陷 2（ARR 溢出）**: timer-int 固定 PSC=71（1MHz tick）无缩放自由度，
  ARR = 1e6//target_hz - 1；period ≥ 63ms 即超 16 位（1000//period_ms 整除
  使阈值早于名义 65.5ms——63ms→15Hz→ARR 66665，简报"约 66ms"的估算未计
  该整除，以实测为准），硬件截断后注释仍写名义周期。
  **ARR 路线选择论证（简报 §3③ 二选一）**: 选 **(a) 报错退出**——对照
  gen_pwm 的"最接近值+旁注"依赖候选 ARR 表可缩放（PSC 联动调频），周期类
  配置在固定 PSC 下无此自由度，钳制 65535 会产出实际周期偏离请求值 16 倍
  的"看似正确"配置；仿 gen_systick/gen_i2c 先例返回 `/* ERROR */` 注释，
  且 main() 的 timer-int 分支检出 ERROR 时 `sys.exit(1)`（机器消费方按
  退出码判失败，stdout 仍留机器可读错误）。
  - 先红: test_gen_interrupt_safety 新增 Timer1VectorNameTests 3 例 +
    test_gen_numeric_sweep 新增 TimerIntArrBoundaryTests 4 例（ARR 精确值、
    ERROR 分支、CLI 退出码 1）→ 7 例红；转绿；双重变异（向量名回退 +
    守卫移除）→ 7 例红 → 还原绿。
  - 简报 §3⑤ 复现复核: TIM1 输出 `TIM1_UP_IRQHandler` / `TIM1_UP_IRQn = 25`；
    TIM2@1000ms 输出 ERROR 且 exit=1。gen_pwm 对照物零改动；data/ 禁区零改动。

## Unreleased — 2026-09-08（F-085 verify.py 成功路径台账漏参修复）

- **F-085 处置（审计 WB-A1 / 简报 WB-20260908-03，fix）**: verify.py 正常出口的
  `record_checkpoint(...)` 只传 6 个关键字参数，漏 `gate_run` 与 `step_durations`
  （早退路径两者都传）。契约后果（checkpoint_ledger.py:68-70 原文）：① 成功路径的
  门禁重跑照常 append 台账，污染 release audit 的"上次 PASS"语义；② F-050 时长画像
  只收到失败样本，成功运行被当"旧格式"跳过并误报警告。
  处置 = 按简报 §3② "复用早退组装逻辑、勿出新分叉"：提取共享 helper
  `_step_durations_from(result)`（step_keys + step_durations 组装），正常出口与
  `_record_checkpoint_early_exit` 共用，正常出口补传两参数。**范围说明（超出简报
  §1 字面的一处，单独论证）**：早退路径的内联组装改为调用同一 helper——行为逐字节
  不变（既有 test_verify_failure_paths / test_checkpoint_ledger 全绿佐证），否则
  组装规则必然两处分叉；filter 口径统一为 early-exit 严格形态（status None 不收，
  真实运行 steps 必有 status，无实际影响）。**契约未变声明**：checkpoint_ledger.py
  零改动，本任务只修调用方。
  - 新增 `tests/test_verify_main_success_path.py`（3 例）——本仓**首个驱动 main()
    走通 build 成功线**的集成测试：临时 workspace + mock build/analyze/flash/capture
    （各 ~60ms 真实耗时保证 duration_sec>0），真实 checkpoint_ledger 落盘断言：
    --gate-run 成功运行 jsonl 不追加且 state.json 标 gate_skip；正常成功
    step_durations 非空且键为实际步骤；同 workspace 两次运行 append 两行。
  - 先红：两例失败原因正是 gate_run 未生效 / step_durations 为空；变异验证：
    删掉补传的两参数 → 2 例红 → 还原 → 绿。


## Unreleased — 2026-09-08（F-076 补：行内注释期望值订正，验收 L-1）

- **F-076 补（docs，2026-09-08 验收发现）**: gen_periph.py 的 F-076 行内注释
  「应 0xCB00」为 F-071 笔误的注释残留（与测试断言 0xCC40 及 F-076 段账本订正
  自相矛盾）。处置 = 注释改 0xCC40 并加订正指针；本段为账本记录（append-only，
  不改 F-071 旧段）。

## Unreleased — 2026-09-08（F-077 修复 TIM1 时钟总线：APB1 → APB2）

- **F-077 处置（生成缺陷修复 #4，fix，2026-09-08 剖析报告遗漏项）**:
  gen_pwm / gen_timer_int 的时钟使能硬编码 `RCC->APB1ENR |= RCC_APB1ENR_{tim}`，
  TIM1 是 APB2 外设（RM0008: APB2ENR bit 0 = TIM1EN）——旧版对 TIM1 产出
  `RCC_APB1ENR_TIM1EN`，该宏在 CMSIS 头不存在（A 类，编译可拦）；更隐蔽的
  变体是 AI 消费者顺手"修"成使能别的位 → 定时器时钟从未开启（B 类）。
  处置 = 新增 `TIM_BUS = {"TIM1": "APB2"}` 映射，两个生成器按表取总线；
  未知定时器保持 APB1 兜底（fallback 语义由既有测试钉住，真实 TIM9/10/11
  挂 APB2 属"未知外设支持"范围，另立事项不入本修复）。新增 TIM1 APB2
  断言 ×2（pwm / timer-int 各一）。

## Unreleased — 2026-09-08（F-076 修复 BRR fraction 进位丢失 + 订正 F-071 笔误）

- **F-076 处置（生成缺陷修复 #3/3，fix）**: F-071 登记的第 ② 号缺陷——
  gen_usart 的 BRR 装箱用 `(m<<4)|f`，fraction 舍入到 16（= mantissa 进位）
  时奇数 m 的 bit4 已被占用，`|16` 静默丢进位。实测 baud=1377 @72MHz：
  div=3267.974 → 旧版输出 0xCC30（=3267.0），修复后 0xCC40（=3268.0）。
  实际波特率偏差约 0.03%（远小于 UART 2% 容限）——如实评估：逻辑缺陷成立、
  实战危害低，修复价值在"生成器数值装箱必须可证明正确"。
  处置 = fraction>=16 时 mantissa+1、fraction=0 再装箱。
  **账本订正**：F-071 旧段与本例 docstring 曾写"应 0xCB00"为算术笔误
  （3268<<4 = 0xCC40；0xCB00 = 3248.0），按账本 append-only 纪律不改旧段，
  以本段为准。该笔误的 expectedFailure 若在修复后未订正会 XPASS（期望值
  本身错误无法转绿）——恰好演示了"没见过红的测试不算测试"的另一半：
  期望值也要能被证伪。GenKnownGapTests 三例清空，类随之移除。

## Unreleased — 2026-09-08（F-075 修复 gen_usart 低引脚 CRH 硬编码）

- **F-075 处置（生成缺陷修复 #2/3，fix，B 类静默缺陷）**: F-071 登记的第 ① 号
  缺陷——gen_usart 的 GPIO 配置硬编码 CRH，低引脚 (<8) 的位移落在 CRH 的
  错误字段上：实测 `USART2 @ PA2/PA3` 生成 `GPIOA->CRH` 位移 8（实为 PA10
  的配置字段），PA2/PA3 保持浮空 → **生成物编译通过但 USART2 TX 无输出**
  （B 类：构建关卡失明，只能靠 capture/verify 或真机调试兜底）。
  处置 = 改用 `pin_cr_reg(tx/rx)` 按引脚号选择 CRL/CRH（位移沿用
  `pin_cr_shift` 的 (n%8)*4，与两段寄存器布局一致）——寄存器选择逻辑收敛到
  F-071 已测的 helper 上。翻转对应 expectedFailure，并新增
  `test_low_pins_use_crl_high_pins_use_crh` 钉（断言 PA2/PA3 输出全部走 CRL、
  高引脚 PA9/PA10 仍走 CRH 防止修过头）。

## Unreleased — 2026-09-08（F-074 修复 gen_doc 依赖段 ENR 双写）

- **F-074 处置（生成缺陷修复 #1/3，fix）**: F-071 登记的第 ③ 号缺陷——
  gen_doc 依赖段拼接 `RCC_{rcc_register}ENR`，而 KB 的 rcc_register 本身已带
  ENR 后缀（实测全表 55 外设仅 APB1ENR/APB2ENR/AHBENR 三值，无一例外），
  产出 "RCC_APB1ENRENR" 这种头文件不存在的宏，AI 照抄进 C 代码即编译失败
  （A 类：闭环 build 可拦，但每轮烧录迭代白跑一次）。
  处置 = 防御式归一化：不以 "ENR" 结尾才补后缀，未来 KB 条目只写 "APB1"
  也能拼出合法宏名。`tests/test_gen_periph.py` 的 GenKnownGapTests 对应
  expectedFailure 已翻转，完整正确形态断言收敛进 GenDocTests（3 例 → 2 例）。

## Unreleased — 2026-09-08（F-073 README 版本标注漂移修正：单一事实源核对钉）

- **F-073 处置（文档漂移，docs+test）**: README「项目结构」段把 VERSION
  标成 0.3，而 VERSION 文件已是 0.4 —— 与 F-034"文档单一事实源"纪律冲突。
  处置 = 最小修正 + 机器核对:
  1. README:225 改为 `当前 0.4（版本唯一事实源 = VERSION 文件，经
     wb_common.toolkit_version() 读取）`——标注值与事实源指向同框写明;
  2. 新增 `tests/test_version_single_source.py`（2 例）: README 中任何
     "VERSION ... 当前 X.Y"标注必须等于 `toolkit_version()`; 找不到标注
     也会显式失败（防空转），测试 docstring 写明"改为完全不写版本号"
     是合法解法，届时须同步改写测试并记账。
  - 先红后绿: 临时把 README 改回 0.3 → 测试红（报 README:225 漂移），
    还原 → 绿。
  - 未采信方案（记账）: 由脚本从 VERSION 生成 README 该行——属引入
    生成步骤的重构，超出"最小修正"范围；机器核对钉已达到同等的防漂移
    效果且零构建成本。

## Unreleased — 2026-09-08（F-072 coverage_lint 口径修正：与真实覆盖率对齐）

- **F-072 处置（coverage_lint 双向脱节，fix）**: 2026-09-08 coverage 实测坐实
  旧口径（F-049 只看"tests 是否直接 import 模块名"）与真实行覆盖率双向脱节:
  - 假阳: `expectations.py` 24 例测试全部经 verify 再导出（tests 只
    `import verify`），旧口径报"未覆盖"，真实覆盖 95%;
  - 假阴: 模块仅被 import 但语句从未执行，旧口径算"已覆盖"。
  处置 = `scripts/coverage_lint.py` 判定口径重写为双模式:
  1. **static-reachability（默认，零依赖）**: seeds = tests 直接 import 的
     模块名，沿 scripts 内部 import 图（AST）做可达闭包——复现本仓
     "拆分件再导出"惯例（F-029/F-055~F-061）的间接覆盖;
  2. **coverage-data（`--coverage-data <.coverage>`）**: 用 coverage 包逐文件
     重算 executed/stmts，文件级"是否至少执行过一条语句"与真实行覆盖率
     同源; coverage 包缺失/数据文件缺失 → exit 2 带可行动指引。
  - JSON 契约新增 `mode`（static-reachability | coverage-data）、
    `coverage_data`、`coverage_pct`（仅真实模式）—— 纯增量，无破坏，
    `toolkit_min_version` 无需上调（契约变更三件套: 本段 + 同 commit
    test_coverage_lint_reachability 契约钉 + 此处声明）。
  - 回归钉 `tests/test_coverage_lint_reachability.py`（11 例）: 密封 fixture
    复现再导出链（修复前断言失败）、仓库级断言 expectations.py 不再误报且
    真零覆盖文件（cube_to_keil/serial_mux）仍被抓出、import 环终止性、
    coverage-data 模式抓"被 import 但 0 语句执行"（封假阴）、缺数据文件
    exit 2、strict 门禁双模式可用。coverage 包未装时相关 5 例自动 skip
    （CI 默认不装，静态模式不受影响）。
  - 实测（HEAD 8b8f2ba 基线）: 静态模式未覆盖清单 14 → 12，
    expectations.py / gen_periph.py 误报消失，真零覆盖 12 文件全数保留;
    coverage-data 模式与 coverage 实测逐文件一致。
  - 如实声明残余局限: 静态模式"可达 ≠ 每行都执行过"（tests import 但低
    执行率的文件仍会算已覆盖），该场景由 coverage-data 模式兜底——docstring
    与测试注释均已写明。

## Unreleased — 2026-09-08（F-071 gen_periph 测试补齐：0% → 99%）

- **F-071 处置（gen_periph.py 零覆盖补齐，test）**: 2026-09-08 全仓 coverage
  实测 scripts/ 6,664 语句仅 31%，`gen_periph.py` 528 语句 0% —— 而它是给
  AI 产出寄存器级 C 代码的唯一入口，生成物会被直接粘进固件。
  处置 = 新增 `tests/test_gen_periph.py`（50 例），只补测试不动生产代码:
  - pin_* helpers 逐条钉（位移 %8 环回 / CRL-CRH 分界 / 多位数引脚）;
  - 9 个 gen_* 各走"平凡路径 + 分支/边界": APB1/APB2 总线选择、SMPR1/2 与
    CCMR1/2 与 CRL/CRH 寄存器选择、BRR/CCR/PSC-ARR 换算、未知外设与非法
    参数的错误分支、gen_doc 的 relationships-only 兜底与输出目录默认值;
  - main() argparse 分发与 4 个必填校验的退出码 1;
  - 变异验证（先红后绿纪律）: 注入 3 处变异（pin_cr_shift ×8 / SysTick
    LOAD-2 / I2C fast CCR ÷3→÷2）→ 19 例转红; 还原后全绿。
  - 实测覆盖: `gen_periph.py` 0% → **99%**（528 语句缺 7，余量为
    `__main__` 守卫）。
  - 副产品（登记不修，范围限定"补测试"）: 发现 3 个生成缺陷，按 xfail
    纪律以 `expectedFailure` 钉在 `GenKnownGapTests`（修复后 XPASS 须翻转）:
    ① gen_usart 硬编码 CRH，低引脚 (<8) 应走 CRL; ② BRR fraction 舍入到
    16 时 `|` 拼装在奇数 mantissa 下丢失进位（1377 baud → 应 0xCB00 实际
    0xCC30）; ③ gen_doc 依赖段 `RCC_{rcc_register}ENR` 与寄存器名自带 ENR
    重复 → "RCC_APB1ENRENR"。


- **F-001**（Critical）feedback_db 首次落账死锁——button-toggle 建成以来
  反馈零落账（4866fb5 *(legacy, 9-01 历史重写后失效)*）。
- **F-002** config 容错 / **F-003** 采集超时诚实化（部分输出回收+失败
  现场落盘，待真机终判）/ **F-004** 落账三态留痕 / **F-005** hardfault
  默认 map 自动发现（1baeed2 *(legacy, 9-01 历史重写后失效)*、11eb319 *(legacy, 9-01 历史重写后失效)*）。
- **F-014** 校准库损坏容错（.corrupt 隔离 + 空库重建）（afc7265 *(legacy, 9-01 历史重写后失效)*）。
- **F-006/007/008/012** Low 清理组；F-009/010/011/013 记录不修（fa5efb4 *(legacy, 9-01 历史重写后失效)*）。
- 新工具 **release_audit.py**（M-3）: 发布记录事后审计 R1~R6（eb1e4c9 *(legacy, 9-01 历史重写后失效)*）。
- **主干补充**（主控，master，首轮换回后当日——R2 分支未及见的 8 commit）:
  hardfault 三层全修 symbols 0→126 真机坐实（920e187 *(legacy, 9-01 历史重写后失效)*）；F-015 workspace 跟随
  --project / F-016 采集窗进契约 / F-017 load_project_config 段语义双重错误
  （1819e18 *(legacy, 9-01 历史重写后失效)*，106/106）；插板终判四项全绿（d052060 *(legacy, 9-01 历史重写后失效)*）；A-02 哈希举证对账（f4b5d4f *(legacy, 9-01 历史重写后失效)*）。

## Unreleased — 2026-09-08（F-078 生成代码语法烟测：CMSIS 符号契约 + arm-gcc 前置闸）

- **F-078 处置（A 类缺陷前移，test）**: 新增 `tests/test_gen_syntax_smoke.py`
  —— 全部 gen_* 代码路径（18 片段 + 非整除注释分支）输出过
  `arm-none-eabi-gcc -fsyntax-only`。机制：把"AI 抄进工程 → build 炸 →
  烧录迭代白跑"的 A 类缺陷（幻影宏/语法错）前移到提交前就红。
  - stub 头 = "生成器 ↔ CMSIS 接口契约"：枚举生成器可引用的全部结构体
    成员与 RCC/外设宏；两头越界都算失败（生成器引契约外符号红，契约漏
    定义也红），另有反向钉：生成输出中每个 RCC 宏必须能在 stub 找到
    #define，防未来新增外设时漏扩契约。
  - 片段语义处理（如实记账）：生成物是贴进模块 .c 的混合片段（裸语句 +
    static 辅助函数），非完整翻译单元；烟测做机械变换（剥行首 static 后
    包进函数，GNU C 嵌套函数合法）换取语法+符号全量检查——static 存储
    类布局的合法性不在烟测范围，由 review 兜底。
  - 环境：arm-none-eabi-gcc 不在场时整组 skip（CI ubuntu 不装工具链，
    与 coverage-data 测试同款守卫）；变异验证：注入 gen_pwm 幻影时钟宏
    → 烟测 2 例红，还原后全绿。

## Unreleased — 2026-09-08（F-079 生成器数值扫描：点断言升级性质断言）

- **F-079 处置（连续域回归防线，test）**: F-071 的点断言可被"改舍入策略/
  改候选 ARR 表"绕过——孤点之外的整个值域不受保护。新增
  `tests/test_gen_numeric_sweep.py` 扫性质而非扫点:
  - USART BRR: 14 档标准波特率 × 双总线，性质 a) 装箱分频偏差 ≤ 半 LSB
    (1/32，正确舍入的紧上界，与速率无关——F-076 进位缺陷在这条性质下
    无处遁形)；b) 实际波特率误差 ≤ 2% (UART 实用容限)；
  - PWM: 1..2000Hz 全扫 + 高频样本，性质 a) 无旁注即必须精确整除
    (freq×(PSC+1)×(ARR+1) == 72e6 纯整数断言)；b) 旁注 actual 必须与按
    PSC/ARR 重算值一致 (生成器不许声称产不出的频率)；c) PSC/ARR ∈ 16 位。
  - 黑盒契约: 全部解析自生成输出，不 import 生成器内部变量。
  - 变异验证: 舍入 round→int (截断) → 半 LSB 性质红；还原后与
    test_gen_periph/smoke/卫生测试全绿 (59 例)。

## Unreleased — 2026-09-08（F-080 生成代码中断安全模式钉）

- **F-080 处置（C 类最低配置前移到测试，test）**: 钉生成物里中断相关
  的最低安全模式——丢了不报编译错但属 C 类缺陷: ① ISR 共享变量 volatile
  (丢了在 -O2 下 delay_ms 死循环)；② delay 必须 __WFI 睡眠；③ SysTick
  CTRL 必须含 TICKINT (否则 tick 永不走)；④ 定时器 ISR 先查更新标志、
  清标志在 if 体内且先于业务 TODO (清在体外=每次中断都清, 清在业务后=
  慢了丢标志)；⑤ Handler 名必须符合 CMSIS 向量表命名 (名字错=中断
  静默不触发, 链接器不报错)。与 F-071 的 IRQ 编号钉互补不重复。

## Unreleased — 2026-09-08（F-081 hardfault 解析层补测 + 新缺陷发现登记）

- **F-081 处置（失败归因主体补测，test）**: hardfault.py 300 语句 27%
  (2026-09-08 实测)，它是闭环 Step 4b 失败归因的主体且核心全是纯函数。
  新增 `tests/test_hardfault_parse.py` 20 例: parse_reg_value（含 sp/msp
  整词匹配防误吸）、parse_mdw_value、parse_registers 全 dump、
  classify_fault 六分支（no_fault 语义=2026-08-12 修复钉 / FORCED 下
  BFSR>UFSR>MFSR 优先级 / 未知位原样落 raw 不装懂）、parse_map_symbols
  （GCC ld 版式 + 伪行过滤 + ARMCC 版式 + 缺文件）、_map_degradation_note、
  resolve_address（区间匹配 + F-005 无 size 最近前导兜底 + 低于一切返回
  None）、classify_address_range（F103 地址空间 7 分区）。
  **新缺陷发现登记**: resolve_address 注释"优先匹配小函数（更精确）"与
  实现 `size > best_size`（选最大）矛盾——嵌套场景 PC 落在大函数内的
  小 helper 时会误报外层函数，误导归因。按 xfail 纪律以 expectedFailure
  登记（断言按注释意图写），修复另立 commit (F-082)。既有
  test_hardfault_map.py 的单符号场景与新语义不冲突（零修改全绿）。

## Unreleased — 2026-09-08（F-082 修复 resolve_address 符号匹配优先级）

- **F-082 处置（归因准确性修复，fix）**: F-081 登记的注释/实现矛盾——
  resolve_address 的 `size > best_size` 实际选**最大**包含符号。危害场景:
  生成代码把多个函数内联进同一 region 时（或符号表含大小函数嵌套），
  PC 落在大函数内的小 helper 会误报成外层函数，HardFault 归因直接指错
  修改位置。修复 = `best is None or sym["size"] < best_size`（真正选最小
  包含符号，同尺寸保持先到优先）；无 size 的 GCC 符号区间匹配恒空，
  F-005 最近前导兜底路径不受影响（既有测试钉住）。F-081 的
  expectedFailure 翻转为常规断言。

## Unreleased — 2026-09-08（F-083 知识库数据一致性校验）

- **F-083 处置（上游数据防线，test）**: stm32f103-ref.json (55 外设) 是
  rm_lookup/gen_periph/gen_doc/phase_minus_one 的共同上游，此前无一致性
  防线——RCC 位错一位 = 生成代码使能错外设，IRQ 号错 = 中断静默不触发。
  新增 `tests/test_kb_hygiene.py` 8 例结构不变量校验: _meta 计数与实际
  一致（漂移即红）、base 地址空间合法性（外设区 + CM3 私有区 + FSMC
  0xA0000000，GPIO 多基地址版式特判）、clock rcc_register ∈ 实测合法集
  且 bit<32、引脚端口/编号物理合法（mode 可选——通道类引脚本无 mode）、
  IRQ 编号 ≤67 且符合 CMSIS *_IRQn 命名、寄存器 offset 十六进制可解析、
  known_issues 登记簿非空。
  规则演进如实记账: 初版两条规则过严是规则错不是数据错——NVIC/SysTick
  base 在 CM3 私有区、FSMC base 0xA0000000 是 RM0008 规定区域、通道类
  引脚本就无 mode，均已按数据手册修正校验范围。

## Unreleased — 2026-09-08（F-084 CI 覆盖率棘轮门禁）

- **F-084 处置（防静默侵蚀，ci）**: ci.yml 新增 coverage-gate job——
  coverage run 全量套件 + `coverage report --fail-under=38`（棘轮下限：
  2026-09-08 实测 TOTAL 40%，留 2pt 平台差异余量；纪律只升不降，
  提升后须同步上调并入账）。与 unittest 金丝雀 job 分离：金丝雀刻意
  不装 coverage（陌生人 clone 语义），本 job 装 coverage 后
  coverage-data 模式的 5 例测试在 CI 也激活。38 这个数字的动机：
  F-071 前的真实覆盖率曾从无人知晓的低位静默漂移，度量修好（F-072）
  之后的下一步就是让"掉下去"变成 CI 红。
## Unreleased — 2026-09-05（F-070 陈旧分支清理：仓库卫生）

- **F-070 处置（5 个陈旧 worktree 分支 + PR #6 worktree 留尾清理，chore）**:
  2026-09-05 末次核验发现 8 个 GitHub 分支里 5 个是 9-03 R3 期间
  F-046~F-050 5 个 PR 的 worktree 留尾（PR 全部已合并到 master，
  但 worktree 远端分支未删）；按 9-03 拍板"5 worktree 全部清理"
  原则（见 memory `embedded-toolkit-2026-09-03-reorg-complete.md`），
  本应随 PR merge 立即 `git push origin --delete` 清远端，
  留尾至 9-05 = 2 天陈旧债。

  5 个陈旧分支（PR #1~5，已合并到 master）:
  - `embedded-hil-origin-guard` (PR #1, F-046) @ c4f3a2a3
  - `embedded-checkpoint-ledger` (PR #2, F-047) @ f850154a
  - `embedded-fixture-doctor` (PR #3, F-048) @ 1231bb67
  - `embedded-coverage-lint` (PR #4, F-049) @ c7e2a483
  - `embedded-duration-profile` (PR #5, F-050) @ 23103b37

  PR #6 worktree 留尾（`embedded-keil-archive-cleanup-20260905`
  远端分支 + 本地 worktree `.claude/worktrees/keil-archive-cleanup`):
  PR #6 2026-09-05 已合并，按 9-03 拍板本应 PR 合并后立即
  `git worktree remove` + `git branch -D`；同样留尾至 9-05。

  处置（`git push origin --delete` 一次性 5 远端分支 +
  本地 worktree remove + branch -D）:

  | 操作 | 前 | 后 |
  |---|---|---|
  | GitHub 远端分支 | 8 | 3 (master + PR #6 + PR #7) |
  | 本地 worktree | 3 (master + PR #6 + PR #7) | 2 (master + PR #7) |
  | 本地分支 (worktree 之外) | 0 | 0 |
  | 陈旧分支数 | 6 (5 R3 + 1 PR #6) | 0 |

  删前 sanity (5/5 远端分支 tip 验证):
  - `git merge-base --is-ancestor <sha> master` 全部 YES
  - 5 分支 tip 全在 master 历史里，删后无 commit 失达 (git commit
    object 与 master 引用链独立，删分支名仅删引用不删对象)
  - 0 未提交改动 / 0 未推 commit

  GitHub 分支终态: `master` (3a253e4) + `embedded-keil-archive-
  cleanup-20260905` (7f55d62) + `freshcheck-fixes-20260905`
  (8895e24) — 3 个全在用，0 个陈旧。

  教训: 9-03 拍板"worktree 清理"只清本地 worktree，未联动
  `git push origin --delete` 远端分支，形成 2 天陈旧债。流程
  改进建议: worktree 清理 checklist 加"远端分支删除"一项，
  待办登记 (不在本 commit 范围)。

  零行为变化，纯仓库卫生 commit。CHANGELOG 增 1 段，0 文件
  代码改动。

## Unreleased — 2026-09-05（F-069 补: fresh-checker 二审 2 新债整改）

- **F-069 补 处置（fresh-checker 二审 2 新债，docs+process）**: 二审报 2 条新债:
  - **H-1 (新债, 必修)**: PR 模板含 `<user-home>\...` 绝对路径, 违反 F-2
    敏感信息扫描纪律。处置=`.github/PULL_REQUEST_TEMPLATE.md` line 31/51
    两处路径中性化: `~/.claude/skills/fresh-checker/SKILL.md` +
    `~/.claude/projects/<workspace>/memory/push-user-identity-rule.md`。
    验真: `grep "<user-home>" .github/` 0 命中。
  - **H-2 (新债, 必修)**: CONTRIBUTING.md §"F-035 流程例外条款" 失守处置
    段自相矛盾 (一面说"失守 = 立即 revert", 一面又用 PR #6 特例"不
    revert")。处置=显式二分:
    - A. 未来失守 (master 仍可回滚): 立即 revert → 重开 → CHANGELOG 账目
      → 复盘 (4 步不变, 明示"revert 是默认, 不是评估后再决定")
    - B. 历史失守 (PR 已合 master, hash 有效 + 测试绿 + 无安全/数据
      丢失): 不 revert (强 revert 断引用链) → 走 fresh-checker 二审 →
      整改作为新 PR → CHANGELOG 账目 (本仓 F-069 模式)
    - 明示"历史失守特例不构成失守处置常态"防"等发现再补"借口
  - **M-1 (顺手, 仓外)**: archive README `<d-claude-root>\archive\embedded-toolkit-
    keil-legacy-20260905\README.md` §"⚠ 唤起本 archive 前必读" 段示例
    仍示范 `<d-claude-root>` 替换值, 自打耳光。改示例为 `<你的工作区根>`
    (例: `D:/projects/embedded-toolkit`), PowerShell + sed 两段同步。
    archive 在仓外 (<d-claude-root>\archive\), 不入 git 索引, 仓内账目仅记录
    改动事实。

  零行为变化, 纯 docs/process 整改。325/325 全绿, skipped=1 不变。证据
  commit `1241be3`。

## Unreleased — 2026-09-05（F-069a~e 事后审计整改：fresh-checker 报 5 必修全清）

- **F-069a 处置（C-1 archive README 复活路径坏，docs+fix）**: fresh-checker 报
  archive README §"已知限制" 写"uv4 路径仍由 `machine.json:uv4_exe` +
  `keil_build.py` 自身解析"——但 F-067a 已删 `wb_runtime.resolve_param` 里
  `name=="uv4"` 特判, 实测拷回 archive 跑 `keil_build.py build --json` 必报
  `缺少必要参数: uv4` (C-1)。处置=archive README 改写:
    - §"已知限制" 第一条明确: `wb_runtime` 已无 uv4 特判; uv4 需命令行
      `--uv4` 或工程级 `keil.uv4_exe` 段或 KEIL_ROOT env 三选一显式提供;
      `machine.json:uv4_exe` **不再被 wb_runtime 消费** (F-067a 后)
    - 新增 §"⚠ 唤起本 archive 前必读" 段: 引导用户把 `<d-claude-root>`
      占位符替换为本机用户主目录盘符 (默认 D 盘, 但不假设), 配 sed/PowerShell
      全局替换示例
  顺手 L-2: `scripts/verify.py` `_keil_bridge_paths` 错误信息分多行, 同样
  引导替换占位符。先红 (errors=11) → 改 → 325/325 全绿。证据 commit `ed197de`。
  archive README 在仓外 (<d-claude-root>\archive\), 不入 git 索引, 仓内账目仅
  记录改动事实。

- **F-069b 处置（H-1 _keil_bridge_paths 零测试，test+fix）**: fresh-checker 报
  `verify._keil_bridge_paths` (F-067b 新增 54 行) 仓内零直接测试,
  F-054 import 卫生测试通过 ≠ 该函数行为正确。处置=新增
  `tests/test_keil_bridge_paths.py` 4 例 (KeilBridgePathsTests):
    - (a) env=set + 路径在 + 脚本在 → 返 (build_path, analyze_path)
    - (b) env=set + 路径不在 → FileNotFoundError 指向 archive (验错误信息含
      "占位符" 引导, 跨 F-069a 验证)
    - (c) env=unset + 默认路径不在 → FileNotFoundError
    - (d) 路径在但脚本缺失 → FileNotFoundError "脚本缺失"
  全部纯 mock (env-var / temp dir), 不触 archive 物理副本。
  **先红后绿 (F-035 纪律)**: 临时把 `_keil_bridge_paths` 改 `return None, None`
  → 4 tests, 2 failed (b/c 抛错测试红) → 还原 → 4 tests OK, 证明钉子在
  回归时真能拦截。基线 321 → 325, skipped=1 不变。证据 commit `82ce8fd`。

- **F-069c 处置（C-2 F-035 流程门禁无代码卡，docs+process）**: fresh-checker 报
  F-035 贡献流程被绕过 (PR #6 在 fresh-checker 前被 merge, reviews=[]
  comments=[]), 流程门禁只靠人守、无代码卡是结构性缺陷。处置=三件套:
    - `.github/PULL_REQUEST_TEMPLATE.md` 新增 "fresh-checker 复审门禁" 段
      (4 必填项: 已派审计 / Critical-High-Medium-Low 数量 / 已修完或接受
      风险 / 维护者直合豁免需勾选 + 例外理由 ≤200 字) + "commit 署名 9-02
      拍板" 勾选项 + Co-Authored-By trailer 警示
    - `.github/CONTRIBUTING.md` 新增 "F-035 流程例外条款 (F-069c 成文)" 段:
      主体 + 4 类例外清单 (hotfix / 纯 chore-deps bump / 上游 mirror /
      流程债重置) + 4 类例外禁止清单 (删文件 / 改共享层 / 改公共契约 /
      合并不属本仓代码) + 失守处置 4 步 (revert → 重开 → CHANGELOG → 复盘)
      + 历史失守段 (PR #6 不再 revert 原因: 6 commit hash 有效 + 全绿,
      走 F-069f fresh-checker 二审闭环)
    - CHANGELOG 本段 (即 F-069c 段) 账目
  零行为变化, 纯 docs+process。证据 commit `4e652f7`。

- **F-069d 处置（H-2 红钉 + H-3 文档谎言，test+docs）**: fresh-checker 报
    - H-2: F-067a "先红后绿"在 `test_special_tiers` 上不成立 (resolve_param
      'uv4' 永远 (None, ""), 旧 `assertIn(("", "machine:uv4_exe",
      "auto:uv4"))` 接受空串恒绿), 违反 CONTRIBUTING.md §26 "没见过红的
      测试不算测试"。处置=同测试方法加反向钉 `assertNotIn(s_wb,
      ("machine:uv4_exe", "auto:uv4"))` 固化 F-067a "删 uv4 特判" 行为
      不可逆。先红后绿: 加回 uv4 特判 → 1 test FAILED "unexpectedly found" →
      还原 → 1 test OK, 反向钉真能拦截 (commit `a8193df`)。
    - H-3: `tests/test_writeback_guards.py:85` 注释 "wb_runtime 签名多一个
      skill 段名参数 (默认 "keil")" 与 `wb_runtime.SKILL_NAME` 实际值 "wb"
      (F-067a 改) 不符——文档谎言。处置=改注释为 "(默认 "wb" 是历史延续,
      原 "keil" 2026-08-28 中性化、2026-09-05 F-067a 退役区拆 archive 后
      改 "wb"; 默认值仅兼容)"。H-3 还指出 7f55d62 / 8c087b9 commit message
      数字错 ("5 例" 实际只删 3 例) —— 已推 master, 改历史需
      force-with-lease + 用户另批, 本 commit 不动, 见本段末尾脚注。
  全量 325/325 全绿, skipped=1 不变。

  > H-3 commit message 数字修正脚注: 7f55d62 / 8c087b9 message 写的 "5 例"
  > 实指 5 例 error_db_grow 用例 (F-067b 段), 但其中 2 例 (test_healthy_session
  > _cache_appends_no_dup / test_corrupt_error_db_refused_not_wiped) 在 8c087b9
  > 内删除, 实际净删 3 例, 净减 7 例来自 4+3=7 (token_stats 4 + error_db_grow
  > 3) 与 CHANGELOG 账目 "净减 7 例 (-4 token_stats F-066 / -3 error_db_grow
  > F-067b)" 一致。commit message 措辞 "5 例" 是粗算错误, 真实数为 3, 数字
  > 修正在 F-069e 段, 历史不动。

- **F-069e 处置（M-3 CHANGELOG 22 旧 hash 失效声明，docs）**: fresh-checker 报
  22 个旧 hash (920e187 / d052060 / cc54e45 / 1819e18 等 8-26~8-31 handoff
  时期) 全部 `git rev-parse --verify` MISS, F-051 教训未根治——F-051 仅处理
  `6e3ebbc` 一个, 其余 21 个 hash 仍散落 8-30/8-31 Unreleased 段。处置=
  批量给 21 个 hash 加 `*(legacy, 9-01 历史重写后失效)*` 后缀
  (F-051 已显式处理 6e3ebbc, 不动)。实测 `grep` + `git rev-parse --verify`
  再核: 22/22 hash 失效已显式声明, 外部审计 grep 到 hash 不会再
  "看似可点但点开 404"。批改 23 处 (21 hash + 2 个重复出现)。本段同行
  处理 (M-3 + F-069c 账目合并, 因都属 docs-only 整改)。


## Unreleased — 2026-09-05（F-066~068 仓内清洁：删 token_stats + Keil 退役区拆 archive + 关联清理）

- **F-066 处置（删 scripts/token_stats.py，chore+test）**: 维护者本人 Claude Code
  会话成本计费工具（扫 `~/.claude/projects/<workspace>/*.jsonl` 按 verify/build/
  design/docs/discussion 5 桶分类算月成本），默认路径与开源用户场景完全不对齐，
  与 STM32/verify/闭环/真机无任何关系。处置=删 `scripts/token_stats.py` + 删
  `tests/test_zero_coverage_pure.py::TokenStatsTests` 4 例（class 整体随被测
  对象退役，文件继续覆盖 phase_minus_one / rm_lookup / svd_to_json）。
  先红后绿：临时移走 `token_stats.py` → test_zero_coverage_pure import 阶段崩
  （ImportError, 328 → 303）→ 还原 → 实际删 + 改 → 324/324 绿。证据 commit
  `f23d639`。

- **F-067a 处置（去 wb_runtime keil 专属死代码，refactor+test）**:
  `scripts/wb_runtime.py`（原 `keil_runtime.py` 2026-08-28 中性化）含 3 个
  Keil 专属死分支：`_machine_uv4_exe()` / `_auto_detect_uv4()` +
  `resolve_param` 里 `name=="uv4"` 两段特判。Keil 退役区拆 archive 前置清
  理。处置=删 3 个分支 + 删 `shutil.which` import + `SKILL_NAME` 默认值
  `'keil' → 'wb'`（与中性化命名对齐；实际所有调用方均显式传 `skill="gcc"/
  "openocd"/"serial"`，默认 "wb" 仅为兼容值，实测从未触发）+ 头图改写 +
  docstring 同步。测试 fixture 同步中性化：`test_gcc_build.py` GccSectionLoadTests
  注释 `默认段名是 keil 遗留 → wb 历史延续`；`test_writeback_guards.py` /
  `test_runtime_contract.py` fixture 路径 `keil.json → wb.json`（机制测本与
  keil 无关）。先红后绿路径：尝试构造红钉（改 `_machine_uv4_exe` 返空 / 删
  uv4 特判）→ 测试仍绿，因 `_machine_uv4_exe`/`_auto_detect_uv4` 当前**零
  测试直接调用**，`test_special_tiers_are_machine_name_coupled` 写得过宽
  （接受空串），不能用红钉——这是 "**死代码删了行为不变**" 的天然先绿，改
  后全量 52/52（runtime_contract + gcc_build + writeback_guards）+ 全量
  324/324 验证零回归。证据 commit `0c86d6e`。

- **F-067b 处置（Keil 退役区完整拆 archive，refactor+test）**:
  2026-08-28 Keil 从 AI 工作台退役定案后沉到 `scripts/legacy/keil/`，自述
  "不主动维护、不进任何默认路径，但随时可以原样唤起"。9-05 完整拆出到
  `<d-claude-root>\archive\embedded-toolkit-keil-legacy-20260905\`：

  | 源路径 | 大小 | 用途 |
  |---|---|---|
  | scripts/legacy/keil/{README.md, keil_build.py, keil_analyze.py, keil_project.py} | 39+678+380+119 行 | AI↔Keil 自动化桥（UV4 驱动/ARMCC 诊断/.uvprojx 扫描） |
  | scripts/error_db_grow.py | 345 行 | 知识库自增长（五重门控） |
  | data/keil-error-db.json | 786 行 / 28KB | ARMCC V5 错误码知识库（30 条） |
  | config/keil.json | 3 行 | 占位 `{"operation_mode": 1}` |

  处置流程：`git rm` 删仓内 tracked（git 历史保留被删 blob，可由
  `git log -- <path>` 查）→ `git show HEAD:<path>` 从当前 commit 取
  字节级一致副本到 archive 目录。仓内 7 个 tracked 文件删除，物理副本
  71KB（脚本 + JSON + README）落地 archive。

  `scripts/verify.py` 改写：常量 `KEIL_BUILD` / `KEIL_ANALYZE` 替换为
  `DEFAULT_KEIL_ARCHIVE` + `KEIL_BRIDGE_DIR`（env=`EMBEDDED_TOOLKIT_KEIL_ARCHIVE`，
  未设时回退到 archive 默认路径）；新增 `_keil_bridge_paths()` 启动时检测 +
  `FileNotFoundError` 指向 archive README；`step_build` / `step_analyze` 在
  `builder="keil"` 分支调 `_keil_bridge_paths()` 拿脚本路径；头图 docstring
  加注 F-067b 拆 archive 路径（raw 字符串，F-053 钉防 `\c` 非法转义）；
  路径中 `<d-claude-root>` 全部中性化为 `<d-claude-root>` 占位符（F-2 敏感信息
  扫描纪律：9-01 历史重写后不允许新 commit 再回写机器路径）。

  `tests/test_writeback_guards.py` 同步：删 `import error_db_grow` + 删
  `ErrorDbGrowGuardTests` 3 例（`_cache_entry` 损坏/健康 + `grow` 拒写）+
  删静态判据 `test_no_bare_json_writes_in_standalone_scripts` 里
  `error_db_grow.py` 名字（留 `release.py` 一份盯防 F-022） + 头图加注
  error_db_grow 自身回归留 archive 副本，主仓零 Keil 引用 = 验证目标。

  先红后绿：`git rm` 删 4 项后 test_writeback_guards import 阶段崩
  （ImportError, 324 → 303, errors=1）→ 改 verify.py + 删 error_db_grow
  测试 → 321/321 全绿，skipped=1 不变。净减 7 例（-4 token_stats F-066 /
  -3 error_db_grow 测试 F-067b）；coverage_lint 14 不变（token_stats /
  keil_* 本来就在测试覆盖中，不在未覆盖清单；14 个未覆盖是别的脚本，
  本次未触动）。证据 commit `8c087b9`。

- **F-067c 处置（文档同步 + coverage_lint 豁免改空 + test_legacy_subdir
  语义更新，docs+test）**:
  README.md 目录树注释 `legacy/keil/ 为退役留门区 → legacy/ 空目录占位,
  Keil 退役区已拆 archive, F-067b`；data/ 注释删 `错误库`（keil-error-db
  已拆）；config/ 注释加 `keil.json 退役后已拆 archive`；文档索引删指向
  `scripts/legacy/keil/README.md` 链接，改为指向 archive README
  （路径中性化）。
  `machine.example.json` `_help` 注释：`uv4_exe 仅供 scripts/legacy/keil/
  退役桥使用 → 仅供 archive 退役桥使用 (F-067b 后仓内零 Keil 引用,
  uv4_exe 可留空字符串)`。
  `SENSITIVE_FINDINGS.md` 通过项段：删 `config/keil.json` 引用；新增
  "移除项"段，记录 F-067b 拆出的 4 个文件 + 物理副本路径 + git log 查
  历史 + F-1/F-2 处置对 archive 副本仍生效（无 PII / 机器路径残留）。
  `scripts/coverage_lint.py` `DIR_EXEMPT` 由 `{"legacy"}` 改为 `set()`
  + 注释说明：Keil 退役区拆 archive 后 legacy/ 目录保留为空，未来再有
  工具置入时按需重新加入。`tests/test_coverage_lint.py` `test_legacy_subdir_excluded`
  语义更新：原 "legacy/ 不强制覆盖" → "DIR_EXEMPT 清空, legacy/ 子树下
  的 .py 文件**会**被报告（与其他未覆盖脚本同等）"。
  新建 `scripts/legacy/README.md`（仓内 38 行）：历史 + 现状 + 唤起方法
  + 未来退役工具置入规范。
  全量 321/321 绿，skipped=1 不变；coverage_lint 14 不变。证据 commit
  `7bbe4ba`。

- **F-068 处置（基线账目，docs）**: 本次清理的基线账目 (CHANGELOG 末次
  账目是 F-059 的 321 例, 9-04 末态, 经实测**仍是 321**——9-04 后无
  新 commit 改变测试数):
    - F-066 删 `TokenStatsTests` 4 例: 328 (实测 9-05 当前基线) → 324
    - F-067b 删 `ErrorDbGrowGuardTests` 3 例: 324 → 321
    - **本 PR 终态: 321/321 全绿, skipped=1 不变**
    - coverage_lint: 14 → 14 (14 个未覆盖本就是其他脚本, 本次未触动;
      F-049 实测"基线 14"清单里没有 token_stats / keil_*, 它们本就
      有测试覆盖)
    - 仓内 Keil 引用: 0 (F-066 + F-067a/b/c 联合消除; 仅剩 verify.py
      docstring 里 `<d-claude-root>\\archive\\...` 中性化路径指向
      archive 物理副本)
    - 触发链: F-046 `--require-schedule-origin` 门禁不受影响
      (Keil 工程 builder="keil" 是离线动作, 不进 release.py G0~G3 门禁
      默认路径)

## Unreleased — 2026-09-05（0.4 复核收口：账目 hash / 索引兜底 / 语法卫生，F-051~053）

- **F-051 处置（0.4 账目证据 hash 断链，docs）**: 0.4 节 F-047 引用的 `6e3ebbc` 是
  署名重写前短 hash（重写后现行历史为 `eef1851`）——0.3 重写曾声明"重写前短 hash
  全部失效"，本次重写漏做等效声明。外部复核逐 hash 验证 0.4 节 16 个引用：15 OK
  / 1 MISS，本条即该 MISS。处置=账目改指现行 hash。教训=历史重写后必须重跑
  CHANGELOG 引用 hash 全量可解析性检查（`git rev-parse --verify <hash>^{commit}`）。
- **F-052 处置（.workbench 运行时产物无索引兜底，chore）**: F-047 新增
  checkpoints.jsonl 与既有 state.json / *.corrupt 均写入固件工程 `.workbench/`，
  而本仓 .gitignore 无该条目——F-015 伪工程事故路径若在仓内复现，台账产物将进入
  git status 并有误提交风险（实测 check-ignore 未命中）。处置=.gitignore 增
  `.workbench/`；固件工程侧"config/expectations/releases 入库、state 忽略"的建议
  不变（见 README）。
- **F-053 处置（tests docstring 非法转义 SyntaxWarning，fix+test）**:
  test_failure_hints.py:3 非原始 docstring 含 `\.`——Python 3.12+ 升格为
  SyntaxWarning，coverage_lint 的 AST 全扫每轮都向 stderr 吐警告。处置=docstring
  改 raw；新增 test_source_hygiene 钉：scripts/ + tests/ 全量逐文件 compile，
  SyntaxWarning 与 DeprecationWarning（3.10/3.11 上同类告警的旧名）均升格 error
  防回潮。外部复核时扫描全仓仅此 1 处。
- **F-054 处置（verify/hardfault 模块级副作用惰性化，refactor，防腐方案 §3.3 步骤 1）**:
  两脚本曾有模块级 `OPENOCD_EXE = load_machine()[...]`——import 即文件 IO，
  machine.json 缺失时向 stderr 吐回退警告，6 个测试文件被迫注释豁免，CONTRIBUTING
  禁令 #2 亦以此为存在理由之一。处置=verify 改 `_openocd_exe()` 惰性函数（4 个使用点
  同步替换），hardfault 在 run_openocd_diag() 内惰性解析；新增 test_import_hygiene
  钉（fresh-import 式绕过 sys.modules 缓存：load_machine spy 断言 import 期零调用 +
  stderr 零输出 + 常量不再绑定）；6 例测试豁免注释收编；CONTRIBUTING 禁令 #2 /
  AGENTS.md 速查同步改写——禁令保留，理由从"副作用"升级为"分层"，防回潮机制不变。
  先红后绿：钉在修前 3/3 红（spy 命中），修后 3/3 绿。这是 verify.py 拆解
  （防腐方案 §3.3）的前置步骤——此后拆出的模块不再背负 import 期 IO。
  全量 **306 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-055 处置（expectations.py 拆分件——verify.py 拆解步骤 2，refactor，防腐方案 §3.3）**:
  期望契约层自 verify.py 摘出成 `scripts/expectations.py`（166 行）：ExpectationError /
  load_expectations / evaluate_expectations / _expect_matched / contract_hashes（含仅其
  使用的 _sha256_file）五符号整体搬迁，全部本就带 workspace 参数、零全局依赖，纯函数
  可单测。wire 兼容=verify 再导出五符号（`verify.X is expectations.X` 同一对象实测），
  35 处 `verify.X` 测试引用零修改；`import math` 随唯一使用点迁出。新模块仅标准库、
  不 import verify（分层禁令 #2）、无 machine 读取（test_import_hygiene 经 import 链
  继续覆盖）。钉=既有 24 例判定 + fixture 三关 + 35 处调用面，钉全程保持全绿；
  verify.py 1832 行（F-050 时长画像显示 capture 占 67%，下一步步骤 3 摘 capture_rtt）。
  本条纯搬迁零新增用例，全量 **306 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-056 处置（capture_rtt.py 拆分件——verify.py 拆解步骤 3，refactor+test，防腐方案 §3.3）**:
  RTT 采集后端整体摘出成 scripts/capture_rtt.py（204 行）：_step_capture_rtt（更名公开
  step_capture_rtt）+ _rtt_telnet / _rtt_read_until_prompt / _rtt_cleanup + 两个 _RTT_*
  常量。行为逐字节不变的两组差异：① WORKSPACE 全局改 workspace 参数（verify 调度点
  传参，OpenOCD 子进程 cwd 语义不变）；② openocd 路径经 load_machine 惰性解析
  （F-054 惯例）。wire 兼容 = verify `from capture_rtt import step_capture_rtt as
  _step_capture_rtt` 再导出旧私有名——3 处测试钉零修改：2 处
  mock.patch.object(verify, "_step_capture_rtt")（return_value 型 mock 任意签名兼容，
  调度点加传 workspace 不破）+ F-031 运行时钉（patch 的是 sys/subprocess/time 共享
  模块对象，对本模块同样生效）。verify.py 1646 行（-187），socket/threading import
  随唯一使用点迁出。**红利**：新增 test_capture_rtt 七例——RTT 时序（reset halt →
  resume → 宽限 → rtt setup → rtt start → server start 逐条断言，F-003 级防假 PASS
  知识）拆分前从未被真断言，现为真单测；另钉控制块未找到不重试、3 次竞态重试、
  存活会话 halt+shutdown 礼貌清理、_rtt_read_until_prompt 三态、2 参旧调用形态兼容。
  全量 **313 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-057 处置（physical_gate.py 拆分件——verify.py 拆解步骤 4，refactor+test，防腐方案 §3.3）**:
  物理层门控整体摘出成 scripts/physical_gate.py（188 行）：step_physical_gate 同名搬迁
  （TCL 运行时生成 + PHYS_GATE_RESULT 解析 + 判定数学 + 各 probe_error 分支）。
  差异三点（逐字节搬迁前提下）：WORKSPACE 全局改 workspace 参数（TCL 落盘与子进程
  cwd 均用之）；openocd 路径经 load_machine 惰性解析（F-054 惯例）；函数内
  `import re as _re` 原样保留。wire 兼容 = verify 同名再导出，调度点加传 workspace；
  无测试直接引用该符号，签名扩展零破绽。verify.py 1482 行（-164），datetime 等
  其余 import 仍被 verify 其余部分使用故保留。**红利**：新增 test_physical_gate
  八例——TCL 生成逐片段钉（预热节奏注释/初始化边沿告警/read_memory/mask 插值/
  结果行格式）、判定数学（4.0/s ok、4.8/s timing_fail+时钟树回滚文案）、
  insufficient_samples、三类 probe_error、禁用态零开销守卫。修前这些逻辑
  需要真机才能走到，从未被断言过。全量 **321 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-058 处置（doctor.py 拆分件——verify.py 拆解步骤 5a，refactor，防腐方案 §3.3）**:
  环境预检家族整体摘出成 scripts/doctor.py（279 行）：doctor_report / _print_doctor /
  _check_tool / _first_version_line / _detect_default_branch / _fixture_main_sha /
  fixture_health / _DOCTOR_KEYS 整块逐字搬迁（F-041 引入的原块）。差异仅 import
  收归本模块（os/subprocess/sys/hashlib + openocd_runtime.swd_probe + wb_common 四件），
  抽取脚本断言块内零 WORKSPACE 引用（F-041 的 workspace 无关设计在此兑现）。
  wire 兼容 = verify 再导出五符号（doctor_report/fixture_health/_print_doctor/
  _detect_default_branch/_fixture_main_sha），调度分支与 CLI 零改动。测试 patch 目标
  随迁（F-029 先例）：test_doctor 三处 load_machine、test_fixture_doctor 一处
  _fixture_main_sha 改钉 doctor 模块；subprocess.run 为共享模块对象原钉不动。
  经验入账：逐字搬迁块必须跑 AST 未定义名扫描——首轮漏 TOOLKIT_ROOT/hashlib/sys/
  swd_probe 四个 import，靠 import 报错逐个补不如一次性静态扫。
  verify.py 1482 → **1225 行**。全量 **321 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-059 处置（checkpoint_ledger.py 拆分件——verify.py 拆解步骤 5b，refactor，防腐方案 §3.3）**:
  F-047 台账家族摘出成 scripts/checkpoint_ledger.py（120 行）：CHECKPOINT_STATUSES /
  _git_head / record_checkpoint（双写逻辑）逐字搬迁；**_record_checkpoint_early_exit
  留守 verify**——它是读 WORKSPACE 全局与 result/args 的编排胶水，留守使其对
  record_checkpoint 的调用仍走 verify 再导出面，test_build_failed_records_checkpoint
  的 patch 零修改。wire 兼容 = verify 再导出三符号，main() 调度、早退 5 调用点、
  10 处测试调用零修改。测试 patch 目标随迁：test_checkpoint_ledger 10 处
  `_git_head` 改钉 checkpoint_ledger 模块（record_checkpoint 内部解析已随迁，
  verify 层 patch 不再可拦截——F-029 先例）。`atomic_write_json` 随唯一使用点
  迁出 verify 的 import。已知语义微调（记账）：ts 由 verify 本地 now_iso（固定
  +08:00）改为 runtime_common.now_iso 规范版（本地时区）——时刻不变，本机
  +08:00 输出逐字节一致。verify.py 1225 → **1129 行**。
  全量 **321 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-060 处置（failure_context.py 拆分件——verify.py 拆解步骤 5c，refactor，防腐方案 §3.3）**:
  失败现场家族摘出成 scripts/failure_context.py（156 行）：_save_failure_context
  （agent_hint 五分支派发）/ _filter_capture_lines（F-003 行过滤口径）+ 两常量 /
  resolve_capture_timeout（F-016）。**_finish_capture_timeout 留守 verify**——内嵌
  sys.exit(1) 与 _output 调用，是派发胶水而非逻辑；经再导出面调用本模块。
  差异三点（记账）：WORKSPACE 全局改 workspace 参数（verify 7 处调用点同步传参）；
  TOOLKIT_ROOT 自 wb_common 导入（agent_hint 随其推导，test_failure_hints 钉改指
  failure_context 模块）；ts 走 runtime_common.now_iso（同 F-059 记账）。
  静态守卫跟进：test_failure_hints 的维护者路径扫描增加 failure_context.py——
  提示串搬去哪，守卫跟到哪。经验复用：抽取后立即 AST 未定义名扫描（F-058 教训
  兑现，本次零缺失）。verify.py 1129 → **993 行**（跌破千行）。
  全量 **322 全绿**（+1=守卫新增 failure_context.py 扫描例；skipped=1 仍 F-026）。
- **F-061 处置（capture_semihosting.py 拆分件——verify.py 拆解步骤 5d 收官，refactor+test，防腐方案 §3.3）**:
  main 内联 semihosting 会话摘出成 scripts/capture_semihosting.py（64 行）：
  run_semihosting_session（cmd 构建/Popen/communicate）+ SemihostingTimeout 载体异常。
  **控制流契约（关键设计）**：超时 → 抛 SemihostingTimeout(proc) 且**模块不 kill
  不收尸**——F-003 的回收/归因/exit(1) 全在留守的 _finish_capture_timeout（携带
  proc 完成），归因链逐字节不变；非超时异常原样抛出由调用方 capture_failed 分支
  处理（与原行为一致）。调度点注释（reset halt 确定性起点/2026-08-16 教训/F-028
  留门）原位保留。verify.py 993 → **977 行**。**红利**：test_capture_semihosting
  三例——cmd 逐条钉（含 sleep ms 换算与 cwd）、超时载体不抢先 kill（防二次回收
  拿不到部分输出的回归）、非超时异常透传。逻辑全部外置达成：verify.py 剩余 =
  编排调度 + 报告输出（纯胶水，F-049 行数哲学：不再为凑 300 行而碎片化）。
  全量 **325 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-062 登记+处置（推送权限纪律缺位，docs，维护者拍板）**: 维护者 2026-09-05
  明确要求：Agent 不得直接 push 远端，推送须先经维护者审核——此前 Agent 具备
  push 能力且无成文约束（当前 15+ 提交未推送即为待审状态）。处置=CONTRIBUTING
  增「推送纪律」节 + AGENTS.md 速查补行：本地 commit → 维护者审核 → 维护者推送
  或明确授权；推送前检查清单（全量测试绿 / 工作区干净 / CHANGELOG 引用 hash
  可解析——历史重写后尤甚，见 F-051）；force-push 仅限维护者执行。纯文档零代码。

## Unreleased — 2026-09-05（防腐方案 §3.3 拆解 7 模块收官 + 推送纪律成文 + 仓边界清理 + 修复收口）

15 commit 累计，含 14 commit 已推 GitHub master（`96796ed..60d9bc0`）+ 1 commit
本地领先（`dc94b12` 仓边界清理，待推）：

  - **F-054 处置**（拆解前置：OPENOCD_EXE 模块级惰性化）——本条与上方
    「0.4 复核收口」段重复记账（双堆时期产物），**以彼段为准**（内容更全:
    306 全绿/收口链/AGENTS 速查同步），本行留指针防断链（F-092）。
- **F-055 处置（拆解步骤 2：expectations.py 拆分件，refactor）**: 期望契约层
  5 符号摘出（166 行，零全局依赖、纯函数可单测）；verify 再导出 5 符号，35
  处测试零修改（F-029 同款手法）；分层禁令 #2 兑现（新模块不 import verify /
  无 machine 读取）。verify.py -154 行。全量 306 全绿。
- **F-056 处置（拆解步骤 3：capture_rtt.py 拆分件，refactor）**: RTT 采集后端
  4 符号摘出（204 行，行为逐字节不变）；`WORKSPACE` 全局改 `workspace` 参数，
  OpenOCD 子进程 cwd 语义不变；2 参旧调用形态经缺省值 None 保持兼容
  （`test_capture_rtt` 钉）。verify.py -187 行。新增 7 例真单测——RTT 时序
  钉死 F-003 级防假 PASS（reset halt → resume → 宽限 → rtt setup → rtt start
  → server start 逐条断言）、控制块未找到不重试、3 次竞态重试、存活会话
  halt+shutdown 礼貌清理、2 参旧调用形态兼容。verify.py 1646 行。全量 313 全绿。
- **F-057 处置（拆解步骤 4：physical_gate.py 拆分件，refactor）**: 物理层门控
  整体摘出（188 行，WORKSPACE 全局改 workspace 参数 + openocd 路径惰性解析）；
  新增 8 例真单测——TCL 生成逐片段钉（预热节奏注释 / 初始化边沿告警 /
  read_memory / mask 十进制插值 / 结果行格式）、判定数学（4.0/s ok、4.8/s
  timing_fail + 时钟树回滚文案）、三类 probe_error 路径（无稳态闪烁 / 读失败
  率超限 / 无结果行 3 重试）、禁用态零开销守卫。verify.py -164 行。
  全量 321 全绿。
- **F-058 处置（拆解步骤 5a：doctor.py 拆分件，refactor）**: 环境预检家族整体
  摘出（279 行，零 WORKSPACE 引用——F-041 的 workspace 无关设计兑现）；verify
  再导出 5 符号，调度分支与 CLI 零改动；经验入账：首轮漏 4 个 import（hashlib/
  os/subprocess/sys + swd_probe + wb_common），靠 import 报错逐个补；教训
  复用：抽离后立即 AST 未定义名扫描。verify.py -261 行。全量 321 全绿。
- **F-059 处置（拆解步骤 5b：checkpoint_ledger.py 拆分件，refactor）**: F-047
  台账家族 4 符号摘出（120 行）；`_record_checkpoint_early_exit` 留守 verify
  （读 WORKSPACE 全局与 result/args 的编排胶水）；wire 兼容 = verify 再导出
  3 符号，10 处测试 patch 目标随迁（F-029 先例）；ts 走 `runtime_common.now_iso`
  规范版（时刻不变）。verify.py -96 行。全量 321 全绿。
- **F-060 处置（拆解步骤 5c：failure_context.py 拆分件，refactor）**: 失败现场
  家族 4 符号摘出（156 行）；`_finish_capture_timeout` 留守 verify（嵌入
  sys.exit(1) 与 _output 调用——派发胶水而非逻辑）；WORKSPACE 全局改
  workspace 参数（7 处同步）；TOOLKIT_ROOT 自 wb_common 导入——agent_hint
  指引随其推导；ts 走 runtime_common.now_iso。verify.py -136 行。
  全量 322 全绿。
- **F-061 处置（拆解步骤 5d 收官：capture_semihosting.py 拆分件，refactor）**:
  semihosting 会话 2 符号摘出（64 行）；控制流契约（成功 → 返回 tuple；
  超时 → raise `SemihostingTimeout` 携带 proc，模块不 kill 不收尸——F-003 的
  回收/归因/exit(1) 全在 `_finish_capture_timeout` 留守）；非超时异常原样
  抛出。verify.py -16 行（终点 977 行）。新增 3 例真单测（cmd 逐条钉、超时
  载体不抢先 kill、非超时异常透传）。全量 325 全绿。**防腐方案 §3.3 拆解
  收官**——verify.py 剩余 = 编排调度 + 报告输出（纯胶水）。
  - **F-062 处置**（推送权限纪律成文）——与上方「F-062 登记+处置」
    同一事件重复记账（双堆时期产物），**以彼段为准**，本行留指针
    防断链（F-092）。
- **F-051~053 修复收口（fresh-checker 复核 High 处置 9-05 上午）**:
  - **F-063（H3 修复，code）**: `physical_gate.py` `fail_reads` 解析改
    默认 -1 + ValueError 异常 + 负值 raise `probe_error`——
    修前非法值（`abc` / 负号 / 缺失）静默默认 0 绕开"读失败率超限"分支；
    修后探针实测 `fail_reads=abc` → status=probe_error。3 例新 test 钉
    （缺失/负值/字母三路径）。全量 327 全绿。`71fb20a`。
  - **F-064（H2 修复，docs）**: CHANGELOG 0.4 节标题下补"本账目与 docs 中
    引用的'重写前短 hash 全部失效'——同 0.3 节 9-01 公开准备的声明"等效
    段，覆盖两轮重写（0.3 filter-repo 脱敏 + 9-02 推送署名 filter-branch
    user-identity）；引用本节 hash 前请用
    `git rev-parse --verify <hash>^{commit}` 验证现行可解析。`c3bcb6d`。
  - **F-065（H1 标注，docs）**: F-062 推送纪律节末尾 + AGENTS.md 速查同位
    追加"本节性质"段，显式标"道德约束非技术卡"——本仓无任何 git hook /
    pre-push / CI 阻断逻辑会拦截 Agent 推送，技术兜底在（1）GitHub 远端
    分支保护 master 需 PR + ≥1 审 +（2）维护者人工审核；防"以为已卡死"
    误读。`60d9bc0`。
- **`19c9521 chore(setup-matt-pocock-skills)` 处置（agent 协作 skill 落地,
  docs）**: 19 个 PR 待审期间按 Matt Pocock skills 框架注册工程——docs/agents/
  三件套（issue-tracker / triage-labels / domain）+ AGENTS.md ## Agent skills
  段指向上述文件；本次"AI 协作私约"迁出后该 commit 的 docs/agents/ 实际
  已不在仓内（`dc94b12` 边界清理合并删除），但其本意"工作流登记"以新仓
  `<d-claude-root>\embedded-handoff\docs\agents\` 形式继续存在——按维护者
  拍板，登记本节作为完整性记账。
- **`dc94b12` 仓边界清理（refactor 0.4 边界）**: 维护者拍板公开工具库
  embedded-toolkit 不应含维护者 ↔ Agent 协作私约——迁出 17 文件（AGENTS.md
  / HANDOFF-AGENT.md / docs/agents/×3 / docs/handoff/×5 / docs/superpowers/×6
  / skills/fresh-checker/×1）到新私有仓 `<d-claude-root>\embedded-handoff\`
  （独立 git 仓，commit `0845ea6 *(legacy, 9-01 历史重写后失效)*` *(legacy, 9-01 历史重写后失效)*，不推 GitHub 远端）；本仓改写 3 文件
  （CONTRIBUTING 删"推送纪律"段 + README 结构图/文档索引/末段去私约引用 +
  handoff_guard.py docstring 引用改外链 + raw string 修正 SyntaxWarning
  复用 F-053 教训）；**本仓净减 3511 行**。scripts/handoff_guard.py
  保留——沙盒禁线机器判据是工具库本职而非私约，spec 文档迁出后由维护者
  人工外链引用。

## 0.5 — 2026-09-09（静默失败清零 + 生成器修复 + 治理基建）

> 发布内容 = 2026-09-08~09 的 F-071~F-093 全部账目（上方 Unreleased 堆，
> 时间新段在上）。要点导览:
> - **生成缺陷修复 ×9**（F-074~077/F-082/F-086/F-087: ENR 双写/usart 低引脚/
>   BRR 进位/TIM1 总线/resolve_address/TIM1 向量名+ARR 溢出/gpio 上拉/
>   systick 挂死/adc 分频）——生成器数值与寄存器选择全部有性质级测试钉
> - **静默失败面清零**（F-090: telnet halt/reg/read-mem 失败语义 + 烧录判据
>   只信 returncode）
> - **主链补漏**（F-085 成功路径台账漏参 + F-088 失败/重试分支集成测试）
> - **治理基建**（F-084 覆盖率棘轮 38%/F-089 路径扫描钉/F-091 同源收敛/
>   F-093 hooks 探针）+ **已知缺陷白纸黑字**（F-096 hook 漏报/build_has_errors
>   死分支——登记待拍板，不藏）
> - 测试规模: 325 → **478**（+153）; 全量绿（skipped=6 属设计）

## 0.4 — 2026-09-04（质量守门 + 契约统一）

> **本账目与 docs 中引用的"重写前短 hash 全部失效"**——同 0.3 节"开源准备"
> （line 472~480）的声明。本节内容经两轮重写：① 0.3 公开准备 filter-repo
> （脱敏 Windows 用户名+工作区盘符），重写前 commit 图封存于
> `../archive/embedded-toolkit-prehistory-20260901.bundle`；② 0.4 复核前
> 9-02 推送署名 filter-branch（xujiujiu0628 user-identity filter-branch），
> 详见 [[push-user-identity-rule]]。引用本节 hash 前请用
> `git rev-parse --verify <hash>^{commit}` 验证现行可解析；现行 0.4 节
> 16 hash 引用经 F-051 复核 16/16 可解析。

本版主题：**五条守门工具齐备 + runtime_common 共享层抽取 + HIL 入口可追溯**。
50+ commit 兑现路线图 F-035~050 全链 + F-029 整车收口；F-号账目分散于下方
6 段 Unreleased 按发现日期归档（回放粒度优先于合并重排），本节只做导览。

### 五条守门工具

- **HIL 入口可追溯（F-046）**：`release.py gate1` 启用 schedule origin 守卫
  （`--require-schedule-origin`），flash / capture 必经台账。`6561e31`
- **verify 进度台账（F-047）**：checkpoints.jsonl + state.json 双写，早退
  路径不落账 + 落盘扩 step_durations + atomic_write_json 防撕裂。
  `eef1851 / e5852e3 / f850154`
- **fixture doctor（F-048）**：doctor 体检新增 fixture_health 三态判定
  （在场 / 漂移 / 正常），git show main 对比不污染工作树。
  `1231bb6 / 4dad1b2`
- **scripts/ 覆盖缺口 lint（F-049）**：AST 扫 test_*.py import 找未被引用
  scripts 文件，取代行数红线。`c7e2a48 / 7da9b27`
- **分层前时长画像（F-050）**：verify step-level timing 埋点（build /
  flash / capture / rtt 都有 duration_sec） + duration_profile 工具出
  min/p50/p95/max/占比。`35bef57 / c4487b7 / 23103b3`

### 契约统一

- **F-029 runtime_common 共享层**：wb / openocd / serial 三 runtime 22
  个同名符号抽取到 Layer 0.5 共享层（25 规范符号防环），AST 同形重复
  浪费 **195→4 行**；17 工具消费方零迁移，特征钉先按现实绿（`serialize`
  hook 注入保三家分叉、`normalize_path` serial 留份、`save_local_config`
  守卫撤销——整写天然免损）。`17b58f3 / 7b81786 / 98a36f9 / 6d9a898 / 3c2dba6`

### 防腐纪律 + 文档统一

- **F-035** CONTRIBUTING 增「分层与复用 / 先钉后拆 / 契约三件套 / 文档单一
  事实源」四节 + AGENTS.md 工程纪律速查
- **F-036** .gitattributes = `* text=auto eol=lf`（R8 修正：仓本全 LF，
  renormalize 恒 no-op；autocrlf 检出假象定性）
- **F-037** PR 模板补契约三件套自查行
- **F-038** 契约 fixture 入库 `.workbench 最小合法样例进 tests/fixtures/`
- **F-039 / F-040** 真实 fixture 即时抓到 README 示例单数 pattern 非法
- **F-034** README 账目同步：路线图撤下已收口 F-021~F-024 改列 F-031 / F-032
  实况；特性条去写死用例数；效果预览 JSON 加注 0.2 时期实录
- **66ca43f** README 新增 Windows 首次跑测试告警说明（GBK 乱码是 F-020 诚实
  化设计被 Windows 终端解码失败，工具本身 OK）

### 用户署名 + 仓配置

- 用户署名重写 14 commit（`filter-branch` 用户身份统一，详 release notes
  账本说明节）`xujiujiu0628(noreply)`
- 仓内 git config 配上用户身份
- 公开仓元数据：关 is_template / Projects；开 secret_scanning /
  push_protection / dependabot_security_updates（9-04 同期）

### 已知遗留（已登记）

- **F-031** Linux 真机路径整体未验证
- **F-032** serial_mux socat 限制按实情声明
- ESP32 接入立项暂缓（无目标板，路线图决策 esptool + probe-rs 仍有效）

---

## Unreleased — 2026-09-03（分层前时长画像，F-050）

- **F-050（分层前时长画像 / verify step-level timing，feat+test）**: 9-02
  方案四-4。"分层"前**先做时长画像**——不拍脑袋切层，用数据驱动。
  处置=双轨：① verify.py 每个 step 入口加 `t0 = time.time()` 出口写
  `step_info["duration_sec"]`（F-046 旧测试同步兼容——只追加字段）；
  ② 新工具 `scripts/duration_profile.py` 读 `.workbench/state/
  checkpoints.jsonl`（F-047 落盘）+ `result.steps.*.duration_sec` 聚
  合每个 step 的 min/p50/p95/max/sum/占比。`--demo` 跑 mock 数据自检；
  无真机场景下报告**透明标注**"非真机表现"——真机一跑数据自动真实化。
  mock 示意（典型单次真 verify）：**capture 67% 主导、build 21%、flash
  7%、physical_gate 3%、analyze 1%**——给"分层"决策的数据信号：捕获
  独立（占 67%）最大收益，analyze 单独跑不划算（启动开销比它大）。
  `tests/test_duration_profile.py` 14/14 绿（读 jsonl 3 + 聚合 1 + 百
  分位 4 + summarize 2 + CLI 4），全量 **258/258 绿**（skipped=1 仍
  F-026 opt-in）。对你 verify 的影响：每次跑 verify 多记 4 个
  `duration_sec` 字段（追加，向后兼容）；release audit 后续可按
  `checkpoints.jsonl` 看趋势（"最近 N 次 capture p95 涨了 30%"）。

## Unreleased — 2026-09-03（覆盖缺口 lint 取代行数红线，F-049）

- **F-049（scripts/ 覆盖缺口 lint 取代行数红线，feat+test）**: 9-02 方案
  四-3。**仓内此前根本没有"行数红线"——只在 memory 里有方案意图，本
  次按意图真做出工具**。行数是假命题：一个 200 行 const array 和一个
  200 行状态机风险天差地别；工程师为过红线拆文件反而劣化可读性。覆盖
  缺口才是真问题：工程师加新模块忘了给测试加 hook，PC 测试编译过但
  路径没测到，要等真机复现才发现。新工具 `scripts/coverage_lint.py`
  用 AST 扫 `tests/test_*.py` 的 import / from-import，收集所有引用
  的模块名；列 `scripts/` 下"未被任何 test 引用"的 .py 文件：
  ① 默认模式仅报告 (exit 0)；② `--strict` 发现未覆盖 exit 1 (CI 门
  禁用)；③ `--json` 机器可读；④ `legacy/` 目录豁免（F-029 退役 keil
  桥不强制覆盖）；⑤ `coverage_lint.py` 自身豁免（工具自检）。真仓
  实测发现 **13 个未覆盖文件**（cube_to_keil / gen_periph / openocd
  系列 5 个 / serial 系列 6 个）——CI 门禁开了就能早期抓。`test_
  coverage_lint.py` 13/13 绿（AST 解析 6 + 文件配对 4 + CLI 3），
  全量 **257/257 绿**（skipped=1 仍 F-026 opt-in）。对你 review /
  release 流程的影响：新增"覆盖缺口"作为可选门禁（默认不开启），
  行数从此**不再**作为任何 release 判据。

## Unreleased — 2026-09-03（doctor 体检扩 fixture 维度，F-048）

- **F-048（doctor 体检接入 fixture 状态检查，feat+test）**: 9-02 方案四-5
  （P0 余 2 单之一）。当前 doctor 只查工具链（gcc/openocd/make/SWD），
  不查 fixture；fixture 漂移是嵌入式测试最隐蔽的雷（PC 测试 PASS 真
  机挂）。处置=把 `tests/fixtures/contract/` 体检接到 `doctor_report`：
  ① **在场性**：config.json / expectations.json 缺失 → status="fail"；
  ② **漂移检测**：用 sha256 对比本地 vs 仓库 main 版（`git show main:...`
  不污染工作树），漂移 → status="warn" + 列出 mismatches 字段名；
  ③ 状态聚合进 `summary["fixture"]`（与 tools/swd 平级）。`_print_doctor`
  新增 fixtures 行（带 drift / missing 备注）。`fixture_health()` 接
  `skip_drift_check` 参数（测试场景：占位时显式跳过 git 调用，不破
  "占位不跑子进程" 守卫）。`test_doctor.py` 旧 `test_structure_and_
  summary_consistency` 同步加 fixture 计数（向后兼容：fixtures 缺失时
  行为不变）。9/9 新测（`test_fixture_doctor.py`）+ 全量 **253/253
  绿**（skipped=1 仍 F-026 opt-in）。对你 doctor 命令的影响：`--doctor`
  默认开启漂移检测（轻量 git show，秒级），`--doctor --json` 多了
  `fixtures` 字段 + `summary.fixture` 子项。

## Unreleased — 2026-09-03（进度台账，F-047）

- **F-047（verify 进度台账可重放证据，feat+test）**: 9-02 方案四-2。当前
  verify.py 跑出结果只落 feedback_db（校准用），不存 commit 锚点；事后
  无法回答"v1.1.0 tag 之前最后一次 PASS 是哪天哪个 commit"。处置=双写：
  ① `.workbench/state/checkpoints.jsonl` 追加台账（8 字段：ts/git_head/
  git_branch/status/duration_sec/origin/step_keys/contract_hashes，给审计
  链）；② `state.json["last_checkpoint"]` 覆盖（与 jsonl 末行同步，给消费
  方读"上次状态"）。`_git_head()` 隔离 git 调用，失败回空字符串而非抛
  （非 git 工程 / git 不可用）。主流程在 `_log_feedback_event` 之后
  `_output` 之前调一次 `record_checkpoint`；落盘失败不阻断（审计非门禁，
  stderr 告警即可）。**注意：当前 main() 只在正常出口落台账，早退路径
  （build_failed/flash_failed/capture_failed）不落——这是已知覆盖缺口，
  下次按需要补**。`record_checkpoint` / `_git_head` 单元 7 + main 集
  成 1，共 8/8 绿；全量 **252/252 绿**（skipped=1 仍 F-026 opt-in）。
  对 release audit：以后查"某 tag 之前最后一次 PASS"= `grep checkpoints.jsonl`
  + 按 ts/commit 过滤，零人工翻 git log。

## Unreleased — 2026-09-03（HIL 入口可追溯，F-046）

- **F-046（HIL 任务入口可追溯到 schedule/dispatch，feat+test）**: 9-02
  方案四-1。用户拍板 HIL 范围=flash+capture（build 是 PC 端不算，整流水线过
  宽）；默认 `task_origin=manual` 兼容现有 VS Code 直接调子工具（build/flash/
  debug 不走 verify.py，零影响），新增 `--task-origin {manual,schedule,dispatch}`
  与 `--require-schedule-origin` 旗标；开启硬卡时 manual 拒绝并 exit 2（区别
  于 0=成功/1=失败）；每次执行把 origin 写入 `result.steps.{flash,capture}.origin`
  并追加 `.workbench/state/audit.jsonl` 一行 JSON（ts/origin/step/status/command）
  ——台账是审计而非门禁，落盘失败不阻断主流程。`enforce_hil_origin()` + 
  `append_audit_entry()` 单元测试 10 + main 集成测试 3（mock step_flash / 
  _step_capture_rtt 验证守卫真的在 flash 前生效）；全量 **244 全绿**
  （skipped=1 仍 F-026 opt-in 活跳）。对你 VS Code 工作的影响清单：手动
  build/flash/debug 零影响；手动 verify 放行并打 `origin: "manual"` 标记，
  release audit 一眼可辨手动 vs CI 攒的 PASS；CI/release 门禁脚本加
  `--require-schedule-origin` 即可拦截手动跑。

## Unreleased — 2026-09-02（防腐纪律成文 + 换行符策略固化 + 契约 fixture，F-035~040）

- **F-035 登记+处置（成熟纪律仅靠惯例维持，docs only）**: 长期防腐方案三轮源码分析
  判定——本仓不缺防腐机制，缺机制覆盖面与成文化："先钉后拆"（F-029 六 Task 全程
  演练）、"先红后绿"（建仓 fix 一贯执行）、"复用不复制"（runtime_common 已建但
  "脚本自含"惯例未退役，22 同名符号三份存留的根因由其 docstring 自述）、文档单一
  事实源（F-034 亲踩）——全部只靠惯例与 commit message 传承，下一双手（含代管
  智能体）未必接得住。处置=把已兑现实践成文，不引入新流程：
  ① CONTRIBUTING 新增四节「分层与复用」（五层图+三条可机检 import 禁令+脚本自含
  退役+落层决策表）、「行为保持型重构：先钉后拆」、「契约变更三件套」、
  「文档同步（单一事实源）」，「测试与 PR 纪律」补先红后绿与注释 F 编号可追溯条；
  ② AGENTS.md 加「工程纪律速查」（执行侧摘要八行；明令与 CONTRIBUTING 分歧以
  后者为准——成文纪律的同时不制造新的双权威）。无代码改动；全量 **215 全绿**（skipped=1 仍 F-026 opt-in 活跳）。
- **F-036 登记+处置（R8 换行符策略固化，chore，含方案判据修正）**: 方案基线判
  「三态并存、需一次 renormalize」定性有误——`git ls-files --eol` 实证索引区
  94/94 blob 本就统一 LF，三态只是本机 `core.autocrlf=true` 的检出态假象，
  `git add --renormalize` 实为恒零 diff 的 no-op。处置=新增 `.gitattributes`
  （`* text=auto eol=lf`，仓库自身固化"检出恒 LF、入库自动归一"，不再依赖各机
  autocrlf 个人设置；当前零二进制，不预写 binary 规则，未来误判按
  `*.<ext> binary` 逐条补），本地工作树强制重检出收敛 95/95 全 LF。无代码改动；
  换行翻转行为零影响，全量 **215 全绿** 两跑实证（skipped=1 仍 F-026）。
- **F-037 处置（契约三件套进 PR 必经表单，chore）**: F-035 成文的「契约变更
  三件套」只活在 CONTRIBUTING 正文，靠"记得去读"生效；`.github/
  PULL_REQUEST_TEMPLATE.md` 检查清单补一条自查项（同 commit 契约钉 /
  CHANGELOG 契约变更段 / toolkit_min_version 评估，不适用须注明），使规则
  进入每次提 PR 的必经表单——单人项目里"清单即评审"。纯模板文字，零代码；
  全量 **215 全绿**（skipped=1 仍 F-026）。

- **F-038 登记+处置（契约 fixture 入库，test+docs）**: `tests/fixtures/contract/`
  收录 .workbench 契约最小合法样例（config.json + expectations.json），期望条目
  覆盖全部九字段（id/desc/texts/patterns/capture_group/min/max/xfail/xfail_reason），
  test_contract_fixtures 三关验证 —— lint 全绿（唯一 warning=xfail 提示，F-026 口径）/
  loader 能吃（verify.load_config + wb_runtime.load_project_config + load_expectations）/
  四态判定语义（全信号 pass+pass+xpass 且 xpass 强制判红、缺 TODO xfail、低于下限
  fail 带 min 细节）；config 字段另钉与 README 公示值逐键一致。咬合验证：fixture
  min/max 对调 → E9+语义两例红 → 还原 → 绿。schema 演化时 fixture 同步改，diff 即评审点。
- **F-040 登记+处置（README 示例契约非法，docs，fixture 即发现）**: 「5 分钟上手」
  第 2 步示例 FR-ADC-02 用单数 "pattern" 键，而 loader 与 lint 均只认复数 "patterns"
  非空数组（load_expectations "texts 与 patterns 须二选一" 拦截）——照抄示例的用户在
  verify 首步即收到 "期望清单非法"。红证=按示例原样构造实测 loader 拒绝；处置=README
  示例改复数（与 fixture 同形，修后示例块实测 loader 3 条 + lint 零错）+
  test_singular_pattern_key_rejected 钉死单复数差异防回潮。教训归因：契约样例此前
  只在文档里"展示"，从未过 loader/lint 回路 —— F-038 入库回路后当轮即抓到本例。
- **F-041 登记+处置（--doctor 环境预检 + swd_probe 下沉共享层，feat）**: 长期防腐
  方案 §6.1 建议的工具链环境矩阵自检落地——`verify.py --doctor` 打印 toolkit/Python/
  machine.json 四键/gcc/openocd/make/SWD 连通性后退出，报障随 issue 附
  `--doctor --json` 输出，把"环境不同"类无效往返消灭在入口。关键设计：
  ① **swd_probe 从 release.py 私有实现下沉至 openocd_runtime**——发布门禁 G0.5 与
  doctor 共用同一命令与判据，防两处口径再漂移；对象同一性
  （`openocd_runtime.swd_probe is release.swd_probe is verify.swd_probe`）由
  test_doctor 钉死；② **占位路径永不执行**——machine.example.json 的 `<...>` 占位值
  绝不触发子进程（mock 守卫钉死，触发即 AssertionError）；空/占位 → skipped 如实标注；
  ③ doctor 分支先于工程发现，不依赖 .workbench 工程；machine.json 缺失走 load_machine
  回退链并如实标 mode=fallback；④ 退出码恒 0——诊断报告，不是门禁；
  ⑤ 版本行 stdout/stderr 合并取首行（OpenOCD 版本打印在 stderr 的实情）。
  伴随微调：swd_probe attempts 参数化，末次失败不再空转 sleep；doctor 传 1 做单次
  快探、门禁 G0.5 保持 3 次重试（语义不变，test_doctor 双向钉死）。
  实测：本机真 machine.json 三工具 ok、无板时 swd=fail 如实报（非伪装）；全量
  **231 全绿**（skipped=1 仍 F-026 opt-in 活跳）。

## Unreleased — 2026-09-01~02（代管 R3：跨平台回收 + 外围模块补齐入账；次日 F-029 整车收口）

- **F-027 登记+修复（P0，TDD 先红后绿）**: `verify.py::_step_capture_rtt()` 裸用
  `subprocess.CREATE_NEW_PROCESS_GROUP`——该常量仅在 CPython `if _mswindows:` 分支内
  绑定（subprocess.py:80-82 实证），Linux/macOS 上属性访问即 AttributeError；且 README
  「5 分钟上手」第 1 步示例正是 `"backend": "rtt"`，照抄的 Linux 用户首次真机运行必崩。
  默认 semihosting 走内联路径不经过该行，故长期未暴露。仓库其余 4 处同类常量
  （openocd_gdb/itm/semihosting/telnet）全部带守卫——属遗漏，非设计选择。修复=搬既有
  惯用法 `... if sys.platform == "win32" else 0`（提出重试循环外，单次计算）。
  回归钉 `test_platform_guards.py` 静态判据：裸用 Windows-only subprocess 常量须与守卫
  同行（`getattr(subprocess, …, 0)` 形态构造性安全豁免；legacy/ 不入扫描）——修前
  红证仅命中 verify.py:134 单点，修后绿；全量 **183 全绿**（skipped=1 仍为 F-026）。
- **F-028 登记（孤儿代码，待拍板，未动刀）**: `verify.py::step_capture_semihosting()`
  全仓零调用（仅命中定义处），其唯一下游为 `OPENOCD_SEMIHOSTING` 常量（verify.py:46），
  该常量唯一使用点即此死函数（:363）——死链完整终止于 `openocd_semihosting.py`
  （544 行，自带 `__main__` 独立 CLI 形态，未入 README 工具表，零测试覆盖）。实际生效的
  semihosting 是 verify.py 内联实现（:1145 注释自述"不走复杂脚本"）；verify.py:16 头图
  仍写 Capture→openocd_semihosting.py，同属陈旧。
- **F-028 处置（同日拍板，整链删除）**: 维护者选定删除方案——`git rm
  openocd_semihosting.py`（544 行）+ 死函数 `step_capture_semihosting()` + 死常量
  `OPENOCD_SEMIHOSTING`，头图第 4 步改写为"verify.py 内置双路: semihosting 内联 |
  rtt"；RTT 段首两处与内联 semihosting 分支内共三处悬空注释同步收口（末处保留
  "曾有其物，git 史可回放"记号）。删除前后全仓 grep 零代码引用；183 全绿不变。
- **F-030 登记（头图陈旧，维护者拍板下轮顺手修）**: verify.py 头图流程第 1/2 步仍写
  Build→keil_build.py / Analyze→keil_analyze.py——Keil 已于 2026-08-28 退役入 legacy
  （:42-45 实证：默认后端 `builder=gcc`，Keil 桥仅显式配置时按需唤起）。修法=两行
  改写为 GCC 默认 + legacy 桥注记，与 :43 口径一致；随下轮（F-029 契约统一或 F-026
  tempfile 化）顺手刷掉。
- **F-030 处置（同轮提前带走）**: 头图 1/2 步已刷——Build→gcc_build.py（默认，
  builder=keil 显式配置时唤起 legacy 桥）；Analyze→gcc 路径直传 build metrics，
  keil 路径走 legacy 知识库（口径对照 step_analyze 实现）。
- **F-033 处置（收口完成）**: 三分支 `git branch -d` 删除（-d 自带"仅认可已合并"
  保险；删除输出留 8afd8dd/9cadade/0104dcb 三 SHA 供 reflog 回放）。
- **F-029 登记（重复度量化，附限定条件）**: 三份 runtime（wb 379 / openocd 354 /
  serial 515 行）共有 22 个同名符号、三份合计 633 行、相对最大单份冗余 406 行
  （≈430-450 区间下沿，判据=同名符号行数并集）。**非纯复制，是同源分叉**：
  `make_result` serial 侧为 `success: bool` 位置参，wb/ocd 为 keyword-only `status: str`；
  `parameter_context` 三处签名各不相同——机械去重必破坏调用方。且
  test_writeback_guards.py:28 以 `RUNTIMES=[wb, ocd, serial]` 参数化把三形态钉进测试，
  合并时测试须同步改。路线：先统一契约，后谈提取公共模块。
  **计划已交**（`docs/superpowers/plans/2026-09-01-f029-runtime-dedup.md`）：
  AST 两两比对实测重定分桶——5 字节同 / 7 仅 docstring 差 / 4 真分叉含同名异物 /
  4 路径策略 / 2 机制分叉；登记期"serial make_result 契约分叉"经实测修正为
  **入参签名分叉、输出本就 status 同族**（可适配器并轨），`make_timing`/
  `parameter_context` 才是同名异物；另撞出 Windows pre-epoch 时间戳 OSError 边界。
  施工按 6 Task TDD 推进，特征钉先行冻结 wire。
- **F-029 处置（2026-09-02 整车完成，6 Task TDD 全绿）**: 新建共享层
  `scripts/runtime_common.py`（295 行 / 25 规范符号，仅 stdlib、不 import 三 runtime 防环；
  与"路径解析"定位的 `wb_common` 互不渗透），三 runtime 以再导出/薄壳维持 `mod.X`
  调用面，17 个工具消费方零迁移。**AST 净账**（docstring 无关判据）：同名同形重复行
  浪费 **195 → 4**（余 4 行为 wb/serial 序列化钩子薄壳，同形系设计使然）、同名异形
  12 → 6 组全部显式留份 + docstring 钉；runtime 本体规模 wb 391→187、ocd 354→158、
  serial 515→404。**三处订正**（对登记期分桶表）: ① `save_workspace_state`/
  `update_state_entry` 非"纯 docstring 差"——**wb==serial 落盘序列化**（绝对路径→
  workspace 相对 POSIX）、ocd 原样存，是真 wire 语义分叉，以 `serialize` hook 注入保
  三家形态；② serial `normalize_path` 非 wb 版超集（相对输入不 resolve），裁决留本地；
  ③ 计划"ocd/serial save_local_config 补守卫"项**撤销**——环境级配置一 skill 一文件、
  整写不读旧档，天然无损坏丢键风险，守卫缺位系正当设计（裁决钉锁形）。
  **留份判定**: `make_result` 双契约（serial `success:bool` 位置参冻结 + 空 details
  省略/原样透传，薄适配器转调规范版，六 serial 工具输出字节兼容）；`resolve_param`
  三家源标签/层级/normalize 锚定/异常策略不可调和，**整组留三份**——F-029 系契约
  统一而非为去重率强并。配套: `tests/test_runtime_contract.py` 23 例特征钉+裁决钉
  先按现实绿再施工（T1 前置），F-023 pid 用例 patch 目标按计划预案改 `runtime_common.os`
  并记因；随实现搬出收口 STATE/PROJECT 死常量与两处 sys 死导入。全量 **215 全绿**
  （skipped=1 仍 F-026 opt-in 活跳）。
- **F-021/F-022/F-023 处置（原子写收口包，TDD 六签先红后绿）**: 三件同族打包。
  F-021=`wb_runtime.save_local_config` 补 F-020 同款损坏拒写守卫（读改写族；
  openocd/serial 侧同名函数为整写语义不在族内，维持不动）；F-022=新增共享工具
  `wb_common.atomic_write_json`（pid tmp + 强制 LF + 自动建父目录），
  `error_db_grow` 两处与 `release.py` 记录写三处裸 `open('w')+json.dump` 全部并入，
  并落静态防回潮钉（两脚本内 open-w 后 3 行内 json.dump 即违例）；
  F-023=三份 runtime `save_json_file` tmp 名改 `<file>.<pid>.tmp` 杜绝双进程互顶
  （按脚本自含惯例保留三份拷贝，契约统一留 F-029）。新增 5 例，
  全量 **188 全绿**（skipped=1 仍 F-026）。
- **F-024 处置（R7 双布局认路，先红后绿）**: release_audit R7 比对路径由硬编码
  `.workbench/*` 改为 `.workbench`→`.embeddedskills` 顺序双认（首中即停，优先序与
  verify.contract_hashes 的 marker 序一致，杜绝"哈希取 A 路、比对找 B 路"假错位）；
  两布局均未命中才 warn 且消息改为"两布局均不可得"。红证=新例
  `test_embeddedskills_layout_contract_matched` 修前 warn 修后 pass；
  篡改/搬移负例 15/15 无波损。
- **F-031 登记（本轮施工）**: Linux 真机路径整体未验证——F-027 修掉的是"已知崩溃点"
  而非完成验证；README 自述"真机构建路径未验证、欢迎报告"，CI（ubuntu）只跑 mock 套件，
  进程终止/信号/创建标志类平台差异仍属盲区。本轮补 `_step_capture_rtt()` 的
  mock-Popen 平台派发单元钉（Linux 模拟必传 creationflags=0——即 P0 崩溃类），
  真机 Linux 冒烟清单仍留社区/后续。
- **F-031 处置（派发钉落地，咬合验证）**: `RttSpawnFlagsPlatformTests` 两例——
  Linux 模拟断言三试全传 0、win32 模拟断言传真实常量（本机无常量则 skip），
  顺带钉住 3 重试骨架与"进程即死必如实 error"。咬合验证：临时回退 F-027 修法
  → 钉转红 → 还原 → 转绿，verify.py 字节回滚（diff 仅测试文件）。与 F-027
  静态钉成对：属性级 + kwargs 级双层防线。
- **F-032 登记+处置（限制声明，含登记语订正）**: `serial_mux.py` PTY 虚拟串口层硬
  依赖 socat——施工时核实比登记更严重：`which("socat")` 检查在 `start_mux()` 最前
  无条件执行，**无 socat 则整个 mux 起不来**（并非登记初稿所写"另两层不受影响"，
  该不实表述已随本条订正）。错误消息与模块头图同步改为实情：PTY 层 Linux/macOS-only、
  Windows 不支持；"与 PTY 解耦（--no-pty）"列为后续增强，未实现前不按部分功能规划。
- **F-026 处置（冒烟 tempfile 化，同轮提前带走）**: 删除硬编码维护者路径占位符
  （历史重写后已死）；改双段——合成全字段清单（texts/patterns+capture_group+
  min-max/xfail+reason 三条目，钉"xfail 提示是唯一合法 warning"）任何机器任何
  检出恒跑；真档冒烟能力保留为 `ETK_SMOKE_EXPECTATIONS` 环境变量 opt-in（本机
  实测指向 adc-oled 真清单通过，2/2 无跳）。全量 **192 全绿**；skipped=1 语义
  变更：不再是占位符死跳，改为 opt-in 主动跳过。
- **F-033 登记（本轮处置）**: handoff 三分支（zcode-20260830 / zcode-r2-20260830 /
  r2-reconcile-20260831）`git branch --merged master` 全部命中——R2/R3 换回流程遗留，
  去留自 R2 挂账至今。本轮 `git branch -d` 收口删除（-d 自带已并入保险）。
- **F-034 登记+处置（README 账目漂移，docs only）**: README「路线图」仍列
  F-021~F-024 为已知遗留，但四者已分别经 `bd37564`（原子写收口包）与 `66ef73f`
  （R7 双布局认路）处置完毕——该节自述"登记在册，不藏"，却把已修项继续登记为未修，
  且未反映新处置的 F-025~F-033，外部审查者会照单去查已不存在的项。
  处置=撤下已收口四项，改列 **F-031**（部分闭合：Linux 真机路径整体未验证——
  F-027 只修了"已知崩溃点"，进程终止/信号/创建标志类平台差异仍属盲区，已补
  mock-Popen 平台派发钉）与 **F-032**（限制声明：serial_mux PTY 层硬依赖 socat、
  Linux/macOS-only，`--no-pty` 解耦未实现前不按部分功能规划）；多 MCU 方向补前置项
  （interface/target cfg 硬编码 `verify.py` 7 / `release.py` 2 / `hardfault.py` 2 处）。
  另处置两处表述：① 特性条原写"170+ 例"——**违反本仓 CONTRIBUTING「例数以实跑为准，
  勿在文档写死数字」**，且与实际（215）的差距随修复持续拉大，改为不写死数字、
  指向实跑命令；②「效果预览」JSON 的 `"toolkit_version": "0.2"` **保留不改并加注**
  ——该段标注"全文真实可回放"，是 0.2 时期真机实录，改写版本号等于篡改可回放记录，
  与 F-003 归因诚实原则相悖；要反映当前版本须真机重跑整段替换（待有板时进行）。
  全量 **215 全绿**（skipped=1 仍 F-026 opt-in 活跳）。

## Unreleased — 2026-09-01（开源准备：社区门面补全 + 历史脱敏重写）

- **社区门面补全**: 新增 `CODE_OF_CONDUCT.md`（Contributor Covenant 2.1 中译）/
  `SECURITY.md`（私下报告渠道 + 响应时限 + 硬件免责）/
  `.github/PULL_REQUEST_TEMPLATE.md`（对齐 CONTRIBUTING 测试纪律）；
  `.gitignore` 补全标准清单（虚拟环境/依赖/日志/DB/系统/IDE）；README 加
  License/Python/Platform 徽章与「贡献」入口。
- **敏感信息扫描建档**: `SENSITIVE_FINDINGS.md`（15 类凭证模式全零）与
  `OPENSOURCE_READY.md`。
- **历史脱敏重写（git filter-repo × 两轮，决策反转）**: 对 0.3 节
  "不重写 git 历史"的反转——公开前洗清个人 Windows 用户名（27 处，全部
  Users 路径形态，定长 lookbehind 零误伤）与工作区盘符路径（三形态统一
  映射 `<工作区根>`）。**坑（登记）**: `--replace-text` 不作用于 commit/tag
  message，首轮漏 1 处，二轮 `--message-callback`/`--tag-callback` 补齐；
  终验（log -p + 全部 %B + tag contents）零残留。**本账目与 docs 中引用的
  重写前短 hash 全部失效**——重写前完整 commit 图封存于
  `../archive/embedded-toolkit-prehistory-20260901.bundle`，clone 该 bundle
  可按旧 hash 回放全部证据链（0.3 节括号内 hash 均指旧图）。
- **守卫判据适配（重写伴随，本次唯一代码改动）**: `test_failure_hints.py`
  静态守卫的断言目标被重写洗成占位符→恒真失效，改通用盘符判据
  `[A-Za-z]:[\\/]{1,2}(Users|claude)` 恢复"防硬编码回潮"原语义。
- **F-025 存量缺陷登记**: `test_cli_exit_codes_and_json` 在 Windows 非 UTF-8
  控制台失败（子进程 GBK 撞 utf-8 解码）；bundle 基线对照复现 → 与本轮操作
  无关，CI（ubuntu）恒绿。（登记原文留档，修复见下条。）
- **F-025 修复（同日，TDD 先红后绿）**: `expectations_lint.main()` 起手强制
  stdout/stderr UTF-8（惯用法对齐 `verify._output`，stderr 一并——人类模式
  错误报告同为中文）；新增回归钉 `test_json_output_utf8_regardless_of_console`
  将子进程环境强制 `PYTHONIOENCODING=gbk` 仍断言 --json 输出为合法 UTF-8 JSON
  ——修前以同款 0xce 崩溃证红、修后证"随脚本不随环境"；全量套件 **182 全绿**
  （skipped=1 为 F-026）。
- **F-026 联动现状**: `test_expectations_lint.py` 真档冒烟路径字面量随重写
  变占位符，本机亦恒跳过（skipped+1）；tempfile 化已无历史包袱，列下轮。
- **F-5 时间线登记**: Events API 显示仓库曾于 2026-08-26 公开一次（转私时点
  不可考），9/1 复转 Public 与脱敏推送最坏重叠约 20 分钟——低危残留仅入账，
  不向 GitHub support 提 purge（推理见 SENSITIVE_FINDINGS F-5）。
- **v0.3 Release 追加账本说明节**: 维护者 08-31 手写正文保留原文（含已被
  反转的"历史不重写"策略句，不删），文末拼接追加节声明反转、旧 hash 回放
  指引与已知事项索引；description + 10 topics 经 gh 落地。

## 0.3 — 2026-08-31（开源门面，master）

- **machine.json 出库+回退链**: 新克隆无 machine.json 时 `load_machine` 回退
  入库模板 `machine.example.json` 并一次性警告（测试/离线工具直接可跑；占位
  路径被真机用到以自解释 FileNotFoundError 报错，F-011 显式原则）；gcc_build
  局部副本改委托单一实现；machine.json 转本机维护不再入库（1605e92 *(legacy, 9-01 历史重写后失效)*、4e953c4 *(legacy, 9-01 历史重写后失效)*、
  6c32584 *(legacy, 9-01 历史重写后失效)*）。
- **个人路径中性化**: 历史文档 11 处 `盘符:<sep>Users<sep><用户名>` 形态清洗为
  `%USERPROFILE%`/`<用户名>` 写法；不重写 git 历史（约 30 个 git show 证据链
  与 v0.2 tag 指向依赖现有 commit 图，理由见 commit body）（399657b *(legacy, 9-01 历史重写后失效)*）。
- **提示去硬编码**: verify 失败现场 agent_hint 随 TOOLKIT_ROOT 推导、gen_periph
  生成物注释改仓相对命令，含 4 例回归与源码静态守卫（23d288f *(legacy, 9-01 历史重写后失效)*）。
- **门面套**: LICENSE(MIT) / requirements.txt(仅串口族 pyserial) /
  GitHub Actions CI(ubuntu × py3.10/3.12，刻意不建 machine.json=陌生人路径
  金丝雀) / CONTRIBUTING + ISSUE_TEMPLATE / README 全文重写。
- Python 下限如实定 **3.10**（verify/hardfault/feedback_db 等使用 PEP 604
  联合类型且无 future import）。套件随门面工作增长，例数以实跑为准。

## 0.2 — 2026-08-30（代管 R2，分支 handoff/zcode-r2-20260830）

- **F-018**（原报告编号 F-015，换回对账重排，见
  `docs/handoff/2026-08-31-r2-reconcile-notes.md`）发布记录绑定契约哈希: verify 输出 `contract_hashes`
  （config/expectations 字节级 sha256），release 写入发布记录，
  release_audit 新增 **R7**（对照 `git show <git_head>:` 重算比对，
  错位=fail，R7 之前旧记录=warn）——关闭"G1 期间改契约再还原"的取证盲区
  （34a96e5 *(legacy, 9-01 历史重写后失效)*）。
- **F-019/F-020**（原报告编号 F-016/F-017，换回对账重排）写回型工具损坏清空家族修复（三份 runtime 拷贝同修）:
  `save_project_config` 损坏**拒绝写回**；`update_state_entry` /
  serial_mux 读改写损坏**隔离 .corrupt 后重建**；`save_json_file` 改
  **原子写**（.tmp + os.replace，杜绝并发撕裂读）；error_db_grow 知识库
  损坏明确拒绝写入；gcc_build config 写回抽 `merge_gcc_config`
  （351e021 *(legacy, 9-01 历史重写后失效)*）。
- 新工具 **expectations_lint.py**（D 项）: verify.load_expectations 规则
  离线化 E1~E9，含 verify 不查的 E9 `min>max` 结构矛盾；两现役工程真档
  冒烟 CLEAN（10507bd *(legacy, 9-01 历史重写后失效)*）。
- **C 项** 零覆盖模块补测 21 例: phase_minus_one / rm_lookup /
  token_stats / svd_to_json（cc54e45 *(legacy, 9-01 历史重写后失效)*）。
- 文档对齐: 本 CHANGELOG 新建；AGENTS.md / HANDOFF-AGENT.md 过期计数
  （47 测试/28 脚本）改为动态表述；HANDOFF-AGENT.md §2 补 #10/#11
  防重报条目。

### 换回对账增补（主控，2026-08-31）

- **外部核查**: fresh-check 无上下文对抗审计判"通过但有保留"（C0/H1/M1/L2，
  落账 fc_20260831_122115+0800）；修复与回归独立复现成立，纪律无违例。
- **High-1 处置**: R2 分支起点偏移确认（父链起点 9997ac2 *(legacy, 9-01 历史重写后失效)* ≠ 宣告基线链）→
  编号重排 F-018/019/020（原编号与 1819e18 *(legacy, 9-01 历史重写后失效)* 冲突）、findings-r2 归因更正、
  §2 勿重做清单合并为 13 行、新工具 hash 重放对照，详见
  `docs/handoff/2026-08-31-r2-reconcile-notes.md`。
- **遗留登记**: F-021 save_local_config 同族漏网 / F-022 三处非原子写 /
  F-023 固定 .tmp 并发尾洞 / F-024 R7 路径盲区（对账记录 §3，第三轮排期）。
- **换回协议升级**: 第 3 步纳入 expectations_lint 两工程秒检（采纳 R2 §六-3
  建议）；§5 上岗规矩新增"先核分支起点"（R2 教训回写）。
- 合入后套件基线 **172**（155∪106，master 净增 17 零丢失）；未跟踪
  .mcp.json（用户确认非本人添加）移出至 archive/mcp-from-toolkit-20260831/。

## 样例工厂（WB-20260919-04，2026-09-19，分支 wb/f103-sample-factory-20260919，已合入 2026-09-20 合并链）

- **T1/T2/T3 三层 40 个 F103 外设样例**（简报 WB-20260919-04）：
  T1 = gen_periph 生成 18（usart×3/pwm×3/timer-int×3/adc×2/i2c×2/spi×2/
  gpio/systick + spi3 适配体）；T2 = 手写寄存器级 17（dma1/exti/iwdg/wwdg/
  crc/dac/can/rtc/afio/nvic/pwr-bkp/flash/tim1/tim8/tim5/tim6-7/tim9-14）；
  T3 = 参考型 5（adc3/gpiod-g/usb/sdio/fsmc，`available_on_c8=false`；
  **dbg 不做已声明** — ref.json 无 DBGMCU 条目无数据可锚定）。全部
  `make all` rc=0 且 ELF+HEX 产出；每样例 README 带三行硬性
  （用途/生成方式/**硬件验收: 未做（编译级样例）**）。
- **工厂巡检测试** `tests/test_sample_factory.py`：每样例一用例
  （`make all` → rc=0 + ELF+HEX），MOCK 哨兵样例追加 `make test`
  （host gcc `-DF103_MOCK_REGS -DF103_SAMPLE_HOST_TEST`，寄存器写序列
  与纯逻辑换算断言，全过 exit 0）——7 个 mock（iwdg/wwdg/crc/dac/can/
  tim5/tim6-7）。工具解析链收口 machine.json→PATH；全量 953 绿
  （906+47, skipped=6 不变）。
- **共享件** `examples/f103-common/`：f103_regs.h（裸偏移寄存器层，
  逐项锚定 ref.json + gen_periph error_chain 契约垫片 + host mock
  重定向口）/ startup.c（向量表槽位逐项注明 ref 来源，data/bss 最小桩）/
  link.ld（母本 sim-demo，映像 C8T6 64K/20K）。
- **GAPREPORT**（`docs/specs/2026-09-19-sample-factory-status.md`）：
  生成器缺口 GAP-G-1（SPI3 不支持）/G-2（timer-int 100ms ARR 溢出）/
  G-3（systick 参数口径）/G-4（adc 必填 pin、doc 错误路径 rc=0）；
  ref.json 数据问题 GAP-D-1~D-5（TIM9/12/13/14 bus 字段与 RCC 使能位
  矛盾、BKP 基址口径、NVIC 仅 ISER、IRQ 表缺口、魔数/编码表未登记）；
  scripts 疑似缺陷 GAP-S-1（spi write_burst 不排空 RX）/GAP-S-2
  （I2C 片段 error_chain 契约不发射定义）。缺口一律只列不改。

## 样例工厂 mock 二期（WB-20260920-02，2026-09-20，分支 wb/f103-mock-round2-20260920，已合入 2026-09-20 合并链）

- **既有 7 个 MOCK 样例断言加深**（R1，简报 WB-20260920-02，R1→R2→R3
  分层）：crc/can/dac/iwdg/tim5/tim6-7/wwdg 各补至 ≥5 断言组（边界值 +
  已知答案向量 + 非法输入防御），期望值全部为独立手算常数附推导注释
  （CRC 已知答案按 ST 固定语义 poly=0x04C11DB7/初值 0xFFFFFFFF/MSB
  -first 独立演算——简报示例数字 0xCBF43926 属反射族 zlib 算法不同族
  不采）。can 补 125k/250k/500k/1M 四速率（同 18-TQ 位时序家族 BRP=
  15/7/3/1）+ INAK 握手序列；can 位时序函数补位域宽度/零时钟防御，
  dac 补 12 位满档 clamp，iwdg/tim5/tim6-7/wwdg 补各自域宽与除零
  哨兵——合法输入行为逐位不变，target 初始化序列一字未动。
- **新增 7 个 MOCK 样例**（R2，判据=断言验证可手算数值/位型）：
  dma1（CCR 位型 0x4A91/计数地址/完成握手/超时防御）、tim1（分频与
  死区 DTG 换算已知答案+序列位型）、tim9-14（双实例位型/分频）、
  rtc（备份域链/BDCR 0x8203/1Hz 预分频/日历进位）、nvic（IRQ 槽位
  算术/优先级字节编码/ISER-ICER 留痕）、afio（EXTICR 路由编码/
  重映射值/掩码清洗）、exti（线选择/触发沿配置值/清挂起语义）。
  f103_regs.h mock 重定向口扩至 23 外设（新增 PWR/RTC/DMA1/TIM1/
  TIM9/TIM10/NVIC/AFIO/EXTI）。
- **T1 gen 系样例显式跳过**（R3）：样例侧无可测的自身纯逻辑——
  断言生成体内的常数属测生成器输出（scripts 测试域），不硬凑。
- **巡检与全量**：工厂巡检 47→54 全绿（40 样例 + 14 mock 子用例）；
  全量 960 绿（953+7, skipped=6 不变，Git Bash 口径）。逐样例
  n→m 断言组对照与手算推导存疑点见收工报告与状态文档二期表。

## 0.1.x — 2026-08-30（代管 R1，分支 handoff/zcode-20260830）

## Unreleased — 2026-09-19（F-170 提前行权：OpenOCD cfg 参数化收口，WB-20260919-06，分支 wb/f170-openocd-cfg-param-20260919，已合入 2026-09-20 合并链）

> 状态更正（登记用）: F-170 原文唤起条件 = "接入第二 **ARM** 板型（F4/F0
> 等）或 F-031 Linux 真机窗口"——ESP32/S3 走 esptool 不算触发。本单系
> **提前行权**（消化临期外派额度 + 次日真机回归窗口兜底），**合入门禁 =
> 维护者真机全链回归**，不是"条件已满足"。

- **F-170 提前行权（refactor+test，先钉后拆按 F-091 方法模板）**:
  7 处硬编码 cfg 对（F-108/M-3 "6 脚本各一对" 取证口径 + 2026-09-19
  行号复核）收敛到 `runtime_common.resolve_openocd_cfg` 单一事实源:
  capture_rtt:94 / capture_semihosting:41-2 / hardfault:83-4 /
  openocd_runtime.swd_probe:175-2 与 _RESET_CFG_DEFAULT(:513, 删除) /
  physical_gate:109-10 / verify:241-2。**默认行为逐字节不变**——钉 commit
  先以 mock argv 捕获证明七点产出同一 cfg 对（跨点身份总钉），拆后原样
  保持绿；`test_verify_esp_dispatch.py:75` 既有身份钉未触碰、并行有效。
- **契约变更段（WB-20260919-06）**:
  - 新键 `interface_cfg` / `target_cfg`：可选、字符串、**透传拼接不解释
    内容**（OpenOCD 自己报错）。生效位置 = 工程 `.workbench/config.json`
    的 **openocd 段**（对齐 openocd_runtime:207-225 既有 board/interface
    消费先例，不另起炉灶）与工具库 `config/openocd.json`（本单已写入
    同值两键作显式默认锚）。
  - 优先级：显式参数(CLI/调用方) > 工程配置 > 工具库配置 > 内置默认
    （=原硬编码两串）；逐键独立解析。
  - 报错语义（F-103）：任一层提供的值非字符串/空白串/含换行 → 抛
    `OpenocdCfgError` 显式报错，**不静默回落默认**；各调用点经既有错误
    通道落账（step_flash→flash_failed / capture_rtt→capture_failed /
    semihosting→capture_failed / physical_gate→probe_error / swd_probe→
    (False, 报文) / hardfault CLI→stderr+exit 1 / reset_target→error
    dict），管线退出码非零。
  - 零改动兼容：不配置任何新键 = 行为与收口前逐字节一致（旧 config/
    旧工程零迁移）；`workspace=None` 调用（swd_probe/reset_target）跳过
    工程层，只吃工具库+默认两层；`project_config` 注入形态 = openocd
    段 dict（与 load_skill_section 返回一致）。
  - 与 `resolve_openocd_params` 分界：后者服务 openocd run/gdb/telnet
    三个 CLI 的 board/interface/target 链（cli>工程>state），本函数服务
    其余 7 处组装点；新键名有意错开既有 interface/target 键防语义互串。
- **放置论证（简报二选一）**: 解析器落 `runtime_common` 而非新建
  `scripts/openocd_cfg.py`——消费方横跨 openocd 家族（swd_probe/
  reset_target）与 verify/capture/physical_gate 编排侧，跨族共享逻辑正是
  本模块职责；且 Layer 1（openocd_runtime）可合法消费而无需改动
  test_layering_gates 层表；工具库 cfg 路径经 `__file__` 推导（与
  openocd_runtime.default_config_path 同款），不引 wb_common（互不渗透
  边界保持）。
- **测试**: `tests/test_openocd_cfg_param.py` 22 例（7 点默认 argv 身份钉
  + 跨点身份总钉 + reset 显式 cfg 旁路钉 + 解析器四层优先级/逐键独立/
  workspace=None 跳层/F-103 报错钉 ×10 + 7 点收敛钉[mock 包裹记录调用
  ≥1 且 argv 逐字节不变] + _RESET_CFG_DEFAULT 删除钉）。全量
  **928 = 906+22, skipped=6**；commit 三笔（钉 0f32d7b / 拆 58f184d /
  docs 本笔），主题带 WB-20260919-06，未 push。
## Unreleased — 2026-09-20（gen_periph `--pclk1/--pclk2` 时钟树参数化：F-110 下半场，WB-20260920-01，分支 wb/f-pclk-param-20260920，已合入 2026-09-20 合并链（CI 语法修复 14cfe69）

- **F-110 下半场（feature+test，先金矩阵后拆，外派 Executor 亲执行）**:
  F-110 已让时钟派生脱离 72MHz 字面量，但锁死"标准分频假设"
  （APB2=hclk / APB1=hclk//2 / TIM×2=hclk）。本单新增 `--pclk1/--pclk2`
  （整数 MHz，可选），**逐键独立**覆盖 APB1/APB2 派生——真实板任意
  PPRE1/PPRE2 从此可表达（如 HCLK=72+PPRE1=4 → PCLK1=18、TIM2 内核 36）。
  六族计算链全部切到新派生值：usart BRR（USART1=pclk2/USART2,3=pclk1）、
  i2c CR2.FREQ+CCR+TRISE、adc ADCPRE 自动选档、pwm/timer-int PSC/ARR
  （tim 内核派生链：显式 `--tim-clk` > pclk1 按 §7.3.7 派生 > hclk 现状）、
  spi 总线频率注；**systick 内核时钟与 pclk 无关**（签名不含 pclk、CLI
  接受但忽略——免疫钉固化）。gpio/doc 不涉时钟零改动。
  **默认逐字节不变（第一契约）**: 基线 capture-once 金矩阵
  （`tests/fixtures/pclk_golden.json`，9 组代表参数 × {缺省/--hclk 8/
  --hclk 72 显式} = 27 条）在拆分后逐条复现；`test_gen_hclk_param.py`
  23 例零修改全绿。
- **契约变更段（WB-20260920-01）**:
  - 新 CLI：`--pclk1`（有效 1~36 且 ≤hclk）/ `--pclk2`（有效 1~72 且
    ≤hclk），整数 MHz；未传键维持 F-110 推导（逐键独立，不要求成对）。
  - 域出处：PCLK1 上限 36 = APB1 总线顶速（RM0008/F103 数据手册"外设
    时钟"表；ref.json 未登记——GAP-D-4 纪律，架构常量+行内出处，不入
    ref.json）。
  - 报错语义（F-103）：越界/`>hclk`/非整数（含 bool）→ 库级
    `_pclk_error` 返回 ERROR + CLI `_emit` exit 1（argparse type=int 层
    拒非整数 rc=2），**禁止静默回落默认**。
  - 定时器内核前提（不许静默）：显式 `--pclk1` 无法得知分频器原值——
    `pclk1==hclk//2` → 标准 PPRE1=2、×2 抵消（内核=hclk，F-110 现状）；
    `pclk1==hclk` → PPRE1=1、×2 **不**适用（内核=pclk1；§7.3.7 原文
    锚定，简报速记式的物理边界补全）；其余 → PPRE1∈{4,8,16}、内核
    =pclk1×2。三情形随生成物头注如实回显（hclk=72 显式 pclk 也注入）。
  - TIM1（APB2）定时器内核维持 hclk 推导——pclk2×2 耦合未建模
    （GAP-P-1，见下）；systick 不受 pclk 影响。
  - 零改动兼容：不传 pclk = 输出与基线逐字节一致；`spi_write_burst`
    函数体一字未动（H-3 另有工单）。
- **P1（09-19 审查 L-5）顺路修**：简报规则"仅当既有测试未钉住病态时"——
  grep 取证既有测试仅钉 i2c 400k 的默认 72 输出（CCR=0x01E@36MHz），
  病态低频无钉 → 修：`gen_i2c` pclk1<2（CR2.FREQ 违反 RM0008 §27.5.2
  下限 2）或 CCR<4（旧版 `max(4,...)` 静默顶到 4，实际 SCL≈83kHz 却自称
  400kHz）→ 显式 ERROR exit 1；pclk1=2 @100k（CCR=10）等合法低频配置
  不受影响（钉 `L5I2cClampErrorTests` 3 例）。
- **测试**: `tests/test_gen_pclk_param.py` 26 例（金矩阵默认兼容 3 +
  派生函数 2 + 六族手算实样 8 + 优先级 2 + 域边界 5 + 前提注记 3 +
  L-5 3）；手算期望值独立演算（RM0008 公式→代码表达式→手算常数，
  禁止生成器输出回填）。全量 **932 = 906+26, skipped=6**；
  commit 三笔（钉 53ec576 / 拆 a24bf71 / docs 本笔），未 push。
- **新发现缺口（只列不改，移交维护者工单批次）**:
  - GAP-P-1 (Low): TIM1 (APB2) 定时器内核与 pclk2 的 ×2 耦合未建模
    （显式 pclk2≠hclk 时 TIM1 仍按 hclk 推导）；现行生成器 TIM1 场景
    均可经 `--tim-clk` 显式表达，实害受限。
  - GAP-P-2 (Low): `--pclk1` 为整数 MHz，PPRE1=2 且 hclk 奇数时真实
    PCLK1 为 x.5MHz（如 hclk=9→4.5），整数入参只能取 floor 4 —— 与
    F-111/H-1 的"floor 如实显示"精神一致（注记回显整数前提），但
    "小数 MHz 入参" 是否开放留维护者拍板。
  - GAP-P-3 (Note): SPI `--baud-div` 非法值静默回落 /16（09-19 审查

## Unreleased — 2026-09-20（F-178 修复波：数据信任包 + Agent 正门修补，WB-20260920-04，分支 wb/f178-fixwave-20260920，已合入（ff 至 ae57c84 + CI 平台补钉 5e3ab9a，2026-09-21）

> 来源：WB-20260919-05 全仓对抗审查次日排产 ①~④+M-10 —— 三笔"数据损坏/假失败"
> High + 一行解锁 ESP 发版面的证据分级 + 一笔备份原子性 Medium。全部 host 可验，
> **未触硬件**（无 openocd / 无 verify 真机链 / 无串口）。基线 14cfe69。

- **F-178 (fix, verify) H-4 证据分级表补 `uart` 键 — ESP32 真机链 G2 发版门最后一公里**:
  根因：F-174 三后端合入时 `esp_runtime.py` 已产出 `"method": "uart"`，但
  `verify._METHOD_EVIDENCE` 未同步该键 → ESP32 真机全绿 run 的 `_evidence_level`
  恒落 `static`。发布路径二选一：G2 拒收（ESP 工程发不了版）或
  `--allow-non-hardware-evidence` 强行放行（发布记录落
  `evidence: static + evidence_waiver: true`，事后审计 R8 恒非 clean，证据等级
  语义失真）。属 fail-closed 方向（非假 PASS）但破坏证据分级契约。
  处置：补 `"uart": EVIDENCE_REAL` 一行（与 rtt/semihosting 同档真机后端），
  `EVIDENCE_REAL` 行注释同步为 rtt/semihosting/uart。
- **F-178 (fix, mcp_server) H-1 boolean 参数把裸 Python bool 塞进 argv**:
  根因：`_validate_param` 末行 `return [flag, value] if flag and value != ""` 对
  `False` 也成立（`False != ""` 恒真）→ argv 落进裸 bool。两层病：① Windows 上
  `subprocess.list2cmdline` 对非 str 抛
  `TypeError: expected str, bytes or os.PathLike object, not bool` —— 进程未起且
  异常不被 `run_planned_call` 的信封捕获（违反该文件"统一信封"设计）；
  ② 即便子进程起得来，argparse 的 `store_true` 收到值报
  `unrecognized arguments: False`。结果 run_verify 的 no_flash/require_tgl 100% 不可用。
  处置：boolean 分支改 `return [flag] if value else []`（只发旗标本身）。
  实测（修后全链 argv）：`no_flash=True` → `['--json','--project',<ws>,'--no-flash']`
  （旗标恰一次、argv 全 str、`list2cmdline` 通过）；`no_flash=False` → 旗标不出现。
  第二层病反证：`verify.py --no-flash False --json` → rc=2
  `error: unrecognized arguments: False`（纯 argparse 层，解析即退出）。
- **F-178 (fix, cube_usercode) H-2 restore 把用户 C 代码原文拼进 re.sub 模板**:
  根因：`replacement = rf'\1\n{code}\3'` 把旧文件源码**原文**当 replacement 模板
  二次解释。实测三种后果：`printf("hi\r\n")` 恢复后 `\r\n` 变真实 CR/LF（C 字符串
  字面量被拆断，编译必炸）／`'\0'` 变真实 NUL 字节写进源文件／正文含 `\d` 直接抛
  `re.PatternError: bad escape \d` 使 restore 崩溃。且逐文件即时写 → 前面文件已写坏
  而末尾照报 `[OK] 恢复完成`。
  处置：① replacement 改 **lambda 拼接**（`m.group(1) + "\n" + code + m.group(3)`），
  原文逐字节通行；② **事务化** —— 全部文件先在内存组装，再经新落盘原语
  `_commit_restore_plan` 两段落盘：先给每个目标写同目录 `.restore.tmp`（此段失败则
  原文件零改动），再逐个 `os.replace` 原子替换并留 `.bak` 作回滚源（此段失败用 `.bak`
  还原已替换者）。失败一律 rc≠0 且 stderr 明示"原文件保持不动"。
- **F-178 (fix, cube_usercode) M-10 backup 先 rmtree 旧备份再复制 → 原子交换**:
  根因：`.cube_backup/` 是 CubeMX 覆盖前用户代码的唯一保全副本，旧实现"先删后拷"
  非原子 —— 复制中途失败（Windows 上工程文件被编辑器/Keil 占用是常态）即旧备份已灭、
  新备份不全，而用户正处在"马上要跑 CubeMX"的最危险时点。
  处置：先写 `.cube_backup.staging/`，全部复制成功后再整目录交换（旧备份先让位到
  `.cube_backup.old`，交换失败可原位挪回）；失败 rc=1 且明示"旧备份保持不动"。
- **F-178 (fix, gen_periph) H-3 `spiN_write_burst` 逐字节排空读**:
  根因：RM0008 §25.3.5 SPI 接收是**单缓冲** —— 读 DR 才清 RXNE；RXNE 未清时下一
  字节到达只置 OVR 并把该字节丢弃。只写不读的 burst 收尾滞留最后一个陈旧字节且
  OVR=1，随后同片段生成的 `spiN_transfer`（wait-RXNE 立即通过）返回 burst 残留字节，
  本次真收到的字节被 OVR 丢弃且无人清理、永不自愈 —— "发命令再收数据"的传感器读写
  序列全体错位；AI 消费方照注释粘贴即编译通过、真机数据错位。
  处置：burst 每写一字节后 `while (!(SPIx->SR & (1<<0)));` 等 RXNE 再
  `(void)SPIx->DR;` 读回排空（TXE 等待行补注释）。
  **`spiN_transfer` 一字未动**（特征文本逐字节钉在 `test_gen_spi_burst.py`）。
  样例随动：`examples/f103-spi1|2|3` 重生成 —— diff 只落在 burst 函数体与声明行
  （`spiN_transfer`、init 体、其余行逐字节不变）；`f103-spi3`（GAP-G-1 手工适配体）
  按归一化同形比对。
- **F-178 P1 顺路清两笔 09-19 审查遗留（T1~T4 全绿后按简报 §2 P1 执行）**:
  - **M-11 (gen_periph) `--type doc` 错误路径 rc=0**：F-086/F-103 的 ERROR→exit 1
    纪律在本生成器曾是唯一漏网（旧版 `print(gen_doc(...))` 直出，stdout 打
    `Error: NOPE0 not found ...` 而 rc=0）。处置：main() 的 doc 分支对 `gen_doc`
    返回值判 `startswith("Error:")` → 打 stderr 并 `sys.exit(1)`。
    **不改 `gen_doc` 的返回格式** —— `test_gen_periph.py:497` 已钉其原文。
    钉：`--periph NOPE0` → `SystemExit(1)`。
  - **L-6 (cube_usercode) 两项**（前提已 grep 取证：既有测试**未**钉住病态行为，
    故按简报"可修"）：
    ① `_extract_loop_code` 逐字符裸数 `{`/`}`，被 `printf("}")`、`'{'`、含括号
       注释欺骗 → while(1) 体被提前截断、用户代码静默丢尾。处置：新增
       `_iter_code_chars` 扫描器（跳过 C 字符串/字符字面量与行/块注释，含反斜杠
       转义），只在**代码态**计花括号；花括号未闭合时保持旧行为。钉 4 例
       （字符串/字符/注释/转义引号）。
    ② 旧 main.c 有 USER CODE 块而新文件无标记时，旧版 `pass  # fall through to
       conflict` 注释说要落 conflict 却从不记录 → 该文件既不进 restored 也不进
       conflicts，三计数全部蒸发，用户只看到 "[OK] 恢复完成" 便以为没丢代码。
       处置：如实 append 进 conflicts 并 continue（新文件零改动）。钉 1 例。
- **契约变更段（WB-20260920-04）**:
  - **backup/restore 事务语义**：`cube_usercode` 的 `--backup` / `--restore` 现为
    "全有或全无" —— 任何一步失败不改变既有文件内容（restore 保留 `*.bak` 回滚源 +
    `*.restore.tmp` 暂存名；backup 保留 `.cube_backup.staging/`、`.cube_backup.old/`
    中间名）。失败时 rc≠0 且 stderr 含"原文件保持不动"/"旧备份保持不动"。
  - **burst 生成语义**：`gen_periph --type spi` 产出的 `spiN_write_burst` 逐字节
    排空 RX（默认输出随之变更，见下条重基线）；`spiN_transfer` 契约不变。
  - **MCP boolean argv 契约**：boolean 型参数只产出旗标本身（True 出现恰一次，
    False 不出现），argv 中不得出现非 str 元素。
  - **`--type doc` 退出码契约**：外设不存在 → rc=1 且消息走 stderr（此前 rc=0）；
    成功路径 exit 0 与 `gen_doc` 返回原文均不变。
  - **`--restore` 冲突上报契约**：无法定位注入口的文件一律进 conflicts 清单
    （此前 main.c 该类静默蒸发）。
- **金矩阵重基线（WB-20260920-01 第一契约的必然随动，**经维护者裁决授权**）**:
  H-3 按设计改动默认生成输出，`tests/fixtures/pclk_golden.json`（WB-20260920-01
  capture-once 金矩阵，27 条）中**恰 3 条 spi 条目**分歧，逐行 diff 只落在 burst 段
  （3 行新增 + 1 行注释），其余 24 条与 `argv`/顶层结构逐字节不变。该 fixture 与
  `test_gen_pclk_param.py` **不在本单 §1 白名单内**（简报 §2 T4 要求修 burst、
  §3③ 要求全量绿，二者与 §1 白名单互斥 —— 已报维护者裁决并获授权），故只重基线这
  3 条并加 `_meta._rebased` 记账；原 `_meta.baseline`（c0df0c6）保留不改供追溯。
- **测试**: 新增 29 例 —— `tests/test_cube_usercode.py`（新建 11 例：纯载荷自证 +
  `\r\n` 字面量保真 + `'\0'` 不落真实 NUL + `\d` 不崩 + 中途落盘失败原文件零改动且
  rc≠0 + 复制失败旧备份仍可读 + L-6 花括号欺骗 4 例 + L-6 冲突上报 1 例）、
  `tests/test_gen_spi_burst.py`（新建 12 例：burst 含 `->DR` 排空读/位置在 for 内/
  须先 wait RXNE + `spiN_transfer` 特征文本逐字节钉 + 三个样例 burst 同源与工厂巡检
  范围）、`tests/test_verify_evidence.py` 补 uart 1 例、`tests/test_mcp_server.py` 补
  `BooleanFlagArgvTests` 4 例、`tests/test_gen_periph.py` 补 M-11 1 例。
  全量 **1037 = 1008 + 29 绿 (skipped=6)**；样例工厂巡检 **54/54 绿**（重生成样例
  经 arm-gcc 真编译）；`ruff check` 9 个改动文件零告。
- **诚实注记**: H-3 的修复依据是 **RM0008 §25.3.5 语义推导 + 生成物静态确认**，
  **未真机复现**（简报禁线上板）；寄存器级行为由样例工程 `make all` 编译级巡检
  与下游工程背书。H-2/M-10/L-6 为 host 层文件保全与文本解析，同理未触硬件。
- **白名单偏离声明（诚实披露，共 2 处）**: ① `tests/fixtures/pclk_golden.json`
  （金矩阵重基线，见上，已获授权）；② `tests/test_gen_periph.py`（P1 的 M-11 钉，
  简报 §2 P1 指派 M-11 但 §1 未列该测试文件）。两处均属"§2 任务指派 vs §1 文件
  白名单"的内部张力，逐条理由与授权记录见 WB-20260920-04 报告 §九。
- **新发现缺口（只列不改，移交维护者工单批次）**:
  - **GAP-F-1 (High)**：`mcp_server._validate_param` 的**整数**参数与 H-1 同源 ——
    `return [flag, value]` 把裸 Python int 塞进 argv，实测 `subprocess.list2cmdline`
    抛 `TypeError: expected str, bytes or os.PathLike object, not int`（异常同样不被
    信封捕获）。影响面：`run_verify.timeout` + `gen_peripheral` 的
    `ch/freq/duty/baud/speed`，共 6 个参数，一旦显式传入即 100% 不可用。
    **H-1 的 boolean 修法不覆盖本项**；本单白名单限"boolean 分支"，未越界修改。
  - **GAP-F-2 (Medium，CI 盲区)**：仓内**无 py3.10 语法地板守卫**。CI 有 3.10 job
    (`ci.yml:14`)，本机 3.14 全绿掩盖；且 `ast.parse(src, feature_version=(3,10))`
    **不是有效判据** —— 实测 PEP701 探针 `f"{d["k"]}"`（3.12+ 合法 / 3.10 语法错误）
    在该参数下不报错（14cfe69 的教训无钉承接）。建议落钉：tokenize 抓
    `FSTRING_START..FSTRING_END` 原文切片，按花括号深度检查表达式区内是否出现
    **与定界符同类**的引号 / 反斜杠 / 跨行（注意：表达式内出现**异类**引号如
    `f"{d['k']}"` 在 3.6+ 完全合法，不可误杀）。本单已写一次性自证脚本核过 9 个
    改动文件 322 个 f-string 零违规，但 tests/ 白名单外故未入库。
- **commit 台账（分支 wb/f178-fixwave-20260920，未 push）**: 钉 `468ed8c`（红钉 17 例
  全红）/ 修 `2fac244`（T1~T4 + P1 转绿，含金矩阵随动）/ docs 本笔。

- **F-179（data+test，WB-20260920-05）ref.json 数据面收口三件套：bus 反转修正 / `_relationships` IRQ 补登 / 架构常量新档（GAP-D-5 + GAP-D-3 + GAP-D-4）**:
  基线 master `5e3ab9a`（WB-20260920-04 合入后），全量 **1037 绿 (skipped=6)**。
  - **GAP-D-5 数据 bug（双向反转，非单点）**：`peripherals.TIM9.bus` 记 `APB1` 而
    `RCC.APB2ENR` bit19=`TIM9EN`；`TIM12/13/14.bus` 记 `APB2` 而 `APB1ENR`
    bits 6/7/8 = `TIM12/13/14EN`。修正**一律以 ref.json 自身的 RCC 位名归属为准**
    （未动 RCC 数据）。三源互证：工厂状态文档 GAP-D-5 / ref.json RCC 位导出 /
    本单新钉红摘录。
  - **类级防线（防类不防点）**：新建 `tests/test_ref_bus_crosscheck.py` —— 从 ref.json
    自身的 `APB1ENR/APB2ENR/AHBENR` 位名反推「外设→总线」期望集（`IOPxEN`→`GPIOx`
    规则），实测覆盖 46 个外设、RCC 位名零自相矛盾，逐条断言 `bus` 字段；
    外加 IRQ 号在**非共享名**场景的唯一性（共享向量名如实豁免）。修前 **4 红**
    （TIM9/TIM12/TIM13/TIM14），修后 **3/3 绿** —— 下一个同类录入矛盾必被咬。
  - **样例侧注释随动（仅注释）**：`examples/f103-tim9-14/main.c`、`README.md` 的
    GAP-D-5 注记改为"已修正 @F-179 + 类级防线指向"，`git diff -U0` 自证只有注释行。
    `examples/f103-common/f103_regs.h` **零改动**（现场 grep 无 GAP-D-5 命中，前提不成立）。
  - **GAP-D-3 `_relationships` 补 9 条 IRQ**：`_relationships` 条目 13 → 22（带 irq 的
    12 → 21；DMA1 无中断）。新增 RTC=3 / EXTI0=6 / TIM1_BRK_TIM9=24 /
    TIM8_BRK_TIM12=43 / TIM8_UP_TIM13=44 / TIM8_TRG_COM_TIM14=45 / TIM5=50 /
    TIM6=54 / TIM7=55。值与名逐条锚 **`CMSIS:stm32f103xg.h` 的 `IRQn_Type` 枚举**
    （行号内联在 `desc`），**共享向量名如实登记、不拆假名**；写入脚本对每条断言
    `peripherals.<P>.interrupts` 存在同值条目（ref.json 自身即第二源），9 条全过。
    消费面回归：`test_kb_hygiene` + `test_zero_coverage_pure` + `test_gen_periph`
    + `test_gen_syntax_smoke` → **94 例 OK**；**无既有测试把"未登记"钉成期望**。
  - **GAP-D-4 架构常量入册（新文件）**：`data/stm32f103-arch-facts.json` —— IWDG KR
    三键(0x5555/0xAAAA/0xCCCC) + LSI 40kHz、FLASH KEYR 双魔数、CRC
    poly/初值/无输出异或、`RCC.CFGR` PLLMUL **15 行编码表（0111→×9）**与 USBPRE 位、
    SDIO PWRCTRL 位域、DBGMCU CR 位表（**48 条带 source 的入册项**）。**每条带
    source，三型取值**（`RM0008:§节号` / `CMSIS:文件:行` / `arch-constant:依据句`）；
    **无本地出处的项宁缺毋滥未入册**（引脚映射全集 / FSMC BCR·BTR 位名 /
    USBPRE·SDIO 值语义 / DBG_CAN2_STOP 位号），清单见 WB-20260920-05 报告 §8。
    载入钉 `tests/test_ref_arch_facts.py`（**7 例**）：结构 + 出处纪律（每条属三型之一、
    总数 ≥30）+ PLLMUL `multiplier == code+2` 家族不变量 + **CRC 防循环自证**（用文件里的
    poly/init 跑测试内**独立实现**的位模 2 除模型，重现 WB-20260920-02 的**独立演算**
    常数 `0x00000000` / `0xA695C4AA` / `0x376454AF`）。
  - **dbg 样例补做（解锁项）**：新建 `examples/f103-dbg/` —— 编译级全绿
    （ELF 133172 B / HEX 1205 B，`text=408`，`-Wall -Werror` 零告）+ host mock
    **5 组断言**（基址/偏移锚定、IDCODE 位域切分已知答案、DBGCR 位型手算
    `0x107`/`0x527` 与掩码常数 `0x3FFFE7`、非法位防御、清零回读）→ `MOCK PASS`。
    一期（WB-20260919-04）"ref.json 无 DBGMCU 条目、零数据可锚定"的理由失实
    （WB-20260920-02 勘误④）由此闭合。工厂巡检 **54 → 56 绿**（`make all` + `make test`
    两个子用例自动入网）。
  - **P1（T1~T4 全绿后）**：**GAP-D-1** NVIC 补 `ICER/ISPR/ICPR/IABR/IP` 架构项
    （base 相对 offset `0x80/0x100/0x180/0x200/0x300`，绝对地址 `0xE000E180…0xE000E400`；
    锚 `CMSIS:core_cm3.h:342-352` 与 `NVIC_BASE=SCS_BASE+0x100`(`:1389`)）；
    **GAP-D-2** BKP 加口径注（`base` 值**不动**，声明 RM 口径 `0x40006C00`/DR1@+0x04
    与绝对地址相等）。复核 `Ran 18 tests OK`。
  - **诚实注记**：本单全部为 host 可验工作——**未触硬件、未跑真机链、未 pip、未联网**；
    样例仅编译级 + host mock，**无板级行为主张**。GAP-D-5 的修正依据是 ref.json 自身的
    RCC 位名数据（不是外部文档记忆），GAP-D-4 的弃登项同理宁缺毋滥。
  - **环境事故与偏差（诚实披露，详见 WB-20260920-05 报告 §0）**：① `git rebase master`
    在本沙箱**可复现地摧毁 `.git/objects`**（约 300 对象被移入回收站，`fsck` 由 0 变 301），
    本单以**回收站条目恢复**修回对象库，base 对齐改用**等价快进**（`reset --hard master`
    落到同一 `5e3ab9a`）——**动词与简报指定不同，如实声明**；② 沙箱回滚 git 松散 ref
    （`commit` 报 rc=0 而 ref 不落盘），沿用项目既有绕过法并在本单补强：**直写松散 ref
    并同步 `packed-refs`**（松散 ref 在工具调用边界被回滚，packed 通道持久）；
    ③ 沙箱 PATH 前置的托管 Python **缺 pyserial**，会让基线误判红 8 例，
    本单全程改用本机 Python 3.14.3（`import serial` → 3.5）。
- **契约变更段（WB-20260920-05）**:
  - **新增数据档 `data/stm32f103-arch-facts.json`**（此前无此文件）：顶层 `_meta`
    （version/chip/updated/scope/source_types/policy/anchored_header）+ 分组
    `iwdg` / `flash` / `crc` / `rcc_cfgr` / `sdio` / `dbg`。条目 `source` **三型约定**：
    `RM0008:§节号` / `CMSIS:<文件>:<行或枚举>` / `arch-constant:<依据句>`。
    本单**只建、只钉，不改任何既有消费方**，消费方后续单接。
  - **`peripherals.*.bus` 判据收紧**：以 RCC 使能位归属为唯一判据（此前 4 处与位数据
    相反）；类级防线常驻 `tests/test_ref_bus_crosscheck.py`，数据侧再错即红。
  - **`_relationships.<P>.irq` 覆盖面 12 → 21**（新增 9 条）。`irq` 结构语义与命名
    沿用既有形态（`number`/`name`，共享向量名按 CMSIS 合并名，`desc` 内联出处锚）。
  - **`peripherals.NVIC.registers` 扩面**：`ISER` → `ISER/ICER/ISPR/ICPR/IABR/IP`
    （offset 为 base 相对值，与既有 `ISER "0x00"` 同口径）。
  - **no-op 声明**：`scripts/**` 零改动；`hooks/**`、`machine.json`、`data/` 其余 json
    零改动；既有测试断言零删除零弱化。
- **commit 台账（分支 wb/f179-refdata-20260920，未 push）**: 钉 `046d118`（红摘录 4 红）
  / 数据修正 `0f6495d`（T1+T2 + 样例注释随动）/ 增补+样例 `c7cf352`（T3+T4）
  / docs 本笔（CHANGELOG + README；**P1 的 GAP-D-1/D-2 数据改动并入本笔**——
  简报固定四笔，未给 P1 留 commit 槽，详见报告 §10.5）。

## Unreleased — 2026-09-21（F-180 mcp_server 整型参数 argv 收口：GAP-F-1 闭合，WB-20260921-01，分支 wb/f180-mcp-int-argv-20260921，未合入）

> 来源：WB-20260920-04 报告 §9.10 **GAP-F-1 (High)**——与 F-178 的 H-1（boolean）
> 同源同病的**整型**面残留。全部 host 可验（纯内存 + 临时目录），**未触硬件、
> 未跑真机链、未 pip、未联网**。基线 `8e35988`，全量 1049 例 OK (skipped=6)。

- **F-180 (fix, mcp_server) GAP-F-1 整数参数把裸 Python int 塞进 argv**:
  根因：`_validate_param` 末行非 boolean 段 `return [flag, value] if value != ""`
  原样透传 Python 值 → argv 落进裸 `int`。Windows 上 `subprocess.list2cmdline`
  对非 str 抛 `TypeError: expected str, bytes or os.PathLike object, not int`，
  **进程未起且异常不被 `run_planned_call` 的信封捕获**（直接从 `call_tool` 冒泡，
  违反该文件"统一信封"设计）。F-178 的 boolean 修法**不覆盖本项**。
  影响面（`_PARAM` 注册表逐项盘点确认，共 6 个整型参数）：
  `run_verify.timeout` + `gen_peripheral` 的 `ch` / `freq` / `duty` / `baud` / `speed`
  —— 一旦显式传入即 100% 不可用，且失败形态是**未捕获异常而非 `ok=False` 信封**。
  处置：非 boolean 段统一 `return [flag, str(value)] if value != "" else []`。
  实测（修后全链 argv）：`timeout=30` → `['--timeout', '30']`；
  `ch=3/freq=1000/duty=50/baud=115200/speed=400000` →
  `['--ch','3'], ['--freq','1000'], ['--duty','50'], ['--baud','115200'],
  ['--speed','400000']`；两工具 argv **非 str 元素数均为 0**，
  `subprocess.list2cmdline` 两条均通过。
- **F-180 钉子（红→绿，6 例）**：`tests/test_mcp_server.py` 新增
  `IntegerArgvTests`——① `timeout` 值须为 `str` 且 `== "30"`；② `gen_peripheral`
  五整型逐参数值须为 `str(value)`；③ **类级防线**：遍历注册表全部 `integer`
  参数（断言恰 6 个）各取 1/100/900000 三值，凡通过校验者产出 argv 必须全 str
  —— 新增整型参数漏收口即红；④ `list2cmdline` smoke（旧病直接复现位，
  含 `call_tool` 经 mock 子进程层的端到端断言）；⑤ 非法值（`timeout=-1`/`999`、
  `ch=99`、`duty=140`、`freq=0`）须抛 `McpToolError` **且早于转换**；
  ⑥ 非 int（`"30"`/`3.5`/`True`/`None`/`[30]`）收口后仍须拒。
  **红摘录（修前）**：`Ran 6 tests … FAILED (failures=8)`，`list2cmdline` 位
  `TypeError: expected str, bytes or os.PathLike object, not int`；
  `test_timeout_value_is_str` 报 `30 is not an instance of str`。
  F-178 boolean 四钉**一字未动、原样全绿**（反向证明未被顺手改坏）。
- **契约变更段（WB-20260921-01）**:
  - **`plan_tool_call` 返回的 `argv` 元素类型收紧**：注册表内**一切**非 boolean
    参数（`integer` 与 `string` 两类）映射出的 argv 元素**恒为 `str`**。
    消费方（`run_planned_call` / `subprocess` 家族）此前只在 str 面被满足，
    自此为**契约保证**而非巧合。`string` 面经 `str()` 恒等，**语义零变**、
    输出逐字节不变。
  - **校验顺序不变式**：非法值仍**先**抛 `McpToolError`（校验在转换前），
    本单未倒置该顺序——非 int 类型（含 `bool`，其 `int` 子类身份仍被
    `_bounded_int` 显式拒）不得借 `str()` 蒙混过闸。
  - **no-op 声明**：`boolean` 分支（F-178 落）**一字未动**；`data/**`、
    `hooks/**`、`machine.json`、其余 `scripts/**`（含参数消费端
    `verify.py` / `gen_periph.py` 本体）、`examples/**` 零改动。
  - ⚠ **既有断言单点随动（显式声明，供维护者复核）**：
    `tests/test_mcp_server.py:147`（F-130 `07302e5` 落）原断言
    `self.assertEqual(argv[argv.index("--timeout") + 1], 15)` **编码的是修前
    裸 int 形态**，与 F-180 契约**直接冲突**，是本单唯一无法回避的既有断言
    改动。按简报 §1"既有断言零删零弱"的最严口径，此处**只把期望值由 `15`
    改为 `"15"`（原地收紧、未删未弱化）并加注释**，其余字符零动。
    变更前已实证：改前全类 `FAILED (failures=1)` 仅此一条，且该断言为
    **仓内唯一**引用 `argv.index("--timeout")` 的位置（grep 全仓确认）。
  - ⚠ **`gen_peripheral.speed` 需配 `i2c` 才与 `--i2c` 同现**：本单钉例中
    `speed` 与 `i2c` 并传（`gen_periph.py` 语义要求），非 `_validate_param`
    的耦合，注册表层面各参数独立。
- **commit 台账（分支 wb/f180-mcp-int-argv-20260921，未 push）**: 钉（红摘录 8 红）
  / 修本笔 / docs 本笔（CHANGELOG 账目 + 契约段）。
- **环境适配披露（本单）**：`git commit` 报 rc=0 且**对象与 reflog 均写入**，
  但本沙箱**连 reflog 的读回都是旧值**——故 WB-20260920-05 的
  "reflog 末条取 SHA"口径在本单**失效**，改为以 **`git commit` 自身输出的新 SHA**
  为准，再直写松散 ref + 同步 `packed-refs`（`git cat-file -t` 已实证对象真实）。
  本单**未执行 `git rebase`**（该沙箱可复现毁对象库，先例 E-1）。

## Unreleased — 2026-09-21（F-181 测试卫生包：py3.10 语法地板钉 + GAP-D-9/D-1 注释随动 + hooks bash 解析加固，WB-20260921-02，分支 wb/f181-test-hygiene-20260921，未合入）

  > **记账注**：本单原四笔 commit 的对象毁于 2026-09-21 晚 `.git/objects` 事故（Executor 收工前发现，停单留档 `_wb02_preserve/`）；下列为 Orchestrator 自 origin 恢复对象库后的重建 commit——工作树与留档逐文件 SHA256 全等、剥注释代码等值机械证明通过，内容零改动。

> 来源：WB-20260920-04 §9.10 **GAP-F-2**（py3.10 语法地板盲区）、
> WB-20260919-05 §六 **GAP-ENV-2**（hooks 防 System32 回退失效）、
> WB-20260920-05 §9 **GAP-D-9**（槽位注记与数据面漂移）+ §10.1/§10.4 残项
> （GAP-D-1 注释未随动）、§9 新发现 **GAP-ACC-1**（backup swap 回滚支无钉）。
> 三件"防复发/防误导"卫生工作 + 一笔补钉，**全部 host 可验，不碰硬件**。
> 基线 `f484b91`，全量 **1055 例 OK (skipped=6)**（简报 §3① 判据逐字吻合）。

- **F-181 (test, 新增 `tests/test_py_floor.py`) 无 py3.10 语法地板守卫（GAP-F-2）**:
  根因：CI 有 py3.10 腿（F-166），但仓内**无任何**语法地板守卫 —— `14cfe69`
  的教训是一次 f-string 写法踩中 **PEP 701**（3.12 才放宽），本机 3.14 全绿、
  CI 3.10 整腿炸。**判据不是 `ast.parse(feature_version=(3,10))`**：WB-20260920-04
  §9.7 已实测该参数对 PEP 701 探针**不报错**（本单现场复证同一结论，并落成
  `FeatureVersionIsNotAPredicateTests` 对照钉）——PEP 701 的放宽发生在 CPython
  3.12 的 **tokenizer** 层，`feature_version` 管不到。
  处置：用 `tokenize` 扫 `FSTRING_START..FSTRING_END` 区段，检官方文档口径的三类
  （"nested strings, comments, and backslashes are now permitted"）：
  ① **同类引号**（内层字符串定界引号 == 包裹 f-string 的引号字符）；
  ② **反斜杠**（表达式区裸反斜杠 or 非 raw 嵌套串里的转义）；
  ③ **跨行表达式 / 注释**（表达式区出现 `NL`/`COMMENT` token）。
  **明确不误杀** 3.6+ 合法异类引号写法（`f"{d['k']}"` / `f"{a['b']['c']}"` /
  `f'{d["k"]}'` 等，落成 ≥10 例绿样例钉）。
  **夹具自证**（防空洞）：违规样例 7 例必被咬、合法样例 11 例必零报 ——
  实测变异验证（掏空扫描器 → 9 例全红）证明钉子非空；`SelfDogfoodTests`
  落实简报 §3 自反条款（本钉自身过自家地板）。
  运行时 <3.12（无 `FSTRING_*` token）→ **显式 `skipTest`** 并写明
  "CI 3.12 腿承接本钉"，**绝不静默通过**（简报 §2 明令）。
  **全树扫描结果：126 文件 / 1075 个 f-string / PEP 701 违规 0** —— 树全绿，
  与 04 单一次性脚本结论一致（该脚本口径只计含 PEP701 特征的 f-string，故计数
  不同；**违规数 0 是关键**）。
- **F-181 (docs) GAP-D-9 槽位注记转正 + GAP-D-1 随动**：
  `examples/f103-common/startup.c` 的 9 条槽位注记由 `[GAP-D-3] 未登记，填 0`
  改为 `[ref] <外设> irq=<N> (锚 stm32f103xg.h:NN)`（TIM9/12/13/14、EXTI0、
  RTC、TIM5/6/7）；`examples/f103-common/f103_regs.h` 与
  `examples/f103-nvic/main.c` 的 `[GAP-D-1]` 注记随动（NVIC ICER/ISPR/ICPR/
  IABR/IP 已 @F-179 P1 入册）。
  **仅注记措辞，向量表/代码零字节变** —— 除 `git diff` 自证外，另做**更强证明**：
  编译前后 `arm-none-eabi-gcc` 产出的 **ELF 与 HEX 逐字节相同**
  （ELF 133172B / HEX 1266B，`cmp` 通过），代码面注释剥离后逐字节相同。
- **F-181 (test, `tests/test_hooks_behavior.py`) hooks bash 解析回退失效（GAP-ENV-2）**:
  根因：旧回退 `BASH = which("bash"); if "system32" in BASH: BASH = which("bash.exe")`
  **形同虚设** —— 本机 `which("bash")` 与 `which("bash.exe")` 返回**同一** System32
  WSL stub 路径，断言没拦住，致 9 例 hooks 断言假红（04 报告 §六已登记）。
  处置：改为逐个候选探测，**凡命中 system32 一律跳过并继续向后找**（Git for
  Windows 等）；全部候选不可用 → `skipTest` 并输出**可诊断原因**
  （解析过的每个候选 + 各自 rc + 处置建议），**绝不静默假红**。
  **只许变强不许变弱**：Git bash 在场时解析结果与旧实现完全一致（本机 11 例全绿，
  行为不变）；ubuntu `/usr/bin/bash` 路径不受扰（模拟验证通过）。新增
  `BashResolverTests` 4 例（含"解析结果绝不允许落在 System32"不变量钉）。
  两态实测：bash 在场 11 例 OK；PATH 无 bash → **8 例显式 skip（非 fail）**。
- **F-181 (test, `tests/test_cube_usercode.py`) backup 交换阶段回滚支补钉（GAP-ACC-1）**:
  F-178 已把 backup 原子化（staging 复制 → 旧备份让位 `.old` → staging 上位），
  但此前只钉了"复制中途失败"（第①段），**交换段（②③）无任何钉子**——而"旧备份
  已让位、新备份尚未上位"正是旧备份可能永久丢失的最危险窗口。
  新增 `BackupSwapRollbackTests` 2 例：注入**第二笔** `os.replace`
  （staging→BACKUP_DIR）失败 → 断言 rc≠0、旧备份经 `.old` 挪回后**逐字节完整
  可读**、无 `.staging`/`.old` 残留。
  **红→绿**：实测该分支**实现已正确**（钉转绿），按简报"夹具自证用掏掉恢复分支
  必红反证一次"——变异验证下 2 例全红（报 `旧备份 main.c 已丢失`），证明钉子
  非空。**`scripts/**` 零改动**（`git diff HEAD -- scripts/cube_usercode.py` 为空）。
- **契约变更段（WB-20260921-02）**：
  - **无对外契约变更**。本单三处代码面改动全部落在 `tests/**`（新增/加固测试），
    不改任何脚本的输入输出契约、退出码语义或 JSON 结构；`scripts/**`、`data/**`、
    `hooks/**`、`machine.json` **零改动**。
  - `examples/**` 三文件**仅注释措辞**随动（编译产物 ELF/HEX 逐字节相同，见上）。
  - **调试面加固（非契约）**：`tests/test_hooks_behavior.py` 的 bash 解析在
    "全部候选不可用"时新增 `skipTest` 语义（旧行为是带着 System32 stub 硬跑并
    假红）——这是**测试自身的健壮性提升**，不改变任何被判对象的契约。
  - **无-op 声明**：既有测试断言**零删除零弱化**；`tests/test_py_floor.py` 与
    `BashResolverTests`/`BackupSwapRollbackTests` 全为**新增**。
    `tests/test_hooks_behavior.py` 的 `HookWorktreePathTests` /
    `StagedContentDetectionTests` 断言逐字未动，仅**新增** `skipUnless` 门。
  - ⚠ **简报 §3④ 过滤器与实际文本形态的差异（如实披露，非本单偏离）**：
    §3④ 的 `grep -vE "^[+-]\s*(//|/\*|\*)"` 只匹配**行首即注释**的行；而本次
    三个 examples 文件的注释多为**行尾/内嵌**形态（`... __attribute__(...);  /* … */`），
    故该过滤器会输出 25 行"看似非注释"的行 —— 但**逐行核实全部是注释文本变更**，
    由"注释剥离后逐字节相同 + 编译产物 ELF/HEX 相同"双重证明。属简报过滤器
    对"行尾注释"形态覆盖不足，非任务偏离（详见收工报告 §T2）。
- **commit 台账（分支 wb/f181-test-hygiene-20260921，未 push）**: 钉 `c9f1eda`
  （T1 地板钉）/ 注释随动 `ab99245`（T2 三文件）/ 加固 `c56235e`（T3 hooks 解析）
  / docs 本笔（T4 补钉 + CHANGELOG + README）。
- **环境适配披露（本单）**：沙箱**再次复现 E-2**（`git commit` 对象与 tree/parent
  均真实写入，但 `git log` 仍读 `packed-refs` 旧值）—— 按 01 报告 §7.1 更新口径，
  以 **`git commit` 自身输出的新 SHA** 为唯一可信源（本沙箱连 reflog 读回都被
  回滚），先 `cat-file -t` 实证对象真实，再直写松散 ref **并同步 `packed-refs`**。
  本单**未执行 `git rebase`**（先例 E-1 可复现毁对象库）。

## Unreleased — 2026-09-21（F-182 测试健壮性包：subprocess 打桩卫生 + sleep 依赖根治 + MCP 注册表守卫，WB-20260921-03，分支 wb/f182-test-robustness-20260921，已合入 e714327+73e9bdf）

> 来源：WB-20260920-04 §六 **GAP-ENV-1**（全局 subprocess 打桩劫持，5 例假红）、
> §六 **GAP-ENV-3**（PATH 缺 coreutils 致 skipped 7↔6 静默漂移）、
> WB-20260921-01 §6 **GAP-F-3**（无旗标参数值静默丢弃）+ **GAP-F-6**（schema_type 无白名单）。
> 四笔"防复发"钉**全部落在 `tests/**`**，host 可验、不碰硬件。
> 基线 `1122803`，全量 **1070 例 OK (skipped=6)**（简报 §3① 判据逐字吻合）；
> 收单全量 **1080 例**（1070 基线 + 10 新增）。

- **F-182 (test, `tests/test_openocd_n3_marker.py`) 全局 subprocess 打桩劫持（GAP-ENV-1）**:
  根因：`mock.patch.object(openocd_run.subprocess, "run", …)` —— `openocd_run.subprocess`
  **就是全局 `subprocess` 模块**，故打桩窗口内**一切** `subprocess.run`（含 safe-delete shim
  内部 spawn 的回收站进程）都被 fake 吞走（04 报告 §3.2 里 5 例假红即此病）。
  改法（简报三选一中取"替换模块引用"）：`mock.patch.object(openocd_run, "subprocess",
  SimpleNamespace(run=…, TimeoutExpired=…, CompletedProcess=…))` —— 只换 `openocd_run`
  自己的属性，全局 `subprocess.run` 原样可跑；stub 属性集**收窄**故 fail-closed
  （`openocd_run` 若用到别的 subprocess 属性会直接 `AttributeError` 报出，不静默放行）。
  **自证钉** `StubIsolationTests`（打桩窗口内主动跑一次第三方
  `subprocess.run([sys.executable, "-c", "pass"])`）：
  · 断言 A 真实性 —— rc==0 **且** `CompletedProcess.args` 回填为探针 argv、stdout 为空。
    ⚠ **判据修正（如实披露）**：简报写的"断言 A：rc==0"**单独不可判别** —— fake 恒返回
    `returncode=0`，故劫持与未劫持两种情况下 rc 同为 0（实测：修前 A1 绿、A2/A2b 红）。
    故 A 以 `args`/`stdout` 为真实性判据，rc==0 保留作佐证。
  · 断言 B —— fake 的**捕获序列**不含探针 argv。
  **红→绿**：修前 `Ran 11 tests … FAILED (failures=3)`（A2 `args=[] != [python, -c, pass]`
  / A2b `stdout='FAKE'` / B `[python, -c, pass] unexpectedly found in [...]`）；
  修后同模块 `Ran 11 tests … OK`。
  **既有 n3 标记断言（exit 门闩 / 标记序 / 措辞留痕）一字未动、逐条全绿** ——
  全文件 diff **仅 1 行删除**（即那行 `mock.patch.object(...)`）。
- **F-182 (test, `tests/test_serial_mux_lifecycle.py`) 静默 skip 的 PATH 漂移（GAP-ENV-3）**:
  根因：用例开头 `if os.name != "posix" and shutil.which("sleep") is None: self.skipTest(...)`
  —— PATH 无 coreutils 时**整例静默跳过**，使"全绿"口径在 skipped 7↔6 间漂移而不自知；
  而用例体**早已**用 `sys.executable -c "import time; time.sleep(30)"` 做占位进程
  （与外部 `sleep` 无关）—— 该守卫是**无消费者的遗留**。
  处置：**删除守卫**；占位进程提为模块级 `_spawn_placeholder()`（解释器自身长睡 60s，
  零外部命令依赖）；收尾提为 `_reap()`（`terminate` → `wait(5)` → 超时兜底 `kill`），
  不残留孤儿；`_REAL_POPEN` 在 **import 期**捕获真实句柄（规避本文件既有的全局 `Popen`
  打桩，见 GAP-F-9）；未用 `import shutil` 一并移除。**4 条既有断言逐字未动**。

  **占位进程 PATH 形态对照**（`tests.test_serial_mux_lifecycle` 定向跑）：

  | PATH 形态 | `shutil.which("sleep")` | 修改前 | 修改后 |
  |---|---|---|---|
  | 默认沙箱 PATH（无 coreutils、无 Git bash） | `None` | **skipped** | ok（实跑） |
  | 只 `Git/bin`（有 bash、无 coreutils） | `None` | **skipped** | ok（实跑） |
  | 简报 §3 前置（`Git/bin` + `Git/usr/bin`） | 命中 | ok | ok |

  **全量收单口径（两形态互证）**：
  · 简报 §3 前置形态（有 coreutils）：`Ran 1080 tests in …` → **OK (skipped=6)**；
  · 同 PATH 去掉 `Git/usr/bin`（有 bash、**无 coreutils**，其余环境项保留）：
    `Ran 1080 tests …` → **OK (skipped=6)**。
  两形态唯一差异 = coreutils 在场与否 → **skip 数与 coreutils 无关**。
  另两次"替换 PATH"形态（丢 arm-none-eabi-gcc 目录）为 1080 OK (skipped=7)，
  二者 skip 明细逐条相同 —— 亦证 coreutils 不参与计数；
  该 +1 差异归因**环境项（arm-gcc 缺席）**而非本单改动（04/01 报告同款环境归因口径）。
- **F-182 (test, 新增 `tests/test_mcp_registry_shape.py`) 注册表形态守卫（GAP-F-3 / GAP-F-6）+ GAP-F-8**:
  **守卫只报警、不修本体**（`scripts/mcp_server.py` **零改动**）。
  · **无旗标参数快照钉**：`flag is None` 全集快照 =
    `{(diagnose_hardfault, text), (rm_lookup, query)}`；其中"**非 stdin 通道**"子集
    （= 唯一会**静默丢值**的危险面）= `{(rm_lookup, query)}`。
    ⚠ 与简报的差异**如实披露**：T3 文案括注"现场盘点应为 {query, text}"指的是
    **flag=None 全集**；按同句限定词"非 stdin 通道"过滤后为 `{query}`
    （`text` 是 `diagnose_hardfault.stdin_param`）。**两个集合都钉** —— 互相覆盖两种读法，
    判据只强不弱；另加"stdin 通道必须被排除在危险面之外"的反向钉。
  · **`schema_type` 白名单钉**：全注册表 ∈ `{string, integer, boolean}`；实测 histogram
    `string 10 / integer 6 / boolean 2`（快照写进测试常量，分布变化即红）；
    另加"注册表 → MCP inputSchema 的 properties.type"端到端同白名单钉。
  · **`project` 属性形态钉（GAP-F-8，本单新发现）**：`tool_input_schema` 的
    `props["project"]` 因**尾逗号**被赋成 **1-元 tuple** → `properties.project` 序列化后是
    JSON **数组**而非对象（对 MCP 客户端是畸形 schema）。既有钉只断言 key 存在，故未捕捉。
- **契约变更段（WB-20260921-03）**：
  - **无对外契约变更**。三文件改动全部落在 `tests/**`；`scripts/**`、`data/**`、
    `hooks/**`、`machine.json`、`examples/**` **零改动**（`git diff 1122803 -- scripts/`
    输出为空）。
  - **无-op 声明**：既有断言**零删除零弱化** —— T1 全文件仅删 1 行（打桩入口）；
    T2 的删除行为 skip 守卫 / 注释 / 未用 import，**4 条断言逐字未动**。
  - **测试自身的健壮性提升（非契约）**：T1 打桩面收窄后，"打桩窗口内第三方 spawn 被
    吞走"这一类**假红**在根上消除；T2 删除守卫后全量 `skipped` 不再随 PATH 漂移。
- **commit 台账（分支 wb/f182-test-robustness-20260921，未 push）**: 钉 `b9fcc22`
  （T1 红自证 + T3/T4 守卫）/ 修 `efdfb8d`（T1 打桩收窄 + T2）/ docs 本笔（CHANGELOG 账目）。
- **新发现（只列不改，GAP-F-7 起编）**：
  · **GAP-F-7**：`rm_lookup.query` **现值即静默丢弃**（实测
    `plan_tool_call("rm_lookup", {"query": "GPIOA"})` → argv 内**无** `GPIOA`；
    `rm_lookup.py` 的 `query` 是**位置参数**，而 MCP 层不追加位置参数）—— 即 GAP-F-3
    不是"未来风险"而是**当下实证**；本单只加钉、不改 `scripts/`。
  · **GAP-F-8**：`tool_input_schema` 的 `project` 属性为 1-元 tuple（见上）。
  · **GAP-F-9**：`tests/test_serial_mux_lifecycle.py` 亦用**全局**打桩
    （`mock.patch.object(serial_mux.subprocess, "Popen", …)` 与 `serial_mux.shutil.which`）
    且**文件内无自证钉** —— 与 T1 同病（GAP-ENV-1 同族）；本单未改其打桩方式
    （超出 T2 声明范围），仅登记。
- **环境适配披露（本单）**：沙箱**再次复现 E-2**（`git commit` rc=0 且对象 / tree / parent
  均真实写入，但分支 ref 与 `packed-refs` 不落盘、`git log` 仍读旧值）—— 按 01 报告
  §7.1 更新口径处置：以 **`git commit` 自身输出的 SHA** 为唯一可信源 → `git cat-file -t`
  实证对象真实 → 直写松散 ref **并同步 `packed-refs`**（脚本按 LF 写入并断言无 CR）。
  本单**未执行 `git rebase`**（先例 E-1 可复现毁对象库）。
  另：会话起始 `git fsck` 报 **25 条 `invalid reflog entry`**（**对象库无
  missing / broken / bad object**）—— 非简报 §4 事故应急触发条件，如实登记。
- **全量门禁**: 简报 §3 前置形态 `Ran 1080 tests … OK (skipped=6)`；
  `ruff check scripts tests` → `All checks passed!`；语法地板钉
  （py3.10，`tests/test_py_floor.py`）**9 例 OK**。
## Unreleased — 2026-09-21（F-183 MCP 正门双缺陷收口 + 打桩收窄：GAP-F-7 位置投影 / GAP-F-8 schema 尾逗号 / GAP-F-9，WB-20260921-04，分支 wb/f183-mcp-positional-20260921，已合入 836415d+869468a）

> 来源：F-182（WB-20260921-03）报告 §六 **GAP-F-7 (Medium) / GAP-F-8 (Medium) /
> GAP-F-9 (Low)** 三项新发现。本单按维护者裁决收口前两项，并按 F-182 T1 样板收窄第三项。
> 守卫文件 `tests/test_mcp_registry_shape.py` 由"只报警"翻为"钉正确形态"。

- **F-183 (fix, mcp_server) GAP-F-7 `rm_lookup.query` 永不送达 CLI —— 按位置片段投影**:
  根因: `rm_lookup.py` 的 CLI 真相是 `parser.add_argument("query", nargs="?")`（**位置参数**），
  而 `_validate_param` 对 `flag is None` 走 `if not flag: return []` 早退、`plan_tool_call`
  又只 `argv.extend(旗标片段)` —— MCP 层把 `query` 宣告进 `inputSchema` 却**永不送达**
  （实测 `plan_tool_call("rm_lookup", {"query": "GPIOA"})` → argv 无 `GPIOA`，子进程收不到查询词）。
  **裁决 = 走位置参数路线**（不发明旗标）。两定点:
  ① `_validate_param`: `flag is None` 且非该工具 stdin 通道 → 返 `[str(value)]`
    （值必 str 化，F-180 契约同式）；stdin 通道（`diagnose_hardfault.text`）维持现状不进 argv。
  ② `plan_tool_call`: 位置片段按**注册顺序**收集，循环结束后统一追加到 argv **尾部**
    （旗标片段流之后）。取"尾部"语义的理由：裁决原文即"追加到 argv **尾部**"，且位置参数与
    旗标混排时尾部才是 CLI 的位置语义 —— `{recipe, query}` 并用产出
    `... --json --recipe I2C GPIOA`（而非把位置片段插到 `--recipe` 之前），末位恒为该参数值。
  既有 argv 构造（固定旗标 → `--project` → 旗标片段）**零变**。
- **F-183 (fix, mcp_server) GAP-F-8 `project` inputSchema 是 1-元 tuple（畸形 schema）**:
  根因: `props["project"] = { … },` 的**尾逗号**使 RHS 成 tuple → 序列化后
  `properties.project` 是 JSON **数组**而非对象（对 MCP 客户端即畸形 schema）。
  处置: 去尾逗号，RHS 从 tuple 还原为 dict；`type` 仍为 `"string"`（project 是工程根
  **路径字符串**，由 `resolve_project` 做目录+`.workbench/config.json` 白名单校验 ——
  与 inputSchema **顶层**的 `"type": "object"` 分属两层，不可混读）。
- **F-183 (test, `tests/test_serial_mux_lifecycle.py`) GAP-F-9 全局打桩收窄（照 F-182 T1 样板）**:
  `mock.patch.object(serial_mux.subprocess, "Popen", …)` 与
  `mock.patch.object(serial_mux.shutil, "which", …)` 改的是**全局**模块对象
  （GAP-ENV-1 同族）。处置: 收窄为**模块引用替换**（`SimpleNamespace` stub，属性显式列全、
  fail-closed —— `Popen`/`DEVNULL`/`TimeoutExpired` 与 `which`，均由 `scripts/serial_mux.py`
  实际消费点现场核实）；新增 `StubIsolationTests` 隔离自证钉（窗口内真 spawn 第三方进程 +
  捕获序列隔离 + `shutil.which` 同族一钉）。打桩收窄后 F-182 那个 import 期抢抓真实句柄的
  `_REAL_POPEN` **已移除**（`_spawn_placeholder` 直接走全局 `subprocess.Popen`，由自证钉兜底：
  谁把桩改回全局，自证钉立即红）。既有 mux 生命周期断言**零字符改动**（`git diff` 删除行
  全部落在 docstring / 两个 helper 体 / `_REAL_POPEN` / `_spawn_placeholder`）。
  ⚠ 自证钉的一条实测教训（本单现场钓出）：探针必须走**调用时**的全局查表
  `subprocess.Popen`——阶段一先用 import 期句柄写，本钉**假绿**（句柄绕过桩，把劫持藏起来）；
  改回全局查表即真红，收窄后转绿。此即"句柄式自证钉是空洞钉子"的机器化。
- **F-183 钉子（红→绿）**: 定向两文件修前 `Ran 23 tests → FAILED (failures=13, errors=3)`，
  修后 `Ran 23 tests → OK`。
  · `tests/test_mcp_registry_shape.py` 9 → 18 例：翻钉 1（"无旗标且非 stdin"丢值面快照
    `{("rm_lookup","query")}` → **空集**，F-183 闭合；判据由"结构猜测"升级为**中性化校验器后
    直探 `_validate_param` 是否产 argv 片段**——校验与投影正交，避免逐参数试值引入噪声）
    + 翻正 1（`ProjectPropShapeTests` 由"钉住畸形 tuple 报警"翻为"钉住正确 dict 形态"）
    + 新钉 9（位置投影端到端 / 反向无尾巴 / 有旗标参数回归护栏 / argv 全 str +
    `list2cmdline` / stdin 通道不进 argv / 真 CLI 只读冒烟 / project 必备键 /
    project 声明 string / `type(schema) is dict` + 顶层 object / JSON roundtrip 后
    properties 仍为对象 —— 后两者与 project 仅存在于 `requires_project` 工具合为一类计）。
  · `tests/test_serial_mux_lifecycle.py` 3 → 5 例：`StubIsolationTests` 2 例新钉
    （subprocess 隔离 4 分项 + shutil.which 隔离 2 分项）。
- **全量门禁**: 简报 §3 前置形态 `Ran 1091 tests … OK (skipped=6)`（基线 1080 + 新增 11）；
  `ruff check scripts tests` → `All checks passed!`；语法地板钉（py3.10，
  `tests/test_py_floor.py`）**9 例 OK**；`tests.test_mcp_server` **36 例 OK（信封全链不破）**。
- **新登记（只列不改，GAP-F-10 起编）**:
  · **GAP-F-10 (Low, test 卫生)** `tests/test_serial_mux_lifecycle.py` 仍有
    `mock.patch.object(serial_mux.os, "_exit", …)` —— 改的是**全局** `os._exit`
    （GAP-F-9 同族残余；本单 T3 声明范围只含 `subprocess` / `shutil` 两处，故不动）。
  · **GAP-F-11 (Low, 语义未定义)** `flag is None` 参数的**空值**语义：本单按裁决字面
    `return [str(value)]`，故显式传 `query=""` 会在 argv 尾部产一个空片段（`nargs="?"`
    语义下与不传等价，无实害），但"空值不发"（F-180 非 boolean 分支的 `value != ""` 早退）
    在位置路线上未定义 —— 待维护者裁决是否统一。
  · **GAP-F-12 (Low, 设计注记)** 无旗标**位置片段**的**多值 / 选项扩展**：当前唯一命中
    `rm_lookup.query`；将来出现第二个无旗标参数（或 `--list` 类参数改走无旗标路径）时，
    注册顺序 + 尾部追加的组合须重新设计位置语义（含多值 `nargs="*"` 形态）。
- **口径披露（供复核）**: ① T2 简报"含 `type=="object"` 类必备键"按"**project 的 schema 对象
  必备键（`type`/`description`）+ 顶层 inputSchema `type=="object"`**"两读法分别落钉
  （`project` 自身 `type` 实测为 `"string"`，与代码修后实际形态一致）。② `plan_tool_call`
  的"尾部"取"旗标片段流之后"（见上 GAP-F-7 ② 理由），Brief 所述"顺序问题尚不存在"在本单
  现场被 `{recipe, query}` 并用证伪（旧式就地 extend 会把位置片段插到 `--recipe` 之前）。
- **F-183 追补 (2026-09-22, Orchestrator 裁决)**: GAP-F-11 口径统一 —— 无旗标参数**空值不发** (`return [str(value)] if value != "" else []`, 与 F-180 早退同式); 新钉 `FlaglessEmptyValueTests` (空 query → argv 无空串片段/尾部不变); GAP-F-11 结案。
## Unreleased — 2026-09-22（F-184 serial_mux `os._exit` 打桩收窄：GAP-F-10 闭合，WB-20260922-01，分支 wb/f184-mux-exit-narrow-20260922，已合入 7de836f）

- **F-184 (test, `tests/test_serial_mux_lifecycle.py`) GAP-F-10 全局打桩收窄 · `os._exit` 一处**:
  GAP-F-9 的**同族残余**: `mock.patch.object(serial_mux.os, "_exit", …)` 里的 `serial_mux.os`
  **就是全局 `os` 模块对象**, 等于把**全局** `os._exit` 换掉 —— 打桩窗口内任何第三方
  `os._exit` 都会被 fake 吞走。处置: 打桩入口收敛为唯一 helper `_patch_serial_mux_os`,
  体内改为**模块引用替换** (`mock.patch.object(serial_mux, "os", SimpleNamespace(…))`),
  stub 属性**显式列全、fail-closed**: `_exit`(:173) / `path`(:352 `exists`、:441 `islink`) /
  `kill`(:432) / `unlink`(:443) —— 由 `scripts/serial_mux.py` 现场 grep 核实, 且**机检相等**
  (探针实测 stub 属性集 == 现场消费集, 未列名属性窗口内直接 `AttributeError`)。
  `scripts/**` **零改动**(仅测试侧收窄打桩面)。
- **F-184 隔离自证钉(新)**: `StubIsolationTests::test_module_os_stub_does_not_hijack_global_exit`。
  ⚠ **安全红线: 严禁真调 `os._exit` 探针**(会把测试进程当场杀掉) —— 故**不**照搬 F-183
  subprocess 钉的"窗口内真跑第三方 + 看 fake 账目"写法, 改**身份断言法**:
  A1 窗口内 `os._exit`(**调用时**全局查表) 必须仍是 import 期捕获的真实函数;
  A2 第三方独立解析路径 (`importlib.import_module("os")._exit`) 亦须为真实函数;
  B1 桩只挂在 `serial_mux.os` 上、全局 `os` 里**查不到**它; B2 全程 `fake.call_count == 0`
  (零真实 exit 调用)。判据极性经实测: **修前 A1/A2/B1 三分项红, 收窄后 4/4 绿**。
- **F-184 钉子(红→绿)**: `tests.test_serial_mux_lifecycle` 修前 `Ran 6 tests in 0.418s`
  → `FAILED (failures=3)`(恰为新钉三分项); 修后 `Ran 6 tests in 0.412s` → `OK`。
  变更删除行全集 **3 条**, 全部落在打桩入口与账目变量名(`m_exit` → `exit_mock`);
  判据本身(`call_args[0][0] == 1`)未变, 既有 `MuxStartNoLeakTests` / `ReadLoopDeathTraceTests`
  断言**语义零变**(机检: `git diff <BASE>...HEAD | grep -E "^-[^-]"` 仅这三行)。
- **F-184 全量门禁**: 前置形态 `Ran 1093 tests in 718.519s` → `OK (skipped=6)`
  (本单基线 = 1092 例, 见口径披露; 新增 1 例);
  `ruff check scripts tests` → `All checks passed!`; 语法地板 `tests.test_py_floor` **9 例 OK**。
- **新登记(只列不改, GAP-F-13 起编)**: 全仓 `tests/` 仍有 **98 处"全局模块打桩"**
  (`mock.patch.object(<模块对象>.<stdlib 模块名>, …)`; 判据 = 静态抽取 2 段式目标 +
  `tokenize` 剔除字面量/注释内的伪命中; 覆盖 22 个测试文件)。族内代表:
  `test_json_exit_code_contract.py:150` `serial_mux.shutil`(与 F-183 修过的**同一目标**)、
  `test_gen_periph.py:533` `gen_periph.os`(`getcwd`)、`test_mux_alive_probe.py:31/33`
  (`serial_runtime.os.name` + 全局 `os.kill`)、`test_writeback_guards.py:271`
  `runtime_common.os.replace`。本单只收 `serial_mux` 族最后一处, 其余**未裁定实害、未改动**。
- **口径披露(F-184)**: ① 任务简报 §3 记"基线 1091", 实测本单基线为 **1092 例** ——
  差异来自基座 commit `869468a`(F-183 GAP-F-11 追补, 新增 `FlaglessEmptyValueTests` 1 例),
  非本单改动所致(`git show --stat 869468a` 实证 +1 例 −0 例)。② 本单自证钉**未真调 `os._exit`**:
  判据等价性由"修前红/修后绿"两态实测保证, 而非由真实 exit 行为保证(红线所限, 如实声明)。
- **F-184 追补 (2026-09-22, Orchestrator 裁决)**: GAP-F-14 授权顺手收 —— `ReadLoopDeathTraceTests` `open(...).read()` 改 with 上下文 (消 ResourceWarning, 6 例复绿)。GAP-F-13 裁决: **不做批量清扫**, 按"实际咬人才收窄"逐点处理 (SAFE_DELETE=0 环境前置已消除主触发面); `test_mux_alive_probe` 的 `os.name` 全局仿真判**接受现状** (有意平台仿真, 不可等价替代); 余 97 处维持登记态。

## Unreleased — 2026-09-22（F-185 拍板批落地：GAP-P-1/2 接受结案 · P-3/D-6 修复 · F-13 追认，Orchestrator 本地）

- **GAP-P-3 (fix, gen_periph)**: 非法 `--baud-div` 由静默回落 /16 改为 `/* ERROR */`→rc=1
  （F-103 统一纪律补漏；合法边界 2/256 零回归钉 + 非法 3 必红钉落 `test_gen_periph.py`）。
- **GAP-D-6 (data+test)**: 核心块三外设 bus 口径归一 `"core"`（NVIC/SysTick 补键、DBG `"?"`→`"core"`），
  `test_ref_bus_crosscheck.py` 增类级规则：全表 bus 封闭集 {APB1,APB2,AHB,core} + 核心块
  (基址 0xE0000000–0xE0100000 纯十六进制形态) 外设集快照 {NVIC,SysTick,DBG} 与 bus=="core" 互证；
  多实例 base 串 (GPIO "A:0x.. B:..") 显式跳过核心判定。
- **GAP-P-1 (adjudicated-accept)**: TIM1 内核×pclk2 的 ×2 耦合不建模——与 APB1 同款"显式分频值
  推不出分频器原值"的物理限制，逃生门 `--tim-clk`+前提注记已在；结案。
- **GAP-P-2 (adjudicated-accept)**: `--pclk*` 维持整数 MHz 前提（小数涟漪 BRR/CCR 全链整型算术；
  常用 hclk 均偶数链）；结案。
- **GAP-F-13 (ratified)**: 用户追认"不批量清扫、按需收窄"与 `os.name` 平台仿真接受现状。

## Unreleased — 2026-09-22（F-186 GAP-D-8 结案：`_relationships.clock` 补齐 8 条 + 合法集扩 BDCR）

- **T1 (test)**: `test_kb_hygiene._LEGAL_RCC_REGS` 增 `BDCR` —— RTC 的使能位
  `RTCEN` 在 `BDCR` bit15，出处 = 本库 `peripherals.RCC.registers.BDCR`。
  **判据不变**（`rcc_bit ∈ [0,32)`）；模块 docstring 的合法集原文同步随动。
- **T2 (data)**: `_relationships` 8 条补 `clock`（RTC / TIM5 / TIM6 / TIM7 /
  TIM9 / TIM12 / TIM13 / TIM14）。值**一律从 ref.json 自身 RCC 位名反查**得出
  （禁外部记忆填数），四元组 `外设 → 寄存器 → 位号 → 位名原文`：
  `RTC→BDCR[15]=RTCEN`、`TIM5→APB1ENR[3]=TIM5EN`、`TIM6→APB1ENR[4]=TIM6EN`、
  `TIM7→APB1ENR[5]=TIM7EN`、`TIM9→APB2ENR[19]=TIM9EN`、`TIM12→APB1ENR[6]=TIM12EN`、
  `TIM13→APB1ENR[7]=TIM13EN`、`TIM14→APB1ENR[8]=TIM14EN`。
  `EXTI` 无独立使能位 → 显式豁免 `clock: null` + `clock_note`（口径明说，
  不静默缺席）。改法 = **定点文本替换**；`git diff --stat` = 42 insertions(+),
  0 deletions(-)，零重排（F-185 教训：`json.dumps` 重排造 26k 行 diff 不可审）。
- **T3 (test)**: `test_ref_bus_crosscheck` 增 `RelationshipClockCrosscheckTests`
  三钉（防类不防点）：① 由 RCC 使能位名反推期望 `(寄存器, 位号, 位名)` 逐条
  比对已声明 clock（反查面含 BDCR；位表位区间键 `BDCR "8:9"=RTCSEL` 排除在
  单点反查外）；② `clock: null` 豁免集快照 == `{EXTI}` 且每条须带 `clock_note`；
  ③ 全量覆盖 —— "clock 字段缺席"是禁止的第三形态。红态 `Ran 16 / failures=3`
  （8 条缺 clock + EXTI 未豁免；本单前既有 13 例零波及）→ 补数据后 16/16 绿。
- **P2 反向闸体检**：反推期望 21 条、**矛盾数 0** —— 既有带 clock 的 13 条
  （实测口径；简报口述为 12 条）与 T3 新闸**无历史形态冲突**，故未触发停报。
- **门禁**: 基线 `Ran 1097 tests in 776.652s → OK (skipped=6)` → 终态
  `Ran 1100 tests in 767.707s → OK (skipped=6)`（**+3 = 本单新增三钉**；
  skipped 恒 6）；`ruff check tests` → `All checks passed!`；语法地板
  `tests.test_py_floor` **9 例 OK**。
- **新登记（只列不改，GAP-F-16 起编；GAP-F-15 由本单预留位占用）**:
  - **GAP-F-16 (High)**: `scripts/gen_periph.py:982` 的 ENR 归一化
    （`if not str(reg).endswith("ENR"): reg += "ENR"`）对 `BDCR` 成立 →
    产出 **`RCC_BDCRENR`**（不存在的宏）落进生成文档，AI 照抄即编译失败。
    系 F-074 修过的 `RCC_APB1ENRENR` **同族未覆盖面**（F-074 只覆盖了以
    `ENR` 结尾的族）。本单新数据**激活**了该潜伏路径（此前 `_relationships`
    无法指向 BDCR）。复现：合成 `_relationships.RTC` 带
    `clock.rcc_register="BDCR"` 调 `gen_periph.gen_doc("RTC", tmp)` →
    `- Clock: RCC_BDCRENR bit 15 (RTCEN)`。**`scripts/**` 属本单禁区，未改**，
    建议维护者裁决（白名单式 `endswith(("ENR","BDCR"))` 或直接信任原值）。
  - **GAP-F-17 (Low)**: `CHANGELOG.md` 第 6 行与第 8 行 `## Unreleased — 0.6
    封袋后新账（F-173 起）` **标题重复**，疑为合入残留。本单白名单只许改
    文末 F-186 节，未动。
  - **GAP-F-18 (Low)**: RCC 位表**键形态无判据** —— `test_kb_hygiene` 校验
    `registers.offset` 却未校验 `bits` 的键（现场存在位区间键 `"8:9"`，
    `BDCR.RTCSEL`）。录入非法键（如 `"0x0F"`、`"1 4"`）无测试拦截，而
    `gen_periph` 的寄存器摘要表按 `list(bits.values())[:5]` 取值 → 影响可观。

## Unreleased — 2026-09-22（F-187 gen_doc BDCR 宏名修复：GAP-F-16 闭合，Orchestrator 本地）

- **F-187 (fix, gen_periph)**: F-074 的 clock 宏名归一化在 `BDCR` 上破口（补出
  `RCC_BDCRENR` 不存在的宏），由 F-186 的 RTC clock 数据激活（GAP-F-16，
  WB-20260922-02 取证含合成复现）。根治 = 以 KB 自身 `RCC.registers` 键表为事实源:
  表内寄存器名原样信任，仅"非表内且不以 ENR 结尾"的词干补 ENR（F-074 防御意图保留）。
  钉 2 例: `GenDocClockMacroTests`（RTC→RCC_BDCR bit 15 且无 BDCRENR / TIM5→RCC_APB1ENR 路径不变）。
- **GAP-F-17/F-18**: 追认登记态（CHANGELOG 标题重复与 RCC 位表键形态判据缺位），不立项。

## Unreleased — 2026-09-25（F-188 F-174 后续票收口：N-3 空捕获文案分流 + N-4 physical_gate 入后端闸，WB-20260925-02）

- **F-188 (fix, verify)**: F-174 终审两张后续票（N-3/N-4）收口，先钉后修 + 双向钉 +
  撤销实验；`scripts/physical_gate.py` 本体、`data/**`、既有断言零触碰（闸打在
  调用侧 verify.py，与被闸对象解耦——I-1 构造）。
  - **N-4**: Step 4c `step_physical_gate` 调用点入 `_esp_backend_mode` 闸（verify.py
    1160）——I-1 同构第三处（hardfault 层 2 / post_reset 之后）。ESP 三标记任一在
    场 + enable=true → 步骤不执行，入账 `status="skipped"` + `reason`（可机检；形态
    对齐 F-150 sim flash skip 的 skipped+reason）；STM32 配置下调用表达式逐字节
    不变。
  - **N-3**: capture 空兜底文案按后端分流——新 helper `_empty_capture_note(config)`
    （verify.py:369）manifest/legacy 两处共用：STM32 返回原文案逐字节不变；ESP 返回
    "程序无输出（ESP 后端: 排查串口连接、波特率与复位窗是否覆盖启动输出）: "
    （不出现 HardFault 字样——HardFault 是 Cortex-M 概念，F-174/I-1 注释口径）。
  - **钉 6 例**（`tests/test_esp_backend_gate.py` +2 类，双向）:
    `PhysicalGateEspGateTests`——① ESP 三标记各别 + enable=true → Popen 零调用 +
    skipped+reason；② STM32 + enable=true → 原调用 mock 断言。
    `EmptyCaptureNoteTests`——manifest/legacy × ESP/STM32 四象限（ESP 提示含
    "串口"且无"HardFault"；STM32 前缀等值）。
  - **红绿三态**: 未修先红 `Ran 20 / FAILED (failures=2, errors=4)`（既有 14 例零
    波及）→ 修后模块 `Ran 20 / OK`；撤销实验拆闸 T1① 精确红（4 subTest ERROR，
    STM32 钉保持绿）→ 还原复绿。基线 `Ran 1102 in 122.1s / OK (skipped=6)` →
    终态 `Ran 1108 in 118.6s / OK (skipped=6)`（+6 = 本单新钉，skipped 恒 6）；
    `ruff check .` 全绿（ruff 0.16.7）。
  - **只列不改**: capture/flash 两处 backend 派发缺省值（`cap_backend` 缺省
    "semihosting"（verify.py:666）、`flash.backend` 缺省 "openocd"（verify.py:236））
    不受 `_esp_backend_mode` 约束——builder=idf 而漏配 capture/flash backend 的
    混配工程仍会走 OpenOCD 路径（09-16 "ST-Link 失联碰巧无害"同款暴露面）。属
    F-174 三派发点"按 backend 键分流"的设计面，非 I-1 类无条件步骤，是否收口
    留维护者裁决。
  - **GAP-F-19 登记（维护者裁定 2026-09-25）**: 上述"只列不改"面正式入账
    GAP-F-19，处置=暂缓，唤起条件=WB-20260925-01 整批复审报告落账（同类面
    合并裁决）。README 已知遗留同步登记。

## Unreleased — 2026-09-26（F-190 ESP 发布链收口：H-1 artifacts 错配 + M-1 G0.5 无闸 + GAP-F-19 fail-fast + _gcc_version 面，WB-20260926-01）

> 基线 afe6bf0（F-188 后），分支 wb/f190-esp-release-chain-20260926，永不 push。
> F 号注记：F-189 预留给补源单（WB-20260925-03），本单按开单序入册 F-190。

- **F-190 T1 / H-1 (fix, esp_runtime)**: ESP 发布链在 release 落记录处 100% 中断
  的病根修除——`_write_last_build` 只写平铺键而 `release.build_record` 只认嵌套
  `last_build.artifacts`（release.py:167），G0~G2 全绿后恒死于 "缺 hex 哈希证据"
  硬拒（WB-20260925-01 报告 §一 H-1）。修法 = 改调
  `runtime_common.update_state_entry`，写入形态与 `gcc_build.py:265-281` 逐键对齐：
  **嵌套 artifacts + 平铺键双形态**（平铺键名 hex_file/bin_file/elf_file 不变，
  verify.py:805 --no-build 回读回归钉护）；hex_file 键复用 .bin 路径（F-174 既有
  约定）；sha256 仍由 release 现场计算（hex=bin、elf 各自哈希），state 只落路径
  不落哈希，同 gcc_build 现场，零自创。发布链端到端钉：合成产物 fixture →
  `build_record` 产物含 {"hex": {"sha256": ...}}；release 主流程 mock 断到
  "hex 在场放行"（dry-run，不打真 tag）。
  - **F-174a 随此闭合（锁证据=实读源码）**：`update_state_entry` 持
    `state_write_lock`（进程内 threading.Lock + 跨进程 O_CREAT|O_EXCL lockfile
    + 陈旧回收 + finally 删锁，F-127）→ 无锁 RMW 病闭合；`save_json_file`
    .tmp + os.replace 原子替换（F-020，newline=LF F-157）→ truncate 非原子病闭合；
    `load_workspace_state_for_update` 损坏 .corrupt 隔离重建（F-019）→ 损坏清空
    病闭合；第四病（artifacts 键缺失=H-1 本体）同 commit 修除。旧行为差异如实
    登记：state 条目时间戳键 "ts"→"timestamp"（now_iso 带时区），全仓无 "ts"
    消费方（grep 取证）。
- **F-190 T2 / M-1 (fix, release+runtime_common)**: release.py G0.5 `swd_probe`
  无后端闸修除（复审带出的 verify.py 之外第五个 OpenOCD 专属动作）——
  `_esp_backend_mode` 三标记 OR 判据上收 `runtime_common.esp_backend_mode`
  **单一事实源**，verify.py 改 import+再导出（F-057 形态，调用面不变，
  T2SingleSourceTests 钉 identity 防 OR 副本）；release 消费同一原件：
  ESP 模式 → swd_probe 不执行，放行 + 可机检 skipped 痕（ctx 与发布记录
  `g0_5={status,reason}`，形态对齐 F-188 N-4 / F-150 sim skip，dry-run 输出同步
  带 g0_5=skipped）；STM32 模式逐字节不变（双向钉：照探一次/失败拦死文案原样/
  记录无 g0_5 键）。
  - **_gcc_version 同面分流**：ESP 模式不探测 arm-none-eabi-gcc，记录
    tools.gcc = "not_applicable(esp-idf project)"；IDF 版本采集系真机/环境依赖
    出范围，登记遗留（见只列不改）。
- **F-190 T3 / GAP-F-19 (fix, verify+runtime_common)**: 混配 fail-fast 落地
  （维护者裁定 2026-09-25，唤起条件=WB-20260925-01 报告落账，本单即收口票）。
  规则：三标记任一在场（判定根=esp_backend_mode，不变）→ builder、
  flash.backend、capture.backend 三键必须齐且取值在 ESP 合法集（builder=idf /
  flash.backend=esptool / capture.backend∈{uart}），否则 verify 在任何构建/烧录
  动作之前 ERROR→exit 1，文案逐条点名键+当前值（键缺席报缺省派发值）+正确配法
  示例。规则本体 `runtime_common.esp_backend_config_errors`（与判据同层单一事实），
  消费点 verify._prepare_context（load_config 之后——管线一切动作之前）。
  **四存量 ESP 工程（esp32-hello / esp32s3-hello / s3-voice / cam-eye）三键全
  显式**，经 verify._parse_args+_prepare_context 真代码路径实跑 rc=0 / problems=[]
  （零构建零烧录纯配置判定面），零存量破坏；阴性对照（真实 config 去
  capture.backend 合成于 TEMP）rc=1 文案按预期拦截。
- **F-190 夹具随动（tests/test_esp_backend_gate.py，1 处）**:
  PhysicalGateEspGateTests 的 capture_only/builder_only/flash_only 三种单标记
  主流程夹具在 fail-fast 裁定后不可达管线，改用三键齐合法 ESP 变体 ×3；断言
  实质（ESP 运行+enable=true → Popen 零调用+skipped+reason）原样保留，旧保护面
  由 test_esp_config_failfast.MixedConfigFailFastTests 以更强形态（动作前退 1）
  接管。既有断言零删零弱（金样+保持钉全程绿）。
- **钉 23 例**（tests/test_f190_release_chain.py 14 例 + tests/test_esp_config_failfast.py
  9 例）：T1① 合成 state 链路钉 ×2（build_record hex sha256 / 主流程 dry-run 放行）+
  平铺键红绿对（绿腿=--no-build 回读契约、红腿=嵌套 artifacts）+ 既有 state 存活钉；
  T2 双向闸钉 ×4（ESP 零调用+痕 / STM32 照探 / 探活失败文案 / 无 config 缺省）+
  记录面钉 ×3（g0_5 痕 / tools.gcc not_applicable / STM32 双向不变）+ 单一事实源
  identity 钉 ×2；T3 单元钉 ×5（无标记零触发 / 全配合规 / 单标记点名 / 非法值带
  当前值 / 缺席报缺省派发值）+ 主流程 fail-fast 钉 ×2 + 金比对钉 ×2（ESP 全配 /
  STM32 缺省，修前实测剔时变字段落 GOLDEN，特征钉形态）。
- **红绿三态**：基线 `Ran 1108 / OK (skipped=6)`（补 Git PATH 后与 F-188 账面
  对齐；不补则 bash 探针 8 例 skip → skipped=14，环境差异如实登记）→ 钉(红)
  `Ran 23 / FAILED (failures=8, errors=11)`（T1①/T2/T3① 全红，金样+保持钉 10 绿，
  既有 1108 零波及）→ 修后全量 `Ran 1131 / OK (skipped=6)`（+23=新钉数，
  skipped 恒 6）；ruff check 全绿；test_layering_gates 3 例绿（release 不 import
  verify 自证合规）。
- **撤销实验×3**（各精确红→还原绿，还原后 porcelain 零残留）：① 拆
  _write_last_build artifacts 键 → T1① 3 例红（平铺键钉绿）→ 复绿；
  ② 拆 G0.5 闸（一律照探）→ T2① 1 例红（STM32 双向钉绿）→ 复绿；
  ③ 拆 verify 校验 → T3① 4 subTest 红 → 复绿。
- **白名单自证**：`git diff --name-only afe6bf0...HEAD` = scripts/{esp_runtime,
  release,runtime_common,verify}.py + tests/{test_esp_backend_gate(随动),
  test_esp_config_failfast(新), test_f190_release_chain(新)}.py + CHANGELOG/README
  （docs 笔），零越界。verify.py 触面=T2 再导出 + T3 消费点（均为简报任务正文
  授权面）。
- **只列不改（P，遗留登记）**：① release.py main() 的 `load_machine()
  ["openocd_exe"]` 对 ESP 工程仍硬性要求 machine.json 含 openocd_exe 键——纯
  ESP 机器缺键会 KeyError，属 G0.5 闸后的下一个 OpenOCD 触点；② hw_lease 的
  ESP 语义——设备锁 purpose/文档以 stlink 措辞为主（F-174 起 ESP 运行同样持
  锁，行为正确但语义命名未分流）；③ IDF 版本采集（tools.idf）出范围，真机/
  环境依赖；④ esp_runtime._write_last_build 调用点仅 step_build_idf，flash/
  capture 失败路径不写 state（维持现状，--no-build 回读依赖上次成功构建语义）。
- **未完成清单**：无（T1+T2+T3 全收）。合入门禁建议=维护者真机走一次 ESP
  发布链（G0~G3 + release_audit），artifacts 端到端形态最终以真发布记录为准。

- **契约评估补账（WB-20260927-10, docs; CHANGELOG L1850 范本句式追补）**:
  本节 T1 state.json 写入形态变更（嵌套 artifacts + 平铺键双形态写入 +
  时间戳键 "ts"→"timestamp"）——消费方破坏面评估：写入为双形态增量，既有
  嵌套消费方（release.build_record）与平铺回读消费方（verify --no-build）
  均照常，"ts" 全仓零消费方（本节 grep 取证在案）；结论：**增量/只读消费，
  `toolkit_min_version` 无需上调**（契约变更三件套：本段 + 同 commit
  test_f190_release_chain 契约钉 + 此处声明）。

## F-191 — KB 消费面随动收口：gen-maps 第二事实源 + rm_lookup 人读键面（WB-20260926-02，2026-09-26）

> 事实源 = WB-20260925-01 整批复审报告 §一 M-2 / L-1 两节（病灶与复现命令照单收口）。

- **F-191 T1+T2 / M-2 (fix, gen-maps)**: `data/stm32f103-gen-maps.json`——与
  ref.json 平行的第二套 bus/IRQ 事实源，F-179 修正 ref.json 时未随动（tim_bus
  只有 TIM1=APB2、tim_irq 只有 TIM1~4），`--timer TIM9` 生成三层错代码（错①
  `RCC_APB1ENR_TIM9EN` 宏在 CMSIS 不存在 / 错② ISER 28 是 TIM2 的 / 错③
  内核时钟误走 pclk1 分支，`--pclk1` 非缺省组合下 tick 算错）。`tim_bus`/`tim_irq`
  补齐 `_relationships` 收编的全部 11 个 TIM（+TIM2~7/9/12~14），值全数 ref.json
  自身反查（F-186 纪律禁外部记忆）：tim_bus 逐键三源互证（peripherals.bus +
  _relationships.bus + RCC 使能位名的寄存器前缀，APB2ENR[19]=TIM9EN 位级取证）、
  tim_irq 逐键双源互证（rel.irq.number + peripherals.interrupts 值集）；既有
  TIM1/TIM1~4 键值一字未动。TIM8/10/11 无 `_relationships` 条目（irq 无源可证）
  不入册。类级互证钉 `tests/test_genmaps_ref_crosscheck.py` 6 例（F-179 范式
  防类不防点：_relationships 每个 TIM 必须两域有键，下一笔同类缺键必被咬；
  tim_clock_bit 位名在位性 + tim_ch_pins 对 rel.pins 随同互证，两域本单不改值）。
- **F-191 T3 (fix, gen_periph)**: `--timer` 入参收口（销 WB-05 M-2 老账）——
  未登记名此前被三连 `.get` 缺省（APB1 / 28 / f"{timer}EN"）吞成"看起来合法"
  的错码。登记集 = tim_bus ∪ tim_irq 键集（11 个，与 _relationships 收编集
  一致；不取 ref.json TIM 字面全集 14 个——TIM8/10/11 的 irq 无源可证，放行
  即生成半伪代码，违 F-103 fail-fast）。CLI 层显式校验：pwm / timer-int 消费面
  ERROR→exit 1 且合法集随文案（F-185 P-3 --baud-div 同款契约）；库态 .get 缺省
  维持 P-3 先例；`--help` 定时器说明随登记集动态化。
- **F-191 T4 / L-1 (fix, rm_lookup)**: 人读键面双脱靶收口——format_result 外设
  （:166）/ 寄存器（:182）/ `--list`（:263）三处 `description`→`desc`（数据面
  外设 desc=55/description=0、寄存器级 desc=711/description=0，"描述恒空"连同
  WB-05 M-3 旧账同笔销）；`clock_enable` 死支（0/55）改从 `_relationships` 反查
  （clock 真 → `时钟使能: APB1ENR[0] TIM2EN` 形态；EXTI 的 clock=null+clock_note
  显式豁免形态照常呈现 note 文案，F-186 纪律禁静默缺席）；JSON 模式零变化
  （回归钉）。
- **旧钉随动（2 处，非删非弱）**: tests/test_gen_periph.py 两处以 TIM9 为
  "未登记名"替身的旧钉（断言的恰是 M-2 病灶：APB1ENR_TIM9EN 假宏 + ISER 28）
  替身换 TIM99——库态 .get 缺省语义断言原样保留，TIM9 正行为由 T3 新钉接管。
- **钉 17 例**（tests/test_genmaps_ref_crosscheck.py 6 + tests/test_gen_timer_entry_gate.py
  5 + tests/test_rm_lookup_human_output.py 6）：互证 6（bus 三源 / irq 双源 /
  补齐双向 ×2 / clock_bit 在位 / ch_pins 对 rel.pins）；入口闸 5（TIM9 三处全对
  ×2 含 `--pclk1 18` 时钟路径判别 / TIM99 timer-int+pwm fail-fast / TIM2 金样）；
  人读 6（desc 三处 / 时钟使能反查 / EXTI note / JSON 回归）。
- **红绿三态**：基线 `Ran 1131 / OK (skipped=6)` → 钉(红) 12 红（互证缺键 3 +
  TIM9 错码态 2 + TIM99 无闸 2 + rm_lookup 死键 5；金样 TIM2 生成 / JSON 模式 /
  既有 4 键逐键互证 5 绿）→ 修后全量 `Ran 1148 / OK (skipped=6)`（+17=新钉数，
  skipped 恒 6）；ruff check 全绿。
- **撤销实验×2**（精确红→还原绿，sha256 逐一吻合，还原后 porcelain 零残留）：
  ① 变异枪 tim_bus.TIM9→APB1（复演 GAP-D-5）→ 互证钉精确咬中该条且双源指认
  （peripherals.TIM9.bus='APB2' + APB2ENR[19]=TIM9EN 属 APB2）→ 还原复绿；
  ② 拆 --timer 闸（条件改 if False）→ TIM99 两钉红（TIM9 生成钉不受影响——
  归 T1 管辖）→ 还原复绿。
- **白名单自证**：`git diff --name-only 5160238...HEAD` =
  data/stm32f103-gen-maps.json + scripts/{gen_periph, rm_lookup}.py +
  tests/{test_genmaps_ref_crosscheck, test_gen_timer_entry_gate,
  test_rm_lookup_human_output(均新), test_gen_periph(随动)}.py +
  CHANGELOG/README（docs 笔），零越界；ref.json 只读未触。
- **只列不改（P 面，遗留登记）**: ① gen_timer_int 向量名模板只对 TIM1 特判——
  TIM9/12/13/14 生成 `TIM9_IRQHandler` 等非 CMSIS 共享向量名（修后 ISER 位号
  已对，但按该名定义的 ISR 不会接进向量表，F-086 同族 B 类静默；TIM9~14 系
  非 C8 型外设；修需动 vec 命名逻辑 + gen-maps 增 irq name 域，出"--timer 入参
  收口一处"白名单）；② rm_lookup `--recipe` 人读路径 KeyError（format_result
  直接下标 result["peripherals"] 等 4 键，--recipe 分支构造的 dict 只带
  query/recipes，实跑实证崩；JSON 路径与 MCP 消费面不受影响，修需动
  format_result 签名或分支构造，出 T4 指定行白名单）；③ rm_lookup
  `--rel "P clock"` 对 clock=null 打印裸 None（01 报告已判化妆品级）；
  ④ T2 互证未咬出 tim_clock_bit/tim_ch_pins 历史错值（在位性/对 rel.pins 全绿）
  ——值语义深度（位号对位表 / 引脚复用多解）无独立第二源，深度对账待有源另票。
- **未完成清单**：无（T1~T4 全收）。

- **GAP-F-20 登记（维护者裁定 2026-09-26, docs）**: F-191 P 面 P-1（共享向量 TIM 的
  ISR 名生成——仅 TIM1 特判, TIM9/12/13/14 生成名非 CMSIS 实名, F-086 同族 B 类静默;
  位号面已由 F-191 修对, 余向量命名域需 gen-maps irq-name 域设计）正式入账 GAP-F-20,
  处置=暂缓, 唤起条件=样例工厂二期/非 C8 目标立项/下次动 gen-maps irq 域。README
  已知遗留同步登记。P 面其余：P-2(--recipe KeyError, 已实证)并入 F-192 杂项捆。

- **F-201 残量登记（WB-20260927-10, docs）**: 本节 T4 账面"数据面外设
  desc=55/description=0"为**键在场口径**；修复后实际态 = 33/55 非空、
  **22 外设 desc 本体为空串**（ADC3, DMA2, GPIOB, GPIOC, GPIOD, GPIOE,
  GPIOF, GPIOG, I2C2, SPI2, SPI3, TIM11, TIM12, TIM13, TIM14, TIM3, TIM4,
  TIM5, TIM7, TIM8, USART2, USART3 —— 名单与形态分布
  {'nonempty-str': 33, 'empty-str': 22} 照录 09 报告 L-1，内容见
  WB-20260927-09 报告 §一；本单开工日数据面反查逐字吻合）。WB-05 M-3
  "描述恒空"病灶在键面已销（description=0），内容面残量属化妆品级（零判据
  影响；JSON 模式与生成器不消费 desc 文案）；唤起条款：**内容补全 = 数据面
  另票**（官方锚纪律同 F-189），本单不动 data/**。

## F-192 — 护栏棘轮 + 杂项捆：全局打桩静态棘轮 + 四防御面收口（WB-20260926-03，2026-09-26）

> 事实源 = WB-20260925-01 整批复审报告 §一 L-2 / N-4 / N-5 + WB-20260926-01
> 报告 §八 P-1 + WB-20260926-02 报告 §六 P-2（五件独立小面捆一单，"护栏补全+
> 防御面收口"主题）。GAP-F-20（向量命名域）不在本单，暂缓维持。

- **F-192 T1 / L-2 (test, 全局打桩静态棘轮)**: `tests/test_stub_ratchet.py`
  （新，仿 test_py_floor 机检形态）——三护栏不对称补位：F-181 是机检、
  F-182/F-184 只是样板，GAP-F-13"按需收窄、不批量清扫"裁决自此有棘轮守。
  判据（违规 = 对全局模块对象的属性打桩）：全局模块名集 G = scripts/*.py
  顶层 import 首段并集（树内反查，F-186）− 仓内脚本模块名（scripts/<n>.py
  存在）∪ {"builtins"}；A 式字符串目标（首段 ∈ G，或 "X.Y.Z" 且 Y ∈ G——
  穿仓内引用打到全局库对象；两段式 "X.Y" 是 F-184 模块引用替换的字符串
  形态，合法）；B 式对象目标（patch.object 第一实参为 Name(id ∈ G) 或
  Attribute 链末端段 ∈ G，如 canonical 的
  `mock.patch.object(verify.subprocess, "run")`）。`mock.patch.dict`
  （保存/恢复式）不在判据面。判据边界（P 面①）：仓内共享层模块自身命名
  空间变异（`hw_lease.DEVICE_LOCK_DIR` / `verify.esp_runtime.step_capture_uart`
  族）不判违规——F-182 劫持事故类 = 全局库对象被基础设施动态查表，仓内
  模块无此暴露面；收窄属裁决变更须重建快照。**快照 157 处 / 73 键 / 38
  文件**（AST 全形态；01 报告 L-2 正则粗扫 102 处的口径差如实声明），含
  F-188 两处 canonical 与字符串式穿仓新捕获（test_verify_mainflow_retry
  `"verify.time.sleep"` ×2）。棘轮 = 真树扫描 Counter 与快照**全等**：
  新增即红（改模块引用替换式或经裁决进 EXEMPTS）、清除须同步缩快照
  （防"清了就忘"）、次数漂移红；EXEMPTS 显式豁免列表每键必带 note 禁静默
  （首例 = 本单 T3 钉驱动 release.main() 的 argv 注入 ×3——argparse 直读
  全局 sys 无仓内替换缝，全仓既有惯用形态的唯一新增）。夹具自证双枪：
  违规样例 16 必咬 / 合法样例 13 必零报（F-184 钦定形态零误杀）+ A·B 两式
  各有命中 + 真树等值 + 扫描面哨兵 + 快照总量地板 100（双锁防判据静默
  收窄）+ 自 dogfood；判定全走 AST 静态节点不依赖 import 期句柄（F-181
  句柄式假绿教训对位）。**棘轮两度咬中本单作者**（实效实证）：① T4 钉
  初稿 `mock.patch("serial.Serial")` 全局桩 → 改 patch.dict(sys.modules)
  注入假 serial（函数内 import 的引用替换哲学形态）；② T4 钉初稿
  esp_runtime.time 时钟桩（B 式漂移 5→6/4→5 被抓）→ 删除（假串口第 4 次
  readline 即抛，时钟 faking 本就不必要）。
- **F-192 T2 / P-2 (fix, rm_lookup)**: `--recipe` 人读路径 KeyError 收口——
  format_result 四键裸下标改 `.get` 缺省空列表；人读命中词出配方节、空命中
  走兜底提示、真进程 rc=0；分支构造与 JSON/MCP 面零变化（逐字段回归钉护）。
  查询词反查披露（F-186）：数据面配方共 8 条**无任何 "PWM" 命中**——02
  报告 §六-2 复现词与数据面不符，钉取 "BSRR"（GPIO Atomic output via
  BSRR/BRR）为命中面、"PWM" 为经反查证实的空命中面。
- **F-192 T3 / F-190 P-1 (fix, release)**: main() 的 `openocd_exe` 键读取
  分流——ESP 模式（esp_backend_mode，与 run_gates G0.5 闸同源判据）不读该
  键，纯 ESP 机器缺键不再裸 KeyError；STM32 模式缺键 → 友好 ERROR 点名
  machine.json `openocd_exe` 键名 + exit 1。键在场时原值透传 run_gates
  行为不变（含缺失时回退模板占位值路径；machine.example.json 实核含该键）。
  双向钉：ESP+缺键 dry-run rc=0 + `g0_5=skipped` 痕 + swd_probe boom 守闸；
  STM32+缺键 rc=1 文案含键名；STM32+有键原值透传回归。不真发布不触真机。
- **F-192 T4 / N-5 (fix, esp_runtime)**: `step_capture_uart` 的
  SerialException 路径携带已收行入账——F-003"回收部分输出"纪律补齐 uart
  异常路径（此前只做了超时路径），信封对齐 `_finish_capture_timeout` 部分
  输出账形态（lines 计数 + partial_output 截断 2000；未引 _sanitize_text——
  verify 私有且生产脚本禁 import verify，行已 decode(replace)，截断同上限）；
  status 仍 fail-closed，esp_panic 随部分输出保留（定性交 AI judge 不翻绿）；
  verify 侧错误分支拷非 _ 键入 steps.capture，部分输出自动进失败现场。
- **F-192 T5 / N-4 (fix, verify)**: `:54` 死导入收口——删 `swd_probe` 名
  （verify 主链零调用），`reset_target` 保留，noqa 注释随动（F401 不再需要）。
- **既有断言随动（1 处重指向，非删非弱）**: test_doctor SwdProbeMoveTests 的
  `assertIs(openocd_runtime.swd_probe, verify.swd_probe)` 随 T5 删名改钉
  `assertFalse(hasattr(verify, "swd_probe"))`（"死名不得回场"）——同源防
  分叉语义由 `assertIs(…, release.swd_probe)` 继续持有，断言数不减。
- **钉 20 例**（test_stub_ratchet 10 + test_rm_lookup_human_output 6 +
  test_release 3 + test_esp_runtime 1）：棘轮 10（真树等值 / 豁免显式且
  在场 / 扫描面哨兵 / 快照地板 / 自 dogfood / 全局名集地板与边界 2 /
  违规 16 必咬 / 合法 13 零报 / A·B 各有命中）；recipe 6（命中出配方节 /
  空命中兜底 / 真进程 rc / JSON 逐字段 ×2 / 钉前提反查）；release 3（ESP
  缺键不崩 / STM32 缺键友好 rc=1 / 有键透传回归）；uart 1（已收 3 行入账
  + panic 随行 + 无 _text 信封形态）。
- **红绿三态**：基线 `Ran 1148 / OK (skipped=6)`（+棘轮文件首跑 1158 全绿
  同证）→ 钉(红) 7 红（recipe 人读 3 + release 缺键 2 + uart 丢行 1 +
  doctor 死名在场 1；JSON 逐字段 / 有键透传两回归面如设计保持绿）→ 修后
  全量 `Ran 1168 / OK (skipped=6)`（+10=新钉数 6+3+1，skipped 恒 6）；
  ruff check 全绿。
- **撤销实验×4**（精确红→还原复绿）：① T1 植入枪实弹——test_zero_cov_
  finish.py 注入 `mock.patch.object(sys, "argv")` → 棘轮红且报文精确指认
  新增键 → git checkout 还原零残留（合法零报面由夹具 13 例常驻自证）；
  ②③④ T2/T3/T4 各拆修回红一次（`git stash push -- <file>` 拆修 → 红
  （T2 3 红 / T3 2 红 KeyError / T4 1 红）→ stash pop 字节还原 → 复绿）。
- **白名单自证**：`git diff --name-only 5a89ce9...HEAD` =
  scripts/{rm_lookup, release, esp_runtime, verify}.py +
  tests/{test_stub_ratchet(新), test_rm_lookup_human_output, test_release,
  test_esp_runtime, test_doctor(随动)}.py + CHANGELOG/README（docs 笔），
  零越界；data/**、hooks/**、machine.json、runtime_common.py、
  physical_gate.py、openocd_runtime.py 未触，GAP-F-20 向量命名域未触碰。
- **只列不改（P 面，遗留登记）**: ① 仓内共享层模块自身命名空间变异面
  （`mock.patch.object(hw_lease, "DEVICE_LOCK_DIR", …)` /
  `mock.patch.object(verify.esp_runtime, "step_capture_uart", …)` /
  `wb_common.TOOLKIT_ROOT` 族）在棘轮判据边界外——收窄属裁决变更，须改
  判据 + 重建快照；② `mock.patch.dict(sys.modules)` 系判据面外保存/恢复
  式，经本单 T4 钉成为"函数内 import 打桩"的推荐形态，若未来被滥用需另立
  裁决；③ 棘轮扫描面非递归 `tests/*.py` 顶层（test_py_floor N-1 同款边界，
  子目录扩展即逃逸，现树零逃逸）；④ rm_lookup `--rel "P clock"` 对
  clock=null 打印裸 None（01 报告已判化妆品级，维持原判）。
- **未完成清单**：无（T1~T5 全收）。

## F-189 — arch-facts 补源：值语义 + FSMC 位名入册（WB-20260925-03，2026-09-26）

F-179 弃登清单（WB-20260920-05 报告 §8）中"可锚部分"补源入册；源=st.com 官方
RM0008 Rev 21（2021-02）与 DS5319 Rev 18 原文（直连 567 拦截，经 web reader 通道
全文抓取，逐字引文对照表见 WB-20260925-03 报告）；`_meta.source_types` 增第四型
`web:<文档号>:<节/表号>:<页>`（钉同 commit 扩面）。全程未 push。

- **USBPRE 值语义入册**：`rcc_cfgr.cfgr_usbpre_bit.encoding` 两态
  （0=PLL clock is divided by 1.5 / 1=PLL clock is not divided，
  web:RM0008:§7.3.2:p102），seed HAL 宏双枚交叉验证一致
  （`RCC_USBCLKSOURCE_PLL_DIV1_5 == 0x00000000U` ↔ 0 态，
  stm32f1xx_hal_rcc_ex.h:392-393）。
- **SDIO PWRCTRL 四态语义入册**：`sdio.power_pwrctrl_bits.encoding` 00=Power-off
  / 01=Reserved / 10=Reserved power-up / 11=Power-on（web:RM0008:§22.9.1:p607）；
  seed 仅位置/宽度（与原锚一致），值语义无 seed 侧宏可交叉，纯 web 锚。
- **FSMC 位名新节**（`fsmc`）：BCR 15 位名 + BTR 7 位段名 + 适用范围说明
  （RM0008 §21 明言仅 high-density/XL-density，C8T6 无 FSMC，家族级参考入册）；
  语义锚 web:RM0008:§21.5.6，位名/位段逐位标注 `cmsis_crosscheck`
  （f103xg.h:5210-5317）；CPSIZE 为 seed 缺席项（0 命中）仅 web 锚。
  **F-179 弃登理由勘误**：当时"seed 未收 FSMC 位定义"系 grep 全名
  `FSMC_BCR1_MBKEN` 漏掉 `FSMC_BCRx_<名>` 通配形态——本单复核 seed 实有全套
  位定义，弃登结论按此修正（HANDOFF §5.6 矛盾记录格式）。
- **T2 引脚映射：仅提案，未落盘**：`data/pin-mapping-f103.json` 新文件格式提案
  + CAN 样本全量核实（DS5319 Table 5 LQFP48 四行：PA11/PA12 主功能态 +
  PB8/PB9 重映射态）在报告 §T2 提案，**待维护者批准后另单落盘**；
  8 项请求外设中仅 CAN 在 DS5319 器件（F103x8/xB）覆盖内，TIM5 与
  ADC3/TIM8/TIM9/SDIO/FSMC/DMA2 在其引脚表零行，仍弃登（需高密度数据手册另单）。
- **钉 5 例扩面**（test_ref_arch_facts.py，只扩不削）：web 第四型登记 /
  USBPRE 两态语义与 HAL 交叉验证标注 / PWRCTRL 四态 / FSMC 位名集合+位段
  +行号钉死（CPSIZE 不得标交叉验证）/ 适用范围说明——新条目缺
  `web:RM0008` 锚或缺语义必红。
- **红绿三态**：基线 `Ran 1168 / OK (skipped=14)` → 钉(红) 5 红
  （failures=1 + errors=4：encoding×2 / fsmc×2 / source_types 第四型缺席×1）
  → 数据后 arch-facts 模块 12/12 绿 → 全量 `Ran 1173 / OK (skipped=14)`
  （+5=新钉数，skipped 与基线恒等；简报写"skipped 恒 6"，实测基线即 14，
  系跳过型测试随工具链在场状态浮动——F-192 在场环境记 6，本机
  arm-gcc/bash/pyyaml 组合记 14，前后恒等为准）。
- **白名单自证**：`git diff --name-only 2a1e1bf...HEAD` =
  data/stm32f103-arch-facts.json + tests/test_ref_arch_facts.py +
  CHANGELOG.md + README.md，零越界；ref.json / scripts/** / hooks/** /
  examples/** / machine.json 未触；pin-mapping-f103.json 未落盘。
- **未完成清单**：T2 落盘待批（提案+样本=简报 §5 "良好"档交付）；
  TIM5/ADC3/TIM8/TIM9/SDIO/FSMC/DMA2 引脚映射弃登（源不在 DS5319 覆盖器件）。

## Unreleased — 2026-09-26（WB-05 残量入册 + GAP-F-13 口径订正，docs；对账=WB-20260926-04）

- **docs (WB-20260926-04 采纳)**: WB-05 审查残量三态对账收官——范围内 21 条 →
  已修 4（M-2/M-3/M-10/M-11/N-4 等随 F-178/191/192 销账）· 仍在 17 · 变异 0。
  经维护者批准，README 已知遗落入册两个打包条目 + Note 声明（含同号异病防呆前缀
  纪律）；GAP-F-13 计数现势口径统一为 test_stub_ratchet BASELINE（73 键/157 处/
  38 文件），98/22 与 102/23 退役史料。F-178"已闭合"账经两枚反演抽验非口头。
- **T2 提案批准注记**: F-189 的 pin-mapping 格式提案 + DS5318 授权已获维护者批准
  （2026-09-26），执行单 WB-20260927-01（F-193）在途——本注记替代 CHANGELOG F-189
  节"落盘待批"状态，F-193 收口时正式订正。

## F-193 — pin-mapping 落盘：CAN 四行入册 + 三面完备钉（WB-20260927-01，2026-09-26）

F-189 §3 格式提案（维护者 2026-09-26 批准，见上节批准注记）落地 + DS5318 授权面
处置。新档 `data/pin-mapping-f103.json`（**LQFP48/xB 封装切片**）+ 新钉
`tests/test_pin_mapping.py`（独立成测，不并入 arch-facts——F-189 §3.2 论证）。
全程未 push。

- **CAN 四行入册**：PA11=CAN_RX、PA12=CAN_TX（alternate，复位态列）+
  PB8=CAN_RX、PB9=CAN_TX（additional，AFIO 重映射态列）；source 到页级：
  `web:DS5319:§3:Table 5:p31`（PA11/PA12 行）/ `web:DS5319:§3:Table 5:p33`
  （PB8/PB9 行）。
- **锚点随 DS5319 升版订正（诚实优先）**：st.com 今日（2026-09-26）直抓为
  **Rev 20（2025-07）**，Table 5 已重排为多封装宽表（7 封装列 × Default/Remap
  两列；Rev 18 更新记录自述 "Updated Table 5"）。F-189 §2.4 三处旧锚据此订正：
  ①节号 §8→**§3**（Pinouts and pin description）；②页位 p27/p28→**p31/p33**
  （逐页脚标记核对）；③PA11/PA12 的 LQFP48 物理脚号 33/34→**32/33**（Rev 20
  Table 5 LQFP48/UFQFPN48 列 + Figure 8 引脚图双重一致，F-189 旧引文疑列读串）。
  CAN 功能/列位语义不受影响；Rev 20 表内拼写 CANRX/CANTX（同格 USART1_CTS
  保留下划线，系表内风格），入册值维持规范名 CAN_RX/CAN_TX（§5.3.17 prose 同形）。
- **T3 授权面处置（授权已用，结论=7 外设查无此脚，弃登维持）**：高密度数据
  手册实为 **DS5792**（stm32f103rc.pdf 自标识 Rev 13；简报/F-189 所称
  "DS5318 高密度手册" 系文档号误记）。DS5792 Table 5 封装列=LFBGA144/LFBGA100/
  WLCSP64/LQFP64/LQFP100/LQFP144，§2.1 逐字 "family offers devices in six
  different package types: from 64 pins to 144 pins"——**高密度无 48 脚封装**：
  ADC3=PF6-PF10、TIM8/SDIO=PC6-PC12+PD2、FSMC=PE-PG（Table 6 专表，注 11 逐字
  "For devices delivered in LQFP64 packages, the FSMC function is not
  available."）信号脚均不在 LQFP48；TIM5 信号脚（PA0-PA3，Table 5 Remap 列）
  虽在 LQFP48 存在，但无任何 HD 器件以 48 脚封装出货，官方表无 LQFP48×TIM5 行
  不硬造；DMA2 无外引脚，引脚映射维度不适用。LQFP48 切片锁定维持；source
  前缀封闭集 {DS5319, DS5318} 按简报保留（DS5792 未进集——零行入册，未来 HD
  行入册须扩集=钉面变更另单）。
- **三面钉**：①结构钉（顶层块 ∈ {_meta}∪对账常量外设集；脚条目键集恰为
  {function, column, source}；column ∈ {main, alternate, additional} 封闭集）；
  ②source 前缀钉（全形 `web:DS<号>:§<节>:Table <表>:p<页>`，DS 号限 5319/5318，
  缺/歪必红）；③行数完备钉（内嵌引文对账常量：外设→行数→sha256 行集合指纹，
  canonical=sorted("脚|功能|列位|source")——新增行不带引文=红 / 删行不动常量=红 /
  列位或出处篡改=指纹红，封闭集拦不住的语义篡改由指纹兜底）。零 mock/patch，
  不触 test_stub_ratchet 判据面（F-192 护栏零新增）。
- **红绿三态**：基线 `Ran 1173 / OK (skipped=14)`（4c8f9d2）→ 钉(红) 8 红
  （文件未落盘态，全部 FAIL 带"未落盘"指认）→ 落盘后模块 8/8 绿 + JSON-OK
  → 全量 `Ran 1181 / OK (skipped=14)`（+8=新钉数，skipped 恒等）。
- **变异自证（三枪）**：M1 PA12 column alternate→main（封闭集内合法值）→
  指纹钉红；M2 删 CAN.PB9 → 完备钉+结构钉双红；M3 PA11 source 前缀
  DS5319→DS9999 → 前缀钉红；还原字节级一致（RESTORED-BYTES-OK）后终态 OK。
- **白名单自证**：diff 仅 data/pin-mapping-f103.json + tests/test_pin_mapping.py
  + CHANGELOG.md + README.md；data/ 其余（arch-facts/ref/gen-maps）、
  scripts/**、hooks/**、examples/**、machine.json 零触碰。
- **P 面（只列不改）**：①arch-facts 与 pin-mapping 各自登记 web 型描述符
  （泛形 `web:<文档号>:<节/表号>:<页>` vs 具形 `web:DS5319:§3:Table 5:<页>`），
  统一=双档双钉随动；②test_stub_ratchet 扫描面非递归 tests/*.py 顶层
  （F-192 P-③已知边界，本单新文件在顶层、零新增桩）；③DS5319 Rev 20 表内
  拼写 CANRX/CANTX 与 prose CAN_RX/CAN_TX 并存——消费方字符串直配需注意；
  ④前缀集内 "DS5318" 的文档号语义待未来真实使用时核验（本单已证 DS5318 ≠
  F103 高密度册）；⑤DBG_CAN2_STOP(bit21) 维持 arch-facts `cr_bits_unanchored`
  弃登（F-189 §5 ⑤ 同判，本单未触）。
- **未完成清单**：多封装维度（LQFP64/100/144、WLCSP64 等）入册=结构变更，
  另单提案；RM0008 AFIO_MAPR 重映射值域（CAN 重映射 Table 34 域）未入册
  （另锚另议，F-189 §3.1 即声明不混装）。

- **GAP-F-21 登记（维护者裁定 2026-09-26, docs）**: F-193 P 面两面同册入账——
  ①pin-mapping 前缀集 DS5318→DS5792 改名/扩集(钉面变更) ②多封装维度与 arch-facts
  格式统一(结构变更)。处置=暂缓, 唤起条件=下次动 pin-mapping 域。README 已知遗留
  同步登记。出处: WB-20260927-01 报告 §7 P-1/P-3。
  **2026-09-27 ①收口（✅ F-199，WB-20260927-07）**: 前缀封闭集改名落地——
  `_ALLOWED_DS` ("5319","5318")→("5319","5792") + 回滚语义钉（DS5318 系文档号
  误记由 F-193 T3 实证结案，本节 P④ 同步结案）；rm_lookup `--pins` 消费面同单
  接线。②多封装维度仍暂缓（唤起条件不变）。

## F-194 — 生成器与数据面修复：available_on_c8 三态消费 / --pin 入口校验 / i2c 帮手自足（WB-20260927-02，2026-09-27）

WB-05 残量三笔（M-1/L-1/L-4，对账=WB-20260926-04 报告 §一）先钉后修收口。
全程未 push。

- **T1 phase_minus_one 消费 available_on_c8 三态（M-1）**：55 外设 = 30 true /
  22 false / 3 缺字段（GPIO/NVIC/SysTick），数据只读消费不改。false → 新状态
  **UNAVAILABLE**（verdict BLOCKED）——判例论证：前置闸职责是拦死路，C8 工程
  真用 TIM5 无解，WARN 面（OK_WITH_WARNINGS）等于放行白耗 HIL；且既有矩阵对
  "不在 KB"的 UNKNOWN 已判 BLOCKED，已知不可用反而放行属倒挂。recommendations
  同步给行动指向（换外设/换芯片）而非泛化"查数据手册"。is True → OK 逐字节
  不变。缺字段 → 代码内白名单封闭集 `SYSTEM_PERIPHERALS = {GPIO, NVIC, SysTick}`
  （F-186 显式豁免纪律，先例= CLOCK_EXEMPTION_SNAPSHOT）：集内 OK + detail 注记
  "system-peripheral, field absent"，集外单列 WARN 不静默；封闭集快照钉 + 数据侧
  缺字段集双向互证（第四成员入场=过设计）。main 退出码语义未动（L-2 "BLOCKED
  rc=0" 另单勿混）。
- **T2 gen_periph --pin 入口单点校验（L-1）**：`^P[A-G](1[0-5]|[0-9])$` **大写
  严格**，main() parse_args 后单点闸、走 _emit 统一 ERROR→rc=1，文案点名当前值
  与合法形态。旧三病收口：`--pin P` 裸 IndexError traceback / `--pin PA20` 与
  PA12 同半字节（CRH<<16）静默碰撞 / `--pin pa0` 直落 IOPaEN·GPIOa 垃圾寄存器名。
  小写显式拒绝不归一（显式优于隐式）；库态 pin_port/pin_num 宽松语义不动
  （F-185 P-3 CLI 收口库态宽先例）。
- **T3 i2c 帮手自足性路线 (b)（L-4）**：旧输出 8 处引用 error_chain_t /
  ERR_PLAIN(×6) / ERR_OK 而零定义零 include，且全仓无该类型定义面（幽灵契约；
  F-078 烟测 stub 恰好供定义掩盖此病），照抄即编译失败。选 (b) 降级：帮手
  `static int i2cN_write` 返回 0=OK / 负值=超时码（诊断语义注释化保留），自发射
  `#include <stdint.h>`（仿 gen_usart unistd 自足先例 F-131）。不选 (a) 自带
  typedef+宏：仓内无 error-chain 既有契约，发明 {code,msg} 结构体=伪造 ABI，
  未来真契约入场即双重定义冲突。随动三笔：test_gen_periph 断言随改（强度不减）；
  F-078 smoke stub 删 error-chain 三定义（收紧契约——引用幽灵契约的回归即编译
  红）；pclk 金矩阵 i2c 三条重基线（`_rebased_f194` 注记，沿 F-178 `_rebased`
  先例，逐字节断言强度未变）。
- **红绿三态**：基线 `Ran 1181 / OK (skipped=6)`（567164e）→ 钉(红) 12 红 +
  4 守护绿（tests/test_f194_gen_dataface.py 新文件，零 mock 不入
  test_stub_ratchet 判据面）→ 三笔逐修逐绿 → 全量 `Ran 1197 / OK (skipped=6)`
  （+16=新钉数，skipped 恒等）。
- **撤销实验×3**：T1 回退 phase_minus_one.py → 13 条 FAIL/ERROR 行（TIM5 假 OK
  复现指认在案）→ 还原绿；T2 回退 gen_periph.py → 3 红（`--pin P` IndexError
  traceback 钉精确咬中）→ 还原绿；T3 回退 gen_periph.py → 4 红（文本探针 +
  最小 stub 语法双面）→ 还原绿 + smoke 绿。（坑账：cmd 未引 `^` 被吃致
  `git show 0942538^:` 退化为显示本体 no-op 一轮，加引号重跑方为有效实验；
  实验①因钉 commit 本身即修前版而侥幸有效。）
- **金比对**：T1 GPIO/NVIC 修前修后唯一语义差 = detail 注记一行，I2C1 对照
  逐字节同；CLI 面 `-p SysTick` 因既有 `.upper()` 归一使 `SysTick` 键不可达
  （修前修后同 UNKNOWN，P 面登记）。T2 PA12/PB6 逐字节同（CLI 取证）。T3 i2c
  输出 diff 恰 = 帮手块 + include（§1-3 零漂移，IOPBEN 重复 OR 字节原样保留）。
- **白名单自证**：`git diff --name-only 567164e...HEAD` =
  scripts/{phase_minus_one, gen_periph}.py + tests/{test_f194_gen_dataface(新),
  test_zero_coverage_pure(夹具随动), test_gen_periph(断言随动),
  test_gen_syntax_smoke(stub 收紧), fixtures/pclk_golden.json(重基线)} +
  CHANGELOG.md + README.md（docs 笔），零越界；data/**（available_on_c8 只读
  消费）、verify.py / release.py / runtime_common.py / esp_runtime.py、hooks/**、
  examples/**、machine.json 未触。
- **P 面（只列不改）**：① gen_periph 其余引脚参数（--tx/--rx/--scl/--sda/
  --sck/--miso/--mosi/--nss）不在 --pin 单点闸内，小写/越界值仍直落 pin_port；
  ② gen_usart/gen_spi 用 uint8_t 等而不发射 stdint include（自足性部分缺口；
  usart 的 unistd 是 F-131 局部先例非通例）；③ i2c 输出 SCL/SDA 同端口时
  `RCC_APB2ENR_IOPBEN | RCC_APB2ENR_IOPBEN` 重复 OR（无害冗余，金样字节钉死）；
  ④ phase_minus_one CLI `.upper()` 归一使 `SysTick` 键经 CLI 不可达（库态可达，
  见金比对）；⑤ cmd_list（--list）不显示 available_on_c8 态，22 个 false 外设
  仍标 FULL 无不可用角标；⑥ phase_minus_one 其余检查（kb_coverage/
  known_issues）的 ref 字段消费面未扩（_relationships 的 pins/dma/irq 仍未被
  chip_support 消费）。
- **未完成清单**：无（T1~T3 全收；README 入册条目三笔划修 + 规避句退役随
  本 docs 笔）。

## F-195 — 健壮面修复：编码收编 / XML 净化 / 类型守卫 / SVD derivedFrom 与原子写 / stdint 自足（WB-20260927-03，2026-09-27）

WB-05 残量五笔（M-4/M-5/M-7/M-8/M-9，对账=WB-20260926-04 报告 §一）+
F-194 P-2，六件独立先钉后修收口。全程未 push，data/** 零写。

- **T1 force_utf8_streams 收编三漏网（M-4）**：hardfault/handoff_guard/
  release_audit 三脚本 main 入口调 `wb_common.force_utf8_streams()`
  （F-157 同点同款，第五处收编后的漏网家族）。cp936 子进程伪环境
  （PYTHONIOENCODING=cp936 + PYTHONUTF8=0）真子进程钉：修前 diagnosis/
  L3 note/error 中文 JSON 出 GBK 字节流父端解码即 U+FFFD 实锤，修后干净。
  修法单点（main 入口）不动任何输出形态。
- **T2 junit_xml 净化 XML 1.0 非法控制字符（M-5）**：render_xml 属性面
  （name/classname/failure_type/message）过 `_xml_safe`：#x00-#x08/
  #x0B/#x0C/#x0E-#x1F → U+FFFD。选替换非转义的论证：字符引用 `&#x01;`
  在 XML 1.0 同样非法（Char 产生式外，解析器即 ParseError），转义保不住
  合法性；U+FFFD 与管道 errors="replace" 口径一致。合法字符（含
  \t\n\r/中文）逐字节不动（金比对反向钉两侧绿）。修前脏 message 产非法
  XML 且信封 ok=True 假绿——信封 ok 语义与内容合法性重新绑定（ok=True
  蕴含落盘文件可 ET.parse）。
- **T3 evidence_export 薄型校验 fail-soft（M-7）**：render_verify_summary/
  render_release_summary 六个迭代/切片缝（results×2/records/
  captured_output/xfail_waived/boundaries/limitations）+ steps 分级 dict
  访问加 isinstance 守卫：非预期类型的真值（改坏记录）→ `_bad_type_note`
  留痕行渲染跳过，不再抛未捕获 AttributeError（CI `if: always()` 步骤
  假红根因）；main() 捕 AttributeError/TypeError 并入既有 ValueError/
  OSError 处置（exit 2）作第二道兜底。正常记录渲染逐字节不变（双渲染面
  金比对）。
- **T4 svd --periph 流式补 derivedFrom 名表解析（M-8）**：extract_single
  复用与 extract_all 同源的 `extract_peripheral(elem, name_map)` 路径
  （:173 已有能力，喂名表即可）：iterparse 单遍收名表，带 derivedFrom 的
  target 不提前 clear（基外设可能在前/在后），无 derivedFrom 维持旧流式
  早退语义。基外设不在名表 → 响亮 stderr 告警点名 derivedFrom 值，不再
  静默回空表。`--periph USART2` 与 `--all` 劈叉消失（钉：registers 全等）。
- **T5 merge_into_ref 原子写 + _meta 缺键守卫（M-9）**：截断式
  open('w')+json.dump 裸写 KB 主文件改 `wb_common.atomic_write_json`
  （F-020/F-127 基建）：dump 中途失败原文件逐字节完好（tempdir 副本
  实证：修前 set 注入半途抛错即截断损坏）。金口径=新旧输出 newline 归一
  后逐字节同——旧 open('w') 在 Windows 附带 \n→CRLF 翻译（与盘上
  ref.json 的 LF 形态相悖的偶然产物），原子写强制 LF 顺路纠偏，钉分两侧
  断言（归一逐字节同 + LF-only）。`ref["_meta"]["peripheral_count"]`
  双下标改缺键/非对象 → 显式 ValueError（修前裸 KeyError）。库态签名
  `(all_data, ref_path)->(added, total)` 不变；merge 逻辑改动全部
  tempdir 副本验证，data/stm32f103-ref.json 本体零写（sha256 前后同）。
- **T6 gen_usart/gen_spi 帮手 stdint 自足（F-194 P-2）**：usart 帮手
  _write 块（unistd 后）与 spi 帮手 transfer 前自发射
  `#include <stdint.h>`（若已含则不重复），与 gen_i2c F-194 T3 修法对齐
  （仿 F-131 unistd 自足先例）。随动（F-194 先例）：pclk 金矩阵 usart×6+
  spi×3 九条重基线（`_rebased_f195` 注记），重捕获脚本自证每条 diff 恰
  +1 行 include 其余逐字节不动；gpio/pwm/adc/timer-int/i2c/systick 18 条
  c0df0c6 原样（其它型不随动=金比对）。
- **红绿三态**：基线 `Ran 1197 / OK (skipped=6)`（4fb45f1，Git PATH 补齐
  口径）→ 钉(红) 17 红条目 + 5 反向金钉绿（tests/test_f195_robustness_misc.py
  新文件 20 例，零 mock 不入 test_stub_ratchet 判据面；
  fixtures/gen_periph_golden_f195.json 修前捕获）→ 六笔逐修逐绿 →
  全量 `Ran 1217 / OK (skipped=6)`（+20=新钉数，skipped 恒等）。
- **撤销实验×6**：每件 `git stash push -- <file>` 拆修 → 红 → pop 字节
  还原 → 复绿：T1 三文件拆 → 3 红（U+FFFD 断言咬中 GBK 乱码字节流实锤）；
  T2 拆 → 2 红（ParseError 双面，反向金钉绿）；T3 拆 → 3 红
  （AttributeError×2 ERROR + e2e traceback FAIL）；T4 拆 → 2 红（空表 +
  零告警）；T5 拆 → 3 红（截断损坏 + 裸 KeyError + CRLF）；T6 拆 →
  4 红条目（include 前置 usart+spi；最小 stub gcc 实红 spi1/spi2——
  usart 的 gcc 面被 unistd→sys/types.h 传递性覆盖系 newlib 工具链语义，
  自足性收口照做并登记 P 面）。
- **白名单自证**：`git diff --name-only 4fb45f1...HEAD`（docs 笔前）=
  scripts/{hardfault, handoff_guard, release_audit, junit_xml,
  evidence_export, svd_to_json, gen_periph}.py +
  tests/{test_f195_robustness_misc(新), fixtures/gen_periph_golden_f195.json(新),
  fixtures/pclk_golden.json(重基线)}，零越界；data/**（sha256 前后同）、
  verify.py/release.py/runtime_common.py/esp_runtime.py/phase_minus_one.py、
  hooks/**、examples/**、machine.json 未触。
- **P 面（只列不改）**：① gen_systick（uint32_t×3，:286/294/295）与
  gen_adc（uint16_t/uint32_t×3，:583/590/591）同族"用 uint 不发射 stdint"
  ——F-078 stub 预置掩盖，本单 T6 简报只授权 usart/spi，登记另修；
  ② `merge_into_ref` 的 `ref["peripherals"]` 裸下标同族（缺键 KeyError），
  本单按简报只收 _meta 面；③ atomic_write_json 失败路径残留
  `{path}.{pid}.tmp`（F-023 家族既有行为，wb_common 非本单白名单）；
  ④ usart 的 stdint 缺口在 arm-gcc/newlib 下被 unistd 传递性掩盖（gcc
  实红面仅 spi），自足收口消除该工具链耦合；⑤ T4 流式名表对带
  derivedFrom 的 target 不提前 clear——超大 SVD 单遍内存与 --all 同量级
  （语义正确性优先，现库 SVD 量级无实害）；⑥ svd merge 的
  `_rebased_f195` 与 `ref.json` 盘上 indent=1 形态无关（merge 输出一贯
  indent=2，金口径系新旧相对一致，见 T5）。
- **未完成清单**：无（T1~T6 全收；README 两入册条目划修 + 规避句退役随
  本 docs 笔）。

## F-196 — 防篡改与语义面修复：R8 手工填戳可机检 / fixed_pins 三态 / L2 豁免锚定 / gcc 探测平台化 / fixture 哈希字节直传 / 回退响亮化 / hex token 级解析（WB-20260927-04，2026-09-27）

WB-05 残量七笔（M-6/L-2/L-7/L-9/L-10/L-11 + N-3，对账=WB-20260926-04 报告
§一），语义件红线=claim 与实现对齐，两头（fail-open→fail-loud 与误伤存量）
双向钉。全程未 push，data/** 零写。

- **T1 release_audit R8 手工填戳可机检 + R6 工作树脏（M-6）**：R8
  production_approved 分支旧判据只查批准时间戳非空（手填任意值即过），与
  头注"手工改值视同篡改"承诺不符。现批准戳须留痕链（`fidelity_boundaries`
  批准注记在场——approve_record 同笔所落，注记主标收编为
  `APPROVAL_NOTE_MARK` 单一事实源）**或** git 证据在场（`git show
  HEAD:<记录>` 字节解析出同一批准戳，_git_bytes 纪律）之一：手填无链未
  入库 / 工作树改戳与入库版本不一致 → fail；合法 approve→commit 流两条
  证据天然在场。**历史语义零翻动（本件命门）**：四条真实存量
  （adc-oled v1.1.0 / toggle v1.0.0 / mpu6050 v0.5+v0.6）全部无 evidence
  字段走上方 warn 分支，新判据零接触——开单前真档预检为停件判据，实测
  零冲突故不停件。R6 增 `git status --porcelain` 检查面：已跟踪记录存在
  未提交变更 → WARN 显形不拦发布（旧病只查 ls-files 跟踪态）。
- **T2 phase_minus_one fixed_pins 三态 + BLOCKED 退出码（L-2）**：损坏/
  缺失同 return None、detail 谎报"没有占用表"（fail-open）→ 三态：
  缺失=None 文案逐字节照旧；文件在场但不可解析/非对象 →
  `FixedPinsCorrupt` 哨兵携路径，check 显态 CORRUPT（"损坏非缺失，拒绝
  放行"），与 CONFLICT/UNKNOWN/UNAVAILABLE 同级 BLOCKED（F-194 钉面上叠
  加，其钉零扰动）；main() BLOCKED → `sys.exit(1)`（旧病 rc=0，--list/
  帮助路径提前 return 不受影响）。
- **T3 handoff_guard L2 豁免锚定收窄（L-10）**：`any(p in L2_ALLOW_DIRS
  for p in parts[:-1])` 对任意深度名为 tests/fixtures 的目录全豁免
  （docs/tests/x.py 穿透）→ 收窄为仓根相对路径段前缀锚定（^tests/ 或
  ^tests$，fixtures 同），L2_ALLOW_DIRS 常量随之退役。**波及清单=空集**：
  全仓 find 实证名为 tests/fixtures 的目录仅根级 tests/ 与
  tests/fixtures/ 两处，真实存量零波及（合法存量金比对钉三例全绿）。
- **T4 release.py _gcc_version 平台化（L-7）**：配了 gcc_path 即硬拼
  `arm-none-eabi-gcc.exe`（Linux 发布机恒 unknown）→ F-164 同款
  `shutil.which` 优先（nt 自动试 PATHEXT、POSIX 查存在+可执行位），
  gcc_path 落空退 PATH，两处皆空仍 unknown 但原因入输出。nt 下 which 经
  PATHEXT 命中回传 .EXE 大写而 gcc 版本行回显 argv[0] 基名 → 基名归一
  小写保版本串逐字节（真机金值修前修后全等实锤）。ESP not_applicable
  分流面（F-190）零触碰。
- **T5 doctor fixture 哈希字节直传（L-9）**：`git show` 经
  encoding/replace 解码再 encode 回哈希（非 UTF-8 字节变 U+FFFD，漂移
  误报偏红）→ subprocess 不带 encoding，blob 原始字节直传 h.update
  （release_audit._git_bytes 同纪律）。oracle 独立计算钉：非 UTF-8
  fixture 修前哈希≠oracle、修后全等；合法 UTF-8 面解码-再编码恒等 →
  真仓 contract fixtures 金值修前修后同值（历史档案零翻动，变了即停）。
- **T6 fsd_coverage 损坏回退响亮化（L-11）**：config 损坏静默回退默认
  FSD、notes 仅 JSON 可见 → 注记文本携路径+异常类名，_print_human 非
  skipped 面逐条 [W] 响亮人读（skipped 面 notes 已以"无对账面"入
  warnings，不双印）；退出码语义不动（verdict 仍照 reconcile，对账照常出）。
  正常 cfg 人读输出逐字节不变（verbatim 金比对钉）。
- **T7 serial_send hex token 级解析（N-3）**：`replace("0x","")` 全文
  子串删除损坏 `A0xB` 类输入且 `0X` 大写不剥不对称 → 按 [\s,]+ 切分后
  逐 token 去 0[xX] 前缀（仅 token 头），段内非法字符/奇数长度 →
  bad_hex 显式拒。既有合法用例金比对逐字节（DE AD / 0xDE,0xAD / 0xab /
  AB / ZZ→None / 空→b""）；文本模式零触碰。
- **红绿三态**：基线 `Ran 1217 / OK (skipped=6)`（94544a6，Git PATH 补齐
  口径）→ 钉(红) 19 红（14 FAIL + 5 ERROR——T2 哨兵类/T4 shutil import
  尚不存在，ERROR 即病灶本体）+ 14 反向金钉/金比对绿
  （tests/test_f196_tamper_semantics.py 新文件 33 例；全局对象零置桩，
  棘轮快照零新增）→ 七笔逐修逐绿 → 全量 `Ran 1250 / OK (skipped=6)`
  （+33=新钉数，skipped 恒等）。钉面两处随修（docs 笔随附）：类 docstring
  raw 化（source_hygiene 咬中 `\s` 非法转义——机检系统正常工作）、
  ruff E731 lambda 赋值改 def。
- **撤销实验×7**：每件 `git show "<fix>^:<file>"` 整文件回退 → 拆修红 →
  `git checkout --` 还原 → 复绿 + 树净：T1 拆 → 恰 4 红；T2 拆 → 5 红
  （3F+2E，零覆盖控制组两态皆绿）；T3 拆 → 恰 2 红（既有 guard 全套
  控制组两态皆绿）；T4 拆 → 3 ERROR（F-190 控制组两态皆绿）；T5 拆 →
  恰 1 红（两条正常面金钉在修前态也绿=档案零翻动实证）；T6 拆 → 恰 1 红
  （正常面金钉双态绿）；T7 拆 → 恰 3 红（既有 payload 钉双态绿）。
- **白名单自证**：`git diff --name-only 94544a6..HEAD`（docs 笔前）=
  scripts/{release_audit, phase_minus_one, handoff_guard, release,
  doctor, fsd_coverage, serial_send}.py + tests/test_f196_tamper_
  semantics.py(新)，exclude pathspec 零输出；禁区（data/**、verify.py/
  junit_xml.py/evidence_export.py/svd_to_json.py/gen_periph.py/
  esp_runtime.py/runtime_common.py、hooks/**、examples/**、machine.json、
  既有断言零删零弱）未触。
- **P 面（只列不改）**：① T4 语义注记——gcc_path 配置无效时新形态退
  PATH 兜底（best-effort 取证面），而 F-164 gcc_build 预检是硬错误
  （构建必须用配置路径），两处语义有意不同源；② T7 token 级语义变化
  登记——制表符/混排空白现作分隔符（旧不剥 tab 即 ValueError）、孤
  "0x" token 现拒（旧产 b""）、中段 "0x" 现拒（旧静默剥除产假字节），
  皆为 fail-loud 方向；③ doctor._detect_default_branch 推断失败时漂移
  检测静默跳过（既有行为，非本单面）；④ R8 git 证据锚=HEAD blob，approve
  后未提交窗口由留痕链证据覆盖——若 approve 后又手工改戳再提交，属蓄意
  伪造（防糊涂不防蓄意边界，与 R7 同）。
- **未完成清单**：无（T1~T7 全收；README 健壮面条目划修 + Note 面划修 +
  规避句三连退役随本 docs 笔）。

- **F-197 (fix, test-CI): F-195 e2e 钉的 GITHUB_STEP_SUMMARY 隐性前提升格为双态契约**:
  F-195 合入 push (@94544a6) 后 CI 五 job 同红——test_main_end_to_end_no_traceback
  裸继承环境, GHA 步进恒带 GITHUB_STEP_SUMMARY, 被 evidence_export "env 在场优先
  step-summary、不回落 --out" 的正确语义反向咬空 (FileNotFoundError)——本地无此
  变量走回落支恒绿, 又一枚"CI 恒真环境=隐性前提"盲点 (F-176 族, F-165 平台内核
  语义族第三笔)。修: 回落支钉显式 pop 该 env; 新增对偶钉 test_step_summary_
  precedence_side 把优先语义钉成契约 (两态各有钉, 语义改动必红)。教训泛化:
  **凡真子进程测被 env 变量分流行为的代码, 夹具必须显式构造两态, 禁止裸继承
  os.environ**——"本地没这个变量"不是测试环境, 是未声明的前提。


## F-198 — 同族清尾四件：gen_systick/gen_adc stdint 自足 / merge_into_ref peripherals 裸下标 / mcp 库根闸 / atomic 失败路径清理（WB-20260927-05，2026-09-27）

F-195 P 面 P-1/P-2/P-3 + WB-05 L-8（对账=WB-20260926-04 报告 §一）四件
独立先钉后修收口；修完 WB-05 对账 21 条账面全部有终态（N-1 单会话假设
维持登记，本单不碰）。全程未 push，data/** 零触。

- **T1 gen_systick/gen_adc 块首自发射 #include <stdint.h>（F-195 T6
  同族第三/四笔，销 F-195 P-1）**：两帮手用 uint32_t/uint16_t 而从不
  发射 stdint，F-078 烟测 stub 预置恰好掩盖（照抄即编译失败）。修法=
  F-195 T6 同构：块首发射+已含不重复卫语句。钉：include 前置（平台
  无关）×2 + 无 stdint 预置最小 stub 下 gcc -fsyntax-only ×2（修前红
  因=纯 unknown type name uintN_t）+ 新形态自有金钉×2（capture-once，
  == f195 金样 +1 行块首 include 双脚本自证）。pclk 金矩阵六条
  （systick×3/adc×3）重基线（_rebased_f198 注记，重基线脚本逐条 diff
  恰 +1 行自证，首捕 \r\n 归一）；其余 21 条 c0df0c6 原样零翻动；
  adc/systick 两键移出 gen_periph_golden_f195.json（该夹具回归
  "其它型"纯集：gpio/pwm/timer-int/i2c 四键原样）。
- **T2 merge_into_ref peripherals 裸下标显式化（销 F-195 P-2）**：
  svd_to_json.py:273 `ref["peripherals"]` 对缺键骨架合成 dict 即裸
  KeyError（对 list 骨架 TypeError 深处炸）→ ref.get+isinstance 守卫
  显式 ValueError（点名键+"带空 peripherals 段的骨架或 --init 语义"
  提示，与 F-195 T5 _meta 面同式）。正常 merge 金比对逐字节不动
  （F-195 T5 原子写面四例零扰动）。
- **T3 mcp resolve_project 库根闸前置（销 WB-05 L-8）**：库根
  .workbench/config.json 系 F-015 时代残留（165 字节），"不要传工具库
  自身路径"防线凭"持有 config"漏判落空（下游 verify preflight 兜底，
  无实害语义落空）。修：resolve_project 前置 realpath+normcase 双归一
  判 TOOLKIT_ROOT（尾斜杠/"."段/大小写盘符同拒），McpToolError 点名
  "工程应有自己的 .workbench 与固件源"——不依赖残留是否在场。既有
  18 例 MCP 钉零扰动，正常工程/不存在路径行为不变；**F-015 残留本体
  零翻动**（data 面裁决，处置建议见 P 面）。
- **T4 atomic_write_json 失败路径 .tmp 清理（销 F-195 P-3，F-023 家族
  既有行为收口）**：dump/序列化中途抛错 → unlink tmp（missing_ok 语义）
  后原样 raise（except BaseException 覆盖 Ctrl-C 中途；F-133/j runtime
  侧 save_json_file 同口径——残骸毒化目录扫描类消费方且掩盖失败现场）。
  **wb_common 共享层第一单入场改，成功路径逐字节反向金钉强制**：正常写
  产物 == json.dumps(ensure_ascii=False, indent=2) UTF-8/LF 形态
  （无尾随换行），os.replace 之后语义零动。

- **红绿三态与撤销实验×4**：钉(红) commit 先行——12 例 10F+2E 全红
  实录（T1×4/T2×2/T3×5/T4×1，反向金钉×4 双态绿常绿）；修后全量
  1265 绿 skipped=6 恒等（基线 1251+14 新钉）。撤销实验：拆 T1 发射
  → 12 红（四钉组+pclk 重基线六条，其余 21 条零扰动）→还原绿；拆
  T2 守卫 → 2 红（正常面绿）→还原绿；拆 T3 闸 → 5 红（反向钉绿）
  →还原绿；拆 T4 清理 → 1 红（正常路径金钉绿——清理与成功路径隔离
  实证）→还原绿。
- **白名单自证**：git diff --name-only 96ca1ff..HEAD = scripts/
  {gen_periph, svd_to_json, mcp_server, wb_common}.py + tests/{fixtures/
  pclk_golden.json, fixtures/gen_periph_golden_f195.json,
  test_f195_robustness_misc.py, test_f198_family_tail.py(新)}，白名单外
  零输出；禁区（data/**、hooks/**、examples/**、machine.json、既有断言
  零删零弱）未触。ruff 全仓零告；打桩棘轮 10 例绿（基线零漂移）。
- **P 面（只列不改）**：① atomic_write_json 的 os.replace 失败面
  （Windows 目标被锁/盘满）tmp 仍留场——本单按简报只收 dump 路径，
  runtime 侧 F-133/j 已收、共享层该面未收，属另单面；② 库根
  .workbench/config.json（F-015 史档，165 字节）处置建议：T3 闸已不
  依赖其在场，维护者可裁决删除（清史档）或保留（无害，防线不依赖）；
  ③ gen_systick/gen_adc include 落块首而非帮手引用前（与 usart/spi
  的引用前形态不同）——两处均语法合法（GNU C 函数内 #include 原地
  展开），块首形态对"生成物整段贴入 main.c"的消费方式更直读，未强求
  同构；④ F-078 烟测 stub 预置 stdint 的掩盖面在本族第四笔后已全部
  收口，stub 本身保留（合法消费面）。
- **未完成清单**：无（T1~T4 全收；README L-8 划修随本 docs 笔）。

## F-199 — pin-mapping 消费面接线：rm_lookup --pins / GAP-F-21① 前缀集改名 / 两档互证钉（WB-20260927-07，2026-09-27）

F-193 P 面 ①③④ 兑现单：把已入册数据接上查询工具（T1）+ 钉面语义更正
（T2，GAP-F-21① 唤起条件"下次动 pin-mapping 域"由本单兑现）+ 两档防劈叉
互证（T3）。零新增数据行、data/** 零写、零触网，全程未 push。基线
`2b7465e`（三查 merge-base=master=HEAD，三值相等）。

- **T1 rm_lookup `--pins <PERIPH>` 消费面**：与 --rel/--recipe 同级互斥
  （命中即 return，分支序 --list/--recipe/--rel/--pins）；读
  `data/pin-mapping-f103.json` 为唯一事实源（共享层零改动，直接 open）。
  已入册：人读四列（脚/功能/列位/source）与 JSON rows（{pin, function,
  column, source}）逐字 == 入册值，F-193 P③ 反替换钉在场（输出禁现表内
  拼写 CANRX/CANTX，规范名 CAN_RX/CAN_TX 就是入册值）；未入册："未入册"
  显式指认 + 当前入册集（顶层块键动态导出禁硬编码，构造自证=喂不同
  dict 验 known 随动）+ CHANGELOG F-189/F-193 指路，exit 0（查询无果不是
  错误）；查询词 upper() 精确匹配禁模糊（CA 不咬 CAN）；数据档缺失/损坏
  → PinMappingError 点名文件与原因（F-198 T2 同式；load 层结构守卫：
  顶层非对象/外设块非对象/脚条目非对象皆点名），CLI rc=1 + stderr Error
  行禁裸 traceback；JSON 双形态 {query, registered, rows} /
  {query, registered, known}。测试 `tests/test_rm_lookup_pins.py` 新文件
  18 例（驱动先例 test_rm_lookup_human_output.py：真进程 subprocess +
  函数直调，零 mock/零 patch，棘轮 BASELINE 零漂移）。
- **T2 GAP-F-21① 前缀封闭集改名（钉面变更兑现）**：`tests/
  test_pin_mapping.py` `_ALLOWED_DS` ("5319","5318")→("5319","5792") +
  docstring/注释同步；新增回滚语义钉 `set(_ALLOWED_DS) == {"5319",
  "5792"}`。理据（全部在档）：F-193 T3 已证 DS5318 系文档号误记（本节
  P④"语义待核验"由本单结案），高密度册真实自标识 = DS5792
  （stm32f103rc.pdf Rev 13）；DS5318 零行入册 → 改名纯语义更正、零数据
  迁移；DS5792 今日同样零行（LQFP48 切片锁定维持——高密度无 48 脚封装），
  进集仅为未来"另册"场景预留真实文档号、堵住"引用不存在的册"的纪律洞。
  数据档 sha256 改名前后同一值（e61060f7…917af，反向金钉：QUOTE_LEDGER
  指纹与 CAN 四行全等零翻动）。
- **T3 两档互证钉（防未来劈叉，F-191 类级防线同族）**：`tests/
  test_pin_mapping.py` 模块级纯函数 `_pins_crosscheck(mapping, rel)`：
  对 X ∈ pin-mapping 外设块 ∩ _relationships 键 且 X 带 pins 边者，钉
  {"P"+port+str(pin)} 集 == pin-mapping 脚键集；真档比对环 + 一致/劈叉
  两组自建样本双态自证（劈叉样本必咬且方向可辨：rel 独有脚进清单）。
  **诚实披露**：今日交集 = ∅（CAN 在 _relationships 无键更无 pins 边；
  rel.pins 12 外设 ADC1/I2C1/I2C2/SPI1/SPI2/TIM1-4/USART1-3 无一入册
  pin-mapping）→ 恒真绿，禁 skip；另有披露钉：真档交集非空时提示重审
  恒真绿语句——它的价值在未来任何人给 CAN 补 rel 边、或给既有 rel 外设
  入册引脚行时两档劈叉必红。
- **红绿三态**：基线 `Ran 1265 / OK (skipped=6)`（2b7465e，与
  Orchestrator 实测恒等）→ 钉(红) 18 红（c87334a，--pins 未实现态全
  FAIL 带"缺 search_pins/load_pin_mapping/format_pins_result/
  run_pins_mode/PinMappingError"指认）→ 实现后全量 `Ran 1288 / OK
  (skipped=6)`（1265+18 新文件+5 新钉，skipped 恒等）。自省一笔：互斥
  契约测试初稿查询词误用零命中词 PWM（人读先例钉已证 PWM 无配方命中），
  实现 commit 改用真实命中词 BSRR——钉前提反查纪律（F-186）的执行者
  自身先踩，实录在案。
- **变异自证（三枪，字节级还原）**：枪A 数据档 CAN_RX→CANRX（2 处）→
  4 红（人读/JSON 反替换钉 + CLI rc 钉 + QUOTE_LEDGER 指纹钉）→ 还原
  sha256 复得 e61060f7…（RESTORED-BYTES-OK）；枪B `_ALLOWED_DS` 回滚
  ("5319","5318") → 恰 1 红（语义钉；其余 12 钉绿 = 改名零数据影响
  实证）→ 还原树净；枪C T3 劈叉样本喂真比对环 → 非空冲突清单
  [('USART1', [], ['PA10'])]（一致样本 [] 绿态同场实录）。
- **白名单自证**：diff 仅 scripts/rm_lookup.py + tests/test_rm_lookup_pins.py
  (新) + tests/test_pin_mapping.py + CHANGELOG.md + README.md；
  data/**（含 pin-mapping——本单零数据写）、scripts/wb_common.py、
  hooks/**、examples/**、machine.json 零触碰。ruff 全仓零告；打桩棘轮
  10 例绿（BASELINE 73 键/157 处/38 文件零漂移）。
- **P 面（只列不改）**：①`_meta.source_types` 与 `_ALLOWED_DS` 双处
  维护面——前者登记"已用型"（今仅 DS5319），后者管"允许集"，语义不同
  但扩集/另册入册时两处须同步审视；②rel.pins 的 mode 字段（I2C1 SCL=
  AF_OD 形态）与 pin-mapping 的 column（alternate/additional）是两套
  口径，CAN 若补 rel.pins 边须先裁 mode 值域再受互证钉约束；③rm_lookup
  --pins 未提供按脚反查（pin→外设）方向，消费面按需另单；④search_pins
  对 `_meta` 查询按未入册处理（显式豁免非外设块）。
- **未完成清单**：GAP-F-21② 多封装维度仍暂缓（唤起条件不变）；
  RM0008 AFIO_MAPR 重映射值域仍未入册（F-193 未完成清单延续）。

- **契约评估补账（WB-20260927-10, docs; L1850 范本句式追补）**: 本节 T1
  rm_lookup `--pins` JSON 双形态新输出（{query, registered, rows} /
  {query, registered, known}）——新增 CLI 输出面，既有 --rel/--recipe/--list
  输出零变化（JSON 回归钉在场），消费方破坏面评估 = 零；结论：**增量/只读
  消费，`toolkit_min_version` 无需上调**（契约变更三件套：本段 + 同 commit
  test_rm_lookup_pins 18 例真进程钉 + 此处声明）。

## F-200 — ESP panic 符号化随链接线：addr2line 离线解码，只加信息不改判据（WB-20260927-08，2026-09-27）

spec §4.3 "panic 检测只做文本级标记……不做符号化"（docs/specs/
2026-09-16-esp32s3-pilot-design.md:76）的后置票兑现；F-174 非目标清单
"panic 符号化"项划修（README 多 MCU 节 + 本档 F-174 节"非目标未做"追注）。
验收口径 = <local-workspace>\embedded-toolkit_F200验收口径草案_20260927.md（v0），
§6 五项拍板按建议案执行：② ROM 符号（esp-rom-elfs 在库）本票不做
（fail-soft+P 面登记）、③ ELF SHA 对账纳入（A1 提取+A5 前缀比对）、
④ Registers 行解码不做（P 面）、⑤ Phase A 硬顶 120 轮（实际约 30 轮）；
① 真机触发方式归 Phase B（09-28 板窗）。四块地基全部实锚复核（钩子
esp_runtime:81 / 上账点 verify:1023 / elf 嵌套键写入链 F-190/H-1 / 工具在库
xtensa 统一包 + esp-rom-elfs 20241011），草案引文两处行号漂移实证更正：
非目标真实锚 = README:732 + CHANGELOG:81（草案误记 727/83）；panic
markers 实为五枚（草案列三枚，另两枚 assert failed / Heap corruption
不影响本票——解析只认 Backtrace: 行）。基线 `177697c`。

- **T1 符号化面五件（scripts/esp_runtime.py，纯函数+注入，A6 零全局
  打桩）**：A1 `parse_backtrace`——只扫含 "Backtrace:" 的行（寄存器 dump
  "REG: 0x…" 形态不误捕），帧分隔容忍空格与旧版 `|<-CORRUPTED` 尾巴，
  多条 Backtrace 行按序拼接不去重，`ELF file SHA…:` 行一并提取（提取面
  独立于帧——abort 无 backtrace 但新 IDF 仍打 SHA 行的形态有专钉）；
  A2 elf 消费——state.json 嵌套 `last_build.artifacts.elf_file`
  （release.py:212 同口径，**平铺键不兜底**有专钉），缺 state/缺键/空串
  （`_write_last_build` 无 elf 产出的真实形态）/档不存在四形态 fail-soft，
  reason 理由码+点名 detail；A3 `locate_addr2line`——esp_tools_dir 下
  glob `tools/xtensa-esp-elf/*/xtensa-esp-elf/bin/`，多版本目录取版本段
  字典序最大（确定性规则，日期后缀段单调），riscv/esp32ulp 不入面；
  A4 `symbolize_frames`——**一次批量**调 `addr2line -f -i -a -p -e`，
  块序 zip 禁回显匹配（真工具 2.43.1 实测地址回显小写归一），单帧
  `??` → `{"pc","unresolved":true}` 不断链，无 DWARF（`fn at ??:?`）
  保留函数名 file/line 置 null，`(inlined by)` 链拆多帧同 pc 回显，
  `(discriminator N)` 剥离（先剥后解——否则行号被尾巴劫持），块数不齐
  补 unresolved；白名单 executable 直调无 shell=True（F-174 注入面纪律），
  成败只信 returncode（F-090）；A5 `format_symbol_box`——available 走
  stdout 解码框（帧号/pc/函数/文件:行/未解计数），SHA 漂移打"[参考级]"
  警告行（拍板③：本地 elf sha256 前缀比对，≥8 hex 下限防平凡前缀，
  漂移只降参考级不删帧）；fail-soft 走一行注记。理由码封闭集：
  no_frames / elf_missing_key / elf_not_found / no_tools_dir /
  addr2line_not_found / tool_error / internal_error（末位为编排层
  兜底，信息面异常绝不抛穿 verify 主流程）。
- **T2 verify 接线（capture uart panic 分支，上账点原位）**：result 增
  `esp_panic_symbolized`（frames + elf_path/tool + elf_sha256/
  elf_sha256_captured/elf_sha_match）；available → stdout 解码框，
  fail-soft → stderr 一行注记；旧退役提示语（"符号化解析用 idf.py
  monitor (另票)"）划修为"定性交 AI judge"。**判据链零动**：
  status/expect/judge 翻转逻辑零触碰，result 上只增不翻——既有三枚钉
  （test_esp_runtime.py:243/265 + test_verify_esp_dispatch.py:86）全量
  内零扰动即此条的机检形态。
- **红绿三态**：基线总数 1288（pytest 口径 1282 passed + skipped=6，
  `177697c`）→ 钉(红) 35 红（`1cb5d3b`，未实现态全 FAIL 带"缺
  parse_backtrace/locate_addr2line/symbolize_frames/symbolize_esp_panic/
  format_symbol_box"指认）→ 实现后总数 1323（**1317 passed + skipped=6
  恒等**，444 subtests）。自省一笔（测试侧构造错两笔，实现零返工）：
  `_mk_tools` 空版本清单时未建目录致"glob 空"形态误落 no_tools_dir 账；
  金比对例将文本 SHA 行替换为本地实算值后仍断言原 SHA_S3 常量。
- **真工具实格式探针（Phase B 风险前置消化）**：xtensa-esp-elf-addr2line
  2.43.1 对真 esp32_rev0_rom.elf（nm 取实符号）实跑三态钉：全解
  `0xA: fn at f:L` / 无 DWARF `fn at ??:?` / 未解 `?? ??:0`（**无 " at "**，
  解析器分支即按此编码）；skipUnless 装配守卫（与 hooks 探针族同式）。
  inline 单行形态按 binutils 文档面编码，真机 DWARF 实格式终判归 B。
- **白名单自证**：diff 仅 scripts/esp_runtime.py + scripts/verify.py +
  tests/test_f200_panic_symbolize.py (新) + CHANGELOG.md + README.md；
  data/**、hooks/**、examples/**、machine.json（只读消费 esp_tools_dir）、
  release.py 零触碰。ruff 全仓零告；打桩棘轮套件内绿（BASELINE 73 键/
  157 处/38 文件零漂移——新增测试仅仓内共享层 seam patch
  （esp_runtime.step_capture_uart/symbolize_esp_panic，dispatch 钉先例
  同族，P 面不计），库面假 addr2line = .bat 壳真 subprocess 吐预置映射
  零打桩）。变异自证未列（口径 §5 门禁未含此门；35 例全部行为直钉无
  恒真绿，真工具探针真档实跑）。
- **P 面（只列不改）**：①ROM 帧（复位向量类）今日形态 = `?? ??:0`
  unresolved 账，esp-rom-elfs 纳入与否=拍板②建议案不做，唤起=Phase B
  ③ 终判确认属高频痛点；②internal_error 兜底支无直钉（构造异常需打桩，
  违 A6 卫生），披露为豁免面；③`ELF file SHA…` 行正则容忍
  `SHA\w*:` 变体，实格式（空格/截断/大小写）Phase B ② 钓真格式回写；
  ④Registers 行（_MEPC/EXCVADDR…）机器解码不做（拍板④），AI judge
  读原文；⑤多 Backtrace 行不去重——若真机出现双核重复 backtrace，
  帧账按出现序全量入账（对账锚=pc 回显）。
- **P 面补两笔（WB-20260927-10 登记, 只列不改）**: ⑥SerialException 信封
  携 panic 文本时（F-192 T4 形态：串口异常且已收行含 panic 标记随失败现场
  入账）`esp_panic_symbolized` 不生成——符号化仅挂 capture 成功续体的
  panic 分支；信息完备性缺口非漏闸（"只加信息不改判据"红线无违反，panic
  标记与原文仍入账，AI judge 可读），处置 = 另票或维持（09 报告 N-1）。
  ⑦addr2line glob 首尾硬编 `.exe`（`xtensa-esp-elf-addr2line.exe`）——
  POSIX 生产面永不命中，恒 `addr2line_not_found` fail-soft（F-031 盲区在
  F-200 新面的投影，CI 绿由测试注入面掩盖：假 addr2line 走函数参数注入
  非生产 glob 消费面）；Linux 真用另票开（09 报告 N-3）。
- **Phase B 真机终判（09-27 当日板窗提前兑现，四笔全过 = F-200 销账）**：
  ①**双板真 panic**（拍板①建议案执行：esp32-hello / esp32s3-hello 各开
  临时分支 panic-f200-phaseb，app_main 解引用零 → StoreProhibited，验后
  分支已弃、树已还原 08a191d / a45a14f）——verify 全链 121.1s / 101.4s，
  符号化框 app 帧真实 `文件:行`（hello_main.c:17 / :15，正是解引用零行），
  **108/108 帧全解 ×2 板**（15s 窗内 panic→重启循环 36 次 ×3 帧，P⑤ 多
  Backtrace 行按序拼接形态真机实证）；同一颗 xtensa 统一包 addr2line
  双芯片通吃（app 帧落 flash 映射 0x4200 区、组件帧在 IRAM，elf 自识别
  target）。②**ELF file SHA 实格式钓齐（双板同形态）**：panic 期
  `ELF file SHA256: <9hex>` 为截断形态（非 64 位全量），A1 正则
  （8~64 hex）提取成功、A5 前缀比对 match=True 字节级确认（esp32:
  `89d9fd29d` / S3: `3ac907a98` 各为本地 elf sha256 九位前缀）——
  Phase A "≥8 hex 下限 + 前缀比对"设计被真机格式直接验证正确（下限若
  定 12/16 即漏）；启动期 app_init 亦打同款截断行（INFO 级，P③ 解除）。
  ③**ROM 帧终判**：两板真实 panic 的 backtrace 全部止于
  vPortTaskWrapper，**零 `??` 帧**——ROM 帧在 app panic 形态下不出现，
  拍板②（esp-rom-elfs 本票不做）维持成立，未解帧账留作唤起锚；S3 复位
  串形态 `rst:0xc (RTC_SW_CPU_RST)` 与经典板 `SW_CPU_RESET` 差异钉档。
  ④**STM32 缺省路径回归（老规矩）**：仓外实板 button-toggle 全链
  **PASS**（Build/Flash/Capture OK + FR-SYS-01/FR-KEY-01 双命中、TGL 47+
  次、92.1s）——gcc/OpenOCD/RTT/manifest 判据链零回归实证；首跑按键
  时机岔开 FR-KEY-01 未中、重跑即绿，实录在案。硬件观察一笔：CH340
  初代板长跑下 BOD 欠压复位环（`E BOD: Brownout detector was
  triggered`），panic 复现窗口受供电边际影响——环境噪音，非代码面。
  **证据 8 件**（勘误 2026-09-27：原记 10 件，目录 `ls` 实点 8——双 ESP 各
  run 全文/捕获全文/panic 块摘录 3×2 + STM32 两跑；铁律"例数实跑核对"
  对证据计数同样成立）：`<local-workspace>\embedded-toolkit_F200_PhaseB_evidence\`。
- **未完成清单**：无——Phase B 全过，F-200 销账（Phase A 三 commit
  `1cb5d3b`/`22264fb`/`e140850` + 本销账 commit；§6 拍板①亦按建议案
  执行完毕，临时分支制未落 examples/）。P 面维持只列不改：②
  internal_error 兜底无直钉（豁免面）；④Registers 行解码不做；①⑤
  ROM 帧与多行拼接两笔已由本节真机数据定性。

- **契约评估补账（WB-20260927-10, docs; L1850 范本句式追补）**: 本节 T2
  verify result 增 `esp_panic_symbolized` 增量键（frames + elf_path/tool +
  elf_sha256/elf_sha256_captured/elf_sha_match）——result 上只增不翻
  （status/judge/expect 判据链零动，既有三枚钉机检在案），消费方破坏面
  评估 = 零；结论：**增量/只读消费，`toolkit_min_version` 无需上调**
  （契约变更三件套：本段 + 同 commit test_f200_panic_symbolize 契约钉 +
  此处声明）。

## F-201 — 复审清尾捆：9hex 前缀 match 直钉 + 四账登记，修账不修实现（WB-20260927-10，2026-09-27）

> 因果链一句话：WB-20260927-09 整批复审（只读，master `5376d15`）§四 7 项
> 裁决输入 → 维护者裁决"必修 = ①9hex 直钉；登记 = ②~⑥；留档/另票 =
> desc 内容补、N-4" → 本单一钉四账兑现。实现面（判据链/函数逻辑）零动——
> 本单性质 = 修账 + 补钉，不修任何"已经对的东西"。基线 `5376d15`
> （三查 merge-base=master=HEAD 三值相等，树净）。

- **T1 钉面（test(f201)）**: 9hex 截断前缀 match 双直钉
  （tests/test_f200_panic_symbolize.py，35→37 例）——真机主形态（Phase B
  实证 `ELF file SHA256: <9hex>` 截断前缀 vs 本地全形 sha）在本单前套件内
  零直钉：既有两枚 match 钉输入等长（全形==全形 / 全形≠无关），
  startswith/==/endswith 三实现无差别，09 报告 §三 F-200 行变异重放实证
  `startswith→endswith` 回归 35 例全绿穿 CI（"意外绿"）。新钉：
  `test_sha_captured_9hex_prefix_match_true`（捕获行 = 本地 elf sha256 前
  9 hex → match=True + 解码框无 "[参考级]"）+
  `test_sha_captured_9hex_prefix_mismatch_false`（他值 9hex 前缀 →
  match=False + 框含 "[参考级]" + 帧不删）；期望值数据面反查生成
  （`_sha256_of(...)[:9]`；他值 = 前 9 hex 逐位 15 补恒非本地前缀，F-186
  禁手抄常量），零 mock 零全局 patch（棘轮零漂移）。**变异双枪红实录**
  （09 报告实证不了的洞；实现已正确，红态演示按 CONTRIBUTING 变异验证
  口径；每枪还原后 sha256 逐字节复得 `b4ccc56c…`，porcelain 只余钉文件）：
  枪① `startswith→==` → `Ran 37 / FAILED (failures=1)`，恰新 match_true
  钉红（`AssertionError: False is not True`），旧 35 例 + 新 mismatch 钉
  36 绿；枪② `startswith→endswith` → 同形态恰 1 红。mismatch 方向钉两枪
  下维持绿属预期（False 方向对 ==/endswith 不判别）——拦 ==/endswith
  回归的唯一直钉即 match_true 钉。
- **T2 账（F-191 节 append）**: desc 残量登记——账面"desc=55"订正为**键在
  场口径**，修复后实际态 33/55 非空、22 空串（名单照 09 报告 L-1），唤起
  条款"内容补全 = 数据面另票（官方锚纪律同 F-189）"；开工日数据面反查逐字
  吻合（total 55 / nonempty 33 / empty 22）。
- **T3 账+措辞**: `locate_addr2line` docstring "版本段 = 日期后缀单调"
  收窄为"同版本前缀内日期段单调 + 跨主版本位数/跨命名方案（esp-9 vs
  esp-14、esp-2022r1）字典序≠语义序 + 现网可达域实证单版本无实害（09 报告
  L-2 可达域论证）+ 扩集须先改语义比较"——纯注释行，diff 唯一 hunk 全在
  docstring 内（-1/+4），`locate_addr2line` 函数体逻辑零动（09 报告 L-2
  维持现状可辩护裁决兑现）；F-200 P 面 append ⑥SerialException 信封无
  符号化（N-1，另票或维持）⑦glob 硬编 `.exe` POSIX 生产面（N-3，F-031
  盲区投影，Linux 真用另票开）。
- **T4 账（契约三件套评估追补，L1850 范本句式）**: F-190 / F-199 / F-200
  三节各 append 一笔——state.json 双形态写入（"ts"→"timestamp"）/
  --pins JSON 双形态新输出 / `esp_panic_symbolized` 增量键，三处消费方
  破坏面评估均零、结论均为**增量/只读消费，`toolkit_min_version` 无需
  上调**（09 报告 N-2；三票契约钉均同 commit 在案，本笔补评估声明）。
- **T5 账**: README F-19x 状态清单加 F-201 摘要行（细节归本节）。
- **红绿账**: 基线 `Ran 1323 / OK (skipped=6)`（5376d15，简报口径逐字合）→
  +2 新钉全量 1325 绿 skipped 恒 6；变异双枪各恰 1 红（实录见 T1，两枪
  还原后 sha256 复得 + porcelain 只余钉文件）；打桩棘轮 10 例绿（BASELINE
  73 键/157 处/38 文件零漂移）；ruff 全仓零告。
- **白名单自证**: diff 仅 tests/test_f200_panic_symbolize.py +
  scripts/esp_runtime.py（仅 docstring 注释面，逻辑行零动）+ CHANGELOG.md
  （append 式）+ README.md（F-19x 清单一行）；data/**、verify.py、
  hooks/**、examples/**、machine.json、scripts/wb_common.py 零触碰；既有
  断言零删零弱。
- **P 面（本单钓出，只列不改）**: ①mismatch/9hex 形态下
  `elf_sha256_captured` 长度口径——截断捕获按原样 9 位入账（与
  `elf_sha256` 64 位不等长），消费方须按"前缀字符串"理解禁当全形哈希用
  （现仓内零消费方，外部门约定面）；②"[参考级]"字样双源维护面——
  format_symbol_box 模板与测试断言各持一份字面，改字样须两处同动（人读
  文案未钉死字面）；③`_ELF_SHA_RE` 下限 8 hex 与 9hex 实格式只差 1 位——
  未来若真机出现 7 hex 截断形态会静默不捕（既有专钉钉的是提取面非下限
  面），下限变动须回看 Phase B 实格式证据。
- **未完成清单**: 无（T1~T5 全收）。留档/另票归维护者既有裁决：desc 内容
  补（数据面另票）、N-1 处置、N-3 Linux 面、N-4 capsys 收编——本单未扩权。
