"""Raw drawing validation and the base-to-tip coordinate frame."""

from dataclasses import dataclass
from math import hypot


Point = tuple[float, float]


class DrawingError(ValueError):
    """A drawing cannot be measured."""


@dataclass(frozen=True)
class Stroke:
    kind: str
    points: tuple[Point, ...]


@dataclass(frozen=True)
class Sketch:
    edge: tuple[Point, ...]
    base: int
    tip: int
    veins: tuple[Stroke, ...]

    def wire(self):
        return {
            "outline": self.edge, "base": self.base, "tip": self.tip,
            "veins": [{"kind": line.kind, "points": line.points} for line in self.veins],
        }


@dataclass(frozen=True)
class Frame:
    origin: Point
    axis: Point

    @classmethod
    def of(cls, sketch):
        root = sketch.edge[sketch.base]
        apex = sketch.edge[sketch.tip]
        return cls(root, (apex[0] - root[0], apex[1] - root[1]))

    def normalize(self, xy):
        x, y = xy[0] - self.origin[0], xy[1] - self.origin[1]
        dx, dy = self.axis
        square = dx * dx + dy * dy
        return (x * dx + y * dy) / square, (dx * y - dy * x) / square

    def draw(self, t, offset):
        dx, dy = self.axis
        return (self.origin[0] + dx * t - dy * offset,
                self.origin[1] + dy * t + dx * offset)


def parse_point(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise DrawingError("每个点需要两个坐标。")
    if any(type(value) not in (float, int) or not -1e6 <= value <= 1e6 for value in raw):
        raise DrawingError("坐标必须是有限数，且绝对值不超过一百万。")
    return float(raw[0]), float(raw[1])


def segments(points):
    return zip(points, points[1:] + points[:1])


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def crosses(a, b, c, d):
    if any(max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i])
           for i in (0, 1)):
        return False
    return cross(a, b, c) * cross(a, b, d) <= 0 and cross(c, d, a) * cross(c, d, b) <= 0


def signed_area(points):
    return sum(a[0] * b[1] - a[1] * b[0] for a, b in segments(points)) / 2


def bounds_at(points, t):
    hits = [
        a[1] + (b[1] - a[1]) * (t - a[0]) / (b[0] - a[0])
        for a, b in segments(points) if min(a[0], b[0]) <= t < max(a[0], b[0])
    ]
    return (min(hits), max(hits)) if len(hits) >= 2 else None


def parse_sketch(raw):
    if not isinstance(raw, dict):
        raise DrawingError("描图应是 JSON 对象。")
    outline = raw.get("outline")
    if not isinstance(outline, (list, tuple)) or not 8 <= len(outline) <= 512:
        raise DrawingError("外缘需要 8 至 512 个点，末尾会自动闭合。")
    edge = tuple(map(parse_point, outline))
    if len(set(edge)) != len(edge):
        raise DrawingError("外缘不能有重复点。")
    base, tip = raw.get("base"), raw.get("tip")
    if any(type(i) is not int or not 0 <= i < len(edge) for i in (base, tip)) or base == tip:
        raise DrawingError("请选择不同的叶基与叶尖外缘点。")
    if hypot(*(edge[tip][i] - edge[base][i] for i in (0, 1))) < 1e-4:
        raise DrawingError("叶基与叶尖距离过短。")
    if abs(signed_area(edge)) < 1e-8:
        raise DrawingError("外缘面积过小。")
    sides = list(segments(edge))
    for i, (a, b) in enumerate(sides):
        for j in range(i + 2, len(sides)):
            if (i, j) != (0, len(sides) - 1) and crosses(a, b, *sides[j]):
                raise DrawingError("外缘不能自交。")
    raw_veins = raw.get("veins", [])
    if not isinstance(raw_veins, (list, tuple)) or len(raw_veins) > 40:
        raise DrawingError("最多可录入 40 笔脉线。")
    veins = []
    for line in raw_veins:
        if not isinstance(line, dict) or line.get("kind") not in ("midrib", "branch"):
            raise DrawingError("请给脉线指定中脉或侧脉。")
        points = line.get("points")
        if not isinstance(points, (list, tuple)) or not 2 <= len(points) <= 64:
            raise DrawingError("每笔脉线需要 2 至 64 个点。")
        points = tuple(map(parse_point, points))
        if any(a == b for a, b in zip(points, points[1:])):
            raise DrawingError("脉线的相邻点不能重合。")
        veins.append(Stroke(line["kind"], points))
    sketch = Sketch(edge, base, tip, tuple(veins))
    frame = Frame.of(sketch)
    normalized = tuple(map(frame.normalize, edge))
    if min(t for t, _ in normalized) < -0.18 or max(t for t, _ in normalized) > 1.18:
        raise DrawingError("标记轴未覆盖轮廓两端，请核对叶基与叶尖。")
    for line in veins:
        for point in map(frame.normalize, line.points):
            t, offset = point
            span = bounds_at(normalized, min(max(t, 1e-8), 1 - 1e-8))
            if not -0.02 <= t <= 1.02 or not span or not span[0] - .02 <= offset <= span[1] + .02:
                raise DrawingError("脉线需要落在叶片轮廓内。")
    return sketch
