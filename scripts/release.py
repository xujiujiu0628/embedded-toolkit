#!/usr/bin/env python3
"""发布门禁 — git tag 前以 clean rebuild 字节完整重跑闭环验证

借鉴 Embedded-AI-Harness #2 (发布字节复跑), spec 2026-08-26 §6。
门禁序列 (任一失败即中止):
  G0   git 仓 + 工作树 clean + 本地无同名 tag + 无同 HEAD 记录
  G0.5 SWD 连通性预检 (秒级, 区分"环境未备"与"固件真坏")
  G1   subprocess 重跑 verify.py --json --rebuild --gate-run, 须全绿
  G2   无未翻转 xfail (--allow-xfail 显式豁免留痕)
  G3   发布记录落盘 -> 复核 HEAD 未变 -> annotated tag -> 失败回滚记录

用法:
  python release.py --tag v1.0.0 [--project DIR] [--dry-run] [--allow-xfail]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from openocd_runtime import (
    swd_probe,  # noqa: E402  (F-041: 下沉共享层, doctor 与 G0.5 同源)
)
from runtime_common import (  # noqa: E402  (F-235: 目标解析失败按 G0.5 失败返回)
    OpenocdCfgError,
    esp_backend_mode,  # noqa: E402  (F-190/M-1: 后端判据单一事实源; config 只读窥视)
    load_json_file,
    resolve_openocd_target,
)
from wb_common import (  # noqa: E402
    TOOLKIT_ROOT,
    atomic_write_json,
    file_lock,
    find_project_root,
    force_utf8_streams,  # F-268: 统一 UTF-8 出口 (F-157 收编版)
    load_machine,
    release_record_lock_path,
    run_git,
    sha256_file,
    toolkit_version,
)

VERIFY = os.path.join(TOOLKIT_ROOT, "scripts", "verify.py")

# F-215: G1 外层 subprocess 超时基准 (秒)。覆盖 clean rebuild + 烧录 + 采集
# 的**总**时长, 与 --timeout (采集超时, 默认 10s) 是两回事——F-213 误把后者
# 当总预算, 使默认路径外层上限从 600s 掉到 70s, 属反向回归 (三号复审 High-2)。
# 取 600 是守住历史值; 实际生效值 = max(本项, timeout + 60), 见 gate1。
GATE1_OUTER_TIMEOUT_S = 600

# F-218: ESP 构建步的内层预算默认值。与 esp_runtime.step_build_idf 的
# `cfg.get("build_timeout", 900)` 保持同源同值——两处默认值各写各的,
# 迟早漂移成"门禁按 900 罩、构建按别的值跑"的新错法。
IDF_BUILD_TIMEOUT_DEFAULT_S = 900

# F-218: 内层构建预算之外还要留的**收尾**裕量。外层杀掉 verify 时, 它可能
# 正处在写失败上下文 / 落台账的途中, 裕量给这些收尾动作留出跑完的机会。
IDF_OUTER_MARGIN_S = 120


def _idf_build_budget(config):
    """工程 config 里的 ESP 构建步内层预算 (秒)。非 ESP / 读不到 / 值非法
    一律返回 None——调用方据此判定"无须抬外层"。

    判 builder==idf 而非 esp_backend_mode: 后者含 flash.backend=esptool /
    capture.backend=uart 两个标记, 混配时也会为真, 但那两条路径不走
    step_build_idf, 没有内层构建预算可罩。抬错对象同样是错。
    """
    cfg = config or {}
    if cfg.get("builder") != "idf":
        return None
    idf = cfg.get("idf")
    if not isinstance(idf, dict):
        # F-228/M-1 (三号复审): **段本身类型非法**此前没被兜住——旧写法
        # `(cfg.get("idf") or {}).get(...)` 只在段为 falsy 时退成 {}, 手编
        # 成 `"idf": "oops"` / `[1, 2]` 这类 truthy 非 dict 会抛裸
        # AttributeError; 而调用点 gate1 在 subprocess 的 try 之外, 异常
        # 一路穿透 run_gates → main (release 无统一信封), 报错不可归因,
        # 与 F-204/F-216 立的"显式点名, 禁裸 traceback"正面冲突。
        # 段类型不对 = 读不到内层预算, 按缺省值兜底 (fail-closed, 宁可多给时间)。
        return IDF_BUILD_TIMEOUT_DEFAULT_S
    raw = idf.get("build_timeout", IDF_BUILD_TIMEOUT_DEFAULT_S)
    try:
        val = int(raw)
    except (TypeError, ValueError):
        # esp_runtime 侧对非数值是裸抛 ValueError (已知欠账, F-174 T3);
        # 门禁侧读到这种 config 不跟着崩——退回默认值, 宁可多给时间。
        return IDF_BUILD_TIMEOUT_DEFAULT_S
    return val if val > 0 else None

# F-190/M-1: G0.5 swd_probe 经 OpenOCD 探 ST-Link, 语义仅 Cortex-M — ESP 模式
# 步骤抑制并落可机检 skipped 痕 (status/reason 形态对齐 F-188 N-4 /
# F-150 sim skip)。run_gates 与 build_record 共用同一常量。
_G05_ESP_SKIP_REASON = ("F-190/M-1 ESP 后端: G0.5 swd_probe 经 OpenOCD 探 "
                        "ST-Link, 不在 ESP 链路 (F-188/N-4 同构), 步骤抑制")


def _project_config(ws):
    """工程 config 只读窥视 (release 主流程此前不读 config)。缺失/损坏 →
    {}: 按 STM32 缺省语义走原 G0.5 (与修前逐字节同); 损坏 config 会在
    G1 verify 内 fail-closed, 不在此处扩权。"""
    return load_json_file(os.path.join(ws, ".workbench", "config.json"))


# F-2xx (refactor/dedup-shared-helpers): 与 release_audit 逐字节相同的 _git
# 收编 wb_common.run_git; 保留 `_git` 别名以维持测试 patch 点 release._git。
_git = run_git


def g0_checks(ws, tag):
    """G0: 返回违规消息列表 (空 = 通过)。拒绝键: 本地 tag 已存在
    或 存在 git_head 相同的既有记录 (不同 HEAD 的旧记录视为可覆盖)。"""
    rc, out, _ = _git(["rev-parse", "--is-inside-work-tree"], ws)
    if rc != 0 or out != "true":
        return [f"不是 git 仓库: {ws}"]
    errs = []
    rc, dirty, _ = _git(["status", "--porcelain"], ws)
    if rc != 0 or dirty:
        errs.append("工作树不干净 (先 commit; git status --porcelain 非空)")
    rc, out, _ = _git(["tag", "-l", tag], ws)
    if rc == 0 and out:
        errs.append(f"本地 tag 已存在: {tag}")
    _, head, _ = _git(["rev-parse", "HEAD"], ws)
    rec_p = os.path.join(ws, ".workbench", "releases", f"{tag}.json")
    if os.path.exists(rec_p):
        try:
            with open(rec_p, encoding="utf-8") as f:
                old_head = json.load(f).get("git_head", "")
            if old_head == head:
                errs.append(f"同 HEAD 已有发布记录: {rec_p}")
        except Exception:
            errs.append(f"既有发布记录不可解析: {rec_p}")
    return errs


def gate1(ws, timeout):
    """G1: subprocess 重跑 verify (clean rebuild + 清单判定), 返回 JSON 结果。
    验证的就是开发者日常那条命令 — 门禁公信力所在。

    F-215 订正 F-213: F-213 把外层 subprocess 超时改成 `int(timeout) + 60`,
    声称"跟随传入预算"。三号复审 High-2 判定方向相反且属反向回归:
    **timeout 是采集超时秒数** (release.py --timeout 默认 10, 语义见
    verify.py:510 "采集超时秒数"), 不是 verify 总预算; 而 gate1 跑的是
    --rebuild (clean rebuild + 烧录 + 采集), 真实周期远大于采集超时。故
    `10 + 60 = 70s` 把默认路径的外层上限从 600s 收紧到 70s, 恰好制造了
    它声称要消除的"慢机上 verify 未跑完被外层砍掉"。F-213 引用的
    esp_runtime.build_timeout (默认 900) 确实在本文件从未被引用——但
    "未被引用"不等于"无关", 这一点由 F-218 订正 (见下)。

    F-215 修法: 外层预算独立于采集超时, 由 **GATE1_OUTER_TIMEOUT_S**
    单点定义并取"不小于历史 600s", 采集超时只作为下限参与:
        outer = max(GATE1_OUTER_TIMEOUT_S, timeout + 60)
    采集超时是真实下界 (verify 至少要跑那么久), 但绝不是上界。

    F-218 补第三项: 外层还必须**罩过内层的构建步预算**。F-215 把耦合
    定性为"张冠李戴: idf.build_timeout 在 release.py 从未被引用"——
    引用关系属实, 但耦合是**嵌套**的, 不是引用的: 外层 600s 罩住整个
    verify 子进程, 而 verify 内部的 ESP 构建步预算 idf.build_timeout
    默认 900s。--rebuild 对 ESP 是 fullclean+build, 合法耗时完全可能落在
    600~900s, 此时内层没超、外层先杀, 报"verify 重跑超时"——把一次
    正常但偏慢的构建误归成外层超时, 归因误导且无从分辨。

    故 ESP 路径再取 max:
        outer = max(600, timeout + 60, idf_build_timeout + 120)
    STM32 路径逐字节不变 (无 idf 预算 → 第三项缺席)。
    """
    cmd = [sys.executable, VERIFY, "--json", "--rebuild",
           "--gate-run",
           "--task-origin", "schedule",
           "--require-schedule-origin",
           "--timeout", str(timeout)]
    outer = max(GATE1_OUTER_TIMEOUT_S, int(timeout) + 60)
    basis = [f"GATE1 基准 {GATE1_OUTER_TIMEOUT_S}s",
             f"采集超时 {timeout}s + 60s 收尾裕量"]
    # F-218: 第三项。config 缺失/非 ESP 时 _idf_build_budget 返回 None,
    # STM32 路径的 outer 与修前逐字节相同。
    idf_budget = _idf_build_budget(_project_config(ws))
    if idf_budget is not None:
        outer = max(outer, idf_budget + IDF_OUTER_MARGIN_S)
        basis.append(f"idf 构建预算 {idf_budget}s + "
                     f"{IDF_OUTER_MARGIN_S}s 收尾裕量")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=outer, cwd=ws)
    except subprocess.TimeoutExpired:
        return {"status": "error",
                "error": f"verify 重跑超时 (外层 {outer}s = "
                         f"max({', '.join(basis)}))"}
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        tail = ((r.stderr or "") + (r.stdout or ""))[-300:]
        return {"status": "error", "error": f"verify 输出不可解析: {tail}"}


# F-157 (P2-3): 本地 sha256_file 删除, 收编 wb_common 共享版


def _gcc_version(ws=None):
    """工具链版本首行; 探不到返回 unknown(原因) — F-196 T4 (L-7)。

    F-164 同款平台化探测: 旧形态配了 gcc_path 即硬拼 arm-none-eabi-gcc.exe,
    Linux 发布机恒 unknown。现 shutil.which 优先 (nt 自动试 PATHEXT/.exe,
    POSIX 查存在+可执行位; 裸名查 PATH, 带目录查该路径), gcc_path 落空再退
    PATH; 两处皆探不到仍 unknown 但原因入输出 (记录 tools.gcc 可见)。
    ESP not_applicable 分流 (F-190/M-1) 在 build_record 侧, 本函数不动。

    F-235 (v0.1 发布实锤的缺陷, 事后修复+披露): tools.gcc 此前恒按 arm
    探测 —— toolchain=wch 的工程 (CH32V307) 构建用 riscv-wch-elf-gcc, 发布
    记录却落 arm 的版本串, 属工具链证据失真。修法与其余分流点同构: ws 给出
    (build_record 调用面) 时经 gcc_build.resolve_toolchain 按工程
    gcc.toolchain 派发, 探 prefix+gcc @ bin_dir; 探不到仍 unknown 且原因
    入输出。不传 ws (既有调用面/测试) 保持 arm 语义逐字节不变。"""
    machine = load_machine()
    gcc_name = "arm-none-eabi-gcc"
    gcc_path = (machine.get("gcc_path") or "").strip()
    if ws is not None:
        gcc_cfg = _project_config(ws).get("gcc")
        try:
            from gcc_build import (
                resolve_toolchain,  # 局部引入: release 不顶层依赖 gcc_build
            )
            toolchain = resolve_toolchain(gcc_cfg, machine)
            gcc_path = toolchain["bin_dir"]
            gcc_name = toolchain["prefix"] + "gcc"
        except ValueError as e:
            # 非 arm 工具链缺键/取值非法: unknown 点名原因, 不静默回落 arm
            # (那会把 RISC-V 工程误标成 arm 工具链, 正是本单要消灭的形态)。
            # arm 缺 gcc_path 维持 F-164 既有行为 (退 PATH 探测)。
            kind = str((gcc_cfg or {}).get("toolchain") or "arm").strip().lower()
            if kind != "arm":
                return f"unknown ({e})"
    exe = shutil.which(gcc_name, path=gcc_path) if gcc_path else None
    if exe is None:
        exe = shutil.which(gcc_name)
    if exe is None:
        why = (f"gcc_path={gcc_path!r} 与 PATH 均探不到 {gcc_name}"
               if gcc_path else
               f"machine.json 未配 gcc_path 且 PATH 探不到 {gcc_name}")
        return f"unknown ({why})"
    if os.name == "nt":
        # which 经 PATHEXT 命中会回传 .EXE 大写形态, 而 gcc 版本行回显
        # argv[0] 基名 — 归一小写使修前 (硬拼 .exe) 的版本串逐字节不变
        # (nt 文件名不区分大小写, 同一二进制); 基名本已全小写则原样保留。
        base = os.path.basename(exe)
        low = base.lower()
        if low != base:
            exe = os.path.join(os.path.dirname(exe), low)
    try:
        r = subprocess.run([exe, "--version"], capture_output=True,
                           text=True, timeout=10)
        lines = (r.stdout or "").splitlines()
        return lines[0][:80] if lines else "unknown"
    except Exception:
        return "unknown"


def run_gates(ws, tag, allow_xfail, timeout, openocd_exe,
              allow_non_hw_evidence=False):
    """跑 G0~G2。返回 (ok, 人读消息, ctx)；ctx 含 verify 结果/results/waived/
    evidence。"""
    errs = g0_checks(ws, tag)
    if errs:
        return False, "G0 失败:\n  " + "\n  ".join(errs), {}
    # F-190/M-1: G0.5 入 ESP 后端闸——ESP 模式不执行 swd_probe (否则无
    # ST-Link 时被与目标族无关的预检拦死 / 有 ST-Link 时探错目标放行),
    # 放行 + skipped 痕随 ctx 入档; STM32 模式逐字节不变。
    is_esp = esp_backend_mode(_project_config(ws))
    g0_5 = None
    if is_esp:
        g0_5 = {"status": "skipped", "reason": _G05_ESP_SKIP_REASON}
    else:
        # F-235: exe + cfg 随工程 toolchain 分流 —— wch 工程用 MounRiver
        # openocd + 单文件 wch-riscv.cfg。arm 保持原命令行逐字节不变
        # (exe 由 main() 透传, cfg 仍走 swd_probe 内部默认链; 钉见
        # test_release_chain.T2G05GateTests 与 test_release)。
        # wch 键缺/非法按门禁失败返回 (release 无统一信封, 不吐 traceback)。
        try:
            oc_target = resolve_openocd_target(load_machine(), workspace=ws)
        except OpenocdCfgError as e:
            return False, f"G0.5 openocd 目标解析失败: {e}", {}
        if oc_target["source"] == "wch":
            ok, msg = swd_probe(oc_target["exe"],
                                cfg_list=oc_target["cfg_list"])
        else:
            ok, msg = swd_probe(openocd_exe)
        if not ok:
            return False, f"G0.5 SWD 预检失败 (环境未备?): {msg}", {}
    res = gate1(ws, timeout)
    if res.get("status") != "ok":
        return False, (f"G1 verify 未绿: {res.get('error', res.get('status'))}\n"
                       "  修复后重试; 现场见 .workbench/build/last_failure.json"), {}
    results = (res.get("steps", {}).get("verify", {}) or {}).get("results")
    if results is None:
        return False, "G1 结果缺 results 数组 (该工程是否未建 expectations.json?)", {}
    reds = [r["id"] for r in results if r["status"] == "fail"]
    if reds:
        return False, f"G1 有 FAIL 条目: {', '.join(reds)}", {}
    xfailed = [r["id"] for r in results if r["status"] == "xfail"]
    if xfailed and not allow_xfail:
        return False, ("G2 存在未翻转 xfail: " + ", ".join(xfailed) +
                       "\n  实现并翻转后重试; 或 --allow-xfail 显式豁免 (留痕入档)"), {}
    waived = list(xfailed)
    # F-128 (工单二 A-1) / F-146 (T2 命名对齐 AEL): G2 证据等级门 — 仿真/
    # 静态证据不得支撑发布 ("仿真通过永不升级为硬件等价声明")。
    # 旧版 verify 无 evidence 键按 static 处理, 同样拦 (升 toolkit 后重发)。
    evidence = res.get("evidence", "static")
    if evidence != "hardware_validated" and not allow_non_hw_evidence:
        return False, (f"G2 证据等级 {evidence!r} != hardware_validated — "
                       "非真机证据不得进发布门禁\n"
                       "  或 --allow-non-hardware-evidence 显式豁免"
                       " (evidence_waiver 留痕入档, 审计 R8 可见)"), {}
    # F-283 (Phase 2 收口): 人工干预门 — 采集窗内若检测到 human actor 的
    # 已接受串口写入, 该次采集混入了人工触发输出, 不是纯净自动化证据。
    # 不设豁免旗标: 证据等级仍是 hardware_validated (板子确实跑过), 但
    # "无人工介入"这条前提不成立 —— 正确处置是重跑, 不是降级或豁免。
    if res.get("human_intervention") is True:
        sid = res.get("human_session_id") or "(未记录)"
        return False, ("G2 人工干预门: 采集窗口内检测到人工串口写入干预 "
                       f"(human_session_id={sid}) — 该次采集不是纯净自动化"
                       "证据, 禁止发布\n"
                       "  请关闭 serial_send/串口助手等人工输入后重跑一次"
                       "无人工干预的验证"), {}
    # 台账完整性门 (2026-11-18, 对标 agentic-hil "audit 写不出即判红"):
    # verify 的 audit 块只在**追加失败**时出现;
    # 硬件动作已发生、账却没落盘, 意味着"发生过什么"这条链断了, 该次运行
    # 不能当作可复核的发布证据。这一条不设豁免——豁免它等于允许发布一份
    # 无法追溯的录像。evidence 字段本身不改写 (板子确实跑过, 降级成 static
    # 是假话), 拦在门禁这一层才是准确的位置。
    audit = res.get("audit") or {}
    if audit.get("ok") is False:
        return False, ("G2 台账不完整: "
                       + "; ".join(audit.get("errors") or ["(未记录原因)"])
                       + "\n  硬件动作可能已发生而账未落, 该次运行不得作发布"
                       "证据; 修复写入路径后重跑 verify"), {}
    return True, "G0~G2 全过", {"verify_result": res, "results": results,
                                "waived": waived, "evidence": evidence,
                                "evidence_waiver": bool(
                                    evidence != "hardware_validated"),
                                **({"g0_5": g0_5} if g0_5 else {})}


# F-146: 各证据等级的 fidelity 边界声明 (AEL claim+fidelity 的落档形态) —
# 发布记录必须自带"这证据证明了什么/没证明什么", 不许只落一个裸等级值。
_FIDELITY_BOUNDARIES = {
    "hardware_validated":
        "真机 capture 输出匹配判定; 不构成产品级/认证级/长期可靠性声明",
    "simulation_validated":
        "仿真后端通过; 不升级为硬件等价声明 (仿真与真机是平级判定后端, 各证各的)",
    "static":
        "仅构建/静态证据; 无任何运行时行为判定",
    "production_approved":
        "hardware_validated 基础上经 release_audit --approve 人工批准投产",
}


def build_record(ws, tag, results, waived, contracts=None, evidence="static",
                 evidence_waiver=False, fidelity_boundaries=None,
                 limitations=None):
    """构建发布记录。evidence 为 F-128/F-146 证据分级透传 (G1 verify 输出);
    evidence_waiver 仅在 G2 证据门被显式豁免时为 True (留痕, 审计 R8 可见);
    fidelity_boundaries 默认按证据等级落边界声明, limitations 默认空列表
    (不虚报), signature 留空占位 (签名机制登记不实现)。"""
    artifacts = {}
    state_p = os.path.join(ws, ".workbench", "state.json")
    arts = {}
    if os.path.exists(state_p):
        try:
            with open(state_p, encoding="utf-8") as f:
                arts = json.load(f).get("last_build", {}).get("artifacts", {})
        except Exception:
            arts = {}
    # F-190/M-1: 记录面同源分流——ESP 模式落 G0.5 skipped 痕, tools.gcc
    # 不探 arm-none-eabi-gcc (STM32 专属工具链), 记 not_applicable;
    # IDF 版本采集系真机/环境依赖, 不在本单范围 (遗留登记)。
    is_esp = esp_backend_mode(_project_config(ws))
    for key in ("hex_file", "elf_file"):
        rel = arts.get(key, "")
        abs_p = os.path.join(ws, rel) if rel else ""
        if rel and os.path.exists(abs_p):
            artifacts[key.replace("_file", "")] = {
                "path": rel, "sha256": sha256_file(abs_p)}
    _, head, _ = _git(["rev-parse", "HEAD"], ws)
    _, branch, _ = _git(["rev-parse", "--abbrev-ref", "HEAD"], ws)
    record = {
        "tag": tag,
        "git_head": head,
        "branch": branch or "?",
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "build_mode": "clean_rebuild",
        "artifacts": artifacts,
        # F-018: 判绿锚点 — results 由哪份 expectations/config 内容产生 (来自
        # G1 verify 输出的 contract_hashes; 旧版 verify 无此键时落空字典, R7 警告)
        "contracts": contracts or {},
        "results": results,
        "xfail_waived": waived,
        "evidence": evidence,   # F-146: hardware_validated | simulation_validated | static | production_approved
        # F-146: fidelity 契约 — 记录自带"证据证明了什么/没证明什么"
        "fidelity_boundaries": (list(fidelity_boundaries)
                                if fidelity_boundaries is not None
                                else [_FIDELITY_BOUNDARIES.get(
                                    evidence, f"未知证据等级 {evidence!r}")]),
        "limitations": list(limitations) if limitations is not None else [],
        "signature": "",   # 留空占位: 签名机制登记不实现 (总工单 v2 A-1)
        **({"evidence_waiver": True} if evidence_waiver else {}),
        "tools": {"toolkit": toolkit_version(),
                  "python": sys.version.split()[0],
                  "gcc": ("not_applicable(esp-idf project)" if is_esp
                          else _gcc_version(ws))},
    }
    if is_esp:
        record["g0_5"] = {"status": "skipped", "reason": _G05_ESP_SKIP_REASON}
    return record


def _porcelain_path(line: str) -> str:
    """解析 `git status --porcelain -uall` 的一行, 返回工作树相对路径。

    去掉前两列状态码与空格; rename 形态 `old -> new` 取新路径; git 对含
    特殊字符的路径加双引号, 去引号。用**精确路径**比对, 不再用字符串后
    缀匹配 —— 后者会让 `backup/.workbench/releases/v1.json` 这类路径巧合
    命中而被误判为预期内 (M-1)。
    """
    p = line[3:] if len(line) > 3 else ""
    if " -> " in p:
        p = p.split(" -> ", 1)[1]
    p = p.strip()
    if len(p) >= 2 and p[0] == '"' and p[-1] == '"':
        p = p[1:-1]
    return p.replace("\\", "/")


def finalize(ws, tag, record):
    """G3+tag 安全序列: 写记录 -> 复核 HEAD 未变且无其他改动 -> 打 annotated
    tag -> 任一步失败回滚删除记录。注意: 记录文件自身造成的 dirty 是预期内的
    (releases/ 入库策略), 只拦截"其他"改动。成功后 git add 记录供用户提交。"""
    rec_dir = os.path.join(ws, ".workbench", "releases")
    os.makedirs(rec_dir, exist_ok=True)
    rec_p = os.path.join(rec_dir, f"{tag}.json")
    rec_rel = os.path.relpath(rec_p, ws).replace(os.sep, "/")
    lock_p = release_record_lock_path(ws, tag)
    lock_rel = os.path.relpath(lock_p, ws).replace(os.sep, "/")

    # F-232 N-8: 记录文件有两个写入方 (本处 G3 落盘 / release_audit.py
    # --approve 批准回填), 锁必须按**目标文件**共用同一把哨兵 —— 各锁各的
    # 等于没锁 (F-222 教训)。锁面罩住整段 G3 序列而非只罩写文件那一步:
    # 记录落盘到 tag 打出之间, 若 approve 插进来读, 审计 R2 (tag 指向
    # commit == 记录 git_head) 会判不过 —— 让它在锁外等完这一段。
    with file_lock(rec_p, lock_path=lock_p):
        # M-1: 覆盖写前缓存旧记录字节 —— 回滚时恢复旧内容, 不能连带删掉历史账
        _had_old = os.path.isfile(rec_p)
        _old_bytes = None
        if _had_old:
            try:
                with open(rec_p, "rb") as _fh:
                    _old_bytes = _fh.read()
            except OSError:
                _had_old = False
        atomic_write_json(rec_p, record)  # F-022: 发布记录是 R7/M2 取证锚, 撕裂即报废

        def _rollback():
            if _had_old and _old_bytes is not None:
                try:
                    with open(rec_p, "wb") as _fh:
                        _fh.write(_old_bytes)
                    return   # 恢复旧记录; 目录不空, 不删除
                except OSError:
                    pass
            try:
                os.remove(rec_p)
            except OSError:
                pass
            try:
                os.rmdir(rec_dir)   # 回滚后不留空目录 (审计 L6)
            except OSError:
                pass

        _, head, _ = _git(["rev-parse", "HEAD"], ws)
        # -uall: 未跟踪目录展开为单文件 — 否则新仓首发布时 porcelain 只给
        # "?? .workbench/" 目录行, 记录文件会被误判为 foreign 而回滚
        _, dirty, _ = _git(["status", "--porcelain", "-uall"], ws)
        # F-232: 锁哨兵与记录本身都是预期内的 untracked, 一并豁免 ——
        # 否则在没抄 `.workbench/*.lock*` 那行 .gitignore 的工程里, 每次
        # 发布都会被自己的锁文件判成 foreign 而回滚。
        _expected = (rec_rel, lock_rel)
        foreign = [l for l in dirty.splitlines()
                   if l.strip() and _porcelain_path(l) not in _expected]
        if head != record["git_head"] or foreign:
            _rollback()
            print(f"打 tag 前复核失败: HEAD 变动或出现其他改动 ({foreign}), 记录已回滚",
                  file=sys.stderr)
            return False
        r = subprocess.run(
            ["git", "tag", "-a", tag, "-m", f"release {tag} (record: {rec_rel})"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30, cwd=ws)
        if r.returncode != 0:
            _rollback()
            print(f"打 tag 失败, 记录已回滚: {(r.stderr or '').strip()}",
                  file=sys.stderr)
            return False
        _git(["add", rec_rel], ws)
        return True


def main():
    force_utf8_streams()  # F-268: argparse 之前切 UTF-8 (Windows 控制台 --help 乱码)
    ap = argparse.ArgumentParser(description="发布门禁 — 全绿才许打 tag")
    ap.add_argument("--tag", required=True, help="版本 tag, 如 v1.0.0")
    ap.add_argument("--project", default=None, help="工程根目录 (默认向上发现)")
    ap.add_argument("--dry-run", action="store_true",
                    help="只跑 G0~G2, 不落记录不打 tag")
    ap.add_argument("--allow-xfail", action="store_true",
                    help="豁免未翻转 xfail (ID 记入发布档案)")
    ap.add_argument("--allow-non-hardware-evidence",
                    dest="allow_non_hw_evidence", action="store_true",
                    help="豁免 G2 证据等级门 (F-128: 仿真/静态证据) — "
                         "evidence_waiver 留痕入档, 审计 R8 降级警告")
    ap.add_argument("--timeout", type=int, default=10, help="采集超时秒数")
    # M-5.4: main() 开头已 force_utf8_streams(), 不再手写 reconfigure。
    args = ap.parse_args()

    ws = args.project or find_project_root(os.getcwd())
    if not ws:
        print("错误: 未找到工程根 (含 .workbench/config.json)", file=sys.stderr)
        sys.exit(1)
    ws = os.path.abspath(ws)
    if not os.path.isdir(ws):
        print(f"错误: --project 目录不存在: {ws}", file=sys.stderr)
        sys.exit(1)
    # F-192 (WB-20260926-03 T3, 收 F-190/P-1): openocd_exe 键读取分流 —
    # ESP 模式不读该键 (纯 ESP 机器缺键不再裸 KeyError); STM32 模式缺键
    # → 友好 ERROR 点名 machine.json 键名 + exit 1。G0.5 后端闸本身仍由
    # run_gates 按 esp_backend_mode 分流 (F-190/M-1)。键在场时原值透传,
    # 行为不变 (含回退模板占位值)。
    machine = load_machine()
    if esp_backend_mode(_project_config(ws)):
        openocd_exe = None
    else:
        openocd_exe = machine.get("openocd_exe")
        if openocd_exe is None:
            print("错误: machine.json 缺 openocd_exe 键 — STM32 后端 G0.5 "
                  "SWD 预检必需; ESP 工程 (builder=idf / capture=uart 等) "
                  "无需此键", file=sys.stderr)
            sys.exit(1)

    ok, msg, ctx = run_gates(ws, args.tag, args.allow_xfail,
                             args.timeout, openocd_exe,
                             allow_non_hw_evidence=args.allow_non_hw_evidence)
    print(msg)
    if not ok:
        sys.exit(1)

    record = build_record(
        ws, args.tag, ctx["results"], ctx["waived"],
        contracts=(ctx.get("verify_result") or {}).get("contract_hashes"),
        evidence=ctx.get("evidence", "static"),
        evidence_waiver=bool(ctx.get("evidence_waiver")))
    # 审计 M2: hex 哈希是"烧的字节→验的字节→入档字节"互锁的锚,
    # state.json 读不到 artifacts 时静默落档会让证据链无声断裂 → 强制中止
    if "hex" not in record["artifacts"]:
        print("错误: 发布记录缺 hex 哈希证据 (state.json last_build.artifacts "
              "不可用) — clean rebuild 的字节未入档, 拒绝发布", file=sys.stderr)
        sys.exit(1)
    if args.dry_run:
        print(f"[dry-run] 将写 .workbench/releases/{args.tag}.json 并打 tag "
              f"{args.tag}; results={len(record['results'])} 条, "
              f"xfail_waived={record['xfail_waived']}, "
              f"evidence={record['evidence']}"
              + (", evidence_waiver=True" if record.get("evidence_waiver") else "")
              + (f", g0_5={record['g0_5']['status']}" if "g0_5" in record else "")
              + f", artifacts={list(record['artifacts'])}")
        sys.exit(0)

    if not finalize(ws, args.tag, record):
        sys.exit(1)
    print(f"[OK] 已发布 {args.tag}: 记录 .workbench/releases/{args.tag}.json;"
          " push 请自行执行")


if __name__ == "__main__":
    main()
