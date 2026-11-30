"""EXP-V3-15: V3.5.0 orthogonal architecture on bundle_20261126 (2018-01-02..2026-11-26).

Pre-registered PROTOCOL_V1 (research/batches/exp_v3_15_v350_orthogonal/PROTOCOL_V1.md):
strict single-step ablation A0_V341_CASH -> E1_PHASE_SPACE -> E2_SHIELD_CONVEXITY
-> E3_BETA_PRESERVING.  Dual engine (VectorBT + native RQAlpha 6.3.0 chassis &
6 unified accounts), real-holdings V-reversal slice, LOYO / walk-forward / 18-group
+/-5% plateau / dual-scope CSCV PBO / cumulative DSR, and hard gates G1..G7.

Run:
    PYTHONPATH=$PWD /home/jcshi/workspace/TactiCore/.venv/bin/python \
        research/ashare/exp_v3_15_backtest.py

A0 is the signed v3.4.1 CASH_EQUIVALENT path (TREASURY bond reservoir removed:
residual weight parks in cash).  The v3.4.1 signed engine and releases are never
modified; the v3.5.0 primitives are imported from ``tacticore.v35_reference_engine``
and wired onto the same execution/account infrastructure used by EXP-V3-13/14.
"""

from __future__ import annotations

import json
import math
import sqlite3
import subprocess
import sys
import time
from collections import Counter, defaultdict
from importlib.metadata import version
from itertools import combinations
from math import isfinite
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from rqalpha import run_func
from rqalpha.const import INSTRUMENT_TYPE
from rqalpha.core.events import EVENT
from rqalpha.environment import Environment
from rqalpha.mod.rqalpha_mod_sys_accounts.trade_utils import get_amount_from_value
from rqalpha.mod.utils import round_order_quantity
from scipy.stats import norm

from research.ashare import v3_data_202611 as data
from research.ashare.exp_v3_13_backtest import (
    END_DATE,
    GOLD_TS,
    GROWTH_CHAIN_TS,
    LOW_VOL_CHAIN_RQ,
    LOW_VOL_CHAIN_TS,
    PIT_CSV,
    VALUE_CHAIN_TS,
    _compute_loyo_metrics,
    _compute_walk_forward,
    _patch_bundle_paths,
    _pick_upward_sticky,
    select_core40_account_targets,
)
from research.ashare.exp_v3_14_backtest import (
    GOLD_CRASH_START,
    build_bp1_candidates_quality_v2,
    compute_b_arm_regimes,
    compute_dual_multiple_testing,
    load_v34_pit_signals,
)
from research.ashare.v3_data import rq_to_ts, ts_to_rq
from research.batches.exp_v3_09_drawdown_control.run import DrawdownController
from research.batches.exp_v3_11_v330_integration.analytics import (
    compute_calendar_stats,
    compute_roundtrip_stats,
)
from research.batches.exp_v3_11_v330_integration.run import (
    BOND_SET_RQ,
    BOND_SET_TS,
    CASH,
    OOS_CASH_START,
    OOS_CONC_START,
    START,
    STRESS_START,
    load_sector_pioneer_pool,
    make_group_fn,
)
from research.batches.v3_account_replay_v2.native import TieredFees, asset_group, opening_block
from research.batches.v3_account_replay_v2.policy import FOCUS, GOLD, indicators
from research.batches.v3_complexity_hurdle_v2.native import NORMAL, SUPER, audit_fills
from research.batches.v3_complexity_hurdle_v2.run import utc
from tacticore import v34_reference_engine as v34
from tacticore import v35_reference_engine as v35
from tacticore.engines.rqalpha_adapter import build_rqalpha_config
from tacticore.engines.vectorbt_adapter import run_target_weights, validate_execution_targets

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "research/ashare/reports"
RESULTS_DIR = ROOT / "research/results"

VBT_SLIPPAGE = 0.0002  # 2bp per side, identical to EXP-V3-13/14 VectorBT convention
RQA_SLIPPAGE = 0.0005  # pre-registered RQAlpha 5bp both-way explicit slippage

REAL_DB = Path("/home/jcshi/.local/share/ashare-private/portfolio.sqlite")
REAL_SNAPSHOT_ID = "user-confirmed-eod-2026-10-16"
REAL_START = pd.Timestamp("2024-09-02")
REAL_END = pd.Timestamp("2024-10-31")
REAL_LEG_START = pd.Timestamp("2024-09-24")
REAL_LEG_END = pd.Timestamp("2024-10-08")
COVID_START = pd.Timestamp("2020-01-20")
COVID_END = pd.Timestamp("2020-03-31")

EXTRA_HOLDING_ETFS: tuple[str, ...] = ("159241.SZ", "159278.SZ", "516080.SH", "560390.SH")

LAYERS: tuple[str, ...] = v35.ABLATION_LAYERS
A0, E1, E2, E3 = LAYERS

LOW_VOL_CAP_DEFAULT = v35.LOWVOL_CAP_W
LOW_VOL_SHARE_DEFAULT = v35.LOWVOL_MAX_SHARE_OF_E
GOLD_W_DEFAULT = v35.CORE_GOLD_W
THRUST_JUMP_DEFAULT = v35.THRUST_JUMP_MIN
THRUST_FLOOR_DEFAULT = v35.THRUST_PCT20_FLOOR
THRUST_AMOUNT_DEFAULT = v35.THRUST_AMOUNT_MIN
ICE_TH_DEFAULT = v35.ICE_PCT60_MAX
DERISK_FRAC_DEFAULT = v35.DERISK_DAILY_FRACTION
DERISK_DEADBAND_DEFAULT = v35.DERISK_DEADBAND_W

# 18 pre-registered +/-5% plateau groups (8 E1 + 6 E2 + 4 E3).
PLATEAU_SPECS: tuple[tuple[str, dict[str, float]], ...] = (
    ("e1_thrust_jump_2850", {"thrust_jump": 0.30 * 0.95}),
    ("e1_thrust_jump_3150", {"thrust_jump": 0.30 * 1.05}),
    ("e1_thrust_floor_3800", {"thrust_floor": 0.40 * 0.95}),
    ("e1_thrust_floor_4200", {"thrust_floor": 0.40 * 1.05}),
    ("e1_thrust_amount_10925", {"thrust_amount": 1.15 * 0.95}),
    ("e1_thrust_amount_12075", {"thrust_amount": 1.15 * 1.05}),
    ("e1_ice_th_095", {"ice_th": 0.10 * 0.95}),
    ("e1_ice_th_105", {"ice_th": 0.10 * 1.05}),
    ("e2_gold_w_95bp", {"gold_w": 0.10 * 0.95}),
    ("e2_gold_w_105bp", {"gold_w": 0.10 * 1.05}),
    ("e2_lowvol_cap_1425bp", {"lowvol_cap": 0.15 * 0.95}),
    ("e2_lowvol_cap_1575bp", {"lowvol_cap": 0.15 * 1.05}),
    ("e2_lowvol_share_475", {"lowvol_share": 0.50 * 0.95}),
    ("e2_lowvol_share_525", {"lowvol_share": 0.50 * 1.05}),
    ("e3_derisk_3325", {"derisk_fraction": 0.35 * 0.95}),
    ("e3_derisk_3675", {"derisk_fraction": 0.35 * 1.05}),
    ("e3_deadband_190", {"derisk_deadband": 0.02 * 0.95}),
    ("e3_deadband_210", {"derisk_deadband": 0.02 * 1.05}),
)

N_CUM = 65  # 44 historical V3 trials + E1/E2/E3 + 18 plateau (PROTOCOL_V1 G6)
N_HISTORICAL = 44
N_NEW_PRIMITIVES = 3


def _floor_lots(shares: float) -> int:
    if not isfinite(shares) or shares + 1e-9 < 100.0:
        return 0
    return int(math.floor((shares + 1e-9) / 100.0)) * 100


# ---------------------------------------------------------------------------
# Phase-space series (E1) with +/-5% plateau parameters
# ---------------------------------------------------------------------------


def compute_b1_series(pit_df: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.Series:
    """Signed v3.4.1 756d ERP+B/P envelope (identical hysteresis via v34 engine)."""
    erp = pit_df["erp_pct_756"].reindex(cal)
    bp = pit_df["bp_pct_756"].reindex(cal)
    states: list[str] = []
    cur = "NEUTRAL"
    for e_val, b_val in zip(erp, bp, strict=True):
        cur = v34.evaluate_b1_state(
            None if pd.isna(e_val) else float(e_val),
            None if pd.isna(b_val) else float(b_val),
            cur,
        )
        states.append(cur)
    return pd.Series(states, index=cal)


def _local_breadth(
    *,
    pct_above_ma20: float,
    pct_above_ma20_5d_ago: float,
    pct_above_ma60: float,
    amount_vs_ma20: float,
    thrust_invalidated: bool,
    thrust_jump: float,
    thrust_floor: float,
    thrust_amount: float,
    ice_th: float,
) -> str:
    jump = pct_above_ma20 - pct_above_ma20_5d_ago
    if (
        not thrust_invalidated
        and jump >= thrust_jump - 1e-9
        and pct_above_ma20 >= thrust_floor - 1e-9
        and amount_vs_ma20 >= thrust_amount - 1e-9
    ):
        return "THRUST"
    if pct_above_ma60 < ice_th:
        return "ICE"
    if pct_above_ma60 >= v35.EXPANDING_PCT60_MIN - 1e-9 and amount_vs_ma20 >= (
        v35.EXPANDING_AMOUNT_MIN - 1e-9
    ):
        return "EXPANDING"
    if pct_above_ma60 < v35.WEAK_PCT60_MAX:
        return "WEAK"
    return "NEUTRAL"


def compute_phase_space_series(
    panels: Any,
    regime_df: pd.DataFrame,
    *,
    thrust_jump: float = THRUST_JUMP_DEFAULT,
    thrust_floor: float = THRUST_FLOOR_DEFAULT,
    thrust_amount: float = THRUST_AMOUNT_DEFAULT,
    ice_th: float = ICE_TH_DEFAULT,
) -> pd.DataFrame:
    """Strictly causal (L_t, V_t) phase-space series over the bundled calendar.

    Anchors reuse the signed ``value_state`` / synthesized ``growth_state`` columns;
    THRUST hard invalidation uses the dual anchors' prior 5-day lows (t-5..t-1);
    THRUST style uses the 5-day fast relative strength (mean CSI500+ChiNext vs HS300).
    """
    cal = panels.calendar
    idx = panels.index_close
    hs300 = idx["000300.SH"].astype(float)
    csi500 = idx["000905.SH"].astype(float)
    chinext = idx["399006.SZ"].astype(float)

    low5_hs = hs300.rolling(5, min_periods=5).min().shift(1)
    low5_csi = csi500.rolling(5, min_periods=5).min().shift(1)
    thrust_invalidated = (hs300 < low5_hs - 1e-12) & (csi500 < low5_csi - 1e-12)

    ret5_hs = hs300 / hs300.shift(5) - 1.0
    ret5_csi = csi500 / csi500.shift(5) - 1.0
    ret5_chn = chinext / chinext.shift(5) - 1.0
    spread5_pct = ((ret5_csi + ret5_chn) / 2.0 - ret5_hs) * 100.0

    p20 = regime_df["pct_above_ma20"].astype(float)
    p20_5 = p20.shift(5)
    p60 = regime_df["pct_above_ma60"].astype(float)
    amount = regime_df["amount_vs_ma20"].astype(float)
    style20 = regime_df["style"].astype(str)

    rows: list[dict[str, Any]] = []
    out_index: list[pd.Timestamp] = []
    for i, _dt in enumerate(cal):
        if _dt < START:
            continue
        val_anchor = str(regime_df["value_state"].iloc[i])
        growth_anchor = str(regime_df["growth_state"].iloc[i])
        p20_v = float(p20.iloc[i])
        p20_5_v = float(p20_5.iloc[i]) if pd.notna(p20_5.iloc[i]) else float("nan")
        p60_v = float(p60.iloc[i]) if pd.notna(p60.iloc[i]) else float("nan")
        amt_v = float(amount.iloc[i]) if pd.notna(amount.iloc[i]) else float("nan")
        if not all(np.isfinite([p20_v, p20_5_v, p60_v, amt_v])):
            raise ValueError(f"phase_space_missing_breadth:{_dt.date()}")
        breadth = _local_breadth(
            pct_above_ma20=p20_v,
            pct_above_ma20_5d_ago=p20_5_v,
            pct_above_ma60=p60_v,
            amount_vs_ma20=amt_v,
            thrust_invalidated=bool(thrust_invalidated.iloc[i]),
            thrust_jump=thrust_jump,
            thrust_floor=thrust_floor,
            thrust_amount=thrust_amount,
            ice_th=ice_th,
        )
        n_bull = int(val_anchor == "BULL") + int(growth_anchor == "BULL")
        n_bear = int(val_anchor == "BEAR") + int(growth_anchor == "BEAR")
        if breadth == "THRUST" and n_bull >= 1 and n_bear == 0:
            breadth = _local_breadth(
                pct_above_ma20=p20_v,
                pct_above_ma20_5d_ago=p20_5_v,
                pct_above_ma60=p60_v,
                amount_vs_ma20=amt_v,
                thrust_invalidated=True,
                thrust_jump=thrust_jump,
                thrust_floor=thrust_floor,
                thrust_amount=thrust_amount,
                ice_th=ice_th,
            )

        if breadth == "THRUST":
            phase_class = "RECOVERY"
        elif n_bear == 2 or (n_bear >= 1 and breadth == "WEAK"):
            phase_class = "ICE" if breadth == "ICE" else "DEFENSIVE"
        elif n_bull >= 1 and n_bear == 0 and breadth == "EXPANDING":
            phase_class = "OFFENSIVE"
        else:
            phase_class = "STRUCTURAL"

        if breadth == "THRUST":
            sp5 = float(spread5_pct.iloc[i]) if pd.notna(spread5_pct.iloc[i]) else 0.0
            style = v35.classify_style(sp5)
        else:
            style = style20.iloc[i]

        rows.append(
            {
                "value_anchor": val_anchor,
                "growth_anchor": growth_anchor,
                "breadth": breadth,
                "phase_class": phase_class,
                "style": style,
                "pct_above_ma20": p20_v,
                "pct_above_ma60": p60_v,
                "amount_vs_ma20": amt_v,
                "thrust_invalidated": bool(thrust_invalidated.iloc[i]),
            }
        )
        out_index.append(_dt)
    out = pd.DataFrame(rows, index=pd.DatetimeIndex(out_index))
    out["budget"] = 0.0  # filled by attach_b1_budgets
    return out


def attach_b1_budgets(phase_df: pd.DataFrame, b1_series: pd.Series) -> pd.DataFrame:
    out = phase_df.copy()
    budgets = [
        float(v35.PHASE_BUDGET_MATRIX[str(b1_series.at[dt])][str(out.at[dt, "phase_class"])])
        for dt in out.index
    ]
    out["budget"] = budgets
    return out


def _selftest_phase_reference(
    phase_df: pd.DataFrame,
    b1_series: pd.Series,
    regime_df: pd.DataFrame,
    panels: Any,
    threshold_start: pd.Timestamp = START,
) -> None:
    """Assert the local phase replication equals the frozen v35 reference on every day."""
    sub = phase_df.loc[phase_df.index >= threshold_start]
    hs300 = panels.index_close["000300.SH"].astype(float)
    csi500 = panels.index_close["000905.SH"].astype(float)
    low5_hs = hs300.rolling(5, min_periods=5).min().shift(1)
    low5_csi = csi500.rolling(5, min_periods=5).min().shift(1)
    invalid = (hs300 < low5_hs - 1e-12) & (csi500 < low5_csi - 1e-12)
    p20 = regime_df["pct_above_ma20"].astype(float)
    for dt, row in sub.iterrows():
        ref_state = v35.resolve_phase_space_state(
            value_anchor=str(row["value_anchor"]),
            growth_anchor=str(row["growth_anchor"]),
            pct_above_ma20=float(p20.at[dt]),
            pct_above_ma20_5d_ago=float(p20.shift(5).at[dt]),
            pct_above_ma60=float(regime_df.at[dt, "pct_above_ma60"]),
            amount_vs_ma20=float(regime_df.at[dt, "amount_vs_ma20"]),
            thrust_invalidated=bool(invalid.at[dt]),
        )
        ref_class = v35.resolve_phase_space_class(ref_state.trend, ref_state.breadth)
        ref_budget = v35.resolve_phase_space_budget(
            ref_state.trend, ref_state.breadth, str(b1_series.at[dt])  # type: ignore[arg-type]
        )
        if (
            ref_state.breadth != row["breadth"]
            or ref_class != row["phase_class"]
            or abs(ref_budget - float(row["budget"])) > 1e-12
        ):
            raise AssertionError(f"phase_reference_mismatch:{dt.date()}")


# ---------------------------------------------------------------------------
# VBT target-weight builders (A0/E1/E2/E3)
# ---------------------------------------------------------------------------


def _style_shares(style: str) -> tuple[float, float]:
    if style == "GROWTH_LEADING":
        return 0.65, 0.35
    if style == "VALUE_LEADING":
        return 0.35, 0.65
    return 0.50, 0.50


def build_v350_chassis_weights(
    panels: Any,
    regime_df: pd.DataFrame,
    *,
    layer: str,
    phase_df: pd.DataFrame | None = None,
    b_eff_reg: pd.Series | None = None,
    b_budget: pd.Series | None = None,
    end: pd.Timestamp = END_DATE,
    gold_w: float = GOLD_W_DEFAULT,
    lowvol_cap: float = LOW_VOL_CAP_DEFAULT,
    lowvol_share: float = LOW_VOL_SHARE_DEFAULT,
    derisk_fraction: float = DERISK_FRAC_DEFAULT,
    derisk_deadband: float = DERISK_DEADBAND_DEFAULT,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Strictly causal T+1 sparse target weights for the four ablation layers.

    A0 uses the signed v3.4.1 effective regime/budget (B1 envelope + ICE_10 15d
    timer + M2 recovery) with a **cash** defensive reservoir (no bond target).
    E1 replaces state/budget with the phase space; E2 replaces the CORE_40 split;
    E3 adds the 35%/day beta-preserving de-risk path (pro-rata over target risk
    assets in VBT space; account replays additionally canonicalize industry ETFs).
    """
    if layer not in LAYERS:
        raise ValueError(f"invalid_layer:{layer}")
    if layer == A0 and (b_eff_reg is None or b_budget is None):
        raise ValueError("a0_requires_signed_regime_series")
    if layer != A0 and phase_df is None:
        raise ValueError("e1_plus_requires_phase_series")

    cal = panels.calendar[(panels.calendar >= START) & (panels.calendar <= end)]
    adj = panels.etf_adj_close
    mask = panels.etf_tradability_mask
    cols = list(adj.columns)
    rets = adj.loc[cal].ffill().pct_change(fill_method=None).fillna(0.0)

    ctrl = DrawdownController(init_nav=1.0, mode="c3_gradual", floor_dd=0.15, cppi_m=5.0)
    out_w = pd.DataFrame(np.nan, index=panels.calendar, columns=cols, dtype=float)

    nav = 1.0
    nav_cny = 100000.0  # VBT initial cash (run_target_weights initial_cash=100000)
    cur_w = pd.Series(0.0, index=cols, dtype=float)
    prev_state_key: tuple[str, float, bool] | None = None
    prev_locked = False
    max_true_dd = 0.0
    breach_days = 0
    rebal_count = 0
    e3_derisk_days = 0
    l2_cash_days = 0

    for pos in range(len(cal) - 1):
        sig_dt = cal[pos]
        exec_dt = cal[pos + 1]
        if pos > 0:
            r_day = rets.loc[sig_dt]
            port_r = float((cur_w * r_day).sum())
            nav *= 1.0 + port_r
            # Cash residual is implicit (CASH_EQUIVALENT): divide by total portfolio
            # growth instead of renormalising ETF weights to 1, so the equity budget
            # (risk_now = sum(cur_w)) is preserved alongside implicit cash.
            cur_w = cur_w * (1.0 + r_day) / (1.0 + port_r)

        breadth = ""
        if layer == A0:
            reg_s = str(b_eff_reg.at[sig_dt])  # type: ignore[union-attr]
            style = str(regime_df.at[sig_dt, "style"])
            base_eq_budget = float(b_budget.at[sig_dt])  # type: ignore[union-attr]
        else:
            reg_s = str(phase_df.at[sig_dt, "phase_class"])  # type: ignore[union-attr]
            style = str(phase_df.at[sig_dt, "style"])  # type: ignore[union-attr]
            base_eq_budget = float(phase_df.at[sig_dt, "budget"])  # type: ignore[union-attr]
            breadth = str(phase_df.at[sig_dt, "breadth"])  # type: ignore[union-attr]

        st = ctrl.step(pos, nav, concentrated=False, base_eq_budget=base_eq_budget)
        max_true_dd = max(max_true_dd, float(st["true_dd"]))
        if st["breach"] > 0:
            breach_days += 1

        locked = bool(st["locked"])
        ice_label = "ICE_10" if layer == A0 else "ICE"
        if reg_s == ice_label and locked:
            base_eq_budget = 0.25
            reg_eff = "DEFENSIVE"
        else:
            reg_eff = reg_s

        cap = float(st["buy_cap"])
        target_eq = min(base_eq_budget, cap)

        # E2/E3 L2 lifeline: pre-registered all-cash (PROTOCOL_V1 section 6).
        l2_all_cash = bool(locked and layer in (E2, E3))
        if l2_all_cash:
            target_eq = 0.0
            l2_cash_days += 1

        nav_cny = nav * 100000.0
        held_codes = {c for c in cols if float(cur_w[c]) > 1e-4}

        e3_de_risk = False
        desired = pd.Series(0.0, index=cols, dtype=float)
        if (
            layer == E3
            and not locked
            and not l2_all_cash
            and breadth != "THRUST"
        ):
            eff_cap = min(base_eq_budget, cap)
            risk_now = float(cur_w.drop(labels=list(BOND_SET_TS), errors="ignore").sum())
            if risk_now > eff_cap + derisk_deadband + 1e-12 and risk_now > 1e-12:
                new_risk = max(0.0, risk_now - derisk_fraction * (risk_now - eff_cap))
                desired = cur_w * (new_risk / risk_now)
                e3_de_risk = True
                e3_derisk_days += 1

        if not e3_de_risk and not l2_all_cash and target_eq > 0.0:
            if layer in (A0, E1):
                # A0 CORE_40 shape, only the budget source differs.
                core_risk_target = v35.CORE_LOWVOL_W + v35.CORE_GOLD_W
                if target_eq >= core_risk_target - 1e-9:
                    lv_target = v35.CORE_LOWVOL_W
                    g_target = v35.CORE_GOLD_W
                    sat_target = target_eq - core_risk_target
                else:
                    scale_core = target_eq / max(core_risk_target, 1e-9)
                    lv_target = v35.CORE_LOWVOL_W * scale_core
                    g_target = v35.CORE_GOLD_W * scale_core
                    sat_target = 0.0

                lv_picks = _pick_upward_sticky(
                    LOW_VOL_CHAIN_TS, exec_dt, mask, adj, held_codes, count=2
                )
                if lv_picks and lv_target > 0:
                    for c in lv_picks:
                        desired[c] += lv_target / len(lv_picks)

                if g_target > 0 and bool(mask.at[exec_dt, GOLD_TS]):
                    cur_g = float(cur_w[GOLD_TS])
                    if (
                        cur_g > 1e-4
                        and abs(cur_g - g_target) < v35.GOLD_BAND_W
                        and st["ctrl_cap"] is None
                    ):
                        desired[GOLD_TS] = cur_g
                        sat_target = max(0.0, target_eq - lv_target - cur_g)
                    else:
                        desired[GOLD_TS] = g_target

                if sat_target > 0.01:
                    gro_share, val_share = _style_shares(style)
                    val_p = _pick_upward_sticky(
                        VALUE_CHAIN_TS, exec_dt, mask, adj, held_codes, count=1
                    )
                    gro_p = _pick_upward_sticky(
                        GROWTH_CHAIN_TS, exec_dt, mask, adj, held_codes, count=1
                    )
                    if val_p and gro_p:
                        desired[val_p[0]] += sat_target * val_share
                        desired[gro_p[0]] += sat_target * gro_share
                    elif val_p:
                        desired[val_p[0]] += sat_target
                    elif gro_p:
                        desired[gro_p[0]] += sat_target
            else:
                # E2 Shield / Convexity split.
                gold_target = min(gold_w, target_eq)
                e_t = max(0.0, target_eq - gold_target)
                lv_target = min(lowvol_cap, lowvol_share * e_t)
                sat_target = e_t - lv_target

                if gold_target > 0 and bool(mask.at[exec_dt, GOLD_TS]):
                    cur_g = float(cur_w[GOLD_TS])
                    if (
                        cur_g > 1e-4
                        and abs(cur_g - gold_target) < v35.GOLD_BAND_W
                        and st["ctrl_cap"] is None
                    ):
                        desired[GOLD_TS] = cur_g
                        e_t = max(0.0, target_eq - cur_g)
                        lv_target = min(lowvol_cap, lowvol_share * e_t)
                        sat_target = e_t - lv_target
                    else:
                        desired[GOLD_TS] = gold_target

                lv_picks = _pick_upward_sticky(
                    LOW_VOL_CHAIN_TS, exec_dt, mask, adj, held_codes, count=2
                )
                if lv_target > 0.005 and lv_picks:
                    if len(lv_picks) >= 2 and (lv_target / 2.0) * nav_cny >= v35.MIN_SLOT_CNY - 1e-9:
                        for c in lv_picks[:2]:
                            desired[c] += lv_target / 2.0
                    else:
                        per_pick = lv_target
                        if per_pick * nav_cny >= v35.MIN_SLOT_CNY - 1e-9:
                            desired[lv_picks[0]] += per_pick
                        else:
                            sat_target = min(e_t, sat_target + lv_target)
                elif lv_target > 0.0:
                    sat_target = min(e_t, sat_target + lv_target)

                if sat_target > 0.005:
                    gro_share, val_share = _style_shares(style)
                    val_p = _pick_upward_sticky(
                        VALUE_CHAIN_TS, exec_dt, mask, adj, held_codes, count=1
                    )
                    gro_p = _pick_upward_sticky(
                        GROWTH_CHAIN_TS, exec_dt, mask, adj, held_codes, count=1
                    )
                    if val_p and gro_p:
                        val_w = sat_target * val_share
                        gro_w = sat_target * gro_share
                        if val_w * nav_cny < v35.MIN_SLOT_CNY - 1e-9:
                            val_w, gro_w = 0.0, sat_target
                        elif gro_w * nav_cny < v35.MIN_SLOT_CNY - 1e-9:
                            val_w, gro_w = sat_target, 0.0
                        if val_w > 0.005:
                            desired[val_p[0]] += val_w
                        if gro_w > 0.005:
                            desired[gro_p[0]] += gro_w
                    elif val_p:
                        desired[val_p[0]] += sat_target
                    elif gro_p:
                        desired[gro_p[0]] += sat_target

        # Cash residual: nothing is routed to a bond reservoir (CASH_EQUIVALENT).

        state_key = (reg_eff, round(float(target_eq), 4), locked)
        state_changed = prev_state_key is None or state_key != prev_state_key
        unlocked_today = prev_locked and not locked

        cur_g = float(cur_w[GOLD_TS])
        gold_target_ref = (
            min(gold_w, target_eq) if layer in (E2, E3) else (v35.CORE_GOLD_W if target_eq >= 0.25 else 0.0)
        )
        gold_breach = (
            bool(mask.at[exec_dt, GOLD_TS])
            and gold_target_ref > 0
            and (cur_g < 1e-4 or abs(cur_g - gold_target_ref) >= v35.GOLD_BAND_W)
        )

        eq_drift = float(
            (
                desired.drop(labels=list(BOND_SET_TS), errors="ignore")
                - cur_w.drop(labels=list(BOND_SET_TS), errors="ignore")
            )
            .abs()
            .sum()
        )
        extreme_drift = eq_drift >= 0.10 or gold_breach

        if (
            pos == 0
            or state_changed
            or unlocked_today
            or bool(st["trigger"])
            or extreme_drift
            or e3_de_risk
        ):
            if (
                not e3_de_risk
                and not state_changed
                and not bool(st["trigger"])
                and st["ctrl_cap"] is None
                and not gold_breach
                and cur_g > 1e-4
                and layer in (A0, E1, E2)
            ):
                desired[GOLD_TS] = cur_g

            cand_row = pd.Series(np.nan, index=cols, dtype=float)
            for sym in cols:
                if desired[sym] > 1e-6:
                    cand_row[sym] = float(desired[sym])
                elif cur_w[sym] > 1e-6:
                    cand_row[sym] = 0.0
            out_w.loc[exec_dt] = cand_row
            cur_w = desired.copy()
            rebal_count += 1

        prev_state_key = state_key
        prev_locked = locked

    return out_w, {
        "layer": layer,
        "locks": ctrl.locks,
        "relock_loops": ctrl.relock_loops,
        "breach_days": breach_days,
        "proxy_max_true_dd": round(max_true_dd, 4),
        "rebal_events": rebal_count,
        "e3_derisk_days": e3_derisk_days,
        "l2_all_cash_days": l2_cash_days,
    }


def _eval_vbt(p: Any, prov: Any, ow: pd.DataFrame) -> pd.Series:
    prices, mask, targets_df = (f.loc[:END_DATE] for f in (p.etf_adj_close, p.etf_tradability_mask, ow))
    validate_execution_targets(targets_df, prices, mask, p.etf_lifetimes)
    rates = np.array([SUPER if c in prov.super_etf_codes else NORMAL for c in ow.columns])[None, :]
    return run_target_weights(
        prices,
        targets_df,
        fees=rates,
        slippage=VBT_SLIPPAGE,
        initial_cash=100000.0,
        metric_start=START,
        tradability_mask=mask,
        lifetimes=p.etf_lifetimes,
    ).equity.loc[START:END_DATE]


def _record_vbt(report_vbt: dict[str, Any], label: str, eq: pd.Series, meta: dict[str, Any]) -> None:
    report_vbt[label] = {
        "ctrl": meta,
        "full_2018_20261126": compute_calendar_stats(eq),
        "is_2018_2023": compute_calendar_stats(eq.loc[: data.IS_END]),
        "oos_2024_20261126": compute_calendar_stats(eq.loc[data.IS_END :]),
        "stress_2026h2": compute_calendar_stats(eq.loc[STRESS_START:]),
        "stress_gold_peak_to_trough": compute_calendar_stats(eq.loc[GOLD_CRASH_START:]),
    }


# ---------------------------------------------------------------------------
# Native RQAlpha 6.3.0 full-window chassis (5bp both-way slippage)
# ---------------------------------------------------------------------------


def _replay_chassis_v35(
    weights: pd.DataFrame,
    cash: float,
    white: tuple[str, ...] | set[str],
    tiered: bool,
    *,
    start: pd.Timestamp = START,
    end: pd.Timestamp = END_DATE,
) -> tuple[pd.Series, dict[str, Any]]:
    """Native RQAlpha 6.3.0 chassis replay with 5bp explicit both-way slippage."""
    sched = weights.loc[start:end].dropna(how="all")
    sched = sched.loc[:, sched.gt(0).any()]
    sched = sched.rename(columns=ts_to_rq)
    days: set[pd.Timestamp] = set()
    fills: list[dict[str, Any]] = []
    rejects: list[dict[str, Any]] = []
    calls: Counter[str] = Counter()
    active_ctx: dict[str, Any] = {"order": None}
    white_rq = set(map(ts_to_rq, white))

    config = build_rqalpha_config(
        str(start.date()),
        str(end.date()),
        initial_cash=cash,
        fees=SUPER,
        slippage=RQA_SLIPPAGE,
        bundle_path=data.BUNDLE_PATH_202611,
        rqalpha_major_version=6,
        partial_fill_on_insufficient_cash=True,
    )

    def on_fill(context: Any, event: Any) -> None:
        t = event.trade
        meta = active_ctx["order"] or {}
        qty = int(t.last_quantity)
        cum_qty = int(meta.get("cum_qty", 0)) + qty
        meta["cum_qty"] = cum_qty
        held_before = int(meta.get("held_before", 0))
        target_w = meta.get("target_w")
        full_liq = bool(
            t.side.name == "SELL"
            and target_w is not None
            and float(target_w) == 0.0
            and held_before > 0
            and cum_qty == held_before
        )
        fills.append(
            {
                "date": str(context.now.date()),
                "order_id": int(t.order_id),
                "code": t.order_book_id,
                "side": t.side.name,
                "price": float(t.last_price),
                "quantity": qty,
                "notional": float(t.last_price * qty),
                "commission": float(t.commission),
                "held_before": held_before,
                "target_w": float(target_w) if target_w is not None else None,
                "full_liquidation": full_liq,
            }
        )

    def on_reject(context: Any, event: Any) -> None:
        rejects.append(
            {
                "date": str(context.now.date()),
                "code": event.order_book_id,
                "reason": str(event.reason),
            }
        )

    def init(context: Any) -> None:
        from rqalpha.api import subscribe_event

        env = Environment.get_instance()
        if tiered:
            from research.batches.v3_complexity_hurdle_v2.native import TieredCosts

            env.set_transaction_cost_decider(INSTRUMENT_TYPE.ETF, TieredCosts(white_rq, env))
        subscribe_event(EVENT.TRADE, on_fill)
        subscribe_event(EVENT.ORDER_CREATION_REJECT, on_reject)

    def handle_bar(context: Any, bar_dict: Any) -> None:
        del bar_dict
        from rqalpha.api import order_target_percent

        dt = pd.Timestamp(context.now).normalize()
        if dt not in sched.index:
            return
        portfolio = context.portfolio
        targets: list[tuple[float, str, float, int]] = []
        for sym, w in sched.loc[dt].dropna().items():
            pos = portfolio.positions.get(sym)
            held_qty = int(pos.quantity) if pos is not None else 0
            cur = pos.market_value / max(portfolio.total_value, 1.0) if pos is not None else 0.0
            targets.append((float(w) - float(cur), sym, float(w), held_qty))
        targets.sort(key=lambda x: x[0])
        for _, sym, w, held_qty in targets:
            rejected_before = len(rejects)
            active_ctx["order"] = {
                "sym": sym,
                "target_w": float(w),
                "held_before": held_qty,
                "cum_qty": 0,
            }
            try:
                order = order_target_percent(sym, w)
            finally:
                active_ctx["order"] = None
            days.add(dt)
            calls["targets"] += 1
            if order is None and len(rejects) == rejected_before:
                calls["silent_zero_quantity"] += 1
            elif len(rejects) > rejected_before and "0 order quantity" in rejects[-1]["reason"]:
                calls["explicit_zero_quantity"] += 1

    analyser = run_func(init=init, handle_bar=handle_bar, config=config)["sys_analyser"]
    equity = analyser["portfolio"]["total_value"].copy()
    equity.index = pd.to_datetime(equity.index)
    planned = set(sched.index)
    audit = audit_fills(fills, white_rq, tiered)
    return equity, {
        "summary_sharpe": float(analyser["summary"]["sharpe"]),
        "summary_cagr": float(analyser["summary"]["annualized_returns"]),
        "planned_dates": sorted(str(d.date()) for d in planned),
        "order_call_dates": sorted(str(d.date()) for d in days),
        "dates_pass": planned == days,
        "order_calls": calls["targets"],
        "zero_quantity_silent": calls["silent_zero_quantity"],
        "zero_quantity_explicit": calls["explicit_zero_quantity"],
        "rejects": rejects,
        "fills": fills,
        "commission_audit": audit,
        "native_fill_count": len(analyser["trades"]),
        "fill_capture_pass": len(analyser["trades"]) == len(fills),
    }


# ---------------------------------------------------------------------------
# Unified account replay (E2 selector, cash reservoir, E3 planner)
# ---------------------------------------------------------------------------


def select_shield_convexity_account_targets(
    *,
    regime: str,
    style: str,
    budget_total: float,
    occupied_weight: float,
    features: dict[str, Any],
    held_mv: dict[str, float],
    nav: float,
    p0_ctrl_cap: float | None,
    gold_w: float = GOLD_W_DEFAULT,
    lowvol_cap: float = LOW_VOL_CAP_DEFAULT,
    lowvol_share: float = LOW_VOL_SHARE_DEFAULT,
) -> dict[str, float]:
    """E2 account target selection (RQ code space) mirroring the frozen split."""
    del regime

    def valid(c: str) -> bool:
        return c in features and pd.notna(features[c].ma20) and features[c].raw > 0

    def holdable(c: str) -> bool:
        return bool(
            held_mv.get(c, 0.0) > 0
            and c in features
            and pd.notna(features[c].raw)
            and features[c].raw > 0
        )

    def eligible(c: str) -> bool:
        return holdable(c) or valid(c)

    eff_total = max(0.0, float(budget_total))
    gold_target = min(gold_w, eff_total)
    e_t = max(0.0, eff_total - gold_target)
    lv_target = min(lowvol_cap, lowvol_share * e_t)
    sat_target = e_t - lv_target

    out: dict[str, float] = {}
    if gold_target > 0.005 and eligible(GOLD):
        cur_gold_w = held_mv.get(GOLD, 0.0) / max(nav, 1.0)
        if p0_ctrl_cap is None and cur_gold_w > 0.005:
            if (
                abs(cur_gold_w - gold_target) < v35.GOLD_BAND_W
                or abs(cur_gold_w - gold_target) * nav < v35.GOLD_MIN_TRADE_CNY
            ):
                out[GOLD] = cur_gold_w
                e_t = max(0.0, eff_total - cur_gold_w)
                lv_target = min(lowvol_cap, lowvol_share * e_t)
                sat_target = e_t - lv_target
            else:
                out[GOLD] = gold_target
        else:
            out[GOLD] = gold_target

    lv_picks = [c for c in LOW_VOL_CHAIN_RQ if eligible(c)][:2]
    if lv_target > 0.005 and lv_picks:
        if len(lv_picks) >= 2 and (lv_target / 2.0) * nav >= v35.MIN_SLOT_CNY - 1e-9:
            for c in lv_picks[:2]:
                out[c] = lv_target / 2.0
        else:
            if lv_target * nav >= v35.MIN_SLOT_CNY - 1e-9:
                out[lv_picks[0]] = lv_target
            else:
                sat_target = min(e_t, sat_target + lv_target)
    elif lv_target > 0.0:
        sat_target = min(e_t, sat_target + lv_target)

    sat_room = max(0.0, sat_target - float(occupied_weight))
    if sat_room > 0.005:
        val_chain = tuple(ts_to_rq(c) for c in VALUE_CHAIN_TS)
        gro_chain = tuple(ts_to_rq(c) for c in GROWTH_CHAIN_TS)
        val_c = next((c for c in val_chain if eligible(c)), None)
        gro_c = next((c for c in gro_chain if eligible(c)), None)
        gro_share, val_share = _style_shares(style)
        if val_c and gro_c:
            val_w = sat_room * val_share
            gro_w = sat_room * gro_share
            if val_w * nav < v35.MIN_SLOT_CNY - 1e-9:
                val_w, gro_w = 0.0, sat_room
            elif gro_w * nav < v35.MIN_SLOT_CNY - 1e-9:
                val_w, gro_w = sat_room, 0.0
            if val_w > 0.005:
                out[val_c] = val_w
            if gro_w > 0.005:
                out[gro_c] = gro_w
        elif val_c:
            out[val_c] = sat_room
        elif gro_c:
            out[gro_c] = sat_room
    return {c: w for c, w in out.items() if w > 0.01}


def _e2_sleeves(
    eff_cap: float,
    *,
    gold_w: float = GOLD_W_DEFAULT,
    lowvol_cap: float = LOW_VOL_CAP_DEFAULT,
    lowvol_share: float = LOW_VOL_SHARE_DEFAULT,
) -> tuple[float, float, float]:
    gold = min(gold_w, eff_cap)
    e_t = max(0.0, eff_cap - gold)
    lv = min(lowvol_cap, lowvol_share * e_t)
    return gold, lv, e_t - lv


def _plan_to_orders(
    *,
    plan: v35.CanonicalizationPlan,
    nav: float,
    weights: dict[str, float],
    positions: Any,
    features: dict[str, Any],
    add: Any,
    instruments: Any,
    env: Any,
    cash: float,
    white: set[str],
    eff_cap: float,
) -> None:
    """Convert E3 planner intents into pending order actions (sizing stays native)."""
    for intent in plan.intents:
        sym = ts_to_rq(intent.code)
        pos = positions.get(sym)
        if intent.side == "SELL":
            if pos is None or int(pos.quantity) <= 0:
                continue
            px = float(pos.market_value) / max(int(pos.quantity), 1)
            want = int(round_order_quantity(instruments(sym), intent.weight * nav / max(px, 1e-9)))
            qty = min(want, int(pos.sellable))
            qty = (qty // 100) * 100
            if qty <= 0:
                continue
            new_w = max(0.0, float(weights.get(sym, 0.0)) - intent.weight)
            add(
                0 if intent.reason == "DERISK_CASH" else 4,
                sym,
                intent.reason,
                "SELL",
                new_w,
                qty=qty,
            )
        else:
            feat = features.get(sym)
            if feat is None or pd.isna(feat.raw) or float(feat.raw) <= 0:
                continue
            px = float(feat.raw)
            amount = intent.weight * nav
            qty = get_amount_from_value(
                min(amount, cash * 0.996), instruments(sym), px, env, cash
            )
            minimum = 1000.0 if sym in white else 5000.0
            if qty <= 0 or qty * px < minimum:
                continue
            cur_w = float(weights.get(sym, 0.0))
            add(
                4,
                sym,
                intent.reason,
                "BUY",
                min(cur_w + intent.weight, eff_cap),
                eff_cap=eff_cap,
            )


def replay_v350_account(
    *,
    layer: str,
    days: list[str],
    market_map: dict[str, tuple[str, str, float, str]],
    features: dict[str, dict[str, Any]],
    stock_candidates: dict[str, list[Any]],
    white: set[str],
    capital: float,
    seed_positions: dict[str, float],
    group_fn: Any,
    gold_w: float = GOLD_W_DEFAULT,
    lowvol_cap: float = LOW_VOL_CAP_DEFAULT,
    lowvol_share: float = LOW_VOL_SHARE_DEFAULT,
    derisk_fraction: float = DERISK_FRAC_DEFAULT,
    derisk_deadband: float = DERISK_DEADBAND_DEFAULT,
) -> dict[str, Any]:
    """Native RQAlpha 6.3.0 unified account replay for the four v3.5 ablation layers.

    - CASH_EQUIVALENT reservoir: target bond weight is 0, no bond orders ever.
    - 5bp both-way explicit slippage on every ETF/stock fill (pre-registered).
    - E2/E3 L2 lock parks the whole account in cash (PROTOCOL_V1 section 6).
    - E3 separates the 35%/day de-risk-to-cash action from equal-notional
      industry-ETF -> no-min-5 growth-satellite canonicalization via the frozen
      ``plan_beta_preserving_canonicalization`` planner.
    """
    from rqalpha.api import history_bars, instruments, order_shares, subscribe_event

    cfg = build_rqalpha_config(
        days[0],
        days[-1],
        initial_cash=capital,
        fees=0.00025,
        slippage=RQA_SLIPPAGE,
        bundle_path=data.BUNDLE_PATH_202611,
        rqalpha_major_version=6,
    )
    cfg["mod"]["sys_accounts"] = {"stock_t1": True, "auto_switch_order_value": False}

    ctrl = DrawdownController(init_nav=capital, mode="c3_gradual", floor_dd=0.15, cppi_m=5.0)
    equity_drift_band = 0.08
    align_glide_cap = 0.35

    lookup = {d: idx for idx, d in enumerate(days)}
    pending: dict[str, dict[str, Any]] = {}
    retries: dict[str, dict[str, Any]] = {}
    armed: dict[str, bool] = {}
    stock_stops: dict[str, dict[str, Any]] = {}
    state: dict[str, Any] = {"regime": None, "budget": None, "locked": False, "active": None}
    rows: list[dict[str, Any]] = []
    fills: list[dict[str, Any]] = []
    rejects: list[dict[str, Any]] = []
    violations: list[str] = []

    def audit(ok: bool, msg: str) -> None:
        if not ok:
            violations.append(msg)

    def merge(book: dict[str, dict[str, Any]], a: dict[str, Any]) -> None:
        old = book.get(a["code"])
        if old is None:
            book[a["code"]] = a
        elif a["side"] == "SELL" and old["side"] == "SELL" and a["p"] == 4 and old["p"] == 0:
            merged = dict(old)
            merged["w"] = a["w"]
            merged["qty"] = a["qty"]
            merged["sell_est"] = max(old.get("sell_est", 0), a.get("sell_est", 0))
            if a["reason"] not in str(old["reason"]):
                merged["reason"] = f"{old['reason']}+{a['reason']}"
            book[a["code"]] = merged
        elif (a["p"], -a.get("sell_est", 0)) < (old["p"], -old.get("sell_est", 0)):
            book[a["code"]] = a

    def on_trade(ctx: Any, ev: Any) -> None:
        a = state["active"]
        t = ev.trade
        d = str(ctx.now.date())
        if not a or t.order_book_id != a["code"]:
            violations.append(f"unattributed trade {d} {t.order_book_id}")
            return
        q, px = int(t.last_quantity), float(t.last_price)
        other = float(t.transaction_cost - t.commission - t.tax)
        fills.append(
            {
                "date": d,
                "signal": a["signal"],
                "code": t.order_book_id,
                "side": t.side.name,
                "price": px,
                "open": a["open"],
                "qty": q,
                "order": int(t.order_id),
                "reason": a["reason"],
                "stage": a["p"],
                "commission": float(t.commission),
                "tax": float(t.tax),
                "other": other,
                "notional": px * q,
                "stock_slip_5bp": 0.0,
                "group": group_fn(t.order_book_id),
            }
        )
        # 5bp explicit RQAlpha slippage: fills sit within the configured band of open.
        audit(
            abs(px - a["open"]) <= max(a["open"], 1e-9) * RQA_SLIPPAGE + 1e-6,
            f"non-opening fill {d}",
        )
        audit(t.side.name == a["side"], f"wrong side {d}")
        audit(
            q % 100 == 0 or (a["side"] == "SELL" and a["requested"] == a["held"]),
            f"illegal odd lot {d} {t.order_book_id} {q}",
        )
        a["filled"] += q
        audit(a["side"] != "SELL" or a["filled"] <= a["sellable"], f"T+1 violation {d}")
        if asset_group(t.order_book_id) == "stock":
            if a["side"] == "BUY":
                stock_stops[t.order_book_id] = {
                    "stop_pct": float(a.get("stop_pct", 0.08)),
                    "entry_date": d,
                    "entry_px": px,
                }
            elif a["side"] == "SELL" and ctx.portfolio.positions[t.order_book_id].quantity == 0:
                stock_stops.pop(t.order_book_id, None)

    def on_reject(ctx: Any, ev: Any) -> None:
        rejects.append(
            {"date": str(ctx.now.date()), "code": ev.order_book_id, "reason": str(ev.reason)}
        )

    def init(ctx: Any) -> None:
        env = Environment.get_instance()
        fees = TieredFees(env, white)
        for typ in (INSTRUMENT_TYPE.CS, INSTRUMENT_TYPE.ETF):
            env.set_transaction_cost_decider(typ, fees)
        subscribe_event(EVENT.TRADE, on_trade)
        subscribe_event(EVENT.ORDER_CREATION_REJECT, on_reject)

    def open_auction(ctx: Any, bars: Any) -> None:
        d = str(ctx.now.date())
        i = lookup[d]
        env = Environment.get_instance()
        if i == 0:
            for code, wt in sorted(seed_positions.items()):
                if wt <= 1e-9:
                    continue
                pending[code] = {
                    "signal": "INITIAL",
                    "code": code,
                    "p": 2,
                    "reason": "SEED",
                    "side": "BUY",
                    "w": float(wt),
                    "qty": None,
                }
        for a in sorted(pending.values(), key=lambda x: (x["p"], x["side"] == "BUY", x["code"])):
            sym, buy = a["code"], a["side"] == "BUY"
            record = dict(a, date=d, filled=0, requested=0, status=None)
            instrument = instruments(sym)
            pos = ctx.portfolio.positions[sym]
            held, sellable = int(pos.quantity), int(pos.sellable)
            record.update(held=held, sellable=sellable)
            bar = bars[sym]
            px = float(bar.open)
            record["open"] = px if isfinite(px) else None
            is_stock = asset_group(sym) == "stock"

            why = opening_block(
                px,
                bar.limit_up if buy else bar.limit_down,
                buy,
                not instrument.active_at(ctx.now) or env.data_proxy.is_suspended(sym, ctx.now.date()),
            )
            if not why and buy and is_stock:
                prev_c = float(bar.prev_close)
                if isfinite(prev_c) and prev_c > 0 and px > prev_c * 1.02:
                    why = "GAP_GT_2PCT"

            requested = 0
            if not why:
                nav, cash = float(ctx.portfolio.total_value), float(ctx.portfolio.cash)
                if buy:
                    if is_stock:
                        stop_pct = float(a.get("stop_pct", 0.08))
                        risk_per_share = max(px * stop_pct, px * 0.02)
                        eq_now = sum(
                            p.market_value
                            for s, p in ctx.portfolio.positions.items()
                            if p.quantity > 0 and s not in BOND_SET_RQ
                        )
                        room_amt = max(0.0, float(a["budget"]) * nav - eq_now)
                        cap_val = min(
                            (nav * 0.013) / risk_per_share * px,
                            nav * 0.18,
                            room_amt,
                            cash * 0.996,
                        )
                        requested = get_amount_from_value(cap_val, instrument, px, env, cash)
                        minimum = 8000.0
                    else:
                        amount = min(max(0.0, a["w"] * nav - held * px), cash * 0.996)
                        if a["signal"] != "INITIAL" and sym not in BOND_SET_RQ and a.get("eff_cap") is not None:
                            eq_now = sum(
                                p.market_value
                                for s, p in ctx.portfolio.positions.items()
                                if p.quantity > 0 and s not in BOND_SET_RQ
                            )
                            eq_room = max(0.0, nav * float(a["eff_cap"]) - eq_now)
                            amount = min(amount, eq_room)
                        requested = get_amount_from_value(amount, instrument, px, env, cash)
                        minimum = 1000.0 if sym in white else 5000.0
                    why = (
                        "LOT_OR_CASH"
                        if requested == 0
                        else ("BELOW_MINIMUM" if requested * px < minimum else None)
                    )
                else:
                    if a["qty"] is not None:
                        desired = min(held, a["qty"])
                    elif a["w"] == 0:
                        desired = held
                    else:
                        desired = int(
                            round_order_quantity(instrument, max(0.0, held - a["w"] * nav / px))
                        )
                    requested = min(desired, sellable)
                    if not requested:
                        why = "T1_DEFER" if desired > 0 else "NO_SELL_DELTA"

            if not why:
                record["requested"] = requested
                state["active"] = record
                try:
                    o = order_shares(sym, requested if buy else -requested)
                finally:
                    state["active"] = None
                record["status"] = o.status.name if o is not None else "NO_ORDER"
                if not buy and record["filled"] < desired:
                    rem_sell = desired - record["filled"]
                    retries[sym] = dict(a, qty=rem_sell, w=None, sell_est=rem_sell)
                if not buy and record["filled"] == held:
                    armed.pop(sym, None)
                    stock_stops.pop(sym, None)
            else:
                record["status"] = why
                if not buy and held and why != "NO_SELL_DELTA":
                    retries[sym] = a.copy()
        pending.clear()

    def close(ctx: Any, bars: Any) -> None:
        d = str(ctx.now.date())
        i = lookup[d]
        nav, cash = float(ctx.portfolio.total_value), float(ctx.portfolio.cash)
        pp = ctx.portfolio.positions
        held = {s: pp[s] for s in pp if pp[s].quantity > 0}
        w = {s: float(p.market_value / nav) for s, p in held.items()}
        held_mv = {s: float(p.market_value) for s, p in held.items()}
        pnl: Counter[str] = Counter()
        for s in pp:
            pnl[group_fn(s)] += float(pp[s].daily_pnl)

        regime, style, eq_budget, breadth = market_map[d]
        risk_row = ctrl.step(i, nav, concentrated=False, base_eq_budget=eq_budget)
        locked, l1 = bool(risk_row["locked"]), bool(risk_row["l1"])
        if regime in ("ICE_10", "ICE") and locked:
            regime_eff = "DEFENSIVE"
            eq_budget_eff = 0.25
        else:
            regime_eff = regime
            eq_budget_eff = eq_budget

        f = features[d]
        risk_w = sum(wt for s, wt in w.items() if s not in BOND_SET_RQ)
        rows.append(
            {
                "date": d,
                "nav": nav,
                "net_nav_after_5bp_stock_slip": nav,
                "cash": cash,
                "weights": w,
                "risk": risk_w,
                "regime": regime_eff,
                "pnl": dict(pnl),
                **risk_row,
            }
        )
        for a in retries.values():
            merge(pending, dict(a, signal=d, original_signal=a.get("original_signal", a["signal"])))
        retries.clear()

        def add(
            p_prio: int,
            sym: str,
            reason: str,
            side: str,
            weight: float | None = None,
            qty: int | None = None,
            **extra: Any,
        ) -> None:
            sell_est = (
                (
                    qty
                    if qty is not None
                    else int(
                        held[sym].quantity
                        * max(0.0, 1.0 - (weight or 0.0) / max(w.get(sym, 1e-9), 1e-9))
                    )
                )
                if side == "SELL"
                else 0
            )
            merge(
                pending,
                {
                    "signal": d,
                    "code": sym,
                    "p": p_prio,
                    "reason": reason,
                    "side": side,
                    "w": weight,
                    "qty": qty,
                    "sell_est": sell_est,
                    **extra,
                },
            )

        held_risk_etfs = [s for s in held if s not in BOND_SET_RQ and asset_group(s) != "stock"]
        selector = select_core40_account_targets if layer in (A0, E1) else select_shield_convexity_account_targets
        selector_kwargs: dict[str, Any] = {}
        if layer in (E2, E3):
            selector_kwargs = {
                "gold_w": gold_w,
                "lowvol_cap": lowvol_cap,
                "lowvol_share": lowvol_share,
            }

        provisional_t = selector(
            regime=regime_eff,
            style=style,
            budget_total=eq_budget_eff,
            occupied_weight=0.0,
            features=f,
            held_mv=held_mv,
            nav=nav,
            p0_ctrl_cap=risk_row["ctrl_cap"],
            **selector_kwargs,
        )
        non_target_etfs = [s for s in held_risk_etfs if s not in provisional_t]

        p0_sold_by_sym: dict[str, float] = {}
        skip_p4 = False
        l2_all_cash = bool(locked and layer in (E2, E3))
        if l2_all_cash:
            for s in [*held_risk_etfs, *[x for x in held if asset_group(x) == "stock"]]:
                if w.get(s, 0.0) > 1e-9:
                    add(0, s, "L2_CASH", "SELL", 0.0)
        elif layer == E3:
            eff_cap = min(float(risk_row["buy_cap"]), float(eq_budget_eff))
            gold_t, lv_t, sat_t = _e2_sleeves(
                eff_cap, gold_w=gold_w, lowvol_cap=lowvol_cap, lowvol_share=lowvol_share
            )
            growth_share, _ = _style_shares(style)
            holdings_ts: dict[str, float] = {}
            sellable_ts: dict[str, float] = {}
            market_ts: dict[str, dict[str, Any]] = {}
            for s, p in held.items():
                if s in BOND_SET_RQ:
                    continue
                ts = rq_to_ts(s)
                px_s = float(p.market_value) / max(int(p.quantity), 1)
                holdings_ts[ts] = w[s]
                sellable_ts[ts] = min(int(p.quantity), int(p.sellable)) * px_s / nav
                info: dict[str, Any] = {
                    "price": px_s,
                    "ma20": None,
                    "buy_blocked": False,
                }
                feat = f.get(s)
                if feat is not None and pd.notna(feat.raw):
                    info["price"] = float(feat.raw)
                    info["ma20"] = float(feat.ma20) if pd.notna(feat.ma20) else None
                if asset_group(s) == "stock":
                    info["asset_type"] = "STOCK"
                market_ts[ts] = info
            for c in (
                *v35.BETA_GROWTH_CHAIN_TS,
                *v35.LOW_VOL_CHAIN_TS,
                *v35.VALUE_CHAIN_TS,
                *v35.GROWTH_CHAIN_TS,
                v35.GOLD_TS,
            ):
                rq_c = ts_to_rq(c)
                feat = f.get(rq_c)
                if feat is None or pd.isna(feat.raw) or pd.isna(feat.ma20):
                    # PIT: a target needs >= 20 listed bars (ma20) before a positive
                    # weight / buy is executable.
                    continue
                market_ts[c] = {
                    "price": float(feat.raw),
                    "ma20": float(feat.ma20),
                    "buy_blocked": False,
                }
            plan = v35.plan_beta_preserving_canonicalization(
                nav=nav,
                risk_w=risk_w,
                eff_cap=eff_cap,
                breadth_state=breadth,  # type: ignore[arg-type]
                holdings=holdings_ts,
                market=market_ts,
                growth_target_w=sat_t * growth_share,
                sellable_weights=sellable_ts,
                deadband=derisk_deadband,
                derisk_fraction=derisk_fraction,
            )
            _plan_to_orders(
                plan=plan,
                nav=nav,
                weights=w,
                positions=held,
                features=f,
                add=add,
                instruments=instruments,
                env=Environment.get_instance(),
                cash=cash,
                white=white,
                eff_cap=eff_cap,
            )
            skip_p4 = plan.mode == "DERISK"
        else:
            # Signed v3.4.1 P0 immediate trim to ctrl_cap (A0/E1/E2).
            cc = risk_row["ctrl_cap"]
            if cc is not None and risk_w > float(cc) + 0.02 and risk_w > 1e-6:
                need_cut_w = risk_w - float(cc)
                nt_w = sum(w[s] for s in non_target_etfs)
                if nt_w > 1e-6 and need_cut_w > 1e-6:
                    cut_nt = min(nt_w, need_cut_w)
                    keep_nt_ratio = max(0.0, 1.0 - cut_nt / nt_w)
                    for s in non_target_etfs:
                        new_ws = w[s] * keep_nt_ratio
                        if new_ws < 0.02:
                            new_ws = 0.0
                        if new_ws < w[s] - 1e-9:
                            add(0, s, "CTRL_REDUCE_LEGACY", "SELL", new_ws)
                            p0_sold_by_sym[s] = w[s] - new_ws
                    need_cut_w = max(0.0, risk_w - float(cc) - sum(p0_sold_by_sym.values()))
                rem_risk = [s for s in held if s not in BOND_SET_RQ and s not in non_target_etfs]
                rem_w = sum(w[s] for s in rem_risk)
                if need_cut_w > 1e-6 and rem_w > 1e-6:
                    keep_ratio = max(0.0, 1.0 - need_cut_w / rem_w)
                    for s in rem_risk:
                        new_ws = w[s] * keep_ratio
                        add(0, s, "CTRL_REDUCE", "SELL", new_ws)
                        p0_sold_by_sym[s] = w[s] - new_ws
        p0_sold_w = sum(p0_sold_by_sym.values())

        # P1 exits (strictly STOCK_BP1 only, ETF P1 dormant per v3.3.1).
        active_stocks: set[str] = set()
        from research.batches.v3_account_replay_v2.policy import exit_reason

        for s, p in held.items():
            if s in BOND_SET_RQ:
                continue
            if asset_group(s) == "stock":
                active_stocks.add(s)
                bar = bars[s]
                c_close = float(bar.close)
                if not isfinite(c_close) or c_close <= 0:
                    continue
                h20 = history_bars(s, 20, "1d", "close")
                h10 = history_bars(s, 10, "1d", "close")
                ma20 = float(np.mean(h20)) if h20 is not None and len(h20) == 20 else float("nan")
                ma10 = float(np.mean(h10)) if h10 is not None and len(h10) == 10 else float("nan")
                meta = stock_stops.get(s, {"stop_pct": 0.08, "entry_px": float(p.avg_price)})
                cost = float(p.avg_price) if isfinite(p.avg_price) and p.avg_price > 0 else meta["entry_px"]
                armed[s], why = exit_reason(
                    c_close,
                    cost,
                    ma20,
                    ma10,
                    armed.get(s, False),
                    l1,
                    stock=True,
                    structural_stop=cost * (1.0 - float(meta["stop_pct"])),
                )
                if why:
                    add(1, s, why, "SELL", 0.0)

        # P3 BP1 stocks (>=100k, non-concentrated, OFFENSIVE/STRUCTURAL).
        nt_total_w = sum(w[s] for s in non_target_etfs)
        bp1_permitted = nav >= 100000.0 and nt_total_w <= 0.30
        stock_buy_budget = 0.0
        kept_stocks = {s for s in active_stocks if pending.get(s, {}).get("side") != "SELL"}
        current_stock_w = sum(w[s] for s in kept_stocks)
        slots_left = max(0, 2 - len(active_stocks))
        eff_cap = float(risk_row["buy_cap"])
        if (
            bp1_permitted
            and regime_eff in ("OFFENSIVE", "STRUCTURAL")
            and not locked
            and not l1
            and slots_left > 0
        ):
            eff_eq_cap = min(eff_cap, eq_budget_eff)
            total_avail = max(0.0, eff_eq_cap - 0.25 - nt_total_w - current_stock_w)
            for cand in stock_candidates.get(d, []):
                if slots_left <= 0 or total_avail < 0.08:
                    break
                ob = cand.order_book_id
                if ob in held or ob in pending:
                    continue
                stop_pct = min(0.08, max(0.025, 1.0 - cand.hard_stop_raw / cand.ref_close_raw))
                est_w = min(0.013 / max(stop_pct, 0.02), 0.18, total_avail)
                if est_w * nav < 8000.0:
                    continue
                add(3, ob, "BP1_ENTRY", "BUY", est_w, None, stop_pct=stop_pct, budget=eq_budget_eff)
                stock_buy_budget += est_w
                total_avail -= est_w
                slots_left -= 1

        # P4 declarative alignment with REGIME_ONLY low-turnover gate.
        planned_equity_buy_amt = sum(
            max(0.0, (a.get("w") or 0.0) * nav - (held[a["code"]].market_value if a["code"] in held else 0.0))
            for a in pending.values()
            if a["side"] == "BUY" and a["code"] not in BOND_SET_RQ
        )

        if not locked and not skip_p4:
            reg_or_budget_changed = (regime_eff != state["regime"]) or (
                state["budget"] is None or abs(eq_budget_eff - float(state["budget"])) > 1e-6
            )
            unlocked_today = bool(state["locked"] and not locked)
            p0_triggered = bool(risk_row["trigger"] or p0_sold_w > 0)

            post_p0_w = {s: max(0.0, w[s] - p0_sold_by_sym.get(s, 0.0)) for s in held_risk_etfs}
            nt_p0_sold = sum(p0_sold_by_sym.get(s, 0.0) for s in non_target_etfs)
            nt_glide_sell = (
                nt_total_w
                if nt_total_w <= align_glide_cap + 0.02
                else max(align_glide_cap, nt_total_w - align_glide_cap)
            )
            nt_carryover = max(0.0, nt_total_w - max(nt_p0_sold, nt_glide_sell))
            occupied_for_targets = current_stock_w + stock_buy_budget + nt_carryover

            raw_t = selector(
                regime=regime_eff,
                style=style,
                budget_total=min(eff_cap, eq_budget_eff),
                occupied_weight=occupied_for_targets,
                features=f,
                held_mv=held_mv,
                nav=nav,
                p0_ctrl_cap=risk_row["ctrl_cap"],
                **selector_kwargs,
            )
            tot_raw = sum(raw_t.values())
            max_new_eq = max(0.0, eff_cap - occupied_for_targets)
            scale = min(1.0, max_new_eq / tot_raw) if tot_raw > 1e-9 else 1.0
            scaled_t = {k: v * scale for k, v in raw_t.items() if v * scale > 0.01}

            pre_p0_excess = {s: max(0.0, w[s] - scaled_t.get(s, 0.0)) for s in held_risk_etfs}
            total_excess = sum(pre_p0_excess.values())
            desired_glide_sell = (
                total_excess
                if total_excess <= align_glide_cap + 0.02
                else max(align_glide_cap, total_excess - align_glide_cap)
            )
            rem_p3_sell = max(0.0, desired_glide_sell - p0_sold_w)

            post_p0_excess = {s: max(0.0, post_p0_w[s] - scaled_t.get(s, 0.0)) for s in held_risk_etfs}
            p3_sell_target_w: dict[str, float] = {}
            if rem_p3_sell > 1e-6:
                nt_over = [s for s in non_target_etfs if post_p0_excess[s] > 1e-6]
                ov_target = [
                    s for s in held_risk_etfs if s not in non_target_etfs and post_p0_excess[s] > 1e-6
                ]
                for group_syms in (nt_over, ov_target):
                    grp_ex = sum(post_p0_excess[s] for s in group_syms)
                    if grp_ex <= 1e-9 or rem_p3_sell <= 1e-9:
                        continue
                    sell_from_grp = min(grp_ex, rem_p3_sell)
                    ratio = sell_from_grp / grp_ex
                    for s in group_syms:
                        cut = post_p0_excess[s] * ratio
                        new_ws = max(0.0, post_p0_w[s] - cut)
                        if s in non_target_etfs and new_ws < 0.02:
                            new_ws = 0.0
                        p3_sell_target_w[s] = new_ws
                    rem_p3_sell = max(0.0, rem_p3_sell - sell_from_grp)

            post_sell_nt_w = sum(p3_sell_target_w.get(s, post_p0_w[s]) for s in non_target_etfs)
            occupied_final = current_stock_w + stock_buy_budget + post_sell_nt_w
            target_eq_total = max(
                occupied_final, min(eff_cap, occupied_final + sum(scaled_t.values()))
            )
            max_target_drift = max(
                (abs(scaled_t[s] - post_p0_w.get(s, 0.0)) for s in scaled_t),
                default=0.0,
            )
            has_non_target_risk = any(w[s] > 1e-6 for s in non_target_etfs)

            align_due = (
                has_non_target_risk
                or reg_or_budget_changed
                or unlocked_today
                or p0_triggered
                or max_target_drift >= equity_drift_band
            )

            if align_due:
                for s, new_ws in sorted(p3_sell_target_w.items()):
                    if new_ws < post_p0_w[s] - 1e-9:
                        if (
                            s == GOLD
                            and new_ws > 1e-6
                            and (post_p0_w[s] - new_ws) * nav < 5000.0
                        ):
                            continue
                        reason = (
                            "REGIME_ALIGN_EXIT"
                            if new_ws <= 1e-9
                            else ("REGIME_ALIGN_GLIDE" if s in non_target_etfs else "ALIGN")
                        )
                        add(4, s, reason, "SELL", new_ws, eff_cap=eff_cap)

                buy_headroom = max(
                    0.0,
                    eff_cap
                    - occupied_final
                    - sum(post_p0_w.get(s, 0.0) for s in scaled_t),
                )
                for s in sorted(scaled_t):
                    if s in p3_sell_target_w or s in p0_sold_by_sym or s in pending:
                        continue
                    wt = scaled_t[s]
                    cur_s = w.get(s, 0.0)
                    diff = wt - cur_s
                    if diff <= 1e-6:
                        continue
                    if (
                        cur_s > 0
                        and not (reg_or_budget_changed or unlocked_today or p0_triggered)
                        and diff < equity_drift_band
                    ):
                        continue
                    if diff * nav < (1000.0 if s in white else 5000.0):
                        continue
                    if buy_headroom <= 1e-6:
                        continue
                    eff_wt = min(wt, cur_s + buy_headroom)
                    eff_diff = eff_wt - cur_s
                    if eff_diff * nav < (1000.0 if s in white else 5000.0):
                        continue
                    add(4, s, "ALIGN", "BUY", eff_wt, regime=regime_eff, eff_cap=eff_cap)
                    planned_equity_buy_amt += eff_diff * nav
                    buy_headroom = max(0.0, buy_headroom - eff_diff)

        est_sell_cash = sum(
            a["sell_est"] * (held[a["code"]].market_value / max(held[a["code"]].quantity, 1))
            for a in pending.values()
            if a["side"] == "SELL" and a["code"] in held
        )
        shortfall = planned_equity_buy_amt * 1.01 - (cash + est_sell_cash)
        if shortfall >= 5000.0:
            for b in sorted(b for b in held if b in BOND_SET_RQ):
                if shortfall < 1000.0:
                    break
                if b in pending and pending[b]["side"] == "SELL":
                    continue
                b_mv = float(held[b].market_value)
                px_b = b_mv / max(held[b].quantity, 1)
                raw_lots = min(held[b].quantity // 100, np.ceil(shortfall / px_b / 100.0))
                sell_lots = int(raw_lots) * 100
                if sell_lots >= 100 and sell_lots * px_b >= 5000.0:
                    add(3, b, "BOND_FUNDING", "SELL", qty=sell_lots)
                    shortfall -= sell_lots * px_b

        state.update(regime=regime_eff, budget=eq_budget_eff, locked=locked)

    a = run_func(init=init, open_auction=open_auction, handle_bar=close, config=cfg)["sys_analyser"]
    eq_raw = a["portfolio"]["total_value"]
    eq_net = pd.Series(
        [r["net_nav_after_5bp_stock_slip"] for r in rows],
        index=pd.to_datetime([r["date"] for r in rows]),
        dtype=float,
    )
    audit([str(d)[:10] for d in eq_raw.index] == days == [r["date"] for r in rows], "calendar")
    audit(len(a.get("trades", [])) == len(fills), "analyser vs trade count")
    pnl_attr: defaultdict[str, float] = defaultdict(float)
    for r in rows:
        for k, v in r["pnl"].items():
            pnl_attr[k] += float(v)
    bp1_sleeve = compute_roundtrip_stats(fills, group_fn)["by_sleeve"].get("stock_bp1", {})
    return {
        "metrics": compute_calendar_stats(eq_net),
        "raw_metrics": compute_calendar_stats(eq_raw),
        "roundtrips": compute_roundtrip_stats(fills, group_fn),
        "true_max_dd": float(max(r["true_dd"] for r in rows)),
        "breach_days": int(sum(1 for r in rows if r["breach"] > 0)),
        "locks": int(ctrl.locks),
        "relock_loops": int(ctrl.relock_loops),
        "commission_yuan": round(sum(f["commission"] for f in fills), 2),
        "tax_yuan": round(sum(f["tax"] for f in fills), 2),
        "explicit_stock_slip_yuan": 0.0,
        "total_friction_yuan": round(
            sum(f["commission"] + f["tax"] + f["other"] for f in fills), 2
        ),
        "fill_count": len(fills),
        "pnl_attribution": {k: round(v, 2) for k, v in sorted(pnl_attr.items())},
        "bp1_summary": {
            "closed_trades": int(bp1_sleeve.get("closed_trades", 0)),
            "pnl_yuan": float(pnl_attr.get("stock_bp1", 0.0)),
            "realized_pnl_yuan": float(bp1_sleeve.get("total_realized_pnl_yuan", 0.0)),
        },
        "reject_count": len(rejects),
        "violation_count": len(violations),
        "violations": violations,
        "nav_series": {str(k.date()): float(v) for k, v in eq_net.items()},
    }


# ---------------------------------------------------------------------------
# Real-holdings V-reversal slice helpers
# ---------------------------------------------------------------------------


def load_real_holdings_snapshot() -> dict[str, Any]:
    """Read the owner-confirmed real-main baseline snapshot (strictly read-only)."""
    if not REAL_DB.is_file():
        raise FileNotFoundError(f"missing_real_holdings_db:{REAL_DB}")
    conn = sqlite3.connect(f"file:{REAL_DB}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        row = cur.execute(
            "SELECT snapshot_id, as_of, source, is_current, is_current_confirmed_by,"
            " total_assets_cents, securities_mv_cents, cash_cents"
            " FROM account_snapshot WHERE snapshot_id = ?",
            (REAL_SNAPSHOT_ID,),
        ).fetchone()
        if row is None:
            raise ValueError(f"real_holdings_snapshot_not_found:{REAL_SNAPSHOT_ID}")
        snap = {
            "snapshot_id": row[0],
            "as_of": row[1],
            "source": row[2],
            "is_current": int(row[3]),
            "confirmed_by": row[4],
            "total_assets_cny": float(row[5]) / 100.0,
            "securities_mv_cny": float(row[6]) / 100.0,
            "cash_cny": float(row[7]) / 100.0,
        }
        positions = cur.execute(
            "SELECT ts_code, name, quantity, ref_price_milli, market_value_cents"
            " FROM position WHERE snapshot_id = ? ORDER BY ts_code",
            (REAL_SNAPSHOT_ID,),
        ).fetchall()
        snap["positions"] = [
            {
                "ts_code": p[0],
                "name": p[1],
                "quantity": int(p[2]),
                "ref_price_cny": float(p[3]) / 1000.0,
                "market_value_cny": float(p[4]) / 100.0,
                "weight_of_total": float(p[4]) / 100.0 / snap["total_assets_cny"],
            }
            for p in positions
        ]
    finally:
        conn.close()
    return snap


def build_real_seed(
    panels: Any, days: list[str], snapshot: dict[str, Any]
) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
    """Static real weights with PIT lifetime filter; unlisted/untradable weights park in cash."""
    start = pd.Timestamp(days[0])
    applied: dict[str, float] = {}
    dropped: dict[str, dict[str, Any]] = {}
    for pos in snapshot["positions"]:
        code = str(pos["ts_code"])
        weight = float(pos["weight_of_total"])
        if code not in panels.etf_adj_close.columns:
            dropped[code] = {"weight": weight, "reason": "NOT_IN_PANEL"}
            continue
        if start not in panels.etf_tradability_mask.index or not bool(
            panels.etf_tradability_mask.at[start, code]
        ):
            dropped[code] = {"weight": weight, "reason": "PRE_LISTING_OR_SUSPENDED"}
            continue
        applied[ts_to_rq(code)] = weight
    return applied, dropped


def _leg_return(eq: pd.Series, leg_start: pd.Timestamp, leg_end: pd.Timestamp) -> float:
    base = eq.loc[: leg_start - pd.Timedelta(days=1)]
    leg = eq.loc[:leg_end]
    if base.empty or leg.empty:
        return float("nan")
    return float(leg.iloc[-1] / base.iloc[-1] - 1.0)


# ---------------------------------------------------------------------------
# Multiple testing helpers
# ---------------------------------------------------------------------------


def _compute_dual_multiple_testing_v315(
    distinct_eqs: dict[str, pd.Series],
    all_with_perturb_eqs: dict[str, pd.Series],
    candidate_key: str,
) -> dict[str, Any]:
    """DSR with cumulative N_cum=65 and dual-scope CSCV PBO (S=16)."""
    from research.ashare.exp_v3_14_backtest import compute_dual_multiple_testing

    return compute_dual_multiple_testing(
        distinct_eqs,
        all_with_perturb_eqs,
        candidate_key,
        n_trials_exp14=N_NEW_PRIMITIVES + len(PLATEAU_SPECS),
        n_trials_cumulative=N_CUM,
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    started_ts = time.monotonic()
    t0 = utc()
    _patch_bundle_paths()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "experiment": "EXP_V3_15_V350_ORTHOGONAL",
        "protocol": "research/batches/exp_v3_15_v350_orthogonal/PROTOCOL_V1.md",
        "started": t0,
        "bundle_path": str(data.BUNDLE_PATH_202611),
        "runner_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "versions": {k: version(k) for k in ("rqalpha", "vectorbt")},
        "slippage": {"vbt_per_side": VBT_SLIPPAGE, "rqalpha_per_side": RQA_SLIPPAGE},
        "execution_model": {
            "vbt": {
                "A0_V341_CASH": "EXACT_TARGET_WEIGHTS",
                "E1_PHASE_SPACE": "EXACT_TARGET_WEIGHTS",
                "E2_SHIELD_CONVEXITY": "EXACT_TARGET_WEIGHTS",
                "E3_BETA_PRESERVING": (
                    "VBT_APPROX_INDUSTRY_FREE_SEED: the VBT seed holds only target risk ETFs, so "
                    "there is no non-target industry ETF to canonicalize and the de-risk ordering "
                    "degenerates to pro-rata target-risk sales; E3 is judged on the native RQAlpha "
                    "69k chassis and the 6 unified accounts (G7), which implement the frozen "
                    "industry -> non-target -> target ordering and equal-notional canonicalization."
                ),
            },
            "chassis_rqa": "NATIVE_RQALPHA_6_3_0_5BP",
            "unified_accounts": "NATIVE_RQALPHA_6_3_0_5BP_EXACT_E3_PLAN",
        },
        "vbt": {},
        "chassis_rqa": {},
        "account_replay": {},
        "real_holdings_v_reversal": {},
        "loyo": {},
        "walk_forward": {},
        "plateau": {},
        "multiple_testing": {},
        "gates": {},
        "timing": {},
    }

    phase_t = time.monotonic()
    prov = data.verify_v3_202611_provenance(verify_content=True)
    report["snapshot_id"] = prov.snapshot_id
    report["snapshot_hashes"] = {
        "dataset_hashes": dict(prov.dataset_hashes),
        "aux_hashes": dict(prov.aux_hashes),
        "whitelist_sha256": prov.whitelist_sha256,
    }
    report["super_etf_count"] = len(prov.super_etf_codes)
    p = data.load_stitched_panels_202611(prov, end=END_DATE, extra_etfs=EXTRA_HOLDING_ETFS)
    reg = data.compute_v3_regime_series_202611(prov, p.index_close, p.calendar, use_cache=True)
    pit_df = load_v34_pit_signals(p.calendar)
    b1_series = compute_b1_series(pit_df, p.calendar)
    phase_base = compute_phase_space_series(p, reg)

    b_eff_reg, b_budget, b1_from_b_arm, _ = compute_b_arm_regimes(
        p, reg, pit_df, use_b1_envelope=True, use_b2_tilt=False
    )
    if not b1_series.equals(b1_from_b_arm):
        raise AssertionError("b1_series_mismatch_vs_signed_account_pipeline")
    phase_default = attach_b1_budgets(phase_base, b1_series)
    _selftest_phase_reference(phase_default, b1_series, reg, p)

    report["phase_space"] = {
        "breadth_days": {k: int(v) for k, v in phase_default["breadth"].value_counts().items()},
        "phase_class_days": {
            k: int(v) for k, v in phase_default["phase_class"].value_counts().items()
        },
        "b1_days": {k: int(v) for k, v in b1_series.value_counts().items()},
        "thrust_days_by_year": {
            str(k): int(v)
            for k, v in phase_default[phase_default["breadth"] == "THRUST"]
            .groupby(phase_default[phase_default["breadth"] == "THRUST"].index.year)
            .size()
            .items()
        },
        "ice_days_by_year": {
            str(k): int(v)
            for k, v in phase_default[phase_default["breadth"] == "ICE"]
            .groupby(phase_default[phase_default["breadth"] == "ICE"].index.year)
            .size()
            .items()
        },
    }
    report["timing"]["data_and_phase_sec"] = round(time.monotonic() - phase_t, 2)

    sector_pool_ts = load_sector_pioneer_pool()
    group_fn = make_group_fn(sector_pool_ts)

    # 1) VBT full window for all four arms.
    vbt_t = time.monotonic()
    vbt_eq: dict[str, pd.Series] = {}
    arm_weights: dict[str, pd.DataFrame] = {}
    for layer in LAYERS:
        ow, meta = build_v350_chassis_weights(
            p,
            reg,
            layer=layer,
            phase_df=phase_default,
            b_eff_reg=b_eff_reg,
            b_budget=b_budget,
            end=END_DATE,
        )
        arm_weights[layer] = ow
        eq = _eval_vbt(p, prov, ow)
        vbt_eq[layer] = eq
        _record_vbt(report["vbt"], layer, eq, meta)
        sys.stdout.write(f"{utc()} vbt {layer} done\n")
        sys.stdout.flush()
    report["timing"]["vbt_sec"] = round(time.monotonic() - vbt_t, 2)

    # 2) Native RQAlpha 6.3.0 full-window chassis @ 69k / 100k.
    chassis_t = time.monotonic()
    rqa_chassis_eq: dict[str, pd.Series] = {}
    for layer in LAYERS:
        for cash in CASH:
            key = f"{layer}_{cash}"
            sys.stdout.write(f"{utc()} chassis {key}\n")
            sys.stdout.flush()
            eq, run = _replay_chassis_v35(
                arm_weights[layer], float(cash), prov.super_etf_codes, True, start=START, end=END_DATE
            )
            rqa_chassis_eq[key] = eq
            fees = sum(float(f["commission"]) for f in run["fills"])
            report["chassis_rqa"][key] = {
                "full": compute_calendar_stats(eq),
                "is": compute_calendar_stats(eq.loc[: data.IS_END]),
                "oos": compute_calendar_stats(eq.loc[data.IS_END :]),
                "stress_2026h2": compute_calendar_stats(eq.loc[STRESS_START:]),
                "stress_gold_peak_to_trough": compute_calendar_stats(eq.loc[GOLD_CRASH_START:]),
                "roundtrips": compute_roundtrip_stats(run["fills"], group_fn),
                "trade_count": len(run["fills"]),
                "commission_yuan": round(fees, 2),
                "dates_pass": run["dates_pass"],
                "fill_capture_pass": run["fill_capture_pass"],
                "fees_pass": run["commission_audit"]["fees_pass"],
                "illegal_non_lot_fills": len(run["commission_audit"]["illegal_non_lot_fills"]),
                "reject_count": len(run["rejects"]),
                "zero_quantity_silent": run["zero_quantity_silent"],
                "zero_quantity_explicit": run["zero_quantity_explicit"],
            }
    report["timing"]["chassis_rqa_sec"] = round(time.monotonic() - chassis_t, 2)

    # 3) Unified account matrix + REAL_HOLDINGS_V_REVERSAL.
    acct_t = time.monotonic()
    all_codes_rq = sorted(
        {
            FOCUS,
            GOLD,
            *(ts_to_rq(c) for c in VALUE_CHAIN_TS),
            *(ts_to_rq(c) for c in GROWTH_CHAIN_TS),
            *LOW_VOL_CHAIN_RQ,
            *(ts_to_rq(c) for c in EXTRA_HOLDING_ETFS),
            *(ts_to_rq(c) for c in sector_pool_ts),
        }
    )
    feat_dfs = {}
    for rq in all_codes_rq:
        ts = rq_to_ts(rq)
        if ts in p.etf_adj_close.columns and ts in p.etf_raw_close.columns:
            df_i = indicators(p.etf_adj_close[ts], p.etf_raw_close[ts])
            df_i["ret60"] = df_i["c"] / df_i["c"].shift(60) - 1.0
            feat_dfs[rq] = df_i.where(p.etf_tradability_mask[ts], np.nan)
    features: dict[str, dict[str, Any]] = {}
    for dt in p.calendar:
        d_s = str(dt.date())
        features[d_s] = {
            rq: row
            for rq, df_i in feat_dfs.items()
            for row in [df_i.loc[dt]]
            if pd.notna(row["c"]) and pd.notna(row["raw"]) and float(row["raw"]) > 0
        }
    white_rq = {ts_to_rq(c) for c in prov.super_etf_codes}

    sys.stdout.write(f"{utc()} building QualityCore v2 BP1 candidates\n")
    sys.stdout.flush()
    cands_v2, bp1_stats_v2 = build_bp1_candidates_quality_v2(
        oos_start=OOS_CASH_START, bundle_end=END_DATE
    )
    report["bp1_candidate_stats"] = {"quality_v2": bp1_stats_v2}

    cal_full = p.calendar[p.calendar <= END_DATE]
    days_cash = [str(d.date()) for d in cal_full[cal_full >= OOS_CASH_START]]
    days_conc = [str(d.date()) for d in cal_full[cal_full >= OOS_CONC_START]]

    market_maps: dict[str, dict[str, tuple[str, str, float, str]]] = {}
    for layer in LAYERS:
        mm: dict[str, tuple[str, str, float, str]] = {}
        for dt in p.calendar:
            if dt < START:
                continue
            d_s = str(dt.date())
            if layer == A0:
                mm[d_s] = (
                    str(b_eff_reg.at[dt]),
                    str(reg.at[dt, "style"]),
                    float(b_budget.at[dt]),
                    "",
                )
            else:
                mm[d_s] = (
                    str(phase_default.at[dt, "phase_class"]),
                    str(phase_default.at[dt, "style"]),
                    float(phase_default.at[dt, "budget"]),
                    str(phase_default.at[dt, "breadth"]),
                )
        market_maps[layer] = mm

    for scenario, s_days, seed in (
        ("OOS_CASH", days_cash, 0.0),
        ("CORE25", days_conc, 0.25),
        ("LEGACY70", days_conc, 0.70),
    ):
        for cash in CASH:
            for layer in LAYERS:
                cell = f"{scenario}_{cash}_{layer}"
                sys.stdout.write(f"{utc()} acct {cell}\n")
                sys.stdout.flush()
                report["account_replay"][cell] = replay_v350_account(
                    layer=layer,
                    days=s_days,
                    market_map=market_maps[layer],
                    features=features,
                    stock_candidates=cands_v2,
                    white=white_rq,
                    capital=float(cash),
                    seed_positions={FOCUS: seed},
                    group_fn=group_fn,
                )

    snapshot = load_real_holdings_snapshot()
    report["real_holdings_snapshot"] = snapshot
    real_days = [
        str(d.date()) for d in cal_full[(cal_full >= REAL_START) & (cal_full <= REAL_END)]
    ]
    real_seed, real_dropped = build_real_seed(p, real_days, snapshot)
    report["real_holdings_seed"] = {
        "applied_weights": {k: round(v, 6) for k, v in real_seed.items()},
        "dropped_pre_listing_or_untradable": {
            k: {"weight": round(v["weight"], 6), "reason": v["reason"]}
            for k, v in real_dropped.items()
        },
        "cash_weight": round(
            1.0 - sum(real_seed.values()) - sum(v["weight"] for v in real_dropped.values()), 6
        ),
        "window": [str(real_days[0]), str(real_days[-1])],
    }
    for layer in LAYERS:
        cell = f"REAL_HOLDINGS_V_REVERSAL_{layer}"
        sys.stdout.write(f"{utc()} real {cell}\n")
        sys.stdout.flush()
        res = replay_v350_account(
            layer=layer,
            days=real_days,
            market_map=market_maps[layer],
            features=features,
            stock_candidates=cands_v2,
            white=white_rq,
            capital=float(snapshot["total_assets_cny"]),
            seed_positions=real_seed,
            group_fn=group_fn,
        )
        eq = pd.Series(res.pop("nav_series")).astype(float)
        eq.index = pd.to_datetime(eq.index)
        csi300 = p.index_close["000300.SH"].astype(float)
        leg_ret = _leg_return(eq, REAL_LEG_START, REAL_LEG_END)
        csi_leg = _leg_return(csi300, REAL_LEG_START, REAL_LEG_END)
        res["rebound_leg"] = {
            "window": [str(REAL_LEG_START.date()), str(REAL_LEG_END.date())],
            "portfolio_return": round(leg_ret, 6),
            "csi300_return": round(csi_leg, 6),
            "capture_ratio": round(leg_ret / csi_leg, 4) if csi_leg > 1e-9 else None,
        }
        res["full_window"] = compute_calendar_stats(eq)
        res["full_window_true_max_dd"] = round(res["true_max_dd"], 6)
        report["real_holdings_v_reversal"][cell] = res

    covid_days = [
        str(d.date()) for d in cal_full[(cal_full >= COVID_START) & (cal_full <= COVID_END)]
    ]
    covid_seed, covid_dropped = build_real_seed(p, covid_days, snapshot)
    report["covid_diagnostic"] = {
        "window": [str(covid_days[0]), str(covid_days[-1])],
        "applied_seed_weights": {k: round(v, 6) for k, v in covid_seed.items()},
        "dropped_pre_listing": {
            k: {"weight": round(v["weight"], 6), "reason": v["reason"]}
            for k, v in covid_dropped.items()
        },
        "note": (
            "Non-gating diagnostic slice: all five real holdings listed after 2020-01-20, so the "
            "PIT lifetime filter parks their weights in cash and the slice degenerates to a "
            "cash-start strategy diagnostic."
        ),
        "by_arm": {},
    }
    for layer in LAYERS:
        res = replay_v350_account(
            layer=layer,
            days=covid_days,
            market_map=market_maps[layer],
            features=features,
            stock_candidates=cands_v2,
            white=white_rq,
            capital=float(snapshot["total_assets_cny"]),
            seed_positions=covid_seed,
            group_fn=group_fn,
        )
        res.pop("nav_series", None)
        report["covid_diagnostic"]["by_arm"][layer] = res
    report["timing"]["account_matrix_sec"] = round(time.monotonic() - acct_t, 2)

    # 4) LOYO & walk-forward.
    for layer in LAYERS:
        report["loyo"][f"VBT_{layer}"] = _compute_loyo_metrics(vbt_eq[layer])
        report["walk_forward"][f"VBT_{layer}"] = _compute_walk_forward(vbt_eq[layer])
    for key, eq in rqa_chassis_eq.items():
        report["loyo"][f"RQA_{key}"] = _compute_loyo_metrics(eq)
        report["walk_forward"][f"RQA_{key}"] = _compute_walk_forward(eq)

    # 5) G7 gate first: it decides the final candidate (simplest consecutive pass).
    def _occam_step(prev_layer: str, next_layer: str) -> dict[str, Any]:
        p69 = report["chassis_rqa"][f"{prev_layer}_69000"]
        n69 = report["chassis_rqa"][f"{next_layer}_69000"]
        d_cal = round(n69["full"]["calmar"] - p69["full"]["calmar"], 4)
        d_dd_pp = round(
            (abs(p69["full"]["max_drawdown"]) - abs(n69["full"]["max_drawdown"])) * 100.0, 3
        )
        d_cagr_pp = round((n69["full"]["cagr"] - p69["full"]["cagr"]) * 100.0, 3)
        d_is_cagr_pp = round((n69["is"]["cagr"] - p69["is"]["cagr"]) * 100.0, 3)
        d_oos_cagr_pp = round((n69["oos"]["cagr"] - p69["oos"]["cagr"]) * 100.0, 3)

        acct_69_p = [
            report["account_replay"][f"{s}_69000_{prev_layer}"] for s in ("OOS_CASH", "CORE25", "LEGACY70")
        ]
        acct_69_n = [
            report["account_replay"][f"{s}_69000_{next_layer}"] for s in ("OOS_CASH", "CORE25", "LEGACY70")
        ]
        acct_100_p = [
            report["account_replay"][f"{s}_100000_{prev_layer}"] for s in ("OOS_CASH", "CORE25", "LEGACY70")
        ]
        acct_100_n = [
            report["account_replay"][f"{s}_100000_{next_layer}"] for s in ("OOS_CASH", "CORE25", "LEGACY70")
        ]

        hurdle_ok = (d_cal >= 0.03) or (d_dd_pp >= 0.8 and d_cagr_pp >= -0.05)
        no_deg = (d_is_cagr_pp >= -0.15) and (d_oos_cagr_pp >= -0.15)
        dd_pairs = [
            (-r["true_max_dd"], -r0["true_max_dd"])
            for r, r0 in zip(acct_69_n + acct_100_n, acct_69_p + acct_100_p, strict=True)
        ]
        no_dd_deterioration = all(nxt >= prev - 0.0010 for nxt, prev in dd_pairs)
        return {
            "pass": bool(hurdle_ok and no_deg and no_dd_deterioration),
            "hurdle_ok": bool(hurdle_ok),
            "no_deg": bool(no_deg),
            "no_dd_deterioration_10bp": bool(no_dd_deterioration),
            "r69_full_calmar_delta": d_cal,
            "r69_full_dd_reduction_pp": d_dd_pp,
            "r69_full_cagr_delta_pp": d_cagr_pp,
            "r69_is_cagr_delta_pp": d_is_cagr_pp,
            "r69_oos_cagr_delta_pp": d_oos_cagr_pp,
            "r69_acct_mean_calmar_delta": round(
                float(np.mean([r["metrics"]["calmar"] for r in acct_69_n]))
                - float(np.mean([r["metrics"]["calmar"] for r in acct_69_p])),
                4,
            ),
            "r100_acct_mean_calmar_delta": round(
                float(np.mean([r["metrics"]["calmar"] for r in acct_100_n]))
                - float(np.mean([r["metrics"]["calmar"] for r in acct_100_p])),
                4,
            ),
            "account_true_dd_pairs": [
                {"prev": round(prev, 4), "next": round(nxt, 4)} for nxt, prev in dd_pairs
            ],
        }

    step_pairs = ((A0, E1), (E1, E2), (E2, E3))
    g7_steps: dict[str, Any] = {}
    candidate = A0
    advancement_open = True
    rejected_steps: list[str] = []
    for prev_layer, next_layer in step_pairs:
        step_key = f"{prev_layer}_to_{next_layer}"
        if advancement_open:
            step = _occam_step(prev_layer, next_layer)
            step["evaluated"] = True
            g7_steps[step_key] = step
            if step["pass"]:
                candidate = next_layer
            else:
                rejected_steps.append(step_key)
                advancement_open = False
        else:
            g7_steps[step_key] = {
                "evaluated": False,
                "pass": False,
                "status": "REJECTED_NOT_REACHED_STRICT_SINGLE_STEP",
            }
            rejected_steps.append(step_key)
    report["candidate_layer"] = candidate
    report["rejected_steps"] = rejected_steps

    # 6) +/-5% plateau around the final candidate (18 groups; inert params replicate).
    plateau_t = time.monotonic()
    phase_cache: dict[tuple[float, float, float, float], pd.DataFrame] = {}

    def phase_for(thrust_jump: float, thrust_floor: float, thrust_amount: float, ice_th: float) -> pd.DataFrame:
        key = (thrust_jump, thrust_floor, thrust_amount, ice_th)
        if key not in phase_cache:
            base = compute_phase_space_series(
                p,
                reg,
                thrust_jump=thrust_jump,
                thrust_floor=thrust_floor,
                thrust_amount=thrust_amount,
                ice_th=ice_th,
            )
            phase_cache[key] = attach_b1_budgets(base, b1_series)
        return phase_cache[key]

    a0_cal = report["vbt"][A0]["full_2018_20261126"]["calmar"]
    candidate_cal = report["vbt"][candidate]["full_2018_20261126"]["calmar"]
    peak_gain = candidate_cal - a0_cal
    plateau_rows: list[dict[str, Any]] = []
    for variant, vkw in PLATEAU_SPECS:
        kw = {
            "thrust_jump": float(vkw.get("thrust_jump", THRUST_JUMP_DEFAULT)),
            "thrust_floor": float(vkw.get("thrust_floor", THRUST_FLOOR_DEFAULT)),
            "thrust_amount": float(vkw.get("thrust_amount", THRUST_AMOUNT_DEFAULT)),
            "ice_th": float(vkw.get("ice_th", ICE_TH_DEFAULT)),
            "gold_w": float(vkw.get("gold_w", GOLD_W_DEFAULT)),
            "lowvol_cap": float(vkw.get("lowvol_cap", LOW_VOL_CAP_DEFAULT)),
            "lowvol_share": float(vkw.get("lowvol_share", LOW_VOL_SHARE_DEFAULT)),
            "derisk_fraction": float(vkw.get("derisk_fraction", DERISK_FRAC_DEFAULT)),
            "derisk_deadband": float(vkw.get("derisk_deadband", DERISK_DEADBAND_DEFAULT)),
        }
        ph = phase_for(kw["thrust_jump"], kw["thrust_floor"], kw["thrust_amount"], kw["ice_th"])
        ow_p, _ = build_v350_chassis_weights(
            p,
            reg,
            layer=candidate,
            phase_df=ph,
            b_eff_reg=b_eff_reg,
            b_budget=b_budget,
            end=END_DATE,
            gold_w=kw["gold_w"],
            lowvol_cap=kw["lowvol_cap"],
            lowvol_share=kw["lowvol_share"],
            derisk_fraction=kw["derisk_fraction"],
            derisk_deadband=kw["derisk_deadband"],
        )
        eq_p = _eval_vbt(p, prov, ow_p)
        vbt_eq[f"plateau_{variant}"] = eq_p
        st_p = compute_calendar_stats(eq_p)
        retention = (st_p["calmar"] - a0_cal) / peak_gain if peak_gain > 1e-9 else float("nan")
        plateau_rows.append(
            {
                "variant": variant,
                "params": {k: round(v, 6) for k, v in vkw.items()},
                "cagr": round(st_p["cagr"], 6),
                "max_dd": round(st_p["max_drawdown"], 6),
                "calmar": round(st_p["calmar"], 4),
                "gain_retention": round(retention, 4) if np.isfinite(retention) else None,
            }
        )
        sys.stdout.write(f"{utc()} plateau {variant} done\n")
        sys.stdout.flush()
    finite_rows = [r for r in plateau_rows if r["gain_retention"] is not None]
    min_retention = min((r["gain_retention"] for r in finite_rows), default=float("nan"))
    median_retention = (
        float(np.median([r["gain_retention"] for r in finite_rows])) if finite_rows else float("nan")
    )
    report["plateau"] = {
        "candidate_layer": candidate,
        "a0_calmar": a0_cal,
        "candidate_calmar": candidate_cal,
        "candidate_gain_positive": bool(peak_gain > 1e-9),
        "min_gain_retention": round(min_retention, 4) if np.isfinite(min_retention) else None,
        "median_gain_retention": round(median_retention, 4) if np.isfinite(median_retention) else None,
        "variants": plateau_rows,
    }
    report["timing"]["plateau_sec"] = round(time.monotonic() - plateau_t, 2)

    # 7) Dual-scope CSCV PBO and cumulative DSR (distinct = 4 arms; with_perturb = arms + 18).
    distinct_eqs = {layer: vbt_eq[layer] for layer in LAYERS}
    all_eqs = dict(distinct_eqs)
    for variant, _ in PLATEAU_SPECS:
        all_eqs[f"plateau_{variant}"] = vbt_eq[f"plateau_{variant}"]
    for layer in LAYERS:
        report["multiple_testing"][layer] = _compute_dual_multiple_testing_v315(
            distinct_eqs, all_eqs, layer
        )

    # 8) G1..G6 per arm (diagnostic); final candidate must pass all.
    integrity_ok = (
        all(
            r["dates_pass"]
            and r["fill_capture_pass"]
            and r["fees_pass"]
            and r["illegal_non_lot_fills"] == 0
            for r in report["chassis_rqa"].values()
        )
        and all(c["violation_count"] == 0 for c in report["account_replay"].values())
        and all(
            r["violation_count"] == 0
            for r in report["real_holdings_v_reversal"].values()
        )
    )
    report["integrity_ok"] = integrity_ok

    gate_eval: dict[str, Any] = {}
    v_0 = report["vbt"][A0]
    r69_0 = report["chassis_rqa"][f"{A0}_69000"]
    for layer in LAYERS:
        v_a = report["vbt"][layer]
        r69_a = report["chassis_rqa"][f"{layer}_69000"]
        r100_a = report["chassis_rqa"][f"{layer}_100000"]

        g1_vbt = (
            v_a["is_2018_2023"]["cagr"] > v_0["is_2018_2023"]["cagr"]
            and v_a["is_2018_2023"]["calmar"] > v_0["is_2018_2023"]["calmar"]
            and v_a["oos_2024_20261126"]["cagr"] > v_0["oos_2024_20261126"]["cagr"]
            and v_a["oos_2024_20261126"]["calmar"] > v_0["oos_2024_20261126"]["calmar"]
            and v_a["full_2018_20261126"]["calmar"]
            >= v_0["full_2018_20261126"]["calmar"] * 1.35
        )
        g1_r69 = (
            r69_a["is"]["cagr"] > r69_0["is"]["cagr"]
            and r69_a["is"]["calmar"] > r69_0["is"]["calmar"]
            and r69_a["oos"]["cagr"] > r69_0["oos"]["cagr"]
            and r69_a["oos"]["calmar"] > r69_0["oos"]["calmar"]
            and r69_a["full"]["calmar"] >= r69_0["full"]["calmar"] * 1.35
        )
        g1_pass = bool(g1_vbt and g1_r69)

        accts_a = {sc: report["account_replay"][f"{sc}_{layer}"] for sc in (
            "OOS_CASH_69000", "OOS_CASH_100000", "CORE25_69000",
            "CORE25_100000", "LEGACY70_69000", "LEGACY70_100000",
        )}
        full_dds = [
            v_a["full_2018_20261126"]["max_drawdown"],
            r69_a["full"]["max_drawdown"],
            r100_a["full"]["max_drawdown"],
        ]
        acct_true_dds = {k: -accts_a[k]["true_max_dd"] for k in accts_a}
        acct_69_dds = [
            acct_true_dds[k] for k in ("OOS_CASH_69000", "CORE25_69000", "LEGACY70_69000")
        ]
        breaches = sum(accts_a[k]["breach_days"] for k in accts_a)
        g2_pass = bool(
            all(d >= -0.12 for d in full_dds)
            and all(d >= -0.12 for d in acct_true_dds.values())
            and all(d >= -0.10 for d in acct_69_dds)
            and breaches == 0
        )

        st_vbt = v_a["stress_2026h2"]
        st_r69 = r69_a["stress_2026h2"]
        g3a_pass = bool(
            st_vbt["total_return"] >= -0.015
            and st_vbt["max_drawdown"] >= -0.06
            and st_r69["total_return"] >= -0.015
            and st_r69["max_drawdown"] >= -0.06
        )
        real_a = report["real_holdings_v_reversal"][f"REAL_HOLDINGS_V_REVERSAL_{layer}"]
        real_0 = report["real_holdings_v_reversal"][f"REAL_HOLDINGS_V_REVERSAL_{A0}"]
        cap_a = real_a["rebound_leg"]["capture_ratio"]
        cap_0 = real_0["rebound_leg"]["capture_ratio"]
        g3b_capture_pass = bool(
            cap_a is not None and cap_0 is not None and cap_a >= cap_0 - 0.01
        )
        g3b_dd_pass = bool(real_a["true_max_dd"] <= real_0["true_max_dd"] + 0.0010)
        g3b_pass = bool(g3b_capture_pass and g3b_dd_pass)
        g3_pass = bool(g3a_pass and g3b_pass)

        ex25_vbt = report["loyo"][f"VBT_{layer}"]["ex_2025"]["calmar"]
        ex25_vbt_0 = report["loyo"][f"VBT_{A0}"]["ex_2025"]["calmar"]
        ex25_r69 = report["loyo"][f"RQA_{layer}_69000"]["ex_2025"]["calmar"]
        ex25_r69_0 = report["loyo"][f"RQA_{A0}_69000"]["ex_2025"]["calmar"]
        g4_pass = bool(ex25_vbt > ex25_vbt_0 and ex25_r69 > ex25_r69_0)

        wf_a = report["walk_forward"][f"RQA_{layer}_69000"]
        wf_0 = report["walk_forward"][f"RQA_{A0}_69000"]
        wf_wins = sum(1 for a_w, z_w in zip(wf_a, wf_0, strict=True) if a_w["oos_calmar"] >= z_w["oos_calmar"])
        g5_plateau = bool(
            layer == candidate
            and report["plateau"]["candidate_gain_positive"]
            and report["plateau"]["min_gain_retention"] is not None
            and report["plateau"]["min_gain_retention"] >= 0.85
        ) if layer == candidate else None
        g5_pass = bool(wf_wins >= 4 and (g5_plateau is True)) if layer == candidate else bool(wf_wins >= 4)

        mt = report["multiple_testing"][layer]
        g6_pass = bool(mt["dsr_prob_cum"] >= 0.50 and mt["pbo_distinct"] <= 0.50)

        gate_eval[layer] = {
            "G1_IS_OOS_and_Calmar_35pct": {
                "pass": g1_pass,
                "vbt_pass": bool(g1_vbt),
                "r69_pass": bool(g1_r69),
                "vbt_full_calmar": v_a["full_2018_20261126"]["calmar"],
                "vbt_a0_full_calmar": v_0["full_2018_20261126"]["calmar"],
                "vbt_is_cagr": round(v_a["is_2018_2023"]["cagr"], 6),
                "vbt_oos_cagr": round(v_a["oos_2024_20261126"]["cagr"], 6),
                "r69_full_calmar": r69_a["full"]["calmar"],
                "r69_a0_full_calmar": r69_0["full"]["calmar"],
                "r69_is_cagr": round(r69_a["is"]["cagr"], 6),
                "r69_a0_is_cagr": round(r69_0["is"]["cagr"], 6),
                "r69_calmar_lift_pct": round((r69_a["full"]["calmar"] / r69_0["full"]["calmar"] - 1.0) * 100.0, 2),
                "vbt_calmar_lift_pct": round((v_a["full_2018_20261126"]["calmar"] / v_0["full_2018_20261126"]["calmar"] - 1.0) * 100.0, 2),
            },
            "G2_True_Peak_DD": {
                "pass": g2_pass,
                "worst_full_dd": round(min(full_dds), 4),
                "worst_acct_true_dd": round(min(acct_true_dds.values()), 4),
                "worst_69k_acct_true_dd": round(min(acct_69_dds), 4),
                "acct_true_dds": {k: round(v, 4) for k, v in acct_true_dds.items()},
                "breach_days": int(breaches),
            },
            "G3_2026H2_and_VReversal": {
                "pass": g3_pass,
                "g3a_pass": g3a_pass,
                "g3b_pass": g3b_pass,
                "vbt_2026h2_ret": round(st_vbt["total_return"], 4),
                "vbt_2026h2_dd": round(st_vbt["max_drawdown"], 4),
                "r69_2026h2_ret": round(st_r69["total_return"], 4),
                "r69_2026h2_dd": round(st_r69["max_drawdown"], 4),
                "real_capture_ratio": cap_a,
                "real_a0_capture_ratio": cap_0,
                "real_true_max_dd": round(real_a["true_max_dd"], 4),
                "real_a0_true_max_dd": round(real_0["true_max_dd"], 4),
            },
            "G4_LOYO_Ex2025": {
                "pass": g4_pass,
                "vbt_ex2025_calmar": ex25_vbt,
                "vbt_a0_ex2025_calmar": ex25_vbt_0,
                "r69_ex2025_calmar": ex25_r69,
                "r69_a0_ex2025_calmar": ex25_r69_0,
            },
            "G5_WalkForward_and_Plateau": {
                "pass": g5_pass,
                "r69_wf_calmar_wins_of_6": wf_wins,
                "min_plateau_retention": report["plateau"]["min_gain_retention"] if layer == candidate else None,
                "candidate_gain_positive": report["plateau"]["candidate_gain_positive"] if layer == candidate else None,
            },
            "G6_Multiple_Testing": {
                "pass": g6_pass,
                **mt,
            },
        }

    final_gates = gate_eval[candidate]
    final_all_pass = all(
        final_gates[k]["pass"]
        for k in (
            "G1_IS_OOS_and_Calmar_35pct",
            "G2_True_Peak_DD",
            "G3_2026H2_and_VReversal",
            "G4_LOYO_Ex2025",
            "G5_WalkForward_and_Plateau",
            "G6_Multiple_Testing",
        )
    )
    if candidate == A0 or not integrity_ok:
        verdict = "NEGATIVE_NO_V350"
    elif bool(final_all_pass):
        verdict = "V350_RELEASE_CANDIDATE_UNCERTIFIED"
    else:
        verdict = "CANDIDATE_REJECTED_BY_G1_G6"
    report["verdict"] = verdict
    report["final_candidate_gates_pass"] = bool(final_all_pass)

    report["gates"] = {
        "integrity_ok": integrity_ok,
        "G7_Occam": g7_steps,
        "by_arm": gate_eval,
        "final_candidate": candidate,
        "final_candidate_all_G1_G6_pass": bool(final_all_pass),
    }

    report["trial_ledger"] = {
        "n_cum": N_CUM,
        "components": {
            "historical_v3_trials": N_HISTORICAL,
            "new_primitives_E1_E2_E3": N_NEW_PRIMITIVES,
            "plateau_perturbations": len(PLATEAU_SPECS),
            "sum": N_HISTORICAL + N_NEW_PRIMITIVES + len(PLATEAU_SPECS),
        },
        "note": (
            "PROTOCOL_V1 section 9.2/G6 updated N_cum to 65; section 11's N_cum=47 text is a "
            "pre-revision typo and the operative number is 65."
        ),
    }
    report["bundle_hashes"] = _hash_bundle(Path(str(data.BUNDLE_PATH_202611)))
    report["finished"] = utc()
    report["runtime_sec"] = round(time.monotonic() - started_ts, 2)

    payload = json.dumps(
        _json_native(report), ensure_ascii=False, indent=2, default=str
    )
    (RESULTS_DIR / "EXP_V3_15_V350_ORTHOGONAL.json").write_text(payload, encoding="utf-8")
    (REPORTS_DIR / "exp_v3_15_report.json").write_text(payload, encoding="utf-8")
    markdown = _write_markdown_report(report)
    (RESULTS_DIR / "EXP_V3_15_V350_ORTHOGONAL.md").write_text(markdown, encoding="utf-8")
    (REPORTS_DIR / "exp_v3_15_report.md").write_text(markdown, encoding="utf-8")
    sys.stdout.write(
        f"{utc()} EXP-V3-15 complete in {report['runtime_sec']}s; candidate={candidate}; "
        f"verdict={verdict}\n"
    )
    return 0


def _json_native(value: Any) -> Any:
    """Recursively convert numpy/pandas scalars so the JSON report keeps native numbers."""
    if isinstance(value, dict):
        return {str(k): _json_native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_native(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return [_json_native(v) for v in value.tolist()]
    if isinstance(value, (pd.Timestamp,)):
        return str(value)
    return value


def _hash_bundle(bundle: Path) -> dict[str, Any]:
    import hashlib

    out: dict[str, Any] = {"path": str(bundle)}
    for name in ("funds.h5", "ex_cum_factor.h5", "instruments.pk"):
        fpath = bundle / name
        if not fpath.is_file():
            out[name] = None
            continue
        h = hashlib.sha256()
        with fpath.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        out[name] = {"sha256": h.hexdigest(), "size": fpath.stat().st_size}
    return out


def _write_markdown_report(report: dict[str, Any]) -> str:
    lines: list[str] = [
        "# EXP-V3-15：V3.5.0 正交架构（E1 相位空间 / E2 盾⊕凸性 / E3 保 β 规范化）回测报告",
        "",
        f"- **协议**：`{report['protocol']}`（`FROZEN_PROTOCOL_V1 / PRE_RESULT`）",
        f"- **运行**：`{report['started']}` → `{report['finished']}`（`{report['runtime_sec']}s`）",
        f"- **Runner commit**：`{report['runner_commit']}`",
        f"- **Snapshot**：`{report['snapshot_id']}`",
        f"- **Bundle**：`{report['bundle_path']}`",
        f"- **版本**：`{report['versions']}`；滑点 VBT `{report['slippage']['vbt_per_side']}` / RQAlpha `{report['slippage']['rqalpha_per_side']}` 每边",
        f"- **完整性**：`{report['integrity_ok']}`",
        f"- **G7 最终候选**：`{report.get('gates', {}).get('final_candidate')}`；**裁决**：`{report.get('verdict')}`",
        "",
        "## 1. 全窗 VectorBT（2018-01-02..2026-11-26）",
        "",
        "| Arm | Full CAGR / DD / Calmar | IS(18-23) CAGR / DD / Calmar | OOS(24-26) CAGR / DD / Calmar | 2026H2 Ret/DD | 调仓 | L2全现金日 / E3去风险日 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for layer in LAYERS:
        blk = report["vbt"][layer]
        f = blk["full_2018_20261126"]
        is_ = blk["is_2018_2023"]
        oos = blk["oos_2024_20261126"]
        st = blk["stress_2026h2"]
        ctrl = blk["ctrl"]
        lines.append(
            f"| {layer} | {f['cagr']:.2%} / {f['max_drawdown']:.2%} / {f['calmar']:.3f} "
            f"| {is_['cagr']:.2%} / {is_['max_drawdown']:.2%} / {is_['calmar']:.3f} "
            f"| {oos['cagr']:.2%} / {oos['max_drawdown']:.2%} / {oos['calmar']:.3f} "
            f"| {st['total_return']:.2%} / {st['max_drawdown']:.2%} "
            f"| {ctrl.get('rebal_events', 0)} | {ctrl.get('l2_all_cash_days', 0)} / {ctrl.get('e3_derisk_days', 0)} |"
        )

    lines += [
        "",
        "## 2. 全窗原生 RQAlpha 6.3.0 底盘（2018-01-02..2026-11-26 @ ¥69k & ¥100k，5bp 双边滑点）",
        "",
        "| 回放 | Full CAGR | IS CAGR | OOS CAGR | MaxDD | Sharpe | Calmar | 2026H2 Ret/DD | 笔数 | 佣金(元) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, r in report["chassis_rqa"].items():
        f, is_, oos, st = r["full"], r["is"], r["oos"], r["stress_2026h2"]
        lines.append(
            f"| {key} | {f['cagr']:.2%} | {is_['cagr']:.2%} | {oos['cagr']:.2%} "
            f"| {f['max_drawdown']:.2%} | {f['sharpe']:.3f} | {f['calmar']:.3f} "
            f"| {st['total_return']:.2%} / {st['max_drawdown']:.2%} "
            f"| {r['trade_count']} | {r['commission_yuan']:.2f} |"
        )

    lines += [
        "",
        "## 3. 统一账户原生 RQAlpha 6.3.0 六格（OOS_CASH 2024-02-01 / CORE25·LEGACY70 2024-07-01 → 2026-11-26）",
        "",
        "| 账户 | CAGR(净) | MaxDD(净) | 真实Peak TrueDD | 穿-15%天 | Calmar | Sharpe | 摩擦(元) | BP1笔数/盈亏 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for scenario in ("OOS_CASH", "CORE25", "LEGACY70"):
        for cash in CASH:
            for layer in LAYERS:
                cell = f"{scenario}_{cash}_{layer}"
                r = report["account_replay"][cell]
                m = r["metrics"]
                bp1 = r.get("bp1_summary", {"closed_trades": 0, "pnl_yuan": 0.0})
                lines.append(
                    f"| {cell} | {m['cagr']:.2%} | {m['max_drawdown']:.2%} | {-r['true_max_dd']:.2%} "
                    f"| {r['breach_days']} | {m['calmar']:.3f} | {m['sharpe']:.3f} "
                    f"| {r['total_friction_yuan']:.2f} | {bp1['closed_trades']} / {bp1['pnl_yuan']:.2f} |"
                )

    lines += [
        "",
        "## 4. REAL_HOLDINGS_V_REVERSAL（实盘 5 只科技/医药 ETF，2024-09-02..2024-10-31）",
        "",
        f"- 快照：`{report['real_holdings_snapshot']['snapshot_id']}`（user-confirmed，as_of `{report['real_holdings_snapshot']['as_of']}`，"
        f"total ¥{report['real_holdings_snapshot']['total_assets_cny']:,.2f}）",
        f"- 起始 PIT 权重：`{report['real_holdings_seed']['applied_weights']}`；未上市/不可交易转现金："
        f"`{report['real_holdings_seed']['dropped_pre_listing_or_untradable']}`",
        "",
        "| Arm | 反弹腿 2024-09-24..10-08 组合收益 | 沪深300 同腿 | 捕获率 | 完整窗口 TrueDD | 完整窗口 CAGR |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for layer in LAYERS:
        r = report["real_holdings_v_reversal"][f"REAL_HOLDINGS_V_REVERSAL_{layer}"]
        leg = r["rebound_leg"]
        lines.append(
            f"| {layer} | {leg['portfolio_return']:.2%} | {leg['csi300_return']:.2%} "
            f"| {leg['capture_ratio'] if leg['capture_ratio'] is not None else 'n/a'} "
            f"| {-r['true_max_dd']:.2%} | {r['full_window']['cagr']:.2%} |"
        )
    lines.append("")
    lines.append("*注：上表 CAGR 为 2 个月窗口年化口径，仅作诊断；门禁只看反弹腿捕获率与完整窗口真实峰值 TrueDD。*")
    lines += [
        "",
        "### 4.1 2020 新冠 V 反（非门禁诊断，PIT 失效退化说明）",
        "",
        f"- 窗口 `{report['covid_diagnostic']['window']}`；起始有效权重 `{report['covid_diagnostic']['applied_seed_weights']}`；"
        f"全部 5 只实盘 ETF 当时尚未上市，权重按规定留存现金。",
        "- 下表 CAGR 为约 2.2 个月窗口年化口径，仅作诊断。",
        "",
        "| Arm | CAGR | MaxDD | 真实Peak TrueDD | Calmar |",
        "|---|---:|---:|---:|---:|",
    ]
    for layer in LAYERS:
        r = report["covid_diagnostic"]["by_arm"][layer]
        m = r["metrics"]
        lines.append(
            f"| {layer} | {m['cagr']:.2%} | {m['max_drawdown']:.2%} | {-r['true_max_dd']:.2%} | {m['calmar']:.3f} |"
        )

    lines += [
        "",
        "## 5. LOYO（剔除 2025）与 6 窗 Walk-Forward（RQA 69k）",
        "",
        "| 序列 | VBT ex-2025 Calmar | RQA69k ex-2025 Calmar | WF 胜出窗(6) |",
        "|---|---:|---:|---:|",
    ]
    for layer in LAYERS:
        ex_v = report["loyo"][f"VBT_{layer}"]["ex_2025"]["calmar"]
        ex_r = report["loyo"][f"RQA_{layer}_69000"]["ex_2025"]["calmar"]
        wf_a = report["walk_forward"][f"RQA_{layer}_69000"]
        wf_0 = report["walk_forward"][f"RQA_{A0}_69000"]
        wins = sum(1 for a_w, z_w in zip(wf_a, wf_0, strict=True) if a_w["oos_calmar"] >= z_w["oos_calmar"])
        lines.append(f"| {layer} | {ex_v:.3f} | {ex_r:.3f} | {wins}/6 |")

    lines += [
        "",
        f"## 6. ±5% 参数高原（最终候选 `{report['plateau']['candidate_layer']}`，18 组）",
        "",
        f"- A0 Calmar `{report['plateau']['a0_calmar']:.4f}`；候选 Calmar `{report['plateau']['candidate_calmar']:.4f}`；"
        f"最小增益保留率 `{report['plateau']['min_gain_retention']}`（门槛 ≥0.85）；中位 `{report['plateau']['median_gain_retention']}`",
        "",
        "| 变体 | CAGR | MaxDD | Calmar | 增益保留率 |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in report["plateau"]["variants"]:
        lines.append(
            f"| {row['variant']} | {row['cagr']:.2%} | {row['max_dd']:.2%} | {row['calmar']:.4f} "
            f"| {row['gain_retention'] if row['gain_retention'] is not None else 'n/a'} |"
        )

    lines += [
        "",
        "## 7. G1..G7 门禁",
        "",
        "| Arm | G1 IS/OOS+35% | G2 TrueDD | G3 2026H2+V反 | G4 LOYO去2025 | G5 WF+高原 | G6 DSR(累积 N=65)/PBO |",
        "|---|---|---|---|---|---|---|",
    ]
    for layer in LAYERS:
        g = report["gates"]["by_arm"][layer]
        g1, g2, g3, g4, g5, g6 = (
            g["G1_IS_OOS_and_Calmar_35pct"],
            g["G2_True_Peak_DD"],
            g["G3_2026H2_and_VReversal"],
            g["G4_LOYO_Ex2025"],
            g["G5_WalkForward_and_Plateau"],
            g["G6_Multiple_Testing"],
        )

        def _p(x: dict[str, Any]) -> str:
            return "PASS" if x["pass"] else "FAIL"

        lines.append(
            f"| {layer} | {_p(g1)} (R69k {g1['r69_calmar_lift_pct']:+.1f}%) "
            f"| {_p(g2)} (full {g2['worst_full_dd']:.2%}, 69k {g2['worst_69k_acct_true_dd']:.2%}, breach {g2['breach_days']}) "
            f"| {_p(g3)} (G3a {_p(g3) if False else ('PASS' if g3['g3a_pass'] else 'FAIL')}, G3b {'PASS' if g3['g3b_pass'] else 'FAIL'}; "
            f"cap {g3['real_capture_ratio']}, A0 {g3['real_a0_capture_ratio']}) "
            f"| {_p(g4)} ({g4['r69_ex2025_calmar']:.3f} vs A0 {g4['r69_a0_ex2025_calmar']:.3f}) "
            f"| {_p(g5)} ({g5['r69_wf_calmar_wins_of_6']}/6, ret {g5['min_plateau_retention']}) "
            f"| {_p(g6)} (DSR={g6['dsr_prob_cum']:.3f}, PBOd={g6['pbo_distinct']:.3f}, PBOp={g6['pbo_with_perturb']:.3f}) |"
        )

    lines += [
        "",
        "## 8. G7 奥卡姆逐层边际（RQAlpha 69k + 6 统一账户）",
        "",
        "| 跃迁 | 评估 | PASS | ΔCalmar | ΔDD(pp) | ΔIS CAGR(pp) | ΔOOS CAGR(pp) | 账户TrueDD不劣化(10bp) |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for step_name, st in report["gates"]["G7_Occam"].items():
        if not st.get("evaluated"):
            lines.append(f"| {step_name} | {st.get('status')} | — | — | — | — | — | — |")
            continue
        lines.append(
            f"| {step_name} | yes | {'PASS' if st['pass'] else 'FAIL'} | {st['r69_full_calmar_delta']:+.4f} "
            f"| {st['r69_full_dd_reduction_pp']:+.3f} | {st['r69_is_cagr_delta_pp']:+.3f} "
            f"| {st['r69_oos_cagr_delta_pp']:+.3f} | {'PASS' if st['no_dd_deterioration_10bp'] else 'FAIL'} |"
        )

    gates = report["gates"]
    lines += [
        "",
        "## 9. 裁决与披露",
        "",
        f"- **最终候选**：`{gates['final_candidate']}`；**G1..G6 全通过**：`{gates['final_candidate_all_G1_G6_pass']}`；"
        f"**整体裁决**：`{report['verdict']}`。",
        f"- **G7 未通过/未触达步骤**：`{report['rejected_steps']}`。",
        f"- **试验台账**：`N_cum = {report['trial_ledger']['n_cum']}`（44 历史 + E1/E2/E3 + 18 高原 = "
        f"{report['trial_ledger']['components']['sum']}）；PROTOCOL_V1 §11 的 `N_cum=47` 为修订前笔误，§9.2/G6 的 65 为操作口径。",
        f"- **DSR/PBO**：逐臂见 §7（dual-scope CSCV S=16，`PBO_with_perturb > 0.5` 已在表中披露）。",
        "",
        "### 披露与解释口径",
        "",
        "1. **G3b 两段口径**：PROTOCOL_V1 §3 只预注册了 2024-09-24..2024-10-08 单段反弹腿捕获率与 2024 完整窗口 TrueDD；"
        "2020-01-20..2020-03-31 切片被明示为非门禁诊断。由于实盘 5 只 ETF 在 2020 年全部未上市，该切片按 PIT 规则退化为现金起始诊断（见 §4.1），"
        "对 G3b 无区分度；G3b 实际由 2024 腿捕获率（≥A0−1pp）与 2024 窗口 TrueDD（不劣于 A0+10bp）裁决。",
        "2. **L2 锁定**：E2/E3 严格按 PROTOCOL_V1 §6 在 `l2_locked` 时清空全部风险预算（全现金）；A0/E1 沿用已签 v3.4.1 的 10% 硬生命线。",
        "   §6 括注“与 A0 锁定态一致”与已签 §4/发布文本（L2 锁 = 10% hard lifeline）存在措辞差异，按冻结规格逐字实现并在此披露。",
        "3. **现金蓄水池收益**：CASH_EQUIVALENT 按 0 名义收益（未建模天天宝利息，保守）；所有臂一致。",
        "4. **滑点**：RQAlpha 全臂统一 5bp/边（预注册）；VBT 沿用 EXP-V3-13/14 的 2bp/边与同一费率映射（无零成本）。",
        "5. **执行时点**：VBT/底盘为 T 收盘信号 → T+1 目标权重（RQAlpha 底盘按 `handle_bar`+`current_bar` 在 T+1 收盘撮合）；统一账户为 T+1 开盘集合竞价撮合。",
        "6. **REAL_HOLDINGS**：2024 起始组合按快照静态权重 + PIT 生命周期：159558.SZ 72.67%、516080.SH 8.39% 可交易，"
        "560390.SH/159241.SZ/159278.SZ 当时未上市按 §2.3 留存现金（合计约 17.06%），另含快照现金 1.87%。",
        "7. **未修改**：`PROTOCOL_V1.md`、v3.1.0..v3.4.1 发布字节、`parity_fixtures_v331/v340/v341.json`、既有 `research/results/*` 与本仓库签名引擎均未改动。",
        "8. **E3 执行口径**：VBT 种子只持有目标风险 ETF（金/低波/价值/成长链），不存在可规范化的非目标行业 ETF，"
        "因此 `E3_BETA_PRESERVING` 的 VBT 臂明确标注为 `VBT_APPROX_INDUSTRY_FREE_SEED`（仅体现 35%/日去风险、按目标资产比例卖出）；"
        "E3 的规范化（行业 ETF → 等名义免五成长卫星、T+1 可卖量约束、行业→其他非目标→目标资产顺序）由原生 RQAlpha 69k 底盘与 6 个统一账户精确实现，"
        "G7 也以 RQAlpha 69k + 统一账户裁决。",
        "",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
