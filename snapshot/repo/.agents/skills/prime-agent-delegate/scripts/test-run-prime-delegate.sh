#!/usr/bin/env bash
# Minimal behavior checks for run-prime-delegate.sh. Uses /bin/true and /bin/false
# as fake Prime binaries; it never starts Prime Agent or touches a real workspace.

set -Eeuo pipefail

test_root=$(mktemp -d /tmp/prime-agent-delegate-test.XXXXXX)
[[ -n $test_root && -d $test_root && $test_root == /tmp/prime-agent-delegate-test.* ]] || {
  printf '無法建立安全的測試目錄\n' >&2
  exit 1
}
cleanup() {
  [[ -n $test_root && -d $test_root && $test_root == /tmp/prime-agent-delegate-test.* ]] || return 1
  rm -rf -- "$test_root"
}
trap cleanup EXIT

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
runner="$script_dir/run-prime-delegate.sh"
candidate="$test_root/candidate"
contract="$test_root/contract.md"
success_output="$test_root/success"
failure_output="$test_root/failure"
mkdir -p "$candidate"
printf 'Objective: exercise wrapper behavior only.\n' >"$contract"

common_args=(
  --cwd "$candidate"
  --contract "$contract"
  --provider test-provider
  --model test-model
  --thinking xhigh
)

bash "$runner" "${common_args[@]}" --output-dir "$success_output" --prime-bin /bin/true >/dev/null
[[ ! -e $success_output ]] || {
  printf 'preview 不應建立輸出目錄\n' >&2
  exit 1
}

bash "$runner" --apply "${common_args[@]}" --output-dir "$success_output" --prime-bin /bin/true >/dev/null
[[ -f $success_output/run.complete && $(<"$success_output/exit-code") == 0 ]] || {
  printf '成功路徑沒有留下完整紀錄\n' >&2
  exit 1
}

bash "$runner" --apply "${common_args[@]}" --output-dir "$success_output" --prime-bin /bin/true >/dev/null

printf 'Objective: changed contract must stop.\n' >"$contract"
if bash "$runner" --apply "${common_args[@]}" --output-dir "$success_output" --prime-bin /bin/true >/dev/null 2>&1; then
  printf '不同契約不應覆寫既有紀錄\n' >&2
  exit 1
fi

if bash "$runner" --apply "${common_args[@]}" --output-dir "$failure_output" --prime-bin /bin/false >/dev/null 2>&1; then
  printf 'Prime failure 應向 caller 傳回 non-zero\n' >&2
  exit 1
fi
[[ -f $failure_output/run.complete && $(<"$failure_output/exit-code") == 1 ]] || {
  printf '失敗路徑沒有保留 exit code 與完整紀錄\n' >&2
  exit 1
}

printf 'run-prime-delegate.sh self-test: pass\n'
