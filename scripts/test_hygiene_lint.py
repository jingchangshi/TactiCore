#!/usr/bin/env python3
"""测试逃逸审计：核心一致性用例不得被 skip 静默豁免。

策略：默认拒绝。任何 `pytest.skip(...)`、`pytest.mark.skip/skipif`、`self.skipTest(...)`
或 `pytest.xfail(...)` 都必须同时满足：

1. 所在文件出现在下方 `ALLOWED` 白名单里；
2. skip 调用带 `reason=`（或位置参数）文本，且包含该文件登记的豁免理由片段。

白名单只登记「本机确实没有真实数据（RQAlpha bundle / PIT 快照）」的用例；
冻结 release 字节、参数、证据哈希、parity 夹具等核心一致性断言一律不得 skip。

用法::

    uv run --frozen python scripts/test_hygiene_lint.py [--root PATH]
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

# file -> 允许的 reason 片段（大小写敏感，必须出现在 reason 文本里）。
ALLOWED: dict[str, tuple[str, ...]] = {
    "tests/test_ashare_arm_portability.py": ("RQAlpha bundle",),
    "tests/test_ashare_execution_audit.py": ("RQAlpha bundle",),
    "tests/test_ashare_candidate_registry.py": ("不存在",),
    "tests/test_ashare_control_cases.py": ("未由引擎提供",),
    "tests/test_v3_release_v321.py": ("PIT snapshot",),
}

SKIP_ATTRS = {"skip", "skipTest", "skipif", "xfail"}


def _static_text(node: ast.AST) -> str:
    """把 f-string / 常量渲染成可读文本；格式化占位符记为 <expr>。"""
    if isinstance(node, ast.Constant):
        return str(node.value)
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(str(value.value))
            else:
                parts.append("<expr>")
        return "".join(parts)
    return ""


def _reason_of(call: ast.Call) -> str:
    for keyword in call.keywords:
        if keyword.arg == "reason":
            text = _static_text(keyword.value)
            if text:
                return text
    for arg in reversed(call.args):
        text = _static_text(arg)
        if text:
            return text
    return ""


def _iter_skips(tree: ast.AST) -> list[tuple[int, str, str]]:
    """返回 (lineno, kind, reason)；每个 skip 调用恰好登记一次。"""
    found: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr not in SKIP_ATTRS:
            continue
        found.append((node.lineno, func.attr, _reason_of(node)))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()

    violations: list[str] = []
    registered = 0
    for path in sorted((root / "tests").rglob("test_*.py")):
        rel = path.relative_to(root).as_posix()
        allowed_reasons = ALLOWED.get(rel, ())
        for lineno, kind, reason in _iter_skips(ast.parse(path.read_text(encoding="utf-8"))):
            if not allowed_reasons:
                violations.append(f"{rel}:{lineno}: unregistered {kind} escape (reason={reason!r})")
                continue
            if not reason:
                violations.append(f"{rel}:{lineno}: {kind} without an explicit reason text")
                continue
            if not any(token in reason for token in allowed_reasons):
                violations.append(
                    f"{rel}:{lineno}: {kind} reason {reason!r} is not an approved environment "
                    f"guard {allowed_reasons}"
                )
                continue
            registered += 1

    for violation in violations:
        print(violation)
    print(f"test_hygiene_lint: approved_escapes={registered} violations={len(violations)}")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
