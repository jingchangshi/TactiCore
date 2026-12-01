#!/usr/bin/env python3
"""V3 账户前瞻台账：只读消费 FinanceMCP 日报与只读账户库的 append-only 事件台账。

协议：`research/batches/v3_prospective_ledger/PROTOCOL_V1.md`（commit `5c76846`）。
本模块只实现协议规定的五类事件（SIGNAL / RECOMMENDATION / CONFIRMED_FILL /
UNEXECUTED_REASON / VALUATION）、幂等键、哈希链、显式缺失与只读输入校验。

它**不**包含策略语义、账户会计、撮合、调度器、数据库写入或通用研究框架：

- 不调用任何可能写入的 FinanceMCP CLI；
- `portfolio.sqlite` 只以 `file:...?mode=ro` + `PRAGMA query_only=ON` 打开；
- 事件只追加到用户私有目录（默认 `~/.local/share/tacticore-v3-prospective-ledger`），
  不写入仓库、不写入生产库。

生产入口全部是人工命令；本模块不注册任何定时器。
"""

# 实现按架构拆分到 `tacticore/ledger/`（errors / codec / schema / store / sources /
# ingest / status）；本模块保留旧入口 `main(argv)`、原命令参数、退出码与公开入口，
# 并作为旧内部符号的兼容门面。上面的 docstring 同时是 CLI `--help` 的 description，
# 必须与拆分前保持逐字节一致。

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from tacticore.ledger import codec, ingest, schema, sources, status, store
from tacticore.ledger.codec import (
    BATCH_ID_PREFIX,
    EVENT_ID_PREFIX,
    HASH_HEX_LENGTH,
    SHANGHAI,
    ZERO_HASH,
    canonical_json,
    content_hash,
    event_id_for,
    sha256_bytes,
    sha256_file,
    sha256_text,
    utc_now,
)
from tacticore.ledger.errors import (
    LedgerConflict,
    LedgerCorruption,
    LedgerError,
    LedgerRefusal,
)
from tacticore.ledger.ingest import (
    _validate_brief,
    ingest_brief,
    ingest_confirmed_fills,
    ingest_unexecuted_reason,
)
from tacticore.ledger.schema import (
    ACCOUNT_EVENT_COLUMNS,
    ACTION_ALLOWED_KEYS,
    BRIEF_SCHEMA,
    HOLDING_EXPECTED_FIELDS,
    LEDGER_VERSION,
    LEG_ALLOWED_KEYS,
    OBSERVATION_TRIGGERS_UNPROJECTED,
    POLICY_BASELINE_FILENAME,
    PROTOCOL_COMMIT,
    REASON_SCHEMA,
    RECORD_FILES,
    SIGNAL_DECONCENTRATION_KEYS,
    SIGNAL_DECONCENTRATION_TYPES,
    VALUATION_HOLDING_KEYS,
    Draft,
    _project_typed_block,
    _validate_signal_content,
    _validate_valuation_content,
)
from tacticore.ledger.status import status_report
from tacticore.ledger.store import (
    Manifest,
    _append_drafts,
    _append_line,
    _writer_lock,
    init_ledger,
    ledger_root,
    load_manifest,
    load_policy_baseline,
    read_events,
    verify_ledger,
)

_LEGACY_MODULES = (codec, schema, store, sources, ingest, status)

__all__ = [
    "ACCOUNT_EVENT_COLUMNS",
    "ACTION_ALLOWED_KEYS",
    "BATCH_ID_PREFIX",
    "BRIEF_SCHEMA",
    "Draft",
    "EVENT_ID_PREFIX",
    "HASH_HEX_LENGTH",
    "HOLDING_EXPECTED_FIELDS",
    "LEDGER_VERSION",
    "LEG_ALLOWED_KEYS",
    "LedgerConflict",
    "LedgerCorruption",
    "LedgerError",
    "LedgerRefusal",
    "Manifest",
    "OBSERVATION_TRIGGERS_UNPROJECTED",
    "POLICY_BASELINE_FILENAME",
    "PROTOCOL_COMMIT",
    "REASON_SCHEMA",
    "RECORD_FILES",
    "SHANGHAI",
    "SIGNAL_DECONCENTRATION_KEYS",
    "SIGNAL_DECONCENTRATION_TYPES",
    "VALUATION_HOLDING_KEYS",
    "ZERO_HASH",
    "_append_drafts",
    "_append_line",
    "_project_typed_block",
    "_validate_brief",
    "_validate_signal_content",
    "_validate_valuation_content",
    "_writer_lock",
    "canonical_json",
    "content_hash",
    "event_id_for",
    "ingest_brief",
    "ingest_confirmed_fills",
    "ingest_unexecuted_reason",
    "init_ledger",
    "ledger_root",
    "load_manifest",
    "load_policy_baseline",
    "main",
    "read_events",
    "sha256_bytes",
    "sha256_file",
    "sha256_text",
    "status_report",
    "utc_now",
    "verify_ledger",
]


def __getattr__(name: str) -> Any:
    """旧内部符号（如 `_validate_source`）的只读兼容查找；不参与 patch seam。"""
    for module in _LEGACY_MODULES:
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# --------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------


def _default_portfolio_db() -> Path:
    configured = os.environ.get("ASHARE_PORTFOLIO_DB_PATH")
    if configured:
        return Path(configured)
    return Path.home() / ".local" / "share" / "ashare-private" / "portfolio.sqlite"


def _print(payload: Mapping[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ledger-root",
        default=None,
        help=(
            "私有台账目录；默认 TACTICORE_V3_LEDGER_ROOT 或 "
            "~/.local/share/tacticore-v3-prospective-ledger"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init", help="初始化台账目录（仅首次）")
    brief = subparsers.add_parser("ingest-brief", help="追加一份当日 FinanceMCP brief")
    brief.add_argument("--brief", required=True, help="daily-briefs/YYYYMMDD.json 路径")
    brief.add_argument(
        "--calendar-db",
        default=None,
        help=(
            "受信只读交易日历（ashare.sqlite 的 trade_cal）；缺省 "
            "TACTICORE_V3_LEDGER_CALENDAR_DB；未知即拒绝整次运行"
        ),
    )
    fills = subparsers.add_parser("ingest-fills", help="只读导入券商确认成交")
    fills.add_argument("--portfolio-db", default=None, help="portfolio.sqlite 路径")
    reason = subparsers.add_parser("ingest-unexecuted-reason", help="追加显式未执行原因")
    reason.add_argument("--input", required=True, help="原因 JSON 路径")
    subparsers.add_parser("verify", help="只读校验哈希链、schema 与 batch 完整性")
    status_parser = subparsers.add_parser("status", help="只读复核与暂停建议")
    status_parser.add_argument("--calendar-db", default=None, help="只读 FinanceMCP ashare.sqlite")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = ledger_root(args.ledger_root)
    try:
        if args.command == "init":
            _print(init_ledger(root))
        elif args.command == "ingest-brief":
            _print(ingest_brief(args.brief, root=root, calendar_db=args.calendar_db))
        elif args.command == "ingest-fills":
            _print(
                ingest_confirmed_fills(
                    portfolio_db=args.portfolio_db or _default_portfolio_db(), root=root
                )
            )
        elif args.command == "ingest-unexecuted-reason":
            _print(ingest_unexecuted_reason(args.input, root=root))
        elif args.command == "verify":
            _print(verify_ledger(root))
        elif args.command == "status":
            _print(status_report(root, calendar_db=args.calendar_db))
        else:  # pragma: no cover - argparse enforces the command set
            raise LedgerRefusal(f"未知命令: {args.command}")
    except LedgerConflict as error:
        _print({"status": "CONFLICT", "error": str(error)})
        return 2
    except LedgerRefusal as error:
        _print({"status": "REFUSED", "error": str(error)})
        return 2
    except LedgerCorruption as error:
        _print({"status": "CORRUPT", "error": str(error)})
        return 2
    except (sqlite3.DatabaseError, OSError) as error:
        _print({"status": "ERROR", "error": str(error)})
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
