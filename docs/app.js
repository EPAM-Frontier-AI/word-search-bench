"use strict";
const $ = (s) => document.querySelector(s);
const pct = (x) => (x == null ? "–" : (100 * x).toFixed(1) + "%");
const usd = (x) => (x == null ? "–" : "$" + x.toFixed(2));
const fmt = (x) => (x == null ? "–" : x.toLocaleString("en-US"));
const costLabel = (r) => usd(r.reportedCost);
const key = (r) => JSON.stringify(r.key);
const add = (a, b) => (a == null || b == null ? null : a + b);
const langs = ["en", "ru", "fr"].filter((code) => boards[code]);
let task = langs.length === 3 ? "multi" : "search",
  sort = "score",
  dir = -1;
const languageNames = { en: "English", ru: "Russian", fr: "French" };
for (const code of langs) $("#lang").add(new Option(languageNames[code], code));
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
function withEnglishRoster(board, english) {
  const ids = new Set(board.rows.map(key));
  const missing = english.rows
    .filter((r) => !ids.has(key(r)))
    .map(({ key, name, effort }) => ({
      key,
      name,
      effort,
      missing: true,
      n: 0,
      cells: board.grids.map(() => null),
    }));
  return { ...board, rows: [...board.rows, ...missing] };
}
const comparisonGroups = ["Word search", "Letter counts", "50/50"];
const formatSpread = (x) => (x == null ? "–" : `${(100 * x).toFixed(1)} pp`);
function multilingual() {
  const maps = langs.map((code) => {
    const { count, search } = boards[code];
    return [search, count].map(
      (board) => new Map(board.rows.map((r) => [key(r), r])),
    );
  });
  const grids = comparisonGroups.flatMap((group) =>
    langs.map((lang) => `${group} · ${languageNames[lang]}`),
  );
  const profiles = new Map(
    langs
      .flatMap((code) => [
        ...boards[code].search.rows,
        ...boards[code].count.rows,
      ])
      .map((r) => [key(r), r]),
  );
  const rows = Array.from(profiles, ([id, { name, effort, key, width }]) => {
    const entries = maps.map((pair) => pair.map((m) => m.get(id)));
    const samples = entries.flat().filter(Boolean);
    const means = entries.map(([s, c]) =>
      s?.score == null || c?.score == null ? null : (s.score + c.score) / 2,
    );
    const average = (values) =>
      values.reduce((a, b) => a + b, 0) / values.length;
    const score = means.every((x) => x != null) ? average(means) : null;
    const spread =
      score == null
        ? null
        : Math.sqrt(average(means.map((x) => (x - score) ** 2)));
    const sum = (field) => samples.reduce((a, r) => a + r[field], 0);
    return {
      name,
      effort,
      key,
      width,
      cells: [
        ...entries.map(([s]) => s?.score ?? null),
        ...entries.map(([, c]) => c?.score ?? null),
        ...means,
      ],
      score,
      spread,
      n: sum("n"),
      bad: sum("bad"),
      reportedCost: sum("reportedCost"),
      unknownBills: sum("unknownBills"),
      cost: samples.every((r) => r.cost != null) ? sum("cost") : null,
      tokens: samples.every((r) => r.tokens != null) ? sum("tokens") : null,
    };
  });
  return { grids, rows };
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
  const single = task === "count" || task === "search";
  line(
    task === "multi"
      ? "Three-language mean"
      : task === "both"
        ? "50/50 average"
        : "Mean score",
    pct(r.score),
  );
  if (task === "multi") line("Language spread (SD)", formatSpread(r.spread));
  if (single) line("95% interval", r.ci);
  if (task === "search") {
    line("Hallucinated guesses", pct(r.hallRate));
    line(
      "Hallucinations / reply",
      r.hall == null ? "–" : `${r.hall.toFixed(2)} (${r.hallCI})`,
    );
  }
  line("Unusable replies", `${r.bad} / ${r.n}`);
  if (single && r.bad) {
    if (r.filtered) line("Provider filtered", r.filtered);
    if (r.truncated) line("Truncated", r.truncated);
    line("Usable replies only", pct(r.answeredScore));
    el(
      box,
      "p",
      "Usable-only scores weight grid sizes equally and require at least one usable reply at every size. Skipping difficult puzzles can inflate this score.",
    );
  }
  line("Reported cost", costLabel(r));
  if (r.unknownBills) line("Trials with incomplete billing", r.unknownBills);
  if (r.score == null)
    el(
      box,
      "p",
      task === "multi"
        ? "The multilingual mean requires both tasks in all three languages."
        : rankingNote(r, grids),
    );
  line("Total tokens", fmt(r.tokens));
  if (single)
    line(
      "Median latency",
      r.seconds == null ? "–" : r.seconds.toFixed(1) + " s",
    );
  grids.forEach((g, i) => line(g, pct(r.cells[i])));
  $("dialog").showModal();
}
function billingSummary() {
  const profiles = new Map();
  let trials = 0,
    affected = 0,
    reported = 0,
    gap = 0;
  const rate = (n, total) => `${((100 * n) / total).toFixed(2)}%`;
  for (const lang of langs) {
    for (const [task, board] of Object.entries(boards[lang])) {
      for (const r of board.rows) {
        trials += r.n;
        reported += r.reportedCost;
        if (!r.unknownBills) continue;
        affected += r.unknownBills;
        gap = add(gap, r.estimatedGap);
        const id = key(r);
        const item = profiles.get(id) ?? {
          id,
          label: `${r.name} · ${r.effort}`,
          parts: [],
          gap: 0,
          n: 0,
        };
        item.parts.push(
          `${lang.toUpperCase()} ${task === "count" ? "counting" : "search"} (${r.unknownBills})`,
        );
        item.n += r.unknownBills;
        item.gap = add(item.gap, r.estimatedGap);
        profiles.set(id, item);
      }
    }
  }
  if (!affected) return;
  $("#billing").hidden = false;
  $("#billing-rate").textContent = `${rate(affected, trials)} of trials`;
  $("#billing-totals").textContent =
    `Across all languages and tasks, ${affected} of ${fmt(trials)} trials have incomplete billing. Reported: ${usd(reported)}.` +
    (gap == null
      ? " Not enough comparable trials to estimate the total gap."
      : ` Estimated missing: ${usd(gap)} (${rate(gap, reported + gap)} of estimated total spend).`);
  const totals = new Map(
    multilingual().rows.map((r) => [key(r), r.reportedCost]),
  );
  const list = $("#billing-list");
  for (const item of [...profiles.values()].sort(
    (a, b) => (b.gap ?? -1) - (a.gap ?? -1),
  )) {
    const title = el(list, "dt", item.label);
    el(title, "small", item.parts.join(" · "));
    const estimate = el(
      list,
      "dd",
      item.gap == null ? "–" : item.gap < 0.01 ? "< $0.01" : usd(item.gap),
    );
    const share =
      item.gap == null
        ? ""
        : ` · ${rate(item.gap, totals.get(item.id) + item.gap)}`;
    el(
      estimate,
      "small",
      `${item.n} ${item.n === 1 ? "trial" : "trials"}${share}`,
    );
  }
}
billingSummary();
function rankingNote(r, grids) {
  const missing = grids.filter((_, i) => r.cells[i] == null).join(", ");
  const reason = r.unresolved ? "unresolved trial" : "missing coverage";
  return `${r.name} (${r.effort}) is unranked: ${reason} at ${missing}. The mean requires all grid sizes.`;
}
function render() {
  const multi = task === "multi";
  const data = boards[multi ? "en" : $("#lang").value];
  const search = data.search;
  const both = task === "both";
  const single = !multi && !both;
  const panel = (d) => (both ? combine(d.count, d.search) : d[task]);
  const board = multi
    ? multilingual()
    : withEnglishRoster(panel(data), panel(boards.en));
  $("#language").hidden = multi || langs.length < 2;
  const rows = board.rows.filter(
    (r) => !$("#effort").value || r.effort === $("#effort").value,
  );
  document.body.dataset.task = task;
  const measured = rows.filter((r) => !r.missing);
  $("#coverage-note").hidden = !multi && measured.length === rows.length;
  $("#coverage-note").textContent = multi
    ? "The multilingual score and spread require both tasks in all three languages at the same effort. Dashes mean unavailable, not zero. Totals and costs include available trials."
    : "Dashes mark profiles without published results in this language. They are excluded from the totals.";
  const unranked = multi ? [] : measured.filter((r) => r.score == null);
  $("#ranking-note").hidden = !unranked.length;
  $("#ranking-note").textContent = unranked
    .map((r) => rankingNote(r, board.grids))
    .join(" ");
  $("#refusal-note").hidden = !measured.some(
    (r) => r.key[0] === "anthropic/claude-sonnet-5.6",
  );
  for (const b of document.querySelectorAll("nav button")) {
    b.setAttribute("aria-pressed", b.dataset.task === task);
    b.disabled =
      b.dataset.task === "multi"
        ? langs.length < 3
        : b.dataset.task === "both"
          ? !(data.search && data.count)
          : !data[b.dataset.task];
  }
  $("#stats").textContent =
    `${new Set(measured.map((r) => r.key[0])).size} models  ·  ${fmt(rows.reduce((n, r) => n + r.n, 0))} trials`;
  $("#metric").textContent = {
    search: "Found ↑ · Hallucinated ↓",
    count: "Letter categories counted exactly right",
    both: "Secondary view · Equal weight per task, complete profiles only",
    multi: "Equal weight per language · Complete profiles only",
  }[task];
  $("#legend").textContent = multi
    ? "Accuracy by language · Higher is better"
    : both
      ? "Counting / search · Higher is better"
      : "Accuracy (%) · Rows × columns";
  if (single) {
    const ramp = el($("#legend"), "span", null, "ramp");
    ramp.style.background = `linear-gradient(to right,${board.palette.join(",")})`;
  }
  const cols = [
    ["name", "Model"],
    ["effort", "Effort"],
    [
      "score",
      multi ? "Multi" : both ? "50/50" : task === "search" ? "Found" : "Mean",
    ],
  ];
  if (task === "search") cols.push(["hallRate", "Hallucinated"]);
  if (single) cols.push(["ci", task === "search" ? "Found 95% CI" : "95% CI"]);
  if (multi) cols.push(["spread", "Spread"]);
  board.grids.forEach((g, i) =>
    cols.push([i, multi ? langs[i % langs.length].toUpperCase() : g]),
  );
  cols.push(["bad", "Invalid/Total"], ["cost", "Cost"]);
  const val = (r, k) =>
    typeof k === "number" ? r.cells[k] : r[k === "cost" ? "reportedCost" : k];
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
    if (multi && grid && k % langs.length === 0) {
      const group = el(
        head,
        "th",
        comparisonGroups[k / langs.length],
        "comparison-group",
      );
      group.scope = "colgroup";
      group.colSpan = langs.length;
    }
    if (single && grid && k === 0) {
      const group = el(head, "th", null, "grid-group");
      const gallery = el(group, "a", "Grid size");
      const params = new URLSearchParams({ task, lang: $("#lang").value });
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
    if (multi && grid) th.title = board.grids[k];
    if (k === "spread")
      th.title =
        "Population standard deviation of the three 50/50 scores in percentage points. Lower is more consistent.";
    if (multi && k === "score")
      th.title = "Mean of the three language scores. Higher is better.";
    if (k === "hallRate")
      th.title =
        "Share of guesses absent from the grid, averaged across sizes. Lower is better.";
    if (k === "bad")
      th.title =
        "Unusable replies and failed trials / all trials · Sort by invalid count";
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
          : ["cost", "name", "effort", "bad", "hallRate", "spread"].includes(k)
            ? 1
            : -1;
      sort = k;
      render();
    };
  }
  for (const r of rows) {
    const tr = el($("tbody"), "tr");
    if (r.missing) tr.className = "missing";
    for (const [k] of cols) {
      const td = el(tr, "td");
      const x = val(r, k);
      if (r.missing)
        td.textContent =
          k === "name"
            ? r.name.replace(/\*$/, "")
            : k === "effort"
              ? r.effort
              : "–";
      else if (k === "name")
        el(td, "button", r.name).onclick = () => details(r, board.grids);
      else if (k === "spread") td.textContent = formatSpread(x);
      else if (k === "bad") td.textContent = `${x}/${r.n}`;
      else if (typeof k === "number" && x != null) {
        td.className = "heat";
        td.textContent = single ? Math.round(x * 100) : pct(x);
        td.title = `${r.name} · ${board.grids[k]} · ${pct(x)}`;
        const palette = multi
          ? (Math.floor(k / langs.length) === 1 ? data.count : search).palette
          : both
            ? (k === 0 ? data.count : search).palette
            : board.palette;
        const level = Math.round(10 * x);
        td.style.background = palette[level];
        if (level >= 6) td.style.color = "white";
      } else
        td.textContent =
          k === "score" || k === "hallRate"
            ? pct(x)
            : k === "cost"
              ? costLabel(r)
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
$("#lang").onchange = reset;
$("#effort").onchange = render;
render();
