# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-06-11a)

> A PRODUCT-DIRECTION decision + a workflow change. No code changes this session
> (building moves to Claude Code). Block **A** → §8 STATUS LOG; block **B** →
> §9 DECISION LOG; block **C** is the map marking for Claude Code to apply
> against the live repo; block **D** is the workflow note.
> HONESTY: nothing in the tested tree was touched — the 21-target gate stands as
> last left (2026-06-10d). This is a strategy/record session.

## BLOCK A — top of §8 STATUS LOG

- **[2026-06-11a] PRODUCT DIRECTION LOCKED: the catalog-edit "vibe part editor," NOT the intent-to-part generator. The DFM/capability/measurement line is marked OUT-OF-CORE (kept, deprioritized). Next real work: the catalog ingestion pipeline.** This ratifies the Day-8 GTM instinct and corrects a framing drift: the mid-sessions (the bracket, the process-capability gate, the print-and-measure worksheet) had quietly assumed **Product B** (generate a part, then certify it's manufacturable), while the actual product is **Product A** (edit an existing catalog part, hand back a modified CAD file; the manufacturing PARTNER owns DFM). Confirmed with the builder: output = an edited CAD file of an existing catalog part; DFM responsibility = the partner's; dimensions = a mix of published catalog specs and derived standards. Under Product A, printing coupons and measuring them with calipers to certify a process envelope is **not needed** — those numbers certify OUR process, which isn't part of this product. The measurement path is stood down before any calipers were used on it in anger.

  **What survives the pivot unchanged (the spine):** the compile-from-reasons engine (`rules`/`resolve`), per-number provenance (`provenance`, `_driven_by`), the design fingerprint + idempotency (`contract`, `store`), principled refusal + the outcome taxonomy, the manifest, and the edit→recompute→export→validate loop (`pipeline`, `service`, `day3_bracket` geometry authoring). A catalog-edit product wants ALL of this — arguably more than Product B did: "here is your edited part, here is exactly which dimensions moved and why, fingerprinted for audit" is a strong pitch to a manufacturing partner.

  **What goes out-of-core (kept, not deleted):** `process_capability.py`, `print_orientation.py`, `measurement_worksheet.py`, and the FDM calibration coupon path (`gen_calibration.py` + the `# VERIFY` capability table). They pass, they're documented, they become an OPTIONAL manufacturability value-add if a future partner wants it — dead weight for the core product otherwise. Marking, not removal (block C), so nobody mistakes them for the spine and nobody re-derives them later thinking they're missing.

## BLOCK B — §9 DECISION LOG

- **Product A (catalog-edit), not Product B (intent-to-part generator) (2026-06-11a).** The engine is the *smart edit interface* for people who don't know CAD, sold to the custom-manufacturing side (per Day 8: NOT to the catalog distributor, whose incentive is the standard in-stock part). Output is an edited CAD file; the partner runs their own DFM. Consequence: the DFM capability gate and its empirical print-measured numbers are OUT-OF-CORE. The measurement worksheet was the right tool for the wrong product; it is retained for a possible future manufacturability add-on, not on the critical path. Locked.

- **Empirical capability numbers are only needed if WE certify manufacturability; under Product A we do not (2026-06-11a).** This is the clean test for whether any future measurement work is warranted: only if the product itself promises a specific part is makeable on a specific process. It doesn't. So published catalog/standards dimensions (exact, sourced) are the right and sufficient basis for the output geometry. Locked.

## BLOCK C — MAP MARKING (apply in Claude Code against the live CODEBASE_MAP.md)

Add a status column note (or a short "MODULE STATUS — post-2026-06-11a pivot" section) marking these as **OUT-OF-CORE (optional manufacturability add-on; not on the catalog-edit critical path)**:

    process_capability.py      OUT-OF-CORE   (DFM gate; partner owns DFM under Product A)
    print_orientation.py       OUT-OF-CORE   (build-orientation model; feeds the DFM gate)
    measurement_worksheet.py   OUT-OF-CORE   (Phase-0 caliper evidence tool)
    gen_calibration.py         OUT-OF-CORE   (FDM calibration coupon STLs)
    FDM_PLA_CAPABILITY table    remains # VERIFY, now also OUT-OF-CORE

Leave them in the tree and in `run_all_tests.py` (they pass; keeping them green
costs nothing and preserves the option). Do NOT delete; do NOT extend on the
core path. Everything else in the map is CORE and carries forward.

## BLOCK D — WORKFLOW

- **[2026-06-11a] Build work moves to Claude Code** (in-repo, iterative). These chat sessions are reserved for strategy, product/GTM ideation, business operations, and human-facing work (UI, pilot outreach, eventual implementation). Handoff artifacts from chat (design briefs, decision records, map markings) are applied to the repo via Claude Code. The project's conventions travel with the code and must be preserved by whoever builds (see the ingestion brief's "conventions to preserve").
