"use strict";

const el = (id) => document.getElementById(id);
const drawing = el("drawing");
const refDrawing = el("reference");
const labels = {proportion: "比例剖面", margin: "粗细叶缘", veins: "脉线草图"};
const messages = {empty: "参考库为空", outside: "拒识 · 超出本馆参考范围", ambiguous: "拒识 · 前两类证据过近"};
const modes = {outline: "沿外缘逐点点击，至少 8 点，提交时自动闭合。",
  base: "点选现有外缘点作为叶基。", tip: "点选现有外缘点作为叶尖。",
  midrib: "从叶基开始逐点描中脉，再结束脉线。", branch: "从靠近中脉处开始描侧脉，再结束脉线。"};
const emptySketch = () => ({outline: [], veins: [], base: null, tip: null});
let sketch = emptySketch(), activeCase = null, activeVerdict = null;
let mode = "outline", pending = [], edits = [], candidateIndex = 0, channel = "proportion";
let data = null, busy = false;

async function request(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || "服务请求失败。");
  return value;
}

function status(value, error = false) {
  el("status").textContent = value;
  el("status").dataset.error = String(error);
}

async function perform(action) {
  if (busy) return;
  busy = true;
  syncControls();
  try { await action(); }
  catch (error) { status(error.message, true); }
  finally { busy = false; syncControls(); }
}

function option(value, title) { return new Option(title, value); }

async function loadLists() {
  data = await request("/api/bootstrap");
  el("ref-count").textContent = data.reference_count + " 张馆内参照";
  el("sample").replaceChildren(option("", "选择合成试片"), ...data.trials.map(item => option(item.id, item.title)));
  el("case-list").replaceChildren(option("", "选择观察稿"),
    ...data.cases.map(item => option(item.id, item.title + " · " + item.runs + " 次判读")));
  el("case-list").value = activeCase?.id ?? "";
  el("taxon").replaceChildren(option("", "由讲解员选择标本类"),
    ...Object.entries(data.taxa).map(([id, title]) => option(id, title)));
}

function svgElement(svg, kind, attrs) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", kind);
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  svg.append(element);
  return element;
}

function fit(svg, points) {
  if (!points.length) { svg.setAttribute("viewBox", "0 0 640 400"); return; }
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x = Math.min(...xs), y = Math.min(...ys), w = Math.max(...xs) - x, h = Math.max(...ys) - y;
  const border = Math.max(w, h, 1) * .09;
  svg.setAttribute("viewBox", [x - border, y - border, w + 2 * border, h + 2 * border].join(" "));
}

function trace(svg, points, color, width, fill = "none", closed = false) {
  if (points.length < 2) return;
  svgElement(svg, closed ? "polygon" : "polyline", {
    points: points.map(p => p.join(",")).join(" "), stroke: color, fill,
    "stroke-width": width, "stroke-linejoin": "round", "stroke-linecap": "round",
    "vector-effect": "non-scaling-stroke",
  });
}

function pin(svg, point, color, title, radius) {
  if (!point) return;
  const marker = svgElement(svg, "circle", {cx: point[0], cy: point[1], r: radius,
    fill: color, stroke: "#fff", "stroke-width": 1, "vector-effect": "non-scaling-stroke"});
  svgElement(marker, "title", {}).textContent = title;
}

function renderDrawing(svg, form, proof, editing = false) {
  svg.replaceChildren();
  if (!editing || (svg.dataset.frame !== "fixed")) fit(svg, form.outline);
  const radius = svg.viewBox.baseVal.width / 155;
  trace(svg, form.outline, "#44634d", 1.6, form.outline.length < 8 ? "none" : "#c9dfb8", form.outline.length >= 8);
  for (const vein of form.veins) trace(svg, vein.points, "#618465", vein.kind === "midrib" ? 1.7 : 1.1);
  if (editing) {
    for (const point of form.outline) pin(svg, point, "#5c745e", "", radius * .57);
    trace(svg, pending, "#874d2b", 2);
    if (pending.length) pin(svg, pending.at(-1), "#874d2b", "草稿脉线", radius);
  }
  for (const segment of proof?.sections ?? []) trace(svg, segment, "#9c4e26", 1.8);
  for (const stroke of proof?.strokes ?? []) trace(svg, stroke, "#9c4e26", 2.8);
  pin(svg, form.outline[form.base], "#214d36", "叶基", radius * 1.30);
  pin(svg, form.outline[form.tip], "#a35b2f", "叶尖", radius * 1.30);
}

function renderSketch(proof) {
  renderDrawing(drawing, sketch, proof, !activeCase);
  drawing.dataset.edit = String(!activeCase);
  el("draw-note").textContent = activeCase ? "正在查看存档原图。" :
    modes[mode] + " 外缘 " + sketch.outline.length + " 点，脉线 " + sketch.veins.length + " 笔。";
  el("raw").value = JSON.stringify(sketch);
  for (const button of el("tools").querySelectorAll("[data-tool]")) {
    button.setAttribute("aria-pressed", String(button.dataset.tool === mode));
  }
}

function syncControls() {
  for (const id of ["blank", "sample", "case-list", "import", "verdict-list", "taxon"]) el(id).disabled = busy;
  el("submit").disabled = busy || Boolean(activeCase) || !data;
  el("title").readOnly = busy || Boolean(activeCase);
  el("rerun").disabled = busy || !activeCase;
  el("add-ref").disabled = busy || !activeCase || Boolean(activeCase.enrolled);
  el("tools").hidden = Boolean(activeCase);
}

function draft(form, title) {
  sketch = structuredClone(form);
  activeCase = activeVerdict = null;
  edits = [];
  pending = [];
  mode = "outline";
  channel = "proportion";
  drawing.dataset.frame = form.outline.length ? "" : "fixed";
  el("title").value = title;
  el("case-list").value = "";
  renderResults();
  syncControls();
}

function openCase(item, verdictId = item.active_verdict ?? item.verdicts[0]?.id) {
  activeCase = item;
  sketch = item.sketch;
  el("title").value = item.title;
  el("case-list").value = item.id;
  el("sample").value = "";
  showVerdict(verdictId);
  syncControls();
}

function showVerdict(id) {
  activeVerdict = activeCase.verdicts.find(item => item.id === id);
  candidateIndex = 0;
  channel = "proportion";
  renderResults();
}

function fmt(value) { return value == null ? "—" : value.toFixed(3); }

function ruleText(result) {
  const thresholds = result.thresholds || {};
  const rule = result.rule || null;
  const version = rule?.version ?? 0;
  const edition = !rule || rule.source === "factory"
    ? "出厂规则 v0"
    : `阈值版本 v${version}（${rule.source === "suggested" ? "采用校准建议" : "自定义采用"}）`;
  const tag = rule?.id ? ` · 归档版本号 ${rule.id.slice(0, 8)}` : "";
  return `本条判读使用的规则 · ${result.model || "profile-v1"} · ${edition}${tag}` +
    ` · 距离上限 ${fmt(thresholds.distance)} · 并列分差下限 ${fmt(thresholds.gap)}` +
    "。阈值后来更新时，这里仍显示本判读归档时使用的规则。";
}

function evidenceLabel(name, part) {
  if (!part.used) return labels[name] + " · 至少一图未记录";
  let metrics;
  if (name === "proportion") metrics = "面积比 " + fmt(part.query.area) + " / " + fmt(part.reference.area);
  if (name === "margin") metrics = "细 " + fmt(part.query.fine) + " / " + fmt(part.reference.fine) +
      "，粗 " + fmt(part.query.coarse) + " / " + fmt(part.reference.coarse);
  if (name === "veins") metrics = "侧脉 " + part.query.branch_count + " / " + part.reference.branch_count + " 笔";
  return labels[name] + " · " + metrics + " · 距离 " + fmt(part.distance);
}

function renderResults() {
  const result = activeVerdict?.result;
  const outcome = el("outcome");
  outcome.dataset.rejected = String(Boolean(result && !result.suggested));
  outcome.textContent = !result ? "选择试片或绘制一张叶片，提交后查看判读。" :
    (result.suggested ? "候选建议 · " + data.taxa[result.suggested] : messages[result.state]) +
    " ｜ 分差 " + fmt(result.gap) + " ｜ 参照 " + activeVerdict.reference_ids.length + " 张";
  const ruleLine = el("rule-line");
  if (result) {
    ruleLine.hidden = false;
    ruleLine.textContent = ruleText(result);
  } else {
    ruleLine.hidden = true;
    ruleLine.textContent = "";
  }
  el("history").hidden = !result;
  el("enroll").hidden = !activeCase;
  el("add-ref").textContent = activeCase?.enrolled ? "已补录 · " + data.taxa[activeCase.enrolled.taxon] : "补录";
  const list = el("verdict-list");
  list.replaceChildren(...(activeCase?.verdicts ?? []).map((item, index, all) =>
    option(item.id, "第 " + (all.length - index) + " 次 · " + new Date(item.created_at).toLocaleTimeString())));
  if (result) list.value = activeVerdict.id;
  el("candidates").replaceChildren();
  for (const [index, candidate] of (result?.candidates ?? []).entries()) {
    const button = document.createElement("button");
    button.className = "candidate";
    button.setAttribute("aria-pressed", String(index === candidateIndex));
    const name = document.createElement("span");
    name.textContent = data.taxa[candidate.taxon];
    const distance = document.createElement("span");
    distance.textContent = fmt(candidate.distance);
    button.append(name, distance);
    button.onclick = () => { candidateIndex = index; renderResults(); };
    el("candidates").append(button);
  }
  const candidate = result?.candidates[candidateIndex];
  el("comparison").hidden = !candidate;
  const proof = candidate?.parts[channel];
  renderSketch(proof?.used ? proof.query : null);
  if (!candidate) return;
  el("reference-title").textContent = candidate.reference_title;
  renderDrawing(refDrawing, candidate.reference_sketch, proof?.used ? proof.reference : null);
  el("evidence").replaceChildren();
  for (const [name, part] of Object.entries(candidate.parts)) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.channel = name;
    button.textContent = evidenceLabel(name, part);
    button.setAttribute("aria-pressed", String(name === channel));
    button.disabled = !part.used;
    button.onclick = () => { channel = name; renderResults(); };
    el("evidence").append(button);
  }
}

function checkpoint() { edits.push([structuredClone(sketch), structuredClone(pending)]); }

drawing.addEventListener("click", (event) => {
  if (activeCase || busy) return;
  const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(drawing.getScreenCTM().inverse());
  const xy = [Math.round(point.x * 100) / 100, Math.round(point.y * 100) / 100];
  if ((mode === "base" || mode === "tip") && !sketch.outline.length) return;
  checkpoint();
  drawing.dataset.frame = "fixed";
  if (mode === "outline") sketch.outline.push(xy);
  else if (mode === "base" || mode === "tip") {
    const squared = (p) => (p[0] - point.x) ** 2 + (p[1] - point.y) ** 2;
    sketch[mode] = sketch.outline.reduce((best, p, i) => squared(p) < squared(sketch.outline[best]) ? i : best, 0);
  } else pending.push(xy);
  renderSketch();
});

for (const button of el("tools").querySelectorAll("[data-tool]")) {
  button.onclick = () => {
    if (busy) return;
    if (pending.length) { status("请先结束当前脉线，或撤销草稿点。", true); return; }
    mode = button.dataset.tool;
    renderSketch();
  };
}
el("commit-stroke").onclick = () => {
  if (busy) return;
  if (pending.length < 2) { status("每笔脉线至少 2 点。", true); return; }
  checkpoint();
  sketch.veins.push({kind: mode, points: pending});
  pending = [];
  renderSketch();
  status("脉线已加入描图。");
};
el("undo").onclick = () => {
  if (busy || !edits.length) return;
  [sketch, pending] = edits.pop();
  renderSketch();
};
el("blank").onclick = () => {
  el("sample").value = "";
  draft(emptySketch(), "");
  status("已打开空白描图。");
};
el("sample").onchange = (event) => {
  const selected = data.trials.find(item => item.id === event.target.value);
  if (selected) { draft(selected.sketch, selected.title); status("已载入合成试片。"); }
};
el("import").onclick = () => {
  try {
    const raw = JSON.parse(el("raw").value);
    if (!raw || !Array.isArray(raw.outline) || !Array.isArray(raw.veins ?? []))
      throw new Error("描图需要 outline 和可选的 veins 数组。");
    const point = (p) => Array.isArray(p) && p.length === 2 && p.every(x => Number.isFinite(x) && Math.abs(x) <= 1e6);
    if (raw.outline.length > 512 || !raw.outline.every(point) || (raw.veins ?? []).length > 40 ||
        !(raw.veins ?? []).every(v => v && ["midrib", "branch"].includes(v.kind)
          && Array.isArray(v.points) && v.points.length <= 64 && v.points.every(point)))
      throw new Error("描图的坐标或脉线结构无效。");
    draft({...raw, veins: raw.veins ?? []}, el("title").value);
    status("已载入描图。");
  } catch (error) { status("导入失败 · " + error.message, true); }
};
el("case-list").onchange = (event) => perform(async () => {
  if (!event.target.value) return;
  openCase(await request("/api/cases/" + event.target.value));
  status("已打开存档。");
});
el("verdict-list").onchange = (event) => showVerdict(event.target.value);
el("analyze").onsubmit = (event) => {
  event.preventDefault();
  if (activeCase) return;
  perform(async () => {
    if (pending.length) throw new Error("请先结束正在绘制的脉线。");
    openCase(await request("/api/cases", {sketch, title: el("title").value}));
    await loadLists();
    status("观察稿及判读已存档。");
  });
};
el("rerun").onclick = () => perform(async () => {
  openCase(await request("/api/cases/" + activeCase.id + "/rerun", {}));
  await loadLists();
  status("重判已存档，可以切回之前的判读。");
});
el("enroll").onsubmit = (event) => {
  event.preventDefault();
  perform(async () => {
    const taxon = el("taxon").value;
    if (!taxon) throw new Error("请先选择虚构标本类。");
    const saved = await request("/api/cases/" + activeCase.id + "/enroll", {taxon});
    openCase(saved.case, activeVerdict.id);
    await loadLists();
    status("补录完成。用当前库重判可查看采用新参照的结果。");
  });
};

renderSketch();
perform(async () => { await loadLists(); status("选择试片，或绘制自己的叶片轮廓。"); });
