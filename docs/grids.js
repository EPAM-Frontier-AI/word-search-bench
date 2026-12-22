"use strict";
const $ = (s) => document.querySelector(s);
const params = new URLSearchParams(location.search);
for (const id of ["lang", "task"]) {
  const menu = $("#" + id);
  if (Array.from(menu.options).some((o) => o.value === params.get(id)))
    menu.value = params.get(id);
}
$("#baseline").checked = params.get("baseline") === "1";
function render() {
  const task = $("#task").value;
  const lang = $("#lang").value;
  const search = task === "search";
  document.body.dataset.task = task;
  $("#scope").hidden = !search;
  const gallery = $("#gallery");
  gallery.replaceChildren();
  for (const [rows, cols, targets] of sampleSizes[task]) {
    if (search && $("#baseline").checked && rows === 48 && cols === 54)
      continue;
    const link = $("#sample").content.firstElementChild.cloneNode(true);
    const image = link.querySelector("img");
    const size = `${rows}×${cols}`;
    link.href = image.src = `samples/${lang}/${task}-${rows}x${cols}.jpg`;
    image.alt = `${$("#lang").selectedOptions[0].text} ${$("#task").selectedOptions[0].text.toLowerCase()}, ${size}`;
    link.querySelector("strong").textContent = size;
    link.querySelector("span").textContent =
      `${(rows * cols).toLocaleString("en-US")} letters` +
      (search ? ` · ${targets} targets` : "");
    gallery.append(link);
  }
}
$(".controls").onchange = () => {
  const query = new URLSearchParams({
    task: $("#task").value,
    lang: $("#lang").value,
  });
  if ($("#baseline").checked && $("#task").value === "search")
    query.set("baseline", "1");
  location.search = query;
};
render();
