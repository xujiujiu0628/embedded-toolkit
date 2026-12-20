"""工作台工具库共享路径解析。

TOOLKIT_ROOT 从本文件位置推导（scripts/ 的父目录）。
工程根发现: 从给定目录向上逐级找 .workbench/config.json
（兜底 .embeddedskills/config.json, 迁移过渡期兼容）。
"""
import json
import os
import re
import subprocess
import sys
import time

TOOLKIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_FALLBACK_WARNED = False  # machine.example.json 回退警告只发一次

_PROJECT_MARKERS = (".workbench/config.json", ".embeddedskills/config.json")


def find_project_root(start):
    """从 start 向上逐级查找工程根, 找不到返回 None。"""
    d = os.path.abspath(start)
    while True:
        for marker in _PROJECT_MARKERS:
            if os.path.isfile(os.path.join(d, marker)):
                return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def load_machine():
    """读 toolkit/machine.json (本机工具链绝对路径, 本机文件不入库)。

    machine.json 缺失时回退到入库模板 machine.example.json 并一次性警告——
    新克隆上测试与离线工具因此直接可跑; 占位路径一旦被真机构建/烧录用到,
    会以自解释的 FileNotFoundError 报错 (显式指引优于静默防御, F-011)。
    两档皆缺 → FileNotFoundError 且信息含可行动指引。"""
    global _FALLBACK_WARNED
    path = os.path.join(TOOLKIT_ROOT, "machine.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    example = os.path.join(TOOLKIT_ROOT, "machine.example.json")
    if os.path.isfile(example):
        if not _FALLBACK_WARNED:
            _FALLBACK_WARNED = True
            print("[machine] machine.json 缺失, 暂用 machine.example.json 的占位路径"
                  " (仅够测试/离线工具)——真机构建/烧录/采集前请复制为 machine.json"
                  " 并填入本机绝对路径", file=sys.stderr)
        with open(example, encoding="utf-8") as f:
            return json.load(f)
    raise FileNotFoundError(
        f"未找到 machine.json: {path}——请复制 machine.example.json 为"
        " machine.json 并填入本机工具链绝对路径 (machine.json 为本机文件, 不入库)")


def toolkit_version():
    with open(os.path.join(TOOLKIT_ROOT, "VERSION"), encoding="utf-8") as f:
        return f.read().strip()


def _ver_tuple(s):
    return tuple(int(x) for x in s.split(".")[:2])


def version_ok(actual, minimum):
    return _ver_tuple(actual) >= _ver_tuple(minimum)


# fix/feedback-db-atomic-lock: os.replace 在 Windows 下可能因目标文件被短暂
# 打开 (杀软扫描 / 读者未及时关句柄) 抛 PermissionError(WinError 32/5)。
# 有界重试跨过瞬时占用; 最终失败原样上抛 —— 调用方清理 tmp, 原文件不受损。
ATOMIC_REPLACE_RETRIES = 5
ATOMIC_REPLACE_DELAY_S = 0.05


def _atomic_replace(tmp, path):
    """os.replace + 有界重试 (仅瞬时 PermissionError), 最终失败原样抛出。

    POSIX 下 PermissionError 少见, 重试无害; 非 PermissionError (如目录不存在
    的 FileNotFoundError) 立即上抛, 不做无意义重试。"""
    for attempt in range(ATOMIC_REPLACE_RETRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == ATOMIC_REPLACE_RETRIES - 1:
                raise
            time.sleep(ATOMIC_REPLACE_DELAY_S)


def atomic_write_json(path, data):
    """原子 JSON 写 (F-022): 进程级 tmp 名 + os.replace, 强制 LF 行尾。

    release 等独立脚本的读改写落盘统一走这里, 杜绝 truncate 写撕裂
    (撕裂读会喂下游"损坏→清空"链, 同 F-019 教训)。
    2026-09-05 F-067b: 原 error_db_grow 已随 Keil 退役区拆 archive,
    从消费方名单移除。
    tmp 名带 pid = 双进程并发写同一目标不互顶 (F-023, 与 runtime 侧
    save_json_file 同口径; runtime 按脚本自含惯例保留各自拷贝)。
    F-198 T4: dump/序列化中途抛错 → unlink tmp 后原样 raise (F-133/j
    runtime 侧同口径; 残骸毒化目录扫描类消费方且掩盖失败现场)。
    成功路径 os.replace 之后语义零动 (含 replace 失败面, 见 P 面注记)。
    """
    path = str(path)
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            # F-270: flush + fsync 后再 replace —— 断电/崩溃窗口内不留
            # 空壳 (os.replace 原子, 但不等数据落盘)。
            f.flush()
            os.fsync(f.fileno())
        # fix/feedback-db-atomic-lock: 瞬时占用重试; 失败上抛由下方清理 tmp
        _atomic_replace(tmp, path)
    except BaseException:
        # BaseException: Ctrl-C / dump 失败 / replace 失败同样不留残骸;
        # 原异常原样上抛不吞不裹 (清理临时文件不掩盖主异常)。
        try:
            os.unlink(tmp)   # missing_ok 语义 (open 未及建文件时吞 FileNotFoundError)
        except OSError:
            pass
        raise


# ── 跨进程文件锁 (F-219 D3/D6) ───────────────────────────────────────────
# atomic_write_json 防的是**撕裂** (半截文件), 不防**丢更新**: 两个进程
# 各自 load 旧值、各自改、各自 replace, 后写的覆盖先写的, 先写进程的改动
# 无声蒸发。凡「读-改-写」同一 JSON 而无锁, 都有此竞态 (D3 gcc_build 写回
# config.json / D6 hw_lease 写 meta 旁车)。
#
# 锁本体 = 同 hw_lease 口径的 OS 级字节锁: Windows msvcrt.locking /
# POSIX fcntl.flock。**不是** 锁目标文件本身 (那会与 os.replace 打架:
# replace 换 inode, 锁随之失效), 而是锁一把**旁路哨兵文件** ——
# <target>.lock, 只创建不删, 生命周期与目标无关。

try:
    import fcntl as _fcntl  # noqa: F401  (POSIX)
    _HAVE_FCNTL = True
except ImportError:                  # pragma: no cover - Windows 走 msvcrt
    _HAVE_FCNTL = False

if os.name == "nt":
    import msvcrt as _msvcrt  # noqa: F401  (Windows 主平台)


def _lock_fd(fd, blocking):
    if os.name == "nt":
        mode = _msvcrt.LK_LOCK if blocking else _msvcrt.LK_NBLCK
        _msvcrt.locking(fd, mode, 1)
    elif _HAVE_FCNTL:
        op = _fcntl.LOCK_EX if blocking else _fcntl.LOCK_EX | _fcntl.LOCK_NB
        _fcntl.flock(fd, op)
    # 其他平台: 无 OS 级锁 → 退化为不加锁 (best effort, 不假装有保证)


# F-232 (N-7): 阻塞态等锁的上限。判据取"短读改写"(load→改→原子写) 的量级:
# 正常持锁时间在毫秒级, 30s 已足够覆盖慢盘/杀软扫描的抖动。超时**不降级**
# 无锁执行 —— file_lock 保护的 config.json / 发布记录是唯一事实源, 无锁
# 并发写 = 静默丢更新; 宁可响亮失败让人去看谁卡住了。
FILE_LOCK_TIMEOUT_S = 30.0


class file_lock:
    """跨进程排他锁的上下文管理器, 锁 <path>.lock 旁路哨兵。

        with file_lock(target_path):
            data = load(target_path)
            data["x"] = 1
            atomic_write_json(target_path, data)

    blocking=False 时抢不到抛 BlockingIOError (供"试一下就走"的场景);
    blocking=True (默认) 最多等 timeout 秒, 到期抛 TimeoutError (F-232 N-7:
    原实现是无限等, 持锁方挂起会把所有构建/写回一起拖停)。

    lock_path 可把哨兵挪到别处 (F-232 N-8: 发布记录锁要落在 .workbench/
    下, 不污染 releases/ 目录)。

    **不删哨兵文件**: 删了会让并发者各自新建不同 inode 而锁不到同一把锁。
    哨兵是 0 字节, 常驻无成本。
    """

    def __init__(self, target_path, blocking=True, timeout=FILE_LOCK_TIMEOUT_S,
                 lock_path=None):
        self._path = str(lock_path if lock_path is not None
                         else str(target_path) + ".lock")
        self._blocking = blocking
        self._timeout = timeout
        self._fh = None

    def _acquire_with_deadline(self):
        """非阻塞轮询到 deadline, 到期抛 TimeoutError。

        Windows 走自己的一轮 (msvcrt.LK_LOCK 自带 10×1s 重试且在超时后抛
        EDEADLOCK), POSIX 走 flock LOCK_NB 轮询 —— 两侧语义在此统一。"""
        deadline = time.monotonic() + self._timeout
        fd = self._fh.fileno()
        while True:
            try:
                self._fh.seek(0)      # msvcrt 按当前位置锁, 重试前复位
                _lock_fd(fd, blocking=False)
                return
            except OSError as e:
                if time.monotonic() >= deadline:
                    raise TimeoutError(
                        f"锁等待超时 ({self._timeout}s): {self._path} 仍被占用 "
                        f"— 持有者可能已挂起或死锁; 确认没有并发进程在跑后, "
                        f"可删除该哨兵文件重试 ({e})") from e
                time.sleep(0.05)

    def __enter__(self):
        d = os.path.dirname(self._path)
        if d:
            os.makedirs(d, exist_ok=True)
        self._fh = open(self._path, "a+b")   # a: 不截断, 跨进程共用同一 inode
        try:
            if self._blocking and self._timeout is not None:
                self._acquire_with_deadline()
            else:
                _lock_fd(self._fh.fileno(), self._blocking)
        except (OSError, BlockingIOError):
            self._fh.close()
            self._fh = None
            raise
        return self

    def __exit__(self, *exc):
        if self._fh is not None:
            try:
                if os.name == "nt":
                    _msvcrt.locking(self._fh.fileno(), _msvcrt.LK_UNLCK, 1)
                elif _HAVE_FCNTL:
                    _fcntl.flock(self._fh.fileno(), _fcntl.LOCK_UN)
            except OSError:
                pass          # 解锁失败不掩盖主流程异常
            self._fh.close()
            self._fh = None
        return False


def release_record_lock_path(workspace, tag):
    """`releases/<tag>.json` 的共用锁哨兵路径 (F-232 N-8)。

    发布记录有两个写入方: `release.py` 的 G3 落盘 (整份写) 与
    `release_audit.py --approve` 的批准回填 (读-改-写)。两个写入方各自
    加锁等于没加 —— 必须锁**同一把**, 故路径在此单点派生, 两侧都调它。
    (F-222 教训: 锁要按目标文件被全部写入方共用, 不是按脚本各管一段。)

    哨兵落在 `.workbench/` 根下而非 `releases/` 里: ① 各工程 .gitignore
    已有 `.workbench/*.lock*` 一行罩住 (F-228 L-1), 放进 releases/ 就得
    再教每个工程加一条; ② releases/ 保持"只有记录"的干净语义, 记录目录
    被 git 入库时不混入 0 字节哨兵。"""
    return os.path.join(str(workspace), ".workbench",
                        f"releases.{tag}.json.lock")


REF_PATH = os.path.join(TOOLKIT_ROOT, "data", "stm32f103-ref.json")


def load_ref():
    """读 55 外设寄存器知识库 (F-157 P2-3: gen_periph/phase_minus_one/
    rm_lookup 三份逐字拷贝收编到 Layer 0)。"""
    with open(REF_PATH, encoding="utf-8") as f:
        return json.load(f)


# ── F-284 (Phase 3): 板卡一等实体 (Board Profile) ─────────────────────────
# 三层解耦: 芯片层 data/<chip>-ref.json -> 板卡层 config/boards/<id>.json ->
# 本机层 machine.json。板卡档案只提供连接/引脚/文档提示, **不得携带
# evidence** —— 证据等级只由 verify 的运行结果产生。
BOARDS_DIR = os.path.join(TOOLKIT_ROOT, "config", "boards")
_BOARD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_BOARD_REQUIRED = ("board_id", "name", "chip", "probe", "uart", "pins", "docs")


class BoardProfileError(ValueError):
    """板卡档案缺失/非法 — 显式点名, 禁裸 traceback。"""


def _board_candidates(board_id, boards_dir=None):
    base = boards_dir or BOARDS_DIR
    for name in (f"{board_id}.json", f"{board_id}.example.json"):
        path = os.path.join(base, name)
        if os.path.isfile(path):
            return path
    return None


def list_boards(boards_dir=None):
    """列出可用 board_id (example 模板计入, 同 id 去重)。"""
    base = boards_dir or BOARDS_DIR
    ids = set()
    try:
        names = os.listdir(base)
    except OSError:
        return []
    for name in names:
        if not name.endswith(".json"):
            continue
        stem = name[:-5]
        if stem.endswith(".example"):
            stem = stem[:-len(".example")]
        if _BOARD_ID_RE.match(stem):
            ids.add(stem)
    return sorted(ids)


def board_path(board_id, boards_dir=None):
    """解析板卡档案路径; 非法 id / 不存在都抛 BoardProfileError。"""
    if not isinstance(board_id, str) or not _BOARD_ID_RE.match(board_id):
        raise BoardProfileError(
            f"非法 board_id: {board_id!r} (仅允许字母数字与 ._-)")
    path = _board_candidates(board_id, boards_dir)
    if not path:
        avail = ", ".join(list_boards(boards_dir)) or "(无)"
        raise BoardProfileError(f"板卡档案不存在: {board_id!r}; 可用: {avail}")
    return path


def load_board(board_id, boards_dir=None):
    """加载并校验板卡档案 (不改动 load_machine/load_ref 行为)。"""
    path = board_path(board_id, boards_dir)
    try:
        with open(path, encoding="utf-8") as fh:
            board = json.load(fh)
    except (OSError, ValueError) as exc:
        raise BoardProfileError(f"板卡档案不可读/损坏: {path} ({exc})") from exc
    if not isinstance(board, dict):
        raise BoardProfileError(f"板卡档案顶层非对象: {path}")
    missing = [k for k in _BOARD_REQUIRED if k not in board]
    if missing:
        raise BoardProfileError(f"板卡档案缺字段 {missing}: {path}")
    if "evidence" in board:
        raise BoardProfileError(
            f"板卡档案不得携带 evidence 字段 (板卡只是连接提示, 不是证据): {path}")
    if board.get("board_id") != board_id:
        raise BoardProfileError(
            f"板卡档案 board_id 不匹配: 文件内 {board.get('board_id')!r} "
            f"!= 请求 {board_id!r} ({path})")
    for key in ("probe", "uart", "pins"):
        if not isinstance(board[key], dict):
            raise BoardProfileError(f"板卡档案 {key} 须为对象: {path}")
    if not isinstance(board["docs"], list):
        raise BoardProfileError(f"板卡档案 docs 须为数组: {path}")
    return board


def resolve_chip_ref(chip):
    """芯片层: data/<chip>-ref.json 存在则返回路径, 否则 None (不猜)。"""
    if not isinstance(chip, str) or not _BOARD_ID_RE.match(chip):
        return None
    path = os.path.join(TOOLKIT_ROOT, "data", f"{chip}-ref.json")
    return path if os.path.isfile(path) else None


def board_from_workspace(workspace=None):
    """读工程 .workbench/config.json 的 `board` / `board_id` 键; 无则 None。

    配置缺失/不可读/未设 board 返回 None; 若 `board_id` 非法或对应板卡
    档案缺失/损坏, `load_board` 抛 `BoardProfileError` (不在此吞掉)。"""
    ws = workspace or find_project_root(os.getcwd())
    if not ws:
        return None
    cfg_path = os.path.join(ws, ".workbench", "config.json")
    if not os.path.isfile(cfg_path):
        cfg_path = os.path.join(ws, ".embeddedskills", "config.json")
    try:
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict):
        return None
    board_id = cfg.get("board") or cfg.get("board_id")
    if not board_id:
        return None
    return load_board(str(board_id))


def sha256_file(path):
    """文件字节哈希 (F-157 P2-3: release/release_audit 双份收编到 Layer 0)。"""
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_file_or_none(path):
    """文件字节摘要; 路径为空/不存在/不可读返回 None (不编造摘要)。

    M-5.1: 收编 verify._sha256_file 与 esp_runtime._sha256_file 双份实现。
    与 sha256_file 的区别: 后者保持「读不到就抛」的严格契约, 本函数给
    「缺文件 = None」的宽容契约, 供 config attestation / elf 比对这类
    「文件本来就可能不在」的调用点用。"""
    if not path:
        return None
    try:
        return sha256_file(path)
    except OSError:
        return None


def load_json_object(path):
    """读取 JSON 顶层对象 (F-2xx refactor/dedup-shared-helpers)。

    收编 evidence_export / physical_checklist 的 `_load_json` 副本。
    path == "-" 读 stdin, 否则按 UTF-8 读文件。解析错误抛
    json.JSONDecodeError (ValueError 子类); 顶层非 dict 抛 ValueError;
    文件缺失抛 OSError。"""
    if str(path) == "-":
        text = sys.stdin.read()
    else:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("JSON 顶层须为对象")
    return data


def run_git(args_, cwd):
    """运行 git 子进程 (list 参数 + cwd), 返回 (rc, stdout, stderr) (后两者 strip)。

    F-2xx: 收编 release / release_audit 逐字节相同的 `_git` 副本。
    (handoff_guard._git 语义不同——`git -C repo` + check 抛错返回字符串, 不适用本函数。)"""
    r = subprocess.run(["git"] + list(args_), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=30, cwd=cwd)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def force_utf8_streams():
    """stdout/stderr 强制 UTF-8 (F-157 P2-3: 五处 reconfigure 咒语收编)。

    F-025 先例: Windows ANSI 代码页 (GBK) 下 ensure_ascii=False 的中文
    输出会崩或乱码; StringIO 等无 reconfigure 的流静默跳过 (测试缝)。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            # F-268: errors="replace" —— 终端编码不支持时降级为替代符,
            # 不让一条不可编码字符把整段诊断输出变成 traceback。
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
