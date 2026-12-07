r"""H-2 回归: 预检/门禁早退必须走 _output 唯一出口（--json / --junit-xml / 退出码）。

旧实现这些路径直接 print(stderr)+sys.exit：`--json` 下 stdout 零字节、JUnit
不落盘、MCP run_verify 拿到 result=None。修法：抛 PreflightError（SystemExit
子类），main() 先捕获并走 _output。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERIFY = os.path.join(ROOT, "scripts", "verify.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import verify  # noqa: E402


def _run(project, *extra, cwd=None):
    return subprocess.run(
        [sys.executable, VERIFY, "--project", project, *extra],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=120, cwd=cwd)


class PreflightEnvelopeEndToEnd(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.xml = os.path.join(self.ws, "j.xml")

    def _expect_preflight(self, r, rc):
        self.assertEqual(r.returncode, rc, r.stderr)
        payload = json.loads(r.stdout)          # 必须是合法 JSON, 不能零字节
        self.assertEqual(payload.get("status"), "preflight_failed")
        self.assertTrue(payload.get("error"))
        self.assertIn("evidence", payload)
        self.assertTrue(os.path.isfile(self.xml), "JUnit 未落盘")

    def test_invalid_config(self):
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            f.write("{ bad json")
        r = _run(self.ws, "--json", "--junit-xml", self.xml)
        self._expect_preflight(r, 1)

    def test_legacy_no_assertions(self):
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc"}, f)
        r = _run(self.ws, "--json", "--junit-xml", self.xml)
        self._expect_preflight(r, 1)
        self.assertIn("legacy", json.loads(r.stdout)["error"])

    def test_toolkit_min_version_too_high(self):
        os.makedirs(os.path.join(self.ws, ".workbench"))
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc", "toolkit_min_version": "99.0",
                       "verify": {"expect": ["x"]}}, f)
        r = _run(self.ws, "--json", "--junit-xml", self.xml)
        self._expect_preflight(r, 1)

    def test_no_project_root(self):
        # 无 --project, cwd 无 .workbench/config.json -> 未找到工程根
        r = subprocess.run([sys.executable, VERIFY, "--json",
                            "--junit-xml", self.xml],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120,
                           cwd=tempfile.mkdtemp())
        self._expect_preflight(r, 1)


class PreflightEnvelopeUnit(unittest.TestCase):
    """退出码 2 的门禁路径（设备锁/HIL）用单测直接驱动内部函数。"""

    def setUp(self):
        self._old_ws = verify.WORKSPACE
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)
        verify.WORKSPACE = self.ws

    def tearDown(self):
        verify.WORKSPACE = self._old_ws

    def _args(self):
        return SimpleNamespace(json=True, lease_wait=0.0, no_flash=False,
                               task_origin="manual", require_schedule_origin=False)

    def test_lease_busy_is_preflight_exit2(self):
        with mock.patch.object(verify.hw_lease, "acquire",
                               return_value={"ok": False, "error": "busy"}):
            with self.assertRaises(verify.PreflightError) as cm:
                verify._run_flash_step(self._args(), {}, {}, "x.hex", False, 0, 1)
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(cm.exception.status, "resource_busy")

    def test_hil_deny_is_preflight_exit2(self):
        with mock.patch.object(verify.hw_lease, "acquire",
                               return_value={"ok": True, "lease": object()}), \
                mock.patch.object(verify, "enforce_hil_origin",
                                  return_value=(False, "拒绝 manual")), \
                mock.patch.object(verify, "_release_hw_lease") as rel:
            with self.assertRaises(verify.PreflightError) as cm:
                verify._run_flash_step(self._args(), {}, {}, "x.hex", False, 0, 1)
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(cm.exception.status, "hil_origin_denied")
        rel.assert_called()      # 拒绝前必须释放租约

    def test_fail_with_preflight_outputs_json_and_exit_code(self):
        exc = verify.PreflightError("resource_busy", "busy", exit_code=2)
        with mock.patch.object(verify, "_output") as out:
            with self.assertRaises(SystemExit) as cm:
                verify._fail_with_preflight(exc, SimpleNamespace(json=True))
        self.assertEqual(cm.exception.code, 2)
        result = out.call_args.args[0]
        self.assertTrue(result["preflight"])
        self.assertEqual(result["status"], "resource_busy")
        self.assertEqual(out.call_args.kwargs["as_json"], True)


if __name__ == "__main__":
    unittest.main()
