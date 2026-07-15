# PROJECT BIBLE — Reason-Driven CAD (working title)

> **PURPOSE OF THIS DOCUMENT.** This is the single source of truth for the project. It is written to be pasted into a *fresh* chat at the start of any session. A new assistant instance has **no memory of prior sessions** — this file IS the memory. Read it fully before proposing anything. Update the STATUS LOG at the bottom at the end of every working session.

---

## 0. HOW TO USE THIS FILE (read first)

- This project is built in **active, in-the-loop sessions**. The assistant does **not** run in the background, does not accumulate work between messages, and does not "absorb credits over time." Progress happens only during live exchanges where the user runs code and pastes results back. If a session opens with an expectation of background progress, gently correct it — see §6.
- At the **start** of a session: the user pastes this whole file. The assistant gets oriented from it, not from memory.
- At the **end** of a session: the assistant updates §8 STATUS LOG and §9 DECISION LOG, and hands back the revised file for the user to save. The file is the baton.
- Work in **small win-conditions per session** (see §5). Stop when the day's win condition is met.

---

## 1. THE ONE-SENTENCE THESIS

**Store reasons, derive numbers.** Every dimension in the model exists because of a stated engineering reason; numbers are *computed consequences* of those reasons, never hand-entered values.

This is a **constraint-solving / reason-compiling** approach, deliberately opposed to the **generation** approach taken by current text-to-CAD tools (Zoo/Text-to-CAD, Adam, Spline AI, Autodesk/nTop generative design). Those tools produce a *shape* and discard the *why*. This project produces a *why-graph* and compiles geometry from it.

### THE PRIME INVARIANT (do not violate)
> No geometric value is ever stored as a literal input. `bolt_circle = 31mm` is **forbidden** as an input. The system stores `interface: NEMA17` (a reason) and a deterministic lookup *guarantees* 31.0mm downstream. The number is always a consequence.

If a proposed feature requires storing a raw dimension as a primary input, it is drifting toward generation — stop and re-derive it from a reason.

---

## 2. WHY THIS IS THE MOAT (anti-drift notes for future sessions)

Future sessions will feel a repeated pull back toward **example-learning / retrieval of geometry** ("train on a corpus of brackets, copy the common shape"). **Resist it.** That is the generation camp in disguise. It is lossy, it produces plausible-but-wrong features, and it cannot explain *why* — only *what was common*. "Most brackets look like this" is not engineering.

Retrieval/LLM corpora have **exactly one permitted lane**: expanding the *reasoning layer* (proposing new constraint *rules* for a human to verify and add to the lookup tables, e.g. when a user references a standard not yet encoded). Retrieval may feed the library of **whys**. It may **never** feed the library of **shapes**.

The uniqueness of this project is **not** a clever ML trick. It is the *discipline*: the refusal to let geometry be learned from examples, and the insistence that every number trace to a reason. That discipline is the innovation. Most teams cannot resist the corpus.

### The user's unfair advantage
The user is a Mechanical Engineering student. Encoding manufacturing judgment (PLA needs ≥3mm walls; NEMA17 = 31mm bolt circle; aluminium can go thinner; cantilever stress = M·c/I) **is** the hard, defensible part — and it is exactly what the user knows and what pure-CS competitors do not. The ME knowledge IS the product's core. Lean on it everywhere.

---

## 3. THE SCHEMA (the keystone)

The schema has three **input** layers (the "why") and one **output** layer (geometry, tagged with provenance).

### 3.1 Base spec — inputs
```json
{
  "part": "motor_mount_bracket",
  "requirements": {
    "function": "mount motor to wall",
    "load_case": "light",          // light | moderate | heavy
    "safety_factor": 2.0
  },
  "interfaces": [
    {
      "id": "motor_face",
      "standard": "NEMA17",        // AI writes THIS — never the numbers
      "hardness": "fixed"
    },
    {
      "id": "wall_face",
      "fastener": "M4",
      "count": 2,
      "hardness": "required"
    }
  ],
  "process": {
    "method": "FDM",               // FDM | CNC | injection_molding
    "material": "PLA"
  }
}
```

### 3.2 Hardness classes (on EVERY constraint)
When two constraints collide, the system must know what is allowed to give. Four classes:

- **`fixed`** — dictated by external reality/standards/physics. CANNOT move. (A NEMA17 *is* ~42mm.)
- **`required`** — user hard-stated. A human *could* relax it, but the system won't on its own.
- **`derived`** — computed downstream (e.g. wall thickness). The only class an objective may vary.
- **`preference`** — soft/graded (e.g. "minimize weight"). Handled as an objective, see §3.5.

A **conflict** = two non-relaxable constraints that cannot co-exist.

### 3.3 Rules layer (deterministic, NO AI)
Plain Python dicts. This is the user's encoded judgment. Examples:
```
NEMA17    → { bolt_circle: 31.0, bolt_count: 4, bolt_size: "M3", pilot_dia: 22.0, footprint: 42.3 }
FDM + PLA → { min_wall: 3.0, draft_required: false, min_fillet: 1.0 }
load=light + PLA → { wall = min_wall, ribs: none }
```
The rules layer also emits **spatial claims**, not just numbers (see §3.4). Test this layer in isolation.

### 3.4 Claims layer (feasibility, between rules and geometry)
Each rule expands to numbers **and** spatial claims so conflicts are detectable by arithmetic *before* the kernel is ever called:
```
claim A (from NEMA17, fixed):      footprint ≥ 42mm × 42mm
claim B (from envelope, required): footprint ≤ 40mm
→ 42 > 40 → INFEASIBLE
```
A conflict is simply an **unsatisfiable claim set**.

### 3.5 Objectives (graded goals — the "minimize weight" case)
An objective is **not** free-floating "make it good." It is a direction to push **derived** values, fenced on all sides by hard constraints that are themselves reasons:
```json
"objective": {
  "minimize": "mass",
  "by_varying": ["wall_thickness", "rib_count"],   // DERIVED values only — never fixed/required
  "bounded_by": [
    "stress <= yield / safety_factor",   // physics wall
    "wall >= process.min_wall",          // manufacturing wall
    "all interfaces still satisfied"      // bolt circle cannot move to save weight
  ]
}
```
Discipline: **an objective may only vary `derived` constraints, and every bound is itself a reason.** The optimizer slides values inside a cage built entirely of "becauses." The result still carries a `driven_by` (e.g. *"wall = 2.1mm because thinnest that keeps stress under yield at SF 2"*).

For the **demo**, the optimizer is tiny: 1–2 named parameters (wall, rib count) against a couple of inequalities, using an **analytical** stress estimate (cantilever beam: `stress = M·c / I`). No FEA-in-the-loop, no ML — just a bounded numerical sweep. **LABEL IT HONESTLY** as a "first-order analytical estimate." Claiming FEA precision from a beam equation loses the engineering audience; owning the approximation builds trust.

### 3.6 Output — geometry WITH provenance (the mic-drop)
Every output value carries a **structured** `driven_by` object tracing it to its reason(s). **LOCKED: `driven_by` is a structured object, NOT a string.** Rationale: a flat string handles the *derive* case but cannot express the *optimize* case, where a value is pushed by one reason (the objective) and halted by another (the binding limit). Structure is the only form that survives all three behaviors (§3.8). Keep it minimal-but-extensible — do NOT expand into a large provenance ontology; this shape is enough.

Locked shape:
```json
"wall_thickness_mm": {
  "value": 2.1,
  "unit": "mm",
  "driven_by": {
    "role": "optimized",               // derived | optimized | fixed
    "source_type": "objective",        // process | interface | objective | requirement
    "source_id": "minimize_mass",
    "bound_by": "stress <= yield/SF",   // the binding limit; null for simple lookups
    "explanation": "thinnest wall keeping stress under yield at SF 2"
  }
}
```
- Simple lookup → `role: "derived"`, `bound_by: null`. Example: bolt circle from NEMA17.
- Optimized value → `role: "optimized"` with a real `bound_by`. Example: wall thinned by an objective until stress halts it.
- Same shape both cases, so no rewrite when objectives are added.

**The `driven_by` object is the single most defensible thing in the whole project.** Build everything around it.

### 3.7 Conflict report (when infeasible)
Instead of a broken/silently-fudged part:
```json
"status": "infeasible",
"conflict": {
  "between": ["motor_face", "envelope"],
  "reason": "NEMA17 requires >=42mm footprint; envelope caps width at 40mm",
  "resolutions": [
    { "relax": "envelope",  "to": ">=42mm", "cost": "won't fit original wall space" },
    { "change": "motor_face","to": "NEMA14", "cost": "smaller motor, less torque" }
  ]
}
```
No generation tool can produce this — it localizes the clash to specific reasons and lays out the real trade space, each option traced to its cost.

### 3.8 The three behaviors (the spine)
Every behavior produces a traceable `driven_by`. This consistency is the spine:
1. **Derive** — lookup (NEMA17 → 31mm).
2. **Refuse** — conflict report (infeasible claim set).
3. **Optimize-within-reason** — bounded objective (thins wall, then tells you what stopped it).

---

## 4. THE DEMO (what we are building first)

**"Reason-driven mounting bracket."** A bracket that mounts a stepper motor to a plate/wall. Boring part on purpose — the magic is *how* it is generated, not the part.

Pipeline: **plain-English intent → AI emits constraint spec (NOT geometry) → rules+claims layer → build123d/CadQuery (drives OpenCascade) computes geometry → validation/pass-fail → render + export real STEP/STL.**

### The two mic-drop moments
1. **Live recompute:** *"actually it's a NEMA 23 now, switch to aluminium"* → bolt circle widens 31→47mm, walls thin (aluminium stronger), draft rules change — because they were never numbers, they were consequences. Show *which values changed and why* via `driven_by`.
2. **The refusal:** ask for something impossible (NEMA17 in a 40mm envelope) → it declines, localizes the conflict, and offers costed resolutions.

### Tech choices (locked)
- **Geometry:** `build123d` or `CadQuery` (Python front-ends to OpenCascade). We do NOT write a kernel — that's ~1.5M lines / decades of work (Parasolid, ACIS, OpenCascade). We orchestrate one.
- **AI step:** Claude via API does **text → spec JSON only**. Output constrained hard to the schema. It never emits a dimension.
- **Stress:** analytical (cantilever) for the demo, honestly labelled.

### Audience priority (locked)
Win **engineers first** (a live recompute that is *actually correct*). General viewers (visual wow) and programmers (clean architecture) follow. A correct, modestly-pretty demo beats a gorgeous hollow one. The fatal failure is a slick UI wrapped around a core that fakes the recompute — an engineer exposes it in one question.

---

## 5. THE 10-DAY PLAN (realistic, assumes ~75% daily credits + user learning to code)

Padded deliberately; things break. Each day has ONE win condition — stop when met.

- **Day 1 — Environment + first geometry, expect pain.** Install build123d; export one hardcoded box to STEP/STL. WIN: a file opens in a viewer. (Setup is the fiddliest plumbing; may bleed into Day 2 — normal.)
- **Day 2 — Rules layer (user's knowledge, no AI).** Lookup tables: NEMA standards, material→min_wall, load→wall. Pure dicts. Test in isolation.
- **Day 3 — Spec → geometry core loop (no AI). THE VALIDATION GATE.** Hand-written spec → rules → build123d → correct bracket STEP. Hand-edit NEMA17/PLA → NEMA23/aluminium → correct new part. **If this works the thesis is proven. If not, STOP and fix — do not build UI on a cracked core.**
- **Day 4 — Validation/reward layer.** Auto-checks: walls ≥ min, holes match bolt pattern, no missing material. Pass/fail report.
- **Day 5 — Drop in the AI.** Claude API does text → spec JSON only. Everything downstream already trusted. Test messy English → clean spec.
- **Days 6–7 — The wrapper.** Chat input, 3D viewer, live recompute moment. Becomes a *demo*.
- **Day 8 — Mic-drop, polished.** "Edit a reason → rebuild + show `driven_by` trace" buttery. Pre-bake 2–3 scripted scenarios that land.
- **Day 9 — Harden + fail gracefully.** "Mount a banana" declines cleanly, doesn't crash. Engineers probe edges.
- **Day 10 — Buffer + rehearsal.** Something will be broken. Run the demo end-to-end 5×.

**Protect Day 3 above all.** Everything else is theater hanging off whether the core loop genuinely recomputes correct geometry from changed reasons.

---

## 6. WORKING CONVENTIONS (credit-stretching + workflow)

- **No background work.** The assistant only acts during a live turn. There is no accumulated progress between messages. Plan sessions accordingly.
- **Paste this bible at the start of every session.** It is the only memory that carries forward.
- **Run code yourself, paste real errors back.** A real traceback beats ten speculative fixes.
- **Ask for diffs, not whole-file rewrites,** once files get big. ("Change just the wall function.")
- **Decide the day's win condition before spending.** When met, stop — don't let a working day drift into credit-eating tinkering.
- **Spend planning thought when cheap; save heavy generation for when the spec is locked.** Re-architecting after 400 lines is the costliest mistake.
- **Learning-while-building is a goal, not a side effect.** Prefer explanations the user can follow over black-box output; the user is new to code and wants to understand each step.
- **Container-green ≠ machine-green. The assistant may de-risk a day in its Linux container, but the day's gate is only CLOSED when the user runs it on local Windows and confirms.** (This caught nothing dangerous on Days 1–4, but it is the cheap habit that guarantees it never will.)

---

## 7. KNOWN ROADBLOCKS / HONEST CAVEATS

- The CAD kernel is the deepest dependency; we orchestrate, never write, one.
- You cannot "just fine-tune a reasoning model" into this — there is no corpus of (intent-graph → manufacturable-geometry) pairs, because the representation is being invented here. Creating that representation IS the work; fine-tuning shifts format, not capability.
- The analytical stress model is an approximation — label it as such.
- Environment setup (OpenCascade/build123d install + clean export to a viewer) is the most likely thing to eat time early. Boring, fiddly, normal.
- Full vision (replacing CAD engineers end-to-end) is a *company over years*, not a solo first project. The demo is a *proof of the reframe*, scoped to be finishable.
- **Categorical consequences (bolt_count, ribs, draft_required, bolt_size string) live OUTSIDE the float-only keystone for now.** The keystone holds `float + unit`; categoricals are deliberately left out rather than bending the locked §3.6 shape. Consumers that need a count (e.g. the validator's 4-bolt pattern assumption) hardcode the common case for the demo. This is a tracked open question (§10), not a bug — but every layer that assumes a categorical should say so out loud.

---

## 8. STATUS LOG (update every session — newest at top)

- **[2026-06-06] Day 8 — Mic-drop polished + the OPTIMIZE-within-reason behavior (spine #3) finally PRODUCED. WIN MET AND CLOSED ON USER MACHINE (app runs; all three scripted scenarios confirmed live).** The decisive find on re-reading the code: of the three §3.8 spine behaviors, *optimize-within-reason had never been produced* — `provenance.optimized()` was built and self-tested on Day 1, §3.6 makes `driven_by` a structured object *specifically* to express it, and `rules.py` had signposted the hole since Day 2 ("the moderate/heavy `wall_factor` is a crude rule of thumb — an *optimized* (stress-bound) wall replaces it later; same DrivenValue shape, different role, so no rewrite"). Day 8 built it, exactly as promised. **`rules.py`:** replaced `LOAD`'s `wall_factor` with a `design_load_N` lookup (light/moderate/heavy → 40/100/200 N, **# VERIFY**), added `yield_mpa` to `PROCESS_MATERIAL` (PLA 50, aluminium 270, **# VERIFY**), and added a first-order analytical **cantilever** model as pure, shared functions (`cantilever_stress_mpa` = 6·W·L/(b·t²), `min_thickness_for_stress_mm`, `allowable_stress_mpa`, `cantilever_geometry`, `stress_context`). The wall is now the output of the "minimize mass" objective fenced by two reasons: it may not drop below the process floor, nor let cantilever stress exceed yield/SF — **whichever fence binds is named in `driven_by`**: floor binds → `role:"derived"` (a lookup, stress has margin); stress binds → `role:"optimized"`, `source_type:"objective"`, `source_id:"minimize_mass"`, `bound_by:"stress <= yield/SF"`. **Light load stays at the floor in both demo materials, so every locked Day-3/Day-7 light-load number is byte-identical** (NEMA17/PLA light = 3.0 derived, vol 9749.2; NEMA23/alu light = 1.0 derived, vol 6262.1 — both reproduced). New numbers: NEMA17/PLA moderate 3.46 / heavy 4.90 (optimized, σ pushed to exactly 25 MPa = PLA 50/SF 2); NEMA23/alu heavy **2.11 mm** — essentially the bible's own §3.6 hero number (2.1), and *thinner* than the PLA part despite the bigger motor, because aluminium's strength dominates the wider/longer arm (a clean talking point). HONESTLY LABELLED throughout as a first-order estimate (point load at the motor centre, root at the joint, full plate width, no fillet stress-concentration, no wall-plate bending) — never claimed as FEA (§3.5/§7). **`validate.py`:** two new independent checks re-derive the model from the reasons (sharing `rules.py`, the source of truth for the *why* — never the builder's numbers) and test it against the thickness MEASURED off the real solid: "wall meets stress limit (first-order)" (σ at measured t ≤ allowable, 5% band for probe/rounding) and "wall bound by the correct limit" (independently reproduces the floor-vs-stress decision and checks the wall's claimed *role* matches). These have **teeth**: a new BROKEN 4 — partA's 3.0 mm floor wall judged against a HEAVY spec — FAILS at σ≈66.7 MPa ≫ 25, catching an unsafe under-thick part the old "≥ floor" check rubber-stamped. Validator now 3 good PASS / 4 broken FAIL. **`app.py`:** three one-click **scripted scenarios** (one per spine behavior), all **NO-AI** (each stages a pre-baked dimension-free spec straight through `run_spec`, so the free-tier 503 can never spoil a live demo — the Day-7 "drive from dropdowns" lesson, made one-click): ① recompute cascade (derive, NEMA23→NEMA17), ② optimize-within-reason (NEMA17/PLA light → set Load=heavy: wall 3.0 *derived* → 4.90 *optimized*, ten values HELD incl. min_wall at 3.0 while the wall climbs above it), ③ the honest refusal — **builds a real NEMA17 part first, then declines the un-encoded NEMA34 while KEEPING that part on screen** (the Day-7 "a refusal must not blank the viewer" UX; the verdict localizes `interface_standard → NEMA34` and the part is left untouched, and `spec_state` stays the good part so a recompute can chain straight out of it). The diff panel now spotlights a `derived→optimized` flip ("↳ now **optimized** — halted by stress ≤ yield/SF") and the trace bolds the one optimized row. **DE-RISK (container):** all pure logic green (`provenance`, `rules`, `test_day7` 11/11, new `test_day8` 11/11 — cantilever math, the floor/optimize decision for both arms, and a light→heavy recompute diff proving the wall lands in `changed` (derived→optimized) while everything else HELDs); the **full geometry gate ran** (light/moderate/heavy NEMA17 all build + validate PASS; validator 3 good/4 broken); `app.py` imports, `build_demo()` builds, and click output-arity is correct (on_build 13, on_recompute 9, stage_scenario 13 — the Gradio footgun, checked via a stub). **GATE CLOSED on user Windows machine:** app launches and all three scripted scenarios behave as designed live (scenario ③ confirmed: a built part stays on screen, the NEMA34 refusal is localized — see Day-8 screenshots). REMAINING (carried, not blocking): **lock the # VERIFY numbers** (yields 50/270 MPa; design loads 40/100/200 N — calibrated to tell a clean story but the engineer's to own) and optionally eyeball the heavy NEMA17 STEP in BambuStudio to see the visibly thicker wall vs the light part. NEXT: Day 9 — harden + fail gracefully ("mount a banana" declines cleanly); the §3.7 geometric conflict report (envelope vs footprint) + §3.4 spatial claims are the natural Day-9 body, now that all three spine behaviors exist.

- **[2026-06-04] Day 7 — Live-recompute mic-drop (§4 moment #1). WIN MET AND CLOSED ON USER MACHINE.** Locked this session (§9): the live recompute edits *reasons* via dropdowns and reruns the trusted core with **NO AI in the loop** — the version that survives an engineer's "is the geometry deterministic, or is the model redrawing it?". `pipeline.py`: the post-AI tail of `run()` factored into a new `run_spec(spec)` seam (a *factoring, not new logic* — the English path is unchanged); `run()` does only text→spec then delegates, and the dropdown path calls `run_spec()` directly (AI never re-entered). New PURE shaper `diff_traces(before, after)` (beside `_driven_by`; authors no provenance, only COMPARES two already-produced envelopes) sorts two `driven_by` lists into **changed / held / added / removed**, each `changed` row flagging `value_changed` / `reason_changed`. The **held** bucket is the rhetorical point: a value that didn't move *because its reason didn't*. `app.py`: four reason dropdowns (standard / material / process / load) whose CHOICES are read live from the `rules` tables (`NEMA`, `PROCESS_MATERIAL`) so a newly-encoded standard auto-appears; a Recompute button; the diff panel; two `gr.State`s (the spec on screen + the last successful trace as the diff baseline). Recompute CHAINS (each success rebaselines). VERIFIED IN-CONTAINER first (no build123d, no key — the Day-6 habit): `test_day7.py`, 11 tests green (the `run_spec` branches, the `run` delegations, `diff_traces` on a faithful recompute, plus added/removed + all-held edge cases); both callbacks' return arity statically checked against their `.click` outputs (on_build 13/13, on_recompute 9/9 — the classic Gradio multi-output footgun). **GATE CLOSED on the user Windows machine:** build ex.1 (NEMA23/aluminium/CNC/light) → orbit-able L-bracket rendered in the GLB viewer, validation **PASS**, **volume 6262.1 mm³, bbox 67.1×67.1×46.0** (bit-for-bit the Day-3/Day-6 NEMA23/alu part), STEP+STL exported. Then **one dropdown edit — Motor standard NEMA23→NEMA17, NO AI** — Recompute → a correct, smaller part, validation **PASS**, **volume 3335.7 mm³, bbox 43.0×43.0×46.0**, and the diff panel did exactly its job: **5 motor-face values CHANGED**, each tracing the edited reason — hole_spacing 47.14→31.00 (NEMA23→NEMA17), pilot 38.10→22.00 (NEMA23→NEMA17), footprint 56.40→42.30 (NEMA23→NEMA17), clearance 5.50→3.40 (ISO273_M5→M3 — the standard ALSO dictates the motor bolt size, so the edit rippled one level further on its own), edge_margin 10.00→6.00 (2×M5→2×M3) — while **6 values HELD CONSTANT**: min_wall / min_fillet / wall_thickness (material+method unchanged) and the entire wall face — clearance / edge_margin / bolt_spacing (the M4 bolts and the stated 30mm spacing never touched). The bbox HEIGHT holding at 46.0 across the edit is visible proof the wall plate didn't move; the width tracks hole_spacing+2·edge_margin (47.14+20≈67.1 → 31+12=43.0), confirming the geometry composes from the reasons. ONE reason edited → a five-value cascade with full `driven_by` traces + a six-value held set, recomputed deterministically with **zero AI calls** — §4 mic-drop moment #1, landed. UX FIX shipped same session: a refused/errored RECOMPUTE now KEEPS the previous part on screen (`gr.update()` on the visual panels) with a "kept your previous part" verdict instead of blanking the viewer (a blank viewer reads as "it broke" in a live demo); OK path unchanged (see DECISION LOG). GOTCHA LOGGED: the free Gemini tier intermittently returns **503 UNAVAILABLE ("high demand")** on the first English build even through `ai_spec.py`'s 429/500/503 retry-backoff — surfaced honestly as an `error` (not a refusal/crash); just re-click Build. The recompute path touches NO network, so the AI flakiness threatens ONLY the first build, never the mic-drop — argument for landing one English build before a live demo, then driving everything from dropdowns. OPEN (carried): categorical consequences still outside the float keystone (§7/§10, recurring); §3.7 geometric conflict report + §3.4 spatial claims still Day 9. NEXT: Day 8 — polish the mic-drop and pre-bake 2–3 scripted scenarios that land (NEMA23→NEMA17 is scenario #1; the §10 load→topology "a rib appears, because" is a strong scenario #2 candidate).

- **[2026-06-04] Day 6 — The wrapper. WIN MET AND CLOSED ON USER MACHINE.** Viewer locked to **Gradio** (§9). Two new files: `pipeline.py` — a single `run(intent_text)` orchestrator returning one flat envelope (`status: ok | refused | error`) that wires the five trusted layers (ai_spec→rules→day3_bracket→validate) and adds NO geometry/reasons/provenance of its own; heavy imports are LAZY so all control flow is testable with neither build123d nor a key (7 branches verified in-container against stubs matching the real signatures: ok, built-but-FAIL-validation, refuse-at-resolve, refuse-at-build via BracketRefused-caught-by-name, smuggled-dimension error, API-failure error, unexpected-build-crash-stays-error). `app.py` — Gradio 6.16 wrapper: intent box + 3 example intents, Build button, `Model3D` viewer, STEP+STL downloads, the `driven_by` "why" table (already renders the optimize case's `bound_by`, so Day-7+ slots in with no UI change), validation/spec accordions; the API key is taken via a hidden `getpass` prompt at startup when the env var is unset (process-only, never persisted/in source). **GATE CLOSED on user Windows machine:** example 1 (messy English, NEMA23/aluminium/CNC/light, M4×2 @30mm) → an orbit-able rendered bracket, validation **PASS**, volume **6262.1 mm³ — bit-for-bit the Day-3 hand-spec NEMA23/alu part**, bbox 67.1×67.1×46.0 matching the reason composition; i.e. the full English→Gemini→spec→build→validate path reproduces the trusted hand-written part exactly. STEP+STL export and download. TWO REAL BUGS found and fixed, both the "the build is the real gate" prediction (§4/§5): (1) the AI free-named the motor interface `stepper_face` while the builder/validator key off the literal id `motor_face` — `resolve().ok()` was True (so Day 5 couldn't catch it, it only checks `ok()`), yet the builder refused for missing `motor_face.*`; fixed by `_assign_canonical_ids()` in `ai_spec.py` (see DECISION LOG), confirmed before/after that keys move stepper_face.*→motor_face.* and all nine builder-NEEDED keys then resolve. (2) the STL reached `Model3D` but wouldn't render (Svelte-rebuilt Gradio-6 viewer; the file was downloadable from the viewer's own icon and opened cleanly in BambuStudio, isolating it to the render path); fixed by exporting a GLB for the viewer only (see DECISION LOG), STEP/STL unchanged, `day3_bracket` untouched. GOTCHAS LOGGED: Gradio 6.0 moved `theme` from `Blocks()` to `launch()` (caught in-container, not in the docs); STL renders unreliably in Gradio-6 `Model3D` while GLB is reliable; the `getpass` route sidesteps the PowerShell `$env:` vs cmd `set` friction (and `setx` only affecting NEW shells) that blocked the env-var approach. OPEN: the live-recompute INTERACTION (edit a reason → before/after `driven_by` diff) is deliberately Day 7 — the trace table is its foundation; categorical consequences still outside the float keystone (§7/§10, recurring); geometric conflict report (§3.7) + spatial claims (§3.4) still Day 9; the §10 "minimal viable 3D viewer" open question is now answered (Gradio — see DECISION LOG). NEXT: Day 7 — the live-recompute mic-drop (§4 moment #1): change a reason in the UI, rebuild, show which values changed and why.

- **[2026-06-04] Day 5 — Drop in the AI. WIN MET AND CLOSED ON USER MACHINE.** `ai_spec.py` (Google Gemini free tier, `gemini-2.5-flash`, structured output via Pydantic `Spec`, thinking disabled, `temperature=0`) turns messy English → clean, **dimension-free** spec. Three test intents demonstrate all three spine behaviors from plain English, confirmed on local Windows: (1) NEMA23/alu/CNC/light with a *stated* "two M4 bolts 30mm apart" → resolves fully (`ok()==True`); (2) NEMA17/PLA with M3×2 but *no stated spacing* → refused `('interface_spacing','wall_face')` (won't invent a mating fact); (3) NEMA34 → refused `('interface_standard','NEMA34')` (un-encoded standard transcribed faithfully, not coerced). `assert_no_smuggled_dimensions` silent on all three (the schema has no computed-dimension field; the only reason-numbers it permits are `count`, `safety_factor`, and a *stated* `spacing_mm`). The model also correctly inferred FDM/CNC, load cases, counts, and left `safety_factor` null (uninvented). QUALITY PASS this session: (a) fixed a real bug — `hardness` had been LLM-judged and was inconsistent (intent-1 wall face wrongly `fixed`); it is now assigned deterministically from interface type in code (standard→fixed, fastener→required), re-confirmed consistent across all three intents on the user machine; (b) hardened the call — thinking off, retry-with-backoff on transient API errors (429/500/503) for the free-tier rate limit (real 4xx re-raised immediately), and a clear error on an empty/non-fabrication response. The AI provider is a swappable implementation detail (schema/prompt/`resolve()` hand-off are provider-agnostic — see DECISION LOG). Downstream is trusted AND independently checkable (Days 3–4), so the AI had the easiest job behind the hardest safety net — and the moat survived it going in front. SETUP NOTES: free Gemini key from aistudio.google.com/apikey (no card) lives in env var `GEMINI_API_KEY` (never in source/chat); SDK is `google-genai==2.8.0` (NOT the deprecated `google-generativeai`), installed via `py -3.12 -m pip install google-genai`. OPEN: (1) a *stated* `fit_class` (e.g. "loose fit") has no field in the AI schema yet — same family as `spacing_mm`, add when a scenario states one (§10); (2) categorical consequences still outside the float keystone (§7, §10); (3) the geometric conflict report (§3.7) and spatial claims layer (§3.4) still deferred to Day 9. NEXT: Day 6 — the wrapper (chat input, 3D viewer, live recompute moment); the first day this stops being a pipeline and becomes a *demo*.

- **[2026-06-03] Day 4 — Validation/reward layer. WIN MET AND CLOSED ON USER MACHINE.** `validate.py` takes `(part, spec)`, independently calls `resolve()` and re-derives expected geometry from the reasons, then INTERROGATES THE BUILT SOLID — never the builder's layout numbers: (1) probe-measured plate thickness ≥ `min_wall` (a thin column drilled through each plate at a hole-free point, reading realized thickness off the actual solid); (2) all 7 holes checked open-at-axis AND ring-surrounded-by-material — this catches off-pattern placement AND edge blow-out, neither of which a volume check alone can see; (3) total volume vs a reason-derived expectation (no missing material / holes really cut); (4) bbox vs reason-derived plate extents. It shares NOTHING with `day3_bracket` except the spec + `rules.py` (the source of truth for the *why*), so it cannot rubber-stamp a builder bug — a misplaced hole is checked against the *correct* coordinate and fails. Emits a structured `Report` (list of `Check`s, an overall verdict, each check naming the reason it enforces) — this is the clean reward signal Day 5's AI step reads. IN-CONTAINER RESULT: both good parts PASS 13/13; THREE deliberately broken parts FAIL — (a) holes never cut; (b) motor square shifted 5mm [volume barely moved (~8mm³) yet the placement probe caught all four holes — the key teeth demo, exactly the faked-recompute failure §4 warns of]; (c) the NEMA17 part judged against the NEMA23 spec. **GATE CLOSED on user machine — `py -3.12 validate.py` on local Windows (2026-06-03) reproduced the container result bit-for-bit: both good parts PASS 13/13, all three broken parts FAIL with identical numbers (good volumes 9749.2 / 6262.1 mm³; broken-volume diffs 1344.77 / 8.08 / 3487.08 mm³). Confirms the placement probe catches the 5mm-shifted pattern that the volume check alone misses (diff only 8.08mm³).** OPEN: `bolt_count` is a categorical consequence (4-bolt square assumed; true for NEMA17/23) still outside the float-only keystone — same family as Day 3's ribs/draft (see §7, §10). NEXT: Day 5 — drop in the AI (Claude API: messy English → spec JSON only, never a dimension). Downstream is now both trusted AND independently checkable, so the AI gets the easiest possible job behind the hardest possible safety net. FIRST DAY-5 TASK before any network code: decide how the Anthropic API key lives on the user's machine (env var, not in source).

- **[2026-06-03] Day 3 — Spec→geometry core loop. THE VALIDATION GATE. WIN MET AND CLOSED ON USER MACHINE.** `day3_bracket.py` builds an L-bracket purely from `resolve(spec).values` — zero dimension literals; layout numbers are compositions of reasons (`max(footprint, pattern+2·margin)` etc.). The recompute NEMA17/FDM/PLA → NEMA23/CNC/aluminium produced a correct, different, valid part with no geometry edited: pattern 31→47.14, motor clearance 3.4→5.5 (M3→M5, ISO 273), pilot 22→38.1, wall 3.0→1.0; wall face held constant (reason unchanged). Both parts validate as one fused solid, round-trip through STEP with volume unchanged, and a hand-computed volume (~9750mm³) matches the builder (9749.2) — confirming holes are actually cut, not just blocks unioned. `rules.py` extended this session (see DECISION LOG). Ran end-to-end in the Linux container as a de-risk; **GATE CLOSED on user machine — both STEP files opened in BambuStudio and visually confirmed (2026-06-03): clean L-form, four-hole motor square + central pilot bore on the shelf, vertical two-bolt column on the wall plate, NEMA23 part chunkier in footprint but thinner-walled; all four checks correct on both the NEMA17/PLA and NEMA23/alu parts.** OPEN: (1) the "refuse" behavior (§3.8 #2) currently lives only at the `resolve()` level (unknown standard, missing spacing) — the *geometric* conflict report (§3.7, envelope vs footprint) and the spatial claims layer (§3.4) are still deferred to Day 9 / the claims path; (2) categorical consequences (ribs, draft) still out of the float-only keystone. NEXT: Day 4 — validation/reward layer (walls ≥ min, holes match pattern, no missing material), pass/fail report. [Day 4 now built — see entry above.]

- **[2026-06-02] Day 2 — Rules layer + robustness pass. WIN MET.** `rules.py`: three pure-dict tables + `resolve(spec)` emitting `DrivenValue`s via `provenance.py`, all `role:"derived"`. Hardened beyond the literal win: `resolve()` now returns `ResolveResult(.values, .unresolved)` — a reason GIVEN-BUT-UNKNOWN (typo'd/un-encoded standard, unknown material/load) is surfaced via `.unresolved` / `.ok()`, never silently swallowed; structural guards fail malformed specs loudly. Self-test covers numbers, provenance, the NEMA17→NEMA23 / PLA→aluminium recompute (incl. `source_id` moving), light/moderate/heavy load, unknown-reason reporting, and malformed-input rejection. CONTRACT NOTE for Day 3: consume `resolve(spec).values`. OPEN: (1) verify NEMA23/aluminium numbers; (2) categorical consequences vs float-only keystone — defer; (3) spatial claims + real conflict report (§3.4/§3.7) deferred to the conflict path. NEXT: Day 3 — spec→geometry core loop in build123d, THE VALIDATION GATE.

- **[2026-06-01] Day 1 — Environment + first geometry + keystone scaffolded. WIN MET ON USER'S MACHINE.** build123d 0.10.0 on local Windows + Python 3.12.10; `day1_box.py` builds a 20×20×10 box, exports valid STEP+STL, AND round-trip-validates (re-imports the STEP and confirms volume is unchanged). Opens in BambuStudio. GOTCHA LOGGED: python.org now defaults to the "Python Install Manager," and the newest Python (3.14) has NO prebuilt wheels for the build123d stack yet — numpy tried to compile from source and failed for lack of a C compiler. Fix locked: install Python 3.12 via `py install 3.12` and target it with `py -3.12 ...`. FOUNDATION ADDED beyond the literal Day 1 win: (1) round-trip validity check in `day1_box.py`; (2) `provenance.py` — the §3.6 `driven_by` keystone as tested, isolated code covering all three §3.8 behaviors (derive/optimize/fixed), with validation that rejects malformed reasons (e.g. an "optimized" value with no binding limit); (3) `requirements.txt` pinning `build123d==0.10.0` + recording the Python 3.12 constraint. The keystone is now runnable CODE, so Day 3 *populates* it rather than inventing it under pressure. The box itself stays an honest hardcoded literal (no faked provenance) until reasons exist. NEXT: Day 2 — rules layer (NEMA/material/load lookup dicts, pure Python, no AI, tested in isolation), emitting `DrivenValue`s via `provenance.py`. First real removal of hardcoded numbers.

- **[DATE TBD] Session 0 — Strategy & schema lock.** Thesis, hardness classes, claims layer, conflict report, bounded objective all agreed. Schema locked into this bible. Tech stack chosen (build123d/CadQuery + Claude API). 10-day plan set. `driven_by` locked as a structured object (§3.6). Nothing built yet. NEXT: Day 1 — environment setup + export a hardcoded box to STEP/STL.

---

## 9. DECISION LOG (so settled questions aren't relitigated)

- **Optimize-within-reason model (Day 8) → first-order analytical cantilever, `σ = 6·W·L/(b·t²)`.** The shelf is modelled as a cantilever beam built in at the joint, motor weight as a point load at the motor centre; lever `L` and width `b` are composed from the SAME motor reasons the builder uses (`shelf_d = max(footprint, hole_spacing+2·margin)`, `L = shelf_d/2`, `b = shelf_d`). The wall = thinnest `t` keeping `σ ≤ yield/SF`, floored at `min_wall`. Lives in `rules.py` (the user's encoded ME judgment) as pure functions shared by `resolve()` (to SET the wall) and `validate.py` (to CHECK it against the measured solid). LABELLED HONESTLY as first-order, not FEA (§3.5/§7); assumptions (point load, fixed root, full width, no fillet SCF, no wall-plate bending) stated in-code. FEA-in-the-loop stays deferred. Locked.
- **The wall's `role` is the binding limit, not the load case (Day 8).** Floor binds → `derived` (a lookup; `bound_by` null). Stress binds → `optimized` (`source_type` objective, `source_id` `minimize_mass`, `bound_by` "stress <= yield/SF"). This is why §3.6 made `driven_by` a structured object; the same recompute machinery (`diff_traces`) shows the flip with no new code. **Light load stays at the floor (`derived`) in both demo materials, so all locked Day-3/Day-7 light-load geometry is unchanged** — this is an *extension at the signposted seam*, not a relitigation of a locked number. Locked.
- **`design_load_N` and `yield_mpa` are reason-driven lookups, not spec inputs (Day 8).** `load_case` (a reason) → a representative design force; `(method, material)` (a reason) → an effective yield. Both live in `rules.py` tables as the engineer's judgment, **# VERIFY** (PLA 50 / aluminium 270 MPa; loads 40/100/200 N) — calibrated so light sits at the floor and moderate/heavy optimize off it, but the engineer's to lock. The prime invariant holds: no force/yield/dimension is ever in the spec; they are consequences `rules.py` owns. A future version may DERIVE force from motor mass × dynamic factor (§10) — same role, same story. Locked (numbers pending VERIFY).
- **The validator independently re-derives and checks the stress claim (Day 8).** It does NOT trust the optimizer's label: it recomputes allowable + required thickness from the reasons and tests them against the thickness MEASURED off the real solid (a too-thin wall, or a mislabelled floor-vs-stress decision, FAILS). Sharing `rules.py`'s stress functions is the sanctioned "share the *why*, never the builder's geometry" rule (the Day-4 independence principle) applied to the optimize behavior. Locked.
- **Scripted scenarios are NO-AI, one per spine behavior (Day 8).** Each stages a pre-baked dimension-free spec through `run_spec` (no network), so a live demo never depends on the flaky free-tier first-call (the Day-7 "land one English build, then drive structurally" lesson made one-click). The English/AI path stays for the "it understood me" moment; the scenarios are the reliable mic-drops. **Scenario ③ (refusal) builds a real part FIRST, then declines the un-encoded NEMA34 while KEEPING that part on screen** (verdict explains the localized refusal, viewer unchanged) — mirroring the endorsed Day-7 "a refusal must not blank the viewer / read as a crash" UX, and leaving a usable baseline so a recompute can chain straight out of it. A standalone blank-viewer refusal was tried first and rejected as reading like a crash in a live demo. Locked.

- **Generation vs constraint-solving →** constraint-solving. Locked.
- **Slicing/layers approach →** rejected (discards feature tree, intent, tolerancing; mesh is lossy bottom of the stack).
- **"Machine-language CAD" →** rejected (CAD's high-level operation language IS the native tongue of the *problem*; the low level = dumb triangles).
- **Retrieval/corpus of example geometry →** rejected for geometry; permitted ONLY to propose new reasoning rules for human verification.
- **Wedge: reasoning engine vs geometry compiler →** geometry compiler (bounded, verifiable, demoable, clean reward signal). Reasoning engine is the long-game moat to grow into.
- **Demo polish vs purity →** prove the core (Day 3) BEFORE polishing. Engineers are the first audience to win.
- **Stress model for demo →** analytical cantilever, honestly labelled. FEA-in-the-loop deferred.
- **`driven_by` provenance form →** structured object, NOT string. Minimal-but-extensible shape locked in §3.6 (role / source_type / source_id / bound_by / explanation). Chosen because a string cannot express the optimize case (pushed by objective, halted by binding limit). Locked.
- **Python version is a project constraint →** Python 3.12 (run via `py -3.12`), NOT the latest. The newest Python (3.14 as of this writing) outruns the prebuilt wheels for the CAD stack, forcing a source compile of numpy that fails without a C compiler. Recorded in `requirements.txt`. Locked.
- **Provenance keystone built before Day 3 →** `driven_by` implemented as tested, isolated code (`provenance.py`) ahead of its scheduled emergence, per this bible's own "lock the spec before heavy generation" (§6). Downstream layers (Days 2–5) populate the shape; they do not redefine it. Locked.
- **NEMA hole-pattern key renamed `bolt_circle_mm` → `hole_spacing_mm`.** Value is center-to-center of adjacent holes (the square's side), NOT a bolt-circle diameter. NEMA17 = 31.0 (corner circle ≈43.8), NEMA23 = 47.14. Holes placed at (±spacing/2, ±spacing/2). Renamed so no downstream consumer misreads spacing as a diameter and builds an unmountable part. Locked.
- **Hole diameters derived from ISO 273, not typed.** New `ISO273_CLEARANCE` table (M3/M4/M5 × close/normal/loose), verified against the standard. New soft `fit_class` reason, default `normal` (ISO 273 "when in doubt, medium fit"). A bad fit class is surfaced as `unresolved`. FDM print-shrinkage adjustment deferred to a future FDM rule, not fudged in now. Locked.
- **Edge-margin rule = 2× fastener nominal diameter**, emitted as a `requirement` reason (6mm for M3, 8mm for M4, 10mm for M5). Locked.
- **Wall-bolt spacing = stated `required` mating fact** (provenance role `fixed`, source_type `interface`). Stated → used; unstated on a multi-bolt face → `unresolved` (a refusal), never invented. The geometric fallback (width − 2·margin) was **rejected** as an invariant-violating faked derivation. The structural derivation (spacing from overturning moment) is promoted to §10 as a future second optimize-within-reason candidate. Locked.
- **Demo bracket topology = single L-bracket, locked.** Chosen because the bending joint is the only single-part form on which all three §3.8 behaviors can be shown (a flat plate carries the motor in shear and gives the optimizer nothing to push against). Topology *selection* (plate/L/gusset as a consequence of load) promoted to §10 — thesis-aligned, a strong Day-8 second scenario, but out of scope for the gate day.
- **Demo wall spacing = 30mm, vertical column of 2.** Vertical is structurally forced: the two bolts resist the motor's overturning moment best when separated along the moment direction (bolt tension ≈ moment / spacing). 30mm gives a ~46mm wall plate, proportionate to the ~43mm motor plate. Locked for the demo.
- **Validation layer (Day 4) is independent of the builder, by construction.** `validate.py` takes `(part, spec)`, re-resolves and re-derives expected geometry from the reasons, and probes the actual fused solid — it NEVER imports `day3_bracket`'s layout numbers. Rationale: a validator fed the builder's own hole positions rubber-stamps the builder's mistakes; the validator must compute where geometry MUST be from the reasons and check the solid against that. Sharing `rules.py` is correct (it is the source of truth for the *why*); sharing the builder's geometry output would be circular. Mechanism: a small test cube reports material vs void at a point; a thin column measures realized thickness. Holes are checked open-at-axis (placement/presence) AND ring-surrounded-by-material (not blown past an edge) — the latter catches what a volume check cannot (a 5mm-shifted pattern changes volume by ~8mm³ but fails the placement probe). The edge-margin reason is what guarantees the ring-probe fits inside the plate — one reason makes another's check valid. Report is a list of `Check`s, each naming the reason it enforces; `all_passed()` is the reward signal Day 5 reads. Locked.
- **AI provider for the text→spec step → Google Gemini free tier (`gemini-2.5-flash`), via structured output.** SUPERSEDES the §4 "Claude API" choice, on cost grounds (free, no credit card; the user did not want to attach billing). Mechanism: the spec is defined as Pydantic models (`Spec`) passed as Gemini's `response_schema`, so the prime invariant stays enforced **by construction** — the schema has no computed-dimension field. `standard`/`material`/`fastener` are deliberately FREE STRINGS so an un-encoded value (e.g. "NEMA34") reaches `resolve().unresolved` (the Day-2 refusal) instead of being silently coerced; closed project vocabulary (`load_case`, `method`) is enum-constrained. **Provider is explicitly a swappable implementation detail, not an architectural lock** — schema, system prompt, and the `resolve()` hand-off are provider-agnostic; only the client call differs. SDK: `google-genai` (NOT the deprecated `google-generativeai`); key in env var `GEMINI_API_KEY`. Locked.
- **AI `Spec` schema carries an optional `interfaces[].spacing_mm`.** Propagates the locked wall-bolt-spacing decision (stated `fixed` mating fact) into the Day-5 AI layer, which otherwise had no field for it — so no multi-bolt face could reach `ok()==True` via the AI path. The model may set it ONLY to transcribe a spacing the user explicitly states for existing mating holes; never invent/estimate/derive (enforced by the system prompt AND added to `assert_no_smuggled_dimensions`'s allowlist alongside `count`/`safety_factor`). Field name `spacing_mm` matches `rules.py` (`iface.get("spacing_mm")`). Not a new invariant decision — a consistency fix. Locked.
- **`hardness` is assigned deterministically in code, NOT emitted by the AI.** Standard-defined face → `fixed`; plain fastener face → `required` (per §3.1/§3.2), via `_assign_hardness()` in `ai_spec.py`. Removed from the LLM-emitted schema because it is a *classification* (which constraint may give in a conflict), not transcription, and the model was observed labeling it inconsistently (Day 5: a user-chosen wall face mislabeled `fixed`) — which would corrupt the §3.7 conflict logic that keys off hardness. Establishes the general rule: the AI transcribes, code classifies (if a field has a single correct value derivable from other fields, code sets it, not the LLM). Locked.
- **AI call hardened (Day 5).** Thinking disabled (`thinking_budget=0`) since the task is transcription not reasoning → faster, cheaper, deterministic at `temperature=0`. Retry-with-backoff (1/2/4s) on transient API errors (429 rate-limit, 500, 503) so the Day-6 interactive recompute survives the free-tier 15 RPM cap; real 4xx (400/401/403) re-raised immediately so a bad key isn't hidden. Clear `RuntimeError` on an empty/non-fabrication response instead of a cryptic `None` crash. Locked.
- **Viewer for the wrapper → Gradio (`gr.Model3D` + `Blocks`).** Pure-Python, no separate JS frontend/build step, renders a mesh directly; chat box / "why" table / accordions are near one-liners. Chosen over three.js+backend (more to break before Day 10) and Streamlit (weaker native 3D). Fits the engineers-first "a correct modestly-pretty demo beats a gorgeous hollow one" priority (§4). Answers the §10 "minimal viable 3D viewer" open question. Locked.
- **Wrapper architecture → a viewer-agnostic orchestrator (`pipeline.py`) under a thin viewer (`app.py`).** `run(intent_text)` returns one flat envelope for the three spine outcomes; heavy imports (Gemini, build123d) are lazy so control flow is de-riskable against stubs with neither dependency present (the gate still closes only on the user machine). Rationale: the risky/visual part sits on an already-tested core, the pattern of every prior day. Contract for Day 7: consume the envelope's `driven_by` list; do not re-reach into the layers. Locked.
- **AI-named interface ids are canonicalized in CODE, not trusted from the model.** A standard-defined face → `motor_face`; a plain fastener face → `wall_face` (`_assign_canonical_ids()` in `ai_spec.py`); the model's chosen label is kept only as a non-load-bearing `_ai_id` note. Extends the established rule (`hardness`, Day 5) to ids: **the AI transcribes, code classifies** — any field with a single correct value derivable from other fields is set by code. Why: the Day-3 builder / Day-4 validator look up literal ids per the locked single-bracket topology, and the model's free id choice (observed Day 6: `stepper_face`) silently broke the build while `resolve().ok()` stayed True — invisible to Day 5, surfaced only at the build. Two interfaces of the same kind raise loudly rather than clobber. Locked.
- **Web-viewer geometry → a GLB, exported natively via `export_gltf(part, path, binary=True)`.** Does NOT supersede STEP/STL — those stay the real deliverables and downloads; the GLB is presentation-only because STL is received-but-not-rendered by the Svelte-rebuilt Gradio-6 `Model3D`, whereas GLB ("the JPEG of 3D", built for WebGL) loads reliably. Lives in the Day-6 `pipeline.py` layer so the gated `day3_bracket` stays untouched; the viewer falls back to STL if the GLB export returns False. No new dependency (build123d ships `export_gltf` at top level, v0.10.0). Locked.
- **API key may be supplied via a hidden runtime `getpass` prompt (fallback to the env var).** Process-only, never written to disk or source, so the "key never in source" rule (§6) still holds; sidesteps the shell-quoting / `$env:`-vs-`set` friction (and `setx` affecting only NEW shells) that blocked the env-var approach on the user machine. Locked.
- **Live recompute edits reasons structurally (dropdowns), reruns `run_spec` with NO AI (Day 7).** REJECTED re-running the edited English intent through Gemini on each recompute: that re-inserts the model into what must be a *deterministic* reason→geometry compile, inviting the exact "is it deterministic, or is the LLM redrawing it?" question the demo exists to disarm. The AI's job is the one-time English→spec translation; a categorical reason-edit (standard / material / method / load) never invalidates its hardness/canonical-id classification, so no re-emit is needed. Mechanism: `run()` keeps only the AI step then delegates to a new shared `run_spec(spec)` seam (the dropdown path calls `run_spec` directly); `diff_traces` is a PURE shaper that compares two already-produced envelopes and authors no provenance. Dropdown choices are read from the `rules` tables (so they offer only what the system knows); recompute chains (each success rebaselines the diff). Verified on the user machine (NEMA23→NEMA17, 5 changed / 6 held, both parts PASS). Locked.
- **A refused/errored RECOMPUTE keeps the previous part on screen, not a blank viewer (Day 7).** `on_recompute` returns `gr.update()` for the visual panels (model, trace, exports, JSON) — "leave as-is" — and swaps only the verdict to "kept your previous part" + the refusal reason; State is returned unchanged so the on-screen part stays the diff baseline and the user can keep editing against what they see. Rationale: a refusal is CORRECT behavior, but a blank viewer reads as "it broke" in a live demo — the honest-refusal message must not look like a crash. OK path untouched. (Surfaced when a CNC→FDM-only edit left Material on aluminium → the un-encoded FDM+aluminium pair refused and blanked the viewer.) Locked.

---

## 9a. WHERE THIS SITS IN THE LANDSCAPE (read before pitching "unique")

The bible (§1, §2) positions this project against the **generation** camp (Zoo/Text-to-CAD, Meshy, Tripo, Spline, Hunyuan, nTop). That contrast is real and worth keeping — those tools produce a *shape* and discard the *why*, and the consumer end (Meshy/Tripo/Hunyuan, now shipped *inside* Bambu's MakerWorld) is commoditizing fast. **But generation is not this project's closest relative, and a future session must NOT pitch "store reasons, derive numbers" as unprecedented.**

The actual lineage is **Knowledge-Based Engineering (KBE) / design automation** — a mature, ~40-year-old commercial category (DriveWorks, Autodesk iLogic, Siemens NX Knowledge Fusion, CATIA Knowledge Advisor, and CPQ/configurator tools like Tacton/Configit). KBE captures engineering rules + constraints and derives the CAD model from input parameters — i.e. it *already does* "rules → geometry," turning a design problem into a configuration problem. So the **core mechanism is not novel**; claiming otherwise to an informed engineer earns a nod, not a gasp (the same lesson as the Day-0 retrieval idea). This is a feature, not a failure: the instinct landed on a *proven, valuable* architecture, not a dead end.

**What IS uncommon is the synthesis, not any single piece** — none individually unprecedented, rarely combined:
1. an **LLM front-end** turning messy natural language into the constraint spec (classic KBE needs an engineer to author rigid forms; it doesn't take "hang a NEMA 17 off a wall");
2. **provenance as a first-class, per-number, user-facing artifact** (the `driven_by` trace — KBE captures rules but rarely surfaces "this dim is 31mm *because* NEMA17" as the product itself);
3. **principled refusal** that localizes what it won't invent rather than guessing;
4. a **long-tail / individual** target — KBE is enterprise tooling for a company automating *its own* catalog; nobody points it at a person who needs one bracket.

**Honest defensibility.** Not the architecture (a KBE-literate team copies it in a weekend). The moat is (a) the **depth of encoded engineering judgment** — the rules/standards library, which compounds and is exactly the ME edge over CS-only competitors (§2); (b) **a wedge the incumbents ignore** (correct, explainable, no-skills *fit*-parts for the long tail); and (c) the **explainability / trust** story, which the probabilistic AI-CAD crowd (whose 2026 framing is "AI generates, humans validate") is structurally weak on.

**Framing to use going forward:** *a modern, natural-language, provenance-first KBE for the long tail* — not "the first/only system that derives geometry from reasons." More honest, and to an informed buyer, more credible.

---

## 10. OPEN QUESTIONS (next things to pressure-test)

- How the claims layer composes when 3+ interfaces interact (pairwise vs global feasibility check).
- Minimal viable 3D viewer choice for the wrapper (embedded STEP/STL viewer vs three.js).
- Schema representation for assemblies (multiple parts + their mating interfaces) — deferred past the single-bracket demo.
- **Categorical consequences vs the float-only keystone (RECURRING).** `bolt_count`, `ribs`, `draft_required`, `bolt_size` are categorical, and currently live outside the §3.6 keystone (which holds `float + unit`). The Day-4 validator hardcodes a 4-bolt square pattern as a result. Decision needed before a standard with a non-4 bolt count (or a ribbed topology) enters: either (a) a parallel categorical-provenance shape, or (b) a minimal extension of the keystone. Do NOT bloat §3.6 reflexively — weigh it when a real driver appears (likely the heavy-load topology scenario below).
- **Stated `fit_class` has no field in the AI `Spec` schema yet (NEW, Day 5).** `rules.py` already honours a top-level `fit_class` reason (default `normal`), but `ai_spec.py` provides no way for the model to transcribe a user-stated fit (e.g. "loose fit so the printed holes aren't tight"). Same family as the Day-5 `spacing_mm` addition: a soft reason the AI may transcribe but never invent. Add an optional field when a demo scenario actually states a fit; until then the deterministic default stands. Cheap, deferred.
- **Topology selection as a `driven_by` consequence (PROMOTED, thesis-aligned).** Let load *choose the form* — flat plate (light) vs L (moderate) vs L+gusset (heavy) — so the system derives not just the numbers but the *shape itself* from reasons. This is the purest expression of "store reasons, derive numbers." Deferred past the Day-3 gate because each topology is its own build123d construction, validation pass, and stress model (`M·c/I` is clean for the L, not for a gusset where `I` changes non-trivially). Strong candidate for a second Day-8 scripted scenario ("switch to heavy load → a rib appears, *because*").
- **Structural derivation of wall-bolt spacing (PROMOTED).** Today the wall-bolt spacing is a stated `required` fact. A future version can *derive* it from the motor's overturning moment (spacing chosen to keep bolt tension under a limit), making it a SECOND optimize-within-reason candidate alongside wall thickness — `role` would shift from `fixed` to `optimized`, the same recompute story the rest of the system already tells. Needs the moment model (Day 5+ optimize layer).
