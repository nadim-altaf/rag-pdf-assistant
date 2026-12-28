import {scoped} from "./library.js";

const byId = id => document.getElementById(id);
const dialog = byId("reader");
const content = byId("page-content");
const number = byId("page-number");
const back = byId("return-to-citation");
const previous = byId("previous");
const next = byId("next");
let current;
let controller;
let page;

export function openPage(doc, citation = null) {
  current = {doc, citation};
  byId("reader-title").textContent = doc.name;
  byId("pages").textContent = doc.pages;
  number.max = doc.pages;
  dialog.showModal();
  showPage(citation?.page ?? 1);
}

async function showPage(target) {
  const {doc, citation} = current;
  if (!Number.isInteger(target) || target < 1 || target > doc.pages) {
    number.value = page;
    return;
  }
  controller?.abort();
  controller = new AbortController();
  const {signal} = controller;
  page = target;
  number.value = page;
  previous.disabled = page === 1;
  next.disabled = page === doc.pages;
  back.hidden = !citation || page === citation.page;
  content.textContent = "Loading page…";
  content.scrollTop = 0;
  try {
    const response = await fetch(scoped("/documents/" + doc.id + "/pages/" + page), {signal});
    if (!response.ok) throw new Error("Page unavailable. The document may have been removed.");
    const {text} = await response.json();
    if (signal.aborted) return;
    const offset = citation?.page === page ? text.indexOf(citation.text) : -1;
    if (offset < 0) {
      content.textContent = text || "No text was extracted from this page.";
      return;
    }
    const mark = document.createElement("mark");
    mark.textContent = citation.text;
    content.replaceChildren(text.slice(0, offset), mark, text.slice(offset + citation.text.length));
    content.scrollTop = mark.offsetTop - 30;
  } catch (error) {
    if (!signal.aborted) content.textContent = error.message;
  }
}

byId("dismiss").onclick = () => dialog.close();
dialog.onclose = () => {
  controller?.abort();
  current = null;
  content.replaceChildren();
};
number.onchange = () => showPage(number.valueAsNumber);
number.onkeydown = event => {
  if (event.key === "Enter") number.blur();
};
previous.onclick = () => showPage(page - 1);
next.onclick = () => showPage(page + 1);
back.onclick = () => showPage(current.citation.page);
