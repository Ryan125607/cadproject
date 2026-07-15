"""
test_day9.py -- de-risks the Day-9 PURE logic with neither build123d nor a key,
exactly as Days 6-8 verified their logic against stubs. The day's gate (a real
infeasible-spec refusal and a real built part, on the user's Windows machine)
still closes there; this proves the reasoning first.

Day 9 added two kernel-free gates to pipeline.run_spec, BETWEEN resolve() and the
build123d kernel:

  * BUILDABILITY (graceful failure): an under-specified / non-fabrication intent
    ("mount a banana") resolves to nothing buildable -> a CLEAN refusal naming
    what's missing, never a cryptic builder crash.
  * GEOMETRIC CONFLICT (bible section 3.7): reasons all resolve and every number
    is known, yet a stated envelope cannot contain the footprint a standard
    forces -> refuse with the localized clash + costed resolutions, detected by
    ARITHMETIC before the kernel is ever touched (section 3.4).

Covers:
  A. claims.py directly: buildability + spatial_claims + conflict_report.
  B. pipeline.run_spec: the two gates fire (and the kernel is NOT called), while
     a feasible spec passes both gates through to the build.
  C. pipeline.run: the English path inherits the graceful refusal via run_spec.
  D. the envelope is a first-class TRACED reason (shows up in driven_by).

Run:  python3 test_day9.py
"""
from math import isclose
import claims
import pipeline
import rules


def close(a, b, tol=1e-6):
    return isclose(a, b, rel_tol=0, abs_tol=tol)


# --- spec builders (the section-3.1 shape; only reasons, never a dimension) --
def _spec(standard="NEMA17", method="FDM", material="PLA", load="light",
          envelope=None, wall=True):
    s = {
        "part": "motor_mount_bracket",
        "requirements": {"function": "mount motor to wall",
                         "load_case": load, "safety_factor": 2.0},
        "interfaces": [{"id": "motor_face", "standard": standard, "hardness": "fixed"}],
        "process": {"method": method, "material": material},
    }
    if wall:
        s["interfaces"].append({"id": "wall_face", "fastener": "M4", "count": 2,
                                "spacing_mm": 30, "hardness": "required"})
    if envelope is not None:
        s["envelope"] = envelope
    return s


# tiny patcher (same shape as test_day7's) so the kernel seam can be made a tripwire
def _patch(monkey):
    saved = {k: getattr(pipeline, k) for k in monkey}
    for k, v in monkey.items():
        setattr(pipeline, k, v)
    return lambda: [setattr(pipeline, k, v) for k, v in saved.items()]


def _kernel_tripwire(spec, stem):
    raise AssertionError("the kernel (_build) must NOT be called when a gate refuses")


def _stub_info():
    return {"stl": "x.stl", "glb": "x.glb", "step": "x.step",
            "volume_mm3": 1.0, "bbox_mm": (1, 1, 1)}


# === A. claims.py directly ===================================================
def test_buildability_passes_a_full_spec():
    assert claims.buildability(_spec()) is None

def test_buildability_refuses_a_bannana():
    # no real interface at all -> nothing the builder can place
    banana = {"requirements": {"load_case": "light"},
              "interfaces": [{"id": "thing", "hardness": "required"}],
              "process": {"method": "FDM", "material": "PLA"}}
    b = claims.buildability(banana)
    assert b is not None
    assert "no motor interface" in b["reason"] and "no wall interface" in b["reason"]
    # an honest list of which reason-keys never resolved, for an engineer
    assert "motor_face.footprint_mm" in b["missing"]

def test_buildability_silent_on_unresolved_standard():
    # an un-encoded standard is a DIFFERENT refusal (unresolved), handled upstream
    assert claims.buildability(_spec(standard="NEMA99")) is None

def test_conflict_none_when_feasible():
    assert claims.conflict_report(_spec()) is None
    assert claims.conflict_report(_spec(envelope={"max_width_mm": 80})) is None

def test_conflict_nema17_in_40mm():
    rep = claims.conflict_report(_spec(envelope={"max_width_mm": 40}))
    assert rep is not None and rep["quantity"] == "width_mm"
    assert "envelope" in rep["between"]
    assert close(rep["required_min_mm"], 43.0)   # max(42.3, 31+2*6)
    assert close(rep["stated_max_mm"], 40.0)
    assert any(r.get("relax") == "envelope" for r in rep["resolutions"])

def test_conflict_rich_trade_space_nema23_in_50mm():
    rep = claims.conflict_report(_spec(standard="NEMA23", method="CNC",
                                       material="aluminium",
                                       envelope={"max_width_mm": 50}))
    assert rep is not None and close(rep["required_min_mm"], 67.14, 1e-2)
    downsizes = [r for r in rep["resolutions"] if r.get("change") == "motor_face"]
    assert downsizes and downsizes[0]["to"] == "NEMA17"      # NEMA17 (43mm) fits 50
    assert any(r.get("relax") == "envelope" for r in rep["resolutions"])


# === B. the two gates inside run_spec (kernel stubbed as a tripwire) =========
def test_run_spec_banana_refuses_before_kernel():
    undo = _patch({"_build": _kernel_tripwire})
    try:
        banana = {"requirements": {"load_case": "light"},
                  "interfaces": [{"id": "thing", "hardness": "required"}],
                  "process": {"method": "FDM", "material": "PLA"}}
        r = pipeline.run_spec(banana)
        assert r["status"] == "refused", r
        assert "build the bracket" in r["reason"]
        assert "no motor interface" in r["reason"]
        assert r.get("conflict") is None          # this is a buildability refusal, not a clash
    finally:
        undo()

def test_run_spec_geometric_conflict_refuses_before_kernel():
    undo = _patch({"_build": _kernel_tripwire})
    try:
        r = pipeline.run_spec(_spec(envelope={"max_width_mm": 40}))
        assert r["status"] == "refused", r
        assert r["conflict"] is not None
        c = r["conflict"]
        assert "envelope" in c["between"] and c["quantity"] == "width_mm"
        assert close(c["required_min_mm"], 43.0) and close(c["stated_max_mm"], 40.0)
        assert "cannot fit together in space" in r["reason"]
    finally:
        undo()

def test_run_spec_feasible_passes_gates_to_build():
    # real resolve + real gates, but the kernel + validator are stubbed: a
    # feasible spec must clear BOTH gates and reach the build (status ok).
    undo = _patch({
        "_build": lambda spec, stem: ("PART", rules.resolve(spec).values, _stub_info()),
        "_validate": lambda part, spec: type("R", (), {
            "to_dict": lambda self: {"verdict": "PASS", "checks": []},
            "all_passed": lambda self: True})(),
    })
    try:
        r = pipeline.run_spec(_spec())
        assert r["status"] == "ok", r
        assert r["validation_passed"] is True
        # the trace really came through (proof the gates didn't swallow it)
        names = [d["name"] for d in r["driven_by"]]
        assert "motor_face.hole_spacing_mm" in names
    finally:
        undo()

def test_run_spec_generous_envelope_still_builds():
    undo = _patch({
        "_build": lambda spec, stem: ("PART", rules.resolve(spec).values, _stub_info()),
        "_validate": lambda part, spec: type("R", (), {
            "to_dict": lambda self: {"verdict": "PASS", "checks": []},
            "all_passed": lambda self: True})(),
    })
    try:
        r = pipeline.run_spec(_spec(envelope={"max_width_mm": 80}))
        assert r["status"] == "ok", r
        # the envelope rode through as a traced reason
        names = [d["name"] for d in r["driven_by"]]
        assert "envelope.max_width_mm" in names
    finally:
        undo()


# === C. the English path (run) inherits the graceful refusal =================
def test_run_english_banana_refuses_cleanly():
    # stub ONLY the AI seam to emit a degenerate (non-fabrication) spec; the rest
    # of run() -> run_spec runs for real, with the kernel as a tripwire.
    banana_spec = {"requirements": {"load_case": "light"},
                   "interfaces": [{"id": "thing", "hardness": "required"}],
                   "process": {"method": "FDM", "material": "PLA"}}
    undo = _patch({"_emit_spec": lambda text: banana_spec, "_build": _kernel_tripwire})
    try:
        r = pipeline.run("mount a banana on my wall")
        assert r["status"] == "refused", r
        assert "no motor interface" in r["reason"]
    finally:
        undo()

def test_run_english_conflict_refuses_with_report():
    spec = _spec(envelope={"max_width_mm": 40})
    undo = _patch({"_emit_spec": lambda text: spec, "_build": _kernel_tripwire})
    try:
        r = pipeline.run("mount a NEMA17 in a 40mm-wide slot")
        assert r["status"] == "refused" and r["conflict"] is not None
        assert "envelope" in r["conflict"]["between"]
    finally:
        undo()


# === D. the envelope is a first-class TRACED reason ==========================
def test_envelope_is_a_traced_reason():
    vals = rules.resolve(_spec(envelope={"max_width_mm": 50})).values
    assert "envelope.max_width_mm" in vals
    dv = vals["envelope.max_width_mm"]
    assert close(dv.value, 50.0) and dv.unit == "mm"
    assert dv.driven_by.role == "fixed"
    assert dv.driven_by.source_id == "envelope"
    # it flows through pipeline's locked section-3.6 shaper unchanged
    trace = pipeline._driven_by(vals)
    row = next(d for d in trace if d["name"] == "envelope.max_width_mm")
    assert row["driven_by"]["source_id"] == "envelope"

def test_bad_envelope_value_is_surfaced_not_swallowed():
    # a non-positive or non-numeric envelope is a malformed reason -> unresolved,
    # never silently dropped or coerced.
    assert ("envelope", "max_width_mm=-5.0") in rules.resolve(
        _spec(envelope={"max_width_mm": -5})).unresolved
    assert not rules.resolve(_spec(envelope={"max_width_mm": -5})).ok()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\nAll {len(tests)} Day-9 pure-logic tests passed (buildability gate + "
          "section-3.7 geometric conflict, both before the kernel).")
    print("Graceful failure and the geometric refusal are sound on the data; "
          "the geometry gate closes on the user machine.")
