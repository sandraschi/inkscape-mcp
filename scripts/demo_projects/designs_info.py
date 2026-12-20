"""Information design demos: sample-data chart, fictional transit map."""

from __future__ import annotations

from svgkit import document
from svgkit import layer
from svgkit import num
from svgkit import polar
from svgkit import pts
from svgkit import text

# ---------------------------------------------------------------- chart

# Invented numbers for the demo, labelled as sample data on the chart itself.
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_VALUES = [42, 51, 47, 63, 70, 66, 74, 81, 77, 90, 96, 104]
_SHARES = [
    ("SVG", 46, "#2563eb"),
    ("PNG", 27, "#0ea5e9"),
    ("PDF", 18, "#f59e0b"),
    ("DXF", 9, "#10b981"),
]


def _donut_slice(cx: float, cy: float, r_out: float, r_in: float, a0: float, a1: float) -> str:
    large = 1 if a1 - a0 > 180 else 0
    (x0, y0), (x1, y1) = polar(cx, cy, r_out, a0), polar(cx, cy, r_out, a1)
    (x2, y2), (x3, y3) = polar(cx, cy, r_in, a1), polar(cx, cy, r_in, a0)
    return (
        f"M {num(x0)},{num(y0)} A {num(r_out)},{num(r_out)} 0 {large} 1 {num(x1)},{num(y1)} "
        f"L {num(x2)},{num(y2)} A {num(r_in)},{num(r_in)} 0 {large} 0 {num(x3)},{num(y3)} Z"
    )


def sample_chart() -> str:
    left, top, cw, ch = 70.0, 110.0, 460.0, 300.0
    vmax = 120
    axes = []
    for v in range(0, vmax + 1, 20):
        y = top + ch - ch * v / vmax
        axes.append(
            f'    <path d="M {num(left)},{num(y)} H {num(left + cw)}" stroke="#e2e8f0" stroke-width="1"/>'
        )
        axes.append(text(left - 10, y + 4, str(v), size=12, fill="#64748b", anchor="end"))
    bars = []
    bw = cw / len(_VALUES)
    for i, (m, v) in enumerate(zip(_MONTHS, _VALUES, strict=True)):
        h = ch * v / vmax
        x = left + i * bw + bw * 0.18
        color = "#2563eb" if v == max(_VALUES) else "#93c5fd"
        bars.append(
            f'    <rect id="bar_{m.lower()}" x="{num(x)}" y="{num(top + ch - h)}" '
            f'width="{num(bw * 0.64)}" height="{num(h)}" rx="3" fill="{color}"/>'
        )
        bars.append(text(x + bw * 0.32, top + ch + 20, m, size=12, fill="#475569", anchor="middle"))
    peak_i = _VALUES.index(max(_VALUES))
    px = left + peak_i * bw + bw / 2
    bars.append(
        text(
            px,
            top + ch - ch * max(_VALUES) / vmax - 8,
            str(max(_VALUES)),
            size=13,
            weight="bold",
            fill="#1d4ed8",
            anchor="middle",
        )  # fmt: skip
    )
    cx, cy, r_out, r_in = 700.0, 250.0, 105.0, 62.0
    donut, legend = [], []
    angle = -90.0
    for k, (name, share, color) in enumerate(_SHARES):
        a1 = angle + 360 * share / 100
        donut.append(
            f'    <path id="slice_{name.lower()}" d="{_donut_slice(cx, cy, r_out, r_in, angle, a1)}" '
            f'fill="{color}" stroke="#ffffff" stroke-width="2"/>'
        )
        angle = a1
        ly = 390 + k * 22
        legend.append(
            f'    <rect x="620" y="{num(ly - 11)}" width="12" height="12" rx="2" fill="{color}"/>'
        )
        legend.append(text(640, ly, f"{name}  {share}%", size=13, fill="#334155"))
    total = f"{sum(_VALUES):,}"  # same data as the bars, so the two charts agree
    donut.append(text(cx, cy - 2, total, size=26, weight="bold", fill="#0f172a", anchor="middle"))
    donut.append(text(cx, cy + 20, "exports", size=13, fill="#64748b", anchor="middle"))
    header = "\n".join(
        [
            '    <rect id="card" x="10" y="10" width="830" height="500" rx="16" fill="#ffffff" '
            'stroke="#e2e8f0" stroke-width="1.5"/>',
            text(40, 56, "Vector exports per month", size=24, weight="bold", fill="#0f172a"),
            text(40, 80, "Sample data, invented for this demo", size=14, fill="#94a3b8"),
            text(620, 115, "By format", size=15, weight="bold", fill="#0f172a"),
        ]
    )
    return document(
        850,
        520,
        doc_id="svg_chart",
        title="Sample chart: bars and donut",
        desc="Bar chart with gridlines and a donut chart with legend, from sample data.",
        layers=[
            layer("layer_card", "Card", header),
            layer("layer_axes", "Grid and axes", "\n".join(axes)),
            layer("layer_bars", "Bars", "\n".join(bars)),
            layer("layer_donut", "Donut", "\n".join(donut + legend)),
        ],
    )


# ---------------------------------------------------------------- transit map

# Lines run at 0, 45 or 90 degrees; shared points are interchanges.
_LINES = {
    "red": ("#e11d48", "Harbour Line", [(80, 300), (320, 300), (420, 200), (720, 200), (820, 100)]),
    "blue": ("#2563eb", "Foundry Line", [(420, 580), (420, 400), (320, 300), (320, 100)]),
    "green": (
        "#16a34a",
        "Canal Line",
        [(120, 520), (300, 520), (420, 400), (620, 400), (720, 300), (720, 80)],
    ),  # fmt: skip
    "yellow": ("#eab308", "Quarry Line", [(560, 560), (560, 140), (500, 80)]),
}
_STATIONS = [
    (80, 300, "Westgate"), (200, 300, "Mill Lane"), (320, 300, "Central"),
    (500, 200, "Library"), (560, 200, "Market"), (720, 200, "Harbour"), (820, 100, "Lighthouse"),
    (420, 580, "South Park"), (420, 480, "Brickworks"), (420, 400, "Foundry"),
    (320, 200, "Museum"), (320, 100, "North Hill"),
    (120, 520, "Old Town"), (220, 520, "Canal Street"), (560, 400, "Gardens"),
    (670, 350, "Ropewalk"), (720, 80, "Pier"),
    (560, 560, "Stadium"), (560, 480, "Quarry Road"), (560, 300, "Arts Quarter"),
    (500, 80, "Observatory"),
]  # fmt: skip


def _on_segment(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> bool:
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    within = min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(
        a[1], b[1]
    )
    return abs(cross) < 1e-6 and within


def _lines_at(p: tuple[float, float]) -> int:
    return sum(
        any(_on_segment(p, a, b) for a, b in zip(route, route[1:], strict=False))
        for _, _, route in _LINES.values()
    )


def transit_map() -> str:
    river = (
        '    <path id="river" d="M 0,440 C 160,400 260,470 400,450 S 640,360 760,420 S 880,470 900,450" '
        'fill="none" stroke="#bae6fd" stroke-width="46" stroke-linecap="round"/>\n'
        + text(780, 478, "River Wend", size=13, fill="#0369a1", extra=' font-style="italic"')
    )
    lines = "\n".join(
        f'    <polyline id="line_{key}" points="{pts(route)}" fill="none" stroke="{color}" '
        'stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/>'
        for key, (color, _, route) in _LINES.items()
    )
    stations, labels = [], []
    for i, (x, y, name) in enumerate(_STATIONS):
        hub = _lines_at((x, y)) > 1
        stations.append(
            f'    <circle id="st_{i}" cx="{x}" cy="{y}" r="{10 if hub else 6}" fill="#ffffff" '
            f'stroke="#0f172a" stroke-width="{3.5 if hub else 2.5}"/>'
        )
        labels.append(
            text(
                x + 14,
                y - 10,
                name,
                size=14 if hub else 12.5,
                weight="bold" if hub else "normal",
                fill="#0f172a",
            )  # fmt: skip
        )
    legend = [
        '    <rect x="40" y="560" width="300" height="118" rx="10" fill="#ffffff" stroke="#cbd5e1"/>'
    ]
    for k, (color, name, _) in enumerate(_LINES.values()):
        y = 586 + k * 24
        legend.append(
            f'    <path d="M 58,{y - 5} h 34" stroke="{color}" stroke-width="8" stroke-linecap="round"/>'
        )
        legend.append(text(104, y, name, size=13, fill="#0f172a"))
    title = "\n".join(
        [
            text(40, 50, "Riverton Metro", size=28, weight="bold", fill="#0f172a"),
            text(
                40, 72, "A fictional city. Interchanges are drawn larger.", size=13, fill="#64748b"
            ),
        ]
    )
    return document(
        900,
        700,
        doc_id="svg_transit_map",
        title="Transit map (fictional city)",
        desc="45-degree metro diagram: four lines, interchanges, river, legend.",
        layers=[
            layer(
                "layer_base",
                "Base",
                '    <rect width="900" height="700" fill="#f8fafc"/>\n' + river,
            ),
            layer("layer_lines", "Lines", lines),
            layer("layer_stations", "Stations", "\n".join(stations)),
            layer("layer_labels", "Labels", "\n".join(labels)),
            layer("layer_legend", "Legend and title", "\n".join(legend) + "\n" + title),
        ],
    )
