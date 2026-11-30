"""Contract validation and negative-control tests for ECE reusable JSON Schemas."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import validate_contracts  # noqa: E402


class TestECEContractPackage(unittest.TestCase):
    def test_committed_manifest_and_golden_fixtures_pass(self) -> None:
        self.assertEqual(validate_contracts.errors(), [])

    def test_decision_dossier_visibility_hindsight_and_citation_rules(self) -> None:
        dossier = json.loads((ROOT / "fixtures/golden/lsc_decision_dossier.json").read_text(encoding="utf-8"))
        val = validate_contracts.validator_for("schemas/decision-dossier.schema.json")

        # Observable as-of dossier forbids hidden classification.
        bad_hidden = copy.deepcopy(dossier)
        bad_hidden["source_classification"] = "hidden"
        self.assertTrue(list(val.iter_errors(bad_hidden)))

        # Observable as-of dossier forbids post-cutoff outcome hindsight.
        bad_hindsight = copy.deepcopy(dossier)
        bad_hindsight["outcome_summary"] = "Later outcome leaked before cutoff."
        self.assertTrue(list(val.iter_errors(bad_hindsight)))

        # Hidden canonical dossier allows hidden truth and post-decision outcome.
        hidden_canonical = copy.deepcopy(dossier)
        hidden_canonical["dossier_visibility"] = "hidden_canonical"
        hidden_canonical["source_classification"] = "hidden"
        hidden_canonical["hidden_truth_excluded"] = False
        hidden_canonical["outcome_summary"] = "Batch held cleanly with zero customer incident."
        self.assertEqual(list(val.iter_errors(hidden_canonical)), [])

        # Direct evidence claims must cite supporting evidence; contradictions must cite contradicting evidence.
        bad_uncited = copy.deepcopy(dossier)
        bad_uncited["claims"][0]["supporting_evidence_ids"] = []
        self.assertTrue(list(val.iter_errors(bad_uncited)))

        bad_contradiction = copy.deepcopy(dossier)
        bad_contradiction["claims"][1]["epistemic_status"] = "contradiction"
        bad_contradiction["claims"][1]["contradicting_evidence_ids"] = []
        self.assertTrue(list(val.iter_errors(bad_contradiction)))

    def test_datetime_format_validation_is_enforced(self) -> None:
        dossier = json.loads((ROOT / "fixtures/golden/lsc_decision_dossier.json").read_text(encoding="utf-8"))
        dossier["cutoff_at"] = "yesterday"
        val_d = validate_contracts.validator_for("schemas/decision-dossier.schema.json")
        self.assertTrue(list(val_d.iter_errors(dossier)))

        ev = json.loads((ROOT / "fixtures/golden/lsc_evidence_item.json").read_text(encoding="utf-8"))
        ev["timestamps"]["recorded_at"] = "not-a-date"
        val_e = validate_contracts.validator_for("schemas/evidence-item.schema.json")
        self.assertTrue(list(val_e.iter_errors(ev)))

    def test_two_metadata_axes_remain_independent(self) -> None:
        ev = json.loads((ROOT / "fixtures/golden/lsc_evidence_item.json").read_text(encoding="utf-8"))
        val_e = validate_contracts.validator_for("schemas/evidence-item.schema.json")
        ev["source_classification"] = "hidden"
        ev["epistemic_status"] = "inference"
        self.assertEqual(list(val_e.iter_errors(ev)), [])

    def test_artifact_manifest_and_dataset_isolation_guards(self) -> None:
        art = json.loads((ROOT / "fixtures/golden/lsc_artifact_manifest.json").read_text(encoding="utf-8"))
        val = validate_contracts.validator_for("schemas/artifact-manifest.schema.json")

        bad = copy.deepcopy(art)
        bad["source_classification"] = "hidden"
        bad["access_tier"] = "observable"
        self.assertTrue(list(val.iter_errors(bad)))

        good = copy.deepcopy(art)
        good["source_classification"] = "hidden"
        good["access_tier"] = "restricted_hidden"
        self.assertEqual(list(val.iter_errors(good)), [])

        ds = json.loads((ROOT / "fixtures/golden/lsc_dataset_manifest.json").read_text(encoding="utf-8"))
        val_ds = validate_contracts.validator_for("schemas/dataset-manifest.schema.json")
        bad_ds = copy.deepcopy(ds)
        bad_ds["hidden_truth_isolation"]["scan_findings_count"] = 1
        self.assertTrue(list(val_ds.iter_errors(bad_ds)))

        # Cross-field check: hidden artifact pointing under observable/ must fail.
        leaky_ds = copy.deepcopy(ds)
        leaky_art = copy.deepcopy(good)
        leaky_art["uri"] = "observable/lsc-mvp-001/leaked_hidden.json"
        leaky_ds["artifacts"].append(leaky_art)
        errs = validate_contracts.validate_dataset_isolation(leaky_ds)
        self.assertTrue(any("must live under" in e for e in errs), errs)

    def test_tampered_manifest_digest_or_release_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_manifest = Path(tmp) / "manifest.json"
            data = json.loads(validate_contracts.MANIFEST_PATH.read_text(encoding="utf-8"))
            data["schemas"][0]["sha256"] = "0" * 64
            copy_manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            errs = validate_contracts.errors(manifest_path=copy_manifest)
            self.assertTrue(any("SHA-256" in e for e in errs), errs)

            bad_rel = Path(tmp) / "bad_rel.json"
            data = json.loads(validate_contracts.MANIFEST_PATH.read_text(encoding="utf-8"))
            data["contract_release"] = "ece-contracts-v9.9.9"
            bad_rel.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            errs = validate_contracts.errors(manifest_path=bad_rel)
            self.assertTrue(any("contract_release" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
