# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-06-09c)

> Merge instructions: drop block **A** at the TOP of §8 STATUS LOG (newest first);
> add the four bullets in block **B** to §9 DECISION LOG; replace the matching
> §10 OPEN QUESTIONS bullets with block **C**; add block **D** as a new
> §11 PRODUCTIZATION ROADMAP at the end of the file.
> HONESTY NOTE baked in: this session OPENS the post-demo PRODUCTIZATION phase.
> The three new modules are CONTAINER-VERIFIED (self-tests ran in the sandbox,
> and the goldens are REAL — captured from the pure `resolve()`, reproducing the
> bible's locked wall numbers 3.0/3.46/4.9/1.0) but NOT MACHINE-VALIDATED through
> a real kernel build, and NO LIVE CORE FILE WAS EDITED. The core
> (`rules`/`claims`/`pipeline`/`app`/`day3_bracket`/`validate`) is byte-identical
> to Day 9. Do not let a future chat read this as "the service shipped."

---

## BLOCK A — paste at the top of §8 STATUS LOG

- **[2026-06-09c] PRODUCTIZATION PHASE OPENED — end-use LOCKED (feed a custom-manufacturing agent), Phase-A foundation built: a versioned output contract, an AI-free integration surface, and a real non-drift gate. CONTAINER-VERIFIED; NOT MACHINE-VALIDATED; NO LIVE CORE FILE EDITED.** The demo roadmap (Days 1–10) is essentially complete and the prior "safe-lane reference module" well is DRY (confirmed: `bolt_mechanics.py` and `overturning_moment.py` were found to be two independent modules answering the SAME wall-bolt-spacing question and reaching the SAME conclusion — duplication from between-sessions drift, harmless but a signal). This session pivots from "prove the thesis" to "make it a product an Xometry/OshCut-class service can integrate," per the locked end-use (§9a, Day-8 GTM chat). Three NEW standalone modules, all PURE-pattern (stdlib + the documented envelope shape; import NOTHING of the core's internals beyond the pure `_driven_by` shaper and pure `resolve`), all self-testing in-container:

  **1. `contract.py` — the versioned output contract (the "part passport").** `build_manifest(envelope) -> PartManifest`: one versioned, JSON-serialisable shape across all three Day-6 outcomes (ok/refused/error). Carries the input reasons, the full `driven_by` trace (the moat artifact, §3.6), the validation report, geometry (volume/bbox), artifact refs, a stable `OUTCOME_CODES` taxonomy (mapping the EXISTING refusal/error SIGNALS — `resolve().unresolved` kinds, `buildability`, `conflict_report`, the pipeline error branches — to documented machine codes a partner branches on, never by parsing English), and an inert reserved `ProcessCapabilityReport` slot for the Phase-B DFM gate. Headline mechanism: **`design_fingerprint()`** — a kernel-free SHA-256 over the canonicalised (sorted/rounded) provenance trace. Because geometry is a consequence of the reasons, the trace IS the design identity, so two outputs are provably the same design WITHOUT a kernel; a changed value OR a changed reason (even a reworded explanation) moves the print; row order / float spelling do NOT. CONTRACT_VERSION 1.0.0.

  **2. `service.py` — the primary integration surface (AI-FREE).** `submit(spec) -> manifest dict`. The decision it encodes: a manufacturing agent POSTs a structured spec and consumes a structured manifest; the NL layer (`ai_spec.emit_spec`) is DEMOTED to optional human convenience (it is the least reliable link — free-tier 503s, an LLM that must stay deterministic — and has no place on the integration path). Wires exactly `run_spec` (the Day-7 NO-AI seam, proven to carry no model in the loop) → `build_manifest`, adding only an input-boundary guard: a malformed REQUEST returns a structured `ERROR_BAD_REQUEST` manifest (never a raise), while a content REFUSAL stays a normal `refused` manifest. The single kernel-reaching call sits behind a monkeypatchable `_run_spec` seam, so every branch is provable with no build123d.

  **3. `goldens.py` — the non-drift gate (PURE, REAL, runnable NOW).** Freezes the design fingerprints of the four locked demo specs (nema17_pla light/moderate/heavy + nema23_alu light) and fails LOUDLY if any drifts. Runnable in-container with no kernel because the fingerprint comes from the pure `resolve()` trace — the frozen goldens reproduce the bible's locked wall numbers exactly, so they are REAL and identical on the user machine. `--capture` re-freezes after an INTENTIONAL rules change (to be logged in §9). Complements `calibrate_stress.py` (which guards the STRESS MODEL's numbers) by guarding the whole DESIGN IDENTITY; their relationship is stated in-file to prevent the duplication that produced the two bolt modules.

  **4. Integration tooling around the single surface (same session).** `cli.py` — the local front door (`cli.py spec.json` → manifest; exit 0/2/3 for ok/refused/error) and the tool that CLOSES Phase A on the machine. `api.py` — the partner-facing HTTP surface, stdlib `http.server` only (no framework dependency); `POST /submit`, `GET /version`, `GET /healthz`; a refusal/error is HTTP 200 with the manifest in the body (a *designed outcome*), only malformed transport is 4xx. `store.py` — fingerprint-keyed manifest persistence: an audit trail (content-addressed by design identity) AND idempotent re-quote (the pure fingerprint is checked BEFORE building, so a repeat spec returns the stored manifest with NO kernel call). `test_robustness.py` — an adversarial fuzz battery proving `submit()` is TOTAL (never raises on any input; always a valid manifest) while `build_manifest` correctly still raises on a non-envelope (programmer error vs user data). `run_all_tests.py` — one-command CI gate over the whole pure suite (now 17 targets incl. the non-drift gate). CLI and API are two TRANSPORTS of the one `service.submit` surface, not duplicate logic — local + network access to the same AI-free contract. `example_spec.json` ships a valid §3.1 spec.

  **DE-RISK (container, no kernel / no key):** `contract.py`, `service.py`, `goldens.py` self-tests all PASS; the existing pure suite is UNCHANGED and still green (`test_day7` 11/11, `test_day8` 11/11, `test_day9` 14/14; `rules`/`claims`/`provenance`/`calibrate_stress`/`bolt_mechanics`/`topology_mechanics`/`overturning_moment` self-tests all PASS). The core is byte-identical to Day 9.

  **REMAINING (to close Phase A on the user Windows machine):** `py -3.12 run_all_tests.py` (the one-command gate — all 17 pure targets should stay green); then `py -3.12 cli.py example_spec.json` TWICE on a kernel-bearing run and confirm the `design_fingerprint` AND the STEP volume match across both runs (the determinism guarantee, end-to-end); optionally `py -3.12 api.py` and POST `example_spec.json` to `/submit`. STILL CARRIED from prior sessions (NOT done): Day-10 5× rehearsal; apply the # VERIFY numbers to `rules.py` (PLA 40 / alu 270; loads 40/100/200 — NOTE: applying these will deliberately MOVE the moderate/heavy goldens, so re-`--capture` and log it); the bolt-utilization port; the topology build. NEXT: Phase B — the sheet-metal DFM / process-capability gate (chosen this session; see §11).

---

## BLOCK B — add these four bullets to §9 DECISION LOG

- **End-use LOCKED: a productized service that feeds a custom-manufacturing agent (Xometry / OshCut / SendCutSend / Protolabs / Fictiv), NOT a standalone demo (2026-06-09c).** Ratifies the Day-8 GTM analysis (§9a): re-derive correct variants from reasons (never edit a partner's dumb solid), pitch the party whose incentive aligns (a fab service that monetizes MAKING the part), wedge = correct/explainable/no-skills fit-parts for the long tail. The build target is therefore a contract-bearing SERVICE, not a Gradio app; the app stays the human demo. Locked.

- **The supported integration surface is the AI-FREE structured-spec path; the NL layer is optional convenience (2026-06-09c).** `service.submit(spec)` is the primary surface a partner integrates. The LLM front-end is the least reliable link and is kept OFF the integration path (it remains for humans typing English). This makes the determinism guarantee real: same spec in → same design out, no model re-interpretation. Locked.

- **A design is identified by its PROVENANCE TRACE, not its geometry — `design_fingerprint` is the kernel-free determinism/audit primitive (2026-06-09c).** Since geometry is a consequence of the reasons (the prime invariant), the trace fully identifies the design; hashing it proves sameness without a kernel and gives idempotent re-quotes, a cache key, and an audit trail. A changed reason moves the print even if the number lands the same (audit integrity). This is the foundation the non-drift gate and the contract both rest on. Locked.

- **Process-capability / DFM is the Phase-B value-add, and SHEET METAL grounds the first rules (2026-06-09c).** `validate.py` checks a part against its OWN reasons; a fab agent needs the opposite-facing check — is this makeable on THEIR process. That is the §3.4 claims pattern pointed at a PROCESS ENVELOPE, emitting the same localized/costed report a geometric conflict does. First process = sheet metal (OshCut/SendCutSend): finite gauge set + published min bend radii + min hole-to-edge make the rules the cleanest to ground, and the partner incentive is sharpest. Reserved as an inert `ProcessCapabilityReport` slot in `contract.py` so it lands additively. Locked as the Phase-B target (the rules themselves are # VERIFY, the engineer's to own).

---

## BLOCK C — replace the matching §10 OPEN QUESTIONS bullets

- **Wall-bolt spacing derivation — RESOLVED, and the duplicate analysis is noted (was two separate modules).** `bolt_mechanics.py` AND `overturning_moment.py` independently settled this (geometry governs at demo scale; keep spacing STATED; the real residue is a bolt-utilization VALIDATION check). They are redundant (built in different sessions); KEEP ONE as the reference (`bolt_mechanics.py`, the more recent), treat `overturning_moment.py` as superseded. The bolt-utilization port into `validate.py` is still carried but is now a Phase-A/B nicety, not a blocker.

- **(carry unchanged) Categorical consequences vs the float-only keystone (RECURRING).** `bolt_count`, `ribs`, `draft_required`, `bolt_size` still outside §3.6. NOTE: the manifest (`contract.py`) carries the full spec, so a partner already SEES categoricals via the input reasons; the open question is now narrowly about whether the *trace* needs them, not whether the output exposes them. Decide before a non-4-bolt standard or a ribbed topology enters.

- **(carry unchanged) Topology selection as a `driven_by` consequence (stress-model half DERIVED & VERIFIED on the shelf; build STILL MACHINE-GATED).** Unchanged from 2026-06-09b. Note it is now also a Phase-C (judgment-breadth) item: a second topology is both a thesis flex and a moat-deepening part family.

---

## BLOCK D — add as a new section §11 PRODUCTIZATION ROADMAP (post-demo)

## 11. PRODUCTIZATION ROADMAP (post-demo — the path to the locked end-use)

The demo proves the thesis to a human. The end-use (§9, §9a) needs a SERVICE a
manufacturing agent integrates. Four phases, ordered so each is a prerequisite
for the next and each independently raises robustness/reliability (the stated
product priority). Robustness lives in A and B (what a partner's reliability team
stress-tests); growth lives in C and D.

- **Phase A — Productize the core as a contract (DONE in container 2026-06-09c; machine-gate open).** Versioned spec-in / manifest-out contract (`contract.py`); AI-free integration surface (`service.py`); kernel-free determinism via `design_fingerprint`; non-drift gate (`goldens.py`). Close on the machine per BLOCK A.

- **Phase B — The sheet-metal DFM / process-capability gate (NEXT).** Extend the §3.4 claims pattern to a PROCESS ENVELOPE: gauge set, min bend radius, min hole-to-edge, min feature/slot, bend-relief — for laser-cut + bent sheet (OshCut/SendCutSend). Emit the same localized + costed report a geometric conflict does ("0.8mm wall < your 1.0mm min → thicken, +3% mass"). Fill the reserved `ProcessCapabilityReport` slot. Rules are # VERIFY (the engineer's). This is the piece that makes the output an ORDER a partner can accept, not just a STEP file.

- **Phase C — Deepen the judgment library (the moat).** More standards, more (process, material) pairs, and the catalog-seeded PART FAMILIES from the Day-8 chat (standoffs, spacers, adapters, plates) authored as parametric templates — never learned from geometry (§2). Breadth here is what turns "impressive toy" into "defensible asset" (§9a). The second topology (L+gusset) is both a thesis flex and a family.

- **Phase D — The front door.** Catalog-seeded onboarding ("start from a part you recognize" → maps to one of our templates → edit the reasons → re-derive a variant), with the NL convenience layer sitting on top of the now-solid contract. Per the Day-8 decision: seed from catalog DATA, never edit the dumb solid.
