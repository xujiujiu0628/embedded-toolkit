"""release_audit 回归 (M-3, 2026-08-30 代管 Day 3).

发布记录与 annotated tag 是本地 git 操作, 无签名 — 本工具补"事后复核"。
测试用真实 git 临时仓构造 各类篡改/缺失 场景, 全程不触硬件。
"""


import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import io
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import release_audit  # noqa: E402

GIT_ID = ["-c", "user.email=t@t", "-c", "user.name=t"]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ReleaseAuditTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.ws, ".workbench", "releases"))
        os.makedirs(os.path.join(self.ws, "build"))

        def git(*a):
            subprocess.run(["git"] + GIT_ID + list(a), cwd=self.ws,
                           capture_output=True, timeout=30, check=True)
        git("init", "-q")
        git("config", "user.name", "t")
        git("config", "user.email", "t@t")
        with open(os.path.join(self.ws, "f.txt"), "w") as f:
            f.write("x")
        # R7 契约文件: 发布时工作树 clean → 契约内容 == git_head 处内容
        self.exp_data = '{"expectations": [{"id": "FR-A", "desc": "boot", "texts": ["OK"]}]}'.encode()
        self.cfg_data = b'{"builder": "gcc"}'
        with open(os.path.join(self.ws, ".workbench", "expectations.json"), "wb") as f:
            f.write(self.exp_data)
        with open(os.path.join(self.ws, ".workbench", "config.json"), "wb") as f:
            f.write(self.cfg_data)
        git("add", "-A")
        git("commit", "-qm", "init")
        self.git = git
        _, head, _ = release_audit._git(["rev-parse", "HEAD"], self.ws)
        self.head = head
        self.hex_rel = "build/adc.hex"
        self.hex_data = b":020000040800F2\n"
        with open(os.path.join(self.ws, self.hex_rel), "wb") as f:
            f.write(self.hex_data)

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def _record(self, tag="v1.1.0", results=None, waived=None, git_head=None,
                contracts=None, evidence="hardware_validated"):
        return {
            "tag": tag, "git_head": git_head if git_head is not None else self.head,
            "branch": "master", "timestamp": "2026-08-30T12:00:00+08:00",
            "build_mode": "clean_rebuild",
            "artifacts": {"hex": {"path": self.hex_rel, "sha256": _sha(self.hex_data)}},
            "results": results if results is not None else [{"id": "FR-A", "status": "pass"}],
            "xfail_waived": waived if waived is not None else [],
            "evidence": evidence,   # F-128; 测试传 None 模拟 R8 之前的旧记录
            "tools": {"toolkit": "0.1", "python": "3.x", "gcc": "gnu-13"},
            "contracts": contracts if contracts is not None else {
                "expectations_sha256": _sha(self.exp_data),
                "config_sha256": _sha(self.cfg_data),
            },
        }

    def _write(self, record, tag="v1.1.0", commit_record=True, make_tag=True):
        rel = os.path.join(".workbench", "releases", f"{tag}.json")
        with open(os.path.join(self.ws, rel), "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        if make_tag:
            self.git("tag", "-a", tag, "-m", "release")
        if commit_record:
            self.git("add", rel)
            self.git("commit", "-qm", "release record")
        return rel

    def test_valid_record_clean(self):
        rel = self._write(self._record())
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "clean", out["checks"])
        self.assertEqual([c["id"] for c in out["checks"]],
                         ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"])

    def test_old_record_without_contracts_warns(self):
        # F-018: R7 之前的旧记录 (如 adc-oled v1.1.0) 缺绑定 → 警告不阻断
        rec = self._record()
        del rec["contracts"]
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "warned")
        r7 = [c for c in out["checks"] if c["id"] == "R7"][0]
        self.assertEqual(r7["status"], "warn")

    def test_tampered_contract_hash_fails(self):
        # F-018 核心场景: 记录声称按 A 清单判绿, tag 处实际是 B 清单 → 现形
        rec = self._record(contracts={
            "expectations_sha256": "0" * 64,
            "config_sha256": _sha(self.cfg_data)})
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed")
        r7 = [c for c in out["checks"] if c["id"] == "R7"][0]
        self.assertEqual(r7["status"], "fail")
        self.assertIn("expectations", r7["detail"])

    def test_moved_record_contract_mismatch_fails(self):
        # 把别的 HEAD 产出的记录搬到新 tag 下 (git_head 一致但契约内容不同) → fail
        self.git("commit", "-qm", "touch", "--allow-empty")
        rec = self._record(contracts={
            "expectations_sha256": _sha(b'{"expectations": [{"id": "OTHER"}]}'),
            "config_sha256": _sha(self.cfg_data)})
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        r7 = [c for c in out["checks"] if c["id"] == "R7"][0]
        self.assertEqual(r7["status"], "fail")

    def test_embeddedskills_layout_contract_matched(self):
        # F-024: R7 曾硬编码 .workbench/* 比对路径, .embeddedskills 布局工程
        # (verify.contract_hashes 两布局都认) 恒 warn "不可得" — 盲区须双认
        wb_exp = os.path.join(self.ws, ".workbench", "expectations.json")
        wb_cfg = os.path.join(self.ws, ".workbench", "config.json")
        os.remove(wb_exp)
        os.remove(wb_cfg)
        os.makedirs(os.path.join(self.ws, ".embeddedskills"))
        with open(os.path.join(self.ws, ".embeddedskills", "expectations.json"), "wb") as f:
            f.write(self.exp_data)
        with open(os.path.join(self.ws, ".embeddedskills", "config.json"), "wb") as f:
            f.write(self.cfg_data)
        self.git("add", "-A")
        self.git("commit", "-qm", "embeddedskills layout")
        _, head2, _ = release_audit._git(["rev-parse", "HEAD"], self.ws)
        rec = self._record(git_head=head2)
        rel = self._write(rec)
        r7 = [c for c in release_audit.audit_record(
            self.ws, "v1.1.0", rel)["checks"] if c["id"] == "R7"][0]
        self.assertEqual(r7["status"], "pass", r7["detail"])

    def test_tampered_hex_fails(self):
        rel = self._write(self._record())
        with open(os.path.join(self.ws, self.hex_rel), "wb") as f:
            f.write(b"TAMPERED")
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed")
        r3 = [c for c in out["checks"] if c["id"] == "R3"][0]
        self.assertEqual(r3["status"], "fail")

    def test_head_mismatch_fails(self):
        rel = self._write(self._record(git_head="0" * 40))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        r2 = [c for c in out["checks"] if c["id"] == "R2"][0]
        self.assertEqual(r2["status"], "fail")

    def test_missing_tag_fails(self):
        rel = self._write(self._record(), make_tag=False)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed")

    def test_fail_entry_in_results_fails(self):
        rel = self._write(self._record(results=[
            {"id": "FR-A", "status": "pass"},
            {"id": "FR-B", "status": "fail"}]))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed")

    def test_xpass_entry_fails(self):
        rel = self._write(self._record(results=[
            {"id": "FR-B", "status": "xpass"}], waived=["FR-B"]))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed")

    def test_waiver_mismatch_fails(self):
        rel = self._write(self._record(results=[
            {"id": "FR-B", "status": "xfail"}], waived=[]))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed")

    def test_hex_missing_degrades_to_warning(self):
        rel = self._write(self._record())
        os.remove(os.path.join(self.ws, self.hex_rel))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "warned")  # 字节不在场 ≠ 被篡改
        r3 = [c for c in out["checks"] if c["id"] == "R3"][0]
        self.assertEqual(r3["status"], "warn")

    def test_untracked_record_warns(self):
        rel = self._write(self._record(), commit_record=False)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "warned")
        r6 = [c for c in out["checks"] if c["id"] == "R6"][0]
        self.assertEqual(r6["status"], "warn")

    def test_unparseable_record_fails(self):
        rel = os.path.join(".workbench", "releases", "v9.9.9.json")
        with open(os.path.join(self.ws, rel), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.git("add", rel)
        self.git("commit", "-qm", "corrupt record")
        out = release_audit.audit_record(self.ws, "v9.9.9", rel)
        self.assertEqual(out["verdict"], "failed")
        self.assertEqual(out["checks"][0]["id"], "R1")

    def test_r8_legacy_record_without_evidence_warns(self):
        # F-128: R8 之前的旧版 release.py 产物缺 evidence → 警告不阻断 (同 R7 例)
        rec = self._record()
        del rec["evidence"]
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "warned", out["checks"])
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "warn")

    def test_r8_sim_evidence_without_waiver_fails(self):
        # 工单验收: sim 证据混进发布记录 → 审计拒绝 (防门禁被绕过/记录被篡改)
        rec = self._record(evidence="simulation_validated")
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "failed", out["checks"])
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "fail")
        self.assertIn("simulation_validated", r8["detail"])

    def test_r8_sim_evidence_with_waiver_warns(self):
        # 显式豁免 (--allow-non-hardware-evidence) → 放行但降级警告留痕可见
        rec = self._record(evidence="simulation_validated", )
        rec["evidence_waiver"] = True
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "warned", out["checks"])
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "warn")
        self.assertIn("豁免", r8["detail"])

    def test_r8_waiver_with_real_hardware_contradiction_warns(self):
        # evidence=hardware_validated 却带豁免留痕 → 字段矛盾, 疑似手工编辑
        rec = self._record(evidence="hardware_validated")
        rec["evidence_waiver"] = True
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "warned", out["checks"])
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "warn")
        self.assertIn("矛盾", r8["detail"])

    def test_r8_static_evidence_without_waiver_fails(self):
        # static (仅构建) 同样不得支撑发布 — 四档里只有 hardware_validated
        # 与带留痕的 production_approved 放行
        rel = self._write(self._record(evidence="static"))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "fail")

    def test_r8_production_approved_without_stamp_fails(self):
        # F-146 防伪钉: production_approved 缺批准留痕 = 手工改值, fail
        rel = self._write(self._record(evidence="production_approved"))
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "fail")
        self.assertIn("production_approved_at", r8["detail"])

    def test_r8_production_approved_with_stamp_passes(self):
        rec = self._record(evidence="production_approved")
        rec["production_approved_at"] = "2026-09-12T12:00:00+08:00"
        rel = self._write(rec)
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        self.assertEqual(out["verdict"], "clean", out["checks"])
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "pass")

    def test_approve_backfills_evidence_and_stamp(self):
        # F-146 回填主路径: hardware_validated + 审计过 → approve 成功;
        # evidence 翻转 + 批准留痕 + fidelity 边界追加; 复审 R8 pass
        rec0 = self._record(evidence="hardware_validated")
        rec0["fidelity_boundaries"] = ["真机 capture 输出匹配判定"]
        rec0["signature"] = ""
        rel = self._write(rec0)
        rs = release_audit.approve_record(self.ws, "v1.1.0")
        self.assertTrue(rs["ok"], rs)
        with open(os.path.join(self.ws, rel), encoding="utf-8") as f:
            rec = json.load(f)
        self.assertEqual(rec["evidence"], "production_approved")
        self.assertIn("production_approved_at", rec)
        self.assertTrue(any("批准" in b for b in rec["fidelity_boundaries"]))
        self.assertEqual(rec["signature"], "", "签名占位不得被回填假装已签")
        out = release_audit.audit_record(self.ws, "v1.1.0", rel)
        r8 = [c for c in out["checks"] if c["id"] == "R8"][0]
        self.assertEqual(r8["status"], "pass", r8["detail"])

    def test_approve_rejects_non_hardware_evidence(self):
        # 投产批准只能叠加在真机证据上 — 已豁免入档的仿真/静态记录同样拒绝
        # (带豁免才能过 R8 审计, 从而到达 approve 的证据级校验)
        for i, ev in enumerate(("simulation_validated", "static")):
            tag = f"v1.1.{i}"
            # 每轮记录都要绑定当前 HEAD (上一轮的记录 commit 已推进 HEAD)
            _, head, _ = release_audit._git(["rev-parse", "HEAD"], self.ws)
            rec = self._record(tag=tag, evidence=ev, git_head=head)
            rec["evidence_waiver"] = True
            self._write(rec, tag=tag)
            rs = release_audit.approve_record(self.ws, tag)
            self.assertFalse(rs["ok"], ev)
            self.assertIn("hardware_validated", rs["error"])

    def test_approve_rejects_failed_audit(self):
        # 记录被篡改 (hex 不匹配) → 审计 fail → 拒绝批准
        self._write(self._record())
        with open(os.path.join(self.ws, self.hex_rel), "wb") as f:
            f.write(b"TAMPERED")
        rs = release_audit.approve_record(self.ws, "v1.1.0")
        self.assertFalse(rs["ok"])
        self.assertIn("审计未过", rs["error"])

    def test_approve_is_idempotent(self):
        rec = self._record(evidence="production_approved")
        rec["production_approved_at"] = "2026-09-12T12:00:00+08:00"
        self._write(rec)
        rs = release_audit.approve_record(self.ws, "v1.1.0")
        self.assertTrue(rs["ok"])
        self.assertIn("幂等", rs["note"])

    def test_audit_project_aggregates(self):
        self._write(self._record(), tag="v1.1.0")
        # 第二次发布前 HEAD 已前进 (含 v1.1.0 记录的 commit), 记录 git_head 应为当前 HEAD
        _, self.head, _ = release_audit._git(["rev-parse", "HEAD"], self.ws)
        self._write(self._record(tag="v1.2.0"), tag="v1.2.0")
        out = release_audit.audit_project(self.ws)
        self.assertEqual(out["verdict"], "clean")
        self.assertEqual(len(out["records"]), 2)
        # --all 只在 releases/ 内找; 指定不存在的 tag 报 failed
        out2 = release_audit.audit_project(self.ws, only_tag="v0.0.1")
        self.assertEqual(out2["verdict"], "failed")
        self.assertIn("不存在", out2["error"])


# ── merged from tests/test_f241_release_audit.py ──
# F-241: release_audit 的 approve 回填与 main 路由补测。
# 
# ## 覆盖对象
# 
# `scripts/release_audit.py` 此前 78% 覆盖（2026-11-02 实测）：`approve_record`
# 的四种前置拒绝/幂等/成功回填，以及 `main()` 的互斥参数、缺记录与 JSON 输出
# 未执行（既有用例走子进程，coverage 不追踪）。
# 
# ## 夹具
# 
# 临时 `.workbench/releases/<tag>.json`；`file_lock` / `audit_record` /
# `save_json_file` / `now_iso` 模块引用替换，不碰真实锁与 git。

class _Lock:
    def __enter__(self):
        return self

    def __exit__(self, *_x):
        return False


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["release_audit.py", *argv]
    try:
        with redirect_stdout(out), redirect_stderr(err):
            rc = release_audit.main()
    finally:
        sys.argv = old
    return rc, out.getvalue(), err.getvalue()


class ApproveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = self.tmp.name
        os.makedirs(os.path.join(self.ws, ".workbench", "releases"))
        self.rec = os.path.join(self.ws, ".workbench", "releases", "v1.json")

    def _write(self, payload):
        with open(self.rec, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)

    def _approve(self, audit=None, saved=None):
        with mock.patch.object(release_audit, "file_lock", return_value=_Lock()), \
                mock.patch.object(release_audit, "audit_record",
                                  return_value=audit or {"verdict": "clean", "checks": []}), \
                mock.patch.object(release_audit, "save_json_file",
                                  side_effect=lambda p, d: (saved.append(d) if saved is not None else None)), \
                mock.patch.object(release_audit, "now_iso", return_value="2026-11-02T00:00:00+08:00"):
            return release_audit.approve_record(self.ws, "v1")

    def test_unparseable_record_rejected(self):
        with open(self.rec, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        result = self._approve()
        self.assertFalse(result["ok"])
        self.assertIn("不可解析", result["error"])

    def test_audit_failure_rejected(self):
        self._write({"evidence": "hardware_validated"})
        audit = {"verdict": "failed", "checks": [
            {"id": "R2", "status": "fail", "detail": "hash mismatch"}]}
        result = self._approve(audit=audit)
        self.assertFalse(result["ok"])
        self.assertIn("R2", result["error"])

    def test_already_approved_is_idempotent(self):
        self._write({"evidence": release_audit.EVIDENCE_APPROVED,
                     "production_approved_at": "t"})
        result = self._approve()
        self.assertTrue(result["ok"])
        self.assertIn("幂等", result["note"])

    def test_non_hardware_evidence_rejected(self):
        self._write({"evidence": "simulation_validated"})
        result = self._approve()
        self.assertFalse(result["ok"])
        self.assertIn("hardware_validated", result["error"])

    def test_success_rewrites_record_with_trace(self):
        self._write({"evidence": "hardware_validated", "fidelity_boundaries": []})
        saved = []
        result = self._approve(saved=saved)
        self.assertTrue(result["ok"])
        self.assertEqual(result["evidence"], release_audit.EVIDENCE_APPROVED)
        self.assertEqual(saved[0]["evidence"], release_audit.EVIDENCE_APPROVED)
        self.assertEqual(saved[0]["production_approved_at"], "2026-11-02T00:00:00+08:00")
        self.assertTrue(any("production_approved" in b
                            for b in saved[0]["fidelity_boundaries"]))


class MainRouteTests(unittest.TestCase):
    def test_missing_project_returns_two(self):
        with mock.patch.object(release_audit, "find_project_root", return_value=None):
            rc, _, err = _run([])
        self.assertEqual(rc, 2)
        self.assertIn("未找到工程根", err)

    def test_approve_conflicts_with_tag(self):
        with tempfile.TemporaryDirectory() as ws:
            rc, _, err = _run(["--project", ws, "--approve", "v1", "--tag", "v1"])
        self.assertEqual(rc, 2)
        self.assertIn("互斥", err)

    def test_neither_tag_nor_all_returns_two(self):
        with tempfile.TemporaryDirectory() as ws:
            rc, _, err = _run(["--project", ws])
        self.assertEqual(rc, 2)
        self.assertIn("需 --tag", err)

    def test_approve_failure_exit_one(self):
        with tempfile.TemporaryDirectory() as ws:
            with mock.patch.object(release_audit, "approve_record",
                                   return_value={"ok": False, "error": "nope"}):
                rc, _, err = _run(["--project", ws, "--approve", "v1"])
        self.assertEqual(rc, 1)
        self.assertIn("nope", err)

    def test_approve_success_json(self):
        with tempfile.TemporaryDirectory() as ws:
            with mock.patch.object(release_audit, "approve_record",
                                   return_value={"ok": True, "tag": "v1",
                                                 "evidence": "production_approved"}):
                rc, out, _ = _run(["--project", ws, "--approve", "v1", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["tag"], "v1")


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

class ReleaseAuditMainTests(unittest.TestCase):
    def _run(self, argv, audit_result):
        out, err = io.StringIO(), io.StringIO()
        old = sys.argv
        sys.argv = ["release_audit.py", *argv]
        try:
            with mock.patch.object(release_audit, "audit_project",
                                   return_value=audit_result), \
                    redirect_stdout(out), redirect_stderr(err):
                rc = release_audit.main()
        finally:
            sys.argv = old
        return rc, out.getvalue(), err.getvalue()

    def test_text_clean(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ws:
            rc, out, _ = self._run(
                ["--project", ws, "--tag", "v1"],
                {"project": ws, "verdict": "clean", "records": [
                    {"verdict": "clean", "tag": "v1", "checks": []}]})
        self.assertEqual(rc, 0)
        self.assertIn("[clean] v1", out)

    def test_json_failed_exit_one(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ws:
            rc, out, _ = self._run(
                ["--project", ws, "--all", "--json"],
                {"project": ws, "verdict": "failed", "records": []})
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["verdict"], "failed")


if __name__ == "__main__":
    unittest.main()
