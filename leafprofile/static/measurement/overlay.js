import {vector} from "./draw.js";
import {action, catalog, el, facts, id, number, pick, send} from "./ui.js";

const LEFT = "#226e52";
const RIGHT = "#a34e35";
const SHARED = "#4a68a3";

function projected(data) {
  const points = [...data.left.points, ...data.right.points];
  const x = points.map(point => point[0]);
  const y = points.map(point => point[1]);
  const left = Math.min(...x), right = Math.max(...x);
  const top = Math.min(...y), bottom = Math.max(...y);
  const w = Math.max(right - left, .15);
  const h = Math.max(bottom - top, .05);
  const scale = Math.min(575 / w, 205 / h);
  const convert = point => [
    326 + (point[0] - (left + right) / 2) * scale,
    137 - (point[1] - (top + bottom) / 2) * scale,
  ];
  return {convert, left, right, top, bottom};
}

function rawPath(points, converter) {
  return points.map(converter).map(xy => xy.join(",")).join(" ");
}

function markGuide(svg, viewport) {
  const {convert, left, right} = viewport;
  const down = convert([left, 0]), up = convert([right, 0]);
  svg.append(vector("line", {
    x1: down[0], y1: down[1], x2: up[0], y2: up[1], stroke: "#687b74", "stroke-dasharray": "5 4",
  }));
}

function rawOutline(svg, points, viewport, ink, enabled) {
  if (!enabled) return;
  svg.append(vector("polygon", {
    points: rawPath(points, viewport.convert), fill: ink, "fill-opacity": .11,
    stroke: ink, "stroke-width": 2.1,
  }));
}

function selectedStations(svg, station, viewport, first, second) {
  const position = station.position;
  const a = viewport.convert([position, viewport.top]), b = viewport.convert([position, viewport.bottom]);
  svg.append(vector("line", {x1:a[0], x2:b[0], y1:a[1], y2:b[1], stroke:"#ad8869"}));
  for (const [sections, colour, offset] of [
    [first ? station.left : [], LEFT, -4],
    [second ? station.right : [], RIGHT, 4],
    [first && second ? station.shared : [], SHARED, 0],
  ]) {
    for (const [low, high] of sections) {
      const root = viewport.convert([position, low]), tip = viewport.convert([position, high]);
      svg.append(vector("line", {x1:root[0] + offset, x2:tip[0] + offset, y1:root[1], y2:tip[1],
        stroke:colour, "stroke-width": 3.6}));
    }
  }
}

function legend(svg, data) {
  const names = [
    ["左图轮廓", LEFT, 45], ["右图轮廓", RIGHT, 175], ["两图覆盖都在", SHARED, 305],
  ];
  for (const [caption, ink, x] of names) {
    svg.append(vector("circle", {cx:x, cy:256, r:3.5, fill:ink}),
      vector("text", {x:x + 9, y:261, fill:ink, "font-size":12}, caption));
  }
  svg.append(vector("text", {x:575,y:261, "text-anchor":"end", fill:"#31564d","font-size":11},
    "坐标单位 " + data.unit));
}

function picture(data, station, showFirst, showSecond) {
  const svg = vector("svg", {xmlns:"http://www.w3.org/2000/svg",viewBox:"0 0 650 280",
    role:"img", class:"overlay-svg", width:650, height:280, "aria-label":"沿各自基尖轴叠合的截面"});
  svg.append(vector("title", {}, data.left.title + " 与 " + data.right.title + " · 轮廓叠合"));
  svg.append(vector("rect", {width:650,height:280,fill:"#fcfdf7"}));
  const viewport = projected(data);
  markGuide(svg, viewport);
  rawOutline(svg, data.left.points, viewport, LEFT, showFirst);
  rawOutline(svg, data.right.points, viewport, RIGHT, showSecond);
  selectedStations(svg, station, viewport, showFirst, showSecond);
  legend(svg, data);
  return svg;
}

function areaLine(data) {
  const unit = data.unit + "²";
  const tally = data.approximate;
  const rows = [
    ["覆盖交集", number(tally.common) + " " + unit],
    ["只有左图", number(tally.left_only) + " " + unit],
    ["只有右图", number(tally.right_only) + " " + unit],
    ["共同面积比例", tally.shared === null ? "—" : number(tally.shared * 100, 1) + "%"],
    ["采样口径", data.note],
  ];
  return facts(rows);
}

export class Overlay {
  constructor(selection, notice) {
    this.selection = selection;
    this.notice = notice;
    this.form = id("overlay-form");
    this.slider = id("overlay-station");
    this.first = id("overlay-first");
    this.second = id("overlay-second");
    this.out = id("overlay-image");
    this.next = 0;
    this.form.addEventListener("submit", e => this.compute(e));
    for (const control of [this.slider, this.first, this.second]) {
      control.addEventListener("change", () => this.draw());
    }
    id("export-overlay").addEventListener("click", () => this.download());
    this.clear();
  }

  clear() {
    this.result = null;
    this.next += 1;
    id("overlay-live").hidden = true;
    this.out.replaceChildren();
    id("overlay-rows").replaceChildren();
  }

  async compute(event) {
    event.preventDefault();
    let query;
    try {
      query = this.selection();
      if (!query.second) throw new Error("请先选左图和右图。");
    } catch (error) {
      this.notice(error.message, true);
      return;
    }
    const sequence = ++this.next;
    const button = event.submitter;
    button.disabled = true;
    try {
      const data = await send("/overlay", {...query, measured: this.form.elements.mode.value === "mm"});
      if (sequence === this.next) {
        this.result = data;
        pick(this.slider, data.stations.map(row => [row.fraction, row.fraction + "%"]), 50);
        id("overlay-numbers").replaceChildren(areaLine(data));
        id("overlay-live").hidden = false;
        this.renderTable();
        this.draw();
        this.notice("已将两份原图沿各自基尖轴对齐。");
      }
    } catch (error) {
      if (sequence === this.next) this.notice(error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  renderTable() {
    const data = this.result;
    const rows = data.stations.map(row => [
      action(row.fraction + "%", () => {
        this.slider.value = row.fraction;
        this.draw();
      }), number(row.position), number(row.common), number(row.left_only), number(row.right_only),
    ]);
    id("overlay-rows").replaceChildren(catalog(
      ["轴位", "实际位置 " + data.unit, "共同覆盖", "只在左图", "只在右图"],
      rows, "同轴截面对照",
    ));
  }

  draw() {
    if (!this.result) return;
    const active = this.result.stations.find(row => row.fraction === Number(this.slider.value));
    if (!active) return;
    const spectrum = picture(this.result, active, this.first.checked, this.second.checked);
    this.out.replaceChildren(spectrum);
    id("overlay-explanation").textContent = active.fraction + "% · " + number(active.position) + " " +
      this.result.unit + "，共同宽度 " + number(active.common) + " " + this.result.unit;
  }

  download() {
    const svg = this.out.querySelector("svg");
    if (!svg) return;
    const blob = new Blob([new XMLSerializer().serializeToString(svg)], {type:"image/svg+xml"});
    const uri = URL.createObjectURL(blob);
    const anchor = el("a");
    anchor.href = uri;
    anchor.download = "leafprofile-overlay.svg";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(uri), 6000);
    this.notice("已下载当前同轴叠合图。");
  }
}

