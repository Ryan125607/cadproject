"""
calibrate_stress.py  --  # VERIFY calibration / decision tool  (NO project imports)

Purpose
-------
Retire the most-carried debt in the bible: lock the `# VERIFY` numbers
(material yields + design loads) that drive the optimize-within-reason wall.

This file is DELIBERATELY standalone. It re-implements the documented
cantilever model from scratch (bible DECISION LOG: sigma = 6*W*L/(b*t**2))
so it can be RUN and TRUSTED in any container with no kernel, no API key,
and no dependency on rules.py being correct. It changes NO geometry and is
not a pipeline stage -- it is the basis document for a one-line rules.py edit.

What it answers
---------------
1. Do candidate (yield, load) numbers REPRODUCE the bible's locked walls
   (NEMA17/PLA 3.46 mod, 4.90 heavy; NEMA23/alu 2.11 heavy)?  -> self-test.
2. Does LIGHT load still sit on the manufacturing FLOOR for both demo
   materials?  -> this is what keeps every locked light-load part
   byte-identical. If a candidate breaks this, REJECT it.
3. How sensitive is the story to the honest-but-debatable PLA yield?
   -> sweep, so the ME locks a value with eyes open.
"""

import math

# --------------------------------------------------------------------------
# Constants composed from reasons (mirroring the documented rules layer).
# These are NOT new decisions -- they are the locked geometry the builder
# already uses, restated here so this tool needs no project import.
# --------------------------------------------------------------------------
SF = 2.0  # safety_factor, bible 3.1 default

# Motor face -> shelf geometry. shelf_d = max(footprint, hole_spacing + 2*edge_margin)
# edge_margin = 2 * bolt nominal (M3->6, M5->10). L = shelf_d/2 (lever to motor
# centre, point load), b = shelf_d (full plate width). Bible DECISION LOG.
def shelf(footprint, hole_spacing, edge_margin):
    d = max(footprint, hole_spacing + 2 * edge_margin)
    return {"shelf_d": d, "L": d / 2.0, "b": d}

MOTOR = {
    "NEMA17": shelf(footprint=42.3, hole_spacing=31.0,  edge_margin=6.0),   # M3 bolts
    "NEMA23": shelf(footprint=56.4, hole_spacing=47.14, edge_margin=10.0),  # M5 bolts
}

# Manufacturing floor (min_wall) per process+material. Bible 3.3 / Day-3.
FLOOR = {
    ("FDM", "PLA"):       3.0,
    ("CNC", "aluminium"): 1.0,
}

# --------------------------------------------------------------------------
# The cantilever model (pure functions -- the exact shape rules.py shares
# with validate.py). Units: W [N], L,b,t [mm]  ->  sigma [MPa] (= N/mm^2).
# Honest assumptions: point load at motor centre, fixed root at the joint,
# full plate width, no fillet stress-concentration, no wall-plate bending.
# First-order ESTIMATE, not FEA.
# --------------------------------------------------------------------------
def cantilever_stress_mpa(W, L, b, t):
    return 6.0 * W * L / (b * t * t)

def min_thickness_for_stress_mm(W, L, b, sigma_allow):
    return math.sqrt(6.0 * W * L / (b * sigma_allow))

def allowable_stress_mpa(yield_mpa, sf=SF):
    return yield_mpa / sf

def resolve_wall(motor, W, yield_mpa, floor):
    """Return the wall the optimizer would choose and which fence bound it."""
    g = MOTOR[motor]
    sa = allowable_stress_mpa(yield_mpa)
    t_stress = min_thickness_for_stress_mm(W, g["L"], g["b"], sa)
    if t_stress > floor:
        wall, role, bound_by = t_stress, "optimized", "stress <= yield/SF"
    else:
        wall, role, bound_by = floor, "derived", None
    sigma_at_wall = cantilever_stress_mpa(W, g["L"], g["b"], wall)
    return {
        "wall": wall, "role": role, "bound_by": bound_by,
        "t_stress": t_stress, "floor": floor,
        "sigma_allow": sa, "sigma_at_wall": sigma_at_wall,
    }


# --------------------------------------------------------------------------
# Candidate value sets to compare. Each is a full (yields + loads) proposal.
# --------------------------------------------------------------------------
CANDIDATES = {
    "bible_as_recorded": {
        "yield": {"PLA": 50.0, "aluminium": 270.0},
        "load":  {"light": 40.0, "moderate": 100.0, "heavy": 200.0},
        "note":  "the current # VERIFY values; PLA at best-case in-plane strength",
    },
    "conservative_PLA": {
        "yield": {"PLA": 40.0, "aluminium": 270.0},
        "load":  {"light": 40.0, "moderate": 100.0, "heavy": 200.0},
        "note":  "PLA knocked down ~20% for FDM anisotropy / interlayer loading",
    },
    "honest_FDM_floor": {
        "yield": {"PLA": 35.0, "aluminium": 270.0},
        "load":  {"light": 40.0, "moderate": 100.0, "heavy": 200.0},
        "note":  "PLA design yield acknowledging weak-axis bending of printed walls",
    },
}

# Which (motor, process, material) pairings the demo actually exercises.
DEMO_PARTS = [
    ("NEMA17", "FDM", "PLA"),
    ("NEMA23", "CNC", "aluminium"),
]

# The bible's locked walls, to self-test the model against.
LOCKED = {
    ("NEMA17", "PLA", "moderate"): 3.46,
    ("NEMA17", "PLA", "heavy"):    4.90,
    ("NEMA23", "aluminium", "heavy"): 2.11,
    ("NEMA17", "PLA", "light"):    3.00,   # floor (derived)
    ("NEMA23", "aluminium", "light"): 1.00,  # floor (derived)
}


def report(candidate_key):
    c = CANDIDATES[candidate_key]
    print(f"\n=== candidate: {candidate_key} ===")
    print(f"    {c['note']}")
    print(f"    yields: {c['yield']}   loads(N): {c['load']}")
    print(f"    {'motor/mat':<18}{'load':<10}{'t_stress':>9}{'floor':>7}"
          f"{'wall':>8}{'role':>11}{'sigma@wall':>12}")
    light_on_floor_ok = True
    for motor, proc, mat in DEMO_PARTS:
        floor = FLOOR[(proc, mat)]
        for load_name, W in c["load"].items():
            r = resolve_wall(motor, W, c["yield"][mat], floor)
            flag = ""
            key = (motor, mat, load_name)
            if key in LOCKED:
                flag = " OK" if abs(r["wall"] - LOCKED[key]) < 0.01 else f" != {LOCKED[key]}"
            if load_name == "light" and r["role"] != "derived":
                light_on_floor_ok = False
                flag += "  <-- LIGHT LEFT THE FLOOR (rejects candidate)"
            print(f"    {motor+'/'+mat:<18}{load_name:<10}{r['t_stress']:>9.3f}"
                  f"{r['floor']:>7.2f}{r['wall']:>8.2f}{r['role']:>11}"
                  f"{r['sigma_at_wall']:>12.2f}{flag}")
    print(f"    light-load stays on floor (locked geometry preserved): "
          f"{'YES' if light_on_floor_ok else 'NO -- REJECT'}")
    return light_on_floor_ok


def selftest_reproduces_bible():
    """The recorded candidate must reproduce every locked wall, or the model
    (or the recorded numbers) is wrong. This is the in-container gate."""
    c = CANDIDATES["bible_as_recorded"]
    ok = True
    for (motor, mat, load_name), expected in LOCKED.items():
        proc = "FDM" if mat == "PLA" else "CNC"
        floor = FLOOR[(proc, mat)]
        r = resolve_wall(motor, c["load"][load_name], c["yield"][mat], floor)
        good = abs(r["wall"] - expected) < 0.01
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {motor}/{mat}/{load_name}: "
              f"got {r['wall']:.2f}, expected {expected:.2f} ({r['role']})")
    return ok


if __name__ == "__main__":
    print("SELF-TEST: does the model reproduce the bible's locked walls?")
    assert selftest_reproduces_bible(), "model does NOT reproduce locked numbers"
    print("  -> all locked walls reproduced. Model is faithful.\n")

    print("CANDIDATE COMPARISON (sensitivity to the debatable PLA yield):")
    for k in CANDIDATES:
        report(k)

    print("\nNOTE: lowering PLA yield only raises moderate/heavy walls (more")
    print("conservative) and never disturbs light-load geometry, as long as")
    print("the light-load column reads 'derived'. Aluminium and all loads are")
    print("the engineer's to lock; this tool just shows the consequences.")
