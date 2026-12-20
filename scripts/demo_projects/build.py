"""Regenerate the generated demo projects in src/inkscape_mcp/demo_projects.

    uv run python scripts/demo_projects/build.py           # write the SVGs
    uv run python scripts/demo_projects/build.py --check   # fail if a file is stale

Only the files listed in DESIGNS are generated; the hand-made demos in the same
folder are left alone. manifest.json is maintained by hand (names, descriptions,
tags); --check also fails when a generated file is missing from it.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import designs_art
import designs_fab
import designs_info

OUT = Path(__file__).resolve().parents[2] / "src" / "inkscape_mcp" / "demo_projects"

DESIGNS = {
    "laser_box.svg": designs_fab.laser_box,
    "business_card.svg": designs_fab.business_card,
    "isometric_village.svg": designs_art.isometric_village,
    "star_tiling.svg": designs_art.star_tiling,
    "mandala.svg": designs_art.mandala,
    "animated_loader.svg": designs_art.animated_loader,
    "synthwave_poster.svg": designs_art.synthwave_poster,
    "sample_chart.svg": designs_info.sample_chart,
    "transit_map.svg": designs_info.transit_map,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Regenerate the generated demo projects.")
    parser.add_argument("--check", action="store_true", help="verify instead of writing")
    args = parser.parse_args()

    manifest_files = {
        p["file"] for p in json.loads((OUT / "manifest.json").read_text("utf-8"))["projects"]
    }
    problems = []
    for name, build in DESIGNS.items():
        svg = build()
        ET.fromstring(svg.encode("utf-8"))  # must be well-formed before it is written
        target = OUT / name
        if args.check:
            if not target.exists() or target.read_text("utf-8") != svg:
                problems.append(f"{name}: stale or missing, run build.py")
        else:
            target.write_text(svg, encoding="utf-8", newline="\n")
            print(f"wrote {name} ({len(svg.encode('utf-8')) / 1024:.1f} KB)")
        if name not in manifest_files:
            problems.append(f"{name}: not listed in manifest.json")
    for p in problems:
        print(p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
