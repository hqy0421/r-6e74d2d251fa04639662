"""Outline and vein descriptors, with sections in the raw drawing frame."""

from dataclasses import dataclass
from math import hypot
from statistics import mean

from .geometry import DrawingError, Frame, bounds_at, signed_area


GRID = 64
PROFILE_STATIONS = (8, 16, 24, 32, 40, 48, 56)
CHANNELS = ("proportion", "margin", "veins")


@dataclass(frozen=True)
class Profile:
    groups: dict
    evidence: dict


def roughness(spans, step):
    deviations = []
    for i in range(1 + step, GRID - step):
        left, here, right = spans[i - step], spans[i], spans[i + step]
        residual = mean(abs(y - (x + z) / 2) for x, y, z in zip(left, here, right))
        deviations.append((residual, i))
    peak = max(deviations)[1]
    return mean(value for value, _ in deviations), peak


def describe(sketch):
    frame = Frame.of(sketch)
    edge = tuple(map(frame.normalize, sketch.edge))
    spans = {i: bounds_at(edge, i / GRID) for i in range(1, GRID)}
    if any(span is None for span in spans.values()):
        raise DrawingError("标记轴上的截面不完整。")
    widths = {i: hi - lo for i, (lo, hi) in spans.items()}
    if max(widths.values()) < .01:
        raise DrawingError("有效宽度太小，无法比较。")
    fine, fine_at = roughness(spans, 2)
    coarse, coarse_at = roughness(spans, 7)
    widest_at = max(widths, key=widths.get)

    def section(i):
        return [frame.draw(i / GRID, y) for y in spans[i]]

    groups = {
        "proportion": (abs(signed_area(edge)), *(widths[i] for i in PROFILE_STATIONS)),
        "margin": (fine, coarse),
        "veins": None,
    }
    evidence = {
        "proportion": {"area": groups["proportion"][0], "widest_t": widest_at / GRID,
                       "sections": [section(i) for i in PROFILE_STATIONS]},
        "margin": {"fine": fine, "coarse": coarse, "fine_t": fine_at / GRID,
                   "coarse_t": coarse_at / GRID, "sections": [section(fine_at), section(coarse_at)]},
        "veins": {"observed": False, "branch_count": None, "strokes": []},
    }
    if sketch.veins:
        branches = [stroke for stroke in sketch.veins if stroke.kind == "branch"]
        spread = [0.0] * 4
        for stroke in branches:
            points = tuple(map(frame.normalize, stroke.points))
            attach = min(points, key=lambda xy: abs(xy[1]))
            reach = max(hypot(t - attach[0], y - attach[1]) for t, y in points)
            band = min(3, max(0, int(attach[0] * 4)))
            spread[band] += reach
        groups["veins"] = (len(branches), *spread)
        evidence["veins"] = {"observed": True, "branch_count": len(branches),
                             "strokes": [stroke.points for stroke in branches]}
    return Profile(groups, evidence)
