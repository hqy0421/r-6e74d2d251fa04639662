from html import escape
from math import hypot


def number(value):
    return f"{float(value):.6g}"


def polyline(points):
    return " ".join(number(p[0]) + "," + number(p[1]) for p in points)


def pair_view(points):
    xs, ys = zip(*points)
    left, top = min(xs), min(ys)
    width, height = max(xs) - left, max(ys) - top
    margin = max(width, height) * .085
    return left - margin, top - margin, width + 2 * margin, height + 2 * margin


def raw_figure(measurement, stations=True, veins=True):
    shape = measurement["sketch"]
    contour = shape["outline"]
    bbox = " ".join(number(value) for value in pair_view(contour))
    name = escape(measurement["title"], quote=True)
    pens = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{bbox}" role="img" aria-label="{name}">',
        f"<title>{name} · 原图与测量</title>",
        f'<polygon points="{polyline(contour)}" class="drawing-edge"/>',
    ]
    anchor = contour[shape["base"]], contour[shape["tip"]]
    if veins:
        pens.extend(f'<polyline points="{polyline(row["points"])}" class="original-vein"/>'
                    for row in shape["veins"])
    pens.append(f'<polyline points="{polyline(anchor)}" class="base-axis"/>')
    if stations:
        for cut in measurement["sections"]:
            detail = str(round(cut["station"] * 100)) + "% 截面"
            for interval in cut["source"]:
                pens.append(f'<polyline points="{polyline(interval)}" class="station-line"><title>{detail}</title></polyline>')
    dot = max(hypot(anchor[0][0] - anchor[1][0], anchor[0][1] - anchor[1][1]) * .017, .0002)
    for coordinates in (*anchor, measurement["centroid"]):
        pens.append(
            f'<circle class="marker-dot" cx="{number(coordinates[0])}" cy="{number(coordinates[1])}" r="{number(dot)}"/>'
        )
    pens.append("</svg>")
    return "".join(pens)


def profile_coordinates(measurement, scale):
    left, right, top, bottom = 52, 445, 12, 158
    for point in measurement["timing"]:
        x = left + point["position"] * (right - left)
        y = bottom - point["width"] * (bottom - top) / scale
        yield x, y


def combined_curve(first, second):
    items = [first, second] if second else [first]
    peak = max(point["width"] for item in items for point in item["timing"])
    scale = max(.15, peak * 1.12)
    figure = ['<svg class="curve" viewBox="0 0 470 185" role="img" aria-label="归一宽度剖面">']
    for fraction in (0, .25, .5, .75, 1):
        x = 52 + fraction * (445 - 52)
        figure.append(f'<line x1="{x}" x2="{x}" y1="14" y2="158" class="plot-grid"/>')
        figure.append(f'<text x="{x}" y="176" text-anchor="middle">{round(fraction * 100)}%</text>')
    for fraction in (0, .5, 1):
        y = 158 - fraction * (158 - 12)
        figure.append(f'<line x1="52" x2="445" y1="{y}" y2="{y}" class="plot-grid"/>')
        figure.append(f'<text x="46" y="{y + 4}" text-anchor="end">{scale * fraction:.2f}</text>')
    for i, item in enumerate(items):
        figure.append(f'<polyline points="{polyline(profile_coordinates(item, scale))}" class="sample-{i}"/>')
    return "".join([*figure, "</svg>"])

