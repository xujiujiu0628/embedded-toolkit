#!/usr/bin/env python3
"""
svd_to_json.py — CMSIS SVD XML to deterministic JSON extraction

Extracts peripheral register definitions from ARM CMSIS SVD files.
Zero AI involvement — register addresses, bit positions, and field names
are parsed deterministically from the XML.

Usage:
    python svd_to_json.py --svd STM32F103xx.svd --periph I2C1
    python svd_to_json.py --svd STM32F103xx.svd --all --out knowledge/peripherals/
    python svd_to_json.py --svd STM32F103xx.svd --list    # list all peripherals

SVD source locations for STM32F103:
    - CubeMX: ~/STM32Cube/db/mcu/STM32F103C8Tx.xml (may need conversion)
    - Keil Pack: <keil-pack-root>/ARM/Pack/Keil/STM32F1xx_DFP/x.x.x/CMSIS/SVD/STM32F103xx.svd
    - ST GitHub: https://github.com/STMicroelectronics/cmsis-device-f1
    - Community: https://github.com/posborne/cmsis-svd (mirrors)

Output schema compatible with stm32f103-ref.json "peripherals" format.
"""

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

# F-236: Python 3.11+ 的 -I 隐含 -P，脚本目录不再自动进 sys.path[0]；
# 显式自引导，隔离模式下也能解析同目录兄弟模块。
import sys as _sys
from pathlib import Path as _Path

_SCRIPTS_DIR = _Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in _sys.path:
    _sys.path.insert(0, str(_SCRIPTS_DIR))

from wb_common import atomic_write_json
from wb_common import force_utf8_streams  # F-268: 统一 UTF-8 出口 (F-157 收编版)


def parse_bit_range(bit_range_str):
    """Parse CMSIS SVD bitRange '[msb:lsb]' into (offset, width)."""
    s = bit_range_str.strip().lstrip('[').rstrip(']')
    msb, lsb = s.split(':')
    msb, lsb = int(msb), int(lsb)
    offset = lsb
    width = msb - lsb + 1
    return offset, width


def parse_dim_element_group(reg_elem):
    """Parse dimElementGroup for register arrays (e.g., TIM2_CCR[1..4]).

    Returns list of (name_suffix, dim_index) tuples, or [(None, None)] if not an array.
    """
    dim = reg_elem.find('dim')
    dim_increment = reg_elem.find('dimIncrement')
    dim_index_text = reg_elem.find('dimIndex')
    if dim is None or dim_increment is None:
        return [(None, None)]

    dim_count = int(dim.text, 0) if dim.text else 1

    indices = []
    if dim_index_text is not None and dim_index_text.text:
        indices = [s.strip() for s in dim_index_text.text.split(',')]
    else:
        indices = [str(i) for i in range(dim_count)]

    # Build suffix: replace %s placeholder in name, or append index
    name_elem = reg_elem.find('name')
    base_name = name_elem.text if name_elem is not None and name_elem.text else ''
    has_placeholder = '%s' in base_name

    result = []
    for i, idx in enumerate(indices[:dim_count]):
        suffix = idx if has_placeholder else f'_{idx}'
        result.append((suffix, i))
    return result


def _field_bit_key(field_elem):
    """字段位域位置 → bit_key ("n" 单比特 或 "lo:hi")；无法解析返回 None。

    F-226 (WB-05 L-3): 三种 CMSIS SVD 风格全收 —— <bitRange> /
    <bitOffset>+<bitWidth> / <lsb>+<msb>。旧版主路径仅前两种 (lsb/msb
    静默丢弃), 回填路径仅第二种且缺省 offset=0/width=1 (编造位域)。
    """
    bit_range = field_elem.find('bitRange')
    if bit_range is not None and bit_range.text:
        offset, width = parse_bit_range(bit_range.text)
        return str(offset) if width == 1 else f"{offset}:{offset+width-1}"
    bit_offset = field_elem.find('bitOffset')
    if bit_offset is not None and bit_offset.text:
        offset = int(bit_offset.text, 0)
        bit_width = field_elem.find('bitWidth')
        width = int(bit_width.text, 0) if bit_width is not None and bit_width.text else 1
        return str(offset) if width == 1 else f"{offset}:{offset+width-1}"
    lsb = field_elem.find('lsb')
    msb = field_elem.find('msb')
    if lsb is not None and lsb.text and msb is not None and msb.text:
        lo = int(lsb.text, 0)
        hi = int(msb.text, 0)
        if hi < lo:
            return None
        return str(lo) if hi == lo else f"{lo}:{hi}"
    return None


def extract_fields(reg_elem, all_registers):
    """Extract bit fields from a register element."""
    fields = {}
    fields_elem = reg_elem.find('fields')
    if fields_elem is None:
        return fields

    # Check derivedFrom for field inheritance
    derived = reg_elem.get('derivedFrom')
    base_fields = {}
    if derived and derived in all_registers:
        base_reg = all_registers[derived]
        base_fields_elem = base_reg.find('fields')
        if base_fields_elem is not None:
            for f in base_fields_elem.findall('field'):
                name_elem = f.find('name')
                if name_elem is not None and name_elem.text:
                    base_fields[name_elem.text] = f

    for field_elem in fields_elem.findall('field'):
        name_elem = field_elem.find('name')
        if name_elem is None or not name_elem.text:
            continue
        name = name_elem.text

        desc_elem = field_elem.find('description')
        desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ''

        # Parse bit position (F-226: 三风格统一走 _field_bit_key)
        bit_key = _field_bit_key(field_elem)
        if bit_key is None:
            continue

        # Access type
        access_elem = field_elem.find('access')
        access = access_elem.text if access_elem is not None and access_elem.text else ''

        field_info = {"name": name}
        if desc:
            field_info["desc"] = desc
        if access and access != 'read-write':
            field_info["access"] = access

        # Enumerated values
        enum = field_elem.find('enumeratedValues')
        if enum is not None:
            values = {}
            for ev in enum.findall('enumeratedValue'):
                v_name = ev.find('name')
                v_value = ev.find('value')
                v_desc = ev.find('description')
                if v_name is not None and v_name.text and v_value is not None and v_value.text:
                    entry = {"value": v_value.text}
                    if v_desc is not None and v_desc.text:
                        entry["desc"] = v_desc.text.strip()
                    values[v_name.text] = entry
            if values:
                field_info["enum"] = values

        fields[bit_key] = field_info

    # Add base fields not overridden by child
    for bname, bfield in base_fields.items():
        already_present = any(
            f.get('name') == bname for f in fields.values()
        )
        if not already_present:
            b_name_elem = bfield.find('name')
            b_desc_elem = bfield.find('description')
            if b_name_elem is not None and b_name_elem.text:
                # F-226 (WB-05 L-3): 复用主路径三风格解析; 旧版只认
                # bitOffset/bitWidth 且缺省 offset=0/width=1 —— bitRange/
                # lsb-msb 风格的基字段被静默写成 "bit 0" (编造位域)。
                b_key = _field_bit_key(bfield)
                if b_key is None:
                    reg_name = reg_elem.findtext('name') or '?'
                    print(f"WARNING: register '{reg_name}' derivedFrom="
                          f"'{derived}': 继承字段 '{b_name_elem.text}' 无位域"
                          "位置信息 (bitRange/bitOffset+bitWidth/lsb+msb 皆缺)"
                          " — 跳过该字段, 不产出默认位 0", file=sys.stderr)
                    continue
                fields[b_key] = {
                    "name": b_name_elem.text,
                    "desc": b_desc_elem.text.strip() if b_desc_elem is not None and b_desc_elem.text else '',
                }

    return fields


def extract_registers(periph_elem, all_periphs=None):
    """Extract all registers from a peripheral element.

    Handles peripheral-level derivedFrom (e.g. USART2 derivedFrom USART1,
    TIM3 derivedFrom TIM2): inherits the base peripheral's <registers>.
    """
    registers = {}
    regs_elem = periph_elem.find('registers')
    if regs_elem is None:
        derived = periph_elem.get('derivedFrom')
        if derived and all_periphs and derived in all_periphs:
            return extract_registers(all_periphs[derived], all_periphs)
        return registers

    # First pass: collect all register elements by name (for derivedFrom resolution)
    all_reg_elems = {}
    for reg_elem in regs_elem.findall('register'):
        name_elem = reg_elem.find('name')
        if name_elem is not None and name_elem.text:
            all_reg_elems[name_elem.text] = reg_elem

    # Second pass: extract each register
    for reg_elem in regs_elem.findall('register'):
        name_elem = reg_elem.find('name')
        if name_elem is None or not name_elem.text:
            continue
        base_name = name_elem.text

        # Handle register arrays (dimElementGroup)
        dims = parse_dim_element_group(reg_elem)
        for dim_suffix, dim_idx in dims:
            if dim_suffix is not None:
                reg_name = base_name.replace('%s', dim_suffix) if '%s' in base_name else base_name + dim_suffix
            else:
                reg_name = base_name

            desc_elem = reg_elem.find('description')
            desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ''

            offset_elem = reg_elem.find('addressOffset')
            if offset_elem is None or not offset_elem.text:
                continue
            offset = offset_elem.text

            # Apply dimIncrement for array registers
            if dim_idx is not None and dim_idx > 0:
                dim_incr = reg_elem.find('dimIncrement')
                if dim_incr is not None and dim_incr.text:
                    offset = f"0x{int(offset, 16) + dim_idx * int(dim_incr.text, 0):04X}"

            size_elem = reg_elem.find('size')
            size = size_elem.text if size_elem is not None and size_elem.text else '32'

            access_elem = reg_elem.find('access')
            access = access_elem.text if access_elem is not None and access_elem.text else ''

            reset_elem = reg_elem.find('resetValue')
            reset = reset_elem.text if reset_elem is not None and reset_elem.text else ''

            reg_info = {"offset": offset}
            if desc:
                reg_info["desc"] = desc
            if size and size != '32':
                reg_info["size"] = size
            if access and access != 'read-write':
                reg_info["access"] = access
            if reset and reset != '0x00000000':
                reg_info["reset"] = reset

            # Extract bit fields
            fields = extract_fields(reg_elem, all_reg_elems)
            if fields:
                reg_info["bits"] = fields

            registers[reg_name] = reg_info

    return registers


# STM32F103C8T6 = medium-density (64KB Flash): SVD 中真实存在的外设
# 31 个可用 / 22 个不可用（high-density/connectivity/大封装独有）
C8_UNAVAILABLE = {
    "ADC3", "DAC", "DMA2", "FSMC",
    "GPIOD", "GPIOE", "GPIOF", "GPIOG",
    "SDIO", "SPI3",
    "TIM5", "TIM6", "TIM7", "TIM8", "TIM9",
    "TIM10", "TIM11", "TIM12", "TIM13", "TIM14",
    "UART4", "UART5",
}


def merge_into_ref(all_data: dict, ref_path: str) -> tuple[int, int]:
    """Merge SVD-extracted peripherals into stm32f103-ref.json.

    Existing FULL peripherals and _relationships/memory_map are kept
    untouched. New peripherals get available_on_c8 annotation.
    Returns (added, total_after).

    F-195 T5 (M-9): 截断式裸写改 wb_common.atomic_write_json (F-020/F-127
    基建, .tmp+os.replace) — dump 中途失败不再损坏 KB 主文件。旧 open('w')
    在 Windows 还附带 '\n'→CRLF 翻译, 与盘上 ref.json 的 LF 形态相悖,
    原子写强制 LF 顺路纠偏 (金口径: 新旧输出 newline 归一后逐字节同,
    见 test_f195_robustness_misc)。_meta 缺键/非对象 → 显式 ValueError,
    不再裸 KeyError 双下标。F-198 T2: peripherals 缺键/非对象同式收口
    (旧裸下标 :273 对缺键即裸 KeyError, 无可行动提示)。"""
    with open(ref_path, 'r', encoding='utf-8') as f:
        ref = json.load(f)

    existing = ref.get("peripherals")
    if not isinstance(existing, dict):
        raise ValueError(
            f"ref 缺 peripherals 段 (或非对象), 拒绝 merge 以防写坏 KB: "
            f"{ref_path} — 请改用带空 peripherals 段的骨架 ref (或先走 "
            f"--init 语义初始化) 后重试")
    added = 0
    for name, data in sorted(all_data.items()):
        if name in existing:
            continue  # 已有 FULL 外设（含手工语义数据）一字不动
        data = dict(data)
        data["available_on_c8"] = name not in C8_UNAVAILABLE
        existing[name] = data
        added += 1

    meta = ref.get("_meta")
    if not isinstance(meta, dict):
        raise ValueError(
            f"ref 缺 _meta 段 (或非对象), 拒绝 merge 以防写坏 KB: {ref_path}")
    meta["peripheral_count"] = len(existing)
    # F-133/c: 版本号/updated 不再硬编码覆写 — ref 的语义版本与"是否跑过一次
    # SVD 同步"无关, 现值 (人工维护的演进版本) 必须保留

    atomic_write_json(ref_path, ref)
    return added, len(existing)


def extract_peripheral(periph_elem, all_periphs=None):
    """Extract a single peripheral from SVD (resolves peripheral-level derivedFrom)."""
    name_elem = periph_elem.find('name')
    if name_elem is None or not name_elem.text:
        return None, None
    name = name_elem.text

    desc_elem = periph_elem.find('description')
    desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ''

    base_elem = periph_elem.find('baseAddress')
    base = base_elem.text if base_elem is not None and base_elem.text else '0x00000000'

    group_elem = periph_elem.find('groupName')
    group = group_elem.text if group_elem is not None and group_elem.text else ''

    # Determine bus from group name (heuristic)
    bus_map = {
        'APB1': 'APB1', 'APB2': 'APB2', 'AHB': 'AHB',
        'ADC': 'APB2', 'TIM1': 'APB2', 'TIM8': 'APB2',
        'USART1': 'APB2', 'SPI1': 'APB2', 'GPIO': 'APB2',
        'AFIO': 'APB2', 'EXTI': 'APB2',
        'TIM': 'APB1', 'USART': 'APB1', 'SPI': 'APB1',
        'I2C': 'APB1', 'IWDG': 'APB1', 'WWDG': 'APB1',
        'RTC': 'APB1', 'BKP': 'APB1', 'PWR': 'APB1',
        'CAN': 'APB1', 'USB': 'APB1', 'DAC': 'APB1',
        'DMA': 'AHB', 'CRC': 'AHB', 'FLASH': 'AHB',
        'RCC': 'AHB', 'SDIO': 'AHB', 'FSMC': 'AHB',
    }
    bus = '?'
    for key, b in bus_map.items():
        if key in name or (group and key in group):
            bus = b
            break

    registers = extract_registers(periph_elem, all_periphs)

    # Build interrupt info
    interrupts = []
    int_elems = periph_elem.findall('interrupt')
    for ie in int_elems:
        int_name = ie.find('name')
        int_value = ie.find('value')
        if int_name is not None and int_name.text:
            irq = {"name": int_name.text}
            if int_value is not None and int_value.text:
                irq["value"] = int(int_value.text, 0)
            desc_e = ie.find('description')
            if desc_e is not None and desc_e.text:
                irq["desc"] = desc_e.text.strip()
            interrupts.append(irq)

    data = {
        "base": base,
        "bus": bus,
        "desc": desc,
        "registers": registers,
    }
    if interrupts:
        data["interrupts"] = interrupts

    return name, data


def extract_all(peripherals_elem):
    """Extract all peripherals from SVD (two-pass for derivedFrom resolution)."""
    elems = peripherals_elem.findall('peripheral')
    name_map = {}
    for pe in elems:
        n = pe.find('name')
        if n is not None and n.text:
            name_map[n.text] = pe
    result = {}
    for pe in elems:
        name, data = extract_peripheral(pe, name_map)
        if name and data:
            result[name] = data
    return result


def extract_single(svd_path, target_periph):
    """Extract a single peripheral (streaming parse for large files).

    F-195 T4 (M-8): 流式路径补 peripheral 级 derivedFrom — 复用与
    extract_all 同源的 extract_peripheral 解析路径 (:173 已有能力,
    喂名表即可)。旧实现不传名表, --periph 派生外设出空寄存器表且与
    --all 劈叉、零告警。iterparse 单遍里基外设可能在 target 之前或
    之后, 故带 derivedFrom 的 target 不提前 clear (名表收齐后再统一
    clear); 无 derivedFrom 维持旧流式早退语义。基外设不在名表 (SVD
    缺定义) 时响亮告警 stderr, 不再静默回空表。"""
    name_map = {}
    target_elem = None
    for event, elem in ET.iterparse(svd_path, events=('end',)):
        if elem.tag != 'peripheral':
            continue
        name_elem = elem.find('name')
        if name_elem is None or not name_elem.text:
            continue
        name_map[name_elem.text] = elem
        if target_elem is None and \
                name_elem.text.upper() == target_periph.upper():
            target_elem = elem
            if elem.get('derivedFrom') is None:
                break   # 无 derivedFrom: 无需名表, 维持旧流式早退语义
    if target_elem is None:
        return None, None
    derived = target_elem.get('derivedFrom')
    if derived is not None and derived not in name_map:
        print(f"WARNING: --periph {target_periph}: derivedFrom='{derived}' "
              "在 SVD 中无此基外设 — 寄存器表将为空 (流式上下文无法解析, "
              "请核对 SVD 或改走 --all)", file=sys.stderr)
    name, data = extract_peripheral(target_elem, name_map)
    for e in name_map.values():
        e.clear()
    return name, data


def list_peripherals(svd_path):
    """List all peripheral names in the SVD file."""
    names = []
    for event, elem in ET.iterparse(svd_path, events=('end',)):
        if elem.tag == 'peripheral':
            name_elem = elem.find('name')
            if name_elem is not None and name_elem.text:
                desc_elem = elem.find('description')
                desc = desc_elem.text.strip()[:80] if desc_elem is not None and desc_elem.text else ''
                base_elem = elem.find('baseAddress')
                base = base_elem.text if base_elem is not None and base_elem.text else '?'
                names.append({"name": name_elem.text, "base": base, "desc": desc})
            elem.clear()
    return names


def main():
    force_utf8_streams()  # F-268: argparse 之前切 UTF-8 (Windows 控制台 --help 乱码)
    parser = argparse.ArgumentParser(
        description="CMSIS SVD XML → JSON deterministic register extraction",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python svd_to_json.py --svd STM32F103xx.svd --list
  python svd_to_json.py --svd STM32F103xx.svd --periph I2C1
  python svd_to_json.py --svd STM32F103xx.svd --periph I2C1 --json
  python svd_to_json.py --svd STM32F103xx.svd --all --out knowledge/peripherals/
SVD sources:
  Keil Pack: <keil-pack-root>/ARM/Pack/Keil/STM32F1xx_DFP/*/CMSIS/SVD/STM32F103xx.svd
  ST GitHub: https://github.com/STMicroelectronics/cmsis-device-f1
        """
    )
    parser.add_argument("--svd", required=True, help="Path to CMSIS SVD XML file")
    parser.add_argument("--periph", default=None, help="Extract single peripheral by name")
    parser.add_argument("--all", action="store_true", help="Extract all peripherals")
    parser.add_argument("--list", action="store_true", help="List all peripherals in the SVD")
    parser.add_argument("--out", default=None, help="Output directory for --all (one JSON per peripheral)")
    parser.add_argument("--merge", default=None,
                        help="Merge extracted peripherals into existing ref.json (with --all)")
    parser.add_argument("--json", action="store_true", help="JSON output (otherwise human-readable)")
    args = parser.parse_args()

    if not os.path.exists(args.svd):
        print(f"Error: SVD file not found: {args.svd}", file=sys.stderr)
        print("SVD files are typically found in:", file=sys.stderr)
        print("  Keil Pack: <keil-pack-root>/ARM/Pack/Keil/STM32F1xx_DFP/*/CMSIS/SVD/", file=sys.stderr)
        print("  CubeMX:    ~/STM32Cube/db/mcu/", file=sys.stderr)
        print("  ST GitHub: https://github.com/STMicroelectronics/cmsis-device-f1", file=sys.stderr)
        sys.exit(1)

    # --list: quick scan
    if args.list:
        periphs = list_peripherals(args.svd)
        print(f"\nPeripherals in {args.svd}:")
        print(f"{'Name':<20} {'Base':<12} Description")
        print("-" * 72)
        for p in sorted(periphs, key=lambda x: x['name']):
            print(f"{p['name']:<20} {p['base']:<12} {p['desc']}")
        print(f"\nTotal: {len(periphs)} peripherals")
        return

    # --periph: single extraction (memory efficient)
    if args.periph:
        name, data = extract_single(args.svd, args.periph)
        if name is None:
            print(f"Error: Peripheral '{args.periph}' not found in SVD", file=sys.stderr)
            sys.exit(1)

        if args.json:
            print(json.dumps({name: data}, ensure_ascii=False, indent=2))
        else:
            print(f"\n=== {name} ===\n")
            print(f"Base: {data['base']}  Bus: {data['bus']}")
            print(f"Description: {data['desc']}")
            if 'interrupts' in data:
                print(f"Interrupts: {json.dumps(data['interrupts'], ensure_ascii=False)}")
            print(f"\nRegisters ({len(data['registers'])}):")
            for rname, rdata in sorted(data['registers'].items()):
                fields = rdata.get('bits', {})
                n_fields = len(fields)
                desc = rdata.get('desc', '')
                print(f"  {rname:<20} @ {rdata['offset']:<6}  {desc[:60]}")
                if n_fields:
                    for bit_pos, finfo in sorted(fields.items()):
                        fname = finfo.get('name', '?')
                        fdesc = finfo.get('desc', '')[:50]
                        enum_note = ''
                        if 'enum' in finfo:
                            vals = list(finfo['enum'].keys())
                            enum_note = f"  enum: {', '.join(vals[:5])}"
                        print(f"    bit {bit_pos}: {fname} — {fdesc}{enum_note}")
            print()
        return

    # --all: full extraction
    if args.all:
        tree = ET.parse(args.svd)
        root = tree.getroot()
        peripherals_elem = root.find('peripherals')
        if peripherals_elem is None:
            print("Error: No <peripherals> element found in SVD", file=sys.stderr)
            sys.exit(1)

        all_data = extract_all(peripherals_elem)

        if args.merge:
            added, total = merge_into_ref(all_data, args.merge)
            print(f"Merged {added} new peripherals into {args.merge} "
                  f"(total peripherals: {total})")
            return

        if args.out:
            os.makedirs(args.out, exist_ok=True)
            for name, data in all_data.items():
                out_path = os.path.join(args.out, f"{name.lower()}.json")
                with open(out_path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"Extracted {len(all_data)} peripherals to {args.out}")
        else:
            print(json.dumps(all_data, ensure_ascii=False, indent=2))
        return

    parser.print_help()


if __name__ == "__main__":
    main()
