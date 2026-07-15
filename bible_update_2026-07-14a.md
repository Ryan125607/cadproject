# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-07-14a)

> A BUILD session (Claude Code) followed by a STRATEGIC CHECKPOINT (brainstorming
> agent) applied in the same session. Block **A** → §8 STATUS LOG; block **B** →
> §9 DECISION LOG; block **C** is the map marking (already applied to the live
> `CODEBASE_MAP.md` — this block is the paste-in record of what changed and why);
> block **D** is the machine-validation record for this session's CI gate.
> HONESTY: this is the first commit this project has ever made — everything
> below (including the original 2026-06-11a→2026-07-14 catalog-ingestion build)
> was sitting uncommitted until this session. See block D for why that matters
> and what "the discipline is the asset" required here.

## BLOCK A — top of §8 STATUS LOG

- **[2026-07-14, build] Catalog ingestion pipeline built** (`DESIGN_BRIEF_catalog_ingestion.md`'s handoff, executed in Claude Code): `part_model.py` (promoted `PartTopology`/`Orientation`, step 1), `registry.py` (Family Template Registry, component A), `catalog.py` (Catalog Dimension Adapter, component B), `catalog_pipeline.py` (family-aware recompute+diff orchestrator), `edit_intent.py` (English→spec-delta via Gemini, mirrors `ai_spec.py`'s discipline), `catalog_cli.py` and `catalog_app.py` (terminal and visual — live 3D viewer + "active notes" diff sidebar — demo entry points). Five family templates were built to prove the registry generalizes: `bracket` (reframed, unchanged geometry), `fastener_family.py` (DIN 912/ISO 4762, first new geometry beyond the bracket), `plate_family.py` (VESA), `hex_nut_family.py` (DIN 934/ISO 4032, first hex-prism geometry, empirically validated against the analytic hexagon-minus-bore volume), `shaft_collar_family.py` (bore/OD/width annulus, representative vendor proportions — the weakest-sourced table in the layer, flagged as such). NEMA34 was added to the existing bracket family (a pure data-table addition; zero new code, confirming the architecture's reuse). 24 SKUs total across 5 families by end of build.

- **[2026-07-14, checkpoint] Strategic checkpoint applied** (brainstorming-agent review of a progress report, applied same session — see blocks B/C/D below for the substance). Six decisions: (0) buyer re-confirmed as a custom-manufacturing SERVICE, not a distributor — the McMaster Product Information API thread (researched this session: a real, "approved customer," subscription-per-SKU official API exists) is CLOSED as irrelevant under this buyer, not pursued; (1) the repo's total absence of git history was treated as the top-priority defect and fixed FIRST, before further building — see block D; (2) breadth is FROZEN — conformance validation (design brief §4, previously skipped in the 1→2→3→skip→5-families build order) is the next work, bracket→plate→shaft_collar; (3) the family portfolio was corrected — `fastener_family.py`/`hex_nut_family.py` reclassified OUT-OF-CORE (architecture proofs, no fab-shop order exists for a custom-machined standard screw/nut); real product-surface coverage is 3 families (bracket/plate/shaft_collar, 12 of 24 SKUs); (4) unmodelled threads on the deprioritized families were reframed from "a stated simplification" to a PERMANENT DECISION (a fab shop taps to a callout, not to geometry); (5) every dimension table got a recorded SOURCE + EDITION note (ISO 4762, ISO 273:1979, ISO 4032, VESA FDMI v1 Rev.1 2006, ANSI/NEMA MG 1-2016; shaft collar explicitly has none); (6) the pre-existing `assess_dfm`/`pilot_log.py` record-vs-repo gap (service.py never actually gained the parameter the bible implied it had) was closed with the minimal wiring, not DFM investment — see block D.

## BLOCK B — §9 DECISION LOG

- **Buyer is a custom-manufacturing service, not a catalog distributor — re-confirmed, McMaster API thread closed (2026-07-14).** This was locked 2026-06-11a and Day 8 before that (distributors' incentive is the standard in-stock part, not edits). A progress-report misstatement this session briefly reframed it as "a sale pitch to a distributor," which the checkpoint corrected. Consequence: the catalog is an ONBOARDING AFFORDANCE ("start from a part you recognize"), never a data dependency — public standards remain the only source, permanently, removing any future legal/commercial dependency on a distributor's data API. Locked, closed, not revisited absent a new buyer decision.

- **Conformance before breadth — design brief §4 ordering restored (2026-07-14).** The build executed steps 1→2→3→(skipped 4)→5, with "5" fanning out to five families instead of the two the brief named as sufficient to prove generalization. Five families already proved the architecture generalizes (job done); conformance is now the next and only new-build work. Two provable claims per family: (a) unchanged-where-not-edited — geometry still matches the standard base within tolerance; (b) correct-where-edited — the edit satisfies its governing standard/fit. `NOT_MODELLED` stays honest (never a fake pass) for anything not yet real. Rationale: for a fab buyer, conformance is a REMAKE-RATE argument — a wrong part is a remake, which destroys job margin; that is their ops team's actual number, and the thing this product can prove that a raw "download the STEP and edit it yourself" flow cannot.

- **Family portfolio corrected: fastener + hex_nut are OUT-OF-CORE architecture proofs, not product-surface coverage (2026-07-14).** 12 of 24 SKUs (fastener + hex_nut) are economically inert for a custom-fab buyer — nobody orders a custom-machined M6 socket-head screw (~$0.15 stock vs. ~$40+/weeks machined) or hex nut. Both families did their real job already: fastener proved the registry on the cleanest possible standards geometry; hex_nut proved it on a second, harder geometry class (hex prism). Reclassified using the same map-marking pattern 2026-06-11a used for the DFM modules — kept in the tree, kept green in CI, not extended, not counted as coverage. Real coverage is 3 families: bracket, plate, shaft_collar. Next family to ADD is spacer/standoff (the Day-8 GTM exemplar) — AFTER conformance is real on the current three, not before.

- **Threads are a permanent decision, not deferred work (2026-07-14).** For a fab buyer, a thread is a CALLOUT the shop taps to spec — modelling helical thread geometry adds file weight and zero manufacturing information for this customer. The existing "smooth cylinder at nominal diameter, no cut thread, no hex-socket recess" simplification in `fastener_family.py`/`hex_nut_family.py` is retroactively correct AS-IS and is now documented as a standing decision, not a TODO.

- **Dimension-table provenance recorded; buying primary standards documents is a business decision, escalated not spent (2026-07-14).** Every table in the catalog layer now carries a SOURCE + EDITION note in its module docstring and inline at the table definition (see block C). The conformance claim (above) inherits its source's authority, so "standards-correct, sourced from a secondary reference table" needed to be said explicitly rather than left implicit. Whether to purchase the ~$100-500 primary ISO/DIN/NEMA/VESA documents to upgrade `# VERIFY` to fully confirmed is NOT decided here — flagged for the builder/buyer to weigh. Shaft collar's total absence of a governing standard is called out explicitly, twice (module docstring + map), specifically so it does not quietly become the template for future families.

- **assess_dfm gets minimal plumbing, not DFM investment (2026-07-14).** `pilot_log.py`'s self-test called `service.submit(spec, assess_dfm=True)` — a parameter `service.py` never actually defined, a genuine record-vs-repo drift the checkpoint flagged as a discipline violation (the bible/tests implied this shipped; the code didn't have it). Fixed by wiring `submit()`'s new `assess_dfm` flag to the ALREADY-BUILT, already-tested `process_capability.assess()`, filling `contract.py`'s ALREADY-RESERVED `ProcessCapabilityReport` slot (`contract.build_manifest` gained one optional parameter). No new DFM judgment was written; DFM remains OUT-OF-CORE per 2026-06-11a, off by default, and never changes the ok/refused/error outcome. This closes the drift without reopening the DFM investment question.

## BLOCK C — MAP MARKING (already applied to the live `CODEBASE_MAP.md`)

    gen_calibration.py        OUT-OF-CORE (2026-06-11a); NOT IN REPO — do not
                               reconstruct; was never built before that pivot.
    fastener_family.py        OUT-OF-CORE (architecture proof, 2026-07-14) —
                               kept, not extended, not counted as coverage.
    hex_nut_family.py         OUT-OF-CORE (architecture proof, 2026-07-14) —
                               same disposition as fastener_family.py.
    plate_family.py           PRODUCT SURFACE (real coverage) — conformance
                               validation is next-work, 2nd of 3.
    shaft_collar_family.py    PRODUCT SURFACE (real coverage) — conformance
                               validation is next-work, 3rd of 3; its COLLAR
                               table has NO governing standard (flagged,
                               explicitly not the pattern for future tables).

Every dimension table (`rules.NEMA`, `fastener_family.DIN912`,
`plate_family.VESA`, `hex_nut_family.DIN934`, `shaft_collar_family.COLLAR`)
now carries an inline SOURCE + EDITION comment at its definition, and a fuller
version in its owning module's docstring. `CODEBASE_MAP.md` reconciled
end-to-end against the live repo (2026-07-14): every row now points at a real
file or is explicitly marked absent/out-of-core; `gen_calibration.py` was the
only drift found. `service.py`/`contract.py` rows implicitly updated by the
`assess_dfm` wiring (block B) — no ownership changes, additive only.

## BLOCK D — MACHINE VALIDATION + THE FIRST COMMIT

- **Full CI gate: ALL GREEN, 24/24 targets** (`py -3.12 run_all_tests.py`), machine-validated on the builder's real Windows machine (build123d 0.10.0, Python 3.12.10) 2026-07-14 — the first time this project's gate has been fully green in this checkout. Prior to the `assess_dfm` fix (block B), `pilot_log` was the one red target.
- **This is the project's FIRST git commit.** The repo had zero commits despite two full build rounds (the original catalog-ingestion build, then this checkpoint's fixes) sitting uncommitted. The checkpoint named this the top-priority defect: "this project's product claim IS auditable determinism — if the code doesn't match the record, the discipline is theater, and the discipline is the asset." Fixed before any further building, per instruction. Everything in this update — the build, the reconciliation, and the checkpoint decisions — lands in ONE commit, alongside this bible update file, so the commit message itself is a second, permanent copy of this record.
- **Also found and fixed this session, unprompted by the checkpoint but in the same spirit:** a bulk find-and-replace used to rename two colliding function names in `catalog_app.py` had silently double-matched and broken the visual app's edit-success code path (`NameError` on the first successful edit). Caught by re-running the functional test after the rename, not by re-reading the diff. Recorded here because it's exactly the class of drift this checkpoint exists to catch — machine-validation caught it before commit, not after.
