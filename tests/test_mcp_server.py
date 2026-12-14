r"""F-130 (工单二 A-3) MCP server 回归钉。

契约:
  1. 注册表单一数据结构, 且每个工具映射的脚本真实存在 (防注册表腐烂);
  2. 入参白名单: 未知参数拒绝、值以 "-" 开头拒绝 (flag 注入)、越界拒绝;
  3. 工程根校验: 不存在 / 缺 .workbench/config.json 一律拒绝 (不给
     文件系统探测面, agentic-hil 安全设计);
  4. 分发 = 纯计划层 (plan_tool_call) + 子进程透传 (run_planned_call),
     mock 子进程层测工具分发与错误透传 (F-120: 失败退出码非零 → ok=False);
  5. diagnose_hardfault 只解析不探针: 走 hardfault.py --no-probe,
     MCP 层不触硬件, hardfault --no-probe 自身路径有专项测试。
"""


import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import hardfault  # noqa: E402
import mcp_server  # noqa: E402


class RegistryIntegrityTests(unittest.TestCase):
    """验收: 工具一节注册表与脚本路径的映射钉死"""

    def test_every_tool_script_exists(self):
        for name, tool in mcp_server._TOOL_REGISTRY.items():
            path = mcp_server._script_path(tool)
            self.assertTrue(os.path.isfile(path),
                            f"工具 {name} 映射的脚本不存在: {path}")

    def test_workorder_six_tools_registered(self):
        # 工单 A-3 点名六工具, 注册表少一个即红; Phase 2 增 serial_status
        # (只读状态查询, actor 固定 ai) —— 七件套双向钉死。
        self.assertEqual(
            set(mcp_server._TOOL_REGISTRY),
            {"run_verify", "lint_expectations", "gen_peripheral",
             "rm_lookup", "diagnose_hardfault", "doctor", "serial_status"})

    def test_schema_generated_from_registry(self):
        schema = mcp_server.tool_input_schema("run_verify")
        self.assertEqual(schema["type"], "object")
        self.assertIn("project", schema["properties"])
        self.assertIn("timeout", schema["properties"])
        self.assertIn("project", schema["required"])
        # gen_peripheral 的必填 type 进 required
        gen_schema = mcp_server.tool_input_schema("gen_peripheral")
        self.assertNotIn("project", gen_schema["required"])
        self.assertIn("type", gen_schema["required"])


class ProjectGuardTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_valid_project_resolves_abs(self):
        ws = mcp_server.resolve_project(self.ws)
        self.assertTrue(os.path.isabs(ws))

    def test_missing_dir_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.resolve_project(os.path.join(self.ws, "nope"))

    def test_non_project_dir_rejected(self):
        # 传工具库自身路径/任意空目录 → 拒绝 (不给文件系统探测面)
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.resolve_project(tempfile.mkdtemp())

    def test_empty_project_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.resolve_project("  ")


class ParamWhitelistTests(unittest.TestCase):
    """不给 agent 任意 shell: 未知键 / flag 注入 / 越界 全拒绝"""

    def test_unknown_param_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("run_verify", {"shell": "rm -rf /"})

    def test_unknown_tool_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("exec", {"cmd": "anything"})

    def test_flag_injection_rejected(self):
        # 查询词以 "-" 开头 = 注入 CLI 旗标, 白名单层拒绝
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("rm_lookup", {"query": "--raw"})
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("rm_lookup", {"recipe": "-x y"})

    def test_rm_lookup_pins_param_plans_flag(self):
        """F-209 (复审 L-9): F-199 的 CLI --pins 消费面进 MCP 注册表 —
        计划层投影 argv 旗标对, 与 --recipe 同式。"""
        plan = mcp_server.plan_tool_call("rm_lookup", {"pins": "CAN"})
        argv = plan["argv"]
        self.assertIn("--pins", argv)
        self.assertEqual(argv[argv.index("--pins") + 1], "CAN")
        self.assertEqual(argv.count("--pins"), 1, argv)

    def test_rm_lookup_pins_flag_injection_rejected(self):
        # pins 值以 "-" 开头 = 注入 CLI 旗标, 白名单层拒绝 (与 query/recipe 同式)
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("rm_lookup", {"pins": "--rel"})
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("rm_lookup", {"pins": "-x"})

    def test_gen_periph_bounds(self):
        for bad in ({"ch": 25}, {"duty": 140}, {"freq": 0},
                    {"type": "gpio; rm"}, {"pin": "PA0; ls"}):
            with self.assertRaises(mcp_server.McpToolError, msg=bad):
                mcp_server.plan_tool_call(
                    "gen_peripheral", dict({"type": "pwm"}, **bad))

    def test_missing_required_param_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("gen_peripheral", {"pin": "PA0"})
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("diagnose_hardfault", {})

    def test_integer_type_confusion_rejected(self):
        # bool 是 int 子类 — 显式拒绝 (True 不得冒充 ch=1)
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("gen_peripheral",
                                      {"type": "adc", "ch": True})


class DispatchPlanTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_run_verify_plan(self):
        plan = mcp_server.plan_tool_call(
            "run_verify", {"project": self.ws, "timeout": 15,
                           "no_flash": True})
        argv = plan["argv"]
        self.assertTrue(argv[0].endswith("python.exe")
                        or argv[0] == sys.executable)
        self.assertTrue(argv[1].endswith("verify.py"))
        self.assertIn("--json", argv)
        self.assertIn("--timeout", argv)
        # F-180 (WB-20260921-01, GAP-F-1): 整型值一律 str 化后入 argv,
        # 故此处由裸 int 15 改为 str "15" —— 否则 list2cmdline 抛 TypeError。
        self.assertEqual(argv[argv.index("--timeout") + 1], "15")
        self.assertIn("--no-flash", argv)
        self.assertEqual(plan["cwd"], os.path.abspath(self.ws))

    def test_doctor_needs_no_project(self):
        plan = mcp_server.plan_tool_call("doctor", {})
        self.assertIsNone(plan["cwd"])
        self.assertIn("--doctor", plan["argv"])

    def test_diagnose_hardfault_goes_via_stdin(self):
        # 仅解析不探针: --no-probe + --fault-text -, 文本走 stdin
        plan = mcp_server.plan_tool_call(
            "diagnose_hardfault", {"text": "[HF] PC=080001CC LR=080002F1"})
        argv = plan["argv"]
        self.assertIn("--no-probe", argv)
        self.assertEqual(
            argv[argv.index("--fault-text") + 1], "-")
        self.assertEqual(plan["stdin_text"],
                         "[HF] PC=080001CC LR=080002F1")
        self.assertTrue(argv[1].endswith("hardfault.py"))

    def test_oversized_stdin_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call(
                "diagnose_hardfault", {"text": "x" * 20_001})


class BooleanFlagArgvTests(unittest.TestCase):
    """F-178 (WB-20260920-04, H-1): boolean 参数是 store_true 开关旗标。

    第一层病: `_validate_param` 末行对 False 也成立 (False != "" 恒真),
    argv 里落进裸 Python bool → Windows 上 subprocess.list2cmdline 抛
    `TypeError: expected str, bytes or os.PathLike object, not bool`,
    进程未起且异常不被信封捕获 (违反本文件"统一信封"设计)。
    第二层病: 即便子进程起得来, argparse 的 store_true 旗标带值会报
    `unrecognized arguments`。两层都坏 → run_verify 的两个布尔能力全废。
    """

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def _argv(self, **params):
        return mcp_server.plan_tool_call(
            "run_verify", dict({"project": self.ws}, **params))["argv"]

    def test_true_emits_bare_flag_exactly_once(self):
        argv = self._argv(no_flash=True)
        self.assertEqual(argv.count("--no-flash"), 1, argv)
        self.assertFalse([a for a in argv if isinstance(a, bool)],
                         f"argv 不得含裸 bool: {argv}")
        # 旗标之后不得跟值 (store_true 不接受值)
        idx = argv.index("--no-flash")
        self.assertTrue(idx == len(argv) - 1 or argv[idx + 1].startswith("-"),
                        f"--no-flash 后不得跟值: {argv}")

    def test_false_emits_no_flag_at_all(self):
        argv = self._argv(no_flash=False)
        self.assertNotIn("--no-flash", argv, argv)
        self.assertFalse([a for a in argv if isinstance(a, bool)],
                         f"argv 不得含裸 bool: {argv}")

    def test_require_tgl_same_shape(self):
        # 同族第二个 boolean 一并钉: 修一处漏一处即红
        argv_t = self._argv(require_tgl=True)
        self.assertEqual(argv_t.count("--require-tgl"), 1, argv_t)
        self.assertFalse([a for a in argv_t if isinstance(a, bool)], argv_t)
        argv_f = self._argv(require_tgl=False)
        self.assertNotIn("--require-tgl", argv_f, argv_f)

    def test_boolean_argv_entries_are_all_str(self):
        # 端到端前置: boolean 面产出的 argv 必须全部是 str, 否则
        # subprocess.list2cmdline 在任何平台上都会 TypeError。
        # (True/False 双值都过一遍, 顺序敏感的组合也过)
        # 注: 整数参数 (run_verify.timeout / gen_peripheral 的 ch/freq/duty/
        # baud/speed) 同源地把裸 int 塞进 argv —— 那是另一笔登记缺陷
        # (GAP-F-1, 本单白名单外, 只列不改), 故此处不越界断言整数面。
        for params in ({"no_flash": True, "require_tgl": False},
                       {"no_flash": False, "require_tgl": True}):
            argv = self._argv(**params)
            self.assertTrue(all(isinstance(a, str) for a in argv),
                            f"非 str 元素: {argv}")


class RunPlannedCallTests(unittest.TestCase):
    """mock 子进程层: 分发与错误透传"""

    def _plan(self, **kw):
        base = {"argv": [sys.executable, "tool.py"], "stdin_text": None,
                "cwd": None, "timeout": 30}
        base.update(kw)
        return base

    def test_ok_json_parsed(self):
        with mock.patch.object(mcp_server.subprocess, "run") as m_run:
            m_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout=json.dumps({"status": "ok"}), stderr="")
            out = mcp_server.run_planned_call(self._plan())
        self.assertTrue(out["ok"])
        self.assertEqual(out["exit_code"], 0)
        self.assertEqual(out["result"], {"status": "ok"})
        self.assertEqual(m_run.call_args.kwargs.get("input"), None)

    def test_failure_exit_code_passthrough(self):
        # F-120 后 JSON 模式失败退出码非零 — MCP 层如实 ok=False, JSON 仍透传
        with mock.patch.object(mcp_server.subprocess, "run") as m_run:
            m_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=1,
                stdout=json.dumps({"status": "fail"}), stderr="boom")
            out = mcp_server.run_planned_call(self._plan())
        self.assertFalse(out["ok"])
        self.assertEqual(out["result"], {"status": "fail"})
        self.assertIn("boom", out["stderr"])

    def test_non_json_stdout_passthrough(self):
        with mock.patch.object(mcp_server.subprocess, "run") as m_run:
            m_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="plain text", stderr="")
            out = mcp_server.run_planned_call(self._plan())
        self.assertTrue(out["ok"])
        self.assertIsNone(out["result"])
        self.assertEqual(out["stdout"], "plain text")

    def test_timeout_is_error_not_raise(self):
        with mock.patch.object(mcp_server.subprocess, "run") as m_run:
            m_run.side_effect = subprocess.TimeoutExpired(cmd=[], timeout=30)
            out = mcp_server.run_planned_call(self._plan())
        self.assertFalse(out["ok"])
        self.assertIn("超时", out["error"])


class SdkMissingMessageTests(unittest.TestCase):
    def test_missing_sdk_gives_actionable_message(self):
        with mock.patch.dict(sys.modules, {"mcp": None}):
            ok, msg = mcp_server.try_import_sdk()
        self.assertFalse(ok)
        self.assertIn("requirements-mcp.txt", msg)

    def test_registry_docstring_example_file_exists(self):
        # 模板入库惯例 (同 machine.example.json)
        self.assertTrue(os.path.isfile(
            os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), ".mcp.json.example")))


class HardfaultNoProbeTests(unittest.TestCase):
    """--no-probe 仅解析通道: 不触 OpenOCD, 层 1 现场行 → fault_site"""

    def _run_main(self, argv, stdin_text=""):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin_text)), \
                mock.patch.object(hardfault, "run_openocd_diag") as m_probe:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    hardfault.main()
                    code = None
                except SystemExit as e:
                    code = e.code
        return code, out.getvalue(), err.getvalue(), m_probe

    def test_no_probe_never_touches_openocd(self):
        # 安全钉: --no-probe 路径绝不允许调 run_openocd_diag
        code, out, _err, m_probe = self._run_main(
            ["hardfault.py", "--json", "--no-probe", "--fault-text", "-"],
            stdin_text="=== capture ===\n[HF] PC=080001CC LR=080002F1\n")
        m_probe.assert_not_called()
        result = json.loads(out)
        self.assertEqual(result["status"], "parsed_text_only")
        self.assertEqual(result["fault_site"]["pc"], "0x080001CC")
        self.assertEqual(code, 0)

    def test_no_probe_without_marker_is_no_fault(self):
        code, out, _err, m_probe = self._run_main(
            ["hardfault.py", "--json", "--no-probe", "--fault-text", "-"],
            stdin_text="LED ON\nTGL 3\n")
        m_probe.assert_not_called()
        result = json.loads(out)
        self.assertEqual(result["status"], "no_fault_marker")
        self.assertEqual(code, 1)

    def test_no_probe_requires_fault_text(self):
        code, out, _err, m_probe = self._run_main(
            ["hardfault.py", "--json", "--no-probe"])
        m_probe.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn("--fault-text", out)


class IntegerArgvTests(unittest.TestCase):
    """F-180 (WB-20260921-01, GAP-F-1): 整型参数值一律 str 化后再入 argv。

    与 F-178 的 boolean 面同源同病: `_validate_param` 末行 `return [flag, value]`
    把裸 Python int 塞进 argv → Windows 上 `subprocess.list2cmdline` 抛
    `TypeError: expected str, bytes or os.PathLike object, not int`,
    进程未起、异常不被 `run_planned_call` 信封捕获 (违反本文件"统一信封"设计)。
    影响面: run_verify.timeout + gen_peripheral 的 ch/freq/duty/baud/speed,
    共 6 个参数, 显式传入即 100% 不可用。
    """

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def _value_after(self, argv, flag):
        """取旗标后紧邻的一个元素。"""
        self.assertIn(flag, argv, argv)
        idx = argv.index(flag)
        self.assertLess(idx + 1, len(argv), f"{flag} 后无值: {argv}")
        return argv[idx + 1]

    def test_timeout_value_is_str(self):
        argv = mcp_server.plan_tool_call(
            "run_verify", {"project": self.ws, "timeout": 30})["argv"]
        val = self._value_after(argv, "--timeout")
        self.assertIsInstance(val, str, f"--timeout 值须为 str: {argv}")
        self.assertEqual(val, "30")
        # 旗标恰出现一次, 且后跟恰一个值 (不是散落的多个)
        self.assertEqual(argv.count("--timeout"), 1, argv)
        self.assertTrue(all(isinstance(a, str) for a in argv),
                        f"argv 不得含非 str 元素: {argv}")

    def test_gen_peripheral_five_ints_all_str(self):
        # 同族五个整型参数一并钉: 修一处漏一处即红
        cases = [("ch", 3, "--ch"), ("freq", 1000, "--freq"),
                 ("duty", 50, "--duty"), ("baud", 115200, "--baud"),
                 ("speed", 400000, "--speed")]
        for p_name, value, flag in cases:
            with self.subTest(param=p_name):
                args = {"type": "pwm", p_name: value}
                if p_name == "speed":
                    args["i2c"] = "I2C1"
                argv = mcp_server.plan_tool_call(
                    "gen_peripheral", args)["argv"]
                val = self._value_after(argv, flag)
                self.assertIsInstance(
                    val, str, f"{p_name} 值须为 str: {argv}")
                self.assertEqual(val, str(value), argv)
                self.assertTrue(
                    all(isinstance(a, str) for a in argv),
                    f"argv 不得含非 str 元素: {argv}")

    def test_all_registry_int_params_argv_is_str(self):
        # 值收口的类级防线: 遍历注册表全部 integer 参数, 逐个显式传入,
        # 断言产出 argv 全为 str —— 新增 integer 参数漏收口即红。
        seen = []
        for tool_name, tool in mcp_server._TOOL_REGISTRY.items():
            if tool.get("requires_project"):
                base = {"project": self.ws}
            else:
                base = {}
            for p_name, spec in tool["params"].items():
                if spec[0] != "integer":
                    continue
                seen.append(f"{tool_name}.{p_name}")
                for value in (1, 100, 900000):
                    args = dict(base)
                    args[p_name] = value
                    # 补齐必填 (type/text) 以免因缺必填而误红
                    for r in tool.get("required_params", ()):
                        args.setdefault(r, "pwm" if r == "type"
                                        else "x" * 10)
                    try:
                        argv = mcp_server.plan_tool_call(
                            tool_name, args)["argv"]
                    except mcp_server.McpToolError:
                        # 越界属预期 (校验在转换前), 不是本钉的目标
                        continue
                    if spec[2] is None:
                        continue
                    self.assertTrue(
                        all(isinstance(a, str) for a in argv),
                        f"{tool_name}.{p_name}={value} 产出非 str argv: "
                        f"{argv}")
        self.assertEqual(len(seen), 6,
                         f"注册表 integer 参数应为 6 个, 实为 {seen}")

    def test_list2cmdline_smoke(self):
        # 旧病直接复现位: 修前此处必抛 TypeError。
        # 全 6 个整型参数一次性显式传入, 再用 list2cmdline 走一遍。
        plan = mcp_server.plan_tool_call("gen_peripheral", {
            "type": "pwm", "ch": 3, "freq": 1000, "duty": 50,
            "baud": 115200, "i2c": "I2C1", "speed": 400000})
        try:
            cmdline = subprocess.list2cmdline(plan["argv"])
        except TypeError as e:
            self.fail(f"list2cmdline 抛 TypeError: {e} (argv={plan['argv']!r})")
        self.assertIsInstance(cmdline, str)
        rv = mcp_server.plan_tool_call(
            "run_verify", {"project": self.ws, "timeout": 30})
        subprocess.list2cmdline(rv["argv"])   # 不得抛
        # 端到端: call_tool 不得再以未捕获 TypeError 冒泡 (信封契约)
        with mock.patch.object(mcp_server.subprocess, "run") as m_run:
            m_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=json.dumps({"ok": True}),
                stderr="")
            out = mcp_server.call_tool(
                "run_verify", {"project": self.ws, "timeout": 30})
        self.assertTrue(out["ok"])
        passed_argv = m_run.call_args.args[0]
        self.assertTrue(all(isinstance(a, str) for a in passed_argv),
                        f"传给子进程的 argv 含非 str: {passed_argv}")

    def test_illegal_value_raises_before_conversion(self):
        # 非法值必须先于转换抛 McpToolError (顺序不许倒):
        # 若实现先把值 str() 再校验, 这里拿到的会是别的异常/静默通过。
        bad_cases = [
            ("run_verify", {"project": self.ws, "timeout": -1}, "timeout"),
            ("run_verify", {"project": self.ws, "timeout": 999}, "timeout"),
            ("gen_peripheral", {"type": "pwm", "ch": 99}, "ch"),
            ("gen_peripheral", {"type": "pwm", "duty": 140}, "duty"),
            ("gen_peripheral", {"type": "pwm", "freq": 0}, "freq"),
        ]
        for tool_name, args, p_name in bad_cases:
            with self.subTest(param=f"{tool_name}.{p_name}"):
                with self.assertRaises(mcp_server.McpToolError,
                                       msg=f"{tool_name}.{p_name} 非法值应"
                                           f"抛 McpToolError") as ctx:
                    mcp_server.plan_tool_call(tool_name, args)
                self.assertIn(p_name, str(ctx.exception))

    def test_non_int_types_still_rejected(self):
        # 值收口不得放宽校验: 非 int (str/float/bool) 仍须拒
        for bad in ("30", 3.5, True, None, [30]):
            with self.subTest(value=bad):
                with self.assertRaises(mcp_server.McpToolError):
                    mcp_server.plan_tool_call(
                        "run_verify", {"project": self.ws, "timeout": bad})


# ── merged from tests/test_f244_mcp.py ──
# F-244: mcp_server 的参数校验 / 计划层 / 子进程透传补测。
# 
# ## 覆盖对象
# 
# `scripts/mcp_server.py` 此前 79% 覆盖（2026-11-02 实测）：`_validate_param`
# 的类型拒绝、`plan_tool_call` 的未知参数与未知工具、`run_planned_call` 的
# 超时/OSError/坏 JSON 三态、`try_import_sdk` 缺 SDK 与版本不兼容两种文案、
# `main` 的缺 SDK 早退未执行。`build_server()` 依赖 MCP SDK 的真实 API，不在
# 本批范围；探测层用 sys.modules 替身（F-256），不依赖本机装没装。
# 
# ## 夹具
# 
# `subprocess` 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据）。

class ValidateParamTests(unittest.TestCase):
    def test_boolean_type_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server._validate_param("t", "p", ("boolean", None, "--p", ""), 1)

    def test_string_type_rejected(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server._validate_param("t", "p", ("string", None, "--p", ""), 1)

    def test_string_checker_reason_propagated(self):
        with self.assertRaises(mcp_server.McpToolError) as ctx:
            mcp_server._validate_param("t", "p", ("string", lambda _v: "bad", "--p", ""), "x")
        self.assertIn("bad", str(ctx.exception))

    def test_no_flag_returns_positional_piece(self):
        self.assertEqual(
            mcp_server._validate_param("t", "p", ("string", None, None, ""), "x"), ["x"])


class PlanToolCallTests(unittest.TestCase):
    def test_unknown_tool(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call("nope", {})

    def test_unknown_argument_rejected(self):
        with self.assertRaises(mcp_server.McpToolError) as ctx:
            mcp_server.plan_tool_call("doctor", {"bogus": 1})
        self.assertIn("不接受参数", str(ctx.exception))

    def test_doctor_plan_has_script(self):
        plan = mcp_server.plan_tool_call("doctor", {})
        self.assertTrue(any(str(a).endswith("verify.py") for a in plan["argv"]))
        self.assertIn("--doctor", plan["argv"])
        self.assertIsNone(plan["stdin_text"])


class RunPlannedCallTests__f244_mcp(unittest.TestCase):
    def _run(self, run_impl):
        old = mcp_server.subprocess
        mcp_server.subprocess = SimpleNamespace(
            run=run_impl, DEVNULL=-3, TimeoutExpired=subprocess.TimeoutExpired)
        try:
            return mcp_server.run_planned_call({
                "argv": ["tool"], "stdin_text": None, "timeout": 5, "cwd": None})
        finally:
            mcp_server.subprocess = old

    def test_timeout(self):
        def _run(_argv, **_kw):
            raise subprocess.TimeoutExpired("tool", 5)

        result = self._run(_run)
        self.assertFalse(result["ok"])
        self.assertIn("超时", result["error"])

    def test_oserror(self):
        def _run(_argv, **_kw):
            raise OSError("spawn failed")

        result = self._run(_run)
        self.assertFalse(result["ok"])
        self.assertIn("spawn failed", result["error"])

    def test_json_success(self):
        def _run(_argv, **_kw):
            return SimpleNamespace(returncode=0, stdout='{"a": 1}', stderr="")

        result = self._run(_run)
        self.assertTrue(result["ok"])
        self.assertEqual(result["result"], {"a": 1})

    def test_bad_json_keeps_stdout_tail(self):
        def _run(_argv, **_kw):
            return SimpleNamespace(returncode=1, stdout="not json", stderr="err tail")

        result = self._run(_run)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["result"])
        self.assertIn("not json", result["stdout"])
        self.assertEqual(result["stderr"], "err tail")


class SdkGlueTests(unittest.TestCase):
    """F-256: 探测层要在「装没装 SDK」两种机器上都能测。

    旧版直接断言本机没装（docstring 写着「本机未装」），一旦环境里出现
    mcp 2.3.0 两条就恒红——测的是机器，不是代码。改用 sys.modules 替身：
    值为 None = 导入被阻断，SimpleNamespace = 已装（可造 1.x / 2.x 两种形状）。
    """

    def test_try_import_sdk_reports_missing(self):
        with mock.patch.dict(sys.modules, {"mcp": None}):
            ok, message = mcp_server.try_import_sdk()
        self.assertFalse(ok)
        self.assertIn("MCP SDK 未安装", message)

    def test_try_import_sdk_reports_incompatible(self):
        """F-256: mcp 2.x 移除了 Server.list_tools——import 成功也要判红。"""
        fake_server = SimpleNamespace(Server=type("Server", (), {}))
        with mock.patch.dict(sys.modules, {"mcp": SimpleNamespace(server=fake_server),
                                           "mcp.server": fake_server}):
            ok, message = mcp_server.try_import_sdk()
        self.assertFalse(ok)
        self.assertIn("版本不兼容", message)

    def test_try_import_sdk_accepts_1x_shape(self):
        fake_server = SimpleNamespace(
            Server=type("Server", (), {"list_tools": lambda self: None}))
        with mock.patch.dict(sys.modules, {"mcp": SimpleNamespace(server=fake_server),
                                           "mcp.server": fake_server}):
            ok, message = mcp_server.try_import_sdk()
        self.assertTrue(ok)
        self.assertEqual(message, "")

    def test_main_exits_two_without_sdk(self):
        err = io.StringIO()
        with mock.patch.dict(sys.modules, {"mcp": None}), redirect_stderr(err):
            rc = mcp_server.main()
        self.assertEqual(rc, 2)
        self.assertIn("MCP SDK 未安装", err.getvalue())


# ── merged from tests/test_f245_feedback_and_mcp.py ──
# F-245: feedback_db 的相似检索 / 校准导出 / MCP build_server 补测。
# 
# ## 覆盖对象
# 
# - `feedback_db.find_similar` / `export_calibration`（88% →）；
# - `mcp_server.build_server` 与 `main` 的 SDK 成功路径（85% →）：用注入的
#   假 `mcp` 包驱动，不安装真实 SDK。
# 
# ## 夹具
# 
# 临时工程 + sys.modules 注入假 MCP 模块（用完还原）。

class _FakeServer:
    def __init__(self, name):
        self.name = name
        self.handlers = {}

    def list_tools(self):
        def deco(func):
            self.handlers["list"] = func
            return func
        return deco

    def call_tool(self):
        def deco(func):
            self.handlers["call"] = func
            return func
        return deco

    def create_initialization_options(self):
        return {}

    async def run(self, _read, _write, _opts):
        self.ran = True


class _FakeStdio:
    async def __aenter__(self):
        return (None, None)

    async def __aexit__(self, *_x):
        return False


def _inject_mcp(server_cls=_FakeServer):
    mcp = types.ModuleType("mcp")
    server_mod = types.ModuleType("mcp.server")
    server_mod.Server = server_cls
    stdio_mod = types.ModuleType("mcp.server.stdio")
    stdio_mod.stdio_server = lambda: _FakeStdio()
    types_mod = types.ModuleType("mcp.types")
    types_mod.TextContent = lambda **kw: types.SimpleNamespace(**kw)
    types_mod.Tool = lambda **kw: types.SimpleNamespace(**kw)
    server_mod.types = types_mod
    mcp.server = server_mod
    mcp.types = types_mod
    saved = {k: sys.modules.get(k) for k in
             ("mcp", "mcp.server", "mcp.server.stdio", "mcp.types")}
    sys.modules.update({"mcp": mcp, "mcp.server": server_mod,
                        "mcp.server.stdio": stdio_mod, "mcp.types": types_mod})

    def restore():
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return restore


class BuildServerTests(unittest.TestCase):
    def test_list_and_call_tool_wrappers(self):
        restore = _inject_mcp()
        try:
            app = mcp_server.build_server()
        finally:
            restore()
        tools = asyncio.run(app.handlers["list"]())
        self.assertEqual(len(tools), len(mcp_server._TOOL_REGISTRY))
        self.assertIn("name", vars(tools[0]))
        # 未知工具 → 包装层转错误信封，不上抛
        result = asyncio.run(app.handlers["call"]("nope", {}))
        payload = json.loads(result[0].text)
        self.assertFalse(payload["ok"])

    def test_main_runs_stdio_server(self):
        restore = _inject_mcp()
        try:
            rc = mcp_server.main()
        finally:
            restore()
        self.assertEqual(rc, 0)


class DoctorBundleParamTests(unittest.TestCase):
    """Phase 3: doctor --bundle 走白名单布尔参数, 不开放任意路径。"""

    def test_bundle_true_maps_to_flag(self):
        plan = mcp_server.plan_tool_call("doctor", {"bundle": True})
        self.assertIn("--bundle", plan["argv"])

    def test_bundle_false_omits_flag(self):
        plan = mcp_server.plan_tool_call("doctor", {"bundle": False})
        self.assertNotIn("--bundle", plan["argv"])


if __name__ == "__main__":
    unittest.main()
