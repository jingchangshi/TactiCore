"""随包分发的治理资产（费率档、超级 ETF 白名单等）。

本包只承载由已签发 `StrategyRelease` 证据链固定字节的 JSON 资源；通过
`importlib.resources.files("tacticore.resources")` 解析，确保安装后的 wheel
与仓库检出读取同一份字节。字节禁止就地修改——契约由
`tests/test_frozen_release_evidence_hashes.py` 强制校验。
"""
