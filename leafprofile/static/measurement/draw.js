export const NS = "http://www.w3.org/2000/svg";

export function vector(kind, attrs, text) {
  const node = document.createElementNS(NS, kind);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  if (text !== undefined) node.textContent = text;
  return node;
}

export function points(line) {
  return line.map(point => point.join(",")).join(" ");
}

function fit(sketch) {
  const xx = sketch.outline.map(item => item[0]);
  const yy = sketch.outline.map(item => item[1]);
  const left = Math.min(...xx), top = Math.min(...yy);
  const w = Math.max(...xx) - left, h = Math.max(...yy) - top;
  const border = Math.max(w, h) * .1;
  return [left - border, top - border, w + border * 2, h + border * 2].join(" ");
}

function marker(xy, radius, css, text) {
  const node = vector("circle", {cx: xy[0], cy: xy[1], r: radius, fill: css});
  node.append(vector("title", {}, text));
  return node;
}

export function plotDrawing(svg, side, overlays, showVeins) {
  const sketch = side.sketch;
  const [root, tip] = [sketch.outline[sketch.base], sketch.outline[sketch.tip]];
  const radius = Math.hypot(tip[0] - root[0], tip[1] - root[1]) * .017;
  svg.setAttribute("viewBox", fit(sketch));
  const elements = [
    vector("polygon", {points: points(sketch.outline), class: "drawing-edge"}),
    vector("polyline", {points: points([root, tip]), class: "base-axis", fill: "none"}),
    marker(root, radius, "#345c76", "叶基"),
    marker(tip, radius, "#34576e", "叶尖"),
    marker(side.centroid, radius, "#916031", "轮廓面积重心"),
  ];
  if (showVeins) {
    for (const vein of sketch.veins) elements.push(vector("polyline", {class: "vein", points: points(vein.points)}));
  }
  for (const {segments, kind, title} of overlays) {
    for (const span of segments) {
      const trace = vector("polyline", {points: points(span), class: kind, fill: "none"});
      trace.append(vector("title", {}, title));
      elements.push(trace);
    }
  }
  svg.replaceChildren(...elements);
}

