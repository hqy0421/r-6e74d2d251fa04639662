from ..samples import trials
from .specimen import DEFAULT_STATIONS, Shape, differences, maybe_length

SOURCE_KINDS = ("trial", "case", "reference")


class MeasurementError(ValueError):
    def __init__(self, description, status=400):
        super().__init__(description)
        self.status = status


def text(value, name, maximum, blank=False):
    if not isinstance(value, str):
        raise MeasurementError(f"{name}应是文字。")
    result = value.strip()
    if (not blank and not result) or len(result) > maximum:
        raise MeasurementError(f"{name}最多 {maximum} 个字。")
    if any(ord(char) < 32 and char not in "\n\t" for char in result):
        raise MeasurementError(f"{name}含有不可用的字符。")
    return result


def source_key(value):
    return text(value, "描图编号", 65)


def source_options(store):
    return {
        "trial": [{"id": row["id"], "title": row["title"]} for row in trials()],
        "case": [{"id": row["id"], "title": row["title"]} for row in store.cases()],
        "reference": [{"id": row.id, "title": row.title, "taxon": row.taxon} for row in store.snapshot()],
    }


def select_sketch(store, kind, key):
    if kind == "case":
        row = store.get_case(key)
    elif kind == "trial":
        row = next((row for row in trials() if row["id"] == key), None)
    elif kind == "reference":
        selected = next((row for row in store.snapshot() if row.id == key), None)
        row = {"sketch": selected.sketch, "title": selected.title} if selected else None
    else:
        raise MeasurementError("选择已有观察稿、参照或合成试片。")
    if not row:
        raise MeasurementError("找不到这份描图。", 404)
    return row


def measure_request(store, side, selected):
    if not isinstance(side, dict):
        raise MeasurementError("请选择要测量的叶片描图。")
    kind, key = side.get("kind"), source_key(side.get("key"))
    raw = select_sketch(store, kind, key)
    length = maybe_length(side.get("scale_mm"))
    result = Shape.read(raw["sketch"]).inspect(length, selected)
    return {"title": raw["title"], "id": key, "kind": kind, **result}


def measure_pair(store, data):
    station_inputs = data.get("stations", DEFAULT_STATIONS)
    first = measure_request(store, data.get("first"), station_inputs)
    second = measure_request(store, data.get("second"), station_inputs) if data.get("second") else None
    return {
        "first": first, "second": second,
        "delta": differences(first, second) if second else None,
        "stations": [round(row["station"] * 100) for row in first["sections"]],
    }

