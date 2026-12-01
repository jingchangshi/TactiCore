"""canonical JSON、hash/content/event 身份、日期时间与生产时钟。"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from tacticore.ledger.errors import LedgerRefusal

SHANGHAI = timezone(timedelta(hours=8))


ZERO_HASH = "0" * 64


HASH_HEX_LENGTH = 64


EVENT_ID_PREFIX = "V3L-"


BATCH_ID_PREFIX = "BATCH-"


def utc_now() -> datetime:
    """生产时钟；测试通过替换本函数注入固定时点。"""
    return datetime.now(timezone.utc)


def _reject_non_finite(value: object) -> None:
    """canonical_json 拒绝 NaN/Infinity（补遗 2 §3）：先递归检查再序列化。"""
    if isinstance(value, float) and not math.isfinite(value):
        raise LedgerRefusal(f"canonical_json 拒绝非有限数值: {value!r}")
    if isinstance(value, Mapping):
        for item in value.values():
            _reject_non_finite(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _reject_non_finite(item)


def canonical_json(value: object) -> str:
    _reject_non_finite(value)
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def _verify_hex64(value: object, *, label: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != HASH_HEX_LENGTH
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise LedgerRefusal(f"{label} 必须是 64 位小写十六进制 SHA-256")
    return value


def content_hash(record_type: str, content: Mapping[str, Any], source_sha256: str) -> str:
    """语义内容哈希：payload **加**源字节 SHA，绑定幂等性（补遗 2 §3 / B D1）。

    同一自然键下源字节任何变化（包括仅多一个换行）都会改变 content_hash，
    从而被判为冲突而不是静默 no-op。
    """
    _verify_hex64(source_sha256, label="content.source_sha256")
    material = {"content": content, "source_sha256": source_sha256}
    return sha256_text(f"{record_type}\n{canonical_json(material)}")


def event_id_for(content_hash_value: str) -> str:
    return EVENT_ID_PREFIX + content_hash_value[:24]


def _require_aware_instant(value: object, *, label: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise LedgerRefusal(f"{label} 必须是非空 ISO 时间字符串")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as error:
        raise LedgerRefusal(f"{label} 不可解析: {value!r}") from error
    if parsed.tzinfo is None:
        raise LedgerRefusal(f"{label} 必须带时区，不得使用 naive timestamp")
    return parsed


def _shanghai(value: datetime) -> datetime:
    return value.astimezone(SHANGHAI)


def _ymd_of(value: datetime) -> str:
    return _shanghai(value).strftime("%Y%m%d")


def _parse_ymd(value: object, *, label: str) -> str:
    if not isinstance(value, str) or len(value) != 8 or not value.isdigit():
        raise LedgerRefusal(f"{label} 必须是 YYYYMMDD 形式的日期")
    try:
        date.fromisoformat(_iso_day(value))
    except ValueError as error:
        raise LedgerRefusal(f"{label} 不是合法日期: {value!r}") from error
    return value


def _iso_day(ymd: str) -> str:
    return f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"


def _now_shanghai() -> datetime:
    return _shanghai(utc_now())


def _reject_json_constant(value: str) -> Any:
    """`json.loads` 对 NaN/Infinity 的钩子：一律拒绝，不静默接受非有限数。"""
    raise LedgerRefusal(f"输入 JSON 含非有限数值常量 {value}，拒绝")
