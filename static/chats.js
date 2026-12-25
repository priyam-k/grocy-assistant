// The list of past chats: open, rename, delete, start a new one (which is also "home").
import { $, el, input, scrollDown, setView, state, thread, toast } from "./core.js";
import { showLists } from "./lists.js";
import { loadHome } from "./widgets.js";
import { catchUp, renderConversation, send } from "./net.js";
import { autosize, refreshComposer } from "./composer.js";
import { phone, setMenu } from "./menu.js";

export function clearThread() {
  state.pendingCard = null;
  $("chat").replaceChildren();
  thread.classList.remove("started");
}

function dayLabel(seconds) {
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((midnight(new Date()) - midnight(new Date(seconds * 1000))) / 864e5);
  return days <= 0 ? "Today" : days === 1 ? "Yesterday" : days < 7 ? "Earlier this week" : "Older";
}

const DOTS = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/></svg>';

export function renderHistory(list) {
  const nav = $("history");
  nav.replaceChildren();
  if (!list.length) nav.append(el("div", "empty", "Your chats will show up here."));
  let group = "";
  for (const chat of list) {
    const label = dayLabel(chat.updated_at);
    if (label !== group) { nav.append(el("div", "side-label", label)); group = label; }
    const row = el("div", "chat-row" + (chat.id === state.conversation ? " active" : ""));
    const open = el("button", "chat-open", chat.title), more = el("button", "chat-more");
    open.type = more.type = "button";
    open.title = new Date(chat.updated_at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
    open.addEventListener("click", () => openConversation(chat.id));
    more.innerHTML = DOTS;
    more.setAttribute("aria-label", `Rename or delete "${chat.title}"`);
    more.addEventListener("click", () => toggleChatActions(row, chat));
    row.append(open, more);
    nav.append(row);
  }
  state.history = list;
}

// The ⋯ button opens a small strip under the chat with Rename and Delete.
function toggleChatActions(row, chat) {
  const wasOpen = row.classList.contains("open");
  $("history").querySelectorAll(".chat-actions").forEach((n) => n.remove());
  $("history").querySelectorAll(".chat-row.open").forEach((n) => n.classList.remove("open"));
  if (wasOpen) return;
  row.classList.add("open");
  const strip = el("div", "chat-actions"), rename = el("button", null, "Rename"), remove = el("button", "danger", "Delete");
  rename.type = remove.type = "button";
  rename.addEventListener("click", () => { strip.remove(); row.classList.remove("open"); renameChat(row, chat); });
  remove.addEventListener("click", () => {
    // Two taps, so a chat is never lost to a stray touch.
    if (!remove.classList.contains("armed")) { remove.classList.add("armed"); remove.textContent = "Tap again to delete"; return; }
    deleteChat(chat);
  });
  strip.append(rename, remove);
  row.after(strip);
}

function renameChat(row, chat) {
  const field = el("input", "chat-rename");
  field.value = chat.title; field.maxLength = 80; field.setAttribute("aria-label", "Chat name");
  field.enterKeyHint = "done";
  row.querySelector(".chat-open").replaceWith(field);
  row.querySelector(".chat-more").hidden = true;
  field.focus(); field.select();
  let finished = false;
  const finish = async (save) => {
    if (finished) return;
    finished = true;
    const title = field.value.trim();
    if (save && title && title !== chat.title) {
      try {
        const r = await fetch(`/api/conversations/${chat.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }) });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail);
        chat.title = (await r.json()).title;
      } catch (err) { toast(err.message || "I couldn't rename that chat."); }
    }
    renderHistory(state.history);
  };
  field.addEventListener("keydown", (e) => {
    e.stopPropagation();  // Escape here cancels the rename, not the whole menu
    if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false);
  });
  field.addEventListener("blur", () => finish(true));
}

async function deleteChat(chat) {
  try {
    const r = await fetch(`/api/conversations/${chat.id}`, { method: "DELETE" });
    if (!r.ok && r.status !== 404) throw new Error((await r.json().catch(() => ({}))).detail);
  } catch (err) { toast(err.message || "I couldn't delete that chat."); return; }
  state.history = state.history.filter((c) => c.id !== chat.id);
  if (chat.id === state.conversation && !state.busy) {
    setUrl(null, true);
    state.conversation = null;
    clearThread();
    loadHome();
  }
  renderHistory(state.history);
  toast("Chat deleted.");
}

export async function refreshHistory() {
  try {
    const r = await fetch("/api/conversations");
    if (r.ok) renderHistory(await r.json());
  } catch { /* the list is a convenience; keep the old one */ }
}

// Every chat has its own address, /c/<id>; home is /. Refreshing therefore stays where you
// are, and the back button moves between the chats you looked at.
export function go(url, replace) {
  if (location.pathname !== url) history[replace ? "replaceState" : "pushState"](null, "", url);
}
export const setUrl = (id, replace) => go(id ? `/c/${id}` : "/", replace);

// Show what the address says: the shopping lists, a chat, or home.
export async function route() {
  if (location.pathname === "/lists") return showLists(true);
  const id = location.pathname.match(/^\/c\/(\w+)$/)?.[1];
  if (!id) newChat(true);
  else if (id !== state.conversation) await openConversation(id, true);
  else setView("chat");
}

// Mid-reply the conversation cannot change, but the lists page can still be left for it.
function backToChat() {
  setView("chat");
  setUrl(state.conversation);
  scrollDown(true);
}

// fromUrl: the address already names this chat, so it is not added to the history again.
async function openConversation(id, fromUrl) {
  setMenu(false);
  if (state.busy) return backToChat();
  setView("chat");
  try {
    const r = await fetch(`/api/conversations/${id}`);
    if (!r.ok) throw new Error();
    const chat = await r.json();
    renderConversation(chat);
    renderHistory(state.history);
    if (!fromUrl) setUrl(id);
    loadHome();
    if (chat.busy) catchUp();
  } catch {
    toast("I couldn't open that chat.");
    if (fromUrl) { setUrl(null, true); newChat(true); }  // deleted, or someone else's
  }
}

function newChat(fromUrl) {
  setMenu(false);
  if (state.busy) return backToChat();
  setView("chat");
  if (!fromUrl) setUrl(null);
  state.conversation = null;
  clearThread();
  thread.scrollTop = 0;
  state.atBottom = true; $("jump").hidden = true;
  renderHistory(state.history);
  loadHome();
  if (!phone.matches) input.focus();
}
$("new-chat").addEventListener("click", () => newChat());
$("new-top").addEventListener("click", () => newChat());
$("home-link").addEventListener("click", () => newChat());  // the Pantry name and icon lead home
$("home-top").addEventListener("click", () => newChat());
document.querySelector(".quick").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.action === "photo") $("file").click();
  else if (b.dataset.say) send(b.dataset.say);
  else { input.value = b.dataset.fill; input.focus(); autosize(); refreshComposer(); }
});
