# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-07-15b)

> Third checkpoint of the day. Confirmed and machine-verified the 2nd
> checkpoint's two corrections (set-screw hole + family-selection rule) for
> real on the user's machine -- not just re-read the commit message -- then,
> per explicit go-ahead, built FAMILY 4: bearing_housing_family.py, a 2-bolt
> flange bearing housing. Block **A** → §8 STATUS LOG; block **B** → §9
> DECISION LOG.

## BLOCK A — top of §8 STATUS LOG

- **[2026-07-15b] Verified the 2nd checkpoint's claims by real execution, not
  by trusting the commit message.** Running `python run_all_tests.py` (the
  default interpreter, Python 3.14) gave a false RED on the `registry` target
  (`ModuleNotFoundError: No module named 'build123d'` -- no prebuilt wheel for
  3.14 yet, exactly as `requirements.txt` already warns). The real gate,
  `py -3.12 run_all_tests.py`, is genuinely ALL GREEN, 24/24. Then directly
  drove `catalog_pipeline.edit_and_recompute` on `shaft_collar` (bypassing the
  networked NL layer, which needs API credentials this session doesn't have):
  moved a real set screw from 0° to 90° on `COLLAR-BORE8`, and conformance
  re-measured the actual rebuilt solid at the new angle and passed -- the
  claim in `bible_update_2026-07-15a.md` was accurate, now independently
  reproduced. Two of the session's own memory files describing this project
  as a non-git, flat OneDrive folder with missing core modules were stale
  (true of an earlier session, not this checkout) -- corrected.

- **[2026-07-15b] FAMILY 4 BUILT: `bearing_housing_family.py`, a 2-bolt
  flange bearing housing.** Per the corrected family-selection rule (§5a):
  bore mates to an ISO-15-series bearing OD (608, 6000-6003, 6200-6203 -- a
  public dimensional series), the boss/flange BODY is the custom, billable
  fab-shop work. Recommended over a T-slot extrusion bracket in the 2nd
  checkpoint's evaluation (block C of `bible_update_2026-07-15a.md`);
  confirmed by explicit go-ahead this session before any building started.

  Geometry: a cylindrical boss with a THROUGH bore sized to the bearing's
  outer diameter, plus two rectangular mounting ears (each with a through
  bolt hole), unioned -- same boolean-only build vocabulary as every other
  family here (no fillets/chamfers), same frame convention as
  `shaft_collar_family.py` (bore on the Z axis).

  **The wall thickness is genuinely load-derived** -- the family's proposed
  differentiator, now real: a NEW, first-order RADIAL hoop-stress model
  (a thin ring under an equivalent internal pressure from the bearing's
  radial reaction), explicitly independent of `rules.py`'s cantilever-bending
  model (a different loading mode -- declared as a SECOND stress-model owner
  in `CODEBASE_MAP.md` and `test_no_duplication.py`'s OWNERSHIP table, not a
  duplicate). Reuses, by declared narrow import, the parts of `rules.py` that
  are genuinely general-purpose (`PROCESS_MATERIAL`, `allowable_stress_mpa`)
  -- does NOT reuse `rules.LOAD` or the cantilever formulas, which are
  physically specific to the bracket's bending problem. This is the first
  non-bracket family to exercise the OPTIMIZE-within-reason spine behavior:
  self-tested and MACHINE-VALIDATED (live, via `edit_and_recompute`, not just
  the module's own self-test) that the wall sits at the manufacturing floor
  (`derived`) under a light load or a strong material, and genuinely
  THICKENS (`optimized`, 3.0mm → 4.29mm on a real FDM/PLA/608-bearing spec
  going light → heavy at SF 3.0) when the hoop-stress bound actually binds --
  both paths real, not stubbed, and the edited part re-passes real
  conformance on the NEW geometry, not a rebuild-and-trust.

  Conformance validation (design brief §4) is real: bounding box, volume
  (independently composed: boss + 2 ears − bore − 2 mount holes), the bore
  open top and bottom, the wall ring intact around the bore, and both mount
  holes present/held. Self-tested with real PASS on two different bearing
  sizes and FOUR tamper cases (wrong edited spec, no bore, one missing mount
  hole, off-centre bore), each failing on exactly the check it should. A real
  resolve-time REFUSAL exists too (an absurd safety factor driving the wall
  past the housing's own height is refused, not built as garbage geometry).

  Wired into `registry.py` (3 editable fields: bearing size, radial load,
  mount fastener size), `catalog.py` (8 new SKUs, `BRG-<designation>`, CNC/
  aluminium default -- 32 SKUs across 6 families total, 20 of them real
  product-surface coverage), `catalog_pipeline.py` (real conformance
  dispatch), and `test_no_duplication.py` (ownership rows). `CODEBASE_MAP.md`
  Layer 5 gained a full row; the Layer 1 `rules.py` row now cross-references
  the second stress-model owner for discoverability.

  **Current scope, stated honestly (not silently deferred):** one bearing per
  housing, 2-bolt flange only (not 4-bolt), no shaft-retaining shoulder/snap-
  ring groove, no seal counterbore -- natural next increments, not built this
  pass.

  Full CI: ALL GREEN, 24/24 (`py -3.12 run_all_tests.py`). Every kernel-
  dependent module re-run standalone and green (`bearing_housing_family.py`,
  `plate_family.py`, `shaft_collar_family.py`, `fastener_family.py`,
  `hex_nut_family.py`, `catalog_pipeline.py`, `registry.py`, `catalog.py`) --
  no regressions from the earlier families.

## BLOCK B — §9 DECISION LOG

- **A family's wall-thickness stress model is owned by that family, not
  forced through `rules.py`'s cantilever formulas, when the loading mode
  genuinely differs (2026-07-15).** `rules.py`'s cantilever model
  (`cantilever_stress_mpa`/`min_thickness_for_stress_mm`/`cantilever_geometry`)
  is specific to a motor hanging off a bracket's bending shelf; a bearing
  housing's boss wall resists a RADIAL load in hoop tension, a different
  mechanics problem entirely. Reusing the cantilever formulas there would
  have been a name-shaped coincidence, not a shared fact -- the "single
  ownership" rule is about not duplicating the SAME judgment, not about
  forcing every stress calculation through one formula regardless of
  physics. What IS shared and reused (declared, narrow): material yield
  numbers (`PROCESS_MATERIAL`) and the yield/SF arithmetic
  (`allowable_stress_mpa`) -- genuinely general-purpose, not bending-
  specific. Locked as the general test for "is this a duplicate or a second,
  legitimately independent model": same physical quantity + same formula =
  duplicate; same INPUT DATA (a material's yield strength) feeding two
  different, declared, physically-distinct formulas = legitimate reuse, not
  a duplicate. `bearing_housing_family.py`'s `RADIAL_LOAD_N` is deliberately
  NOT named or shaped to be confused with `rules.LOAD` for this reason.

- **A "done" claim from a prior session (even one's own) gets re-verified by
  execution before being trusted, not re-read from the commit message
  (2026-07-15).** Applied `[[feedback_machine_verification]]` against the
  2nd checkpoint's own "Full CI: ALL GREEN, 24/24" claim and found it true
  only under the pinned interpreter (`py -3.12`), false under the machine's
  default `python` (3.14, no `build123d` wheel yet). Not a code defect --
  `requirements.txt` already documents the pin -- but a reminder that a
  green commit message is a claim about a specific invocation, not a
  standing fact; re-run it before building on top of it.

---
*Family 4 build complete and machine-verified end-to-end (self-tests, full
CI, and a live edit-and-recompute smoke test through the real pipeline, not
just the module's own harness). Breadth stays paused pending the next
checkpoint per the project's established discipline.*
