// The message box: typing, sending, pasted photos, the photo viewer, keyboard sizing.
import { $, input, scrollDown, state, thread } from "./core.js";
import { send } from "./net.js";
import { addFiles } from "./photos.js";
import { cancelListening, canTalk, finishListening, heard, sendWhenSettled, voice } from "./voice.js";
import { setMenu } from "./menu.js";

export function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}

export function refreshComposer() {
  const hasContent = input.value.trim() || state.images.length;
  const talk = canTalk();
  // While the last dictated words are still arriving (voice.settling) the normal row is back.
  const listening = voice.active && !voice.settling;
  $("send").hidden = listening || (!hasContent && talk && !voice.settling);
  // With something already in the box the mic stays, next to send: dictation adds to the text.
  $("mic").hidden = listening || !talk;
  $("mic").classList.toggle("quiet", !!hasContent || !!voice.settling);
  $("send").disabled = state.busy;
  $("mic").disabled = state.busy || !!voice.settling;
}

input.addEventListener("input", () => { autosize(); refreshComposer(); if (!input.value.trim()) state.dictated = false; });
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(pointer: fine)").matches) { e.preventDefault(); submit(); }
});
// Dictated text goes out as a spoken message (a short "yes"/"no" answers a waiting card).
function submit() {
  if (voice.settling) return sendWhenSettled();
  if (voice.active || state.busy) return;
  const spoken = state.dictated && !state.images.length;
  state.dictated = false;
  if (spoken) heard(input.value.trim()); else send(input.value);
}
$("composer").addEventListener("submit", (e) => { e.preventDefault(); submit(); });
$("photo").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", (e) => { addFiles([...e.target.files]); e.target.value = ""; });
input.addEventListener("paste", (e) => {
  const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
  if (files.length) { e.preventDefault(); addFiles(files); }
});
document.addEventListener("keydown", (e) => {
  if (voice.active && e.key === "Enter") { e.preventDefault(); finishListening(false); }
  else if (e.key === "Escape") { if (voice.active) cancelListening(); else if (!$("lightbox").hidden) $("lightbox").hidden = true; else setMenu(false); }
});

// Tap a photo to see it large; tap again to close.
thread.addEventListener("click", (e) => {
  const img = e.target.closest(".photos img");
  if (!img) return;
  $("lightbox").firstElementChild.src = img.src;
  $("lightbox").hidden = false;
});
$("lightbox").addEventListener("click", () => ($("lightbox").hidden = true));

// iOS slides the whole page up when the keyboard opens instead of resizing it. Sizing the
// page to the visible area keeps the message box sitting right on top of the keyboard.
if (window.visualViewport) {
  const fit = () => {
    if (visualViewport.scale > 1.01) return;  // pinch-zoomed: leave the layout alone
    document.documentElement.style.setProperty("--app-h", visualViewport.height + "px");
    window.scrollTo(0, 0);
    scrollDown();
  };
  visualViewport.addEventListener("resize", fit);
  visualViewport.addEventListener("scroll", fit);
  fit();
}
