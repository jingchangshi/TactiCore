#!/usr/bin/env bash
# TactiCore gate：洁净环境下的静态检查 + 测试签核。
#
# 两种模式：
#   ./scripts/gate.sh --fast   静态检查 + 冻结证据/parity 核心子集（约 1 分钟）
#   ./scripts/gate.sh          全量：干净工作树 + 全量 pytest + 只读 candidate 校验
#
# 洁净性：所有子命令都经 `env -i` 启动，只带入 HOME/PATH/PYTHONNOUSERSITE，
# 并把跨仓根守卫指向不存在的目录，确保没有任何步骤偷偷读取本机 AShareInvestor
# 检出。`uv` 路径在 `env -i` 之前解析，因为清空 PATH 后 `command -v` 不再可用。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="--full"
case "${1:-}" in
  --fast) MODE="--fast" ;;
  --full | "") MODE="--full" ;;
  -h | --help)
    sed -n '2,12p' "${BASH_SOURCE[0]}"
    exit 0
    ;;
  *)
    echo "gate: unknown option: $1" >&2
    exit 2
    ;;
esac

UV="$(command -v uv || true)"
if [[ -z "$UV" ]]; then
  echo "gate: uv not found on PATH" >&2
  exit 2
fi

run_hermetic() {
  env -i \
    HOME="$HOME" \
    PATH="/usr/local/bin:/usr/bin:/bin" \
    PYTHONNOUSERSITE=1 \
    ASHARE_INVESTOR_ROOT=/nonexistent-hermetic-guard \
    "$UV" run --frozen "$@"
}

step() {
  echo "gate: $*"
}

cd "$ROOT"

if [[ "$MODE" == "--full" ]]; then
  dirty="$(git status --porcelain)"
  if [[ -n "$dirty" ]]; then
    echo "gate: --full requires a clean working tree; found:" >&2
    echo "$dirty" >&2
    exit 1
  fi
fi

step "no_machine_paths_lint"
run_hermetic python scripts/no_machine_paths_lint.py
step "py_dsm_lint"
run_hermetic python scripts/py_dsm_lint.py
step "test_hygiene_lint"
run_hermetic python scripts/test_hygiene_lint.py
step "ruff check"
run_hermetic ruff check .
step "ruff format --check"
run_hermetic ruff format --check .
step "mypy"
run_hermetic mypy

FAST_TESTS=(
  tests/test_frozen_release_evidence_hashes.py
  tests/test_tacticore_v34_constants.py
  tests/test_v3_release_v321.py
  tests/test_v3_release_v330.py
  tests/test_v3_release_v331.py
  tests/test_v3_release_v340.py
  tests/test_v3_release_v341.py
  tests/test_v331_parity_conformance.py
  tests/test_v340_parity_conformance.py
  tests/test_v341_parity_conformance.py
  tests/test_v341_fvo_and_m2_invariants.py
  tests/test_v3_phase2_validation.py
  tests/test_exp_v3_11.py
  tests/test_strategy_release.py
)

if [[ "$MODE" == "--fast" ]]; then
  step "pytest (core consistency subset)"
  run_hermetic pytest -q "${FAST_TESTS[@]}"
else
  step "pytest (full)"
  run_hermetic pytest -q
  step "S2 candidate verification (read-only)"
  run_hermetic python research/experiments/run_s2_r1_shadow.py --verify-candidate
  step "S4C candidate verification (read-only)"
  run_hermetic python research/experiments/verify_s4c_r1_candidate.py --verify-candidate
  step "S4C prospective shadow verification (read-only)"
  run_hermetic python research/experiments/run_s4c_r1_shadow.py \
    --verify-candidate --verify-activation
fi

echo "GATE_RECEIPT repo=TactiCore mode=${MODE} status=PASS"
