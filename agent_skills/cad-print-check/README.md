# 🖨️ CAD Print Check

Deterministic pre-slice printability auditor for 3D printing `.stl` meshes and parametric Python CAD scripts (`build123d`, `CadQuery`, and `outprinted` slider scripts). Runs 100% offline with Python standard library only.

## What it checks

### STL meshes (binary & ASCII)
- **Manifold & watertightness:** exact half-edge pairing audit (boundary edges, non-manifold edges, inverted normals, degenerate triangles)
- **Overhangs:** downward-facing area exceeding 45° above the build plate
- **Bed adhesion:** first-layer contact area and tipping risk
- **Build volume & mass:** checks fit against your printer bed (`--bed 256x256x256`) and estimates solid volume and filament grams

### Parametric Python CAD scripts (`.py`)
- **Slider range validation:** checks `# [min:step:max]` annotations (used by [outprinted](https://github.com/outprinted/outprinted) and parametric CAD templates) for inverted bounds, non-positive steps, or out-of-range defaults
- **FDM wall thickness:** flags wall/shell/rib dimensions below 2× or 3× nozzle diameter
- **Mating clearances:** flags zero, negative, or sub-0.15 mm FDM fit tolerances

## Quick usage

```bash
python3 scripts/cad_check.py part.stl --nozzle 0.4 --bed 256x256x256 --json
python3 scripts/cad_check.py main.py --nozzle 0.4 --json
```

## Pairing with a live CAD workbench

This skill performs fast, deterministic static checks locally. For interactive 3D rendering, live parameter sliders, MuJoCo physics, local FEA stress tests, and built-in OrcaSlicer slicing on `build123d` scripts, see [outprinted](https://github.com/outprinted/outprinted) (described in `references/interactive-cad-workflow.md`).
