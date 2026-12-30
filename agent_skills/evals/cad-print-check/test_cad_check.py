#!/usr/bin/env python3
"""Deterministic unit tests for agent_skills/cad-print-check/scripts/cad_check.py."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "cad-print-check", "scripts", "cad_check.py")
)
sys.path.insert(0, os.path.dirname(SCRIPT))
import cad_check  # noqa: E402


def _box_triangles(
    x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, invert: bool = False
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
    p000 = (x0, y0, z0)
    p100 = (x1, y0, z0)
    p110 = (x1, y1, z0)
    p010 = (x0, y1, z0)
    p001 = (x0, y0, z1)
    p101 = (x1, y0, z1)
    p111 = (x1, y1, z1)
    p011 = (x0, y1, z1)
    tris = [
        # Bottom (-Z)
        (p000, p010, p110), (p000, p110, p100),
        # Top (+Z)
        (p001, p101, p111), (p001, p111, p011),
        # Front (-Y)
        (p000, p100, p101), (p000, p101, p001),
        # Back (+Y)
        (p010, p011, p111), (p010, p111, p110),
        # Left (-X)
        (p000, p001, p011), (p000, p011, p010),
        # Right (+X)
        (p100, p110, p111), (p100, p111, p101),
    ]
    if invert:
        tris = [(a, c, b) for (a, b, c) in tris]
    return tris


def _write_binary_stl(path: str, tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]) -> None:
    buf = bytearray(84 + len(tris) * 50)
    buf[:12] = b"unit-test   "
    struct.pack_into("<I", buf, 80, len(tris))
    offset = 84
    for v1, v2, v3 in tris:
        struct.pack_into(
            "<12fH",
            buf,
            offset,
            0.0, 0.0, 0.0,
            *v1, *v2, *v3,
            0,
        )
        offset += 50
    with open(path, "wb") as fh:
        fh.write(buf)


def _write_ascii_stl(path: str, tris: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]) -> None:
    lines = ["solid cube"]
    for v1, v2, v3 in tris:
        lines.append("  facet normal 0 0 0")
        lines.append("    outer loop")
        for v in (v1, v2, v3):
            lines.append(f"      vertex {v[0]} {v[1]} {v[2]}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid cube")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


class TestCadPrintCheck(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _p(self, name: str) -> str:
        return os.path.join(self.tmp.name, name)

    def test_clean_watertight_binary_stl(self) -> None:
        stl = self._p("cube.stl")
        _write_binary_stl(stl, _box_triangles(0, 0, 0, 20, 20, 20))
        report = cad_check.check_stl(stl, (256.0, 256.0, 256.0), 45.0, 0.25, 1.24)
        self.assertEqual(report["format"], "binary")
        self.assertTrue(report["metrics"]["watertight"])
        self.assertEqual(report["metrics"]["triangles"], 12)
        self.assertEqual(report["metrics"]["bounding_box_mm"], [20.0, 20.0, 20.0])
        self.assertAlmostEqual(report["metrics"]["solid_volume_cm3"], 8.0, places=3)
        self.assertAlmostEqual(report["metrics"]["bed_contact_mm2"], 400.0, places=1)
        self.assertEqual(report["findings"], [])

    def test_ascii_stl_and_open_mesh_detection(self) -> None:
        stl = self._p("open.stl")
        # Remove one face so 4 boundary edges remain
        tris = _box_triangles(0, 0, 0, 30, 30, 10)[:-2]
        _write_ascii_stl(stl, tris)
        report = cad_check.check_stl(stl, (256.0, 256.0, 256.0), 45.0, 0.25, 1.24)
        self.assertEqual(report["format"], "ascii")
        self.assertFalse(report["metrics"]["watertight"])
        self.assertEqual(report["metrics"]["boundary_edges"], 4)
        kinds = {f["kind"] for f in report["findings"]}
        self.assertIn("open-mesh", kinds)

    def test_inverted_normals_and_oversized_bed(self) -> None:
        stl = self._p("inverted_big.stl")
        _write_binary_stl(stl, _box_triangles(0, 0, 0, 300, 300, 50, invert=True))
        report = cad_check.check_stl(stl, (256.0, 256.0, 256.0), 45.0, 0.25, 1.24)
        kinds = {f["kind"] for f in report["findings"]}
        self.assertIn("inverted-normals", kinds)
        self.assertIn("exceeds-bed", kinds)
        self.assertFalse(report["metrics"]["fits_bed"])

    def test_overhang_detection(self) -> None:
        stl = self._p("overhang.stl")
        # Box floating 10 mm above Z=0 with a second box touching Z=0 creates a flat horizontal overhang
        tris = _box_triangles(0, 0, 0, 10, 10, 10) + _box_triangles(20, 0, 10, 40, 20, 20)
        _write_binary_stl(stl, tris)
        report = cad_check.check_stl(stl, (256.0, 256.0, 256.0), 45.0, 0.25, 1.24)
        self.assertGreater(report["metrics"]["overhang_mm2"], 390.0)
        kinds = {f["kind"] for f in report["findings"]}
        self.assertIn("overhangs", kinds)

    def test_python_cad_slider_wall_and_clearance_checks(self) -> None:
        py = self._p("main.py")
        with open(py, "w", encoding="utf-8") as fh:
            fh.write(
                "\n".join([
                    "desk_thickness = 45.0  # [18:0.2:40]",
                    "wall_thickness = 0.6   # [0.4:0.2:4.0]",
                    "fit_clearance = 0.0    # [0.0:0.05:0.4]",
                    "good_width = 60.0      # [40:1:100]",
                    "bad_range = 10.0       # [20:1:10]",
                ]) + "\n"
            )
        report = cad_check.check_python_cad(py, nozzle=0.4)
        by_param = {(f.get("parameter"), f["kind"]) for f in report["findings"]}
        self.assertIn(("desk_thickness", "default-outside-slider"), by_param)
        self.assertIn(("wall_thickness", "thin-wall"), by_param)
        self.assertIn(("wall_thickness", "slider-allows-thin-wall"), by_param)
        self.assertIn(("fit_clearance", "zero-clearance"), by_param)
        self.assertIn(("bad_range", "invalid-slider-range"), by_param)

    def test_clean_python_cad_script(self) -> None:
        py = self._p("clean.py")
        with open(py, "w", encoding="utf-8") as fh:
            fh.write(
                "\n".join([
                    "desk_thickness = 27.8  # [18:0.2:40]",
                    "wall_thickness = 2.4   # [1.6:0.4:6.0]",
                    "fit_clearance = 0.25   # [0.15:0.05:0.5]",
                ]) + "\n"
            )
        report = cad_check.check_python_cad(py, nozzle=0.4)
        self.assertEqual(report["metrics"]["sliders"], 3)
        self.assertEqual(report["findings"], [])

    def test_cli_json_output(self) -> None:
        stl = self._p("cli.stl")
        _write_binary_stl(stl, _box_triangles(0, 0, 0, 10, 10, 10))
        proc = subprocess.run(
            [sys.executable, SCRIPT, stl, "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["kind"], "stl")
        self.assertTrue(payload["summary"]["offline"])


if __name__ == "__main__":
    unittest.main()
