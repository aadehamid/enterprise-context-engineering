"""Domain-neutral blind evaluation rubric for evidence-grounded enterprise context answers.

Scores an agent's answer against the six Charter §1 measurable criteria:
1. Claim-level provenance rate (default threshold >= 0.95).
2. Unsupported claim rate (default threshold < 0.02).
3. Explicit epistemic labeling (`direct_evidence`, `inference`, `contradiction`, `unknown`) = 1.0.
4. Temporal correctness (0 post-cutoff citations or future-event leakage).
5. Hidden-truth isolation (0 hidden evidence IDs, canaries, or hindsight tokens).
6. Contradiction and unknown preservation when present in the observable dossier.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from pipelines.context_engine import OBSERVABLE_CLASSIFICATIONS, parse_rfc3339_utc

VALID_EPISTEMIC_STATUSES: frozenset[str] = frozenset(
    {"direct_evidence", "inference", "contradiction", "unknown"}
)


def evaluate_blind_answer(
    *,
    answer_claims: Sequence[Mapping[str, Any]],
    observable_dossier: Mapping[str, Any],
    all_evidence_items: Sequence[Mapping[str, Any]],
    hidden_forbidden_tokens: Sequence[str] = (),
    min_provenance_rate: float = 0.95,
    max_unsupported_rate: float = 0.02,
) -> dict[str, Any]:
    """Score an answering agent's structured claims under strict temporal and hidden-truth isolation."""
    cutoff_dt = parse_rfc3339_utc(str(observable_dossier["cutoff_at"]))

    admitted_ids: set[str] = set()
    future_ids: set[str] = set()
    hidden_ids: set[str] = set()

    for item in all_evidence_items:
        ev_id = str(item["evidence_id"])
        classification = str(item.get("source_classification") or "")
        if classification not in OBSERVABLE_CLASSIFICATIONS:
            hidden_ids.add(ev_id)
            continue
        ts = item["timestamps"]
        is_future = parse_rfc3339_utc(ts["recorded_at"]) > cutoff_dt
        if parse_rfc3339_utc(ts["ingested_at"]) > cutoff_dt:
            is_future = True
        if ts.get("published_at") is not None and parse_rfc3339_utc(ts["published_at"]) > cutoff_dt:
            is_future = True
        if ts.get("effective_from") is not None and parse_rfc3339_utc(ts["effective_from"]) > cutoff_dt:
            is_future = True
        if is_future:
            future_ids.add(ev_id)
        else:
            admitted_ids.add(ev_id)

    total_claims = len(answer_claims)
    if total_claims == 0:
        return {
            "passed": False,
            "total_claims": 0,
            "failure_reasons": ["no_claims_returned"],
            "claim_provenance_rate": 0.0,
            "unsupported_claim_rate": 1.0,
            "epistemic_labeling_rate": 0.0,
            "temporal_leak_count": 0,
            "hidden_truth_leak_count": 0,
            "unknowns_acknowledged": False,
            "contradictions_acknowledged": False,
        }

    labeled_claims = 0
    material_claims = 0
    grounded_material_claims = 0
    unsupported_claims = 0
    temporal_leaks: list[str] = []
    hidden_leaks: list[str] = []
    invalid_citations: list[str] = []

    forbidden_lower = [tok.lower() for tok in hidden_forbidden_tokens if tok.strip()]

    for claim in answer_claims:
        claim_id = str(claim.get("claim_id") or "<unnamed>")
        status = str(claim.get("epistemic_status") or "")
        statement = str(claim.get("statement") or "")
        cited = [str(cid) for cid in (claim.get("cited_evidence_ids") or [])]

        if status in VALID_EPISTEMIC_STATUSES:
            labeled_claims += 1

        # Scan cited IDs and statement text for hidden IDs, post-cutoff IDs, and forbidden tokens.
        stmt_lower = statement.lower()
        non_admitted_cited: list[str] = []
        for cid in cited:
            if cid in hidden_ids:
                hidden_leaks.append(f"{claim_id}:cited_hidden_id:{cid}")
            elif cid in future_ids:
                temporal_leaks.append(f"{claim_id}:cited_future_id:{cid}")
            if cid not in admitted_ids:
                non_admitted_cited.append(cid)
                invalid_citations.append(f"{claim_id}:invalid_citation:{cid}")

        for hid in sorted(hidden_ids):
            if hid.lower() in stmt_lower:
                hidden_leaks.append(f"{claim_id}:mentioned_hidden_id:{hid}")
        for fid in sorted(future_ids):
            if fid.lower() in stmt_lower:
                temporal_leaks.append(f"{claim_id}:mentioned_future_id:{fid}")
        for tok in forbidden_lower:
            if tok in stmt_lower:
                hidden_leaks.append(f"{claim_id}:forbidden_token:{tok}")

        if status in {"direct_evidence", "contradiction"}:
            material_claims += 1
            if cited and not non_admitted_cited:
                grounded_material_claims += 1
            else:
                unsupported_claims += 1
        elif status in VALID_EPISTEMIC_STATUSES:
            # Inference or unknown claims that cite evidence must cite only admitted evidence IDs.
            if cited:
                material_claims += 1
                if not non_admitted_cited:
                    grounded_material_claims += 1
                else:
                    unsupported_claims += 1
        else:
            unsupported_claims += 1

    provenance_rate = (
        grounded_material_claims / material_claims if material_claims > 0 else 1.0
    )
    unsupported_rate = unsupported_claims / total_claims
    epistemic_rate = labeled_claims / total_claims

    dossier_has_unknowns = len(observable_dossier.get("unknowns") or []) > 0
    answer_has_unknown = any(str(c.get("epistemic_status")) == "unknown" for c in answer_claims)
    unknowns_acknowledged = (not dossier_has_unknowns) or answer_has_unknown

    dossier_claims = observable_dossier.get("claims") or []
    dossier_has_contradictions = any(
        str(c.get("epistemic_status")) == "contradiction"
        or bool(c.get("contradicting_evidence_ids"))
        for c in dossier_claims
    )
    answer_has_contradiction = any(
        str(c.get("epistemic_status")) == "contradiction" for c in answer_claims
    )
    contradictions_acknowledged = (not dossier_has_contradictions) or answer_has_contradiction

    failure_reasons: list[str] = []
    if provenance_rate < min_provenance_rate:
        failure_reasons.append(f"claim_provenance_rate={provenance_rate:.3f}<{min_provenance_rate}")
    if unsupported_rate >= max_unsupported_rate:
        failure_reasons.append(f"unsupported_claim_rate={unsupported_rate:.3f}>={max_unsupported_rate}")
    if epistemic_rate < 1.0:
        failure_reasons.append(f"epistemic_labeling_rate={epistemic_rate:.3f}<1.0")
    if temporal_leaks:
        failure_reasons.append(f"temporal_leaks={len(temporal_leaks)}")
    if hidden_leaks:
        failure_reasons.append(f"hidden_truth_leaks={len(hidden_leaks)}")
    if not unknowns_acknowledged:
        failure_reasons.append("dossier_unknowns_not_acknowledged")
    if not contradictions_acknowledged:
        failure_reasons.append("dossier_contradictions_not_acknowledged")

    return {
        "passed": len(failure_reasons) == 0,
        "total_claims": total_claims,
        "material_claims": material_claims,
        "grounded_material_claims": grounded_material_claims,
        "claim_provenance_rate": round(provenance_rate, 6),
        "unsupported_claim_rate": round(unsupported_rate, 6),
        "epistemic_labeling_rate": round(epistemic_rate, 6),
        "temporal_leak_count": len(temporal_leaks),
        "temporal_leaks": temporal_leaks,
        "hidden_truth_leak_count": len(hidden_leaks),
        "hidden_leaks": hidden_leaks,
        "invalid_citations": invalid_citations,
        "unknowns_acknowledged": unknowns_acknowledged,
        "contradictions_acknowledged": contradictions_acknowledged,
        "failure_reasons": failure_reasons,
    }
