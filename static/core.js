// Shared by every part of the page: element lookup, the page state, small helpers, safe markdown.

export const $ = (id) => document.getElementById(id);
export const thread = $("thread"), input = $("input"), activity = $("activity");

export const state = {
  conversation: null,   // id of the current conversation
  busy: false,
  images: [],           // {blob, url} waiting to be sent
  stt: "browser",
  pendingCard: null,    // the confirm card waiting for a tap, if any
  liveBubble: null,     // assistant bubble being streamed
  turnText: "",         // assistant text of the current turn, for reading aloud
  voiceTurn: false,     // the current turn was started by voice
  speak: localStorage.getItem("speak") === "1",
  atBottom: true,       // the thread is scrolled to its end, so new text should keep it there
  history: [],
};
export const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
export const buzz = (ms = 8) => { try { navigator.vibrate?.(ms); } catch { /* not supported */ } };


export const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};

export function toast(message, ms = 3200) {
  const t = $("toast");
  t.textContent = message;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), ms);
}

// Follow new content only while the person is at the end; if they scrolled up to read, stay put.
export function scrollDown(force) {
  if (force || state.atBottom) { thread.scrollTop = thread.scrollHeight; state.atBottom = true; }
  $("jump").hidden = state.atBottom;
}
thread.addEventListener("scroll", () => {
  state.atBottom = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 60;
  $("jump").hidden = state.atBottom;
}, { passive: true });
$("jump").addEventListener("click", () => { thread.scrollTo({ top: thread.scrollHeight, behavior: "smooth" }); });

export function setActivity(label) {
  activity.hidden = !label;
  if (label) $("activity-label").textContent = label;
}

// Small, safe markdown: paragraphs, bullet/numbered lists, bold, italics, code.
export function markdown(src) {
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const inline = (s) => esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>");
  let html = "", list = null, para = [];
  const flush = () => {
    if (para.length) html += `<p>${para.join("<br>")}</p>`;
    if (list) html += `</${list}>`;
    para = []; list = null;
  };
  for (const raw of src.split("\n")) {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)/), numbered = line.match(/^\s*\d+[.)]\s+(.*)/);
    if (bullet || numbered) {
      const kind = bullet ? "ul" : "ol";
      if (list !== kind) { flush(); html += `<${kind}>`; list = kind; }
      html += `<li>${inline((bullet || numbered)[1])}</li>`;
    } else if (!line.trim()) {
      flush();
    } else {
      if (list) flush();
      para.push(inline(line.replace(/^#+\s*/, "")));
    }
  }
  flush();
  return html;
}
