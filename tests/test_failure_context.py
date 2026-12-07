r"""F-245: 尾部模块（wb_runtime / failure_context / evidence_export / audit）补测。

## 覆盖对象

- `wb_runtime`：`save_local_config` 的损坏拒绝与新建、`normalize_path_with_base`；
- `failure_context`：timing_fail / physical_gate_failed / XPASS / missing 四种
  agent_hint；
- `evidence_export`：`render_release_summary` 的非列表字段坏型注记；
- `phase_minus_one`：`check_kb_coverage` 的 PARTIAL 分支、`load_issues` 缺失；
- `release_audit`：`main` 的 --tag/--all 文本与 JSON 出口。
"""


import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import failure_context  # noqa: E402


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

class FailureContextTests(unittest.TestCase):
    def _ctx(self, status, steps=None):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ws:
            os.makedirs(os.path.join(ws, ".workbench"))
            result = {"status": status, "steps": steps or {}}
            failure_context._save_failure_context(result, 1, "cap", workspace=ws)
            path = os.path.join(ws, ".workbench", "build", "last_failure.json")
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)

    def test_timing_fail_hint(self):
        ctx = self._ctx("timing_fail")
        self.assertIn("clock tree", ctx["agent_hint"])

    def test_physical_gate_failed_hint(self):
        ctx = self._ctx("physical_gate_failed")
        self.assertIn("fails closed", ctx["agent_hint"])

    def test_xpass_hint(self):
        ctx = self._ctx("fail", {"verify": {"xpass_ids": ["A"]}})
        self.assertIn("XPASS", ctx["agent_hint"])

    def test_missing_hint(self):
        ctx = self._ctx("fail", {"verify": {"missing": ["B"]}})
        self.assertIn("expected patterns missing", ctx["agent_hint"])


if __name__ == "__main__":
    unittest.main()
