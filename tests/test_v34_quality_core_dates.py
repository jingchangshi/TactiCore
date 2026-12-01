"""Synthetic date boundaries for the v3.4.x QualityCore v2 filter."""

from __future__ import annotations

import pytest

from tacticore.v34.policy import passes_quality_core_v2


@pytest.mark.parametrize(
    ("end_date", "ann_date", "trade_date", "expected"),
    [
        pytest.param(
            "20240229",
            "20240228",
            "20240301",
            (False, "LOOKAHEAD_ANN_DATE"),
            id="announcement-before-report-end",
        ),
        pytest.param(
            "20240229",
            "20240302",
            "20240301",
            (False, "LOOKAHEAD_ANN_DATE"),
            id="announcement-after-trade-date",
        ),
        pytest.param(
            "20240331",
            "20240301",
            "20240301",
            (False, "LOOKAHEAD_ANN_DATE"),
            id="future-report-end",
        ),
        pytest.param(
            "20221231",
            "20230229",
            "20230301",
            (False, "INVALID_FINANCIAL_DATES"),
            id="impossible-announcement-date",
        ),
        pytest.param(
            "20240229",
            "20240431",
            "20240301",
            (False, "INVALID_FINANCIAL_DATES"),
            id="impossible-announcement-date-before-order-check",
        ),
        pytest.param(
            "20240230",
            "20240301",
            "20240301",
            (False, "INVALID_FINANCIAL_DATES"),
            id="impossible-report-end",
        ),
        pytest.param(
            "20241231",
            "20250131",
            "20250229",
            (False, "INVALID_FINANCIAL_DATES"),
            id="impossible-trade-date",
        ),
        pytest.param(
            "20240229",
            "20240301",
            "2024/03/01",
            (False, "INVALID_FINANCIAL_DATES"),
            id="malformed-trade-date",
        ),
        pytest.param(
            "2024-02-29", "20240229", "2024-02-29", (True, None), id="age-zero-mixed-formats"
        ),
        pytest.param(
            "20240229", "2024-03-01", "20240301", (True, None), id="dashed-announcement-at-trade"
        ),
        pytest.param("20240229", "20240301", "20250901", (True, None), id="age-550"),
        pytest.param(
            "20240229", "20240301", "20250902", (False, "STALE_OR_FUTURE_REPORT"), id="age-551"
        ),
    ],
)
def test_quality_core_v2_requires_real_ordered_dates(
    end_date: str,
    ann_date: str,
    trade_date: str,
    expected: tuple[bool, str | None],
) -> None:
    fundamental = {
        "end_date": end_date,
        "ann_date": ann_date,
        "roe_dt": 10.0,
        "basic_eps": 1.0,
        "ocf_to_profit": 80.0,
        "bps": 8.0,
    }

    assert passes_quality_core_v2(fundamental, trade_date) == expected
