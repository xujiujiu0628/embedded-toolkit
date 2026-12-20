r"""F-282~F-284 代码审查回归钉 (握手抗噪 / 并发锁 / 审计顺序 / 元数据传播 / 安装标记 / 脱敏边界)。

覆盖:
  1. hello_session 跳过非 CONTROL_MAGIC 噪声行, 仅噪声时按总超时失败;
  2. 并发 controller 申请只授予一个 (原子选主);
  3. 断线 _enter_read_only 与并发写不抛 AssertionError;
  4. 串口 write() 失败记 accepted=False / reason=write_error;
  5. _append_jsonl 并发写不交错;
  6. esp_runtime mux 分支检查 hello 失败 / 过滤控制帧 / 采集窗起点后移;
  7. verify 顶层传播 human_write_count 与 capture_session_id;
  8. 半成品工具链目录不命中缓存;
  9. 同秒默认诊断包文件名不覆盖;
 10. 用户名脱敏边界不误伤普通英文词与字段名。
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import diag_bundle  # noqa: E402
import esp_runtime  # noqa: E402
import serial_mux  # noqa: E402
import serial_runtime  # noqa: E402
import toolchain_selfcheck as ts  # noqa: E402
import verify  # noqa: E402


def _cfg():
    return {"port": "COM3", "baudrate": 115200, "bytesize": 8,
            "parity": "none", "stopbits": 1, "encoding": "utf-8"}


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


def _hello(server, client, actor="ai", role="controller"):
    server._handle_handshake(
        client,
        serial_mux.CONTROL_MAGIC
        + json.dumps({"role": role, "actor": actor}).encode("utf-8"))
    return server.sessions[client]


def _read_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ── 1. hello_session 抗 RX 噪声 ───────────────────────────────────────────

class _LineSerial:
    def __init__(self, lines):
        self.lines = list(lines)
        self.timeout = None
        self.written = []
        self.flushed = 0

    def write(self, data):
        self.written.append(bytes(data))

    def flush(self):
        self.flushed += 1

    def readline(self):
        return self.lines.pop(0) if self.lines else b""


class HelloNoiseTests(unittest.TestCase):
    def test_skips_non_magic_noise_until_ack(self):
        ack = (serial_runtime.CONTROL_MAGIC
               + json.dumps({"event": "hello", "role": "observer",
                             "actor": "ai", "session_id": "s9"}).encode("utf-8")
               + b"\n")
        ser = _LineSerial([b"BOOT ok\n", b"TICK 1\n", ack])
        out = serial_runtime.hello_session(ser, actor="ai", timeout=0.5)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["session_id"], "s9")

    def test_only_noise_fails_by_total_timeout(self):
        ser = _LineSerial([b"noise\n"] * 1000)
        out = serial_runtime.hello_session(ser, timeout=0.05)
        self.assertFalse(out["ok"])
        self.assertEqual(out["code"], "mux_handshake_failed")
        self.assertIn("超时", out["error"])


# ── 2. 并发选主 / 断线写竞态 / 审计顺序 ──────────────────────────────────

class _BarrierServer(serial_mux.SerialMuxServer):
    """两个线程在选主临界区前对齐; controller 首次读取时短暂让出。"""

    def __init__(self, *args, **kwargs):
        self._controller_value = None
        self._first_read = threading.Event()
        self._release = threading.Event()
        self._barrier = threading.Barrier(2)
        super().__init__(*args, **kwargs)

    @property
    def controller(self):
        value = self._controller_value
        if value is None and not self._first_read.is_set():
            self._first_read.set()
            self._release.wait(timeout=0.2)
        return value

    @controller.setter
    def controller(self, value):
        self._controller_value = value

    def _ensure_session(self, client):
        try:
            self._barrier.wait(timeout=1.0)
        except threading.BrokenBarrierError:
            pass
        return super()._ensure_session(client)


class SerialMuxLockingTests(unittest.TestCase):
    def _server(self, ws=None, cls=serial_mux.SerialMuxServer):
        server = cls(_cfg(), tcp_port=20001, workspace=ws)
        server.serial_port = _FakeSerial()
        return server

    def test_concurrent_controller_requests_grant_exactly_one(self):
        server = self._server(cls=_BarrierServer)
        c1, c2 = _FakeClient(), _FakeClient()
        errors = []

        def run(client):
            try:
                server._handle_handshake(
                    client, serial_mux.CONTROL_MAGIC
                    + b'{"role":"controller","actor":"ai"}')
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=run, args=(c,))
                   for c in (c1, c2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(errors, [])
        texts = [c1.text(), c2.text()]
        hellos = [t for t in texts if '"event": "hello"' in t]
        denied = [t for t in texts if "controller_busy" in t]
        self.assertEqual(len(hellos), 1, texts)
        self.assertEqual(len(denied), 1, texts)
        controllers = [c for c, r in server.roles.items()
                       if r == serial_mux.ROLE_CONTROLLER]
        self.assertEqual(controllers, [server.controller])

    def test_enter_read_only_between_checks_does_not_assert(self):
        ws = tempfile.mkdtemp(prefix="rev_race_")
        server = self._server(ws=ws)
        port = server.serial_port
        client = _FakeClient()
        _hello(server, client, actor="ai", role="controller")
        real_audit = server._audit_write

        def audit_then_unplug(session, data, *, accepted, reason=None):
            real_audit(session, data, accepted=accepted, reason=reason)
            if accepted:
                server._enter_read_only(RuntimeError("unplugged"))

        server._audit_write = audit_then_unplug
        server._write_from_client(client, b"abc")   # 旧代码在此 AssertionError
        self.assertIsNone(server.serial_port)
        self.assertTrue(port.closed)
        self.assertEqual(server.session_state, serial_mux.SESSION_READ_ONLY)

    def test_write_when_port_already_cleared_is_rejected(self):
        ws = tempfile.mkdtemp(prefix="rev_cleared_")
        server = self._server(ws=ws)
        client = _FakeClient()
        _hello(server, client, actor="ai", role="controller")
        server.serial_port = None
        server._write_from_client(client, b"late")
        records = _read_jsonl(os.path.join(
            ws, ".workbench", "logs", "serial", "write_audit.jsonl"))
        self.assertFalse(records[-1]["accepted"])
        self.assertEqual(records[-1]["reason"], "session_read_only")
        self.assertIn("session_read_only", client.text())

    def test_serial_write_error_is_audited_rejected(self):
        ws = tempfile.mkdtemp(prefix="rev_werr_")
        server = self._server(ws=ws)

        class _BoomSerial(_FakeSerial):
            def write(self, _data):
                raise OSError("port gone")

        server.serial_port = _BoomSerial()
        client = _FakeClient()
        _hello(server, client, actor="human", role="controller")
        server._write_from_client(client, b"abc")
        records = _read_jsonl(os.path.join(
            ws, ".workbench", "logs", "serial", "write_audit.jsonl"))
        rec = records[-1]
        self.assertFalse(rec["accepted"])
        self.assertEqual(rec["reason"], "write_error")
        self.assertEqual(rec["actor"], "human")
        self.assertIn("write_error", client.text())

    def test_concurrent_audit_appends_stay_valid_jsonl(self):
        ws = tempfile.mkdtemp(prefix="rev_audit_")
        server = self._server(ws=ws)
        errors = []

        def writer(n):
            try:
                for i in range(10):
                    server._append_jsonl("x.jsonl", {"n": n, "i": i})
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(n,))
                   for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(errors, [])
        path = server._audit_path("x.jsonl")
        records = _read_jsonl(path)
        self.assertEqual(len(records), 40)


# ── 3. esp_runtime mux 分支 ───────────────────────────────────────────────

class _MuxLineSerial:
    def __init__(self, lines):
        self.queue = list(lines)
        self.timeout = None
        self.dtr = None
        self.rts = None
        self.closed = False

    def write(self, _data):
        pass

    def flush(self):
        pass

    def readline(self):
        return self.queue.pop(0) if self.queue else b""

    def close(self):
        self.closed = True


def _hello_ack(session_id="cap123", role="observer"):
    return (serial_runtime.CONTROL_MAGIC
            + json.dumps({"event": "hello", "role": role, "actor": "system",
                          "session_id": session_id}).encode("utf-8")
            + b"\n")


class EspMuxCaptureFixTests(unittest.TestCase):
    def _run(self, ws, ser, *, hello=None, timeout_s=0.05, fake_time=None):
        serial_mod = types.SimpleNamespace(
            SerialException=Exception,
            serial_for_url=lambda url: ser,
        )
        patches = [
            mock.patch.object(esp_runtime, "get_matching_mux_info",
                              return_value={"tcp_port": 20001,
                                            "real_port": "COM3"}),
            mock.patch.object(esp_runtime, "resolve_port",
                              return_value={"port": "COM3"}),
            mock.patch.dict(sys.modules, {"serial": serial_mod}),
        ]
        if hello is not None:
            patches.append(mock.patch.object(esp_runtime, "hello_session",
                                             hello))
        if fake_time is not None:
            patches.append(mock.patch.object(esp_runtime, "time", fake_time))
        for p in patches:
            p.start()
        try:
            return esp_runtime.step_capture_uart(
                timeout_s, {"port": "COM3", "baudrate": 115200,
                            "reset": "none", "settle_sec": 0}, ws)
        finally:
            for p in reversed(patches):
                p.stop()

    def test_control_frames_are_filtered_from_text(self):
        ws = tempfile.mkdtemp(prefix="rev_filt_")
        ser = _MuxLineSerial([
            _hello_ack(),
            serial_runtime.CONTROL_MAGIC + b'{"event":"session_closed"}\n',
            b"BOOT ok\n",
        ])
        out = self._run(ws, ser)
        self.assertEqual(out["status"], "ok", out)
        self.assertIn("BOOT ok", out["_text"])
        self.assertNotIn("LYNX1", out["_text"])
        self.assertNotIn("session_closed", out["_text"])

    def test_hello_failure_returns_error_and_closes_port(self):
        ws = tempfile.mkdtemp(prefix="rev_hfail_")
        ser = _MuxLineSerial([])
        out = self._run(ws, ser, hello=lambda *a, **k: {
            "ok": False, "code": "controller_busy", "error": "busy"})
        self.assertEqual(out["status"], "error")
        self.assertIn("mux 握手失败", out["error"])
        self.assertIn("controller_busy", out["error"])
        self.assertTrue(ser.closed)

    def test_window_start_recorded_after_hello(self):
        ws = tempfile.mkdtemp(prefix="rev_win_")
        ser = _MuxLineSerial([_hello_ack()])
        ticks = iter([100.0, 200.0, 300.0, 400.0, 500.0, 600.0])
        fake_time = types.SimpleNamespace(time=lambda: next(ticks))
        out = self._run(ws, ser, timeout_s=0, fake_time=fake_time)
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["capture_window"]["start_epoch"], 200.0)


# ── 4. verify 元数据传播 ──────────────────────────────────────────────────

class VerifyMetadataFixTests(unittest.TestCase):
    def test_propagates_write_count_and_capture_session(self):
        result = {"steps": {"capture": {
            "human_intervention": True, "human_session_id": "hum456",
            "human_write_count": 3, "capture_session_id": "cap123"}}}
        verify._propagate_capture_metadata(result)
        self.assertTrue(result["human_intervention"])
        self.assertEqual(result["human_session_id"], "hum456")
        self.assertEqual(result["human_write_count"], 3)
        self.assertEqual(result["capture_session_id"], "cap123")

    def test_absent_optional_keys_not_invented(self):
        result = {"steps": {"capture": {"human_intervention": False}}}
        verify._propagate_capture_metadata(result)
        self.assertNotIn("human_write_count", result)
        self.assertNotIn("capture_session_id", result)


# ── 5. toolchain_selfcheck 安装标记 ───────────────────────────────────────

def _make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ToolchainMarkerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="rev_tc_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.src = _make_zip(os.path.join(self.root, "demo.zip"),
                             {"bin/demo": "MZ"})

    def _spec(self):
        return {"name": "demo-tool", "version": "1.2.3",
                "url": "https://example.invalid/demo.zip",
                "sha256": _sha256(self.src), "archive": "zip",
                "bin_subdir": "bin"}

    def test_partial_dest_without_marker_is_not_cached(self):
        spec = self._spec()
        dest = os.path.join(self.root, spec["name"], spec["version"])
        os.makedirs(dest)
        with open(os.path.join(dest, "leftover.txt"), "w",
                  encoding="utf-8") as fh:
            fh.write("half-installed")
        downloads = []

        def dl(url, path):
            downloads.append(url)
            shutil.copyfile(self.src, path)

        out = ts.install_toolchain(spec, root=self.root, download=dl)
        self.assertFalse(out["cached"])
        self.assertEqual(len(downloads), 1)
        self.assertTrue(os.path.isfile(os.path.join(out["dest"], ".installed")))
        self.assertFalse(os.path.exists(
            os.path.join(out["dest"], "leftover.txt")))

        out2 = ts.install_toolchain(
            spec, root=self.root,
            download=lambda u, d: self.fail("缓存命中不应重新下载"))
        self.assertTrue(out2["cached"])

    def test_sha256_file_comes_from_wb_common(self):
        import wb_common
        self.assertIs(ts.sha256_file, wb_common.sha256_file)


# ── 6. diag_bundle 脱敏边界与防覆盖 ───────────────────────────────────────

class DiagBundleFixTests(unittest.TestCase):
    def test_username_boundary_keeps_words_and_field_names(self):
        out = diag_bundle.redact_text(
            "device dev_mode /home/dev/proj user=dev",
            home="/nowhere", username="dev")
        self.assertIn("device", out)
        self.assertIn("dev_mode", out)
        self.assertIn("/home/<user>/proj", out)
        self.assertIn("user=<user>", out)
        out2 = diag_bundle.redact_text(
            "user_name userland name=user", home="/nowhere", username="user")
        self.assertIn("user_name", out2)
        self.assertIn("userland", out2)
        self.assertIn("name=<user>", out2)

    def test_same_second_default_output_gets_suffix(self):
        fake_home = tempfile.mkdtemp(prefix="rev_bundle_home_")
        self.addCleanup(shutil.rmtree, fake_home, True)
        ws = tempfile.mkdtemp(prefix="rev_bundle_ws_")
        self.addCleanup(shutil.rmtree, ws, True)
        fake_time = types.SimpleNamespace(strftime=lambda _fmt: "20261220-120000")
        missing = os.path.join(fake_home, "missing-machine.json")
        with mock.patch.dict(os.environ,
                             {"HOME": fake_home, "USERPROFILE": fake_home}), \
             mock.patch.object(diag_bundle, "time", fake_time), \
             mock.patch.object(diag_bundle, "board_from_workspace",
                               return_value=None):
            out1 = diag_bundle.build_bundle(
                {}, workspace=ws, machine_path=missing)
            out2 = diag_bundle.build_bundle(
                {}, workspace=ws, machine_path=missing)
        self.assertNotEqual(out1["path"], out2["path"])
        self.assertTrue(out1["path"].endswith(
            "doctor-20261220-120000.zip"))
        self.assertTrue(out2["path"].endswith(
            "doctor-20261220-120000-1.zip"))
        self.assertTrue(os.path.isfile(out1["path"]))
        self.assertTrue(os.path.isfile(out2["path"]))


if __name__ == "__main__":
    unittest.main()
