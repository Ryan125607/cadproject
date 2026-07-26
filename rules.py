"""
rules.py  --  Day 2 (+ robustness pass).  THE RULES LAYER  (bible section 3.3).

The user's encoded engineering judgment as plain Python dicts. No AI, no
geometry, no kernel. A *reason* goes in (a standard, a process, a load case);
*numbers* come out, each wrapped in a DrivenValue so it never forgets WHY it
exists.

This is the first place a literal number is *allowed* to live -- and only
because here the number is the CONSEQUENCE of a named reason, as the PRIME
INVARIANT demands. `bolt_circle = 31` is forbidden as an INPUT; here 31 is the
OUTPUT of the reason "interface: NEMA17".

Two robustness rules this layer now enforces:
  1. NO REASON -> NO NUMBER. If nothing was asked, emit nothing.
  2. A reason GIVEN BUT UNKNOWN is never silently swallowed -- it is reported
     as `unresolved`, so a typo ("NEMA99") or an un-encoded standard can't slip
     through and produce a part with a missing face.
"""

from math import sqrt
from dataclasses import dataclass
from provenance import derived, fixed, optimized, DrivenValue

# ===========================================================================
# 1. THE LOOKUP TABLES  (section 3.3)  --  pure data; the engineer's judgment.
# ===========================================================================
# Values tagged  # VERIFY  are proposed from memory and must be confirmed by
# the engineer before they're trusted. The thesis is that the recompute is
# *actually correct*, so these numbers are yours to lock, not mine to assert.

# SOURCE (recorded 2026-07-14, per the strategic-checkpoint dimension-table
# provenance decision): governing standard is ANSI/NEMA MG 1 (frame
# dimensions), current edition MG 1-2016 (Revised 2018), ANSI-approved
# 2021-06-15. EDITION not confirmed against the primary NEMA document (it is
# purchased from nema.org, not open-access); NEMA17/23 values are the
# project's original # VERIFY figures, NEMA34 added 2026-07-14 from public
# motor-manufacturer drawings (see its own inline note). Buying the primary
# MG 1 document is a business decision, not made here.
NEMA = {
    "NEMA17": {                       # matches bible section 3.3 exactly
        "hole_spacing_mm": 31.0,      # center-to-center of adjacent holes (SQUARE side), NOT a bolt-circle dia
        "bolt_count": 4,
        "bolt_size": "M3",
        "pilot_dia_mm": 22.0,
        "footprint_mm": 42.3,
    },
    "NEMA23": {                       # VERIFY every value below
        "hole_spacing_mm": 47.14,     # center-to-center of adjacent holes (SQUARE side)
        "bolt_count": 4,
        "bolt_size": "M5",
        "pilot_dia_mm": 38.1,
        "footprint_mm": 56.4,
    },
    "NEMA34": {                       # VERIFY -- added 2026-07-14, on request
        "hole_spacing_mm": 69.6,      # 2.74in, confirmed against motor mfr drawings
        "bolt_count": 4,
        "bolt_size": "M5",            # 5.50mm clearance hole matches ISO273 M5 normal
        "pilot_dia_mm": 73.03,        # 2.875in -- a common vendor pilot; NEMA34 pilot
                                       # varies by manufacturer more than 17/23 (# VERIFY)
        "footprint_mm": 86.36,        # 3.4in x 3.4in faceplate
    },
}

PROCESS_MATERIAL = {
    ("FDM", "PLA"): {                 # matches bible section 3.3
        "min_wall_mm": 3.0,
        "draft_required": False,
        "min_fillet_mm": 1.0,
        # Allowable-stress input for the Day-8 cantilever optimizer. This is an
        # EFFECTIVE yield for the part as made, not a datasheet bulk number:
        # FDM is anisotropic and inter-layer adhesion is the weak direction, so
        # this is intentionally conservative. # VERIFY -- yours to lock.
        "yield_mpa": 50.0,            # VERIFY (bulk PLA tensile yield ~50-60; FDM knocks this down)
        # Young's modulus (elastic) -- the STIFFNESS input for the deflection
        # model (beam_deflection.py, 2026-07-26), as distinct from yield_mpa
        # (the STRENGTH input for the cantilever stress model above). Same
        # conservative logic as yield: an EFFECTIVE modulus for the part as
        # made, not a datasheet bulk number -- FDM is anisotropic and
        # inter-layer stiffness is lower than bulk. # VERIFY -- yours to lock.
        "modulus_mpa": 3000.0,        # VERIFY (bulk PLA ~3.0-3.5 GPa; FDM lower)
        # Poisson's ratio -- a NEW material datum the analytic beam model never
        # needed (bending deflection is nearly nu-independent) but 3D linear
        # elasticity (fea_deflection.py, 2026-07-26) requires to assemble the
        # Lame parameters from BOTH E and nu. # VERIFY -- yours to lock.
        "poisson_ratio": 0.35,        # VERIFY (bulk PLA ~0.30-0.40; FDM isotropic-in-plane assumption)
    },
    ("CNC", "aluminium"): {           # VERIFY
        "min_wall_mm": 1.0,
        "draft_required": False,
        "min_fillet_mm": 0.5,
        "yield_mpa": 270.0,           # VERIFY (6061-T6 ~270 MPa; wrought, near-isotropic)
        "modulus_mpa": 69000.0,       # VERIFY (6061-T6 ~68-69 GPa; near-isotropic)
        "poisson_ratio": 0.33,        # VERIFY (6061-T6 ~0.33, wrought aluminium typical)
    },
    ("CNC", "steel"): {                # VERIFY -- added 2026-07-14, on request
        # "any steel" was left to this layer's judgment (not the AI's -- the
        # prime invariant forbids the AI ever picking a material); 1018
        # cold-rolled mild steel: common, cheap, easily CNC-machined, a
        # reasonable default general-purpose bracket steel. Min wall/fillet
        # carried over from CNC/aluminium (same tooling-access constraint,
        # not material-specific at this first-order level) -- VERIFY.
        "min_wall_mm": 1.0,
        "draft_required": False,
        "min_fillet_mm": 0.5,
        "yield_mpa": 370.0,           # VERIFY (1018 cold-rolled, ~54,000psi/370MPa)
        "modulus_mpa": 200000.0,      # VERIFY (1018 mild steel ~200-205 GPa)
        "poisson_ratio": 0.30,        # VERIFY (mild/carbon steel textbook ~0.29-0.30)
    },
}

# load_case -> a representative DESIGN LOAD (force, in newtons) the mount must
# survive at the motor: the worst-case it is sized for, bucketed into three
# qualitative levels. This force is the REASON load_case stands in for; the
# Day-8 optimizer turns it (with the motor's lever arm and the material yield)
# into a stress-bound wall thickness. The numbers are the engineer's judgment to
# lock (# VERIFY). NOTE: this is a lookup today; a future version can DERIVE the
# force from motor mass x a dynamic/shock factor (bible section 10) -- same
# recompute story, role stays the same. (`ribs` is a categorical consequence
# that lives outside the float keystone, section 7 -- carried but not yet built.)
LOAD = {
    "light":    {"design_load_N": 40.0,  "ribs": "none"},      # VERIFY
    "moderate": {"design_load_N": 100.0, "ribs": "none"},      # VERIFY
    "heavy":    {"design_load_N": 200.0, "ribs": "required"},  # VERIFY
}

# ISO 273 clearance holes (verified against the standard's fine/medium/coarse
# series). The hole is a CONSEQUENCE of (fastener size + fit class) -- never a
# typed number. A bolt passes freely through the bracket and threads into the
# motor's tapped face, so the bracket holes must CLEAR the bolt.
#   close  = fine series   (precision alignment)
#   normal = medium series (the sensible default; ISO 273's general-purpose fit)
#   loose  = coarse series (easy assembly, more slop)
ISO273_CLEARANCE = {                  # all values in mm, per ISO 273
    "M3": {"close": 3.2, "normal": 3.4, "loose": 3.6},
    "M4": {"close": 4.3, "normal": 4.5, "loose": 4.8},
    "M5": {"close": 5.3, "normal": 5.5, "loose": 5.8},
    "M6": {"close": 6.4, "normal": 6.6, "loose": 7.0},   # added 2026-07-14, on request
}
DEFAULT_FIT = "normal"                # ISO 273 "when in doubt, medium fit"

# Edge-distance rule of thumb (the user's ME judgment): a fastener hole sits at
# least 2x its nominal diameter from the plate edge, so the hole can't blow out
# the edge. Emitted as a reason, never as a bare geometric number.
EDGE_MARGIN_FACTOR = 2.0

# Default safety factor when the spec doesn't state one. The AI leaves
# safety_factor null unless the user says it; the design floor is SF 2.0 (the
# value the bible's section 3.6 optimize example uses).
DEFAULT_SF = 2.0


# ===========================================================================
# 1b. THE CANTILEVER STRESS MODEL  (bible sections 2, 3.5)  --  the user's ME
#     judgment, the engine behind the OPTIMIZE-within-reason behavior (3.8 #3).
# ===========================================================================
# HONEST LABEL (bible section 3.5 / section 7): this is a FIRST-ORDER ANALYTICAL
# ESTIMATE, not FEA. The motor hangs off the horizontal shelf; its weight makes
# an overturning moment about the joint where the shelf meets the wall plate. We
# model the shelf as a cantilever beam built in at that joint, with the motor
# load as a point load at the motor centre:
#
#       root (joint)                         motor centre
#       |======================================*  <- load W
#       |<--------------- L ------------------>|
#
# Rectangular section, width b (the plate width, X) x thickness t (the plate
# thickness, Z), bending about X:
#       I = b*t^3 / 12 ,  c = t/2 ,  M = W*L
#       sigma = M*c / I = 6*M / (b*t^2) = 6*W*L / (b*t^2)
# Solving sigma <= allowable for the thinnest t:
#       t >= sqrt( 6*W*L / (b * allowable) )
#
# Assumptions stated out loud (an engineer WILL ask): point load at the motor
# centre; root fixed at the joint; full plate width carries the bending; stress
# concentration at the fillet and the wall plate's own bending are NOT modelled.
# These make it a conservative-ish first-order screen, suitable for the demo and
# labelled as such -- never claimed as FEA precision.

def allowable_stress_mpa(yield_mpa, sf):
    """yield / safety factor -- the stress the part is allowed to see."""
    return yield_mpa / sf


def cantilever_stress_mpa(t_mm, load_N, lever_mm, width_mm):
    """Bending stress sigma = 6*W*L / (b*t^2) at plate thickness t (all mm/N)."""
    if t_mm <= 0 or width_mm <= 0:
        return float("inf")
    L = lever_mm / 1000.0           # m
    b = width_mm / 1000.0           # m
    t = t_mm / 1000.0               # m
    return (6.0 * load_N * L / (b * t * t)) / 1e6     # Pa -> MPa


def min_thickness_for_stress_mm(load_N, lever_mm, width_mm, allowable_mpa):
    """The thinnest plate thickness that keeps sigma <= allowable (mm)."""
    if width_mm <= 0 or allowable_mpa <= 0:
        return float("inf")
    L = lever_mm / 1000.0
    b = width_mm / 1000.0
    sa = allowable_mpa * 1e6        # Pa
    return sqrt(6.0 * load_N * L / (b * sa)) * 1000.0  # m -> mm


def cantilever_geometry(values, motor_id="motor_face"):
    """The cantilever's lever arm and width, composed from the SAME motor-face
    reasons the builder uses for the shelf -- recomputed here only to SIZE the
    arm for the stress estimate, never to author geometry (the builder owns
    that). Mirrors day3_bracket's locked composition:
        shelf_d = max(footprint, hole_spacing + 2*edge_margin)
        lever L = shelf_d / 2   (joint at y=0 to the motor centre at y=shelf_d/2)
        width b = plate_w = shelf_d
    Returns (lever_mm, width_mm), or None if the spec has no motor face to load
    (then there is no overturning cantilever to size against)."""
    need = (f"{motor_id}.footprint_mm", f"{motor_id}.hole_spacing_mm",
            f"{motor_id}.edge_margin_mm")
    if any(k not in values for k in need):
        return None
    fp = values[f"{motor_id}.footprint_mm"].value
    hs = values[f"{motor_id}.hole_spacing_mm"].value
    margin = values[f"{motor_id}.edge_margin_mm"].value
    shelf_d = max(fp, hs + 2 * margin)
    return shelf_d / 2.0, shelf_d


def stress_context(spec, values):
    """Assemble every first-order-stress input from the REASONS (no geometry
    from the builder). Shared by resolve() (to SET the wall) and validate.py (to
    independently CHECK the built wall) -- both legitimately share rules.py, the
    source of truth for the *why* (bible section 9 validator note). Returns None
    when the stress model can't be sized (no motor face, or process/material/load
    not all present/encoded); callers then fall back to the manufacturing floor.

    Keys: load_N, lever_mm, width_mm, yield_mpa, sf, allowable_mpa, load_case."""
    proc = spec.get("process", {})
    method, material = proc.get("method"), proc.get("material")
    pm = PROCESS_MATERIAL.get((method, material))
    load_case = spec.get("requirements", {}).get("load_case")
    lr = LOAD.get(load_case)
    geom = cantilever_geometry(values)
    if pm is None or lr is None or geom is None or "yield_mpa" not in pm:
        return None
    sf = spec.get("requirements", {}).get("safety_factor")
    if sf is None or sf <= 0:
        sf = DEFAULT_SF
    lever_mm, width_mm = geom
    return {
        "load_case": load_case,
        "load_N": lr["design_load_N"],
        "lever_mm": lever_mm,
        "width_mm": width_mm,
        "yield_mpa": pm["yield_mpa"],
        "sf": sf,
        "allowable_mpa": allowable_stress_mpa(pm["yield_mpa"], sf),
    }


# ===========================================================================
# 2. THE RESULT  --  numbers it could justify + reasons it didn't recognize.
# ===========================================================================
@dataclass(frozen=True)
class ResolveResult:
    """What resolve() produced.

    `values`     -- {name: DrivenValue}, every number traced to its reason.
    `unresolved` -- tuple of (kind, ref) the spec NAMED but this layer doesn't
                    know. This is the line between 'no reason' (silence, fine)
                    and 'a reason I can't honour' (a typo / un-encoded standard,
                    which must be surfaced, never swallowed).
    """
    values: dict
    unresolved: tuple = ()

    def ok(self) -> bool:
        """True when every reason the spec named was understood."""
        return not self.unresolved


def _check_spec_shape(spec):
    """Cheap structural guards so a malformed spec (e.g. from Day 5's AI) fails
    with a clear message instead of a cryptic KeyError deep in the loop."""
    if not isinstance(spec, dict):
        raise TypeError(f"spec must be a dict, got {type(spec).__name__}")
    ifaces = spec.get("interfaces")
    if ifaces is not None and not isinstance(ifaces, list):
        raise TypeError("spec['interfaces'] must be a list of interface dicts")
    proc = spec.get("process")
    if proc is not None and not isinstance(proc, dict):
        raise TypeError("spec['process'] must be a dict")
    reqs = spec.get("requirements")
    if reqs is not None and not isinstance(reqs, dict):
        raise TypeError("spec['requirements'] must be a dict")


# ===========================================================================
# 3. resolve()  --  walk a spec's reasons, emit the numbers they force.
# ===========================================================================
def _nominal(bolt):
    """'M4' -> 4.0. The nominal fastener diameter, for the edge-margin rule."""
    try:
        return float(str(bolt).lstrip("Mm"))
    except ValueError:
        return None


def _emit_fastener(values, unresolved, p, bolt, fit, source_id, source_desc):
    """Emit the two numbers any fastener interface forces: its ISO 273 clearance
    hole and its edge margin. Shared by the motor face and the wall face so the
    SAME reasoning produces both -- no special-casing one interface over another.
    `source_desc` is the human phrase naming where the bolt size came from."""
    table = ISO273_CLEARANCE.get(bolt)
    if table is None:
        unresolved.append(("clearance_fastener", bolt))   # size not in ISO table
    else:
        dia = table.get(fit)
        if dia is None:
            unresolved.append(("fit_class", fit))
        else:
            values[f"{p}.clearance_dia_mm"] = derived(
                dia, "mm", "interface", f"ISO273_{bolt}_{fit}",
                f"{bolt} clearance hole, {fit} fit, per ISO 273 ({source_desc})")
    nom = _nominal(bolt)
    if nom is not None:
        values[f"{p}.edge_margin_mm"] = derived(
            round(EDGE_MARGIN_FACTOR * nom, 2), "mm", "requirement",
            f"edge_margin_{bolt}",
            f"{EDGE_MARGIN_FACTOR:g}x {bolt} nominal so the hole clears the plate edge")


def resolve(spec):
    """Turn a spec (the 'why', section 3.1) into a ResolveResult.

    Only NUMERIC values become DrivenValues -- the keystone holds float + unit.
    Categorical consequences (bolt_size 'M3', draft_required, ribs) are left out
    rather than touching the locked keystone. (Open question, not patched.)
    """
    _check_spec_shape(spec)
    values = {}
    unresolved = []

    # Fit class is a single soft choice (close|normal|loose) defaulting to the
    # ISO 273 general-purpose 'normal'. A bad value is surfaced, not guessed.
    fit = spec.get("fit_class", DEFAULT_FIT)
    if fit not in ("close", "normal", "loose"):
        unresolved.append(("fit_class", fit))
        fit = DEFAULT_FIT  # fall back so the rest still resolves for inspection

    # --- interfaces: standards force dimensions; fasteners force holes -------
    for iface in spec.get("interfaces", []):
        if "id" not in iface:
            raise ValueError(f"interface is missing required 'id': {iface!r}")
        p = iface["id"]

        std = iface.get("standard")
        if std is not None:
            t = NEMA.get(std)
            if t is None:
                unresolved.append(("interface_standard", std))  # GIVEN but unknown
                continue
            values[f"{p}.hole_spacing_mm"] = derived(
                t["hole_spacing_mm"], "mm", "interface", std,
                f"hole spacing (square side) dictated by {std} motor face")
            values[f"{p}.pilot_dia_mm"] = derived(
                t["pilot_dia_mm"], "mm", "interface", std,
                f"pilot diameter dictated by {std}")
            values[f"{p}.footprint_mm"] = derived(
                t["footprint_mm"], "mm", "interface", std,
                f"footprint dictated by {std}")
            # the standard also names the bolt size -> its clearance + margin
            _emit_fastener(values, unresolved, p, t["bolt_size"], fit,
                           std, f"bolt size from {std}")
            continue

        # not a standard -> a directly-fastened interface (e.g. the wall face)
        bolt = iface.get("fastener")
        if bolt is None:
            continue  # no standard, no fastener -> nothing this layer can force
        _emit_fastener(values, unresolved, p, bolt, fit,
                       p, f"fastener stated on {p}")
        # a multi-bolt face needs a spacing to place the holes. It is a stated
        # REQUIRED mating fact (where the wall's existing holes are), role=fixed
        # because external reality fixes it. Absent -> REFUSE, never invent it.
        count = iface.get("count", 1)
        if count and count >= 2:
            spacing = iface.get("spacing_mm")
            if spacing is None:
                unresolved.append(("interface_spacing", p))  # told count, not where
            else:
                values[f"{p}.bolt_spacing_mm"] = fixed(
                    float(spacing), "mm", "interface", p,
                    f"{p} bolt spacing is a fixed mating fact (the wall's existing holes)")

    # --- process + material: minimum manufacturable dimensions ---------------
    proc = spec.get("process", {})
    method, material = proc.get("method"), proc.get("material")
    if method is not None and material is not None:
        pm = PROCESS_MATERIAL.get((method, material))
        if pm is None:
            unresolved.append(("process_material", f"{method}+{material}"))
        else:
            pm_id = f"{method}_{material}"
            values["min_wall_mm"] = derived(
                pm["min_wall_mm"], "mm", "process", pm_id,
                f"minimum wall for {material} on {method}")
            values["min_fillet_mm"] = derived(
                pm["min_fillet_mm"], "mm", "process", pm_id,
                f"minimum fillet for {material} on {method}")

            # --- load -> wall thickness: OPTIMIZE-within-reason (spine #3) ----
            # The objective "minimize mass" pushes the wall as THIN as possible,
            # fenced by two reasons: it may not drop below the manufacturing
            # floor (min_wall), and it may not let cantilever stress exceed the
            # allowable (yield / SF). Whichever fence binds is named in driven_by
            # -- that honesty is the whole point of the structured provenance.
            #   * floor binds  -> role "derived"   (a lookup; stress has margin)
            #   * stress binds -> role "optimized" (pushed until physics stopped it)
            # This REPLACES the old crude wall_factor; same DrivenValue shape,
            # different role -- exactly as rules.py promised since Day 2.
            load = spec.get("requirements", {}).get("load_case")
            if load is not None:
                rule = LOAD.get(load)
                if rule is None:
                    unresolved.append(("load_case", load))
                else:
                    floor = pm["min_wall_mm"]
                    ctx = stress_context(spec, values)
                    if ctx is None:
                        # No motor cantilever (or unstated SF aside) to size
                        # against -> the manufacturing floor governs, a lookup.
                        values["wall_thickness_mm"] = derived(
                            floor, "mm", "requirement", f"load_{load}",
                            f"{load} load: wall at the {method}/{material} "
                            f"manufacturing floor ({floor:.1f}mm); no motor "
                            f"cantilever in this spec to size against")
                    else:
                        t_stress = min_thickness_for_stress_mm(
                            ctx["load_N"], ctx["lever_mm"], ctx["width_mm"],
                            ctx["allowable_mpa"])
                        if t_stress > floor + 1e-9:
                            # STRESS binds: the wall is thicker than the floor
                            # purely because the physics demanded it. Optimized.
                            wall = round(t_stress, 2)
                            sigma = cantilever_stress_mpa(
                                wall, ctx["load_N"], ctx["lever_mm"], ctx["width_mm"])
                            values["wall_thickness_mm"] = optimized(
                                wall, "mm", "minimize_mass", "stress <= yield/SF",
                                f"thinnest wall keeping first-order cantilever "
                                f"stress under yield/SF: {load} load "
                                f"(~{ctx['load_N']:.0f}N at {ctx['lever_mm']:.1f}mm) "
                                f"on the {material} arm gives sigma~{sigma:.0f}MPa "
                                f"at {wall:.2f}mm (allowable {ctx['allowable_mpa']:.0f}MPa "
                                f"= {material} yield {ctx['yield_mpa']:.0f}/SF {ctx['sf']:g})")
                        else:
                            # FLOOR binds: stress has margin at the floor, so the
                            # manufacturing minimum governs -- a derived lookup.
                            sigma = cantilever_stress_mpa(
                                floor, ctx["load_N"], ctx["lever_mm"], ctx["width_mm"])
                            values["wall_thickness_mm"] = derived(
                                floor, "mm", "requirement", f"load_{load}",
                                f"{load} load: cantilever stress at the "
                                f"{method}/{material} floor ({floor:.1f}mm) is only "
                                f"sigma~{sigma:.0f}MPa <= {ctx['allowable_mpa']:.0f}MPa "
                                f"allowable, so the manufacturing floor governs "
                                f"(stress not binding)")

    # --- envelope: a STATED outer space the part must fit (Day 9) ------------
    # The one place a user states an OUTER dimension. Like a mating spacing, it
    # is a fact about reality (the space available), never a computed geometric
    # consequence -- so it is honoured but NEVER invented (no envelope key -> no
    # bound emitted). Provenance role 'fixed' (external reality won't move it on
    # its own); the claims layer (claims.py) treats it as a 'required' constraint
    # the user could relax, and uses it to detect a section-3.7 conflict before
    # the kernel runs. A non-positive or non-numeric value is surfaced, never
    # silently dropped.
    env = spec.get("envelope")
    if env is not None:
        if not isinstance(env, dict):
            unresolved.append(("envelope", env))
        else:
            for key, axis in (("max_width_mm", "width"), ("max_height_mm", "height")):
                if env.get(key) is None:
                    continue
                try:
                    mm = float(env[key])
                except (TypeError, ValueError):
                    unresolved.append(("envelope", f"{key}={env[key]!r}"))
                    continue
                if mm <= 0:
                    unresolved.append(("envelope", f"{key}={mm}"))
                    continue
                values[f"envelope.{key}"] = fixed(
                    mm, "mm", "requirement", "envelope",
                    f"stated available {axis}: the part must fit within {mm:.0f}mm")

    return ResolveResult(values, tuple(unresolved))


# ===========================================================================
# 4. Self-tests -- run directly:  py -3.12 rules.py
# ===========================================================================
if __name__ == "__main__":
    import json
    from math import isclose

    def close(a, b):
        return isclose(a, b, rel_tol=0, abs_tol=1e-9)

    # A hand-written spec in the section 3.1 shape. The wall face now states its
    # bolt spacing -- a fixed mating fact (where the wall's existing holes are).
    spec = {
        "requirements": {"load_case": "light", "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2,
             "spacing_mm": 30, "hardness": "required"},
        ],
        "process": {"method": "FDM", "material": "PLA"},
        # fit_class omitted -> defaults to ISO 273 'normal'
    }
    res = resolve(spec)
    r = res.values

    # --- motor face: standard forces spacing / pilot / footprint -------------
    assert close(r["motor_face.hole_spacing_mm"].value, 31.0)   # renamed key
    assert close(r["motor_face.pilot_dia_mm"].value, 22.0)
    assert close(r["motor_face.footprint_mm"].value, 42.3)
    # ISO 273 clearance for the motor's M3 bolts, normal fit, + edge margin
    assert close(r["motor_face.clearance_dia_mm"].value, 3.4)   # M3 normal
    assert close(r["motor_face.edge_margin_mm"].value, 6.0)     # 2x M3

    # --- wall face: fastener forces its own clearance + margin + spacing -----
    assert close(r["wall_face.clearance_dia_mm"].value, 4.5)    # M4 normal
    assert close(r["wall_face.edge_margin_mm"].value, 8.0)      # 2x M4
    assert close(r["wall_face.bolt_spacing_mm"].value, 30.0)    # stated fact
    assert r["wall_face.bolt_spacing_mm"].driven_by.role == "fixed"

    # --- process + load ------------------------------------------------------
    assert close(r["min_wall_mm"].value, 3.0)
    assert close(r["wall_thickness_mm"].value, 3.0)             # light -> at floor

    # --- every number carries a well-formed reason; roles are derived or -----
    # fixed (the wall spacing is the one fixed external fact in this spec).
    for name, dv in r.items():
        assert isinstance(dv, DrivenValue), name
        assert dv.unit == "mm", name
        assert dv.driven_by.explanation.strip(), name           # never blank
        assert dv.driven_by.role in ("derived", "fixed"), name

    hs = r["motor_face.hole_spacing_mm"].driven_by
    assert (hs.source_type, hs.source_id, hs.bound_by) == ("interface", "NEMA17", None)
    assert res.ok()                                             # nothing unresolved

    # --- OPTIMIZE-within-reason (spine #3): heavier load pushes the wall off ---
    # the floor, and the value turns 'optimized' with a real binding limit.
    # NEMA17 / PLA arm: shelf_d = max(42.3, 31+12) = 43.0 -> lever 21.5, width 43.0.
    # PLA yield 50 / SF 2 = 25 MPa allowable.
    spec["requirements"]["load_case"] = "light"
    wl = resolve(spec).values["wall_thickness_mm"]
    assert close(wl.value, 3.0)                       # light: stress ~13MPa < 25 -> FLOOR
    assert wl.driven_by.role == "derived"             #   so it stays a lookup
    assert wl.driven_by.bound_by is None

    spec["requirements"]["load_case"] = "moderate"
    wm = resolve(spec).values["wall_thickness_mm"]
    assert close(wm.value, 3.46)                      # moderate: stress binds just above floor
    assert wm.driven_by.role == "optimized"           #   pushed by the objective...
    assert wm.driven_by.source_type == "objective"
    assert wm.driven_by.bound_by == "stress <= yield/SF"   # ...and halted by the physics wall
    assert wm.value >= resolve(spec).values["min_wall_mm"].value  # never under the floor

    spec["requirements"]["load_case"] = "heavy"
    wh = resolve(spec).values["wall_thickness_mm"]
    assert close(wh.value, 4.90)                      # heavy: thicker still
    assert wh.driven_by.role == "optimized"
    # the optimized wall must actually satisfy the bound it claims (sigma <= allow)
    assert cantilever_stress_mpa(wh.value, 200.0, 21.5, 43.0) <= 25.0 + 1e-6
    spec["requirements"]["load_case"] = "light"

    # the optimized wall obeys the keystone rule: an optimized value MUST name
    # what bounded it (provenance.py enforces this; here we confirm we comply).
    assert resolve({**spec, "requirements": {"load_case": "heavy"}}
                   ).values["wall_thickness_mm"].driven_by.bound_by

    # --- THE RECOMPUTE: swap reasons, numbers AND provenance follow ----------
    spec["interfaces"][0]["standard"] = "NEMA23"
    spec["process"] = {"method": "CNC", "material": "aluminium"}
    r2 = resolve(spec).values
    assert close(r2["motor_face.hole_spacing_mm"].value, 47.14)        # 31 -> 47
    assert close(r2["min_wall_mm"].value, 1.0)                         # 3 -> 1
    assert close(r2["motor_face.clearance_dia_mm"].value, 5.5)         # M3->M5 normal
    assert close(r2["motor_face.edge_margin_mm"].value, 10.0)          # 2x M5
    assert r2["motor_face.hole_spacing_mm"].driven_by.source_id == "NEMA23"  # trace moved
    # what DIDN'T change stays put: the wall face never moved
    assert close(r2["wall_face.clearance_dia_mm"].value, 4.5)
    assert close(r2["wall_face.bolt_spacing_mm"].value, 30.0)

    # --- fit class is a real, honoured reason --------------------------------
    spec["fit_class"] = "close"
    assert close(resolve(spec).values["motor_face.clearance_dia_mm"].value, 5.3)  # M5 close
    spec["fit_class"] = "loose"
    assert close(resolve(spec).values["motor_face.clearance_dia_mm"].value, 5.8)  # M5 loose
    spec["fit_class"] = "snug"   # not a real class -> surfaced, not guessed
    assert ("fit_class", "snug") in resolve(spec).unresolved
    del spec["fit_class"]

    # --- THE REFUSAL: a multi-bolt face with no spacing won't be invented ----
    no_spacing = {"interfaces": [{"id": "wall_face", "fastener": "M4", "count": 2}]}
    rns = resolve(no_spacing)
    assert ("interface_spacing", "wall_face") in rns.unresolved   # told count, not where
    assert not rns.ok()
    assert "wall_face.bolt_spacing_mm" not in rns.values          # nothing fabricated

    # --- a GIVEN-BUT-UNKNOWN reason is reported, never swallowed -------------
    bad = resolve({"interfaces": [{"id": "m", "standard": "NEMA99"}]})
    assert bad.values == {}                                # no number invented
    assert not bad.ok()
    assert ("interface_standard", "NEMA99") in bad.unresolved
    # case matters -- "nema17" is NOT NEMA17, and must be flagged, not guessed
    assert not resolve({"interfaces": [{"id": "m", "standard": "nema17"}]}).ok()
    # unknown material is surfaced too
    assert ("process_material", "FDM+ABS") in resolve(
        {"process": {"method": "FDM", "material": "ABS"}}).unresolved

    # --- malformed specs fail LOUDLY and clearly, not cryptically ------------
    for bad_spec, exc in [
        ({"interfaces": [{"standard": "NEMA17"}]}, ValueError),   # missing id
        ({"interfaces": {"id": "m"}}, TypeError),                 # not a list
        ("not a dict", TypeError),
    ]:
        try:
            resolve(bad_spec)
            raise AssertionError(f"expected {exc.__name__} for {bad_spec!r}")
        except exc:
            pass

    spec["interfaces"][0]["standard"] = "NEMA17"   # restore for the printout
    spec["process"] = {"method": "FDM", "material": "PLA"}
    rp = resolve(spec).values
    print("NEMA17 / FDM+PLA / light / normal fit  ->")
    print(json.dumps({k: v.to_dict() for k, v in rp.items()}, indent=2))
    print("\nAll rules-layer self-tests passed. Reasons in, numbers out, "
          "every number traced -- unknown reasons and missing spacings surfaced, "
          "not swallowed.")
