import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))

import release  # noqa: E402

GIT_ID = ["-c", "user.email=t@t", "-c", "user.name=t"]


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp()

        def git(*a):
            subprocess.run(["git"] + GIT_ID + list(a), cwd=self.ws,
                           capture_output=True, timeout=30, check=True)
        git("init", "-q")
        # annotated tag 需要 tagger 身份; 本机无全局身份, 显式配 repo 级
        git("config", "user.name", "t")
        git("config", "user.email", "t@t")
        with open(os.path.join(self.ws, "f.txt"), "w") as f:
            f.write("x")
        git("add", "-A")
        git("commit", "-qm", "init")
        self.git = git

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_g0_dirty_tree_fails(self):
        with open(os.path.join(self.ws, "f.txt"), "w") as f:
            f.write("y")
        errs = release.g0_checks(self.ws, "v9.9.9")
        self.assertTrue(any("不干净" in e for e in errs))

    def test_g0_existing_tag_fails(self):
        self.git("tag", "v1.0.0")
        errs = release.g0_checks(self.ws, "v1.0.0")
        self.assertTrue(any("已存在" in e for e in errs))

    def test_g0_same_head_record_rejected(self):
        # 审计 L5: 同 HEAD 既有记录的拒绝键此前无测试
        _, head, _ = release._git(["rev-parse", "HEAD"], self.ws)
        rec_dir = os.path.join(self.ws, ".workbench", "releases")
        os.makedirs(rec_dir, exist_ok=True)
        with open(os.path.join(rec_dir, "v2.0.0.json"), "w") as f:
            json.dump({"tag": "v2.0.0", "git_head": head}, f)
        errs = release.g0_checks(self.ws, "v2.0.0")
        self.assertTrue(any("同 HEAD" in e for e in errs))

    def test_finalize_rolls_back_on_tag_failure(self):
        # 审计 L5: spec §10 点名的 tag 创建失败回滚路径
        _, head, _ = release._git(["rev-parse", "HEAD"], self.ws)
        rec = {"tag": "v1.0.0", "git_head": head, "branch": "master"}
        real_run = release.subprocess.run

        def fake_run(cmd, *a, **k):
            if cmd[:3] == ["git", "tag", "-a"]:
                return subprocess.CompletedProcess(cmd, 128, "", "mock tag failure")
            return real_run(cmd, *a, **k)

        with mock.patch.object(release.subprocess, "run", side_effect=fake_run):
            self.assertFalse(release.finalize(self.ws, "v1.0.0", rec))
        self.assertFalse(os.path.exists(os.path.join(
            self.ws, ".workbench", "releases", "v1.0.0.json")))

    @mock.patch.object(release, "swd_probe", return_value=(True, "ok"))
    @mock.patch.object(release, "gate1")
    def test_g2_blocks_unflipped_xfail(self, m_gate1, _probe):
        m_gate1.return_value = {
            "status": "ok",
            "evidence": "hardware_validated",   # F-128: 证据门与 xfail 门独立
            "steps": {"verify": {"results": [
                {"id": "FR-A", "status": "pass"},
                {"id": "FR-B", "status": "xfail"},
            ]}},
        }
        ok, msg, _ = release.run_gates(self.ws, "v1.0.0", allow_xfail=False,
                                       timeout=10, openocd_exe="openocd")
        self.assertFalse(ok)
        self.assertIn("FR-B", msg)

    @mock.patch.object(release, "swd_probe", return_value=(True, "ok"))
    @mock.patch.object(release, "gate1")
    def test_g2_allow_xfail_waives(self, m_gate1, _probe):
        m_gate1.return_value = {
            "status": "ok",
            "evidence": "hardware_validated",
            "steps": {"verify": {"results": [{"id": "FR-B", "status": "xfail"}]}},
        }
        ok, _, ctx = release.run_gates(self.ws, "v1.0.0", allow_xfail=True,
                                       timeout=10, openocd_exe="openocd")
        self.assertTrue(ok)
        self.assertEqual(ctx["waived"], ["FR-B"])
        self.assertEqual(ctx["evidence"], "hardware_validated")
        self.assertFalse(ctx["evidence_waiver"])

    @mock.patch.object(release, "swd_probe", return_value=(True, "ok"))
    @mock.patch.object(release, "gate1")
    def test_g2_blocks_sim_evidence(self, m_gate1, _probe):
        # F-128 (工单二 A-1): 仿真证据永不升级为发布证据
        m_gate1.return_value = {
            "status": "ok", "evidence": "simulation_validated",
            "steps": {"verify": {"results": [{"id": "FR-A", "status": "pass"}]}},
        }
        ok, msg, _ = release.run_gates(self.ws, "v1.0.0", allow_xfail=False,
                                       timeout=10, openocd_exe="openocd")
        self.assertFalse(ok)
        self.assertIn("simulation_validated", msg)
        self.assertIn("hardware_validated", msg)

    @mock.patch.object(release, "swd_probe", return_value=(True, "ok"))
    @mock.patch.object(release, "gate1")
    def test_g2_blocks_missing_evidence_as_static(self, m_gate1, _probe):
        # 旧版 verify 无 evidence 键 → 按 static 拦 (升 toolkit 后重发)
        m_gate1.return_value = {
            "status": "ok",
            "steps": {"verify": {"results": [{"id": "FR-A", "status": "pass"}]}},
        }
        ok, msg, _ = release.run_gates(self.ws, "v1.0.0", allow_xfail=False,
                                       timeout=10, openocd_exe="openocd")
        self.assertFalse(ok)
        self.assertIn("static", msg)

    @mock.patch.object(release, "swd_probe", return_value=(True, "ok"))
    @mock.patch.object(release, "gate1")
    def test_g2_non_hw_evidence_requires_explicit_flag(self, m_gate1, _probe):
        # 新旗标显式豁免: 放行但 evidence_waiver 留痕 (审计 R8 可见)
        m_gate1.return_value = {
            "status": "ok", "evidence": "simulation_validated",
            "steps": {"verify": {"results": [{"id": "FR-A", "status": "pass"}]}},
        }
        ok, _, ctx = release.run_gates(
            self.ws, "v1.0.0", allow_xfail=False, timeout=10,
            openocd_exe="openocd", allow_non_hw_evidence=True)
        self.assertTrue(ok)
        self.assertEqual(ctx["evidence"], "simulation_validated")
        self.assertTrue(ctx["evidence_waiver"])

    @mock.patch.object(release, "swd_probe", return_value=(True, "ok"))
    @mock.patch.object(release, "gate1")
    def test_g2_real_hw_evidence_passes(self, m_gate1, _probe):
        m_gate1.return_value = {
            "status": "ok", "evidence": "hardware_validated",
            "steps": {"verify": {"results": [{"id": "FR-A", "status": "pass"}]}},
        }
        ok, _, ctx = release.run_gates(self.ws, "v1.0.0", allow_xfail=False,
                                       timeout=10, openocd_exe="openocd")
        self.assertTrue(ok)
        self.assertEqual(ctx["evidence"], "hardware_validated")
        self.assertFalse(ctx["evidence_waiver"])

    def test_gate1_passes_f046_origin_flags(self):
        # F-046 触发链补完: G1 重跑 verify 时必须传 task-origin=schedule
        # + --require-schedule-origin, 防止有人绕过发布门禁走 manual 通道
        # 或改回 --task-origin=manual 破防 schedule 通道承诺
        import release
        with mock.patch.object(release.subprocess, "run") as m_run:
            m_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout='{"status":"ok"}', stderr="")
            release.gate1(self.ws, timeout=10)
        # gate1 走 subprocess.run 的第一次调用就是 verify 调用
        self.assertTrue(m_run.called, "gate1 应至少调用一次 subprocess.run")
        cmd = m_run.call_args[0][0]
        # 必须包含 F-046 的两个旗标, 且值必须是 schedule
        self.assertIn("--task-origin", cmd, "F-046: 缺 --task-origin 旗标")
        i = cmd.index("--task-origin")
        self.assertEqual(cmd[i + 1], "schedule",
                         f"F-046: task-origin 必须是 schedule, 实际 {cmd[i+1]!r}")
        self.assertIn("--require-schedule-origin", cmd,
                      "F-046: 缺 --require-schedule-origin 硬卡旗标")

    def test_finalize_success_tags_and_keeps_record(self):
        _, head, _ = release._git(["rev-parse", "HEAD"], self.ws)
        rec = {"tag": "v1.0.0", "git_head": head, "branch": "master"}
        self.assertTrue(release.finalize(self.ws, "v1.0.0", rec))
        _, out, _ = release._git(["tag", "-l", "v1.0.0"], self.ws)
        self.assertEqual(out, "v1.0.0")
        self.assertTrue(os.path.exists(os.path.join(
            self.ws, ".workbench", "releases", "v1.0.0.json")))

    def test_finalize_rolls_back_on_head_change(self):
        rec = {"tag": "v1.0.0", "git_head": "deadbeef", "branch": "master"}
        self.assertFalse(release.finalize(self.ws, "v1.0.0", rec))
        self.assertFalse(os.path.exists(os.path.join(
            self.ws, ".workbench", "releases", "v1.0.0.json")))

    def test_build_record_carries_contract_hashes(self):
        # F-018: 判绿锚点 — G1 verify 的 contract_hashes 必须抄进发布记录
        _, head, _ = release._git(["rev-parse", "HEAD"], self.ws)
        rec = release.build_record(
            self.ws, "v2.0.0", [{"id": "A", "status": "pass"}], [],
            contracts={"expectations_sha256": "ab" * 32,
                       "config_sha256": "cd" * 32})
        self.assertEqual(rec["git_head"], head)
        self.assertEqual(rec["build_mode"], "clean_rebuild")
        self.assertEqual(rec["contracts"], {"expectations_sha256": "ab" * 32,
                                            "config_sha256": "cd" * 32})

    def test_build_record_without_contracts_stays_empty(self):
        # 旧版 verify 无 contract_hashes 键 → 空字典, R7 走警告路径
        rec = release.build_record(self.ws, "v2.0.0", [], [])
        self.assertEqual(rec["contracts"], {})

    def test_build_record_carries_evidence(self):
        # F-128: G1 verify 的 evidence 透传进发布记录; 无豁免时不留痕
        rec = release.build_record(
            self.ws, "v2.0.0", [{"id": "A", "status": "pass"}], [],
            evidence="hardware_validated")
        self.assertEqual(rec["evidence"], "hardware_validated")
        self.assertNotIn("evidence_waiver", rec)

    def test_build_record_evidence_waiver_leaves_trace(self):
        # 豁免留痕: evidence_waiver=True 仅在显式旗标下出现, R8 据此降级警告
        rec = release.build_record(
            self.ws, "v2.0.0", [{"id": "A", "status": "pass"}], [],
            evidence="simulation_validated", evidence_waiver=True)
        self.assertEqual(rec["evidence"], "simulation_validated")
        self.assertTrue(rec["evidence_waiver"])

    def test_build_record_default_evidence_static(self):
        # 缺省 (旧调用方) 落 static — 与 R8 的"宁低勿高"口径一致
        rec = release.build_record(self.ws, "v2.0.0", [], [])
        self.assertEqual(rec["evidence"], "static")

    def test_build_record_carries_fidelity_contract(self):
        # F-146: 发布记录自带 fidelity 契约 — 边界声明按证据等级落档,
        # limitations 缺省不虚报 (空列表), signature 留空占位
        rec = release.build_record(self.ws, "v2.0.0", [], [],
                                   evidence="hardware_validated")
        self.assertEqual(
            rec["fidelity_boundaries"],
            ["真机 capture 输出匹配判定; 不构成产品级/认证级/长期可靠性声明"])
        self.assertEqual(rec["limitations"], [])
        self.assertEqual(rec["signature"], "")

    def test_build_record_fidelity_sim_boundary_and_custom(self):
        # 仿真证据的边界声明必须写明"不升级为硬件等价"; 显式传入胜出
        rec = release.build_record(self.ws, "v2.0.0", [], [],
                                   evidence="simulation_validated")
        self.assertIn("不升级为硬件等价声明", rec["fidelity_boundaries"][0])
        rec2 = release.build_record(self.ws, "v2.0.0", [], [],
                                    fidelity_boundaries=["自定义边界"],
                                    limitations=["单板单次采样"])
        self.assertEqual(rec2["fidelity_boundaries"], ["自定义边界"])
        self.assertEqual(rec2["limitations"], ["单板单次采样"])

    # ── F-190/P-1 (WB-20260926-03 T3): main() 对 machine.json
    #    openocd_exe 键的读取面双向钉 ──
    # 病灶: main() 无条件 load_machine()["openocd_exe"] — 纯 ESP 机器缺键
    # 裸 KeyError (G0.5 已入后端闸但键读取未分流, 01 报告 §八-1)。
    # 修法: ESP 模式不读该键; STM32 模式缺键 → 友好 ERROR (点名键名) +
    # exit 1。不真发布、不触真机 (gate1 mock / --dry-run / swd_probe boom)。

    def _write_config(self, cfg):
        wb = os.path.join(self.ws, ".workbench")
        os.makedirs(wb, exist_ok=True)
        with open(os.path.join(wb, "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump(cfg, f)

    def _write_state_with_artifacts(self):
        """state.json + 真实产物文件 — build_record 过 hex 哈希门所需。"""
        build = os.path.join(self.ws, "build")
        os.makedirs(build, exist_ok=True)
        for name in ("fw.bin", "fw.elf"):
            with open(os.path.join(build, name), "wb") as f:
                f.write(b"\x00FW")
        wb = os.path.join(self.ws, ".workbench")
        os.makedirs(wb, exist_ok=True)
        with open(os.path.join(wb, "state.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"last_build": {"artifacts": {
                "hex_file": "build/fw.bin", "elf_file": "build/fw.elf"}}}, f)

    @mock.patch.object(release, "swd_probe",
                       side_effect=AssertionError(
                           "ESP 模式不得触 swd_probe (F-190/M-1 闸)"))
    @mock.patch.object(release, "gate1")
    @mock.patch.object(release, "load_machine", return_value={})
    def test_esp_mode_missing_openocd_key_does_not_crash(
            self, _m_machine, m_gate1, _m_probe):
        """双向钉·ESP 面: machine 无 openocd_exe 键 → 不在读键面裸崩,
        流程走通到 G0.5 skipped 痕 (dry-run rc=0)。"""
        self._write_config({"builder": "idf"})
        self._write_state_with_artifacts()
        # G0 要求干净树 — 钉夹具 (config/state/build) 先行入库
        self.git("add", "-A")
        self.git("commit", "-qm", "artifacts")
        m_gate1.return_value = {"status": "ok",
                                "steps": {"verify": {"results": []}},
                                "evidence": "hardware_validated",
                                "contract_hashes": {}}
        buf = io.StringIO()
        with mock.patch.object(sys, "argv",
                               ["release.py", "--tag", "v9.9.9",
                                "--project", self.ws, "--dry-run"]), \
                contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as cm:
                release.main()
        self.assertEqual(cm.exception.code, 0)
        self.assertIn("g0_5=skipped", buf.getvalue())

    @mock.patch.object(release, "load_machine", return_value={})
    def test_stm32_mode_missing_openocd_key_friendly_error(self, _m_machine):
        """双向钉·STM32 面: 缺键 → 友好 ERROR (文案点名 machine.json 键名
        openocd_exe) + exit 1, 不再裸 KeyError traceback。"""
        self._write_config({})   # 非 ESP → STM32 缺省语义
        err = io.StringIO()
        with mock.patch.object(sys, "argv",
                               ["release.py", "--tag", "v9.9.9",
                                "--project", self.ws]), \
                contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as cm:
                release.main()
        self.assertEqual(cm.exception.code, 1)
        self.assertIn("openocd_exe", err.getvalue())

    @mock.patch.object(release, "run_gates",
                       return_value=(False, "G0 失败:\n  x", {}))
    @mock.patch.object(release, "load_machine",
                       return_value={"openocd_exe": "fake-openocd.exe"})
    def test_stm32_mode_with_key_passthrough_regression(
            self, _m_machine, m_gates):
        """回归面: STM32+有键 → openocd_exe 原值透传 run_gates
        (run_gates 第 5 位参数), 缺键分流不得误伤有键路径。"""
        self._write_config({})
        with mock.patch.object(sys, "argv",
                               ["release.py", "--tag", "v9.9.9",
                                "--project", self.ws]):
            with self.assertRaises(SystemExit) as cm:
                release.main()
        self.assertEqual(cm.exception.code, 1)   # run_gates 返回 False
        self.assertEqual(m_gates.call_args[0][4], "fake-openocd.exe")


class _Gate1OuterProbe:
    """读 gate1 传给 subprocess.run 的外层 timeout 实参。

    F-218 抽成 mixin: F-215 组与 F-218 组都要这个探针, 各自复制一份
    等于多一处 `mock.patch.object(release.subprocess, ...)` 全局打桩——
    test_stub_ratchet 把打桩计作欠账并要求逐处裁决豁免。共用一份即只多一处。
    """

    def _outer_timeout_for(self, capture_timeout=10, ws=None):
        """跑一次 gate1, 从 mock 出的 subprocess.run 读 timeout 实参。

        ws 省略时自建空工作区; 需要工程 config 的用例传入自备的 ws。"""
        if ws is None:
            ws = tempfile.mkdtemp(prefix="g1tmo_")
            self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        ok = subprocess.CompletedProcess(
            args=[], returncode=0, stdout='{"status": "pass"}', stderr="")
        with mock.patch.object(release.subprocess, "run",
                               return_value=ok) as m_run:
            release.gate1(ws, capture_timeout)
        self.assertTrue(m_run.called, "gate1 未调用 subprocess.run")
        return m_run.call_args.kwargs.get("timeout")

    def _ws_with_config(self, cfg):
        """建一个带 `.workbench/config.json` 的临时工作区。"""
        ws = tempfile.mkdtemp(prefix="g1idf_")
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        wb = os.path.join(ws, ".workbench")
        os.makedirs(wb, exist_ok=True)
        with open(os.path.join(wb, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        return ws


class Gate1OuterTimeoutTests(_Gate1OuterProbe, unittest.TestCase):
    """F-215 (订正 F-213, 三号复审 High-2): G1 外层超时不得由采集超时支配。

    F-213 把 gate1 的 subprocess 外层超时改成 `int(timeout) + 60`, 声称
    "跟随传入预算"。但 --timeout 是**采集超时秒数**(release.py argparse
    default=10), 而 gate1 跑的是 --rebuild (clean rebuild + 烧录 + 采集)。
    故 `10 + 60 = 70s` 把默认路径的外层上限从 600s 收紧到 70s——反向回归,
    恰好制造它声称要消除的"慢机上 verify 未跑完被外层砍掉"。

    本组是此前完全缺失的覆盖: 既有 gate1 相关用例全部
    `mock.patch.object(release, "gate1")` 把整个函数打桩掉, 从不触及
    subprocess.run 的 timeout 实参, 故该缺陷零阻力通过。
    """

    def test_default_capture_timeout_keeps_historical_outer(self):
        """--timeout 默认 10 (采集超时) → 外层不得掉到 70s"""
        outer = self._outer_timeout_for(10)
        self.assertEqual(outer, release.GATE1_OUTER_TIMEOUT_S,
                         f"默认采集超时下外层应为 {release.GATE1_OUTER_TIMEOUT_S}s, "
                         f"实得 {outer}s (F-213 曾使其为 70s)")

    def test_outer_never_below_historical_floor(self):
        """任何采集超时取值, 外层都不得低于 600s 基准。"""
        for cap in (10, 30, 120, 599):
            with self.subTest(capture_timeout=cap):
                outer = self._outer_timeout_for(cap)
                self.assertGreaterEqual(
                    outer, release.GATE1_OUTER_TIMEOUT_S,
                    f"采集超时 {cap}s 时外层 {outer}s 跌破基准")

    def test_large_capture_timeout_raises_outer(self):
        """采集超时是真实下界: 超大取值应抬高外层 (max 分支的另一侧)。"""
        huge = release.GATE1_OUTER_TIMEOUT_S + 300
        outer = self._outer_timeout_for(huge)
        self.assertEqual(outer, huge + 60,
                         f"采集超时 {huge}s 时外层应为 {huge + 60}s")

    def test_timeout_reached_reports_actual_outer(self):
        """超时错误信息须报出实际生效的外层值, 便于区分真超时/外层先到。"""
        ws = tempfile.mkdtemp(prefix="g1exp_")
        self.addCleanup(shutil.rmtree, ws, ignore_errors=True)
        with mock.patch.object(release.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("verify", 600)):
            res = release.gate1(ws, 10)
        self.assertEqual(res["status"], "error")
        self.assertIn(str(release.GATE1_OUTER_TIMEOUT_S), res["error"])
        self.assertNotIn("70s", res["error"], "不得再报 F-213 的 70s 值")


class Gate1IdfBuildBudgetTests(_Gate1OuterProbe, unittest.TestCase):
    """F-218: 外层超时必须**罩过**内层构建预算, 否则先杀者归因错误。

    F-215 把 gate1 的耦合定性为"张冠李戴: idf.build_timeout 在 release.py
    从未被引用"——引用关系属实, 但耦合是**嵌套**的而非引用的:
      外层 subprocess(600s) 罩住整个 verify 子进程
        └ verify 内部 idf 构建步预算 idf.build_timeout(默认 900s)
    --rebuild 对 ESP 是 fullclean+build, 合法耗时落在 600~900s 区间时,
    内层未超而外层先杀, 报"verify 重跑超时"并把构建超时误归为外层超时。

    本组钉的是**不等式** outer > 内层构建预算, 不是某个具体秒数。
    """

    def test_idf_outer_exceeds_inner_build_budget(self):
        """核心不等式: 外层必须严格大于内层构建预算。"""
        ws = self._ws_with_config(
            {"builder": "idf", "idf": {"build_timeout": 900}})
        outer = self._outer_timeout_for(ws=ws)
        self.assertGreater(
            outer, 900,
            f"idf 构建预算 900s 时外层仅 {outer}s —— 外层会先于内层被杀, "
            f"构建超时被误报为 'verify 重跑超时' (F-218)")

    def test_idf_honours_raised_build_timeout(self):
        """用户把 build_timeout 调到更大值时, 外层跟着抬。"""
        ws = self._ws_with_config(
            {"builder": "idf", "idf": {"build_timeout": 2400}})
        outer = self._outer_timeout_for(ws=ws)
        self.assertGreater(outer, 2400,
                           f"build_timeout=2400 时外层仅 {outer}s")

    def test_default_idf_budget_used_when_key_absent(self):
        """缺 build_timeout 键时按 esp_runtime 的默认 900 兜底。"""
        ws = self._ws_with_config({"builder": "idf"})
        outer = self._outer_timeout_for(ws=ws)
        self.assertGreater(outer, 900, f"缺键时外层仅 {outer}s")

    def test_stm32_outer_unchanged_by_this_fix(self):
        """非 ESP 配置下外层仍是 600s 基准 —— 本修复不得动 STM32 路径。"""
        ws = self._ws_with_config({"builder": "gcc"})
        outer = self._outer_timeout_for(ws=ws)
        self.assertEqual(outer, release.GATE1_OUTER_TIMEOUT_S)

    def test_missing_config_keeps_baseline(self):
        """config 缺失/损坏 → 退 600s 基准, 不得崩。"""
        outer = self._outer_timeout_for()
        self.assertEqual(outer, release.GATE1_OUTER_TIMEOUT_S)

    def test_malformed_build_timeout_does_not_crash(self):
        """build_timeout 非数值不得裸抛 ValueError (esp_runtime 侧是已知欠账,
        门禁侧至少不能因读配置而崩——崩在这里 = 门禁自身挂掉)。"""
        ws = self._ws_with_config(
            {"builder": "idf", "idf": {"build_timeout": "abc"}})
        outer = self._outer_timeout_for(ws=ws)
        self.assertGreaterEqual(outer, release.GATE1_OUTER_TIMEOUT_S)

    def test_esptool_only_config_keeps_baseline(self):
        """只配 flash.backend=esptool (builder 非 idf) 时**不抬**外层:
        该路径不走 step_build_idf, 没有内层构建预算可罩, 抬了是抬错对象。"""
        ws = self._ws_with_config({"flash": {"backend": "esptool"}})
        outer = self._outer_timeout_for(ws=ws)
        self.assertEqual(outer, release.GATE1_OUTER_TIMEOUT_S)


class Gate1NonDictIdfSectionTests(_Gate1OuterProbe, unittest.TestCase):
    """F-228/M-1 (三号复审): `idf` 段本身写成非 dict 时不得裸抛 AttributeError。

    旧写法 `(cfg.get("idf") or {}).get(...)` 只兜住 **falsy** 段 (None / {} /
    "" / 0 退成 {})——手编或半成品工程把段写成字符串 (拼错形态, 非罕见) 或
    数组时是 truthy 非 dict, 直接 `AttributeError: 'str' object has no
    attribute 'get'`; 而调用点 gate1 在 subprocess 的 try **之外**, 异常一路
    穿透 run_gates → main (release 无统一信封), 报错不可归因, 与
    F-204/F-216 立的"显式点名, 禁裸 traceback"正面冲突。

    处置: 段类型非法 = 读不到内层预算 → 退回 IDF_BUILD_TIMEOUT_DEFAULT_S
    (fail-closed, 宁可多给时间; 判据不翻转, 不产生假发布)。
    """

    def test_non_dict_idf_section_returns_default(self):
        """形态钉: 非 dict 段一律退默认预算, 不抛。"""
        for bad in ("oops", [1, 2], 5, True):
            with self.subTest(idf=bad):
                self.assertEqual(
                    release._idf_build_budget({"builder": "idf", "idf": bad}),
                    release.IDF_BUILD_TIMEOUT_DEFAULT_S,
                    f"idf={bad!r} 应退默认预算而非抛 AttributeError "
                    f"(三号复审 M-1)")

    def test_six_shape_table_matches_third_review(self):
        """三号复审 M-1 实测表六形态逐行复现: 前两行变化, 后四行不变。

        前两行: 修前 RAISED AttributeError → 修后 900。
        后四行: None→900 / "abc"→900 / 0→None / -3→None, 修前修后一致
        ——本钉同时是"别把兜底改宽成吞掉非法值"的反向护栏。
        """
        cases = [
            ({"builder": "idf", "idf": "oops"},
             release.IDF_BUILD_TIMEOUT_DEFAULT_S),
            ({"builder": "idf", "idf": [1, 2]},
             release.IDF_BUILD_TIMEOUT_DEFAULT_S),
            ({"builder": "idf", "idf": None},
             release.IDF_BUILD_TIMEOUT_DEFAULT_S),
            ({"builder": "idf", "idf": {"build_timeout": "abc"}},
             release.IDF_BUILD_TIMEOUT_DEFAULT_S),
            ({"builder": "idf", "idf": {"build_timeout": 0}}, None),
            ({"builder": "idf", "idf": {"build_timeout": -3}}, None),
        ]
        for cfg, want in cases:
            with self.subTest(cfg=cfg):
                self.assertEqual(release._idf_build_budget(cfg), want)

    def test_gate1_survives_non_dict_idf_section(self):
        """行为钉: 走完整 gate1 调用链也不崩, 外层按默认预算 + 裕量抬。

        只钉 `_idf_build_budget` 的返回值不够——病灶是"异常穿透 gate1",
        故必须在 gate1 层重放一次 (探针读 subprocess.run 的 timeout 实参)。
        """
        want = max(release.GATE1_OUTER_TIMEOUT_S,
                   release.IDF_BUILD_TIMEOUT_DEFAULT_S
                   + release.IDF_OUTER_MARGIN_S)
        for bad in ("oops", [1, 2]):
            with self.subTest(idf=bad):
                ws = self._ws_with_config({"builder": "idf", "idf": bad})
                outer = self._outer_timeout_for(ws=ws)
                self.assertEqual(
                    outer, want,
                    f"idf={bad!r} 时外层应 {want}s (默认构建预算 + 收尾裕量)")


class GccVersionToolchainDispatchTests(unittest.TestCase):
    """F-235: 发布记录 tools.gcc 随工程 gcc.toolchain 分流。

    v0.1 发布记录实锤的缺陷: toolchain=wch 的 CH32V307 工程构建用
    riscv-wch-elf-gcc 12.2, 记录却落 `arm-none-eabi-gcc.exe (GNU Arm
    Embedded Toolchain 10.3-2021.10)` —— 探的是 machine.gcc_path, 与工程
    实际工具链无关, 属工具链证据失真。修向: 经 gcc_build.resolve_toolchain
    派发后探 prefix+gcc @ bin_dir; arm 语义与探不到时的 unknown(原因) 不变。
    """

    MACHINE = {"gcc_path": "/arm/bin", "make_exe": "/make",
               "openocd_exe": "/arm/openocd",
               "wch_gcc_path": "/wch/bin", "wch_openocd_exe": "/wch/openocd",
               "wch_openocd_cfg": "/wch/wch-riscv.cfg"}
    WCH_LINE = "riscv-wch-elf-gcc.exe (xPack GNU RISC-V Embedded GCC i386) 12.2.0"
    ARM_LINE = "arm-none-eabi-gcc.exe (GNU Arm Embedded Toolchain 10.3-2021.10) 10.3.1"

    def setUp(self):
        self.ws = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ws, True)

    def _write_config(self, gcc):
        os.makedirs(os.path.join(self.ws, ".workbench"), exist_ok=True)
        with open(os.path.join(self.ws, ".workbench", "config.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"builder": "gcc", "gcc": gcc}, f)

    def _record(self, machine, version_line):
        """模块引用替换式打桩 (棘轮钦定形态): 不碰全局 shutil/subprocess 对象。"""
        whiches, runs = [], []

        class FakeShutil:
            @staticmethod
            def which(name, path=None):
                whiches.append((name, path))
                return os.path.join(path or "", name)

        class FakeProc:
            returncode = 0
            stdout = version_line + "\n"
            stderr = ""

        class FakeSubprocess:
            @staticmethod
            def run(cmd, **kw):
                runs.append(cmd)
                return FakeProc()

        with mock.patch.object(release, "load_machine", return_value=machine), \
                mock.patch.object(release, "shutil", FakeShutil), \
                mock.patch.object(release, "subprocess", FakeSubprocess):
            rec = release.build_record(self.ws, "v9.9.9", [], [])
        return rec, whiches, runs

    def test_wch_project_records_wch_gcc_version(self):
        self._write_config({"toolchain": "wch"})
        rec, whiches, runs = self._record(self.MACHINE, self.WCH_LINE)
        self.assertEqual(rec["tools"]["gcc"], self.WCH_LINE)
        self.assertIn(("riscv-wch-elf-gcc", "/wch/bin"), whiches)
        gcc_runs = [cmd for cmd in runs if cmd and cmd[0].endswith("gcc")]
        self.assertEqual(len(gcc_runs), 1)
        self.assertIn("riscv-wch-elf-gcc", gcc_runs[0][0])

    def test_arm_project_records_arm_gcc_version(self):
        self._write_config({})
        rec, whiches, _ = self._record(self.MACHINE, self.ARM_LINE)
        self.assertEqual(rec["tools"]["gcc"], self.ARM_LINE)
        self.assertIn(("arm-none-eabi-gcc", "/arm/bin"), whiches)

    def test_wch_missing_key_never_falls_back_to_arm(self):
        """wch 缺键 → unknown 点名键名, 绝不拿 arm 的版本串冒充。"""
        self._write_config({"toolchain": "wch"})
        machine = {"gcc_path": "/arm/bin", "make_exe": "/make"}
        rec, whiches, runs = self._record(machine, self.ARM_LINE)
        self.assertTrue(rec["tools"]["gcc"].startswith("unknown ("))
        self.assertIn("wch_gcc_path", rec["tools"]["gcc"])
        self.assertEqual(whiches, [])
        self.assertFalse([cmd for cmd in runs if cmd and cmd[0].endswith("gcc")],
                         "unknown 路径不得再探任何 gcc")


# ── merged from tests/test_f244_release_extra.py ──
# F-244: release.py 的 G0 拒绝条件与 main 早退补测。
# 
# ## 覆盖对象
# 
# `scripts/release.py` 此前 88% 覆盖（2026-11-02 实测）：`g0_checks` 的
# 非 git 仓库 / 工作树脏 / tag 已存在 / 同 HEAD 记录已存在 / 记录不可解析
# 五条拒绝，以及 `main` 的缺工程根与目录不存在早退未执行。
# 
# ## 夹具
# 
# `_git` 用模块引用替换返回预置结果，不依赖真实仓库。

def _git_stub(is_repo="true", dirty="", tag="", head="abc123"):
    def _git(args_, _ws):
        cmd = " ".join(args_)
        if cmd == "rev-parse --is-inside-work-tree":
            return 0, is_repo, ""
        if cmd == "status --porcelain":
            return 0, dirty, ""
        if cmd.startswith("tag -l"):
            return 0, tag, ""
        if cmd == "rev-parse HEAD":
            return 0, head, ""
        return 0, "", ""

    return _git


class G0ChecksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = self.tmp.name

    def _run(self, **kw):
        with mock.patch.object(release, "_git", side_effect=_git_stub(**kw)):
            return release.g0_checks(self.ws, "v9.9.9")

    def test_not_a_git_repo(self):
        errs = self._run(is_repo="false")
        self.assertEqual(errs, [f"不是 git 仓库: {self.ws}"])

    def test_dirty_tree(self):
        errs = self._run(dirty=" M x.py")
        self.assertTrue(any("工作树不干净" in e for e in errs))

    def test_existing_tag(self):
        errs = self._run(tag="v9.9.9")
        self.assertTrue(any("本地 tag 已存在" in e for e in errs))

    def test_same_head_record(self):
        os.makedirs(os.path.join(self.ws, ".workbench", "releases"))
        with open(os.path.join(self.ws, ".workbench", "releases", "v9.9.9.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"git_head": "abc123"}, fh)
        errs = self._run()
        self.assertTrue(any("同 HEAD 已有发布记录" in e for e in errs))

    def test_unparseable_record(self):
        os.makedirs(os.path.join(self.ws, ".workbench", "releases"))
        with open(os.path.join(self.ws, ".workbench", "releases", "v9.9.9.json"),
                  "w", encoding="utf-8") as fh:
            fh.write("{broken")
        errs = self._run()
        self.assertTrue(any("既有发布记录不可解析" in e for e in errs))

    def test_different_head_allowed(self):
        os.makedirs(os.path.join(self.ws, ".workbench", "releases"))
        with open(os.path.join(self.ws, ".workbench", "releases", "v9.9.9.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"git_head": "other"}, fh)
        self.assertEqual(self._run(), [])


class MainEarlyExitTests(unittest.TestCase):
    def _run(self, argv):
        err = io.StringIO()
        old = sys.argv
        sys.argv = ["release.py", *argv]
        try:
            with redirect_stderr(err):
                with self.assertRaises(SystemExit) as ctx:
                    release.main()
        finally:
            sys.argv = old
        return ctx.exception.code, err.getvalue()

    def test_no_project_root(self):
        with mock.patch.object(release, "find_project_root", return_value=None):
            code, err = self._run(["--tag", "v1"])
        self.assertEqual(code, 1)
        self.assertIn("未找到工程根", err)

    def test_project_dir_missing(self):
        missing = os.path.join(tempfile.gettempdir(), "no-such-release-proj")
        code, err = self._run(["--project", missing, "--tag", "v1"])
        self.assertEqual(code, 1)
        self.assertIn("目录不存在", err)


# ── merged from tests/test_f246_release_gates.py ──
# F-246: release 的 gate1 解析 / gcc 版本 / run_gates 门禁分支补测。
# 
# ## 覆盖对象
# 
# `release` 91% 的尾部：`gate1` 的超时与输出不可解析、`_gcc_version` 的异常
# 回落、`run_gates` 的 G0 失败 / G0.5 目标解析失败 / wch 探测 / G1 未绿 /
# results 缺失 / FAIL 条目 / xfail 未翻转 / 证据等级门与成功路径。

class Gate1Tests(unittest.TestCase):
    def _run(self, proc=None, exc=None):
        def _run(*_a, **_k):
            if exc:
                raise exc
            return proc

        old_sub = release.subprocess
        release.subprocess = SimpleNamespace(
            run=_run, TimeoutExpired=TimeoutError)
        try:
            with mock.patch.object(release, "_idf_build_budget", return_value=None), \
                    mock.patch.object(release, "_project_config", return_value={}):
                return release.gate1("ws", 10)
        finally:
            release.subprocess = old_sub

    def test_non_json_output(self):
        result = self._run(SimpleNamespace(stdout="{bad", stderr="tail"))
        self.assertEqual(result["status"], "error")
        self.assertIn("不可解析", result["error"])

    def test_timeout(self):
        result = self._run(exc=TimeoutError())
        self.assertEqual(result["status"], "error")
        self.assertIn("重跑超时", result["error"])


class GccVersionTests(unittest.TestCase):
    def test_exception_returns_unknown(self):
        old_sub = release.subprocess
        release.subprocess = SimpleNamespace(
            run=lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
        try:
            self.assertTrue(release._gcc_version().startswith("unknown"))
        finally:
            release.subprocess = old_sub


class RunGatesTests(unittest.TestCase):
    def _run(self, *, g0=None, esp=False, target=None, swd=(True, "ok"),
             gate1_res=None, allow_xfail=False, allow_non_hw=False):
        def _target(*_a, **_k):
            if isinstance(target, Exception):
                raise target
            return target or {"source": "arm", "exe": "o", "cfg_list": []}

        with mock.patch.object(release, "g0_checks", return_value=g0 or []), \
                mock.patch.object(release, "esp_backend_mode", return_value=esp), \
                mock.patch.object(release, "load_machine", return_value={}), \
                mock.patch.object(release, "resolve_openocd_target", side_effect=_target), \
                mock.patch.object(release, "swd_probe", return_value=swd), \
                mock.patch.object(release, "gate1", return_value=gate1_res or {}):
            return release.run_gates("ws", "v1", allow_xfail, 10, "openocd",
                                     allow_non_hw)

    def _ok_gate1(self, **over):
        base = {"status": "ok", "evidence": "hardware_validated",
                "steps": {"verify": {"results": [{"id": "A", "status": "pass"}]}}}
        base.update(over)
        return base

    def test_g0_failure(self):
        ok, msg, ctx = self._run(g0=["dirty"])
        self.assertFalse(ok)
        self.assertIn("G0 失败", msg)
        self.assertEqual(ctx, {})

    def test_g05_target_error(self):
        ok, msg, _ = self._run(target=release.OpenocdCfgError("bad cfg"))
        self.assertFalse(ok)
        self.assertIn("目标解析失败", msg)

    def test_g05_wch_probe_success(self):
        ok, msg, _ = self._run(target={"source": "wch", "exe": "w", "cfg_list": ["wch.cfg"]},
                               gate1_res=self._ok_gate1())
        self.assertTrue(ok)

    def test_g05_probe_failure(self):
        ok, msg, _ = self._run(swd=(False, "no probe"))
        self.assertFalse(ok)
        self.assertIn("SWD 预检失败", msg)

    def test_esp_skips_g05(self):
        ok, _, ctx = self._run(esp=True, gate1_res=self._ok_gate1())
        self.assertTrue(ok)
        self.assertEqual(ctx["g0_5"]["status"], "skipped")

    def test_g1_not_ok(self):
        ok, msg, _ = self._run(gate1_res={"status": "error", "error": "boom"})
        self.assertFalse(ok)
        self.assertIn("G1 verify 未绿", msg)

    def test_results_missing(self):
        ok, msg, _ = self._run(gate1_res={"status": "ok", "steps": {}})
        self.assertFalse(ok)
        self.assertIn("缺 results", msg)

    def test_fail_entry(self):
        ok, msg, _ = self._run(gate1_res=self._ok_gate1(
            steps={"verify": {"results": [{"id": "F", "status": "fail"}]}}))
        self.assertFalse(ok)
        self.assertIn("FAIL 条目", msg)

    def test_xfail_without_waiver(self):
        ok, msg, _ = self._run(gate1_res=self._ok_gate1(
            steps={"verify": {"results": [{"id": "X", "status": "xfail"}]}}))
        self.assertFalse(ok)
        self.assertIn("未翻转 xfail", msg)

    def test_non_hardware_evidence_gate(self):
        ok, msg, _ = self._run(gate1_res=self._ok_gate1(evidence="static"))
        self.assertFalse(ok)
        self.assertIn("证据等级", msg)

    def test_audit_incomplete_blocks_release(self):
        ok, msg, _ = self._run(gate1_res=self._ok_gate1(
            audit={"ok": False, "errors": ["capture: disk full"]}))
        self.assertFalse(ok)
        self.assertIn("台账不完整", msg)
        self.assertIn("disk full", msg)

    def test_audit_absent_or_ok_does_not_block(self):
        ok, _, _ = self._run(gate1_res=self._ok_gate1(audit={"ok": True}))
        self.assertTrue(ok)
        ok, _, _ = self._run(gate1_res=self._ok_gate1())
        self.assertTrue(ok)

    def test_human_intervention_blocks_release(self):
        # Phase 2/F-283: 采集窗内人工串口写入 = 非纯净自动化证据, G2 硬拦。
        ok, msg, _ = self._run(gate1_res=self._ok_gate1(
            human_intervention=True, human_session_id="hum456"))
        self.assertFalse(ok)
        self.assertIn("人工", msg)
        self.assertIn("hum456", msg)

    def test_no_human_intervention_passes(self):
        ok, _, _ = self._run(gate1_res=self._ok_gate1(human_intervention=False))
        self.assertTrue(ok)
        ok, _, _ = self._run(gate1_res=self._ok_gate1())
        self.assertTrue(ok)

    def test_all_green_with_waivers(self):
        ok, msg, ctx = self._run(
            gate1_res=self._ok_gate1(
                evidence="static",
                steps={"verify": {"results": [{"id": "X", "status": "xfail"}]}}),
            allow_xfail=True, allow_non_hw=True)
        self.assertTrue(ok)
        self.assertEqual(ctx["waived"], ["X"])
        self.assertTrue(ctx["evidence_waiver"])


if __name__ == "__main__":
    unittest.main()
