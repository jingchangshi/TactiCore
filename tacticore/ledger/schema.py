"""台账 schema、白名单投影与拒绝规则（五类事件的封闭语义）。"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from tacticore.ledger.codec import (
    BATCH_ID_PREFIX,
    _parse_ymd,
    _require_aware_instant,
    _verify_hex64,
    _ymd_of,
    canonical_json,
    content_hash,
    event_id_for,
    sha256_text,
)
from tacticore.ledger.errors import LedgerCorruption, LedgerRefusal

LEDGER_VERSION = "V3_PROSPECTIVE_LEDGER_V1"


PROTOCOL_COMMIT = "5c76846319c29eca78185c69b84393ed49f69bf9"


PROTOCOL_COMMIT_AUTHOR_TIME_UTC = "2026-11-25T09:55:29Z"


PROTOCOL_COMMIT_AUTHOR_TIME_SHANGHAI = "2026-11-25T17:55:29+08:00"


EARLIEST_ELIGIBLE_DAY = "20261126"


EARLIEST_ELIGIBLE_DAY_ISO = "2026-11-26"


CALENDAR_BASIS = (
    "FinanceMCP read-only trade_cal: 20261126 is_open=1; protocol commit "
    "2026-11-25T17:55:29+08:00 is after the 15:00 close, so 2026-11-25 cannot be "
    "the first eligible day. TactiCore data/canonical/trading_calendar.csv ends "
    "2026-08-31 and is not used for 2026-11."
)


LEDGER_ACCOUNT_ID = "real-main"


BRIEF_SCHEMA = "ashare-daily-brief/1.0"


BRIEF_STATUSES = frozenset({"ACTIONABLE", "ILLUSTRATIVE", "NO_ACTION", "DATA_INSUFFICIENT"})


REAL_ACCOUNT_STATUS = "REAL_ACCOUNT_VERIFIED"


CONFIRMED_FILL_SOURCES = frozenset({"broker_statement"})


CONFIRMED_FILL_EVENT_TYPES = frozenset({"TRADE_BUY", "TRADE_SELL"})


REASON_SCHEMA = "v3-prospective-unexecuted-reason/1.0"


REASON_CODES = frozenset(
    {
        "PRICE_INVALIDATED",
        "PREMIUM_BLOCKED",
        "INSUFFICIENT_CASH",
        "MARKET_STATE_CHANGED",
        "BROKER_REJECTED",
        "USER_DEFERRED",
        "OTHER_EXPLICIT",
    }
)


REASON_SCOPES = frozenset({"FULL", "PARTIAL"})


RECORD_FILES = {
    "SIGNAL": "signals.jsonl",
    "RECOMMENDATION": "recommendations.jsonl",
    "CONFIRMED_FILL": "confirmed_fills.jsonl",
    "UNEXECUTED_REASON": "unexecuted_reasons.jsonl",
    "VALUATION": "valuations.jsonl",
}


RECORD_ORDER = {name: index for index, name in enumerate(RECORD_FILES)}


POLICY_BASELINE_FILENAME = "policy_baseline.json"


WRITER_LOCK_FILENAME = ".writer.lock"


POLICY_BASELINE_KEYS = frozenset(
    {
        "strategy_id",
        "version",
        "content_hash",
        "production_admission",
        "first_as_of_trade_date",
        "source_sha256",
        "created_at",
    }
)


ENVELOPE_KEYS = frozenset(
    {
        "ledger_version",
        "protocol_commit",
        "record_type",
        "event_id",
        "natural_key",
        "account_id",
        "as_of_trade_date",
        "source",
        "policy",
        "missing_fields",
        "ingest_batch",
        "recorded_at",
        "content_hash",
        "content",
        "prev_event_hash",
        "event_hash",
    }
)


SOURCE_KEYS = frozenset({"kind", "identity", "sha256", "schema_fingerprint"})


POLICY_KEYS = frozenset({"strategy_id", "version", "content_hash", "production_admission"})


BATCH_KEYS = frozenset({"id", "ordinal", "count"})


FORBIDDEN_RECOMMENDATION_KEYS = frozenset(
    {
        "realized_weights",
        "cash_weight",
        "execution_status",
        "execution_date",
        "execution_timestamp",
        "filled_quantity",
        "filled_price_milli",
        "fills",
        "actual_fill",
        "executed_quantity",
        "executed_price_milli",
    }
)


ACTION_PRIORITIES = frozenset({"P0", "P1", "P2", "P3"})


ACTION_KINDS = frozenset({"REDUCE", "ROTATE", "ADD"})


LEG_SIDES = frozenset({"BUY", "SELL"})


ACTION_ALLOWED_KEYS = frozenset(
    {
        "priority",
        "kind",
        "code",
        "rank",
        "title",
        "reasons",
        "counter_evidence",
        "triggers",
        "invalidation_conditions",
        "risk_impact",
        "fees_cents",
        "fees_assumed",
        "legs",
    }
)


LEG_ALLOWED_KEYS = frozenset({"side", "ts_code", "quantity", "price_milli", "executable"})


ACTION_STRIPPED_UPSTREAM_KEYS = frozenset({"illustrative", "fact_meta"})


LEG_STRIPPED_UPSTREAM_KEYS = frozenset(
    {
        "name",
        "lot_size",
        "lots",
        "gross_cents",
        "fees_cents",
        "net_cents",
        "quote_trade_date",
        "reason",
        "execution_guard",
    }
)


SIGNAL_ALLOWED_KEYS = frozenset(
    {
        "brief_schema",
        "report_id",
        "status",
        "actionable",
        "generated_at",
        "expected_next_trade_date",
        "account_id_source",
        "account_status",
        "decision",
        "market_regime",
        "router",
        "deconcentration_state",
        "data_quality",
    }
)


SIGNAL_DECISION_KEYS = frozenset(
    {
        "evidence_complete",
        "no_action_reason_code",
        "no_action_reason_present",
        "suppressed_recommendation_count",
        "trigger_codes",
    }
)


_NO_ACTION_REASON_CODES = {
    "NO_ACTION": "NO_ACTION_REASON_RECORDED_IN_BRIEF",
    "DATA_INSUFFICIENT": "DATA_INSUFFICIENT_REASON_RECORDED_IN_BRIEF",
}


TRIGGER_CODES = frozenset(
    {
        "ACCOUNT_LIFELINE",
        "CROSS_BORDER_PREMIUM",
        "DECONCENTRATION_GRIND_GUARDS",
        "DECONCENTRATION_MA60_PROTECT",
        "DECONCENTRATION_MONTHLY_WINDOW",
        "DECONCENTRATION_REBOUND",
        "DECONCENTRATION_TACTICAL_TAKE_PROFIT",
        "MARKET_COUNTER_EVIDENCE",
        "POSITION_20D_LOW_BREAK",
        "QUOTE_QUALITY_DEGRADED",
    }
)


OBSERVATION_TRIGGERS_UNPROJECTED = "observation_triggers_text_unprojected"


_SAFE_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:+/-]{0,63}$")


def _is_safe_code(value: object) -> bool:
    """状态/估值叶子字符串只允许机器码（枚举、日期、代码、版本号）。

    ASCII 码形判定是**白名单**：中文自由文本（如「减仓三百股，限价一元二角」）、
    空白与标点一律不满足，因此无需枚举坏词。
    """
    return isinstance(value, str) and bool(_SAFE_CODE_RE.match(value))


def _require_safe_code(value: object, *, label: str) -> str:
    if not _is_safe_code(value):
        raise LedgerRefusal(f"{label} 必须是机器码字符串，拒绝自由文本: {value!r}")
    return str(value)


MARKET_REGIME_TIERS = frozenset({"OFFENSIVE", "STRUCTURAL", "RECOVERY", "DEFENSIVE"})

# 路由有效档位可以比原始市场档位多一个冰点窗口档；原始 regime/raw_regime 仍只允许四档。
EFFECTIVE_REGIME_TIERS = frozenset(MARKET_REGIME_TIERS | {"ICE_10"})


MARKET_STYLE_TIERS = frozenset({"GROWTH_LEADING", "VALUE_LEADING", "BALANCED"})


CIRCUIT_BREAKER_STATUSES = frozenset({"NORMAL", "L1_WARN", "L2_LOCKED"})


SUB_STRATEGY_STATUSES = frozenset(
    {"ACTIVE", "STOP_ONLY", "REDUCE_ONLY", "LOCKED_PENDING_VALIDATION"}
)


SUB_STRATEGY_KEYS = frozenset({"s_deconcentrate", "s_base_super_etf", "s_stock_swing"})


DECONCENTRATION_PLAN_STATUSES = frozenset({"ACTIVE", "COMPLETED", "CANCELLED", "UNINITIALIZED"})


DECONCENTRATION_PLAN_MODES = frozenset({"STANDARD", "BOTTOM_GRIND_25"})


DOWNSIDE_PROTECT_MODES = frozenset({"MA60", "SUPPORT_FLOOR"})


TRANCHE_TRIGGER_REASONS = frozenset(
    {
        "MONTHLY_SCHEDULE",
        "REBOUND_8PCT",
        "BREAKDOWN_MA60",
        "BREAKDOWN_SUPPORT_FLOOR",
        "GRIND_OVERSOLD_RELOAD",
        "GRIND_TACTICAL_TAKE_PROFIT",
        "GRIND_OVERWEIGHT_DRIFT_HARVEST",
    }
)


COST_BASIS_VALUES = frozenset({"broker_diluted", "ledger_average"})


SIGNAL_MARKET_REGIME_KEYS = frozenset(
    {
        "regime",
        "raw_regime",
        "hysteresis_held",
        "crash_override",
        "style",
        "style_spread_20d_pp",
        "target_equity_bps",
        "defensive_cash_bps",
        "target_equity_pct",
        "defensive_cash_pct",
        "pct_above_ma60",
        "amount_vs_ma20",
        "limit_down",
        "hs300_above_ma60",
        "zz500_above_ma60",
        "cyb_above_ma60",
    }
)


SIGNAL_MARKET_REGIME_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "regime": ("enum", MARKET_REGIME_TIERS),
    "raw_regime": ("enum", MARKET_REGIME_TIERS),
    "style": ("enum", MARKET_STYLE_TIERS),
    "hysteresis_held": ("bool", None),
    "crash_override": ("bool", None),
    "hs300_above_ma60": ("bool?", None),
    "zz500_above_ma60": ("bool?", None),
    "cyb_above_ma60": ("bool?", None),
    "style_spread_20d_pp": ("number?", None),
    "target_equity_bps": ("number", None),
    "defensive_cash_bps": ("number", None),
    "target_equity_pct": ("number", None),
    "defensive_cash_pct": ("number", None),
    "pct_above_ma60": ("number?", None),
    "amount_vs_ma20": ("number?", None),
    "limit_down": ("number?", None),
}


SIGNAL_ROUTER_KEYS = frozenset(
    {
        "effective_regime",
        "circuit_breaker_status",
        "locked_until_trade_date",
        "l2_trigger_drawdown_bps",
        "post_breaker_equity_bps",
        "deconcentration_preemptive_active",
        "policy_version",
        "hwm_nav_cents",
        "hwm_date",
        "hwm_drawdown_pct",
        "lifeline_nav_cents",
        "lifeline_buffer_cents",
        "lifeline_buffer_pct",
        "sub_strategies",
    }
)


SIGNAL_ROUTER_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "effective_regime": ("enum", EFFECTIVE_REGIME_TIERS),
    "circuit_breaker_status": ("enum", CIRCUIT_BREAKER_STATUSES),
    "deconcentration_preemptive_active": ("bool", None),
    "policy_version": ("code", None),
    "locked_until_trade_date": ("date?", None),
    "hwm_date": ("date", None),
    "l2_trigger_drawdown_bps": ("number", None),
    "post_breaker_equity_bps": ("number", None),
    "hwm_nav_cents": ("number", None),
    "hwm_drawdown_pct": ("number", None),
    "lifeline_nav_cents": ("number", None),
    "lifeline_buffer_cents": ("number", None),
    "lifeline_buffer_pct": ("number", None),
    "sub_strategies": ("sub_strategies", None),
}


SIGNAL_DECONCENTRATION_KEYS = frozenset(
    {
        "plan_present",
        "plan_status",
        "plan_mode",
        "target_keep_bps",
        "target_keep_pct",
        "tactical_slot_bps",
        "tactical_slot_pct",
        "max_grind_weight_pct",
        "drift_harvest_trigger_pct",
        "preemptive_weight_threshold_pct",
        "normal_lifeline_pct",
        "reload_discount_pct",
        "take_profit_pct",
        "rebound_pct",
        "completed_swing_count",
        "live_weight_pct",
        "downside_protect_mode",
        "breakdown_ma60_2d",
        "next_monthly_trigger_date",
        "active_trigger_reason",
    }
)


SIGNAL_DECONCENTRATION_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "plan_present": ("bool", None),
    "breakdown_ma60_2d": ("bool", None),
    "active_trigger_reason": ("enum?", TRANCHE_TRIGGER_REASONS),
    "plan_status": ("enum", DECONCENTRATION_PLAN_STATUSES),
    "plan_mode": ("enum", DECONCENTRATION_PLAN_MODES),
    "downside_protect_mode": ("enum?", DOWNSIDE_PROTECT_MODES),
    "next_monthly_trigger_date": ("date?", None),
    "target_keep_bps": ("number", None),
    "target_keep_pct": ("number", None),
    "tactical_slot_bps": ("number", None),
    "tactical_slot_pct": ("number", None),
    "max_grind_weight_pct": ("number", None),
    "drift_harvest_trigger_pct": ("number", None),
    "preemptive_weight_threshold_pct": ("number", None),
    "normal_lifeline_pct": ("number", None),
    "reload_discount_pct": ("number", None),
    "take_profit_pct": ("number", None),
    "rebound_pct": ("number", None),
    "completed_swing_count": ("number", None),
    "live_weight_pct": ("number?", None),
}


SIGNAL_DATA_QUALITY_KEYS = frozenset({"status", "summary_status", "missing_fields"})


VALUATION_HOLDING_KEYS = frozenset(
    {
        "ts_code",
        "name",
        "quantity",
        "weight",
        "market_value_cents",
        "price_milli",
        "bar_quality",
        "price_source",
        "latest_bar_date",
        "diluted_cost_per_share",
        "diluted_total_cost_cents",
        "cost_basis",
    }
)


VALUATION_CONCENTRATION_KEYS = frozenset(
    {"hhi", "effective_positions", "equity_weight", "cash_ratio", "top_position"}
)


VALUATION_TOP_POSITION_KEYS = frozenset({"ts_code", "name", "weight"})


CONCENTRATION_NUMBER_KEYS = VALUATION_CONCENTRATION_KEYS.difference({"top_position"})


CONCENTRATION_TOP_POSITION_TYPES: dict[str, str] = {
    "ts_code": "code",
    "name": "text",
    "weight": "number",
}


VALUATION_RECONCILIATION_KEYS = frozenset({"lag_trade_days", "needs_reminder"})


RECONCILIATION_UPSTREAM_KEYS = frozenset({"lag_trade_days", "needs_reminder", "message_zh"})


RECONCILIATION_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "lag_trade_days": ("int?", None),
    "needs_reminder": ("bool", None),
}


PRINCIPAL_FIELDS = (
    "initial_principal_cents",
    "current_nav_cents",
    "to_principal_gap_cents",
    "to_principal_return_needed_pct",
    "loss_from_principal_pct",
)


PRINCIPAL_TYPES: dict[str, tuple[str, int | None]] = {
    "initial_principal_cents": ("int", 1),
    "current_nav_cents": ("int", 1),
    "to_principal_gap_cents": ("int", None),
    "to_principal_return_needed_pct": ("number", None),
    "loss_from_principal_pct": ("number", None),
}


HOLDING_REQUIRED_FIELDS = (
    "ts_code",
    "quantity",
    "weight",
    "market_value_cents",
    "price_milli",
    "bar_quality",
)


HOLDING_EXPECTED_FIELDS = (
    "name",
    "price_source",
    "latest_bar_date",
    "diluted_cost_per_share",
    "diluted_total_cost_cents",
    "cost_basis",
)


HOLDING_TYPES: dict[str, str] = {
    "ts_code": "code",
    "name": "text",
    "quantity": "int",
    "weight": "number",
    "market_value_cents": "int",
    "price_milli": "int",
    "bar_quality": "code",
    "price_source": "code",
    "latest_bar_date": "date?",
    "diluted_cost_per_share": "number?",
    "diluted_total_cost_cents": "int?",
    "cost_basis": "enum?",
}


HOLDING_ENUMS: dict[str, frozenset[str]] = {"cost_basis": COST_BASIS_VALUES}


ACCOUNT_EVENT_COLUMNS = (
    "event_id",
    "account_id",
    "event_type",
    "occurred_on",
    "settled_on",
    "ts_code",
    "quantity",
    "price_milli",
    "gross_cents",
    "fee_cents",
    "tax_cents",
    "cash_delta_cents",
    "ratio_num",
    "ratio_den",
    "reverses_event_id",
    "reversed_by",
    "note",
    "source",
    "recorded_at",
)


@dataclass(frozen=True)
class Draft:
    record_type: str
    natural_key: str
    as_of_trade_date: str
    content: dict[str, Any]
    source: dict[str, Any]
    policy: dict[str, str] | None
    missing_fields: tuple[str, ...]

    @property
    def content_hash(self) -> str:
        return content_hash(self.record_type, self.content, str(self.source["sha256"]))


@dataclass(frozen=True)
class Manifest:
    account_id: str
    earliest_eligible_day: str


def _require_mapping(value: object, *, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise LedgerRefusal(f"{label} 必须是 JSON object")
    return value


def _require_sequence(value: object, *, label: str) -> Sequence[Any]:
    if not isinstance(value, list):
        raise LedgerRefusal(f"{label} 必须是 JSON array")
    return value


def _require_str(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise LedgerRefusal(f"{label} 必须是非空字符串")
    return value


def _require_bool(value: object, *, label: str) -> bool:
    if not isinstance(value, bool):
        raise LedgerRefusal(f"{label} 必须是布尔值")
    return value


def _require_int(value: object, *, label: str, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LedgerRefusal(f"{label} 必须是整数")
    if minimum is not None and value < minimum:
        raise LedgerRefusal(f"{label} 必须 >= {minimum}")
    return value


def _require_number(value: object, *, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerRefusal(f"{label} 必须是数值")
    number = float(value)
    if not math.isfinite(number):
        raise LedgerRefusal(f"{label} 必须是有限数值")
    return number


def _validate_source(source: object) -> Mapping[str, Any]:
    payload = _require_mapping(source, label="event.source")
    if set(payload) != SOURCE_KEYS:
        raise LedgerCorruption("event.source 字段集合与协议不一致")
    _require_str(payload["kind"], label="event.source.kind")
    _require_mapping(payload["identity"], label="event.source.identity")
    _verify_hex64(payload["sha256"], label="event.source.sha256")
    fingerprint = payload["schema_fingerprint"]
    if fingerprint is not None:
        _verify_hex64(fingerprint, label="event.source.schema_fingerprint")
    return payload


def _validate_policy(policy: object, *, required: bool) -> Mapping[str, str] | None:
    if policy is None:
        if required:
            raise LedgerCorruption("brief 派生事件必须携带 policy 身份")
        return None
    payload = _require_mapping(policy, label="event.policy")
    if set(payload) != POLICY_KEYS:
        raise LedgerCorruption("event.policy 字段集合与协议不一致")
    for key in POLICY_KEYS:
        _require_str(payload[key], label=f"event.policy.{key}")
    return {key: str(value) for key, value in payload.items()}


def _validate_batch(batch: object) -> Mapping[str, Any]:
    payload = _require_mapping(batch, label="event.ingest_batch")
    if set(payload) != BATCH_KEYS:
        raise LedgerCorruption("event.ingest_batch 字段集合与协议不一致")
    identifier = _require_str(payload["id"], label="event.ingest_batch.id")
    if not identifier.startswith(BATCH_ID_PREFIX):
        raise LedgerCorruption("event.ingest_batch.id 必须带 BATCH- 前缀")
    ordinal = _require_int(payload["ordinal"], label="event.ingest_batch.ordinal", minimum=1)
    count = _require_int(payload["count"], label="event.ingest_batch.count", minimum=1)
    if ordinal > count:
        raise LedgerCorruption("event.ingest_batch.ordinal 必须在 1..count 内")
    return payload


def _validate_missing_fields(value: object) -> tuple[str, ...]:
    fields = _require_sequence(value, label="event.missing_fields")
    if any(not isinstance(item, str) or not item for item in fields):
        raise LedgerCorruption("event.missing_fields 必须是非空字符串数组")
    if len(set(fields)) != len(fields):
        raise LedgerCorruption("event.missing_fields 不得重复")
    return tuple(str(item) for item in fields)


SIGNAL_FORBIDDEN_KEYS = frozenset(
    {
        "legs",
        "quantity",
        "price_milli",
        "fees_cents",
        "gross_cents",
        "net_cents",
        "executable",
        "filled_quantity",
        "filled_price_milli",
        "executed_quantity",
        "executed_price_milli",
        "fills",
        "actual_fill",
        "execution_status",
    }
)


def _scan_forbidden_keys(value: object, *, label: str, forbidden: frozenset[str]) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if str(key) in forbidden:
                raise LedgerRefusal(f"{label} 不得包含 {key}（混类或成交语义）")
            _scan_forbidden_keys(item, label=f"{label}.{key}", forbidden=forbidden)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _scan_forbidden_keys(item, label=f"{label}[{index}]", forbidden=forbidden)


def _project_typed_value(
    value: object, *, label: str, kind: str, enum: frozenset[str] | None = None
) -> Any:
    """白名单优先的类型化叶子投影：只接受明确的机器码/枚举/数值/布尔/日期。

    自由文本（含中文「减仓三百股，限价一元二角」）在任何层级都不放行；这里不依赖
    坏词正则，而是要求字符串属于明确枚举或 ASCII 机器码集合。`kind` 末尾的 `?`
    表示该字段允许为 null（上游 `number | null`）。
    """
    nullable = kind.endswith("?")
    base = kind.rstrip("?")
    if value is None:
        if nullable:
            return None
        raise LedgerRefusal(f"{label} 不得为 null")
    if base == "bool":
        if not isinstance(value, bool):
            raise LedgerRefusal(f"{label} 必须是布尔值")
        return value
    if base == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise LedgerRefusal(f"{label} 必须是整数")
        if value < 0:
            raise LedgerRefusal(f"{label} 必须 >= 0")
        return value
    if base == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LedgerRefusal(f"{label} 必须是数值")
        number = float(value)
        if not math.isfinite(number):
            raise LedgerRefusal(f"{label} 不得是非有限数值")
        return value
    if base == "enum":
        if not isinstance(value, str) or enum is None or value not in enum:
            raise LedgerRefusal(f"{label} 不在封闭枚举内: {value!r}")
        return value
    if base == "text":
        # 发行人名称等中文标签：只要求字符串，不做 ASCII 码形或语义过滤。
        if not isinstance(value, str):
            raise LedgerRefusal(f"{label} 必须是字符串")
        return value
    if base == "code":
        return _require_safe_code(value, label=label)
    if base == "date":
        return _parse_ymd(value, label=label)
    if base == "sub_strategies":
        payload = _require_mapping(value, label=label)
        unknown = set(payload).difference(SUB_STRATEGY_KEYS)
        if unknown:
            raise LedgerRefusal(f"{label} 含未批准子策略键: {sorted(unknown)}")
        return {
            key: _project_typed_value(
                payload[key], label=f"{label}.{key}", kind="enum", enum=SUB_STRATEGY_STATUSES
            )
            for key in sorted(payload)
        }
    raise LedgerRefusal(f"{label} 未知的投影类型: {kind}")


def _project_typed_block(
    block: object,
    *,
    label: str,
    types: Mapping[str, tuple[str, frozenset[str] | None]],
    missing: list[str] | None = None,
    missing_prefix: str | None = None,
) -> dict[str, Any] | None:
    """开类型状态块：键白名单 + 每键显式类型。

    未知顶层键**丢弃并逐个披露**（`<prefix>.<key>_unprojected`）——上游键多于补遗
    允许集是正常的，静默丢弃会让账本无法解释缺失事实。已知键的类型不符属于污染，
    直接拒绝整份输入（不得混同于披露）。
    """
    if block is None:
        return None
    payload = _require_mapping(block, label=label)
    projected: dict[str, Any] = {}
    prefix = missing_prefix or label
    for key in sorted(payload):
        spec = types.get(str(key))
        if spec is None:
            if missing is not None:
                missing.append(f"{prefix}.{key}_unprojected")
            continue
        kind, enum = spec
        projected[str(key)] = _project_typed_value(
            payload[key], label=f"{label}.{key}", kind=kind, enum=enum
        )
    return projected


def _validate_typed_block(
    block: object,
    *,
    label: str,
    types: Mapping[str, tuple[str, frozenset[str] | None]],
) -> Mapping[str, Any] | None:
    if block is None:
        return None
    payload = _require_mapping(block, label=label)
    unknown = set(payload).difference(types)
    if unknown:
        raise LedgerCorruption(f"{label} 含未批准字段: {sorted(unknown)}")
    for key, value in payload.items():
        kind, enum = types[str(key)]
        _project_typed_value(value, label=f"{label}.{key}", kind=kind, enum=enum)
    return payload


DQ_STATUSES = frozenset({"OK", "DEGRADED", "INSUFFICIENT"})


DATA_QUALITY_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "status": ("enum", DQ_STATUSES),
    "summary_status": ("code", None),
    "missing_fields": ("codes", None),
}


VALUATION_TIER_NAMES = frozenset(
    {
        "market_data",
        "etf_price",
        "etf_share_adjustment",
        "account_identity",
        "account_trade_completeness",
        "research_evidence",
        "trade_plan_executability",
    }
)


VALUATION_DQ_TOP_KEYS = frozenset(
    {
        "status",
        "summary_status",
        "missing_fields",
        "quotes",
        "market_report",
        "screening",
        "tiers",
    }
)


VALUATION_DQ_DROPPED_KEYS = frozenset({"notes"})


VALUATION_QUOTES_KEYS = frozenset({"ready", "stale", "not_ready", "missing"})


VALUATION_MARKET_REPORT_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "available": ("bool", None),
    "report_id": ("code?", None),
    "as_of_trade_date": ("date?", None),
    "freshness": ("code", None),
}


VALUATION_SCREENING_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "status": ("code", None),
    "missing_tables": ("codes", None),
}


VALUATION_TIER_TYPES: dict[str, tuple[str, frozenset[str] | None]] = {
    "status": ("code", None),
    "as_of": ("date?", None),
    "verified": ("bool", None),
    "ready": ("codes", None),
    "not_ready": ("codes", None),
}


VALUATION_TIER_DROPPED_KEYS = frozenset({"detail"})


def _project_missing_field_codes(value: object, *, label: str) -> list[str]:
    items = _require_sequence(value, label=label)
    return [_require_safe_code(item, label=f"{label}[{index}]") for index, item in enumerate(items)]


def _project_data_quality(
    data_quality: Mapping[str, Any], *, missing: list[str] | None = None
) -> dict[str, Any]:
    """SIGNAL 的 data_quality 只落状态/摘要/缺失字段（补遗 2 §2）。

    其余上游键（`quotes`/`market_report`/`screening`/`tiers`/`notes`）在 SIGNAL 一律
    不落盘，但逐个披露为 `data_quality.<key>_unprojected`；完整质量事实进入 VALUATION。
    """
    payload: dict[str, Any] = {}
    for key in ("status", "summary_status", "missing_fields"):
        if key not in data_quality:
            continue
        kind, enum = DATA_QUALITY_TYPES[key]
        if key == "missing_fields":
            payload[key] = _project_missing_field_codes(
                data_quality[key], label="data_quality.missing_fields"
            )
        else:
            payload[key] = _project_typed_value(
                data_quality[key], label=f"data_quality.{key}", kind=kind, enum=enum
            )
    if missing is not None:
        for key in sorted(data_quality):
            if key not in SIGNAL_DATA_QUALITY_KEYS:
                missing.append(f"data_quality.{key}_unprojected")
    return payload


def _validate_data_quality(data_quality: Mapping[str, Any]) -> None:
    unknown = set(data_quality).difference(SIGNAL_DATA_QUALITY_KEYS)
    if unknown:
        raise LedgerCorruption(f"SIGNAL data_quality 含未批准字段: {sorted(unknown)}")
    for key, value in data_quality.items():
        kind, enum = DATA_QUALITY_TYPES[key]
        if key == "missing_fields":
            _project_missing_field_codes(value, label=f"SIGNAL.data_quality.{key}")
        else:
            _project_typed_value(
                value,
                label=f"SIGNAL.data_quality.{key}",
                kind=kind,
                enum=enum,
            )


def _project_valuation_data_quality(
    data_quality: Mapping[str, Any], *, missing: list[str]
) -> dict[str, Any]:
    """VALUATION 的 data_quality：闭类型键集合 + 显式叶类型。

    - 顶层只允许 `status/summary_status/missing_fields/quotes/market_report/screening/tiers`；
      `notes` 识别后丢弃并披露；其它未知键 = 篡改，拒绝。
    - `quotes`/`market_report`/`screening`/`tiers` 的子键是封闭的，未知子键拒绝。
    - `tiers` 只允许 7 个固定档；每档 `detail` 丢弃并披露，未知键拒绝。
    """
    projected: dict[str, Any] = {}
    for key in sorted(data_quality):
        value = data_quality[key]
        if key in VALUATION_DQ_DROPPED_KEYS:
            missing.append(f"data_quality.{key}_unprojected")
            continue
        if key not in VALUATION_DQ_TOP_KEYS:
            raise LedgerRefusal(f"data_quality 含未批准字段: {key!r}")
        if key == "missing_fields":
            projected[key] = _project_missing_field_codes(
                value, label="data_quality.missing_fields"
            )
        elif key in DATA_QUALITY_TYPES:
            kind, enum = DATA_QUALITY_TYPES[key]
            projected[key] = _project_typed_value(
                value, label=f"data_quality.{key}", kind=kind, enum=enum
            )
        elif key == "quotes":
            quotes = _require_mapping(value, label="data_quality.quotes")
            unknown = set(quotes).difference(VALUATION_QUOTES_KEYS)
            if unknown:
                raise LedgerRefusal(f"data_quality.quotes 含未批准字段: {sorted(unknown)}")
            projected[key] = {
                name: _project_missing_field_codes(
                    quotes[name], label=f"data_quality.quotes.{name}"
                )
                for name in sorted(quotes)
            }
        elif key == "market_report":
            projected[key] = _project_closed_block(
                value,
                label="data_quality.market_report",
                types=VALUATION_MARKET_REPORT_TYPES,
            )
        elif key == "screening":
            projected[key] = _project_closed_block(
                value,
                label="data_quality.screening",
                types=VALUATION_SCREENING_TYPES,
            )
        else:  # tiers
            tiers = _require_mapping(value, label="data_quality.tiers")
            unknown = set(tiers).difference(VALUATION_TIER_NAMES)
            if unknown:
                raise LedgerRefusal(f"data_quality.tiers 含未批准档位: {sorted(unknown)}")
            projected_tiers: dict[str, Any] = {}
            for name in sorted(tiers):
                tier = _require_mapping(tiers[name], label=f"data_quality.tiers.{name}")
                unknown_tier = (
                    set(tier)
                    .difference(VALUATION_TIER_TYPES)
                    .difference(VALUATION_TIER_DROPPED_KEYS)
                )
                if unknown_tier:
                    raise LedgerRefusal(
                        f"data_quality.tiers.{name} 含未批准字段: {sorted(unknown_tier)}"
                    )
                projected_tiers[name] = {}
                for dropped in sorted(VALUATION_TIER_DROPPED_KEYS.intersection(tier)):
                    missing.append(f"data_quality.tiers.{name}.{dropped}_unprojected")
                for field in sorted(set(tier).intersection(VALUATION_TIER_TYPES)):
                    kind, enum = VALUATION_TIER_TYPES[field]
                    if kind == "codes":
                        projected_tiers[name][field] = _project_missing_field_codes(
                            tier[field], label=f"data_quality.tiers.{name}.{field}"
                        )
                    else:
                        projected_tiers[name][field] = _project_typed_value(
                            tier[field],
                            label=f"data_quality.tiers.{name}.{field}",
                            kind=kind,
                            enum=enum,
                        )
            projected[key] = projected_tiers
    return projected


def _project_closed_block(
    block: object, *, label: str, types: Mapping[str, tuple[str, frozenset[str] | None]]
) -> dict[str, Any]:
    payload = _require_mapping(block, label=label)
    unknown = set(payload).difference(types)
    if unknown:
        raise LedgerRefusal(f"{label} 含未批准字段: {sorted(unknown)}")
    projected: dict[str, Any] = {}
    for key in sorted(payload):
        kind, enum = types[str(key)]
        if kind == "codes":
            projected[str(key)] = _project_missing_field_codes(payload[key], label=f"{label}.{key}")
        else:
            projected[str(key)] = _project_typed_value(
                payload[key], label=f"{label}.{key}", kind=kind, enum=enum
            )
    return projected


def _validate_valuation_data_quality(data_quality: Mapping[str, Any]) -> None:
    unknown = set(data_quality).difference(VALUATION_DQ_TOP_KEYS)
    if unknown:
        raise LedgerCorruption(f"VALUATION data_quality 含未批准字段: {sorted(unknown)}")
    for key, value in data_quality.items():
        if key == "missing_fields":
            _project_missing_field_codes(value, label=f"VALUATION.data_quality.{key}")
        elif key in DATA_QUALITY_TYPES:
            kind, enum = DATA_QUALITY_TYPES[key]
            _project_typed_value(value, label=f"VALUATION.data_quality.{key}", kind=kind, enum=enum)
        elif key == "quotes":
            quotes = _require_mapping(value, label="VALUATION data_quality.quotes")
            unknown_quotes = set(quotes).difference(VALUATION_QUOTES_KEYS)
            if unknown_quotes:
                raise LedgerCorruption(
                    f"VALUATION data_quality.quotes 含未批准字段: {sorted(unknown_quotes)}"
                )
            for name, codes in quotes.items():
                _project_missing_field_codes(codes, label=f"VALUATION.data_quality.quotes.{name}")
        elif key == "market_report":
            _validate_closed_block(
                value,
                label="VALUATION data_quality.market_report",
                types=VALUATION_MARKET_REPORT_TYPES,
            )
        elif key == "screening":
            _validate_closed_block(
                value,
                label="VALUATION data_quality.screening",
                types=VALUATION_SCREENING_TYPES,
            )
        else:  # tiers
            tiers = _require_mapping(value, label="VALUATION data_quality.tiers")
            unknown_tiers = set(tiers).difference(VALUATION_TIER_NAMES)
            if unknown_tiers:
                raise LedgerCorruption(
                    f"VALUATION data_quality.tiers 含未批准档位: {sorted(unknown_tiers)}"
                )
            for name, tier in tiers.items():
                payload = _require_mapping(tier, label=f"VALUATION data_quality.tiers.{name}")
                unknown_tier = set(payload).difference(VALUATION_TIER_TYPES)
                if unknown_tier:
                    raise LedgerCorruption(
                        f"VALUATION data_quality.tiers.{name} 含未批准字段: {sorted(unknown_tier)}"
                    )
                for field, item in payload.items():
                    kind, enum = VALUATION_TIER_TYPES[field]
                    if kind == "codes":
                        _project_missing_field_codes(
                            item, label=f"VALUATION.data_quality.tiers.{name}.{field}"
                        )
                    else:
                        _project_typed_value(
                            item,
                            label=f"VALUATION.data_quality.tiers.{name}.{field}",
                            kind=kind,
                            enum=enum,
                        )


def _validate_closed_block(
    block: object, *, label: str, types: Mapping[str, tuple[str, frozenset[str] | None]]
) -> None:
    payload = _require_mapping(block, label=label)
    unknown = set(payload).difference(types)
    if unknown:
        raise LedgerCorruption(f"{label} 含未批准字段: {sorted(unknown)}")
    for key, value in payload.items():
        kind, enum = types[str(key)]
        if kind == "codes":
            _project_missing_field_codes(value, label=f"{label}.{key}")
        else:
            _project_typed_value(value, label=f"{label}.{key}", kind=kind, enum=enum)


def _validate_state_block(
    block: object,
    *,
    label: str,
    types: Mapping[str, tuple[str, frozenset[str] | None]],
) -> Mapping[str, Any] | None:
    return _validate_typed_block(block, label=label, types=types)


def _project_trigger_codes(first_section: Mapping[str, Any]) -> list[str] | None:
    raw = first_section.get("trigger_codes")
    if raw is None:
        return None
    codes = _require_sequence(raw, label="brief.first_section.trigger_codes")
    if not codes:
        # 空数组等同于上游未提供结构化码：省略该键并显式记缺失。
        return None
    projected: list[str] = []
    for index, code in enumerate(codes):
        value = _require_str(code, label=f"brief.first_section.trigger_codes[{index}]")
        if value not in TRIGGER_CODES:
            raise LedgerRefusal(f"trigger_codes 不在封闭枚举内: {value!r}")
        projected.append(value)
    if len(set(projected)) != len(projected):
        raise LedgerRefusal("trigger_codes 不得重复")
    return projected


def _validate_signal_content(content: Mapping[str, Any], missing: tuple[str, ...]) -> None:
    if set(content) != SIGNAL_ALLOWED_KEYS:
        raise LedgerCorruption("SIGNAL content 字段集合与协议不一致")
    if content["brief_schema"] != BRIEF_SCHEMA:
        raise LedgerCorruption("SIGNAL brief_schema 与协议不一致")
    _verify_hex64(content["report_id"], label="SIGNAL report_id")
    if content["status"] not in BRIEF_STATUSES:
        raise LedgerCorruption("SIGNAL status 不在协议枚举内")
    _require_bool(content["actionable"], label="SIGNAL actionable")
    if content["actionable"] != (content["status"] == "ACTIONABLE"):
        raise LedgerCorruption("SIGNAL actionable 与 status 不一致")
    _require_aware_instant(content["generated_at"], label="SIGNAL generated_at")
    if content["expected_next_trade_date"] is not None:
        _parse_ymd(content["expected_next_trade_date"], label="SIGNAL expected_next_trade_date")
    if content["account_id_source"] is not None:
        _require_safe_code(content["account_id_source"], label="SIGNAL account_id_source")
    elif "account_id_source" not in missing:
        raise LedgerCorruption("SIGNAL account_id_source 为空但未记入 missing_fields")
    if content["account_status"] != REAL_ACCOUNT_STATUS:
        raise LedgerCorruption("SIGNAL account_status 与协议不一致")
    decision = _require_mapping(content["decision"], label="SIGNAL decision")
    if not set(decision).issubset(SIGNAL_DECISION_KEYS):
        raise LedgerCorruption("SIGNAL decision 含未批准字段")
    for required in (
        "evidence_complete",
        "no_action_reason_code",
        "no_action_reason_present",
        "suppressed_recommendation_count",
    ):
        if required not in decision:
            raise LedgerCorruption(f"SIGNAL decision.{required} 缺失")
    _require_bool(decision["evidence_complete"], label="SIGNAL decision.evidence_complete")
    if content["status"] == "DATA_INSUFFICIENT" and decision["evidence_complete"]:
        raise LedgerCorruption("DATA_INSUFFICIENT SIGNAL 不得声称 evidence_complete")
    if content["status"] != "DATA_INSUFFICIENT" and not decision["evidence_complete"]:
        raise LedgerCorruption("非 DATA_INSUFFICIENT SIGNAL 必须 evidence_complete")
    if decision["no_action_reason_code"] is not None:
        code = decision["no_action_reason_code"]
        if not isinstance(code, str) or code not in _NO_ACTION_REASON_CODES.values():
            raise LedgerCorruption(
                f"SIGNAL decision.no_action_reason_code 不在封闭枚举内: {code!r}"
            )
    _require_bool(
        decision["no_action_reason_present"], label="SIGNAL decision.no_action_reason_present"
    )
    if "trigger_codes" in decision:
        codes = _require_sequence(decision["trigger_codes"], label="SIGNAL trigger_codes")
        if not codes:
            raise LedgerCorruption("SIGNAL trigger_codes 存在时不得为空")
        for code in codes:
            if not isinstance(code, str) or code not in TRIGGER_CODES:
                raise LedgerCorruption(f"SIGNAL trigger_codes 不在封闭枚举内: {code!r}")
        if len(set(codes)) != len(codes):
            raise LedgerCorruption("SIGNAL trigger_codes 不得重复")
        if OBSERVATION_TRIGGERS_UNPROJECTED in missing:
            raise LedgerCorruption("SIGNAL 已有 trigger_codes 却声明文本未投影")
    elif OBSERVATION_TRIGGERS_UNPROJECTED not in missing:
        raise LedgerCorruption(
            "SIGNAL 缺少 trigger_codes 时必须把 "
            f"{OBSERVATION_TRIGGERS_UNPROJECTED} 记入 missing_fields"
        )
    _require_int(
        decision["suppressed_recommendation_count"],
        label="SIGNAL decision.suppressed_recommendation_count",
        minimum=0,
    )
    market_regime = _validate_state_block(
        content["market_regime"],
        label="SIGNAL market_regime",
        types=SIGNAL_MARKET_REGIME_TYPES,
    )
    router = _validate_state_block(
        content["router"], label="SIGNAL router", types=SIGNAL_ROUTER_TYPES
    )
    deconcentration = _validate_state_block(
        content["deconcentration_state"],
        label="SIGNAL deconcentration_state",
        types=SIGNAL_DECONCENTRATION_TYPES,
    )
    for name, value in (
        ("v3_cockpit.market_regime", market_regime),
        ("v3_cockpit.router", router),
        ("v3_cockpit.deconcentration", deconcentration),
    ):
        if value is None and name not in missing:
            raise LedgerCorruption(f"SIGNAL {name} 为空但未记入 missing_fields")
    data_quality = _require_mapping(content["data_quality"], label="SIGNAL data_quality")
    _validate_data_quality(data_quality)
    for key in ("status", "summary_status", "missing_fields"):
        if key not in data_quality and f"data_quality.{key}" not in missing:
            raise LedgerCorruption(f"SIGNAL data_quality.{key} 缺失但未记入 missing_fields")
    _scan_forbidden_keys(content, label="SIGNAL", forbidden=SIGNAL_FORBIDDEN_KEYS)
    complete = decision["evidence_complete"]
    if complete and (market_regime is None or router is None):
        raise LedgerCorruption("SIGNAL evidence_complete 但缺少核心 V3 状态")
    if not complete and not missing:
        raise LedgerCorruption("不完整的 SIGNAL 必须显式列出 missing_fields")


def _project_action(action: object) -> dict[str, Any]:
    """上游 action → RECOMMENDATION action：显式键白名单。

    已知的上游展示/派生键（`illustrative`、`fact_meta`、腿的 `name/lots/...`）被剥离；
    其余未批准键（含所有成交字段）一律拒绝。
    """
    payload = _require_mapping(action, label="RECOMMENDATION action")
    for key in payload:
        if key in FORBIDDEN_RECOMMENDATION_KEYS:
            raise LedgerRefusal(f"recommendation 不得混入成交字段: {key}")
    unknown = set(payload).difference(ACTION_ALLOWED_KEYS).difference(ACTION_STRIPPED_UPSTREAM_KEYS)
    if unknown:
        raise LedgerRefusal(
            f"action 含未批准字段: {sorted(unknown)}；RECOMMENDATION 只允许 "
            f"{sorted(ACTION_ALLOWED_KEYS)}"
        )
    legs_raw = _require_sequence(payload.get("legs"), label="action.legs")
    projected_legs: list[dict[str, Any]] = []
    for index, raw_leg in enumerate(legs_raw):
        leg = _require_mapping(raw_leg, label=f"action.legs[{index}]")
        for key in leg:
            if key in FORBIDDEN_RECOMMENDATION_KEYS:
                raise LedgerRefusal(f"recommendation leg 不得混入成交字段: {key}")
        unknown_leg = set(leg).difference(LEG_ALLOWED_KEYS).difference(LEG_STRIPPED_UPSTREAM_KEYS)
        if unknown_leg:
            raise LedgerRefusal(
                f"action.legs[{index}] 含未批准字段: {sorted(unknown_leg)}；"
                f"腿只允许 {sorted(LEG_ALLOWED_KEYS)}"
            )
        projected_legs.append(
            {key: copy.deepcopy(leg[key]) for key in LEG_ALLOWED_KEYS if key in leg}
        )
    projected = {
        key: copy.deepcopy(payload[key])
        for key in ACTION_ALLOWED_KEYS.difference({"legs"})
        if key in payload
    }
    projected["legs"] = projected_legs
    # 上游 `ActionPlan.priority` 可选；与 cockpit actions_summary 一致回退 P3。
    if projected.get("priority") is None:
        projected["priority"] = "P3"
    return projected


def _validate_action(action: object) -> Mapping[str, Any]:
    payload = _require_mapping(action, label="RECOMMENDATION action")
    unknown = set(payload).difference(ACTION_ALLOWED_KEYS)
    if unknown:
        raise LedgerRefusal(f"action 含未批准字段: {sorted(unknown)}")
    for key in payload:
        if key in FORBIDDEN_RECOMMENDATION_KEYS:
            raise LedgerRefusal(f"recommendation 不得混入成交字段: {key}")
    missing = ACTION_ALLOWED_KEYS.difference(payload)
    if missing:
        raise LedgerRefusal(f"action 缺少必需字段: {sorted(missing)}")
    priority = _require_str(payload["priority"], label="action.priority")
    if priority not in ACTION_PRIORITIES:
        raise LedgerRefusal(f"action.priority 不在协议枚举内: {priority}")
    kind = _require_str(payload["kind"], label="action.kind")
    if kind not in ACTION_KINDS:
        raise LedgerRefusal(f"action.kind 不在协议枚举内: {kind}")
    _require_str(payload["code"], label="action.code")
    _require_int(payload["rank"], label="action.rank", minimum=1)
    _require_str(payload["title"], label="action.title")
    for key in (
        "reasons",
        "counter_evidence",
        "triggers",
        "invalidation_conditions",
        "risk_impact",
    ):
        values = _require_sequence(payload[key], label=f"action.{key}")
        if any(not isinstance(item, str) for item in values):
            raise LedgerRefusal(f"action.{key} 必须是字符串数组")
    if payload["fees_cents"] is not None:
        _require_int(payload["fees_cents"], label="action.fees_cents", minimum=0)
    _require_bool(payload["fees_assumed"], label="action.fees_assumed")
    legs = _require_sequence(payload["legs"], label="action.legs")
    if not legs:
        raise LedgerRefusal("action.legs 不得为空：没有腿的动作不是 recommendation")
    for index, raw_leg in enumerate(legs):
        leg = _require_mapping(raw_leg, label=f"action.legs[{index}]")
        unknown_leg = set(leg).difference(LEG_ALLOWED_KEYS)
        if unknown_leg:
            raise LedgerRefusal(f"action.legs[{index}] 含未批准字段: {sorted(unknown_leg)}")
        for key in leg:
            if key in FORBIDDEN_RECOMMENDATION_KEYS:
                raise LedgerRefusal(f"recommendation leg 不得混入成交字段: {key}")
        if set(leg) != LEG_ALLOWED_KEYS:
            raise LedgerRefusal(
                f"action.legs[{index}] 缺少必需字段: {sorted(LEG_ALLOWED_KEYS.difference(leg))}"
            )
        side = _require_str(leg["side"], label=f"action.legs[{index}].side")
        if side not in LEG_SIDES:
            raise LedgerRefusal(f"action.legs[{index}].side 不在协议枚举内: {side}")
        _require_str(leg["ts_code"], label=f"action.legs[{index}].ts_code")
        executable = _require_bool(leg["executable"], label=f"action.legs[{index}].executable")
        for field in ("quantity", "price_milli"):
            value = leg[field]
            if value is None:
                if executable:
                    raise LedgerRefusal(
                        f"action.legs[{index}].{field} 不得为 null：executable leg 必须有数值"
                    )
                continue
            _require_int(value, label=f"action.legs[{index}].{field}", minimum=0)
    return payload


def _validate_recommendation_content(content: Mapping[str, Any], missing: tuple[str, ...]) -> None:
    required = {
        "brief_schema",
        "report_id",
        "status",
        "generated_at",
        "expected_execution_date",
        "action",
    }
    if set(content) != required:
        raise LedgerCorruption("RECOMMENDATION content 字段集合与协议不一致")
    if content["brief_schema"] != BRIEF_SCHEMA:
        raise LedgerCorruption("RECOMMENDATION brief_schema 与协议不一致")
    _verify_hex64(content["report_id"], label="RECOMMENDATION report_id")
    if content["status"] not in BRIEF_STATUSES:
        raise LedgerCorruption("RECOMMENDATION status 不在协议枚举内")
    if content["status"] == "DATA_INSUFFICIENT":
        raise LedgerCorruption("DATA_INSUFFICIENT 不得产生 RECOMMENDATION")
    _require_aware_instant(content["generated_at"], label="RECOMMENDATION generated_at")
    if content["expected_execution_date"] is not None:
        _parse_ymd(
            content["expected_execution_date"], label="RECOMMENDATION expected_execution_date"
        )
    elif "expected_execution_date" not in missing:
        raise LedgerCorruption("RECOMMENDATION expected_execution_date 为空但未记入 missing_fields")
    try:
        _validate_action(content["action"])
    except LedgerRefusal as error:
        raise LedgerCorruption(f"RECOMMENDATION action 非法: {error}") from error


def _project_holding(holding: object, *, index: int, missing: list[str]) -> dict[str, Any]:
    """上游 holding → VALUATION 估值事实白名单；`stance`/理由/研究块一律移除。

    白名单**只对 holdings[] 生效**：这里逐字段显式类型化，未知键不读取；
    非字符串/错误类型一律置 null 并记缺失，而不是原样落盘。
    """
    source = _require_mapping(holding, label=f"valuation holdings[{index}]")
    for field in HOLDING_REQUIRED_FIELDS:
        if field not in source:
            raise LedgerRefusal(f"valuation holdings[{index}].{field} 缺失")
    _require_str(source["ts_code"], label=f"holdings[{index}].ts_code")
    _require_int(source["quantity"], label=f"holdings[{index}].quantity", minimum=0)
    _require_number(source["weight"], label=f"holdings[{index}].weight")
    _require_int(
        source["market_value_cents"], label=f"holdings[{index}].market_value_cents", minimum=0
    )
    _require_int(source["price_milli"], label=f"holdings[{index}].price_milli", minimum=0)
    _require_str(source["bar_quality"], label=f"holdings[{index}].bar_quality")
    payload: dict[str, Any] = {}
    for field in sorted(VALUATION_HOLDING_KEYS):
        if field not in source or source[field] is None:
            payload[field] = None
            continue
        value = source[field]
        kind = HOLDING_TYPES[field]
        if field in HOLDING_REQUIRED_FIELDS:
            payload[field] = _project_holding_leaf(
                value, label=f"holdings[{index}].{field}", kind=kind, field=field
            )
            continue
        try:
            payload[field] = _project_holding_leaf(
                value, label=f"holdings[{index}].{field}", kind=kind, field=field
            )
        except LedgerRefusal:
            payload[field] = None
            missing.append(f"holdings[{index}].{field}_type_invalid")
    for field in HOLDING_EXPECTED_FIELDS:
        if payload.get(field) is None:
            missing.append(f"holdings[{index}].{field}")
    return payload


def _project_holding_leaf(value: object, *, label: str, kind: str, field: str) -> Any:
    enum = HOLDING_ENUMS.get(field)
    return _project_typed_value(value, label=label, kind=kind, enum=enum)


def _validate_holding(holding: object, *, index: int, missing: list[str]) -> Mapping[str, Any]:
    source = _require_mapping(holding, label=f"valuation holdings[{index}]")
    if set(source) != VALUATION_HOLDING_KEYS:
        raise LedgerCorruption(
            f"valuation holdings[{index}] 字段集合与补遗 2 不一致: "
            f"{sorted(set(source).symmetric_difference(VALUATION_HOLDING_KEYS))}"
        )
    for field in HOLDING_REQUIRED_FIELDS:
        if source[field] is None:
            raise LedgerCorruption(f"valuation holdings[{index}].{field} 不得为 null")
    for field, kind in HOLDING_TYPES.items():
        value = source[field]
        if value is None:
            continue
        try:
            _project_holding_leaf(value, label=f"holdings[{index}].{field}", kind=kind, field=field)
        except LedgerRefusal as error:
            raise LedgerCorruption(f"VALUATION {error}") from error
    for field in HOLDING_EXPECTED_FIELDS:
        if source[field] is None:
            missing.append(f"holdings[{index}].{field}")
    return source


def _validate_valuation_content(content: Mapping[str, Any], missing: tuple[str, ...]) -> None:
    if missing != tuple(sorted(set(missing))):
        raise LedgerCorruption("VALUATION missing_fields 必须排序且去重")
    required = {
        "brief_schema",
        "report_id",
        "status",
        "generated_at",
        "principal",
        "holdings",
        "concentration",
        "reconciliation_reminder",
        "data_quality",
    }
    if set(content) != required:
        raise LedgerCorruption("VALUATION content 字段集合与协议不一致")
    if content["brief_schema"] != BRIEF_SCHEMA:
        raise LedgerCorruption("VALUATION brief_schema 与协议不一致")
    _verify_hex64(content["report_id"], label="VALUATION report_id")
    if content["status"] not in BRIEF_STATUSES:
        raise LedgerCorruption("VALUATION status 不在协议枚举内")
    if content["status"] == "DATA_INSUFFICIENT":
        raise LedgerCorruption("DATA_INSUFFICIENT 不得产生 VALUATION")
    _require_aware_instant(content["generated_at"], label="VALUATION generated_at")
    principal = _require_mapping(content["principal"], label="VALUATION principal")
    _validate_principal(principal)
    holdings = _require_sequence(content["holdings"], label="VALUATION holdings")
    derived_missing: list[str] = []
    for index, holding in enumerate(holdings):
        _validate_holding(holding, index=index, missing=derived_missing)
    _validate_concentration(content["concentration"])
    if content["concentration"] is None:
        derived_missing.append("concentration")
    _validate_reconciliation(content["reconciliation_reminder"])
    if content["reconciliation_reminder"] is None:
        derived_missing.append("v3_cockpit.reconciliation_reminder")
    _validate_valuation_data_quality(
        _require_mapping(content["data_quality"], label="VALUATION data_quality")
    )
    if not set(derived_missing).issubset(set(missing)):
        raise LedgerCorruption("VALUATION missing_fields 未显式覆盖全部缺失字段")


def _validate_concentration(concentration: object) -> None:
    if concentration is None:
        return
    payload = _require_mapping(concentration, label="VALUATION concentration")
    unknown = set(payload).difference(VALUATION_CONCENTRATION_KEYS)
    if unknown:
        raise LedgerCorruption(f"VALUATION concentration 含未批准字段: {sorted(unknown)}")
    for key, value in payload.items():
        if key == "top_position":
            if value is None:
                # 上游允许 null（无持仓/空账户），合法。
                continue
            if not isinstance(value, Mapping):
                raise LedgerCorruption(
                    "VALUATION concentration.top_position 必须是 JSON object 或 null"
                )
            unknown_top = set(value).difference(VALUATION_TOP_POSITION_KEYS)
            if unknown_top:
                raise LedgerCorruption(
                    f"VALUATION concentration.top_position 含未批准字段: {sorted(unknown_top)}"
                )
            _validate_concentration_top(value)
        elif key in CONCENTRATION_NUMBER_KEYS:
            _project_typed_value(value, label=f"concentration.{key}", kind="number?")
        else:
            raise LedgerCorruption(f"VALUATION concentration.{key} 必须是数值")


def _validate_concentration_top(top: Mapping[str, Any]) -> None:
    for name, kind in CONCENTRATION_TOP_POSITION_TYPES.items():
        if name in top:
            _project_typed_value(top[name], label=f"concentration.top_position.{name}", kind=kind)


def _validate_reconciliation(reminder: object) -> None:
    if reminder is None:
        return
    payload = _require_mapping(reminder, label="VALUATION reconciliation_reminder")
    unknown = set(payload).difference(RECONCILIATION_TYPES)
    if unknown:
        raise LedgerCorruption(f"VALUATION reconciliation_reminder 含未批准字段: {sorted(unknown)}")
    for key, value in payload.items():
        kind, enum = RECONCILIATION_TYPES[str(key)]
        _project_typed_value(value, label=f"reconciliation_reminder.{key}", kind=kind, enum=enum)


def _validate_principal(principal: Mapping[str, Any]) -> None:
    unknown = set(principal).difference(PRINCIPAL_FIELDS)
    if unknown:
        raise LedgerCorruption(f"VALUATION principal 含未批准字段: {sorted(unknown)}")
    for field, (kind, minimum) in PRINCIPAL_TYPES.items():
        if field not in principal:
            raise LedgerCorruption(f"VALUATION principal.{field} 缺失")
        value = principal[field]
        if kind == "int":
            _require_int(value, label=f"principal.{field}", minimum=minimum)
        else:
            _project_typed_value(value, label=f"principal.{field}", kind="number")


def _validate_fill_content(content: Mapping[str, Any]) -> None:
    required = {
        "schema",
        "account_id",
        "event_id",
        "event_type",
        "occurred_on",
        "settled_on",
        "ts_code",
        "quantity",
        "price_milli",
        "gross_cents",
        "fee_cents",
        "tax_cents",
        "cash_delta_cents",
        "ratio_num",
        "ratio_den",
        "reverses_event_id",
        "reversed_by",
        "note",
        "source",
        "recorded_at",
    }
    if set(content) != required:
        raise LedgerCorruption("CONFIRMED_FILL content 字段集合与协议不一致")
    if content["schema"] != "financemcp.account_event/1.0":
        raise LedgerCorruption("CONFIRMED_FILL schema 与协议不一致")
    _require_str(content["account_id"], label="fill.account_id")
    _require_str(content["event_id"], label="fill.event_id")
    if content["event_type"] not in CONFIRMED_FILL_EVENT_TYPES:
        raise LedgerCorruption("CONFIRMED_FILL event_type 不在协议枚举内")
    _parse_ymd(content["occurred_on"], label="fill.occurred_on")
    if content["settled_on"] is not None:
        _parse_ymd(content["settled_on"], label="fill.settled_on")
    _require_str(content["ts_code"], label="fill.ts_code")
    _require_int(content["quantity"], label="fill.quantity", minimum=1)
    _require_int(content["price_milli"], label="fill.price_milli", minimum=1)
    _require_int(content["gross_cents"], label="fill.gross_cents", minimum=0)
    _require_int(content["fee_cents"], label="fill.fee_cents", minimum=0)
    _require_int(content["tax_cents"], label="fill.tax_cents", minimum=0)
    _require_int(content["cash_delta_cents"], label="fill.cash_delta_cents")
    if content["source"] not in CONFIRMED_FILL_SOURCES:
        raise LedgerCorruption("CONFIRMED_FILL source 必须是券商对账单")
    if content["reversed_by"] is not None:
        # 协议 §4：只有 `reversed_by IS NULL` 才可导入；空串不是 NULL。
        raise LedgerCorruption("CONFIRMED_FILL 不得是已撤销/带撤销标记的成交")
    _require_aware_instant(content["recorded_at"], label="fill.recorded_at")


def _validate_reason_content(content: Mapping[str, Any]) -> None:
    required = {
        "schema",
        "recommendation_event_id",
        "reason_code",
        "scope",
        "reason_note",
        "decided_on",
    }
    if set(content) != required:
        raise LedgerCorruption("UNEXECUTED_REASON content 字段集合与协议不一致")
    if content["schema"] != REASON_SCHEMA:
        raise LedgerCorruption("UNEXECUTED_REASON schema 与协议不一致")
    _require_str(content["recommendation_event_id"], label="reason.recommendation_event_id")
    if content["reason_code"] not in REASON_CODES:
        raise LedgerCorruption("UNEXECUTED_REASON reason_code 不在协议枚举内")
    if content["scope"] not in REASON_SCOPES:
        raise LedgerCorruption("UNEXECUTED_REASON scope 不在协议枚举内")
    note = _require_str(content["reason_note"], label="reason.reason_note").strip()
    if not note:
        raise LedgerCorruption("UNEXECUTED_REASON reason_note 不得为空白")
    _parse_ymd(content["decided_on"], label="reason.decided_on")


def _validate_content(record_type: str, content: object, missing: tuple[str, ...]) -> None:
    payload = _require_mapping(content, label=f"{record_type}.content")
    try:
        if record_type == "SIGNAL":
            _validate_signal_content(payload, missing)
        elif record_type == "RECOMMENDATION":
            _validate_recommendation_content(payload, missing)
        elif record_type == "VALUATION":
            _validate_valuation_content(payload, missing)
        elif record_type == "CONFIRMED_FILL":
            _validate_fill_content(payload)
        elif record_type == "UNEXECUTED_REASON":
            _validate_reason_content(payload)
        else:
            raise LedgerCorruption(f"未知 record_type: {record_type}")
    except LedgerRefusal as error:
        raise LedgerCorruption(f"{record_type} content 非法: {error}") from error


def _validate_event(event: object, *, record_type: str, manifest: Manifest) -> Mapping[str, Any]:
    payload = _require_mapping(event, label=f"{record_type} event")
    if set(payload) != ENVELOPE_KEYS:
        raise LedgerCorruption("事件信封字段集合与协议不一致")
    if payload["record_type"] != record_type:
        raise LedgerCorruption(f"事件 record_type 与文件不一致: {payload['record_type']}")
    if payload["ledger_version"] != LEDGER_VERSION:
        raise LedgerCorruption("事件 ledger_version 与协议不一致")
    if payload["protocol_commit"] != PROTOCOL_COMMIT:
        raise LedgerCorruption("事件 protocol_commit 与协议不一致")
    if payload["account_id"] != manifest.account_id:
        raise LedgerCorruption("事件 account_id 与 manifest 不一致")
    as_of = _parse_ymd(payload["as_of_trade_date"], label="event.as_of_trade_date")
    if as_of < manifest.earliest_eligible_day:
        raise LedgerCorruption("事件早于最早合格日")
    natural_key = _require_str(payload["natural_key"], label="event.natural_key")
    if not natural_key.startswith(f"{record_type}:"):
        raise LedgerCorruption(f"事件 natural_key 必须带 {record_type}: 前缀")
    source = _validate_source(payload["source"])
    expected_source_kind = {
        "SIGNAL": "financemcp_daily_brief",
        "RECOMMENDATION": "financemcp_daily_brief",
        "VALUATION": "financemcp_daily_brief",
        "CONFIRMED_FILL": "financemcp_portfolio_sqlite",
        "UNEXECUTED_REASON": "explicit_operator_input",
    }[record_type]
    if source["kind"] != expected_source_kind:
        raise LedgerCorruption(
            f"{record_type} source.kind 必须是 {expected_source_kind}，实际 {source['kind']!r}"
        )
    missing = _validate_missing_fields(payload["missing_fields"])
    status = payload["content"].get("status") if isinstance(payload["content"], Mapping) else None
    policy_required = record_type in {"RECOMMENDATION", "VALUATION"} or (
        record_type == "SIGNAL" and status != "DATA_INSUFFICIENT"
    )
    _validate_policy(payload["policy"], required=policy_required)
    _validate_batch(payload["ingest_batch"])
    recorded_at = _require_aware_instant(payload["recorded_at"], label="event.recorded_at")
    if _ymd_of(recorded_at) < as_of:
        raise LedgerCorruption("事件 recorded_at 早于 as_of_trade_date")
    declared_hash = _verify_hex64(payload["content_hash"], label="event.content_hash")
    source_sha = _verify_hex64(source["sha256"], label="event.source.sha256")
    actual_hash = content_hash(
        record_type,
        _require_mapping(payload["content"], label="event.content"),
        source_sha,
    )
    if declared_hash != actual_hash:
        raise LedgerCorruption("事件 content_hash 与其 content 不一致")
    if payload["event_id"] != event_id_for(actual_hash):
        raise LedgerCorruption("事件 event_id 与其 content_hash 不一致")
    _validate_content(record_type, payload["content"], missing)
    if (
        record_type == "CONFIRMED_FILL"
        and payload["content"]["account_id"] != payload["account_id"]
    ):
        raise LedgerCorruption("CONFIRMED_FILL content.account_id 与事件 account_id 不一致")
    if not isinstance(natural_key, str) or not natural_key:
        raise LedgerCorruption("事件 natural_key 必须非空")
    _verify_hex64(payload["prev_event_hash"], label="event.prev_event_hash")
    declared_event_hash = _verify_hex64(payload["event_hash"], label="event.event_hash")
    material = {key: value for key, value in payload.items() if key != "event_hash"}
    if sha256_text(canonical_json(material)) != declared_event_hash:
        raise LedgerCorruption("事件 event_hash 与完整行内容不一致")
    return payload
