#!/usr/bin/env bash
# Run every unit test suite. Each service is tested from its own folder,
# the same way it runs (flat imports). No database, Kafka, MinIO or GPU needed.
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-$(pwd)/.venv/bin/python}"

failed=()
for suite in services/api_gateway services/user_service \
             services/challan_service services/inference_service ml; do
  echo "=== $suite"
  (cd "$suite" && "$PYTHON" -m pytest -q) || failed+=("$suite")
done

if [ ${#failed[@]} -gt 0 ]; then
  echo "FAILED: ${failed[*]}"
  exit 1
fi
echo "All test suites passed."
