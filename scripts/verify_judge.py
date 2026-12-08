"""四态判定 / 负断言 / 证据分级 (verify 拆分 · judge)。

从 ``verify.py`` 下沉的**纯判定逻辑**：四态 verdict、负断言合成、HardFault
触发归因、证据分级。被白盒测试 patch 的顶层胶水与有副作用步骤仍留
``verify.py``；本模块函数本身无副作用（不落盘、不 spawn、不改全局）。
"""
import re


# ── 证据分级 (F-128 A-1; F-146 T2 retro-fit 对齐 AEL 命名) ─────────────────
# 借鉴 agentic-embedded-lab 的 claim + fidelity 概念: "仿真通过永不升级为
# 硬件等价声明"。顶层 evidence 字段让消费方机检区分证据等级; 发布门禁
# (release.py G2) 与事后审计 (release_audit.py R8) 据此拒绝非真机证据入档。
# F-146 迁移 (一次性切换, 不留别名, 仓内无外部消费方):
#   real-hardware → hardware_validated, simulator → simulation_validated;
#   第四档 production_approved 不由 verify 产出 — 是 release_audit --approve
#   在发布后对 hardware_validated 记录的人工批准回填 (见 release_audit)。
EVIDENCE_REAL = "hardware_validated"    # capture 后端 rtt/semihosting/uart 实跑
EVIDENCE_SIM = "simulation_validated"   # sim 后端 (仿真器加载执行, 无真机在场)
EVIDENCE_STATIC = "static"              # 仅构建/lint, 或 capture 未跑成 — 无运行时证据
EVIDENCE_LEVELS = (EVIDENCE_STATIC, EVIDENCE_SIM, EVIDENCE_REAL,
                   "production_approved")
_METHOD_EVIDENCE = {
    "rtt": EVIDENCE_REAL,
    "semihosting": EVIDENCE_REAL,
    # F-178 (WB-20260920-04, H-4): F-174 三后端合入时漏同步本表 ——
    # esp_runtime.py 的 uart 采集是真机后端 (pyserial 定时窗 + 复位),
    # 缺键会让 ESP32 全绿 run 落 evidence=static, G2 证据门拒收发版。
    "uart": EVIDENCE_REAL,
    "sim": EVIDENCE_SIM,   # C-1 capture_sim.py 落地即生效, 本表无需再改
}


def _evidence_level(result: dict) -> str:
    """从 result.steps.capture 推导本次运行的证据等级 (三档)。

    判据 = capture 步骤实际使用的后端; capture 未跑成 (build/flash 失败
    早退、capture_failed) 一律 static — 没采到运行时输出就是静态证据,
    不给"差一点就是真机"的模糊地带。判定 verdict 与证据等级正交:
    FAIL 也是真机证据, PASS 也可能是静态证据。"""
    cap = (result.get("steps") or {}).get("capture") or {}
    if cap.get("status") == "ok":
        return _METHOD_EVIDENCE.get(cap.get("method"), EVIDENCE_STATIC)
    return EVIDENCE_STATIC


def cli_expectations(expect, expect_patterns, require_tgl):
    """legacy CLI/config 叠加断言 → 合成保留 ID 行 (spec §5.3), 保证
    --json 门禁证据完整。清单模式下 config expect* 不参与, 仅显式 CLI 断言叠加。"""
    items = []
    for i, t in enumerate(expect or []):
        items.append({"id": f"CLI-TEXT-{i:02d}", "texts": [t]})
    for i, p in enumerate(expect_patterns or []):
        items.append({"id": f"CLI-PAT-{i:02d}", "patterns": [p]})
    if require_tgl:
        items.append({"id": "CLI-REQUIRE-TGL", "patterns": [r"TGL \d+"]})
    return items


def verify(output: str, expect: list[str], description: str = "", expect_patterns: list[str] = None) -> dict:
    """步骤 5: AI 验证 (机器预处理 + 留给 Claude 最终判断)

    expect: 子串匹配列表; expect_patterns: 正则匹配列表 (需至少命中 1 次,
    如 ["TGL \\\\d+"] — 2026-08-16 review M1: 破坏 toggle 行为但不影响 init 的
    回归此前静默 PASS, 门禁必须能断言功能级事件)
    """
    if not expect and not expect_patterns:
        # 空契约不能靠"没有缺失项"得到 ok — 那是任意输出都 PASS 的
        # vacuous truth。CLI 侧另有烧录前前置拦截, 这里兜住直接 API 调用。
        return {
            "status": "fail",
            "all_expected_found": False,
            "matched": [],
            "missing": ["<no assertions configured>"],
            "missing_patterns": [],
            "description": description,
            "needs_ai_judgement": True,
        }
    matched = []
    missing = []
    for pattern in expect:
        if pattern in output:
            matched.append(pattern)
        else:
            missing.append(pattern)

    pat_matched = []
    pat_missing = []
    for pattern in (expect_patterns or []):
        if re.search(pattern, output):
            pat_matched.append(pattern)
        else:
            pat_missing.append(pattern)

    all_found = len(missing) == 0 and len(pat_missing) == 0
    return {
        "status": "ok" if all_found else "fail",
        "all_expected_found": all_found,
        "matched": matched,
        "missing": missing,
        "missing_patterns": pat_missing,
        "description": description,
        "needs_ai_judgement": True  # Claude 做最终判断
    }


def _hardfault_trigger(captured_text, capture_empty, flash_ran):
    """F-115 (B1): HardFault 诊断触发路径归因 (spec rtt-hardfault §3.2)。

    "marker"        = C 级 handler 显式标记在场 (主路径; 判定只查文本,
                      semihosting/RTT 后端无关——RTT 工程回填 handler 即走此路);
    "empty_fallback"= 本次确实烧录但捕获全空 (真兜底, 归因以层 2 诊断为准);
    None            = 不触发 (--no-build/--no-flash 空输出是预期,
                      08-12 误触发回归 hf_20260812_100345 守卫)。
    同帧病态输入 (标记在但行数 0) 归因取 marker——携带信息更强。"""
    if "HARDFAULT" in captured_text:
        return "marker"
    if capture_empty and flash_ran:
        return "empty_fallback"
    return None


def _empty_capture_note(config) -> str:
    """F-188/N-3: capture 空兜底提示语按后端分流 (manifest/legacy 共用)。

    STM32 原文案逐字节不变; ESP 侧 HardFault 是 Cortex-M 概念, 空捕获归因
    串口/波特率/复位窗 (F-174/I-1 注释口径), 提示不出现 HardFault 字样。"""
    import verify as _v
    if _v._esp_backend_mode(config):
        return ("程序无输出（ESP 后端: 排查串口连接、波特率与复位窗"
                "是否覆盖启动输出）: ")
    return "程序无输出（无 HardFault 迹象）: "
