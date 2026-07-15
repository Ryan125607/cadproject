"""
catalog_cli.py  --  THE VIBE-EDIT DEMO.  Describe a need -> pick a base catalog
part -> type an edit -> watch it recompute, with reasons.

This is the human-facing demo entry point for the catalog-edit engine, same
role app.py plays for the original single-bracket demo -- NOT part of the
automated CI gate (like app.py/ai_spec.py, it's excluded from run_all_tests.py
because it's interactive / makes live network calls). Wires together, in
order: catalog.search_parts (pick a base SKU from English) -> catalog_pipeline
.run_family_spec (build + show it for real) -> edit_intent.emit_delta (an
English edit -> a validated spec delta) -> catalog_pipeline.edit_and_recompute
(apply it, rebuild, diff against the base) -> print the provenance diff.

Voice input: out of scope for today's build (no audio capture wired here),
but by design it changes nothing downstream -- a transcript of spoken words is
just TEXT, and every step below already starts from plain text. Wiring a
speech-to-text front end would feed this exact same `describe`/edit loop.

Run:  py -3.12 catalog_cli.py
Needs GEMINI_API_KEY for the free-text edit step (the search/pick step needs
no key -- catalog.search_parts is deterministic, no AI call).
"""

from __future__ import annotations

import sys

import catalog
import catalog_pipeline


def _print_header(text):
    print("\n" + "=" * 72)
    print(text)
    print("=" * 72)


def show_candidates(candidates):
    if not candidates:
        print("  (no matching parts -- try describing it differently)")
        return
    for i, c in enumerate(candidates, 1):
        print(f"  {i}. {c['sku']:<20} [{c['family']:<9}] {c['description']}")


def show_part(envelope):
    if envelope["status"] != "ok":
        print(f"  REFUSED/ERROR: {envelope.get('reason') or envelope.get('message')}")
        if envelope.get("unresolved"):
            print(f"    unresolved reasons: {envelope['unresolved']}")
        return
    print(f"  status: ok   volume {envelope['volume_mm3']} mm^3   "
          f"bbox {envelope['bbox_mm']} mm")
    print(f"  step: {envelope['step_path']}")
    if envelope.get("glb_path"):
        print(f"  glb (viewer): {envelope['glb_path']}")
    v = envelope.get("validation") or {}
    verdict = v.get("verdict", "?")
    print(f"  validation: {verdict}")
    print("  dimensions:")
    for d in envelope["driven_by"]:
        db = d["driven_by"]
        print(f"    {d['name']:32s} = {d['value']:8.2f} {d['unit']:<3s} "
              f"[{db['role']:<9s}] {db['explanation']}")


def show_diff(diff):
    if diff is None:
        print("  (no diff -- the edit didn't produce two buildable results to compare)")
        return
    print(f"  CHANGED ({len(diff['changed'])}):")
    for c in diff["changed"]:
        tag = "value+reason" if c["value_changed"] and c["reason_changed"] else (
            "value" if c["value_changed"] else "reason")
        print(f"    {c['name']:32s} {c['old_value']:8.2f} -> {c['new_value']:8.2f} "
              f"{c['unit']:<3s}  ({tag}; now: {c['new']['source_id']})")
    if diff["added"]:
        print(f"  ADDED ({len(diff['added'])}):")
        for a in diff["added"]:
            print(f"    {a['name']:32s} = {a['value']:8.2f} {a['unit']}")
    if diff["removed"]:
        print(f"  REMOVED ({len(diff['removed'])}):")
        for r in diff["removed"]:
            print(f"    {r['name']:32s} (was {r['value']:8.2f} {r['unit']})")
    print(f"  HELD, unchanged because its reason didn't change ({len(diff['held'])}):")
    for h in diff["held"]:
        print(f"    {h['name']:32s} = {h['value']:8.2f} {h['unit']}")


def edit_loop(sku, base_spec, family, reader):
    envelope = catalog_pipeline.run_family_spec(family, base_spec)
    _print_header(f"{sku} -- base part")
    show_part(envelope)
    current_spec = base_spec

    while True:
        print("\nDescribe the change you want (or 'done' to pick a different "
              "part, 'quit' to exit):")
        text = reader("> ")
        if text is None or text.strip().lower() in ("quit", "exit"):
            return "quit"
        if text.strip().lower() in ("done", "back"):
            return "done"
        if not text.strip():
            continue

        try:
            from edit_intent import emit_delta
            result = emit_delta(family, text)
        except Exception as e:
            print(f"  (couldn't reach the edit model: {e})")
            continue

        if not result["delta"]:
            print("  No recognized edit in that -- here's what this part's "
                  "editable fields are:")
            import registry
            for f in registry.get(family).editable_fields:
                choices = f" one of {list(f.choices)}" if f.kind == "choice" else \
                    f" a number in {f.unit}" + (f", stocked: {list(f.choices)}" if f.choices else "")
                print(f"    - {f.label}:{choices}")
            if result["rejected"]:
                print(f"  (rejected: {result['rejected']})")
            continue

        print(f"  interpreted edit ({len(result['delta'])} field(s)):")
        for path, value in result["delta"].items():
            print(f"    {path} = {value}")
        if result["rejected"]:
            print(f"  (not applied -- unrecognized: {result['rejected']})")

        outcome = catalog_pipeline.edit_and_recompute(family, current_spec, result["delta"])
        _print_header(f"{sku} -- recomputed")
        show_part(outcome["after"])
        if outcome["after"]["status"] == "ok":
            print("\n  provenance diff (base -> this edit):")
            show_diff(outcome["diff"])
            current_spec = outcome["after"]["spec"]
        else:
            print("  (edit refused -- the base part is UNCHANGED; try a different edit)")


def _stdin_reader(prompt):
    print(prompt, end="", flush=True)
    line = sys.stdin.readline()
    if not line:
        return None
    return line.rstrip("\n")


def main(reader=_stdin_reader):
    _print_header("cadproject catalog vibe-editor")
    print(f"{len(catalog.list_skus())} parts across {len(catalog.FAMILIES)} "
          f"families: {', '.join(catalog.FAMILIES)}")
    print("Describe the part you need ('list' for everything, 'quit' to exit):")

    while True:
        text = reader("\n> ")
        if text is None or text.strip().lower() in ("quit", "exit"):
            print("bye.")
            return
        if not text.strip():
            continue
        if text.strip().lower() == "list":
            candidates = [{"sku": s, **{k: v for k, v in catalog.sku_info(s).items()
                                       if k in ("family", "description")}}
                         for s in catalog.list_skus()]
        else:
            candidates = catalog.search_parts(text, limit=8)

        show_candidates(candidates)
        if not candidates:
            continue

        print("\nPick a base part [number] or 'back':")
        pick = reader("> ")
        if pick is None or pick.strip().lower() in ("quit", "exit"):
            print("bye.")
            return
        if pick.strip().lower() == "back":
            continue
        try:
            idx = int(pick.strip()) - 1
            if not (0 <= idx < len(candidates)):
                raise ValueError
        except ValueError:
            print("  not a valid choice.")
            continue

        sku = candidates[idx]["sku"]
        info = catalog.sku_info(sku)
        outcome = edit_loop(sku, info["spec"], info["family"], reader)
        if outcome == "quit":
            print("bye.")
            return
        # outcome == "done" -> loop back to the top-level search prompt


if __name__ == "__main__":
    main()
