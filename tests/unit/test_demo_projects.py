"""The shipped demo projects: manifest, file validity, generator freshness, box joints."""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from inkscape_mcp.services import project_store

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / "scripts" / "demo_projects"
MANIFEST = json.loads((project_store.SEED_DIR / "manifest.json").read_text(encoding="utf-8"))
DEMOS = MANIFEST["projects"]
INKSCAPE_NS = "{http://www.inkscape.org/namespaces/inkscape}"


def test_manifest_slugs_and_files_are_unique():
    assert len({d["slug"] for d in DEMOS}) == len(DEMOS)
    assert len({d["file"] for d in DEMOS}) == len(DEMOS)
    assert len(DEMOS) >= 14


@pytest.mark.parametrize("demo", DEMOS, ids=[d["slug"] for d in DEMOS])
def test_demo_is_a_valid_layered_svg(demo):
    path = project_store.SEED_DIR / demo["file"]
    svg = path.read_text(encoding="utf-8")
    project_store.validate_svg(svg)
    root = ET.fromstring(svg)
    layers = [g for g in root.iter() if g.get(f"{INKSCAPE_NS}groupmode") == "layer"]
    assert layers, f"{demo['file']} has no Inkscape layer"
    assert demo["name"] and demo["description"] and demo["tags"]


def test_generated_demos_match_the_generator():
    """A hand edit to a generated SVG would be lost on the next build."""
    r = subprocess.run(
        [sys.executable, str(GENERATOR / "build.py"), "--check"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr


def test_laser_box_joints_mate():
    """Each joint pairs a notched edge with a full one, segment for segment."""
    sys.path.insert(0, str(GENERATOR))  # lives in scripts/, not the package
    try:
        designs_fab = importlib.import_module("designs_fab")
    finally:
        sys.path.remove(str(GENERATOR))
    t = 3.0
    for length in (100.0, 70.0, 50.0):
        a = designs_fab._depths(length, 10.0, t, notch_even=True)
        b = designs_fab._depths(length, 10.0, t, notch_even=False)
        assert len(a) % 2 == 1
        assert all(x + y == t for x, y in zip(a, b, strict=True))
    outline = designs_fab._panel_outline(100.0, 70.0, [a, a, a, a], kerf=0.15)
    xs = [p[0] for p in outline]
    assert min(xs) == pytest.approx(0.0) and max(xs) == pytest.approx(100.0)
