"""
edit_intent.py  --  plain English  ->  a structured spec DELTA.

Mirrors ai_spec.py's discipline exactly, pointed at an EDIT instead of a fresh
part: Gemini's structured output constrains the model to name WHICH declared
editable field (registry.EditableField) changed and WHAT the user said the new
value should be -- as a plain string. The model never emits a path into the
spec and never emits a geometric consequence; mapping a field's human label to
its actual dotted path, and validating/coercing the new value against that
field's own choices/type, is done DETERMINISTICALLY IN CODE afterward -- the
same "the AI transcribes, code classifies" rule ai_spec.py established for
hardness/canonical ids. An edit naming a field this family doesn't have, or a
value outside that field's known vocabulary, is REFUSED (reported), never
guessed or silently dropped -- the project's "no reason -> no number" /
"a reason given but unknown is surfaced" discipline, applied to edits.

The provider is a swappable implementation detail, exactly as ai_spec.py
states for the original spec-emission path.

OWNERSHIP: sole home of `emit_delta` (per CODEBASE_MAP.md).
"""

from __future__ import annotations

import sys
import time
from typing import List

from pydantic import BaseModel, Field

import registry


class FieldEdit(BaseModel):
    field_label: str = Field(description=(
        "EXACTLY one of the editable-field labels given in the system prompt "
        "(copy it verbatim). Never invent a label that wasn't listed."))
    new_value: str = Field(description=(
        "The new value the user wants for that field, as a plain string "
        "(e.g. 'M5', 'NEMA23', '20'). Transcribe only what the user said; "
        "never compute or estimate a value."))


class EditIntent(BaseModel):
    edits: List[FieldEdit] = Field(description=(
        "One entry per distinct change the user described. Empty if the text "
        "describes no concrete change to a known editable field."))


MODEL = "gemini-2.5-flash"

_RETRYABLE_CODES = {429, 500, 503}


def _system_prompt(family: str) -> str:
    template = registry.get(family)
    lines = [
        f"You read a person's plain-English request to MODIFY an existing "
        f"'{family}' part and identify which of its editable fields they mean "
        "to change, and to what.",
        "",
        "HARD RULES:",
        "1. Only use field labels from this exact list -- never invent one:",
    ]
    for f in template.editable_fields:
        if f.kind == "choice":
            lines.append(f"   - {f.label!r}: one of {list(f.choices)}")
        else:
            lines.append(f"   - {f.label!r}: a number, in {f.unit or 'its stated unit'}")
    lines += [
        "2. Transcribe the new value the user stated as a plain string. Do "
        "NOT compute, round, or estimate a value they didn't state.",
        "3. If the text describes no concrete change to a listed field, "
        "return an empty edits list -- do not guess at a field they didn't "
        "clearly reference.",
        "4. If the user's words don't exactly match a choice's spelling "
        "(e.g. 'nema 23' for 'NEMA23'), transcribe what they SAID; exact "
        "matching against the real vocabulary happens after you, in code.",
    ]
    return "\n".join(lines)


def _call_gemini(family: str, user_text: str, max_retries=3) -> EditIntent:
    from google import genai
    from google.genai import types, errors

    client = genai.Client()
    config = types.GenerateContentConfig(
        system_instruction=_system_prompt(family),
        response_mime_type="application/json",
        response_schema=EditIntent,
        temperature=0,
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )
    last_err = None
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=MODEL, contents=user_text, config=config)
            break
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code in _RETRYABLE_CODES and attempt < max_retries - 1:
                wait = 2 ** attempt
                print(f"  (transient API error {code}; retrying in {wait}s)", file=sys.stderr)
                time.sleep(wait)
                last_err = e
                continue
            raise
    else:
        raise last_err
    parsed = response.parsed
    if parsed is None:
        if not getattr(response, "text", None):
            raise RuntimeError("Model returned no parseable edit intent (empty response).")
        parsed = EditIntent.model_validate_json(response.text)
    return parsed


# ---------------------------------------------------------------------------
# Deterministic classification: label -> path, value -> coerced/validated.
# ---------------------------------------------------------------------------
def _match_field(template, label: str):
    norm = label.strip().lower()
    for f in template.editable_fields:
        if f.label.strip().lower() == norm:
            return f
    return None


# Spelling/regional variants for real vocabulary this project's rules tables
# already use canonically -- a DECLARED, closed alias table (deterministic
# normalization, not a guess) so a common real-world spelling isn't refused
# for a reason a human wouldn't consider a real ambiguity. Extend deliberately;
# this is not a fuzzy-match fallback.
_ALIASES = {
    "ALUMINUM": "aluminium",
}


def _coerce_value(field, raw: str):
    """Returns (value, ok, note). Never raises -- an unparseable/unknown value
    is reported, not guessed, exactly rules.py's unresolved-not-swallowed rule."""
    text = str(raw).strip()
    if field.kind == "choice":
        norm = text.replace(" ", "").upper()
        norm = _ALIASES.get(norm, norm).upper()
        for choice in field.choices:
            if str(choice).replace(" ", "").upper() == norm:
                return choice, True, None
        return None, False, f"{raw!r} is not one of {list(field.choices)}"
    # kind == "number"
    try:
        val = float(text)
    except ValueError:
        return None, False, f"{raw!r} is not a number"
    if field.choices and val not in field.choices:
        # a declared discrete number field (e.g. fastener length) -- still a
        # real number, but off the stocked menu; surfaced, not silently forced
        return val, False, f"{val:g} is not a stocked value {list(field.choices)}"
    return val, True, None


def emit_delta(family: str, user_text: str) -> dict:
    """text -> {"delta": {path: value}, "rejected": [{"label", "value", "reason"}]}.
    `delta` only ever contains edits that matched a REAL declared field with a
    value validated against that field's own vocabulary/type -- nothing here
    is trusted from the model alone."""
    template = registry.get(family)
    intent = _call_gemini(family, user_text)

    delta, rejected = {}, []
    for edit in intent.edits:
        field = _match_field(template, edit.field_label)
        if field is None:
            rejected.append({"label": edit.field_label, "value": edit.new_value,
                            "reason": "not a known editable field for this family"})
            continue
        value, ok, note = _coerce_value(field, edit.new_value)
        if not ok:
            rejected.append({"label": edit.field_label, "value": edit.new_value,
                            "reason": note})
            continue
        delta[field.path] = value
    return {"delta": delta, "rejected": rejected}


# ===========================================================================
# Self-tests -- run directly:  py -3.12 edit_intent.py  (needs GEMINI_API_KEY)
# ===========================================================================
if __name__ == "__main__":
    import os
    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        print("GEMINI_API_KEY not set -- skipping the live-API self-test.")
        print("(the deterministic _match_field / _coerce_value logic is still "
              "exercised standalone below.)")
    else:
        r1 = emit_delta("fastener", "change it to an M5 instead")
        assert r1["delta"] == {"thread.designation": "M5"}, r1

        r2 = emit_delta("bracket", "switch the motor to a NEMA23 and use aluminium")
        assert r2["delta"].get("interfaces.0.standard") == "NEMA23", r2
        assert r2["delta"].get("process.material") == "aluminium", r2

        r3 = emit_delta("plate", "I want a bigger hole pattern, vesa 100 instead")
        assert r3["delta"].get("pattern.standard") == "VESA100", r3

        # a nonsense edit for this family rejects cleanly, doesn't crash
        r4 = emit_delta("fastener", "paint it blue")
        assert r4["delta"] == {}, r4

        print("edit_intent.py live self-tests passed (Gemini transcribes; "
              "code deterministically maps labels to real paths and "
              "validates values against each field's real vocabulary).")

    # --- deterministic layer, no network needed -------------------------------
    t = registry.get("fastener")
    thread_field = next(f for f in t.editable_fields if f.path == "thread.designation")
    v, ok, note = _coerce_value(thread_field, "m5")
    assert ok and v == "M5"
    v, ok, note = _coerce_value(thread_field, "M9")
    assert not ok and "not one of" in note

    length_field = next(f for f in t.editable_fields if f.path == "length_mm")
    v, ok, note = _coerce_value(length_field, "16")
    assert ok and v == 16.0
    v, ok, note = _coerce_value(length_field, "not a number")
    assert not ok

    assert _match_field(t, "Thread size") is thread_field
    assert _match_field(t, "thread size") is thread_field       # case-insensitive
    assert _match_field(t, "nonsense field") is None

    print("edit_intent.py deterministic-layer self-tests passed (field "
          "matching case-insensitive; value coercion validates against real "
          "choices; unknowns are reported, never guessed).")
