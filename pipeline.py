"""
pipeline.py  --  Day 6 orchestrator  (bible section 4 pipeline, viewer-agnostic).

ONE pure-Python entry point the wrapper calls:

    run(intent_text) -> dict envelope

It wires the five already-trusted layers (ai_spec -> rules -> day3_bracket ->
validate, all carrying provenance) into a single call, and shapes the result
into a flat dict the UI renders. It adds NO new logic to those layers -- no
geometry, no reasons, no provenance. It only SEQUENCES them and packages the
three outcomes the spine (section 3.8) can produce:

    status "ok"      -> a built, validated part + its driven_by trace
    status "refused" -> a reason the system won't honour or won't invent (#2)
    status "error"   -> something genuinely broke (API down, invariant violated)

WHY THE HEAVY IMPORTS ARE LAZY (inside the seam functions, not at module top):
this module then imports instantly with neither Gemini nor build123d present,
so every branch of run() can be exercised against stubs in a container that has
no CAD kernel and no API key. The day's gate still closes only on the user's
Windows machine -- this just de-risks the wiring first.
"""

import os
import uuid
from math import isclose

OUTDIR = "outputs"


# ---------------------------------------------------------------------------
# Seams: the ONLY four points that touch the heavy / networked layers. Kept as
# module-level functions so a control-flow test can monkeypatch them and drive
# run() through every branch without build123d or a GEMINI_API_KEY. Production
# imports the real thing lazily, on first call.
# ---------------------------------------------------------------------------
def _emit_spec(intent_text):
    """text -> spec dict, with the prime-invariant guard applied (it raises if a
    computed dimension ever leaks into the spec)."""
    from ai_spec import emit_spec, assert_no_smuggled_dimensions
    spec = emit_spec(intent_text)
    assert_no_smuggled_dimensions(spec)
    return spec


def _resolve(spec):
    from rules import resolve
    return resolve(spec)


def _buildable(spec):
    """Day-9 graceful-failure gate. spec -> None if the resolved reasons describe
    a part the builder can place, else a clean refusal dict naming what's missing
    in English. PURE (claims.py imports no kernel), so it runs in the dep-free
    control-flow test too; kept a seam so that test can still stub it out."""
    from claims import buildability
    return buildability(spec)


def _conflict_report(spec):
    """Day-9 section-3.7 gate. spec -> the geometric conflict report (envelope vs
    interface, localized + costed) or None if feasible. PURE arithmetic on the
    resolved reasons -- the kernel is never touched, exactly as section 3.4
    promised ('conflicts detectable by arithmetic BEFORE the kernel is called')."""
    from claims import conflict_report
    return conflict_report(spec)


def _build(spec, stem):
    """spec -> (part, values, export_info). Raises BracketRefused (from
    day3_bracket) if the spec can't be honoured into geometry."""
    from day3_bracket import build_bracket, export_and_validate
    from build123d import export_gltf
    part, values, _layout = build_bracket(spec)
    info = export_and_validate(part, stem, outdir=OUTDIR)
    # A GLB *purely* for the embedded web viewer. STL renders unreliably in the
    # Svelte-rebuilt Model3D component (it receives the file but won't draw it);
    # GLB -- "the JPEG of 3D", built for WebGL -- is what three.js loads most
    # reliably. STEP/STL remain the real deliverables; this is presentation only,
    # so day3_bracket (the gated core) stays untouched. If the GLB export ever
    # fails, glb stays None and the viewer falls back to the STL.
    glb_path = os.path.join(OUTDIR, stem + ".glb")
    ok = export_gltf(part, glb_path, binary=True)
    info["glb"] = glb_path if ok else None
    return part, values, info


def _validate(part, spec):
    from validate import validate
    return validate(part, spec)


# ---------------------------------------------------------------------------
# Result shapers: pure, no heavy deps, directly unit-testable.
# ---------------------------------------------------------------------------
def _driven_by(values):
    """{name: DrivenValue} -> sorted list of flat dicts in the LOCKED section-3.6
    shape. Reads attributes rather than calling .to_dict() so the envelope
    matches 3.6 exactly regardless of provenance.py's serialisation choices."""
    out = []
    for name in sorted(values):
        dv = values[name]
        db = dv.driven_by
        out.append({
            "name": name,
            "value": dv.value,
            "unit": dv.unit,
            "driven_by": {
                "role": db.role,
                "source_type": db.source_type,
                "source_id": db.source_id,
                "bound_by": db.bound_by,
                "explanation": db.explanation,
            },
        })
    return out


def _refused(reason, unresolved, spec, conflict=None):
    return {
        "status": "refused",
        "reason": reason,
        # unresolved is a tuple of (kind, ref) tuples; flatten to lists so the
        # envelope is plain JSON the UI can render directly.
        "unresolved": [list(u) for u in unresolved],
        # The Day-9 geometric conflict report (section 3.7): present only when the
        # refusal is an infeasible claim set (envelope vs interface), None for the
        # lookup-level refusals. An additive field -- a refusal stays a refusal
        # (spine behaviour #2); this just carries the localized clash + trade space.
        "conflict": conflict,
        "spec": spec,
    }


def _errored(message, spec=None):
    return {"status": "error", "message": message, "spec": spec}


def _same_value(a, b):
    """Float-safe equality, matching rules.py's tolerance."""
    return isclose(a, b, rel_tol=0, abs_tol=1e-9)


def diff_traces(before, after):
    """Compare two driven_by lists (the LOCKED §3.6 flat shape that _driven_by
    produces) into the four buckets the live-recompute story needs:

        changed -- present in both; value AND/OR reason differs
        held    -- present in both; identical  (the mic-drop: 'this didn't move
                   BECAUSE its reason didn't' -- e.g. the wall face when only the
                   motor standard changed)
        added   -- only in `after`  (a key the new reasons emit and the old didn't)
        removed -- only in `before`

    PURE shaper: it authors no geometry, no reasons, no provenance -- it only
    COMPARES two already-produced envelopes. Same genre as _driven_by, so it
    lives here and is unit-testable with no heavy deps.

    Each `changed` entry keeps old/new value plus the full old/new driven_by, and
    flags WHICH moved (`value_changed`, `reason_changed`) so the UI can say e.g.
    'NEMA17 -> NEMA23' next to '31.0 -> 47.14'."""
    bmap = {d["name"]: d for d in before}
    amap = {d["name"]: d for d in after}
    changed, held = [], []
    for name in sorted(bmap.keys() & amap.keys()):
        b, a = bmap[name], amap[name]
        bdb, adb = b["driven_by"], a["driven_by"]
        value_changed = not _same_value(b["value"], a["value"])
        # The "reason" is every part of driven_by that explains WHY the value is
        # what it is. If any of it moved, the value's justification moved.
        reason_changed = any(bdb[k] != adb[k] for k in
                             ("role", "source_type", "source_id", "bound_by", "explanation"))
        if value_changed or reason_changed:
            changed.append({
                "name": name,
                "unit": a["unit"],
                "old_value": b["value"],
                "new_value": a["value"],
                "old": bdb,
                "new": adb,
                "value_changed": value_changed,
                "reason_changed": reason_changed,
            })
        else:
            held.append(a)
    added = [amap[n] for n in sorted(amap.keys() - bmap.keys())]
    removed = [bmap[n] for n in sorted(bmap.keys() - amap.keys())]
    return {"changed": changed, "held": held, "added": added, "removed": removed}


# ---------------------------------------------------------------------------
# The orchestrator.
# ---------------------------------------------------------------------------
def run(intent_text):
    """Plain English in; a single envelope dict out. Never raises for an
    expected outcome -- a refusal and an error are RETURNED, so the UI always
    has something honest to show.

    This is the AI front door: text -> spec (the AI's ONLY job), then hand the
    spec to run_spec() for everything downstream. The Day-7 recompute path skips
    this entirely and calls run_spec() with an edited spec, so the AI is never
    in the recompute loop -- a reason changes, geometry follows deterministically,
    with no model re-interpretation between."""

    # text -> spec. A real API failure or a smuggled dimension is an ERROR --
    # surfaced, never swallowed. (Everything after the spec lives in run_spec.)
    try:
        spec = _emit_spec(intent_text)
    except AssertionError as e:                 # the prime-invariant guard bit
        return _errored(f"prime-invariant violation (a dimension leaked into the spec): {e}")
    except Exception as e:                       # API down / bad key / empty response
        return _errored(f"could not turn the intent into a spec: {e}")

    return run_spec(spec)


def run_spec(spec):
    """A SPEC in (no AI), the same envelope out. Shared by the English path
    (run) and the Day-7 dropdown recompute. Identical behaviour to the old
    post-AI tail of run() -- this is a factoring, not new logic.

    The recompute mutates ONE reason in an already-emitted spec (e.g. standard
    NEMA17 -> NEMA23, material PLA -> aluminium) and calls this; the AI's
    classification work (hardness, canonical ids) was done once at emit time and
    a categorical reason-edit never invalidates it, so no re-emit is needed."""

    # 1. reasons -> numbers. An un-encoded standard or a missing mating spacing
    #    is a REFUSAL (spine #2): the system declines rather than inventing.
    res = _resolve(spec)
    if not res.ok():
        return _refused(
            "the spec names reasons this system can't honour or won't invent",
            res.unresolved, spec)

    # 1b. GRACEFUL FAILURE (Day 9): every NAMED reason resolved, but did the
    #     reasons describe a part we can actually build? An under-specified or
    #     non-fabrication intent ("mount a banana") resolves to nothing buildable
    #     -- refuse cleanly, naming what's missing, rather than letting it fall
    #     through to a cryptic builder error. No kernel touched.
    gap = _buildable(spec)
    if gap is not None:
        return _refused(gap["reason"], res.unresolved, spec)

    # 1c. GEOMETRIC CONFLICT (Day 9, section 3.7): the reasons are all known and
    #     all individually fine, but cannot co-exist in space (a stated envelope
    #     vs the footprint the standard forces). Detected by ARITHMETIC before the
    #     kernel runs (section 3.4); refuse with the localized clash + costed
    #     resolutions. This is spine behaviour #2 (Refuse) at the geometric level.
    conflict = _conflict_report(spec)
    if conflict is not None:
        return _refused(
            "the reasons are all valid but cannot fit together in space: "
            + conflict["reason"],
            res.unresolved, spec, conflict=conflict)

    # 2. numbers -> solid + STEP/STL. A fresh stem per build so a recompute
    #    writes a new file (the 3D viewer reloads it instead of caching a stale
    #    one). build_bracket re-checks ok() and raises BracketRefused on
    #    anything unbuildable -- treat that as a refusal, not a crash.
    stem = f"bracket_{uuid.uuid4().hex[:8]}"
    try:
        part, values, info = _build(spec, stem)
    except Exception as e:
        # Match by class NAME, not isinstance: importing BracketRefused here
        # would pull in build123d and break the dep-free control-flow test.
        if type(e).__name__ == "BracketRefused":
            return _refused(str(e), res.unresolved, spec)
        return _errored(f"the build failed unexpectedly: {e}", spec)

    # 3. independent check of the built solid (trust the layers, still verify).
    report = _validate(part, spec)

    # 4. package the win: the part, where to see it, and WHY every number is
    #    what it is -- the driven_by trace, which is the whole point.
    return {
        "status": "ok",
        "spec": spec,
        "stl_path": info["stl"],
        "glb_path": info["glb"],          # for the viewer; None -> app falls back to STL
        "step_path": info["step"],
        "volume_mm3": info["volume_mm3"],
        "bbox_mm": list(info["bbox_mm"]),
        "validation": report.to_dict(),
        "validation_passed": report.all_passed(),
        "driven_by": _driven_by(values),
    }
