"""
plate_family.py  --  CATALOG FAMILY (PRODUCT SURFACE, real coverage):
VESA-pattern mounting plate.

STATUS (2026-07-14 strategic checkpoint): unlike fastener_family.py /
hex_nut_family.py, this IS real coverage for the confirmed buyer (a
custom-manufacturing service) -- a custom mounting/adapter plate is a
genuine order a fab shop gets. CONFORMANCE VALIDATION is the next work
against this family (design brief §4; see catalog_pipeline.py).

The design brief's third worked family ("a mounting plate is a good
low-topology choice"). A VESA hole pattern is a public, standards-defined
mounting interface (monitor/display mounting, VESA MIS-D/MIS-E) -- the same
"public standard, not proprietary catalog" sourcing rule Strategy 1 requires.
A new, independent family template: does NOT touch rules.py or
day3_bracket.py (Layer 1, machine-gated). Reuses rules.PROCESS_MATERIAL
(read-only import of the existing table) for the manufacturing min-wall floor
rather than re-deriving that judgment a second time -- the calibrate_stress.py
precedent for a DECLARED, narrow reuse, not a silent duplicate.

SOURCE + EDITION: VESA hole-pattern spacings per the VESA Flat Display
Mounting Interface (FDMI) Standard, Version 1, Rev. 1 (2006) -- MIS-D
(75/100mm) and MIS-E (200x100mm) sections. # VERIFY -- transcribed from
public reference sources (ergotron.com, networktechinc.com), not the primary
VESA document itself (not independently confirmed by the engineer). Hole
diameter (M4 clearance) is a simplification: VESA does not mandate one
uniform screw size across all pattern sizes in practice; # VERIFY. Buying the
primary VESA document is a business decision, not made here (2026-07-14).

Frame: the plate is centred on the origin in X-Y, thickness rises from Z=0 into
+Z; the four mounting holes pass straight through on axis Z.
"""

from __future__ import annotations

from math import isclose

from provenance import derived
from rules import ResolveResult, PROCESS_MATERIAL

# ===========================================================================
# 1. THE LOOKUP TABLES  --  VESA MIS-D / MIS-E hole patterns, # VERIFY.
# SOURCE: VESA FDMI Standard, Version 1, Rev. 1 (2006). EDITION beyond that
# not confirmed against the primary document (see module docstring).
# ===========================================================================
VESA = {
    "VESA75":      {"spacing_x_mm": 75.0,  "spacing_y_mm": 75.0,  "hole_dia_mm": 4.5},
    "VESA100":     {"spacing_x_mm": 100.0, "spacing_y_mm": 100.0, "hole_dia_mm": 4.5},
    "VESA200x100": {"spacing_x_mm": 200.0, "spacing_y_mm": 100.0, "hole_dia_mm": 4.5},
    "VESA200x200": {"spacing_x_mm": 200.0, "spacing_y_mm": 200.0, "hole_dia_mm": 4.5},
}

# Clearance border beyond the hole pattern to the plate edge. A local
# constant (not rules.EDGE_MARGIN_FACTOR -- that rule is specifically "2x
# fastener nominal diameter" for a bolt-edge relationship; this is a plate-edge
# relationship to the PATTERN, a different reason). # VERIFY.
EDGE_MARGIN_MM = 12.0


# ===========================================================================
# 2. resolve_plate()  --  reasons -> numbers, same discipline as rules.resolve.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    pattern = spec.get("pattern")
    if pattern is not None and not isinstance(pattern, dict):
        raise TypeError("spec['pattern'] must be a dict")


def resolve_plate(spec) -> ResolveResult:
    """spec = {"pattern": {"standard": "VESA100", "hardness": "fixed"},
               "process": {"method": "FDM", "material": "PLA"}}
    -> ResolveResult, same shape rules.resolve() produces."""
    _check_spec_shape(spec)
    values, unresolved = {}, []

    pattern = spec.get("pattern") or {}
    standard = pattern.get("standard")
    if standard is not None:
        t = VESA.get(standard)
        if t is None:
            unresolved.append(("pattern_standard", standard))
        else:
            values["spacing_x_mm"] = derived(
                t["spacing_x_mm"], "mm", "interface", standard,
                f"horizontal hole spacing dictated by {standard}")
            values["spacing_y_mm"] = derived(
                t["spacing_y_mm"], "mm", "interface", standard,
                f"vertical hole spacing dictated by {standard}")
            values["hole_dia_mm"] = derived(
                t["hole_dia_mm"], "mm", "interface", standard,
                f"mounting-screw clearance hole dictated by {standard}")
            values["edge_margin_mm"] = derived(
                EDGE_MARGIN_MM, "mm", "requirement", "plate_edge_margin",
                f"{EDGE_MARGIN_MM:g}mm clearance border beyond the {standard} pattern")

    proc = spec.get("process") or {}
    method, material = proc.get("method"), proc.get("material")
    if method is not None and material is not None:
        pm = PROCESS_MATERIAL.get((method, material))
        if pm is None:
            unresolved.append(("process_material", f"{method}+{material}"))
        else:
            values["thickness_mm"] = derived(
                pm["min_wall_mm"], "mm", "process", f"{method}_{material}",
                f"minimum wall for {material} on {method} governs plate thickness "
                "(no load case modelled for a flat mounting plate; the "
                "manufacturing floor governs)")

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 3. build_plate()  --  numbers -> solid. NO dimension literals.
# ===========================================================================
NEEDED = ["spacing_x_mm", "spacing_y_mm", "hole_dia_mm", "edge_margin_mm", "thickness_mm"]


class PlateRefused(Exception):
    """Raised instead of building a wrong part when the spec can't be honoured."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise PlateRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def build_plate(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    from build123d import BuildPart, Box, Cylinder, Locations, Mode

    res = resolve_plate(spec)
    if not res.ok():
        raise PlateRefused(
            "spec names reasons this layer can't honour: " + ", ".join(
                f"{kind}={ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    sx, sy = V["spacing_x_mm"], V["spacing_y_mm"]
    hd, margin, t = V["hole_dia_mm"], V["edge_margin_mm"], V["thickness_mm"]
    plate_w = sx + 2 * margin
    plate_h = sy + 2 * margin
    overshoot = t + 4

    with BuildPart() as bp:
        with Locations((0, 0, t / 2)):
            Box(plate_w, plate_h, t)
        hole_xy = [(hx * sx / 2, hy * sy / 2) for hx in (-1, 1) for hy in (-1, 1)]
        with Locations(*[(x, y, t / 2) for x, y in hole_xy]):
            Cylinder(hd / 2, overshoot, mode=Mode.SUBTRACT)

    layout = {"plate_w": plate_w, "plate_h": plate_h, "thickness_mm": t, "hole_xy": hole_xy}
    return bp.part, res.values, layout


# ===========================================================================
# Self-tests -- run directly:  py -3.12 plate_family.py
# ===========================================================================
if __name__ == "__main__":
    def close(a, b):
        return isclose(a, b, rel_tol=0, abs_tol=1e-9)

    spec = {"pattern": {"standard": "VESA75", "hardness": "fixed"},
            "process": {"method": "FDM", "material": "PLA"}}
    res = resolve_plate(spec)
    assert res.ok()
    r = res.values
    assert close(r["spacing_x_mm"].value, 75.0)
    assert close(r["spacing_y_mm"].value, 75.0)
    assert close(r["hole_dia_mm"].value, 4.5)
    assert close(r["thickness_mm"].value, 3.0)             # FDM/PLA floor, from rules.py
    assert r["thickness_mm"].driven_by.source_id == "FDM_PLA"

    # --- unknown pattern is surfaced, never guessed ---------------------------
    bad = resolve_plate({"pattern": {"standard": "VESA999"}})
    assert not bad.ok()
    assert ("pattern_standard", "VESA999") in bad.unresolved

    # --- unknown process/material is surfaced ---------------------------------
    badp = resolve_plate({"pattern": {"standard": "VESA75"},
                          "process": {"method": "FDM", "material": "ABS"}})
    assert ("process_material", "FDM+ABS") in badp.unresolved

    # --- THE RECOMPUTE: VESA75 -> VESA100, numbers AND provenance follow ------
    spec2 = {"pattern": {"standard": "VESA100", "hardness": "fixed"},
             "process": {"method": "FDM", "material": "PLA"}}
    r2 = resolve_plate(spec2).values
    assert close(r2["spacing_x_mm"].value, 100.0)
    assert r2["spacing_x_mm"].driven_by.source_id == "VESA100"
    assert close(r2["thickness_mm"].value, 3.0)            # process unchanged -> held

    # --- build123d gate: two different correct parts from changed reasons ----
    partA, valsA, layoutA = build_plate(spec)
    partB, valsB, layoutB = build_plate(spec2)
    assert partA.volume > 0 and partB.volume > 0
    assert not close(partA.volume, partB.volume)
    assert len(partA.solids()) == 1 and len(partB.solids()) == 1
    bbA, bbB = partA.bounding_box(), partB.bounding_box()
    assert isclose(bbA.size.X, 75.0 + 24.0, abs_tol=1e-6)  # VESA75 + 2*12 margin
    assert isclose(bbB.size.X, 100.0 + 24.0, abs_tol=1e-6) # VESA100 + 2*12 margin
    assert isclose(bbA.size.Z, 3.0, abs_tol=1e-6)

    # --- a rectangular (non-square) pattern builds a rectangular plate --------
    spec3 = {"pattern": {"standard": "VESA200x100"},
             "process": {"method": "CNC", "material": "aluminium"}}
    partC, valsC, layoutC = build_plate(spec3)
    bbC = partC.bounding_box()
    assert isclose(bbC.size.X, 200.0 + 24.0, abs_tol=1e-6)
    assert isclose(bbC.size.Y, 100.0 + 24.0, abs_tol=1e-6)
    assert not isclose(bbC.size.X, bbC.size.Y)             # genuinely rectangular

    # --- refusal: an unbuildable spec raises PlateRefused, not a crash --------
    try:
        build_plate({"pattern": {"standard": "VESA999"}})
        raise AssertionError("expected PlateRefused for an unknown pattern")
    except PlateRefused:
        pass

    print("plate_family.py self-tests passed (VESA table; refuse-not-invent; "
          "VESA75->VESA100 recompute genuinely changes plate geometry; "
          "rectangular patterns build rectangular plates).")
