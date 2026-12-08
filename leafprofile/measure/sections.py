from dataclasses import dataclass
from math import hypot

from ..geometry import DrawingError, Frame, segments, signed_area

EPS = 1e-9


def clamp(value):
    return max(0.0, min(1.0, value))


def axis_length(frame):
    return hypot(*frame.axis)


def usable_cuts(points, t):
    crossings = []
    for a, b in segments(points):
        if min(a[0], b[0]) <= t < max(a[0], b[0]):
            q = (t - a[0]) / (b[0] - a[0])
            crossings.append(a[1] + (b[1] - a[1]) * q)
    return sorted(crossings)


def merge_pieces(values):
    if len(values) % 2:
        raise DrawingError("有一处截面不能稳定判断内部。")
    parts = []
    for a, b in zip(values[::2], values[1::2]):
        if b - a <= EPS:
            continue
        if parts and a - parts[-1][1] <= EPS:
            parts[-1] = (parts[-1][0], max(b, parts[-1][1]))
        else:
            parts.append((a, b))
    return parts


def distance_on_side(parts, sign):
    if sign > 0:
        return sum(max(0, b - max(0, a)) for a, b in parts)
    return sum(max(0, min(0, b) - a) for a, b in parts)


@dataclass(frozen=True)
class Section:
    station: float
    ratio: float
    positive: float
    negative: float
    empty_space: float
    source: tuple

    def encode(self, length):
        values = {
            "station": self.station, "width_ratio": self.ratio,
            "positive_ratio": self.positive, "negative_ratio": self.negative,
            "gap_ratio": self.empty_space, "source": self.source,
        }
        if length is not None:
            values.update({
                "width_mm": self.ratio * length,
                "positive_mm": self.positive * length,
                "negative_mm": self.negative * length,
                "empty_mm": self.empty_space * length,
            })
        return values


def profile_at(edge, frame, t):
    cuts = usable_cuts(edge, t)
    pieces = merge_pieces(cuts)
    positive = distance_on_side(pieces, 1)
    negative = distance_on_side(pieces, -1)
    separate = sum(pieces[i + 1][0] - pieces[i][1] for i in range(len(pieces) - 1))
    shape = tuple((frame.draw(t, lo), frame.draw(t, hi)) for lo, hi in pieces)
    return Section(t, positive + negative, positive, negative, separate, shape)


def clipped(points, coordinate, value, keep_low):
    if not points:
        return ()
    factor = 1 if keep_low else -1
    output = []
    for a, b in segments(points):
        side_a = (a[coordinate] - value) * factor <= 0
        side_b = (b[coordinate] - value) * factor <= 0
        if side_a != side_b:
            q = (value - a[coordinate]) / (b[coordinate] - a[coordinate])
            output.append(tuple(a[i] + q * (b[i] - a[i]) for i in (0, 1)))
        if side_b:
            output.append(b)
    return tuple(output)


def area_between(points, left, right):
    part = clipped(clipped(points, 0, left, False), 0, right, True)
    return abs(signed_area(part)) if len(part) >= 3 else 0.0


def side_area(points, sign):
    side = clipped(points, 1, 0, sign < 0)
    return abs(signed_area(side)) if len(side) >= 3 else 0.0


def outline_length(points):
    return sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in segments(points))


def centroid(points):
    sums = [0.0, 0.0]
    twice_area = 0.0
    for a, b in segments(points):
        signed = a[0] * b[1] - b[0] * a[1]
        twice_area += signed
        for axis in (0, 1):
            sums[axis] += (a[axis] + b[axis]) * signed
    if abs(twice_area) <= 1e-15:
        raise DrawingError("观察稿面积太小，不能求外形中心。")
    return tuple(part / (3 * twice_area) for part in sums)

