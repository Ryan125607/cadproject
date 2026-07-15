"""
validate.py  --  Day 4.  THE VALIDATION / REWARD LAYER  (bible section 4, Day 4).

Turns "it built" into "it built CORRECTLY". Given a finished solid and the spec
that was supposed to drive it, this layer asks the solid itself whether it
honours its reasons:

    * is every wall at least as thick as the manufacturing floor demands?
    * is every bolt hole actually present, on the pattern the standard dictates,
      and surrounded by material (not blown out past an edge)?
    * is there no missing material -- does the real volume match what the reasons
      say it must be?

THE DISCIPLINE (why this isn't circular):
    This layer never sees the builder's geometry math. It takes (part, spec),
    calls resolve(spec) ITSELF, independently derives where material and holes
    MUST be from the reasons, and then probes the actual fused solid. It shares
    nothing with day3_bracket except the spec and rules.py -- the source of
    truth for the *why*. So a builder that places a hole at the wrong coordinate
    cannot pass: the validator computes the RIGHT coordinate, probes there, and
    finds solid metal where a void was required.

It consumes the locked resolve()/DrivenValue contract unchanged. It adds no new
provenance concepts -- every check names the reason it is enforcing.
"""

from math import pi, isclose, cos, sin
from dataclasses import dataclass, field
from build123d import Box, Pos
from rules import (resolve, stress_context, cantilever_stress_mpa,
                   min_thickness_for_stress_mm)


# ---------------------------------------------------------------------------
# The report. A check knows its name, its verdict, the reason it enforces, and
# what it actually measured. all_passed() is the reward signal Day 5 will read.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    enforces: str          # the reason this check exists to protect
    detail: str            # what was measured / why it failed

    def to_dict(self):
        return {"name": self.name, "passed": self.passed,
                "enforces": self.enforces, "detail": self.detail}


@dataclass
class Report:
    checks: list = field(default_factory=list)

    def add(self, name, passed, enforces, detail):
        self.checks.append(Check(name, bool(passed), enforces, detail))

    def all_passed(self) -> bool:
        return all(c.passed for c in self.checks) and len(self.checks) > 0

    def to_dict(self):
        return {"verdict": "PASS" if self.all_passed() else "FAIL",
                "checks": [c.to_dict() for c in self.checks]}

    def show(self):
        print(f"  VERDICT: {'PASS' if self.all_passed() else 'FAIL'}")
        for c in self.checks:
            mark = "ok  " if c.passed else "FAIL"
            print(f"   [{mark}] {c.name:26s} {c.detail}")
            if not c.passed:
                print(f"          (enforces: {c.enforces})")


# ---------------------------------------------------------------------------
# Geometry probes. The only way this layer touches the solid -- a tiny test cube
# at a point tells us if there is material there; a thin column measures how much
# material it passes through (a thickness).
# ---------------------------------------------------------------------------
def _material_at(part, pt, size=0.6):
    """Volume of a small test cube at pt that lies inside the solid. ~0 = void."""
    inter = part & (Pos(*pt) * Box(size, size, size))
    try:
        return inter.volume
    except Exception:
        return 0.0


def _thickness_along(part, pt, axis):
    """Drill a thin column through pt along 'axis' (0=X,1=Y,2=Z); return how much
    solid it passes through -- the realized thickness there."""
    dims = [0.5, 0.5, 0.5]
    dims[axis] = 60.0
    inter = part & (Pos(*pt) * Box(*dims))
    try:
        bb = inter.bounding_box()
        return (bb.size.X, bb.size.Y, bb.size.Z)[axis]
    except Exception:
        return 0.0


VOID = 1e-4      # below this, a probe is sitting in empty space
SOLID = 0.05     # above this, a probe is sitting in material


# ---------------------------------------------------------------------------
# Independently re-derive WHERE material and holes must be, straight from the
# reasons. This deliberately mirrors the documented composition contract (bible
# section 4) rather than importing the builder's numbers -- that independence is
# the whole point of a validation layer.
# ---------------------------------------------------------------------------
def _expected(values):
    g = {k: values[k].value for k in values}
    s_m = g["motor_face.hole_spacing_mm"]
    m_m = g["motor_face.edge_margin_mm"]
    fp = g["motor_face.footprint_mm"]
    s_w = g["wall_face.bolt_spacing_mm"]
    m_w = g["wall_face.edge_margin_mm"]
    plate_w = max(fp, s_m + 2 * m_m)
    shelf_d = max(fp, s_m + 2 * m_m)
    wall_h = s_w + 2 * m_w
    cy = shelf_d / 2
    motor_holes = [(sx * s_m / 2, cy + sy * s_m / 2, g["motor_face.clearance_dia_mm"] / 2)
                   for sx in (-1, 1) for sy in (-1, 1)]
    pilot = (0.0, cy, g["motor_face.pilot_dia_mm"] / 2)
    wall_holes = [(0.0, wall_h / 2 - s_w / 2, g["wall_face.clearance_dia_mm"] / 2),
                  (0.0, wall_h / 2 + s_w / 2, g["wall_face.clearance_dia_mm"] / 2)]
    return dict(t=g["wall_thickness_mm"], min_wall=g["min_wall_mm"],
                plate_w=plate_w, shelf_d=shelf_d, wall_h=wall_h, cy=cy,
                motor_holes=motor_holes, pilot=pilot, wall_holes=wall_holes,
                c_m=g["motor_face.clearance_dia_mm"], pil=g["motor_face.pilot_dia_mm"],
                c_w=g["wall_face.clearance_dia_mm"], s_m=s_m, s_w=s_w)


def _ring_all_material(part, cx, cy, r, plane, z, n=8, gap=1.0):
    """Are all n points on a ring just outside radius r solid? plane is the pair
    of axes the hole lies in ('xy' shelf hole, axis Z; 'xz' wall hole, axis Y)."""
    rr = r + gap
    worst = None
    for i in range(n):
        a = 2 * pi * i / n
        if plane == "xy":
            pt = (cx + rr * cos(a), cy + rr * sin(a), z)
        else:  # 'xz' -- wall hole, fixed y = z arg, vary x and z
            pt = (cx + rr * cos(a), z, cy + rr * sin(a))
        v = _material_at(part, pt)
        if worst is None or v < worst:
            worst = v
    return worst


# ---------------------------------------------------------------------------
# The validator.
# ---------------------------------------------------------------------------
def validate(part, spec) -> Report:
    rep = Report()
    res = resolve(spec)

    # Reasons must all be honourable -- a part built on an unresolved reason is
    # already suspect (the builder should have refused).
    rep.add("reasons resolved", res.ok(),
            "every reason the spec names must be understood",
            "all reasons resolved" if res.ok()
            else "unresolved: " + ", ".join(f"{k}={v}" for k, v in res.unresolved))
    if not res.ok():
        return rep

    E = _expected(res.values)

    # --- 1. reason-level: the chosen wall must not undercut the process floor --
    rep.add("wall >= min_wall (reason)", E["t"] >= E["min_wall"] - 1e-9,
            "wall must meet the manufacturing minimum for the process+material",
            f"wall {E['t']:.2f} vs floor {E['min_wall']:.2f} mm")

    # --- 2. geometry: realized plate thickness measured off the actual solid ---
    wall_t = _thickness_along(part, (E["plate_w"] / 2 - max(E["min_wall"], 2),
                                     0, E["wall_h"] / 2), axis=1)
    shelf_t = _thickness_along(part, (0, E["shelf_d"] - 1.5, 0), axis=2)
    rep.add("wall plate thickness", isclose(wall_t, E["t"], abs_tol=0.05) and wall_t >= E["min_wall"] - 1e-9,
            "the built wall must actually be as thick as the reason says",
            f"measured {wall_t:.2f} mm (expected {E['t']:.2f}, floor {E['min_wall']:.2f})")
    rep.add("motor shelf thickness", isclose(shelf_t, E["t"], abs_tol=0.05) and shelf_t >= E["min_wall"] - 1e-9,
            "the built shelf must actually be as thick as the reason says",
            f"measured {shelf_t:.2f} mm (expected {E['t']:.2f})")

    # --- 2b. OPTIMIZE-within-reason check (spine #3): does the BUILT solid -----
    # actually honour the physics the wall claims to be bound by? We re-derive
    # the first-order cantilever model straight from the reasons (sharing
    # rules.py, the source of truth for the *why* -- never the builder's numbers)
    # and test it against the thickness MEASURED off the real solid. This is what
    # makes the optimize behavior trustworthy and not just an asserted label: a
    # wall that is too thin (unsafe) OR a "derived/floor" wall where stress
    # actually binds (mislabelled) both FAIL here. Honest scope: this is a
    # first-order analytical estimate (M*c/I), not FEA -- see rules.py.
    ctx = stress_context(spec, res.values)
    if ctx is not None:
        measured_t = min(wall_t, shelf_t)        # the thinner plate governs strength
        sigma = cantilever_stress_mpa(measured_t, ctx["load_N"],
                                      ctx["lever_mm"], ctx["width_mm"])
        allow = ctx["allowable_mpa"]
        # 5% band: honestly covers the ~0.05mm thickness-probe tolerance and the
        # first-order model -- NOT a fudge of the physics, a measurement margin.
        strong_enough = sigma <= allow * 1.05
        rep.add("wall meets stress limit (first-order)", strong_enough,
                "cantilever bending stress must stay under yield / safety factor",
                f"sigma ~{sigma:.1f} MPa at measured {measured_t:.2f} mm vs allowable "
                f"{allow:.1f} MPa ({ctx['load_case']} load ~{ctx['load_N']:.0f}N, "
                f"yield {ctx['yield_mpa']:.0f}/SF {ctx['sf']:g})")

        # Independently reproduce the floor-vs-stress decision and confirm the
        # wall's claimed ROLE matches which limit really binds.
        t_min = min_thickness_for_stress_mm(ctx["load_N"], ctx["lever_mm"],
                                            ctx["width_mm"], allow)
        role = res.values["wall_thickness_mm"].driven_by.role
        floor = E["min_wall"]
        if t_min > floor + 1e-9:
            # stress binds -> must be 'optimized' and sized ~ t_min (minimal mass)
            decision_ok = (role == "optimized"
                           and E["t"] >= t_min - 0.02
                           and E["t"] <= t_min + 0.05)
            detail = (f"stress binds (need ~{t_min:.2f} mm > floor {floor:.2f}); "
                      f"wall is {role} at {E['t']:.2f} mm")
        else:
            # floor binds -> must be 'derived' at the floor (stress has margin)
            decision_ok = (role == "derived" and isclose(E["t"], floor, abs_tol=0.02))
            detail = (f"floor binds (need only ~{t_min:.2f} mm <= floor {floor:.2f}); "
                      f"wall is {role} at {E['t']:.2f} mm")
        rep.add("wall bound by the correct limit", decision_ok,
                "the wall must be optimized where stress binds, at the floor where it doesn't",
                detail)

    # --- 3. geometry: every hole present, on pattern, surrounded by material ---
    def hole_check(label, x, y, r, plane, fixed_coord, enforces):
        axis = _material_at(part, (x, y, fixed_coord) if plane == "xy" else (x, fixed_coord, y))
        ring = _ring_all_material(part, x, y, r, plane, fixed_coord)
        open_ok = axis < VOID
        held_ok = ring is not None and ring > SOLID
        passed = open_ok and held_ok
        if not open_ok:
            why = f"axis NOT open (material {axis:.3f}) -- hole missing or off-pattern"
        elif not held_ok:
            why = f"hole not surrounded by material (ring {ring:.3f}) -- blown past an edge"
        else:
            why = f"open at axis, solid all around (ring {ring:.3f})"
        rep.add(label, passed, enforces, why)

    t = E["t"]
    for i, (hx, hy, hr) in enumerate(E["motor_holes"], 1):
        hole_check(f"motor bolt hole {i}/4", hx, hy, hr, "xy", t / 2,
                   f"NEMA bolt pattern: {E['s_m']:.2f}mm square")
    px, py, pr = E["pilot"]
    hole_check("pilot bore", px, py, pr, "xy", t / 2,
               f"pilot diameter {E['pil']:.1f}mm dictated by the standard")
    for i, (hx, hy, hr) in enumerate(E["wall_holes"], 1):
        hole_check(f"wall bolt hole {i}/2", hx, hy, hr, "xz", t / 2,
                   f"wall bolt spacing {E['s_w']:.0f}mm (fixed mating fact)")

    # --- 4. geometry: no missing material -- real volume vs reason-derived -----
    plate_w, shelf_d, wall_h = E["plate_w"], E["shelf_d"], E["wall_h"]
    wall_vol = plate_w * t * wall_h
    shelf_vol = plate_w * shelf_d * t
    overlap = plate_w * t * t                       # the shared corner, counted once
    holes_vol = (sum(pi * hr ** 2 * t for _, _, hr in E["motor_holes"])
                 + pi * (E["pil"] / 2) ** 2 * t
                 + sum(pi * hr ** 2 * t for _, _, hr in E["wall_holes"]))
    expected_vol = wall_vol + shelf_vol - overlap - holes_vol
    actual_vol = part.volume
    vol_ok = isclose(expected_vol, actual_vol, rel_tol=2e-3)
    rep.add("no missing material (volume)", vol_ok,
            "fused solid minus its holes must equal what the reasons add up to",
            f"expected {expected_vol:.1f} vs actual {actual_vol:.1f} mm^3 "
            f"(diff {abs(expected_vol - actual_vol):.2f})")

    # --- 5. geometry: overall extents match the reason-derived plate sizes -----
    bb = part.bounding_box()
    got = (bb.size.X, bb.size.Y, bb.size.Z)
    want = (plate_w, shelf_d, wall_h)
    bbox_ok = all(isclose(a, b, abs_tol=0.05) for a, b in zip(got, want))
    rep.add("bounding box matches reasons", bbox_ok,
            "overall size is a composition of the interface + margin reasons",
            f"got {tuple(round(v,2) for v in got)} vs "
            f"want {tuple(round(v,2) for v in want)} mm")

    return rep


# ---------------------------------------------------------------------------
# Self-test: PASS the two known-good parts, and PROVE the checks bite by FAILING
# three deliberately broken parts. A validator that can't fail anything is theatre.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    from build123d import BuildPart, Box as BBox, Cylinder, Locations, Mode
    from day3_bracket import build_bracket

    SPEC_A = {"requirements": {"load_case": "light", "safety_factor": 2.0},
              "interfaces": [{"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
                             {"id": "wall_face", "fastener": "M4", "count": 2,
                              "spacing_mm": 30, "hardness": "required"}],
              "process": {"method": "FDM", "material": "PLA"}}
    SPEC_B = {"requirements": {"load_case": "light", "safety_factor": 2.0},
              "interfaces": [{"id": "motor_face", "standard": "NEMA23", "hardness": "fixed"},
                             {"id": "wall_face", "fastener": "M4", "count": 2,
                              "spacing_mm": 30, "hardness": "required"}],
              "process": {"method": "CNC", "material": "aluminium"}}

    print("=" * 70, "\nGOOD PART A  --  NEMA17 / PLA\n", "=" * 70, sep="")
    partA, _, _ = build_bracket(SPEC_A)
    repA = validate(partA, SPEC_A); repA.show()
    assert repA.all_passed(), "the known-good NEMA17 part should pass"

    print("\n" + "=" * 70, "\nGOOD PART B  --  NEMA23 / aluminium\n", "=" * 70, sep="")
    partB, _, _ = build_bracket(SPEC_B)
    repB = validate(partB, SPEC_B); repB.show()
    assert repB.all_passed(), "the known-good NEMA23 part should pass"

    # A HEAVY-load part exercises the optimize-within-reason path: the wall is
    # pushed off the floor by stress, role 'optimized', and must PASS the new
    # stress checks (it is exactly as thick as the physics demands).
    SPEC_HEAVY = {"requirements": {"load_case": "heavy", "safety_factor": 2.0},
                  "interfaces": [{"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
                                 {"id": "wall_face", "fastener": "M4", "count": 2,
                                  "spacing_mm": 30, "hardness": "required"}],
                  "process": {"method": "FDM", "material": "PLA"}}
    print("\n" + "=" * 70, "\nGOOD PART C  --  NEMA17 / PLA / HEAVY (optimized wall)\n", "=" * 70, sep="")
    partC, valsC, _ = build_bracket(SPEC_HEAVY)
    print(f"  wall = {valsC['wall_thickness_mm'].value:.2f} mm  "
          f"({valsC['wall_thickness_mm'].driven_by.role})")
    repC = validate(partC, SPEC_HEAVY); repC.show()
    assert repC.all_passed(), "the optimized heavy-load part should pass (incl. stress checks)"
    assert valsC["wall_thickness_mm"].driven_by.role == "optimized"

    # ---- TAMPER 1: a bracket with NO holes drilled (builder "forgot" to cut) --
    def no_holes(spec):
        from rules import resolve as _r
        V = {k: dv.value for k, dv in _r(spec).values.items()}
        t = V["wall_thickness_mm"]
        s_m, m_m, fp = V["motor_face.hole_spacing_mm"], V["motor_face.edge_margin_mm"], V["motor_face.footprint_mm"]
        s_w, m_w = V["wall_face.bolt_spacing_mm"], V["wall_face.edge_margin_mm"]
        plate_w = max(fp, s_m + 2 * m_m); shelf_d = plate_w; wall_h = s_w + 2 * m_w
        with BuildPart() as bp:
            with Locations((0, t / 2, wall_h / 2)):
                BBox(plate_w, t, wall_h)
            with Locations((0, shelf_d / 2, t / 2)):
                BBox(plate_w, shelf_d, t)
        return bp.part

    # ---- TAMPER 2: motor bolt square shifted 5mm off-pattern -----------------
    def shifted_pattern(spec, dx=5.0):
        V = {k: dv.value for k, dv in resolve(spec).values.items()}
        t = V["wall_thickness_mm"]
        s_m, m_m, fp = V["motor_face.hole_spacing_mm"], V["motor_face.edge_margin_mm"], V["motor_face.footprint_mm"]
        pil, c_m = V["motor_face.pilot_dia_mm"], V["motor_face.clearance_dia_mm"]
        s_w, m_w, c_w = V["wall_face.bolt_spacing_mm"], V["wall_face.edge_margin_mm"], V["wall_face.clearance_dia_mm"]
        plate_w = max(fp, s_m + 2 * m_m); shelf_d = plate_w; wall_h = s_w + 2 * m_w
        with BuildPart() as bp:
            with Locations((0, t / 2, wall_h / 2)):
                BBox(plate_w, t, wall_h)
            with Locations((0, shelf_d / 2, t / 2)):
                BBox(plate_w, shelf_d, t)
            xy = [(sx * s_m / 2 + dx, shelf_d / 2 + sy * s_m / 2)   # shifted!
                  for sx in (-1, 1) for sy in (-1, 1)]
            with Locations(*[(x, y, t / 2) for x, y in xy]):
                Cylinder(c_m / 2, t + 4, mode=Mode.SUBTRACT)
            with Locations((0, shelf_d / 2, t / 2)):
                Cylinder(pil / 2, t + 4, mode=Mode.SUBTRACT)
            wz = [wall_h / 2 - s_w / 2, wall_h / 2 + s_w / 2]
            with Locations(*[(0, t / 2, z) for z in wz]):
                Cylinder(c_w / 2, t + 4, rotation=(90, 0, 0), mode=Mode.SUBTRACT)
        return bp.part

    print("\n" + "=" * 70, "\nBROKEN 1  --  holes never cut (expect FAIL)\n", "=" * 70, sep="")
    repN = validate(no_holes(SPEC_A), SPEC_A); repN.show()
    assert not repN.all_passed(), "a part with no holes must FAIL validation"

    print("\n" + "=" * 70, "\nBROKEN 2  --  motor pattern shifted 5mm (expect FAIL)\n", "=" * 70, sep="")
    repS = validate(shifted_pattern(SPEC_A), SPEC_A); repS.show()
    assert not repS.all_passed(), "an off-pattern part must FAIL validation"

    print("\n" + "=" * 70, "\nBROKEN 3  --  validate NEMA17 part against the NEMA23 spec (expect FAIL)\n", "=" * 70, sep="")
    repX = validate(partA, SPEC_B); repX.show()
    assert not repX.all_passed(), "the wrong part for the spec must FAIL validation"

    # ---- TAMPER 4: a wall too thin for its load -- the new stress check bites --
    # partA is built at the 3.0mm PLA floor (correct for LIGHT load). Judge it
    # against the HEAVY spec, which needs an optimized ~4.90mm wall: the solid is
    # under-thick, so 'wall meets stress limit' and 'wall bound by the correct
    # limit' must FAIL -- catching an unsafe part a floor-only check would pass.
    print("\n" + "=" * 70, "\nBROKEN 4  --  floor-thin wall under HEAVY load (expect FAIL on stress)\n", "=" * 70, sep="")
    repT = validate(partA, SPEC_HEAVY); repT.show()
    assert not repT.all_passed(), "a wall too thin for the load must FAIL validation"
    by_name = {c.name: c for c in repT.checks}
    assert not by_name["wall meets stress limit (first-order)"].passed, \
        "the stress check must catch the under-thick wall"

    print("\n" + "=" * 70)
    print("Day 4 (+ Day 8 stress) self-test passed: three good parts PASS, four "
          "broken parts FAIL.")
    print("The reward signal has teeth -- it catches a wrong pattern AND a wall "
          "too thin for its load.")
    print("=" * 70)
