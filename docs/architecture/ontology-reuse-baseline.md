# Ontology reuse baseline — Enterprise Context Engineering

**Status:** Proposed (survey result, 2026-11-08; not a recorded decision)
**Purpose:** Propose the publicly available ontologies ECE would import or borrow patterns from when the semantic layer is constructed, so the import set is proposed once and confirmed by review before construction starts. Section 11 entries keep their existing status; every other row is a candidate until the owner records approval, row by row, and open choices such as the upper-ontology pick or the EPCIS reuse form stay open until decided individually. Approving this document approves no row wholesale.
**Related:** [Shared Technical Foundation](shared-technical-foundation.md) section 11 fixes the *formats* (SKOS, RDF-star, SHACL, SSSOM) and already names PROV-O, OWL-Time, DCAT and DCMI Terms as governing standards; SKOS sits in both groups, as a format and as the concrete vocabulary import in section 1a. This document re-proposes and verifies the concrete imports and proposes the public vocabularies beyond them. Charter section 7, item 3 leaves the EPM Downstream Oil and Gas Ontology import as an open decision; the oil-and-gas section below feeds that decision.

Method: a web survey on 2026-11-08 of candidate ontologies across ten coverage areas (upper structure, provenance, time, data products and units, industrial/OT, events, organization, decisions, downstream oil and gas, documents). Licenses and activity dates were read from the GitHub API, W3C TR pages and the ETSI portal on that date, not from search snippets, except where marked. Re-verify each entry before an actual import; activity dates below say "pushed" as of 2026-11-08.

## 1. Core import set

### 1a. Already named by the section 11 baseline

These five appear in section 11's standards table today; this document re-proposes them as concrete imports and adds license and activity verification (all checked 2026-11-08):

| Ontology | ECE layer | License | Maturity | Use in ECE |
|---|---|---|---|---|
| [SKOS](https://www.w3.org/TR/skos-reference/) | semantic | W3C license | W3C Recommendation, 2009 | Taxonomy and shared vocabulary; section 11 already names it (plus SKOS-XL). |
| [PROV-O](https://www.w3.org/TR/prov-o/) (W3C TR, verified) | provenance, governance | W3C license | W3C Recommendation, 2013 | Claim-level provenance backbone: entities, activities, agents, derivation; section 11 already names it for `semantic/ontology/`. |
| [OWL-Time](https://www.w3.org/TR/2017/REC-owl-time-20171019/) (dated Recommendation, verified) | provenance, semantic | W3C license | W3C Recommendation, 2017 | Authoring time, decision time, effective-period semantics in the graph; section 11 already names it beside PROV-O. Note: the living /TR/owl-time/ page now carries a new Candidate Recommendation Draft; import from the dated 2017 Recommendation until that settles. |
| [DCAT 3](https://www.w3.org/TR/vocab-dcat-3/) (W3C TR, verified) | semantic, governance | W3C license | W3C Recommendation, 2024 | Release catalogs: datasets, distributions, manifests; section 11 already names it (with DCMI Terms) for release manifests. |
| [DCMI Terms](https://www.dublincore.org/specifications/dublin-core/dcmi-terms/) | semantic, governance | DCMI license | DCMI maintained | Dublin Core Terms for artifact metadata alongside DCAT; section 11 already names it next to DCAT. |

### 1b. Newly proposed here

Candidates until this proposal is approved:

| Ontology | ECE layer | License | Maturity | Use in ECE |
|---|---|---|---|---|
| [QUDT](https://github.com/qudt/qudt-public-repo) | semantic | CC-BY-4.0, plus a third-party UCUM license on the bundled UCUM codes ([LICENSING.md](https://github.com/qudt/qudt-public-repo/blob/main/LICENSING.md)) (GitHub API) | actively maintained (pushed 2026-11-06) | Units, quantities and dimensions for KPIs and engineer data. Published as an all-in-one SHACL distribution, but its user-level rules only check for deprecated instances and properties: ECE must run a SHACL validator explicitly and author its own KPI shapes on top. |
| [SSN/SOSA](https://www.w3.org/TR/vocab-ssn/) (W3C TR, verified) | semantic, provenance | W3C license | W3C Recommendation, 2017 | Sensors and observations: historian windows, alarms, lab data. |
| [ORG](https://www.w3.org/TR/vocab-org/) (W3C TR, verified) | semantic | W3C license | W3C Recommendation, 2014 | Organizations, roles, reporting structures. |
| [ODRL 2.2](https://www.w3.org/TR/odrl-vocab/) (W3C TR, verified) | governance | W3C license | W3C Recommendation, 2018 | Source-classification and access policies on artifacts. |

Every section 11 entry shown in section 1a (SKOS, PROV-O, OWL-Time, DCAT 3, DCMI Terms) carries section 11's existing status; the newly proposed candidates in 1b and section 2 are not dependencies until this proposal is approved, row by row. The core import set (1a and 1b) is light, standard, and license-clean apart from QUDT's third-party UCUM terms; none of it speaks about KPIs, decisions, evidence or epistemic status, which is where ECE's own vocabulary sits. Section 2's rows each carry their own caveat and use: DPROD, for example, stays unimportable until its license is pinned, and PREMIS is there precisely because documents and records are evidence objects.

## 2. Proposed to adopt with caveats

| Ontology | Use in ECE | Caveat |
|---|---|---|
| [DPROD](https://github.com/ekgf/dprod) (EKGF/OMG workgroup, since 2024) | RDF/OWL data-product vocabulary for release namespace and contract metadata | Actively maintained (pushed 2026-11-08), but the GitHub license reads `NOASSERTION`. Pin the license from the workgroup's primary source before importing. |
| [IOF Core](https://spec.industrialontologies.org/) (OAGi) | Manufacturing-grade core: measurement, process, resource concepts | MIT license per the OAGi/IOF portal. The GitHub mirror `iofoundry/Core` is archived (read-only since 2022-10); the spec portal is canonical. |
| [BFO](https://github.com/BFO-ontology/BFO) | Top level if ECE follows the IOF route | CC-BY-4.0 (GitHub API), last pushed 2024-01. Choose one upper ontology: BFO (when IOF concepts are wanted) or GIST below — do not import both. |
| [GIST](https://github.com/semanticarts/gist) (Semantic Arts) | Simpler enterprise upper ontology alternative to BFO | CC-BY-4.0 (GitHub API), very active (pushed 2026-11-03). Lighter than BFO; weaker when IOF's manufacturing detail is wanted. |
| CCO ([Common Core Ontologies](https://github.com/CommonCoreOntology/CommonCoreOntologies)) | BFO-dependent core with released artifacts (BSD-3-Clause per the repository API; pushed 2026-10-02; merged CCO-2.2 Turtle published 2026-08-14) | The repository's README plans structural 3.0 and 4.0 changes and recommends waiting for the 4.0 update, so anything built on CCO 2.2 rides a moving target. Weigh against GIST's lighter, stable alternative; re-examine at CCO 4.0 if BFO/GIST both disappoint. |
| [SAREF suite](https://saref.etsi.org/) (ETSI) | Systems, industry and manufacturing extensions behind SAREF4INMA and SAREF4SYST | Published and versioned, but free distribution does not establish reuse rights: ETSI's [IPR policy](https://www.etsi.org/intellectual-property-rights) reserves rights and SAREF artifacts carry it explicitly. Confirm the copyright-license position for ECE's intended use (import in place versus redistribution) before dependency status. Also confirm the intended extension page — `saref.etsi.org/saref4industry/` returned 404 during the survey. |
| [EPCIS 2.0 + CBV](https://www.gs1.org/standards/epcis) (GS1) | Event vocabulary with what/when/where/why/how | Standard is freely available; check whether importing the RDF vocabulary or restating its event shapes is the better fit, since EPCIS is supply-chain oriented. |
| [PREMIS OWL](https://www.loc.gov/standards/premis/ontology/) (Library of Congress) | Documents and records as evidence objects: objects, events, agents | The PREMIS 3-based ontology there is labeled a draft; the 2.2-based ontology is the released one. Borrow its document/record shapes rather than importing wholesale, and pick the stable 2.2 ontology unless the draft v3 shapes are wanted. |

## 3. Borrow patterns only

| Candidate | Why not a dependency |
|---|---|
| [Decision Ontology (DO)](https://github.com/nicholascar/do-ont) | Directly on target for decisions, but last pushed 2018-04 and small (CC-BY-4.0 per GitHub API). Reuse its class shapes (decision, decision-making, options, rationale) as the starting pattern; keep the implementation in ECE's own namespace, where PROV-O can anchor agents and activities. |
| [W3C Decision Incubator model](https://www.w3.org/2005/Incubator/decision/XGR-decision-20120417/Sample_Decision_Ontology.html) (2012) | Superseded; DO above is its continuation. Reference only. |

## 4. Rejected or marginal

| Candidate | Reason |
|---|---|
| OM (Ontology of units of Measure) | Host unreachable during the survey, and its domain now fails TLS; QUDT covers the need with better tooling. |
| [ODPS](https://opendataproducts.org/) / [Data Product Specification](https://github.com/agile-lab-dev/Data-Product-Specification) | YAML/JSON specifications, not vocabularies. DPROD is the RDF option for data products. |
| [Accenture OSDU-Ontology](https://github.com/Accenture/OSDU-Ontology) | Apache-2.0, pushed 2024-12, but upstream/subsurface-biased and a single-vendor artifact (38 stars). Reference for source-system alignment, not an import. |
| [OpenEnergy Ontology](https://github.com/OpenEnergyPlatform/ontology) | CC0 and very active, but energy-policy focused; tangential to downstream refining. |
| FaBiO / BIBO | Scholarly-bibliographic focus; PREMIS plus PROV-O cover ECE's document case. |
| DOLCE/UFO/DOL | Evidence too thin during the survey: no well-maintained release artifact surfaced that could be verified directly. Re-examine only if BFO/GIST both disappoint. |

## 5. Keep bespoke

No maintained public ontology surfaced for these ECE needs; each is planned as ECE's own vocabulary:

- **Epistemic status** — direct evidence, inference, contradiction, unknown. A 2025 survey of provenance/assertion/evidence ontologies exists, and nothing adopted-and-maintained surfaced from it.
- **The two axes** — source/data classification and epistemic status tracked separately. This separation is ECE's own design, not a known vocabulary.
- **KPI governance** — owner, calculation meaning, KPI lineage. QUDT and DCAT give units and catalog entries; they do not speak to KPI stewardship.
- **Claim locators** — pinpointing a claim inside a source artifact (slide, page, historian window, query). PROV-O needs ECE-specific refinements here; the W3C Web Annotation model is an unverified follow-up candidate for exactly this shape.
- **Downstream refining vocabulary** — processes, value streams, products, units of the worked example. See section 6.

## 6. Oil and gas: public standards versus EPM and PPC specialized ontologies

The public downstream picture is thin, and this feeds charter section 7, item 3. The process-asset vocabulary is genuinely public: ISO 15926 is an ISO standard, and its ontology artifacts are available free from the [PCA reference data services](https://rds.posccaesar.org/services/downloads/) in Turtle, RDF-XML, and JSON-LD, while ISO 15926-14 reconciles 15926 with W3C recommendations. OSDU follows subsurface definitions, and its RDF coverage is a small single-vendor bridge. Neither gives downstream refining, product, or market vocabulary. The working architecture follows the pluggable boundary in [epm-ece-ppc-operating-model.md](epm-ece-ppc-operating-model.md): **EPM owns the company-agnostic Downstream Oil and Gas Ontology (`ds-business-process/1.0`, pending upstream release), PPC will specialize EPM for Pearland Petroleum Corporation once released, and ECE's planned charter Phase 2 semantic layer will load the consumer's specialized domain ontology at runtime through a pluggable interface rather than forking domain semantics inside ECE.** ISO 15926/PCA remains a public reference for asset and equipment structure, and OSDU remains a source-system alignment reference. Public import candidates in sections 1b and 2 still await row-by-row approval.

## 7. Runtime note: RDF inside Neo4j

If the graph is served from Neo4j, [neosemantics (n10s)](https://github.com/neo4j-labs/neosemantics) imports RDF (Apache-2.0, pushed 2026-11-06) and runs SHACL validation in-graph. This is the bridge between the imported vocabularies above and the operational context graph; it is infrastructure, not an ontology.
