"""
cli.py  --  command-line front door to the service  (Phase A).

The thin local tool the bible's BLOCK A names for closing Phase A on the user
machine: feed a dimension-free spec, get back the versioned manifest. Also the
everyday dev tool ("does this spec build, and what's its fingerprint?").

USAGE
  py -3.12 cli.py spec.json            # run a spec file -> print the manifest
  py -3.12 cli.py spec.json -o out.json  # ...and save the manifest
  py -3.12 cli.py --example            # run a built-in NEMA17/PLA/light spec
  py -3.12 cli.py --version            # print the contract version + codes

EXIT CODES (so it scripts cleanly in CI / a partner's pipeline):
  0  ok        (a built, validated part)
  2  refused   (a designed refusal -- not an error)
  3  error     (something broke / a malformed request)

It adds NO logic: read JSON -> service.submit -> print. All engine behaviour
lives behind the trusted, AI-free `service.submit`. PURE wiring + I/O; the only
heavy work happens inside submit() on the user machine (the kernel build).
"""

from __future__ import annotations

import argparse
import json
import sys

from service import submit, contract_info


# A built-in, valid §3.1 spec so `--example` works with no file on hand. The
# canonical demo bracket (NEMA17 / PLA / light, M4x2 @30mm wall face).
EXAMPLE_SPEC = {
    "requirements": {"load_case": "light", "safety_factor": 2.0},
    "interfaces": [
        {"id": "motor_face", "standard": "NEMA17", "hardness": "fixed"},
        {"id": "wall_face", "fastener": "M4", "count": 2, "spacing_mm": 30,
         "hardness": "required"},
    ],
    "process": {"method": "FDM", "material": "PLA"},
}

_EXIT = {"ok": 0, "refused": 2, "error": 3}


def run_cli(argv=None) -> int:
    """The testable core. Returns the process exit code; never raises for an
    expected outcome (a bad file / bad JSON is reported and returns 3)."""
    p = argparse.ArgumentParser(
        prog="cli.py", description="Run a dimension-free spec through the reason-driven CAD service.")
    p.add_argument("spec", nargs="?", help="path to a spec JSON file (§3.1 shape)")
    p.add_argument("--example", action="store_true", help="use the built-in example spec")
    p.add_argument("--version", action="store_true", help="print the contract version and exit")
    p.add_argument("-o", "--out", help="also write the manifest JSON to this path")
    p.add_argument("--quiet", action="store_true", help="print only the manifest JSON")
    args = p.parse_args(argv)

    if args.version:
        print(json.dumps(contract_info(), indent=2, sort_keys=True))
        return 0

    if args.example:
        spec = EXAMPLE_SPEC
    elif args.spec:
        try:
            with open(args.spec, "r", encoding="utf-8") as fh:
                spec = json.load(fh)
        except (OSError, json.JSONDecodeError) as e:
            print(f"could not read spec '{args.spec}': {e}", file=sys.stderr)
            return 3
    else:
        p.error("give a spec file, or --example, or --version")  # exits 2 via argparse
        return 2

    manifest = submit(spec)
    out = json.dumps(manifest, indent=2, sort_keys=True)
    print(out)

    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(out)
            if not args.quiet:
                print(f"# manifest written to {args.out}", file=sys.stderr)
        except OSError as e:
            print(f"could not write '{args.out}': {e}", file=sys.stderr)
            return 3

    if not args.quiet:
        print(f"# status={manifest['status']} code={manifest['outcome_code']}"
              + (f" fingerprint={manifest.get('design_fingerprint')}"
                 if manifest.get("design_fingerprint") else ""),
              file=sys.stderr)
    return _EXIT.get(manifest["status"], 3)


# ===========================================================================
# Self-test -- run directly:  python3 cli.py --selftest
# (kept off the normal argparse path so a stray '--selftest' spec name can't
#  collide; checked before argparse.)
# ===========================================================================
if __name__ == "__main__":
    if "--selftest" in sys.argv:
        import sys as _sys
        import service as _service          # patch the seam the SAME service uses
        import io
        from contextlib import redirect_stdout, redirect_stderr

        def _ok_env(spec):
            return {"status": "ok", "spec": spec, "stl_path": "o/x.stl",
                    "glb_path": None, "step_path": "o/x.step",
                    "volume_mm3": 9749.2, "bbox_mm": [43.0, 43.0, 46.0],
                    "validation": {"verdict": "PASS"}, "validation_passed": True,
                    "driven_by": [{"name": "wall_thickness_mm", "value": 3.0, "unit": "mm",
                                   "driven_by": {"role": "derived", "source_type": "process",
                                                 "source_id": "FDM+PLA", "bound_by": None,
                                                 "explanation": "floor"}}]}

        orig = _service._run_spec
        try:
            _service._run_spec = _ok_env
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(io.StringIO()):
                rc = run_cli(["--example"])
            assert rc == 0, rc
            man = json.loads(buf.getvalue())
            assert man["status"] == "ok" and man["outcome_code"] == "OK"
            assert man["design_fingerprint"]

            # --version path
            buf = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(io.StringIO()):
                rc = run_cli(["--version"])
            assert rc == 0 and "contract_version" in buf.getvalue()

            # refusal -> exit 2
            _service._run_spec = lambda s: {"status": "refused", "reason": "no",
                                            "conflict": None,
                                            "unresolved": [["interface_standard", "NEMA34"]],
                                            "spec": s}
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                rc = run_cli(["--example"])
            assert rc == 2, rc

            # bad file -> exit 3, no crash
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                rc = run_cli(["/no/such/spec.json"])
            assert rc == 3, rc
        finally:
            _service._run_spec = orig

        print("cli.py self-tests passed (--example/--version/refusal/bad-file exit codes).")
    else:
        sys.exit(run_cli())
