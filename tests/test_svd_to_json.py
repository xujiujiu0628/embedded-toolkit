r"""F-237: svd_to_json 的 CLI 与解析基元补测。

## 覆盖对象

`scripts/svd_to_json.py` 此前 63% 覆盖（2026-11-02 实测）：`main()` 整段
（--list / --periph / --all / --merge / 错误分支）从未执行，另有
`parse_bit_range`、`parse_dim_element_group` 等基元缺测。

## 夹具

临时目录里合成最小 SVD（两个外设：标量寄存器 + dimElementGroup 数组），
不依赖 Keil Pack / ST 官方 SVD，CI 陌生人克隆路径也能跑。
"""


import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import io
from contextlib import redirect_stdout
from contextlib import redirect_stderr
from io import StringIO

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import svd_to_json  # noqa: E402


# ── merged from tests/test_f237_svd_to_json.py ──
# F-237: svd_to_json 的 CLI 与解析基元补测。
# 
# ## 覆盖对象
# 
# `scripts/svd_to_json.py` 此前 63% 覆盖（2026-11-02 实测）：`main()` 整段
# （--list / --periph / --all / --merge / 错误分支）从未执行，另有
# `parse_bit_range`、`parse_dim_element_group` 等基元缺测。
# 
# ## 夹具
# 
# 临时目录里合成最小 SVD（两个外设：标量寄存器 + dimElementGroup 数组），
# 不依赖 Keil Pack / ST 官方 SVD，CI 陌生人克隆路径也能跑。

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


SCRIPTS = os.path.join(ROOT, "scripts")


SVD_XML = """<?xml version="1.0" encoding="utf-8"?>
<device>
  <peripherals>
    <peripheral>
      <name>GPIOA</name>
      <description>General purpose IO</description>
      <baseAddress>0x40010800</baseAddress>
      <registers>
        <register>
          <name>CRL</name>
          <description>Configuration low</description>
          <addressOffset>0x00</addressOffset>
          <fields>
            <field>
              <name>MODE0</name>
              <description>Mode bits</description>
              <bitRange>[1:0]</bitRange>
            </field>
            <field>
              <name>CNF0</name>
              <bitOffset>2</bitOffset>
              <bitWidth>2</bitWidth>
              <access>read-only</access>
              <enumeratedValues>
                <enumeratedValue><name>IN</name><value>0</value></enumeratedValue>
                <enumeratedValue><name>OUT</name><value>1</value><description>Output</description></enumeratedValue>
              </enumeratedValues>
            </field>
          </fields>
        </register>
      </registers>
    </peripheral>
    <peripheral>
      <name>TIM2</name>
      <description>Timer 2</description>
      <baseAddress>0x40000000</baseAddress>
      <registers>
        <register>
          <name>CCR%s</name>
          <description>Capture compare</description>
          <dim>4</dim>
          <dimIncrement>0x4</dimIncrement>
          <dimIndex>1,2,3,4</dimIndex>
          <addressOffset>0x34</addressOffset>
        </register>
      </registers>
    </peripheral>
  </peripherals>
</device>
"""


def _write_svd(tmpdir: str, text: str = SVD_XML) -> str:
    path = os.path.join(tmpdir, "mini.svd")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "svd_to_json.py"), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=ROOT, timeout=120,
    )


class ParseBitRangeTests(unittest.TestCase):
    def test_low_nibble(self):
        self.assertEqual(svd_to_json.parse_bit_range("[3:0]"), (0, 4))

    def test_high_nibble(self):
        self.assertEqual(svd_to_json.parse_bit_range("[31:16]"), (16, 16))

    def test_single_bit(self):
        self.assertEqual(svd_to_json.parse_bit_range("[5:5]"), (5, 1))


class ParseDimElementGroupTests(unittest.TestCase):
    def test_plain_register_has_no_dimension(self):
        reg = ET.fromstring("<register><name>CR</name></register>")
        self.assertEqual(svd_to_json.parse_dim_element_group(reg), [(None, None)])

    def test_placeholder_name_uses_dim_index(self):
        reg = ET.fromstring(
            "<register><name>CCR%s</name><dim>4</dim>"
            "<dimIncrement>0x4</dimIncrement><dimIndex>1,2,3,4</dimIndex></register>"
        )
        self.assertEqual(
            svd_to_json.parse_dim_element_group(reg),
            [("1", 0), ("2", 1), ("3", 2), ("4", 3)],
        )

    def test_name_without_placeholder_gets_underscore_suffix(self):
        reg = ET.fromstring(
            "<register><name>CCR</name><dim>2</dim>"
            "<dimIncrement>0x4</dimIncrement></register>"
        )
        self.assertEqual(
            svd_to_json.parse_dim_element_group(reg),
            [("_0", 0), ("_1", 1)],
        )


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svd = _write_svd(self.tmp.name)

    def test_extract_single_returns_fields_and_enums(self):
        name, data = svd_to_json.extract_single(self.svd, "GPIOA")
        self.assertEqual(name, "GPIOA")
        self.assertEqual(data["base"], "0x40010800")
        crl = data["registers"]["CRL"]
        self.assertEqual(crl["offset"], "0x00")
        self.assertEqual(crl["bits"]["0:1"]["name"], "MODE0")
        self.assertEqual(crl["bits"]["2:3"]["access"], "read-only")
        self.assertEqual(crl["bits"]["2:3"]["enum"]["OUT"], {"value": "1", "desc": "Output"})

    def test_register_array_offsets_follow_dim_increment(self):
        _, data = svd_to_json.extract_single(self.svd, "TIM2")
        self.assertEqual(sorted(data["registers"]), ["CCR1", "CCR2", "CCR3", "CCR4"])
        self.assertEqual(data["registers"]["CCR1"]["offset"], "0x34")
        self.assertEqual(data["registers"]["CCR2"]["offset"], "0x0038")
        self.assertEqual(data["registers"]["CCR4"]["offset"], "0x0040")

    def test_extract_single_missing_peripheral_returns_none(self):
        name, data = svd_to_json.extract_single(self.svd, "NOPE")
        self.assertIsNone(name)
        self.assertIsNone(data)

    def test_list_peripherals_reports_name_base_and_desc(self):
        periphs = svd_to_json.list_peripherals(self.svd)
        by_name = {p["name"]: p for p in periphs}
        self.assertEqual(by_name["GPIOA"]["base"], "0x40010800")
        self.assertEqual(by_name["TIM2"]["desc"], "Timer 2")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svd = _write_svd(self.tmp.name)

    def test_missing_svd_exits_one(self):
        proc = _run_cli("--svd", os.path.join(self.tmp.name, "nope.svd"), "--list")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("SVD file not found", proc.stderr)

    def test_list_prints_peripherals(self):
        proc = _run_cli("--svd", self.svd, "--list")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("GPIOA", proc.stdout)
        self.assertIn("Total: 2 peripherals", proc.stdout)

    def test_periph_json_output(self):
        proc = _run_cli("--svd", self.svd, "--periph", "GPIOA", "--json")
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(data["GPIOA"]["base"], "0x40010800")

    def test_periph_human_output(self):
        proc = _run_cli("--svd", self.svd, "--periph", "GPIOA")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("=== GPIOA ===", proc.stdout)
        self.assertIn("Registers", proc.stdout)
        self.assertIn("bit 0:1: MODE0", proc.stdout)

    def test_periph_missing_exits_one(self):
        proc = _run_cli("--svd", self.svd, "--periph", "NOPE")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not found", proc.stderr)

    def test_all_to_out_dir_writes_one_file_per_peripheral(self):
        out = os.path.join(self.tmp.name, "out")
        proc = _run_cli("--svd", self.svd, "--all", "--out", out)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Extracted 2 peripherals", proc.stdout)
        self.assertEqual(sorted(os.listdir(out)), ["gpioa.json", "tim2.json"])

    def test_all_without_out_prints_json(self):
        proc = _run_cli("--svd", self.svd, "--all")
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(sorted(data), ["GPIOA", "TIM2"])

    def test_all_merge_into_ref(self):
        ref = os.path.join(self.tmp.name, "ref.json")
        with open(ref, "w", encoding="utf-8") as fh:
            json.dump({"peripherals": {}, "_meta": {}}, fh)
        proc = _run_cli("--svd", self.svd, "--all", "--merge", ref)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Merged 2 new peripherals", proc.stdout)
        with open(ref, encoding="utf-8") as fh:
            merged = json.load(fh)
        self.assertEqual(sorted(merged["peripherals"]), ["GPIOA", "TIM2"])
        self.assertEqual(merged["_meta"]["peripheral_count"], 2)

    def test_all_without_peripherals_element_exits_one(self):
        bad = _write_svd(self.tmp.name, "<device></device>")
        proc = _run_cli("--svd", bad, "--all")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("No <peripherals> element", proc.stderr)

    def test_no_action_prints_help(self):
        proc = _run_cli("--svd", self.svd)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--periph", proc.stdout)


# ── merged from tests/test_f244_svd_extra.py ──
# F-244: svd_to_json 的中断/寄存器属性/人读输出补测。
# 
# ## 覆盖对象
# 
# `scripts/svd_to_json.py` 此前 86% 覆盖（2026-11-02 实测）：interrupt 解析、
# 寄存器的 size/access/reset 非缺省属性、无 addressOffset 的跳过、
# `--periph` 人读输出（含 enum 注记）未执行。
# 
# ## 夹具
# 
# 合成 SVD：一个带中断与非常规属性的外设 + 一个人读路径。纯 XML 字符串，
# 不依赖官方 SVD。

SVD = """<?xml version="1.0" encoding="utf-8"?>
<device><peripherals>
  <peripheral>
    <name>USART1</name><description>USART</description>
    <baseAddress>0x40013800</baseAddress>
    <interrupt><name>USART1_IRQn</name><value>37</value>
      <description>USART1 global</description></interrupt>
    <registers>
      <register>
        <name>SR</name><description>Status</description>
        <addressOffset>0x00</addressOffset>
        <size>16</size><access>read-only</access><resetValue>0xC0</resetValue>
        <fields>
          <field><name>TXE</name><bitRange>[7:7]</bitRange>
            <enumeratedValues>
              <enumeratedValue><name>EMPTY</name><value>1</value></enumeratedValue>
            </enumeratedValues>
          </field>
        </fields>
      </register>
      <register><name>NOOFFSET</name><size>8</size></register>
    </registers>
  </peripheral>
</peripherals></device>
"""


class SvdExtraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svd = os.path.join(self.tmp.name, "x.svd")
        with open(self.svd, "w", encoding="utf-8") as fh:
            fh.write(SVD)

    def test_interrupts_and_register_attributes(self):
        name, data = svd_to_json.extract_single(self.svd, "USART1")
        self.assertEqual(name, "USART1")
        self.assertEqual(data["interrupts"], [
            {"name": "USART1_IRQn", "value": 37, "desc": "USART1 global"}])
        sr = data["registers"]["SR"]
        self.assertEqual(sr["size"], "16")
        self.assertEqual(sr["access"], "read-only")
        self.assertEqual(sr["reset"], "0xC0")
        self.assertNotIn("NOOFFSET", data["registers"])

    def test_human_periph_output(self):
        out = io.StringIO()
        old = sys.argv
        sys.argv = ["svd_to_json.py", "--svd", self.svd, "--periph", "USART1"]
        try:
            with redirect_stdout(out):
                svd_to_json.main()
        finally:
            sys.argv = old
        text = out.getvalue()
        self.assertIn("=== USART1 ===", text)
        self.assertIn("Interrupts:", text)
        self.assertIn("Registers (1):", text)
        self.assertIn("bit 7: TXE", text)
        self.assertIn("enum: EMPTY", text)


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

MINI_SVD = """<?xml version="1.0" encoding="utf-8"?>
<device><peripherals>
  <peripheral>
    <name>GPIOA</name><description>GPIO</description><baseAddress>0x40010800</baseAddress>
    <registers>
      <register><name>CRL</name><addressOffset>0x00</addressOffset></register>
    </registers>
  </peripheral>
</peripherals></device>
"""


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


class SvdCliInProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.svd = os.path.join(self.tmp.name, "mini.svd")
        with open(self.svd, "w", encoding="utf-8") as fh:
            fh.write(MINI_SVD)

    def test_missing_svd_exits_one(self):
        rc, _, err = _call(svd_to_json.main, "--svd", os.path.join(self.tmp.name, "no.svd"), "--list")
        self.assertEqual(rc, 1)
        self.assertIn("SVD file not found", err)

    def test_list_prints_peripheral(self):
        rc, out, _ = _call(svd_to_json.main, "--svd", self.svd, "--list")
        self.assertIsNone(rc)
        self.assertIn("GPIOA", out)

    def test_periph_json(self):
        rc, out, _ = _call(svd_to_json.main, "--svd", self.svd, "--periph", "GPIOA", "--json")
        self.assertIsNone(rc)
        self.assertEqual(json.loads(out)["GPIOA"]["base"], "0x40010800")

    def test_periph_missing_exits_one(self):
        rc, _, err = _call(svd_to_json.main, "--svd", self.svd, "--periph", "NOPE")
        self.assertEqual(rc, 1)
        self.assertIn("not found", err)

    def test_all_to_out_dir(self):
        out_dir = os.path.join(self.tmp.name, "out")
        rc, out, _ = _call(svd_to_json.main, "--svd", self.svd, "--all", "--out", out_dir)
        self.assertIsNone(rc)
        self.assertIn("Extracted 1 peripherals", out)
        self.assertEqual(os.listdir(out_dir), ["gpioa.json"])

    def test_no_action_prints_help(self):
        rc, out, _ = _call(svd_to_json.main, "--svd", self.svd)
        self.assertIsNone(rc)
        self.assertIn("--periph", out)


if __name__ == "__main__":
    unittest.main()
