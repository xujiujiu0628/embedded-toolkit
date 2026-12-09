"""feedback_db 跨平台文件锁 + 原子替换的补充钉 (fix/feedback-db-atomic-lock)。

背景: ``feedback_db`` 的读改写已走 ``wb_common.file_lock`` + ``atomic_write_json``
(F-270), 但两处缺口缺机检:

1. ``atomic_write_json`` 的 ``os.replace`` 在 Windows 下可能因目标文件被短暂
   占用 (杀软扫描 / 读者未及时关句柄) 抛 ``PermissionError`` —— 旧实现既不
   重试, 失败时也**不清理** tmp (``os.replace`` 在 try 之外)。本票改为有界
   重试 + 失败清理, 原文件不受损。
2. 跨平台锁分支 (POSIX ``fcntl.flock`` / Windows ``msvcrt.locking``) 在单一
   平台上只跑到本机分支; 另一平台分支用替身注入验证, 保证双平台语义都被钉住。

钉法: 纯文件/纯内存, 不触硬件; 并发例起真子进程 (跨进程 OS 级锁的适用范围)。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import wb_common  # noqa: E402
from wb_common import atomic_write_json, file_lock  # noqa: E402


def _tmp_leftovers(td):
    return [n for n in os.listdir(td) if ".tmp" in n]


class _AttrSwap:
    """临时替换模块属性 (含"属性原本不存在"的情形), 退出时精确还原。

    刻意用直接赋值而非 mock.patch.object: 本仓 test_stub_ratchet 对 B 式
    全局打桩做棘轮, 直接赋值是既定合规形态。"""

    def __init__(self, obj, name, value):
        self._obj = obj
        self._name = name
        self._value = value
        self._had = hasattr(obj, name)
        self._old = getattr(obj, name, None)

    def __enter__(self):
        setattr(self._obj, self._name, self._value)
        return self

    def __exit__(self, *exc):
        if self._had:
            setattr(self._obj, self._name, self._old)
        else:
            try:
                delattr(self._obj, self._name)
            except AttributeError:
                pass
        return False


class AtomicWriteTests(unittest.TestCase):
    def test_success_writes_content_and_leaves_no_tmp(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "a.json")
            atomic_write_json(p, {"k": 1, "中文": "值"})
            with open(p, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"k": 1, "中文": "值"})
            self.assertEqual(_tmp_leftovers(td), [], "成功路径不得残留 .tmp")

    def test_dump_error_keeps_original_and_cleans_tmp(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "a.json")
            atomic_write_json(p, {"orig": 1})
            with open(p, "rb") as f:
                before = f.read()
            # set 不可 JSON 序列化 → json.dump 中途抛 TypeError
            with self.assertRaises(TypeError):
                atomic_write_json(p, {"bad": {1, 2}})
            with open(p, "rb") as f:
                self.assertEqual(f.read(), before, "序列化失败不得损坏原文件")
            self.assertEqual(_tmp_leftovers(td), [], "失败路径必须清理 .tmp")

    def test_replace_retries_transient_permission_error(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "a.json")
            atomic_write_json(p, {"v": 1})
            real_replace = wb_common.os.replace
            calls = []

            def flaky(src, dst):
                calls.append(1)
                if len(calls) <= 2:
                    raise PermissionError(13, "sharing violation")
                return real_replace(src, dst)

            try:
                with _AttrSwap(wb_common.os, "replace", flaky):
                    atomic_write_json(p, {"v": 2})
            finally:
                pass
            self.assertEqual(len(calls), 3, "瞬时占用应重试后成功")
            with open(p, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"v": 2})
            self.assertEqual(_tmp_leftovers(td), [])

    def test_replace_permanent_failure_raises_keeps_original_cleans_tmp(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "a.json")
            atomic_write_json(p, {"v": 2})
            with open(p, "rb") as f:
                before = f.read()
            calls = []

            def always_fail(src, dst):
                calls.append(1)
                raise PermissionError(13, "sharing violation")

            with _AttrSwap(wb_common.os, "replace", always_fail):
                with self.assertRaises(PermissionError):
                    atomic_write_json(p, {"v": 3})
            self.assertEqual(len(calls), wb_common.ATOMIC_REPLACE_RETRIES,
                             "最终失败前应耗尽有界重试")
            with open(p, "rb") as f:
                self.assertEqual(f.read(), before, "replace 失败不得损坏原文件")
            self.assertEqual(_tmp_leftovers(td), [],
                             "replace 失败后必须清理 .tmp (旧实现漏清理)")

    def test_non_permission_error_is_not_retried(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "a.json")
            calls = []

            def not_found(src, dst):
                calls.append(1)
                raise FileNotFoundError(2, "no such dir")

            with _AttrSwap(wb_common.os, "replace", not_found):
                with self.assertRaises(FileNotFoundError):
                    atomic_write_json(p, {"v": 1})
            self.assertEqual(len(calls), 1, "非 PermissionError 不应重试")


class LockBranchTests(unittest.TestCase):
    """跨平台锁分支: 本机只跑一支, 另一支用替身注入验证。"""

    def test_posix_flock_branch(self):
        rec = []

        class FakeFcntl:
            LOCK_EX = 2
            LOCK_NB = 4
            LOCK_UN = 8

            @staticmethod
            def flock(fd, op):
                rec.append((fd, op))

        with _AttrSwap(wb_common.os, "name", "posix"), \
                _AttrSwap(wb_common, "_HAVE_FCNTL", True), \
                _AttrSwap(wb_common, "_fcntl", FakeFcntl):
            wb_common._lock_fd(7, blocking=True)
            wb_common._lock_fd(7, blocking=False)
        self.assertEqual(rec, [(7, FakeFcntl.LOCK_EX),
                               (7, FakeFcntl.LOCK_EX | FakeFcntl.LOCK_NB)])

    def test_windows_msvcrt_branch(self):
        rec = []

        class FakeMsvcrt:
            LK_LOCK = 1
            LK_NBLCK = 2
            LK_UNLCK = 4

            @staticmethod
            def locking(fd, mode, nbytes):
                rec.append((fd, mode, nbytes))

        with _AttrSwap(wb_common.os, "name", "nt"), \
                _AttrSwap(wb_common, "_msvcrt", FakeMsvcrt):
            wb_common._lock_fd(9, blocking=True)
            wb_common._lock_fd(9, blocking=False)
        self.assertEqual(rec, [(9, FakeMsvcrt.LK_LOCK, 1),
                               (9, FakeMsvcrt.LK_NBLCK, 1)])

    def test_release_unlocks_and_closes_windows(self):
        rec = []
        closed = []

        class FakeMsvcrt:
            LK_UNLCK = 4

            @staticmethod
            def locking(fd, mode, nbytes):
                rec.append((fd, mode))

        fake_fh = SimpleNamespace(fileno=lambda: 11,
                                  close=lambda: closed.append(True))
        fl = file_lock(os.path.join(tempfile.gettempdir(), "x.json"))
        fl._fh = fake_fh
        with _AttrSwap(wb_common.os, "name", "nt"), \
                _AttrSwap(wb_common, "_msvcrt", FakeMsvcrt):
            fl.__exit__(None, None, None)
        self.assertEqual(rec, [(11, FakeMsvcrt.LK_UNLCK)])
        self.assertTrue(closed, "释放后必须关闭句柄 (防句柄泄漏)")

    def test_release_unlocks_and_closes_posix(self):
        rec = []
        closed = []

        class FakeFcntl:
            LOCK_UN = 8

            @staticmethod
            def flock(fd, op):
                rec.append((fd, op))

        fake_fh = SimpleNamespace(fileno=lambda: 12,
                                  close=lambda: closed.append(True))
        fl = file_lock(os.path.join(tempfile.gettempdir(), "y.json"))
        fl._fh = fake_fh
        with _AttrSwap(wb_common.os, "name", "posix"), \
                _AttrSwap(wb_common, "_HAVE_FCNTL", True), \
                _AttrSwap(wb_common, "_fcntl", FakeFcntl):
            fl.__exit__(None, None, None)
        self.assertEqual(rec, [(12, FakeFcntl.LOCK_UN)])
        self.assertTrue(closed, "释放后必须关闭句柄 (防句柄泄漏)")

    def test_acquire_failure_closes_handle_and_allows_retry(self):
        """加锁失败不得漏句柄/留僵死态: 失败后真实锁仍可获取。"""
        with tempfile.TemporaryDirectory() as td:
            target = os.path.join(td, "z.json")

            def boom(fd, blocking):
                raise OSError("lock failed")

            with _AttrSwap(wb_common, "_lock_fd", boom):
                with self.assertRaises(OSError):
                    file_lock(target, blocking=False).__enter__()
            # 替身撤下后真实锁可再获取 = 失败的 __enter__ 已关闭句柄
            with file_lock(target):
                pass


class FeedbackDbConcurrencyTests(unittest.TestCase):
    """feedback_db 端到端: N 个真进程并发 log_event, 不许丢事件。"""

    def test_concurrent_log_event_does_not_lose_events(self):
        ws = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(ws, ".workbench"))
            with open(os.path.join(ws, ".workbench", "config.json"),
                      "w", encoding="utf-8") as f:
                json.dump({"builder": "gcc"}, f)
            script = os.path.join(ROOT, "scripts", "feedback_db.py")
            event = json.dumps({"pipeline": "build_fix", "error_code": "E-CC",
                                "outcome": "fixed", "rounds": 1})
            n = 5
            procs = [subprocess.Popen(
                [sys.executable, script, "--log", event],
                cwd=ws, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                for _ in range(n)]
            for p in procs:
                _out, err = p.communicate(timeout=120)
                self.assertEqual(p.returncode, 0,
                                 f"log_event 失败: {err.decode(errors='replace')[-400:]}")

            fb = os.path.join(ws, ".workbench", "feedback")
            with open(os.path.join(fb, "feedback_db.json"), encoding="utf-8") as f:
                db = json.load(f)
            self.assertEqual(db["total_events"], n,
                             f"丢更新: total_events={db['total_events']} != {n}")
            self.assertEqual(len(db["events"]), n)
            ids = [e["id"] for e in db["events"]]
            self.assertEqual(len(set(ids)), n, "事件 ID 不得重复 (同秒查重失效)")
            files = [x for x in os.listdir(os.path.join(fb, "events"))
                     if x.endswith(".json")]
            self.assertEqual(len(files), n, "事件文件数应与索引一致 (无悬空/覆盖)")
            for eid in ids:
                self.assertTrue(
                    os.path.exists(os.path.join(fb, "events", f"{eid}.json")),
                    f"索引指向的事件文件缺失: {eid}")
        finally:
            import shutil
            shutil.rmtree(ws, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
