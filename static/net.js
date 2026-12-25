// Talking to the server: sending a turn, reading its events, recovering after a dropped connection.
import { buzz, input, markdown, scrollDown, setActivity, sleep, state, toast } from "./core.js";
import { RELOAD, addSources, showAssistant, showCard, showError, showItem, showUser } from "./render.js";
import { refreshWidgets } from "./widgets.js";
import { renderPreviews } from "./photos.js";
import { afterTurn } from "./voice.js";
import { autosize, refreshComposer } from "./composer.js";
import { clearThread, refreshHistory, setUrl } from "./chats.js";

async function readEvents(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      for (const line of chunk.split("\n")) if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)));
    }
  }
}

function onEvent(e) {
  if (e.type === "start") {
    state.conversation = e.conversation_id;
    setUrl(e.conversation_id);  // a chat started from home gets its own address
  } else if (e.type === "text") {
    setActivity(null);
    if (!state.liveBubble) { state.liveBubble = showAssistant(""); state.liveBubble.raw = ""; }
    state.liveBubble.raw += e.text;
    state.turnText += e.text;
    state.liveBubble.innerHTML = markdown(state.liveBubble.raw);
    scrollDown();
  } else if (e.type === "sources") {
    if (state.liveBubble) addSources(state.liveBubble, e.sources);
  } else if (e.type === "text_end") {
    if (state.liveBubble && !state.liveBubble.raw.trim()) state.liveBubble.remove();
    state.liveBubble = null;
    state.turnText += "\n";
    setActivity("Thinking");
  } else if (e.type === "tool") {
    setActivity(e.label);
  } else if (e.type === "item") {
    if (e.item.t === "ask" && e.item.question) state.turnText += e.item.question;
    showItem(e.item);
  } else if (e.type === "error") {
    showError(e.message);
  } else if (e.type === "end") {
    state.ended = true;
  }
}

export function renderConversation(chat) {
  clearThread();
  state.conversation = chat.id;
  chat.items.forEach(showItem);
  scrollDown(true);
}

// The server finishes a turn even if the phone drops off (locked screen, tunnel, lift).
// This waits for it and then shows the conversation as the server has it.
async function recover() {
  if (!state.conversation) { showError("I lost the connection. Please try again.", navigator.onLine ? RELOAD : null); return; }
  setActivity("Catching up");
  try {
    for (let i = 0; i < 200; i++) {
      const r = await fetch(`/api/conversations/${state.conversation}`);
      if (!r.ok) throw new Error();
      const chat = await r.json();
      if (!chat.busy) { renderConversation(chat); return; }
      setActivity("Still working");
      await sleep(1500);
    }
  } catch {
    showError("I lost the connection. Your last message may still have gone through.",
      navigator.onLine ? RELOAD : { label: "Check again", run: catchUp });
  }
}

export async function catchUp() {
  if (state.busy) return;
  state.busy = true;
  refreshComposer();
  await recover();
  state.busy = false;
  setActivity(null);
  refreshComposer();
}

// onFail: called when the request never reached the server, to put things back.
export async function run(request, onFail) {
  state.busy = true;
  state.turnText = "";
  state.ended = false;
  setActivity("Thinking");
  refreshComposer();
  document.querySelectorAll(".ask").forEach((n) => n.remove());
  let reached = false;
  try {
    const response = await request();
    reached = true;
    if (response.ok) {
      await readEvents(response);
      if (!state.ended) await recover();
    } else {
      const body = await response.json().catch(() => ({}));
      if (response.status === 409 || !onFail) await recover(); else onFail();
      if (response.status !== 409) showError(body.detail || "Something went wrong. Please try again.");
    }
  } catch (err) {
    if (!reached && onFail) {
      onFail();
      showError("That didn't send, so I put it back in the box. Please try again.", navigator.onLine ? RELOAD : null);
    } else {
      await recover();
    }
  } finally {
    state.busy = false;
    state.liveBubble = null;
    setActivity(null);
    refreshComposer();
    refreshHistory();
    refreshWidgets();
    afterTurn();
  }
}

export function send(text, opts = {}) {
  text = (text || "").trim();
  const images = state.images;
  if (state.busy || (!text && !images.length)) return;
  state.images = [];
  renderPreviews();
  input.value = "";
  autosize();
  if (state.pendingCard) { state.pendingCard.className = "card cancelled"; state.pendingCard.querySelector(".card-foot")?.remove(); state.pendingCard = null; }
  state.voiceTurn = !!opts.voice;
  const nodes = showUser({ text, images: images.map((i) => i.url), voice: opts.voice });
  const form = new FormData();
  form.append("text", text);
  form.append("voice", opts.voice ? "true" : "false");
  form.append("conversation_id", state.conversation || "");
  images.forEach((img, i) => form.append("images", img.blob, `photo${i}.jpg`));
  run(() => fetch("/api/chat", { method: "POST", body: form }), () => {
    nodes.forEach((n) => n.remove());
    input.value = text;
    state.images = images;
    renderPreviews();
    autosize();
  });
}

export function confirmCard(card, approved) {
  if (state.busy) return;
  buzz();
  card.querySelectorAll("button, input").forEach((n) => (n.disabled = true));
  state.pendingCard = null;
  run(() => fetch("/api/confirm", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: state.conversation, approved }),
  }));
}

export async function undoCard(cardId, button) {
  button.disabled = true;
  button.textContent = "Undoing…";
  try {
    const r = await fetch("/api/undo", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: state.conversation, card_id: cardId }),
    });
    const body = await r.json();
    if (!r.ok) throw new Error(body.detail);
    showCard(body.card);
    toast(body.failed.length ? "Some changes could not be undone." : "Undone.");
  } catch (err) {
    button.disabled = false;
    button.textContent = "Undo";
    toast(err.message || "Could not undo that.");
  }
}
