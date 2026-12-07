r"""F-268: CLI 入口统一 UTF-8 出口的静态钉。

## 为什么

Windows 控制台默认代码页是 GBK/cp936，argparse 打印中文 `--help`/usage 时
直写 `sys.stdout`，遇到终端编不出来的字符就 `UnicodeEncodeError`（rc=1），
或者反过来按 GBK 写出 UTF-8 字节、终端显示乱码（2026-12-07 实测
`python scripts/serial_mux.py --help` 中文描述整段糊掉）。逐脚本各写一份
`sys.stdout.reconfigure` 咒语必然漂移——F-157 已把咒语收编成
`wb_common.force_utf8_streams()`，本钉保证**每个** `main()` 都在
`argparse` 之前调用它。

## 判据

1. `scripts/*.py` 里每个模块级 `def main` 都含 `force_utf8_streams()` 调用；
2. 该调用行号早于同一函数内任何 `parse_args` 调用（先切编码再打印 help）；
3. 共享实现本身对无 `reconfigure` 的流（StringIO 等测试缝）静默跳过。

判据只查形态，不查输出字节：真正的"控制台不乱码"由 PR 的 Windows 实跑
记录在 CHANGELOG，静态钉负责防回归。
"""
import ast
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import wb_common  # noqa: E402


def _main_nodes(tree):
    return [n for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name == "main"]


def _call_linenos(fn, names):
    """fn 内部（任意深度）调用指定名字的行号集合。"""
    out = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            name = getattr(f, "id", None) or getattr(f, "attr", None)
            if name in names:
                out.append(node.lineno)
    return out


class CliUtf8BeforeArgparseTests(unittest.TestCase):
    def test_every_main_reconfigures_utf8_before_parse_args(self):
        offenders = []
        for name in sorted(os.listdir(SCRIPTS)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(SCRIPTS, name)
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=name)
            for fn in _main_nodes(tree):
                utf8 = _call_linenos(fn, {"force_utf8_streams"})
                if not utf8:
                    offenders.append(f"{name}: main() 未调用 force_utf8_streams()")
                    continue
                # verify.py 经模块级 _parse_args() 间接解析, 也计入。
                parse = _call_linenos(fn, {"parse_args", "parse_known_args",
                                            "_parse_args"})
                if parse and min(utf8) > min(parse):
                    offenders.append(
                        f"{name}: force_utf8_streams() 在 parse_args 之后 "
                        f"(行 {min(utf8)} > {min(parse)})")
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_force_utf8_streams_tolerates_streams_without_reconfigure(self):
        fake = io.StringIO()          # 无 reconfigure
        with contextlib.redirect_stdout(fake), \
                contextlib.redirect_stderr(fake):
            wb_common.force_utf8_streams()   # 不抛 AttributeError
        self.assertEqual(fake.getvalue(), "")

    def test_force_utf8_streams_uses_replace_errors(self):
        """errors="replace"：不可编码字符降级为替代符，不让诊断输出变 traceback。"""
        calls = []

        class _Stream:
            def reconfigure(self, **kwargs):
                calls.append(kwargs)

        with contextlib.redirect_stdout(_Stream()), \
                contextlib.redirect_stderr(_Stream()):
            wb_common.force_utf8_streams()
        self.assertEqual(len(calls), 2)
        for kwargs in calls:
            self.assertEqual(kwargs.get("encoding"), "utf-8")
            self.assertEqual(kwargs.get("errors"), "replace")


if __name__ == "__main__":
    unittest.main()
