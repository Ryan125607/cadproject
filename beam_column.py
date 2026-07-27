"""
beam_column.py  --  THE BEAM-COLUMN INTERACTION MODEL (increment following
buckling, 2026-07-26). The engine's first COUPLED LOADING: a member carrying
axial load AND bending SIMULTANEOUSLY, where increasing one reduces the
capacity available for the other. This is categorically different from the
buckling rung's "two mechanisms compete for one dimension under ONE load" --
here two LOADS interact nonlinearly under the SAME mechanism (both ultimately
bound by the member's stiffness against bending, EI).

A COUPLING MODULE, not a bound-wrapper: it owns the genuinely new physics
(the moment-amplification factor and the interaction ratio) but COMPOSES the
existing owners rather than re-deriving anything --
  - `buckling.py` for P_cr (the Euler critical load) and the axial capacity
    P_c = P_cr / SF_buckling (buckling.py's own imperfection-knockdown
    convention: folded into SF_buckling, not a separate phi factor -- see
    that module's docstring; this module follows the SAME convention rather
    than reintroducing a separate phi, so there is one place the imperfection
    allowance lives, not two).
  - `beam_deflection.rect_second_moment_mm4` for the section second moment I,
    from which the section modulus S = I/c (c = s/2 for a solid square) is
    derived here -- S is a NEW quantity (bending-capacity's I/c), but I
    itself is never re-derived.
  - `rules` (via the caller) for yield stress; this module takes yield_mpa
    as a plain argument, same as buckling.py does.

THE PHYSICS. A column of length L (end-fixity K) carrying axial load P and
bending moment M. Two capacities:
    P_c = P_cr / SF_buckling            (axial capacity, buckling-limited)
    M_c = sigma_y * S / SF              (bending capacity, yield-limited)

THE COUPLING MECHANISM, STATED EXPLICITLY (not just a ratio-sum): the axial
load P, acting through the member's OWN bending deflection under M, adds
additional moment (the P-delta effect) -- the applied moment is effectively
AMPLIFIED by

    B1 = Cm / (1 - P/P_cr)

(Cm ~ 1.0, conservative -- see module self-tests). B1 -> 1 as P -> 0 (no
amplification without axial load); B1 -> infinity as P -> P_cr (a column at
its buckling load amplifies ANY bending without bound -- physically correct:
right at the critical load, an infinitesimal bending disturbance produces
unbounded deflection).

THE INTERACTION CHECK (linear form, WHY this form: see the module's build
spec section 2 -- conservative, code-agnostic, physically transparent; the
AISC H1 bilinear form is a deferred code-calibrated precision refinement):

    R = P/P_c + B1 * M/M_c  <=  1.0

DEGENERATE REDUCTIONS (self-tested below -- this module MUST recover the
earlier rungs exactly, not approximately):
  - M = 0  ->  R = P/P_c            (pure buckling -- buckling.py's own check)
  - P = 0  ->  B1 = Cm = 1  ->  R = M/M_c   (pure bending yield)

SIZING -- WHY A ROOT-FIND, NOT A CLOSED FORM: R(s) is MONOTONICALLY
DECREASING in the section side s (a bigger section raises BOTH P_c, via
P_cr ~ s^4, AND M_c, via S ~ s^3, and shrinks B1 by raising P_cr) -- so there
is a UNIQUE s where R(s) = 1, found by bounded bisection
(`min_dimension_for_interaction_mm`), never FEA and never an open-ended
search: the lower bracket is the (closed-form) section where P_cr(s) = P
exactly (below which B1 is undefined/infinite -- the column cannot carry P
at all there), and the bracket expands geometrically (capped) until it
contains the root, then bisects to a stated tolerance. Milliseconds, fully
deterministic -- nothing like the FEA-anchored search's mesh solves.

UNITS: N, mm, MPa (=N/mm^2) throughout, matching every other physics module
in this codebase.
"""

from __future__ import annotations

from dataclasses import dataclass

from beam_deflection import rect_second_moment_mm4
from buckling import euler_critical_load_N, min_dimension_for_buckling_mm


def section_modulus_mm3(side_mm: float) -> float:
    """S = I/c for a solid square section (c = side/2). Derived from
    beam_deflection.rect_second_moment_mm4 -- I is never re-derived here."""
    if side_mm <= 0:
        return 0.0
    I = rect_second_moment_mm4(side_mm, side_mm)
    return I / (side_mm / 2.0)


def moment_amplification_factor(load_N: float, euler_critical_load_N_: float,
                                 Cm: float = 1.0) -> float:
    """B1 = Cm / (1 - P/P_cr) -- the P-delta second-order amplification on
    the applied bending moment. Returns +inf at/above the critical load (the
    column cannot carry any additional bending there -- physically correct,
    not a degenerate error case to special-case away)."""
    if euler_critical_load_N_ <= 0:
        return float("inf")
    ratio = load_N / euler_critical_load_N_
    if ratio >= 1.0:
        return float("inf")
    return Cm / (1.0 - ratio)


def interaction_ratio(load_N: float, moment_N_mm: float, axial_capacity_N: float,
                      moment_capacity_N_mm: float, B1: float) -> float:
    """R = P/P_c + B1*M/M_c -- the coupled utilization. A pure-arithmetic
    function (no model lookups) so it can be unit-tested against a hand
    case independent of how P_c/M_c/B1 were derived.

    M=0 short-circuits the B1 term (0 * inf would be NaN, but a member with
    no applied moment is never actually limited by an amplified moment it
    doesn't have -- this is the M=0 degenerate reduction, enforced here so
    callers never see a spurious NaN from a column exactly at its buckling
    load with zero stated bending).
    """
    axial_term = load_N / axial_capacity_N if axial_capacity_N > 0 else float("inf")
    if moment_N_mm == 0:
        return axial_term
    bending_term = B1 * moment_N_mm / moment_capacity_N_mm if moment_capacity_N_mm > 0 else float("inf")
    return axial_term + bending_term


@dataclass(frozen=True)
class InteractionState:
    """Every intermediate quantity behind one interaction-ratio evaluation --
    returned so callers (the family's provenance, conformance) can report the
    axial/amplified-bending DECOMPOSITION, not just the final ratio."""
    P_cr_N: float
    P_c_N: float
    M_c_N_mm: float
    B1: float
    axial_term: float
    bending_term: float
    R: float


def interaction_state(load_N: float, moment_N_mm: float, side_mm: float,
                      length_mm: float, K: float, modulus_mpa: float,
                      yield_mpa: float, sf: float, sf_buckling: float,
                      Cm: float = 1.0) -> InteractionState:
    """Evaluate the full interaction state at a GIVEN section side -- the
    single place that assembles P_cr/P_c/M_c/B1/R from the owned primitives.
    Used by both the root-find below and the family's conformance check (so
    sizing and validation compute this identically, the same discipline the
    FEA-grounded-sizing increment established for the strut)."""
    I = rect_second_moment_mm4(side_mm, side_mm)
    Pcr = euler_critical_load_N(modulus_mpa, I, length_mm, K)
    Pc = Pcr / sf_buckling if sf_buckling > 0 else float("inf")
    S = section_modulus_mm3(side_mm)
    Mc = yield_mpa * S / sf if sf > 0 else float("inf")
    B1 = moment_amplification_factor(load_N, Pcr, Cm)
    axial_term = load_N / Pc if Pc > 0 else float("inf")
    if moment_N_mm == 0:
        bending_term = 0.0
    else:
        bending_term = B1 * moment_N_mm / Mc if Mc > 0 else float("inf")
    return InteractionState(P_cr_N=Pcr, P_c_N=Pc, M_c_N_mm=Mc, B1=B1,
                            axial_term=axial_term, bending_term=bending_term,
                            R=axial_term + bending_term)


def min_dimension_for_interaction_mm(load_N: float, moment_N_mm: float, length_mm: float,
                                     K: float, modulus_mpa: float, yield_mpa: float,
                                     sf: float, sf_buckling: float, Cm: float = 1.0,
                                     tol_mm: float = 1e-4, max_expand: int = 60,
                                     max_bisect: int = 200) -> float:
    """The thinnest solid-square section side whose interaction ratio R(s)
    (see `interaction_state`) is <= 1.0 -- found by bounded bisection, since
    R(s) is monotonically decreasing in s and has no closed-form inverse
    (see module docstring). Returns +inf if load_N alone already meets or
    exceeds P_cr at every reachable section (degenerate/zero-modulus input);
    the family is responsible for comparing the returned value against its
    own feasibility ceiling (this function does not know about envelopes).

    The lower bracket is min_dimension_for_buckling_mm(..., sf_buckling=1.0)
    -- the EXACT section where P_cr(s) = load_N (SF=1, the true physical
    buckling point, not a margined one) -- reused, not re-derived, and
    nudged strictly above it so B1 starts finite.
    """
    if load_N <= 0:
        # No axial load -- the "interaction" is pure bending; still solve via
        # the same monotonic bracket-and-bisect machinery for a single code
        # path, starting from a small positive lower bound.
        lo = 1e-6
    else:
        lo = min_dimension_for_buckling_mm(load_N, length_mm, K, modulus_mpa, 1.0)
        if lo == float("inf") or lo <= 0:
            return float("inf")
        lo *= 1.0 + 1e-9

    def R(s):
        return interaction_state(load_N, moment_N_mm, s, length_mm, K, modulus_mpa,
                                 yield_mpa, sf, sf_buckling, Cm).R

    hi = max(lo * 1.5, 1e-3)
    n = 0
    while R(hi) > 1.0 and n < max_expand:
        hi *= 1.5
        n += 1
    if R(hi) > 1.0:
        return float("inf")

    for _ in range(max_bisect):
        if hi - lo < tol_mm:
            break
        mid = (lo + hi) / 2.0
        if R(mid) > 1.0:
            lo = mid
        else:
            hi = mid
    return hi


def min_dimension_for_combined_stress_mm(load_N: float, moment_N_mm: float,
                                         yield_mpa: float, sf: float,
                                         tol_mm: float = 1e-4, max_expand: int = 60,
                                         max_bisect: int = 200) -> float:
    """SHORT-regime sizing: first-order COMBINED (additive) stress, NO
    amplification and NO buckling physics at all --

        sigma_total = P/A + M/S <= sigma_y/SF

    This is deliberately NOT `interaction_state`/`min_dimension_for_interaction_mm`
    with B1 forced to 1 and Pc replaced by a crushing capacity -- it is
    honestly simpler than that: a short, stocky member under axial + bending
    just ADDS stresses (superposition), it is not "coupling with the
    amplification switched off." No P_cr, no length, no K, no modulus enter
    at all (see the module/family docs: coupling is a slender-regime
    phenomenon; this is the SHORT-regime's honest additive alternative).
    Monotonically decreasing in s (same bounded bisection discipline as
    `min_dimension_for_interaction_mm`, simpler bracket since there is no
    P_cr singularity to avoid).
    """
    if yield_mpa <= 0 or sf <= 0:
        return float("inf")
    allow = yield_mpa / sf

    def combined_stress(s):
        if s <= 0:
            return float("inf")
        axial = load_N / (s * s)
        S = section_modulus_mm3(s)
        bending = moment_N_mm / S if S > 0 else float("inf")
        return axial + bending

    lo = 1e-6
    hi = max(lo * 1.5, 1e-3)
    n = 0
    while combined_stress(hi) > allow and n < max_expand:
        hi *= 1.5
        n += 1
    if combined_stress(hi) > allow:
        return float("inf")

    for _ in range(max_bisect):
        if hi - lo < tol_mm:
            break
        mid = (lo + hi) / 2.0
        if combined_stress(mid) > allow:
            lo = mid
        else:
            hi = mid
    return hi


# ===========================================================================
# Self-tests -- run directly:  py -3.12 beam_column.py
# ===========================================================================
if __name__ == "__main__":
    from math import isclose, pi

    def close(a, b, tol=1e-6):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    # --- (1) AMPLIFICATION FACTOR matches hand values -------------------------
    assert close(moment_amplification_factor(50.0, 100.0, Cm=1.0), 2.0)   # P/Pcr=0.5 -> B1=2.0
    assert moment_amplification_factor(100.0, 100.0, Cm=1.0) == float("inf")   # P==Pcr
    assert moment_amplification_factor(150.0, 100.0, Cm=1.0) == float("inf")   # P>Pcr
    assert close(moment_amplification_factor(0.0, 100.0, Cm=1.0), 1.0)    # no axial -> no amplification
    assert close(moment_amplification_factor(90.0, 100.0, Cm=1.0), 10.0)  # P/Pcr=0.9 -> B1=10

    # --- (2) INTERACTION RATIO matches a worked hand case ---------------------
    # P=50N, Pc=100N (axial term 0.5); M=30 N*mm, Mc=100 N*mm, B1=2.0 (bending
    # term 2.0*30/100=0.6) -> R = 0.5 + 0.6 = 1.1
    R_hand = interaction_ratio(50.0, 30.0, 100.0, 100.0, 2.0)
    assert close(R_hand, 1.1), R_hand
    # M=0 short-circuits cleanly even when B1 would be inf (P==Pcr):
    assert close(interaction_ratio(100.0, 0.0, 100.0, 100.0, float("inf")), 1.0)

    # --- (3) THE WORKED BEAM-COLUMN CASE (Step 0 grounding, CNC/steel 1018) --
    # E=200GPa, sigma_y=370MPa, K=1, L=1500mm, P=3000N, M=200000 N*mm (200 N*m),
    # SF=2.0, SFb=3.0, Cm=1.0.
    E_steel, sigma_y_steel = 200_000.0, 370.0
    K, L, P, M = 1.0, 1500.0, 3000.0, 200_000.0
    SF, SFb = 2.0, 3.0

    s_int = min_dimension_for_interaction_mm(P, M, L, K, E_steel, sigma_y_steel, SF, SFb)
    assert 23.3 < s_int < 23.5, s_int   # ~23.38mm (Step 0 grounding)

    # --- (4) SIZING ROUND-TRIPS: R(s_interact) = 1 within tolerance -----------
    st = interaction_state(P, M, s_int, L, K, E_steel, sigma_y_steel, SF, SFb)
    assert close(st.R, 1.0, tol=1e-3), st.R
    assert close(st.axial_term + st.bending_term, st.R, tol=1e-9)

    # --- (5) DEGENERATE REDUCTIONS --------------------------------------------
    # M=0 -> exactly pure buckling: R = P/P_c, matching
    # buckling.min_dimension_for_buckling_mm's own accepted section exactly.
    s_pure_buckle_interaction = min_dimension_for_interaction_mm(P, 0.0, L, K, E_steel, sigma_y_steel, SF, SFb)
    s_pure_buckle_direct = min_dimension_for_buckling_mm(P, L, K, E_steel, SFb)
    assert close(s_pure_buckle_interaction, s_pure_buckle_direct, tol=1e-2), (
        s_pure_buckle_interaction, s_pure_buckle_direct)
    st_m0 = interaction_state(P, 0.0, s_pure_buckle_direct, L, K, E_steel, sigma_y_steel, SF, SFb)
    assert close(st_m0.R, st_m0.axial_term, tol=1e-9)
    assert close(st_m0.bending_term, 0.0)

    # P=0 -> exactly pure bending yield: R = M/M_c with B1=1, matching the
    # closed-form s_bend = (6*M*SF/sigma_y)^(1/3) directly.
    s_pure_bend_interaction = min_dimension_for_interaction_mm(0.0, M, L, K, E_steel, sigma_y_steel, SF, SFb)
    s_bend_closed_form = (6.0 * M * SF / sigma_y_steel) ** (1.0 / 3.0)
    assert close(s_pure_bend_interaction, s_bend_closed_form, tol=1e-2), (
        s_pure_bend_interaction, s_bend_closed_form)
    st_p0 = interaction_state(0.0, M, s_bend_closed_form, L, K, E_steel, sigma_y_steel, SF, SFb)
    assert close(st_p0.B1, 1.0)
    assert close(st_p0.R, st_p0.bending_term, tol=1e-6)

    # --- (6) PROOF: separate (uncoupled) checks would under-size -------------
    # A "separate checks" engine sizing for pure buckling and pure bending
    # independently and taking the max leaves the member at R ~= 2.48 --
    # carrying ~2.5x its real combined-load capacity.
    s_separate = max(s_pure_buckle_direct, s_bend_closed_form)
    st_separate = interaction_state(P, M, s_separate, L, K, E_steel, sigma_y_steel, SF, SFb)
    assert st_separate.R > 2.0, st_separate.R

    # --- (7) COMBINED STRESS (the SHORT-regime alternative) -------------------
    # No amplification, no buckling physics -- just P/A + M/S <= sigma_y/SF.
    # A short (L=100mm) beam-column with the SAME P/M lands SHORT (verified in
    # column_family.py's own precedent-setting scan); sizes to ~18.94mm here,
    # independent of length/K/modulus entirely.
    s_combined = min_dimension_for_combined_stress_mm(P, M, sigma_y_steel, SF)
    assert 18.8 < s_combined < 19.0, s_combined
    sigma_at_s = P / s_combined**2 + M / section_modulus_mm3(s_combined)
    assert close(sigma_at_s, sigma_y_steel / SF, tol=1e-3), sigma_at_s
    # M=0 reduces to plain crushing (s = sqrt(P*SF/sigma_y)); P=0 reduces to
    # plain bending yield (matches the interaction root-find's own P=0 answer).
    s_crush_via_combined = min_dimension_for_combined_stress_mm(P, 0.0, sigma_y_steel, SF)
    assert close(s_crush_via_combined, (P * SF / sigma_y_steel) ** 0.5, tol=1e-3)
    s_bend_via_combined = min_dimension_for_combined_stress_mm(0.0, M, sigma_y_steel, SF)
    assert close(s_bend_via_combined, s_bend_closed_form, tol=1e-3)

    print("beam_column.py self-tests passed:")
    print("  - moment_amplification_factor matches hand values (B1=2.0 at P/Pcr=0.5, "
          "B1->inf at/above Pcr, B1=1.0 at P=0);")
    print(f"  - interaction_ratio matches a worked hand case (R={R_hand:g}) and the "
          "M=0 short-circuit avoids a spurious NaN at P=Pcr;")
    print(f"  - the Step-0 worked beam-column case sizes to s={s_int:.2f}mm, and "
          f"R(s_interact)={st.R:.4f} round-trips to 1.0;")
    print("  - degenerate reductions are EXACT: M=0 matches "
          "buckling.min_dimension_for_buckling_mm's own answer; P=0 matches the "
          "closed-form pure-bending-yield section, with B1=1.0;")
    print(f"  - separate (uncoupled) sizing would leave the member at R="
          f"{st_separate.R:.2f} -- ~{st_separate.R:.1f}x its real combined capacity;")
    print(f"  - combined stress (the SHORT-regime alternative, no amplification, no "
          f"buckling physics) sizes the same P/M to s={s_combined:.2f}mm, and reduces "
          "exactly to plain crushing (M=0) / plain bending yield (P=0).")
