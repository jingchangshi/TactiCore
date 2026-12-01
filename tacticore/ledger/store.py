"""台账目录/manifest、读链与批次校验、排他锁与 append/fsync。"""

from __future__ import annotations

import fcntl
import json
import os
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from tacticore.ledger import codec
from tacticore.ledger.codec import (
    BATCH_ID_PREFIX,
    ZERO_HASH,
    _parse_ymd,
    _reject_json_constant,
    _require_aware_instant,
    _verify_hex64,
    canonical_json,
    event_id_for,
    sha256_text,
)
from tacticore.ledger.errors import LedgerConflict, LedgerCorruption, LedgerRefusal
from tacticore.ledger.schema import (
    CALENDAR_BASIS,
    EARLIEST_ELIGIBLE_DAY,
    EARLIEST_ELIGIBLE_DAY_ISO,
    LEDGER_ACCOUNT_ID,
    LEDGER_VERSION,
    POLICY_BASELINE_FILENAME,
    POLICY_BASELINE_KEYS,
    PROTOCOL_COMMIT,
    PROTOCOL_COMMIT_AUTHOR_TIME_SHANGHAI,
    PROTOCOL_COMMIT_AUTHOR_TIME_UTC,
    RECORD_FILES,
    RECORD_ORDER,
    WRITER_LOCK_FILENAME,
    Draft,
    Manifest,
    _require_str,
    _validate_content,
    _validate_event,
    _validate_policy,
    _validate_source,
)


def ledger_root(explicit: Path | str | None = None) -> Path:
    if explicit is not None:
        return Path(explicit)
    environment = os.environ.get("TACTICORE_V3_LEDGER_ROOT")
    if environment:
        return Path(environment)
    return Path.home() / ".local" / "share" / "tacticore-v3-prospective-ledger"


def _manifest_path(root: Path) -> Path:
    return root / "manifest.json"


def _record_path(root: Path, record_type: str) -> Path:
    return root / RECORD_FILES[record_type]


def _expected_manifest(now: datetime) -> dict[str, Any]:
    return {
        "ledger_version": LEDGER_VERSION,
        "protocol_commit": PROTOCOL_COMMIT,
        "protocol_commit_author_time_utc": PROTOCOL_COMMIT_AUTHOR_TIME_UTC,
        "protocol_commit_author_time_shanghai": PROTOCOL_COMMIT_AUTHOR_TIME_SHANGHAI,
        "earliest_eligible_day": EARLIEST_ELIGIBLE_DAY,
        "earliest_eligible_day_iso": EARLIEST_ELIGIBLE_DAY_ISO,
        "calendar_basis": CALENDAR_BASIS,
        "account_id": LEDGER_ACCOUNT_ID,
        "record_files": RECORD_FILES,
        "created_at": now.isoformat(),
    }


def init_ledger(root: Path | str | None = None) -> dict[str, Any]:
    """初始化私有台账目录；已有 manifest 或任何事件文件时拒绝。"""
    resolved = ledger_root(root)
    resolved.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(resolved, 0o700)
    manifest_file = _manifest_path(resolved)
    if manifest_file.exists():
        raise LedgerRefusal(f"台账已初始化，拒绝覆盖: {manifest_file}")
    for name in RECORD_FILES.values():
        target = resolved / name
        if target.exists() and target.stat().st_size:
            raise LedgerRefusal(f"台账目录已有非空 {name}，拒绝初始化")
    now = codec.utc_now()
    payload = _expected_manifest(now)
    temporary = manifest_file.with_name(".manifest.json.tmp")
    temporary.write_text(canonical_json(payload) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(manifest_file)
    for name in RECORD_FILES.values():
        target = resolved / name
        target.touch(mode=0o600, exist_ok=True)
        os.chmod(target, 0o600)
    lock_file = resolved / WRITER_LOCK_FILENAME
    lock_file.touch(mode=0o600, exist_ok=True)
    os.chmod(lock_file, 0o600)
    return {"status": "INITIALIZED", "root": str(resolved), **payload}


def load_manifest(root: Path | str | None = None) -> Manifest:
    resolved = ledger_root(root)
    manifest_file = _manifest_path(resolved)
    if not manifest_file.is_file():
        raise LedgerRefusal(f"台账未初始化，缺少 {manifest_file}")
    try:
        payload = json.loads(manifest_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise LedgerCorruption("manifest.json 不是合法 JSON") from error
    if not isinstance(payload, Mapping):
        raise LedgerCorruption("manifest.json 必须是 JSON object")
    expected = _expected_manifest(codec.utc_now())
    for key, value in expected.items():
        if key == "created_at":
            continue
        if payload.get(key) != value:
            raise LedgerCorruption(
                f"manifest.{key} 与当前协议常量不一致：{payload.get(key)!r} != {value!r}"
            )
    _require_aware_instant(payload.get("created_at"), label="manifest.created_at")
    for name in RECORD_FILES.values():
        if not (resolved / name).is_file():
            raise LedgerCorruption(f"台账缺少事件文件 {name}")
    return Manifest(
        account_id=str(payload["account_id"]),
        earliest_eligible_day=str(payload["earliest_eligible_day"]),
    )


def _policy_baseline_path(root: Path) -> Path:
    return Path(root) / POLICY_BASELINE_FILENAME


def load_policy_baseline(root: Path | str | None = None) -> dict[str, str] | None:
    """读取首次合格 brief 钉住的 policy 身份；缺失是合法状态。"""
    path = _policy_baseline_path(ledger_root(root))
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise LedgerCorruption("policy_baseline.json 不是合法 JSON") from error
    if not isinstance(payload, Mapping) or set(payload) != POLICY_BASELINE_KEYS:
        raise LedgerCorruption("policy_baseline.json 字段集合与补遗 1 不一致")
    try:
        for key in ("strategy_id", "version", "production_admission"):
            _require_str(payload[key], label=f"policy_baseline.{key}")
        _verify_hex64(payload["content_hash"], label="policy_baseline.content_hash")
        _parse_ymd(
            payload["first_as_of_trade_date"], label="policy_baseline.first_as_of_trade_date"
        )
        _verify_hex64(payload["source_sha256"], label="policy_baseline.source_sha256")
        _require_aware_instant(payload["created_at"], label="policy_baseline.created_at")
    except LedgerRefusal as error:
        raise LedgerCorruption(f"policy_baseline.json 非法: {error}") from error
    return {key: str(value) for key, value in payload.items()}


def _check_policy_baseline(root: Path, policy: Mapping[str, str]) -> None:
    baseline = load_policy_baseline(root)
    if baseline is None:
        return
    for key in ("strategy_id", "version", "content_hash"):
        if baseline[key] != policy[key]:
            raise LedgerRefusal(
                f"POLICY_RELEASE_CHANGED: {key} {baseline[key]!r} -> {policy[key]!r}；"
                "不得静默换包，须所有者人工裁决"
            )


def _write_policy_baseline(
    root: Path,
    policy: Mapping[str, str],
    *,
    as_of_trade_date: str,
    source_sha256: str,
    created_at: datetime,
) -> dict[str, str]:
    path = _policy_baseline_path(root)
    if path.exists():
        return load_policy_baseline(root) or {}
    payload = {
        "strategy_id": str(policy["strategy_id"]),
        "version": str(policy["version"]),
        "content_hash": str(policy["content_hash"]),
        "production_admission": str(policy["production_admission"]),
        "first_as_of_trade_date": as_of_trade_date,
        "source_sha256": source_sha256,
        "created_at": created_at.isoformat(),
    }
    temporary = path.with_name(".policy_baseline.json.tmp")
    temporary.write_text(canonical_json(payload) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(path)
    return load_policy_baseline(root) or {}


def read_events(
    root: Path | str | None, record_type: str, *, manifest: Manifest | None = None
) -> list[dict[str, Any]]:
    resolved = ledger_root(root)
    active = manifest or load_manifest(resolved)
    path = _record_path(resolved, record_type)
    if not path.is_file():
        raise LedgerCorruption(f"台账缺少 {path.name}")
    raw = path.read_text(encoding="utf-8")
    if raw and not raw.endswith("\n"):
        raise LedgerCorruption(f"{path.name} 存在未完成的半行写入")
    events: list[dict[str, Any]] = []
    previous = ZERO_HASH
    natural_keys: set[str] = set()
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            raise LedgerCorruption(f"{path.name} 第 {line_number} 行为空")
        try:
            event = json.loads(line, parse_constant=_reject_json_constant)
        except json.JSONDecodeError as error:
            raise LedgerCorruption(f"{path.name} 第 {line_number} 行不是合法 JSON") from error
        except LedgerRefusal as error:
            raise LedgerCorruption(f"{path.name} 第 {line_number} 行非法: {error}") from error
        validated = _validate_event(event, record_type=record_type, manifest=active)
        if validated["prev_event_hash"] != previous:
            raise LedgerCorruption(f"{path.name} 第 {line_number} 行哈希链断裂")
        previous = str(validated["event_hash"])
        key = str(validated["natural_key"])
        if key in natural_keys:
            raise LedgerCorruption(f"{path.name} 出现重复 natural_key: {key}")
        natural_keys.add(key)
        events.append(dict(validated))
    return events


def _read_all_events(
    root: Path | str | None, manifest: Manifest | None = None
) -> dict[str, list[dict[str, Any]]]:
    active = manifest or load_manifest(root)
    return {
        record_type: read_events(root, record_type, manifest=active) for record_type in RECORD_FILES
    }


def _verify_batches(events_by_type: Mapping[str, Sequence[Mapping[str, Any]]]) -> dict[str, int]:
    """跨五文件按批分组：拒绝缺序号/重复序号/count 不一致/重复自然键（补遗 2 §3）。"""
    batches: dict[str, tuple[int, set[int]]] = {}
    natural_keys: set[str] = set()
    for events in events_by_type.values():
        for event in events:
            key = str(event["natural_key"])
            if key in natural_keys:
                raise LedgerCorruption(f"跨文件出现重复 natural_key: {key}")
            natural_keys.add(key)
            batch = event["ingest_batch"]
            identifier = str(batch["id"])
            count = int(batch["count"])
            ordinal = int(batch["ordinal"])
            if identifier not in batches:
                batches[identifier] = (count, set())
            existing_count, ordinals = batches[identifier]
            if existing_count != count:
                raise LedgerCorruption(f"batch {identifier} 的 count 不一致")
            if ordinal in ordinals:
                raise LedgerCorruption(f"batch {identifier} 的 ordinal {ordinal} 重复")
            ordinals.add(ordinal)
    for identifier, (count, ordinals) in batches.items():
        if ordinals != set(range(1, count + 1)):
            raise LedgerCorruption(
                f"batch {identifier} 不完整: {sorted(ordinals)} / 1..{count}；"
                "部分批已停写，拒绝重放、截断或静默修复"
            )
    return {identifier: count for identifier, (count, _) in batches.items()}


@contextmanager
def _writer_lock(root: Path, *, create: bool = True) -> Generator[None, None, None]:
    """单写者排他锁；覆盖 verify、整批预检、全部 append 与最后一次 fsync。

    `create=False` 时（只读 `verify` 路径）若锁文件不存在则不加锁，绝不向账本目录
    新增文件；`init` 会预先创建该锁文件，正常账本两条路径都加锁。
    """
    path = root / WRITER_LOCK_FILENAME
    if not create and not path.exists():
        yield
        return
    flags = os.O_RDWR | (os.O_CREAT if create else 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        if create:
            os.chmod(path, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _sort_drafts(drafts: Sequence[Draft]) -> list[Draft]:
    return sorted(
        drafts,
        key=lambda draft: (
            RECORD_ORDER[draft.record_type],
            draft.as_of_trade_date,
            draft.natural_key,
        ),
    )


def _batch_id(kind: str, source_sha: str, ordered: Sequence[Draft]) -> str:
    material = "\n".join([kind, source_sha, *(draft.content_hash for draft in ordered)])
    return BATCH_ID_PREFIX + sha256_text(material)[:24]


def _append_line(path: Path, payload: Mapping[str, Any]) -> None:
    """一行一次 append + flush + fsync；测试用此函数注入 I/O 故障。"""
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical_json(payload) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _apply_policy_gate(
    root: Path,
    *,
    policy: Mapping[str, str] | None,
    existing_signals: Sequence[Mapping[str, Any]],
) -> None:
    """补遗 1 §1：baseline 在首个非不足日钉住，之后不得静默改变。

    - `DATA_INSUFFICIENT` 日的 SIGNAL 没有 policy 身份，不构成"已有证据"；
    - 只有**已钉住**了携带 policy 身份的 SIGNAL 而 baseline 缺失时才拒绝（不得静默重建）；
    - 首个非不足日之前只写不足日 SIGNAL 是合法状态，不会被拒。
    """
    if policy is None:
        return
    policy_signals = [signal for signal in existing_signals if signal.get("policy")]
    if load_policy_baseline(root) is None and policy_signals:
        raise LedgerRefusal(
            "POLICY_BASELINE_MISSING_WITH_EVIDENCE: 已有 SIGNAL 但 policy_baseline 缺失；"
            "不得静默重建，须所有者人工复核"
        )
    _check_policy_baseline(root, policy)


def _append_drafts(
    root: Path | str | None,
    drafts: Sequence[Draft],
    *,
    batch_kind: str,
    batch_source_sha: str,
    policy: Mapping[str, str] | None = None,
    policy_source_sha256: str | None = None,
    policy_as_of_trade_date: str | None = None,
    precheck: Callable[[Mapping[str, list[dict[str, Any]]]], None] | None = None,
    clock_precheck: Callable[[datetime], None] | None = None,
) -> dict[str, Any]:
    """单写者锁内 verify 全账 → 整批预检 → 实际时钟校钟 → 追加；预检拒绝字节不变。

    - 同自然键 + 同 `content_hash` → 幂等 no-op，不新增行；
    - 同自然键 + 不同 `content_hash` → 整批拒绝，既有字节不变；
    - 只为新行分配批 ID 与 `ordinal=1..count`；
    - `clock_precheck` 在锁内、真正追加前以**实际时钟**重校窗口（等锁到次日即拒绝）；
    - I/O/崩溃：既有前缀不变，可能留下不完整新尾；停止写入并报错，`verify` 拒绝重放。
    """
    resolved = ledger_root(root)
    with _writer_lock(resolved):
        manifest = load_manifest(resolved)
        events_by_type = _read_all_events(resolved, manifest)
        _verify_batches(events_by_type)
        # 任何 append 前的**完整**全账 verify：含 policy_baseline 与 SIGNAL 一致性。
        # 只有 _verify_batches 不够：坏 baseline 之后仍可追加（B 反例 8）。
        _verify_policy_baseline_consistency(resolved, events_by_type)
        if precheck is not None:
            precheck(events_by_type)
        _apply_policy_gate(resolved, policy=policy, existing_signals=events_by_type["SIGNAL"])
        ordered = _sort_drafts(drafts)
        existing_by_key: dict[str, Mapping[str, Any]] = {}
        for events in events_by_type.values():
            for event in events:
                existing_by_key[str(event["natural_key"])] = event
        seen_drafts: dict[str, Draft] = {}
        new_drafts: list[Draft] = []
        skipped = {record_type: 0 for record_type in RECORD_FILES}
        for draft in ordered:
            _parse_ymd(draft.as_of_trade_date, label="draft.as_of_trade_date")
            _validate_source(draft.source)
            draft_status = (
                draft.content.get("status") if isinstance(draft.content, Mapping) else None
            )
            policy_required = draft.record_type in {"RECOMMENDATION", "VALUATION"} or (
                draft.record_type == "SIGNAL" and draft_status != "DATA_INSUFFICIENT"
            )
            _validate_policy(draft.policy, required=policy_required)
            if draft.missing_fields != tuple(sorted(set(draft.missing_fields))):
                raise LedgerCorruption("draft.missing_fields 必须排序且去重")
            _validate_content(draft.record_type, draft.content, draft.missing_fields)
            if draft.natural_key in seen_drafts:
                raise LedgerConflict(f"同一批输入产生重复 natural_key: {draft.natural_key}")
            seen_drafts[draft.natural_key] = draft
            prior = existing_by_key.get(draft.natural_key)
            if prior is not None:
                if prior["content_hash"] != draft.content_hash:
                    raise LedgerConflict(
                        f"{draft.record_type} natural_key={draft.natural_key} 已存在不同内容；"
                        "append-only 协议拒绝覆盖"
                    )
                skipped[draft.record_type] += 1
                continue
            new_drafts.append(draft)
        batch_id = _batch_id(batch_kind, batch_source_sha, new_drafts)
        recorded_at = codec.utc_now()
        if clock_precheck is not None:
            clock_precheck(recorded_at)
        appended = {record_type: 0 for record_type in RECORD_FILES}
        last_hashes = {
            record_type: (events[-1]["event_hash"] if events else ZERO_HASH)
            for record_type, events in events_by_type.items()
        }
        count = len(new_drafts)
        for ordinal, draft in enumerate(new_drafts, start=1):
            event = {
                "ledger_version": LEDGER_VERSION,
                "protocol_commit": PROTOCOL_COMMIT,
                "record_type": draft.record_type,
                "event_id": event_id_for(draft.content_hash),
                "natural_key": draft.natural_key,
                "account_id": manifest.account_id,
                "as_of_trade_date": draft.as_of_trade_date,
                "source": draft.source,
                "policy": draft.policy,
                "missing_fields": list(draft.missing_fields),
                "ingest_batch": {"id": batch_id, "ordinal": ordinal, "count": count},
                "recorded_at": recorded_at.isoformat(),
                "content_hash": draft.content_hash,
                "content": draft.content,
                "prev_event_hash": last_hashes[draft.record_type],
            }
            event["event_hash"] = sha256_text(canonical_json(event))
            _validate_event(event, record_type=draft.record_type, manifest=manifest)
            try:
                _append_line(_record_path(resolved, draft.record_type), event)
            except OSError as error:
                raise LedgerRefusal(
                    f"APPEND_IO_FAILURE: 批 {batch_id} 在 ordinal {ordinal}/{count} 写入失败"
                    f"（{error}）；既有前缀不变但可能留下不完整新尾，停止写入；"
                    "运行 verify 复核，不得截断或重试补行"
                ) from error
            last_hashes[draft.record_type] = str(event["event_hash"])
            appended[draft.record_type] += 1
        if policy is not None and count:
            if policy_source_sha256 is None or policy_as_of_trade_date is None:
                raise LedgerCorruption("写入 policy_baseline 缺少来源 SHA 或 as_of")
            _write_policy_baseline(
                resolved,
                policy,
                as_of_trade_date=policy_as_of_trade_date,
                source_sha256=policy_source_sha256,
                created_at=recorded_at,
            )
        total_appended = sum(appended.values())
    return {
        "status": "INGESTED" if total_appended else "IDEMPOTENT_NOOP",
        "batch_id": batch_id,
        "batch_event_count": count,
        "appended": appended,
        "skipped_idempotent": skipped,
        "total_appended": total_appended,
        "recorded_at": recorded_at.isoformat(),
    }


def _verify_policy_baseline_consistency(
    root: Path, events_by_type: Mapping[str, Sequence[Mapping[str, Any]]]
) -> Mapping[str, str] | None:
    """全账 verify 的一部分：baseline 与每条携带 policy 的 SIGNAL 必须一致。"""
    baseline = load_policy_baseline(root)
    if baseline is None:
        return None
    for signal in events_by_type["SIGNAL"]:
        policy = signal["policy"]
        if policy is None:
            continue
        for key in ("strategy_id", "version", "content_hash"):
            if str(policy.get(key)) != baseline[key]:
                raise LedgerCorruption(
                    f"SIGNAL {signal['as_of_trade_date']} policy.{key} 与 policy_baseline 不一致"
                )
    return baseline


def verify_ledger(root: Path | str | None = None) -> dict[str, Any]:
    resolved = ledger_root(root)
    manifest = load_manifest(resolved)
    with _writer_lock(resolved, create=False):
        events_by_type = _read_all_events(resolved, manifest)
        batches = _verify_batches(events_by_type)
        baseline = _verify_policy_baseline_consistency(resolved, events_by_type)
    counts = {record_type: len(events) for record_type, events in events_by_type.items()}
    last_hashes: dict[str, str] = {}
    for record_type, events in events_by_type.items():
        last_hashes[record_type] = str(events[-1]["event_hash"]) if events else ZERO_HASH
    return {
        "status": "OK",
        "ledger_version": LEDGER_VERSION,
        "protocol_commit": PROTOCOL_COMMIT,
        "earliest_eligible_day": manifest.earliest_eligible_day,
        "account_id": manifest.account_id,
        "counts": counts,
        "total_events": sum(counts.values()),
        "batches": batches,
        "last_event_hash": last_hashes,
        "policy_baseline": baseline,
    }
