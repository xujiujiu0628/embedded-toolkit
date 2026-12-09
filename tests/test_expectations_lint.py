"""expectations_lint 回归 (R2 D 项, 2026-08-30).

E1~E11 规则逐条 + 合成全字段冒烟。

F-026 订正: 原"真档冒烟"硬编码维护者本机 adc-oled 路径, 历史重写后变占位符
恒跳过 (本机亦失效)——已改 tempfile 合成清单 (覆盖 texts/patterns/capture_group/
min/max/xfail 全字段面); 真档冒烟改为环境变量 ETK_SMOKE_EXPECTATIONS opt-in。
"""


import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import expectations_lint  # noqa: E402

SMOKE_ENV = "ETK_SMOKE_EXPECTATIONS"  # 真档冒烟 opt-in: 指路径则 lint 之 (F-026)


VALID = {"expectations": [
    {"id": "FR-A", "desc": "boot ok", "texts": ["LED ON"]},
    {"id": "FR-B", "desc": "toggles", "patterns": [r"TGL \d+"],
     "capture_group": 1, "min": 1, "max": 10},
]}


class LintFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "expectations.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            if isinstance(data, str):
                f.write(data)
            else:
                json.dump(data, f, ensure_ascii=False)
        return expectations_lint.lint_file(self.path)

    def test_valid_clean(self):
        out = self._write(VALID)
        self.assertEqual(out["errors"], [])
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["item_count"], 2)

    def test_e1_unparseable(self):
        out = self._write("{not json")
        self.assertTrue(any(e.startswith("E1") for e in out["errors"]))

    def test_e1_top_level_list_rejected(self):
        out = self._write([{"id": "A"}])
        self.assertTrue(any(e.startswith("E1") for e in out["errors"]))

    def test_e1_empty_expectations(self):
        out = self._write({"expectations": []})
        self.assertTrue(any(e.startswith("E1") for e in out["errors"]))

    def test_e2_duplicate_id(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"]},
            {"id": "A", "desc": "d", "texts": ["y"]}]})
        self.assertTrue(any("E2" in e and "重复" in e for e in out["errors"]))

    def test_e2_missing_id(self):
        out = self._write({"expectations": [{"desc": "d", "texts": ["x"]}]})
        self.assertTrue(any(e.startswith("E2") for e in out["errors"]))

    def test_e3_missing_desc(self):
        out = self._write({"expectations": [{"id": "A", "texts": ["x"]}]})
        self.assertTrue(any(e.startswith("E3") for e in out["errors"]))

    def test_e4_both_texts_and_patterns(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "patterns": ["y"]}]})
        self.assertTrue(any(e.startswith("E4") for e in out["errors"]))

    def test_e4_neither(self):
        out = self._write({"expectations": [{"id": "A", "desc": "d"}]})
        self.assertTrue(any(e.startswith("E4") for e in out["errors"]))

    def test_e5_bad_regex(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "patterns": ["TGL (\\d+"]}]})
        self.assertTrue(any(e.startswith("E5") for e in out["errors"]))

    def test_e6_xfail_without_reason(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "xfail": True}]})
        self.assertTrue(any(e.startswith("E6") for e in out["errors"]))

    def test_e7_capture_group_with_texts(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "capture_group": 1}]})
        self.assertTrue(any(e.startswith("E7") for e in out["errors"]))

    def test_e7_capture_group_zero(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "patterns": ["(x)"], "capture_group": 0}]})
        self.assertTrue(any(e.startswith("E7") for e in out["errors"]))

    def test_e8_nan_min(self):
        # Python json 接受 NaN 字面量 — 正是 M1 发现的"恒 pass"漏洞入口
        out = self._write('{"expectations": [{"id": "A", "desc": "d", '
                          '"patterns": ["(\\\\d+)"], "capture_group": 1, '
                          '"min": NaN}]}')
        self.assertTrue(any(e.startswith("E8") for e in out["errors"]))

    def test_e9_min_greater_than_max(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "patterns": ["(\\d+)"],
             "capture_group": 1, "min": 10, "max": 1}]})
        self.assertTrue(any(e.startswith("E9") for e in out["errors"]))

    # --- F-112 负断言规则 ---

    def test_e10_forbidden_empty_list(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "forbidden_texts": []}]})
        self.assertTrue(any(e.startswith("E10") for e in out["errors"]))

    def test_e10_forbidden_bad_regex(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"],
             "forbidden_patterns": ["TGL (\\d+"]}]})
        self.assertTrue(any(e.startswith("E10") and "非法正则" in e
                            for e in out["errors"]))

    def test_e10_forbidden_non_string_elem(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"],
             "forbidden_texts": ["ok", 42]}]})
        self.assertTrue(any(e.startswith("E10") for e in out["errors"]))

    def test_e11_suicide_same_string_both_sides(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "forbidden_texts": ["x"]}]})
        self.assertTrue(any(e.startswith("E11") and "永远 FAIL" in e
                            for e in out["errors"]))

    def test_e11_suicide_patterns_side(self):
        # F-114/M-3: patterns × forbidden_patterns 同串也是自杀配置 (spec
        # F-112 §3.3 原文含 patterns, 初版只查了 texts 侧)
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "patterns": [r"TGL \d+"],
             "forbidden_patterns": [r"TGL \d+"]}]})
        self.assertTrue(any(e.startswith("E11") for e in out["errors"]))

    def test_e11_code_routing_independent_of_message(self):
        # F-114/L-1: 规则码由 (code,msg) 元组携带, 非文案子串嗅探——
        # 结构错→E10、自杀→E11, 两条各验其码不串
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "forbidden_texts": []}]})
        self.assertTrue(all(e.startswith("E10") for e in out["errors"]))
        self.assertEqual([e for e in out["errors"] if e.startswith("E11")], [])

    def test_e11_xfail_with_forbidden_warned(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "xfail": True,
             "xfail_reason": "wip", "forbidden_texts": ["y"]}]})
        self.assertEqual(out["errors"], [])
        self.assertTrue(any(w.startswith("E11") for w in out["warnings"]))

    def test_forbidden_valid_clean(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "patterns": [r"ok \d+"],
             "forbidden_texts": ["boom"],
             "forbidden_patterns": ["^\\[E\\] "]}]})
        self.assertEqual(out["errors"], [], out["errors"])
        self.assertEqual(out["warnings"], [])

    def test_xfail_items_produce_warning(self):
        out = self._write({"expectations": [
            {"id": "A", "desc": "d", "texts": ["x"], "xfail": True,
             "xfail_reason": "not implemented"}]})
        self.assertEqual(out["errors"], [])
        self.assertTrue(any("xfail" in w for w in out["warnings"]))

    def test_missing_file_is_error(self):
        out = expectations_lint.lint_file(os.path.join(self.tmp, "nope.json"))
        self.assertTrue(any(e.startswith("E0") for e in out["errors"]))

    def test_cli_exit_codes_and_json(self):
        # error → 退出码 1; --json 输出带 verdict
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        r = subprocess.run(
            [sys.executable,
             os.path.join(os.path.dirname(os.path.dirname(
                 os.path.abspath(__file__))), "scripts", "expectations_lint.py"),
             self.path, "--json"],
            capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 1)
        payload = json.loads(r.stdout)
        self.assertEqual(payload["verdict"], "error")

    def test_json_output_utf8_regardless_of_console(self):
        # F-025 回归: 曾随环境——Windows GBK 控制台下中文字段以 GBK 字节落管道,
        # 父进程按 utf-8 解码崩溃。脚本自身强制 stdout/stderr UTF-8 后,
        # 即使被强制成 GBK 环境, --json 输出仍必须是合法 UTF-8 JSON。
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        env = dict(os.environ, PYTHONIOENCODING="gbk")
        r = subprocess.run(
            [sys.executable,
             os.path.join(os.path.dirname(os.path.dirname(
                 os.path.abspath(__file__))), "scripts", "expectations_lint.py"),
             self.path, "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env=env, timeout=60)
        self.assertEqual(r.returncode, 1)
        payload = json.loads(r.stdout)
        self.assertEqual(payload["verdict"], "error")


class SyntheticSmokeTests(unittest.TestCase):
    """F-026: 冒烟从"维护者本机真档"改为"tempfile 合成全字段清单"——任何
    机器任何检出都应跑通; 真档冒烟保留能力, 经 ETK_SMOKE_EXPECTATIONS opt-in。"""

    FULL_FEATURED = {"expectations": [
        {"id": "FR-SYS-01", "desc": "启动横幅", "texts": ["=== boot ==="],
         "forbidden_texts": ["watchdog reset"]},          # F-112 全字段面扩充
        {"id": "FR-ADC-02", "desc": "毫伏读数", "patterns": [r"mv=(\d{4})"],
         "capture_group": 1, "min": 0, "max": 3300},
        {"id": "FR-TGL-03", "desc": "已知缺陷留痕", "patterns": [r"TGL \d+"],
         "xfail": True, "xfail_reason": "L3 回绕 deferred, 见台账"},
    ]}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_full_featured_manifest_clean_xfail_warned(self):
        p = os.path.join(self.tmp, "expectations.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(self.FULL_FEATURED, f, ensure_ascii=False)
        out = expectations_lint.lint_file(p)
        self.assertEqual(out["errors"], [], out["errors"])
        self.assertEqual(out["item_count"], 3)
        self.assertEqual(len(out["warnings"]), 1,
                         "xfail 提示是唯一合法 warning: " + str(out["warnings"]))
        self.assertIn("xfail", out["warnings"][0])

    @unittest.skipUnless(os.path.isfile(os.environ.get(SMOKE_ENV, "")),
                         f"未设 {SMOKE_ENV} 真档冒烟路径")
    def test_real_project_expectations_clean_opt_in(self):
        out = expectations_lint.lint_file(os.environ[SMOKE_ENV])
        self.assertEqual(out["errors"], [], out["errors"])
        self.assertGreaterEqual(out["item_count"], 1)


# ── merged from tests/test_f239_expectations_lint.py ──
# F-239: expectations_lint 的 CLI 出口补测。
# 
# ## 覆盖对象
# 
# `scripts/expectations_lint.py` 此前 67% 覆盖（2026-11-02 实测）：E1~E15 判据
# 与 `lint_file` 分支已由 `test_expectations_lint.py` 覆盖，缺的是 `main()`
# 的路径解析（--path / --project / cwd 发现）与三种 verdict 输出。
# 
# ## 夹具
# 
# 临时工程 `.workbench/expectations.json`；cwd 发现用模块引用替换
# `find_project_root`，不依赖真实目录树。

VALID__f239_expectations_lint = {"expectations": [
    {"id": "FR-A", "desc": "boot ok", "texts": ["LED ON"]},
]}


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["expectations_lint.py", *argv]
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = expectations_lint.main()
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class LintFileMissingTests(unittest.TestCase):
    def test_missing_file_reports_e0(self):
        result = expectations_lint.lint_file(os.path.join(tempfile.gettempdir(), "no-such-exp.json"))
        self.assertEqual(result["errors"], ["E0: 文件不存在"])


class MainPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "expectations.json")
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(VALID__f239_expectations_lint, fh, ensure_ascii=False)

    def test_valid_path_text_clean(self):
        rc, out, _ = _run([self.path])
        self.assertEqual(rc, 0)
        self.assertIn("CLEAN", out)
        self.assertIn("1 条期望全部合规", out)

    def test_valid_path_json_verdict(self):
        rc, out, _ = _run([self.path, "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["verdict"], "clean")
        self.assertEqual(payload["item_count"], 1)

    def test_invalid_path_exit_one(self):
        bad = os.path.join(self.tmp.name, "bad.json")
        with open(bad, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        rc, out, _ = _run([bad])
        self.assertEqual(rc, 1)
        self.assertIn("[E]", out)

    def test_project_flag_resolves_workbench_path(self):
        proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(proj, ".workbench"))
        with open(os.path.join(proj, ".workbench", "expectations.json"), "w", encoding="utf-8") as fh:
            json.dump(VALID__f239_expectations_lint, fh, ensure_ascii=False)
        rc, out, _ = _run(["--project", proj, "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["verdict"], "clean")

    def test_cwd_discovery_when_no_path(self):
        proj = os.path.join(self.tmp.name, "cwdproj")
        os.makedirs(os.path.join(proj, ".workbench"))
        with open(os.path.join(proj, ".workbench", "expectations.json"), "w", encoding="utf-8") as fh:
            json.dump(VALID__f239_expectations_lint, fh, ensure_ascii=False)
        with mock.patch.object(expectations_lint, "find_project_root", return_value=proj):
            rc, out, _ = _run(["--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["verdict"], "clean")

    def test_no_path_and_no_project_exit_two(self):
        with mock.patch.object(expectations_lint, "find_project_root", return_value=None):
            rc, _, err = _run([])
        self.assertEqual(rc, 2)
        self.assertIn("未指定路径", err)


if __name__ == "__main__":
    unittest.main()
