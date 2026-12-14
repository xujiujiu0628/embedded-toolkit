"""串口数据发送"""

import argparse
import sys

# F-236: Python 3.11+ 的 -I 隐含 -P，脚本目录不再自动进 sys.path[0]；
# 显式自引导，隔离模式下也能解析同目录兄弟模块。
import sys as _sys
import time
from pathlib import Path as _Path

_SCRIPTS_DIR = _Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in _sys.path:
    _sys.path.insert(0, str(_SCRIPTS_DIR))

from serial_runtime import (
    claim_controller,  # Phase 1: mux controller 写锁申请
    connect_serial,  # F-156 (P2-1): 公共骨架 ②
    output_json,  # F-156: 规范版收编 (字节不变)
    resolve_actor,  # Phase 2: ai/human/system 身份
    resolve_serial_config,  # F-156 (P2-1): 公共骨架 ①
    update_state_entry,
)
from wb_common import force_utf8_streams  # F-268: 统一 UTF-8 出口 (F-157 收编版)


def error_exit(code, message, use_json):
    result = {"status": "error", "action": "send", "error": {"code": code, "message": message}}
    if use_json:
        output_json(result)
    else:
        print(f"错误: {message}", file=sys.stderr)
    sys.exit(1)


def build_payload(data, hex_mode, line_ending):
    if hex_mode:
        # F-196 T7 (N-3): token 级解析 — 旧 replace("0x","") 全文子串删除
        # 损坏 A0xB 类输入且 0X 大写不剥不对称。现按 [\s,]+ 切分后逐 token
        # 去 0[xX] 前缀 (仅 token 头), 段内非法字符/奇数长度 → bad_hex 显式拒。
        try:
            parts = []
            for tok in data.replace(",", " ").split():
                if tok[:2].lower() == "0x":
                    tok = tok[2:]
                if not tok or len(tok) % 2 \
                        or any(c not in "0123456789abcdefABCDEF" for c in tok):
                    return None
                parts.append(tok)
            return bytes.fromhex("".join(parts))
        except ValueError:
            return None
    else:
        payload = data.encode("utf-8")
        if line_ending == "cr":
            payload += b"\r"
        elif line_ending == "lf":
            payload += b"\n"
        elif line_ending == "crlf":
            payload += b"\r\n"
        return payload


def main():
    force_utf8_streams()  # F-268: argparse 之前切 UTF-8 (Windows 控制台 --help 乱码)
    parser = argparse.ArgumentParser(description="串口数据发送")
    parser.add_argument("data", help="要发送的数据")
    parser.add_argument("--port", help="串口号 (如 COM3)")
    parser.add_argument("--baudrate", type=int, help="波特率")
    parser.add_argument("--bytesize", type=int, help="数据位")
    parser.add_argument("--parity", help="校验位 (none/even/odd)")
    parser.add_argument("--stopbits", type=int, help="停止位")
    parser.add_argument("--encoding", help="编码")
    parser.add_argument("--hex", action="store_true", help="以 Hex 模式发送")
    parser.add_argument("--cr", action="store_true", help="追加 CR")
    parser.add_argument("--lf", action="store_true", help="追加 LF")
    parser.add_argument("--crlf", action="store_true", help="追加 CRLF")
    parser.add_argument("--repeat", type=int, default=1, help="重复次数")
    parser.add_argument("--interval", type=float, default=0.1, help="重复间隔（秒）")
    parser.add_argument("--wait-response", action="store_true", help="等待响应")
    parser.add_argument("--response-timeout", type=float, default=2.0, help="响应超时（秒）")
    parser.add_argument("--direct", action="store_true", help="直连真实串口，跳过 mux")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args()

    # 获取配置 + 写回 (F-156: 公共骨架 ①)
    cfg = resolve_serial_config(
        args,
        fail=lambda code, message: error_exit(code, message, args.json))

    line_ending = "crlf" if args.crlf else ("cr" if args.cr else ("lf" if args.lf else ""))

    payload = build_payload(args.data, args.hex, line_ending)
    if payload is None:
        error_exit("bad_hex", "Hex 解析失败，请检查输入格式", args.json)

    # 开串口 + mux 警告 (F-156: 公共骨架 ②)
    ser = connect_serial(
        cfg, args,
        mux_warn="[mux] 警告: 通过多路复用发送数据，如 minicom 同时在写入会导致串口数据冲突",
        fail=lambda code, message: error_exit(code, message, args.json))

    # Phase 1: mux 连接必须申请 controller 写锁, 否则服务端会显式拒绝写入。
    if getattr(ser, "_serial_skill_using_mux", False):
        claim = claim_controller(ser, actor=resolve_actor("human"))
        if not claim.get("ok"):
            try:
                ser.close()
            except Exception:
                pass
            detail = claim.get("error") or claim.get("code") or "controller_busy"
            error_exit("controller_busy",
                       f"mux 写锁申请失败 (另一 controller 正在写入?): {detail}",
                       args.json)

    results = []
    try:
        for i in range(args.repeat):
            ser.write(payload)
            ser.flush()
            tx_display = payload.hex(" ") if args.hex else args.data

            entry = {"seq": i + 1, "tx": tx_display, "tx_bytes": len(payload)}

            if args.wait_response:
                ser.timeout = args.response_timeout
                rx_raw = ser.read(4096)
                if rx_raw:
                    try:
                        entry["rx"] = rx_raw.decode(cfg["encoding"], errors="replace")
                    except Exception:
                        entry["rx"] = rx_raw.hex(" ")
                    entry["rx_bytes"] = len(rx_raw)
                else:
                    entry["rx"] = ""
                    entry["rx_bytes"] = 0

            results.append(entry)

            if args.repeat > 1 and i < args.repeat - 1:
                time.sleep(args.interval)
    except Exception as e:
        error_exit("write_error", str(e), args.json)
    finally:
        ser.close()

    if args.repeat == 1:
        details = results[0]
    else:
        details = {"rounds": results, "total": len(results)}

    result = {
        "status": "ok",
        "action": "send",
        "summary": f"已发送 {args.repeat} 次到 {cfg['port']}@{cfg['baudrate']}",
        "details": details,
    }

    if args.json:
        output_json(result)
    else:
        for r in results:
            print(f"TX[{r['seq']}]: {r['tx']}")
            if "rx" in r:
                print(f"RX[{r['seq']}]: {r['rx']}")

    # 更新状态
    update_state_entry("last_serial_send", {
        "port": cfg["port"],
        "baudrate": cfg["baudrate"],
        "bytes_sent": len(payload) * args.repeat,
    })


if __name__ == "__main__":
    main()
