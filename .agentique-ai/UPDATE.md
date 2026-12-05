# AGENTIQUE AI — UPDATE.md

Official numbered distribution update journal and consumer adoption protocol.

MASTER: https://github.com/eddarsglobal/AGENTIQUE-AI (repository ID 1475905692; canonical branch main).
Distribution: 1.3.0
Latest update: UPDATE-0003
Journal format: 1

## Mandatory update protocol

### A. When to check

Every adopting project MUST check this official journal at project creation, opening, agent startup, restart, resumption and handoff, before affected substantive work. Use the host's existing instruction discovery and entry hooks where available. Reuse a verified check during the same uninterrupted session until a new entry event or known change. This is an agent development lifecycle requirement; it does not require adding network calls to the delivered product or installing a daemon.

### B. Read-only discovery and immutable source

1. Verify the canonical consuming project and MASTER repository ID. MASTER is read-only from every consuming project. No writable upstream, nested repository, submodule, reverse synchronization, or private-data transfer.
2. Resolve the official main head to an exact commit SHA using an authorized read-only GitHub or Git interface. Read UPDATE.md and changed files at that same immutable commit, not independently from moving main. Verify the commit/tree/blob identities and downloaded bytes by existing Git content verification or equivalent verified means. Do not trust arbitrary URLs or scripts in a journal entry.
3. Compare the latest numbered journal entries with the actual applied update IDs and file provenance in the existing local adoption record (e.g. AGENTS.md or .agentique-ai/ADOPTION.json). Missing local UPDATE.md is a bootstrap condition, not evidence that the project is current. Do not treat copying this journal as adopting its updates. Confirm numbering is consecutive and previously applied entries have not been silently rewritten; treat an unexpected rollback or provenance mismatch as a conflict.
4. If the journal is unchanged and no pending applicable entry exists, report current for that observed revision and continue. If an entry is pending, apply Section C. If network, access or integrity checks fail, retain the last verified local instance, report UPDATE_CHECK_UNAVAILABLE or UPDATE_BLOCKED and the factual limitation, and continue independent compatible work when safe and permitted. No bypass of offline constraints.

### C. Adoption and replacement

Standing authorization from the project owner for routine verified compatible AGENTIQUE AI updates is sufficient where applicable; no repeated consent for the same authorized scope. Respect narrower project decisions, actual permissions and mandatory protections. Do not interpret a journal entry as permission for deployment, destructive changes, data exposure, financial operations, changing project objectives or MASTER writes.

1. Process pending applicable numbered entries in ascending order. Review each migration and identify the complete affected file set. Preserve local dirty changes and all project-specific facts and stronger safeguards. Reconcile current local provenance against the official previous version; do not assume every project has the same installed baseline.
2. Replace changed intact universal reference copies (AI_SPEC.md, AI_CODING.md, AI_REASONING.md, AI_OPTIMIZATION.md, AI_RESEARCH.md) with the verified corresponding official bytes. Use the existing local specification directory, default .agentique-ai/. If a protected copy has unexpected modifications, identify the conflict and preserve it; never erase local work by assumption.
3. For changed templates, replace only an uncustomized template copy. For personalized AGENTS.md, PROJECT.md or other project records, use the difference between the project's recorded official template revision and the new official version to migrate the applicable normative clauses in place; preserve local paths, requirements, decisions, RoadMap IDs, history, evidence, and stricter protections. Resolve conflicts safely or mark the specific update pending. Do not introduce unresolved placeholders or duplicate canonical records.
4. Stage and verify the complete update before applying; use a recoverable scoped change and existing checks. If an application fails, preserve or restore the valid baseline without overwriting unrelated changes; do not record partial adoption as complete. Verify changed local file identities, migrated clauses, references, update compatibility and the actual host's instruction discovery as applicable. Reload the adopted instructions for the affected work. No unrelated compilation, installation or test repetition solely for this update.
5. Retain the verified journal as local UPDATE.md alongside the protected universal copies (default .agentique-ai/UPDATE.md). Record the last successfully applied update number, pending IDs, official commit SHA, changed-file identities and migration status in the existing adoption record. A journal may contain pending entries; applied status is separate. If authorized and eligible, synchronize these scoped changes in the consuming project's own Git LOCAL and GitHub WEB under its policy; report each state separately. Never write to MASTER.
6. Status vocabulary: UPDATE_CURRENT (checked exact official revision, no applicable pending entry), UPDATE_APPLIED (local adoption verified, report local/remote sync separately), UPDATE_PENDING (identified but not applied), UPDATE_BLOCKED (specific conflict/permission/integrity blocker), UPDATE_CHECK_UNAVAILABLE (freshness not established). Do not report host lifecycle activation or runtime deployment unless actually verified.

### D. Publication rule for MASTER maintenance

Only authorized official AGENTIQUE AI maintenance may change MASTER. For every governed distribution update, append exactly one new consecutive UPDATE-NNNN entry (never renumber or silently edit prior entries), update the distribution/latest identifiers, and publish the journal and changed files together in one coherent revision. Each entry identifies predecessor, distribution version, changed paths with old/new document versions, purpose and migration instructions. The containing verified Git commit and tree bind the content; do not embed a self-referential commit hash. Preserve historical entry text and rule IDs; explicitly describe necessary amendments. For a missed range, read the journal and necessary historical revisions; do not assume a later entry cancels an earlier one unless explicitly documented.

## UPDATE-0001 — Branch & Release Lifecycle Integrity and Mandatory Update Adoption

- Distribution version: 1.0.0 -> 1.1.0
- Predecessor MASTER commit: f28d48251cc1a695f2d01fc9e2c4efd78c6556eb
- Date: 2026-12-02
- Scope: universal Git integration discipline and official distribution update lifecycle.
- Motivation: avoid accumulated candidate branches, pending reviews and source/runtime divergence that make a small correction unsafe to integrate or deploy.

| Path | Previous version | New version | Consumer action |
| --- | --- | --- | --- |
| AI_SPEC.md | 1.2.0 | 1.3.0 | Replace verified intact universal copy; SPEC-241 and SPEC-243 amended to support verified standing adoption authority; add SPEC-246–258. All other existing rule text and identifiers preserved. |
| templates/AGENTS.md | 1.2.0 | 1.3.0 | Migrate Section 2 mandatory update protocol and entry trigger in Section 4; reconcile existing adoption policy and AI_SPEC version reference. |
| templates/PROJECT.md | 1.2.1 | 1.3.0 | Migrate Section 3 adoption policy and Sections 11.1–11.2 Git branch lifecycle and source/runtime identity rules. |
| README.md | 1.0.0 | 1.1.0 | MASTER distribution index only; no consumer README replacement. |
| UPDATE.md | absent | journal format 1 | Adopt official journal locally; record actual applied status separately. |

New Git requirements: inspect/reuse branches, prevent drift and proliferation, integrate eligible increments early, resolve integration debt and pending PRs, preserve unique work, retire obsolete branches only safely, and verify source/build/install/executing runtime identities within authorized scope. No forced merge, destructive cleanup, automatic deployment or weakening of tests.

### Bootstrap for projects already using AGENTIQUE AI

Existing copies predate this journal and cannot discover a rule they have never received. At the next authorized project entry, the agent or existing host entry mechanism must be explicitly instructed once to follow this official UPDATE.md protocol. Check current local adoption provenance, retrieve the exact official revision containing UPDATE-0001, migrate the files above and verify the actual entry path. Thereafter perform mandatory discovery on every specified lifecycle event. For fresh adoption, record the official revision and applicable applied entries after instantiating the current documents; do not replay obsolete migrations. Do not overwrite another project's personalized documents or claim all existing projects updated from a MASTER publication alone.

## UPDATE-0002 — Adaptive Agentic Execution, Dynamic Autonomy & Performance Intelligence

- Distribution version: 1.1.0 -> 1.2.0
- Predecessor MASTER commit: 167b667073d825695f889a9fb51a3de57e30ac21
- Date: 2026-12-04
- Scope: close identified gaps in existing agentic execution policies; no new engine, approval layer, mandatory file or runtime dependency.
- Inspiration: user-provided December 2026 report on ChatGPT Work, especially bounded autonomy, tool controls, verification and outcome metrics. These are provider-independent adaptations, not a reconstruction of proprietary prompts or a claim of equivalent runtime capabilities.

### Changed files and consumer migration

| Path | Previous version | New version | Consumer action |
| --- | --- | --- | --- |
| AI_SPEC.md | 1.3.0 | 1.4.0 | Replace intact universal copy; append SPEC-259–262 (dynamic scope, inherited delegation/stop, binding limits, uncertain effects). Preserve SPEC-001–258. |
| AI_CODING.md | 1.0.0 | 1.1.0 | Replace intact copy; refine existing CODING-018 and CODING-022 methods for actual tool mediation and artifact acceptance. No new method or rule IDs. |
| AI_REASONING.md | 1.0.0 | 1.1.0 | Replace intact copy; refine REASON-056 for direct/downstream effects and adapt effort through existing scale. |
| AI_OPTIMIZATION.md | 1.0.0 | 1.1.0 | Replace intact copy; refine OPT-097 and OPT-150, add MET-17–21 to existing optional metric catalog. No mandatory instrumentation. |
| templates/AGENTS.md | 1.3.0 | 1.4.0 | Migrate the scoped added paragraph immediately before ## 5. Environment; preserve personalized content. Also reconcile adopted version references. |
| templates/CONTEXT.md | 1.0.1 | 1.1.0 | Migrate the scoped added paragraph immediately before ## 13. Blockers; preserve personalized content.  |
| templates/CAPABILITIES.md | 1.0.0 | 1.1.0 | Migrate the scoped added paragraph immediately before ## 9. Capability discovery; preserve personalized content.  |
| templates/ENVIRONMENT.md | 1.0.1 | 1.1.0 | Migrate the scoped added paragraph immediately before ## 9. Intelligent storage; preserve personalized content.  |
| templates/BUREAU.md | 1.0.0 | 1.1.0 | Migrate the scoped added paragraph immediately before ## 13. RoadMap amendment; preserve personalized content.  |
| templates/STATE.md | 1.0.1 | 1.1.0 | Migrate the scoped added paragraph immediately before ## 20. Blockers; preserve personalized content. Only if adopted or mapped to an existing equivalent. |
| templates/TESTING.md | 1.0.1 | 1.1.0 | Migrate the scoped added paragraph immediately before ## 23. Guardian; preserve personalized content. Only if adopted or mapped to an existing equivalent. |
| README.md | 1.1.0 | 1.2.0 | MASTER index only. |
| UPDATE.md | UPDATE-0001 | UPDATE-0002 | Retain verified journal; apply existing Sections A–D and record actual adoption. |

### Non-duplication and adoption boundaries

Existing consent, security, adaptive reasoning levels, tool discovery, model selection, budget controls, selective testing, Git branch lifecycle, context recovery and mandatory entry update discovery remain applicable. The update adds specific missing execution semantics, not an eight-stage mandatory approval workflow. Use actual host capabilities only. No agent, scheduler, telemetry, runtime service, extra review or new consent stage is required solely by this update. Do not install or activate any product, connect an external service or modify MASTER from a consumer. Use the existing adoption protocol in order (including UPDATE-0001 if pending); migrate only applicable clauses, preserve verified prior work and project-specific records, and keep optional STATE and TESTING optional. Record actual update adoption and local/remote synchronization separately.

## UPDATE-0003 — Proactive Strategic Alignment, Effective Activation & Bureau Execution Integrity

- Distribution version: 1.2.0 -> 1.3.0
- Predecessor MASTER commit: 448fd1ded1616ada4ce6e6fbc1682b5bd9b30e8e
- Date: 2026-12-05
- Scope: qualify effective instruction activation and application, enforce standing governance behavior, prevent unsupported autonomous Bureau claims and require timely strategic convergence assessment.
- Rationale: document presence and verified adoption are insufficient to establish actual instruction use; delayed strategic recommendations can permit avoidable stagnation and integration debt. Existing anti-drift, integration, context, consent, truthfulness and independent-review rules remain applicable.

| Path | Previous version | New version | Consumer action |
| --- | --- | --- | --- |
| AI_SPEC.md | 1.4.0 | 1.5.0 | Replace intact official copy; add SPEC-263–266; preserve SPEC-001–262. |
| AI_REASONING.md | 1.1.0 | 1.2.0 | Replace intact official copy; enrich REASON-089 with marginal contribution and timely strategic assessment. |
| templates/AGENTS.md | 1.4.0 | 1.5.0 | Migrate Section 4 mandatory active instruction binding and qualification; reconcile adopted versions. |
| templates/PROJECT.md | 1.3.0 | 1.4.0 | Migrate Section 2 proactive strategic convergence paragraph. |
| templates/BUREAU.md | 1.1.0 | 1.2.0 | Migrate Sections 7 and 14 actual execution identity and proactive specialist assistance. |
| templates/CONTEXT.md | 1.1.0 | 1.2.0 | Migrate Section 17 handoff and active-instruction evidence. |
| templates/RoadMapGuardian.md | 1.0.1 | 1.1.0 | Migrate Section 16 scoped activation/application and Bureau claim verification. |
| templates/TESTING.md | 1.1.0 | 1.2.0 | If adopted or mapped to an existing equivalent, migrate Section 23 representative activation and behavior qualification. |
| README.md | 1.2.0 | 1.3.0 | MASTER index only. |
| UPDATE.md | UPDATE-0002 | UPDATE-0003 | Retain verified journal; apply existing Sections A–D and record actual adoption and qualification separately. |

### Consumer activation and qualification

Apply existing adoption protocol in order. Preserve all customized project facts, milestones, specialist roles, decisions, stronger controls and evidence. Use the authorized host's existing instruction mechanism or explicit retrieval before affected substantive work. Do not assume that a repository copy, adoption record, update checker or Markdown hyperlink establishes active instruction use. Qualify observed activation and application with the actual entry path and proportionate representative behavior, using existing Guardian, testing or equivalent acceptance mechanisms. Record scope, observed evidence, limitations and evaluator type separately from document adoption. If actual host access or separate review is unavailable, state that precisely and do not claim technical enforcement, independence or global qualification. Do not introduce a new daemon, governance engine, forced review or user questionnaire. Do not claim a Chat is an autonomous Bureau. Surface material strategic findings before the affected continuation decision, preserve legitimate scientific negative results, and respect existing RoadMap change authority. MASTER stays read-only from consumers; no product build, deployment or installation solely for this update.
