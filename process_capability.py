"""
process_capability.py  --  PHASE-B SCAFFOLD (PROPOSAL — not for merge yet).

THE DFM / PROCESS-CAPABILITY GATE. `validate.py` checks a part against its OWN
reasons ("is this what the reasons asked for?"). This gate asks the opposite-
facing question a manufacturing agent cares about:

    "Is this part MAKEABLE on a given process, and if not, WHAT do we change?"

It is the §3.4 claims pattern pointed at a PROCESS ENVELOPE instead of a stated
bounding box. Same philosophy: expand the resolved reasons into arithmetic
checks, detect violations BEFORE/independently of the kernel, and emit a
LOCALIZED, COSTED finding for each — every finding traced to the reason/feature
it concerns and priced with a resolution, exactly like a geometric conflict.

It fills the `ProcessCapabilityReport` slot reserved in `contract.py`, so it
lands ADDITIVELY: a manifest that today says "not assessed" simply starts
carrying a real report.

=========================  STATUS / HONESTY  ================================
PROPOSAL SCAFFOLD. CONTAINER-VERIFIED (self-tests run here on REAL resolved
specs via the pure `rules.resolve`). NOT MACHINE-VALIDATED, NO LIVE CORE FILE
EDITED, NOT WIRED INTO pipeline/service. Every number in FDM_PLA_CAPABILITY is
`# VERIFY` — proposed from general FDM design knowledge, to be confirmed by the
engineer against a slicer, real prints, and the fab partner's published DFM
limits BEFORE trust. Wrong DFM numbers ship unmakeable parts, so these are
exactly the values the project's `# VERIFY` discipline exists to protect.

=========================  TWO KINDS OF RULE  ==============================
Mirrors the project's existing "arithmetic before kernel / measured on machine"
split (claims.py vs validate.py):

  (A) ARITHMETIC rules — checkable from the RESOLVED REASONS alone, here, now,
      no kernel: min printable wall, min hole diameter, min feature proportion.
  (B) GEOMETRY/ORIENTATION rules — depend on the built solid and its print
      orientation (overhang, bridging). The exact measurement is MACHINE-GATED;
      at the reason level they fire as a TOPOLOGY ADVISORY with resolutions. The
      precise check is a Phase-B-on-machine job (the validate.py-style measured
      probe), noted in-file, not faked here.

KEY FINDING worth surfacing (the honest one): at the demo's scale the STRUCTURAL
rules (rules.py min_wall 3.0/1.0, edge margins) are LARGER than the FDM
PRINTABILITY minimums, so the arithmetic DFM checks PASS "for free" — printability
rarely binds here. Same shape as the wall-bolt-spacing finding: the cheaper
constraint is dominated, but the check has teeth for the cases where it isn't
(tiny holes, thin decorative walls, a future thinner-walled material). The
genuinely-firing FDM concern for THIS part is the (B) overhang on the L-shelf.
"""

from __future__ import annotations

from contract import ProcessCapabilityReport
from rules import resolve


# ===========================================================================
# 1. PROCESS ENVELOPES  --  the manufacturer's capability, as data (# VERIFY).
# ===========================================================================
# One table per (process, material). These are PRINTABILITY limits, distinct
# from rules.py's STRUCTURAL minimums. Values assume a typical 0.4mm-nozzle FDM
# machine; a partner with finer nozzles/tuned profiles will differ — which is the
# point of keeping it a table the engineer (or a partner onboarding step) owns.
FDM_PLA_CAPABILITY = {
    "label": "FDM / PLA (0.4mm nozzle, typical)",
    "min_wall_mm": 0.8,                  # VERIFY  ~2x nozzle; below this walls are gappy
    # Holes are orientation-dependent: a HORIZONTAL hole (through a vertical wall)
    # has an overhang at the top of the bore, so it needs a larger minimum than a
    # VERTICAL hole (through the top face). Published FDM guidance: ~1.0mm vertical,
    # ~2.0mm horizontal. The gate picks per hole when orientation is known; when it
    # isn't, it uses the stricter horizontal value (conservative-safe).
    "min_hole_dia_vertical_mm": 1.0,     # VERIFY  through the top face, prints cleanest
    "min_hole_dia_horizontal_mm": 2.0,   # VERIFY  through a wall; bore-top is an overhang
    "hole_undersize_mm": 0.2,            # VERIFY  FDM holes print SMALLER than modelled (advisory)
    "min_feature_mm": 1.0,               # VERIFY  ~2.5x nozzle; thinner positive detail won't form
    "max_overhang_deg": 45.0,            # VERIFY  beyond this (from vertical) needs support
    "max_bridge_mm": 10.0,               # VERIFY  clean unsupported horizontal span
}

CAPABILITY = {
    ("FDM", "PLA"): FDM_PLA_CAPABILITY,
    # ("FDM", "PETG"): {...},   # add per material; each is # VERIFY
    # CNC / sheet-metal envelopes are their own tables in their own Phase.
}


# ===========================================================================
# 2. FINDINGS  --  localized + costed, the same product surface as a conflict.
# ===========================================================================
def _finding(rule, severity, feature, measured, limit, passed, resolution, cost):
    """One DFM finding. `severity`: 'blocker' (unmakeable as drawn) or
    'advisory' (makeable, but the engineer should know). `passed` is None for a
    pure advisory with no hard threshold."""
    return {
        "rule": rule, "severity": severity, "feature": feature,
        "measured": measured, "limit": limit, "passed": passed,
        "resolution": resolution, "cost": cost,
    }


# --- (A) ARITHMETIC RULES (from resolved reasons; pure) ---------------------
def _check_min_wall(values, cap):
    name = "wall_thickness_mm"
    if name not in values:
        return None
    t = values[name].value
    lo = cap["min_wall_mm"]
    return _finding(
        "min_printable_wall", "blocker", name, t, lo, t >= lo,
        resolution=None if t >= lo else f"thicken the wall to >= {lo}mm",
        cost=None if t >= lo else "more material / print time")


def _check_holes(values, cap, hole_orientations=None):
    """Every clearance/pilot hole vs the orientation-correct min printable
    diameter, plus an advisory that FDM holes print undersized (a fit concern).

    `hole_orientations`: optional {hole_name: 'vertical'|'horizontal'}, normally
    supplied by print_orientation.orientation_facts (via assess(orientation=...))
    or passed explicitly. When a hole's orientation is UNKNOWN, the check uses
    the stricter HORIZONTAL limit (conservative-safe) and emits an advisory that
    the orientation model would refine it -- it does NOT silently assume the
    easier case."""
    out = []
    hole_orientations = hole_orientations or {}
    lo_v = cap["min_hole_dia_vertical_mm"]
    lo_h = cap["min_hole_dia_horizontal_mm"]
    for name, dv in sorted(values.items()):
        if not (name.endswith("clearance_dia_mm") or name.endswith("pilot_dia_mm")):
            continue
        d = dv.value
        orient = hole_orientations.get(name)
        if orient == "vertical":
            lo, why = lo_v, "vertical (through top face)"
        elif orient == "horizontal":
            lo, why = lo_h, "horizontal (through a wall)"
        else:
            lo, why = lo_h, "orientation unknown -> conservative horizontal limit"
            out.append(_finding(
                "hole_orientation_unknown", "advisory", name, "orientation not modelled",
                "needs the print-orientation model", None,
                resolution="supply hole_orientations from the orientation model to "
                           "relax vertical holes to the 1.0mm limit",
                cost="until then, vertical holes are checked conservatively (no false PASS)"))
        out.append(_finding(
            "min_printable_hole", "blocker", name, d, f"{lo}mm ({why})", d >= lo,
            resolution=None if d >= lo else "enlarge the hole (looser fit / larger bolt), "
                       "reorient to vertical, or drill post-print",
            cost=None if d >= lo else "changes fit class, orientation, or fastener choice"))
        # advisory: holes shrink — relevant to whether a bolt actually passes.
        out.append(_finding(
            "hole_undersize_advisory", "advisory", name, d,
            f"prints ~{cap['hole_undersize_mm']}mm smaller", None,
            resolution="oversize the modelled hole by the shrinkage, or ream post-print",
            cost="a future FDM-shrinkage rule in rules.py (already flagged as deferred)"))
    return out


def _check_feature_proportions(values, cap):
    """Smallest positive feature the reasons imply (here: edge margins) vs the
    min printable feature. A proxy until a real min-feature geometry probe."""
    out = []
    lo = cap["min_feature_mm"]
    for name, dv in sorted(values.items()):
        if not name.endswith("edge_margin_mm"):
            continue
        m = dv.value
        out.append(_finding(
            "min_feature", "blocker", name, m, lo, m >= lo,
            resolution=None if m >= lo else "increase the edge margin / plate size",
            cost=None if m >= lo else "larger footprint"))
    return out


# --- (B) GEOMETRY/ORIENTATION RULES ----------------------------------------
# Two lanes, honestly split:
#   - NO orientation supplied -> the generic topology advisory below (unchanged;
#     the frozen default-path signature stays byte-identical).
#   - an orientation supplied -> print_orientation.orientation_facts gives exact
#     spans/angles from the reasons, and _oriented_findings JUDGES them against
#     this module's # VERIFY limits. Facts live there; numbers + judgment HERE.
def _oriented_findings(facts, cap):
    """Geometry FACTS from the orientation model -> localized, costed findings
    against this envelope's limits. Advisories (support/quality concerns --
    'makeable, but the engineer should know'), consistent with the generic
    shelf_overhang classification; blockers remain the arithmetic limits only."""
    out = [_finding(
        "print_orientation_applied", "advisory",
        facts["orientation"]["name"], facts["orientation"]["bed"],
        f"holes classified per orientation: {facts['hole_orientations']}", None,
        resolution=None,
        cost="orientation model is CONTAINER-VERIFIED arithmetic; the measured "
             "per-facet probe on the solid remains machine-gated")]
    lim_o = cap["max_overhang_deg"]
    for d in facts["down_faces"]:
        if d["kind"] == "cantilever":
            ok = d["angle_from_vertical_deg"] <= lim_o
            out.append(_finding(
                "overhang_face", "advisory", d["feature"],
                f"{d['span_mm']}mm unsupported at {d['angle_from_vertical_deg']}deg "
                "from vertical",
                f"{lim_o}deg from vertical before support is needed", ok,
                resolution=None if ok else
                    "(1) reorient on the bed; (2) print with support; "
                    "(3) add a 45deg gusset under the shelf (self-supporting AND stiffer)",
                cost=None if ok else
                    "(1) may worsen another face; (2) support material + cleanup + "
                    "a rougher underside; (3) more material, and it needs the "
                    "deferred L+gusset topology build"))
        elif d["kind"] == "machine_gated":
            out.append(_finding(
                "overhang_machine_gated", "advisory", d["feature"],
                d["detail"], "measured per-facet probe (user machine)", None,
                resolution="run the machine-gated overhang probe for this orientation",
                cost="until then, no overhang claim is made for it (nothing faked)"))
    lim_b = cap["max_bridge_mm"]
    for b in facts["bridges"]:
        ok = b["span_mm"] <= lim_b
        out.append(_finding(
            "bore_bridge", "advisory", b["feature"],
            f"{b['span_mm']}mm bore-crown bridge", f"{lim_b}mm clean unsupported span",
            ok,
            resolution=None if ok else
                "teardrop/diamond the bore top, print with support, reorient the "
                "bore vertical, or drill/ream post-print",
            cost=None if ok else "a modelled bore-shape change, support cleanup, "
                "a different orientation trade, or a post-process step"))
    return out


def _check_overhang_topology(spec, values, cap):
    """The genuinely-FDM concern for THIS part. An L-bracket has a re-entrant
    corner: in the default 'wall plate flat on the bed' orientation the shelf
    cantilevers out and its underside is an unsupported overhang. The EXACT
    overhang angle / support volume is a geometry+orientation computation
    deferred to the machine (a validate.py-style measured probe). At the reason
    level it fires as an advisory with the real trade space — and note the third
    resolution converges on the deferred TOPOLOGY work (a gusset)."""
    if "wall_thickness_mm" not in values:   # only if it's the bracket topology
        return None
    return _finding(
        "shelf_overhang", "advisory", "L-bracket shelf underside",
        measured="unsupported overhang in the default orientation (exact angle: machine-gated)",
        limit=f"{cap['max_overhang_deg']}deg from vertical before support is needed",
        passed=None,
        resolution="(1) reorient on the bed; (2) print with support; "
                   "(3) add a 45deg gusset under the shelf (self-supporting AND stiffer)",
        cost="(1) may worsen another face; (2) support material + cleanup + a rougher underside; "
             "(3) more material, and it needs the deferred L+gusset topology build")


# ===========================================================================
# 3. assess()  --  resolved reasons (+ spec) -> a filled ProcessCapabilityReport.
# ===========================================================================
def assess(method, material, values, spec=None, hole_orientations=None,
           orientation=None) -> ProcessCapabilityReport:
    """Run the process gate for one (method, material). PURE for the (A) rules;
    the (B) rules return advisories (their exact measurement is machine-gated).
    `values` is rules.resolve(spec).values.

    `orientation` (optional): a chosen build orientation -- a name from
    print_orientation.ORIENTATIONS, an Orientation, or a part-frame up 3-vector.
    When given, the print-orientation model supplies per-hole print axes (so
    vertical holes relax to the vertical limit) and the generic topology
    advisory is REPLACED by exact, oriented overhang/bridge findings. An invalid
    orientation degrades to the honest orientation-unknown conservative path
    plus a localized advisory -- this surface stays total, never raises for it.

    `hole_orientations` (optional {hole_name: 'vertical'|'horizontal'}): an
    explicit override; EXPLICIT BEATS DERIVED. Absent both, holes are checked
    conservatively against the horizontal limit (no false PASS), as before.

    Returns the contract dataclass so it drops straight into a manifest slot."""
    cap = CAPABILITY.get((method, material))
    if cap is None:
        return ProcessCapabilityReport(
            assessed=False, process=f"{method}/{material}",
            note=f"no capability envelope encoded for {method}/{material} (add one, # VERIFY)")

    facts, orientation_error = None, None
    if orientation is not None:
        from print_orientation import orientation_facts   # lazy; pure
        try:
            facts = orientation_facts(values, orientation)
        except (ValueError, TypeError) as e:
            orientation_error = str(e)
    if facts is not None and hole_orientations is None:
        hole_orientations = facts["hole_orientations"]

    findings = []
    if orientation_error:
        findings.append(_finding(
            "print_orientation_invalid", "advisory", "print_orientation",
            orientation_error, "a known orientation name or an up 3-vector", None,
            resolution="fix the orientation; until then holes are checked "
                       "conservatively (orientation-unknown path)",
            cost="no false PASS is possible from a bad orientation"))
    for f in (_check_min_wall(values, cap),):
        if f:
            findings.append(f)
    findings += _check_holes(values, cap, hole_orientations)
    findings += _check_feature_proportions(values, cap)
    if facts is not None:
        findings += _oriented_findings(facts, cap)
    else:
        ov = _check_overhang_topology(spec or {}, values, cap)
        if ov:
            findings.append(ov)

    blockers = [f for f in findings if f["severity"] == "blocker"]
    passed = all(f["passed"] for f in blockers)        # advisories don't fail it
    note = (cap["label"] + " — makeable as drawn"
            + (" (with advisories)" if any(f["severity"] == "advisory" for f in findings) else "")
            if passed else
            cap["label"] + " — NOT makeable as drawn; see blocker findings")
    return ProcessCapabilityReport(
        assessed=True, process=f"{method}/{material}", passed=passed,
        findings=findings, note=note)


# ===========================================================================
# 3b. recommend_orientation()  --  let the findings CHOOSE the orientation.
# ===========================================================================
def recommend_orientation(method, material, values, spec=None, candidates=None) -> dict:
    """Derive the recommended build orientation from the reasons -- the thesis
    ("store reasons, derive numbers") applied to a categorical process choice:
    run the gate for every candidate orientation and rank by what FIRES.

    RANKING (deliberately simple, deliberately stated):
        1. fewest FAILED BLOCKERS   (an orientation that makes a hole unprintable loses)
        2. fewest FAILED ADVISORIES (support-needing overhangs, sagging bridges)
        3. orientation name         (a deterministic, documented tie-break --
                                     NOT a claim that tied candidates differ)

    HONESTY -- what this does NOT model: this is a PRINTABILITY-ONLY ranking.
    Layer-orientation STRENGTH (the bending joint loaded across layer lines --
    the real reason an engineer might accept support material) is NOT encoded
    yet; that is worksheet/machine work and a future rules.py judgment, and
    until it exists this function must not be read as a structural verdict.
    Support VOLUME / print TIME magnitudes are likewise unmodelled (counts, not
    severities, drive the ranking). All limits compared are `# VERIFY`.

    Returns a JSON-clean dict (assessed/process/recommended/explanation/ranked).
    The recommendation is CATEGORICAL, so it deliberately does NOT enter the
    §3.6 float-keystone (the recurring categorical-provenance question, §10);
    exposing it in the manifest is a CONTRACT_VERSION decision, not taken here."""
    cap = CAPABILITY.get((method, material))
    if cap is None:
        return {"assessed": False, "process": f"{method}/{material}",
                "recommended": None, "ranked": [],
                "explanation": f"no capability envelope encoded for {method}/{material} "
                               "(add one, # VERIFY)"}

    if candidates is None:
        from print_orientation import ORIENTATIONS     # lazy; pure
        candidates = sorted(ORIENTATIONS)              # deterministic order in
    ranked = []
    for name in candidates:
        rep = assess(method, material, values, spec, orientation=name)
        fb = sum(1 for f in rep.findings
                 if f["severity"] == "blocker" and f["passed"] is False)
        fa = sum(1 for f in rep.findings
                 if f["severity"] == "advisory" and f["passed"] is False)
        concerns = [f"{f['rule']}({f['feature']})" for f in rep.findings
                    if f["passed"] is False]
        ranked.append({"orientation": name, "passed": rep.passed,
                       "failed_blockers": fb, "failed_advisories": fa,
                       "concerns": concerns, "note": rep.note})
    ranked.sort(key=lambda r: (r["failed_blockers"], r["failed_advisories"],
                               r["orientation"]))
    best = ranked[0]
    runners = [r for r in ranked[1:]
               if (r["failed_blockers"], r["failed_advisories"])
               == (best["failed_blockers"], best["failed_advisories"])]
    explanation = (
        f"{best['orientation']}: {best['failed_blockers']} failed blockers, "
        f"{best['failed_advisories']} failed advisories"
        + (f" (concerns: {', '.join(best['concerns'])})" if best["concerns"] else
           " -- nothing fires")
        + (f"; TIED with {', '.join(r['orientation'] for r in runners)} on counts "
           "(name tie-break -- not a real preference)" if runners else "")
        + ". Printability-only: layer-orientation strength is not modelled yet.")
    return {"assessed": True, "process": f"{method}/{material}",
            "recommended": best["orientation"], "ranked": ranked,
            "explanation": explanation}


# ===========================================================================
# 4. Self-tests -- run directly:  python3 process_capability.py
#    Uses REAL resolved specs (rules.resolve is pure), so this is a real check.
# ===========================================================================
if __name__ == "__main__":
    def _spec(standard, method, material, load, fit=None):
        s = {
            "requirements": {"load_case": load, "safety_factor": 2.0},
            "interfaces": [
                {"id": "motor_face", "standard": standard, "hardness": "fixed"},
                {"id": "wall_face", "fastener": "M4", "count": 2, "spacing_mm": 30,
                 "hardness": "required"},
            ],
            "process": {"method": method, "material": material},
        }
        if fit:
            s["fit_class"] = fit
        return s

    # --- the locked demo bracket PASSES FDM DFM (structural rules dominate) ---
    spec = _spec("NEMA17", "FDM", "PLA", "light")
    values = resolve(spec).values
    rep = assess("FDM", "PLA", values, spec)
    assert rep.assessed and rep.passed, rep.note
    blockers = [f for f in rep.findings if f["severity"] == "blocker"]
    assert blockers and all(f["passed"] for f in blockers)      # all hard checks pass
    assert any(f["rule"] == "shelf_overhang" for f in rep.findings)
    wall = next(f for f in rep.findings if f["rule"] == "min_printable_wall")
    assert wall["measured"] == 3.0 and wall["limit"] == 0.8 and wall["passed"]

    import copy
    from provenance import derived

    # --- ORIENTATION-AWARE holes: a 1.5mm hole PASSES vertical, FAILS horizontal
    mid = copy.deepcopy(values)
    mid["motor_face.clearance_dia_mm"] = derived(1.5, "mm", "interface", "TEST", "mid hole")
    def _hole(rep_):
        return next(f for f in rep_.findings
                    if f["rule"] == "min_printable_hole" and "motor_face.clearance" in f["feature"])
    rv = assess("FDM", "PLA", mid, spec,
                hole_orientations={"motor_face.clearance_dia_mm": "vertical"})
    assert _hole(rv)["passed"] is True            # 1.5 >= 1.0 vertical limit
    rh = assess("FDM", "PLA", mid, spec,
                hole_orientations={"motor_face.clearance_dia_mm": "horizontal"})
    assert _hole(rh)["passed"] is False           # 1.5 < 2.0 horizontal limit
    ru = assess("FDM", "PLA", mid, spec)          # unknown -> conservative horizontal
    assert _hole(ru)["passed"] is False
    assert any(f["rule"] == "hole_orientation_unknown" for f in ru.findings)  # honest advisory

    # --- TEETH: a clearly sub-min hole is a BLOCKER regardless of orientation -
    tiny = copy.deepcopy(values)
    tiny["motor_face.clearance_dia_mm"] = derived(0.8, "mm", "interface", "TEST", "tiny")
    rep2 = assess("FDM", "PLA", tiny, spec)
    assert not rep2.passed and _hole(rep2)["passed"] is False and _hole(rep2)["resolution"]

    # --- an un-encoded process returns "not assessed", not a crash -----------
    rep3 = assess("FDM", "NYLON", values, spec)
    assert rep3.assessed is False and rep3.passed is None

    # --- GOLDEN-GUARD for the # VERIFY numbers -------------------------------
    # Freeze a signature of the demo bracket's findings so that a later change to
    # a capability number which FLIPS a finding is caught LOUDLY. Tentative numbers
    # can't silently become "shipped as fact": when the verified values arrive and
    # a finding moves, this fails, you re-freeze FROZEN_DFM_SIGNATURE, and log it
    # in the bible (same discipline as goldens --capture).
    def _sig(report):
        return tuple(sorted(f"{f['rule']}:{f['severity']}:{f['passed']}"
                            for f in report.findings))
    FROZEN_DFM_SIGNATURE = (
        "hole_orientation_unknown:advisory:None",
        "hole_orientation_unknown:advisory:None",
        "hole_orientation_unknown:advisory:None",
        "hole_undersize_advisory:advisory:None",
        "hole_undersize_advisory:advisory:None",
        "hole_undersize_advisory:advisory:None",
        "min_feature:blocker:True",
        "min_feature:blocker:True",
        "min_printable_hole:blocker:True",
        "min_printable_hole:blocker:True",
        "min_printable_hole:blocker:True",
        "min_printable_wall:blocker:True",
        "shelf_overhang:advisory:None",
    )
    assert _sig(rep) == FROZEN_DFM_SIGNATURE, (
        "DFM findings drifted for the demo bracket. If a # VERIFY capability number "
        "changed intentionally, re-freeze FROZEN_DFM_SIGNATURE and log it.\nnow="
        + repr(_sig(rep)))

    # =====================================================================
    # ORIENTATION-MODEL WIRING (print_orientation.py -> this gate)
    # =====================================================================
    # --- the demo bracket, ORIENTED shelf_on_bed: holes classified, no unknown
    #     advisories, the L self-supports (no overhang finding), only the wall
    #     bores bridge (4.5mm <= 10mm # VERIFY) -----------------------------
    ro = assess("FDM", "PLA", values, spec, orientation="shelf_on_bed")
    assert ro.passed                                       # advisories don't fail it
    assert not any(f["rule"] == "hole_orientation_unknown" for f in ro.findings)
    assert not any(f["rule"] == "shelf_overhang" for f in ro.findings)  # replaced
    assert not any(f["rule"] == "overhang_face" for f in ro.findings)   # self-supporting
    assert any(f["rule"] == "print_orientation_applied" for f in ro.findings)
    mhole = next(f for f in ro.findings if f["rule"] == "min_printable_hole"
                 and "motor_face.clearance" in f["feature"])
    assert "vertical" in mhole["limit"]                    # relaxed to the 1.0 limit
    whole = next(f for f in ro.findings if f["rule"] == "min_printable_hole"
                 and "wall_face" in f["feature"])
    assert "horizontal" in whole["limit"]
    bridge = next(f for f in ro.findings if f["rule"] == "bore_bridge")
    assert "wall_face" in bridge["feature"] and bridge["passed"] is True

    # --- wall_back_on_bed: the 22mm pilot becomes a >10mm bridge (caught) ----
    rw = assess("FDM", "PLA", values, spec, orientation="wall_back_on_bed")
    pb = next(f for f in rw.findings if f["rule"] == "bore_bridge"
              and "pilot" in f["feature"])
    assert pb["passed"] is False and pb["resolution"]      # advisory with a trade space
    assert rw.passed                                       # still makeable (advisory)

    # --- shelf_up: the cantilever fires -- 40mm at 90deg > 45deg # VERIFY ----
    ru2 = assess("FDM", "PLA", values, spec, orientation="shelf_up")
    ov2 = next(f for f in ru2.findings if f["rule"] == "overhang_face")
    assert ov2["passed"] is False and "40.0mm" in ov2["measured"]

    # --- EXPLICIT BEATS DERIVED: a passed hole_orientations overrides the model
    rx = assess("FDM", "PLA", mid, spec, orientation="shelf_on_bed",
                hole_orientations={"motor_face.clearance_dia_mm": "horizontal"})
    assert _hole(rx)["passed"] is False                    # 1.5 < 2.0, as told

    # --- an INVALID orientation degrades honestly: conservative + localized
    #     advisory, never a raise (the service surface stays total) ----------
    ri = assess("FDM", "PLA", values, spec, orientation="upside")
    assert any(f["rule"] == "print_orientation_invalid" for f in ri.findings)
    assert any(f["rule"] == "hole_orientation_unknown" for f in ri.findings)
    assert ri.passed is True                               # conservative, not broken

    # --- GOLDEN-GUARD #2: the ORIENTED demo run gets its own frozen signature
    #     (same discipline: a # VERIFY change that flips an oriented finding,
    #     e.g. max_bridge_mm crossing the 4.5mm wall bore, fails loudly). -----
    FROZEN_DFM_SIGNATURE_ORIENTED = (
        "bore_bridge:advisory:True",
        "hole_undersize_advisory:advisory:None",
        "hole_undersize_advisory:advisory:None",
        "hole_undersize_advisory:advisory:None",
        "min_feature:blocker:True",
        "min_feature:blocker:True",
        "min_printable_hole:blocker:True",
        "min_printable_hole:blocker:True",
        "min_printable_hole:blocker:True",
        "min_printable_wall:blocker:True",
        "print_orientation_applied:advisory:None",
    )
    assert _sig(ro) == FROZEN_DFM_SIGNATURE_ORIENTED, (
        "ORIENTED DFM findings drifted for the demo bracket (shelf_on_bed). If a "
        "# VERIFY capability number changed intentionally, re-freeze "
        "FROZEN_DFM_SIGNATURE_ORIENTED and log it.\nnow=" + repr(_sig(ro)))

    # --- it drops straight into the contract slot ----------------------------
    from dataclasses import asdict
    import json
    json.loads(json.dumps(asdict(rep)))     # JSON-clean, fits the manifest slot
    json.loads(json.dumps(asdict(ro)))      # the oriented report too

    # =====================================================================
    # recommend_orientation(): the findings CHOOSE the orientation
    # =====================================================================
    # --- demo bracket: shelf_on_bed wins UNIQUELY (nothing fires) and the full
    #     ranking is deterministic: the three (0,1) candidates tie on counts and
    #     fall back to name order; wall_front_down is last (overhang + pilot). --
    rec = recommend_orientation("FDM", "PLA", values, spec)
    assert rec["assessed"] and rec["recommended"] == "shelf_on_bed"
    assert [r["orientation"] for r in rec["ranked"]] == [
        "shelf_on_bed", "on_side", "shelf_up", "wall_back_on_bed", "wall_front_down"]
    assert (rec["ranked"][0]["failed_blockers"], rec["ranked"][0]["failed_advisories"]) == (0, 0)
    assert (rec["ranked"][-1]["failed_blockers"], rec["ranked"][-1]["failed_advisories"]) == (0, 2)
    assert "nothing fires" in rec["explanation"]
    assert "layer-orientation strength is not modelled" in rec["explanation"]  # honesty pinned

    # --- TEETH: with the 1.5mm hole the choice is BLOCKER-driven through the
    #     model -- vertical-bore orientations dodge the failed blocker entirely -
    recm = recommend_orientation("FDM", "PLA", mid, spec,
                                 candidates=["wall_back_on_bed", "shelf_on_bed"])
    assert recm["recommended"] == "shelf_on_bed"
    by_name = {r["orientation"]: r for r in recm["ranked"]}
    assert by_name["shelf_on_bed"]["failed_blockers"] == 0          # 1.5 >= 1.0 vertical
    assert by_name["wall_back_on_bed"]["failed_blockers"] == 1      # 1.5 <  2.0 horizontal

    # --- a TIE is reported as a tie, not dressed up as a preference ----------
    rect = recommend_orientation("FDM", "PLA", values, spec,
                                 candidates=["wall_back_on_bed", "on_side", "shelf_up"])
    assert rect["recommended"] == "on_side" and "TIED" in rect["explanation"]

    # --- un-encoded process: honest not-assessed, never a crash --------------
    recn = recommend_orientation("FDM", "NYLON", values, spec)
    assert recn["assessed"] is False and recn["recommended"] is None

    # --- deterministic + JSON-clean ------------------------------------------
    assert rec == recommend_orientation("FDM", "PLA", values, spec)
    json.loads(json.dumps(rec))

    # --- it changed NOTHING upstream: both frozen signatures still hold ------
    assert _sig(assess("FDM", "PLA", values, spec)) == FROZEN_DFM_SIGNATURE
    assert _sig(assess("FDM", "PLA", values, spec,
                       orientation="shelf_on_bed")) == FROZEN_DFM_SIGNATURE_ORIENTED

    print("process_capability.py self-tests passed (orientation-MODELLED + double-golden-guarded).")
    print(f"  Demo bracket on {FDM_PLA_CAPABILITY['label']}: "
          f"{'MAKEABLE' if rep.passed else 'NOT makeable'} "
          f"({len(blockers)} hard checks pass; "
          f"{sum(1 for f in rep.findings if f['severity']=='advisory')} advisories).")
    print("  No orientation -> conservative holes + the generic topology advisory "
          "(default path byte-identical; FROZEN_DFM_SIGNATURE unchanged).")
    print("  orientation= -> print_orientation facts drive per-hole limits and exact "
          "overhang/bridge findings: shelf_on_bed self-supports; wall_back_on_bed "
          "trips the 22mm pilot bridge; shelf_up trips the 40mm/90deg cantilever.")
    print("  Both paths golden-frozen; numbers remain # VERIFY (worksheet pending).")
    print(f"  recommend_orientation(): demo bracket -> {rec['recommended']!r} "
          "(printability-only ranking; layer-orientation strength honestly unmodelled).")
