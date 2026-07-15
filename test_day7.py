"""
test_day7.py -- de-risks the Day-7 PURE logic with neither build123d nor a key,
exactly as Day 6 verified its seven branches against stubs. The day's gate still
closes only on the user's Windows machine; this just proves the wiring first.

Covers:
  A. run_spec() control flow: ok / refuse-at-resolve / refuse-at-build / error.
  B. run() still delegates (English path unchanged): smuggled-dim, API-down, ok.
  C. diff_traces(): a faithful NEMA17/PLA/light -> NEMA23/CNC+alu/light recompute
     sorts into changed / held / added / removed correctly -- the wall face HELDs.

Run:  python3 test_day7.py
"""
import types
import pipeline


# --- tiny stubs matching the real seam signatures ---------------------------
class _DB:
    def __init__(self, role, source_type, source_id, bound_by, explanation):
        self.role, self.source_type, self.source_id = role, source_type, source_id
        self.bound_by, self.explanation = bound_by, explanation

class _DV:
    def __init__(self, value, unit, db):
        self.value, self.unit, self.driven_by = value, unit, db

class _Res:
    def __init__(self, unresolved=()):
        self.unresolved = unresolved
    def ok(self):
        return not self.unresolved

class _Report:
    def __init__(self, passed=True):
        self._passed = passed
    def to_dict(self):
        return {"checks": [], "verdict": "pass" if self._passed else "fail"}
    def all_passed(self):
        return self._passed

class BracketRefused(Exception):
    pass

def _stub_values():
    return {"wall_thickness_mm": _DV(2.0, "mm",
            _DB("derived", "requirement", "load_light", None, "because light"))}

def _stub_info():
    return {"stl": "x.stl", "glb": "x.glb", "step": "x.step",
            "volume_mm3": 1234.5, "bbox_mm": (10, 10, 5)}


def _patch(monkey):
    """Apply a dict of seam -> callable onto the pipeline module, return undo."""
    saved = {k: getattr(pipeline, k) for k in monkey}
    for k, v in monkey.items():
        setattr(pipeline, k, v)
    return lambda: [setattr(pipeline, k, v) for k, v in saved.items()]


# === A. run_spec control flow ================================================
# Day 9 added two PURE seams to run_spec between resolve() and the kernel build:
# _buildable (graceful-failure gate) and _conflict_report (section-3.7 geometric
# conflict). Tests that drive run_spec PAST resolve must stub them inert here so
# they isolate the original branch under test; the gates get dedicated coverage
# in test_day9.py. (Same "stub every seam" philosophy this file already uses.)
_NO_GATES = {"_buildable": lambda spec: None, "_conflict_report": lambda spec: None}


def test_run_spec_ok():
    undo = _patch({
        "_resolve": lambda spec: _Res(),
        "_build": lambda spec, stem: ("PART", _stub_values(), _stub_info()),
        "_validate": lambda part, spec: _Report(True),
        **_NO_GATES,
    })
    try:
        r = pipeline.run_spec({"any": "spec"})
        assert r["status"] == "ok", r
        assert r["validation_passed"] is True
        assert r["volume_mm3"] == 1234.5
        assert r["glb_path"] == "x.glb" and r["step_path"] == "x.step"
        assert [d["name"] for d in r["driven_by"]] == ["wall_thickness_mm"]
    finally:
        undo()

def test_run_spec_built_but_fails_validation():
    undo = _patch({
        "_resolve": lambda spec: _Res(),
        "_build": lambda spec, stem: ("PART", _stub_values(), _stub_info()),
        "_validate": lambda part, spec: _Report(False),
        **_NO_GATES,
    })
    try:
        r = pipeline.run_spec({})
        assert r["status"] == "ok" and r["validation_passed"] is False
    finally:
        undo()

def test_run_spec_refuse_at_resolve():
    undo = _patch({"_resolve": lambda spec: _Res(unresolved=(("interface_standard", "NEMA34"),))})
    try:
        r = pipeline.run_spec({})
        assert r["status"] == "refused", r
        assert ["interface_standard", "NEMA34"] in r["unresolved"]
    finally:
        undo()

def test_run_spec_refuse_at_build():
    def boom(spec, stem):
        raise BracketRefused("cannot place motor_face on this topology")
    undo = _patch({"_resolve": lambda spec: _Res(), "_build": boom, **_NO_GATES})
    try:
        r = pipeline.run_spec({})
        assert r["status"] == "refused"
        assert "motor_face" in r["reason"]
    finally:
        undo()

def test_run_spec_unexpected_build_crash_is_error():
    def boom(spec, stem):
        raise RuntimeError("OpenCascade segfault-ish")
    undo = _patch({"_resolve": lambda spec: _Res(), "_build": boom, **_NO_GATES})
    try:
        r = pipeline.run_spec({})
        assert r["status"] == "error" and "unexpectedly" in r["message"]
    finally:
        undo()


# === B. run() still delegates (English path) =================================
def test_run_smuggled_dimension_is_error():
    def smuggled(t):
        raise AssertionError("dimension leaked")
    undo = _patch({"_emit_spec": smuggled})
    try:
        r = pipeline.run("some english")
        assert r["status"] == "error" and "prime-invariant" in r["message"]
    finally:
        undo()

def test_run_api_down_is_error():
    def down(t):
        raise Exception("503 backend unavailable")
    undo = _patch({"_emit_spec": down})
    try:
        r = pipeline.run("some english")
        assert r["status"] == "error" and "could not turn the intent" in r["message"]
    finally:
        undo()

def test_run_ok_delegates_to_run_spec():
    undo = _patch({
        "_emit_spec": lambda t: {"emitted": True},
        "_resolve": lambda spec: _Res(),
        "_build": lambda spec, stem: ("PART", _stub_values(), _stub_info()),
        "_validate": lambda part, spec: _Report(True),
        **_NO_GATES,
    })
    try:
        r = pipeline.run("mount a thing")
        assert r["status"] == "ok" and r["spec"] == {"emitted": True}
    finally:
        undo()


# === C. diff_traces on a faithful recompute ==================================
def _row(name, value, role, stype, sid, expl, bound=None, unit="mm"):
    return {"name": name, "value": value, "unit": unit,
            "driven_by": {"role": role, "source_type": stype, "source_id": sid,
                          "bound_by": bound, "explanation": expl}}

# NEMA17 / FDM+PLA / light / normal fit  (numbers straight from rules.py)
BEFORE = [
    _row("motor_face.hole_spacing_mm", 31.0, "derived", "interface", "NEMA17", "hole spacing from NEMA17"),
    _row("motor_face.pilot_dia_mm",    22.0, "derived", "interface", "NEMA17", "pilot from NEMA17"),
    _row("motor_face.footprint_mm",    42.3, "derived", "interface", "NEMA17", "footprint from NEMA17"),
    _row("motor_face.clearance_dia_mm", 3.4, "derived", "interface", "ISO273_M3_normal", "M3 normal"),
    _row("motor_face.edge_margin_mm",   6.0, "derived", "requirement", "edge_margin_M3", "2x M3"),
    _row("wall_face.clearance_dia_mm",  4.5, "derived", "interface", "ISO273_M4_normal", "M4 normal"),
    _row("wall_face.edge_margin_mm",    8.0, "derived", "requirement", "edge_margin_M4", "2x M4"),
    _row("wall_face.bolt_spacing_mm",  30.0, "fixed",   "interface", "wall_face", "stated mating fact"),
    _row("min_wall_mm",                 3.0, "derived", "process", "FDM_PLA", "min wall PLA/FDM"),
    _row("min_fillet_mm",               1.0, "derived", "process", "FDM_PLA", "min fillet PLA/FDM"),
    _row("wall_thickness_mm",           3.0, "derived", "requirement", "load_light", "light: at FDM/PLA floor 3.0mm"),
]
# NEMA23 / CNC+aluminium / light : motor face + process move, wall face HELDs
AFTER = [
    _row("motor_face.hole_spacing_mm", 47.14, "derived", "interface", "NEMA23", "hole spacing from NEMA23"),
    _row("motor_face.pilot_dia_mm",     38.1, "derived", "interface", "NEMA23", "pilot from NEMA23"),
    _row("motor_face.footprint_mm",     56.4, "derived", "interface", "NEMA23", "footprint from NEMA23"),
    _row("motor_face.clearance_dia_mm",  5.5, "derived", "interface", "ISO273_M5_normal", "M5 normal"),
    _row("motor_face.edge_margin_mm",   10.0, "derived", "requirement", "edge_margin_M5", "2x M5"),
    _row("wall_face.clearance_dia_mm",   4.5, "derived", "interface", "ISO273_M4_normal", "M4 normal"),
    _row("wall_face.edge_margin_mm",     8.0, "derived", "requirement", "edge_margin_M4", "2x M4"),
    _row("wall_face.bolt_spacing_mm",   30.0, "fixed",   "interface", "wall_face", "stated mating fact"),
    _row("min_wall_mm",                  1.0, "derived", "process", "CNC_aluminium", "min wall alu/CNC"),
    _row("min_fillet_mm",                0.5, "derived", "process", "CNC_aluminium", "min fillet alu/CNC"),
    _row("wall_thickness_mm",            1.0, "derived", "requirement", "load_light", "light: at CNC/aluminium floor 1.0mm"),
]

def test_diff_the_recompute():
    d = pipeline.diff_traces(BEFORE, AFTER)
    changed = {c["name"] for c in d["changed"]}
    held = {h["name"] for h in d["held"]}

    # the motor face + the process-driven walls moved (8 values)
    assert changed == {
        "motor_face.hole_spacing_mm", "motor_face.pilot_dia_mm",
        "motor_face.footprint_mm", "motor_face.clearance_dia_mm",
        "motor_face.edge_margin_mm", "min_wall_mm", "min_fillet_mm",
        "wall_thickness_mm",
    }, changed
    # the wall face HELD -- its reasons (M4, stated spacing) never changed
    assert held == {
        "wall_face.clearance_dia_mm", "wall_face.edge_margin_mm",
        "wall_face.bolt_spacing_mm",
    }, held
    assert d["added"] == [] and d["removed"] == []

    # spot-check the headline row: 31 -> 47.14 AND NEMA17 -> NEMA23
    hs = next(c for c in d["changed"] if c["name"] == "motor_face.hole_spacing_mm")
    assert hs["old_value"] == 31.0 and hs["new_value"] == 47.14
    assert hs["old"]["source_id"] == "NEMA17" and hs["new"]["source_id"] == "NEMA23"
    assert hs["value_changed"] and hs["reason_changed"]

    # wall_thickness: value moved (3->1) AND reason text moved, source_id same
    wt = next(c for c in d["changed"] if c["name"] == "wall_thickness_mm")
    assert wt["value_changed"] and wt["reason_changed"]
    assert wt["old"]["source_id"] == wt["new"]["source_id"] == "load_light"

def test_diff_added_and_removed():
    before = [_row("only_old", 1.0, "derived", "process", "X", "x")]
    after = [_row("only_new", 2.0, "derived", "process", "Y", "y")]
    d = pipeline.diff_traces(before, after)
    assert [r["name"] for r in d["added"]] == ["only_new"]
    assert [r["name"] for r in d["removed"]] == ["only_old"]
    assert d["changed"] == [] and d["held"] == []

def test_diff_identical_all_held():
    d = pipeline.diff_traces(BEFORE, BEFORE)
    assert d["changed"] == [] and d["added"] == [] and d["removed"] == []
    assert len(d["held"]) == len(BEFORE)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\nAll {len(tests)} Day-7 pure-logic tests passed "
          "(control flow + diff). Gate still closes on the user machine.")
