"""
bolt_mechanics.py  --  wall-bolt spacing analysis  (NO project imports)

Roadmap item, bible 10 (PROMOTED): "A future version can DERIVE wall-bolt
spacing from the motor's overturning moment ... a SECOND optimize-within-reason
candidate alongside wall thickness -- role would shift from `fixed` to
`optimized`, the same recompute story."

This module pays that path WITHOUT touching the live system. Like
calibrate_stress.py it is deliberately standalone: it re-implements the
first-order statics from scratch, imports nothing, and is fully runnable and
self-testable with no kernel and no API key. It changes NO geometry. It is a
REFERENCE + DECISION tool a future chat ports in deliberately -- adopting it
would convert wall-bolt spacing from a STATED input into a DERIVED consequence,
which moves wall-plate geometry, so it must be a verified, eyes-open switch.

THE QUESTION it answers
-----------------------
Should wall-bolt spacing actually be derived from strength at the demo's loads?
Or is the bible right to keep it a STATED fact? The arithmetic decides, and the
answer turns out to validate the bible -- with a clean diagnostic to show for it.

FIRST-ORDER MODEL (honestly labelled, not FEA -- bible 3.5/3.7)
---------------------------------------------------------------
  L-bracket: vertical wall plate bolted to the wall by 2 bolts in a vertical
  column, spacing s; horizontal shelf carries the motor.
  - Service load W [N] acts down at the motor centre, horizontal offset
    e = shelf_d/2 from the wall plane (same lever as the cantilever model).
  - Overturning moment about the wall base:      M = W * e          [N*mm]
  - Resisted by a bolt couple; bottom bolt as pivot:  T_top = M / s  [N]
  - Direct shear shared by both bolts:            V = W / 2          [N] each
  Assumptions stated: rigid plate, bottom-bolt pivot, tension governs, no
  prying, no wall-plate bending, no bolt preload. First-order ESTIMATE.
"""

import math

SF = 2.0  # project safety_factor (bible 3.1)

# --- shelf geometry, composed from the SAME motor reasons the builder uses ---
def shelf(footprint, hole_spacing, edge_margin):
    d = max(footprint, hole_spacing + 2 * edge_margin)
    return {"shelf_d": d, "e": d / 2.0}   # e = lever to motor centre

MOTOR = {
    "NEMA17": shelf(42.3, 31.0,  6.0),
    "NEMA23": shelf(56.4, 47.14, 10.0),
}

# --- fastener data (lookups, the ISO-273 pattern: encoded judgment, not typed) ---
# Tensile stress area A_s [mm^2] per ISO 898-1; socket-head cap head dia [mm].
BOLT = {
    "M3": {"d": 3.0, "As": 5.03,  "head_dia": 5.5},
    "M4": {"d": 4.0, "As": 8.78,  "head_dia": 7.0},
    "M5": {"d": 5.0, "As": 14.2,  "head_dia": 8.5},
}
# Property-class yield [MPa]. 8.8 is the common structural default.
BOLT_CLASS_YIELD = {"4.8": 340.0, "8.8": 640.0, "10.9": 940.0, "12.9": 1100.0}

HEAD_GAP_MM = 2.0      # clearance between adjacent bolt heads
PITCH_FACTOR = 3.0     # min centre-to-centre >= 3 x nominal dia (access/overlap)


def overturning_moment(W, e):
    return W * e

def bolt_top_tension(M, s):
    return M / s

def bolt_shear_each(W, n_bolts=2):
    return W / n_bolts

def allow_bolt_tension_N(fastener, bolt_class="8.8", sf=SF):
    sa = BOLT_CLASS_YIELD[bolt_class] / sf
    return BOLT[fastener]["As"] * sa

def strength_min_spacing_mm(M, fastener, bolt_class="8.8", sf=SF):
    """Smallest spacing keeping top-bolt tension under allowable."""
    return M / allow_bolt_tension_N(fastener, bolt_class, sf)

def geometric_min_spacing_mm(fastener):
    """Smallest spacing that physically fits / leaves access."""
    b = BOLT[fastener]
    return max(PITCH_FACTOR * b["d"], b["head_dia"] + HEAD_GAP_MM)

def governing_min_spacing_mm(M, fastener, bolt_class="8.8", sf=SF):
    s_str = strength_min_spacing_mm(M, fastener, bolt_class, sf)
    s_geo = geometric_min_spacing_mm(fastener)
    if s_str > s_geo:
        return s_str, "strength", s_str, s_geo
    return s_geo, "geometry", s_str, s_geo

def crossover_load_N(e, fastener, bolt_class="8.8", sf=SF):
    """Service load at which strength_min just exceeds geometric_min
    (i.e. where deriving spacing from strength would START to matter)."""
    s_geo = geometric_min_spacing_mm(fastener)
    return allow_bolt_tension_N(fastener, bolt_class, sf) * s_geo / e


# ----------------------------- analysis report -----------------------------
DEMO_LOADS = {"light": 40.0, "moderate": 100.0, "heavy": 200.0}
WALL_FASTENER = "M4"     # the demo's wall bolts (M4 x 2 @ 30mm)
CURRENT_SPACING = 30.0   # the bible's STATED spacing

def report():
    print(f"Wall fastener {WALL_FASTENER}, class 8.8, SF {SF}, "
          f"current STATED spacing {CURRENT_SPACING:.0f} mm")
    T_allow = allow_bolt_tension_N(WALL_FASTENER)
    s_geo = geometric_min_spacing_mm(WALL_FASTENER)
    print(f"  allowable top-bolt tension = {T_allow:.0f} N ; "
          f"geometric min spacing = {s_geo:.1f} mm\n")
    print(f"  {'motor':<8}{'load':<10}{'M(Nmm)':>9}{'T_top@30':>10}"
          f"{'tens.util':>11}{'s_strength':>12}{'governs':>10}{'30mm ok?':>10}")
    for motor, g in MOTOR.items():
        for load, W in DEMO_LOADS.items():
            M = overturning_moment(W, g["e"])
            T = bolt_top_tension(M, CURRENT_SPACING)
            util = T / T_allow
            s_min, who, s_str, _ = governing_min_spacing_mm(M, WALL_FASTENER)
            ok = "YES" if CURRENT_SPACING >= s_min else "NO"
            print(f"  {motor:<8}{load:<10}{M:>9.0f}{T:>10.1f}"
                  f"{util:>10.1%}{s_str:>12.2f}{who:>10}{ok:>10}")
    print("\n  Crossover -- service load at which STRENGTH starts to govern "
          f"spacing (vs geometry):")
    for motor, g in MOTOR.items():
        Wc = crossover_load_N(g["e"], WALL_FASTENER)
        print(f"    {motor}: ~{Wc:.0f} N  (demo max is {max(DEMO_LOADS.values()):.0f} N)")


def selftests():
    ok = True
    # NEMA23 heavy hand-check: M = 200 * 33.57 = 6714 Nmm
    M = overturning_moment(200.0, MOTOR["NEMA23"]["e"])
    ok &= abs(M - 6714.0) < 1.0
    # T_allow(M4, 8.8) = 8.78 * 320 = 2809.6 N
    ok &= abs(allow_bolt_tension_N("M4") - 2809.6) < 1.0
    # strength min at NEMA23 heavy = 6714 / 2809.6 = 2.39 mm  (tiny -> not governing)
    ok &= abs(strength_min_spacing_mm(M, "M4") - 2.39) < 0.05
    # geometry governs for M4: max(3*4, 7+2) = max(12, 9) = 12 mm
    ok &= abs(geometric_min_spacing_mm("M4") - 12.0) < 0.01
    s_min, who, _, _ = governing_min_spacing_mm(M, "M4")
    ok &= (who == "geometry" and abs(s_min - 12.0) < 0.01)
    # crossover NEMA23/M4 ~ 2809.6 * 12 / 33.57 = 1004 N
    ok &= abs(crossover_load_N(MOTOR["NEMA23"]["e"], "M4") - 1004.0) < 5.0
    print(f"  self-tests: {'PASS' if ok else 'FAIL'}")
    return ok


if __name__ == "__main__":
    print("SELF-TESTS (hand-checked statics):")
    assert selftests(), "bolt-mechanics self-tests failed"
    print()
    report()
    print("""
CONCLUSION (the actionable result for a future chat)
----------------------------------------------------
At every demo load, the strength-required spacing is a few millimetres -- far
below the ~12 mm GEOMETRIC minimum. So wall-bolt spacing is GEOMETRY-driven,
not strength-driven, until the service load reaches ~1000 N (5x the demo max).

=> The bible's decision to keep wall-bolt spacing a STATED fact is CORRECT at
   these scales. Do NOT promote it to a derived/optimized value for the demo;
   that would derive a 2 mm spacing that doesn't physically fit. The honest
   derivation is governing = max(geometric_min, strength_min), and geometry wins.

WHAT IS worth porting in (cheap, high-value, non-geometry-moving):
  * the bolt-tension UTILISATION as a diagnostic in the trace / validator
    (e.g. "wall bolts at 8% tension utilisation") -- a real engineering number,
    and it makes the validator able to FAIL an under-strength fastener choice.
  * the crossover note, so IF a heavy/weak-fastener scenario ever appears, the
    system can refuse or re-derive spacing with verified math already in hand.
""")
