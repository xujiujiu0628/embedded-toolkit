"""F-049: 覆盖缺口 lint — 用 AST 扫描 scripts/ 下 .py 文件, 列出"未被任何 test_*.py
import 或函数级引用"的文件, 取代旧"行数红线"假命题 (2026-09-02 方案四-3).

判据说明 (与原"行数红线"对比):
  - 行数红线是假命题: 一个 200 行 const array 和一个 200 行状态机, 风险天差地别
  - 覆盖缺口是真问题: 工程师加了新模块, 忘了给测试加 hook, PC 测试编译过但
    这条路径根本没测到
  - 解决: scripts/ 下每个 .py 应当被某 test_*.py 通过 import / 函数引用

契约定下来:
  - 工具名: scripts/coverage_lint.py (与 expectations_lint 平级)
  - 用法: python scripts/coverage_lint.py [--scripts-dir DIR] [--tests-dir DIR]
                          [--strict] [--json]
  - 输出: 列出未被任何 test 引用的 scripts 文件
  - --strict: 存在未覆盖文件 → exit 1 (CI 门禁用)
  - 默认: 仅打印报告, exit 0 (诊断模式)
  - AST 判据: 扫 test_*.py 的 import / from-import, 收集所有引用的模块名
  - 文件名 fallback: 模块名 'foo' 也匹配 'foo.py' (主仓命名惯例)
  - legacy/ 目录豁免 (F-029 退役 keil 桥, 不强制覆盖)
  - 自身豁免: coverage_lint.py 自己的测试就是 coverage_lint_test.py
"""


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

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import coverage_lint  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(coverage_lint.__file__))


REPO_ROOT = os.path.dirname(SCRIPTS)


class FindReferencedModulesTests(unittest.TestCase):
    """F-049 单元: _find_referenced_modules() 扫 test_*.py 的 import 树"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_empty_test_dir_returns_empty_set(self):
        self.assertEqual(coverage_lint._find_referenced_modules(self.tmp), set())

    def test_simple_import_collected(self):
        with open(os.path.join(self.tmp, "t1.py"), "w", encoding="utf-8") as f:
            f.write("import foo\nimport bar\n")
        mods = coverage_lint._find_referenced_modules(self.tmp)
        self.assertEqual(mods, {"foo", "bar"})

    def test_from_import_collected(self):
        with open(os.path.join(self.tmp, "t1.py"), "w", encoding="utf-8") as f:
            f.write("from baz import qux\n")
        mods = coverage_lint._find_referenced_modules(self.tmp)
        self.assertIn("baz", mods)
        # alias 名字 (qux) 不再被当作"被引用的脚本名"
        # 这是 F-049 自审 (2026-09-03) 修复: alias 是变量/类/函数, 不是文件名
        self.assertNotIn("qux", mods)

    def test_relative_from_import_no_alias_noise(self):
        # 相对 import: from .x import y → y 不应被算成"被引用的脚本"
        with open(os.path.join(self.tmp, "t1.py"), "w", encoding="utf-8") as f:
            f.write("from . import helper\n")
        mods = coverage_lint._find_referenced_modules(self.tmp)
        self.assertIn("helper", mods)
        # 'helper' 是 module 名, 不应同时塞 alias (此处 alias 同名)

    def test_relative_from_import_with_aliases(self):
        # 相对 import 带 alias: from .verify import main → 只算 'verify',
        # 不算 'main' (main 是函数, 不是脚本)
        with open(os.path.join(self.tmp, "t1.py"), "w", encoding="utf-8") as f:
            f.write("from .verify import main as entry\n")
        mods = coverage_lint._find_referenced_modules(self.tmp)
        self.assertIn("verify", mods)
        # alias 名 (main / entry) 都不应进 mods
        self.assertNotIn("main", mods)
        self.assertNotIn("entry", mods)

    def test_relative_import_collected(self):
        with open(os.path.join(self.tmp, "t1.py"), "w", encoding="utf-8") as f:
            f.write("from . import helper\nfrom .. import sibling\n")
        mods = coverage_lint._find_referenced_modules(self.tmp)
        # 相对 import 不带 . 前缀, 提取末段
        self.assertIn("helper", mods)
        self.assertIn("sibling", mods)

    def test_syntax_error_test_file_does_not_crash(self):
        with open(os.path.join(self.tmp, "t1.py"), "w", encoding="utf-8") as f:
            f.write("def broken(:\n")  # 语法错
        # 不应抛, 返回空 set (或至少不挂)
        mods = coverage_lint._find_referenced_modules(self.tmp)
        self.assertIsInstance(mods, set)

    def test_non_py_files_ignored(self):
        with open(os.path.join(self.tmp, "readme.md"), "w", encoding="utf-8") as f:
            f.write("import ghost\n")
        mods = coverage_lint._find_referenced_modules(self.tmp)
        self.assertEqual(mods, set())


class FindUncoveredScriptsTests(unittest.TestCase):
    """F-049 单元: _find_uncovered_scripts() 找"无引用"文件"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.scripts = os.path.join(self.ws, "scripts")
        self.tests = os.path.join(self.ws, "tests")
        os.makedirs(self.scripts)
        os.makedirs(self.tests)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def _add_script(self, name):
        with open(os.path.join(self.scripts, name), "w", encoding="utf-8") as f:
            f.write("# placeholder\n")

    def _add_test(self, name, imports):
        with open(os.path.join(self.tests, name), "w", encoding="utf-8") as f:
            f.write(f"import {imports}\n")

    def test_all_covered_returns_empty(self):
        self._add_script("a.py")
        self._add_script("b.py")
        self._add_test("t1.py", "a, b")
        uncovered = coverage_lint._find_uncovered_scripts(
            self.scripts, self.tests)
        self.assertEqual(uncovered, [])

    def test_one_uncovered_detected(self):
        self._add_script("a.py")
        self._add_script("b.py")
        self._add_test("t1.py", "a")  # 只覆盖 a
        uncovered = coverage_lint._find_uncovered_scripts(
            self.scripts, self.tests)
        self.assertEqual(uncovered, ["b.py"])

    def test_legacy_subdir_excluded(self):
        # 2026-09-05 F-067b: Keil 退役区拆 archive 后 DIR_EXEMPT 清空,
        # 但 legacy/ 目录在 os.walk 中仍可下钻; 未来再有工具置入时按需
        # 重新加入 DIR_EXEMPT。本测试验证当前语义:
        # legacy/ 子树下的 .py 文件**会**被报告 (与其他未覆盖脚本同等),
        # 不再有"自动豁免"——这与 F-029 时期的"legacy/ 不强制覆盖"不同。
        os.makedirs(os.path.join(self.scripts, "legacy"))
        self._add_script("a.py")
        with open(os.path.join(self.scripts, "legacy", "old.py"), "w",
                  encoding="utf-8") as f:
            f.write("# old\n")
        self._add_test("t1.py", "a")
        uncovered = coverage_lint._find_uncovered_scripts(
            self.scripts, self.tests)
        # legacy/old.py 在结果里 (不再豁免)
        self.assertIn("legacy/old.py", uncovered)
        # a.py 不在 (有测试 a 引用)
        self.assertNotIn("a.py", uncovered)

    def test_coverage_lint_self_excluded(self):
        # coverage_lint.py 自身是工具, 它的测试就是 coverage_lint_test.py
        # 工具自检 — 不算"未覆盖"
        self._add_script("a.py")
        self._add_script("coverage_lint.py")
        self._add_test("t1.py", "a")
        uncovered = coverage_lint._find_uncovered_scripts(
            self.scripts, self.tests)
        # coverage_lint.py 不在结果 (工具豁免)
        self.assertNotIn("coverage_lint.py", uncovered)
        self.assertEqual(uncovered, [])


class CliTests(unittest.TestCase):
    """F-049 集成: --strict 旗标, --json 输出, 默认 exit 0"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.scripts = os.path.join(self.ws, "scripts")
        self.tests = os.path.join(self.ws, "tests")
        os.makedirs(self.scripts)
        os.makedirs(self.tests)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_json_output_parseable(self):
        with open(os.path.join(self.scripts, "orphan.py"), "w",
                  encoding="utf-8") as f:
            f.write("# placeholder\n")
        r = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "coverage_lint.py"),
             "--scripts-dir", self.scripts, "--tests-dir", self.tests,
             "--json"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(r.stdout)
        self.assertIn("uncovered", doc)
        self.assertIn("orphan.py", doc["uncovered"])

    def test_strict_exits_nonzero_on_uncovered(self):
        with open(os.path.join(self.scripts, "orphan.py"), "w",
                  encoding="utf-8") as f:
            f.write("# placeholder\n")
        r = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "coverage_lint.py"),
             "--scripts-dir", self.scripts, "--tests-dir", self.tests,
             "--strict"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("orphan.py", r.stdout)

    def test_default_exits_zero_with_uncovered(self):
        # 默认模式 (无 --strict): 仅报告, 不阻断
        with open(os.path.join(self.scripts, "orphan.py"), "w",
                  encoding="utf-8") as f:
            f.write("# placeholder\n")
        r = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "coverage_lint.py"),
             "--scripts-dir", self.scripts, "--tests-dir", self.tests],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("orphan.py", r.stdout)


# ── merged from tests/test_f239_coverage_lint.py ──
# F-239: coverage_lint 的文本报告与 main 进程内补测。
# 
# ## 覆盖对象
# 
# `scripts/coverage_lint.py` 此前 71% 覆盖（2026-11-02 实测）：`_format_text_report`
# 与 `main()` 只被子进程用例触达，`coverage run` 不计入报告。本文件在进程内
# 调 main()，把 CLI 分支纳入覆盖率账本。
# 
# ## 夹具
# 
# 临时 `scripts/` + `tests/` 双目录：一个被 import 的模块（covered）+ 一个
# 无人 import 的模块（uncovered），静态可达闭包判定即红。

def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["coverage_lint.py", *argv]
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = coverage_lint.main()
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class FormatTextReportTests(unittest.TestCase):
    def test_no_gaps(self):
        text = coverage_lint._format_text_report([], "/s", "static-reachability")
        self.assertIn("0 个未覆盖文件", text)

    def test_lists_files_with_and_without_pct(self):
        text = coverage_lint._format_text_report(
            ["a.py", "b.py"], "/s", "coverage-data", {"a.py": 0.0})
        self.assertIn("- a.py  (executed 0.0% of statements)", text)
        self.assertIn("- b.py", text)
        self.assertNotIn("- b.py  (", text)


class MainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.scripts = os.path.join(self.tmp.name, "scripts")
        self.tests = os.path.join(self.tmp.name, "tests")
        os.makedirs(self.scripts)
        os.makedirs(self.tests)
        self._write(os.path.join(self.scripts, "covered.py"), "def f():\n    return 1\n")
        self._write(os.path.join(self.scripts, "uncovered.py"), "def g():\n    return 2\n")
        self._write(os.path.join(self.tests, "test_covered.py"),
                    "import covered\n\n\ndef test_f():\n    assert covered.f() == 1\n")

    @staticmethod
    def _write(path, text):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_text_report_lists_uncovered(self):
        rc, out, _ = _run(["--scripts-dir", self.scripts, "--tests-dir", self.tests])
        self.assertEqual(rc, 0)
        self.assertIn("uncovered.py", out)
        self.assertIn("static-reachability", out)

    def test_strict_exits_one(self):
        rc, _, _ = _run(["--scripts-dir", self.scripts, "--tests-dir", self.tests,
                         "--strict"])
        self.assertEqual(rc, 1)

    def test_json_contract(self):
        rc, out, _ = _run(["--scripts-dir", self.scripts, "--tests-dir", self.tests,
                           "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["tool"], "coverage_lint")
        self.assertEqual(payload["mode"], "static-reachability")
        self.assertIn("uncovered.py", payload["uncovered"])

    def test_missing_coverage_data_exits_two(self):
        """coverage 包缺失或数据文件不存在都走 exit 2（两条 EnvironmentError）。
        CI 的 unittest 腿不装 coverage，本机装了 → 断言两条文案都接受。"""
        rc, _, err = _run(["--scripts-dir", self.scripts, "--tests-dir", self.tests,
                           "--coverage-data", os.path.join(self.tmp.name, "no.coverage")])
        self.assertEqual(rc, 2)
        self.assertTrue("不存在" in err or "coverage 包" in err, err)


# ── merged from tests/test_f245_tail2.py ──
# F-245: coverage_lint / capture_rtt / duration_profile 的边界分支补测。
# 
# ## 覆盖对象
# 
# - `coverage_lint`：非目录 scripts/tests、语法错脚本、coverage 包缺失、
#   analysis2 抛错/零语句文件、tests_dir 默认推断；
# - `capture_rtt._rtt_cleanup`：正常终止与超时强杀；
# - `duration_profile`：demo 文本路径与真实数据 warning 打印。

class CoverageLintEdgeTests(unittest.TestCase):
    def test_non_dir_scripts_yields_nothing(self):
        self.assertEqual(list(coverage_lint._iter_script_files(
            os.path.join(tempfile.gettempdir(), "no-such-dir"))), [])

    def test_non_dir_tests_yields_no_modules(self):
        self.assertEqual(coverage_lint._find_referenced_modules(
            os.path.join(tempfile.gettempdir(), "no-such-tests")), set())

    def test_syntax_error_script_has_empty_graph_node(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "broken.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("def broken(:\n")
            graph = coverage_lint._internal_import_graph(tmp)
        self.assertEqual(graph["broken"], set())

    def test_coverage_import_error_raises_environment_error(self):
        saved = sys.modules.get("coverage")
        sys.modules["coverage"] = None
        try:
            with self.assertRaises(EnvironmentError):
                coverage_lint._uncovered_from_coverage_data(
                    tempfile.gettempdir(), "x.coverage")
        finally:
            if saved is None:
                sys.modules.pop("coverage", None)
            else:
                sys.modules["coverage"] = saved

    def test_analysis_errors_and_zero_statement_files(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            for name, body in (("bad.py", "x = 1\n"),
                               ("empty.py", "# only comment\n"),
                               ("half.py", "y = 2\n")):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                    fh.write(body)
            data = os.path.join(tmp, "d.coverage")
            with open(data, "w", encoding="utf-8") as fh:
                fh.write("")

            class _Cov:
                def load(self):
                    pass

                def analysis2(self, full):
                    if full.endswith("bad.py"):
                        raise RuntimeError("not measured")
                    if full.endswith("empty.py"):
                        return (full, [], [], [], [])
                    return (full, [1, 2], [], [2], [])

            fake = types.ModuleType("coverage")
            fake.Coverage = lambda data_file=None: _Cov()
            saved = sys.modules.get("coverage")
            sys.modules["coverage"] = fake
            try:
                uncovered, pct = coverage_lint._uncovered_from_coverage_data(tmp, data)
            finally:
                if saved is None:
                    sys.modules.pop("coverage", None)
                else:
                    sys.modules["coverage"] = saved
        self.assertIn("bad.py", uncovered)
        self.assertNotIn("empty.py", uncovered)
        self.assertEqual(pct["half.py"], 50.0)

    def test_main_infers_tests_dir(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            scripts = os.path.join(tmp, "scripts")
            os.makedirs(scripts)
            with open(os.path.join(scripts, "a.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            os.makedirs(os.path.join(tmp, "tests"))
            out = io.StringIO()
            old = sys.argv
            sys.argv = ["coverage_lint.py", "--scripts-dir", scripts]
            try:
                with redirect_stdout(out):
                    rc = coverage_lint.main()
            finally:
                sys.argv = old
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
