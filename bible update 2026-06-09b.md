# BIBLE UPDATE — paste into PROJECT BIBLE  (session 2026-06-09b)

> Merge instructions: drop block **A** at the TOP of §8 STATUS LOG (newest first);
> add the two bullets in block **B** to §9 DECISION LOG; replace the matching
> §10 "Topology selection" bullet with block **C**. Nothing else in the bible changes.
> HONESTY NOTE baked in: this session is CONTAINER-VERIFIED (self-tests ran in the
> sandbox) but **NOT machine-validated** (nothing ran on the user's real machine /
> kernel / key) and **no live file was edited**. One pure reference module was
> built. The topology *build* remains MACHINE-GATED exactly as the prior bible
> directs — this session only put the *stress-model half* on the shelf. Do not let
> a future chat read this as "topology done" or "done on the machine."

---

## BLOCK A — paste at the top of §8 STATUS LOG

- **[2026-06-09b] Between-days session — one pure reference module built (`topology_mechanics.py`); the topology stress-model half is now derived & verified, the BUILD stays machine-gated. CONTAINER-VERIFIED; NOT MACHINE-VALIDATED; NO LIVE FILE EDITED.** A continuation of the sanctioned "make safe progress while the machine is unavailable" method (§9, locked last session). No project file was in hand, so the only honest lane was a pure, import-nothing (stdlib `math` only), container-runnable, self-testing reference module touching NONE of `rules`/`claims`/`pipeline`/`app`.

  **What was built — `topology_mechanics.py` (reference/decision tool, NOT a pipeline stage).** Closed-form bending mechanics for the three `driven_by` candidate forms: flat plate (reuses the documented σ = 6WL/bt²), equal-leg **L-section** (sharp-corner idealization: composite centroid, I about the centroidal axis, c, S), and **L+gusset** (deliberately BOUNDED — see §9). It builds no geometry, defines no selection rule, wires into nothing, and guesses no project signature. It is to the topology question what `bolt_mechanics.py` is to the spacing question: verified physics on the shelf, to be PORTED into the eventual machine-gated build rather than derived live then.

  **Headline finding (exact, load- & length-independent).** A topology's strength advantage is a pure SECTION-GEOMETRY property — the bending moment M = W·L cancels out of any capacity ratio. Folding a flat plate (width a, wall t) into an equal-leg L (leg a, wall t) multiplies section modulus by **5.4× (a/t=4) up to ~25× (a/t=16)** for only **~1.75–1.94× the material**, with the advantage GROWING as slenderness a/t rises. The load never enters the ratio, so load cannot change the advantage — it can only decide whether you NEED it (i.e. whether the flat-plate required wall has lifted off the manufacturing floor). This is the mechanical grounding for `driven_by`: light → flat stays on the floor; heavier → flat lifts off → fold an L; heaviest → corner governs → add a gusset.

  **Verification depth (why this counts as verified, not asserted).** 10 self-test groups, all PASS. The strong one (T3): the L-section's I from the closed-form parallel-axis decomposition is cross-checked against an INDEPENDENT numerical area-integration of the L region (1200×1200 grid) and agrees to **<0.5%** — two unrelated methods on the "non-trivial" section math. Centroid is also checked against the textbook sharp-equal-angle closed form ȳ=(a²+at−t²)/(2(2a−t)) to 1e-12 (50×50×5 → 14.342 mm). Load-independence is a STRUCTURAL guarantee, not a happenstance: T7b asserts `topology_trade` takes no W or L argument at all.

  **Honesty guards inside the module.** It prints an EXACT ratio table (the trustworthy deliverable) AND a separately-fenced ILLUSTRATIVE absolute table that uses a made-up cantilever length/width and a stated floor — loudly labelled *NOT the locked demo numbers* (the real L/W/b live in `calibrate_stress.py`, not in hand this session), so no one mistakes it for reproducing 3.46/4.90/2.11. Only the locked PLA σ_y = 40 MPa is real in that table.

  CARRIED / STILL OPEN (unchanged by this session): Day-9 machine validation; Day-10 5× rehearsal; apply # VERIFY to `rules.py`; the proven-logic ports (bolt-utilization into `validate.py`/`rules.py`; `rehearse.py` NO-AI harness; `rules.py` floor-assert). NEW on-the-shelf: the topology stress model is derived & verified, so the topology *build* is now a port-the-mechanics-in machine-gated build rather than a derive-it-live one. NEXT (each a one-pass diff once the named file is pasted): the three ports already queued, THEN the Day-10 5× rehearsal. The pure-physics pre-build well is now essentially DRY across the whole roadmap — the L/gusset build, the claims-layer composition, and every other open item need the actual files and must be done as verified, machine-gated work, not further reference modules.

---

## BLOCK B — add these two bullets to §9 DECISION LOG

- **Topology advantage is LOAD-INDEPENDENT; load decides NEED, not magnitude — the mechanical basis for `driven_by` topology (2026-06-09b).** `topology_mechanics.py` proves the section-modulus multiplier of an L over a flat plate is a pure function of cross-section geometry (the moment M=W·L cancels): ~5.4×–25× modulus for ~1.75–1.94× material across a/t = 4…16, advantage rising with slenderness. Therefore the `driven_by` selection rule is principled: a form is chosen not because the load changes the form's efficiency but because the load determines whether the cheaper form's required wall has risen off the manufacturing floor. Verified two ways (closed-form vs numerical integration, <0.5%). This LOCKS the justification for letting load choose the form; it does NOT build or select anything (that stays machine-gated). Locked as a design principle.

- **Gusset capacity is designed to the conservative L-section bound; the exact bending/axial split is MACHINE-GATED (2026-06-09b).** The bible flagged the gusset as "non-trivial" — correctly. A gusset converts corner bending into a partly-axial path, and the split is statically indeterminate, needing FEA / the actual build to pin down. Decision: DESIGN to S_design = S_L (gusset's strength ignored → conservative), treat the gusset as a stiffness & robustness margin, and keep the 45° strut term as a labelled first-order UPPER bound / explanatory diagnostic only — never a design value. `topology_mechanics.py` encodes exactly this bracket (conservative bound + labelled strut term + "exact value is FEA" note). This prevents an over-optimistic gusset credit from ever entering a design. Locked (the precise capacity remains a machine-gated determination).

---

## BLOCK C — replace the matching §10 OPEN QUESTIONS bullet

- **Topology selection as a `driven_by` consequence (STILL OPEN as a feature — but the stress-model half is now DERIVED & VERIFIED on the shelf).** Thesis-aligned; let load choose the form — flat plate (light) / L (moderate) / L+gusset (heavy). UPDATE (2026-06-09b): `topology_mechanics.py` pre-derives and verifies the closed-form mechanics for all three forms (flat = 6WL/bt²; L = full sharp-angle section properties, cross-checked closed-form-vs-numerical to <0.5%; gusset = conservative bound + labelled strut diagnostic, exact split deferred to FEA). The *selection* rule is a trivial threshold and the mechanical justification for it is now locked (advantage is load-independent; load decides need). STILL MACHINE-GATED, unchanged from the prior directive: each topology is its own build123d construction + validation + the (now-proven) stress model wired in — this needs the kernel and the actual builder/validator files. So the remaining work is a VERIFIED machine-gated build that PORTS in the shelf mechanics, NOT a blind pre-build and NOT a further reference module. Strongest second-scenario candidate once the demo is locked; the physics is no longer the blocker, the files/kernel are.
