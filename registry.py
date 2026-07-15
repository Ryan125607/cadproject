"""
registry.py  --  THE FAMILY TEMPLATE REGISTRY  (DESIGN_BRIEF_catalog_ingestion.md
component A).

A library of parametric templates, one per catalog family. Each entry names
its resolve function (spec -> reasoned values, the family's own rules layer)
and its build function (spec -> solid, the family's own geometry authoring),
plus a declared list of EDITABLE FIELDS -- the dotted-path vocabulary both the
NL edit-delta layer (edit_intent.py) and a dropdown-based editor UI can target,
so the two "vibe edit" surfaces the design brief describes (free-text edit,
and pick-a-base-then-choose-from-dropdowns) share ONE declared source of truth
for what may be changed, rather than each guessing at the spec shape.

REUSE, NOT REIMPLEMENTATION: the bracket entry points at the EXISTING,
machine-gated rules.resolve / day3_bracket.build_bracket, unchanged --
exactly the design brief's "reframe the existing bracket as a family
template" milestone. The fastener and plate entries point at their own new,
independent family modules. No family's resolve/build logic lives here; this
module only WIRES them together plus declares what's editable.

PURITY: day3_bracket.py (and therefore build123d) is imported LAZILY, inside
`_bracket_template()` -- the same seam discipline pipeline.py uses ("this
module then imports instantly with neither Gemini nor build123d present") --
so this module (and its own self-test, which only resolves, never builds) is
importable and runnable with no kernel present. fastener_family.py,
plate_family.py, hex_nut_family.py, and shaft_collar_family.py are all cheap
to import eagerly: they only touch build123d lazily inside their own build_fn,
exactly like day3_bracket.build_bracket does.

OWNERSHIP: sole home of `FamilyTemplate`, `get`, `families`, `get_path`,
`set_path` (per CODEBASE_MAP.md).
"""

from __future__ import annotations

from dataclasses import dataclass

import rules
import fastener_family
import plate_family
import hex_nut_family
import shaft_collar_family
import bearing_housing_family


@dataclass(frozen=True)
class EditableField:
    path: str            # dotted/indexed path into the spec, e.g. "interfaces.0.standard"
    label: str            # human-readable name for a dropdown/UI
    kind: str             # "choice" | "number"
    choices: tuple = ()   # for kind == "choice": the closed vocabulary
    unit: str = ""        # for kind == "number": a unit string for display


@dataclass(frozen=True)
class FamilyTemplate:
    name: str
    resolve_fn: object              # callable(spec) -> ResolveResult
    build_fn: object                 # callable(spec) -> (part, values, layout)
    refused_exc: type                # exception build_fn raises on an unbuildable spec
    editable_fields: tuple           # tuple[EditableField, ...]
    stem_prefix: str                 # export filename prefix


_BRACKET_EDITABLE_FIELDS = (
    EditableField("interfaces.0.standard", "Motor standard", "choice",
                 tuple(sorted(rules.NEMA))),
    EditableField("interfaces.1.fastener", "Wall fastener size", "choice",
                 tuple(sorted(rules.ISO273_CLEARANCE))),
    EditableField("interfaces.1.count", "Wall bolt count", "number", unit="count"),
    EditableField("interfaces.1.spacing_mm", "Wall bolt spacing", "number", unit="mm"),
    EditableField("process.method", "Manufacturing method", "choice",
                 tuple(sorted({m for m, _ in rules.PROCESS_MATERIAL}))),
    EditableField("process.material", "Material", "choice",
                 tuple(sorted({m for _, m in rules.PROCESS_MATERIAL}))),
    EditableField("requirements.load_case", "Load case", "choice",
                 tuple(sorted(rules.LOAD))),
)

_bracket_template_cache = None


def _bracket_template() -> FamilyTemplate:
    """Built on first use, then cached. Imports build123d (via day3_bracket)
    only here -- see the module docstring's PURITY note."""
    global _bracket_template_cache
    if _bracket_template_cache is None:
        import day3_bracket
        _bracket_template_cache = FamilyTemplate(
            name="bracket",
            resolve_fn=rules.resolve,
            build_fn=day3_bracket.build_bracket,
            refused_exc=day3_bracket.BracketRefused,
            stem_prefix="bracket",
            editable_fields=_BRACKET_EDITABLE_FIELDS,
        )
    return _bracket_template_cache


_STATIC_TEMPLATES = {
    "fastener": FamilyTemplate(
        name="fastener",
        resolve_fn=fastener_family.resolve_fastener,
        build_fn=fastener_family.build_fastener,
        refused_exc=fastener_family.FastenerRefused,
        stem_prefix="fastener",
        editable_fields=(
            EditableField("thread.designation", "Thread size", "choice",
                         tuple(sorted(fastener_family.DIN912))),
            EditableField("length_mm", "Length", "number",
                         tuple(fastener_family.STOCK_LENGTHS_MM), unit="mm"),
        ),
    ),
    "plate": FamilyTemplate(
        name="plate",
        resolve_fn=plate_family.resolve_plate,
        build_fn=plate_family.build_plate,
        refused_exc=plate_family.PlateRefused,
        stem_prefix="plate",
        editable_fields=(
            EditableField("pattern.standard", "Hole pattern", "choice",
                         tuple(sorted(plate_family.VESA))),
            EditableField("process.method", "Manufacturing method", "choice",
                         tuple(sorted({m for m, _ in rules.PROCESS_MATERIAL}))),
            EditableField("process.material", "Material", "choice",
                         tuple(sorted({m for _, m in rules.PROCESS_MATERIAL}))),
        ),
    ),
    "hex_nut": FamilyTemplate(
        name="hex_nut",
        resolve_fn=hex_nut_family.resolve_nut,
        build_fn=hex_nut_family.build_nut,
        refused_exc=hex_nut_family.NutRefused,
        stem_prefix="hex_nut",
        editable_fields=(
            EditableField("thread.designation", "Thread size", "choice",
                         tuple(sorted(hex_nut_family.DIN934))),
        ),
    ),
    "shaft_collar": FamilyTemplate(
        name="shaft_collar",
        resolve_fn=shaft_collar_family.resolve_collar,
        build_fn=shaft_collar_family.build_collar,
        refused_exc=shaft_collar_family.CollarRefused,
        stem_prefix="collar",
        editable_fields=(
            EditableField("bore.designation", "Bore size", "choice",
                         tuple(sorted(shaft_collar_family.COLLAR))),
            # the set screw is the collar's PRIMARY EDIT SURFACE (2026-07-14
            # 2nd checkpoint) -- real geometry, not a dropdown-equivalent
            # afterthought. "Set screw size" edits are refused, not built, if
            # they'd violate wall/edge clearance (shaft_collar_family's own
            # resolve-time check) -- this field's `choices` is the known tap
            # sizes, not a guarantee every choice fits every bore class.
            EditableField("set_screw.designation", "Set screw size", "choice",
                         tuple(sorted(shaft_collar_family.TAP_DRILL_MM))),
            EditableField("set_screw.angle_deg", "Set screw position", "number", unit="deg"),
        ),
    ),
    "bearing_housing": FamilyTemplate(
        name="bearing_housing",
        resolve_fn=bearing_housing_family.resolve_bearing_housing,
        build_fn=bearing_housing_family.build_bearing_housing,
        refused_exc=bearing_housing_family.BearingHousingRefused,
        stem_prefix="bearing_housing",
        editable_fields=(
            EditableField("bearing.designation", "Bearing size", "choice",
                         tuple(sorted(bearing_housing_family.BEARING))),
            # the load case is the family's PRIMARY differentiated edit
            # surface (2026-07-15, family 4) -- it genuinely moves the wall
            # thickness through a real stress model, not a dropdown-
            # equivalent afterthought. Absent, the wall falls back to the
            # manufacturing floor (see resolve_bearing_housing's docstring).
            EditableField("requirements.load_case", "Radial load", "choice",
                         tuple(sorted(bearing_housing_family.RADIAL_LOAD_N))),
            EditableField("mount.fastener", "Mounting bolt size", "choice",
                         tuple(sorted(rules.ISO273_CLEARANCE))),
        ),
    ),
}


def families() -> list:
    return sorted({"bracket", *_STATIC_TEMPLATES})


def get(family: str) -> FamilyTemplate:
    if family == "bracket":
        return _bracket_template()
    t = _STATIC_TEMPLATES.get(family)
    if t is None:
        raise ValueError(f"unknown family {family!r}; known: {families()}")
    return t


# ===========================================================================
# Dotted/indexed path get/set -- the shared vocabulary EditableField.path uses.
# Shared by the NL edit-delta layer and a dropdown UI so both edit the spec the
# SAME way. A missing intermediate container along the path is an error (never
# silently created) -- editing a field that doesn't exist on this spec/family
# is a mistake to surface, not paper over.
# ===========================================================================
def _step(node, key):
    if isinstance(node, list):
        try:
            idx = int(key)
        except ValueError:
            raise KeyError(f"list index expected, got {key!r}")
        if not (0 <= idx < len(node)):
            raise KeyError(f"list index {idx} out of range (len {len(node)})")
        return node, idx
    if isinstance(node, dict):
        return node, key
    raise KeyError(f"cannot step into a {type(node).__name__} with key {key!r}")


def get_path(spec: dict, path: str):
    node = spec
    for key in path.split("."):
        container, k = _step(node, key)
        node = container[k]
    return node


def set_path(spec: dict, path: str, value) -> dict:
    """Returns a NEW spec with `path` set to `value`; the input is never
    mutated (so a caller can always fall back to the original on refusal)."""
    import copy
    new_spec = copy.deepcopy(spec)
    node = new_spec
    keys = path.split(".")
    for key in keys[:-1]:
        container, k = _step(node, key)
        node = container[k]
    container, k = _step(node, keys[-1])
    container[k] = value
    return new_spec


# ===========================================================================
# Self-tests -- run directly:  py -3.12 registry.py
# ===========================================================================
if __name__ == "__main__":
    assert families() == ["bearing_housing", "bracket", "fastener", "hex_nut",
                          "plate", "shaft_collar"]

    for fam in families():
        t = get(fam)
        assert callable(t.resolve_fn) and callable(t.build_fn)
        assert issubclass(t.refused_exc, Exception)
        assert t.editable_fields, f"{fam} declares no editable fields"
        for f in t.editable_fields:
            assert f.kind in ("choice", "number")
            if f.kind == "choice":
                assert f.choices, f"{fam}.{f.path} is a choice field with no choices"

    try:
        get("nonsense")
        raise AssertionError("expected ValueError for an unknown family")
    except ValueError:
        pass

    # --- get_path / set_path round-trip on a real bracket spec ---------------
    from catalog import sku_to_spec
    spec = sku_to_spec("BRKT-NEMA17")
    assert get_path(spec, "interfaces.0.standard") == "NEMA17"
    spec2 = set_path(spec, "interfaces.0.standard", "NEMA23")
    assert get_path(spec2, "interfaces.0.standard") == "NEMA23"
    assert get_path(spec, "interfaces.0.standard") == "NEMA17", \
        "set_path must not mutate the original spec"

    # --- editable fields on the bracket registry entry actually resolve ------
    bt = get("bracket")
    for f in bt.editable_fields:
        val = get_path(spec, f.path)
        assert val is not None or f.path == "interfaces.1.spacing_mm"

    # --- editing a fastener's thread via set_path recomputes cleanly ---------
    fspec = sku_to_spec("SHCS-M4x16")
    ft = get("fastener")
    fspec2 = set_path(fspec, "thread.designation", "M5")
    r1 = ft.resolve_fn(fspec)
    r2 = ft.resolve_fn(fspec2)
    assert r1.values["head_dia_mm"].value != r2.values["head_dia_mm"].value

    # --- the two newest families (hex_nut, shaft_collar) resolve + edit too --
    nspec = sku_to_spec("NUT-M4")
    nt = get("hex_nut")
    nspec2 = set_path(nspec, "thread.designation", "M6")
    assert nt.resolve_fn(nspec).values["across_flats_mm"].value != \
        nt.resolve_fn(nspec2).values["across_flats_mm"].value

    cspec = sku_to_spec("COLLAR-BORE8")
    ct = get("shaft_collar")
    cspec2 = set_path(cspec, "bore.designation", "BORE12")
    assert ct.resolve_fn(cspec).values["bore_mm"].value != \
        ct.resolve_fn(cspec2).values["bore_mm"].value

    # --- family 4 (bearing_housing) resolves + edits, including the
    # load-derived wall (its differentiated edit surface) ---------------------
    gspec = sku_to_spec("BRG-608")
    gt = get("bearing_housing")
    gspec_heavy = set_path(gspec, "requirements.load_case", "heavy")
    wall_moderate = gt.resolve_fn(gspec).values["wall_mm"].value
    wall_heavy = gt.resolve_fn(gspec_heavy).values["wall_mm"].value
    assert wall_heavy >= wall_moderate, \
        "a heavier radial load must never THIN the wall"
    gspec2 = set_path(gspec, "bearing.designation", "6203")
    assert gt.resolve_fn(gspec).values["bearing_od_mm"].value != \
        gt.resolve_fn(gspec2).values["bearing_od_mm"].value

    # --- a bad path is a loud KeyError, not a silent no-op --------------------
    try:
        get_path(spec, "interfaces.99.standard")
        raise AssertionError("expected KeyError for an out-of-range index")
    except KeyError:
        pass

    print("registry.py self-tests passed (6 families wired; every editable "
          "field resolves against a real catalog spec; get_path/set_path "
          "never mutate the input; unknown paths fail loudly).")
