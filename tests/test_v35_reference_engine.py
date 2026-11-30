"""Unit and protocol tests for the v3.5.0 orthogonal reference primitives (EXP-V3-15)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from research.batches.exp_v3_11_v330_integration.run import BOND_SET_TS as SIGNED_BOND_SET_TS
from tacticore import v34_reference_engine as v34
from tacticore import v35_reference_engine as v35

ROOT = Path(__file__).resolve().parents[1]
V34_ENGINE_PATH = ROOT / "tacticore/v34_reference_engine.py"
V35_ENGINE_PATH = ROOT / "tacticore/v35_reference_engine.py"
V341_RELEASE_PATH = ROOT / "research/ashare/releases/v3_offensive_policy_release_v3.4.1.json"
V34_SIGNED_SHA256 = "3e71939b53c9e057bfa947f7307dec24a92cdb5fc455454acfa5eb4871dbba45"
V341_RELEASE_SHA256 = "e6ce50d85fe75959f0a0467aae308e94acdaa019e04fb28a3d175e2b120548b1"


def _market() -> dict[str, dict[str, Any]]:
    return {
        "159549.SZ": {"price": 1.0, "ma20": 0.98, "is_super_etf": True, "buy_blocked": False},
        "159207.SZ": {"price": 1.0, "ma20": 0.98, "is_super_etf": True, "buy_blocked": False},
        "518880.SH": {"price": 5.0, "ma20": 4.95, "is_super_etf": False, "buy_blocked": False},
        "159330.SZ": {"price": 1.0, "ma20": 0.98, "is_super_etf": True, "buy_blocked": False},
        "159205.SZ": {"price": 1.0, "ma20": 0.98, "is_super_etf": True, "buy_blocked": False},
        "159337.SZ": {"price": 1.0, "ma20": 0.98, "is_super_etf": True, "buy_blocked": False},
        "589850.SH": {"price": 1.0, "ma20": 0.98, "is_super_etf": True, "buy_blocked": False},
        "159649.SZ": {"price": 10.0, "ma20": 10.0, "is_super_etf": False, "buy_blocked": False},
        "511260.SH": {"price": 10.0, "ma20": 10.0, "is_super_etf": False, "buy_blocked": False},
        "511010.SH": {"price": 10.0, "ma20": 10.0, "is_super_etf": False, "buy_blocked": False},
        "159558.SZ": {"price": 0.72, "ma20": 0.70, "is_super_etf": True, "buy_blocked": False},
        "560390.SH": {"price": 0.65, "ma20": 0.64, "is_super_etf": False, "buy_blocked": False},
        "516080.SH": {"price": 0.60, "ma20": 0.59, "is_super_etf": False, "buy_blocked": False},
    }


def _scenario(**overrides: Any) -> dict[str, Any]:
    scenario: dict[str, Any] = {
        "as_of": "2026-11-30",
        "quote_ready": True,
        "investable_nav_cny": 100000.0,
        "cash_cny": 100000.0,
        "fundamental": {"erp_pct_756": 0.50, "bp_pct_756": 0.50, "prev_b1_state": "NEUTRAL"},
        "fvo": None,
        "drawdown": {
            "work_peak_nav_cny": 100000.0,
            "true_peak_nav_cny": 100000.0,
            "work_dd_bps": 200,
            "circuit_breaker_status": "NORMAL",
            "drawdown_control_stage": "NORMAL",
            "locked": False,
            "prev_locked": False,
            "unlocked_today": False,
            "trigger": False,
            "ramp_factor_bps": 10000,
        },
        "positions": [],
        "market": _market(),
        "defensive_reservoir_mode": "CASH_EQUIVALENT",
        "regime": "OFFENSIVE",
        "style": "BALANCED",
        "phase_space": {
            "value_anchor": "BULL",
            "growth_anchor": "RANGE",
            "pct_above_ma20": 0.55,
            "pct_above_ma20_5d_ago": 0.50,
            "pct_above_ma60": 0.55,
            "amount_vs_ma20": 1.00,
            "style_20d": "BALANCED",
            "style_5d": None,
        },
    }
    for key, value in overrides.items():
        if key in ("phase_space", "drawdown", "fundamental") and isinstance(value, dict):
            merged = dict(scenario[key])
            merged.update(value)
            scenario[key] = merged
        else:
            scenario[key] = value
    return scenario


# ---------------------------------------------------------------------------
# Signed-path guards
# ---------------------------------------------------------------------------


def test_v34_signed_reference_engine_bytes_unchanged() -> None:
    assert hashlib.sha256(V34_ENGINE_PATH.read_bytes()).hexdigest() == V34_SIGNED_SHA256


def test_v341_signed_release_bytes_unchanged() -> None:
    assert hashlib.sha256(V341_RELEASE_PATH.read_bytes()).hexdigest() == V341_RELEASE_SHA256


def test_v35_has_no_overlay_patch_markers() -> None:
    source = V35_ENGINE_PATH.read_text(encoding="utf-8")
    assert "def classifyRawRegime" not in source
    assert "ice10_remaining_days" not in source
    assert "evaluate_v340_decision" in source  # A0 delegation only


def test_phase_budget_matrix_matches_signed_v341() -> None:
    class_map = {
        "OFFENSIVE": "OFFENSIVE",
        "STRUCTURAL": "STRUCTURAL",
        "RECOVERY": "RECOVERY",
        "ICE": "ICE_10",
        "DEFENSIVE": "DEFENSIVE",
    }
    for b1_state, row in v35.PHASE_BUDGET_MATRIX.items():
        for ours, signed in class_map.items():
            assert row[ours] == v34.B1_BUDGET_MATRIX[b1_state][signed], (b1_state, ours)


def test_bond_set_matches_signed_engine_configuration() -> None:
    assert v35.BOND_SET_TS == SIGNED_BOND_SET_TS


# ---------------------------------------------------------------------------
# E1: phase-space state and budget
# ---------------------------------------------------------------------------


def test_trend_level_counts() -> None:
    assert v35.TrendLevel("BULL", "RANGE").n_bull == 1
    assert v35.TrendLevel("BEAR", "RANGE").n_bear == 1
    assert v35.TrendLevel("BEAR", "BEAR").n_bear == 2


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        # THRUST fires without any prior <15% breadth cliff (5d jump + amount).
        (
            dict(
                pct_above_ma20=0.45,
                pct_above_ma20_5d_ago=0.10,
                pct_above_ma60=0.20,
                amount_vs_ma20=1.20,
            ),
            "THRUST",
        ),
        # Jump shortfall blocks THRUST.
        (
            dict(
                pct_above_ma20=0.45,
                pct_above_ma20_5d_ago=0.17,
                pct_above_ma60=0.20,
                amount_vs_ma20=1.20,
            ),
            "WEAK",
        ),
        # Volume shortfall blocks THRUST.
        (
            dict(
                pct_above_ma20=0.45,
                pct_above_ma20_5d_ago=0.10,
                pct_above_ma60=0.20,
                amount_vs_ma20=1.10,
            ),
            "WEAK",
        ),
        # Hard invalidation blocks THRUST.
        (
            dict(
                pct_above_ma20=0.45,
                pct_above_ma20_5d_ago=0.10,
                pct_above_ma60=0.20,
                amount_vs_ma20=1.20,
                thrust_invalidated=True,
            ),
            "WEAK",
        ),
        (
            dict(
                pct_above_ma20=0.20,
                pct_above_ma20_5d_ago=0.18,
                pct_above_ma60=0.08,
                amount_vs_ma20=1.00,
            ),
            "ICE",
        ),
        (
            dict(
                pct_above_ma20=0.55,
                pct_above_ma20_5d_ago=0.50,
                pct_above_ma60=0.55,
                amount_vs_ma20=0.90,
            ),
            "EXPANDING",
        ),
        (
            dict(
                pct_above_ma20=0.35,
                pct_above_ma20_5d_ago=0.34,
                pct_above_ma60=0.35,
                amount_vs_ma20=0.80,
            ),
            "NEUTRAL",
        ),
        (
            dict(
                pct_above_ma20=0.25,
                pct_above_ma20_5d_ago=0.24,
                pct_above_ma60=0.25,
                amount_vs_ma20=0.90,
            ),
            "WEAK",
        ),
    ],
)
def test_classify_breadth_velocity(kwargs: dict[str, Any], expected: str) -> None:
    assert v35.classify_breadth_velocity(**kwargs) == expected


def test_thrust_invalidation_requires_both_anchors_to_break() -> None:
    lows = {"000300.SH": 100.0, "000905.SH": 200.0}
    assert v35.thrust_invalidated_by_prior_lows({"000300.SH": 99.0, "000905.SH": 199.0}, lows)
    assert not v35.thrust_invalidated_by_prior_lows({"000300.SH": 99.0, "000905.SH": 201.0}, lows)
    assert not v35.thrust_invalidated_by_prior_lows({"000300.SH": 101.0, "000905.SH": 201.0}, lows)


def test_thrust_requires_a_non_bull_structure() -> None:
    thrust_inputs = dict(
        pct_above_ma20=0.45,
        pct_above_ma20_5d_ago=0.10,
        pct_above_ma60=0.55,
        amount_vs_ma20=1.20,
    )
    bull = v35.resolve_phase_space_state(
        value_anchor="BULL", growth_anchor="RANGE", **thrust_inputs
    )
    assert bull.breadth == "EXPANDING"
    bear = v35.resolve_phase_space_state(
        value_anchor="BEAR", growth_anchor="RANGE", **thrust_inputs
    )
    assert bear.breadth == "THRUST"
    with pytest.raises(ValueError, match="thrust_requires_non_bull_structure"):
        v35.resolve_phase_space_budget(v35.TrendLevel("BULL", "RANGE"), "THRUST", "NEUTRAL")


@pytest.mark.parametrize(
    ("value_anchor", "growth_anchor", "breadth", "b1", "expected"),
    [
        ("BULL", "RANGE", "EXPANDING", "NEUTRAL", 0.85),
        ("BULL", "BULL", "EXPANDING", "EXTREME_UNDERVAL", 0.85),
        ("BULL", "RANGE", "EXPANDING", "EXTREME_BUBBLE", 0.70),
        ("RANGE", "RANGE", "NEUTRAL", "NEUTRAL", 0.60),
        ("RANGE", "RANGE", "NEUTRAL", "EXTREME_UNDERVAL", 0.65),
        ("RANGE", "RANGE", "NEUTRAL", "EXTREME_BUBBLE", 0.50),
        # One bull + one bear is not OFFENSIVE (old raw-regime parity).
        ("BULL", "BEAR", "EXPANDING", "NEUTRAL", 0.60),
        ("BEAR", "BEAR", "NEUTRAL", "NEUTRAL", 0.25),
        ("BEAR", "RANGE", "WEAK", "NEUTRAL", 0.25),
        ("BEAR", "BEAR", "ICE", "NEUTRAL", 0.35),
        ("BEAR", "BEAR", "ICE", "EXTREME_UNDERVAL", 0.425),
        # THRUST replaces M2 RECOVERY and takes precedence over ICE.
        ("BEAR", "BEAR", "THRUST", "NEUTRAL", 0.40),
        ("BEAR", "BEAR", "THRUST", "EXTREME_UNDERVAL", 0.50),
    ],
)
def test_resolve_phase_space_budget(
    value_anchor: str,
    growth_anchor: str,
    breadth: str,
    b1: str,
    expected: float,
) -> None:
    trend = v35.TrendLevel(value_anchor, growth_anchor)  # type: ignore[arg-type]
    budget = v35.resolve_phase_space_budget(trend, breadth, b1)  # type: ignore[arg-type]
    assert budget == pytest.approx(expected)


@pytest.mark.parametrize(
    ("style_20d", "breadth", "style_5d", "expected"),
    [
        ("VALUE_LEADING", "THRUST", "GROWTH_LEADING", "GROWTH_LEADING"),
        ("VALUE_LEADING", "THRUST", None, "BALANCED"),
        ("VALUE_LEADING", "NEUTRAL", "GROWTH_LEADING", "VALUE_LEADING"),
        ("BALANCED", "EXPANDING", None, "BALANCED"),
    ],
)
def test_resolve_phase_style(
    style_20d: str, breadth: str, style_5d: str | None, expected: str
) -> None:
    assert v35.resolve_phase_style(style_20d, breadth, style_5d) == expected  # type: ignore[arg-type]


def test_classify_style_band() -> None:
    assert v35.classify_style(3.01) == "GROWTH_LEADING"
    assert v35.classify_style(-3.01) == "VALUE_LEADING"
    assert v35.classify_style(2.99) == "BALANCED"


# ---------------------------------------------------------------------------
# E2: shield / convexity budget
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("eff_total", [0.25, 0.35, 0.40, 0.425, 0.60, 0.85])
def test_shield_convexity_budget_invariants(eff_total: float) -> None:
    budget = v35.resolve_shield_convexity_budget(eff_total)
    assert budget.gold_w == pytest.approx(min(0.10, eff_total))
    assert budget.e_t == pytest.approx(eff_total - budget.gold_w)
    assert budget.low_vol_w <= v35.LOWVOL_MAX_SHARE_OF_E * budget.e_t + 1e-12
    assert budget.low_vol_w <= v35.LOWVOL_CAP_W + 1e-12
    assert budget.convexity_seed_w >= v35.CONVEXITY_SEED_MIN_SHARE * budget.e_t - 1e-12
    assert budget.gold_w + budget.low_vol_w + budget.satellite_w == pytest.approx(eff_total)
    assert budget.total_risk_w == pytest.approx(eff_total)


def test_shield_convexity_budget_l2_locked_is_all_cash() -> None:
    budget = v35.resolve_shield_convexity_budget(0.10, l2_locked=True)
    assert (budget.gold_w, budget.low_vol_w, budget.satellite_w) == (0.0, 0.0, 0.0)
    assert budget.l2_locked


def test_shield_convexity_targets_at_defensive_budget() -> None:
    scenario = _scenario(
        phase_space={
            "value_anchor": "BEAR",
            "growth_anchor": "BEAR",
            "pct_above_ma20": 0.20,
            "pct_above_ma20_5d_ago": 0.19,
            "pct_above_ma60": 0.20,
            "amount_vs_ma20": 0.90,
        }
    )
    out = v35.evaluate_v350_targets(scenario, "E2_SHIELD_CONVEXITY")
    weights = out["target_weights_bps"]
    assert out["phase_space"]["phase_class"] == "DEFENSIVE"
    assert out["router_effective_cap_bps"] == 2500
    assert weights["518880.SH"] == 1000
    low_vol = sum(weights.get(c, 0) for c in ("159549.SZ", "159207.SZ"))
    assert low_vol == 750
    sat = {c: weights.get(c, 0) for c in ("159330.SZ", "159205.SZ")}
    assert sum(sat.values()) == 750
    assert out["shield_convexity"]["convexity_seed_bps"] == 750
    assert out["shield_convexity"]["seed_ratio_of_e_t"] == pytest.approx(0.5)


def test_shield_convexity_slot_floor_moves_sub_1000_sleeve_to_convexity() -> None:
    scenario = _scenario(
        investable_nav_cny=10000.0,
        cash_cny=10000.0,
        phase_space={
            "value_anchor": "BEAR",
            "growth_anchor": "BEAR",
            "pct_above_ma20": 0.20,
            "pct_above_ma20_5d_ago": 0.19,
            "pct_above_ma60": 0.20,
            "amount_vs_ma20": 0.90,
        },
    )
    out = v35.evaluate_v350_targets(scenario, "E2_SHIELD_CONVEXITY")
    weights = out["target_weights_bps"]
    assert "159549.SZ" not in weights and "159207.SZ" not in weights
    sat = sum(weights.get(c, 0) for c in ("159330.SZ", "159205.SZ"))
    assert sat == 1500


def test_effective_caps_match_signed_v341() -> None:
    cases = [
        {"locked": True, "work_dd_bps": 1400, "ramp_factor_bps": 4000},
        {"locked": False, "work_dd_bps": 700, "ramp_factor_bps": 10000},
        {"locked": False, "work_dd_bps": 800, "ramp_factor_bps": 10000},
        {"locked": False, "work_dd_bps": 1100, "ramp_factor_bps": 10000},
        {"locked": False, "work_dd_bps": 300, "ramp_factor_bps": 6000},
    ]
    for drawdown in cases:
        assert v35.effective_budget_caps(0.85, drawdown) == v34._effective_caps(  # noqa: SLF001
            0.85, drawdown
        )


# ---------------------------------------------------------------------------
# E3: beta-preserving canonicalization
# ---------------------------------------------------------------------------


def _holdings(**weights: float) -> dict[str, float]:
    return dict(weights)


def test_derisk_35_percent_of_excess_to_cash() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.40,
        eff_cap=0.25,
        breadth_state="WEAK",
        holdings=_holdings(**{"560390.SH": 0.25, "159558.SZ": 0.15}),
        market=_market(),
        growth_target_w=0.05,
    )
    assert plan.mode == "DERISK"
    assert plan.cash_leg
    assert plan.excess_w == pytest.approx(0.13)
    assert plan.derisk_w == pytest.approx(0.0455)  # 35% of 13pp excess
    sold = sum(i.weight for i in plan.intents)
    assert sold == pytest.approx(0.0455)
    assert all(i.side == "SELL" and i.reason == "DERISK_CASH" for i in plan.intents)
    # High-beta industry ETF is sold before the non-target legacy holding.
    assert plan.intents[0].code == "560390.SH"


def test_derisk_is_suppressed_at_thrust_and_canonicalization_preserves_beta() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.40,
        eff_cap=0.25,
        breadth_state="THRUST",
        holdings=_holdings(**{"560390.SH": 0.40}),
        market=_market(),
        growth_target_w=0.075,
    )
    assert plan.thrust_suppressed
    assert not plan.cash_leg
    assert plan.mode == "CANONICALIZE"
    sells = [i for i in plan.intents if i.side == "SELL"]
    buys = [i for i in plan.intents if i.side == "BUY"]
    assert sells and buys
    assert sum(i.weight for i in sells) == pytest.approx(sum(i.weight for i in buys))
    assert buys[0].code == "159205.SZ"
    assert buys[0].reason == "CANON_BUY_SATELLITE"
    # No de-risking to cash during THRUST.
    assert not any(i.reason == "DERISK_CASH" for i in plan.intents)


def test_within_cap_rotates_industry_etf_into_growth_satellite() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.20,
        eff_cap=0.25,
        breadth_state="NEUTRAL",
        holdings=_holdings(**{"560390.SH": 0.20}),
        market=_market(),
        growth_target_w=0.075,
    )
    assert plan.mode == "CANONICALIZE"
    assert not plan.cash_leg
    assert sum(i.weight for i in plan.intents if i.side == "SELL") == pytest.approx(0.075)
    assert sum(i.weight for i in plan.intents if i.side == "BUY") == pytest.approx(0.075)
    assert not any(i.code in ("159549.SZ", "159207.SZ") for i in plan.intents)


def test_derisk_respects_t_plus_one_sellable_cap() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.40,
        eff_cap=0.25,
        breadth_state="WEAK",
        holdings=_holdings(**{"560390.SH": 0.40}),
        market=_market(),
        growth_target_w=0.05,
        sellable_weights={"560390.SH": 0.01},
    )
    assert plan.mode == "DERISK"
    assert plan.derisk_w == pytest.approx(0.01)  # capped by T+1 sellable shares
    assert sum(intent.weight for intent in plan.intents) == pytest.approx(0.01)


def test_canonicalization_skips_unsellable_industry_etf() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.20,
        eff_cap=0.25,
        breadth_state="NEUTRAL",
        holdings=_holdings(**{"560390.SH": 0.20}),
        market=_market(),
        growth_target_w=0.075,
        sellable_weights={"560390.SH": 0.0},
    )
    assert plan.mode == "HOLD"
    assert plan.intents == ()


def test_canonicalization_skips_sub_1000_ticket() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=10000.0,
        risk_w=0.20,
        eff_cap=0.25,
        breadth_state="NEUTRAL",
        holdings=_holdings(**{"560390.SH": 0.005}),
        market=_market(),
        growth_target_w=0.05,
    )
    assert plan.mode == "HOLD"
    assert plan.intents == ()


def test_derisk_prefers_industry_etf_before_target_assets() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.35,
        eff_cap=0.25,
        breadth_state="NEUTRAL",
        holdings=_holdings(**{"560390.SH": 0.20, "159205.SZ": 0.10, "159549.SZ": 0.05}),
        market=_market(),
        growth_target_w=0.075,
    )
    assert plan.mode == "DERISK"
    codes = [i.code for i in plan.intents]
    assert codes[0] == "560390.SH"
    assert "159549.SZ" not in codes  # low-vol is not the first funding source


def test_derisk_cuts_target_assets_proportionally() -> None:
    plan = v35.plan_beta_preserving_canonicalization(
        nav=100000.0,
        risk_w=0.20,
        eff_cap=0.10,
        breadth_state="NEUTRAL",
        holdings=_holdings(**{"159205.SZ": 0.10, "159549.SZ": 0.10}),
        market=_market(),
        growth_target_w=0.05,
    )
    assert plan.mode == "DERISK"
    assert plan.derisk_w == pytest.approx(0.028)
    by_code = {intent.code: intent.weight for intent in plan.intents}
    assert by_code["159205.SZ"] == pytest.approx(0.014)
    assert by_code["159549.SZ"] == pytest.approx(0.014)


# ---------------------------------------------------------------------------
# Ablation wiring
# ---------------------------------------------------------------------------


def test_a0_delegates_field_by_field_to_signed_v341() -> None:
    scenario = _scenario()
    a0 = v35.evaluate_v350_targets(scenario, "A0_V341_CASH")
    signed = v34.evaluate_v340_decision(dict(scenario, defensive_reservoir_mode="CASH_EQUIVALENT"))
    assert a0["layer"] == "A0_V341_CASH"
    assert {k: v for k, v in a0.items() if k != "layer"} == signed


def test_e1_uses_phase_budget_and_a0_allocation_shape() -> None:
    out = v35.evaluate_v350_targets(_scenario(), "E1_PHASE_SPACE")
    assert out["phase_space"] == {
        "value_anchor": "BULL",
        "growth_anchor": "RANGE",
        "breadth": "EXPANDING",
        "phase_class": "OFFENSIVE",
    }
    assert out["phase_budget_bps"] == 8500
    assert out["router_effective_cap_bps"] == 8500
    weights = out["target_weights_bps"]
    assert weights["518880.SH"] == 1000
    assert weights["159549.SZ"] == 750 and weights["159207.SZ"] == 750


def test_l2_lock_emits_no_new_risk_targets_in_e1_e2_e3() -> None:
    scenario = _scenario(
        drawdown={
            "locked": True,
            "prev_locked": True,
            "work_dd_bps": 1400,
            "drawdown_control_stage": "LOCKED",
        }
    )
    for layer in ("E1_PHASE_SPACE", "E2_SHIELD_CONVEXITY", "E3_BETA_PRESERVING"):
        out = v35.evaluate_v350_targets(scenario, layer)
        assert out["locked"] is True
        assert out["router_effective_cap_bps"] == 1000
        assert out["target_weights_bps"] == {}, layer


def test_e2_is_nested_inside_e1_budget_and_e3_keeps_e2_targets() -> None:
    scenario = _scenario(
        phase_space={
            "value_anchor": "RANGE",
            "growth_anchor": "RANGE",
            "pct_above_ma20": 0.35,
            "pct_above_ma20_5d_ago": 0.34,
            "pct_above_ma60": 0.35,
            "amount_vs_ma20": 0.80,
        }
    )
    e1 = v35.evaluate_v350_targets(scenario, "E1_PHASE_SPACE")
    e2 = v35.evaluate_v350_targets(scenario, "E2_SHIELD_CONVEXITY")
    e3 = v35.evaluate_v350_targets(scenario, "E3_BETA_PRESERVING")
    assert e1["router_effective_cap_bps"] == 6000
    assert e2["router_effective_cap_bps"] == e1["router_effective_cap_bps"]
    sc = e2["shield_convexity"]
    assert sc["gold_bps"] + sc["low_vol_bps"] + sc["satellite_bps"] == 6000
    assert e3["target_weights_bps"] == e2["target_weights_bps"]
    assert e3["canonicalization"]["mode"] in {"HOLD", "CANONICALIZE", "DERISK"}


def test_quote_not_ready_returns_no_targets() -> None:
    out = v35.evaluate_v350_targets(_scenario(quote_ready=False), "E3_BETA_PRESERVING")
    assert out["target_weights_bps"] == {}
    assert out["canonicalization"] is None


def test_layer_output_is_deterministic() -> None:
    scenario = _scenario()
    first = v35.evaluate_v350_targets(copy.deepcopy(scenario), "E3_BETA_PRESERVING")
    second = v35.evaluate_v350_targets(copy.deepcopy(scenario), "E3_BETA_PRESERVING")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_invalid_layer_is_rejected() -> None:
    with pytest.raises(ValueError, match="invalid_ablation_layer"):
        v35.evaluate_v350_targets(_scenario(), "E4_OVERLAY")
