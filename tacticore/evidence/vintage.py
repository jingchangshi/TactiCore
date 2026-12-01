"""冻结 universe、prospective provenance、历史重叠与 vintage 文件身份。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from tacticore.data.prices import load_price_csv
from tacticore.data.universe import load_universe
from tacticore.evidence.fields import (
    _require_mapping,
    sha256_file,
    sha256_frozen_repository_text,
    verify_hex_digest,
)
from tacticore.evidence.seal import normalize_signal_date, require_timezone_aware_instant

PRICE_VINTAGE_FILE = "etf_adjusted_close.csv"


CALENDAR_VINTAGE_FILE = "trading_calendar.csv"


PROVENANCE_VINTAGE_FILE = "provenance.json"


REQUIRED_VINTAGE_FILES = (PRICE_VINTAGE_FILE, CALENDAR_VINTAGE_FILE, PROVENANCE_VINTAGE_FILE)


PRICE_ENDPOINTS = ("fund_daily", "fund_adj")


UNIVERSE_RELATIVE_PATH = "config/universe.csv"


CANONICAL_PROVENANCE_RELATIVE_PATH = "data/canonical/provenance.json"


UNIVERSE_FIELDS = ("symbol", "tushare_symbol", "list_date")


@dataclass(frozen=True)
class FrozenUniverse:
    """`config/universe.csv` 的机器可验证冻结映射：symbol → tushare_symbol → list date。

    逻辑列名正确并不等于底层标的正确，因此 prospective provenance 必须绑定这份映射，
    而不是只绑定可见的 symbol 集合。
    """

    path: str
    sha256: str
    start_date: str
    symbols: tuple[str, ...]
    tushare_symbols: Mapping[str, str]
    rqalpha_symbols: Mapping[str, str]
    list_dates: Mapping[str, str]

    def identity(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "start_date": self.start_date,
            "symbols": [
                {
                    "symbol": symbol,
                    "tushare_symbol": self.tushare_symbols[symbol],
                    "list_date": self.list_dates[symbol],
                }
                for symbol in self.symbols
            ],
        }


@dataclass(frozen=True)
class VintageProvenance:
    price_as_of: pd.Timestamp
    calendar_as_of: pd.Timestamp
    download_timestamp: pd.Timestamp
    declared_hashes: dict[str, str]


@dataclass(frozen=True)
class ProspectiveVintage:
    prices: pd.DataFrame
    calendar: pd.DataFrame
    raw_calendar: pd.DataFrame
    vintage_hash: str
    provenance: VintageProvenance


def resolve_canonical_vintage_dir(canonical_parent: Path, as_of: object) -> Path:
    return Path(canonical_parent) / normalize_signal_date(as_of).date().isoformat()


def verify_canonical_vintage_location(
    vintage_dir: Path, as_of: object, *, canonical_parent: Path
) -> Path:
    """官方前瞻 vintage 只能来自 <canonical_parent>/<as-of>/，且在任何文件读取之前判定。"""
    expected_parent = Path(canonical_parent).resolve()
    resolved = Path(vintage_dir).resolve()
    if resolved.parent != expected_parent:
        raise ValueError(
            "prospective vintage 必须位于 candidate canonical vintages/<as-of>/ 目录；"
            "任意外部目录不得成为官方前瞻证据"
        )
    if resolved.name != normalize_signal_date(as_of).date().isoformat():
        raise ValueError("vintage 目录名必须等于 --as-of 的 ISO 日期")
    return resolved


def load_frozen_universe(
    root: Path, *, path: str = UNIVERSE_RELATIVE_PATH, universe: pd.DataFrame | None = None
) -> FrozenUniverse:
    """读取冻结 repository universe 映射及其 normalized SHA-256 与 canonical 起点。"""
    universe_path = Path(root) / path
    frame = load_universe(universe_path) if universe is None else universe
    if frame["symbol"].duplicated().any():
        raise ValueError("frozen universe 的 symbol 必须唯一")
    if frame["tushare_symbol"].duplicated().any():
        raise ValueError("frozen universe 的 tushare_symbol 必须唯一")
    if frame["rqalpha_symbol"].duplicated().any():
        raise ValueError("frozen universe 的 rqalpha_symbol 必须唯一")
    canonical = json.loads(
        (Path(root) / CANONICAL_PROVENANCE_RELATIVE_PATH).read_text(encoding="utf-8")
    )
    start_date = canonical.get("start_date")
    if not isinstance(start_date, str) or not start_date:
        raise ValueError("canonical provenance 缺少冻结 start_date")
    return FrozenUniverse(
        path=path,
        sha256=sha256_frozen_repository_text(universe_path),
        start_date=start_date,
        symbols=tuple(str(value) for value in frame["symbol"]),
        tushare_symbols={
            str(row.symbol): str(row.tushare_symbol) for row in frame.itertuples(index=False)
        },
        rqalpha_symbols={
            str(row.symbol): str(row.rqalpha_symbol) for row in frame.itertuples(index=False)
        },
        list_dates={
            str(row.symbol): pd.Timestamp(row.start_date).strftime("%Y%m%d")  # type: ignore[arg-type]
            for row in frame.itertuples(index=False)
        },
    )


def verify_frozen_universe_identity(declared: object, *, frozen: FrozenUniverse) -> None:
    """provenance 里的 universe 身份必须与冻结 repository universe 逐项一致。"""
    entry = _require_mapping(declared, label="provenance universe 身份声明")
    if set(entry) != {"path", "sha256", "start_date", "symbols"}:
        raise ValueError("provenance universe 字段集合与冻结 universe 身份 schema 不一致")
    if entry["path"] != frozen.path:
        raise ValueError(f"provenance universe path 必须是冻结的 {frozen.path}")
    if verify_hex_digest(entry["sha256"], label="provenance universe sha256") != frozen.sha256:
        raise ValueError("provenance universe SHA-256 与冻结 repository universe 不一致")
    if entry["start_date"] != frozen.start_date:
        raise ValueError("provenance universe start_date 与冻结 canonical 起点不一致")
    raw_symbols = entry["symbols"]
    if not isinstance(raw_symbols, list) or not raw_symbols:
        raise ValueError("provenance universe 缺少逐标的映射记录")
    declared_mapping: dict[str, tuple[str, str]] = {}
    for raw_record in raw_symbols:
        record = _require_mapping(raw_record, label="provenance universe 标的映射")
        if tuple(sorted(record)) != tuple(sorted(UNIVERSE_FIELDS)):
            raise ValueError("provenance universe 标的映射字段集合与冻结 schema 不一致")
        symbol = record["symbol"]
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("provenance universe 标的映射缺少 symbol")
        if symbol in declared_mapping:
            raise ValueError(f"provenance universe 标的映射重复: {symbol}")
        declared_mapping[symbol] = (str(record["tushare_symbol"]), str(record["list_date"]))
    if set(declared_mapping) != set(frozen.symbols):
        raise ValueError("provenance universe symbol 集合与冻结 universe 不一致")
    for symbol, (tushare_symbol, list_date) in declared_mapping.items():
        if tushare_symbol != frozen.tushare_symbols[symbol]:
            raise ValueError(
                f"provenance universe 的 {symbol} tushare_symbol 与冻结 universe 不一致"
            )
        if list_date != frozen.list_dates[symbol]:
            raise ValueError(f"provenance universe 的 {symbol} list_date 与配置起点不一致")


def load_calendar(path: Path) -> pd.DataFrame:
    calendar = pd.read_csv(path, index_col="date", parse_dates=["date"])
    if (
        calendar.empty
        or calendar.index.has_duplicates
        or not calendar.index.is_monotonic_increasing
    ):
        raise ValueError("交易日历必须非空、唯一且递增")
    if set(calendar.columns) != {"sse_open", "szse_open"}:
        raise ValueError("交易日历必须只包含 sse_open 与 szse_open")
    if not calendar.isin([0, 1]).all().all():
        raise ValueError("交易日历只能包含 0/1")
    return calendar.astype(int)


def load_provenance(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("provenance.json 必须是 JSON object")
    return payload


def validate_vintage_provenance(
    provenance: Mapping[str, Any],
    *,
    vintage_dir: Path,
    as_of: object,
    expected_source: str,
    expected_adjustment_type: str,
    frozen_universe: FrozenUniverse,
    prices: pd.DataFrame,
    calendar: pd.DataFrame,
) -> VintageProvenance:
    """真正解析 provenance.json，并把它绑定到冻结 universe 身份、实际文件与 as-of 语义。"""
    if not isinstance(provenance, Mapping):
        raise ValueError("provenance.json 必须是 JSON object")
    as_of_day = normalize_signal_date(as_of)
    as_of_token = as_of_day.strftime("%Y%m%d")
    if provenance.get("source") != expected_source:
        raise ValueError("provenance source 与冻结数据契约不一致")
    if provenance.get("end_date") != as_of_token:
        raise ValueError("provenance end_date 必须等于 --as-of")
    if provenance.get("start_date") != frozen_universe.start_date:
        raise ValueError("provenance start_date 必须是冻结 canonical 起点，不得由 CLI 覆盖")
    if provenance.get("adjustment_type") != expected_adjustment_type:
        raise ValueError("provenance adjustment 语义与冻结候选数据契约不一致")
    download_timestamp = require_timezone_aware_instant(
        provenance.get("download_timestamp"), label="provenance download_timestamp"
    )
    verify_frozen_universe_identity(provenance.get("universe"), frozen=frozen_universe)

    raw_symbols = provenance.get("symbols")
    if not isinstance(raw_symbols, list) or not raw_symbols:
        raise ValueError("provenance 缺少逐标的 symbols 记录")
    observed_symbols: set[str] = set()
    data_timestamps: list[pd.Timestamp] = []
    for raw_record in raw_symbols:
        record = _require_mapping(raw_record, label="provenance symbol 记录")
        symbol = record.get("symbol")
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("provenance symbol 记录缺少 symbol")
        if symbol in observed_symbols:
            raise ValueError(f"provenance symbol 记录重复: {symbol}")
        if symbol not in frozen_universe.tushare_symbols:
            raise ValueError(f"provenance 记录了冻结 universe 之外的 symbol: {symbol}")
        frozen_tushare_symbol = frozen_universe.tushare_symbols[symbol]
        observed_symbols.add(symbol)
        if record.get("tushare_symbol") != frozen_tushare_symbol:
            raise ValueError(f"provenance {symbol} 的 tushare_symbol 与冻结 universe 不一致")
        requests = _require_mapping(
            record.get("request_parameters"), label=f"provenance {symbol} request_parameters"
        )
        for endpoint in PRICE_ENDPOINTS:
            request = _require_mapping(
                requests.get(endpoint), label=f"provenance {symbol} {endpoint} 请求记录"
            )
            if request.get("ts_code") != frozen_tushare_symbol:
                raise ValueError(
                    f"provenance {symbol} 的 {endpoint} request ts_code 与冻结 universe 的 "
                    "tushare_symbol 不一致"
                )
            if request.get("end_date") != as_of_token:
                raise ValueError(
                    f"provenance {symbol} 的 {endpoint} request end_date 必须等于 --as-of"
                )
            if request.get("start_date") != frozen_universe.start_date:
                raise ValueError(
                    f"provenance {symbol} 的 {endpoint} request start_date 必须是冻结 "
                    "canonical 起点"
                )
        metadata = _require_mapping(record.get("metadata"), label=f"provenance {symbol} metadata")
        if metadata.get("list_date") != frozen_universe.list_dates[symbol]:
            raise ValueError(f"provenance {symbol} 的 list_date 与冻结 universe 配置起点不一致")
        try:
            data_timestamp = pd.Timestamp(record.get("data_timestamp")).normalize()  # type: ignore[arg-type]
        except (TypeError, ValueError) as error:
            raise ValueError(f"provenance {symbol} 的 data_timestamp 不可解析") from error
        if pd.isna(data_timestamp):
            raise ValueError(f"provenance {symbol} 的 data_timestamp 不可解析")
        if data_timestamp > as_of_day:
            raise ValueError(f"provenance {symbol} 的 data_timestamp 晚于 --as-of")
        data_timestamps.append(data_timestamp)
    if observed_symbols != set(frozen_universe.symbols):
        raise ValueError("provenance symbol 集合与冻结 universe 不一致")

    price_as_of = max(data_timestamps)
    if price_as_of != as_of_day:
        raise ValueError("provenance price_as_of 必须等于 --as-of：as-of 快照必须含该日价格证据")
    if prices.index.max() > as_of_day:
        raise ValueError("prospective vintage 不得包含 as-of 之后的行情")
    calendar_as_of = pd.Timestamp(calendar.index.max()).normalize()
    if calendar_as_of < as_of_day:
        raise ValueError("prospective vintage 的交易日历未覆盖 --as-of")

    declared = _require_mapping(provenance.get("files"), label="provenance files 声明")
    declared_hashes: dict[str, str] = {}
    for name, frame in ((PRICE_VINTAGE_FILE, prices), (CALENDAR_VINTAGE_FILE, calendar)):
        entry = _require_mapping(declared.get(name), label=f"provenance {name} 文件身份声明")
        declared_hash = verify_hex_digest(entry.get("sha256"), label=f"provenance {name} sha256")
        declared_rows = entry.get("rows")
        if not isinstance(declared_rows, int) or isinstance(declared_rows, bool):
            raise ValueError(f"provenance {name} rows 声明必须是整数")
        if declared_rows != len(frame):
            raise ValueError(f"provenance {name} 行数与实际文件不一致")
        if sha256_file(Path(vintage_dir) / name) != declared_hash:
            raise ValueError(f"provenance {name} SHA-256 与实际文件不一致")
        declared_hashes[name] = declared_hash
    return VintageProvenance(
        price_as_of=price_as_of,
        calendar_as_of=calendar_as_of,
        download_timestamp=download_timestamp,
        declared_hashes=declared_hashes,
    )


def verify_overlap_identical(historical: pd.DataFrame, vintage: pd.DataFrame, kind: str) -> None:
    overlap = historical.index.intersection(vintage.index)
    if overlap.empty:
        return
    try:
        pd.testing.assert_frame_equal(historical.loc[overlap], vintage.loc[overlap])
    except AssertionError as error:
        raise ValueError(f"prospective vintage 与 historical {kind} 重叠但内容不同") from error


def compute_vintage_hash(vintage_dir: Path) -> str:
    vintage_path = Path(vintage_dir)
    return hashlib.sha256(
        "".join(
            f"{name}:{sha256_file(vintage_path / name)}\n" for name in REQUIRED_VINTAGE_FILES
        ).encode()
    ).hexdigest()


def load_prospective_vintage(
    vintage_dir: Path,
    *,
    as_of: object,
    historical_cutoff: object,
    historical_prices: pd.DataFrame,
    historical_calendar: pd.DataFrame,
    expected_source: str,
    expected_adjustment_type: str,
    frozen_universe: FrozenUniverse,
) -> ProspectiveVintage:
    """读取并机器验证 candidate-specific vintage，返回截至 as-of 的组合输入。"""
    vintage_path = Path(vintage_dir)
    for name in REQUIRED_VINTAGE_FILES:
        if not (vintage_path / name).is_file():
            raise FileNotFoundError(f"prospective vintage 缺少 {name}")
    prices = load_price_csv(vintage_path / PRICE_VINTAGE_FILE)
    calendar = load_calendar(vintage_path / CALENDAR_VINTAGE_FILE)
    if list(prices.columns) != list(historical_prices.columns):
        raise ValueError("prospective vintage 的价格资产列必须与冻结 historical 基线一致")
    if list(prices.columns) != list(frozen_universe.symbols):
        raise ValueError("prospective vintage 的价格资产列必须等于冻结 universe")
    provenance = validate_vintage_provenance(
        load_provenance(vintage_path / PROVENANCE_VINTAGE_FILE),
        vintage_dir=vintage_path,
        as_of=as_of,
        expected_source=expected_source,
        expected_adjustment_type=expected_adjustment_type,
        frozen_universe=frozen_universe,
        prices=prices,
        calendar=calendar,
    )
    verify_overlap_identical(historical_prices, prices, "价格")
    verify_overlap_identical(historical_calendar, calendar, "日历")
    cutoff = pd.Timestamp(historical_cutoff)  # type: ignore[arg-type]
    prospective_prices = prices.loc[prices.index > cutoff]  # type: ignore[index]
    prospective_calendar = calendar.loc[calendar.index > cutoff]  # type: ignore[index]
    if prospective_prices.empty or prospective_calendar.empty:
        raise ValueError("prospective vintage 没有 historical_cutoff 之后的数据")
    combined_prices = pd.concat([historical_prices, prospective_prices]).sort_index()
    combined_calendar = pd.concat([historical_calendar, prospective_calendar]).sort_index()
    if combined_prices.index.has_duplicates or combined_calendar.index.has_duplicates:
        raise ValueError("prospective vintage 的重叠数据未被安全去重")
    as_of_day = normalize_signal_date(as_of)
    return ProspectiveVintage(
        prices=combined_prices.loc[:as_of_day],
        calendar=combined_calendar.loc[:as_of_day],
        raw_calendar=calendar,
        vintage_hash=compute_vintage_hash(vintage_path),
        provenance=provenance,
    )
