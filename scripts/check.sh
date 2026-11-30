#!/usr/bin/env bash
# Mechanical checks for enterprise-context-engineering.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

echo "== doc links =="
python3 scripts/check_doc_links.py

echo
echo "== ECE reusable JSON Schema contracts =="
uv run --no-project --with jsonschema --with referencing \
  python3 scripts/validate_contracts.py check
uv run --no-project --with jsonschema --with referencing \
  python3 -m unittest -v tests/contracts/test_ece_schemas.py

echo
echo "All checks passed."
