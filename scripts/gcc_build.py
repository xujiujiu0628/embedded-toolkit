"""GNU 工具链构建后端 (make + gcc.toolchain 派发的编译器)。

F-235 起支持两套工具链, 由工程 .workbench/config.json 的 gcc.toolchain 选:
  - arm (缺省) → arm-none-eabi-* —— 存量工程零改动
  - wch        → riscv-wch-elf-* (MounRiver 自带 RISC-V GCC12, CH32V307)
非 arm 工具链以命令行变量 (CC/OBJCOPY/SIZE 绝对路径) 注入 make。

2026-09-05 F-067b 起 Keil 退役区拆 archive, 本脚本是仓内唯一构建后端;
与 keil_build.py 同构契约 (历史, Keil 已退役) 仅作两份实现对照参考,
不再活调用。
  - JSON 输出: {status, action, metrics{errors,warnings}, details{...}}
  - 写工程 .workbench/state.json last_build (provider="gcc")
  - 写回工程级配置 gcc 段 (project/target/log_dir)

机器路径唯一来源: toolkit/machine.json (arm: gcc_path / make_exe;
wch: wch_gcc_path + 同样读 make_exe; 本机文件不入库, 模板=machine.example.json,
缺失时经 wb_common.load_machine 回退占位并警告)。
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]  # embedded-toolkit/ (machine.json 所在)
SCRIPTS_DIR = Path(__file__).resolve().parent     # F-236: 兄弟模块所在目录
for _p in (SCRIPTS_DIR, ROOT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from wb_common import file_lock, load_machine  # noqa: E402  (单一实现, 含 example 回退链; file_lock = F-219 D3 跨进程 RMW 锁)
from wb_runtime import (  # noqa: E402
    JSONCorruptError,
    hidden_subprocess_kwargs,
    load_json_strict,
    load_project_config,
    make_timing,
    now_iso,
    output_json,
    save_json_file,
    workspace_root,
    update_state_entry,
)
from wb_common import force_utf8_streams  # F-268: 统一 UTF-8 出口 (F-157 收编版)

MAKE_JOBS = 8

# F-235: 工具链派发表。arm = 既有链路(缺省, 行为逐字节不变);
# wch = MounRiver 自带 riscv-wch-elf 工具链。
TOOLCHAINS = {
    "arm": {"machine_key": "gcc_path", "prefix": "arm-none-eabi-"},
    "wch": {"machine_key": "wch_gcc_path", "prefix": "riscv-wch-elf-"},
}


def resolve_toolchain(gcc_cfg: dict, machine: dict) -> dict:
    """gcc.toolchain → {kind, bin_dir, prefix}; 未知值/缺键抛 ValueError。

    F-235: 缺省 arm 保证存量工程零改动; wch 缺键必须点名键名,
    不静默回落 arm (那会把 CH32 工程悄悄按 ARM 工具链构建)。
    """
    kind = str((gcc_cfg or {}).get("toolchain") or "arm").strip().lower()
    spec = TOOLCHAINS.get(kind)
    if spec is None:
        raise ValueError(f"gcc.toolchain 不在白名单: {kind!r} "
                         f"(支持: {', '.join(sorted(TOOLCHAINS))})")
    bin_dir = machine.get(spec["machine_key"]) or ""
    if not bin_dir:
        if kind == "arm":
            # 既有口径, test_gcc_build.py:164 按子串断言
            raise ValueError(
                f"gcc_path invalid in machine.json: {machine.get('gcc_path')}")
        raise ValueError(f"{spec['machine_key']} invalid in machine.json: "
                         f"{machine.get(spec['machine_key'])!r} (toolchain={kind} 必需)")
    return {"kind": kind, "bin_dir": bin_dir, "prefix": spec["prefix"]}


def _tool_exe(bin_dir: str, name: str) -> str:
    """工具绝对路径: 优先 which (尊重 PATHEXT), 否则拼裸名。"""
    return shutil.which(name, path=bin_dir) or str(Path(bin_dir) / name)


def _tool_vars(toolchain: dict) -> list[str]:
    """注入给 make 的 CC/OBJCOPY/SIZE (F-235)。

    只对非 arm 工具链注入 —— arm 工程走 PATH 前置即可, 命令行变量会
    覆盖 Makefile 里的 `CC :=`(含 ccache 包装类工程), 对存量是行为变化。
    """
    if toolchain["kind"] == "arm":
        return []
    bin_dir, prefix = toolchain["bin_dir"], toolchain["prefix"]
    return [f"CC={_tool_exe(bin_dir, prefix + 'gcc')}",
            f"OBJCOPY={_tool_exe(bin_dir, prefix + 'objcopy')}",
            f"SIZE={_tool_exe(bin_dir, prefix + 'size')}"]


def _resolve_makefile(project: str, workspace: Path) -> tuple[Path, Path]:
    """project 可为 Makefile 路径或工程目录; 返回 (Makefile, 工程目录)。"""
    p = Path(project).expanduser()
    if not p.is_absolute():
        p = workspace / p
    if p.is_dir():
        p = p / "Makefile"
    return p, p.parent


def _makefile_vars(makefile: Path) -> dict:
    """从 Makefile 提取 TARGET / BUILD_DIR (最简正则, 足够 CubeMX 生成物)。

    F-235 真机首跑: 正则原先只认 `KEY =` / `KEY  =`, 不认 `:=` / `?=` ——
    CH32 工程写 `TARGET  := ch32v307-hello`, 于是 target 落空、产物名被
    猜成 `main.hex`, 烧录步骤报 hex 不存在。赋值算符一并收 (值仍取首个
    非空白 token, 语义不变)。
    """
    vars_: dict[str, str] = {}
    try:
        text = makefile.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return vars_
    for key in ("TARGET", "BUILD_DIR"):
        m = re.search(rf"^{key}\s*[:?]?=\s*(\S+)", text, re.M)
        if m:
            vars_[key] = m.group(1)
    return vars_


def _parse_log_metrics(log_file: Path) -> dict:
    """从 GCC 构建日志解析 error/warning 计数 (GCC 格式: `file:line:col: error: ...`)。"""
    errors = warnings = 0
    try:
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"errors": -1, "warnings": -1}
    for line in lines:
        if re.search(r":\s*error\s*:", line, re.IGNORECASE) or \
           re.search(r"\berror\s*:\s*ld returned", line, re.IGNORECASE):
            errors += 1
        elif re.search(r":\s*warning\s*:", line, re.IGNORECASE):
            warnings += 1
    return {"errors": errors, "warnings": warnings}


def resolve_workspace_mode(args_project, args_workspace,
                           workspace: Path, project_dir: Path) -> Path:
    """F-015: --project 显式而 --workspace 未显式时, workspace 跟随工程根。

    否则构建日志与工程级 gcc 段配置写回落在 cwd——2026-08-30 主控在 toolkit 根
    跑 --project <绝对路径> 实锤, 当场造出 .workbench/ 伪工程。--workspace 显式
    给出则一切以它为准 (逃生舱语义)。"""
    if args_project and not args_workspace:
        return Path(project_dir)
    return Path(workspace)


def _collect_artifacts(project_dir: Path, makefile_vars: dict, target: str) -> dict:
    """收集构建产物 (与 keil_build._collect_target_artifacts 同构, 历史, Keil 已退役 F-067b)。"""
    build_dir = makefile_vars.get("BUILD_DIR", "build")
    output_dir = project_dir / build_dir
    if not target:
        target = makefile_vars.get("TARGET", "main")
    stem = output_dir / target
    details = {
        "output_dir": str(output_dir),
        "elf_file": str(stem.with_suffix(".elf")),
        "hex_file": str(stem.with_suffix(".hex")),
        "bin_file": str(stem.with_suffix(".bin")),
        "map_file": str(stem.with_suffix(".map")),
    }
    details["debug_file"] = details["elf_file"]
    details["flash_file"] = details["hex_file"]
    return details


def merge_gcc_config(config_file: Path, makefile: Path, target: str,
                     log_path: Path, workspace: Path) -> dict:
    """写回工程级配置 gcc 段 (只改 gcc 段, 不碰其他段)。

    F-020: 配置损坏时抛 JSONCorruptError 拒绝写回 — 旧实现经 load_json_file
    把损坏当空文件, 写回后 config.json 只剩 gcc 段, 验证/采集/物理门控等
    其他段无声蒸发 (损坏被构建行为放大成数据丢失)。"""
    config_file, makefile = Path(config_file), Path(makefile)
    log_path, workspace = Path(log_path), Path(workspace)
    # F-219 D3: 读-改-写整段须持跨进程锁。旧版裸 load→改→save: 两个构建
    # 进程并发时各自读到旧值, 后写的 os.replace 覆盖先写的, **先写进程对
    # config.json 的改动无声蒸发**(丢更新, 非撕裂——atomic 写只保证文件
    # 不半截, 不保证不丢)。锁的是 config.json.lock 旁路哨兵, 与目标
    # 文件 replace 不打架。
    with file_lock(config_file):
        data = load_json_strict(config_file) if Path(config_file).exists() else {}
        data["gcc"] = {
            **data.get("gcc", {}),
            "project": str(makefile.relative_to(workspace) if makefile.is_relative_to(workspace) else makefile),
            "target": target,
            "log_dir": str(log_path.relative_to(workspace) if log_path.is_relative_to(workspace) else log_path),
        }
        save_json_file(config_file, data)
    return {"status": "ok"}


def _run_make(project_dir: Path, action: str, target: str, log_file: Path,
              machine: dict, toolchain: dict) -> subprocess.CompletedProcess[str]:
    """执行 make (PATH 前置所选工具链目录), 输出写入 log_file。"""
    make_exe = machine.get("make_exe", "make")
    env = os.environ.copy()
    bin_dirs = [d for d in (toolchain["bin_dir"], str(Path(make_exe).parent)) if d]
    if bin_dirs:
        env["PATH"] = os.pathsep.join(bin_dirs + [env.get("PATH", "")])
    target_arg = [f"TARGET={target}"] if target else []
    tool_args = _tool_vars(toolchain)   # F-235

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        with open(log_file, "a", encoding="utf-8", errors="replace") as log_fp:
            return subprocess.run(cmd, stdout=log_fp, stderr=subprocess.STDOUT,
                                  cwd=str(project_dir), env=env, timeout=300,
                                  **hidden_subprocess_kwargs())

    if action == "clean":
        return run([make_exe, "clean"] + target_arg)
    if action == "rebuild":
        run([make_exe, "clean"] + target_arg)
    return run([make_exe, f"-j{MAKE_JOBS}"] + target_arg + tool_args)


def main() -> None:
    force_utf8_streams()  # F-268: argparse 之前切 UTF-8 (Windows 控制台 --help 乱码)
    parser = argparse.ArgumentParser(
        description="GNU 工具链构建 (make + gcc.toolchain 派发的编译器: "
                    "arm-none-eabi / riscv-wch-elf)")
    parser.add_argument("action", choices=["build", "rebuild", "clean"])
    parser.add_argument("--project", default=None, help="Makefile 路径或工程目录")
    parser.add_argument("--target", default=None, help="make TARGET (可选, 默认读 Makefile)")
    parser.add_argument("--log-dir", default=None, help="日志输出目录")
    parser.add_argument("--workspace", default=None,
                        help="workspace 根目录 (显式给最优先; 给了 --project 则跟随工程根; 否则 cwd)")
    parser.add_argument("--json", action="store_true", dest="as_json")
    # F-236 后续: -I/--help 在 Windows cp1252 控制台打印中文 help 会
    # UnicodeEncodeError (rc=1) —— argparse 直写 sys.stdout。提前切 UTF-8
    # (无 reconfigure 的流静默跳过)。
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    args = parser.parse_args()

    started_at = now_iso()
    started_ts = time.time()
    workspace = workspace_root(args.workspace)
    machine = load_machine()

    # project: CLI > 工程级配置 gcc 段 > 默认 gcc-pilot/Makefile
    # F-017: load_project_config 本身就返回指定段 (默认段名是 keil 遗留)——
    # 旧写法先默认调用再 .get("gcc") 拿到恒空的 {} , 手工不带 --target 运行
    # 即把工程 config 的 target 写回清空 (2026-08-30 在 button-toggle 实锤)。
    gcc_cfg = load_project_config(str(workspace), skill="gcc")
    project = args.project or gcc_cfg.get("project") or "gcc-pilot/Makefile"

    makefile, project_dir = _resolve_makefile(project, workspace)
    # F-015: workspace 跟随显式 --project 后, 工程级配置需按新根重读
    ws2 = resolve_workspace_mode(args.project, args.workspace, workspace, project_dir)
    if ws2 != workspace:
        workspace = ws2
        gcc_cfg = load_project_config(str(workspace), skill="gcc")
    target = args.target or gcc_cfg.get("target") or ""
    log_dir = args.log_dir or gcc_cfg.get("log_dir") or ".workbench/build"

    log_path = Path(log_dir).expanduser()
    if not log_path.is_absolute():
        log_path = workspace / log_path
    log_path.mkdir(parents=True, exist_ok=True)
    stem = makefile.parent.name or "gcc"
    log_file = log_path / f"{stem}-{target or 'default'}-{args.action}.log"

    try:
        toolchain = resolve_toolchain(gcc_cfg, machine)
    except ValueError as e:
        output_json({"status": "error", "action": args.action,
                     "error": {"code": "toolchain", "message": str(e)}})
        return

    # 预检
    errors: list[str] = []
    if not makefile.is_file():
        errors.append(f"Makefile not found: {makefile}")
    # F-164: 预检平台化 —— 旧判定写死 "arm-none-eabi-gcc.exe", ubuntu runner
    # 上二进制无后缀必败 (sim-demo job 速败 errors=-1)。统一 shutil.which:
    # nt 下自动试 PATHEXT(.exe); POSIX 查存在+可执行位; 裸名查 PATH, 带目录查该路径。
    gcc_ok = shutil.which(toolchain["prefix"] + "gcc", path=toolchain["bin_dir"])
    make_ok = shutil.which(machine.get("make_exe") or "")
    gcc_key = TOOLCHAINS[toolchain["kind"]]["machine_key"]
    if not gcc_ok:
        errors.append(f"{gcc_key} invalid in machine.json: "
                      f"{toolchain['bin_dir']}")
    # F-235 SHOULD-FIX: 同时探 objcopy / size —— 缺了 make 会在规则里报
    # "No such file or directory", 错误来自 make 而非 toolkit 预检, 运维得
    # 翻日志才知道缺哪个工具。缺哪个点哪个名, 与 gcc 那条同形 (含实际 bin 目录)。
    for bare in ("objcopy", "size"):
        if not shutil.which(toolchain["prefix"] + bare,
                            path=toolchain["bin_dir"]):
            errors.append(f"{gcc_key} invalid in machine.json: "
                          f"{toolchain['bin_dir']} "
                          f"(缺 {toolchain['prefix']}{bare})")
    if not machine.get("make_exe") or not make_ok:
        errors.append(f"make_exe invalid in machine.json: {machine.get('make_exe')}")
    if errors:
        output_json({
            "status": "error",
            "action": args.action,
            "error": {"code": "precheck", "message": "; ".join(errors)},
        })
        return

    # 执行构建
    try:
        log_file.write_text("", encoding="utf-8")  # 清空旧日志
        proc = _run_make(project_dir, args.action, target, log_file, machine, toolchain)
    except subprocess.TimeoutExpired:
        output_json({
            "status": "error",
            "action": args.action,
            "error": {"code": "timeout", "message": "make 执行超时 (300s)"},
        })
        return

    metrics = _parse_log_metrics(log_file)
    details = _collect_artifacts(project_dir, _makefile_vars(makefile), target)
    status = "ok" if proc.returncode == 0 and metrics["errors"] == 0 else "error"
    if args.action == "clean":
        status = "ok"

    result = {
        "status": status,
        "action": args.action,
        "metrics": metrics,
        "details": details,
        "timing_ms": make_timing(started_at, (time.time() - started_ts) * 1000),  # F-099: 秒→毫秒 (openocd_gdb 同款口径)
        "started_at": started_at,
        "summary": f"{metrics['errors']} errors, {metrics['warnings']} warnings ({args.action})",
    }
    if status == "error":
        result["error"] = {
            "code": "make_failed",
            "message": f"make 退出码 {proc.returncode}, 日志: {log_file}",
        }

    # 写 state.json last_build (与 keil_build 同构, 历史, Keil 已退役 F-067b; verify.py --no-build 依赖)
    if args.action in ("build", "rebuild") and status == "ok":
        # F-131 (工单 P2-2): axf_file 是 Keil 产物键, gcc details 从不产出它
        # (elf_file 才是 GCC 侧主产物, 下面显式补) — 死键清除。
        artifacts = {k: details[k] for k in ("hex_file", "flash_file",
                                             "debug_file", "output_dir", "log_file") if k in details}
        artifacts["elf_file"] = details.get("elf_file")
        artifacts["hex_file"] = details.get("hex_file")
        artifacts["log_file"] = str(log_file)
        update_state_entry(
            "last_build",
            {
                "provider": "gcc",
                "action": args.action,
                "project": str(makefile),
                "target": target,
                "log_dir": str(log_path),
                "artifacts": artifacts,
                **artifacts,
            },
            str(workspace),
        )
        # 写回工程级配置 gcc 段 (F-020: 损坏拒绝写回, 结果随 JSON 出档留痕)
        config_file = workspace / ".workbench" / "config.json"
        try:
            result["config_writeback"] = merge_gcc_config(
                config_file, makefile, target, log_path, workspace)
        except JSONCorruptError as e:
            print(f"Warning: 拒绝写回 config.json 以免清空其他配置段: {e}",
                  file=sys.stderr)
            result["config_writeback"] = {"status": "skipped_corrupt",
                                          "reason": str(e)}

    output_json(result, indent=2)


if __name__ == "__main__":
    main()  # F-006: import time 已上移模块顶部 — 被未来调用方 import 时不再 NameError
