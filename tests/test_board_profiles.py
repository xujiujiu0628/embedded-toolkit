r"""Phase 3 板卡一等实体 (Board Profile) 回归钉。

覆盖:
  1. 示例模板可加载 (stm32f103c8-bluepill / esp32s3-devkitc);
  2. 三层解耦: 板卡层 ↔ 芯片层 (data/*-ref.json) ↔ 本机层 (machine.json);
  3. 非法 board_id / 缺字段 / evidence 键被拒;
  4. `board_from_workspace` 从 .workbench/config.json 的 board 键解析;
  5. load_machine / load_ref 原有行为不变。
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import wb_common  # noqa: E402


class BoardProfileTests(unittest.TestCase):
    def test_load_bluepill_example(self):
        board = wb_common.load_board("stm32f103c8-bluepill")
        self.assertEqual(board["board_id"], "stm32f103c8-bluepill")
        self.assertEqual(board["chip"], "stm32f103")
        self.assertEqual(board["probe"]["backend"], "openocd")
        self.assertEqual(board["uart"]["baudrate"], 115200)
        self.assertEqual(board["pins"]["led"]["pin"], 13)
        self.assertTrue(board["docs"])

    def test_load_esp32s3_example(self):
        board = wb_common.load_board("esp32s3-devkitc")
        self.assertEqual(board["chip"], "esp32s3")
        self.assertEqual(board["probe"]["backend"], "esptool")
        self.assertEqual(board["probe"]["chip"], "esp32s3")

    def test_board_never_carries_evidence(self):
        board = wb_common.load_board("stm32f103c8-bluepill")
        self.assertNotIn("evidence", board)
        # 红线: docs/描述只是连接提示, 不得混入证据字段
        self.assertNotIn("evidence", board.get("docs", [{}])[0])

    def test_chip_ref_resolution(self):
        path = wb_common.resolve_chip_ref("stm32f103")
        self.assertIsNotNone(path)
        self.assertTrue(path.endswith("stm32f103-ref.json"))
        self.assertIsNone(wb_common.resolve_chip_ref("esp32s3"))

    def test_list_boards_includes_examples(self):
        ids = wb_common.list_boards()
        self.assertIn("stm32f103c8-bluepill", ids)
        self.assertIn("esp32s3-devkitc", ids)

    def test_invalid_board_id_rejected(self):
        with self.assertRaises(wb_common.BoardProfileError):
            wb_common.load_board("../../etc/passwd")

    def test_unknown_board_lists_available(self):
        with self.assertRaises(wb_common.BoardProfileError) as ctx:
            wb_common.load_board("no-such-board")
        self.assertIn("stm32f103c8-bluepill", str(ctx.exception))

    def test_missing_required_field_rejected(self):
        tmp = tempfile.mkdtemp(prefix="p3_board_")
        with open(os.path.join(tmp, "bad.example.json"), "w", encoding="utf-8") as fh:
            json.dump({"board_id": "bad", "chip": "stm32f103"}, fh)
        with self.assertRaises(wb_common.BoardProfileError) as ctx:
            wb_common.load_board("bad", boards_dir=tmp)
        self.assertIn("probe", str(ctx.exception))

    def test_evidence_key_rejected(self):
        tmp = tempfile.mkdtemp(prefix="p3_ev_")
        with open(os.path.join(tmp, "sneaky.example.json"), "w", encoding="utf-8") as fh:
            json.dump({
                "board_id": "sneaky", "name": "x", "chip": "stm32f103",
                "probe": {}, "uart": {}, "pins": {}, "docs": [],
                "evidence": "hardware_validated",
            }, fh)
        with self.assertRaises(wb_common.BoardProfileError) as ctx:
            wb_common.load_board("sneaky", boards_dir=tmp)
        self.assertIn("evidence", str(ctx.exception))

    def test_board_from_workspace(self):
        ws = tempfile.mkdtemp(prefix="p3_ws_")
        os.makedirs(os.path.join(ws, ".workbench"))
        with open(os.path.join(ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"board": "stm32f103c8-bluepill"}, fh)
        board = wb_common.board_from_workspace(ws)
        self.assertEqual(board["board_id"], "stm32f103c8-bluepill")

    def test_board_from_workspace_absent_returns_none(self):
        ws = tempfile.mkdtemp(prefix="p3_ws_none_")
        os.makedirs(os.path.join(ws, ".workbench"))
        with open(os.path.join(ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({}, fh)
        self.assertIsNone(wb_common.board_from_workspace(ws))

    def test_three_layers_stay_independent(self):
        board = wb_common.load_board("stm32f103c8-bluepill")
        ref = wb_common.load_ref()
        machine = wb_common.load_machine()
        self.assertEqual(ref["_meta"]["chip"], "STM32F103C8T6")
        self.assertIn("peripherals", ref)
        self.assertIsInstance(machine, dict)
        self.assertNotEqual(board.get("chip"), ref.get("chip"))
        self.assertNotIn("openocd_exe", board)


if __name__ == "__main__":
    unittest.main()
