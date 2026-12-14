r"""Phase 3 工具链受控自检与 SHA-256 安装回归钉。

覆盖:
  1. SHA-256 不匹配 → 中止 + 清理, 不落目标目录、不回填 machine.json;
  2. 校验通过 → 解压到用户隔离目录并回填指定键 (保留其余键);
  3. ZIP 路径穿越条目被拒;
  4. 安装全程不改 PATH;
  5. check_toolchain 的 ok / missing / placeholder 状态;
  6. CLI (main) 的 JSON 输出与退出码: 0 全在场 / 1 有 missing / 2 规格错误。
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import toolchain_selfcheck as ts  # noqa: E402


def _make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _spec(archive_path, sha, name="demo-tool", version="1.2.3"):
    return {
        "name": name,
        "version": version,
        "url": "https://example.invalid/demo.zip",
        "sha256": sha,
        "archive": "zip",
        "bin_subdir": "bin",
    }


class InstallToolchainTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="p3_tc_root_")
        self.src = _make_zip(os.path.join(self.root, "demo.zip"),
                             {"bin/demo.exe": "MZ", "README.txt": "demo"})
        self.downloads = []

    def _download(self, url, dest):
        self.downloads.append((url, dest))
        shutil.copyfile(self.src, dest)

    def test_sha_mismatch_aborts_and_cleans(self):
        spec = _spec(self.src, "0" * 64)
        with self.assertRaises(ts.ToolchainIntegrityError):
            ts.install_toolchain(spec, root=self.root, download=self._download)
        self.assertFalse((ts.Path(self.root) / spec["name"]).exists())
        leftovers = [n for n in os.listdir(self.root)
                     if n not in ("demo.zip",)]
        self.assertEqual(leftovers, [], f"失败后残留: {leftovers}")

    def test_success_extracts_to_isolated_root(self):
        spec = _spec(self.src, _sha256(self.src))
        out = ts.install_toolchain(spec, root=self.root, download=self._download)
        self.assertEqual(out["status"], "ok")
        self.assertTrue(os.path.isfile(os.path.join(out["bin_path"], "demo.exe")))
        self.assertTrue(out["dest"].startswith(self.root))

    def test_zip_slip_rejected(self):
        bad = _make_zip(os.path.join(self.root, "bad.zip"),
                        {"../evil.txt": "pwn", "bin/x": "x"})
        spec = _spec(bad, _sha256(bad), name="bad-tool")
        with self.assertRaises(ts.ToolchainIntegrityError):
            ts.install_toolchain(spec, root=self.root, download=self._download)
        self.assertFalse(os.path.exists(os.path.join(self.root, "evil.txt")))

    def test_path_never_modified(self):
        before = os.environ.get("PATH")
        spec = _spec(self.src, _sha256(self.src))
        ts.install_toolchain(spec, root=self.root, download=self._download)
        self.assertEqual(os.environ.get("PATH"), before)

    def test_backfill_only_target_key(self):
        machine = os.path.join(self.root, "machine.json")
        with open(machine, "w", encoding="utf-8") as fh:
            json.dump({"gcc_path": "keep-me", "openocd_exe": ""}, fh)
        ts.backfill_machine_json("openocd_exe", "/new/openocd", machine_path=machine)
        with open(machine, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["gcc_path"], "keep-me")
        self.assertEqual(data["openocd_exe"], "/new/openocd")


class CheckToolchainTests(unittest.TestCase):
    def test_statuses(self):
        root = tempfile.mkdtemp(prefix="p3_tc_chk_")
        exe = os.path.join(root, "openocd.exe")
        open(exe, "w").close()
        machine = {
            "openocd_exe": exe,
            "gcc_path": os.path.join(root, "nope"),
            "make_exe": "<placeholder>",
            "qemu_exe": "",
        }
        out = ts.check_toolchain(machine, probe=False)
        self.assertEqual(out["tools"]["openocd_exe"]["status"], "ok")
        self.assertEqual(out["tools"]["gcc_path"]["status"], "missing")
        self.assertEqual(out["tools"]["make_exe"]["status"], "placeholder")
        self.assertEqual(out["tools"]["qemu_exe"]["status"], "skipped")


class ToolchainCliTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="p3_tc_cli_")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _run(self, argv, machine):
        out = io.StringIO()
        orig = ts.load_machine
        ts.load_machine = lambda: machine
        try:
            with contextlib.redirect_stdout(out):
                code = ts.main(argv)
        finally:
            ts.load_machine = orig
        return code, out.getvalue()

    def test_cli_check_ok_exit_zero(self):
        exe = os.path.join(self.root, "openocd.exe")
        open(exe, "w").close()
        code, text = self._run(
            ["--json", "--no-probe", "--root", self.root], {"openocd_exe": exe})
        payload = json.loads(text)
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["tool"], "toolchain_selfcheck")
        self.assertEqual(payload["summary"]["missing"], 0)

    def test_cli_check_missing_exit_one(self):
        code, text = self._run(
            ["--json", "--no-probe", "--root", self.root],
            {"gcc_path": os.path.join(self.root, "nope")})
        payload = json.loads(text)
        self.assertEqual(code, 1)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["summary"]["missing"], 1)

    def test_cli_bad_spec_exit_two(self):
        spec = os.path.join(self.root, "bad.json")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ts.main(["--install", spec, "--root", self.root])
        payload = json.loads(out.getvalue())
        self.assertEqual(code, 2)
        self.assertFalse(payload["ok"])
        self.assertIn("读取规格失败", payload["error"])

    def test_cli_install_backfills_machine(self):
        spec = os.path.join(self.root, "spec.json")
        machine = os.path.join(self.root, "machine.json")
        with open(machine, "w", encoding="utf-8") as fh:
            json.dump({"gcc_path": "keep-me"}, fh)
        with open(spec, "w", encoding="utf-8") as fh:
            json.dump(_spec("x", "0" * 64), fh)
        calls = {}

        def fake_install(spec_obj, *, root=None, download=None):
            calls["spec"] = spec_obj
            return {"status": "ok", "dest": os.path.join(self.root, "demo"),
                    "bin_path": os.path.join(self.root, "demo", "bin"),
                    "cached": False}

        orig_install, orig_dl = ts.install_toolchain, ts._download
        ts.install_toolchain = fake_install
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = ts.main(["--install", spec, "--backfill", "openocd_exe",
                                "--machine", machine, "--root", self.root])
        finally:
            ts.install_toolchain = orig_install
            ts._download = orig_dl
        payload = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertEqual(calls["spec"]["name"], "demo-tool")
        self.assertEqual(payload["install"]["machine"]["key"], "openocd_exe")
        with open(machine, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["gcc_path"], "keep-me")
        self.assertEqual(data["openocd_exe"],
                         os.path.join(self.root, "demo", "bin"))

    def test_cli_backfill_without_install_is_usage_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            ts.main(["--backfill", "openocd_exe"])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
