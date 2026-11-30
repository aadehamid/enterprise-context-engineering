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

    def test_decision_dossier_rejects_hidden_classification_and_uncited_direct_evidence(self) -> None:
        dossier = json.loads((ROOT / "fixtures/golden/lsc_decision_dossier.json").read_text(encoding="utf-8"))
        val = validate_contracts.validator_for("schemas/decision-dossier.schema.json")

        # Hidden truth cannot be classified into an observable decision dossier.
        bad_hidden = copy.deepcopy(dossier)
        bad_hidden["source_classification"] = "hidden"
        self.assertTrue(list(val.iter_errors(bad_hidden)))

        # Direct evidence claims must cite at least one supporting evidence item.
        bad_uncited = copy.deepcopy(dossier)
        bad_uncited["claims"][0]["supporting_evidence_ids"] = []
        self.assertTrue(list(val.iter_errors(bad_uncited)))

        # hidden_truth_excluded must remain true.
        bad_excluded = copy.deepcopy(dossier)
        bad_excluded["hidden_truth_excluded"] = False
        self.assertTrue(list(val.iter_errors(bad_excluded)))

    def test_artifact_manifest_forces_hidden_into_restricted_tier(self) -> None:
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

    def test_dataset_manifest_rejects_nonzero_leak_findings(self) -> None:
        ds = json.loads((ROOT / "fixtures/golden/lsc_dataset_manifest.json").read_text(encoding="utf-8"))
        val = validate_contracts.validator_for("schemas/dataset-manifest.schema.json")

        bad = copy.deepcopy(ds)
        bad["hidden_truth_isolation"]["scan_findings_count"] = 1
        self.assertTrue(list(val.iter_errors(bad)))

    def test_tampered_manifest_digest_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_manifest = Path(tmp) / "manifest.json"
            data = json.loads(validate_contracts.MANIFEST_PATH.read_text(encoding="utf-8"))
            data["schemas"][0]["sha256"] = "0" * 64
            copy_manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            errs = validate_contracts.errors(manifest_path=copy_manifest)
            self.assertTrue(any("SHA-256" in e for e in errs), errs)


if __name__ == "__main__":
    unittest.main()
