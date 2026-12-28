import {installLibrary, scoped} from "./library.js";
import {openPage} from "./reader.js";

const $ = selector => document.querySelector(selector);
const selected = new Set();
const notes = [];
const question = $("#question");
let docs = [];
let busy = false;
let searching = false;
let config;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function notify(message = "", error = false) {
  $("#notice").textContent = message;
  $("#notice").classList.toggle("error", error);
}

async function request(url, options) {
  const response = await fetch(scoped(url), options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = Array.isArray(body.detail) ? body.detail[0].msg : body.detail;
    throw new Error(detail || "The request failed. Please try again.");
  }
  return response;
}

function sync() {
  const count = selected.size;
  const chatting = $("#chat").childElementCount > 0;
  $("#total").textContent = docs.length;
  $("#filter").hidden = docs.length < 4;
  $("#ask-mode").setAttribute("aria-pressed", String(!searching));
  $("#search-mode").setAttribute("aria-pressed", String(searching));
  $("#send").setAttribute("aria-label", searching ? "Search PDFs" : "Send question");
  question.placeholder = searching ? 'Search by keyword or "exact phrase"' : "Ask a question about your PDFs…";
  $("#empty").hidden = !!docs.length;
  $("#all-row").hidden = !docs.length;
  $("#all").checked = count > 0 && count === docs.length;
  $("#all").indeterminate = count > 0 && count < docs.length;
  $("#welcome").hidden = chatting;
  $("#drop").hidden = $("#sample").hidden = !!docs.length;
  $("h1").textContent = docs.length ? "What would you like to know?" : "Ask your PDFs";
  $("#intro").textContent = docs.length
    ? (count ? "Ask a question below, or select different sources in the sidebar." : "Select a source in the sidebar to get started.")
    : "Find answers in your documents, with citations to the page.";
  $("#prompts").hidden = !docs.some(doc => selected.has(doc.id) && doc.name === "Study notes.pdf");
  $("#scope").textContent = count
    ? count + " source" + (count === 1 ? "" : "s") + " selected · Check answers against the cited pages"
    : (docs.length ? "Select a source to ask a question" : "Add a source to start asking questions");
  if (searching) {
    $("h1").textContent = "Search your PDFs";
    $("#intro").textContent = "Find passages in your files. Put an exact phrase in double quotes.";
    if (count) $("#scope").textContent = count + (count === 1 ? " source" : " sources") + " selected · Local search only";
  }
  question.disabled = busy || !count;
  $("#send").disabled = busy || !count || !question.value.trim();
  $("#save-chat").hidden = !chatting;
  $("#save-chat").disabled = busy;
  $("#reset").disabled = busy || !chatting;
  $("#remember").disabled = busy || chatting;
  document.querySelectorAll("[data-pick], #sample, #prompts button, .row button, aside input:not(#remember), #history button, #workspace, #create-space, .modes button, .edit-prompt")
    .forEach(control => { control.disabled = busy; });
}

async function run(task) {
  if (busy) return;
  busy = true;
  sync();
  notify();
  try {
    await task();
  } catch (error) {
    notify(error.message, true);
  } finally {
    busy = false;
    sync();
  }
}

function renderList() {
  const list = $("#documents");
  list.replaceChildren();
  if (docs.length < 4) $("#filter").value = "";
  const query = $("#filter").value.trim().toLowerCase();
  for (const doc of docs) {
    if (!doc.name.toLowerCase().includes(query)) continue;
    const row = element("div", "", "row");
    const input = element("input");
    input.type = "checkbox";
    input.checked = selected.has(doc.id);
    input.onchange = () => {
      if (input.checked) selected.add(doc.id);
      else selected.delete(doc.id);
      sync();
    };
    const name = element("span", doc.name);
    name.append(element("small", doc.pages + (doc.pages === 1 ? " page" : " pages")));
    const label = element("label");
    label.append(input, name);
    const remove = element("button");
    remove.setAttribute("aria-label", "Remove " + doc.name);
    remove.innerHTML = '<svg><use href="#trash"/></svg>';
    remove.onclick = () => {
      if (!canLeave()) return;
      if (!confirm("Remove " + doc.name + " and delete saved chats that included it in their selected sources?")) return;
      run(async () => {
        await request("/documents/" + doc.id, {method: "DELETE"});
        selected.delete(doc.id);
        docs = docs.filter(item => item.id !== doc.id);
        renderList();
        if (!await library.refresh()) resetChat();
        notify("Document removed.");
      });
    };
    const read = element("button");
    read.title = "Read " + doc.name;
    read.setAttribute("aria-label", read.title);
    read.innerHTML = '<svg><use href="#file"/></svg>';
    read.onclick = () => openPage(doc);
    row.append(label, read, remove);
    list.append(row);
  }
  if (query && !list.childElementCount) list.append(element("p", "No matching filenames."));
}

$("#filter").oninput = renderList;

function setMode(search) {
  searching = search;
  notify();
  sync();
  if (!question.disabled) question.focus();
}

$("#ask-mode").onclick = () => setMode(false);
$("#search-mode").onclick = () => setMode(true);

async function upload(files) {
  const errors = [];
  $("#filter").value = "";
  let duplicates = 0;
  document.body.classList.remove("open");
  for (const file of files) {
    notify("Indexing " + file.name + "… The first upload can take a moment.");
    try {
      if (config && file.size > config.max_upload_mb * 1024 * 1024) {
        throw new Error("Exceeds the " + config.max_upload_mb + " MB upload limit.");
      }
      const body = new FormData();
      body.append("file", file);
      const response = await request("/upload", {method: "POST", body});
      const doc = await response.json();
      if (response.status === 200) duplicates++;
      if (!docs.some(item => item.id === doc.id)) docs.push(doc);
      selected.add(doc.id);
    } catch (error) {
      errors.push(file.name + " — " + error.message);
    }
  }
  renderList();
  if (errors.length) notify(errors.join(" · "), true);
  else notify(duplicates ? "Existing PDFs were selected without reindexing." : "Ready to ask questions.");
}

function viewSource(source) {
  const doc = docs.find(item => item.id === source.document_id);
  if (doc) openPage(doc, source);
  else notify("This source is no longer available. Reload your library.", true);
}

function citedText(node, line, data, highlights) {
  const local = data.mode === "extractive" || data.mode === "search";
  // A PDF may contain its own bracketed references. Only the final one is ours.
  const parts = line.split(local ? /(\[\d+\])$/ : /(\[\d+\])/g);
  for (const token of parts) {
    const match = token.match(/^\[(\d+)\]$/);
    const source = match && data.sources[Number(match[1]) - 1];
    if (!source) {
      node.append(token);
      continue;
    }
    const quote = local && parts[0].trim();
    if (quote && source.text.includes(quote)) {
      if (!highlights.has(source)) highlights.set(source, []);
      highlights.get(source).push(quote);
    }
    const ref = element("button", token, "ref");
    ref.title = source.name + " · Page " + source.page;
    ref.setAttribute("aria-label", "Read source " + match[1] + ", " + ref.title);
    ref.onclick = () => viewSource(quote && source.text.includes(quote) ? {...source, text: quote} : source);
    node.append(ref);
  }
}

function answerBody(article, data) {
  const highlights = new Map();
  const body = element("div", "", "answer-body");
  let list;
  for (const line of data.answer.split(/\r?\n/).map(text => text.trim()).filter(Boolean)) {
    const marker = line.match(/^(?:[-*•]|(\d{1,3})[.)])\s+/);
    if (!marker) {
      list = null;
      const paragraph = element("p");
      citedText(paragraph, line, data, highlights);
      body.append(paragraph);
      continue;
    }
    const tag = marker[1] ? "ol" : "ul";
    if (list?.localName !== tag) {
      list = element(tag);
      if (marker[1]) list.start = Number(marker[1]);
      body.append(list);
    }
    const point = element("li");
    if (marker[1]) point.value = Number(marker[1]);
    citedText(point, line.slice(marker[0].length), data, highlights);
    list.append(point);
  }
  if (body.childElementCount) article.append(body);
  return highlights;
}

function passageText(text, quotes = []) {
  const paragraph = element("p");
  let offset = 0;
  for (const quote of quotes.sort((a, b) => text.indexOf(a) - text.indexOf(b))) {
    const start = text.indexOf(quote, offset);
    if (start < 0) continue;
    paragraph.append(text.slice(offset, start), element("mark", quote));
    offset = start + quote.length;
  }
  paragraph.append(text.slice(offset));
  return paragraph;
}

function clearChat() {
  notes.length = 0;
  $("#chat").replaceChildren();
}

function sourceLabel(source, index) {
  return "[" + (index + 1) + "] " + source.name + " · Page " + source.page;
}

$("#save-chat").onclick = () => {
  if (!notes.length || busy) return;
  const text = ["Folio · Study notes", ...notes].join("\n\n\n") + "\n";
  const url = URL.createObjectURL(new Blob([text], {type: "text/plain;charset=utf-8"}));
  const link = element("a");
  link.href = url;
  const today = new Date();
  const date = [today.getFullYear(), today.getMonth() + 1, today.getDate()]
    .map(value => String(value).padStart(2, "0")).join("-");
  link.download = "folio-notes-" + date + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
};

function copyButton(data) {
  const button = element("button", "Copy with sources", "copy");
  button.onclick = async () => {
    const references = data.sources.map(sourceLabel);
    try {
      await navigator.clipboard.writeText(data.answer + "\n\n" + references.join("\n"));
      button.textContent = "Copied";
      setTimeout(() => { button.textContent = "Copy with sources"; }, 1800);
    } catch {
      notify("Clipboard unavailable. Select the answer and copy it manually.", true);
    }
  };
  return button;
}

function promptBlock(prompt, isSearch) {
  const block = element("div", "", "prompt-block");
  const edit = element("button", isSearch ? "Edit search" : "Edit question", "edit-prompt");
  edit.onclick = () => {
    if (busy) return;
    if (!selected.size) {
      notify("Select a PDF before editing.");
      return;
    }
    if (question.value.trim() && question.value !== prompt &&
        !confirm("Replace your current draft with this earlier text?")) return;
    question.value = prompt;
    setMode(isSearch);
    resizeQuestion();
    question.setSelectionRange(prompt.length, prompt.length);
  };
  block.append(element("p", prompt, "ask"), edit);
  return block;
}

function renderAnswer(prompt, data, restoring = false) {
  const article = element("article");
  const title = {extractive: "From your PDFs", no_match: "No match", search: "Search results"}[data.mode] || "Answer";
  const heading = element("div", "", "answer-heading");
  heading.append(element("strong", title));
  if (data.sources.length && data.answer) heading.append(copyButton(data));
  article.append(promptBlock(prompt, data.mode === "search"), heading);
  const highlights = answerBody(article, data);
  if (data.sources.length) {
    const count = data.sources.length;
    article.append(element("h3", count === 1 ? "Source passage" : "Source passages (" + count + ")", "sources-title"));
  }
  data.sources.forEach((source, index) => {
    const panel = element("details");
    panel.open = data.mode === "search" && !data.answer;
    const label = sourceLabel(source, index);
    const read = element("button", "Read full page →", "read");
    read.onclick = () => viewSource(source);
    panel.append(element("summary", label), passageText(source.text, highlights.get(source)), read);
    article.append(panel);
  });
  const excerpts = data.sources.map((source, index) => sourceLabel(source, index) + "\n" + source.text);
  notes.push([prompt, title, data.answer, ...excerpts].filter(Boolean).join("\n\n"));
  $("#chat").append(article);
  if (restoring) return;
  sync();
  article.scrollIntoView({block: "start"});
}

$("#composer").onsubmit = async event => {
  event.preventDefault();
  const prompt = question.value.trim();
  if (!prompt || busy || !selected.size) return;
  if (selected.size > 100 && selected.size < docs.length) {
    notify("Choose up to 100 PDFs, or select all sources.", true);
    return;
  }
  await run(async () => {
    notify("Searching selected sources…");
    const result = await library.send(prompt, selected.size > 100 ? null : [...selected],
      searching ? "search" : "ask", notes.length);
    renderAnswer(prompt, result);
    question.value = "";
    question.style.height = "";
    notify();
  });
  question.focus();
};

function resizeQuestion() {
  question.style.height = "auto";
  question.style.height = question.scrollHeight + "px";
}

question.oninput = () => {
  resizeQuestion();
  sync();
};
question.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("#composer").requestSubmit();
  }
};

$("#all").onchange = () => {
  if ($("#all").checked) docs.forEach(doc => selected.add(doc.id));
  else selected.clear();
  renderList();
  sync();
};
function resetChat() {
  library.clear();
  clearChat();
  question.value = "";
  question.style.height = "";
  notify();
  sync();
  question.focus();
}

function canLeave() {
  if (question.value.trim() && !confirm("Discard the unsent draft?")) return false;
  return !notes.length || $("#remember").checked || confirm("Leave this unsaved chat?");
}

$("#reset").onclick = () => {
  if (canLeave()) resetChat();
};

function openChat(turns) {
  clearChat();
  question.value = "";
  question.style.height = "";
  selected.clear();
  const last = turns.at(-1);
  for (const id of last.document_ids) if (docs.some(doc => doc.id === id)) selected.add(id);
  searching = last.result.mode === "search";
  $("#filter").value = "";
  renderList();
  for (const turn of turns) renderAnswer(turn.question, turn.result, true);
  sync();
  $("#scroll").scrollTop = $("#scroll").scrollHeight;
}

const library = installLibrary({request, run, openChat, reset: resetChat, canLeave});
$("#toggle").onclick = () => {
  document.body.classList.toggle(matchMedia("(max-width: 800px)").matches ? "open" : "collapsed");
};
$("#close").onclick = $("#shade").onclick = () => document.body.classList.remove("open");
document.onkeydown = event => {
  if (event.key === "Escape" && !document.querySelector("dialog[open]")) document.body.classList.remove("open");
};

document.querySelectorAll("[data-pick]").forEach(button => {
  button.onclick = () => $("#files").click();
});
$("#files").onchange = event => {
  const files = [...event.target.files];
  event.target.value = "";
  if (files.length) run(() => upload(files));
};
document.ondragover = event => {
  event.preventDefault();
  if (!busy) document.body.classList.add("drag");
};
document.ondragleave = event => {
  if (!event.relatedTarget) document.body.classList.remove("drag");
};
document.ondrop = event => {
  event.preventDefault();
  document.body.classList.remove("drag");
  const files = [...event.dataTransfer.files];
  if (files.length) run(() => upload(files));
};
$("#sample").onclick = () => run(async () => {
  const pdf = await (await request("/sample.pdf")).blob();
  await upload([new File([pdf], "Study notes.pdf", {type: pdf.type})]);
});

for (const prompt of ["What are embeddings?", "Why use page citations?", "What is grounding?"]) {
  const button = element("button", prompt);
  button.onclick = () => {
    question.value = prompt;
    $("#composer").requestSubmit();
  };
  $("#prompts").append(button);
}

run(async () => {
  config = await (await request("/config")).json();
  const local = config.provider === "extractive";
  const provider = {extractive: "Local extracts", ollama: "Ollama", openai: "OpenAI compatible"};
  $("#mode").textContent = provider[config.provider] + " · " + config.embedding + " search";
  $("#privacy").textContent = local ? "Your documents stay on this device." : "Questions and passages go to the configured model.";
  $("#limits").textContent = "Up to " + config.max_upload_mb + " MB and " + config.max_pages + " pages per PDF";
  await library.init(async () => {
    docs = await (await request("/documents")).json();
    docs.forEach(doc => selected.add(doc.id));
    renderList();
  });
});
