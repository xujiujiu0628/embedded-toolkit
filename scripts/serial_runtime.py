"""serial skill 私有运行时工具。"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from runtime_common import (  # noqa: F401  (再导出: 保持 mod.X 调用面, F-029)
    # normalize_path 不并入: serial 自带独立契约 (可带 base、相对输入不 resolve), 见 F-029 T3 裁决
    # output_json 不并入: F-156 起 serial 族用本模块 buffer 直写规范版 (字节契约锁死)
    JSONCorruptError,
    _first_resolved,
    _serialize_state_value,
    hidden_subprocess_kwargs,  # F-133/i: serial_mux Popen 控制台窗抑制
    is_missing,
    load_json_file,
    load_json_strict,
    load_skill_section,
    load_workspace_state,
    load_workspace_state_for_update,
    now_iso,
    project_config_file,
    save_json_file,
    save_skill_section,
    state_write_lock,  # F-127 (工单 P1-3): serial_mux 读改写锁
    workspace_root,
)
from runtime_common import (
    make_result as _common_make_result,  # F-029 T3: serial 适配器转调目标
)
from runtime_common import (
    save_workspace_state as _common_save_workspace_state,  # F-029 T4: 序列化钩子绑定
)
from runtime_common import (
    update_state_entry as _common_update_state_entry,  # F-029 T4: 序列化钩子绑定
)

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_NAME = "serial"


def load_local_config() -> dict:
    """加载 TOOLKIT/config/serial.json（环境级配置）"""
    return load_json_file(SKILL_DIR / "config" / f"{SKILL_NAME}.json")


def save_local_config(data: dict) -> None:
    """保存环境级配置到 TOOLKIT/config/serial.json"""
    save_json_file(SKILL_DIR / "config" / f"{SKILL_NAME}.json", data)


def load_project_config(workspace: str | None = None) -> dict:
    """从 workspace/.workbench/config.json 读取本 skill 的工程级配置"""
    return load_skill_section(project_config_file(workspace), SKILL_NAME)


def save_project_config(workspace: str | None = None, values: dict | None = None) -> None:
    """写回工程级配置，只更新本 skill 的部分 (F-029 T5 薄壳)

    F-020: 配置损坏时拒绝写回 — 体在 runtime_common.save_skill_section。
    values=None 即 no-op 是 serial 家族独立契约 (wb/ocd 会建空段,
    test_runtime_contract.SaveProjectConfigNoneValuesTests 锁形, 勿'对齐')。"""
    if values is None:
        return
    save_skill_section(project_config_file(workspace), SKILL_NAME, values)


def save_workspace_state(state: dict, workspace: str | None = None) -> Path:
    """保存状态 (F-029 T4 薄壳): 序列化钩子同 wb (绝对路径→workspace 相对 POSIX)。"""
    return _common_save_workspace_state(state, workspace, serialize=_serialize_state_value)


def update_state_entry(category: str, record: dict, workspace: str | None = None) -> dict:
    """更新状态条目 (F-029 T4 薄壳): 共享层骨架 + 序列化钩子, 行为逐字节不变
    (原 F-019 隔离重建语义在骨架内)。"""
    return _common_update_state_entry(category, record, workspace,
                                      serialize=_serialize_state_value)


def normalize_path(value: str | None, base: str | Path | None = None) -> str:
    """路径规范化 — serial 独立契约 (F-029 T3 裁决): 相对输入不 resolve、可带
    base; 与 runtime_common.normalize_path (恒 resolve 绝对) 语义不等价,
    非超集非漏改, 勿'统一' (serial_log.py 等消费面依赖此形态)。"""
    if is_missing(value):
        return ""
    path = Path(str(value)).expanduser()
    if base and not path.is_absolute():
        path = Path(base) / path
    return str(path.resolve()) if path.is_absolute() else str(path)


def resolve_param(
    name: str,
    cli_value: Any = None,
    local_config: dict | None = None,
    local_keys: list[str] | None = None,
    project_config: dict | None = None,
    project_keys: list[str] | None = None,
    state: dict | None = None,
    state_keys: list[str] | None = None,
    default: Any = None,
) -> tuple[Any, str]:
    """统一参数解析，优先级: CLI > 环境级 > 工程级 > state > default

    serial 家族专属契约 (F-029 T5 裁决: 三份独立, 留本地不并): 位置参形态、
    local:/project:/state:/default 源标签直接进工具输出; 无 normalize、
    无 required 异常 (全 miss 返回 (None, ""))。wb/ocd 同名函数各是独立契约,
    见 test_runtime_contract.ResolveParamContractTests。"""
    if not is_missing(cli_value):
        return cli_value, "cli"

    if local_config and local_keys:
        value, key = _first_resolved(local_config, local_keys)
        if not is_missing(value):
            return value, f"local:{key}"

    if project_config and project_keys:
        value, key = _first_resolved(project_config, project_keys)
        if not is_missing(value):
            return value, f"project:{key}"

    if state and state_keys:
        value, key = _first_resolved(state, state_keys)
        if not is_missing(value):
            return value, f"state:{key}"

    if not is_missing(default):
        return default, "default"

    return None, ""


def parameter_context(name: str, value: Any, source: str) -> dict:
    """serial 家族独立契约 (F-029 裁决): 与 wb/ocd 同名异物 (入参/返回均
    不同形 — 本版是 name/value/source 三元组, 规范版是 provider context dict),
    非漏改, 勿'统一'。记录参数来源。"""
    return {"name": name, "value": value, "source": source}


def make_result(
    success: bool = True,
    action: str = "",
    summary: str = "",
    details: dict | None = None,
    error: dict | None = None,
) -> dict:
    """serial 家族入口签名 (F-029): success:bool 位置参冻结不变, 输出 status 族
    转调 runtime_common 规范实现。差异点按特征钉保留: 空 details **省略键**
    (规范版恒带), details/error **原样透传** (规范版走 compact_dict) —
    六个 serial 工具消费面字节兼容, 见 test_runtime_contract。"""
    result = _common_make_result(status="ok" if success else "error",
                                 action=action, summary=summary)
    result.pop("details")
    if details:
        result["details"] = details
    if error:
        result["error"] = error
    return result


def make_timing(start_time: float) -> dict:
    """serial 家族独立契约 (F-029 裁决): 与 wb/ocd 同名异物 — 本版收 epoch
    float 现算耗时, 规范版收 (started_at, elapsed_ms) 做格式化, 非漏改,
    勿'统一' (serial_monitor.py 消费面依赖本签名)。执行时间记录。"""
    elapsed = datetime.now().timestamp() - start_time
    return {
        "started_at": datetime.fromtimestamp(start_time).astimezone().isoformat(timespec="seconds"),
        "finished_at": now_iso(),
        "elapsed_ms": int(elapsed * 1000),
    }


def scan_serial_ports(filter_keyword: str | None = None) -> tuple[list[dict], str | None]:
    """扫描系统串口，返回 (ports, error)"""
    try:
        from serial.tools.list_ports import comports
    except ImportError:
        return [], "pyserial 未安装，请执行 pip install pyserial"

    # 加载 VID/PID -> 芯片名称映射
    chip_map = {}
    try:
        common_devices_path = SKILL_DIR / "data" / "common_devices.json"
        data = json.loads(common_devices_path.read_text(encoding="utf-8"))
        for entry in data.get("usb_serial_chips", []):
            key = (entry["vid"].upper(), entry["pid"].upper())
            chip_map[key] = entry["name"]
    except Exception:
        pass

    ports = []
    for p in sorted(comports(), key=lambda x: x.device):
        vid = f"{p.vid:04X}" if p.vid else ""
        pid = f"{p.pid:04X}" if p.pid else ""
        chip_name = chip_map.get((vid, pid), "")

        info = {
            "port": p.device,
            "description": p.description or "",
            "vid": vid,
            "pid": pid,
            "chip": chip_name,
            "serial_number": p.serial_number or "",
            "location": p.location or "",
        }

        if filter_keyword:
            text = " ".join(str(v) for v in info.values()).lower()
            if filter_keyword.lower() not in text:
                continue

        ports.append(info)

    return ports, None


def get_serial_config(
    cli_port: str | None = None,
    cli_baudrate: int | None = None,
    cli_bytesize: int | None = None,
    cli_parity: str | None = None,
    cli_stopbits: int | None = None,
    cli_encoding: str | None = None,
    cli_timeout: float | None = None,
    workspace: str | None = None,
) -> tuple[dict | None, dict]:
    """
    获取串口配置，按优先级解析参数。
    返回 (config_dict, sources_dict)；config_dict 可为 None (F-133/k:
    resolve_param 对全缺参数返回 None — 旧注解 tuple[dict, dict] 撒谎)。
    """
    proj_cfg = load_project_config(workspace)
    state = load_workspace_state(workspace)

    sources = {}

    # 解析各个参数
    port, src = resolve_param(
        "port", cli_port,
        project_config=proj_cfg, project_keys=["port"],
        state=state, state_keys=["last_serial_port"],
    )
    sources["port"] = src or "unknown"

    baudrate, src = resolve_param(
        "baudrate", cli_baudrate,
        project_config=proj_cfg, project_keys=["baudrate"],
        state=state, state_keys=["last_baudrate"],
        default=115200,
    )
    sources["baudrate"] = src or "default"

    bytesize, src = resolve_param(
        "bytesize", cli_bytesize,
        project_config=proj_cfg, project_keys=["bytesize"],
        default=8,
    )
    sources["bytesize"] = src or "default"

    parity, src = resolve_param(
        "parity", cli_parity,
        project_config=proj_cfg, project_keys=["parity"],
        default="none",
    )
    sources["parity"] = src or "default"

    stopbits, src = resolve_param(
        "stopbits", cli_stopbits,
        project_config=proj_cfg, project_keys=["stopbits"],
        default=1,
    )
    sources["stopbits"] = src or "default"

    encoding, src = resolve_param(
        "encoding", cli_encoding,
        project_config=proj_cfg, project_keys=["encoding"],
        default="utf-8",
    )
    sources["encoding"] = src or "default"

    timeout, src = resolve_param(
        "timeout_sec", cli_timeout,
        project_config=proj_cfg, project_keys=["timeout_sec"],
        default=1.0,
    )
    sources["timeout_sec"] = src or "default"

    # 如果没有指定 port，尝试扫描
    if is_missing(port):
        ports, err = scan_serial_ports()
        if err:
            return None, {"error": err}
        if len(ports) == 1:
            # 唯一候选，自动写入配置
            port = ports[0]["port"]
            sources["port"] = "auto_scan"
            save_project_config(workspace, {"port": port})
        elif len(ports) > 1:
            return None, {
                "error": "找到多个串口，请指定一个",
                "candidates": ports,
                "need_selection": True,
            }
        else:
            return None, {"error": "未找到可用串口"}

    log_dir, src = resolve_param(
        "log_dir", None,
        project_config=proj_cfg, project_keys=["log_dir"],
        default=".workbench/logs/serial",
    )
    sources["log_dir"] = src or "default"

    config = {
        "port": port,
        "baudrate": baudrate,
        "bytesize": bytesize,
        "parity": parity,
        "stopbits": stopbits,
        "encoding": encoding,
        "timeout_sec": timeout,
        "log_dir": log_dir,
    }

    return config, sources


_CLOSED_MUX_STATES = ("closed", "read_only", "read-only")


def _pid_alive(pid) -> bool:
    """PID 存活探测 (Windows 用 OpenProcess, 绝不 os.kill — F-117 同源)。"""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except (ProcessLookupError, PermissionError, OSError):
            return False
    try:
        import ctypes
        from ctypes import wintypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,
                                      False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def is_mux_alive(mux_info: dict) -> bool:
    """检查 mux 进程是否存活

    F-117 (工单 P0-1): Windows 上 os.kill(pid, 0) 不是探活——CPython 对非
    CTRL 类信号一律 TerminateProcess，会无条件杀掉被探测进程（PID 复用时
    还可能误杀无关进程）。改为 TCP 连通性探测：mux 本就是 127.0.0.1 上的
    TCP 服务，connect_ex 返回 0 即存活。POSIX 保留 os.kill(pid, 0)。
    两份拷贝中的 serial_mux 版本已删除，统一 import 本实现。

    Phase 1: `state=closed/read_only` 一律视为不可用 (触发 start/status 的
    僵尸清理); 原生 TCP 模式额外校验 tcp_pid 仍存活 (PID 失效但端口被复用
    时不误判为可用)。
    """
    if str(mux_info.get("state") or "").strip().lower() in _CLOSED_MUX_STATES:
        return False
    native = str(mux_info.get("mode") or "").strip().lower() == "tcp"
    if os.name == "nt":
        tcp_port = mux_info.get("tcp_port", 0)
        if not tcp_port:
            return False
        if native and not _pid_alive(mux_info.get("tcp_pid")):
            return False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(1.0)
                return s.connect_ex(("127.0.0.1", int(tcp_port))) == 0
        except OSError:
            return False
    pid_keys = ("tcp_pid",) if native else ("tcp_pid", "pty_pid")
    for pid_key in pid_keys:
        pid = mux_info.get(pid_key, 0)
        if not pid:
            return False
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError):
            return False
    return True


def get_mux_info(workspace: str | None = None) -> dict | None:
    """获取运行中的 mux 连接信息，未运行返回 None"""
    state = load_workspace_state(workspace)
    mux_info = state.get("serial_mux")
    if not mux_info:
        return None
    if not is_mux_alive(mux_info):
        # F-127 (工单 P1-3): 持锁读最新再改——旧版拿上面的快照直接 pop+覆盖,
        # 会回滚探测窗口内其他工具的写入
        with state_write_lock(workspace):
            state = load_workspace_state_for_update(workspace)
            state.pop("serial_mux", None)
            save_workspace_state(state, workspace)
        return None
    return mux_info


def _normalize_serial_port(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ""
    if os.name == "nt":
        return os.path.normcase(text)
    if text.startswith("/"):
        return os.path.realpath(text)
    return text


def config_matches_mux(config: dict, mux_info: dict) -> bool:
    """确认当前串口配置与运行中的 mux 指向同一串口。"""
    if _normalize_serial_port(config.get("port")) != _normalize_serial_port(mux_info.get("real_port")):
        return False

    checks = (
        ("baudrate", 115200),
        ("bytesize", 8),
        ("parity", "none"),
        ("stopbits", 1),
    )
    for key, default in checks:
        if str(config.get(key, default)).lower() != str(mux_info.get(key, default)).lower():
            return False
    return True


def get_matching_mux_info(config: dict, workspace: str | None = None) -> dict | None:
    """仅在 mux 与本次解析出的串口配置一致时返回 mux 信息。"""
    mux_info = get_mux_info(workspace)
    if mux_info and config_matches_mux(config, mux_info):
        return mux_info
    return None


def release_control_lines(ser) -> None:
    """开口后立即释放 DTR/RTS (与 esp_runtime._release_lines 同一口径)。

    pyserial 打开端口时默认断言 DTR/RTS; CH340/CP210x 的自动下载电路把
    这两条线的组合当成复位/进下载模式, 板子会静默停在复位里, 采集端看到
    "0 行"却像固件挂死。ESP 链 F-177 已堵, 通用 UART 采集链 (STM32/CH32)
    此前未堵——本函数是该链的单一出口。

    释放放在 open 之后而非构造参数: socket:// 等后端没有控制线, 设属性会
    抛异常, 这里吞掉 (与 esp 链同; 不支持控制线的桥本就无此问题)。
    """
    try:
        ser.dtr = False
        ser.rts = False
    except Exception:
        pass


def open_serial_port(config: dict, use_mux: bool = True):
    """根据配置打开串口连接。

    当 mux 运行且串口配置匹配时自动通过 socket:// 连接 TCP 端口，
    从而实现与 minicom 同时访问串口。
    use_mux=False 时跳过 mux 检测，直接打开真实串口。
    """
    import serial

    if use_mux:
        mux = get_matching_mux_info(config)
        if mux:
            url = f"socket://127.0.0.1:{mux['tcp_port']}"
            ser = serial.serial_for_url(url)
            ser.timeout = config.get("timeout_sec", 1.0)
            release_control_lines(ser)
            ser._serial_skill_using_mux = True
            return ser

    PARITY_MAP = {"none": "N", "even": "E", "odd": "O", "mark": "M", "space": "S"}
    parity = PARITY_MAP.get(config.get("parity", "none"), "N")

    ser = serial.Serial(
        port=config["port"],
        baudrate=config["baudrate"],
        bytesize=config["bytesize"],
        parity=parity,
        stopbits=config["stopbits"],
        timeout=config["timeout_sec"],
    )
    release_control_lines(ser)
    return ser


CONTROL_MAGIC = b"\x00LYNX1 "
MUX_ACTORS = ("ai", "human", "system")


def resolve_actor(default: str = "system") -> str:
    """解析本次进程的串口 actor: 环境变量优先 (MCP 通道注入 ai)。"""
    value = str(os.environ.get("EMBEDDED_TOOLKIT_ACTOR", "")).strip().lower()
    if value in MUX_ACTORS:
        return value
    fallback = str(default or "system").strip().lower()
    return fallback if fallback in MUX_ACTORS else "system"


def hello_session(ser, actor: str = "system", role: str = "observer",
                  timeout: float = 1.5) -> dict:
    """mux 会话握手: 申请角色并取回服务端分配的 session_id (Phase 2)。

    仅在 `open_serial_port` 返回的 mux 连接上有意义 (调用方以
    `ser._serial_skill_using_mux` 判断) —— 直连物理串口绝不能发控制帧。

    F-282 修复: mux 广播与固件 RX 共用同一 TCP 流, 高频 UART 输出可能夹在
    握手回执之前。按行循环读取, 跳过所有非 `CONTROL_MAGIC` 开头的噪声行,
    直到收到匹配回执或总超时耗尽。
    """
    actor = str(actor or "system").strip().lower()
    if actor not in MUX_ACTORS:
        actor = "system"
    role = "controller" if str(role).strip().lower() == "controller" else "observer"
    payload = (CONTROL_MAGIC
               + json.dumps({"role": role, "actor": actor}).encode("utf-8")
               + b"\n")
    magic_text = CONTROL_MAGIC.decode("ascii")
    old_timeout = getattr(ser, "timeout", None)
    deadline = time.monotonic() + max(0.0, float(timeout))
    timeout_error = {
        "ok": False, "code": "mux_handshake_failed",
        "error": f"握手超时 ({timeout}s): 未收到 mux 控制帧回执",
    }
    try:
        ser.write(payload)
        flush = getattr(ser, "flush", None)
        if flush is not None:
            flush()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return timeout_error
            try:
                ser.timeout = remaining
            except Exception:
                pass
            raw = ser.readline()
            if not raw:
                if time.monotonic() >= deadline:
                    return timeout_error
                time.sleep(0.005)
                continue
            if isinstance(raw, bytes):
                text = raw.decode("utf-8", errors="replace").strip()
            else:
                text = str(raw or "").strip()
            if not text.startswith(magic_text):
                continue                      # RX 噪声 / 固件输出, 继续读
            text = text[len(magic_text):]
            try:
                ack = json.loads(text)
            except ValueError:
                return {"ok": False, "code": "mux_handshake_failed",
                        "error": f"控制帧回执不可解析: {text[:120]!r}"}
            if not isinstance(ack, dict):
                return {"ok": False, "code": "mux_handshake_failed",
                        "error": "控制帧回执非对象"}
            if ack.get("event") == "hello" and ack.get("role") == role:
                for attr, value in (("_serial_skill_session_id", ack.get("session_id")),
                                    ("_serial_skill_actor", ack.get("actor", actor)),
                                    ("_serial_skill_role", ack.get("role", role))):
                    try:
                        setattr(ser, attr, value)
                    except Exception:
                        pass
                return {"ok": True, "session_id": ack.get("session_id"),
                        "actor": ack.get("actor", actor),
                        "role": ack.get("role", role), "ack": ack}
            if ack.get("event") in ("hello", "hello_denied"):
                return {"ok": False,
                        "code": ack.get("reason") or ack.get("event")
                        or "controller_busy",
                        "ack": ack}
            # 其他控制帧 (如 session_closed 广播) 不是本次握手回执, 继续等
    except Exception as exc:
        return {"ok": False, "code": "mux_handshake_failed", "error": str(exc)}
    finally:
        try:
            ser.timeout = old_timeout
        except Exception:
            pass


def claim_controller(ser, actor: str = "system", timeout: float = 1.5) -> dict:
    """申请 mux controller 独占写锁 (Phase 1), 带 actor 审计身份 (Phase 2)。"""
    return hello_session(ser, actor=actor, role="controller", timeout=timeout)


# ── F-156 (P2-1): serial 族公共输出/骨架 — 五入口本地副本收编 ─────────────

def output_json(obj: dict) -> None:
    """serial 族 JSON 规范输出 (F-156, P2-1 收编; indent=2 + 尾随换行)。

    原 serial_send / serial_log / serial_scan 本地副本的字节契约: 实测
    buffer 直写与 reconfigure+print 在真实 stdout 上逐字节一致 — 取后者
    (兼容 StringIO 重定向的测试缝; reconfigure 尽力而为不炸假流)。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    print(json.dumps(obj, ensure_ascii=False, indent=2), flush=True)


def output_jsonl(obj: dict) -> None:
    """JSON Lines 紧凑单行 (monitor/hex 流式契约) — 与 output_json 的
    indent=2 字节不同, 不可互替。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def resolve_serial_config(args, *, fail):
    """公共骨架 ① (F-156, P2-1): 取配置 → 失败分流 → 写回确认配置。

    四串口工具 85% 同文的"取配置+写回"段; fail(code, message) 由各工具
    注入 (error_exit 签名各家不同, action 名等差异留在调用方)。"""
    cfg, sources = get_serial_config(
        cli_port=getattr(args, "port", None),
        cli_baudrate=getattr(args, "baudrate", None),
        cli_bytesize=getattr(args, "bytesize", None),
        cli_parity=getattr(args, "parity", None),
        cli_stopbits=getattr(args, "stopbits", None),
        cli_encoding=getattr(args, "encoding", None),
    )
    if cfg is None:
        if sources.get("need_selection"):
            fail("multiple_candidates", f"{sources['error']}，请用 --port 指定")
        else:
            fail("config_error", sources.get("error", "配置错误"))
        return None   # fail 不抛的实现 (测试桩) 走到这里; 工具内 error_exit 必 SystemExit
    save_project_config(values={
        "port": cfg["port"],
        "baudrate": cfg["baudrate"],
        "bytesize": cfg["bytesize"],
        "parity": cfg["parity"],
        "stopbits": cfg["stopbits"],
        "encoding": cfg["encoding"],
    })
    return cfg


def connect_serial(cfg, args, *, mux_warn: str, fail):
    """公共骨架 ② (F-156, P2-1): 开串口 (use_mux = not args.direct) +
    mux 在用警告 — 各家警告文案经 mux_warn 参数化, 差异不丢。"""
    ser = None
    try:
        use_mux = not getattr(args, "direct", False)
        ser = open_serial_port(cfg, use_mux=use_mux)
        if getattr(ser, "_serial_skill_using_mux", False):
            print(mux_warn, file=sys.stderr)
    except Exception as e:
        fail("connect_failed", str(e))
    return ser
