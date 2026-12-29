"""Domain-neutral observable context assembly, temporal cutoff filtering, and manifest builders.

Implements reusable ECE runtime mechanics grounded in `schemas/` (`ece-contracts-v1.0.0`):
- Strict RFC3339 UTC timestamp parsing and `as_of` cutoff filtering (`filter_observable_evidence_as_of`).
- Fail-closed `observable_as_of` `DecisionDossier` assembly rejecting any hidden or post-cutoff
  citation (`build_observable_decision_dossier`).
- SHA-256 `ArtifactManifest` and `DatasetManifest` builders validated against Draft 2020-12
  JSON Schemas with offline `$ref` resolution (`referencing.Registry`) and RFC3339 format checks.
"""
from __future__ import annotations

from datetime import datetime, timezone
import functools
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from jsonschema import Draft202012Validator, FormatChecker
import referencing
import referencing.jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = REPO_ROOT / "schemas"

OBSERVABLE_CLASSIFICATIONS: frozenset[str] = frozenset({"synthetic", "development", "validation"})
SCHEMA_FILES: tuple[str, ...] = (
    "evidence-item.schema.json",
    "decision-dossier.schema.json",
    "artifact-manifest.schema.json",
    "dataset-manifest.schema.json",
)


def parse_rfc3339_utc(timestamp: str) -> datetime:
    """Parse an RFC3339 timestamp string with explicit timezone offset into UTC."""
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError(f"Expected non-empty RFC3339 timestamp, got {timestamp!r}")
    norm = timestamp.strip()
    if norm.endswith(("Z", "z")):
        norm = norm[:-1] + "+00:00"
    dt = datetime.fromisoformat(norm)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp must include explicit UTC offset or 'Z': {timestamp!r}")
    return dt.astimezone(timezone.utc)


def _load_schema_registry(
    schemas_dir: Path = SCHEMAS_DIR,
) -> tuple[dict[str, dict[str, Any]], referencing.Registry[Any]]:
    schemas: dict[str, dict[str, Any]] = {}
    resources: list[tuple[str, referencing.Resource[Any]]] = []
    for name in SCHEMA_FILES:
        data = json.loads((schemas_dir / name).read_text(encoding="utf-8"))
        schemas[name] = data
        res = referencing.Resource.from_contents(
            data, default_specification=referencing.jsonschema.DRAFT202012
        )
        resources.append((str(data["$id"]), res))
        resources.append((name, res))
    return schemas, referencing.Registry().with_resources(resources)


@functools.lru_cache(maxsize=None)
def ece_validator(schema_name: str, schemas_dir: Path = SCHEMAS_DIR) -> Draft202012Validator:
    """Return the validator for one named ECE Draft 2020-12 schema with RFC3339 format checks."""
    schemas, registry = _load_schema_registry(schemas_dir)
    if schema_name not in schemas:
        raise KeyError(f"Unknown ECE schema: {schema_name!r}")
    checker = FormatChecker()
    if "date-time" not in checker.checkers:
        raise RuntimeError(
            "jsonschema date-time format checker is unavailable; install rfc3339-validator."
        )
    return Draft202012Validator(schemas[schema_name], registry=registry, format_checker=checker)


def validate_against_ece_schema(
    instance: Mapping[str, Any],
    schema_name: str,
    *,
    schemas_dir: Path = SCHEMAS_DIR,
) -> None:
    """Validate a payload against one named ECE Draft 2020-12 schema with RFC3339 format checks."""
    validator = ece_validator(schema_name, schemas_dir)
    errors = sorted(validator.iter_errors(dict(instance)), key=lambda err: list(err.path))
    if errors:
        joined = "; ".join(f"{'.'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in errors)
        raise ValueError(f"Payload failed {schema_name} validation: {joined}")


def filter_observable_evidence_as_of(
    evidence_items: Sequence[Mapping[str, Any]],
    *,
    cutoff_at: str,
    schemas_dir: Path = SCHEMAS_DIR,
) -> list[dict[str, Any]]:
    """Return only schema-valid non-hidden EvidenceItems observable at or before `cutoff_at`.

    Excludes any item whose `source_classification` is not in `OBSERVABLE_CLASSIFICATIONS`,
    or whose `recorded_at`, `ingested_at`, `published_at`, or `effective_from` timestamp lies strictly
    after `cutoff_at`. An item that was sent but had not been ingested was not observable yet.
    """
    cutoff_dt = parse_rfc3339_utc(cutoff_at)
    admitted: list[dict[str, Any]] = []
    for raw_item in evidence_items:
        item = dict(raw_item)
        validate_against_ece_schema(item, "evidence-item.schema.json", schemas_dir=schemas_dir)
        if item.get("source_classification") not in OBSERVABLE_CLASSIFICATIONS:
            continue
        ts = item["timestamps"]
        recorded_dt = parse_rfc3339_utc(ts["recorded_at"])
        if recorded_dt > cutoff_dt:
            continue
        if parse_rfc3339_utc(ts["ingested_at"]) > cutoff_dt:
            continue
        if ts.get("published_at") is not None and parse_rfc3339_utc(ts["published_at"]) > cutoff_dt:
            continue
        if ts.get("effective_from") is not None and parse_rfc3339_utc(ts["effective_from"]) > cutoff_dt:
            continue
        admitted.append(item)
    return admitted


def build_observable_decision_dossier(
    *,
    dossier_id: str,
    decision_id: str,
    title: str,
    role_scope: str,
    cutoff_at: str,
    source_classification: str,
    evidence_items: Sequence[Mapping[str, Any]],
    claims: Sequence[Mapping[str, Any]],
    options_considered: Sequence[Mapping[str, Any]],
    constraints: Sequence[str],
    unknowns: Sequence[str],
    synthetic_provenance: Mapping[str, Any],
    schemas_dir: Path = SCHEMAS_DIR,
) -> dict[str, Any]:
    """Assemble a schema-validated `observable_as_of` DecisionDossier with fail-closed citations.

    Every `supporting_evidence_ids` and `contradicting_evidence_ids` entry across `claims` MUST
    resolve to an observable evidence item admitted at or before `cutoff_at`; citing a hidden or
    post-cutoff evidence item raises ValueError.
    """
    if source_classification not in OBSERVABLE_CLASSIFICATIONS:
        raise ValueError(
            f"observable_as_of dossier cannot use source_classification={source_classification!r}"
        )
    admitted = filter_observable_evidence_as_of(
        evidence_items,
        cutoff_at=cutoff_at,
        schemas_dir=schemas_dir,
    )
    admitted_ids = {item["evidence_id"] for item in admitted}

    normalized_claims: list[dict[str, Any]] = []
    for claim in claims:
        claim_dict = dict(claim)
        for field_name in ("supporting_evidence_ids", "contradicting_evidence_ids"):
            for ev_id in claim_dict.get(field_name, []):
                if ev_id not in admitted_ids:
                    raise ValueError(
                        f"Claim {claim_dict.get('claim_id')!r} cites {ev_id!r} in {field_name}, "
                        f"which is either hidden or post-cutoff ({cutoff_at})"
                    )
        normalized_claims.append(claim_dict)

    dossier: dict[str, Any] = {
        "schema_version": "1.0.0",
        "dossier_id": dossier_id,
        "decision_id": decision_id,
        "dossier_visibility": "observable_as_of",
        "title": title,
        "role_scope": role_scope,
        "cutoff_at": cutoff_at,
        "source_classification": source_classification,
        "hidden_truth_excluded": True,
        "claims": normalized_claims,
        "options_considered": [dict(opt) for opt in options_considered],
        "constraints": list(constraints),
        "unknowns": list(unknowns),
        "outcome_summary": None,
        "synthetic_provenance": dict(synthetic_provenance),
    }
    validate_against_ece_schema(dossier, "decision-dossier.schema.json", schemas_dir=schemas_dir)
    return dossier


def build_artifact_manifest(
    *,
    artifact_id: str,
    artifact_type: str,
    media_type: str,
    uri: str,
    content_bytes: bytes,
    source_classification: str,
    access_tier: str,
    created_at: str,
    synthetic_provenance: Mapping[str, Any],
    schemas_dir: Path = SCHEMAS_DIR,
) -> dict[str, Any]:
    """Build and schema-validate an immutable ArtifactManifest from raw artifact bytes."""
    parse_rfc3339_utc(created_at)
    manifest: dict[str, Any] = {
        "schema_version": "1.0.0",
        "artifact_id": artifact_id,
        "artifact_type": artifact_type,
        "media_type": media_type,
        "uri": uri,
        "sha256": hashlib.sha256(content_bytes).hexdigest(),
        "byte_size": len(content_bytes),
        "source_classification": source_classification,
        "access_tier": access_tier,
        "created_at": created_at,
        "synthetic_provenance": dict(synthetic_provenance),
    }
    validate_against_ece_schema(manifest, "artifact-manifest.schema.json", schemas_dir=schemas_dir)
    return manifest


def _scan_dataset_isolation_and_leaks(
    *,
    artifacts: Sequence[Mapping[str, Any]],
    hidden_location: str,
    observable_payloads: Mapping[str, bytes] | None = None,
    hidden_forbidden_tokens: Sequence[str] = (),
) -> list[str]:
    """Mechanically check artifact URI placement and optional observable payload token leaks."""
    findings: list[str] = []
    raw_hidden = hidden_location.strip()
    if not raw_hidden:
        return ["hidden_location must be non-empty"]
    hidden_prefix = raw_hidden.rstrip("/") + "/"
    for art in artifacts:
        uri = str(art.get("uri") or "")
        is_hidden = (
            art.get("source_classification") == "hidden"
            or art.get("access_tier") == "restricted_hidden"
        )
        if is_hidden and not uri.startswith(hidden_prefix):
            findings.append(
                f"hidden artifact {art.get('artifact_id')!r} uri {uri!r} must live under {hidden_prefix!r}"
            )
        if not is_hidden and uri.startswith(hidden_prefix):
            findings.append(
                f"observable artifact {art.get('artifact_id')!r} uri {uri!r} must not live under {hidden_prefix!r}"
            )

    if observable_payloads and hidden_forbidden_tokens:
        needles = [tok.lower() for tok in hidden_forbidden_tokens if tok.strip()]
        for rel_path, raw in sorted(observable_payloads.items()):
            text_lower = raw.decode("utf-8", errors="replace").lower()
            for needle in needles:
                if needle in text_lower:
                    findings.append(f"forbidden hidden token {needle!r} leaked in {rel_path!r}")
    return findings


def build_dataset_manifest(
    *,
    dataset_id: str,
    release_version: str,
    scenario_id: str,
    generated_at: str,
    seed: int | str,
    generator_version: str,
    config_bytes: bytes,
    hidden_location: str,
    artifacts: Sequence[Mapping[str, Any]],
    observable_payloads: Mapping[str, bytes] | None = None,
    hidden_forbidden_tokens: Sequence[str] = (),
    contract_package_version: str = "1.0.0",
    schemas_dir: Path = SCHEMAS_DIR,
) -> dict[str, Any]:
    """Build and schema-validate a reproducible DatasetManifest with mechanical isolation checks."""
    parse_rfc3339_utc(generated_at)
    artifact_list = [dict(a) for a in artifacts]
    isolation_findings = _scan_dataset_isolation_and_leaks(
        artifacts=artifact_list,
        hidden_location=hidden_location,
        observable_payloads=observable_payloads,
        hidden_forbidden_tokens=hidden_forbidden_tokens,
    )
    if isolation_findings:
        raise ValueError(
            "Dataset isolation / observable leak check failed: " + "; ".join(isolation_findings)
        )
    manifest: dict[str, Any] = {
        "schema_version": "1.0.0",
        "dataset_id": dataset_id,
        "release_version": release_version,
        "contract_package_version": contract_package_version,
        "scenario_id": scenario_id,
        "generated_at": generated_at,
        "reproducibility": {
            "seed": seed,
            "generator_version": generator_version,
            "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
        },
        "hidden_truth_isolation": {
            "isolated": True,
            "hidden_location": hidden_location,
            "observable_leak_scan_passed": True,
            "scan_findings_count": 0,
        },
        "artifacts": artifact_list,
    }
    validate_against_ece_schema(manifest, "dataset-manifest.schema.json", schemas_dir=schemas_dir)
    return manifest
