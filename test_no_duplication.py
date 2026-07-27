"""
test_no_duplication.py  --  the mechanical anti-duplication guard.

Two pieces of code that do the same thing have crept in TWICE in this project's
history (the `overturning_moment.py` / `bolt_mechanics.py` twins; three
`cantilever_stress_mpa`-family copies). Root cause: a fresh session starts blind,
searching the whole codebase is expensive, so the path of least resistance is to
re-write a function rather than find it. `CODEBASE_MAP.md` fixes this for a human/
model who READS it; this test fixes it for one who doesn't — it runs in the gate
and goes RED automatically, so single-ownership can't silently erode.

It encodes the SAME distinction `CODEBASE_MAP.md` declares:
  - CANONICAL symbols have exactly one home. A second `def` anywhere = FAIL.
  - A few physics functions have DECLARED, BOUNDED verification copies
    (`calibrate_stress.py` independently re-derives the stress model to GUARD
    `rules.py`). That duplication is intentional and allowed -- but ONLY in the
    declared module. A third copy = FAIL.
  - SUPERSEDED modules (`overturning_moment.py`) must be DEAD: imported by nobody.
    An import = FAIL (someone is using the wrong twin).
  - ADVISORY: any other name defined in >1 module is printed for review (does NOT
    fail -- it's a nudge to catch the NEXT duplication early, not a hard rule).

Pure (stdlib only), scans the directory it lives in. No kernel, no key.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEF_RE = re.compile(r"^(?:def|class)\s+([A-Za-z_]\w*)", re.MULTILINE)
IMPORT_RE = re.compile(r"^\s*(?:from\s+(\w+)\s+import|import\s+(\w+))", re.MULTILINE)


# --- the policy (must match CODEBASE_MAP.md) -------------------------------
# symbol -> the set of module files allowed to DEFINE it (first listed = owner).
OWNERSHIP = {
    "resolve":              {"rules.py"},
    "run_spec":             {"pipeline.py"},
    "_driven_by":           {"pipeline.py"},
    "validate":             {"validate.py"},
    "conflict_report":      {"claims.py"},
    "design_fingerprint":   {"contract.py"},
    "build_manifest":       {"contract.py"},
    "submit":               {"service.py"},
    "assess":               {"process_capability.py"},   # the DFM gate entry point
    "recommend_orientation": {"process_capability.py"},  # the orientation chooser (judgment)
    "orientation_facts":    {"print_orientation.py"},    # the build-orientation model
    "funnel_metrics":       {"pilot_log.py"},            # pilot funnel instrumentation
    "derive_capability":    {"measurement_worksheet.py"},  # Phase-0 evidence -> proposed numbers
    # physics with DECLARED, BOUNDED verification copies (intentional):
    "cantilever_stress_mpa":       {"rules.py", "calibrate_stress.py"},
    "min_thickness_for_stress_mm": {"rules.py", "calibrate_stress.py"},
    "allowable_stress_mpa":        {"rules.py", "calibrate_stress.py"},
    # catalog ingestion (2026-07-14 build) -- part_model.py promotion + the
    # family template registry (DESIGN_BRIEF_catalog_ingestion.md):
    "Orientation":          {"part_model.py"},
    "PartTopology":         {"part_model.py"},
    # resolve_orientation: part_model.py owns the GENERIC version;
    # print_orientation.py's is a DECLARED thin wrapper binding it to this
    # module's own bracket-frame ORIENTATIONS table (same "verification copy"
    # shape as the stress functions above, not a reimplementation).
    "resolve_orientation":  {"part_model.py", "print_orientation.py"},
    "resolve_fastener":     {"fastener_family.py"},
    "build_fastener":       {"fastener_family.py"},
    "resolve_plate":        {"plate_family.py"},
    "build_plate":          {"plate_family.py"},
    "resolve_nut":          {"hex_nut_family.py"},
    "build_nut":            {"hex_nut_family.py"},
    "resolve_collar":       {"shaft_collar_family.py"},
    "build_collar":         {"shaft_collar_family.py"},
    "check_plate_conformance": {"plate_family.py"},   # design brief §4 (2026-07-14)
    "check_collar_conformance": {"shaft_collar_family.py"},
    # family 4 (2026-07-15): bearing_housing_family.py -- its radial hoop-
    # stress wall model is a DECLARED second, independent owner of "a stress
    # model" alongside rules.py's cantilever model (different physics, not a
    # duplicate) -- see CODEBASE_MAP.md Layer 5.
    "resolve_bearing_housing": {"bearing_housing_family.py"},
    "build_bearing_housing":   {"bearing_housing_family.py"},
    "check_bearing_housing_conformance": {"bearing_housing_family.py"},
    # spike A (2026-07-26): the stiffness-bound cantilever member and the two
    # new engine pieces it uses. beam_deflection.py is a DECLARED, independent
    # model owner ("a stiffness model") alongside rules.py's stress model and
    # bearing_housing's hoop model -- different physics (deflection, not stress),
    # not a duplicate; constraints.py owns the binding-constraint reconciler;
    # strut_family.py owns the family surface. See CODEBASE_MAP.md Layer 5 / the
    # constraint-spine note.
    "cantilever_tip_deflection_mm":     {"beam_deflection.py"},
    "min_thickness_for_deflection_mm":  {"beam_deflection.py"},
    "max_reach_for_deflection_mm":      {"beam_deflection.py"},
    "reconcile_thickness":              {"constraints.py"},
    "resolve_strut":                    {"strut_family.py"},
    "build_strut":                      {"strut_family.py"},
    "check_strut_conformance":          {"strut_family.py"},
    # FEA-in-the-loop stiffness validator (increment following spike A,
    # 2026-07-26): fea_deflection.py is a DECLARED, independent model owner
    # (a validated 3D FEA counterpart to beam_deflection.py's closed-form
    # model, the calibrate_stress.py <-> rules.py verification-copy pattern)
    # -- not a duplicate. See CODEBASE_MAP.md Layer 2.
    "fea_tip_deflection_mm":            {"fea_deflection.py"},
    "fea_tip_deflection_from_solid_mm": {"fea_deflection.py"},
    # sizer/validator reconciliation (increment following the FEA validator,
    # 2026-07-26): the Richardson-extrapolation + pass/fail/inconclusive
    # verdict machinery. See CODEBASE_MAP.md Layer 2.
    "richardson_converged_mm":          {"fea_deflection.py"},
    "stiffness_verdict":                {"fea_deflection.py"},
    # buckling + column family (increment following FEA-grounded sizing,
    # 2026-07-26): buckling.py is a DECLARED, independent model owner (the
    # buckling/geometric-instability counterpart to beam_deflection.py's
    # deflection model and rules.py's stress model -- reuses
    # beam_deflection.rect_second_moment_mm4 for I, restates no section-
    # property math). constraints.py gains two constructors (axial_crushing,
    # euler_buckling) feeding the UNCHANGED reconcile_thickness. column_family.py
    # is the new part-surface family. See CODEBASE_MAP.md Layer 2 / Layer 5.
    "euler_critical_load_N":            {"buckling.py"},
    "min_dimension_for_buckling_mm":    {"buckling.py"},
    "buckling_regime":                  {"buckling.py"},
    "axial_crushing":                   {"constraints.py"},
    "euler_buckling":                   {"constraints.py"},
    "resolve_column":                   {"column_family.py"},
    "build_column":                     {"column_family.py"},
    "check_column_conformance":         {"column_family.py"},
    # beam-column interaction (increment following buckling, 2026-07-26):
    # beam_column.py is a DECLARED, independent COUPLING model owner (the
    # engine's first coupled-LOADING physics, composing buckling.py +
    # beam_deflection.py + rules -- restates none of their math).
    # constraints.py gains two constructors (combined_stress,
    # beam_column_interaction) feeding the UNCHANGED reconcile_thickness.
    # beam_column_family.py is the new part-surface family (reuses
    # column_family.py's END_CONDITION/AXIAL_LOAD tables read-only). See
    # CODEBASE_MAP.md Layer 2 / Layer 5.
    "moment_amplification_factor":      {"beam_column.py"},
    "interaction_ratio":                {"beam_column.py"},
    "min_dimension_for_interaction_mm": {"beam_column.py"},
    "combined_stress":                  {"constraints.py"},
    "beam_column_interaction":          {"constraints.py"},
    "resolve_beam_column":              {"beam_column_family.py"},
    "build_beam_column":                {"beam_column_family.py"},
    "check_beam_column_conformance":    {"beam_column_family.py"},
    "sku_to_spec":          {"catalog.py"},
    "sku_info":             {"catalog.py"},
    "list_skus":            {"catalog.py"},
    "search_parts":         {"catalog.py"},
    "FamilyTemplate":       {"registry.py"},
    "EditableField":        {"registry.py"},
    "get_path":             {"registry.py"},
    "set_path":             {"registry.py"},
    "run_family_spec":      {"catalog_pipeline.py"},
    "apply_delta":          {"catalog_pipeline.py"},
    "edit_and_recompute":   {"catalog_pipeline.py"},
    "emit_delta":           {"edit_intent.py"},
}

# modules that are SUPERSEDED: kept only as reference, must be imported by nobody.
SUPERSEDED = {"overturning_moment.py": "bolt_mechanics.py"}

# generic helper names that legitimately recur across modules; excluded from the
# advisory cross-module scan so it doesn't cry wolf.
GENERIC = {
    "main", "report", "check", "run", "capture", "selftests", "_self_test",
    "_spec", "_finding", "_print_findings", "Report", "Check",
    # 'shelf' is a known, accepted minor twin (bolt_mechanics + calibrate_stress);
    # documented in CODEBASE_MAP.md. Listed here so it doesn't re-advise forever.
    "shelf",
    # each family template's tiny "gather required resolved values" / "spec
    # shape guard" helpers are intentionally near-identical, bespoke per
    # family (different NEEDED keys/spec shapes) -- the day3_bracket.py
    # precedent, not a duplication smell. CODEBASE_MAP.md documents this.
    "_inputs", "_check_spec_shape",
}


def _module_files():
    return sorted(p for p in HERE.glob("*.py") if p.name != Path(__file__).name)


def _defs_by_module():
    out = {}
    for p in _module_files():
        out[p.name] = set(DEF_RE.findall(p.read_text(encoding="utf-8")))
    return out


def _modules_defining(symbol, defs):
    return {mod for mod, syms in defs.items() if symbol in syms}


def check_ownership(defs):
    """FAIL list for canonical/declared-copy violations."""
    failures = []
    for sym, allowed in OWNERSHIP.items():
        present = {m for m in allowed if m in defs}        # only judge files we have
        if not present:
            continue                                       # none of the owners present here
        actual = _modules_defining(sym, defs)
        stray = actual - allowed
        if stray:
            failures.append(
                f"'{sym}' is defined outside its declared home(s) {sorted(allowed)}: "
                f"also in {sorted(stray)} -- consolidate or declare it in CODEBASE_MAP.md")
        owner = sorted(allowed)[0] if sym not in ("cantilever_stress_mpa",
                                                  "min_thickness_for_stress_mm",
                                                  "allowable_stress_mpa") else None
        # (we don't force the canonical owner to be present in a partial checkout)
    return failures


def check_superseded(defs):
    """FAIL list if a superseded module is imported anywhere."""
    failures = []
    present_mods = set(defs)
    for sup, replacement in SUPERSEDED.items():
        if sup not in present_mods:
            continue
        sup_name = sup[:-3]                                 # strip .py
        for p in _module_files():
            if p.name == sup:
                continue
            text = p.read_text(encoding="utf-8")
            for m in IMPORT_RE.finditer(text):
                mod = m.group(1) or m.group(2)
                if mod == sup_name:
                    failures.append(
                        f"{p.name} imports SUPERSEDED module '{sup_name}' "
                        f"(use '{replacement[:-3]}' instead)")
    return failures


def advisory_cross_module(defs):
    """Names defined in >1 module, excluding declared + generic. Non-failing.
    Skips test_*.py: test stubs legitimately repeat and aren't production code."""
    counts = {}
    for mod, syms in defs.items():
        if mod.startswith("test_"):
            continue
        for s in syms:
            counts.setdefault(s, set()).add(mod)
    flagged = {}
    for s, mods in counts.items():
        if len(mods) > 1 and s not in OWNERSHIP and s not in GENERIC and not s.startswith("__"):
            flagged[s] = sorted(mods)
    return flagged


def run():
    defs = _defs_by_module()
    failures = check_ownership(defs) + check_superseded(defs)
    advisories = advisory_cross_module(defs)

    if advisories:
        print("  ADVISORY (defined in >1 module -- review for duplication, not a failure):")
        for s, mods in sorted(advisories.items()):
            print(f"    '{s}' in {mods}")

    if failures:
        print("DUPLICATION GUARD FAILED:")
        for f in failures:
            print(f"  - {f}")
        return False

    guarded = len([s for s in OWNERSHIP if _modules_defining(s, defs)])
    print(f"test_no_duplication.py passed: {guarded} canonical symbols singular "
          f"(+{len(OWNERSHIP) - guarded} not in this checkout), "
          f"{len(SUPERSEDED)} superseded module(s) unimported.")
    return True


# ===========================================================================
if __name__ == "__main__":
    ok = run()

    # TEETH: prove the checks actually catch violations (synthetic def-maps).
    fake_dup = {"rules.py": {"resolve"}, "evil.py": {"resolve"}}
    assert check_ownership(fake_dup), "guard missed a canonical duplicate"
    fake_third = {"rules.py": {"cantilever_stress_mpa"},
                  "calibrate_stress.py": {"cantilever_stress_mpa"},
                  "rogue.py": {"cantilever_stress_mpa"}}
    assert check_ownership(fake_third), "guard missed a 3rd verification copy"
    clean = {"rules.py": {"resolve"}, "contract.py": {"design_fingerprint"}}
    assert not check_ownership(clean), "guard false-positived on a clean map"
    print("  (teeth verified: catches canonical dup + unauthorized 3rd copy; "
          "no false positive on clean input.)")

    sys.exit(0 if ok else 1)
