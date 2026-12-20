"""Serial 多路复用管理 — 单串口读者 + TCP 广播 (+ 可选虚拟 PTY)

F-032 收口 (Phase 1): PTY 虚拟串口层仍依赖 socat (仅 Linux/macOS), 但 mux
本体不再依赖它 —— Windows / 无 socat 环境走**原生 TCP 模式** (`mode: "tcp"`),
`serial_*` 族经 `socket://127.0.0.1:<port>` 直连; 有 socat 的 POSIX 环境
保持 `mode: "pty"` 的旧行为 (TCP + PTY 双开口)。

会话角色 (Phase 1): 客户端缺省为 `observer` (只读订阅, 纯字节流兼容); 发送
`\\x00LYNX1 {"role":"controller"}\\n` 握手可申请独占写锁, 同一时刻仅一个
`controller`; 非持锁写入收到 `write_rejected` 事件帧 (不丢弃不静默)。
读循环死亡 → 会话不可逆 `read_only`, 广播带 ISO8601 时间戳的
`session_closed` 边界事件并落盘。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys

# F-236: Python 3.11+ 的 -I 隐含 -P，脚本目录不再自动进 sys.path[0]；
# 显式自引导，隔离模式下也能解析同目录兄弟模块。
import sys as _sys
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from pathlib import Path as _Path

_SCRIPTS_DIR = _Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in _sys.path:
    _sys.path.insert(0, str(_SCRIPTS_DIR))

from serial_runtime import (
    get_serial_config,
    hidden_subprocess_kwargs,  # F-133/i: Popen 控制台窗抑制 (经 serial_runtime 再导出)
    is_missing,
    is_mux_alive,
    load_workspace_state_for_update,
    make_result,
    output_json,
    release_control_lines,  # 2026-11-18: 开端口即释放 DTR/RTS (与 ESP/UART 采集链同口径)
    save_project_config,
    save_workspace_state,
    state_write_lock,  # F-127 (工单 P1-3): state 读改写锁
    workspace_root,  # Phase 2: 未显式给 workspace 时按 cwd 落审计
)
from wb_common import force_utf8_streams  # F-268: 统一 UTF-8 出口 (F-157 收编版)

DEFAULT_MUX_PORT = 20001
DEFAULT_VSERIAL_LINK = "/tmp/serial_mux_vserial"
STATE_KEY = "serial_mux"

# ── Phase 1: 会话角色 / 控制帧 ────────────────────────────────────────────
# 控制帧以 NUL 起头, 与固件正文 (printf 文本) 几乎不可能撞车; 纯字节流
# 订阅者 (serial_monitor/log/hex) 从不发送它, 故缺省即 observer 且零感知。
CONTROL_MAGIC = b"\x00LYNX1 "
ROLE_OBSERVER = "observer"
ROLE_CONTROLLER = "controller"
SESSION_OPEN = "open"
SESSION_READ_ONLY = "read_only"

# Phase 2: 三角色隔离 — 每次连接由服务端分配独立 session_id, 所有写入落审计。
ACTOR_AI = "ai"
ACTOR_HUMAN = "human"
ACTOR_SYSTEM = "system"
ACTORS = (ACTOR_AI, ACTOR_HUMAN, ACTOR_SYSTEM)


def now_iso_ms() -> str:
    """毫秒级 ISO8601 (审计用; 秒级 now_iso 不匹配采集窗边界)。"""
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def _pty_available() -> bool:
    """PTY 桥是否可用: 非 Windows 且装了 socat。"""
    return (not sys.platform.startswith("win")) and shutil.which("socat") is not None


def _mutate_mux_state(workspace, mutate) -> None:
    """workspace state 的持锁读改写 (F-127, 工单 P1-3)。

    旧版三处都是"取快照 → (慢副作用: 起子进程等数秒) → 用旧快照整体覆盖
    落盘"——期间的他人写入被静默回滚。本函数把 读→改→写 收进锁内且只
    紧邻执行, mutate 拿到的是最新 state。"""
    with state_write_lock(workspace):
        state = load_workspace_state_for_update(workspace)
        mutate(state)
        save_workspace_state(state, workspace)


def find_free_port(start: int = DEFAULT_MUX_PORT) -> int:
    """从 start 开始找空闲 TCP 端口"""
    for offset in range(100):
        port = start + offset
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def wait_for_tcp_server(port: int, process: subprocess.Popen, timeout: float = 2.0) -> bool:
    """等待后台 mux TCP 服务可连接。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return process.poll() is None


class SerialMuxServer:
    """单进程打开真实串口，并把 RX 广播给所有 TCP 客户端。"""

    def __init__(self, config: dict, tcp_port: int, workspace: str | None = None):
        self.config = config
        self.tcp_port = tcp_port
        self.workspace = workspace
        self.clients: set[socket.socket] = set()
        self.roles: dict[socket.socket, str] = {}
        self.sessions: dict[socket.socket, dict] = {}
        self.controller: socket.socket | None = None
        self.session_state = SESSION_OPEN
        self.closed_at: str | None = None
        self.clients_lock = threading.Lock()
        self.serial_lock = threading.Lock()
        self._audit_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.server_sock: socket.socket | None = None
        self.serial_port = None

    def run(self) -> int:
        try:
            import serial

            parity_map = {"none": "N", "even": "E", "odd": "O", "mark": "M", "space": "S"}
            self.serial_port = serial.Serial(
                port=self.config["port"],
                baudrate=self.config["baudrate"],
                bytesize=self.config["bytesize"],
                parity=parity_map.get(self.config.get("parity", "none"), "N"),
                stopbits=self.config["stopbits"],
                timeout=0.1,
            )
            release_control_lines(self.serial_port)
            self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_sock.bind(("127.0.0.1", self.tcp_port))
            self.server_sock.listen()
            self.server_sock.settimeout(0.2)
        except Exception as exc:
            print(f"mux serve failed: {exc}", file=sys.stderr)
            self.close()
            return 1

        signal.signal(signal.SIGINT, self._on_signal)
        signal.signal(signal.SIGTERM, self._on_signal)

        threads = [
            threading.Thread(target=self._accept_loop, daemon=True),
            threading.Thread(target=self._serial_read_loop, daemon=True),
        ]
        for thread in threads:
            thread.start()

        while not self.stop_event.is_set():
            time.sleep(0.2)

        self.close()
        return 0

    def _on_signal(self, sig, frame):
        self.stop_event.set()

    def _accept_loop(self):
        while not self.stop_event.is_set():
            try:
                assert self.server_sock is not None
                client, _addr = self.server_sock.accept()
                client.settimeout(0.2)
                with self.clients_lock:
                    self.clients.add(client)
                    self.roles.setdefault(client, ROLE_OBSERVER)
                self._ensure_session(client)
                threading.Thread(target=self._client_read_loop, args=(client,), daemon=True).start()
            except TimeoutError:
                continue
            except OSError:
                break

    def _serial_read_loop(self):
        while not self.stop_event.is_set():
            try:
                assert self.serial_port is not None
                size = max(1, getattr(self.serial_port, "in_waiting", 0) or 1)
                data = self.serial_port.read(size)
                if data:
                    self._broadcast(data)
            except Exception as exc:
                # F-097: 读循环死亡 = mux 整体失去 RX 能力, 必须留痕而非
                # 静默 set stop_event (旧行为: 父进程早已返回成功, 死因零
                # 记录 → 排障时 mux "看起来在跑" 实际哑了)。stderr 留痕 +
                # 失败现场文件, 退出码非 0。
                # Phase 1: 先把会话不可逆切到 READ_ONLY 并广播带时间戳的
                # 边界事件 (重连数据绝不混入旧会话), 再走既有死亡留痕。
                self._enter_read_only(exc)
                try:
                    print(f"serial_mux: serial read loop died: {exc}",
                          file=sys.stderr)
                    state_dir = Path(tempfile.gettempdir()) / "serial_mux"
                    state_dir.mkdir(exist_ok=True)
                    (state_dir / f"serve_{self.tcp_port}.failed").write_text(
                        f"{time.strftime('%Y-%m-%dT%H:%M:%S')}\n{exc}\n",
                        encoding="utf-8")
                except Exception:
                    pass
                self.stop_event.set()
                os._exit(1)

    def _client_read_loop(self, client: socket.socket):
        pending = b""
        handshake_done = False
        while not self.stop_event.is_set():
            try:
                data = client.recv(4096)
                if not data:
                    break
                if handshake_done:
                    self._write_from_client(client, data)
                    continue
                pending += data
                # 首字节不是 NUL → 纯字节流订阅者, 原样当写请求处理。
                if not pending.startswith(CONTROL_MAGIC[:1]):
                    handshake_done = True
                    chunk, pending = pending, b""
                    self._write_from_client(client, chunk)
                    continue
                if not (pending.startswith(CONTROL_MAGIC)
                        or CONTROL_MAGIC.startswith(pending[:len(CONTROL_MAGIC)])):
                    handshake_done = True
                    chunk, pending = pending, b""
                    self._write_from_client(client, chunk)
                    continue
                if not pending.startswith(CONTROL_MAGIC):
                    continue                      # 控制帧前缀未收全, 等下一片
                nl = pending.find(b"\n")
                if nl == -1:
                    if len(pending) > 8192:       # 防畸形长行, 按数据放行
                        handshake_done = True
                        chunk, pending = pending, b""
                        self._write_from_client(client, chunk)
                    continue
                line, rest = pending[:nl], pending[nl + 1:]
                self._handle_handshake(client, line)
                handshake_done = True
                pending = b""
                if rest:
                    self._write_from_client(client, rest)
            except TimeoutError:
                continue
            except OSError:
                break
            except Exception:
                self.stop_event.set()
                break
        self._remove_client(client)

    # ── Phase 1: 角色 / 控制帧 / 只读锁定 ────────────────────────────────

    def _send_event(self, client: socket.socket, event: dict) -> None:
        """向单个客户端发控制帧 (显式拒绝/握手回执), 失败即摘除。"""
        try:
            frame = (CONTROL_MAGIC
                     + json.dumps(event, ensure_ascii=False).encode("utf-8")
                     + b"\n")
            client.sendall(frame)
        except OSError:
            self._remove_client(client)

    def _handle_handshake(self, client: socket.socket, line: bytes) -> None:
        """解析 `\\x00LYNX1 {"role":...,"actor":...}` 握手; 缺省 observer/system。"""
        raw = line[len(CONTROL_MAGIC):] if line.startswith(CONTROL_MAGIC) else line
        try:
            req = json.loads(raw.decode("utf-8", errors="replace") or "{}")
        except ValueError:
            req = {}
        if not isinstance(req, dict):
            req = {}
        role = str(req.get("role") or ROLE_OBSERVER).strip().lower()
        actor = str(req.get("actor") or ACTOR_SYSTEM).strip().lower()
        if actor not in ACTORS:
            with self.clients_lock:
                state = self.session_state
            self._send_event(client, {
                "event": "hello_denied", "reason": "bad_actor",
                "actor": actor, "allowed": list(ACTORS),
                "state": state, "at": now_iso_ms()})
            return
        session = self._ensure_session(client)
        denied = None
        with self.clients_lock:
            session["actor"] = actor
            if role == ROLE_CONTROLLER:
                if self.controller is not None and self.controller is not client:
                    self.roles[client] = ROLE_OBSERVER
                    session["role"] = ROLE_OBSERVER
                    denied = {
                        "event": "hello_denied", "reason": "controller_busy",
                        "role": ROLE_OBSERVER, "actor": actor,
                        "session_id": session["session_id"],
                        "state": self.session_state, "at": now_iso_ms()}
                else:
                    self.controller = client
                    self.roles[client] = ROLE_CONTROLLER
                    session["role"] = ROLE_CONTROLLER
            else:
                self.roles[client] = ROLE_OBSERVER
                session["role"] = ROLE_OBSERVER
            ack = {
                "event": "hello", "role": self.roles[client], "actor": actor,
                "session_id": session["session_id"],
                "state": self.session_state, "tcp_port": self.tcp_port,
                "at": now_iso_ms()}
        if denied is not None:
            self._send_event(client, denied)
            return
        self._audit_session("session_hello", session)
        self._send_event(client, ack)

    def _write_from_client(self, client: socket.socket, data: bytes) -> None:
        """唯一写入口: 每次尝试都落审计; 只读/非持锁写入显式回帧。"""
        if not data:
            return
        session = self._ensure_session(client)
        with self.clients_lock:
            state = self.session_state
            closed_at = self.closed_at
            role = self.roles.get(client, ROLE_OBSERVER)
        if state != SESSION_OPEN:
            self._audit_write(session, data, accepted=False,
                              reason="session_read_only")
            self._send_event(client, {
                "event": "write_rejected", "reason": "session_read_only",
                "session_id": session["session_id"],
                "state": state,
                "at": closed_at or now_iso_ms()})
            return
        if role != ROLE_CONTROLLER:
            self._audit_write(session, data, accepted=False,
                              reason="not_controller")
            self._send_event(client, {
                "event": "write_rejected", "reason": "not_controller",
                "role": role, "session_id": session["session_id"],
                "state": state, "at": now_iso_ms()})
            return
        rejected = False
        write_error = None
        with self.serial_lock:
            # 断线竞态: _enter_read_only 可能在上面检查后置空 serial_port,
            # 持串口锁二次检查, 避免 AssertionError 或写已关闭句柄。
            with self.clients_lock:
                state = self.session_state
                closed_at = self.closed_at
            if state != SESSION_OPEN or self.serial_port is None:
                rejected = True
            else:
                try:
                    self.serial_port.write(data)
                    self.serial_port.flush()
                except OSError as exc:
                    write_error = exc
        if rejected:
            self._audit_write(session, data, accepted=False,
                              reason="session_read_only")
            self._send_event(client, {
                "event": "write_rejected", "reason": "session_read_only",
                "session_id": session["session_id"],
                "state": state,
                "at": closed_at or now_iso_ms()})
            return
        if write_error is not None:
            self._audit_write(session, data, accepted=False,
                              reason="write_error")
            self._send_event(client, {
                "event": "write_rejected", "reason": "write_error",
                "session_id": session["session_id"],
                "state": state, "error": str(write_error),
                "at": now_iso_ms()})
            return
        # 审计顺序: 写入成功后才记 accepted=True (失败不能污染 G2 人工干预账)。
        self._audit_write(session, data, accepted=True)

    # ── Phase 2: 会话与审计 ───────────────────────────────────────────────

    def _ensure_session(self, client: socket.socket) -> dict:
        """服务端分配独立 session_id; 首次见到的连接记 session_open。"""
        with self.clients_lock:
            session = self.sessions.get(client)
            if session is None:
                session = {
                    "session_id": uuid.uuid4().hex[:12],
                    "actor": ACTOR_SYSTEM,
                    "role": ROLE_OBSERVER,
                    "connected_at": now_iso_ms(),
                }
                self.sessions[client] = session
                created = True
            else:
                created = False
        if created:
            self._audit_session("session_open", session)
        return session

    def _audit_path(self, name: str) -> Path:
        if self.workspace:
            return (Path(self.workspace) / ".workbench" / "logs"
                    / "serial" / name)
        return Path(tempfile.gettempdir()) / "serial_mux" / name

    def _append_jsonl(self, name: str, record: dict) -> None:
        try:
            path = self._audit_path(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with self._audit_lock:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _audit_session(self, event: str, session: dict) -> None:
        self._append_jsonl("session_audit.jsonl", {
            "event": event, "ts": now_iso_ms(),
            "epoch": round(time.time(), 3),
            "session_id": session.get("session_id"),
            "actor": session.get("actor", ACTOR_SYSTEM),
            "role": session.get("role", ROLE_OBSERVER),
            "real_port": self.config.get("port"),
            "tcp_port": self.tcp_port,
        })

    def _audit_write(self, session: dict, data: bytes, *,
                     accepted: bool, reason: str | None = None) -> None:
        """所有向串口写入的字节载荷: session_id / actor / 时间戳 / 摘要。"""
        record = {
            "ts": now_iso_ms(),
            "epoch": round(time.time(), 3),
            "session_id": session.get("session_id"),
            "actor": session.get("actor", ACTOR_SYSTEM),
            "role": session.get("role", ROLE_OBSERVER),
            "accepted": bool(accepted),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "real_port": self.config.get("port"),
            "tcp_port": self.tcp_port,
        }
        if reason:
            record["reason"] = reason
        self._append_jsonl("write_audit.jsonl", record)

    def _enter_read_only(self, reason: BaseException) -> None:
        """物理串口断开 → 会话不可逆 READ_ONLY, 广播并落盘边界事件。"""
        with self.clients_lock:
            if self.session_state == SESSION_READ_ONLY:
                return
            self.session_state = SESSION_READ_ONLY
            self.closed_at = now_iso_ms()
            self.controller = None
            closed_at = self.closed_at
        event = {
            "event": "session_closed", "state": SESSION_READ_ONLY,
            "at": closed_at, "real_port": self.config.get("port"),
            "tcp_port": self.tcp_port, "reason": str(reason),
        }
        self._broadcast_event(event)
        self._persist_event(event)
        self._mark_state_closed()
        with self.serial_lock:
            ser, self.serial_port = self.serial_port, None
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass

    def _broadcast_event(self, event: dict) -> None:
        try:
            frame = (CONTROL_MAGIC
                     + json.dumps(event, ensure_ascii=False).encode("utf-8")
                     + b"\n")
        except Exception:
            return
        with self.clients_lock:
            clients = list(self.clients)
        dead = []
        for client in clients:
            try:
                client.sendall(frame)
            except OSError:
                dead.append(client)
        for client in dead:
            self._remove_client(client)

    def _persist_event(self, event: dict) -> None:
        """边界事件 append 到 JSONL (工程内优先, 否则系统临时目录)。"""
        self._append_jsonl("mux_events.jsonl", event)

    def _mark_state_closed(self) -> None:
        """把 state.json 的 serial_mux 会话标成 closed (有 workspace 才写)。"""
        if not self.workspace:
            return
        with self.clients_lock:
            closed_at = self.closed_at
        try:
            def _mut(s):
                info = s.get(STATE_KEY)
                if info:
                    info["state"] = "closed"
                    info["closed_at"] = closed_at
            _mutate_mux_state(self.workspace, _mut)
        except Exception:
            pass

    def _broadcast(self, data: bytes):
        dead = []
        with self.clients_lock:
            clients = list(self.clients)
        for client in clients:
            try:
                client.sendall(data)
            except OSError:
                dead.append(client)
        for client in dead:
            self._remove_client(client)

    def _remove_client(self, client: socket.socket):
        with self.clients_lock:
            self.clients.discard(client)
            self.roles.pop(client, None)
            session = self.sessions.pop(client, None)
            if self.controller is client:
                self.controller = None
        if session is not None:
            self._audit_session("session_close", session)
        try:
            client.close()
        except OSError:
            pass

    def close(self):
        self.stop_event.set()
        with self.clients_lock:
            clients = list(self.clients)
            self.clients.clear()
        for client in clients:
            try:
                client.close()
            except OSError:
                pass
        if self.server_sock is not None:
            try:
                self.server_sock.close()
            except OSError:
                pass
        if self.serial_port is not None:
            try:
                self.serial_port.close()
            except Exception:
                pass


def run_mux_server(config: dict, tcp_port: int,
                   workspace: str | None = None) -> int:
    return SerialMuxServer(config, tcp_port, workspace=workspace).run()


def start_mux(port: str, baudrate: int | None, workspace: str | None, vserial_link: str):
    """启动串口多路复用 (Phase 1: 无 socat → 原生 TCP 模式, 不再早退)。"""
    pty_mode = _pty_available()
    mode = "pty" if pty_mode else "tcp"
    # Phase 2: 审计文件必须与采集端 (verify) 落在同一 workspace —— 未显式
    # 指定时按 cwd 解析, 并显式传给 serve 子进程 (否则审计会落到临时目录)。
    effective_workspace = workspace
    if not effective_workspace:
        try:
            effective_workspace = str(workspace_root(None))
        except Exception:
            effective_workspace = None

    # 只读检查已运行的 mux (F-019: 后续可能清理保存, 用隔离加载防"损坏→覆写")
    existing = load_workspace_state_for_update(workspace).get(STATE_KEY)
    if existing:
        if is_mux_alive(existing):
            return make_result(
                success=False,
                action="mux_start",
                summary="Mux 已在运行",
                error={"code": "already_running", "message": f"Mux 已在运行 (TCP:{existing['tcp_port']}, PTY:{existing.get('vserial')})"},
                details=existing,
            )
        else:
            # 清理僵尸状态 (F-127: 持锁读最新再改, 不回滚他人条目)
            # Phase 1: PID 失效 / 探活失败 / 会话已 closed 都走这里。
            _mutate_mux_state(workspace, lambda s: s.pop(STATE_KEY, None))

    # 获取串口配置
    cfg, sources = get_serial_config(
        cli_port=port,
        cli_baudrate=baudrate,
        workspace=workspace,
    )

    if cfg is None:
        return make_result(
            success=False,
            action="mux_start",
            summary="无法获取串口配置",
            error={"code": "config_error", "message": sources.get("error", "配置错误")},
        )

    if is_missing(cfg["port"]):
        return make_result(
            success=False,
            action="mux_start",
            summary="未指定串口",
            error={"code": "no_port", "message": "请用 --port 指定串口"},
        )

    tcp_port = find_free_port()

    real_port = cfg["port"]

    # Layer 1: Python 后台进程独占真实串口，并向所有 TCP 客户端广播 RX。
    cmd1 = [
        sys.executable,
        str(Path(__file__).resolve()),
        "serve",
        "--port",
        real_port,
        "--baudrate",
        str(cfg["baudrate"]),
        "--bytesize",
        str(cfg["bytesize"]),
        "--parity",
        str(cfg["parity"]),
        "--stopbits",
        str(cfg["stopbits"]),
        "--tcp-port",
        str(tcp_port),
        "--mode",
        mode,
    ]
    if effective_workspace:
        cmd1.extend(["--workspace", str(Path(effective_workspace).resolve())])
    # Layer 2 (仅 pty 模式): TCP client → 虚拟 PTY (供 minicom)
    cmd2 = (["socat", "-d", "-d", f"PTY,link={vserial_link},raw,echo=0",
             f"TCP:127.0.0.1:{tcp_port}"] if pty_mode else None)

    try:
        # F-133/i: hidden_subprocess_kwargs — Windows 不弹控制台窗
        p1 = subprocess.Popen(cmd1, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,
                              **hidden_subprocess_kwargs())
        _mux_procs = [p1]
        if not wait_for_tcp_server(tcp_port, p1):
            # F-097: p1 已启动但起服务失败/超时 → 必须回收, 否则孤儿进程
            # 独占真实串口且无台账 (旧版直接 return)
            p1.terminate()
            try:
                p1.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p1.kill()
            return make_result(
                success=False,
                action="mux_start",
                summary=f"无法打开串口 {real_port}",
                error={"code": "port_open_failed", "message": f"串口 {real_port} 打开失败，请检查是否被占用"},
            )

        p2 = None
        if cmd2 is not None:
            p2 = subprocess.Popen(cmd2, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL,
                                  **hidden_subprocess_kwargs())
            _mux_procs.append(p2)
            time.sleep(0.3)
            if p2.poll() is not None:
                p1.terminate()
                p1.wait()
                return make_result(
                    success=False,
                    action="mux_start",
                    summary="无法创建虚拟串口",
                    error={"code": "pty_failed", "message": "虚拟 PTY 创建失败"},
                )

            if not os.path.exists(vserial_link):
                p1.terminate()
                p2.terminate()
                p1.wait()
                p2.wait()
                return make_result(
                    success=False,
                    action="mux_start",
                    summary="虚拟串口未创建",
                    error={"code": "pty_not_created", "message": f"PTY 链接 {vserial_link} 未创建"},
                )

    except Exception as e:
        # F-097: 异常路径同样回收已启动的子进程 (p2 可能尚未创建)
        for proc in locals().get("_mux_procs", []):
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                pass
        return make_result(
            success=False,
            action="mux_start",
            summary="启动失败",
            error={"code": "start_failed", "message": str(e)},
        )

    mux_info = {
        "mode": mode,
        "state": SESSION_OPEN,
        "tcp_port": tcp_port,
        "tcp_pid": p1.pid,
        "pty_pid": p2.pid if p2 is not None else None,
        "vserial": vserial_link if pty_mode else None,
        "real_port": real_port,
        "baudrate": cfg["baudrate"],
        "bytesize": cfg.get("bytesize", 8),
        "parity": cfg.get("parity", "none"),
        "stopbits": cfg.get("stopbits", 1),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }

    # 保存状态 (F-127: 持锁读最新再改——起子进程的数秒窗口里, 其他工具
    # 写入的条目不再被旧快照整体覆盖回滚)
    def _store(s):
        s[STATE_KEY] = mux_info
    _mutate_mux_state(workspace, _store)
    save_project_config(workspace, {
        "port": real_port,
        "baudrate": cfg["baudrate"],
        "bytesize": cfg.get("bytesize", 8),
        "parity": cfg.get("parity", "none"),
        "stopbits": cfg.get("stopbits", 1),
        "encoding": cfg.get("encoding", "utf-8"),
    })

    if pty_mode:
        summary = f"Mux 已启动: {real_port} -> TCP:{tcp_port} -> PTY:{vserial_link}"
    else:
        summary = f"Mux 已启动 (原生 TCP): {real_port} -> TCP:127.0.0.1:{tcp_port}"
    return make_result(
        success=True,
        action="mux_start",
        summary=summary,
        details=mux_info,
    )


def stop_mux(workspace: str | None = None):
    """停止串口多路复用"""
    mux_info = load_workspace_state_for_update(workspace).get(STATE_KEY)  # F-127: 只读检查

    if not mux_info:
        return make_result(
            success=False,
            action="mux_stop",
            summary="未找到运行中的 Mux",
            error={"code": "not_running", "message": "未找到运行中的串口多路复用"},
        )

    killed = []
    failed = []
    for pid_key in ("tcp_pid", "pty_pid"):
        pid = mux_info.get(pid_key)
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
                killed.append(pid)
            except ProcessLookupError:
                pass
            except Exception:
                failed.append(str(pid))

    # 清理残留的虚拟串口符号链接
    vserial = mux_info.get("vserial")
    if vserial and os.path.islink(vserial):
        try:
            os.unlink(vserial)
        except OSError:
            pass

    # 清理状态 (F-127: 持锁读最新再改)
    _mutate_mux_state(workspace, lambda s: s.pop(STATE_KEY, None))

    if failed:
        return make_result(
            success=True,
            action="mux_stop",
            summary=f"已终止 {len(killed)} 个进程，{len(failed)} 个失败",
            details={"killed": killed, "failed": failed, "vserial": mux_info.get("vserial")},
        )
    else:
        return make_result(
            success=True,
            action="mux_stop",
            summary=f"Mux 已停止 ({len(killed)} 个进程已终止)",
            details={"killed": killed, "vserial": mux_info.get("vserial")},
        )


def status_mux(workspace: str | None = None):
    """查询 mux 状态"""
    state = load_workspace_state_for_update(workspace)
    mux_info = state.get(STATE_KEY)

    if not mux_info:
        return make_result(
            success=True,
            action="mux_status",
            summary="Mux 未运行",
            details={"running": False},
        )

    alive = is_mux_alive(mux_info)
    if not alive:
        # 清理残留状态 (F-127: 持锁读最新再改, 不回滚他人条目)
        _mutate_mux_state(workspace, lambda s: s.pop(STATE_KEY, None))
        return make_result(
            success=True,
            action="mux_status",
            summary="Mux 已停止（清理残留状态）",
            details={"running": False, "cleaned": True},
        )

    mode = mux_info.get("mode") or ("pty" if mux_info.get("vserial") else "tcp")
    if mode == "pty":
        summary = (f"Mux 运行中: {mux_info.get('real_port')} -> "
                   f"TCP:{mux_info.get('tcp_port')} -> PTY:{mux_info.get('vserial')}")
    else:
        summary = (f"Mux 运行中 (原生 TCP): {mux_info.get('real_port')} -> "
                   f"TCP:127.0.0.1:{mux_info.get('tcp_port')}")
    return make_result(
        success=True,
        action="mux_status",
        summary=summary,
        details={
            "running": True,
            "mode": mode,
            "state": mux_info.get("state", SESSION_OPEN),
            "real_port": mux_info.get("real_port"),
            "tcp_port": mux_info.get("tcp_port"),
            "vserial": mux_info.get("vserial"),
            "baudrate": mux_info.get("baudrate"),
            "started_at": mux_info.get("started_at"),
        },
    )


def main():
    force_utf8_streams()  # F-268: argparse 之前切 UTF-8 (Windows 控制台 --help 乱码)
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve_parser = argparse.ArgumentParser(description="Serial mux 后台服务")
        serve_parser.add_argument("--port", required=True)
        serve_parser.add_argument("--baudrate", type=int, required=True)
        serve_parser.add_argument("--bytesize", type=int, required=True)
        serve_parser.add_argument("--parity", required=True)
        serve_parser.add_argument("--stopbits", type=int, required=True)
        serve_parser.add_argument("--tcp-port", type=int, required=True)
        serve_parser.add_argument("--mode", default="tcp", choices=("tcp", "pty"))
        serve_parser.add_argument("--workspace", default=None)
        args = serve_parser.parse_args(sys.argv[2:])
        config = {
            "port": args.port,
            "baudrate": args.baudrate,
            "bytesize": args.bytesize,
            "parity": args.parity,
            "stopbits": args.stopbits,
            "mode": args.mode,
        }
        sys.exit(run_mux_server(config, args.tcp_port,
                                workspace=args.workspace))

    parser = argparse.ArgumentParser(
        description="Serial 多路复用管理",
        epilog=("平台说明 (F-032 / Phase 1): Windows 或无 socat 环境走原生 TCP 模式 "
                "(serial_* 族经 socket://127.0.0.1:<port> 接入); 有 socat 的 POSIX "
                "环境额外创建 PTY。verify 全链可直连物理串口, 不经 mux 层。"),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", help="子命令")

    p_start = sub.add_parser("start", help="启动多路复用")
    p_start.add_argument("--port", help="真实串口号 (如 /dev/ttyUSB0)")
    p_start.add_argument("--baudrate", type=int, help="波特率")
    p_start.add_argument("--vserial", default=DEFAULT_VSERIAL_LINK, help=f"虚拟串口路径 (默认: {DEFAULT_VSERIAL_LINK})")
    p_start.add_argument("--workspace", help="工作区路径")

    sub.add_parser("stop", help="停止多路复用").add_argument("--workspace", help="工作区路径")

    sub.add_parser("status", help="查询多路复用状态").add_argument("--workspace", help="工作区路径")

    args = parser.parse_args()

    if args.command == "start":
        result = start_mux(args.port, args.baudrate, getattr(args, "workspace", None), args.vserial)
    elif args.command == "stop":
        result = stop_mux(getattr(args, "workspace", None))
    elif args.command == "status":
        result = status_mux(getattr(args, "workspace", None))
    else:
        result = status_mux()
        if result["details"].get("running"):
            print(f"Mux 运行中: {result['details']['real_port']} -> TCP:{result['details']['tcp_port']} -> PTY:{result['details']['vserial']}")
            print(f"  虚拟串口: {result['details']['vserial']}")
            print(f"  TCP 端口: {result['details']['tcp_port']}")
            print(f"  启动时间: {result['details']['started_at']}")
        else:
            print("Mux 未运行. 使用 'start --port <串口>' 启动")

    output_json(result)
    # F-120 (工单 P0-2): main 全程无退出码——start 失败 (socat 缺失/串口
    # 打不开/已运行) 也退 0。契约统一: status 决定退出码。
    sys.exit(0 if result.get("status") == "ok" else 1)


if __name__ == "__main__":
    main()
