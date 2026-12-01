"""Evidence 字段的通用解析与文件身份原语（无业务语义）。"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

HASH_HEX_LENGTH = 64


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_frozen_repository_text(path: Path) -> str:
    """Hash frozen repository text consistently across LF and CRLF checkouts."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_hex_digest(value: object, *, label: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != HASH_HEX_LENGTH
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError(f"{label} 必须是 64 位小写十六进制 SHA-256")
    return value


def parse_iso_date(value: object, *, label: str) -> pd.Timestamp:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} 必须是非空 ISO 日期字符串")
    try:
        parsed = pd.Timestamp(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} 不可解析为日期: {value!r}") from error
    if pd.isna(parsed) or parsed.tzinfo is not None or parsed.normalize() != parsed:
        raise ValueError(f"{label} 必须是 YYYY-MM-DD 形式的日期")
    return parsed


def _decode_json(raw: object, *, label: str) -> Any:
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"{label} 必须是非空 JSON 字符串")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"{label} 不是合法 JSON") from error


def parse_json_object(raw: object, *, label: str) -> dict[str, Any]:
    payload = _decode_json(raw, label=label)
    if not isinstance(payload, dict):
        raise ValueError(f"{label} 必须是 JSON object")
    return payload


def parse_json_list(raw: object, *, label: str) -> list[Any]:
    payload = _decode_json(raw, label=label)
    if not isinstance(payload, list):
        raise ValueError(f"{label} 必须是 JSON array")
    return payload


def parse_finite_float(raw: object, *, label: str) -> float:
    if isinstance(raw, bool) or raw is None or raw == "":
        raise ValueError(f"{label} 必须是数值")
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} 必须是数值") from error
    if not math.isfinite(value):
        raise ValueError(f"{label} 必须是有限数值")
    return value


def parse_weight_vector(
    raw: object,
    *,
    expected_symbols: Iterable[str],
    label: str,
    require_total_one: bool = True,
) -> dict[str, float]:
    payload = parse_json_object(raw, label=label)
    if set(payload) != set(expected_symbols):
        raise ValueError(f"{label} 必须完整覆盖冻结 universe 的每个标的")
    weights: dict[str, float] = {}
    for symbol, value in payload.items():
        weight = parse_finite_float(value, label=f"{label}.{symbol}")
        if weight < 0.0 or weight > 1.0:
            raise ValueError(f"{label}.{symbol} 必须落在 [0, 1] 区间")
        weights[symbol] = weight
    total = sum(weights.values())
    if require_total_one and abs(total - 1.0) > 1e-6:
        raise ValueError(f"{label} 的权重合计必须为一")
    if not require_total_one and total > 1.0 + 1e-6:
        raise ValueError(f"{label} 的权重合计不得超过一")
    return weights


def _require_mapping(value: object, *, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} 必须是 JSON object")
    return value
