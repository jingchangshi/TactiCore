"""台账基础错误类型：拒绝、冲突与损坏。"""


class LedgerError(Exception):
    """台账的基础错误类型。"""


class LedgerRefusal(LedgerError):
    """输入或状态不满足协议：拒绝写入，既有 evidence bytes 不变。"""


class LedgerConflict(LedgerRefusal):
    """同一自然键出现不同内容：append-only 协议拒绝覆盖。"""


class LedgerCorruption(LedgerError):
    """既有台账哈希链、schema 或 batch 完整性不成立。"""
