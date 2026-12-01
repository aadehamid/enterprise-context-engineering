"""End-to-end tests for ECE observable bundle CLI runner (pipelines/bundle_runner.py)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from pipelines.bundle_runner import evaluate_observable_bundle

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
    epm_fixture = {
        "schema_version": "2.0.0",
        "as_of_utc": as_of_utc,
        "cutoff_slug": cutoff_slug,
        "provenance_class": "DERIVED",
        "row_count": len(rows),
        "kpis": rows,
    }
    epm_path = bundle_dir / "epm_kpi_fixture.json"
    epm_bytes = (json.dumps(epm_fixture, indent=2, sort_keys=True) + "\n").encode("utf-8")
    epm_path.write_bytes(epm_bytes)

    artifacts: dict[str, dict] = {
        "epm_kpi_fixture.json": {
            "relative_path": f"observable/cutoffs/{cutoff_slug}/epm_kpi_fixture.json",
            "bytes": len(epm_bytes),
            "sha256": hashlib.sha256(epm_bytes).hexdigest(),
        }
    }
    if extra_text_payload is not None:
        note_path = bundle_dir / "operator_note.csv"
        note_bytes = extra_text_payload.encode("utf-8")
        note_path.write_bytes(note_bytes)
        artifacts["operator_note.csv"] = {
            "relative_path": f"observable/cutoffs/{cutoff_slug}/operator_note.csv",
            "bytes": len(note_bytes),
            "sha256": hashlib.sha256(note_bytes).hexdigest(),
        }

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

    if extra_evidence is not None:
        (bundle_dir / "evidence_items.json").write_text(
            json.dumps(extra_evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if decision_context is not None:
        (bundle_dir / "decision_context.json").write_text(
            json.dumps(decision_context, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return bundle_dir


class TestBundleRunner(unittest.TestCase):
    def test_clean_cutoff_bundle_passes_api_and_cli_with_deterministic_digest(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ece-bundle-clean-") as td:
            bdir = _write_synthetic_cutoff_bundle(Path(td))
            report = evaluate_observable_bundle(
                bdir,
                role_scope="PLANNER",
                hidden_forbidden_tokens=["CANARY-HIDDEN-999"],
            )
            self.assertTrue(report["passed"])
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

    def test_tampered_sha256_and_path_traversal_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ece-bundle-tamper-") as td:
            bdir = _write_synthetic_cutoff_bundle(Path(td))
            # Mutate epm_kpi_fixture.json bytes after manifest digest was written.
            epm = bdir / "epm_kpi_fixture.json"
            epm.write_text(epm.read_text(encoding="utf-8") + " ", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Byte size mismatch|SHA-256 mismatch"):
                evaluate_observable_bundle(bdir)

            # Path traversal in cutoff_manifest.json relative_path fails closed.
            bdir2 = _write_synthetic_cutoff_bundle(Path(td) / "sub2")
            mpath = bdir2 / "cutoff_manifest.json"
            mdata = json.loads(mpath.read_text(encoding="utf-8"))
            mdata["artifacts"]["epm_kpi_fixture.json"]["relative_path"] = "../escape/epm.json"
            mpath.write_text(json.dumps(mdata), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unsafe relative_path"):
                evaluate_observable_bundle(bdir2)

    def test_post_cutoff_kpi_row_and_hidden_canary_leak_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ece-bundle-leaks-") as td:
            # 1. Post-cutoff KPI row inside observable cutoff bundle triggers integrity violation.
            bdir_future = _write_synthetic_cutoff_bundle(
                Path(td) / "future",
                kpi_rows=[
                    {
                        "kpi_id": "KPI-OK",
                        "entity_id": "PLANT-LSC-1",
                        "value": 10.0,
                        "unit": "USD/bbl",
                        "release_id": "REL-OK",
                        "effective_at_utc": "2026-08-25T10:00:00Z",
                        "recorded_at_utc": "2026-08-25T10:05:00Z",
                        "published_at_utc": "2026-08-25T10:10:00Z",
                        "delivered_at_utc": "2026-08-25T10:15:00Z",
                    },
                    {
                        "kpi_id": "KPI-FUTURE",
                        "entity_id": "PLANT-LSC-1",
                        "value": 99.0,
                        "unit": "USD/bbl",
                        "release_id": "REL-FUTURE",
                        "effective_at_utc": "2026-08-26T10:00:00Z",
                        "recorded_at_utc": "2026-08-26T10:05:00Z",
                        "published_at_utc": "2026-08-26T10:10:00Z",
                        "delivered_at_utc": "2026-08-26T10:15:00Z",
                    },
                ],
            )
            future_report = evaluate_observable_bundle(bdir_future)
            self.assertFalse(future_report["passed"])
            self.assertEqual(future_report["admitted_evidence_count"], 1)
            self.assertEqual(len(future_report["cutoff_integrity_violations"]), 4)

            # 2. Hidden canary token embedded in an observable bundle file fails closed.
            bdir_canary = _write_synthetic_cutoff_bundle(
                Path(td) / "canary",
                extra_text_payload="note\nCANARY-HIDDEN-999 leaked value\n",
            )
            with self.assertRaisesRegex(ValueError, "forbidden hidden token"):
                evaluate_observable_bundle(
                    bdir_canary,
                    hidden_forbidden_tokens=["CANARY-HIDDEN-999"],
                )

            # 3. Caller-supplied answering claims citing a future ID fail via CLI exit code 1.
            claims_file = Path(td) / "bad_claims.json"
            claims_file.write_text(
                json.dumps(
                    [
                        {
                            "claim_id": "ANS-BAD",
                            "statement": "Future release EV-KPI-0001-REL-FUTURE jumped to 99.",
                            "epistemic_status": "direct_evidence",
                            "cited_evidence_ids": ["EV-KPI-0001-REL-FUTURE"],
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
                    str(bdir_future),
                    "--answer-claims",
                    str(claims_file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)


if __name__ == "__main__":
    unittest.main()
