"""Small helpers for writing Inkscape-friendly SVG demo documents.

Every document gets the Inkscape and sodipodi namespaces, a namedview with the
document unit, and real Inkscape layers (``inkscape:groupmode="layer"``), so the
demos behave like files made in Inkscape: layers show in the Layers dialog and
the layer tools of this server can address them by id.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from collections.abc import Sequence

Point = tuple[float, float]

NAMESPACES = (
    'xmlns="http://www.w3.org/2000/svg" '
    'xmlns:xlink="http://www.w3.org/1999/xlink" '
    'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
    'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"'
)


def num(v: float) -> str:
    """Compact number: 2 decimals at most, no trailing zeros, never "-0"."""
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def pts(points: Iterable[Point]) -> str:
    return " ".join(f"{num(x)},{num(y)}" for x, y in points)


def poly_path(points: Sequence[Point], closed: bool = True) -> str:
    """Path data for a polyline / polygon."""
    head, *rest = points
    d = f"M {num(head[0])},{num(head[1])} L " + pts(rest)
    return d + (" Z" if closed else "")


def polar(cx: float, cy: float, r: float, deg: float) -> Point:
    a = math.radians(deg)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def layer(layer_id: str, label: str, body: str, hidden: bool = False) -> str:
    style = ' style="display:none"' if hidden else ""
    return (
        f'  <g inkscape:groupmode="layer" id="{layer_id}" inkscape:label="{esc(label)}"{style}>\n'
        f"{body}\n  </g>"
    )


def document(
    width: float,
    height: float,
    *,
    title: str,
    desc: str,
    layers: Sequence[str],
    defs: str = "",
    unit: str = "px",
    doc_id: str = "svg_demo",
) -> str:
    """A complete SVG document; viewBox is in ``unit`` (1 user unit = 1 unit)."""
    size = f'width="{num(width)}{unit if unit != "px" else ""}" height="{num(height)}{unit if unit != "px" else ""}"'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
        f'<svg {NAMESPACES} id="{doc_id}" version="1.1" {size} '
        f'viewBox="0 0 {num(width)} {num(height)}">\n'
        f"  <title>{esc(title)}</title>\n"
        f"  <desc>{esc(desc)}</desc>\n"
        f'  <sodipodi:namedview id="namedview" inkscape:document-units="{unit}" '
        'pagecolor="#ffffff" bordercolor="#666666" showgrid="false"/>\n'
        f'  <defs id="defs">\n{defs}\n  </defs>\n' + "\n".join(layers) + "\n</svg>\n"
    )


def text(
    x: float,
    y: float,
    content: str,
    *,
    size: float,
    fill: str = "#111111",
    weight: str = "normal",
    anchor: str = "start",
    family: str = "'Segoe UI', Arial, sans-serif",
    extra: str = "",
    text_id: str = "",
) -> str:
    id_attr = f' id="{text_id}"' if text_id else ""
    return (
        f'    <text{id_attr} x="{num(x)}" y="{num(y)}" font-family="{family}" '
        f'font-size="{num(size)}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}"{extra}>{esc(content)}</text>'
    )


def shade(hex_color: str, factor: float) -> str:
    """Darken (<1) or lighten (>1) a #rrggbb colour."""
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    if factor >= 1:
        f = factor - 1
        r, g, b = (round(c + (255 - c) * f) for c in (r, g, b))
    else:
        r, g, b = (round(c * factor) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"
