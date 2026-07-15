"""
bearing_housing_family.py  --  CATALOG FAMILY (PRODUCT SURFACE, real coverage):
2-bolt flange bearing housing.

FAMILY 4 (2026-07-15, 2nd checkpoint): built under the corrected family-
selection rule (DESIGN_BRIEF_catalog_ingestion.md §5a) -- the sweet spot is
not "standard PARTS," it is parts that MATE TO a standard INTERFACE. Here the
bearing's outer diameter is the standard (ISO 15 metric deep-groove ball
bearing series: 608, 6000-6003, 6200-6203 -- a public, well-documented
dimensional series); the housing BODY (boss wall, flange, mount holes) is the
custom thing a fab shop actually machines and bills for. Stock flange units
(FYH/NTN/SKF FL2xx / UCFL-series) are cheap and common, but a CUSTOM housing
gets ordered specifically when a machine's frame geometry, bolt pattern, or
clearance envelope doesn't match any stock part -- the same reason custom
motor-mount brackets stay a real business even though generic L-brackets
exist. Recommended over a T-slot extrusion bracket (commodity, weaker "why
would this be custom" story) -- see bible_update_2026-07-15a.md block C.

GEOMETRY: a "2-bolt flange bearing unit" (FL2xx/P2xx-style), not a horizontal
pillow block -- chosen because it fits this project's existing frame
convention (bore on the Z axis, matching shaft_collar_family.py) and its
established boolean-only build vocabulary (Box + Cylinder, no fillets/
chamfers, same complexity level as day3_bracket.py). A cylindrical boss
carries a THROUGH bore sized to the bearing's OUTER diameter (the bearing's
outer race press-fits into it); two rectangular mounting ears extend from the
boss at the bottom, each with a through mounting-bolt hole. Frame: the flange
sits at Z=0, the boss rises the housing's full height into +Z, the bore is
centred on the Z axis.

THE LOAD-DERIVED WALL (the "optimize-within-reason" differentiator, per the
family-4 proposal): the boss wall around the bearing bore is sized against a
NEW, first-order RADIAL stress model -- explicitly NOT rules.py's cantilever
model (a different loading mode: hoop stress in a ring under an equivalent
internal pressure, not bending in a cantilevered beam) -- see section 1b
below for the derivation and its stated assumptions, same honesty discipline
as rules.py's own cantilever-model docstring. Reuses, by DECLARED import (not
duplication), the parts of rules.py that ARE general-purpose: PROCESS_MATERIAL
(manufacturing floor + yield_mpa are material properties, not cantilever-
specific) and allowable_stress_mpa (yield/SF arithmetic, not cantilever-
specific). Does NOT reuse rules.LOAD (a motor-cantilever design load in
newtons is a different physical fact from a bearing's radial reaction load,
even though both happen to use "light/moderate/heavy" labels) or
cantilever_stress_mpa/min_thickness_for_stress_mm/cantilever_geometry (bending-
specific formulas that do not apply to a radially loaded ring) -- this module
owns its own RADIAL_LOAD_N table and _radial_wall_mm formula, declared in
CODEBASE_MAP.md as a second, independent stress-model owner (a different
physical model, not a second copy of the same one).

SOURCE + EDITION: bearing bore/OD/width per the ISO 15 metric deep-groove
ball bearing dimension series (608, 6000-6003, 6200-6203 -- the "extra small"
and "200" series), # VERIFY -- transcribed from public reference bearing
catalogs (SKF/NTN-style published dimension tables), not the primary ISO 15
document itself (not independently confirmed by the engineer, same standing
as every other # VERIFY table in this layer). RADIAL_LOAD_N and the hoop-
stress derivation's assumptions are the engineer's first-order judgment,
# VERIFY, same status as rules.LOAD.

CURRENT SCOPE: one bearing per housing, a 2-bolt flange only (not 4-bolt),
no shaft-retaining shoulder/snap-ring groove, no seal counterbore -- a
first-order flange housing, not a catalog-vendor's full feature set. Natural
next increments, not built this pass.
"""

from __future__ import annotations

from math import isclose

from provenance import derived, optimized
from rules import (
    ResolveResult, PROCESS_MATERIAL, ISO273_CLEARANCE, EDGE_MARGIN_FACTOR,
    DEFAULT_FIT, DEFAULT_SF, allowable_stress_mpa,
)

# ===========================================================================
# 1. THE LOOKUP TABLE  --  ISO 15 metric deep-groove ball bearing series,
# # VERIFY. bore_mm is carried for description/provenance only (the SHAFT
# that goes through the bearing) -- it drives no geometry here; od_mm and
# width_mm are what the housing is actually built around.
# ===========================================================================
BEARING = {
    #        bore   od     width  (mm)
    "608":   {"bore_mm": 8.0,  "od_mm": 22.0, "width_mm": 7.0},
    "6000":  {"bore_mm": 10.0, "od_mm": 26.0, "width_mm": 8.0},
    "6001":  {"bore_mm": 12.0, "od_mm": 28.0, "width_mm": 8.0},
    "6002":  {"bore_mm": 15.0, "od_mm": 32.0, "width_mm": 9.0},
    "6200":  {"bore_mm": 10.0, "od_mm": 30.0, "width_mm": 9.0},
    "6201":  {"bore_mm": 12.0, "od_mm": 32.0, "width_mm": 10.0},
    "6202":  {"bore_mm": 15.0, "od_mm": 35.0, "width_mm": 11.0},
    "6203":  {"bore_mm": 17.0, "od_mm": 40.0, "width_mm": 12.0},
}

# Axial margin the boss extends past the bearing's own width on each side --
# a design choice (room for the bearing to seat + a lip), not a mating fact.
# # VERIFY.
END_MARGIN_MM = 3.0

# A clean-union allowance so the mounting ears provably overlap the boss
# solid (same purpose as shaft_collar_family's cut-margin constants -- avoid
# a degenerate coincident-face union). # VERIFY, a modelling allowance.
OVERLAP_MM = 1.0


def _mount_nominal_mm(designation: str):
    """'M6' -> 6.0. A tiny, generic fastener-designation parser -- mirrors
    the SHAPE of rules._nominal (private to rules.py) but is its own small
    copy for this module's own mount-fastener edge-margin composition, not a
    reimplementation of any engineering judgment (there is none here beyond
    string parsing)."""
    try:
        return float(str(designation).lstrip("Mm"))
    except ValueError:
        return None


# ===========================================================================
# 1b. THE RADIAL-LOAD WALL MODEL  --  a NEW, first-order stress model, this
# module's own (see module docstring for why it is NOT rules.py's cantilever
# model). HONEST LABEL: a conservative first-order screen, not FEA.
#
# The bearing's outer race reacts its radial load against the housing bore.
# Model that reaction as an equivalent internal pressure spread over the
# race's rectangular contact footprint (bearing OD x bearing width), then
# size the wall as a thin ring in hoop tension under that pressure (the same
# sigma = P*r/t used for a thin-walled pressure vessel):
#
#     P (MPa) = radial_load_N / (bearing_od_mm * bearing_width_mm)
#     sigma_hoop = P * r / t   (r = wall radius, t = wall thickness)
#
# Evaluated at r = bearing_od_mm/2 -- the BORE surface, the thinnest-radius
# point of the wall -- rather than the wall's mean radius. This is
# deliberately conservative (the true mean-radius stress is lower once the
# boss OD is known, but that would make the formula implicit in t; evaluating
# at the bore radius keeps it closed-form and never UNDER-estimates the
# required wall). Solving sigma_hoop <= allowable for the thinnest t:
#
#     t >= P * (bearing_od_mm/2) / allowable_mpa
#        = radial_load_N / (2 * bearing_width_mm * allowable_mpa)
#
# Assumptions stated out loud (same discipline as rules.py's cantilever
# model): pressure spread uniformly over the full OD x width contact
# footprint (real Hertzian contact is concentrated, not uniform -- another
# reason this is conservative-ish, not precise); a thin-ring hoop
# approximation (no plane-stress/plane-strain distinction, no axial
# constraint from the flange); stress concentration at the boss/flange
# junction NOT modelled. A first-order screen, never claimed as FEA.
# ===========================================================================
RADIAL_LOAD_N = {          # NOT rules.LOAD -- see module docstring. # VERIFY.
    "light":    200.0,
    "moderate": 500.0,
    "heavy":    1000.0,
}


def _radial_wall_mm(radial_load_N, bearing_width_mm, allowable_mpa):
    if bearing_width_mm <= 0 or allowable_mpa <= 0:
        return float("inf")
    return radial_load_N / (2.0 * bearing_width_mm * allowable_mpa)


def _radial_hoop_stress_mpa(t_mm, radial_load_N, bearing_od_mm, bearing_width_mm):
    if t_mm <= 0 or bearing_width_mm <= 0 or bearing_od_mm <= 0:
        return float("inf")
    p_mpa = radial_load_N / (bearing_od_mm * bearing_width_mm)
    return p_mpa * (bearing_od_mm / 2.0) / t_mm


# ===========================================================================
# 2. resolve_bearing_housing()  --  reasons -> numbers, same discipline as
# rules.resolve() / every other family's resolve_fn.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    for key in ("bearing", "mount", "process", "requirements"):
        v = spec.get(key)
        if v is not None and not isinstance(v, dict):
            raise TypeError(f"spec[{key!r}] must be a dict")


def resolve_bearing_housing(spec) -> ResolveResult:
    """spec = {"bearing": {"designation": "6001", "hardness": "fixed"},
               "mount": {"fastener": "M6", "hardness": "required"},
               "process": {"method": "CNC", "material": "aluminium"},
               "requirements": {"load_case": "moderate", "safety_factor": 2.0}}
    -> ResolveResult, same shape rules.resolve() produces.

    `requirements.load_case` is OPTIONAL -- absent, the wall falls back to
    the manufacturing floor alone (mirrors plate_family's "no load case
    modelled" fallback and rules.py's own stress_context()-is-None fallback).
    `mount.fit` is OPTIONAL -- absent, DEFAULT_FIT (ISO 273 "when in doubt,
    medium fit", the same default rules.py uses)."""
    _check_spec_shape(spec)
    values, unresolved = {}, []

    bearing = spec.get("bearing") or {}
    designation = bearing.get("designation")
    bt = None
    if designation is not None:
        bt = BEARING.get(designation)
        if bt is None:
            unresolved.append(("bearing_designation", designation))
        else:
            values["bearing_od_mm"] = derived(
                bt["od_mm"], "mm", "interface", designation,
                f"outer diameter of a {designation} bearing (ISO 15 series) -- "
                "the housing bore must accept this")
            values["bearing_width_mm"] = derived(
                bt["width_mm"], "mm", "interface", designation,
                f"axial width of a {designation} bearing (ISO 15 series)")
            values["bearing_bore_mm"] = derived(
                bt["bore_mm"], "mm", "interface", designation,
                f"shaft bore of a {designation} bearing (ISO 15 series) -- "
                "descriptive only, drives no housing geometry")

    mount = spec.get("mount") or {}
    fastener = mount.get("fastener")
    if fastener is not None:
        fit = mount.get("fit") or DEFAULT_FIT
        row = ISO273_CLEARANCE.get(fastener)
        if row is None or fit not in row:
            unresolved.append(("mount_fastener", f"{fastener}/{fit}"))
        else:
            values["mount_hole_dia_mm"] = derived(
                row[fit], "mm", "interface", f"{fastener}_{fit}",
                f"ISO 273 {fit} clearance hole for a {fastener} mounting bolt")
            nominal = _mount_nominal_mm(fastener)
            margin = EDGE_MARGIN_FACTOR * nominal
            values["mount_edge_margin_mm"] = derived(
                margin, "mm", "requirement", "edge_margin_rule",
                f"{EDGE_MARGIN_FACTOR:g}x the {fastener} nominal diameter "
                "(the project's edge-distance rule of thumb)")

    proc = spec.get("process") or {}
    method, material = proc.get("method"), proc.get("material")
    pm = PROCESS_MATERIAL.get((method, material)) if method and material else None
    if method is not None and material is not None and pm is None:
        unresolved.append(("process_material", f"{method}+{material}"))

    # THE LOAD-DERIVED WALL: needs the bearing (for od/width) and the
    # process/material (for the floor and, if a load case is stated, the
    # yield feeding the hoop-stress bound). Cross-field, same as every other
    # "can only judge once both sides are on the table" check in this project.
    if bt is not None and pm is not None:
        floor = pm["min_wall_mm"]
        load = spec.get("requirements", {}).get("load_case")
        if load is None:
            values["wall_mm"] = derived(
                floor, "mm", "process", f"{method}_{material}",
                f"{material} on {method} manufacturing floor governs; no "
                "load case stated to size the wall against")
        else:
            lr = RADIAL_LOAD_N.get(load)
            if lr is None:
                unresolved.append(("load_case", load))
            else:
                sf = spec.get("requirements", {}).get("safety_factor")
                if sf is None or sf <= 0:
                    sf = DEFAULT_SF
                allowable = allowable_stress_mpa(pm["yield_mpa"], sf)
                t_stress = _radial_wall_mm(lr, bt["width_mm"], allowable)
                if t_stress > floor + 1e-9:
                    wall = round(t_stress, 2)
                    sigma = _radial_hoop_stress_mpa(wall, lr, bt["od_mm"], bt["width_mm"])
                    values["wall_mm"] = optimized(
                        wall, "mm", "minimize_mass", "hoop_stress <= yield/SF",
                        f"thinnest wall keeping first-order radial hoop stress "
                        f"under yield/SF: {load} load (~{lr:.0f}N) on the "
                        f"{material} boss gives sigma~{sigma:.0f}MPa at "
                        f"{wall:.2f}mm (allowable {allowable:.0f}MPa = "
                        f"{material} yield {pm['yield_mpa']:.0f}/SF {sf:g})")
                else:
                    sigma = _radial_hoop_stress_mpa(floor, lr, bt["od_mm"], bt["width_mm"])
                    values["wall_mm"] = derived(
                        floor, "mm", "requirement", f"load_{load}",
                        f"{load} load: radial hoop stress at the "
                        f"{material}/{method} floor ({floor:.1f}mm) is only "
                        f"sigma~{sigma:.0f}MPa <= {allowable:.0f}MPa allowable, "
                        "so the manufacturing floor governs (stress not binding)")

    # Cross-field REFUSAL: the flange (thickness = wall_mm) must fit within
    # the housing's own axial height, or the geometry is degenerate. Not
    # reachable by the shipped catalog SKUs' defaults, but a real, checkable
    # limit -- refuse, don't build garbage, same discipline as every other
    # refusal in this project.
    if "wall_mm" in values and "bearing_width_mm" in values:
        housing_h = values["bearing_width_mm"].value + 2 * END_MARGIN_MM
        wall_v = values["wall_mm"].value
        if wall_v >= housing_h / 2:
            unresolved.append(("wall_exceeds_housing",
                               f"required wall {wall_v:.2f}mm leaves no room in a "
                               f"{housing_h:.2f}mm-tall housing for {designation}"))
            del values["wall_mm"]

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 3. build_bearing_housing()  --  numbers -> solid. NO dimension literals.
# ===========================================================================
NEEDED = ["bearing_od_mm", "bearing_width_mm", "wall_mm",
         "mount_hole_dia_mm", "mount_edge_margin_mm"]


class BearingHousingRefused(Exception):
    """Raised instead of building a wrong part when the spec can't be honoured."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise BearingHousingRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def _layout(V):
    """Pure composition of reasons into placement numbers -- shared by
    build_bearing_housing and check_bearing_housing_conformance so both
    describe the SAME geometry, computed independently of each other's
    caller (each still measures/derives on its own side, matching the
    validate.py independence rule for the CHECK; this helper is placement
    arithmetic, not a geometry-authoring shortcut)."""
    od, width, wall = V["bearing_od_mm"], V["bearing_width_mm"], V["wall_mm"]
    hole_dia, margin = V["mount_hole_dia_mm"], V["mount_edge_margin_mm"]
    boss_od = od + 2 * wall
    housing_h = width + 2 * END_MARGIN_MM
    flange_t = wall
    ear_w = hole_dia + 2 * margin
    ear_d = boss_od
    ear_x = boss_od / 2 + ear_w / 2 - OVERLAP_MM
    return dict(boss_od=boss_od, housing_h=housing_h, flange_t=flange_t,
               ear_w=ear_w, ear_d=ear_d, ear_x=ear_x, bore_dia=od,
               hole_dia=hole_dia)


def build_bearing_housing(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    from build123d import BuildPart, Box, Cylinder, Locations, Mode

    res = resolve_bearing_housing(spec)
    if not res.ok():
        raise BearingHousingRefused(
            "spec names reasons this layer can't honour: " + ", ".join(
                f"{kind}={ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)
    L = _layout(V)
    boss_od, housing_h, flange_t = L["boss_od"], L["housing_h"], L["flange_t"]
    ear_w, ear_d, ear_x, hole_dia = L["ear_w"], L["ear_d"], L["ear_x"], L["hole_dia"]
    bore_overshoot = housing_h + 4
    hole_overshoot = flange_t + 4

    with BuildPart() as bp:
        with Locations((0, 0, housing_h / 2)):
            Cylinder(boss_od / 2, housing_h)
        with Locations((ear_x, 0, flange_t / 2), (-ear_x, 0, flange_t / 2)):
            Box(ear_w, ear_d, flange_t)
        with Locations((0, 0, housing_h / 2)):
            Cylinder(L["bore_dia"] / 2, bore_overshoot, mode=Mode.SUBTRACT)
        with Locations((ear_x, 0, flange_t / 2), (-ear_x, 0, flange_t / 2)):
            Cylinder(hole_dia / 2, hole_overshoot, mode=Mode.SUBTRACT)

    return bp.part, res.values, L


# ===========================================================================
# 4. CONFORMANCE VALIDATION  (design brief §4). Same two claims, same reuse
# discipline as plate_family.py / shaft_collar_family.py's conformance
# checks -- see their comments for the full rationale, not repeated here.
# Expected geometry is derived via `_layout` (pure placement arithmetic,
# shared -- see its own docstring for why that's not the same thing as
# sharing the BUILDER's geometry-authoring code with the CHECKER).
# ===========================================================================
def check_bearing_housing_conformance(part, spec):
    """(part, spec) -> validate.Report."""
    from validate import Report, _material_at, _ring_all_material
    from math import isclose as _isclose, pi

    rep = Report()
    res = resolve_bearing_housing(spec)
    rep.add("reasons resolved", res.ok(),
            "every reason the spec names must be understood",
            "all reasons resolved" if res.ok()
            else "unresolved: " + ", ".join(f"{k}={v}" for k, v in res.unresolved))
    if not res.ok():
        return rep

    g = {k: dv.value for k, dv in res.values.items()}
    L = _layout(g)
    boss_od, housing_h, flange_t = L["boss_od"], L["housing_h"], L["flange_t"]
    ear_w, ear_d, ear_x, hole_dia = L["ear_w"], L["ear_d"], L["ear_x"], L["hole_dia"]
    bore_r = L["bore_dia"] / 2

    # (a)+(b): overall extents match the CURRENT reasons' composition.
    bb = part.bounding_box()
    got = (bb.size.X, bb.size.Y, bb.size.Z)
    want = (boss_od + 2 * ear_w - 2 * OVERLAP_MM, boss_od, housing_h)
    bbox_ok = all(_isclose(a, b, abs_tol=0.05) for a, b in zip(got, want))
    rep.add("bounding box matches reasons", bbox_ok,
            "housing extents are a composition of the bearing/wall/mount reasons",
            f"got {tuple(round(v,2) for v in got)} vs want {tuple(round(v,2) for v in want)} mm")

    # (a)+(b): no missing/extra material -- real volume vs reason-derived,
    # independently composed (boss cylinder + 2 ears - bore - 2 mount holes).
    boss_vol = pi * (boss_od / 2) ** 2 * housing_h
    ear_vol = ear_w * ear_d * flange_t
    bore_vol = pi * bore_r ** 2 * housing_h
    hole_vol = pi * (hole_dia / 2) ** 2 * flange_t
    expected_vol = boss_vol + 2 * ear_vol - bore_vol - 2 * hole_vol
    actual_vol = part.volume
    vol_ok = _isclose(expected_vol, actual_vol, rel_tol=1e-2)
    rep.add("no missing material (volume)", vol_ok,
            "boss + two ears, minus the bore and two mount holes, must equal "
            "what the reasons add up to",
            f"expected {expected_vol:.1f} vs actual {actual_vol:.1f} mm^3 "
            f"(diff {abs(expected_vol - actual_vol):.2f})")

    # (a)+(b): the bearing bore is genuinely open, top and bottom.
    for z, label in ((housing_h * 0.25, "lower"), (housing_h * 0.75, "upper")):
        open_ok = _material_at(part, (0, 0, z)) < 1e-4
        rep.add(f"bearing bore open ({label})", open_ok,
                f"bore diameter {2*bore_r:.2f}mm must be cut through the full "
                "housing height",
                "void found" if open_ok else f"material found at z={z:.2f} -- bore not through")

    # (a)+(b): the boss wall around the bore is intact all the way round.
    ring = _ring_all_material(part, 0, 0, bore_r, "xy", housing_h / 2)
    wall_ok = ring is not None and ring > 0.05
    rep.add("wall intact around the bearing bore", wall_ok,
            f"boss OD {boss_od:.2f}mm must leave real wall thickness around "
            f"the {2*bore_r:.2f}mm bore",
            f"ring probe found material {ring}" if ring is not None
            else "ring probe found nothing")

    # (a)+(b): each mounting hole present, on position, held by its ear.
    for i, ex in enumerate((ear_x, -ear_x), 1):
        axis = _material_at(part, (ex, 0, flange_t / 2))
        ring_h = _ring_all_material(part, ex, 0, hole_dia / 2, "xy", flange_t / 2)
        open_ok = axis < 1e-4
        held_ok = ring_h is not None and ring_h > 0.05
        passed = open_ok and held_ok
        why = ("open at axis, solid all around" if passed else
               f"axis NOT open (material {axis:.3f})" if not open_ok else
               f"hole not surrounded by material (ring {ring_h:.3f})")
        rep.add(f"mounting hole {i}/2", passed,
                f"hole @ ({ex:.1f},0) dia {hole_dia:.2f}mm", why)

    return rep


# ===========================================================================
# Self-tests -- run directly:  py -3.12 bearing_housing_family.py
# ===========================================================================
if __name__ == "__main__":
    from math import pi

    def close(a, b, tol=1e-9):
        return isclose(a, b, rel_tol=0, abs_tol=tol)

    # --- a bearing-only spec resolves the bearing but not the wall/mount -----
    bearing_only = resolve_bearing_housing({"bearing": {"designation": "6001"}})
    assert bearing_only.ok()
    assert "wall_mm" not in bearing_only.values
    assert "mount_hole_dia_mm" not in bearing_only.values

    spec = {"bearing": {"designation": "6001", "hardness": "fixed"},
            "mount": {"fastener": "M6", "hardness": "required"},
            "process": {"method": "CNC", "material": "aluminium"},
            "requirements": {"load_case": "moderate", "safety_factor": 2.0}}
    res = resolve_bearing_housing(spec)
    assert res.ok()
    r = res.values
    assert close(r["bearing_od_mm"].value, 28.0)
    assert close(r["bearing_width_mm"].value, 8.0)
    assert close(r["bearing_bore_mm"].value, 12.0)
    assert close(r["mount_hole_dia_mm"].value, 6.6)         # ISO273 M6 normal
    assert close(r["mount_edge_margin_mm"].value, 12.0)     # 2.0 x 6mm
    assert r["bearing_od_mm"].driven_by.source_id == "6001"

    # --- no load case -> wall at the manufacturing floor, a plain lookup -----
    r_noload = resolve_bearing_housing(
        {"bearing": {"designation": "6001"}, "mount": {"fastener": "M6"},
         "process": {"method": "CNC", "material": "aluminium"}}).values
    assert close(r_noload["wall_mm"].value, 1.0)             # CNC/aluminium floor
    assert r_noload["wall_mm"].driven_by.role == "derived"

    # --- a light load on a strong material: floor governs (stress has margin)
    r_light = resolve_bearing_housing(
        {**spec, "requirements": {"load_case": "light", "safety_factor": 2.0}}).values
    assert close(r_light["wall_mm"].value, 1.0)               # floor, not stressed
    assert r_light["wall_mm"].driven_by.role == "derived"
    assert r_light["wall_mm"].driven_by.source_id == "load_light"

    # --- a heavy load on a weak material: stress binds, wall is OPTIMIZED ----
    # (SF 3.0, not the DEFAULT_SF 2.0, is what actually pushes t_stress past
    # the FDM/PLA floor for this bearing/load combination -- verified by hand:
    # allowable = 50/3 ~= 16.7MPa, t_stress = 1000/(2*7*16.7) ~= 4.29mm > the
    # 3.0mm floor.)
    r_heavy = resolve_bearing_housing(
        {"bearing": {"designation": "608"}, "mount": {"fastener": "M4"},
         "process": {"method": "FDM", "material": "PLA"},
         "requirements": {"load_case": "heavy", "safety_factor": 3.0}}).values
    assert r_heavy["wall_mm"].driven_by.role == "optimized"
    assert r_heavy["wall_mm"].value > PROCESS_MATERIAL[("FDM", "PLA")]["min_wall_mm"]
    assert r_heavy["wall_mm"].driven_by.bound_by == "hoop_stress <= yield/SF"

    # --- unknown bearing / mount / process / load are surfaced, never guessed
    assert ("bearing_designation", "9999") in resolve_bearing_housing(
        {"bearing": {"designation": "9999"}}).unresolved
    assert ("mount_fastener", "M99/normal") in resolve_bearing_housing(
        {"mount": {"fastener": "M99"}}).unresolved
    assert ("process_material", "FDM+titanium") in resolve_bearing_housing(
        {"process": {"method": "FDM", "material": "titanium"}}).unresolved
    assert ("load_case", "extreme") in resolve_bearing_housing(
        {"bearing": {"designation": "6001"},
         "process": {"method": "CNC", "material": "aluminium"},
         "requirements": {"load_case": "extreme"}}).unresolved

    # --- REFUSAL: an absurd safety factor drives the wall past the housing's
    # own height -- refused, not built as garbage geometry -------------------
    absurd = resolve_bearing_housing(
        {"bearing": {"designation": "608"}, "mount": {"fastener": "M4"},
         "process": {"method": "FDM", "material": "PLA"},
         "requirements": {"load_case": "heavy", "safety_factor": 20.0}})
    assert not absurd.ok()
    assert any(k == "wall_exceeds_housing" for k, _ in absurd.unresolved)
    assert "wall_mm" not in absurd.values

    # --- THE RECOMPUTE: 6001 -> 6203, numbers AND provenance follow ----------
    spec2 = {"bearing": {"designation": "6203", "hardness": "fixed"},
             "mount": {"fastener": "M6", "hardness": "required"},
             "process": {"method": "CNC", "material": "aluminium"},
             "requirements": {"load_case": "moderate", "safety_factor": 2.0}}
    r2 = resolve_bearing_housing(spec2).values
    assert close(r2["bearing_od_mm"].value, 40.0)
    assert r2["bearing_od_mm"].driven_by.source_id == "6203"

    # --- build123d gate: a real housing, analytic volume ----------------------
    partA, valsA, layoutA = build_bearing_housing(spec)
    assert partA.volume > 0
    assert len(partA.solids()) == 1
    Ltest = _layout({k: v.value for k, v in valsA.items()})
    bbA = partA.bounding_box()
    assert isclose(bbA.size.X, Ltest["boss_od"] + 2 * Ltest["ear_w"] - 2 * OVERLAP_MM, abs_tol=1e-6)
    assert isclose(bbA.size.Y, Ltest["boss_od"], abs_tol=1e-6)
    assert isclose(bbA.size.Z, Ltest["housing_h"], abs_tol=1e-6)

    partB, valsB, layoutB = build_bearing_housing(spec2)
    assert not close(partA.volume, partB.volume)               # 6001 != 6203

    # --- refusal: an unbuildable spec raises BearingHousingRefused -----------
    try:
        build_bearing_housing({"bearing": {"designation": "9999"}})
        raise AssertionError("expected BearingHousingRefused for an unknown bearing")
    except BearingHousingRefused:
        pass

    # =====================================================================
    # CONFORMANCE VALIDATION (design brief §4) -- prove it PASSES real parts
    # and FAILS tampered ones, same discipline as every other family here.
    # =====================================================================
    repA = check_bearing_housing_conformance(partA, spec)
    assert repA.all_passed(), "a genuinely correct housing must PASS conformance"
    repB = check_bearing_housing_conformance(partB, spec2)
    assert repB.all_passed()

    # --- TAMPER 1: validate the RIGHT part against the WRONG (edited) spec ---
    repX = check_bearing_housing_conformance(partA, spec2)
    assert not repX.all_passed(), "the wrong part for the (edited) spec must FAIL"

    # --- TAMPER 2: the bearing bore never drilled (a builder that "forgot") --
    def no_bore(spec):
        from build123d import BuildPart, Box as BBox, Locations
        V = {k: dv.value for k, dv in resolve_bearing_housing(spec).values.items()}
        L = _layout(V)
        with BuildPart() as bp:
            with Locations((0, 0, L["housing_h"] / 2)):
                from build123d import Cylinder
                Cylinder(L["boss_od"] / 2, L["housing_h"])
            with Locations((L["ear_x"], 0, L["flange_t"] / 2),
                           (-L["ear_x"], 0, L["flange_t"] / 2)):
                BBox(L["ear_w"], L["ear_d"], L["flange_t"])
        return bp.part

    repM = check_bearing_housing_conformance(no_bore(spec), spec)
    assert not repM.all_passed(), "a housing with no bearing bore must FAIL conformance"
    by_name = {c.name: c for c in repM.checks}
    assert not by_name["bearing bore open (lower)"].passed
    assert not by_name["bearing bore open (upper)"].passed

    # --- TAMPER 3: one mounting hole never cut (a builder that "forgot") -----
    def missing_one_hole(spec):
        from build123d import BuildPart, Box as BBox, Cylinder, Locations, Mode
        V = {k: dv.value for k, dv in resolve_bearing_housing(spec).values.items()}
        L = _layout(V)
        with BuildPart() as bp:
            with Locations((0, 0, L["housing_h"] / 2)):
                Cylinder(L["boss_od"] / 2, L["housing_h"])
            with Locations((L["ear_x"], 0, L["flange_t"] / 2),
                           (-L["ear_x"], 0, L["flange_t"] / 2)):
                BBox(L["ear_w"], L["ear_d"], L["flange_t"])
            with Locations((0, 0, L["housing_h"] / 2)):
                Cylinder(L["bore_dia"] / 2, L["housing_h"] + 4, mode=Mode.SUBTRACT)
            with Locations((L["ear_x"], 0, L["flange_t"] / 2)):   # only ONE hole cut
                Cylinder(L["hole_dia"] / 2, L["flange_t"] + 4, mode=Mode.SUBTRACT)
        return bp.part

    repH = check_bearing_housing_conformance(missing_one_hole(spec), spec)
    assert not repH.all_passed(), "a housing missing a mount hole must FAIL conformance"
    by_name_h = {c.name: c for c in repH.checks}
    failed_holes = [n for n, c in by_name_h.items()
                    if n.startswith("mounting hole") and not c.passed]
    assert len(failed_holes) == 1, "exactly the one dropped hole should fail, not both"

    # --- TAMPER 4: bearing bore drilled off-centre (wall thin on one side) ---
    def offcenter_bore(spec, dy=3.0):
        from build123d import BuildPart, Box as BBox, Cylinder, Locations, Mode
        V = {k: dv.value for k, dv in resolve_bearing_housing(spec).values.items()}
        L = _layout(V)
        with BuildPart() as bp:
            with Locations((0, 0, L["housing_h"] / 2)):
                Cylinder(L["boss_od"] / 2, L["housing_h"])
            with Locations((L["ear_x"], 0, L["flange_t"] / 2),
                           (-L["ear_x"], 0, L["flange_t"] / 2)):
                BBox(L["ear_w"], L["ear_d"], L["flange_t"])
            with Locations((0, dy, L["housing_h"] / 2)):
                Cylinder(L["bore_dia"] / 2, L["housing_h"] + 4, mode=Mode.SUBTRACT)
            with Locations((L["ear_x"], 0, L["flange_t"] / 2),
                           (-L["ear_x"], 0, L["flange_t"] / 2)):
                Cylinder(L["hole_dia"] / 2, L["flange_t"] + 4, mode=Mode.SUBTRACT)
        return bp.part

    repO = check_bearing_housing_conformance(offcenter_bore(spec), spec)
    assert not repO.all_passed(), "an off-centre bearing bore must FAIL conformance"
    by_name_o = {c.name: c for c in repO.checks}
    assert not by_name_o["wall intact around the bearing bore"].passed

    print("bearing_housing_family.py conformance self-tests passed: 2 real "
          "parts PASS (6001/6203), a part judged against the wrong edited "
          "spec FAILS, and FOUR tamper cases FAIL on exactly the right check "
          "each time (no bore, one missing mount hole, off-centre bore) -- "
          "the validator has teeth.")

    print("bearing_housing_family.py self-tests passed (ISO-15-series bearing "
          "table; refuse-not-invent on an absurd safety factor; 6001->6203 "
          "recompute genuinely changes geometry; wall thickness genuinely "
          "OPTIMIZES under a heavy load on a weak material and holds at the "
          "manufacturing FLOOR under a light load -- the radial hoop-stress "
          "model is real, not a stub).")
