"""
claims.py  --  Day 9.  THE FEASIBILITY GATE  (bible sections 3.4 + 3.7).

The bible promised this layer on Day 3 and deferred it every day since:

    "Each rule expands to numbers AND spatial claims so conflicts are detectable
     by arithmetic BEFORE the kernel is ever called ... A conflict is simply an
     unsatisfiable claim set." (section 3.4)

By Day 8 all three spine behaviours (section 3.8) existed EXCEPT one half of
behaviour #2: refusal was only ever produced at the lookup level (an un-encoded
standard, a missing mating spacing -- `resolve().unresolved`). The OTHER kind of
refusal -- where every reason resolves and every number is known, yet the
numbers cannot co-exist in space -- had no home. That is this file.

It does two pure, kernel-free jobs, both sitting between `rules.resolve()` and
the `build123d` kernel, exactly where section 3.4 places the claims layer:

  1. BUILDABILITY  -- did the reasons even describe the single-bracket topology
     the builder can place? ("mount a banana" resolves to nothing buildable.)
     Catches an under-specified intent and says WHAT is missing, in English,
     instead of letting it fall through to a cryptic builder KeyError.

  2. CONFLICT REPORT (section 3.7) -- expand the resolved reasons into spatial
     CLAIMS (lower bounds the interfaces force, upper bounds a stated envelope
     imposes), then detect an unsatisfiable claim set by ARITHMETIC. When found,
     it localizes the clash to the two reasons and lays out costed resolutions,
     each itself traced to a reason -- "no generation tool can produce this".

DISCIPLINE (same as validate.py): this layer is INDEPENDENT. It re-derives the
geometry's extents from the reasons via `rules` (the source of truth for the
*why*) -- it never imports the builder's numbers. It authors NO new provenance
and touches NOT the locked keystone; a Claim is a feasibility assertion, not a
stored dimension. It is pure (no kernel, no network), so it is fully testable in
a container -- the geometry gate still closes on the user machine.
"""

from dataclasses import dataclass
from typing import Optional

from rules import (resolve, NEMA, ISO273_CLEARANCE, EDGE_MARGIN_FACTOR,
                   DEFAULT_FIT, _nominal)


# ===========================================================================
# 1. BUILDABILITY  --  do the reasons describe a part the builder can place?
# ===========================================================================
# These are the reason-keys the locked single-bracket build needs. It MIRRORS
# day3_bracket.NEEDED on purpose, re-stated here so this pure layer never has to
# import the build123d-bearing builder just to know what it requires (the same
# independence rule validate.py follows). Grouped so a miss can be explained in
# human terms -- which FACE is unspecified -- not as a raw key name.
_MOTOR_KEYS = ("motor_face.hole_spacing_mm", "motor_face.pilot_dia_mm",
               "motor_face.footprint_mm", "motor_face.clearance_dia_mm",
               "motor_face.edge_margin_mm")
_WALL_KEYS = ("wall_face.clearance_dia_mm", "wall_face.edge_margin_mm",
              "wall_face.bolt_spacing_mm")
_PROCESS_KEYS = ("wall_thickness_mm", "min_wall_mm")


def missing_reasons(values):
    """The builder-required reason-keys that `resolve()` did NOT produce."""
    need = _MOTOR_KEYS + _WALL_KEYS + _PROCESS_KEYS
    return [k for k in need if k not in values]


def buildability(spec):
    """None if the resolved reasons describe a buildable single-bracket; else a
    clean refusal dict naming WHICH part of the intent is unspecified.

    This is the graceful-failure gate (Day-9 win condition). It runs only when
    every NAMED reason already resolved (so this is not an 'unknown standard'
    refusal -- it is an 'you didn't tell me enough to build anything' refusal).
    Returns: {"reason": <english>, "missing": [...keys...]} or None.
    """
    res = resolve(spec)
    if not res.ok():
        return None  # a different refusal (unresolved reasons) -- handled upstream
    values = res.values
    missing = missing_reasons(values)
    if not missing:
        return None

    motor_gone = all(k not in values for k in _MOTOR_KEYS)
    wall_gone = all(k not in values for k in _WALL_KEYS)
    parts = []
    if motor_gone:
        parts.append("no motor interface to mount -- name a motor standard "
                     "(e.g. NEMA17) so the bolt pattern has a reason")
    if wall_gone:
        parts.append("no wall interface to mount it to -- describe the wall "
                     "fasteners (e.g. two M4 bolts 30mm apart)")
    if not motor_gone and not wall_gone:
        # Some specific reasons are missing without a whole face being absent
        # (e.g. a single wall bolt has no spacing, or process/material/load are
        # incomplete so no wall thickness was derived). Name them plainly.
        nice = {
            "wall_face.bolt_spacing_mm": "the wall face needs at least two bolts "
                                         "with a stated spacing",
            "wall_thickness_mm": "the process, material and load case must all be "
                                 "given so a wall thickness can be derived",
            "min_wall_mm": "the process and material must be given so the "
                           "manufacturing floor is known",
        }
        seen = []
        for k in missing:
            msg = nice.get(k, f"the reason for `{k}` is missing")
            if msg not in seen:
                seen.append(msg)
        parts.extend(seen)

    reason = ("This isn't enough to build the bracket: " + "; ".join(parts) +
              ". The system won't invent the missing reasons -- state them and "
              "it will build.")
    return {"reason": reason, "missing": missing}


# ===========================================================================
# 2. SPATIAL CLAIMS  (section 3.4)  --  expand reasons into geometric bounds.
# ===========================================================================
# A Claim is an arithmetic assertion about one of the bracket's overall extents:
# a LOWER bound an interface forces (it must be at least this big to do its job)
# or an UPPER bound the user's stated envelope imposes (it must fit this space).
# Conflicts fall straight out of comparing them -- no kernel needed.
#
# The extents mirror day3_bracket's LOCKED composition (re-derived here, never
# imported):
#     plate_w = shelf_d = max(footprint, hole_spacing + 2*motor_edge_margin)   (X / Y)
#     wall_h  = wall_bolt_spacing + 2*wall_edge_margin                          (Z)

@dataclass(frozen=True)
class Claim:
    quantity: str          # "width_mm" (X extent) | "height_mm" (Z extent)
    op: str                # ">=" lower bound (an interface needs room) | "<=" upper (envelope cap)
    bound: float           # the mm value
    hardness: str          # fixed | required | derived  -- what may give (section 3.2)
    source_id: str         # the reason: "NEMA17", "motor_bolt_pattern", "envelope", ...
    explanation: str       # human "because ..."

    def to_dict(self):
        return {"quantity": self.quantity, "op": self.op, "bound": self.bound,
                "hardness": self.hardness, "source_id": self.source_id,
                "explanation": self.explanation}


def spatial_claims(spec, values):
    """Resolved reasons -> the list of spatial Claims they imply. Pure arithmetic
    on already-derived numbers; no geometry is authored."""
    claims = []

    def v(name):
        return values[name].value if name in values else None

    # --- lower bounds on WIDTH (X): the plate must back the motor -------------
    fp = v("motor_face.footprint_mm")
    hs = v("motor_face.hole_spacing_mm")
    mm = v("motor_face.edge_margin_mm")
    std = None
    for iface in spec.get("interfaces", []):
        if iface.get("standard"):
            std = iface["standard"]
            break
    if fp is not None:
        claims.append(Claim(
            "width_mm", ">=", round(fp, 3), "fixed", std or "motor_face",
            f"the plate must be at least the {std or 'motor'} footprint "
            f"({fp:.1f}mm) wide to back the motor"))
    if hs is not None and mm is not None:
        need = round(hs + 2 * mm, 3)
        claims.append(Claim(
            "width_mm", ">=", need, "fixed", "motor_bolt_pattern",
            f"the bolt pattern ({hs:.2f}mm) plus its edge margins (2x{mm:.0f}mm) "
            f"needs {need:.1f}mm of plate width"))

    # --- lower bound on HEIGHT (Z): the wall bolt column + margins ------------
    s_w = v("wall_face.bolt_spacing_mm")
    m_w = v("wall_face.edge_margin_mm")
    if s_w is not None and m_w is not None:
        need = round(s_w + 2 * m_w, 3)
        claims.append(Claim(
            "height_mm", ">=", need, "fixed", "wall_bolt_column",
            f"the two wall bolts {s_w:.0f}mm apart plus edge margins (2x{m_w:.0f}mm) "
            f"need {need:.1f}mm of plate height"))

    # --- upper bounds from a STATED envelope (a 'required' reason) ------------
    # The envelope is the one place the user states an outer dimension; like a
    # mating spacing it is a fact about reality (the space the part must fit),
    # never an invented or computed number. Its provenance role is 'fixed' in the
    # trace (resolve() emits it), but as a CONSTRAINT it is 'required' -- a human
    # could relax it (section 3.2), which is why the resolutions below offer to.
    env_w = v("envelope.max_width_mm")
    if env_w is not None:
        claims.append(Claim(
            "width_mm", "<=", round(env_w, 3), "required", "envelope",
            f"the part must fit the stated {env_w:.0f}mm-wide space"))
    env_h = v("envelope.max_height_mm")
    if env_h is not None:
        claims.append(Claim(
            "height_mm", "<=", round(env_h, 3), "required", "envelope",
            f"the part must fit the stated {env_h:.0f}mm-tall space"))

    return claims


# ===========================================================================
# 3. CONFLICT DETECTION  --  an unsatisfiable claim set (section 3.4 / 3.7).
# ===========================================================================
_TOL = 1e-6


@dataclass(frozen=True)
class Conflict:
    quantity: str
    lower: Claim           # the binding lower bound (an interface needs this much)
    upper: Claim           # the binding upper bound (the envelope allows only this)

    @property
    def gap(self):
        return self.lower.bound - self.upper.bound


def find_conflicts(claims):
    """A conflict on a quantity = its largest lower bound exceeds its smallest
    upper bound. Returns the Conflicts found, biggest gap first."""
    by_q = {}
    for c in claims:
        by_q.setdefault(c.quantity, []).append(c)
    out = []
    for q, cs in by_q.items():
        lows = [c for c in cs if c.op == ">="]
        highs = [c for c in cs if c.op == "<="]
        if not lows or not highs:
            continue
        binding_low = max(lows, key=lambda c: c.bound)
        binding_high = min(highs, key=lambda c: c.bound)
        if binding_low.bound > binding_high.bound + _TOL:
            out.append(Conflict(q, binding_low, binding_high))
    out.sort(key=lambda cf: cf.gap, reverse=True)
    return out


# ===========================================================================
# 4. RESOLUTIONS  --  for an envelope-vs-interface width clash, the trade space.
# ===========================================================================
def _required_width_for_standard(std, fit=DEFAULT_FIT):
    """The plate width a given NEMA standard forces, re-derived from the SAME
    reasons resolve() uses: max(footprint, hole_spacing + 2*edge_margin), where
    edge_margin = EDGE_MARGIN_FACTOR x the bolt's nominal diameter. Returns None
    for an un-encoded standard (we can't claim it fits if we don't know it)."""
    t = NEMA.get(std)
    if t is None:
        return None
    nom = _nominal(t["bolt_size"])
    if nom is None:
        return None
    margin = EDGE_MARGIN_FACTOR * nom
    return round(max(t["footprint_mm"], t["hole_spacing_mm"] + 2 * margin), 3)


def _resolutions(conflict, spec):
    """Costed ways out of a conflict, each traced to the reason it relaxes or
    changes (section 3.7). Only options that ACTUALLY resolve the clash are
    offered -- an honest, localized trade space, never a guess."""
    res = []
    low, high = conflict.lower, conflict.upper

    # Always available: relax the stated envelope to fit what the interface needs.
    if high.source_id == "envelope":
        res.append({
            "relax": "envelope",
            "to": f">={low.bound:.1f}mm",
            "cost": f"won't fit the original {high.bound:.0f}mm space"})

    # For a WIDTH clash driven by the motor, offer any SMALLER encoded standard
    # whose own required width fits under the envelope cap. Reason-driven, not a
    # hardcoded list -- a newly-encoded standard becomes an option for free.
    if conflict.quantity == "width_mm" and high.source_id == "envelope":
        current = None
        for iface in spec.get("interfaces", []):
            if iface.get("standard"):
                current = iface["standard"]
                break
        fits = []
        for std in sorted(NEMA):
            if std == current:
                continue
            w = _required_width_for_standard(std)
            if w is not None and w <= high.bound + _TOL:
                fits.append((std, w))
        fits.sort(key=lambda sw: sw[1])
        for std, w in fits:
            res.append({
                "change": "motor_face",
                "to": std,
                "cost": f"{std} fits ({w:.1f}mm <= {high.bound:.0f}mm) but is a "
                        f"smaller motor with less torque"})
        if not fits:
            # Honest dead-end note: nothing we know fits, so widening is the only way.
            res.append({
                "note": f"no encoded motor standard fits a {high.bound:.0f}mm "
                        f"width; widening the space is the only option"})
    return res


def conflict_report(spec):
    """The section-3.7 conflict report for a spec, or None if it is feasible.

    INDEPENDENT by construction: resolves the spec itself and re-derives the
    extents from the reasons (never the builder's numbers). Returns None when the
    spec doesn't even resolve (that is the lookup-level refusal, handled
    upstream) so this only ever speaks to the GEOMETRIC clash.
    """
    res = resolve(spec)
    if not res.ok():
        return None
    conflicts = find_conflicts(spatial_claims(spec, res.values))
    if not conflicts:
        return None
    cf = conflicts[0]  # report the binding (biggest-gap) clash for a clear story
    low, high = cf.lower, cf.upper
    report = {
        "quantity": cf.quantity,
        "between": [low.source_id, high.source_id],
        "required_min_mm": low.bound,
        "stated_max_mm": high.bound,
        "reason": (f"{low.explanation}, but {high.explanation} "
                   f"-- {low.bound:.1f}mm > {high.bound:.0f}mm, so it cannot fit"),
        "resolutions": _resolutions(cf, spec),
        # every claim, so an engineer can see the full feasibility picture
        "claims": [c.to_dict() for c in spatial_claims(spec, res.values)],
    }
    return report


# ===========================================================================
# 5. Self-tests -- run directly:  python3 claims.py   (no kernel, no key)
# ===========================================================================
if __name__ == "__main__":
    def _spec(standard="NEMA17", method="FDM", material="PLA", load="light",
              envelope=None):
        s = {
            "requirements": {"load_case": load, "safety_factor": 2.0},
            "interfaces": [
                {"id": "motor_face", "standard": standard, "hardness": "fixed"},
                {"id": "wall_face", "fastener": "M4", "count": 2,
                 "spacing_mm": 30, "hardness": "required"},
            ],
            "process": {"method": method, "material": material},
        }
        if envelope is not None:
            s["envelope"] = envelope
        return s

    # --- A. a fully-stated spec is buildable and feasible --------------------
    assert buildability(_spec()) is None
    assert conflict_report(_spec()) is None
    print("ok  feasible NEMA17 part: buildable, no conflict")

    # --- B. the canonical section-3.4 example: NEMA17 in a 40mm envelope -----
    rep = conflict_report(_spec(envelope={"max_width_mm": 40}))
    assert rep is not None, "NEMA17 in a 40mm space must be infeasible"
    assert rep["quantity"] == "width_mm"
    assert "envelope" in rep["between"]
    # NEMA17 needs max(42.3, 31+2*6)=43.0mm of width; 43.0 > 40 -> INFEASIBLE.
    assert abs(rep["required_min_mm"] - 43.0) < 1e-6, rep["required_min_mm"]
    assert abs(rep["stated_max_mm"] - 40.0) < 1e-6
    # the only honest way out is to widen the space (no encoded motor fits 40mm)
    relaxes = [r for r in rep["resolutions"] if r.get("relax") == "envelope"]
    assert relaxes and relaxes[0]["to"] == ">=43.0mm", rep["resolutions"]
    assert not [r for r in rep["resolutions"] if r.get("change")], \
        "no smaller standard fits 40mm, so none should be offered"
    print("ok  NEMA17 in 40mm envelope -> INFEASIBLE, localized, "
          f"required {rep['required_min_mm']:.1f} > {rep['stated_max_mm']:.0f}")

    # --- C. the RICH trade space: NEMA23 in a 50mm envelope ------------------
    # NEMA23 needs max(56.4, 47.14+2*10)=67.14mm; 67.14 > 50 -> infeasible. But
    # NEMA17 needs only 43.0mm <= 50 -> a real 'downsize the motor' resolution
    # exists ALONGSIDE 'widen the space'. The section-3.7 trade space in full.
    rep2 = conflict_report(_spec(standard="NEMA23", method="CNC",
                                 material="aluminium",
                                 envelope={"max_width_mm": 50}))
    assert rep2 is not None
    assert abs(rep2["required_min_mm"] - 67.14) < 1e-2, rep2["required_min_mm"]
    changes = [r for r in rep2["resolutions"] if r.get("change") == "motor_face"]
    assert changes and changes[0]["to"] == "NEMA17", rep2["resolutions"]
    assert [r for r in rep2["resolutions"] if r.get("relax") == "envelope"]
    print("ok  NEMA23 in 50mm envelope -> two costed resolutions "
          "(downsize to NEMA17, or widen to >=67.1mm)")

    # --- D. a generous envelope is feasible (no false positive) --------------
    assert conflict_report(_spec(envelope={"max_width_mm": 80})) is None
    print("ok  NEMA17 in 80mm envelope: feasible, no spurious conflict")

    # --- E. height conflict too: a short envelope vs the wall bolt column ----
    # wall_h = 30 + 2*8 = 46mm; cap height at 40 -> infeasible on height.
    reph = conflict_report(_spec(envelope={"max_height_mm": 40}))
    assert reph is not None and reph["quantity"] == "height_mm", reph
    assert abs(reph["required_min_mm"] - 46.0) < 1e-6
    print("ok  46mm-tall part in a 40mm-tall space -> INFEASIBLE on height")

    # --- F. graceful failure: 'mount a banana' resolves to nothing buildable -
    banana = {"requirements": {"load_case": "light"},
              "interfaces": [{"id": "thing", "hardness": "required"}],  # no std/fastener
              "process": {"method": "FDM", "material": "PLA"}}
    b = buildability(banana)
    assert b is not None, "an intent with no real interfaces must refuse"
    assert "no motor interface" in b["reason"] and "no wall interface" in b["reason"]
    print("ok  'mount a banana' (no interfaces) -> clean buildability refusal")

    # a half-spec: motor named, wall face omitted entirely
    half = {"requirements": {"load_case": "light"},
            "interfaces": [{"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"}],
            "process": {"method": "FDM", "material": "PLA"}}
    bh = buildability(half)
    assert bh is not None and "no wall interface" in bh["reason"]
    assert "no motor interface" not in bh["reason"]   # the motor DID resolve
    print("ok  motor-only spec -> refusal names the wall face as missing")

    # an un-encoded standard is NOT a buildability case (it's an unresolved
    # refusal handled upstream): buildability stays silent on it.
    assert buildability(_spec(standard="NEMA99")) is None
    assert conflict_report(_spec(standard="NEMA99")) is None
    print("ok  un-encoded standard left to the upstream (unresolved) refusal")

    print("\nAll claims-layer self-tests passed. Spatial claims + conflict report "
          "(section 3.4 / 3.7) and the buildability gate hold -- the infeasible "
          "and the under-specified are caught by arithmetic, before the kernel.")
