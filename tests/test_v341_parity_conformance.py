"""Cross-repo v3.4.1 CASH_EQUIVALENT reservoir parity conformance tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from research.batches.exp_v3_11_v330_integration.run import BOND_SET_TS
from tacticore.v34_reference_engine import evaluate_v340_decision

FIXTURE_PATH = Path(
    "/home/jcshi/workspace/AShareInvestor/docs/v3-offensive-system/conformance/parity_fixtures_v341.json"
)
RELEASE_V341_PATH = (
    Path(__file__).resolve().parents[1]
    / "research/ashare/releases/v3_offensive_policy_release_v3.4.1.json"
)


def _load_fixtures() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_parity_fixture_metadata_matches_signed_v341_release() -> None:
    fixtures = _load_fixtures()
    release = json.loads(RELEASE_V341_PATH.read_text(encoding="utf-8"))
    assert fixtures["schema_version"] == "v341-parity-fixtures-1"
    assert fixtures["policy_version"] == "3.4.1"
    assert fixtures["policy_content_hash"] == release["content_hash"]
    assert len(fixtures["scenarios"]) == 2
    for scenario in fixtures["scenarios"]:
        assert scenario["defensive_reservoir_mode"] == "CASH_EQUIVALENT"


def test_both_v341_cash_scenarios_match_field_by_field() -> None:
    fixtures = _load_fixtures()
    tol_bps = int(fixtures["tolerances"]["target_weight_bps"])
    bond_tol_bps = int(fixtures["tolerances"]["bond_target_tolerance_bps"])

    for scenario in fixtures["scenarios"]:
        sid = scenario["id"]
        exp = scenario["expected"]
        actual = evaluate_v340_decision(scenario)

        # Deterministic idempotence
        rerun = evaluate_v340_decision(scenario)
        assert json.dumps(actual, sort_keys=True) == json.dumps(rerun, sort_keys=True), sid

        # Field-by-field conformance
        assert actual["b1_state"] == exp["b1_state"], sid
        assert actual["effective_regime"] == exp["effective_regime"], sid
        assert actual["fvo_applied_delta_bps"] == exp["fvo_applied_delta_bps"], sid
        assert actual["fvo_zero_reason"] == exp["fvo_zero_reason"], sid
        assert actual["align_due"] == exp["align_due"], sid
        assert actual["bp1_permitted"] == exp["bp1_permitted"], sid
        assert actual["qualified_bp1_codes"] == exp["qualified_bp1_codes"], sid
        assert actual["rejected_bp1_reasons"] == exp["rejected_bp1_reasons"], sid
        assert actual["router_effective_cap_bps"] == exp["router_effective_cap_bps"], sid
        assert abs(actual["target_bond_bps"] - exp["target_bond_bps"]) <= bond_tol_bps, sid
        assert actual["actions_by_code"] == exp["actions_by_code"], sid
        assert actual["orders"] == exp["orders"], sid
        assert actual["post_buy_risk_bps"] == exp["post_buy_risk_bps"], sid

        assert set(actual["target_weights_bps"]) == set(exp["target_weights_bps"]), sid
        for code, exp_bps in exp["target_weights_bps"].items():
            assert abs(actual["target_weights_bps"][code] - exp_bps) <= tol_bps, (sid, code)

        # CASH_EQUIVALENT invariants: no bond target slot, no bond orders.
        assert actual["target_bond_bps"] == 0, sid
        assert not (set(actual["actions_by_code"]) & BOND_SET_TS), sid
        assert not any(order["code"] in BOND_SET_TS for order in actual["orders"]), sid

        # Cross-repo safety invariants
        pos_by_code = {p["code"]: p for p in scenario["positions"]}
        buy_codes = {o["code"] for o in actual["orders"] if o["side"] == "BUY"}
        sell_codes = {o["code"] for o in actual["orders"] if o["side"] == "SELL"}
        assert not (buy_codes & sell_codes), f"same-day buy+sell: {sid}"
        for order in actual["orders"]:
            if order["side"] == "SELL":
                sellable = int(pos_by_code[order["code"]]["sellable"])
                assert order["qty"] <= sellable, f"sell > sellable: {sid} {order}"
        if any(order["side"] == "BUY" for order in actual["orders"]):
            assert actual["post_buy_risk_bps"] <= actual["router_effective_cap_bps"], sid


def test_cash_scenarios_retain_treasury_equity_orders() -> None:
    fixtures = _load_fixtures()
    treasury = json.loads(
        Path(
            "/home/jcshi/workspace/AShareInvestor/docs/v3-offensive-system/"
            "conformance/parity_fixtures_v340.json"
        ).read_text(encoding="utf-8")
    )
    treasury_by_id = {s["id"]: s for s in treasury["scenarios"]}
    pairs = {
        "S01_ICE10_CASH_EQUIVALENT_RESERVOIR": "S01_B1_EXTREME_UNDERVAL_ICE10_4250",
        "S02_NORMAL_DEFENSIVE_CASH_EQUIVALENT_RESERVOIR": (
            "S03_B1_EXTREME_UNDERVAL_NORMAL_DEFENSIVE_2500"
        ),
    }
    for cash_scenario in fixtures["scenarios"]:
        base_id = pairs[cash_scenario["id"]]
        expected_equity = [
            order
            for order in treasury_by_id[base_id]["expected"]["orders"]
            if order["code"] not in BOND_SET_TS
        ]
        assert cash_scenario["expected"]["orders"] == expected_equity, cash_scenario["id"]
        assert (
            cash_scenario["expected"]["target_weights_bps"]
            == treasury_by_id[base_id]["expected"]["target_weights_bps"]
        ), cash_scenario["id"]
