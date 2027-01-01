#!/usr/bin/env bash
# Mechanical checks for enterprise-context-engineering.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

echo "== doc links =="
python3 scripts/check_doc_links.py

echo
echo "== ECE reusable JSON Schema contracts =="
uv run --no-project \
  --with jsonschema==4.23.0 \
  --with referencing==0.36.2 \
  --with rfc3339-validator==0.1.4 \
  python3 scripts/validate_contracts.py check
uv run --no-project \
  --with jsonschema==4.23.0 \
  --with referencing==0.36.2 \
  --with rfc3339-validator==0.1.4 \
  python3 -m unittest -v tests/contracts/test_ece_schemas.py tests/evaluation/test_ece_runtime_and_rubric.py tests/evaluation/test_bundle_runner.py

echo
echo "== Evidence of a pinned world bundle =="
uv run --no-project \
  --with jsonschema==4.23.0 \
  --with referencing==0.36.2 \
  --with rfc3339-validator==0.1.4 \
  --with pypdf==7.4.2 \
  --with python-docx==1.2.0 --with python-pptx==1.0.2 --with openpyxl==3.1.5 \
  python3 -m unittest -v tests/contracts/test_document_text.py tests/evaluation/test_world_bundle.py
uv run --no-project \
  --with jsonschema==4.23.0 \
  --with referencing==0.36.2 \
  --with rfc3339-validator==0.1.4 \
  --with pypdf==7.4.2 \
  --with python-docx==1.2.0 --with python-pptx==1.0.2 --with openpyxl==3.1.5 \
  python3 scripts/world_bundle_controls.py

echo
echo "All checks passed."
