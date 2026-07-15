"""
day3_bracket.py  --  Day 3.  THE VALIDATION GATE  (bible section 4).

The core loop the whole project hangs off:

    spec (the WHY)  ->  rules.resolve()  ->  build123d  ->  STEP + STL

This file builds an L-bracket that mounts a stepper motor to a wall. It is the
first place geometry exists -- and it contains NO dimension literals. Every
number it places comes out of resolve(spec).values, each already carrying its
`driven_by` reason. The builder's only job is to ARRANGE reasons into solids.

Why an L (bible section 3.5): the motor hangs off the horizontal arm; its weight
makes an overturning moment about the joint. That bending is what later lets the
wall be thinned by an objective until stress stops it. A flat plate would carry
the motor in shear and give the optimizer nothing to push against.

Coordinate convention:
    - wall is the plane Y = 0; the wall plate stands in X-Z, thickness t into +Y
    - the motor shelf lies in X-Y at the bottom, thickness t in +Z
    - motor bolts pass DOWN through the shelf (axis Z) into the motor's tapped face
    - wall bolts pass through the wall plate (axis Y), a vertical column of two
"""

from math import isclose
from build123d import (
    BuildPart, Box, Cylinder, Locations, Mode,
    export_step, export_stl, import_step,
)
from rules import resolve


# ---------------------------------------------------------------------------
# Pulling reasons out of the resolved spec. No literals -- just key lookups.
# ---------------------------------------------------------------------------
# The geometry needs exactly these driven values. If resolve() didn't produce
# one of them, the spec was under-specified and we must NOT invent it -- that is
# the whole discipline. Missing key -> loud failure, never a guessed dimension.
NEEDED = [
    "wall_thickness_mm",
    "motor_face.hole_spacing_mm", "motor_face.pilot_dia_mm",
    "motor_face.footprint_mm", "motor_face.clearance_dia_mm",
    "motor_face.edge_margin_mm",
    "wall_face.clearance_dia_mm", "wall_face.edge_margin_mm",
    "wall_face.bolt_spacing_mm",
]


class BracketRefused(Exception):
    """Raised instead of building a wrong part when the spec can't be honoured."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise BracketRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


# ---------------------------------------------------------------------------
# The build. Layout numbers are COMPOSED from reasons (max / sum), never typed.
# ---------------------------------------------------------------------------
def build_bracket(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    res = resolve(spec)
    if not res.ok():
        raise BracketRefused(
            "spec names reasons this layer can't honour: " + ", ".join(
                f"{kind}={ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    t   = V["wall_thickness_mm"]
    s_m = V["motor_face.hole_spacing_mm"]      # square side of motor bolt pattern
    pil = V["motor_face.pilot_dia_mm"]
    fp  = V["motor_face.footprint_mm"]
    c_m = V["motor_face.clearance_dia_mm"]
    m_m = V["motor_face.edge_margin_mm"]
    c_w = V["wall_face.clearance_dia_mm"]
    m_w = V["wall_face.edge_margin_mm"]
    s_w = V["wall_face.bolt_spacing_mm"]

    # Plate extents: big enough for the bolt pattern PLUS its edge margins, but
    # never smaller than the motor footprint it must back. Pure composition of
    # reasons -- if a reason changes, these move with it.
    plate_w = max(fp, s_m + 2 * m_m)           # shared width (X)
    shelf_d = max(fp, s_m + 2 * m_m)           # motor shelf depth (Y)
    wall_h  = s_w + 2 * m_w                     # wall plate height (Z)
    overshoot = t + 4                           # makes through-cuts clean

    with BuildPart() as bp:
        # wall plate: stands vertical, back face on the wall (Y=0)
        with Locations((0, t / 2, wall_h / 2)):
            Box(plate_w, t, wall_h)
        # motor shelf: horizontal, joined at the bottom of the wall plate
        with Locations((0, shelf_d / 2, t / 2)):
            Box(plate_w, shelf_d, t)

        # four motor bolt holes: corners of the square, centred in the shelf
        motor_xy = [(sx * s_m / 2, shelf_d / 2 + sy * s_m / 2)
                    for sx in (-1, 1) for sy in (-1, 1)]
        with Locations(*[(x, y, t / 2) for x, y in motor_xy]):
            Cylinder(c_m / 2, overshoot, mode=Mode.SUBTRACT)
        # central pilot bore (the motor boss locates here)
        with Locations((0, shelf_d / 2, t / 2)):
            Cylinder(pil / 2, overshoot, mode=Mode.SUBTRACT)

        # two wall bolt holes: a vertical column (axis Y), centred in X
        wall_z = [wall_h / 2 - s_w / 2, wall_h / 2 + s_w / 2]
        with Locations(*[(0, t / 2, z) for z in wall_z]):
            Cylinder(c_w / 2, overshoot, rotation=(90, 0, 0), mode=Mode.SUBTRACT)

    layout = {"plate_w": plate_w, "shelf_d": shelf_d, "wall_h": wall_h,
              "motor_xy": motor_xy, "wall_z": wall_z}
    return bp.part, res.values, layout


# ---------------------------------------------------------------------------
# Export + validate. A part that won't round-trip through STEP is not a part.
# ---------------------------------------------------------------------------
def export_and_validate(part, stem, outdir="outputs"):
    import os
    os.makedirs(outdir, exist_ok=True)
    step_path = os.path.join(outdir, stem + ".step")
    stl_path = os.path.join(outdir, stem + ".stl")
    export_step(part, step_path)
    export_stl(part, stl_path)

    solids = part.solids()
    assert len(solids) == 1, f"expected one fused solid, got {len(solids)}"
    assert part.volume > 0, "non-positive volume"
    reimported = import_step(step_path)
    assert isclose(reimported.volume, part.volume, rel_tol=1e-6), \
        "STEP round-trip changed the volume -- export is lossy/broken"

    bb = part.bounding_box()
    return {
        "step": step_path, "stl": stl_path,
        "volume_mm3": round(part.volume, 1),
        "bbox_mm": tuple(round(d, 2) for d in (bb.size.X, bb.size.Y, bb.size.Z)),
    }


# ---------------------------------------------------------------------------
# Provenance trace + recompute diff -- the "why", in text (the viewer is Days 6-7).
# ---------------------------------------------------------------------------
def trace(values):
    for name in sorted(values):
        dv = values[name]
        print(f"  {name:32s} = {dv.value:7.2f} mm  <-  "
              f"[{dv.driven_by.role}] {dv.driven_by.explanation}")


def recompute_diff(before, after):
    print("  changed by the new reasons:")
    for name in sorted(before):
        if name not in after:
            continue
        b, a = before[name].value, after[name].value
        if not isclose(b, a, rel_tol=0, abs_tol=1e-9):
            why = after[name].driven_by
            print(f"    {name:30s} {b:7.2f} -> {a:7.2f} mm   "
                  f"(now: {why.source_id})")
    print("  held constant (reason unchanged):")
    for name in sorted(before):
        if name in after and isclose(before[name].value, after[name].value,
                                     rel_tol=0, abs_tol=1e-9):
            print(f"    {name:30s} {after[name].value:7.2f} mm")


# ---------------------------------------------------------------------------
# THE GATE: build one part, then change only the reasons and rebuild.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    spec = {
        "requirements": {"load_case": "light", "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2,
             "spacing_mm": 30, "hardness": "required"},
        ],
        "process": {"method": "FDM", "material": "PLA"},
    }

    print("=" * 70)
    print("PART A  --  NEMA17 motor, FDM / PLA, light load")
    print("=" * 70)
    partA, valsA, layoutA = build_bracket(spec)
    infoA = export_and_validate(partA, "bracket_nema17_pla")
    trace(valsA)
    print(f"  -> solid OK, volume {infoA['volume_mm3']} mm^3, "
          f"bbox {infoA['bbox_mm']} mm")
    print(f"  -> {infoA['step']}")

    # ---- change ONLY the reasons. No geometry edited. ----
    spec["interfaces"][0]["standard"] = "NEMA23"
    spec["process"] = {"method": "CNC", "material": "aluminium"}

    print("\n" + "=" * 70)
    print("PART B  --  'actually it's a NEMA23 now, switch to aluminium'")
    print("=" * 70)
    partB, valsB, layoutB = build_bracket(spec)
    infoB = export_and_validate(partB, "bracket_nema23_alu")
    recompute_diff(valsA, valsB)
    print(f"  -> solid OK, volume {infoB['volume_mm3']} mm^3, "
          f"bbox {infoB['bbox_mm']} mm")
    print(f"  -> {infoB['step']}")

    # ---- the part genuinely changed, it wasn't re-skinned ----
    assert infoA["bbox_mm"] != infoB["bbox_mm"], \
        "GATE FAILED: geometry did not change when the reasons did"
    assert not isclose(infoA["volume_mm3"], infoB["volume_mm3"], rel_tol=1e-3), \
        "GATE FAILED: volume unchanged across the recompute"

    print("\n" + "=" * 70)
    print("GATE PASSED: two different correct parts from changed reasons alone.")
    print("No dimension was hand-entered; every number traced to a reason.")
    print("=" * 70)
