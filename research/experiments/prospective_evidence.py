#!/usr/bin/env python3
"""S2_R1 / S4C_R1 前瞻证据共享原语的**兼容门面**。

实现已按架构拆分到 `tacticore/evidence/`：

- `fields.py`：文件身份、hex/JSON/数值字段解析；
- `seal.py`：交易日历、上海收盘、下一执行边界与受信 runner 时钟；
- `vintage.py`：冻结 universe、provenance、历史重叠与 vintage 文件身份；
- `rqalpha_artifact.py`：native 分析器、执行事实与权威 artifact 读写；
- `observations.py`：append-only observation schema、路径识别与唯一追加点。

本模块保留旧函数签名、常量与直接调用路径，供冻结的候选 runner 继续导入；
候选专属的 manifest / activation / 月末 / builder 校验由
`research.experiments.prospective_candidates` 装配，并按 candidate_id 注册到
`tacticore.evidence.observations` 的 verifier Protocol。`tacticore` 不反向依赖
`research`。
"""

from __future__ import annotations

from typing import Any

# 研究侧候选 verifier 装配：导入即按 candidate_id 注册 S2_R1 / S4C_R1。
from research.experiments.prospective_candidates import (
    S2_DECISION_DERIVED_FIELDS,
    S2_EXECUTION_DECISION_FIELDS,
    S4C_DECISION_DERIVED_FIELDS,
    S4C_EXECUTION_DECISION_FIELDS,
    S2OfficialObservationVerifier,
    S4COfficialObservationVerifier,
    validate_s2_signal_targets,
)
from tacticore.evidence import fields as _fields
from tacticore.evidence import observations as _observations
from tacticore.evidence import rqalpha_artifact as _rqalpha_artifact
from tacticore.evidence import seal as _seal
from tacticore.evidence import vintage as _vintage
from tacticore.evidence.fields import (
    HASH_HEX_LENGTH,
    parse_finite_float,
    parse_iso_date,
    parse_json_list,
    parse_json_object,
    parse_weight_vector,
    sha256_file,
    sha256_frozen_repository_text,
    verify_hex_digest,
)
from tacticore.evidence.observations import (
    CANONICAL_OBSERVATION_LAYOUTS,
    OfficialObservationVerifier,
    append_event_row,
    official_verifier,
    read_event_rows,
    register_official_verifier,
    verify_no_duplicate_event,
)
from tacticore.evidence.rqalpha_artifact import (
    CANDIDATE_MANIFEST_FILENAME,
    CANONICAL_ARTIFACT_ROOT,
    EXECUTION_ARTIFACT_SUBDIRECTORY,
    NATIVE_FIELDS,
    NATIVE_ORDER_EVENT_COLUMNS,
    NATIVE_ORDER_EVENT_FIELDS,
    PORTFOLIO_FIELDS,
    RQALPHA_ARTIFACT_FIELDS,
    RQALPHA_ARTIFACT_SCHEMA,
    RQALPHA_EVIDENCE_FIELDS,
    RQALPHA_EVIDENCE_FRAMEWORK,
    RQALPHA_EXECUTED_STATUS,
    NativeExecutionFacts,
    RqalphaExecutionArtifact,
    build_rqalpha_evidence_identity,
    build_rqalpha_execution_artifact_from_analyser,
    build_rqalpha_execution_artifact_payload,
    canonical_execution_artifact_relative_path,
    derive_execution_observation_date,
    derive_native_execution_facts,
    extract_native_execution_block,
    freeze_prospective_execution_artifact,
    parse_rqalpha_execution_artifact,
    require_replayed_observation,
    verify_rqalpha_artifact_payload,
    verify_rqalpha_evidence_identity,
    write_rqalpha_execution_artifact,
)
from tacticore.evidence.seal import (
    SHANGHAI_TIMEZONE,
    SIGNAL_CLOSE_HOUR,
    execution_observation_instant,
    next_canonical_execution_boundary,
    normalize_signal_date,
    require_timezone_aware_instant,
    runner_utc_now,
    signal_close_instant,
    trusted_generation_instant,
    trusted_shanghai_now,
    verify_new_decision_is_current,
    verify_signal_day_seal,
)
from tacticore.evidence.vintage import (
    CALENDAR_VINTAGE_FILE,
    CANONICAL_PROVENANCE_RELATIVE_PATH,
    PRICE_ENDPOINTS,
    PRICE_VINTAGE_FILE,
    PROVENANCE_VINTAGE_FILE,
    REQUIRED_VINTAGE_FILES,
    UNIVERSE_FIELDS,
    UNIVERSE_RELATIVE_PATH,
    FrozenUniverse,
    ProspectiveVintage,
    VintageProvenance,
    compute_vintage_hash,
    load_calendar,
    load_frozen_universe,
    load_prospective_vintage,
    load_provenance,
    resolve_canonical_vintage_dir,
    validate_vintage_provenance,
    verify_canonical_vintage_location,
    verify_frozen_universe_identity,
    verify_overlap_identical,
)

# R1 候选 vintage 的历史数据契约字面值（只用于校验既有冻结 provenance，不是运行时依赖）。
# 该下载器已随 2026-11-25 所有者指令退役；R1 不再能产生新 vintage，按"数据源退役"处理。
LEGACY_R1_DATA_SOURCE = "Tushare Pro"
LEGACY_R1_ADJUSTMENT_TYPE = "后复权（原始收盘价 × fund_adj 复权因子，将因子变化视为分红再投资）"
#: 已退役数据源客户端包：候选 manifest 中记录其历史版本，但运行环境不再安装。
RETIRED_DATA_SOURCE_PACKAGES = frozenset({"tushare"})

_LEGACY_MODULES = (_fields, _seal, _vintage, _rqalpha_artifact, _observations)


def __getattr__(name: str) -> Any:
    """旧私有符号（如 `_require_mapping`）的只读兼容查找；不参与 patch seam。"""
    for module in _LEGACY_MODULES:
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "CALENDAR_VINTAGE_FILE",
    "CANDIDATE_MANIFEST_FILENAME",
    "CANONICAL_ARTIFACT_ROOT",
    "CANONICAL_OBSERVATION_LAYOUTS",
    "CANONICAL_PROVENANCE_RELATIVE_PATH",
    "EXECUTION_ARTIFACT_SUBDIRECTORY",
    "FrozenUniverse",
    "HASH_HEX_LENGTH",
    "LEGACY_R1_ADJUSTMENT_TYPE",
    "LEGACY_R1_DATA_SOURCE",
    "NATIVE_FIELDS",
    "NATIVE_ORDER_EVENT_COLUMNS",
    "NATIVE_ORDER_EVENT_FIELDS",
    "NativeExecutionFacts",
    "OfficialObservationVerifier",
    "PORTFOLIO_FIELDS",
    "PRICE_ENDPOINTS",
    "PRICE_VINTAGE_FILE",
    "PROVENANCE_VINTAGE_FILE",
    "ProspectiveVintage",
    "REQUIRED_VINTAGE_FILES",
    "RETIRED_DATA_SOURCE_PACKAGES",
    "RQALPHA_ARTIFACT_FIELDS",
    "RQALPHA_ARTIFACT_SCHEMA",
    "RQALPHA_EVIDENCE_FIELDS",
    "RQALPHA_EVIDENCE_FRAMEWORK",
    "RQALPHA_EXECUTED_STATUS",
    "RqalphaExecutionArtifact",
    "S2_DECISION_DERIVED_FIELDS",
    "S2_EXECUTION_DECISION_FIELDS",
    "S2OfficialObservationVerifier",
    "S4C_DECISION_DERIVED_FIELDS",
    "S4C_EXECUTION_DECISION_FIELDS",
    "S4COfficialObservationVerifier",
    "SHANGHAI_TIMEZONE",
    "SIGNAL_CLOSE_HOUR",
    "UNIVERSE_FIELDS",
    "UNIVERSE_RELATIVE_PATH",
    "VintageProvenance",
    "append_event_row",
    "build_rqalpha_evidence_identity",
    "build_rqalpha_execution_artifact_from_analyser",
    "build_rqalpha_execution_artifact_payload",
    "canonical_execution_artifact_relative_path",
    "compute_vintage_hash",
    "derive_execution_observation_date",
    "derive_native_execution_facts",
    "execution_observation_instant",
    "extract_native_execution_block",
    "freeze_prospective_execution_artifact",
    "load_calendar",
    "load_frozen_universe",
    "load_prospective_vintage",
    "load_provenance",
    "next_canonical_execution_boundary",
    "normalize_signal_date",
    "official_verifier",
    "parse_finite_float",
    "parse_iso_date",
    "parse_json_list",
    "parse_json_object",
    "parse_rqalpha_execution_artifact",
    "parse_weight_vector",
    "read_event_rows",
    "register_official_verifier",
    "require_replayed_observation",
    "require_timezone_aware_instant",
    "resolve_canonical_vintage_dir",
    "runner_utc_now",
    "sha256_file",
    "sha256_frozen_repository_text",
    "signal_close_instant",
    "trusted_generation_instant",
    "trusted_shanghai_now",
    "validate_s2_signal_targets",
    "validate_vintage_provenance",
    "verify_canonical_vintage_location",
    "verify_frozen_universe_identity",
    "verify_hex_digest",
    "verify_new_decision_is_current",
    "verify_no_duplicate_event",
    "verify_overlap_identical",
    "verify_rqalpha_artifact_payload",
    "verify_rqalpha_evidence_identity",
    "verify_signal_day_seal",
    "write_rqalpha_execution_artifact",
]
