r"""公开仓 tracked 文件裸机器路径/身份碎片静态扫描钉 (F-089, F-202 扩面)。

背景: F-067b 自订"路径全部中性化为 <d-claude-root> 占位, 不允许新 commit
再回写机器路径"——但 9-05 legacy/README 与 handoff_guard docstring 还是
带了裸工作区根形态 (F-069 二审 H-1 只查了 .github/, 漏了其余 tracked 文件)。
本钉把"零裸机器路径"变成机检。

F-202 扩面 (公开仓 v0.7 复审 H-1): 原单模式只钉 <旧工作区根> 一种形态,
且只扫 .py/.md——复审实测两类漏网: ① 另一私有工作区根的路径形态入账
(CHANGELOG 豁免面 + 叙述层); ② 机器路径借 .json 夹具/数据档入仓
(fixture _meta.cli、arch-facts source_root)。据此:

  模式三族 (全部大小写不敏感):
    1. 旧工作区根两种分隔符形态 (F-089 原钉, 反斜杠/正斜杠);
    2. 私有工作区名的路径组件形态 (前后均为分隔符才算——裸提名字不算,
       账目里"某项目名"叙述属事实记录, 只钉机器路径);
    3. 用户主目录下裸数字用户名的路径形态 (**形态匹配, 不含真实值**)
       —— 借夹具入仓的守卫面; 叙述层裸数字无从机检, 靠 F-202 清洗 + 复审。
  扫描面: .py / .md / .json (F-202 加 .json)。
  豁免: F-202 原给 CHANGELOG.md 一条模式 1 豁免, 理由是"历史账目段属
  append-only 保护区 (F-069 记账纪律: 以本段为准/不改旧段), 其中的工具链
  路径是账目的一部分, 事后擦写会断证据链"。**F-218 经维护者拍板撤销**:
  ①该豁免与本文件下方 22-24 行原则自相矛盾——"账目完整性不构成公开维护者
  私有工作区布局的理由", 而模式 1 豁免的恰是工作区根; ②脱敏实测账目
  完整性未受损 (规则条数/双形态配对/461 重写/commit-map 锚全部保留, 仅
  源串改占位符指代), "会断证据链"未被证实。**现 EXEMPT_FILES 为空集**,
  账目段与普通文件同标准——日后任何账目段写机器路径即红, 与 F-202 原则
  一致。**身份碎片 (模式 2/3) 历来不享豁免**, 由
  test_no_identity_fragments_in_changelog 单独机检。

F-213 口径更正 (安全): 模式 2/3 原以 _s() 把真实身份字面量编码成 chr 码
内嵌源码, 理由是"避免自扫描命中"。chr 码完全可逆, 该做法使守卫文件本身
成为身份泄漏源——"明文零残留"字面成立, 而"PII 已清零"实质不成立。现模式 3
改为形态匹配 (Users + 分隔符 + 4~6 位数字), 不依赖任何真实值, 检测能力不减
而源码不再留可逆碎片。模式 2 (私有工作区名) 无可泛化形态, 机检能力显式降级
并登记为已知缺口, 不以可逆编码假装覆盖 (见 _PRIVATE_WS_PATTERNS)。
模式 1 的旧根名字面量沿 F-089 原式 (拼装位置不构成匹配)。

豁免清单变更纪律: 撤销豁免亦须显式——EXEMPT_FILES 空集由下方
test_exemption_list_is_empty_and_minimal 钉住; 若未来确需为某文件开模式 1
豁免, 在此处追加并**同时记账推翻 F-218 撤销决定的理由**。
"""
import os
import re
import sys
import subprocess
import unittest


# F-213: 私有工作区名 (模式 2) 的登记式锚。任意仓名没有可推导的形态, 只能
# 登记字面量; 但登记**不得内嵌真实值**——否则守卫自身成为泄漏源。故本表只
# 登记"泛化后仍具识别力、且本身非身份信息"的形态, 由维护者在新增私有工作区
# 时手工追加 pattern (F-213 起: 追加纪律 = 只写形态不写真值, 真值永不进仓)。
# 当前为空: 无任何可脱敏泛化的通用形态可锚, 私有工作区名改由 CHANGELOG
# 口径条目 + 人工复审覆盖 (机检能力缺口已在 CHANGELOG 显式登记, 不假装覆盖)。
_PRIVATE_WS_PATTERNS: list = []

# 空表时必须编译成**永不匹配**的形态: 直接 join 空列表会得到空 alternation
# `(?:)`, 它匹配一切 → 全部 tracked 文件误报。故显式走否定前瞻哨兵。
_PRIVATE_WS_ALT = ("|".join(p.pattern for p in _PRIVATE_WS_PATTERNS)
                   if _PRIVATE_WS_PATTERNS else r"(?!)")


_BS = chr(92)                                   # 反斜杠字面量
_SEP = "[/" + _BS + _BS + "/]"                  # 两种分隔符字符集
_FORBIDDEN_CLAUDE_LIKE = re.compile(
    "D:" + _SEP + "claude", re.IGNORECASE)      # F-089 原钉
# F-213 口径更正: 模式 2/3 原用 _s() 把真实身份字面量以 chr 码内嵌进源码
# ("避免自扫描命中")。但 chr 码完全可逆——任何人读一眼本文件即可还原出
# 私有工作区名与本机用户名, 守卫本身反成了泄漏源。改为**形态匹配**: 匹配
# 路径里 "用户主目录 + 纯数字目录名" 这一结构, 不依赖任何真实值, 既保住
# 检测能力又不在源码里留可逆身份碎片。
#   模式 2 私有工作区名: 无通用形态可锚 (任意仓名), 但可锚"根目录下与
#   已知工具链同级的工作区名 + 其下路径"过宽, 故改为登记式——见下方
#   PRIVATE_WS_PATTERNS 注释与 CHANGELOG 口径更正条目。
_FORBIDDEN_PRIVATE_WS = re.compile(
    _SEP + "(?:" + _PRIVATE_WS_ALT + ")" + _SEP,
    re.IGNORECASE)                              # 私有工作区名路径形态
_FORBIDDEN_USER_HOME = re.compile(
    _SEP + "Users" + _SEP + r"\d{4,6}\b",      # 形态: 主目录/数字用户名
    re.IGNORECASE)                              # 用户主目录用户名路径形态

_IDENTITY_PATTERNS = (_FORBIDDEN_PRIVATE_WS, _FORBIDDEN_USER_HOME)

# F-266: 通用兜底——不依赖任何真实值、也不依赖私有词表，只锚"个人目录"
# 这一结构形态。此前模式 1 只钉旧工作区根字面量、模式 3 只钉纯数字用户名，
# 换成另一台机器的用户名/另一块盘就全部漏网，等于"只拦自己已知的那一处"。
#
# 已知盲区（继承自模式 1，不是本次新增）：本判据要求单分隔符，所以 `.py`
# 源码里用普通字符串写的 `C:\\Users\\alice`（真实泄漏的常见形态）
# 不会命中；命中的是 raw 字符串/文档里的单分隔符形态。要覆盖转义形态须
# 对 .py 先做 unicode_escape 解码再扫，属判据变更（须重跑全仓基线）。
# 口径与 tests/test_failure_hints.py 的 `_MAINTAINER_PATH` 对齐，但**要求
# 前后都是单分隔符**：命中 raw 字符串/文档里的单分隔符形态；`.py` 里
# 被转义的双分隔符字面量是已知盲区（见下），不误红。
_FORBIDDEN_WIN_USER_DIR = re.compile(
    r"(?<![A-Za-z])[A-Za-z]:[\\/](?:Users|Documents and Settings)[\\/]",
    re.IGNORECASE)
# POSIX 侧同理：/home/<name>/ 与 /Users/<name>/。
# runner 是 CI 工作区的固定用户名（/home/runner/work/... 是 GitHub Actions
# 的正常路径），显式放行，否则这条兜底会拦住 CI 自己的 walkthrough 夹具。
_FORBIDDEN_POSIX_USER_DIR = re.compile(
    _SEP + r"(?:home|Users)" + _SEP + r"(?!runner\b)[A-Za-z0-9_.-]+" + _SEP,
    re.IGNORECASE)

# 通用绝对路径覆盖确认 (F-266 起):
#   - `<盘符>:\Users\<name>` / `<盘符>:/Users/<name>`  → _FORBIDDEN_WIN_USER_DIR
#   - `/home/<name>/` / `/Users/<name>/`               → _FORBIDDEN_POSIX_USER_DIR
#   - 工作区根 `<盘符>:\claude`(含 claude-embed 等子目录) → _FORBIDDEN_CLAUDE_LIKE (模式 1)
# 三族共同覆盖了"用户主目录"与"本仓工作区根"两类真实泄漏向量。
#
# **裸盘符根 (`<盘符>:\任意子目录`) 不做泛化匹配**, 这是有意为之而非缺口:
# 仓内 test fixture 用大量合成盘符路径 (`X:/proj`、`X:/ws`、`X:/nope` 之类)
# 作为纯数据样例, 本守卫文件自身的夹具也用运行时拼装的样本; 一条 `[A-Za-z]:[\\/]`
# 泛化正则会把这些合法合成样例与本文件自测一并误红。真实个人路径的识别力
# 由上面的 "Users/home 目录" + "工作区根" 两族承担, 不靠裸盘符兜底。


def _compile_extra_private_patterns(raw):
    """`ETK_EXTRA_PRIVATE_PATTERNS` → 已编译模式表（F-266）。

    私有仓库名/敏感词没有可推导的形态：把真值硬编码进公开仓，守卫自身就成了
    泄漏源（F-213 的教训）。故只提供**注入缝**——本地或 CI Secrets 设该环境
    变量（分号分隔的正则串），守卫按同一套扫描面执行；未设置 = 空表，
    默认行为与之前逐字节一致。

    非法正则立刻抛 ValueError 并点名变量：静默忽略等于这道门假装开着。
    """
    patterns = []
    for chunk in (raw or "").split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            patterns.append(re.compile(chunk, re.IGNORECASE))
        except re.error as e:
            raise ValueError(
                f"ETK_EXTRA_PRIVATE_PATTERNS 含非法正则 {chunk!r}: {e}") from e
    return patterns


_EXTRA_PATTERNS = _compile_extra_private_patterns(
    os.environ.get("ETK_EXTRA_PRIVATE_PATTERNS"))


class TrackedFilePathHygieneTests(unittest.TestCase):
    FORBIDDEN = [
        _FORBIDDEN_CLAUDE_LIKE,
        _FORBIDDEN_PRIVATE_WS,
        _FORBIDDEN_USER_HOME,
        _FORBIDDEN_WIN_USER_DIR,      # F-266: 通用兜底 (任意盘符 + Users/)
        _FORBIDDEN_POSIX_USER_DIR,    # F-266: 通用兜底 (/home//Users/ 个人目录)
    ] + list(_EXTRA_PATTERNS)         # F-266: ETK_EXTRA_PRIVATE_PATTERNS 注入缝
    EXEMPT_FILES = set()   # F-218: 空集 (原 {"CHANGELOG.md"} 已撤销, 见模块 docstring)
    SCAN_EXTS = (".py", ".md", ".json")         # F-202: +.json (fixture/_meta 面)

    def _tracked_files(self):
        out = subprocess.run(
            ["git", "ls-files"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        return [f for f in out.stdout.splitlines()
                if f and f.endswith(self.SCAN_EXTS)]

    def test_no_bare_workspace_root_in_tracked_files(self):
        hits = []
        for f in self._tracked_files():
            base = os.path.basename(f)
            if base in self.EXEMPT_FILES:
                continue
            if not os.path.exists(f):
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                for i, line in enumerate(fh, 1):
                    for pat in self.FORBIDDEN:
                        if pat.search(line):
                            hits.append(f"{f}:{i} ({pat.pattern})")
                            break
        self.assertEqual(
            hits, [],
            "tracked 文件出现裸机器路径/身份碎片 (F-089+F-202 扫描钉):\n"
            + "\n".join(hits))

    def test_exemption_list_is_empty_and_minimal(self):
        """豁免清单显式声明且为空——防静默扩大豁免面 (F-218 撤销 CHANGELOG 豁免后)。

        旧版此处钉 {"CHANGELOG.md"}, 现钉空集: 账目段与普通文件同标准, 与
        本文件"账目完整性不构成公开维护者私有工作区布局的理由"原则一致。
        空集意味着**任何** tracked 文件 (含 CHANGELOG) 出现模式 1 即红。"""
        self.assertEqual(self.EXEMPT_FILES, set())


class ChangelogIdentityFragmentTests(unittest.TestCase):
    """CHANGELOG 豁免面窄域复检 (F-202): 模式 1 (工具链旧根路径) 享账目
    append-only 豁免; 身份碎片 (私有工作区路径/本机用户名) 不享——
    公开仓账目里零容忍, 独立机检防再犯 (复审 H-1 实锤过叙述层回归)。"""

    def test_no_identity_fragments_in_changelog(self):
        path = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "CHANGELOG.md")
        hits = []
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh, 1):
                for pat in _IDENTITY_PATTERNS:
                    if pat.search(line):
                        hits.append(f"CHANGELOG.md:{i} ({pat.pattern})")
                        break
        self.assertEqual(
            hits, [],
            "CHANGELOG 出现身份碎片路径 (F-202 窄域钉, 账目豁免不含身份面):\n"
            + "\n".join(hits))


_W = chr(92)          # 反斜杠; 样本在运行时拼装, 源码里不留完整路径形态


def _win_path(drive, *parts):
    return drive + ":" + _W + _W.join(parts)


class GenericFallbackPatternTests(unittest.TestCase):
    """F-266: 通用兜底与注入缝的行为钉。

    这些用例只锚"扫描器判什么"，不碰真实身份值——新增一条兜底规则前先在这里
    证明它拦得住典型泄漏形态、又不会误伤仓库里合法的路径叙述。
    """

    def test_windows_user_dir_generic_matches_any_drive_and_name(self):
        for sample in (
                _win_path("C", "Users", "alice", "repo", "x.py"),
                _win_path("D", "Users", "bob", "AppData", "Roaming", "y.json"),
                "e:/" + "/".join(("Users", "carol", "z.md")),
                _win_path("F", "Documents and Settings", "dave", "a.c")):
            self.assertIsNotNone(_FORBIDDEN_WIN_USER_DIR.search(sample), sample)

    def test_windows_user_dir_generic_ignores_escaped_literal(self):
        # 源码/文档里被转义的形态 (连续两个反斜杠) 是"叙述", 不是机器路径。
        escaped = "   C:" + _W + _W + "Users" + _W + _W + "RUNNER~1 展开成长名"
        self.assertIsNone(_FORBIDDEN_WIN_USER_DIR.search(escaped))

    def test_posix_user_dir_generic_matches(self):
        for sample in ("/" + "/".join(("home", "alice", "project", "fw.c")),
                       "/" + "/".join(("Users", "bob", "tool", "run.sh"))):
            self.assertIsNotNone(_FORBIDDEN_POSIX_USER_DIR.search(sample), sample)

    def test_posix_user_dir_generic_allows_ci_runner(self):
        self.assertIsNone(_FORBIDDEN_POSIX_USER_DIR.search(
            "/" + "/".join(("home", "runner", "work", "repo", "x.elf"))))

    def test_workspace_root_drive_family_matches(self):
        # 工作区根驱动盘家族 (工作区根及其子目录) 由模式 1
        # `_FORBIDDEN_CLAUDE_LIKE` 覆盖, 两种分隔符形态都算。样本在运行时
        # 拼装, 源码里不留完整路径字面量 (防自扫描命中)。
        for sample in (_win_path("D", "claude", "embedded-toolkit", "x.py"),
                       "D:" + "/" + "/".join(("claude-embed", "hw", "y.c"))):
            self.assertIsNotNone(_FORBIDDEN_CLAUDE_LIKE.search(sample), sample)

    def test_private_ws_patterns_stays_empty(self):
        # F-213 约定: 私有工作区名 (模式 2) 登记表保持空, 真实值永不进仓。
        # 任意仓名无可推导形态, 故机检能力显式降级并登记为已知缺口 (见本
        # 模块 docstring); 不得以可逆编码或真实名称回填。
        self.assertEqual(_PRIVATE_WS_PATTERNS, [])

    def test_env_injection_compiles_patterns(self):
        pats = _compile_extra_private_patterns("secretws;[a-z]+-private")
        self.assertEqual([p.pattern for p in pats],
                         ["secretws", "[a-z]+-private"])
        self.assertTrue(pats[0].search("D:" + "/" + "secretws/fw.c"))

    def test_env_injection_empty_is_noop(self):
        self.assertEqual(_compile_extra_private_patterns(""), [])
        self.assertEqual(_compile_extra_private_patterns(None), [])

    def test_env_injection_invalid_regex_is_loud(self):
        with self.assertRaises(ValueError) as ctx:
            _compile_extra_private_patterns("ok;([unclosed")
        self.assertIn("ETK_EXTRA_PRIVATE_PATTERNS", str(ctx.exception))

    def test_env_injection_is_wired_into_forbidden_list(self):
        """真接线检查: 带环境变量 import 本模块, 模式必须出现在 FORBIDDEN 里。

        只比 `_EXTRA_PATTERNS` 的长度是自证——把 FORBIDDEN 末尾的
        `+ list(_EXTRA_PATTERNS)` 删掉也不会红。故开子进程重导入一次。
        """
        code = (
            "import sys; sys.path.insert(0, 'tests');"
            "import test_source_hygiene_paths as m;"
            "print(any(p.pattern == 'secretws'"
            " for p in m.TrackedFilePathHygieneTests.FORBIDDEN))")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, ETK_EXTRA_PRIVATE_PATTERNS="secretws")
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=root,
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "True")


if __name__ == "__main__":
    unittest.main()
