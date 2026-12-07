r"""F-237: phase_minus_one 的 CLI、占用表三态与裁定出口补测。

## 覆盖对象

`scripts/phase_minus_one.py` 此前 63% 覆盖（2026-11-02 实测）：`cmd_list`、
`main` 派发、`load_fixed_pins` 的损坏/非对象分支、以及 BLOCKED 退出码
（F-196 T2 的 fail-loud 出口）从未执行。

## 夹具

- 占用表三态：无 workspace / 文件在场合法 / 文件在场但损坏 —— 直接调
  `load_fixed_pins`，不依赖真实工程；
- CLI：临时工程只放 `.workbench/config.json`（+ 可选 `fixed_pins.json`），
  真实 `data/stm32f103-ref.json` 只读消费。
"""


import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from contextlib import redirect_stderr
import io
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import phase_minus_one  # noqa: E402


# ── merged from tests/test_f237_phase_minus_one.py ──
# F-237: phase_minus_one 的 CLI、占用表三态与裁定出口补测。
# 
# ## 覆盖对象
# 
# `scripts/phase_minus_one.py` 此前 63% 覆盖（2026-11-02 实测）：`cmd_list`、
# `main` 派发、`load_fixed_pins` 的损坏/非对象分支、以及 BLOCKED 退出码
# （F-196 T2 的 fail-loud 出口）从未执行。
# 
# ## 夹具
# 
# - 占用表三态：无 workspace / 文件在场合法 / 文件在场但损坏 —— 直接调
#   `load_fixed_pins`，不依赖真实工程；
# - CLI：临时工程只放 `.workbench/config.json`（+ 可选 `fixed_pins.json`），
#   真实 `data/stm32f103-ref.json` 只读消费。

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SCRIPTS = os.path.join(ROOT, "scripts")


SCRIPT = os.path.join(SCRIPTS, "phase_minus_one.py")


def _run(cwd: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=cwd, timeout=120, env=env,
    )


class FixedPinsTests(unittest.TestCase):
    def test_no_workspace_returns_none(self):
        self.assertIsNone(phase_minus_one.load_fixed_pins(None))

    def test_missing_file_returns_none(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            self.assertIsNone(phase_minus_one.load_fixed_pins(tmp))

    def test_valid_map_returned(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            os.makedirs(os.path.join(tmp, ".workbench"))
            with open(os.path.join(tmp, ".workbench", "fixed_pins.json"), "w", encoding="utf-8") as fh:
                json.dump({"PB6": "I2C1 SCL"}, fh)
            self.assertEqual(phase_minus_one.load_fixed_pins(tmp), {"PB6": "I2C1 SCL"})

    def test_corrupt_json_returns_sentinel(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            os.makedirs(os.path.join(tmp, ".workbench"))
            path = os.path.join(tmp, ".workbench", "fixed_pins.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            result = phase_minus_one.load_fixed_pins(tmp)
        self.assertIsInstance(result, phase_minus_one.FixedPinsCorrupt)
        self.assertEqual(result.path, path)

    def test_non_object_returns_sentinel(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            os.makedirs(os.path.join(tmp, ".workbench"))
            with open(os.path.join(tmp, ".workbench", "fixed_pins.json"), "w", encoding="utf-8") as fh:
                json.dump(["PB6"], fh)
            result = phase_minus_one.load_fixed_pins(tmp)
        self.assertIsInstance(result, phase_minus_one.FixedPinsCorrupt)


class CmdListTests(unittest.TestCase):
    def test_lists_full_and_partial_counts(self):
        ref = {
            "peripherals": {"USART1": {"bus": "APB2", "base": "0x40013800"}},
            "_relationships": {"I2C1": {"bus": "APB1", "pins": ["PB6"]}},
        }
        buf = StringIO()
        with redirect_stdout(buf):
            phase_minus_one.cmd_list(ref)
        out = buf.getvalue()
        self.assertIn("USART1", out)
        self.assertIn("I2C1", out)
        self.assertIn("FULL:  1 peripherals", out)
        self.assertIn("PARTIAL: 1 peripherals", out)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.proj, ".workbench"))
        with open(os.path.join(self.proj, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")

    def _write_fixed_pins(self, content: str) -> None:
        with open(os.path.join(self.proj, ".workbench", "fixed_pins.json"), "w", encoding="utf-8") as fh:
            fh.write(content)

    def test_list_flag_prints_coverage(self):
        proc = _run(self.proj, "--list")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("FULL:", proc.stdout)
        self.assertIn("STM32F103C8T6", proc.stdout)

    def test_no_arguments_prints_help(self):
        proc = _run(self.proj)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Example:", proc.stdout)

    def test_known_peripheral_json_output(self):
        proc = _run(self.proj, "-p", "USART1", "--json")
        self.assertEqual(proc.returncode, 0)
        result = json.loads(proc.stdout)
        self.assertEqual(result["chip"], "STM32F103C8T6")
        self.assertIn(result["verdict"], {"OK", "OK_WITH_WARNINGS"})
        self.assertEqual(result["checks"]["kb_coverage"]["status"], "FULL")

    def test_unknown_peripheral_blocks_as_unknown(self):
        """不在 KB 的外设 → UNKNOWN → BLOCKED（F-194: 未知不放行）。"""
        proc = _run(self.proj, "-p", "NOPE", "--json")
        self.assertEqual(proc.returncode, 1)
        result = json.loads(proc.stdout)
        self.assertEqual(result["checks"]["kb_coverage"]["status"], "NONE")
        self.assertEqual(result["checks"]["chip_support"]["status"], "UNKNOWN")
        self.assertEqual(result["verdict"], "BLOCKED")

    def test_unavailable_peripheral_blocks_with_exit_one(self):
        proc = _run(self.proj, "-p", "DAC", "--json")
        self.assertEqual(proc.returncode, 1)
        result = json.loads(proc.stdout)
        self.assertEqual(result["checks"]["chip_support"]["status"], "UNAVAILABLE")
        self.assertEqual(result["verdict"], "BLOCKED")

    def test_corrupt_fixed_pins_blocks(self):
        self._write_fixed_pins("{broken")
        proc = _run(self.proj, "-p", "USART1", "--json")
        self.assertEqual(proc.returncode, 1)
        result = json.loads(proc.stdout)
        self.assertEqual(result["checks"]["pin_conflict"]["status"], "CORRUPT")
        self.assertEqual(result["verdict"], "BLOCKED")

    def test_pin_conflict_blocks(self):
        self._write_fixed_pins(json.dumps({"PB6": "I2C1 SCL (OLED)"}))
        proc = _run(self.proj, "-p", "USART1", "--pins", "PB6", "--json")
        self.assertEqual(proc.returncode, 1)
        result = json.loads(proc.stdout)
        self.assertEqual(result["checks"]["pin_conflict"]["status"], "CONFLICT")

    def test_shared_bus_pin_is_not_conflict(self):
        self._write_fixed_pins(json.dumps({"PB6": "I2C1 SCL (OLED)"}))
        proc = _run(self.proj, "-p", "I2C1", "--pins", "PB6", "--json")
        self.assertEqual(proc.returncode, 0)
        result = json.loads(proc.stdout)
        self.assertEqual(result["checks"]["pin_conflict"]["status"], "OK")
        self.assertIn("share bus", result["checks"]["pin_conflict"]["detail"])


# ── merged from tests/test_f237_cli_inprocess.py ──
# F-237: CLI 入口的进程内调用补测（覆盖率可计量）。
# 
# ## 为什么另起一层
# 
# `tests/test_f237_*.py` 里的 CLI 用例走子进程，验证的是**真实退出码**；
# 但 `coverage run` 默认不追踪子进程，那些行在报告里仍是未覆盖。本文件在
# 进程内调 `main()`（patched argv + 重定向 stdout/stderr + 捕获 SystemExit），
# 让 CLI 分支真正进入覆盖率账本。两层并存：子进程钉 rc，进程内钉覆盖。
# 
# ## 纪律
# 
# - 每个用例跑完恢复 `sys.argv` / cwd / 模块全局（`cube_usercode` 有
#   `_bind_roots` 缓存，必须复位，否则用例间互相污染）；
# - 断言看真实输出片段，不只看"没抛异常"。

def _call(main_func, *argv):
    """进程内调 main(): 返回 (rc, stdout, stderr)；SystemExit 转 rc。

    直接赋值 sys.argv 并在 finally 恢复，不用 ``mock.patch.object(sys, ...)``
    —— 后者会被 test_stub_ratchet 记为新增全局打桩（B 式）；本层只需要
    一个可恢复的 argv 替换，不涉及全局库对象置桩。
    """
    old_argv = sys.argv
    sys.argv = ["prog", *argv]
    out, err = StringIO(), StringIO()
    rc = None
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = main_func()
            except SystemExit as exc:
                rc = exc.code if exc.code is not None else 0
    finally:
        sys.argv = old_argv
    return rc, out.getvalue(), err.getvalue()


class PhaseMinusOneCliInProcessTests(unittest.TestCase):
    def test_list(self):
        rc, out, _ = _call(phase_minus_one.main, "--list")
        self.assertIsNone(rc)
        self.assertIn("FULL:", out)

    def test_no_arguments_prints_help(self):
        rc, out, _ = _call(phase_minus_one.main)
        self.assertIsNone(rc)
        self.assertIn("Example:", out)

    def test_known_peripheral_json(self):
        rc, out, _ = _call(phase_minus_one.main, "-p", "USART1", "--json")
        self.assertIsNone(rc)
        self.assertEqual(json.loads(out)["checks"]["kb_coverage"]["status"], "FULL")

    def test_unavailable_peripheral_blocks(self):
        rc, out, _ = _call(phase_minus_one.main, "-p", "DAC", "--json")
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["verdict"], "BLOCKED")


# ── merged from tests/test_f245_tail.py ──
# F-245: 尾部模块（wb_runtime / failure_context / evidence_export / audit）补测。
# 
# ## 覆盖对象
# 
# - `wb_runtime`：`save_local_config` 的损坏拒绝与新建、`normalize_path_with_base`；
# - `failure_context`：timing_fail / physical_gate_failed / XPASS / missing 四种
#   agent_hint；
# - `evidence_export`：`render_release_summary` 的非列表字段坏型注记；
# - `phase_minus_one`：`check_kb_coverage` 的 PARTIAL 分支、`load_issues` 缺失；
# - `release_audit`：`main` 的 --tag/--all 文本与 JSON 出口。

class PhaseMinusOneTailTests(unittest.TestCase):
    def test_partial_coverage_status(self):
        ref = {"peripherals": {}, "_relationships": {"I2C1": {"bus": "APB1", "pins": ["PB6"]}}}
        result = phase_minus_one.check_kb_coverage("I2C1", ref)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertIn("pins", result["detail"])

    def test_load_issues_missing_file(self):
        with mock.patch.object(phase_minus_one, "ISSUES_PATH",
                               os.path.join(tempfile.gettempdir(), "no-issues.json")):
            self.assertEqual(phase_minus_one.load_issues(), {})


# ── merged from tests/test_f243_phase_and_gcc.py ──
# F-243: phase_minus_one 人读输出 + gcc_build 预检/命令构造补测。
# 
# ## 覆盖对象
# 
# - `phase_minus_one`：main 的非 JSON 人读分支（图标/推荐项输出，84%→）；
# - `gcc_build`：`_run_make` 的 clean/rebuild/build 三种命令、`main` 的
#   toolchain 解析失败与预检缺工具两条错误出口、`_makefile_vars` 的 `:=`/`?=`
#   算符、`_parse_log_metrics` 的缺失文件回落（80%→）。

def _call__f243_phase_and_gcc(module, argv, **patches):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = [module.__name__ + ".py", *argv]
    try:
        with mock.patch.multiple(module, **patches) if patches else _null():
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = module.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class _null:
    def __enter__(self):
        return self

    def __exit__(self, *_x):
        return False


class PhaseHumanOutputTests(unittest.TestCase):
    def test_human_output_shows_verdict_and_recommendations(self):
        result = {
            "target": "I2C1 driver",
            "verdict": "OK_WITH_WARNINGS",
            "checks": {
                "chip_support": {"status": "OK", "detail": "ok"},
                "pin_conflict": {"status": "CONFLICT", "detail": "PB6 used",
                                 "shared": ["PB6: I2C1 (same)"]},
            },
            "recommendations": ["review carefully"],
        }
        rc, out, _ = _call__f243_phase_and_gcc(phase_minus_one, ["-p", "I2C1", "--pins", "PB6"],
                           run_check=lambda *a, **k: result)
        self.assertIsNone(rc)
        self.assertIn("[PASS]", out)
        self.assertIn("[FAIL]", out)
        self.assertIn("PB6: I2C1 (same)", out)
        self.assertIn("Verdict: OK_WITH_WARNINGS", out)
        self.assertIn("review carefully", out)


if __name__ == "__main__":
    unittest.main()
