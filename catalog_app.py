"""
catalog_app.py  --  THE VISUAL VIBE-EDIT DEMO (Gradio; catalog ingestion, 2026-07-14).

The visual counterpart to catalog_cli.py: a live 3D viewer of the current part
plus a running "active notes" sidebar that jots down every edit as it's
applied -- what changed, what it's now driven by, and what held constant. Same
role app.py plays for the original single-bracket demo, generalised across the
catalog's families. NOT part of the automated CI gate (interactive + a live
Gemini call on edit, same reason app.py/ai_spec.py are excluded).

Deliberately does NOT import app.py: app.py builds and holds its OWN Gradio
Blocks graph as an IMPORT-TIME side effect ("built at import so the UI graph
can be checked without launching"), so importing it here would silently
construct a second, unused demo. This file's formatting helpers are written
fresh in the same visual language (verdict / trace / diff panels), not
reimplementations of engineering logic -- they format dicts `catalog_pipeline`
already produced into markdown, nothing more.

"Real time" here means: the viewer and the notes panel update the moment you
submit a search or an edit (Gradio's request/response model) -- there is no
partial/streaming update mid-build, because a build itself is a single
atomic recompute (~0.1-0.5s), not a multi-step animation.

Run:  py -3.12 catalog_app.py
Needs GEMINI_API_KEY for the edit step (search/build need no key).
"""

from __future__ import annotations

import os
import getpass

import gradio as gr

import catalog
import catalog_pipeline
import registry

OUTDIR = catalog_pipeline.OUTDIR


# ---------------------------------------------------------------------------
# Formatters -- envelope/diff dicts -> markdown. Fresh, small, no engineering
# logic (all real logic already happened in catalog_pipeline); styled after
# app.py's panels but not imported from it (see module docstring).
# ---------------------------------------------------------------------------
def _esc(s):
    return str(s).replace("|", "\\|")


def _catalog_verdict_md(sku, env):
    status = env["status"]
    if status == "ok":
        passed = env["validation_passed"]
        badge = {"PASS": "PASS", True: "PASS", False: "FAIL", None: "not checked"}.get(
            env["validation"].get("verdict", passed) if isinstance(env["validation"], dict) else passed,
            "not checked")
        vol = env["volume_mm3"]
        bbox = " x ".join(f"{d:.1f}" for d in env["bbox_mm"])
        return (f"**{sku}**  -  built. Validation: **{badge}**  \n"
                f"volume {vol:.1f} mm^3  -  bbox {bbox} mm  \n"
                f"`{env['step_path']}`")
    if status == "refused":
        lines = [f"**{sku}**  -  refused. Nothing was rebuilt; the geometry above is unchanged.",
                "", f"_{env.get('reason')}_"]
        if env.get("unresolved"):
            lines.append("")
            for kind, ref in env["unresolved"]:
                lines.append(f"- `{kind}` -> **{ref}**")
        return "\n".join(lines)
    return f"**Something broke (not a refusal).**\n\n```\n{env.get('message')}\n```"


def _catalog_trace_md(env):
    if env.get("status") != "ok":
        return "_No geometry to trace._"
    rows = ["| value | role | because |", "|---|---|---|"]
    for d in env["driven_by"]:
        db = d["driven_by"]
        because = _esc(db["explanation"])
        if db["bound_by"]:
            because += f"<br>*(halted by: {_esc(db['bound_by'])})*"
        role = f"**{db['role']}**" if db["role"] == "optimized" else f"_{db['role']}_"
        rows.append(f"| **{_esc(d['name'])}** = {d['value']:.2f} {d['unit']} | {role} | {because} |")
    return "\n".join(rows)


def _diff_entry_md(edit_text, outcome):
    """One "active notes" log entry for a single applied (or refused) edit."""
    after = outcome["after"]
    if after["status"] != "ok":
        return (f"### X \"{edit_text}\"\n"
                f"**Refused  -  kept the previous part.**  \n_{after.get('reason')}_")

    diff = outcome["diff"]
    parts = [f"### OK \"{edit_text}\""]
    if outcome["delta"]:
        edits = ", ".join(f"`{p}` -> **{v}**" for p, v in outcome["delta"].items())
        parts.append(f"_interpreted as:_ {edits}")
    if diff and diff["changed"]:
        rows = ["| value | was -> now | reason |", "|---|---|---|"]
        for c in diff["changed"]:
            val = f"{c['old_value']:.2f} -> **{c['new_value']:.2f}** {_esc(c['unit'])}"
            reason = f"{_esc(c['old']['source_id'])} -> **{_esc(c['new']['source_id'])}**" \
                if c["reason_changed"] else _esc(c["new"]["source_id"])
            rows.append(f"| `{_esc(c['name'])}` | {val} | {reason} |")
        parts.append("\n".join(rows))
    if diff and diff["held"]:
        names = ", ".join(f"`{_esc(h['name'])}`" for h in diff["held"])
        parts.append(f"_held constant:_ {names}")
    return "\n\n".join(parts)


def _model_path(env):
    if env.get("status") != "ok":
        return None
    return env.get("glb_path") or env.get("stl_path")


def _editable_fields_help(family):
    t = registry.get(family)
    lines = ["_No recognized edit in that  -  this part's editable fields are:_", ""]
    for f in t.editable_fields:
        if f.kind == "choice":
            lines.append(f"- **{f.label}**: one of {list(f.choices)}")
        else:
            extra = f", stocked: {list(f.choices)}" if f.choices else ""
            lines.append(f"- **{f.label}**: a number in {f.unit or '?'}" + extra)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Handlers.
# ---------------------------------------------------------------------------
def do_search(need_text):
    if not need_text or not need_text.strip():
        return gr.update(choices=[], value=None), "_Describe what you need above._"
    results = catalog.search_parts(need_text, limit=8)
    if not results:
        return gr.update(choices=[], value=None), \
            "_No matching parts  -  try describing it differently._"
    labels = [f"{r['sku']}  -  {r['description']}" for r in results]
    return gr.update(choices=labels, value=labels[0]), \
        f"_{len(results)} candidate(s). Pick one and click **Build**._"


def do_pick(label):
    if not label:
        return (None, "_Search and pick a part first._", "", "", None, None, None, [])
    sku = label.split("  -  ", 1)[0]
    info = catalog.sku_info(sku)
    env = catalog_pipeline.run_family_spec(info["family"], info["spec"])
    model_path = _model_path(env)
    verdict = _catalog_verdict_md(sku, env)
    trace = _catalog_trace_md(env)
    notes = f"### Loaded **{sku}**\nBase part built. Describe a change below to start editing."
    spec = env.get("spec") if env["status"] == "ok" else info["spec"]
    dtrace = env.get("driven_by") if env["status"] == "ok" else None
    return (model_path, verdict, trace, notes, spec, info["family"], dtrace, [notes])


def do_edit(edit_text, spec, family, log):
    log = log or []
    if not family or spec is None:
        msg = "_Pick and build a base part first._"
        return (gr.update(), gr.update(), gr.update(), "\n\n---\n\n".join([msg] + log),
                spec, family, gr.update(), log)
    if not edit_text or not edit_text.strip():
        return (gr.update(), gr.update(), gr.update(), "\n\n---\n\n".join(log),
                spec, family, gr.update(), log)

    try:
        from edit_intent import emit_delta
        result = emit_delta(family, edit_text)
    except Exception as e:
        msg = f"### X \"{edit_text}\"\n_couldn't reach the edit model: {e}_"
        new_log = [msg] + log
        return (gr.update(), gr.update(), gr.update(), "\n\n---\n\n".join(new_log),
                spec, family, gr.update(), new_log)

    if not result["delta"]:
        msg = f"### ? \"{edit_text}\"\n{_editable_fields_help(family)}"
        new_log = [msg] + log
        return (gr.update(), gr.update(), gr.update(), "\n\n---\n\n".join(new_log),
                spec, family, gr.update(), new_log)

    outcome = catalog_pipeline.edit_and_recompute(family, spec, result["delta"])
    entry = _diff_entry_md(edit_text, outcome)
    new_log = [entry] + log
    notes_md = "\n\n---\n\n".join(new_log)

    after = outcome["after"]
    if after["status"] != "ok":
        # kept previous -- viewer/trace/spec/state all stay put
        return (gr.update(), gr.update(), gr.update(), notes_md,
                spec, family, gr.update(), new_log)

    model_path = _model_path(after)
    verdict = _catalog_verdict_md(f"{family} (edited)", after)
    trace = _catalog_trace_md(after)
    return (model_path, verdict, trace, notes_md,
            after["spec"], family, after["driven_by"], new_log)


# ---------------------------------------------------------------------------
# Layout.
# ---------------------------------------------------------------------------
INTRO = (
    "# Catalog vibe-editor\n"
    "Describe what you need, pick a real catalog part, then describe a change "
    "and watch it recompute  -  the viewer and the notes panel on the right "
    "update the moment you apply an edit. No AI in the search step "
    "(deterministic keyword match over the real catalog); the edit step uses "
    "Gemini to transcribe your words into a validated field change  -  never a "
    "geometry value."
)

SEARCH_EXAMPLES = [
    "I need to mount a nema 17 motor",
    "m5 bolt",
    "a plate to mount my monitor, vesa 100",
]


def build_catalog_demo():
    with gr.Blocks(title="Catalog Vibe-Editor") as demo:
        gr.Markdown(INTRO)

        spec_state = gr.State(None)
        family_state = gr.State(None)
        trace_state = gr.State(None)
        log_state = gr.State([])

        with gr.Row():
            need = gr.Textbox(label="Describe the part you need", scale=4,
                              placeholder="e.g. I need to mount a nema 17 motor")
            search_btn = gr.Button("Search", scale=1)
        gr.Examples(examples=SEARCH_EXAMPLES, inputs=need, label="Try one")

        with gr.Row():
            candidates = gr.Radio(choices=[], label="Candidates", scale=4)
            pick_btn = gr.Button("Build this part", variant="primary", scale=1)
        search_status = gr.Markdown()

        with gr.Row():
            with gr.Column(scale=6):
                model = gr.Model3D(label="Live geometry", clear_color=[0, 0, 0, 0], height=420)
                verdict = gr.Markdown()
                with gr.Accordion("Full dimension trace", open=False):
                    trace_panel = gr.Markdown()
            with gr.Column(scale=4):
                gr.Markdown("### Active notes  -  what's changing, and why")
                edit_box = gr.Textbox(label="Describe a change",
                                      placeholder="e.g. switch to NEMA23 and use aluminum")
                edit_btn = gr.Button("Apply edit", variant="primary")
                notes_panel = gr.Markdown("_Pick and build a base part above to start._")

        search_btn.click(do_search, inputs=need, outputs=[candidates, search_status])
        need.submit(do_search, inputs=need, outputs=[candidates, search_status])
        pick_btn.click(do_pick, inputs=candidates,
                       outputs=[model, verdict, trace_panel, notes_panel,
                                spec_state, family_state, trace_state, log_state])
        edit_btn.click(do_edit, inputs=[edit_box, spec_state, family_state, log_state],
                       outputs=[model, verdict, trace_panel, notes_panel,
                                spec_state, family_state, trace_state, log_state])
        edit_box.submit(do_edit, inputs=[edit_box, spec_state, family_state, log_state],
                        outputs=[model, verdict, trace_panel, notes_panel,
                                 spec_state, family_state, trace_state, log_state])
    return demo


demo = build_catalog_demo()   # built at import so the graph can be checked without launching


def _ensure_gemini_key():
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return
    print("No GEMINI_API_KEY found in this shell -- search/build still work with "
          "no key; the edit step needs one.")
    print("Paste your free key from https://aistudio.google.com/apikey "
          "and press Enter (or press Enter alone to skip for now).")
    key = getpass.getpass("GEMINI_API_KEY: ").strip()
    if key:
        os.environ["GEMINI_API_KEY"] = key   # this process only; not persisted


if __name__ == "__main__":
    _ensure_gemini_key()
    os.makedirs(OUTDIR, exist_ok=True)
    demo.launch(theme=gr.themes.Soft(), inbrowser=True,
               allowed_paths=[os.path.abspath(OUTDIR)])
