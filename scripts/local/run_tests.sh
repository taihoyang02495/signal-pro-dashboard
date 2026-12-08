#!/bin/bash
# run_tests.sh [file...] — CI substitute: every `python tests/...` line of
# .github/workflows/test.yml, each as its own process (as CI does; one pytest
# process gives false failures from state leaking between files).
REPO="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$REPO"
PY="${PYTHON:-$REPO/.venv-local/bin/python}"
if [ $# -gt 0 ]; then files=("$@"); else
  files=()  # macOS /bin/bash is 3.2: no mapfile
  while IFS= read -r f; do files+=("$f"); done < <(grep -oE 'python3? tests/[A-Za-z0-9_]+\.py' .github/workflows/test.yml | awk '{print $2}' | awk '!s[$0]++')
fi
pass=0; fail=0; failed=()
for f in "${files[@]}"; do
  if "$PY" "$f" >"/tmp/signalpro_test_$(basename "$f").log" 2>&1; then pass=$((pass+1)); echo "PASS $f"
  else fail=$((fail+1)); failed+=("$f"); echo "FAIL $f (log /tmp/signalpro_test_$(basename "$f").log)"; fi
done
echo "passed $pass, failed $fail ${failed[*]:-}"
[ "$fail" -eq 0 ]
