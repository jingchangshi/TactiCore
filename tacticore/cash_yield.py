"""货币基金现金等价物（`CASH_EQUIVALENT`）日度计息因子纯函数模块。

背景（`EXP-V3-15` / `runner_commit=05ca702` 建模偏差修正）：

- `EXP-V3-15` 把东财天天宝 `CASH_EQUIVALENT` 按 `0%` 无息现金计价，系统性压低了
  `A0_V341_CASH` 的全窗静态指标；标准复权序列 `511880.SS`（银华日利货币 ETF）
  在 `2018-01-02..2026-08-31` 的日历口径复权年化为 `+1.95%`。
- 本模块只做一件事：从调用方提供的标准复权日线序列，或调用方显式声明的年化利率，
  计算可复用的日度计息因子，供未来实验与基准脚本统一调用。
- 序列缺失时显式抛出 :class:`CashYieldError`，**绝不静默退化为 `0%`**；历史已冻结的
  实验脚本不得调用本模块改写其既有输出。

纯函数边界：不读取固定路径、不访问网络、不写文件；唯一的 I/O 是调用方显式传入的
CSV 路径（标准复权日线，首列 `date`，其余列为 `ts_code`）。

日度因子的两种口径：

- ``daily_accrual_factor_from_series``：复权价格序列的每交易日几何平均增长因子，
  用于报告与全窗汇总；
- ``daily_accrual_factors_from_series``：复权价格序列的逐交易日因果增长因子
  ``P_t / P_{t-1}``，用于需要恢复每日现金余额路径的场景；
- ``calendar_annualized_rate_from_series``：按 `365.25` 自然日折算的年化收益率，
  用于报告与基准对账（`511880.SS` 2018-2026 即 `+1.95%`）。
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from math import isfinite
from pathlib import Path
from typing import Literal

DEFAULT_CASH_EQUIVALENT_SYMBOL = "511880.SS"
TRADING_DAYS_PER_YEAR = 252
DAYS_PER_YEAR = 365.25

CashYieldSource = Literal["ADJUSTED_SERIES", "DECLARED_ANNUAL_RATE"]
AnnualizationBasis = Literal["CALENDAR_CAGR", "TRADING_DAYS", "DECLARED"]


class CashYieldError(ValueError):
    """现金等价物计息基准缺失或非法；绝不静默返回 `0%`。"""


@dataclass(frozen=True)
class AdjustedCloseSeries:
    """标准复权日线序列；日期严格递增，价格全部为有限正数。"""

    symbol: str
    dates: tuple[str, ...]
    prices: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.dates) != len(self.prices):
            raise CashYieldError("cash_equivalent_series_length_mismatch")
        if len(self.prices) < 2:
            raise CashYieldError(f"cash_equivalent_series_too_short:{len(self.prices)}")
        previous = ""
        for trade_date in self.dates:
            if not trade_date or trade_date <= previous:
                raise CashYieldError(f"cash_equivalent_series_dates_not_increasing:{trade_date}")
            previous = trade_date
        for price in self.prices:
            _require_positive_price(price)


@dataclass(frozen=True)
class CashEquivalentAccrual:
    """一次解析得到的 `CASH_EQUIVALENT` 计息基准。"""

    source: CashYieldSource
    symbol: str | None
    daily_accrual_factor: float
    annualized_rate: float
    annualization_basis: AnnualizationBasis
    observations: int


def _require_positive_price(price: float) -> float:
    value = float(price)
    if not isfinite(value) or value <= 0.0:
        raise CashYieldError(f"cash_equivalent_invalid_price:{price!r}")
    return value


def _require_trading_days(trading_days_per_year: int) -> int:
    if trading_days_per_year <= 0:
        raise CashYieldError(
            f"cash_equivalent_invalid_trading_days_per_year:{trading_days_per_year}"
        )
    return trading_days_per_year


def _require_annual_rate(annual_rate: float) -> float:
    rate = float(annual_rate)
    if not isfinite(rate) or rate <= -1.0:
        raise CashYieldError(f"cash_equivalent_invalid_annual_rate:{annual_rate!r}")
    return rate


def _require_factor(daily_accrual_factor: float) -> float:
    factor = float(daily_accrual_factor)
    if not isfinite(factor) or factor <= 0.0:
        raise CashYieldError(f"cash_equivalent_non_positive_daily_factor:{daily_accrual_factor!r}")
    return factor


def daily_accrual_factor_from_series(prices: Sequence[float]) -> float:
    """由标准复权日线价格序列计算每交易日几何平均计息因子。

    因子只取决于首末有效复权价与观测区间数，按 ``(P_last / P_first) ** (1 / (n - 1))``
    计算；序列不足两个观测、价格非正或非有限时显式抛错，绝不返回 `0` 或 `1` 兜底。
    """

    values = [_require_positive_price(price) for price in prices]
    if len(values) < 2:
        raise CashYieldError(f"cash_equivalent_series_too_short:{len(values)}")
    intervals = len(values) - 1
    return _require_factor((values[-1] / values[0]) ** (1.0 / intervals))


def daily_accrual_factors_from_series(prices: Sequence[float]) -> list[float]:
    """由标准复权日线价格序列计算逐交易日因果计息因子 ``P_t / P_{t-1}``。

    返回长度为 ``len(prices) - 1`` 的因子序列；第 ``i`` 项对应区间
    ``prices[i-1] -> prices[i]``，不使用全窗几何均值替代，也不填充 `0`/`1`。
    序列不足两个观测、价格非正或非有限时显式抛错。
    """

    values = [_require_positive_price(price) for price in prices]
    if len(values) < 2:
        raise CashYieldError(f"cash_equivalent_series_too_short:{len(values)}")
    return [
        _require_factor(current / previous)
        for previous, current in zip(values[:-1], values[1:], strict=True)
    ]


def annualized_rate_from_daily_factor(
    daily_accrual_factor: float,
    *,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> float:
    """把每交易日计息因子折算为交易日口径年化收益率（`factor ** 252 - 1`）。"""

    factor = _require_factor(daily_accrual_factor)
    days = _require_trading_days(trading_days_per_year)
    return factor**days - 1.0


def daily_accrual_factor_from_annual_rate(
    annual_rate: float,
    *,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> float:
    """把调用方显式声明的年化收益率折算为每交易日计息因子。"""

    rate = _require_annual_rate(annual_rate)
    days = _require_trading_days(trading_days_per_year)
    return _require_factor((1.0 + rate) ** (1.0 / days))


def calendar_annualized_rate_from_series(series: AdjustedCloseSeries) -> float:
    """按自然日（`365.25` 日/年）计算复权序列年化收益率，用于报告对账。"""

    try:
        first_day = date.fromisoformat(series.dates[0])
        last_day = date.fromisoformat(series.dates[-1])
    except ValueError as exc:
        raise CashYieldError(f"cash_equivalent_invalid_date:{exc}") from exc
    elapsed_years = (last_day - first_day).days / DAYS_PER_YEAR
    if elapsed_years <= 0.0:
        raise CashYieldError(f"cash_equivalent_series_too_short:{len(series.prices)}")
    growth = series.prices[-1] / series.prices[0]
    return _require_factor(growth) ** (1.0 / elapsed_years) - 1.0


def load_adjusted_close_series(
    path: str | Path,
    *,
    symbol: str = DEFAULT_CASH_EQUIVALENT_SYMBOL,
    start_date: str | None = None,
    end_date: str | None = None,
) -> AdjustedCloseSeries:
    """从标准复权日线 CSV 读取指定标的（默认 `511880.SS`）。

    CSV 契约：首列 `date`（`YYYY-MM-DD`），其余列名为 `ts_code`，缺失值为空。
    文件不存在、缺少 `date` 列、缺少目标标的列或有效观测不足两个时显式抛
    :class:`CashYieldError`，绝不静默退化为 `0%`。
    """

    if start_date is not None and end_date is not None and start_date > end_date:
        raise CashYieldError(f"cash_equivalent_invalid_window:{start_date}..{end_date}")
    csv_path = Path(path)
    observations: list[tuple[str, float]] = []
    try:
        with csv_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            fieldnames = reader.fieldnames or []
            if "date" not in fieldnames:
                raise CashYieldError(f"cash_equivalent_missing_date_column:{csv_path}")
            if symbol not in fieldnames:
                raise CashYieldError(f"cash_equivalent_series_missing:{symbol}")
            for row in reader:
                raw_date = (row.get("date") or "").strip()
                raw_value = (row.get(symbol) or "").strip()
                if not raw_date or not raw_value:
                    continue
                if start_date is not None and raw_date < start_date:
                    continue
                if end_date is not None and raw_date > end_date:
                    continue
                try:
                    value = float(raw_value)
                except ValueError as exc:
                    raise CashYieldError(
                        f"cash_equivalent_invalid_price:{symbol}:{raw_value}"
                    ) from exc
                observations.append((raw_date, _require_positive_price(value)))
    except OSError as exc:
        raise CashYieldError(f"cash_equivalent_series_missing:{csv_path}") from exc

    if len(observations) < 2:
        raise CashYieldError(f"cash_equivalent_series_too_short:{len(observations)}")
    observations.sort(key=lambda item: item[0])
    return AdjustedCloseSeries(
        symbol=symbol,
        dates=tuple(item[0] for item in observations),
        prices=tuple(item[1] for item in observations),
    )


def resolve_cash_equivalent_accrual(
    *,
    series: AdjustedCloseSeries | None = None,
    prices: Sequence[float] | None = None,
    annual_rate: float | None = None,
    symbol: str = DEFAULT_CASH_EQUIVALENT_SYMBOL,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> CashEquivalentAccrual:
    """解析 `CASH_EQUIVALENT` 计息基准；无数据且无显式年化利率时必须报错。

    解析优先级：

    1. 调用方显式传入 ``annual_rate``：按声明值折算，并标记 ``DECLARED``；
    2. 调用方传入带日期的 ``series``：日度因子用复权序列，年化率用日历口径；
    3. 调用方只传入 ``prices``：日度因子用复权序列，年化率用交易日口径；
    4. 全部缺失：抛出 ``cash_equivalent_series_missing:<symbol>``，绝不返回 `0%`。
    """

    has_series = series is not None or prices is not None
    if annual_rate is not None and has_series:
        raise CashYieldError("cash_equivalent_conflicting_sources")
    if annual_rate is not None:
        rate = _require_annual_rate(annual_rate)
        factor = daily_accrual_factor_from_annual_rate(
            rate, trading_days_per_year=trading_days_per_year
        )
        return CashEquivalentAccrual(
            source="DECLARED_ANNUAL_RATE",
            symbol=None,
            daily_accrual_factor=factor,
            annualized_rate=rate,
            annualization_basis="DECLARED",
            observations=0,
        )
    if prices is not None:
        factor = daily_accrual_factor_from_series(prices)
        return CashEquivalentAccrual(
            source="ADJUSTED_SERIES",
            symbol=symbol,
            daily_accrual_factor=factor,
            annualized_rate=annualized_rate_from_daily_factor(
                factor, trading_days_per_year=trading_days_per_year
            ),
            annualization_basis="TRADING_DAYS",
            observations=len(prices),
        )
    if series is not None:
        factor = daily_accrual_factor_from_series(series.prices)
        return CashEquivalentAccrual(
            source="ADJUSTED_SERIES",
            symbol=series.symbol,
            daily_accrual_factor=factor,
            annualized_rate=calendar_annualized_rate_from_series(series),
            annualization_basis="CALENDAR_CAGR",
            observations=len(series.prices),
        )
    raise CashYieldError(f"cash_equivalent_series_missing:{symbol}")


def cash_equivalent_daily_accrual_factor(
    *,
    series: AdjustedCloseSeries | None = None,
    prices: Sequence[float] | None = None,
    annual_rate: float | None = None,
    symbol: str = DEFAULT_CASH_EQUIVALENT_SYMBOL,
    trading_days_per_year: int = TRADING_DAYS_PER_YEAR,
) -> float:
    """便捷入口：返回 :func:`resolve_cash_equivalent_accrual` 的日度计息因子。"""

    return resolve_cash_equivalent_accrual(
        series=series,
        prices=prices,
        annual_rate=annual_rate,
        symbol=symbol,
        trading_days_per_year=trading_days_per_year,
    ).daily_accrual_factor


__all__ = [
    "DAYS_PER_YEAR",
    "DEFAULT_CASH_EQUIVALENT_SYMBOL",
    "TRADING_DAYS_PER_YEAR",
    "AdjustedCloseSeries",
    "CashEquivalentAccrual",
    "CashYieldError",
    "annualized_rate_from_daily_factor",
    "calendar_annualized_rate_from_series",
    "cash_equivalent_daily_accrual_factor",
    "daily_accrual_factor_from_annual_rate",
    "daily_accrual_factor_from_series",
    "daily_accrual_factors_from_series",
    "load_adjusted_close_series",
    "resolve_cash_equivalent_accrual",
]
