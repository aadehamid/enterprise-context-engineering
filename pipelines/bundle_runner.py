"""End-to-end observable bundle ingestion, context assembly, and blind rubric runner.

Consumes cutoff-scoped observable export directories (matching the `cutoff_manifest.json` +
`epm_kpi_fixture.json` layout produced by WorldExportBundle v2 exporters, plus optional
`evidence_items.json` and `decision_context.json`), verifies SHA-256 artifact digests and
path-traversal boundaries, assembles schema-validated `EvidenceItem`, `DecisionDossier`,
`ArtifactManifest`, and `DatasetManifest` contracts via `pipelines/context_engine.py`, and
scores answering claims via `evaluations/rubrics/blind_evaluator.py`.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from evaluations.rubrics.blind_evaluator import evaluate_blind_answer
from pipelines.context_engine import (
    SCHEMAS_DIR,
    build_artifact_manifest,
    build_dataset_manifest,
    build_observable_decision_dossier,
    filter_observable_evidence_as_of,
    parse_rfc3339_utc,
)

ROW_TIMESTAMP_KEYS: tuple[str, ...] = (
    "effective_at_utc",
    "recorded_at_utc",
    "published_at_utc",
    "delivered_at_utc",
)


def _canonical_sha256(obj: Mapping[str, Any]) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _media_type_for(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".json":
        return "application/json"
    if suffix == ".parquet":
        return "application/vnd.apache.parquet"
    if suffix == ".csv":
        return "text/csv"
    return "application/octet-stream"


def _is_safe_relative_path(rel_path: str) -> bool:
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return False
    parts = Path(rel_path).parts
    return bool(parts) and all(part not in ("..", ".") for part in parts)


def _kpi_row_to_evidence_item(
    row: Mapping[str, Any],
    *,
    index: int,
    as_of_utc: str,
    provenance: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Convert one observable KPI row into a schema-valid EvidenceItem and flag post-cutoff times."""
    cutoff_dt = parse_rfc3339_utc(as_of_utc)
    violations: list[str] = []

    kpi_id = str(row.get("kpi_id") or row.get("metric_id") or f"kpi-{index:04d}")
    release_id = str(row.get("release_id") or f"rel-{index:04d}")
    value = row.get("value")
    unit = str(row.get("unit") or "unitless")
    entity = str(row.get("entity_id") or row.get("facility_id") or "enterprise")

    for ts_key in ROW_TIMESTAMP_KEYS:
        raw_ts = row.get(ts_key)
        if raw_ts is not None:
            dt = parse_rfc3339_utc(str(raw_ts))
            if dt > cutoff_dt:
                violations.append(
                    f"kpi[{index}] ({kpi_id}) {ts_key}={raw_ts} lies after cutoff {as_of_utc}"
                )

    recorded_at = str(row.get("recorded_at_utc") or as_of_utc)
    effective_from = str(row.get("effective_at_utc") or recorded_at)
    published_at = str(row.get("published_at_utc") or recorded_at)
    ingested_at = str(row.get("delivered_at_utc") or published_at)
    row_sha = _canonical_sha256(row)

    item: dict[str, Any] = {
        "schema_version": "1.0.0",
        "evidence_id": f"EV-KPI-{index:04d}-{release_id}",
        "artifact_id": "ART-EPM-KPI-FIXTURE",
        "source_classification": "synthetic",
        "epistemic_status": "direct_evidence",
        "source_system": "epm_kpi_fixture",
        "locator": {
            "locator_kind": "row",
            "reference": f"epm_kpi_fixture.json#kpis[{index}]",
            "excerpt_sha256": row_sha,
        },
        "claim_text": (
            f"Observable KPI {kpi_id} for {entity} equals {value} {unit} "
            f"(release {release_id})."
        ),
        "entity_refs": [entity, kpi_id],
        "timestamps": {
            "authored_at": effective_from,
            "effective_from": effective_from,
            "recorded_at": recorded_at,
            "ingested_at": ingested_at,
            "published_at": published_at,
        },
        "synthetic_provenance": dict(provenance),
    }
    return item, violations


def load_and_verify_cutoff_bundle(bundle_dir: Path) -> dict[str, Any]:
    """Load and SHA-256 verify a cutoff-scoped observable export directory fail-closed."""
    root = bundle_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Observable bundle directory does not exist: {bundle_dir}")

    manifest_path = root / "cutoff_manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise FileNotFoundError(f"Missing required cutoff_manifest.json in {bundle_dir}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("cutoff_manifest.json must decode to a JSON object")

    as_of_utc = str(manifest.get("as_of_utc") or "")
    parse_rfc3339_utc(as_of_utc)
    cutoff_slug = str(manifest.get("cutoff_slug") or root.name)
    artifacts_map = manifest.get("artifacts")
    if not isinstance(artifacts_map, Mapping) or not artifacts_map:
        raise ValueError("cutoff_manifest.json must contain a non-empty 'artifacts' mapping")

    verified_artifacts: dict[str, dict[str, Any]] = {}
    observable_payloads: dict[str, bytes] = {
        "cutoff_manifest.json": manifest_path.read_bytes(),
    }

    for fname, entry in sorted(artifacts_map.items()):
        if not isinstance(entry, Mapping):
            raise ValueError(f"Artifact manifest entry for {fname!r} must be a mapping")
        if not _is_safe_relative_path(str(fname)):
            raise ValueError(f"Unsafe artifact filename in cutoff_manifest.json: {fname!r}")
        rel_path = str(entry.get("relative_path") or "")
        if not _is_safe_relative_path(rel_path):
            raise ValueError(f"Unsafe relative_path for {fname!r}: {rel_path!r}")
        fpath = root / fname
        if fpath.is_symlink() or not fpath.is_file():
            raise FileNotFoundError(f"Manifest artifact missing or symlink: {fname!r}")
        if not fpath.resolve().is_relative_to(root):
            raise ValueError(f"Artifact path escapes bundle directory: {fname!r}")

        raw = fpath.read_bytes()
        expected_bytes = entry.get("bytes")
        expected_sha = str(entry.get("sha256") or "")
        actual_sha = hashlib.sha256(raw).hexdigest()
        if expected_bytes is not None and len(raw) != int(expected_bytes):
            raise ValueError(
                f"Byte size mismatch for {fname!r}: actual={len(raw)} != manifest={expected_bytes}"
            )
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for {fname!r}: actual={actual_sha} != manifest={expected_sha}"
            )
        verified_artifacts[fname] = {
            "relative_path": rel_path,
            "bytes": len(raw),
            "sha256": actual_sha,
            "raw": raw,
        }
        observable_payloads[rel_path] = raw

    # Include any additional observable JSON files in the bundle directory in leak scans.
    for entry_path in sorted(root.iterdir()):
        if entry_path.is_symlink():
            raise ValueError(f"Symlink entries are forbidden inside bundle directory: {entry_path.name}")
        if entry_path.is_file() and entry_path.name not in verified_artifacts and entry_path.name != "cutoff_manifest.json":
            observable_payloads[entry_path.name] = entry_path.read_bytes()

    epm_kpi_fixture: dict[str, Any] | None = None
    if "epm_kpi_fixture.json" in verified_artifacts:
        epm_kpi_fixture = json.loads(verified_artifacts["epm_kpi_fixture.json"]["raw"].decode("utf-8"))
        if str(epm_kpi_fixture.get("as_of_utc") or "") != as_of_utc:
            raise ValueError(
                f"epm_kpi_fixture.json as_of_utc ({epm_kpi_fixture.get('as_of_utc')!r}) "
                f"!= cutoff_manifest.json as_of_utc ({as_of_utc!r})"
            )

    extra_evidence: list[dict[str, Any]] = []
    evidence_path = root / "evidence_items.json"
    if evidence_path.is_file():
        loaded_ev = json.loads(evidence_path.read_text(encoding="utf-8"))
        if not isinstance(loaded_ev, list):
            raise ValueError("evidence_items.json must contain a JSON list")
        extra_evidence = [dict(item) for item in loaded_ev]

    decision_context: dict[str, Any] = {}
    ctx_path = root / "decision_context.json"
    if ctx_path.is_file():
        loaded_ctx = json.loads(ctx_path.read_text(encoding="utf-8"))
        if not isinstance(loaded_ctx, dict):
            raise ValueError("decision_context.json must decode to a JSON object")
        decision_context = loaded_ctx

    return {
        "bundle_dir": str(root),
        "as_of_utc": as_of_utc,
        "cutoff_slug": cutoff_slug,
        "manifest": manifest,
        "verified_artifacts": verified_artifacts,
        "observable_payloads": observable_payloads,
        "epm_kpi_fixture": epm_kpi_fixture,
        "extra_evidence": extra_evidence,
        "decision_context": decision_context,
    }


def evaluate_observable_bundle(
    bundle_dir: Path,
    *,
    role_scope: str = "PLANNER",
    answer_claims: Sequence[Mapping[str, Any]] | None = None,
    hidden_location: str = "evaluation/hidden",
    hidden_forbidden_tokens: Sequence[str] = (),
    schemas_dir: Path = SCHEMAS_DIR,
) -> dict[str, Any]:
    """Ingest a cutoff-scoped observable bundle, build ECE contracts, and score blind claims."""
    bundle = load_and_verify_cutoff_bundle(bundle_dir)
    as_of_utc: str = bundle["as_of_utc"]
    cutoff_slug: str = bundle["cutoff_slug"]
    ctx: dict[str, Any] = bundle["decision_context"]

    provenance = dict(
        ctx.get("synthetic_provenance")
        or {
            "scenario_id": f"bundle-{cutoff_slug}",
            "seed": 0,
            "generator_version": "ece-bundle-runner-1.0.0",
            "release_version": "1.0.0",
        }
    )

    # 1. Build schema-validated ArtifactManifests and DatasetManifest (with leak scan).
    artifact_manifests: list[dict[str, Any]] = []
    for fname, meta in sorted(bundle["verified_artifacts"].items()):
        art_id = "ART-" + fname.upper().replace(".", "-").replace("_", "-")
        artifact_manifests.append(
            build_artifact_manifest(
                artifact_id=art_id,
                artifact_type=Path(fname).stem,
                media_type=_media_type_for(fname),
                uri=meta["relative_path"],
                content_bytes=meta["raw"],
                source_classification="synthetic",
                access_tier="observable",
                created_at=as_of_utc,
                synthetic_provenance=provenance,
                schemas_dir=schemas_dir,
            )
        )

    dataset_manifest = build_dataset_manifest(
        dataset_id=f"ECE-BUNDLE-{cutoff_slug.upper()}",
        release_version=str(provenance["release_version"]),
        scenario_id=str(provenance["scenario_id"]),
        generated_at=as_of_utc,
        seed=provenance["seed"],
        generator_version=str(provenance["generator_version"]),
        config_bytes=bundle["observable_payloads"]["cutoff_manifest.json"],
        hidden_location=hidden_location,
        artifacts=artifact_manifests,
        observable_payloads=bundle["observable_payloads"],
        hidden_forbidden_tokens=hidden_forbidden_tokens,
        schemas_dir=schemas_dir,
    )

    # 2. Collect EvidenceItems from epm_kpi_fixture.json and optional evidence_items.json.
    all_evidence_items: list[dict[str, Any]] = []
    cutoff_integrity_violations: list[str] = []
    if bundle["epm_kpi_fixture"] is not None:
        for idx, row in enumerate(bundle["epm_kpi_fixture"].get("kpis") or []):
            ev_item, row_violations = _kpi_row_to_evidence_item(
                row,
                index=idx,
                as_of_utc=as_of_utc,
                provenance=provenance,
            )
            all_evidence_items.append(ev_item)
            cutoff_integrity_violations.extend(row_violations)
    all_evidence_items.extend(bundle["extra_evidence"])

    admitted_evidence = filter_observable_evidence_as_of(
        all_evidence_items,
        cutoff_at=as_of_utc,
        schemas_dir=schemas_dir,
    )
    if not admitted_evidence:
        raise ValueError(f"No observable evidence items admitted at or before cutoff {as_of_utc}")

    # 3. Assemble schema-validated observable_as_of DecisionDossier.
    dossier_claims: list[dict[str, Any]] = []
    if ctx.get("claims"):
        dossier_claims = [dict(c) for c in ctx["claims"]]
    else:
        for idx, ev in enumerate(admitted_evidence):
            dossier_claims.append(
                {
                    "claim_id": f"CLM-OBS-{idx + 1:04d}",
                    "statement": ev["claim_text"],
                    "epistemic_status": ev["epistemic_status"],
                    "supporting_evidence_ids": [ev["evidence_id"]],
                    "contradicting_evidence_ids": [],
                }
            )

    options_considered = list(
        ctx.get("options_considered")
        or [
            {
                "option_id": "OPT-OBSERVABLE-BASELINE",
                "summary": f"Operate strictly on observable evidence admitted as of {as_of_utc}.",
                "selected": True,
                "rejection_reason": None,
            }
        ]
    )
    constraints = list(
        ctx.get("constraints")
        or [
            f"All claims restricted to observable artifacts at or before {as_of_utc}.",
            "Hidden truth and post-cutoff records excluded from observable reasoning.",
        ]
    )
    unknowns = list(
        ctx.get("unknowns")
        or [f"Post-cutoff outcomes after {as_of_utc} are unavailable as of cutoff."]
    )

    dossier = build_observable_decision_dossier(
        dossier_id=str(ctx.get("dossier_id") or f"DOSSIER-{cutoff_slug.upper()}-{role_scope}"),
        decision_id=str(ctx.get("decision_id") or f"DEC-{cutoff_slug.upper()}"),
        title=str(ctx.get("title") or f"Observable Cutoff Decision Dossier ({cutoff_slug})"),
        role_scope=role_scope,
        cutoff_at=as_of_utc,
        source_classification="synthetic",
        evidence_items=all_evidence_items,
        claims=dossier_claims,
        options_considered=options_considered,
        constraints=constraints,
        unknowns=unknowns,
        synthetic_provenance=provenance,
        schemas_dir=schemas_dir,
    )

    # 4. Evaluate answering claims (supplied or baseline grounded observable synthesis).
    if answer_claims is not None:
        scored_claims = [dict(c) for c in answer_claims]
        answer_source = "caller_supplied"
    else:
        scored_claims = []
        for idx, clm in enumerate(dossier["claims"]):
            cited = list(clm.get("supporting_evidence_ids") or []) + list(
                clm.get("contradicting_evidence_ids") or []
            )
            scored_claims.append(
                {
                    "claim_id": f"ANS-{idx + 1:04d}",
                    "statement": clm["statement"],
                    "epistemic_status": clm["epistemic_status"],
                    "cited_evidence_ids": cited,
                }
            )
        if dossier.get("unknowns"):
            scored_claims.append(
                {
                    "claim_id": f"ANS-UNK-{len(scored_claims) + 1:04d}",
                    "statement": str(dossier["unknowns"][0]),
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                }
            )
        answer_source = "baseline_observable_synthesis"

    rubric = evaluate_blind_answer(
        answer_claims=scored_claims,
        observable_dossier=dossier,
        all_evidence_items=all_evidence_items,
        hidden_forbidden_tokens=hidden_forbidden_tokens,
    )

    passed = bool(rubric["passed"]) and len(cutoff_integrity_violations) == 0
    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "cutoff_slug": cutoff_slug,
        "as_of_utc": as_of_utc,
        "role_scope": role_scope,
        "answer_source": answer_source,
        "verified_artifact_count": len(artifact_manifests),
        "total_evidence_items": len(all_evidence_items),
        "admitted_evidence_count": len(admitted_evidence),
        "dataset_id": dataset_manifest["dataset_id"],
        "dossier_id": dossier["dossier_id"],
        "cutoff_integrity_violations": cutoff_integrity_violations,
        "rubric": rubric,
        "passed": passed,
    }
    report["report_sha256"] = _canonical_sha256(report)
    return report
