"""Tests for the evidence of a pinned world bundle (property WM2-PROJ-04).

No reader sees a document before it was ingested or without a grant for every system it draws on,
and a bundle that is not byte for byte the pinned one is never read. The bundle here is made up in
this file: three documents, three evidence items and one decision. The shared cases in
fixtures/world_bundle/parity_vectors.json are the publisher's own, copied without a change.
"""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable

from pipelines import world_bundle
from pipelines import world_bundle_consumer as consumer
from pipelines.context_engine import REPO_ROOT, filter_observable_evidence_as_of
from pipelines.world_bundle import (
    ACCESS, ARTIFACTS, DOSSIERS, EVIDENCE, LOCKFILE, WORKFORCE,
    EvidenceWorld, NotAllowed, Reader, answer, open_evidence_world, pinned_digest,
)

VECTORS = REPO_ROOT / "fixtures" / "world_bundle" / "parity_vectors.json"
Refused = consumer.BundleRefused
PROVENANCE = {"scenario_id": "example", "seed": 1, "generator_version": "1", "release_version": "1"}
CHEMIST, CLERK, NOBODY = Reader("P-1", ("Chemist",)), Reader("P-2", ("Clerk",)), Reader("P-3", ())
START, END = "2026-01-01T06:00:00.000000Z", "2026-06-30T06:00:00.000000Z"


def day(number: int, clock: str = "12:00:00.000000") -> str:
    return f"2026-03-{number:02}T{clock}Z"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def grant(number: int, role: str, resource: str, **changes: Any) -> dict[str, Any]:
    return {
        "record_kind": "ACCESS_GRANT", "grant_id": f"G-{number}", "principal": {"kind": "ROLE", "id": role},
        "action": "READ", "resource": resource, "channel": "workspace", "effect": "ALLOW",
        "valid_from_utc": START, "valid_until_utc": None, "recorded_at_utc": START, "revocation": None,
        "issuer_role": "Steward", "provenance_class": "SYNTHETIC", **changes,
    }


class Example:
    """A small world. A test changes its parts and then writes or builds it."""

    def __init__(self) -> None:
        self.texts = {"D-1": "Sulfur is 11 ppm.", "D-2": "The invoice is open.", "D-3": "Sulfur is 9 ppm."}
        # D-3 was delivered 30 seconds before noon of day 5 and ingested 30 seconds after it.
        self.arrived = {"D-1": (day(2), day(2, "12:01:00.000000")), "D-2": (day(3), day(3, "12:01:00.000000")),
                        "D-3": (day(5, "11:59:30.000000"), day(5, "12:00:30.000000"))}
        self.resources = {"D-1": ["lab"], "D-2": ["finance", "lab"], "D-3": ["lab"]}
        self.decisions = {"DEC-1": ["lab"]}
        self.grants = [grant(1, "Chemist", "lab"), grant(2, "Clerk", "lab"), grant(3, "Clerk", "finance")]
        self.artifacts = [self._artifact(name) for name in self.texts]
        self.evidence = [self._item(name) for name in self.texts]
        self.dossiers = [self._dossier()]

    def _artifact(self, name: str) -> dict[str, Any]:
        raw, (delivered, ingested) = self.texts[name].encode(), self.arrived[name]
        return {
            "artifact": {
                "schema_version": "1.0.0", "artifact_id": name, "artifact_type": "note", "media_type": "text/plain",
                "uri": f"example://{name}", "sha256": sha(raw), "byte_size": len(raw), "source_classification": "development",
                "access_tier": "observable", "created_at": day(1), "synthetic_provenance": PROVENANCE},
            "file_format": "txt",
            "lifecycle": {
                "authored_at_utc": day(1), "effective_from_utc": day(1), "effective_to_utc": None, "recorded_at_utc": day(1),
                "published_at_utc": day(1), "delivered_at_utc": delivered, "ingested_at_utc": ingested},
        }

    def _item(self, name: str) -> dict[str, Any]:
        text, clocks = self.texts[name], self._artifact(name)["lifecycle"]
        return {
            "evidence": {
                "schema_version": "1.0.0", "evidence_id": f"{name}-E1", "artifact_id": name, "claim_text": text,
                "source_classification": "development", "epistemic_status": "inference", "source_system": "example",
                "locator": {"locator_kind": "section", "reference": "all", "excerpt_sha256": sha(text.encode())}, "entity_refs": [],
                "timestamps": {clock: clocks[f"{clock}_utc"] for clock in world_bundle.SHARED_CLOCKS},
                "synthetic_provenance": PROVENANCE},
            "span": {"start": 0, "end": len(text)},
        }

    def _dossier(self) -> dict[str, Any]:
        def claim(number: int, cited: str) -> dict[str, Any]:
            return {"claim_id": f"C-{number}", "statement": f"{cited} says so.", "epistemic_status": "inference",
                    "supporting_evidence_ids": [f"{cited}-E1"], "contradicting_evidence_ids": []}

        return {
            "schema_version": "1.0.0", "dossier_id": "DOS-1", "decision_id": "DEC-1", "dossier_visibility": "observable_as_of",
            "title": "What had arrived", "role_scope": "example", "cutoff_at": day(4), "source_classification": "development",
            "options_considered": [{"option_id": "O-1", "summary": "Release", "selected": True, "rejection_reason": None}],
            "claims": [claim(1, "D-1"), claim(2, "D-2")], "constraints": [], "unknowns": [],
            "outcome_summary": None, "synthetic_provenance": PROVENANCE,
        }

    def files(self) -> dict[str, bytes]:
        def lines(rows: list[Any]) -> bytes:
            return b"".join(json.dumps(row).encode() + b"\n" for row in rows)

        blobs = {f"documents/sha256/{sha(raw)[:2]}/{sha(raw)}": raw for raw in (text.encode() for text in self.texts.values())}
        return {
            ACCESS: json.dumps({"documents": self.resources, "decisions": self.decisions}).encode(),
            ARTIFACTS: lines(self.artifacts), EVIDENCE: lines(self.evidence), DOSSIERS: lines(self.dossiers),
            WORKFORCE: json.dumps({"access_grants": self.grants}).encode(), consumer.VECTORS: VECTORS.read_bytes(), **blobs,
        }


def write_bundle(folder: Path, files: dict[str, bytes], **header: Any) -> str:
    """Write a complete bundle the way the publisher does, and return the digest of its manifest."""
    shutil.rmtree(folder, ignore_errors=True)
    for path, data in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(data)

    def part(name: str) -> dict[str, Any]:
        held = [path for path in files if name in path.split("/")]
        if held:
            return {"state": "INCLUDED", "files": held}
        return {"state": "NOT_ESTABLISHED", "reason": "The example has none."}

    manifest = json.dumps({
        **dict.fromkeys(consumer.HEADER, "example"),
        "schema_version": consumer.MANIFEST_VERSION, "observable_cutoff": END, "splits": ["development"],
        "slices": {name: part(name) for name in consumer.SLICES},
        "files": [{"path": path, "bytes": len(data), "sha256": sha(data)} for path, data in files.items()], **header,
    }).encode()
    (folder / consumer.MANIFEST).write_bytes(manifest)
    return sha(manifest)


class BundleCase(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name) / "bundle"
        self.example = Example()

    def publish(self, **header: Any) -> str:
        return write_bundle(self.folder, self.example.files(), **header)

    def open(self, **header: Any) -> EvidenceWorld:
        return open_evidence_world(self.folder, self.publish(**header))


class OpenTest(BundleCase):
    def test_a_sound_bundle_is_opened(self) -> None:
        world = self.open()
        world.check_passages()
        self.assertEqual((len(world.documents), len(world.evidence), len(world.dossiers)), (3, 3, 1))

    def test_one_changed_byte_is_refused(self) -> None:
        for path in (ARTIFACTS, f"documents/sha256/{sha(b'Sulfur is 11 ppm.')[:2]}/{sha(b'Sulfur is 11 ppm.')}"):
            digest = self.publish()
            data = bytearray((self.folder / path).read_bytes())
            data[len(data) // 2] ^= 1
            (self.folder / path).write_bytes(data)
            with self.subTest(path), self.assertRaisesRegex(Refused, "has changed"):
                open_evidence_world(self.folder, digest)

    def test_a_manifest_that_is_not_the_pinned_one_is_refused(self) -> None:
        digest = self.publish()
        self.publish(world_version="another")
        with self.assertRaisesRegex(Refused, "has the SHA-256"):
            open_evidence_world(self.folder, digest)

    def test_a_missing_or_an_added_file_is_refused(self) -> None:
        digest = self.publish()
        (self.folder / "added.json").write_text("{}")
        with self.assertRaisesRegex(Refused, "added.json"):
            open_evidence_world(self.folder, digest)
        digest = self.publish()
        (self.folder / DOSSIERS).unlink()
        with self.assertRaisesRegex(Refused, "dossiers.jsonl"):
            open_evidence_world(self.folder, digest)

    def test_a_forbidden_word_is_refused(self) -> None:
        for word in consumer.OBSERVABLE_ONLY_FORBIDDEN_TOKENS:
            self.example = Example()
            self.example.artifacts[0]["title"] = f"see {word}"
            with self.subTest(word), self.assertRaises(Refused):
                self.open()

    def test_the_months_that_are_kept_back_are_refused(self) -> None:
        with self.assertRaisesRegex(Refused, "evaluation flag"):
            self.open(splits=["development", consumer.HOLDOUT])

    def test_a_part_that_is_not_there_is_named(self) -> None:
        for path in (ACCESS, ARTIFACTS, EVIDENCE, DOSSIERS, WORKFORCE, consumer.VECTORS):
            files = self.example.files()
            del files[path]
            with self.subTest(path), self.assertRaisesRegex(Refused, Path(path).name):
                open_evidence_world(self.folder, write_bundle(self.folder, files))

    def test_every_shared_case_is_answered_as_the_publisher_wrote_it(self) -> None:
        self.assertEqual(consumer.vector_problems(json.loads(VECTORS.read_bytes()), answer), [])

    def test_a_case_of_the_wrong_shape_gets_the_answer_of_the_publisher(self) -> None:
        cases = {case["kind"]: case for case in json.loads(VECTORS.read_bytes())["cases"] if case["expected"] in (consumer.VISIBLE, consumer.ALLOW)}
        role = cases["access"]["given"]["roles"][0]
        one_letter = json.loads(json.dumps(cases["access"]["given"]["grants"]).replace(json.dumps(role), '"A"'))
        for kind, changes, expected in (
            *(("visibility", {"cutoff_utc": cutoff}, consumer.REFUSED) for cutoff in (None, 5, "2026-07-05", "2026-07-05T12:00:00Z")),
            *(("access", {"roles": roles}, consumer.DENY) for roles in (None, 5, role, {role: 1}, [None])),
            ("access", {"roles": ["A"], "grants": one_letter}, consumer.ALLOW),
            ("access", {"roles": "A", "grants": one_letter}, consumer.DENY),
        ):
            case = {**cases[kind], "given": {**cases[kind]["given"], **changes}}
            with self.subTest(kind=kind, **changes):
                self.assertEqual((answer(case), consumer.answer(case)), (expected, expected))

    def test_a_bundle_with_a_case_that_this_reader_fails_is_refused(self) -> None:
        files = self.example.files()
        vectors = json.loads(files[consumer.VECTORS])
        next(case for case in vectors["cases"] if case["kind"] == "cents")["expected"] = -1
        files[consumer.VECTORS] = json.dumps(vectors).encode()
        with self.assertRaisesRegex(Refused, "shared case"):
            open_evidence_world(self.folder, write_bundle(self.folder, files))


class ReaderTest(BundleCase):
    def test_a_document_counts_from_the_moment_it_was_ingested(self) -> None:
        world = self.open()
        noon = day(5)
        self.assertEqual(world.visibility("D-3", noon), consumer.DELIVERED_NOT_INGESTED)
        self.assertNotIn("D-3", world.readable_documents(CHEMIST, noon))
        self.assertNotIn("D-3-E1", [item["evidence_id"] for item in world.readable_evidence(CHEMIST, noon)])
        ingested = world.documents["D-3"].clocks["ingested_at_utc"]
        self.assertIn("D-3", world.readable_documents(CHEMIST, ingested))
        self.assertEqual(world.documents["D-3"].clocks["delivered_at_utc"], day(5, "11:59:30.000000"))

    def test_the_older_filter_of_this_repository_uses_the_same_moment(self) -> None:
        items = [row["evidence"] for row in self.example.evidence]
        for cutoff in (day(5), day(5, "12:00:29.999999"), day(5, "12:00:30.000000")):
            world = self.open()
            admitted = {item["evidence_id"] for item in filter_observable_evidence_as_of(items, cutoff_at=cutoff)}
            with self.subTest(cutoff):
                self.assertEqual(admitted, {item["evidence_id"] for item in world.readable_evidence(CLERK, cutoff)})

    def test_a_reader_needs_every_system_of_a_document(self) -> None:
        world = self.open()
        self.assertEqual(world.readable_documents(CHEMIST, END), ["D-1", "D-3"])
        self.assertEqual(world.readable_documents(CLERK, END), ["D-1", "D-2", "D-3"])
        self.assertEqual(world.readable_documents(NOBODY, END), [])

    def test_a_document_without_a_system_is_open_to_nobody(self) -> None:
        self.example.resources["D-1"] = []
        self.assertNotIn("D-1", self.open().readable_documents(CLERK, END))

    def test_a_grant_counts_only_while_it_is_in_force(self) -> None:
        revoked = {"recorded_at_utc": day(10), "effective_at_utc": day(9)}
        for words, changes, allowed, denied in (
            ("revoked", {"revocation": revoked}, day(9), day(10)),
            ("expired", {"valid_until_utc": day(10)}, day(9), day(10)),
            ("recorded later than it begins", {"recorded_at_utc": day(10)}, day(10), day(9)),
        ):
            self.example.grants = [grant(1, "Chemist", "lab", **changes)]
            world = self.open()
            with self.subTest(words):
                self.assertTrue(world.may_read(CHEMIST, "D-1", allowed))
                self.assertFalse(world.may_read(CHEMIST, "D-1", denied))

    def test_a_denial_wins(self) -> None:
        self.example.grants.append(grant(4, "Chemist", "lab", effect="DENY"))
        self.assertEqual(self.open().readable_documents(CHEMIST, END), [])

    def test_a_cutoff_that_is_no_instant_is_an_error(self) -> None:
        world = self.open()
        for wrong in ("2026-03-05", "2026-03-05T12:00:00Z", None):
            with self.subTest(wrong), self.assertRaises(ValueError):
                world.visibility("D-1", wrong)


class DossierTest(BundleCase):
    def test_a_claim_that_the_reader_may_not_see_is_left_out_and_named(self) -> None:
        world = self.open()
        view = world.dossier_for(CHEMIST, "DEC-1")
        self.assertEqual([claim["claim_id"] for claim in view.dossier["claims"]], ["C-1"])
        self.assertEqual(view.withheld, ("C-2",))
        self.assertNotIn("D-2", json.dumps(view.dossier))
        self.assertEqual(world.dossier_for(CLERK, "DEC-1").withheld, ())
        self.assertEqual(len(world.dossiers["DEC-1"]["claims"]), 2)

    def test_a_reader_without_the_system_of_the_decision_sees_nothing_of_it(self) -> None:
        with self.assertRaises(NotAllowed):
            self.open().dossier_for(NOBODY, "DEC-1")
        self.example.decisions["DEC-1"] = ["finance"]
        with self.assertRaises(NotAllowed):
            self.open().dossier_for(CHEMIST, "DEC-1")


class RefusedRecordTest(BundleCase):
    """A bundle whose records do not agree is refused, whatever its digests say."""

    def refuse(self, words: str, change: Callable[[Example], Any]) -> None:
        self.example = Example()
        change(self.example)
        with self.subTest(words), self.assertRaisesRegex(Refused, words):
            self.open()

    def test_an_evidence_item_that_does_not_fit_its_document(self) -> None:
        def item(part: str, value: Any) -> Callable[[Example], Any]:
            return lambda example: example.evidence[0]["evidence"].__setitem__(part, value)

        def clock(name: str, value: Any) -> Callable[[Example], Any]:
            return lambda example: example.evidence[0]["evidence"]["timestamps"].__setitem__(name, value)

        self.refuse("not the one that was hashed", item("claim_text", "Sulfur is 11 ppm"))
        self.refuse("shorter or longer", lambda example: example.evidence[0]["span"].__setitem__("end", 99))
        self.refuse("document that is not there", item("artifact_id", "D-9"))
        self.refuse("another classification", item("source_classification", "validation"))
        self.refuse("a contradiction", item("epistemic_status", "contradiction"))
        self.refuse("does not fit evidence-item", item("epistemic_status", "guess"))
        self.refuse("other clocks", clock("ingested_at", day(1)))
        self.refuse("there twice", lambda example: example.evidence.append(copy.deepcopy(example.evidence[0])))

    def test_a_document_that_does_not_fit_its_file(self) -> None:
        def artifact(part: str, value: Any) -> Callable[[Example], Any]:
            return lambda example: example.artifacts[0]["artifact"].__setitem__(part, value)

        def clock(name: str, value: Any) -> Callable[[Example], Any]:
            return lambda example: example.artifacts[0]["lifecycle"].__setitem__(name, value)

        self.refuse("not the ones that the document names", artifact("byte_size", 3))
        self.refuse("file is not in the bundle", artifact("sha256", "0" * 64))
        self.refuse("not observable", lambda example: example.artifacts[0]["artifact"].update(
            source_classification="hidden", access_tier="restricted_hidden"))
        self.refuse("unknown format", lambda example: example.artifacts[0].__setitem__("file_format", "doc"))
        self.refuse("before it was delivered", clock("delivered_at_utc", day(3)))
        self.refuse("after the cutoff of the bundle", clock("ingested_at_utc", "2026-07-01T06:00:00.000000Z"))
        self.refuse("no UTC instant", clock("ingested_at_utc", None))
        self.refuse("name different documents", lambda example: example.resources.pop("D-1"))

    def test_a_dossier_that_tells_too_much(self) -> None:
        def dossier(part: str, value: Any) -> Callable[[Example], Any]:
            return lambda example: example.dossiers[0].__setitem__(part, value)

        def claim(part: str, value: Any) -> Callable[[Example], Any]:
            return lambda example: example.dossiers[0]["claims"][0].__setitem__(part, value)

        self.refuse("had not arrived by its cutoff", claim("supporting_evidence_ids", ["D-3-E1"]))
        self.refuse("which is not there", claim("supporting_evidence_ids", ["D-9-E1"]))
        self.refuse("a contradiction", claim("contradicting_evidence_ids", ["D-2-E1"]))
        self.refuse("does not fit decision-dossier", dossier("claims", []))
        self.refuse("after the cutoff of the bundle", dossier("cutoff_at", "2026-07-01T06:00:00.000000Z"))
        self.refuse("no UTC instant", dossier("cutoff_at", "2026-03-04T12:00:00Z"))
        self.refuse("name different decisions", lambda example: example.decisions.clear())

    def test_a_record_of_another_shape(self) -> None:
        self.refuse("another shape", lambda example: example.artifacts[0].pop("lifecycle"))
        self.refuse("another shape", lambda example: example.evidence[0].pop("span"))
        self.refuse("another shape", lambda example: example.evidence.append([]))

    def test_an_access_rule_of_another_shape(self) -> None:
        for wrong in ({"lab": "yes"}, "lab", [1], None):
            self.refuse("D-1: its systems are no list of names", lambda example: example.resources.__setitem__("D-1", wrong))
            self.refuse("DEC-1: its systems are no list of names", lambda example: example.decisions.__setitem__("DEC-1", wrong))
        self.refuse("the access grants are no list", lambda example: setattr(example, "grants", {"G-1": {}}))
        for wrong in ("G-1", {}, {"principal": "Chemist"}, {"principal": {"kind": "ROLE"}}):
            self.refuse("does not say to whom", lambda example: example.grants.append(wrong))

    def test_a_document_that_cannot_be_read(self) -> None:
        self.example.artifacts[0]["file_format"] = "json"
        with self.assertRaisesRegex(Refused, "D-1 is no readable json file"):
            self.open().check_passages()

    def test_a_passage_that_its_document_does_not_hold(self) -> None:
        text = "Sulfur is 12 ppm."
        self.example.evidence[0]["evidence"].update(claim_text=text)
        self.example.evidence[0]["evidence"]["locator"]["excerpt_sha256"] = sha(text.encode())
        world = self.open()
        with self.assertRaisesRegex(Refused, "D-1-E1 quotes a text"):
            world.check_passages()


class LockfileTest(unittest.TestCase):
    def lock(self, **changes: Any) -> Path:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        path = Path(holder.name) / "lock.json"
        path.write_text(json.dumps({**json.loads(LOCKFILE.read_bytes()), **changes}))
        return path

    def test_the_committed_lockfile_is_sound(self) -> None:
        lock = json.loads(LOCKFILE.read_bytes())
        if lock["expected_manifest_sha256"] is None:
            self.assertIsNone(lock["bundle_version"])
            with self.assertRaisesRegex(Refused, "no bundle is pinned"):
                pinned_digest()
        else:
            self.assertRegex(pinned_digest(), r"\A[0-9a-f]{64}\Z")

    def test_a_pinned_digest_is_returned(self) -> None:
        self.assertEqual(pinned_digest(self.lock(expected_manifest_sha256="a" * 64)), "a" * 64)

    def test_a_changed_copy_of_the_reader_is_refused(self) -> None:
        with self.assertRaisesRegex(Refused, "not the copy"):
            pinned_digest(self.lock(consumer_sha256="0" * 64))

    def test_another_format_is_refused(self) -> None:
        for changes in ({"schema_version": "world-bundle-lock/2"}, {"extra": 1}):
            with self.subTest(changes), self.assertRaisesRegex(Refused, "world-bundle-lock/1"):
                pinned_digest(self.lock(**changes))


class CommandTest(BundleCase):
    def run_command(self, digest: str, *more: str) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, "scripts/open_world_bundle.py", str(self.folder), "--sha256", digest, *more]
        return subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8")

    def test_the_command_counts_what_each_role_may_read(self) -> None:
        done = self.run_command(self.publish())
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(json.loads(done.stdout)["documents_that_a_holder_of_the_role_may_read"], {"Chemist": 2, "Clerk": 3})

    def test_the_command_can_keep_what_it_read_to_itself(self) -> None:
        done = self.run_command(self.publish(), "--check-only")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout, "accepted: every file, record, shared case and quoted passage was checked\n")
        self.example.texts["D-1"] = "Sulfur is 12 ppm."
        self.example.artifacts[0] = self.example._artifact("D-1")
        done = self.run_command(self.publish(), "--check-only")
        self.assertEqual((done.returncode, done.stdout), (1, ""))

    def test_the_command_says_why_it_refuses(self) -> None:
        self.publish()
        done = self.run_command("0" * 64)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("refused:", done.stderr)


class CopiedDataTest(unittest.TestCase):
    def test_the_reader_names_nothing_of_the_publisher(self) -> None:
        for name in ("pipelines/world_bundle.py", "pipelines/document_text.py", "scripts/open_world_bundle.py"):
            text = (REPO_ROOT / name).read_text(encoding="utf-8")
            for word in ("PPC", "Pearland", "lims", "DOC-"):
                self.assertNotIn(word, text, name)

    def test_no_bundle_is_committed(self) -> None:
        self.assertEqual({path.name for path in LOCKFILE.parent.iterdir()}, {"README.md", "lock.json", "parity_vectors.json"})


if __name__ == "__main__":
    unittest.main()
