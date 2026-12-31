# Enterprise Context Engineering

> A reference architecture and build workspace for creating an evidence-grounded enterprise context layer that lets people and AI agents answer: **what happened, what changed, why a decision was made, what evidence supports that explanation, and what remains uncertain.**

## Why this repository exists

Enterprise knowledge is rarely held in one governed system. It is distributed across structured operational data, reports, dashboards, data models, spreadsheets, business-process artifacts, presentations, PDFs, emails, meeting notes, policies, work orders, and analytics outputs. The material may be correct in isolation but difficult to assemble into a trustworthy answer about the enterprise.

The problem is not merely document search. It is **context engineering**:

- connecting business concepts, processes, assets, data products, metrics, decisions, evidence, and outcomes;
- preserving the time and version in which an assertion was valid;
- distinguishing direct evidence from analytical inference and unknowns;
- retaining claim-level provenance to the source artifact, record, slide, page, query, or calculation that supports an answer; and
- giving human users and AI agents a governed way to retrieve, reason over, and explain enterprise context.

This repository develops that architecture using company-agnostic contracts, temporal-cutoff validation, and blind evaluation across business intelligence, operations, planning, reliability, finance, and OT-adjacent information. It defines the synthetic decision-provenance contracts and evaluation rubric so realistic enterprise corpora (supplied by `pearland-petroleum-corporation` across the five-repository ecosystem, alongside minimal standalone fixtures in `fixtures/golden/`) can be evaluated without relying on confidential production data.

## Core questions

The intended system should support questions such as:

- What does this KPI mean, how is it calculated, what sources feed it, and who owns it?
- Which business process, capability, value-stream stage, asset, customer, or product does this metric describe?
- What changed between two reporting periods, source-system versions, or organizational configurations?
- Why was a historical operational, commercial, reliability, or planning decision made?
- Which facts are directly supported by records, which are inferred, and what cannot be determined from the available evidence?
- Which documents, emails, slides, work orders, historian windows, reports, and policies support the answer?
- How does a source-system field travel through ingestion, transformation, semantic modeling, KPI calculation, and a consuming report or agent answer?

## Architectural thesis

The platform is a **context layer**, not a replacement for operational systems, a conventional document repository, or a generic vector database. It combines five complementary layers:

| Layer | Responsibility |
|---|---|
| Source and evidence layer | Preserves structured records, documents, presentations, messages, reports, and OT/operational observations with source metadata |
| Semantic layer | Defines shared business vocabulary, ontology, taxonomy, domain models, data contracts, and mappings |
| Provenance and decision layer | Connects claims, evidence, decisions, alternatives, constraints, actors/roles, outcomes, and time validity |
| Retrieval and reasoning layer | Retrieves relevant evidence and graph context; composes bounded, cited answers; exposes uncertainty and contradiction |
| Governance and evaluation layer | Applies access control, source classification, quality validation, lineage, release control, and repeatable evaluation |

The guiding principle is:

> An answer is trustworthy only when its claims can be traced to evidence, its assumptions and inferences are visible, its temporal context is respected, and unknowns remain unknown.

## Position relative to EPM and PPC

This repository remains a **context-layer and evaluation framework**. It is not a downstream enterprise simulation, a performance-management application, or an autonomous-agent platform. Its relationship to EPM and PPC follows a clean pluggable separation:

- **EPM (Enterprise Performance Model)** defines the company-agnostic downstream business, process, and KPI ontology (`ds-business-process/1.0`, pending upstream release; earlier referred to as the "LSC ontology").
- **PPC (Pearland Petroleum Corporation)** (`aadehamid/pearland-petroleum-corporation`) is the single canonical synthetic downstream enterprise world model and proving ground across the five-repository ecosystem (EPM, ECE, `industrial-context-engineering`, `engineering-drawing-intelligence`, and PPC). PPC runs the physical and enterprise simulation (Refinery A), isolates hidden canonical truth in `evaluation/hidden/` (`pearland-petroleum-hidden`), publishes observable cutoff bundles (`WorldExportBundle` v1 and v2) plus the 384-document 12-native-format `PPC-018` corpus, and will specialize EPM's company-agnostic ontology for Pearland Petroleum Corporation once `ds-business-process/1.0` is released.
- **ECE (this repository)** defines company-agnostic context, provenance, temporal-validity, hidden-truth isolation, and evaluation contracts (`ece-contracts-v1.0.0`, `pipelines/context_engine.py`, `pipelines/bundle_runner.py`, and `scripts/run_bundle_eval.py`). Rather than hardcoding PPC or forking EPM domain semantics, ECE's target semantic layer is ontology-pluggable and will load a consumer's specialized domain ontology (for Pearland Petroleum, PPC's future specialization of EPM) alongside ECE's generic context concepts at runtime (current `pipelines/` and `scripts/run_bundle_eval.py` implement JSON contract verification, cutoff filtering, and blind evaluation; the ontology loader and retrieval index are planned for charter Phase 2).

PPC consumes ECE's approved `ece-contracts-v1.0.0` release and exercises `scripts/run_bundle_eval.py` live against PPC observable bundles and all 384 published `PPC-018` native artifacts. Lagos Specialty Chemicals (LSC) is retired as a parallel synthetic enterprise world: the four small LSC JSON files under `fixtures/golden/` remain strictly as minimal isolated schema unit-test fixtures so ECE's standalone tests run without external dependencies, while PPC supplies the canonical realistic enterprise world and corpus.

> EPM defines company-agnostic enterprise meaning. PPC generates the canonical synthetic enterprise world and will specialize EPM once released. ECE defines trustworthy, ontology-pluggable context and evaluation.

Technology is reused across these efforts, but project truth is not: **share platform patterns and reusable code; keep project truth, releases, and access boundaries separate.** See the [Shared Technical Foundation](docs/architecture/shared-technical-foundation.md) and the [EPM-ECE-PPC Operating Model](docs/architecture/epm-ece-ppc-operating-model.md).

## Synthetic decision provenance

A central focus of this repository is evaluating **synthetic decision-provenance corpora**. Traditional synthetic data often covers transactions, master data, telemetry, alarms, work orders, or reports. It usually lacks the reasoning context that explains why people selected one option over another.

ECE defines the contracts, temporal-cutoff rules, hidden-truth isolation model, and blind provenance rubric for a fictional, internally consistent enterprise history (generated by the consuming enterprise world — in this ecosystem, `pearland-petroleum-corporation`'s `PPC-018` corpus) in which decisions are distributed across realistic artifacts:

- email threads and approval exchanges;
- meeting minutes and action logs;
- PowerPoint review decks and option analyses;
- decision memoranda, policies, and procedures;
- planning, finance, reliability, maintenance, and operational reports;
- CMMS/work-order, ERP, laboratory, historian, and alarm summaries; and
- later outcome reports, exceptions, and retrospective reviews.

Any evaluated corpus is explicitly **synthetic**. It is not a reconstruction of real historical decisions and must never be represented as factual organizational history. Its purpose is to demonstrate and evaluate the system's ability to recover a decision rationale from fragmented evidence without inventing unsupported facts.

In the consuming enterprise world (for Pearland Petroleum, `pearland-petroleum-hidden`), the canonical synthetic decision ledger is the hidden truth layer. Observable artifacts intentionally reveal only portions of that truth. ECE evaluates whether an answering system can assemble a grounded explanation from the observable evidence available before a given cutoff.

See [the synthetic data generation strategy](docs/strategy/synthetic-data-generation-strategy.md).

## Design principles

- **Evidence before fluency.** Retrieval and source attribution take precedence over a polished narrative.
- **Claim-level provenance.** Material claims point to a source artifact and precise location where practical.
- **Time-aware context.** Distinguish authoring time, decision time, effective period, ingestion time, and superseded versus current versions.
- **Evidence, inference, unknown.** Responses must label what is observed, inferred, contradictory, and unavailable.
- **Semantic interoperability.** Use explicit domain vocabulary and mappings rather than embedding critical meaning only in prompts or prose.
- **Synthetic by design.** All generated records and documents carry synthetic provenance, scenario, seed, generator, and release metadata.
- **Separate truth from retrieval.** Hidden generation truth is used for validation and evaluation, never supplied to the answering agent in a test.
- **Reproducibility.** Scenarios, schemas, generator versions, seeds, manifests, checksums, and validation results are versioned.
- **Governance by construction.** Access, retention, source classification, and evaluation isolation are architecture requirements—not cleanup tasks.
- **Two axes, not one.** Track *source/data classification* (what an artifact is and how it may be handled: synthetic, development, validation, hidden; source-system profile) separately from *epistemic status* (what a statement is: direct evidence, inference, contradiction, unknown). Neither implies the other.
- **Share patterns, not project truth.** Reuse technology, helper code, and deployment patterns freely; never share one project's data bucket, hidden truth, release namespace, or domain configuration.

## Proposed repository structure

The repository is evolving toward the following structure. Existing discovery and architecture materials can be retained during migration, then linked or reorganized into these durable areas. Paths below are targets, not current locations — some directories (e.g. `docs/examples/`, `docs/governance/`) do not exist yet.

```text
enterprise-context-engineering/
├── README.md
├── docs/
│   ├── architecture/
│   │   ├── shared-technical-foundation.md
│   │   ├── epm-ece-ppc-operating-model.md
│   │   ├── solution-architecture.md
│   │   ├── context-layer-architecture.md
│   │   └── decision-provenance-model.md
│   ├── strategy/
│   │   ├── synthetic-data-generation-strategy.md
│   │   └── cloudflare-r2-data-storage-and-agent-workflow.md
│   ├── discovery/
│   │   ├── requirements.md
│   │   ├── use-cases.md
│   │   └── source-inventory.md
│   ├── governance/
│   │   ├── provenance-policy.md
│   │   ├── synthetic-data-policy.md
│   │   └── access-and-evaluation-separation.md
│   └── examples/
│       └── source-name-example.md
├── semantic/
│   ├── ontology/               # Planned Phase 2: generic ECE context ontology + pluggable domain-ontology loader
│   ├── taxonomy/
│   ├── shapes/
│   ├── mappings/
│   └── competency-questions/
├── schemas/
│   ├── decision-dossier.schema.json
│   ├── evidence-item.schema.json
│   ├── artifact-manifest.schema.json
│   ├── dataset-manifest.schema.json
│   └── ece-contract-manifest.json
├── pipelines/
│   ├── context_engine.py       # Implemented: cutoff filtering and observable dossier assembly
│   ├── bundle_runner.py        # Implemented: SHA-256 manifest, five-timestamp integrity, and blind rubric runner
│   ├── ontology_loader.py      # Planned Phase 2: pluggable consumer-specialized ontology loader
│   ├── build_graph.py          # Planned Phase 2: cutoff-bounded retrieval graph and index builder
│   ├── validate_release.py     # Planned Phase 3: release-gate automation
│   └── publish_release.py      # Planned Phase 3: versioned contract and bundle publication
├── evaluations/
│   ├── question-sets/
│   ├── rubrics/
│   └── results/
├── fixtures/
│   └── golden/                 # Minimal standalone LSC JSON fixtures for isolated schema/rubric tests
├── scripts/
│   ├── validate_contracts.py
│   ├── run_bundle_eval.py
│   ├── check_doc_links.py
│   ├── check.sh
│   └── r2_client.py            # Planned Phase 2: observable R2 bundle reader
├── tests/
│   ├── contracts/
│   └── evaluation/
├── infra/
│   ├── docker/
│   ├── compose/
│   └── ci/
└── .env.example
```

The tree above mixes currently tracked files and planned targets. Currently tracked areas include `README.md`, `.env.example`, `docs/` (`docs/charter.md`, `docs/architecture/` including [solution-architecture.md](docs/architecture/solution-architecture.md), `shared-technical-foundation.md`, and `epm-ece-ppc-operating-model.md`, `docs/strategy/`, and `docs/discovery/`), `schemas/` (publishing `ece-contracts-v1.0.0`, pinned by SHA-256 in `schemas/ece-contract-manifest.json`), `pipelines/` (`pipelines/context_engine.py` and `pipelines/bundle_runner.py`), `evaluations/rubrics/blind_evaluator.py`, `scripts/` (`scripts/validate_contracts.py`, `scripts/run_bundle_eval.py`, `scripts/check_doc_links.py`, and `scripts/check.sh`), `fixtures/golden/` (minimal standalone contract fixtures), `semantic/competency-questions/README.md`, and `tests/`. Unpopulated subdirectories and planned files/scripts in the tree (`docs/architecture/{context-layer-architecture,decision-provenance-model}.md`, `docs/discovery/{requirements,use-cases,source-inventory}.md`, `docs/governance/`, `docs/examples/`, `semantic/{ontology,taxonomy,shapes,mappings}/`, `pipelines/{ontology_loader.py,build_graph.py,validate_release.py,publish_release.py}`, `evaluations/{question-sets,results}/`, `scripts/r2_client.py`, and `infra/`) remain staged across charter Phases 0–3 as noted in [docs/charter.md](docs/charter.md).

Large generated data, document bundles, rendered artifacts, Parquet data, graph exports, and hidden evaluation truth should not be committed to Git. Store them in controlled object storage with versioned manifests. See the Cloudflare R2 workflow in [docs/strategy/cloudflare-r2-data-storage-and-agent-workflow.md](docs/strategy/cloudflare-r2-data-storage-and-agent-workflow.md).

## Build flow

1. **Define the semantic and contract model** — generic ECE context semantics (`EvidenceItem`, `Artifact`, `Claim`, `Decision`, epistemic status, and temporal provenance) plus a pluggable interface for a consumer's specialized domain ontology (for Pearland Petroleum, PPC's future specialization of EPM's `ds-business-process/1.0`).
2. **Consume observable enterprise bundles** — ingest cutoff-scoped observable manifests and distributed evidence artifacts generated by the enterprise world (in this ecosystem, `pearland-petroleum-corporation`'s `WorldExportBundle` and 384-document `PPC-018` corpus), keeping canonical hidden truth isolated in the enterprise's restricted store (`pearland-petroleum-hidden`).
3. **Validate bundle integrity and isolation** — enforce SHA-256 manifest digests, timestamp cutoff integrity, provenance metadata, and zero hidden-truth leakage (`pipelines/bundle_runner.py`, `scripts/run_bundle_eval.py`).
4. **Build retrieval products (planned charter Phase 2)** — load the consumer's specialized domain ontology alongside ECE context semantics to build document indexes, semantic graphs, metadata/catalog entries, vector representations, and source-to-answer evidence links.
5. **Run blind evaluations** — score answering-agent claims against observable dossiers, claim-level citations, epistemic labels, and hidden-truth anti-leak checks (`evaluations/rubrics/blind_evaluator.py`).
6. **Publish versioned ECE releases (charter Phase 3)** — contract packages (`ece-contracts-v1.0.0` shipped early), manifests, checksums, release notes, and mechanical CI isolation gates.

## Current materials

The repository currently contains:

- end-to-end solution-architecture assets;
- discovery workbooks and build-roadmap material;
- analytical agent outputs and charts;
- a source-document example; and
- early architecture/rendering assets.

The proposed structure above provides the target organization for these materials as implementation moves from discovery toward repeatable semantic modeling, synthetic-data generation, retrieval, and evaluation.

## Getting started

1. Run `./scripts/check.sh` to verify relative documentation links, the `ece-contracts-v1.0.0` SHA-256 manifest, the contract, temporal-cutoff, and blind-rubric unit tests, and the reader of a pinned world bundle with its negative controls.
2. Read the [EPM–ECE–PPC Operating Model](docs/architecture/epm-ece-ppc-operating-model.md) and the [project charter](docs/charter.md) for ecosystem boundaries, open owner decisions, and phase gates.
3. Inspect the implemented JSON contracts (`schemas/`), cutoff engine (`pipelines/context_engine.py`), bundle runner (`pipelines/bundle_runner.py`), and blind rubric (`evaluations/rubrics/blind_evaluator.py`).
4. To evaluate an observable cutoff bundle produced by a downstream enterprise world (such as `pearland-petroleum-corporation`'s `WorldExportBundle` or `PPC-018` corpus), run `python3 scripts/run_bundle_eval.py --bundle-dir <observable-cutoff-dir>` (with optional `--role-scope` and `--answer-claims <claims.json>`) to verify artifacts, assemble a `DecisionDossier`, and score claims, rather than generating a competing synthetic enterprise world inside ECE.
5. To read documents and dossiers from the bundle of PPC's World Model v2, see [The pinned bundle of a synthetic world](fixtures/world_bundle/README.md). PPC keeps its releases in private storage. None is pinned here yet, and nothing else in this repository uses that reader yet. The `WorldExportBundle` v2 that PPC published in its second phase has another format, and this reader does not open it.
6. Read the [synthetic data generation strategy](docs/strategy/synthetic-data-generation-strategy.md) and [Cloudflare R2 Data Storage and Agent Workflow](docs/strategy/cloudflare-r2-data-storage-and-agent-workflow.md) for the reusable provenance methodology and two-bucket hidden-truth isolation model.

## Status and scope

This is an architecture, discovery, and implementation workspace. It is not a production system, a source of real corporate history, legal advice, safety guidance, or an operational decision authority. All synthetic content must remain clearly labeled and governed as synthetic.

## Related documents

- [ECE knowledge platform architecture](docs/architecture/solution-architecture.md) with an editable diagram, KM baseline comparison and open-source component mapping
- [Synthetic Data Generation Strategy](docs/strategy/synthetic-data-generation-strategy.md)
- [Cloudflare R2 Data Storage and Agent Workflow](docs/strategy/cloudflare-r2-data-storage-and-agent-workflow.md)
- [Shared Technical Foundation](docs/architecture/shared-technical-foundation.md) — which technologies ECE reuses, and which it does not
- [EPM–ECE–PPC Operating Model](docs/architecture/epm-ece-ppc-operating-model.md) — ownership, dependency direction, and versioned contracts
- [Source Name Example](docs/discovery/source-material/Source_Name_example.txt)
- [Project Charter](docs/charter.md)
