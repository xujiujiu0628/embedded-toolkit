r"""H-3 回归: `patterns` 非法正则 + `record` 并存时不得抛未捕获异常。

`item_rule_errors` 先在 E5 分支把非法正则登记为结构化错误，随后 `record`
校验又直接 `re.compile(pats[0])` 取命名组，非法时抛 `re.PatternError`，
`expectations_lint` 随之崩出 traceback。修法：record 分支编译失败时跳过命名
组比对（E5 已经登记过），保持"结构化错误而非异常"的契约。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import expectations  # noqa: E402
import expectations_lint  # noqa: E402


BAD_ITEM = {"id": "X", "desc": "d", "patterns": ["["], "record": ["a"]}


class InvalidRegexWithRecordTests(unittest.TestCase):
    def test_item_rule_errors_does_not_raise_and_keeps_e5(self):
        errs = expectations.item_rule_errors(BAD_ITEM)
        codes = [c for c, _ in errs]
        self.assertIn("E5", codes)
        # E12(record 引用未定义组) 不应误报: pats[0] 非法时无法取 groupindex,
        # 该检查跳过, 只留 E5。
        self.assertNotIn("E12", codes)

    def test_lint_expectations_returns_structured_error_not_exception(self):
        errors, _ = expectations_lint.lint_expectations([BAD_ITEM])
        joined = "\n".join(errors)
        self.assertIn("E5", joined)
        self.assertNotIn("E12", joined)

    def test_valid_named_group_record_still_checks(self):
        # 合法正则但 record 引用了不存在的命名组 → 仍应报 E12。
        item = {"id": "Y", "desc": "d",
                "patterns": [r"(?P<v>\d+)"], "record": ["missing"]}
        codes = [c for c, _ in expectations.item_rule_errors(item)]
        self.assertIn("E12", codes)


if __name__ == "__main__":
    unittest.main()
