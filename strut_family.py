"""
strut_family.py  --  CATALOG FAMILY (PRODUCT SURFACE):  a STIFFNESS-BOUND
cantilever member.  Spike A, 2026-07-26.

WHAT THIS FAMILY IS FOR (the wedge). A real CEO fed an amphibious-drone spec
into a generative CAD tool and got back something structurally unreal --
pontoons too long to be stiff, school-bus proportions -- because the tool had
no physics and no proportional grounding: it produced a plausible-looking SHAPE
with no notion that a long slender member sags. This family is the smallest
part on which preventing that entire class of failure is a complete, visible
win. It is NOT "generate a drone." It is one cantilevered member that mounts to
a standard interface and reaches out to carry a load -- the humblest possible
carrier of the rule "a member's proportions must be earned by physics, not
chosen because the shape looks right."

The headline behaviour, in one part:
  - a SANE spec compiles to a member whose section is DERIVED from the binding
    physical constraint -- and for a reaching member that constraint is usually
    STIFFNESS, not strength, so the engine sizes the section thicker than a
    strength-only rule would and SAYS WHY;
  - a DRONE-CLASS spec (a member too long to be stiff within its envelope) is
    REFUSED, with the computed tip deflection and concrete, physically-grounded
    exits -- shorten the reach to here, deepen the envelope to there, or accept
    this much deflection. It never guesses.

WHERE THE GEOMETRY MATES (the free root interface). To reuse an existing
standard interface with zero new standards work, the member's root bolts to a
NEMA motor-mount bolt pattern (rules.NEMA), exactly the interface the bracket
family already uses -- a public, standards-defined mating constraint. The BODY
that reaches out from it (the arm section, sized against the load) is the custom,
billable thing, the same "standard supplies the mating constraint, the body is
custom" shape as every product-surface family here (§5a rule).

GEOMETRY. A flat rectangular bar in the X-Y plane, thickness rising from Z=0
into +Z. The ROOT end (near X=0) carries the four NEMA bolt holes on their
square pattern; the bar then reaches along +X to the tip, where the transverse
load is applied. Width b (Y) is set by the root interface; the free dimension is
the thickness t (Z), sized by the constraint reconciler. Boolean-only build
vocabulary (Box + Cylinder), same complexity level as plate_family / day3_bracket.

THE CONSTRAINT SET (constraints.py) -- what makes this "reconcile", not "derive":
the thickness is bounded from below by three reasons at once --
  (1) the manufacturing floor (rules.PROCESS_MATERIAL min wall),
  (2) bending STRENGTH (rules.min_thickness_for_stress_mm -- won't break),
  (3) tip STIFFNESS (beam_deflection.min_thickness_for_deflection_mm -- won't sag),
-- and constraints.reconcile_thickness picks the governing one, records WHICH,
and refuses when it exceeds the feasibility ceiling (the stated envelope depth,
or a slenderness limit). The pre-spike engine had only (1) and a single (2)-style
inequality; (3) and the reconciliation are new.

REUSE, NOT REIMPLEMENTATION. rules.NEMA / ISO273_CLEARANCE / EDGE_MARGIN_FACTOR /
PROCESS_MATERIAL / LOAD / allowable_stress_mpa are read-only imports (the
existing owners). The strength bound is rules.py's; the stiffness bound is
beam_deflection.py's; the reconciliation is constraints.py's. Conformance reuses
validate.py's generic geometry probes. This module owns only: the family's
spec->reasons wiring, the bar geometry, and its conformance checks (including a
STIFFNESS conformance check -- see below). Kernel touched only lazily inside
build_strut.

SOURCE + EDITION: NEMA bolt pattern per rules.NEMA (see that table's SOURCE
note, # VERIFY). The reach, load case, deflection allowance, and envelope are
the engineer's stated design REQUIREMENTS (# VERIFY where they stand in for a
real duty cycle). SLENDERNESS_MAX_T_OVER_L is a first-order rule of thumb, # VERIFY.

CURRENT SCOPE, stated honestly (spike A): transverse tip point load only (no
distributed or axial load, no buckling check); a single rectangular section (no
taper, no ribs); SIZING stays the first-order closed-form Euler-Bernoulli model
(`beam_deflection.py`, via `constraints.py`'s reconciler) -- honest for a
slender member (L/t >~ 10), unchanged by the FEA increment below (FEA enters
at conformance, never at sizing; see that increment's build spec section 1).

FEA-IN-THE-LOOP (increment following spike A, 2026-07-26): the stiffness
CONFORMANCE check is now FEA-backed (`fea_deflection.fea_tip_deflection_mm`,
a validated 3D linear-elastic solve on a box idealization of the as-built
section) -- the AUTHORITATIVE pass/fail, checking this sizing on a numerical
model rather than replacing it. The closed-form analytic deflection is kept
and reported alongside as a cross-check, expected to agree with FEA within a
stated tolerance ONLY because this family's section is a plain prismatic bar
today -- see `fea_deflection.py`'s module docstring for the full honest
ceiling (linear-elastic/small-deformation only, ideal clamped root, etc.) and
its own cross-check caveat (this agreement is a prismatic-bar-only property,
not something a future taper/fillet/rib should be expected to preserve).
"""

from __future__ import annotations

from math import ceil, isclose, pi

from provenance import derived, fixed, optimized
from rules import (
    ResolveResult, NEMA, ISO273_CLEARANCE, EDGE_MARGIN_FACTOR, DEFAULT_FIT,
    DEFAULT_SF, PROCESS_MATERIAL, LOAD, allowable_stress_mpa,
)
from beam_deflection import (
    cantilever_tip_deflection_mm, max_reach_for_deflection_mm,
)
from constraints import (
    manufacturing_floor, bending_strength, tip_stiffness,
    reconcile_thickness, Sized, Infeasible, ThicknessConstraint,
)
from fea_deflection import (
    fea_tip_deflection_mm, fea_tip_deflection_from_solid_mm,
    richardson_converged_mm, stiffness_verdict,
)

# The deepest section (as a fraction of reach) still considered a slender
# "reaching member" rather than a stubby block. If stiffness demands a section
# deeper than this, the requested reaching member cannot be made stiff without
# ceasing to be the thing asked for -- a refusal, not a silent stubby part.
# # VERIFY (a first-order rule of thumb; L/t >~ 4 keeps it a member, and the
# beam model itself is honest to L/t ~ 10).
SLENDERNESS_MAX_T_OVER_L = 0.25

# ===========================================================================
# THE SIZER/VALIDATOR RECONCILIATION (increment following the FEA validator,
# 2026-07-26). SELF-CONSISTENCY, not a safety mechanism (see the module note
# above): its only job is to make resolve_strut's closed-form sizing
# conservative enough that a part it sizes reliably passes the FEA
# conformance check this SAME family runs. The correctness AUTHORITY stays
# check_strut_conformance's converged, bolt-hole-clamped FEA verdict against
# the TRUE stated delta_max -- if this knockdown is ever wrong for some
# proportion, an under-sized part FAILS CONFORMANCE LOUDLY, it does not ship.
#
# WHY A KNOCKDOWN IS NEEDED AT ALL (Step-0 diagnostic, run BEFORE either
# constant below existed): the pre-reconciliation sizer put the sane strut's
# analytic deflection at 0.998mm against a 1.0mm limit -- right at the
# boundary. Measured against the TRUE boundary condition (the part is
# restrained at its 4 NEMA bolt holes, not glued along the whole root face --
# see fea_deflection.fea_tip_deflection_from_solid_mm's `clamp_holes` mode),
# the CONVERGED real deflection is ~1.62mm -- a decisive, non-wobbling FAIL,
# confirmed at three mesh densities (mesh_size 4.3/3.01/2.15mm -> delta
# 1.6110/1.6161/1.6179mm, monotonic, <0.2% step-to-step by the finest pair).
# The gap is NOT primarily the ~12-13% "holes soften the root" effect
# measured in the prior increment (that number held span constant); it is
# dominated by the bolted root pad genuinely flexing between its two bolt
# rows under load, which the reach-only analytic idealization has no notion
# of at all. This is a real, converged, mandatory-to-fix finding -- not a
# coin-flip mesh artifact.
#
# SOLID_CONVERGENCE_ORDER -- the observed order of convergence for gmsh's
# unstructured tet remeshing of this bolt-hole-clamped solid (measured ONCE,
# from the Step-0 3-mesh study above: diffs 1.6161-1.6110=0.0051 then
# 1.6179-1.6161=0.0018, mesh ratio ~1.4 each step -> p = ln(0.0051/0.0018) /
# ln(1.4) ~ 2.9). # VERIFY -- a property of this mesh generator on this
# geometry, reused by the routine two-mesh Richardson calls below so routine
# conformance checks don't repeat a 3-mesh study every time.
SOLID_CONVERGENCE_ORDER = 2.9

# STIFFNESS_KNOCKDOWN is RETIRED (increment following the reconciliation,
# 2026-07-26). It was a flat 2.0x model-error fudge that compensated for the
# closed form's ~62% under-prediction in this regime WITHOUT the engine ever
# checking its own real answer during sizing -- a magic number, defensible
# only because conformance backstopped it. Replaced below by FEA-GROUNDED
# SIZING: the engine now anchors the section on the SAME converged, bolt-
# hole-clamped FEA the validator uses, whenever a stiffness requirement
# (delta_max) exists -- see `_fea_anchor_thickness` and its call site in
# `resolve_strut`. Sizer and validator are the same model; the knockdown's
# job (closing the model gap) is now done by construction, not compensation.

# STIFFNESS_SIZING_MARGIN -- resolve_strut's FEA-anchored search accepts a
# thickness once the CONVERGED FEA worst-case deflection is
# <= delta_max / STIFFNESS_SIZING_MARGIN, not <= delta_max exactly. # VERIFY
# -- basis: this is NOT a model-error fudge (the model gap is closed by using
# the real FEA to size) -- it exists only to clear the converged solve's OWN
# small uncertainty band (measured ~0.003-0.01mm) with real margin, so
# conformance (which checks the true, unmargined delta_max) passes decisively
# rather than landing in the inconclusive band. 1.1 is deliberately much
# smaller than the retired 2.0 -- it is a residual, not a substitute fudge.
STIFFNESS_SIZING_MARGIN = 1.1

# The FEA-anchored search is BOUNDED, not an open-ended optimizer: cap
# iterations, and REFUSE rather than grind if it can't converge within the
# cap. # VERIFY (an engineering choice on cost vs. how far a bad seed could
# be off; the 1/t^3 seeding means a typical part converges in 1-3 solves --
# see the search's own docstring for the measured iteration counts). Measured
# on the sane strut: 4 iterations landed at 0.9104mm worst-case against a
# 0.9091mm target -- a 0.14% miss, not a genuinely unconverging search --
# so the cap is set at 6 to give the (deliberately conservative, worst-case-
# driven) rescale a bit more room, not because convergence is in doubt.
FEA_SEARCH_MAX_ITERS = 6

# Mesh sizes for bolt-hole-clamped built-solid FEA (used both by the sizing
# search above and the conformance check below, via the SAME `_fea_converged_at`
# call -- so a searched-and-accepted solve and a conformance solve are the
# SAME problem at the SAME mesh densities, what makes compute-once reuse
# (`_FEA_CACHE`) valid rather than a coincidence). Always a two-mesh
# (screen + escalation) Richardson-converged solve -- no single-mesh fast
# path here, because sizing's search populates the cache for the common case
# (checking the part `resolve_strut` just sized), and a genuine cache miss
# (a tampered or never-sized part) still deserves the same decisive, banded
# verdict as sizing itself gets. # VERIFY (cost/accuracy trade -- these
# factors are the ones exercised in Step 0's diagnostic and this increment's
# self-tests, not re-derived from first principles).
STIFFNESS_SCREEN_MESH_FACTOR = 1.0        # screen mesh_size = this * thickness
STIFFNESS_ESCALATION_MESH_FACTOR = 0.7    # escalation mesh_size = this * thickness

# ===========================================================================
# THE COMPUTE-ONCE FEA CACHE. Sizing's FEA-anchored search and conformance's
# stiffness check solve the IDENTICAL problem once sizing has settled on a
# thickness (same load, same as-built section, same holes, same material) --
# so conformance reusing the search's own last (converged) solve is not
# "trusting the builder's claim", it is recognizing the SAME PROBLEM was
# already solved, keyed by the exact numeric parameters that determine the
# FEA problem. A cache MISS (different spec, tampered geometry, or a part
# never sized through resolve_strut) falls back to solving fresh -- the two
# code paths are never allowed to diverge in what they'd compute, only in
# whether they'd redundantly recompute it.
# ===========================================================================
_FEA_CACHE: dict = {}


def _fea_cache_key(load_N, width_mm, thickness_mm, modulus_mpa, poisson_ratio, clamp_holes):
    holes_key = tuple(sorted((round(x, 3), round(y, 3), round(r, 3)) for x, y, r in clamp_holes))
    return (round(load_N, 6), round(width_mm, 4), round(thickness_mm, 4),
            round(modulus_mpa, 3), round(poisson_ratio, 4), holes_key)


def _fea_converged_at(part, load_N, modulus_mpa, poisson_ratio, clamp_holes, thickness_mm, width_mm):
    """The converged (screen+escalation Richardson) bolt-hole-clamped FEA
    deflection at the ACTUAL built solid -- reused from `_FEA_CACHE` on a hit
    (same problem, already solved during sizing), else solved fresh. THE
    single place both the sizing search and conformance ask this question,
    so they can never disagree about what "the FEA answer" means."""
    key = _fea_cache_key(load_N, width_mm, thickness_mm, modulus_mpa, poisson_ratio, clamp_holes)
    cached = _FEA_CACHE.get(key)
    if cached is not None:
        return cached, True
    screen_mesh = STIFFNESS_SCREEN_MESH_FACTOR * thickness_mm
    fine_mesh = STIFFNESS_ESCALATION_MESH_FACTOR * thickness_mm
    d_screen = fea_tip_deflection_from_solid_mm(
        part, load_N, modulus_mpa, poisson_ratio, clamp_holes=clamp_holes, mesh_size_mm=screen_mesh)
    d_fine = fea_tip_deflection_from_solid_mm(
        part, load_N, modulus_mpa, poisson_ratio, clamp_holes=clamp_holes, mesh_size_mm=fine_mesh)
    converged = richardson_converged_mm(
        d_screen, d_fine, mesh_ratio=screen_mesh / fine_mesh, order=SOLID_CONVERGENCE_ORDER)
    _FEA_CACHE[key] = converged
    return converged, False


# ===========================================================================
# THE FEA-ANCHORED SIZING SEARCH (increment following the reconciliation,
# 2026-07-26). Bounded, physics-seeded, refuses rather than grinds -- see the
# module's build spec section 1 for the full design rationale. Deflection
# scales ~1/t^3 (bending) with a weaker ~1/t shear term, so rescaling by the
# cube root of how far the CONVERGED FEA's WORST CASE (converged + band)
# missed its target is a good (not exact) correction -- the loop re-verifies
# every step, so an imperfect seed/rescale only costs an extra iteration,
# never an incorrect answer. MEASURED (not estimated, across several runs) on
# the sane strut: from the closed-form seed (4.30mm) it takes 3-6 iterations
# to accept (~5.2-5.3mm, converged worst-case just under the ~0.909mm target)
# -- gmsh's unstructured tet mesher is not perfectly deterministic run-to-run,
# so the exact count varies, but it is always well inside the 6-iteration
# cap and never anywhere near converging in 1 (see the non-convergence self-
# test below, which relies on exactly that margin). Slower than a first guess
# of "one or two solves" because rescaling against the padded worst-case (not
# the bare point estimate) is a deliberately conservative, slightly under-
# corrected step each time; still bounded and still small
# compared to an open-ended search.
# ===========================================================================
def _fea_anchor_thickness(load_N, width_mm, root_len_mm, reach_mm, hole_xy, hole_dia_mm,
                           modulus_mpa, poisson_ratio, seed_t_mm, delta_max_mm,
                           ceiling_mm, max_iters=FEA_SEARCH_MAX_ITERS):
    """Bounded search for the thinnest section whose CONVERGED bolt-hole-
    clamped FEA deflection clears delta_max_mm / STIFFNESS_SIZING_MARGIN.

    Returns a dict, one of:
      {"ok": True,  "t": t, "converged": ConvergedDeflection, "n_solves": i}
      {"ok": False, "reason": "fea_infeasible", "t": t, "ceiling_mm": ..., "n_solves": i}
      {"ok": False, "reason": "fea_nonconvergent_mesh", "t": t, "converged": ..., "n_solves": i}
      {"ok": False, "reason": "fea_search_exhausted", "t": t, "converged": ..., "n_solves": max_iters}
    """
    target = delta_max_mm / STIFFNESS_SIZING_MARGIN
    length_mm = root_len_mm + reach_mm
    # Round every candidate UP to 0.01mm buildable precision BEFORE solving --
    # the same convention constraints.reconcile_thickness itself rounds to
    # (constraints._round_up_2). Solving at the rounded value means the
    # accepted t IS exactly what the final built part/thickness_mm will be,
    # so the compute-once FEA_CACHE entry keyed on it is a genuine hit later
    # (in build_strut/check_strut_conformance), not a near-miss on a few
    # thousandths of a mm. Rounding UP only makes the section stiffer, so it
    # never invalidates an already-accepted result.
    t = ceil(seed_t_mm * 100.0 - 1e-9) / 100.0
    for i in range(1, max_iters + 1):
        if t > ceiling_mm + 1e-9:
            return {"ok": False, "reason": "fea_infeasible", "t": t,
                    "ceiling_mm": ceiling_mm, "n_solves": i - 1}
        solid = _build_strut_solid(width_mm, length_mm, t, hole_xy, hole_dia_mm)
        clamp_holes = [(x, y, hole_dia_mm / 2.0) for x, y in hole_xy]
        converged, _cached = _fea_converged_at(
            solid, load_N, modulus_mpa, poisson_ratio, clamp_holes, t, width_mm)
        if not converged.order_is_sane:
            return {"ok": False, "reason": "fea_nonconvergent_mesh", "t": t,
                    "converged": converged, "n_solves": i}
        worst_case = converged.converged_mm + converged.band_mm
        if worst_case <= target:
            return {"ok": True, "t": t, "converged": converged, "n_solves": i}
        t_raw = t * (worst_case / target) ** (1.0 / 3.0)
        t = ceil(t_raw * 100.0 - 1e-9) / 100.0
    return {"ok": False, "reason": "fea_search_exhausted", "t": t,
            "converged": converged, "n_solves": max_iters}


# ===========================================================================
# 1. resolve_strut()  --  reasons -> numbers (and the reconciled thickness, or
#    a structured refusal). Same discipline as every other resolve_* here.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    for key in ("mount", "process", "requirements"):
        v = spec.get(key)
        if v is not None and not isinstance(v, dict):
            raise TypeError(f"spec[{key!r}] must be a dict")


def _compose_geometry(hole_spacing_mm, footprint_mm, edge_margin_mm, reach_mm):
    """The one place the bar's outer dimensions are composed from the mating +
    reach reasons. Stated here and INDEPENDENTLY re-stated in _expected_strut()
    (the conformance re-derivation), exactly as plate_family composes plate_w in
    build and again in _expected -- the re-derivation is the check's whole point,
    so it is deliberately not shared.
        width  b   = max(footprint, hole_spacing + 2*margin)  (root must fit the pattern)
        root_len   = hole_spacing + 2*margin                  (room for the root holes in X)
        length Lx  = root_len + reach                         (root pad + the reaching arm)
    """
    width = max(footprint_mm, hole_spacing_mm + 2 * edge_margin_mm)
    root_len = hole_spacing_mm + 2 * edge_margin_mm
    length = root_len + reach_mm
    return width, root_len, length


def resolve_strut(spec) -> ResolveResult:
    """spec = {"mount": {"nema": "NEMA17", "fit": "normal"},
               "process": {"method": "FDM", "material": "PLA"},
               "requirements": {"reach_mm": 40.0, "load_case": "light",
                                "max_tip_deflection_mm": 1.0,
                                "envelope_depth_mm": 8.0, "safety_factor": 2.0}}
    -> ResolveResult, same shape rules.resolve() produces.

    OPTIONAL requirements degrade honestly: no reach -> no reaching member to
    size (thickness falls to the floor); no load_case -> no strength/stiffness
    bound; no max_tip_deflection_mm -> no STIFFNESS bound (behaves like the
    pre-spike engine: floor vs strength only); no envelope_depth_mm -> the
    slenderness limit is the only feasibility ceiling.
    """
    _check_spec_shape(spec)
    values, unresolved = {}, []

    # --- root mating interface: NEMA pattern -> width, holes -----------------
    mount = spec.get("mount") or {}
    nema = mount.get("nema")
    nt = None
    footprint = hole_spacing = margin = hole_dia = None
    if nema is not None:
        nt = NEMA.get(nema)
        if nt is None:
            unresolved.append(("mount_nema", nema))
        else:
            hole_spacing = nt["hole_spacing_mm"]
            footprint = nt["footprint_mm"]
            bolt = nt["bolt_size"]
            fit = mount.get("fit") or DEFAULT_FIT
            row = ISO273_CLEARANCE.get(bolt)
            if row is None or fit not in row:
                unresolved.append(("mount_fit", f"{bolt}/{fit}"))
            else:
                hole_dia = row[fit]
                nominal = float(bolt.lstrip("Mm"))
                margin = EDGE_MARGIN_FACTOR * nominal
                values["hole_spacing_mm"] = derived(
                    hole_spacing, "mm", "interface", nema,
                    f"root bolt-hole spacing (square side) dictated by the {nema} pattern")
                values["footprint_mm"] = derived(
                    footprint, "mm", "interface", nema,
                    f"{nema} faceplate footprint (sets the minimum root width)")
                values["hole_dia_mm"] = derived(
                    hole_dia, "mm", "interface", f"{bolt}_{fit}",
                    f"ISO 273 {fit} clearance hole for the {bolt} root bolts of a {nema} mount")
                values["edge_margin_mm"] = derived(
                    margin, "mm", "requirement", f"edge_margin_{bolt}",
                    f"{EDGE_MARGIN_FACTOR:g}x the {bolt} nominal so a root hole clears the edge")

    # --- stated design requirements: reach, load, deflection, envelope -------
    req = spec.get("requirements") or {}
    reach = req.get("reach_mm")
    if reach is not None:
        if not isinstance(reach, (int, float)) or reach <= 0:
            unresolved.append(("reach_mm", str(reach)))
            reach = None
        else:
            values["reach_mm"] = fixed(
                float(reach), "mm", "requirement", "stated_reach",
                "how far the load must reach past the mount (the cantilever lever)")

    load_case = req.get("load_case")
    load_N = None
    if load_case is not None:
        lr = LOAD.get(load_case)
        if lr is None:
            unresolved.append(("load_case", load_case))
        else:
            load_N = lr["design_load_N"]
            values["design_load_N"] = derived(
                load_N, "N", "requirement", f"load_{load_case}",
                f"transverse design load at the tip for a {load_case} duty (# VERIFY)")

    delta_max = req.get("max_tip_deflection_mm")
    if delta_max is not None:
        if not isinstance(delta_max, (int, float)) or delta_max <= 0:
            unresolved.append(("max_tip_deflection_mm", str(delta_max)))
            delta_max = None
        else:
            values["max_tip_deflection_mm"] = fixed(
                float(delta_max), "mm", "requirement", "stated_stiffness",
                f"tip may deflect at most {delta_max:g}mm under the design load "
                "(the stiffness requirement)")

    envelope = req.get("envelope_depth_mm")
    if envelope is not None and (not isinstance(envelope, (int, float)) or envelope <= 0):
        unresolved.append(("envelope_depth_mm", str(envelope)))
        envelope = None
    elif envelope is not None:
        values["envelope_depth_mm"] = fixed(
            float(envelope), "mm", "requirement", "stated_envelope",
            f"the member's section must fit within a {envelope:g}mm-deep envelope")

    # --- process / material: floor, yield, modulus ---------------------------
    proc = spec.get("process") or {}
    method, material = proc.get("method"), proc.get("material")
    pm = PROCESS_MATERIAL.get((method, material)) if method and material else None
    if method is not None and material is not None and pm is None:
        unresolved.append(("process_material", f"{method}+{material}"))

    # --- THE RECONCILED THICKNESS (or a refusal) -----------------------------
    # Needs the root width (from the NEMA mate) + the process (for floor/yield/
    # modulus). Cross-field, same "judge only once both sides are present" shape
    # as every other family's load-derived dimension.
    if nt is not None and hole_dia is not None and pm is not None:
        width, root_len, length = _compose_geometry(hole_spacing, footprint, margin, reach or 0.0)
        sf = req.get("safety_factor")
        if sf is None or sf <= 0:
            sf = DEFAULT_SF

        if reach is None:
            # No reaching member to size against -- the floor governs, stated so.
            values["thickness_mm"] = derived(
                pm["min_wall_mm"], "mm", "process", f"{method}_{material}",
                f"{material} on {method} floor governs; no reach stated, so there "
                "is no cantilever to size a section against")
        else:
            # Build the CLOSED-FORM constraint SET -- a seed + a feasibility
            # pre-check, using the TRUE stated delta_max (no knockdown/margin
            # here; the closed form is OPTIMISTIC, so if it already can't fit
            # the ceiling, FEA -- which needs at least as much -- can't either;
            # refusing here costs zero FEA solves).
            cons = [manufacturing_floor(pm["min_wall_mm"], method, material)]
            if load_N is not None:
                allow = allowable_stress_mpa(pm["yield_mpa"], sf)
                cons.append(bending_strength(load_N, reach, width, allow, material, sf))
                if delta_max is not None and "modulus_mpa" in pm:
                    cons.append(tip_stiffness(load_N, reach, width, pm["modulus_mpa"],
                                              delta_max, material))

            # Feasibility ceiling: the tighter of the stated envelope and the
            # slenderness limit (a section deeper than this stops being a
            # reaching member).
            slender_ceiling = SLENDERNESS_MAX_T_OVER_L * reach
            if envelope is not None and envelope <= slender_ceiling:
                ceiling, clabel = envelope, f"{envelope:g}mm envelope"
            else:
                ceiling, clabel = slender_ceiling, (
                    f"slenderness limit t<={SLENDERNESS_MAX_T_OVER_L:g}*reach "
                    f"= {slender_ceiling:.2f}mm")

            outcome = reconcile_thickness(cons, ceiling_mm=ceiling, ceiling_label=clabel)
            can_fea_anchor = (delta_max is not None and load_N is not None
                              and "modulus_mpa" in pm and "poisson_ratio" in pm)

            if isinstance(outcome, Infeasible):
                # CLOSED-FORM INFEASIBLE -- refuse now, before any FEA (see
                # above: the optimistic closed form already can't fit, so FEA
                # (needing at least as much) certainly can't either).
                exits = {}
                if load_N is not None and delta_max is not None and "modulus_mpa" in pm:
                    E = pm["modulus_mpa"]
                    l_max = max_reach_for_deflection_mm(load_N, outcome.ceiling_mm, width, E, delta_max)
                    d_at_ceiling = cantilever_tip_deflection_mm(load_N, reach, width, outcome.ceiling_mm, E)
                    exits = {
                        "shorten_reach_to_mm": round(l_max, 1),
                        "deepen_section_to_mm": round(outcome.required_mm, 2),
                        "or_accept_deflection_mm": round(d_at_ceiling, 1),
                    }
                msg = (
                    f"proportion not stiff (closed-form pre-check, 0 FEA cost): a "
                    f"{reach:.0f}mm reach carrying ~{load_N:.0f}N needs a section >= "
                    f"{outcome.required_mm:.2f}mm to hold tip deflection <= {delta_max:g}mm, "
                    f"but the {outcome.ceiling_label} caps it at {outcome.ceiling_mm:.2f}mm "
                    f"(a {reach:.0f}mm member at {outcome.ceiling_mm:.2f}mm would "
                    f"deflect ~{exits.get('or_accept_deflection_mm', float('nan')):.1f}mm). "
                    f"Exits: shorten reach to <= {exits.get('shorten_reach_to_mm')}mm, "
                    f"OR deepen the section/envelope to >= {exits.get('deepen_section_to_mm')}mm, "
                    f"OR accept tip deflection >= {exits.get('or_accept_deflection_mm')}mm")
                unresolved.append(("proportion_not_stiff", msg))

            elif not can_fea_anchor:
                # No stiffness requirement (or missing material data for it) --
                # floor/strength closed-form sizing only, no FEA involved, same
                # as every non-stiffness-bound family.
                t = outcome.thickness_mm
                b = outcome.binding
                demands = ", ".join(f"{c.name} {c.required_mm:.2f}mm"
                                    for c in outcome.requirements)
                if b.role == "derived":
                    values["thickness_mm"] = derived(
                        t, "mm", b.source_type, b.source_id,
                        f"{b.explain}; it governs over [{demands}]")
                else:
                    values["thickness_mm"] = optimized(
                        t, "mm", b.source_id, b.bound_by,
                        f"{b.explain}; this bound governs over [{demands}] "
                        f"-> section sized to {t:.2f}mm")

            else:
                # FEA-GROUNDED SIZING (increment following the sizer/validator
                # reconciliation, 2026-07-26): a stiffness requirement exists,
                # so size by anchoring on the SAME converged, bolt-hole-clamped
                # FEA the validator uses -- not by a closed-form estimate known
                # to be ~62% non-conservative in this regime, and not by a flat
                # knockdown compensating for that gap. Seeded at the closed-
                # form's OWN accepted thickness (whatever bound governed it),
                # because a stiffness-bound seed is close and floor/strength-
                # bound seeds still get FEA-verified (the whole reason this
                # spec introduces no slenderness threshold -- a floor-governed
                # part can still be too floppy once FEA/holes are accounted
                # for, and a threshold keyed on slenderness would miss it).
                hole_xy = [(root_len / 2 + hx * hole_spacing / 2, hy * hole_spacing / 2)
                          for hx in (-1, 1) for hy in (-1, 1)]
                search = _fea_anchor_thickness(
                    load_N, width, root_len, reach, hole_xy, hole_dia,
                    pm["modulus_mpa"], pm["poisson_ratio"], outcome.thickness_mm,
                    delta_max, ceiling)

                if not search["ok"]:
                    reason = search["reason"]
                    if reason == "fea_infeasible":
                        # FEA-INFEASIBLE: the optimistic closed form thought this
                        # fit, but the FEA-anchored search's rescale pushed past
                        # the ceiling -- FEA caught what the closed form missed.
                        E = pm["modulus_mpa"]
                        l_max = max_reach_for_deflection_mm(load_N, ceiling, width, E, delta_max)
                        d_at_ceiling = cantilever_tip_deflection_mm(load_N, reach, width, ceiling, E)
                        msg = (
                            f"proportion not stiff (FEA-anchored search, {search['n_solves']} "
                            f"solve(s) before exceeding the ceiling): a {reach:.0f}mm reach "
                            f"carrying ~{load_N:.0f}N needed a section >= {search['t']:.2f}mm "
                            f"per the CONVERGED bolt-hole-clamped FEA to hold tip deflection <= "
                            f"{delta_max:g}mm (with margin), but the {clabel} caps it at "
                            f"{ceiling:.2f}mm. The closed form alone thought this fit "
                            f"(it is optimistic in this regime) -- FEA caught it. Exits "
                            f"(closed-form estimates, not FEA-verified): shorten reach to <= "
                            f"{round(l_max, 1)}mm, OR deepen the section/envelope to >= "
                            f"{search['t']:.2f}mm (FEA-verified), OR accept ~{round(d_at_ceiling, 1)}mm "
                            f"deflection at the ceiling (closed-form estimate)")
                        unresolved.append(("proportion_not_stiff", msg))
                    else:
                        # fea_nonconvergent_mesh / fea_search_exhausted: refuse
                        # rather than trust an unconverged or unresolved search --
                        # the numerical refuse-don't-guess discipline, applied to
                        # the sizing loop itself, not just the conformance verdict.
                        conv = search.get("converged")
                        conv_txt = (f"last converged estimate {conv.converged_mm:.4f}mm "
                                   f"+/- {conv.band_mm:.4f}mm" if conv is not None
                                   else "no converged estimate obtained")
                        msg = (
                            f"FEA-anchored sizing search did not converge within "
                            f"{search['n_solves']} solve(s) (reason: {reason}; last "
                            f"attempted thickness {search['t']:.2f}mm; {conv_txt}) -- "
                            "refusing rather than trusting an unresolved search")
                        unresolved.append(("proportion_not_stiff", msg))
                else:
                    t = search["t"]
                    conv = search["converged"]
                    fea_constraint = ThicknessConstraint(
                        name="tip_stiffness_fea", required_mm=t,
                        role="optimized", source_type="objective", source_id="minimize_mass",
                        bound_by=(f"tip_deflection(FEA,converged,bolt-hole-clamped,"
                                 f"{search['n_solves']} solve(s)) <= delta_max/"
                                 f"{STIFFNESS_SIZING_MARGIN:g}"),
                        explain=(
                            f"thinnest section (of those tried) whose CONVERGED bolt-hole-"
                            f"clamped FEA deflection ({conv.converged_mm:.4f}mm +/- "
                            f"{conv.band_mm:.4f}mm) clears {delta_max:g}mm/"
                            f"{STIFFNESS_SIZING_MARGIN:g} = {delta_max / STIFFNESS_SIZING_MARGIN:.4f}mm "
                            f"({material}, ~{load_N:.0f}N at {reach:.0f}mm reach); "
                            f"{search['n_solves']} FEA solve(s) to converge from the closed-form "
                            f"seed ({outcome.thickness_mm:.2f}mm) -- the closed form alone under-"
                            f"predicts the true (holed, bolted-root) deflection in this regime, "
                            "which is why sizing anchors on FEA rather than a knockdown"))
                    cons2 = [manufacturing_floor(pm["min_wall_mm"], method, material)]
                    if load_N is not None:
                        cons2.append(bending_strength(load_N, reach, width, allow, material, sf))
                    cons2.append(fea_constraint)
                    outcome2 = reconcile_thickness(cons2, ceiling_mm=ceiling, ceiling_label=clabel)

                    if isinstance(outcome2, Sized):
                        t2 = outcome2.thickness_mm
                        b2 = outcome2.binding
                        demands2 = ", ".join(f"{c.name} {c.required_mm:.2f}mm"
                                             for c in outcome2.requirements)
                        if b2.role == "derived":
                            values["thickness_mm"] = derived(
                                t2, "mm", b2.source_type, b2.source_id,
                                f"{b2.explain}; it governs over [{demands2}]")
                        else:
                            values["thickness_mm"] = optimized(
                                t2, "mm", b2.source_id, b2.bound_by,
                                f"{b2.explain}; this bound governs over [{demands2}] "
                                f"-> section sized to {t2:.2f}mm")
                    else:
                        # Extremely unlikely (the FEA search already respected
                        # the ceiling), but handle it rather than assume it away.
                        unresolved.append((
                            "proportion_not_stiff",
                            f"post-FEA reconciliation infeasible: the FEA-sized "
                            f"{t:.2f}mm section exceeds the {clabel} at "
                            f"{outcome2.ceiling_mm:.2f}mm"))

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 2. build_strut()  --  numbers -> solid. NO dimension literals. Refuses.
# ===========================================================================
NEEDED = ["hole_spacing_mm", "footprint_mm", "hole_dia_mm", "edge_margin_mm",
          "reach_mm", "thickness_mm"]


class StrutRefused(Exception):
    """Raised instead of building a wrong or too-floppy part when the spec can't
    be honoured -- including the drone-class 'proportion not stiff' refusal."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise StrutRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def _build_strut_solid(width_mm, length_mm, thickness_mm, hole_xy, hole_dia_mm):
    """Build the strut's build123d solid at EXPLICIT dimensions -- no resolve
    inside, no dimension literals. Factored out of `build_strut` (increment
    following the sizer/validator reconciliation, 2026-07-26) so the FEA-
    anchored sizing search (`_fea_anchor_thickness`) can build candidate
    geometry at trial thicknesses during resolution, before a final spec-
    driven build ever happens."""
    from build123d import BuildPart, Box, Cylinder, Locations, Mode

    overshoot = thickness_mm + 4
    with BuildPart() as bp:
        with Locations((length_mm / 2, 0, thickness_mm / 2)):
            Box(length_mm, width_mm, thickness_mm)
        with Locations(*[(x, y, thickness_mm / 2) for x, y in hole_xy]):
            Cylinder(hole_dia_mm / 2, overshoot, mode=Mode.SUBTRACT)
    return bp.part


def build_strut(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    res = resolve_strut(spec)
    if not res.ok():
        raise StrutRefused(
            "spec names reasons this layer can't honour: " + " | ".join(
                f"{kind}: {ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    s = V["hole_spacing_mm"]
    hd, margin, reach, t = V["hole_dia_mm"], V["edge_margin_mm"], V["reach_mm"], V["thickness_mm"]
    width, root_len, length = _compose_geometry(s, V["footprint_mm"], margin, reach)
    hole_xy = [(root_len / 2 + hx * s / 2, hy * s / 2) for hx in (-1, 1) for hy in (-1, 1)]

    part = _build_strut_solid(width, length, t, hole_xy, hd)

    layout = {"length": length, "width": width, "root_len": root_len,
              "thickness_mm": t, "reach_mm": reach, "hole_xy": hole_xy}
    return part, res.values, layout


# ===========================================================================
# 3. CONFORMANCE VALIDATION -- geometry AND stiffness, both measured from the
#    built solid, never trusted from build_strut's numbers. Same discipline as
#    plate_family.check_plate_conformance, plus a STIFFNESS check that no other
#    family has, because this is the first family whose defining requirement is
#    a physical performance bound (deflection), not just a geometric fit.
# ===========================================================================
def _expected_strut(values):
    g = {k: values[k].value for k in values}
    s = g["hole_spacing_mm"]
    hd, margin, reach = g["hole_dia_mm"], g["edge_margin_mm"], g["reach_mm"]
    t = g["thickness_mm"]
    width, root_len, length = _compose_geometry(s, g["footprint_mm"], margin, reach)
    holes = [(root_len / 2 + hx * s / 2, hy * s / 2, hd / 2)
             for hx in (-1, 1) for hy in (-1, 1)]
    return dict(length=length, width=width, t=t, holes=holes, hd=hd,
                reach=reach, root_len=root_len,
                load_N=g.get("design_load_N"), modulus_mpa=None,
                delta_max=g.get("max_tip_deflection_mm"))


def check_strut_conformance(part, spec):
    """(part, spec) -> validate.Report. Geometry conformance (bbox / volume /
    root holes) PLUS stiffness conformance -- FEA-BACKED (the AS-BUILT section,
    meshed as a box idealization and solved by 3D linear-elastic FEA, must
    actually hold the tip deflection its reasons promised), with the closed-
    form analytic estimate kept and reported alongside as a cross-check."""
    from validate import Report, _material_at, _ring_all_material

    rep = Report()
    res = resolve_strut(spec)
    rep.add("reasons resolved", res.ok(),
            "every reason the spec names must be understood (incl. a stiff-enough proportion)",
            "all reasons resolved" if res.ok()
            else "unresolved: " + " | ".join(f"{k}={v}" for k, v in res.unresolved))
    if not res.ok():
        return rep

    E = _expected_strut(res.values)
    length, width, t = E["length"], E["width"], E["t"]

    # (a)+(b) overall extents are a composition of the mate + reach reasons.
    bb = part.bounding_box()
    got = (bb.size.X, bb.size.Y, bb.size.Z)
    want = (length, width, t)
    bbox_ok = all(isclose(a, b, abs_tol=0.05) for a, b in zip(got, want))
    rep.add("bounding box matches reasons", bbox_ok,
            "overall bar size is (root_len+reach) x root-width x reconciled-thickness",
            f"got {tuple(round(v,2) for v in got)} vs want {tuple(round(v,2) for v in want)} mm")

    # (a)+(b) no missing/extra material -- real volume vs reason-derived.
    expected_vol = length * width * t - sum(pi * hr ** 2 * t for _, _, hr in E["holes"])
    actual_vol = part.volume
    vol_ok = isclose(expected_vol, actual_vol, rel_tol=2e-3)
    rep.add("no missing material (volume)", vol_ok,
            "fused bar minus its root holes must equal what the reasons add up to",
            f"expected {expected_vol:.1f} vs actual {actual_vol:.1f} mm^3 "
            f"(diff {abs(expected_vol-actual_vol):.2f})")

    # (a)+(b) every root bolt hole present, on pattern, surrounded by material.
    for i, (hx, hy, hr) in enumerate(E["holes"], 1):
        axis = _material_at(part, (hx, hy, t / 2))
        ring = _ring_all_material(part, hx, hy, hr, "xy", t / 2)
        open_ok = axis < 1e-4
        held_ok = ring is not None and ring > 0.05
        passed = open_ok and held_ok
        why = ("open at axis, solid all around" if passed else
               f"axis NOT open (material {axis:.3f})" if not open_ok else
               f"hole not surrounded by material (ring {ring:.3f})")
        rep.add(f"root bolt hole {i}/4", passed,
                f"NEMA pattern @ ({hx:.1f},{hy:.1f}) dia {2*hr:.2f}mm", why)

    # (c) STIFFNESS CONFORMANCE -- the check no other family has. FEA-BACKED
    # on the ACTUAL BUILT SOLID, clamped at the real bolt-hole walls
    # (`fea_deflection.fea_tip_deflection_from_solid_mm(..., clamp_holes=...)`)
    # -- the physically defensible restraint for a clearance-fit bolted root,
    # NOT an idealized flat face. THE AUTHORITATIVE pass/fail is the SAME
    # CONVERGED verdict (`_fea_converged_at` + `stiffness_verdict`) that
    # FEA-grounded SIZING computes and accepts against -- sizer and validator
    # ask the identical question, so a part `resolve_strut` sizes is checked
    # here against the TRUE, unmargined delta_max, not the margined sizing
    # target. `_fea_converged_at` is COMPUTE-ONCE: if this part's exact
    # (load, section, holes, material) already got solved during sizing, this
    # is a cache hit, not a redundant solve; a tampered/never-sized part is a
    # cache miss and gets solved fresh here. The closed-form analytic estimate
    # (reach-only, hole-free box) is kept and reported alongside as a cross-
    # check -- EXPECTED to diverge from this holed, bolted-root FEA (that
    # divergence is WHY sizing anchors on FEA rather than the closed form),
    # scoped prismatic-bar-only per the module's cross-check caveat -- FEA,
    # never the analytic estimate, is the authority.
    if E["delta_max"] is not None and E["load_N"] is not None:
        proc = spec.get("process", {})
        pm = PROCESS_MATERIAL.get((proc.get("method"), proc.get("material")))
        E_mod = pm.get("modulus_mpa") if pm else None
        nu = pm.get("poisson_ratio") if pm else None
        if E_mod and nu:
            b_built, t_built = bb.size.Y, bb.size.Z   # the section as MADE
            analytic_delta = cantilever_tip_deflection_mm(
                E["load_N"], E["reach"], b_built, t_built, E_mod)

            try:
                clamp_holes = E["holes"]   # already (x, y, radius) tuples
                converged, cache_hit = _fea_converged_at(
                    part, E["load_N"], E_mod, nu, clamp_holes, t_built, b_built)
                verdict, verdict_reason = stiffness_verdict(converged, E["delta_max"])
                stiff_ok = verdict == "pass"
                fea_report_mm = converged.converged_mm
                verdict_detail = (
                    f"{'cache hit (already solved during sizing)' if cache_hit else 'solved fresh'}: "
                    f"{verdict_reason}")
            except Exception as e:
                # Never crash conformance -- an FEA setup failure (e.g. a
                # tampered part with unrecognizable hole geometry) is itself
                # a conformance FAILURE, reported, not an uncaught exception.
                stiff_ok = False
                verdict = "fail (FEA error)"
                fea_report_mm = float("nan")
                verdict_detail = f"FEA could not evaluate this part: {e}"

            cross_check_pct = (abs(fea_report_mm - analytic_delta) / analytic_delta
                                if fea_report_mm == fea_report_mm else float("nan"))  # NaN-safe
            rep.add("stiffness (tip deflection within allowance)", stiff_ok,
                    f"as-built section must hold tip deflection <= {E['delta_max']:g}mm "
                    f"under ~{E['load_N']:.0f}N at {E['reach']:.0f}mm reach "
                    "(FEA-backed, bolt-hole-clamped, converged, authoritative)",
                    f"verdict={verdict}: {verdict_detail}; as-built {b_built:.2f}x"
                    f"{t_built:.2f}mm section; analytic cross-check (reach-only box) "
                    f"~{analytic_delta:.3f}mm ({cross_check_pct:.1%} apart -- expected to "
                    "diverge: holed+bolted-root FEA vs a plain hole-free box)")

    return rep


# ===========================================================================
# Self-tests -- run directly:  py -3.12 strut_family.py
# ===========================================================================
if __name__ == "__main__":
    def close(a, b, tol=1e-9):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    # ---- SANE SPEC: stiffness governs, the section is sized above the floor --
    sane = {"mount": {"nema": "NEMA17"},
            "process": {"method": "FDM", "material": "PLA"},
            "requirements": {"reach_mm": 40.0, "load_case": "light",
                             "max_tip_deflection_mm": 1.0, "envelope_depth_mm": 8.0}}
    res = resolve_strut(sane)
    assert res.ok(), res.unresolved
    tv = res.values["thickness_mm"]
    # stiffness binds -> the value is 'optimized', bound by a FEA-anchored
    # sizing bound (not the old flat knockdown), and thicker than the 3.0mm
    # floor (which is exactly what a strength-only engine would have shipped).
    assert tv.driven_by.role == "optimized", tv.driven_by.role
    assert tv.driven_by.bound_by.startswith("tip_deflection(FEA,converged,bolt-hole-clamped,"), \
        tv.driven_by.bound_by
    assert tv.value > 3.0, tv.value

    # ---- PASS -- provenance names the FEA sizing METHOD, not a magic number --
    # (this is the STRING assertion the spec asks for -- the sized thickness
    # must read as a defensible, recorded computation, never a bare fudge
    # factor). Names: the FEA method, that it's converged, the solve count,
    # and states plainly why sizing anchors on FEA (the closed form under-
    # predicts in this regime).
    expl = tv.driven_by.explanation
    assert "CONVERGED bolt-hole-clamped FEA" in expl, expl
    assert "FEA solve(s) to converge" in expl, expl
    assert "closed form alone under-predicts" in expl, expl

    # Width is DERIVED from the reasons (NEMA17: max(footprint 42.3, 31+2*6)=43.0),
    # not hardcoded -- so downstream proofs use the same section the part is
    # actually built to.
    b_sane = max(res.values["footprint_mm"].value,
                 res.values["hole_spacing_mm"].value + 2 * res.values["edge_margin_mm"].value)
    E_pla = PROCESS_MATERIAL[("FDM", "PLA")]["modulus_mpa"]
    nu_pla = PROCESS_MATERIAL[("FDM", "PLA")]["poisson_ratio"]

    # ---- TAMPER -- the sizer is still meaningfully more conservative than ----
    # the raw closed form (guards a silent refactor that reverts to pure
    # closed-form sizing): the closed form ALONE (no FEA-anchoring at all,
    # the TRUE stated delta_max, no margin) gives ~4.30mm -- if a future edit
    # drops the FEA-anchored search, tv.value would silently fall back to
    # that thinner, non-conservative value.
    from beam_deflection import min_thickness_for_deflection_mm
    t_closed_form_only = min_thickness_for_deflection_mm(40.0, 40.0, b_sane, E_pla, 1.0)
    assert tv.value > t_closed_form_only * 1.1, (tv.value, t_closed_form_only)

    # PROOF the old (pre-reconciliation) behaviour would have sagged: a 3.0mm
    # floor section at this reach/load exceeds the 1.0mm allowance by the
    # analytic estimate, but the FEA-anchored section does not.
    floor_delta = cantilever_tip_deflection_mm(40.0, 40.0, b_sane, 3.0, E_pla)
    built_delta = cantilever_tip_deflection_mm(40.0, 40.0, b_sane, tv.value, E_pla)
    assert floor_delta > 1.0, floor_delta       # the floor part would sag

    # ---- PASS -- sizer == validator BY CONSTRUCTION (the crux) ---------------
    # The exact FEA problem resolve_strut's search accepted (same load,
    # section, holes, material) must already be a hit in `_FEA_CACHE` -- proof
    # that sizing's own last solve IS the validator's evidence, not a separate
    # claim -- and that cached converged result must clear the TRUE stated
    # delta_max (not the margined sizing target), because sizing and
    # validation are the same model now, not two bridged by a fudge factor.
    root_len_sane = res.values["hole_spacing_mm"].value + 2 * res.values["edge_margin_mm"].value
    hole_xy_sane = [(root_len_sane / 2 + hx * res.values["hole_spacing_mm"].value / 2,
                     hy * res.values["hole_spacing_mm"].value / 2)
                    for hx in (-1, 1) for hy in (-1, 1)]
    clamp_holes_sane = [(x, y, res.values["hole_dia_mm"].value / 2) for x, y in hole_xy_sane]
    cache_key_sane = _fea_cache_key(40.0, b_sane, tv.value, E_pla, nu_pla, clamp_holes_sane)
    assert cache_key_sane in _FEA_CACHE, (
        "the sizer's own accepted FEA problem should already be cached from its search")
    sizer_verdict, _ = stiffness_verdict(_FEA_CACHE[cache_key_sane], 1.0)
    assert sizer_verdict == "pass", (
        f"the sizer's own accepted thickness must pass the validator's TRUE-limit "
        f"verdict: {_FEA_CACHE[cache_key_sane]}")

    # ---- build the sane part + FULL conformance (incl. stiffness) PASSES -----
    partS, valsS, layoutS = build_strut(sane)
    assert partS.volume > 0 and len(partS.solids()) == 1
    bbS = partS.bounding_box()
    # width = footprint 42.3 vs spacing+2*margin = 31 + 2*6 = 43 -> 43 wins
    assert close(bbS.size.Y, 43.0, tol=1e-6), bbS.size.Y
    assert close(bbS.size.Z, tv.value, tol=1e-6)
    repS = check_strut_conformance(partS, sane)
    assert repS.all_passed(), [(c.name, c.detail) for c in repS.checks if not c.passed]
    names = {c.name for c in repS.checks}
    assert "stiffness (tip deflection within allowance)" in names   # the new check ran

    # ---- PASS -- the headline property: the sane strut passes its own -------
    # CONVERGED, bolt-hole-clamped FEA validator robustly, not by luck --
    # exactly the property the pre-reconciliation engine could NOT guarantee
    # (analytic sat at 0.998mm against 1.0mm; the true bolt-hole-clamped
    # deflection was ~1.62mm, a silent FAIL). Assert conformance's verdict is
    # a CACHE HIT (proof compute-once reuse actually happened -- sizing's own
    # search solved this exact problem already, conformance didn't redo it).
    stiff_check = next(c for c in repS.checks if c.name.startswith("stiffness"))
    assert "cache hit" in stiff_check.detail, stiff_check.detail
    assert "verdict=pass" in stiff_check.detail, stiff_check.detail

    # ---- PASS -- verify the SAME conclusion holds at a materially finer -----
    # escalation mesh too, i.e. it is not a coincidence of one particular
    # mesh-size pair (the "refine 2 AND 3 AND 4, no wobble" property, adapted
    # to this path's mesh-size-driven refinement rather than MeshTet's
    # integer `refine` levels).
    holes_S = [(hx, hy, valsS["hole_dia_mm"].value / 2) for hx, hy in layoutS["hole_xy"]]
    d_screen = fea_tip_deflection_from_solid_mm(
        partS, valsS["design_load_N"].value, E_pla, nu_pla,
        clamp_holes=holes_S, mesh_size_mm=tv.value * STIFFNESS_SCREEN_MESH_FACTOR)
    d_extra_fine = fea_tip_deflection_from_solid_mm(
        partS, valsS["design_load_N"].value, E_pla, nu_pla,
        clamp_holes=holes_S, mesh_size_mm=tv.value * 0.5)
    converged_extra = richardson_converged_mm(
        d_screen, d_extra_fine, mesh_ratio=STIFFNESS_SCREEN_MESH_FACTOR / 0.5,
        order=SOLID_CONVERGENCE_ORDER)
    assert converged_extra.order_is_sane, converged_extra
    assert converged_extra.converged_mm + converged_extra.band_mm <= 1.0, (
        "the sane strut must clear the true 1.0mm limit at a materially finer "
        f"mesh too, not just the routine escalation pair: {converged_extra}")

    # ---- DRONE-CLASS SPEC: too long to be stiff -> REFUSED with exits ---------
    drone = {"mount": {"nema": "NEMA17"},
             "process": {"method": "FDM", "material": "PLA"},
             "requirements": {"reach_mm": 300.0, "load_case": "light",
                              "max_tip_deflection_mm": 0.5, "envelope_depth_mm": 8.0}}
    rd = resolve_strut(drone)
    assert not rd.ok(), "an over-long slender member must be refused, not built"
    kinds = {k for k, _ in rd.unresolved}
    assert "proportion_not_stiff" in kinds
    msg = dict(rd.unresolved)["proportion_not_stiff"]
    assert "shorten reach" in msg and "deflect" in msg
    try:
        build_strut(drone)
        raise AssertionError("expected StrutRefused for the drone-class proportion")
    except StrutRefused as e:
        assert "proportion_not_stiff" in str(e)

    # the SAME proportion is buildable once the envelope is deep enough (the
    # refusal is about proportion-vs-limit, not a hard 'no'). Deeper than the
    # pre-knockdown increment needed (~45mm) because the knocked-down effective
    # delta_max demands a thicker section for the same reach/load.
    ok_env = {**drone, "requirements": {**drone["requirements"], "envelope_depth_mm": 60.0}}
    assert resolve_strut(ok_env).ok(), "a deep enough envelope makes it feasible"

    # ---- unknown mount / process are surfaced, never guessed -----------------
    assert not resolve_strut({"mount": {"nema": "NEMA99"}}).ok()
    badp = resolve_strut({"mount": {"nema": "NEMA17"},
                          "process": {"method": "FDM", "material": "ABS"},
                          "requirements": {"reach_mm": 40.0}})
    assert ("process_material", "FDM+ABS") in badp.unresolved

    # =====================================================================
    # CONFORMANCE TAMPER TESTS -- a validator with no teeth is theatre.
    # =====================================================================
    from build123d import BuildPart, Box, Cylinder, Locations, Mode

    # TAMPER 1: right part, wrong (edited) spec -- judge the sane solid against
    # a spec asking for a longer reach; its length/holes were never re-cut.
    longer = {**sane, "requirements": {**sane["requirements"], "reach_mm": 80.0}}
    repT1 = check_strut_conformance(partS, longer)
    assert not repT1.all_passed(), "the wrong part for the edited reach must FAIL"

    # TAMPER 2: a bar with one root hole never cut (a builder that "forgot").
    def missing_one_hole(spec):
        V = {k: dv.value for k, dv in resolve_strut(spec).values.items()}
        s = V["hole_spacing_mm"]
        hd, margin, reach, t = V["hole_dia_mm"], V["edge_margin_mm"], V["reach_mm"], V["thickness_mm"]
        width, root_len, length = _compose_geometry(s, V["footprint_mm"], margin, reach)
        xy = [(root_len / 2 + hx * s / 2, hy * s / 2) for hx in (-1, 1) for hy in (-1, 1)][:-1]
        with BuildPart() as bp:
            with Locations((length / 2, 0, t / 2)):
                Box(length, width, t)
            with Locations(*[(x, y, t / 2) for x, y in xy]):
                Cylinder(hd / 2, t + 4, mode=Mode.SUBTRACT)
        return bp.part

    repT2 = check_strut_conformance(missing_one_hole(sane), sane)
    assert not repT2.all_passed(), "a bar missing a root hole must FAIL"
    failed_holes = [c.name for c in repT2.checks
                    if c.name.startswith("root bolt hole") and not c.passed]
    assert len(failed_holes) == 1, "exactly the one dropped hole should fail"

    # TAMPER 3 (the important one): a member built at the manufacturing FLOOR
    # when stiffness demanded more -- geometrically fine, but UNDER-STIFF. The
    # FEA-BACKED stiffness conformance check must catch it even though every
    # hole is right -- proving FEA independently catches an under-stiff part,
    # not just the closed form it's meant to check.
    def built_at_floor(spec):
        V = {k: dv.value for k, dv in resolve_strut(spec).values.items()}
        s = V["hole_spacing_mm"]
        hd, margin, reach = V["hole_dia_mm"], V["edge_margin_mm"], V["reach_mm"]
        t_floor = PROCESS_MATERIAL[("FDM", "PLA")]["min_wall_mm"]   # 3.0, too thin here
        width, root_len, length = _compose_geometry(s, V["footprint_mm"], margin, reach)
        xy = [(root_len / 2 + hx * s / 2, hy * s / 2) for hx in (-1, 1) for hy in (-1, 1)]
        with BuildPart() as bp:
            with Locations((length / 2, 0, t_floor / 2)):
                Box(length, width, t_floor)
            with Locations(*[(x, y, t_floor / 2) for x, y in xy]):
                Cylinder(hd / 2, t_floor + 4, mode=Mode.SUBTRACT)
        return bp.part

    repT3 = check_strut_conformance(built_at_floor(sane), sane)
    assert not repT3.all_passed(), "an under-stiff (floor-thickness) member must FAIL"
    by_name = {c.name: c for c in repT3.checks}
    assert not by_name["stiffness (tip deflection within allowance)"].passed, \
        "the FEA-backed STIFFNESS check specifically must be the one that bites"

    # =====================================================================
    # NEW TEETH FROM FEA-GROUNDED SIZING (increment following the
    # reconciliation, 2026-07-26): the two refusal paths only the FEA-
    # anchored search can produce.
    # =====================================================================

    # REFUSE -- FEA-infeasible: the optimistic CLOSED FORM thinks a 4.5mm
    # envelope fits (closed-form-required ~4.30mm < 4.5mm), but the FEA-
    # anchored search's first rescale (driven by the real, much larger
    # requirement -- see the sane case above) exceeds the envelope. FEA
    # catches an infeasibility the closed form missed entirely.
    tight_envelope = {**sane, "requirements": {**sane["requirements"], "envelope_depth_mm": 4.5}}
    r_tight = resolve_strut(tight_envelope)
    assert not r_tight.ok(), "closed-form-feasible-but-FEA-infeasible must still refuse"
    tight_kinds = {k for k, _ in r_tight.unresolved}
    assert "proportion_not_stiff" in tight_kinds
    tight_msg = dict(r_tight.unresolved)["proportion_not_stiff"]
    assert "FEA-anchored search" in tight_msg, tight_msg
    assert "closed form alone thought this fit" in tight_msg, tight_msg

    # REFUSE -- non-convergence caps out, doesn't grind: force max_iters=1 on
    # a case (the sane proportions) that measurably needs several iterations
    # (3-6, see above) -- the search must refuse rather than accept an
    # unresolved/unconverged result. Robust regardless of the run-to-run
    # iteration-count variance: iteration 1's worst-case (~1.6mm) is never
    # remotely close to the ~0.909mm target, by a wide, stable margin.
    capped = _fea_anchor_thickness(
        40.0, b_sane, root_len_sane, 40.0, hole_xy_sane, res.values["hole_dia_mm"].value,
        E_pla, nu_pla, t_closed_form_only, 1.0, ceiling_mm=10.0, max_iters=1)
    assert not capped["ok"], capped
    assert capped["reason"] == "fea_search_exhausted", capped
    assert capped["n_solves"] == 1, capped

    print("strut_family.py self-tests passed:")
    print(f"  - SANE spec: FEA-GROUNDED SIZING accepted {tv.value:.2f}mm -- 'optimized', "
          "bound by a CONVERGED bolt-hole-clamped FEA verdict (see bound_by below), "
          "not a flat knockdown;")
    print(f"    bound_by: {tv.driven_by.bound_by}")
    print(f"  - proof: the 3.0mm floor section analytically deflects ~{floor_delta:.2f}mm "
          "(> 1.0mm limit); the closed form ALONE (no FEA-anchoring) would have shipped "
          f"~{t_closed_form_only:.2f}mm -- FEA-grounded sizing instead demands "
          f"{tv.value:.2f}mm, {tv.value / t_closed_form_only:.2f}x thicker;")
    print("  - SIZER == VALIDATOR by construction: the sizer's own accepted FEA problem "
          "is a cache hit in check_strut_conformance (not a redundant solve), and passes "
          "the validator's TRUE, unmargined 1.0mm limit;")
    print("  - real build + FULL conformance (geometry + FEA-backed stiffness) PASSES, "
          "confirmed a cache hit, and holds at an independent, materially finer mesh too;")
    print("  - DRONE-CLASS spec (300mm reach, 8mm envelope): REFUSED at the closed-form "
          "stage (0 FEA cost); the SAME proportion builds in a deeper envelope;")
    print("  - NEW: FEA-infeasible refusal (closed form thought a 4.5mm envelope fit; "
          "FEA's real requirement didn't) and FEA-non-convergence refusal (capped at "
          "1 iteration on a case that measurably needs several) both fire correctly, "
          "refusing rather than grinding or shipping an unresolved answer;")
    print("  - tampers all caught: wrong-spec part, a missing root hole (only that "
          "hole fails), and -- the key regression -- an under-stiff floor-thickness "
          "member that the FEA-BACKED stiffness conformance check still bites.")
