import {Measurements} from "./pictures.js";
import {Envelope} from "./envelope.js";
import {Overlay} from "./overlay.js";
import {SheetArchive} from "./archive.js";
import {get, id, parseStations, pick, send} from "./ui.js";

const query = id("query");
const sheet = id("store-sheet");
const tabs = [...id("views").querySelectorAll("[data-view]")];
const panels = [...document.querySelectorAll("[data-pane]")];
let sourceChoices;
let previewSeq = 0;
let visibleRequest = null;
let saving = false;

function notify(message, error = false) {
  id("notice").textContent = message;
  id("notice").classList.toggle("bad", error);
}

function show(target) {
  for (const panel of panels) panel.hidden = panel.id !== target;
  for (const tab of tabs) {
    if (tab.dataset.view === target) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
}

function setup(unit) {
  const fields = query.elements;
  const kind = fields[unit + "_kind"].value;
  const selector = fields[unit + "_key"];
  const scale = fields[unit + "_length"];
  return {kind, selector, scale};
}

function customize(side) {
  const {kind, selector, scale} = setup(side);
  const from = sourceChoices[kind] ?? [];
  pick(selector, [["", "请选择原图"], ...from.map(item => [item.id, item.title])], selector.value);
  selector.required = Boolean(kind);
  selector.disabled = !kind;
  scale.disabled = !kind;
}

function sideQuery(name) {
  const {kind, selector, scale} = setup(name);
  if (!kind) return null;
  if (!selector.value) throw new Error((name === "first" ? "左" : "右") + "边还未选原图。");
  return {kind, key: selector.value, scale_mm: scale.value ? scale.valueAsNumber : null};
}

function readChoice() {
  return {first: sideQuery("first"), second: sideQuery("second"),
          stations: parseStations(query.elements.stations.value)};
}

const player = new Measurements();
const envelope = new Envelope(readChoice, notify);
const overlay = new Overlay(readChoice, notify);
const archive = new SheetArchive(result => {
  visibleRequest = null;
  player.load(result);
  sheet.hidden = true;
  show("result");
  notify("正在查看档案里记录的原图和测量。");
}, notify);

async function sources(announce) {
  try {
    sourceChoices = await get("/sources");
    for (const side of ["first", "second"]) customize(side);
    if (announce) notify("已从原馆藏重新读取清单。");
  } catch (error) {
    notify(error.message, true);
  }
}

async function compare(event) {
  event.preventDefault();
  let input;
  try {
    input = readChoice();
  } catch (error) {
    notify(error.message, true);
    return;
  }
  const sequence = ++previewSeq;
  const button = event.submitter;
  button.disabled = true;
  try {
    const result = await send("/preview", input);
    if (sequence === previewSeq) {
      player.load(result);
      visibleRequest = input;
      sheet.hidden = false;
      if (!sheet.elements.title.value) sheet.elements.title.value = result.first.title + " · 测量";
      show("result");
      notify("已按实际原图测出截面、轮廓和分区。");
    }
  } catch (error) {
    if (sequence === previewSeq) notify(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function save(event) {
  event.preventDefault();
  if (!visibleRequest || saving) return;
  saving = true;
  const submit = event.submitter;
  submit.disabled = true;
  try {
    const result = await send("/sheets", {
      ...visibleRequest, title: sheet.elements.title.value, purpose: sheet.elements.purpose.value,
    });
    await archive.load(false);
    archive.set(result);
    notify("测量单已保存，可以在档案里重新打开。");
    show("sheets");
  } catch (error) {
    notify(error.message, true);
  } finally {
    saving = false;
    submit.disabled = false;
  }
}

for (const side of ["first", "second"]) {
  query.elements[side + "_kind"].addEventListener("change", () => customize(side));
}
query.addEventListener("change", () => {
  envelope.update(Boolean(setup("second").kind));
  overlay.clear();
});
query.addEventListener("submit", compare);
sheet.addEventListener("submit", save);
id("reload-sources").addEventListener("click", () => sources(true));
for (const button of tabs) button.addEventListener("click", () => show(button.dataset.view));
show("result");
sources(false);
envelope.update(false);
archive.load(false);

