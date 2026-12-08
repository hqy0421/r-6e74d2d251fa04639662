from dataclasses import dataclass

from .sections import EPS, merge_pieces, usable_cuts
from .sources import MeasurementError
from .specimen import Shape, maybe_length

GRID = 160


def units(first, second, measured):
    if type(measured) is not bool:
        raise MeasurementError("请选择相对坐标或毫米坐标。")
    if not measured:
        return 1.0, 1.0, "轴长"
    a = maybe_length(first["scale_mm"])
    b = maybe_length(second["scale_mm"])
    if a is None or b is None:
        raise MeasurementError("用毫米叠放前两张图都须填写基尖直线长。")
    return a, b, "mm"


def transform(edge, scale):
    return tuple((t * scale, side * scale) for t, side in edge)


def intersections(left, right):
    i = j = 0
    overlap = []
    while i < len(left) and j < len(right):
        a, b = left[i]
        x, y = right[j]
        low, high = max(a, x), min(b, y)
        if high - low > EPS:
            overlap.append((low, high))
        if b <= y:
            i += 1
        else:
            j += 1
    return overlap


def length(spans):
    return sum(high - low for low, high in spans)


@dataclass(frozen=True)
class Sample:
    position: float
    left: tuple
    right: tuple
    shared: tuple

    def encode(self):
        area = length(self.shared)
        a, b = length(self.left), length(self.right)
        return {"position": self.position, "left": self.left, "right": self.right,
                "shared": self.shared, "common": area, "left_only": max(0, a - area),
                "right_only": max(0, b - area)}


def sample_once(edges, position):
    first, second = (tuple(merge_pieces(usable_cuts(points, position))) for points in edges)
    return Sample(position, first, second, tuple(intersections(first, second)))


def ranges(rows, position_list):
    starts = [min(row[0] for row in dataset) for dataset in rows]
    ends = [max(row[0] for row in dataset) for dataset in rows]
    low, high = min(starts), max(ends)
    corners = set(starts + ends)
    for low_pt, high_pt in zip(starts, ends):
        corners.update(low_pt + (high_pt - low_pt) * t / GRID for t in range(GRID + 1))
    before = sorted(corners)
    intervals = tuple((a, b) for a, b in zip(before, before[1:]) if b - a > EPS)
    for position in position_list:
        if not low <= position <= high:
            raise MeasurementError("叠合截面超出了当前图的横向取样。")
    return intervals


def accumulate(intervals, edges):
    totals = {"common": 0.0, "left_only": 0.0, "right_only": 0.0}
    for a, b in intervals:
        sampled = sample_once(edges, (a + b) / 2).encode()
        for mark in totals:
            totals[mark] += sampled[mark] * (b - a)
    return totals


def intervals_of(first, second, mode):
    a, b, unit = units(first, second, mode)
    sketches = [Shape.read(item["sketch"]) for item in (first, second)]
    edges = (transform(sketches[0].edge, a), transform(sketches[1].edge, b))
    normalized = sorted({int(row["station"] * 100 + .5) for item in (first, second) for row in item["sections"]})
    physical = [value * max(a, b) / 100 for value in normalized]
    sampled = [sample_once(edges, position).encode() for position in physical]
    totals = accumulate(ranges(edges, physical), edges)
    filled = sum(totals.values())
    return {
        "unit": unit, "measure": mode,
        "left": {"title": first["title"], "span": a, "points": edges[0]},
        "right": {"title": second["title"], "span": b, "points": edges[1]},
        "stations": [{**item, "fraction": value} for value, item in zip(normalized, sampled)],
        "approximate": {**totals, "shared": totals["common"] / filled if filled else None,
                        "symmetric_difference": totals["left_only"] + totals["right_only"]},
        "note": "面积使用沿轴密集截面估算。",
    }

