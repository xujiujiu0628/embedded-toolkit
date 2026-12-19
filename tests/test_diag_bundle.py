r"""Phase 3 doctor --bundle 脱敏诊断包回归钉。

覆盖:
  1. 主目录 / 用户名 / 敏感键值脱敏;
  2. ZIP 内含 doctor / machine / last_failure / serial_mux / board / env;
  3. 敏感环境变量值不落包;
  4. 无 last_failure 时仍可生成。
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import diag_bundle  # noqa: E402

HOME = str(Path.home())
USER = Path.home().name


class RedactionTests(unittest.TestCase):
    def test_home_and_username_masked(self):
        text = f"path={HOME}\\proj user={USER} token=abc"
        out = diag_bundle.redact_text(text)
        self.assertNotIn(HOME, out)
        self.assertIn("<home>", out)
        self.assertNotIn(f"user={USER}", out)

    def test_sensitive_keys_redacted_recursively(self):
        obj = {"api_token": "abc123", "nested": {"password": "p@ss"},
               "safe": "keep"}
        out = diag_bundle.redact_obj(obj)
        self.assertEqual(out["api_token"], "<redacted>")
        self.assertEqual(out["nested"]["password"], "<redacted>")
        self.assertEqual(out["safe"], "keep")

    def test_redact_text_passes_non_string_through(self):
        self.assertEqual(diag_bundle.redact_text(123), 123)


class BundleTests(unittest.TestCase):
    def _workspace(self, *, with_failure=True):
        ws = tempfile.mkdtemp(prefix="p3_bundle_ws_")
        build = os.path.join(ws, ".workbench", "build")
        os.makedirs(build)
        if with_failure:
            with open(os.path.join(build, "last_failure.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"status": "fail",
                           "captured_output": f"log at {HOME}\\proj",
                           "agent_hint": f"user {USER}"}, fh)
        logs = os.path.join(ws, ".workbench", "logs", "serial")
        os.makedirs(logs)
        with open(os.path.join(logs, "write_audit.jsonl"), "w",
                  encoding="utf-8") as fh:
            fh.write(json.dumps({"actor": "human", "accepted": True,
                                 "session_id": "h1"}) + "\n")
            fh.write(json.dumps({"actor": "ai", "accepted": True,
                                 "session_id": "a1"}) + "\n")
        with open(os.path.join(ws, ".workbench", "state.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"serial_mux": {"mode": "tcp", "state": "open",
                                      "real_port": "COM3", "tcp_port": 20001}}, fh)
        return ws

    def _machine(self):
        path = os.path.join(tempfile.mkdtemp(prefix="p3_bundle_m_"), "machine.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"openocd_exe": f"{HOME}\\tools\\openocd.exe",
                       "gcc_path": "<placeholder>",
                       "api_token": "sekret"}, fh)
        return path

    def _read_zip(self, path):
        with zipfile.ZipFile(path) as zf:
            return {n: zf.read(n).decode("utf-8", errors="replace")
                    for n in zf.namelist()}

    def test_bundle_contains_sections_and_redacts(self):
        ws = self._workspace()
        out_zip = os.path.join(tempfile.mkdtemp(prefix="p3_bundle_out_"),
                               "bundle.zip")
        board = {"board_id": "stm32f103c8-bluepill", "chip": "stm32f103"}
        out = diag_bundle.build_bundle(
            {"tool": "doctor", "summary": {"ok": 1}},
            workspace=ws, output_path=out_zip, board=board,
            machine_path=self._machine())
        self.assertTrue(os.path.isfile(out_zip))
        self.assertEqual(out["path"], out_zip)
        self.assertEqual(len(out["sha256"]), 64)
        files = self._read_zip(out_zip)
        for name in ("doctor.json", "machine.json", "last_failure.json",
                     "serial_mux.json", "board.json", "env.json"):
            self.assertIn(name, files)
        blob = "\n".join(files.values())
        self.assertNotIn(HOME, blob)
        self.assertNotIn("sekret", blob)
        self.assertIn("<redacted>", blob)
        self.assertIn("<home>", blob)
        serial = json.loads(files["serial_mux.json"])
        self.assertEqual(serial["audit"]["human_writes"], 1)
        self.assertEqual(serial["audit"]["ai_writes"], 1)

    def test_bundle_without_last_failure(self):
        ws = self._workspace(with_failure=False)
        out_zip = os.path.join(tempfile.mkdtemp(prefix="p3_bundle_out2_"),
                               "bundle.zip")
        diag_bundle.build_bundle({"tool": "doctor"}, workspace=ws,
                                 output_path=out_zip,
                                 machine_path=self._machine())
        files = self._read_zip(out_zip)
        self.assertNotIn("last_failure.json", files)

    def test_sensitive_env_value_not_in_bundle(self):
        ws = self._workspace()
        out_zip = os.path.join(tempfile.mkdtemp(prefix="p3_bundle_out3_"),
                               "bundle.zip")
        diag_bundle.build_bundle(
            {"tool": "doctor"}, workspace=ws, output_path=out_zip,
            machine_path=self._machine(),
            env={"MY_API_TOKEN": "topsecret", "IDF_PATH": f"{HOME}\\esp-idf"})
        files = self._read_zip(out_zip)
        env = json.loads(files["env.json"])["env"]
        self.assertEqual(env["MY_API_TOKEN"], "<redacted>")
        self.assertNotIn(HOME, json.dumps(env))
        self.assertNotIn("topsecret", files["env.json"])

    def test_serial_summary_without_workspace(self):
        self.assertEqual(diag_bundle._serial_summary(None),
                         {"mux": None, "audit": None})

    def test_serial_summary_skips_bad_audit_lines(self):
        ws = tempfile.mkdtemp(prefix="p3_bundle_bad_")
        logs = os.path.join(ws, ".workbench", "logs", "serial")
        os.makedirs(logs)
        with open(os.path.join(logs, "write_audit.jsonl"), "w",
                  encoding="utf-8") as fh:
            fh.write("\n")
            fh.write("{not json\n")
            fh.write(json.dumps([1, 2]) + "\n")
            fh.write(json.dumps({"actor": "human", "accepted": False,
                                 "session_id": "h1"}) + "\n")
            fh.write(json.dumps({"actor": "ai", "accepted": True}) + "\n")
        summary = diag_bundle._serial_summary(ws)
        self.assertEqual(summary["audit"]["rejected"], 1)
        self.assertEqual(summary["audit"]["ai_writes"], 1)
        self.assertEqual(summary["audit"]["human_writes"], 0)
        self.assertEqual(summary["audit"]["sessions"], ["h1"])

    def test_board_error_and_missing_machine_are_tolerated(self):
        ws = self._workspace(with_failure=False)
        out_zip = os.path.join(tempfile.mkdtemp(prefix="p3_bundle_out4_"),
                               "bundle.zip")
        missing = os.path.join(tempfile.mkdtemp(prefix="p3_bundle_miss_"),
                               "nope.json")
        with mock.patch.object(diag_bundle, "board_from_workspace",
                               side_effect=RuntimeError("bad board")):
            diag_bundle.build_bundle({"tool": "doctor"}, workspace=ws,
                                     output_path=out_zip,
                                     machine_path=missing)
        files = self._read_zip(out_zip)
        self.assertIsNone(json.loads(files["board.json"]))
        machine = json.loads(files["machine.json"])
        self.assertTrue(machine["_missing"])
        self.assertTrue(machine["path"].endswith("nope.json"))

    def test_default_output_path_under_home(self):
        ws = self._workspace(with_failure=False)
        fake_home = tempfile.mkdtemp(prefix="p3_bundle_home_")
        self.addCleanup(shutil.rmtree, fake_home, True)
        with mock.patch.dict(os.environ,
                             {"HOME": fake_home, "USERPROFILE": fake_home}):
            out = diag_bundle.build_bundle({"tool": "doctor"}, workspace=ws,
                                           machine_path=self._machine())
        self.assertTrue(os.path.isfile(out["path"]))
        self.assertIn("diagnostic-bundles", out["path"])


class DoctorBundleWiringTests(unittest.TestCase):
    def test_run_doctor_exports_bundle(self):
        import types
        from unittest import mock

        import verify

        ws = tempfile.mkdtemp(prefix="p3_wire_ws_")
        out_zip = os.path.join(tempfile.mkdtemp(prefix="p3_wire_out_"),
                               "doctor.zip")
        args = types.SimpleNamespace(json=True, bundle=out_zip,
                                     strict=False, project=ws)
        with mock.patch.object(verify, "doctor_report",
                               return_value={"tool": "doctor",
                                             "summary": {"ok": 0}}):
            verify._run_doctor(args)
        self.assertTrue(os.path.isfile(out_zip))
        with zipfile.ZipFile(out_zip) as zf:
            self.assertIn("doctor.json", zf.namelist())


if __name__ == "__main__":
    unittest.main()
