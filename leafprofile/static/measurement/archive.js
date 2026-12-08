import {action, catalog, el, get, id, send, stamp} from "./ui.js";

function href(sheet, filename) {
  const query = new URLSearchParams({revision: sheet.revision});
  return "/api/measurement/sheets/" + encodeURIComponent(sheet.id) + "/" + filename + "?" + query;
}

export class SheetArchive {
  constructor(display, notice) {
    this.display = display;
    this.notice = notice;
    this.catalog = [];
    this.current = null;
    this.activeLoad = 0;
    this.filter = id("filter");
    this.notes = id("record-note");
    this.filter.addEventListener("input", () => this.draw());
    this.filter.addEventListener("submit", event => event.preventDefault());
    this.notes.addEventListener("submit", event => this.note(event));
    id("reload-sheets").addEventListener("click", () => this.load(true));
    id("show-saved").addEventListener("click", () => {
      if (this.current) this.display(this.current.measures);
    });
    id("remove-sheet").addEventListener("click", () => this.remove());
  }

  async open(key) {
    const sequence = ++this.activeLoad;
    try {
      const archived = await get("/sheets/" + encodeURIComponent(key));
      if (sequence === this.activeLoad) {
        this.set(archived);
        this.notice("已打开当时保存的测量单。");
      }
    } catch (error) {
      if (sequence === this.activeLoad) this.notice(error.message, true);
    }
  }

  async load(mark) {
    try {
      this.catalog = await get("/sheets");
      if (this.current && !this.catalog.some(row => row.id === this.current.id)) {
        this.current = null;
        id("sheet-detail").hidden = true;
      }
      this.draw();
      if (mark) this.notice("已刷新测量单清单。");
    } catch (error) {
      this.notice(error.message, true);
    }
  }

  set(loaded) {
    this.current = loaded;
    const panel = id("sheet-detail");
    panel.hidden = false;
    id("sheet-title").textContent = loaded.title;
    id("sheet-info").textContent = "修订 " + loaded.revision + " · " + loaded.sources.join(" / ");
    id("print-sheet").href = href(loaded, "print.html");
    id("record-json").href = href(loaded, "measurements.json");
    id("whole-csv").href = href(loaded, "sections.csv");
    const cards = loaded.journal.map(record => {
      const article = el("article");
      article.append(el("strong", record.category), el("p", record.text), el("p", stamp(record.created), "hint"));
      return article;
    });
    id("sheet-notes").replaceChildren(...cards);
    if (!cards.length) id("sheet-notes").append(el("p", "暂无现场说明。", "hint"));
    this.draw();
  }

  draw() {
    const needle = this.filter.elements.needle.value.trim().toLowerCase();
    const cards = this.catalog.filter(row =>
      !needle || [row.title, ...row.sources].some(value => value.toLowerCase().includes(needle)),
    );
    const rows = cards.map(entry => {
      const trigger = action(entry.title, () => this.open(entry.id));
      trigger.setAttribute("aria-pressed", String(entry.id === this.current?.id));
      return [trigger, entry.sources.join(" / "), entry.note_count, stamp(entry.modified_at)];
    });
    id("sheet-list").replaceChildren(catalog(
      ["测量单", "原始描图", "说明", "更新时间"], rows,
      "曾保存的测量单", "没有符合条件的测量单。",
    ));
  }

  async note(event) {
    event.preventDefault();
    const row = this.current;
    if (!row) return;
    const {category, text} = this.notes.elements;
    const submit = event.submitter;
    submit.disabled = true;
    try {
      const after = await send("/sheets/" + encodeURIComponent(row.id) + "/note", {
        revision: row.revision, category: category.value, text: text.value,
      });
      if (this.current?.id === row.id) {
        this.set(after);
        text.value = "";
      }
      await this.load(false);
      this.notice("现场说明已保存。");
    } catch (error) {
      this.notice(error.message, true);
    } finally {
      submit.disabled = false;
    }
  }

  async remove() {
    const row = this.current;
    if (!row || !confirm("移除这份测量单？")) return;
    try {
      await send("/sheets/" + encodeURIComponent(row.id) + "/remove", {revision: row.revision});
      await this.load(false);
      this.notice("已移除测量单。");
    } catch (error) {
      this.notice(error.message, true);
    }
  }
}

