"""`tacticore.cash_yield` 货币基金日度计息因子纯函数测试。

锁定 `511880.SS`（银华日利货币 ETF）2018-2026 复权日历口径 `+1.95%` 基准，
并验证缺失序列时显式报错、绝不静默退化为 `0%`。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tacticore.cash_yield import (
    DEFAULT_CASH_EQUIVALENT_SYMBOL,
    TRADING_DAYS_PER_YEAR,
    AdjustedCloseSeries,
    CashYieldError,
    annualized_rate_from_daily_factor,
    calendar_annualized_rate_from_series,
    cash_equivalent_daily_accrual_factor,
    daily_accrual_factor_from_annual_rate,
    daily_accrual_factor_from_series,
    daily_accrual_factors_from_series,
    load_adjusted_close_series,
    resolve_cash_equivalent_accrual,
)

CANONICAL_PATH = Path(__file__).resolve().parents[1] / "data/canonical/etf_adjusted_close.csv"


def test_default_symbol_is_511880_money_market_etf() -> None:
    assert DEFAULT_CASH_EQUIVALENT_SYMBOL == "511880.SS"
    assert TRADING_DAYS_PER_YEAR == 252


def test_canonical_511880_series_matches_195pct_calendar_baseline() -> None:
    series = load_adjusted_close_series(
        CANONICAL_PATH,
        start_date="2018-01-02",
        end_date="2026-08-31",
    )
    assert series.symbol == "511880.SS"
    assert len(series.prices) > 2_000
    assert series.dates[0] == "2018-01-02"
    assert series.dates[-1] == "2026-08-31"

    accrual = resolve_cash_equivalent_accrual(series=series)
    assert accrual.source == "ADJUSTED_SERIES"
    assert accrual.symbol == "511880.SS"
    assert accrual.annualization_basis == "CALENDAR_CAGR"
    assert accrual.observations == len(series.prices)
    # EXP-V3-15 修正基准：2018-2026 复权日历年化 +1.95%。
    assert round(accrual.annualized_rate * 100, 2) == 1.95
    assert accrual.annualized_rate == pytest.approx(0.0195, abs=5e-4)
    assert accrual.daily_accrual_factor > 1.0
    assert cash_equivalent_daily_accrual_factor(series=series) == accrual.daily_accrual_factor


def test_trading_day_annualization_uses_observed_daily_factor() -> None:
    series = load_adjusted_close_series(
        CANONICAL_PATH,
        start_date="2018-01-02",
        end_date="2026-08-31",
    )
    factor = daily_accrual_factor_from_series(series.prices)
    trading_day_rate = annualized_rate_from_daily_factor(factor)

    assert factor == pytest.approx(1.0000797912242911, rel=0, abs=1e-12)
    assert trading_day_rate == pytest.approx(0.020310085376952447, rel=0, abs=1e-9)
    assert trading_day_rate > 0.0


def test_missing_series_raises_instead_of_silently_zeroing() -> None:
    with pytest.raises(CashYieldError, match="cash_equivalent_series_missing:511880.SS"):
        resolve_cash_equivalent_accrual()
    with pytest.raises(CashYieldError, match="cash_equivalent_series_missing:511880.SS"):
        cash_equivalent_daily_accrual_factor()
    with pytest.raises(CashYieldError, match="cash_equivalent_series_too_short:0"):
        daily_accrual_factor_from_series([])
    with pytest.raises(CashYieldError, match="cash_equivalent_series_too_short:1"):
        resolve_cash_equivalent_accrual(prices=[1.0])
    with pytest.raises(CashYieldError, match="cash_equivalent_series_too_short:0"):
        daily_accrual_factors_from_series([])
    with pytest.raises(CashYieldError, match="cash_equivalent_series_too_short:1"):
        daily_accrual_factors_from_series([1.0])


def test_daily_accrual_factors_from_series_returns_causal_path() -> None:
    factors = daily_accrual_factors_from_series([100.0, 110.0, 99.0])

    assert factors == pytest.approx([1.1, 0.9], rel=0, abs=1e-12)
    assert len(factors) == 2


def test_daily_accrual_factors_product_matches_geometric_mean() -> None:
    prices = [100.0, 110.0, 99.0, 108.9]
    factors = daily_accrual_factors_from_series(prices)
    product = 1.0
    for factor in factors:
        product *= factor

    assert product ** (1.0 / (len(prices) - 1)) == pytest.approx(
        daily_accrual_factor_from_series(prices), rel=0, abs=1e-12
    )


def test_missing_symbol_column_raises_explicit_error(tmp_path: Path) -> None:
    csv_path = tmp_path / "adjusted_close.csv"
    csv_path.write_text(
        "date,159549.SZ\n2018-01-02,1.0\n2018-01-03,1.01\n",
        encoding="utf-8",
    )
    with pytest.raises(CashYieldError, match="cash_equivalent_series_missing:511880.SS"):
        load_adjusted_close_series(csv_path)


def test_missing_csv_file_raises_explicit_error(tmp_path: Path) -> None:
    with pytest.raises(CashYieldError, match="cash_equivalent_series_missing"):
        load_adjusted_close_series(tmp_path / "does-not-exist.csv")


@pytest.mark.parametrize("bad_price", [0.0, -1.0, float("nan"), float("inf"), float("-inf")])
def test_invalid_prices_raise_explicit_error(bad_price: float) -> None:
    with pytest.raises(CashYieldError, match="cash_equivalent_invalid_price"):
        daily_accrual_factor_from_series([1.0, bad_price])
    with pytest.raises(CashYieldError, match="cash_equivalent_invalid_price"):
        resolve_cash_equivalent_accrual(prices=[bad_price, 1.0])
    with pytest.raises(CashYieldError, match="cash_equivalent_invalid_price"):
        daily_accrual_factors_from_series([1.0, bad_price])


def test_declared_annual_rate_is_compounded_not_zero() -> None:
    accrual = resolve_cash_equivalent_accrual(annual_rate=0.0195)

    assert accrual.source == "DECLARED_ANNUAL_RATE"
    assert accrual.symbol is None
    assert accrual.annualization_basis == "DECLARED"
    assert accrual.annualized_rate == 0.0195
    assert accrual.daily_accrual_factor == pytest.approx(
        daily_accrual_factor_from_annual_rate(0.0195), rel=0, abs=0
    )
    assert accrual.daily_accrual_factor > 1.0
    assert accrual.daily_accrual_factor**TRADING_DAYS_PER_YEAR - 1.0 == pytest.approx(0.0195)


def test_conflicting_declared_rate_and_series_raise() -> None:
    with pytest.raises(CashYieldError, match="cash_equivalent_conflicting_sources"):
        resolve_cash_equivalent_accrual(annual_rate=0.0195, prices=[1.0, 1.01])


@pytest.mark.parametrize("bad_rate", [-1.0, -2.0, float("nan"), float("inf")])
def test_invalid_declared_annual_rate_raises(bad_rate: float) -> None:
    with pytest.raises(CashYieldError, match="cash_equivalent_invalid_annual_rate"):
        daily_accrual_factor_from_annual_rate(bad_rate)


def test_synthetic_series_recovers_exact_daily_factor() -> None:
    prices = [1.0003**i for i in range(253)]
    factor = daily_accrual_factor_from_series(prices)

    assert factor == pytest.approx(1.0003, rel=0, abs=1e-12)
    assert annualized_rate_from_daily_factor(factor) == pytest.approx(
        1.0003**TRADING_DAYS_PER_YEAR - 1.0, rel=0, abs=1e-12
    )


def test_adjusted_close_series_rejects_non_increasing_dates() -> None:
    with pytest.raises(CashYieldError, match="cash_equivalent_series_dates_not_increasing"):
        AdjustedCloseSeries(
            symbol="511880.SS",
            dates=("2018-01-03", "2018-01-02"),
            prices=(1.0, 1.01),
        )


def test_loader_window_filters_observations() -> None:
    series = load_adjusted_close_series(
        CANONICAL_PATH,
        start_date="2025-01-02",
        end_date="2025-12-31",
    )
    assert series.dates[0].startswith("2025-")
    assert series.dates[-1].startswith("2025-")
    rate = calendar_annualized_rate_from_series(series)
    assert rate > 0.0
