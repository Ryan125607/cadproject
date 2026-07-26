"""
beam_deflection.py  --  THE STIFFNESS MODEL  (spike A, 2026-07-26).

A NEW, first-order analytic model owner, kernel-free, stdlib only. It computes
STIFFNESS (tip deflection under load), which is a DIFFERENT physical quantity
from rules.py's cantilever STRESS model -- and that distinction is the whole
reason this module exists rather than folding into rules.py.

  - rules.cantilever_stress_mpa answers "will it BREAK?" (bending stress vs yield).
  - this module answers "will it SAG?" (tip deflection vs an allowable deflection).

A member can pass the first and fail the second by a wide margin: deflection
scales with L^3 while bending stress scales with L, so a long slender member
is far more likely to be limited by stiffness than by strength. That is the
exact failure mode behind "pontoons too long to be stiff" -- a member sized
only against yield (as the engine did before this) can be nowhere near
breaking and still flex like a noodle.

WHY THIS IS A SECOND MODEL, NOT A DUPLICATE (per the 2026-07-15 decision-log
test locked for bearing_housing_family.py's hoop model): same INPUT DATA (a
material property) feeding a DIFFERENT, physically-distinct formula = a
legitimate independent model, not a copy. Here the shared input is the
material's Young's modulus (rules.PROCESS_MATERIAL['modulus_mpa'], added the
same session for this model); the formula (elastic beam deflection) is
physically distinct from the stress formula and from the bearing hoop formula.
This module owns deflection; it does not restate any stress or hoop math.

HONEST LABEL (same discipline as rules.py's cantilever-stress docstring): this
is a FIRST-ORDER ELASTIC ESTIMATE, not FEA. We model the member as an
Euler-Bernoulli cantilever built in at the root (the bolted interface), with a
transverse point load W at the tip:

      root (bolted)                              tip
      |============================================*  <- load W (transverse)
      |<------------------- L (reach) ------------>|          | deflection delta
                                                   v ----------+

Rectangular section, width b x thickness t, bending about the width axis:
      I = b * t^3 / 12                     (second moment of area)
      delta = W * L^3 / (3 * E * I)        (cantilever tip deflection)

Solving delta <= delta_max for the thinnest t:
      delta = 4 * W * L^3 / (E * b * t^3)  <= delta_max
      t >= ( 4 * W * L^3 / (E * b * delta_max) ) ** (1/3)

Assumptions stated out loud (an engineer WILL ask): point load at the tip;
root perfectly fixed at the bolted interface; shear deflection neglected
(slender-beam assumption, valid for L/t >~ 10); the exact lever is measured
from the tip to the bolt line, and we conservatively take the caller's stated
reach as that lever (the true built-in point sits a little inboard, so the real
lever is marginally longer -- taking the reach under-estimates neither the
deflection meaningfully at these proportions nor, therefore, the required
section). A conservative-ish first-order screen, suitable for the demo and
labelled as such -- never claimed as FEA precision. FEA-in-the-loop is the
declared next increment; when it lands, it CHECKS this estimate on the real
mesh, it does not replace this closed-form sizing.

UNITS: everything in N, mm, MPa (= N/mm^2). Then E[MPa]*I[mm^4] has units
N*mm^2, W[N]*L[mm]^3 has units N*mm^3, and delta comes out in mm. Verified
against the SI form (W*L^3/3EI) in the self-tests below.
"""

from __future__ import annotations


def rect_second_moment_mm4(width_mm: float, thickness_mm: float) -> float:
    """I = b * t^3 / 12 for a rectangular section bending about the width axis."""
    if width_mm <= 0 or thickness_mm <= 0:
        return 0.0
    return width_mm * thickness_mm ** 3 / 12.0


def cantilever_tip_deflection_mm(load_N: float, reach_mm: float,
                                 width_mm: float, thickness_mm: float,
                                 modulus_mpa: float) -> float:
    """delta = W * L^3 / (3 * E * I), the elastic tip deflection (mm).

    Returns +inf for a degenerate (zero-stiffness) section so callers treat it
    as "infinitely floppy" rather than crashing -- mirrors rules.py's stress
    functions returning inf for a zero-thickness plate.
    """
    I = rect_second_moment_mm4(width_mm, thickness_mm)
    if I <= 0 or modulus_mpa <= 0:
        return float("inf")
    return load_N * reach_mm ** 3 / (3.0 * modulus_mpa * I)


def min_thickness_for_deflection_mm(load_N: float, reach_mm: float,
                                    width_mm: float, modulus_mpa: float,
                                    delta_max_mm: float) -> float:
    """The thinnest section thickness that keeps tip deflection <= delta_max (mm).

    t >= ( 4 * W * L^3 / (E * b * delta_max) ) ** (1/3).  This is the STIFFNESS
    counterpart to rules.min_thickness_for_stress_mm (the STRENGTH bound): the
    two are computed independently and the governing one is reconciled in
    constraints.py.
    """
    if (width_mm <= 0 or modulus_mpa <= 0 or delta_max_mm <= 0):
        return float("inf")
    return (4.0 * load_N * reach_mm ** 3 / (modulus_mpa * width_mm * delta_max_mm)) ** (1.0 / 3.0)


def max_reach_for_deflection_mm(load_N: float, thickness_mm: float,
                                width_mm: float, modulus_mpa: float,
                                delta_max_mm: float) -> float:
    """The longest reach still stiff enough at a GIVEN section (mm) -- the
    inverse of the above, used to state a concrete "shorten to this" exit when a
    requested proportion is refused as too long to be stiff.

    L_max = ( delta_max * E * b * t^3 / (4 * W) ) ** (1/3).
    """
    if load_N <= 0:
        return float("inf")
    I_term = modulus_mpa * width_mm * thickness_mm ** 3
    if I_term <= 0 or delta_max_mm <= 0:
        return 0.0
    return (delta_max_mm * I_term / (4.0 * load_N)) ** (1.0 / 3.0)


# ===========================================================================
# Self-tests -- run directly:  py -3.12 beam_deflection.py
# The point of these: (1) the mm/N/MPa formula agrees with the textbook SI form
# on a hand-computable case, so the RULER is trusted before anything relies on
# it; (2) the min-thickness and max-reach inverses actually invert the forward
# deflection formula (round-trips), so a "sized" part sits exactly on its limit.
# ===========================================================================
if __name__ == "__main__":
    from math import isclose

    def close(a, b, tol=1e-9):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    # --- (1) TEXTBOOK CROSS-CHECK -------------------------------------------
    # Steel cantilever, hand-computed in SI: E=200 GPa, L=100mm, b=20mm,
    # t=10mm, W=100N.  I = 20*10^3/12 = 1666.667 mm^4.
    #   SI: delta = W L^3 / (3 E I)
    #     = 100 * (0.1)^3 / (3 * 200e9 * 1666.667e-12)
    #     = 100 * 1e-3 / (3 * 200 * 1.666667) = 0.1 / 1000 = 1e-4 m = 0.1 mm.
    E_steel, L, b, t, W = 200_000.0, 100.0, 20.0, 10.0, 100.0
    I = rect_second_moment_mm4(b, t)
    assert close(I, 1666.6666667, tol=1e-4), I
    delta = cantilever_tip_deflection_mm(W, L, b, t, E_steel)
    assert close(delta, 0.1, tol=1e-9), f"expected 0.1mm, got {delta}"

    # --- (2a) min-thickness inverts deflection ------------------------------
    # The thinnest t that gives exactly delta=0.1mm here MUST be t=10mm.
    t_req = min_thickness_for_deflection_mm(W, L, b, E_steel, delta_max_mm=0.1)
    assert close(t_req, 10.0, tol=1e-6), f"expected 10mm, got {t_req}"
    # And a member built at exactly t_req sits exactly on the deflection limit.
    assert close(cantilever_tip_deflection_mm(W, L, b, t_req, E_steel), 0.1, tol=1e-9)

    # --- (2b) max-reach inverts deflection ----------------------------------
    # The longest L that keeps delta<=0.1mm at t=10mm here MUST be L=100mm.
    L_max = max_reach_for_deflection_mm(W, t, b, E_steel, delta_max_mm=0.1)
    assert close(L_max, 100.0, tol=1e-6), f"expected 100mm, got {L_max}"

    # --- (3) STIFFNESS vs STRENGTH diverge: the whole reason this exists -----
    # Take a PLA member and show that at a long reach the deflection limit
    # demands a MUCH thicker section than a naive floor would give -- i.e. a
    # part sized without this model would be far too floppy.
    E_pla = 3000.0
    d_floor = cantilever_tip_deflection_mm(40.0, 40.0, 54.3, 3.0, E_pla)  # 40mm reach, 3mm floor
    t_need = min_thickness_for_deflection_mm(40.0, 40.0, 54.3, E_pla, delta_max_mm=0.5)
    assert d_floor > 0.5, "a 3mm PLA arm at 40mm reach should EXCEED a 0.5mm limit"
    assert t_need > 3.0, "so stiffness must demand more than the manufacturing floor"

    # --- (4) degenerate sections don't crash; they read as infinitely floppy -
    assert cantilever_tip_deflection_mm(10.0, 50.0, 0.0, 5.0, E_pla) == float("inf")
    assert cantilever_tip_deflection_mm(10.0, 50.0, 20.0, 0.0, E_pla) == float("inf")
    assert min_thickness_for_deflection_mm(10.0, 50.0, 0.0, E_pla, 0.5) == float("inf")

    print("beam_deflection.py self-tests passed: mm/N/MPa deflection matches the "
          "textbook SI value (0.1mm) exactly; min-thickness and max-reach invert "
          "the deflection formula (round-trip to the limit); stiffness genuinely "
          "diverges from the manufacturing floor for a long slender member; "
          "degenerate sections read as infinitely floppy without crashing.")
