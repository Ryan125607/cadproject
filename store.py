"""
store.py  --  manifest persistence: audit trail + idempotent re-quote  (Phase A).

Two product needs, one mechanism (the design fingerprint):

  AUDIT TRAIL  -- a manufacturing service must keep, per submitted design, the
  full manifest (reasons + provenance + validation + fingerprint) so any part it
  produced can be traced back to WHY every number is what it is. Persist by
  fingerprint and you have a content-addressed record: the file name IS the
  design's identity.

  IDEMPOTENT RE-QUOTE  -- the same reasons must not re-run the kernel (a quote is
  asked for repeatedly). Because the fingerprint comes from the PURE resolve()
  trace, we can compute it and check the cache BEFORE building -- so a repeat
  spec returns the stored manifest with NO OpenCascade call. The kernel runs only
  on a genuine cache MISS. This is the determinism guarantee turned into a
  performance + cost guarantee.

PURE except the actual build (behind service.submit) and file I/O. Stores ONLY
`ok` manifests (a refusal/error is not a reusable design). Self-test runs fully
in-container with the kernel seam stubbed.

HONESTY: CONTAINER-VERIFIED (synthetic/stubbed envelopes, real fingerprints from
the pure resolve()); NOT MACHINE-VALIDATED; not wired into api/cli yet (one-line
opt-in when Phase A closes). Last-write-wins on the rare hash race (same design,
same content -> harmless).
"""

from __future__ import annotations

import json
import os

from rules import resolve
from pipeline import _driven_by
from contract import design_fingerprint
from service import submit

DEFAULT_STORE = "manifests"


def fingerprint_if_buildable(spec) -> str | None:
    """The design fingerprint computed PURELY from the reasons, or None if the
    spec doesn't resolve cleanly (an un-encoded standard etc. -> no cacheable
    design). No kernel. This is the pre-build cache key."""
    try:
        res = resolve(spec)
    except (TypeError, ValueError):
        return None
    if not res.ok():
        return None
    return design_fingerprint(_driven_by(res.values))


def path_for(fingerprint: str, store_dir: str = DEFAULT_STORE) -> str:
    if not fingerprint or any(c in fingerprint for c in r'/\.. '):
        raise ValueError(f"unsafe fingerprint for a path: {fingerprint!r}")
    return os.path.join(store_dir, f"{fingerprint}.json")


def load_manifest(fingerprint: str, store_dir: str = DEFAULT_STORE):
    """The stored manifest for a fingerprint, or None if not present."""
    try:
        with open(path_for(fingerprint, store_dir), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def store_manifest(manifest: dict, store_dir: str = DEFAULT_STORE) -> str | None:
    """Persist an `ok` manifest under its own design fingerprint. Returns the
    path, or None if the manifest isn't a fingerprintable `ok` result."""
    fp = manifest.get("design_fingerprint")
    if manifest.get("status") != "ok" or not fp:
        return None
    os.makedirs(store_dir, exist_ok=True)
    p = path_for(fp, store_dir)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, sort_keys=True, indent=2)
    return p


def submit_cached(spec, store_dir: str = DEFAULT_STORE):
    """Idempotent submit. Returns (manifest, cache_hit). On a hit the kernel is
    NOT invoked -- the stored manifest is returned. On a miss it submits, stores
    an `ok` result, and returns it."""
    fp = fingerprint_if_buildable(spec)
    if fp is not None:
        cached = load_manifest(fp, store_dir)
        if cached is not None:
            return cached, True
    manifest = submit(spec)                 # the only (possibly) heavy call
    store_manifest(manifest, store_dir)     # no-op unless it's an ok result
    return manifest, False


# ===========================================================================
# Self-test -- run directly:  python3 store.py
# ===========================================================================
if __name__ == "__main__":
    import sys
    import tempfile
    import service as _service

    SPEC = {
        "requirements": {"load_case": "light", "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2, "spacing_mm": 30,
             "hardness": "required"},
        ],
        "process": {"method": "FDM", "material": "PLA"},
    }

    # The cache key is pure: it matches the manifest's own fingerprint and is
    # stable across calls, with NO kernel.
    fp = fingerprint_if_buildable(SPEC)
    assert fp and fp == fingerprint_if_buildable(SPEC)

    builds = {"n": 0}

    def _counting_ok(spec):
        builds["n"] += 1                    # counts real "kernel" invocations
        return {"status": "ok", "spec": spec, "stl_path": "o/x.stl", "glb_path": None,
                "step_path": "o/x.step", "volume_mm3": 9749.2, "bbox_mm": [43.0, 43.0, 46.0],
                "validation": {"verdict": "PASS"}, "validation_passed": True,
                "driven_by": _driven_by(resolve(spec).values)}

    orig = _service._run_spec
    try:
        _service._run_spec = _counting_ok
        with tempfile.TemporaryDirectory() as d:
            m1, hit1 = submit_cached(SPEC, d)
            assert m1["status"] == "ok" and hit1 is False and builds["n"] == 1
            assert m1["design_fingerprint"] == fp        # stored under the pure key

            # second identical submit -> cache HIT, NO new build
            m2, hit2 = submit_cached(SPEC, d)
            assert hit2 is True and builds["n"] == 1     # builder NOT called again
            assert m2 == m1                              # byte-identical manifest

            # a different design -> miss, new build, separately stored
            heavy = {**SPEC, "requirements": {"load_case": "heavy", "safety_factor": 2.0}}
            m3, hit3 = submit_cached(heavy, d)
            assert hit3 is False and builds["n"] == 2
            assert m3["design_fingerprint"] != fp
            assert len(os.listdir(d)) == 2               # two distinct designs on disk

            # a REFUSAL is not cached
            _service._run_spec = lambda s: {"status": "refused", "reason": "no",
                                            "conflict": None,
                                            "unresolved": [["interface_standard", "NEMA34"]],
                                            "spec": s}
            bad = {**SPEC, "interfaces": [{"id": "motor_face", "standard": "NEMA34"}]}
            mr, hitr = submit_cached(bad, d)
            assert mr["status"] == "refused" and hitr is False
            assert store_manifest(mr, d) is None
            assert len(os.listdir(d)) == 2               # nothing new stored
    finally:
        _service._run_spec = orig

    # path safety
    for bad_fp in ("../etc", "a/b", "x..y", ""):
        try:
            path_for(bad_fp)
            raise AssertionError(f"expected rejection of {bad_fp!r}")
        except ValueError:
            pass

    print("store.py self-tests passed.")
    print(f"  Idempotent re-quote: identical spec -> cache hit, kernel NOT re-run "
          f"(fingerprint {fp}).")
    print("  Audit trail: each distinct design persisted under its fingerprint; "
          "refusals not cached. CONTAINER-VERIFIED.")
