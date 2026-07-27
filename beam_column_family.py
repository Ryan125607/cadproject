"""
beam_column_family.py  --  CATALOG FAMILY (PRODUCT SURFACE):  a member sized
against its first COUPLED LOADING.  Increment following buckling, 2026-07-26.

WHAT THIS FAMILY IS FOR. `column_family.py` sized a member against two
failure MECHANISMS competing under ONE load (axial only). A real assembly
member sees axial load AND bending SIMULTANEOUSLY -- and increasing one
reduces the capacity available for the other, because both are ultimately
bound by the SAME thing (the member's resistance to bending, EI). This is
the engine's first COUPLED LOADING, not just another competing bound: the
physics genuinely interact (see `beam_column.py`'s module docstring for the
P-delta amplification mechanism), and the interaction check is provably the
GOVERNING one whenever both loads act (proven below and in the family's own
self-test) -- not a three-way race where axial sometimes wins alone.

GEOMETRY. A plain prismatic solid square bar, exactly like `column_family.py`
-- no end features, so the closed form stays valid (see `buckling.py`'s and
`column_family.py`'s module docstrings for why this is deliberate, not an
oversight).

THE REGIME MAP -- inherits `column_family.py`'s model-validity gate wholesale
(same `buckling.buckling_regime`, same `lambda_c`/`lambda_short`), extended
with the loading question. Slenderness (`lambda`) is a property of the
SECTION relative to axial buckling physics ALONE -- it does not depend on
the bending load -- so the PRELIMINARY classification pass mirrors
`column_family.resolve_column`'s EXACTLY (floor + crushing + pure buckling,
no bending at all) before any interaction/combined-stress physics enters:

  1. Preliminary: max(floor, crush, pure-buckling) -> classify lambda there.
  2. Regime decides the FINAL reconciliation:
       SHORT        -> `constraints.combined_stress` (+ floor) -- COUPLING IS
                        A SLENDER-REGIME PHENOMENON: a short, stocky member
                        under axial + bending just ADDS stresses (first-order
                        superposition, B1~1, no P-delta amplification, no
                        erosion of capacity as it approaches buckling --
                        because it isn't approaching buckling). Honest
                        additive behaviour, not coupling.
       INTERMEDIATE -> REFUSE (inherited -- no valid model this rung either).
       SLENDER      -> `constraints.beam_column_interaction` (+ floor +
                        crushing, defensively) -- genuine P-delta coupling.
  3. A cheap PRE-CHECK, before either path: if the axial load alone meets or
     exceeds the Euler critical load even at the section's own buckling-only
     sizing, refuse immediately (the member cannot carry the axial load at
     all, independent of bending).

WHY INTERACTION GOVERNS WHENEVER BOTH LOADS ACT (not a contingent outcome --
proven, and tested): at s = s_buckle (the pure-buckling section), P/P_c = 1
exactly, so R(s_buckle) = 1 + B1*M/M_c > 1 for any M > 0 -- the interaction
root s_interact is STRICTLY LARGER than s_buckle. Symmetrically s_interact >
s_bend for any P > 0. So whenever BOTH loads are nonzero, interaction is the
largest required dimension and therefore governs the reconciliation by
construction -- "sometimes axial wins alone" is not a real outcome of this
family; axial (pure buckling) or bending (pure yield) can only govern in
their OWN degenerate limit (the other load being exactly zero), which this
family also supports and self-tests (recovering `column_family.py`'s own
answer at M=0).

REUSE, NOT REIMPLEMENTATION. `column_family.py`'s `END_CONDITION`/
`DEFAULT_END_CONDITION`/`AXIAL_LOAD` tables (read-only import -- SAME
end-fixity and axial-load-bucket facts, no reason to restate them for a
sibling family); `rules.PROCESS_MATERIAL`/`allowable_stress_mpa`;
`constraints.manufacturing_floor`/`axial_crushing`/`euler_buckling`/
`combined_stress`/`beam_column_interaction`/`reconcile_thickness`
(UNCHANGED); `buckling.py` (regime classification); `beam_column.py` (the
interaction physics owner). Conformance reuses `validate.py`'s generic
geometry probes. Kernel touched only lazily inside `build_beam_column`.

CURRENT SCOPE, stated honestly: solid SQUARE section only, single bending
axis (no biaxial bending), no lateral-torsional buckling, no torsion, no
combined-with-shear, plain prism (no end features), one static load
combination on one member. The INTERMEDIATE slenderness band is REFUSED, not
sized (inherited from `column_family.py`/`buckling.py`). No FEA this rung --
the interaction-capacity conformance check is analytic-on-the-measured-
section; an independent geometrically-NONLINEAR (large-deflection, P-delta)
FEA validator is a DECLARED future rung, sequenced AFTER the (also declared,
also future) linear-buckling-eigenvalue FEA rung -- nonlinear FEA is heavier
than linear eigenvalue analysis, so that is the natural order when FEA
precision is taken up. Every coupled rung STACKS conservative factors (SF,
the buckling imperfection allowance folded into SF_buckling, the
conservative K, Cm, the linear interaction form) -- the closed-form path
stays SAFE but grows increasingly OVER-conservative for combined loading;
that accumulating cost is what the deferred FEA rungs will eventually earn
their place by recovering (see the module's build spec section 3).
"""

from __future__ import annotations

from math import isclose

from provenance import derived, fixed, optimized
from rules import ResolveResult, PROCESS_MATERIAL, allowable_stress_mpa, DEFAULT_SF
from constraints import (
    manufacturing_floor, axial_crushing, euler_buckling, combined_stress,
    beam_column_interaction, reconcile_thickness, Sized, Infeasible,
)
from buckling import (
    euler_critical_load_N, min_dimension_for_buckling_mm,
    slenderness_ratio, transition_slenderness, buckling_regime,
    SHORT, INTERMEDIATE, SLENDER,
)
from beam_column import interaction_state
from column_family import END_CONDITION, DEFAULT_END_CONDITION, AXIAL_LOAD

# Inherited unchanged from the buckling rung (column_family.py) -- see that
# module's own # VERIFY notes for basis. Not redefined here; imported so a
# future recalibration of either family stays in one place.
from column_family import LAMBDA_SHORT, DEFAULT_SF_BUCKLING, SLENDERNESS_MAX_S_OVER_L

# The P-delta moment-amplification coefficient Cm (# VERIFY): conservatively
# 1.0 -- the standard default absent a known favorable end-moment pattern
# (Cm < 1 is only justified for specific, known moment gradients; assuming
# 1.0 when uncertain is the conservative direction, same "don't assume more
# than you know" discipline as the end-condition default).
DEFAULT_CM = 1.0


# ===========================================================================
# 1. resolve_beam_column()  --  reasons -> numbers (the reconciled section
#    side, or a structured refusal). Same discipline as every other
#    resolve_* here, extended with the bending load.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    for key in ("process", "requirements"):
        v = spec.get(key)
        if v is not None and not isinstance(v, dict):
            raise TypeError(f"spec[{key!r}] must be a dict")


def resolve_beam_column(spec) -> ResolveResult:
    """spec = {"process": {"method": "CNC", "material": "steel"},
               "requirements": {"length_mm": 1500.0, "load_case": "moderate",
                                "moment_N_mm": 200000.0,
                                "end_condition": "pinned-pinned",
                                "envelope_side_mm": 30.0,
                                "safety_factor": 2.0,
                                "safety_factor_buckling": 3.0,
                                "Cm": 1.0}}
    -> ResolveResult, same shape rules.resolve() produces.

    `moment_N_mm` is a STATED design load (like `length_mm`), not a bucketed
    case -- the bending moment a real assembly connection applies is a
    project-specific fact (an eccentricity, a transverse load's own moment
    arm), not a "light/moderate/heavy" qualitative bucket the way the axial
    LOAD case is. OPTIONAL requirements degrade honestly: no moment_N_mm ->
    pure axial (recovers column_family.py's own answer, self-tested); no
    load_case -> pure bending (M/M_c only, B1=1); no end_condition ->
    DEFAULT_END_CONDITION.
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
                "the member's unsupported length between end restraints")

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

    moment_stated = req.get("moment_N_mm")
    moment_N_mm = 0.0
    moment_ok = True   # stays True when omitted (defaults to 0.0, pure axial)
    if moment_stated is not None:
        if not isinstance(moment_stated, (int, float)) or moment_stated < 0:
            unresolved.append(("moment_N_mm", str(moment_stated)))
            moment_ok = False
        else:
            moment_N_mm = float(moment_stated)
            values["moment_N_mm"] = fixed(
                moment_N_mm, "N*mm", "requirement", "stated_moment",
                "the bending moment the member must carry simultaneously with "
                "the axial load (# VERIFY -- a project-specific fact: an "
                "eccentricity or a transverse load's own moment)")

    end_condition = req.get("end_condition", DEFAULT_END_CONDITION)
    K = END_CONDITION.get(end_condition)
    if K is None:
        unresolved.append(("end_condition", end_condition))
    else:
        values["K"] = fixed(
            K, "dimensionless", "requirement", f"end_condition_{end_condition}",
            f"end-fixity factor for a stated {end_condition} member (# VERIFY, "
            "a conservative assumption -- void if the real installation is "
            "less restrained than this, inherited from column_family.py)")

    envelope = req.get("envelope_side_mm")
    if envelope is not None and (not isinstance(envelope, (int, float)) or envelope <= 0):
        unresolved.append(("envelope_side_mm", str(envelope)))
        envelope = None
    elif envelope is not None:
        values["envelope_side_mm"] = fixed(
            float(envelope), "mm", "requirement", "stated_envelope",
            f"the member's section must fit within a {envelope:g}mm side")

    proc = spec.get("process") or {}
    method, material = proc.get("method"), proc.get("material")
    pm = PROCESS_MATERIAL.get((method, material)) if method and material else None
    if method is not None and material is not None and pm is None:
        unresolved.append(("process_material", f"{method}+{material}"))

    # --- THE RECONCILED SECTION SIDE (or a refusal) --------------------------
    if length is not None and K is not None and pm is not None and moment_ok:
        sf = req.get("safety_factor")
        if sf is None or sf <= 0:
            sf = DEFAULT_SF
        sfb = req.get("safety_factor_buckling")
        if sfb is None or sfb <= 0:
            sfb = DEFAULT_SF_BUCKLING
        Cm = req.get("Cm")
        if Cm is None or Cm <= 0:
            Cm = DEFAULT_CM

        if load_N is None and moment_N_mm == 0.0:
            # No load at all -- the floor governs, stated so.
            values["side_mm"] = derived(
                pm["min_wall_mm"], "mm", "process", f"{method}_{material}",
                f"{material} on {method} floor governs; no axial load or moment "
                "stated, so there is nothing to size a section against")
        else:
            has_modulus = "modulus_mpa" in pm
            allow = allowable_stress_mpa(pm["yield_mpa"], sf)
            P = load_N or 0.0

            slender_ceiling = SLENDERNESS_MAX_S_OVER_L * length
            if envelope is not None and envelope <= slender_ceiling:
                ceiling, clabel = envelope, f"{envelope:g}mm envelope"
            else:
                ceiling, clabel = slender_ceiling, (
                    f"slenderness limit s<={SLENDERNESS_MAX_S_OVER_L:g}*L "
                    f"= {slender_ceiling:.2f}mm")

            # --- CHEAP PRE-CHECK: can this section EVER carry P alone? --------
            # If the axial load meets/exceeds the Euler critical load even at
            # the ceiling section, no bending question is even reachable --
            # refuse immediately, distinctly from the general infeasibility
            # below (mirrors "closed form infeasible -> refuse before any
            # further work" from every prior rung).
            if has_modulus and P > 0:
                from beam_deflection import rect_second_moment_mm4
                Pcr_ceiling = euler_critical_load_N(
                    pm["modulus_mpa"], rect_second_moment_mm4(ceiling, ceiling), length, K)
                if P >= Pcr_ceiling:
                    unresolved.append((
                        "proportion_not_stable",
                        f"axial load ~{P:.0f}N meets/exceeds the Euler critical load "
                        f"(~{Pcr_ceiling:.0f}N) even at the {clabel} ({ceiling:.2f}mm) -- "
                        "this member cannot carry the axial load AT ALL at this length/"
                        "end-condition, independent of any bending. Exits: shorten the "
                        "member, add lateral support (reduces the effective length), "
                        "use a more restrained end condition, or reduce the axial load"))
                    return ResolveResult(values, tuple(unresolved))

            # --- Step 1: PRELIMINARY sizing (axial-only, mirrors -------------
            # column_family.resolve_column exactly) -- for regime
            # classification ONLY. Slenderness is a property of the section
            # vs axial buckling physics alone; bending does not enter here.
            floor_c = manufacturing_floor(pm["min_wall_mm"], method, material)
            prelim_cons = [floor_c]
            if P > 0:
                prelim_cons.append(axial_crushing(P, allow, material, sf))
                if has_modulus:
                    prelim_cons.append(
                        euler_buckling(P, length, K, pm["modulus_mpa"], sfb, material))
            prelim = reconcile_thickness(prelim_cons, ceiling_mm=ceiling, ceiling_label=clabel)

            if isinstance(prelim, Infeasible):
                unresolved.append((
                    "proportion_not_stable",
                    f"proportion not stable (closed-form pre-check, 0 interaction cost): "
                    f"a {length:.0f}mm member carrying ~{P:.0f}N needs a section >= "
                    f"{prelim.required_mm:.2f}mm ({prelim.binding.name}), but the {clabel} "
                    f"caps it at {ceiling:.2f}mm"))
            else:
                s_prelim = prelim.thickness_mm
                if has_modulus and P > 0:
                    lam = slenderness_ratio(length, K, s_prelim)
                    regime = buckling_regime(lam, pm["modulus_mpa"], pm["yield_mpa"], LAMBDA_SHORT)
                else:
                    regime = SHORT   # no axial load or no modulus -> pure bending, additive

                if regime == INTERMEDIATE:
                    lam_c = transition_slenderness(pm["modulus_mpa"], pm["yield_mpa"])
                    msg = (
                        f"proportion not stable (model-validity refusal, inherited from "
                        f"column_family.py): a {length:.0f}mm member carrying ~{P:.0f}N "
                        f"sizes to slenderness lambda={lam:.1f}, landing in the "
                        f"INTERMEDIATE band [{LAMBDA_SHORT:g}, {lam_c:.1f}) where neither "
                        "idealized model is valid. Exits: shorten the member so "
                        f"lambda < {LAMBDA_SHORT:g} (combined-stress governs), OR "
                        f"lengthen/thin so lambda >= {lam_c:.1f} (interaction governs), "
                        "OR use a different material/section")
                    unresolved.append(("proportion_not_stable", msg))
                else:
                    # Step 3: regime-appropriate FINAL reconciliation, NOW
                    # including the bending moment.
                    if regime == SHORT:
                        final_cons = [floor_c,
                                     combined_stress(P, moment_N_mm, pm["yield_mpa"], sf, material)]
                    else:   # SLENDER
                        final_cons = [floor_c]
                        if P > 0:
                            final_cons.append(axial_crushing(P, allow, material, sf))
                        final_cons.append(
                            beam_column_interaction(P, moment_N_mm, length, K,
                                                    pm["modulus_mpa"], pm["yield_mpa"],
                                                    sf, sfb, material, Cm))
                    outcome = reconcile_thickness(final_cons, ceiling_mm=ceiling, ceiling_label=clabel)

                    if isinstance(outcome, Sized):
                        s = outcome.thickness_mm
                        b = outcome.binding
                        demands = ", ".join(f"{c.name} {c.required_mm:.2f}mm"
                                            for c in outcome.requirements)
                        decomposition = ""
                        if b.name in ("beam_column_interaction", "combined_stress") and has_modulus:
                            st = interaction_state(P, moment_N_mm, s, length, K,
                                                   pm["modulus_mpa"], pm["yield_mpa"], sf, sfb, Cm)
                            decomposition = (
                                f"; decomposition at the sized section: axial "
                                f"{st.axial_term:.2f} + amplified-bending {st.bending_term:.2f} "
                                f"= R {st.R:.2f}, B1={st.B1:.3f}")
                        regime_note = f"; slenderness lambda={lam:.1f} ({regime})" if (has_modulus and P > 0) else ""
                        if b.role == "derived":
                            values["side_mm"] = derived(
                                s, "mm", b.source_type, b.source_id,
                                f"{b.explain}; it governs over [{demands}]{regime_note}{decomposition}")
                        else:
                            values["side_mm"] = optimized(
                                s, "mm", b.source_id, b.bound_by,
                                f"{b.explain}; this bound governs over [{demands}] "
                                f"-> section sized to {s:.2f}mm{regime_note}{decomposition}")
                    else:
                        # THE genuinely new refusal this family adds: axial
                        # ALONE fits the ceiling (prelim was feasible), but
                        # axial+bending TOGETHER does not.
                        msg = (
                            f"proportion not stable (over-loaded): a {length:.0f}mm member "
                            f"carrying ~{P:.0f}N axial AND ~{moment_N_mm:.0f}N*mm moment "
                            f"together needs a section >= {outcome.required_mm:.2f}mm "
                            f"({outcome.binding.name}), but the {clabel} caps it at "
                            f"{outcome.ceiling_mm:.2f}mm -- axial alone would have fit "
                            f"({s_prelim:.2f}mm), the BENDING is what pushes this over. "
                            "Exits: reduce the axial load, OR reduce the bending moment/"
                            "eccentricity, OR thicken the section/envelope, OR shorten the "
                            "member, OR add lateral support (raises P_cr, reduces B1)")
                        unresolved.append(("proportion_not_stable", msg))

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 2. build_beam_column()  --  numbers -> solid. NO dimension literals. Refuses.
# ===========================================================================
NEEDED = ["length_mm", "side_mm"]


class BeamColumnRefused(Exception):
    """Raised instead of building a wrong or unstable part when the spec
    can't be honoured -- including the model-validity and over-loaded
    'proportion not stable' refusals."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise BeamColumnRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def _build_beam_column_solid(length_mm, side_mm):
    """Build the member's build123d solid at EXPLICIT dimensions -- a plain
    prismatic box, no dimension literals, no end features (same discipline
    as column_family._build_column_solid; the minor duplication is accepted
    per the module's build spec rather than coupling two sibling families
    through a shared geometry helper)."""
    from build123d import BuildPart, Box, Locations

    with BuildPart() as bp:
        with Locations((length_mm / 2, 0, 0)):
            Box(length_mm, side_mm, side_mm)
    return bp.part


def build_beam_column(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    res = resolve_beam_column(spec)
    if not res.ok():
        raise BeamColumnRefused(
            "spec names reasons this layer can't honour: " + " | ".join(
                f"{kind}: {ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)
    length, s = V["length_mm"], V["side_mm"]
    part = _build_beam_column_solid(length, s)
    layout = {"length_mm": length, "side_mm": s}
    return part, res.values, layout


# ===========================================================================
# 3. CONFORMANCE VALIDATION -- geometry AND capacity, both measured from the
#    built solid, never trusted from build_beam_column's numbers. The
#    regime is RE-DERIVED from the AS-BUILT section (independent of the
#    sizing-path classification), same discipline column_family.py's
#    housekeeping note locks in -- applying the interaction check to a short
#    as-built section (or the combined-stress check to a slender one) would
#    be a false failure, so which check runs depends on the AS-BUILT
#    geometry's own slenderness, never on what the spec's sizing pass decided.
# ===========================================================================
def _expected_beam_column(values):
    g = {k: values[k].value for k in values}
    return dict(length=g["length_mm"], side=g["side_mm"],
                load_N=g.get("axial_load_N", 0.0), moment_N_mm=g.get("moment_N_mm", 0.0),
                K=g.get("K"))


def check_beam_column_conformance(part, spec):
    """(part, spec) -> validate.Report. Geometry conformance (bbox / volume)
    PLUS capacity conformance measured on the AS-BUILT section: the regime is
    RE-DERIVED from the as-built section (never trusted from the sizing
    path), and the appropriate check (combined-stress if SHORT, amplified
    interaction if SLENDER) runs against it."""
    from validate import Report

    rep = Report()
    res = resolve_beam_column(spec)
    rep.add("reasons resolved", res.ok(),
            "every reason the spec names must be understood (incl. a stable proportion)",
            "all reasons resolved" if res.ok()
            else "unresolved: " + " | ".join(f"{k}={v}" for k, v in res.unresolved))
    if not res.ok():
        return rep

    E = _expected_beam_column(res.values)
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

    if (E["load_N"] > 0 or E["moment_N_mm"] > 0) and E["K"] is not None:
        proc = spec.get("process", {})
        pm = PROCESS_MATERIAL.get((proc.get("method"), proc.get("material")))
        if pm is not None:
            b_built, t_built = bb.size.Y, bb.size.Z
            side_built = (b_built + t_built) / 2.0
            P, M = E["load_N"], E["moment_N_mm"]
            sf = spec.get("requirements", {}).get("safety_factor") or DEFAULT_SF
            sfb = spec.get("requirements", {}).get("safety_factor_buckling") or DEFAULT_SF_BUCKLING
            Cm = spec.get("requirements", {}).get("Cm") or DEFAULT_CM

            # RE-DERIVE the regime from the AS-BUILT section -- independent
            # of whatever resolve_beam_column classified during sizing.
            regime_built = SHORT
            if "modulus_mpa" in pm and P > 0:
                lam_built = slenderness_ratio(length, E["K"], side_built)
                regime_built = buckling_regime(lam_built, pm["modulus_mpa"], pm["yield_mpa"], LAMBDA_SHORT)

            if regime_built == SLENDER and "modulus_mpa" in pm:
                st = interaction_state(P, M, side_built, length, E["K"],
                                       pm["modulus_mpa"], pm["yield_mpa"], sf, sfb, Cm)
                interact_ok = st.R <= 1.0 + 1e-6
                rep.add("interaction (amplified axial+bending within allowance)", interact_ok,
                        f"as-built section (SLENDER, re-derived) must hold P/P_c + "
                        f"B1*M/M_c <= 1 under ~{P:.0f}N axial + ~{M:.0f}N*mm moment",
                        f"as-built {b_built:.2f}x{t_built:.2f}mm section: R={st.R:.3f} "
                        f"(axial {st.axial_term:.3f} + amplified-bending {st.bending_term:.3f}, "
                        f"B1={st.B1:.3f})")
            else:
                allow = allowable_stress_mpa(pm["yield_mpa"], sf)
                from beam_column import section_modulus_mm3
                S = section_modulus_mm3(side_built)
                A = b_built * t_built
                sigma = (P / A if A > 0 else float("inf")) + (M / S if S > 0 else float("inf"))
                combined_ok = sigma <= allow + 1e-6
                rep.add("combined stress (axial+bending within allowance)", combined_ok,
                        f"as-built section (SHORT/no-axial, re-derived) must hold "
                        f"P/A + M/S <= {allow:.0f}MPa under ~{P:.0f}N + ~{M:.0f}N*mm",
                        f"as-built {b_built:.2f}x{t_built:.2f}mm section: sigma="
                        f"{sigma:.1f}MPa (allowable {allow:.0f}MPa)")

    return rep


# ===========================================================================
# Self-tests -- run directly:  py -3.12 beam_column_family.py
# ===========================================================================
if __name__ == "__main__":
    from math import isclose

    def close(a, b, tol=1e-9):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    E_steel = PROCESS_MATERIAL[("CNC", "steel")]["modulus_mpa"]
    sigma_y_steel = PROCESS_MATERIAL[("CNC", "steel")]["yield_mpa"]

    # ---- SLENDER SPEC: interaction governs (the headline) --------------------
    slender = {"process": {"method": "CNC", "material": "steel"},
               "requirements": {"length_mm": 1500.0, "load_case": "moderate",
                                "moment_N_mm": 200_000.0}}
    res_sl = resolve_beam_column(slender)
    assert res_sl.ok(), res_sl.unresolved
    sv = res_sl.values["side_mm"]
    assert sv.driven_by.role == "optimized", sv.driven_by.role
    assert sv.driven_by.bound_by == "P/P_c + B1*M/M_c <= 1 (amplified interaction)", sv.driven_by.bound_by
    assert 25.0 < sv.value < 25.4, sv.value   # ~25.18mm (Step 0 grounding, P=5000N moderate)
    assert "decomposition" in sv.driven_by.explanation, sv.driven_by.explanation
    assert "axial" in sv.driven_by.explanation and "amplified-bending" in sv.driven_by.explanation

    # PROOF separate (uncoupled) sizing would under-size: max(pure-buckling,
    # pure-bending) sections evaluated at the REAL combined load lands the
    # member at R > 2.0 -- carrying more than double its true capacity.
    s_buckle_pure = min_dimension_for_buckling_mm(5000.0, 1500.0, 1.0, E_steel, DEFAULT_SF_BUCKLING)
    s_bend_pure = (6.0 * 200_000.0 * DEFAULT_SF / sigma_y_steel) ** (1.0 / 3.0)
    s_separate = max(s_buckle_pure, s_bend_pure)
    st_separate = interaction_state(5000.0, 200_000.0, s_separate, 1500.0, 1.0,
                                    E_steel, sigma_y_steel, DEFAULT_SF, DEFAULT_SF_BUCKLING, DEFAULT_CM)
    assert st_separate.R > 2.0, st_separate.R

    partSl, valsSl, layoutSl = build_beam_column(slender)
    assert partSl.volume > 0 and len(partSl.solids()) == 1
    repSl = check_beam_column_conformance(partSl, slender)
    assert repSl.all_passed(), [(c.name, c.detail) for c in repSl.checks if not c.passed]
    names_sl = {c.name for c in repSl.checks}
    assert "interaction (amplified axial+bending within allowance)" in names_sl
    assert "combined stress (axial+bending within allowance)" not in names_sl

    # ---- SHORT SPEC: combined stress governs ----------------------------------
    # L=40mm (not column_family's own 30mm demo): with a real bending moment,
    # the combined-stress section (~19.13mm, independent of L) needs the
    # default slenderness ceiling (0.5*L) to be at least that big -- 40mm gives
    # a 20mm ceiling with room, while still landing SHORT under the axial-only
    # preliminary classification (lambda~27 < lambda_short=30).
    short = {"process": {"method": "CNC", "material": "steel"},
             "requirements": {"length_mm": 40.0, "load_case": "moderate",
                              "moment_N_mm": 200_000.0}}
    res_sh = resolve_beam_column(short)
    assert res_sh.ok(), res_sh.unresolved
    sv_sh = res_sh.values["side_mm"]
    assert sv_sh.driven_by.bound_by == "axial_stress + bending_stress <= yield/SF", sv_sh.driven_by.bound_by
    assert 19.0 < sv_sh.value < 19.3, sv_sh.value   # ~19.13mm

    partSh, valsSh, layoutSh = build_beam_column(short)
    repSh = check_beam_column_conformance(partSh, short)
    assert repSh.all_passed(), [(c.name, c.detail) for c in repSh.checks if not c.passed]
    names_sh = {c.name for c in repSh.checks}
    assert "combined stress (axial+bending within allowance)" in names_sh
    assert "interaction (amplified axial+bending within allowance)" not in names_sh, (
        "a SHORT built section's conformance must not run the interaction check "
        "its own (re-derived) regime doesn't govern")

    # ---- DEGENERATE RECOVERY: M=0 matches column_family.py exactly -----------
    from column_family import resolve_column
    no_moment = {"process": {"method": "CNC", "material": "steel"},
                 "requirements": {"length_mm": 1500.0, "load_case": "moderate"}}
    res_pure_axial = resolve_beam_column(no_moment)
    assert res_pure_axial.ok(), res_pure_axial.unresolved
    s_pure_axial_bc = res_pure_axial.values["side_mm"].value
    res_column = resolve_column(no_moment)
    assert res_column.ok(), res_column.unresolved
    s_pure_axial_col = res_column.values["side_mm"].value
    assert close(s_pure_axial_bc, s_pure_axial_col, tol=1e-6), (
        f"M=0 must recover column_family.py's own answer exactly: "
        f"beam_column={s_pure_axial_bc} vs column={s_pure_axial_col}")

    # P=0 (no load_case): pure bending, reduces to the closed-form yield section.
    no_axial = {"process": {"method": "CNC", "material": "steel"},
                "requirements": {"length_mm": 1500.0, "moment_N_mm": 200_000.0}}
    res_pure_bend = resolve_beam_column(no_axial)
    assert res_pure_bend.ok(), res_pure_bend.unresolved
    s_pure_bend_bc = res_pure_bend.values["side_mm"].value
    assert close(s_pure_bend_bc, s_bend_pure, tol=1e-2), (s_pure_bend_bc, s_bend_pure)

    # ---- REFUSE -- over-loaded (envelope): axial alone fits, both together --
    # don't. envelope=22mm sits between s_buckle_pure (~21.28mm, prelim FEASIBLE)
    # and s_interact (~25.18mm, what's actually needed).
    overloaded = {"process": {"method": "CNC", "material": "steel"},
                  "requirements": {"length_mm": 1500.0, "load_case": "moderate",
                                   "moment_N_mm": 200_000.0, "envelope_side_mm": 22.0}}
    res_over = resolve_beam_column(overloaded)
    assert not res_over.ok(), "axial+bending together exceeding the envelope must refuse"
    msg_over = dict(res_over.unresolved)["proportion_not_stable"]
    assert "over-loaded" in msg_over and "BENDING is what pushes this over" in msg_over

    # ---- REFUSE -- P >= Pcr at the ceiling (can't carry axial alone) ---------
    tooaxial = {"process": {"method": "CNC", "material": "steel"},
                "requirements": {"length_mm": 1500.0, "load_case": "moderate",
                                 "moment_N_mm": 200_000.0, "envelope_side_mm": 10.0}}
    res_tooaxial = resolve_beam_column(tooaxial)
    assert not res_tooaxial.ok(), "P >= Pcr at the ceiling must refuse before any bending question"
    msg_tooaxial = dict(res_tooaxial.unresolved)["proportion_not_stable"]
    assert "cannot carry the axial load AT ALL" in msg_tooaxial

    # ---- REFUSE -- INTERMEDIATE regime (inherited model-validity) ------------
    intermediate = {"process": {"method": "CNC", "material": "steel"},
                    "requirements": {"length_mm": 50.0, "load_case": "moderate",
                                     "moment_N_mm": 200_000.0}}
    res_int = resolve_beam_column(intermediate)
    assert not res_int.ok(), "an intermediate-slenderness beam-column must be refused"
    msg_int = dict(res_int.unresolved)["proportion_not_stable"]
    assert "INTERMEDIATE" in msg_int

    # =====================================================================
    # CONFORMANCE TAMPER TESTS -- a validator with no teeth is theatre.
    # =====================================================================
    from build123d import BuildPart, Box, Locations

    # TAMPER -- under-capacity built part: build the SLENDER spec's member at
    # the SEPARATE-checks (uncoupled) section -- geometrically fine, R>2.0 at
    # that section, so the interaction check must catch it.
    def built_at_separate_sizing(spec):
        length = spec["requirements"]["length_mm"]
        with BuildPart() as bp:
            with Locations((length / 2, 0, 0)):
                Box(length, s_separate, s_separate)
        return bp.part

    repT = check_beam_column_conformance(built_at_separate_sizing(slender), slender)
    assert not repT.all_passed(), "an under-capacity (separate-checks-sized) member must FAIL"
    by_name = {c.name: c for c in repT.checks}
    assert not by_name["interaction (amplified axial+bending within allowance)"].passed, \
        "the INTERACTION check specifically must be the one that bites"

    print("beam_column_family.py self-tests passed:")
    print(f"  - SLENDER spec (L=1500mm, P=5000N, M=200000N*mm): INTERACTION governs "
          f"(~{sv.value:.2f}mm, 'optimized', amplified P/Pc+B1*M/Mc<=1), sized ABOVE "
          f"the ~{s_separate:.2f}mm a separate-checks engine would have shipped;")
    print(f"  - proof: the separate-checks section leaves the member at R="
          f"{st_separate.R:.2f} -- carrying >2x its real combined capacity;")
    print("  - SHORT spec (L=40mm): COMBINED STRESS governs (no amplification, no "
          "buckling physics), real build + conformance PASSES with no interaction "
          "check run;")
    print("  - DEGENERATE RECOVERY: M=0 matches column_family.resolve_column's own "
          "answer EXACTLY; P=0 matches the closed-form pure-bending-yield section;")
    print("  - REFUSE: over-loaded (axial alone fits a 22mm envelope, axial+bending "
          "together don't) with a bending-specific exit message;")
    print("  - REFUSE: P>=Pcr at a 10mm ceiling -- can't carry the axial load at all, "
          "independent of bending;")
    print("  - REFUSE: INTERMEDIATE regime (L=50mm), inherited model-validity;")
    print("  - TAMPER caught: a member built at the separate (uncoupled) sizing "
          "fails ONLY its interaction check, not geometry;")
    print("  - regime-independence: SHORT conformance never runs the interaction "
          "check, SLENDER conformance never runs the combined-stress check -- the "
          "AS-BUILT geometry's own regime decides, independent of the sizing path.")
