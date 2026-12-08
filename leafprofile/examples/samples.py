"""Original, deterministic drawings for the fictional collection."""

from math import cos, pi, sin


TAXA = {
    "reed": "澄针叶", "fan": "圆幕叶", "saw": "霜齿叶", "heart": "云肩叶",
}


def specimen(width, teeth, shoulder, branches, phase=0.0):
    """Create a 300-unit leaf with 48 samples per edge and optional vein strokes."""
    def half(t):
        return width * sin(pi * t) ** .83 * (1 + shoulder * (1 - 2 * t))

    n = 48
    outline = [[0.0, 0.0]]
    for side, indices in ((1, range(1, n)), (-1, range(n - 1, 0, -1))):
        for i in indices:
            t = i / n
            texture = 1 + teeth * cos(2 * pi * 10 * t + phase * side)
            outline.append([300 * t, side * 300 * half(t) * texture])
        if side == 1:
            outline.append([300.0, 0.0])
    veins = []
    if branches is not None:
        veins.append({"kind": "midrib", "points": [[0, 0], [150, 0], [300, 0]]})
        for i in range(branches):
            t = .18 + .60 * (i + .5) / branches
            end = t + .048
            offset = 300 * half(end) * .62 * (-1 if i % 2 else 1)
            veins.append({"kind": "branch", "points": [[300 * t, 0], [300 * end, offset]]})
    return {"outline": outline, "base": 0, "tip": n, "veins": veins}


RECIPES = {
    "reed": (.105, .013, -.12, 3),
    "fan": (.333, .018, -.08, 6),
    "saw": (.29, .24, -.06, 10),
    "heart": (.43, .06, .87, 8),
}


def references():
    for taxon, (width, teeth, shoulder, branches) in RECIPES.items():
        for i, perturbation in enumerate((-.008, .008), 1):
            yield {
                "id": f"{taxon}-{i}", "taxon": taxon, "title": f"{TAXA[taxon]} · 参照 {i}",
                "sketch": specimen(width + perturbation, teeth, shoulder, branches, i * .13),
            }


def trials():
    return [
        {"id": "needle", "title": "试片 A · 细长", "sketch": specimen(.108, .017, -.11, 3, .23)},
        {"id": "frost", "title": "试片 B · 密齿", "sketch": specimen(.29, .235, -.02, 10, .19)},
        {"id": "no-veins", "title": "试片 C · 无脉草图", "sketch": specimen(.434, .06, .84, None)},
        {"id": "outside", "title": "试片 D · 库外宽形", "sketch": specimen(.96, .06, -.11, 15)},
        {"id": "between", "title": "试片 E · 细宽之间", "sketch": specimen(.219, .015, -.1, None)},
    ]
