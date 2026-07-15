# DEMO RUNBOOK — Reason-Driven CAD (Day 10)

> **Purpose.** The script you rehearse against and run the live demo from. Built from the PROJECT BIBLE's recorded state — every number below is what the bible says you should see, so a mismatch is a *finding*, not a typo.
>
> **Day 10 win condition:** run the full demo end-to-end **5×** on your Windows machine with no surprises. Log each pass in §6. Stop when 5 clean passes are in the book.
>
> **Day-9 validation piggybacks here.** Day 9's gate was only closed in the container. Steps tagged **〔D9〕** below exercise Day-9 code on your machine — if one of those fails, it's a Day-9 bug. Untagged steps are locked, machine-closed pre-Day-9 paths (your safe baseline).

---

## 0. THE 90-SECOND STORY (what you're proving, in order)

1. **Derive** — a reason in, the right number out, traced.
2. **Recompute** — change *one* reason, watch numbers cascade *and* watch others hold *because their reason didn't move*. No AI in the loop.
3. **Optimize-within-reason** — the wall isn't typed; it's the thinnest that keeps stress under yield, and it tells you what stopped it.
4. **Refuse** — ask for the impossible (un-encoded motor, or a part that won't fit its space) and it declines, localizes the clash, and prices the ways out — without blanking the screen.

The fatal failure mode (§4 of the bible): a slick UI over a core that *fakes* the recompute. The whole demo exists to disarm one question — *"is the geometry deterministic, or is the model redrawing it?"* — so the recompute and conflict scenarios run with **zero network calls**. Say that out loud.

---

## 1. PRE-FLIGHT (T-minus 10 min, every single run-through)

Run these in order. All must be green before you touch the app.

**Environment**
- [ ] Correct interpreter: `py -3.12 --version` → 3.12.x (NOT 3.14 — that breaks the CAD wheels).
- [ ] In the project folder; all source files present (`provenance.py`, `rules.py`, `claims.py`, `day3_bracket.py`, `validate.py`, `ai_spec.py`, `pipeline.py`, `app.py`).
- [ ] Gemini key live for this shell: `echo %GEMINI_API_KEY%` (cmd) or `$env:GEMINI_API_KEY` (PowerShell). If empty, the app will `getpass`-prompt at launch — fine, just have the key ready.

**Test battery** (each should reproduce the bible's counts)
- [ ] `py -3.12 provenance.py` → green
- [ ] `py -3.12 rules.py` → green (self-tests)
- [ ] **〔D9〕** `py -3.12 claims.py` → **8 self-tests green** (NEMA17-in-40mm, NEMA23-in-50mm, height conflicts, banana, motor-only half-spec, un-encoded-standard-stays-upstream)
- [ ] `py -3.12 validate.py` → **3 good PASS / 4 broken FAIL**
- [ ] `py -3.12 test_day7.py` → **11/11**
- [ ] `py -3.12 test_day8.py` → **11/11**
- [ ] **〔D9〕** `py -3.12 test_day9.py` → **14/14**

**App launch**
- [ ] `py -3.12 app.py` → launches, no traceback, viewer panel renders.

> If any test count is off, **stop and fix before rehearsing** — a rehearsal on a cracked core teaches you the wrong demo. A Day-9-tagged failure points at `claims.py` / `pipeline.py`'s `_buildable` + `_conflict_report` seams / `app.py`'s scenario ④ wiring.

---

## 2. THE WARM-UP BUILD (do this once, before any audience)

The free Gemini tier intermittently throws **503 "high demand"** on the *first* English build, even through the retry-backoff. It surfaces honestly as an `error` (not a crash, not a refusal) — you just re-click Build. **Land one English build before the audience is watching**, then drive everything else from dropdowns/scenarios, which touch no network.

- [ ] Type: *"mount a NEMA23 stepper to a wall, aluminium, CNC, light load, two M4 bolts 30mm apart"* → **Build**.
- [ ] Expect: rendered orbit-able L-bracket; validation **PASS**; **volume 6262.1 mm³**, **bbox 67.1 × 67.1 × 46.0**; STEP + STL download links.
- [ ] If 503: re-click Build. (This is logged behavior, not a regression.)

This part is now your on-screen baseline; recomputes can chain straight out of it.

---

## 3. THE DEMO SPINE — scenario by scenario

Each block: **what you do → what you should see (exact) → what you say → what to watch**. The four scripted scenarios are **one click each and NO-AI** (pre-baked dimension-free spec straight through `run_spec`), so the flaky free tier can never spoil them live.

### Scenario ① — DERIVE + RECOMPUTE (the headline)
- **Do:** click scenario ① (recompute cascade), or build NEMA23/alu/CNC/light then edit the **Motor standard** dropdown NEMA23 → NEMA17 and **Recompute**.
- **See:** smaller correct part, validation **PASS**, **volume 3335.7 mm³, bbox 43.0 × 43.0 × 46.0**. Diff panel: **5 changed / 6 held**.
  - Changed (each tracing the edited reason): hole_spacing 47.14→31.00, pilot 38.10→22.00, footprint 56.40→42.30, motor clearance 5.50→3.40 (M5→M3 — the standard *also* dictates bolt size, so it rippled one level further on its own), edge_margin 10.00→6.00.
  - Held: min_wall, min_fillet, wall_thickness (material+method unchanged) + the whole wall face (clearance, edge_margin, bolt_spacing — the M4 bolts and stated 30mm never moved).
- **Say:** *"I changed exactly one reason — the motor standard. Five values recomputed and six held. The held ones held because their reasons didn't move. And notice the height stayed 46.0 — visible proof the wall plate didn't move. This recompute made **zero AI calls**; the LLM did the English-to-spec translation once, and never again."*
- **Watch:** bbox height **46.0** must hold across the edit (wall-plate didn't move). Width tracks hole_spacing + 2·edge_margin (31+12 = 43.0).

### Scenario ② — OPTIMIZE-WITHIN-REASON
- **Do:** click scenario ② (or stage NEMA17/PLA/light, then set **Load = heavy**, Recompute).
- **See:** wall **3.0 (derived/floor) → 4.90 (optimized)**; ≈10 values **held** including **min_wall = 3.0** while the wall climbs *above* it. Diff panel spotlights the `derived → optimized` flip ("↳ now **optimized** — halted by stress ≤ yield/SF").
- **Say:** *"Nobody typed 4.90. It's the thinnest wall that keeps first-order cantilever stress under yield at safety factor 2 — and the trace names what stopped it. The floor min_wall stayed 3.0; the wall is now bounded by physics, not manufacturing. Same trace shape as the lookup case — that's why `driven_by` is a structured object."*
- **Honesty (say it):** *"That's a **first-order analytical cantilever**, σ = 6WL/bt² — point load at the motor centre, fixed root, full width, no fillet stress-concentration. Not FEA, and I'm not claiming it is."*
- **Watch:** min_wall must read **3.0** while wall reads **4.90** (floor held, physics bound). Numbers depend on the **# VERIFY** loads/yields — see §5.

### Scenario ③ — REFUSE (lookup-level) 〔safe baseline〕
- **Do:** click scenario ③ (honest refusal).
- **See:** it **builds a real NEMA17 part first**, then declines the un-encoded **NEMA34** while **keeping that part on screen**. Verdict localizes the refusal to `interface_standard → NEMA34`. The good part is left untouched and stays the recompute baseline.
- **Say:** *"It won't invent a standard it doesn't know. It tells you exactly what it won't fabricate, and — critically — it doesn't blank the viewer. A refusal is a designed answer, not a crash."*

### Scenario ④ — REFUSE (geometric conflict) **〔D9〕**
- **Do:** click scenario ④ (geometric conflict).
- **See:** builds a real **NEMA23** part, then declines it inside a **50mm envelope** while keeping the part on screen. Conflict report: needs **67.14mm > 50** → INFEASIBLE, clash localized to the two reasons, **two costed resolutions**:
  - **Downsize to NEMA17** (43mm fits, less torque), and/or
  - **Widen the envelope to ≥ 67.14mm.**
- **Say:** *"Every reason resolves, every number is known — and they still can't co-exist in space. We catch that with **arithmetic, before the kernel is ever called**. It localizes the clash to the two reasons and prices each way out. The 'downsize' option is itself reason-driven — it scanned the encoded standards for one whose required width fits, so a newly-encoded motor becomes an option for free."*
- **Watch:** the part must **stay on screen** through the refusal (same UX as ③). Resolutions must be costed, not bare.

### English path A — "IT UNDERSTOOD ME" 〔safe baseline〕
- Already done as the §2 warm-up. Optionally re-show: type a *messy* sentence and watch it infer method/load/counts, leave `safety_factor` null (uninvented), and produce the trusted part.

### English path B — BANANA (graceful failure) **〔D9〕**
- **Do:** type *"mount a banana on my wall"* → Build.
- **See:** a **clean buildability refusal** (no crash, no blank). It names *which face* is missing — e.g. "no motor interface to mount — name a motor standard."
- **Say:** *"A non-fabrication intent doesn't reach the builder and crash with a KeyError. It refuses cleanly and tells you what's unspecified."*

### English path C — GEOMETRIC CONFLICT from English **〔D9〕**
- **Do:** type *"mount a NEMA17 in a 40mm-wide slot, two M4 bolts 30mm apart, PLA, light"* → Build.
- **See:** the §3.7 conflict — needs **43.0mm > 40** → INFEASIBLE. One costed resolution: **widen the space** (no encoded motor fits under 40mm, so no downsize is offered — and the report says so).
- **Say:** *"The envelope is a stated fact about the space — transcribed, never invented. The English path reaches the same conflict engine the scripted one does."*
- **Watch:** unlike scenario ④, here only the *widen* option appears (nothing encoded fits 40mm). That asymmetry is correct — don't "fix" it.

---

## 4. FAILURE-RECOVERY PLAYBOOK (when something breaks mid-demo)

| Symptom | Cause | On-the-spot move |
|---|---|---|
| First English build returns `error` "503 / high demand" | Free Gemini tier rate/availability | Re-click **Build**. Mention it's a free-tier hiccup; the recompute path never touches network. (Pre-empt by landing the §2 warm-up build off-stage.) |
| Viewer blank after a refusal/recompute | Should NOT happen — refusals keep the last part | If it does, it's a Day-7/Day-9 UX regression. Fall back to a scripted scenario; log it. |
| Wrong output count / panels go stale on a click | Gradio multi-output arity drift (on_build 13, on_recompute 9, scenario 13) | Don't debug live. Switch to a different scenario; note which callback. |
| STL won't render in viewer | Known Gradio-6 `Model3D` STL quirk | The GLB is what renders; STEP/STL still download fine. Open the STEP in BambuStudio if asked to prove it's real. |
| Optimize numbers look "off" to an engineer | The **# VERIFY** loads/yields aren't locked | Own it: "those are calibrated first-order values, the engineer's to lock — see §5." Don't defend them as final. |
| A 〔D9〕 step crashes/misbehaves | Day-9 code not yet machine-validated | This is the Day-9 bug you were going to find later. Note it precisely (which file/seam), fall back to a safe-baseline scenario, keep the demo moving. |

**Golden rule:** never debug live. Every scenario has a fallback that lands. The demo's job is the story, not the IDE.

---

## 5. THE NUMBERS YOU'RE STANDING BEHIND

**Locked / machine-closed (safe to assert flatly):**
- NEMA17 / PLA / FDM / light → wall **3.0** derived, **vol 9749.2 mm³**.
- NEMA23 / aluminium / CNC / light → wall **1.0** derived, **vol 6262.1 mm³**, bbox **67.1×67.1×46.0**.
- NEMA17 / aluminium / CNC / light (the ① recompute target) → **vol 3335.7**, bbox **43.0×43.0×46.0**.
- Recompute cascade: **5 changed / 6 held** (hole_spacing 47.14→31.00, pilot 38.10→22.00, footprint 56.40→42.30, clearance 5.50→3.40, edge_margin 10.00→6.00).
- Width = max(footprint, hole_spacing + 2·edge_margin); edge_margin = 2× bolt nominal (M3→6, M4→8, M5→10). NEMA17: 31+12 = **43.0**. NEMA23: 47.14+20 = **67.14**. Height = wall_spacing 30 + 2·8(M4) = **46.0**.

**Recorded but contingent on # VERIFY (caveat out loud):**
- Optimized walls: NEMA17/PLA moderate **3.46**, heavy **4.90** (σ driven to 25 MPa = PLA 50 / SF 2); NEMA23/alu heavy **2.11** (thinner than the PLA part despite the bigger motor — aluminium's strength dominates; clean talking point).
- These depend on `# VERIFY` values: yields PLA **50** / alu **270** MPa; design loads light/moderate/heavy **40 / 100 / 200 N**. Calibrated so light sits on the floor (keeping all locked light-load geometry byte-identical) and moderate/heavy optimize off it — but **they are the engineer's to lock**, and you should say so.
- Arithmetic check (for your own confidence): t = √(6·W·L / (b·σ_allow)). NEMA17/PLA heavy: √(6·200·21.5 / (43·25)) = √24.0 = **4.90** ✓. NEMA23/alu heavy: √(6·200·33.57 / (67.14·135)) = √4.444 = **2.11** ✓.

---

## 6. THE 5× REHEARSAL LOG (the actual Day-10 win condition)

Run the **full sequence** each time: pre-flight → warm-up build → ① → ② → ③ → ④ → banana → English conflict. A pass = all green, no live debugging, story flows. Tag any failure with the file/seam.

| # | Date/time | Pre-flight | ① recompute | ② optimize | ③ refuse | ④ conflict 〔D9〕 | banana 〔D9〕 | Eng. conflict 〔D9〕 | Clean? | Notes / findings |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 |  |  |  |  |  |  |  |  |  |  |
| 2 |  |  |  |  |  |  |  |  |  |  |
| 3 |  |  |  |  |  |  |  |  |  |  |
| 4 |  |  |  |  |  |  |  |  |  |  |
| 5 |  |  |  |  |  |  |  |  |  |  |

**Day 10 closed when:** 5 consecutive clean passes, OR 5 passes where every remaining issue is logged with a known fallback and none is a core-correctness bug.

---

## 7. ANTICIPATED OBJECTIONS (engineers probe edges — have these ready)

- **"Isn't this just KBE / DriveWorks / iLogic?"** — Yes, the core mechanism (rules → geometry) is a proven ~40-year-old category; don't claim it's unprecedented. What's uncommon is the *synthesis*: an LLM front-end that takes messy natural language, **per-number user-facing provenance** as the product itself, **principled refusal** that localizes what it won't invent, and a **long-tail / individual** target the enterprise KBE tools ignore. Frame it as *"a modern, natural-language, provenance-first KBE for the long tail."* The honest moat is the depth of encoded engineering judgment, the ignored wedge, and the explainability story.
- **"Is the geometry deterministic, or is the model redrawing it?"** — The recompute and conflict paths make **zero AI calls**. The LLM does a one-time English→spec translation; everything downstream is deterministic reason→geometry. Show scenario ① as proof.
- **"Is that FEA?"** — No. First-order analytical cantilever (σ = 6WL/bt²), point load at motor centre, fixed root, full width, no fillet SCF. Honestly labelled; FEA-in-the-loop is deferred.
- **"Where do the stress / load numbers come from?"** — Reason-driven lookups in `rules.py` (the encoded ME judgment). Yields and loads are calibrated `# VERIFY` values, the engineer's to lock — not spec inputs (the prime invariant: no force/yield/dimension is ever hand-entered).
- **"What if I ask for something it doesn't know?"** — It refuses and names what it won't invent (NEMA34, a banana, a missing mating spacing), rather than guessing. Show the banana / NEMA34.
- **"Can it do assemblies / non-square footprints / 3+ interfaces?"** — Not yet; the demo is a single L-bracket with two faces + optional envelope. Those are tracked open questions, not hidden gaps.

---

## 8. SAY-IT-OUT-LOUD HONESTY CHECKLIST (protects the engineer-first trust)

- [ ] Stress is **first-order analytical**, not FEA.
- [ ] Loads/yields are **calibrated `# VERIFY`** numbers, the engineer's to lock.
- [ ] We **orchestrate** a CAD kernel (OpenCascade via build123d); we don't write one.
- [ ] The architecture is **KBE-family**; the synthesis (LLM + provenance + refusal + long tail) is the uncommon part — not the mechanism.
- [ ] The LLM **transcribes**; it never emits a dimension (it's structurally incapable — no dimension field in the schema).

---

## 9. DRAFT STATUS-LOG ENTRY (paste into the bible §8 *after* you've rehearsed)

> **[DATE] Day 10 — Buffer + rehearsal. [WIN MET / IN PROGRESS].** Ran the full demo end-to-end ___× on the user Windows machine (pre-flight battery + warm-up English build + scenarios ①–④ + English banana-refusal + English geometric conflict). Pre-flight counts reproduced: claims.py 8, validate.py 3good/4broken, test_day7 11/11, test_day8 11/11, test_day9 14/14, app launches. **Day-9 code exercised live for the first time** via scenario ④, the English conflict, and the banana path — [all behaved as designed / findings: ___]. Locked numbers reproduced: NEMA23/alu 6262.1mm³, NEMA17/alu recompute 3335.7mm³ (5 changed/6 held), optimize 3.0→4.90 (min_wall held 3.0). Findings/fixes this session: ___. STILL CARRIED: lock the `# VERIFY` numbers (yields 50/270; loads 40/100/200); formal Day-9 sign-off (this rehearsal substantially exercised it but a dedicated Day-9 validation pass is still owed). NEXT: [demo / Day-11 Day-9 formal validation + # VERIFY lock].

---

## 10. ONE-PAGE CHEAT CARD (print this; it's all you hold during the demo)

1. **Pre-flight green** → **warm-up English build** (re-click on 503).
2. **①** standard NEMA23→NEMA17: *5 changed, 6 held, zero AI, height holds 46.0.*
3. **②** load→heavy: *wall 3.0 derived → 4.90 optimized; min_wall holds 3.0; "first-order, not FEA."*
4. **③** NEMA34: *declines, localizes, part stays on screen.*
5. **④** NEMA23 in 50mm: *needs 67.14 > 50; downsize NEMA17 (43) or widen ≥67.14; part stays on screen.*
6. **Banana:** *clean refusal, names missing motor face.*
7. **NEMA17 in 40mm:** *needs 43 > 40; widen only (nothing encoded fits 40).*
8. **Never debug live. Every scenario has a fallback.**
