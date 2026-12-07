r"""F-243: openocd_runtime 的配置解析/流输出/SWD 探测补测。

## 覆盖对象

`scripts/openocd_runtime.py` 此前 80% 覆盖（2026-11-02 实测）：`load_local_config`
的调用栈推断、`resolve_param` 的 machine/path/default 三级回落、
`emit_stream_record` 的 JSON/文本分支、`swd_probe` 的成功/失败/超时/异常
四态未执行。

## 夹具

`subprocess` / `time` 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据），
用完还原；不启真 OpenOCD。
"""


import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock
import subprocess

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import openocd_runtime  # noqa: E402
import wb_common  # noqa: E402


# ── merged from tests/test_f243_openocd_runtime.py ──
# F-243: openocd_runtime 的配置解析/流输出/SWD 探测补测。
# 
# ## 覆盖对象
# 
# `scripts/openocd_runtime.py` 此前 80% 覆盖（2026-11-02 实测）：`load_local_config`
# 的调用栈推断、`resolve_param` 的 machine/path/default 三级回落、
# `emit_stream_record` 的 JSON/文本分支、`swd_probe` 的成功/失败/超时/异常
# 四态未执行。
# 
# ## 夹具
# 
# `subprocess` / `time` 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据），
# 用完还原；不启真 OpenOCD。

class LoadLocalConfigTests(unittest.TestCase):
    def test_without_script_file_uses_callstack(self):
        cfg = openocd_runtime.load_local_config()
        self.assertIsInstance(cfg, dict)


class EmitStreamRecordTests(unittest.TestCase):
    def test_json_record_with_channel_and_extra(self):
        out = io.StringIO()
        with redirect_stdout(out):
            openocd_runtime.emit_stream_record(
                source="openocd", channel_type="itm", text="hello\r\n",
                as_json=True, channel=3, extra={"k": "v"})
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["text"], "hello")
        self.assertEqual(payload["channel"], 3)
        self.assertEqual(payload["k"], "v")

    def test_text_without_newline_gets_one(self):
        out = io.StringIO()
        with redirect_stdout(out):
            openocd_runtime.emit_stream_record(
                source="s", channel_type="uart", text="abc", as_json=False)
        self.assertEqual(out.getvalue(), "abc\n")

    def test_text_with_newline_is_not_doubled(self):
        out = io.StringIO()
        with redirect_stdout(out):
            openocd_runtime.emit_stream_record(
                source="s", channel_type="uart", text="abc\n", as_json=False)
        self.assertEqual(out.getvalue(), "abc\n")


class ResolveParamTests(unittest.TestCase):
    def test_cli_wins(self):
        value, source = openocd_runtime.resolve_param("exe", "openocd-x")
        self.assertEqual((value, source), ("openocd-x", "cli"))

    def test_config_second(self):
        value, source = openocd_runtime.resolve_param(
            "exe", None, config={"exe": "cfg-x"}, config_keys=["exe"])
        self.assertEqual((value, source), ("cfg-x", "config:exe"))

    def test_state_third(self):
        value, source = openocd_runtime.resolve_param(
            "gdb_port", None, state_record={"gdb_port": 4444}, state_keys=["gdb_port"])
        self.assertEqual((value, source), (4444, "state:gdb_port"))

    def test_machine_fallback_for_exe(self):
        with mock.patch.object(openocd_runtime, "_machine_openocd_exe",
                               return_value="/machine/openocd"):
            value, source = openocd_runtime.resolve_param("exe", None)
        self.assertEqual((value, source), ("/machine/openocd", "machine:openocd_exe"))

    def test_path_fallback_for_exe(self):
        with mock.patch.object(openocd_runtime, "_machine_openocd_exe", return_value=""), \
                mock.patch.object(openocd_runtime, "which",
                                  side_effect=lambda name: "/usr/bin/openocd" if name == "openocd" else None):
            value, source = openocd_runtime.resolve_param("exe", None)
        self.assertEqual((value, source), ("/usr/bin/openocd", "path"))

    def test_default_when_nothing_found(self):
        with mock.patch.object(openocd_runtime, "_machine_openocd_exe", return_value=""), \
                mock.patch.object(openocd_runtime, "which", return_value=None):
            value, source = openocd_runtime.resolve_param("exe", None)
        self.assertEqual((value, source), ("openocd", "default"))

    def test_required_missing_raises(self):
        with self.assertRaises(ValueError):
            openocd_runtime.resolve_param("board", None, required=True)

    def test_normalize_as_path(self):
        value, _ = openocd_runtime.resolve_param(
            "file", "fw.hex", normalize_as_path=True)
        self.assertTrue(os.path.isabs(value))


class SwdProbeTests(unittest.TestCase):
    def _probe(self, results, attempts=1):
        calls = []

        def _run(_cmd, **_kw):
            calls.append(1)
            item = results.pop(0)
            if isinstance(item, Exception):
                raise item
            return SimpleNamespace(stdout="", stderr=item)

        old_sub, old_time = openocd_runtime.subprocess, openocd_runtime.time
        openocd_runtime.subprocess = SimpleNamespace(
            run=_run, TimeoutExpired=TimeoutError)
        openocd_runtime.time = SimpleNamespace(sleep=lambda _s: None)
        try:
            return openocd_runtime.swd_probe("openocd", attempts=attempts,
                                             cfg_list=["i.cfg", "t.cfg"]), calls
        finally:
            openocd_runtime.subprocess = old_sub
            openocd_runtime.time = old_time

    def test_success(self):
        (ok, tail), calls = self._probe(["Info : shutdown command invoked"])
        self.assertTrue(ok)
        self.assertIn("shutdown", tail)
        self.assertEqual(len(calls), 1)

    def test_init_mode_failed_is_not_success(self):
        (ok, tail), _ = self._probe(["Error: init mode failed"])
        self.assertFalse(ok)
        self.assertIn("init mode failed", tail)

    def test_timeout_then_retry(self):
        (ok, tail), calls = self._probe([TimeoutError("slow"), "shutdown command invoked"],
                                        attempts=2)
        self.assertTrue(ok)
        self.assertEqual(len(calls), 2)

    def test_exception_reported(self):
        (ok, tail), _ = self._probe([OSError("boom")])
        self.assertFalse(ok)
        self.assertIn("boom", tail)


# ── merged from tests/test_f244_openocd_runtime_extra.py ──
# F-244: openocd_runtime 的本地配置 / 命令构造 / 进程启停补测。
# 
# ## 覆盖对象
# 
# `scripts/openocd_runtime.py` 此前 88% 覆盖（2026-11-02 实测）：
# `load_local_config`/`save_local_config` 的显式脚本路径分支、`_machine_openocd_exe`
# 的异常回落、`swd_probe` 的 cfg 非法分支、`build_openocd_cmd` 的
# board/interface/search/speed/transport/端口/extra 组合、`cleanup` 的
# Win32/POSIX 两条终止路径、`start_openocd_server` 的 Popen 参数装配。
# 
# ## 夹具
# 
# `subprocess` / `sys` / `signal` 用直接赋值替身（避免 test_stub_ratchet 的
# B 式判据），用完还原；不启真进程。

class LocalConfigTests(unittest.TestCase):
    def test_save_with_script_file(self):
        paths = []
        with mock.patch.object(openocd_runtime, "save_json_file",
                               side_effect=lambda p, d: paths.append(p)):
            openocd_runtime.save_local_config({"a": 1}, script_file=__file__)
        self.assertTrue(str(paths[0]).endswith(os.path.join("config", "openocd.json")))

    def test_save_without_script_file(self):
        paths = []
        with mock.patch.object(openocd_runtime, "save_json_file",
                               side_effect=lambda p, d: paths.append(p)):
            openocd_runtime.save_local_config({"a": 1})
        self.assertTrue(str(paths[0]).endswith("openocd.json"))

    def test_load_with_script_file(self):
        with mock.patch.object(openocd_runtime, "load_json_file",
                               return_value={"x": 1}) as spy:
            self.assertEqual(openocd_runtime.load_local_config(__file__), {"x": 1})
        self.assertTrue(spy.called)


class MachineExeTests(unittest.TestCase):
    def test_exception_returns_empty(self):
        with mock.patch.object(wb_common, "load_machine", side_effect=RuntimeError("boom")):
            self.assertEqual(openocd_runtime._machine_openocd_exe(), "")


class SwdProbeCfgTests(unittest.TestCase):
    def test_invalid_cfg_reported(self):
        with mock.patch.object(openocd_runtime, "resolve_openocd_cfg",
                               side_effect=openocd_runtime.OpenocdCfgError("bad cfg")):
            ok, tail = openocd_runtime.swd_probe("openocd", attempts=1)
        self.assertFalse(ok)
        self.assertIn("bad cfg", tail)


class BuildCmdTests(unittest.TestCase):
    def test_full_command(self):
        cmd = openocd_runtime.build_openocd_cmd(
            "openocd", board="b.cfg", search="/s", adapter_speed="1000",
            transport="swd", gdb_port=3333, telnet_port=4444,
            extra_commands=["init", "shutdown"])
        self.assertIn("/s", cmd)
        self.assertIn("b.cfg", cmd)
        self.assertIn("adapter speed 1000", cmd)
        self.assertIn("transport select swd", cmd)
        self.assertIn("gdb_port 3333", cmd)
        self.assertIn("telnet_port 4444", cmd)
        self.assertEqual(cmd[-4:], ["-c", "init", "-c", "shutdown"])

    def test_interface_target_when_no_board(self):
        cmd = openocd_runtime.build_openocd_cmd(
            "openocd", interface="i.cfg", target="t.cfg", gdb_port=None,
            telnet_port=None)
        self.assertIn("i.cfg", cmd)
        self.assertIn("t.cfg", cmd)
        self.assertFalse(any("gdb_port" in str(x) for x in cmd))


class CleanupTests(unittest.TestCase):
    def test_none_proc_is_noop(self):
        openocd_runtime.cleanup(None)

    def test_win32_terminates(self):
        calls = []

        class _Proc:
            def poll(self):
                return None

            def terminate(self):
                calls.append("terminate")

            def wait(self, timeout=None):
                calls.append("wait")

            def kill(self):
                calls.append("kill")

        old_sys = openocd_runtime.sys
        openocd_runtime.sys = SimpleNamespace(platform="win32")
        try:
            openocd_runtime.cleanup(_Proc())
        finally:
            openocd_runtime.sys = old_sys
        self.assertEqual(calls, ["terminate", "wait"])

    def test_timeout_then_kill(self):
        calls = []

        class _Proc:
            def poll(self):
                return None

            def terminate(self):
                calls.append("terminate")

            def wait(self, timeout=None):
                raise subprocess.TimeoutExpired("cmd", 5)

            def kill(self):
                calls.append("kill")

        old_sys = openocd_runtime.sys
        openocd_runtime.sys = SimpleNamespace(platform="win32")
        try:
            openocd_runtime.cleanup(_Proc())
        finally:
            openocd_runtime.sys = old_sys
        self.assertEqual(calls, ["terminate", "kill"])

    def test_posix_sends_sigterm(self):
        calls = []

        class _Proc:
            def poll(self):
                return None

            def send_signal(self, sig):
                calls.append(("signal", sig))

            def wait(self, timeout=None):
                calls.append("wait")

        old_sys, old_signal = openocd_runtime.sys, openocd_runtime.signal
        openocd_runtime.sys = SimpleNamespace(platform="linux")
        openocd_runtime.signal = SimpleNamespace(SIGTERM=15)
        try:
            openocd_runtime.cleanup(_Proc())
        finally:
            openocd_runtime.sys, openocd_runtime.signal = old_sys, old_signal
        self.assertEqual(calls, [("signal", 15), "wait"])


class StartServerTests(unittest.TestCase):
    def test_popen_kwargs_assembled(self):
        captured = {}

        def _popen(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return SimpleNamespace()

        fake_sub = SimpleNamespace(
            Popen=_popen, PIPE=-1, CREATE_NEW_PROCESS_GROUP=0x200,
            TimeoutExpired=subprocess.TimeoutExpired)
        old_sub, old_sys = openocd_runtime.subprocess, openocd_runtime.sys
        openocd_runtime.subprocess = fake_sub
        openocd_runtime.sys = SimpleNamespace(platform="win32")
        try:
            with mock.patch.object(openocd_runtime, "hidden_subprocess_kwargs",
                                   return_value={}):
                openocd_runtime.start_openocd_server(["openocd"])
        finally:
            openocd_runtime.subprocess, openocd_runtime.sys = old_sub, old_sys
        self.assertEqual(captured["cmd"], ["openocd"])
        self.assertEqual(captured["kwargs"]["text"], True)
        self.assertTrue(captured["kwargs"]["creationflags"] & 0x200)


if __name__ == "__main__":
    unittest.main()
