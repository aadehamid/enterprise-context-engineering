"""End-to-end observable bundle ingestion, context assembly, and blind rubric runner.

Consumes cutoff-scoped observable export directories (matching the `cutoff_manifest.json` +
`epm_kpi_fixture.json` layout produced by cutoff-scoped exporters, plus optional manifest-pinned
`evidence_items.json` and `decision_context.json`), verifies SHA-256 artifact digests, byte sizes,
and recursive symlink/path-traversal boundaries, assembles schema-validated `EvidenceItem`,
`DecisionDossier`, `ArtifactManifest`, and `DatasetManifest` contracts via
`pipelines/context_engine.py`, and scores answering claims via
`evaluations/rubrics/blind_evaluator.py`.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from evaluations.rubrics.blind_evaluator import evaluate_blind_answer
from pipelines.context_engine import (
    OBSERVABLE_CLASSIFICATIONS,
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

EVIDENCE_TIMESTAMP_KEYS: tuple[str, ...] = (
    "authored_at",
    "effective_from",
    "recorded_at",
    "ingested_at",
    "published_at",
)


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _artifact_id_for(filename: str) -> str:
    slug = re.sub(r"[^A-Z0-9]+", "-", filename.upper()).strip("-") or "ARTIFACT"
    digest8 = hashlib.sha256(filename.encode("utf-8")).hexdigest()[:8].upper()
    return f"ART-{slug}-{digest8}"


def _iter_json_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            if isinstance(k, str):
                yield k
            yield from _iter_json_strings(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_json_strings(item)


def _scan_decoded_json_for_forbidden_tokens(
    observable_payloads: Mapping[str, bytes],
    hidden_forbidden_tokens: Sequence[str],
) -> None:
    """Scan decoded JSON strings case-insensitively so Unicode escapes cannot bypass raw byte scans."""
    tokens = [(t, t.lower()) for t in hidden_forbidden_tokens if isinstance(t, str) and t.strip()]
    if not tokens:
        return
    for disk_key, raw in sorted(observable_payloads.items()):
        if Path(disk_key).suffix.lower() != ".json":
            continue
        decoded = json.loads(raw.decode("utf-8"))
        for text in _iter_json_strings(decoded):
            lowered = text.lower()
            for tok, tok_lower in tokens:
                if tok_lower in lowered:
                    raise ValueError(
                        f"Observable JSON artifact {disk_key!r} contains forbidden hidden token {tok!r} after decoding"
                    )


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
    """Convert one observable KPI row into a schema-valid EvidenceItem; flag missing/post-cutoff times."""
    if not isinstance(row, Mapping):
        raise ValueError(f"epm_kpi_fixture.json kpis[{index}] must be a JSON object")
    cutoff_dt = parse_rfc3339_utc(as_of_utc)
    violations: list[str] = []

    kpi_id = str(row.get("kpi_id") or row.get("metric_id") or f"kpi-{index:04d}")
    release_id = str(row.get("release_id") or f"rel-{index:04d}")
    value = row.get("value")
    unit = str(row.get("unit") or "unitless")
    entity = str(row.get("entity_id") or row.get("facility_id") or "enterprise")

    parsed_ts: dict[str, str] = {}
    for ts_key in ROW_TIMESTAMP_KEYS:
        raw_ts = row.get(ts_key)
        if not isinstance(raw_ts, str) or not raw_ts.strip():
            violations.append(f"kpi[{index}] ({kpi_id}) missing required timestamp {ts_key}")
            continue
        dt = parse_rfc3339_utc(raw_ts)
        parsed_ts[ts_key] = raw_ts
        if dt > cutoff_dt:
            violations.append(
                f"kpi[{index}] ({kpi_id}) {ts_key}={raw_ts} lies after cutoff {as_of_utc}"
            )

    recorded_at = parsed_ts.get("recorded_at_utc") or as_of_utc
    effective_from = parsed_ts.get("effective_at_utc") or recorded_at
    published_at = parsed_ts.get("published_at_utc") or recorded_at
    ingested_at = parsed_ts.get("delivered_at_utc") or published_at
    row_sha = _canonical_sha256(dict(row))

    item: dict[str, Any] = {
        "schema_version": "1.0.0",
        "evidence_id": f"EV-KPI-{index:04d}-{release_id}",
        "artifact_id": _artifact_id_for("epm_kpi_fixture.json"),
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


def _check_observable_evidence_item_integrity(
    item: Mapping[str, Any],
    *,
    as_of_utc: str,
) -> list[str]:
    """Flag any hidden classification or post-cutoff timestamp on an evidence item in an observable bundle."""
    cutoff_dt = parse_rfc3339_utc(as_of_utc)
    ev_id = str(item.get("evidence_id") or "<unnamed>")
    violations: list[str] = []
    classification = str(item.get("source_classification") or "")
    if classification not in OBSERVABLE_CLASSIFICATIONS:
        violations.append(
            f"observable evidence item {ev_id!r} carries forbidden source_classification={classification!r}"
        )
    ts = item.get("timestamps")
    if isinstance(ts, Mapping):
        for key in EVIDENCE_TIMESTAMP_KEYS:
            val = ts.get(key)
            if val is not None and parse_rfc3339_utc(str(val)) > cutoff_dt:
                violations.append(
                    f"observable evidence item {ev_id!r} {key}={val} lies after cutoff {as_of_utc}"
                )
    return violations


def load_and_verify_cutoff_bundle(
    bundle_dir: Path,
    *,
    hidden_location: str = "evaluation/hidden",
) -> dict[str, Any]:
    """Load and SHA-256 verify a cutoff-scoped observable export directory fail-closed."""
    if bundle_dir.is_symlink():
        raise ValueError(f"Observable bundle directory cannot be a symlink: {bundle_dir}")
    root = bundle_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Observable bundle directory does not exist: {bundle_dir}")

    norm_hidden = Path(hidden_location.strip()).as_posix().strip("/") if hidden_location.strip() else ""
    if norm_hidden and f"/{norm_hidden}/" in f"/{root.as_posix().strip('/')}/":
        raise ValueError(
            f"Observable bundle directory {root} must not reside inside hidden_location {hidden_location!r}"
        )

    manifest_path = root / "cutoff_manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise FileNotFoundError(f"Missing required cutoff_manifest.json in {bundle_dir}")

    manifest_raw = manifest_path.read_bytes()
    manifest = json.loads(manifest_raw.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("cutoff_manifest.json must decode to a JSON object")

    as_of_utc = str(manifest.get("as_of_utc") or "")
    parse_rfc3339_utc(as_of_utc)
    cutoff_slug = str(manifest.get("cutoff_slug") or root.name)
    artifacts_map = manifest.get("artifacts")
    if not isinstance(artifacts_map, Mapping) or not artifacts_map:
        raise ValueError("cutoff_manifest.json must contain a non-empty 'artifacts' mapping")

    # Recursively walk the bundle directory without following symlinks so no nested file or symlink hides.
    discovered_files: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        for dname in dirnames:
            dpath = current / dname
            if dpath.is_symlink():
                raise ValueError(
                    f"Symlink directory forbidden inside bundle: {dpath.relative_to(root).as_posix()}"
                )
        for fname in filenames:
            fpath = current / fname
            rel = fpath.relative_to(root).as_posix()
            if fpath.is_symlink():
                raise ValueError(f"Symlink file forbidden inside bundle: {rel}")
            discovered_files.add(rel)

    verified_artifacts: dict[str, dict[str, Any]] = {}
    observable_payloads: dict[str, bytes] = {
        "cutoff_manifest.json": manifest_raw,
    }
    seen_declared_rel_paths: set[str] = {"cutoff_manifest.json"}

    for fname, entry in sorted(artifacts_map.items()):
        fname_str = str(fname)
        if not isinstance(entry, Mapping):
            raise ValueError(f"Artifact manifest entry for {fname_str!r} must be a mapping")
        if not _is_safe_relative_path(fname_str) or fname_str == "cutoff_manifest.json":
            raise ValueError(f"Unsafe artifact filename in cutoff_manifest.json: {fname_str!r}")
        norm_fname = Path(fname_str).as_posix().strip("/")
        if norm_hidden and (norm_fname == norm_hidden or norm_fname.startswith(norm_hidden + "/")):
            raise ValueError(
                f"Observable artifact filename {fname_str!r} overlaps hidden_location {hidden_location!r}"
            )
        rel_path = str(entry.get("relative_path") or "")
        norm_rel = Path(rel_path).as_posix().strip("/") if rel_path else ""
        if not _is_safe_relative_path(rel_path) or not norm_rel or norm_rel in seen_declared_rel_paths:
            raise ValueError(f"Unsafe or duplicate relative_path for {fname_str!r}: {rel_path!r}")
        if norm_hidden and (norm_rel == norm_hidden or norm_rel.startswith(norm_hidden + "/")):
            raise ValueError(
                f"Observable artifact URI {rel_path!r} overlaps hidden_location {hidden_location!r}"
            )
        seen_declared_rel_paths.add(norm_rel)

        if "bytes" not in entry or isinstance(entry["bytes"], bool) or not isinstance(entry["bytes"], int):
            raise ValueError(f"Artifact manifest entry for {fname_str!r} must include integer 'bytes'")
        expected_bytes = entry["bytes"]
        expected_sha = str(entry.get("sha256") or "")

        fpath = root / fname_str
        if fpath.is_symlink() or not fpath.is_file():
            raise FileNotFoundError(f"Manifest artifact missing or symlink: {fname_str!r}")
        if not fpath.resolve().is_relative_to(root):
            raise ValueError(f"Artifact path escapes bundle directory: {fname_str!r}")

        raw = fpath.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        if len(raw) != expected_bytes:
            raise ValueError(
                f"Byte size mismatch for {fname_str!r}: actual={len(raw)} != manifest={expected_bytes}"
            )
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for {fname_str!r}: actual={actual_sha} != manifest={expected_sha}"
            )

        canonical_disk_key = fpath.relative_to(root).as_posix()
        verified_artifacts[canonical_disk_key] = {
            "relative_path": rel_path,
            "bytes": len(raw),
            "sha256": actual_sha,
            "raw": raw,
        }
        observable_payloads[canonical_disk_key] = raw

    # Reject any unlisted file anywhere inside the bundle directory so unverified files cannot inject data.
    expected_disk_files = set(verified_artifacts.keys()) | {"cutoff_manifest.json"}
    unlisted_files = sorted(discovered_files - expected_disk_files)
    if unlisted_files:
        raise ValueError(f"Unlisted files present inside observable bundle directory: {unlisted_files}")

    epm_kpi_fixture: dict[str, Any] | None = None
    if "epm_kpi_fixture.json" in verified_artifacts:
        epm_kpi_fixture = json.loads(verified_artifacts["epm_kpi_fixture.json"]["raw"].decode("utf-8"))
        if not isinstance(epm_kpi_fixture, dict):
            raise ValueError("epm_kpi_fixture.json must decode to a JSON object")
        if str(epm_kpi_fixture.get("as_of_utc") or "") != as_of_utc:
            raise ValueError(
                f"epm_kpi_fixture.json as_of_utc ({epm_kpi_fixture.get('as_of_utc')!r}) "
                f"!= cutoff_manifest.json as_of_utc ({as_of_utc!r})"
            )

    extra_evidence: list[dict[str, Any]] = []
    if "evidence_items.json" in verified_artifacts:
        loaded_ev = json.loads(verified_artifacts["evidence_items.json"]["raw"].decode("utf-8"))
        if not isinstance(loaded_ev, list):
            raise ValueError("evidence_items.json must contain a JSON list")
        extra_evidence = [dict(item) for item in loaded_ev]

    decision_context: dict[str, Any] = {}
    if "decision_context.json" in verified_artifacts:
        loaded_ctx = json.loads(verified_artifacts["decision_context.json"]["raw"].decode("utf-8"))
        if not isinstance(loaded_ctx, dict):
            raise ValueError("decision_context.json must decode to a JSON object")
        decision_context = loaded_ctx

    return {
        "bundle_dir": str(root),
        "as_of_utc": as_of_utc,
        "cutoff_slug": cutoff_slug,
        "manifest": manifest,
        "manifest_raw": manifest_raw,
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
    reference_evidence_items: Sequence[Mapping[str, Any]] = (),
    hidden_location: str = "evaluation/hidden",
    hidden_forbidden_tokens: Sequence[str] = (),
    schemas_dir: Path = SCHEMAS_DIR,
) -> dict[str, Any]:
    """Ingest a cutoff-scoped observable bundle, build ECE contracts, and score blind claims."""
    bundle = load_and_verify_cutoff_bundle(bundle_dir, hidden_location=hidden_location)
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

    # 1. Scan decoded JSON strings for escaped canaries, then build ArtifactManifests and DatasetManifest.
    _scan_decoded_json_for_forbidden_tokens(bundle["observable_payloads"], hidden_forbidden_tokens)

    artifact_manifests: list[dict[str, Any]] = []
    artifact_digests: dict[str, str] = {}
    seen_artifact_ids: set[str] = set()
    for disk_key, meta in sorted(bundle["verified_artifacts"].items()):
        art_id = _artifact_id_for(disk_key)
        if art_id in seen_artifact_ids:
            raise ValueError(f"Duplicate artifact_id generated for {disk_key!r}: {art_id!r}")
        seen_artifact_ids.add(art_id)
        artifact_digests[disk_key] = meta["sha256"]
        artifact_manifests.append(
            build_artifact_manifest(
                artifact_id=art_id,
                artifact_type=Path(disk_key).stem,
                media_type=_media_type_for(disk_key),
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
        config_bytes=bundle["manifest_raw"],
        hidden_location=hidden_location,
        artifacts=artifact_manifests,
        observable_payloads=bundle["observable_payloads"],
        hidden_forbidden_tokens=hidden_forbidden_tokens,
        schemas_dir=schemas_dir,
    )

    # 2. Collect EvidenceItems from epm_kpi_fixture.json and manifest-pinned evidence_items.json.
    observable_evidence_items: list[dict[str, Any]] = []
    cutoff_integrity_violations: list[str] = []
    if bundle["epm_kpi_fixture"] is not None:
        raw_kpis = bundle["epm_kpi_fixture"].get("kpis")
        if not isinstance(raw_kpis, list):
            raise ValueError("epm_kpi_fixture.json 'kpis' must be a JSON list")
        for idx, row in enumerate(raw_kpis):
            ev_item, row_violations = _kpi_row_to_evidence_item(
                row,
                index=idx,
                as_of_utc=as_of_utc,
                provenance=provenance,
            )
            observable_evidence_items.append(ev_item)
            cutoff_integrity_violations.extend(row_violations)

    for ev_item in bundle["extra_evidence"]:
        observable_evidence_items.append(ev_item)
        cutoff_integrity_violations.extend(
            _check_observable_evidence_item_integrity(ev_item, as_of_utc=as_of_utc)
        )

    admitted_evidence = filter_observable_evidence_as_of(
        observable_evidence_items,
        cutoff_at=as_of_utc,
        schemas_dir=schemas_dir,
    )
    if not admitted_evidence:
        raise ValueError(f"No observable evidence items admitted at or before cutoff {as_of_utc}")

    # 3. Assemble schema-validated observable_as_of DecisionDossier.
    dossier_claims: list[dict[str, Any]] = []
    if ctx.get("claims"):
        dossier_claims = [dict(c) for c in ctx["claims"]]
        admitted_contradiction_ids = {
            ev["evidence_id"] for ev in admitted_evidence if ev["epistemic_status"] == "contradiction"
        }
        covered_contradiction_ids: set[str] = set()
        for clm in dossier_claims:
            if clm.get("epistemic_status") == "contradiction":
                covered_contradiction_ids.update(clm.get("supporting_evidence_ids") or [])
                covered_contradiction_ids.update(clm.get("contradicting_evidence_ids") or [])
        dropped_contradictions = sorted(admitted_contradiction_ids - covered_contradiction_ids)
        if dropped_contradictions:
            raise ValueError(
                f"Pinned decision_context.json drops admitted contradiction evidence: {dropped_contradictions}"
            )
    else:
        for idx, ev in enumerate(admitted_evidence):
            status = ev["epistemic_status"]
            if status == "contradiction":
                dossier_claims.append(
                    {
                        "claim_id": f"CLM-OBS-{idx + 1:04d}",
                        "statement": ev["claim_text"],
                        "epistemic_status": "contradiction",
                        "supporting_evidence_ids": [ev["evidence_id"]],
                        "contradicting_evidence_ids": [ev["evidence_id"]],
                    }
                )
            else:
                dossier_claims.append(
                    {
                        "claim_id": f"CLM-OBS-{idx + 1:04d}",
                        "statement": ev["claim_text"],
                        "epistemic_status": status,
                        "supporting_evidence_ids": [ev["evidence_id"]],
                        "contradicting_evidence_ids": [],
                    }
                )

    options_considered = (
        list(ctx["options_considered"])
        if "options_considered" in ctx and ctx["options_considered"] is not None
        else [
            {
                "option_id": "OPT-OBSERVABLE-BASELINE",
                "summary": f"Operate strictly on observable evidence admitted as of {as_of_utc}.",
                "selected": True,
                "rejection_reason": None,
            }
        ]
    )
    constraints = (
        list(ctx["constraints"])
        if "constraints" in ctx and ctx["constraints"] is not None
        else [
            f"All claims restricted to observable artifacts at or before {as_of_utc}.",
            "Hidden truth and post-cutoff records excluded from observable reasoning.",
        ]
    )
    unknowns = (
        list(ctx["unknowns"])
        if "unknowns" in ctx and ctx["unknowns"] is not None
        else [f"Post-cutoff outcomes after {as_of_utc} are unavailable as of cutoff."]
    )

    dossier = build_observable_decision_dossier(
        dossier_id=str(ctx.get("dossier_id") or f"DOSSIER-{cutoff_slug.upper()}-{role_scope}"),
        decision_id=str(ctx.get("decision_id") or f"DEC-{cutoff_slug.upper()}"),
        title=str(ctx.get("title") or f"Observable Cutoff Decision Dossier ({cutoff_slug})"),
        role_scope=role_scope,
        cutoff_at=as_of_utc,
        source_classification="synthetic",
        evidence_items=observable_evidence_items,
        claims=dossier_claims,
        options_considered=options_considered,
        constraints=constraints,
        unknowns=unknowns,
        synthetic_provenance=provenance,
        schemas_dir=schemas_dir,
    )

    # 4. Evaluate answering claims against observable + optional external blind-reference items.
    if answer_claims is not None:
        if not all(isinstance(c, Mapping) for c in answer_claims):
            raise ValueError("Every entry in answer_claims must be a JSON object")
        scored_claims = [dict(c) for c in answer_claims]
        answer_source = "caller_supplied"
    else:
        scored_claims = []
        for idx, clm in enumerate(dossier["claims"]):
            cited = list(
                dict.fromkeys(
                    list(clm.get("supporting_evidence_ids") or [])
                    + list(clm.get("contradicting_evidence_ids") or [])
                )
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

    scoring_corpus = list(observable_evidence_items) + [dict(item) for item in reference_evidence_items]
    rubric = evaluate_blind_answer(
        answer_claims=scored_claims,
        observable_dossier=dossier,
        all_evidence_items=scoring_corpus,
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
        "artifact_digests": artifact_digests,
        "total_evidence_items": len(observable_evidence_items),
        "admitted_evidence_count": len(admitted_evidence),
        "dataset_id": dataset_manifest["dataset_id"],
        "dataset_manifest_sha256": _canonical_sha256(dataset_manifest),
        "dossier_id": dossier["dossier_id"],
        "dossier_sha256": _canonical_sha256(dossier),
        "scored_claims_sha256": _canonical_sha256(scored_claims),
        "forbidden_tokens_count": len([t for t in hidden_forbidden_tokens if t.strip()]),
        "cutoff_integrity_violations": cutoff_integrity_violations,
        "rubric": rubric,
        "passed": passed,
    }
    report["report_sha256"] = _canonical_sha256(report)
    return report
