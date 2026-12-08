import {Caliper} from "./caliper.js";
import {action, catalog, el, facts, id, number, pick} from "./ui.js";

import {NS, plotDrawing, points, vector} from "./draw.js";

function makeFigures(side, chosen, all, veins, focus) {
  const group = el("article");
  const fig = el("figure");
  const map = vector("svg", {class: "drawing", role: "img", "aria-label": side.title + "原始测量线"});
  fig.append(el("figcaption", side.title), map);
  const selected = row => Math.round(row.station * 100) === chosen;
  const overlays = side.sections.filter(row => all || selected(row)).map(row => ({
    segments: row.source,
    kind: selected(row) ? "station-selected" : "station-line",
    title: Math.round(row.station * 100) + "% 处的实际轮廓截面",
  }));
  plotDrawing(map, side, overlays, veins);
  const balance = number(Math.abs(side.axis_balance) * 100, 2) + "%";
  const areaOutside = side.outside_axis_mm2 === null
    ? number(side.outside_axis_band) + " 轴长²"
    : number(side.outside_axis_mm2) + " mm²";
  const center = side.centroid_mm
    ? side.centroid_mm.map(part => number(part, 2)).join(", ") + " mm"
    : number(side.centroid_axis * 100, 1) + "% 轴位";
  const details = facts([
    ["实测基尖轴", side.scale_mm === null ? "未填写" : number(side.scale_mm) + " mm"],
    ["面积", side.area_mm2 === null ? number(side.area_ratio) + " 轴长²" : number(side.area_mm2) + " mm²"],
    ["周长", side.perimeter_mm === null ? number(side.perimeter_ratio) + " 轴长" : number(side.perimeter_mm) + " mm"],
    ["最宽样点", number(side.widest.station * 100, 1) + "%"],
    ["轴两侧面积", number(side.positive) + " / " + number(side.negative)],
    ["轴两侧面积差 / 总面积", balance],
    ["在基尖范围外", areaOutside],
    ["相对叶基的面积中心", center],
  ]);
  const inspect = side.sections.map(row => {
    const position = Math.round(row.station * 100);
    const click = action(position + "%", () => focus(position));
    click.setAttribute("aria-pressed", String(chosen === position));
    return [click, number(row.width_ratio), number(row.width_mm), row.source.length];
  });
  group.append(fig, details, catalog(["轴位", "相对宽", "宽 mm", "实际段数"], inspect, "截面宽度"));
  const bands = side.bands.map(slice => [
    slice.label, number(slice.area_ratio), number(slice.area_mm2),
  ]);
  group.append(catalog(["轴段", "覆盖面积比", "面积 mm²"], bands, "各区面积"));
  return group;
}

function scaleFor(result, mode) {
  const readings = [result.first, result.second].filter(Boolean);
  const real = mode === "mm" && readings.every(side => side.scale_mm !== null);
  const multiplier = item => real ? item.scale_mm : 1;
  let peak = 0;
  for (const side of readings) {
    const max = Math.max(...side.timing.map(line => line.width * multiplier(side)));
    peak = Math.max(peak, max);
  }
  return {readings, real, multiplier, peak: Math.max(peak * 1.1, .1)};
}

function curveCaption(scale) {
  return scale.real ? "用各图的实测比例换算到毫米。" : "纵轴是覆盖宽度除以各自基尖长。";
}

function widthsChart(result, mode, active, jump) {
  const x = point => 55 + point * 390;
  const scale = scaleFor(result, mode);
  const y = point => 164 - point * 146 / scale.peak;
  const svg = vector("svg", {class: "curve", viewBox: "0 0 470 186", role: "img",
    "aria-label": "两张原图的沿轴宽度：" + (scale.real ? "毫米" : "轴长比例")});
  for (const fraction of [0, .25, .5, .75, 1]) {
    const position = x(fraction);
    svg.append(vector("line", {x1:position, x2:position, y1:18, y2:164, class:"axis-grid"}),
      vector("text", {x:position, y:179, "text-anchor":"middle"}, fraction * 100 + "%"));
  }
  for (const fraction of [0, .5, 1]) {
    const value = y(scale.peak * fraction);
    svg.append(vector("line", {x1:55, x2:445, y1:value, y2:value, class:"axis-grid"}),
      vector("text", {x:49, y:value + 4, "text-anchor":"end"}, number(scale.peak * fraction, 2)));
  }
  for (const [index, side] of scale.readings.entries()) {
    const route = side.timing.map(line => [x(line.position), y(line.width * scale.multiplier(side))]);
    svg.append(vector("polyline", {
      points:points(route), class: index === 0 ? "trace-first" : "trace-second",
    }));
  }
  const cursor = x(active / 100);
  svg.append(vector("line", {x1:cursor, x2:cursor, y1:18, y2:164, class:"station-selected"}));
  svg.addEventListener("click", event => {
    const transform = svg.getScreenCTM();
    if (!transform || !result.stations.length) return;
    const pointed = new DOMPoint(event.clientX, event.clientY).matrixTransform(transform.inverse());
    const wanted = Math.max(0, Math.min(1, (pointed.x - 55) / 390));
    const best = result.stations.reduce((a, b) => Math.abs(a/100 - wanted) <= Math.abs(b/100 - wanted) ? a : b);
    jump(best);
  });
  return [svg, el("p", curveCaption(scale), "hint")];
}

export class Measurements {
  constructor() {
    this.state = null;
    this.caliper = new Caliper();
    id("width-export").addEventListener("click", () => this.downloadCurve());
    this.active = id("active-section");
    this.all = id("mark-all");
    this.veins = id("plot-veins");
    this.mode = id("curve-mode");
    for (const input of [this.active, this.all, this.veins, this.mode]) {
      input.addEventListener("change", () => this.draw());
    }
  }

  load(result) {
    this.state = result;
    this.caliper.load(result);
    pick(this.active, result.stations.map(n => [n, n + "%"]), this.active.value || 50);
    const calibrated = [result.first, result.second].filter(Boolean).every(side => side.scale_mm !== null);
    this.mode.querySelector('[value="mm"]').disabled = !calibrated;
    if (!calibrated) this.mode.value = "ratio";
    id("result-empty").hidden = true;
    id("result-body").hidden = false;
    this.draw();
  }

  downloadCurve() {
    const current = id("width-curve").querySelector("svg");
    if (!current) return;
    const stored = current.cloneNode(true);
    stored.setAttribute("width", "675");
    stored.setAttribute("height", "267");
    stored.setAttribute("xmlns", NS);
    const styles = vector("style", {}, [
      "text{font:11px system-ui;fill:#35483f}",
      "line{stroke:#c3d3ca}",
      ".trace-first{stroke:#2a7056;fill:none;stroke-width:2.2}",
      ".trace-second{stroke:#a75b40;fill:none;stroke-width:2.2}",
      ".station-selected{stroke:#a56331;stroke-width:1.6}",
    ].join(""));
    stored.prepend(styles);
    const blob = new Blob([new XMLSerializer().serializeToString(stored)], {type:"image/svg+xml"});
    const url = URL.createObjectURL(blob);
    const download = el("a");
    download.href = url;
    download.download = "leafprofile-width-profile.svg";
    document.body.append(download);
    download.click();
    download.remove();
    setTimeout(() => URL.revokeObjectURL(url), 7000);
  }

  seek(position) {
    this.active.value = position;
    this.draw();
    this.active.focus();
  }

  draw() {
    const data = this.state;
    if (!data) return;
    const position = Number(this.active.value);
    const shown = [data.first, data.second].filter(Boolean).map(item =>
      makeFigures(item, position, this.all.checked, this.veins.checked, index => this.seek(index)),
    );
    id("measure-pictures").replaceChildren(...shown);
    if (data.delta) {
      const row = data.delta.sections.find(item => Number((item.station * 100).toFixed(0)) === position);
      id("compare-row").replaceChildren(facts([
        ["当前截面", position + "%"],
        ["右图减左图（相对宽）", number(row.difference_ratio)],
        ["右图减左图（毫米）", number(row.difference_mm)],
      ]));
    } else {
      id("compare-row").replaceChildren();
    }
    id("width-curve").replaceChildren(...widthsChart(data, this.mode.value, position, next => this.seek(next)));
  }
}

