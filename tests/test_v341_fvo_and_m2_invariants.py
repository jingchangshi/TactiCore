"""v3.4.1 FVO + work-HWM + M2 跨仓黄金不变量测试。

本文件把 ``tacticore.v34_reference_engine`` 锁定为 FinanceMCP
``forwardViewOverlay.ts`` / ``strategyRouter.ts`` 对账的权威真值表：

1. **RC-4 正向前瞻标量（FVO）不得被历史真峰值永久归零**：当历史
   ``true_peak_dd >= 800bps``、当前 ``work_dd < 800bps`` 且未锁仓时，正向
   ``+1000bps`` 必须正常生效（``fvo_applied_delta_bps == +1000``，预算从
   ``6000bps`` 升至 ``7000bps``）；只有当前工作高水位回撤或 L2 锁仓才能归零。
2. **RC-5 ``fvo_changed`` 幂等对齐**：同一交易日 FVO 有效偏移发生变化时，
   ``align_due`` 必须立即为 ``True``；偏移未变化时不得凭空触发。
3. **M2 冰点 / ICE_10 / L2 锁仓预算**：冰点窗口、``pct_above_ma60 < 10%``
   触发档、B1 低估额外档与 L2 锁定态 10% 生命线均与已签发 v3.4.1 参数一致。

跨仓夹具（任务 §3.3）：``true_peak = 6854769`` 分、``work_hwm = 5600000`` 分、
当前可投资净值 ``5488000`` 分、``b1 = NEUTRAL``、``fvo = +1000bps``；
TactiCore 输出 ``fvo_applied_delta_bps = +1000``、``router_effective_cap_bps = 7000``，
对应 FinanceMCP ``effective_delta_bps = +1000``、``target_equity_bps = 7000``。
"""

from __future__ import annotations

from typing import Any

import pytest

from research.batches.exp_v3_11_v330_integration.run import BOND_SET_TS
from tacticore.v34_reference_engine import (
    FvoResolution,
    evaluate_v340_decision,
    resolve_scalar_fvo,
)

TRUE_PEAK_CENTS = 6_854_769
WORK_HWM_CENTS = 5_600_000
INVESTABLE_NAV_CENTS = 5_488_000
TRUE_PEAK_DD_BPS = round((TRUE_PEAK_CENTS - INVESTABLE_NAV_CENTS) * 10_000 / TRUE_PEAK_CENTS)
WORK_DD_BPS = round((WORK_HWM_CENTS - INVESTABLE_NAV_CENTS) * 10_000 / WORK_HWM_CENTS)

BOND_RESERVOIR_CODES = set(BOND_SET_TS)

NEUTRAL_FUNDAMENTAL: dict[str, Any] = {
    "erp_pct_756": 0.50,
    "bp_pct_756": 0.50,
    "prev_b1_state": "NEUTRAL",
}
UNDERVALUED_FUNDAMENTAL: dict[str, Any] = {
    "erp_pct_756": 0.85,
    "bp_pct_756": 0.75,
    "prev_b1_state": "NEUTRAL",
}


def _drawdown(
    *,
    work_dd_bps: int = WORK_DD_BPS,
    locked: bool = False,
) -> dict[str, Any]:
    return {
        "work_peak_nav_cny": WORK_HWM_CENTS / 100.0,
        "true_peak_nav_cny": TRUE_PEAK_CENTS / 100.0,
        "work_dd_bps": work_dd_bps,
        "circuit_breaker_status": "L2_LOCKED" if locked else "NORMAL",
        "drawdown_control_stage": "LOCKED" if locked else "NORMAL",
        "locked": locked,
        "prev_locked": locked,
        "unlocked_today": False,
        "trigger": locked,
        "ramp_factor_bps": 10_000,
    }


def _scenario(**overrides: Any) -> dict[str, Any]:
    scenario: dict[str, Any] = {
        "as_of": "2026-11-30",
        "quote_ready": True,
        "investable_nav_cny": INVESTABLE_NAV_CENTS / 100.0,
        "cash_cny": INVESTABLE_NAV_CENTS / 100.0,
        "regime": "STRUCTURAL",
        "prev_effective_regime": "STRUCTURAL",
        "style": "BALANCED",
        "pct_above_ma60": 1.0,
        "ice10_remaining_days": 0,
        "fundamental": dict(NEUTRAL_FUNDAMENTAL),
        "fvo": None,
        "drawdown": _drawdown(),
        "positions": [],
        "market": {},
        "defensive_reservoir_mode": "CASH_EQUIVALENT",
    }
    scenario.update(overrides)
    return scenario


def test_cross_repo_fixture_account_state_is_documented_1994bps_vs_200bps() -> None:
    assert TRUE_PEAK_DD_BPS == 1994
    assert WORK_DD_BPS == 200
    assert (TRUE_PEAK_CENTS - INVESTABLE_NAV_CENTS) / TRUE_PEAK_CENTS * 100 == pytest.approx(
        19.94, abs=0.01
    )
    assert (WORK_HWM_CENTS - INVESTABLE_NAV_CENTS) / WORK_HWM_CENTS * 100 == pytest.approx(
        2.00, abs=0.01
    )


def test_historical_true_peak_drawdown_does_not_zero_positive_fvo() -> None:
    scenario = _scenario(fvo={"equity_delta_bps": 1000, "status": "ACTIVE"})
    actual = evaluate_v340_decision(scenario)

    assert actual["b1_state"] == "NEUTRAL"
    assert actual["effective_regime"] == "STRUCTURAL"
    # RC-4 truth: work DD 2.00% < 8% and no lock => +1000bps stays effective.
    assert actual["fvo_applied_delta_bps"] == 1000
    assert actual["fvo_zero_reason"] is None
    # FinanceMCP parity: target_equity_bps = base 6000 + FVO 1000 = 7000.
    assert actual["router_effective_cap_bps"] == 7000

    direct = resolve_scalar_fvo(
        scenario["fvo"],
        as_of="2026-11-30",
        b1_state="NEUTRAL",
        work_dd_bps=WORK_DD_BPS,
        locked=False,
    )
    assert direct == FvoResolution(
        raw_delta_bps=1000,
        applied_delta_bps=1000,
        effective_cap_bps=1000,
        zero_reason=None,
    )

    # The RC-4 bug used historical true_peak_dd >= 800bps and zeroed the same +1000bps.
    naive_true_peak = resolve_scalar_fvo(
        scenario["fvo"],
        as_of="2026-11-30",
        b1_state="NEUTRAL",
        work_dd_bps=TRUE_PEAK_DD_BPS,
        locked=False,
    )
    assert naive_true_peak.applied_delta_bps == 0
    assert naive_true_peak.zero_reason == "P0_L1_OR_LOCK"


@pytest.mark.parametrize(
    ("work_dd_bps", "locked", "expected_delta", "expected_reason", "expected_cap_bps"),
    [
        (200, False, 1000, None, 7000),
        (799, False, 1000, None, 7000),
        (800, False, 0, "P0_L1_OR_LOCK", 5000),
        (1360, True, 0, "P0_L1_OR_LOCK", 1000),
    ],
)
def test_only_work_hwm_or_lock_zeroes_positive_fvo(
    work_dd_bps: int,
    locked: bool,
    expected_delta: int,
    expected_reason: str | None,
    expected_cap_bps: int,
) -> None:
    scenario = _scenario(
        fvo={"equity_delta_bps": 1000, "status": "ACTIVE"},
        drawdown=_drawdown(work_dd_bps=work_dd_bps, locked=locked),
    )
    actual = evaluate_v340_decision(scenario)

    assert actual["fvo_applied_delta_bps"] == expected_delta
    assert actual["fvo_zero_reason"] == expected_reason
    assert actual["router_effective_cap_bps"] == expected_cap_bps


def test_negative_fvo_still_applies_through_work_hwm_l1_threshold() -> None:
    scenario = _scenario(
        fvo={"equity_delta_bps": -1000, "status": "ACTIVE"},
        drawdown=_drawdown(work_dd_bps=800),
    )
    actual = evaluate_v340_decision(scenario)

    # The P0 guard only suppresses positive FVO; negative de-risking remains legal.
    assert actual["fvo_applied_delta_bps"] == -1000
    assert actual["fvo_zero_reason"] is None
    assert actual["router_effective_cap_bps"] == 5000


def test_fvo_changed_immediately_triggers_align_due() -> None:
    control = evaluate_v340_decision(_scenario())
    assert control["fvo_applied_delta_bps"] == 0
    assert control["align_due"] is False

    changed = evaluate_v340_decision(
        _scenario(
            fvo={"equity_delta_bps": 1000, "status": "ACTIVE"},
            prev_fvo_applied_delta_bps=0,
        )
    )
    assert changed["fvo_applied_delta_bps"] == 1000
    assert changed["router_effective_cap_bps"] == 7000
    # RC-5 truth: same-day fvo_changed must set align_due even with no drift/regime move.
    assert changed["align_due"] is True

    unchanged = evaluate_v340_decision(
        _scenario(
            fvo={"equity_delta_bps": 1000, "status": "ACTIVE"},
            prev_fvo_applied_delta_bps=1000,
        )
    )
    assert unchanged["fvo_applied_delta_bps"] == 1000
    assert unchanged["align_due"] is False


@pytest.mark.parametrize(
    (
        "regime",
        "pct_above_ma60",
        "ice10_remaining_days",
        "fundamental",
        "locked",
        "work_dd_bps",
        "expected_regime",
        "expected_b1",
        "expected_cap_bps",
    ),
    [
        ("DEFENSIVE", 0.08, 0, NEUTRAL_FUNDAMENTAL, False, 200, "ICE_10", "NEUTRAL", 3500),
        ("DEFENSIVE", 0.15, 0, NEUTRAL_FUNDAMENTAL, False, 200, "DEFENSIVE", "NEUTRAL", 2500),
        ("DEFENSIVE", 0.15, 5, NEUTRAL_FUNDAMENTAL, False, 200, "ICE_10", "NEUTRAL", 3500),
        ("DEFENSIVE", 0.07, 10, NEUTRAL_FUNDAMENTAL, True, 1360, "DEFENSIVE", "NEUTRAL", 1000),
        (
            "DEFENSIVE",
            0.08,
            15,
            UNDERVALUED_FUNDAMENTAL,
            False,
            200,
            "ICE_10",
            "EXTREME_UNDERVAL",
            4250,
        ),
        ("RECOVERY", 1.0, 0, NEUTRAL_FUNDAMENTAL, False, 200, "RECOVERY", "NEUTRAL", 4000),
    ],
)
def test_m2_icepoint_thrust_budget_and_l2_lock_parity(
    regime: str,
    pct_above_ma60: float,
    ice10_remaining_days: int,
    fundamental: dict[str, Any],
    locked: bool,
    work_dd_bps: int,
    expected_regime: str,
    expected_b1: str,
    expected_cap_bps: int,
) -> None:
    scenario = _scenario(
        regime=regime,
        prev_effective_regime=regime,
        pct_above_ma60=pct_above_ma60,
        ice10_remaining_days=ice10_remaining_days,
        fundamental=dict(fundamental),
        drawdown=_drawdown(work_dd_bps=work_dd_bps, locked=locked),
    )
    actual = evaluate_v340_decision(scenario)

    assert actual["b1_state"] == expected_b1
    assert actual["effective_regime"] == expected_regime
    assert actual["router_effective_cap_bps"] == expected_cap_bps
    # CASH_EQUIVALENT reservoir invariant: never route idle defense into bond ETFs.
    assert actual["target_bond_bps"] == 0
    assert not any(order["code"] in BOND_RESERVOIR_CODES for order in actual["orders"])
