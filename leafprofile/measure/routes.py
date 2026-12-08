import json
import re
from urllib.parse import parse_qs

from ..figures.export import sections_csv, worksheet_html
from .envelope import describe_envelope
from .overlay import intervals_of
from .sources import MeasurementError, measure_pair, measure_request, source_options
from .specimen import DEFAULT_STATIONS

BASE = "/api/measurement"
RECORD = re.compile(r"/api/measurement/sheets/([a-f0-9]{32})(?:/(note|remove|sections\.csv|print\.html|measurements\.json))?")


def matches(path):
    return path == BASE or path.startswith(BASE + "/")


def respond_file(handler, sheet, extension, values):
    wanted = values.get("revision")
    if wanted is not None and wanted != [str(sheet["revision"])]:
        raise MeasurementError("测量单已有新内容，请重新打开后导出。", 409)
    if extension == "sections.csv":
        side = values.get("side", ["both"])[0]
        if side not in ("both", "first", "second"):
            raise MeasurementError("请选择导出的左图或右图。")
        data, kind = sections_csv(sheet, side), "text/csv"
    elif extension == "measurements.json":
        package = {
            "schema": "leafprofile-measurement/1",
            "title": sheet["title"],
            "recorded_revision": sheet["revision"],
            "sources": sheet["sources"],
            "measurement": sheet["measures"],
            "notes": sheet["journal"],
        }
        data = (json.dumps(package, allow_nan=False, ensure_ascii=False, indent=2) + "\n").encode("utf8")
        kind = "application/json"
    else:
        data, kind = worksheet_html(sheet), "text/html"
    name = "leafprofile-" + sheet["id"][:10] + "-r" + str(sheet["revision"]) + "-" + extension
    handler.payload(data, kind + "; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def run_route(handler, url, method, book):
    path = url.path
    if method == "GET":
        if path == BASE + "/sources":
            handler.json_response(source_options(book.store))
            return
        if path == BASE + "/sheets":
            handler.json_response(book.list())
            return
    if method == "POST":
        if path == BASE + "/preview":
            handler.json_response(measure_pair(book.store, handler.read_object()))
            return
        if path == BASE + "/overlay":
            data = handler.read_object()
            measured = measure_pair(book.store, data)
            if measured["second"] is None:
                raise MeasurementError("请提供要叠放的两张原图。")
            handler.json_response(intervals_of(measured["first"], measured["second"], data.get("measured", False)))
            return
        if path == BASE + "/envelope":
            data = handler.read_object()
            picked = measure_request(book.store, data.get("drawing"), data.get("stations", DEFAULT_STATIONS))
            variation = describe_envelope(picked["sketch"], picked["scale_mm"],
                                          data.get("stations", DEFAULT_STATIONS), data.get("tolerance"))
            handler.json_response(dict(variation, source=picked))
            return
        if path == BASE + "/sheets":
            handler.json_response(book.create(handler.read_object()), 201)
            return
    pair = RECORD.fullmatch(path)
    if pair:
        identity, action = pair.groups()
        if method == "GET" and action is None:
            handler.json_response(book.read(identity))
            return
        if method == "GET" and action in ("sections.csv", "print.html", "measurements.json"):
            respond_file(handler, book.read(identity), action, parse_qs(url.query))
            return
        if method == "POST" and action in ("note", "remove"):
            details = handler.read_object()
            handler.json_response(book.change(identity, {**details, "operation": action}))
            return
    raise MeasurementError("找不到这项测量操作。", 404)

