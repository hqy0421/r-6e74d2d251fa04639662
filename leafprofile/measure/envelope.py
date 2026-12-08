from statistics import median
from ..geometry import DrawingError

from .sections import profile_at
from .specimen import Shape, maybe_length, stations


def width_range(shape, position, jitter):
    samples = (
        position - jitter,
        position - jitter / 2,
        position,
        position + jitter / 2,
        position + jitter,
    )
    values = [
        profile_at(shape.edge, shape.reference, station)
        for station in sorted({max(.001, min(.999, sample)) for sample in samples})
    ]
    low = min(values, key=lambda item: item.ratio)
    high = max(values, key=lambda item: item.ratio)
    original = profile_at(shape.edge, shape.reference, position)
    return {
        "location": position, "range_from": values[0].station, "range_to": values[-1].station,
        "minimum": low.ratio, "maximum": high.ratio, "median": median(row.ratio for row in values),
        "lowest": low.station, "highest": high.station,
        "current": original.ratio, "evidence": [low.source, high.source],
        "samples": [dict(t=row.station, ratio=row.ratio) for row in values],
    }


def describe_envelope(sketch, length, selected, tolerance):
    if type(tolerance) is not int or not 0 <= tolerance <= 15:
        raise DrawingError("沿轴复测容差需要 0 到 15 个百分点。")
    shape = Shape.read(sketch)
    scale = maybe_length(length)
    rows = [width_range(shape, location / 100, tolerance / 100) for location in stations(selected)]
    for row in rows:
        row["delta"] = row["maximum"] - row["minimum"]
        row["delta_mm"] = None if scale is None else row["delta"] * scale
    worst = max(rows, key=lambda item: item["delta"])
    return {"rows": rows, "largest": worst["location"], "tolerance": tolerance, "segment_samples": 5}

