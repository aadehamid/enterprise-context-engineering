"""End-to-end tests for ECE observable bundle CLI runner (pipelines/bundle_runner.py)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from pipelines.bundle_runner import _artifact_id_for, evaluate_observable_bundle

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_PATH = REPO_ROOT / "scripts" / "run_bundle_eval.py"


def _write_synthetic_cutoff_bundle(
    root: Path,
    *,
    as_of_utc: str = "2026-08-25T12:00:00Z",
    cutoff_slug: str = "lsc-cutoff-01",
    kpi_rows: list[dict] | None = None,
    extra_evidence: list[dict] | None = None,
    decision_context: dict | None = None,
    extra_text_payload: str | None = None,
) -> Path:
    bundle_dir = root / "observable" / "cutoffs" / cutoff_slug
    bundle_dir.mkdir(parents=True, exist_ok=True)

    rows = (
        kpi_rows
        if kpi_rows is not None
        else [
            {
                "kpi_id": "KPI-MARGIN-01",
                "entity_id": "PLANT-LSC-1",
                "value": 12.45,
                "unit": "USD/bbl",
                "release_id": "REL-001",
                "effective_at_utc": "2026-08-25T10:00:00Z",
                "recorded_at_utc": "2026-08-25T10:05:00Z",
                "published_at_utc": "2026-08-25T10:10:00Z",
                "delivered_at_utc": "2026-08-25T10:15:00Z",
            },
            {
                "kpi_id": "KPI-UTIL-02",
                "entity_id": "PLANT-LSC-1",
                "value": 91.2,
                "unit": "pct",
                "release_id": "REL-002",
                "effective_at_utc": "2026-08-25T11:00:00Z",
                "recorded_at_utc": "2026-08-25T11:05:00Z",
                "published_at_utc": "2026-08-25T11:10:00Z",
                "delivered_at_utc": "2026-08-25T11:15:00Z",
            },
        ]
    )
    artifacts: dict[str, dict] = {}

    def _pin(fname: str, payload_bytes: bytes) -> None:
        (bundle_dir / fname).write_bytes(payload_bytes)
        artifacts[fname] = {
            "relative_path": f"observable/cutoffs/{cutoff_slug}/{fname}",
            "bytes": len(payload_bytes),
            "sha256": hashlib.sha256(payload_bytes).hexdigest(),
        }

    epm_fixture = {
        "schema_version": "2.0.0",
        "as_of_utc": as_of_utc,
        "cutoff_slug": cutoff_slug,
        "provenance_class": "DERIVED",
        "row_count": len(rows),
        "kpis": rows,
    }
    _pin("epm_kpi_fixture.json", (json.dumps(epm_fixture, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    if extra_text_payload is not None:
        _pin("operator_note.csv", extra_text_payload.encode("utf-8"))
    if extra_evidence is not None:
        _pin("evidence_items.json", (json.dumps(extra_evidence, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    if decision_context is not None:
        _pin("decision_context.json", (json.dumps(decision_context, indent=2, sort_keys=True) + "\n").encode("utf-8"))

    manifest = {
        "schema_version": "2.0.0",
        "as_of_utc": as_of_utc,
        "cutoff_slug": cutoff_slug,
        "kpi_facts_count": len(rows),
        "artifacts": artifacts,
    }
    (bundle_dir / "cutoff_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return bundle_dir


class TestBundleRunner(unittest.TestCase):
    def test_clean_cutoff_bundle_passes_api_and_cli_and_digest_tracks_content(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ece-bundle-clean-") as td:
            bdir = _write_synthetic_cutoff_bundle(Path(td) / "b1")
            bdir_diff = _write_synthetic_cutoff_bundle(
                Path(td) / "b2",
                kpi_rows=[
                    {
                        "kpi_id": "KPI-MARGIN-01",
                        "entity_id": "PLANT-LSC-1",
                        "value": 99.99,
                        "unit": "USD/bbl",
                        "release_id": "REL-001",
                        "effective_at_utc": "2026-08-25T10:00:00Z",
                        "recorded_at_utc": "2026-08-25T10:05:00Z",
                        "published_at_utc": "2026-08-25T10:10:00Z",
                        "delivered_at_utc": "2026-08-25T10:15:00Z",
                    }
                ],
            )
            report = evaluate_observable_bundle(
                bdir,
                role_scope="PLANNER",
                hidden_forbidden_tokens=["CANARY-HIDDEN-999"],
            )
            report_diff = evaluate_observable_bundle(bdir_diff, role_scope="PLANNER")
            self.assertTrue(report["passed"])
            self.assertNotEqual(report["report_sha256"], report_diff["report_sha256"])
            self.assertEqual(report["admitted_evidence_count"], 2)
            self.assertEqual(report["cutoff_integrity_violations"], [])
            self.assertEqual(report["rubric"]["claim_provenance_rate"], 1.0)
            self.assertEqual(report["rubric"]["temporal_leak_count"], 0)
            self.assertEqual(report["rubric"]["hidden_truth_leak_count"], 0)

            out_json = Path(td) / "report.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(CLI_PATH),
                    "--bundle-dir",
                    str(bdir),
                    "--role-scope",
                    "PLANNER",
                    "--forbidden-token",
                    "CANARY-HIDDEN-999",
                    "--output",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            cli_report = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(cli_report["report_sha256"], report["report_sha256"])

    def test_tampered_sha256_unlisted_files_symlinks_and_path_traversal_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ece-bundle-tamper-") as td:
            # 1. Same-length byte flip specifically exercises SHA-256 verification (not just size).
            bdir = _write_synthetic_cutoff_bundle(Path(td) / "sha")
            epm = bdir / "epm_kpi_fixture.json"
            text = epm.read_text(encoding="utf-8")
            epm.write_text(text.replace("12.45", "12.46"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                evaluate_observable_bundle(bdir)

            # 2. Unlisted file anywhere (including nested subdir) fails closed.
            bdir2 = _write_synthetic_cutoff_bundle(Path(td) / "unlisted")
            (bdir2 / "sub").mkdir()
            (bdir2 / "sub" / "rogue.txt").write_text("CANARY-HIDDEN-999", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unlisted files"):
                evaluate_observable_bundle(bdir2, hidden_forbidden_tokens=["CANARY-HIDDEN-999"])

            # 3. Symlink inside nested subdir fails closed.
            bdir3 = _write_synthetic_cutoff_bundle(Path(td) / "sym")
            (bdir3 / "sub").mkdir()
            os.symlink(bdir3 / "cutoff_manifest.json", bdir3 / "sub" / "link.json")
            with self.assertRaisesRegex(ValueError, "Symlink file forbidden"):
                evaluate_observable_bundle(bdir3)

            # 4. Path traversal in cutoff_manifest.json relative_path fails closed.
            bdir4 = _write_synthetic_cutoff_bundle(Path(td) / "trav")
            mpath = bdir4 / "cutoff_manifest.json"
            mdata = json.loads(mpath.read_text(encoding="utf-8"))
            mdata["artifacts"]["epm_kpi_fixture.json"]["relative_path"] = "../escape/epm.json"
            mpath.write_text(json.dumps(mdata), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unsafe or duplicate relative_path"):
                evaluate_observable_bundle(bdir4)

            # 5. Bundle stored under hidden_location fails closed.
            bdir_hidden = _write_synthetic_cutoff_bundle(Path(td) / "evaluation" / "hidden")
            with self.assertRaisesRegex(ValueError, "must not reside inside hidden_location"):
                evaluate_observable_bundle(bdir_hidden, hidden_location="evaluation/hidden")

            # 6. Observable artifact URI equal to hidden_location root (and with // collapse) fails closed.
            for hidden_uri in ("evaluation/hidden", "evaluation//hidden", "evaluation//hidden/secret.json"):
                bdir_hidden_uri = _write_synthetic_cutoff_bundle(
                    Path(td) / f"hidden_uri_{abs(hash(hidden_uri))}"
                )
                mpath_hu = bdir_hidden_uri / "cutoff_manifest.json"
                mdata_hu = json.loads(mpath_hu.read_text(encoding="utf-8"))
                mdata_hu["artifacts"]["epm_kpi_fixture.json"]["relative_path"] = hidden_uri
                mpath_hu.write_text(json.dumps(mdata_hu), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "overlaps hidden_location"):
                    evaluate_observable_bundle(bdir_hidden_uri, hidden_location="evaluation/hidden")

            # 7. Distinct filenames that flatten identically produce distinct artifact IDs.
            self.assertNotEqual(_artifact_id_for("a_b.json"), _artifact_id_for("a-b.json"))
            self.assertNotEqual(_artifact_id_for("a/b.json"), _artifact_id_for("a.b.json"))

    def test_missing_timestamps_post_cutoff_and_isolated_future_citation_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ece-bundle-leaks-") as td:
            # 1. KPI row missing required timestamps fails closed with integrity violations.
            bdir_missing_ts = _write_synthetic_cutoff_bundle(
                Path(td) / "missing_ts",
                kpi_rows=[{"kpi_id": "KPI-NO-TS", "entity_id": "PLANT-LSC-1", "value": 5.0, "unit": "pct"}],
            )
            missing_report = evaluate_observable_bundle(bdir_missing_ts)
            self.assertFalse(missing_report["passed"])
            self.assertEqual(len(missing_report["cutoff_integrity_violations"]), 4)

            # 2. Hidden canary token in manifest-verified observable artifact fails closed.
            bdir_canary = _write_synthetic_cutoff_bundle(
                Path(td) / "canary",
                extra_text_payload="note\nCANARY-HIDDEN-999 leaked value\n",
            )
            with self.assertRaisesRegex(ValueError, "forbidden hidden token"):
                evaluate_observable_bundle(bdir_canary, hidden_forbidden_tokens=["CANARY-HIDDEN-999"])

            # 2b. Mixed-case JSON Unicode-escaped canary (\u0043anary-hidden-999) fails closed case-insensitively!
            bdir_escaped = _write_synthetic_cutoff_bundle(Path(td) / "escaped_canary")
            epm_esc = bdir_escaped / "epm_kpi_fixture.json"
            epm_text = epm_esc.read_text(encoding="utf-8")
            injected = epm_text.replace('"row_count": 2,', '"analyst_note": "\\u0043anary-hidden-999",\n  "row_count": 2,')
            self.assertNotIn("canary-hidden-999", injected.lower())
            raw_injected = injected.encode("utf-8")
            epm_esc.write_bytes(raw_injected)
            mpath_esc = bdir_escaped / "cutoff_manifest.json"
            mdata_esc = json.loads(mpath_esc.read_text(encoding="utf-8"))
            mdata_esc["artifacts"]["epm_kpi_fixture.json"]["bytes"] = len(raw_injected)
            mdata_esc["artifacts"]["epm_kpi_fixture.json"]["sha256"] = hashlib.sha256(raw_injected).hexdigest()
            mpath_esc.write_text(json.dumps(mdata_esc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "forbidden hidden token"):
                evaluate_observable_bundle(bdir_escaped, hidden_forbidden_tokens=["CANARY-HIDDEN-999"])

            # 3. Clean bundle (passes on its own) FAILS via CLI when caller answer cites external future ID.
            bdir_clean = _write_synthetic_cutoff_bundle(Path(td) / "clean_for_blind")
            self.assertTrue(evaluate_observable_bundle(bdir_clean)["passed"])

            ref_ev_file = Path(td) / "ref_evidence.json"
            ref_ev_file.write_text(
                json.dumps(
                    [
                        {
                            "schema_version": "1.0.0",
                            "evidence_id": "EV-FUTURE-900",
                            "artifact_id": "ART-FUTURE",
                            "source_classification": "synthetic",
                            "epistemic_status": "direct_evidence",
                            "source_system": "post_event_audit",
                            "locator": {"locator_kind": "row", "reference": "audit#1"},
                            "claim_text": "Post-cutoff audit reading.",
                            "timestamps": {
                                "authored_at": "2026-08-26T10:00:00Z",
                                "effective_from": "2026-08-26T10:00:00Z",
                                "recorded_at": "2026-08-26T10:05:00Z",
                                "ingested_at": "2026-08-26T10:10:00Z",
                                "published_at": "2026-08-26T10:15:00Z",
                            },
                            "synthetic_provenance": {
                                "scenario_id": "lsc-cutoff-01",
                                "seed": 1,
                                "generator_version": "test-1.0.0",
                                "release_version": "1.0.0",
                            },
                        }
                    ]
                ),
                encoding="utf-8",
            )
            bad_claims_file = Path(td) / "bad_claims.json"
            bad_claims_file.write_text(
                json.dumps(
                    [
                        {
                            "claim_id": "ANS-BAD",
                            "statement": "Citing future audit EV-FUTURE-900.",
                            "epistemic_status": "direct_evidence",
                            "cited_evidence_ids": ["EV-FUTURE-900"],
                        }
                    ]
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(CLI_PATH),
                    "--bundle-dir",
                    str(bdir_clean),
                    "--reference-evidence",
                    str(ref_ev_file),
                    "--answer-claims",
                    str(bad_claims_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("temporal_leaks=2", proc.stdout)

    def test_manifest_pinned_contradiction_evidence_item_passes_cleanly(self) -> None:
        contra_item = {
            "schema_version": "1.0.0",
            "evidence_id": "EV-CONTRA-01",
            "artifact_id": _artifact_id_for("evidence_items.json"),
            "source_classification": "synthetic",
            "epistemic_status": "contradiction",
            "source_system": "ops_log",
            "locator": {"locator_kind": "row", "reference": "ops#7"},
            "claim_text": "Shift log contradicts scheduled margin target.",
            "timestamps": {
                "authored_at": "2026-08-25T11:00:00Z",
                "effective_from": "2026-08-25T11:00:00Z",
                "recorded_at": "2026-08-25T11:05:00Z",
                "ingested_at": "2026-08-25T11:10:00Z",
                "published_at": "2026-08-25T11:15:00Z",
            },
            "synthetic_provenance": {
                "scenario_id": "lsc-cutoff-01",
                "seed": 1,
                "generator_version": "test-1.0.0",
                "release_version": "1.0.0",
            },
        }
        with tempfile.TemporaryDirectory(prefix="ece-bundle-contra-") as td:
            bdir = _write_synthetic_cutoff_bundle(Path(td) / "synth", extra_evidence=[contra_item])
            report = evaluate_observable_bundle(bdir)
            self.assertTrue(report["passed"])
            self.assertTrue(report["rubric"]["contradictions_acknowledged"])

            # Pinned decision_context.json that drops admitted contradiction evidence fails closed.
            bdir_drop = _write_synthetic_cutoff_bundle(
                Path(td) / "drop_contra",
                extra_evidence=[contra_item],
                decision_context={
                    "claims": [
                        {
                            "claim_id": "CLM-ONLY-KPI",
                            "statement": "Observable margin KPI reported.",
                            "epistemic_status": "direct_evidence",
                            "supporting_evidence_ids": ["EV-KPI-0000-REL-001"],
                            "contradicting_evidence_ids": [],
                        }
                    ],
                    "unknowns": [],
                },
            )
            with self.assertRaisesRegex(ValueError, "drops admitted contradiction evidence"):
                evaluate_observable_bundle(bdir_drop)

            # Pinned decision_context.json with explicit unknowns=[] is preserved verbatim and passes without unknown claims.
            bdir_no_unk = _write_synthetic_cutoff_bundle(
                Path(td) / "no_unknowns",
                decision_context={
                    "claims": [
                        {
                            "claim_id": "CLM-KPI-1",
                            "statement": "Observable margin KPI equals 12.45 USD/bbl.",
                            "epistemic_status": "direct_evidence",
                            "supporting_evidence_ids": ["EV-KPI-0000-REL-001"],
                            "contradicting_evidence_ids": [],
                        }
                    ],
                    "unknowns": [],
                },
            )
            caller_answer = [
                {
                    "claim_id": "ANS-1",
                    "statement": "Observable margin KPI equals 12.45 USD/bbl.",
                    "epistemic_status": "direct_evidence",
                    "cited_evidence_ids": ["EV-KPI-0000-REL-001"],
                }
            ]
            rep_no_unk = evaluate_observable_bundle(bdir_no_unk, answer_claims=caller_answer)
            self.assertTrue(rep_no_unk["passed"], rep_no_unk["rubric"])


if __name__ == "__main__":
    unittest.main()
