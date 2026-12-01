#!/usr/bin/env python3
"""CLI runner evaluating cutoff-scoped observable bundles via ECE context engine & blind rubric."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipelines.bundle_runner import evaluate_observable_bundle  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Verify a cutoff-scoped observable export bundle, assemble an ECE DecisionDossier, "
            "and score answering claims with the blind provenance and anti-leak rubric."
        )
    )
    parser.add_argument("--bundle-dir", type=Path, required=True, help="Observable cutoff directory.")
    parser.add_argument("--role-scope", default="PLANNER", help="Target role scope for the dossier.")
    parser.add_argument(
        "--answer-claims",
        type=Path,
        default=None,
        help="Optional JSON file containing a list of structured answering-agent claims.",
    )
    parser.add_argument(
        "--hidden-location",
        default="evaluation/hidden",
        help="Restricted hidden-truth URI prefix enforced by DatasetManifest isolation.",
    )
    parser.add_argument(
        "--forbidden-token",
        action="append",
        default=[],
        help="Forbidden hidden-truth token or canary (repeatable).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output path to write the canonical JSON evaluation report.",
    )
    args = parser.parse_args(argv)

    claims: list[dict[str, Any]] | None = None
    if args.answer_claims is not None:
        raw_claims = json.loads(args.answer_claims.read_text(encoding="utf-8"))
        if not isinstance(raw_claims, list):
            print("ERROR: --answer-claims JSON file must contain a list", file=sys.stderr)
            return 2
        claims = raw_claims

    try:
        report = evaluate_observable_bundle(
            args.bundle_dir,
            role_scope=args.role_scope,
            answer_claims=claims,
            hidden_location=args.hidden_location,
            hidden_forbidden_tokens=args.forbidden_token,
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    rubric = report["rubric"]
    print(
        f"ECE bundle eval: passed={report['passed']} cutoff={report['cutoff_slug']} "
        f"admitted={report['admitted_evidence_count']}/{report['total_evidence_items']} "
        f"provenance={rubric['claim_provenance_rate']} "
        f"temporal_leaks={rubric['temporal_leak_count']} "
        f"hidden_leaks={rubric['hidden_truth_leak_count']} "
        f"sha256={report['report_sha256']}"
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
