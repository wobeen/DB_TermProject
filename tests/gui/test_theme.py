"""Design-system guards: colours live only in theme.py, the compare series stay colour-blind-safe."""

import itertools
import math
import re
from pathlib import Path

from scouting.gui import theme

GUI = Path(__file__).resolve().parents[2] / "scouting" / "gui"

# Machado, Oliveira & Fernandes (2009), severity 1.0, applied in linear RGB
CVD = {
    "protan": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "deutan": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.011820, 0.042940, 0.968881)),
    "tritan": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.303900)),
}


def _linear(hex_color):
    out = []
    for i in (1, 3, 5):
        c = int(hex_color[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return out


def _lab(rgb):
    x = 0.4124 * rgb[0] + 0.3576 * rgb[1] + 0.1805 * rgb[2]
    y = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    z = 0.0193 * rgb[0] + 0.1192 * rgb[1] + 0.9505 * rgb[2]

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x / 0.95047), f(y), f(z / 1.08883)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def _simulate(hex_color, matrix):
    rgb = _linear(hex_color)
    return _lab([max(0.0, min(1.0, sum(m * c for m, c in zip(row, rgb)))) for row in matrix])


def _contrast(a, b):
    def lum(h):
        r, g, b_ = _linear(h)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_palette_matches_the_reference():
    assert (theme.PRIMARY, theme.PRIMARY_FILL, theme.SECONDARY) == ("#1A56DB", "#E8F0FE", "#9EC5FE")
    assert (theme.INK, theme.MUTED, theme.BORDER, theme.PAGE, theme.CARD) == (
        "#0F172A", "#64748B", "#E2E8F0", "#F5F7FA", "#FFFFFF")
    assert _contrast(theme.MUTED, theme.CARD) >= 4.5 and _contrast(theme.PRIMARY, theme.PRIMARY_FILL) >= 4.5


def test_views_never_hardcode_colours():
    hex_colour = re.compile(r"#[0-9A-Fa-f]{6}\b")
    offenders = [f"{path.name}:{n}" for path in sorted(GUI.rglob("*.py")) if path.name != "theme.py"
                 for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if hex_colour.search(line)]
    assert offenders == []


def test_compare_series_are_blue_led_and_colour_blind_safe():
    assert theme.SERIES[0] == theme.PRIMARY and len(set(theme.SERIES)) == 4
    assert len(set(theme.SERIES_MARKERS)) == len(set(theme.SERIES_GLYPHS)) == 4      # 색 말고 모양으로도 구분
    for name, matrix in CVD.items():
        worst = min(math.dist(_simulate(a, matrix), _simulate(b, matrix))
                    for a, b in itertools.combinations(theme.SERIES, 2))
        assert worst >= 25, (name, worst)
    for color, text in zip(theme.SERIES, theme.SERIES_TEXT):                        # 칩 글씨
        assert _contrast(color, text) >= 4.5, color
    assert theme.ERROR not in theme.SERIES                                           # 빨강은 오류에만
