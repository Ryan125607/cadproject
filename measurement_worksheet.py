"""
measurement_worksheet.py  --  THE PHASE-0 EVIDENCE TOOL  (Layer 3, PURE).

Turns hand-caliper readings of the printed test coupons into PROPOSED
capability numbers, with the statistics that make them defensible. This is the
artifact that finally lets `FDM_PLA_CAPABILITY`'s `# VERIFY` values become
MACHINE-VALIDATED -- honestly, from real measurements, not a pixel estimate.

=============================  WHAT IT DOES NOT DO  ========================
It does NOT write `FDM_PLA_CAPABILITY`. It PROPOSES numbers + their basis;
swapping them into the gate and re-freezing the golden signatures is a separate,
deliberate, logged step (next session). Same discipline as print_orientation
(facts, not judgment) and the store/ledger split: this module is an EVIDENCE
PRODUCER. It imports nothing from the gate and never mutates a capability value.

=============================  THE HONESTY CORE  ==========================
  - REPLICATES, not single reads. Caliper technique error (~0.01-0.05mm) is
    beaten by measuring each feature several times and averaging. The tool
    reports the standard error of the mean (SEM = stdev/sqrt(n)) so "how many
    times?" has a principled answer: keep measuring until SEM <= the target
    (default 0.01mm). The data tells you when to stop, not a fixed count.
  - CENSORED data is recorded as censored. A bore that opened but is too small
    to caliper ("open but won't fit") is `censored_small`: real evidence the
    hole printed, but NOT a measured diameter. It is reported, and conservatively
    EXCLUDED from the measurable minimum (the true limit may be lower).
  - PASS/FAIL is the engineer's call, recorded with the number. Walls and bores
    also yield a measured value; overhang/bridge limits are pass/fail by step.
  - EMPTY reads as "no data", never as a fake-perfect zero.
  - Derivation RULES are stated, conservative, and overridable -- never hidden.

=============================  WHAT THIS BATCH GROUNDS  ====================
The bore rig prints holes in ONE orientation (vertical, axis along build Z), so
it grounds the VERTICAL hole limit only. The HORIZONTAL hole limit needs a
side-printed bore coupon (not in this batch) -- the tool says so rather than
quietly reusing the vertical number. This connects straight to the orientation
model: the gate already treats vertical/horizontal holes differently; now you
know which one your data earns.

USAGE
  python3 measurement_worksheet.py blank <out.csv>     # write the data-entry sheet
  python3 measurement_worksheet.py report <filled.csv> # stats + proposed numbers
  python3 measurement_worksheet.py --selftest          # the CI target
"""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
import sys

SEM_TARGET_MM = 0.01          # measure until the mean is known to ~this, per feature
STATUS = ("pass", "fail", "marginal", "censored_small", "")   # "" = not yet observed
_RCOL = re.compile(r"^r\d+$", re.IGNORECASE)


# ===========================================================================
# 1. The coupon spec  --  what was printed. Walls are known; the rest you fill.
# ===========================================================================
# (kind, nominal, label). Walls seeded from the labelled wedges (0.5..3.0).
# Bores/overhangs/bridges emit BLANK rows: enter your rig's actual labels, so a
# guessed nominal can never sneak into the record.
DEFAULT_SPEC = {
    "wall":     [round(0.5 * i, 2) for i in range(1, 7)],   # 0.5,1,...,3.0 mm
    "bore":     8,        # this many blank rows to fill from the rig's labels
    "overhang": 8,        # angle-from-vertical steps (deg)
    "bridge":   8,        # unsupported spans (mm)
}
_HEADER = ["feature_id", "kind", "nominal", "axis", "status",
           "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "notes"]


def write_blank_csv(path, spec=DEFAULT_SPEC):
    """Write the data-entry sheet. Open it in any spreadsheet/notes app, fill
    the r* columns (add more r9.. columns freely -- the loader reads any r#),
    set status per coupon, and for bore/overhang/bridge enter the nominal from
    the rig. Add or delete rows as your coupons require."""
    rows = []
    for nominal in spec.get("wall", []):
        rows.append({"feature_id": f"wall_{nominal}", "kind": "wall",
                     "nominal": nominal, "axis": "", "status": "",
                     "notes": "wall wedge; status pass if solid/no gaps"})
    for i in range(spec.get("bore", 0)):
        rows.append({"feature_id": f"bore_{i+1}", "kind": "bore", "nominal": "",
                     "axis": "vertical", "status": "",
                     "notes": "ENTER nominal dia from rig label; "
                              "censored_small if open but caliper won't fit"})
    for i in range(spec.get("overhang", 0)):
        rows.append({"feature_id": f"overhang_{i+1}", "kind": "overhang",
                     "nominal": "", "axis": "", "status": "",
                     "notes": "ENTER angle-from-vertical (deg); pass if no "
                              "droop/curl beyond your threshold"})
    for i in range(spec.get("bridge", 0)):
        rows.append({"feature_id": f"bridge_{i+1}", "kind": "bridge",
                     "nominal": "", "axis": "", "status": "",
                     "notes": "ENTER span (mm); pass if no sag beyond threshold"})
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=_HEADER)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in _HEADER})
    return len(rows)


# ===========================================================================
# 2. Load  --  total over a hand-edited sheet (blank cells, extra r# columns).
# ===========================================================================
def _num(s):
    try:
        return float(str(s).strip())
    except (TypeError, ValueError):
        return None


def load_worksheet_csv(path):
    """Parse the filled sheet into feature dicts. Skips rows with no nominal
    (not yet filled). Reads every r# column present. Never raises on content."""
    features = []
    with open(path, "r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rcols = [c for c in (reader.fieldnames or []) if c and _RCOL.match(c)]
        for row in reader:
            nominal = _num(row.get("nominal"))
            if nominal is None:
                continue                       # row not filled in yet
            readings = [v for v in (_num(row.get(c)) for c in rcols) if v is not None]
            status = (row.get("status") or "").strip().lower()
            if status not in STATUS:
                status = ""
            features.append({
                "feature_id": (row.get("feature_id") or "").strip(),
                "kind": (row.get("kind") or "").strip().lower(),
                "nominal": nominal,
                "axis": (row.get("axis") or "").strip().lower() or None,
                "status": status, "readings": readings,
                "notes": (row.get("notes") or "").strip()})
    return features


# ===========================================================================
# 3. Statistics  --  the per-feature numbers + the "stop measuring?" signal.
# ===========================================================================
def stats(readings):
    """Mean/std/SEM/range for a list of caliper reads. n<2 => std/SEM None
    (a single read has no spread). Empty => all None (no data, not zero)."""
    n = len(readings)
    if n == 0:
        return {"n": 0, "mean": None, "std": None, "sem": None,
                "min": None, "max": None, "range": None}
    mean = statistics.fmean(readings)
    if n < 2:
        return {"n": 1, "mean": round(mean, 4), "std": None, "sem": None,
                "min": round(mean, 4), "max": round(mean, 4), "range": 0.0}
    std = statistics.stdev(readings)
    return {"n": n, "mean": round(mean, 4), "std": round(std, 4),
            "sem": round(std / math.sqrt(n), 4),
            "min": round(min(readings), 4), "max": round(max(readings), 4),
            "range": round(max(readings) - min(readings), 4)}


def converged(readings, sem_target=SEM_TARGET_MM):
    """True iff the mean is pinned to <= sem_target (>=2 reads). The principled
    answer to 'how many replicates?': measure until this turns True."""
    s = stats(readings)
    return s["sem"] is not None and s["sem"] <= sem_target


# ===========================================================================
# 4. Derivation  --  stated, conservative rules -> PROPOSED capability numbers.
# ===========================================================================
# Each rule maps coupons to one gate value. Conservative = we only allow what we
# have PROVEN prints. Every output carries its basis and any caveat; nothing is
# silently rounded toward a nicer number.
def _passing(features, kind):
    return [f for f in features if f["kind"] == kind and f["status"] == "pass"]


def _offset(features, kind):
    """Mean (realized - nominal) over passing, measured coupons of a kind: the
    systematic print bias (elephant's foot, flow). Measured, so reportable."""
    diffs = [stats(f["readings"])["mean"] - f["nominal"]
             for f in _passing(features, kind) if f["readings"]]
    return round(statistics.fmean(diffs), 4) if diffs else None


def derive_capability(features):
    """Proposed gate numbers from the coupons, each with basis + caveats.
    PROPOSED ONLY -- not written to the gate here."""
    out = {}

    # min wall: smallest wall nominal that printed solid.
    pw = sorted(_passing(features, "wall"), key=lambda f: f["nominal"])
    if pw:
        thin = pw[0]
        out["min_wall_mm"] = {
            "proposed": thin["nominal"],
            "basis": f"thinnest wall that printed clean ({thin['feature_id']})",
            "realized_mean": stats(thin["readings"])["mean"],
            "print_offset_mm": _offset(features, "wall"),
            "caveat": None if thin["readings"] else
                      "no caliper reads on the thinnest passing wall; pass/fail only"}

    # min VERTICAL hole: smallest bore that is open, round, measurable.
    bores = [f for f in features if f["kind"] == "bore"]
    vmeas = sorted((f for f in bores if f["status"] == "pass"
                    and (f["axis"] in (None, "vertical"))),
                   key=lambda f: f["nominal"])
    censored = sorted((f for f in bores if f["status"] == "censored_small"),
                      key=lambda f: f["nominal"])
    if vmeas:
        sm = vmeas[0]
        cav = None
        if censored:
            cav = (f"holes at {[c['nominal'] for c in censored]}mm opened but were "
                   "unmeasurable -- true limit may be LOWER; excluded conservatively")
        out["min_printable_hole_vertical_mm"] = {
            "proposed": sm["nominal"],
            "basis": f"smallest open+measurable vertical bore ({sm['feature_id']})",
            "realized_mean": stats(sm["readings"])["mean"],
            "print_offset_mm": _offset(features, "bore"),
            "caveat": cav}
    out["min_printable_hole_horizontal_mm"] = {
        "proposed": None,
        "basis": "NOT GROUNDED by this batch -- the rig prints holes vertically",
        "caveat": "print a side-oriented bore coupon to measure the horizontal "
                  "limit; until then keep its # VERIFY value (conservative)"}

    # max overhang angle / max bridge span: steepest / longest passing step.
    po = [f["nominal"] for f in _passing(features, "overhang")]
    if po:
        out["max_overhang_deg"] = {
            "proposed": max(po),
            "basis": "steepest overhang step (deg from vertical) that printed clean",
            "caveat": "angle convention must match the gate's max_overhang_deg"}
    pb = [f["nominal"] for f in _passing(features, "bridge")]
    if pb:
        out["max_bridge_mm"] = {
            "proposed": max(pb),
            "basis": "longest bridge span that printed without sag beyond threshold",
            "caveat": None}
    return out


# ===========================================================================
# 5. Report  --  the one-pager: per-feature stats + proposed numbers.
# ===========================================================================
def report(features):
    lines = ["MEASUREMENT WORKSHEET REPORT  (measurement_worksheet.py)",
             "=" * 68]
    if not features:
        lines.append("  no features filled in yet -- enter readings and re-run.")
        return "\n".join(lines)

    by_kind = {}
    for f in features:
        by_kind.setdefault(f["kind"], []).append(f)
    for kind in ("wall", "bore", "overhang", "bridge"):
        fs = by_kind.get(kind)
        if not fs:
            continue
        lines.append(f"\n[{kind}]")
        for f in sorted(fs, key=lambda x: x["nominal"]):
            s = stats(f["readings"])
            st = f["status"] or "—"
            if s["n"] >= 2:
                conv = "converged" if converged(f["readings"]) else \
                       f"SEM {s['sem']} > {SEM_TARGET_MM} (measure more)"
                body = (f"mean {s['mean']}  std {s['std']}  n={s['n']}  "
                        f"[realized vs nom {round(s['mean']-f['nominal'],3):+}]  {conv}")
            elif s["n"] == 1:
                body = f"single read {s['mean']} (n=1; no spread — take more)"
            else:
                body = "no reads"
            lines.append(f"  {f['feature_id']:<14} nom {f['nominal']:<6} {st:<14} {body}")

    lines.append("\n" + "-" * 68)
    lines.append("PROPOSED capability numbers (confirm + write to the gate next, "
                 "with the golden re-freeze):")
    prop = derive_capability(features)
    if not prop:
        lines.append("  (nothing derivable yet — need at least one 'pass' coupon)")
    for key, d in prop.items():
        val = d.get("proposed")
        lines.append(f"  {key} = {val}")
        lines.append(f"      basis: {d['basis']}")
        if d.get("print_offset_mm") is not None:
            lines.append(f"      systematic print offset: {d['print_offset_mm']:+}mm")
        if d.get("caveat"):
            lines.append(f"      caveat: {d['caveat']}")
    lines.append("\nNOTE: PROPOSED only. These are not written to FDM_PLA_CAPABILITY "
                 "by this tool — that is the next, deliberate, logged step.")
    return "\n".join(lines)


# ===========================================================================
# CLI + self-test.
# ===========================================================================
if __name__ == "__main__":
    if "--selftest" not in sys.argv:
        if len(sys.argv) >= 3 and sys.argv[1] == "blank":
            n = write_blank_csv(sys.argv[2])
            print(f"wrote {n}-row data-entry sheet to {sys.argv[2]}")
            sys.exit(0)
        if len(sys.argv) >= 3 and sys.argv[1] == "report":
            print(report(load_worksheet_csv(sys.argv[2])))
            sys.exit(0)
        print("measurement_worksheet.py -- Phase-0 caliper evidence tool.")
        print("usage: python3 measurement_worksheet.py "
              "blank <out.csv> | report <filled.csv> | --selftest")
        sys.exit(2)

    import os
    import tempfile

    # --- stats: known mean/std, and the n<2 / empty honesty --------------
    s = stats([10.00, 10.02, 9.98, 10.00])
    assert s["n"] == 4 and abs(s["mean"] - 10.0) < 1e-9
    assert s["sem"] is not None and s["sem"] < s["std"]      # SEM = std/sqrt(n)
    assert stats([5.0])["std"] is None                       # one read, no spread
    assert stats([])["mean"] is None                         # empty != zero
    # convergence: tight cluster converges, scattered does not
    assert converged([20.00, 20.005, 19.995, 20.00])
    assert not converged([20.0, 20.3, 19.7, 20.1])

    # --- a realistic filled worksheet (the story in the photo) -----------
    feats = [
        # walls: 0.5 failed (gaps), 1.0+ passed; holes print ~0.05 thick (flow)
        {"feature_id": "wall_0.5", "kind": "wall", "nominal": 0.5, "axis": None,
         "status": "fail", "readings": [], "notes": ""},
        {"feature_id": "wall_1.0", "kind": "wall", "nominal": 1.0, "axis": None,
         "status": "pass", "readings": [1.05, 1.04, 1.06, 1.05], "notes": ""},
        {"feature_id": "wall_1.5", "kind": "wall", "nominal": 1.5, "axis": None,
         "status": "pass", "readings": [1.55, 1.54, 1.56], "notes": ""},
        # bores: 1.0 censored (open, won't fit), 2.0+ measurable; holes print under
        {"feature_id": "bore_1", "kind": "bore", "nominal": 1.0, "axis": "vertical",
         "status": "censored_small", "readings": [], "notes": ""},
        {"feature_id": "bore_2", "kind": "bore", "nominal": 2.0, "axis": "vertical",
         "status": "pass", "readings": [1.88, 1.86, 1.87, 1.88], "notes": ""},
        {"feature_id": "bore_3", "kind": "bore", "nominal": 3.0, "axis": "vertical",
         "status": "pass", "readings": [2.9, 2.91, 2.89], "notes": ""},
        # overhang: passes up to 50deg, fails at 60
        {"feature_id": "ov_45", "kind": "overhang", "nominal": 45.0, "axis": None,
         "status": "pass", "readings": [], "notes": ""},
        {"feature_id": "ov_50", "kind": "overhang", "nominal": 50.0, "axis": None,
         "status": "pass", "readings": [], "notes": ""},
        {"feature_id": "ov_60", "kind": "overhang", "nominal": 60.0, "axis": None,
         "status": "fail", "readings": [], "notes": ""},
        # bridge: passes 10, fails 20
        {"feature_id": "br_10", "kind": "bridge", "nominal": 10.0, "axis": None,
         "status": "pass", "readings": [], "notes": ""},
        {"feature_id": "br_20", "kind": "bridge", "nominal": 20.0, "axis": None,
         "status": "fail", "readings": [], "notes": ""},
    ]
    prop = derive_capability(feats)

    # min wall = thinnest PASS (1.0, not the failed 0.5); offset positive (over-extrude)
    assert prop["min_wall_mm"]["proposed"] == 1.0
    assert prop["min_wall_mm"]["print_offset_mm"] > 0
    # min vertical hole = smallest MEASURABLE bore (2.0), with the censored 1.0 noted
    assert prop["min_printable_hole_vertical_mm"]["proposed"] == 2.0
    assert "1.0" in prop["min_printable_hole_vertical_mm"]["caveat"]
    assert prop["min_printable_hole_vertical_mm"]["print_offset_mm"] < 0  # holes undersize
    # horizontal hole = honestly NOT grounded by this batch
    assert prop["min_printable_hole_horizontal_mm"]["proposed"] is None
    assert "side-oriented" in prop["min_printable_hole_horizontal_mm"]["caveat"]
    # overhang/bridge = steepest/longest PASS
    assert prop["max_overhang_deg"]["proposed"] == 50.0
    assert prop["max_bridge_mm"]["proposed"] == 10.0

    # nothing here imported or mutated the gate (evidence producer only)
    assert "process_capability" not in sys.modules

    # --- CSV round trip: blank -> fill -> load -> identical derivation ----
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "ws.csv")
        nrows = write_blank_csv(p)
        assert nrows == 6 + 8 + 8 + 8                     # walls + 3x blank blocks
        blank = load_worksheet_csv(p)
        assert [f for f in blank if f["kind"] == "wall"]   # walls have nominals
        assert not [f for f in blank if f["kind"] == "bore"]  # blanks skipped (no nominal)

        # write a filled sheet (extra r9 column proves the loader reads any r#)
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write("feature_id,kind,nominal,axis,status,r1,r2,r3,r9,notes\n")
            fh.write("wall_1.0,wall,1.0,,pass,1.05,1.04,1.06,1.05,\n")
            fh.write("bore_2,bore,2.0,vertical,pass,1.88,1.86,1.87,,\n")
            fh.write(",,,,,,,,,\n")                        # junk/blank row -> skipped
        loaded = load_worksheet_csv(p)
        assert len(loaded) == 2
        w = next(f for f in loaded if f["kind"] == "wall")
        assert len(w["readings"]) == 4 and stats(w["readings"])["n"] == 4   # r9 read

    # --- empty worksheet: report says no-data, derive says nothing -------
    assert derive_capability([]) == {} or all(
        v.get("proposed") is None for v in derive_capability([]).values())
    assert "no features" in report([])
    # the realistic report renders the proposals + the censored caveat
    rep = report(feats)
    assert "min_wall_mm = 1.0" in rep and "PROPOSED only" in rep
    assert "true limit may be LOWER" in rep
    json.loads(json.dumps(prop))                          # JSON-clean

    print("measurement_worksheet.py self-tests passed (stats + SEM convergence; "
          "conservative derivation; censored + horizontal-gap honesty; CSV round-trip).")
    print("  Demo story: min wall 1.0mm (0.5 failed), min vertical hole 2.0mm "
          "(1.0 censored), overhang 50deg, bridge 10mm — PROPOSED, gate untouched.")
    print("  Producer only: imports nothing from the gate, writes no capability "
          "value. CONTAINER-VERIFIED; real numbers come from your calipers.")
