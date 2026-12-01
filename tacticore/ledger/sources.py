"""只读 SQLite 来源：账户库 schema 指纹与受信交易日历查询。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from tacticore.ledger.codec import _parse_ymd, canonical_json, sha256_text
from tacticore.ledger.errors import LedgerRefusal
from tacticore.ledger.schema import ACCOUNT_EVENT_COLUMNS


def _open_readonly_sqlite(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise LedgerRefusal(f"只读账户库不存在: {path}")
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def _account_event_schema_fingerprint(connection: sqlite3.Connection) -> str:
    rows = connection.execute(
        "SELECT name, type, \"notnull\", pk FROM pragma_table_info('account_event') ORDER BY cid"
    ).fetchall()
    if not rows:
        raise LedgerRefusal("account_event 表不存在")
    columns = [dict(row) for row in rows]
    names = {str(column["name"]) for column in columns}
    missing = set(ACCOUNT_EVENT_COLUMNS).difference(names)
    if missing:
        raise LedgerRefusal(f"account_event 缺少协议字段: {sorted(missing)}")
    return sha256_text(canonical_json(columns))


def _default_calendar_db() -> Path | None:
    configured = os.environ.get("TACTICORE_V3_LEDGER_CALENDAR_DB")
    if configured:
        return Path(configured)
    return None


def _calendar_open_days(calendar_db: Path | str | None, day: str) -> list[str] | None:
    """只读取信交易日历，确认 `day` 是开市日。

    返回 `[day]`（开市）、`[]`（日历明确休市/未知日期）、`None`（日历不可用/未配置）。
    调用方对 `None`/`[]` 一律整次拒绝（补遗 2 §1）。
    """
    resolved = Path(calendar_db) if calendar_db is not None else _default_calendar_db()
    if resolved is None:
        return None
    if not resolved.is_file():
        raise LedgerRefusal(f"受信交易日历库不存在: {resolved}")
    connection = _open_readonly_sqlite(resolved)
    try:
        rows = connection.execute(
            "SELECT cal_date, is_open FROM trade_cal WHERE cal_date = ?", (day,)
        ).fetchall()
    except sqlite3.DatabaseError as error:
        raise LedgerRefusal("交易日历库缺少 trade_cal 表") from error
    finally:
        connection.close()
    if not rows:
        return []
    return [day] if int(rows[0]["is_open"] or 0) == 1 else []


def _open_days(calendar_db: Path | str, *, start: str, end: str) -> list[str]:
    connection = _open_readonly_sqlite(Path(calendar_db))
    try:
        rows = connection.execute(
            "SELECT cal_date FROM trade_cal WHERE is_open = 1 AND cal_date >= ? AND cal_date <= ? "
            "ORDER BY cal_date",
            (start, end),
        ).fetchall()
    except sqlite3.DatabaseError as error:
        raise LedgerRefusal("交易日历库缺少 trade_cal 表") from error
    finally:
        connection.close()
    days: list[str] = []
    for row in rows:
        value = str(row["cal_date"])
        _parse_ymd(value, label="trade_cal.cal_date")
        days.append(value)
    return days
