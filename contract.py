"""
contract.py  --  THE PRODUCTION OUTPUT CONTRACT  (productization phase, post-Day-10).

WHAT THIS IS, AND WHY IT IS NEW TERRITORY
-----------------------------------------
Days 1-10 proved the THESIS: reasons in, correct geometry + provenance out, with
honest refusal. That is a *demo* a Gradio app drives. The decided end-use --
feeding a custom-manufacturing agent (Xometry / OshCut / Protolabs / SendCutSend
/ Fictiv) -- needs something the demo does not yet have: a STABLE, VERSIONED,
MACHINE-READABLE CONTRACT that a partner's system can integrate against, plus the
two reliability guarantees a manufacturer will demand before they let an order
flow from it:

    (1) DETERMINISM  -- the same reasons must always produce the same design, and
        that sameness must be PROVABLE and AUDITABLE without re-running the kernel.
    (2) NON-DRIFT    -- if a rule edit silently changes a part that used to pass,
        that must FAIL LOUDLY in CI, not ship to a machine.

This module adds both, WITHOUT touching the machine-gated core. It is the same
sanctioned pattern every prior de-risked layer used: PURE (stdlib only, imports
NOTHING project-side), self-testing, container-runnable with no kernel and no key.
It consumes ONLY the documented `pipeline.run_spec()` envelope -- the flat dict
the UI already keys off (the locked Day-6 ok/refused/error shape) -- exactly as
`app.py` does. It authors no geometry, no reasons, no provenance; it PACKAGES what
the trusted layers already produced into a part "passport", and FINGERPRINTS it.

HONESTY NOTE (project convention): CONTAINER-VERIFIED (self-tests run here on
synthetic envelopes shaped to match the real ones); NOT MACHINE-VALIDATED (it has
not yet been fed a real envelope from a kernel build on the user's machine); NO
LIVE CORE FILE EDITED. The self-tests stub the envelope, the same "stub every
seam" philosophy `pipeline.py` / `test_day7` use. To CLOSE this on the machine:
import it in `app.py`/a thin CLI, feed it one real `run_spec` envelope, and
confirm the manifest validates and the fingerprint is stable across two runs.

WHERE IT SITS
-------------
    run_spec(spec) --> envelope (ok | refused | error)   [existing, trusted]
                          |
                          v
    build_manifest(envelope) --> PartManifest            [THIS FILE]
        - contract_version (so a partner can pin a schema)
        - the input reasons (the spec)
        - the full driven_by provenance trace (the moat artifact, §3.6)
        - the validation report (§4)
        - a DESIGN FINGERPRINT (kernel-free determinism proof)
        - artifact refs (STEP/STL are the real deliverables)
        - a reserved slot for the PHASE-B process-capability / DFM report
        - a stable refusal/error CODE (a product API needs a documented taxonomy)
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from typing import Optional


# ===========================================================================
# 0. VERSION + TAXONOMY  --  the two things a partner pins against.
# ===========================================================================
# Bump MINOR for additive fields (a partner on an older minor still parses);
# bump MAJOR only for a breaking change to an existing field. A manufacturing
# integration pins "contract >=1.x" and is guaranteed nothing it reads moves.
CONTRACT_VERSION = "1.0.0"

# Stable, documented outcome codes. The Day-6 envelope already distinguishes
# ok/refused/error; a product API additionally needs a STABLE machine code per
# *kind* of refusal so a partner can branch (retry? ask the user? route to a
# human?) without string-matching English that may be reworded later.
#
# These map the existing, trusted signals -- they invent no new behaviour:
#   resolve().unresolved kinds  -> the lookup-level refusals
#   claims.buildability         -> UNDER_SPECIFIED
#   claims.conflict_report      -> GEOMETRIC_CONFLICT
#   pipeline error branches     -> the ERROR_* family
OUTCOME_CODES = {
    "OK": "a built, validated part with full provenance",
    # --- refusals (spine behaviour #2; the system declines, by design) -------
    "REFUSED_UNKNOWN_STANDARD": "an interface names a standard not in the library",
    "REFUSED_MISSING_SPACING": "a multi-bolt face stated no spacing; won't invent a mating fact",
    "REFUSED_BAD_FIT_CLASS": "an unrecognised fit class; won't guess a tolerance",
    "REFUSED_UNKNOWN_PROCESS": "an un-encoded (method, material) pair",
    "REFUSED_UNDER_SPECIFIED": "reasons resolve but don't describe a buildable part ('mount a banana')",
    "REFUSED_GEOMETRIC_CONFLICT": "every reason is valid but they can't co-exist in space (envelope vs footprint)",
    "REFUSED_OTHER": "a refusal whose specific kind isn't yet mapped to a code",
    # --- errors (something genuinely broke; NOT a designed outcome) -----------
    "ERROR_BAD_REQUEST": "the submitted spec was structurally malformed (service-layer guard)",
    "ERROR_PRIME_INVARIANT": "a computed dimension leaked into the spec (the guard bit)",
    "ERROR_AI_UNAVAILABLE": "the text->spec step failed (API down / bad key / empty)",
    "ERROR_BUILD_FAILED": "the kernel build raised unexpectedly",
    "ERROR_OTHER": "an unclassified error",
}

# How an `unresolved` (kind, ref) pair from rules.resolve() maps to a code. The
# kinds are exactly those rules.py / claims.py emit today.
_UNRESOLVED_KIND_TO_CODE = {
    "interface_standard": "REFUSED_UNKNOWN_STANDARD",
    "interface_spacing": "REFUSED_MISSING_SPACING",
    "fit_class": "REFUSED_BAD_FIT_CLASS",
    "clearance_fastener": "REFUSED_UNKNOWN_STANDARD",   # an off-table fastener size
    "process_material": "REFUSED_UNKNOWN_PROCESS",
    "envelope": "REFUSED_GEOMETRIC_CONFLICT",           # a malformed stated envelope
}


# ===========================================================================
# 1. DESIGN FINGERPRINT  --  the determinism proof, kernel-free.
# ===========================================================================
# The whole thesis is that geometry is a CONSEQUENCE of the reasons. So the
# reasons + the provenance trace they produce ARE the design -- the STEP is just
# their rendering. That means we can prove two outputs are the SAME design
# WITHOUT a kernel: hash the trace. This is the determinism guarantee a
# manufacturer needs (idempotent re-quotes, a cache key, an audit trail) and it
# costs no OpenCascade call.
#
# It is canonicalised hard so it is STABLE across:
#   - key order (sorted)            - float formatting (rounded to FP_DECIMALS)
#   - run-to-run noise              - JSON whitespace (separators fixed)
# and it CHANGES iff a value or its reason changes. The volume/bbox from the
# real solid are recorded in the manifest for cross-checking but are deliberately
# NOT in the fingerprint: the fingerprint is the kernel-INDEPENDENT identity of
# the design, provable before the kernel ever runs (the §3.4 spirit).
FP_DECIMALS = 6


def _canonical_driven_by(driven_by_list):
    """A driven_by list (the locked §3.6 flat shape) -> a canonical, sorted,
    rounded structure with stable types. Pure; no rounding surprises."""
    canon = []
    for row in sorted(driven_by_list, key=lambda r: r["name"]):
        db = row["driven_by"]
        canon.append({
            "name": row["name"],
            "value": round(float(row["value"]), FP_DECIMALS),
            "unit": row["unit"],
            "role": db["role"],
            "source_type": db["source_type"],
            "source_id": db["source_id"],
            "bound_by": db["bound_by"],
            "explanation": db["explanation"],
        })
    return canon


def design_fingerprint(driven_by_list) -> str:
    """A short, stable hex digest of the design. Same reasons -> same digest;
    one changed value or reason -> a different digest. Explanations ARE included
    deliberately: if the *why* a number exists changes, the manufacturer's audit
    record must change too, even if the number happens to land the same."""
    canon = _canonical_driven_by(driven_by_list)
    blob = json.dumps(canon, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


# ===========================================================================
# 2. THE MANIFEST  --  the part "passport" a partner integrates against.
# ===========================================================================
@dataclass
class ProcessCapabilityReport:
    """PHASE-B SLOT (not built here -- reserved so the contract is forward-stable).

    A manufacturing agent's real value-add is: 'here is a part AND a proof it is
    makeable on YOUR process.' That is the §3.4 claims pattern pointed at a
    PROCESS ENVELOPE instead of a stated bounding box -- min bend radius / min
    hole-to-edge / min feature / gauge set (OshCut sheet metal); min wall / tool
    reach / internal radius (Xometry CNC); etc. It produces the SAME kind of
    localized, costed report a geometric conflict does. Declaring the field now
    (defaulting to 'not assessed') means adding the gate later is additive, never
    a breaking contract change."""
    assessed: bool = False
    process: Optional[str] = None
    passed: Optional[bool] = None
    findings: list = field(default_factory=list)   # [{rule, measured, limit, cost}]
    note: str = "process-capability / DFM gate not yet assessed (Phase B)"


@dataclass
class PartManifest:
    """The single, versioned object a partner consumes. JSON-serialisable via
    to_dict(). One shape for all three outcomes (the Day-6 envelope discipline):
    `outcome_code` + `status` tell a partner what they're holding."""
    contract_version: str
    status: str                      # ok | refused | error  (the envelope's own)
    outcome_code: str                # the stable taxonomy code (see OUTCOME_CODES)
    summary: str                     # one human line (safe to show a user)

    # Present on OK; None/empty otherwise. The trace IS the moat artifact (§3.6).
    spec: Optional[dict] = None
    provenance: list = field(default_factory=list)        # the driven_by trace
    design_fingerprint: Optional[str] = None
    validation_passed: Optional[bool] = None
    validation: Optional[dict] = None
    geometry: Optional[dict] = None  # {volume_mm3, bbox_mm} -- the kernel's read
    artifacts: dict = field(default_factory=dict)         # {step, stl, glb}
    process_capability: dict = field(default_factory=lambda: asdict(ProcessCapabilityReport()))

    # Present on REFUSED. Localized, costed -- the honest-refusal product surface.
    refusal: Optional[dict] = None   # {reason, unresolved, conflict}

    # Present on ERROR.
    error: Optional[dict] = None     # {message}

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, indent=2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)


# ===========================================================================
# 3. build_manifest()  --  envelope -> PartManifest. Pure mapping, no kernel.
# ===========================================================================
def _classify_refusal(envelope) -> str:
    """Map a refused envelope to a stable OUTCOME_CODE, from the SIGNALS the
    trusted layers already set -- never by parsing the English `reason`."""
    if envelope.get("conflict"):
        return "REFUSED_GEOMETRIC_CONFLICT"
    unresolved = envelope.get("unresolved") or []
    for pair in unresolved:                      # [[kind, ref], ...]
        if pair and pair[0] in _UNRESOLVED_KIND_TO_CODE:
            return _UNRESOLVED_KIND_TO_CODE[pair[0]]
    # No unresolved entries and no conflict => the buildability gate fired.
    if not unresolved:
        return "REFUSED_UNDER_SPECIFIED"
    return "REFUSED_OTHER"


def _classify_error(envelope) -> str:
    msg = (envelope.get("message") or "").lower()
    if "prime-invariant" in msg:
        return "ERROR_PRIME_INVARIANT"
    if "could not turn the intent into a spec" in msg:
        return "ERROR_AI_UNAVAILABLE"
    if "build failed" in msg:
        return "ERROR_BUILD_FAILED"
    return "ERROR_OTHER"


def build_manifest(envelope: dict,
                   process_capability_report: "ProcessCapabilityReport | None" = None
                   ) -> PartManifest:
    """Turn one `pipeline.run_spec()` / `run()` envelope into a versioned
    PartManifest. Total over the three outcomes; raises only if handed something
    that is not a recognised envelope at all (a programming error, surfaced
    loudly -- the rules.py discipline).

    `process_capability_report`: OPTIONAL. When given (a `ProcessCapabilityReport`
    from `process_capability.assess()`), it fills the reserved Phase-B slot;
    absent, the slot stays at its inert default (`assessed=False`) exactly as
    before -- purely additive, no existing caller's output shape changes.
    Wired 2026-07-14 (minimal fix, `service.submit`'s `assess_dfm` opt-in); DFM
    itself stays OUT-OF-CORE (2026-06-11a) -- this is plumbing between two
    already-built pieces, not new DFM investment."""
    if not isinstance(envelope, dict) or "status" not in envelope:
        raise TypeError("build_manifest expects a pipeline envelope dict with a 'status'")

    status = envelope["status"]
    pc = asdict(process_capability_report) if process_capability_report is not None \
        else asdict(ProcessCapabilityReport())

    if status == "ok":
        provenance = envelope.get("driven_by", [])
        return PartManifest(
            contract_version=CONTRACT_VERSION,
            status="ok",
            outcome_code="OK",
            summary="part built and validated" if envelope.get("validation_passed")
                    else "part built but FAILED validation",
            spec=envelope.get("spec"),
            provenance=provenance,
            design_fingerprint=design_fingerprint(provenance),
            validation_passed=envelope.get("validation_passed"),
            validation=envelope.get("validation"),
            geometry={
                "volume_mm3": envelope.get("volume_mm3"),
                "bbox_mm": envelope.get("bbox_mm"),
            },
            artifacts={
                "step": envelope.get("step_path"),
                "stl": envelope.get("stl_path"),
                "glb": envelope.get("glb_path"),
            },
            process_capability=pc,
        )

    if status == "refused":
        code = _classify_refusal(envelope)
        return PartManifest(
            contract_version=CONTRACT_VERSION,
            status="refused",
            outcome_code=code,
            summary=envelope.get("reason", OUTCOME_CODES.get(code, "refused")),
            spec=envelope.get("spec"),
            refusal={
                "reason": envelope.get("reason"),
                "unresolved": envelope.get("unresolved", []),
                "conflict": envelope.get("conflict"),
            },
        )

    if status == "error":
        code = _classify_error(envelope)
        return PartManifest(
            contract_version=CONTRACT_VERSION,
            status="error",
            outcome_code=code,
            summary=envelope.get("message", "an error occurred"),
            spec=envelope.get("spec"),
            error={"message": envelope.get("message")},
        )

    raise ValueError(f"unrecognised envelope status: {status!r}")


# ===========================================================================
# 4. GOLDEN REGRESSION  --  the non-drift guarantee, kernel-free.
# ===========================================================================
# A frozen (spec-name -> expected fingerprint) table is the cheapest possible
# CI gate: it proves a rule edit did NOT silently move a part that used to be
# correct. `calibrate_stress.py` does a narrow version of this for wall numbers;
# this generalises it to the whole design. In production these goldens are
# captured from the user-machine kernel run (so they're real), committed, and
# checked on every change. Here we only provide the MECHANISM + a self-test on a
# synthetic envelope; the real goldens get frozen on the machine.
def assert_fingerprint(driven_by_list, expected: str, label: str = "") -> None:
    """Loud-failing non-drift check. Use in CI: assert_fingerprint(trace, GOLDEN)."""
    got = design_fingerprint(driven_by_list)
    if got != expected:
        raise AssertionError(
            f"DESIGN DRIFT{' [' + label + ']' if label else ''}: "
            f"fingerprint {got} != golden {expected}. A reason/value moved -- "
            f"diff the provenance trace to see which.")


# ===========================================================================
# 5. Self-tests -- run directly:  python3 contract.py
# ===========================================================================
# These use SYNTHETIC envelopes shaped exactly like pipeline.py's real output
# (the documented Day-6 flat dict), so the whole module is provable with no
# kernel and no key -- the same stub discipline pipeline.py / test_day7 use.
if __name__ == "__main__":

    def _db_row(name, value, role, stype, sid, bound_by, expl, unit="mm"):
        return {"name": name, "value": value, "unit": unit,
                "driven_by": {"role": role, "source_type": stype, "source_id": sid,
                              "bound_by": bound_by, "explanation": expl}}

    # A faithful "ok" envelope (NEMA17/PLA/light), three representative rows.
    OK_TRACE = [
        _db_row("motor_face.hole_spacing_mm", 31.0, "derived", "interface", "NEMA17",
                None, "NEMA17 forces 31mm hole spacing"),
        _db_row("min_wall_mm", 3.0, "derived", "process", "FDM+PLA",
                None, "FDM+PLA needs >=3mm walls"),
        _db_row("wall_thickness_mm", 3.0, "derived", "process", "FDM+PLA",
                None, "light load stays at the manufacturing floor"),
    ]
    ok_env = {
        "status": "ok",
        "spec": {"interfaces": [{"id": "motor_face", "standard": "NEMA17"}],
                 "process": {"method": "FDM", "material": "PLA"},
                 "requirements": {"load_case": "light"}},
        "stl_path": "outputs/x.stl", "glb_path": "outputs/x.glb",
        "step_path": "outputs/x.step",
        "volume_mm3": 9749.2, "bbox_mm": [43.0, 43.0, 46.0],
        "validation": {"checks": [], "verdict": "PASS"},
        "validation_passed": True,
        "driven_by": OK_TRACE,
    }

    # --- OK manifest is well-formed and carries the moat artifact ------------
    m = build_manifest(ok_env)
    assert m.status == "ok" and m.outcome_code == "OK"
    assert m.contract_version == CONTRACT_VERSION
    assert m.validation_passed is True
    assert m.provenance == OK_TRACE                      # the trace travels intact
    assert m.geometry["volume_mm3"] == 9749.2
    assert m.artifacts["step"] == "outputs/x.step"
    assert m.process_capability["assessed"] is False     # Phase-B slot present, inert
    assert m.design_fingerprint and len(m.design_fingerprint) == 16
    json.loads(m.to_json())                              # round-trips as clean JSON

    # --- the OPTIONAL process_capability_report slot, filled (2026-07-14) ----
    filled = ProcessCapabilityReport(assessed=True, process="FDM/PLA", passed=True,
                                     findings=[{"rule": "min_wall", "passed": True}])
    m2 = build_manifest(ok_env, process_capability_report=filled)
    assert m2.process_capability["assessed"] is True
    assert m2.process_capability["process"] == "FDM/PLA"
    json.loads(m2.to_json())
    # unfilled callers are byte-identical to before -- purely additive
    assert build_manifest(ok_env).process_capability == asdict(ProcessCapabilityReport())

    # --- DETERMINISM: identical reasons -> identical fingerprint -------------
    assert design_fingerprint(OK_TRACE) == design_fingerprint(OK_TRACE)
    # ...and it is INDEPENDENT of row order and float spelling (canonicalised).
    shuffled = list(reversed([dict(r) for r in OK_TRACE]))
    assert design_fingerprint(shuffled) == design_fingerprint(OK_TRACE)
    reformatted = [dict(r, value=float(f"{r['value']:.1f}")) for r in OK_TRACE]
    assert design_fingerprint(reformatted) == design_fingerprint(OK_TRACE)

    # --- SENSITIVITY: a changed value OR a changed reason moves the print ----
    changed_val = [dict(r) for r in OK_TRACE]
    changed_val[0] = dict(changed_val[0], value=47.14)            # NEMA17->23 spacing
    assert design_fingerprint(changed_val) != design_fingerprint(OK_TRACE)
    changed_reason = [dict(r) for r in OK_TRACE]
    cr0 = dict(changed_reason[0])
    cr0["driven_by"] = dict(cr0["driven_by"], source_id="NEMA23")  # same value, new why
    changed_reason[0] = cr0
    assert design_fingerprint(changed_reason) != design_fingerprint(OK_TRACE)

    # --- GOLDEN regression mechanism -----------------------------------------
    golden = design_fingerprint(OK_TRACE)
    assert_fingerprint(OK_TRACE, golden, "nema17-pla-light")        # passes
    try:
        assert_fingerprint(changed_val, golden, "nema17-pla-light")  # must trip
        raise AssertionError("expected drift to be caught")
    except AssertionError as e:
        assert "DESIGN DRIFT" in str(e)

    # --- REFUSAL classification, from signals not English --------------------
    # geometric conflict
    conflict_env = {"status": "refused", "reason": "can't fit in space",
                    "unresolved": [], "conflict": {"between": ["motor_face", "envelope"]},
                    "spec": {}}
    assert build_manifest(conflict_env).outcome_code == "REFUSED_GEOMETRIC_CONFLICT"
    # unknown standard
    unk_env = {"status": "refused", "reason": "can't honour", "conflict": None,
               "unresolved": [["interface_standard", "NEMA34"]], "spec": {}}
    assert build_manifest(unk_env).outcome_code == "REFUSED_UNKNOWN_STANDARD"
    # missing spacing
    sp_env = {"status": "refused", "reason": "won't invent", "conflict": None,
              "unresolved": [["interface_spacing", "wall_face"]], "spec": {}}
    assert build_manifest(sp_env).outcome_code == "REFUSED_MISSING_SPACING"
    # under-specified (banana): every reason resolved, nothing buildable, no conflict
    banana_env = {"status": "refused", "reason": "no motor interface to mount",
                  "conflict": None, "unresolved": [], "spec": {}}
    assert build_manifest(banana_env).outcome_code == "REFUSED_UNDER_SPECIFIED"
    # a refused manifest carries the localized clash for the partner/UI
    cm = build_manifest(conflict_env)
    assert cm.refusal["conflict"]["between"] == ["motor_face", "envelope"]
    assert cm.design_fingerprint is None                 # no design to fingerprint

    # --- ERROR classification ------------------------------------------------
    err_env = {"status": "error",
               "message": "could not turn the intent into a spec: 503 UNAVAILABLE",
               "spec": None}
    em = build_manifest(err_env)
    assert em.outcome_code == "ERROR_AI_UNAVAILABLE" and em.status == "error"
    inv_env = {"status": "error",
               "message": "prime-invariant violation (a dimension leaked into the spec): hole=31"}
    assert build_manifest(inv_env).outcome_code == "ERROR_PRIME_INVARIANT"

    # --- every code we emit is documented; every status round-trips ----------
    for env in (ok_env, conflict_env, unk_env, sp_env, banana_env, err_env, inv_env):
        man = build_manifest(env)
        assert man.outcome_code in OUTCOME_CODES, man.outcome_code
        json.loads(man.to_json())

    # --- a non-envelope is a LOUD programming error, not a silent pass -------
    for bad in ("nope", {}, {"foo": 1}, 42):
        try:
            build_manifest(bad)
            raise AssertionError(f"expected rejection of {bad!r}")
        except (TypeError, ValueError):
            pass

    print(f"contract.py self-tests passed (CONTRACT_VERSION {CONTRACT_VERSION}).")
    print(f"  OK design fingerprint (NEMA17/PLA/light synthetic): {golden}")
    print("  Determinism, sensitivity, golden-drift, refusal/error taxonomy: all green.")
    print("  CONTAINER-VERIFIED on synthetic envelopes; NOT yet machine-validated "
          "on a real kernel build.")
