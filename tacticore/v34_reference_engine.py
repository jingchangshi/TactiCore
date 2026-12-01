"""Pure deterministic v3.4.0 Tri-Pillar daily decision reference for cross-repo parity.

Implements the conditionally approved v3.4.0 semantics (EXP-V3-14 + #53 Carbon High):
- CORE_40 all-weather core: 15% no-min-5 LOW_VOL (159549.SZ/159207.SZ), 10% physical gold
  (518880.SH with +/-400bps wide band [6%, 14%] & >=5,000 CNY single-leg), 15% strategic
  treasury bond (159649.SZ -> 511260.SH -> 511010.SH with +/-1000bps band & >=5,000 CNY)
- 60% dynamic satellite: 1 VALUE + 1 GROWTH upward-only sticky ETFs
- ICE_10 15-trade-day 35% damping floor (disabled under P0 L2 lock -> 10% hard lifeline)
- B1 756d strictly causal ERP+B/P dual-confirmed envelope with 5% hysteresis (normal DEFENSIVE=25%)
- REGIME_ONLY low-turnover execution (10% equity/satellite drift band; ignores style-only flips)
- Optional ``defensive_reservoir_mode`` scenario key: ``TREASURY_ETF`` (default, v3.4.0
  semantics) or ``CASH_EQUIVALENT`` (v3.4.1: idle defensive weight parks in available cash /
  Eastmoney Tian Tian Bao, target_bond_w is always 0, bond drift never drives align_due, and
  no bond orders are emitted; existing bond holdings stay untouched)
- QualityCore v2 (<100k dormant, >=95k re-verify gate, strict ann_date<=T)
- Bounded scalar-only Forward View Overlay (FVO): default 0, +/-1000bps, TTL<=20d,
  positive zeroed on P0>=8% (L1) or EXTREME_BUBBLE, halved to +/-500bps on 60d attr <=-150bps,
  no style_tilt

实现已按职责拆分为 ``tacticore.v34.constants`` / ``tacticore.v34.policy`` /
``tacticore.v34.decision``；本模块保留全部既有公开符号与原路径，供跨仓对账与
FinanceMCP 语义锁定测试继续导入。策略语义与拆包前逐位一致。
"""

from __future__ import annotations

from tacticore.engines.vectorbt_adapter import validate_execution_targets  # noqa: F401
from tacticore.v34.constants import (
    BOND_SET_TS,
    LOW_TICKET_BONDS,
    load_super_etf_codes,
    rq_to_ts,
    ts_to_rq,
    whitelist_path,
)
from tacticore.v34.decision import evaluate_v340_decision
from tacticore.v34.policy import (
    B1_BUDGET_MATRIX,
    BOND_DRIFT_BAND_W,
    CORE_GOLD_W,
    CORE_LOWVOL_W,
    DUST_DEADBAND_W,
    EQUITY_DRIFT_BAND_W,
    GLIDE_CAP_W,
    GOLD_BAND_W,
    GOLD_MIN_TRADE_CNY,
    GOLD_TS,
    GROWTH_CHAIN_TS,
    LOW_VOL_CHAIN_TS,
    VALUE_CHAIN_TS,
    FvoResolution,
    evaluate_b1_state,
    passes_quality_core_v2,
    resolve_scalar_fvo,
    select_core40_targets,
)

__all__ = [
    "B1_BUDGET_MATRIX",
    "BOND_DRIFT_BAND_W",
    "BOND_SET_TS",
    "CORE_GOLD_W",
    "CORE_LOWVOL_W",
    "DUST_DEADBAND_W",
    "EQUITY_DRIFT_BAND_W",
    "FvoResolution",
    "GLIDE_CAP_W",
    "GOLD_BAND_W",
    "GOLD_MIN_TRADE_CNY",
    "GOLD_TS",
    "GROWTH_CHAIN_TS",
    "LOW_TICKET_BONDS",
    "LOW_VOL_CHAIN_TS",
    "VALUE_CHAIN_TS",
    "evaluate_b1_state",
    "evaluate_v340_decision",
    "load_super_etf_codes",
    "passes_quality_core_v2",
    "resolve_scalar_fvo",
    "rq_to_ts",
    "select_core40_targets",
    "ts_to_rq",
    "whitelist_path",
]
