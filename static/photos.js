// Receipts are tall. Scaling a long one into a single small image makes the print
// unreadable, so long photos are cut into overlapping slices instead.
import { $, el, input, state, toast } from "./core.js";
import { refreshComposer } from "./composer.js";

async function prepareImage(file) {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" }).catch(() => null);
  if (!bitmap) throw new Error("unreadable");
  const scale = Math.min(1, 1300 / bitmap.width, bitmap.height > bitmap.width * 2 ? 1 : 1568 / bitmap.height);
  const width = Math.round(bitmap.width * scale), height = Math.round(bitmap.height * scale);
  const slice = 1500, overlap = 120, out = [];
  for (let top = 0; top < height && out.length < 5; top += slice - overlap) {
    const h = Math.min(slice, height - top);
    const canvas = document.createElement("canvas");
    canvas.width = width; canvas.height = h;
    canvas.getContext("2d").drawImage(bitmap, 0, top / scale, bitmap.width, h / scale, 0, 0, width, h);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
    out.push({ blob, url: URL.createObjectURL(blob) });
    if (top + h >= height) break;
  }
  return out;
}

export async function addFiles(files) {
  for (const file of files) {
    try {
      for (const img of await prepareImage(file)) if (state.images.length < 8) state.images.push(img);
    } catch { toast("That photo could not be opened."); }
  }
  renderPreviews();
  refreshComposer();
  input.focus();
}

export function renderPreviews() {
  const box = $("previews");
  box.replaceChildren();
  state.images.forEach((img, i) => {
    const wrap = el("div", "preview"), pic = el("img"), remove = el("button", null, "×");
    pic.src = img.url; pic.alt = "Photo to send";
    remove.type = "button"; remove.setAttribute("aria-label", "Remove photo");
    remove.addEventListener("click", () => { state.images.splice(i, 1); renderPreviews(); refreshComposer(); });
    wrap.append(pic, remove);
    box.append(wrap);
  });
}
