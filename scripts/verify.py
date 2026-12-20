#!/usr/bin/env python3
r"""
闭环验证编排器 — 一键完成 编译→分析→烧录→采集→验证

用法:
    python verify.py                        # 完整流程
    python verify.py --timeout 10           # 捕获 10 秒
    python verify.py --no-build             # 跳过编译 (用上次产物)
    python verify.py --no-flash             # 跳过烧录 (用已烧录固件)
    python verify.py --json                 # JSON 输出 (供 Claude 判断)

流程:
    1. Build   → gcc_build.py (默认 builder=gcc; idf → esp_runtime, F-174)
    2. Analyze → gcc/idf 路径直传 build metrics (无 ARMCC 知识库分析路径)
    3. Flash   → OpenOCD program (默认) | esptool (flash.backend=esptool, F-174)
    4. Capture → verify.py 内置双路: semihosting 内联会话 (默认) | rtt (capture.backend) | uart (F-174, ESP32)
    4c. Physical → OpenOCD ODR 轮询 GPIO 翻转频率 (物理层门控, 默认 skipped)
    5. Output  → 结构化 JSON 结果, Claude 对比期望判断 ✅/❌

注: Keil 构建链已于 2026-09-05 (F-067b) 从本仓退役, 其后 archive 退役桥
(keil_build / keil_analyze) 整体移除; 现行只支持 builder=gcc | idf,
其它取值在 step_build 明确报错 (不再回落失效的归档副本)。
"""

import argparse
import json
import os
import subprocess
import sys
import time
import traceback

WORKSPACE = None  # 工程根, main() 中 --project 或 cwd 向上发现后设置

# F-236: Python 3.11+ 的 -I 隐含 -P，脚本目录不再自动进 sys.path[0]；
# 显式自引导，隔离模式下也能解析同目录兄弟模块。
import sys as _sys
from pathlib import Path as _Path

_SCRIPTS_DIR = _Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in _sys.path:
    _sys.path.insert(0, str(_SCRIPTS_DIR))

from verify_backend import _finish_capture_timeout as _impl_finish_capture_timeout
from verify_backend import step_flash as _impl_step_flash
from verify_build import step_analyze  # noqa: E402  (纯函数, 直接再导出)
from verify_build import step_build as _impl_step_build
from verify_judge import (  # noqa: E402,F401
    EVIDENCE_LEVELS,
    EVIDENCE_REAL,
    EVIDENCE_SIM,
    EVIDENCE_STATIC,
    _evidence_level,
    _hardfault_trigger,
    cli_expectations,
    verify,
)
from verify_judge import _empty_capture_note as _impl_empty_capture_note

# verify 拆分 (refactor/verify-decouple-context): 纯逻辑下沉到 5 个子模块; 子模块
# **不反向 import verify**, 有副作用原语/运行时状态由下方**薄外壳**在调用点显式注入。
# 外壳读本模块同名全局 (run_py / GCC_BUILD / WORKSPACE / _JUNIT_OUT ...), 因此
# 白盒测试 mock.patch.object(verify, "<name>") 仍然生效。
from verify_preflight import (  # noqa: E402,F401
    _CONFIG_ATTESTATION,
    HIL_ORIGINS,
    BadPatternError,
    ConfigError,
    PreflightError,
    _attach_config_attestation,
    _record_config_attestation,
    _sha256_file,
    enforce_hil_origin,
    load_config,
)
from verify_preflight import (
    _fail_fast_on_bad_patterns as _impl_fail_fast_on_bad_patterns,
)
from verify_report import _build_result_str, _sanitize_text  # noqa: E402
from verify_report import _output as _impl_output
from wb_common import (
    TOOLKIT_ROOT,
    find_project_root,
    load_machine,
    toolkit_version,
    version_ok,
)


def step_build(config, builder="gcc", rebuild=False):
    """薄外壳: 读本模块运行时原语 (可被白盒 patch) 后委托 verify_build。"""
    return _impl_step_build(config, builder, rebuild,
                            run_py=run_py, gcc_build=GCC_BUILD,
                            esp_runtime=esp_runtime, workspace=WORKSPACE)


def step_flash(hex_file, config=None):
    """薄外壳: 读本模块运行时原语 (可被白盒 patch) 后委托 verify_backend。"""
    return _impl_step_flash(
        hex_file, config, workspace=WORKSPACE, esp_runtime=esp_runtime,
        openocd_target=_openocd_target, run_cmd=run_cmd,
        marker_present=marker_present, action_done_cmd=ACTION_DONE_CMD,
        openocd_cfg_error=OpenocdCfgError)


def _finish_capture_timeout(proc, result, capture_timeout, max_retries,
                            as_json, lease=None, method="semihosting",
                            tool="OpenOCD"):
    """薄外壳: 注入采集收尸依赖后委托 verify_backend。"""
    return _impl_finish_capture_timeout(
        proc, result, capture_timeout, max_retries, as_json,
        lease=lease, method=method, tool=tool,
        filter_capture_lines=_filter_capture_lines,
        sanitize_text=_sanitize_text, release_hw_lease=_release_hw_lease,
        save_failure_context=_save_failure_context, output=_output,
        workspace=WORKSPACE)


def _output(result, as_json):
    """薄外壳: 注入 attestation/audit/junit 依赖后委托 verify_report。"""
    return _impl_output(
        result, as_json,
        attach_config_attestation=_attach_config_attestation,
        attach_audit_status=_attach_audit_status,
        junit_out=_JUNIT_OUT, workspace=WORKSPACE)


def _fail_fast_on_bad_patterns(config):
    """薄外壳: 注入期望清单装载依赖后委托 verify_preflight。"""
    return _impl_fail_fast_on_bad_patterns(
        config, load_expectations=load_expectations,
        expectation_error=ExpectationError, workspace=WORKSPACE)


def _empty_capture_note(config):
    """薄外壳: 注入后端判据后委托 verify_judge。"""
    return _impl_empty_capture_note(config, esp_backend_mode=_esp_backend_mode)

def _openocd_target() -> dict:
    """F-235: exe + cfg 随工程 toolchain 分流 (替代原 _openocd_exe)。

    F-054 惰性纪律不变——import 期零 IO, machine.json 与工程 gcc 段都在
    调用时读; 缺键抛 OpenocdCfgError (step_flash 落 error 信封)。"""
    return resolve_openocd_target(load_machine(), workspace=WORKSPACE)


def _openocd_exe() -> str:
    """F-054: 原 OPENOCD_EXE 模块级常量惰性化——import 期零 IO。

    旧形态在 import 期读 machine.json，缺失时还向 stderr 吐回退警告，
    6 个测试文件被迫以注释豁免（CONTRIBUTING 禁令 #2 的存在理由之一）。
    惰性化后 import 卫生由 test_import_hygiene 钉死。

    F-235: 实体已移到 _openocd_target (exe 随 toolchain 分流), 本函数
    保留为薄包装——既有调用面与测试 patch 点 (_openocd_exe) 不消失。"""
    return _openocd_target()["exe"]

import hw_lease  # noqa: E402  (F-145: flash+capture 段机器级设备锁)
from openocd_run import (  # noqa: E402,F401  (F-163: N-3 标记共享件)
    ACTION_DONE_CMD,
    marker_present,
)
from openocd_runtime import (
    reset_target,  # noqa: E402  (F-041/F-129: 判定后复位; F-192/N-4: swd_probe 死名已删 — verify 主链零调用, G0.5 探测面归 release/doctor 直连 openocd_runtime)
)
from runtime_common import (  # noqa: E402  (F-041: doctor --json 复用共享层; F-157: now_iso 收编)  # noqa: E402,F401  (WB-20260919-06: cfg 组装单一事实源; F-235: exe+cfg 一并由该解析器给出)
    OpenocdCfgError,
    esp_backend_config_errors,  # noqa: E402  (F-190/T3: GAP-F-19 混配 fail-fast 规则单一事实源)
    now_iso,
    output_json,
    resolve_openocd_target,
)
from runtime_common import (
    esp_backend_mode as _esp_backend_mode,  # noqa: E402  (F-190/M-1: 三标记 OR 上收单一事实源, F-057 再导出形态——release G0.5 同源消费)
)

# F-147: --junit-xml 的输出路径, main() 设置; _output 是唯一出口汇点,
# 报告在出口统一落盘 (含 preflight 拒绝的早退运行)。
_JUNIT_OUT: str | None = None
import esp_runtime  # noqa: E402  (F-174: builder=idf / flash=esptool / capture=uart 三后端)
from capture_rtt import (
    step_capture_rtt as _step_capture_rtt,  # noqa: E402  (F-056: 拆分件再导出, 旧私有名保持——3 处测试钉兼容)
)
from capture_semihosting import (  # noqa: E402  (F-061: 拆分件再导出)
    SemihostingTimeout,
    run_semihosting_session,
)
from capture_sim import (  # noqa: E402  (F-150: sim 后端)
    DEFAULT_MACHINE,
    SimTimeout,
    resolve_qemu,
    run_sim_session,
)
from checkpoint_ledger import (  # noqa: E402,F401  (F-059: 拆分件再导出, 调用面不变)
    CHECKPOINT_STATUSES,
    _git_head,
    record_checkpoint,
)
from doctor import (  # noqa: E402,F401  (F-058: 拆分件再导出, 调用面不变)
    _detect_default_branch,
    _fixture_main_sha,
    _print_doctor,
    doctor_report,
    fixture_health,
    strict_exit_code,
)
from expectations import (  # noqa: E402,F401  (F-055: 拆分件再导出, verify.X 调用面不变)
    ExpectationError,
    _expect_matched,
    _forbidden_hit,
    check_forbidden_fields,
    contract_hashes,
    evaluate_expectations,
    load_expectations,
)
from failure_context import (  # noqa: E402  (F-060: 拆分件再导出, 调用面不变)
    _filter_capture_lines,
    _save_failure_context,
    resolve_capture_timeout,
)
from physical_checklist import (
    step_physical_checklist,  # noqa: E402  (F-250: 物理检查清单闸, Step 0)
)
from physical_gate import (
    step_physical_gate,  # noqa: E402  (F-057: 拆分件再导出, 同名同签名)
)
from wb_common import force_utf8_streams  # F-268: 统一 UTF-8 出口 (F-157 收编版)

GCC_BUILD = os.path.join(TOOLKIT_ROOT, "scripts", "gcc_build.py")         # 默认后端 (builder=gcc)
FEEDBACK_DB = os.path.join(TOOLKIT_ROOT, "scripts", "feedback_db.py")

# F-157: 本地 now_iso (UTC+8 硬编码) 删除, 收编 runtime_common 共享版
# (astimezone 本地时区) — 时区口径变化见 CHANGELOG。


def run_py(script: str, args: list[str], timeout: int = 120) -> dict:
    """运行 Python 脚本并解析 JSON 输出"""
    cmd = [sys.executable, script] + args
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
            timeout=timeout, cwd=WORKSPACE
        )
        stdout = result.stdout.strip()
        if stdout:
            return json.loads(stdout)
        return {"status": "error", "message": f"no output from {os.path.basename(script)}",
                "stderr": result.stderr[:500]}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": f"{os.path.basename(script)} timed out after {timeout}s"}
    except json.JSONDecodeError as e:
        return {"status": "error", "message": f"JSON parse error: {e}",
                "raw_output": result.stdout[:500] if 'result' in dir() else ""}


def run_cmd(cmd: list[str], timeout: int = 60) -> dict:
    """运行命令并返回结果"""
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
            timeout=timeout, cwd=WORKSPACE
        )
        # F-090: 判据只信 returncode — 旧版 `or 'verified' in stdout` 是
        # fail-open (OpenOCD 日志实际走 stderr, stdout 恒空; 非零退出 +
        # "not verified" 类文本会被误判成功)
        success = result.returncode == 0
        return {
            "status": "ok" if success else "error",
            "returncode": result.returncode,
            "stdout": result.stdout[-1000:],
            "stderr": result.stderr[-500:]
        }
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": f"command timed out after {timeout}s"}


# 台账写失败留痕 (2026-11-18): 台账本身不改判定, 但一次"硬件动作已发生、账却没落"
# 的运行不能当成无瑕的真机证据进发布门禁——release.py 读这个块。
_AUDIT_FAILURES: list[str] = []


def append_audit_entry(workspace: str, origin: str, step: str,
                       status: str, command: str) -> bool:
    """F-046 台账: 每次 HIL 步骤执行后追加一行 JSON 到 .workbench/state/audit.jsonl.

    append-only 写入, 单调追加, 不重写历史. 失败不阻断主流程 (台账是审计而非门禁).
    返回写入是否成功; 失败同时记入模块级 `_AUDIT_FAILURES`, 由出口
    (`_attach_audit_status`)写进 result, 供发布门禁判断。
    """
    audit_dir = os.path.join(workspace, ".workbench", "state")
    audit_path = os.path.join(audit_dir, "audit.jsonl")
    try:
        os.makedirs(audit_dir, exist_ok=True)
        entry = {
            "ts": now_iso(),
            "origin": origin,
            "step": step,
            "status": status,
            "command": command,
        }
        with open(audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return True
    except OSError as e:
        # 台账是审计而非门禁: 落盘失败不阻断主流程, stderr 告警 + 出口留痕
        print(f"[warn] audit 落盘失败: {audit_path}", file=sys.stderr)
        _AUDIT_FAILURES.append(f"{step}: {e}")
        return False


def _attach_audit_status(result: dict) -> None:
    """出口处写台账状态; 只有失败才写 (成功的运行不长这个键)。

    缺席 = 所有追加都落盘了。这跟"没有 X"的诚实口径一致: 不写
    `audit: {ok: true}` 是因为没失败就是没失败, 不需要一个恒真字段占位。
    """
    if not _AUDIT_FAILURES:
        return
    result.setdefault("audit", {
        "ok": False,
        "errors": list(_AUDIT_FAILURES),
        "note": "台账追加失败: 硬件动作与账本可能不一致, 该次证据不得直接进发布门禁",
    })


def _release_hw_lease(lease) -> None:
    """F-145: 释放设备锁 (best-effort——释放失败只告警, 不影响本次结果;
    进程退出时 OS 自动放锁兜底)。"""
    if not lease or not lease.get("ok"):
        return
    rs = hw_lease.release(lease)
    if not rs.get("ok"):
        print(f"[warn] 设备锁释放失败: {rs.get('error', '')} "
              f"(进程退出时 OS 自动放锁, 不影响本次结果)", file=sys.stderr)


# F-228/L-2 (三号复审): 层 2 外层预算的**收尾裕量** (秒)。
# 内层 OPENOCD_DIAG_BUDGET_S 只统计"3 次子进程超时 + 2 次重试间隔" (=186s),
# **不含**解释器启动、模块导入、寄存器解析与 JSON 序列化; 外层取它等号时,
# 三次全超时的最坏路径上外层仍会先杀, 拿回来的还是"verify 超时"——
# F-219 专为可辨识性加的 `[HF-DIAG-TIMEOUT]` 哨兵文本永远出不来 (该票想买的
# 东西只在"第 2、3 次尝试成功"的路径上买到了)。
# 与 release.gate1 对同类嵌套留 IDF_OUTER_MARGIN_S=120s 的做法同一纪律;
# 此处取 30s 是因为层 2 子进程的收尾面远小于构建步 (无产物落盘/无台账写回)。
HARDFAULT_OUTER_MARGIN_S = 30


def hardfault_budget_s() -> int:
    """层 2 诊断(hardfault.py)的总预算秒数, 取自其模块常量。

    F-222: verify 在这里 spawn hardfault.py 子进程, 外层 `timeout` 必须
    **罩过**被调方的总预算, 否则内层重试从未跑完就被外层掐断(F-219 只把
    186s 显式化, 却没改这里的 60 —— 错配本体在此, 四审抓出属实)。

    用 `runpy` 读常量而**不 import**: 两者都会执行模块级代码, 真正的差别
    是 runpy **不进 `sys.modules`**——不污染 import 缓存, monkeypatch 测试
    不受影响; 前提是被读模块级零 IO (F-054 保证)。读不到时退回 186 (= 3×60 + 2×3) 并在注释标明这是
    **兜底副本**, 上游改预算时须同步此处——故配了
    `test_hardfault_budget_matches_module_constant` 钉住两者一致。
    """
    try:
        import runpy
        ns = runpy.run_path(
            os.path.join(TOOLKIT_ROOT, "scripts", "hardfault.py"),
            run_name="__hf_budget_probe__")   # 非 __main__ → 不跑 main()
        val = ns.get("OPENOCD_DIAG_BUDGET_S")
        if isinstance(val, int) and val > 0:
            return val
    except Exception:
        pass
    return 186   # 兜底副本: 3×60s + 2×3s, 与 hardfault.py 同口径


def _step_durations_from(result: dict) -> tuple[list, dict]:
    """F-050 时长画像样本组装 (F-085 提取为共享 helper)。

    step_keys = 状态非 skipped/None 的实际跑过步骤; step_durations = 各步
    duration_sec (>0 才收)。原为早退路径内联逻辑 — 正常出口 F-085 补传
    step_durations 时按简报要求"复用早退组装逻辑、勿出新分叉"提取共享;
    两出口 filter 口径随之统一为严格形态 (status None 一律不收 — 真实
    运行 steps 必有 status, 行为不变)。"""
    step_keys = [k for k, v in (result.get("steps") or {}).items()
                 if isinstance(v, dict) and v.get("status") not in ("skipped", None)]
    step_durations = {}
    for k in step_keys:
        s = result["steps"].get(k, {})
        d = s.get("duration_sec")
        if isinstance(d, (int, float)) and d > 0:
            step_durations[k] = float(d)
    return step_keys, step_durations


def _record_checkpoint_early_exit(result: dict, args) -> None:
    """F-047 自审 (2026-09-03) Finding 2: 早退路径落台账.

    main() 各 sys.exit(1) 早退点 (build_failed / build_has_errors /
    flash_failed / capture_failed) 调用此函数, 让 progress 台账覆盖
    失败路径 — 不然 release audit 答不上"上次 build_failed 是哪天".

    与正常出口的 record_checkpoint 调用点不同: 早退时 result.steps
    已有部分填充, step_keys 来自已写入的 steps, step_durations
    来自已有的 duration_sec 字段.
    """
    if "WORKSPACE" not in globals() or WORKSPACE is None:
        return
    step_keys, step_durations = _step_durations_from(result)  # F-085: 共享组装
    record_checkpoint(
        workspace=WORKSPACE,
        status=result.get("status", "unknown"),
        duration_sec=result.get("elapsed_sec", 0.0),
        origin=getattr(args, "task_origin", "manual"),
        step_keys=step_keys,
        contract_hashes=result.get("contract_hashes") or {},
        step_durations=step_durations,
        gate_run=getattr(args, "gate_run", False),
    )


def _parse_args(argv=None):
    """F-160 (P1-4 拆分): argparse 装配独立函数 — main() 纯接线。"""
    parser = argparse.ArgumentParser(
        description="闭环验证 — Build → Analyze → Flash → Capture → Verify",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python verify.py                         # 完整流程 (捕获 10s)
  python verify.py --timeout 15            # 捕获 15 秒
  python verify.py --no-build              # 跳过编译
  python verify.py --no-build --no-flash   # 仅采集+验证
  python verify.py --json | jq .verdict    # JSON 输出
        """
    )
    parser.add_argument("--timeout", type=int, default=None,
                        help="采集超时秒数 (优先 config capture.duration_sec, 再默认 10)")
    parser.add_argument("--project", default=None, help="工程根目录 (默认从 cwd 向上发现)")
    parser.add_argument("--no-build", action="store_true", help="跳过编译步骤")
    parser.add_argument("--no-flash", action="store_true", help="跳过烧录步骤")
    parser.add_argument("--json", action="store_true", help="JSON 格式输出")
    parser.add_argument("--retry", type=int, default=0,
                        help="构建/烧录失败自动重试次数 (默认 0, 最大 3)")
    parser.add_argument("--retry-delay", type=int, default=2,
                        help="重试间隔秒数 (默认 2)")
    parser.add_argument("--require-tgl", action="store_true",
                        help="断言 capture 中至少 1 条 TGL 事件 (手动按键验证用, "
                             "2026-08-16 review M1 门禁; 纯 boot 验证勿用)")
    parser.add_argument("--rebuild", action="store_true",
                        help="编译前先 clean (builder=gcc|idf; 发布门禁用)")
    parser.add_argument("--gate-run", dest="gate_run", action="store_true",
                        help="发布门禁发起的运行: 跳过 feedback_db 落账")
    parser.add_argument("--doctor", action="store_true",
                        help="环境预检: 打印 toolkit/Python/machine.json 三键/gcc/openocd/"
                             "make/SWD 连通性矩阵后退出 (默认诊断报告退出码恒 0; "
                             "加 --strict 时 warn/fail 返回 1)")
    parser.add_argument("--strict", action="store_true",
                        help="--doctor 用: warn/fail 任一存在则退出 1 (真机 CI 门禁用; "
                             "默认诊断报告恒退出 0)")
    parser.add_argument("--bundle", nargs="?", const="", default=None,
                        metavar="PATH",
                        help="--doctor 用: 导出脱敏诊断包 ZIP (省略 PATH 时写 "
                             "~/.embedded-toolkit/diagnostic-bundles/)")
    parser.add_argument("--task-origin", dest="task_origin",
                        choices=list(HIL_ORIGINS), default="manual",
                        help="F-046 HIL 任务来源 (manual=手动, schedule=定时/CI, "
                             "dispatch=事件/Harness), 默认 manual")
    parser.add_argument("--require-schedule-origin",
                        dest="require_schedule_origin", action="store_true",
                        help="F-046 硬卡旗标: 开启后拒绝 task_origin=manual, "
                             "CI / release 门禁脚本默认加这个旗标")
    parser.add_argument("--lease-wait", dest="lease_wait", type=float,
                        default=0.0,
                        help="F-145: 设备锁冲突时有界等待秒数 (默认 0 = "
                             "fail-fast; 等 span 含 flash+capture 全程)")
    parser.add_argument("--junit-xml", dest="junit_xml", default=None,
                        metavar="PATH",
                        help="F-147: 另写 JUnit XML 报告到 PATH (CI 测试面板"
                             "用; preflight 拒绝 = 期望全 skipped + 一条 "
                             "preflight error; 写失败记 junit_xml_error "
                             "并拉低退出码)")
    parser.add_argument("--skip-physical", dest="skip_physical",
                        action="store_true",
                        help="F-250: 跳过物理检查清单闸 (接线未经核对)。"
                             "跳过不静默 —— steps.physical_checklist 记 "
                             "skipped_by_flag, 人读输出打 SKIPPED")

    # F-236 后续: -I/--help 在 Windows 控制台默认 cp1252 下打印中文
    # help 文本会 UnicodeEncodeError (rc=1)。argparse 直写 sys.stdout,
    # 不经 _output 的 reconfigure —— 这里提前切 UTF-8 (StringIO 等无
    # reconfigure 的流静默跳过)。
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    return parser.parse_args(argv)


def _run_doctor(args) -> None:
    """F-041: 诊断分支先于工程发现 —— doctor 不依赖 .workbench 工程。

    F-235: 显式给了工程路径 (--project, 或模块级 WORKSPACE 已钉) 时按该工程
    的 gcc.toolchain 报对应工具链 (wch 工程报 riscv-wch-elf 与 wch openocd);
    都没有时保持 arm 缺省语义 (R3)。
    F-284: `--bundle [PATH]` 额外导出脱敏诊断包 (ZIP)。"""
    report = doctor_report(workspace=args.project or WORKSPACE)
    bundle_arg = getattr(args, "bundle", None)
    if bundle_arg is not None:
        from diag_bundle import build_bundle
        report["bundle"] = build_bundle(
            report, workspace=args.project or WORKSPACE,
            output_path=bundle_arg or None)
    if args.json:
        output_json(report)
    else:
        _print_doctor(report)
    if bundle_arg is not None:
        print(f"诊断包: {report['bundle']['path']}", file=sys.stderr)
    if getattr(args, "strict", False) and strict_exit_code(report):
        sys.exit(1)


def _prepare_context(args):
    """F-160 (P1-4 拆分): 工程根发现 + 配置/版本装载。"""

    # 工程根: --project > cwd 向上发现
    global WORKSPACE
    WORKSPACE = args.project or find_project_root(os.getcwd())
    if not WORKSPACE:
        print("错误: 未找到工程根 (含 .workbench/config.json), 请在工程目录内运行或用 --project 指定",
              file=sys.stderr)
        raise PreflightError(
            "preflight_failed",
            "未找到工程根 (含 .workbench/config.json), 请在工程目录内运行或用 --project 指定")
    WORKSPACE = os.path.abspath(WORKSPACE)
    _record_config_attestation(WORKSPACE)
    _AUDIT_FAILURES.clear()   # 每次运行从零起算, 不继承上一次的失败留痕
    try:
        config = load_config(WORKSPACE)
    except ConfigError as e:
        print(f"错误: 工程配置非法: {e}", file=sys.stderr)
        raise PreflightError("preflight_failed", f"工程配置非法: {e}") from e
    # GAP-F-19 (F-190/T3, 维护者裁定 fail-fast): 三标记任一在场而三键不齐/
    # 取值非法的混配工程, 在任何构建/烧录动作之前显式报错退 1——宁可停也
    # 不许拿缺省派发面 (openocd/semihosting) 去 ESP 工程上跑 (F-188"只列
    # 不改"面的收口)。规则本体在 runtime_common (单一事实源)。
    problems = esp_backend_config_errors(config)
    if problems:
        print("错误: ESP 后端配置混配 (GAP-F-19 fail-fast): 检出 ESP 标记, "
              "但 builder / flash.backend / capture.backend 三键必须齐且"
              "取值在 ESP 合法集:", file=sys.stderr)
        for p in problems:
            print("  - " + p, file=sys.stderr)
        print('  正确配法示例: {"builder": "idf", "flash": {"backend": '
              '"esptool", "port": "COM3"}, "capture": {"backend": "uart", '
              '"port": "COM3"}}', file=sys.stderr)
        raise PreflightError(
            "preflight_failed",
            "ESP 后端配置混配 (GAP-F-19 fail-fast): 检出 ESP 标记但三键不齐/非法",
            details=problems)
    builder = config.get("builder", "gcc")   # 构建后端 (gcc | idf, 2026-08-28 默认翻转为 gcc)

    # legacy 模式没有非空断言时, 任意捕获输出都会 vacuous PASS。构建/烧录前
    # 拒绝, 避免先花硬件时间再得到一个无信息量的绿。
    manifest = os.path.join(WORKSPACE, ".workbench", "expectations.json")
    verify_cfg = config.get("verify") or {}
    if not os.path.isfile(manifest) and not getattr(args, "require_tgl", False) \
            and not verify_cfg.get("expect") \
            and not verify_cfg.get("expect_patterns"):
        print("错误: legacy 模式无任何断言 (config.verify.expect / "
              "expect_patterns 均为空, 且未加 --require-tgl) — 空断言会产生"
              " vacuous PASS, 已在构建/烧录前拒绝", file=sys.stderr)
        raise PreflightError(
            "preflight_failed",
            "legacy 模式无任何断言 (config.verify.expect / expect_patterns 均为空, 且未加 --require-tgl)")

    # F-216: 期望正则的**编译期**校验 —— 必须在任何构建/烧录之前。
    # 旧实现把 re.search 放在判定阶段 (verify()), 非法正则要等烧完板子
    # 才炸, 白烧一次且现场难归因。与上方 GAP-F-19 同属"烧录前拦住"纪律。
    # F-217: 改抛 BadPatternError 而非自行 sys.exit, 交 main() 的信封统一
    # 出口 (旧实现绕过信封, --json 下 stdout 零字节)。
    _fail_fast_on_bad_patterns(config)

    # 工具库版本检查: 工程要求的最低版本
    cfg_min = config.get("toolkit_min_version")
    if cfg_min and not version_ok(toolkit_version(), cfg_min):
        print(f"错误: 工具库版本 {toolkit_version()} 低于工程要求 {cfg_min}", file=sys.stderr)
        raise PreflightError(
            "preflight_failed",
            f"工具库版本 {toolkit_version()} 低于工程要求 {cfg_min}")

    return config, builder


def main():
    """F-216: 统一异常信封。

    三号复审转述的 A1 (异常路径绕过失败信封) 实跑复现; F-217 复审后更正如下:

      ① ESP 配置缺失 — resolve_idf_path 抛 EspConfigError, 调用链无 try。
         **F-217 L-2 更正**: 实测 ESP 三键齐备 + idf 路径不可达时, 走的是
         正常失败路径(有 status/error, error_type 为None), **不进本信封**;
         混配后端则被 GAP-F-19 提前拦掉。原写的"① 由本信封兜住"未获复现,
         信封本身仍正确, 只是这个 motivating case 站不住。
      ② --project 指错目录 — _prepare_context 只接 ConfigError, 接不住
         FileNotFoundError → 裸 traceback, `--json` 下 stdout 零字节。
         **F-217 H-4 更正**: F-216 写"退出码 0, CI 会误判成功"是错的——
         用修复前代码实跑三种变体全部 EXIT=1。真实危害是机器可读性归零,
         不是 CI 误判成功。F-216 把一个推断写成了实测结论。
      ③ 非法期望正则拖到 flash 之后才炸。**F-217 C-1 更正**: manifest
         侧本就由 load_expectations 的 E5判据在烧录前拦截, "白烧一次板子"
         在该侧不成立; 真正缺的是 legacy config.verify.expect_patterns。

    本信封的职责: 任何未捕获异常都转成 _output 的标准失败结构, 走既有
    唯一出口 (evidence 字段 + JUnit 旁路), 并补写 last_failure.json
    ——与"失败现场诚实化"的承诺对齐。③ 属校验时机问题, 见
    _fail_fast_on_bad_patterns。
    """
    force_utf8_streams()  # F-268: argparse 之前切 UTF-8 (Windows 控制台 --help 乱码)
    args = _parse_args()

    global _JUNIT_OUT
    _JUNIT_OUT = args.junit_xml

    if args.doctor:
        _run_doctor(args)
        return

    try:
        _run_pipeline(args)
    except PreflightError as e:
        _fail_with_preflight(e, args)
    except SystemExit:
        raise                       # argparse 自身的用法错误, 语义已明确
    except BaseException as e:      # noqa: BLE001 — 信封边界, 刻意兜全量
        _fail_with_envelope(e, args)


def _fail_with_preflight(exc: "PreflightError", args) -> None:
    """H-2: 预检/门禁拒绝 → 标准失败结构, 走 _output 唯一出口。

    人类可读提示已在 raise 处打到 stderr (与旧行为逐字一致); 这里只补
    --json 的 stdout、evidence/config_attestation 与 --junit-xml, 再把
    退出码原样带出 (1=预检失败, 2=设备锁/HIL 门禁拒绝)。
    """
    result = {
        "status": exc.status,
        "error": exc.message,
        "details": list(exc.details or []),
        "steps": {},
        "preflight": True,
        "evidence": "static",
    }
    _output(result, as_json=getattr(args, "json", False))
    sys.exit(exc.exit_code)


def _fail_with_envelope(exc: BaseException, args) -> None:
    """F-216: 把未捕获异常转成标准失败结果, 走 _output 唯一出口。

    刻意用 BaseException: 这里就是"什么都得接住"的边界——内核级异常
    (MemoryError / KeyboardInterrupt) 逃出去同样会让调用方拿到 traceback
    而非结构化现场, 与本仓"失败现场诚实化"承诺相悖。KeyboardInterrupt
    仍按常规语义抛给上层处理 Windows 的 Ctrl-C, 但先落现场。
    """
    if isinstance(exc, KeyboardInterrupt):
        kind, msg = "interrupted", "用户中断 (Ctrl-C)"
    else:
        kind = "internal_error"
        msg = f"{type(exc).__name__}: {exc}"
    result = {
        "status": kind,
        "error": msg,
        "steps": {},
        "error_type": type(exc).__name__,
        "traceback": traceback.format_exc(),
        "evidence": "static",      # _output 会覆写, 此处仅保键存在
    }
    # last_failure.json: 异常路径此前完全不写, Agent 无现场可读 (F-216)
    # 工程本身不可用时 (如 --project 指错目录, WORKSPACE 指向一个没有
    # .workbench/config.json 的路径), 不往那儿写现场——那等于在校验失败
    # 的目录里凭空造出 .workbench/ 结构。改落 toolkit 自己的 build 目录。
    ws = WORKSPACE
    if not ws or not os.path.isfile(os.path.join(ws, ".workbench",
                                                  "config.json")):
        ws = TOOLKIT_ROOT
    try:
        # F-217 M-2: 原先此处又写了一遍函数内 import, 而模块顶层 (:72-73)
        # 已绑定同一符号 —— 函数内 import 使 mock.patch.object(verify,
        # "_save_failure_context") 完全失效, "写现场失败不掩盖原异常"
        # 这条路径实际不可测。直接用顶层已绑定的符号。
        result["agent_hint"] = (
            "内部错误: 这是工具链或配置问题, 不是被测工程的问题。"
            "检查 --project 指向的目录是否含 .workbench/config.json, "
            "以及 machine.json 的工具链路径。完整 traceback 见本文件 "
            "traceback 字段。")
        # workspace 收的是**工程根** (_save_failure_context 内部再拼
        # .workbench/build/), 与既有三处调用点同口径。
        _save_failure_context(result, max_retries=0, capture_text="",
                              workspace=ws)
        # F-217 M-1: _save_failure_context 内部写失败是 except...pass 静默
        # 的, 故写完**复查**文件真在, 不在就不宣称路径——否则信封会在最该
        # 诚实的时候撒谎(人读分支还会照着这个不存在的路径打印"现场: ...")。
        ctx_path = os.path.join(ws, ".workbench", "build", "last_failure.json")
        if os.path.isfile(ctx_path):
            result["failure_context_path"] = ctx_path
        else:
            result["failure_context_write_failed"] = True
            result["failure_context_expected_path"] = ctx_path
    except Exception:                      # 写现场失败不得掩盖原始异常
        result["failure_context_write_failed"] = True
    print(f"错误: {msg}", file=sys.stderr)
    if isinstance(exc, KeyboardInterrupt):
        raise
    _output(result, as_json=getattr(args, "json", False))
    sys.exit(1)


def _run_pipeline(args):
    """F-160 (P1-4 拆分): 编排骨架 — 各段实现见 _prepare_context/
    _run_build_step/_run_flash_step/_run_capture_step/_run_judgement/
    _finalize_run; 行为零变更搬移 (硬验收: 全量测试零修改全绿 +
    --json 输出逐字段结构一致)。"""
    config, builder = _prepare_context(args)

    # Clamp retry
    max_retries = max(0, min(args.retry, 3))
    retry_delay = max(1, args.retry_delay)

    started_at = now_iso()
    started_ts = time.time()

    verify_cfg = config.get("verify", {})
    expect = verify_cfg.get("expect", [])
    description = verify_cfg.get("description", "")

    # 期望清单模式: .workbench/expectations.json 存在则优先,
    # 否则回退 legacy config.verify (blink/toggle 不受影响)
    try:
        expectations = load_expectations(WORKSPACE)
    except ExpectationError as e:
        print(f"错误: 期望清单非法: {e}", file=sys.stderr)
        raise PreflightError("preflight_failed", f"期望清单非法: {e}") from e
    expect_mode = "manifest" if expectations is not None else "legacy"
    # F-104 迁移告警: manifest 存在时 legacy expect/expect_patterns 整体失效
    # 曾是静默行为——工程同时持有两套期望配置时, 编辑 config.verify.expect
    # 的人得不到任何反馈, 误以为改动生效 (审计 P3 登记项)。只告警不改行为。
    if expect_mode == "manifest":
        _legacy_shadowed = (expect
                            or verify_cfg.get("expect_patterns"))
        if _legacy_shadowed:
            print("提示: .workbench/expectations.json 存在, "
                  "config.verify.expect/expect_patterns 不再生效 "
                  "(F-104 迁移告警) — 请迁移到期望清单或移除旧配置。",
                  file=sys.stderr)

    result = {
        "pipeline": "build → analyze → flash → capture → verify",
        "started_at": started_at,
        "workspace": WORKSPACE,
        "toolkit_version": toolkit_version(),
        "expect_mode": expect_mode,
        "contract_hashes": contract_hashes(WORKSPACE, expect_mode == "manifest"),
        "expect": expect,
        "description": description,
        "retry_config": {"max_retries": max_retries, "retry_delay": retry_delay},
        "steps": {}
    }

    # F-150: sim 后端在 Step 1 前就由 config 决定 — 全程无烧录无探针
    cap_backend = (config.get("capture", {}) or {}).get("backend", "semihosting")
    sim_cfg = (config.get("capture", {}) or {}).get("sim", {}) or {}
    sim_mode = (cap_backend == "sim")

    # F-250: 物理检查清单闸 —— 任何硬件动作之前, 也在花构建时间之前。
    # 判据三条: 确认过 / 清单没改过 (内容哈希) / 没过 TTL。未配置的工程
    # 不拦 (落 skipped + 原因), 让存量工程与 CI 不被一刀切打断。
    _pcl = step_physical_checklist(WORKSPACE,
                                   skip=getattr(args, "skip_physical", False),
                                   hardware_expected=not sim_mode)
    result["steps"]["physical_checklist"] = _pcl
    if _pcl.get("status") == "blocked":
        print("错误: 物理检查清单未通过 —— 这次不烧 (F-250)。", file=sys.stderr)
        print(f"  {_pcl.get('reason', '')}", file=sys.stderr)
        for _it in _pcl.get("items") or []:
            print(f"  [{_it['id']}] {_it['cat']}: {_it['text']}", file=sys.stderr)
            if _it.get("source"):
                print(f"        出处: {_it['source']}", file=sys.stderr)
        print(f"  清单: {_pcl.get('checklist_path', '?')}", file=sys.stderr)
        print("  核对接线后登记: python scripts/physical_checklist.py "
              f'--project "{WORKSPACE}" --attest --note "<确认了什么>"',
              file=sys.stderr)
        print("  确实要先跑一次未核对的: 加 --skip-physical (会记进证据)", file=sys.stderr)
        raise PreflightError(
            "physical_gate_blocked",
            str(_pcl.get("reason", "物理检查清单未通过")),
            details=[f"[{_it['id']}] {_it['cat']}: {_it['text']}"
                     for _it in (_pcl.get("items") or [])])

    hex_file, elf_file = _run_build_step(
        args, config, builder, result, max_retries, retry_delay)

    lease = _run_flash_step(args, config, result, hex_file, sim_mode,
                            max_retries, retry_delay)

    captured_text, captured_lines, capture_timeout = _run_capture_step(
        args, config, result, lease, sim_mode, cap_backend, sim_cfg,
        max_retries, elf_file)

    _run_judgement(args, config, result, captured_text, captured_lines,
                   capture_timeout, expect, description, expectations,
                   expect_mode, started_ts)

    _finalize_run(args, config, result, lease, max_retries, captured_text)


def _run_build_step(args, config, builder, result, max_retries, retry_delay):
    """Step 1-2: Build + Analyze (with retry) — 失败早退 (sys.exit) 原样保留。"""

    # ---- Step 1-2: Build + Analyze (with retry) ----
    if not args.no_build:
        build_t0 = time.time()  # F-050: step-level timing, 给 duration_profile 用
        build_attempts = []
        build_ok = False
        analyze = None   # F-008: build 循环内的分析结果, 循环后复用不再双跑
        elf_file = ""    # F-150: sim 后端内核 (gcc details.elf_file)
        for attempt in range(max_retries + 1):
            build = step_build(config, builder, rebuild=args.rebuild)
            build_info = {
                "attempt": attempt + 1,
                "status": build.get("status", "error"),
                "errors": build.get("metrics", {}).get("errors", -1),
                "warnings": build.get("metrics", {}).get("warnings", -1),
            }
            build_attempts.append(build_info)

            if build.get("status") == "ok":
                log_file = build.get("details", {}).get("log_file", "")
                hex_file = build.get("details", {}).get("hex_file", "")
                elf_file = build.get("details", {}).get("elf_file", "")  # F-150: sim 内核

                if log_file or builder in ("gcc", "idf"):
                    analyze = step_analyze(log_file, builder, build.get("metrics"))
                    if analyze.get("status") == "ok":
                        build_ok = True
                        break
                    # F-095: analyze 报 error = 编译器跑通但产物有错 → 重试
                    # 同样的源码大概率还是 error, 纯耗重试预算; break 后由
                    # 循环外的 build_has_errors 分支区分两种失败语义
                    # （此前 analyze error 继续重试 → 恒 build_failed,
                    # build_has_errors 是死分支, F-088 登记维护者拍板修复）。
                    if analyze.get("status") == "error":
                        break
            # else: retry
            if attempt < max_retries:
                time.sleep(retry_delay)

        if not build_ok:
            # F-095: analyze error = 编译器跑通但产物有错, 与"构建没跑成"
            # 语义不同 → 分别落 build_has_errors / build_failed（此前
            # analyze error 不 break, build_has_errors 恒不可达, F-088 登记）
            if analyze is not None and analyze.get("status") == "error":
                result["steps"]["build"] = {
                    "status": "build_has_errors",
                    "attempts": build_attempts,
                    "retry_count": len(build_attempts) - 1,
                }
                result["status"] = "build_has_errors"
                result["error"] = (f"Build has "
                                   f"{analyze.get('summary', {}).get('errors', 0)} error(s)")
                _save_failure_context(result, max_retries, workspace=WORKSPACE)
                _output(result, args.json)
                _record_checkpoint_early_exit(result, args)
                sys.exit(1)
            result["steps"]["build"] = {
                "status": "build_failed",
                "attempts": build_attempts,
                "retry_count": len(build_attempts) - 1,
            }
            result["status"] = "build_failed"
            result["error"] = f"Build failed after {len(build_attempts)} attempt(s)"
            # Save failure context for Agent analysis
            _save_failure_context(result, max_retries, workspace=WORKSPACE)
            _output(result, args.json)
            # F-047 自审 Finding 2: 早退路径也必须落 checkpoint
            _record_checkpoint_early_exit(result, args)
            sys.exit(1)   # 失败早退必须非零 (审计: 原先恒 0 误导脚本化调用方)

        result["steps"]["build"] = {
            "status": "ok",
            "summary": build.get("summary", ""),
            "errors": build.get("metrics", {}).get("errors", -1),
            "warnings": build.get("metrics", {}).get("warnings", -1),
            "log_file": log_file,
            "hex_file": hex_file,
            "attempts": build_attempts,
            "retry_count": len(build_attempts) - 1,
            "duration_sec": round(time.time() - build_t0, 1),  # F-050
        }

        # ---- Step 2: Analyze ----
        # F-008: 复用 build 循环内已算出的 analyze (原先某些后端曾双跑分析, 历史);
        # 循环正常 break 时 analyze 必已赋值, None 仅在异常组合下出现
        if analyze is None:
            analyze = {"status": "error"}
        result["steps"]["analyze"] = {
            "status": analyze.get("status", "error"),
            "errors": analyze.get("summary", {}).get("errors", 0),
            "warnings": analyze.get("summary", {}).get("warnings", 0),
            "matched": analyze.get("summary", {}).get("matched", 0),
            "unmatched": analyze.get("summary", {}).get("unmatched", 0),
        }
        if analyze.get("summary", {}).get("unmatched", 0) > 0:
            result["steps"]["analyze"]["review_needed"] = True
            result["steps"]["analyze"]["review_command"] = "/review:build"
            result["steps"]["analyze"]["review_note"] = (
                "One or more build errors were not found in the knowledge base. "
                "Use /review:build to run adversarial review before applying fixes."
            )
    else:
        # 从 state.json 读取上次构建产物 (gcc/idf 后端 build 时写入)
        # F-007: 无产物走 step_flash 的明确报错, 不再回落 blink 退役残留路径
        hex_file = ""
        elf_file = ""
        try:
            state_path = os.path.join(WORKSPACE, ".workbench", "state.json")
            if os.path.exists(state_path):
                with open(state_path, encoding='utf-8') as f:
                    state = json.load(f)
                hex_file = state.get("last_build", {}).get("hex_file", "")
                # F-150: sim 后端的内核 = 上次构建 elf 产物
                elf_file = (state.get("last_build", {}).get("elf_file", "")
                            or state.get("last_build", {}).get("artifacts", {})
                            .get("elf_file", ""))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            hex_file = ""   # state.json 损坏不再裸 traceback, 走无产物报错
        result["steps"]["build"] = {"status": "skipped"}
        result["steps"]["analyze"] = {"status": "skipped"}

    return hex_file, elf_file


def _run_flash_step(args, config, result, hex_file, sim_mode, max_retries,
                    retry_delay):
    """Step 3: Flash (with retry) + 设备锁获取 — 返回 lease (sim 模式为 None)。"""

    # ---- Step 3: Flash (with retry) ----
    # F-046: HIL 入口守卫 — 拒 manual 时给友好提示, exit 2 (区别于 0=成功/1=失败)
    # F-145: 机器级设备锁 — flash+capture 段全程持有, 同一探针/板子同时只被
    # 一个 verify (或 openocd_run flash/erase) 占用; 冲突方拿 resource_busy +
    # 持有者信息 fail-fast (exit 2), --lease-wait 可有界等待。
    # F-150: sim 后端不触探针 → 不持锁 (CI 可并行)。
    lease = None
    if not sim_mode:
        lease = hw_lease.acquire(
            purpose=f"verify flash+capture ({os.path.basename(WORKSPACE)})",
            workspace=WORKSPACE,
            wait=getattr(args, "lease_wait", 0.0))
        if not lease.get("ok"):
            print(f"错误: {lease.get('error', '设备锁获取失败')}", file=sys.stderr)
            raise PreflightError(
                "resource_busy", str(lease.get("error", "设备锁获取失败")),
                exit_code=2, details=[str(lease.get("holder", ""))])
    if sim_mode:
        result["steps"]["flash"] = {
            "status": "skipped",
            "reason": "F-150 sim 后端: qemu 直接加载 elf, 无烧录步骤",
        }
    elif not args.no_flash:
        flash_t0 = time.time()  # F-050: step-level timing
        # F-046 守卫 (F-050 自审发现: 此前曾误写两行同参数调用, 已删冗余)
        allowed, deny_reason = enforce_hil_origin(
            args.task_origin, args.require_schedule_origin)
        if not allowed:
            _release_hw_lease(lease)
            print(f"错误: {deny_reason}", file=sys.stderr)
            raise PreflightError("hil_origin_denied", str(deny_reason), exit_code=2)
        flash_attempts = []
        flash_ok = False
        for attempt in range(max_retries + 1):
            flash = step_flash(hex_file, config)
            # F-163 审核 Minor: message-only 错误 dict (无 hex / action_incomplete)
            # 不带 stderr/stdout——消费端必须回退读 message, 否则根因在 JSON 里隐身
            _flash_msg = (flash.get("stderr") or flash.get("stdout")
                          or flash.get("message", ""))
            flash_info = {
                "attempt": attempt + 1,
                "status": flash.get("status", "error"),
                "message": _flash_msg[-200:],
            }
            flash_attempts.append(flash_info)
            if flash.get("status") == "ok":
                flash_ok = True
                break
            if attempt < max_retries:
                time.sleep(retry_delay)

        if not flash_ok:
            result["steps"]["flash"] = {
                "status": "flash_failed",
                "attempts": flash_attempts,
                "retry_count": len(flash_attempts) - 1,
            }
            result["status"] = "flash_failed"
            result["error"] = f"Flash failed after {len(flash_attempts)} attempt(s)"
            _release_hw_lease(lease)
            _save_failure_context(result, max_retries, workspace=WORKSPACE)
            _output(result, args.json)
            # F-047 自审 Finding 2: 早退路径也必须落 checkpoint
            _record_checkpoint_early_exit(result, args)
            sys.exit(1)   # 失败早退必须非零 (审计: 原先恒 0 误导脚本化调用方)

        result["steps"]["flash"] = {
            "status": "ok",
            "message": flash.get("stderr", flash.get("stdout", ""))[-300:],
            "attempts": flash_attempts,
            "retry_count": len(flash_attempts) - 1,
            "origin": args.task_origin,   # F-046: 审计标记, release audit 一眼可辨手动 vs CI
            "duration_sec": round(time.time() - flash_t0, 1),  # F-050
        }
        # F-046: 台账落盘 (audit-only, 失败不阻断主流程)
        append_audit_entry(WORKSPACE, args.task_origin, "flash", "ok",
                           " ".join(sys.argv))
    else:
        result["steps"]["flash"] = {"status": "skipped"}

    return lease


def _run_capture_step(args, config, result, lease, sim_mode, cap_backend,
                      sim_cfg, max_retries, elf_file):
    """Step 4: Capture (semihosting 默认 | rtt | sim) — 返回 (captured_text,
    captured_lines, capture_timeout)。"""

    # ---- Step 4: Capture (semihosting 默认 | rtt | F-150 sim) ----
    # 共同原则: reset halt 确定性起点 (2026-08-16 教训), 行过滤后进 verify()
    # F-046: capture 也是 HIL 步骤 — 守卫幂等, 第二次调用也是放行结果
    # F-150: sim 后端非硬件步骤 — 不跑 HIL 守卫 (CI 免 manual 限制),
    # 不落 F-046 台账, 不持设备锁 (见 Step 3)。
    capture_t0 = time.time()  # F-050: step-level timing
    if not sim_mode:
        allowed_capture, deny_reason_capture = enforce_hil_origin(
            args.task_origin, args.require_schedule_origin)
        if not allowed_capture:
            _release_hw_lease(lease)
            print(f"错误: {deny_reason_capture}", file=sys.stderr)
            raise PreflightError("hil_origin_denied", str(deny_reason_capture), exit_code=2)
    capture_started = time.time()
    capture_timeout = resolve_capture_timeout(args.timeout, config.get("capture", {}))
    # F-016: 预告窗口 (stderr, 不污染 --json 的 stdout); 人工输入期望需知何时按键
    print(f"[capture] 采集窗 {capture_timeout}s 自烧录/复位起开启 — 含人工输入期望请全程按键",
          file=sys.stderr)
    captured_lines = []
    captured_text = ""

    if sim_mode:
        # ---- F-150: sim 后端 — qemu 直接加载 elf, 判定逻辑零改动 ----
        try:
            qemu_exe, qemu_source = resolve_qemu(sim_cfg)
            kernel = sim_cfg.get("kernel", "") or elf_file
            if not kernel:
                raise RuntimeError(
                    "sim 后端缺 elf 内核: 构建 details.elf_file 与 "
                    "config capture.sim.kernel 均不可得 (先完整构建一次)")
            if not os.path.isabs(kernel):
                kernel = os.path.join(WORKSPACE, kernel)
            if not os.path.isfile(kernel):
                raise RuntimeError(f"sim 内核不存在: {kernel}")
            stdout_sim, stderr_sim = run_sim_session(
                capture_timeout, sim_cfg.get("machine", DEFAULT_MACHINE),
                kernel, qemu_exe=qemu_exe, sim_cfg=sim_cfg,
                workspace=WORKSPACE)
        except SimTimeout as _to:
            _finish_capture_timeout(_to.proc, result, capture_timeout,
                                    max_retries, args.json, lease=lease,
                                    method="sim", tool="qemu")
        except Exception as e:
            result["steps"]["capture"] = {
                "status": "error", "method": "sim", "error": str(e)
            }
            result["status"] = "capture_failed"
            result["error"] = str(e)
            _release_hw_lease(lease)
            _save_failure_context(result, max_retries, workspace=WORKSPACE)
            _output(result, args.json)
            # F-047 自审 Finding 2: 早退路径也必须落 checkpoint
            _record_checkpoint_early_exit(result, args)
            sys.exit(1)   # 失败早退必须非零 (审计: 原先恒 0 误导脚本化调用方)
        captured_lines = _filter_capture_lines(stdout_sim + stderr_sim)
        captured_text = "\n".join(captured_lines)
        result["steps"]["capture"] = {
            "status": "ok",
            "method": "sim",
            "machine": sim_cfg.get("machine", DEFAULT_MACHINE),
            "kernel": os.path.relpath(kernel, WORKSPACE).replace(os.sep, "/"),
            "qemu_source": qemu_source,
            "timeout_sec": capture_timeout,
            "lines": len(captured_lines),
            "duration_sec": round(time.time() - capture_t0, 1),
            "origin": args.task_origin,   # 溯源一致; sim 非 HIL 不落台账
        }
    elif cap_backend == "rtt":
        cap = _step_capture_rtt(capture_timeout, config.get("capture", {}), WORKSPACE)
        if cap.get("status") != "ok":
            result["steps"]["capture"] = {
                k: v for k, v in cap.items() if not k.startswith("_")
            }
            result["status"] = "capture_failed"
            result["error"] = cap.get("error", "rtt capture failed")
            _release_hw_lease(lease)
            _save_failure_context(result, max_retries, workspace=WORKSPACE)
            _output(result, args.json)
            # F-047 自审 Finding 2: 早退路径也必须落 checkpoint
            _record_checkpoint_early_exit(result, args)
            sys.exit(1)   # 失败早退必须非零 (审计: 原先恒 0 误导脚本化调用方)
        captured_text = cap.pop("_text", "")
        captured_lines = [ln for ln in captured_text.splitlines() if ln.strip()]
        cap["origin"] = args.task_origin   # F-046: 审计标记
        cap["duration_sec"] = round(time.time() - capture_t0, 1)  # F-050
        result["steps"]["capture"] = cap
        # F-046: 台账落盘 (RTT 后端独立标记 origin, release audit 可按 origin 聚合)
        append_audit_entry(WORKSPACE, args.task_origin, "capture", "ok",
                           " ".join(sys.argv))
    elif cap_backend == "uart":
        # F-174: ESP32 UART 采集 (esptool 复位 → pyserial 定时窗) — 契约同 rtt 分支
        cap = esp_runtime.step_capture_uart(
            capture_timeout, config.get("capture", {}), WORKSPACE,
            idf_cfg=config.get("idf", {}) or {})
        if cap.get("status") != "ok":
            result["steps"]["capture"] = {
                k: v for k, v in cap.items() if not k.startswith("_")
            }
            result["status"] = "capture_failed"
            result["error"] = cap.get("error", "uart capture failed")
            _release_hw_lease(lease)
            _save_failure_context(result, max_retries, workspace=WORKSPACE)
            _output(result, args.json)
            # F-047 自审 Finding 2: 早退路径也必须落 checkpoint
            _record_checkpoint_early_exit(result, args)
            sys.exit(1)   # 失败早退必须非零 (审计: 原先恒 0 误导脚本化调用方)
        captured_text = cap.pop("_text", "")
        captured_lines = [ln for ln in captured_text.splitlines() if ln.strip()]
        cap["origin"] = args.task_origin   # F-046: 审计标记
        cap["duration_sec"] = round(time.time() - capture_t0, 1)  # F-050
        result["steps"]["capture"] = cap
        if cap.get("esp_panic"):
            # ESP panic 文本标记上账 (spec §4.3); 4b 的 HardFault 归因链是
            # Cortex-M 专属 (CFSR/OpenOCD 寄存器), 对 ESP 文本天然不触发。
            # F-200: panic 随链离线符号化 (spec §4.3 后置票) — 只加信息
            # 不改判据 (status/judge/expect 零动); 全链 fail-soft 不抛穿。
            result["esp_panic"] = True
            print("[capture] 检出 ESP panic 文本标记 — 定性交 AI judge",
                  file=sys.stderr)
            sym = esp_runtime.symbolize_esp_panic(captured_text, WORKSPACE)
            result["esp_panic_symbolized"] = sym
            if sym.get("available"):
                print(esp_runtime.format_symbol_box(sym))
            else:
                print(f'[capture] ESP panic 符号化不可用 ({sym.get("reason", "?")}) — 原文 '
                      f'backtrace 已随捕获文本入账',
                      file=sys.stderr)
        append_audit_entry(WORKSPACE, args.task_origin, "capture", "ok",
                           " ".join(sys.argv))
    else:
        # 直接调 OpenOCD: init → reset halt → semihosting enable → resume → sleep → halt → shutdown
        # 这是手工验证过的可靠方式（曾有独立 openocd_semihosting.py，F-028 删除，git 史可回放）
        # reset halt: 确定性起点 — 目标可能停在上一会话的 BKPT 冻结处 (printf 中途)
        # 或 boot 中段 (I2C2 BUSY 等待), 仅 halt 续跑会得到不完整 boot 输出 (2026-08-16 教训)
        # cmd 构建与 Popen/communicate 已下沉 capture_semihosting (F-061);
        # 超时收尸留守: _finish_capture_timeout 携带 proc 完成 F-003 归因链
        try:
            stdout, stderr = run_semihosting_session(capture_timeout, WORKSPACE)
            captured_lines = _filter_capture_lines(stdout + stderr)

        except SemihostingTimeout as _to:
            _finish_capture_timeout(_to.proc, result, capture_timeout,
                                    max_retries, args.json, lease=lease)
        except Exception as e:
            result["steps"]["capture"] = {
                "status": "error", "method": "semihosting", "error": str(e)
            }
            result["status"] = "capture_failed"
            result["error"] = str(e)
            _release_hw_lease(lease)
            _save_failure_context(result, max_retries, workspace=WORKSPACE)
            _output(result, args.json)
            # F-047 自审 Finding 2: 早退路径也必须落 checkpoint
            _record_checkpoint_early_exit(result, args)
            sys.exit(1)   # 失败早退必须非零 (审计: 原先恒 0 误导脚本化调用方)

        captured_text = "\n".join(captured_lines)
        capture_elapsed = time.time() - capture_started

        result["steps"]["capture"] = {
            "status": "ok",
            "method": "semihosting",
            "timeout_sec": capture_timeout,
            "lines": len(captured_lines),
            "duration_sec": round(capture_elapsed, 1),
            "raw_length": len(captured_text),
            "origin": args.task_origin,   # F-046: 审计标记
        }
        result["steps"]["capture"]["duration_sec"] = round(
            time.time() - capture_t0, 1)  # F-050: 含守卫 + OpenOCD 全部耗时
        # F-046: 台账落盘 (semihosting 后端, 同上)
        append_audit_entry(WORKSPACE, args.task_origin, "capture", "ok",
                           " ".join(sys.argv))

    _propagate_capture_metadata(result)
    return captured_text, captured_lines, capture_timeout


def _propagate_capture_metadata(result: dict) -> dict:
    """Phase 2: 把采集段的人工介入标记提升到最终结果元数据。

    `steps.capture` 由 esp_runtime 在 mux 采集窗内检出 human 写入时置位;
    这里提升到顶层, 让 release/审计/消费方无需下钻即可看到
    "本次证据混入了人工触发输出"。
    """
    cap = (result.get("steps") or {}).get("capture") or {}
    if "human_intervention" in cap:
        result["human_intervention"] = bool(cap["human_intervention"])
        sid = cap.get("human_session_id")
        if sid:
            result["human_session_id"] = sid
    if "human_write_count" in cap:
        result["human_write_count"] = cap["human_write_count"]
    if cap.get("capture_session_id"):
        result["capture_session_id"] = cap["capture_session_id"]
    return result


def _run_judgement(args, config, result, captured_text, captured_lines,
                   capture_timeout, expect, description, expectations,
                   expect_mode, started_ts):
    """Step 4b/4c/5: HardFault 检测 + 物理门控 + 四态判定 + 顶层 status。"""
    verify_cfg = config.get("verify", {})

    # ---- Step 4b: HardFault 自动检测 ----
    # 触发条件 (修复 2026-08-12):
    #   capture 空 ≠ HardFault — --no-build/--no-flash 时空输出是预期行为,
    #   旧逻辑在此场景误触发诊断并污染反馈库 (hf_20260812_100345 事件)。
    #   仅当输出含显式 HARDFAULT 标记 (C 级 handler 打印的 === HARDFAULT ===)
    #   或"本次确实烧录过但完全无输出"时才运行诊断, 归因以诊断结果为准。
    capture_empty = (len(captured_lines) == 0)
    flash_ran = (not args.no_flash) and \
        result.get("steps", {}).get("flash", {}).get("status") == "ok"
    hf_trigger = _hardfault_trigger(captured_text, capture_empty, flash_ran)
    # F-174/I-1: ESP 模式下双路全闸——层 2 经 OpenOCD 连 ST-Link, 语义仅
    # Cortex-M。空捕获在 ESP 侧归因串口/复位窗, 不是 HardFault; 若正文真出现
    # HARDFAULT 字样, 跨读另一台板子的 live 寄存器比不诊断更危险。ESP panic
    # 归因走 capture 段 esp_panic 文本标记 + AI 判定 (spec §4.3)。
    if hf_trigger and _esp_backend_mode(config):
        hf_trigger = None
    has_hardfault = hf_trigger == "marker"
    if hf_trigger:
        hf_path = os.path.join(TOOLKIT_ROOT, "scripts", "hardfault.py")
        if os.path.exists(hf_path):
            try:
                hf_cmd = [sys.executable, hf_path, "--json"]
                hf_kw = {}
                # F-116/H-1: marker 路径把捕获文本递给层 2, 解析 [HF] PC=/LR=
                # 行 → fault_site (真实故障点)。live PC 在自旋场景恒指 handler。
                if hf_trigger == "marker" and "[HF] PC=" in captured_text:
                    hf_cmd += ["--fault-text", "-"]
                    hf_kw["input"] = captured_text
                hf_result = subprocess.run(
                    hf_cmd,
                    capture_output=True, text=True,
                    encoding='utf-8', errors='replace',
                    # F-222: 外层必须罩过层 2 的**总**预算。
                    # F-219 只把 hardfault.py 内的 3×60+2×3=186s 显式化为
                    # OPENOCD_DIAG_BUDGET_S, 却没动这里的 60 —— 于是**在
                    # verify 链路里层 2 必然被外层掐死在第 1 次尝试**,
                    # 3 次重试从未跑到过第二遍 (改善只惠及独立运行
                    # hardfault.py 的场景)。四审抓出, 属实: 那不是"预算错配
                    # 已修复", 只做了显式化+超时可辨识, 错配本体在此。
                    # 引用常量而非重写 186 —— 两处数字若各写一份必然漂移。
                    # F-228/L-2 (三号复审): 罩过之外还要留收尾裕量——内层 186s
                    # 只算子进程超时与重试间隔, 不含解释器启动/导入/解析/序列化,
                    # 取等号时最坏路径外层仍先杀, 哨兵文本出不来 (详见
                    # HARDFAULT_OUTER_MARGIN_S 定义处)。
                    timeout=max(60, hardfault_budget_s()
                                + HARDFAULT_OUTER_MARGIN_S), cwd=WORKSPACE,
                    **hf_kw
                )
                if hf_result.returncode == 0 and hf_result.stdout.strip():
                    hf_data = json.loads(hf_result.stdout)
                    hf_fault_type = hf_data.get("fault_type", "no_fault")
                    # 兜底诊断: 无 HARDFAULT 标记但诊断出真实故障位 → 视为 HardFault
                    if hf_fault_type != "no_fault":
                        has_hardfault = True
                    result["steps"]["hardfault"] = {
                        "status": ("hardfault_detected" if hf_fault_type != "no_fault"
                                   else "checked_no_fault"),
                        "trigger": hf_trigger,   # F-115 归因: marker/empty_fallback
                        "fault_type": hf_fault_type,
                        "diagnosis": _sanitize_text(hf_data.get("diagnosis", "")),
                        "registers": hf_data.get("registers", {}),
                        "fault_registers": hf_data.get("fault_registers", {}),
                        "resolved": hf_data.get("resolved", {}),
                    }
                    if hf_data.get("fault_site"):
                        result["steps"]["hardfault"]["fault_site"] = \
                            hf_data["fault_site"]
                    # 注入点 ②: HardFault 检测到 → 标记需要对立审查
                    if hf_fault_type != "no_fault":
                        result["steps"]["hardfault"]["review_needed"] = True
                        result["steps"]["hardfault"]["review_command"] = "/review:hardfault"
                        result["steps"]["hardfault"]["review_note"] = (
                            "HardFault detected. Use /review:hardfault to run "
                            "adversarial review of the root cause analysis before fixing code."
                        )
                else:
                    result["steps"]["hardfault"] = {
                        "status": "error",
                        "trigger": hf_trigger,   # F-115
                        "message": ("Diagnosis failed" +
                                    (f": {hf_result.stderr[-200:]}" if hf_result.stderr else ""))
                    }
            except Exception as e:
                result["steps"]["hardfault"] = {
                    "status": "error", "trigger": hf_trigger,  # F-115
                    "message": str(e)
                }

    # ---- Step 4c: 物理层门控 (TIMING_FAIL) ----
    # GPIO Toggle 频率检测: 验证时序正确性 (代码在正确的时间做了该做的事)
    # F-188/N-4: physical_gate 经 OpenOCD 采 GPIO, 语义仅 Cortex-M — I-1 同构
    # 第三处 (hardfault 层 2 / post_reset 之后), 闸打在调用侧,
    # scripts/physical_gate.py 本体零触碰。skipped+reason 形态对齐
    # F-150 sim flash skip (verify.py "F-150 sim 后端" 分支)。
    if _esp_backend_mode(config):
        physical = {
            "status": "skipped",
            "reason": ("F-188/N-4 ESP 后端: physical_gate 经 OpenOCD 采 "
                       "GPIO, OpenOCD/ST-Link 不在 ESP 链路, 步骤抑制"),
        }
    else:
        physical = step_physical_gate(config.get("physical_gate", {}), timeout=capture_timeout, workspace=WORKSPACE)
    result["steps"]["physical_gate"] = physical

    # ---- Step 5: Verify ----
    # 如果有 HardFault，自动判定失败
    if has_hardfault and "hardfault" in result.get("steps", {}):
        verification_result = {
            "status": "fail",
            "all_expected_found": False,
            "matched": [],
            "missing": expect,
            "description": f"HardFault detected: {result['steps']['hardfault'].get('fault_type', 'unknown')}",
            "needs_ai_judgement": True,
        }
    elif physical.get("status") == "timing_fail":
        # 物理层门控失败: printf 通过但 GPIO 翻转频率超差 → 强制 TIMING_FAIL
        verification_result = {
            "status": "fail",
            "all_expected_found": False,
            "matched": [],
            "missing": ["physical timing gate"],
            "description": physical.get("error", "GPIO toggle frequency out of tolerance"),
            "needs_ai_judgement": True,
        }
    elif expect_mode == "manifest":
        # 期望清单模式: 四态判定; config expect* 不参与, 仅显式 CLI 断言叠加 (spec §5.3)
        cli_items = cli_expectations([], [], getattr(args, "require_tgl", False))
        ev = evaluate_expectations(captured_text, list(expectations) + cli_items)
        verification_result = {
            "status": ev["verdict"],
            "all_expected_found": ev["verdict"] == "ok",
            "matched": [r["id"] for r in ev["results"] if r["status"] == "pass"],
            "missing": [r["id"] for r in ev["results"] if r["status"] == "fail"],
            "results": ev["results"],
            "xpass_ids": ev["xpass_ids"],
            "description": description,
            "needs_ai_judgement": True,
        }
        # F-148 ③: record 命名捕获组的提取值 — 顶层 records 数组
        # ([{id, 组名: 值}, ...] 平铺; 行级明细在 steps.verify.results[*].records)
        result["records"] = ev["records"]
        # capture 空兜底 (与 legacy 同款归因; 文案按后端分流 F-188/N-3)
        if capture_empty and flash_ran:
            verification_result["description"] = (
                _empty_capture_note(config)
                + verification_result.get("description", "")
            )
    else:
        # 正则断言: 配置键 verify.expect_patterns (缺省空) + CLI --require-tgl 注入
        expect_patterns = list(verify_cfg.get("expect_patterns", []) or [])
        if getattr(args, "require_tgl", False):
            expect_patterns.append(r"TGL \d+")
        verification_result = verify(captured_text, expect, description,
                                     expect_patterns=expect_patterns or None)
        # capture 空兜底: 确实烧录过但无输出 → 归因文案按后端分流 (F-188/N-3)
        if capture_empty and flash_ran:
            verification_result["description"] = (
                _empty_capture_note(config)
                + verification_result.get("description", "")
            )
    result["steps"]["verify"] = verification_result

    # ---- Final result ----
    result["captured_output"] = _sanitize_text(captured_text)
    if has_hardfault:
        result["status"] = "hardfault"
    elif physical.get("status") == "timing_fail":
        # TIMING_FAIL 优先于 verify 的 fail — 时序错误是更严重的失败
        result["status"] = "timing_fail"
        result["error"] = physical.get("error", "Physical gate timing failure")
    elif physical.get("status") in ("probe_error", "insufficient_samples"):
        # 门控显式启用后, 探测失败/样本不足 = 物理时序未被证明。旧实现只
        # 附加告警并沿用文本判定, 会让探针失联或采样不足的运行保持 PASS。
        gate_error = physical.get("error", physical.get("status"))
        result["status"] = "physical_gate_failed"
        result["error"] = gate_error
        result["physical_gate_error"] = gate_error
        result["steps"]["verify"]["status"] = "fail"
        rows = result["steps"]["verify"].get("results")
        if isinstance(rows, list):
            rows.append({"id": "PHYSICAL-GATE", "status": "fail",
                         "detail": gate_error})
    else:
        result["status"] = verification_result["status"]
    result["elapsed_sec"] = round(time.time() - started_ts, 1)



def _finalize_run(args, config, result, lease, max_retries, captured_text):
    """Step 6 + 落账 + 唯一出口 (F-128 evidence/F-147 junit 在 _output 汇聚)。"""

    # ---- Step 6: 判定后硬件自恢复 (F-129, 工单二 A-2) ----
    # flash 实际发生过的运行结束后复位目标——超时/卡死场景留下的挂着断点
    # 或半初始化外设不留给下一次运行 (借鉴 agentic-hil)。复位失败只记录
    # (post_reset: ok|failed|skipped), 绝不改判 verdict; capture.post_reset:
    # false 显式关闭; --no-flash / flash 未跑成的运行不触发 (无判定即无复位,
    # 早退出口也不复位——OpenOCD 卡死场景下复位大概率同样卡死)。
    flash_ok = result.get("steps", {}).get("flash", {}).get("status") == "ok"
    if _esp_backend_mode(config):
        # F-174/I-1: ESP 目标复位归 capture 起点 (esptool --after hard_reset),
        # 判定后 OpenOCD 复位对 ESP 既无意义又占 ST-Link——09-16 双 PASS
        # 碰巧无害只因 ST-Link 失联, 同机插着 STM32 时就是跨设备副作用。
        result["post_reset"] = "skipped"
    elif flash_ok and (config.get("capture", {}) or {}).get("post_reset", True):
        # F-235: 复位与 flash 用同一 exe/cfg 解析结果 (wch 目标是单文件 cfg,
        # 不能再走 reset_target 的 arm 默认链)
        oc = _openocd_target()
        rs = reset_target(oc["exe"], oc["cfg_list"])
        result["post_reset"] = "ok" if rs.get("status") == "ok" else "failed"
        if rs.get("status") != "ok":
            print(f"[warn] 判定后复位失败 (不影响 verdict): {rs.get('message', '')}",
                  file=sys.stderr)
    else:
        result["post_reset"] = "skipped"

    # F-131: flash+capture 段结束 (含 post_reset 的 OpenOCD 复用) — 释放租约
    _release_hw_lease(lease)

    # 验证失败/时序失败/物理门控失败 时保存失败现场供 Agent 分析 (M-2:
    # failure_context 已专门处理 physical_gate_failed, 旧判定漏了它, 提示分支成半死路径)
    if result["status"] in ("fail", "timing_fail", "physical_gate_failed"):
        _save_failure_context(result, max_retries, capture_text=captured_text, workspace=WORKSPACE)

    # 注入点 ③: 自动记录反馈事件（异步，失败不影响主流程结论，但必须留痕 — F-004）。
    # --gate-run 跳过: 门禁重跑/豁免运行不得污染校准统计 (spec 2026-08-26 §5)
    result["feedback"] = _log_feedback_event(
        result, getattr(args, "gate_run", False))

    # F-047: 进度台账 — 双写 checkpoints.jsonl + state.json last_checkpoint
    #   step_keys/step_durations 收集实际跑过的步骤, 给后续审计
    #   "那次跑过哪些步/每步多久" (F-085: 正常出口补传 step_durations 与
    #   gate_run — 与早退路径共用 _step_durations_from 组装, 修复前漏传
    #   导致门禁重跑污染台账、时长画像只收失败样本)
    #   contract_hashes 复用已有契约哈希, 把"判绿锚点"和"进度台账"绑一起
    step_keys, step_durations = _step_durations_from(result)
    record_checkpoint(
        workspace=WORKSPACE,
        status=result.get("status", "unknown"),
        duration_sec=result.get("elapsed_sec", 0.0),
        origin=getattr(args, "task_origin", "manual"),
        step_keys=step_keys,
        contract_hashes=result.get("contract_hashes") or {},
        step_durations=step_durations,
        gate_run=getattr(args, "gate_run", False),
    )

    _output(result, args.json)
    # 退出码契约: ok=0, 其余(fail/timing_fail/hardfault 等)=1;
    # F-147: junit 报告写失败 → 拉低为 1 (CI 必须知道报告没落盘)
    failed = (result.get("status") != "ok"
              or bool(result.get("junit_xml_error")))
    sys.exit(1 if failed else 0)





def _log_feedback_event(result: dict, gate_run: bool) -> dict:
    """注入点 ③: 反馈落账 — 失败不影响主流程结论, 但必须留痕 (F-004)。

    落账跳过/失败曾是无痕审计盲区: button-toggle 工程 feedback 目录缺失,
    校准数据静默断流数周无人知 (F-001 的放大器)。返回的 feedback 状态字典
    随主流程 JSON 出档, 消费方可据此区分 落账成功/门禁跳过/落账失败。"""
    state = {"logged": False}
    if gate_run:
        state["skipped"] = True
        state["reason"] = "gate_run 不落校准库 (spec 2026-08-26 §5)"
        return state
    has_hardfault = result.get("status") == "hardfault"
    verify_ok = result.get("status") == "ok"
    event = {
        "pipeline": "hardfault" if has_hardfault else "build_fix",
        "error_code": result.get("steps", {}).get("analyze", {}).get("errors", None),
        "fault_type": result.get("steps", {}).get("hardfault", {}).get("fault_type"),
        "build_result": _build_result_str(result),
        "verify_result": "pass" if verify_ok else "fail",
        "outcome": "fixed" if verify_ok and not has_hardfault else "still_broken",
    }
    try:
        proc = subprocess.run(
            [sys.executable, FEEDBACK_DB, "--log", json.dumps(event)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10, cwd=WORKSPACE)
        if proc.returncode == 0:
            state["logged"] = True
            try:
                state["event_id"] = json.loads(proc.stdout).get("event_id", "")
            except json.JSONDecodeError:
                pass
        else:
            state["error"] = ((proc.stderr or "") + (proc.stdout or "")).strip()[-200:]
    except Exception as e:
        state["error"] = f"{type(e).__name__}: {e}"
    return state


if __name__ == "__main__":
    main()
