"""
overturning_moment.py  --  wall-bolt statics  (NO project imports, pure stdlib)

Purpose
-------
Pave the bible's PROMOTED §10 item: "structural derivation of wall-bolt
spacing ... from the motor's overturning moment (spacing chosen to keep bolt
tension under a limit)", named there as a SECOND optimize-within-reason
candidate alongside wall thickness.

Like calibrate_stress.py this is DELIBERATELY standalone: it re-derives the
statics from scratch so it can be RUN and TRUSTED in any container with no
kernel, no API key, and no dependency on rules.py / validate.py. It changes
no geometry and is not a pipeline stage -- it is a verified physics core plus
an integration recommendation for a future, verifiable session.

THE FINDING (run this file to see it)
-------------------------------------
For the demo's load regime the overturning moment is TINY relative to even
the smallest standard bolt's capacity. A naive "spacing = M / tension_limit"
derivation collapses to a sub-3mm spacing -- physically absurd for a plate
that must also host two bolts with edge margins. CONCLUSION: wall-bolt
spacing is governed by GEOMETRY / proportion (edge margins, plate stability),
NOT by bolt strength, for parts in this class. So:

  * Do NOT replace the stated `fixed` 30mm spacing with a strength derivation
    (the §10 idea as literally written produces nonsense here). Re-scope §10.
  * The moment model's REAL value is a VALIDATION CHECK with teeth: "are the
    chosen wall bolts adequate for the overturning moment at the stated
    spacing?" -- which the current validator does NOT test (it only checks the
    holes are present and open). `bolt_adequacy()` below is that check's core.
  * Optionally a bolt-size ADVISORY (smallest adequate standard bolt). This is
    a legitimate reason->consequence, but advisory, since geometry usually wins.

Honest first-order assumptions (stated, not FEA): motor weight is a point load
at the motor centre; lever = horizontal distance wall-plane -> motor centre,
taken as shelf_d/2 (same first-order lever as the cantilever wall model); the
two wall bolts act as a simple tension/compression couple of arm = spacing
(top bolt tension = M / spacing); bolt shear strength ~ 0.6 x tensile. A
refined model would add the motor CoM height/offset and bolt preload.
"""

import math

# --------------------------------------------------------------------------
# Reference data (grounded, stable engineering values).
# --------------------------------------------------------------------------
# ISO 898-1 tensile stress areas (mm^2), coarse pitch -- standard table values.
BOLT_AS = {"M3": 5.03, "M4": 8.78, "M5": 14.2}

# ISO 898-1 class 8.8, nominal dia <= 16mm (covers M3/M4/M5):
#   proof stress 580 MPa, yield 640 MPa, ultimate 800 MPa.
PROOF_MPA_8_8 = 580.0
SHEAR_FACTOR = 0.6   # shear strength ~ 0.6 * tensile (common design simplification)
SF = 2.0             # part safety_factor (bible 3.1 default)

# Demo geometry, composed from reasons (restated, no import).
# lever e = shelf_d/2; shelf_d = max(footprint, hole_spacing + 2*edge_margin).
SHELF_D = {"NEMA17": 43.0, "NEMA23": 67.14}
DESIGN_LOAD_N = {"light": 40.0, "moderate": 100.0, "heavy": 200.0}

# --------------------------------------------------------------------------
# The statics (pure functions -- the verified core a future chat wires in).
# --------------------------------------------------------------------------
def overturning_moment_Nmm(W_N, lever_mm):
    """Moment about the wall face from a point load W at horizontal lever."""
    return W_N * lever_mm

def top_bolt_tension_N(moment_Nmm, spacing_mm, n_bolts=2):
    """Tension in the most-loaded (top) bolt of a vertical column resisting
    `moment` as a couple. For 2 symmetric bolts: T = M / spacing. General
    n-in-a-line: T = M * c_max / sum(c_i^2); reduces to M/s for n=2."""
    if n_bolts == 2:
        return moment_Nmm / spacing_mm
    # general evenly-spaced column about its centroid
    half = (n_bolts - 1) / 2.0
    offsets = [(i - half) * (spacing_mm / (n_bolts - 1) * (n_bolts - 1)) for i in range(n_bolts)]
    # simpler: positions at multiples of pitch; pitch = spacing/(n-1) for total span = spacing
    pitch = spacing_mm / (n_bolts - 1)
    offsets = [(i - half) * pitch for i in range(n_bolts)]
    c_max = max(abs(o) for o in offsets)
    sum_c2 = sum(o * o for o in offsets)
    return moment_Nmm * c_max / sum_c2

def per_bolt_shear_N(W_N, n_bolts):
    return W_N / n_bolts

def proof_load_N(size, proof_mpa=PROOF_MPA_8_8):
    return BOLT_AS[size] * proof_mpa

def allowable_tension_N(size, sf=SF, proof_mpa=PROOF_MPA_8_8):
    return proof_load_N(size, proof_mpa) / sf

def allowable_shear_N(size, sf=SF, proof_mpa=PROOF_MPA_8_8):
    return SHEAR_FACTOR * proof_load_N(size, proof_mpa) / sf

def min_spacing_for_strength_mm(moment_Nmm, size, sf=SF):
    """The spacing a pure strength constraint would demand (T <= allowable).
    For the demo this comes out tiny -- that's the FINDING."""
    return moment_Nmm / allowable_tension_N(size, sf)

def bolt_adequacy(motor, load_case, spacing_mm, size, n_bolts=2, sf=SF):
    """The core a validate.py check (or a rules.py advisory) wraps.

    Returns a structured result naming every input reason and the binding
    ratio, in the spirit of a `driven_by` / `Check`. Self-contained on purpose;
    a future chat maps this onto the real Check dataclass without re-deriving
    any physics."""
    W = DESIGN_LOAD_N[load_case]
    lever = SHELF_D[motor] / 2.0
    M = overturning_moment_Nmm(W, lever)
    T = top_bolt_tension_N(M, spacing_mm, n_bolts)
    V = per_bolt_shear_N(W, n_bolts)
    Ft = allowable_tension_N(size, sf)
    Fv = allowable_shear_N(size, sf)
    tension_util = T / Ft
    shear_util = V / Fv
    combined = tension_util ** 2 + shear_util ** 2     # interaction <= 1
    return {
        "ok": combined <= 1.0,
        "reasons": {"motor": motor, "load_case": load_case,
                    "spacing_mm": spacing_mm, "bolt": size, "n_bolts": n_bolts,
                    "load_N": W, "lever_mm": lever, "safety_factor": sf},
        "moment_Nmm": M,
        "top_bolt_tension_N": T,
        "per_bolt_shear_N": V,
        "allowable_tension_N": Ft,
        "allowable_shear_N": Fv,
        "tension_util": tension_util,
        "shear_util": shear_util,
        "combined_util": combined,
        "limiting": "tension" if tension_util >= shear_util else "shear",
        "explanation": (
            f"{size} wall bolts at {spacing_mm:.0f}mm spacing resist a "
            f"{M:.0f} N*mm overturning moment ({load_case} load x "
            f"{lever:.1f}mm lever); top-bolt tension {T:.0f} N vs "
            f"{Ft:.0f} N allowable -> {combined*100:.1f}% utilized."),
    }

def smallest_adequate_bolt(motor, load_case, spacing_mm, n_bolts=2, sf=SF):
    for size in ("M3", "M4", "M5"):
        if bolt_adequacy(motor, load_case, spacing_mm, size, n_bolts, sf)["ok"]:
            return size
    return None


# --------------------------------------------------------------------------
# Self-test + finding demonstration.
# --------------------------------------------------------------------------
if __name__ == "__main__":
    print("SELF-TEST: hand-checked statics for NEMA23 / heavy / 30mm / M4")
    r = bolt_adequacy("NEMA23", "heavy", spacing_mm=30.0, size="M4")
    # M = 200 * 33.57 = 6714 N*mm; T = 6714/30 = 223.8 N
    # M4 proof load = 8.78*580 = 5092 N; allowable = 2546 N
    assert abs(r["moment_Nmm"] - 6714.0) < 1.0, r["moment_Nmm"]
    assert abs(r["top_bolt_tension_N"] - 223.8) < 0.5, r["top_bolt_tension_N"]
    assert abs(r["allowable_tension_N"] - 2546.2) < 1.0, r["allowable_tension_N"]
    print(f"  [PASS] M={r['moment_Nmm']:.0f} N*mm, T_top={r['top_bolt_tension_N']:.1f} N, "
          f"allowable={r['allowable_tension_N']:.0f} N, util={r['combined_util']*100:.1f}%\n")

    print("ADEQUACY ACROSS THE DEMO RANGE (stated 30mm spacing, M4 wall bolts):")
    print(f"  {'motor':<8}{'load':<10}{'moment':>10}{'T_top':>9}{'shear':>8}"
          f"{'util%':>8}{'ok':>5}")
    for motor in ("NEMA17", "NEMA23"):
        for lc in ("light", "moderate", "heavy"):
            r = bolt_adequacy(motor, lc, 30.0, "M4")
            print(f"  {motor:<8}{lc:<10}{r['moment_Nmm']:>10.0f}"
                  f"{r['top_bolt_tension_N']:>9.1f}{r['per_bolt_shear_N']:>8.1f}"
                  f"{r['combined_util']*100:>8.1f}{('Y' if r['ok'] else 'N'):>5}")

    print("\nTHE FINDING -- what would each constraint actually demand?")
    worst_M = bolt_adequacy("NEMA23", "heavy", 30.0, "M4")["moment_Nmm"]
    for size in ("M3", "M4", "M5"):
        s_strength = min_spacing_for_strength_mm(worst_M, size)
        print(f"  worst-case moment {worst_M:.0f} N*mm with {size}: a pure "
              f"strength rule would allow spacing down to {s_strength:.2f} mm")
    print("  -> strength demands a SUB-3mm spacing: absurd for a plate that")
    print("     must seat two bolts with edge margins. GEOMETRY governs, not")
    print("     strength. The smallest bolt that already passes at 30mm:")
    for motor in ("NEMA17", "NEMA23"):
        print(f"       {motor} / heavy: {smallest_adequate_bolt(motor, 'heavy', 30.0)}")

    print("\nINTEGRATION RECOMMENDATION (for a future verifiable session):")
    print("  1. KEEP wall-bolt spacing as a stated reason (do not derive from")
    print("     strength). Re-scope the §10 promotion accordingly.")
    print("  2. Wrap bolt_adequacy() as a NEW validate.py Check ('wall bolts")
    print("     adequate for overturning moment') -- gives the bolt pattern")
    print("     real teeth the present holes-open check lacks.")
    print("  3. Optionally expose smallest_adequate_bolt() as a rules.py")
    print("     advisory. Both are reason->consequence and trace cleanly.")
