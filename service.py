"""
service.py  --  THE PRIMARY INTEGRATION SURFACE  (Phase A, post-Day-10).

ONE call a partner's system makes:

    submit(spec) -> manifest dict   (versioned, machine-readable; never raises
                                     for an expected outcome -- ok/refused/error
                                     all come back as a manifest)

WHY THIS EXISTS (the Phase-A decision):
The Gradio app (`app.py`) is the human demo. A custom-manufacturing agent
(OshCut / Xometry / ...) does not click a browser -- it POSTs a structured spec
and consumes a structured result. So the SUPPORTED, primary surface is the
AI-FREE structured-spec path: a partner sends the reasons directly (the §3.1
spec shape) and gets back a `contract.PartManifest`. The natural-language layer
(`ai_spec.emit_spec`) is demoted to an OPTIONAL convenience for humans typing
English -- it is the least reliable link (free-tier 503s, an LLM in a loop that
must stay deterministic) and it has no business on the integration path. This
makes the determinism guarantee real: the same spec in always yields the same
design out, with no model re-interpretation between.

It wires two trusted pieces (plus one OPTIONAL third) and adds NO logic of
its own:

    spec --> pipeline.run_spec(spec) --> envelope --> contract.build_manifest --> manifest
                                              (assess_dfm=True: also --> process_capability.assess)

`run_spec` is the Day-7 NO-AI seam (the recompute path already proved it carries
no model in the loop). `build_manifest` is the Phase-A packaging layer. The
`assess_dfm` opt-in (wired 2026-07-14) is minimal plumbing to the already-built,
OUT-OF-CORE (2026-06-11a) process-capability gate -- never on by default, never
changes the ok/refused/error outcome. This module only SEQUENCES them and
guards the input boundary.

PURITY / TESTABILITY: the single heavy call (`run_spec`, which lazily pulls in
build123d on the ok path) sits behind the `_run_spec` seam, monkeypatchable
exactly like `pipeline.py`'s seams. So every branch of `submit` is provable in a
container with no kernel and no key -- the self-tests stub `_run_spec` to return
synthetic envelopes. The geometry gate still closes only on the user machine.

HONESTY NOTE: CONTAINER-VERIFIED (branches exercised against stubbed envelopes);
NOT MACHINE-VALIDATED (no real kernel envelope has flowed through it yet); NO
LIVE CORE FILE EDITED. To close on the machine: `from service import submit`,
call it with one real dimension-free spec, and confirm the returned manifest's
`status`/`outcome_code`/`design_fingerprint` match a direct run_spec+build_manifest.
"""

from __future__ import annotations

from contract import build_manifest, CONTRACT_VERSION


# ---------------------------------------------------------------------------
# Seam: the ONLY point that reaches the kernel-bearing pipeline. Kept module
# level so a control-flow test can stub it and drive submit() through every
# outcome with no build123d present.
# ---------------------------------------------------------------------------
def _run_spec(spec):
    from pipeline import run_spec      # lazy: build123d only imported on the ok path
    return run_spec(spec)


# ---------------------------------------------------------------------------
# Seam: the opt-in DFM gate (`assess_dfm=True`). MINIMAL WIRING, not DFM
# investment -- DFM stays OUT-OF-CORE (2026-06-11a; the manufacturing partner
# owns it). This connects two ALREADY-BUILT, already-tested pieces
# (process_capability.assess, contract's reserved ProcessCapabilityReport
# slot) with no new engineering judgment. Re-resolves the spec (cheap, pure,
# deterministic) since run_spec's envelope carries the flattened driven_by
# trace, not the raw DrivenValue dict assess() needs. Kept module level so a
# control-flow test can stub it, exactly like `_run_spec`. Wired 2026-07-14
# to close a record-vs-repo gap (pilot_log.py's self-test expected this).
# ---------------------------------------------------------------------------
def _assess_dfm(spec):
    from rules import resolve          # lazy; pure, but keeps this seam symmetrical
    from process_capability import assess
    proc = spec.get("process") or {}
    values = resolve(spec).values
    return assess(proc.get("method"), proc.get("material"), values, spec)


# ---------------------------------------------------------------------------
# Input-boundary guard. A product surface validates the SHAPE of what a partner
# sent before it reaches the engine, and fails LOUDLY and specifically (the
# rules.py discipline) rather than deep inside resolve(). It does NOT validate
# the reasons themselves -- an un-encoded standard is a designed REFUSAL the
# engine handles, not a malformed request.
# ---------------------------------------------------------------------------
class BadRequest(ValueError):
    """The submitted spec is structurally malformed (not a content refusal)."""


def _validate_request_shape(spec) -> None:
    if not isinstance(spec, dict):
        raise BadRequest(f"spec must be a JSON object, got {type(spec).__name__}")
    ifaces = spec.get("interfaces")
    if ifaces is not None and not isinstance(ifaces, list):
        raise BadRequest("spec.interfaces must be a list")
    if ifaces:
        for i, iface in enumerate(ifaces):
            if not isinstance(iface, dict):
                raise BadRequest(f"spec.interfaces[{i}] must be an object")
            if "id" not in iface:
                raise BadRequest(f"spec.interfaces[{i}] is missing required 'id'")
    for key in ("process", "requirements", "envelope"):
        if key in spec and spec[key] is not None and not isinstance(spec[key], dict):
            raise BadRequest(f"spec.{key} must be an object")


# ---------------------------------------------------------------------------
# THE ENTRY POINT.
# ---------------------------------------------------------------------------
def submit(spec: dict, assess_dfm: bool = False) -> dict:
    """A structured, dimension-free spec (the §3.1 shape) in; a versioned
    `contract.PartManifest` (as a JSON-ready dict) out.

    Total over outcomes: a malformed REQUEST comes back as an `error` manifest
    (code ERROR_BAD_REQUEST) rather than raising, so a partner's HTTP layer always
    has a structured body to return. A content REFUSAL (un-encoded standard,
    geometric conflict, 'mount a banana') is a normal `refused` manifest -- the
    request was well-formed, the system simply, by design, won't invent it.

    `assess_dfm`: OPTIONAL, default False. When True and the build succeeds,
    also runs the process-capability gate (`process_capability.assess`, itself
    OUT-OF-CORE per 2026-06-11a) and fills the manifest's reserved Phase-B
    slot. Off by default -- DFM is the manufacturing partner's job, not this
    surface's; opting in never changes the ok/refused/error outcome itself."""
    try:
        _validate_request_shape(spec)
    except BadRequest as e:
        # Shape errors are surfaced as a structured error manifest, not a raise.
        return {
            "contract_version": CONTRACT_VERSION,
            "status": "error",
            "outcome_code": "ERROR_BAD_REQUEST",
            "summary": f"malformed request: {e}",
            "spec": spec if isinstance(spec, dict) else None,
            "error": {"message": str(e)},
            "provenance": [], "artifacts": {},
        }

    envelope = _run_spec(spec)
    pc_report = _assess_dfm(spec) if (assess_dfm and envelope.get("status") == "ok") else None
    return build_manifest(envelope, process_capability_report=pc_report).to_dict()


def contract_info() -> dict:
    """A partner pins against this. Returned at an integration's /version endpoint."""
    from contract import OUTCOME_CODES
    return {"contract_version": CONTRACT_VERSION,
            "primary_surface": "submit(spec) -> manifest  (AI-free, structured spec in)",
            "natural_language": "optional; pipeline.run(text) -> envelope -> build_manifest",
            "outcome_codes": sorted(OUTCOME_CODES)}


# ===========================================================================
# Self-tests -- run directly:  python3 service.py
# ===========================================================================
# Stub `_run_spec` so every branch of submit() is exercised with no kernel/key,
# the same "stub the seam" pattern pipeline.py and test_day7 use.
if __name__ == "__main__":
    import json
    import sys
    _self = sys.modules[__name__]      # patch the running module submit() lives in

    GOOD_SPEC = {
        "interfaces": [
            {"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
            {"id": "wall_face", "fastener": "M4", "count": 2, "spacing_mm": 30,
             "hardness": "required"},
        ],
        "process": {"method": "FDM", "material": "PLA"},
        "requirements": {"load_case": "light", "safety_factor": 2.0},
    }

    def _ok_envelope(spec):
        return {
            "status": "ok", "spec": spec,
            "stl_path": "outputs/x.stl", "glb_path": "outputs/x.glb",
            "step_path": "outputs/x.step",
            "volume_mm3": 9749.2, "bbox_mm": [43.0, 43.0, 46.0],
            "validation": {"verdict": "PASS"}, "validation_passed": True,
            "driven_by": [
                {"name": "min_wall_mm", "value": 3.0, "unit": "mm",
                 "driven_by": {"role": "derived", "source_type": "process",
                               "source_id": "FDM+PLA", "bound_by": None,
                               "explanation": "FDM+PLA floor"}},
            ],
        }

    def _refused_envelope(spec):
        return {"status": "refused", "reason": "can't honour NEMA34", "conflict": None,
                "unresolved": [["interface_standard", "NEMA34"]], "spec": spec}

    orig = _self._run_spec
    try:
        # --- OK path -> ok manifest with a fingerprint ----------------------
        _self._run_spec = _ok_envelope
        m = submit(GOOD_SPEC)
        assert m["status"] == "ok" and m["outcome_code"] == "OK"
        assert m["contract_version"] == CONTRACT_VERSION
        assert m["validation_passed"] is True
        assert m["design_fingerprint"]                       # determinism handle present
        assert m["artifacts"]["step"] == "outputs/x.step"
        json.loads(json.dumps(m))                            # JSON-clean

        # --- determinism through the surface: same spec -> same fingerprint -
        assert submit(GOOD_SPEC)["design_fingerprint"] == m["design_fingerprint"]

        # --- assess_dfm=False (default): the Phase-B slot stays inert --------
        assert submit(GOOD_SPEC)["process_capability"]["assessed"] is False

        # --- assess_dfm=True: the reserved slot actually fills (2026-07-14) --
        orig_assess = _self._assess_dfm
        from contract import ProcessCapabilityReport
        _self._assess_dfm = lambda spec: ProcessCapabilityReport(
            assessed=True, process="FDM/PLA", passed=True, findings=[])
        try:
            md = submit(GOOD_SPEC, assess_dfm=True)
            assert md["process_capability"]["assessed"] is True
            assert md["process_capability"]["process"] == "FDM/PLA"
            assert md["status"] == "ok"                       # opting in never changes the outcome
        finally:
            _self._assess_dfm = orig_assess

        # --- assess_dfm=True has no effect on a REFUSED build (no build to assess)
        _self._run_spec = _refused_envelope
        rd = submit(GOOD_SPEC, assess_dfm=True)
        assert rd["status"] == "refused" and rd["process_capability"]["assessed"] is False
        _self._run_spec = _ok_envelope

        # --- REFUSAL path -> refused manifest, classified -------------------
        _self._run_spec = _refused_envelope
        r = submit(GOOD_SPEC)
        assert r["status"] == "refused"
        assert r["outcome_code"] == "REFUSED_UNKNOWN_STANDARD"
        assert r["refusal"]["unresolved"] == [["interface_standard", "NEMA34"]]
    finally:
        _self._run_spec = orig

    # --- malformed REQUEST -> structured error, never a raise ---------------
    for bad, why in [
        ("not a dict", "non-object"),
        ({"interfaces": "nope"}, "interfaces not a list"),
        ({"interfaces": [{"standard": "NEMA17"}]}, "interface missing id"),
        ({"process": ["FDM"]}, "process not an object"),
    ]:
        em = submit(bad)
        assert em["status"] == "error", why
        assert em["outcome_code"] == "ERROR_BAD_REQUEST", why
        json.loads(json.dumps(em))

    # --- contract_info is the partner's pin point ---------------------------
    info = contract_info()
    assert info["contract_version"] == CONTRACT_VERSION
    assert "OK" in info["outcome_codes"]

    print(f"service.py self-tests passed (contract {CONTRACT_VERSION}).")
    print("  submit(): ok / refused / malformed-request all return a structured "
          "manifest; determinism holds through the surface.")
    print("  CONTAINER-VERIFIED against stubbed envelopes; NOT yet machine-validated.")
