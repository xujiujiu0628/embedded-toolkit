r"""F-241: openocd_run 的 main 校验链与结果封装补测。

## 覆盖对象

`scripts/openocd_run.py` 此前 72% 覆盖（2026-11-02 实测）：`main()` 的
参数缺失 / operation_mode 非法 / raw 确认门 / 固件不存在 / run_openocd
错误与成功封装（含 flash 的状态落账与配置写回）未执行。

## 夹具

runtime 依赖模块引用替换；`run_openocd` 返回合成结果，不接探针。
"""


import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import openocd_run  # noqa: E402


# ── merged from tests/test_f241_openocd_run.py ──
# F-241: openocd_run 的 main 校验链与结果封装补测。
# 
# ## 覆盖对象
# 
# `scripts/openocd_run.py` 此前 72% 覆盖（2026-11-02 实测）：`main()` 的
# 参数缺失 / operation_mode 非法 / raw 确认门 / 固件不存在 / run_openocd
# 错误与成功封装（含 flash 的状态落账与配置写回）未执行。
# 
# ## 夹具
# 
# runtime 依赖模块引用替换；`run_openocd` 返回合成结果，不接探针。

def _params(**over):
    base = {"board": "b.cfg", "board_source": "cli",
            "interface": "", "interface_source": "cli",
            "target": "", "target_source": "cli",
            "adapter_speed": "", "adapter_speed_source": "cli",
            "transport": "", "transport_source": "cli"}
    base.update(over)
    return base


def _run_main(argv, *, config=None, params=None, resolve_param=None,
              raw_result=None, file_path=None):
    out, err = io.StringIO(), io.StringIO()
    records = {"state": [], "config": []}
    config = config if config is not None else {}
    params = params if params is not None else _params()
    raw_result = raw_result or {"status": "ok", "summary": "done",
                                "details": {"bytes_written": 16, "speed_kbps": 100}}

    def _rp(name, *_a, **_k):
        if resolve_param:
            return resolve_param(name)
        if name == "exe":
            return ("openocd", "cli")
        if name == "file":
            return (file_path, "cli")
        return (None, "default")

    old = sys.argv
    sys.argv = ["openocd_run.py", *argv]
    try:
        with ExitStack() as stack:
            def patch(obj, name, **kwargs):
                stack.enter_context(mock.patch.object(obj, name, **kwargs))

            ws = stack.enter_context(tempfile.TemporaryDirectory())
            patch(openocd_run, "workspace_root", return_value=ws)
            patch(openocd_run, "default_config_path", return_value="cfg.json")
            patch(openocd_run, "normalize_path", side_effect=str)
            patch(openocd_run, "load_json_file", return_value=config)
            patch(openocd_run, "load_workspace_state", return_value={})
            patch(openocd_run, "_state_lookup", return_value={})
            patch(openocd_run, "load_project_config", return_value={})
            patch(openocd_run, "resolve_openocd_params", return_value=params)
            patch(openocd_run, "resolve_param", side_effect=_rp)
            patch(openocd_run, "run_openocd", return_value=raw_result)
            patch(openocd_run, "update_state_entry",
                  side_effect=lambda *a, **k: records["state"].append(a) or {})
            patch(openocd_run, "save_project_config",
                  side_effect=lambda *a, **k: records["config"].append(a))
            stack.enter_context(redirect_stdout(out))
            stack.enter_context(redirect_stderr(err))
            try:
                rc = openocd_run.main()
            except SystemExit as exc:
                rc = exc.code if exc.code is not None else 0
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue(), records


class ValidationTests(unittest.TestCase):
    def test_missing_param_exits_one(self):
        def _raise(name):
            raise ValueError("exe 缺失")

        rc, _, err, _ = _run_main(["probe"], resolve_param=_raise)
        self.assertEqual(rc, 1)
        self.assertIn("exe 缺失", err)

    def test_invalid_operation_mode_exits_one(self):
        rc, _, err, _ = _run_main(["probe"], config={"operation_mode": "abc"})
        self.assertEqual(rc, 1)
        self.assertIn("operation_mode 非数字", err)

    def test_raw_blocked_at_mode_three(self):
        rc, _, err, _ = _run_main(["raw", "--command", "reset"], config={"operation_mode": 3})
        self.assertEqual(rc, 1)
        self.assertIn("禁止直接执行 raw", err)

    def test_flash_missing_file_exits_one(self):
        rc, _, err, _ = _run_main(
            ["flash"], file_path=os.path.join(tempfile.gettempdir(), "no-fw.hex"))
        self.assertEqual(rc, 1)
        self.assertIn("固件文件不存在", err)


class ResultEnvelopeTests(unittest.TestCase):
    def test_openocd_error_envelope(self):
        raw = {"status": "error", "error": {"code": "boom", "message": "failed"},
               "details": {}}
        rc, out, _, _ = _run_main(["probe", "--json"], raw_result=raw)
        self.assertEqual(rc, 1)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "error")
        self.assertEqual(payload["error"]["code"], "boom")

    def test_flash_success_persists_state_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            fw = os.path.join(tmp, "fw.hex")
            with open(fw, "w", encoding="utf-8") as fh:
                fh.write(":00000001FF\n")
            rc, out, _, records = _run_main(["flash", "--json"], file_path=fw)
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["metrics"]["bytes_written"], 16)
        self.assertEqual(records["state"][0][0], "last_flash")
        self.assertEqual(records["config"][0][1]["board"], "b.cfg")

    def test_probe_success_text_output(self):
        rc, out, _, records = _run_main(["probe"])
        self.assertIsNone(rc)
        self.assertIn("[probe] done", out)
        self.assertEqual(records["state"], [])

    def test_error_text_output(self):
        raw = {"status": "error", "error": {"code": "boom", "message": "failed"},
               "details": {}}
        rc, _, err, _ = _run_main(["probe"], raw_result=raw)
        self.assertEqual(rc, 1)
        self.assertIn("[probe] 失败 — failed", err)


# ── merged from tests/test_f242_openocd_run_helpers.py ──
# F-242: openocd_run 的命令构造与输出解析补测。
# 
# ## 覆盖对象
# 
# `scripts/openocd_run.py` 此前 79% 覆盖（2026-11-02 实测）：`build_action_commands`
# 的 flash/erase/reset/raw 全部分支、`infer_mass_erase_command` 的芯片映射，
# 以及 `parse_output` 的 error/probe/flash/erase/flash-banks/adapter-info 解析
# 未执行。
# 
# ## 夹具
# 
# 纯字符串输入，不启动 OpenOCD。

class InferMassEraseTests(unittest.TestCase):
    def test_known_families(self):
        self.assertEqual(openocd_run.infer_mass_erase_command("stm32f1x.cfg", ""),
                         "stm32f1x mass_erase 0")
        self.assertEqual(openocd_run.infer_mass_erase_command("", "stm32f4.cfg"),
                         "stm32f4x mass_erase 0")
        self.assertEqual(openocd_run.infer_mass_erase_command("gd32f1.cfg", ""),
                         "stm32f1x mass_erase 0")

    def test_unknown_returns_empty(self):
        self.assertEqual(openocd_run.infer_mass_erase_command("nrf52.cfg", ""), "")


class BuildActionTests(unittest.TestCase):
    def test_simple_actions(self):
        self.assertEqual(openocd_run.build_action_commands("probe"),
                         (["init", "targets", "shutdown"], None))
        self.assertEqual(openocd_run.build_action_commands("targets"),
                         (["init", "targets", "shutdown"], None))
        self.assertEqual(openocd_run.build_action_commands("flash-banks"),
                         (["init", "flash banks", "shutdown"], None))
        self.assertEqual(openocd_run.build_action_commands("adapter-info"),
                         (["adapter name", "transport list", "adapter speed", "shutdown"], None))

    def test_flash_hex_and_bin(self):
        cmds, err = openocd_run.build_action_commands("flash", file="fw.hex")
        self.assertIsNone(err)
        self.assertTrue(cmds[1].startswith("program {"))
        self.assertTrue(cmds[1].endswith("verify reset"))
        cmds, _ = openocd_run.build_action_commands("flash", file="fw.bin", address="0x08000000")
        self.assertTrue(cmds[1].endswith("verify reset 0x08000000"))

    def test_erase_mass_sector_and_auto(self):
        mass, _ = openocd_run.build_action_commands(
            "erase", target="stm32f1x.cfg", erase_mode="mass")
        self.assertIn("stm32f1x mass_erase 0", mass)
        sector, _ = openocd_run.build_action_commands(
            "erase", target="stm32f1x.cfg", erase_mode="sector", bank="1")
        self.assertIn("flash erase_sector 1 0 last", sector)
        auto, _ = openocd_run.build_action_commands(
            "erase", target="unknown.cfg", erase_mode="auto")
        self.assertIn("flash erase_sector 0 0 last", auto)

    def test_reset_modes(self):
        self.assertIn("reset run", openocd_run.build_action_commands("reset")[0])
        self.assertIn("reset halt",
                      openocd_run.build_action_commands("reset", reset_mode="halt")[0])
        self.assertIn("reset init",
                      openocd_run.build_action_commands("reset", reset_mode="init")[0])
        self.assertIn("reset init", openocd_run.build_action_commands("reset-init")[0])

    def test_raw_and_unknown(self):
        cmds, err = openocd_run.build_action_commands("raw", raw_commands=["reset", "halt"])
        self.assertEqual(cmds, ["reset", "halt", "shutdown"])
        self.assertIsNone(err)
        cmds, err = openocd_run.build_action_commands("bogus")
        self.assertEqual(cmds, [])
        self.assertEqual(err, "unknown_action")


class ParseOutputTests(unittest.TestCase):
    def test_error_pattern_wins(self):
        out = openocd_run.parse_output("Error: open failed\nInfo: other", "probe")
        self.assertEqual(out["error_code"], "adapter_open_failed")
        self.assertIn("raw", out)

    def test_probe_core_and_tap(self):
        text = ("Info : stm32f1x.cm3\n"
                "Info : JTAG tap: stm32f1x.cpu tap/device found\n")
        out = openocd_run.parse_output(text, "probe")
        self.assertEqual(out["core"], "stm32f1x.cm3")
        self.assertEqual(out["jtag_tap"], "stm32f1x.cpu")

    def test_flash_metrics(self):
        text = ("wrote 1024 bytes from file fw.hex in 0.500000s (2.000000 KiB/s)\n"
                "** Verified OK **\n"
                "** Programming Finished **\n")
        out = openocd_run.parse_output(text, "flash")
        self.assertEqual(out["bytes_written"], 1024)
        self.assertEqual(out["elapsed_s"], 0.5)
        self.assertEqual(out["speed_kbps"], 2.0)
        self.assertTrue(out["verified"])
        self.assertTrue(out["programmed"])

    def test_erase_sector_and_mass(self):
        sector = openocd_run.parse_output(
            "erased sectors 0 through 3 on flash bank 0 in 0.1s", "erase")
        self.assertTrue(sector["erased"])
        self.assertEqual(sector["mode"], "sector")
        self.assertEqual(sector["last_sector"], 3)
        mass = openocd_run.parse_output("mass erase complete", "erase")
        self.assertEqual(mass["mode"], "mass")

    def test_flash_banks_and_adapter(self):
        banks = openocd_run.parse_output("flash bank 0 stm32f1x\nother", "flash-banks")
        self.assertEqual(banks["flash_banks"], ["flash bank 0 stm32f1x"])
        adapter = openocd_run.parse_output(
            "adapter name: stlink\nTransport swd available", "adapter-info")
        self.assertEqual(adapter["adapter_name"], "stlink")
        self.assertIn("Transport swd available", adapter["transport_info"])


if __name__ == "__main__":
    unittest.main()
