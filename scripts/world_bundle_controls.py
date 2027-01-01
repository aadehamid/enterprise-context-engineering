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
CONSUMER, READER, TEXT = "pipelines/world_bundle_consumer.py", "pipelines/world_bundle.py", "pipelines/document_text.py"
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
    Control("missing-package-blamed-on-the-document", TEXT,
            "except (Unreadable, ImportError):", "except Unreadable:",
            "DocumentTextTest.test_a_missing_package_is_no_fault_of_the_document", "'Unreadable' != 'ModuleNotFoundError'", "tests.contracts.test_document_text"),
    Control("body-that-is-no-text-ends-in-an-error", TEXT,
            "    except Exception as error:", "    except (ValueError, KeyError, OSError) as error:",
            "DocumentTextTest.test_bytes_of_another_format_are_unreadable", "'TypeError' != 'Unreadable'", "tests.contracts.test_document_text"),
    Control("part-of-a-line-matches", TEXT,
            '_spaced(passage) in lines(file_format, raw)', 'any(_spaced(passage) in line for line in lines(file_format, raw))',
            "DocumentTextTest.test_a_passage_is_a_whole_line", 'True is not false', "tests.contracts.test_document_text"),
    Control("letter-case-ignored", TEXT,
            '_spaced(passage) in lines(file_format, raw)', '_spaced(passage).casefold() in [line.casefold() for line in lines(file_format, raw)]',
            "DocumentTextTest.test_a_passage_is_a_whole_line", 'True is not false', "tests.contracts.test_document_text"),
    Control("group-of-a-number-matches", TEXT,
            'r"[ \\t\\r\\f\\v\\u00a0]+"', 'r"\\s+"',
            "DocumentTextTest.test_a_passage_is_a_whole_line", 'True is not false', "tests.contracts.test_document_text"),
    Control("empty-passage-matches", TEXT,
            'return bool(_spaced(passage)) and _spaced(passage) in lines(file_format, raw)', 'return _spaced(passage) in [*lines(file_format, raw), ""]',
            "DocumentTextTest.test_an_empty_passage_is_not_found", 'True is not false', "tests.contracts.test_document_text"),
    Control("cell-stands-alone", TEXT,
            '    return " | ".join(cells)\n', '    return "\\n".join(cells)\n',
            "DocumentTextTest.test_a_row_of_a_table_is_one_line", 'False is not true', "tests.contracts.test_document_text"),
    Control("wide-cell-twice", TEXT,
            '{id(cell._tc): cell for cell in row.cells}', 'dict(enumerate(row.cells))',
            "DocumentTextTest.test_a_row_of_a_table_is_one_line", 'stands once', "tests.contracts.test_document_text"),
    Control("cell-of-a-page-stands-alone", TEXT,
            'self.found[-1] += " | " if self.cells else ""', 'self.found.append("")',
            "DocumentTextTest.test_a_row_of_a_table_is_one_line", 'False is not true', "tests.contracts.test_document_text"),
    Control("time-of-a-cell-lost", TEXT,
            'if (value.hour, value.minute) != (0, 0) else', 'if False else',
            "DocumentTextTest.test_a_cell_is_read_as_a_person_sees_it", 'Lists differ', "tests.contracts.test_document_text"),
    Control("long-fraction-shown", TEXT,
            'f"{value:.4f}"', 'repr(value)',
            "DocumentTextTest.test_a_cell_is_read_as_a_person_sees_it", 'Lists differ', "tests.contracts.test_document_text"),
    Control("value-without-its-name", TEXT,
            'if name else _value(part)', 'if False else _value(part)',
            "DocumentTextTest.test_a_value_of_a_json_document_has_its_name", 'Lists differ', "tests.contracts.test_document_text"),
    Control("pasted-list-forgotten", TEXT,
            '(message["text"], *_pasted(message.get("attachment") or []))', '(message["text"],)',
            "DocumentTextTest.test_a_chat_shows_what_was_pasted", 'Lists differ', "tests.contracts.test_document_text"),
    Control("two-speakers-read", TEXT,
            'spoken is None or re.search(r"<v[ .]", spoken[1])', 'spoken is None',
            "DocumentTextTest.test_a_subtitle_of_another_form_is_refused", 'Unreadable not raised', "tests.contracts.test_document_text"),
    Control("cue-of-another-form-passed-over", TEXT,
            'or len(cues) != text.count(" --> ")', '',
            "DocumentTextTest.test_a_subtitle_of_another_form_is_refused", 'Unreadable not raised', "tests.contracts.test_document_text"),
    Control("subject-forgotten", TEXT,
            'return [str(message["Subject"]), message.get_content()]', 'return [message.get_content()]',
            "DocumentTextTest.test_the_subject_of_an_email_is_read", 'Lists differ', "tests.contracts.test_document_text"),
    Control("script-shown", TEXT,
            '        if not self.hidden:\n', '        if True:\n',
            "DocumentTextTest.test_only_the_visible_text_of_a_page_is_read", 'Lists differ', "tests.contracts.test_document_text"),
    Control("sign-of-a-dot-kept", TEXT,
            '.replace("\\x7f", "\\u2022")', '',
            "DocumentTextTest.test_the_dot_of_a_list_in_a_pdf_is_read_as_a_dot", 'False is not true', "tests.contracts.test_document_text"),
    Control("group-of-shapes-passed-over", TEXT,
            'yield from _shapes(shape.shapes) if hasattr(shape, "shapes") else [shape]', 'yield from [] if hasattr(shape, "shapes") else [shape]',
            "DocumentTextTest.test_a_passage_is_found_in_each_format", 'not found in', "tests.contracts.test_document_text"),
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
