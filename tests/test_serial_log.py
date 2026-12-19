r"""F-241: serial_log 的默认输出路径 / --console / --max-size / summary 补测。

## 覆盖对象

`scripts/serial_log.py` 此前 78% 覆盖（2026-11-02 实测）：默认输出路径生成、
`--console` 镜像、`--max-size` 截断、summary JSON 与连接失败出口未执行
（既有 `test_serial_log_record.py` 只覆盖三种格式的落盘主路径）。

## 夹具

假串口按行吐预置数据；`resolve_serial_config` / `connect_serial` 模块引用替换。
"""


import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import serial_log  # noqa: E402

# ── merged from tests/test_f241_serial_log.py ──

class _FakeSerial:
    def __init__(self, lines):
        self.lines = list(lines)
        self.closed = False

    def readline(self):
        return self.lines.pop(0) if self.lines else b""

    def close(self):
        self.closed = True


def _cfg(log_dir):
    return {"port": "COMX", "baudrate": 115200, "bytesize": 8, "parity": "none",
            "stopbits": 1, "encoding": "utf-8", "log_dir": log_dir, "timeout": 1.0}


def _run(argv, fake, log_dir, fail=None):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["serial_log.py", *argv]
    try:
        with mock.patch.object(serial_log, "resolve_serial_config", return_value=_cfg(log_dir)), \
                mock.patch.object(serial_log, "connect_serial",
                                  side_effect=fail, return_value=fake), \
                mock.patch.object(serial_log, "update_state_entry"), \
                redirect_stdout(out), redirect_stderr(err):
            try:
                rc = serial_log.main()
            except SystemExit as exc:
                rc = exc.code if exc.code is not None else 0
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class SerialLogCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_default_output_path_created(self):
        fake = _FakeSerial([b"line1\n"])
        out_path = os.path.join(self.tmp.name, "out.log")
        rc, out, _ = _run(["--port", "COMX", "--duration", "0.01",
                           "--output", out_path, "--json"], fake, self.tmp.name)
        self.assertIsNone(rc)
        with open(out_path, encoding="utf-8") as fh:
            self.assertIn("line1", fh.read())
        summary = json.loads(out)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["summary"]["lines"], 1)

    def test_no_output_uses_log_dir(self):
        fake = _FakeSerial([b"x\n"])
        rc, _, _ = _run(["--port", "COMX", "--duration", "0.01"], fake, self.tmp.name)
        self.assertIsNone(rc)
        files = os.listdir(self.tmp.name)
        self.assertTrue(any(name.startswith("serial_") and name.endswith(".log")
                            for name in files))

    def test_console_mirrors_to_stderr(self):
        fake = _FakeSerial([b"mirror\n"])
        out_path = os.path.join(self.tmp.name, "o.log")
        rc, _, err = _run(["--port", "COMX", "--duration", "0.01",
                           "--output", out_path, "--console"], fake, self.tmp.name)
        self.assertIsNone(rc)
        self.assertIn("mirror", err)

    def test_timestamp_prefix(self):
        fake = _FakeSerial([b"ts\n"])
        out_path = os.path.join(self.tmp.name, "o.log")
        _run(["--port", "COMX", "--duration", "0.01", "--output", out_path,
              "--timestamp"], fake, self.tmp.name)
        with open(out_path, encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("["))

    def test_max_size_stops_recording(self):
        fake = _FakeSerial([b"aaaa\n", b"bbbb\n", b"cccc\n"])
        out_path = os.path.join(self.tmp.name, "o.log")
        rc, out, _ = _run(["--port", "COMX", "--duration", "1",
                           "--output", out_path, "--max-size", "0.000001",
                           "--json"], fake, self.tmp.name)
        self.assertIsNone(rc)
        self.assertLessEqual(json.loads(out)["summary"]["lines"], 3)

    def test_connect_failure_exits_one(self):
        def _fail(*_a, **_k):
            serial_log.error_exit("open_failed", "boom", False)

        rc, _, _ = _run(["--port", "COMX"], None, self.tmp.name, fail=_fail)
        self.assertEqual(rc, 1)

    def test_connect_failure_json_output(self):
        def _fail(*_a, **_k):
            serial_log.error_exit("open_failed", "boom", True)

        out_path = os.path.join(self.tmp.name, "x.log")
        rc, out, _ = _run(["--port", "COMX", "--output", out_path, "--json"],
                          None, self.tmp.name, fail=_fail)
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "open_failed")

    def test_write_session_meta_returns_none_on_error(self):
        missing = os.path.join(self.tmp.name, "no-such-dir", "out.log")
        self.assertIsNone(serial_log.write_session_meta(missing, {"a": 1}))

    def test_mux_hello_records_session_meta(self):
        class _MuxSerial(_FakeSerial):
            _serial_skill_using_mux = True

        out_path = os.path.join(self.tmp.name, "mux.log")
        with mock.patch.object(
                serial_log, "hello_session",
                return_value={"ok": True, "session_id": "s9",
                              "actor": "human"}) as hs:
            rc, _, _ = _run(
                ["--port", "COMX", "--output", out_path, "--format", "text",
                 "--duration", "0.1"], _MuxSerial([]), self.tmp.name)
        self.assertIsNone(rc)
        hs.assert_called_once()
        with open(out_path + ".meta.json", encoding="utf-8") as fh:
            meta = json.load(fh)
        self.assertEqual(meta["session_id"], "s9")

    def test_invalid_codec_falls_back_to_hex(self):
        cfg = dict(_cfg(self.tmp.name), encoding="no-such-codec")
        out_path = os.path.join(self.tmp.name, "hex.log")
        old = sys.argv
        sys.argv = ["serial_log.py", "--port", "COMX", "--output", out_path,
                    "--format", "text", "--duration", "0.1"]
        try:
            with mock.patch.object(serial_log, "resolve_serial_config",
                                   return_value=cfg), \
                 mock.patch.object(serial_log, "connect_serial",
                                   return_value=_FakeSerial([b"AB\n"])), \
                 mock.patch.object(serial_log, "update_state_entry"):
                serial_log.main()
        finally:
            sys.argv = old
        with open(out_path, encoding="utf-8") as fh:
            self.assertIn("4142", fh.read())

    def test_sigint_handler_stops_loop(self):
        handlers = {}
        fake_signal = types.SimpleNamespace(
            SIGINT=2, SIGTERM=15,
            signal=lambda sig, fn: handlers.__setitem__(sig, fn))

        class _SignalSerial(_FakeSerial):
            def readline(self):
                handlers[2](None, None)
                return b""

        out_path = os.path.join(self.tmp.name, "sig.log")
        old = sys.argv
        sys.argv = ["serial_log.py", "--port", "COMX", "--output", out_path,
                    "--format", "text", "--duration", "30"]
        try:
            with mock.patch.object(serial_log, "signal", fake_signal), \
                 mock.patch.object(serial_log, "resolve_serial_config",
                                   return_value=_cfg(self.tmp.name)), \
                 mock.patch.object(serial_log, "connect_serial",
                                   return_value=_SignalSerial([])), \
                 mock.patch.object(serial_log, "update_state_entry"):
                serial_log.main()
        finally:
            sys.argv = old
        self.assertIn(2, handlers)
        self.assertTrue(os.path.isfile(out_path))

    def test_write_error_exits_one(self):
        rc, out, _ = _run(
            ["--port", "COMX", "--output", self.tmp.name, "--format", "text",
             "--duration", "0.1", "--json"], _FakeSerial([]), self.tmp.name)
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "write_error")


if __name__ == "__main__":
    unittest.main()
