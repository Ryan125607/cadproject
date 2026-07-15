#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
topology_mechanics.py  --  STANDALONE VERIFIED REFERENCE MODULE
================================================================

STATUS (read this first):
  * PURE: imports nothing project-side (only Python stdlib `math`).
  * CONTAINER-VERIFIED, NOT MACHINE-VALIDATED. Self-tests run in the sandbox.
    Nothing here ran on the user's real machine / kernel / key.
  * NO LIVE FILE EDITED. Touches none of rules/claims/pipeline/app.
  * REFERENCE / DECISION TOOL, NOT A PIPELINE STAGE.

WHAT THIS IS (and, just as importantly, what it is NOT)
------------------------------------------------------
The project bible promotes a "second scenario" candidate: let the LOAD choose
the bracket FORM -- flat plate (light) / L-section (moderate) / L+gusset (heavy)
-- as a `driven_by` consequence. The bible also rules, correctly, that the
topology *build* (the build123d construction + the validator wiring + the
stress model hooked into the system) is a MACHINE-GATED build, NOT a safe blind
pre-build, NOT a reference module.

This module does NOT do that build. It builds nothing, defines no selection
rule, wires into nothing, and guesses no project signature. It pre-derives and
verifies the *stress-model half* -- the closed-form section mechanics for the
three forms -- so that when the machine-gated build happens it wires in PROVEN
physics rather than deriving it live. This is the exact relationship that
bolt_mechanics.py has to the wall-bolt-spacing question: the math sits on the
shelf, verified, until the real files are in hand.

THE HEADLINE FINDING (and why it matters for the thesis)
--------------------------------------------------------
A topology's strength advantage is a SECTION-GEOMETRY property: the
section-modulus multiplier of an L over a flat plate is LOAD-INDEPENDENT and
LENGTH-INDEPENDENT (the bending moment M = W*L cancels out of any ratio of
capacities). The load does not change *how much* an L beats a plate; the load
only decides *whether you need* that beating -- i.e. whether the flat plate's
required wall has risen off the manufacturing floor. That is precisely a
`driven_by` story, now mechanically grounded:

    light  load  -> flat-plate wall stays on the floor          -> flat plate
    heavier load -> flat-plate wall would lift off the floor     -> fold an L
    heaviest     -> even the L lifts off / corner governs        -> add a gusset

UNITS (consistent throughout, matching the project convention)
--------------------------------------------------------------
    length  : mm
    force   : N
    stress  : MPa  ==  N / mm^2
    moment  : N*mm
    I       : mm^4
    S (modulus): mm^3
So sigma[MPa] = M[N*mm] / S[mm^3] is dimensionally clean with no conversion.

The cantilever convention reused from calibrate_stress.py:
    sigma = 6 * W * L / (b * t^2)     (rectangular section, tip load W,
                                       length L, width b, thickness t)
which is just sigma = M/S with M = W*L and S = b*t^2/6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# 1. RECTANGULAR (FLAT-PLATE) SECTION  --  the baseline, already trusted
# ---------------------------------------------------------------------------

def rect_I(b: float, t: float) -> float:
    """Second moment of area of a b x t rectangle, bending about the axis that
    puts the thickness t in the bending direction.  I = b * t^3 / 12."""
    _require_positive(b=b, t=t)
    return b * t ** 3 / 12.0


def rect_S(b: float, t: float) -> float:
    """Section modulus of a b x t rectangle.  S = b * t^2 / 6.
    Then sigma = M / S reproduces the documented sigma = 6 W L / (b t^2)."""
    _require_positive(b=b, t=t)
    return b * t ** 2 / 6.0


def rect_required_t(W: float, L: float, b: float, sigma_allow: float) -> float:
    """Wall thickness needed so the flat plate just reaches sigma_allow.
    Invert sigma = 6 W L / (b t^2)  ->  t = sqrt(6 W L / (b * sigma_allow))."""
    _require_positive(W=W, L=L, b=b, sigma_allow=sigma_allow)
    return math.sqrt(6.0 * W * L / (b * sigma_allow))


# ---------------------------------------------------------------------------
# 2. EQUAL-LEG L-SECTION (ANGLE)  --  the "moderate" form
# ---------------------------------------------------------------------------
#
# Sharp-corner idealization (no rolled fillet). This is the appropriate model
# for an FDM-printed or machined bracket corner and is conservative relative to
# a filleted rolled angle. Geometry, with the corner at the origin:
#
#   vertical leg : x in [0, t],  y in [0, a]      (width t, height a)
#   horizontal   : x in [0, a],  y in [0, t]      (width a, height t)
#   (their union is the L; the t x t corner square belongs to both -> counted
#    once in the union, and exactly once in the decomposition below)
#
# Decomposition used for the closed form:
#   Rect A (vertical leg)         : x[0,t] y[0,a]   area = t*a    cy = a/2
#   Rect B (horizontal, beyond t) : x[t,a] y[0,t]   area = (a-t)*t cy = t/2
#
# Bending about the horizontal centroidal axis (transverse/vertical tip load).

@dataclass(frozen=True)
class SectionProps:
    area: float        # mm^2
    cy: float          # mm, centroid height above the base (y=0)
    cx: float          # mm, centroid distance from the back face (x=0)
    I: float           # mm^4, about the horizontal centroidal axis
    c: float           # mm, distance centroid -> extreme fibre (for that axis)
    S: float           # mm^3, section modulus = I / c

    def moment_capacity(self, sigma_allow: float) -> float:
        """Bending moment (N*mm) at which the extreme fibre reaches sigma_allow."""
        return sigma_allow * self.S


def L_section_props(a: float, t: float) -> SectionProps:
    """Closed-form properties of a sharp equal-leg angle, leg `a`, wall `t`,
    bending about the horizontal centroidal axis."""
    _require_positive(a=a, t=t)
    if t >= a:
        raise ValueError("wall t must be smaller than leg length a")

    A_vert = t * a
    A_horz = (a - t) * t
    area = A_vert + A_horz

    # centroid height (above base y=0)
    cy = (A_vert * (a / 2.0) + A_horz * (t / 2.0)) / area
    # by symmetry of an equal-leg angle, the centroid x (from back face) == cy
    cx = cy

    # I about the horizontal centroidal axis, via parallel-axis on each rect
    I_vert = t * a ** 3 / 12.0 + A_vert * (a / 2.0 - cy) ** 2
    I_horz = (a - t) * t ** 3 / 12.0 + A_horz * (t / 2.0 - cy) ** 2
    I = I_vert + I_horz

    # extreme fibre: section spans y in [0, a]; far fibre is the top of the
    # vertical leg (y = a) because the centroid sits below mid-height.
    c = max(cy, a - cy)
    S = I / c
    return SectionProps(area=area, cy=cy, cx=cx, I=I, c=c, S=S)


def _L_centroid_closed_form(a: float, t: float) -> float:
    """Independent textbook closed form for the sharp equal-angle centroid,
    used only to cross-check L_section_props():  cy = (a^2 + a t - t^2)/(2(2a-t))."""
    return (a ** 2 + a * t - t ** 2) / (2.0 * (2.0 * a - t))


def _L_I_numerical(a: float, t: float, n: int = 1600) -> float:
    """Independent verification of the L-section I by direct area integration
    over the L region on an n x n grid. Two unrelated methods agreeing is the
    real check that the non-trivial section math is right -- not a bare assert."""
    h = a / n
    area = 0.0
    sy = 0.0
    cells = []  # store y-centres of in-cells so we do one pass for cy then I
    # First pass: area + first moment for centroid.
    for i in range(n):
        x = (i + 0.5) * h
        in_vert = x <= t
        for j in range(n):
            y = (j + 0.5) * h
            if in_vert or y <= t:           # union of the two legs
                area += h * h
                sy += y * h * h
                cells.append(y)
    cy = sy / area
    # Second pass: I about that centroid.
    I = 0.0
    for y in cells:
        I += (y - cy) ** 2 * h * h
    return I


# ---------------------------------------------------------------------------
# 3. L + GUSSET  --  the "heavy" form  (deliberately bounded, not over-claimed)
# ---------------------------------------------------------------------------
#
# The bible flags the gusset as "non-trivial" -- correctly. A gusset bridging
# the two legs converts corner BENDING into a near-AXIAL load path, and the
# split between leg-bending and gusset-axial is statically indeterminate: its
# exact value depends on relative stiffness and needs FEA / the machine-gated
# build to pin down. So this module does NOT pretend the gusset has one tidy
# closed form. It returns a HONEST BRACKET:
#
#   * conservative design bound : ignore the gusset's strength -> use S_L.
#       This is what you DESIGN to. Gusset = stiffness / robustness bonus.
#   * first-order strut estimate : a clearly-labelled UPPER bound on benefit,
#       from a 45deg truss idealization. Explanatory only.
#   * the true capacity lies between, and the precise number is MACHINE-GATED.

@dataclass(frozen=True)
class GussetBracket:
    S_design: float          # mm^3  -- the conservative number you design to
    M_cap_design: float      # N*mm  -- moment capacity at the design bound
    strut_force_per_M: float # 1/mm  -- first-order axial force per unit moment
    note: str

def L_gusset_bounds(a: float, t: float, gusset_depth: float,
                    sigma_allow: float) -> GussetBracket:
    """Conservative design capacity (== L-section alone) plus a labelled
    first-order strut diagnostic. The strut term is an explanatory UPPER bound,
    NOT a design value."""
    _require_positive(gusset_depth=gusset_depth, sigma_allow=sigma_allow)
    L = L_section_props(a, t)
    S_design = L.S                          # gusset ignored -> conservative
    M_cap_design = sigma_allow * S_design

    # First-order 45deg truss idealization: a corner moment M is reacted by a
    # couple over the gusset depth d, giving a diagonal strut force on the order
    # of  F ~ M / d  (per unit moment: 1/d). Stated as a DIAGNOSTIC only.
    strut_force_per_M = 1.0 / gusset_depth

    note = ("DESIGN TO S_design (gusset ignored). strut term is a labelled "
            "first-order UPPER bound; the true bending/axial split is "
            "statically indeterminate and MACHINE-GATED (needs FEA / the "
            "actual build). Use the gusset as a stiffness & robustness margin.")
    return GussetBracket(S_design=S_design, M_cap_design=M_cap_design,
                         strut_force_per_M=strut_force_per_M, note=note)


# ---------------------------------------------------------------------------
# 4. LOAD-INDEPENDENT TOPOLOGY COMPARISON  --  the headline result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TopologyTrade:
    modulus_ratio: float     # S_L / S_flat        (LOAD-INDEPENDENT, exact)
    material_ratio: float    # area_L / area_flat   (the price you pay)
    efficiency: float        # modulus_ratio / material_ratio (modulus per unit material)

def topology_trade(a: float, t: float) -> TopologyTrade:
    """The trade of folding a flat plate (width a, wall t) into an equal-leg L
    (leg a, wall t). Every number here is independent of load W and length L --
    the moment cancels -- so these are exact regardless of the (unknown here)
    demo geometry."""
    flat = SectionProps(area=a * t, cy=t / 2, cx=a / 2,
                        I=rect_I(a, t), c=t / 2, S=rect_S(a, t))
    Lp = L_section_props(a, t)
    modulus_ratio = Lp.S / flat.S
    material_ratio = Lp.area / flat.area            # == (2a - t)/a, in (1, 2)
    return TopologyTrade(modulus_ratio=modulus_ratio,
                         material_ratio=material_ratio,
                         efficiency=modulus_ratio / material_ratio)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _require_positive(**kw) -> None:
    for name, v in kw.items():
        if not (isinstance(v, (int, float)) and v > 0):
            raise ValueError(f"{name} must be a positive number, got {v!r}")


def _approx(x: float, y: float, rel: float = 1e-9, absn: float = 1e-9) -> bool:
    return abs(x - y) <= max(rel * max(abs(x), abs(y)), absn)


# ---------------------------------------------------------------------------
# 5. SELF-TESTS  --  hand-checkable; two independent methods where it counts
# ---------------------------------------------------------------------------

def _self_test() -> None:
    failures = []

    def check(cond, msg):
        if not cond:
            failures.append(msg)

    # T1  rect modulus round-trips the documented cantilever formula.
    b, t = 12.0, 3.0
    W, L = 100.0, 40.0
    sigma_formula = 6 * W * L / (b * t ** 2)
    sigma_via_S = (W * L) / rect_S(b, t)
    check(_approx(sigma_formula, sigma_via_S),
          f"T1 rect: {sigma_formula} != {sigma_via_S}")

    # T1b inverting required-t reproduces the wall.
    t_req = rect_required_t(W, L, b, sigma_formula)
    check(_approx(t_req, t, rel=1e-9),
          f"T1b rect_required_t: {t_req} != {t}")

    # T2  L centroid matches the independent closed form (sharp 50x50x5: 14.342).
    a, tt = 50.0, 5.0
    Lp = L_section_props(a, tt)
    cy_cf = _L_centroid_closed_form(a, tt)
    check(_approx(Lp.cy, cy_cf, rel=1e-12),
          f"T2 L centroid: {Lp.cy} != closed form {cy_cf}")
    check(_approx(Lp.cy, 14.342105263, rel=1e-6),
          f"T2b L centroid 50x50x5 expected ~14.3421, got {Lp.cy}")

    # T3  THE STRONG ONE: closed-form I matches a numerical area integration.
    I_num = _L_I_numerical(a, tt, n=1200)
    rel_err = abs(Lp.I - I_num) / I_num
    check(rel_err < 5e-3,
          f"T3 L I: closed {Lp.I:.1f} vs numerical {I_num:.1f} "
          f"(rel err {rel_err:.2%})")

    # T4  equal-leg symmetry: centroid x == centroid y.
    check(_approx(Lp.cx, Lp.cy), f"T4 symmetry: cx {Lp.cx} != cy {Lp.cy}")

    # T5  folding adds section modulus.
    flat_S = rect_S(a, tt)
    check(Lp.S > flat_S, f"T5 S_L {Lp.S} not > S_flat {flat_S}")

    # T6  material price is between 1x and 2x (== (2a-t)/a).
    tr = topology_trade(a, tt)
    expected_mat = (2 * a - tt) / a
    check(_approx(tr.material_ratio, expected_mat, rel=1e-9),
          f"T6 material ratio {tr.material_ratio} != {expected_mat}")
    check(1.0 < tr.material_ratio < 2.0,
          f"T6b material ratio out of (1,2): {tr.material_ratio}")

    # T7  topology advantage is LOAD/LENGTH INDEPENDENT: the trade is a pure
    #     function of (a,t) only; recompute it -- identical -- and confirm it
    #     takes no load/length argument at all (structural guarantee).
    tr2 = topology_trade(a, tt)
    check(_approx(tr.modulus_ratio, tr2.modulus_ratio, rel=0),
          "T7 modulus ratio not reproducible (should be load-independent)")
    check("W" not in topology_trade.__code__.co_varnames
          and "L" not in topology_trade.__code__.co_varnames,
          "T7b topology_trade must not depend on load/length")

    # T8  gusset: conservative design bound equals S_L (no fictitious benefit);
    #     strut diagnostic is finite and positive; capacity scales with sigma.
    gb = L_gusset_bounds(a, tt, gusset_depth=20.0, sigma_allow=40.0)
    check(_approx(gb.S_design, Lp.S), "T8 gusset design S != S_L")
    check(gb.strut_force_per_M > 0, "T8b strut term not positive")
    gb2 = L_gusset_bounds(a, tt, gusset_depth=20.0, sigma_allow=80.0)
    check(_approx(gb2.M_cap_design, 2 * gb.M_cap_design),
          "T8c moment capacity should scale linearly with sigma_allow")

    # T9  monotonicity: more wall and more leg both raise modulus.
    check(L_section_props(a, tt + 1).S > Lp.S, "T9 dS/dt should be > 0")
    check(L_section_props(a + 5, tt).S > Lp.S, "T9b dS/da should be > 0")

    # T10 input guards bite.
    for bad in (lambda: rect_S(-1, 2), lambda: L_section_props(5, 5),
                lambda: rect_required_t(1, 1, 1, 0)):
        try:
            bad(); failures.append("T10 guard did not raise")
        except ValueError:
            pass

    if failures:
        print("SELF-TEST FAILURES:")
        for f in failures:
            print("  FAIL:", f)
        raise SystemExit(1)
    print("self-test: ALL PASS  (10 groups; T3 = closed-form vs numerical I)")


# ---------------------------------------------------------------------------
# 6. FINDINGS  --  exact ratios first, then a LOUDLY-illustrative absolute table
# ---------------------------------------------------------------------------

def _print_findings() -> None:
    print()
    print("=" * 70)
    print("EXACT, LOAD-INDEPENDENT TOPOLOGY TRADE  (S_L / S_flat)")
    print("  fold a flat plate of width a, wall t into an equal-leg L (leg a,")
    print("  wall t). Moment cancels -> these hold for ANY load and length.")
    print("-" * 70)
    print(f"{'a/t':>6} | {'S_L/S_flat':>11} | {'material x':>11} | "
          f"{'modulus/material':>16}")
    print("-" * 70)
    for ratio in (4, 6, 8, 10, 12, 16):
        a = 60.0
        t = a / ratio
        tr = topology_trade(a, t)
        print(f"{ratio:>6} | {tr.modulus_ratio:>11.2f} | "
              f"{tr.material_ratio:>11.3f} | {tr.efficiency:>16.2f}")
    print("-" * 70)
    print("Reading: an L buys a large section-modulus multiplier for only")
    print("~2x the material, and the multiplier GROWS with slenderness (a/t).")
    print("The load never appears -> load cannot change the advantage, only")
    print("whether you NEED it. That is the `driven_by` mechanism, grounded.")

    print()
    print("=" * 70)
    print("ILLUSTRATIVE ABSOLUTE TABLE  --  *** NOT THE LOCKED DEMO NUMBERS ***")
    print("  uses a made-up cantilever length and an arbitrary leg, purely to")
    print("  show the SHAPE of the driven_by thresholds. The real L / W / b")
    print("  live in calibrate_stress.py (NOT in hand this session); do NOT")
    print("  read these as reproducing 3.46/4.90/2.11 or any locked wall.")
    print("-" * 70)
    L_illus = 40.0          # mm, ILLUSTRATIVE cantilever length (made up)
    b_illus = 60.0          # mm, ILLUSTRATIVE plate width / L leg (made up)
    sigma_pla = 40.0        # MPa, the LOCKED PLA design yield (this is real)
    floor = 3.0             # mm, an ILLUSTRATIVE manufacturing floor wall
    print(f"  (illustrative L={L_illus}mm, width/leg={b_illus}mm, "
          f"floor={floor}mm, PLA sigma_y={sigma_pla} MPa[locked])")
    print(f"{'load N':>8} | {'flat req t (mm)':>16} | "
          f"{'on floor?':>10} | {'verdict':>22}")
    print("-" * 70)
    for W in (40.0, 100.0, 200.0, 600.0):
        t_flat = rect_required_t(W, L_illus, b_illus, sigma_pla)
        on_floor = t_flat <= floor
        if on_floor:
            verdict = "flat plate OK"
        else:
            # does an L at floor wall carry it?
            S_L_floor = L_section_props(b_illus, floor).S
            M_cap_L = sigma_pla * S_L_floor
            verdict = "fold an L" if W * L_illus <= M_cap_L else "L+gusset / FEA"
        print(f"{W:>8.0f} | {t_flat:>16.3f} | {str(on_floor):>10} | "
              f"{verdict:>22}")
    print("-" * 70)
    print("Verdicts above are mechanism-correct; the exact crossover LOADS are")
    print("not -- they need the real demo geometry. The EXACT ratio table is")
    print("the trustworthy deliverable; this table is pedagogy.")
    print("=" * 70)


if __name__ == "__main__":
    _self_test()
    _print_findings()
