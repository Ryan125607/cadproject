"""
test_day8.py -- de-risks the Day-8 OPTIMIZE-within-reason logic with neither
build123d nor a key, exactly as Days 6-7 verified their logic against stubs. The
day's gate (a real heavy-load part that builds + validates) still closes only on
the user's Windows machine -- this proves the reasoning first.

Covers (all pure -- resolve(), the cantilever functions, and pipeline's pure
shapers import no CAD kernel):
  A. The first-order cantilever math: sigma = 6*W*L/(b*t^2), and the inverse
     min-thickness solve, against hand-computed numbers.
  B. resolve()'s wall decision: light load sits at the manufacturing FLOOR
     (role 'derived', stress not binding); moderate/heavy are pushed off it by
     stress (role 'optimized', bound_by named) -- for both the PLA and the
     aluminium arms. The optimized wall obeys the keystone (it names its bound).
  C. The light -> heavy recompute, expressed as a driven_by diff: the wall lands
     in 'changed' (value AND reason moved, derived->optimized), and every other
     value HELDs because only the load reason changed. This is the data-level
     form of the Day-8 mic-drop: one reason edited -> one value follows, with the
     structured provenance flipping role to 'optimized' and naming what stopped it.

Run:  python3 test_day8.py
"""
from math import isclose
import rules
import pipeline


def close(a, b, tol=1e-2):
    return isclose(a, b, rel_tol=0, abs_tol=tol)


# The locked demo specs (section 3.1 shape). Only the load_case is varied.
def _spec(standard, method, material, load):
    return {
        "requirements": {"load_case": load, "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": standard, "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2,
             "spacing_mm": 30, "hardness": "required"},
        ],
        "process": {"method": method, "material": material},
    }


NEMA17_PLA = lambda load: _spec("NEMA17", "FDM", "PLA", load)
NEMA23_ALU = lambda load: _spec("NEMA23", "CNC", "aluminium", load)


# === A. the cantilever math ==================================================
def test_cantilever_stress_formula():
    # sigma = 6 W L / (b t^2). W=200N, L=21.5mm, b=43mm, t=4.90mm
    # = 6*200*0.0215 / (0.043 * 0.0049^2) Pa = ... ~25 MPa (at the allowable).
    s = rules.cantilever_stress_mpa(4.90, 200.0, 21.5, 43.0)
    assert close(s, 25.0, tol=0.2), s
    # thicker wall -> lower stress (1/t^2)
    assert rules.cantilever_stress_mpa(9.80, 200.0, 21.5, 43.0) < s / 3.9

def test_min_thickness_inverse():
    # the min thickness for a given allowable must reproduce that allowable
    t = rules.min_thickness_for_stress_mm(200.0, 21.5, 43.0, 25.0)
    assert close(t, 4.90, tol=0.02), t
    back = rules.cantilever_stress_mpa(t, 200.0, 21.5, 43.0)
    assert close(back, 25.0, tol=0.1), back

def test_allowable_is_yield_over_sf():
    assert close(rules.allowable_stress_mpa(50.0, 2.0), 25.0)
    assert close(rules.allowable_stress_mpa(270.0, 2.0), 135.0)

def test_cantilever_geometry_from_reasons():
    # lever/width are composed from the SAME motor reasons the builder uses.
    vals = rules.resolve(NEMA17_PLA("light")).values
    lever, width = rules.cantilever_geometry(vals)
    assert close(lever, 21.5) and close(width, 43.0)   # shelf_d=max(42.3,31+12)=43
    vals23 = rules.resolve(NEMA23_ALU("light")).values
    lever23, width23 = rules.cantilever_geometry(vals23)
    assert close(lever23, 33.57) and close(width23, 67.14)  # max(56.4,47.14+20)


# === B. resolve()'s floor-vs-optimize decision ===============================
def _wall(spec):
    return rules.resolve(spec).values["wall_thickness_mm"]

def test_light_sits_at_floor_derived():
    for spec, floor in [(NEMA17_PLA("light"), 3.0), (NEMA23_ALU("light"), 1.0)]:
        w = _wall(spec)
        assert close(w.value, floor), (w.value, floor)
        assert w.driven_by.role == "derived"        # a lookup -- stress has margin
        assert w.driven_by.bound_by is None

def test_heavier_load_optimizes_off_the_floor():
    # PLA arm: moderate 3.46, heavy 4.90 -- both optimized, both name their bound
    wm = _wall(NEMA17_PLA("moderate"))
    assert close(wm.value, 3.46) and wm.driven_by.role == "optimized"
    wh = _wall(NEMA17_PLA("heavy"))
    assert close(wh.value, 4.90) and wh.driven_by.role == "optimized"
    # aluminium arm (stronger + wider): heavy only needs ~2.11mm (the bible's
    # section 3.6 hero number) -- material dominates geometry.
    wa = _wall(NEMA23_ALU("heavy"))
    assert close(wa.value, 2.11), wa.value
    assert wa.driven_by.role == "optimized"

def test_optimized_wall_obeys_the_keystone():
    # an 'optimized' value MUST name what bounded it (provenance enforces this).
    for spec in (NEMA17_PLA("heavy"), NEMA23_ALU("moderate")):
        db = _wall(spec).driven_by
        assert db.role == "optimized"
        assert db.source_type == "objective"
        assert db.source_id == "minimize_mass"
        assert db.bound_by == "stress <= yield/SF"
        assert db.explanation.strip()

def test_optimized_wall_actually_satisfies_its_bound():
    # the number resolve() chose really does keep sigma <= allowable.
    spec = NEMA17_PLA("heavy")
    w = _wall(spec).value
    ctx = rules.stress_context(spec, rules.resolve(spec).values)
    sigma = rules.cantilever_stress_mpa(w, ctx["load_N"], ctx["lever_mm"], ctx["width_mm"])
    assert sigma <= ctx["allowable_mpa"] + 1e-6, (sigma, ctx["allowable_mpa"])

def test_optimized_never_under_the_floor():
    # even a tiny load can't take the wall below the manufacturing minimum.
    for spec in (NEMA17_PLA(l) for l in ("light", "moderate", "heavy")):
        vals = rules.resolve(spec).values
        assert vals["wall_thickness_mm"].value >= vals["min_wall_mm"].value - 1e-9


# === C. the light -> heavy recompute, as a driven_by diff ====================
def _trace(spec):
    """resolve -> the LOCKED section-3.6 flat driven_by list (pipeline's pure
    shaper). No build123d, no key -- the data the UI diffs."""
    return pipeline._driven_by(rules.resolve(spec).values)

def test_recompute_light_to_heavy_diff():
    before = _trace(NEMA17_PLA("light"))
    after = _trace(NEMA17_PLA("heavy"))
    d = pipeline.diff_traces(before, after)

    changed = {c["name"] for c in d["changed"]}
    held = {h["name"] for h in d["held"]}

    # ONLY the load reason moved, so ONLY the wall follows. Everything traceable
    # to the motor face, the wall face, and the process floor HELDs.
    assert changed == {"wall_thickness_mm"}, changed
    assert "motor_face.hole_spacing_mm" in held       # motor face untouched
    assert "wall_face.bolt_spacing_mm" in held        # wall face untouched
    assert "min_wall_mm" in held                       # the floor didn't move...
    assert d["added"] == [] and d["removed"] == []

    # the wall row: 3.00 -> 4.90 AND derived -> optimized, with a bound appearing.
    wall = next(c for c in d["changed"] if c["name"] == "wall_thickness_mm")
    assert wall["value_changed"] and wall["reason_changed"]
    assert close(wall["old_value"], 3.00) and close(wall["new_value"], 4.90)
    assert wall["old"]["role"] == "derived" and wall["new"]["role"] == "optimized"
    assert wall["old"]["bound_by"] is None
    assert wall["new"]["bound_by"] == "stress <= yield/SF"
    # the rhetorical kicker: the floor HELD at 3.0 while the wall climbed ABOVE it
    minwall = next(h for h in d["held"] if h["name"] == "min_wall_mm")
    assert close(minwall["value"], 3.0)

def test_recompute_material_swap_keeps_floor_story():
    # NEMA17/PLA/light -> NEMA23/alu/light (Day-7's story) still holds: the wall
    # stays 'derived' at the (new, lower) floor in BOTH, value moves 3.0 -> 1.0.
    before = _trace(NEMA17_PLA("light"))
    after = _trace(NEMA23_ALU("light"))
    d = pipeline.diff_traces(before, after)
    wall = next(c for c in d["changed"] if c["name"] == "wall_thickness_mm")
    assert wall["old"]["role"] == "derived" and wall["new"]["role"] == "derived"
    assert close(wall["old_value"], 3.0) and close(wall["new_value"], 1.0)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\nAll {len(tests)} Day-8 pure-logic tests passed (cantilever math + "
          "optimize/floor decision + recompute diff).")
    print("The optimize-within-reason behavior is sound on the data; the geometry "
          "gate closes on the user machine.")
