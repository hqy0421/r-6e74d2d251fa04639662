"use strict";

const el = (id) => document.getElementById(id);

const BUCKET_LABELS = {
  drained: "本类已排空 · 按库外统计",
  outside: "库外试片",
  boundary: "两类边界 · 并列",
  known: "本类仍有其他系列",
};
const STATE_LABELS = {
  suggested: "可建议",
  outside: "拒识 · 超出范围",
  ambiguous: "拒识 · 前类过近",
  empty: "参考库为空",
};
const SOURCE_LABELS = { factory: "出厂内置", suggested: "采用校准建议", custom: "自定义采用" };

let report = null;
let busy = false;

async function request(path, payload) {
  const response = await fetch(path, payload === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || "服务请求失败。");
  return value;
}

function setStatus(message, error = false) {
  const node = el("calib-status");
  node.textContent = message;
  node.dataset.error = String(error);
}

function h(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function fmt(value, digits = 3) {
  return value == null ? "—" : Number(value).toFixed(digits);
}

function ruleTitle(rule) {
  if (!rule) return "未知规则";
  const version = rule.version ?? 0;
  const where = rule.source === "factory" ? "出厂规则（v0）" : `已启用阈值版本 v${version}`;
  return `${rule.model || "profile-v1"} · ${where} · 距离上限 ${fmt(rule.distance)} · 并列分差下限 ${fmt(rule.gap)}`;
}

function outcomeTag(outcome) {
  const rejected = outcome.state !== "suggested" && outcome.state !== "empty";
  const tag = h("span", "outcome-tag " + (rejected ? "reject" : "accept"),
    STATE_LABELS[outcome.state] || outcome.state);
  tag.title = `分差 ${fmt(outcome.gap)} ｜ 规则 距离≤${fmt(outcome.thresholds?.distance)} 分差≥${fmt(outcome.thresholds?.gap)}`;
  return tag;
}

function renderCurrentRule(rule) {
  const card = el("current-rule-card");
  card.replaceChildren();
  card.append(h("span", "rule-kicker", "当前生效规则（新判读使用）"));
  card.append(h("strong", "rule-name", ruleTitle(rule)));
  if (rule.created_at) {
    card.append(h("span", "rule-time", "启用时间 " + new Date(rule.created_at).toLocaleString()
      + (rule.id ? " ｜ 版本号 " + rule.id.slice(0, 8) : "")));
  } else {
    card.append(h("span", "rule-time", "尚未采纳校准结果；判读使用应用内置阈值。"));
  }
}

function renderPolicies(policies) {
  const box = el("policy-history");
  box.replaceChildren();
  if (!policies || !policies.length) {
    box.append(h("p", "caption", "还没有采纳过新阈值；采纳后每个版本都会留档。"));
    return;
  }
  const table = h("table", "policy-table");
  const head = h("tr");
  for (const text of ["版本", "来源", "距离上限", "分差下限", "启用时间", "状态"]) head.append(h("th", null, text));
  const thead = h("thead");
  thead.append(head);
  table.append(thead);
  const body = h("tbody");
  for (const policy of policies) {
    const row = h("tr");
    row.append(h("td", null, "v" + policy.version));
    row.append(h("td", null, SOURCE_LABELS[policy.source] || policy.source));
    row.append(h("td", "num", fmt(policy.distance)));
    row.append(h("td", "num", fmt(policy.gap)));
    row.append(h("td", null, new Date(policy.created_at).toLocaleString()));
    row.append(h("td", null, policy.active ? "使用中" : "已归档"));
    body.append(row);
  }
  table.append(body);
  box.append(table);
}

function statCard(value, label, hint) {
  const card = h("div", "stat-card");
  card.append(h("div", "stat-value", String(value)));
  card.append(h("div", "stat-label", label));
  if (hint) card.append(h("div", "stat-hint", hint));
  return card;
}

function renderSummary(report) {
  const s = report.statistics;
  const taxonTotal = report.items.filter((row) => row.taxon).length;
  const grid = el("calib-summary");
  grid.replaceChildren();
  grid.append(
    statCard(s.total, "校准试识条目", "5 张试片 + 8 张参照拓描作探针"),
    statCard(s.drained_count, "排除同系列后排空本类", "按库外试片统计"),
    statCard(s.outside_count, "明确库外试片", "试片 D · 库外宽形"),
    statCard(s.out_of_library_count, "计入库外统计合计", "排空本类 + 库外试片"),
    statCard(s.tie_count, "原始并列行", "分差小于 " + fmt(report.protocol.tie_report_gap)),
    statCard(`${s.current_rule_eval.correct}/${s.total}`, "当前规则协议命中",
      Object.entries(s.current_rule_eval.states).map(([k, v]) => `${STATE_LABELS[k] || k} ${v}`).join(" · ")),
    statCard(`${s.suggested_rule_eval.correct}/${s.total}`, "建议规则协议命中",
      Object.entries(s.suggested_rule_eval.states).map(([k, v]) => `${STATE_LABELS[k] || k} ${v}`).join(" · ")),
    statCard(`${s.naive_suggested_correct}/${taxonTotal}`, "未隔开对照的“正确”数", "同系列拓描参与比较时的虚高结果"),
  );
  const leak = s.match_envelope, ext = s.external_envelope;
  el("protocol-note").textContent = report.protocol.description +
    ` 对照：未排除同系列时，同展板拓描最近距离仅 ${fmt(leak.same_series_min, 4)}–${fmt(leak.same_series_max, 4)}，` +
    `11 个有类探针全部给出正确建议；严格隔开后，库外统计侧最近距离下沿为 ${fmt(ext.grouped_external_min, 4)}。` +
    " 当前馆藏每个类只有一个原标本系列，所以隔系列后本类均排空——本次校准校准的是拒识边界；" +
    "若要估计跨原标本的分类准确率，需要为每个类补录更多不同展板的拓描。";
}

function renderSeries(report) {
  const box = el("series-list");
  box.replaceChildren();
  for (const spec of report.series) {
    const card = h("div", "series-card");
    const head = h("div", "series-head");
    head.append(h("strong", null, spec.label));
    head.append(h("span", "badge " + (spec.taxon ? "badge-class" : "badge-out"),
      spec.taxon_title || "馆内无类"));
    card.append(head);
    const refs = h("p", "series-members");
    refs.append(h("span", "member-k", "参照拓描："));
    refs.append(document.createTextNode(spec.reference_titles.length
      ? spec.reference_titles.join("、") + `（库内 ${spec.live_reference_count} 张）`
      : "无"));
    card.append(refs);
    const trials = h("p", "series-members");
    trials.append(h("span", "member-k", "同系列试片："));
    trials.append(document.createTextNode(spec.trial_titles.length ? spec.trial_titles.join("、") : "无"));
    card.append(trials);
    box.append(card);
  }
}

function rankBlock(title, ranking, { main = false, note = "" } = {}) {
  const block = h("div", "rank-block" + (main ? " rank-main" : " rank-naive"));
  block.append(h("h4", "rank-title", title));
  if (note) block.append(h("p", "rank-note", note));
  const list = h("div", "rank-rows");
  const scale = 0.6;
  for (const [index, candidate] of (ranking.candidates || []).entries()) {
    const row = h("div", "rank-row" + (index === 0 ? " is-nearest" : ""));
    const name = h("span", "rank-name", candidate.taxon_title + (index === 0 ? " · 最近" : ""));
    const barWrap = h("span", "rank-bar-wrap");
    const bar = h("span", "rank-bar");
    const width = Math.max(2, Math.min(100, (candidate.distance / scale) * 100));
    bar.style.width = width + "%";
    bar.title = "距离 " + candidate.distance.toFixed(6);
    barWrap.append(bar);
    const value = h("span", "rank-value", fmt(candidate.distance));
    row.append(name, barWrap, value);
    list.append(row);
  }
  block.append(list);
  if (ranking.gap != null) {
    block.append(h("p", "rank-gap", `前两类分差 gap = ${fmt(ranking.gap)}` +
      (ranking.tie ? " ｜ 并列（小于并列带 " + fmt(report.protocol.tie_report_gap) + "）" : "")));
  }
  return block;
}

function renderItem(row) {
  const card = h("article", "cal-item" + (row.grouped.tie || row.bucket === "boundary" ? " is-tie" : ""));
  const head = h("div", "item-head");
  const titles = h("div", "item-titles");
  titles.append(h("h3", null, row.title));
  titles.append(h("p", "item-series", row.series_label));
  head.append(titles);
  const badges = h("div", "item-badges");
  badges.append(h("span", "badge badge-kind", row.kind === "reference" ? "参照拓描探针" : "合成试片"));
  badges.append(h("span", "badge bucket-" + row.bucket, BUCKET_LABELS[row.bucket] || row.bucket));
  if (row.grouped.tie) badges.append(h("span", "badge badge-tie", "并列"));
  head.append(badges);
  card.append(head);

  const excluded = h("p", "excluded-line");
  excluded.append(h("span", "member-k", "每次试识排除同系列图："));
  excluded.append(document.createTextNode(row.excluded_titles.length
    ? row.excluded_titles.join("、")
    : "当前库中没有该系列的参照（不排除任何参照）"));
  card.append(excluded);

  const grid = h("div", "rank-grid");
  grid.append(rankBlock("隔系列试识 · 校准口径（原始距离）", row.grouped, { main: true }));
  grid.append(rankBlock("未排除同系列 · 乐观对照（原始距离）", row.naive, {
    note: row.same_series_best_distance != null
      ? `同系列最近距离 ${fmt(row.same_series_best_distance, 4)} —— 这就是“用同展板一张检验另一张”的虚高来源。`
      : "该试片没有同系列馆藏参照，两种口径排名相同。",
  }));
  card.append(grid);

  const outcomeBar = h("div", "outcome-bar");
  const cur = h("span", "outcome-line");
  cur.append(document.createTextNode("当前规则（v" + (report.current_rule.version ?? 0) + "）："));
  cur.append(outcomeTag(row.grouped.current_outcome));
  const sug = h("span", "outcome-line");
  sug.append(document.createTextNode("建议规则（" + fmt(report.suggestion.distance) + "/" + fmt(report.suggestion.gap) + "）："));
  sug.append(outcomeTag(row.grouped.suggested_outcome));
  if (row.grouped.current_outcome.state !== row.grouped.suggested_outcome.state) {
    sug.append(h("span", "state-diff", "规则改变了拒识理由，但仍为拒识"));
  }
  outcomeBar.append(cur, sug);
  card.append(outcomeBar);
  return card;
}

function renderItems() {
  const onlyTies = el("only-ties").checked;
  const box = el("calib-items");
  box.replaceChildren();
  const rows = report.items.filter((row) =>
    !onlyTies || row.grouped.tie || row.bucket === "boundary" || row.bucket === "outside");
  if (!rows.length) {
    box.append(h("p", "caption", "没有符合筛选的条目。"));
    return;
  }
  for (const row of rows) box.append(renderItem(row));
}

function render(data) {
  report = data;
  renderCurrentRule(data.current_rule);
  el("suggest-distance").value = data.suggestion.distance;
  el("suggest-gap").value = data.suggestion.gap;
  el("suggest-rationale").textContent = "建议依据 · " + data.suggestion.rationale;
  renderPolicies(data.policies || []);
  renderSummary(data);
  renderSeries(data);
  renderItems();
}

async function loadReport(announce) {
  const data = await request("/api/calibration");
  render(data);
  if (announce) setStatus("已按当前馆藏重新计算系列隔开校准。");
  else setStatus("校准完成：请查看原始距离、并列行与建议阈值，再决定是否采用。");
}

async function adopt(source) {
  if (busy) return;
  const distance = Number(el("suggest-distance").value);
  const gap = Number(el("suggest-gap").value);
  if (!Number.isFinite(distance) || !Number.isFinite(gap)) {
    setStatus("请填写有效的阈值数值。", true);
    return;
  }
  if (source === "suggested" &&
      (Math.abs(distance - report.suggestion.distance) > 1e-9 ||
       Math.abs(gap - report.suggestion.gap) > 1e-9)) {
    setStatus("“采用建议阈值”需要与建议值一致；如需调整请用“采用填写值”。", true);
    return;
  }
  busy = true;
  for (const id of ["adopt-suggested", "adopt-custom", "rerun-calib"]) el(id).disabled = true;
  try {
    const result = await request("/api/calibration/adopt", { distance, gap, source });
    render(result.report);
    setStatus(`已启用阈值版本 v${result.policy.version}（距离 ${fmt(result.policy.distance)} / 分差 ${fmt(result.policy.gap)}）。` +
      " 此后新建判读与重判使用新规则；已归档判读仍显示各自当时使用的规则。");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    busy = false;
    for (const id of ["adopt-suggested", "adopt-custom", "rerun-calib"]) el(id).disabled = false;
  }
}

el("rerun-calib").onclick = () => {
  if (busy) return;
  busy = true;
  el("rerun-calib").disabled = true;
  loadReport(true).catch((error) => setStatus(error.message, true))
    .finally(() => { busy = false; el("rerun-calib").disabled = false; });
};
el("adopt-suggested").onclick = () => adopt("suggested");
el("adopt-custom").onclick = () => adopt("custom");
el("only-ties").onchange = renderItems;

loadReport().catch((error) => setStatus("校准读取失败 · " + error.message, true));
