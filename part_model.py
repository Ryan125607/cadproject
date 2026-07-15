"""
part_model.py  --  THE PART-FAMILY DATA MODEL  (Layer 2, PURE, core).

Promoted out of the out-of-core print_orientation.py per
DESIGN_BRIEF_catalog_ingestion.md step 1: this is the generic, family-agnostic
"a part family as declarative data" abstraction the catalog registry needs.
print_orientation.py keeps its own bracket-specific ORIENTATIONS/BRACKET_TOPOLOGY
instances and the DFM-facts computation that consumes them; this module owns
only the reusable SHAPES: an Orientation (a named build up-vector) and a
PartTopology (a part family's holes + slabs as data).

OWNERSHIP: this is the sole home of `Orientation`, `PartTopology`, and
`resolve_orientation`. print_orientation.py imports them rather than defining
its own copies (see CODEBASE_MAP.md).

PURITY: stdlib only. No kernel, no AI, no capability numbers, no pass/fail --
same discipline as claims.py/validate.py's independence rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

_TOL = 1e-6          # geometric coincidence tolerance (mm / unit-vector dot)


# ===========================================================================
# 1. Orientation  --  a named part-frame up vector (build +Z).
# ===========================================================================
@dataclass(frozen=True)
class Orientation:
    name: str
    up: tuple          # unit vector in the PART frame
    bed: str           # human description of what rests on the bed


def _unit(v):
    n = sqrt(sum(c * c for c in v))
    if n < _TOL:
        raise ValueError(f"orientation up-vector must be non-zero, got {v!r}")
    return tuple(c / n for c in v)


def resolve_orientation(orientation, known: dict) -> Orientation:
    """A name, an Orientation, or a 3-vector -> an Orientation, against a
    caller-supplied `known` name table (each part family names its own
    canonical orientations against its own frame). Raises ValueError LOUDLY
    on anything else -- callers that must stay total catch it and fall back to
    an honest orientation-unknown conservative path."""
    if isinstance(orientation, Orientation):
        return Orientation(orientation.name, _unit(orientation.up), orientation.bed)
    if isinstance(orientation, str):
        if orientation not in known:
            raise ValueError(
                f"unknown orientation {orientation!r}; known: {sorted(known)} "
                "(or pass a part-frame up 3-vector)")
        return known[orientation]
    if isinstance(orientation, (tuple, list)) and len(orientation) == 3:
        try:
            up = _unit(tuple(float(c) for c in orientation))
        except (TypeError, ValueError) as e:
            raise ValueError(f"bad orientation vector {orientation!r}: {e}")
        return Orientation(f"custom_up={tuple(round(c, 4) for c in up)}", up,
                           "custom up-vector")
    raise ValueError(f"orientation must be a name, Orientation, or 3-vector; "
                     f"got {type(orientation).__name__}")


# ===========================================================================
# 2. PartTopology  --  a part family's print-relevant features, as DATA.
# ===========================================================================
@dataclass(frozen=True)
class PartTopology:
    name: str
    holes: dict        # resolved-value key -> bore axis unit vector (part frame)
    slabs: object      # callable(values) -> {slab_name: ((xlo,xhi),(ylo,yhi),(zlo,zhi))}
                       # axis-aligned, extents COMPOSED from resolved values


# ===========================================================================
# Self-tests -- run directly:  py -3.12 part_model.py
# ===========================================================================
if __name__ == "__main__":
    # Orientation + resolve_orientation, against a small local name table (the
    # way each family will supply its own).
    up_z = Orientation("up_z", (0.0, 0.0, 1.0), "flat side down")
    KNOWN = {"up_z": up_z}

    assert resolve_orientation("up_z", KNOWN) is up_z or \
        resolve_orientation("up_z", KNOWN) == up_z
    assert resolve_orientation((0, 0, 2), KNOWN).up == (0.0, 0.0, 1.0)   # normalised
    assert resolve_orientation(up_z, KNOWN).up == (0.0, 0.0, 1.0)        # passthrough

    for garbage in ("nope", 42, (0, 0, 0), (1, 2), None):
        try:
            resolve_orientation(garbage, KNOWN)
            raise AssertionError(f"accepted garbage orientation {garbage!r}")
        except ValueError:
            pass

    # PartTopology is plain data -- holes + a slabs callable.
    def _slabs(values):
        return {"body": ((-5, 5), (-5, 5), (0, values["h"]))}

    topo = PartTopology(name="test_part", holes={}, slabs=_slabs)
    assert topo.slabs({"h": 10})["body"] == ((-5, 5), (-5, 5), (0, 10))

    print("part_model.py self-tests passed (Orientation + PartTopology hold "
          "as generic, family-agnostic data shapes).")
