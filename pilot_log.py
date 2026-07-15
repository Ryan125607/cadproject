"""
pilot_log.py  --  pilot funnel instrumentation  (Phase A->1 bridge).

The strategy doc (gtm_strategy_2026-06-10.md, §7/§8) defines the Phase-1 pilot
by five go/kill metrics. This module is the instrumentation that makes those
metrics COMPUTABLE FROM RECORDS instead of anecdotes: an append-only event
ledger (JSONL), a metrics reducer, and a one-page text dashboard.

============================  THE DESIGN DECISION  ==========================
Instrumentation is a SEPARATE record stream from `store.py` -- deliberately.
The manifest store is CONTENT-ADDRESSED: the same design must hit the cache
and return a byte-identical manifest (store.py asserts m2 == m1). Timestamps
and session ids are time-varying by nature; stamping them into stored
manifests would silently destroy the idempotency guarantee we sell. So:

    store.py      WHAT was designed      (audit trail, idempotent re-quote)
    pilot_log.py  WHAT HAPPENED, WHEN    (funnel events, time-varying)

joined by the design fingerprint, which both streams share. This module
COMPOSES `store.submit_cached` (imported -- the single owner of manifest
persistence); it never re-implements caching or persistence.

============================  ROBUSTNESS RULES  =============================
  - LOGGING NEVER BREAKS A SUBMISSION. A failed ledger write returns
    logged=False alongside the manifest; the order path survives a full disk.
  - THE READER NEVER CRASHES ON A DIRTY LEDGER. Corrupt/garbage lines are
    skipped and COUNTED (reported on the dashboard -- never hidden).
  - Append-only JSONL: one event per line, no rewrites, so a partner can tail
    it, ship it, and audit it.

PURITY: stdlib only; file I/O + clock are the only effects, and the clock is
injectable (`now_fn`) so the self-tests are deterministic. The kernel seam
stays behind service.submit exactly as in store.py; self-tests stub it.

HONESTY: CONTAINER-VERIFIED (stubbed envelopes, real resolve/fingerprints,
injected clock). NOT MACHINE-VALIDATED; no real pilot data has flowed through
it. The dashboard's thresholds are the STRATEGY DOC'S go/kill targets (§7) --
business judgment, versioned there, not capability numbers; nothing # VERIFY.
KNOWN DENOMINATOR GAP, stated on the dashboard itself: total partner-site
sessions are partner-side data, so the engagement metric here counts only
sessions that reached the engine.

USAGE
  python3 pilot_log.py dashboard <ledger.jsonl>   # print the one-pager
  python3 pilot_log.py --selftest                 # the CI target
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid

from store import submit_cached, DEFAULT_STORE

DEFAULT_LEDGER = "pilot_ledger.jsonl"

# Phase-1 go/kill targets, FROM the strategy doc §7 (business judgment lives
# there; these constants just render it). Engagement's denominator is
# partner-side, so it is reported as a count here, not judged.
TARGET_MAX_REFUSAL_RATE = 0.40        # refusals / submissions
TARGET_MIN_REFUSAL_CONVERSION = 0.25  # refused sessions later reaching an ok
TARGET_MAX_FIT_CLAIM_RATE = 0.01      # fit claims / ordered parts


def new_session_id() -> str:
    """An opaque session id a partner widget attaches to related events."""
    return uuid.uuid4().hex


# ===========================================================================
# 1. WRITERS  --  append events; never break the caller.
# ===========================================================================
def _append(ledger_path, event) -> bool:
    """Append one event line. True on success; False (never raises) on any
    I/O failure -- metrics loss must not become order loss."""
    try:
        os.makedirs(os.path.dirname(ledger_path) or ".", exist_ok=True)
        with open(ledger_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, sort_keys=True) + "\n")
        return True
    except (OSError, TypeError, ValueError):
        return False


def _dfm_summary(manifest):
    """A compact, metrics-shaped view of the manifest's DFM slot (or None)."""
    pc = manifest.get("process_capability") if isinstance(manifest, dict) else None
    if not isinstance(pc, dict) or not pc.get("assessed"):
        return None
    findings = pc.get("findings") or []
    return {"assessed": True, "passed": pc.get("passed"),
            "failed_blockers": sum(1 for f in findings
                                   if f.get("severity") == "blocker"
                                   and f.get("passed") is False),
            "failed_advisories": sum(1 for f in findings
                                     if f.get("severity") == "advisory"
                                     and f.get("passed") is False)}


def submit_logged(spec, session=None, ledger_path=DEFAULT_LEDGER,
                  store_dir=DEFAULT_STORE, assess_dfm=False, now_fn=time.time):
    """The instrumented front door: store.submit_cached + one ledger event.
    Returns (manifest, cache_hit, logged). The manifest and cache semantics are
    EXACTLY submit_cached's (same owner, composed not copied); `logged` is False
    if -- and only if -- the ledger write failed, which never raises.

    The event records the funnel facts only (status, outcome code, fingerprint,
    cache hit, DFM summary) -- never the spec body. The audit copy of an ok
    design already lives in the manifest store under its fingerprint; the
    ledger stays lean, tail-able, and free of customer content."""
    manifest, cache_hit = submit_cached(spec, store_dir) if not assess_dfm else \
        _submit_cached_dfm(spec, store_dir)
    event = {"event": "submission", "ts": float(now_fn()),
             "session": session if isinstance(session, str) and session else None,
             "status": manifest.get("status"),
             "outcome_code": manifest.get("outcome_code"),
             "fingerprint": manifest.get("design_fingerprint"),
             "cache_hit": bool(cache_hit),
             "dfm": _dfm_summary(manifest)}
    logged = _append(ledger_path, event)
    return manifest, cache_hit, logged


def _submit_cached_dfm(spec, store_dir):
    """submit_cached's exact idempotency pattern with the DFM gate opted in.
    Kept here (not in store.py) so the un-instrumented store path stays
    byte-identical to its frozen self-tests; the cache key and persistence
    calls are store.py's own functions -- composed, never re-implemented."""
    from store import fingerprint_if_buildable, load_manifest, store_manifest
    from service import submit
    fp = fingerprint_if_buildable(spec)
    if fp is not None:
        cached = load_manifest(fp, store_dir)
        if cached is not None and cached.get("process_capability", {}).get("assessed"):
            return cached, True            # hit only if the stored copy HAS the gate
    manifest = submit(spec, assess_dfm=True)
    store_manifest(manifest, store_dir)
    return manifest, False


def record_order(fingerprint, session=None, order_ref=None, price=None,
                 ledger_path=DEFAULT_LEDGER, now_fn=time.time) -> bool:
    """A partner callback: a part with this design fingerprint was ORDERED.
    This is the per-part billing trigger AND the conversion numerator. Returns
    the logged flag; refuses (False) only a non-string/empty fingerprint."""
    if not isinstance(fingerprint, str) or not fingerprint:
        return False
    return _append(ledger_path, {
        "event": "order", "ts": float(now_fn()),
        "session": session if isinstance(session, str) and session else None,
        "fingerprint": fingerprint,
        "order_ref": order_ref if isinstance(order_ref, str) else None,
        "price": float(price) if isinstance(price, (int, float)) else None})


def record_fit_claim(fingerprint, note=None,
                     ledger_path=DEFAULT_LEDGER, now_fn=time.time) -> bool:
    """A partner callback: a delivered part with this fingerprint did not fit.
    The guarantee's denominator-mate; rare by design, never hidden."""
    if not isinstance(fingerprint, str) or not fingerprint:
        return False
    return _append(ledger_path, {
        "event": "fit_claim", "ts": float(now_fn()),
        "fingerprint": fingerprint,
        "note": str(note)[:500] if note is not None else None})


# ===========================================================================
# 2. READER + METRICS  --  total over dirty ledgers.
# ===========================================================================
def read_events(ledger_path):
    """(events, corrupt_count). Skips and counts unparseable or non-dict lines;
    missing file => ([], 0). Never raises on content."""
    events, corrupt = [], 0
    try:
        with open(ledger_path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    corrupt += 1
                    continue
                if isinstance(obj, dict) and obj.get("event") in (
                        "submission", "order", "fit_claim"):
                    events.append(obj)
                else:
                    corrupt += 1
    except OSError:
        return [], 0
    return events, corrupt


def funnel_metrics(ledger_path) -> dict:
    """The Phase-1 metrics, reduced from the ledger. JSON-clean. Rates are None
    (never fake zeros) when their denominator is empty -- an empty pilot
    reports 'no data', not 'perfect'."""
    events, corrupt = read_events(ledger_path)
    subs = [e for e in events if e["event"] == "submission"]
    orders = [e for e in events if e["event"] == "order"]
    claims = [e for e in events if e["event"] == "fit_claim"]

    n = len(subs)
    by_status = {"ok": 0, "refused": 0, "error": 0}
    for e in subs:
        s = e.get("status")
        by_status[s if s in by_status else "error"] += 1

    # refusal -> revision conversion, per session, by event order in the ledger
    # (append-only => ledger order is time order).
    refused_sessions, converted = set(), set()
    for e in subs:
        sid = e.get("session")
        if not sid:
            continue
        if e.get("status") == "refused":
            refused_sessions.add(sid)
        elif e.get("status") == "ok" and sid in refused_sessions:
            converted.add(sid)

    ok_fps = {e["fingerprint"] for e in subs
              if e.get("status") == "ok" and e.get("fingerprint")}
    ordered_fps = {e["fingerprint"] for e in orders if e.get("fingerprint")}
    dfm = [e["dfm"] for e in subs if e.get("dfm")]

    def rate(num, den):
        return (num / den) if den else None

    return {
        "events_total": len(events), "corrupt_lines": corrupt,
        "submissions": {"total": n, **by_status,
                        "cache_hits": sum(1 for e in subs if e.get("cache_hit"))},
        "sessions": {"seen": len({e["session"] for e in subs if e.get("session")}),
                     "with_refusal": len(refused_sessions),
                     "refusal_then_ok": len(converted)},
        "refusal_rate": rate(by_status["refused"], n),
        "refusal_revision_conversion": rate(len(converted), len(refused_sessions)),
        "distinct_ok_designs": len(ok_fps),
        "ordered_designs": len(ordered_fps & ok_fps),
        "quote_to_order_conversion": rate(len(ordered_fps & ok_fps), len(ok_fps)),
        "orders_total": len(orders), "fit_claims_total": len(claims),
        "fit_claim_rate": rate(len(claims), len(orders)),
        "dfm": {"assessed": len(dfm),
                "passed": sum(1 for d in dfm if d.get("passed")),
                "failed_blockers_total": sum(d.get("failed_blockers", 0) for d in dfm),
                "failed_advisories_total": sum(d.get("failed_advisories", 0) for d in dfm)},
    }


# ===========================================================================
# 3. DASHBOARD  --  the one-pager, plain text, judged against §7 targets.
# ===========================================================================
def _judge(value, target, higher_is_better, label):
    if value is None:
        return f"  {label:<34} no data"
    mark = ("OK  " if (value >= target if higher_is_better else value <= target)
            else "WATCH")
    cmp_ = ">=" if higher_is_better else "<="
    return f"  {label:<34} {value:6.1%}   target {cmp_} {target:.0%}  [{mark}]"


def render_dashboard(metrics) -> str:
    m, s, d = metrics, metrics["submissions"], metrics["dfm"]
    lines = [
        "PILOT FUNNEL DASHBOARD  (pilot_log.py; targets from gtm strategy §7)",
        "=" * 70,
        f"  submissions: {s['total']}   ok {s['ok']} / refused {s['refused']} / "
        f"error {s['error']}   cache hits {s['cache_hits']}",
        f"  sessions seen at the engine: {m['sessions']['seen']}   "
        "(site-wide engagement needs the PARTNER-side session total)",
        "-" * 70,
        _judge(m["refusal_rate"], TARGET_MAX_REFUSAL_RATE, False,
               "refusal rate"),
        _judge(m["refusal_revision_conversion"], TARGET_MIN_REFUSAL_CONVERSION,
               True, "refusal -> revised-ok conversion"),
        f"  {'quote -> order conversion':<34} "
        + (f"{m['quote_to_order_conversion']:6.1%}   judge vs the partner's "
           "file-upload baseline" if m["quote_to_order_conversion"] is not None
           else "no data"),
        _judge(m["fit_claim_rate"], TARGET_MAX_FIT_CLAIM_RATE, False,
               "fit-claim rate (claims/orders)"),
        "-" * 70,
        f"  designs: {m['distinct_ok_designs']} distinct ok, "
        f"{m['ordered_designs']} ordered   orders {m['orders_total']}, "
        f"claims {m['fit_claims_total']}",
        f"  DFM gate: {d['assessed']} assessed, {d['passed']} passed; "
        f"failed blockers {d['failed_blockers_total']}, "
        f"failed advisories {d['failed_advisories_total']}",
    ]
    if m["corrupt_lines"]:
        lines.append(f"  !! {m['corrupt_lines']} corrupt ledger line(s) skipped "
                     "(counted, never hidden)")
    return "\n".join(lines)


# ===========================================================================
# CLI + self-test.
# ===========================================================================
if __name__ == "__main__":
    if "--selftest" not in sys.argv:
        if len(sys.argv) >= 3 and sys.argv[1] == "dashboard":
            print(render_dashboard(funnel_metrics(sys.argv[2])))
            sys.exit(0)
        print("pilot_log.py -- pilot funnel ledger, metrics, and dashboard.")
        print("usage: python3 pilot_log.py dashboard <ledger.jsonl> | --selftest")
        sys.exit(2)

    # ---- deterministic pilot story, stubbed kernel seam (store.py pattern) --
    import tempfile
    import service as _service
    from rules import resolve
    from pipeline import _driven_by

    SPEC = {"requirements": {"load_case": "light", "safety_factor": 2.0},
            "interfaces": [{"id": "motor_face", "standard": "NEMA17",
                            "hardness": "fixed"},
                           {"id": "wall_face", "fastener": "M4", "count": 2,
                            "spacing_mm": 30, "hardness": "required"}],
            "process": {"method": "FDM", "material": "PLA"}}
    BAD = {**SPEC, "interfaces": [{"id": "motor_face", "standard": "NEMA34"}]}

    clock = {"t": 1000.0}
    def now():
        clock["t"] += 1.0
        return clock["t"]

    def _ok(spec):
        return {"status": "ok", "spec": spec, "stl_path": "o/x.stl", "glb_path": None,
                "step_path": "o/x.step", "volume_mm3": 9749.2,
                "bbox_mm": [43.0, 43.0, 46.0],
                "validation": {"verdict": "PASS"}, "validation_passed": True,
                "driven_by": _driven_by(resolve(spec).values)}

    def _refused(spec):
        return {"status": "refused", "reason": "no", "conflict": None,
                "unresolved": [["interface_standard", "NEMA34"]], "spec": spec}

    orig = _service._run_spec
    try:
        with tempfile.TemporaryDirectory() as d:
            led = os.path.join(d, "ledger.jsonl")
            sd = os.path.join(d, "manifests")
            A, B, C = "sess_a", "sess_b", "sess_c"

            # session A: refused, then revised -> ok (a CONVERSION)
            _service._run_spec = _refused
            mA1, _, lg = submit_logged(BAD, session=A, ledger_path=led,
                                       store_dir=sd, now_fn=now)
            assert mA1["status"] == "refused" and lg
            _service._run_spec = _ok
            mA2, hit, _ = submit_logged(SPEC, session=A, ledger_path=led,
                                        store_dir=sd, now_fn=now)
            assert mA2["status"] == "ok" and hit is False
            fp = mA2["design_fingerprint"]

            # session B: same design -> CACHE HIT (store semantics preserved
            # through the wrapper: byte-identical manifest, builder not re-run)
            calls = {"n": 0}
            def _ok_count(spec):
                calls["n"] += 1
                return _ok(spec)
            _service._run_spec = _ok_count
            mB, hitB, _ = submit_logged(SPEC, session=B, ledger_path=led,
                                        store_dir=sd, now_fn=now)
            assert hitB is True and calls["n"] == 0 and mB == mA2

            # ...B orders it (billing trigger) and later files a fit claim
            assert record_order(fp, session=B, order_ref="PO-7", price=42.0,
                                ledger_path=led, now_fn=now)
            assert record_fit_claim(fp, note="didn't fit", ledger_path=led,
                                    now_fn=now)
            assert record_order("", ledger_path=led) is False     # rejected, no event

            # session C: refused, never revised (NOT a conversion); plus an
            # anonymous ok with the DFM gate ON (oriented spec, real assess)
            _service._run_spec = _refused
            submit_logged(BAD, session=C, ledger_path=led, store_dir=sd, now_fn=now)
            _service._run_spec = _ok
            # NOTE: print_orientation is CATEGORICAL -- it must NOT move the
            # design fingerprint -- so vary the LOAD to get a distinct design.
            ospec = json.loads(json.dumps(SPEC))
            ospec["process"]["print_orientation"] = "shelf_on_bed"
            ospec["requirements"]["load_case"] = "moderate"
            assert ospec != SPEC
            mo, hito, _ = submit_logged(ospec, ledger_path=led, store_dir=sd,
                                        assess_dfm=True, now_fn=now)
            assert mo["process_capability"]["assessed"] is True and hito is False
            mo2, hito2, _ = submit_logged(ospec, ledger_path=led, store_dir=sd,
                                          assess_dfm=True, now_fn=now)
            assert hito2 is True and mo2 == mo    # dfm-bearing manifest cache-hits too

            # a hostile spec NEVER raises through the instrumented door
            mh, _, _ = submit_logged({"interfaces": "garbage"}, session=None,
                                     ledger_path=led, store_dir=sd, now_fn=now)
            assert mh["status"] == "error"

            # dirty ledger: garbage lines are skipped AND counted
            with open(led, "a", encoding="utf-8") as fh:
                fh.write("{not json\n")
                fh.write(json.dumps({"event": "weird"}) + "\n")

            m = funnel_metrics(led)
            assert m["corrupt_lines"] == 2
            assert m["submissions"]["total"] == 7
            assert m["submissions"]["ok"] == 4 and m["submissions"]["refused"] == 2
            assert m["submissions"]["error"] == 1
            assert m["submissions"]["cache_hits"] == 2
            assert m["sessions"] == {"seen": 3, "with_refusal": 2,
                                     "refusal_then_ok": 1}
            assert m["refusal_revision_conversion"] == 0.5          # A yes, C no
            assert m["distinct_ok_designs"] == 2                    # plain + dfm copy
            assert m["ordered_designs"] == 1
            assert m["quote_to_order_conversion"] == 0.5
            assert m["fit_claims_total"] == 1 and m["fit_claim_rate"] == 1.0
            assert m["dfm"] == {"assessed": 2, "passed": 2,
                                "failed_blockers_total": 0,
                                "failed_advisories_total": 0}

            # determinism + JSON-clean + dashboard renders the judgments
            assert m == funnel_metrics(led)
            json.loads(json.dumps(m))
            dash = render_dashboard(m)
            assert "refusal rate" in dash and "WATCH" in dash       # 1.0 claim rate
            assert "corrupt ledger line(s) skipped" in dash
            assert "PARTNER-side" in dash                           # honest denominator

            # an EMPTY pilot reports no-data, never fake-perfect zeros
            e = funnel_metrics(os.path.join(d, "missing.jsonl"))
            assert e["refusal_rate"] is None and e["fit_claim_rate"] is None
            assert "no data" in render_dashboard(e)

            # ledger write failure: logged=False, the SUBMISSION SURVIVES
            # (the ledger path IS a directory -> open() fails for any user,
            # including root, so this teeth-test can't be defeated by privilege)
            mf, _, lgf = submit_logged(SPEC, ledger_path=d,
                                       store_dir=sd, now_fn=now)
            assert mf["status"] == "ok" and lgf is False
    finally:
        _service._run_spec = orig

    print("pilot_log.py self-tests passed (ledger append-only; reader total over "
          "dirty input; store idempotency preserved through the wrapper).")
    print("  Funnel story checked: refusal->revision conversion 50%, cache hits "
          "logged, order + fit-claim recorded, hostile spec survives, write "
          "failure never breaks a submission.")
    print("  Dashboard judges against the strategy-doc §7 targets; empty data "
          "reads 'no data', not perfect. CONTAINER-VERIFIED; no real pilot data yet.")
