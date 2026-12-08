import {plotDrawing} from "./draw.js";
import {action, catalog, id, number, send} from "./ui.js";

export class Envelope {
  constructor(query, notice) {
    this.query = query;
    this.notice = notice;
    this.form = id("sensitivity");
    this.output = id("sensitivity-table");
    this.graph = id("compare-intervals");
    this.figure = id("interval-image");
    this.ticket = 0;
    this.form.addEventListener("submit", event => this.run(event));
  }

  update(ready) {
    const select = this.form.elements.side;
    select.querySelector('[value="second"]').disabled = !ready;
    if (!ready) select.value = "first";
    this.ticket++;
    this.output.replaceChildren();
    this.graph.hidden = true;
  }

  async run(event) {
    event.preventDefault();
    const sequence = ++this.ticket;
    const button = event.submitter;
    button.disabled = true;
    try {
      const choice = this.query();
      const side = this.form.elements.side.value;
      const drawing = choice[side];
      if (!drawing) throw new Error("请先在表单中选中右图。");
      const result = await send("/envelope", {
        drawing, stations: choice.stations, tolerance: this.form.elements.tolerance.valueAsNumber,
      });
      if (sequence === this.ticket) {
        this.data = result;
        this.render(result);
        this.show(result.rows.find(row => row.location === result.largest));
        this.notice("已按原图显示最不稳定的采样截面。");
      }
    } catch (error) {
      if (sequence === this.ticket) this.notice(error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  render(data) {
    const rows = data.rows.map(row => [
      action(Math.round(row.location * 100) + "%", () => this.show(row)), number(row.current),
      number(row.minimum), number(row.maximum), number(row.delta), number(row.delta_mm),
    ]);
    this.output.replaceChildren(catalog(
      ["定点", "原相对宽", "最低样本", "最高样本", "差值", "差值 mm"],
      rows, "复测对照",
    ));
  }

  show(row) {
    if (!row) return;
    this.graph.hidden = false;
    const pct = value => number(value * 100, 1) + "%";
    id("interval-caption").textContent = this.data.source.title + "，比较 " + pct(row.lowest) +
      "（蓝线，较窄）与 " + pct(row.highest) + "（橙线，较宽）。";
    plotDrawing(this.figure, this.data.source, [
      {segments: row.evidence[0], kind: "station-secondary", title: pct(row.lowest) + " 处达到样本较窄值"},
      {segments: row.evidence[1], kind: "station-selected", title: pct(row.highest) + " 处达到样本较宽值"},
    ], true);
  }
}

