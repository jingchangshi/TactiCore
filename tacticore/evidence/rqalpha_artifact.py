"""RQAlpha 原生执行证据：native 抽取、执行事实与权威 artifact 读写。"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import pandas as pd

from tacticore.evidence.fields import (
    _require_mapping,
    parse_finite_float,
    parse_iso_date,
    parse_json_object,
    parse_weight_vector,
    sha256_file,
    verify_hex_digest,
)
from tacticore.evidence.seal import (
    SHANGHAI_TIMEZONE,
    execution_observation_instant,
    normalize_signal_date,
    require_timezone_aware_instant,
    signal_close_instant,
    trusted_generation_instant,
)
from tacticore.evidence.vintage import FrozenUniverse, load_frozen_universe

RQALPHA_EVIDENCE_FRAMEWORK = "rqalpha"


RQALPHA_EVIDENCE_FIELDS = ("framework", "framework_version", "evidence_path", "evidence_sha256")


RQALPHA_ARTIFACT_SCHEMA = "tacticore.rqalpha.execution_artifact.v2"


RQALPHA_ARTIFACT_FIELDS = (
    "schema",
    "candidate_id",
    "signal_date",
    "framework",
    "framework_version",
    "execution_status",
    "execution_timestamp",
    "artifact_generated_at",
    "intended_targets",
    "realized_weights",
    "cash_weight",
    "turnover",
    "portfolio",
    "native_evidence",
    "native",
)


PORTFOLIO_FIELDS = ("portfolio_value", "drawdown")


NATIVE_FIELDS = (
    "execution_status",
    "order_book_values",
    "total_value",
    "cash",
    "turnover",
    "max_drawdown",
    "order_events",
)


NATIVE_ORDER_EVENT_FIELDS = ("order_book_id", "status", "message")


NATIVE_ORDER_EVENT_COLUMNS = ("rqalpha_symbol", "status", "message")


RQALPHA_EXECUTED_STATUS = "EXECUTED"


CANONICAL_ARTIFACT_ROOT = "research/shadow"


EXECUTION_ARTIFACT_SUBDIRECTORY = "execution_artifacts"


CANDIDATE_MANIFEST_FILENAME = "candidate_manifest.json"


@dataclass(frozen=True)
class RqalphaExecutionArtifact:
    """权威 RQAlpha execution artifact 的确定性解析结果。

    它只保存 native facts 与由 facts 推导出的执行结论；TactiCore 不重新实现撮合、整手、
    现金或成本语义，只把 execution row 变成 `artifact` 的确定性函数。
    """

    candidate_id: str
    signal_date: pd.Timestamp
    execution_date: pd.Timestamp
    execution_timestamp: pd.Timestamp
    artifact_generated_at: pd.Timestamp
    execution_status: str
    intended_targets: dict[str, float]
    realized_weights: dict[str, float]
    cash_weight: float
    turnover: float
    portfolio_value: float
    drawdown: float
    total_absolute_weight_deviation: float
    native_evidence: Mapping[str, str]


@dataclass(frozen=True)
class NativeExecutionFacts:
    """由 RQAlpha 原生输出确定性导出的执行事实。"""

    execution_status: str
    realized_weights: dict[str, float]
    cash_weight: float
    portfolio_value: float
    drawdown: float
    turnover: float
    native_evidence: dict[str, str]


def verify_rqalpha_evidence_identity(
    raw: object, *, root: Path, expected_framework_version: str
) -> dict[str, str]:
    """execution evidence 必须绑定仓库内冻结的 RQAlpha 原生输出与其 SHA-256。"""
    payload = parse_json_object(raw, label="execution_evidence")
    if set(payload) != set(RQALPHA_EVIDENCE_FIELDS):
        raise ValueError("execution_evidence 字段集合与冻结 RQAlpha evidence schema 不一致")
    if payload["framework"] != RQALPHA_EVIDENCE_FRAMEWORK:
        raise ValueError("execution_evidence 的 framework 必须是 RQAlpha 原生执行")
    if payload["framework_version"] != expected_framework_version:
        raise ValueError("execution_evidence 的 framework_version 与冻结 manifest 不一致")
    raw_path = payload["evidence_path"]
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("execution_evidence 必须包含 RQAlpha evidence relative path")
    relative = PurePosixPath(raw_path)
    if relative.is_absolute() or not relative.parts or relative.parts[0] != "research":
        raise ValueError("RQAlpha evidence 必须是 research/ 下的仓库相对路径")
    if ".." in relative.parts:
        raise ValueError("RQAlpha evidence 路径不得包含上级目录")
    digest = verify_hex_digest(payload["evidence_sha256"], label="execution_evidence sha256")
    resolved_root = Path(root).resolve()
    resolved = (resolved_root / Path(*relative.parts)).resolve()
    if resolved_root != resolved and resolved_root not in resolved.parents:
        raise ValueError("RQAlpha evidence 路径不得越出仓库")
    if not resolved.is_file():
        raise ValueError("RQAlpha evidence 文件不存在")
    if sha256_file(resolved) != digest:
        raise ValueError("RQAlpha evidence SHA-256 与实际文件不一致")
    return {key: str(value) for key, value in payload.items()}


def build_rqalpha_evidence_identity(
    *,
    evidence_path: str,
    root: Path,
    expected_framework_version: str,
) -> str:
    relative = PurePosixPath(evidence_path)
    if relative.is_absolute() or not relative.parts or relative.parts[0] != "research":
        raise ValueError("RQAlpha evidence 必须是 research/ 下的仓库相对路径")
    resolved = Path(root).resolve() / Path(*relative.parts)
    if not resolved.is_file():
        raise ValueError("RQAlpha evidence 文件不存在")
    payload = {
        "framework": RQALPHA_EVIDENCE_FRAMEWORK,
        "framework_version": expected_framework_version,
        "evidence_path": str(relative),
        "evidence_sha256": sha256_file(resolved),
    }
    verify_rqalpha_evidence_identity(
        json.dumps(payload), root=root, expected_framework_version=expected_framework_version
    )
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _parse_artifact_instants(record: Mapping[str, Any]) -> tuple[pd.Timestamp, pd.Timestamp]:
    execution_timestamp = require_timezone_aware_instant(
        record.get("execution_timestamp"), label="artifact execution_timestamp"
    )
    artifact_generated_at = require_timezone_aware_instant(
        record.get("artifact_generated_at"), label="artifact artifact_generated_at"
    )
    return execution_timestamp, artifact_generated_at


def derive_execution_observation_date(
    analyser: Mapping[str, Any],
    replayed_dates: object,
    *,
    signal_date: object,
    expected_execution_date: object | None = None,
) -> pd.Timestamp:
    """只从 native replay 证据推导 execution 观测日；不接受调用方自述的时间戳。"""
    signal_day = normalize_signal_date(signal_date)
    if not isinstance(analyser, Mapping):
        raise ValueError("native RQAlpha analyser 必须是 mapping")
    portfolio = _require_native_frame(analyser, "portfolio")
    portfolio_days = pd.DatetimeIndex(portfolio.index).normalize()
    if replayed_dates is None:
        raise ValueError("native replay 缺少 replayed_dates：无法证明 execution 观测真实发生")
    try:
        observed = pd.DatetimeIndex(pd.to_datetime(list(replayed_dates))).normalize()  # type: ignore[call-overload,arg-type]
    except (TypeError, ValueError) as error:
        raise ValueError("native replay 的 replayed_dates 不可解析") from error
    if expected_execution_date is not None:
        expected = normalize_signal_date(expected_execution_date)
        if expected <= signal_day:
            raise ValueError("execution_date 必须晚于 signal_date：决策必须先于执行")
        if expected not in observed:
            raise ValueError(
                f"native replay 未在 {expected.date().isoformat()} 观测：不得据此产生 EXECUTED"
            )
        if expected not in portfolio_days:
            raise ValueError(
                "native analyser portfolio 未覆盖请求的 execution 观测日 "
                f"{expected.date().isoformat()}"
            )
        return expected
    candidates = [day for day in observed.unique() if day in portfolio_days and day > signal_day]
    if not candidates:
        raise ValueError("native replay 未提供 signal_date 之后且被 native 输出覆盖的执行观测日")
    return pd.Timestamp(max(candidates))


def canonical_execution_artifact_relative_path(
    *, root: Path, candidate_id: str, signal_date: object, execution_date: object
) -> str:
    """candidate-specific canonical artifact 位置；生产路径不接受任意 destination。"""
    candidate = str(candidate_id)
    if not candidate or not all(character.isalnum() or character == "_" for character in candidate):
        raise ValueError("candidate_id 必须是字母数字或下划线组成的候选标识")
    directory = f"{CANONICAL_ARTIFACT_ROOT}/{candidate.lower()}"
    if not (Path(root) / directory / CANDIDATE_MANIFEST_FILENAME).is_file():
        raise ValueError(f"candidate shadow 目录缺少冻结 manifest: {directory}")
    signal_day = normalize_signal_date(signal_date)
    execution_day = normalize_signal_date(execution_date)
    return (
        f"{directory}/{EXECUTION_ARTIFACT_SUBDIRECTORY}/"
        f"{signal_day.date().isoformat()}_{execution_day.date().isoformat()}.json"
    )


def _require_native_frame(analyser: Mapping[str, Any], name: str) -> pd.DataFrame:
    frame = analyser.get(name)
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        raise ValueError(f"native RQAlpha analyser 缺少非空 {name}")
    return frame


def _require_positions_frame(analyser: Mapping[str, Any]) -> pd.DataFrame:
    """stock_positions 必须带原生字段，但允许为空（全现金执行是合法观测）。"""
    frame = analyser.get("stock_positions")
    if not isinstance(frame, pd.DataFrame):
        raise ValueError("native RQAlpha analyser 缺少 stock_positions")
    missing = {"order_book_id", "market_value"}.difference(frame.columns)
    if missing:
        raise ValueError(f"native stock_positions 缺少字段: {sorted(missing)}")
    return frame


def require_replayed_observation(replayed_dates: object, *, execution_date: object) -> None:
    """只有原生 replay 真的在该观测日发生过，才允许产生 EXECUTED。"""
    if replayed_dates is None:
        raise ValueError("native replay 缺少 replayed_dates：无法证明 execution 观测真实发生")
    day = pd.Timestamp(execution_date).normalize()  # type: ignore[arg-type]
    try:
        observed = pd.DatetimeIndex(pd.to_datetime(list(replayed_dates))).normalize()  # type: ignore[call-overload,arg-type]
    except (TypeError, ValueError) as error:
        raise ValueError("native replay 的 replayed_dates 不可解析") from error
    if observed.empty or day not in observed:
        raise ValueError(f"native replay 未在 {day.date().isoformat()} 观测：不得据此产生 EXECUTED")


def _native_order_events(order_events: object, day: pd.Timestamp) -> list[dict[str, str]]:
    """把捕获到的原生 order events 压缩成 native 说明记录。"""
    if not isinstance(order_events, pd.DataFrame):
        raise ValueError("native order events 必须是 DataFrame")
    missing = set(NATIVE_ORDER_EVENT_COLUMNS).difference(order_events.columns)
    if missing:
        raise ValueError(f"native order events 缺少字段: {sorted(missing)}")
    if "date" in order_events.columns:
        event_dates = pd.to_datetime(order_events["date"]).dt.normalize()
        frame = order_events.loc[event_dates == day]
    elif isinstance(order_events.index, pd.DatetimeIndex):
        frame = order_events.loc[order_events.index.normalize() == day]  # type: ignore[index]
    else:
        raise ValueError(
            "native order events 必须携带 date 列（或 DatetimeIndex），"
            "否则无法把说明绑定到指定 execution 日"
        )
    records: list[dict[str, str]] = []
    for row in frame.loc[:, list(NATIVE_ORDER_EVENT_COLUMNS)].itertuples(index=False):
        code = "" if pd.isna(row.rqalpha_symbol) else str(row.rqalpha_symbol)
        if not code:
            raise ValueError("native order event 缺少 rqalpha_symbol")
        records.append(
            {
                "order_book_id": code,
                "status": "" if pd.isna(row.status) else str(row.status),
                "message": "" if pd.isna(row.message) else str(row.message),
            }
        )
    return records


def extract_native_execution_block(
    analyser: Mapping[str, Any],
    order_events: object,
    replayed_dates: object,
    *,
    execution_date: object,
) -> dict[str, Any]:
    """把 RQAlpha 原生 sys_analyser / order events 抽取成 normalized native facts。

    这是唯一的 native 抽取入口：调用方不能提供 weights、cash、turnover、回撤或状态。
    `replayed_dates` 是冻结回放回调实际观测到的日期；只有该日真实回放过才产生 EXECUTED。
    """
    if not isinstance(analyser, Mapping):
        raise ValueError("native RQAlpha analyser 必须是 mapping")
    day = pd.Timestamp(execution_date).normalize()  # type: ignore[arg-type]
    require_replayed_observation(replayed_dates, execution_date=day)
    portfolio = _require_native_frame(analyser, "portfolio")
    positions = _require_positions_frame(analyser)
    summary = analyser.get("summary")
    if not isinstance(summary, Mapping):
        raise ValueError("native RQAlpha analyser 缺少 summary")
    if day not in portfolio.index:
        raise ValueError(
            f"native analyser portfolio 未覆盖请求的 execution 观测日 {day.date().isoformat()}"
        )
    portfolio_row = portfolio.loc[day]
    total_value = parse_finite_float(
        portfolio_row["total_value"], label="native portfolio total_value"
    )
    cash = parse_finite_float(portfolio_row["cash"], label="native portfolio cash")
    day_positions = positions.loc[positions.index.normalize() == day]  # type: ignore[attr-defined]
    values: dict[str, float] = {}
    if not day_positions.empty:  # type: ignore[union-attr]
        for code, group in day_positions.groupby("order_book_id"):  # type: ignore[union-attr]
            values[str(code)] = float(pd.to_numeric(group["market_value"], errors="coerce").sum())
    return {
        "execution_status": RQALPHA_EXECUTED_STATUS,
        "order_book_values": values,
        "total_value": total_value,
        "cash": cash,
        "turnover": parse_finite_float(summary["turnover"], label="native summary turnover"),
        "max_drawdown": -abs(
            parse_finite_float(summary["max_drawdown"], label="native summary max_drawdown")
        ),
        "order_events": _native_order_events(order_events, day),
    }


def build_rqalpha_execution_artifact_from_analyser(
    analyser: Mapping[str, Any],
    order_events: object,
    replayed_dates: object,
    *,
    root: Path,
    candidate_id: str,
    signal_date: str,
    framework_version: str,
    intended_targets: Mapping[str, float],
    expected_execution_date: object | None = None,
) -> dict[str, Any]:
    """actual RQAlpha output → normalized native facts → v2 artifact payload。

    execution 观测日只从 native replay evidence 推导（`expected_execution_date` 只作为断言），
    `artifact_generated_at` 只来自 runner 时钟。调用方不能提供 execution_timestamp 或
    artifact_generated_at，也不能把观测日挪到 runner 时钟尚未到达的将来。
    """
    execution_day = derive_execution_observation_date(
        analyser,
        replayed_dates,
        signal_date=signal_date,
        expected_execution_date=expected_execution_date,
    )
    observation = execution_observation_instant(execution_day)
    generated_at = trusted_generation_instant()
    if generated_at < observation:
        raise ValueError(
            "runner 时钟早于 execution 观测收盘 "
            f"({observation.isoformat()})：不得为尚未发生的观测冻结 authoritative artifact"
        )
    native = extract_native_execution_block(
        analyser, order_events, replayed_dates, execution_date=execution_day
    )
    return build_rqalpha_execution_artifact_payload(
        root=root,
        candidate_id=candidate_id,
        signal_date=signal_date,
        execution_timestamp=observation.isoformat(),
        artifact_generated_at=generated_at.isoformat(),
        framework_version=framework_version,
        intended_targets=intended_targets,
        native=native,
    )


def freeze_prospective_execution_artifact(
    analyser: Mapping[str, Any],
    order_events: object,
    replayed_dates: object,
    *,
    root: Path,
    decision: Mapping[str, str],
    framework_version: str,
    expected_execution_date: object | None = None,
) -> str:
    """生产入口：原生 RQAlpha 输出 → 不可覆盖的 v2 artifact → evidence identity。

    调用方只能提供 native 输入与 decision。它**不能**提供：

    ```text
    artifact_generated_at        只来自 runner 时钟
    execution_timestamp          只来自 native replay 证据 + daily-bar 收盘语义
    execution_date / record path 只由 candidate_id + signal_date + execution_date 决定
    ```
    """
    frozen_universe = load_frozen_universe(root)
    payload = build_rqalpha_execution_artifact_from_analyser(
        analyser,
        order_events,
        replayed_dates,
        root=root,
        candidate_id=decision["candidate_id"],
        signal_date=decision["signal_date"],
        framework_version=framework_version,
        intended_targets=parse_weight_vector(
            decision["desired_targets"],
            expected_symbols=frozen_universe.symbols,
            label="decision desired_targets",
        ),
        expected_execution_date=expected_execution_date,
    )
    execution_day = (
        require_timezone_aware_instant(
            payload["execution_timestamp"], label="artifact execution_timestamp"
        )
        .tz_convert(SHANGHAI_TIMEZONE)
        .tz_localize(None)
        .normalize()
    )
    artifact_relative_path = canonical_execution_artifact_relative_path(
        root=root,
        candidate_id=str(payload["candidate_id"]),
        signal_date=str(payload["signal_date"]),
        execution_date=execution_day,
    )
    write_rqalpha_execution_artifact(
        payload,
        path=Path(root) / artifact_relative_path,
        frozen_universe=frozen_universe,
        expected_framework_version=framework_version,
    )
    return build_rqalpha_evidence_identity(
        evidence_path=artifact_relative_path,
        root=root,
        expected_framework_version=framework_version,
    )


def derive_native_execution_facts(
    native: object, *, frozen_universe: FrozenUniverse
) -> NativeExecutionFacts:
    """只从 native facts 推导 execution 结论：持仓市值、现金、净值、换手与 native 说明。"""
    record = _require_mapping(native, label="native RQAlpha 输出")
    if set(record) != set(NATIVE_FIELDS):
        raise ValueError("native RQAlpha 输出字段集合与冻结 schema 不一致")
    status = record["execution_status"]
    if not isinstance(status, str) or not status:
        raise ValueError("native RQAlpha 输出缺少 execution_status")
    total_value = parse_finite_float(record["total_value"], label="native total_value")
    if total_value <= 0.0:
        raise ValueError("native total_value 必须为正")
    cash = parse_finite_float(record["cash"], label="native cash")
    if cash < 0.0:
        raise ValueError("native cash 不得为负")
    turnover = parse_finite_float(record["turnover"], label="native turnover")
    if turnover < 0.0:
        raise ValueError("native turnover 不得为负")
    drawdown = parse_finite_float(record["max_drawdown"], label="native max_drawdown")
    if drawdown > 0.0:
        raise ValueError("native max_drawdown 必须为非正值")

    symbol_by_code = {code: symbol for symbol, code in frozen_universe.rqalpha_symbols.items()}
    values = _require_mapping(record["order_book_values"], label="native order_book_values")
    market_values = {symbol: 0.0 for symbol in frozen_universe.symbols}
    for code, raw_value in values.items():
        if code not in symbol_by_code:
            raise ValueError(
                f"native order_book_values 引用了冻结 universe 之外的 rqalpha_symbol: {code}"
            )
        value = parse_finite_float(raw_value, label=f"native order_book_values.{code}")
        if value < 0.0:
            raise ValueError(f"native order_book_values.{code} 不得为负")
        market_values[symbol_by_code[code]] = value
    if abs(sum(market_values.values()) + cash - total_value) > 1e-6 * total_value:
        raise ValueError("native 持仓市值与现金合计必须等于 native total_value")

    raw_events = record["order_events"]
    if not isinstance(raw_events, list):
        raise ValueError("native order_events 必须是 JSON array")
    native_evidence: dict[str, str] = {}
    for raw_event in raw_events:
        event = _require_mapping(raw_event, label="native order event")
        if set(event) != set(NATIVE_ORDER_EVENT_FIELDS):
            raise ValueError("native order event 字段集合与冻结 schema 不一致")
        code = event["order_book_id"]
        if code not in symbol_by_code:
            raise ValueError(f"native order event 引用了冻结 universe 之外: {code}")
        message = str(event["message"])
        status_text = str(event["status"])
        text = message if message else f"native status {status_text}"
        if not text:
            raise ValueError("native order event 必须携带可读的 native 说明")
        native_evidence[symbol_by_code[str(code)]] = text
    return NativeExecutionFacts(
        execution_status=status,
        realized_weights={symbol: value / total_value for symbol, value in market_values.items()},
        cash_weight=cash / total_value,
        portfolio_value=total_value,
        drawdown=drawdown,
        turnover=turnover,
        native_evidence=native_evidence,
    )


def _require_same_weights(
    claimed: Mapping[str, float], derived: Mapping[str, float], *, label: str
) -> None:
    if set(claimed) != set(derived):
        raise ValueError(f"{label} 必须与 native facts 推导结果一致")
    for symbol, value in derived.items():
        if not math.isclose(claimed[symbol], value, rel_tol=0.0, abs_tol=1e-12):
            raise ValueError(f"{label}.{symbol} 与 native facts 推导结果不一致")


def build_rqalpha_execution_artifact_payload(
    *,
    root: Path,
    candidate_id: str,
    signal_date: str,
    execution_timestamp: str,
    artifact_generated_at: str,
    framework_version: str,
    intended_targets: Mapping[str, float],
    native: Mapping[str, Any],
) -> dict[str, Any]:
    """把 RQAlpha 原生输出序列化成 authoritative artifact（低层 serializer）。

    这是 producer：它只搬运 native facts，所有 execution 结论都由 `native` 推导，
    调用方无法另行提供 realized weights / cash / turnover / status。

    时间权威不在这里：`execution_timestamp` / `artifact_generated_at` 由上游生产 seam
    （`build_rqalpha_execution_artifact_from_analyser` / `freeze_prospective_execution_artifact`）
    从 native replay 证据与 runner 时钟推导。本函数是纯 serializer，生产路径不得用它绕过
    时间与位置权威；它保留显式时间参数只为 test-only fixture 构造。
    """
    frozen_universe = load_frozen_universe(root)
    facts = derive_native_execution_facts(native, frozen_universe=frozen_universe)
    payload: dict[str, Any] = {
        "schema": RQALPHA_ARTIFACT_SCHEMA,
        "candidate_id": candidate_id,
        "signal_date": signal_date,
        "framework": RQALPHA_EVIDENCE_FRAMEWORK,
        "framework_version": framework_version,
        "execution_status": facts.execution_status,
        "execution_timestamp": execution_timestamp,
        "artifact_generated_at": artifact_generated_at,
        "intended_targets": {
            str(symbol): float(weight) for symbol, weight in intended_targets.items()
        },
        "realized_weights": facts.realized_weights,
        "cash_weight": facts.cash_weight,
        "turnover": facts.turnover,
        "portfolio": {
            "portfolio_value": facts.portfolio_value,
            "drawdown": facts.drawdown,
        },
        "native_evidence": facts.native_evidence,
        "native": dict(native),
    }
    verify_rqalpha_artifact_payload(
        payload, frozen_universe=frozen_universe, expected_framework_version=framework_version
    )
    return payload


def verify_rqalpha_artifact_payload(
    payload: object,
    *,
    frozen_universe: FrozenUniverse,
    expected_framework_version: str,
) -> None:
    """artifact 自身必须自洽：每个 execution 结论都要能被 native facts 重新推导。"""
    record = _require_mapping(payload, label="RQAlpha execution artifact")
    if set(record) != set(RQALPHA_ARTIFACT_FIELDS):
        raise ValueError("RQAlpha execution artifact 字段集合与冻结 schema 不一致")
    if record["schema"] != RQALPHA_ARTIFACT_SCHEMA:
        raise ValueError("RQAlpha execution artifact schema 版本与冻结契约不一致")
    if record["framework"] != RQALPHA_EVIDENCE_FRAMEWORK:
        raise ValueError("RQAlpha execution artifact 的 framework 必须是 RQAlpha 原生执行")
    if record["framework_version"] != expected_framework_version:
        raise ValueError("RQAlpha execution artifact 的 framework_version 与冻结 manifest 不一致")
    if not isinstance(record["candidate_id"], str) or not record["candidate_id"]:
        raise ValueError("RQAlpha execution artifact 缺少 candidate_id")
    if not isinstance(record["execution_status"], str) or not record["execution_status"]:
        raise ValueError("RQAlpha execution artifact 缺少 execution_status")
    parse_iso_date(record["signal_date"], label="artifact signal_date")
    _parse_artifact_instants(record)
    parse_weight_vector(
        json.dumps(record["intended_targets"], ensure_ascii=False),
        expected_symbols=frozen_universe.symbols,
        label="artifact intended_targets",
    )
    facts = derive_native_execution_facts(record["native"], frozen_universe=frozen_universe)
    if record["execution_status"] != facts.execution_status:
        raise ValueError("artifact execution_status 必须等于 native RQAlpha 输出的状态")
    claimed_realized = parse_weight_vector(
        json.dumps(record["realized_weights"], ensure_ascii=False),
        expected_symbols=frozen_universe.symbols,
        label="artifact realized_weights",
        require_total_one=False,
    )
    _require_same_weights(
        claimed_realized, facts.realized_weights, label="artifact realized_weights"
    )
    cash_weight = parse_finite_float(record["cash_weight"], label="artifact cash_weight")
    if not math.isclose(cash_weight, facts.cash_weight, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("artifact cash_weight 与 native 持仓/现金推导结果不一致")
    if abs(sum(claimed_realized.values()) + cash_weight - 1.0) > 1e-3:
        raise ValueError("artifact realized_weights 与 cash_weight 合计必须覆盖组合")
    turnover = parse_finite_float(record["turnover"], label="artifact turnover")
    if not math.isclose(turnover, facts.turnover, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("artifact turnover 与 native 汇总推导结果不一致")
    portfolio = _require_mapping(record["portfolio"], label="artifact portfolio")
    if set(portfolio) != set(PORTFOLIO_FIELDS):
        raise ValueError("artifact portfolio 字段集合与冻结 schema 不一致")
    portfolio_value = parse_finite_float(
        portfolio["portfolio_value"], label="artifact portfolio_value"
    )
    if not math.isclose(portfolio_value, facts.portfolio_value, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError("artifact portfolio_value 与 native total_value 不一致")
    drawdown = parse_finite_float(portfolio["drawdown"], label="artifact drawdown")
    if not math.isclose(drawdown, facts.drawdown, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("artifact drawdown 与 native max_drawdown 不一致")
    claimed_evidence = _require_mapping(record["native_evidence"], label="artifact native_evidence")
    if set(claimed_evidence) != set(facts.native_evidence):
        raise ValueError("artifact native_evidence 必须完全由 native order events 推导")
    for symbol, text in facts.native_evidence.items():
        if claimed_evidence[symbol] != text:
            raise ValueError(
                f"artifact native_evidence.{symbol} 与 native order events 推导结果不一致"
            )


def write_rqalpha_execution_artifact(
    payload: Mapping[str, Any],
    *,
    path: Path,
    frozen_universe: FrozenUniverse,
    expected_framework_version: str,
) -> Path:
    """冻结一份 authoritative execution artifact；既有 evidence 不可覆盖。"""
    destination = Path(path)
    verify_rqalpha_artifact_payload(
        payload,
        frozen_universe=frozen_universe,
        expected_framework_version=expected_framework_version,
    )
    if destination.exists():
        raise ValueError("RQAlpha execution artifact 已存在，拒绝覆盖既有 evidence")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return destination


def parse_rqalpha_execution_artifact(
    execution_evidence: object,
    *,
    root: Path,
    decision: Mapping[str, str],
    frozen_universe: FrozenUniverse,
    expected_framework_version: str,
    record_generated_at: object,
) -> RqalphaExecutionArtifact:
    """把 SHA-bound execution artifact 解析成 deterministic execution 结论。

    时间链必须成立：decision seal < execution_timestamp <= artifact_generated_at
    <= execution record_generated_at，且 execution_timestamp 不得早于 execution_close。
    """
    identity = verify_rqalpha_evidence_identity(
        execution_evidence, root=root, expected_framework_version=expected_framework_version
    )
    artifact_path = Path(root).resolve() / PurePosixPath(identity["evidence_path"])
    record = _require_mapping(
        json.loads(artifact_path.read_text(encoding="utf-8")), label="RQAlpha execution artifact"
    )
    verify_rqalpha_artifact_payload(
        record,
        frozen_universe=frozen_universe,
        expected_framework_version=expected_framework_version,
    )
    if record["candidate_id"] != decision["candidate_id"]:
        raise ValueError("RQAlpha execution artifact 的 candidate_id 与对应 decision 不一致")
    if record["signal_date"] != decision["signal_date"]:
        raise ValueError("RQAlpha execution artifact 的 signal_date 与对应 decision 不一致")
    execution_timestamp, artifact_generated_at = _parse_artifact_instants(record)
    decision_seal = require_timezone_aware_instant(
        decision["record_generated_at"], label="decision record_generated_at"
    )
    record_seal = require_timezone_aware_instant(
        record_generated_at, label="execution record_generated_at"
    )
    execution_date = execution_timestamp.tz_convert(SHANGHAI_TIMEZONE).tz_localize(None).normalize()
    execution_close = signal_close_instant(execution_date)
    if execution_timestamp < execution_close:
        raise ValueError(
            "artifact execution_timestamp 不得早于 execution_close："
            "execution 观测在该日收盘前并不存在"
        )
    if artifact_generated_at < execution_timestamp:
        raise ValueError("artifact artifact_generated_at 不得早于 execution_timestamp")
    if artifact_generated_at > record_seal:
        raise ValueError(
            "artifact artifact_generated_at 晚于 execution record_generated_at："
            "不得用尚未产生的观测构造 execution 行"
        )
    if execution_timestamp <= decision_seal:
        raise ValueError("execution_timestamp 必须严格晚于 decision seal：决策必须先于执行")
    signal_date = parse_iso_date(decision["signal_date"], label="signal_date")
    if execution_date <= signal_date:
        raise ValueError("execution_date 必须晚于 signal_date：决策必须先于执行")
    intended = parse_weight_vector(
        json.dumps(record["intended_targets"], ensure_ascii=False),
        expected_symbols=frozen_universe.symbols,
        label="artifact intended_targets",
    )
    decision_targets = parse_weight_vector(
        decision["desired_targets"],
        expected_symbols=frozen_universe.symbols,
        label="desired_targets",
    )
    if set(intended) != set(decision_targets) or any(
        abs(intended[symbol] - decision_targets[symbol]) > 1e-9 for symbol in intended
    ):
        raise ValueError("artifact intended_targets 必须等于 decision 冻结的 desired_targets")
    realized = parse_weight_vector(
        json.dumps(record["realized_weights"], ensure_ascii=False),
        expected_symbols=frozen_universe.symbols,
        label="artifact realized_weights",
        require_total_one=False,
    )
    cash_weight = parse_finite_float(record["cash_weight"], label="artifact cash_weight")
    portfolio = _require_mapping(record["portfolio"], label="artifact portfolio")
    return RqalphaExecutionArtifact(
        candidate_id=str(record["candidate_id"]),
        signal_date=signal_date,
        execution_date=execution_date,
        execution_timestamp=execution_timestamp,
        artifact_generated_at=artifact_generated_at,
        execution_status=str(record["execution_status"]),
        intended_targets=intended,
        realized_weights=realized,
        cash_weight=cash_weight,
        turnover=parse_finite_float(record["turnover"], label="artifact turnover"),
        portfolio_value=parse_finite_float(
            portfolio["portfolio_value"], label="artifact portfolio_value"
        ),
        drawdown=parse_finite_float(portfolio["drawdown"], label="artifact drawdown"),
        total_absolute_weight_deviation=sum(
            abs(intended[symbol] - realized[symbol]) for symbol in intended
        )
        + abs(cash_weight),
        native_evidence={
            str(symbol): str(text)
            for symbol, text in _require_mapping(
                record["native_evidence"], label="artifact native_evidence"
            ).items()
        },
    )
