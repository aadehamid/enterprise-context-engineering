#!/usr/bin/env python3
"""Check a downloaded world bundle, and count what each role may read.

Usage: open_world_bundle.py FOLDER [--sha256 DIGEST] [--check-only]
The digest comes from fixtures/world_bundle/lock.json. Pass one only to try a new bundle.
--check-only prints nothing of what the bundle holds, for a log that others may read.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipelines.world_bundle import Reader, open_evidence_world  # noqa: E402
from pipelines.world_bundle_consumer import BundleRefused  # noqa: E402


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check a world bundle and count what each role may read.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--sha256", help="the digest of the manifest, to try a bundle that is not pinned")
    parser.add_argument("--check-only", action="store_true", help="print only that the bundle was accepted")
    given = parser.parse_args(arguments)
    try:
        world = open_evidence_world(given.folder, given.sha256)
        world.check_passages()
    except (BundleRefused, OSError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    if given.check_only:
        print("accepted: every file, record, shared case and quoted passage was checked")
        return 0
    roles = sorted({grant["principal"]["id"] for grant in world.grants if grant["principal"]["kind"] == "ROLE"})
    print(json.dumps({
        "cutoff_utc": world.cutoff_utc,
        "documents": len(world.documents), "evidence_items": len(world.evidence), "dossiers": len(world.dossiers),
        "documents_that_a_holder_of_the_role_may_read": {
            role: len(world.readable_documents(Reader("a holder of the role", (role,)), world.cutoff_utc)) for role in roles},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
