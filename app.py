"""
app.py  --  Day 6 wrapper + Day 7 live-recompute  (bible sections 4, 6-7).

Day 6 (kept):  plain-English intent -> pipeline.run() -> 3D part + the WHY beside it.
Day 7 (new):   after a build, change a REASON (a dropdown: standard / material /
               process / load) and hit Recompute. pipeline.run_spec() reruns
               resolve -> build -> validate with NO AI in the loop, and the diff
               panel shows which numbers moved, which HELD CONSTANT (because their
               reason didn't change), and why. Bible section 4, mic-drop #1.

Why the recompute does NOT re-call the AI: the reasons are edited structurally,
so the new geometry is a pure, deterministic CONSEQUENCE of the reasons -- which
is exactly the property a sceptical engineer tests ("did the bolt circle widen
because of NEMA23, or because your model redrew it?"). The AI's whole job was the
ONE-TIME translation of English into the first spec.

Run:   py -3.12 app.py
Needs GEMINI_API_KEY in the environment for the initial English build only;
the recompute needs no key (no network at all).
"""

import os
import copy
import getpass
from functools import partial
import gradio as gr

import pipeline
# The dropdown choices ARE what the system actually knows -- read straight from
# the rules tables so a new NEMA size added to rules.py shows up here for free.
from rules import NEMA, PROCESS_MATERIAL

STANDARDS = sorted(NEMA)                                      # ['NEMA17', 'NEMA23']
METHODS   = sorted({m for (m, _mat) in PROCESS_MATERIAL})    # ['CNC', 'FDM']
MATERIALS = sorted({mat for (_m, mat) in PROCESS_MATERIAL})  # ['PLA', 'aluminium']
LOADS     = ["light", "moderate", "heavy"]                   # natural order, not sorted


# ---------------------------------------------------------------------------
# Day-9 formatter: the section-3.7 geometric conflict report -> a costed trade
# space. Shared by every refusal surface (first build, recompute, scenario) so
# an infeasible part always reads the same: localized clash + ways out.
# ---------------------------------------------------------------------------
def _conflict_block_md(conflict):
    if not conflict:
        return ""
    a, b = conflict["between"]
    lines = [
        "",
        f"**The clash (`{a}` ✕ `{b}`):** needs **{conflict['required_min_mm']:.1f} mm** "
        f"but only **{conflict['stated_max_mm']:.0f} mm** is allowed "
        f"({conflict['quantity'].replace('_mm','')}).",
        "",
        "**Ways out — each traced to the reason it changes:**",
    ]
    for r in conflict.get("resolutions", []):
        if r.get("relax"):
            lines.append(f"- **Relax `{r['relax']}`** to {r['to']} — _{r['cost']}_")
        elif r.get("change"):
            lines.append(f"- **Change `{r['change']}` → {r['to']}** — _{r['cost']}_")
        elif r.get("note"):
            lines.append(f"- _{r['note']}_")
    lines.append("")
    lines.append("_No generation tool can tell you this: it localizes the clash to "
                 "the two reasons and prices each way out, instead of quietly "
                 "shipping a part that doesn't fit._")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Day-6 formatters (unchanged shape): envelope dict -> the strings the panels show.
# ---------------------------------------------------------------------------
def _verdict_md(result):
    """The headline line: what happened, in one honest sentence."""
    status = result["status"]
    if status == "ok":
        passed = result["validation_passed"]
        badge = "PASS ✅" if passed else "FAIL ❌"
        vol = result["volume_mm3"]
        bbox = " × ".join(f"{d:.1f}" for d in result["bbox_mm"])
        head = (f"**Built.** Independent validation: **{badge}**  \n"
                f"volume {vol:.1f} mm³ · bounding box {bbox} mm")
        if not passed:
            head += ("  \n\n_The part built but failed its own re-derived checks "
                     "— see the validation detail below._")
        return head
    if status == "refused":
        lines = ["**Refused — and that's the point.** The system won't invent a "
                 "number it has no reason for.", "", f"_{result['reason']}_"]
        if result["unresolved"]:
            lines.append("")
            lines.append("Reasons it could not honour:")
            for kind, ref in result["unresolved"]:
                lines.append(f"- `{kind}` → **{ref}**")
        if result.get("conflict"):
            lines.append(_conflict_block_md(result["conflict"]))
        return "\n".join(lines)
    # error
    return f"**Something broke (not a refusal).**\n\n```\n{result['message']}\n```"


def _trace_md(result):
    """The mic-drop panel: every number, and WHY it is what it is."""
    if result["status"] != "ok":
        return ("_No geometry to trace — nothing was built. Every value in this "
                "system exists only because of a stated reason, so when the "
                "reasons don't add up, there are no numbers to show._")
    def esc(s):                                 # a stray '|' would shatter the table
        return str(s).replace("|", "\\|")
    rows = ["| value | role | because |", "|---|---|---|"]
    for d in result["driven_by"]:
        db = d["driven_by"]
        because = esc(db["explanation"])
        if db["bound_by"]:                      # the optimize case (Day 5+)
            because += f"<br>*(halted by: {esc(db['bound_by'])})*"
        # the one optimized value is the spine's behavior #3 -- let it stand out
        role = f"**{db['role']}**" if db["role"] == "optimized" else f"_{db['role']}_"
        rows.append(f"| **{esc(d['name'])}** = {d['value']:.2f} {d['unit']} "
                    f"| {role} | {because} |")
    return "\n".join(rows)


def _spec_json(result):
    """What the AI actually emitted — useful for engineers probing the demo."""
    return result.get("spec")


def _checks_json(result):
    if result["status"] == "ok":
        return result["validation"]
    return {"status": result["status"]}


# ---------------------------------------------------------------------------
# Day-7 formatter: the diff -> the changed / held / added / removed panel.
# ---------------------------------------------------------------------------
def _diff_md(diff):
    """diff dict (from pipeline.diff_traces) -> the live-recompute story."""
    if diff is None:
        return ("_Build once, then change a reason above and hit **Recompute**. "
                "Every number is a consequence of a reason — so when a reason "
                "moves, you'll see exactly which numbers follow, and which stay "
                "put because their reason didn't._")

    def esc(s):
        return str(s).replace("|", "\\|")

    parts = []
    if diff["changed"]:
        rows = ["| value | was → now | reason: was → now |", "|---|---|---|"]
        for c in diff["changed"]:
            if c["value_changed"]:
                val = f"{c['old_value']:.2f} → **{c['new_value']:.2f}** {esc(c['unit'])}"
            else:
                val = f"{c['new_value']:.2f} {esc(c['unit'])} _(same number)_"
            if c["reason_changed"]:
                reason = f"{esc(c['old']['source_id'])} → **{esc(c['new']['source_id'])}**"
            else:
                reason = esc(c["new"]["source_id"])
            # Spotlight the optimize mic-drop: a value that turned from a lookup
            # into an objective-driven, stress-bound number names what stopped it.
            old_role, new_role = c["old"]["role"], c["new"]["role"]
            if new_role == "optimized" and old_role != "optimized":
                reason += (f"<br>↳ _now **optimized** — halted by "
                           f"{esc(c['new']['bound_by'])}_")
            elif old_role == "optimized" and new_role != "optimized":
                reason += f"<br>↳ _no longer stress-bound (now {esc(new_role)})_"
            rows.append(f"| `{esc(c['name'])}` | {val} | {reason} |")
        parts.append("**Changed — these followed the reason you edited:**\n\n"
                     + "\n".join(rows))

    if diff["held"]:
        names = ", ".join(f"`{esc(h['name'])}`" for h in diff["held"])
        parts.append("**Held constant — their reasons didn't change, so neither "
                     f"did they:**  \n{names}")

    if diff["added"]:
        names = ", ".join(f"`{esc(a['name'])}`" for a in diff["added"])
        parts.append(f"**New — the changed reasons introduced these:** {names}")

    if diff["removed"]:
        names = ", ".join(f"`{esc(r['name'])}`" for r in diff["removed"])
        parts.append(f"**Gone — no longer implied by the reasons:** {names}")

    return "\n\n".join(parts) if parts else \
        "_No change — the edited reason resolved to the same numbers._"


def _kept_previous_md(result):
    """Shown when a RECOMPUTE refuses or errors. We deliberately leave the
    previous part on screen rather than blanking it (a blank viewer reads as
    'it broke' in a live demo), so the verdict has to say that out loud and then
    explain why the new combination didn't take."""
    if result["status"] == "refused":
        head = ("**Kept your previous part.** The edited combination **refused**, "
                "so nothing was rebuilt — the geometry above is unchanged. "
                "(Declining to invent a number it has no reason for is the feature, "
                "not a failure.)")
        body = [f"_{result['reason']}_"]
        if result["unresolved"]:
            body += ["", "Reasons it could not honour:"]
            for kind, ref in result["unresolved"]:
                body.append(f"- `{kind}` → **{ref}**")
        if result.get("conflict"):
            body.append(_conflict_block_md(result["conflict"]))
        return head + "\n\n" + "\n".join(body)
    # error (genuinely broke, not a refusal)
    return ("**Kept your previous part.** Something broke during the recompute "
            "(not a refusal), so the geometry above is unchanged.\n\n"
            f"```\n{result['message']}\n```")


# ---------------------------------------------------------------------------
# Small helpers shared by both callbacks.
# ---------------------------------------------------------------------------
def _reasons_of(spec):
    """Pull (standard, material, method, load) out of a spec to seed the
    dropdowns after a build, so they mirror what was actually built."""
    std = None
    for iface in (spec or {}).get("interfaces", []):
        if iface.get("standard"):
            std = iface["standard"]
            break
    proc = (spec or {}).get("process", {})
    reqs = (spec or {}).get("requirements", {})
    return std, proc.get("material"), proc.get("method"), reqs.get("load_case")


def _dd(value, choices):
    """Set a dropdown to `value` iff it's a known choice; otherwise leave it
    untouched. (A refused 'NEMA34' isn't in STANDARDS — don't break the widget.)"""
    return gr.update(value=value) if value in choices else gr.update()


def _files_and_model(result):
    if result["status"] == "ok":
        # STEP first (the real deliverable); GLB drives the viewer, STL fallback.
        files = [result["step_path"], result["stl_path"]]
        model = result.get("glb_path") or result["stl_path"]
        return files, model
    return None, None


def _apply_reasons(spec, standard, material, method, load):
    """Mutate a COPY of the spec with the edited reasons. Categorical reason-edits
    only — never a dimension — so the prime invariant holds and the AI's one-time
    classification (hardness, canonical ids) stays valid without a re-emit."""
    spec = copy.deepcopy(spec)
    for iface in spec.get("interfaces", []):
        if iface.get("standard") is not None:      # the motor face carries the standard
            iface["standard"] = standard
            break
    spec.setdefault("process", {})
    spec["process"]["material"] = material
    spec["process"]["method"] = method
    spec.setdefault("requirements", {})
    spec["requirements"]["load_case"] = load
    return spec


# ---------------------------------------------------------------------------
# Callback 1 (Day 6): English intent -> first build. Also seeds the dropdowns
# and the prev-trace state that Day-7's recompute will diff against.
# ---------------------------------------------------------------------------
def on_build(intent_text):
    if not intent_text or not intent_text.strip():
        empty = {"status": "error", "message": "Describe a part first."}
        return (None, _verdict_md(empty), _trace_md(empty), None,
                _checks_json(empty), None, _diff_md(None), None, None,
                gr.update(), gr.update(), gr.update(), gr.update())

    result = pipeline.run(intent_text)
    files, model = _files_and_model(result)
    spec = result.get("spec")
    # Seed the diff baseline: the first successful build is what the NEXT
    # recompute diffs against. (No diff is shown now — there's nothing prior.)
    prev_db = result["driven_by"] if result["status"] == "ok" else None
    std, mat, method, load = _reasons_of(spec)

    return (model,
            _verdict_md(result),
            _trace_md(result),
            files,
            _checks_json(result),
            _spec_json(result),
            _diff_md(None),                 # first build: prompt, not a diff
            spec,                           # spec_state
            prev_db,                        # prev_db state
            _dd(std, STANDARDS),            # mirror the built reasons into the dropdowns
            _dd(mat, MATERIALS),
            _dd(method, METHODS),
            _dd(load, LOADS))


# ---------------------------------------------------------------------------
# Callback 2 (Day 7): change a reason -> recompute, NO AI. Diffs against the
# last successful build and shows what moved / what held.
# ---------------------------------------------------------------------------
def on_recompute(spec_state, prev_db, standard, material, method, load):
    if not spec_state:
        err = {"status": "error",
               "message": "Build from an intent first, then edit a reason and recompute."}
        return (None, _verdict_md(err), _trace_md(err), None,
                _checks_json(err), None, _diff_md(None), spec_state, prev_db)

    new_spec = _apply_reasons(spec_state, standard, material, method, load)
    result = pipeline.run_spec(new_spec)        # <-- the whole point: no AI here

    if result["status"] != "ok":
        # Don't blank the viewer. Leave the part that's already on screen (its
        # trace and exports too) exactly as it is -- gr.update() means "no change
        # to this component" -- and only swap the verdict + diff note to explain.
        # State is returned unchanged, so the on-screen part stays the diff
        # baseline: the user can keep editing reasons against the part they see.
        note = ("_No change applied — the new combination refused, so the part on "
                "screen, its trace, and its exports are all left exactly as they were._")
        return (gr.update(),                    # model: keep
                _kept_previous_md(result),      # verdict: explain
                gr.update(),                    # trace: keep
                gr.update(),                    # files: keep
                gr.update(),                    # checks: keep
                gr.update(),                    # spec_view: keep
                note,                           # diff: short note
                spec_state,                     # keep the last-good spec
                prev_db)                        # keep the last-good baseline

    # success: rebuild, and diff against the last successful build
    files, model = _files_and_model(result)
    new_db = result["driven_by"]
    diff = pipeline.diff_traces(prev_db, new_db) if prev_db else None
    return (model,
            _verdict_md(result),
            _trace_md(result),
            files,
            _checks_json(result),
            _spec_json(result),
            _diff_md(diff),
            result.get("spec") or new_spec,     # spec_state advances with the edit
            new_db)                             # advance the baseline (changes chain)


# ---------------------------------------------------------------------------
# Day-8 SCRIPTED SCENARIOS: three one-click, NO-AI demo moments -- one per spine
# behavior (bible section 3.8). Each stages a pre-baked, dimension-free spec
# straight through run_spec (no network, so the free-tier 503 can never spoil a
# live demo), seeds the diff baseline, positions the dropdowns, and tells the
# presenter the single edit that lands the mic-drop. The specs carry only
# REASONS -- no number is typed, the prime invariant holds.
# ---------------------------------------------------------------------------
def _scn_spec(standard, fastener, count, spacing, method, material, load,
              envelope=None):
    spec = {
        "part": "motor_mount_bracket",
        "requirements": {"function": "mount motor to wall",
                         "load_case": load, "safety_factor": 2.0},
        "interfaces": [
            {"id": "motor_face", "standard": standard, "hardness": "fixed"},
            {"id": "wall_face", "fastener": fastener, "count": count,
             "spacing_mm": spacing, "hardness": "required"},
        ],
        "process": {"method": method, "material": material},
    }
    if envelope is not None:
        spec["envelope"] = envelope
    return spec

# Baselines the presenter builds, then makes ONE edit on. The captions name that
# edit. Scenario 3 is itself the refusal (an un-encoded standard), shown directly.
SCENARIOS = {
    "cascade": {
        "spec": _scn_spec("NEMA23", "M4", 2, 30, "CNC", "aluminium", "light"),
        "caption": ("**Scenario ① — the recompute cascade (DERIVE).** Built a "
                    "NEMA23 / aluminium / CNC / light part. Now set **Motor "
                    "standard → NEMA17** and hit **Recompute**: five motor-face "
                    "numbers follow the standard, and the whole wall face HELDs "
                    "— its reasons didn't move."),
    },
    "optimize": {
        "spec": _scn_spec("NEMA17", "M4", 2, 30, "FDM", "PLA", "light"),
        "caption": ("**Scenario ② — optimize-within-reason (OPTIMIZE).** Built a "
                    "NEMA17 / PLA / light part; the wall sits at the 3.0 mm "
                    "print floor (a *derived* lookup — stress has margin). Now "
                    "set **Load case → heavy** and hit **Recompute**: the wall "
                    "climbs to ~4.90 mm and turns **optimized** — *thinnest that "
                    "keeps bending stress under yield/SF* — while the floor it "
                    "left behind HELDs at 3.0 mm."),
    },
    "refuse": {
        # A real part is built FIRST so the viewer isn't blank (a blank viewer
        # reads as "it broke" in a live demo -- the Day-7 recompute-refusal
        # lesson). Then the impossible ask (an un-encoded NEMA34) is declined,
        # and the good part is KEPT on screen, exactly like a refused recompute.
        "build": _scn_spec("NEMA17", "M4", 2, 30, "FDM", "PLA", "light"),
        "refuse_spec": _scn_spec("NEMA34", "M5", 4, 40, "CNC", "aluminium", "heavy"),
        "caption": ("**Scenario ③ — the honest refusal (REFUSE).** A working "
                    "NEMA17 part is on screen. The system was then asked for a "
                    "**NEMA34** — a motor standard it hasn't encoded — and it "
                    "**declined**, naming exactly what it can't honour "
                    "(`interface_standard → NEMA34`) instead of guessing a bolt "
                    "pattern. The part you see is untouched: a refusal protects "
                    "the last good part, it never blanks the screen. Encode "
                    "NEMA34 in `rules.py` and the very same request would build "
                    "— the system refuses what it doesn't know, not what's hard."),
    },
    "conflict": {
        # The section-3.7 geometric refusal: a part that builds FINE on its own
        # becomes infeasible the moment a too-small envelope is stated. A real
        # part is built first (NEMA23, ~67mm wide) so the viewer isn't blank;
        # then the same motor is asked to fit a 50mm space and the system
        # declines, localizing the clash and PRICING both ways out. The good
        # part is KEPT on screen, exactly like the recompute-refusal UX.
        "build": _scn_spec("NEMA23", "M4", 2, 30, "CNC", "aluminium", "light"),
        "conflict_spec": _scn_spec("NEMA23", "M4", 2, 30, "CNC", "aluminium",
                                   "light", envelope={"max_width_mm": 50}),
        "caption": ("**Scenario ④ — the geometric conflict (REFUSE, by "
                    "arithmetic).** The NEMA23 part on screen is ~67 mm wide. "
                    "Tell the system it must fit a **50 mm-wide space** and it "
                    "**declines before touching the CAD kernel** — the footprint "
                    "a NEMA23 forces (67.1 mm) simply can't fit 50 mm. It "
                    "localizes the clash to the two reasons (`NEMA23` ✕ "
                    "`envelope`) and prices both ways out: **downsize to NEMA17** "
                    "(43 mm fits, less torque) or **widen the space** to ≥67.1 "
                    "mm. The part you see is untouched — a refusal protects the "
                    "last good part."),
    },
}


def _scenario_refusal_md(refused):
    """Verdict for scenario 3: the refusal, localized, with the part-kept framing."""
    head = ("**Refused — and that's the point.** A working part is on screen; the "
            "system was asked for a **NEMA34**, a standard it hasn't encoded, and "
            "declined rather than guess a bolt pattern. The part you see is unchanged.")
    body = [f"_{refused['reason']}_"]
    if refused.get("unresolved"):
        body += ["", "Reasons it could not honour:"]
        for kind, ref in refused["unresolved"]:
            body.append(f"- `{kind}` → **{ref}**")
    return head + "\n\n" + "\n".join(body)


def _stage_refusal(scn):
    """Build a good baseline, then decline the impossible ask while KEEPING that
    part on screen (the endorsed Day-7 'don't blank the viewer' behavior). Returns
    on_build's 13-output shape."""
    good = copy.deepcopy(scn["build"])
    gres = pipeline.run_spec(good)                 # the part that stays visible
    files, model = _files_and_model(gres)
    refused = pipeline.run_spec(copy.deepcopy(scn["refuse_spec"]))  # the declined ask
    std, mat, method, load = _reasons_of(good)
    return (model,                                 # keep the good part visible
            _scenario_refusal_md(refused),         # verdict: the localized refusal
            _trace_md(gres),                       # the good part's full trace
            files,
            _checks_json(gres),
            _spec_json(gres),
            scn["caption"],                        # diff panel: the scenario story
            good,                                  # spec_state = the good part (edit on)
            gres["driven_by"],                     # diff baseline (recompute chains)
            _dd(std, STANDARDS), _dd(mat, MATERIALS),
            _dd(method, METHODS), _dd(load, LOADS))


def _scenario_conflict_md(refused):
    """Verdict for scenario 4: the geometric refusal, localized + costed, with the
    part-kept framing. Reuses the shared section-3.7 renderer."""
    head = ("**Refused — by arithmetic, before the kernel.** A working part is on "
            "screen; it was then asked to fit a space too small for the footprint "
            "its motor standard forces, and the system declined rather than ship a "
            "part that doesn't fit. The part you see is unchanged.")
    body = [f"_{refused['reason']}_"]
    if refused.get("conflict"):
        body.append(_conflict_block_md(refused["conflict"]))
    return head + "\n\n" + "\n".join(body)


def _stage_conflict(scn):
    """Build a good baseline, then decline the same part inside a too-small stated
    envelope while KEEPING the good part on screen (the endorsed 'don't blank the
    viewer' behavior). Returns on_build's 13-output shape."""
    good = copy.deepcopy(scn["build"])
    gres = pipeline.run_spec(good)                 # the part that stays visible
    files, model = _files_and_model(gres)
    refused = pipeline.run_spec(copy.deepcopy(scn["conflict_spec"]))  # the infeasible ask
    std, mat, method, load = _reasons_of(good)
    return (model,                                 # keep the good part visible
            _scenario_conflict_md(refused),        # verdict: the localized, costed clash
            _trace_md(gres),                       # the good part's full trace
            files,
            _checks_json(gres),
            _spec_json(gres),
            scn["caption"],                        # diff panel: the scenario story
            good,                                  # spec_state = the good part (edit on)
            gres["driven_by"],                     # diff baseline (recompute chains)
            _dd(std, STANDARDS), _dd(mat, MATERIALS),
            _dd(method, METHODS), _dd(load, LOADS))


def stage_scenario(which):
    """Stage a canned scenario with NO AI and return on_build's 13-output tuple
    (so it shares that output wiring). For 1 and 2 this builds a baseline and the
    caption names the one edit to make next; 3 builds a part then declines an
    un-encoded standard, keeping the part on screen; 4 builds a part then declines
    a too-small envelope, keeping the part on screen."""
    scn = SCENARIOS[which]
    if which == "refuse":
        return _stage_refusal(scn)
    if which == "conflict":
        return _stage_conflict(scn)
    spec = copy.deepcopy(scn["spec"])
    result = pipeline.run_spec(spec)               # <-- no network, no key
    files, model = _files_and_model(result)
    std, mat, method, load = _reasons_of(spec)
    return (model,
            _verdict_md(result),
            _trace_md(result),
            files,
            _checks_json(result),
            _spec_json(result),
            scn["caption"],                        # diff panel: the scripted next step
            spec,                                  # spec_state baseline
            result["driven_by"],                   # diff baseline
            _dd(std, STANDARDS),                    # position the dropdowns at the baseline
            _dd(mat, MATERIALS),
            _dd(method, METHODS),
            _dd(load, LOADS))


# ---------------------------------------------------------------------------
# The layout.
# ---------------------------------------------------------------------------
EXAMPLES = [
    # (1) Fully stated -> resolves and builds (the happy path; recompute from here).
    ["i need to bolt a nema 23 stepper onto an aluminium plate, two m4 bolts "
     "30mm apart hold it to the wall, light duty, and i'm machining it"],
    # (2) Multi-bolt face, no spacing stated -> the refusal: won't invent a mating fact.
    ["3d print me a bracket in PLA to hang a nema 17 motor off a wall with a "
     "couple of M3 screws, nothing heavy"],
    # (3) Un-encoded standard -> the other refusal: transcribed faithfully, declined.
    ["mount a nema 34 motor, heavy load, machined from aluminium, four M5 bolts "
     "to the frame"],
]

INTRO = (
    "# Reason-Driven CAD\n"
    "Type what you want to mount, in plain English. The system never stores a "
    "dimension — it records your **reasons** (a standard, a material, a load) "
    "and *computes* every number as a consequence. Then **change a reason** and "
    "recompute: the part changes, because the numbers were never typed in.\n\n"
    "Three things it can do, each tracing every number to its reason: **derive** "
    "(a standard fixes the bolt pattern), **optimize-within-reason** (a heavier "
    "load thins the wall no further than the stress limit allows), and **refuse** "
    "(it declines to invent a number it has no reason for — the feature, not a "
    "bug). The one-click **scripted scenarios** below run each, with no AI in the "
    "loop."
)

SCENARIOS_INTRO = (
    "One click stages each scenario from a pre-baked spec — **no AI is called**, "
    "so nothing depends on the network. Click one, then make the single reason "
    "edit it names and hit **Recompute** to land the moment."
)

RECOMPUTE_INTRO = (
    "Edit any reason and recompute. **The AI is not called** — the new geometry "
    "is a pure consequence of the reasons, so you can see exactly which numbers "
    "moved and which held constant because their reason didn't."
)


def build_demo():
    with gr.Blocks(title="Reason-Driven CAD") as demo:
        gr.Markdown(INTRO)

        # Day-7 state: the spec currently on screen, and the trace of the last
        # successful build (the diff baseline). Both survive across clicks.
        spec_state = gr.State(None)
        prev_db = gr.State(None)

        with gr.Row():
            with gr.Column(scale=5):
                intent = gr.Textbox(
                    label="Describe the part",
                    placeholder="e.g. mount a NEMA17 stepper to a wall with two M4 bolts 30mm apart, 3D printed in PLA, light load",
                    lines=3,
                    value=EXAMPLES[0][0],
                )
                build_btn = gr.Button("Build from reasons", variant="primary")
                gr.Examples(examples=EXAMPLES, inputs=intent, label="Example intents")
                verdict = gr.Markdown(label="Result")
            with gr.Column(scale=5):
                model = gr.Model3D(label="Geometry (rendered from a GLB of the part)",
                                   clear_color=[0.0, 0.0, 0.0, 0.0], height=360)
                files = gr.File(label="Exports — STEP is the real deliverable, STL drives the viewer",
                                file_count="multiple")

        with gr.Accordion("▶ Scripted scenarios — one click each, no AI, for the live demo", open=True):
            gr.Markdown(SCENARIOS_INTRO)
            with gr.Row():
                scn_cascade = gr.Button("① Recompute cascade (derive)")
                scn_optimize = gr.Button("② Optimize-within-reason (stress)")
                scn_refuse = gr.Button("③ The honest refusal")
                scn_conflict = gr.Button("④ The geometric conflict")

        with gr.Accordion("Change a reason → recompute (no AI in the loop)", open=True):
            gr.Markdown(RECOMPUTE_INTRO)
            with gr.Row():
                std_dd = gr.Dropdown(STANDARDS, label="Motor standard", value=STANDARDS[0])
                mat_dd = gr.Dropdown(MATERIALS, label="Material", value="PLA")
                method_dd = gr.Dropdown(METHODS, label="Process", value="FDM")
                load_dd = gr.Dropdown(LOADS, label="Load case", value="light")
            recompute_btn = gr.Button("Recompute from the edited reasons", variant="primary")

        gr.Markdown("### What changed, and why")
        diff = gr.Markdown()

        gr.Markdown("### Why every number is what it is")
        trace = gr.Markdown()

        with gr.Accordion("Validation detail — independently re-derived from the reasons", open=False):
            checks = gr.JSON(label="checks")
        with gr.Accordion("Spec the AI emitted (reasons only — no dimensions)", open=False):
            spec_view = gr.JSON(label="spec")

        build_btn.click(
            on_build,
            inputs=intent,
            outputs=[model, verdict, trace, files, checks, spec_view, diff,
                     spec_state, prev_db, std_dd, mat_dd, method_dd, load_dd],
        )
        recompute_btn.click(
            on_recompute,
            inputs=[spec_state, prev_db, std_dd, mat_dd, method_dd, load_dd],
            outputs=[model, verdict, trace, files, checks, spec_view, diff,
                     spec_state, prev_db],
        )

        # The scripted scenarios share on_build's 13-output wiring: each stages a
        # canned baseline (no AI) and positions the dropdowns for the one edit
        # its caption names. functools.partial binds the scenario key cleanly
        # (a loop-built lambda would late-bind and fire the wrong scenario).
        _scn_outputs = [model, verdict, trace, files, checks, spec_view, diff,
                        spec_state, prev_db, std_dd, mat_dd, method_dd, load_dd]
        scn_cascade.click(partial(stage_scenario, "cascade"), inputs=None, outputs=_scn_outputs)
        scn_optimize.click(partial(stage_scenario, "optimize"), inputs=None, outputs=_scn_outputs)
        scn_refuse.click(partial(stage_scenario, "refuse"), inputs=None, outputs=_scn_outputs)
        scn_conflict.click(partial(stage_scenario, "conflict"), inputs=None, outputs=_scn_outputs)
    return demo


def _ensure_key():
    """Make sure a key is available to THIS process for the initial English
    build. If it isn't already in the environment, prompt for it right here --
    input is hidden, and the key lives only in this run's memory. Nothing is
    written to disk or into source, so the bible's 'key never in source' rule
    still holds; this just skips the shell. (The recompute needs no key.)"""
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return
    print("No GEMINI_API_KEY found in this shell.")
    print("Paste your free key from https://aistudio.google.com/apikey "
          "and press Enter (the typing stays hidden). Press Enter alone to cancel.")
    key = getpass.getpass("GEMINI_API_KEY: ").strip()
    if not key:
        raise SystemExit("No key entered -- the app needs one for the first build. "
                         "Re-run when you have it.")
    os.environ["GEMINI_API_KEY"] = key   # this process only; not persisted


demo = build_demo()   # built at import so the UI graph can be checked without launching

if __name__ == "__main__":
    _ensure_key()
    os.makedirs(pipeline.OUTDIR, exist_ok=True)   # so Gradio can serve the exports
    demo.launch(theme=gr.themes.Soft(), inbrowser=True,
                allowed_paths=[os.path.abspath(pipeline.OUTDIR)])
