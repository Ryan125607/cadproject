"""
run_all_tests.py  --  one command, the whole pure-logic suite  (CI gate).

Runs every self-testing module and test file as a subprocess, reports a clean
pass/fail table, and exits non-zero if ANYTHING is red. This is the gate to run
after any change, on the user machine or in CI -- the single "is the project
still green?" check. It runs only the PURE / container-safe targets (no kernel,
no key); the geometry gate (the real build123d build + validate) still closes
on the user machine, as it always has.

  py -3.12 run_all_tests.py            # run all; exit 0 iff all green
  py -3.12 run_all_tests.py --verbose  # show each target's output on failure

Targets are listed EXPLICITLY (not globbed) so adding a test is a deliberate,
reviewable line -- and so a stray scratch file never silently joins the gate.
Grouped: the trusted core's self-tests, the day test files, the productization
layer, and the catalog-ingestion layer (2026-07-14 build). `goldens.py` is
included BECAUSE it is the non-drift gate; if a rules edit moves a locked
design, this whole runner goes red.

CATALOG group excludes fastener_family.py / plate_family.py /
hex_nut_family.py / shaft_collar_family.py / bearing_housing_family.py /
catalog_pipeline.py / edit_intent.py / catalog_cli.py / catalog_app.py on the
SAME PURITY RULE this file already applies to day3_bracket.py / validate.py /
pipeline.py / ai_spec.py / app.py: their self-tests genuinely build real
geometry (or, for edit_intent.py, call a live networked API) and so need the
real kernel/key -- that gate closes on the user machine directly
(`py -3.12 <file>.py`), not in this container-safe runner.
"""

from __future__ import annotations

import subprocess
import sys
import time

# (label, argv) -- each is run as `python <argv>` and must exit 0 on pass.
CORE = [
    ("provenance",       ["provenance.py"]),
    ("rules",            ["rules.py"]),
    ("claims",           ["claims.py"]),
    ("calibrate_stress", ["calibrate_stress.py"]),
    ("bolt_mechanics",   ["bolt_mechanics.py"]),
    ("topology_mechanics", ["topology_mechanics.py"]),
    ("print_orientation", ["print_orientation.py"]),   # the build-orientation model
]
DAY_TESTS = [
    ("test_day7", ["test_day7.py"]),
    ("test_day8", ["test_day8.py"]),
    ("test_day9", ["test_day9.py"]),
]
PRODUCT = [
    ("contract",            ["contract.py"]),
    ("service",             ["service.py"]),
    ("goldens",             ["goldens.py"]),        # the non-drift gate
    ("cli",                 ["cli.py", "--selftest"]),
    ("api",                 ["api.py", "--selftest"]),
    ("store",               ["store.py"]),
    ("test_robustness",     ["test_robustness.py"]),
    ("test_no_duplication", ["test_no_duplication.py"]),   # the anti-dup guard
    ("process_capability",  ["process_capability.py"]),    # the DFM gate
    ("pilot_log",           ["pilot_log.py", "--selftest"]),  # pilot funnel instrumentation
    ("measurement_worksheet", ["measurement_worksheet.py", "--selftest"]),  # Phase-0 evidence tool
]
CATALOG = [
    ("part_model",   ["part_model.py"]),      # promoted Orientation/PartTopology (kernel-free)
    ("registry",     ["registry.py"]),        # the family template registry -- IMPORTING it is
                                               # kernel-free (day3_bracket/build123d is a lazy
                                               # seam, see registry.py's PURITY note), but its own
                                               # self-test exercises the bracket family too, which
                                               # needs build123d INSTALLED (though it never builds
                                               # a solid) -- so this target still needs the kernel
                                               # present, unlike part_model/catalog below.
    ("catalog",      ["catalog.py"]),         # the catalog dimension adapter (kernel-free)
]
# The reasoning spine added in spike A (2026-07-26): the stiffness model and the
# binding-constraint reconciler. Both are PURE (stdlib only, no kernel), so they
# belong in this container-safe gate. strut_family.py is NOT here -- it builds
# real geometry, so it follows the SAME purity rule as plate_family / day3_bracket
# and closes on the user machine directly (`py -3.12 strut_family.py`).
# buckling.py joined 2026-07-26 (the buckling/column-family increment) -- also
# PURE (stdlib only, reuses beam_deflection.rect_second_moment_mm4, no kernel).
# column_family.py is NOT here for the same reason strut_family.py isn't --
# builds real geometry, closes on the user machine directly
# (`py -3.12 column_family.py`).
# beam_column.py joined 2026-07-26 (the beam-column-interaction increment) --
# also PURE (stdlib only; the interaction root-find is plain Python bisection,
# no kernel). beam_column_family.py is NOT here for the same reason -- builds
# real geometry, closes on the user machine directly
# (`py -3.12 beam_column_family.py`).
CONSTRAINT_SPINE = [
    ("beam_deflection", ["beam_deflection.py"]),   # the stiffness (deflection) model
    ("constraints",     ["constraints.py"]),       # the binding-constraint reconciler
    ("buckling",        ["buckling.py"]),          # the buckling (geometric-instability) model
    ("beam_column",     ["beam_column.py"]),       # the beam-column (coupled-loading) interaction model
]


def _run(label, argv, verbose):
    t0 = time.time()
    proc = subprocess.run([sys.executable, *argv], capture_output=True, text=True)
    dt = time.time() - t0
    ok = proc.returncode == 0
    mark = "PASS" if ok else "FAIL"
    print(f"  {mark}  {label:<20} {dt:5.2f}s")
    if not ok and verbose:
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-12:]
        for line in tail:
            print(f"        | {line}")
    return ok


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    verbose = "--verbose" in argv or "-v" in argv
    all_ok = True
    for group_name, group in (("trusted core", CORE),
                              ("day gates", DAY_TESTS),
                              ("productization layer", PRODUCT),
                              ("catalog ingestion", CATALOG),
                              ("constraint spine (spike A)", CONSTRAINT_SPINE)):
        print(f"\n=== {group_name} ===")
        for label, args in group:
            all_ok &= _run(label, args, verbose)

    total = len(CORE) + len(DAY_TESTS) + len(PRODUCT) + len(CATALOG) + len(CONSTRAINT_SPINE)
    print(f"\n{'ALL GREEN' if all_ok else 'RED — see failures above'}  "
          f"({total} targets)")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
