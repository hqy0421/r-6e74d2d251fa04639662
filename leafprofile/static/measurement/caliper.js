import {plotDrawing} from "./draw.js";
import {el, facts, id, number, pick} from "./ui.js";

function measure(side, a, b) {
  const outline = side.sketch.outline;
  const first = outline[a], second = outline[b];
  const base = outline[side.sketch.base], tip = outline[side.sketch.tip];
  const dir = [tip[0] - base[0], tip[1] - base[1]];
  const width = Math.hypot(...dir);
  const des = [second[0] - first[0], second[1] - first[1]];
  const factor = side.scale_mm ?? 1;
  const long = (des[0] * dir[0] + des[1] * dir[1]) / width ** 2;
  const cross = (dir[0] * des[1] - dir[1] * des[0]) / width ** 2;
  return {
    length: Math.hypot(long, cross) * factor, long: long * factor, cross: cross * factor,
    raw: Math.hypot(...des), points: [first, second], unit: side.scale_mm === null ? "轴长" : "mm",
  };
}

function pointTitle(sketch, point, i) {
  const name = i === sketch.base ? "叶基" : i === sketch.tip ? "叶尖" : "外缘点 " + (i + 1);
  return name + " · " + point.map(v => number(v, 2)).join(", ");
}

export class Caliper {
  constructor() {
    this.box = id("caliper");
    this.selector = id("caliper-side");
    this.first = id("caliper-first");
    this.second = id("caliper-second");
    this.which = id("caliper-which");
    this.summary = id("caliper-info");
    this.svg = id("caliper-picture");
    this.panel = id("caliper-drawing");
    this.active = null;
    this.selector.addEventListener("change", () => this.changeDrawing());
    this.first.addEventListener("change", () => this.draw());
    this.second.addEventListener("change", () => this.draw());
    this.svg.addEventListener("click", event => this.choose(event));
    this.box.addEventListener("toggle", () => this.draw());
    id("caliper-swap").addEventListener("click", () => this.swap());
    id("caliper-axis").addEventListener("click", () => this.useAxis());
  }

  load(result) {
    this.result = result;
    const values = [["first", result.first.title]];
    if (result.second) values.push(["second", result.second.title]);
    pick(this.selector, values, this.selector.value);
    this.changeDrawing();
  }

  changeDrawing() {
    this.active = this.result[this.selector.value];
    const sketch = this.active.sketch;
    const points = sketch.outline.map((point, i) => [String(i), pointTitle(sketch, point, i)]);
    pick(this.first, points, sketch.base);
    pick(this.second, points, sketch.tip);
    this.which.value = "first";
    this.draw();
  }

  swap() {
    if (!this.active) return;
    [this.first.value, this.second.value] = [this.second.value, this.first.value];
    this.draw();
  }

  useAxis() {
    if (!this.active) return;
    this.first.value = this.active.sketch.base;
    this.second.value = this.active.sketch.tip;
    this.draw();
  }

  choose(event) {
    if (!this.active) return;
    const scene = this.svg.getScreenCTM();
    if (!scene) return;
    let distance = Infinity;
    let chosen = null;
    for (const [i, item] of this.active.sketch.outline.entries()) {
      const screen = new DOMPoint(...item).matrixTransform(scene);
      const d = Math.hypot(screen.x - event.clientX, screen.y - event.clientY);
      if (d < distance) {
        chosen = i;
        distance = d;
      }
    }
    if (chosen !== null && distance <= 22) {
      if (this.which.value === "first") {
        this.first.value = chosen;
        this.which.value = "second";
      } else {
        this.second.value = chosen;
        this.which.value = "first";
      }
      this.draw();
    }
  }

  draw() {
    if (!this.active || !this.box.open) return;
    const i = Number(this.first.value), j = Number(this.second.value);
    const current = this.active;
    const titled = this.selector.options[this.selector.selectedIndex].text;
    if (i === j) {
      plotDrawing(this.svg, current, [], false);
      this.summary.replaceChildren(el("p", "选择不同的两个外缘点。", "hint"));
      return;
    }
    const line = measure(current, i, j);
    const location = item => number(item) + " " + line.unit;
    this.panel.textContent = titled + " · 原始位置的两点距离";
    plotDrawing(this.svg, current, [
      {segments: [line.points], kind: "station-selected", title: "当前卡尺两点，长度 " + location(line.length)},
    ], false);
    this.summary.replaceChildren(facts([
      ["第一点", this.first.options[this.first.selectedIndex].text],
      ["第二点", this.second.options[this.second.selectedIndex].text],
      ["沿原图平面长度", location(line.length)],
      ["沿基尖方向变化", location(line.long)],
      ["垂直基尖方向变化", location(line.cross)],
      ["原坐标长度", number(line.raw)],
    ]));
  }
}

