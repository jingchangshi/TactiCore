"""FinanceMCP brief / 只读账户成交 / 显式未执行原因的入库投影。"""

from __future__ import annotations

import copy
import json
import math
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from tacticore.ledger import codec
from tacticore.ledger.codec import (
    SHANGHAI,
    _iso_day,
    _parse_ymd,
    _reject_json_constant,
    _require_aware_instant,
    _shanghai,
    _verify_hex64,
    _ymd_of,
    canonical_json,
    sha256_bytes,
    sha256_text,
)
from tacticore.ledger.errors import LedgerRefusal
from tacticore.ledger.schema import (
    _NO_ACTION_REASON_CODES,
    ACCOUNT_EVENT_COLUMNS,
    BRIEF_SCHEMA,
    BRIEF_STATUSES,
    CONCENTRATION_NUMBER_KEYS,
    CONCENTRATION_TOP_POSITION_TYPES,
    CONFIRMED_FILL_SOURCES,
    EARLIEST_ELIGIBLE_DAY,
    LEDGER_ACCOUNT_ID,
    OBSERVATION_TRIGGERS_UNPROJECTED,
    POLICY_KEYS,
    PRINCIPAL_FIELDS,
    PRINCIPAL_TYPES,
    REAL_ACCOUNT_STATUS,
    REASON_CODES,
    REASON_SCHEMA,
    REASON_SCOPES,
    RECONCILIATION_TYPES,
    RECORD_FILES,
    SIGNAL_DECONCENTRATION_TYPES,
    SIGNAL_MARKET_REGIME_TYPES,
    SIGNAL_ROUTER_TYPES,
    Draft,
    _project_action,
    _project_data_quality,
    _project_holding,
    _project_trigger_codes,
    _project_typed_block,
    _project_typed_value,
    _project_valuation_data_quality,
    _require_bool,
    _require_int,
    _require_mapping,
    _require_sequence,
    _require_str,
    _validate_action,
)
from tacticore.ledger.sources import (
    _account_event_schema_fingerprint,
    _calendar_open_days,
    _open_readonly_sqlite,
)
from tacticore.ledger.store import (
    _append_drafts,
    _read_all_events,
    _sort_drafts,
    ledger_root,
    load_manifest,
    read_events,
)


def _reject_non_finite_tree(value: object, *, path: str = "$") -> None:
    """解码后全树检查：`1e999` 这类溢出 digit 会被 Python 解成 +Inf，必须拒绝。

    `parse_constant` 只覆盖字面 NaN/Infinity/-Infinity；`1e999` 走普通 float 解析，
    因此必须在整棵树（含未投影字段）上做有限性检查（B 终判 #8）。
    """
    if isinstance(value, float) and not math.isfinite(value):
        raise LedgerRefusal(f"输入 JSON 在 {path} 处含非有限数值，拒绝")
    if isinstance(value, Mapping):
        for key, item in value.items():
            _reject_non_finite_tree(item, path=f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _reject_non_finite_tree(item, path=f"{path}[{index}]")


def _read_json_object(raw: bytes, *, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(
            raw.decode("utf-8"),
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LedgerRefusal(f"{label} 不是合法 UTF-8 JSON") from error
    if not isinstance(payload, dict):
        raise LedgerRefusal(f"{label} 必须是 JSON object")
    _reject_non_finite_tree(payload, path=label)
    return payload


def _policy_identity(brief: Mapping[str, Any]) -> dict[str, str] | None:
    cockpit = brief.get("v3_cockpit")
    if not isinstance(cockpit, Mapping):
        return None
    release = cockpit.get("policy_release")
    if not isinstance(release, Mapping):
        return None
    identity: dict[str, str] = {}
    for key in POLICY_KEYS:
        value = release.get(key)
        if not isinstance(value, str) or not value:
            raise LedgerRefusal(f"v3_cockpit.policy_release.{key} 缺失")
        identity[key] = value
    return identity


def _validate_close_window(
    *,
    as_of: str,
    generated_at: datetime,
    now: datetime,
    open_days: Sequence[str] | None,
) -> None:
    """补遗 2 §1：只接受已确认开市日，且必须为 D 15:00 <= generated_at <= now < D+1 00:00。

    - `open_days` 为 None 表示受信交易日历不可用/未知：整次拒绝。
    - `open_days` 为空表示日历确认当日休市：整次拒绝。
    - 比较真实瞬间；不使用 UTC 日期字符串或“同一上海日历日”作为充分条件。
    """
    if open_days is None:
        raise LedgerRefusal(
            "交易日历未知：无法确认 as_of_trade_date 是开市日；整次拒绝（不写任何 event）"
        )
    if as_of not in set(open_days):
        raise LedgerRefusal(f"as_of_trade_date={as_of} 不是受信交易日历中的开市日；整次拒绝")
    day = date.fromisoformat(_iso_day(as_of))
    close = datetime.combine(day, time(15, 0, 0), tzinfo=SHANGHAI)
    next_midnight = datetime.combine(day + timedelta(days=1), time(0, 0, 0), tzinfo=SHANGHAI)
    if _shanghai(generated_at) < close:
        raise LedgerRefusal(
            f"brief.generated_at 上海时间 {_shanghai(generated_at).isoformat()} 早于 "
            f"{as_of} 15:00:00 收盘窗口；不得消费盘中生成的日报"
        )
    if not (_shanghai(generated_at) <= _shanghai(now) < next_midnight):
        raise LedgerRefusal(
            f"台账运行时钟上海时间 {_shanghai(now).isoformat()} 不在 "
            f"[{_shanghai(generated_at).isoformat()}, {next_midnight.isoformat()}) 窗口内；"
            "跨午夜不得补录，过期即 MISSED"
        )


def _validate_brief(
    brief: Mapping[str, Any],
    *,
    account_id: str,
    now: datetime,
    calendar_db: Path | str | None = None,
) -> dict[str, Any]:
    if brief.get("schema") != BRIEF_SCHEMA:
        raise LedgerRefusal(f"brief schema 必须是 {BRIEF_SCHEMA}")
    report_id = _verify_hex64(brief.get("report_id"), label="brief.report_id")
    as_of = _parse_ymd(brief.get("as_of_trade_date"), label="brief.as_of_trade_date")
    if as_of < EARLIEST_ELIGIBLE_DAY:
        raise LedgerRefusal(f"brief as_of={as_of} 早于最早合格日 {EARLIEST_ELIGIBLE_DAY}；不得回填")
    status = brief.get("status")
    if status not in BRIEF_STATUSES:
        raise LedgerRefusal(f"brief.status 不在协议枚举内: {status!r}")
    actionable = _require_bool(brief.get("actionable"), label="brief.actionable")
    if actionable != (status == "ACTIONABLE"):
        raise LedgerRefusal("brief.actionable 与 status 不一致")
    generated_at = _require_aware_instant(brief.get("generated_at"), label="brief.generated_at")
    if _ymd_of(generated_at) != as_of:
        raise LedgerRefusal("brief.generated_at 的上海日历日必须等于 as_of_trade_date")
    if now.tzinfo is None:
        raise LedgerRefusal("台账运行时钟必须是带时区的时间")
    _validate_close_window(
        as_of=as_of,
        generated_at=generated_at,
        now=now,
        open_days=_calendar_open_days(calendar_db, as_of),
    )
    if brief.get("account_id") != account_id:
        raise LedgerRefusal(f"brief.account_id 必须是 {account_id}")
    if brief.get("account_status") != REAL_ACCOUNT_STATUS:
        raise LedgerRefusal(
            f"brief.account_status 必须是 {REAL_ACCOUNT_STATUS}；拒绝未确认的真实账户之外的数据"
        )
    expected_next = brief.get("expected_next_trade_date")
    if expected_next is not None:
        expected_next = _parse_ymd(expected_next, label="brief.expected_next_trade_date")
        if expected_next <= as_of:
            raise LedgerRefusal("brief.expected_next_trade_date 必须晚于 as_of_trade_date")
    first_section = _require_mapping(brief.get("first_section"), label="brief.first_section")
    for key in ("count", "actions", "no_action_reason", "observation_triggers"):
        if key not in first_section:
            raise LedgerRefusal(f"brief.first_section.{key} 缺失")
    first_actions = _require_sequence(
        first_section.get("actions"), label="brief.first_section.actions"
    )
    first_count = _require_int(
        first_section.get("count"), label="brief.first_section.count", minimum=0
    )
    if first_count != len(first_actions):
        raise LedgerRefusal("brief.first_section.count 与 actions 长度不一致")
    triggers = _require_sequence(
        first_section.get("observation_triggers"),
        label="brief.first_section.observation_triggers",
    )
    if any(not isinstance(item, str) for item in triggers):
        raise LedgerRefusal("brief.first_section.observation_triggers 必须是字符串数组")
    trigger_codes = _project_trigger_codes(first_section)
    account_id_source = brief.get("account_id_source")
    if account_id_source is not None and (
        not isinstance(account_id_source, str) or not account_id_source
    ):
        raise LedgerRefusal("brief.account_id_source 必须是非空字符串或 null")
    execution_plan = _require_mapping(brief.get("execution_plan"), label="brief.execution_plan")
    actions = _require_sequence(execution_plan.get("actions"), label="brief.execution_plan.actions")
    plan_count = _require_int(
        execution_plan.get("count"), label="brief.execution_plan.count", minimum=0
    )
    if plan_count != len(actions):
        raise LedgerRefusal("brief.execution_plan.count 与 actions 长度不一致")
    for index, action in enumerate(actions):
        try:
            _validate_action(_project_action(action))
        except LedgerRefusal as error:
            raise LedgerRefusal(f"brief.execution_plan.actions[{index}] 非法: {error}") from error
    if not isinstance(brief.get("holdings"), list):
        raise LedgerRefusal("brief.holdings 必须是 JSON array")
    if not isinstance(brief.get("data_quality"), Mapping):
        raise LedgerRefusal("brief.data_quality 必须是 JSON object")
    concentration = brief.get("concentration")
    if concentration is not None and not isinstance(concentration, Mapping):
        raise LedgerRefusal("brief.concentration 必须是 JSON object 或 null")
    no_action_reason = first_section.get("no_action_reason")
    if status in {"NO_ACTION", "DATA_INSUFFICIENT"}:
        if not isinstance(no_action_reason, str) or not no_action_reason.strip():
            raise LedgerRefusal(f"{status} brief 必须带有非空 no_action_reason")
    elif no_action_reason is not None:
        raise LedgerRefusal(f"{status} brief 的 no_action_reason 必须为 null")
    if status == "NO_ACTION" and actions:
        raise LedgerRefusal("NO_ACTION brief 不得携带执行动作")
    if status == "ACTIONABLE" and not actions:
        raise LedgerRefusal("ACTIONABLE brief 必须至少有一个动作")
    executable_legs = [
        leg for action in actions for leg in action["legs"] if leg.get("executable") is True
    ]
    if status == "ACTIONABLE" and not executable_legs:
        raise LedgerRefusal("ACTIONABLE brief 必须至少有一条 executable leg")
    if status == "ACTIONABLE" and not any(
        (leg.get("quantity") or 0) > 0 for leg in executable_legs
    ):
        raise LedgerRefusal("ACTIONABLE brief 的 executable leg 数量必须为正")
    if status != "ACTIONABLE" and executable_legs:
        raise LedgerRefusal(f"{status} brief 不得包含 executable leg")
    cockpit = brief.get("v3_cockpit")
    if status != "DATA_INSUFFICIENT":
        cockpit = _require_mapping(cockpit, label="brief.v3_cockpit")
        for key in ("policy_release", "principal", "market_regime", "router", "deconcentration"):
            if not isinstance(cockpit.get(key), Mapping):
                raise LedgerRefusal(f"brief.v3_cockpit.{key} 缺失")
    elif cockpit is not None and not isinstance(cockpit, Mapping):
        raise LedgerRefusal("brief.v3_cockpit 必须是 JSON object 或 null")
    # 补遗 1 §1：不足日不得读取/绑定 policy 身份；validate 仍原样记录供审计。
    policy = (
        _policy_identity(brief)
        if status != "DATA_INSUFFICIENT" and isinstance(cockpit, Mapping)
        else None
    )
    if status != "DATA_INSUFFICIENT" and policy is None:
        raise LedgerRefusal("非 DATA_INSUFFICIENT brief 必须携带 V3 policy_release 身份")
    return {
        "report_id": report_id,
        "as_of_trade_date": as_of,
        "status": status,
        "generated_at": generated_at,
        "expected_next_trade_date": expected_next,
        "account_id_source": brief.get("account_id_source"),
        "account_status": brief.get("account_status"),
        "first_section": first_section,
        "trigger_codes": trigger_codes,
        "actions": actions,
        "holdings": brief.get("holdings"),
        "concentration": brief.get("concentration"),
        "data_quality": brief.get("data_quality"),
        "cockpit": cockpit,
        "policy": policy,
    }


def _brief_source_identity(
    brief: Mapping[str, Any], *, path: Path, raw_sha: str, generated_at: str
) -> dict[str, Any]:
    return {
        "kind": "financemcp_daily_brief",
        "identity": {
            "path": str(path),
            "report_id": brief["report_id"],
            "generated_at": generated_at,
            "schema": brief["schema"],
        },
        "sha256": raw_sha,
        "schema_fingerprint": None,
    }


def _signal_content(validated: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    missing: list[str] = []
    if validated["status"] == "DATA_INSUFFICIENT":
        missing.append("source_data_insufficient")
    first = validated["first_section"]
    if validated["expected_next_trade_date"] is None:
        missing.append("expected_next_trade_date")
    if validated["account_id_source"] is None:
        missing.append("account_id_source")
    trigger_codes = validated.get("trigger_codes")
    if trigger_codes is None:
        missing.append(OBSERVATION_TRIGGERS_UNPROJECTED)
    cockpit = validated["cockpit"]
    market_regime: Mapping[str, Any] | None = None
    router: Mapping[str, Any] | None = None
    deconcentration_state: Mapping[str, Any] | None = None
    if isinstance(cockpit, Mapping):
        market_regime = _project_typed_block(
            cockpit.get("market_regime"),
            label="v3_cockpit.market_regime",
            types=SIGNAL_MARKET_REGIME_TYPES,
            missing=missing,
            missing_prefix="market_regime",
        )
        router = _project_typed_block(
            cockpit.get("router"),
            label="v3_cockpit.router",
            types=SIGNAL_ROUTER_TYPES,
            missing=missing,
            missing_prefix="router",
        )
        deconcentration_state = _project_typed_block(
            cockpit.get("deconcentration"),
            label="v3_cockpit.deconcentration",
            types=SIGNAL_DECONCENTRATION_TYPES,
            missing=missing,
            missing_prefix="deconcentration",
        )
    else:
        missing.extend(["v3_cockpit", "v3_cockpit.policy_release"])
    for name, value in (
        ("v3_cockpit.market_regime", market_regime),
        ("v3_cockpit.router", router),
        ("v3_cockpit.deconcentration", deconcentration_state),
    ):
        if value is None:
            missing.append(name)
    data_quality = _project_data_quality(validated["data_quality"], missing=missing)
    for key in ("status", "summary_status", "missing_fields"):
        if key not in data_quality:
            missing.append(f"data_quality.{key}")
    suppressed = len(validated["actions"]) if validated["status"] == "DATA_INSUFFICIENT" else 0
    # B 建议：no_action_reason 不再持久化任何自由文本，只保留状态原因码与缺失标志，
    # 从根上消除「文本夹带份数/价格」的后门（关键词枚举不可靠）。
    no_action_reason_code = _NO_ACTION_REASON_CODES.get(validated["status"])
    no_action_reason_present = first.get("no_action_reason") is not None
    if no_action_reason_present and no_action_reason_code is None:
        missing.append("decision.no_action_reason_unclassified")
    decision: dict[str, Any] = {
        "evidence_complete": validated["status"] != "DATA_INSUFFICIENT",
        "no_action_reason_code": no_action_reason_code,
        "no_action_reason_present": no_action_reason_present,
        "suppressed_recommendation_count": suppressed,
    }
    if trigger_codes is not None:
        decision["trigger_codes"] = list(trigger_codes)
    content = {
        "brief_schema": BRIEF_SCHEMA,
        "report_id": validated["report_id"],
        "status": validated["status"],
        "actionable": validated["status"] == "ACTIONABLE",
        "generated_at": validated["generated_at"].isoformat(),
        "expected_next_trade_date": validated["expected_next_trade_date"],
        "account_id_source": validated["account_id_source"],
        "account_status": validated["account_status"],
        "decision": decision,
        "market_regime": market_regime,
        "router": router,
        "deconcentration_state": deconcentration_state,
        "data_quality": data_quality,
    }
    return content, sorted(set(missing))


def _recommendation_drafts(
    validated: Mapping[str, Any],
    *,
    source: Mapping[str, Any],
    policy: Mapping[str, str],
    account_id: str,
) -> list[Draft]:
    if validated["status"] == "DATA_INSUFFICIENT":
        return []
    drafts: list[Draft] = []
    expected_execution = validated["expected_next_trade_date"]
    missing: tuple[str, ...] = (
        () if expected_execution is not None else ("expected_execution_date",)
    )
    for action in validated["actions"]:
        projected_action = _project_action(action)
        content = {
            "brief_schema": BRIEF_SCHEMA,
            "report_id": validated["report_id"],
            "status": validated["status"],
            "generated_at": validated["generated_at"].isoformat(),
            "expected_execution_date": expected_execution,
            "action": projected_action,
        }
        drafts.append(
            Draft(
                record_type="RECOMMENDATION",
                natural_key=(
                    f"RECOMMENDATION:daily_brief:{account_id}:"
                    f"{validated['as_of_trade_date']}:{action['code']}:{action['rank']}"
                ),
                as_of_trade_date=validated["as_of_trade_date"],
                content=content,
                source=copy.deepcopy(dict(source)),
                policy=dict(policy),
                missing_fields=missing,
            )
        )
    return drafts


def _project_concentration(concentration: object, *, missing: list[str]) -> dict[str, Any] | None:
    """concentration：键白名单 + 显式叶类型，未知键丢弃并逐个披露。

    上游类型（dailyReport.ts:629-636）五个数值字段与 top_position 均可为 null；
    top_position 只允许 `ts_code/name/weight` 三个标量键，出现其它键即拒绝
    （防止 `{"legs":[...]}` 被吞成空对象）。`disclosure` 等未知键 → `_unprojected`。
    """
    if concentration is None:
        return None
    payload = _require_mapping(concentration, label="brief.concentration")
    projected: dict[str, Any] = {}
    for key in sorted(payload):
        value = payload[key]
        if key in CONCENTRATION_NUMBER_KEYS:
            if value is None:
                projected[key] = None
                missing.append(f"concentration.{key}")
            else:
                projected[key] = _project_typed_value(
                    value, label=f"concentration.{key}", kind="number"
                )
        elif key == "top_position":
            if value is None:
                projected[key] = None
                missing.append("concentration.top_position")
                continue
            top = _require_mapping(value, label="concentration.top_position")
            unknown_top = set(top).difference(CONCENTRATION_TOP_POSITION_TYPES)
            if unknown_top:
                raise LedgerRefusal(
                    f"concentration.top_position 含未批准字段: {sorted(unknown_top)}"
                )
            projected[key] = {
                name: _project_typed_value(
                    top[name], label=f"concentration.top_position.{name}", kind=kind
                )
                for name, kind in sorted(CONCENTRATION_TOP_POSITION_TYPES.items())
                if name in top
            }
        else:
            missing.append(f"concentration.{key}_unprojected")
    return projected


def _project_reconciliation(reminder: object, *, missing: list[str]) -> dict[str, Any] | None:
    """reconciliation：只落 lag_trade_days/needs_reminder；message_zh 识别但披露不落盘。"""
    if reminder is None:
        return None
    payload = _require_mapping(reminder, label="v3_cockpit.reconciliation_reminder")
    projected: dict[str, Any] = {}
    for key in sorted(payload):
        value = payload[key]
        if key == "message_zh":
            # 上游 string|null；可能含「需核对 5 个交易日内 3 笔成交」叙述 → 不落盘，披露。
            missing.append("reconciliation_reminder.message_zh_unprojected")
            continue
        spec = RECONCILIATION_TYPES.get(str(key))
        if spec is None:
            missing.append(f"reconciliation_reminder.{key}_unprojected")
            continue
        kind, enum = spec
        projected[str(key)] = _project_typed_value(
            value, label=f"reconciliation_reminder.{key}", kind=kind, enum=enum
        )
    return projected


def _project_principal(principal: Mapping[str, Any]) -> dict[str, Any]:
    """principal 只允许协议列出的五个数值字段；未知键（如 proposed_exit）拒绝。"""
    unknown = set(principal).difference(PRINCIPAL_FIELDS)
    if unknown:
        raise LedgerRefusal(f"v3_cockpit.principal 含未批准字段: {sorted(unknown)}")
    projected: dict[str, Any] = {}
    for field, (kind, minimum) in PRINCIPAL_TYPES.items():
        if field not in principal:
            raise LedgerRefusal(f"v3_cockpit.principal.{field} 缺失")
        value = principal[field]
        if kind == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise LedgerRefusal(f"v3_cockpit.principal.{field} 必须是整数")
            if minimum is not None and value < minimum:
                raise LedgerRefusal(f"v3_cockpit.principal.{field} 必须 >= {minimum}")
            projected[field] = value
        else:
            projected[field] = _project_typed_value(
                value, label=f"v3_cockpit.principal.{field}", kind="number"
            )
    return projected


def _valuation_content(validated: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    missing: list[str] = []
    cockpit = _require_mapping(validated["cockpit"], label="brief.v3_cockpit")
    principal = _require_mapping(cockpit.get("principal"), label="v3_cockpit.principal")
    projected_principal = _project_principal(principal)
    holdings: list[dict[str, Any]] = []
    for index, holding in enumerate(validated["holdings"]):
        holdings.append(_project_holding(holding, index=index, missing=missing))
    concentration = validated.get("concentration")
    if concentration is None:
        missing.append("concentration")
    reconciliation = cockpit.get("reconciliation_reminder")
    if reconciliation is None:
        missing.append("v3_cockpit.reconciliation_reminder")
    projected_concentration = _project_concentration(concentration, missing=missing)
    projected_reconciliation = _project_reconciliation(reconciliation, missing=missing)
    content = {
        "brief_schema": BRIEF_SCHEMA,
        "report_id": validated["report_id"],
        "status": validated["status"],
        "generated_at": validated["generated_at"].isoformat(),
        "principal": projected_principal,
        "holdings": copy.deepcopy(holdings),
        "concentration": (
            copy.deepcopy(projected_concentration) if projected_concentration is not None else None
        ),
        "reconciliation_reminder": (
            copy.deepcopy(projected_reconciliation)
            if projected_reconciliation is not None
            else None
        ),
        "data_quality": _project_valuation_data_quality(
            _require_mapping(validated["data_quality"], label="brief.data_quality"),
            missing=missing,
        ),
    }
    return content, sorted(set(missing))


def ingest_brief(
    brief_path: Path | str,
    *,
    root: Path | str | None = None,
    account_id: str = LEDGER_ACCOUNT_ID,
    calendar_db: Path | str | None = None,
) -> dict[str, Any]:
    """读取一份 FinanceMCP compact brief，追加 SIGNAL / RECOMMENDATION / VALUATION。

    `calendar_db` 是受信交易日历（只读 `trade_cal`）；缺省或未知时整次拒绝，
    这是补遗 2 §1 的收盘窗口硬门槛。
    """
    resolved_root = ledger_root(root)
    manifest = load_manifest(resolved_root)
    if manifest.account_id != account_id:
        raise LedgerRefusal("请求的 account_id 与 manifest 不一致")
    path = Path(brief_path)
    if not path.is_file():
        raise LedgerRefusal(f"brief 文件不存在: {path}")
    raw = path.read_bytes()
    raw_sha = sha256_bytes(raw)
    brief = _read_json_object(raw, label="brief")
    validated = _validate_brief(
        brief, account_id=account_id, now=codec.utc_now(), calendar_db=calendar_db
    )
    source = _brief_source_identity(
        brief, path=path, raw_sha=raw_sha, generated_at=validated["generated_at"].isoformat()
    )
    policy = validated["policy"]
    if validated["status"] == "DATA_INSUFFICIENT":
        # 补遗 1 §1：baseline 只在**首个非不足日**钉住；不足日即使 cockpit 带
        # policy_release 也不得提前绑定，SIGNAL 的 policy 身份置空并显式记缺失。
        policy = None
    drafts: list[Draft] = []
    signal_content, signal_missing = _signal_content(validated)
    if policy is None and validated["status"] == "DATA_INSUFFICIENT":
        signal_missing = sorted({*signal_missing, "v3_cockpit.policy_release"})
    signal_policy = dict(policy) if policy is not None else None
    drafts.append(
        Draft(
            record_type="SIGNAL",
            natural_key=f"SIGNAL:daily_brief:{account_id}:{validated['as_of_trade_date']}",
            as_of_trade_date=validated["as_of_trade_date"],
            content=signal_content,
            source=copy.deepcopy(source),
            policy=signal_policy,
            missing_fields=tuple(signal_missing),
        )
    )
    if validated["status"] != "DATA_INSUFFICIENT":
        assert policy is not None
        drafts.extend(
            _recommendation_drafts(validated, source=source, policy=policy, account_id=account_id)
        )
        valuation_content, valuation_missing = _valuation_content(validated)
        drafts.append(
            Draft(
                record_type="VALUATION",
                natural_key=f"VALUATION:daily_brief:{account_id}:{validated['as_of_trade_date']}",
                as_of_trade_date=validated["as_of_trade_date"],
                content=valuation_content,
                source=copy.deepcopy(source),
                policy=dict(policy),
                missing_fields=tuple(valuation_missing),
            )
        )

    def _locked_clock_recheck(moment: datetime) -> None:
        """锁内、真正追加前用实际时钟重校窗口（等待锁到次日即整批拒绝）。"""
        _validate_close_window(
            as_of=validated["as_of_trade_date"],
            generated_at=validated["generated_at"],
            now=moment,
            open_days=_calendar_open_days(calendar_db, validated["as_of_trade_date"]),
        )

    result = _append_drafts(
        resolved_root,
        drafts,
        batch_kind="daily_brief",
        batch_source_sha=raw_sha,
        policy=dict(policy) if policy is not None else None,
        policy_source_sha256=raw_sha,
        policy_as_of_trade_date=validated["as_of_trade_date"],
        clock_precheck=_locked_clock_recheck,
    )
    return {
        **result,
        "brief": {
            "report_id": validated["report_id"],
            "as_of_trade_date": validated["as_of_trade_date"],
            "status": validated["status"],
            "generated_at": validated["generated_at"].isoformat(),
            "source_sha256": raw_sha,
        },
        "missing_fields": {
            draft.record_type: list(draft.missing_fields)
            for draft in drafts
            if draft.missing_fields
        },
    }


def _reversed_imported_fill_ids(
    connection: sqlite3.Connection, imported: Iterable[str]
) -> list[str]:
    """撤销复核只针对**已导入** fill；源行现在 `reversed_by` 非 NULL（含空串）即视为已撤销。"""
    imported_set = set(imported)
    if not imported_set:
        return []
    rows = connection.execute(
        "SELECT event_id FROM account_event WHERE reversed_by IS NOT NULL"
    ).fetchall()
    return sorted(str(row["event_id"]) for row in rows if str(row["event_id"]) in imported_set)


def _missing_imported_fill_ids(
    connection: sqlite3.Connection, imported: Iterable[str]
) -> list[str]:
    imported_set = set(imported)
    if not imported_set:
        return []
    rows = connection.execute("SELECT event_id FROM account_event").fetchall()
    present = {str(row["event_id"]) for row in rows}
    return sorted(imported_set.difference(present))


def _fill_drafts(
    connection: sqlite3.Connection,
    *,
    account_id: str,
    schema_fingerprint: str,
    db_path: Path,
    now_ymd: str,
) -> tuple[list[Draft], dict[str, int]]:
    skipped = {
        "before_earliest": 0,
        "after_now": 0,
        "not_broker_statement": 0,
        "reversed": 0,
        "other_account": 0,
    }
    rows = connection.execute(
        f"SELECT {', '.join(ACCOUNT_EVENT_COLUMNS)} FROM account_event "
        "WHERE event_type IN ('TRADE_BUY', 'TRADE_SELL') "
        "ORDER BY occurred_on, event_id"
    ).fetchall()
    drafts: list[Draft] = []
    for row in rows:
        record = {column: row[column] for column in ACCOUNT_EVENT_COLUMNS}
        event_source = record.get("source")
        if event_source not in CONFIRMED_FILL_SOURCES:
            skipped["not_broker_statement"] += 1
            continue
        if record.get("reversed_by") is not None:
            # 协议 §4：只有 `reversed_by IS NULL` 才导入；空串不是 NULL，按正常筛选排除，
            # 不判 CORRUPT、不阻断整批。
            skipped["reversed"] += 1
            continue
        if record.get("account_id") != account_id:
            skipped["other_account"] += 1
            continue
        occurred_on = _parse_ymd(record.get("occurred_on"), label="account_event.occurred_on")
        if occurred_on < EARLIEST_ELIGIBLE_DAY:
            skipped["before_earliest"] += 1
            continue
        if occurred_on > now_ymd:
            skipped["after_now"] += 1
            continue
        record["schema"] = "financemcp.account_event/1.0"
        # 源行 SHA 只覆盖 account_event 原生 19 列；不掺入合成 schema 键。
        native_row = {column: record[column] for column in ACCOUNT_EVENT_COLUMNS}
        row_sha = sha256_text(canonical_json(native_row))
        content = {key: record[key] for key in sorted(record)}
        source = {
            "kind": "financemcp_portfolio_sqlite",
            "identity": {
                "path": str(db_path),
                "table": "account_event",
                "event_id": str(record["event_id"]),
                "db_recorded_at": record["recorded_at"],
            },
            "sha256": row_sha,
            "schema_fingerprint": schema_fingerprint,
        }
        drafts.append(
            Draft(
                record_type="CONFIRMED_FILL",
                natural_key=f"CONFIRMED_FILL:portfolio_sqlite:{account_id}:{record['event_id']}",
                as_of_trade_date=occurred_on,
                content=content,
                source=source,
                policy=None,
                missing_fields=(),
            )
        )
    return drafts, skipped


def ingest_confirmed_fills(
    *,
    portfolio_db: Path | str,
    root: Path | str | None = None,
    account_id: str = LEDGER_ACCOUNT_ID,
) -> dict[str, Any]:
    """只读导入券商对账单确认的成交；绝不把 recommendation 或 synthetic 当成成交。"""
    resolved_root = ledger_root(root)
    manifest = load_manifest(resolved_root)
    if manifest.account_id != account_id:
        raise LedgerRefusal("请求的 account_id 与 manifest 不一致")
    db_path = Path(portfolio_db)
    connection = _open_readonly_sqlite(db_path)
    try:
        schema_fingerprint = _account_event_schema_fingerprint(connection)
        drafts, skipped = _fill_drafts(
            connection,
            account_id=account_id,
            schema_fingerprint=schema_fingerprint,
            db_path=db_path,
            now_ymd=codec._now_shanghai().strftime("%Y%m%d"),
        )

        def _source_precheck(
            events_by_type: Mapping[str, list[dict[str, Any]]],
        ) -> None:
            """锁内复核：已导入成交在源库不得被撤销或消失（只读查询）。"""
            imported = [
                str(event["content"]["event_id"]) for event in events_by_type["CONFIRMED_FILL"]
            ]
            reversed_imported = _reversed_imported_fill_ids(connection, imported)
            if reversed_imported:
                raise LedgerRefusal(
                    "SOURCE_REVERSED_AFTER_IMPORT: 已导入成交在源库被撤销 "
                    f"{reversed_imported}；建议暂停并人工复核，不得改写既有台账行"
                )
            missing_imported = _missing_imported_fill_ids(connection, imported)
            if missing_imported:
                raise LedgerRefusal(
                    "SOURCE_FILL_MISSING_AFTER_IMPORT: 已导入成交在源库消失 "
                    f"{missing_imported}；建议暂停并人工复核，不得删除既有台账行"
                )

        if not drafts:
            _source_precheck(_read_all_events(resolved_root, manifest))
            return {
                "status": "NO_NEW_FILLS",
                "appended": {record_type: 0 for record_type in RECORD_FILES},
                "skipped_idempotent": {record_type: 0 for record_type in RECORD_FILES},
                "skipped_rows": skipped,
                "source_schema_fingerprint": schema_fingerprint,
            }
        source_sha = sha256_text(
            canonical_json([draft.content["event_id"] for draft in _sort_drafts(drafts)])
        )
        result = _append_drafts(
            resolved_root,
            drafts,
            batch_kind="confirmed_fills",
            batch_source_sha=source_sha,
            precheck=_source_precheck,
        )
    finally:
        connection.close()
    return {
        **result,
        "skipped_rows": skipped,
        "source_schema_fingerprint": schema_fingerprint,
        "source_db": str(db_path),
    }


def ingest_unexecuted_reason(
    input_path: Path | str,
    *,
    root: Path | str | None = None,
    account_id: str = LEDGER_ACCOUNT_ID,
) -> dict[str, Any]:
    """追加一条人类显式提供的未执行原因；不推断、不补造。"""
    resolved_root = ledger_root(root)
    manifest = load_manifest(resolved_root)
    if manifest.account_id != account_id:
        raise LedgerRefusal("请求的 account_id 与 manifest 不一致")
    path = Path(input_path)
    if not path.is_file():
        raise LedgerRefusal(f"未执行原因输入不存在: {path}")
    raw = path.read_bytes()
    payload = _read_json_object(raw, label="unexecuted reason")
    if payload.get("schema") != REASON_SCHEMA:
        raise LedgerRefusal(f"unexecuted reason schema 必须是 {REASON_SCHEMA}")
    recommendation_event_id = _require_str(
        payload.get("recommendation_event_id"), label="reason.recommendation_event_id"
    )
    reason_code = _require_str(payload.get("reason_code"), label="reason.reason_code")
    if reason_code not in REASON_CODES:
        raise LedgerRefusal(f"reason.reason_code 不在协议枚举内: {reason_code}")
    scope = _require_str(payload.get("scope"), label="reason.scope")
    if scope not in REASON_SCOPES:
        raise LedgerRefusal(f"reason.scope 不在协议枚举内: {scope}")
    note = _require_str(payload.get("reason_note"), label="reason.reason_note").strip()
    if not note:
        raise LedgerRefusal("reason.reason_note 不得为空白")
    decided_on = _parse_ymd(payload.get("decided_on"), label="reason.decided_on")
    now_ymd = codec._now_shanghai().strftime("%Y%m%d")
    if decided_on > now_ymd:
        raise LedgerRefusal("reason.decided_on 晚于当前上海日期")
    recommendations = read_events(resolved_root, "RECOMMENDATION", manifest=manifest)
    matching = [event for event in recommendations if event["event_id"] == recommendation_event_id]
    if len(matching) != 1:
        raise LedgerRefusal(
            f"未执行原因必须引用账本中唯一存在的 recommendation: {recommendation_event_id}"
        )
    recommendation = matching[0]
    if decided_on < recommendation["as_of_trade_date"]:
        raise LedgerRefusal("reason.decided_on 不得早于 recommendation.as_of_trade_date")
    content = {
        "schema": REASON_SCHEMA,
        "recommendation_event_id": recommendation_event_id,
        "reason_code": reason_code,
        "scope": scope,
        "reason_note": note,
        "decided_on": decided_on,
    }
    source = {
        "kind": "explicit_operator_input",
        "identity": {
            "path": str(path),
            "recommendation_event_id": recommendation_event_id,
        },
        "sha256": sha256_bytes(raw),
        "schema_fingerprint": None,
    }
    draft = Draft(
        record_type="UNEXECUTED_REASON",
        natural_key=f"UNEXECUTED_REASON:explicit:{account_id}:{recommendation_event_id}",
        as_of_trade_date=decided_on,
        content=content,
        source=source,
        policy=None,
        missing_fields=(),
    )
    result = _append_drafts(
        resolved_root, [draft], batch_kind="unexecuted_reason", batch_source_sha=sha256_bytes(raw)
    )
    return {**result, "recommendation_event_id": recommendation_event_id}
