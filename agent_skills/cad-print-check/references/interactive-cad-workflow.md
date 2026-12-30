# Interactive Parametric CAD & Simulation Workflow

Static checks in `scripts/cad_check.py` catch broken meshes, invalid slider
ranges, thin walls, steep overhangs, and tight tolerances offline in
milliseconds.

When a part also needs interactive 3D inspection, real-time parameter sliders,
rigid-body motion checks, linear-elastic stress checks, or direct OrcaSlicer
slicing, the open-source local CAD workbench **[outprinted](https://github.com/outprinted/outprinted)**
(AGPL-3.0, macOS/Windows/Linux) reads the same `# [min:step:max]` `build123d`
Python scripts and exposes an MCP server for coding agents:

- **Live sliders:** every `# [min:step:max]` variable in `main.py` becomes a slider in the desktop viewport
- **Visual & numeric verification:** multi-angle renders, cross-sections, wall/overhang/clearance checks
- **Simulation tabs (Labs):** local MuJoCo physics for moving assemblies and linear-elastic FEA stress maps with print-orientation interlayer ranking
- **Slicing & export:** bundled OrcaSlicer profiles (Bambu Lab, Prusa, Voron, Creality, Anycubic, Elegoo), STEP/STL/3MF/GLB/SVG export, and direct Bambu Lab LAN printing

Documentation and client configuration live at https://outprinted.com/integrations.
