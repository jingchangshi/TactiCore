"""只读状态汇总：建议复核、未解决建议、MISSED 日与暂停建议。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from tacticore.ledger import codec
from tacticore.ledger.codec import _iso_day
from tacticore.ledger.schema import LEDGER_VERSION, PROTOCOL_COMMIT
from tacticore.ledger.sources import _open_days
from tacticore.ledger.store import (
    _read_all_events,
    _verify_batches,
    _verify_policy_baseline_consistency,
    _writer_lock,
    ledger_root,
    load_manifest,
)


@dataclass(frozen=True)
class _Recommendation:
    event_id: str
    as_of_trade_date: str
    expected_execution_date: str | None
    action_code: str
    legs: tuple[Mapping[str, Any], ...]


def _recommendations(events: Sequence[Mapping[str, Any]]) -> list[_Recommendation]:
    result: list[_Recommendation] = []
    for event in events:
        content = event["content"]
        action = content["action"]
        result.append(
            _Recommendation(
                event_id=str(event["event_id"]),
                as_of_trade_date=str(event["as_of_trade_date"]),
                expected_execution_date=content["expected_execution_date"],
                action_code=str(action["code"]),
                legs=tuple(action["legs"]),
            )
        )
    return result


def _fill_coincidences_by_leg(
    recommendation: _Recommendation, fills: Sequence[Mapping[str, Any]]
) -> tuple[dict[int, list[str]], list[str]]:
    """派生视图：仅按同日同码同向找出**候选重合**，绝不声称成交归属或执行（补遗 2 §2）。

    结果只能提示人工复核；不把成交自动匹配给 recommendation，也不据此解除 UNRESOLVED。
    """
    expected = recommendation.expected_execution_date
    if expected is None:
        return {}, []
    by_leg: dict[int, list[str]] = {}
    all_coincident: list[str] = []
    for fill in fills:
        content = fill["content"]
        if str(fill["as_of_trade_date"]) != expected:
            continue
        side = "BUY" if content["event_type"] == "TRADE_BUY" else "SELL"
        for index, leg in enumerate(recommendation.legs):
            if not leg["executable"]:
                continue
            if leg["ts_code"] == content["ts_code"] and leg["side"] == side:
                by_leg.setdefault(index, []).append(str(fill["event_id"]))
                all_coincident.append(str(fill["event_id"]))
                break
    normalized = {index: sorted(set(ids)) for index, ids in by_leg.items()}
    return normalized, sorted(set(all_coincident))


def status_report(
    root: Path | str | None = None,
    *,
    calendar_db: Path | str | None = None,
) -> dict[str, Any]:
    """只读复核：计数、逾期未执行建议、MISSED 日与暂停建议。"""
    resolved = ledger_root(root)
    manifest = load_manifest(resolved)
    with _writer_lock(resolved, create=False):
        events_by_type = _read_all_events(resolved, manifest)
        _verify_batches(events_by_type)
        baseline = _verify_policy_baseline_consistency(resolved, events_by_type)
    counts = {record_type: len(events) for record_type, events in events_by_type.items()}
    signals = events_by_type["SIGNAL"]
    recommendations = _recommendations(events_by_type["RECOMMENDATION"])
    reasons = events_by_type["UNEXECUTED_REASON"]
    fills = events_by_type["CONFIRMED_FILL"]
    reasons_by_recommendation: dict[str, str] = {}
    full_reason_ids: set[str] = set()
    for reason in reasons:
        content = reason["content"]
        reference = str(content["recommendation_event_id"])
        reasons_by_recommendation[reference] = str(reason["event_id"])
        if content["scope"] == "FULL":
            full_reason_ids.add(reference)
    now_ymd = codec._now_shanghai().strftime("%Y%m%d")
    review: list[dict[str, Any]] = []
    unresolved: list[str] = []
    warnings: list[str] = []
    if baseline is None and signals:
        warnings.append("POLICY_BASELINE_MISSING_WITH_SIGNALS")
    matches_by_recommendation: dict[str, list[str]] = {}
    for recommendation in recommendations:
        coincident_by_leg, coincident = _fill_coincidences_by_leg(recommendation, fills)
        matches_by_recommendation[recommendation.event_id] = coincident
        expected = recommendation.expected_execution_date
        executable_indices = [
            index for index, leg in enumerate(recommendation.legs) if leg["executable"]
        ]
        coincident_legs = [index for index in executable_indices if index in coincident_by_leg]
        # 补遗 2 §2：同日同码同向只是"候选重合"，不自动判 MATCHED，也不是执行证明。
        if expected is None:
            match_status = "NO_EXPECTED_DATE"
        elif not executable_indices:
            match_status = "NOT_EXECUTABLE"
        elif expected > now_ymd:
            match_status = "NOT_DUE"
        elif coincident_legs:
            match_status = "COINCIDENT_FILLS_UNATTRIBUTED"
        else:
            match_status = "NO_COINCIDENT_FILL"
        reason_id = reasons_by_recommendation.get(recommendation.event_id)
        if reason_id is not None and recommendation.event_id in full_reason_ids and coincident:
            warnings.append(f"REASON_VS_FILL_CONTRADICTION:{recommendation.event_id}")
        # 任何未给出显式原因的已到期建议都留在 UNRESOLVED；重合成交不解除它。
        if match_status in {"COINCIDENT_FILLS_UNATTRIBUTED", "NO_COINCIDENT_FILL"} and (
            reason_id is None
        ):
            unresolved.append(recommendation.event_id)
        review.append(
            {
                "recommendation_event_id": recommendation.event_id,
                "as_of_trade_date": recommendation.as_of_trade_date,
                "expected_execution_date": expected,
                "action_code": recommendation.action_code,
                "match_status": match_status,
                "coincident_fill_event_ids": coincident,
                "coincident_leg_indices": coincident_legs,
                "executable_leg_indices": executable_indices,
                "unexecuted_reason_event_id": reason_id,
                "attribution": "NOT_ATTRIBUTED",
            }
        )
    coincident_fill_ids = {fill_id for ids in matches_by_recommendation.values() for fill_id in ids}
    unattributed_fills = sorted(
        str(fill["event_id"]) for fill in fills if str(fill["event_id"]) not in coincident_fill_ids
    )
    signal_by_day = {str(event["as_of_trade_date"]): event for event in signals}
    for signal in signals:
        day = str(signal["as_of_trade_date"])
        content = signal["content"]
        # 补遗 2：SIGNAL 不再携带份数/价格，状态一致性只核对动作与建议数量。
        if content["status"] == "ACTIONABLE" and not any(
            recommendation.as_of_trade_date == day for recommendation in recommendations
        ):
            warnings.append(f"ACTIONABLE_SIGNAL_WITHOUT_RECOMMENDATION:{day}")
        signal_policy = signal.get("policy")
        if baseline is not None and isinstance(signal_policy, Mapping):
            changed = [
                key
                for key in ("strategy_id", "version", "content_hash")
                if str(signal_policy.get(key)) != baseline[key]
            ]
            if changed:
                warnings.append(f"POLICY_RELEASE_CHANGED_SINCE_BASELINE:{day}:{','.join(changed)}")
    missing_days: list[str] | None = None
    consecutive_missing = 0
    open_days_for_age: list[str] = []
    upper = now_ymd
    if calendar_db is not None:
        yesterday = (codec._now_shanghai() - timedelta(days=1)).strftime("%Y%m%d")
        upper = min(yesterday, now_ymd)
        if upper >= manifest.earliest_eligible_day:
            open_days = _open_days(calendar_db, start=manifest.earliest_eligible_day, end=upper)
            open_days_for_age = open_days
            missing_days = [day for day in open_days if day not in signal_by_day]
            for day in reversed(open_days):
                if day in signal_by_day:
                    break
                consecutive_missing += 1
    expected_by_id = {
        recommendation.event_id: recommendation.expected_execution_date
        for recommendation in recommendations
    }
    stale_unresolved: list[str] = []
    now_date = date.fromisoformat(_iso_day(now_ymd))
    for recommendation_id in unresolved:
        expected = expected_by_id.get(recommendation_id)
        if expected is None:
            continue
        if open_days_for_age:
            # 执行日之后已过去的交易日数；执行日当天不计。
            age = len([day for day in open_days_for_age if expected < day <= upper])
        else:
            age = max(0, (now_date - date.fromisoformat(_iso_day(expected))).days - 1)
        if age >= 3:
            stale_unresolved.append(recommendation_id)
    pause_reasons: list[str] = []
    if consecutive_missing >= 5:
        pause_reasons.append(f"CONSECUTIVE_MISSED_DAYS:{consecutive_missing}")
    if len(stale_unresolved) >= 3:
        pause_reasons.append(f"STALE_UNRESOLVED_RECOMMENDATIONS:{len(stale_unresolved)}")
    pause_reasons.extend(warnings)
    return {
        "status": "OK",
        "ledger_version": LEDGER_VERSION,
        "protocol_commit": PROTOCOL_COMMIT,
        "earliest_eligible_day": manifest.earliest_eligible_day,
        "account_id": manifest.account_id,
        "counts": counts,
        "policy_baseline": baseline,
        "days": {
            "signal": sorted(signal_by_day),
            "valuation": sorted(
                str(event["as_of_trade_date"]) for event in events_by_type["VALUATION"]
            ),
            "confirmed_fill": sorted(
                str(event["as_of_trade_date"]) for event in events_by_type["CONFIRMED_FILL"]
            ),
            "unexecuted_reason": sorted(
                str(event["as_of_trade_date"]) for event in events_by_type["UNEXECUTED_REASON"]
            ),
            "missed": missing_days,
        },
        "recommendation_review": review,
        "unresolved_recommendation_event_ids": unresolved,
        "stale_unresolved_recommendation_event_ids": stale_unresolved,
        "unattributed_fill_event_ids": unattributed_fills,
        "warnings": sorted(set(warnings)),
        "pause": {
            "recommended": bool(pause_reasons),
            "reasons": sorted(set(pause_reasons)),
            "no_automatic_actions": True,
        },
        "calendar": {
            "checked": calendar_db is not None,
            "note": (
                "MISSED 只统计至昨日；当天日报生成前不判 MISSED"
                if calendar_db is not None
                else "未提供只读交易日历库，无法派生 MISSED 日"
            ),
        },
    }
