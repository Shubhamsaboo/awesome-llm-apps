#!/usr/bin/env python3
"""
cad_check.py — deterministic offline printability checker for STL meshes
(binary and ASCII) and parametric Python CAD scripts (build123d / CadQuery /
outprinted slider scripts).

Python 3.10+, standard library only, zero network calls, read-only.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import os
import re
import struct
import sys
from collections import Counter
from typing import Any

SLIDER_RE = re.compile(
    r"#\s*\[\s*([+-]?\d+(?:\.\d+)?)\s*:\s*([+-]?\d+(?:\.\d+)?)\s*:\s*([+-]?\d+(?:\.\d+)?)\s*\]"
)
WALL_NAME_RE = re.compile(r"(?:^|_)(?:wall|shell|rib|thickness|web|flange)(?:_|$)", re.IGNORECASE)
CLEARANCE_NAME_RE = re.compile(
    r"(?:^|_)(?:clearance|tolerance|tol|gap|play|slop|fit_gap)(?:_|$)", re.IGNORECASE
)
BED_RE = re.compile(r"^(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)$", re.IGNORECASE)

QUANT = 1e-4  # 0.1 micron vertex snap for topological edge matching


def parse_bed(spec: str) -> tuple[float, float, float]:
    m = BED_RE.match(spec.strip())
    if not m:
        raise ValueError(f"invalid --bed format {spec!r}; expected WxDxH like 256x256x256")
    dims = tuple(float(m.group(i)) for i in (1, 2, 3))
    if any(d <= 0 for d in dims):
        raise ValueError(f"--bed dimensions must be positive, got {spec!r}")
    return dims  # type: ignore[return-value]


def _quant_vertex(v: tuple[float, float, float]) -> tuple[int, int, int]:
    return (round(v[0] / QUANT), round(v[1] / QUANT), round(v[2] / QUANT))


def _is_binary_stl(data: bytes) -> bool:
    if len(data) < 84:
        return False
    tri_count = struct.unpack_from("<I", data, 80)[0]
    expected = 84 + tri_count * 50
    if expected == len(data):
        return True
    # Fall back to ASCII check if size does not match exact binary header
    head = data[:256].lstrip()
    return not head.startswith(b"solid")


def parse_stl(path: str) -> tuple[str, list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]]:
    with open(path, "rb") as fh:
        data = fh.read()
    if not data:
        raise ValueError("STL file is empty")

    if _is_binary_stl(data):
        tri_count = struct.unpack_from("<I", data, 80)[0]
        expected = 84 + tri_count * 50
        if len(data) < expected:
            raise ValueError(
                f"truncated binary STL: header declares {tri_count} triangles ({expected} bytes), file has {len(data)} bytes"
            )
        tris = []
        offset = 84
        for _ in range(tri_count):
            vals = struct.unpack_from("<12fH", data, offset)
            v1 = (vals[3], vals[4], vals[5])
            v2 = (vals[6], vals[7], vals[8])
            v3 = (vals[9], vals[10], vals[11])
            tris.append((v1, v2, v3))
            offset += 50
        return "binary", tris

    text = data.decode("utf-8", errors="replace")
    verts: list[tuple[float, float, float]] = []
    tris = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.lower().startswith("vertex "):
            parts = line.split()
            if len(parts) != 4:
                raise ValueError(f"malformed ASCII STL vertex line: {line!r}")
            verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
            if len(verts) == 3:
                tris.append((verts[0], verts[1], verts[2]))
                verts.clear()
    if not tris:
        raise ValueError("no triangles found in ASCII STL")
    return "ascii", tris


def _cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def check_stl(
    path: str,
    bed: tuple[float, float, float],
    overhang_deg: float,
    infill: float,
    density: float,
) -> dict[str, Any]:
    fmt, tris = parse_stl(path)
    findings: list[dict[str, Any]] = []

    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    for tri in tris:
        for x, y, z in tri:
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if z < min_z:
                min_z = z
            if z > max_z:
                max_z = z

    size_x = max_x - min_x
    size_y = max_y - min_y
    size_z = max_z - min_z

    undirected_edges: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    directed_edges: Counter[tuple[tuple[int, int, int], tuple[int, int, int]]] = Counter()
    degenerate = 0
    signed_vol_mm3 = 0.0
    total_area_mm2 = 0.0
    overhang_area_mm2 = 0.0
    bed_contact_area_mm2 = 0.0

    # Downward normal z threshold for overhang angle from vertical:
    # Vertical wall has nz = 0; horizontal ceiling has nz = -1.
    # An overhang of `overhang_deg` from vertical has nz < -sin(overhang_deg).
    overhang_nz_limit = -math.sin(math.radians(overhang_deg))

    for v1, v2, v3 in tris:
        e1 = _sub(v2, v1)
        e2 = _sub(v3, v1)
        n = _cross(e1, e2)
        n_len = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
        if n_len < 1e-9:
            degenerate += 1
            continue

        area = 0.5 * n_len
        total_area_mm2 += area
        signed_vol_mm3 += _dot(v1, _cross(v2, v3)) / 6.0

        nz = n[2] / n_len
        z_max_tri = max(v1[2], v2[2], v3[2])
        z_min_tri = min(v1[2], v2[2], v3[2])

        # First-layer bed contact: downward-facing face resting on min_z
        if nz < -0.95 and (z_max_tri - min_z) <= 0.25:
            bed_contact_area_mm2 += area
        elif nz < overhang_nz_limit and (z_min_tri - min_z) > 0.2:
            overhang_area_mm2 += area

        q1, q2, q3 = _quant_vertex(v1), _quant_vertex(v2), _quant_vertex(v3)
        for a, b in ((q1, q2), (q2, q3), (q3, q1)):
            if a == b:
                continue
            directed_edges[(a, b)] += 1
            key = (a, b) if a < b else (b, a)
            undirected_edges[key] += 1

    boundary_edges = sum(1 for c in undirected_edges.values() if c == 1)
    non_manifold_edges = sum(1 for c in undirected_edges.values() if c > 2)
    flipped_edge_pairs = sum(1 for (a, b), c in directed_edges.items() if c > 1)

    if boundary_edges > 0:
        findings.append({
            "severity": "high",
            "kind": "open-mesh",
            "metric": f"{boundary_edges} boundary edges",
            "why": "Open boundary edges mean the STL is not watertight; slicers may drop layers or misclassify inside vs outside.",
            "fix": "Close open shells or verify boolean unions in the CAD source before re-exporting STL.",
        })

    if non_manifold_edges > 0:
        findings.append({
            "severity": "high",
            "kind": "non-manifold",
            "metric": f"{non_manifold_edges} non-manifold edges",
            "why": "Edges shared by 3 or more triangles create ambiguous solid boundaries that slicers handle unpredictably.",
            "fix": "Avoid zero-thickness touching edges or coincident faces; overlap solids by 0.05 mm before boolean union.",
        })

    if signed_vol_mm3 < -1e-6:
        findings.append({
            "severity": "high",
            "kind": "inverted-normals",
            "metric": f"signed volume {signed_vol_mm3 / 1000.0:.2f} cm3",
            "why": "Negative signed volume indicates inverted triangle winding (inside-out mesh).",
            "fix": "Recalculate outward face normals before slicing.",
        })

    if flipped_edge_pairs > 0 and boundary_edges == 0 and non_manifold_edges == 0:
        findings.append({
            "severity": "medium",
            "kind": "inconsistent-winding",
            "metric": f"{flipped_edge_pairs} inconsistently oriented shared edges",
            "why": "Adjacent triangles disagree on winding order, which can confuse slicer infill detection.",
            "fix": "Unify triangle winding order across the mesh.",
        })

    if degenerate > 0:
        findings.append({
            "severity": "low",
            "kind": "degenerate-triangles",
            "metric": f"{degenerate} zero-area triangles",
            "why": "Zero-area slivers add mesh noise and can trigger boolean or slicer warnings.",
            "fix": "Clean duplicate vertices or raise export tessellation tolerance slightly.",
        })

    fits_normal = size_x <= bed[0] and size_y <= bed[1] and size_z <= bed[2]
    fits_rotated = size_y <= bed[0] and size_x <= bed[1] and size_z <= bed[2]
    if not (fits_normal or fits_rotated):
        findings.append({
            "severity": "high",
            "kind": "exceeds-bed",
            "metric": f"{size_x:.1f}x{size_y:.1f}x{size_z:.1f} mm vs bed {bed[0]:.0f}x{bed[1]:.0f}x{bed[2]:.0f} mm",
            "why": "The part exceeds the configured build volume even when rotated 90 degrees in XY.",
            "fix": "Split the part into interlocking pieces with alignment pins/dovetails or scale down.",
        })

    overhang_pct = (overhang_area_mm2 / total_area_mm2 * 100.0) if total_area_mm2 > 0 else 0.0
    if overhang_area_mm2 > 25.0:
        findings.append({
            "severity": "medium" if overhang_pct >= 5.0 else "low",
            "kind": "overhangs",
            "metric": f"{overhang_area_mm2:.1f} mm2 ({overhang_pct:.1f}% of surface) steeper than {overhang_deg:.0f} deg",
            "why": "Steep downward-facing surfaces off the build plate droop without supports.",
            "fix": "Reorient the part onto a flat face, replace 90-degree ledges with 45-degree chamfers, or enable supports.",
        })

    if bed_contact_area_mm2 < 15.0 and total_area_mm2 > 100.0:
        findings.append({
            "severity": "medium",
            "kind": "low-bed-contact",
            "metric": f"{bed_contact_area_mm2:.1f} mm2 first-layer contact",
            "why": "Very small first-layer contact area increases warping and bed-detachment risk.",
            "fix": "Lay a larger flat face on Z=0, add a flat chamfered base, or enable a brim in the slicer.",
        })

    vol_cm3 = abs(signed_vol_mm3) / 1000.0
    est_mass_g = vol_cm3 * max(0.05, min(1.0, infill)) * density

    return {
        "file": path,
        "kind": "stl",
        "format": fmt,
        "metrics": {
            "triangles": len(tris),
            "degenerate_triangles": degenerate,
            "bounding_box_mm": [round(size_x, 2), round(size_y, 2), round(size_z, 2)],
            "bed_mm": [round(bed[0], 1), round(bed[1], 1), round(bed[2], 1)],
            "fits_bed": fits_normal or fits_rotated,
            "watertight": boundary_edges == 0 and non_manifold_edges == 0 and signed_vol_mm3 > 0,
            "boundary_edges": boundary_edges,
            "non_manifold_edges": non_manifold_edges,
            "surface_area_mm2": round(total_area_mm2, 2),
            "bed_contact_mm2": round(bed_contact_area_mm2, 2),
            "overhang_mm2": round(overhang_area_mm2, 2),
            "overhang_pct": round(overhang_pct, 2),
            "solid_volume_cm3": round(vol_cm3, 3),
            "estimated_mass_g": round(est_mass_g, 1),
        },
        "findings": findings,
        "summary": _summarize(findings),
    }


def _eval_numeric(node: ast.AST) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        val = _eval_numeric(node.operand)
        if val is None:
            return None
        return -val if isinstance(node.op, ast.USub) else val
    return None


def check_python_cad(path: str, nozzle: float) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        source = fh.read()

    lines = source.splitlines()
    findings: list[dict[str, Any]] = []
    params: list[dict[str, Any]] = []

    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        findings.append({
            "severity": "high",
            "kind": "syntax-error",
            "line": exc.lineno or 1,
            "why": f"Python CAD script has a syntax error: {exc.msg}",
            "fix": "Fix the syntax error before building the geometry.",
        })
        return {
            "file": path,
            "kind": "python-cad",
            "metrics": {"nozzle_mm": nozzle, "parameters": 0, "sliders": 0},
            "parameters": params,
            "findings": findings,
            "summary": _summarize(findings),
        }

    min_wall_high = round(nozzle * 2.0, 2)
    min_wall_med = round(nozzle * 3.0, 2)

    for node in tree.body:
        name: str | None = None
        val_node: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            val_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            name = node.target.id
            val_node = node.value

        if not name or val_node is None:
            continue
        val = _eval_numeric(val_node)
        if val is None:
            continue

        lineno = node.lineno
        raw_line = lines[lineno - 1] if 1 <= lineno <= len(lines) else ""
        slider_match = SLIDER_RE.search(raw_line)
        slider_info: dict[str, float] | None = None

        if slider_match:
            lo = float(slider_match.group(1))
            step = float(slider_match.group(2))
            hi = float(slider_match.group(3))
            slider_info = {"min": lo, "step": step, "max": hi}

            if lo >= hi:
                findings.append({
                    "severity": "high",
                    "kind": "invalid-slider-range",
                    "parameter": name,
                    "line": lineno,
                    "why": f"Slider range [{lo}:{step}:{hi}] has min >= max.",
                    "fix": f"Ensure min < max for `{name}`.",
                })
            if step <= 0:
                findings.append({
                    "severity": "high",
                    "kind": "invalid-slider-step",
                    "parameter": name,
                    "line": lineno,
                    "why": f"Slider step {step} must be positive.",
                    "fix": f"Use a positive step (for example 0.2 or 0.5) for `{name}`.",
                })
            if lo < hi and not (lo <= val <= hi):
                findings.append({
                    "severity": "high",
                    "kind": "default-outside-slider",
                    "parameter": name,
                    "line": lineno,
                    "why": f"Default `{name} = {val}` lies outside declared slider bounds [{lo}:{step}:{hi}].",
                    "fix": f"Adjust the default value or widen the slider range to include {val}.",
                })
            if step > 0 and lo < hi and step > (hi - lo):
                findings.append({
                    "severity": "medium",
                    "kind": "slider-step-too-large",
                    "parameter": name,
                    "line": lineno,
                    "why": f"Slider step {step} is larger than the entire span ({hi - lo:.2f}).",
                    "fix": f"Reduce step size so `{name}` has multiple usable increments.",
                })

        if WALL_NAME_RE.search(name):
            if val <= 0:
                findings.append({
                    "severity": "high",
                    "kind": "non-positive-wall",
                    "parameter": name,
                    "line": lineno,
                    "why": f"Wall parameter `{name} = {val}` must be positive.",
                    "fix": f"Set `{name}` to at least {min_wall_med} mm for a {nozzle} mm nozzle.",
                })
            elif val < min_wall_high:
                findings.append({
                    "severity": "high",
                    "kind": "thin-wall",
                    "parameter": name,
                    "line": lineno,
                    "why": f"`{name} = {val} mm` is thinner than 2 perimeters ({min_wall_high} mm) for a {nozzle} mm nozzle and may fail to slice or snap.",
                    "fix": f"Increase `{name}` to at least {min_wall_med} mm (3 perimeters) or {round(nozzle * 4, 2)} mm for structural walls.",
                })
            elif val < min_wall_med:
                findings.append({
                    "severity": "medium",
                    "kind": "marginal-wall",
                    "parameter": name,
                    "line": lineno,
                    "why": f"`{name} = {val} mm` is below 3 perimeters ({min_wall_med} mm) for a {nozzle} mm nozzle.",
                    "fix": f"Consider raising `{name}` to {min_wall_med}–{round(nozzle * 4, 2)} mm for functional prints.",
                })

            if slider_info and slider_info["min"] < min_wall_high:
                findings.append({
                    "severity": "medium",
                    "kind": "slider-allows-thin-wall",
                    "parameter": name,
                    "line": lineno,
                    "why": f"Slider minimum {slider_info['min']} mm allows `{name}` to drop below 2 perimeters ({min_wall_high} mm).",
                    "fix": f"Raise the slider minimum for `{name}` to at least {min_wall_high} mm.",
                })

        if CLEARANCE_NAME_RE.search(name):
            if val <= 0:
                findings.append({
                    "severity": "high",
                    "kind": "zero-clearance",
                    "parameter": name,
                    "line": lineno,
                    "why": f"`{name} = {val} mm` leaves zero or negative clearance; FDM mating parts will fuse together.",
                    "fix": f"Set `{name}` to 0.20–0.30 mm for slip-fit FDM parts (or 0.10–0.15 mm for press-fit).",
                })
            elif val < 0.15:
                findings.append({
                    "severity": "medium",
                    "kind": "tight-clearance",
                    "parameter": name,
                    "line": lineno,
                    "why": f"`{name} = {val} mm` is a tight press-fit for standard FDM printers and may bind across filament brands.",
                    "fix": f"Use 0.20–0.30 mm for hand-assembled sliding fits unless a press-fit is intentional.",
                })

        params.append({
            "name": name,
            "value": val,
            "line": lineno,
            "slider": slider_info,
        })

    return {
        "file": path,
        "kind": "python-cad",
        "metrics": {
            "nozzle_mm": nozzle,
            "parameters": len(params),
            "sliders": sum(1 for p in params if p["slider"] is not None),
        },
        "parameters": params,
        "findings": findings,
        "summary": _summarize(findings),
    }


def _summarize(findings: list[dict[str, Any]]) -> dict[str, Any]:
    by_sev: Counter[str] = Counter(f["severity"] for f in findings)
    by_kind: Counter[str] = Counter(f["kind"] for f in findings)
    return {
        "total": len(findings),
        "by_severity": dict(sorted(by_sev.items())),
        "by_kind": dict(sorted(by_kind.items())),
        "offline": True,
    }


def format_text(report: dict[str, Any]) -> str:
    lines = [f"CAD Print Check: {report['file']} ({report['kind']})"]
    m = report["metrics"]
    if report["kind"] == "stl":
        bb = m["bounding_box_mm"]
        lines.append(
            f"  Triangles: {m['triangles']} | Box: {bb[0]} x {bb[1]} x {bb[2]} mm | "
            f"Watertight: {m['watertight']} | Est. mass: {m['estimated_mass_g']} g"
        )
        lines.append(
            f"  Bed contact: {m['bed_contact_mm2']} mm2 | Overhangs: {m['overhang_mm2']} mm2 ({m['overhang_pct']}%)"
        )
    else:
        lines.append(
            f"  Nozzle: {m['nozzle_mm']} mm | Parameters: {m['parameters']} | Sliders: {m['sliders']}"
        )

    findings = report["findings"]
    if not findings:
        lines.append("  No static printability issues found.")
        return "\n".join(lines)

    order = {"high": 0, "medium": 1, "low": 2}
    for f in sorted(findings, key=lambda item: order.get(item["severity"], 9)):
        loc = f"line {f['line']}" if "line" in f else f.get("metric", "")
        target = f"{f['parameter']} ({loc})" if "parameter" in f else loc
        lines.append(f"  [{f['severity'].upper()}] {f['kind']} — {target}")
        lines.append(f"    Why: {f['why']}")
        lines.append(f"    Fix: {f['fix']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline printability checker for STL meshes and parametric Python CAD scripts."
    )
    parser.add_argument("path", help="Path to an .stl mesh or parametric .py CAD script")
    parser.add_argument("--nozzle", type=float, default=0.4, help="Nozzle diameter in mm (default: 0.4)")
    parser.add_argument("--bed", default="256x256x256", help="Build plate WxDxH in mm (default: 256x256x256)")
    parser.add_argument("--overhang", type=float, default=45.0, help="Overhang angle limit in degrees (default: 45)")
    parser.add_argument("--infill", type=float, default=0.25, help="Effective fill ratio for mass estimate (default: 0.25)")
    parser.add_argument("--density", type=float, default=1.24, help="Filament density in g/cm3 (default: 1.24 PLA)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.nozzle <= 0:
        print("error: --nozzle must be positive", file=sys.stderr)
        return 2
    if not (0.0 < args.overhang < 90.0):
        print("error: --overhang must be between 0 and 90 degrees", file=sys.stderr)
        return 2

    try:
        bed = parse_bed(args.bed)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not os.path.isfile(args.path):
        print(f"error: file not found: {args.path}", file=sys.stderr)
        return 2

    ext = os.path.splitext(args.path)[1].lower()
    try:
        if ext == ".stl":
            report = check_stl(args.path, bed, args.overhang, args.infill, args.density)
        elif ext == ".py":
            report = check_python_cad(args.path, args.nozzle)
        else:
            print(f"error: unsupported file extension {ext!r} (expected .stl or .py)", file=sys.stderr)
            return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_text(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
