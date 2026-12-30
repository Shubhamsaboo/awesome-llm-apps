# FDM 3D Printing Design Rules Reference

Practical baseline rules for functional desktop FDM prints (0.4 mm nozzle,
0.20 mm layer height, PLA or PETG). Adjust proportionally for 0.6 mm nozzles.

## 1. Wall & Shell Thickness

| Use case | 0.4 mm nozzle | 0.6 mm nozzle | Notes |
| --- | --- | --- | --- |
| Minimum printable non-structural wall | 0.8 mm (2 perimeters) | 1.2 mm (2 perimeters) | Fragile; avoid for brackets or clips |
| Standard enclosure / organizer wall | 1.6 mm (4 perimeters) | 1.8 mm (3 perimeters) | Rigid without excess infill |
| Load-bearing bracket / clamp | 2.4–3.2 mm | 2.4–3.6 mm | Pair with chamfers/fillets at inner corners |

## 2. Mating Clearances (Per Side)

| Fit type | Clearance per side | Typical application |
| --- | --- | --- |
| Tight press-fit | 0.08–0.12 mm | Magnet pockets, metal dowel pins (printer-tuned) |
| Snug / snap-fit | 0.15–0.20 mm | Friction-fit lids, portafilter/tool cradles |
| Slip-fit / sliding | 0.25–0.35 mm | Dovetails, sliding drawers, Gridfinity bins |
| Print-in-place hinge / gear | 0.35–0.50 mm | Moving joints printed assembled |

## 3. Fastener Holes (Vertical Axis, Standard 0.4 mm Nozzle)

| Screw size | Nominal OD | Close clearance hole | Loose clearance hole | Heat-set insert bore (typical brass) |
| --- | --- | --- | --- | --- |
| M2 | 2.0 mm | 2.2 mm | 2.4 mm | 3.2 mm |
| M2.5 | 2.5 mm | 2.7 mm | 2.9 mm | 3.8 mm |
| M3 | 3.0 mm | 3.2 mm | 3.4 mm | 4.6 mm |
| M4 | 4.0 mm | 4.3 mm | 4.5 mm | 5.6 mm |
| M5 | 5.0 mm | 5.3 mm | 5.5 mm | 6.4 mm |

## 4. Overhangs, Bridges & Orientation

- **45° rule:** overhangs steeper than 45° from vertical sag unless supported or cooled aggressively. Replace 90° undersides with 45° chamfers wherever geometry allows.
- **Layer-line strength:** FDM prints are weakest across Z layer boundaries. Orient brackets and hooks on their side so bending loads run along continuous XY perimeters rather than pulling layers apart.
- **Horizontal holes:** teardrop top roofs or small flat tops prevent drooping on horizontal bolt holes.
- **Bed contact:** aim for at least 15–25 mm² of flat Z=0 contact (or add a chamfered foot / brim) on tall narrow parts.

## 5. Parametric Slider Annotations (`# [min:step:max]`)

When writing parametric `build123d` scripts, place adjustable dimensions at the
top of `main.py` with explicit bounds so users can tune fit locally without
re-prompting:

```python
desk_thickness = 27.8  # [18:0.2:40]
wall_thickness = 3.2   # [1.6:0.4:6.0]
fit_clearance = 0.25   # [0.15:0.05:0.5]
```

Always keep the slider minimum above 2× nozzle diameter for walls and above
0.10 mm for FDM mating clearances.
