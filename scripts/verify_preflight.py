"""preflight 校验 (verify 拆分 · preflight)。

从 ``verify.py`` 下沉的**烧录前校验逻辑**：工程配置装载、HIL 来源守卫、
期望正则的编译期预检、配置摘要（attestation）。纯校验/装载，不含流程编排
（编排外壳 ``_prepare_context`` 仍在 ``verify.py``）。
"""
import json
import os
import re

from wb_common import sha256_file_or_none


class ConfigError(ValueError):
    """工程配置非法 (.workbench/config.json JSON 损坏 / 非 UTF-8)。
    与 M1 的 ExpectationError 同款前置拦截: 损坏文件报友好错误而非裸 traceback"""


class BadPatternError(Exception):
    """F-217: 期望正则非法。抛异常而非自行sys.exit, 交信封统一出口。

    F-216 审查 C-2: 旧实现末句直接 `sys.exit(1)`, 不经 _fail_with_envelope
    /_output —— `--json` 消费方拿到 **0 字节 stdout**, JUnit 也不落盘。
    `SystemExit` 被 main() 的 `except SystemExit: raise` 显式放行, 信封
    结构上够不着它。这正是本单要消灭的"最该报错时机器可读性归零"。
    """


class PreflightError(SystemExit):
    """H-2: 预检/门禁拒绝, 走 _output 唯一出口 (含 --json 与 --junit-xml)。

    继承 `SystemExit` 是刻意的: 既保留既有调用方/测试对 `SystemExit` 的
    预期与退出码语义 (exit_code 落到 .code), 又让 main() 能在 `except
    SystemExit: raise` 之前拦下它、补出结构化 JSON / JUnit —— 旧实现
    直接 `print(stderr)+sys.exit`, `--json` 下 stdout 零字节、JUnit 不落盘。
    """

    def __init__(self, status, message, exit_code=1, details=None):
        super().__init__(exit_code)
        self.status = status
        self.message = message
        self.exit_code = exit_code
        self.details = list(details or [])


def load_config(project_root: str) -> dict:
    """加载工程级配置 (.workbench/config.json, 兜底 .embeddedskills)

    JSON 损坏/非 UTF-8 抛 ConfigError (main() 捕获后友好退出, F-002)"""
    for marker in (".workbench/config.json", ".embeddedskills/config.json"):
        config_path = os.path.join(project_root, marker)
        if os.path.isfile(config_path):
            try:
                with open(config_path, encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise ConfigError(f"{config_path} 不可解析: {e}") from e
    raise FileNotFoundError("工程内未找到 .workbench/config.json")


# F-046: HIL 任务 (flash / capture) 入口来源白名单 (2026-09-02 方案四-1)
#   manual    = 开发者手动 CLI 调起 (默认, 兼容现有 VS Code verify 任务)
#   schedule  = 定时任务 / cron 拉起 (release 门禁脚本会用)
#   dispatch  = 事件触发 / Harness 派发 (AI 工作流注入 origin=dispatch)
# 白名单外值一律 ValueError: 防止上游 typo 静默回落 manual, 绕过审计
HIL_ORIGINS = ("manual", "schedule", "dispatch")


def enforce_hil_origin(origin: str, require_schedule_origin: bool) -> tuple[bool, str]:
    """F-046 守卫: HIL 步骤 (flash / capture) 是否放行.

    Args:
        origin: 任务来源, 必须在 HIL_ORIGINS 白名单内, 否则抛 ValueError
        require_schedule_origin: --require-schedule-origin 旗标, 开启时拒绝 manual

    Returns:
        (allowed, reason): allowed=False 时 reason 给用户看的提示文本
    """
    if origin not in HIL_ORIGINS:
        raise ValueError(
            f"task_origin 非法: {origin!r}, 须为 {HIL_ORIGINS} 之一")
    if require_schedule_origin and origin == "manual":
        return False, (
            "HIL 任务 (flash/capture) 拒绝 manual 触发: "
            "请通过 schedule (CI/release 门禁) 或 dispatch (Harness 派发) 拉起, "
            "或去掉 --require-schedule-origin 旗标")
    return True, ""


# 本次运行依据的配置摘要 (装载时算一次, 出口处再算一次比对)。
# 与 agentic-hil 的 config_in_force 同向: 只写路径没用——路径在整个工程
# 生命周期里是常量, 而内容是变量; 报告要能回答"这次跑的是哪份配置,
# 以及它在跑的过程中有没有被人改过"。
_CONFIG_ATTESTATION: dict = {}


def _sha256_file(path: str | None) -> str | None:
    """文件字节摘要; 读不到返回 None (M-5.1: 薄封装 wb_common 共享实现)。"""
    return sha256_file_or_none(path)


def _record_config_attestation(project_root: str) -> None:
    """记下本次装载的那份 config 的路径与摘要 (供出口处写进报告)。"""
    _CONFIG_ATTESTATION.clear()
    for marker in (".workbench/config.json", ".embeddedskills/config.json"):
        config_path = os.path.join(project_root, marker)
        if os.path.isfile(config_path):
            _CONFIG_ATTESTATION.update({
                "path": config_path,
                "rel": marker.replace(os.sep, "/"),
                "sha256": _sha256_file(config_path),
            })
            return


def _attach_config_attestation(result: dict) -> None:
    """出口处把配置摘要写进 result (所有退出路径共用 _output, 故挂在那里)。

    `sha256` = 装载那一刻, `file_sha256` = 收尾那一刻, `diverged_from_file`
    说明跑的过程中配置被改过。字段缺席而非 null: 没记到装载摘要就跑不到
    这里, 缺席是有意义的。
    """
    loaded = _CONFIG_ATTESTATION.get("sha256")
    if not loaded:
        return
    now = _sha256_file(_CONFIG_ATTESTATION.get("path"))
    result.setdefault("config_attestation", {
        "path": _CONFIG_ATTESTATION.get("rel", ".workbench/config.json"),
        "sha256": loaded,
        "file_sha256": now,
        "diverged_from_file": now != loaded,
    })


def _fail_fast_on_bad_patterns(config, *, load_expectations, expectation_error,
                               workspace):
    """F-216/F-217: 编译期校验期望正则, 非法即烧录前拦下。

    三号复审转述的 A1-③: 旧实现把 re.search 放在判定阶段, 非法正则要等
    构建+烧录+采集全跑完才抛 re.error——白烧一次板子。此处与 GAP-F-19 同处
    _prepare_context (烧录前)。

    **来源只两条, 且刻意不重复实现 manifest 侧判据**:
      · legacy config.verify.expect_patterns (F-104 迁移后已整体失效, 但
        配置里留个坏正则本身就是配置错误, 故仍校验)
      · manifest expectations.json —— **不手写解析**, 直接复用
        load_expectations()。它已含 E5 正则预编译判据
        (expectations.py:117, 注释明写"惰性编译会把非法正则拖到烧录后")。
        F-216 曾在这里手写一份拷贝并读错键名 (`items` 而非真实 schema 的
        `expectations`), 造出一条永不生效的假防线 (审查 C-1)。

    **CLI 不在此列**: F-216 曾声称覆盖 `--expect-pattern`, 但该参数在
    argparse 里根本不存在 (审查 H-1), 是条死分支。
    """
    bad = []

    def check(patterns, where):
        for p in (patterns or []):
            try:
                re.compile(p)
            except (re.error, TypeError) as e:   # F-217 M-3: 非字符串抛 TypeError
                bad.append(f"{where}: {p!r} — {e}")

    verify_cfg = (config.get("verify") or {})
    check(verify_cfg.get("expect_patterns"), "config.verify.expect_patterns")

    # manifest: 复用既有单一事实源, 不手写解析 (F-217 C-1)
    try:
        load_expectations(workspace)
    except expectation_error as e:
        bad.append(f"expectations.json: {e}")
    except Exception as e:                        # 损坏等非预期形态也不放过
        bad.append(f"expectations.json 不可读: {type(e).__name__}: {e}")

    if bad:
        raise BadPatternError(
            "期望正则非法 (烧录前拦截, 不白跑一轮硬件):\n  - "
            + "\n  - ".join(bad))
