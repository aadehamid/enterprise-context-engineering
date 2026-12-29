"""Read documents, evidence and dossiers from a pinned bundle of a synthetic world.

A synthetic world can publish a bundle: one folder with a manifest that names every file and its
SHA-256. ``open_evidence_world`` checks the folder against the digest in
``fixtures/world_bundle/lock.json`` and then answers what one reader may see at one instant. This
module holds no name of a company, a role or a system. All of that comes from the bundle.

A reader sees a document only when all of this holds at the cutoff:

* the document had been ingested. ``delivered_at_utc`` alone is not enough, and it stays readable
  so that the time between delivery and ingestion can be checked;
* the reader has READ, by a grant in force, on every system that the document draws on.

Whatever cannot be read or does not agree with the rest of the bundle is refused.

Nothing else in this repository uses this module yet. ``bundle_runner.py`` reads another format.

``world_bundle_consumer.py`` is a verbatim copy of the file that the publisher gives to its
readers. Do not edit it: take a new copy with a new bundle.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from pipelines import world_bundle_consumer as consumer
from pipelines.context_engine import REPO_ROOT, ece_validator
from pipelines.document_text import READERS, UNREADABLE, holds

LOCKFILE = REPO_ROOT / "fixtures" / "world_bundle" / "lock.json"
LOCK_VERSION = "world-bundle-lock/1"
LOCK_KEYS = {"schema_version", "bundle_version", "expected_manifest_sha256", "consumer_sha256", "note"}
ACCESS = "documents/access.json"
ARTIFACTS = "documents/artifacts.jsonl"
EVIDENCE = "documents/evidence.jsonl"
DOSSIERS = "projections/ece_evidence_dossiers/dossiers.jsonl"
WORKFORCE = "projections/workforce_v2/workforce_v2.json"
CHANNEL = "workspace"
READ = "READ"
# The clocks that an evidence item repeats from its document. An item has no delivery clock.
SHARED_CLOCKS = ("authored_at", "effective_from", "effective_to", "recorded_at", "published_at", "ingested_at")
# The dossier contract has a field whose name holds a word that no file of a bundle may hold. It is
# true in every observable dossier, so the publisher leaves it out and the reader adds it.
ADDED_BY_THE_READER = {"hidden_truth_excluded": True}
Row = Mapping[str, Any]


def _refuse(problem: str) -> consumer.BundleRefused:
    return consumer.BundleRefused(problem)


def pinned_digest(lockfile: Path = LOCKFILE) -> str:
    """Return the manifest digest of the bundle that this repository has accepted."""
    lock = consumer.read_json(lockfile.read_bytes())
    if not isinstance(lock, dict) or set(lock) != LOCK_KEYS or lock["schema_version"] != LOCK_VERSION:
        raise _refuse(f"the lockfile is no {LOCK_VERSION}")
    if hashlib.sha256(Path(consumer.__file__).read_bytes()).hexdigest() != lock["consumer_sha256"]:
        raise _refuse("world_bundle_consumer.py is not the copy that the lockfile names")
    if lock["expected_manifest_sha256"] is None:
        raise _refuse(f"no bundle is pinned: {lock['note']}")
    return lock["expected_manifest_sha256"]


class Reader(NamedTuple):
    """Who asks: one person and the names of the roles that the person holds."""

    person: str
    roles: tuple[str, ...]


class Document(NamedTuple):
    """One stored document. ``resources`` are the systems whose data it holds."""

    row: Row
    raw: bytes
    resources: tuple[str, ...]

    @property
    def clocks(self) -> Row:
        return self.row["lifecycle"]


class NotAllowed(PermissionError):
    """The reader may not see this record."""


class DossierView(NamedTuple):
    """A dossier as one reader may see it. ``withheld`` names the claims that were left out."""

    dossier: dict[str, Any]
    withheld: tuple[str, ...]


def _by(rows: Iterable[Row], name: str, what: str) -> dict[str, Row]:
    found: dict[str, Row] = {}
    for row in rows:
        if row[name] in found:
            raise _refuse(f"{what} {row[name]} is there twice")
        found[row[name]] = row
    return found


def _instant(clocks: Row, name: str, whose: str) -> int:
    at = consumer.micros(clocks.get(name))
    if at is None:
        raise _refuse(f"{whose}: {name} is no UTC instant with six decimals")
    return at


def _systems(resources: Any, whose: str) -> tuple[str, ...]:
    if not isinstance(resources, (list, tuple)) or not all(isinstance(name, str) for name in resources):
        raise _refuse(f"{whose}: its systems are no list of names")
    return tuple(resources)


def _check_grant(grant: Any) -> None:
    principal = grant.get("principal") if isinstance(grant, dict) else None
    if not isinstance(principal, dict) or not all(isinstance(principal.get(part), str) for part in ("kind", "id")):
        raise _refuse("an access grant does not say to whom it is given")


def arrival(clocks: Row, cutoff_utc: str) -> str:
    """Say whether a record had been ingested by the cutoff, had only been delivered, or neither.

    A clock that is there and is no UTC instant is ``REFUSED``. It must not pass for a record that never arrived.
    """
    cutoff = consumer.micros(cutoff_utc)
    if cutoff is None:
        raise ValueError("the cutoff is no UTC instant with six decimals")
    delivered, ingested = (consumer.micros(clocks[name]) for name in ("delivered_at_utc", "ingested_at_utc"))
    if (delivered is None) != (clocks["delivered_at_utc"] is None) or (ingested is None) != (clocks["ingested_at_utc"] is None):
        return consumer.REFUSED
    return consumer.visibility(delivered, ingested, cutoff)


def has_grant(grants: Any, reader: Reader, action: str, resources: Sequence[str], channel: str, cutoff_utc: str) -> bool:
    """Say whether grants in force at the cutoff allow the action on every one of the resources."""
    return bool(resources) and all(
        consumer.access(grants, reader.person, list(reader.roles), action, resource, channel, cutoff_utc) == consumer.ALLOW
        for resource in resources)


def answer(case: Row) -> Any:
    """Answer one of the publisher's shared cases with the code that this repository runs."""
    given = case["given"]
    if case["kind"] == "visibility":
        return consumer.REFUSED if consumer.micros(given["cutoff_utc"]) is None else arrival(given, given["cutoff_utc"])
    if case["kind"] == "access":
        if not isinstance(given["roles"], list):  # Otherwise the letters of a text would count as roles.
            return consumer.DENY
        reader = Reader(given["person"], tuple(given["roles"]))
        allowed = has_grant(given["grants"], reader, given["action"], [given["resource"]], given["channel"], given["cutoff_utc"])
        return consumer.ALLOW if allowed else consumer.DENY
    return consumer.answer(case)


class EvidenceWorld:
    """The documents, evidence, dossiers and access grants of one checked bundle."""

    def __init__(
        self,
        documents: Mapping[str, Document],
        evidence: Sequence[Mapping[str, Any]],
        dossiers: Sequence[Row],
        decisions: Mapping[str, Sequence[str]],
        grants: Sequence[Row],
        cutoff_utc: str,
    ) -> None:
        """``decisions`` lists the systems whose reader may see the dossier of each decision."""
        self.documents = dict(documents)
        self.cutoff_utc = cutoff_utc
        if not isinstance(grants, list):
            raise _refuse("the access grants are no list")
        for grant in grants:
            _check_grant(grant)
        self.grants = list(grants)
        for name, document in self.documents.items():
            self._check_document(name, document)
        self.evidence = _by((row["evidence"] for row in evidence), "evidence_id", "the evidence item")
        for row in evidence:
            self._check_evidence(row["evidence"], row["span"])
        self.dossiers = _by(({**row, **ADDED_BY_THE_READER} for row in dossiers), "decision_id", "the dossier of the decision")
        self.decisions = {name: _systems(resources, name) for name, resources in decisions.items()}
        if set(self.decisions) != set(self.dossiers):
            raise _refuse("the dossiers and their access rules name different decisions")
        for dossier in self.dossiers.values():
            self._check_dossier(dossier)

    def _check_document(self, name: str, document: Document) -> None:
        artifact = document.row["artifact"]
        _valid(artifact, "artifact-manifest.schema.json", name)
        if artifact["source_classification"] == "hidden" or artifact["access_tier"] != "observable":
            raise _refuse(f"{name} is not observable")
        if document.row["file_format"] not in READERS:
            raise _refuse(f"{name} has the unknown format {document.row['file_format']!r}")
        if len(document.raw) != artifact["byte_size"] or hashlib.sha256(document.raw).hexdigest() != artifact["sha256"]:
            raise _refuse(f"{name}: the stored bytes are not the ones that the document names")
        delivered, ingested = (_instant(document.clocks, f"{clock}_at_utc", name) for clock in ("delivered", "ingested"))
        if delivered > ingested:
            raise _refuse(f"{name} was ingested before it was delivered")
        if ingested > _instant({"cutoff": self.cutoff_utc}, "cutoff", "the bundle"):
            raise _refuse(f"{name} was ingested after the cutoff of the bundle")

    def _check_evidence(self, item: Row, span: Row) -> None:
        name = item["evidence_id"]
        _valid(item, "evidence-item.schema.json", name)
        document = self.documents.get(item["artifact_id"])
        if document is None:
            raise _refuse(f"{name} quotes a document that is not there")
        if item["source_classification"] != document.row["artifact"]["source_classification"]:
            raise _refuse(f"{name} has another classification than its document")
        if item["epistemic_status"] == "contradiction":
            raise _refuse(f"{name} calls something a contradiction, which only a reader may conclude")
        if any(item["timestamps"].get(clock) != document.clocks.get(f"{clock}_utc") for clock in SHARED_CLOCKS):
            raise _refuse(f"{name} has other clocks than its document")
        quoted = item["claim_text"]
        if hashlib.sha256(quoted.encode()).hexdigest() != item["locator"].get("excerpt_sha256"):
            raise _refuse(f"{name}: the quoted text is not the one that was hashed")
        if span["end"] - span["start"] != len(quoted):
            raise _refuse(f"{name}: the quoted text is shorter or longer than its span")

    def _check_dossier(self, dossier: Row) -> None:
        name = dossier["dossier_id"]
        _valid(dossier, "decision-dossier.schema.json", name)
        if _instant(dossier, "cutoff_at", name) > _instant({"cutoff": self.cutoff_utc}, "cutoff", "the bundle"):
            raise _refuse(f"{name} has a cutoff after the cutoff of the bundle")
        if dossier["dossier_visibility"] != "observable_as_of" or dossier["outcome_summary"] is not None:
            raise _refuse(f"{name} tells more than could be observed")
        for claim in dossier["claims"]:
            if claim["epistemic_status"] == "contradiction" or claim["contradicting_evidence_ids"]:
                raise _refuse(f"{name} calls something a contradiction, which only a reader may conclude")
            for cited in claim["supporting_evidence_ids"]:
                if cited not in self.evidence:
                    raise _refuse(f"{name} cites {cited}, which is not there")
                if self.visibility(self.evidence[cited]["artifact_id"], dossier["cutoff_at"]) != consumer.VISIBLE:
                    raise _refuse(f"{name} cites {cited}, which had not arrived by its cutoff")

    def check_passages(self) -> None:
        """Refuse the bundle when a quoted passage is not in its document. This reads every document."""
        for name, item in self.evidence.items():
            document = self.documents[item["artifact_id"]]
            try:
                found = holds(document.row["file_format"], document.raw, item["claim_text"])
            except UNREADABLE as error:
                raise _refuse(f"{item['artifact_id']} is no readable {document.row['file_format']} file: {error!r}") from error
            if not found:
                raise _refuse(f"{name} quotes a text that its document does not hold")

    def visibility(self, document_id: str, cutoff_utc: str) -> str:
        """Say whether a document had arrived by the cutoff, had only been delivered, or neither."""
        return arrival(self.documents[document_id].clocks, cutoff_utc)

    def may_read(self, reader: Reader, document_id: str, cutoff_utc: str) -> bool:
        """Say whether the reader has READ on every system that the document draws on."""
        return self._has_read(reader, self.documents[document_id].resources, cutoff_utc)

    def _has_read(self, reader: Reader, resources: Sequence[str], cutoff_utc: str) -> bool:
        return has_grant(self.grants, reader, READ, resources, CHANNEL, cutoff_utc)

    def readable_documents(self, reader: Reader, cutoff_utc: str) -> list[str]:
        """Return the documents that the reader may open at the cutoff."""
        return [name for name in self.documents
                if self.visibility(name, cutoff_utc) == consumer.VISIBLE and self.may_read(reader, name, cutoff_utc)]

    def readable_evidence(self, reader: Reader, cutoff_utc: str) -> list[dict[str, Any]]:
        """Return the evidence items that the reader may use at the cutoff."""
        open_to_reader = set(self.readable_documents(reader, cutoff_utc))
        return [dict(item) for item in self.evidence.values() if item["artifact_id"] in open_to_reader]

    def dossier_for(self, reader: Reader, decision_id: str) -> DossierView:
        """Return the dossier of a decision without the claims that the reader may not see.

        The reader needs READ on the system of the decision, or ``NotAllowed`` is raised. A claim is
        left out when it cites a document that the reader may not open. Its identifier is returned,
        so that the gap is known. Its text is not.
        """
        dossier = dict(self.dossiers[decision_id])
        if not self._has_read(reader, self.decisions[decision_id], dossier["cutoff_at"]):
            raise NotAllowed(f"this reader may not see the dossier of {decision_id}")
        kept, withheld = [], []
        for claim in dossier["claims"]:
            documents = {self.evidence[cited]["artifact_id"] for cited in claim["supporting_evidence_ids"]}
            allowed = all(self.may_read(reader, name, dossier["cutoff_at"]) for name in documents)
            (kept if allowed else withheld).append(claim)
        dossier["claims"] = kept
        return DossierView(dossier, tuple(claim["claim_id"] for claim in withheld))


def _valid(payload: Row, schema_name: str, whose: str) -> None:
    error = next(iter(ece_validator(schema_name).iter_errors(payload)), None)
    if error is not None:
        raise _refuse(f"{whose} does not fit {schema_name}: {error.message[:200]}")


def _lines(data: bytes) -> list[dict[str, Any]]:
    return [consumer.read_json(line) for line in data.splitlines() if line.strip()]


def open_evidence_world(folder: Path, expected_manifest_sha256: str | None = None) -> EvidenceWorld:
    """Check a bundle and the publisher's shared cases, and return its evidence.

    The digest comes from the lockfile. Pass one only to try a new bundle before it is pinned.
    """
    if expected_manifest_sha256 is None:
        expected_manifest_sha256 = pinned_digest()
    bundle = consumer.open_bundle(folder, expected_manifest_sha256)
    files = bundle.files
    missing = [name for name in (ACCESS, ARTIFACTS, EVIDENCE, DOSSIERS, WORKFORCE, consumer.VECTORS) if name not in files]
    if missing:
        raise _refuse(f"the bundle has no {missing}")
    wrong = consumer.vector_problems(consumer.read_json(files[consumer.VECTORS]), answer)
    if wrong:
        raise _refuse(f"this reader answers a shared case wrongly: {wrong[:3]}")
    try:
        access = consumer.read_json(files[ACCESS])
        resources = access["documents"]
        rows = _by(({**row, "id": row["artifact"]["artifact_id"]} for row in _lines(files[ARTIFACTS])), "id", "the document")
        if set(resources) != set(rows):
            raise _refuse("the documents and their access rules name different documents")
        documents = {}
        for name, row in rows.items():
            digest = row["artifact"]["sha256"]
            stored = f"documents/sha256/{digest[:2]}/{digest}"
            if stored not in files:
                raise _refuse(f"{name}: its file is not in the bundle")
            documents[name] = Document(row, files[stored], _systems(resources[name], name))
        grants = consumer.read_json(files[WORKFORCE])["access_grants"]
        return EvidenceWorld(
            documents, _lines(files[EVIDENCE]), _lines(files[DOSSIERS]), access["decisions"], grants,
            bundle.manifest["observable_cutoff"])
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise _refuse(f"a record has another shape than expected: {error!r}") from error
