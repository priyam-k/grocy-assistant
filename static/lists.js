// The shopping lists page: every list as a tile, with rows that can be ticked. Above the
// tiles: a search over items and list names, a choice of what to show (to buy / all /
// ticked) and one chip per list to show only some of them.
import { $, el, setView, state } from "./core.js";
import { fillWidget } from "./widgets.js";
import { go } from "./chats.js";
import { setMenu } from "./menu.js";

const SHOW = [["open", "To buy"], ["all", "All"], ["done", "Ticked"]];
const EMPTY = { open: "Nothing left to buy.", all: "Nothing on this list.", done: "Nothing ticked yet." };
let lists = [];                              // as the server sent them
const prefs = { show: "open", only: [] };    // only: ids of the lists picked; none picked means all
try { Object.assign(prefs, JSON.parse(localStorage.getItem("lists") || "{}")); } catch { /* keep the defaults */ }
const remember = () => { try { localStorage.setItem("lists", JSON.stringify(prefs)); } catch { /* private mode */ } };

function draw() {
  const words = $("lists-search").value.toLowerCase().split(/\s+/).filter(Boolean);
  const has = (text) => words.every((w) => (text || "").toLowerCase().includes(w));
  $("lists-show").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b.value === prefs.show));

  const known = prefs.only.filter((id) => lists.some((l) => l.list_id === id));
  const pick = $("lists-pick");
  pick.replaceChildren(...lists.map((list) => {
    const left = list.items.filter((i) => !i.done).length;
    const chip = el("button", "chip");
    chip.type = "button";
    chip.setAttribute("aria-pressed", known.includes(list.list_id));
    chip.append(el("span", null, list.title), el("small", null, String(left)));
    chip.addEventListener("click", () => {
      prefs.only = known.includes(list.list_id) ? known.filter((id) => id !== list.list_id) : [...known, list.list_id];
      remember(); draw();
    });
    return chip;
  }));
  pick.hidden = lists.length < 2;

  const tiles = [];
  for (const list of lists) {
    if (known.length && !known.includes(list.list_id)) continue;
    // Searching a list by its name shows the whole list; otherwise only the items that match.
    const whole = words.length && has(list.title);
    const items = list.items.filter((i) =>
      (prefs.show === "all" || (prefs.show === "done") === !!i.done) && (!words.length || whole || has(i.name) || has(i.detail)));
    if (words.length && !items.length) continue;
    const tile = el("div", "card widget");
    tile.expanded = true;  // a page of its own has room for every row
    fillWidget(tile, { ...list, items, empty: EMPTY[prefs.show] });
    tiles.push(tile);
  }
  if (!tiles.length) tiles.push(el("p", "card-note", !lists.length ? "There are no shopping lists yet." : words.length ? "Nothing matches that search." : "No lists to show."));
  $("lists-body").replaceChildren(...tiles);
}

export async function loadLists() {
  try {
    const r = await fetch("/api/lists");
    if (!r.ok) throw new Error();
    lists = (await r.json()).lists;
    draw();
  } catch {
    if (!lists.length) $("lists-body").replaceChildren(el("p", "card-note", "I couldn't load the lists just now."));
  }
}

for (const [value, label] of SHOW) {
  const b = el("button", null, label);
  b.type = "button"; b.value = value;
  b.addEventListener("click", () => { prefs.show = value; remember(); draw(); });
  $("lists-show").append(b);
}
$("lists-search").addEventListener("input", draw);

// fromUrl: the address already says /lists, so it is not added to the history again.
export function showLists(fromUrl) {
  setMenu(false);
  if (!fromUrl) go("/lists");
  setView("lists");
  draw();
  loadLists();
}
$("lists-open").addEventListener("click", () => showLists());
// Coming back to the phone in the shop: show what others have ticked meanwhile.
document.addEventListener("visibilitychange", () => { if (!document.hidden && state.view === "lists") loadLists(); });
