"""
shaft_collar_family.py  --  CATALOG FAMILY (PRODUCT SURFACE, real coverage):
shaft collar.

STATUS (2026-07-14 strategic checkpoint): real coverage for the confirmed
buyer (a custom-manufacturing service) -- a custom shaft collar (nonstandard
bore, keyway, material) is a genuine fab-shop order, unlike the
fastener/hex_nut architecture-proof families. CONFORMANCE VALIDATION is the
next work against this family, third in order after bracket and plate
(design brief §4; see catalog_pipeline.py).

A round, bore-mounted catalog part -- axially locks a component on a rotating
shaft. Independent of rules.py/day3_bracket.py, same discipline as every
other family template here.

SOURCE + EDITION -- DELIBERATELY WEAKER THAN EVERY OTHER TABLE IN THIS
LAYER, FLAGGED EXPLICITLY SO IT DOESN'T SET THE PATTERN: shaft collars are
NOT governed by one tight ISO/DIN dimensional standard the way metric
fasteners or VESA are -- they are vendor-catalog items (Ruland, Climax,
Ondrives, ...) with roughly-converged typical proportions, not one
authoritative source or edition to cite. The values below are
REPRESENTATIVE of the category (bore->OD->width ratios seen across real
vendor lines), not a transcription of a named standard's table. Treat these
as less firm than the fastener/nut/VESA tables until cross-checked against a
specific vendor's real catalog -- and since this family gets real product
investment (conformance, above), that cross-check matters more here than for
the deprioritized architecture-proof families.

GEOMETRY SIMPLIFICATION (stated honestly, NOT yet reframed as a permanent
decision -- unlike fastener/nut threads, this is a real, not-yet-built
FEATURE for a product-surface family, not a manufacturing-callout detail):
only the collar BODY (a bore through an OD cylinder) is modelled. The
clamping mechanism -- a radial tapped hole + set screw, or a split + clamp
screw for a split-style collar -- is NOT modelled as geometry in this
version; `set_screw_size` is recorded as a real, editable, provenance-bearing
dimension with no corresponding geometric feature yet.

Frame: the collar sits with its bottom face at Z=0, rising into +Z; the bore
is centred on the Z axis.
"""

from __future__ import annotations

from math import isclose

from provenance import derived
from rules import ResolveResult

# ===========================================================================
# 1. THE LOOKUP TABLE  --  representative shaft-collar proportions, # VERIFY.
# ===========================================================================
COLLAR = {
    #              bore   outer_dia   width   set_screw   (mm except set_screw)
    "BORE5":  {"bore_mm": 5.0,  "outer_dia_mm": 12.7, "width_mm": 4.8, "set_screw": "M3"},
    "BORE6":  {"bore_mm": 6.0,  "outer_dia_mm": 14.3, "width_mm": 4.8, "set_screw": "M3"},
    "BORE8":  {"bore_mm": 8.0,  "outer_dia_mm": 20.0, "width_mm": 5.5, "set_screw": "M4"},
    "BORE10": {"bore_mm": 10.0, "outer_dia_mm": 25.0, "width_mm": 6.0, "set_screw": "M4"},
    "BORE12": {"bore_mm": 12.0, "outer_dia_mm": 25.0, "width_mm": 6.0, "set_screw": "M5"},
}


# ===========================================================================
# 2. resolve_collar()  --  reasons -> numbers, same discipline as rules.resolve.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    bore = spec.get("bore")
    if bore is not None and not isinstance(bore, dict):
        raise TypeError("spec['bore'] must be a dict")


def resolve_collar(spec) -> ResolveResult:
    """spec = {"bore": {"designation": "BORE8", "hardness": "fixed"}}
    -> ResolveResult, same shape rules.resolve() produces."""
    _check_spec_shape(spec)
    values, unresolved = {}, []

    bore = spec.get("bore") or {}
    designation = bore.get("designation")
    if designation is not None:
        t = COLLAR.get(designation)
        if t is None:
            unresolved.append(("bore_designation", designation))
        else:
            for key, unit_name in (("bore_mm", "bore diameter"),
                                   ("outer_dia_mm", "outer diameter"),
                                   ("width_mm", "width")):
                values[key] = derived(
                    t[key], "mm", "interface", designation,
                    f"{unit_name}, representative of the {designation} shaft-collar class")

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 3. build_collar()  --  numbers -> solid. NO dimension literals.
# ===========================================================================
NEEDED = ["bore_mm", "outer_dia_mm", "width_mm"]


class CollarRefused(Exception):
    """Raised instead of building a wrong part when the spec can't be honoured."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise CollarRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def build_collar(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    from build123d import BuildPart, Cylinder, Locations, Mode

    res = resolve_collar(spec)
    if not res.ok():
        raise CollarRefused(
            "spec names reasons this layer can't honour: " + ", ".join(
                f"{kind}={ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    bore = V["bore_mm"]
    od = V["outer_dia_mm"]
    w = V["width_mm"]
    overshoot = w + 4

    with BuildPart() as bp:
        with Locations((0, 0, w / 2)):
            Cylinder(od / 2, w)
        with Locations((0, 0, w / 2)):
            Cylinder(bore / 2, overshoot, mode=Mode.SUBTRACT)

    layout = {"bore_mm": bore, "outer_dia_mm": od, "width_mm": w}
    return bp.part, res.values, layout


# ===========================================================================
# 4. CONFORMANCE VALIDATION  (design brief §4; 2026-07-14 checkpoint, next-work
#    #3 of bracket->plate->shaft_collar). Same two claims and same reuse
#    discipline as plate_family.check_plate_conformance -- see its comment
#    for the full rationale; not repeated here. Checks the collar BODY only
#    (bore/OD/width), consistent with the module's own stated geometry
#    simplification (no set-screw hole modelled yet).
# ===========================================================================
def _expected_collar(values):
    g = {k: values[k].value for k in values}
    return dict(bore=g["bore_mm"], od=g["outer_dia_mm"], w=g["width_mm"])


def check_collar_conformance(part, spec):
    """(part, spec) -> validate.Report."""
    from validate import Report, _material_at, _ring_all_material
    from math import isclose as _isclose, pi

    rep = Report()
    res = resolve_collar(spec)
    rep.add("reasons resolved", res.ok(),
            "every reason the spec names must be understood",
            "all reasons resolved" if res.ok()
            else "unresolved: " + ", ".join(f"{k}={v}" for k, v in res.unresolved))
    if not res.ok():
        return rep

    E = _expected_collar(res.values)
    bore, od, w = E["bore"], E["od"], E["w"]

    # (a)+(b): overall extents match the CURRENT reasons' composition.
    bb = part.bounding_box()
    got = (bb.size.X, bb.size.Y, bb.size.Z)
    want = (od, od, w)
    bbox_ok = all(_isclose(a, b, abs_tol=0.05) for a, b in zip(got, want))
    rep.add("bounding box matches reasons", bbox_ok,
            "collar OD/width is a direct reading of the bore-class table",
            f"got {tuple(round(v,2) for v in got)} vs want {tuple(round(v,2) for v in want)} mm")

    # (a)+(b): no missing/extra material -- real volume vs reason-derived.
    expected_vol = (pi * (od / 2) ** 2 - pi * (bore / 2) ** 2) * w
    actual_vol = part.volume
    vol_ok = _isclose(expected_vol, actual_vol, rel_tol=2e-3)
    rep.add("no missing material (volume)", vol_ok,
            "the annulus volume must equal what the reasons add up to",
            f"expected {expected_vol:.1f} vs actual {actual_vol:.1f} mm^3 "
            f"(diff {abs(expected_vol - actual_vol):.2f})")

    # (a)+(b): the bore is genuinely open, and the wall around it is intact.
    bore_open = _material_at(part, (0, 0, w / 2)) < 1e-4
    rep.add("bore is open", bore_open,
            f"bore diameter {bore:.2f}mm must actually be cut through",
            "void at the bore centre" if bore_open else "material found where the bore should be")
    ring = _ring_all_material(part, 0, 0, bore / 2, "xy", w / 2)
    wall_ok = ring is not None and ring > 0.05
    rep.add("wall intact around the bore", wall_ok,
            f"OD {od:.2f}mm must leave real wall thickness around the {bore:.2f}mm bore",
            f"ring probe found material {ring}" if ring is not None else "ring probe found nothing")

    return rep


# ===========================================================================
# Self-tests -- run directly:  py -3.12 shaft_collar_family.py
# ===========================================================================
if __name__ == "__main__":
    from math import pi

    def close(a, b):
        return isclose(a, b, rel_tol=0, abs_tol=1e-9)

    spec = {"bore": {"designation": "BORE8", "hardness": "fixed"}}
    res = resolve_collar(spec)
    assert res.ok()
    r = res.values
    assert close(r["bore_mm"].value, 8.0)
    assert close(r["outer_dia_mm"].value, 20.0)
    assert close(r["width_mm"].value, 5.5)
    assert r["bore_mm"].driven_by.source_id == "BORE8"

    # --- unknown bore designation is surfaced, never guessed ------------------
    bad = resolve_collar({"bore": {"designation": "BORE99"}})
    assert not bad.ok()
    assert ("bore_designation", "BORE99") in bad.unresolved

    # --- THE RECOMPUTE: BORE8 -> BORE12, numbers AND provenance follow --------
    spec2 = {"bore": {"designation": "BORE12", "hardness": "fixed"}}
    r2 = resolve_collar(spec2).values
    assert close(r2["bore_mm"].value, 12.0)
    assert close(r2["outer_dia_mm"].value, 25.0)
    assert r2["bore_mm"].driven_by.source_id == "BORE12"

    # --- build123d gate: a real annulus, exact analytic volume check ---------
    partA, valsA, layoutA = build_collar(spec)
    assert partA.volume > 0
    assert len(partA.solids()) == 1
    bbA = partA.bounding_box()
    assert isclose(bbA.size.X, 20.0, abs_tol=1e-6)
    assert isclose(bbA.size.Y, 20.0, abs_tol=1e-6)
    assert isclose(bbA.size.Z, 5.5, abs_tol=1e-6)
    expected_vol = (pi * (20.0 / 2) ** 2 - pi * (8.0 / 2) ** 2) * 5.5
    assert isclose(partA.volume, expected_vol, rel_tol=1e-3), \
        f"volume {partA.volume} != analytic {expected_vol}"

    partB, valsB, layoutB = build_collar(spec2)
    assert not close(partA.volume, partB.volume)              # BORE8 != BORE12

    # --- BORE10 and BORE12 share an outer diameter (a real vendor pattern) ---
    # but are still genuinely different parts because the bore differs.
    spec3 = {"bore": {"designation": "BORE10"}}
    r3 = resolve_collar(spec3).values
    assert close(r3["outer_dia_mm"].value, r2["outer_dia_mm"].value)   # same OD
    assert not close(r3["bore_mm"].value, r2["bore_mm"].value)         # different bore
    partC, _, _ = build_collar(spec3)
    assert not close(partB.volume, partC.volume)               # genuinely different parts

    # --- refusal: an unbuildable spec raises CollarRefused, not a crash ------
    try:
        build_collar({"bore": {"designation": "BORE99"}})
        raise AssertionError("expected CollarRefused for an unknown bore")
    except CollarRefused:
        pass

    # =====================================================================
    # CONFORMANCE VALIDATION (design brief §4; 2026-07-14) -- prove it PASSES
    # real parts and FAILS tampered ones (a validator with no teeth is
    # theatre), same discipline as plate_family.py / validate.py.
    # =====================================================================
    repA = check_collar_conformance(partA, spec)
    assert repA.all_passed(), "a genuinely correct collar must PASS conformance"
    repB = check_collar_conformance(partB, spec2)
    assert repB.all_passed()
    repC = check_collar_conformance(partC, spec3)
    assert repC.all_passed()

    # --- TAMPER 1: validate the RIGHT part against the WRONG (edited) spec ---
    repX = check_collar_conformance(partA, spec2)  # BORE8 solid vs BORE12 spec
    assert not repX.all_passed(), "the wrong part for the (edited) spec must FAIL"

    # --- TAMPER 2: the bore never drilled (a builder that "forgot") ----------
    def no_bore(spec):
        from build123d import BuildPart, Cylinder, Locations
        V = {k: dv.value for k, dv in resolve_collar(spec).values.items()}
        od, w = V["outer_dia_mm"], V["width_mm"]
        with BuildPart() as bp:
            with Locations((0, 0, w / 2)):
                Cylinder(od / 2, w)
        return bp.part

    repM = check_collar_conformance(no_bore(spec), spec)
    assert not repM.all_passed(), "a collar with no bore must FAIL conformance"
    by_name = {c.name: c for c in repM.checks}
    assert not by_name["bore is open"].passed, "the missing-bore check must be the one that bites"

    # --- TAMPER 3: bore drilled off-centre (wall thin on one side) -----------
    def offcenter_bore(spec, dx=3.0):
        from build123d import BuildPart, Cylinder, Locations, Mode
        V = {k: dv.value for k, dv in resolve_collar(spec).values.items()}
        bore, od, w = V["bore_mm"], V["outer_dia_mm"], V["width_mm"]
        with BuildPart() as bp:
            with Locations((0, 0, w / 2)):
                Cylinder(od / 2, w)
            with Locations((dx, 0, w / 2)):
                Cylinder(bore / 2, w + 4, mode=Mode.SUBTRACT)
        return bp.part

    repO = check_collar_conformance(offcenter_bore(spec), spec)
    assert not repO.all_passed(), "an off-centre bore must FAIL conformance"

    print("shaft_collar_family.py conformance self-tests passed: 3 real parts "
          "PASS (BORE8/BORE12/BORE10), a part judged against the wrong edited "
          "spec FAILS, a never-drilled bore FAILS on exactly that check, and "
          "an off-centre bore FAILS -- the validator has teeth.")

    print("shaft_collar_family.py self-tests passed (representative bore/OD/width "
          "table; refuse-not-invent; annulus geometry matches the analytic "
          "volume exactly; BORE8->BORE12 recompute genuinely changes geometry; "
          "BORE10/BORE12 share an OD but remain distinguishably different parts).")
