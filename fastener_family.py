"""
fastener_family.py  --  CATALOG FAMILY (ARCHITECTURE PROOF): socket head cap
screw (ISO 4762, historically DIN 912).

STATUS -- OUT-OF-CORE as a PRODUCT SURFACE (2026-07-14 strategic checkpoint).
The buyer is a CUSTOM-MANUFACTURING SERVICE (Xometry/Protolabs/SendCutSend/
Fictiv-class), not a catalog distributor -- confirmed 2026-06-11a, re-confirmed
2026-07-14. Nobody orders a custom-fab M6 socket head cap screw: a stock one
is ~$0.15 and same-day; a machined one is ~$40+ and weeks out. That order does
not exist for this buyer. This module's real job was already done: it proved
the Family Template Registry generalizes to the cleanest possible
standards-defined geometry (unambiguous dimensions, a real published table).
It passed that job. KEPT, not extended, not counted as product-surface
coverage; still fully wired (registry/catalog/CI) so it costs nothing to
retain, same treatment 2026-06-11a gave the DFM modules.

SOURCE + EDITION: dimensions transcribed from ISO 4762 (hex socket head cap
screws). NOTE ON THE STANDARD ITSELF: DIN 912, the standard this table's
public reference sources cite alongside ISO 4762, was WITHDRAWN and formally
superseded by ISO 4762 (Germany's own current standard is DIN EN ISO 4762);
"DIN 912 / ISO 4762" together remains common industry shorthand, but the
LIVE governing document is ISO 4762. # VERIFY -- transcribed from public
reference tables (engineersedge.com, ssr-precision.com), not the primary ISO
document itself (specific edition/year not confirmed) or independently
checked by the engineer. Whether to purchase the primary ISO 4762 document
(~$100-500) is a BUSINESS decision -- escalated, not spent unilaterally.

THREADS: PERMANENTLY DEPRIORITIZED -- A DECISION, NOT A GAP (2026-07-14). For
a fab buyer, a thread is a CALLOUT the shop taps to spec, not a geometric
feature -- cutting a real helical thread adds file weight and zero
manufacturing information for this customer. The shank is modelled as a
SMOOTH cylinder at the nominal (major) thread diameter; the hex socket recess
in the head is likewise not cut (socket_dia_mm is still recorded in the
provenance trace for completeness, unused geometrically). This is not staged
for a future pass -- it is the correct model for this buyer, permanently.

Frame: the head's bottom face (the bearing face, what clamps the joint) sits
at Z=0; the head rises into +Z, the shank descends into -Z.
"""

from __future__ import annotations

from math import isclose

from provenance import derived, fixed, DrivenValue
from rules import ResolveResult

# ===========================================================================
# 1. THE LOOKUP TABLE  --  ISO 4762 / DIN 912 socket head cap screw, # VERIFY.
# SOURCE: ISO 4762 (live governing standard; DIN 912 withdrawn, superseded by
# it -- see module docstring). EDITION: not confirmed against the primary ISO
# document; transcribed from public reference tables (engineersedge.com,
# ssr-precision.com). Buying the primary document is a business call, not made
# here (2026-07-14).
# ===========================================================================
DIN912 = {
    #            nominal_dia   head_dia   head_height   socket_across_flats  (all mm)
    "M3": {"nominal_dia_mm": 3.0, "head_dia_mm": 5.5, "head_height_mm": 3.0, "socket_dia_mm": 2.5},
    "M4": {"nominal_dia_mm": 4.0, "head_dia_mm": 7.0, "head_height_mm": 4.0, "socket_dia_mm": 3.0},
    "M5": {"nominal_dia_mm": 5.0, "head_dia_mm": 8.5, "head_height_mm": 5.0, "socket_dia_mm": 4.0},
    "M6": {"nominal_dia_mm": 6.0, "head_dia_mm": 10.0, "head_height_mm": 6.0, "socket_dia_mm": 5.0},
    "M8": {"nominal_dia_mm": 8.0, "head_dia_mm": 13.0, "head_height_mm": 8.0, "socket_dia_mm": 6.0},
}

# Common stocked lengths per the standard's length series (mm). A catalog SKU
# is (thread designation, length); this is the menu the adapter's dimension
# table draws from. # VERIFY against a real distributor's stocked range.
STOCK_LENGTHS_MM = (8.0, 10.0, 12.0, 16.0, 20.0, 25.0, 30.0, 40.0)


# ===========================================================================
# 2. resolve_fastener()  --  reasons -> numbers, same discipline as rules.resolve.
# ===========================================================================
def _check_spec_shape(spec):
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    thread = spec.get("thread")
    if thread is not None and not isinstance(thread, dict):
        raise TypeError("spec['thread'] must be a dict")


def resolve_fastener(spec) -> ResolveResult:
    """spec = {"thread": {"designation": "M4", "hardness": "fixed"},
               "length_mm": 16.0}
    -> ResolveResult, same shape rules.resolve() produces (values traced to
    driven_by reasons; unresolved reports a NAMED-but-unknown reason, never
    silently swallowed; NO REASON -> NO NUMBER)."""
    _check_spec_shape(spec)
    values, unresolved = {}, []

    thread = spec.get("thread") or {}
    designation = thread.get("designation")
    if designation is not None:
        t = DIN912.get(designation)
        if t is None:
            unresolved.append(("thread_designation", designation))
        else:
            for key, unit_name in (("nominal_dia_mm", "nominal thread diameter"),
                                   ("head_dia_mm", "head diameter"),
                                   ("head_height_mm", "head height"),
                                   ("socket_dia_mm", "hex socket across-flats")):
                values[key] = derived(
                    t[key], "mm", "interface", f"DIN912_{designation}",
                    f"{unit_name} per ISO 4762 / DIN 912 for {designation}")

    # length is a STATED catalog fact (which SKU), not derived from anything
    # else -- same role as the bracket's wall-bolt spacing: a mating/ordering
    # fact reality fixes, refused rather than invented if absent.
    length = spec.get("length_mm")
    if length is not None:
        try:
            length = float(length)
        except (TypeError, ValueError):
            unresolved.append(("length_mm", length))
        else:
            if length <= 0:
                unresolved.append(("length_mm", length))
            else:
                values["length_mm"] = fixed(
                    length, "mm", "requirement", "sku_length",
                    f"stated shank length (catalog SKU): {length:g}mm")

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 3. build_fastener()  --  numbers -> solid. NO dimension literals.
# ===========================================================================
NEEDED = ["nominal_dia_mm", "head_dia_mm", "head_height_mm", "length_mm"]


class FastenerRefused(Exception):
    """Raised instead of building a wrong part when the spec can't be honoured."""


def _inputs(values):
    missing = [k for k in NEEDED if k not in values]
    if missing:
        raise FastenerRefused(
            "cannot build -- these reasons produced no value: " + ", ".join(missing))
    return {k: values[k].value for k in NEEDED}


def build_fastener(spec):
    """spec -> (part, values, layout). Refuses rather than build a wrong part."""
    from build123d import BuildPart, Cylinder, Locations, Mode

    res = resolve_fastener(spec)
    if not res.ok():
        raise FastenerRefused(
            "spec names reasons this layer can't honour: " + ", ".join(
                f"{kind}={ref}" for kind, ref in res.unresolved))
    V = _inputs(res.values)

    d = V["nominal_dia_mm"]
    hd = V["head_dia_mm"]
    hh = V["head_height_mm"]
    L = V["length_mm"]

    with BuildPart() as bp:
        # head: bottom bearing face at Z=0, rises into +Z
        with Locations((0, 0, hh / 2)):
            Cylinder(hd / 2, hh)
        # shank: descends from Z=0 into -Z (threads not modelled -- see docstring)
        with Locations((0, 0, -L / 2)):
            Cylinder(d / 2, L)

    layout = {"head_dia_mm": hd, "head_height_mm": hh, "shank_dia_mm": d, "length_mm": L}
    return bp.part, res.values, layout


# ===========================================================================
# Self-tests -- run directly:  py -3.12 fastener_family.py
# ===========================================================================
if __name__ == "__main__":
    import json

    def close(a, b):
        return isclose(a, b, rel_tol=0, abs_tol=1e-9)

    spec = {"thread": {"designation": "M4", "hardness": "fixed"}, "length_mm": 16.0}
    res = resolve_fastener(spec)
    assert res.ok()
    r = res.values
    assert close(r["nominal_dia_mm"].value, 4.0)
    assert close(r["head_dia_mm"].value, 7.0)
    assert close(r["head_height_mm"].value, 4.0)
    assert close(r["socket_dia_mm"].value, 3.0)
    assert close(r["length_mm"].value, 16.0)
    assert r["length_mm"].driven_by.role == "fixed"
    assert r["nominal_dia_mm"].driven_by.source_id == "DIN912_M4"
    for name, dv in r.items():
        assert isinstance(dv, DrivenValue), name
        assert dv.driven_by.explanation.strip(), name

    # --- unknown thread size is surfaced, never guessed ----------------------
    bad = resolve_fastener({"thread": {"designation": "M9"}, "length_mm": 10.0})
    assert not bad.ok()
    assert ("thread_designation", "M9") in bad.unresolved
    assert "nominal_dia_mm" not in bad.values             # nothing invented

    # --- missing length is refused, not defaulted -----------------------------
    no_len = resolve_fastener({"thread": {"designation": "M4"}})
    assert "length_mm" not in no_len.values
    assert no_len.ok()   # no NAMED-but-unknown reason -- just silent absence

    # --- a garbage length is surfaced --------------------------------------
    bad_len = resolve_fastener({"thread": {"designation": "M4"}, "length_mm": -5})
    assert ("length_mm", -5) in bad_len.unresolved

    # --- THE RECOMPUTE: M4 -> M5, numbers AND provenance follow ---------------
    spec2 = {"thread": {"designation": "M5", "hardness": "fixed"}, "length_mm": 16.0}
    r2 = resolve_fastener(spec2).values
    assert close(r2["head_dia_mm"].value, 8.5)
    assert r2["head_dia_mm"].driven_by.source_id == "DIN912_M5"
    assert close(r2["length_mm"].value, 16.0)              # length untouched

    # --- build123d gate: two different correct parts from changed reasons ----
    partA, valsA, layoutA = build_fastener(spec)
    partB, valsB, layoutB = build_fastener(spec2)
    assert partA.volume > 0 and partB.volume > 0
    assert not close(partA.volume, partB.volume)           # M4 != M5, genuinely different
    solids_a, solids_b = partA.solids(), partB.solids()
    assert len(solids_a) == 1 and len(solids_b) == 1       # one fused solid each
    bbA, bbB = partA.bounding_box(), partB.bounding_box()
    assert isclose(bbA.size.Z, 16.0 + 4.0, abs_tol=1e-6)   # length + M4 head height
    assert isclose(bbB.size.Z, 16.0 + 5.0, abs_tol=1e-6)   # length + M5 head height
    assert isclose(bbA.size.X, 7.0, abs_tol=1e-6)          # M4 head diameter governs
    assert isclose(bbB.size.X, 8.5, abs_tol=1e-6)          # M5 head diameter governs

    # --- refusal: an unbuildable spec raises FastenerRefused, not a crash -----
    try:
        build_fastener({"thread": {"designation": "M9"}, "length_mm": 10.0})
        raise AssertionError("expected FastenerRefused for an unknown thread")
    except FastenerRefused:
        pass

    print("fastener_family.py self-tests passed (DIN912 table; refuse-not-invent; "
          "M4->M5 recompute genuinely changes head/shank geometry).")
    print(json.dumps({k: v.to_dict() for k, v in r.items()}, indent=2))
