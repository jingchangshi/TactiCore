"""Append-only observation 表：schema、路径识别、官方候选 verifier 注入与唯一追加点。"""

from __future__ import annotations

import csv
import os
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

CANONICAL_OBSERVATION_LAYOUTS = {
    "S2_R1": ("research", "shadow", "s2_r1", "observations.csv"),
    "S4C_R1": ("research", "shadow", "s4c_r1", "observations.csv"),
}


def read_event_rows(path: Path, fields: Sequence[str]) -> list[dict[str, str]]:
    field_names = tuple(fields)
    if not Path(path).is_file():
        raise FileNotFoundError("observations.csv 必须先以协议表头创建")
    with Path(path).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows:
        raise ValueError("observations.csv 缺少协议表头")
    if tuple(rows[0]) != field_names:
        raise ValueError("observations.csv schema 与冻结协议不一致")
    return [dict(zip(field_names, row, strict=True)) for row in rows[1:]]


def verify_no_duplicate_event(rows: Iterable[Mapping[str, str]], record: Mapping[str, str]) -> None:
    for row in rows:
        if (
            row["record_type"] == record["record_type"]
            and row["candidate_id"] == record["candidate_id"]
            and row["signal_date"] == record["signal_date"]
        ):
            raise ValueError(
                "append-only 协议禁止重复写入同一 candidate + signal_date 的 "
                f"{record['record_type']} record"
            )


def _canonical_observations_target(record_path: Path) -> tuple[str, Path] | None:
    """解析官方 observation 表对应的候选；解析路径与词法路径都参与判定。"""
    lexical_path = Path(os.path.abspath(record_path))
    resolved_path = record_path.resolve()
    for candidate_id, suffix in CANONICAL_OBSERVATION_LAYOUTS.items():
        for candidate_path in (resolved_path, lexical_path):
            if candidate_path.parts[-4:] == suffix:
                return candidate_id, candidate_path
    return None


class OfficialObservationVerifier(Protocol):
    """官方候选 observation 行 verifier；由研究侧按 candidate_id 显式注册。"""

    candidate_id: str

    def verify(
        self, record: Mapping[str, str], *, root: Path, rows: Sequence[Mapping[str, str]]
    ) -> None: ...


_OFFICIAL_VERIFIERS: dict[str, OfficialObservationVerifier] = {}


def register_official_verifier(verifier: OfficialObservationVerifier) -> None:
    """注册（或幂等覆盖）候选专属 verifier；tacticore 本身不 import research。"""
    _OFFICIAL_VERIFIERS[verifier.candidate_id] = verifier


def official_verifier(candidate_id: str) -> OfficialObservationVerifier:
    """按 canonical 路径识别出的 candidate_id 取 verifier；缺失即失败关闭。"""
    try:
        return _OFFICIAL_VERIFIERS[candidate_id]
    except KeyError as error:
        raise ValueError(
            f"官方 candidate {candidate_id} 缺少已注册的 observation verifier；拒绝追加"
        ) from error


def append_event_row(record: Mapping[str, str], *, path: Path, fields: Sequence[str]) -> None:
    """单一追加点：schema 与重复校验完成后才打开文件，失败不改变 evidence bytes。

    官方 candidate observation 表（S2_R1 / S4C_R1）的 verifier 由研究侧按 candidate_id
    注册：它必须对照冻结候选、signal-date vintage、manifest/vintage 哈希与 signal-day seal
    验证该行。verifier 只由 canonical 路径识别出的 candidate_id 选择，绝不按行内字段选择；
    官方路径缺少 verifier 时失败关闭。只有非官方路径（fixture / 通用事件表）不做候选级校验。
    """
    field_names = tuple(fields)
    if tuple(record.keys()) != field_names:
        raise ValueError("record 字段集合与冻结 observation schema 不一致")
    existing = read_event_rows(path, field_names)
    verify_no_duplicate_event(existing, record)
    record_path = Path(path)
    official = _canonical_observations_target(record_path)
    if official is not None:
        candidate_id, official_path = official
        lexical_path = Path(os.path.abspath(record_path))
        if lexical_path.is_symlink():
            raise ValueError(f"{candidate_id} canonical observations 不允许是符号链接")
        if record.get("candidate_id") != candidate_id:
            raise ValueError(
                f"{candidate_id} canonical observations 的 candidate_id 必须是 {candidate_id}"
            )
        # 仓库根：<root>/research/shadow/<candidate>/observations.csv
        root = official_path.parent.parents[2]
        official_verifier(candidate_id).verify(record, root=root, rows=existing)
    with Path(path).open("a", encoding="utf-8", newline="") as handle:
        csv.DictWriter(handle, fieldnames=list(field_names)).writerow(dict(record))
