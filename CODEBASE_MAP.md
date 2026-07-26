# CODEBASE_MAP.md — READ THIS FIRST

**Purpose.** Two pieces of code that do the same thing have crept into this
project twice (the `overturning_moment.py` / `bolt_mechanics.py` twins; three
`cantilever_stress_mpa` copies). A fresh session starts blind, and re-writing a
function is cheaper than finding it — so it gets re-written. This map is the cure:
**before adding any function or module, find it here.** If a concept already has
an owner, import it — do not reimplement it. `test_no_duplication.py` enforces the
canonical rows mechanically (and is in the CI gate), so a violation goes red.

**Single-ownership rule.** Every concept has exactly ONE home module. Bounded,
*declared* duplication (an independent verification copy) is allowed only where
this map says so.

---

## ⚠ ENVIRONMENT TRAP (found 2026-07-15) — READ BEFORE RUNNING ANY TEST

**Always run tests as `py -3.12 <file>.py`, never bare `python <file>.py`.**
This machine's default `python` resolves to **3.14**, which has **no prebuilt
`build123d` wheel** — any target that touches the kernel (`registry.py`, every
`*_family.py`, `day3_bracket.py`, etc.) fails with `ModuleNotFoundError: No
module named 'build123d'` under plain `python`. That failure is an
**interpreter-selection mistake, not a code regression** — do not "fix" it by
editing code. `requirements.txt` states the Python 3.12 pin at the top; this
note exists because that pin is easy to miss and the false-RED it causes looks
exactly like a real break. Confirmed 2026-07-15: `python run_all_tests.py`
gives a false RED on `registry`; `py -3.12 run_all_tests.py` is genuinely ALL
GREEN. If `py -3.12` isn't found, run `py -0` to list installed interpreters
before assuming the kernel isn't installed at all.

**SECOND ENVIRONMENT TRAP (found 2026-07-26, Linux/CI only, DORMANT today).**
`fea_deflection.py`'s built-solid meshing path needs `gmsh`. On **Linux**, the
`gmsh` wheel needs a chain of X11/OpenGL *system* libraries pip does not
install (`libglu1-mesa libxft2 libxrender1 libxcursor1 libxinerama1
libfontconfig1 libxext6 libx11-6 libgomp1` — present on most dev desktops,
typically absent on a clean headless/CI box) — observed in a Linux container,
not on this project's dev machine. On **Windows**, confirmed 2026-07-26: the
`gmsh` wheel is self-contained (`import gmsh; gmsh.initialize()` succeeds with
no external libraries). This repo has **no CI config today**, so there is no
Linux target where this actually bites — this note is a forward-looking
heads-up for a future Linux/CI setup, not a trap that was hit and fixed here.
`scikit-fem` / `meshio` are pure numpy/scipy and carry no such trap on any
platform. If a future Linux/CI target can't satisfy the bundle above, fall
back to the hole-free box idealization (`fea_tip_deflection_mm`, no gmsh)
rather than the built-solid path (`fea_tip_deflection_from_solid_mm`).
`requirements.txt` carries the `scikit-fem`/`meshio`/`gmsh` pins and this
same note (2026-07-26).

---

## Layer 1 — Trusted core (MACHINE-GATED; do NOT blind-edit)
Changing these needs a real kernel build + the full validator on the user machine.

| Module | Owns (canonical) | Notes |
|---|---|---|
| `provenance.py` | `DrivenValue`, `DrivenBy`, `derived` / `optimized` / `fixed` | The §3.6 keystone: every number carries its reason. |
| `rules.py` | `resolve` (spec→reasons); **all** engineering rules/constants; THE CANTILEVER stress model (`cantilever_stress_mpa`, `min_thickness_for_stress_mm`, `allowable_stress_mpa`, `cantilever_geometry`) | THE owner of engineering judgment + numbers for the bracket's bending load case. `# VERIFY` values live here. **`allowable_stress_mpa` and `PROCESS_MATERIAL` are also reused (declared, narrow) by `bearing_housing_family.py`'s own, separate RADIAL hoop-stress model** — a second, independent stress-model owner for a different loading mode, not a duplicate; see that module's row in Layer 5. **`PROCESS_MATERIAL` also carries `modulus_mpa` (Young's modulus, added 2026-07-26, `# VERIFY`) — the STIFFNESS input consumed read-only by `beam_deflection.py`'s deflection model (Layer 2), the same narrow-reuse discipline; distinct from `yield_mpa` (strength) and feeding a physically-distinct formula.** **`PROCESS_MATERIAL` also carries `poisson_ratio` (added 2026-07-26, `# VERIFY`, following the FEA-in-the-loop build spec) — a datum the analytic beam model never needed (bending deflection is nearly ν-independent) but 3D linear elasticity requires to assemble the Lamé parameters from both E and ν; consumed read-only by `fea_deflection.py` (Layer 2).** |
| `claims.py` | `conflict_report`, `buildability`, `find_conflicts` (§3.4 pre-build geometric-conflict detection) | Arithmetic conflict detection before the kernel. |
| `validate.py` | `validate` (independent, measured-from-solid post-build checks) | Re-derives from reasons; does not trust the builder. |
| `pipeline.py` | `run_spec`, `run`, `_driven_by` (the flat §3.6 shaper), `_build` seam, `diff_traces`; **the envelope shape** | Orchestration. The envelope keys are a contract `contract.py` reads. |
| `day3_bracket.py` | the build123d bracket solid construction | The only module that authors geometry. |
| `ai_spec.py` | `emit_spec` (NL→spec via Gemini), the `Spec` model | The OPTIONAL AI front-end + input spec schema. Off the integration path. |
| `app.py` | the Gradio human-demo UI | Demo only; not the product surface. |

## Layer 2 — Reference / analysis (PURE)
| Module | Owns | Notes |
|---|---|---|
| `calibrate_stress.py` | the narrow **stress-model regression guard** | **Declared verification copy** of `cantilever_stress_mpa` / `min_thickness_for_stress_mm` / `allowable_stress_mpa`: it INDEPENDENTLY re-derives them to GUARD `rules.py`. This duplication is intentional and allowed HERE ONLY. |
| `bolt_mechanics.py` | **wall-bolt / overturning mechanics** (CANONICAL) | The single home for bolt-spacing-from-overturning analysis. |
| `overturning_moment.py` | — **SUPERSEDED** by `bolt_mechanics.py` | Kept as reference only. **Must be imported by nobody** (guard-enforced). Do not extend; do not import. |
| `topology_mechanics.py` | topology / L-gusset section + trade analysis | Owner of topology-selection physics. |
| `part_model.py` | **`Orientation`, `PartTopology`** (2026-07-14: promoted out of `print_orientation.py` per `DESIGN_BRIEF_catalog_ingestion.md` step 1) — the generic, family-agnostic "a part family as declarative data" shapes; `resolve_orientation` (generic form, takes a caller-supplied name table) | Kernel-free, stdlib only. The catalog registry's shared data model. |
| `print_orientation.py` | **the build-orientation model**: its own `ORIENTATIONS` (bracket-frame instances) + `BRACKET_TOPOLOGY`, `orientation_facts` (orientation → per-hole print axis + overhang/bridge geometry FACTS) | Emits facts only — NO capability numbers, NO pass/fail (judgment stays in `process_capability.py`). Imports `Orientation`/`PartTopology` from `part_model.py` rather than defining its own (2026-07-14). `resolve_orientation` here is a **declared thin wrapper** over `part_model.resolve_orientation`, bound to this module's own `ORIENTATIONS` table — same verification-copy shape as the stress functions, not a reimplementation. **Declared mirror**: re-states the bracket topology (hole axes, the two slabs) and the one-line `wall_h = bolt_spacing + 2·margin` composition from the kernel-gated builder — the claims.py precedent (re-derived, never imported); `shelf_d`/`plate_w` are imported from `rules.cantilever_geometry`, not recomputed. Don't add another statement of either. |
| `beam_deflection.py` | **THE STIFFNESS MODEL** (spike A, 2026-07-26): `rect_second_moment_mm4`, `cantilever_tip_deflection_mm`, `min_thickness_for_deflection_mm`, `max_reach_for_deflection_mm` | A DECLARED, independent model owner — the deflection (STIFFNESS) counterpart to `rules.py`'s cantilever STRESS model and `bearing_housing_family.py`'s hoop model. Different physical quantity (δ = WL³/3EI, "will it SAG?"), not a duplicate of any stress math — passes the 2026-07-15 second-model test (shared input datum = the material's `modulus_mpa`; physically-distinct formula). First-order Euler-Bernoulli, honest for L/t≳10, NOT FEA (FEA-in-the-loop is the declared next increment and CHECKS this sizing, does not replace it). Units N/mm/MPa; self-tested against the textbook SI value (0.1mm) exactly + inverse round-trips. Kernel-free, stdlib only. |
| `constraints.py` | **THE CONSTRAINT RECONCILER** (spike A, 2026-07-26): `ThicknessConstraint`, the `manufacturing_floor`/`bending_strength`/`tip_stiffness` constructors, `reconcile_thickness`, `Sized`/`Infeasible` | The architectural step past "derive from one inequality": reconciles a SET of lower bounds on one free section dimension (floor / strength / stiffness), picks the governing one and reports WHICH (so provenance `bound_by` becomes a COMPUTED fact, not a hand-written string), and returns a structured `Infeasible` (with numbers + exits) when the governing bound exceeds a ceiling. Owns ONLY reconciliation + infeasibility — the sizing physics stay owned by `rules.py` (strength) and `beam_deflection.py` (stiffness), called never re-implemented. Deliberately NOT a general geometric constraint solver; a pluggable seam (constraints are data) is left for a future numeric/FEA constraint whose `required_mm` is computed rather than closed-form. Kernel-free. Together with `beam_deflection.py` this is the "constraint spine (spike A)" group in `run_all_tests.py`. UNTOUCHED by the FEA increment below — FEA enters at conformance, never at sizing. |
| `fea_deflection.py` | **THE FEA STIFFNESS VALIDATOR** (increment following spike A, 2026-07-26): `fea_tip_deflection_mm` (canonical: a box-idealized prismatic cantilever, native scikit-fem mesh, no gmsh), `fea_tip_deflection_from_solid_mm` (built-solid path: build123d solid → STEP → gmsh first-order tets → meshio → scikit-fem quadratic elements) | A DECLARED, independent model owner — the FEA counterpart to `beam_deflection.py`'s closed-form deflection model, paired the same way `calibrate_stress.py` pairs with `rules.py` (two derivations of the SAME quantity that must agree on a plain prismatic bar; expected to diverge once geometry gets richer, since capturing that is the point of FEA). 3D linear-elastic, quadratic (P2) tetrahedra — a HARD requirement, self-tested against linear (P1) tets locking to ~4-13% of the true deflection (would pass a member ~10x too floppy). Ruler validated against the textbook closed form (~5% agreement, refine=2) and mesh-convergence-tested (P2 self-test only needs scikit-fem). The built-solid path's own self-test MEASURED (not assumed) the real strut's root holes cost ~12-13% extra tip deflection vs a hole-free box of the same span — stable across three mesh densities, a real effect, small enough to license `strut_family.py` using the fast box path in production. FEA enters ONLY at conformance (never sizing — `constraints.py`/`beam_deflection.py` are untouched); needs build123d + gmsh only for the built-solid path (touched lazily inside `fea_tip_deflection_from_solid_mm`), so importing this module and calling `fea_tip_deflection_mm` stay gmsh-free. NOT in `run_all_tests.py` (mesh/solve is slow, gmsh needs system libs on Linux — same purity rule as the geometry-building families; closes on the user machine directly via `py -3.12 fea_deflection.py`). Honest ceiling: linear-elastic/small-deformation only, ideal clamped root (no bolt-joint compliance), inherits the `# VERIFY` modulus/Poisson's-ratio uncertainty, no buckling/contact/thermal/fatigue, one static load case on one member. |

> Known accepted minor twin: a small `shelf` geometry helper exists in both
> `bolt_mechanics.py` and `calibrate_stress.py`. Accepted (local setup helpers);
> listed in the guard's GENERIC set so it doesn't re-flag. Don't add a third.

## Layer 3 — Productization (MACHINE-VALIDATED, 2026-06-09c)
| Module | Owns (canonical) | Notes |
|---|---|---|
| `contract.py` | `PartManifest`, `build_manifest`, `design_fingerprint`, `OUTCOME_CODES`, `ProcessCapabilityReport` | The versioned output contract + determinism fingerprint + taxonomy. |
| `service.py` | `submit` (the AI-free integration surface) | THE single surface. CLI/API are transports of it. Opt-in `assess_dfm` runs the DFM gate. |
| `goldens.py` | whole-**design** non-drift regression (`fingerprint_of`, `check`) | Guards the compiled design identity. |
| `store.py` | fingerprint-keyed persistence + idempotent re-quote (`submit_cached`) | Audit trail + cache. |
| `pilot_log.py` | pilot funnel instrumentation: append-only event ledger (submission/order/fit-claim), **`funnel_metrics`**, text dashboard | A SEPARATE stream from `store.py` BY DESIGN — the content-addressed cache must stay byte-stable, so time-varying session/timestamp data lives here, joined by fingerprint. Composes `store.submit_cached` (never re-implements persistence). Logging never breaks a submission; the reader is total over dirty ledgers. Dashboard thresholds are the strategy doc's §7 targets (business judgment, not `# VERIFY`). |
| `measurement_worksheet.py` | Phase-0 evidence tool: caliper readings → stats (mean/std/SEM) + **`derive_capability`** (PROPOSED gate numbers with basis) + data-entry CSV | EVIDENCE PRODUCER, the path that turns `# VERIFY` into MACHINE-VALIDATED. Imports NOTHING from the gate and writes NO capability value — proposing is here, writing+re-freezing `FDM_PLA_CAPABILITY` is the next deliberate logged step. Records censored bores honestly; grounds the VERTICAL hole limit only (the rig prints vertically) and says so. SEM convergence answers "how many replicates". |
| `api.py` | the HTTP transport of `submit` | stdlib only. `POST /submit?dfm=1` opt-in runs the DFM gate (the HTTP form of `cli --dfm`). |
| `cli.py` | the local CLI transport of `submit` | Phase-A close tool; `--dfm` flag runs the gate. |
| `process_capability.py` | **`assess`** — the DFM / process-capability gate; **`recommend_orientation`** — the orientation chooser (ranks the canonical orientations by what fires; printability-only, layer-strength honestly unmodelled) | Owner of ALL manufacturability checks (min wall, holes, features, overhang/bridge). Consumes `print_orientation` facts when an orientation is supplied (judgment + `# VERIFY` numbers stay HERE; facts there). `FDM_PLA_CAPABILITY` numbers are `# VERIFY`. |

## Layer 4 — Tests / tooling
| Module | Role |
|---|---|
| `test_day7/8/9.py` | the day-gate pure-logic suites |
| `test_robustness.py` | proves `submit` is total over hostile input |
| `test_no_duplication.py` | **this map, enforced** — canonical ownership + superseded quarantine |
| `goldens.py` | (also the non-drift gate, above) |
| `run_all_tests.py` | one-command CI gate over the trusted core, day gates, productization layer, the catalog-ingestion layer (CATALOG group), AND the constraint spine (CONSTRAINT_SPINE group: `beam_deflection` + `constraints`, spike A 2026-07-26). 26 pure targets. `strut_family.py` is excluded (builds real geometry — same purity rule as `plate_family`/`day3_bracket`; closes on the user machine directly). `fea_deflection.py` is likewise excluded (increment following spike A, 2026-07-26) — meshing/solving is slow and the built-solid path needs gmsh (system libs on Linux) — closes on the user machine directly via `py -3.12 fea_deflection.py` and `py -3.12 strut_family.py`. |
| `gen_calibration.py` | **OUT-OF-CORE (2026-06-11a); NOT IN REPO.** Was to generate FDM calibration test-print STLs for the DFM/measurement line the 2026-06-11a pivot demoted. Never built before that pivot landed, so there is nothing to recover — do NOT reconstruct it. Reconciled 2026-07-14: this row previously read "referenced but not yet created," which was an inaccurate framing (implied it was pending work, not a closed decision). |

## Layer 5 — Catalog ingestion (2026-07-14 build; `DESIGN_BRIEF_catalog_ingestion.md`;
## reclassified 2026-07-14 strategic checkpoint)
The "vibe part editor" pointed at catalog parts: pick a base SKU (sourced from
PUBLIC STANDARDS per the design brief's §5 sourcing decision — never scraped
from a proprietary distributor), edit it in English or via a dropdown, watch
it recompute with reasons. Reuses Layer 1/2/3 wherever possible; adds exactly
the two new components the design brief names (Family Template Registry,
Catalog Dimension Adapter) plus the edit-intent and demo-entry glue they need.

**BUYER = a custom-manufacturing service (Xometry/Protolabs/SendCutSend/
Fictiv-class), NOT a catalog distributor** (locked 2026-06-11a, re-confirmed
2026-07-14). This determines which families count as PRODUCT-SURFACE
coverage below vs. OUT-OF-CORE architecture proofs — a real fab-shop order
must exist for the part, not just a clean geometry test.

| Module | Owns (canonical) | Notes |
|---|---|---|
| `fastener_family.py` | **OUT-OF-CORE (architecture proof, 2026-07-14)**: `DIN912` table, `resolve_fastener`, `build_fastener`, `FastenerRefused` | Socket head cap screw (ISO 4762, historically DIN 912 — withdrawn, see module docstring). No fab-shop order exists for a custom-machined standard screw (~$0.15 stock vs. ~$40+/weeks machined) — kept, not extended, not counted as product-surface coverage; it already did its job (proved the registry on the cleanest possible standards geometry). `DIN912`/`STOCK_LENGTHS_MM` values are `# VERIFY`; SOURCE = ISO 4762 (edition unconfirmed). Thread helix and hex-socket recess NOT modelled — **a permanent decision** (a fab shop taps to a callout; modelling adds file weight, zero manufacturing information), not a staged gap. Kernel touched only lazily inside `build_fastener`. |
| `plate_family.py` | **PRODUCT SURFACE (real coverage)**: `VESA` table, `resolve_plate`, `build_plate`, `PlateRefused`, **`check_plate_conformance`** | VESA-pattern mounting plate — a genuine custom-fab order. SOURCE = VESA FDMI Standard v1 Rev.1 (2006); `VESA`/`EDGE_MARGIN_MM` remain `# VERIFY`. Reuses `rules.PROCESS_MATERIAL` (read-only import) for the manufacturing-floor thickness — a declared, narrow reuse, not a duplicate table. **Conformance validation (design brief §4) is REAL as of 2026-07-14** (2nd of bracket→plate→shaft_collar) — reuses `validate.py`'s generic geometry probes (`_material_at`, `_ring_all_material`) via import, never edits it; self-tested with real PASS + tampered-part FAIL cases (missing hole caught). Kernel touched only lazily inside `build_plate`. |
| `hex_nut_family.py` | **OUT-OF-CORE (architecture proof, 2026-07-14)**: `DIN934` table, `resolve_nut`, `build_nut`, `NutRefused` | Hex nut (ISO 4032, historically DIN 934). Same buyer-economics disposition as `fastener_family.py` — no fab-shop order for a custom hex nut. Already did its job: proved the registry generalizes to a SECOND new geometry class (hex prism via `BuildSketch`+`RegularPolygon`+`extrude`, empirically validated against the analytic hexagon-minus-bore volume). `DIN934` is `# VERIFY`; SOURCE = ISO 4032 (edition unconfirmed; DIN 934's withdrawal status not independently re-checked, presumed same pattern as DIN 912). Thread + corner chamfers NOT modelled — **a permanent decision**, same reasoning as `fastener_family.py`. Kernel touched only lazily inside `build_nut`. |
| `shaft_collar_family.py` | **PRODUCT SURFACE (real coverage)**: `COLLAR`, `TAP_DRILL_MM` tables, `resolve_collar`, `build_collar`, `CollarRefused`, `check_collar_conformance` | Shaft collar (bore/OD/width annulus **+ a real, required, radial set-screw hole**) — a genuine custom-fab order. `COLLAR` is `# VERIFY` AND **explicitly weaker than every other table in this layer, flagged so it doesn't set the pattern**: no governing ISO/DIN standard exists for shaft collars. **THE SET-SCREW HOLE IS REAL GEOMETRY (corrected 2026-07-14, 2nd checkpoint)** — the first version mis-grouped it with fastener/nut thread modelling and left it unbuilt; that was wrong, since a hole's existence/position/size is implied by nothing (unlike a thread callout, which is complete manufacturing information on its own). It's now REQUIRED to build (a bore-only spec refuses) and its position (`set_screw.angle_deg`) + size (`set_screw.designation`) are real `EditableField`s — the collar's PRIMARY edit surface, since bore/OD/width alone is exactly what a vendor dropdown configurator already offers. Resolve-time REFUSES (never builds) an edit that would leave too little wall or axial clearance around the hole. The thread ITSELF still stays a callout (no helix cut) — that half of the original decision held. **Conformance validation (design brief §4) covers the set-screw hole too** — position, tangency to the bore, and blindness (never breaks through the far wall) — via probes with expected-position math deliberately written independent of the builder's own placement function (see `_set_screw_placement`'s docstring). Self-tested with real PASS + SIX tampered-part FAIL cases. Kernel touched only lazily inside `build_collar`. |
| `bearing_housing_family.py` | **PRODUCT SURFACE (real coverage), FAMILY 4 (2026-07-15, 2nd checkpoint)**: `BEARING` table, `RADIAL_LOAD_N`, `resolve_bearing_housing`, `build_bearing_housing`, `BearingHousingRefused`, `check_bearing_housing_conformance` | A 2-bolt flange bearing housing — bore mates to an ISO-15-series bearing OD (public, standards-defined interface); the boss/flange BODY is genuinely custom fab-shop work. Built under the CORRECTED family-selection rule (§5a) after standoff/spacer was downgraded — see `bible_update_2026-07-15a.md` block C for the evaluation (recommended over a T-slot extrusion bracket, a commodity part). **Owns a SECOND, independent stress model** (declared in this map + `test_no_duplication.py`'s OWNERSHIP, not a duplicate): a first-order RADIAL hoop-stress model (thin ring under an equivalent internal pressure) sizing the boss wall against `RADIAL_LOAD_N` — explicitly NOT `rules.py`'s cantilever-bending model (different loading mode; that table/those formulas stay `rules.py`-owned and untouched). DOES reuse, by declared import, the parts of `rules.py` that are genuinely general-purpose: `PROCESS_MATERIAL` (manufacturing floor + yield) and `allowable_stress_mpa` (yield/SF arithmetic) — same narrow-reuse discipline `plate_family.py` established. This is the first non-bracket family to exercise the OPTIMIZE-within-reason spine behavior (wall thickness is `derived` at the manufacturing floor when stress has margin, `optimized` when the hoop-stress bound actually binds — both paths self-tested for real). `BEARING`/`RADIAL_LOAD_N` are `# VERIFY`; SOURCE = ISO 15 metric deep-groove ball bearing series (608, 6000-6003, 6200-6203), transcribed from public reference bearing catalogs, not the primary ISO 15 document. Conformance validation is real (bounding box, volume, bore-open x2, wall-ring, both mount holes), self-tested with real PASS + FOUR tampered-part FAIL cases. **Current scope, stated honestly:** one bearing per housing, 2-bolt flange only (not 4-bolt), no shaft-retaining shoulder/snap-ring groove, no seal counterbore — natural next increments, not built this pass. Kernel touched only lazily inside `build_bearing_housing`. |
| `strut_family.py` | **PRODUCT SURFACE, FAMILY 5 / THE WEDGE (spike A, 2026-07-26)**: `SLENDERNESS_MAX_T_OVER_L`, `resolve_strut`, `build_strut`, `StrutRefused`, `check_strut_conformance` | A STIFFNESS-BOUND cantilever member — the smallest part on which the "amphibious-drone pontoons too long to be stiff" failure class is made structurally impossible. Root bolts to a `rules.NEMA` pattern (free, standards-defined mate); the reaching arm section is the custom body. **First family whose defining requirement is a physical PERFORMANCE bound (tip deflection), not just a geometric fit** — so it is the first to drive its free dimension through the `constraints.py` reconciler over the full {floor, strength, stiffness} set, and the first with a **STIFFNESS conformance check** (the as-built section, measured off the solid, must actually hold the deflection its reasons promised — analytic-on-measured-section today, becomes FEA-on-mesh next increment with no interface change). Headline behaviour, self-tested for real: a SANE spec sizes the section ABOVE the manufacturing floor because STIFFNESS governs (NEMA17/PLA/40mm reach/1mm allowance → 4.30mm `optimized`, where the pre-spike floor-vs-strength engine would have shipped 3.0mm and sagged ~2.9mm); a DRONE-CLASS spec (300mm reach in an 8mm envelope) is REFUSED with the computed ~65.4mm deflection and three concrete exits (shorten to ~59mm / deepen to ~40.6mm / accept ~65.4mm). Reuses `rules` (NEMA/ISO273/PROCESS_MATERIAL/LOAD/allowable) + `beam_deflection` + `constraints` + `fea_deflection` + `validate` probes, all read-only imports. **Stiffness conformance is FEA-BACKED as of the increment following spike A (2026-07-26)**: `check_strut_conformance` calls `fea_deflection.fea_tip_deflection_mm` (a validated 3D linear-elastic FEA solve on the as-built section) as the AUTHORITATIVE pass/fail, with the closed-form analytic estimate kept and reported as a cross-check — the two agree within ~12-20% on this plain prismatic bar (a checked, honest number, not assumed), a comparison scoped to prismatic geometry only (a future taper/fillet/rib should NOT be expected to preserve it; FEA stays the authority regardless). SIZING is unchanged — still the closed-form reconciler (`constraints.py`/`beam_deflection.py`), FEA enters only at conformance. Conformance self-tested with real PASS + THREE tampers (wrong-spec part; a missing root hole → only that hole fails; an under-stiff floor-thickness member → the FEA-BACKED stiffness check bites despite perfect holes). Current scope, stated honestly: transverse tip point-load only (no distributed/axial/buckling), single rectangular section (no taper/ribs), FEA is linear-elastic/small-deformation only (see `fea_deflection.py`'s honest ceiling). **NOT wired into `registry.py`/`catalog.py`** — deliberately; the spike proves the ENGINE loop (constraints+physics+reasons→geometry/refusal), not the catalog-edit breadth the 2026-07-14 market study froze pending the buyer question. Kernel touched only lazily inside `build_strut`; verified by direct invocation (`py -3.12 strut_family.py`), same purity rule as the other families. |
| `catalog.py` | **THE Catalog Dimension Adapter** (design brief component B): `CATALOG`, `list_skus`, `sku_info`, `sku_to_spec`, `search_parts` | Reads `rules.NEMA` / `fastener_family.DIN912` / `plate_family.VESA` / `hex_nut_family.DIN934` / `shaft_collar_family.COLLAR` / `bearing_housing_family.BEARING` (declared reuse — invents no dimension of its own); adds only SKU codes + descriptions + assembled base specs. 32 SKUs across 6 families as of 2026-07-15 (bracket includes NEMA34), but **real product-surface coverage is 4 families (bracket 3 + plate 4 + shaft_collar 5 + bearing_housing 8 = 20 SKUs)** — the fastener/hex_nut SKUs remain live/searchable (kept, not removed) but are architecture proofs, not counted as coverage. `search_parts` is deterministic keyword scoring ("code classifies"), not an LLM call. Kernel-free. |
| `registry.py` | **THE Family Template Registry** (design brief component A): `FamilyTemplate`, `EditableField`, `get`, `families`, `get_path`, `set_path` | Wires each family's `resolve_fn`/`build_fn` + a declared, dotted-path `editable_fields` vocabulary shared by both edit surfaces (typed English via `edit_intent.py`; a future dropdown UI). The bracket entry points at the EXISTING `rules.resolve` / `day3_bracket.build_bracket`, unchanged. `day3_bracket` (and therefore build123d) is imported LAZILY inside `_bracket_template()` — importing `registry.py` itself stays kernel-free; only touching the bracket family pulls the kernel in. |
| `catalog_pipeline.py` | `run_family_spec`, `apply_delta`, `edit_and_recompute` | The family-aware analogue of `pipeline.run_spec` — a NEW, separate orchestrator (does not edit the machine-gated `pipeline.py`), reusing its PURE shapers (`_driven_by`, `diff_traces`, `_refused`, `_errored`) so the envelope/diff shape stays byte-identical. Conformance validation (design brief §4) is real for `bracket` (reuses `validate.validate` unchanged) **and `plate`/`shaft_collar` (2026-07-14) / `bearing_housing` (2026-07-15)**; `fastener`/`hex_nut` report an honest `NOT_MODELLED` verdict PERMANENTLY (out-of-core, no further investment) rather than a fabricated pass. |
| `edit_intent.py` | `emit_delta` | Plain English → a validated spec delta. Mirrors `ai_spec.py` exactly: Gemini transcribes which declared `EditableField` label changed and to what (never a path, never a computed value); code deterministically matches the label and validates/coerces the value against that field's real vocabulary (a declared alias table, e.g. "aluminum"→"aluminium", handles common spelling variants — not a fuzzy fallback). Same provider-swappable-detail status as `ai_spec.py`. **Not in `run_all_tests.py`** (live networked API — same reason `ai_spec.py` is excluded). |
| `catalog_cli.py` | the interactive vibe-edit demo (terminal) | Describe a need → ranked candidates (`catalog.search_parts`) → pick a base SKU → real build (`catalog_pipeline.run_family_spec`) → type an edit → `edit_intent.emit_delta` → `catalog_pipeline.edit_and_recompute` → provenance diff. Human demo entry point, same role `app.py` plays for the original single-bracket demo. **Not in `run_all_tests.py`** (interactive + networked, same reason `app.py` is excluded). |
| `catalog_app.py` | the interactive vibe-edit demo (Gradio, visual) | Same loop as `catalog_cli.py`, with a live `gr.Model3D` viewer (GLB) and a running "active notes" sidebar that jots down each edit's diff as it's applied (2026-07-14, on request). Deliberately does NOT import `app.py` (that module builds its own Blocks graph as an import-time side effect); its markdown formatters are fresh, small, and format-only — no engineering logic duplicated. **Not in `run_all_tests.py`** (interactive + networked, same reason `app.py` is excluded). |

**Known gaps, stated honestly (not silently deferred):** (1) the
dropdown-based alternate edit UI (design brief's second "vibe edit" surface)
is not built — `registry.EditableField` is the shared vocabulary ready for
it, but no UI consumes it yet; (2) all catalog dimension tables in this layer
are `# VERIFY`, sourced from public reference tables (with SOURCE + EDITION
now recorded per-table, 2026-07-14), not the primary standard documents —
whether to purchase the primary ISO/DIN/NEMA/VESA documents is a BUSINESS
decision, not made unilaterally; (3) only ONE representative length per
common thread size is stocked per fastener SKU rather than every combination
(moot for product-surface purposes — fastener is out-of-core); (4) the
shaft collar supports exactly ONE set screw per collar — a second set screw
(with angular-clearance checking against the first) is a natural next
increment, not built this pass (2026-07-14 2nd checkpoint); (5) the bearing
housing (family 4, 2026-07-15) is a 2-bolt flange unit only (not 4-bolt), one
bearing per housing, with no shaft-retaining shoulder/snap-ring groove and no
seal counterbore — natural next increments, not built this pass.
**Threads (fastener/hex_nut) are explicitly NOT a gap** — see their rows
above; that is a permanent, buyer-driven decision, not deferred work. **The
shaft-collar set-screw hole is likewise no longer a gap** (was, until
2026-07-14's 2nd checkpoint corrected the mis-grouping — see that row).

---

## Before you add code (the rule that prevents the next duplicate)
1. **Find the concept above.** If it has an owner → `import` it. Never reimplement.
2. **New concept?** Add a row here naming its owner, in the same commit/session.
3. **Need an independent copy for verification?** Declare it (owner + the allowed
   copy) in BOTH this map and `OWNERSHIP` in `test_no_duplication.py`. Undeclared
   copies fail the gate.
4. **Superseding a module?** Move it to "SUPERSEDED", remove all imports of it,
   and add it to `SUPERSEDED` in the guard.
5. Run `python3 run_all_tests.py` — the guard is in it.
