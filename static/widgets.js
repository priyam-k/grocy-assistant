// Live panels: a shopping list, tasks, the meal plan (rows can be ticked) or what needs
// attention. The server sends {kind, title, items, empty}; ticking a row saves straight away.
import { $, buzz, chat, el, scrollDown, toast } from "./core.js";
import { hideWelcome } from "./render.js";

const TICKABLE = new Set(["shopping_list", "tasks", "meal_plan"]);

export function fillWidget(card, data) {
  card.classList.remove("loading");
  card.replaceChildren();
  const tickable = TICKABLE.has(data.kind);
  const head = el("div", "widget-head"), count = el("small");
  const recount = () => {
    const left = data.items.filter((i) => !i.done).length;
    count.textContent = !data.items.length ? "" : tickable ? (left ? `${left} left` : "All done") : String(data.items.length);
  };
  head.append(el("span", null, data.title), count);
  card.append(head);
  recount();
  if (!data.items.length) { card.append(el("div", "card-note", data.empty)); return; }
  const rows = el("ul", "rows");
  data.items.forEach((it, i) => {
    const row = el(tickable ? "label" : "li", `row${it.done ? " done" : ""}${i >= 8 && !card.expanded ? " extra" : ""}`);
    if (tickable) {
      const box = el("input");
      box.type = "checkbox"; box.checked = !!it.done;
      box.addEventListener("change", async () => {
        it.done = box.checked; row.classList.toggle("done", it.done); recount(); buzz();
        try {
          const r = await fetch("/api/widget/tick", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: data.kind, id: it.id, done: it.done }) });
          if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail);
        } catch (err) {
          it.done = box.checked = !it.done; row.classList.toggle("done", it.done); recount();
          toast(err.message || "That didn't save. Please try again.");
        }
      });
      row.append(box);
    } else {
      row.append(el("span", `dot ${it.tone || ""}`));
    }
    const text = el("div", "row-text");
    text.append(el("div", "row-title", it.name));
    if (it.detail) text.append(el("div", "row-detail", it.detail));
    row.append(text);
    rows.append(row);
  });
  card.append(rows);
  if (data.items.length > 8 && !card.expanded) {
    const more = el("button", "more", `Show ${data.items.length - 8} more`);
    more.type = "button";
    more.addEventListener("click", () => { card.expanded = true; fillWidget(card, data); });
    card.append(more);
  }
}

async function loadWidget(card) {
  try {
    const r = await fetch(`/api/widget?kind=${card.dataset.kind}${card.dataset.list ? `&list_id=${card.dataset.list}` : ""}`);
    if (!r.ok) throw new Error();
    fillWidget(card, await r.json());
  } catch {
    if (card.classList.contains("loading")) { card.classList.remove("loading"); card.replaceChildren(el("div", "card-note", "I couldn't load this just now.")); }
  }
}

export function showWidget(item) {
  hideWelcome();
  const card = el("div", "card widget loading");
  card.dataset.kind = item.kind;
  if (item.list_id) card.dataset.list = item.list_id;
  chat.append(card);
  loadWidget(card).then(() => scrollDown());
  scrollDown();
}

// Panels in the chat show live data, so bring them up to date after anything changes.
export function refreshWidgets() {
  chat.querySelectorAll(":scope > .widget").forEach(loadWidget);
  loadHome();  // the overview above the conversation shows the same data
}

// Home screen: the overview panels under the greeting.
export async function loadHome() {
  try {
    const r = await fetch("/api/overview");
    if (!r.ok) throw new Error();
    const cards = (await r.json()).widgets.map((data) => {
      const card = el("div", "card widget");
      fillWidget(card, data);
      return card;
    });
    $("home").replaceChildren(...cards);
    scrollDown();  // the overview is above the conversation; keep the end of the chat in view
  } catch { /* the overview is a convenience; the chat still works without it */ }
}
