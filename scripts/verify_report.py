"""报告序列化 (verify 拆分 · report)。

从 ``verify.py`` 下沉的**纯输出层**：终端人读摘要、``--json`` 与
``--junit-xml`` 统一出口。``_output`` 是唯一出口汇点，所有失败早退与
正常出口共用；被白盒测试 patch 的胶水（``verify._output``）由 ``verify.py``
再导出本函数，外部调用面与 patch 目标均不变。
"""
import json
import sys

import junit_xml
from verify_judge import _evidence_level


def _build_result_str(result: dict) -> str:
    """从 result 中提取构建结果字符串"""
    build_s = result.get("steps", {}).get("build", {})
    if build_s.get("status") == "skipped":
        return "skipped"
    errors = build_s.get("errors", "?")
    warnings = build_s.get("warnings", "?")
    return f"{errors}e{warnings}w"


def _sanitize_text(text: str) -> str:
    """过滤控制字符和无效 Unicode，避免 JSON 编码错误"""
    return ''.join(c for c in text if c.isprintable() or c in '\n\r\t')


def _output(result: dict, as_json: bool):
    import verify as _v
    # F-128: evidence 统一在唯一出口落字段 — main() 的失败早退 (build/
    # flash/capture 失败) 也汇到这里, 消费方无需对任何 status 特判缺键
    result["evidence"] = _evidence_level(result)
    _v._attach_config_attestation(result)
    _v._attach_audit_status(result)
    # F-147: JUnit 报告旁路 — 写失败不炸主流程, 记 junit_xml_error 拉低退出码
    if _v._JUNIT_OUT:
        jr = junit_xml.write_junit_report(result, _v._JUNIT_OUT,
                                          workspace=_v.WORKSPACE)
        if not jr.get("ok"):
            result["junit_xml_error"] = jr.get("error", "junit write failed")
    if as_json:
        # Force UTF-8 stdout for JSON output (Windows console uses GBK by default)
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        # 人类可读输出
        steps = result.get("steps", {})
        print("=" * 60)
        print("  闭环验证报告")
        print("=" * 60)

        # F-216: 内部错误 (信封兜住的未捕获异常) 没有 steps 结构, 逐段打 "?"
        # 会让人误读成"各步骤状态未知", 而非"这里炸了"。单独呈现。
        if result.get("error_type"):
            print("\n  内部错误 (未经预期路径的异常已被信封捕获):")
            print(f"    类型: {result['error_type']}")
            print(f"    信息: {result.get('error', '?')}")
            # F-217 M-1: 现场没落盘时不得照着不存在的路径说"现场在…"
            if result.get("failure_context_path"):
                print(f"    现场: {result['failure_context_path']}"
                      f"{' (含完整 traceback)' if result.get('traceback') else ''}")
            else:
                print(f"    现场: 写入失败 (期望路径 "
                      f"{result.get('failure_context_expected_path', '?')})"
                      f" —— 下方 traceback 是唯一现场")
            print("\n  这是工具链缺陷或配置问题, 不是被测工程的问题。")
            tb = result.get("traceback")
            if tb:
                print("\n--- traceback ---")
                print(tb.rstrip())
            print("\n" + "=" * 60)
            print("  Verdict: INTERNAL ERROR")
            print("=" * 60)
            return

        if result.get("preflight"):
            print("\n  预检/门禁拒绝:")
            print(f"    状态: {result.get('status')}")
            print(f"    原因: {result.get('error', '?')}")
            for _d in result.get("details") or []:
                if _d:
                    print(f"      - {_d}")
            print("\n" + "=" * 60)
            print(f"  Verdict: {str(result.get('status', '')).upper()}")
            print("=" * 60)
            return

        pcl_s = steps.get("physical_checklist", {})
        if pcl_s.get("status") == "ok":
            print(f"\n[0] Physical: OK       attested {pcl_s.get('attested_at', '?')}"
                  f" by {pcl_s.get('by', '?')}  items={pcl_s.get('items', '?')}")
        elif pcl_s.get("status") == "skipped":
            print(f"\n[0] Physical: SKIPPED  ({pcl_s.get('reason', '')})")

        build_s = steps.get("build", {})
        print(f"\n[1] Build:    {build_s.get('status', '?').upper()}"
              f"  errors={build_s.get('errors','?')}  warnings={build_s.get('warnings','?')}")

        analyze_s = steps.get("analyze", {})
        if analyze_s.get("status") != "skipped":
            print(f"[2] Analyze:  {analyze_s.get('status', '?').upper()}"
                  f"  matched={analyze_s.get('matched','?')}/{analyze_s.get('matched',0)+analyze_s.get('unmatched',0)}")

        flash_s = steps.get("flash", {})
        print(f"[3] Flash:    {flash_s.get('status', '?').upper()}")

        capture_s = steps.get("capture", {})
        print(f"[4] Capture:  {capture_s.get('status', '?').upper()}"
              f"  lines={capture_s.get('lines','?')}  method={capture_s.get('method','?')}")
        if capture_s.get("warning"):
            print(f"    >>> {capture_s['warning']}")

        pg_s = steps.get("physical_gate", {})
        if pg_s.get("status") != "skipped":
            pg_info = (f"  measured={pg_s.get('measured_toggles_per_sec','?')} toggles/s"
                       f" (expected {pg_s.get('expected_toggles_per_sec','?')}"
                       f" ±{pg_s.get('tolerance',0)*100:.0f}%)")
            print(f"[4c] Physical: {pg_s.get('status','?').upper()}{pg_info}")

        verify_s = steps.get("verify", {})
        mode_tag = "  mode=manifest" if verify_s.get("results") is not None else ""
        print(f"[5] Verify:   {verify_s.get('status', '?').upper()}{mode_tag}")
        if verify_s.get("matched"):
            print(f"    Found:     {verify_s['matched']}")
        if verify_s.get("missing"):
            print(f"    Missing:   {verify_s['missing']}")
        for r in verify_s.get("results") or []:
            label = {"pass": "[PASS]", "xfail": "[XFAIL]", "xpass": "[XPASS]",
                     "fail": "[FAIL]"}.get(r["status"], "[????]")
            extra = f"  ({r['detail']})" if r.get("detail") else ""
            print(f"    {label} {r['id']}{extra}")
        if verify_s.get("xpass_ids"):
            print(f"    >>> XPASS 落地信号: {', '.join(verify_s['xpass_ids'])}"
                  " - 请翻转对应 xfail 后重跑 <<<")

        captured = result.get("captured_output", "")
        if captured:
            print(f"\n--- Captured Output ({len(captured)} chars) ---")
            print(captured[:500])
            if len(captured) > 500:
                print(f"... ({len(captured) - 500} more chars)")

        print(f"\n{'=' * 60}")
        verdict = "PASS" if result["status"] == "ok" else "FAIL"
        print(f"  Verdict: {verdict}")
        print(f"  Elapsed: {result.get('elapsed_sec', '?')}s")
        print("=" * 60)
