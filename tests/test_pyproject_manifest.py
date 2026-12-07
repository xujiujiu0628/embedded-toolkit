r"""F-236: pyproject.toml 的模块清单与 console 入口必须和 scripts/ 现状一致。

## 为什么需要这颗钉

`pyproject.toml` 用 `py-modules` 平铺列出 47 个模块（`package-dir = scripts`，
不搬目录）。新增/删除脚本时若忘记同步清单，`pip install` 会静默漏装，
而源码树里的 `python scripts/xxx.py` 仍然全绿——属于"只在安装形态暴露"的
漂移。本钉把这份清单钉到 `scripts/*.py` 的实际集合上。

## 判据

1. `py-modules` 集合 == `scripts/*.py` 的 stem 集合（双向，多一个少一个都红）；
2. `[project.scripts]` 的每个 `module:attr`：module 在清单内，且模块里确有
   顶层 `def attr(`；
3. console 命令统一 `etk-` 前缀（避免装进全局后与 `verify`/`release` 这类
   通用名撞车）；
4. `dynamic = ["version"]` 且版本源是 `VERSION` 文件——版本唯一事实源不变。

## 3.10 腿说明

`tomllib` 是 3.11+ 标准库；3.10 腿显式 skip（消息写明由 3.12 腿承接），
与 `test_py_floor.py` 同口径，不静默通过。
"""
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYPROJECT = os.path.join(ROOT, "pyproject.toml")
SCRIPTS = os.path.join(ROOT, "scripts")

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None


@unittest.skipUnless(tomllib is not None, "tomllib 需 3.11+；本钉由 CI 3.12 腿承接")
class PyprojectManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(PYPROJECT, "rb") as fh:
            cls.cfg = tomllib.load(fh)
        cls.modules = set(cls.cfg["tool"]["setuptools"]["py-modules"])
        cls.scripts = {
            name[:-3]
            for name in os.listdir(SCRIPTS)
            if name.endswith(".py") and os.path.isfile(os.path.join(SCRIPTS, name))
        }

    def test_py_modules_match_scripts_directory(self):
        self.assertEqual(
            self.scripts - self.modules, set(),
            msg=f"scripts/ 里有但 py-modules 漏装: {sorted(self.scripts - self.modules)}",
        )
        self.assertEqual(
            self.modules - self.scripts, set(),
            msg=f"py-modules 有但 scripts/ 已无: {sorted(self.modules - self.scripts)}",
        )

    def test_console_scripts_point_at_real_mains(self):
        entries = self.cfg["project"]["scripts"]
        self.assertTrue(entries, "至少要有 etk-* console 入口")
        for name, target in entries.items():
            with self.subTest(entry=name):
                self.assertTrue(name.startswith("etk-"), f"{name} 未用 etk- 前缀")
                module, _, attr = target.partition(":")
                self.assertIn(module, self.modules, f"{name} 指向未安装模块 {module}")
                with open(os.path.join(SCRIPTS, module + ".py"), encoding="utf-8") as fh:
                    src = fh.read()
                self.assertRegex(
                    src, rf"(?m)^def {re.escape(attr)}\(",
                    f"{name} 指向 {module}.{attr}，但模块里没有该顶层函数",
                )

    def test_version_comes_from_version_file(self):
        project = self.cfg["project"]
        self.assertIn("version", project.get("dynamic", []))
        version_file = self.cfg["tool"]["setuptools"]["dynamic"]["version"]["file"]
        self.assertEqual(version_file, "VERSION")
        with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as fh:
            self.assertRegex(fh.read().strip(), r"^\d+\.\d+(\.\d+)?$")


def _requirement_specs(path):
    """requirements 文件 → 规范化规格列表 (去注释/空行/行内注释)。"""
    specs = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if line:
                specs.append(line)
    return specs


@unittest.skipUnless(tomllib is not None, "tomllib 需 3.11+；本钉由 CI 3.12 腿承接")
class OptionalDependencyManifestTests(unittest.TestCase):
    """F-267: 可选依赖表与 requirements-*.txt 必须逐条一致。

    为什么立项: 同一份 MCP 依赖曾有两个入口 (requirements-mcp.txt 与 README
    的 pip 命令), 没有机检就会在"只改了一边"时静默分叉——装出来的环境与
    文档说的不是一个东西。
    """

    @classmethod
    def setUpClass(cls):
        with open(PYPROJECT, "rb") as fh:
            cfg = tomllib.load(fh)
        cls.optional = cfg["project"].get("optional-dependencies", {})

    def test_mcp_extra_matches_requirements_file(self):
        self.assertIn("mcp", self.optional, "缺 [project.optional-dependencies].mcp")
        expected = _requirement_specs(os.path.join(ROOT, "requirements-mcp.txt"))
        self.assertEqual(sorted(self.optional["mcp"]), sorted(expected))

    def test_dev_extra_carries_gate_tools(self):
        self.assertIn("dev", self.optional)
        names = {spec.split(">")[0].split("=")[0].strip().lower()
                 for spec in self.optional["dev"]}
        self.assertTrue({"ruff", "coverage"} <= names, names)



class IsolatedModeSmokeTests(unittest.TestCase):
    """H-4: 每个 CLI 入口在 `python -I` 隔离模式下都能 import wb_common 等兄弟模块。

    `-I` 隐含 `-P`，脚本目录不再进 sys.path[0]；入口须自带 `_SCRIPTS_DIR`
    自引导（F-236）。判据只看是否出现 ModuleNotFoundError —— 个别入口
    `--help` 可能因环境（如 mcp 2.x 版本闸）返回非零，那不是本钉要管的。
    """

    def test_every_cli_imports_under_isolated_mode(self):
        offenders = []
        for name in sorted(os.listdir(SCRIPTS)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(SCRIPTS, name)
            with open(path, encoding="utf-8") as fh:
                if "def main(" not in fh.read():
                    continue
            r = subprocess.run(
                [sys.executable, "-I", path, "--help"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=60)
            if "ModuleNotFoundError" in (r.stderr or ""):
                last = (r.stderr or "").strip().splitlines()[-1]
                offenders.append(f"{name}: {last}")
        self.assertEqual(offenders, [], "\n".join(offenders))



class ReadmeInstallDocsTests(unittest.TestCase):
    """H-1 路线 B: README 只宣传可编辑安装, 不再给 `pip install .` 的错误用法。"""

    def test_readme_does_not_advertise_non_editable_install(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("pip install -e .", text)
        import re
        self.assertIsNone(re.search(r"(?m)^\s*pip install \.\s", text),
                          "README 仍把 `pip install .` 当可用命令 (不支持)")


if __name__ == "__main__":
    unittest.main()
