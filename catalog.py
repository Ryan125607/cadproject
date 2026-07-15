"""
catalog.py  --  THE CATALOG DIMENSION ADAPTER  (DESIGN_BRIEF_catalog_ingestion.md
component B).

Parses a "vendor/standard dimension source" into a base resolved-values spec
for a chosen SKU -- isolating all source-specific menu-building behind one
boundary so the rest of the engine never sees catalog-format mess. Per the
design brief's §5 sourcing decision: every dimension here traces to a PUBLIC
STANDARD already encoded as data in this project (rules.NEMA,
fastener_family.DIN912, plate_family.VESA, hex_nut_family.DIN934,
shaft_collar_family.COLLAR, bearing_housing_family.BEARING) -- this module
invents NO new numbers of its own. It reads those tables (declared reuse, not
a duplicate dimension source) and adds only the catalog-level bookkeeping: a
SKU code, a human description, and the assembled BASE SPEC each family's
resolve_fn expects.

FAMILY STATUS (2026-07-14 strategic checkpoint, family 4 added 2026-07-15):
the confirmed buyer is a custom-manufacturing service, not a catalog
distributor. `fastener` and `hex_nut` are OUT-OF-CORE architecture proofs --
no fab-shop order exists for a custom-machined standard screw/nut -- kept
live and searchable (cheap to retain) but NOT counted as product-surface
coverage. `bracket`/`plate`/`shaft_collar`/`bearing_housing` are the real
coverage (20 of 32 SKUs). See each family module's own docstring and
CODEBASE_MAP.md Layer 5 for the full reasoning.

OWNERSHIP: sole home of the SKU catalog, `list_skus`, `sku_info`,
`sku_to_spec`, `search_parts` (per CODEBASE_MAP.md).
"""

from __future__ import annotations

import copy

from rules import NEMA
from fastener_family import DIN912
from plate_family import VESA
from hex_nut_family import DIN934
from shaft_collar_family import COLLAR
from bearing_housing_family import BEARING

# ===========================================================================
# 1. THE CATALOG  --  one entry per SKU: a description + a BASE spec.
# Base specs use each family's own default "as commonly sold" configuration
# (e.g. a bracket's wall-mounting fasteners, a plate's default process) --
# all editable afterward via a spec delta. No dimension here is typed: every
# numeric value in these specs is a REASON (a standard name, a length, a
# process/material pair), never a computed geometric consequence.
# ===========================================================================
_DEFAULT_WALL_FACE = {"id": "wall_face", "fastener": "M4", "count": 2,
                      "spacing_mm": 30, "hardness": "required"}

CATALOG = {
    "bracket": {
        f"BRKT-{std}": {
            "description": f"{std} stepper motor L-bracket (FDM/PLA)",
            "spec": {
                "part": "motor_mount_bracket",
                "requirements": {"load_case": "light", "safety_factor": 2.0},
                "interfaces": [
                    {"id": "motor_face", "standard": std, "hardness": "fixed"},
                    dict(_DEFAULT_WALL_FACE),
                ],
                "process": {"method": "FDM", "material": "PLA"},
            },
        }
        for std in NEMA
    },
    "fastener": {
        f"SHCS-{thread}x{int(length)}": {
            "description": f"{thread} x {int(length)}mm socket head cap screw (DIN 912)",
            "spec": {
                "part": "socket_head_cap_screw",
                "thread": {"designation": thread, "hardness": "fixed"},
                "length_mm": length,
            },
        }
        # a curated, representative subset of thread x length -- not the full
        # cross product -- mirroring what a distributor actually stocks as
        # "common" SKUs rather than every combination.
        for thread, length in [
            ("M3", 10.0), ("M4", 12.0), ("M4", 16.0), ("M5", 16.0),
            ("M5", 20.0), ("M6", 20.0), ("M8", 25.0),
        ]
    },
    "plate": {
        f"PLATE-{std}": {
            "description": f"{std} mounting plate (FDM/PLA)",
            "spec": {
                "part": "vesa_mounting_plate",
                "pattern": {"standard": std, "hardness": "fixed"},
                "process": {"method": "FDM", "material": "PLA"},
            },
        }
        for std in VESA
    },
    "hex_nut": {
        f"NUT-{thread}": {
            "description": f"{thread} hex nut (DIN 934)",
            "spec": {
                "part": "hex_nut",
                "thread": {"designation": thread, "hardness": "fixed"},
            },
        }
        for thread in DIN934
    },
    "shaft_collar": {
        f"COLLAR-{designation}": {
            "description": f"{designation.replace('BORE', '')}mm bore shaft collar",
            "spec": {
                "part": "shaft_collar",
                "bore": {"designation": designation, "hardness": "fixed"},
                # the set-screw hole is REQUIRED geometry (2026-07-14 2nd
                # checkpoint) -- the "as commonly sold" configuration uses
                # this bore class's own recommended set-screw size (COLLAR's
                # own table) at the default angle; both are real editable
                # fields afterward (registry.py), not fixed choices.
                "set_screw": {"designation": COLLAR[designation]["set_screw"],
                             "angle_deg": 0.0, "hardness": "required"},
            },
        }
        for designation in COLLAR
    },
    "bearing_housing": {
        f"BRG-{designation}": {
            "description": f"{designation} bearing 2-bolt flange housing (CNC/aluminium)",
            "spec": {
                "part": "bearing_housing",
                "bearing": {"designation": designation, "hardness": "fixed"},
                "mount": {"fastener": "M6", "hardness": "required"},
                "process": {"method": "CNC", "material": "aluminium"},
                # "moderate" is the "as commonly sold" default load case --
                # the wall genuinely OPTIMIZES or falls back to the floor
                # depending on this value (bearing_housing_family.py); a real
                # editable field afterward (registry.py), not a fixed choice.
                "requirements": {"load_case": "moderate", "safety_factor": 2.0},
            },
        }
        for designation in BEARING
    },
}

FAMILIES = tuple(CATALOG)


# ===========================================================================
# 2. THE ADAPTER SURFACE.
# ===========================================================================
def list_skus(family=None) -> list:
    """All SKU codes, optionally filtered to one family. Sorted -- deterministic."""
    if family is not None:
        if family not in CATALOG:
            raise ValueError(f"unknown family {family!r}; known: {sorted(FAMILIES)}")
        return sorted(CATALOG[family])
    return sorted(sku for fam in CATALOG.values() for sku in fam)


def _find(sku):
    for family, skus in CATALOG.items():
        if sku in skus:
            return family, skus[sku]
    raise ValueError(f"unknown SKU {sku!r}; known: {list_skus()}")


def sku_info(sku) -> dict:
    """sku -> {"family": ..., "description": ..., "spec": ...} (spec is a
    fresh deep copy -- callers may freely edit it without corrupting the
    catalog's own base spec)."""
    family, entry = _find(sku)
    return {"family": family, "sku": sku, "description": entry["description"],
            "spec": copy.deepcopy(entry["spec"])}


def sku_to_spec(sku) -> dict:
    """sku -> a fresh base spec dict (the "base reasons" the user then edits).
    A deep copy every call, so editing the result never mutates the catalog."""
    return sku_info(sku)["spec"]


def search_parts(query: str, limit: int = 5) -> list:
    """A plain-English need -> ranked candidate SKUs. Deterministic keyword
    scoring (not an LLM call) -- this is a CLASSIFICATION over a small, closed
    catalog vocabulary, the same "code classifies" discipline ai_spec.py uses
    for hardness/canonical ids: given a small enough universe, a rule is more
    reliable AND more auditable than a model guess. Scores each SKU's family
    name, description words, and the SKU code itself against the query's
    words; ties broken by SKU code for determinism."""
    words = [w for w in query.lower().replace(",", " ").replace("-", " ").split() if w]
    if not words:
        return []
    synonyms = {
        "bracket": ["mount", "motor", "stepper", "nema"],
        "fastener": ["bolt", "screw", "fastener", "cap"],
        "plate": ["plate", "panel", "monitor", "vesa", "mount"],
        "hex_nut": ["nut", "hex", "fastener"],
        "shaft_collar": ["collar", "shaft", "clamp", "bore", "locking"],
        "bearing_housing": ["bearing", "housing", "flange", "pillow", "block", "mount"],
    }
    scored = []
    for family, skus in CATALOG.items():
        for sku, entry in skus.items():
            haystack_words = set(
                f"{family} {sku} {entry['description']}".lower()
                .replace("-", " ").replace("/", " ").replace("(", " ").replace(")", " ")
                .split())
            score = 0
            for w in words:
                if w in haystack_words:
                    score += 2
                # a short prefix/stem match (e.g. "bolt" ~ "bolts"), only for
                # words long enough that a match isn't coincidental -- this is
                # what keeps a stray short word (e.g. "at") from spuriously
                # matching inside an unrelated haystack word (e.g. "plate").
                elif len(w) >= 4 and any(
                        hw.startswith(w) or w.startswith(hw) for hw in haystack_words):
                    score += 1
            score += sum(2 for w in words if w in synonyms.get(family, []))
            if score > 0:
                scored.append((score, sku, family, entry["description"]))
    scored.sort(key=lambda r: (-r[0], r[1]))
    return [{"sku": sku, "family": family, "description": desc, "score": score}
            for score, sku, family, desc in scored[:limit]]


# ===========================================================================
# Self-tests -- run directly:  py -3.12 catalog.py
# ===========================================================================
if __name__ == "__main__":
    import json

    # --- every family present, every SKU count matches its source table -----
    assert set(FAMILIES) == {"bracket", "fastener", "plate", "hex_nut",
                             "shaft_collar", "bearing_housing"}
    assert len(CATALOG["bracket"]) == len(NEMA) == 3
    assert len(CATALOG["fastener"]) == 7
    assert len(CATALOG["plate"]) == len(VESA) == 4
    assert len(CATALOG["hex_nut"]) == len(DIN934) == 5
    assert len(CATALOG["shaft_collar"]) == len(COLLAR) == 5
    assert len(CATALOG["bearing_housing"]) == len(BEARING) == 8
    total = len(list_skus())
    assert total == 3 + 7 + 4 + 5 + 5 + 8 == 32
    print(f"catalog holds {total} SKUs across {len(FAMILIES)} families.")

    # --- list_skus filters correctly, deterministically ----------------------
    assert list_skus("plate") == sorted(CATALOG["plate"])
    try:
        list_skus("nonsense")
        raise AssertionError("expected ValueError for an unknown family")
    except ValueError:
        pass

    # --- sku_to_spec produces the exact shape each family's resolve_fn wants -
    from rules import resolve as resolve_bracket
    from fastener_family import resolve_fastener
    from plate_family import resolve_plate
    from hex_nut_family import resolve_nut
    from shaft_collar_family import resolve_collar
    from bearing_housing_family import resolve_bearing_housing

    b_spec = sku_to_spec("BRKT-NEMA17")
    assert resolve_bracket(b_spec).ok()
    f_spec = sku_to_spec("SHCS-M4x16")
    assert resolve_fastener(f_spec).ok()
    assert f_spec["length_mm"] == 16.0 and f_spec["thread"]["designation"] == "M4"
    p_spec = sku_to_spec("PLATE-VESA100")
    assert resolve_plate(p_spec).ok()
    n_spec = sku_to_spec("NUT-M4")
    assert resolve_nut(n_spec).ok()
    c_spec = sku_to_spec("COLLAR-BORE8")
    assert resolve_collar(c_spec).ok()
    g_spec = sku_to_spec("BRG-6001")
    assert resolve_bearing_housing(g_spec).ok()

    # --- sku_to_spec returns a FRESH copy every time -- editing it can't leak
    s1 = sku_to_spec("SHCS-M4x16")
    s1["length_mm"] = 999.0
    s2 = sku_to_spec("SHCS-M4x16")
    assert s2["length_mm"] == 16.0, "catalog base spec was mutated by a caller edit"

    # --- unknown SKU is refused, never silently returns something else -------
    try:
        sku_to_spec("NOPE-999")
        raise AssertionError("expected ValueError for an unknown SKU")
    except ValueError:
        pass

    # --- search_parts: plain-English need -> ranked, relevant candidates -----
    r1 = search_parts("I need to mount a nema 17 stepper motor")
    assert r1 and r1[0]["family"] == "bracket" and "NEMA17" in r1[0]["sku"]

    r2 = search_parts("m5 bolt")
    assert r2 and r2[0]["family"] == "fastener" and "M5" in r2[0]["sku"]

    r3 = search_parts("plate to mount my monitor vesa 100")
    assert r3 and r3[0]["family"] == "plate" and "VESA100" in r3[0]["sku"]

    r4 = search_parts("")
    assert r4 == []                                         # no words -> no guess

    r5 = search_parts("gibberish query matching nothing at all zzz")
    assert r5 == []                                          # honest empty, not a random pick

    r6 = search_parts("m6 hex nut")
    assert r6 and r6[0]["family"] == "hex_nut" and "M6" in r6[0]["sku"]

    r7 = search_parts("shaft collar for a 10mm shaft")
    assert r7 and r7[0]["family"] == "shaft_collar" and "BORE10" in r7[0]["sku"]

    r8 = search_parts("flange bearing housing for a 6001 bearing")
    assert r8 and r8[0]["family"] == "bearing_housing" and "6001" in r8[0]["sku"]

    # --- deterministic: same query -> same ranked result every time ----------
    assert search_parts("bolt") == search_parts("bolt")

    print("catalog.py self-tests passed (32 SKUs across 6 families; sku_to_spec "
          "resolves cleanly in every family; search_parts ranks by real keyword "
          "relevance, never guesses on an empty or no-match query).")
    print(json.dumps(search_parts("motor mount"), indent=2))
