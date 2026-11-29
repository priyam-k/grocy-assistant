// Appearance: theme, background tone, accent colour and text size, remembered on this device.
import { $, el } from "./core.js";
import { setMenu } from "./menu.js";

const LOOK = {
  theme: [["system", "Auto"], ["light", "Light"], ["dark", "Dark"]],
  tone: [["warm", "Warm"], ["cool", "Cool"]],
  accent: [["green", "Green"], ["teal", "Teal"], ["blue", "Blue"], ["purple", "Purple"], ["rose", "Rose"], ["clay", "Clay"], ["amber", "Amber"]],
  size: [["normal", "Normal"], ["large", "Large"], ["xlarge", "Largest"]],
};
const look = { theme: "system", tone: "warm", accent: "green", size: "normal" };
try { Object.assign(look, JSON.parse(localStorage.getItem("look") || "{}")); } catch { /* keep the defaults */ }
const systemDark = matchMedia("(prefers-color-scheme: dark)");

function applyLook() {
  for (const key of Object.keys(LOOK)) if (!LOOK[key].some(([value]) => value === look[key])) look[key] = LOOK[key][0][0];
  const root = document.documentElement;
  root.dataset.theme = look.theme === "system" ? (systemDark.matches ? "dark" : "light") : look.theme;
  root.dataset.tone = look.tone; root.dataset.accent = look.accent; root.dataset.size = look.size;
  document.querySelector('meta[name="theme-color"]').content = getComputedStyle(root).getPropertyValue("--bg").trim();
  document.querySelectorAll("#look [data-pref] button").forEach((b) => b.setAttribute("aria-pressed", look[b.parentElement.dataset.pref] === b.value));
}
systemDark.addEventListener("change", applyLook);

document.querySelectorAll("#look [data-pref]").forEach((group) => {
  const key = group.dataset.pref;
  for (const [value, label] of LOOK[key]) {
    const b = el("button", null, key === "accent" ? "" : label);
    b.type = "button"; b.value = value;
    if (key === "accent") { b.dataset.accent = value; b.setAttribute("aria-label", label); b.title = label; }
    b.addEventListener("click", () => {
      look[key] = value;
      try { localStorage.setItem("look", JSON.stringify(look)); } catch { /* private mode: lasts until reload */ }
      applyLook();
    });
    group.append(b);
  }
});
applyLook();
$("look-open").addEventListener("click", () => { setMenu(false); $("look").showModal(); });
$("look-close").addEventListener("click", () => $("look").close());
$("look").addEventListener("click", (e) => { if (e.target === $("look")) $("look").close(); });  // tap outside
