# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-06-10d)

> Merge: block **A** at the TOP of §8 STATUS LOG; block **B** into §9 DECISION
> LOG; §11 Phase 0 updated (block **C**).
> HONESTY: CONTAINER-VERIFIED (`run_all_tests.py` now **21 targets, ALL GREEN**,
> green before and after). Every pre-existing module byte-identical this session
> (one NEW file + three lockstep gate/map lines). `FDM_PLA_CAPABILITY` and every
> dimensional `# VERIFY` line diffed byte-identical — explicitly re-checked,
> because this is the session that PREPARES to change them. **The printer arrived
> and the coupons are printed; the numbers themselves are not yet in.**

## BLOCK A — top of §8 STATUS LOG

- **[2026-06-10d] PHASE-0 MEASUREMENT TOOL built (`measurement_worksheet.py`, NEW) — the honest path from printed coupons to grounded capability numbers. CONTAINER-VERIFIED; gate + every `# VERIFY` value still byte-identical.** Printer in hand; coupons printed (wall wedges 0.5–3.0, the bore-size rig, overhang steps, bridge spans — confirmed from the user's photo; NO bracket in this batch, by design — the bracket is the judged output, not a capability coupon).

  **1. The tool, and what it deliberately is NOT.** It ingests hand-caliper readings of the coupons and emits PROPOSED capability numbers with their basis and statistics. It is an EVIDENCE PRODUCER: it imports nothing from the gate and writes no capability value — same discipline as print_orientation (facts, not judgment) and the store/ledger split. Writing the numbers into `FDM_PLA_CAPABILITY` and re-freezing the two golden signatures is the NEXT deliberate, logged step, not this one. This keeps the moment a locked part can move a recorded decision, never a side effect of a measurement script.

  **2. Honesty mechanisms, each self-tested.** REPLICATES over single reads: the tool reports SEM = std/√n and flags convergence at SEM ≤ 0.01mm, which is the principled answer to the user's "as many as it takes" — measure until the mean is pinned, the data says when to stop. CENSORED data stays censored: the smallest bore "opened but the caliper won't fit" is recorded `censored_small` — real evidence the hole printed, but NOT a measured diameter, and conservatively EXCLUDED from the measurable minimum (the true limit may be lower, and the report says so). SYSTEMATIC OFFSET (realized − nominal) is computed and reported — measured process bias (walls over-extrude, holes print undersize), useful later for dimensional compensation. EMPTY reads as "no data", never a fake-perfect zero. Derivation RULES are stated and conservative (we only allow what we've PROVEN prints): min wall = thinnest passing wedge; min vertical hole = smallest open+measurable bore; max overhang/bridge = steepest/longest passing step.

  **3. The orientation connection — what this batch can and cannot ground.** The bore rig prints holes VERTICALLY (axis along build Z), so it grounds the vertical hole limit ONLY. The tool refuses to reuse that number for the horizontal limit — it returns `min_printable_hole_horizontal_mm: None` with the explicit note that a side-oriented bore coupon is needed, and that the `# VERIFY` horizontal value should stand (conservative) until then. This is the orientation model (sessions a/b) and the measurement tool agreeing: the gate already treats vertical/horizontal holes differently; now we know exactly which one the physical evidence earns.

  **4. The deliverable + lockstep.** A 30-row data-entry CSV (`measurement_worksheet_BLANK.csv`) seeded with the known wall wedges and blank, instruction-bearing rows for the rig's bores/overhangs/bridges (blank nominal forces real labels in — a guessed nominal can't sneak into the record). The loader is total over a hand-edited sheet (blank cells, junk rows, extra r# columns). `derive_capability` added to OWNERSHIP (**16 canonical symbols singular**); `measurement_worksheet --selftest` is the 21st deliberate gate target; map row declares the producer-only relationship.

  **REMAINING — the loop is now one measurement session from closing.** (a) The user fills the sheet (3+ replicates/feature until SEM ≤ 0.01mm). (b) NEXT SESSION: run `report`, confirm the proposed numbers, write them into `FDM_PLA_CAPABILITY`, re-run the gate — both frozen signatures will trip on whatever moves — re-freeze them eyes-open, and log the project's FIRST MACHINE-VALIDATED entries. (c) Optional follow-on coupon: a side-oriented bore for the horizontal hole limit. (d) The machine-gated geometry probes (topology mirror + per-facet overhang on the real solid) remain separate from these tabletop capability numbers.

## BLOCK B — §9 DECISION LOG

- **Measurement is a producer; writing capability numbers is a separate, logged step (2026-06-10d).** `measurement_worksheet.py` proposes numbers with basis + statistics but imports nothing from the gate and mutates no value. The `# VERIFY` → MACHINE-VALIDATED transition happens next session as a deliberate edit with the golden re-freeze, so a moved limit is always a recorded decision. Rejected: a script that measures AND patches the table (couples evidence to the gate, and makes a locked-part move a side effect). Locked.

- **Photogrammetry rejected for capability numbers (2026-06-10d).** A photo on a calibration board gives ~±0.2–0.5mm (lens distortion, perspective, edge ambiguity) and — worse — would launder a pixel estimate into a MACHINE-VALIDATED-looking number, the exact generation-camp move this project refuses. Hand calipers with replicate averaging (±0.01mm achievable, traceable to a real instrument) beat it by an order of magnitude AND yield the process σ the gate wants. Method (SEM convergence), not optics, is the error control. Locked.

- **Censored and missing data are recorded as such, never imputed (2026-06-10d).** An unmeasurable-but-open bore is `censored_small` and excluded conservatively; an un-printed orientation (horizontal holes) yields `None` + a stated gap, not a reused number. The tool would rather say "not grounded" than emit a plausible fiction. Locked.

## BLOCK C — §11 Phase 0 status

- **Phase 0 — close the machine gate: TOOLING DONE, measurements pending (2026-06-10d).** The printer is here and the coupons are printed. The path from caliper to grounded number is built, self-tested, and in the gate. Exit criterion is now purely data-entry + the one confirm-and-re-freeze session: fill the worksheet → confirm proposals → write `FDM_PLA_CAPABILITY` → re-freeze both signatures → first MACHINE-VALIDATED entries. After that, Phase 1 (the family-scoped pilot in the strategy doc) is unblocked.
