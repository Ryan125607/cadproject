# DESIGN BRIEF — Catalog Ingestion Pipeline
### Handoff for Claude Code. Architecture + build sequence, not implementation.
*(chat session 2026-06-11a; the "next real work" after the Product-A pivot. Written to hand to Claude Code so it builds the right thing the right way. Nothing here is built yet.)*

---

## 0. The one job

The product is a **catalog-edit "vibe part editor"**: a user who doesn't know CAD picks an existing, widely-used part, describes a change in English, and gets back an edited CAD file. For that to work, the engine needs each catalog part **as an editable parametric template** — in this project's terms, as a set of *reasons/constraints that compile to the geometry* — so that an edit to intent recompiles the part deterministically, with provenance, and refuses when the edit is invalid. Ingestion is the pipeline that turns "a catalog part" into "an editable template the engine can drive."

This is the project thesis ("store reasons, derive numbers") pointed at *existing* parts instead of parts derived from a load case. That reframing is the whole design.

## 1. Three strategies — one spine, two traps (decide this first)

**STRATEGY 1 — Parametric re-authoring from the dimension table. ← THE SPINE.**
Most catalog parts are *already parametric on the vendor side*: the vendor publishes a dimension table (L, W, bore Ø, thread M, hole pattern …) and the "part" is really a family of SKUs over that table. So we author a parametric template **once per part family** that reproduces the geometry from named dimensions, and the catalog's own dimension row for a chosen SKU supplies the base values. This is exactly the engine's existing pattern (`resolve` → reasons → `build123d` geometry), seeded from catalog dimensions + fit standards instead of from a load case.
- *Why it's the spine:* tractable for a solo builder (one template covers thousands of SKUs); aligns perfectly with the existing architecture and reuses `PartTopology`/`resolve`/the build seam; produces genuinely editable, provenance-bearing parts; standards-defined families are public data (see §5).

**STRATEGY 2 — Feature recognition on the STEP (reverse-engineer parametrics from baked B-rep). ← TRAP.**
Take the dumb STEP solid, run feature recognition to rebuild a feature tree. General feature recognition is an unsolved research problem; commercial MCAD tools do only partial, fragile FR. Betting the product on it is the Day-0 "you can't fine-tune your way to this" mistake in a new costume. **Do not build the product on this.** (A narrow, per-family FR *assist* for auto-populating a template is a possible far-future accelerator — not now, and never load-bearing.)

**STRATEGY 3 — Direct/dumb geometry edits on the B-rep (push faces, change a hole on the raw STEP). ← TRAP.**
Works on any STEP without a template, but it abandons the entire thesis: no reasons, no provenance, no refusal — "generation-camp with extra steps," and topology-fragile. **Do not build the core on this.**

**Decision to record:** the ingestion pipeline is Strategy 1. Name 2 and 3 explicitly as rejected so a future session doesn't rediscover them as "obvious."

## 2. Architecture — mostly reuse, two genuinely new pieces

Reuse map (what already exists and carries over unchanged):
- `rules.resolve` / the reasons model / `provenance` — the compile core.
- `PartTopology` (from `print_orientation.py`) — **promote this**: it's already a clean "part family as declarative data" abstraction. It was built for the DFM model but it's exactly the shape a family template wants. Lift it out of the out-of-core module into a core home (see §6).
- the `_build` seam / `day3_bracket`-style geometry authoring — templates author geometry here.
- `contract` (fingerprint, manifest, taxonomy), `store` (idempotent re-quote/audit), `service.submit` (the surface), `pipeline` (envelope), `validate` (independent post-build check).

The two NEW components:

**(A) Family Template Registry.** A library of parametric templates, one per catalog *family* (e.g. L-bracket, shaft collar, linear-rail bearing block, mounting plate, spacer/standoff, fastener). Each template declares its named dimensions, its geometry construction from those dimensions, and its editable parameters + the standards/relationships that constrain them. The existing bracket becomes the first registry entry, reframed as "L-bracket family template" rather than "the demo."

**(B) Catalog Dimension Adapter.** Parses a vendor/standard dimension source (CSV/JSON table, or a public standard's geometry) into a base resolved-values spec for a chosen SKU — the "base reasons" the user then edits. This isolates all source-specific parsing behind one boundary so the engine never sees vendor-format mess.

## 3. The edit layer (where the "vibe editor" lives — reuses existing loop)

User picks base SKU → adapter yields base spec → user's English edit → NL transcription (`ai_spec.py` pattern, still dimension-free) → a **delta** on the constraint spec → `resolve` recompiles → `validate` → manifest + export. The delta-on-a-base-spec framing is the new bit; everything downstream is the existing pipeline. The manifest's provenance already answers the killer question for this product: *"you changed the bore M4→M5; here's what else moved (clearance, edge margin, min wall) and why."* That diff-with-reasons is the feature the catalog distributors' "download the STEP and edit it yourself" flow can't offer.

## 4. The validation reframe — CONFORMANCE, not DFM

Under Product A the post-build check changes meaning. It is no longer "is this manufacturable" (that's the partner's DFM). It is **conformance**: (a) where the user did NOT edit, does the part still match the catalog part's published geometry (within tolerance)? (b) where they DID edit, does it satisfy the governing standard/fit (e.g. M5 clearance per ISO 273)? `validate.py`'s "re-derive from reasons, measure the built solid, don't trust the builder" machinery is the right engine for this — repoint it from DFM-style checks to conformance checks. This is a genuinely useful, honest guarantee to sell: *"edited where you asked, unchanged everywhere else, standards-correct — provably."*

## 5. Sourcing & legal (decide before scraping anything)

- **Start with STANDARDS-DEFINED families, whose geometry is PUBLIC.** Fasteners (ISO/DIN metric), motor mounts (NEMA), bearings, extrusion profiles, threads — these are the most-edited "catalog" parts AND their geometry is a public standard, not a proprietary catalog. The engine already encodes some of this (NEMA, M4, ISO fits) — so the standards knowledge already in `rules.py` is the *seed* of the template registry. This is both the tractable and the legally-clean first move.
- **Proprietary distributor catalogs (McMaster in particular) are ToS-hostile to scraping and litigious.** Do not scrape as an ingestion strategy. If a specific distributor's data is wanted, it comes via partnership/API, and that's a business-development conversation, not an engineering one. Misumi and some others expose more open parametric data — evaluate per-source.
- Net: the adapter's FIRST source is public standards, authored as templates; distributor SKUs are a later, permissioned expansion.

### 5a. AMENDMENT (2026-07-15 strategic checkpoint) — the family-SELECTION heuristic above is superseded; the LEGAL/sourcing rule is not

**What still holds, unchanged:** every dimension must come from a public standard or a representative/vendor-catalog source, never scraped from a proprietary distributor. That is a legal/sourcing rule and this amendment does not touch it.

**What's superseded:** §5's first bullet used "standards-defined" as BOTH the legal-sourcing test AND, implicitly, the family-PRIORITY test ("start with" reads as "build these first because they're valuable"). Five families and a real buyer confirmation later, that conflation turned out to be wrong. For the confirmed buyer — a custom-manufacturing SERVICE (Xometry/Protolabs/SendCutSend/Fictiv-class), not a catalog distributor (locked 2026-06-11a) — "standards-defined" and "economically live" are NEARLY DISJOINT:

- standards-defined + economically INERT: fasteners, nuts (a stock M6 screw is ~$0.15/same-day; nobody custom-machines one). Correctly built first as architecture proofs — they generalized the registry cleanly — but reclassified OUT-OF-CORE once the buyer was confirmed (see `CODEBASE_MAP.md`).
- NO governing standard + economically LIVE: shaft collar, standoff/spacer. Real fab-shop orders, no public dimensional standard to anchor them.
- BOTH: bracket (NEMA), mounting plate (VESA). These came out strongest without anyone planning it.

**The corrected rule:** the sweet spot is not "standard PARTS." It is **parts that MATE TO a standard INTERFACE** — the standard supplies the CONSTRAINT (a bolt pattern, a bore fit, a mounting profile); the BODY is the custom thing the fab shop actually makes and bills for. That's exactly where "this hole is here BECAUSE NEMA 17" has teeth, and exactly where a customer can't self-serve from a vendor's own dropdown configurator. Family selection going forward should screen for this shape, not for "is there an ISO/DIN number I can cite" alone — see `CODEBASE_MAP.md` Layer 5 for the current family-by-family disposition under this rule.

## 6. Build sequence for Claude Code (phased, first milestone is small)

1. **Promote `PartTopology` to a core module** (e.g. `part_model.py`) out of the out-of-core `print_orientation.py`, keeping the guard/map lockstep. This is the shared abstraction the registry needs; do it first, cleanly, with the single-ownership rule intact.
2. **First registry template + adapter, on ONE standards-defined family** — reframe the existing bracket as `L_bracket` family template driven by a dimension table, with a tiny CSV/JSON adapter yielding a base spec. Milestone: "load base SKU → compile → export," no editing yet. Prove the reuse works end-to-end before breadth.
3. **The edit delta** — English edit → spec delta → recompile → provenance diff → export. Milestone: the on-stage "change M4→M5, watch clearances move, with reasons" demo, now on a *catalog* part.
4. **Conformance validation** — repoint `validate.py` to the unchanged-matches / edited-satisfies-standard checks (§4).
5. **Second and third families** — prove the registry generalizes (a shaft collar and a mounting plate are good low-topology choices). Each new family is a template + adapter rows, not new engine code — that's the test that the architecture is right.

## 7. Conventions to preserve (carry these into Claude Code)

The project's discipline is its moat; keep it:
- **Single ownership** per `CODEBASE_MAP.md`; `test_no_duplication.py` enforces it. New concept → new owner + map row + guard row, same commit.
- **Purity:** pure layers never import the kernel/builder; re-derive, don't import kernel-bearing geometry (the `claims.py`/`validate.py` precedent).
- **Provenance + refusal are non-negotiable:** every output dimension carries its reason; invalid edits refuse with localized trade-offs, never guess.
- **Everything added is self-testing and in `run_all_tests.py`;** honest CONTAINER-VERIFIED vs MACHINE-VALIDATED labels; `# VERIFY` for any unverified number.
- **Determinism:** same reasons → same fingerprint; the golden gates catch drift; a moved locked part is always a logged decision.
- **The AI layer stays optional garnish** on a dimension-free spec — the integration surface (`service.submit`) is AI-free and total over hostile input.

---
*This brief is architecture and sequence only. It builds nothing. Hand it to Claude Code with `CODEBASE_MAP.md`, the bible, and the 2026-06-11a pivot record; the first PR is step 1 (promote `PartTopology`), reviewed against the conventions above.*
