// The side menu: opening, the swipe gesture, signing out.
import { $, input } from "./core.js";
import { voice } from "./voice.js";
import { refreshHistory } from "./chats.js";

export const phone = matchMedia("(max-width: 860px)"), sidebar = $("sidebar"), scrim = $("scrim");

export function setMenu(open) {
  if (open) { input.blur(); refreshHistory(); }
  document.body.classList.toggle("menu-open", open);
  sidebar.inert = phone.matches && !open;  // off-screen: keep it out of reach of keyboard and screen reader
  if (!open) disarmSignOut();
}
phone.addEventListener("change", () => setMenu(false));
$("menu").addEventListener("click", () => setMenu(true));
$("avatar-top").addEventListener("click", () => setMenu(true));
$("menu-close").addEventListener("click", () => setMenu(false));
scrim.addEventListener("click", () => setMenu(false));

// Swipe right anywhere on the chat to pull the menu out; swipe left to push it back.
// The menu follows the finger and settles open or closed depending on where it is let go.
let drag = null;
document.addEventListener("touchstart", (e) => {
  drag = null;
  if (!phone.matches || e.touches.length !== 1 || voice.active || !$("lightbox").hidden || $("look").open) return;
  const open = document.body.classList.contains("menu-open");
  if (!open && e.target.closest("#composer, #previews")) return;
  const t = e.touches[0];
  drag = { x: t.clientX, y: t.clientY, open, width: sidebar.offsetWidth, moving: false, lastX: t.clientX, lastT: e.timeStamp, speed: 0 };
}, { passive: true });
document.addEventListener("touchmove", (e) => {
  if (!drag) return;
  const t = e.touches[0], dx = t.clientX - drag.x, dy = t.clientY - drag.y;
  if (!drag.moving) {
    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) return;
    // Only a clearly sideways drag in the useful direction counts; anything else is scrolling.
    if (Math.abs(dx) < Math.abs(dy) * 1.5 || (drag.open ? dx > 0 : dx < 0)) { drag = null; return; }
    drag.moving = true;
    drag.x = t.clientX;
    document.body.classList.add("dragging");
    return;
  }
  if (e.cancelable) e.preventDefault();
  const offset = Math.max(-drag.width, Math.min(0, drag.open ? dx : dx - drag.width));
  drag.offset = offset;
  drag.speed = (t.clientX - drag.lastX) / Math.max(1, e.timeStamp - drag.lastT);
  drag.lastX = t.clientX; drag.lastT = e.timeStamp;
  sidebar.style.transform = `translateX(${offset}px)`;
  scrim.style.opacity = 1 + offset / drag.width;
}, { passive: false });
const endDrag = () => {
  if (!drag || !drag.moving) { drag = null; return; }
  const shown = 1 + (drag.offset ?? (drag.open ? 0 : -drag.width)) / drag.width;
  const open = Math.abs(drag.speed) > 0.35 ? drag.speed > 0 : shown > 0.5;
  drag = null;
  document.body.classList.remove("dragging");
  sidebar.style.transform = scrim.style.opacity = "";
  setMenu(open);
};
document.addEventListener("touchend", endDrag);
document.addEventListener("touchcancel", endDrag);

// Signing out takes two taps, so a stray touch doesn't send anyone back to the sign-in page.
let signOutTimer = 0;
function disarmSignOut() {
  clearTimeout(signOutTimer);
  $("sign-out").classList.remove("armed");
  $("sign-out").lastElementChild.textContent = "Sign out";
}
$("sign-out").addEventListener("click", () => {
  const b = $("sign-out");
  if (b.classList.contains("armed")) { location.href = b.dataset.url; return; }
  b.classList.add("armed");
  b.lastElementChild.textContent = "Tap again to sign out";
  signOutTimer = setTimeout(disarmSignOut, 4000);
});
