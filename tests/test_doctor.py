"""--doctor 环境预检测试 (F-041)。全离线: SWD 探测经 mock, 不跑真 openocd;
"占位路径永不执行"由 subprocess 守卫钉死; swd_probe 下沉契约由同对象钉死。"""


import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import doctor  # noqa: E402  (F-058: doctor 家族拆分件)
import openocd_runtime  # noqa: E402
import release  # noqa: E402
import verify  # noqa: E402  (F-054 后 import 期零 IO)
from runtime_common import OpenocdCfgError  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(verify.__file__))


REPO_ROOT = os.path.dirname(SCRIPTS)


class SwdProbeMoveTests(unittest.TestCase):
    def test_release_gate_and_doctor_share_one_probe(self):
        """F-041 下沉契约: release G0.5 与 doctor 共用
        openocd_runtime.swd_probe 同一对象 (防再分叉出两套口径)。

        F-192/N-4 (WB-20260926-03 T5) 随动: verify 主链零调用 swd_probe,
        死名已从 verify 删除 — verify 面旧断言 assertIs(…, verify.swd_probe)
        改钉 "死名不得回场" (同源防分叉语义由 release 面断言继续持有)。"""
        self.assertIs(openocd_runtime.swd_probe, release.swd_probe)
        self.assertFalse(hasattr(verify, "swd_probe"),
                         "F-192/N-4: verify 不得再持有 swd_probe 死名 "
                         "(G0.5 探测面归 release/doctor 直连 openocd_runtime)")


class _FakeProc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


class SwdProbeBehaviorTests(unittest.TestCase):
    def _run(self, attempts):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            raise FileNotFoundError("no openocd here")

        with mock.patch.object(openocd_runtime.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(openocd_runtime.time, "sleep"):
            ok, detail = openocd_runtime.swd_probe("openocd-fake", attempts=attempts)
        return ok, detail, calls

    def test_gate_default_three_attempts(self):
        ok, _, calls = self._run(3)
        self.assertFalse(ok)
        self.assertEqual(len(calls), 3)

    def test_doctor_single_attempt(self):
        ok, _, calls = self._run(1)
        self.assertFalse(ok)
        self.assertEqual(len(calls), 1)

    def test_judgment_is_content_based(self):
        """含 shutdown 但带 init mode failed → 仍判失败 (对齐 hardfault 哲学)。"""
        both = _FakeProc(stdout="shutdown command invoked",
                         stderr="Error: init mode failed", returncode=1)
        with mock.patch.object(openocd_runtime.subprocess, "run", return_value=both), \
                mock.patch.object(openocd_runtime.time, "sleep"):
            self.assertFalse(openocd_runtime.swd_probe("x", attempts=1)[0])
        good = _FakeProc(stdout="shutdown command invoked",
                         stderr="Info : SWD DPIDR 0x1ba01477", returncode=0)
        with mock.patch.object(openocd_runtime.subprocess, "run", return_value=good), \
                mock.patch.object(openocd_runtime.time, "sleep"):
            ok, detail = openocd_runtime.swd_probe("x", attempts=1)
        self.assertTrue(ok)
        self.assertIn("shutdown command invoked", detail)


class DoctorReportTests(unittest.TestCase):
    def test_structure_and_summary_consistency(self):
        rep = verify.doctor_report(probe=False)
        for key in ("tool", "toolkit_version", "python", "machine", "tools", "swd", "summary"):
            self.assertIn(key, rep)
        self.assertEqual(rep["tool"], "doctor")
        # F-131 (工单 P2-2): uv4_exe 随 Keil 退役从 _DOCTOR_KEYS 移除;
        # 旧 machine.json 里残留的该键应被容忍 (不出现在报告里) 而非报错
        self.assertEqual(set(rep["machine"]["keys"]),
                         {"openocd_exe", "gcc_path", "make_exe"})
        self.assertTrue(rep["machine"]["mode"].startswith(("machine.json", "fallback", "missing")))
        for name in ("gcc", "openocd", "make"):
            self.assertIn(rep["tools"][name]["status"], ("ok", "warn", "skipped"))
        statuses = [rep["tools"][n]["status"] for n in ("gcc", "openocd", "make")]
        statuses.append(rep["swd"]["status"])
        # F-048: fixture 也进 summary 计数 (与 tools/swd 平级)
        if "fixtures" in rep:
            statuses.append(rep["fixtures"]["status"])
        for k in ("ok", "warn", "fail", "skipped"):
            self.assertEqual(rep["summary"][k], statuses.count(k), k)

    def test_placeholder_paths_never_executed(self):
        """安全钉: machine.example.json 的 "<...>" 占位值绝不能被当作命令执行。"""
        # F-131: 含 uv4_exe 的旧 machine.json 输入须被容忍 (不出现在报告、不报错)
        placeholder = {k: f"<本机 {k} 绝对路径>"
                       for k in ("uv4_exe", "openocd_exe", "gcc_path", "make_exe")}

        def guard(*a, **kw):
            raise AssertionError("占位/未配置路径不得触发任何子进程")

        with mock.patch.object(doctor, "load_machine", return_value=placeholder), \
                mock.patch.object(verify.subprocess, "run", side_effect=guard), \
                mock.patch.object(openocd_runtime.subprocess, "run", side_effect=guard):
            # F-048: skip_drift_check=True 跳过 git main 对比, 不让 fixture 体检破守卫
            rep = verify.doctor_report(probe=True, skip_drift_check=True)
        self.assertTrue(all(v["placeholder"] for v in rep["machine"]["keys"].values()))
        self.assertNotIn("uv4_exe", rep["machine"]["keys"])  # F-131: 退役键不再报
        for name in ("gcc", "openocd", "make"):
            self.assertEqual(rep["tools"][name]["status"], "skipped")
        self.assertEqual(rep["swd"]["status"], "skipped")

    def test_empty_machine_values_reported(self):
        with mock.patch.object(doctor, "load_machine",
                               return_value={"openocd_exe": "", "make_exe": None,
                                             "uv4_exe": "<旧 Keil 键>"}):
            rep = verify.doctor_report(probe=False)
        # F-131: uv4_exe 退役——报告键集只含三活键, 旧键多余也无害
        self.assertEqual(set(rep["machine"]["keys"]),
                         {"openocd_exe", "gcc_path", "make_exe"})
        self.assertFalse(rep["machine"]["keys"]["openocd_exe"]["value_set"])
        self.assertEqual(rep["tools"]["gcc"]["status"], "skipped")
        self.assertEqual(rep["tools"]["openocd"]["status"], "skipped")
        self.assertEqual(rep["tools"]["make"]["status"], "skipped")
        self.assertEqual(rep["swd"]["status"], "skipped")


class DoctorCliTests(unittest.TestCase):
    def test_cli_exit_zero_and_human_output(self):
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "verify.py"), "--doctor"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180, cwd=REPO_ROOT)
        self.assertEqual(r.returncode, 0, (r.stderr or "")[-500:])
        self.assertIn("embedded-toolkit doctor", r.stdout)
        self.assertIn("summary", r.stdout)

    def test_cli_json_parseable(self):
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "verify.py"),
                            "--doctor", "--json"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180, cwd=REPO_ROOT)
        self.assertEqual(r.returncode, 0, (r.stderr or "")[-500:])
        doc = json.loads(r.stdout)
        self.assertEqual(doc["tool"], "doctor")
        self.assertIn("summary", doc)


class DoctorStrictModeTests(unittest.TestCase):
    """--strict 让真机 CI 能把环境预检失败变成 job 失败。

    默认 doctor 仍是诊断报告 (rc=0); strict 只在存在 warn/fail 时返回 1,
    skipped 是可选组件缺席, 不算失败。
    """

    @staticmethod
    def _report(ok=0, warn=0, fail=0, skipped=0):
        return {"tool": "doctor", "toolkit_version": "0",
                "python": "3", "machine": {"mode": "missing", "keys": {}},
                "tools": {}, "swd": {"status": "skipped", "detail": ""},
                "fixtures": {},
                "summary": {"ok": ok, "warn": warn, "fail": fail,
                            "skipped": skipped, "fixture": "ok"}}

    def _main_code(self, report, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv",
                               ["verify.py", "--doctor", "--json", *args]), \
                mock.patch.object(verify, "doctor_report",
                                  return_value=report), \
                redirect_stdout(out):
            try:
                verify.main()
            except SystemExit as e:
                return e.code, out.getvalue()
        return 0, out.getvalue()

    def test_default_is_diagnostic_rc0_even_with_fail(self):
        code, _ = self._main_code(self._report(fail=1))
        self.assertEqual(code, 0)

    def test_strict_fails_on_fail(self):
        code, _ = self._main_code(self._report(fail=1), "--strict")
        self.assertEqual(code, 1)

    def test_strict_fails_on_warn(self):
        code, _ = self._main_code(self._report(warn=1), "--strict")
        self.assertEqual(code, 1)

    def test_strict_allows_skipped(self):
        code, _ = self._main_code(self._report(skipped=3), "--strict")
        self.assertEqual(code, 0)


class WchDoctorKeysTests(unittest.TestCase):
    """F-235 (R5 收口): wch 工程的体检报 wch_* 三键, 工具行选 wch openocd。

    修前 machine 键区恒三臂键、tools.openocd 恒报 arm 的 openocd —— 对
    toolchain=wch 的工程是"看着 ok, 看的却是另一套工具链"。arm 工程的
    键集与选键逐字节不变 (上一类 DoctorReportTests 已钉三键集合)。"""

    MACHINE = {"openocd_exe": "/arm/openocd", "gcc_path": "/arm/bin",
               "make_exe": "/make", "wch_gcc_path": "/wch/bin",
               "wch_openocd_exe": "/wch/openocd",
               "wch_openocd_cfg": "/wch/wch-riscv.cfg"}

    def _ws(self, gcc_section=None):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, ".workbench"))
        with open(os.path.join(d, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"gcc": gcc_section or {}}, f)
        return d

    def _report(self, ws):
        with mock.patch.object(doctor, "load_machine", return_value=self.MACHINE):
            return verify.doctor_report(probe=False, skip_drift_check=True,
                                        workspace=ws)

    def test_wch_workspace_reports_wch_keys_and_openocd(self):
        rep = self._report(self._ws({"toolchain": "wch"}))
        self.assertEqual(set(rep["machine"]["keys"]),
                         {"openocd_exe", "gcc_path", "make_exe",
                          "wch_gcc_path", "wch_openocd_exe", "wch_openocd_cfg"})
        # 选键可见: 路径不存在时报的是被检查的那个键名
        self.assertIn("wch_gcc_path", rep["tools"]["gcc"]["detail"])
        self.assertIn("wch_openocd_exe", rep["tools"]["openocd"]["detail"])
        # 探测面与工具行同键 (探针不做, probe=False)
        self.assertIn("wch_openocd_exe", rep["swd"]["detail"])
        self.assertEqual(rep["summary"]["fail"], 0)

    def test_wch_gcc_check_uses_wch_prefix(self):
        """键名与二进制基名成对: wch_gcc_path + riscv-wch-elf-gcc。

        基名只在目录在场时才出现在 detail 里, 直接观测 _check_tool 实参
        比伪造一个假编译器可执行文件可靠 (也不触发子进程)。"""
        seen = []

        def fake_check(machine, key, bare, args):
            seen.append((key, bare))
            return {"status": "skipped", "detail": key}

        with mock.patch.object(doctor, "_check_tool", fake_check), \
                mock.patch.object(doctor, "load_machine", return_value=self.MACHINE):
            verify.doctor_report(probe=False, skip_drift_check=True,
                                 workspace=self._ws({"toolchain": "wch"}))
        self.assertIn(("wch_gcc_path", "riscv-wch-elf-gcc"), seen)
        self.assertIn(("wch_openocd_exe", "openocd"), seen)

    def test_arm_workspace_keeps_three_keys(self):
        rep = self._report(self._ws())
        self.assertEqual(set(rep["machine"]["keys"]),
                         {"openocd_exe", "gcc_path", "make_exe"})
        self.assertIn("openocd_exe", rep["tools"]["openocd"]["detail"])

    def test_wch_key_state_flags_configuration(self):
        """wch 键配没配/是不是占位 —— 这一行就是收口要的答案。"""
        mach = dict(self.MACHINE, wch_openocd_cfg="<可选: wch-riscv.cfg>")
        with mock.patch.object(doctor, "load_machine", return_value=mach):
            rep = verify.doctor_report(probe=False, skip_drift_check=True,
                                       workspace=self._ws({"toolchain": "wch"}))
        keys = rep["machine"]["keys"]
        self.assertTrue(keys["wch_gcc_path"]["value_set"])
        self.assertTrue(keys["wch_openocd_cfg"]["placeholder"])
        self.assertFalse(keys["wch_openocd_cfg"]["path_exists"])


class MalformedProjectConfigTests(unittest.TestCase):
    """F-235 SHOULD-FIX: --doctor --project 遇畸形 config.json 不得裸崩。

    `[]` / {"gcc": "wch"} 这类非对象结构会让 load_project_config 或
    _toolchain_kind 抛 AttributeError, 而该调用在 --doctor 早退路径上、
    不在 _fail_with_envelope 的 try 内 —— 修前用户拿到裸 traceback。"""

    def _ws(self, body):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, ".workbench"))
        with open(os.path.join(d, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            f.write(body)
        return d

    def test_non_object_config_reports_fail_not_crash(self):
        for body in ("[]", '{"gcc": "wch"}'):
            with self.subTest(body=body):
                with mock.patch.object(doctor, "load_machine",
                                       return_value={}):
                    rep = verify.doctor_report(probe=False,
                                               skip_drift_check=True,
                                               workspace=self._ws(body))
                self.assertEqual(rep["tools"]["gcc"]["status"], "fail")
                self.assertIn("结构非法", rep["tools"]["gcc"]["detail"])
                self.assertEqual(verify.strict_exit_code(rep), 1)


# ── merged from tests/test_f240_doctor.py ──
# F-240: doctor 的报告渲染、退出码与分支矩阵补测。
# 
# ## 覆盖对象
# 
# `scripts/doctor.py` 此前 72% 覆盖（2026-11-02 实测）：`_print_doctor` 的
# drift/missing 注记、`strict_exit_code`、`doctor_report` 的 gcc 配置错误行与
# SWD 三态（未配置 / 未请求探测 / 解析失败 / 探测结果）未执行。doctor 没有
# 自己的 main（入口在 verify.py --doctor），既有用例多走子进程，未计入覆盖。
# 
# ## 夹具
# 
# `load_machine` / `_load_doctor_gcc_cfg` / `_check_tool` / `fixture_health` /
# `resolve_openocd_target` / `swd_probe` 全部模块引用替换；TOOLKIT_ROOT 指到
# 临时目录，不读本机 machine.json。

def _report(**over):
    base = {
        "toolkit_version": "0.10",
        "python": "3.14.0",
        "machine": {"mode": "machine.json",
                    "keys": {"gcc_path": {"value_set": True, "placeholder": False,
                                          "path_exists": True}}},
        "tools": {
            "gcc": {"status": "ok", "version": "10.3"},
            "openocd": {"status": "warn", "detail": "占位"},
            "make": {"status": "fail", "error": "missing"},
        },
        "swd": {"status": "skipped", "detail": "未请求探测"},
        "fixtures": {"status": "ok"},
        "summary": {"ok": 1, "warn": 1, "fail": 1, "skipped": 1, "fixture": "ok"},
    }
    base.update(over)
    return base


class StrictExitCodeTests(unittest.TestCase):
    def test_clean_is_zero(self):
        self.assertEqual(doctor.strict_exit_code({"summary": {"ok": 3}}), 0)

    def test_warn_or_fail_is_one(self):
        self.assertEqual(doctor.strict_exit_code({"summary": {"warn": 1}}), 1)
        self.assertEqual(doctor.strict_exit_code({"summary": {"fail": 1}}), 1)

    def test_missing_summary_is_zero(self):
        self.assertEqual(doctor.strict_exit_code({}), 0)


class PrintDoctorTests(unittest.TestCase):
    def test_renders_tool_and_summary_lines(self):
        out = io.StringIO()
        with redirect_stdout(out):
            doctor._print_doctor(_report())
        text = out.getvalue()
        self.assertIn("== embedded-toolkit doctor ==", text)
        self.assertIn("gcc      : ok — 10.3", text)
        self.assertIn("openocd  : warn — 占位", text)
        self.assertIn("make     : fail", text)
        self.assertIn("missing", text)
        self.assertIn("fixtures: ok", text)
        self.assertIn("summary : ok=1 warn=1 fail=1 skipped=1", text)

    def test_drift_and_missing_notes(self):
        rep = _report(fixtures={
            "status": "warn",
            "drift": {"detected": True, "mismatches": ["a.json", "b.json"]},
            "config": {"status": "missing"},
            "expectations": {"status": "missing"},
        })
        out = io.StringIO()
        with redirect_stdout(out):
            doctor._print_doctor(rep)
        text = out.getvalue()
        self.assertIn("(drift: a.json, b.json)", text)
        self.assertIn("(missing: config, expectations)", text)

    def test_key_flags(self):
        rep = _report(machine={"mode": "m", "keys": {
            "gcc_path": {"value_set": True, "placeholder": True, "path_exists": False},
            "make_exe": {"value_set": False, "placeholder": False, "path_exists": None},
        }})
        out = io.StringIO()
        with redirect_stdout(out):
            doctor._print_doctor(rep)
        text = out.getvalue()
        self.assertIn("占位", text)
        self.assertIn("空", text)


class DoctorReportTests__f240_doctor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.oc = os.path.join(self.tmp.name, "openocd.exe")
        with open(self.oc, "w", encoding="utf-8") as fh:
            fh.write("")

    def _run(self, *, gcc_cfg=({}, ""), probe=True, target=None, swd=(True, "tail")):
        machine = {"gcc_path": "/gcc", "openocd_exe": self.oc, "make_exe": "/make"}
        target = target if target is not None else {"exe": self.oc, "cfg_list": []}
        with mock.patch.object(doctor, "TOOLKIT_ROOT", self.tmp.name), \
                mock.patch.object(doctor, "load_machine", return_value=machine), \
                mock.patch.object(doctor, "_load_doctor_gcc_cfg", return_value=gcc_cfg), \
                mock.patch.object(doctor, "_check_tool",
                                  return_value={"status": "ok", "version": "v"}), \
                mock.patch.object(doctor, "fixture_health",
                                  return_value={"status": "ok"}), \
                mock.patch.object(doctor, "resolve_openocd_target",
                                  side_effect=target if isinstance(target, Exception) else None,
                                  return_value=None if isinstance(target, Exception) else target), \
                mock.patch.object(doctor, "swd_probe", return_value=swd):
            return doctor.doctor_report(probe=probe, skip_drift_check=True)

    def test_clean_report(self):
        rep = self._run()
        self.assertEqual(rep["tool"], "doctor")
        self.assertEqual(rep["swd"]["status"], "ok")
        self.assertEqual(rep["summary"]["ok"], 5)

    def test_probe_disabled_skips_swd(self):
        rep = self._run(probe=False)
        self.assertEqual(rep["swd"]["status"], "skipped")
        self.assertIn("未请求探测", rep["swd"]["detail"])

    def test_gcc_cfg_error_becomes_fail_row(self):
        rep = self._run(gcc_cfg=({}, "bad config"))
        self.assertEqual(rep["tools"]["gcc"]["status"], "fail")
        self.assertIn("bad config", rep["tools"]["gcc"]["detail"])

    def test_openocd_cfg_error_fails_swd(self):
        rep = self._run(target=OpenocdCfgError("cfg missing"))
        self.assertEqual(rep["swd"]["status"], "fail")
        self.assertIn("cfg missing", rep["swd"]["detail"])

    def test_swd_probe_failure(self):
        rep = self._run(swd=(False, "no probe"))
        self.assertEqual(rep["swd"]["status"], "fail")
        self.assertEqual(rep["swd"]["detail"], "no probe")


if __name__ == "__main__":
    unittest.main()
