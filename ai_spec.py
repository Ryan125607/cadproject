"""
ai_spec.py  --  Day 5: drop in the AI.   (Gemini free-tier version)

ROLE (and the ONLY role) of the AI in this project:
    plain-English intent  ->  constraint spec JSON  ->  (handed to resolve())

The AI emits REASONS, never geometry. It never writes a dimension.
This is not enforced by trust -- it is enforced by CONSTRUCTION:

  * We use Gemini's STRUCTURED OUTPUT: the response is forced to match a
    schema we define as Pydantic models below.
  * Those models carry NO *computed* dimension. The only numbers they can
    carry are reason-inputs, never geometric consequences: an integer
    fastener `count`, an optional `safety_factor`, and a multi-bolt face's
    `spacing_mm` -- the last ONLY to transcribe an existing external mating
    fact the user states (e.g. the spacing of holes already in the wall),
    never an invented or derived value.
  * Therefore the model is physically unable to emit `bolt_circle: 31`.

The provider is a swappable implementation detail. Everything downstream
(rules.py resolve(), the builder, validate.py) is provider-agnostic and was
already trusted AND independently checkable from Days 2-4. So the AI gets the
easiest possible job behind the hardest possible safety net.

Run:  py -3.12 ai_spec.py
Needs the GEMINI_API_KEY environment variable (free key from
https://aistudio.google.com/apikey -- no credit card). Never put it in source.
"""

import os
import sys
import time
import json
from typing import Optional, List, Literal

from pydantic import BaseModel, Field
from google import genai
from google.genai import types, errors

# --- Model -------------------------------------------------------------------
# gemini-2.5-flash is on the free tier and easily strong enough to transcribe
# intent into a fixed schema. Swap to "gemini-2.5-flash-lite" for higher
# requests-per-minute on the free tier if you ever hit a rate limit.
MODEL = "gemini-2.5-flash"

# --- The schema: these Pydantic models ARE the prime invariant ----------------
# Note what is NOT here: no thickness, no diameter, no spacing, no footprint.
# `standard` / `material` / `fastener` are free strings on purpose -- an unknown
# value (e.g. "NEMA34") flows through to resolve().unresolved as a refusal,
# rather than being silently coerced to a known one. Closed project vocabulary
# (load_case, method, hardness) is constrained with Literal so the model can't
# invent "medium" for "moderate".


class Requirements(BaseModel):
    function: str = Field(description="One short phrase: what the part must do, e.g. 'mount motor to wall'.")
    load_case: Literal["light", "moderate", "heavy"] = Field(description="How heavy the loading is, in the user's terms.")
    safety_factor: Optional[float] = Field(
        default=None,
        description=(
            "ONLY set this if the user explicitly stated a safety factor. "
            "Otherwise leave null -- a deterministic default is applied "
            "downstream. Do not invent one."
        ),
    )


class Interface(BaseModel):
    # NOTE: `hardness` is deliberately NOT in this model. It is a *classification*
    # (which constraint may give in a conflict), not something to transcribe from
    # English -- and the model was observed labeling it inconsistently. It is
    # assigned deterministically downstream by _assign_hardness(): a standard face
    # is always 'fixed' (the standard dictates it); a plain fastener face is always
    # 'required' (the user stated it). Judgment stays in code, not the model.
    id: str = Field(description="Short id for the mating face, e.g. 'motor_face' or 'wall_face'.")
    standard: Optional[str] = Field(
        default=None,
        description=(
            "A named standard exactly as the user says it, normalised with no "
            "spaces, e.g. 'NEMA17', 'NEMA23'. Use this for a standard-defined "
            "interface and leave fastener/count null. Never translate a "
            "standard into numbers."
        ),
    )
    fastener: Optional[str] = Field(
        default=None,
        description=(
            "Fastener designation for a plain bolted face, e.g. 'M4'. Use this "
            "(with count) when there is no governing standard, and leave "
            "standard null."
        ),
    )
    count: Optional[int] = Field(
        default=None,
        description="Number of fasteners on a plain bolted face. Null for a standard-defined face.",
    )
    spacing_mm: Optional[float] = Field(
        default=None,
        description=(
            "Center-to-center spacing of the holes on a multi-bolt mating face, "
            "in mm. Set this ONLY to transcribe a spacing the user explicitly "
            "states for holes that ALREADY EXIST on the part being mounted to "
            "(an external mating fact, e.g. 'two bolts 30mm apart on the wall'). "
            "It is the one number that records reality, not geometry. NEVER "
            "invent, estimate, or derive it. If a multi-bolt face is given with "
            "no stated spacing, leave this null -- the downstream layer will "
            "refuse it rather than guess."
        ),
    )


class Process(BaseModel):
    method: Literal["FDM", "CNC", "injection_molding"] = Field(description="Manufacturing method.")
    material: str = Field(description="Material as the user names it, e.g. 'PLA', 'ABS', 'aluminium'.")


class Envelope(BaseModel):
    # The ONE place the user states an OUTER dimension. Like spacing_mm it records
    # a fact about reality (the space the part must fit into), never a computed
    # geometric consequence -- so it is transcribe-only and the downstream layer
    # (claims.py) uses it to detect a section-3.7 conflict, never to size the part.
    max_width_mm: Optional[float] = Field(
        default=None,
        description=(
            "Maximum width the finished part may occupy, in mm. Set this ONLY to "
            "transcribe a space the user explicitly states (e.g. 'it has to fit a "
            "40mm-wide slot', 'no wider than 50mm'). NEVER invent or estimate one; "
            "leave null if no width limit is stated."
        ),
    )
    max_height_mm: Optional[float] = Field(
        default=None,
        description=(
            "Maximum height the finished part may occupy, in mm. Same rule as "
            "max_width_mm: transcribe only an explicitly stated limit, never invent "
            "one; leave null if no height limit is stated."
        ),
    )


class Spec(BaseModel):
    part: str = Field(description="Short snake_case name for the part, e.g. 'motor_mount_bracket'.")
    requirements: Requirements
    interfaces: List[Interface]
    process: Process
    envelope: Optional[Envelope] = Field(
        default=None,
        description=(
            "An optional bounding space the part must fit within, ONLY if the user "
            "explicitly states one (e.g. a slot width, a height limit). Leave null "
            "otherwise -- never invent a size constraint the user didn't give."
        ),
    )


SYSTEM = (
    "You convert a person's plain-English description of a part they want to "
    "fabricate and mount into a structured constraint spec.\n\n"
    "HARD RULES:\n"
    "1. You record REASONS, never geometry. You must NEVER output a dimension, "
    "distance, diameter, thickness, bolt-circle, or footprint that the system is "
    "meant to COMPUTE. Those are derived later from the reasons you record. The "
    "only numbers you may set are: an integer fastener `count`; a `safety_factor` "
    "(only if the user explicitly stated one); and a multi-bolt face's "
    "`spacing_mm` -- but ONLY to transcribe a spacing the user explicitly states "
    "for holes that already exist on the mating part (an external fact, like the "
    "spacing of existing wall holes). NEVER invent, estimate, or derive a "
    "spacing; if a multi-bolt face is described without a stated spacing, leave "
    "spacing_mm null and let the downstream layer refuse it.\n"
    "2. Transcribe only what the user indicated. Do not invent interfaces, "
    "standards, materials, processes, or load cases they did not state. If "
    "something is genuinely unstated, leave it null -- a downstream "
    "deterministic layer flags missing reasons; you must not paper over them "
    "by guessing.\n"
    "3. Write a named standard exactly as said, normalised without spaces "
    "(e.g. 'NEMA 23' -> 'NEMA23'). Never turn a standard into numbers.\n"
    "4. Use the schema's exact enum vocabulary (e.g. 'moderate', not 'medium').\n"
    "5. If the user states a bounding space the part must fit within (a slot "
    "width, a height limit, 'no wider than 40mm'), record it in "
    "envelope.max_width_mm / max_height_mm -- and ONLY a space they explicitly "
    "state, exactly like spacing_mm. Never invent, estimate, or derive an "
    "envelope; leave it null if no limit is stated."
)


def _assign_hardness(spec):
    """Set each interface's hardness deterministically from its TYPE -- a rule,
    not an LLM guess. A standard-defined face is dictated by the standard, so it
    cannot move ('fixed'); a plain fastener face is a user-stated mating
    requirement a human could relax ('required'). Mirrors bible section 3.1/3.2.
    """
    for iface in spec.get("interfaces", []):
        if iface.get("standard"):
            iface["hardness"] = "fixed"
        else:
            iface["hardness"] = "required"
    return spec


def _assign_canonical_ids(spec):
    """Rename each interface to the canonical id the builder/validator key off --
    a CLASSIFICATION code makes, not transcription, exactly like _assign_hardness.

    Why this is needed: the AI is free to NAME an interface anything ('stepper_face',
    'frame', ...). The Day-3 builder and Day-4 validator look up literal ids
    ('motor_face', 'wall_face') per the locked single-bracket topology (bible
    section 9). A different name leaves resolve() perfectly happy (ok() is True)
    yet silently breaks the build, because the numbers land under the wrong key.
    So we don't depend on the AI's label: a standard-defined face IS the motor
    face; a plain fastener face IS the wall face. The model's chosen id is kept
    only as a human note ('_ai_id'), never used downstream.
    """
    seen = {}
    for iface in spec.get("interfaces", []):
        if iface.get("standard"):
            canon = "motor_face"
        elif iface.get("fastener"):
            canon = "wall_face"
        else:
            continue  # nothing to classify -> leave the AI's id untouched
        if canon in seen:
            # The locked demo topology is exactly one standard face + one fastener
            # face. Two of the same kind is outside what the builder can place --
            # flag it loudly rather than let one clobber the other in resolve().
            raise ValueError(
                f"two interfaces classify as '{canon}' "
                f"({seen[canon]!r} and {iface.get('id')!r}); the single-bracket "
                "topology expects one standard-defined face and one fastener face")
        seen[canon] = iface.get("id")
        if iface.get("id") != canon:
            iface["_ai_id"] = iface.get("id")   # keep the AI's label as a note
        iface["id"] = canon
    return spec


# Transient conditions worth retrying on a free tier: 429 (rate limit) and the
# 500/503 the backend occasionally returns. A 4xx like 400/401/403 is a real
# error (bad request / bad key) and is re-raised immediately -- retrying it
# would only hide the cause.
_RETRYABLE_CODES = {429, 500, 503}


def emit_spec(user_text, model=MODEL, max_retries=3):
    """text -> spec dict.  Structured output forces the result to match Spec,
    then hardness is assigned deterministically. Retries transient API errors
    with exponential backoff so the Day-6 interactive recompute doesn't die on
    a free-tier rate limit."""
    client = genai.Client()  # reads GEMINI_API_KEY from the environment
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM,
        response_mime_type="application/json",
        response_schema=Spec,
        temperature=0,  # extraction should be stable, not creative
        # This is transcription, not reasoning -- turn off "thinking" so the
        # call is faster, cheaper, and fully deterministic.
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )

    last_err = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model, contents=user_text, config=config)
            break
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code in _RETRYABLE_CODES and attempt < max_retries - 1:
                wait = 2 ** attempt  # 1s, 2s, 4s
                print(f"  (transient API error {code}; retrying in {wait}s)", file=sys.stderr)
                time.sleep(wait)
                last_err = e
                continue
            raise
    else:  # exhausted retries without a break
        raise last_err

    # When response_schema is a Pydantic model, .parsed is a Spec instance.
    spec_obj = response.parsed
    if spec_obj is None:  # rare fallback: parse the raw JSON text ourselves
        if not getattr(response, "text", None):
            raise RuntimeError(
                "Model returned no parseable spec (empty response). "
                "This usually means the input wasn't a fabrication request; "
                "try rephrasing as 'mount/fabricate X with ...'.")
        spec_obj = Spec.model_validate_json(response.text)

    return _assign_hardness(_assign_canonical_ids(spec_obj.model_dump()))


# --- Belt-and-suspenders guard ------------------------------------------------
# The Pydantic schema already makes a dimension impossible, but we assert it
# anyway so a future schema edit that loosens this fails loudly instead of
# silently. (None values are ignored -- they are absent reasons, not numbers.)
_ALLOWED_NUMERIC_PATHS = {
    "requirements.safety_factor",
    "interfaces[].count",
    "interfaces[].spacing_mm",  # a STATED external mating fact, not a computed dimension
    # a STATED outer space the part must fit -- like spacing_mm, a fact about
    # reality the user gives, never a dimension the system computes (Day 9).
    "envelope.max_width_mm",
    "envelope.max_height_mm",
}


def assert_no_smuggled_dimensions(spec):
    offenders = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(node, list):
            for item in node:
                walk(item, f"{path}[]" if not path.endswith("[]") else path)
        elif isinstance(node, bool):
            return  # bools are not dimensions
        elif isinstance(node, (int, float)):
            if path not in _ALLOWED_NUMERIC_PATHS:
                offenders.append((path, node))

    walk(spec, "")
    if offenders:
        raise AssertionError(
            "Spec contains numbers outside the allowed reason-numbers "
            f"({_ALLOWED_NUMERIC_PATHS}): {offenders}. "
            "A dimension may have leaked -- the prime invariant is violated."
        )


def _require_key():
    """Fail early with a clear message instead of a cryptic SDK auth error."""
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        raise SystemExit(
            "GEMINI_API_KEY is not set in this shell.\n"
            "Get a free key at https://aistudio.google.com/apikey (no card), then:\n"
            '  setx GEMINI_API_KEY "your-key"          (persists for new shells)\n'
            '  $env:GEMINI_API_KEY = "your-key"         (sets it in THIS shell now)\n'
            "Then re-run:  py -3.12 ai_spec.py"
        )


if __name__ == "__main__":
    _require_key()

    # Messy, real-sounding English. None contains a dimension; we should get
    # back clean specs, and an un-encoded standard should pass through untouched
    # (so resolve() can refuse it) rather than being guessed.
    examples = [
        # (1) Fully stated -> should resolve cleanly (ok() == True). The wall
        #     bolts' spacing is given, so nothing is left to invent.
        "i need to bolt a nema 23 stepper onto an aluminium plate, two m4 "
        "bolts 30mm apart hold it to the wall, light duty, and i'm machining it",
        # (2) Spacing NOT stated -> the spine's refusal: 'you told me two wall
        #     bolts but not where they go, so I won't guess a mating dimension.'
        "3d print me a bracket in PLA to hang a nema 17 motor off a wall with "
        "a couple of M3 screws, nothing heavy",
        # (3) An un-encoded standard -> the other refusal: the AI transcribes
        #     'NEMA34' faithfully and resolve() refuses it, never coercing it.
        "mount a nema 34 motor, heavy load, machined from aluminium, "
        "four M5 bolts to the frame",
    ]

    for text in examples:
        print("\n" + "=" * 70)
        print("INTENT:", text)
        spec = emit_spec(text)
        assert_no_smuggled_dimensions(spec)  # invariant check
        print("SPEC:")
        print(json.dumps(spec, indent=2))

        # If your rules layer is importable, show the full text->spec->resolve
        # flow. Unknown reasons (e.g. NEMA34) should surface in .unresolved.
        try:
            from rules import resolve
            result = resolve(spec)
            print("resolve().ok():", result.ok())
            if not result.ok():
                print("UNRESOLVED (reasons we don't yet encode):", result.unresolved)
        except ImportError:
            print("(rules.py not importable from here -- spec-only check)")
