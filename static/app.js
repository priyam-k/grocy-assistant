// Entry point: loads the other parts, starts the page, and refreshes it when it comes back into view.
import { $, input, setView, state, thread, toast } from "./core.js";
import { RELOAD, showError } from "./render.js";
import { loadHome } from "./widgets.js";
import { catchUp } from "./net.js";
import { autosize, refreshComposer } from "./composer.js";
import { phone, setMenu } from "./menu.js";
import { refreshHistory, renderHistory, route, setUrl } from "./chats.js";
import "./photos.js";
import "./lists.js";
import "./voice.js";
import "./look.js";

async function boot() {
  $("speak-toggle").setAttribute("aria-checked", state.speak);
  try {
    const r = await fetch("/api/state");
    if (!r.ok) throw new Error();
    const data = await r.json();
    state.stt = data.stt;
    const hour = new Date().getHours();
    $("hello").textContent = `${hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"}, ${data.user.name}`;
    const initial = (data.user.name || "?").charAt(0).toUpperCase();
    $("avatar").textContent = $("avatar-top").textContent = initial;
    $("avatar-top").title = data.user.email;
    $("me-name").textContent = data.user.name;
    $("me-email").textContent = data.user.email.endsWith("@local") ? "Not signed in" : data.user.email;
    if (data.grocy_url) { $("grocy-link").href = data.grocy_url; $("grocy-link").hidden = false; }
    if (data.logout_url) { $("sign-out").dataset.url = data.logout_url; $("sign-out").hidden = false; }
    renderHistory(data.history || []);
    await route();  // the chat named in the address, or home
  } catch {
    showError("I couldn't load.", RELOAD);
  }
  const draft = sessionStorage.getItem("draft");
  if (draft) { input.value = draft; sessionStorage.removeItem("draft"); autosize(); }
  setMenu(false);
  refreshComposer();
  if (!phone.matches) input.focus();
}
boot();

// Coming back to the page: show what the server has now. After a long time away, start fresh.
let hiddenAt = 0;
document.addEventListener("visibilitychange", async () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  const away = hiddenAt ? Date.now() - hiddenAt : 0;
  if (state.busy || away < 5 * 60e3 || state.view !== "chat") return;
  if (away > 6 * 3600e3 && !input.value.trim() && !state.images.length) { location.href = "/"; return; }
  refreshHistory();
  if (state.conversation) catchUp(); else loadHome();
});
// Back and forward. Mid-reply the page stays on the chat that is being answered.
window.addEventListener("popstate", () => {
  if (!state.busy || location.pathname === "/lists") return route();
  setUrl(state.conversation);
  setView("chat");
});
window.addEventListener("online", () => { if (state.conversation && thread.querySelector(".msg.error")) { thread.querySelectorAll(".msg.error").forEach((n) => n.remove()); catchUp(); } });
window.addEventListener("offline", () => toast("You're offline. I'll be here when the internet is back.", 5000));
