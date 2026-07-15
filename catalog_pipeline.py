"""
catalog_pipeline.py  --  THE FAMILY-AWARE ORCHESTRATOR  (catalog ingestion,
2026-07-14 build).

pipeline.py's `run_spec` is locked to ONE family (it imports day3_bracket
directly) and is Layer 1 / machine-gated -- "do NOT blind-edit" per
CODEBASE_MAP.md. Rather than edit it, this is a NEW, parallel orchestrator
that does the analogous job across ANY family in registry.REGISTRY, reusing
pipeline.py's own PURE shapers (`_driven_by`, `diff_traces`) so the envelope
shape and the diff semantics stay byte-identical to the ones already proven
-- not reinvented. The bracket family, run through here, produces the SAME
kind of envelope pipeline.run_spec would.

THE EDIT-DELTA LOOP (design brief §3): a base spec from the catalog, plus a
delta (a set of {path: new_value} edits, from typed English via edit_intent.py
or from a dropdown UI via registry.EditableField), recompiles to a new spec,
which resolves/builds/diffs exactly like the Day-7 recompute -- no AI in this
loop, same "the reason changes, geometry follows deterministically" guarantee
`pipeline.run_spec` already carries.

CONFORMANCE VALIDATION (design brief §4; real for 4 of 6 families as of the
2026-07-15 family-4 build): `bracket` reuses `validate.validate()` unchanged
(machine-gated, untouched). `plate`/`shaft_collar`/`bearing_housing` get NEW,
real conformance checks (`plate_family.check_plate_conformance`,
`shaft_collar_family.check_collar_conformance`,
`bearing_housing_family.check_bearing_housing_conformance`) reusing
validate.py's generic geometry probes -- declared reuse, not a validate.py
edit. `fastener`/`hex_nut` report `validation: {"verdict": "NOT_MODELLED",
...}` PERMANENTLY (2026-07-14: reclassified OUT-OF-CORE architecture proofs,
no fab-shop order exists for them, so no further conformance investment) --
an explicit decision, not silently-skipped future work.

OWNERSHIP: sole home of `run_family_spec`, `apply_delta`, `edit_and_recompute`
(per CODEBASE_MAP.md).
"""

from __future__ import annotations

import os
import uuid

import registry
from day3_bracket import export_and_validate
from pipeline import _driven_by, diff_traces, _refused, _errored

OUTDIR = "outputs"


# ---------------------------------------------------------------------------
# apply_delta: a base spec + {path: value} edits -> a new spec. Pure -- no
# kernel, no AI. Unknown paths / out-of-range indices fail LOUDLY (registry's
# get_path/set_path already refuse rather than silently no-op).
# ---------------------------------------------------------------------------
def apply_delta(spec: dict, delta: dict) -> dict:
    new_spec = spec
    for path, value in delta.items():
        new_spec = registry.set_path(new_spec, path, value)
    return new_spec


def _validate_bracket(part, spec):
    from validate import validate
    return validate(part, spec)


def run_family_spec(family: str, spec: dict) -> dict:
    """spec (a family's reason shape) -> the same ok/refused/error envelope
    shape pipeline.run_spec produces, generalised across any registered
    family. Never raises for an expected outcome."""
    template = registry.get(family)

    res = template.resolve_fn(spec)
    if not res.ok():
        return _refused(
            "the spec names reasons this system can't honour or won't invent",
            res.unresolved, spec)

    stem = f"{template.stem_prefix}_{uuid.uuid4().hex[:8]}"
    try:
        part, values, _layout = template.build_fn(spec)
    except Exception as e:
        if type(e).__name__ == template.refused_exc.__name__:
            return _refused(str(e), res.unresolved, spec)
        return _errored(f"the build failed unexpectedly: {e}", spec)

    try:
        info = export_and_validate(part, stem, outdir=OUTDIR)
    except Exception as e:
        return _errored(f"export/round-trip check failed: {e}", spec)

    from build123d import export_gltf
    glb_path = os.path.join(OUTDIR, stem + ".glb")
    ok = export_gltf(part, glb_path, binary=True)
    glb_path = glb_path if ok else None

    if family == "bracket":
        report = _validate_bracket(part, spec)
        validation, validation_passed = report.to_dict(), report.all_passed()
    elif family == "plate":
        from plate_family import check_plate_conformance
        report = check_plate_conformance(part, spec)
        validation, validation_passed = report.to_dict(), report.all_passed()
    elif family == "shaft_collar":
        from shaft_collar_family import check_collar_conformance
        report = check_collar_conformance(part, spec)
        validation, validation_passed = report.to_dict(), report.all_passed()
    elif family == "bearing_housing":
        from bearing_housing_family import check_bearing_housing_conformance
        report = check_bearing_housing_conformance(part, spec)
        validation, validation_passed = report.to_dict(), report.all_passed()
    else:
        # fastener/hex_nut: PERMANENTLY NOT_MODELLED (2026-07-14 checkpoint --
        # OUT-OF-CORE architecture proofs, no fab-shop order exists for these
        # parts, so no further conformance investment). Not "future work" the
        # way this note previously read -- an explicit, standing decision.
        validation = {"verdict": "NOT_MODELLED",
                     "note": f"the {family!r} family is an OUT-OF-CORE "
                             "architecture proof (2026-07-14 strategic "
                             "checkpoint), not product-surface coverage -- "
                             "conformance validation is permanently "
                             "deprioritized for it, not deferred. This "
                             "build's geometry is unchecked beyond the STEP "
                             "round-trip + one-solid/positive-volume "
                             "guarantee export_and_validate already gives."}
        validation_passed = None

    return {
        "status": "ok",
        "family": family,
        "spec": spec,
        "stl_path": info["stl"],
        "glb_path": glb_path,
        "step_path": info["step"],
        "volume_mm3": info["volume_mm3"],
        "bbox_mm": list(info["bbox_mm"]),
        "validation": validation,
        "validation_passed": validation_passed,
        "driven_by": _driven_by(values),
    }


def edit_and_recompute(family: str, base_spec: dict, delta: dict) -> dict:
    """The full edit loop: apply the delta, recompute, and diff against the
    base spec's own reasons -- the "you changed X; here's what else moved,
    and what didn't, and why" result the design brief names as the killer
    feature. Both the base and edited envelopes are real builds (this is the
    actual recompute, not a preview)."""
    new_spec = apply_delta(base_spec, delta)
    before = run_family_spec(family, base_spec)
    after = run_family_spec(family, new_spec)
    diff = None
    if before["status"] == "ok" and after["status"] == "ok":
        diff = diff_traces(before["driven_by"], after["driven_by"])
    return {"family": family, "delta": delta, "before": before, "after": after, "diff": diff}


# ===========================================================================
# Self-tests -- run directly:  py -3.12 catalog_pipeline.py
# ===========================================================================
if __name__ == "__main__":
    from catalog import sku_to_spec

    # --- bracket family: a real build + real validate.py check ---------------
    b_spec = sku_to_spec("BRKT-NEMA17")
    b_env = run_family_spec("bracket", b_spec)
    assert b_env["status"] == "ok"
    assert b_env["validation_passed"] is True
    assert b_env["volume_mm3"] > 0
    assert os.path.exists(b_env["step_path"])

    # --- fastener family: a real build; validation PERMANENTLY NOT_MODELLED --
    # (out-of-core architecture proof, 2026-07-14 -- not future work)
    f_spec = sku_to_spec("SHCS-M4x16")
    f_env = run_family_spec("fastener", f_spec)
    assert f_env["status"] == "ok"
    assert f_env["validation"]["verdict"] == "NOT_MODELLED"
    assert f_env["validation_passed"] is None
    assert os.path.exists(f_env["step_path"])

    # --- plate family: a real build + REAL conformance validation (2026-07-14)
    p_spec = sku_to_spec("PLATE-VESA75")
    p_env = run_family_spec("plate", p_spec)
    assert p_env["status"] == "ok"
    assert p_env["validation"]["verdict"] == "PASS"
    assert p_env["validation_passed"] is True
    assert os.path.exists(p_env["step_path"])

    # --- hex_nut family: a real build; validation PERMANENTLY NOT_MODELLED ---
    # (out-of-core architecture proof, 2026-07-14 -- not future work)
    n_spec = sku_to_spec("NUT-M5")
    n_env = run_family_spec("hex_nut", n_spec)
    assert n_env["status"] == "ok"
    assert n_env["validation"]["verdict"] == "NOT_MODELLED"
    assert os.path.exists(n_env["step_path"])

    # --- shaft_collar family: a real build + REAL conformance (2026-07-14) ---
    c_spec = sku_to_spec("COLLAR-BORE10")
    c_env = run_family_spec("shaft_collar", c_spec)
    assert c_env["status"] == "ok"
    assert c_env["validation"]["verdict"] == "PASS"
    assert c_env["validation_passed"] is True
    assert os.path.exists(c_env["step_path"])

    # --- bearing_housing family (2026-07-15, family 4): a real build + REAL
    # conformance, including the load-derived wall ----------------------------
    g_spec = sku_to_spec("BRG-6001")
    g_env = run_family_spec("bearing_housing", g_spec)
    assert g_env["status"] == "ok"
    assert g_env["validation"]["verdict"] == "PASS"
    assert g_env["validation_passed"] is True
    assert os.path.exists(g_env["step_path"])

    # --- REFUSAL: an unknown reason refuses cleanly, no crash, no build -------
    bad_spec = {"thread": {"designation": "M9"}, "length_mm": 10.0}
    bad_env = run_family_spec("fastener", bad_spec)
    assert bad_env["status"] == "refused"
    assert ("thread_designation", "M9") in [tuple(u) for u in bad_env["unresolved"]]

    # --- THE EDIT-DELTA LOOP: M4x16 -> M5x16, with a real provenance diff -----
    result = edit_and_recompute("fastener", f_spec, {"thread.designation": "M5"})
    assert result["before"]["status"] == "ok" and result["after"]["status"] == "ok"
    diff = result["diff"]
    changed_names = {c["name"] for c in diff["changed"]}
    assert "head_dia_mm" in changed_names and "head_height_mm" in changed_names
    hd = next(c for c in diff["changed"] if c["name"] == "head_dia_mm")
    assert hd["old_value"] == 7.0 and hd["new_value"] == 8.5
    assert hd["new"]["source_id"] == "DIN912_M5"
    # what DIDN'T change is reported as HELD, not silently dropped
    held_names = {h["name"] for h in diff["held"]}
    assert "length_mm" in held_names, "length was untouched by the thread edit -- must be HELD"
    # the built geometry genuinely differs
    assert result["before"]["volume_mm3"] != result["after"]["volume_mm3"]

    # --- a bracket edit-delta: NEMA17 -> NEMA23, wall face held constant ------
    br = edit_and_recompute("bracket", b_spec, {"interfaces.0.standard": "NEMA23"})
    assert br["before"]["status"] == "ok" and br["after"]["status"] == "ok"
    bdiff = br["diff"]
    bchanged = {c["name"] for c in bdiff["changed"]}
    assert "motor_face.hole_spacing_mm" in bchanged
    bheld = {h["name"] for h in bdiff["held"]}
    assert "wall_face.clearance_dia_mm" in bheld       # the wall face never moved

    # --- an edit that leads to a refusal is reported, not crashed through -----
    ref = edit_and_recompute("fastener", f_spec, {"thread.designation": "M9"})
    assert ref["after"]["status"] == "refused" and ref["diff"] is None

    # --- a shaft_collar edit-delta: BORE8 -> BORE10, real geometry change -----
    # AND the edited part re-passes real conformance -- not just a rebuild.
    collar8_spec = sku_to_spec("COLLAR-BORE8")
    cr = edit_and_recompute("shaft_collar", collar8_spec, {"bore.designation": "BORE10"})
    assert cr["before"]["status"] == "ok" and cr["after"]["status"] == "ok"
    assert cr["before"]["validation"]["verdict"] == "PASS"
    assert cr["after"]["validation"]["verdict"] == "PASS"
    cchanged = {c["name"] for c in cr["diff"]["changed"]}
    assert "bore_mm" in cchanged and "outer_dia_mm" in cchanged
    assert cr["before"]["volume_mm3"] != cr["after"]["volume_mm3"]

    # --- a plate edit-delta re-passes real conformance too --------------------
    pr = edit_and_recompute("plate", p_spec, {"pattern.standard": "VESA100"})
    assert pr["before"]["validation"]["verdict"] == "PASS"
    assert pr["after"]["validation"]["verdict"] == "PASS"

    # --- a bearing_housing edit-delta on the CATALOG DEFAULT (CNC/aluminium):
    # load_case moderate -> heavy. Aluminium is strong enough that the
    # manufacturing floor governs BOTH cases here (an honest outcome, same
    # shape as the bracket's own "light load -> floor governs" case) -- the
    # REASON still changes (moderate vs heavy is a different justification
    # for the same 1.0mm floor value), so "wall_mm" is correctly reported as
    # changed even though the number doesn't move; that's the point of
    # tracking reason_changed separately from value_changed. -----------------
    gr = edit_and_recompute("bearing_housing", g_spec, {"requirements.load_case": "heavy"})
    assert gr["before"]["status"] == "ok" and gr["after"]["status"] == "ok"
    assert gr["before"]["validation"]["verdict"] == "PASS"
    assert gr["after"]["validation"]["verdict"] == "PASS"
    gchanged = {c["name"] for c in gr["diff"]["changed"]}
    assert "wall_mm" in gchanged, "the load REASON changed even if the floor-governed value didn't"
    wall_c = next(c for c in gr["diff"]["changed"] if c["name"] == "wall_mm")
    assert wall_c["new_value"] >= wall_c["old_value"], \
        "a heavier load must never THIN the wall on recompute"

    # --- the SAME edit on a weak material (FDM/PLA) at a higher safety
    # factor genuinely THICKENS the wall and changes the built volume -- the
    # scenario bearing_housing_family.py's own self-test proves the stress
    # model actually binds under (see that module's SF-3.0 comment) ----------
    weak_spec = {"bearing": {"designation": "608", "hardness": "fixed"},
                "mount": {"fastener": "M4", "hardness": "required"},
                "process": {"method": "FDM", "material": "PLA"},
                "requirements": {"load_case": "light", "safety_factor": 3.0}}
    gr2 = edit_and_recompute("bearing_housing", weak_spec, {"requirements.load_case": "heavy"})
    assert gr2["before"]["status"] == "ok" and gr2["after"]["status"] == "ok"
    assert gr2["before"]["validation"]["verdict"] == "PASS"
    assert gr2["after"]["validation"]["verdict"] == "PASS"
    wall_c2 = next(c for c in gr2["diff"]["changed"] if c["name"] == "wall_mm")
    assert wall_c2["new_value"] > wall_c2["old_value"], \
        "on a weak material, a heavy load must genuinely THICKEN the wall"
    assert gr2["after"]["driven_by"] and any(
        d["name"] == "wall_mm" and d["driven_by"]["role"] == "optimized"
        for d in gr2["after"]["driven_by"]), "the heavy case must be genuinely OPTIMIZED, not floored"
    assert gr2["before"]["volume_mm3"] != gr2["after"]["volume_mm3"]

    print("catalog_pipeline.py self-tests passed (all 6 families build for "
          "real, including the hex-prism, annulus, and flange-housing "
          "geometry paths; real conformance validation now PASSES for "
          "bracket/plate/shaft_collar/bearing_housing (4 of 4 product-surface "
          "families) after both a plain build AND an edit-delta recompute "
          "-- including bearing_housing's load-derived wall genuinely "
          "thickening on recompute; refusals are clean; the edit-delta loop "
          "recomputes and diffs correctly, with an honest NOT_MODELLED "
          "validation label -- PERMANENTLY, not pending -- on the two "
          "out-of-core architecture-proof families (fastener/hex_nut)).")
