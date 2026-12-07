r"""capture_rtt 单元测试 (F-056) — RTT 时序的真单测（拆分前的盲区）.

拆分前 _step_capture_rtt 藏在 verify.py 里, socket/Popen 与编排逻辑纠缠,
只能靠 mock subprocess 隔山测 —— RTT 时序（本仓 F-003 级知识: rtt start 必须
在 resume+宽限之后, 防上一轮残留控制块造成假 PASS）从未被真实断言过。

注入方式: 不做构造注入, mock 本模块可见的共享模块对象——
  subprocess.Popen  → 假进程 (stderr 行可控, poll 可控)
  socket.create_connection → 按端口分发假 telnet (4444) / 假数据通道 (19021)
  time.sleep        → no-op (重试间隔/稳定期跳过, 时钟仍走真 time.time)
"""


import socket
import os
import sys
import unittest
from unittest import mock
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import capture_rtt  # noqa: E402

class _FakeTelnet:
    """假 telnet 会话: 记录发送的命令, 响应可编程"""

    def __init__(self, recorder, responses=None):
        self._recorder = recorder          # 跨连接共享的命令清单
        self._responses = list(responses or [])
        self._rx = [b"Open On-Chip Debugger > "]

    def recv(self, size):
        if self._rx:
            return self._rx.pop(0)
        if self._responses:
            return (self._responses.pop(0) + "\n> ").encode("utf-8")
        return b"> "

    def sendall(self, data):
        self._recorder.append(data.decode("utf-8").rstrip("\n"))

    def settimeout(self, t):
        pass

    def close(self):
        pass


class _FakeData:
    """假 RTT 数据通道: 先给一行正文, 之后一直超时"""

    def __init__(self):
        self._sent = False

    def recv(self, size):
        if not self._sent:
            self._sent = True
            return b"hello rtt\n"
        raise socket.timeout()

    def settimeout(self, t):
        pass

    def close(self):
        pass


class _FakeProc:
    """假 OpenOCD 进程: stderr 行可控, 存活状态可控"""

    def __init__(self, stderr_lines, alive=True):
        self.stderr = list(stderr_lines)
        self._alive = alive
        self.terminated = False

    def poll(self):
        return None if self._alive else 1

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0


_LISTEN = ["Info : Listening on port 4444 for telnet connections"]


class SequencingTests(unittest.TestCase):
    """时序钉: telnet 命令顺序是本仓 F-003 级知识, 逐条断言"""

    def test_rtt_command_order_and_data_path(self):
        telnet_sent = []
        popen_kwargs = []
        telnet = _FakeTelnet(telnet_sent)
        data = _FakeData()

        def fake_popen(cmd, **kwargs):
            popen_kwargs.append(kwargs)
            return _FakeProc(_LISTEN, alive=True)

        def fake_conn(address, timeout=None):
            return telnet if address[1] == 4444 else data

        with mock.patch.object(capture_rtt.subprocess, "Popen", fake_popen), \
                mock.patch.object(capture_rtt.socket, "create_connection", fake_conn), \
                mock.patch.object(capture_rtt.time, "sleep", lambda s: None):
            out = capture_rtt.step_capture_rtt(1, {}, workspace="W")

        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["_text"], "hello rtt\n")
        self.assertEqual(out["lines"], 1)
        # 时序钉: reset halt → resume → sleep 宽限 → rtt setup → rtt start
        # → polling_interval → server start（rtt start 在 resume 之后 = 防陈旧控制块假 PASS）
        self.assertEqual(telnet_sent[:7], [
            "reset halt", "resume", "sleep 300",
            'rtt setup 0x20000000 2048 "SEGGER RTT"',
            "rtt start", "rtt polling_interval 10",
            "rtt server start 19021 0",
        ])
        # 成功路径 finally 对存活会话的礼貌清理 (原有行为): halt + shutdown
        self.assertEqual(telnet_sent[7:], ["halt", "shutdown"])
        # workspace 参数化: OpenOCD 子进程 cwd 必须是工程根
        self.assertEqual(popen_kwargs[0]["cwd"], "W")


class StallDetectionTests(unittest.TestCase):
    """2026-11-17: 采集只回 4 行却报 status=ok，我据此把固件误判成卡死。
    停顿必须显式出现在结果里，所以判据单独钉住（含边界）。"""

    def test_no_data_is_not_a_stall(self):
        self.assertEqual(capture_rtt._stall_seconds(None, 100.0, False), 0.0)

    def test_short_idle_below_threshold(self):
        self.assertEqual(capture_rtt._stall_seconds(100.0, 101.0, True), 0.0)

    def test_idle_above_threshold_reported(self):
        self.assertEqual(capture_rtt._stall_seconds(100.0, 103.4, True), 3.4)

    def test_threshold_boundary_inclusive(self):
        self.assertEqual(capture_rtt._stall_seconds(100.0, 102.0, True), 2.0)

    def test_custom_threshold(self):
        self.assertEqual(capture_rtt._stall_seconds(100.0, 100.5, True, threshold=0.5), 0.5)

    def test_poll_interval_is_fast(self):
        # 环指针死锁的缓解手段: 轮询必须明显快于固件写满 512B 环的速度
        self.assertLessEqual(capture_rtt._RTT_POLL_INTERVAL_MS, 20)


class FailurePathTests(unittest.TestCase):
    def test_control_block_not_found_is_not_retried(self):
        """控制块未找到 = 定性失败, 换会话也没用 → 恰好 1 次 spawn, 不空转"""
        telnet_sent = []
        popen_calls = []
        telnet = _FakeTelnet(telnet_sent,
                             responses=["Error: RTT control block not found"])
        proc = _FakeProc(_LISTEN, alive=True)

        with mock.patch.object(capture_rtt.subprocess, "Popen",
                               lambda cmd, **kw: (popen_calls.append(cmd), proc)[1]), \
                mock.patch.object(capture_rtt.socket, "create_connection",
                                  lambda address, timeout=None: telnet), \
                mock.patch.object(capture_rtt.time, "sleep", lambda s: None):
            out = capture_rtt.step_capture_rtt(1, {}, workspace=None)

        self.assertEqual(out["status"], "error")
        self.assertEqual(out["error"], "rtt_control_block_not_found")
        self.assertEqual(len(popen_calls), 1, "定性失败不得空转重试")
        # 存活进程失败后必须走 halt+shutdown 礼貌清理
        self.assertIn("halt", telnet_sent)
        self.assertIn("shutdown", telnet_sent)
        self.assertTrue(proc.terminated)

    def test_critical_error_after_listen_retries_three_times(self):
        """监听先于适配器失败打印的场景: 3 次重试纪律 + 每次都清理"""
        telnet_sent = []
        popen_calls = []
        telnet = _FakeTelnet(telnet_sent)
        proc = _FakeProc(_LISTEN + ["Error: open failed"], alive=True)

        with mock.patch.object(capture_rtt.subprocess, "Popen",
                               lambda cmd, **kw: (popen_calls.append(cmd), proc)[1]), \
                mock.patch.object(capture_rtt.socket, "create_connection",
                                  lambda address, timeout=None: telnet), \
                mock.patch.object(capture_rtt.time, "sleep", lambda s: None):
            out = capture_rtt.step_capture_rtt(1, {}, workspace=None)

        self.assertEqual(out["status"], "error")
        self.assertIn("open failed", out["error"])
        self.assertEqual(len(popen_calls), 3, "ST-Link 竞态 3 重试纪律")
        self.assertEqual(telnet_sent.count("halt"), 3)
        self.assertEqual(telnet_sent.count("shutdown"), 3)
        self.assertTrue(proc.terminated)

    def test_two_arg_call_stays_compatible(self):
        """wire 钉: 旧 2 参调用形态 (workspace 缺省 None) 必须继续可用"""
        popen_kwargs = []

        with mock.patch.object(capture_rtt.subprocess, "Popen",
                               lambda cmd, **kw: (popen_kwargs.append(kw),
                                                  _FakeProc([], alive=False))[1]), \
                mock.patch.object(capture_rtt.time, "sleep", lambda s: None):
            out = capture_rtt.step_capture_rtt(1, {})

        self.assertEqual(out["status"], "error")
        self.assertIsNone(popen_kwargs[0]["cwd"])


class ReadUntilPromptTests(unittest.TestCase):
    def _sock(self, chunks):
        class _S:
            def __init__(self, chunks):
                self._chunks = list(chunks)

            def recv(self, size):
                if not self._chunks:
                    return b""
                c = self._chunks.pop(0)
                if isinstance(c, Exception):
                    raise c
                return c

            def settimeout(self, t):
                pass

        return _S(chunks)

    def test_prompt_mid_buffer(self):
        s = self._sock([b"Info : x\nok\n> "])
        self.assertEqual(capture_rtt._rtt_read_until_prompt(s), "Info : x\nok")

    def test_peer_close_returns_buffer(self):
        s = self._sock([b"partial"])
        self.assertEqual(capture_rtt._rtt_read_until_prompt(s), "partial")

    def test_timeout_returns_buffer(self):
        s = self._sock([b"partial", socket.timeout()])
        self.assertEqual(capture_rtt._rtt_read_until_prompt(s), "partial")


# ── merged from tests/test_f246_capture_rtt.py ──
# F-246: capture_rtt 的 cfg 失败 / 启动失败 / TCP 超时 / 收尾异常补测。
# 
# ## 覆盖对象
# 
# `capture_rtt` 90% 的尾部：`resolve_openocd_cfg` 非法、openocd 启动即退出、
# ready 超时、RTT TCP 连接超时、finally 里 telnet shutdown 抛 OSError。

class _Proc:
    def __init__(self, stderr_lines=(), poll_rc=None):
        self.stderr = iter(stderr_lines)
        self.poll_rc = poll_rc
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.poll_rc

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.killed = True


class CaptureRttFailureTests(unittest.TestCase):
    def _patch_common(self):
        return [
            mock.patch.object(capture_rtt, "resolve_openocd_cfg",
                              return_value={"interface": "i.cfg", "target": "t.cfg"}),
            mock.patch.object(capture_rtt, "load_machine",
                              return_value={"openocd_exe": "openocd"}),
        ]

    def test_invalid_cfg_returns_error(self):
        with mock.patch.object(capture_rtt, "resolve_openocd_cfg",
                               side_effect=capture_rtt.OpenocdCfgError("bad cfg")):
            result = capture_rtt.step_capture_rtt(1, {})
        self.assertEqual(result["status"], "error")
        self.assertIn("bad cfg", result["error"])

    def test_openocd_exits_during_startup(self):
        proc = _Proc(poll_rc=1)
        old_sub, old_sys, old_time = (capture_rtt.subprocess, capture_rtt.sys,
                                      capture_rtt.time)
        capture_rtt.subprocess = SimpleNamespace(
            Popen=lambda *a, **k: proc, DEVNULL=-1, PIPE=-2,
            CREATE_NEW_PROCESS_GROUP=1)
        capture_rtt.sys = SimpleNamespace(platform="linux")
        capture_rtt.time = SimpleNamespace(sleep=lambda _s: None,
                                           time=old_time.time)
        try:
            with mock.patch.object(capture_rtt, "resolve_openocd_cfg",
                                   return_value={"interface": "i", "target": "t"}), \
                    mock.patch.object(capture_rtt, "load_machine",
                                      return_value={"openocd_exe": "openocd"}):
                result = capture_rtt.step_capture_rtt(1, {"connect_timeout_s": 0.01})
        finally:
            capture_rtt.subprocess, capture_rtt.sys, capture_rtt.time = old_sub, old_sys, old_time
        self.assertEqual(result["status"], "error")
        self.assertIn("startup", result["error"])


# ── merged from tests/test_f245_tail2.py ──
# F-245: coverage_lint / capture_rtt / duration_profile 的边界分支补测。
# 
# ## 覆盖对象
# 
# - `coverage_lint`：非目录 scripts/tests、语法错脚本、coverage 包缺失、
#   analysis2 抛错/零语句文件、tests_dir 默认推断；
# - `capture_rtt._rtt_cleanup`：正常终止与超时强杀；
# - `duration_profile`：demo 文本路径与真实数据 warning 打印。

class RttCleanupTests(unittest.TestCase):
    def test_running_process_terminated(self):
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

        capture_rtt._rtt_cleanup(_Proc())
        self.assertEqual(calls, ["terminate", "wait"])

    def test_wait_timeout_kills(self):
        calls = []

        class _Proc:
            def poll(self):
                return None

            def terminate(self):
                calls.append("terminate")

            def wait(self, timeout=None):
                raise TimeoutError()

            def kill(self):
                calls.append("kill")

        capture_rtt._rtt_cleanup(_Proc())
        self.assertEqual(calls, ["terminate", "kill"])

    def test_none_is_noop(self):
        capture_rtt._rtt_cleanup(None)


if __name__ == "__main__":
    unittest.main()
