"""v3.4.1 CASH_EQUIVALENT reservoir PolicyRelease: schema, invariants, and reference engine."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from research.batches.exp_v3_11_v330_integration.run import BOND_SET_TS
from tacticore.strategy_release import validate_strategy_release
from tacticore.v34_reference_engine import evaluate_v340_decision

TACTICORE_ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = TACTICORE_ROOT / "research/ashare/releases"
ASHARE_INVESTOR_ROOT = Path("/home/jcshi/workspace/AShareInvestor")
FEE_PROFILE_DIR = ASHARE_INVESTOR_ROOT / "docs/v3-offensive-system/fee-profiles"
FIXTURE_V340_PATH = (
    ASHARE_INVESTOR_ROOT / "docs/v3-offensive-system/conformance/parity_fixtures_v340.json"
)

AMENDMENT_V341_PATH = "docs/v3-offensive-system/POLICY_AMENDMENT_20261130_V341.md"
AMENDMENT_V341_SHA256 = "871b66e0cf489925ce2c63ee92b843a7f26bf9aea597eb54da8266d7476a83d2"
V340_CONTENT_HASH = "de6879a2ea178453a7772bd51dbf0e4418380ff7d4f8f4bfd4d4904c9f128ebb"

_AMENDMENT_KEYS = {
    "policy_amendment_id",
    "policy_amendment_owner_approval_date",
    "policy_amendment_effective_after",
    "policy_amendment_record_ref",
    "policy_amendment_record_sha256",
    "supersedes_release_version",
    "supersedes_release_content_hash",
}
_NEW_V341_KEYS = {"defensive_reservoir_mode", "treat_wealth_as_cash_equivalent"}


def _path(version: str) -> Path:
    return RELEASE_DIR / f"v3_offensive_policy_release_v{version}.json"


def _load(version: str) -> dict:
    return json.loads(_path(version).read_text(encoding="utf-8"))


def _rehash(value: dict) -> dict:
    payload = {key: val for key, val in value.items() if key != "content_hash"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    value["content_hash"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return value


def _scenario(fixture_id: str) -> dict:
    fixtures = json.loads(FIXTURE_V340_PATH.read_text(encoding="utf-8"))
    return copy.deepcopy(next(s for s in fixtures["scenarios"] if s["id"] == fixture_id))


def _with_mode(scenario: dict, mode: str) -> dict:
    scenario.pop("expected", None)
    scenario["defensive_reservoir_mode"] = mode
    return scenario


def test_v341_validates_and_carries_cash_reservoir_parameters() -> None:
    release = _load("3.4.1")
    digest = validate_strategy_release(release)
    assert digest == release["content_hash"]
    assert release["strategy"]["version"] == "3.4.1"
    assert release["research_status"] == "RESEARCH_PUBLISHED"
    assert release["production_admission"] == "APPROVED_FOR_ACCOUNT"

    p = release["parameters"]
    assert p["defensive_reservoir_mode"] == "CASH_EQUIVALENT"
    assert p["treat_wealth_as_cash_equivalent"] == "true"
    assert p["policy_amendment_id"] == "POLICY_AMENDMENT_20261130_V341"
    assert p["policy_amendment_owner_approval_date"] == "2026-11-30"
    assert p["policy_amendment_effective_after"] == "2026-11-30"
    assert p["policy_amendment_record_ref"] == AMENDMENT_V341_PATH
    assert p["policy_amendment_record_sha256"] == AMENDMENT_V341_SHA256
    assert p["supersedes_release_version"] == "3.4.0"
    assert p["supersedes_release_content_hash"] == V340_CONTENT_HASH
    assert p["policy_freeze_start_date"] == "2026-11-30"
    assert p["policy_freeze_end_date"] == "2027-02-28"

    # The treasury route stays present as the TREASURY_ETF switch.
    assert p["defensive_bond_reservoir_etf"] == "159649.SZ"
    assert p["defensive_bond_reservoir_fallback_etf"] == "511260.SH"
    assert p["defensive_bond_reservoir_tertiary_etf"] == "511010.SH"
    assert p["defensive_bond_reservoir_drift_band_bps"] == "1000"

    assert release["inputs"]["end_date"] == "2026-11-26"
    assert release["inputs"]["assets"] == _load("3.4.0")["inputs"]["assets"]

    exit_text = release["execution_assumptions"]["exit"]
    assert "CASH_EQUIVALENT" in exit_text
    assert "Tian Tian Bao" in exit_text
    assert "auto-buy OFF" in exit_text
    joined_rules = " ".join(release["rules"])
    assert "159649.SZ auto-buy is OFF" in joined_rules
    assert "TREASURY_ETF remains available as an explicit switch" in joined_rules
    assert "tushare" not in json.dumps(release, ensure_ascii=False).lower()


def test_v341_retains_every_v340_parameter_except_amendment_overrides() -> None:
    old = _load("3.4.0")["parameters"]
    new = _load("3.4.1")["parameters"]
    assert set(new) - set(old) == _NEW_V341_KEYS
    assert not set(old) - set(new)
    for key in set(old) - _AMENDMENT_KEYS:
        assert new[key] == old[key], key


def test_v341_evidence_keeps_v340_set_and_appends_amendment() -> None:
    old = _load("3.4.0")["evidence"]
    new = _load("3.4.1")["evidence"]
    assert new[: len(old)] == old
    assert len(new) == len(old) + 1
    assert new[-1] == {"reference": AMENDMENT_V341_PATH, "sha256": AMENDMENT_V341_SHA256}


@pytest.mark.parametrize(
    "forbidden_key",
    [
        "implied_expectation_tilt",
        "b2_implied_expectation_tilt_enabled",
        "b2_tilt_step_bps",
        "l2_lock_allow_m2_early_release",
        "fvo_style_tilt",
    ],
)
def test_v341_rejects_forbidden_b2_m2_and_style_tilt_keys(forbidden_key: str) -> None:
    release = _load("3.4.1")
    mutated = copy.deepcopy(release)
    mutated["parameters"][forbidden_key] = "true"
    _rehash(mutated)
    with pytest.raises(ValueError, match="invalid_strategy_release"):
        validate_strategy_release(mutated)


def test_v341_reservoir_mode_schema_rules() -> None:
    invalid = copy.deepcopy(_load("3.4.1"))
    invalid["parameters"]["defensive_reservoir_mode"] = "cash"
    _rehash(invalid)
    with pytest.raises(ValueError, match="invalid_strategy_release"):
        validate_strategy_release(invalid)

    missing_wealth = copy.deepcopy(_load("3.4.1"))
    missing_wealth["parameters"]["treat_wealth_as_cash_equivalent"] = "false"
    _rehash(missing_wealth)
    with pytest.raises(ValueError, match="invalid_strategy_release"):
        validate_strategy_release(missing_wealth)

    missing_align_engine = copy.deepcopy(_load("3.4.1"))
    missing_align_engine["parameters"]["regime_target_enforced_on_existing_holdings"] = "false"
    _rehash(missing_align_engine)
    with pytest.raises(ValueError, match="invalid_strategy_release"):
        validate_strategy_release(missing_align_engine)

    treasury_switch = copy.deepcopy(_load("3.4.1"))
    treasury_switch["parameters"]["defensive_reservoir_mode"] = "TREASURY_ETF"
    assert validate_strategy_release(_rehash(treasury_switch))

    tampered_core = copy.deepcopy(_load("3.4.1"))
    tampered_core["parameters"]["ice10_equity_bps"] = "3000"
    _rehash(tampered_core)
    with pytest.raises(ValueError, match="invalid_strategy_release"):
        validate_strategy_release(tampered_core)


def test_v341_amendment_record_and_cross_repo_parity() -> None:
    record = ASHARE_INVESTOR_ROOT / AMENDMENT_V341_PATH
    if record.exists():
        assert hashlib.sha256(record.read_bytes()).hexdigest() == AMENDMENT_V341_SHA256
    copy_path = FEE_PROFILE_DIR / "v3_offensive_policy_release_v3.4.1.json"
    assert copy_path.exists()
    assert copy_path.read_bytes() == _path("3.4.1").read_bytes()


@pytest.mark.parametrize(
    "fixture_id",
    [
        "S01_B1_EXTREME_UNDERVAL_ICE10_4250",
        "S03_B1_EXTREME_UNDERVAL_NORMAL_DEFENSIVE_2500",
    ],
)
def test_cash_mode_emits_zero_bond_orders(fixture_id: str) -> None:
    treasury = evaluate_v340_decision(_scenario(fixture_id))
    cash = evaluate_v340_decision(_with_mode(_scenario(fixture_id), "CASH_EQUIVALENT"))

    assert cash["target_bond_bps"] == 0
    assert not (set(cash["actions_by_code"]) & BOND_SET_TS)
    assert not any(order["code"] in BOND_SET_TS for order in cash["orders"])

    treasury_non_bond = [o for o in treasury["orders"] if o["code"] not in BOND_SET_TS]
    assert cash["orders"] == treasury_non_bond
    assert cash["target_weights_bps"] == treasury["target_weights_bps"]
    assert cash["align_due"] == treasury["align_due"]
    assert cash["post_buy_risk_bps"] == treasury["post_buy_risk_bps"]
    assert cash["router_effective_cap_bps"] == treasury["router_effective_cap_bps"]


def test_treasury_mode_still_emits_bond_order() -> None:
    scenario = _scenario("S03_B1_EXTREME_UNDERVAL_NORMAL_DEFENSIVE_2500")
    default = evaluate_v340_decision(scenario)
    explicit = evaluate_v340_decision(_with_mode(_scenario(scenario["id"]), "TREASURY_ETF"))
    assert default == explicit
    bond_buys = [o for o in default["orders"] if o["code"] in BOND_SET_TS]
    assert bond_buys
    assert all(o["side"] == "BUY" and o["reason"] == "BOND_RESERVOIR" for o in bond_buys)
    assert default["target_bond_bps"] > 0


def test_cash_mode_locked_branch_keeps_target_bond_at_zero() -> None:
    treasury = evaluate_v340_decision(_scenario("S04_ICE10_PLUS_P0_L2_LOCK_1000"))
    cash = evaluate_v340_decision(
        _with_mode(_scenario("S04_ICE10_PLUS_P0_L2_LOCK_1000"), "CASH_EQUIVALENT")
    )
    assert treasury["target_bond_bps"] > 0
    assert cash["target_bond_bps"] == 0
    assert not any(order["code"] in BOND_SET_TS for order in cash["orders"])
    assert cash["orders"] == treasury["orders"]


def test_cash_mode_leaves_existing_bond_holdings_untouched() -> None:
    base = _scenario("S06_GOLD_OUTSIDE_BAND_REBALANCE_TO_10PCT")
    for pos in base["positions"]:
        if pos["code"] == "159649.SZ":
            pos["qty"] = 9000
            pos["sellable"] = 9000
    treasury = evaluate_v340_decision(base)
    assert any(order["code"] in BOND_SET_TS for order in treasury["orders"])

    cash_scenario = copy.deepcopy(base)
    cash_scenario["defensive_reservoir_mode"] = "CASH_EQUIVALENT"
    cash = evaluate_v340_decision(cash_scenario)
    assert not any(order["code"] in BOND_SET_TS for order in cash["orders"])
    assert not (set(cash["actions_by_code"]) & BOND_SET_TS)
    assert cash["target_bond_bps"] == 0


def test_invalid_reservoir_mode_rejected() -> None:
    scenario = _scenario("S03_B1_EXTREME_UNDERVAL_NORMAL_DEFENSIVE_2500")
    with pytest.raises(ValueError, match="invalid_defensive_reservoir_mode"):
        evaluate_v340_decision(_with_mode(scenario, "WEALTH_MANAGEMENT"))
