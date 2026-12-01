"""交易日历、上海收盘、下一执行边界与受信 runner 时钟。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone

import pandas as pd

SHANGHAI_TIMEZONE = "Asia/Shanghai"


SIGNAL_CLOSE_HOUR = 15


def require_timezone_aware_instant(value: object, *, label: str) -> pd.Timestamp:
    try:
        instant = pd.Timestamp(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as error:
        raise ValueError(f"{label} 不可解析为时间戳: {value!r}") from error
    if pd.isna(instant) or instant.tzinfo is None:
        raise ValueError(f"{label} 必须带时区，不得使用 naive timestamp")
    return instant


def normalize_signal_date(signal_date: object) -> pd.Timestamp:
    day = pd.Timestamp(signal_date)  # type: ignore[arg-type]
    if day.tzinfo is not None:
        day = day.tz_convert(SHANGHAI_TIMEZONE).tz_localize(None)
    return day.normalize()


def signal_close_instant(signal_date: object) -> pd.Timestamp:
    """该候选 universe（SSE/SZSE ETF）的 signal_close = signal_date 15:00 Asia/Shanghai。"""
    return normalize_signal_date(signal_date).tz_localize(SHANGHAI_TIMEZONE) + pd.Timedelta(
        hours=SIGNAL_CLOSE_HOUR
    )


def next_canonical_execution_boundary(calendar: pd.DataFrame, signal_date: object) -> pd.Timestamp:
    """只用 decision 时点已合法的交易所日历推导下一个 canonical 交易日起点。

    日历若已覆盖 signal_date 之后已公布的交易日，则取最近的开放日；否则以
    signal_date 次日的 00:00（Asia/Shanghai）为更严格的上界。
    """
    day = normalize_signal_date(signal_date)
    later = calendar.loc[calendar.index > day]  # type: ignore[index]
    open_dates = later.index[later.any(axis=1)]
    if len(open_dates):
        boundary_day = pd.Timestamp(open_dates.min()).normalize()
    else:
        boundary_day = day + pd.Timedelta(days=1)
    return boundary_day.tz_localize(SHANGHAI_TIMEZONE)


def verify_signal_day_seal(
    *,
    signal_date: object,
    download_timestamp: object,
    decision_seal_time: object,
    calendar: pd.DataFrame,
) -> pd.Timestamp:
    """强制 signal_close <= download_timestamp <= decision_seal_time < next boundary。"""
    day = normalize_signal_date(signal_date)
    close = signal_close_instant(day)
    download = require_timezone_aware_instant(
        download_timestamp, label="provenance download_timestamp"
    )
    seal = require_timezone_aware_instant(decision_seal_time, label="decision_seal_time")
    if download < close:
        raise ValueError(
            "provenance download_timestamp 不得早于 signal_close：收盘前下载不能支撑月末决策"
        )
    if seal < close:
        raise ValueError("decision_seal_time 不得早于 signal_close")
    if seal < download:
        raise ValueError(
            "decision_seal_time 不得早于 provenance download_timestamp：证据不能在决策之后下载"
        )
    if seal.tz_convert(SHANGHAI_TIMEZONE).date() != day.date():
        raise ValueError(
            "decision_seal_time 的上海本地日历日必须等于 signal_date：拒绝晚到的回填决策"
        )
    boundary = next_canonical_execution_boundary(calendar, day)
    if seal >= boundary:
        raise ValueError(
            "decision_seal_time 不早于 next_canonical_execution_boundary：execution 结果已可观察"
        )
    return seal


def runner_utc_now() -> pd.Timestamp:
    """生产 artifact 生成时钟的唯一来源。

    生产调用方**不能**提供 `artifact_generated_at` 或 `execution_timestamp`；测试只能通过替换
    本函数（显式的 test-only seam）复现历史或未来 fixture 时点。生产 API 不含任何时间或目标
    位置的注入参数。
    """
    return pd.Timestamp(datetime.now(timezone.utc))


def trusted_generation_instant() -> pd.Timestamp:
    """读取生产 runner 时钟；naive / 不可解析的时钟返回一律拒绝。"""
    instant = require_timezone_aware_instant(runner_utc_now(), label="runner artifact clock")
    return instant.tz_convert("UTC")


def trusted_shanghai_now() -> pd.Timestamp:
    """新 decision 追加的可信时钟：复用 runner 时钟 seam，测试可注入。"""
    instant = require_timezone_aware_instant(runner_utc_now(), label="trusted decision clock")
    return instant.tz_convert(SHANGHAI_TIMEZONE)


def verify_new_decision_is_current(record: Mapping[str, str], *, signal_date: object) -> None:
    """新 decision 不能只信记录自报的时间：必须在其 signal_date 的真实上海日历日追加。"""
    signal = normalize_signal_date(signal_date)
    now = trusted_shanghai_now()
    if now.date() != signal.date():
        raise ValueError(
            "新 decision 只能在其 signal_date 的真实上海日历日追加：拒绝回填或提前写入的 decision"
        )
    seal = require_timezone_aware_instant(
        record["record_generated_at"], label="record_generated_at"
    )
    if seal > now:
        raise ValueError("record_generated_at 晚于可信上海时钟：拒绝未来时间")


def execution_observation_instant(execution_date: object) -> pd.Timestamp:
    """daily-bar 语义：execution 观测在 execution_date 收盘（15:00 Asia/Shanghai）才存在。"""
    return signal_close_instant(execution_date)
