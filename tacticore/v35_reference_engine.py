"""Pure deterministic v3.5.0 orthogonal reference primitives (EXP-V3-15).

Wave 1B implements the pre-registered orthogonal architecture, **without** adding
another if-else overlay to the signed v3.4.1 path:

- E1 ``resolve_phase_space_budget(L_t, V_t, b1_state)``: one stateless 2D
  trend x breadth phase-space budget. It replaces ``classifyRawRegime`` + the
  ICE_10 15-trade-day timer + the M2 two-cliff branches. THRUST does not require
  a prior ``< 15%`` breadth cliff; it uses the 5-day breadth jump plus
  ``amount_vs_ma20`` and is invalidated when both dual-anchor closes break their
  prior 5-day lows. Style at THRUST uses 5-day fast relative strength or 50/50.
- E2 ``resolve_shield_convexity_budget``: gold 10% shield (+/-400bps band carried
  by the execution policy); ``E_t = max(0, eff_total - gold_w)`` split so that
  ``LOW_VOL <= 50% * E_t`` and ``<= 15%`` while the SATELLITE convexity seed is
  always ``>= 50% * E_t`` in non-L2 states. Slots below CNY 1,000 are not opened.
- E3 ``plan_beta_preserving_canonicalization``: de-risking (risk_w above
  ``eff_cap + deadband`` and ``V_t != THRUST``; 35%/day to cash) is strictly
  separated from instrument canonicalization (sell high-beta industry ETFs to
  fund the no-min-5 growth satellite 159205.SZ/159337.SZ/589850.SH, never first
  cutting to cash or low-vol).

``A0_V341_CASH`` delegates to the untouched signed v3.4.1 reference path
(``evaluate_v340_decision`` with ``defensive_reservoir_mode = CASH_EQUIVALENT``).
The ablation wiring is strict and single-step: A0 -> E1 -> E2 -> E3.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal

from tacticore.v34_reference_engine import (
    B1_BUDGET_MATRIX,
    CORE_GOLD_W,
    CORE_LOWVOL_W,
    GOLD_BAND_W,
    GOLD_MIN_TRADE_CNY,
    GOLD_TS,
    GROWTH_CHAIN_TS,
    LOW_VOL_CHAIN_TS,
    VALUE_CHAIN_TS,
    evaluate_b1_state,
    evaluate_v340_decision,
    resolve_scalar_fvo,
    select_core40_targets,
)

VALUE_ANCHOR_TS = "000300.SH"
GROWTH_ANCHORS_TS: tuple[str, ...] = ("000905.SH", "399006.SZ")
INVALIDATION_ANCHORS_TS: tuple[str, ...] = ("000300.SH", "000905.SH")
BOND_SET_TS: frozenset[str] = frozenset(
    {"159649.SZ", "511260.SH", "511010.SH", "511360.SH", "511880.SH"}
)

# Signed v3.4.1 parameter inheritance (no new tuning in EXP-V3-15).
THRUST_JUMP_MIN = 0.30  # recovery_thrust_5d_jump_min_bps = 3000
THRUST_PCT20_FLOOR = 0.40  # recovery_thrust_floor_pct_ma20_bps = 4000
THRUST_AMOUNT_MIN = 1.15  # recovery_min_amount_vs_ma20_bps = 11500
ICE_PCT60_MAX = 0.10  # ice10_pct_ma60_max_bps = 1000
EXPANDING_PCT60_MIN = 0.45  # master plan OFFENSIVE pct_above_ma60 >= 45%
EXPANDING_AMOUNT_MIN = 0.85  # master plan amount_vs_ma20 >= 0.85
WEAK_PCT60_MAX = 0.30  # master plan DEFENSIVE one-bear-anchor breadth branch
STYLE_SPREAD_THRESHOLD_PCT = 3.0

LOWVOL_MAX_SHARE_OF_E = 0.50
LOWVOL_CAP_W = CORE_LOWVOL_W  # 15%
CONVEXITY_SEED_MIN_SHARE = 0.50
MIN_SLOT_CNY = 1000.0
DERISK_DAILY_FRACTION = 0.35
DERISK_DEADBAND_W = 0.02
BETA_GROWTH_CHAIN_TS: tuple[str, ...] = ("159205.SZ", "159337.SZ", "589850.SH")
TARGET_RISK_CHAIN_TS: frozenset[str] = frozenset(
    {GOLD_TS, *LOW_VOL_CHAIN_TS, *VALUE_CHAIN_TS, *GROWTH_CHAIN_TS}
)

ABLATION_LAYERS: tuple[str, ...] = (
    "A0_V341_CASH",
    "E1_PHASE_SPACE",
    "E2_SHIELD_CONVEXITY",
    "E3_BETA_PRESERVING",
)

AnchorState = Literal["BULL", "BEAR", "RANGE"]
BreadthState = Literal["THRUST", "ICE", "EXPANDING", "NEUTRAL", "WEAK"]
B1State = Literal["EXTREME_UNDERVAL", "NEUTRAL", "EXTREME_BUBBLE"]
PhaseClass = Literal["OFFENSIVE", "STRUCTURAL", "RECOVERY", "ICE", "DEFENSIVE"]
StyleState = Literal["GROWTH_LEADING", "VALUE_LEADING", "BALANCED"]

_ANCHOR_STATES: frozenset[str] = frozenset({"BULL", "BEAR", "RANGE"})
_BREADTH_STATES: frozenset[str] = frozenset({"THRUST", "ICE", "EXPANDING", "NEUTRAL", "WEAK"})
_STYLE_STATES: frozenset[str] = frozenset({"GROWTH_LEADING", "VALUE_LEADING", "BALANCED"})

PHASE_BUDGET_MATRIX: dict[str, dict[str, float]] = {
    "EXTREME_UNDERVAL": {
        "OFFENSIVE": 0.85,
        "STRUCTURAL": 0.65,
        "RECOVERY": 0.50,
        "ICE": 0.425,
        "DEFENSIVE": 0.25,
    },
    "EXTREME_BUBBLE": {
        "OFFENSIVE": 0.70,
        "STRUCTURAL": 0.50,
        "RECOVERY": 0.40,
        "ICE": 0.35,
        "DEFENSIVE": 0.25,
    },
    "NEUTRAL": {
        "OFFENSIVE": 0.85,
        "STRUCTURAL": 0.60,
        "RECOVERY": 0.40,
        "ICE": 0.35,
        "DEFENSIVE": 0.25,
    },
}


def _finite(value: Any, name: str) -> float:
    if value is None:
        raise ValueError(f"missing_{name}")
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid_{name}:{value!r}") from exc
    if not isfinite(out):
        raise ValueError(f"non_finite_{name}:{value!r}")
    return out


def _validated_anchor(value: str, name: str) -> AnchorState:
    raw = str(value).upper()
    if raw not in _ANCHOR_STATES:
        raise ValueError(f"invalid_{name}:{value}")
    return raw  # type: ignore[return-value]


@dataclass(frozen=True)
class TrendLevel:
    """L_t: the two dual-anchor trend states (value anchor, synthesized growth anchor)."""

    value_anchor: AnchorState
    growth_anchor: AnchorState

    def __post_init__(self) -> None:
        _validated_anchor(self.value_anchor, "value_anchor")
        _validated_anchor(self.growth_anchor, "growth_anchor")

    @property
    def n_bull(self) -> int:
        return int(self.value_anchor == "BULL") + int(self.growth_anchor == "BULL")

    @property
    def n_bear(self) -> int:
        return int(self.value_anchor == "BEAR") + int(self.growth_anchor == "BEAR")


@dataclass(frozen=True)
class PhaseSpaceState:
    trend: TrendLevel
    breadth: BreadthState


def classify_trend_level(value_anchor: str, growth_anchor: str) -> TrendLevel:
    """Build L_t. The growth anchor must already be synthesized from CSI500 + ChiNext."""
    return TrendLevel(
        value_anchor=_validated_anchor(value_anchor, "value_anchor"),
        growth_anchor=_validated_anchor(growth_anchor, "growth_anchor"),
    )


def thrust_invalidated_by_prior_lows(
    anchor_closes: Mapping[str, float],
    prior_5d_lows: Mapping[str, float],
) -> bool:
    """Hard THRUST invalidation: both dual-anchor closes break prior 5-day lows.

    ``prior_5d_lows`` must be the minimum close over ``t-5 .. t-1`` (no look-ahead).
    Missing anchors are an error, never a silent fallback.
    """
    broken = 0
    for code in INVALIDATION_ANCHORS_TS:
        close = _finite(anchor_closes.get(code), f"anchor_close_{code}")
        low = _finite(prior_5d_lows.get(code), f"prior_5d_low_{code}")
        if close < low - 1e-12:
            broken += 1
    return broken == len(INVALIDATION_ANCHORS_TS)


def classify_breadth_velocity(
    *,
    pct_above_ma20: float,
    pct_above_ma20_5d_ago: float,
    pct_above_ma60: float,
    amount_vs_ma20: float,
    thrust_invalidated: bool = False,
) -> BreadthState:
    """V_t: one stateless breadth/volume state, no timer and no prior-cliff gate."""
    p20 = _finite(pct_above_ma20, "pct_above_ma20")
    p20_prev = _finite(pct_above_ma20_5d_ago, "pct_above_ma20_5d_ago")
    p60 = _finite(pct_above_ma60, "pct_above_ma60")
    amount = _finite(amount_vs_ma20, "amount_vs_ma20")
    for name, value in (("pct_above_ma20", p20), ("pct_above_ma20_5d_ago", p20_prev)):
        if value < 0.0 or value > 1.0:
            raise ValueError(f"out_of_range_{name}:{value}")
    if p60 < 0.0 or p60 > 1.0:
        raise ValueError(f"out_of_range_pct_above_ma60:{p60}")
    if amount <= 0.0:
        raise ValueError(f"out_of_range_amount_vs_ma20:{amount}")

    jump = p20 - p20_prev
    if (
        not thrust_invalidated
        and jump >= THRUST_JUMP_MIN - 1e-9
        and p20 >= THRUST_PCT20_FLOOR - 1e-9
        and amount >= THRUST_AMOUNT_MIN - 1e-9
    ):
        return "THRUST"
    if p60 < ICE_PCT60_MAX:
        return "ICE"
    if p60 >= EXPANDING_PCT60_MIN - 1e-9 and amount >= EXPANDING_AMOUNT_MIN - 1e-9:
        return "EXPANDING"
    if p60 < WEAK_PCT60_MAX:
        return "WEAK"
    return "NEUTRAL"


def resolve_phase_space_state(
    *,
    value_anchor: str,
    growth_anchor: str,
    pct_above_ma20: float,
    pct_above_ma20_5d_ago: float,
    pct_above_ma60: float,
    amount_vs_ma20: float,
    thrust_invalidated: bool = False,
) -> PhaseSpaceState:
    """Compute the (L_t, V_t) phase-space state from T-close inputs only.

    THRUST is a recovery from a bearish/corrective structure, so it is demoted to
    the ordinary breadth classification when both anchors are non-bear and at
    least one is BULL (the market is already in a bullish structure).
    """
    trend = classify_trend_level(value_anchor, growth_anchor)
    breadth = classify_breadth_velocity(
        pct_above_ma20=pct_above_ma20,
        pct_above_ma20_5d_ago=pct_above_ma20_5d_ago,
        pct_above_ma60=pct_above_ma60,
        amount_vs_ma20=amount_vs_ma20,
        thrust_invalidated=thrust_invalidated,
    )
    if breadth == "THRUST" and trend.n_bull >= 1 and trend.n_bear == 0:
        breadth = classify_breadth_velocity(
            pct_above_ma20=pct_above_ma20,
            pct_above_ma20_5d_ago=pct_above_ma20_5d_ago,
            pct_above_ma60=pct_above_ma60,
            amount_vs_ma20=amount_vs_ma20,
            thrust_invalidated=True,
        )
    return PhaseSpaceState(trend=trend, breadth=breadth)


def resolve_phase_space_class(L_t: TrendLevel, V_t: BreadthState) -> PhaseClass:
    """Map (L_t, V_t) to one of the five signed v3.4.1 budget classes."""
    if V_t not in _BREADTH_STATES:
        raise ValueError(f"invalid_breadth_state:{V_t}")
    if V_t == "THRUST":
        return "RECOVERY"
    if L_t.n_bear == 2 or (L_t.n_bear >= 1 and V_t == "WEAK"):
        return "ICE" if V_t == "ICE" else "DEFENSIVE"
    if L_t.n_bull >= 1 and L_t.n_bear == 0 and V_t == "EXPANDING":
        return "OFFENSIVE"
    return "STRUCTURAL"


def resolve_phase_space_budget(L_t: TrendLevel, V_t: BreadthState, b1_state: B1State) -> float:
    """E1: single stateless phase-space budget, replacing regime/ICE-timer/M2 branches."""
    if V_t == "THRUST" and L_t.n_bull >= 1 and L_t.n_bear == 0:
        raise ValueError("thrust_requires_non_bull_structure")
    if b1_state not in PHASE_BUDGET_MATRIX:
        raise ValueError(f"invalid_b1_state:{b1_state}")
    return PHASE_BUDGET_MATRIX[b1_state][resolve_phase_space_class(L_t, V_t)]


def classify_style(
    spread_pct: float, threshold_pct: float = STYLE_SPREAD_THRESHOLD_PCT
) -> StyleState:
    """Classify growth-minus-value relative-strength spread with the signed +/-3% band."""
    spread = _finite(spread_pct, "style_spread_pct")
    if spread > threshold_pct:
        return "GROWTH_LEADING"
    if spread < -threshold_pct:
        return "VALUE_LEADING"
    return "BALANCED"


def resolve_phase_style(
    style_20d: str,
    V_t: BreadthState,
    style_5d: str | None = None,
) -> StyleState:
    """At THRUST use 5-day fast relative strength (or 50/50); otherwise keep 20-day style."""
    raw = str(style_20d).upper()
    if raw not in _STYLE_STATES:
        raise ValueError(f"invalid_style_20d:{style_20d}")
    if V_t == "THRUST":
        if style_5d is None:
            return "BALANCED"
        raw_5d = str(style_5d).upper()
        if raw_5d not in _STYLE_STATES:
            raise ValueError(f"invalid_style_5d:{style_5d}")
        return raw_5d  # type: ignore[return-value]
    return raw  # type: ignore[return-value]


@dataclass(frozen=True)
class ShieldConvexityBudget:
    """E2: gold shield plus a non-L2 convexity seed floor."""

    gold_w: float
    low_vol_w: float
    satellite_w: float
    convexity_seed_w: float
    e_t: float
    total_risk_w: float
    l2_locked: bool

    def __post_init__(self) -> None:
        values = (
            self.gold_w,
            self.low_vol_w,
            self.satellite_w,
            self.convexity_seed_w,
            self.e_t,
            self.total_risk_w,
        )
        if any(v < -1e-12 or v > 1.0 + 1e-12 for v in values):
            raise ValueError(f"shield_convexity_out_of_range:{values}")
        if self.l2_locked:
            if self.total_risk_w > 1e-12:
                raise ValueError("l2_locked_requires_zero_risk")
            return
        if self.gold_w > CORE_GOLD_W + 1e-9:
            raise ValueError("gold_above_10pct")
        if self.low_vol_w > LOWVOL_CAP_W + 1e-9:
            raise ValueError("low_vol_above_15pct")
        if self.low_vol_w > LOWVOL_MAX_SHARE_OF_E * self.e_t + 1e-9:
            raise ValueError("low_vol_above_50pct_of_e_t")
        if self.convexity_seed_w < CONVEXITY_SEED_MIN_SHARE * self.e_t - 1e-9:
            raise ValueError("convexity_seed_below_50pct_of_e_t")
        if abs(self.gold_w + self.low_vol_w + self.satellite_w - self.total_risk_w) > 1e-9:
            raise ValueError("risk_budget_does_not_add_up")

    @property
    def seed_ratio_of_e_t(self) -> float:
        if self.e_t <= 1e-12:
            return 0.0
        return self.convexity_seed_w / self.e_t


def resolve_shield_convexity_budget(
    eff_total: float,
    *,
    l2_locked: bool = False,
) -> ShieldConvexityBudget:
    """E2: split the effective budget into gold / LOW_VOL / SATELLITE sleeves."""
    total = _finite(eff_total, "eff_total")
    if total < 0.0 or total > 1.0 + 1e-9:
        raise ValueError(f"eff_total_out_of_range:{total}")
    if l2_locked:
        return ShieldConvexityBudget(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, True)
    gold_w = min(CORE_GOLD_W, total)
    e_t = max(0.0, total - gold_w)
    low_vol_w = min(LOWVOL_CAP_W, LOWVOL_MAX_SHARE_OF_E * e_t)
    satellite_w = e_t - low_vol_w
    return ShieldConvexityBudget(
        gold_w=gold_w,
        low_vol_w=low_vol_w,
        satellite_w=satellite_w,
        convexity_seed_w=satellite_w,
        e_t=e_t,
        total_risk_w=total,
        l2_locked=False,
    )


def is_slot_tradeable(weight: float, nav: float, min_slot_cny: float = MIN_SLOT_CNY) -> bool:
    """E2 slot rule: a single satellite/low-vol slot must reach CNY 1,000."""
    return _finite(weight, "weight") * _finite(nav, "nav") >= min_slot_cny - 1e-9


def _eligible_etf(
    code: str,
    market: Mapping[str, Mapping[str, Any]],
    held_mv: Mapping[str, float],
    *,
    require_buyable: bool = False,
) -> bool:
    info = market.get(code)
    if not info:
        return False
    px = info.get("price")
    if px is None or not isfinite(float(px)) or float(px) <= 0.0:
        return False
    if held_mv.get(code, 0.0) > 0.0 and not require_buyable:
        return True
    if bool(info.get("buy_blocked", False)):
        return False
    ma20 = info.get("ma20")
    return ma20 is not None and isfinite(float(ma20))


def _style_shares(style: StyleState) -> tuple[float, float]:
    if style == "GROWTH_LEADING":
        return 0.65, 0.35
    if style == "VALUE_LEADING":
        return 0.35, 0.65
    return 0.50, 0.50


def select_shield_convexity_targets(
    *,
    style: StyleState,
    budget: ShieldConvexityBudget,
    market: Mapping[str, Mapping[str, Any]],
    held_mv: Mapping[str, float],
    nav: float,
) -> dict[str, float]:
    """E2 reference target weights; order sizing and fees stay with RQAlpha."""
    nav_value = _finite(nav, "nav")
    if nav_value <= 0.0:
        raise ValueError(f"invalid_nav:{nav}")
    if budget.l2_locked or budget.total_risk_w <= 1e-12:
        return {}

    out: dict[str, float] = {}
    if budget.gold_w > 0.005 and _eligible_etf(GOLD_TS, market, held_mv):
        cur_gold_w = held_mv.get(GOLD_TS, 0.0) / nav_value
        diff = abs(cur_gold_w - budget.gold_w)
        keep_current = cur_gold_w > 0.005 and (
            diff < GOLD_BAND_W or diff * nav_value < GOLD_MIN_TRADE_CNY
        )
        out[GOLD_TS] = cur_gold_w if keep_current else budget.gold_w

    low_vol_w = budget.low_vol_w
    sat_w = budget.satellite_w
    lv_picks = [c for c in LOW_VOL_CHAIN_TS if _eligible_etf(c, market, held_mv)][:2]
    if lv_picks and low_vol_w > 0.005:
        if len(lv_picks) >= 2 and is_slot_tradeable(low_vol_w / 2.0, nav_value):
            picks = lv_picks[:2]
            per_pick = low_vol_w / len(picks)
        else:
            picks = lv_picks[:1]
            per_pick = low_vol_w
        if is_slot_tradeable(per_pick, nav_value):
            for code in picks:
                out[code] = per_pick
        else:
            # Sub-CNY-1,000 low-vol slot is not opened: the sleeve flows to the
            # convexity seed (LOW_VOL <= 50% * E_t is an upper bound).
            sat_w = min(budget.e_t, sat_w + low_vol_w)
    elif low_vol_w > 0.0:
        sat_w = min(budget.e_t, sat_w + low_vol_w)

    value_code = next((c for c in VALUE_CHAIN_TS if _eligible_etf(c, market, held_mv)), None)
    growth_code = next((c for c in GROWTH_CHAIN_TS if _eligible_etf(c, market, held_mv)), None)
    if sat_w > 0.005:
        growth_share, value_share = _style_shares(style)
        if value_code and growth_code:
            val_w = sat_w * value_share
            gro_w = sat_w * growth_share
            if not is_slot_tradeable(val_w, nav_value):
                val_w, gro_w = 0.0, sat_w
            elif not is_slot_tradeable(gro_w, nav_value):
                val_w, gro_w = sat_w, 0.0
            if val_w > 0.005:
                out[value_code] = out.get(value_code, 0.0) + val_w
            if gro_w > 0.005:
                out[growth_code] = out.get(growth_code, 0.0) + gro_w
        elif value_code:
            out[value_code] = out.get(value_code, 0.0) + sat_w
        elif growth_code:
            out[growth_code] = out.get(growth_code, 0.0) + sat_w

    return {code: wt for code, wt in sorted(out.items()) if wt > 0.005}


def effective_budget_caps(
    base_budget: float,
    drawdown: Mapping[str, Any],
) -> tuple[float | None, float, bool, bool]:
    """Signed TWO_STAGE_GRADUAL caps, unchanged from v3.4.1."""
    locked = bool(drawdown["locked"])
    dd_bps = int(drawdown["work_dd_bps"])
    l1_active = locked or dd_bps >= 800
    if locked:
        return 0.10, 0.10, True, True
    if dd_bps >= 1100:
        ctrl_cap: float | None = 0.25
    elif dd_bps >= 800:
        ctrl_cap = 0.50
    else:
        ctrl_cap = None
    eff_cap = base_budget
    if ctrl_cap is not None:
        eff_cap = min(eff_cap, ctrl_cap)
    ramp_factor = float(drawdown.get("ramp_factor_bps", 10000)) / 10000.0
    if ramp_factor < 1.0 - 1e-9:
        eff_cap = min(eff_cap, base_budget * ramp_factor)
    return ctrl_cap, eff_cap, False, l1_active


@dataclass(frozen=True)
class CanonicalizationIntent:
    code: str
    side: Literal["SELL", "BUY"]
    weight: float
    reason: str


@dataclass(frozen=True)
class CanonicalizationPlan:
    mode: Literal["DERISK", "CANONICALIZE", "HOLD"]
    risk_w: float
    eff_cap: float
    excess_w: float
    derisk_w: float
    thrust_suppressed: bool
    cash_leg: bool
    intents: tuple[CanonicalizationIntent, ...]


def _is_stock_code(code: str, market: Mapping[str, Mapping[str, Any]]) -> bool:
    info = market.get(code, {})
    if info.get("asset_type") == "STOCK":
        return True
    prefix = code.split(".", 1)[0]
    return prefix.startswith(("000", "001", "002", "003", "600", "601", "603", "605"))


def plan_beta_preserving_canonicalization(
    *,
    nav: float,
    risk_w: float,
    eff_cap: float,
    breadth_state: BreadthState,
    holdings: Mapping[str, float],
    market: Mapping[str, Mapping[str, Any]],
    growth_target_w: float,
    sellable_weights: Mapping[str, float] | None = None,
    deadband: float = DERISK_DEADBAND_W,
    derisk_fraction: float = DERISK_DAILY_FRACTION,
    min_slot_cny: float = MIN_SLOT_CNY,
    growth_chain: Sequence[str] = BETA_GROWTH_CHAIN_TS,
) -> CanonicalizationPlan:
    """E3: separate de-risking to cash from beta-preserving instrument canonicalization.

    ``sellable_weights`` caps each sell (T+1 unsellable shares cannot be sold). When
    omitted, all holdings are assumed sellable; order sizing, lots and settlement
    remain with RQAlpha.
    """
    nav_value = _finite(nav, "nav")
    risk = _finite(risk_w, "risk_w")
    cap = _finite(eff_cap, "eff_cap")
    target_growth = _finite(growth_target_w, "growth_target_w")
    if nav_value <= 0.0:
        raise ValueError(f"invalid_nav:{nav}")
    if risk < -1e-12 or cap < -1e-12 or cap > 1.0 + 1e-9:
        raise ValueError("risk_or_cap_out_of_range")
    if breadth_state not in _BREADTH_STATES:
        raise ValueError(f"invalid_breadth_state:{breadth_state}")

    held = {
        str(code): float(weight)
        for code, weight in holdings.items()
        if float(weight) > 1e-9 and str(code) not in BOND_SET_TS
    }
    sellable = dict(held)
    if sellable_weights is not None:
        sellable = {
            code: max(0.0, min(weight, float(sellable_weights.get(code, weight))))
            for code, weight in held.items()
        }
    excess = risk - cap - deadband
    thrust_suppressed = bool(excess > 1e-9 and breadth_state == "THRUST")

    if excess > 1e-9 and not thrust_suppressed:
        derisk_w = min(risk, derisk_fraction * excess)
        target_assets = [code for code in held if code in TARGET_RISK_CHAIN_TS]
        industry = [
            code
            for code in held
            if code not in TARGET_RISK_CHAIN_TS and not _is_stock_code(code, market)
        ]
        non_target_others = [
            code for code in held if code not in TARGET_RISK_CHAIN_TS and code not in industry
        ]
        intents: list[CanonicalizationIntent] = []
        remaining = derisk_w
        ordered = sorted(industry, key=lambda c: (-held[c], c)) + sorted(
            non_target_others, key=lambda c: (-held[c], c)
        )
        for code in ordered:
            if remaining <= 1e-9:
                break
            take = min(sellable[code], remaining)
            if take * nav_value < min_slot_cny - 1e-9:
                continue
            intents.append(
                CanonicalizationIntent(code=code, side="SELL", weight=take, reason="DERISK_CASH")
            )
            remaining -= take
        # The residual excess is cut proportionally across target risk assets
        # (gold / low-vol / value / growth), matching the signed P0 keep-ratio.
        target_total = sum(sellable[code] for code in target_assets)
        if remaining > 1e-9 and target_total > 1e-9:
            scale = min(1.0, remaining / target_total)
            for code in sorted(target_assets):
                take = sellable[code] * scale
                if take * nav_value < min_slot_cny - 1e-9:
                    continue
                intents.append(
                    CanonicalizationIntent(
                        code=code, side="SELL", weight=take, reason="DERISK_CASH"
                    )
                )
        sold = sum(intent.weight for intent in intents)
        return CanonicalizationPlan(
            mode="DERISK",
            risk_w=risk,
            eff_cap=cap,
            excess_w=max(0.0, excess),
            derisk_w=sold,
            thrust_suppressed=False,
            cash_leg=True,
            intents=tuple(intents),
        )

    # Within cap + deadband (or THRUST-suppressed): rotate high-beta industry
    # ETFs into the no-min-5 growth satellite without dropping total risk.
    industry = [
        code
        for code in held
        if code not in TARGET_RISK_CHAIN_TS and not _is_stock_code(code, market)
    ]
    current_growth_w = sum(held.get(code, 0.0) for code in growth_chain)
    need_w = max(0.0, target_growth - current_growth_w)
    industry_w = sum(sellable[code] for code in industry)
    preferred_growth = next(
        (
            code
            for code in growth_chain
            if code in market
            and market[code].get("price") is not None
            and isfinite(float(market[code]["price"]))
            and float(market[code]["price"]) > 0.0
            and not bool(market[code].get("buy_blocked", False))
        ),
        None,
    )
    sell_w = min(need_w, industry_w)
    if preferred_growth is not None and sell_w * nav_value >= min_slot_cny - 1e-9:
        intents = []
        remaining = sell_w
        for code in sorted(industry, key=lambda c: (-held[c], c)):
            if remaining <= 1e-9:
                break
            take = min(sellable[code], remaining)
            if take * nav_value < min_slot_cny - 1e-9:
                continue
            intents.append(
                CanonicalizationIntent(
                    code=code, side="SELL", weight=take, reason="CANON_SELL_FUND"
                )
            )
            remaining -= take
        sold = sum(intent.weight for intent in intents)
        if sold * nav_value >= min_slot_cny - 1e-9:
            intents.append(
                CanonicalizationIntent(
                    code=preferred_growth,
                    side="BUY",
                    weight=sold,
                    reason="CANON_BUY_SATELLITE",
                )
            )
            return CanonicalizationPlan(
                mode="CANONICALIZE",
                risk_w=risk,
                eff_cap=cap,
                excess_w=max(0.0, excess),
                derisk_w=0.0,
                thrust_suppressed=thrust_suppressed,
                cash_leg=False,
                intents=tuple(intents),
            )

    return CanonicalizationPlan(
        mode="HOLD",
        risk_w=risk,
        eff_cap=cap,
        excess_w=max(0.0, excess),
        derisk_w=0.0,
        thrust_suppressed=thrust_suppressed,
        cash_leg=False,
        intents=(),
    )


def _prepare_market_state(
    scenario: Mapping[str, Any],
) -> tuple[float, dict[str, float], dict[str, float], dict[str, float]]:
    nav = _finite(scenario["investable_nav_cny"], "investable_nav_cny")
    if nav <= 0.0:
        raise ValueError(f"invalid_investable_nav_cny:{scenario['investable_nav_cny']}")
    held_mv: dict[str, float] = {}
    weights: dict[str, float] = {}
    sellable_weights: dict[str, float] = {}
    for pos in scenario["positions"]:
        code = str(pos["code"])
        qty = int(pos["qty"])
        if qty <= 0:
            continue
        px = float(pos["price"])
        mv = qty * px
        sellable_qty = int(pos.get("sellable", qty))
        held_mv[code] = held_mv.get(code, 0.0) + mv
        weights[code] = weights.get(code, 0.0) + mv / nav
        sellable_weights[code] = sellable_weights.get(code, 0.0) + min(qty, sellable_qty) * px / nav
    return nav, held_mv, weights, sellable_weights


def _plan_to_dict(plan: CanonicalizationPlan) -> dict[str, Any]:
    return {
        "mode": plan.mode,
        "risk_w_bps": round(plan.risk_w * 10000.0),
        "eff_cap_bps": round(plan.eff_cap * 10000.0),
        "excess_w_bps": round(plan.excess_w * 10000.0),
        "derisk_w_bps": round(plan.derisk_w * 10000.0),
        "thrust_suppressed": plan.thrust_suppressed,
        "cash_leg": plan.cash_leg,
        "intents": [
            {
                "code": intent.code,
                "side": intent.side,
                "weight_bps": round(intent.weight * 10000.0),
                "reason": intent.reason,
            }
            for intent in plan.intents
        ],
    }


def evaluate_v350_targets(scenario: Mapping[str, Any], layer: str) -> dict[str, Any]:
    """Deterministic single-day reference decision for one ablation layer.

    A0 delegates byte-for-byte to the signed v3.4.1 path. E1+ consume the
    pre-registered ``phase_space`` block and return target weights (not orders);
    RQAlpha owns order sizing, lots, cash, fees and T+1 execution.
    """
    if layer not in ABLATION_LAYERS:
        raise ValueError(f"invalid_ablation_layer:{layer}")

    if layer == "A0_V341_CASH":
        a0_scenario = dict(scenario)
        a0_scenario["defensive_reservoir_mode"] = "CASH_EQUIVALENT"
        result = dict(evaluate_v340_decision(a0_scenario))
        result["layer"] = layer
        return result

    phase_input = scenario.get("phase_space")
    if not isinstance(phase_input, Mapping):
        raise ValueError("phase_space_required_for_e1_plus")
    thrust_invalidated = bool(phase_input.get("thrust_invalidated", False))
    phase = resolve_phase_space_state(
        value_anchor=str(phase_input["value_anchor"]),
        growth_anchor=str(phase_input["growth_anchor"]),
        pct_above_ma20=phase_input["pct_above_ma20"],
        pct_above_ma20_5d_ago=phase_input["pct_above_ma20_5d_ago"],
        pct_above_ma60=phase_input["pct_above_ma60"],
        amount_vs_ma20=phase_input["amount_vs_ma20"],
        thrust_invalidated=thrust_invalidated,
    )
    fund = scenario.get("fundamental") or {}
    b1_state = evaluate_b1_state(
        fund.get("erp_pct_756"),
        fund.get("bp_pct_756"),
        str(fund.get("prev_b1_state", "NEUTRAL")),
    )
    phase_class = resolve_phase_space_class(phase.trend, phase.breadth)
    phase_budget = resolve_phase_space_budget(phase.trend, phase.breadth, b1_state)  # type: ignore[arg-type]

    drawdown = scenario["drawdown"]
    locked = bool(drawdown["locked"])
    work_dd_bps = int(drawdown["work_dd_bps"])
    fvo_res = resolve_scalar_fvo(
        scenario.get("fvo"),
        as_of=str(scenario["as_of"]),
        b1_state=b1_state,
        work_dd_bps=work_dd_bps,
        locked=locked,
    )
    budget_after_fvo = min(0.85, max(0.25, phase_budget + fvo_res.applied_delta_bps / 10000.0))
    ctrl_cap, eff_cap, locked, l1_active = effective_budget_caps(budget_after_fvo, drawdown)

    style = resolve_phase_style(
        str(phase_input.get("style_20d", "BALANCED")),
        phase.breadth,
        phase_input.get("style_5d"),
    )

    base: dict[str, Any] = {
        "layer": layer,
        "phase_space": {
            "value_anchor": phase.trend.value_anchor,
            "growth_anchor": phase.trend.growth_anchor,
            "breadth": phase.breadth,
            "phase_class": phase_class,
        },
        "b1_state": b1_state,
        "fvo_applied_delta_bps": fvo_res.applied_delta_bps,
        "fvo_zero_reason": fvo_res.zero_reason,
        "phase_budget_bps": round(phase_budget * 10000.0),
        "budget_after_fvo_bps": round(budget_after_fvo * 10000.0),
        "router_effective_cap_bps": round(eff_cap * 10000.0),
        "locked": locked,
        "l1_active": l1_active,
        "style": style,
        "target_weights_bps": {},
    }
    if not scenario.get("quote_ready", True):
        if layer in ("E2_SHIELD_CONVEXITY", "E3_BETA_PRESERVING"):
            base["shield_convexity"] = None
        if layer == "E3_BETA_PRESERVING":
            base["canonicalization"] = None
        return base

    nav, held_mv, weights, sellable_weights = _prepare_market_state(scenario)
    market = scenario["market"]

    if layer == "E1_PHASE_SPACE":
        if locked:
            # L2 hard lifeline: the signed A0 path emits no new risk targets.
            return base
        targets = select_core40_targets(
            style=style,
            budget_total=eff_cap,
            occupied_weight=0.0,
            market=market,
            held_mv=held_mv,
            nav=nav,
            p0_ctrl_cap=ctrl_cap,
        )
        base["target_weights_bps"] = {
            code: round(weight * 10000.0) for code, weight in sorted(targets.items())
        }
        return base

    budget = resolve_shield_convexity_budget(eff_cap, l2_locked=locked)
    targets = select_shield_convexity_targets(
        style=style,
        budget=budget,
        market=market,
        held_mv=held_mv,
        nav=nav,
    )
    base["target_weights_bps"] = {
        code: round(weight * 10000.0) for code, weight in sorted(targets.items())
    }
    base["shield_convexity"] = {
        "gold_bps": round(budget.gold_w * 10000.0),
        "low_vol_bps": round(budget.low_vol_w * 10000.0),
        "satellite_bps": round(budget.satellite_w * 10000.0),
        "convexity_seed_bps": round(budget.convexity_seed_w * 10000.0),
        "seed_ratio_of_e_t": round(budget.seed_ratio_of_e_t, 4),
        "e_t_bps": round(budget.e_t * 10000.0),
        "l2_locked": budget.l2_locked,
    }
    if layer == "E2_SHIELD_CONVEXITY":
        return base

    risk_w = sum(weight for code, weight in weights.items() if code not in BOND_SET_TS)
    growth_share, _ = _style_shares(style)
    plan = plan_beta_preserving_canonicalization(
        nav=nav,
        risk_w=risk_w,
        eff_cap=eff_cap,
        breadth_state=phase.breadth,
        holdings=weights,
        market=market,
        growth_target_w=budget.satellite_w * growth_share,
        sellable_weights=sellable_weights,
    )
    base["canonicalization"] = _plan_to_dict(plan)
    return base


__all__ = [
    "ABLATION_LAYERS",
    "B1_BUDGET_MATRIX",
    "BETA_GROWTH_CHAIN_TS",
    "BOND_SET_TS",
    "CanonicalizationIntent",
    "CanonicalizationPlan",
    "PHASE_BUDGET_MATRIX",
    "PhaseSpaceState",
    "ShieldConvexityBudget",
    "TrendLevel",
    "classify_breadth_velocity",
    "classify_style",
    "classify_trend_level",
    "effective_budget_caps",
    "evaluate_v350_targets",
    "is_slot_tradeable",
    "plan_beta_preserving_canonicalization",
    "resolve_phase_space_budget",
    "resolve_phase_space_class",
    "resolve_phase_space_state",
    "resolve_phase_style",
    "resolve_shield_convexity_budget",
    "select_shield_convexity_targets",
    "thrust_invalidated_by_prior_lows",
]
