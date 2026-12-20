r"""Phase 2 三角色隔离 / 人工介入标记 / MCP actor 越权回归钉。

覆盖:
  1. ai / human / system 三角色 + 服务端独立 session_id;
  2. 每次串口写入的结构化审计 (session_id / actor / timestamp / sha256);
  3. 控制帧只回发送者, 不污染其他订阅者的输出流;
  4. 采集窗内 human 写入 → human_intervention / human_session_id;
  5. verify 把采集元数据提升到最终结果;
  6. MCP 参数层拒绝伪造 actor, 子进程环境强制 actor=ai。

纯 mock: 不碰真串口 / 不启真 TCP 服务。
"""
import json
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import esp_runtime  # noqa: E402
import mcp_server  # noqa: E402
import serial_mux  # noqa: E402
import verify  # noqa: E402


def _cfg():
    return {"port": "COM3", "baudrate": 115200, "bytesize": 8,
            "parity": "none", "stopbits": 1, "encoding": "utf-8"}


class _FakeSerial:
    def __init__(self):
        self.written = []

    def write(self, data):
        self.written.append(bytes(data))

    def flush(self):
        pass

    def close(self):
        pass


class _FakeClient:
    def __init__(self):
        self.sent = []

    def sendall(self, data):
        self.sent.append(bytes(data))

    def close(self):
        pass

    def text(self):
        return b"".join(self.sent).decode("utf-8", errors="replace")


def _hello(server, client, actor="human", role="observer"):
    server._handle_handshake(
        client,
        serial_mux.CONTROL_MAGIC
        + json.dumps({"role": role, "actor": actor}).encode("utf-8"))
    return server.sessions[client]


def _read_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


# ── 1. 角色 / session_id ──────────────────────────────────────────────────

class RoleSessionTests(unittest.TestCase):
    def _server(self, ws):
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001, workspace=ws)
        server.serial_port = _FakeSerial()
        return server

    def test_three_actors_get_independent_session_ids(self):
        ws = tempfile.mkdtemp(prefix="p2_roles_")
        server = self._server(ws)
        ids = {}
        for actor in ("ai", "human", "system"):
            client = _FakeClient()
            info = _hello(server, client, actor=actor)
            self.assertEqual(info["actor"], actor)
            self.assertTrue(info["session_id"])
            ids[actor] = info["session_id"]
        self.assertEqual(len(set(ids.values())), 3)

    def test_invalid_actor_is_denied(self):
        server = self._server(tempfile.mkdtemp(prefix="p2_bad_"))
        client = _FakeClient()
        server._handle_handshake(
            client, serial_mux.CONTROL_MAGIC + b'{"role":"controller","actor":"root"}')
        self.assertIn("hello_denied", client.text())
        self.assertIn("bad_actor", client.text())
        self.assertNotIn(client, server.sessions)

    def test_hello_ack_carries_session_id(self):
        server = self._server(tempfile.mkdtemp(prefix="p2_ack_"))
        client = _FakeClient()
        info = _hello(server, client, actor="ai")
        self.assertIn(info["session_id"], client.text())


# ── 2. 写入审计 ───────────────────────────────────────────────────────────

class WriteAuditTests(unittest.TestCase):
    def test_accepted_write_records_actor_session_and_digest(self):
        ws = tempfile.mkdtemp(prefix="p2_audit_")
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001, workspace=ws)
        server.serial_port = _FakeSerial()
        client = _FakeClient()
        info = _hello(server, client, actor="human", role="controller")
        server._write_from_client(client, b"abc")

        records = _read_jsonl(os.path.join(
            ws, ".workbench", "logs", "serial", "write_audit.jsonl"))
        rec = records[-1]
        self.assertTrue(rec["accepted"])
        self.assertEqual(rec["actor"], "human")
        self.assertEqual(rec["session_id"], info["session_id"])
        self.assertEqual(rec["bytes"], 3)
        self.assertEqual(len(rec["sha256"]), 64)
        self.assertIn("ts", rec)
        self.assertIn("epoch", rec)

    def test_rejected_write_is_audited_without_serial_write(self):
        ws = tempfile.mkdtemp(prefix="p2_rej_")
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001, workspace=ws)
        server.serial_port = _FakeSerial()
        client = _FakeClient()
        info = _hello(server, client, actor="ai", role="observer")
        server._write_from_client(client, b"nope")

        self.assertEqual(server.serial_port.written, [])
        rec = _read_jsonl(os.path.join(
            ws, ".workbench", "logs", "serial", "write_audit.jsonl"))[-1]
        self.assertFalse(rec["accepted"])
        self.assertEqual(rec["reason"], "not_controller")
        self.assertEqual(rec["session_id"], info["session_id"])

    def test_session_open_and_close_are_audited(self):
        ws = tempfile.mkdtemp(prefix="p2_sess_")
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001, workspace=ws)
        client = _FakeClient()
        info = _hello(server, client, actor="human")
        server._remove_client(client)
        records = _read_jsonl(os.path.join(
            ws, ".workbench", "logs", "serial", "session_audit.jsonl"))
        events = [r["event"] for r in records]
        self.assertIn("session_open", events)
        self.assertIn("session_close", events)
        self.assertTrue(all(r["session_id"] == info["session_id"] for r in records))


# ── 3. 输出流隔离 ─────────────────────────────────────────────────────────

class OutputIsolationTests(unittest.TestCase):
    def test_control_event_reaches_only_the_sender(self):
        server = serial_mux.SerialMuxServer(_cfg(), tcp_port=20001)
        server.serial_port = _FakeSerial()
        c1, c2 = _FakeClient(), _FakeClient()
        _hello(server, c1, actor="human", role="controller")
        _hello(server, c2, actor="ai", role="observer")
        c1.sent.clear()
        c2.sent.clear()

        server._write_from_client(c2, b"x")   # c2 非持锁 → 只回 c2
        self.assertIn("write_rejected", c2.text())
        self.assertEqual(c1.text(), "")


# ── 4. 采集窗人工介入 ─────────────────────────────────────────────────────

class _MuxSerial:
    def __init__(self, lines, session_id="cap123"):
        ack = (b'\x00LYNX1 {"event":"hello","role":"observer","actor":"system",'
               b'"session_id":"' + session_id.encode() + b'"}\n')
        self.queue = [ack] + list(lines)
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


class HumanInterventionTests(unittest.TestCase):
    def _run_capture(self, ws, *, human=False):
        serial_mod = types.SimpleNamespace(
            SerialException=Exception,
            serial_for_url=lambda url: _MuxSerial([b"TICK 1\n"]),
        )
        if human:
            log = os.path.join(ws, ".workbench", "logs", "serial",
                               "write_audit.jsonl")
            os.makedirs(os.path.dirname(log), exist_ok=True)
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "ts": "2026-12-14T10:00:00.000+08:00",
                    "epoch": time.time() + 0.05, "session_id": "hum456",
                    "actor": "human", "role": "controller",
                    "accepted": True, "bytes": 4, "sha256": "x" * 64,
                }) + "\n")
        with mock.patch.object(esp_runtime, "get_matching_mux_info",
                               return_value={"tcp_port": 20001,
                                             "real_port": "COM3"}), \
             mock.patch.object(esp_runtime, "resolve_port",
                               return_value={"port": "COM3"}), \
             mock.patch.dict(sys.modules, {"serial": serial_mod}):
            return esp_runtime.step_capture_uart(
                0.1, {"port": "COM3", "baudrate": 115200, "reset": "none",
                      "settle_sec": 0}, ws)

    def test_human_write_in_window_marks_intervention(self):
        ws = tempfile.mkdtemp(prefix="p2_hum_")
        out = self._run_capture(ws, human=True)
        self.assertEqual(out["status"], "ok", out)
        self.assertTrue(out["human_intervention"])
        self.assertEqual(out["human_session_id"], "hum456")
        self.assertEqual(out["capture_session_id"], "cap123")

    def test_no_human_write_leaves_flag_false(self):
        ws = tempfile.mkdtemp(prefix="p2_nohum_")
        out = self._run_capture(ws, human=False)
        self.assertFalse(out["human_intervention"])
        self.assertNotIn("human_session_id", out)

    def test_verify_propagates_capture_metadata(self):
        result = {"steps": {"capture": {"human_intervention": True,
                                        "human_session_id": "hum456"}}}
        verify._propagate_capture_metadata(result)
        self.assertTrue(result["human_intervention"])
        self.assertEqual(result["human_session_id"], "hum456")


# ── 5. MCP actor 越权 ─────────────────────────────────────────────────────

class McpActorGuardTests(unittest.TestCase):
    def _project(self):
        ws = tempfile.mkdtemp(prefix="p2_mcp_")
        os.makedirs(os.path.join(ws, ".workbench"))
        with open(os.path.join(ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"toolkit_min_version": "0.1"}, fh)
        return ws

    def test_forged_human_actor_is_rejected(self):
        ws = self._project()
        with self.assertRaises(mcp_server.McpToolError) as ctx:
            mcp_server.plan_tool_call(
                "run_verify", {"project": ws, "actor": "human"})
        self.assertIn("actor", str(ctx.exception))

    def test_even_ai_actor_argument_is_rejected(self):
        ws = self._project()
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server.plan_tool_call(
                "run_verify", {"project": ws, "actor": "ai"})

    def test_validate_param_rejects_actor(self):
        with self.assertRaises(mcp_server.McpToolError):
            mcp_server._validate_param(
                "run_verify", "actor", ("string", None, None, "x"), "human")

    def test_serial_status_is_registered_readonly(self):
        tool = mcp_server._TOOL_REGISTRY["serial_status"]
        self.assertEqual(tool["fixed_flags"], ["status"])
        # F-283 清理: actor 由 run_planned_call 全局注入 EMBEDDED_TOOLKIT_ACTOR,
        # 注册表不再保留未消费的 forced_actor 键。
        self.assertNotIn("forced_actor", tool)

    def test_serial_status_plan_uses_workspace_flag(self):
        ws = self._project()
        plan = mcp_server.plan_tool_call("serial_status", {"project": ws})
        self.assertIn("status", plan["argv"])
        self.assertIn("--workspace", plan["argv"])
        self.assertEqual(plan["argv"][plan["argv"].index("--workspace") + 1], ws)

    def test_child_process_env_forces_ai_actor(self):
        calls = {}

        def fake_run(argv, **kwargs):
            calls["env"] = kwargs.get("env")
            return types.SimpleNamespace(returncode=0, stdout='{"status":"ok"}',
                                         stderr="")

        plan = {"argv": ["x"], "stdin_text": None, "cwd": None, "timeout": 5}
        with mock.patch.object(mcp_server, "subprocess",
                               types.SimpleNamespace(
                                   run=fake_run, DEVNULL=object(),
                                   TimeoutExpired=TimeoutError)):
            out = mcp_server.run_planned_call(plan)
        self.assertTrue(out["ok"])
        self.assertEqual(calls["env"]["EMBEDDED_TOOLKIT_ACTOR"], "ai")


if __name__ == "__main__":
    unittest.main()
