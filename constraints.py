"""
constraints.py  --  THE CONSTRAINT RECONCILER  (spike A, 2026-07-26).

The architectural step past "derive from reasons." Kernel-free, stdlib only.

WHAT WAS THERE BEFORE. rules.resolve() and every *_family.resolve_*() size a
free dimension by solving exactly ONE closed-form inequality and max-ing it
against the manufacturing floor -- e.g. bearing_housing sizes the wall as
max(floor, hoop_bound), and the bracket sizes the wall as max(floor,
yield_bound). The provenance `optimized(..., bound_by="hoop_stress <= yield/SF")`
names its binding limit with a HAND-WRITTEN string, because in a single-
inequality world the author already knows which limit binds.

WHAT THIS ADDS. As soon as a part must satisfy MORE THAN ONE physical bound on
the same free dimension at once -- here a section thickness bounded from below
by (a) the manufacturing floor, (b) a bending-STRENGTH limit, and (c) a
deflection-STIFFNESS limit -- the binding one is NOT known a priori. Deflection
scales with reach^3 and strength with reach^1, so which one governs flips with
the proportions. This module:

  1. represents each bound as a first-class ThicknessConstraint (a declarative
     record, not an if/branch buried in resolve);
  2. reconciles them -- picks the governing (largest-required) bound and reports
     WHICH ONE it was, so the provenance `bound_by` becomes a COMPUTED fact
     rather than an authored guess;
  3. detects INFEASIBILITY -- when the governing bound exceeds a stated ceiling
     (an envelope depth, or a slenderness limit), it returns a structured
     Infeasible with the numbers and concrete exits, which the family turns into
     a principled refusal instead of a silently-too-floppy or absurd part.

This is deliberately NOT a general geometric constraint solver (that is Zoo /
Embodied-CAD territory and a different problem). It is a 1-D engineering-bound
reconciler over one free design variable -- the smallest honest thing that
turns "derive" into "reconcile a constraint SET, or refuse." The section-sizing
physics themselves stay owned elsewhere (rules.py owns the strength bound;
beam_deflection.py owns the stiffness bound; buckling.py owns the buckling
bound, added the same way in the column-family increment, 2026-07-26); this
module owns only the reconciliation and the infeasibility logic, and restates
none of that physics.

The seam for later: reconcile_thickness takes the constraints as data, so a
future coupled case that no longer has a closed form can supply constraints
whose required_mm is computed by a numeric optimizer (or by FEA) without
changing this interface. The spike stays closed-form; the seam is real. The
column family (2026-07-26) is the first PROOF of that seam beyond the strut:
`axial_crushing` and `euler_buckling` feed the SAME, still-unedited
reconcile_thickness -- the reconciler does not know or care that "buckling"
is a fundamentally different physical mechanism (geometric instability, not
material yield) than the strength/stiffness bounds it already reconciled; it
only ever compares `required_mm` numbers and reports the largest. The
beam-column family (2026-07-26) pushes the seam one step further still:
`combined_stress` and `beam_column_interaction` feed the SAME reconciler for
a COUPLED LOADING (axial + bending acting together, not two mechanisms
racing under one load) -- again zero changes here, because the reconciler
was never doing physics in the first place, only comparing numbers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Union


# ===========================================================================
# 1. A single lower bound on the free dimension, carrying its own provenance.
# ===========================================================================
@dataclass(frozen=True)
class ThicknessConstraint:
    """One reason the section must be at least `required_mm` thick.

    Carries the provenance it WOULD stamp on the dimension if it turns out to be
    the binding constraint -- so the reconciler can hand the winning constraint
    straight to a provenance constructor with no re-derivation:

      role        -- 'derived' (a floor/lookup that happens to govern) or
                     'optimized' (an objective pushed the section until this
                     physical limit stopped it).
      source_type -- provenance SOURCE_TYPES value ('process' | 'objective' |
                     'requirement' | 'interface').
      source_id   -- e.g. 'FDM_PLA', 'minimize_mass'.
      bound_by    -- the limit expression, e.g. 'tip_deflection <= delta_max';
                     REQUIRED when role == 'optimized' (mirrors provenance.py's
                     own invariant: an optimization must name what bounded it).
      explain     -- human 'because ...' used if this constraint binds.
    """
    name: str
    required_mm: float
    role: str
    source_type: str
    source_id: str
    explain: str
    bound_by: Optional[str] = None

    def __post_init__(self):
        if self.role not in ("derived", "optimized"):
            raise ValueError(f"role must be derived|optimized, got {self.role!r}")
        if self.role == "optimized" and not self.bound_by:
            raise ValueError("an 'optimized' constraint must name what bounds it (bound_by)")
        if self.required_mm != self.required_mm:  # NaN guard
            raise ValueError(f"{self.name}: required_mm is NaN")


# --- Constructors: build the constraints from the owned physics. These call ---
# the section-sizing math but do not re-implement it -- rules.py owns strength,
# beam_deflection.py owns stiffness.

def manufacturing_floor(min_wall_mm: float, method: str, material: str) -> ThicknessConstraint:
    """The process/material minimum wall -- always present, a 'derived' lookup."""
    return ThicknessConstraint(
        name="manufacturing_floor",
        required_mm=min_wall_mm,
        role="derived", source_type="process", source_id=f"{method}_{material}",
        explain=(f"{material} on {method} cannot be made thinner than "
                 f"{min_wall_mm:g}mm (manufacturing floor)"))


def bending_strength(load_N: float, reach_mm: float, width_mm: float,
                     allowable_mpa: float, material: str, sf: float) -> ThicknessConstraint:
    """Thinnest section that keeps bending stress under yield/SF.

    Uses rules.min_thickness_for_stress_mm (the STRENGTH owner) -- imported
    lazily so this module stays trivially importable and the ownership is
    unmistakable.
    """
    from rules import min_thickness_for_stress_mm
    t = min_thickness_for_stress_mm(load_N, reach_mm, width_mm, allowable_mpa)
    return ThicknessConstraint(
        name="bending_strength",
        required_mm=t,
        role="optimized", source_type="objective", source_id="minimize_mass",
        bound_by="bending_stress <= yield/SF",
        explain=(f"thinnest section keeping first-order bending stress under "
                 f"yield/SF ({material}, ~{load_N:.0f}N at {reach_mm:.0f}mm reach, "
                 f"SF {sf:g}, allowable {allowable_mpa:.0f}MPa)"))


def tip_stiffness(load_N: float, reach_mm: float, width_mm: float,
                  modulus_mpa: float, delta_max_mm: float,
                  material: str) -> ThicknessConstraint:
    """Thinnest section that keeps tip deflection under delta_max.

    Uses beam_deflection.min_thickness_for_deflection_mm (the STIFFNESS owner).
    This is the constraint the pre-spike engine could not express at all.
    """
    from beam_deflection import min_thickness_for_deflection_mm
    t = min_thickness_for_deflection_mm(load_N, reach_mm, width_mm, modulus_mpa, delta_max_mm)
    return ThicknessConstraint(
        name="tip_stiffness",
        required_mm=t,
        role="optimized", source_type="objective", source_id="minimize_mass",
        bound_by="tip_deflection <= delta_max",
        explain=(f"thinnest section keeping first-order tip deflection under "
                 f"{delta_max_mm:g}mm ({material}, ~{load_N:.0f}N at "
                 f"{reach_mm:.0f}mm reach)"))


def axial_crushing(load_N: float, allowable_mpa: float, material: str,
                   sf: float) -> ThicknessConstraint:
    """Thinnest SOLID SQUARE section side that keeps axial (compressive)
    stress under yield/SF -- the CRUSHING bound (increment following FEA-
    grounded sizing, 2026-07-26, the first coupled-failure-mode increment).

    sigma = P/A = P/s^2 <= allowable  =>  s >= sqrt(P/allowable).

    Uses rules.allowable_stress_mpa (the STRENGTH owner, same yield/SF
    arithmetic bending_strength already uses) -- called by the caller to
    produce `allowable_mpa`, not re-derived here.
    """
    if allowable_mpa <= 0:
        s = float("inf")
    else:
        s = (load_N / allowable_mpa) ** 0.5
    return ThicknessConstraint(
        name="axial_crushing",
        required_mm=s,
        role="optimized", source_type="objective", source_id="minimize_mass",
        bound_by="axial_stress <= yield/SF",
        explain=(f"thinnest solid square section keeping axial (compressive) "
                 f"stress under yield/SF ({material}, ~{load_N:.0f}N, SF {sf:g}, "
                 f"allowable {allowable_mpa:.0f}MPa)"))


def euler_buckling(load_N: float, length_mm: float, K: float, modulus_mpa: float,
                   sf_buckling: float, material: str) -> ThicknessConstraint:
    """Thinnest SOLID SQUARE section side whose Euler critical load, divided
    by sf_buckling, still carries load_N -- the BUCKLING bound (increment
    following FEA-grounded sizing, 2026-07-26).

    Uses buckling.min_dimension_for_buckling_mm (the BUCKLING owner). ONLY
    VALID where the caller has already confirmed the section lands in the
    SLENDER regime (buckling.buckling_regime) -- this constructor does not
    check that itself (it has no way to, since the regime depends on the
    section this very constraint helps size); the family is responsible for
    the model-validity gate, exactly as documented in buckling.py.
    """
    from buckling import min_dimension_for_buckling_mm
    s = min_dimension_for_buckling_mm(load_N, length_mm, K, modulus_mpa, sf_buckling)
    return ThicknessConstraint(
        name="euler_buckling",
        required_mm=s,
        role="optimized", source_type="objective", source_id="minimize_mass",
        bound_by="axial_load <= P_cr(Euler)/SF_buckling",
        explain=(f"thinnest solid square section keeping the axial load under "
                 f"the Euler critical load / SF_buckling ({material}, "
                 f"~{load_N:.0f}N at {length_mm:.0f}mm length, K={K:g}, "
                 f"SF_buckling {sf_buckling:g})"))


def combined_stress(load_N: float, moment_N_mm: float, yield_mpa: float, sf: float,
                    material: str) -> ThicknessConstraint:
    """Thinnest SOLID SQUARE section side keeping FIRST-ORDER combined
    (additive) axial + bending stress under yield/SF -- the SHORT-regime
    beam-column bound (increment following buckling, 2026-07-26). NO
    amplification, NO buckling physics (see beam_column.py's module
    docstring: coupling is a slender-regime phenomenon; a short, stocky
    member under both loads just adds stresses).

    Uses beam_column.min_dimension_for_combined_stress_mm (the BEAM-COLUMN
    owner). ONLY VALID where the caller has already confirmed the section
    lands in the SHORT regime (buckling.buckling_regime) -- same
    model-validity discipline as `euler_buckling` above.
    """
    from beam_column import min_dimension_for_combined_stress_mm
    s = min_dimension_for_combined_stress_mm(load_N, moment_N_mm, yield_mpa, sf)
    return ThicknessConstraint(
        name="combined_stress",
        required_mm=s,
        role="optimized", source_type="objective", source_id="minimize_mass",
        bound_by="axial_stress + bending_stress <= yield/SF",
        explain=(f"thinnest solid square section keeping first-order combined "
                 f"(additive) axial+bending stress under yield/SF ({material}, "
                 f"~{load_N:.0f}N axial, ~{moment_N_mm:.0f}N*mm moment, SF {sf:g})"))


def beam_column_interaction(load_N: float, moment_N_mm: float, length_mm: float,
                            K: float, modulus_mpa: float, yield_mpa: float,
                            sf: float, sf_buckling: float, material: str,
                            Cm: float = 1.0) -> ThicknessConstraint:
    """Thinnest SOLID SQUARE section side satisfying the AMPLIFIED
    axial+bending interaction check -- the SLENDER-regime beam-column bound,
    the engine's first COUPLED-LOADING constraint (increment following
    buckling, 2026-07-26).

        P/P_c + B1*M/M_c <= 1.0   (B1 = Cm/(1-P/P_cr), the P-delta amplification)

    Uses beam_column.min_dimension_for_interaction_mm (the BEAM-COLUMN
    owner, itself composing buckling.py for P_cr and
    beam_deflection.rect_second_moment_mm4 for the section properties -- no
    re-derivation here or there). ONLY VALID where the caller has already
    confirmed the section lands in the SLENDER regime -- same model-validity
    discipline as `euler_buckling`.
    """
    from beam_column import min_dimension_for_interaction_mm
    s = min_dimension_for_interaction_mm(
        load_N, moment_N_mm, length_mm, K, modulus_mpa, yield_mpa, sf, sf_buckling, Cm)
    return ThicknessConstraint(
        name="beam_column_interaction",
        required_mm=s,
        role="optimized", source_type="objective", source_id="minimize_mass",
        bound_by="P/P_c + B1*M/M_c <= 1 (amplified interaction)",
        explain=(f"thinnest solid square section satisfying the amplified axial+"
                 f"bending interaction ({material}, ~{load_N:.0f}N axial, "
                 f"~{moment_N_mm:.0f}N*mm moment at {length_mm:.0f}mm length, K={K:g}, "
                 f"SF {sf:g}, SF_buckling {sf_buckling:g}, Cm {Cm:g})"))


# ===========================================================================
# 2. The reconciliation outcomes.
# ===========================================================================
@dataclass(frozen=True)
class Sized:
    """A feasible section: the governing thickness + which constraint set it +
    every constraint's demand (for the trace)."""
    thickness_mm: float
    binding: ThicknessConstraint
    requirements: tuple  # all ThicknessConstraints considered, sorted desc by demand


@dataclass(frozen=True)
class Infeasible:
    """No section satisfies every constraint within the stated ceiling. Carries
    the numbers and concrete exits so the family can refuse with reasons instead
    of building a too-floppy or self-contradicting part."""
    binding: ThicknessConstraint   # the constraint that couldn't be met within the ceiling
    required_mm: float             # what it demanded
    ceiling_mm: float              # the ceiling it exceeded
    ceiling_label: str
    exits: dict                    # concrete, physically-grounded ways out
    explain: str
    requirements: tuple = field(default=())


Reconciled = Union[Sized, Infeasible]


def _round_up_2(x: float) -> float:
    """Round a required thickness UP to 0.01mm. A stiffness/strength bound is a
    hard 'must not exceed' ceiling on stress/deflection, so we never round the
    section DOWN below what the physics demands (that would let the built part
    violate its own limit by a hair). Deliberately stricter than the round-to-
    nearest used elsewhere for wall thickness -- noted so it is a decision, not
    an inconsistency."""
    from math import ceil
    return ceil(x * 100.0 - 1e-9) / 100.0


def reconcile_thickness(constraints, ceiling_mm: Optional[float] = None,
                        ceiling_label: str = "envelope") -> Reconciled:
    """Reconcile a set of lower-bound ThicknessConstraints on one free section
    dimension.

    Returns Sized(thickness, binding, requirements) with the governing (largest-
    required) bound rounded up to a buildable 0.01mm, OR Infeasible(...) when the
    governing bound exceeds `ceiling_mm` -- with concrete exits the CALLER fills
    in (this module reports the governing constraint and the numbers; the family,
    which knows the geometry, computes the "shorten to L_max" / "relax delta"
    exits and passes them through here).
    """
    if not constraints:
        raise ValueError("reconcile_thickness needs at least one constraint")

    ordered = tuple(sorted(constraints, key=lambda c: c.required_mm, reverse=True))
    binder = ordered[0]

    if ceiling_mm is not None and binder.required_mm > ceiling_mm + 1e-9:
        return Infeasible(
            binding=binder,
            required_mm=binder.required_mm,
            ceiling_mm=ceiling_mm,
            ceiling_label=ceiling_label,
            exits={},  # the family fills concrete exits (it owns the geometry)
            explain=(f"{binder.name} demands a section >= {binder.required_mm:.2f}mm "
                     f"to satisfy '{binder.bound_by or binder.explain}', but the "
                     f"{ceiling_label} caps the section at {ceiling_mm:.2f}mm -- "
                     f"this proportion cannot be made stiff enough within its limits"),
            requirements=ordered)

    return Sized(thickness_mm=_round_up_2(binder.required_mm),
                 binding=binder, requirements=ordered)


# ===========================================================================
# Self-tests -- run directly:  py -3.12 constraints.py
# These prove the reconciler does the thing the single-inequality engine could
# not: it picks the RIGHT binding constraint across a set, reports it as a
# computed fact, and refuses (with the governing constraint named) when no
# section fits the ceiling.
# ===========================================================================
if __name__ == "__main__":
    from math import isclose

    # Shared context for a PLA member mounting a NEMA17-width root.
    E_pla, yld_pla = 3000.0, 50.0
    b = 54.3            # NEMA17 footprint-driven width
    sf = 2.0
    allow = yld_pla / sf  # 25 MPa

    def make(load_N, reach_mm, delta_max, floor=3.0):
        return [
            manufacturing_floor(floor, "FDM", "PLA"),
            bending_strength(load_N, reach_mm, b, allow, "PLA", sf),
            tip_stiffness(load_N, reach_mm, b, E_pla, delta_max, "PLA"),
        ]

    # --- CASE 1: the FLOOR binds (light load, short reach, generous delta) ----
    r1 = reconcile_thickness(make(20.0, 20.0, 2.0))
    assert isinstance(r1, Sized)
    assert r1.binding.name == "manufacturing_floor", r1.binding.name
    assert r1.binding.role == "derived"
    assert isclose(r1.thickness_mm, 3.0, abs_tol=1e-9)

    # --- CASE 2: STIFFNESS binds OVER strength AND the floor ------------------
    # 40N at 40mm reach, delta<=0.5mm: this is the headline case. The pre-spike
    # engine (floor vs strength only) would have shipped this at the 3.0mm floor
    # and it would have sagged; stiffness demands ~5.0mm and wins.
    r2 = reconcile_thickness(make(40.0, 40.0, 0.5))
    assert isinstance(r2, Sized)
    assert r2.binding.name == "tip_stiffness", f"expected stiffness to bind, got {r2.binding.name}"
    assert r2.binding.role == "optimized"
    assert r2.binding.bound_by == "tip_deflection <= delta_max"
    # stiffness demand strictly exceeds both the floor and the strength demand:
    demands = {c.name: c.required_mm for c in r2.requirements}
    assert demands["tip_stiffness"] > demands["manufacturing_floor"]
    assert demands["tip_stiffness"] > demands["bending_strength"], demands
    assert 4.8 < r2.thickness_mm < 5.2, r2.thickness_mm   # ~5.0mm

    # --- CASE 3: STRENGTH binds over stiffness (short reach, heavy load, loose
    # deflection allowance) -- proving the binder genuinely flips vs CASE 2.
    # A generous 3mm deflection allowance keeps stiffness slack, while 400N at a
    # 15mm reach pushes the bending-stress bound above both stiffness and floor.
    r3 = reconcile_thickness(make(400.0, 15.0, 3.0))
    assert isinstance(r3, Sized)
    assert r3.binding.name == "bending_strength", f"expected strength, got {r3.binding.name}"
    d3 = {c.name: c.required_mm for c in r3.requirements}
    assert d3["bending_strength"] > d3["tip_stiffness"], d3

    # --- CASE 4: INFEASIBLE within an envelope (the drone-class proportion) ---
    # 40N at 300mm reach, delta<=0.5mm, in an 8mm-deep envelope: stiffness
    # demands ~37mm, far past the envelope -> a structured refusal naming
    # stiffness as the constraint that could not be met.
    cons = make(40.0, 300.0, 0.5)
    r4 = reconcile_thickness(cons, ceiling_mm=8.0, ceiling_label="8mm envelope")
    assert isinstance(r4, Infeasible)
    assert r4.binding.name == "tip_stiffness"
    assert r4.required_mm > 8.0
    assert r4.ceiling_mm == 8.0
    assert "stiff" in r4.explain

    # --- CASE 5: the SAME proportion is FEASIBLE with a deeper envelope -------
    # (the refusal is about the proportion vs the ceiling, not a hard 'no')
    r5 = reconcile_thickness(cons, ceiling_mm=40.0, ceiling_label="40mm envelope")
    assert isinstance(r5, Sized)
    assert r5.binding.name == "tip_stiffness"

    # --- round-up-not-down: the built section never violates its own limit ---
    assert _round_up_2(5.001) == 5.01 and _round_up_2(5.0) == 5.0

    # --- an 'optimized' constraint with no bound_by is rejected at build time -
    try:
        ThicknessConstraint("bad", 5.0, "optimized", "objective", "minimize_mass", "x")
        raise AssertionError("expected a bound_by requirement for an optimized constraint")
    except ValueError:
        pass

    # =====================================================================
    # CASE 6/7 -- the COLUMN family's constraint constructors (increment
    # following FEA-grounded sizing, 2026-07-26): axial_crushing and
    # euler_buckling, fed to the SAME, still-unedited reconcile_thickness.
    # Proves the reconciler's seam holds for a genuinely different physical
    # MECHANISM (geometric instability, not bending/deflection) with zero
    # changes to reconcile_thickness itself.
    # =====================================================================
    E_steel, sigma_y_steel = 200_000.0, 370.0
    sf_steel, sfb_steel = 2.0, 3.0
    allow_steel = sigma_y_steel / sf_steel
    P_col = 5000.0

    # CASE 6: BUCKLING binds (a slender column, L=400mm) -- crushing alone
    # (~5.20mm) would leave this column able to carry only ~751N before
    # elastic buckling, far under the 5000N design load (verified in
    # buckling.py's own reconnaissance) -- buckling must win here.
    cons6 = [
        manufacturing_floor(1.0, "CNC", "steel"),
        axial_crushing(P_col, allow_steel, "steel", sf_steel),
        euler_buckling(P_col, 400.0, 1.0, E_steel, sfb_steel, "steel"),
    ]
    r6 = reconcile_thickness(cons6)
    assert isinstance(r6, Sized)
    assert r6.binding.name == "euler_buckling", f"expected buckling to bind, got {r6.binding.name}"
    assert r6.binding.bound_by == "axial_load <= P_cr(Euler)/SF_buckling"
    d6 = {c.name: c.required_mm for c in r6.requirements}
    assert d6["euler_buckling"] > d6["axial_crushing"] > d6["manufacturing_floor"], d6

    # CASE 7: CRUSHING binds (a short column, L=30mm) -- the binder genuinely
    # flips, proving this is a real reconciliation, not buckling always winning.
    cons7 = [
        manufacturing_floor(1.0, "CNC", "steel"),
        axial_crushing(P_col, allow_steel, "steel", sf_steel),
        euler_buckling(P_col, 30.0, 1.0, E_steel, sfb_steel, "steel"),
    ]
    r7 = reconcile_thickness(cons7)
    assert isinstance(r7, Sized)
    assert r7.binding.name == "axial_crushing", f"expected crushing to bind, got {r7.binding.name}"
    assert r7.binding.bound_by == "axial_stress <= yield/SF"

    # =====================================================================
    # CASE 8/9 -- the BEAM-COLUMN family's constructors (increment following
    # buckling, 2026-07-26): combined_stress and beam_column_interaction, fed
    # to the SAME reconciler. Proves the seam holds for a COUPLED LOADING
    # (axial + bending together), not just competing failure mechanisms.
    # =====================================================================
    P_bc, M_bc, L_bc = 3000.0, 200_000.0, 1500.0

    # CASE 8: INTERACTION binds (slender, L=1500mm) -- the Step-0 worked case.
    cons8 = [
        manufacturing_floor(1.0, "CNC", "steel"),
        beam_column_interaction(P_bc, M_bc, L_bc, 1.0, E_steel, sigma_y_steel,
                                sf_steel, sfb_steel, "steel"),
    ]
    r8 = reconcile_thickness(cons8)
    assert isinstance(r8, Sized)
    assert r8.binding.name == "beam_column_interaction"
    assert r8.binding.bound_by == "P/P_c + B1*M/M_c <= 1 (amplified interaction)"
    assert 23.3 < r8.thickness_mm < 23.5, r8.thickness_mm   # matches beam_column.py's ~23.38mm

    # CASE 9: COMBINED STRESS binds (short, same P/M -- no length dependence at
    # all) -- proving the binder genuinely reflects a DIFFERENT constructor,
    # not the same interaction math with different numbers.
    cons9 = [
        manufacturing_floor(1.0, "CNC", "steel"),
        combined_stress(P_bc, M_bc, sigma_y_steel, sf_steel, "steel"),
    ]
    r9 = reconcile_thickness(cons9)
    assert isinstance(r9, Sized)
    assert r9.binding.name == "combined_stress"
    assert r9.binding.bound_by == "axial_stress + bending_stress <= yield/SF"
    assert 18.8 < r9.thickness_mm < 19.0, r9.thickness_mm   # matches beam_column.py's ~18.94mm

    print("constraints.py self-tests passed: the reconciler picks the correct "
          "binding constraint across a SET (floor / strength / stiffness) and the "
          "binder genuinely flips with the proportions; the headline case has "
          "STIFFNESS governing over strength and the floor (~5.0mm, where the old "
          "single-inequality engine would have shipped 3.0mm and sagged); an "
          "over-long proportion returns a structured Infeasible naming stiffness; "
          "the same proportion is feasible in a deeper envelope; sections round "
          "UP so a built part never violates its own limit; and (2026-07-26) the "
          "SAME unedited reconciler correctly picks BUCKLING over crushing for a "
          "slender column and CRUSHING over buckling for a short one -- the seam "
          "holds for a genuinely different failure mechanism, not just a bigger "
          "bending/deflection number; and (increment following buckling, "
          "2026-07-26) the SAME reconciler sizes a COUPLED axial+bending load via "
          "beam_column_interaction (slender, ~23.4mm) and combined_stress (short, "
          "~18.9mm) -- the seam holds for coupled loading too.")
