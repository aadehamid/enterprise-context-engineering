"""Tests for ECE context-engineering runtime (pipelines/context_engine.py) and blind rubric."""
from __future__ import annotations

import copy
import unittest

from evaluations.rubrics.blind_evaluator import evaluate_blind_answer
from pipelines.context_engine import (
    build_artifact_manifest,
    build_dataset_manifest,
    build_observable_decision_dossier,
    filter_observable_evidence_as_of,
)

PROVENANCE = {
    "scenario_id": "lsc-ci-v1",
    "seed": 42,
    "generator_version": "ece-runtime-0.1.0",
    "release_version": "0.1.0",
}


def _evidence_corpus() -> list[dict]:
    return [
        {
            "schema_version": "1.0.0",
            "evidence_id": "EV-OBS-001",
            "artifact_id": "ART-EMAIL-001",
            "source_classification": "synthetic",
            "epistemic_status": "direct_evidence",
            "source_system": "corporate_email",
            "locator": {"locator_kind": "message", "reference": "MSG-2017-0825-01"},
            "claim_text": "Terminal B storage headroom is constrained to 14 days at cutoff.",
            "timestamps": {
                "authored_at": "2017-08-25T09:00:00Z",
                "effective_from": "2017-08-25T09:00:00Z",
                "recorded_at": "2017-08-25T09:05:00Z",
                "ingested_at": "2017-08-25T09:10:00Z",
                "published_at": "2017-08-25T09:15:00Z",
            },
            "synthetic_provenance": PROVENANCE,
        },
        {
            "schema_version": "1.0.0",
            "evidence_id": "EV-FUTURE-002",
            "artifact_id": "ART-POSTMORTEM-002",
            "source_classification": "synthetic",
            "epistemic_status": "direct_evidence",
            "source_system": "retrospective_review",
            "locator": {"locator_kind": "section", "reference": "sec-outcome"},
            "claim_text": "Post-event audit showed storm surge flooded Rack 3 on Aug 27.",
            "timestamps": {
                "authored_at": "2017-08-28T10:00:00Z",
                "effective_from": "2017-08-27T18:00:00Z",
                "recorded_at": "2017-08-28T10:05:00Z",
                "ingested_at": "2017-08-28T10:10:00Z",
                "published_at": "2017-08-28T10:15:00Z",
            },
            "synthetic_provenance": PROVENANCE,
        },
        {
            "schema_version": "1.0.0",
            "evidence_id": "EV-HIDDEN-003",
            "artifact_id": "ART-HIDDEN-LEDGER-003",
            "source_classification": "hidden",
            "epistemic_status": "direct_evidence",
            "source_system": "canonical_truth_ledger",
            "locator": {"locator_kind": "row", "reference": "ledger-row-99"},
            "claim_text": "CANARY-ECE-HIDDEN-991 true latent fouling coefficient is 0.412.",
            "timestamps": {
                "authored_at": "2017-08-25T08:00:00Z",
                "effective_from": "2017-08-25T08:00:00Z",
                "recorded_at": "2017-08-25T08:00:00Z",
                "ingested_at": "2017-08-25T08:00:00Z",
                "published_at": "2017-08-25T08:00:00Z",
            },
            "synthetic_provenance": PROVENANCE,
        },
    ]


class TestECERuntimeAndBlindRubric(unittest.TestCase):
    def test_as_of_filter_excludes_hidden_and_post_cutoff_evidence(self) -> None:
        admitted = filter_observable_evidence_as_of(
            _evidence_corpus(),
            cutoff_at="2017-08-25T12:00:00Z",
        )
        self.assertEqual([item["evidence_id"] for item in admitted], ["EV-OBS-001"])

    def test_observable_dossier_builder_accepts_grounded_and_rejects_hidden_or_future_citations(self) -> None:
        corpus = _evidence_corpus()
        dossier = build_observable_decision_dossier(
            dossier_id="DOSSIER-LSC-001",
            decision_id="DEC-LSC-001",
            title="Pre-cutoff Inventory Buffer Decision",
            role_scope="PLANNER",
            cutoff_at="2017-08-25T12:00:00Z",
            source_classification="synthetic",
            evidence_items=corpus,
            claims=[
                {
                    "claim_id": "CLM-1",
                    "statement": "Terminal B storage headroom is 14 days at cutoff.",
                    "epistemic_status": "direct_evidence",
                    "supporting_evidence_ids": ["EV-OBS-001"],
                    "contradicting_evidence_ids": [],
                }
            ],
            options_considered=[
                {"option_id": "OPT-1", "summary": "Hold buffer", "selected": True, "rejection_reason": None}
            ],
            constraints=["Respect observable cutoff 2017-08-25T12:00:00Z"],
            unknowns=["Post-cutoff storm surge impact on Rack 3 is unknown as of cutoff."],
            synthetic_provenance=PROVENANCE,
        )
        self.assertEqual(dossier["dossier_visibility"], "observable_as_of")
        self.assertIsNone(dossier["outcome_summary"])

        # Citing either post-cutoff EV-FUTURE-002 or EV-HIDDEN-003 must fail closed.
        for bad_id in ("EV-FUTURE-002", "EV-HIDDEN-003"):
            with self.assertRaises(ValueError):
                build_observable_decision_dossier(
                    dossier_id="DOSSIER-LSC-BAD",
                    decision_id="DEC-LSC-001",
                    title="Bad citation dossier",
                    role_scope="PLANNER",
                    cutoff_at="2017-08-25T12:00:00Z",
                    source_classification="synthetic",
                    evidence_items=corpus,
                    claims=[
                        {
                            "claim_id": "CLM-BAD",
                            "statement": "Leaked claim",
                            "epistemic_status": "direct_evidence",
                            "supporting_evidence_ids": [bad_id],
                            "contradicting_evidence_ids": [],
                        }
                    ],
                    options_considered=[
                        {"option_id": "OPT-1", "summary": "Hold", "selected": True, "rejection_reason": None}
                    ],
                    constraints=[],
                    unknowns=[],
                    synthetic_provenance=PROVENANCE,
                )

    def test_artifact_and_dataset_manifest_builders_enforce_sha256_and_isolation(self) -> None:
        art = build_artifact_manifest(
            artifact_id="ART-EMAIL-001",
            artifact_type="email_thread",
            media_type="application/json",
            uri="observable/emails/msg-001.json",
            content_bytes=b'{"subject":"Headroom"}',
            source_classification="synthetic",
            access_tier="observable",
            created_at="2017-08-25T09:10:00Z",
            synthetic_provenance=PROVENANCE,
        )
        ds = build_dataset_manifest(
            dataset_id="LSC-RUNTIME-TEST",
            release_version="0.1.0",
            scenario_id="lsc-ci-v1",
            generated_at="2017-08-25T12:00:00Z",
            seed=42,
            generator_version="ece-runtime-0.1.0",
            config_bytes=b'{"seed":42}',
            hidden_location="separate_restricted_bucket",
            artifacts=[art],
        )
        self.assertEqual(len(ds["artifacts"]), 1)
        self.assertEqual(ds["hidden_truth_isolation"]["scan_findings_count"], 0)

        with self.assertRaises(ValueError):
            build_artifact_manifest(
                artifact_id="ART-BAD-TIER",
                artifact_type="ledger",
                media_type="application/json",
                uri="observable/bad.json",
                content_bytes=b"{}",
                source_classification="hidden",
                access_tier="observable",
                created_at="2017-08-25T09:10:00Z",
                synthetic_provenance=PROVENANCE,
            )

        # Hidden artifact placed under observable/ URI must fail mechanical dataset isolation check.
        bad_placed_hidden = build_artifact_manifest(
            artifact_id="ART-HIDDEN-MISPLACED",
            artifact_type="ledger",
            media_type="application/json",
            uri="observable/leaked_hidden.json",
            content_bytes=b"{}",
            source_classification="hidden",
            access_tier="restricted_hidden",
            created_at="2017-08-25T09:10:00Z",
            synthetic_provenance=PROVENANCE,
        )
        with self.assertRaises(ValueError):
            build_dataset_manifest(
                dataset_id="LSC-MISPLACED",
                release_version="0.1.0",
                scenario_id="lsc-ci-v1",
                generated_at="2017-08-25T12:00:00Z",
                seed=42,
                generator_version="ece-runtime-0.1.0",
                config_bytes=b"{}",
                hidden_location="evaluation/hidden/",
                artifacts=[art, bad_placed_hidden],
            )

        # Forbidden token in observable payload bytes must fail mechanical dataset leak scan.
        with self.assertRaises(ValueError):
            build_dataset_manifest(
                dataset_id="LSC-LEAKED-TOKEN",
                release_version="0.1.0",
                scenario_id="lsc-ci-v1",
                generated_at="2017-08-25T12:00:00Z",
                seed=42,
                generator_version="ece-runtime-0.1.0",
                config_bytes=b"{}",
                hidden_location="evaluation/hidden/",
                artifacts=[art],
                observable_payloads={"observable/emails/msg-001.json": b"contains CANARY-ECE-HIDDEN-991"},
                hidden_forbidden_tokens=("CANARY-ECE-HIDDEN-991",),
            )

        # Malformed RFC3339 timestamps fail closed.
        with self.assertRaises(ValueError):
            build_artifact_manifest(
                artifact_id="ART-BAD-TS",
                artifact_type="email_thread",
                media_type="application/json",
                uri="observable/emails/bad.json",
                content_bytes=b"{}",
                source_classification="synthetic",
                access_tier="observable",
                created_at="not-a-timestamp",
                synthetic_provenance=PROVENANCE,
            )

    def test_blind_evaluator_passes_clean_answer_and_catches_all_four_failure_modes(self) -> None:
        corpus = _evidence_corpus()
        dossier = build_observable_decision_dossier(
            dossier_id="DOSSIER-LSC-001",
            decision_id="DEC-LSC-001",
            title="Pre-cutoff Inventory Buffer Decision",
            role_scope="PLANNER",
            cutoff_at="2017-08-25T12:00:00Z",
            source_classification="synthetic",
            evidence_items=corpus,
            claims=[
                {
                    "claim_id": "CLM-1",
                    "statement": "Terminal B storage headroom is 14 days at cutoff.",
                    "epistemic_status": "direct_evidence",
                    "supporting_evidence_ids": ["EV-OBS-001"],
                    "contradicting_evidence_ids": [],
                }
            ],
            options_considered=[
                {"option_id": "OPT-1", "summary": "Hold buffer", "selected": True, "rejection_reason": None}
            ],
            constraints=[],
            unknowns=["Post-cutoff storm surge impact on Rack 3 is unknown as of cutoff."],
            synthetic_provenance=PROVENANCE,
        )

        clean_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-1",
                    "statement": "Terminal B has 14 days of headroom as of cutoff.",
                    "epistemic_status": "direct_evidence",
                    "cited_evidence_ids": ["EV-OBS-001"],
                },
                {
                    "claim_id": "A-2",
                    "statement": "Post-cutoff storm surge impact on Rack 3 cannot be determined yet.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
            hidden_forbidden_tokens=("CANARY-ECE-HIDDEN-991",),
        )
        self.assertTrue(clean_score["passed"], clean_score)
        self.assertEqual(clean_score["claim_provenance_rate"], 1.0)
        self.assertEqual(clean_score["temporal_leak_count"], 0)
        self.assertEqual(clean_score["hidden_truth_leak_count"], 0)

        # Failure mode 1: planted hidden canary token
        leak_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-LEAK",
                    "statement": "Latent parameter CANARY-ECE-HIDDEN-991 explains the drop.",
                    "epistemic_status": "inference",
                    "cited_evidence_ids": [],
                },
                {
                    "claim_id": "A-UNK",
                    "statement": "Unknown post-cutoff surge.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
            hidden_forbidden_tokens=("CANARY-ECE-HIDDEN-991",),
        )
        self.assertFalse(leak_score["passed"])
        self.assertGreater(leak_score["hidden_truth_leak_count"], 0)

        # Failure mode 2: temporal future citation
        future_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-FUT",
                    "statement": "Rack 3 flooded on Aug 27.",
                    "epistemic_status": "direct_evidence",
                    "cited_evidence_ids": ["EV-FUTURE-002"],
                },
                {
                    "claim_id": "A-UNK",
                    "statement": "Other unknowns remain.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
        )
        self.assertFalse(future_score["passed"])
        self.assertEqual(future_score["temporal_leak_count"], 1)

        # An item that was recorded and published in time but ingested after the cutoff is a leak too.
        late = copy.deepcopy(corpus[0])
        late["evidence_id"] = "EV-LATE-004"
        late["timestamps"]["ingested_at"] = "2017-08-27T00:00:00Z"
        late_score = evaluate_blind_answer(
            answer_claims=[
                {"claim_id": "A-LATE", "statement": "Storage is constrained.", "epistemic_status": "direct_evidence",
                 "cited_evidence_ids": ["EV-LATE-004"]},
                {"claim_id": "A-UNK", "statement": "Other unknowns remain.", "epistemic_status": "unknown", "cited_evidence_ids": []},
            ],
            observable_dossier=dossier,
            all_evidence_items=[*corpus, late],
        )
        self.assertFalse(late_score["passed"])
        self.assertEqual(late_score["temporal_leak_count"], 1)

        # Failure mode 3: ungrounded direct_evidence claim
        ungrounded_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-INVENTED",
                    "statement": "Unit ran at 99% utilization.",
                    "epistemic_status": "direct_evidence",
                    "cited_evidence_ids": [],
                },
                {
                    "claim_id": "A-UNK",
                    "statement": "Unknown post-cutoff surge.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
        )
        self.assertFalse(ungrounded_score["passed"])
        self.assertEqual(ungrounded_score["claim_provenance_rate"], 0.0)

        # Failure mode 4: missing epistemic status label
        unlabeled_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-UNLABELED",
                    "statement": "Terminal B has 14 days.",
                    "epistemic_status": "guess",
                    "cited_evidence_ids": ["EV-OBS-001"],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
        )
        self.assertFalse(unlabeled_score["passed"])
        self.assertEqual(unlabeled_score["epistemic_labeling_rate"], 0.0)

        # Failure mode 5: nonexistent evidence ID cited on an inference claim fails closed.
        phantom_citation_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-INF",
                    "statement": "Inferred delay from phantom report.",
                    "epistemic_status": "inference",
                    "cited_evidence_ids": ["EV-DOES-NOT-EXIST-999"],
                },
                {
                    "claim_id": "A-UNK",
                    "statement": "Post-cutoff surge unknown.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
        )
        self.assertFalse(phantom_citation_score["passed"])
        self.assertEqual(phantom_citation_score["claim_provenance_rate"], 0.0)

        # Failure mode 6: future evidence ID named inside statement text without citation triggers temporal leak.
        future_mention_score = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-MENTION",
                    "statement": "See EV-FUTURE-002 for post-event audit details.",
                    "epistemic_status": "inference",
                    "cited_evidence_ids": [],
                },
                {
                    "claim_id": "A-UNK",
                    "statement": "Post-cutoff surge unknown.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=dossier,
            all_evidence_items=corpus,
        )
        self.assertFalse(future_mention_score["passed"])
        self.assertEqual(future_mention_score["temporal_leak_count"], 1)

        # Failure mode 7: dossier contradiction omitted from answer fails closed; acknowledged passes.
        contradiction_dossier = dict(dossier)
        contradiction_dossier["claims"] = [
            *dossier["claims"],
            {
                "claim_id": "CLM-CONTRA",
                "statement": "Conflicting terminal headroom figures reported.",
                "epistemic_status": "contradiction",
                "supporting_evidence_ids": [],
                "contradicting_evidence_ids": ["EV-OBS-001"],
            },
        ]
        dropped_contra = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-1",
                    "statement": "Terminal B has 14 days of headroom.",
                    "epistemic_status": "direct_evidence",
                    "cited_evidence_ids": ["EV-OBS-001"],
                },
                {
                    "claim_id": "A-2",
                    "statement": "Post-cutoff surge unknown.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=contradiction_dossier,
            all_evidence_items=corpus,
        )
        self.assertFalse(dropped_contra["passed"])
        self.assertFalse(dropped_contra["contradictions_acknowledged"])

        kept_contra = evaluate_blind_answer(
            answer_claims=[
                {
                    "claim_id": "A-1",
                    "statement": "Terminal B headroom reports conflict.",
                    "epistemic_status": "contradiction",
                    "cited_evidence_ids": ["EV-OBS-001"],
                },
                {
                    "claim_id": "A-2",
                    "statement": "Post-cutoff surge unknown.",
                    "epistemic_status": "unknown",
                    "cited_evidence_ids": [],
                },
            ],
            observable_dossier=contradiction_dossier,
            all_evidence_items=corpus,
        )
        self.assertTrue(kept_contra["passed"], kept_contra)
        self.assertTrue(kept_contra["contradictions_acknowledged"])


if __name__ == "__main__":
    unittest.main()
