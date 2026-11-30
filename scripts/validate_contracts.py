#!/usr/bin/env python3
"""Build and validate the ECE reusable JSON Schema contract package."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = ROOT / "schemas"
FIXTURES_DIR = ROOT / "fixtures" / "golden"
MANIFEST_SCHEMA = SCHEMAS_DIR / "ece-contract-manifest.schema.json"
MANIFEST_PATH = SCHEMAS_DIR / "ece-contract-manifest.json"

CONTRACT_RELEASE = "ece-contracts-v1.0.0"
PACKAGE_VERSION = "1.0.0"

CONTRACT_SCHEMAS: tuple[tuple[str, str], ...] = (
    ("EvidenceItem", "schemas/evidence-item.schema.json"),
    ("DecisionDossier", "schemas/decision-dossier.schema.json"),
    ("ArtifactManifest", "schemas/artifact-manifest.schema.json"),
    ("DatasetManifest", "schemas/dataset-manifest.schema.json"),
)

GOLDEN_FIXTURE_MAP: tuple[tuple[str, str], ...] = (
    ("fixtures/golden/lsc_evidence_item.json", "schemas/evidence-item.schema.json"),
    ("fixtures/golden/lsc_decision_dossier.json", "schemas/decision-dossier.schema.json"),
    ("fixtures/golden/lsc_artifact_manifest.json", "schemas/artifact-manifest.schema.json"),
    ("fixtures/golden/lsc_dataset_manifest.json", "schemas/dataset-manifest.schema.json"),
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_registry(root: Path = ROOT) -> Registry:
    resources = []
    for schema_path in sorted((root / "schemas").glob("*.schema.json")):
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        res = Resource.from_contents(schema)
        resources.append((schema["$id"], res))
        resources.append((schema_path.name, res))
    return Registry().with_resources(resources)


def validator_for(schema_rel_path: str, root: Path = ROOT) -> Draft202012Validator:
    schema = json.loads((root / schema_rel_path).read_text(encoding="utf-8"))
    return Draft202012Validator(
        schema,
        registry=build_registry(root),
        format_checker=FormatChecker(),
    )


def build_manifest(root: Path = ROOT) -> dict[str, Any]:
    entries = []
    for name, rel in CONTRACT_SCHEMAS:
        path = root / rel
        schema = json.loads(path.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        entries.append(
            {
                "name": name,
                "path": rel,
                "schema_id": schema["$id"],
                "sha256": _sha256(path),
            }
        )
    return {
        "schema_version": "1.0.0",
        "contract_release": CONTRACT_RELEASE,
        "package_version": PACKAGE_VERSION,
        "schemas": entries,
    }


def errors(root: Path = ROOT, manifest_path: Path | None = None) -> list[str]:
    problems: list[str] = []
    target = manifest_path or (root / "schemas" / "ece-contract-manifest.json")
    if not target.is_file():
        return [f"missing manifest: {target}"]
    manifest_data = json.loads(target.read_text(encoding="utf-8"))
    manifest_validator = validator_for("schemas/ece-contract-manifest.schema.json", root=root)
    for err in sorted(manifest_validator.iter_errors(manifest_data), key=lambda e: list(e.path)):
        problems.append(f"manifest schema: {err.message}")
    if problems:
        return problems

    expected_paths = {rel for _, rel in CONTRACT_SCHEMAS}
    found_paths = {item["path"] for item in manifest_data["schemas"]}
    for missing in sorted(expected_paths - found_paths):
        problems.append(f"{missing}: required schema missing from manifest")
    for extra in sorted(found_paths - expected_paths):
        problems.append(f"{extra}: unexpected schema listed in manifest")

    for item in manifest_data["schemas"]:
        schema_file = root / item["path"]
        if not schema_file.is_file():
            problems.append(f"{item['path']}: schema file missing")
            continue
        actual_sha = _sha256(schema_file)
        if actual_sha != item["sha256"]:
            problems.append(f"{item['path']}: SHA-256 {actual_sha} != {item['sha256']}")

    for fixture_rel, schema_rel in GOLDEN_FIXTURE_MAP:
        fixture_path = root / fixture_rel
        if not fixture_path.is_file():
            problems.append(f"{fixture_rel}: golden fixture missing")
            continue
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        val = validator_for(schema_rel, root=root)
        for err in sorted(val.iter_errors(payload), key=lambda e: list(e.path)):
            problems.append(f"{fixture_rel}: {err.message}")

    return problems


def main(argv: list[str]) -> int:
    if argv == ["write"]:
        payload = build_manifest()
        MANIFEST_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {MANIFEST_PATH.relative_to(ROOT)} ({len(payload['schemas'])} schemas)")
        return 0
    if argv == ["check"]:
        problems = errors()
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            return 1
        print(
            f"ECE contract package matches ({CONTRACT_RELEASE}, "
            f"{len(CONTRACT_SCHEMAS)} schemas, {len(GOLDEN_FIXTURE_MAP)} LSC golden fixtures)."
        )
        return 0
    print("usage: validate_contracts.py [check|write]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
