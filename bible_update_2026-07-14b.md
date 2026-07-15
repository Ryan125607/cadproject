# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-07-14b)

> EXECUTION record, following directly from 2026-07-14a's checkpoint decision
> #2 ("conformance is the next work"). That file recorded the DECISION; this
> one records it actually being BUILT and machine-validated, same session.
> Block **A** → §8 STATUS LOG.

## BLOCK A — top of §8 STATUS LOG

- **[2026-07-14b] Conformance validation built for plate and shaft_collar — design brief §4 is now real for all 3 product-surface families.** `bracket` already had real conformance (`validate.py`, unchanged, pre-existing). Added `plate_family.check_plate_conformance` and `shaft_collar_family.check_collar_conformance`, both reusing `validate.py`'s generic geometry probes (`_material_at`, `_ring_all_material`, `Report`/`Check`) via import — `validate.py` itself was NOT edited (Layer 1, machine-gated). Each proves the two claims 2026-07-14a's decision log named: (a) unchanged-where-not-edited — the built solid's geometry, independently re-derived from the CURRENT reasons and measured off the real solid, matches what those reasons say it must be; (b) correct-where-edited — since every plate/collar dimension is looked up directly from the governing table for whatever designation is currently in the spec, the same re-derive-and-measure check inherently proves an edit was honoured correctly.

  Both are genuinely load-bearing, not theatre: self-tested with real PASS on correct parts AND real FAIL on deliberately tampered ones (plate: one mounting hole never cut, and the right part judged against the wrong edited spec; collar: no bore drilled, an off-centre bore, and the right part judged against the wrong edited spec) — mirroring `validate.py`'s own "prove the checks bite" self-test discipline exactly. Wired into `catalog_pipeline.run_family_spec`, replacing the `NOT_MODELLED` placeholder for these two families; `fastener`/`hex_nut` keep `NOT_MODELLED` PERMANENTLY (2026-07-14a: out-of-core, no further investment — not the same "unbuilt" gap this closes for plate/collar).

  **MACHINE-VALIDATED, same session:** `py -3.12 run_all_tests.py` → ALL GREEN, 24/24 (unchanged count — these conformance checks are kernel-dependent self-tests, same exclusion rule as `day3_bracket.py`/`validate.py`, run directly via `py -3.12 plate_family.py` / `py -3.12 shaft_collar_family.py` / `py -3.12 catalog_pipeline.py`, all passing). Both demo surfaces (`catalog_cli.py`, `catalog_app.py`) spot-checked live and confirmed to render the real `PASS` verdict correctly (previously always showed `NOT_MODELLED` for every non-bracket family).

  **Remaining open gap on the active coverage set (named in `CODEBASE_MAP.md`, not new):** the shaft-collar's set-screw clamping mechanism is still unmodelled geometry — conformance checks the collar BODY (bore/OD/width) correctly, but there is no geometric feature yet to validate the clamping mechanism against. Not addressed this session; the next natural target for shaft_collar if/when it gets more investment.

  **Second commit this session** (`git log` — the project's first commit, 2026-07-14a, landed the checkpoint decisions; this is the second, landing their execution). Full CI green at both commits.
