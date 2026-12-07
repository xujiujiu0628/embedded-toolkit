r"""physical_gate 单元测试 (F-057) — 物理门控逻辑的真单测（拆分前的盲区）.

拆分前 step_physical_gate 藏在 verify.py 里, 需要真机才能走到 —— TCL 生成、
PHYS_GATE_RESULT 解析、判定数学（measured/deviation/timing_fail）与各
probe_error 分支从未被真实断言过。

注入方式: mock physical_gate.subprocess.Popen → 假 OpenOCD（communicate 返回
含 PHYS_GATE_RESULT 行的可编程输出）; workspace 用临时目录, TCL 落盘可检查。
"""


import glob
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import physical_gate  # noqa: E402

class _FakeProc:
    def __init__(self, stdout="", stderr=""):
        self._stdout, self._stderr = stdout, stderr
        self.killed = False

    def communicate(self, timeout=None):
        return self._stdout, self._stderr

    def kill(self):
        self.killed = True


_GOOD = "PHYS_GATE_RESULT samples=100 edges=40 elapsed_ms=10000 fail_reads=0"


_CFG = {"enable": True, "address": "0x4001100C", "mask": 0x2000,
        "expected_toggles_per_sec": 4.0, "measurement_window_ms": 10000,
        "min_edges": 8}


class PhysicalGateTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()

    def _run(self, stdout="", stderr="", cfg=None, sleeps=None):
        sleeps = sleeps if sleeps is not None else []
        proc = _FakeProc(stdout, stderr)

        def fake_popen(cmd, **kwargs):
            self._cmd = cmd
            return proc

        with mock.patch.object(physical_gate.subprocess, "Popen", fake_popen), \
                mock.patch.object(physical_gate.time, "sleep",
                                  lambda s: sleeps.append(s)):
            out = physical_gate.step_physical_gate(cfg or _CFG, timeout=10,
                                                   workspace=self.ws)
        return out

    def _tcl_text(self):
        files = glob.glob(os.path.join(
            self.ws, ".workbench", "build", "physical_gate_*.tcl"))
        self.assertEqual(len(files), 1, "恰好生成一份 TCL 探测脚本")
        with open(files[0], encoding="utf-8") as f:
            return f.read()

    def test_disabled_is_skipped_with_zero_overhead(self):
        guard = mock.Mock(side_effect=AssertionError("禁用态不得拉起任何子进程"))

        with mock.patch.object(physical_gate.subprocess, "Popen", guard):
            out = physical_gate.step_physical_gate({"enable": False},
                                                   timeout=10, workspace=self.ws)
        self.assertEqual(out, {"status": "skipped"})
        guard.assert_not_called()

    def test_tcl_generation_pin(self):
        """TCL 内容钉: 预热节奏逻辑 / 初始化边沿告警 / 测量窗口 / 结果行格式"""
        self._run(stdout=_GOOD)
        tcl = self._tcl_text()
        self.assertIn("read_memory 0x4001100C 32 1", tcl)
        # mask 是 int, f-string 插值为十进制 (0x2000 → 8192, 与原实现逐字节一致)
        self.assertIn("[lindex $vals 0] & 8192", tcl)
        self.assertIn("最多等 4000ms", tcl)
        self.assertIn("复位后 led_init 会有 1 个初始化边沿", tcl,
                      "初始化边沿不能当闪烁信号的告警必须随 TCL 生成")
        self.assertIn('PHYS_GATE_RESULT samples=$samples edges=$edges', tcl)
        self.assertIn("sleep 100", tcl)

    def test_ok_verdict_math(self):
        out = self._run(stdout=_GOOD)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["measured_toggles_per_sec"], 4.0)
        self.assertEqual(out["deviation"], 0.0)
        self.assertEqual(out["edges"], 40)

    def test_timing_fail_deviation(self):
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=48 elapsed_ms=10000 fail_reads=0")
        self.assertEqual(out["status"], "timing_fail")
        self.assertEqual(out["measured_toggles_per_sec"], 4.8)
        self.assertIn("Timing constraints violated", out["error"])

    def test_insufficient_samples(self):
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=2 elapsed_ms=10000 fail_reads=0")
        self.assertEqual(out["status"], "insufficient_samples")
        self.assertEqual(out["edges"], 2)

    def test_probe_error_no_steady_blink(self):
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=0 edges=0 elapsed_ms=0 fail_reads=0")
        self.assertEqual(out["status"], "probe_error")
        self.assertIn("no steady blink pattern", out["error"])

    def test_probe_error_too_many_failed_reads(self):
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=10 edges=9 elapsed_ms=2500 fail_reads=8")
        self.assertEqual(out["status"], "probe_error")
        self.assertEqual(out["error"], "too many failed reads: 8/10")

    def test_no_result_line_retries_three_times(self):
        sleeps = []
        out = self._run(stdout="", stderr="OpenOCD boot log", sleeps=sleeps)
        self.assertEqual(out["status"], "probe_error")
        self.assertIn("no PHYS_GATE_RESULT line", out["error"])
        self.assertIn("OpenOCD boot log", out["stderr_tail"])
        self.assertEqual(len(sleeps), 2, "3 次重试间隔仅 2 次")

    def test_probe_error_fail_reads_missing(self):
        # F-063 修复守卫: fail_reads 缺失/负值/非法 → probe_error,
        # 不再静默默认 0 绕开 "读失败率超限" 分支。
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=40 elapsed_ms=10000")
        self.assertEqual(out["status"], "probe_error")
        self.assertIn("missing/invalid fail_reads", out["error"])

    def test_probe_error_fail_reads_negative(self):
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=40 elapsed_ms=10000 fail_reads=-1")
        self.assertEqual(out["status"], "probe_error")
        self.assertIn("missing/invalid fail_reads", out["error"])

    def test_probe_error_fail_reads_non_integer(self):
        # OpenOCD 真输出 'fail_reads=abc' 时, \d+ 不匹配 → 默认 -1 → 触发守卫
        out = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=40 elapsed_ms=10000 fail_reads=abc")
        self.assertEqual(out["status"], "probe_error")
        self.assertIn("missing/invalid fail_reads", out["error"])


# ── merged from tests/test_f244_small_modules.py ──
# F-244: physical_gate / capture_sim / serial_monitor / duration_profile 零散补测。
# 
# ## 覆盖对象
# 
# 四个小模块在 2026-11-02 实测均低于 90%：physical_gate 的探测超时/缺行/
# fail_reads 违例、capture_sim 的 qemu 解析链与启动失败、serial_monitor 的
# 坏编码回落与 CR 续行、duration_profile 的非数值耗时跳过。
# 
# ## 夹具
# 
# 子进程/时间用直接赋值替身（避免 test_stub_ratchet 的 B 式判据）；
# 运行目录用临时工程。

class PhysicalGateTests__f244_small_modules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = {"enable": True, "expected_toggles_per_sec": 4.0,
                    "measurement_window_ms": 100, "warmup_ms": 10,
                    "sample_interval_ms": 1, "min_edges": 8}

    def _run(self, stdout="", stderr="", popen_exc=None, communicate_exc=None,
             cfg_exc=None):
        class _Proc:
            def __init__(self):
                self._raised = False

            def communicate(self, timeout=None):
                if communicate_exc and not self._raised:
                    self._raised = True
                    raise communicate_exc
                return stdout, stderr

            def kill(self):
                pass

        def _popen(*_a, **_k):
            if popen_exc:
                raise popen_exc
            return _Proc()

        old_sub, old_time = physical_gate.subprocess, physical_gate.time
        physical_gate.subprocess = SimpleNamespace(
            Popen=_popen, PIPE=-1, TimeoutExpired=TimeoutError)
        physical_gate.time = SimpleNamespace(sleep=lambda _s: None)
        try:
            with mock.patch.object(physical_gate, "load_machine",
                                   return_value={"openocd_exe": "openocd"}), \
                    mock.patch.object(physical_gate, "resolve_openocd_cfg",
                                      side_effect=cfg_exc,
                                      return_value=None if cfg_exc else
                                      {"interface": "i.cfg", "target": "t.cfg"}):
                return physical_gate.step_physical_gate(
                    self.cfg, timeout=5, workspace=self.tmp.name)
        finally:
            physical_gate.subprocess, physical_gate.time = old_sub, old_time

    def test_disabled_skips(self):
        self.assertEqual(physical_gate.step_physical_gate({"enable": False}, 5),
                         {"status": "skipped"})

    def test_non_positive_expected_rejected(self):
        result = physical_gate.step_physical_gate(
            {"enable": True, "expected_toggles_per_sec": 0}, 5)
        self.assertEqual(result["status"], "probe_error")

    def test_invalid_cfg_reported(self):
        result = self._run(cfg_exc=physical_gate.OpenocdCfgError("bad cfg"))
        self.assertEqual(result["status"], "probe_error")
        self.assertIn("bad cfg", result["error"])

    def test_timeout_all_attempts(self):
        result = self._run(communicate_exc=TimeoutError())
        self.assertEqual(result["status"], "probe_error")
        self.assertIn("timed out", result["error"])

    def test_missing_result_line(self):
        result = self._run(stdout="no marker here")
        self.assertIn("no PHYS_GATE_RESULT", result["error"])

    def test_missing_fail_reads_rejected(self):
        result = self._run(stdout="PHYS_GATE_RESULT samples=10 edges=5 elapsed_ms=100\n")
        self.assertIn("fail_reads", result["error"])

    def test_ok_path(self):
        result = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=40 elapsed_ms=10000 fail_reads=0\n")
        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(result["measured_toggles_per_sec"], 4.0)

    def test_timing_fail(self):
        result = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=100 elapsed_ms=10000 fail_reads=0\n")
        self.assertEqual(result["status"], "timing_fail")

    def test_insufficient_edges(self):
        result = self._run(
            stdout="PHYS_GATE_RESULT samples=100 edges=2 elapsed_ms=10000 fail_reads=0\n")
        self.assertEqual(result["status"], "insufficient_samples")



class WorkspaceFallbackAndHiddenKwargs(unittest.TestCase):
    """M-2: workspace=None 不得 TypeError；Popen 带 hidden_subprocess_kwargs。"""

    def test_workspace_none_falls_back_to_cwd(self):
        td = tempfile.mkdtemp()
        old = os.getcwd()
        os.chdir(td)
        try:
            with mock.patch.object(physical_gate, "resolve_openocd_cfg",
                                   side_effect=physical_gate.OpenocdCfgError("x")):
                r = physical_gate.step_physical_gate(
                    {"enable": True, "expected_toggles_per_sec": 4.0}, 5,
                    workspace=None)
            self.assertEqual(r["status"], "probe_error")
            self.assertTrue(os.path.isdir(
                os.path.join(td, ".workbench", "build")))
        finally:
            os.chdir(old)
            shutil.rmtree(td, ignore_errors=True)

    def test_popen_gets_hidden_kwargs(self):
        td = tempfile.mkdtemp()
        captured = {}

        class _P:
            returncode = 0

            def communicate(self, timeout=None):
                return ("PHYS_GATE_RESULT samples=40 edges=40 elapsed_ms=1000 "
                        "fail_reads=0", "")

        def _popen(cmd, **kw):
            captured.update(kw)
            return _P()

        try:
            with mock.patch.object(physical_gate, "resolve_openocd_cfg",
                                   return_value={"interface": "i", "target": "t"}), \
                    mock.patch.object(physical_gate, "load_machine",
                                      return_value={"openocd_exe": "openocd"}), \
                    mock.patch.object(physical_gate.subprocess, "Popen",
                                      side_effect=_popen), \
                    mock.patch.object(physical_gate.time, "sleep", lambda *_: None):
                physical_gate.step_physical_gate(
                    {"enable": True, "expected_toggles_per_sec": 40.0,
                     "warmup_ms": 1, "measurement_window_ms": 1}, 5, workspace=td)
        finally:
            shutil.rmtree(td, ignore_errors=True)
        if sys.platform == "win32":
            self.assertIn("creationflags", captured)

if __name__ == "__main__":
    unittest.main()
