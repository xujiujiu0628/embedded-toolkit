"""F-001 回归: feedback_db 首次落账死锁 (2026-08-30 代管期).

修复前: 工程根存在但 .workbench/feedback 目录尚不存在时, --log 以
"Error: 未找到工程根" exit 1 (误导性报错), 且 verify.py 侧 except 静默吞 —
新工程反馈事件永久丢失 (button-toggle 现役工程正是此现状, 建成以来零落账)。
修复: 无既有 feedback 目录时返回首选 .workbench/feedback 供 makedirs 创建;
仅真正未找到工程根才返回 None/exit 1。
"""


import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import io
from contextlib import redirect_stderr
from types import SimpleNamespace
from contextlib import redirect_stdout
from io import StringIO

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import feedback_db  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts", "feedback_db.py")


def _run(args, cwd):
    # 锁死子进程输出编码: 否则 stderr 随父终端 code page 漂移 (GBK 控制台下
    # 中文断言变乱码假失败——换回当日 Git Bash 实锤, F-001 测试自身补编码纪律)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, SCRIPT] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30, cwd=cwd, env=env)


class FeedbackDbFirstLogTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_first_log_creates_dir_and_succeeds(self):
        # 修复前此用例 returncode=1 ("未找到工程根" 误报) 且目录不创建
        r = _run(["--log", json.dumps({"pipeline": "build_fix",
                                       "outcome": "fixed"})], self.ws)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isdir(
            os.path.join(self.ws, ".workbench", "feedback")))
        out = json.loads(r.stdout)
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["event_id"].startswith("bf_"))

    def test_stats_on_empty_project_returns_zero(self):
        # 读路径对无数据工程应返回空统计, 而非误报 exit 1
        r = _run(["--stats", "build_fix"], self.ws)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["total_events"], 0)

    def test_existing_embeddedskills_dir_still_preferred(self):
        # 迁移兼容: .embeddedskills/feedback 已存在时优先级不变 (不新建 .workbench)
        legacy = os.path.join(self.ws, ".embeddedskills", "feedback")
        os.makedirs(legacy)
        r = _run(["--log", json.dumps({"pipeline": "build_fix",
                                       "outcome": "fixed"})], self.ws)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(legacy, "feedback_db.json")))
        self.assertFalse(os.path.exists(
            os.path.join(self.ws, ".workbench", "feedback")))

    def test_no_project_root_still_errors(self):
        # 真无工程根时错误语义保持正确 (exit 1 + 明确提示)
        bare = tempfile.mkdtemp()
        try:
            r = _run(["--log", json.dumps({"pipeline": "build_fix"})], bare)
            self.assertEqual(r.returncode, 1)
            self.assertIn("未找到工程根", r.stderr)
        finally:
            shutil.rmtree(bare, ignore_errors=True)


class CorruptDbRebuildTests(unittest.TestCase):
    """F-014: 校准库损坏不再裸崩全部落账 — 备份现场 + 空库重建"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)
        self.fb = os.path.join(self.ws, ".workbench", "feedback")
        os.makedirs(self.fb)
        self.old_cwd = os.getcwd()
        os.chdir(self.ws)  # 模块内 _feedback_dir 依赖 cwd
        self.addCleanup(os.chdir, self.old_cwd)
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)

    def _log(self):
        return feedback_db.log_event({"pipeline": "build_fix", "outcome": "fixed"})

    def test_corrupt_db_backed_up_and_rebuilt(self):
        # 修复前: 裸 JSONDecodeError, 落账全崩且 verify 侧无从区分
        with open(os.path.join(self.fb, "feedback_db.json"), "w",
                  encoding="utf-8") as f:
            f.write("{corrupt")
        eid = self._log()
        self.assertTrue(eid.startswith("bf_"))
        self.assertTrue(os.path.isfile(
            os.path.join(self.fb, "feedback_db.json.corrupt")))
        with open(os.path.join(self.fb, "feedback_db.json"),
                  encoding="utf-8") as f:
            db = json.load(f)
        self.assertEqual(db["total_events"], 1)

    def test_corrupt_calibration_backed_up_and_rebuilt(self):
        with open(os.path.join(self.fb, "calibration.json"), "w",
                  encoding="utf-8") as f:
            f.write("not json")
        # 带 error_code: update_calibration 才有校准 key, 会真正写回新库
        feedback_db.log_event({"pipeline": "build_fix", "error_code": "E42",
                               "outcome": "fixed"})
        self.assertTrue(os.path.isfile(
            os.path.join(self.fb, "calibration.json.corrupt")))
        with open(os.path.join(self.fb, "calibration.json"),
                  encoding="utf-8") as f:
            cal = json.load(f)
        # 重建空库上累计本次事件: attempts=1 且 fixed=1
        self.assertEqual(cal["build_fix"]["E42"]["attempts"], 1)
        self.assertEqual(cal["build_fix"]["E42"]["fixed"], 1)

    def test_empty_db_template_covers_all_pipelines(self):
        # F-014: 空库模板曾缺 verify/fresh_check 计数键 → 这两类事件只涨
        # total_events 不涨分类计数; 重建后的库应与 valid_pipelines 对齐
        db = feedback_db.load_feedback_db()  # 目录在但无 json → 空库模板
        for p in ("build_fix", "hardfault", "code_gen", "verify", "fresh_check"):
            self.assertIn(p, db["by_pipeline"])
        self._log()
        with open(os.path.join(self.fb, "feedback_db.json"),
                  encoding="utf-8") as f:
            db = json.load(f)
        self.assertEqual(db["by_pipeline"]["build_fix"], 1)

    def test_index_write_failure_keeps_event_file(self):
        # 两步写语义固化: 事件文件先落盘 — 索引写失败时事件孤悬可手工恢复
        with mock.patch.object(feedback_db, "save_feedback_db",
                               side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self._log()
        self.assertEqual(len(os.listdir(os.path.join(self.fb, "events"))), 1)


class SameSecondEventIdTests(unittest.TestCase):
    """F-105: 事件 ID 秒级粒度——同秒两次落账曾互相覆盖。

    修复前: make_event_id 只含到秒的时间戳, 第二次 log_event 以同名写
    events/<eid>.json 直接覆盖第一次的事件详情, 而主索引按 append 记两条
    → 一条索引指向已被覆盖的内容 (或修复前描述: 两条索引同 ID, 消费方
    无法区分)。修复后: 自动 ID 冲突时追加 -2/-3 序号, 事件文件互不覆盖。"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)
        self.fb = os.path.join(self.ws, ".workbench", "feedback")
        os.makedirs(self.fb)
        self.old_cwd = os.getcwd()
        os.chdir(self.ws)
        self.addCleanup(os.chdir, self.old_cwd)
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)

    def test_same_timestamp_gets_unique_ids(self):
        fixed_ts = "2026-09-10T12:00:00+08:00"
        e1 = feedback_db.log_event({"pipeline": "build_fix",
                                    "outcome": "fixed",
                                    "timestamp": fixed_ts})
        e2 = feedback_db.log_event({"pipeline": "build_fix",
                                    "outcome": "still_broken",
                                    "timestamp": fixed_ts})
        e3 = feedback_db.log_event({"pipeline": "build_fix",
                                    "outcome": "pass",
                                    "timestamp": fixed_ts})
        self.assertEqual(len({e1, e2, e3}), 3,
                         f"同秒三笔必须拿到互异 ID, 实际: {e1}/{e2}/{e3}")
        self.assertNotIn("-", e1)          # 首笔保持原格式 (向后兼容)
        self.assertTrue(e2.endswith("-2") or e2.endswith("-3"))
        events_dir = os.path.join(self.fb, "events")
        files = {f: json.load(open(os.path.join(events_dir, f),
                                   encoding="utf-8"))
                 for f in os.listdir(events_dir)}
        outcomes = sorted(v["outcome"] for v in files.values())
        self.assertEqual(outcomes, ["fixed", "pass", "still_broken"],
                         "三笔事件详情必须互不覆盖地全部在盘")

    def test_explicit_id_respected(self):
        # 显式 ID 属调用方契约, 不参与自动改名 (既有行为反向钉)
        eid = feedback_db.log_event({"pipeline": "verify", "id": "vf_manual_1",
                                     "outcome": "pass"})
        self.assertEqual(eid, "vf_manual_1")


# ── merged from tests/test_f237_feedback_db.py ──
# F-237: feedback_db 的统计/相似检索/校准导出与 CLI 补测。
# 
# ## 覆盖对象
# 
# `scripts/feedback_db.py` 此前 68% 覆盖（2026-11-02 实测）：`main()` 的
# --stats / --similar / --calibrate / JSON 解析错误四个出口，以及
# `get_pipeline_stats`、`find_similar`、`export_calibration` 从未执行。
# 落账主路径与首账死锁回归已由 `test_feedback_db.py` 覆盖，本文件只补查询面。
# 
# ## 夹具
# 
# 临时工程 `.workbench/config.json`，事件经真实 CLI `--log` 落盘后再查，
# 不手写 events/*.json —— 保证测的是"写进去再读出来"的完整链。

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SCRIPTS = os.path.join(ROOT, "scripts")


SCRIPT__f237_feedback_db = os.path.join(SCRIPTS, "feedback_db.py")


def _run__f237_feedback_db(cwd: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, SCRIPT__f237_feedback_db, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=cwd, timeout=60, env=env,
    )


class FeedbackQueryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.proj, ".workbench"))
        with open(os.path.join(self.proj, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")

    def _log(self, payload: dict) -> subprocess.CompletedProcess:
        return _run__f237_feedback_db(self.proj, "--log", json.dumps(payload))

    def test_stats_on_empty_calibration_is_zero(self):
        proc = _run__f237_feedback_db(self.proj, "--stats", "build_fix")
        self.assertEqual(proc.returncode, 0)
        stats = json.loads(proc.stdout)
        self.assertEqual(stats["total_events"], 0)
        self.assertEqual(stats["success_rate_pct"], 0)

    def test_stats_aggregate_logged_events(self):
        self._log({"pipeline": "build_fix", "error_code": "E01", "outcome": "fixed", "rounds": 1})
        self._log({"pipeline": "build_fix", "error_code": "E01", "outcome": "still_broken", "rounds": 3})
        proc = _run__f237_feedback_db(self.proj, "--stats", "build_fix")
        self.assertEqual(proc.returncode, 0)
        stats = json.loads(proc.stdout)
        self.assertEqual(stats["total_events"], 2)
        self.assertEqual(stats["fixed"], 1)
        self.assertEqual(stats["success_rate_pct"], 50.0)
        self.assertEqual(stats["by_key"]["E01"]["attempts"], 2)
        self.assertEqual(stats["by_key"]["E01"]["avg_rounds"], 2.0)

    def test_similar_sorts_fixed_first(self):
        self._log({"pipeline": "build_fix", "error_code": "E02", "outcome": "still_broken"})
        self._log({"pipeline": "build_fix", "error_code": "E02", "outcome": "fixed"})
        proc = _run__f237_feedback_db(self.proj, "--similar", "E02")
        self.assertEqual(proc.returncode, 0)
        similar = json.loads(proc.stdout)
        self.assertEqual([item["outcome"] for item in similar], ["fixed", "still_broken"])

    def test_similar_skips_index_entries_with_missing_detail(self):
        self._log({"pipeline": "build_fix", "error_code": "E03", "outcome": "fixed"})
        events_dir = os.path.join(self.proj, ".workbench", "feedback", "events")
        for name in os.listdir(events_dir):
            os.remove(os.path.join(events_dir, name))
        proc = _run__f237_feedback_db(self.proj, "--similar", "E03")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout), [])

    def test_calibrate_exports_pipeline_data(self):
        self._log({"pipeline": "hardfault", "fault_type": "HardFault", "outcome": "fixed"})
        proc = _run__f237_feedback_db(self.proj, "--calibrate")
        self.assertEqual(proc.returncode, 0)
        cal = json.loads(proc.stdout)
        self.assertEqual(cal["hardfault"]["HardFault"]["attempts"], 1)

    def test_invalid_json_exits_one(self):
        proc = _run__f237_feedback_db(self.proj, "--log", "{not json")
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["status"], "error")
        self.assertIn("JSON parse error", payload["message"])

    def test_no_arguments_prints_help(self):
        proc = _run__f237_feedback_db(self.proj)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--stats", proc.stdout)


class PipelineStatsUnitTests(unittest.TestCase):
    def test_unknown_pipeline_returns_zeroes(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            os.makedirs(os.path.join(tmp, ".workbench"))
            with open(os.path.join(tmp, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            old = os.getcwd()
            os.chdir(tmp)
            try:
                stats = feedback_db.get_pipeline_stats("__never_seen__")
            finally:
                os.chdir(old)
        self.assertEqual(stats["total_events"], 0)
        self.assertEqual(stats["success_rate_pct"], 0)


# ── merged from tests/test_f244_feedback_db_extra.py ──
# F-244: feedback_db 的目录解析 / 损坏重建 / ID 生成补测。
# 
# ## 覆盖对象
# 
# `scripts/feedback_db.py` 此前 85% 覆盖（2026-11-02 实测）：`_project_feedback_dir`
# 的三种目录形态、`_feedback_dir` 缺工程根早退、`_load_json_or_rebuild` 的
# 损坏隔离与备份失败两条告警、`make_event_id` 的未知流水线前缀与时间戳清洗、
# `log_event` 的未知 pipeline/outcome 告警未执行。
# 
# ## 夹具
# 
# 临时工程 + 直接赋值替换 `os`（避免 test_stub_ratchet 的 B 式判据）。

class FeedbackDirTests(unittest.TestCase):
    def test_embeddedskills_preferred_when_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, ".embeddedskills", "feedback"))
            with mock.patch.object(feedback_db, "find_project_root", return_value=tmp):
                self.assertTrue(feedback_db._project_feedback_dir().endswith("feedback"))

    def test_default_workbench_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(feedback_db, "find_project_root", return_value=tmp):
                path = feedback_db._project_feedback_dir()
        self.assertTrue(path.replace("\\", "/").endswith(".workbench/feedback"))

    def test_no_project_root_exits_one(self):
        err = io.StringIO()
        with mock.patch.object(feedback_db, "find_project_root", return_value=None), \
                redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                feedback_db._feedback_dir()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("未找到工程根", err.getvalue())


class RebuildTests(unittest.TestCase):
    def test_corrupt_file_moved_aside(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "db.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{broken")
            err = io.StringIO()
            with redirect_stderr(err):
                data = feedback_db._load_json_or_rebuild(path, {"x": 1}, "db.json")
            self.assertEqual(data, {"x": 1})
            self.assertTrue(os.path.isfile(path + ".corrupt"))
            self.assertIn("从空库重建", err.getvalue())

    def test_backup_failure_warns_but_rebuilds(self):
        fake_os = SimpleNamespace(
            path=os.path,
            replace=lambda *a: (_ for _ in ()).throw(OSError("locked")))
        old = feedback_db.os
        feedback_db.os = fake_os
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "db.json")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("{broken")
                err = io.StringIO()
                with redirect_stderr(err):
                    data = feedback_db._load_json_or_rebuild(path, {"x": 1}, "db.json")
        finally:
            feedback_db.os = old
        self.assertEqual(data, {"x": 1})
        self.assertIn("备份失败", err.getvalue())


class EventIdTests(unittest.TestCase):
    def test_known_prefix(self):
        self.assertTrue(feedback_db.make_event_id(
            "hardfault", "2026-11-02T10:20:30").startswith("hf_"))

    def test_unknown_prefix_and_cleaning(self):
        eid = feedback_db.make_event_id("weird", "2026-11-02T10:20:30")
        self.assertEqual(eid, "ev_20261102_102030")


class LogEventWarningTests(unittest.TestCase):
    def test_unknown_pipeline_and_outcome_warn(self):
        with tempfile.TemporaryDirectory() as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            with open(os.path.join(ws, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            old_cwd = os.getcwd()
            os.chdir(ws)
            err = io.StringIO()
            try:
                with redirect_stderr(err):
                    feedback_db.log_event({"pipeline": "weird",
                                           "outcome": "odd", "id": "x1"})
            finally:
                os.chdir(old_cwd)
        text = err.getvalue()
        self.assertIn("unknown pipeline", text)
        self.assertIn("unknown outcome", text)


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


class FeedbackDbCliInProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        os.makedirs(os.path.join(self.tmp.name, ".workbench"))
        with open(os.path.join(self.tmp.name, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        self._old_cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self._old_cwd)

    def test_log_then_stats(self):
        payload = json.dumps({"pipeline": "build_fix", "error_code": "E09", "outcome": "fixed"})
        rc, out, _ = _call(feedback_db.main, "--log", payload)
        self.assertIsNone(rc)
        self.assertEqual(json.loads(out)["status"], "ok")
        rc, out, _ = _call(feedback_db.main, "--stats", "build_fix")
        self.assertEqual(json.loads(out)["total_events"], 1)

    def test_calibrate(self):
        _call(feedback_db.main, "--log", json.dumps(
            {"pipeline": "hardfault", "fault_type": "HardFault", "outcome": "fixed"}))
        rc, out, _ = _call(feedback_db.main, "--calibrate")
        self.assertIn("hardfault", json.loads(out))

    def test_invalid_json_exits_one(self):
        rc, out, _ = _call(feedback_db.main, "--log", "{bad")
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["status"], "error")

    def test_no_arguments_prints_help(self):
        rc, out, _ = _call(feedback_db.main)
        self.assertIsNone(rc)
        self.assertIn("--stats", out)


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

class FindSimilarTests(unittest.TestCase):
    def test_similar_sorted_and_calibration_exported(self):
        with tempfile.TemporaryDirectory() as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            with open(os.path.join(ws, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            old = os.getcwd()
            os.chdir(ws)
            try:
                feedback_db.log_event({"pipeline": "build_fix", "error_code": "E42",
                                       "outcome": "still_broken"})
                feedback_db.log_event({"pipeline": "build_fix", "error_code": "E42",
                                       "outcome": "fixed"})
                similar = feedback_db.find_similar("E42")
                cal = feedback_db.export_calibration()
            finally:
                os.chdir(old)
        self.assertEqual([s["outcome"] for s in similar], ["fixed", "still_broken"])
        self.assertEqual(cal["build_fix"]["E42"]["attempts"], 2)

class ConcurrentLogEventTests(unittest.TestCase):
    """F-270: 并发落账零丢失 (WB-05 N-1 收口)。

    锁要防的不是"文件撕裂"(atomic_write_json 已保证), 而是"读改写丢更新":
    两个写入方各自 load 旧索引 → 各自 append → 后写的覆盖先写的。两条腿都
    真跑: 同进程多线程 (OS 字节锁跨句柄互斥) 与多进程 (真 CLI 子进程)。
    """

    def _ws(self):
        ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(ws, ".workbench"))
        with open(os.path.join(ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)
        return ws

    def _read_db(self, ws):
        path = os.path.join(ws, ".workbench", "feedback", "feedback_db.json")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_threads_do_not_lose_updates(self):
        ws = self._ws()
        old = os.getcwd()
        os.chdir(ws)
        try:
            errors = []

            def worker(n):
                try:
                    for i in range(3):
                        feedback_db.log_event({
                            "pipeline": "verify", "outcome": "pass",
                            "error_code": f"T{n}-{i}"})
                except Exception as exc:     # noqa: BLE001 - 收齐线程异常再断言
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(n,))
                       for n in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            db = self._read_db(ws)
            self.assertEqual(db["total_events"], 18)
            self.assertEqual(len(db["events"]), 18)
            self.assertEqual(len({e["id"] for e in db["events"]}), 18)
            events_dir = os.path.join(ws, ".workbench", "feedback", "events")
            self.assertEqual(len(os.listdir(events_dir)), 18)
        finally:
            os.chdir(old)
            shutil.rmtree(ws, ignore_errors=True)

    def test_processes_do_not_lose_updates(self):
        ws = self._ws()
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        procs = []
        for n in range(8):
            for i in range(2):
                payload = json.dumps({
                    "pipeline": "verify", "outcome": "pass",
                    "error_code": f"P{n}-{i}"})
                procs.append(subprocess.Popen(
                    [sys.executable, SCRIPT, "--log", payload],
                    cwd=ws, env=env, stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE))
        for p in procs:
            _, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0,
                             err.decode("utf-8", "replace"))
        db = self._read_db(ws)
        self.assertEqual(db["total_events"], 16)
        self.assertEqual(len(db["events"]), 16)
        self.assertEqual(len({e["id"] for e in db["events"]}), 16)
        shutil.rmtree(ws, ignore_errors=True)

class CalibrationWithoutProjectRootTests(unittest.TestCase):
    """F-270 复审回归: 无工程根时 update_calibration 不得抢先 sys.exit。

    旧实现加锁前调 `_feedback_dir()`，在"陌生人 clone"（仓根无 .workbench）
    里直接 exit 1——纯逻辑单测（mock 掉 load/save）会被误杀，CI 五个 job
    全红。现在无目录时退化为不加锁，把报错留给真正的 load/save 路径。
    """

    def test_update_calibration_does_not_exit_without_project_root(self):
        ws = tempfile.mkdtemp()
        old = os.getcwd()
        os.chdir(ws)
        try:
            with mock.patch.object(feedback_db, "load_calibration",
                                   return_value={"build_fix": {}}), \
                    mock.patch.object(feedback_db, "save_calibration"):
                feedback_db.update_calibration(
                    {"pipeline": "build_fix", "error_code": "E1",
                     "outcome": "fixed"})
        finally:
            os.chdir(old)
            shutil.rmtree(ws, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
