// The shopping lists page: every list in full, with rows that can be ticked.
import { $, el, setView, state } from "./core.js";
import { fillWidget } from "./widgets.js";
import { go } from "./chats.js";
import { setMenu } from "./menu.js";

export async function loadLists() {
  const body = $("lists-body");
  try {
    const r = await fetch("/api/lists");
    if (!r.ok) throw new Error();
    const cards = (await r.json()).lists.map((data) => {
      const card = el("div", "card widget");
      card.expanded = true;  // a page of its own has room for every row
      fillWidget(card, data);
      return card;
    });
    body.replaceChildren(...cards);
  } catch {
    if (!body.children.length) body.replaceChildren(el("p", "card-note", "I couldn't load the lists just now."));
  }
}

// fromUrl: the address already says /lists, so it is not added to the history again.
export function showLists(fromUrl) {
  setMenu(false);
  if (!fromUrl) go("/lists");
  setView("lists");
  loadLists();
}
$("lists-open").addEventListener("click", () => showLists());
// Coming back to the phone in the shop: show what others have ticked meanwhile.
document.addEventListener("visibilitychange", () => { if (!document.hidden && state.view === "lists") loadLists(); });
