r"""pin-mapping 与 ref.json / gen-maps 的交叉校验（F-271 / GAP-F-21 机检半边）。

## 背景

`data/pin-mapping-f103.json` 是"1:N 引脚映射"的唯一入册处，入册纪律是
**无出处不入册**：每行必须带 DS5319 Table 5 的页码引文（F-193/F-199）。
2026-12-07 复核时该档仍只有 CAN 四行——补 USART/SPI/I2C/TIM/ADC 需要逐行
页码，而本机离线环境拿不到官方 PDF（st.com 对 curl 返回 567、对 WebFetch
返回 503），按纪律不硬造。

## 本钉锁什么

既然"补全"暂时做不了，就把"已入册的行必须与仓内另一份带出处数据自洽"
钉死，等真补数据时不会引入互相矛盾的两份事实：

1. **外设存在性**：pin-mapping 的每个外设块必须出现在 ref.json
   `peripherals` 里（拼错/臆造外设名即红）；
2. **封装边界**：引脚键必须是 LQFP48 实际引出的脚（PA0-15 / PB0-15 /
   PC13-15 / PD0-1），超出即红；
3. **信号一致性**：ref.json `_relationships.<P>.pins` 有该外设时，每行的
   功能名与脚位必须能在关系表里找到同号信号（如 `USART1_TX` ↔
   `pins.TX = PA9`）；CAN 在关系表里没有引脚（只有 DS5319 表），只做前两条；
4. **第三源互证**：gen-maps `tim_ch_pins`（TIM2-4 默认通道脚）与 ref.json
   关系表的 `CH1-4` 逐脚一致——两份数据各自独立入册，对不上就是其中一份
   写错了。
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

from wb_common import TOOLKIT_ROOT  # noqa: E402

DATA = os.path.join(TOOLKIT_ROOT, "data")


def _load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


# LQFP48 封装实际引出的 GPIO（DS5319 Table 4/5 的封装脚位面）
LQFP48_PINS = (
    {f"PA{i}" for i in range(16)}
    | {f"PB{i}" for i in range(16)}
    | {"PC13", "PC14", "PC15"}
    | {"PD0", "PD1"}
)


class PinMappingCrosscheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping = _load("pin-mapping-f103.json")
        cls.ref = _load("stm32f103-ref.json")
        cls.gen = _load("stm32f103-gen-maps.json")

    def _blocks(self):
        return {k: v for k, v in self.mapping.items() if k != "_meta"}

    def test_every_peripheral_block_exists_in_ref(self):
        known = set(self.ref["peripherals"])
        for name in self._blocks():
            with self.subTest(peripheral=name):
                self.assertIn(name, known,
                              f"{name} 不在 ref.json peripherals 里")

    def test_every_pin_is_available_on_lqfp48(self):
        for name, rows in self._blocks().items():
            for pin in rows:
                with self.subTest(peripheral=name, pin=pin):
                    self.assertIn(pin, LQFP48_PINS,
                                  f"{name}.{pin} 超出 LQFP48 封装脚位")

    def test_rows_agree_with_ref_relationship_pins(self):
        rel = self.ref["_relationships"]
        checked = 0
        for name, rows in self._blocks().items():
            ref_pins = (rel.get(name) or {}).get("pins")
            if not ref_pins:
                continue          # CAN 等只有 DS 表、无关系表的档
            signal_to_pin = {
                f"{name}_{sig.upper()}": f"P{info['port']}{info['pin']}"
                for sig, info in ref_pins.items()
            }
            for pin, row in rows.items():
                with self.subTest(peripheral=name, pin=pin):
                    self.assertIn(row["function"], signal_to_pin,
                                  f"{row['function']} 不在 ref 关系表信号集里")
                    self.assertEqual(signal_to_pin[row["function"]], pin)
                    checked += 1
        # 2026-12-09 (feat/complete-f103-pin-mapping): 12 个带关系表的外设
        # (USART1-3/I2C1-2/SPI1-2/TIM1-4/ADC1) 已入册，checked = 38 行逐脚比对。
        self.assertEqual(checked, 38,
                         "与 ref 关系表逐脚比对的应恰为 38 行")

    def test_tim_ch_pins_match_ref_relationships(self):
        rel = self.ref["_relationships"]
        pairs = 0
        for key, pin in self.gen["tim_ch_pins"].items():
            timer, ch = key.split(":")
            ref_pins = (rel.get(timer) or {}).get("pins") or {}
            info = ref_pins.get(f"CH{ch}")
            if info is None:
                continue
            with self.subTest(timer=timer, channel=ch):
                self.assertEqual(f"P{info['port']}{info['pin']}", pin)
                pairs += 1
        self.assertEqual(pairs, 12,
                         "TIM2-4 × CH1-4 应有 12 对互证，少于 12 说明某侧数据缺失")


if __name__ == "__main__":
    unittest.main()
