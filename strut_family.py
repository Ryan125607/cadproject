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

from math import isclose, pi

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
    reconcile_thickness, Sized, Infeasible,
)
from fea_deflection import fea_tip_deflection_mm

# The deepest section (as a fraction of reach) still considered a slender
# "reaching member" rather than a stubby block. If stiffness demands a section
# deeper than this, the requested reaching member cannot be made stiff without
# ceasing to be the thing asked for -- a refusal, not a silent stubby part.
# # VERIFY (a first-order rule of thumb; L/t >~ 4 keeps it a member, and the
# beam model itself is honest to L/t ~ 10).
SLENDERNESS_MAX_T_OVER_L = 0.25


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
            # Build the constraint SET on the free thickness.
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

            if isinstance(outcome, Sized):
                t = outcome.thickness_mm
                b = outcome.binding
                # Trace line naming every competing demand, so the reason shows
                # WHY this one governs (the whole point of reconciliation).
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
                # INFEASIBLE: compute concrete, physically-grounded exits and
                # surface a principled refusal (never a too-floppy part).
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
                    f"proportion not stiff: a {reach:.0f}mm reach carrying "
                    f"~{load_N:.0f}N needs a section >= {outcome.required_mm:.2f}mm "
                    f"to hold tip deflection <= {delta_max:g}mm, but the "
                    f"{outcome.ceiling_label} caps it at {outcome.ceiling_mm:.2f}mm "
                    f"(a {reach:.0f}mm member at {outcome.ceiling_mm:.2f}mm would "
                    f"deflect ~{exits.get('or_accept_deflection_mm', float('nan')):.1f}mm). "
                    f"Exits: shorten reach to <= {exits.get('shorten_reach_to_mm')}mm, "
                    f"OR deepen the section/envelope to >= {exits.get('deepen_section_to_mm')}mm, "
                    f"OR accept tip deflection >= {exits.get('or_accept_deflection_mm')}mm")
                unresolved.append(("proportion_not_stiff", msg))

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


def build_strut(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    from build123d import BuildPart, Box, Cylinder, Locations, Mode

    res = resolve_strut(spec)
    if not res.ok():
        raise StrutRefused(
            "spec names reasons this layer can't honour: " + " | ".join(
                f"{kind}: {ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    s = V["hole_spacing_mm"]
    hd, margin, reach, t = V["hole_dia_mm"], V["edge_margin_mm"], V["reach_mm"], V["thickness_mm"]
    width, root_len, length = _compose_geometry(s, V["footprint_mm"], margin, reach)
    overshoot = t + 4

    hole_xy = [(root_len / 2 + hx * s / 2, hy * s / 2) for hx in (-1, 1) for hy in (-1, 1)]

    with BuildPart() as bp:
        with Locations((length / 2, 0, t / 2)):
            Box(length, width, t)
        with Locations(*[(x, y, t / 2) for x, y in hole_xy]):
            Cylinder(hd / 2, overshoot, mode=Mode.SUBTRACT)

    layout = {"length": length, "width": width, "root_len": root_len,
              "thickness_mm": t, "reach_mm": reach, "hole_xy": hole_xy}
    return bp.part, res.values, layout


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

    # (c) STIFFNESS CONFORMANCE -- the check no other family has, and as of
    # this increment FEA-BACKED. Measure the section actually built (width,
    # thickness from the solid's own bounding box); the AUTHORITATIVE pass/
    # fail is a validated 3D linear-elastic FEA solve on a box idealization of
    # that section (`fea_deflection.fea_tip_deflection_mm`), catching an
    # under-stiff part (e.g. a builder that shipped the manufacturing floor
    # when stiffness demanded more) on a strictly stronger, geometry-aware
    # model than the closed form alone. The closed-form analytic estimate is
    # kept and reported alongside as a cross-check -- expected to agree with
    # FEA within a stated tolerance ONLY because this family's section is a
    # plain prismatic bar (see fea_deflection.py's cross-check caveat: a
    # future non-prismatic section should NOT be expected to preserve this
    # agreement, and FEA -- never the analytic estimate -- stays the pass/fail
    # authority regardless).
    if E["delta_max"] is not None and E["load_N"] is not None:
        proc = spec.get("process", {})
        pm = PROCESS_MATERIAL.get((proc.get("method"), proc.get("material")))
        E_mod = pm.get("modulus_mpa") if pm else None
        nu = pm.get("poisson_ratio") if pm else None
        if E_mod and nu:
            b_built, t_built = bb.size.Y, bb.size.Z   # the section as MADE
            analytic_delta = cantilever_tip_deflection_mm(
                E["load_N"], E["reach"], b_built, t_built, E_mod)
            fea_delta = fea_tip_deflection_mm(
                E["load_N"], E["reach"], b_built, t_built, E_mod, nu, refine=2)
            stiff_ok = fea_delta <= E["delta_max"] + 1e-6
            cross_check_pct = abs(fea_delta - analytic_delta) / analytic_delta
            rep.add("stiffness (tip deflection within allowance)", stiff_ok,
                    f"as-built section must hold tip deflection <= {E['delta_max']:g}mm "
                    f"under ~{E['load_N']:.0f}N at {E['reach']:.0f}mm reach "
                    "(FEA-backed, authoritative)",
                    f"as-built {b_built:.2f}x{t_built:.2f}mm section: FEA deflects "
                    f"~{fea_delta:.3f}mm (limit {E['delta_max']:g}mm); analytic "
                    f"cross-check ~{analytic_delta:.3f}mm ({cross_check_pct:.1%} apart, "
                    "prismatic-bar-only comparison)")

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
    # stiffness binds -> the value is 'optimized', bound by the deflection limit,
    # and thicker than the 3.0mm floor (which is exactly what a strength-only
    # engine would have shipped, and it would have sagged).
    assert tv.driven_by.role == "optimized", tv.driven_by.role
    assert tv.driven_by.bound_by == "tip_deflection <= delta_max", tv.driven_by.bound_by
    assert tv.value > 3.0, tv.value
    assert 4.1 < tv.value < 4.5, tv.value    # ~4.30mm at the NEMA17 root width

    # PROOF the old behaviour would have sagged: a 3.0mm floor section at this
    # reach/load exceeds the 1.0mm allowance, but the reconciled section does not.
    # Width is DERIVED from the reasons (NEMA17: max(footprint 42.3, 31+2*6)=43.0),
    # not hardcoded -- so the proof uses the same section the part is actually built to.
    b_sane = max(res.values["footprint_mm"].value,
                 res.values["hole_spacing_mm"].value + 2 * res.values["edge_margin_mm"].value)
    E_pla = PROCESS_MATERIAL[("FDM", "PLA")]["modulus_mpa"]
    nu_pla = PROCESS_MATERIAL[("FDM", "PLA")]["poisson_ratio"]
    floor_delta = cantilever_tip_deflection_mm(40.0, 40.0, b_sane, 3.0, E_pla)
    built_delta = cantilever_tip_deflection_mm(40.0, 40.0, b_sane, tv.value, E_pla)
    assert floor_delta > 1.0, floor_delta       # the floor part would sag
    assert built_delta <= 1.0 + 1e-6, built_delta  # the reasoned part does not

    # ---- FEA INDEPENDENTLY CONFIRMS BOTH CONCLUSIONS (test-first, before the ----
    # conformance wiring below relies on it): an under-stiff floor section is
    # ALSO caught by FEA (not just the closed form), and the reasoned section
    # ALSO holds up under FEA, agreeing with the analytic estimate within a
    # stated tolerance because this is a plain prismatic bar (fea_deflection.py's
    # cross-check caveat). This is fea_deflection.fea_tip_deflection_mm's very
    # first real-part use in this module.
    fea_floor_delta = fea_tip_deflection_mm(40.0, 40.0, b_sane, 3.0, E_pla, nu_pla, refine=2)
    fea_built_delta = fea_tip_deflection_mm(40.0, 40.0, b_sane, tv.value, E_pla, nu_pla, refine=2)
    assert fea_floor_delta > 1.0, fea_floor_delta          # FEA also says: the floor part sags
    assert fea_built_delta <= 1.0 + 1e-6, fea_built_delta  # FEA also says: the reasoned part holds
    cross_check_pct = abs(fea_built_delta - built_delta) / built_delta
    assert cross_check_pct < 0.20, (
        f"FEA and the closed form should agree within ~20% on this plain prismatic "
        f"bar (measured ~12% during development) -- got {cross_check_pct:.1%}: "
        f"analytic={built_delta:.4f}mm, FEA={fea_built_delta:.4f}mm")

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
    # refusal is about proportion-vs-limit, not a hard 'no').
    ok_env = {**drone, "requirements": {**drone["requirements"], "envelope_depth_mm": 45.0}}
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

    print("strut_family.py self-tests passed:")
    print("  - SANE spec: STIFFNESS governs (~{:.2f}mm, 'optimized', bound by the "
          "deflection limit), sized ABOVE the 3.0mm floor a strength-only engine "
          "would have shipped;".format(tv.value))
    print("  - proof: the 3.0mm floor section would deflect ~{:.2f}mm (> 1.0mm "
          "limit); the reasoned {:.2f}mm section deflects ~{:.2f}mm (within limit);"
          .format(floor_delta, tv.value, built_delta))
    print("  - FEA independently confirms both: floor ~{:.2f}mm (fails), reasoned "
          "~{:.2f}mm (holds) -- {:.1%} from the analytic estimate on this prismatic bar;"
          .format(fea_floor_delta, fea_built_delta, cross_check_pct))
    print("  - real build + FULL conformance (geometry + FEA-backed stiffness) PASSES;")
    print("  - DRONE-CLASS spec (300mm reach, 8mm envelope): REFUSED with computed "
          "deflection and concrete exits; the SAME proportion builds in a deeper "
          "envelope;")
    print("  - tampers all caught: wrong-spec part, a missing root hole (only that "
          "hole fails), and -- the key one -- an under-stiff floor-thickness member "
          "that the FEA-BACKED stiffness conformance check bites even though its "
          "holes are perfect.")
