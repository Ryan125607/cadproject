"""
day1_box.py  --  toolchain proof + validity check.

Day 1's job is still just: prove build123d -> OpenCascade -> file export works.
The box's dimensions are STILL hardcoded literals, on purpose. The bible forbids
literals in the *real* system -- but this box has no engineering reasons behind
it, so we do NOT pretend it does (that would be faking provenance, which is worse
than having none). Reasons arrive in Day 2. For now the box stays honestly dumb.

What's NEW vs. the first version: after exporting, we re-import the STEP and check
the geometry survived the round trip. A project about producing *correct* geometry
should confirm its files are valid CAD, not just that a file got written.
"""

from build123d import Box, export_step, export_stl, import_step

# 20mm x 20mm x 10mm. Literals -- intentional, Day 1 only.
box = Box(20, 20, 10)
print(f"Built a box. Volume = {box.volume:.1f} mm^3 (expected 4000.0)")

# STEP: exact B-rep geometry, lossless -- the format that matters for engineering.
export_step(box, "box.step")
# STL: triangle mesh, lossy -- what slicers/printers eat. Fine for a quick look.
export_stl(box, "box.stl")
print("Wrote box.step and box.stl")

# --- Validity check: is box.step a real, readable CAD file? ---
# Re-open the file we just wrote and confirm the volume came back unchanged.
reimported = import_step("box.step")
volumes_match = abs(box.volume - reimported.volume) < 1e-6  # tiny tolerance for float math
if volumes_match:
    print(f"Round-trip OK: re-imported STEP has volume {reimported.volume:.1f} mm^3. "
          "The file is valid, readable CAD.")
else:
    raise SystemExit(
        f"ROUND-TRIP FAILED: wrote {box.volume:.1f} but read back "
        f"{reimported.volume:.1f} mm^3. The export is not trustworthy."
    )
