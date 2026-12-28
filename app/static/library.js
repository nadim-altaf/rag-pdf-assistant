const params = new URLSearchParams(location.search);
const space = params.get("workspace") || "default";
const $ = selector => document.querySelector(selector);

export function scoped(path) {
  const url = new URL(path, location.origin);
  url.searchParams.set("workspace", space);
  return url.pathname + url.search;
}

export function jsonBody(body, method = "POST") {
  return {method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
}

export function installLibrary({request, run, openChat, reset, canLeave}) {
  let chats = [];
  let active = null;
  const list = $("#history");
  const select = $("#workspace");
  const save = $("#remember");

  function activate(id) {
    active = id;
    const url = new URL(location.href);
    if (id) url.searchParams.set("chat", id);
    else url.searchParams.delete("chat");
    window.history.replaceState(null, "", url);
    render();
  }

  function render() {
    list.replaceChildren();
    const filter = $("#find-chat").value.trim().toLowerCase();
    const visible = chats.filter(chat => chat.name.toLowerCase().includes(filter));
    $("#find-chat").hidden = !chats.length;
    $("#history-count").textContent = chats.length;
    if (!visible.length) list.textContent = chats.length ? "No matching chats" : "Saved chats will appear here.";
    for (const chat of visible) {
      const row = document.createElement("div");
      row.className = "history-item";
      const resume = document.createElement("button");
      resume.className = "resume";
      resume.setAttribute("aria-current", String(active === chat.id));
      const title = document.createElement("span");
      title.textContent = (chat.pinned ? "★ " : "") + chat.name;
      resume.title = chat.name;
      const time = document.createElement("small");
      time.textContent = chat.count + (chat.count === 1 ? " entry" : " entries") + " · " +
        new Date(chat.updated).toLocaleDateString(undefined, {month: "short", day: "numeric"});
      resume.append(title, time);
      resume.onclick = () => {
        if (canLeave()) run(() => resumeChat(chat.id));
      };
      const menu = document.createElement("button");
      menu.textContent = "•••";
      menu.setAttribute("aria-label", "Manage " + chat.name);
      menu.onclick = () => manage(chat);
      row.append(resume, menu);
      list.append(row);
    }
  }

  function manage(chat) {
    const dialog = $("#manage");
    $("#chat-name").value = chat.name;
    $("#pin").checked = chat.pinned;
    $("#cancel-edit").onclick = () => dialog.close();
    $("#update-chat").onsubmit = event => {
      event.preventDefault();
      const name = $("#chat-name").value.trim();
      if (!name) return;
      dialog.close();
      run(async () => {
        await request("/chats/" + chat.id + "?pinned=" + $("#pin").checked, jsonBody({name}, "PUT"));
        await refresh();
      });
    };
    $("#delete-chat").onclick = () => {
      if (!confirm("Permanently delete this chat? Your PDFs will stay indexed.")) return;
      dialog.close();
      run(async () => {
        await request("/chats/" + chat.id, {method: "DELETE"});
        if (active === chat.id) reset();
        await refresh();
      });
    };
    dialog.showModal();
  }

  async function resumeChat(id) {
    const turns = await (await request("/chats/" + id)).json();
    save.checked = true;
    openChat(turns);
    activate(id);
    document.body.classList.remove("open");
  }

  async function refresh() {
    chats = await (await request("/chats")).json();
    if (!chats.length) $("#find-chat").value = "";
    render();
    return chats.some(chat => chat.id === active);
  }

  select.onchange = () => {
    if (canLeave()) location.assign("/?workspace=" + encodeURIComponent(select.value));
    else select.value = space;
  };
  $("#create-space").onclick = () => {
    if (!canLeave()) return;
    $("#space-name").value = "";
    $("#new-space").showModal();
  };
  $("#cancel-space").onclick = () => $("#new-space").close();
  $("#add-space").onsubmit = event => {
    event.preventDefault();
    const name = $("#space-name").value.trim();
    if (!name) return;
    $("#new-space").close();
    run(async () => {
      const created = await (await request("/workspaces", jsonBody({name}))).json();
      location.assign("/?workspace=" + created.id);
    });
  };
  $("#find-chat").oninput = render;
  return {
    refresh,
    clear: () => activate(null),
    async init(loadDocuments) {
      const spaces = await (await request("/workspaces")).json();
      if (!spaces.some(item => item.id === space)) {
        location.replace("/");
        return;
      }
      select.replaceChildren(...spaces.map(item => new Option(item.name, item.id)));
      select.value = space;
      await loadDocuments();
      await refresh();
      const id = params.get("chat");
      if (id && chats.some(chat => chat.id === id)) await resumeChat(id);
      else activate(null);
    },
    async send(question, ids, action, revision) {
      const payload = {question, document_ids: ids, action, save: save.checked,
        chat_id: active, revision: active ? revision : 0};
      const {chat, turn} = await (await request("/turns", jsonBody(payload))).json();
      if (chat) {
        chats = [chat, ...chats.filter(item => item.id !== chat.id)]
          .sort((a, b) => Number(b.pinned) - Number(a.pinned));
        $("#find-chat").value = "";
        activate(chat.id);
      }
      return turn.result;
    }
  };
}
