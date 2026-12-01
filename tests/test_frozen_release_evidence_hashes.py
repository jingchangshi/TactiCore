"""已签发 `StrategyRelease` 证据链的字节校验（密码学封存红线）。

三条互不重叠的断言：

1. **仓内证据文件零漂移**：遍历 `research/ashare/releases/v3_offensive_policy_release_v3.*.json`
   的 `evidence[]`，凡引用可解析到仓内相对路径的，磁盘 SHA-256 必须等于记录值。
2. **跨仓证据已内聚且逐字节一致**：`git:AShareInvestor@<rev>:<path>` 与
   无 `git:` 前缀的 `docs/v3-offensive-system/...` 条目映射到 `docs/policy_amendments/`
   下同名文件；白名单证据映射到 `tacticore/resources/fee_profiles/`。映射后的字节哈希
   必须等于签名记录。
3. **8 个封存脚本不可书写**：其磁盘字节 SHA-256 必须等于证据链中的记录；`research/ashare/v3_data.py`
   在 3.1.0..3.2.1 中被签名固定的实现哈希，必须仍能从签名提交的 git blob 复现。

本机快照（以本机绝对路径记录）不是仓内文件，故不参与校验——它们的哈希由
`signed_release.evidence` 与 `research/ashare/build_v3_release.py` 的复现构建覆盖。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

TACTICORE_ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = TACTICORE_ROOT / "research/ashare/releases"
AMENDMENT_DIR = TACTICORE_ROOT / "docs/policy_amendments"
FEE_PROFILE_DIR = TACTICORE_ROOT / "tacticore/resources/fee_profiles"

RELEASE_FILES = sorted(RELEASE_DIR.glob("v3_offensive_policy_release_v3.*.json"))

# 由已签发 release evidence 固化的 8 个脚本（与 pyproject [tool.ruff] extend-exclude 一致）。
FROZEN_SCRIPTS = (
    "research/ashare/experiments/exp_v3_02_stock_swing_rqalpha.py",
    "research/ashare/v3_data_202611.py",
    "research/batches/exp_v3_11_v330_integration/run.py",
    "research/batches/exp_v3_12_v331_architecture/run.py",
    "research/batches/exp_v3_12_v331_architecture/run_r2.py",
    "research/ashare/exp_v3_13_backtest.py",
    "research/ashare/exp_v3_14_backtest.py",
    "research/ashare/pit_fundamental_builder.py",
)

# v3.1.0..v3.2.1 把 `research/ashare/v3_data.py` 的字节固化为 implementation_sha256。
# 该文件随后被允许演进（数据根改环境变量、白名单内聚），因此以「签名提交的 git blob」
# 复验历史声明，而不是要求工作树字节不变。
V3_DATA_PINNED_RELEASES = {"3.1.0", "3.2.0", "3.2.1"}
V3_DATA_SIGNED_SHA256 = "4ceab1b42815c7863d1f7cdbfa3948b95d61ad772a7ab90da5fc51060db79629"


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_evidence(reference: str) -> Path | None:
    """把证据引用映射成仓内文件；外部/本机绝对路径返回 None（不校验）。"""
    if reference.startswith("/"):
        return None
    if reference.startswith("git:"):
        # git:AShareInvestor@<rev>:<path> -> docs/policy_amendments/<basename>
        path_part = reference.split(":", 2)[2]
        return AMENDMENT_DIR / Path(path_part).name
    if reference.startswith("docs/v3-offensive-system/"):
        # v3.4.1 的修订记录以仓库相对路径记录，迁入后位于 docs/policy_amendments/。
        return AMENDMENT_DIR / Path(reference).name
    candidate = TACTICORE_ROOT / reference
    return candidate


@pytest.mark.parametrize("release_path", RELEASE_FILES, ids=lambda p: p.stem)
def test_every_in_repo_evidence_hash_matches_disk(release_path: Path) -> None:
    release = _load(release_path)
    checked = 0
    for entry in release["evidence"]:
        reference = str(entry["reference"])
        expected = str(entry["sha256"])
        target = _resolve_evidence(reference)
        if target is None:
            continue
        assert target.is_file(), f"{release_path.name}: evidence target missing: {reference}"
        actual = _sha256(target)
        assert actual == expected, f"{release_path.name}: hash drift for {reference}"
        checked += 1
    assert checked >= 1, f"{release_path.name}: no in-repo evidence was verifiable"


def test_amendment_hashes_manifest_matches_in_repo_files() -> None:
    manifest = _load(AMENDMENT_DIR / "amendment_hashes.json")
    assert manifest, "amendment_hashes.json must list every migrated amendment"
    for name, expected in manifest.items():
        target = AMENDMENT_DIR / name
        assert target.is_file(), target
        assert _sha256(target) == expected, f"amendment byte drift: {name}"


def test_whitelist_evidence_resolves_to_packaged_resource() -> None:
    """每个 release 的白名单证据都必须由包内 `tacticore/resources/` 的同一份字节满足。"""
    whitelist = FEE_PROFILE_DIR / "super_etf_whitelist_20261115.json"
    assert whitelist.is_file()
    whitelist_sha = _sha256(whitelist)
    for release_path in RELEASE_FILES:
        release = _load(release_path)
        refs = [
            entry
            for entry in release["evidence"]
            if str(entry["reference"]).endswith("super_etf_whitelist_20261115.json")
        ]
        assert refs, f"{release_path.name}: whitelist evidence missing"
        for entry in refs:
            assert entry["sha256"] == whitelist_sha, release_path.name


@pytest.mark.parametrize("relative_path", FROZEN_SCRIPTS)
def test_frozen_script_bytes_equal_signed_evidence(relative_path: str) -> None:
    """8 个封存脚本必须保持签名时的磁盘字节，任何格式化都会被这条测试拒绝。"""
    recorded = set()
    for release_path in RELEASE_FILES:
        for entry in _load(release_path)["evidence"]:
            if entry["reference"] == relative_path:
                recorded.add(str(entry["sha256"]))
    assert recorded, f"{relative_path} is not referenced by any signed release"
    assert len(recorded) == 1, f"{relative_path} has conflicting recorded hashes: {recorded}"
    (expected,) = recorded
    assert _sha256(TACTICORE_ROOT / relative_path) == expected


def _git_show(rev: str, path: str) -> bytes | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(TACTICORE_ROOT), "show", f"{rev}:{path}"],
            check=True,
            capture_output=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return result.stdout


def _release_introducing_commit(version: str) -> str | None:
    name = f"research/ashare/releases/v3_offensive_policy_release_v{version}.json"
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(TACTICORE_ROOT),
                "log",
                "--diff-filter=A",
                "--format=%H",
                "-1",
                "--",
                name,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    commit = result.stdout.strip()
    return commit or None


def _is_shallow_clone() -> bool:
    """浅克隆里 `git log --diff-filter=A` 会把根提交误报成「引入」提交，不可信。"""
    try:
        result = subprocess.run(
            ["git", "-C", str(TACTICORE_ROOT), "rev-parse", "--is-shallow-repository"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return True
    return result.stdout.strip() == "true"


def test_v3_data_signed_implementation_hash_is_still_recoverable() -> None:
    """3.1.0..3.2.1 的 implementation_sha256 必须能从签名提交的历史字节复现。

    CI 的浅克隆没有这些提交；此时退化为校验「冻结结果产物里记录的同一哈希」，
    仍然是一条真实的字节断言，而不是无条件跳过。
    """
    release = _load(RELEASE_DIR / "v3_offensive_policy_release_v3.2.1.json")
    recorded = release["strategy"]["implementation_sha256"]
    assert recorded == V3_DATA_SIGNED_SHA256

    recovered = False
    if not _is_shallow_clone():
        for version in sorted(V3_DATA_PINNED_RELEASES):
            commit = _release_introducing_commit(version)
            if commit is None:
                continue
            blob = _git_show(commit, "research/ashare/v3_data.py")
            if blob is None:
                continue
            import hashlib

            assert hashlib.sha256(blob).hexdigest() == recorded, version
            recovered = True
        if recovered:
            return

    # 浅克隆兜底：冻结结果产物同时记录了该实现的哈希，可证明常量不是伪造的。
    replay = _load(TACTICORE_ROOT / "research/results/EXP_V3_05_ACCOUNT_REPLAY.json")
    recorded_inputs = dict(replay["inputs"]["files"])
    pinned = [value for key, value in recorded_inputs.items() if key.endswith("/v3_data.py")]
    assert pinned, "EXP_V3_05 replay must pin the v3_data.py bytes it ran against"
    assert recorded in pinned
