// The portal's page. Plain JavaScript, no libraries.
//
// What is picked (group, range, filters, words) lives in the address after the
// "#", so the back button works and a question can be bookmarked. Browsers
// never send that part to a server.
//
// Text from notes and GitHub is only ever added as text, never as HTML.
"use strict";

const $ = id => document.getElementById(id);
const SLOTS = 6;                     // colors; the rest of the values share "other"
let timezone;                        // the homelab's, for showing times
let state = { group: "kind", range: 14, contains: "", filters: [] };   // plus from and to, for a picked bar
let colors = new Map();              // value -> color number, for the current grouping
let shown = 0, asked = 0;

function el(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}
const dot = value => {
  const d = el("span", { className: "dot" });
  d.style.background = color(value);
  return d;
};
const color = value => value === null ? "var(--none)" : colors.has(value) ? `var(--c${colors.get(value)})` : "var(--other)";
const name = value => value === null ? "(none)" : value;
const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;

// A day is a plain date, so show it without shifting it to another time zone.
const day = (iso, options = { month: "short", day: "numeric" }) =>
  new Date(iso + "T00:00:00Z").toLocaleDateString("en-US", { ...options, timeZone: "UTC" });
const moment = iso => new Date(iso).toLocaleString("en-US", {
  timeZone: timezone, month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  ...(new Date(iso).getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }),
});
const today = () => new Date().toLocaleDateString("en-CA", { timeZone: timezone });   // yyyy-mm-dd
const addDays = (iso, n) => {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
function next(iso, unit) {
  if (unit === "day") return addDays(iso, 1);
  if (unit === "week") return addDays(iso, 7);
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCMonth(d.getUTCMonth() + 1);
  return d.toISOString().slice(0, 10);
}

async function call(path, data) {
  const response = await fetch(path, data && {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  if (response.status === 401) { location.href = "/login"; return new Promise(() => {}); }
  const answer = await response.json().catch(() => ({ error: "The portal didn't answer. Try again." }));
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

// --- What is picked ---------------------------------------------------------
function change(changes) {
  const before = state;
  state = { ...state, ...changes };
  if (state.group !== before.group || state.range !== before.range) colors = new Map();
  const address = "#" + encodeURIComponent(JSON.stringify(state));
  if (address !== location.hash) history.pushState(null, "", address);
  show();
}

function readAddress() {
  const start = { group: "kind", range: 14, contains: "", filters: [] };
  try {
    state = { ...start, ...JSON.parse(decodeURIComponent(location.hash.slice(1))) };
  } catch {
    state = start;
  }
  colors = new Map();
}

const addFilter = (field, value) => {
  if (!state.filters.some(f => f.field === field && f.value === value))
    change({ filters: [...state.filters, { field, value }] });
};

function question() {
  const ask = { group: state.group, contains: state.contains, filters: state.filters };
  if (state.from) Object.assign(ask, { from: state.from, to: state.to });
  else if (state.range) Object.assign(ask, { from: addDays(today(), 1 - state.range), to: today() });
  return ask;
}

// --- Showing the answer -----------------------------------------------------
async function show() {
  const mine = ++asked;                         // a slower, older answer is dropped
  let answer;
  try {
    answer = await call("/api/timeline", question());
  } catch (e) {
    if (mine === asked) { $("problem").textContent = e.message; $("problem").hidden = false; }
    return;
  }
  if (mine !== asked) return;
  $("problem").hidden = true;
  $("range").value = state.range;
  if (document.activeElement !== $("contains")) $("contains").value = state.contains;
  showFields(answer.fields);
  showChips();
  showChart(answer);
  $("total").textContent = plural(answer.total, "event");
  $("list").replaceChildren();
  shown = 0;
  showEvents(answer);
  if (!$("sql").open) $("query").value = answer.sql;
  $("query").dataset.chart = answer.sql;
}

function showFields(fields) {
  const options = [{ name: "kind" }, ...fields];
  if (!options.some(f => f.name === state.group)) options.push({ name: state.group });
  $("group").replaceChildren(...options.map(f =>
    new Option(f.events ? `${f.name} (${f.events})` : f.name, f.name, false, f.name === state.group)));
}

function showChips() {
  const chip = (text, remove) => el("button", { type: "button", onclick: remove, ariaLabel: `Remove ${text}` }, `${text} ×`);
  const chips = state.filters.map((f, i) => chip(`${f.field}: ${name(f.value)}`,
    () => change({ filters: state.filters.filter((_, n) => n !== i) })));
  if (state.from) chips.push(chip(state.from === state.to ? day(state.from) : `${day(state.from)} to ${day(state.to)}`,
    () => change({ from: undefined, to: undefined })));
  $("chips").replaceChildren(...chips);
}

// Values keep their color while filters change. A value that is new takes a
// color nothing on the chart is using.
function pickColors(totals) {
  totals = new Map([...totals].filter(([value]) => value !== null));    // "(none)" is always gray
  for (const value of colors.keys()) if (!totals.has(value)) colors.delete(value);
  const free = [...Array(SLOTS).keys()].filter(n => ![...colors.values()].includes(n));
  for (const [value] of [...totals].sort((a, b) => b[1] - a[1]))
    if (!colors.has(value) && free.length) colors.set(value, free.shift());
}

function showChart({ bars, unit, first, last }) {
  const totals = new Map(), columns = new Map();
  if (first) {
    let start = first;
    if (unit === "week") start = addDays(first, -((new Date(first + "T00:00:00Z").getUTCDay() + 6) % 7));
    if (unit === "month") start = first.slice(0, 8) + "01";
    for (let d = start; d <= last; d = next(d, unit)) columns.set(d, new Map());
  }
  for (const [d, value, count] of bars) {
    totals.set(value, (totals.get(value) || 0) + count);
    if (!columns.has(d)) columns.set(d, new Map());
    columns.get(d).set(value, count);
  }
  pickColors(totals);

  // An event with two topics is in both, so a bar can add up to more than the events.
  const sum = values => [...values.values()].reduce((a, b) => a + b, 0);
  const most = Math.max(1, ...[...columns.values()].map(sum));
  const order = [...colors.keys(), ...(totals.has(null) ? [null] : [])];
  const step = Math.ceil(columns.size / Math.max(2, Math.floor($("chart").clientWidth / 52)));
  const marks = [...columns].map(([d, values], i) => {
    const parts = order.filter(v => values.has(v)).map(v => [v, values.get(v)]);
    const other = [...values].filter(([v]) => !order.includes(v)).reduce((a, [, n]) => a + n, 0);
    const stack = el("span", { className: "stack" }, ...parts.map(([v, n]) => piece(n / most, color(v))),
      ...(other ? [piece(other / most, "var(--other)")] : []));
    const end = addDays(next(d, unit), -1);
    const label = unit === "month" ? day(d, { month: "short", year: "numeric" })
      : unit === "week" ? `${day(d)} to ${day(end)}` : day(d, { weekday: "short", month: "short", day: "numeric" });
    const axis = (columns.size - 1 - i) % step ? "" : unit === "month" ? day(d, { month: "short" }) : day(d);
    const bar = el("button", {
      type: "button", ariaLabel: `${label}: ${sum(values)}`, onclick: () => { hideTip(); change({ from: d, to: end }); },
    }, stack, el("span", { className: "day" }, axis));
    const tip = () => showTip(bar, label, [...parts, ...(other ? [[undefined, other]] : [])]);
    bar.onpointerenter = tip; bar.onfocus = tip; bar.onpointerleave = hideTip; bar.onblur = hideTip;
    return bar;
  });
  $("chart").replaceChildren(el("span", { className: "most" }, `${most}`), ...marks);

  const rest = [...totals].filter(([v]) => !order.includes(v));
  $("legend").replaceChildren(
    ...order.map(v => el("button", { type: "button", onclick: () => addFilter(state.group, v) },
      dot(v), name(v), el("em", {}, `${totals.get(v)}`))),
    ...(rest.length ? [el("span", {}, dot(undefined), plural(rest.length, "other value"),
      el("em", {}, `${rest.reduce((a, [, n]) => a + n, 0)}`))] : []));
}

function piece(share, background) {
  const i = el("i");
  i.style.height = `${share * 100}%`;
  i.style.background = background;
  return i;
}

function showTip(bar, label, parts) {
  const tip = $("tip");
  tip.replaceChildren(el("b", {}, label),
    ...(parts.length ? parts.map(([v, n]) => el("div", {}, dot(v), `${v === undefined ? "other" : name(v)} ${n}`))
      : [el("div", {}, "nothing")]));
  tip.hidden = false;
  const box = bar.getBoundingClientRect();
  tip.style.left = `${Math.max(8, Math.min(box.left + box.width / 2 - tip.offsetWidth / 2, innerWidth - tip.offsetWidth - 8))}px`;
  tip.style.top = `${Math.max(8, box.top - tip.offsetHeight - 8)}px`;
}
const hideTip = () => { $("tip").hidden = true; };

function showEvents({ events, total }) {
  $("list").append(...events.map(event => {
    const f = event.fields;
    const about = [moment(event.time), event.kind === "merge" ? "merge" : [event.kind, f.action].filter(Boolean).join(" "),
      ...(f.topics || []), f.repo && (f.number ? `${f.repo} #${f.number}` : f.repo)].filter(Boolean).join(", ");
    // The square is the color of the event's first value that has one.
    const value = event.grouped.find(v => v === null || colors.has(v));
    const line = el("button", { type: "button", className: "event", ariaExpanded: "false" },
      dot(value), el("span", { className: "text" }, event.text), el("span", { className: "about" }, about));
    const item = el("li", {}, line);
    line.onclick = () => {
      const open = item.children.length === 1;
      if (open) item.append(details(event)); else item.lastChild.remove();
      line.ariaExpanded = String(open);
    };
    return item;
  }));
  shown += events.length;
  $("more").hidden = shown >= total;
}

// Every field of one event. Its name groups by it, its value filters by it.
function details(event) {
  const box = el("div", { className: "more" });
  const link = event.fields.url;
  if (link && link.startsWith("https://github.com/"))
    box.append(el("a", { href: link, target: "_blank", rel: "noreferrer" }, "Open on GitHub"));
  for (const [field, value] of [["kind", event.kind], ...Object.entries(event.fields)]) {
    if (field === "url") continue;
    const values = Array.isArray(value) ? value : [value];
    box.append(el("div", { className: "pair" },
      el("button", { type: "button", title: `Group by ${field}`, onclick: () => change({ group: field }) }, field),
      el("div", {}, ...values.map(v => {
        const text = typeof v === "object" ? JSON.stringify(v) : String(v);
        return el("button", { type: "button", title: "Show only these", onclick: () => addFilter(field, text) }, text);
      }))));
  }
  return box;
}

// --- Your own question ------------------------------------------------------
async function runQuery() {
  $("run").disabled = true;
  $("query-problem").hidden = true;
  try {
    const { columns, rows, more } = await call("/api/sql", { sql: $("query").value });
    const numeric = columns.map((_, i) => rows.length && rows.every(r => r[i] === null || typeof r[i] === "number"));
    const cell = (tag, v, i) => el(tag, { className: numeric[i] ? "n" : "" },
      v === null ? "" : typeof v === "object" ? JSON.stringify(v) : /^\d{4}-\d\d-\d\dT/.test(v) ? moment(v) : String(v));
    $("result").replaceChildren(
      el("table", {}, el("thead", {}, el("tr", {}, ...columns.map((c, i) => cell("th", c, i)))),
        el("tbody", {}, ...rows.map(r => el("tr", {}, ...r.map((v, i) => cell("td", v, i)))))),
      el("p", {}, more ? `Only the first ${rows.length} rows are shown.` : plural(rows.length, "row")));
  } catch (e) {
    $("result").replaceChildren();
    $("query-problem").textContent = e.message;
    $("query-problem").hidden = false;
  }
  $("run").disabled = false;
}

// --- Start ------------------------------------------------------------------
async function start() {
  const home = await call("/api/home");
  timezone = home.timezone;
  const tiles = links => el("div", { className: "tiles" }, ...links.map(l =>
    el("a", { href: l.url, target: "_blank", rel: "noreferrer" }, el("b", {}, l.name), el("span", {}, l.about))));
  $("links").append(tiles(home.links.open),
    el("details", {}, el("summary", {}, `Running without a page of its own (${home.links.background.length})`), tiles(home.links.background)));
  $("feeds").textContent = home.feeds.map(f =>
    `${f.name}: ${f.state === "ok" ? plural(f.events, "event") : f.state === "starting" ? "still reading" : "can't be read right now"}`).join(". ") + ".";

  readAddress();
  $("picks").onsubmit = e => e.preventDefault();
  $("group").onchange = e => change({ group: e.target.value });
  $("range").onchange = e => change({ range: Number(e.target.value), from: undefined, to: undefined });
  let typing;
  $("contains").oninput = e => { clearTimeout(typing); typing = setTimeout(() => change({ contains: e.target.value }), 300); };
  $("run").onclick = runQuery;
  $("query").onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) runQuery(); };
  $("reset").onclick = () => { $("query").value = $("query").dataset.chart; };
  $("more").onclick = async () => {
    const mine = asked;
    const answer = await call("/api/timeline", { ...question(), offset: shown });
    if (mine === asked) showEvents(answer);
  };
  window.onpopstate = () => { readAddress(); show(); };
  await show();
}
start().catch(e => { $("problem").textContent = e.message; $("problem").hidden = false; });
