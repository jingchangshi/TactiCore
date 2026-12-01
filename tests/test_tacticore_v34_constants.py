"""`tacticore` 内聚常量与冻结研究模块的一致性测试（防两处漂移）。

`tacticore.v34.constants` 把原先反向导入的三样东西搬进包内：低票息债券链、债券全集与
`ts/rq` 代码转换。这里断言它们与仍然存在的研究模块公开值逐位相同——研究模块是冻结的
历史实现，包内副本是运行时依赖，两者一旦分叉就说明有人只改了一边。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tacticore.v34.constants import (
    BOND_SET_TS,
    LOW_TICKET_BONDS,
    load_super_etf_codes,
    rq_to_ts,
    ts_to_rq,
    whitelist_path,
)

TACTICORE_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_TS_CODES = ("510300.SH", "159915.SZ", "511010.SH", "518880.SH")


def test_low_ticket_bonds_match_frozen_research_module() -> None:
    from research.batches.exp_v3_06_defensive_rotation.run import (
        LOW_TICKET_BONDS as research_low_ticket,
    )

    assert isinstance(research_low_ticket, tuple)
    assert LOW_TICKET_BONDS == research_low_ticket


def test_bond_set_matches_frozen_research_module() -> None:
    from research.batches.exp_v3_11_v330_integration.run import BOND_SET_TS as research_bond_set

    assert BOND_SET_TS == research_bond_set


@pytest.mark.parametrize("ts_code", SAMPLE_TS_CODES)
def test_code_conversion_matches_research_v3_data(ts_code: str) -> None:
    from research.ashare.v3_data import rq_to_ts as research_rq_to_ts
    from research.ashare.v3_data import ts_to_rq as research_ts_to_rq

    assert ts_to_rq(ts_code) == research_ts_to_rq(ts_code)
    assert rq_to_ts(ts_to_rq(ts_code)) == research_rq_to_ts(research_ts_to_rq(ts_code))


def test_code_conversion_rejects_unknown_exchange() -> None:
    with pytest.raises(ValueError, match="不支持的交易所后缀"):
        ts_to_rq("510300.HK")
    with pytest.raises(ValueError, match="不支持的 RQAlpha 后缀"):
        rq_to_ts("510300.SH")


def test_whitelist_resource_is_packaged_and_matches_research_default() -> None:
    from research.ashare.v3_data import FEE_PROFILE_DIR, WHITELIST_PATH

    packaged = whitelist_path()
    assert packaged.is_file()
    assert packaged == FEE_PROFILE_DIR / "super_etf_whitelist_20261115.json"
    assert WHITELIST_PATH == packaged
    codes = load_super_etf_codes()
    assert isinstance(codes, frozenset)
    assert len(codes) == 33
    # 159549.SZ / 159207.SZ 是 CORE_40 低波核心；两者必须始终在白名单内。
    assert {"159549.SZ", "159207.SZ"} <= codes
