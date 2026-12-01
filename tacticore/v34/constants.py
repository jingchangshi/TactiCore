"""v3.4.x 参考引擎的仓内常量与纯函数（不依赖 ``research/``）。

本模块把此前从研究批次模块反向导入的内容内聚到 ``tacticore``：

- ``LOW_TICKET_BONDS`` 原属 ``research.batches.exp_v3_06_defensive_rotation.run``；
- ``BOND_SET_TS`` 原属 ``research.batches.exp_v3_11_v330_integration.run``；
- ``rq_to_ts`` / ``ts_to_rq`` 原属 ``research.ashare.v3_data``。

字节级事实保持不变，改由测试直接对拍原模块的公开常量，防止两处漂移。
"""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from typing import Final

#: 低票息债券 ETF 链（159649.SZ -> 511260.SH -> 511010.SH），与 EXP-V3-06 同序。
LOW_TICKET_BONDS: Final[tuple[str, ...]] = ("159649.SZ", "511260.SH", "511010.SH")

#: 债券/货币基金 ETF 全集，含备选 511360.SH 与 511880.SH。
BOND_SET_TS: Final[frozenset[str]] = frozenset(
    {"159649.SZ", "511260.SH", "511010.SH", "511360.SH", "511880.SH"}
)

#: 随包分发的超级 ETF 白名单（字节由已签发 release evidence 固定）。
SUPER_ETF_WHITELIST_RESOURCE: Final[str] = "fee_profiles/super_etf_whitelist_20261115.json"


def whitelist_path() -> Path:
    """返回包内白名单的真实路径（源码树与 wheel 安装后均可用）。"""
    return Path(str(files("tacticore.resources").joinpath(SUPER_ETF_WHITELIST_RESOURCE)))


def load_super_etf_codes(path: Path | None = None) -> frozenset[str]:
    """读取超级 ETF 白名单的 ``ts_code`` 集合。"""
    raw = json.loads((path or whitelist_path()).read_text(encoding="utf-8"))
    return frozenset(str(entry["ts_code"]) for entry in raw["entries"])


def ts_to_rq(ts_code: str) -> str:
    """把 Tushare ``xxxxxx.SH/.SZ`` 转为 RQAlpha ``xxxxxx.XSHG/.XSHE``。"""
    code, ex = ts_code.split(".")
    if ex == "SH":
        return f"{code}.XSHG"
    if ex == "SZ":
        return f"{code}.XSHE"
    raise ValueError(f"不支持的交易所后缀: {ts_code}")


def rq_to_ts(order_book_id: str) -> str:
    """把 RQAlpha ``xxxxxx.XSHG/.XSHE`` 转为 Tushare ``xxxxxx.SH/.SZ``。"""
    code, ex = order_book_id.split(".")
    if ex == "XSHG":
        return f"{code}.SH"
    if ex == "XSHE":
        return f"{code}.SZ"
    raise ValueError(f"不支持的 RQAlpha 后缀: {order_book_id}")
