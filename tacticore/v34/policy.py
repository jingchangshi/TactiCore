"""v3.4.x 纯策略语义：B1 包络、FVO 标量、QualityCore v2 与 CORE_40 目标选择。

这些函数无 I/O、无随机性，是跨仓（FinanceMCP）对账的权威真值。``tacticore.v34_reference_engine``
保留原有公开符号并原样 re-export 本模块的实现。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Any

GOLD_TS = "518880.SH"
LOW_VOL_CHAIN_TS: tuple[str, ...] = ("159549.SZ", "159207.SZ", "512890.SH", "510880.SH")
VALUE_CHAIN_TS: tuple[str, ...] = ("159330.SZ", "530050.SH", "510140.SH", "510300.SH")
GROWTH_CHAIN_TS: tuple[str, ...] = (
    "159205.SZ",
    "159337.SZ",
    "589850.SH",
    "159290.SZ",
    "589060.SH",
    "589330.SH",
    "510500.SH",
    "159915.SZ",
)

CORE_LOWVOL_W = 0.15
CORE_GOLD_W = 0.10
GOLD_BAND_W = 0.04
GOLD_MIN_TRADE_CNY = 5000.0
BOND_DRIFT_BAND_W = 0.10
EQUITY_DRIFT_BAND_W = 0.10
GLIDE_CAP_W = 0.35
DUST_DEADBAND_W = 0.02

B1_BUDGET_MATRIX: dict[str, dict[str, float]] = {
    "EXTREME_UNDERVAL": {
        "OFFENSIVE": 0.85,
        "STRUCTURAL": 0.65,
        "RECOVERY": 0.50,
        "ICE_10": 0.425,
        "DEFENSIVE": 0.25,
    },
    "EXTREME_BUBBLE": {
        "OFFENSIVE": 0.70,
        "STRUCTURAL": 0.50,
        "RECOVERY": 0.40,
        "ICE_10": 0.35,
        "DEFENSIVE": 0.25,
    },
    "NEUTRAL": {
        "OFFENSIVE": 0.85,
        "STRUCTURAL": 0.60,
        "RECOVERY": 0.40,
        "ICE_10": 0.35,
        "DEFENSIVE": 0.25,
    },
}

_PERIOD_ANNUALIZATION: dict[str, float] = {
    "0331": 4.0,
    "0630": 2.0,
    "0930": 4.0 / 3.0,
    "1231": 1.0,
}


@dataclass(frozen=True)
class FvoResolution:
    raw_delta_bps: int
    applied_delta_bps: int
    effective_cap_bps: int
    zero_reason: str | None


def _norm_yyyymmdd(value: str) -> str:
    digits = value.replace("-", "").strip()
    if len(digits) != 8 or not digits.isdigit():
        raise ValueError(f"invalid_trade_date:{value}")
    return digits


def _parse_date(value: str) -> date:
    d = _norm_yyyymmdd(value)
    return date(int(d[:4]), int(d[4:6]), int(d[6:8]))


def evaluate_b1_state(
    erp_pct_756: float | None,
    bp_pct_756: float | None,
    prev_b1_state: str = "NEUTRAL",
) -> str:
    """Evaluate strictly causal B1 756d ERP+B/P dual-confirmed envelope with 5% hysteresis."""
    if (
        erp_pct_756 is None
        or bp_pct_756 is None
        or not isfinite(erp_pct_756)
        or not isfinite(bp_pct_756)
    ):
        return "NEUTRAL"
    e_val = float(erp_pct_756)
    b_val = float(bp_pct_756)
    if prev_b1_state == "EXTREME_UNDERVAL":
        if e_val <= 0.15 and b_val <= 0.15:
            return "EXTREME_BUBBLE"
        if e_val < 0.75 or b_val < 0.65:
            return "NEUTRAL"
        return "EXTREME_UNDERVAL"
    if prev_b1_state == "EXTREME_BUBBLE":
        if e_val >= 0.80 and b_val >= 0.70:
            return "EXTREME_UNDERVAL"
        if e_val > 0.20 or b_val > 0.20:
            return "NEUTRAL"
        return "EXTREME_BUBBLE"
    if e_val >= 0.80 and b_val >= 0.70:
        return "EXTREME_UNDERVAL"
    if e_val <= 0.15 and b_val <= 0.15:
        return "EXTREME_BUBBLE"
    return "NEUTRAL"


def resolve_scalar_fvo(
    fvo: dict[str, Any] | None,
    *,
    as_of: str,
    b1_state: str,
    work_dd_bps: int,
    locked: bool,
) -> FvoResolution:
    """Resolve bounded scalar-only FVO; reject style_tilt and enforce TTL/P0/bubble guards."""
    if not fvo:
        return FvoResolution(0, 0, 1000, None)
    if "style_tilt" in fvo:
        raise ValueError("fvo_style_tilt_forbidden")
    raw_delta = int(fvo.get("equity_delta_bps", 0))
    status = str(fvo.get("status", "ACTIVE")).upper()
    if status != "ACTIVE":
        return FvoResolution(raw_delta, 0, 1000, "INACTIVE")

    attr_60d_bps = int(fvo.get("attribution_60d_bps", 0))
    max_cap_bps = 500 if attr_60d_bps <= -150 else 1000

    expires_raw = fvo.get("expires_trade_date")
    if expires_raw is not None and _norm_yyyymmdd(as_of) > _norm_yyyymmdd(str(expires_raw)):
        return FvoResolution(raw_delta, 0, max_cap_bps, "EXPIRED")

    ttl_days = fvo.get("ttl_trade_days")
    if ttl_days is not None and int(ttl_days) > 20:
        raise ValueError(f"fvo_ttl_exceeds_20d:{ttl_days}")

    clamped = max(-max_cap_bps, min(max_cap_bps, raw_delta))
    if clamped > 0 and (locked or work_dd_bps >= 800):
        return FvoResolution(raw_delta, 0, max_cap_bps, "P0_L1_OR_LOCK")
    if clamped > 0 and b1_state == "EXTREME_BUBBLE":
        return FvoResolution(raw_delta, 0, max_cap_bps, "EXTREME_BUBBLE")
    return FvoResolution(raw_delta, clamped, max_cap_bps, None)


def passes_quality_core_v2(
    fundamental: dict[str, Any] | None,
    trade_date: str,
) -> tuple[bool, str | None]:
    """Evaluate the PIT QualityCore v2 filter with end_date <= ann_date <= T."""
    if not fundamental:
        return False, "MISSING_FUNDAMENTAL"
    ann_raw = fundamental.get("ann_date")
    end_raw = fundamental.get("end_date")
    if not ann_raw or not end_raw:
        return False, "MISSING_DATES"
    try:
        t_day = _parse_date(trade_date)
        ann_day = _parse_date(str(ann_raw))
        end_str = _norm_yyyymmdd(str(end_raw))
        end_day = _parse_date(end_str)
    except (AttributeError, TypeError, ValueError):
        return False, "INVALID_FINANCIAL_DATES"
    if not end_day <= ann_day <= t_day:
        return False, "LOOKAHEAD_ANN_DATE"

    age_days = (t_day - end_day).days
    if age_days < 0 or age_days > 550:
        return False, "STALE_OR_FUTURE_REPORT"

    roe_dt_raw = fundamental.get("roe_dt")
    eps_raw = fundamental.get("basic_eps")
    ocf_raw = fundamental.get("ocf_to_profit")
    bps_raw = fundamental.get("bps")
    if roe_dt_raw is None or eps_raw is None or ocf_raw is None or bps_raw is None:
        return False, "NAN_METRIC"
    roe_dt = float(roe_dt_raw)
    basic_eps = float(eps_raw)
    ocf_to_profit = float(ocf_raw)
    bps = float(bps_raw)
    if not all(isfinite(v) for v in (roe_dt, basic_eps, ocf_to_profit, bps)):
        return False, "NAN_METRIC"

    mult = _PERIOD_ANNUALIZATION.get(end_str[4:8], 1.0)
    ann_roe_dt = roe_dt * mult
    if ann_roe_dt <= 6.0:
        return False, "LOW_ROE_DT"
    if basic_eps <= 0.0:
        return False, "NON_POSITIVE_EPS"
    if ocf_to_profit < 50.0:
        return False, "LOW_OCF_TO_PROFIT"
    if bps <= 0.0:
        return False, "NON_POSITIVE_BPS"
    return True, None


def effective_caps(
    base_budget: float, drawdown: dict[str, Any]
) -> tuple[float | None, float, bool, bool]:
    """Return (ctrl_cap, eff_buy_cap, locked, l1_active) under TWO_STAGE_GRADUAL."""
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


def _eligible_etf(
    code: str,
    market: dict[str, dict[str, Any]],
    held_mv: dict[str, float],
    *,
    require_buyable: bool = False,
) -> bool:
    info = market.get(code)
    if not info:
        return False
    px = info.get("price")
    if px is None or not isfinite(float(px)) or float(px) <= 0.0:
        return False
    held_ok = held_mv.get(code, 0.0) > 0.0
    if held_ok and not require_buyable:
        return True
    if bool(info.get("buy_blocked", False)):
        return False
    ma20 = info.get("ma20")
    return ma20 is not None and isfinite(float(ma20))


def select_core40_targets(
    *,
    style: str,
    budget_total: float,
    occupied_weight: float,
    market: dict[str, dict[str, Any]],
    held_mv: dict[str, float],
    nav: float,
    p0_ctrl_cap: float | None,
) -> dict[str, float]:
    """Select CORE_40 + 60% satellite ETF target weights with upward-only sticky logic."""
    eff_total = max(0.0, budget_total)
    core_risk = CORE_LOWVOL_W + CORE_GOLD_W
    if eff_total >= core_risk - 1e-9:
        lv_w = CORE_LOWVOL_W
        gold_w = CORE_GOLD_W
    else:
        sc = eff_total / core_risk
        lv_w = CORE_LOWVOL_W * sc
        gold_w = CORE_GOLD_W * sc

    out: dict[str, float] = {}
    lv_picks = [c for c in LOW_VOL_CHAIN_TS if _eligible_etf(c, market, held_mv)][:2]
    if lv_picks and lv_w > 0.005:
        for c in lv_picks:
            out[c] = lv_w / len(lv_picks)

    if gold_w > 0.005 and _eligible_etf(GOLD_TS, market, held_mv):
        cur_gold_w = held_mv.get(GOLD_TS, 0.0) / max(nav, 1.0)
        if p0_ctrl_cap is None and cur_gold_w > 0.005:
            diff_g = abs(cur_gold_w - gold_w)
            if diff_g < GOLD_BAND_W or diff_g * nav < GOLD_MIN_TRADE_CNY:
                out[GOLD_TS] = cur_gold_w
            else:
                out[GOLD_TS] = gold_w
        else:
            out[GOLD_TS] = gold_w

    core_used = sum(out.values())
    sat_room = max(0.0, eff_total - core_used - occupied_weight)
    if sat_room > 0.01:
        val_c = next((c for c in VALUE_CHAIN_TS if _eligible_etf(c, market, held_mv)), None)
        gro_c = next((c for c in GROWTH_CHAIN_TS if _eligible_etf(c, market, held_mv)), None)
        if style == "GROWTH_LEADING":
            gro_share, val_share = 0.65, 0.35
        elif style == "VALUE_LEADING":
            gro_share, val_share = 0.35, 0.65
        else:
            gro_share, val_share = 0.50, 0.50

        if val_c and gro_c:
            out[val_c] = sat_room * val_share
            out[gro_c] = sat_room * gro_share
        elif val_c:
            out[val_c] = sat_room
        elif gro_c:
            out[gro_c] = sat_room

    return {c: wt for c, wt in out.items() if wt > 0.01}
