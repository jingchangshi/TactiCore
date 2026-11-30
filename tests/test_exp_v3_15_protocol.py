"""Frozen EXP-V3-15 protocol integrity tests."""

from __future__ import annotations

import hashlib
from pathlib import Path

PROTOCOL_PATH = (
    Path(__file__).resolve().parents[1]
    / "research/batches/exp_v3_15_v350_orthogonal/PROTOCOL_V1.md"
)
PROTOCOL_SHA256 = "c7b27a7860aaf6c4e088134aaa0fd0550d32fac7cd5991efe315ab5432edb3b7"


def _protocol_text() -> str:
    return PROTOCOL_PATH.read_text(encoding="utf-8")


def test_protocol_is_frozen_before_results() -> None:
    text = _protocol_text()
    assert "状态：`FROZEN_PROTOCOL_V1 / PRE_RESULT`" in text
    assert "EXP-V3-15 回测、消融或组合回放运行之前" in text
    assert hashlib.sha256(PROTOCOL_PATH.read_bytes()).hexdigest() == PROTOCOL_SHA256


def test_protocol_defines_all_ablation_layers() -> None:
    text = _protocol_text()
    for marker in (
        "`A0_V341_CASH`",
        "`E1_PHASE_SPACE`",
        "`E2_SHIELD_CONVEXITY`",
        "`E3_BETA_PRESERVING`",
        "`resolve_phase_space_budget(L_t, V_t, b1_state)`",
        "`resolve_shield_convexity_budget(eff_total, l2_locked)`",
        "`plan_beta_preserving_canonicalization(...)`",
        "不得跨步重基",
    ):
        assert marker in text, marker


def test_protocol_defines_g1_to_g7_and_statistical_honesty() -> None:
    text = _protocol_text()
    for gate in (
        "**G1 IS/OOS + 全窗 Calmar×1.35**",
        "**G2 TrueDD**",
        "**G3 2026H2 与 V 反转压力**",
        "**G4 LOYO ex-2025**",
        "**G5 Walk-Forward + ±5% 参数高原**",
        "**G6 多重检验**",
        "**G7 奥卡姆逐层边际**",
    ):
        assert gate in text, gate
    assert "`N_cum = 44` 历史 V3 试验 + E1/E2/E3 三次新试验 + 18 组参数高原扰动 `= 65`" in text
    assert "`±5%` 参数高原" in text
    assert "`PBO_with_perturb`" in text
    assert "`REAL_HOLDINGS_V_REVERSAL`" in text
    assert "`BLOCKED_DATA`" in text
    assert "在看到结果后修改任何阈值、窗口、门禁" in text


def test_protocol_pins_data_windows_costs_and_signed_baseline() -> None:
    text = _protocol_text()
    for marker in (
        "`2018-01-02..2026-11-26`",
        "`2024-02-01`",
        "`2024-07-01`",
        "`0.5bp`",
        "`2.5bp`",
        "`5bp`",
        "100 股/份整手",
        "`T+1`",
        "58f5b5acca881d95da364caf6c802efa936e005ce239415483283860b4db4bbe",
        "`2026-11-30`",
    ):
        assert marker in text, marker


def test_protocol_forbids_revived_legacy_mechanisms() -> None:
    text = _protocol_text()
    for marker in (
        "`B2_IMPLIED_EXPECTATION_TILT`",
        "`B1_G5_DIAG`",
        "`BP2_BREAKOUT`",
        "`RL-066 D2`",
        "`RL-067`",
        "第 4 个 if-else overlay",
    ):
        assert marker in text, marker
