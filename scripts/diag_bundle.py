r"""本地脱敏诊断包 (F-284, Phase 3).

把 doctor 报告、脱敏 machine.json、last_failure、serial_mux 状态与审计摘要、
当前板卡摘要、环境信息打成 ZIP。所有文本在落包前经过:
  - 主目录绝对路径 -> `<home>`
  - 本机用户名 -> `<user>`
  - 敏感键 (token/secret/password/key/credential) -> `<redacted>`
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import sys
import time
import zipfile
from pathlib import Path

from wb_common import TOOLKIT_ROOT, board_from_workspace, toolkit_version

SENSITIVE_KEY_RE = re.compile(
    r"(token|secret|password|passwd|credential|api[_-]?key|access[_-]?key"
    r"|private[_-]?key)", re.IGNORECASE)
_ENV_KEYS = ("OS", "PROCESSOR_ARCHITECTURE", "IDF_PATH", "IDF_TOOLS_PATH",
             "PYTHONIOENCODING", "VIRTUAL_ENV",
             "EMBEDDED_TOOLKIT_TOOLCHAIN_ROOT")


def _identity(home=None, username=None):
    return (str(home) if home else str(Path.home()),
            str(username) if username else Path.home().name)


def redact_text(text, *, home=None, username=None):
    if not isinstance(text, str):
        return text
    home, username = _identity(home, username)
    out = text
    variants = {home, home.replace("\\", "/"), home.replace("/", "\\")}
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            out = out.replace(variant, "<home>")
    if username and len(username) >= 3:
        # 只在路径/非标识符边界替换, 避免短用户名 (dev/test/user) 误伤
        # 普通英文词与字段名 (device / dev_mode / user_name)。
        pattern = (r"(?<![A-Za-z0-9_])" + re.escape(username)
                   + r"(?![A-Za-z0-9_])")
        out = re.sub(pattern, "<user>", out, flags=re.IGNORECASE)
    return out


def redact_obj(obj, *, home=None, username=None):
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            if SENSITIVE_KEY_RE.search(str(key)):
                out[key] = "<redacted>"
            else:
                out[key] = redact_obj(value, home=home, username=username)
        return out
    if isinstance(obj, list):
        return [redact_obj(v, home=home, username=username) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj, home=home, username=username)
    return obj


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _env_summary(env=None):
    source = os.environ if env is None else env
    out = {key: source[key] for key in _ENV_KEYS if key in source}
    for key in source:
        if SENSITIVE_KEY_RE.search(str(key)):
            out[key] = "<redacted>"
    return out


def _serial_summary(workspace):
    if not workspace:
        return {"mux": None, "audit": None}
    state = _read_json(os.path.join(workspace, ".workbench", "state.json")) or {}
    mux = state.get("serial_mux") if isinstance(state, dict) else None
    counts = {"human_writes": 0, "ai_writes": 0, "system_writes": 0,
              "rejected": 0}
    sessions = set()
    path = os.path.join(workspace, ".workbench", "logs", "serial",
                        "write_audit.jsonl")
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                if rec.get("session_id"):
                    sessions.add(str(rec["session_id"]))
                if not rec.get("accepted"):
                    counts["rejected"] += 1
                    continue
                actor = str(rec.get("actor") or "system")
                if actor in ("human", "ai", "system"):
                    counts[f"{actor}_writes"] += 1
    except OSError:
        pass
    counts["sessions"] = sorted(sessions)
    return {"mux": mux, "audit": counts}


def _board_summary(board):
    if not board:
        return None
    return {
        "board_id": board.get("board_id"),
        "name": board.get("name"),
        "chip": board.get("chip"),
        "probe": board.get("probe"),
        "uart": board.get("uart"),
        "pins": board.get("pins"),
        "docs": board.get("docs"),
    }


def build_bundle(report: dict, *, workspace=None, output_path=None,
                 board=None, machine_path=None, env=None) -> dict:
    """生成脱敏 ZIP; 返回 {path, sha256, entries}。"""
    workspace = workspace or os.getcwd()
    if board is None:
        try:
            board = board_from_workspace(workspace)
        except Exception:
            board = None
    machine_file = machine_path or os.path.join(TOOLKIT_ROOT, "machine.json")
    machine = _read_json(machine_file)
    if machine is None:
        machine = {"_missing": True, "path": machine_file}

    payload = {
        "doctor.json": report or {},
        "machine.json": machine,
        "serial_mux.json": _serial_summary(workspace),
        "board.json": _board_summary(board),
        "env.json": {
            "os": platform.platform(),
            "python": sys.version.split()[0],
            "toolkit": toolkit_version(),
            "env": _env_summary(env),
        },
    }
    failure = os.path.join(workspace, ".workbench", "build",
                           "last_failure.json")
    if os.path.isfile(failure):
        payload["last_failure.json"] = _read_json(failure) or {}

    if not output_path:
        out_dir = Path.home() / ".embedded-toolkit" / "diagnostic-bundles"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        candidate = out_dir / f"doctor-{stamp}.zip"
        suffix = 1
        while candidate.exists():
            candidate = out_dir / f"doctor-{stamp}-{suffix}.zip"
            suffix += 1
        output_path = str(candidate)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    entries = []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, obj in payload.items():
            text = json.dumps(redact_obj(obj), ensure_ascii=False, indent=2)
            zf.writestr(name, text)
            entries.append(name)

    h = hashlib.sha256()
    with open(out, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return {"path": str(out), "sha256": h.hexdigest(), "entries": entries}
