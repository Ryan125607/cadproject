"""
provenance.py  --  THE KEYSTONE.

This module is the runnable form of the locked schema in the bible's section 3.6.
It defines the ONE shape that every output value carries: a `driven_by` record
tracing that value back to its reason.

It deliberately knows NOTHING about geometry, rules tables, NEMA standards, or AI.
It is just the data structure + light validation. That isolation is the point:
Days 2-5 will *fill this in*, never *redefine it*. Lock the keystone, then build
on it.

The bible warns: keep this minimal-but-extensible; do NOT grow a big provenance
ontology. So this file stays small on purpose.
"""

from dataclasses import dataclass
from typing import Optional

# The closed sets of allowed values, straight from section 3.6.
# A role describes HOW a value was produced. A source_type describes WHERE its
# reason comes from. These are the only legal values; anything else is a bug.
ROLES = {"derived", "optimized", "fixed"}
SOURCE_TYPES = {"process", "interface", "objective", "requirement"}


@dataclass(frozen=True)
class DrivenBy:
    """The reason behind a single value. This is the locked §3.6 object."""
    role: str               # derived | optimized | fixed
    source_type: str        # process | interface | objective | requirement
    source_id: str          # e.g. "NEMA17", "minimize_mass", "FDM_PLA"
    explanation: str        # human-readable "because..."
    bound_by: Optional[str] = None   # the binding limit; None for simple lookups

    def __post_init__(self):
        # Light validation only -- catch the mistakes that would silently
        # corrupt the trace, nothing more.
        if self.role not in ROLES:
            raise ValueError(f"role must be one of {ROLES}, got {self.role!r}")
        if self.source_type not in SOURCE_TYPES:
            raise ValueError(
                f"source_type must be one of {SOURCE_TYPES}, got {self.source_type!r}"
            )
        if not self.source_id:
            raise ValueError("source_id cannot be empty")
        if not self.explanation:
            raise ValueError("explanation cannot be empty")
        # The one rule that encodes the spine's logic: an OPTIMIZED value was
        # pushed by an objective until something stopped it -- so it MUST name
        # the limit that stopped it. A value with no binding limit isn't an
        # optimization, it's a lookup.
        if self.role == "optimized" and not self.bound_by:
            raise ValueError("an 'optimized' value must name what bounded it (bound_by)")

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "bound_by": self.bound_by,
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class DrivenValue:
    """A number that knows why it exists: value + unit + its driven_by reason."""
    value: float
    unit: str
    driven_by: DrivenBy

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "unit": self.unit,
            "driven_by": self.driven_by.to_dict(),
        }


# --- Convenience constructors: keep call sites honest about which behavior -----
# they are. These don't add new concepts -- they just make the three spine
# behaviors (§3.8) easy to express correctly.

def derived(value, unit, source_type, source_id, explanation):
    """A simple lookup. role=derived, no binding limit. e.g. NEMA17 -> 31mm."""
    return DrivenValue(value, unit,
                       DrivenBy("derived", source_type, source_id, explanation, None))


def optimized(value, unit, source_id, bound_by, explanation):
    """A value an objective pushed until a limit stopped it. e.g. thinned wall."""
    return DrivenValue(value, unit,
                       DrivenBy("optimized", "objective", source_id, explanation, bound_by))


def fixed(value, unit, source_type, source_id, explanation):
    """A value dictated by external reality and not free to move."""
    return DrivenValue(value, unit,
                       DrivenBy("fixed", source_type, source_id, explanation, None))


# --- Self-tests: the three spine behaviors, plus that bad input is rejected ----
# Run this file directly (py -3.12 provenance.py) to check the keystone holds.

if __name__ == "__main__":
    # 1. DERIVE -- bolt circle looked up from a standard (§3.8 behavior 1)
    bolt_circle = derived(31.0, "mm", "interface", "NEMA17",
                          "bolt circle dictated by NEMA17 motor face")
    assert bolt_circle.driven_by.role == "derived"
    assert bolt_circle.driven_by.bound_by is None

    # 2. OPTIMIZE-WITHIN-REASON -- wall thinned until stress stopped it (behavior 3)
    wall = optimized(2.1, "mm", "minimize_mass", "stress <= yield/SF",
                     "thinnest wall keeping stress under yield at SF 2")
    assert wall.driven_by.role == "optimized"
    assert wall.driven_by.bound_by == "stress <= yield/SF"

    # 3. FIXED -- a value external reality won't let move
    footprint = fixed(42.3, "mm", "interface", "NEMA17",
                      "NEMA17 footprint is a physical fact of the motor")
    assert footprint.driven_by.role == "fixed"

    # Same shape in all three cases -- this is the spine. Print one to eyeball it.
    import json
    print("wall_thickness_mm =")
    print(json.dumps(wall.to_dict(), indent=2))

    # Validation must REJECT a malformed reason -- an optimization with no limit.
    rejected = False
    try:
        optimized(2.1, "mm", "minimize_mass", "", "thinned but forgot the limit")
    except ValueError:
        rejected = True
    assert rejected, "validation should have rejected an unbounded 'optimized' value"

    # And a nonsense role.
    rejected = False
    try:
        DrivenBy("guessed", "interface", "NEMA17", "made it up")
    except ValueError:
        rejected = True
    assert rejected, "validation should have rejected an unknown role"

    print("\nAll keystone self-tests passed. The provenance shape holds for all three behaviors.")
