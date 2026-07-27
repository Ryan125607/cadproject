"""
column_family.py  --  CATALOG FAMILY (PRODUCT SURFACE):  a COMPRESSION member
sized against its first COUPLED failure mode.  Increment following FEA-
grounded sizing, 2026-07-26.

WHAT THIS FAMILY IS FOR. The strut family made stiffness a real, FEA-grounded
sizing dimension. This family adds the next rung: a member that can fail by
TWO CATEGORICALLY DIFFERENT MECHANISMS competing for the SAME free dimension
-- material YIELD (crushing) versus GEOMETRIC INSTABILITY (Euler buckling).
A column can pass a crushing check and still fail by buckling (or vice
versa for a very short column); which one governs FLIPS with the
proportions, exactly the shape `constraints.reconcile_thickness` was already
built to handle (see `constraints.py`'s module docstring: this family is the
first PROOF that seam holds for a genuinely different physical mechanism,
not just a bigger bending/deflection number). The reconciler itself is
UNTOUCHED -- the new machinery this family needs is MODEL-VALIDITY GATING
(see below), not a smarter reconciler.

GEOMETRY. A plain prismatic solid square bar, length L along X, section side
`s` (Y and Z) -- no end features, no bolt holes, no base plate. This is
DELIBERATE (see `buckling.py`'s module docstring and this family's own
honest ceiling): end fixtures are exactly the real-geometry deviation that
would invalidate the closed-form Euler model this rung relies on, so they
are out of scope here and belong to the future FEA-buckling rung.

THE MODEL-VALIDITY GATE (the genuinely new machinery -- the buckling analog
of "quadratic elements are not optional" from the FEA work). Euler's closed
form is only TRUE for slender columns; outside that regime it returns a
number that is wrong in the UNSAFE direction (over-predicts capacity for a
stubby column that really crushes or buckles inelastically at a lower
load). So sizing here is not "reconcile {floor, crushing, buckling} and take
the max" -- it is:

  1. Compute BOTH s_crush and s_buckle (both closed-form, no iteration
     needed -- see buckling.py's module docstring) and a PRELIMINARY sized
     section s_prelim = max(floor, s_crush, s_buckle).
  2. Compute the slenderness lambda AT s_prelim and classify the regime
     (buckling.buckling_regime): SHORT / INTERMEDIATE / SLENDER.
  3. Regime decides what gets built, NOT the raw max:
       SHORT        -> crushing governs; buckling is EXCLUDED from the final
                        reconciliation (re-reconciled over {floor, crushing}
                        only) -- Euler is not applicable here, so it must not
                        silently contribute to the accepted section even if
                        its raw number happened to be larger in step 1.
       INTERMEDIATE -> REFUSE. Neither idealized model is safe here (real
                        capacity is set by unmodeled inelastic buckling,
                        below BOTH the crushing and the elastic-Euler
                        prediction). This is the new refusal teeth -- the
                        engine refusing rather than returning an
                        out-of-validity-range number.
       SLENDER      -> crushing AND buckling both compete via the UNCHANGED
                        reconciler (re-reconciled over {floor, crushing,
                        buckling}) -- Euler is valid here.

END CONDITION (K) -- THE ONE CEILING NAMED UP FRONT (the lesson carried
forward from the strut's boundary-condition mistake). K enters as K^2 (up to
~4x between common cases). This family assumes a STATED, CONSERVATIVE
default (`DEFAULT_END_CONDITION`, pinned-pinned, K=1.0) rather than
discovering the sensitivity the hard way. Sizing here is safe ONLY IF the
real installation is AT LEAST as restrained as assumed -- a less-restrained
real end condition (toward fixed-free) makes this sizing NON-CONSERVATIVE
AND VOID, exactly like the strut's "clamped-root assumption is void if
reality is looser." Resolving real end-fixity realism (actual fixtures,
base plates) is the declared job of the future FEA-buckling rung -- deferred
deliberately, flagged here, not discovered later.

REUSE, NOT REIMPLEMENTATION. `rules.PROCESS_MATERIAL`/`allowable_stress_mpa`
(read-only import, same narrow-reuse discipline every family here follows);
`constraints.manufacturing_floor`/`axial_crushing`/`euler_buckling`/
`reconcile_thickness` (UNCHANGED); `buckling.py` (the buckling physics
owner, itself reusing `beam_deflection.rect_second_moment_mm4` for I).
Conformance reuses `validate.py`'s generic geometry probes. This module owns
only: the family's spec->reasons wiring, the plain-bar geometry, the
model-validity gate, and conformance (including a buckling-capacity check --
see below). Kernel touched only lazily inside `build_column`.

CURRENT SCOPE, stated honestly: solid SQUARE section only (no tubes/
I-sections), single free dimension, plain prism (no end features), AXIAL
load only (no combined axial+bending / beam-column interaction, no
lateral-torsional buckling), one static load case on one member. The
INTERMEDIATE slenderness band is REFUSED, not sized -- inelastic
(Johnson/tangent-modulus) buckling is unmodeled this rung. No FEA this rung
(`fea_deflection.py`/gmsh untouched) -- the buckling-capacity conformance
check below is analytic-on-the-measured-section, becoming FEA-on-mesh (an
independent linear-buckling eigenvalue check, AND the rung that resolves
real end-fixity realism) in the declared next increment, with no interface
change to the sizing seam.
"""

from __future__ import annotations

from math import isclose

from provenance import derived, fixed, optimized
from rules import ResolveResult, PROCESS_MATERIAL, allowable_stress_mpa, DEFAULT_SF
from constraints import (
    manufacturing_floor, axial_crushing, euler_buckling,
    reconcile_thickness, Sized, Infeasible,
)
from buckling import (
    euler_critical_load_N, min_dimension_for_buckling_mm, max_length_for_buckling_mm,
    slenderness_ratio, transition_slenderness, buckling_regime,
    SHORT, INTERMEDIATE, SLENDER,
)

# End-fixity factor K per stated end condition. # VERIFY -- standard textbook
# values (e.g. Euler's own four cases): pinned-pinned is the conventional
# "no special fixity assumed" baseline -- SAFER to default to than assuming
# more restraint than truly exists (assuming fixed-fixed when reality is
# closer to pinned would be the dangerous direction). fixed-free (K=2, a
# flagpole/cantilevered column) is the most conservative common case; a
# caller expecting THAT should say so explicitly via `end_condition`.
END_CONDITION = {
    "pinned-pinned": 1.0,
    "fixed-pinned": 0.7,
    "fixed-fixed": 0.5,
    "fixed-free": 2.0,
}
DEFAULT_END_CONDITION = "pinned-pinned"

# This family's OWN axial-load table (# VERIFY) -- NOT a reuse of
# rules.LOAD, whose bucket magnitudes (40-200N) were sized for a bracket
# motor's overturning load / a strut's tip load and read as absurdly small
# for a compression column (they would never mobilize buckling at any
# reasonable geometry). Same "family owns its own load magnitudes when the
# physics genuinely differs" precedent as bearing_housing_family.RADIAL_LOAD_N.
AXIAL_LOAD = {
    "light": 2000.0,
    "moderate": 5000.0,
    "heavy": 15000.0,
}

# The short/intermediate slenderness boundary (# VERIFY, a rule-of-thumb
# ~20-40 band -- see buckling.py's module docstring for what it means and
# why the INTERMEDIATE band above it is refused, not sized).
LAMBDA_SHORT = 30.0

# The buckling safety factor -- deliberately LARGER than the yield SF
# (rules.DEFAULT_SF = 2.0): buckling is a sudden, imperfection-sensitive
# failure (initial crookedness, load eccentricity, residual stress all
# reduce real capacity below ideal Euler), and this module folds that
# uncertainty into SF_buckling rather than implementing a separate Perry-
# Robertson-style imperfection curve (buckling.py's module docstring's
# "equivalently conservative SF_buckling" option). # VERIFY.
DEFAULT_SF_BUCKLING = 3.0

# The deepest section (as a fraction of length) still considered a slender
# "column" rather than a stubby block, used as the fallback feasibility
# ceiling when no envelope is stated -- mirrors
# strut_family.SLENDERNESS_MAX_T_OVER_L. # VERIFY.
SLENDERNESS_MAX_S_OVER_L = 0.5


# ===========================================================================
# 1. resolve_column()  --  reasons -> numbers (the reconciled section side,
#    or a structured refusal). Same discipline as every other resolve_* here.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    for key in ("process", "requirements"):
        v = spec.get(key)
        if v is not None and not isinstance(v, dict):
            raise TypeError(f"spec[{key!r}] must be a dict")


def resolve_column(spec) -> ResolveResult:
    """spec = {"process": {"method": "CNC", "material": "steel"},
               "requirements": {"length_mm": 400.0, "load_case": "moderate",
                                "end_condition": "pinned-pinned",
                                "envelope_side_mm": 15.0,
                                "safety_factor": 2.0,
                                "safety_factor_buckling": 3.0}}
    -> ResolveResult, same shape rules.resolve() produces.

    OPTIONAL requirements degrade honestly: no length -> no column to size
    (side falls to the floor); no load_case -> no crushing/buckling bound;
    no end_condition -> DEFAULT_END_CONDITION (pinned-pinned, K=1.0); no
    envelope_side_mm -> the slenderness limit is the only feasibility
    ceiling.
    """
    _check_spec_shape(spec)
    values, unresolved = {}, []

    req = spec.get("requirements") or {}
    length = req.get("length_mm")
    if length is not None:
        if not isinstance(length, (int, float)) or length <= 0:
            unresolved.append(("length_mm", str(length)))
            length = None
        else:
            values["length_mm"] = fixed(
                float(length), "mm", "requirement", "stated_length",
                "the column's unsupported length between end restraints")

    load_case = req.get("load_case")
    load_N = None
    if load_case is not None:
        load_val = AXIAL_LOAD.get(load_case)
        if load_val is None:
            unresolved.append(("load_case", load_case))
        else:
            load_N = load_val
            values["axial_load_N"] = derived(
                load_N, "N", "requirement", f"load_{load_case}",
                f"axial compressive design load for a {load_case} duty (# VERIFY)")

    end_condition = req.get("end_condition", DEFAULT_END_CONDITION)
    K = END_CONDITION.get(end_condition)
    if K is None:
        unresolved.append(("end_condition", end_condition))
    else:
        values["K"] = fixed(
            K, "dimensionless", "requirement", f"end_condition_{end_condition}",
            f"end-fixity factor for a stated {end_condition} column (# VERIFY, "
            "a conservative assumption -- void if the real installation is "
            "less restrained than this)")

    envelope = req.get("envelope_side_mm")
    if envelope is not None and (not isinstance(envelope, (int, float)) or envelope <= 0):
        unresolved.append(("envelope_side_mm", str(envelope)))
        envelope = None
    elif envelope is not None:
        values["envelope_side_mm"] = fixed(
            float(envelope), "mm", "requirement", "stated_envelope",
            f"the column's section must fit within a {envelope:g}mm side")

    proc = spec.get("process") or {}
    method, material = proc.get("method"), proc.get("material")
    pm = PROCESS_MATERIAL.get((method, material)) if method and material else None
    if method is not None and material is not None and pm is None:
        unresolved.append(("process_material", f"{method}+{material}"))

    # --- THE RECONCILED SECTION SIDE (or a refusal) --------------------------
    if length is not None and K is not None and pm is not None:
        sf = req.get("safety_factor")
        if sf is None or sf <= 0:
            sf = DEFAULT_SF
        sfb = req.get("safety_factor_buckling")
        if sfb is None or sfb <= 0:
            sfb = DEFAULT_SF_BUCKLING

        if load_N is None:
            # No axial load to size against -- the floor governs, stated so.
            values["side_mm"] = derived(
                pm["min_wall_mm"], "mm", "process", f"{method}_{material}",
                f"{material} on {method} floor governs; no axial load stated, so "
                "there is no compression member to size a section against")
        else:
            has_modulus = "modulus_mpa" in pm
            allow = allowable_stress_mpa(pm["yield_mpa"], sf)

            # Feasibility ceiling: the tighter of the stated envelope and the
            # slenderness limit (a section deeper than this stops being a
            # slender column).
            slender_ceiling = SLENDERNESS_MAX_S_OVER_L * length
            if envelope is not None and envelope <= slender_ceiling:
                ceiling, clabel = envelope, f"{envelope:g}mm envelope"
            else:
                ceiling, clabel = slender_ceiling, (
                    f"slenderness limit s<={SLENDERNESS_MAX_S_OVER_L:g}*L "
                    f"= {slender_ceiling:.2f}mm")

            # Step 1: PRELIMINARY sizing over the full raw constraint set --
            # for classification only (see module docstring's model-validity
            # gate). Whether this is Sized or Infeasible, the closed-form
            # crushing/buckling estimates are OPTIMISTIC (upper bounds on
            # true capacity), so an infeasibility here is real -- refuse now,
            # before any regime classification, mirroring the strut's
            # "closed form infeasible -> refuse, 0 extra cost" precedent.
            floor_c = manufacturing_floor(pm["min_wall_mm"], method, material)
            crush_c = axial_crushing(load_N, allow, material, sf)
            prelim_cons = [floor_c, crush_c]
            if has_modulus:
                prelim_cons.append(
                    euler_buckling(load_N, length, K, pm["modulus_mpa"], sfb, material))
            prelim = reconcile_thickness(prelim_cons, ceiling_mm=ceiling, ceiling_label=clabel)

            if isinstance(prelim, Infeasible):
                exits = {}
                if has_modulus:
                    from beam_deflection import rect_second_moment_mm4
                    L_max = max_length_for_buckling_mm(load_N, ceiling, K, pm["modulus_mpa"], sfb)
                    Pcr_at_ceiling = euler_critical_load_N(
                        pm["modulus_mpa"], rect_second_moment_mm4(ceiling, ceiling), length, K)
                    exits = {
                        "shorten_length_to_mm": round(L_max, 1),
                        "widen_section_to_mm": round(prelim.required_mm, 2),
                        "or_accept_critical_load_N": round(Pcr_at_ceiling, 0),
                    }
                msg = (
                    f"proportion not stable: a {length:.0f}mm column carrying "
                    f"~{load_N:.0f}N needs a section >= {prelim.required_mm:.2f}mm "
                    f"({prelim.binding.name}), but the {clabel} caps it at "
                    f"{ceiling:.2f}mm. Exits: shorten the column to <= "
                    f"{exits.get('shorten_length_to_mm')}mm, OR widen the "
                    f"section/envelope to >= {exits.get('widen_section_to_mm')}mm, "
                    f"OR accept a critical load of ~{exits.get('or_accept_critical_load_N')}N "
                    "at the ceiling")
                unresolved.append(("proportion_not_stable", msg))
            else:
                s_prelim = prelim.thickness_mm
                if has_modulus:
                    lam = slenderness_ratio(length, K, s_prelim)
                    regime = buckling_regime(lam, pm["modulus_mpa"], pm["yield_mpa"], LAMBDA_SHORT)
                else:
                    regime = SHORT   # no modulus -> no buckling model at all; crushing only

                if regime == INTERMEDIATE:
                    lam_c = transition_slenderness(pm["modulus_mpa"], pm["yield_mpa"])
                    msg = (
                        f"proportion not stable (model-validity refusal): a {length:.0f}mm "
                        f"column carrying ~{load_N:.0f}N sizes to a slenderness lambda="
                        f"{lam:.1f}, landing in the INTERMEDIATE band [{LAMBDA_SHORT:g}, "
                        f"{lam_c:.1f}) where neither idealized model is valid -- too "
                        "slender for the crushing (yield) bound to be trusted alone, too "
                        "stocky for elastic Euler buckling to apply; real capacity here is "
                        "set by INELASTIC buckling, unmodeled this rung. Exits: shorten the "
                        f"column so lambda < {LAMBDA_SHORT:g} (crushing governs), OR "
                        f"lengthen/thin the section so lambda >= {lam_c:.1f} (Euler "
                        "governs), OR use a different material/section")
                    unresolved.append(("proportion_not_stable", msg))
                else:
                    # Step 3: regime-appropriate FINAL reconciliation.
                    if regime == SHORT:
                        final_cons = [floor_c, crush_c]   # buckling EXCLUDED -- not applicable
                    else:   # SLENDER
                        final_cons = [floor_c, crush_c,
                                     euler_buckling(load_N, length, K, pm["modulus_mpa"], sfb, material)]
                    outcome = reconcile_thickness(final_cons, ceiling_mm=ceiling, ceiling_label=clabel)

                    if isinstance(outcome, Sized):
                        s = outcome.thickness_mm
                        b = outcome.binding
                        demands = ", ".join(f"{c.name} {c.required_mm:.2f}mm"
                                            for c in outcome.requirements)
                        regime_note = (
                            f"; slenderness lambda={lam:.1f} ({regime}, buckling "
                            f"{'governs' if regime == SLENDER and b.name == 'euler_buckling' else 'not applicable' if regime == SHORT else 'considered'})"
                            if has_modulus else "; no modulus available, buckling not evaluated")
                        if b.role == "derived":
                            values["side_mm"] = derived(
                                s, "mm", b.source_type, b.source_id,
                                f"{b.explain}; it governs over [{demands}]{regime_note}")
                        else:
                            values["side_mm"] = optimized(
                                s, "mm", b.source_id, b.bound_by,
                                f"{b.explain}; this bound governs over [{demands}] "
                                f"-> section sized to {s:.2f}mm{regime_note}")
                    else:
                        # The regime-appropriate reconciliation is a SUBSET of
                        # (or equal to) the preliminary one, so this is not
                        # expected to newly infeasible -- handle it anyway.
                        unresolved.append((
                            "proportion_not_stable",
                            f"post-regime reconciliation infeasible: required "
                            f">= {outcome.required_mm:.2f}mm exceeds the {clabel} "
                            f"at {outcome.ceiling_mm:.2f}mm"))

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 2. build_column()  --  numbers -> solid. NO dimension literals. Refuses.
# ===========================================================================
NEEDED = ["length_mm", "side_mm"]


class ColumnRefused(Exception):
    """Raised instead of building a wrong or unstable part when the spec
    can't be honoured -- including the model-validity 'proportion not
    stable' refusal (both the intermediate-regime and over-slender cases)."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise ColumnRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def _build_column_solid(length_mm, side_mm):
    """Build the column's build123d solid at EXPLICIT dimensions -- a plain
    prismatic box, no dimension literals, no end features (see module
    docstring for why end features are out of scope this rung)."""
    from build123d import BuildPart, Box, Locations

    with BuildPart() as bp:
        with Locations((length_mm / 2, 0, 0)):
            Box(length_mm, side_mm, side_mm)
    return bp.part


def build_column(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    res = resolve_column(spec)
    if not res.ok():
        raise ColumnRefused(
            "spec names reasons this layer can't honour: " + " | ".join(
                f"{kind}: {ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)
    length, s = V["length_mm"], V["side_mm"]
    part = _build_column_solid(length, s)
    layout = {"length_mm": length, "side_mm": s}
    return part, res.values, layout


# ===========================================================================
# 3. CONFORMANCE VALIDATION -- geometry AND capacity, both measured from the
#    built solid, never trusted from build_column's numbers. Same discipline
#    as strut_family.check_strut_conformance, with a BUCKLING-capacity check
#    in place of a stiffness check -- the first family whose defining
#    requirement is a STABILITY bound, not a geometric fit or a deflection.
# ===========================================================================
def _expected_column(values):
    g = {k: values[k].value for k in values}
    return dict(length=g["length_mm"], side=g["side_mm"],
                load_N=g.get("axial_load_N"), K=g.get("K"))


def check_column_conformance(part, spec):
    """(part, spec) -> validate.Report. Geometry conformance (bbox / volume)
    PLUS capacity conformance measured on the AS-BUILT section: crushing
    (always, if a load is stated) and Euler buckling (only if the as-built
    section's OWN slenderness classifies SLENDER -- applying the Euler check
    to a short/stocky as-built section would be a false failure, since a
    short column's true capacity is set by crushing, not by an elastic
    critical load its own physics doesn't govern)."""
    from validate import Report

    rep = Report()
    res = resolve_column(spec)
    rep.add("reasons resolved", res.ok(),
            "every reason the spec names must be understood (incl. a stable proportion)",
            "all reasons resolved" if res.ok()
            else "unresolved: " + " | ".join(f"{k}={v}" for k, v in res.unresolved))
    if not res.ok():
        return rep

    E = _expected_column(res.values)
    length, side = E["length"], E["side"]

    bb = part.bounding_box()
    got = (bb.size.X, bb.size.Y, bb.size.Z)
    want = (length, side, side)
    bbox_ok = all(isclose(a, b, abs_tol=0.05) for a, b in zip(got, want))
    rep.add("bounding box matches reasons", bbox_ok,
            "overall bar size is length x side x side",
            f"got {tuple(round(v,2) for v in got)} vs want {tuple(round(v,2) for v in want)} mm")

    expected_vol = length * side * side
    actual_vol = part.volume
    vol_ok = isclose(expected_vol, actual_vol, rel_tol=2e-3)
    rep.add("no missing material (volume)", vol_ok,
            "the solid bar's volume must equal what the reasons add up to",
            f"expected {expected_vol:.1f} vs actual {actual_vol:.1f} mm^3 "
            f"(diff {abs(expected_vol-actual_vol):.2f})")

    if E["load_N"] is not None and E["K"] is not None:
        proc = spec.get("process", {})
        pm = PROCESS_MATERIAL.get((proc.get("method"), proc.get("material")))
        if pm is not None:
            # Measure the section actually built (not trusted from the
            # builder's own numbers).
            b_built, t_built = bb.size.Y, bb.size.Z
            side_built = (b_built + t_built) / 2.0   # should be equal; average is robust to noise
            A_built = b_built * t_built

            sf = spec.get("requirements", {}).get("safety_factor") or DEFAULT_SF
            allow = allowable_stress_mpa(pm["yield_mpa"], sf)
            sigma = E["load_N"] / A_built if A_built > 0 else float("inf")
            crush_ok = sigma <= allow + 1e-9
            rep.add("crushing (axial stress within allowance)", crush_ok,
                    f"as-built section must hold axial stress <= {allow:.0f}MPa "
                    f"under ~{E['load_N']:.0f}N",
                    f"as-built {b_built:.2f}x{t_built:.2f}mm section: sigma="
                    f"{sigma:.1f}MPa (allowable {allow:.0f}MPa)")

            if "modulus_mpa" in pm:
                from beam_deflection import rect_second_moment_mm4
                lam_built = slenderness_ratio(length, E["K"], side_built)
                regime_built = buckling_regime(lam_built, pm["modulus_mpa"], pm["yield_mpa"], LAMBDA_SHORT)
                if regime_built == SLENDER:
                    sfb = spec.get("requirements", {}).get("safety_factor_buckling") or DEFAULT_SF_BUCKLING
                    I_built = rect_second_moment_mm4(b_built, t_built)
                    Pcr_built = euler_critical_load_N(pm["modulus_mpa"], I_built, length, E["K"])
                    buckle_ok = Pcr_built / sfb >= E["load_N"] - 1e-6
                    rep.add("buckling (Euler critical load within allowance)", buckle_ok,
                            f"as-built section must hold P_cr/SF_buckling >= "
                            f"{E['load_N']:.0f}N (lambda={lam_built:.1f}, SLENDER regime)",
                            f"as-built {b_built:.2f}x{t_built:.2f}mm section: P_cr="
                            f"{Pcr_built:.0f}N, P_cr/SFb={Pcr_built/sfb:.0f}N "
                            f"(need >= {E['load_N']:.0f}N)")

    return rep


# ===========================================================================
# Self-tests -- run directly:  py -3.12 column_family.py
# ===========================================================================
if __name__ == "__main__":
    def close(a, b, tol=1e-9):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    E_steel = PROCESS_MATERIAL[("CNC", "steel")]["modulus_mpa"]
    sigma_y_steel = PROCESS_MATERIAL[("CNC", "steel")]["yield_mpa"]
    assert E_steel == 200_000.0 and sigma_y_steel == 370.0, (E_steel, sigma_y_steel)

    # ---- SLENDER SPEC: buckling governs (the headline) -----------------------
    slender = {"process": {"method": "CNC", "material": "steel"},
               "requirements": {"length_mm": 400.0, "load_case": "moderate"}}
    res_sl = resolve_column(slender)
    assert res_sl.ok(), res_sl.unresolved
    sv = res_sl.values["side_mm"]
    assert sv.driven_by.role == "optimized", sv.driven_by.role
    assert sv.driven_by.bound_by == "axial_load <= P_cr(Euler)/SF_buckling", sv.driven_by.bound_by
    assert 10.9 < sv.value < 11.1, sv.value   # ~10.99mm -> rounds to 11.00mm

    # PROOF crushing-ALONE would have left this column dangerously under
    # capacity: a crushing-sized (~5.20mm) column at this length buckles at
    # only ~15% of the design load.
    from beam_deflection import rect_second_moment_mm4
    s_crush_only = (5000.0 * 2.0 / sigma_y_steel) ** 0.5
    I_crush_only = rect_second_moment_mm4(s_crush_only, s_crush_only)
    Pcr_crush_only = euler_critical_load_N(E_steel, I_crush_only, 400.0, 1.0)
    assert Pcr_crush_only < 5000.0 * 0.2, Pcr_crush_only   # far below the 5000N load
    Pcr_reasoned = euler_critical_load_N(
        E_steel, rect_second_moment_mm4(sv.value, sv.value), 400.0, 1.0)
    assert Pcr_reasoned / DEFAULT_SF_BUCKLING >= 5000.0 - 1e-6, Pcr_reasoned

    # ---- build + FULL conformance (incl. buckling) PASSES ---------------------
    partSl, valsSl, layoutSl = build_column(slender)
    assert partSl.volume > 0 and len(partSl.solids()) == 1
    repSl = check_column_conformance(partSl, slender)
    assert repSl.all_passed(), [(c.name, c.detail) for c in repSl.checks if not c.passed]
    names_sl = {c.name for c in repSl.checks}
    assert "buckling (Euler critical load within allowance)" in names_sl

    # ---- SHORT SPEC: crushing governs, buckling not applicable ---------------
    short = {"process": {"method": "CNC", "material": "steel"},
             "requirements": {"length_mm": 30.0, "load_case": "moderate"}}
    res_sh = resolve_column(short)
    assert res_sh.ok(), res_sh.unresolved
    sv_sh = res_sh.values["side_mm"]
    assert sv_sh.driven_by.bound_by == "axial_stress <= yield/SF", sv_sh.driven_by.bound_by
    assert "not applicable" in sv_sh.driven_by.explanation, sv_sh.driven_by.explanation
    assert 5.1 < sv_sh.value < 5.3, sv_sh.value

    partSh, valsSh, layoutSh = build_column(short)
    repSh = check_column_conformance(partSh, short)
    assert repSh.all_passed(), [(c.name, c.detail) for c in repSh.checks if not c.passed]
    names_sh = {c.name for c in repSh.checks}
    assert "buckling (Euler critical load within allowance)" not in names_sh, (
        "a SHORT column's conformance must not run a buckling check its own "
        "physics doesn't govern")

    # ---- REFUSE -- INTERMEDIATE regime (the new model-validity teeth) --------
    intermediate = {"process": {"method": "CNC", "material": "steel"},
                    "requirements": {"length_mm": 50.0, "load_case": "moderate"}}
    res_int = resolve_column(intermediate)
    assert not res_int.ok(), "an intermediate-slenderness column must be refused, not sized"
    kinds_int = {k for k, _ in res_int.unresolved}
    assert "proportion_not_stable" in kinds_int
    msg_int = dict(res_int.unresolved)["proportion_not_stable"]
    assert "INTERMEDIATE" in msg_int and "lambda" in msg_int
    try:
        build_column(intermediate)
        raise AssertionError("expected ColumnRefused for the intermediate-regime proportion")
    except ColumnRefused as e:
        assert "proportion_not_stable" in str(e)

    # ---- REFUSE -- over-slender (envelope), 0 extra reasoning needed ---------
    tight = {"process": {"method": "CNC", "material": "steel"},
             "requirements": {"length_mm": 2000.0, "load_case": "moderate",
                              "envelope_side_mm": 15.0}}
    res_tight = resolve_column(tight)
    assert not res_tight.ok(), "an over-slender column exceeding its envelope must refuse"
    msg_tight = dict(res_tight.unresolved)["proportion_not_stable"]
    assert "shorten the column" in msg_tight

    # the SAME proportion is buildable with a deep enough envelope.
    ok_env = {**tight, "requirements": {**tight["requirements"], "envelope_side_mm": 30.0}}
    assert resolve_column(ok_env).ok(), "a deep enough envelope makes it feasible"

    # ---- TAMPER -- regime-boundary enforcement: 268mm refuses, 270mm sizes ---
    # (found by direct search: lambda_c ~= 103.295 for this material; 268mm's
    # preliminary sizing lands lambda=103.20 (INTERMEDIATE), 270mm lands
    # lambda=103.58 (SLENDER) -- the boundary is enforced exactly, not smeared.
    below = {"process": {"method": "CNC", "material": "steel"},
             "requirements": {"length_mm": 268.0, "load_case": "moderate"}}
    above = {"process": {"method": "CNC", "material": "steel"},
             "requirements": {"length_mm": 270.0, "load_case": "moderate"}}
    assert not resolve_column(below).ok(), "just below lambda_c must refuse (INTERMEDIATE)"
    res_above = resolve_column(above)
    assert res_above.ok(), "just above lambda_c must size (SLENDER)"
    assert res_above.values["side_mm"].driven_by.bound_by == "axial_load <= P_cr(Euler)/SF_buckling"

    # ---- unknown process is surfaced, never guessed ---------------------------
    badp = resolve_column({"process": {"method": "CNC", "material": "unobtainium"},
                           "requirements": {"length_mm": 400.0, "load_case": "moderate"}})
    assert ("process_material", "CNC+unobtainium") in badp.unresolved

    # =====================================================================
    # CONFORMANCE TAMPER TESTS -- a validator with no teeth is theatre.
    # =====================================================================
    from build123d import BuildPart, Box, Locations

    # TAMPER -- under-capacity built part: a column built at the CRUSHING-only
    # section (too thin for its true buckling demand) at the SLENDER spec's
    # length -- geometrically fine, but UNSTABLE. The buckling-capacity check
    # must catch it even though crushing and the geometry are fine.
    def built_at_crushing_only(spec):
        s = (5000.0 * 2.0 / sigma_y_steel) ** 0.5
        length = spec["requirements"]["length_mm"]
        with BuildPart() as bp:
            with Locations((length / 2, 0, 0)):
                Box(length, s, s)
        return bp.part

    repT = check_column_conformance(built_at_crushing_only(slender), slender)
    assert not repT.all_passed(), "an under-capacity (crushing-only) column must FAIL"
    by_name = {c.name: c for c in repT.checks}
    assert not by_name["buckling (Euler critical load within allowance)"].passed, \
        "the BUCKLING check specifically must be the one that bites"
    assert by_name["crushing (axial stress within allowance)"].passed, \
        "crushing itself is fine at this section -- only buckling should fail"

    print("column_family.py self-tests passed:")
    print(f"  - SLENDER spec (L=400mm): BUCKLING governs (~{sv.value:.2f}mm, 'optimized', "
          "bound by the Euler critical load), sized ABOVE the ~5.20mm a crushing-only "
          "engine would have shipped;")
    print(f"  - proof: the crushing-only section would buckle at ~{Pcr_crush_only:.0f}N "
          "(~15% of the 5000N design load); the reasoned section holds "
          f"P_cr/SFb={Pcr_reasoned/DEFAULT_SF_BUCKLING:.0f}N >= 5000N;")
    print("  - SHORT spec (L=30mm): CRUSHING governs, buckling correctly excluded (not "
          "applicable), real build + conformance PASSES with no buckling check run;")
    print("  - REFUSE: INTERMEDIATE regime (L=50mm) -- the new model-validity teeth -- "
          "neither idealized model is valid there, refused with a real explanation;")
    print("  - REFUSE: over-slender vs a stated envelope, with concrete exits; the "
          "same proportion builds in a deeper envelope;")
    print("  - regime-boundary enforcement: 268mm (just below lambda_c) refuses, "
          "270mm (just above) sizes by Euler -- the validity boundary is exact;")
    print("  - TAMPER caught: an under-capacity (crushing-only-sized) column at the "
          "slender length fails ONLY its buckling check, not crushing or geometry.")
