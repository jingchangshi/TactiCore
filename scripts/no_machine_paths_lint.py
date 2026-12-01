#!/usr/bin/env python3
"""禁止把本机绝对路径写进仓库（CI 可移植性红线）。

规则：tracked 的 `*.py/*.md/*.toml/*.yml/*.yaml/*.json/*.sh` 不得出现
`/home/`、`/Users/`、`/mnt/` 字面量或 `ASHARE_INVESTOR_ROOT` 标识符。
数据根必须由环境变量或 `Path.home()` 解析。

豁免只有两类，且都基于「这些字节不可修改」这一客观事实：

1. **密码学封存字节**：当前磁盘 SHA-256 已被已签发 `StrategyRelease` 的
   `evidence[]` / `implementation_sha256`、或 `research/shadow/*/candidate_manifest.json`
   的 `files` 固定。改一个字符就破坏已签发契约，lint 无从要求修改。
2. **历史审计记录**：`research/ashare/releases/*.json`（签名原文）、
   `docs/policy_amendments/*`（签名修订稿与其哈希清单）、`research/results/`、
   `data/transfer_v1/`、`research/shadow/`（封存的研究产物/身份说明），以及
   `research/batches/**` 下的 `PROTOCOL*.md` / `RUNBOOK.md` / `COMMIT_RECORD.md`
   （记录实验当时真实执行的命令，事后改写等于伪造实验记录）。

用法::

    uv run --frozen python scripts/no_machine_paths_lint.py [--root PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

SUFFIXES = {".py", ".md", ".toml", ".yml", ".yaml", ".json", ".sh"}
PATTERNS = ("/home/", "/Users/", "/mnt/", "ASHARE_INVESTOR_ROOT")
# lint 自身必须书写这些模式串，故自排除。
SELF_PATH = "scripts/no_machine_paths_lint.py"
# 洁净守卫本身要注入这个变量名 + 不存在的路径；这一种用法是要求在，不是路径泄漏。
GUARD_TOKENS = (
    "ASHARE_INVESTOR_ROOT=/nonexistent-hermetic-guard",
    "ASHARE_INVESTOR_ROOT: /nonexistent-ci-guard",
)

# 历史审计记录目录/文件名（不可改写的记录，不是运行代码）。
AUDIT_DIR_PREFIXES = (
    "research/results/",
    "data/transfer_v1/",
    "research/shadow/",
    "docs/policy_amendments/",
    "research/ashare/releases/",
)
AUDIT_FILE_NAMES = {"PROTOCOL_V1.md", "PROTOCOL_V2.md", "RUNBOOK.md", "COMMIT_RECORD.md"}


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True
    )
    return result.stdout


def _tracked_files(root: Path) -> list[str]:
    return [line for line in _git(root, "ls-files").splitlines() if line]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pinned_hashes(root: Path) -> set[str]:
    """已签发 release evidence 与 shadow manifest 固定过的所有字节哈希。"""
    pinned: set[str] = set()
    release_dir = root / "research/ashare/releases"
    for release_path in release_dir.glob("v3_offensive_policy_release_v3.*.json"):
        payload = json.loads(release_path.read_text(encoding="utf-8"))
        pinned.add(str(payload["strategy"]["implementation_sha256"]))
        pinned.update(str(entry["sha256"]) for entry in payload.get("evidence", []))
    for manifest in (root / "research/shadow").rglob("candidate_manifest.json"):
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        for key in ("files", "file_hashes", "frozen_identity_artifacts"):
            for meta in (payload.get(key) or {}).values():
                value = meta.get("sha256") if isinstance(meta, dict) else meta
                if isinstance(value, str):
                    pinned.add(value)
    return pinned


def _is_audit_record(rel: str) -> bool:
    if rel.startswith(AUDIT_DIR_PREFIXES):
        return True
    return Path(rel).name in AUDIT_FILE_NAMES and rel.startswith("research/batches/")


def _violations(text: str) -> Iterable[tuple[int, str]]:
    for lineno, line in enumerate(text.splitlines(), start=1):
        for token in GUARD_TOKENS:
            line = line.replace(token, "")
        for pattern in PATTERNS:
            if pattern in line:
                yield lineno, pattern


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()

    pinned = _pinned_hashes(root)
    checked = 0
    exempt = 0
    failures: list[str] = []
    for rel in _tracked_files(root):
        path = root / rel
        if not path.is_file() or path.suffix.lower() not in SUFFIXES:
            continue
        if rel == SELF_PATH or _sha256(path) in pinned or _is_audit_record(rel):
            exempt += 1
            continue
        checked += 1
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, pattern in _violations(text):
            failures.append(f"{rel}:{lineno}: machine-specific path marker {pattern!r}")

    for failure in failures:
        print(failure)
    print(
        f"no_machine_paths_lint: checked={checked} exempt_sealed={exempt} "
        f"violations={len(failures)}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
