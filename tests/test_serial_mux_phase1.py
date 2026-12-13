r"""Phase 1 串口改造回归钉 (Windows 原生 mux / 角色写锁 / 断线只读)。

覆盖:
  1. 无 socat 时 start_mux 走原生 TCP 模式 (mode=tcp, 无 PTY 进程);
  2. 多客户端广播 + controller 独占写锁 + 非持锁写入显式拒绝;
  3. 读循环死亡 → 会话不可逆 READ_ONLY + ISO8601 边界事件广播并落盘;
  4. step_capture_uart 复用活跃 mux (socket://) 且跳过复位;
  5. failure_context 按 capture.method 生成提示 (uart 不再谎称 Semihosting)。

纯 mock: 不碰真串口 / 不启真 TCP 服务 / 不依赖 socat。
"""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import failure_context  # noqa: E402
import serial_mux  # noqa: E402

# ── 夹具 ──────────────────────────────────────────────────────────────────

class _Proc:
    _next = 5000

    def __init__(self, poll_rc=None):
        _Proc._next += 1
        self.pid = _Proc._next
        self.poll_rc = poll_rc
        self.terminated = False
        self.waited = False

    def poll(self):
        return self.poll_rc

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        self.waited = True
        return 0


class _FakeSerial:
    def __init__(self):
        self.written = []
        self.closed = False

    def write(self, data):
        self.written.append(bytes(data))

    def flush(self):
        pass

    def close(self):
        self.closed = True


class _FakeClient:
    def __init__(self):
        self.sent = []
        self.closed = False

    def sendall(self, data):
        self.sent.append(bytes(data))

    def close(self):
        self.closed = True

    def text(self):
        return b"".join(self.sent).decode("utf-8", errors="replace")


def _cfg():
    return {"port": "COM3", "baudrate": 115200, "bytesize": 8,
            "parity": "none", "stopbits": 1, "encoding": "utf-8"}


def _native_start(*, tcp_ready=True):
    """无 socat → 原生模式; 假 Popen, 不启真子进程。"""
    records = {"procs": [], "state": []}

    def _popen(cmd, **_kw):
        proc = _Proc()
        records["procs"].append((cmd, proc))
        return proc

    with mock.patch.object(serial_mux, "_pty_available", return_value=False), \
         mock.patch.object(serial_mux, "subprocess",
                           types.SimpleNamespace(Popen=_popen, DEVNULL=object(),
                                                 TimeoutExpired=TimeoutError)), \
         mock.patch.object(serial_mux, "load_workspace_state_for_update",
                           return_value={}), \
         mock.patch.object(serial_mux, "get_serial_config",
                           return_value=(_cfg(), {"port": "cli"})), \
         mock.patch.object(serial_mux, "find_free_port", return_value=20001), \
         mock.patch.object(serial_mux, "wait_for_tcp_server",
                           return_value=tcp_ready), \
         mock.patch.object(serial_mux, "_mutate_mux_state",
                           side_effect=lambda ws, mutate: records["state"].append(mutate)), \
         mock.patch.object(serial_mux, "save_project_config"):
        result = serial_mux.start_mux("COM3", 115200, None, "/tmp/vserial")
    return result, records


# ── 1. 原生 TCP 模式 ──────────────────────────────────────────────────────

class NativeMuxStartTests(unittest.TestCase):
    def test_no_socat_starts_native_tcp_mode(self):
        result, records = _native_start()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["details"]["mode"], "tcp")
        self.assertIsNone(result["details"]["pty_pid"])
        self.assertIsNone(result["details"]["vserial"])
        self.assertEqual(result["details"]["state"], "open")
        self.assertEqual(len(records["procs"]), 1, "原生模式只起 serve 一个进程")

    def test_native_serve_command_carries_tcp_mode(self):
        _, records = _native_start()
        cmd, _ = records["procs"][0]
        self.assertIn("serve", cmd)
        self.assertIn("--mode", cmd)
        self.assertEqual(cmd[cmd.index("--mode") + 1], "tcp")
        self.assertNotIn("socat", " ".join(cmd))

    def test_native_start_failure_recycles_serve_process(self):
        result, records = _native_start(tcp_ready=False)
        self.assertEqual(result["error"]["code"], "port_open_failed")
        self.assertTrue(records["procs"][0][1].terminated)

    def test_closed_state_is_not_alive(self):
        info = {"tcp_pid": 1, "tcp_port": 20001, "state": "closed"}
        self.assertFalse(serial_mux.is_mux_alive(info))


# ── 2. 角色与写锁 ─────────────────────────────────────────────────────────

class RoleHandshakeTests(unittest.TestCase):
    def _server(self):
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001)
        server.serial_port = _FakeSerial()
        return server

    def test_controller_handshake_grants_exclusive_write(self):
        server = self._server()
        c1 = _FakeClient()
        server._handle_handshake(c1, serial_mux.CONTROL_MAGIC + b'{"role":"controller"}')
        self.assertEqual(server.roles[c1], serial_mux.ROLE_CONTROLLER)
        server._write_from_client(c1, b"hello")
        self.assertEqual(server.serial_port.written, [b"hello"])

    def test_second_controller_is_denied(self):
        server = self._server()
        c1, c2 = _FakeClient(), _FakeClient()
        server._handle_handshake(c1, serial_mux.CONTROL_MAGIC + b'{"role":"controller"}')
        server._handle_handshake(c2, serial_mux.CONTROL_MAGIC + b'{"role":"controller"}')
        self.assertEqual(server.roles[c2], serial_mux.ROLE_OBSERVER)
        self.assertIn("hello_denied", c2.text())

    def test_observer_write_is_rejected_explicitly(self):
        server = self._server()
        c = _FakeClient()
        server._write_from_client(c, b"nope")
        self.assertEqual(server.serial_port.written, [])
        self.assertIn("write_rejected", c.text())
        self.assertIn("not_controller", c.text())

    def test_controller_released_on_disconnect(self):
        server = self._server()
        c1, c2 = _FakeClient(), _FakeClient()
        server._handle_handshake(c1, serial_mux.CONTROL_MAGIC + b'{"role":"controller"}')
        server._remove_client(c1)
        self.assertIsNone(server.controller)
        server._handle_handshake(c2, serial_mux.CONTROL_MAGIC + b'{"role":"controller"}')
        self.assertEqual(server.roles[c2], serial_mux.ROLE_CONTROLLER)

    def test_broadcast_reaches_all_clients(self):
        server = self._server()
        c1, c2 = _FakeClient(), _FakeClient()
        server.clients = {c1, c2}
        server._broadcast(b"rx")
        self.assertEqual(c1.sent, [b"rx"])
        self.assertEqual(c2.sent, [b"rx"])


# ── 3. 断线只读 ───────────────────────────────────────────────────────────

class ReadOnlyOnDisconnectTests(unittest.TestCase):
    def test_read_loop_death_enters_read_only_and_broadcasts_boundary(self):
        ws = tempfile.mkdtemp(prefix="p1_mux_")
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001, workspace=ws)

        class _Boom:
            in_waiting = 0

            def read(self, _n):
                raise RuntimeError("device disconnected")

        server.serial_port = _Boom()
        c1, c2 = _FakeClient(), _FakeClient()
        server.clients = {c1, c2}

        exit_mock = mock.Mock(side_effect=SystemExit(1))
        with mock.patch.object(serial_mux, "os",
                               types.SimpleNamespace(
                                   _exit=exit_mock,
                                   path=types.SimpleNamespace(
                                       exists=os.path.exists, islink=os.path.islink),
                                   kill=os.kill, unlink=os.unlink)):
            with self.assertRaises(SystemExit):
                server._serial_read_loop()

        self.assertEqual(server.session_state, serial_mux.SESSION_READ_ONLY)
        self.assertIsNotNone(server.closed_at)
        self.assertIn("T", server.closed_at)          # ISO8601
        for client in (c1, c2):
            self.assertIn("session_closed", client.text())
            self.assertIn(server.closed_at, client.text())
        self.assertEqual(exit_mock.call_args[0][0], 1)

    def test_boundary_event_is_persisted(self):
        ws = tempfile.mkdtemp(prefix="p1_mux_evt_")
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001, workspace=ws)

        class _Boom:
            in_waiting = 0

            def read(self, _n):
                raise RuntimeError("boom")

        server.serial_port = _Boom()
        server.clients = set()
        with mock.patch.object(serial_mux, "os",
                               types.SimpleNamespace(
                                   _exit=mock.Mock(side_effect=SystemExit(1)),
                                   path=types.SimpleNamespace(
                                       exists=os.path.exists, islink=os.path.islink),
                                   kill=os.kill, unlink=os.unlink)):
            with self.assertRaises(SystemExit):
                server._serial_read_loop()

        log = os.path.join(ws, ".workbench", "logs", "serial", "mux_events.jsonl")
        self.assertTrue(os.path.isfile(log), f"边界事件未落盘: {log}")
        with open(log, encoding="utf-8") as fh:
            events = [json.loads(line) for line in fh if line.strip()]
        self.assertEqual(events[-1]["event"], "session_closed")
        self.assertEqual(events[-1]["state"], "read_only")

    def test_write_after_read_only_is_rejected(self):
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001)
        serial_port = _FakeSerial()
        server.serial_port = serial_port
        c = _FakeClient()
        server._handle_handshake(c, serial_mux.CONTROL_MAGIC + b'{"role":"controller"}')
        server._enter_read_only(RuntimeError("gone"))
        server._write_from_client(c, b"late")
        self.assertEqual(serial_port.written, [])
        self.assertIsNone(server.serial_port)
        self.assertTrue(serial_port.closed)
        self.assertIn("session_read_only", c.text())


# ── 4. esp_runtime 复用 mux ───────────────────────────────────────────────

class _UartFakeSerial:
    def __init__(self, lines):
        self.lines = list(lines)
        self.closed = False
        self.timeout = None
        self.dtr = None
        self.rts = None

    def readline(self):
        if self.lines:
            return self.lines.pop(0)
        return b""

    def close(self):
        self.closed = True


class EspMuxReuseTests(unittest.TestCase):
    def test_capture_uses_mux_socket_and_skips_reset(self):
        import esp_runtime

        fake = _UartFakeSerial([b"BOOT ok\n", b"TICK 1\n"])
        serial_mod = types.SimpleNamespace(
            SerialException=Exception,
            serial_for_url=lambda url: fake,
        )
        run_idf = mock.Mock(side_effect=AssertionError("复位不应执行"))

        with mock.patch.object(esp_runtime, "get_matching_mux_info",
                               return_value={"tcp_port": 20001, "real_port": "COM3"}), \
             mock.patch.object(esp_runtime, "resolve_port",
                               return_value={"port": "COM3"}), \
             mock.patch.dict(sys.modules, {"serial": serial_mod}):
            out = esp_runtime.step_capture_uart(
                0.1, {"port": "COM3", "baudrate": 115200, "reset": "esptool",
                      "settle_sec": 0},
                tempfile.mkdtemp(prefix="p1_esp_"), _run_idf=run_idf)

        self.assertEqual(out["status"], "ok", out)
        self.assertTrue(out.get("mux"))
        self.assertEqual(out.get("mux_tcp_port"), 20001)
        self.assertEqual(out.get("reset"), "skipped_mux")
        self.assertIn("BOOT ok", out["_text"])
        run_idf.assert_not_called()


# ── 5. failure_context 提示 ───────────────────────────────────────────────

class FailureHintTests(unittest.TestCase):
    def _hint(self, method):
        ws = tempfile.mkdtemp(prefix="p1_ctx_")
        result = {
            "status": "fail",
            "steps": {
                "capture": {"status": "ok", "method": method},
                "verify": {"status": "fail", "missing": ["FR-1"],
                           "xpass_ids": []},
            },
        }
        failure_context._save_failure_context(result, max_retries=1,
                                             capture_text="x", workspace=ws)
        path = os.path.join(ws, ".workbench", "build", "last_failure.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)["agent_hint"]

    def test_uart_hint_names_uart_not_semihosting(self):
        hint = self._hint("uart")
        self.assertIn("UART", hint)
        self.assertNotIn("Semihosting", hint)

    def test_rtt_hint_names_rtt(self):
        hint = self._hint("rtt")
        self.assertIn("RTT", hint)
        self.assertNotIn("Semihosting", hint)

    def test_semihosting_hint_unchanged(self):
        hint = self._hint("semihosting")
        self.assertIn("Semihosting", hint)


if __name__ == "__main__":
    unittest.main()
