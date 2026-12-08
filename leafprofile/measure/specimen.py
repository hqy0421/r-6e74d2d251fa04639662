from dataclasses import dataclass
from math import isfinite

from ..geometry import DrawingError, Frame, parse_sketch, signed_area
from .sections import area_between, centroid, outline_length, profile_at, side_area

MAX_SECTIONS = 18
DEFAULT_STATIONS = (10, 25, 40, 50, 60, 75, 90)
BANDS = (("近基端", 0, .25), ("基部中央", .25, .5), ("尖部中央", .5, .75), ("近尖端", .75, 1))
WAVE_STATIONS = tuple(i / 40 for i in range(1, 40))


def maybe_length(value):
    if value is None or value == "":
        return None
    if type(value) not in (int, float) or not isfinite(value) or not .5 <= value <= 6000:
        raise DrawingError("实际基尖长度应为 0.5 至 6000 毫米。")
    return float(value)


def stations(values):
    if not isinstance(values, (tuple, list)) or not 1 <= len(values) <= MAX_SECTIONS:
        raise DrawingError("请填写 1 到 18 个不同的截面位置。")
    if any(type(value) is not int or not 1 <= value <= 99 for value in values):
        raise DrawingError("截面必须填写 1 至 99 的轴长百分比。")
    if len(set(values)) != len(values):
        raise DrawingError("截面位置不能重复。")
    return tuple(sorted(values))


def encode_band(board, spec, scale):
    label, left, right = spec
    area = area_between(board, left, right)
    return {"label": label, "from": left, "to": right, "area_ratio": area,
            "area_mm2": area * scale ** 2 if scale is not None else None}


def differences(first, second):
    shared = {}
    right = {row["station"]: row for row in second["sections"]}
    for line in first["sections"]:
        position = line["station"]
        rival = right.get(position)
        if not rival:
            continue
        delta = rival["width_ratio"] - line["width_ratio"]
        both_mm = "width_mm" in line and "width_mm" in rival
        shared[position] = {"station": position, "first": line["width_ratio"], "second": rival["width_ratio"],
                            "difference_ratio": delta,
                            "difference_mm": rival["width_mm"] - line["width_mm"] if both_mm else None}
    return {"both_measured": first["scale_mm"] is not None and second["scale_mm"] is not None,
            "area_difference": second["area_ratio"] - first["area_ratio"],
            "sections": list(shared.values())}


@dataclass(frozen=True)
class Shape:
    sketch: object
    reference: Frame
    edge: tuple

    @classmethod
    def read(cls, raw):
        sketch = parse_sketch(raw)
        reference = Frame.of(sketch)
        return cls(sketch, reference, tuple(map(reference.normalize, sketch.edge)))

    def inspect(self, length, requested):
        length = maybe_length(length)
        positions = stations(requested)
        section_at = [profile_at(self.edge, self.reference, value / 100) for value in positions]
        wave = [profile_at(self.edge, self.reference, value) for value in WAVE_STATIONS]
        widest = max(wave, key=lambda row: row.ratio)
        area = abs(signed_area(self.edge))
        perimeter = outline_length(self.edge)
        center_x, center_y = centroid(self.edge)
        positive, negative = side_area(self.edge, 1), side_area(self.edge, -1)
        near_axis = max(0.0, area - area_between(self.edge, 0, 1))
        unit_area = None if length is None else length ** 2
        axis_balance = (positive - negative) / area
        return {
            "scale_mm": length, "area_ratio": area,
            "area_mm2": area * length ** 2 if length is not None else None,
            "perimeter_ratio": perimeter,
            "perimeter_mm": perimeter * length if length is not None else None,
            "centroid": self.reference.draw(center_x, center_y),
            "centroid_axis": center_x,
            "positive": positive, "negative": negative,
            "outside_axis_band": near_axis,
            "outside_axis_mm2": near_axis * unit_area if unit_area is not None else None,
            "centroid_mm": [center_x * length, center_y * length] if length is not None else None,
            "axis_balance": axis_balance,
            "sections": [line.encode(length) for line in section_at],
            "bands": [encode_band(self.edge, band, length) for band in BANDS],
            "timing": [{"position": row.station, "width": row.ratio, "positive": row.positive,
                        "negative": row.negative} for row in wave],
            "widest": widest.encode(length),
            "sketch": self.sketch.wire(),
        }

