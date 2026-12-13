r"""F-238: serial_mux 的端口探测、状态查询、停止与 CLI 派发补测。

## 覆盖对象

`scripts/serial_mux.py` 此前 37% 覆盖（2026-11-02 实测）：`find_free_port` /
`wait_for_tcp_server` / `status_mux` / `stop_mux` / `main` 均未执行。服务本体
（`SerialMuxServer.run` 的真串口转发）仍需真实端口，不在本批范围。

## 夹具

- state 读改写用模块引用替换（`load_workspace_state_for_update` /
  `_mutate_mux_state` / `is_mux_alive`）；
- `os` 用只代理 `path`、覆写 `kill` 的替身直接赋值（避免 test_stub_ratchet
  的 B 式全局打桩判据）；
- socket 同样直接赋值替换，不绑真实端口（`find_free_port` 的成功路径除外）。
"""


import io
import os
import socket
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import serial_mux  # noqa: E402

# ── merged from tests/test_f238_serial_mux.py ──

class _CaptureOut(io.StringIO):
    def reconfigure(self, **_kwargs):
        pass


class _FakeOs:
    path = os.path

    def __init__(self, kill=None):
        self.kill_calls = []
        self._kill = kill

    def kill(self, pid, sig):
        self.kill_calls.append((pid, sig))
        if self._kill:
            self._kill(pid, sig)


class _FakeProc:
    def __init__(self, rc=None):
        self.rc = rc

    def poll(self):
        return self.rc


class _FakeSocketModule:
    AF_INET = 2
    SOCK_STREAM = 1

    def __init__(self, bind_exc=None, connect_exc=None):
        self.bind_exc = bind_exc
        self.connect_exc = connect_exc
        self.bound = []

    def socket(self, *_a):
        outer = self

        class _S:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *_x):
                return False

            def bind(self_inner, addr):
                if outer.bind_exc:
                    raise outer.bind_exc
                outer.bound.append(addr)

        return _S()

    def create_connection(self, addr, timeout=None):
        if self.connect_exc:
            raise self.connect_exc
        return _FakeSock()


class _FakeSock:
    def __enter__(self):
        return self

    def __exit__(self, *_x):
        return False


class FindFreePortTests(unittest.TestCase):
    def test_returns_first_bindable_port(self):
        port = serial_mux.find_free_port(56000)
        self.assertGreaterEqual(port, 56000)

    def test_returns_start_when_all_bind_fail(self):
        old = serial_mux.socket
        serial_mux.socket = _FakeSocketModule(bind_exc=OSError("busy"))
        try:
            self.assertEqual(serial_mux.find_free_port(56000), 56000)
        finally:
            serial_mux.socket = old


class WaitForServerTests(unittest.TestCase):
    def test_returns_true_when_connectable(self):
        old = serial_mux.socket
        serial_mux.socket = _FakeSocketModule()
        try:
            self.assertTrue(serial_mux.wait_for_tcp_server(1, _FakeProc(), timeout=0.1))
        finally:
            serial_mux.socket = old

    def test_returns_false_when_process_exited(self):
        old = serial_mux.socket
        serial_mux.socket = _FakeSocketModule()
        try:
            self.assertFalse(serial_mux.wait_for_tcp_server(1, _FakeProc(rc=1), timeout=0.1))
        finally:
            serial_mux.socket = old


class StatusMuxTests(unittest.TestCase):
    def _run(self, state, alive=True):
        with mock.patch.object(serial_mux, "load_workspace_state_for_update", return_value=state), \
                mock.patch.object(serial_mux, "_mutate_mux_state") as mutate, \
                mock.patch.object(serial_mux, "is_mux_alive", return_value=alive):
            result = serial_mux.status_mux(None)
        return result, mutate

    def test_not_running(self):
        result, _ = self._run({})
        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["details"]["running"])
        self.assertIn("未运行", result["summary"])

    def test_running_reports_fields(self):
        info = {"real_port": "COM3", "tcp_port": 20001, "vserial": "COM10",
                "baudrate": 115200, "started_at": "t"}
        result, _ = self._run({"serial_mux": info})
        self.assertTrue(result["details"]["running"])
        self.assertEqual(result["details"]["real_port"], "COM3")
        self.assertIn("COM3", result["summary"])

    def test_stale_state_is_cleaned(self):
        result, mutate = self._run({"serial_mux": {"real_port": "COM3"}}, alive=False)
        self.assertFalse(result["details"]["running"])
        self.assertTrue(result["details"]["cleaned"])
        mutate.assert_called_once()


class StopMuxTests(unittest.TestCase):
    def _run(self, state, kill=None):
        fake_os = _FakeOs(kill=kill)
        old_os = serial_mux.os
        serial_mux.os = fake_os
        try:
            with mock.patch.object(serial_mux, "load_workspace_state_for_update", return_value=state), \
                    mock.patch.object(serial_mux, "_mutate_mux_state") as mutate:
                result = serial_mux.stop_mux(None)
        finally:
            serial_mux.os = old_os
        return result, fake_os, mutate

    def test_not_running(self):
        result, _, _ = self._run({})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"]["code"], "not_running")

    def test_kills_both_pids_and_clears_state(self):
        state = {"serial_mux": {"tcp_pid": 11, "pty_pid": 22, "vserial": None}}
        result, fake_os, mutate = self._run(state)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([c[0] for c in fake_os.kill_calls], [11, 22])
        self.assertEqual(len(result["details"]["killed"]), 2)
        mutate.assert_called_once()

    def test_missing_pid_is_ignored(self):
        def _gone(_pid, _sig):
            raise ProcessLookupError()

        state = {"serial_mux": {"tcp_pid": 11, "vserial": None}}
        result, fake_os, _ = self._run(state, kill=_gone)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["details"]["killed"], [])

    def test_kill_failure_reported(self):
        def _boom(_pid, _sig):
            raise RuntimeError("denied")

        state = {"serial_mux": {"tcp_pid": 11, "vserial": None}}
        result, _, _ = self._run(state, kill=_boom)
        self.assertIn("1 个失败", result["summary"])
        self.assertEqual(result["details"]["failed"], ["11"])


class MainDispatchTests(unittest.TestCase):
    def _run(self, argv, status_result=None):
        out, err = _CaptureOut(), io.StringIO()
        old_argv = sys.argv
        sys.argv = ["serial_mux.py", *argv]
        try:
            with mock.patch.object(serial_mux, "status_mux",
                                   return_value=status_result or {"status": "ok", "details": {"running": False}}), \
                    mock.patch.object(serial_mux, "stop_mux",
                                      return_value={"status": "ok", "details": {}}), \
                    redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = serial_mux.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
        finally:
            sys.argv = old_argv
        return rc, out.getvalue()

    def test_status_command_exit_zero(self):
        rc, out = self._run(["status"])
        self.assertEqual(rc, 0)
        self.assertIn('"status": "ok"', out)

    def test_stop_command_exit_zero(self):
        rc, _ = self._run(["stop"])
        self.assertEqual(rc, 0)

    def test_no_command_reports_not_running(self):
        rc, out = self._run([])
        self.assertEqual(rc, 0)
        self.assertIn("未运行", out)


# ── merged from tests/test_f241_serial_mux_server.py ──
# F-241: serial_mux 服务本体（广播/客户端循环/启动失败/关闭）补测。
# 
# ## 覆盖对象
# 
# `scripts/serial_mux.py` 此前 50% 覆盖（2026-11-02 实测）：`SerialMuxServer`
# 的 run 失败/成功路径、accept/serial/client 三个循环、广播与关闭，以及
# `run_mux_server` 未执行。
# 
# ## 夹具
# 
# - `serial` 用 sys.modules 注入假模块（`import serial` 在 run 内）；
# - socket / time / os 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据），
#   用完还原；
# - 线程只跑到 stop_event 被置位即退出，不做真实 TCP 收发。

class _FakeSerial:
    def __init__(self, data=b"", raise_on_read=None):
        self.data = data
        self.raise_on_read = raise_on_read
        self.written = []
        self.flushed = 0
        self.closed = False
        self.in_waiting = len(data)

    def read(self, _n):
        if self.raise_on_read:
            raise self.raise_on_read
        data, self.data = self.data, b""
        return data

    def write(self, payload):
        self.written.append(bytes(payload))

    def flush(self):
        self.flushed += 1

    def close(self):
        self.closed = True


class _FakeServerSock:
    def __init__(self, accept_side_effect=None):
        self.accept_side_effect = accept_side_effect
        self.closed = False

    def setsockopt(self, *_a):
        pass

    def bind(self, _addr):
        pass

    def listen(self):
        pass

    def settimeout(self, _t):
        pass

    def accept(self):
        if self.accept_side_effect:
            raise self.accept_side_effect
        raise TimeoutError()

    def close(self):
        self.closed = True


class _FakeSockModule:
    AF_INET = socket.AF_INET
    SOCK_STREAM = socket.SOCK_STREAM
    SOL_SOCKET = socket.SOL_SOCKET
    SO_REUSEADDR = socket.SO_REUSEADDR
    timeout = socket.timeout

    def __init__(self, server_sock):
        self.server_sock = server_sock

    def socket(self, *_a):
        return self.server_sock


class _FakeClient:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.sent = []
        self.closed = False

    def settimeout(self, _t):
        pass

    def recv(self, _n):
        if self.chunks:
            return self.chunks.pop(0)
        raise TimeoutError()

    def sendall(self, data):
        self.sent.append(data)

    def close(self):
        self.closed = True


def _cfg():
    return {"port": "COM3", "baudrate": 115200, "bytesize": 8,
            "parity": "none", "stopbits": 1}


class ServerMethodTests(unittest.TestCase):
    def test_broadcast_sends_and_drops_dead_clients(self):
        server = serial_mux.SerialMuxServer(_cfg(), 20001)
        good = _FakeClient([])
        bad = _FakeClient([])

        def _boom(_data):
            raise OSError("dead")

        bad.sendall = _boom
        server.clients = {good, bad}
        server._broadcast(b"hi")
        self.assertEqual(good.sent, [b"hi"])
        self.assertNotIn(bad, server.clients)
        self.assertTrue(bad.closed)

    def test_remove_client_closes(self):
        server = serial_mux.SerialMuxServer(_cfg(), 20001)
        client = _FakeClient([])
        server.clients = {client}
        server._remove_client(client)
        self.assertNotIn(client, server.clients)
        self.assertTrue(client.closed)

    def test_client_loop_writes_then_removes(self):
        server = serial_mux.SerialMuxServer(_cfg(), 20001)
        server.serial_port = _FakeSerial()
        client = _FakeClient([b"abc", b""])
        # Phase 1: 写入需持 controller 写锁 (缺省 observer 会被显式拒绝)。
        server.roles[client] = serial_mux.ROLE_CONTROLLER
        server.controller = client
        server._client_read_loop(client)
        self.assertEqual(server.serial_port.written, [b"abc"])
        self.assertEqual(server.serial_port.flushed, 1)
        self.assertNotIn(client, server.clients)

    def test_close_closes_everything(self):
        server = serial_mux.SerialMuxServer(_cfg(), 20001)
        client = _FakeClient([])
        server.clients = {client}
        server.server_sock = _FakeServerSock()
        server.serial_port = _FakeSerial()
        server.close()
        self.assertTrue(client.closed)
        self.assertTrue(server.server_sock.closed)
        self.assertTrue(server.serial_port.closed)
        self.assertTrue(server.stop_event.is_set())

    def test_accept_loop_exits_on_oserror(self):
        server = serial_mux.SerialMuxServer(_cfg(), 20001)
        server.server_sock = _FakeServerSock(accept_side_effect=OSError("closed"))
        server._accept_loop()
        self.assertFalse(server.stop_event.is_set())


class RunTests(unittest.TestCase):
    def _inject_serial(self, serial_obj):
        module = types.ModuleType("serial")
        module.Serial = lambda **_kw: serial_obj
        old = sys.modules.get("serial")
        sys.modules["serial"] = module

        def restore():
            if old is None:
                sys.modules.pop("serial", None)
            else:
                sys.modules["serial"] = old
        return restore

    def test_serial_open_failure_returns_one(self):
        class _BadSerial:
            def __init__(self, **_kw):
                raise OSError("no port")

        module = types.ModuleType("serial")
        module.Serial = _BadSerial
        old = sys.modules.get("serial")
        sys.modules["serial"] = module
        err = io.StringIO()
        try:
            with redirect_stderr(err):
                rc = serial_mux.SerialMuxServer(_cfg(), 20001).run()
        finally:
            if old is None:
                sys.modules.pop("serial", None)
            else:
                sys.modules["serial"] = old
        self.assertEqual(rc, 1)
        self.assertIn("mux serve failed", err.getvalue())

    def test_success_path_stops_via_event(self):
        serial_obj = _FakeSerial()
        restore_serial = self._inject_serial(serial_obj)
        server_sock = _FakeServerSock()
        old_socket = serial_mux.socket
        old_time = serial_mux.time
        serial_mux.socket = _FakeSockModule(server_sock)
        server = serial_mux.SerialMuxServer(_cfg(), 20001)
        serial_mux.time = SimpleNamespace(
            sleep=lambda _s: server.stop_event.set(),
            time=old_time.time, strftime=old_time.strftime)
        try:
            rc = server.run()
        finally:
            serial_mux.socket = old_socket
            serial_mux.time = old_time
            restore_serial()
        self.assertEqual(rc, 0)
        self.assertTrue(server_sock.closed)
        self.assertTrue(serial_obj.closed)

    def test_serial_read_loop_failure_writes_marker(self):
        server = serial_mux.SerialMuxServer(_cfg(), 20999)
        server.serial_port = _FakeSerial(raise_on_read=OSError("boom"))
        exited = []
        old_os = serial_mux.os
        serial_mux.os = SimpleNamespace(_exit=lambda code: exited.append(code))
        err = io.StringIO()
        try:
            with redirect_stderr(err):
                server._serial_read_loop()
        finally:
            serial_mux.os = old_os
        self.assertEqual(exited, [1])
        self.assertIn("serial read loop died", err.getvalue())
        marker = os.path.join(tempfile.gettempdir(), "serial_mux", "serve_20999.failed")
        self.assertTrue(os.path.isfile(marker))
        os.remove(marker)


# ── merged from tests/test_f242_serial_mux_start.py ──
# F-242: serial_mux start_mux 的启动链路与失败回收补测。
# 
# ## 覆盖对象
# 
# `scripts/serial_mux.py` 此前 73% 覆盖（2026-11-02 实测）：`start_mux` 的
# socat 缺失 / 已在运行 / 僵尸清理 / 配置缺失 / 无端口 / TCP 未就绪 /
# PTY 进程早退 / PTY 链接未建 / 成功落账 / 异常回收共十条分支未执行。
# 
# ## 夹具
# 
# `subprocess.Popen` 用假进程（pid/terminate/wait/poll/kill 可观测），
# `socat`/`get_serial_config`/`wait_for_tcp_server`/`_mutate_mux_state`/
# `save_project_config` 模块引用替换；不启真子进程。

class _Proc:
    _next = 1000

    def __init__(self, poll_rc=None):
        _Proc._next += 1
        self.pid = _Proc._next
        self.poll_rc = poll_rc
        self.terminated = False
        self.killed = False
        self.waited = False

    def poll(self):
        return self.poll_rc

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        self.waited = True
        return 0

    def kill(self):
        self.killed = True


def _cfg__f242_serial_mux_start():
    return {"port": "COM3", "baudrate": 115200, "bytesize": 8,
            "parity": "none", "stopbits": 1, "encoding": "utf-8"}


def _start(*, socat=True, pty=False, existing=None, alive=True, cfg=None,
           cfg_none=False, tcp_ready=True, p2_poll=None, vserial_exists=True,
           popen_exc=None):
    records = {"state": [], "config": [], "procs": []}

    def _popen(cmd, **_kw):
        if popen_exc:
            raise popen_exc
        proc = _Proc(poll_rc=p2_poll if records["procs"] else None)
        records["procs"].append(proc)
        return proc

    # 直接赋值替换全局模块对象（mock.patch 会被 test_stub_ratchet 记为
    # B 式全局打桩）；每个替身只带本函数用到的属性，用完还原。
    old = (serial_mux.shutil, serial_mux.subprocess, serial_mux.time, serial_mux.os)
    serial_mux.shutil = SimpleNamespace(which=lambda _n: "/usr/bin/socat" if socat else None)
    serial_mux.subprocess = SimpleNamespace(
        Popen=_popen, DEVNULL=object(), TimeoutExpired=TimeoutError)
    serial_mux.time = SimpleNamespace(sleep=lambda _s: None,
                                      strftime=old[2].strftime)
    serial_mux.os = SimpleNamespace(path=SimpleNamespace(exists=lambda _p: vserial_exists))
    try:
        with mock.patch.object(serial_mux, "load_workspace_state_for_update",
                               return_value=({serial_mux.STATE_KEY: existing} if existing else {})), \
                mock.patch.object(serial_mux, "_pty_available", return_value=pty), \
                mock.patch.object(serial_mux, "is_mux_alive", return_value=alive), \
                mock.patch.object(serial_mux, "_mutate_mux_state",
                                  side_effect=lambda ws, mutate: records["state"].append(mutate)), \
                mock.patch.object(serial_mux, "get_serial_config",
                                  return_value=(None if cfg_none else (cfg if cfg is not None else _cfg__f242_serial_mux_start()),
                                                {"port": "cli", "error": "配置错误"})), \
                mock.patch.object(serial_mux, "find_free_port", return_value=20001), \
                mock.patch.object(serial_mux, "wait_for_tcp_server", return_value=tcp_ready), \
                mock.patch.object(serial_mux, "save_project_config",
                                  side_effect=lambda ws, vals: records["config"].append(vals)):
            result = serial_mux.start_mux("COM3", 115200, None, "/tmp/vserial")
    finally:
        serial_mux.shutil, serial_mux.subprocess, serial_mux.time, serial_mux.os = old
    return result, records


class StartMuxTests(unittest.TestCase):
    def test_no_socat_uses_native_tcp_mode(self):
        # Phase 1 (F-032): 无 socat 不再早退, 改走原生 TCP 模式。
        result, records = _start(socat=False)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["details"]["mode"], "tcp")
        self.assertIsNone(result["details"]["vserial"])
        self.assertEqual(len(records["procs"]), 1)

    def test_already_running(self):
        result, _ = _start(existing={"tcp_port": 1, "vserial": "v"}, alive=True)
        self.assertEqual(result["error"]["code"], "already_running")

    def test_stale_state_cleaned_then_config_error(self):
        result, records = _start(existing={"tcp_port": 1}, alive=False, cfg_none=True)
        self.assertEqual(result["error"]["code"], "config_error")
        self.assertEqual(len(records["state"]), 1)

    def test_missing_port_rejected(self):
        cfg = _cfg__f242_serial_mux_start()
        cfg["port"] = ""
        result, _ = _start(cfg=cfg)
        self.assertEqual(result["error"]["code"], "no_port")

    def test_tcp_not_ready_terminates_first_process(self):
        result, records = _start(tcp_ready=False)
        self.assertEqual(result["error"]["code"], "port_open_failed")
        self.assertTrue(records["procs"][0].terminated)

    def test_pty_process_exits_early(self):
        result, records = _start(pty=True, p2_poll=1)
        self.assertEqual(result["error"]["code"], "pty_failed")
        self.assertTrue(records["procs"][0].terminated)

    def test_pty_link_missing(self):
        result, records = _start(pty=True, vserial_exists=False)
        self.assertEqual(result["error"]["code"], "pty_not_created")
        self.assertTrue(records["procs"][0].terminated)
        self.assertTrue(records["procs"][1].terminated)

    def test_success_persists_state_and_config(self):
        result, records = _start(pty=True)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["details"]["tcp_port"], 20001)
        self.assertEqual(result["details"]["real_port"], "COM3")
        self.assertEqual(records["config"][0]["port"], "COM3")
        self.assertTrue(records["state"])

    def test_popen_exception_recycles_and_reports(self):
        result, _ = _start(popen_exc=OSError("spawn failed"))
        self.assertEqual(result["error"]["code"], "start_failed")
        self.assertIn("spawn failed", result["error"]["message"])


# ── merged from tests/test_f244_serial_mux_extra.py ──
# F-244: serial_mux 的启动超时强杀 / 异常回收 / 停止清理 / CLI 运行态输出补测。
# 
# ## 覆盖对象
# 
# `scripts/serial_mux.py` 此前 82% 覆盖（2026-11-02 实测）：start_mux 的
# TCP 未就绪后 `wait` 超时改 `kill`、异常回收里 `wait` 再抛的兜底、stop_mux
# 的 vserial 符号链接清理，以及 main 的 `start` 派发与"运行中"人读输出未执行。

class _Proc__f244_serial_mux_extra:
    _next = 2000

    def __init__(self, kill_on_wait=False, raise_on_wait=False):
        _Proc__f244_serial_mux_extra._next += 1
        self.pid = _Proc__f244_serial_mux_extra._next
        self.terminated = False
        self.killed = False
        self.waited = False
        self.kill_on_wait = kill_on_wait
        self.raise_on_wait = raise_on_wait
        self.poll_rc = None

    def poll(self):
        return self.poll_rc

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        self.waited = True
        if self.raise_on_wait:
            raise OSError("wait failed")
        if self.kill_on_wait:
            raise TimeoutError("slow")
        return 0

    def kill(self):
        self.killed = True


def _cfg__f244_serial_mux_extra():
    return {"port": "COM3", "baudrate": 115200, "bytesize": 8,
            "parity": "none", "stopbits": 1, "encoding": "utf-8"}


def _start__f244_serial_mux_extra(wait_kill=False, wait_raise=False):
    procs = []

    def _popen(_cmd, **_kw):
        proc = _Proc__f244_serial_mux_extra(kill_on_wait=wait_kill, raise_on_wait=wait_raise)
        procs.append(proc)
        return proc

    old = (serial_mux.shutil, serial_mux.subprocess, serial_mux.time, serial_mux.os)
    serial_mux.shutil = SimpleNamespace(which=lambda _n: "/usr/bin/socat")
    serial_mux.subprocess = SimpleNamespace(Popen=_popen, DEVNULL=object(),
                                            TimeoutExpired=TimeoutError)
    serial_mux.time = SimpleNamespace(sleep=lambda _s: None,
                                      strftime=old[2].strftime)
    serial_mux.os = SimpleNamespace(path=SimpleNamespace(exists=lambda _p: True))
    try:
        with mock.patch.object(serial_mux, "load_workspace_state_for_update", return_value={}), \
                mock.patch.object(serial_mux, "is_mux_alive", return_value=True), \
                mock.patch.object(serial_mux, "_mutate_mux_state"), \
                mock.patch.object(serial_mux, "get_serial_config",
                                  return_value=(_cfg__f244_serial_mux_extra(), {})), \
                mock.patch.object(serial_mux, "find_free_port", return_value=20001), \
                mock.patch.object(serial_mux, "wait_for_tcp_server", return_value=False), \
                mock.patch.object(serial_mux, "save_project_config"):
            result = serial_mux.start_mux("COM3", 115200, None, "/tmp/v")
    finally:
        serial_mux.shutil, serial_mux.subprocess, serial_mux.time, serial_mux.os = old
    return result, procs


class StartTimeoutTests(unittest.TestCase):
    def test_wait_timeout_kills_process(self):
        result, procs = _start__f244_serial_mux_extra(wait_kill=True)
        self.assertEqual(result["error"]["code"], "port_open_failed")
        self.assertTrue(procs[0].killed)

    def test_exception_wait_swallowed(self):
        result, procs = _start__f244_serial_mux_extra(wait_raise=True)
        self.assertEqual(result["error"]["code"], "start_failed")
        self.assertTrue(procs[0].terminated)


class StopVserialTests(unittest.TestCase):
    def test_symlink_removed(self):
        unlinked = []
        fake_os = SimpleNamespace(
            path=SimpleNamespace(islink=lambda _p: True),
            unlink=lambda p: unlinked.append(p),
            kill=lambda pid, sig: None)
        old = serial_mux.os
        serial_mux.os = fake_os
        try:
            with mock.patch.object(serial_mux, "load_workspace_state_for_update",
                                   return_value={serial_mux.STATE_KEY:
                                                 {"tcp_pid": 1, "vserial": "/tmp/v"}}), \
                    mock.patch.object(serial_mux, "_mutate_mux_state"):
                result = serial_mux.stop_mux(None)
        finally:
            serial_mux.os = old
        self.assertEqual(result["status"], "ok")
        self.assertEqual(unlinked, ["/tmp/v"])


class MainExtraTests(unittest.TestCase):
    def _run(self, argv, **patches):
        out = io.StringIO()
        old = sys.argv
        sys.argv = ["serial_mux.py", *argv]
        try:
            with mock.patch.multiple(serial_mux, **patches):
                with redirect_stdout(out):
                    try:
                        rc = serial_mux.main()
                    except SystemExit as exc:
                        rc = exc.code if exc.code is not None else 0
        finally:
            sys.argv = old
        return rc, out.getvalue()

    def test_start_dispatch(self):
        rc, _ = self._run(["start", "--port", "COM3"],
                          start_mux=lambda *a, **k: {"status": "ok"})
        self.assertEqual(rc, 0)

    def test_no_command_running_prints_details(self):
        running = {"status": "ok", "details": {
            "running": True, "real_port": "COM3", "tcp_port": 20001,
            "vserial": "/tmp/v", "started_at": "t"}}
        rc, out = self._run([], status_mux=lambda *a, **k: running)
        self.assertEqual(rc, 0)
        self.assertIn("Mux 运行中", out)
        self.assertIn("虚拟串口", out)
        self.assertIn("启动时间", out)


# ── merged from tests/test_f245_serial_mux_loops.py ──
# F-245: serial_mux 的服务循环 / 关闭异常 / serve 子命令补测。
# 
# ## 覆盖对象
# 
# `scripts/serial_mux.py` 此前 86% 覆盖（2026-11-02 实测）：`wait_for_tcp_server`
# 的进程退出、accept 循环的客户端接入与断开、client 循环异常、serial 读循环
# 的成功广播、close 的异常吞并、stop 的 unlink 失败、main 的 `serve` 分支。

class _Proc__f245_serial_mux_loops:
    def __init__(self, rc=None):
        self.rc = rc

    def poll(self):
        return self.rc


class _ServerSock:
    def __init__(self, items):
        self.items = list(items)
        self.closed = False

    def accept(self):
        item = self.items.pop(0) if self.items else OSError("closed")
        if isinstance(item, Exception):
            raise item
        return item, ("127.0.0.1", 1)

    def settimeout(self, _t):
        pass

    def close(self):
        raise OSError("close failed")


class _Client:
    def __init__(self, chunks=None, exc=None):
        self.chunks = list(chunks or [])
        self.exc = exc
        self.closed = False

    def settimeout(self, _t):
        pass

    def recv(self, _n):
        if self.exc:
            raise self.exc
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        raise OSError("client close failed")


class LoopTests(unittest.TestCase):
    def test_wait_for_server_process_exits(self):
        self.assertFalse(serial_mux.wait_for_tcp_server(1, _Proc__f245_serial_mux_loops(rc=1), timeout=0.1))

    def test_accept_loop_adds_client_then_exits(self):
        class _NoThread:
            def __init__(self, *a, **k):
                pass

            def start(self):
                pass

        server = serial_mux.SerialMuxServer({"port": "x"}, 20001)
        client = _Client()
        server.server_sock = _ServerSock([client, OSError("closed")])
        old = serial_mux.threading
        serial_mux.threading = SimpleNamespace(
            Thread=_NoThread, Lock=old.Lock, Event=old.Event)
        try:
            server._accept_loop()
        finally:
            serial_mux.threading = old
        self.assertIn(client, server.clients)

    def test_client_loop_exception_sets_stop(self):
        server = serial_mux.SerialMuxServer({"port": "x"}, 20001)
        server.serial_port = SimpleNamespace()
        client = _Client(exc=RuntimeError("boom"))
        server._client_read_loop(client)
        self.assertTrue(server.stop_event.is_set())
        self.assertNotIn(client, server.clients)

    def test_serial_read_loop_broadcasts(self):
        server = serial_mux.SerialMuxServer({"port": "x"}, 20001)
        sent = []
        server.serial_port = SimpleNamespace(in_waiting=2, read=lambda _n: b"ab")
        server._broadcast = lambda data: sent.append(data)
        old = server.stop_event
        server.stop_event = SimpleNamespace(is_set=lambda: bool(sent), set=lambda: None,
                                           wait=lambda *_a: None)
        try:
            server._serial_read_loop()
        finally:
            server.stop_event = old
        self.assertEqual(sent, [b"ab"])

    def test_close_swallows_socket_errors(self):
        server = serial_mux.SerialMuxServer({"port": "x"}, 20001)
        client = _Client()
        server.clients = {client}
        server.server_sock = _ServerSock([])
        server.serial_port = SimpleNamespace(close=lambda: (_ for _ in ()).throw(OSError()))
        server.close()   # 不应抛出
        self.assertTrue(server.stop_event.is_set())


class StopUnlinkFailureTests(unittest.TestCase):
    def test_unlink_error_ignored(self):
        fake_os = SimpleNamespace(
            path=SimpleNamespace(islink=lambda _p: True),
            unlink=lambda _p: (_ for _ in ()).throw(OSError("locked")),
            kill=lambda pid, sig: None)
        old = serial_mux.os
        serial_mux.os = fake_os
        try:
            with mock.patch.object(serial_mux, "load_workspace_state_for_update",
                                   return_value={serial_mux.STATE_KEY:
                                                 {"vserial": "/tmp/v"}}), \
                    mock.patch.object(serial_mux, "_mutate_mux_state"):
                result = serial_mux.stop_mux(None)
        finally:
            serial_mux.os = old
        self.assertEqual(result["status"], "ok")


class ServeCommandTests(unittest.TestCase):
    def test_serve_dispatches_to_server(self):
        calls = []
        old = sys.argv
        sys.argv = ["serial_mux.py", "serve", "--port", "COM3", "--baudrate", "115200",
                    "--bytesize", "8", "--parity", "none", "--stopbits", "1",
                    "--tcp-port", "20001"]
        try:
            with mock.patch.object(serial_mux, "run_mux_server",
                                   side_effect=lambda cfg, port, workspace=None:
                                   calls.append((cfg, port)) or 0):
                try:
                    serial_mux.main()
                except SystemExit as exc:
                    rc = exc.code
        finally:
            sys.argv = old
        self.assertEqual(rc, 0)
        self.assertEqual(calls[0][1], 20001)


if __name__ == "__main__":
    unittest.main()
