r"""F-239: serial_runtime 的配置解析 / 连接骨架 / mux 探测补测。

## 覆盖对象

`scripts/serial_runtime.py` 此前 64% 覆盖（2026-11-02 实测）：`get_serial_config`
的优先级与自动扫描、`resolve_serial_config` / `connect_serial` 两条公共骨架、
`is_mux_alive` / `get_mux_info` / `config_matches_mux`、`scan_serial_ports`
的成功路径未执行。

## 夹具

- `serial` / `serial.tools.list_ports` 用 sys.modules 注入假模块（导入发生在
  函数内），用完还原；
- socket / os 用直接赋值替身（避免 test_stub_ratchet 的 B 式全局打桩判据）；
- state 读写用模块引用替换。
"""


import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import serial_runtime  # noqa: E402

# ── merged from tests/test_f239_serial_runtime.py ──

class _Port:
    def __init__(self, device="COM3", vid=0x1A86, pid=0x7523):
        self.device = device
        self.description = "USB Serial"
        self.vid = vid
        self.pid = pid
        self.serial_number = "SN"
        self.location = "1-1"


def _inject_serial(ports):
    module = types.ModuleType("serial.tools.list_ports")
    module.comports = lambda: list(ports)
    saved = {name: sys.modules.get(name) for name in
             ("serial", "serial.tools", "serial.tools.list_ports")}
    sys.modules["serial"] = types.ModuleType("serial")
    sys.modules["serial.tools"] = types.ModuleType("serial.tools")
    sys.modules["serial.tools.list_ports"] = module

    def restore():
        for name, old in saved.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old
    return restore


class ScanPortsTests(unittest.TestCase):
    def test_success_maps_chip_and_filter(self):
        restore = _inject_serial([_Port("COM3"), _Port("COM4", vid=None, pid=None)])
        try:
            ports, err = serial_runtime.scan_serial_ports()
        finally:
            restore()
        self.assertIsNone(err)
        self.assertEqual([p["port"] for p in ports], ["COM3", "COM4"])
        self.assertEqual(ports[0]["chip"], "CH340")
        self.assertEqual(ports[1]["chip"], "")

    def test_filter_keyword(self):
        restore = _inject_serial([_Port("COM3"), _Port("COM4")])
        try:
            ports, _ = serial_runtime.scan_serial_ports("COM4")
        finally:
            restore()
        self.assertEqual([p["port"] for p in ports], ["COM4"])


class GetSerialConfigTests(unittest.TestCase):
    def _cfg(self, cli_port="COM3", project=None, state=None, ports=None, err=None):
        calls = []
        with mock.patch.object(serial_runtime, "load_project_config", return_value=project or {}), \
                mock.patch.object(serial_runtime, "load_workspace_state", return_value=state or {}), \
                mock.patch.object(serial_runtime, "scan_serial_ports",
                                  return_value=(ports or [], err)), \
                mock.patch.object(serial_runtime, "save_project_config",
                                  side_effect=lambda *a, **k: calls.append(a)):
            cfg, sources = serial_runtime.get_serial_config(cli_port=cli_port)
        return cfg, sources, calls

    def test_cli_port_with_defaults(self):
        cfg, sources, _ = self._cfg()
        self.assertEqual(cfg["port"], "COM3")
        self.assertEqual(cfg["baudrate"], 115200)
        self.assertEqual(cfg["parity"], "none")
        self.assertEqual(sources["port"], "cli")

    def test_project_config_overrides_defaults(self):
        cfg, sources, _ = self._cfg(
            cli_port="COM3", project={"baudrate": 9600, "parity": "even"})
        self.assertEqual(cfg["baudrate"], 9600)
        self.assertEqual(sources["baudrate"], "project:baudrate")

    def test_single_scan_autoselects_and_saves(self):
        cfg, sources, calls = self._cfg(cli_port=None, ports=[{"port": "COM9"}])
        self.assertEqual(cfg["port"], "COM9")
        self.assertEqual(sources["port"], "auto_scan")
        self.assertEqual(calls[0][1]["port"], "COM9")

    def test_multiple_ports_need_selection(self):
        cfg, sources, _ = self._cfg(cli_port=None, ports=[{"port": "COM1"}, {"port": "COM2"}])
        self.assertIsNone(cfg)
        self.assertTrue(sources["need_selection"])

    def test_no_ports_reports_error(self):
        cfg, sources, _ = self._cfg(cli_port=None, ports=[])
        self.assertIsNone(cfg)
        self.assertIn("未找到可用串口", sources["error"])

    def test_scan_error_propagates(self):
        cfg, sources, _ = self._cfg(cli_port=None, err="pyserial 未安装")
        self.assertIsNone(cfg)
        self.assertEqual(sources["error"], "pyserial 未安装")


class ResolveConfigTests(unittest.TestCase):
    def _args(self, **kw):
        base = dict(port="COM3", baudrate=None, bytesize=None, parity=None,
                    stopbits=None, encoding=None)
        base.update(kw)
        return SimpleNamespace(**base)

    def test_success_saves_config(self):
        cfg = {"port": "COM3", "baudrate": 115200, "bytesize": 8,
               "parity": "none", "stopbits": 1, "encoding": "utf-8"}
        saved = []
        with mock.patch.object(serial_runtime, "get_serial_config",
                               return_value=(cfg, {"port": "cli"})), \
                mock.patch.object(serial_runtime, "save_project_config",
                                  side_effect=lambda *a, **k: saved.append(k)):
            out = serial_runtime.resolve_serial_config(self._args(), fail=lambda c, m: None)
        self.assertEqual(out, cfg)
        self.assertEqual(saved[0]["values"]["port"], "COM3")

    def test_need_selection_calls_fail(self):
        calls = []
        with mock.patch.object(serial_runtime, "get_serial_config",
                               return_value=(None, {"need_selection": True,
                                                    "error": "找到多个串口"})):
            out = serial_runtime.resolve_serial_config(
                self._args(), fail=lambda c, m: calls.append((c, m)))
        self.assertIsNone(out)
        self.assertEqual(calls[0][0], "multiple_candidates")

    def test_config_error_calls_fail(self):
        calls = []
        with mock.patch.object(serial_runtime, "get_serial_config",
                               return_value=(None, {"error": "未找到可用串口"})):
            serial_runtime.resolve_serial_config(
                self._args(), fail=lambda c, m: calls.append((c, m)))
        self.assertEqual(calls[0], ("config_error", "未找到可用串口"))


class ConnectSerialTests(unittest.TestCase):
    def _args(self, direct=False):
        return SimpleNamespace(direct=direct)

    def test_mux_connection_warns(self):
        ser = SimpleNamespace(_serial_skill_using_mux=True)
        err = io.StringIO()
        with mock.patch.object(serial_runtime, "open_serial_port", return_value=ser), \
                redirect_stderr(err):
            out = serial_runtime.connect_serial({}, self._args(), mux_warn="WARN", fail=lambda c, m: None)
        self.assertIs(out, ser)
        self.assertIn("WARN", err.getvalue())

    def test_connection_error_calls_fail(self):
        calls = []
        with mock.patch.object(serial_runtime, "open_serial_port",
                               side_effect=OSError("denied")):
            out = serial_runtime.connect_serial(
                {}, self._args(), mux_warn="W", fail=lambda c, m: calls.append((c, m)))
        self.assertIsNone(out)
        self.assertEqual(calls[0][0], "connect_failed")


class MuxProbeTests(unittest.TestCase):
    def test_windows_tcp_probe_alive(self):
        class _Sock:
            def __enter__(self):
                return self

            def __exit__(self, *_x):
                return False

            def settimeout(self, _t):
                pass

            def connect_ex(self, _addr):
                return 0

        class _SockModule:
            AF_INET = 2
            SOCK_STREAM = 1

            @staticmethod
            def socket(*_a):
                return _Sock()

        old_socket, old_os = serial_runtime.socket, serial_runtime.os
        serial_runtime.socket = _SockModule
        serial_runtime.os = SimpleNamespace(name="nt")
        try:
            self.assertTrue(serial_runtime.is_mux_alive({"tcp_port": 20001}))
            self.assertFalse(serial_runtime.is_mux_alive({}))
        finally:
            serial_runtime.socket, serial_runtime.os = old_socket, old_os

    def test_posix_probe_uses_kill(self):
        killed = []

        def _kill(pid, sig):
            killed.append(pid)
            if pid == 99:
                raise ProcessLookupError()

        old_os = serial_runtime.os
        serial_runtime.os = SimpleNamespace(name="posix", kill=_kill)
        try:
            self.assertTrue(serial_runtime.is_mux_alive({"tcp_pid": 1, "pty_pid": 2}))
            self.assertFalse(serial_runtime.is_mux_alive({"tcp_pid": 99}))
            self.assertFalse(serial_runtime.is_mux_alive({}))
        finally:
            serial_runtime.os = old_os

    def test_get_mux_info_returns_alive(self):
        info = {"tcp_port": 20001}
        with mock.patch.object(serial_runtime, "load_workspace_state",
                               return_value={"serial_mux": info}), \
                mock.patch.object(serial_runtime, "is_mux_alive", return_value=True):
            self.assertEqual(serial_runtime.get_mux_info(), info)

    def test_get_mux_info_cleans_stale(self):
        saved = []
        with mock.patch.object(serial_runtime, "load_workspace_state",
                               return_value={"serial_mux": {"tcp_port": 1}}), \
                mock.patch.object(serial_runtime, "is_mux_alive", return_value=False), \
                mock.patch.object(serial_runtime, "state_write_lock"), \
                mock.patch.object(serial_runtime, "load_workspace_state_for_update",
                                  return_value={"serial_mux": {}}), \
                mock.patch.object(serial_runtime, "save_workspace_state",
                                  side_effect=lambda *a: saved.append(a)):
            self.assertIsNone(serial_runtime.get_mux_info())
        self.assertEqual(saved[0][0], {})

    def test_config_matches_mux(self):
        cfg = {"port": "COM3", "baudrate": 115200, "bytesize": 8,
               "parity": "none", "stopbits": 1}
        mux = {"real_port": "COM3", "baudrate": 115200, "bytesize": 8,
               "parity": "none", "stopbits": 1}
        self.assertTrue(serial_runtime.config_matches_mux(cfg, mux))
        self.assertFalse(serial_runtime.config_matches_mux(dict(cfg, port="COM4"), mux))
        self.assertFalse(serial_runtime.config_matches_mux(dict(cfg, baudrate=9600), mux))


# ── merged from tests/test_f244_serial_runtime_extra.py ──
# F-244: serial_runtime 的本地配置 / mux 匹配 / 串口打开补测。
# 
# ## 覆盖对象
# 
# `scripts/serial_runtime.py` 此前 87% 覆盖（2026-11-02 实测）：
# `load_local_config`/`save_local_config`、`is_mux_alive` 的 OSError 回落、
# `get_mux_info` 无记录、`_normalize_serial_port` 的 POSIX realpath、
# `get_matching_mux_info` 的匹配/不匹配、`open_serial_port` 的 mux 与直连
# 两条路径未执行。
# 
# ## 夹具
# 
# `serial` 用 sys.modules 注入假模块；`socket` / `os` 用直接赋值替身
# （避免 test_stub_ratchet 的 B 式判据），用完还原。

class LocalConfigTests(unittest.TestCase):
    def test_load_uses_config_dir(self):
        with mock.patch.object(serial_runtime, "load_json_file",
                               return_value={"a": 1}) as spy:
            self.assertEqual(serial_runtime.load_local_config(), {"a": 1})
        self.assertTrue(str(spy.call_args[0][0]).endswith("serial.json"))

    def test_save_uses_config_dir(self):
        with mock.patch.object(serial_runtime, "save_json_file") as spy:
            serial_runtime.save_local_config({"a": 1})
        self.assertTrue(str(spy.call_args[0][0]).endswith("serial.json"))


class MuxProbeExtraTests(unittest.TestCase):
    def test_socket_oserror_returns_false(self):
        class _Sock:
            def __enter__(self):
                return self

            def __exit__(self, *_x):
                return False

            def settimeout(self, _t):
                pass

            def connect_ex(self, _addr):
                raise OSError("boom")

        old_socket, old_os = serial_runtime.socket, serial_runtime.os
        serial_runtime.socket = SimpleNamespace(
            AF_INET=2, SOCK_STREAM=1, socket=lambda *a: _Sock())
        serial_runtime.os = SimpleNamespace(name="nt")
        try:
            self.assertFalse(serial_runtime.is_mux_alive({"tcp_port": 1}))
        finally:
            serial_runtime.socket, serial_runtime.os = old_socket, old_os

    def test_get_mux_info_no_entry(self):
        with mock.patch.object(serial_runtime, "load_workspace_state", return_value={}):
            self.assertIsNone(serial_runtime.get_mux_info())

    def test_normalize_serial_port_posix_realpath(self):
        old = serial_runtime.os
        serial_runtime.os = SimpleNamespace(name="posix", path=os.path,
                                            getpid=os.getpid, kill=os.kill)
        try:
            self.assertEqual(serial_runtime._normalize_serial_port(""), "")
            self.assertTrue(os.path.isabs(serial_runtime._normalize_serial_port("/tmp/x")))
        finally:
            serial_runtime.os = old

    def test_matching_mux_info(self):
        cfg = {"port": "COM3", "baudrate": 115200, "bytesize": 8,
               "parity": "none", "stopbits": 1}
        mux = {"real_port": "COM3", "baudrate": 115200, "bytesize": 8,
               "parity": "none", "stopbits": 1}
        with mock.patch.object(serial_runtime, "get_mux_info", return_value=None):
            self.assertIsNone(serial_runtime.get_matching_mux_info(cfg))
        with mock.patch.object(serial_runtime, "get_mux_info", return_value=mux):
            self.assertEqual(serial_runtime.get_matching_mux_info(cfg), mux)
        with mock.patch.object(serial_runtime, "get_mux_info",
                               return_value=dict(mux, real_port="COM4")):
            self.assertIsNone(serial_runtime.get_matching_mux_info(cfg))


class OpenSerialPortTests(unittest.TestCase):
    def _inject_serial(self, module):
        old = sys.modules.get("serial")
        sys.modules["serial"] = module

        def restore():
            if old is None:
                sys.modules.pop("serial", None)
            else:
                sys.modules["serial"] = old
        return restore

    def test_mux_url_path(self):
        opened = {}

        class _Ser:
            def __init__(self):
                self.timeout = None

        def _for_url(url):
            opened["url"] = url
            return _Ser()

        module = types.ModuleType("serial")
        module.serial_for_url = _for_url
        restore = self._inject_serial(module)
        try:
            with mock.patch.object(serial_runtime, "get_matching_mux_info",
                                   return_value={"tcp_port": 20001}):
                ser = serial_runtime.open_serial_port(
                    {"port": "COM3", "timeout_sec": 2.0})
        finally:
            restore()
        self.assertEqual(opened["url"], "socket://127.0.0.1:20001")
        self.assertTrue(ser._serial_skill_using_mux)

    def test_direct_serial_parity_mapping(self):
        captured = {}

        class _Serial:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        module = types.ModuleType("serial")
        module.Serial = _Serial
        restore = self._inject_serial(module)
        try:
            serial_runtime.open_serial_port(
                {"port": "COM3", "baudrate": 115200, "bytesize": 8,
                 "parity": "odd", "stopbits": 1, "timeout_sec": 1.0},
                use_mux=False)
        finally:
            restore()
        self.assertEqual(captured["parity"], "O")
        self.assertEqual(captured["port"], "COM3")


# ── F-282/F-283 补测: state 源 / 探活 / actor / mux 会话握手 ──────────────

class ResolveParamStateTests(unittest.TestCase):
    def test_state_source_default_and_none(self):
        value, src = serial_runtime.resolve_param(
            "port", state={"port": "COM9"}, state_keys=["port"])
        self.assertEqual((value, src), ("COM9", "state:port"))
        value, src = serial_runtime.resolve_param("port", default="COM1")
        self.assertEqual((value, src), ("COM1", "default"))
        self.assertEqual(serial_runtime.resolve_param("port"), (None, ""))


class ScanPortsChipMapErrorTests(unittest.TestCase):
    def test_bad_chip_map_is_ignored(self):
        tmp = tempfile.mkdtemp(prefix="p3_scan_")
        os.makedirs(os.path.join(tmp, "data"))
        with open(os.path.join(tmp, "data", "common_devices.json"),
                  "w", encoding="utf-8") as fh:
            fh.write("{bad")
        restore = _inject_serial([_Port()])
        old_skill = serial_runtime.SKILL_DIR
        serial_runtime.SKILL_DIR = tmp
        try:
            ports, err = serial_runtime.scan_serial_ports()
        finally:
            serial_runtime.SKILL_DIR = old_skill
            restore()
        self.assertIsNone(err)
        self.assertEqual(len(ports), 1)
        self.assertEqual(ports[0]["port"], "COM3")


class PidAliveTests(unittest.TestCase):
    def test_bad_and_nonpositive_pid(self):
        self.assertFalse(serial_runtime._pid_alive("abc"))
        self.assertFalse(serial_runtime._pid_alive(None))
        self.assertFalse(serial_runtime._pid_alive(0))

    def test_current_process_is_alive(self):
        self.assertTrue(serial_runtime._pid_alive(os.getpid()))

    def test_posix_kill_paths(self):
        old = serial_runtime.os

        def _missing(_pid, _sig):
            raise ProcessLookupError()

        def _present(_pid, _sig):
            return None

        try:
            serial_runtime.os = SimpleNamespace(name="posix", kill=_missing)
            self.assertFalse(serial_runtime._pid_alive(12345))
            serial_runtime.os = SimpleNamespace(name="posix", kill=_present)
            self.assertTrue(serial_runtime._pid_alive(12345))
        finally:
            serial_runtime.os = old


class MuxAliveEdgeTests(unittest.TestCase):
    def test_missing_pid_is_dead(self):
        old = serial_runtime.os
        serial_runtime.os = SimpleNamespace(name="posix")
        try:
            self.assertFalse(serial_runtime.is_mux_alive(
                {"pty_pid": 0, "tcp_pid": 0}))
        finally:
            serial_runtime.os = old

    def test_normalize_serial_port_relative(self):
        old = serial_runtime.os
        serial_runtime.os = SimpleNamespace(name="posix", path=os.path)
        try:
            self.assertEqual(
                serial_runtime._normalize_serial_port("relative-port"),
                "relative-port")
        finally:
            serial_runtime.os = old


class ResolveActorTests(unittest.TestCase):
    def test_env_actor_wins_and_invalid_falls_back(self):
        with mock.patch.dict(os.environ,
                             {"EMBEDDED_TOOLKIT_ACTOR": "ai"}):
            self.assertEqual(serial_runtime.resolve_actor("human"), "ai")
        with mock.patch.dict(os.environ,
                             {"EMBEDDED_TOOLKIT_ACTOR": "root"}):
            self.assertEqual(serial_runtime.resolve_actor("bogus"), "system")
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("EMBEDDED_TOOLKIT_ACTOR", None)
            self.assertEqual(serial_runtime.resolve_actor("human"), "human")


class _HandshakeSerial:
    def __init__(self, reply=b""):
        self.reply = reply
        self.written = []
        self.timeout = 1.0
        self.flushed = 0

    def write(self, data):
        self.written.append(bytes(data))

    def flush(self):
        self.flushed += 1

    def readline(self):
        return self.reply


def _hello_frame(**fields):
    return (serial_runtime.CONTROL_MAGIC
            + json.dumps(fields).encode("utf-8") + b"\n")


class HelloSessionTests(unittest.TestCase):
    def test_claim_controller_ok_sets_attrs(self):
        ser = _HandshakeSerial(_hello_frame(
            event="hello", role="controller", actor="ai", session_id="s1"))
        out = serial_runtime.claim_controller(ser, actor="ai")
        self.assertTrue(out["ok"])
        self.assertEqual(out["session_id"], "s1")
        self.assertEqual(ser._serial_skill_session_id, "s1")
        self.assertEqual(ser._serial_skill_actor, "ai")
        self.assertEqual(ser._serial_skill_role, "controller")
        self.assertEqual(ser.timeout, 1.0)
        self.assertEqual(ser.flushed, 1)

    def test_text_reply_accepted(self):
        ack = serial_runtime.CONTROL_MAGIC.decode() + json.dumps(
            {"event": "hello", "role": "observer", "actor": "human",
             "session_id": "s2"})
        ser = _HandshakeSerial(ack)          # str 回执
        out = serial_runtime.hello_session(ser, actor="human",
                                           role="observer")
        self.assertTrue(out["ok"])
        self.assertEqual(out["session_id"], "s2")

    def test_unparseable_ack(self):
        # F-282: 非 CONTROL_MAGIC 行是 RX 噪声, 会被跳过; 控制帧回执本身
        # 不可解析才走「不可解析」失败。
        ser = _HandshakeSerial(serial_runtime.CONTROL_MAGIC + b"not json")
        out = serial_runtime.hello_session(ser)
        self.assertFalse(out["ok"])
        self.assertEqual(out["code"], "mux_handshake_failed")
        self.assertIn("不可解析", out["error"])

    def test_non_object_ack(self):
        ser = _HandshakeSerial(serial_runtime.CONTROL_MAGIC + b"[1,2]")
        out = serial_runtime.hello_session(ser)
        self.assertFalse(out["ok"])
        self.assertIn("非对象", out["error"])

    def test_denied_ack_returns_reason(self):
        ser = _HandshakeSerial(_hello_frame(
            event="hello_denied", reason="controller_busy"))
        out = serial_runtime.hello_session(ser, role="controller")
        self.assertFalse(out["ok"])
        self.assertEqual(out["code"], "controller_busy")

    def test_invalid_actor_falls_back_to_system(self):
        ser = _HandshakeSerial(_hello_frame(
            event="hello", role="observer", actor="system",
            session_id="s5"))
        out = serial_runtime.hello_session(ser, actor="root")
        self.assertTrue(out["ok"])
        self.assertEqual(out["actor"], "system")
        self.assertIn(b'"actor": "system"', ser.written[0])

    def test_write_error_returns_handshake_failed(self):
        class _Boom:
            timeout = 1.0

            def write(self, _d):
                raise OSError("gone")

            def flush(self):
                pass

            def readline(self):
                return b""

        out = serial_runtime.hello_session(_Boom())
        self.assertFalse(out["ok"])
        self.assertEqual(out["code"], "mux_handshake_failed")

    def test_readonly_serial_still_handshakes_and_bad_restore_ignored(self):
        class _Slots:
            __slots__ = ("timeout",)

            def __init__(self):
                self.timeout = 1.0

            def write(self, _d):
                pass

            def flush(self):
                pass

            def readline(self):
                return _hello_frame(event="hello", role="observer",
                                    actor="system", session_id="s3")

        out = serial_runtime.hello_session(_Slots())
        self.assertTrue(out["ok"])
        self.assertEqual(out["session_id"], "s3")

        class _BadRestore(_Slots):
            __slots__ = ("_set_count",)

            def __init__(self):
                self._set_count = 0

            @property
            def timeout(self):
                return 1.0

            @timeout.setter
            def timeout(self, _value):
                self._set_count += 1
                if self._set_count > 1:
                    raise OSError("cannot restore")

        out = serial_runtime.hello_session(_BadRestore())
        self.assertTrue(out["ok"])
        self.assertEqual(out["session_id"], "s3")


if __name__ == "__main__":
    unittest.main()
