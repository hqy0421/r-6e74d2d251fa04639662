import csv
from html import escape
from io import StringIO

from .drawings import combined_curve, raw_figure

FIELDS = (
    ("相对面积", "area_ratio"), ("面积 mm²", "area_mm2"),
    ("相对周长", "perimeter_ratio"), ("周长 mm", "perimeter_mm"),
    ("重心轴位", "centroid_axis"), ("轴外面积", "outside_axis_band"),
    ("轴外面积 mm²", "outside_axis_mm2"), ("轴两侧面积差比例", "axis_balance"),
)


def cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "-", "+", "@")):
        return "'" + value
    return value


def sections_csv(sheet, mode):
    stream = StringIO(newline="")
    write = csv.writer(stream)
    write.writerow([
        "测量单", "修订", "位置%", "描图", "基尖长mm", "覆盖宽mm", "轴长相对宽",
        "轴上侧", "轴下侧", "区间之间空缺", "实际段数",
    ])
    pairs = sheet["measures"]
    sides = ("first", "second") if mode == "both" else (mode,)
    for key in sides:
        source = pairs.get(key)
        if source is None:
            continue
        for row in source["sections"]:
            write.writerow(cell(value) for value in [
                sheet["title"], sheet["revision"], round(row["station"] * 100), source["title"],
                source["scale_mm"], row.get("width_mm"), row["width_ratio"],
                row["positive_ratio"], row["negative_ratio"], row["gap_ratio"], len(row["source"]),
            ])
    return stream.getvalue().encode("utf-8-sig")


def numeric(value):
    return "—" if value is None else f"{value:.4g}"


def metrics(values):
    pairs = [(label, numeric(values[key])) for label, key in FIELDS]
    pairs.insert(0, ("标定基尖长 mm", numeric(values["scale_mm"])))
    return "<dl>" + "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in pairs) + "</dl>"


def section_table(values):
    rows = ["<table><thead><tr><th scope='col'>轴位</th><th scope='col'>实际宽</th><th scope='col'>相对宽</th>"
            "<th scope='col'>内部段数</th></tr></thead><tbody>"]
    for line in values["sections"]:
        rows.append(
            f"<tr><th scope='row'>{line['station']:.0%}</th><td>{numeric(line.get('width_mm'))}</td>"
            f"<td>{numeric(line['width_ratio'])}</td><td>{len(line['source'])}</td></tr>"
        )
    return "".join([*rows, "</tbody></table>"])


SOURCE_NAMES = {
    "case": "观察稿",
    "reference": "馆藏参照",
    "trial": "合成试片",
}


def provenance(values):
    kind = escape(SOURCE_NAMES.get(values["kind"], values["kind"]))
    identity = escape(values["id"])
    calibration = values["scale_mm"]
    if calibration is None:
        unit_message = "未录入实尺，宽度以基尖长为单位。"
    else:
        unit_message = f"以 {numeric(calibration)} mm 的基尖距离换算绝对尺寸。"
    return f"<p>{kind} · <code>{identity}</code></p><p>{unit_message}</p>"


def specimen(values):
    return "".join([
        "<article>", f"<h3>{escape(values['title'])}</h3>",
        provenance(values), raw_figure(values), metrics(values), section_table(values), "</article>",
    ])


STYLE = """
:root {font: 16px/1.5 system-ui,sans-serif;color:#29372f;background:#e9efeb}
body {max-width:64rem;margin:auto;padding:.9rem}
h1,h2,h3,p {margin:0 0 .55rem}
header,section {background:white;border:1px solid #c8d7cf;padding:1rem;margin-bottom:.8rem}
.grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(20rem,1fr));gap:.8rem}
article svg {width:100%;height:10rem}
.curve {width:min(100%,40rem);height:auto}
.drawing-edge {stroke:#335847;stroke-width:1.6;vector-effect:non-scaling-stroke;fill:#e6f0e3}
.original-vein,.base-axis,.station-line {fill:none;vector-effect:non-scaling-stroke}
.original-vein {stroke:#7b855f;stroke-width:1.2}
.base-axis {stroke:#416490;stroke-width:1.6;stroke-dasharray:4 3}
.station-line {stroke:#a56331;stroke-width:1.3}
.marker-dot {fill:#7c4b39}
.plot-grid {stroke:#cedcd4}
.sample-0,.sample-1 {fill:none;stroke-width:2.3}
.sample-0 {stroke:#296c53}
.sample-1 {stroke:#a65939}
dl {display:grid;grid-template-columns:1fr 1fr;gap:.21rem .4rem}
dd {margin:0}
td,th {padding:.35rem .6rem;border-bottom:1px solid #d8e4dd;text-align:left}
table {width:100%;border-collapse:collapse}
.note p {white-space:pre-wrap}
@media print { body{padding:0} section{break-inside:avoid} :root{background:white} }
"""


def journal(items):
    if not items:
        return "<p>这份测量单没有现场说明。</p>"
    return "".join(
        f"<article class='note'><strong>{escape(row['category'])}</strong><p>{escape(row['text'])}</p></article>"
        for row in items
    )


def worksheet_html(sheet):
    label = escape(sheet["title"])
    pairs = sheet["measures"]
    parts = [
        "<!doctype html><html lang='zh-Hans'><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>{label}</title><style>{STYLE}</style><body><header><h1>{label}</h1>",
        f"<p>测量单 r{sheet['revision']} · {escape(sheet['purpose'])}</p></header>",
        "<section><h2>原图与测量</h2><div class='grid'>",
    ]
    parts.extend(specimen(pairs[key]) for key in ("first", "second") if pairs.get(key))
    parts.append("</div></section><section><h2>归一宽度</h2>")
    parts.append(combined_curve(pairs["first"], pairs["second"]))
    parts.append("</section><section><h2>现场说明</h2>" + journal(sheet["journal"]) + "</section></body></html>")
    return "\n".join(parts).encode("utf-8")

