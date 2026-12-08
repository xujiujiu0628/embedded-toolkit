"""backend 烧录/采集窗接口 (verify 拆分 · backend)。

烧录 (OpenOCD program / esptool) 派发，以及采集超时 (OpenOCD 卡死) 的部分
输出回收与诚实归因。执行原语 (``run_cmd`` / ``openocd_target`` /
``esp_runtime`` / ``marker_present`` / ``output`` / ``save_failure_context`` …)
由调用方 ``verify.py`` 在调用点显式注入；本模块**不反向 import verify**
（严格单向分层）。
"""
import os
import sys


def step_flash(hex_file: str, config: dict | None = None, *, workspace,
               esp_runtime, openocd_target, run_cmd, marker_present,
               action_done_cmd, openocd_cfg_error) -> dict:
    """步骤 3: 烧录 (flash.backend 派发: openocd[默认] | esptool[F-174])"""
    if not hex_file:
        # F-007: blink 退役后旧默认 obj/blink.hex 已移除; --no-build 无产物须明说
        return {"status": "error",
                "message": ("无可用 hex 产物 (--no-build 且 state.json 无 "
                            "last_build.hex_file): 先完整构建一次")}
    if not os.path.exists(os.path.join(workspace, hex_file)):
        return {"status": "error", "message": f"hex file not found: {hex_file}"}

    # F-174: ESP32 esptool 后端 — 地址表交给 idf.py flash (esp_runtime 内)
    flash_cfg = (config or {}).get("flash", {}) or {}
    if flash_cfg.get("backend", "openocd") == "esptool":
        return esp_runtime.step_flash_esptool(
            flash_cfg, workspace=workspace,
            idf_cfg=(config or {}).get("idf", {}) or {})

    hex_abs = os.path.join(workspace, hex_file)
    try:
        oc_target = openocd_target()
    except openocd_cfg_error as e:
        return {"status": "error", "message": str(e)}
    cmd = [oc_target["exe"]]
    for c in oc_target["cfg_list"]:
        cmd.extend(["-f", c])
    cmd.extend([
        # F-163 (L-4): program 串拆序 — verify 不带 reset, 串尾 echo 构造性标记
        # 先于 exit (exit 截胡时标记 echo 不会在场, 这正是"脚本没跑完"的构造性
        # 证据方向); reset 由主流程 post_reset (F-129) 与 capture 会话各自的
        # reset halt 起点负责, 真机复验结论回填见 CHANGELOG F-163
        "-c", f"program {{{hex_abs}}} verify",
        "-c", action_done_cmd,
        "-c", "exit",
    ])
    result = run_cmd(cmd, timeout=30)
    if result["status"] == "ok" and not marker_present(
            result.get("stdout", "") + result.get("stderr", "")):
        # F-163 (N-3): exit 0 但串尾标记缺席 = OpenOCD 提前退出, 脚本没跑完 —
        # 不许按成功入账 (构造性证据优先于退出码)
        return {"status": "error",
                "message": ("action_incomplete: 构造性标记缺席 — OpenOCD exit 0 "
                            "但 program 串未跑完 (串尾 echo 未出现), 拒绝按成功入账")}
    return result


def _finish_capture_timeout(proc, result: dict, capture_timeout: int,
                            max_retries: int, as_json: bool, lease=None,
                            method: str = "semihosting",
                            tool: str = "OpenOCD", *, filter_capture_lines,
                            sanitize_text, release_hw_lease,
                            save_failure_context, output, workspace):
    """F-003: OpenOCD 卡死超时 — 回收部分输出并诚实判 capture_failed。

    旧行为丢弃已收输出并按 capture ok(lines=0) 入账, 把"采集工具超时"
    伪装成"程序无输出"归因。正常路径 OpenOCD 必然经 sleep+halt+shutdown
    退出, 超时只发生在工具自身卡死 — 输出不可信但部分留证仍有价值。
    待真机终判: 修复前后需各跑一次真机确认归因链。
    F-150: method/tool 参数化 — sim 后端 (qemu) 复用同一收尸/归因出口。"""
    proc.kill()
    try:
        stdout, stderr = proc.communicate(timeout=5)
    except Exception:
        stdout, stderr = "", ""
    partial = filter_capture_lines((stdout or "") + (stderr or ""))
    result["steps"]["capture"] = {
        "status": "error", "method": method,
        "timeout_sec": capture_timeout,
        "lines": len(partial),
        "partial_output": sanitize_text("\n".join(partial))[:2000],
        "error": (f"{tool} 未在 {capture_timeout + 30}s 内退出 — 采集超时"
                  "是工具故障, 非'程序无输出' (F-003)"),
    }
    result["status"] = "capture_failed"
    result["error"] = "capture 超时: OpenOCD 卡死, 部分输出已存失败现场"
    release_hw_lease(lease)   # F-131: 超时出口也必须放掉硬件租约
    save_failure_context(result, max_retries, capture_text="\n".join(partial),
                         workspace=workspace)
    output(result, as_json)
    sys.exit(1)
