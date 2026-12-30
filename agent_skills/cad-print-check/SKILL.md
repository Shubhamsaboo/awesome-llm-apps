---
name: cad-print-check
description: >-
  Audits 3D printing STL meshes and parametric Python CAD scripts (build123d,
  CadQuery, outprinted) for printability defects before slicing: open
  non-manifold edges, inverted normals, unsupported overhangs above 45 degrees,
  weak bed contact, build-plate overflow, thin walls below nozzle multiples,
  tight FDM clearances, and invalid parametric slider bounds. Use when the user
  asks to check an STL for 3D printing, verify a build123d or CAD part before
  slicing, inspect overhangs or watertightness, audit parametric tolerances or
  wall thicknesses, or check whether a 3D model will print cleanly. Runs
  completely offline with Python stdlib only.
license: Apache-2.0
compatibility: "Python 3.10+. Completely offline; uses Python standard library only with no network access."
metadata:
  author: "Aner Cohen"
  version: "1.0.0"
  source: "https://github.com/Shubhamsaboo/awesome-llm-apps"
---

# CAD Print Check

Run deterministic pre-slice printability checks on one STL mesh (binary or
ASCII) or one parametric Python CAD script (`build123d`, `CadQuery`, or
`outprinted` slider scripts) before committing filament to a printer.

This is a local static checker. It inspects geometry and parameter definitions
directly from disk without modifying source files or calling external slicers.

## When to use

- The user asks whether an `.stl` file is watertight, manifold, or ready to print
- The user wants overhang, bed-contact, bounding-box, or filament-mass estimates on an STL
- The user asks to audit a `build123d` or `CadQuery` Python CAD script for thin walls, tight tolerances, or broken `# [min:step:max]` slider ranges
- The user wants a pre-slice sanity check before opening OrcaSlicer, Bambu Studio, or PrusaSlicer

## When not to use

- Generating G-code directly (use a slicer such as OrcaSlicer, Bambu Studio, or PrusaSlicer)
- Sculpting organic meshes in Blender or ZBrush
- Running finite-element structural stress simulations (FEA) or rigid-body physics

## Select the target file

Inspect the file path the user provides. If multiple `.stl` or `.py` CAD files
exist in the folder and none was named, ask which file to check rather than
scanning the whole machine.

Supported inputs:

- Binary and ASCII `.stl` meshes
- Parametric Python CAD scripts (`.py`) using `build123d`, `CadQuery`, or `# [min:step:max]` slider annotations

## Run the offline check

From this skill directory:

```bash
python3 scripts/cad_check.py /path/to/part.stl --nozzle 0.4 --bed 256x256x256 --json
python3 scripts/cad_check.py /path/to/main.py --nozzle 0.4 --json
```

Optional flags:

- `--nozzle <mm>`: extruder nozzle diameter in millimeters (default `0.4`)
- `--bed <WxDxH>`: printer build volume in millimeters (default `256x256x256`)
- `--overhang <deg>`: maximum unsupported overhang angle from vertical (default `45`)
- `--infill <ratio>`: estimated effective fill fraction for mass estimate (default `0.25`)
- `--density <g/cm3>`: filament density in g/cm³ (default `1.24` for PLA; `1.27` for PETG)

The checker makes no network calls and writes nothing to disk.

### STL checks performed

- **Watertightness / manifoldness:** counts directed half-edges; flags boundary edges (used once) and non-manifold edges (used 3+ times)
- **Normal orientation:** computes signed mesh volume; flags inverted normals when signed volume is negative
- **Degenerate geometry:** counts zero-area triangles
- **Build-volume fit:** verifies bounding box fits inside `--bed` (checking X/Y rotation as well)
- **Overhang area:** measures downward-facing surface area exceeding `--overhang` degrees above the bed (`z > 0.2 mm`)
- **Bed contact:** measures first-layer contact area (`z <= 0.25 mm`) and flags parts with negligible contact likely to tip or detach
- **Mass estimate:** reports solid volume (cm³) and rough filament mass (g)

### Parametric Python CAD checks performed

- **Slider bounds (`# [min:step:max]`):** parses numeric variable assignments and checks `min < max`, `step > 0`, and `min <= default <= max`
- **Wall thickness:** flags wall/shell/rib parameters thinner than `2 * nozzle` (high) or `3 * nozzle` (medium)
- **Mating clearances:** flags clearance/tolerance/gap parameters `<= 0` (high) or `< 0.15 mm` (medium) for FDM printing
- **Printability heuristics:** flags tiny fillet/chamfer radii or suspiciously large spans lacking clearance parameters

## Report findings

Read `references/fdm-design-rules.md` before recommending concrete dimension
changes. Lead with high-severity findings (non-manifold meshes, out-of-range
sliders, walls thinner than 2 perimeters), then medium and low items.

For each finding, state:

1. Severity and check kind (with source line for `.py` scripts or exact metrics for `.stl` files)
2. Why it causes a failed print or broken model
3. The concrete numeric fix (for example, increasing `wall_thickness` from `0.6 mm` to `1.6 mm` for four 0.4 mm perimeters)

When the user wants live interactive 3D sliders, visual multi-angle inspection,
physics/FEA simulation, or built-in OrcaSlicer slicing for `build123d` parts,
consult `references/interactive-cad-workflow.md`.
