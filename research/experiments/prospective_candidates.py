"""S2_R1 / S4C_R1 候选专属 observation verifier（研究侧装配）。

tacticore 只拥有 append-only 表与路径识别；候选 manifest / activation / 月末 /
冻结 builder 规则留在研究侧，并通过 `tacticore.evidence.observations` 的 Protocol
按 candidate_id 注册。这样 `run_s2_r1_shadow.py`（字节被 candidate_manifest 固定）
无需修改，旧门面导入时即完成装配。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from tacticore.evidence.fields import (
    parse_iso_date,
    parse_weight_vector,
    sha256_frozen_repository_text,
)
from tacticore.evidence.observations import register_official_verifier
from tacticore.evidence.seal import verify_new_decision_is_current, verify_signal_day_seal
from tacticore.evidence.vintage import (
    FrozenUniverse,
    ProspectiveVintage,
    load_frozen_universe,
    verify_canonical_vintage_location,
)


def validate_s2_signal_targets(
    prices: pd.DataFrame,
    as_of: pd.Timestamp,
    targets: Mapping[str, float],
    frozen_universe: FrozenUniverse,
) -> None:
    """S2 信号日正目标的已知条件；不推断执行日或成交。"""
    from tacticore.data.tradability import AssetLifetime, active_at, price_available_at

    for symbol, weight in targets.items():
        if weight <= 0:
            continue
        listed = frozen_universe.list_dates.get(str(symbol))
        lifetime = AssetLifetime(str(symbol), pd.Timestamp(listed)) if listed else None
        if (
            lifetime is None
            or not active_at(lifetime, as_of)
            or not price_available_at(prices, str(symbol), as_of)
        ):
            raise ValueError(
                f"signal_date={as_of.date()} 正目标 {symbol} 缺少有效价格或有效生命周期；"
                "as-of 数据不足，停止封存，不得回填"
            )


S2_EXECUTION_DECISION_FIELDS = (
    "candidate_id",
    "protocol_version",
    "data_as_of",
    "vintage_identifier",
    "historical_manifest_hash",
    "prospective_data_hash",
    "signal_date",
    "eligible_assets",
    "trend_states",
    "target_changed",
    "desired_targets",
    "action_required",
)


S4C_EXECUTION_DECISION_FIELDS = (
    "candidate_id",
    "protocol_version",
    "data_as_of",
    "vintage_identifier",
    "historical_manifest_hash",
    "prospective_data_hash",
    "signal_date",
    "eligible_asset_count",
    "regime",
    "maximum_weight",
    "effective_number_assets",
    "target_changed",
    "desired_targets",
    "action_required",
)


S2_DECISION_DERIVED_FIELDS = (
    "eligible_assets",
    "trend_states",
    "target_changed",
    "desired_targets",
    "action_required",
)


S4C_DECISION_DERIVED_FIELDS = (
    "eligible_asset_count",
    "regime",
    "maximum_weight",
    "effective_number_assets",
    "target_changed",
    "desired_targets",
    "action_required",
)


def _require_unchanged_decision_fields(
    record: Mapping[str, str], decision: Mapping[str, str], fields: Sequence[str]
) -> None:
    for field in fields:
        if record.get(field, "") != decision.get(field, ""):
            raise ValueError(f"execution 行的 {field} 必须与对应 decision 一致")


def _require_builder_derived_fields(
    record: Mapping[str, str],
    expected: Mapping[str, str],
    fields: Sequence[str],
    *,
    candidate_id: str,
) -> None:
    for field in fields:
        if record.get(field, "") != expected.get(field, ""):
            raise ValueError(f"decision 的 {field} 与冻结 {candidate_id} builder 结果不一致")


def _verify_s2_decision_state(
    record: Mapping[str, str],
    *,
    root: Path,
    signal: pd.Timestamp,
    vintage: ProspectiveVintage,
    manifest: Mapping[str, Any],
) -> None:
    """S2 decision 行必须能由冻结候选、signal-date vintage 与冻结 builder 重新生成。"""
    from research.experiments import run_s2_r1_shadow as s2

    s2.verify_decision_row(record, manifest=manifest, expected_symbols=vintage.prices.columns)
    s2.validate_month_end_review(vintage.raw_calendar, signal)
    first_eligible = s2.derive_first_eligible_signal(manifest, vintage.raw_calendar)
    if first_eligible is not None and signal < first_eligible:
        raise ValueError(
            "prospective --as-of 早于由冻结月度语义推导的 first eligible signal；"
            "该时点不可形成前瞻证据"
        )
    verify_signal_day_seal(
        signal_date=signal,
        download_timestamp=vintage.provenance.download_timestamp,
        decision_seal_time=record["record_generated_at"],
        calendar=vintage.raw_calendar,
    )
    verify_new_decision_is_current(record, signal_date=signal)
    expected = s2.build_decision_record(
        vintage.prices,
        manifest,
        as_of=signal,
        vintage_identifier=record["vintage_identifier"],
        prospective_data_hash=record["prospective_data_hash"],
        manifest_hash=record["historical_manifest_hash"],
        expected_symbols=vintage.prices.columns,
        decision_seal_time=record["record_generated_at"],
        root=root,
    )
    if expected is None:
        raise ValueError("as-of 不是合格月末 signal；冻结 S2 builder 不会生成 decision")
    _require_builder_derived_fields(record, expected, S2_DECISION_DERIVED_FIELDS, candidate_id="S2")
    targets = parse_weight_vector(
        record["desired_targets"], expected_symbols=vintage.prices.columns, label="desired_targets"
    )
    validate_s2_signal_targets(vintage.prices, signal, targets, load_frozen_universe(root))


def _verify_s4c_decision_state(
    record: Mapping[str, str],
    *,
    root: Path,
    signal: pd.Timestamp,
    vintage: ProspectiveVintage,
    manifest: Mapping[str, Any],
) -> None:
    """S4C decision 行必须能由冻结候选、signal-date vintage 与冻结 builder 重新生成。"""
    from research.experiments import run_s4c_r1_shadow as s4c

    s4c.verify_decision_row(record, manifest=manifest, expected_symbols=vintage.prices.columns)
    s4c.validate_month_end(vintage.raw_calendar, signal, manifest)
    verify_signal_day_seal(
        signal_date=signal,
        download_timestamp=vintage.provenance.download_timestamp,
        decision_seal_time=record["record_generated_at"],
        calendar=vintage.raw_calendar,
    )
    verify_new_decision_is_current(record, signal_date=signal)
    expected = s4c.build_decision_record(
        vintage.prices,
        manifest,
        as_of=signal,
        vintage_identifier=record["vintage_identifier"],
        prospective_data_hash=record["prospective_data_hash"],
        historical_manifest_hash=record["historical_manifest_hash"],
        expected_symbols=vintage.prices.columns,
        decision_seal_time=record["record_generated_at"],
        root=root,
    )
    _require_builder_derived_fields(
        record, expected, S4C_DECISION_DERIVED_FIELDS, candidate_id="S4C"
    )


def _verify_s2_canonical_record(
    record: Mapping[str, str], *, root: Path, rows: Sequence[Mapping[str, str]]
) -> None:
    """S2 canonical decision/execution 行都对照冻结候选与 signal-date vintage 验证。"""
    from research.experiments import run_s2_r1_shadow as s2

    if record.get("record_type") not in {"decision", "execution"}:
        raise ValueError("canonical observations 只接受 decision 或 execution record")
    manifest = s2.load_manifest(root / s2.MANIFEST_RELATIVE_PATH)
    s2.verify_candidate(manifest, root, verify_framework=False)
    signal = parse_iso_date(record["signal_date"], label="signal_date")
    vintage_path = s2.canonical_vintage_dir(root, signal)
    verify_canonical_vintage_location(
        vintage_path, signal, canonical_parent=root / s2.VINTAGE_PARENT_RELATIVE_PATH
    )
    vintage = s2.load_prospective_inputs(vintage_path, manifest, as_of=signal, root=root)
    if record["historical_manifest_hash"] != sha256_frozen_repository_text(
        root / s2.MANIFEST_RELATIVE_PATH
    ):
        raise ValueError("record 与 candidate manifest hash 不一致")
    if vintage.vintage_hash != record["prospective_data_hash"]:
        raise ValueError("record 与 signal-date vintage hash 不一致")
    if record["record_type"] == "decision":
        _verify_s2_decision_state(
            record, root=root, signal=signal, vintage=vintage, manifest=manifest
        )
        return
    decisions = [
        row
        for row in rows
        if row["record_type"] == "decision"
        and row["candidate_id"] == record["candidate_id"]
        and row["signal_date"] == record["signal_date"]
    ]
    if len(decisions) != 1:
        raise ValueError("execution 行只能追加在唯一对应的 decision 行之后")
    decision = decisions[0]
    _require_unchanged_decision_fields(record, decision, S2_EXECUTION_DECISION_FIELDS)
    # execution 行只比对已封存 decision、manifest/vintage hash 与 native artifact verifier；
    # 不重算策略目标：S4C 的跨平台合法 Δw 会让 exact dict 相等永久阻断 execution 追加。
    s2.verify_execution_row(
        record,
        decision=decision,
        expected_symbols=vintage.prices.columns,
        expected_framework_version=str(manifest["framework_versions"]["rqalpha"]),
        root=root,
    )


def _verify_s4c_canonical_record(
    record: Mapping[str, str], *, root: Path, rows: Sequence[Mapping[str, str]]
) -> None:
    """S4C canonical decision/execution 行都对照冻结候选、activation 与 vintage 验证。"""
    from research.experiments import run_s4c_r1_shadow as s4c

    if record.get("record_type") not in {"decision", "execution"}:
        raise ValueError("canonical observations 只接受 decision 或 execution record")
    manifest = s4c.load_manifest(root / s4c.MANIFEST_RELATIVE_PATH)
    s4c.verify_frozen_candidate(manifest, root, verify_framework=False)
    s4c.require_activation(s4c.canonical_activation_path(root), manifest, root=root)
    signal = parse_iso_date(record["signal_date"], label="signal_date")
    vintage_path = s4c.canonical_vintage_dir(root, signal)
    verify_canonical_vintage_location(
        vintage_path, signal, canonical_parent=root / s4c.VINTAGE_PARENT_RELATIVE_PATH
    )
    vintage = s4c.load_prospective_inputs(vintage_path, manifest, as_of=signal, root=root)
    if record["historical_manifest_hash"] != sha256_frozen_repository_text(
        root / s4c.MANIFEST_RELATIVE_PATH
    ):
        raise ValueError("record 与 candidate manifest hash 不一致")
    if vintage.vintage_hash != record["prospective_data_hash"]:
        raise ValueError("record 与 signal-date vintage hash 不一致")
    if record["record_type"] == "decision":
        _verify_s4c_decision_state(
            record, root=root, signal=signal, vintage=vintage, manifest=manifest
        )
        return
    decisions = [
        row
        for row in rows
        if row["record_type"] == "decision"
        and row["candidate_id"] == record["candidate_id"]
        and row["signal_date"] == record["signal_date"]
    ]
    if len(decisions) != 1:
        raise ValueError("execution 行只能追加在唯一对应的 decision 行之后")
    decision = decisions[0]
    _require_unchanged_decision_fields(record, decision, S4C_EXECUTION_DECISION_FIELDS)
    # 同 S2：execution 追加不重新求解 ERC，也不做 exact target 相等；只信已封存 decision
    # 与 manifest/vintage hash，并由 native artifact verifier 绑定目标与实际执行。
    s4c.verify_execution_row(
        record,
        decision=decision,
        expected_symbols=vintage.prices.columns,
        expected_framework_version=str(manifest["framework_versions"]["rqalpha"]),
        root=root,
    )


class S2OfficialObservationVerifier:
    """S2_R1 canonical decision/execution 行的候选级校验。"""

    candidate_id = "S2_R1"

    def verify(
        self, record: Mapping[str, str], *, root: Path, rows: Sequence[Mapping[str, str]]
    ) -> None:
        _verify_s2_canonical_record(record, root=root, rows=rows)


class S4COfficialObservationVerifier:
    """S4C_R1 canonical decision/execution 行的候选级校验。"""

    candidate_id = "S4C_R1"

    def verify(
        self, record: Mapping[str, str], *, root: Path, rows: Sequence[Mapping[str, str]]
    ) -> None:
        _verify_s4c_canonical_record(record, root=root, rows=rows)


register_official_verifier(S2OfficialObservationVerifier())
register_official_verifier(S4COfficialObservationVerifier())
