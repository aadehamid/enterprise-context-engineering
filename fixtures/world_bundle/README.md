# The pinned bundle of a synthetic world

`pipelines/world_bundle.py` reads documents, evidence items, decision dossiers and access grants from a bundle that a synthetic world publishes. This folder holds what the reader needs to trust a bundle. The bundle itself is never committed.

| File | What it holds |
|---|---|
| `lock.json` | The version and manifest digest of the accepted bundle, and the digest of `pipelines/world_bundle_consumer.py` |
| `parity_vectors.json` | The publisher's shared cases with their expected answers, copied without a change |

PPC keeps its releases in private storage. Nobody has chosen one for this repository yet, so the lockfile pins none and the reader opens nothing without a digest. Nothing else in this repository uses the reader yet. `scripts/run_bundle_eval.py` reads another format.

## What a reader sees

A document counts from the moment it was ingested. A document that was delivered before the cutoff and ingested after it stays out, and `EvidenceWorld.visibility` says `DELIVERED_NOT_INGESTED`.

A person needs `READ`, by a grant in force at the cutoff, on every system that the document draws on. A dossier needs `READ` on the system of its decision. `dossier_for` leaves out each claim whose document the person may not open and returns the identifiers of those claims.

An evidence item or a dossier that is labelled as a contradiction is refused. Whether two documents contradict each other is for the reader to find out.

## Take a new bundle

1. Download the bundle to a folder outside this repository. Get the SHA-256 of its manifest from the publisher's release and never from the bundle.
2. If the publisher's `v2_bundle_consumer.py` has changed, copy it over `pipelines/world_bundle_consumer.py`. Do not edit the copy.
3. Try the bundle:

   ```bash
   uv run --no-project --with jsonschema==4.23.0 --with referencing==0.36.2 --with rfc3339-validator==0.1.4 \
     --with pypdf==7.4.2 --with python-docx==1.2.0 --with python-pptx==1.0.2 --with openpyxl==3.1.5 \
     python3 scripts/open_world_bundle.py FOLDER --sha256 DIGEST
   ```

   The script checks every file and every record, looks up each quoted passage in its document, and counts what each role may read. With `--check-only` it prints only that it accepted the bundle.

   A passage has to be one whole line of its document: a paragraph, a bullet, a table row or a subtitle. When the publisher starts to build its lines in another way, the script refuses the bundle and names the passage. Then compare `pipelines/document_text.py` with PPC's `generators/v2/rewrite/reading.py` and add a test.
4. Write the version, both digests and a note into `lock.json`, and copy the bundle's `conformance/parity_vectors.json` here.
5. Run `scripts/check.sh`.
