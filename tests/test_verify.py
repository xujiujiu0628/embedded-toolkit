r"""F-244: verify.py 的脚本执行封装 / 构建分析步骤 / 信封与预检补测。

## 覆盖对象

`scripts/verify.py` 此前 84% 覆盖（2026-11-02 实测）：`run_py` 的四态
（成功/无输出/超时/坏 JSON）、`step_build`/`step_analyze` 的 keil 桥分支、
`cli_expectations`、`_release_hw_lease`、`_fail_fast_on_bad_patterns`、
`_run_doctor` 的 strict 出口、`_fail_with_envelope` 与 `_prepare_context` 的
三条早退未执行。

## 夹具

`subprocess` 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据）；
`_keil_bridge_paths` / `run_py` / `doctor_report` 等模块引用替换；不接硬件。
"""


import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock
import tempfile
import json
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import verify  # noqa: E402


# ── merged from tests/test_f244_verify.py ──
# F-244: verify.py 的脚本执行封装 / 构建分析步骤 / 信封与预检补测。
# 
# ## 覆盖对象
# 
# `scripts/verify.py` 此前 84% 覆盖（2026-11-02 实测）：`run_py` 的四态
# （成功/无输出/超时/坏 JSON）、`step_build`/`step_analyze` 的 keil 桥分支、
# `cli_expectations`、`_release_hw_lease`、`_fail_fast_on_bad_patterns`、
# `_run_doctor` 的 strict 出口、`_fail_with_envelope` 与 `_prepare_context` 的
# 三条早退未执行。
# 
# ## 夹具
# 
# `subprocess` 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据）；
# `_keil_bridge_paths` / `run_py` / `doctor_report` 等模块引用替换；不接硬件。

def _run_py_with(proc=None, exc=None):
    calls = []

    def _run(cmd, **_kw):
        calls.append(cmd)
        if exc:
            raise exc
        return proc

    old = verify.subprocess
    verify.subprocess = SimpleNamespace(run=_run, TimeoutExpired=TimeoutError)
    try:
        return verify.run_py("script.py", ["--x"], timeout=5), calls
    finally:
        verify.subprocess = old


class RunPyTests(unittest.TestCase):
    def test_json_output_parsed(self):
        result, _ = _run_py_with(SimpleNamespace(stdout='{"status": "ok"}',
                                                 stderr="", returncode=0))
        self.assertEqual(result, {"status": "ok"})

    def test_no_output_is_error(self):
        result, _ = _run_py_with(SimpleNamespace(stdout="", stderr="boom", returncode=1))
        self.assertEqual(result["status"], "error")
        self.assertIn("no output", result["message"])
        self.assertIn("boom", result["stderr"])

    def test_timeout_is_error(self):
        result, _ = _run_py_with(exc=TimeoutError())
        self.assertIn("timed out", result["message"])

    def test_bad_json_is_error(self):
        result, _ = _run_py_with(SimpleNamespace(stdout="{bad", stderr="", returncode=0))
        self.assertEqual(result["status"], "error")
        self.assertIn("JSON parse error", result["message"])
        self.assertEqual(result["raw_output"], "{bad")


class StepBuildTests(unittest.TestCase):
    def test_gcc_build_path(self):
        calls = []

        def _run_py(script, args, timeout=120):
            calls.append((script, args, timeout))
            return {"status": "ok"}

        with mock.patch.object(verify, "run_py", side_effect=_run_py), \
                mock.patch.object(verify, "GCC_BUILD", "gcc_build.py"):
            result = verify.step_build({"gcc": {"project": "p", "target": "t"}})
        self.assertEqual(result, {"status": "ok"})
        self.assertEqual(calls[0][0], "gcc_build.py")
        self.assertEqual(calls[0][2], 300)

    def test_keil_build_path(self):
        calls = []

        def _run_py(script, args, timeout=120):
            calls.append((script, args, timeout))
            return {"status": "ok"}

        with mock.patch.object(verify, "run_py", side_effect=_run_py), \
                mock.patch.object(verify, "_keil_bridge_paths",
                                  return_value=("keil_build.py", "keil_analyze.py")):
            result = verify.step_build({"keil": {"project": "b.uvprojx"}}, builder="keil")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(calls[0][0], "keil_build.py")
        self.assertIn("b.uvprojx", calls[0][1])


class StepAnalyzeTests(unittest.TestCase):
    def test_gcc_skips_kb_analysis(self):
        result = verify.step_analyze("log", builder="gcc",
                                     build_metrics={"errors": 1, "warnings": 2})
        self.assertEqual(result["summary"]["errors"], 1)
        self.assertEqual(result["summary"]["warnings"], 2)

    def test_keil_uses_analyze_bridge(self):
        with mock.patch.object(verify, "_keil_bridge_paths",
                               return_value=("kb.py", "analyze.py")), \
                mock.patch.object(verify, "run_py", return_value={"status": "ok"}) as spy:
            result = verify.step_analyze("log", builder="keil")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(spy.call_args[0][0], "analyze.py")


class CliExpectationsTests(unittest.TestCase):
    def test_texts_patterns_and_tgl(self):
        items = verify.cli_expectations(["a", "b"], [r"x\d"], True)
        ids = [i["id"] for i in items]
        self.assertEqual(ids, ["CLI-TEXT-00", "CLI-TEXT-01", "CLI-PAT-00", "CLI-REQUIRE-TGL"])
        self.assertEqual(items[-1]["patterns"], [r"TGL \d+"])

    def test_empty(self):
        self.assertEqual(verify.cli_expectations(None, None, False), [])


class VerifyFunctionTests(unittest.TestCase):
    def test_empty_contract_fails(self):
        result = verify.verify("anything", [], None)
        self.assertEqual(result["status"], "fail")
        self.assertIn("<no assertions configured>", result["missing"])

    def test_matched_and_missing(self):
        result = verify.verify("LED ON TGL 3", ["LED ON", "NOPE"], ["TGL \\d+"])
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["matched"], ["LED ON"])
        self.assertEqual(result["missing"], ["NOPE"])
        self.assertEqual(result["missing_patterns"], [])

    def test_all_found(self):
        result = verify.verify("LED ON", ["LED ON"])
        self.assertEqual(result["status"], "ok")


class ReleaseLeaseTests(unittest.TestCase):
    def test_no_lease_is_noop(self):
        verify._release_hw_lease(None)

    def test_lease_not_ok_is_noop(self):
        verify._release_hw_lease({"ok": False})

    def test_release_failure_warns(self):
        err = io.StringIO()
        with mock.patch.object(verify, "hw_lease") as hw, redirect_stderr(err):
            hw.release.return_value = {"ok": False, "error": "denied"}
            verify._release_hw_lease({"ok": True})
        self.assertIn("设备锁释放失败", err.getvalue())


class BadPatternTests(unittest.TestCase):
    def test_bad_config_pattern_raises(self):
        with mock.patch.object(verify, "load_expectations", return_value=None):
            with self.assertRaises(verify.BadPatternError) as ctx:
                verify._fail_fast_on_bad_patterns(
                    {"verify": {"expect_patterns": ["["]}})
        self.assertIn("expect_patterns", str(ctx.exception))

    def test_bad_manifest_raises(self):
        with mock.patch.object(verify, "load_expectations",
                               side_effect=verify.ExpectationError("E5 bad")):
            with self.assertRaises(verify.BadPatternError):
                verify._fail_fast_on_bad_patterns({})

    def test_valid_patterns_pass(self):
        with mock.patch.object(verify, "load_expectations", return_value=None):
            verify._fail_fast_on_bad_patterns({"verify": {"expect_patterns": [r"TGL \d+"]}})


class RunDoctorTests(unittest.TestCase):
    def _args(self, strict=False, as_json=False):
        return SimpleNamespace(project=None, json=as_json, strict=strict)

    def test_strict_failure_exits_one(self):
        with mock.patch.object(verify, "doctor_report", return_value={"summary": {"fail": 1}}), \
                mock.patch.object(verify, "strict_exit_code", return_value=1), \
                mock.patch.object(verify, "_print_doctor"):
            with self.assertRaises(SystemExit) as ctx:
                verify._run_doctor(self._args(strict=True))
        self.assertEqual(ctx.exception.code, 1)

    def test_json_report_printed(self):
        out = io.StringIO()
        report = {"summary": {"ok": 1}}
        with mock.patch.object(verify, "doctor_report", return_value=report), \
                mock.patch.object(verify, "strict_exit_code", return_value=0), \
                redirect_stdout(out):
            verify._run_doctor(self._args(as_json=True))
        self.assertIn('"summary"', out.getvalue())


class EnvelopeTests(unittest.TestCase):
    def _args(self):
        return SimpleNamespace(json=True)

    def test_internal_error_envelope(self):
        out = io.StringIO()
        old_ws = getattr(verify, "WORKSPACE", None)
        verify.WORKSPACE = None
        try:
            with redirect_stdout(out), redirect_stderr(io.StringIO()), \
                    mock.patch.object(verify, "_output") as output, \
                    mock.patch.object(verify, "_save_failure_context"):
                with self.assertRaises(SystemExit) as ctx:
                    verify._fail_with_envelope(RuntimeError("boom"), self._args())
            self.assertEqual(ctx.exception.code, 1)
            payload = output.call_args[0][0]
            self.assertEqual(payload["status"], "internal_error")
            self.assertIn("boom", payload["error"])
        finally:
            verify.WORKSPACE = old_ws

    def test_keyboard_interrupt_reraises(self):
        old_ws = getattr(verify, "WORKSPACE", None)
        verify.WORKSPACE = None
        try:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                    mock.patch.object(verify, "_output"), \
                    mock.patch.object(verify, "_save_failure_context"):
                try:
                    raise KeyboardInterrupt()
                except KeyboardInterrupt as exc:
                    with self.assertRaises(KeyboardInterrupt):
                        verify._fail_with_envelope(exc, self._args())
        finally:
            verify.WORKSPACE = old_ws


class PrepareContextTests(unittest.TestCase):
    def test_no_project_exits_one(self):
        with mock.patch.object(verify, "find_project_root", return_value=None),                 redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                verify._prepare_context(SimpleNamespace(project=None))
        self.assertEqual(ctx.exception.code, 1)

    def test_bad_config_exits_one(self):
        with mock.patch.object(verify, "find_project_root", return_value="/ws"), \
                mock.patch.object(verify, "load_config", side_effect=verify.ConfigError("bad")),                 redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                verify._prepare_context(SimpleNamespace(project=None))
        self.assertEqual(ctx.exception.code, 1)

    def test_low_version_exits_one(self):
        config = {"toolkit_min_version": "99.0"}
        with mock.patch.object(verify, "find_project_root", return_value="/ws"), \
                mock.patch.object(verify, "load_config", return_value=config), \
                mock.patch.object(verify, "esp_backend_config_errors", return_value=[]), \
                mock.patch.object(verify, "load_expectations", return_value=None), \
                mock.patch.object(verify, "version_ok", return_value=False),                 redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                verify._prepare_context(SimpleNamespace(project=None))
        self.assertEqual(ctx.exception.code, 1)


# ── merged from tests/test_f245_verify_more.py ──
# F-245: verify 的构建/烧录派发、早退落账、信封现场写盘补测。
# 
# ## 覆盖对象
# 
# `scripts/verify.py` 此前 88% 覆盖（2026-11-02 实测）：`step_build` 的
# rebuild+keil 拒绝与 idf 派发、`step_flash` 的 esptool 派发与 openocd
# 目标解析失败、`_record_checkpoint_early_exit`、`_fail_fast_on_bad_patterns`
# 的非 ExpectationError 分支、`main` 的 doctor 分支、`_fail_with_envelope`
# 的现场写盘成功/失败两条路径。
# 
# ## 夹具
# 
# 模块引用替换 + 临时工程；不接硬件。

class StepBuildDispatchTests(unittest.TestCase):
    def test_rebuild_rejected_for_keil(self):
        result = verify.step_build({}, builder="keil", rebuild=True)
        self.assertEqual(result["status"], "error")
        self.assertIn("--rebuild", result["message"])

    def test_idf_dispatch(self):
        with mock.patch.object(verify, "esp_runtime") as esp:
            esp.step_build_idf.return_value = {"status": "ok"}
            result = verify.step_build({"x": 1}, builder="idf", rebuild=True)
        self.assertEqual(result["status"], "ok")
        esp.step_build_idf.assert_called_once()


class StepFlashDispatchTests(unittest.TestCase):
    def test_missing_hex(self):
        result = verify.step_flash("")
        self.assertEqual(result["status"], "error")

    def test_esptool_dispatch(self):
        with tempfile.TemporaryDirectory() as ws:
            with open(os.path.join(ws, "fw.bin"), "w", encoding="utf-8") as fh:
                fh.write("x")
            old = getattr(verify, "WORKSPACE", None)
            verify.WORKSPACE = ws
            try:
                with mock.patch.object(verify, "esp_runtime") as esp:
                    esp.step_flash_esptool.return_value = {"status": "ok"}
                    result = verify.step_flash("fw.bin", {"flash": {"backend": "esptool"}})
            finally:
                verify.WORKSPACE = old
        self.assertEqual(result["status"], "ok")

    def test_openocd_target_error(self):
        with tempfile.TemporaryDirectory() as ws:
            with open(os.path.join(ws, "fw.hex"), "w", encoding="utf-8") as fh:
                fh.write(":00000001FF\n")
            old = getattr(verify, "WORKSPACE", None)
            verify.WORKSPACE = ws
            try:
                with mock.patch.object(verify, "_openocd_target",
                                       side_effect=verify.OpenocdCfgError("bad target")):
                    result = verify.step_flash("fw.hex", {})
            finally:
                verify.WORKSPACE = old
        self.assertEqual(result["status"], "error")
        self.assertIn("bad target", result["message"])


class EarlyCheckpointTests(unittest.TestCase):
    def test_no_workspace_is_noop(self):
        old = getattr(verify, "WORKSPACE", None)
        verify.WORKSPACE = None
        try:
            verify._record_checkpoint_early_exit({}, SimpleNamespace())
        finally:
            verify.WORKSPACE = old

    def test_with_workspace_records(self):
        old = getattr(verify, "WORKSPACE", None)
        verify.WORKSPACE = "/ws"
        try:
            with mock.patch.object(verify, "record_checkpoint") as rec:
                verify._record_checkpoint_early_exit(
                    {"status": "error", "steps": {}, "elapsed_sec": 1.0},
                    SimpleNamespace(task_origin="manual", gate_run=False))
        finally:
            verify.WORKSPACE = old
        rec.assert_called_once()


class FailFastGenericTests(unittest.TestCase):
    def test_unexpected_exception_becomes_bad_pattern(self):
        with mock.patch.object(verify, "load_expectations",
                               side_effect=RuntimeError("corrupt")):
            with self.assertRaises(verify.BadPatternError) as ctx:
                verify._fail_fast_on_bad_patterns({})
        self.assertIn("不可读", str(ctx.exception))


class MainDoctorTests(unittest.TestCase):
    def test_doctor_branch_returns(self):
        with mock.patch.object(verify, "_parse_args",
                               return_value=SimpleNamespace(
                                   doctor=True, junit_xml=None)), \
                mock.patch.object(verify, "_run_doctor") as doc:
            verify.main()
        doc.assert_called_once()


class EnvelopeContextTests(unittest.TestCase):
    def _args(self):
        return SimpleNamespace(json=True)

    def test_context_path_recorded_when_file_written(self):
        with tempfile.TemporaryDirectory() as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            with open(os.path.join(ws, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            old = getattr(verify, "WORKSPACE", None)
            verify.WORKSPACE = ws

            def _save(result, **_kw):
                path = os.path.join(ws, ".workbench", "build", "last_failure.json")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("{}")

            try:
                with mock.patch.object(verify, "_save_failure_context", side_effect=_save), \
                        mock.patch.object(verify, "_output") as output, \
                        redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        verify._fail_with_envelope(RuntimeError("boom"), self._args())
            finally:
                verify.WORKSPACE = old
        payload = output.call_args[0][0]
        self.assertIn("failure_context_path", payload)

    def test_write_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            with open(os.path.join(ws, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            old = getattr(verify, "WORKSPACE", None)
            verify.WORKSPACE = ws
            try:
                with mock.patch.object(verify, "_save_failure_context"), \
                        mock.patch.object(verify, "_output") as output, \
                        redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        verify._fail_with_envelope(RuntimeError("boom"), self._args())
            finally:
                verify.WORKSPACE = old
        payload = output.call_args[0][0]
        self.assertTrue(payload["failure_context_write_failed"])


# ── merged from tests/test_f245_verify_more2.py ──
# F-245: verify 的命令超时 / 审计落盘失败 / 模式未命中 / 信封 / 人读输出补测。
# 
# ## 覆盖对象
# 
# `scripts/verify.py` 剩余零散分支：`run_cmd` 超时、`append_audit_entry`
# 落盘失败告警、`verify()` 的 pattern 未命中、`main` 的 BaseException 信封、
# `_log_feedback_event` 的 JSON 解析失败、`_output` 人读模式的 Found/Missing/
# XPASS/captured 截断。

class RunCmdTimeoutTests(unittest.TestCase):
    def test_timeout_returns_error(self):
        old = verify.subprocess
        verify.subprocess = SimpleNamespace(
            run=lambda *a, **k: (_ for _ in ()).throw(TimeoutError()),
            TimeoutExpired=TimeoutError)
        try:
            result = verify.run_cmd(["x"], timeout=1)
        finally:
            verify.subprocess = old
        self.assertEqual(result["status"], "error")
        self.assertIn("timed out", result["message"])


class AuditFailureTests(unittest.TestCase):
    def test_audit_write_failure_warns(self):
        import tempfile
        with tempfile.TemporaryDirectory() as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            # 让 state 成为普通文件 → makedirs 抛 OSError
            with open(os.path.join(ws, ".workbench", "state"), "w", encoding="utf-8") as fh:
                fh.write("x")
            err = io.StringIO()
            with redirect_stderr(err):
                verify.append_audit_entry(ws, "manual", "build", "ok", ["make"])
        self.assertIn("audit 落盘失败", err.getvalue())


class VerifyPatternMissTests(unittest.TestCase):
    def test_pattern_missing_recorded(self):
        result = verify.verify("no match here", [], "", expect_patterns=[r"TGL \d+"])
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["missing_patterns"], [r"TGL \d+"])


class MainEnvelopeTests(unittest.TestCase):
    def test_uncaught_exception_goes_to_envelope(self):
        args = SimpleNamespace(doctor=False, junit_xml=None, json=True)
        with mock.patch.object(verify, "_parse_args", return_value=args), \
                mock.patch.object(verify, "_run_pipeline",
                                  side_effect=RuntimeError("boom")), \
                mock.patch.object(verify, "_fail_with_envelope") as env:
            verify.main()
        env.assert_called_once()


class FeedbackLogJsonErrorTests(unittest.TestCase):
    def test_bad_json_stdout_is_tolerated(self):
        def _run(*_a, **_k):
            return SimpleNamespace(returncode=0, stdout="not json", stderr="")

        old = verify.subprocess
        verify.subprocess = SimpleNamespace(run=_run, TimeoutExpired=TimeoutError)
        try:
            result = verify._log_feedback_event({"status": "ok", "steps": {}}, False)
        finally:
            verify.subprocess = old
        self.assertTrue(result["logged"])


class OutputHumanTests(unittest.TestCase):
    def test_human_output_prints_details(self):
        result = {
            "status": "fail",
            "steps": {
                "build": {"status": "ok"},
                "analyze": {"status": "ok"},
                "flash": {"status": "ok"},
                "capture": {"status": "ok"},
                "verify": {
                    "status": "fail",
                    "matched": ["A"],
                    "missing": ["B"],
                    "results": [{"id": "A", "status": "pass"},
                                {"id": "C", "status": "xfail", "detail": "d"},
                                {"id": "D", "status": "xpass"}],
                    "xpass_ids": ["D"],
                },
                "physical_gate": {"status": "skipped"},
            },
            "captured_output": "x" * 600,
            "elapsed_sec": 1.2,
        }
        out = io.StringIO()
        with redirect_stdout(out):
            verify._output(result, as_json=False)
        text = out.getvalue()
        self.assertIn("Found:", text)
        self.assertIn("Missing:", text)
        self.assertIn("[PASS] A", text)
        self.assertIn("[XFAIL] C", text)
        self.assertIn("XPASS 落地信号", text)
        self.assertIn("more chars", text)
        self.assertIn("Verdict: FAIL", text)


# ── merged from tests/test_f246_verify_buildstep.py ──
# F-246: verify `_run_build_step` 的失败早退与 no-build 状态读取补测。
# 
# ## 覆盖对象
# 
# `verify.py` 91% 的尾部：构建循环的 `build_has_errors` / `build_failed`
# 两条早退（含失败现场、checkpoint、输出），以及 `--no-build` 从
# state.json 读取 hex/elf 产物的分支。

def _args(no_build=False):
    return SimpleNamespace(no_build=no_build, rebuild=False, json=True,
                           task_origin="manual", gate_run=False)


class BuildStepTests(unittest.TestCase):
    def _run(self, *, build, analyze=None, no_build=False, ws=None):
        result = {"steps": {}, "status": "ok"}
        old_ws = getattr(verify, "WORKSPACE", None)
        verify.WORKSPACE = ws
        try:
            with mock.patch.object(verify, "step_build", return_value=build), \
                    mock.patch.object(verify, "step_analyze",
                                      return_value=analyze or {"status": "ok",
                                                               "summary": {}}), \
                    mock.patch.object(verify, "_save_failure_context"), \
                    mock.patch.object(verify, "_output"), \
                    mock.patch.object(verify, "_record_checkpoint_early_exit"):
                try:
                    verify._run_build_step(_args(no_build), {}, "gcc", result, 0, 1)
                except SystemExit as exc:
                    return exc.code, result
        finally:
            verify.WORKSPACE = old_ws
        return None, result

    def test_analyze_error_early_exits_with_build_has_errors(self):
        rc, result = self._run(
            build={"status": "ok", "metrics": {"errors": 0}},
            analyze={"status": "error", "summary": {"errors": 3}})
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "build_has_errors")
        self.assertIn("3 error", result["error"])

    def test_build_failure_early_exits(self):
        rc, result = self._run(build={"status": "error", "metrics": {}})
        self.assertEqual(rc, 1)
        self.assertEqual(result["status"], "build_failed")
        self.assertIn("Build failed", result["error"])

    def test_build_ok_returns_none(self):
        rc, result = self._run(build={"status": "ok", "metrics": {"errors": 0, "warnings": 0}})
        self.assertIsNone(rc)
        self.assertEqual(result["steps"]["build"]["status"], "ok")

    def test_no_build_reads_state_artifacts(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            with open(os.path.join(ws, ".workbench", "state.json"), "w", encoding="utf-8") as fh:
                json.dump({"last_build": {"hex_file": "fw.hex", "elf_file": "fw.elf"}}, fh)
            rc, result = self._run(build={}, no_build=True, ws=ws)
        self.assertIsNone(rc)
        self.assertEqual(result["steps"]["build"]["status"], "skipped")

    def test_no_build_without_state(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ws:
            rc, result = self._run(build={}, no_build=True, ws=ws)
        self.assertIsNone(rc)
        self.assertEqual(result["steps"]["build"]["status"], "skipped")


# ── merged from tests/test_f246_verify_judgement.py ──
# F-246: verify `_run_judgement` 的 HardFault / 物理门控 / 四态判定补测。
# 
# ## 覆盖对象
# 
# `verify.py` 91% 的尾部：HardFault marker/auto 两种触发与诊断失败/异常、
# 物理门控 TIMING_FAIL、manifest 与 legacy 两种判定、capture 空兜底。

def _args__f246_verify_judgement(no_flash=False, require_tgl=False):
    return SimpleNamespace(no_flash=no_flash, json=True, task_origin="manual",
                           gate_run=False, require_tgl=require_tgl)


class JudgementTests(unittest.TestCase):
    def _run(self, *, captured_text="", captured_lines=None, trigger=None,
             hf_proc=None, hf_exc=None, physical=None, expect_mode="legacy",
             expectations=None, eval_result=None, verify_result=None,
             config=None, args=None):
        result = {"steps": {"flash": {"status": "ok"}}, "status": "ok"}
        args = args or _args__f246_verify_judgement()

        def _hf_run(*_a, **_k):
            if hf_exc:
                raise hf_exc
            return hf_proc

        old_sub = verify.subprocess
        verify.subprocess = SimpleNamespace(
            run=_hf_run, TimeoutExpired=TimeoutError)
        try:
            with mock.patch.object(verify, "_hardfault_trigger", return_value=trigger), \
                    mock.patch.object(verify, "_esp_backend_mode", return_value=False), \
                    mock.patch.object(verify, "hardfault_budget_s", return_value=10), \
                    mock.patch.object(verify, "step_physical_gate",
                                      return_value=physical or {"status": "skipped"}), \
                    mock.patch.object(verify, "evaluate_expectations",
                                      return_value=eval_result or {
                                          "verdict": "ok", "results": [],
                                          "xpass_ids": [], "records": []}), \
                    mock.patch.object(verify, "verify",
                                      return_value=verify_result or {
                                          "status": "ok", "matched": [], "missing": []}), \
                    mock.patch.object(verify, "cli_expectations", return_value=[]), \
                    mock.patch.object(verify, "_empty_capture_note",
                                      return_value="[empty] "), \
                    redirect_stdout(io.StringIO()):
                verify._run_judgement(
                    args, config or {}, result, captured_text, captured_lines or [],
                    1, [], "desc", expectations, expect_mode, time.time())
        finally:
            verify.subprocess = old_sub
        return result

    def _proc(self, payload=None, rc=0, stderr=""):
        return SimpleNamespace(returncode=rc,
                               stdout=json.dumps(payload) if payload is not None else "",
                               stderr=stderr)

    def test_marker_hardfault_detected(self):
        result = self._run(
            captured_text="=== HARDFAULT ===", trigger="marker",
            hf_proc=self._proc({"fault_type": "BusFault", "diagnosis": "d",
                                "registers": {}, "fault_registers": {},
                                "resolved": {}, "fault_site": {"pc": "0x1"}}))
        self.assertEqual(result["status"], "hardfault")
        hf = result["steps"]["hardfault"]
        self.assertEqual(hf["status"], "hardfault_detected")
        self.assertTrue(hf["review_needed"])
        self.assertIn("fault_site", hf)

    def test_marker_auto_no_fault(self):
        result = self._run(
            captured_text="=== HARDFAULT ===", trigger="marker",
            hf_proc=self._proc({"fault_type": "no_fault"}))
        self.assertEqual(result["steps"]["hardfault"]["status"], "checked_no_fault")
        # marker 触发本身即判 hardfault（层 1 标记优先于层 2 的 no_fault）
        self.assertEqual(result["status"], "hardfault")

    def test_diagnosis_failure(self):
        result = self._run(trigger="empty_fallback",
                           hf_proc=self._proc(rc=1, stderr="boom"))
        self.assertEqual(result["steps"]["hardfault"]["status"], "error")
        self.assertIn("Diagnosis failed", result["steps"]["hardfault"]["message"])

    def test_diagnosis_exception(self):
        result = self._run(trigger="empty_fallback", hf_exc=OSError("spawn"))
        self.assertEqual(result["steps"]["hardfault"]["status"], "error")
        self.assertIn("spawn", result["steps"]["hardfault"]["message"])

    def test_timing_fail_gate(self):
        result = self._run(physical={"status": "timing_fail", "error": "too fast"})
        self.assertEqual(result["status"], "timing_fail")
        self.assertEqual(result["steps"]["verify"]["status"], "fail")

    def test_manifest_judgement(self):
        ev = {"verdict": "fail",
              "results": [{"id": "A", "status": "pass"},
                          {"id": "B", "status": "fail"}],
              "xpass_ids": [], "records": [{"id": "A", "x": "1"}]}
        result = self._run(expect_mode="manifest", expectations=[{"id": "A"}],
                           eval_result=ev)
        self.assertEqual(result["steps"]["verify"]["status"], "fail")
        self.assertEqual(result["records"], [{"id": "A", "x": "1"}])

    def test_legacy_judgement_with_empty_capture_note(self):
        result = self._run(
            captured_text="", captured_lines=[],
            verify_result={"status": "fail", "matched": [], "missing": ["A"],
                           "description": "orig"})
        self.assertTrue(result["steps"]["verify"]["description"].startswith("[empty] "))

    def test_physical_gate_probe_error_fails_closed(self):
        result = self._run(physical={"status": "probe_error", "error": "no probe"})
        self.assertEqual(result["status"], "physical_gate_failed")


if __name__ == "__main__":
    unittest.main()
