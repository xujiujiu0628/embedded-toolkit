"""Serial 多路复用管理 — 单串口读者 + TCP 广播 + 虚拟 PTY

限制 (F-032): PTY 虚拟串口层硬依赖 socat, 仅 Linux/macOS 可用 (apt/pacman 安装);
现阶段 mux 启动无条件先查 socat —— 无 socat (典型 Windows) 时 mux_start 体面
返回 socat_missing, 整体不可用。"单读者+TCP 广播与 PTY 解耦 (--no-pty)" 列为
后续增强, 未实现前勿按部分功能规划工作流。
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

# F-236: Python 3.11+ 的 -I 隐含 -P，脚本目录不再自动进 sys.path[0]；
# 显式自引导，隔离模式下也能解析同目录兄弟模块。
import sys as _sys
from pathlib import Path as _Path

_SCRIPTS_DIR = _Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in _sys.path:
    _sys.path.insert(0, str(_SCRIPTS_DIR))

from serial_runtime import (
    get_serial_config,
    hidden_subprocess_kwargs,  # F-133/i: Popen 控制台窗抑制 (经 serial_runtime 再导出)
    load_workspace_state_for_update,
    save_workspace_state,
    save_project_config,
    is_missing,
    is_mux_alive,
    make_result,
    output_json,
    release_control_lines,  # 2026-11-18: 开端口即释放 DTR/RTS (与 ESP/UART 采集链同口径)
    state_write_lock,  # F-127 (工单 P1-3): state 读改写锁
)
from wb_common import force_utf8_streams  # F-268: 统一 UTF-8 出口 (F-157 收编版)

DEFAULT_MUX_PORT = 20001
DEFAULT_VSERIAL_LINK = "/tmp/serial_mux_vserial"
STATE_KEY = "serial_mux"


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

    def __init__(self, config: dict, tcp_port: int):
        self.config = config
        self.tcp_port = tcp_port
        self.clients: set[socket.socket] = set()
        self.clients_lock = threading.Lock()
        self.serial_lock = threading.Lock()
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
                threading.Thread(target=self._client_read_loop, args=(client,), daemon=True).start()
            except socket.timeout:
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
        while not self.stop_event.is_set():
            try:
                data = client.recv(4096)
                if not data:
                    break
                with self.serial_lock:
                    assert self.serial_port is not None
                    self.serial_port.write(data)
                    self.serial_port.flush()
            except socket.timeout:
                continue
            except OSError:
                break
            except Exception:
                self.stop_event.set()
                break
        self._remove_client(client)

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


def run_mux_server(config: dict, tcp_port: int) -> int:
    return SerialMuxServer(config, tcp_port).run()


def start_mux(port: str, baudrate: int | None, workspace: str | None, vserial_link: str):
    """启动串口多路复用"""
    if not shutil.which("socat"):
        return make_result(
            success=False,
            action="mux_start",
            summary="socat 未安装",
            error={"code": "socat_missing",
                   "message": "mux 的 PTY 虚拟串口层依赖 socat (仅 Linux/macOS: "
                              "apt install socat / pacman -S socat); 现阶段无 socat "
                              "则整个 mux 不可用, Windows 不支持 (解耦为后续增强)"},
        )

    # 只读检查已运行的 mux (F-019: 后续可能清理保存, 用隔离加载防"损坏→覆写")
    existing = load_workspace_state_for_update(workspace).get(STATE_KEY)
    if existing:
        if is_mux_alive(existing):
            return make_result(
                success=False,
                action="mux_start",
                summary="Mux 已在运行",
                error={"code": "already_running", "message": f"Mux 已在运行 (TCP:{existing['tcp_port']}, PTY:{existing['vserial']})"},
                details=existing,
            )
        else:
            # 清理僵尸状态 (F-127: 持锁读最新再改, 不回滚他人条目)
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
    ]
    # Layer 2: TCP client → 虚拟 PTY (供 minicom)
    cmd2 = ["socat", "-d", "-d", f"PTY,link={vserial_link},raw,echo=0", f"TCP:127.0.0.1:{tcp_port}"]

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
        "tcp_port": tcp_port,
        "tcp_pid": p1.pid,
        "pty_pid": p2.pid,
        "vserial": vserial_link,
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

    return make_result(
        success=True,
        action="mux_start",
        summary=f"Mux 已启动: {real_port} -> TCP:{tcp_port} -> PTY:{vserial_link}",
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

    return make_result(
        success=True,
        action="mux_status",
        summary=f"Mux 运行中: {mux_info.get('real_port')} -> TCP:{mux_info.get('tcp_port')} -> PTY:{mux_info.get('vserial')}",
        details={
            "running": True,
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
        args = serve_parser.parse_args(sys.argv[2:])
        config = {
            "port": args.port,
            "baudrate": args.baudrate,
            "bytesize": args.bytesize,
            "parity": args.parity,
            "stopbits": args.stopbits,
        }
        sys.exit(run_mux_server(config, args.tcp_port))

    parser = argparse.ArgumentParser(
        description="Serial 多路复用管理",
        epilog=("平台限制 (F-032): PTY 虚拟串口层依赖 socat, 仅 Linux/macOS 可用; "
                "Windows 上 start 返回 socat_missing。verify 全链可直连物理串口, 不经 mux 层。"),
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
