"""
buckling.py  --  THE BUCKLING MODEL (increment following FEA-grounded sizing,
2026-07-26). The first COUPLED failure mode this engine sizes against: a
compression member can pass strength AND pass stiffness and still fail by
buckling -- material yield versus geometric instability are categorically
different mechanisms competing to set the same dimension.

A DECLARED, independent model owner, paired with `beam_deflection.py` the
same way `beam_deflection.py` pairs with `rules.py`'s stress model: this
module owns the buckling (geometric-instability) physics; it does not
restate section-property math. `euler_critical_load_N`/
`min_dimension_for_buckling_mm` reuse `beam_deflection.rect_second_moment_mm4`
for the section's second moment (single-ownership -- I is derived once, not
re-derived here). Kernel-free, stdlib only.

THE MODEL (Euler): a column of length L, pinned/fixed per an end-condition
factor K, carrying an axial compressive load P, buckles elastically at

      P_cr = pi^2 * E * I / (K*L)^2

For a solid square section of side s: I = s^4/12 (via
rect_second_moment_mm4(s, s)), A = s^2, radius of gyration r = sqrt(I/A) =
s/sqrt(12), slenderness lambda = K*L/r.

WHY THIS MODEL HAS A HARD VALIDITY BOUNDARY (the genuinely new machinery this
increment adds -- see the module's build spec section 1): Euler is a
LINEAR-ELASTIC result. It is only true for SLENDER columns. Outside that
regime it does not merely lose precision -- it returns a number that is WRONG
IN THE UNSAFE DIRECTION: for a stubby column, real material yields (crushes)
or buckles inelastically at a load BELOW what the elastic Euler formula
predicts, so trusting Euler there would silently over-state capacity. This is
the buckling analog of the FEA work's "quadratic elements are not optional"
and "the Richardson extrapolation is only valid in the asymptotic range"
honesty -- a model that is only trustworthy in its own valid regime, and
callers MUST check that regime, not assume it.

THE REGIME MAP (`buckling_regime`, the model-validity gate):
  SHORT        lambda <  lambda_short   -- crushing (yield) governs; Euler
                                            not applicable (and not needed).
  INTERMEDIATE lambda_short <= lambda
               < lambda_c               -- INELASTIC buckling governs in
                                            reality; UNMODELED this rung.
                                            Neither idealized model (pure
                                            yield, pure elastic Euler) is
                                            safe here -- callers must REFUSE.
  SLENDER      lambda >= lambda_c       -- Euler is valid; elastic buckling
                                            governs (competes with crushing).

lambda_c = pi*sqrt(2*E/sigma_y) is the Johnson-Euler transition slenderness:
the point where the Euler CRITICAL STRESS (P_cr/A) equals sigma_y/2 -- the
conventional, principled boundary above which elastic buckling is trusted (a
column stockier than this yields, or buckles inelastically, before it can
reach the "pure" elastic Euler load). lambda_short (~20-40, # VERIFY) is a
rule-of-thumb floor below which inelastic knockdown on the CRUSHING capacity
is negligible, so crushing alone is safe. The INTERMEDIATE band between them
is refused, not sized -- there is no model in this module trustworthy there.

END CONDITION (K) -- THE DOMINANT SENSITIVITY, THE ONE CEILING TO NAME UP
FRONT (mirrors the strut's boundary-condition lever): K enters as K^2, a
~4x swing between the common end cases (pinned-pinned K=1 to fixed-free
K=2). This module takes K as a caller-supplied number -- it does not choose
one. `column_family.py` is the layer that picks a DEFAULT, conservative K
and states the assumed end condition as a requirement (# VERIFY there, not
here) -- because K is a property of how the member is INSTALLED, a family/
spec-level fact, not a physics-model fact this module should hardcode.

THE IMPERFECTION KNOCKDOWN: real columns buckle BELOW the ideal Euler load
(initial crookedness, load eccentricity, residual stress). This module does
not implement a rigorous Perry-Robertson / design-code imperfection curve --
that uncertainty is folded into the CALLER-SUPPLIED safety factor
(`SF_buckling`, expected to be larger than a yield SF for exactly this
reason -- # VERIFY, set in `constraints.py`/`column_family.py`, not here).

UNITS: N, mm, MPa (=N/mm^2) throughout, matching `beam_deflection.py`.
"""

from __future__ import annotations

from math import pi, sqrt

from beam_deflection import rect_second_moment_mm4

SHORT = "SHORT"
INTERMEDIATE = "INTERMEDIATE"
SLENDER = "SLENDER"


def euler_critical_load_N(modulus_mpa: float, second_moment_mm4: float,
                           length_mm: float, K: float) -> float:
    """P_cr = pi^2 * E * I / (K*L)^2 -- the elastic (Euler) critical load (N).

    Returns +inf for a degenerate case (zero length or zero K), matching this
    codebase's convention of a defined result for degenerate geometry rather
    than a crash. Returns 0.0 for a degenerate (zero) section.
    """
    if modulus_mpa <= 0 or length_mm <= 0 or K <= 0:
        return float("inf")
    if second_moment_mm4 <= 0:
        return 0.0
    return pi ** 2 * modulus_mpa * second_moment_mm4 / (K * length_mm) ** 2


def min_dimension_for_buckling_mm(load_N: float, length_mm: float, K: float,
                                   modulus_mpa: float, sf_buckling: float) -> float:
    """The thinnest SOLID SQUARE section side s (mm) whose Euler critical
    load, divided by sf_buckling, still meets load_N:

        P_cr / sf_buckling >= load_N
        pi^2 * E * (s^4/12) / (K*L)^2 >= load_N * sf_buckling
        s >= ( 12 * load_N * sf_buckling * (K*L)^2 / (pi^2 * E) ) ** (1/4)

    This is the STIFFNESS-counterpart shape (compare
    beam_deflection.min_thickness_for_deflection_mm): a closed-form inverse
    of the forward model, so a section sized here sits exactly on its own
    limit (self-tested as a round-trip below).
    """
    if load_N <= 0:
        return 0.0
    if length_mm <= 0 or K <= 0 or modulus_mpa <= 0 or sf_buckling <= 0:
        return float("inf")
    return (12.0 * load_N * sf_buckling * (K * length_mm) ** 2
            / (pi ** 2 * modulus_mpa)) ** 0.25


def max_length_for_buckling_mm(load_N: float, side_mm: float, K: float,
                                modulus_mpa: float, sf_buckling: float) -> float:
    """The longest column length (mm) still safe (Euler) at a GIVEN square
    section side -- the inverse of the above, used to state a concrete
    "shorten to this" exit when a requested proportion is refused as too
    slender to fit its envelope. Mirrors
    beam_deflection.max_reach_for_deflection_mm's role exactly.

        s^4 >= 12*P*SFb*(K*L)^2 / (pi^2*E)
        L <= sqrt( s^4 * pi^2 * E / (12*P*SFb) ) / K
    """
    if load_N <= 0:
        return float("inf")
    if side_mm <= 0 or K <= 0:
        return 0.0
    numerator = side_mm ** 4 * pi ** 2 * modulus_mpa
    denominator = 12.0 * load_N * sf_buckling
    if denominator <= 0:
        return float("inf")
    return sqrt(numerator / denominator) / K


def slenderness_ratio(length_mm: float, K: float, side_mm: float) -> float:
    """lambda = K*L / r, r = sqrt(I/A) = side/sqrt(12) for a solid square
    section (I = side^4/12, A = side^2 -> r^2 = I/A = side^2/12)."""
    if side_mm <= 0:
        return float("inf")
    I = rect_second_moment_mm4(side_mm, side_mm)
    A = side_mm * side_mm
    r = sqrt(I / A)
    return K * length_mm / r


def transition_slenderness(modulus_mpa: float, yield_mpa: float) -> float:
    """lambda_c = pi * sqrt(2*E/sigma_y) -- the Johnson-Euler tangent point:
    the slenderness above which the Euler CRITICAL STRESS (P_cr/A) is at or
    below sigma_y/2, the conventional boundary for trusting elastic (Euler)
    buckling over an inelastic treatment this module does not implement."""
    if modulus_mpa <= 0 or yield_mpa <= 0:
        return float("inf")
    return pi * sqrt(2.0 * modulus_mpa / yield_mpa)


def buckling_regime(slenderness: float, modulus_mpa: float, yield_mpa: float,
                     lambda_short: float) -> str:
    """Classify a computed slenderness into SHORT / INTERMEDIATE / SLENDER
    against lambda_short and the computed lambda_c -- THE model-validity
    gate. Callers: SHORT -> size by crushing (Euler not applicable);
    INTERMEDIATE -> REFUSE (no valid model here); SLENDER -> Euler applies
    (competes with crushing via the reconciler)."""
    lambda_c = transition_slenderness(modulus_mpa, yield_mpa)
    if slenderness < lambda_short:
        return SHORT
    if slenderness < lambda_c:
        return INTERMEDIATE
    return SLENDER


# ===========================================================================
# Self-tests -- run directly:  py -3.12 buckling.py
# THE RULER: validated against a hand-computed textbook Euler case before
# anything relies on it, same discipline as beam_deflection.py's own ruler.
# ===========================================================================
if __name__ == "__main__":
    from math import isclose

    def close(a, b, tol=1e-6):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    # --- (1) TEXTBOOK CROSS-CHECK -------------------------------------------
    # Steel column, pinned-pinned: E=200 GPa, K=1, L=1000mm, square s=20mm.
    #   I = 20^4/12 = 13333.333 mm^4
    #   P_cr = pi^2 * 200000 * 13333.333 / (1*1000)^2 = 26318.945... N
    E_steel, K_pinned, L, s = 200_000.0, 1.0, 1000.0, 20.0
    I = rect_second_moment_mm4(s, s)
    assert close(I, 13333.3333333, tol=1e-3), I
    Pcr = euler_critical_load_N(E_steel, I, L, K_pinned)
    assert close(Pcr, 26318.945069571626, tol=1e-3), f"expected ~26318.9N, got {Pcr}"

    # --- (2) INVERSE ROUND-TRIPS ---------------------------------------------
    # The thinnest s giving exactly Pcr/SFb = P here MUST invert back to s,
    # and MUST sit exactly on its own limit (Pcr/SFb == P at that s).
    P, SFb = 5000.0, 3.0
    s_req = min_dimension_for_buckling_mm(P, L, K_pinned, E_steel, SFb)
    I_req = rect_second_moment_mm4(s_req, s_req)
    Pcr_req = euler_critical_load_N(E_steel, I_req, L, K_pinned)
    assert close(Pcr_req / SFb, P, tol=1e-6), (Pcr_req / SFb, P)
    # max_length_for_buckling_mm inverts the OTHER way: at s_req, the longest
    # safe length must be exactly L.
    L_max = max_length_for_buckling_mm(P, s_req, K_pinned, E_steel, SFb)
    assert close(L_max, L, tol=1e-3), (L_max, L)

    # --- (3) K^2 DEPENDENCE ---------------------------------------------------
    # Doubling K (pinned-pinned -> fixed-free) must quarter the critical load
    # for the SAME section/length (P_cr ~ 1/K^2).
    Pcr_K1 = euler_critical_load_N(E_steel, I, L, 1.0)
    Pcr_K2 = euler_critical_load_N(E_steel, I, L, 2.0)
    assert close(Pcr_K2, Pcr_K1 / 4.0, tol=1e-6), (Pcr_K1, Pcr_K2)
    # ...and sizing for K=2 demands MORE section than K=1 for the same load.
    s_K1 = min_dimension_for_buckling_mm(P, L, 1.0, E_steel, SFb)
    s_K2 = min_dimension_for_buckling_mm(P, L, 2.0, E_steel, SFb)
    assert s_K2 > s_K1, (s_K1, s_K2)

    # --- (4) TRANSITION SLENDERNESS -------------------------------------------
    sigma_y = 370.0   # CNC/steel 1018, rules.PROCESS_MATERIAL
    lam_c = transition_slenderness(E_steel, sigma_y)
    assert close(lam_c, pi * sqrt(2 * E_steel / sigma_y), tol=1e-9), lam_c
    assert close(lam_c, 103.294930155, tol=1e-3), lam_c

    # --- (5) REGIME CLASSIFIER -- the model-validity gate, boundary-exact ---
    lam_short = 30.0
    assert buckling_regime(lam_short - 5.0, E_steel, sigma_y, lam_short) == SHORT
    assert buckling_regime(lam_short + 0.001, E_steel, sigma_y, lam_short) == INTERMEDIATE
    assert buckling_regime((lam_short + lam_c) / 2.0, E_steel, sigma_y, lam_short) == INTERMEDIATE
    assert buckling_regime(lam_c - 0.5, E_steel, sigma_y, lam_short) == INTERMEDIATE
    assert buckling_regime(lam_c + 0.5, E_steel, sigma_y, lam_short) == SLENDER
    assert buckling_regime(lam_c * 3, E_steel, sigma_y, lam_short) == SLENDER
    # boundary is a half-open interval: exactly lambda_short -> INTERMEDIATE,
    # exactly lambda_c -> SLENDER (the SI convention: SHORT is [0, lambda_short))
    assert buckling_regime(lam_short, E_steel, sigma_y, lam_short) == INTERMEDIATE
    assert buckling_regime(lam_c, E_steel, sigma_y, lam_short) == SLENDER

    # --- (6) DEGENERATE INPUTS DON'T CRASH ------------------------------------
    assert euler_critical_load_N(E_steel, 0.0, L, 1.0) == 0.0
    assert euler_critical_load_N(E_steel, I, 0.0, 1.0) == float("inf")
    assert min_dimension_for_buckling_mm(0.0, L, 1.0, E_steel, SFb) == 0.0
    assert slenderness_ratio(L, 1.0, 0.0) == float("inf")

    print("buckling.py self-tests passed: Euler P_cr matches the textbook value "
          "(~26319N) exactly; min-dimension and max-length invert the forward "
          "formula (round-trip to the limit, including a resulting Pcr/SFb=P "
          "check); P_cr ~ 1/K^2 confirmed (K=2 gives 1/4 the load of K=1, and "
          "demands a thicker section for the same load); the Johnson-Euler "
          "transition slenderness matches its formula; the SHORT/INTERMEDIATE/"
          "SLENDER regime classifier is correct at and around both boundaries "
          "(the model-validity gate); degenerate inputs read as inf/0 without "
          "crashing.")
