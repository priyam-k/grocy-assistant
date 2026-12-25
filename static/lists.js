// The shopping lists page: every list as a tile, with rows that can be ticked. Above the
// tiles: a search over items and list names, a choice of what to show (to buy / all /
// ticked) and one chip per list to show only some of them.
import { $, buzz, el, setView, state, toast } from "./core.js";
import { fillWidget } from "./widgets.js";
import { go } from "./chats.js";
import { setMenu } from "./menu.js";

const SHOW = [["open", "To buy"], ["all", "All"], ["done", "Ticked"]];
const EMPTY = { open: "Nothing left to buy.", all: "Nothing on this list.", done: "Nothing ticked yet." };
let lists = [];                              // as the server sent them
const prefs = { show: "open", only: [] };    // only: ids of the lists picked; none picked means all
let focusList = null;                        // the list whose "add" box keeps the cursor after a redraw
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
    tile.querySelectorAll(".row").forEach((row, i) => row.append(removeButton(list, items[i])));
    if (prefs.show !== "done") tile.append(addBox(list));
    tiles.push(tile);
  }
  if (!tiles.length) tiles.push(el("p", "card-note", !lists.length ? "There are no shopping lists yet." : words.length ? "Nothing matches that search." : "No lists to show."));
  $("lists-body").replaceChildren(...tiles);
  if (focusList !== null) $("lists-body").querySelector(`.add-item[data-list="${focusList}"] input`)?.focus({ preventScroll: true });
}

async function post(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "That didn't save. Please try again.");
  return r.json();
}

// ✕ at the end of a row takes the item off the list straight away.
function removeButton(list, item) {
  const b = el("button", "row-x");
  b.type = "button";
  b.setAttribute("aria-label", `Remove ${item.name}`);
  b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17"/></svg>';
  b.addEventListener("click", async (e) => {
    e.preventDefault();  // the row is a label; do not tick it as well
    list.items = list.items.filter((i) => i !== item);
    focusList = null;
    draw(); buzz();
    try { await post("/api/lists/remove", { id: item.id }); toast(`Removed ${item.name}`, 2200); }
    catch (err) { toast(err.message); loadLists(); }
  });
  return b;
}

// The box under each list: type an item, press Enter, type the next one.
function addBox(list) {
  const form = el("form", "add-item"), box = el("input");
  form.dataset.list = list.list_id;
  form.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';
  box.placeholder = "Add an item"; box.autocomplete = "off"; box.enterKeyHint = "done";
  box.setAttribute("aria-label", `Add an item to ${list.title}`);
  form.append(box);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = box.value.trim();
    if (!text || box.disabled) return;
    box.disabled = true;
    try {
      await post("/api/lists/add", { list_id: list.list_id, text });
      focusList = list.list_id;
      await loadLists();
    } catch (err) { box.disabled = false; toast(err.message); }
  });
  return form;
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
$("lists-search").addEventListener("input", () => { focusList = null; draw(); });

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
