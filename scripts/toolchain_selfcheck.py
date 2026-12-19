r"""受控工具链自检与 SHA-256 安装 (F-284, Phase 3).

设计边界:
  - 只写 `~/.embedded-toolkit/toolchains/` (root 参数 / 环境变量可覆盖);
  - **绝不修改系统 PATH**;
  - SHA-256 不匹配立即中止并清理临时/暂存目录, 目标目录不落;
  - 回填 machine.json 只改指定键, 走 wb_common.atomic_write_json。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

# F-236: Python 3.11+ 的 -I 隐含 -P，脚本目录不再自动进 sys.path[0]；
# 显式自引导，隔离模式下也能解析同目录兄弟模块。
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from wb_common import TOOLKIT_ROOT, atomic_write_json, force_utf8_streams, load_machine

DEFAULT_TOOLCHAIN_ROOT = Path.home() / ".embedded-toolkit" / "toolchains"
ENV_ROOT = "EMBEDDED_TOOLKIT_TOOLCHAIN_ROOT"

_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")

_DIR_KEYS = ("gcc_path", "wch_gcc_path", "esp_idf_path", "esp_tools_dir")
_PROBE_ARGS = {
    "openocd_exe": ("--version",),
    "make_exe": ("--version",),
    "qemu_exe": ("--version",),
}
_GCC_NAMES = ("arm-none-eabi-gcc", "riscv-wch-elf-gcc", "gcc")


class ToolchainError(RuntimeError):
    """工具链自检/安装的可读失败。"""


class ToolchainIntegrityError(ToolchainError):
    """SHA-256 / 归档结构不可信 — 必须中止。"""


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _default_root(root=None) -> Path:
    if root:
        return Path(root)
    env = os.environ.get(ENV_ROOT, "").strip()
    return Path(env) if env else DEFAULT_TOOLCHAIN_ROOT


def _download(url: str, dest: str) -> None:
    with urllib.request.urlopen(url, timeout=60) as resp, \
            open(dest, "wb") as fh:
        shutil.copyfileobj(resp, fh)


def _inside(base: Path, target: Path) -> bool:
    base = base.resolve()
    target = target.resolve()
    return target == base or str(target).startswith(str(base) + os.sep)


def _safe_extract_zip(path: str, dest: Path) -> None:
    with zipfile.ZipFile(path) as zf:
        for member in zf.infolist():
            if not _inside(dest, dest / member.filename):
                raise ToolchainIntegrityError(
                    f"ZIP 条目越界: {member.filename!r}")
        zf.extractall(dest)


def _safe_extract_tar(path: str, dest: Path) -> None:
    with tarfile.open(path, "r:*") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk():
                raise ToolchainIntegrityError(
                    f"归档含链接条目, 拒绝解压: {member.name!r}")
            if not _inside(dest, dest / member.name):
                raise ToolchainIntegrityError(
                    f"归档条目越界: {member.name!r}")
        try:
            tf.extractall(dest, filter="data")
        except TypeError:          # Python < 3.12 无 filter 参数
            tf.extractall(dest)


def install_toolchain(spec: dict, *, root=None, download=None) -> dict:
    """按固定版本 + SHA-256 安装到隔离目录; 失败不留目标目录。"""
    name = str((spec or {}).get("name") or "")
    version = str((spec or {}).get("version") or "")
    url = str((spec or {}).get("url") or "")
    expected = str((spec or {}).get("sha256") or "").strip().lower()
    archive = str((spec or {}).get("archive") or "zip").strip().lower()
    if not _SAFE.match(name) or not _SAFE.match(version):
        raise ToolchainError(f"非法工具名/版本: {name!r} {version!r}")
    if not url:
        raise ToolchainError(f"{name}: 缺 url")
    if not _SHA_RE.match(expected):
        raise ToolchainError(
            f"{name} {version}: sha256 须为 64 位十六进制, 实际 {expected!r}")
    if archive not in ("zip", "tar.gz", "tgz"):
        raise ToolchainError(f"{name}: 不支持的归档类型 {archive!r}")

    root_p = _default_root(root)
    root_p.mkdir(parents=True, exist_ok=True)
    dest = root_p / name / version
    bin_sub = str(spec.get("bin_subdir", "bin") or "")
    if dest.is_dir():
        return {"status": "ok", "dest": str(dest),
                "bin_path": str(dest / bin_sub) if bin_sub else str(dest),
                "cached": True}

    staging = Path(tempfile.mkdtemp(prefix=f".{name}-{version}-", dir=root_p))
    archive_file = staging / ("archive.zip" if archive == "zip"
                              else "archive.tar.gz")
    try:
        (download or _download)(url, str(archive_file))
        actual = sha256_file(archive_file)
        if actual.lower() != expected:
            raise ToolchainIntegrityError(
                f"SHA-256 不匹配: {name} {version} 期望 {expected}, "
                f"实际 {actual} — 已中止 (目标目录未创建)")
        extract_dir = staging / "extract"
        extract_dir.mkdir()
        if archive == "zip":
            _safe_extract_zip(str(archive_file), extract_dir)
        else:
            _safe_extract_tar(str(archive_file), extract_dir)
        entries = list(extract_dir.iterdir())
        src = entries[0] if len(entries) == 1 and entries[0].is_dir() \
            else extract_dir
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(str(src), str(dest))
        return {"status": "ok", "dest": str(dest),
                "bin_path": str(dest / bin_sub) if bin_sub else str(dest),
                "cached": False}
    except ToolchainIntegrityError:
        raise
    except Exception as exc:
        raise ToolchainError(f"{name} {version} 安装失败: {exc}") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def backfill_machine_json(key: str, value: str, *, machine_path=None) -> dict:
    """把安装出的路径回填 machine.json 的指定键 (只改该键, 原子写)。"""
    if not _SAFE.match(str(key)):
        raise ToolchainError(f"非法 machine.json 键: {key!r}")
    path = Path(machine_path) if machine_path else Path(TOOLKIT_ROOT) / "machine.json"
    if not path.is_file():
        raise ToolchainError(
            f"machine.json 不存在: {path} — 请先复制 machine.example.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ToolchainError(f"machine.json 不可解析: {exc}") from exc
    if not isinstance(data, dict):
        raise ToolchainError(f"machine.json 顶层非对象: {path}")
    data[key] = str(value)
    atomic_write_json(str(path), data)
    return {"ok": True, "path": str(path), "key": key, "value": str(value)}


def _find_gcc(dirpath: str) -> str | None:
    for name in _GCC_NAMES:
        for candidate in (name, name + ".exe"):
            path = os.path.join(dirpath, candidate)
            if os.path.isfile(path):
                return path
    return None


def _probe_version(exe: str, args: tuple) -> str | None:
    try:
        proc = subprocess.run([exe, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=15)
    except (subprocess.TimeoutExpired, OSError):
        return None
    text = (proc.stdout or "") + (proc.stderr or "")
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return None


def check_toolchain(machine: dict, *, root=None, probe: bool = True) -> dict:
    """检查 machine 键的可用性与版本; 不执行占位路径。"""
    root_p = _default_root(root)
    tools = {}
    for key in ("openocd_exe", "gcc_path", "make_exe", "qemu_exe",
                "esp_idf_path", "esp_tools_dir",
                "wch_gcc_path", "wch_openocd_exe", "wch_openocd_cfg"):
        raw = str((machine or {}).get(key) or "").strip()
        entry = {"configured": bool(raw), "status": "skipped", "version": None}
        if not raw:
            tools[key] = entry
            continue
        if raw.startswith("<"):
            entry["status"] = "placeholder"
            tools[key] = entry
            continue
        if key in _DIR_KEYS:
            entry["status"] = "ok" if os.path.isdir(raw) else "missing"
            if entry["status"] == "ok" and probe and key in (
                    "gcc_path", "wch_gcc_path"):
                exe = _find_gcc(raw)
                if exe:
                    entry["version"] = _probe_version(exe, ("--version",))
        else:
            entry["status"] = "ok" if os.path.isfile(raw) else "missing"
            if entry["status"] == "ok" and probe and key in _PROBE_ARGS:
                entry["version"] = _probe_version(raw, _PROBE_ARGS[key])
        tools[key] = entry
    summary = {s: sum(1 for v in tools.values() if v["status"] == s)
               for s in ("ok", "missing", "placeholder", "skipped")}
    return {"root": str(root_p), "tools": tools, "summary": summary}


def _print_check(rep: dict) -> None:
    print("== embedded-toolkit toolchain selfcheck ==")
    print(f"root    : {rep['root']}")
    for key, entry in rep["tools"].items():
        line = f"  {key:<16}: {entry['status']}"
        if entry.get("version"):
            line += f" — {entry['version']}"
        print(line)
    s = rep["summary"]
    print(f"summary : ok={s['ok']} missing={s['missing']} "
          f"placeholder={s['placeholder']} skipped={s['skipped']}")
    print("(缺 missing 时退出 1; 安装只写隔离根目录, 不改系统 PATH)")


def main(argv=None) -> int:
    force_utf8_streams()
    parser = argparse.ArgumentParser(
        description="受控工具链自检 / SHA-256 安装 (只写隔离目录, 不改 PATH)")
    parser.add_argument(
        "--root", default=None,
        help=f"工具链根目录 (默认 {DEFAULT_TOOLCHAIN_ROOT}; "
             f"亦可用环境变量 {ENV_ROOT})")
    parser.add_argument("--no-probe", action="store_true",
                        help="只检查路径在场, 不跑 --version")
    parser.add_argument(
        "--install", metavar="SPEC.json", default=None,
        help="按 JSON 规格 (name/version/url/sha256/archive/bin_subdir) 安装")
    parser.add_argument(
        "--backfill", metavar="KEY", default=None,
        help="安装成功后把 bin_path 回填 machine.json 的该键")
    parser.add_argument("--machine", default=None,
                        help="machine.json 路径 (默认仓根)")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    args = parser.parse_args(argv)
    if args.backfill and not args.install:
        parser.error("--backfill 需配合 --install")
    try:
        if args.install:
            spec_path = Path(args.install)
            try:
                spec = json.loads(spec_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ToolchainError(
                    f"读取规格失败 {spec_path}: {exc}") from exc
            result = install_toolchain(spec, root=args.root)
            if args.backfill:
                result["machine"] = backfill_machine_json(
                    args.backfill, result["bin_path"], machine_path=args.machine)
            print(json.dumps({"tool": "toolchain_selfcheck", "ok": True,
                              "install": result},
                             ensure_ascii=False, indent=2))
            return 0
        rep = check_toolchain(load_machine(), root=args.root,
                              probe=not args.no_probe)
        ok = not rep["summary"].get("missing")
        payload = {"tool": "toolchain_selfcheck", "ok": ok, **rep}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            _print_check(payload)
        return 0 if ok else 1
    except ToolchainError as exc:
        print(json.dumps({"tool": "toolchain_selfcheck", "ok": False,
                          "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
