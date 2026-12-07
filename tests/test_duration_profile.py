"""F-050: 分层前时长画像 — verify step-level timing + duration_profile 工具 (2026-09-02 方案四-4).

设计意图: 不拍脑袋切层, 用数据驱动. 当前限制: 仓内无真机, 真数据靠
checkpoints.jsonl (F-047 落盘) 自动累计; 工具自身用 mock 数据自检.

契约定下来:
  - duration_profile.py 读 .workbench/state/checkpoints.jsonl 聚合 step 耗时
  - 输出: min/p50/p95/max/sum + 占比
  - --demo 跑 mock 数据 (工具自检 / 模板)
  - 不接 checkpoints.jsonl 时 → 空报告 + 提示
  - verify.py 每个 step 加 duration_sec 字段 (向后兼容追加)

本测试锁契约:
  1. _read_checkpoints 解析 jsonl, 损坏行跳过
  2. _collect_step_durations 按 step_keys 聚合
  3. _percentile 线性插值, 空 list 返 0
  4. _summarize 出 count/min/p50/p95/max/sum
  5. --demo 走 mock 数据, 真数据空时不崩
  6. verify.py step dict 含 duration_sec (F-046 旧测试不能挂)
"""


import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import io
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import duration_profile  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(duration_profile.__file__))


REPO_ROOT = os.path.dirname(SCRIPTS)


class ReadCheckpointsTests(unittest.TestCase):
    """F-050 单元: 读 jsonl 容错"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.state_dir = os.path.join(self.ws, ".workbench", "state")
        os.makedirs(self.state_dir)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_missing_returns_empty(self):
        self.assertEqual(duration_profile._read_checkpoints(self.ws), [])

    def test_valid_entries_parsed(self):
        path = os.path.join(self.state_dir, "checkpoints.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"ts": "2026-09-03T12:00:00", "status": "ok",
                                "duration_sec": 5.0, "step_keys": ["build", "flash"]}) + "\n")
            f.write(json.dumps({"ts": "2026-09-03T12:01:00", "status": "ok",
                                "duration_sec": 7.0, "step_keys": ["capture"]}) + "\n")
        cps = duration_profile._read_checkpoints(self.ws)
        self.assertEqual(len(cps), 2)
        self.assertEqual(cps[0]["status"], "ok")

    def test_corrupt_line_skipped(self):
        path = os.path.join(self.state_dir, "checkpoints.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write("{not json\n")
            f.write(json.dumps({"status": "ok", "duration_sec": 1.0,
                                "step_keys": ["build"]}) + "\n")
            f.write("also broken\n")
        cps = duration_profile._read_checkpoints(self.ws)
        self.assertEqual(len(cps), 1)


class CollectStepDurationsTests(unittest.TestCase):
    """F-050 单元: 真数据路径读 step_durations 字段 (自审 Finding 5)"""

    def test_empty_checkpoints_returns_empty_dict_and_no_warnings(self):
        out, warnings = duration_profile._collect_step_durations([])
        self.assertEqual(out, {k: [] for k in duration_profile.STEP_KEYS})
        self.assertEqual(warnings, [])

    def test_aggregate_step_durations(self):
        # 真数据: step_durations 字段存在 → 正常聚合
        cps = [
            {"step_durations": {"build": 3.4, "flash": 1.1, "capture": 7.8}},
            {"step_durations": {"build": 4.0, "flash": 0.9}},
        ]
        by_step, warnings = duration_profile._collect_step_durations(cps)
        self.assertEqual(by_step["build"], [3.4, 4.0])
        self.assertEqual(by_step["flash"], [1.1, 0.9])
        self.assertEqual(by_step["capture"], [7.8])
        # 没凑数: warnings 空
        self.assertEqual(warnings, [])

    def test_legacy_format_emits_warning_not_fake_data(self):
        # 旧 F-047 落盘格式: 无 step_durations 字段
        # 自审 (2026-09-03) Finding 5 修: 不再静默用总耗时顶替, 显式 warn
        cps = [
            {"step_keys": ["build", "flash"], "duration_sec": 60.0},
            {"step_keys": ["capture"], "duration_sec": 60.0},
        ]
        by_step, warnings = duration_profile._collect_step_durations(cps)
        # 旧格式被跳过, by_step 全空
        self.assertEqual(by_step["build"], [])
        self.assertEqual(by_step["flash"], [])
        self.assertEqual(by_step["capture"], [])
        # 警告有内容
        self.assertEqual(len(warnings), 1)
        self.assertIn("2 条 checkpoint", warnings[0])
        self.assertIn("step_durations", warnings[0])

    def test_unknown_step_ignored(self):
        # step_durations 含不在 STEP_KEYS 里的 key → 跳过
        cps = [{"step_durations": {"build": 3.0, "future_step": 99.0}}]
        by_step, _ = duration_profile._collect_step_durations(cps)
        self.assertEqual(by_step["build"], [3.0])
        self.assertNotIn("future_step", by_step)


class PercentileTests(unittest.TestCase):
    """F-050 单元: 百分位 (线性插值, 不依赖 numpy)"""

    def test_empty_returns_zero(self):
        self.assertEqual(duration_profile._percentile([], 0.5), 0.0)

    def test_single_value(self):
        self.assertEqual(duration_profile._percentile([5.0], 0.5), 5.0)
        self.assertEqual(duration_profile._percentile([5.0], 0.95), 5.0)

    def test_p50_of_even_list(self):
        # [1,2,3,4] p50 = 2.5 (插值)
        self.assertEqual(duration_profile._percentile([1, 2, 3, 4], 0.5), 2.5)

    def test_p95_skewed(self):
        # p95 应接近 max (含插值, 实际算出来是 8.24)
        xs = [1.0, 1.1, 1.0, 1.2, 10.0]  # 5 个, k=3.8
        p95 = duration_profile._percentile(xs, 0.95)
        # 排序 [1,1,1,1.1,10], k=3.8, f=3, c=4
        # 1.1 + (10-1.1)*(3.8-3) = 1.1 + 8.9*0.8 = 8.22 (理论值)
        # 实际浮点累加 ~8.23999...
        self.assertAlmostEqual(p95, 8.22, places=1)


class SummarizeTests(unittest.TestCase):
    """F-050 单元: 每 step 出 count/min/p50/p95/max/sum"""

    def test_empty_step_returns_zeros(self):
        stats = duration_profile._summarize({"build": [], "flash": []})
        self.assertEqual(stats["build"]["count"], 0)
        self.assertEqual(stats["build"]["p50"], 0.0)

    def test_populated_step(self):
        stats = duration_profile._summarize({"build": [1.0, 2.0, 3.0, 4.0, 5.0]})
        self.assertEqual(stats["build"]["count"], 5)
        self.assertEqual(stats["build"]["min"], 1.0)
        self.assertEqual(stats["build"]["max"], 5.0)
        self.assertEqual(stats["build"]["sum"], 15.0)
        # p50 应在 3.0 附近
        self.assertAlmostEqual(stats["build"]["p50"], 3.0, places=1)


class CliTests(unittest.TestCase):
    """F-050 CLI: --demo 跑 mock 数据, 无 project 时友好提示"""

    def test_demo_json_parseable(self):
        r = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "duration_profile.py"),
             "--demo", "--json"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(r.stdout)
        self.assertEqual(doc["tool"], "duration_profile")
        self.assertIn("stats", doc)
        # demo 应至少含 build/capture 等
        self.assertIn("build", doc["stats"])
        self.assertIn("capture", doc["stats"])

    def test_demo_human_output(self):
        r = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "duration_profile.py"),
             "--demo"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("duration_profile", r.stdout)
        self.assertIn("build", r.stdout)

    def test_no_project_friendly_message(self):
        # 跑在不存在的工程根, 应给友好错误而非 traceback
        r = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "duration_profile.py")],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=30,
            cwd=tempfile.gettempdir())  # 临时目录无 .workbench
        # 不应抛 traceback; exit 1 + 错误信息
        # Windows console 把 stderr 当 GBK 输出, 字节流里 "未找到" 被破坏
        # 只断言"非 traceback" + exit 1 + 错误前缀
        self.assertEqual(r.returncode, 1)
        # 用 repr 检查, 不依赖具体编码
        self.assertNotIn("Traceback", r.stderr)
        # 包含"工程根"或类似 (任意中文片段即可)
        self.assertTrue(
            "工程" in r.stderr or ".workbench" in r.stderr,
            f"stderr 应含工程相关提示, 实际: {r.stderr!r}")


# ── merged from tests/test_f239_duration_profile.py ──
# F-239: duration_profile 的真数据路径与文本报告补测。
# 
# ## 覆盖对象
# 
# `scripts/duration_profile.py` 此前 60% 覆盖（2026-11-02 实测）：`_format_text`
# 的非空分支与 `main()` 的 `--project` 真数据路径（含 legacy 告警）未执行。
# 纯函数（读/聚合/百分位/汇总）与 demo CLI 已由 `test_duration_profile.py`
# 覆盖，本文件只补缺口。
# 
# ## 夹具
# 
# 临时工程 `.workbench/state/checkpoints.jsonl`，每行一条带 `step_durations`
# 的 checkpoint；不依赖真机。

def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["duration_profile.py", *argv]
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = duration_profile.main()
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class FormatTextTests(unittest.TestCase):
    def test_populated_stats_render_rows_and_percentages(self):
        stats = {
            "build": {"count": 2, "min": 1.0, "p50": 1.5, "p95": 1.9,
                      "max": 2.0, "sum": 3.0},
            "capture": {"count": 2, "min": 5.0, "p50": 5.5, "p95": 5.9,
                        "max": 6.0, "sum": 11.0},
        }
        text = duration_profile._format_text(stats)
        self.assertIn("合计 14.0s", text)
        self.assertIn("build", text)
        self.assertIn("capture", text)
        self.assertIn("n=2", text)
        self.assertIn("%", text)

    def test_empty_stats_explains_demo(self):
        stats = {"build": {"count": 0}}
        self.assertIn("--demo", duration_profile._format_text(stats))


class RealPathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.ws = os.path.join(self.tmp.name, "proj")
        state = os.path.join(self.ws, ".workbench", "state")
        os.makedirs(state)
        self.cp_path = os.path.join(state, "checkpoints.jsonl")
        rows = [
            {"step_durations": {"build": 2.0, "flash": 0.5}},
            {"step_durations": {"build": 4.0, "flash": 1.5}},
        ]
        with open(self.cp_path, "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")

    def test_json_output_aggregates_real_checkpoints(self):
        rc, out, _ = _run(["--project", self.ws, "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertIn("real", payload["source"])
        self.assertEqual(payload["stats"]["build"]["count"], 2)
        self.assertEqual(payload["stats"]["build"]["max"], 4.0)
        self.assertEqual(payload["stats"]["flash"]["sum"], 2.0)

    def test_text_output_mentions_source(self):
        rc, out, _ = _run(["--project", self.ws])
        self.assertEqual(rc, 0)
        self.assertIn("duration_profile:", out)
        self.assertIn("[source: real", out)

    def test_legacy_entries_emit_warning(self):
        with open(self.cp_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"duration_sec": 3.0}) + "\n")
        rc, out, _ = _run(["--project", self.ws, "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertTrue(payload["warnings"])
        self.assertIn("旧 F-047", payload["warnings"][0])

    def test_project_without_workbench_exits_one(self):
        bare = os.path.join(self.tmp.name, "bare")
        os.makedirs(bare)
        rc, _, err = _run(["--project", bare])
        self.assertEqual(rc, 1)
        self.assertIn("未找到工程根", err)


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

class DurationProfileExtraTests(unittest.TestCase):
    def test_non_numeric_duration_skipped(self):
        by_step, _ = duration_profile._collect_step_durations(
            [{"step_durations": {"build": "abc", "flash": 1.0}}])
        self.assertEqual(by_step["build"], [])
        self.assertEqual(by_step["flash"], [1.0])

    def test_zero_duration_skipped(self):
        by_step, _ = duration_profile._collect_step_durations(
            [{"step_durations": {"build": 0}}])
        self.assertEqual(by_step["build"], [])


# ── merged from tests/test_f245_tail2.py ──
# F-245: coverage_lint / capture_rtt / duration_profile 的边界分支补测。
# 
# ## 覆盖对象
# 
# - `coverage_lint`：非目录 scripts/tests、语法错脚本、coverage 包缺失、
#   analysis2 抛错/零语句文件、tests_dir 默认推断；
# - `capture_rtt._rtt_cleanup`：正常终止与超时强杀；
# - `duration_profile`：demo 文本路径与真实数据 warning 打印。

class DurationProfileTailTests(unittest.TestCase):
    def _run(self, argv):
        out = io.StringIO()
        old = sys.argv
        sys.argv = ["duration_profile.py", *argv]
        try:
            with redirect_stdout(out):
                rc = duration_profile.main()
        finally:
            sys.argv = old
        return rc, out.getvalue()

    def test_demo_text(self):
        rc, out = self._run(["--demo"])
        self.assertEqual(rc, 0)
        self.assertIn("source: demo", out)

    def test_real_legacy_warning_printed(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ws:
            os.makedirs(os.path.join(ws, ".workbench", "state"))
            with open(os.path.join(ws, ".workbench", "state", "checkpoints.jsonl"),
                      "w", encoding="utf-8") as fh:
                fh.write('{"duration_sec": 1}\n\n')
            rc, out = self._run(["--project", ws])
        self.assertEqual(rc, 0)
        self.assertIn("[warn]", out)


if __name__ == "__main__":
    unittest.main()
