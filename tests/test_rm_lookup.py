r"""F-239: rm_lookup 的关系查询与 CLI 路由补测。

## 覆盖对象

`scripts/rm_lookup.py` 此前 71% 覆盖（2026-11-02 实测）：`search_relationships`
的全部关系/类型别名/模糊建议分支、`format_rel_result`，以及 `main()` 的
--rel / --list / 无参帮助路由未执行。pins / 配方 / 人读输出的数据面已由
`test_rm_lookup_pins.py` 与 `test_rm_lookup_human_output.py` 覆盖。

## 夹具

关系查询用合成 ref 字典（分支判定），CLI 路由用仓内真实 ref.json（只读）。
"""


import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import rm_lookup  # noqa: E402


# ── merged from tests/test_f239_rm_lookup.py ──
# F-239: rm_lookup 的关系查询与 CLI 路由补测。
# 
# ## 覆盖对象
# 
# `scripts/rm_lookup.py` 此前 71% 覆盖（2026-11-02 实测）：`search_relationships`
# 的全部关系/类型别名/模糊建议分支、`format_rel_result`，以及 `main()` 的
# --rel / --list / 无参帮助路由未执行。pins / 配方 / 人读输出的数据面已由
# `test_rm_lookup_pins.py` 与 `test_rm_lookup_human_output.py` 覆盖。
# 
# ## 夹具
# 
# 关系查询用合成 ref 字典（分支判定），CLI 路由用仓内真实 ref.json（只读）。

REF = {
    "_relationships": {
        "USART1": {"bus": "APB2", "dma": {"tx": "DMA1_CH4"},
                   "pins": ["PA9", "PA10"], "irq": "USART1_IRQn"},
        "I2C1": {"bus": "APB1", "pins": ["PB6", "PB7"]},
    }
}


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["rm_lookup.py", *argv]
    try:
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = rm_lookup.main()
            except SystemExit as exc:
                rc = exc.code if exc.code is not None else 0
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class SearchRelationshipsTests(unittest.TestCase):
    def test_no_relationships_data(self):
        result = rm_lookup.search_relationships("USART1 DMA", {})
        self.assertIn("No _relationships", result["error"])

    def test_all_relationships_when_no_type(self):
        result = rm_lookup.search_relationships("USART1", REF)
        self.assertEqual(result["peripheral"], "USART1")
        self.assertIn("dma", result["relationships"])

    def test_type_lookup(self):
        result = rm_lookup.search_relationships("USART1 dma", REF)
        self.assertEqual(result["type"], "dma")
        self.assertEqual(result["data"], {"tx": "DMA1_CH4"})

    def test_type_alias_pin_maps_to_pins(self):
        result = rm_lookup.search_relationships("I2C1 pin", REF)
        self.assertEqual(result["type"], "pins")

    def test_missing_type_lists_available(self):
        result = rm_lookup.search_relationships("I2C1 dma", REF)
        self.assertIn("not available", result["error"])
        self.assertIn("bus", result["error"])

    def test_unknown_peripheral_suggests_close_match(self):
        result = rm_lookup.search_relationships("USART DMA", REF)
        self.assertIn("Did you mean", result["suggestion"])

    def test_unknown_peripheral_without_match(self):
        result = rm_lookup.search_relationships("SPI9 DMA", REF)
        self.assertIn("not in relationships DB", result["error"])


class FormatRelResultTests(unittest.TestCase):
    def test_error_with_suggestion(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rm_lookup.format_rel_result(
                {"query": "USART", "error": "nope", "suggestion": "Did you mean: USART1?"})
        self.assertIn("nope", out.getvalue())
        self.assertIn("Did you mean", out.getvalue())

    def test_all_relationships_render(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rm_lookup.format_rel_result(
                {"query": "USART1", "peripheral": "USART1",
                 "relationships": {"bus": "APB2", "dma": {"tx": "CH4"}}})
        text = out.getvalue()
        self.assertIn("USART1 全部关系", text)
        self.assertIn("bus: APB2", text)
        self.assertIn('"tx": "CH4"', text)

    def test_typed_data_render_dict_and_scalar(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rm_lookup.format_rel_result(
                {"query": "q", "peripheral": "USART1", "type": "dma",
                 "data": {"tx": "CH4"}})
            rm_lookup.format_rel_result(
                {"query": "q", "peripheral": "USART1", "type": "irq",
                 "data": "USART1_IRQn"})
        text = out.getvalue()
        self.assertIn("USART1 → dma", text)
        self.assertIn("tx: CH4", text)
        self.assertIn("USART1_IRQn", text)


class MainRouteTests(unittest.TestCase):
    def test_rel_text_output(self):
        rc, out, _ = _run(["--rel", "USART1 DMA"])
        self.assertIsNone(rc)
        self.assertIn("USART1", out)

    def test_rel_json_output(self):
        rc, out, _ = _run(["--rel", "USART1 DMA", "--json"])
        self.assertIsNone(rc)
        payload = json.loads(out)
        self.assertEqual(payload["peripheral"], "USART1")

    def test_rel_unknown_reports_error(self):
        rc, out, _ = _run(["--rel", "SPI9 DMA"])
        self.assertIsNone(rc)
        self.assertIn("not in relationships DB", out)

    def test_list_prints_peripherals(self):
        rc, out, _ = _run(["--list"])
        self.assertIsNone(rc)
        self.assertIn("STM32F103 参考手册知识库", out)
        self.assertIn("个外设", out)

    def test_no_arguments_prints_help(self):
        rc, out, _ = _run([])
        self.assertIsNone(rc)
        self.assertIn("usage", out.lower())


# ── merged from tests/test_f244_rm_lookup_extra.py ──
# F-244: rm_lookup 的 pin-mapping 载入校验 / 人读输出 / CLI 互斥提示补测。
# 
# ## 覆盖对象
# 
# `scripts/rm_lookup.py` 此前 89% 覆盖（2026-11-02 实测）：`load_pin_mapping`
# 的缺失/损坏/结构六种拒绝、`format_pins_result` 的入册与未入册两种输出、
# `run_pins_mode` 的 rc 0/1/2、`main` 的 `--pins ""` 用法错误与同级互斥提示
# 未执行。

class LoadMappingTests(unittest.TestCase):
    def _load(self, payload, raw=False):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "pins.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(payload if raw else json.dumps(payload))
            return rm_lookup.load_pin_mapping(path)

    def test_missing_file(self):
        with self.assertRaises(rm_lookup.PinMappingError) as ctx:
            rm_lookup.load_pin_mapping(os.path.join(tempfile.gettempdir(), "no-pins.json"))
        self.assertIn("不存在", str(ctx.exception))

    def test_corrupt_json(self):
        with self.assertRaises(rm_lookup.PinMappingError):
            self._load("{broken", raw=True)

    def test_top_level_not_object(self):
        with self.assertRaises(rm_lookup.PinMappingError):
            self._load([1, 2])

    def test_block_not_object(self):
        with self.assertRaises(rm_lookup.PinMappingError):
            self._load({"CAN": [1]})

    def test_entry_not_object(self):
        with self.assertRaises(rm_lookup.PinMappingError):
            self._load({"CAN": {"PA11": "CANRX"}})

    def test_missing_required_key(self):
        with self.assertRaises(rm_lookup.PinMappingError) as ctx:
            self._load({"CAN": {"PA11": {"function": "CANRX"}}})
        self.assertIn("缺必需键", str(ctx.exception))

    def test_valid_mapping(self):
        data = self._load({"CAN": {"PA11": {"function": "CANRX", "column": "1",
                                            "source": "DS5319"}}})
        self.assertIn("CAN", data)


class FormatPinsTests(unittest.TestCase):
    def test_registered_rows(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rm_lookup.format_pins_result({
                "query": "can", "registered": True,
                "rows": [{"pin": "PA11", "function": "CANRX",
                          "column": "1", "source": "DS5319"}]})
        text = out.getvalue()
        self.assertIn("=== pin-mapping: CAN ===", text)
        self.assertIn("PA11", text)
        self.assertIn("CANRX", text)

    def test_unregistered_points_to_changelog(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rm_lookup.format_pins_result(
                {"query": "SPI", "registered": False, "known": ["CAN", "I2C1"]})
        text = out.getvalue()
        self.assertIn("未入册", text)
        self.assertIn("CAN, I2C1", text)
        self.assertIn("F-189/F-193", text)


class RunPinsModeTests(unittest.TestCase):
    def test_empty_query_returns_two(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(rm_lookup.run_pins_mode("  "), 2)
        self.assertIn("非空外设名", err.getvalue())

    def test_missing_data_returns_one(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = rm_lookup.run_pins_mode(
                "CAN", path=os.path.join(tempfile.gettempdir(), "no-pins.json"))
        self.assertEqual(rc, 1)
        self.assertIn("Error:", err.getvalue())

    def test_registered_json_returns_zero(self):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = rm_lookup.run_pins_mode("CAN", json_mode=True)
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out.getvalue())["registered"])


class MainMutualExclusionTests(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        old = sys.argv
        sys.argv = ["rm_lookup.py", *argv]
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    rc = rm_lookup.main()
                except SystemExit as exc:
                    rc = exc.code if exc.code is not None else 0
        finally:
            sys.argv = old
        return rc, out.getvalue(), err.getvalue()

    def test_empty_pins_is_usage_error(self):
        rc, _, err = self._run(["--pins", ""])
        self.assertEqual(rc, 2)
        self.assertIn("非空外设名", err)

    def test_query_plus_pins_note(self):
        rc, _, err = self._run(["CAN", "--pins", "CAN", "--json"])
        self.assertEqual(rc, 0)
        self.assertIn("query 与 --pins 同给", err)

    def test_list_plus_pins_note(self):
        rc, out, err = self._run(["--list", "--pins", "CAN"])
        self.assertIsNone(rc)
        self.assertIn("--pins 本次未执行", err)
        self.assertIn("参考手册知识库", out)


if __name__ == "__main__":
    unittest.main()
