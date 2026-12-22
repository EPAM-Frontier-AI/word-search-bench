"use strict";
const $ = (s) => document.querySelector(s);
const pct = (x) => (x == null ? "–" : (100 * x).toFixed(1) + "%");
const usd = (x) => (x == null ? "–" : "$" + x.toFixed(2));
const fmt = (x) => (x == null ? "–" : x.toLocaleString("en-US"));
const costLabel = (r) => r.unknownBills ? `${usd(r.reportedCost)} + ?` : usd(r.cost);
const key = (r) => JSON.stringify(r.key);
const add = (a, b) => (a == null || b == null ? null : a + b);
let task = "search",
  sort = "score",
  dir = -1;
const langs = Object.keys(boards);
for (const code of langs)
  $("#lang").add(
    new Option(
      { en: "English", ru: "Russian", fr: "French" }[code] || code,
      code,
    ),
  );
$("#language").hidden = langs.length < 2;
function el(parent, tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function combine(count, search) {
  const byId = new Map(count.rows.map((r) => [key(r), r]));
  const rows = [];
  for (const s of search.rows) {
    const c = byId.get(key(s));
    if (s.score == null || c?.score == null) continue;
    rows.push({
      ...s,
      score: (s.score + c.score) / 2,
      cells: [c.score, s.score],
      n: c.n + s.n,
      bad: c.bad + s.bad,
      cost: add(c.cost, s.cost),
      reportedCost: c.reportedCost + s.reportedCost,
      unknownBills: c.unknownBills + s.unknownBills,
      tokens: add(c.tokens, s.tokens),
      seconds: null,
    });
  }
  return { rows, grids: ["Counting", "Search"] };
}
function details(r, grids) {
  $("dialog h2").textContent = `${r.name} · ${r.effort}`;
  const box = $("#detail");
  box.replaceChildren();
  el(box, "p", `${r.width}px wide · ${r.key[3]} detail · ${r.n} trials`);
  const dl = el(box, "dl");
  function line(k, v) {
    el(dl, "dt", k);
    el(dl, "dd", v);
  }
  line(task === "both" ? "50/50 average" : "Mean score", pct(r.score));
  if (task !== "both") line("95% interval", r.ci);
  if (task === "search")
    line(
      "Hallucinations / reply",
      r.hall == null ? "–" : `${r.hall.toFixed(2)} (${r.hallCI})`,
    );
  line("Unusable replies", `${r.bad} / ${r.n}`);
  if (task !== "both" && r.bad) {
    if (r.filtered) line("Provider filtered", r.filtered);
    if (r.truncated) line("Truncated", r.truncated);
    line("Usable replies only", pct(r.answeredScore));
    el(
      box,
      "p",
      "Usable-only scores weight grid sizes equally and require at least one usable reply at every size. Skipping difficult puzzles can inflate this score.",
    );
  }
  line("Total cost", costLabel(r));
  if (r.unknownBills) line("Trials with incomplete billing", r.unknownBills);
  if (r.score == null) el(box, "p", rankingNote(r, grids));
  line("Total tokens", fmt(r.tokens));
  if (task !== "both")
    line(
      "Median latency",
      r.seconds == null ? "–" : r.seconds.toFixed(1) + " s",
    );
  grids.forEach((g, i) => line(g, pct(r.cells[i])));
  $("dialog").showModal();
}
function rankingNote(r, grids) {
  const missing = grids.filter((_, i) => r.cells[i] == null).join(", ");
  const reason = r.unresolved ? "unresolved trial" : "missing coverage";
  return `${r.name} (${r.effort}) is unranked: ${reason} at ${missing}. The mean requires all grid sizes.`;
}
function render() {
  const data = boards[$("#lang").value];
  const search =
    data.baseline && $("#baseline").checked ? data.baseline : data.search;
  if (!data[task] && task !== "both") task = data.search ? "search" : "count";
  if (task === "both" && !(data.search && data.count))
    task = data.search ? "search" : "count";
  const both = task === "both";
  const board = both
    ? combine(data.count, search)
    : task === "search"
      ? search
      : data.count;
  const rows = board.rows.filter(
    (r) => !$("#effort").value || r.effort === $("#effort").value,
  );
  document.body.dataset.task = task;
  $("#billing-note").hidden = !rows.some((r) => r.unknownBills);
  const unranked = rows.filter((r) => r.score == null);
  $("#ranking-note").hidden = !unranked.length;
  $("#ranking-note").textContent = unranked.map((r) => rankingNote(r, board.grids)).join(" ");
  $("#refusal-note").hidden = !rows.some(
    (r) => r.key[0] === "anthropic/claude-sonnet-5.6",
  );
  for (const b of document.querySelectorAll("nav button")) {
    b.setAttribute("aria-pressed", b.dataset.task === task);
    b.disabled =
      b.dataset.task === "both"
        ? !(data.search && data.count)
        : !data[b.dataset.task];
  }
  $("#scope").hidden = !data.baseline || task === "count";
  $("#stats").textContent =
    `${new Set(rows.map((r) => r.key[0])).size} models  ·  ${fmt(rows.reduce((n, r) => n + r.n, 0))} trials`;
  $("#metric").textContent = {
    search: "Hidden words found · Hallucinations per usable reply ↓",
    count: "Letter categories counted exactly right",
    both: "Secondary view · Equal weight per task, complete profiles only",
  }[task];
  $("#legend").textContent = both
    ? "Counting / search · Higher is better"
    : "Accuracy (%) · Rows × columns";
  if (!both) {
    const ramp = el($("#legend"), "span", null, "ramp");
    ramp.style.background = `linear-gradient(to right,${board.palette.join(",")})`;
  }
  const cols = [
    ["name", "Model"],
    ["effort", "Effort"],
    ["score", both ? "50/50" : "Mean"],
  ];
  if (!both) cols.push(["ci", "95% CI"]);
  if (task === "search") cols.push(["hall", "Hall./reply"]);
  board.grids.forEach((g, i) => cols.push([i, g]));
  cols.push(["bad", "Invalid/Total"], ["cost", "Cost"]);
  const val = (r, k) => (typeof k === "number" ? r.cells[k] : r[k]);
  rows.sort((a, b) => {
    const x = val(a, sort),
      y = val(b, sort);
    if (x == null || y == null) return Number(x == null) - Number(y == null);
    return dir * (typeof x === "string" ? x.localeCompare(y) : x - y);
  });
  $("thead").replaceChildren();
  $("tbody").replaceChildren();
  const head = el($("thead"), "tr");
  const sizes = both ? null : el($("thead"), "tr", null, "sizes");
  for (const [k, title] of cols) {
    const grid = !both && typeof k === "number";
    if (grid && k === 0) {
      const group = el(head, "th", null, "grid-group");
      const gallery = el(group, "a", "Grid size");
      const params = new URLSearchParams({ task, lang: $("#lang").value });
      if (board === data.baseline) params.set("baseline", "1");
      gallery.href = `grids.html?${params}`;
      gallery.title = "View sample images for every grid size";
      gallery.target = "_blank";
      gallery.rel = "noopener";
      group.scope = "colgroup";
      group.colSpan = board.grids.length;
    }
    const th = el(grid ? sizes : head, "th");
    if (!both && !grid) th.rowSpan = 2;
    th.scope = "col";
    if (k === "bad")
      th.title = "Unusable replies and failed trials / all trials · Sort by invalid count";
    if (k === "ci") {
      th.textContent = title;
      continue;
    }
    if (sort === k)
      th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending");
    el(
      th,
      "button",
      title + (sort === k ? (dir > 0 ? " ↑" : " ↓") : ""),
    ).onclick = () => {
      dir =
        sort === k
          ? -dir
          : ["cost", "name", "effort", "bad", "hall"].includes(k)
            ? 1
            : -1;
      sort = k;
      render();
    };
  }
  for (const r of rows) {
    const tr = el($("tbody"), "tr");
    for (const [k] of cols) {
      const td = el(tr, "td");
      const x = val(r, k);
      if (k === "name")
        el(td, "button", r.name).onclick = () => details(r, board.grids);
      else if (k === "bad") td.textContent = `${x}/${r.n}`;
      else if (typeof k === "number" && x != null) {
        td.className = "heat";
        td.textContent = both ? pct(x) : Math.round(x * 100);
        td.title = `${r.name} · ${board.grids[k]} · ${pct(x)}`;
        const palette = both
          ? (k === 0 ? data.count : search).palette
          : board.palette;
        const level = Math.round(10 * x);
        td.style.background = palette[level];
        if (level >= 6) td.style.color = "white";
      } else
        td.textContent =
          k === "score"
            ? pct(x)
            : k === "cost"
              ? costLabel(r)
              : k === "hall"
                ? (x?.toFixed(2) ?? "–")
                : (x ?? "–");
    }
  }
}
function reset() {
  sort = "score";
  dir = -1;
  render();
}
for (const b of document.querySelectorAll("nav button"))
  b.onclick = () => {
    task = b.dataset.task;
    reset();
  };
$("#lang").onchange = $("#baseline").onchange = reset;
$("#effort").onchange = render;
render();
