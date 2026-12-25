// Draws what is in a conversation: messages, errors, confirmation cards and questions.
import { chat, el, input, markdown, scrollDown, state, thread } from "./core.js";
import { showWidget } from "./widgets.js";
import { confirmCard, send, undoCard } from "./net.js";

// The first thing in a conversation moves the overview out of the centre, to sit above it.
export function hideWelcome() { thread.classList.add("started"); }

export function showUser(item) {
  hideWelcome();
  const nodes = [];
  if (item.images && item.images.length) {
    const row = el("div", "photos");
    for (const src of item.images) {
      const img = el("img");
      img.src = src.startsWith("blob:") ? src : `/api/uploads/${src}`;
      img.alt = "Photo";
      row.append(img);
    }
    chat.append(row);
    nodes.push(row);
  }
  if (item.text) {
    const bubble = el("div", "msg user");
    if (item.voice) {
      const tag = el("span", "voice-tag");
      tag.innerHTML = '<svg viewBox="0 0 24 24" aria-label="Spoken"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>';
      bubble.append(tag);
    }
    bubble.append(document.createTextNode(item.text));
    chat.append(bubble);
    nodes.push(bubble);
  }
  scrollDown(true);
  return nodes;
}

export function showAssistant(text, sources) {
  hideWelcome();
  const bubble = el("div", "msg assistant");
  bubble.innerHTML = markdown(text);
  addSources(bubble, sources);
  chat.append(bubble);
  return bubble;
}

// The web pages an answer rests on, as small links under it.
export function addSources(bubble, sources) {
  if (!sources?.length) return;
  const row = el("div", "sources");
  for (const { url, title } of sources) {
    let site;
    try { site = new URL(url); } catch { continue; }
    if (!/^https?:$/.test(site.protocol)) continue;
    const a = el("a", null, site.hostname.replace(/^www\./, ""));
    a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.title = title || url;
    row.append(a);
  }
  bubble.append(row);
}

// action: optional {label, run} button under the message.
export function showError(message, action) {
  const box = el("div", "msg error", message);
  if (action) {
    const b = el("button", "btn link", action.label);
    b.type = "button";
    b.addEventListener("click", () => { box.remove(); action.run(); });
    box.append(b);
  }
  chat.append(box);
  scrollDown(true);
}

// Reloading signs back in if the session ran out, and picks up where the chat was.
export const RELOAD = { label: "Reload page", run: () => { sessionStorage.setItem("draft", input.value); location.reload(); } };

const BADGE = { add: "+", new: "+", remove: "−", open: "○", edit: "✎", list: "✓", undo: "↺" };

export function showCard(item) {
  hideWelcome();
  let card = document.querySelector(`.card[data-id="${item.id}"]`);
  if (!card) { card = el("div"); card.dataset.id = item.id; chat.append(card); }
  card.className = `card ${item.state}${item.auto ? " auto" : ""}${item.undone ? " undone" : ""}`;
  card.replaceChildren();
  const pending = item.state === "pending";
  const many = item.actions.length > 1;

  const head = el("div", "card-head");
  head.append(el("span", null, pending ? "Is this right?" : item.undone ? "Undone" : "Saved"));
  if (many) head.append(el("small", null, `${item.actions.length} changes`));
  card.append(head);

  const rows = el("ul", "rows");
  for (const act of item.actions) {
    const failed = act.ok === false;
    const row = el(pending && many ? "label" : "li", `row${act.skipped ? " skipped" : ""}${failed ? " failed" : ""}`);
    if (pending && many) {
      const box = el("input");
      box.type = "checkbox"; box.checked = true; box.value = act.id;
      box.addEventListener("change", () => updateCount(card));
      row.append(box);
    }
    row.append(el("span", `badge ${failed ? "failed" : act.kind}`, failed ? "!" : BADGE[act.kind] || "•"));
    const text = el("div", "row-text");
    const title = el("div", "row-title", act.title);
    if (act.kind === "new") title.append(el("span", "new", "new"));
    text.append(title);
    const detail = failed ? `Could not save: ${act.error}` : act.skipped ? "Left out" : act.detail;
    if (detail) text.append(el("div", "row-detail", detail));
    row.append(text);
    rows.append(row);
  }
  card.append(rows);

  if (pending) {
    const foot = el("div", "card-foot");
    const cancel = el("button", "btn ghost", "Cancel");
    const ok = el("button", "btn primary", "Yes, save");
    cancel.type = ok.type = "button";
    cancel.addEventListener("click", () => confirmCard(card, []));
    ok.addEventListener("click", () => confirmCard(card, checkedIds(card, item)));
    foot.append(cancel, ok);
    card.append(foot);
    card.allIds = item.actions.map((a) => a.id);
    state.pendingCard = card;
  } else {
    if (state.pendingCard === card) state.pendingCard = null;
    if (item.state === "cancelled") card.append(el("div", "card-note", "Cancelled. Nothing was changed."));
    const undoable = item.state === "done" && !item.undone && item.actions.some((a) => a.ok && a.transaction_id);
    if (undoable) {
      const foot = el("div", "card-foot slim");
      const undo = el("button", "btn link", "Undo");
      undo.type = "button";
      undo.addEventListener("click", () => undoCard(item.id, undo));
      foot.append(undo);
      card.append(foot);
    }
  }
  scrollDown(pending);
}

function checkedIds(card, item) {
  const boxes = card.querySelectorAll("input[type=checkbox]");
  return boxes.length ? [...boxes].filter((b) => b.checked).map((b) => b.value) : item.actions.map((a) => a.id);
}

function updateCount(card) {
  const n = card.querySelectorAll("input:checked").length;
  const ok = card.querySelector(".btn.primary");
  ok.disabled = n === 0;
  ok.textContent = n === card.allIds.length ? "Yes, save" : `Save ${n} of ${card.allIds.length}`;
}

function showAsk(item) {
  hideWelcome();
  let box = document.querySelector(`.ask[data-id="${item.id}"]`);
  if (!box) {
    if (item.question) showAssistant(item.question);
    box = el("div", "ask"); box.dataset.id = item.id; chat.append(box);
  }
  box.replaceChildren();
  if (item.answered) { box.remove(); return; }
  for (const option of item.options) {
    const b = el("button", null, option);
    b.type = "button";
    b.addEventListener("click", () => send(option));
    box.append(b);
  }
  scrollDown(true);
}

export function showItem(item) {
  if (item.t === "widget") return showWidget(item);
  if (item.t === "user") showUser(item);
  else if (item.t === "assistant") showAssistant(item.text, item.sources);
  else if (item.t === "card") showCard(item);
  else if (item.t === "ask") showAsk(item);
}
