#!/usr/bin/env python3
"""`tacticore` 依赖方向与环检测（严格下三角）。

两条硬约束：

1. **禁止反向边**：`tacticore/**` 不得 import `research`（也不能 import 其他仓）。
   策略语义必须留在包内；研究批次只能单向依赖包。
2. **包内无环**：`tacticore` 子模块之间的 import 图必须是 DAG。出现环即报 SCC。

只做静态解析（AST），不执行被测代码，因此不需要数据或可选依赖。

用法::

    uv run --frozen python scripts/py_dsm_lint.py [--root PATH]
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

PACKAGE = "tacticore"
FORBIDDEN_PREFIXES = ("research", "FinanceMCP", "AShareInvestor")


def _module_name(root: Path, path: Path) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # 相对导入，按当前包解析
                continue
            if node.module:
                modules.add(node.module)
    return modules


def _internal_edges(root: Path) -> tuple[dict[str, set[str]], list[str]]:
    package_dir = root / PACKAGE
    files = sorted(package_dir.rglob("*.py"))
    names = {_module_name(root, path): path for path in files}
    edges: dict[str, set[str]] = {name: set() for name in names}
    violations: list[str] = []

    for name, path in names.items():
        for imported in _imported_modules(path):
            top = imported.split(".", 1)[0]
            if top in FORBIDDEN_PREFIXES or imported.startswith(FORBIDDEN_PREFIXES):
                violations.append(f"{path.relative_to(root)}: forbidden import {imported!r}")
                continue
            if not imported.startswith(PACKAGE):
                continue
            # 归一到包内最长的已知模块前缀（支持 `from tacticore.v34 import constants`）
            candidates = [mod for mod in names if imported == mod or imported.startswith(mod + ".")]
            target = max(candidates, key=len) if candidates else imported
            if target != name and target in names:
                edges[name].add(target)
    return edges, violations


def _find_cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan SCC；返回规模 >1 的强连通分量（即真实循环依赖）。"""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: dict[str, bool] = {}
    stack: list[str] = []
    sccs: list[list[str]] = []
    counter = 0

    def strongconnect(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack[node] = True
        for neighbour in sorted(edges.get(node, ())):
            if neighbour not in index:
                strongconnect(neighbour)
                low[node] = min(low[node], low[neighbour])
            elif on_stack.get(neighbour):
                low[node] = min(low[node], index[neighbour])
        if low[node] == index[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack[member] = False
                component.append(member)
                if member == node:
                    break
            if len(component) > 1:
                sccs.append(sorted(component))

    for node in sorted(edges):
        if node not in index:
            strongconnect(node)
    return sccs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()

    edges, violations = _internal_edges(root)
    cycles = _find_cycles(edges)
    for cycle in cycles:
        violations.append("import cycle: " + " -> ".join([*cycle, cycle[0]]))

    edge_count = sum(len(targets) for targets in edges.values())
    for violation in violations:
        print(violation)
    print(
        f"py_dsm_lint: modules={len(edges)} internal_edges={edge_count} "
        f"forbidden_imports={sum(1 for v in violations if 'forbidden' in v)} "
        f"cycles={len(cycles)}"
    )
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
