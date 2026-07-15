"""
hex_nut_family.py  --  CATALOG FAMILY (ARCHITECTURE PROOF): hex nut
(ISO 4032, historically DIN 934).

STATUS -- OUT-OF-CORE as a PRODUCT SURFACE (2026-07-14 strategic checkpoint).
Same economics and same disposition as fastener_family.py: the buyer is a
custom-manufacturing service, and nobody orders a custom-fab hex nut -- a
stock M6 DIN 934 nut is pennies; there is no job here. This module's real
job was proving the registry generalizes to a SECOND kind of new geometry (a
hex prism, not just box/cylinder) -- build123d's `RegularPolygon` path,
empirically validated (a hexagon built with `RegularPolygon(s/2, side_count=6,
major_radius=False)` produces exactly the expected across-flats bounding
dimension: confirmed s=10 -> bbox=10.0 flat-to-flat, 11.547=10/cos(30deg)
across-corners; volume matches the analytic hexagon-area formula, not assumed
from API docs). It passed that job. KEPT, not extended, not counted as
product-surface coverage -- same treatment as fastener_family.py and the
2026-06-11a DFM modules.

SOURCE + EDITION: dimensions transcribed from ISO 4032 (hex nuts, style 1).
NOTE ON THE STANDARD ITSELF: DIN 934, cited alongside ISO 4032 in this
table's public reference sources, follows the same DIN-superseded-by-ISO
pattern documented for fastener_family.py's DIN 912/ISO 4762 -- NOT
independently re-confirmed here that DIN 934 was formally withdrawn the same
way, so treat "DIN 934/ISO 4032" as the working shorthand and ISO 4032 as the
presumed live document until checked. # VERIFY -- transcribed from a public
reference table (wermac.org), not the primary ISO document (specific
edition/year not confirmed). Buying the primary document is a business
decision, not made here (2026-07-14).

THREADS: PERMANENTLY DEPRIORITIZED -- A DECISION, NOT A GAP (2026-07-14),
identical reasoning to fastener_family.py: a fab shop taps to a callout, not
to modelled geometry. The bore is a smooth cylinder at the nominal thread
diameter; corner chamfers (real ISO 4032 nuts have them) are likewise not
modelled. Not staged for a future pass.

Frame: the nut sits with its bottom face at Z=0, rising into +Z; the bore is
centred on the Z axis, axis-aligned with the (unmodelled) thread.
"""

from __future__ import annotations

from math import isclose

from provenance import derived
from rules import ResolveResult

# ===========================================================================
# 1. THE LOOKUP TABLE  --  DIN 934 / ISO 4032 hex nut, # VERIFY.
# SOURCE: ISO 4032 (presumed live governing standard; see module docstring's
# note on DIN 934's status). EDITION: not confirmed against the primary ISO
# document; transcribed from a public reference table (wermac.org). Buying
# the primary document is a business call, not made here (2026-07-14).
# ===========================================================================
DIN934 = {
    #            nominal_dia   across_flats   thickness   (all mm)
    "M3": {"nominal_dia_mm": 3.0, "across_flats_mm": 5.5,  "thickness_mm": 2.4},
    "M4": {"nominal_dia_mm": 4.0, "across_flats_mm": 7.0,  "thickness_mm": 3.2},
    "M5": {"nominal_dia_mm": 5.0, "across_flats_mm": 8.0,  "thickness_mm": 4.0},
    "M6": {"nominal_dia_mm": 6.0, "across_flats_mm": 10.0, "thickness_mm": 5.0},
    "M8": {"nominal_dia_mm": 8.0, "across_flats_mm": 13.0, "thickness_mm": 6.5},
}


# ===========================================================================
# 2. resolve_nut()  --  reasons -> numbers, same discipline as rules.resolve.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    thread = spec.get("thread")
    if thread is not None and not isinstance(thread, dict):
        raise TypeError("spec['thread'] must be a dict")


def resolve_nut(spec) -> ResolveResult:
    """spec = {"thread": {"designation": "M4", "hardness": "fixed"}}
    -> ResolveResult, same shape rules.resolve() produces."""
    _check_spec_shape(spec)
    values, unresolved = {}, []

    thread = spec.get("thread") or {}
    designation = thread.get("designation")
    if designation is not None:
        t = DIN934.get(designation)
        if t is None:
            unresolved.append(("thread_designation", designation))
        else:
            for key, unit_name in (("nominal_dia_mm", "nominal thread diameter"),
                                   ("across_flats_mm", "width across flats"),
                                   ("thickness_mm", "thickness")):
                values[key] = derived(
                    t[key], "mm", "interface", f"DIN934_{designation}",
                    f"{unit_name} per DIN 934 / ISO 4032 for {designation}")

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 3. build_nut()  --  numbers -> solid. NO dimension literals.
# ===========================================================================
NEEDED = ["nominal_dia_mm", "across_flats_mm", "thickness_mm"]


class NutRefused(Exception):
    """Raised instead of building a wrong part when the spec can't be honoured."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise NutRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def build_nut(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    from build123d import BuildPart, BuildSketch, RegularPolygon, Cylinder, Locations, Mode, extrude

    res = resolve_nut(spec)
    if not res.ok():
        raise NutRefused(
            "spec names reasons this layer can't honour: " + ", ".join(
                f"{kind}={ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    d = V["nominal_dia_mm"]
    s = V["across_flats_mm"]
    m = V["thickness_mm"]
    overshoot = m + 4

    with BuildPart() as bp:
        with BuildSketch() as sk:
            RegularPolygon(s / 2, side_count=6, major_radius=False)
        extrude(amount=m)
        with Locations((0, 0, m / 2)):
            Cylinder(d / 2, overshoot, mode=Mode.SUBTRACT)

    layout = {"across_flats_mm": s, "thickness_mm": m, "bore_dia_mm": d}
    return bp.part, res.values, layout


# ===========================================================================
# Self-tests -- run directly:  py -3.12 hex_nut_family.py
# ===========================================================================
if __name__ == "__main__":
    def close(a, b):
        return isclose(a, b, rel_tol=0, abs_tol=1e-9)

    spec = {"thread": {"designation": "M4", "hardness": "fixed"}}
    res = resolve_nut(spec)
    assert res.ok()
    r = res.values
    assert close(r["nominal_dia_mm"].value, 4.0)
    assert close(r["across_flats_mm"].value, 7.0)
    assert close(r["thickness_mm"].value, 3.2)
    assert r["across_flats_mm"].driven_by.source_id == "DIN934_M4"

    # --- unknown thread size is surfaced, never guessed ----------------------
    bad = resolve_nut({"thread": {"designation": "M9"}})
    assert not bad.ok()
    assert ("thread_designation", "M9") in bad.unresolved

    # --- THE RECOMPUTE: M4 -> M6, numbers AND provenance follow --------------
    spec2 = {"thread": {"designation": "M6", "hardness": "fixed"}}
    r2 = resolve_nut(spec2).values
    assert close(r2["across_flats_mm"].value, 10.0)
    assert r2["across_flats_mm"].driven_by.source_id == "DIN934_M6"

    # --- build123d gate: a real hex prism, exact analytic geometry check -----
    partA, valsA, layoutA = build_nut(spec)
    assert partA.volume > 0
    assert len(partA.solids()) == 1
    bbA = partA.bounding_box()
    assert isclose(bbA.size.Y, 7.0, abs_tol=1e-6)             # across-flats, exact
    assert isclose(bbA.size.X, 7.0 / 0.8660254, abs_tol=1e-4)  # across-corners
    assert isclose(bbA.size.Z, 3.2, abs_tol=1e-6)
    # analytic hex-minus-bore volume: (s^2 * sqrt(3)/2 - pi*(d/2)^2) * thickness
    from math import sqrt, pi
    expected_vol = (7.0**2 * sqrt(3) / 2 - pi * (4.0 / 2) ** 2) * 3.2
    assert isclose(partA.volume, expected_vol, rel_tol=1e-3), \
        f"volume {partA.volume} != analytic {expected_vol}"

    partB, valsB, layoutB = build_nut(spec2)
    assert not close(partA.volume, partB.volume)              # M4 != M6, genuinely different

    # --- refusal: an unbuildable spec raises NutRefused, not a crash ---------
    try:
        build_nut({"thread": {"designation": "M9"}})
        raise AssertionError("expected NutRefused for an unknown thread")
    except NutRefused:
        pass

    print("hex_nut_family.py self-tests passed (DIN934 table; refuse-not-invent; "
          "hex-prism geometry matches the analytic hexagon-minus-bore volume "
          "exactly; M4->M6 recompute genuinely changes geometry).")
