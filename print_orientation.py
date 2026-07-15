"""
print_orientation.py  --  THE BUILD-ORIENTATION MODEL  (Layer 2, PURE).

The deferred piece the DFM gate was waiting on: given a chosen build orientation,
determine each hole's PRINT AXIS (vertical / horizontal) and each plate's
OVERHANG situation, as arithmetic on the resolved reasons -- no kernel, no key.
It is the claims.py pattern pointed at orientation: re-state the locked topology
as DATA in the pure layer, then everything the gate needs falls out of dot
products and interval arithmetic, BEFORE the kernel.

=========================  OWNERSHIP / HONESTY  =============================
This module emits GEOMETRY FACTS ONLY. It never imports a capability envelope,
never sees a `# VERIFY` number, never says pass/fail. Judging a span against
`max_bridge_mm` or an angle against `max_overhang_deg` belongs to
`process_capability.py` (the declared owner of ALL manufacturability checks).
Facts here; judgment there; numbers stay in ONE place.

CONTAINER-VERIFIED: self-tests run on REAL resolved specs (rules.resolve is
pure). NOT MACHINE-VALIDATED: the topology mirror below has not been probed
against the built solid (a validate.py-style measured check, machine-gated),
and the exact per-facet overhang map for NON-axis-aligned orientations / future
filleted or gusseted topologies remains a machine job -- stated per-result via
the `exact` flag, never approximated.

=========================  THE DECLARED MIRROR  =============================
The bracket topology is RE-STATED here, never imported: `day3_bracket` is
kernel-bearing and the pure layer must not touch it (the same independence rule
claims.py and validate.py follow). Mirrored, per day3_bracket's locked frame
(wall plane Y=0; wall plate in X-Z, thickness t into +Y; shelf in X-Y at the
bottom, thickness t in +Z):

    holes:  motor clearance x4 + pilot bore  -> axis Z (down through the shelf)
            wall clearance x2                -> axis Y (through the wall plate)
    slabs:  wall plate  X[-pw/2,pw/2] Y[0,t]       Z[0,wall_h]
            shelf       X[-pw/2,pw/2] Y[0,shelf_d] Z[0,t]

Extents are COMPOSED from resolved values, never typed:
    shelf_d = plate_w  <- rules.cantilever_geometry (its existing owner; imported)
    wall_h  = wall_face.bolt_spacing_mm + 2*wall_face.edge_margin_mm
The wall_h line is a DECLARED one-line mirror of the builder's composition (its
only other pure statement sits inline in the machine-gated claims.spatial_claims,
which exports no function) -- declared in CODEBASE_MAP.md, same as the accepted
`shelf` twin. Do not add a fourth statement of it anywhere.

=========================  THE MODEL  =======================================
An Orientation is the part-frame direction that points UP on the printer
(build +Z). For FDM that one vector is the whole orientation question:

  HOLES.  A bore's print axis is |axis . up|: ~1 -> 'vertical' (prints
  cleanest), ~0 -> 'horizontal' (the bore top is an unsupported arc), anything
  else -> oblique, CLASSIFIED CONSERVATIVELY AS 'horizontal' and flagged --
  never a false "easy case". The dot product is exact for ANY up vector.

  PLATES.  For the six axis-aligned canonical orientations of an axis-aligned
  slab topology, support is EXACT interval arithmetic: each slab's down-facing
  face is on the bed, backed by a grounded slab beneath it, or a CANTILEVER
  with a computed unsupported span (the genuinely-FDM concern for an L).
  For a non-axis-aligned up vector, hole angles stay exact but slab support
  coverage is honestly machine-gated (`exact: False`), not approximated.

Extensibility: a new part family is a new `PartTopology` INSTANCE (data), not
new code -- the future L+gusset topology adds its slabs/holes and reuses every
function below (its non-axis-aligned gusset face lands in the machine-gated
lane by construction, which is the honest place for it until the measured probe
exists).
"""

from __future__ import annotations

from math import acos, degrees, isclose

from rules import cantilever_geometry
from part_model import Orientation, PartTopology, resolve_orientation as _resolve_orientation

_TOL = 1e-6          # geometric coincidence tolerance (mm / unit-vector dot)


# Named canonical orientations for the locked bracket frame. Names say what is
# ON THE BED (the way a person at the slicer thinks about it).
ORIENTATIONS = {
    "shelf_on_bed":     Orientation("shelf_on_bed",     (0.0, 0.0, 1.0),
                                    "shelf underside flat on the bed; wall plate rises as a fin"),
    "wall_back_on_bed": Orientation("wall_back_on_bed", (0.0, 1.0, 0.0),
                                    "wall plate's back (the wall side) flat on the bed; shelf rises as a fin"),
    "on_side":          Orientation("on_side",          (1.0, 0.0, 0.0),
                                    "the whole L lying on its side face"),
    "shelf_up":         Orientation("shelf_up",         (0.0, 0.0, -1.0),
                                    "wall plate's top edge on the bed; the shelf cantilevers at the top"),
    "wall_front_down":  Orientation("wall_front_down",  (0.0, -1.0, 0.0),
                                    "shelf's far edge on the bed; the wall plate cantilevers at the top"),
}


def resolve_orientation(orientation) -> Orientation:
    """A name, an Orientation, or a 3-vector -> an Orientation, against this
    module's bracket-frame ORIENTATIONS table. Raises ValueError LOUDLY on
    anything else (callers that must stay total -- the gate, the service
    surface -- catch it and fall back to the honest orientation-unknown
    conservative path). Thin wrapper over part_model.resolve_orientation (the
    generic, family-agnostic version); ORIENTATIONS and PartTopology()
    instances stay this module's own bracket-specific data."""
    return _resolve_orientation(orientation, ORIENTATIONS)


def _bracket_slabs(values):
    """The two slabs of the locked L, extents composed from reasons (see the
    DECLARED MIRROR note in the module docstring). Returns None if the resolved
    set isn't the bracket topology (no fake geometry for a different part)."""
    geo = cantilever_geometry(values)                      # rules.py owns this
    need = ("wall_thickness_mm", "wall_face.bolt_spacing_mm",
            "wall_face.edge_margin_mm")
    if geo is None or any(k not in values for k in need):
        return None
    _, shelf_d = geo                                       # plate_w == shelf_d
    plate_w = shelf_d
    t = values["wall_thickness_mm"].value
    # DECLARED MIRROR of the builder's wall_h composition (see docstring):
    wall_h = (values["wall_face.bolt_spacing_mm"].value
              + 2 * values["wall_face.edge_margin_mm"].value)
    return {
        "wall_plate": ((-plate_w / 2, plate_w / 2), (0.0, t),       (0.0, wall_h)),
        "shelf":      ((-plate_w / 2, plate_w / 2), (0.0, shelf_d), (0.0, t)),
    }


BRACKET_TOPOLOGY = PartTopology(
    name="L_bracket",
    holes={
        "motor_face.clearance_dia_mm": (0.0, 0.0, 1.0),   # 4 bolts, down through the shelf
        "motor_face.pilot_dia_mm":     (0.0, 0.0, 1.0),   # central boss bore, same axis
        "wall_face.clearance_dia_mm":  (0.0, 1.0, 0.0),   # 2 bolts, through the wall plate
    },
    slabs=_bracket_slabs,
)


# ===========================================================================
# 3. Hole classification  --  exact for ANY up vector (a dot product).
# ===========================================================================
def _classify_hole(axis, up):
    c = abs(sum(a * u for a, u in zip(axis, up)))          # |cos(angle)|
    c = min(1.0, max(0.0, c))
    angle_from_build_z = round(degrees(acos(c)), 3)        # 0 = vertical bore
    if c >= 1.0 - _TOL:
        return "vertical", angle_from_build_z, False
    oblique = c > _TOL                                     # neither || nor _|_
    # Conservative-safe: anything not exactly vertical is treated as the harder
    # horizontal case (an oblique bore is at least as overhung as a horizontal
    # one's crown for DFM purposes) -- and flagged, never silently relaxed.
    return "horizontal", angle_from_build_z, oblique


# ===========================================================================
# 4. Slab support  --  exact interval arithmetic, axis-aligned orientations.
# ===========================================================================
def _axis_aligned(up):
    """Index+sign if up is a part axis (within tolerance), else None."""
    for k in range(3):
        if abs(abs(up[k]) - 1.0) < _TOL:
            return k, (1.0 if up[k] > 0 else -1.0)
    return None


def _down_faces(slabs, k, sign):
    """For each axis-aligned slab: is its down-facing (build) face on the bed,
    backed by a grounded slab beneath it, or a cantilever -- and over what span?
    Exact for this slab model. One-level grounding (a supporter must itself sit
    on the bed) -- sufficient for two-slab topologies; a deeper stack lands in
    the machine-gated lane via `exact` staying topology-scoped, not faked here."""
    horiz = [a for a in range(3) if a != k]

    def build_interval(box):
        lo, hi = box[k]
        a, b = sign * lo, sign * hi
        return (min(a, b), max(a, b))

    iv = {name: build_interval(box) for name, box in slabs.items()}
    h0 = min(lo for lo, _ in iv.values())
    iv = {name: (lo - h0, hi - h0) for name, (lo, hi) in iv.items()}

    out = []
    for name, box in slabs.items():
        bottom = iv[name][0]
        if bottom < _TOL:
            out.append({"feature": name, "kind": "on_bed", "span_mm": 0.0,
                        "angle_from_vertical_deg": None,
                        "detail": "down face rests on the build plate"})
            continue
        # unsupported span vs each GROUNDED other slab whose volume reaches this height
        best = None
        for oname, obox in slabs.items():
            if oname == name:
                continue
            olo, ohi = iv[oname]
            if olo > _TOL or not (olo - _TOL <= bottom <= ohi + _TOL):
                continue                                   # not grounded / not reaching
            span = 0.0
            for a in horiz:
                blen = box[a][1] - box[a][0]
                olap = max(0.0, min(box[a][1], obox[a][1]) - max(box[a][0], obox[a][0]))
                span = max(span, blen - olap)
            best = span if best is None else min(best, span)
        if best is None:                                   # nothing beneath at all
            best = max(box[a][1] - box[a][0] for a in horiz)
        if best < _TOL:
            out.append({"feature": name, "kind": "backed", "span_mm": 0.0,
                        "angle_from_vertical_deg": None,
                        "detail": "down face fully backed by material beneath"})
        else:
            out.append({"feature": name, "kind": "cantilever",
                        "span_mm": round(best, 3),
                        "angle_from_vertical_deg": 90.0,   # a flat underside
                        "detail": f"down face unsupported over {round(best, 3)}mm "
                                  "(a flat underside = 90deg from vertical)"})
    return out


# ===========================================================================
# 5. THE ENTRY POINT  --  resolved reasons + an orientation -> geometry facts.
# ===========================================================================
def orientation_facts(values, orientation, topology: PartTopology = BRACKET_TOPOLOGY):
    """PURE. Returns a JSON-clean facts dict:

      orientation        the resolved name + up vector + bed description
      hole_orientations  {value_key: 'vertical'|'horizontal'} -- EXACTLY the
                         shape process_capability.assess() accepts
      holes              per-hole detail (axis, angle from build-Z, oblique flag)
      bridges            bore-crown spans of horizontal holes (span = diameter)
      down_faces         per-slab support: on_bed | backed | cantilever + span
                         (only when `exact`; see below)
      exact              True iff the orientation is axis-aligned AND the slab
                         model applies -- then down_faces/bridges are exact
                         arithmetic. False -> down_faces carries one honest
                         machine-gated note instead of approximated geometry.

    No capability numbers in, no pass/fail out -- facts only."""
    o = resolve_orientation(orientation)

    hole_orientations, holes = {}, []
    for key, axis in topology.holes.items():
        if key not in values:
            continue                                       # not this part's reason set
        cls, angle, oblique = _classify_hole(axis, o.up)
        hole_orientations[key] = cls
        holes.append({"feature": key, "axis": axis, "classification": cls,
                      "bore_angle_from_build_z_deg": angle, "oblique": oblique,
                      "dia_mm": values[key].value})

    aligned = _axis_aligned(o.up)
    slabs = topology.slabs(values)
    exact = aligned is not None and slabs is not None

    bridges = [{"feature": h["feature"], "span_mm": h["dia_mm"],
                "detail": "bore crown is an unsupported arc; span = diameter"}
               for h in holes if h["classification"] == "horizontal"]

    if exact:
        k, sign = aligned
        down_faces = _down_faces(slabs, k, sign)
    else:
        down_faces = [{"feature": topology.name, "kind": "machine_gated",
                       "span_mm": None, "angle_from_vertical_deg": None,
                       "detail": ("slab support coverage for a non-axis-aligned "
                                  "orientation (or a non-slab topology) needs the "
                                  "measured per-facet probe on the user machine -- "
                                  "not approximated here" if slabs is not None else
                                  "resolved reasons do not describe the declared "
                                  "slab topology; no geometry invented")}]

    return {"orientation": {"name": o.name, "up": o.up, "bed": o.bed},
            "topology": topology.name,
            "hole_orientations": hole_orientations,
            "holes": holes, "bridges": bridges, "down_faces": down_faces,
            "exact": exact}


# ===========================================================================
# Self-tests -- run directly:  python3 print_orientation.py
# Real resolved specs (rules.resolve is pure), so these are real checks.
# ===========================================================================
if __name__ == "__main__":
    import json
    from rules import resolve

    spec = {
        "requirements": {"load_case": "light", "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2, "spacing_mm": 30,
             "hardness": "required"},
        ],
        "process": {"method": "FDM", "material": "PLA"},
    }
    V = resolve(spec).values
    # the locked demo numbers these tests lean on (from the bible / rules.py):
    #   shelf_d = plate_w = 43.0, wall_h = 30 + 2*8 = 46.0, t = 3.0
    #   dias: motor clearance 3.4, pilot 22.0, wall clearance 4.5

    def faces(f):
        return {d["feature"]: d for d in f["down_faces"]}

    # --- shelf_on_bed: motor holes + pilot VERTICAL, wall holes HORIZONTAL ----
    f = orientation_facts(V, "shelf_on_bed")
    assert f["exact"] is True
    assert f["hole_orientations"] == {
        "motor_face.clearance_dia_mm": "vertical",
        "motor_face.pilot_dia_mm": "vertical",
        "wall_face.clearance_dia_mm": "horizontal"}
    assert faces(f)["wall_plate"]["kind"] == "on_bed"      # both legs grounded:
    assert faces(f)["shelf"]["kind"] == "on_bed"           # the L self-supports
    assert [b["span_mm"] for b in f["bridges"]] == [4.5]   # only the wall bores bridge

    # --- wall_back_on_bed: reversed -- and the 22mm pilot becomes a bridge ----
    f = orientation_facts(V, "wall_back_on_bed")
    assert f["hole_orientations"] == {
        "motor_face.clearance_dia_mm": "horizontal",
        "motor_face.pilot_dia_mm": "horizontal",
        "wall_face.clearance_dia_mm": "vertical"}
    assert all(d["kind"] == "on_bed" for d in f["down_faces"])
    assert sorted(b["span_mm"] for b in f["bridges"]) == [3.4, 22.0]

    # --- shelf_up: THE cantilever case -- shelf hangs over shelf_d - t = 40mm -
    f = orientation_facts(V, "shelf_up")
    sh = faces(f)["shelf"]
    assert sh["kind"] == "cantilever" and isclose(sh["span_mm"], 40.0)
    assert sh["angle_from_vertical_deg"] == 90.0
    assert faces(f)["wall_plate"]["kind"] == "on_bed"

    # --- wall_front_down: the OTHER cantilever -- wall plate over wall_h - t --
    f = orientation_facts(V, "wall_front_down")
    wp = faces(f)["wall_plate"]
    assert wp["kind"] == "cantilever" and isclose(wp["span_mm"], 43.0)
    assert faces(f)["shelf"]["kind"] == "on_bed"

    # --- on_side: ALL bores horizontal; both slabs still grounded -------------
    f = orientation_facts(V, "on_side")
    assert set(f["hole_orientations"].values()) == {"horizontal"}
    assert all(d["kind"] == "on_bed" for d in f["down_faces"])
    assert sorted(b["span_mm"] for b in f["bridges"]) == [3.4, 4.5, 22.0]

    # --- oblique up: holes CONSERVATIVE + flagged; slab support machine-gated -
    f = orientation_facts(V, (0.0, 0.6, 0.8))
    assert f["exact"] is False
    mh = next(h for h in f["holes"] if h["feature"] == "motor_face.clearance_dia_mm")
    assert mh["classification"] == "horizontal" and mh["oblique"] is True
    assert isclose(mh["bore_angle_from_build_z_deg"], degrees(acos(0.8)), abs_tol=1e-3)
    assert f["down_faces"][0]["kind"] == "machine_gated"   # honest, not approximated

    # --- a custom AXIS-ALIGNED vector behaves like its named twin -------------
    fv = orientation_facts(V, (0, 0, 1))
    assert fv["exact"] and fv["hole_orientations"] == orientation_facts(
        V, "shelf_on_bed")["hole_orientations"]

    # --- TEETH: a tampered hole axis flips the classification -----------------
    bad = PartTopology("tampered", {"motor_face.clearance_dia_mm": (0.0, 1.0, 0.0)},
                       _bracket_slabs)
    fb = orientation_facts(V, "shelf_on_bed", topology=bad)
    assert fb["hole_orientations"]["motor_face.clearance_dia_mm"] == "horizontal"

    # --- refuses loudly on garbage orientations (callers catch + go conservative)
    for garbage in ("upside", 42, (0, 0, 0), (1, 2), None, {"up": 1}):
        try:
            resolve_orientation(garbage)
            raise AssertionError(f"accepted garbage orientation {garbage!r}")
        except ValueError:
            pass

    # --- a non-bracket reason set invents NO slab geometry --------------------
    fz = orientation_facts({}, "shelf_on_bed")
    assert fz["hole_orientations"] == {} and fz["exact"] is False
    assert fz["down_faces"][0]["kind"] == "machine_gated"

    # --- deterministic + JSON-clean (manifest-ready facts) --------------------
    f1 = orientation_facts(V, "shelf_on_bed")
    assert f1 == orientation_facts(V, "shelf_on_bed")
    json.loads(json.dumps(f1))

    print("print_orientation.py self-tests passed (facts only; no capability numbers).")
    print("  shelf_on_bed / wall_back_on_bed / on_side: the L self-supports (both "
          "slab undersides on the bed); only the bores bridge.")
    print("  shelf_up / wall_front_down: cantilever spans 40.0 / 43.0 mm at 90deg "
          "-- exact interval arithmetic from the reasons, no kernel.")
    print("  Oblique orientations: holes conservative + flagged; slab support "
          "honestly machine-gated, never approximated.")
    print("  CONTAINER-VERIFIED; topology mirror NOT yet machine-probed against "
          "the built solid.")
