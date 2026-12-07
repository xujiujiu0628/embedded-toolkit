r"""M-1 回归: release.py G3 回滚不得误删覆盖前的旧记录；foreign 判定按真实路径。

旧 `_rollback()` 无条件 `os.remove(rec_p)`：覆盖一份历史记录后一旦回滚，旧记录
连带没了。旧 foreign 过滤用 `endswith(_expected)`，路径后缀巧合匹配的无关文件
（如 `backup/.workbench/releases/v1.0.0.json`）会被误当成"预期内"而放行。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import release  # noqa: E402


def _git(ws, *args):
    return subprocess.run(["git"] + list(args), cwd=ws, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          timeout=30)


class ReleaseRollbackTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)
        _git(self.ws, "init", "-q")
        _git(self.ws, "config", "user.name", "t")
        _git(self.ws, "config", "user.email", "t@t")
        with open(os.path.join(self.ws, "a.c"), "w", encoding="utf-8") as f:
            f.write("int x;\n")
        _git(self.ws, "add", "a.c")
        _git(self.ws, "commit", "-qm", "base")
        self.head = _git(self.ws, "rev-parse", "HEAD").stdout.strip()
        self.rec_dir = os.path.join(self.ws, ".workbench", "releases")
        os.makedirs(self.rec_dir, exist_ok=True)
        self.rec = os.path.join(self.rec_dir, "v1.0.0.json")

    def test_rollback_restores_previous_record_on_head_mismatch(self):
        with open(self.rec, "wb") as f:
            f.write(b'{"old": true}')
        record = {"tag": "v1.0.0", "git_head": "0" * 40}   # 与真实 HEAD 不符 -> 回滚
        ok = release.finalize(self.ws, "v1.0.0", record)
        self.assertFalse(ok)
        self.assertTrue(os.path.isfile(self.rec), "回滚把旧记录删了")
        with open(self.rec, "rb") as f:
            self.assertEqual(f.read(), b'{"old": true}')

    def test_suffix_matching_foreign_file_still_blocks(self):
        with open(self.rec, "wb") as f:
            f.write(b'{"old": true}')
        # 与 expected 后缀相同、但实际无关的 foreign 文件
        foreign_dir = os.path.join(self.ws, "backup", ".workbench", "releases")
        os.makedirs(foreign_dir, exist_ok=True)
        with open(os.path.join(foreign_dir, "v1.0.0.json"), "w",
                  encoding="utf-8") as f:
            f.write("{}")
        record = {"tag": "v1.0.0", "git_head": self.head}   # HEAD 一致
        ok = release.finalize(self.ws, "v1.0.0", record)
        self.assertFalse(ok, "后缀巧合的 foreign 文件被误放行")
        with open(self.rec, "rb") as f:
            self.assertEqual(f.read(), b'{"old": true}')

    def test_porcelain_path_parsing(self):
        self.assertEqual(
            release._porcelain_path("?? .workbench/releases/v1.0.0.json"),
            ".workbench/releases/v1.0.0.json")
        self.assertEqual(release._porcelain_path(' M "a b/c.json"'), "a b/c.json")
        self.assertEqual(release._porcelain_path("?? old -> new.json"), "new.json")


if __name__ == "__main__":
    unittest.main()
