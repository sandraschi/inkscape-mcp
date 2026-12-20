"""Illustration demos: isometric scene, star tiling, mandala, animated loader, poster."""

from __future__ import annotations

import math

from svgkit import Point
from svgkit import document
from svgkit import layer
from svgkit import num
from svgkit import polar
from svgkit import poly_path
from svgkit import pts
from svgkit import shade
from svgkit import text

# ---------------------------------------------------------------- isometric voxels

_MATERIALS = {
    "grass": ("#6fbf4a", "Ground"),
    "sand": ("#e8c98a", "Ground"),
    "water": ("#4aa8e0", "Ground"),
    "wall": ("#f1e3c8", "Buildings"),
    "door": ("#8b5a2b", "Buildings"),
    "window": ("#8fd3ff", "Buildings"),
    "roof": ("#c8553d", "Buildings"),
    "stone": ("#8a8f98", "Buildings"),
    "trunk": ("#7a4b26", "Nature"),
    "leaves": ("#2f8f46", "Nature"),
    "flower": ("#f472b6", "Nature"),
}


def _voxels() -> dict[tuple[int, int, int], str]:
    v: dict[tuple[int, int, int], str] = {}
    size = 12
    for x in range(size):
        for y in range(size):
            v[(x, y, 0)] = "grass"
    for x in range(7, size):
        v[(x, 3, 0)] = "sand"  # path from the door to the edge
    for x in range(1, 5):
        for y in range(8, 11):
            if (x, y) not in ((1, 8), (4, 10)):
                v[(x, y, 0)] = "water"
    for x in range(2, 7):  # house walls
        for y in range(2, 6):
            for z in range(1, 5):
                v[(x, y, z)] = "wall"
    v[(6, 3, 1)] = v[(6, 3, 2)] = "door"
    for w in ((6, 4, 3), (6, 2, 3), (3, 5, 3), (5, 5, 3), (3, 5, 2), (5, 5, 2)):
        v[w] = "window"
    for z, (x0, x1, y0, y1) in enumerate(((1, 7, 1, 6), (2, 6, 2, 5), (3, 5, 3, 4)), start=5):
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                v[(x, y, z)] = "roof"
    for z in (6, 7, 8):
        v[(5, 2, z)] = "stone"
    for z in (1, 2, 3):  # tree at the back right, clear of the door and path
        v[(10, 0, z)] = "trunk"
    for x in range(9, 12):
        for y in range(0, 2):
            for z in (4, 5):
                v[(x, y, z)] = "leaves"
    v[(10, 0, 6)] = "leaves"
    for f in ((8, 5, 1), (10, 5, 1), (7, 9, 1), (11, 10, 1)):
        v[f] = "flower"
    return v


def isometric_village() -> str:
    s = 18.0
    ox, oy = 330.0, 185.0  # scene spans oy-99 (chimney) to oy+225 (ground edge)

    def iso(x: float, y: float, z: float) -> Point:
        return ox + (x - y) * s * 0.866, oy + (x + y) * s * 0.5 - z * s

    voxels = _voxels()
    by_layer: dict[str, list[str]] = {"Ground": [], "Buildings": [], "Nature": []}
    for (x, y, z), mat in sorted(voxels.items(), key=lambda kv: (sum(kv[0]), kv[0][2])):
        color, lay = _MATERIALS[mat]
        faces = []
        if (x, y, z + 1) not in voxels:
            faces.append(
                ([(x, y, z + 1), (x + 1, y, z + 1), (x + 1, y + 1, z + 1), (x, y + 1, z + 1)], 1.0)
            )
        if (x + 1, y, z) not in voxels:
            faces.append(
                ([(x + 1, y, z), (x + 1, y + 1, z), (x + 1, y + 1, z + 1), (x + 1, y, z + 1)], 0.82)
            )
        if (x, y + 1, z) not in voxels:
            faces.append(
                ([(x, y + 1, z), (x + 1, y + 1, z), (x + 1, y + 1, z + 1), (x, y + 1, z + 1)], 0.66)
            )
        for corners, f in faces:
            by_layer[lay].append(
                f'    <polygon points="{pts(iso(*c) for c in corners)}" fill="{shade(color, f)}" '
                f'stroke="{shade(color, f * 0.9)}" stroke-width="0.4" stroke-linejoin="round"/>'
            )
    defs = (
        '    <linearGradient id="iso_sky" x1="0" y1="0" x2="0" y2="1">\n'
        '      <stop offset="0" stop-color="#bfe6ff"/>\n'
        '      <stop offset="1" stop-color="#fdf6e3"/>\n'
        "    </linearGradient>"
    )
    background = (
        '    <rect id="sky" width="660" height="480" fill="url(#iso_sky)"/>\n'
        f'    <ellipse id="ground_shadow" cx="{num(ox)}" cy="{num(oy + 12 * s * 0.5 + 40)}" '
        'rx="250" ry="34" fill="#0f172a" opacity="0.12"/>'
    )
    return document(
        660,
        480,
        doc_id="svg_iso_village",
        title="Isometric voxel cottage",
        desc="A cottage, pond and tree built from isometric voxels; one polygon per visible face.",
        defs=defs,
        layers=[
            layer("layer_background", "Background", background),
            *(
                layer(f"layer_{name.lower()}", name, "\n".join(body))
                for name, body in by_layer.items()
            ),
        ],
    )


# ---------------------------------------------------------------- star tiling


def _star(cx: float, cy: float, outer: float, rot: float = 0) -> list[Point]:
    """8-point star made of two overlapping squares ({8/2})."""
    inner = outer * math.cos(math.radians(45)) / math.cos(math.radians(22.5))
    return [polar(cx, cy, outer if k % 2 == 0 else inner, rot + k * 22.5) for k in range(16)]


def star_tiling() -> str:
    t = 80.0
    star = poly_path(_star(t / 2, t / 2, 30))
    inner_star = poly_path(_star(t / 2, t / 2, 17, 22.5))
    cross_pts = [polar(0, 0, 13 if k % 2 == 0 else 7, 45 + k * 45) for k in range(8)]
    corner_cross = " ".join(
        f'<path d="{poly_path([(cx + x, cy + y) for x, y in cross_pts])}" fill="#d4a017"/>'
        for cx, cy in ((0, 0), (t, 0), (0, t), (t, t))
    )
    defs = (
        # x/y = panel origin, so whole stars sit against the frame.
        f'    <pattern id="khatam_tile" x="30" y="30" width="{num(t)}" height="{num(t)}" '
        'patternUnits="userSpaceOnUse">\n'
        f'      <rect width="{num(t)}" height="{num(t)}" fill="#f6efe0"/>\n'
        f'      <path d="{star}" fill="#0f766e" stroke="#d4a017" stroke-width="2"/>\n'
        f'      <path d="{inner_star}" fill="#f6efe0"/>\n'
        f'      <circle cx="{num(t / 2)}" cy="{num(t / 2)}" r="5" fill="#d4a017"/>\n'
        f"      {corner_cross}\n"
        "    </pattern>"
    )
    panel = (
        '    <rect id="tiled_panel" x="30" y="30" width="480" height="400" fill="url(#khatam_tile)" '
        'stroke="#0f3d3a" stroke-width="6"/>'
    )
    # Construction view: one tile at 4x with the circle the star is drawn from.
    zx, zy, z = 560.0, 60.0, 3.0
    big = poly_path([(zx + x * z, zy + y * z) for x, y in _star(t / 2, t / 2, 30)])
    construction = "\n".join(
        [
            f'    <rect x="{num(zx)}" y="{num(zy)}" width="{num(t * z)}" height="{num(t * z)}" '
            'fill="#f6efe0" stroke="#94a3b8" stroke-width="1"/>',
            f'    <path id="star_construction" d="{big}" fill="#0f766e" opacity="0.85"/>',
            f'    <circle cx="{num(zx + t * z / 2)}" cy="{num(zy + t * z / 2)}" r="{num(30 * z)}" '
            'fill="none" stroke="#e11d48" stroke-width="1" stroke-dasharray="6,4"/>',
            f'    <path d="M {num(zx)},{num(zy + t * z / 2)} h {num(t * z)} M {num(zx + t * z / 2)},'
            f'{num(zy)} v {num(t * z)}" stroke="#e11d48" stroke-width="0.8" stroke-dasharray="4,4"/>',
            text(zx, zy + t * z + 26, "One tile, 3x: two squares", size=14, fill="#334155"),
            text(zx, zy + t * z + 44, "rotated 45 deg, inside one circle", size=14, fill="#334155"),
        ]
    )
    return document(
        830,
        460,
        doc_id="svg_star_tiling",
        title="Eight-point star tiling",
        desc="Seamless geometric pattern from an SVG <pattern> tile, with its construction.",
        defs=defs,
        layers=[
            layer("layer_pattern", "Pattern", panel),
            layer("layer_construction", "Construction", construction),
        ],
    )


# ---------------------------------------------------------------- mandala


def mandala() -> str:
    cx = cy = 300.0
    R, r, d = 140.0, 48.0, 82.0  # noqa: N806 - hypotrochoid; closes after 2*pi*r/gcd(R,r) = 24*pi
    period = 2 * math.pi * r / math.gcd(int(R), int(r))
    steps = 1800
    curve = []
    for i in range(steps + 1):
        th = period * i / steps
        curve.append(
            (
                cx + (R - r) * math.cos(th) + d * math.cos((R - r) / r * th),
                cy + (R - r) * math.sin(th) - d * math.sin((R - r) / r * th),
            )
        )
    defs = (
        '    <radialGradient id="mandala_bg" cx="0.5" cy="0.5" r="0.6">\n'
        '      <stop offset="0" stop-color="#1e1b4b"/>\n'
        '      <stop offset="1" stop-color="#020617"/>\n'
        "    </radialGradient>\n"
        '    <linearGradient id="mandala_stroke" x1="0" y1="0" x2="1" y2="1">\n'
        '      <stop offset="0" stop-color="#f0abfc"/>\n'
        '      <stop offset="0.5" stop-color="#67e8f9"/>\n'
        '      <stop offset="1" stop-color="#fde68a"/>\n'
        "    </linearGradient>"
    )
    petals = "\n".join(
        f'    <ellipse cx="{num(cx)}" cy="{num(cy - 232)}" rx="20" ry="46" '
        f'transform="rotate({num(k * 22.5)} {num(cx)} {num(cy)})" fill="#7c3aed" opacity="0.55" '
        'stroke="#c4b5fd" stroke-width="1.2"/>'
        for k in range(16)
    )
    # One dot in each gap between petals (petals sit at multiples of 22.5 deg).
    dots = "\n".join(
        f'    <circle cx="{num(x)}" cy="{num(y)}" r="4" fill="#fde68a"/>'
        for x, y in (polar(cx, cy, 205, 11.25 + k * 22.5) for k in range(16))
    )
    rose = [polar(cx, cy, 70 * abs(math.cos(3 * math.radians(a))) + 8, a) for a in range(0, 360, 2)]
    return document(
        600,
        600,
        doc_id="svg_mandala",
        title="Spirograph mandala",
        desc="Hypotrochoid curve, petal ring and rose curve: dense paths for simplify and stroke tools.",
        defs=defs,
        layers=[
            layer(
                "layer_bg",
                "Background",
                '    <rect width="600" height="600" fill="url(#mandala_bg)"/>',
            ),
            layer("layer_petals", "Petals", petals),
            layer(
                "layer_curve",
                "Spirograph",
                f'    <path id="spirograph" d="{poly_path(curve, closed=False)}" fill="none" '
                'stroke="url(#mandala_stroke)" stroke-width="1.1" opacity="0.95"/>',
            ),
            layer(
                "layer_center",
                "Center",
                f'    <path id="rose" d="{poly_path(rose)}" fill="#0891b2" opacity="0.8" '
                'stroke="#a5f3fc" stroke-width="1"/>\n'
                f'    <circle cx="{num(cx)}" cy="{num(cy)}" r="10" fill="#fde68a"/>\n' + dots,
            ),
        ],
    )


# ---------------------------------------------------------------- animated loader


def animated_loader() -> str:
    c = 200.0
    orbits = []
    for i, (radius, dur, color, size) in enumerate(
        ((70, 3, "#38bdf8", 9), (100, 5, "#a78bfa", 7), (130, 8, "#f472b6", 5))
    ):
        orbits.append(
            f'    <circle cx="{num(c)}" cy="{num(c)}" r="{radius}" fill="none" stroke="#1e293b" stroke-width="1"/>\n'
            f'    <g id="orbit_{i}">\n'
            # Static 120 deg offset on the dot, so the still frame (Inkscape does not
            # play SMIL) is balanced too; the group carries the animation.
            f'      <circle cx="{num(c + radius)}" cy="{num(c)}" r="{size}" fill="{color}" '
            f'transform="rotate({i * 120} {num(c)} {num(c)})"/>\n'
            f'      <animateTransform attributeName="transform" type="rotate" '
            f'from="0 {num(c)} {num(c)}" to="360 {num(c)} {num(c)}" '
            f'dur="{dur}s" repeatCount="indefinite"/>\n'
            "    </g>"
        )
    arc_len = 2 * math.pi * 40
    core = (
        f'    <circle id="pulse" cx="{num(c)}" cy="{num(c)}" r="22" fill="#38bdf8" opacity="0.9">\n'
        '      <animate attributeName="r" values="18;26;18" dur="1.6s" repeatCount="indefinite"/>\n'
        '      <animate attributeName="opacity" values="0.6;1;0.6" dur="1.6s" repeatCount="indefinite"/>\n'
        "    </circle>\n"
        f'    <circle id="progress_arc" cx="{num(c)}" cy="{num(c)}" r="40" fill="none" stroke="#e2e8f0" '
        f'stroke-width="4" stroke-linecap="round" stroke-dasharray="{num(arc_len)}" '
        f'stroke-dashoffset="{num(arc_len * 0.7)}" transform="rotate(-90 {num(c)} {num(c)})">\n'
        f'      <animate attributeName="stroke-dashoffset" values="{num(arc_len)};0;{num(arc_len)}" '
        'dur="2.4s" repeatCount="indefinite"/>\n'
        "    </circle>\n"
        + text(c, 370, "loading", size=18, fill="#94a3b8", anchor="middle", text_id="label")
    )
    return document(
        400,
        400,
        doc_id="svg_loader",
        title="Animated SVG loader (SMIL)",
        desc="Orbiting dots, a pulsing core and a drawing arc, animated with SMIL. Plays in browsers.",
        layers=[
            layer(
                "layer_bg",
                "Background",
                '    <rect width="400" height="400" rx="24" fill="#0b1120"/>',
            ),
            layer("layer_orbits", "Orbits", "\n".join(orbits)),
            layer("layer_core", "Core", core),
        ],
    )


# ---------------------------------------------------------------- synthwave poster


def synthwave_poster() -> str:
    W, H = 600.0, 900.0  # noqa: N806 - poster width, height
    horizon = 560.0
    sun_cx, sun_cy, sun_r = 300.0, 370.0, 150.0
    defs = "\n".join(
        [
            '    <linearGradient id="poster_sky" x1="0" y1="0" x2="0" y2="1">',
            '      <stop offset="0" stop-color="#0b0230"/>',
            '      <stop offset="0.55" stop-color="#5b1a7a"/>',
            '      <stop offset="1" stop-color="#ff6a3d"/>',
            "    </linearGradient>",
            '    <linearGradient id="poster_sun" x1="0" y1="0" x2="0" y2="1">',
            '      <stop offset="0" stop-color="#ffe259"/>',
            '      <stop offset="1" stop-color="#ff2e88"/>',
            "    </linearGradient>",
            '    <clipPath id="sun_slices">',
            # Solid top as one rect (abutting rects leave anti-aliased hairlines),
            # then slices that thin out towards the horizon.
            f'      <rect x="0" y="{num(sun_cy - sun_r - 5)}" width="{num(W)}" height="125"/>',
            *(
                f'      <rect x="0" y="{num(sun_cy - sun_r + i * 30)}" width="{num(W)}" '
                f'height="{num(30 - (i - 3) * 4)}"/>'
                for i in range(4, 10)
            ),
            "    </clipPath>",
            '    <filter id="neon_glow" x="-20%" y="-50%" width="140%" height="200%">',
            '      <feGaussianBlur stdDeviation="6" result="blur"/>',
            '      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>',
            "    </filter>",
        ]
    )
    stars = "\n".join(
        f'    <circle cx="{num((k * 137.5) % W)}" cy="{num((k * 61.3) % (horizon - 200))}" '
        f'r="{1.4 if k % 5 == 0 else 0.8}" fill="#ffffff" opacity="{0.4 + (k % 4) * 0.15:.2f}"/>'
        for k in range(70)
    )
    mountains = poly_path(
        [
            (0, horizon),
            (70, 495),
            (140, 530),
            (230, 478),
            (310, 528),
            (390, 488),
            (470, 522),
            (540, 492),
            (W, 512),
            (W, horizon),
        ]  # fmt: skip
    )
    grid = []
    for i in range(-12, 13):  # lines converging on the vanishing point
        grid.append(f"M {num(W / 2)},{num(horizon)} L {num(W / 2 + i * 90)},{num(H)}")
    y, step = horizon, 6.0
    while y < H:  # horizontal lines spaced like a receding floor
        grid.append(f"M 0,{num(y)} H {num(W)}")
        step *= 1.32
        y += step
    scene = "\n".join(
        [
            f'    <rect id="sky" width="{num(W)}" height="{num(horizon)}" fill="url(#poster_sky)"/>',
            stars,
            f'    <circle id="sun" cx="{num(sun_cx)}" cy="{num(sun_cy)}" r="{num(sun_r)}" '
            'fill="url(#poster_sun)" clip-path="url(#sun_slices)"/>',
            f'    <path id="mountains" d="{mountains}" fill="#1a0b3d" stroke="#ff2e88" stroke-width="1.5"/>',
            f'    <rect id="floor" y="{num(horizon)}" width="{num(W)}" height="{num(H - horizon)}" fill="#0b0230"/>',
            f'    <path id="floor_grid" d="{" ".join(grid)}" stroke="#ff2e88" stroke-width="1.6" '
            'fill="none" opacity="0.85"/>',
        ]
    )
    type_layer = "\n".join(
        [
            text(
                W / 2,
                150,
                "NEON TIDES",
                size=84,
                weight="900",
                anchor="middle",
                fill="#67e8f9",
                extra=' filter="url(#neon_glow)" letter-spacing="4"',
                text_id="title",
            ),  # fmt: skip
            text(
                W / 2,
                200,
                "LIVE AT HARBOUR HALL",
                size=26,
                anchor="middle",
                fill="#fde68a",
                extra=' letter-spacing="8"',
                text_id="subtitle",
            ),  # fmt: skip
            text(
                W / 2,
                835,
                "SATURDAY  ·  DOORS 21:00  ·  A FICTIONAL BAND",
                size=17,
                anchor="middle",
                fill="#f0abfc",
                extra=' letter-spacing="3"',
                text_id="footer",
            ),  # fmt: skip
        ]
    )
    return document(
        W,
        H,
        doc_id="svg_poster",
        title="Synthwave gig poster",
        desc="Gradient sky, clipped striped sun, perspective grid and glowing title (filter).",
        defs=defs,
        layers=[layer("layer_scene", "Scene", scene), layer("layer_type", "Type", type_layer)],
    )
