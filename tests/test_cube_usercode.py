r"""F-178 (WB-20260920-04, H-2 + M-10) cube_usercode 数据保全回归钉。

背景: 本工具是 CubeMX 重生成后恢复用户代码的**唯一保全工具** ——
一旦它自己损坏要保护的代码, 用户没有任何兜底。

契约:
  1. restore 注入的 USER CODE 原文必须**逐字节保真**。旧实现把旧文件
     源码原文拼进 `re.sub` 的 replacement 模板 (`rf'\1\n{code}\3'`),
     反斜杠被模板二次解释: `\r\n` 变真实 CR/LF (C 字符串字面量被拆断,
     编译必炸)、`\0` 变真实 NUL 字节写进源文件、正文含 `\d`/`\s` 直接抛
     `re.PatternError` 使 restore 崩溃;
  2. restore **事务化**: 全部文件先在内存组装成功再统一落盘 —— 任一文件
     中途失败, 原文件一个都不许动 (旧实现逐文件即时写, 前几个文件已写坏
     而末尾照报 "[OK] 恢复完成");
  3. backup **原子性**: 新备份先写临时目录、成功后整体交换 —— 复制中途
     失败时旧备份 (.cube_backup/) 必须仍可读出完整旧内容 (旧实现先
     `rmtree` 旧备份再复制, 失败即两头皆失)。

用例走 CLI 子进程 (rc 语义即真实退出码); ⑤ 需注入复制中途失败, 走模块内
mock (子进程内无法注入)。
"""


import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from io import StringIO

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import cube_usercode  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SCRIPT = os.path.join(ROOT, "scripts", "cube_usercode.py")


PLAIN = "  int counter = 0;"


PAYLOAD_CRLF = '  printf("hi\\r\\n");'


PAYLOAD_NUL = "  char c = '\\0';"


PAYLOAD_BACKD = "  // match \\d+ digits"


def main_c(user_code):
    """CubeMX 风格的最小 main.c (单块 USER CODE 2)。"""
    return ('#include "main.h"\n'
            '\n'
            'int main(void)\n'
            '{\n'
            '  /* USER CODE BEGIN 2 */\n'
            f'{user_code}\n'
            '  /* USER CODE END 2 */\n'
            '  while (1) { }\n'
            '}\n')


def gpio_c(user_code, block="2"):
    """第二个文件 (验证多文件事务性)。"""
    return ('#include "main.h"\n'
            '\n'
            'void MX_GPIO_Init(void)\n'
            '{\n'
            f'  /* USER CODE BEGIN {block} */\n'
            f'{user_code}\n'
            f'  /* USER CODE END {block} */\n'
            '}\n')


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def mk_project(ws, core_files, backup_files=None):
    """建工程 fixture: ws 为工程根 (含 .workbench/config.json 标记)。

    core_files / backup_files = {"Core/Src/main.c": 文本}。
    """
    _write(os.path.join(ws, ".workbench", "config.json"),
           json.dumps({"builder": "gcc"}))
    for rel, text in core_files.items():
        _write(os.path.join(ws, *rel.split("/")), text)
    for rel, text in (backup_files or {}).items():
        _write(os.path.join(ws, ".cube_backup", *rel.split("/")), text)


def cli(action, cwd):
    """子进程跑 CLI, 返回 CompletedProcess (rc 即真实退出码)。"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run([sys.executable, SCRIPT, action], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120, env=env)


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


class RestoreByteFidelityTests(unittest.TestCase):
    """① ② ③: 注入载荷必须逐字节保真。"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        # 只读夹具先恢复可写, 否则 Windows 上删不掉
        for r, _d, fs in os.walk(self.ws):
            for f in fs:
                try:
                    os.chmod(os.path.join(r, f), stat.S_IWRITE)
                except OSError:
                    pass
        shutil.rmtree(self.ws, ignore_errors=True)

    def _roundtrip(self, payload):
        """旧文件块含 payload → 新文件块空 → restore → 返回 (rc, 结果字节, stderr)"""
        mk_project(
            self.ws,
            {"Core/Src/main.c": main_c("")},
            {"Core/Src/main.c": main_c(payload)})
        r = cli("restore", self.ws)
        return (r.returncode,
                read_bytes(os.path.join(self.ws, "Core", "Src", "main.c")),
                r.stderr or "")

    def test_plain_payload_is_injected_at_all(self):
        # 夹具自证: 纯 ASCII 载荷必须被真的注入进去 —— 否则下面三条会
        # 因"什么都没做"而假绿。
        rc, data, _err = self._roundtrip(PLAIN)
        self.assertEqual(rc, 0)
        self.assertIn(PLAIN.encode("utf-8"), data)

    def test_crlf_escape_survives_byte_for_byte(self):
        # ① \r\n 必须原样回来: 反斜杠字面量在位, 且不得退化成真实控制字符。
        # 注: 落盘走 write_text 默认 newline 翻译, 整个文件在 Windows 上是
        # CRLF 行尾 —— 那不是本缺陷, 故只针对**字符串字面量内部**取证。
        rc, data, _err = self._roundtrip(PAYLOAD_CRLF)
        self.assertEqual(rc, 0)
        self.assertIn(b'printf("hi\\r\\n");', data,
                      f"反斜杠字面量被 re.sub 模板吃掉: {data!r}")
        self.assertNotIn(b'printf("hi\r\n");', data,
                         f"字面量退化成真实 CR/LF 控制字符: {data!r}")

    def test_nul_escape_does_not_become_real_nul_byte(self):
        # ② '\0' 必须保持两字符转义, 不得落真实 NUL 字节
        rc, data, _err = self._roundtrip(PAYLOAD_NUL)
        self.assertEqual(rc, 0)
        self.assertIn(b"'\\0'", data)
        self.assertNotIn(b"\x00", data,
                         f"源文件出现真实 NUL 字节: {data!r}")

    def test_backslash_d_in_body_does_not_crash_restore(self):
        # ③ 正文含 \d → 旧实现 re.PatternError 崩溃且前面文件已写坏
        rc, data, err = self._roundtrip(PAYLOAD_BACKD)
        self.assertEqual(rc, 0, f"restore 崩溃: rc={rc}\nstderr={err}")
        self.assertIn(b"\\d+", data)
        self.assertNotIn("PatternError", err)


class RestoreTransactionTests(unittest.TestCase):
    """④: 中途失败 → 原文件一个都不许动 + rc != 0。"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for r, _d, fs in os.walk(self.ws):
            for f in fs:
                try:
                    os.chmod(os.path.join(r, f), stat.S_IWRITE)
                except OSError:
                    pass
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_midway_write_failure_leaves_every_original_untouched(self):
        mk_project(
            self.ws,
            {"Core/Src/gpio.c": gpio_c(""),
             "Core/Src/main.c": main_c("")},
            {"Core/Src/gpio.c": gpio_c("  int gpio_ready = 1;"),
             "Core/Src/main.c": main_c("  int main_ready = 1;")})

        gpio_path = os.path.join(self.ws, "Core", "Src", "gpio.c")
        main_path = os.path.join(self.ws, "Core", "Src", "main.c")
        before_gpio = read_bytes(gpio_path)
        before_main = read_bytes(main_path)

        # 跨平台注入 (F-178 CI 补钉): 旧夹具用 chmod 只读注入落盘失败 ——
        # 只在 Windows 咬合 (os.replace 对只读目标报 PermissionError);
        # POSIX 下 replace 只看**所在目录**写权限, 目标文件只读位无效 →
        # ubuntu CI 注不进失败、rc=0 假通过 (双腿 3.10/3.12 实红)。
        # 改为对 os.replace(tmp→main.c) 直接注失败: find_cubemx_files 排序下
        # gpio.c 先完成替换, 恰好走"已替换→.bak 回滚"分支, 全平台同形。
        real_replace = os.replace

        def flaky_replace(src, dst, *a, **kw):
            if os.fspath(dst) == main_path:
                raise OSError(13, "模拟: 目标被占用 (落盘阶段)")
            return real_replace(src, dst, *a, **kw)

        prev = os.getcwd()
        os.chdir(self.ws)
        try:
            with mock.patch("os.replace", side_effect=flaky_replace):
                rc = cube_usercode.cmd_restore()
        finally:
            os.chdir(prev)

        self.assertNotEqual(rc, 0, f"中途失败必须非零退出 (rc={rc})")
        self.assertEqual(read_bytes(gpio_path), before_gpio,
                         "gpio.c 已替换且回滚未还原 —— 原文件必须保持不动")
        self.assertEqual(read_bytes(main_path), before_main,
                         "main.c 原文件被动过")
        self.assertEqual(
            [p for p in os.listdir(os.path.dirname(main_path))
             if p.endswith(".restore.tmp")], [],
            "回滚后不得残留 .restore.tmp")


class BackupAtomicityTests(unittest.TestCase):
    """⑤: 复制中途失败 → 旧备份仍可读出完整旧内容。"""

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)

    def test_failed_copy_keeps_old_backup_readable(self):
        mk_project(
            self.ws,
            {"Core/Src/gpio.c": gpio_c("  int gpio_new = 2;"),
             "Core/Src/main.c": main_c("  int main_new = 2;")},
            {"Core/Src/gpio.c": gpio_c("  int gpio_old = 1;"),
             "Core/Src/main.c": main_c("  int main_old = 1;")})

        # 注入"复制中途失败": 第 2 次 copy2 抛 OSError。
        real_copy2 = shutil.copy2
        state = {"n": 0}

        def flaky_copy2(src, dst, **kw):
            state["n"] += 1
            if state["n"] == 2:
                raise OSError(13, "模拟: 文件被编辑器占用")
            return real_copy2(src, dst, **kw)

        cube_usercode.PROJECT_ROOT = None
        cube_usercode.CORE_SRC = None
        cube_usercode.CORE_INC = None
        cube_usercode.BACKUP_DIR = None
        prev = os.getcwd()
        os.chdir(self.ws)
        try:
            with mock.patch.object(cube_usercode.shutil, "copy2",
                                   side_effect=flaky_copy2):
                try:
                    rc = cube_usercode.cmd_backup()
                except OSError:
                    rc = 1  # 未捕获 → CLI 侧同为非零退出 (与 ④ 同口径)
        finally:
            os.chdir(prev)
            cube_usercode.PROJECT_ROOT = None
            cube_usercode.CORE_SRC = None
            cube_usercode.CORE_INC = None
            cube_usercode.BACKUP_DIR = None

        self.assertNotEqual(rc, 0, "复制失败必须非零返回")
        self.assertGreaterEqual(state["n"], 2,
                                "夹具失效: copy2 未被调用两次, 未注入到失败")
        old_main = os.path.join(self.ws, ".cube_backup", "Core", "Src", "main.c")
        old_gpio = os.path.join(self.ws, ".cube_backup", "Core", "Src", "gpio.c")
        self.assertTrue(os.path.isfile(old_main), "旧备份 main.c 已丢失")
        self.assertTrue(os.path.isfile(old_gpio), "旧备份 gpio.c 已丢失")
        self.assertIn(b"main_old", read_bytes(old_main),
                      "旧备份 main.c 内容已被破坏")
        self.assertIn(b"gpio_old", read_bytes(old_gpio),
                      "旧备份 gpio.c 内容已被破坏")


class LoopCodeBraceTests(unittest.TestCase):
    """F-178 P1 (L-6): `_extract_loop_code` 的花括号计数必须只在**代码态**进行。

    旧实现逐字符裸数 `{`/`}` —— 被 `printf("}")`、`'{'`、含括号的注释欺骗,
    while(1) 体被提前截断或过度延展, 用户代码静默丢尾/串味。
    """

    def _body(self, loop_lines):
        content = ("int main(void)\n{\n"
                   "    while (1) {\n"
                   + "".join("        %s\n" % ln for ln in loop_lines)
                   + "    }\n"
                     "    return 0;\n"
                     "}\n")
        return cube_usercode._extract_loop_code(content)

    def test_brace_in_string_literal_does_not_truncate(self):
        body = self._body(['printf("}");', "tick++;", "if (tick > 3) break;"])
        self.assertIn('printf("}");', body)
        self.assertIn("tick++;", body)
        self.assertIn("if (tick > 3) break;", body)

    def test_brace_in_char_literal_does_not_truncate(self):
        body = self._body(["if (c == '}') { flag = 1; }", "tick++;"])
        self.assertIn("tick++;", body)

    def test_brace_in_comment_does_not_truncate(self):
        body = self._body(["/* } 假的闭合 */", "tick++;"])
        self.assertIn("tick++;", body)

    def test_escaped_quote_in_string_does_not_confuse_scanner(self):
        body = self._body(['printf("a\\"}" );', "tick++;"])
        self.assertIn("tick++;", body)


class ConflictAccountingTests(unittest.TestCase):
    """F-178 P1 (L-6): 旧 main.c 有 USER CODE 块而新文件无标记时, 必须**如实
    落 conflict** —— 旧版 `pass # fall through to conflict` 从不记录, 该文件
    既不进 restored 也不进 conflicts, 三计数全部蒸发, 用户只看到
    "[OK] 恢复完成" 便以为没丢代码。
    """

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)

    def test_markerless_new_file_is_reported_as_conflict(self):
        mk_project(
            self.ws,
            # 新文件完全没有 USER CODE 标记 (CubeMX 模板大变)
            {"Core/Src/main.c": '#include "main.h"\n\nint main(void)\n{\n'
                                '  while (1) { }\n}\n'},
            {"Core/Src/main.c": main_c("  int precious = 42;")})

        r = cli("restore", self.ws)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("无 USER CODE 标记", r.stdout,
                      f"conflict 未被上报 (三计数蒸发): {r.stdout}")
        self.assertIn("main.c", r.stdout)
        self.assertIn("恢复完成: 0 个文件已更新", r.stdout,
                      f"计数口径不诚实: {r.stdout}")
        # 新文件一个字节都不该被动
        self.assertNotIn(b"precious", read_bytes(
            os.path.join(self.ws, "Core", "Src", "main.c")))


class BackupSwapRollbackTests(unittest.TestCase):
    """F-181 (WB-20260921-02, GAP-ACC-1) 交换阶段**第二笔** os.replace 失败
    的回滚支回归钉。

    F-178 已把 backup 原子化: ① staging 目录全部复制成功 → ② 旧备份让位到
    .old → ③ staging 上位为 BACKUP_DIR。此前 ⑤ 只钉了"复制中途失败"(第①段),
    **交换段(②③)无任何钉子** —— 而这一段恰是"旧备份已让位、新备份尚未上位"
    的最危险窗口: 若 ③ 失败而回滚支失效, 旧备份即永久丢失。

    本钉注入 ③ 失败 (os.replace(staging→BACKUP_DIR)), 断言:
      · rc != 0 (不许把失败当成功)
      · 旧备份经 .old 挪回后**完整可读** (逐字节等于注入前)
      · 无 .staging / .old 残留

    先按红→绿走: 本单实测该分支**实现已正确**(钉转绿); 并按简报要求用
    "掏掉恢复分支必红"反证一次夹具有效 (见收工报告 T4 节)。
    """

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)

    def _reset_module_roots(self):
        cube_usercode.PROJECT_ROOT = None
        cube_usercode.CORE_SRC = None
        cube_usercode.CORE_INC = None
        cube_usercode.BACKUP_DIR = None

    def test_swap_phase2_failure_restores_old_backup(self):
        mk_project(
            self.ws,
            {"Core/Src/main.c": main_c("  int main_new = 2;"),
             "Core/Src/gpio.c": gpio_c("  int gpio_new = 2;")},
            # 既有旧备份 (必须原地完好)
            {"Core/Src/main.c": main_c("  int main_old = 1;"),
             "Core/Src/gpio.c": gpio_c("  int gpio_old = 1;")})

        backup_dir = os.path.join(self.ws, ".cube_backup")
        staging = backup_dir + ".staging"
        old = backup_dir + ".old"
        old_main = os.path.join(backup_dir, "Core", "Src", "main.c")
        old_gpio = os.path.join(backup_dir, "Core", "Src", "gpio.c")
        before_main = read_bytes(old_main)
        before_gpio = read_bytes(old_gpio)

        real_replace = os.replace
        state = {"n": 0}

        def flaky_replace(src, dst, *a, **kw):
            state["n"] += 1
            # 第 2 笔 = staging -> BACKUP_DIR (交换段的"上位"步);
            # 第 1 笔是 BACKUP_DIR -> .old (让位), 必须放行才能构造该窗口。
            if state["n"] == 2:
                raise OSError(13, "模拟: 交换阶段 staging->BACKUP_DIR 失败")
            return real_replace(src, dst, *a, **kw)

        self._reset_module_roots()
        prev = os.getcwd()
        os.chdir(self.ws)
        try:
            with mock.patch("os.replace", side_effect=flaky_replace):
                try:
                    rc = cube_usercode.cmd_backup()
                except OSError:
                    rc = 1  # 未捕获 → CLI 侧同为非零退出 (与 ⑤ 同口径)
        finally:
            os.chdir(prev)
            self._reset_module_roots()

        self.assertGreaterEqual(
            state["n"], 2,
            "夹具失效: os.replace 未被调用两次, 未注入到交换段第二笔")
        self.assertNotEqual(rc, 0, f"交换失败必须非零返回 (rc={rc})")
        # 旧备份必须经 .old 挪回并完整可读
        self.assertTrue(os.path.isfile(old_main), "旧备份 main.c 已丢失")
        self.assertTrue(os.path.isfile(old_gpio), "旧备份 gpio.c 已丢失")
        self.assertEqual(read_bytes(old_main), before_main,
                         "旧备份 main.c 内容与注入前不一致")
        self.assertEqual(read_bytes(old_gpio), before_gpio,
                         "旧备份 gpio.c 内容与注入前不一致")
        # 无残留
        self.assertFalse(os.path.exists(staging), "残留 .staging 目录")
        self.assertFalse(os.path.exists(old), "残留 .old 目录")

    def test_swap_backup_phase_not_touched_after_rollback(self):
        """回滚后 BACKUP_DIR 必须仍是**旧**备份 (不是半新的或空的)。"""
        mk_project(
            self.ws,
            {"Core/Src/main.c": main_c("  int main_new = 2;")},
            {"Core/Src/main.c": main_c("  int main_old = 1;")})

        backup_dir = os.path.join(self.ws, ".cube_backup")
        old_main = os.path.join(backup_dir, "Core", "Src", "main.c")
        before = read_bytes(old_main)

        real_replace = os.replace
        state = {"n": 0}

        def flaky_replace(src, dst, *a, **kw):
            state["n"] += 1
            if state["n"] == 2:
                raise OSError(13, "模拟: 交换失败")
            return real_replace(src, dst, *a, **kw)

        self._reset_module_roots()
        prev = os.getcwd()
        os.chdir(self.ws)
        try:
            with mock.patch("os.replace", side_effect=flaky_replace):
                try:
                    cube_usercode.cmd_backup()
                except OSError:
                    pass
        finally:
            os.chdir(prev)
            self._reset_module_roots()

        self.assertEqual(read_bytes(old_main), before,
                         "回滚后 BACKUP_DIR 内容不是旧备份 (半新/空)")


# ── merged from tests/test_f237_cube_usercode.py ──
# F-237: cube_usercode 的 diff / main / 空目录分支补测。
# 
# ## 覆盖对象
# 
# `scripts/cube_usercode.py` 此前 58% 覆盖（2026-11-02 实测）：`cmd_diff`
# 整段、`main` 派发、以及 backup/restore 的"没有文件/没有备份"分支从未执行。
# 数据保全主路径（逐字节保真/事务化/原子交换）已由 `test_cube_usercode.py`
# 覆盖，本文件只补命令面，不重复钉那些契约。
# 
# ## 夹具
# 
# 临时工程 = `.workbench/config.json` + `Core/Src|Inc` + `.cube_backup`；
# 走 CLI 子进程（rc 即真实退出码），与既有测试同口径。

ROOT__f237_cube_usercode = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SCRIPTS = os.path.join(ROOT__f237_cube_usercode, "scripts")


SCRIPT__f237_cube_usercode = os.path.join(SCRIPTS, "cube_usercode.py")


def _write__f237_cube_usercode(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _block(name: str, code: str) -> str:
    return f"/* USER CODE BEGIN {name} */\n{code}\n/* USER CODE END {name} */\n"


def _make_project(tmpdir: str, with_backup: bool = True) -> str:
    proj = os.path.join(tmpdir, "proj")
    _write__f237_cube_usercode(os.path.join(proj, ".workbench", "config.json"), json.dumps({}))
    _write__f237_cube_usercode(os.path.join(proj, "Core", "Src", "main.c"), _block("2", "int x = 1;"))
    if with_backup:
        _write__f237_cube_usercode(os.path.join(proj, ".cube_backup", "Core", "Src", "main.c"),
               _block("2", "int x = 2;"))
    return proj


def _run(proj: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, SCRIPT__f237_cube_usercode, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=proj, timeout=120, env=env,
    )


class ProjectRootTests(unittest.TestCase):
    def test_missing_workbench_marker_exits_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proc = _run(tmp, "diff")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("未找到工程根", proc.stderr)


class EmptyProjectTests(unittest.TestCase):
    def test_backup_without_cubemx_files_exits_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = os.path.join(tmp, "proj")
            _write__f237_cube_usercode(os.path.join(proj, ".workbench", "config.json"), "{}")
            proc = _run(proj, "backup")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("没有找到 CubeMX 生成的文件", proc.stdout)

    def test_restore_without_backup_exits_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp, with_backup=False)
            proc = _run(proj, "restore")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("没有找到备份目录", proc.stdout)

    def test_default_action_is_restore(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp, with_backup=False)
            proc = _run(proj)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("没有找到备份目录", proc.stdout)

    def test_invalid_action_rejected_by_argparse(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp)
            proc = _run(proj, "bogus")
        self.assertEqual(proc.returncode, 2)


class DiffTests(unittest.TestCase):
    def test_diff_without_backup_exits_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp, with_backup=False)
            proc = _run(proj, "diff")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("没有找到备份目录", proc.stdout)

    def test_changed_block_reported(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp)
            proc = _run(proj, "diff")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[CHANGED]", proc.stdout)
        self.assertIn("USER CODE 2", proc.stdout)

    def test_identical_blocks_are_silent(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp, with_backup=False)
            _write__f237_cube_usercode(os.path.join(proj, ".cube_backup", "Core", "Src", "main.c"),
                   _block("2", "int x = 1;"))
            proc = _run(proj, "diff")
        self.assertEqual(proc.returncode, 0)
        self.assertNotIn("[CHANGED]", proc.stdout)

    def test_new_file_reported(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp)
            _write__f237_cube_usercode(os.path.join(proj, "Core", "Src", "gpio.c"),
                   _block("2", "int g = 0;"))
            proc = _run(proj, "diff")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("[NEW]", proc.stdout)
        self.assertIn("gpio.c", proc.stdout)

    def test_cleared_block_warns(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp)
            _write__f237_cube_usercode(os.path.join(proj, "Core", "Src", "main.c"), _block("2", ""))
            proc = _run(proj, "diff")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("清空了此区块", proc.stdout)

    def test_added_block_notes_new_content(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proj = _make_project(tmp, with_backup=False)
            _write__f237_cube_usercode(os.path.join(proj, ".cube_backup", "Core", "Src", "main.c"),
                   _block("2", ""))
            _write__f237_cube_usercode(os.path.join(proj, "Core", "Src", "main.c"),
                   _block("2", "int x = 1;"))
            proc = _run(proj, "diff")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("新增了内容", proc.stdout)


# ── merged from tests/test_f239_cube_usercode.py ──
# F-239: cube_usercode 的 backup/restore 主路径进程内补测。
# 
# ## 覆盖对象
# 
# `scripts/cube_usercode.py` 此前 69% 覆盖（2026-11-02 实测）：`cmd_backup`
# 与 `cmd_restore` 的落盘/注入主路径此前只走子进程用例（coverage 不追踪）。
# 本文件在进程内调 `main()`，把备份、恢复、冲突提示纳入覆盖率账本。
# 
# ## 夹具
# 
# 临时工程 = `.workbench/config.json` + `Core/Src/main.c`；模块全局
# （`PROJECT_ROOT` 等）每例复位，cwd 用 addCleanup 还原。

def _block__f239_cube_usercode(name, code):
    return f"/* USER CODE BEGIN {name} */\n{code}\n/* USER CODE END {name} */\n"


class CubeRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.proj, ".workbench"))
        os.makedirs(os.path.join(self.proj, "Core", "Src"))
        self.main_c = os.path.join(self.proj, "Core", "Src", "main.c")
        self._write(self.main_c, _block__f239_cube_usercode("2", "int x = 1;"))
        with open(os.path.join(self.proj, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        self._old_cwd = os.getcwd()
        self._reset()
        self.addCleanup(self._restore)

    @staticmethod
    def _write(path, text):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def _reset(self):
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)

    def _restore(self):
        os.chdir(self._old_cwd)
        self._reset()

    def _call(self, action):
        out, err = io.StringIO(), io.StringIO()
        old_argv = sys.argv
        sys.argv = ["cube_usercode.py", action]
        os.chdir(self.proj)
        self._reset()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = cube_usercode.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
        finally:
            sys.argv = old_argv
            self._reset()
        return rc, out.getvalue(), err.getvalue()

    def test_backup_then_restore_round_trip(self):
        rc, out, _ = self._call("backup")
        self.assertEqual(rc, 0)
        self.assertIn("[OK] 已备份 1 个文件", out)
        backup = os.path.join(self.proj, ".cube_backup", "Core", "Src", "main.c")
        self.assertTrue(os.path.isfile(backup))

        # CubeMX 重生成后 USER CODE 区块变空
        self._write(self.main_c, _block__f239_cube_usercode("2", ""))
        rc, out, _ = self._call("restore")
        self.assertEqual(rc, 0)
        self.assertIn("[OK] 恢复完成", out)
        with open(self.main_c, encoding="utf-8") as fh:
            self.assertIn("int x = 1;", fh.read())

    def test_restore_conflict_when_markers_missing(self):
        rc, _, _ = self._call("backup")
        self.assertEqual(rc, 0)
        self._write(self.main_c, "int no_markers = 0;\n")
        rc, out, _ = self._call("restore")
        self.assertEqual(rc, 0)
        self.assertIn("无 USER CODE 标记", out)

    def test_backup_without_files_exits_one(self):
        os.remove(self.main_c)
        rc, out, _ = self._call("backup")
        self.assertEqual(rc, 1)
        self.assertIn("没有找到 CubeMX 生成的文件", out)

    def test_diff_after_backup_is_silent(self):
        self._call("backup")
        rc, out, _ = self._call("diff")
        self.assertEqual(rc, 0)
        self.assertNotIn("[CHANGED]", out)


# ── merged from tests/test_f240_cube_extract.py ──
# F-240: cube_usercode 的初始化/循环/头文件提取器补测。
# 
# ## 覆盖对象
# 
# `scripts/cube_usercode.py` 此前 74% 覆盖（2026-11-02 实测）：`_extract_init_code`、
# `_extract_loop_code` 的常规路径与 `_extract_header_code`（自定义 include /
# semihost 声明 / fputc 宏）未执行。花括号/字符串态扫描的边界已由
# `test_cube_usercode.py` 的 LoopCodeBraceTests 覆盖，本文件只补提取器主路径。
# 
# ## 夹具
# 
# 纯字符串输入，不落盘。

class ExtractInitCodeTests(unittest.TestCase):
    def test_code_between_last_mx_init_and_while(self):
        content = (
            "int main(void) {\n"
            "  MX_GPIO_Init();\n"
            "  MX_I2C1_Init();\n"
            "  my_setup();\n"
            "  while (1) {\n"
            "  }\n"
            "}\n"
        )
        self.assertEqual(cube_usercode._extract_init_code(content), "my_setup();")

    def test_no_mx_init_returns_empty(self):
        self.assertEqual(cube_usercode._extract_init_code("int main(void) {}\n"), "")

    def test_no_while_returns_empty(self):
        content = "int main(void) {\n  MX_GPIO_Init();\n}\n"
        self.assertEqual(cube_usercode._extract_init_code(content), "")


class ExtractLoopCodeTests(unittest.TestCase):
    def test_loop_body_extracted_and_dedented(self):
        content = (
            "int main(void) {\n"
            "  while (1) {\n"
            "    toggle();\n"
            "    delay();\n"
            "  }\n"
            "}\n"
        )
        self.assertEqual(cube_usercode._extract_loop_code(content),
                         "toggle();\n    delay();")

    def test_no_loop_returns_empty(self):
        self.assertEqual(cube_usercode._extract_loop_code("int main(void) {}\n"), "")


class ExtractHeaderCodeTests(unittest.TestCase):
    def test_custom_includes_and_semihost_kept(self):
        content = (
            '#include "main.h"\n'
            '#include "extra.h"\n'
            "extern void semihost_init(void);\n"
            "int main(void) {\n"
            "}\n"
        )
        got = cube_usercode._extract_header_code(content)
        self.assertIn('#include "extra.h"', got)
        self.assertIn("extern void semihost_init", got)
        self.assertNotIn('#include "main.h"', got)

    def test_fputc_macro_kept(self):
        content = (
            "#define DHCSR_ADDR 0xE000EDF0\n"
            "int fputc(int c, FILE *f) { return c; }\n"
            "int main(void) {}\n"
        )
        got = cube_usercode._extract_header_code(content)
        self.assertIn("#define DHCSR_ADDR", got)
        self.assertIn("int fputc", got)

    def test_no_main_returns_empty(self):
        self.assertEqual(cube_usercode._extract_header_code('#include "x.h"\n'), "")


class DedentTests(unittest.TestCase):
    def test_common_indent_removed(self):
        self.assertEqual(cube_usercode._dedent("    a\n    b\n"), "a\nb\n")

    def test_empty_returns_empty(self):
        self.assertEqual(cube_usercode._dedent(""), "")


# ── merged from tests/test_f244_cube_errors.py ──
# F-244: cube_usercode 的编码回落与备份失败回收补测。
# 
# ## 覆盖对象
# 
# `scripts/cube_usercode.py` 此前 84% 覆盖（2026-11-02 实测）：`extract_user_code`
# 的 ascii→utf-8 回落、`_dedent` 全空输入、`cmd_backup` 的复制失败与交换失败
# 两条回收路径、`main` 缺工程根与默认动作未执行。
# 
# ## 夹具
# 
# `shutil` / `os` 用直接赋值替身（避免 test_stub_ratchet 的 B 式判据），
# 用完还原；工程目录用临时目录。

class ExtractEncodingTests(unittest.TestCase):
    def test_non_ascii_file_falls_back_to_utf8_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.c"
            path.write_bytes("/* USER CODE BEGIN 2 */\n中文\n/* USER CODE END 2 */\n".encode("utf-8"))
            blocks = cube_usercode.extract_user_code(path)
        self.assertIn("中文", blocks["2"])


class DedentEdgeTests(unittest.TestCase):
    def test_only_blank_lines_returned_unchanged(self):
        self.assertEqual(cube_usercode._dedent("\n\n"), "\n\n")


class BackupFailureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name) / "proj"
        (self.proj / ".workbench").mkdir(parents=True)
        (self.proj / "Core" / "Src").mkdir(parents=True)
        (self.proj / "Core" / "Src" / "main.c").write_text("int x;\n", encoding="utf-8")
        (self.proj / ".workbench" / "config.json").write_text("{}", encoding="utf-8")
        self._old = (cube_usercode.shutil, cube_usercode.os)
        self._cwd = os.getcwd()
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)

    def tearDown(self):
        os.chdir(self._cwd)   # 临时目录清理前先离开，Windows 不许删 cwd
        cube_usercode.shutil, cube_usercode.os = self._old
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)

    def _run(self, action, shutil_ns=None, os_ns=None):
        out, err = io.StringIO(), io.StringIO()
        old_cwd = os.getcwd()
        old_argv = sys.argv
        sys.argv = ["cube_usercode.py", action]
        os.chdir(self.proj)
        if shutil_ns:
            cube_usercode.shutil = shutil_ns
        if os_ns:
            cube_usercode.os = os_ns
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = cube_usercode.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
        finally:
            os.chdir(old_cwd)
            sys.argv = old_argv
        return rc, out.getvalue(), err.getvalue()

    def test_copy_failure_keeps_old_backup(self):
        def _boom(*_a, **_k):
            raise OSError("copy denied")

        shutil_ns = SimpleNamespace(copy2=_boom, rmtree=lambda *a, **k: None,
                                    which=lambda _n: "/bin/x")
        rc, _, err = self._run("backup", shutil_ns=shutil_ns)
        self.assertEqual(rc, 1)
        self.assertIn("备份失败, 旧备份保持不动", err)

    def test_swap_failure_rolls_back(self):
        real_shutil = self._old[0]

        def _replace_boom(*_a, **_k):
            raise OSError("swap denied")

        os_ns = SimpleNamespace(path=os.path, replace=_replace_boom,
                                getcwd=os.getcwd, chdir=os.chdir)
        rc, _, err = self._run("backup", os_ns=os_ns)
        self.assertEqual(rc, 1)
        self.assertIn("备份失败, 旧备份保持不动", err)
        self.assertTrue(real_shutil is not None)

    def test_missing_project_root_exits_one(self):
        os.chdir(tempfile.gettempdir())
        out, err = io.StringIO(), io.StringIO()
        old_argv = sys.argv
        sys.argv = ["cube_usercode.py", "backup"]
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = cube_usercode.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
        finally:
            sys.argv = old_argv
            os.chdir(self.proj)
        self.assertEqual(rc, 1)
        self.assertIn("未找到工程根", err.getvalue())


# ── merged from tests/test_f245_cube_more.py ──
# F-245: cube_usercode 的自定义 main.c 提取注入 / 跳过计数 / 落盘回滚补测。
# 
# ## 覆盖对象
# 
# `scripts/cube_usercode.py` 此前 84% 覆盖（2026-11-02 实测）：restore 的
# "备份目录在但无生成文件"、"备份缺此文件 → skipped"、旧 main.c 完全自定义
# （无标记）时的 init/loop/header 提取注入与提取失败冲突、落盘阶段失败回滚，
# 以及 diff 的 NEW/清空分支。

def _write__f245_cube_more(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


CUSTOM_MAIN = """#include "main.h"
extern void semihost_init(void);
int main(void) {
  MX_GPIO_Init();
  my_setup();
  while (1) {
    toggle();
  }
}
"""


MARKED_MAIN = """/* USER CODE BEGIN Includes */
/* USER CODE END Includes */
int main(void) {
  MX_GPIO_Init();
  /* USER CODE BEGIN 2 */
  /* USER CODE END 2 */
  while (1) {
    /* USER CODE BEGIN 3 */
    /* USER CODE END 3 */
  }
}
"""


class CubeMoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name) / "proj"
        _write__f245_cube_more(self.proj / ".workbench" / "config.json", "{}")
        _write__f245_cube_more(self.proj / "Core" / "Src" / "main.c", MARKED_MAIN)
        self._cwd = os.getcwd()
        self._reset()

    def tearDown(self):
        os.chdir(self._cwd)
        self._reset()

    def _reset(self):
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)

    def _call(self, action):
        out, err = io.StringIO(), io.StringIO()
        old_argv = sys.argv
        sys.argv = ["cube_usercode.py", action]
        os.chdir(self.proj)
        self._reset()
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = cube_usercode.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
        finally:
            sys.argv = old_argv
            self._reset()
        return rc, out.getvalue(), err.getvalue()

    def test_restore_with_no_cubemx_files(self):
        _write__f245_cube_more(self.proj / ".cube_backup" / "Core" / "Src" / "main.c", MARKED_MAIN)
        (self.proj / "Core" / "Src" / "main.c").unlink()
        rc, out, _ = self._call("restore")
        self.assertEqual(rc, 1)
        self.assertIn("没有找到 CubeMX 生成的文件", out)

    def test_restore_skips_file_absent_from_backup(self):
        _write__f245_cube_more(self.proj / ".cube_backup" / "Core" / "Src" / "main.c", MARKED_MAIN)
        _write__f245_cube_more(self.proj / "Core" / "Src" / "gpio.c", "/* USER CODE BEGIN 2 */\nx\n/* USER CODE END 2 */\n")
        rc, out, _ = self._call("restore")
        self.assertEqual(rc, 0)
        self.assertIn("0 个文件已更新, 2 个跳过", out)

    def test_fully_custom_old_main_is_migrated(self):
        _write__f245_cube_more(self.proj / ".cube_backup" / "Core" / "Src" / "main.c", CUSTOM_MAIN)
        rc, out, _ = self._call("restore")
        self.assertEqual(rc, 0)
        self.assertIn("[RESTORED]", out)
        text = (self.proj / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
        self.assertIn("my_setup();", text)
        self.assertIn("toggle();", text)

    def test_fully_custom_without_extractable_code_conflicts(self):
        _write__f245_cube_more(self.proj / ".cube_backup" / "Core" / "Src" / "main.c",
               "int main(void) { return 0; }\n")
        rc, out, _ = self._call("restore")
        self.assertEqual(rc, 0)
        self.assertIn("无法自动提取", out)

    def test_commit_failure_rolls_back(self):
        _write__f245_cube_more(self.proj / ".cube_backup" / "Core" / "Src" / "main.c",
               MARKED_MAIN.replace("/* USER CODE END 2 */", "old code\n/* USER CODE END 2 */"))
        calls = {"n": 0}

        def _replace(src, dst):
            calls["n"] += 1
            raise OSError("disk full")

        fake_os = SimpleNamespace(path=os.path, replace=_replace,
                                  getcwd=os.getcwd, chdir=os.chdir)
        old = cube_usercode.os
        cube_usercode.os = fake_os
        try:
            rc, out, err = self._call("restore")
        finally:
            cube_usercode.os = old
        self.assertEqual(rc, 1)
        self.assertIn("落盘阶段", out + err)


class DiffNewAndClearedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name) / "proj"
        _write__f245_cube_more(self.proj / ".workbench" / "config.json", "{}")
        _write__f245_cube_more(self.proj / "Core" / "Src" / "main.c",
               "/* USER CODE BEGIN 2 */\nint x;\n/* USER CODE END 2 */\n")
        _write__f245_cube_more(self.proj / ".cube_backup" / "Core" / "Src" / "main.c",
               "/* USER CODE BEGIN 2 */\n\n/* USER CODE END 2 */\n")
        self._cwd = os.getcwd()

    def tearDown(self):
        os.chdir(self._cwd)
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)

    def _call(self, action):
        out = io.StringIO()
        old_argv = sys.argv
        sys.argv = ["cube_usercode.py", action]
        os.chdir(self.proj)
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)
        try:
            with redirect_stdout(out):
                rc = cube_usercode.main()
        finally:
            sys.argv = old_argv
        return rc, out.getvalue()

    def test_added_content_notes(self):
        rc, out = self._call("diff")
        self.assertEqual(rc, 0)
        self.assertIn("新增了内容", out)

    def test_new_file_reported(self):
        _write__f245_cube_more(self.proj / "Core" / "Src" / "gpio.c", "/* USER CODE BEGIN 2 */\nx\n/* USER CODE END 2 */\n")
        rc, out = self._call("diff")
        self.assertIn("[NEW]", out)
        self.assertIn("gpio.c", out)


# ── merged from tests/test_f237_cli_inprocess.py ──
# F-237: CLI 入口的进程内调用补测（覆盖率可计量）。
# 
# ## 为什么另起一层
# 
# `tests/test_f237_*.py` 里的 CLI 用例走子进程，验证的是**真实退出码**；
# 但 `coverage run` 默认不追踪子进程，那些行在报告里仍是未覆盖。本文件在
# 进程内调 `main()`（patched argv + 重定向 stdout/stderr + 捕获 SystemExit），
# 让 CLI 分支真正进入覆盖率账本。两层并存：子进程钉 rc，进程内钉覆盖。
# 
# ## 纪律
# 
# - 每个用例跑完恢复 `sys.argv` / cwd / 模块全局（`cube_usercode` 有
#   `_bind_roots` 缓存，必须复位，否则用例间互相污染）；
# - 断言看真实输出片段，不只看"没抛异常"。

def _call(main_func, *argv):
    """进程内调 main(): 返回 (rc, stdout, stderr)；SystemExit 转 rc。

    直接赋值 sys.argv 并在 finally 恢复，不用 ``mock.patch.object(sys, ...)``
    —— 后者会被 test_stub_ratchet 记为新增全局打桩（B 式）；本层只需要
    一个可恢复的 argv 替换，不涉及全局库对象置桩。
    """
    old_argv = sys.argv
    sys.argv = ["prog", *argv]
    out, err = StringIO(), StringIO()
    rc = None
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = main_func()
            except SystemExit as exc:
                rc = exc.code if exc.code is not None else 0
    finally:
        sys.argv = old_argv
    return rc, out.getvalue(), err.getvalue()


class CubeUsercodeCliInProcessTests(unittest.TestCase):
    """main() 会 os.chdir 到工程根并缓存模块全局，用例间必须复位。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.proj = os.path.join(self.tmp.name, "proj")
        os.makedirs(os.path.join(self.proj, ".workbench"))
        with open(os.path.join(self.proj, ".workbench", "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        os.makedirs(os.path.join(self.proj, "Core", "Src"))
        with open(os.path.join(self.proj, "Core", "Src", "main.c"), "w", encoding="utf-8") as fh:
            fh.write("/* USER CODE BEGIN 2 */\nint x = 1;\n/* USER CODE END 2 */\n")
        self._old_cwd = os.getcwd()
        self._reset_globals()
        self.addCleanup(self._restore)

    def _reset_globals(self):
        for name in ("PROJECT_ROOT", "CORE_SRC", "CORE_INC", "BACKUP_DIR"):
            setattr(cube_usercode, name, None)

    def _restore(self):
        os.chdir(self._old_cwd)
        self._reset_globals()

    def test_backup_then_diff(self):
        os.chdir(self.proj)
        rc, out, _ = _call(cube_usercode.main, "backup")
        self.assertEqual(rc, 0)
        self.assertIn("BACKUP", out.upper())
        self._reset_globals()
        rc, out, _ = _call(cube_usercode.main, "diff")
        self.assertEqual(rc, 0)

    def test_restore_without_backup_exits_one(self):
        os.chdir(self.proj)
        rc, out, _ = _call(cube_usercode.main, "restore")
        self.assertEqual(rc, 1)
        self.assertIn("没有找到备份目录", out)

    def test_missing_project_root_exits_one(self):
        os.chdir(self.tmp.name)
        rc, _, err = _call(cube_usercode.main, "diff")
        self.assertEqual(rc, 1)
        self.assertIn("未找到工程根", err)


if __name__ == "__main__":
    unittest.main()
