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
let products = [];                           // product names, for suggestions while typing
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
  closeMenu();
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

// "2 mi" -> { count: "2 ", name: "mi" }: a number in front is how many, not part of the name.
function split(text) {
  const m = text.match(/^(\d+(?:\.\d+)?\s*x?\s+)(.*)$/i);
  return m ? { count: m[1], name: m[2] } : { count: "", name: text };
}

// Names that fit what is typed, whatever the capitals: Grocy's products plus everything that
// is or was on a list. Names starting with it come first, then names with a word starting
// with it, then names containing it.
function suggestions(typed) {
  const q = typed.trim().toLowerCase();
  if (!q) return [];
  const seen = new Set(), names = [];
  for (const name of [...products, ...lists.flatMap((l) => l.items.map((i) => i.name))]) {
    if (!seen.has(name.toLowerCase())) { seen.add(name.toLowerCase()); names.push(name); }
  }
  const rank = (name) => {
    const n = name.toLowerCase();
    return n === q ? -1 : n.startsWith(q) ? 0 : n.split(/[\s(/-]+/).some((w) => w.startsWith(q)) ? 1 : n.includes(q) ? 2 : 3;
  };
  return names.map((name) => [rank(name), name]).filter(([r]) => r >= 0 && r < 3).sort((a, b) => a[0] - b[0]).slice(0, 6).map(([, name]) => name);
}

// One menu for the whole page, drawn over everything under (or, with no room, above) the box
// being typed in. It lives outside the tiles so that a tile's edge cannot cut it off.
const menu = el("div", "suggest-menu");
menu.hidden = true;
menu.setAttribute("role", "listbox");
document.body.append(menu);
let menuFor = null;  // the box the menu belongs to
function placeMenu() {
  if (menu.hidden || !menuFor) return;
  const box = menuFor.closest(".add-item").getBoundingClientRect();
  const view = window.visualViewport ? visualViewport.height : innerHeight;
  const below = view - box.bottom - 8, above = box.top - 8, tall = Math.min(menu.scrollHeight + 2, 280);
  const up = below < Math.min(tall, 190) && above > below;  // below unless it would be cramped
  Object.assign(menu.style, {
    left: box.left + "px", width: box.width + "px", maxHeight: Math.max(120, Math.min(280, up ? above : below)) + "px",
    top: up ? "" : box.bottom + 4 + "px", bottom: up ? view - box.top + 4 + "px" : "",
  });
}
function closeMenu() { menu.hidden = true; menuFor = null; }
$("lists").addEventListener("scroll", placeMenu, { passive: true });
window.addEventListener("resize", placeMenu);
window.visualViewport?.addEventListener("resize", placeMenu);

// The box under each list: type an item, press Enter, type the next one. Matching names drop
// down underneath; tap one, or pick it with the arrow keys and Enter.
function addBox(list) {
  const form = el("form", "add-item"), box = el("input");
  form.dataset.list = list.list_id;
  form.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';
  box.placeholder = "Add an item"; box.autocomplete = "off"; box.enterKeyHint = "done";
  box.setAttribute("aria-label", `Add an item to ${list.title}`);
  form.append(box);
  let at = -1;  // which suggestion the arrow keys are on; -1 is what was typed
  const add = async (text) => {
    if (!text || box.disabled) return;
    closeMenu();
    // Already on this list? Then nothing new is added: a ticked one is simply unticked.
    const same = list.items.find((i) => i.name.toLowerCase() === split(text).name.trim().toLowerCase());
    if (same && !same.done) { toast(`${same.name} is already on this list.`); box.value = ""; return; }
    box.disabled = true;
    try {
      if (same) await post("/api/widget/tick", { kind: "shopping_list", id: same.id, done: false });
      else await post("/api/lists/add", { list_id: list.list_id, text });
      focusList = list.list_id;
      await loadLists();
    } catch (err) { box.disabled = false; toast(err.message); }
  };
  const mark = () => [...menu.children].forEach((b, i) => {
    b.classList.toggle("on", i === at);
    if (i === at) b.scrollIntoView({ block: "nearest" });
  });
  const offer = () => {
    const { count, name } = split(box.value);
    at = -1;
    menu.replaceChildren(...suggestions(name).map((product) => {
      const b = el("button", null, product);
      b.type = "button";
      b.setAttribute("role", "option");
      b.addEventListener("pointerdown", (e) => e.preventDefault());  // keep the cursor in the box
      b.addEventListener("click", () => add(count + product));
      return b;
    }));
    menu.hidden = !menu.children.length;
    menuFor = menu.hidden ? null : box;
    placeMenu();
  };
  box.addEventListener("input", offer);
  box.addEventListener("focus", () => { if (box.value.trim()) offer(); });
  // A tap on a suggestion takes the cursor out of the box on some phones; wait for the tap to land.
  box.addEventListener("blur", () => setTimeout(() => { if (menuFor === box && document.activeElement !== box) closeMenu(); }, 200));
  box.addEventListener("keydown", (e) => {
    const n = menuFor === box ? menu.children.length : 0;
    if (e.key === "ArrowDown" && n) { e.preventDefault(); at = (at + 1) % n; mark(); }
    else if (e.key === "ArrowUp" && n) { e.preventDefault(); at = at <= 0 ? -1 : at - 1; mark(); }
    else if (e.key === "Escape") closeMenu();
  });
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (menuFor === box && at >= 0 && menu.children[at]) menu.children[at].click(); else add(box.value.trim());
  });
  return form;
}

export async function loadLists() {
  try {
    const r = await fetch("/api/lists");
    if (!r.ok) throw new Error();
    const data = await r.json();
    lists = data.lists; products = data.products || [];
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
