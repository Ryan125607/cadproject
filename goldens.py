"""
goldens.py  --  THE NON-DRIFT GATE  (Phase A, post-Day-10).

THE GUARANTEE: a rule edit must never SILENTLY change a part that used to be
correct. If `rules.py` is touched and a locked design moves, this fails LOUDLY
in CI -- before anything reaches a machine, let alone a manufacturing partner.

WHY IT CAN BE PURE (the elegant part):
The whole thesis is that geometry is a CONSEQUENCE of the reasons. So the design
is fully identified by the provenance trace `rules.resolve()` produces -- and
that is PURE (no kernel, no AI). `contract.design_fingerprint` hashes that trace.
Therefore a frozen fingerprint is a kernel-INDEPENDENT identity of a locked part,
and it is identical in this container and on the user's Windows machine, as long
as `rules.py` is unchanged. The goldens below were captured from the real
`resolve()` (wall values 3.0 / 3.46 / 4.9 / 1.0 reproduce the bible's locked
numbers exactly), so this is a REAL regression gate, runnable right here.

RELATIONSHIP TO `calibrate_stress.py` (stated to avoid the duplication that crept
in between sessions -- see the two bolt modules): `calibrate_stress.py` is a
NARROW guard on the cantilever STRESS MODEL (it re-derives specific wall numbers
from first principles). THIS file is a HOLISTIC guard on the whole DESIGN IDENTITY
(every traced value + its reason, for each locked spec). Complementary, not
redundant: the former guards the physics, the latter guards the compiled part.

PURITY: imports only `rules` (pure) + `pipeline._driven_by` (a pure §3.6 shaper
whose module has no heavy top-level imports) + `contract`. No kernel, no key.

USAGE
  python3 goldens.py            # CHECK every locked spec against its golden (CI)
  python3 goldens.py --capture  # PRINT current fingerprints (to re-freeze after
                                 # an INTENTIONAL rule change -- eyes open, on the
                                 # machine, recorded in the bible)
"""

from __future__ import annotations

import sys

from rules import resolve
from pipeline import _driven_by
from contract import design_fingerprint


# ---------------------------------------------------------------------------
# The locked configurations whose designs must not drift. Each is a real §3.1
# spec; the build is the canonical demo bracket (motor face + M4x2@30 wall face).
# Add a row here whenever a part is "locked" in the bible.
# ---------------------------------------------------------------------------
def _spec(standard, method, material, load):
    return {
        "requirements": {"load_case": load, "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": standard, "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2, "spacing_mm": 30,
             "hardness": "required"},
        ],
        "process": {"method": method, "material": material},
    }


LOCKED_SPECS = {
    "nema17_pla_light":    _spec("NEMA17", "FDM", "PLA", "light"),
    "nema17_pla_moderate": _spec("NEMA17", "FDM", "PLA", "moderate"),
    "nema17_pla_heavy":    _spec("NEMA17", "FDM", "PLA", "heavy"),
    "nema23_alu_light":    _spec("NEMA23", "CNC", "aluminium", "light"),
}

# Frozen design fingerprints, captured from the real (pure) resolve(). DO NOT
# edit by hand. Re-freeze ONLY via `--capture` after an INTENTIONAL rules change,
# and record the reason in the bible DECISION LOG (so a moved part is always a
# decision, never an accident).
GOLDENS = {
    "nema17_pla_light":    "a6e9aa368e03dbac",   # wall 3.0  (floor, derived)
    "nema17_pla_moderate": "5f64b4e8fa790b40",   # wall 3.46 (optimized, stress-bound)
    "nema17_pla_heavy":    "e6640c478ef58b91",   # wall 4.9  (optimized, stress-bound)
    "nema23_alu_light":    "7e0b219a96b8d373",   # wall 1.0  (floor, derived)
}


def fingerprint_of(spec) -> str:
    """The kernel-free design fingerprint of a spec. PURE."""
    res = resolve(spec)
    if not res.ok():
        raise ValueError(f"spec did not resolve cleanly: unresolved={res.unresolved}")
    return design_fingerprint(_driven_by(res.values))


def capture() -> dict:
    """Current fingerprints for every locked spec (to re-freeze deliberately)."""
    return {name: fingerprint_of(spec) for name, spec in LOCKED_SPECS.items()}


def check() -> list:
    """Return the list of (name, golden, got) for any spec that DRIFTED. Empty
    list => all locked designs are byte-identical to their frozen identity."""
    drift = []
    for name, spec in LOCKED_SPECS.items():
        got = fingerprint_of(spec)
        if got != GOLDENS.get(name):
            drift.append((name, GOLDENS.get(name), got))
    return drift


# ===========================================================================
# CLI + self-test.
# ===========================================================================
if __name__ == "__main__":
    if "--capture" in sys.argv:
        print("# paste into GOLDENS after an INTENTIONAL rules change (record why):")
        for name, fp in capture().items():
            wall = resolve(LOCKED_SPECS[name]).values["wall_thickness_mm"].value
            print(f'    "{name}": "{fp}",   # wall={wall}')
        sys.exit(0)

    # 1) CHECK: every locked design matches its golden (the CI gate).
    drift = check()
    if drift:
        print("DESIGN DRIFT DETECTED -- a locked part changed:")
        for name, golden, got in drift:
            print(f"  {name}: golden {golden} != now {got}")
        print("If this change was INTENTIONAL, re-freeze with --capture and log it "
              "in the bible. Otherwise, a rule edit moved a locked part by accident.")
        sys.exit(1)

    # 2) TEETH: prove the gate actually catches a moved part. Mutate a locked
    #    spec's load (light->heavy) and confirm its fingerprint no longer matches
    #    the golden -- a real, in-container demonstration that drift is caught.
    moved = _spec("NEMA17", "FDM", "PLA", "heavy")          # not the 'light' golden
    assert fingerprint_of(moved) != GOLDENS["nema17_pla_light"], \
        "gate has no teeth: a changed design matched a different golden"
    # ...and a changed REASON with the same value also moves it (audit integrity):
    light = resolve(LOCKED_SPECS["nema17_pla_light"]).values
    rows = _driven_by(light)
    tampered = [dict(r) for r in rows]
    tampered[0] = dict(tampered[0],
                       driven_by=dict(tampered[0]["driven_by"], explanation="(reworded)"))
    assert design_fingerprint(tampered) != GOLDENS["nema17_pla_light"], \
        "explanation change must move the fingerprint (the why is part of the record)"

    # 3) determinism: two checks in a row agree.
    assert capture() == capture()

    print(f"goldens.py: all {len(LOCKED_SPECS)} locked designs match their frozen "
          "fingerprints. No drift.")
    for name in LOCKED_SPECS:
        print(f"  OK  {name}  {GOLDENS[name]}")
    print("  Gate has teeth (a moved part and a reworded reason both trip it). "
          "PURE / kernel-free -- runs identically here and on the user machine.")
