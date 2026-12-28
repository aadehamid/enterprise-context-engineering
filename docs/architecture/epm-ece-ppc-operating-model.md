# ECE-EPM-PPC Repository Dependency and Operating Model

**Status:** Active (aligned 2026-12-02 around the PPC canonical world model and pluggable ontology boundary)  
**Purpose:** Define Enterprise Context Engineering's relationship to Enterprise Performance Model (EPM) and Pearland Petroleum Corporation (PPC).  
**Related:** [Shared Technical Foundation](shared-technical-foundation.md) defines which technologies ECE reuses.

## 1. Three responsibilities

**EPM:** defines the company-agnostic downstream enterprise ontology and performance vocabulary (`ds-business-process/1.0`, pending upstream release).

**PPC:** runs the single canonical synthetic enterprise simulation (Refinery A), isolates hidden canonical truth, publishes realistic observable bundles and unstructured corpora, and will specialize EPM's company-agnostic ontology for Pearland Petroleum Corporation once `ds-business-process/1.0` is released.

**ECE:** defines company-agnostic, ontology-pluggable context assembly, provenance, temporal cutoffs, hidden-truth isolation, and blind evaluation.

```text
EPM (company-agnostic domain ontology, pending release)
  └──► PPC (canonical Refinery A world + observable/hidden corpora + future EPM specialization)
         ▲
         │ observable bundles (implemented) + runtime specialized ontology (planned Phase 2)
         ▼
ECE (company-agnostic context, provenance, temporal-cutoff, and blind evaluation engine)
```

ECE does not hardcode PPC in its core code and stays testable in isolation with minimal generic fixtures, while PPC is the single canonical realistic downstream enterprise testbed across the ecosystem.

## 2. ECE remains executable

ECE executes its reusable context and evaluation framework:

- artifact manifest and SHA-256 integrity verification (implemented in `pipelines/bundle_runner.py`);
- provenance and schema validation (`ece-contracts-v1.0.0`, implemented in `pipelines/context_engine.py`);
- temporal cutoff filtering and validation (`pipelines/context_engine.py`'s `filter_observable_evidence_as_of` enforces `recorded_at`, `ingested_at`, `published_at`, and `effective_from` against the cutoff, while `pipelines/bundle_runner.py` enforces all five `EVIDENCE_TIMESTAMP_KEYS` — `authored_at`, `effective_from`, `recorded_at`, `ingested_at`, and `published_at` — during bundle integrity validation);
- blind grounding, epistemic-labeling, and anti-leak evaluation (implemented in `evaluations/rubrics/blind_evaluator.py` and `scripts/run_bundle_eval.py`);
- hidden-truth isolation checks (implemented in `pipelines/context_engine.py` and `pipelines/bundle_runner.py`);
- pluggable domain-ontology loading combined with ECE context graph construction (planned charter Phase 2);
- cutoff-bounded retrieval products (planned charter Phase 2);
- versioned contract releases (`ece-contracts-v1.0.0` published).

PPC executes the realistic enterprise simulation and synthetic corpus generation (`WorldExportBundle` v1/v2 and the 384-document 12-native-format `PPC-018` corpus).

## 3. Semantic dependency and pluggable ontology boundary

ECE does not fork domain semantics when an authoritative domain ontology exists, and ECE does not hardcode one company's specialized ontology inside ECE's core codebase.

1. **EPM** owns the company-agnostic downstream refining ontology (`ds-business-process/1.0`, KPIs, processes, value streams, assets; pending upstream release).
2. **PPC** will specialize EPM into Pearland Petroleum Corporation's concrete enterprise ontology (Refinery A units, tanks, tags, products, customers, and decision roles) once `ds-business-process/1.0` is released.
3. **ECE** owns generic context semantics (`EvidenceItem`, `Artifact`, `SourceAssertion`, `Claim`, `Decision`, `DecisionOption`, `Constraint`, `Outcome`, epistemic status, claim locators, and temporal provenance). Its planned charter Phase 2 semantic layer will expose a pluggable ontology interface so that when ECE runs on PPC it loads PPC's EPM-specialized ontology at runtime, and when ECE runs on another enterprise it loads that enterprise's specialized ontology without code changes. Current `pipelines/context_engine.py` and `scripts/run_bundle_eval.py` operate on JSON Schema contracts and cutoff bundles without an ontology loader yet.

## 4. Versioned ECE contracts

ECE should publish versioned reusable contracts for:

- evidence-item schema;
- artifact manifest;
- source-assertion and claim model;
- decision-dossier schema;
- provenance model;
- temporal-context model;
- evidence/inference/contradiction/unknown vocabulary;
- hidden-truth isolation rules;
- evaluation rubric.

PPC release manifests should record the ECE versions they consume.

## 5. Feedback loop

When PPC discovers a generic context-engineering gap:

```text
PPC proposal
→ ECE review
→ ECE contract/ADR update
→ ECE release
→ PPC dependency update
```

PPC must not silently redefine generic ECE concepts.

When the gap is downstream business meaning, the proposal goes to EPM instead.

## 6. Code-placement rule

If code makes sense without PPC's fictional company, ask whether it belongs upstream.

Examples that belong in ECE:
`artifact_manifest.py`, `decision_dossier.py`, `claim_provenance.py`, `temporal_validation.py`, `evaluate_grounding.py`.

Examples that belong in PPC:
`simulate_ppc_hurricane.py`, `calculate_ppc_margin.py`, `materialize_ppc_mysql.py`.

## 7. Shared infrastructure versus shared data

Reusable infrastructure/code is encouraged. Shared project truth is not.

ECE and PPC should have:
- separate R2 buckets;
- separate release manifests;
- separate hidden-evaluation access;
- separate graph namespaces/databases where practical;
- separate scenario identifiers.

## 8. Governing statement

> **EPM defines company-agnostic enterprise meaning. PPC generates the canonical synthetic enterprise world and will specialize EPM once released. ECE defines trustworthy, ontology-pluggable context and evaluation.**

## 9. Five-repository ecosystem boundary (updated 2026-12-02)

Within the five-repository downstream ecosystem, ownership splits as follows:

- **PPC (`aadehamid/pearland-petroleum-corporation`)** owns the single canonical enterprise world model (Refinery A: `WM-1` through `WM-3`, Scenarios A, B, and C, and Unit `5A`), will specialize EPM's domain ontology for Pearland Petroleum Corporation once released, isolates hidden world truth and hidden evaluation ledgers exclusively under `evaluation/hidden/` (`pearland-petroleum-hidden`), and publishes `WorldExportBundle` v1/v2 plus the 384-document 12-native-format `PPC-018` corpus to `pearland-petroleum-corp`.
- **EPM (`aadehamid/enterprise-performance-model`)** owns the company-agnostic downstream business, process, and KPI ontology (`ds-business-process/1.0`, pending upstream release).
- **ECE (`aadehamid/enterprise-context-engineering`)** owns company-agnostic context, provenance, temporal-validity, hidden-truth isolation, and evaluation contracts (`ece-contracts-v1.0.0`, `pipelines/context_engine.py`, `pipelines/bundle_runner.py`, `scripts/run_bundle_eval.py`). Its planned charter Phase 2 semantic layer will accept a consumer's specialized ontology (such as PPC's future specialization of EPM) at runtime. Lagos Specialty Chemicals (LSC) is retired as a competing synthetic enterprise world; the four small LSC files in `fixtures/golden/` serve strictly as minimal isolated schema unit-test fixtures.
- **ICE (`aadehamid/industrial-context-engineering`, formerly `scada_harmonization`)** owns OT harmonization and Sparkplug B UNS patterns (`ice-contracts-v1.2.0`), validated live against all 22 frozen PPC Refinery A OT tags.
- **EDI (`aadehamid/engineering-drawing-intelligence`, formerly `Engineering_Drawing_to_Graph`)** owns engineering drawing, DEXPI topology, and M2 controlled publication patterns (`structured-dexpi-v1.0.0`), validated live against PPC `CFG-0`.

PPC has promoted `ECE` (`ece-contracts-v1.0.0`), `ICE` (`ice-contracts-v1.2.0`), and `EDI` (`structured-dexpi-v1.0.0`) to approved upstream releases and verified all three runtimes live, including full 384-document `PPC-018` replay through ECE `scripts/run_bundle_eval.py`. Only EPM `ds-business-process/1.0` remains pending for PPC's full `R6` qualification.
