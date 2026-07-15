"""
test_robustness.py  --  the service surface is TOTAL  (robustness gate).

The stated product priority is robustness/reliability. The single most important
robustness property of an integration surface is: NO INPUT MAKES IT CRASH. A
partner's malformed POST must come back as a structured manifest (status error,
code ERROR_BAD_REQUEST), never a 500-with-stack-trace or an unhandled exception.

This throws a broad battery of adversarial / malformed / hostile inputs at
`service.submit` and asserts, for EVERY one:
  - it returns a dict (never raises),
  - status is one of ok|refused|error,
  - outcome_code is in the documented taxonomy,
  - the result is JSON-serialisable (a partner can always return a body).

The kernel seam is stubbed to a benign `ok` so we test the SHAPE/boundary
handling, not the geometry (the build path is exercised elsewhere). Pure;
runs in-container with no kernel/key.

It also pins the intended contrast: `contract.build_manifest` raises LOUDLY on a
non-envelope (a programming error must surface), while `submit` is total on user
input (a request error is data). Two different audiences, two different rules.
"""

from __future__ import annotations

import json
import sys

import service as _service
from service import submit
from contract import build_manifest, OUTCOME_CODES


def _benign_ok(spec):
    return {"status": "ok", "spec": spec, "stl_path": "o/x.stl", "glb_path": None,
            "step_path": "o/x.step", "volume_mm3": 1.0, "bbox_mm": [1.0, 1.0, 1.0],
            "validation": {"verdict": "PASS"}, "validation_passed": True,
            "driven_by": [{"name": "w", "value": 1.0, "unit": "mm",
                           "driven_by": {"role": "derived", "source_type": "process",
                                         "source_id": "x", "bound_by": None,
                                         "explanation": "x"}}]}


# A deliberately hostile zoo of inputs. None of these should ever raise.
HOSTILE = [
    None, "", "not a dict", 0, 1, -1, 3.14, True, False, [], {}, (), set(),
    [1, 2, 3], {"interfaces": None}, {"interfaces": "x"}, {"interfaces": 5},
    {"interfaces": [None]}, {"interfaces": [{}]}, {"interfaces": [{"id": None}]},
    {"interfaces": [{"standard": "NEMA17"}]},                 # missing id
    {"interfaces": [{"id": "m"}], "process": []},             # process wrong type
    {"interfaces": [{"id": "m"}], "process": "FDM"},
    {"interfaces": [{"id": "m"}], "requirements": 7},
    {"interfaces": [{"id": "m"}], "envelope": "wide"},
    {"interfaces": [{"id": "m", "standard": 123}]},           # non-string standard
    {"interfaces": [{"id": "m", "standard": "NEMA17", "count": "two"}]},
    {"interfaces": [{"id": "m"}] * 1000},                     # many interfaces
    {"x": {"y": {"z": [{"deep": "nesting"}] * 50}}},          # junk shape
    {"interfaces": [{"id": "m", "standard": "N" * 100000}]},  # huge string
    {"interfaces": [{"id": "m\x00null", "standard": "NEMA17"}]},  # control char
    {"interfaces": [{"id": "\ud83d\ude00", "standard": "NEMA17"}]},  # emoji id
    {"interfaces": [{"id": "m", "extra": object().__class__.__name__}]},
]


def run():
    orig = _service._run_spec
    checked = 0
    try:
        _service._run_spec = _benign_ok
        for i, bad in enumerate(HOSTILE):
            try:
                m = submit(bad)
            except Exception as e:                 # the failure this gate exists to catch
                raise AssertionError(
                    f"submit() RAISED on hostile input #{i} ({type(bad).__name__}): {e!r}")
            assert isinstance(m, dict), f"#{i} not a dict"
            assert m.get("status") in ("ok", "refused", "error"), f"#{i} status {m.get('status')!r}"
            assert m.get("outcome_code") in OUTCOME_CODES, f"#{i} code {m.get('outcome_code')!r}"
            try:
                json.dumps(m)
            except (TypeError, ValueError) as e:
                raise AssertionError(f"#{i} manifest not JSON-serialisable: {e}")
            checked += 1

        # A WELL-FORMED but content-refused spec is a normal refused manifest,
        # not an error -- shape-valid, content-declined.
        _service._run_spec = lambda s: {"status": "refused", "reason": "no",
                                        "conflict": None,
                                        "unresolved": [["interface_standard", "NEMA34"]],
                                        "spec": s}
        m = submit({"interfaces": [{"id": "m", "standard": "NEMA34"}]})
        assert m["status"] == "refused" and m["outcome_code"] == "REFUSED_UNKNOWN_STANDARD"
        checked += 1
    finally:
        _service._run_spec = orig

    # CONTRAST: build_manifest is NOT total -- a non-envelope is a PROGRAMMING
    # error and must raise loudly (never silently produce a bogus manifest).
    for notenv in (None, "x", 42, {}, {"foo": 1}, {"status": "weird"}):
        try:
            build_manifest(notenv)
            raise AssertionError(f"build_manifest accepted a non-envelope: {notenv!r}")
        except (TypeError, ValueError):
            pass

    print(f"test_robustness.py passed: submit() is TOTAL over {checked} adversarial "
          "inputs (never raises, always a valid manifest).")
    print("  build_manifest correctly STILL raises on non-envelopes (programmer error, "
          "not user data).")
    return checked


if __name__ == "__main__":
    run()
    sys.exit(0)
