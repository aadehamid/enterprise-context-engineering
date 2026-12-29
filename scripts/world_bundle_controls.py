#!/usr/bin/env python3
"""Take one guard of the world-bundle reader away at a time and show that a named test notices.

Each control changes one text in a copy of the files, never in the repository. The named test must
fail there by assertion and print the expected words. The change is then undone in the copy, and
the same test must pass.

Usage: world_bundle_controls.py [--logs FOLDER]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
COPIED = ("evaluations", "fixtures", "pipelines", "schemas", "scripts", "tests")
CONSUMER, READER = "pipelines/world_bundle_consumer.py", "pipelines/world_bundle.py"
TESTS = "tests.evaluation.test_world_bundle"
SHARED = "OpenTest.test_every_shared_case_is_answered_as_the_publisher_wrote_it"
SHAPE = "OpenTest.test_a_case_of_the_wrong_shape_gets_the_answer_of_the_publisher"
NOT_REFUSED = "BundleRefused not raised"


class Control(NamedTuple):
    name: str
    file: str
    old: str
    new: str
    test: str
    words: str
    module: str = TESTS


CONTROLS = (
    Control("delivered-document-shown-too-early", CONSUMER,
            "delivered <= ingested <= cutoff:", "delivered <= cutoff:", SHARED, "VIS-04"),
    Control("arrival-not-asked", READER,
            "if self.visibility(name, cutoff_utc) == consumer.VISIBLE and self.may_read(", "if self.may_read(",
            "ReaderTest.test_a_document_counts_from_the_moment_it_was_ingested", "'D-3' unexpectedly found"),
    Control("older-filter-forgets-ingestion", "pipelines/context_engine.py",
            '        if parse_rfc3339_utc(ts["ingested_at"]) > cutoff_dt:\n            continue\n', "",
            "ReaderTest.test_the_older_filter_of_this_repository_uses_the_same_moment", "Items in the first set but not the second"),
    Control("revoked-grant-still-counts", CONSUMER,
            "            revoked = max(stops)", "            revoked = None", SHARED, "'ALLOW', and 'DENY' is expected"),
    Control("expired-grant-still-counts", CONSUMER,
            "start <= cutoff and (end is None or cutoff < end) and", "start <= cutoff and",
            SHARED, "'ALLOW', and 'DENY' is expected"),
    Control("backdated-grant-counts-too-early", CONSUMER,
            'clocks = [micros(grant["recorded_at_utc"]), micros(grant["valid_from_utc"])]',
            'clocks = [micros(grant["valid_from_utc"]), micros(grant["valid_from_utc"])]', SHARED,
            "'ALLOW', and 'DENY' is expected"),
    Control("one-system-is-enough", READER,
            "    return bool(resources) and all(\n", "    return bool(resources) and any(\n",
            "ReaderTest.test_a_reader_needs_every_system_of_a_document", "Lists differ"),
    Control("document-without-a-system-open", READER,
            "    return bool(resources) and all(\n", "    return all(\n",
            "ReaderTest.test_a_document_without_a_system_is_open_to_nobody", "'D-1' unexpectedly found"),
    Control("decision-open-to-everyone", READER,
            'if not self._has_read(reader, self.decisions[decision_id], dossier["cutoff_at"]):', "if False:",
            "DossierTest.test_a_reader_without_the_system_of_the_decision_sees_nothing_of_it", "NotAllowed not raised"),
    Control("claim-shown-without-its-document", READER,
            "            (kept if allowed else withheld).append(claim)\n", "            kept.append(claim)\n",
            "DossierTest.test_a_claim_that_the_reader_may_not_see_is_left_out_and_named", "Lists differ"),
    Control("changed-byte-accepted", CONSUMER,
            'if len(data) != entry["bytes"] or _sha256(data) != entry["sha256"]:', 'if len(data) != entry["bytes"]:',
            "OpenTest.test_one_changed_byte_is_refused", '"has changed" does not match'),
    Control("changed-manifest-accepted", CONSUMER,
            "    if _sha256(data) != expected:\n", "    if False:\n",
            "OpenTest.test_a_manifest_that_is_not_the_pinned_one_is_refused", NOT_REFUSED),
    Control("added-file-accepted", CONSUMER,
            "    if found != names:\n", "    if names - found:\n",
            "OpenTest.test_a_missing_or_an_added_file_is_refused", NOT_REFUSED),
    Control("forbidden-word-accepted", CONSUMER,
            '        found = [*forbidden_tokens(path.encode("utf-8")), *forbidden_tokens(data)]\n', "        found = []\n",
            "OpenTest.test_a_forbidden_word_is_refused", NOT_REFUSED),
    Control("kept-back-months-opened", CONSUMER,
            "split in OPEN_SPLITS or (split == HOLDOUT and evaluation is True) for split",
            "split in (*OPEN_SPLITS, HOLDOUT) for split", SHARED, "SPL-02"),
    Control("shared-cases-not-asked", READER,
            "    wrong = consumer.vector_problems(consumer.read_json(files[consumer.VECTORS]), answer)\n", "    wrong: list[str] = []\n",
            "OpenTest.test_a_bundle_with_a_case_that_this_reader_fails_is_refused", NOT_REFUSED),
    Control("cutoff-of-a-case-not-checked", READER,
            "consumer.REFUSED if consumer.micros(given[\"cutoff_utc\"]) is None else arrival(", "consumer.NOT_DELIVERED if consumer.micros(given[\"cutoff_utc\"]) is None else arrival(",
            SHAPE, "First differing element 0"),
    Control("letters-of-a-text-count-as-roles", READER,
            '        if not isinstance(given["roles"], list):', '        if not isinstance(given["roles"], (list, str)):',
            SHAPE, "('ALLOW', 'DENY') != ('DENY', 'DENY')"),
    Control("cut-passage-accepted", READER,
            'if span["end"] - span["start"] != len(quoted):', "if False:",
            "RefusedRecordTest.test_an_evidence_item_that_does_not_fit_its_document", NOT_REFUSED),
    Control("contradiction-accepted", READER,
            '        if item["epistemic_status"] == "contradiction":\n', "        if False:\n",
            "RefusedRecordTest.test_an_evidence_item_that_does_not_fit_its_document", NOT_REFUSED),
    Control("later-evidence-cited", READER,
            '!= consumer.VISIBLE:\n                    raise _refuse(f"{name} cites {cited}, which had not',
            '== "":\n                    raise _refuse(f"{name} cites {cited}, which had not',
            "RefusedRecordTest.test_a_dossier_that_tells_too_much", NOT_REFUSED),
    Control("dossier-after-the-bundle-accepted", READER,
            '        if _instant(dossier, "cutoff_at", name) > _instant({"cutoff": self.cutoff_utc}, "cutoff", "the bundle"):\n',
            '        if _instant(dossier, "cutoff_at", name) < 0:\n',
            "RefusedRecordTest.test_a_dossier_that_tells_too_much", NOT_REFUSED),
    Control("misshapen-access-rule-accepted", READER,
            "    if not isinstance(resources, (list, tuple)) or not all(isinstance(name, str) for name in resources):\n", "    if False:\n",
            "RefusedRecordTest.test_an_access_rule_of_another_shape", NOT_REFUSED),
    Control("misshapen-grant-accepted", READER,
            "        for grant in grants:\n            _check_grant(grant)\n", "",
            "RefusedRecordTest.test_an_access_rule_of_another_shape", NOT_REFUSED),
    Control("rubric-forgets-ingestion", "evaluations/rubrics/blind_evaluator.py",
            '        if parse_rfc3339_utc(ts["ingested_at"]) > cutoff_dt:\n            is_future = True\n', "",
            "TestECERuntimeAndBlindRubric.test_blind_evaluator_passes_clean_answer_and_catches_all_four_failure_modes", "True is not false",
            "tests.evaluation.test_ece_runtime_and_rubric"),
    Control("part-of-a-number-matches", "pipelines/document_text.py",
            'f" {wanted} " in f" {_spaced(block)} "', "wanted in _spaced(block)", "DocumentTextTest.test_a_number_is_compared_whole", "True is not false", "tests.contracts.test_document_text"),
    Control("letter-case-ignored", "pipelines/document_text.py",
            'f" {wanted} " in f" {_spaced(block)} "', 'f" {wanted} ".casefold() in f" {_spaced(block)} ".casefold()',
            "DocumentTextTest.test_no_character_of_a_passage_may_differ", "True is not false", "tests.contracts.test_document_text"),
    Control("group-of-a-number-matches", "pipelines/document_text.py",
            'r"[ \\t\\r\\n\\f\\v]+"', 'r"\\s+"', "DocumentTextTest.test_no_character_of_a_passage_may_differ", "True is not false", "tests.contracts.test_document_text"),
    Control("passage-across-two-blocks", "pipelines/document_text.py",
            "for block in READERS[file_format](raw))", 'for block in [" ".join(READERS[file_format](raw))])',
            "DocumentTextTest.test_a_passage_lies_inside_one_block", "True is not false", "tests.contracts.test_document_text"),
    Control("run-of-a-number-stands-alone", "pipelines/document_text.py",
            'return ["".join(text.text or ""', 'return [" ".join(text.text or ""',
            "DocumentTextTest.test_a_number_cut_into_runs_stays_one_number", "True is not false", "tests.contracts.test_document_text"),
    Control("unknown-element-read", "pipelines/document_text.py",
            "    if written not in known:\n", "    if False:\n",
            "DocumentTextTest.test_an_element_that_ppc_does_not_write_is_refused", "ValueError not raised", "tests.contracts.test_document_text"),
    Control("unknown-namespace-read", "pipelines/document_text.py",
            "        if namespace not in namespaces:\n", "        if False:\n",
            "DocumentTextTest.test_an_element_that_ppc_does_not_write_is_refused", "ValueError not raised", "tests.contracts.test_document_text"),
    Control("tag-inside-a-subtitle-read", "pipelines/document_text.py",
            """        if "<" in text or "-->" in text:\n""", "        if False:\n",
            "DocumentTextTest.test_an_element_that_ppc_does_not_write_is_refused", "ValueError not raised", "tests.contracts.test_document_text"),
    Control("element-inside-a-paragraph-read", "pipelines/document_text.py",
            "        if self.open:\n", "        if False:\n",
            "DocumentTextTest.test_an_element_that_ppc_does_not_write_is_refused", "ValueError not raised", "tests.contracts.test_document_text"),
    Control("cue-without-a-time-read", "pipelines/document_text.py",
            "times is None or len(times[1]) != len(times[2]) or times[1] >= times[2]", '"-->" not in "".join(lines[:2])',
            "DocumentTextTest.test_an_element_that_ppc_does_not_write_is_refused", "ValueError not raised", "tests.contracts.test_document_text"),
    Control("workbook-with-styles-read", "pipelines/document_text.py",
            'if name.startswith("xl/") and not', 'if name.startswith("none/") and not',
            "DocumentTextTest.test_an_element_that_ppc_does_not_write_is_refused", "does not match", "tests.contracts.test_document_text"),
    Control("name-splits-a-number", "pipelines/document_text.py",
            "re.sub('(?<=[A-Za-z])_(?=[A-Za-z])', ' ', name)", "name.replace('_', ' ')",
            "DocumentTextTest.test_a_name_keeps_the_underscore_beside_a_digit", "True is not false", "tests.contracts.test_document_text"),
    Control("remark-inside-a-quoted-cell", "pipelines/document_text.py",
            "next(csv.reader(itertools.chain([line], lines)), [])", "next(csv.reader([line]), [])",
            "DocumentTextTest.test_a_remark_in_a_table_is_read_as_text", "False is not true", "tests.contracts.test_document_text"),
)


def run_test(folder: Path, module: str, test: str) -> tuple[int, str]:
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, "-m", "unittest", f"{module}.{test}"], cwd=folder, env=environment,
                          capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


def run_control(control: Control, logs: Path | None = None) -> str:
    """Return what went wrong with one control, or an empty text."""
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        for item in COPIED:
            shutil.copytree(ROOT / item, folder / item, ignore=shutil.ignore_patterns("__pycache__"))
        path = folder / control.file
        sound = path.read_text(encoding="utf-8")
        if sound.count(control.old) != 1:
            return "the text to change is not there exactly once"
        path.write_text(sound.replace(control.old, control.new), encoding="utf-8")
        changed = run_test(folder, control.module, control.test)
        path.write_text(sound, encoding="utf-8")
        restored = run_test(folder, control.module, control.test)
    if logs is not None:
        for stage, (code, text) in (("changed", changed), ("restored", restored)):
            shown = text.replace(os.path.realpath(name), "<copy>").replace(name, "<copy>").replace(str(Path.home()), "<home>")
            head = f"control: {control.name}\nstage: {stage}\ntest: {control.module}.{control.test}\nexit: {code}\n"
            (logs / f"{control.name}.{stage}.log").write_text(head + shown, encoding="utf-8")
    if changed[0] != 1 or "FAILED (failures=" not in changed[1] or "errors=" in changed[1] or control.words not in changed[1]:
        return f"the test did not notice the change (exit {changed[0]})"
    if restored[0] != 0:
        return f"the test did not pass after the change was undone (exit {restored[0]})"
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description="Show that each guard of the world-bundle reader is needed.")
    parser.add_argument("--logs", type=Path, help="write the output of each run to this folder")
    logs = parser.parse_args().logs
    if logs is not None:
        logs.mkdir(parents=True, exist_ok=True)
    problems = {control.name: run_control(control, logs) for control in CONTROLS}
    for name, problem in problems.items():
        print(f"{name}: {problem or 'noticed, and passes again'}")
    print(f"{sum(not problem for problem in problems.values())} of {len(problems)} noticed")
    return int(any(problems.values()))


if __name__ == "__main__":
    raise SystemExit(main())
