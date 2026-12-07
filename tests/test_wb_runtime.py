r"""F-245: 尾部模块（wb_runtime / failure_context / evidence_export / audit）补测。

## 覆盖对象

- `wb_runtime`：`save_local_config` 的损坏拒绝与新建、`normalize_path_with_base`；
- `failure_context`：timing_fail / physical_gate_failed / XPASS / missing 四种
  agent_hint；
- `evidence_export`：`render_release_summary` 的非列表字段坏型注记；
- `phase_minus_one`：`check_kb_coverage` 的 PARTIAL 分支、`load_issues` 缺失；
- `release_audit`：`main` 的 --tag/--all 文本与 JSON 出口。
"""


import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import wb_runtime  # noqa: E402


# ── merged from tests/test_f245_tail.py ──
# F-245: 尾部模块（wb_runtime / failure_context / evidence_export / audit）补测。
# 
# ## 覆盖对象
# 
# - `wb_runtime`：`save_local_config` 的损坏拒绝与新建、`normalize_path_with_base`；
# - `failure_context`：timing_fail / physical_gate_failed / XPASS / missing 四种
#   agent_hint；
# - `evidence_export`：`render_release_summary` 的非列表字段坏型注记；
# - `phase_minus_one`：`check_kb_coverage` 的 PARTIAL 分支、`load_issues` 缺失；
# - `release_audit`：`main` 的 --tag/--all 文本与 JSON 出口。

class WbRuntimeTests(unittest.TestCase):
    def test_save_local_config_refuses_corrupt(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "wb.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{broken")
            err = io.StringIO()
            with mock.patch.object(wb_runtime, "default_config_path",
                                   return_value=__import__("pathlib").Path(path)), \
                    redirect_stderr(err):
                result = wb_runtime.save_local_config({"a": 1})
        self.assertIsNone(result)
        self.assertIn("拒绝写回", err.getvalue())

    def test_save_local_config_creates_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = os.path.join(tmp, "wb.json")
            with mock.patch.object(wb_runtime, "default_config_path",
                                   return_value=__import__("pathlib").Path(path)):
                result = wb_runtime.save_local_config({"a": 1})
            self.assertEqual(result, __import__("pathlib").Path(path))
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), {"a": 1})

    def test_normalize_path_with_base(self):
        self.assertEqual(wb_runtime.normalize_path_with_base("", None), "")
        base = tempfile.gettempdir()
        got = wb_runtime.normalize_path_with_base("rel.txt", base)
        self.assertTrue(os.path.isabs(got))
        self.assertIn("rel.txt", got)


if __name__ == "__main__":
    unittest.main()
