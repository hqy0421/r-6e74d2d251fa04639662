export const id = name => document.getElementById(name);

export function el(tag, label, style) {
  const item = document.createElement(tag);
  if (label !== undefined) item.textContent = label;
  if (style) item.className = style;
  return item;
}

export function action(label, run) {
  const button = el("button", label);
  button.type = "button";
  button.addEventListener("click", run);
  return button;
}

export function pick(field, rows, value) {
  field.replaceChildren(...rows.map(([key, label]) => new Option(label, String(key))));
  if (rows.some(([key]) => String(key) === String(value))) field.value = String(value);
}

export function number(value, max = 3) {
  return value == null ? "—" : value.toLocaleString("zh-Hans", {maximumFractionDigits:max});
}

export function stamp(value) {
  return new Date(value).toLocaleString("zh-Hans", {dateStyle: "short", timeStyle: "short"});
}

export function catalog(heads, rows, label, empty) {
  if (!rows.length) return el("p", empty, "hint");
  const wrapper = el("div", undefined, "table-box");
  wrapper.tabIndex = 0;
  const table = el("table");
  table.setAttribute("aria-label", label);
  const header = table.createTHead().insertRow();
  for (const descriptor of heads) {
    const th = el("th", descriptor);
    th.scope = "col";
    header.append(th);
  }
  const data = table.createTBody();
  rows.forEach(values => {
    const row = data.insertRow();
    values.forEach((value, i) => {
      const cell = el(i ? "td" : "th");
      if (!i) cell.scope = "row";
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? "—";
      row.append(cell);
    });
  });
  wrapper.append(table);
  return wrapper;
}

export function facts(values) {
  const dl = el("dl", undefined, "properties");
  for (const [key, value] of values) {
    dl.append(el("dt", key), el("dd", value ?? "—"));
  }
  return dl;
}

export class ServiceError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function get(path, init) {
  const response = await fetch("/api/measurement" + path, init);
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) throw new ServiceError(data?.error ?? "请求失败", response.status);
  return data;
}

export function send(path, payload) {
  return get(path, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  });
}

export function parseStations(input) {
  const fields = input.trim().split(/[，,\s]+/).filter(Boolean);
  if (fields.some(field => !/^\d{1,2}$/.test(field))) {
    throw new Error("截面请输入以空格或逗号分隔的 1 至 99 整数。");
  }
  return fields.map(Number);
}

