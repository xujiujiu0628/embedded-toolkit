"""F-006 回归: gcc_build 的 import time 上移模块顶部 (2026-08-30 代管 Day 3).

修复前: import time 在 if __name__ == "__main__" 块内, main() 引用 time —
作为脚本运行正常, 但任何未来调用方 import gcc_build 再调 main() 即 NameError
(verify.py 走 subprocess 故未触发, 属埋雷)。
"""


import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import gcc_build  # noqa: E402


class ModuleImportSafetyTests(unittest.TestCase):
    def test_time_bound_at_module_level(self):
        # 修复前 False (time 仅在 __main__ 块内绑定), 被调用方 import 即埋雷
        self.assertTrue(hasattr(gcc_build, "time"))

    def test_main_importable(self):
        from gcc_build import main  # noqa: F401  引用本身不炸
        self.assertTrue(callable(main))


class WorkspaceDerivationTests(unittest.TestCase):
    """F-015 回归 (2026-08-30 主控实锤): 从 A 目录跑 --project 指到 B 工程,
    workspace 若不跟随 B, 日志与 gcc 段配置写回会造出 A/.workbench 伪工程。"""

    def test_project_explicit_workspace_absent_follows_project(self):
        from pathlib import Path
        w = gcc_build.resolve_workspace_mode(
            args_project="D:/proj/B/Makefile", args_workspace=None,
            workspace=Path("D:/toolkit"), project_dir=Path("D:/proj/B"))
        self.assertEqual(w, Path("D:/proj/B"))

    def test_explicit_workspace_always_wins(self):
        from pathlib import Path
        w = gcc_build.resolve_workspace_mode(
            args_project="D:/proj/B/Makefile", args_workspace="D:/ws",
            workspace=Path("D:/ws"), project_dir=Path("D:/proj/B"))
        self.assertEqual(w, Path("D:/ws"))

    def test_no_project_keeps_workspace(self):
        from pathlib import Path
        w = gcc_build.resolve_workspace_mode(
            args_project=None, args_workspace=None,
            workspace=Path("D:/ws"), project_dir=Path("D:/ws/gcc-pilot"))
        self.assertEqual(w, Path("D:/ws"))


class GccSectionLoadTests(unittest.TestCase):
    """F-017 回归: gcc_build 读工程配置必须用 skill="gcc" 段。

    load_project_config 本身返回"某一段"(默认段名 wb 是历史延续, 原 keil
    2026-08-28 中性化、2026-09-05 退役区拆 archive 后改 wb); 旧写法
    `load_project_config(ws).get("gcc")` 恒得 {} → 手工运行不带 --target
    即把工程 config 的 target 写回清空 (2026-08-30 button-toggle 实锤)。
    """

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        os.makedirs(os.path.join(self.tmp, ".workbench"), exist_ok=True)
        with open(os.path.join(self.tmp, ".workbench", "config.json"),
                  "w", encoding="utf-8") as f:
            f.write('{"builder":"gcc","gcc":{"project":"Makefile",'
                    '"target":"button-toggle"},"capture":{"backend":"rtt"}}')

    def test_gcc_section_read_correct(self):
        from wb_runtime import load_project_config
        cfg = load_project_config(self.tmp, skill="gcc")
        self.assertEqual(cfg.get("target"), "button-toggle")

    def test_old_pattern_proves_bug(self):
        # 反证旧写法: 默认段(wb, 历史延续)在 gcc-only 配置下为空 → .get("gcc") 恒 {}
        from wb_runtime import load_project_config
        self.assertEqual(load_project_config(self.tmp).get("gcc", {}), {})


class MakeTimingScaleTests(unittest.TestCase):
    """F-099 修复钉: gcc_build 的 timing_ms 必须是毫秒量级 (P2-4: 曾把秒
    直接当毫秒传入 make_timing, elapsed_ms 偏小 1000 倍)。性质断言: 真实
    耗时 >=0.2s 的操作, elapsed_ms 必须落在 [200, 60000] 而非 [0, 60]。"""

    def test_timing_ms_is_milliseconds_not_seconds(self):
        import time as _time

        from runtime_common import make_timing
        started_at = "2026-09-09T12:00:00+08:00"
        started_ts = _time.time()
        _time.sleep(0.25)   # 250ms — 秒口径会得 0, 毫秒口径得 ~250
        timing = make_timing(started_at, (_time.time() - started_ts) * 1000)
        self.assertGreaterEqual(timing["elapsed_ms"], 200,
                                "elapsed_ms 偏小 1000 倍 (秒当毫秒)")
        self.assertLess(timing["elapsed_ms"], 60000)

    def test_gcc_build_source_uses_ms_conversion(self):
        """静态钉 (F-159 AST 化): gcc_build.py 的 make_timing 调用必须带
        *1000 毫秒换算 — 旧文本匹配 "* 1000" 会随换行/空格/写法漂移假红假绿,
        AST 语义断言抗格式漂移 (行为钉见上例)。"""
        import ast
        import pathlib
        src_path = pathlib.Path(__file__).resolve().parent.parent / \
            "scripts" / "gcc_build.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree)
                 if isinstance(n, ast.Call)
                 and ((isinstance(n.func, ast.Attribute) and n.func.attr == "make_timing")
                      or (isinstance(n.func, ast.Name) and n.func.id == "make_timing"))]
        self.assertTrue(calls, "make_timing 调用消失?")

        def _has_ms_scale(node):
            return (isinstance(node, ast.BinOp)
                    and isinstance(node.op, ast.Mult)
                    and isinstance(node.right, ast.Constant)
                    and node.right.value == 1000)

        for call in calls:
            scaled = any(_has_ms_scale(node)
                         for arg in call.args
                         for node in ast.walk(arg))
            self.assertTrue(scaled,
                            "make_timing 调用缺毫秒换算 (*1000): "
                            f"line {call.lineno}")


class PrecheckPlatformPortableTests(unittest.TestCase):
    """F-164: 预检去 .exe 硬编码 —— ubuntu runner 上 arm-none-eabi-gcc 无后缀,
    旧判定 (Path(gcc_path)/"arm-none-eabi-gcc.exe").exists() 必败, sim-demo job
    速败 errors=-1。新判定统一 shutil.which。"""

    def _run_main(self, machine, which_sideeffects):
        """驱动 main() 到预检出口, 返回解析后的 JSON 信封。
        which_sideeffects: 传给 mock.patch 的 side_effect/return_value 字典。"""
        tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        mk = os.path.join(tmp, "Makefile")
        with open(mk, "w") as f:
            f.write("TARGET = t\n")
        argv = ["gcc_build", "build", "--project", mk, "--json"]
        buf = io.StringIO()
        with mock.patch.object(gcc_build, "load_machine", return_value=machine), \
             mock.patch.object(gcc_build.sys, "argv", argv), \
             mock.patch.object(gcc_build.shutil, "which", **which_sideeffects), \
             contextlib.redirect_stdout(buf):
            gcc_build.main()
        return json.loads(buf.getvalue())

    def _machine(self):
        return {"gcc_path": "/usr/bin", "make_exe": "/usr/bin/make",
                "openocd_exe": "openocd"}

    def test_gcc_not_found_reports_gcc_path_invalid(self):
        env = self._run_main(self._machine(),
                             {"side_effect": lambda *a, **k: None})
        self.assertEqual(env["error"]["code"], "precheck")
        self.assertIn("gcc_path invalid", env["error"]["message"])

    def test_make_not_found_reports_make_exe_invalid(self):
        # gcc 查得到、make 查不到 → 只报 make_exe
        # F-235 SHOULD-FIX: 预检同时探 objcopy/size, 三者都得命中才算 gcc 面 OK
        env = self._run_main(
            self._machine(),
            {"side_effect": lambda name, *a, **k:
             "/usr/bin/" + str(name)
             if str(name).startswith("arm-none-eabi-") else None})
        self.assertEqual(env["error"]["code"], "precheck")
        self.assertIn("make_exe invalid", env["error"]["message"])
        self.assertNotIn("gcc_path invalid", env["error"]["message"])

    def test_objcopy_missing_reported_by_name(self):
        # F-235 SHOULD-FIX: 修前只探 gcc, wch_gcc_path 缺 objcopy 时预检放行,
        # 直到 make 跑 objcopy 才报 "No such file or directory" (错误来自
        # make 而非 toolkit 预检)。缺哪个点哪个名。
        env = self._run_main(
            self._machine(),
            {"side_effect": lambda name, *a, **k:
             "/usr/bin/" + str(name) if str(name).endswith("gcc") else None})
        self.assertEqual(env["error"]["code"], "precheck")
        self.assertIn("objcopy", env["error"]["message"])

    def test_size_missing_reported_by_name(self):
        # 同一条预检对 size 同样生效: 只缺 size 时点 size, 不连坐 objcopy
        env = self._run_main(
            self._machine(),
            {"side_effect": lambda name, *a, **k:
             "/usr/bin/" + str(name)
             if str(name).endswith("gcc") or "objcopy" in str(name) else None})
        self.assertEqual(env["error"]["code"], "precheck")
        self.assertIn("size", env["error"]["message"])
        self.assertNotIn("objcopy", env["error"]["message"])

    def test_both_found_passes_precheck(self):
        # 双命中 → 不再报 precheck（会走 _run_make, mock 掉防真跑）
        env_side = {"return_value": "/usr/bin/arm-none-eabi-gcc"}
        tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        mk = os.path.join(tmp, "Makefile")
        with open(mk, "w") as f:
            f.write("TARGET = t\n")
        buf = io.StringIO()
        import subprocess as sp
        with mock.patch.object(gcc_build, "load_machine",
                               return_value=self._machine()), \
             mock.patch.object(gcc_build.sys, "argv",
                               ["gcc_build", "build", "--project", mk, "--json"]), \
             mock.patch.object(gcc_build.shutil, "which", **env_side), \
             mock.patch.object(gcc_build, "_run_make",
                               return_value=sp.CompletedProcess([], 0)), \
             contextlib.redirect_stdout(buf):
            gcc_build.main()
        env = json.loads(buf.getvalue())
        self.assertNotEqual(env.get("error", {}).get("code"), "precheck")

    def test_no_bare_exe_literal_in_precheck(self):
        # F-159 AST 形态钉: main() 源码不再含 "arm-none-eabi-gcc.exe" 字面量
        import ast
        import pathlib
        src = pathlib.Path(gcc_build.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        main_fn = next(n for n in ast.walk(tree)
                       if isinstance(n, ast.FunctionDef) and n.name == "main")
        literals = [node.value for node in ast.walk(main_fn)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)]
        self.assertFalse([s for s in literals if ".exe" in s],
                         "main() 预检段仍有 .exe 字面量 — F-164 回潮")


class MakefileVarsTests(unittest.TestCase):
    """F-235 真机首跑: TARGET 的赋值算符不止 `=` (CH32 工程写 `TARGET :=`)。

    修前正则只认 `KEY =` / `KEY  =`, `:=` 落空 → target="" → 产物名被
    猜成 main.elf/main.hex → 烧录前报"hex 不存在"。"""

    def _vars(self, body):
        tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        mk = os.path.join(tmp, "Makefile")
        with open(mk, "w", encoding="utf-8") as f:
            f.write(body)
        from pathlib import Path
        return gcc_build._makefile_vars(Path(mk))

    def test_plain_assignment_still_parsed(self):
        got = self._vars("TARGET = blink\nBUILD_DIR = obj\n")
        self.assertEqual(got, {"TARGET": "blink", "BUILD_DIR": "obj"})

    def test_immediate_and_conditional_assignment_parsed(self):
        got = self._vars("TARGET  := ch32v307-hello\nBUILD_DIR ?= build\n")
        self.assertEqual(got, {"TARGET": "ch32v307-hello", "BUILD_DIR": "build"})

    def test_missing_file_returns_empty(self):
        from pathlib import Path
        self.assertEqual(gcc_build._makefile_vars(Path("/nonexistent/Makefile")), {})


# ── merged from tests/test_f243_phase_and_gcc.py ──
# F-243: phase_minus_one 人读输出 + gcc_build 预检/命令构造补测。
# 
# ## 覆盖对象
# 
# - `phase_minus_one`：main 的非 JSON 人读分支（图标/推荐项输出，84%→）；
# - `gcc_build`：`_run_make` 的 clean/rebuild/build 三种命令、`main` 的
#   toolchain 解析失败与预检缺工具两条错误出口、`_makefile_vars` 的 `:=`/`?=`
#   算符、`_parse_log_metrics` 的缺失文件回落（80%→）。

def _call(module, argv, **patches):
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


class MakefileVarTests(unittest.TestCase):
    def test_assignment_operators(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "Makefile")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("TARGET := ch32v307-hello\nBUILD_DIR ?= build\n")
            self.assertEqual(gcc_build._makefile_vars(__import__("pathlib").Path(path)),
                             {"TARGET": "ch32v307-hello", "BUILD_DIR": "build"})

    def test_missing_file_returns_empty(self):
        from pathlib import Path
        self.assertEqual(gcc_build._makefile_vars(Path("no-such-Makefile")), {})


class LogMetricsTests(unittest.TestCase):
    def test_counts_errors_and_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "build.log")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("a.c:1:2: error: boom\nb.c:3:4: warning: meh\n")
            from pathlib import Path
            self.assertEqual(gcc_build._parse_log_metrics(Path(path)),
                             {"errors": 1, "warnings": 1})

    def test_missing_log_returns_minus_one(self):
        from pathlib import Path
        self.assertEqual(gcc_build._parse_log_metrics(Path("no-such.log")),
                         {"errors": -1, "warnings": -1})


class RunMakeTests(unittest.TestCase):
    def _run(self, action, kind="arm"):
        calls = []

        def _run(cmd, **_kw):
            calls.append(cmd)
            return SimpleNamespace(returncode=0)

        old = gcc_build.subprocess
        gcc_build.subprocess = SimpleNamespace(run=_run, STDOUT=-2,
                                               TimeoutExpired=TimeoutError)
        with tempfile.TemporaryDirectory() as tmp:
            try:
                gcc_build._run_make(
                    __import__("pathlib").Path(tmp), action, "t",
                    __import__("pathlib").Path(tmp) / "log.txt",
                    {"make_exe": "make"}, {"kind": kind, "bin_dir": "/bin",
                                            "prefix": "arm-none-eabi-"})
            finally:
                gcc_build.subprocess = old
        return calls

    def test_clean(self):
        calls = self._run("clean")
        self.assertEqual(calls[0][:2], ["make", "clean"])

    def test_rebuild_runs_clean_then_build(self):
        calls = self._run("rebuild")
        self.assertEqual(calls[0][:2], ["make", "clean"])
        self.assertIn("-j", calls[1][1])

    def test_build_arm_does_not_override_cc(self):
        calls = self._run("build")
        self.assertIn("TARGET=t", calls[0])
        self.assertFalse(any(str(a).startswith("CC=") for a in calls[0]))

    def test_build_wch_injects_tool_vars(self):
        calls = self._run("build", kind="wch")
        self.assertTrue(any(str(a).startswith("CC=") for a in calls[0]))
        self.assertTrue(any(str(a).startswith("OBJCOPY=") for a in calls[0]))


class GccMainPrecheckTests(unittest.TestCase):
    def _run(self, *, toolchain_exc=None, which=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        makefile = os.path.join(tmp.name, "Makefile")
        with open(makefile, "w", encoding="utf-8") as fh:
            fh.write("TARGET = app\n")

        def _toolchain(*_a, **_k):
            if toolchain_exc:
                raise ValueError(toolchain_exc)
            return {"kind": "arm", "prefix": "arm-none-eabi-", "bin_dir": "/gcc"}

        old_shutil = gcc_build.shutil
        gcc_build.shutil = SimpleNamespace(which=which or (lambda *_a, **_k: None))
        try:
            return _call(
                gcc_build, ["build", "--project", makefile, "--json"],
                workspace_root=lambda _w: __import__("pathlib").Path(tmp.name),
                load_machine=lambda: {"make_exe": "make", "gcc_path": "/gcc"},
                load_project_config=lambda *a, **k: {},
                resolve_toolchain=_toolchain,
                resolve_workspace_mode=lambda *a, **k: __import__("pathlib").Path(tmp.name),
            )
        finally:
            gcc_build.shutil = old_shutil

    def test_toolchain_error_reported(self):
        rc, out, _ = self._run(toolchain_exc="unknown toolchain")
        self.assertIsNone(rc)
        self.assertEqual(json.loads(out)["error"]["code"], "toolchain")

    def test_missing_tools_reported(self):
        rc, out, _ = self._run()
        self.assertIsNone(rc)
        payload = json.loads(out)
        self.assertEqual(payload["error"]["code"], "precheck")
        self.assertIn("make_exe invalid", payload["error"]["message"])


if __name__ == "__main__":
    unittest.main()
