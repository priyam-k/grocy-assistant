// Listening happens inside the message box: words fade in as they are recognised and a row
// underneath shows the microphone level between three buttons: ✕ throws the recording away,
// ■ stops and keeps the words in the box to check, ↑ stops and sends them.
// The microphone is opened when the mic button is tapped and fully released (tracks
// stopped, audio context closed) the moment listening ends, whatever the reason.
//
// Three engines, picked by the server: "live" streams audio and shows live words;
// "server" records and transcribes after ✓; "browser" uses the phone's own recognition.
import { $, buzz, el, input, sleep, state, toast } from "./core.js";
import { showUser } from "./render.js";
import { confirmCard, send } from "./net.js";
import { autosize, refreshComposer } from "./composer.js";
import { phone } from "./menu.js";

const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const canCapture = !!(navigator.mediaDevices && (window.AudioContext || window.webkitAudioContext));
export const voice = { active: false, finishing: false };

export function canTalk() {
  return state.stt === "browser" ? !!SpeechRecognition : canCapture;
}

function joinText(a, b) {
  return [a.trim(), b.trim()].filter(Boolean).join(" ");
}

function setListening(on, hint) {
  voice.active = on;
  voice.settling = false;
  const live = $("live");
  $("composer").classList.toggle("listening", on);
  $("composer").classList.remove("finishing", "settling");
  $("mic").classList.remove("working");
  $("send").classList.remove("working");
  live.hidden = !on;
  input.hidden = on;
  live.dataset.hint = hint || "Listening…";
  $("wave").hidden = !on || voice.engine === "browser";
  $("rec-cancel").hidden = $("rec-done").hidden = $("rec-send").hidden = !on;
  $("photo").hidden = on;
  if (on) showWords(); else live.replaceChildren();
  refreshComposer();
}

// The microphone is off but the last word or two are still being worked out. The normal row
// comes back with a spinner on the button that is waiting (send if the words go out as soon
// as they are complete, otherwise the mic), while the words keep fading in above.
function setSettling(send) {
  voice.settling = true;
  voice.sendAfter = send;
  $("composer").classList.remove("listening", "finishing");
  $("composer").classList.add("settling");
  $("wave").hidden = $("rec-cancel").hidden = $("rec-done").hidden = $("rec-send").hidden = true;
  $("photo").hidden = false;
  refreshComposer();
  $(send ? "send" : "mic").classList.add("working");
}

// Send tapped while the last words are still arriving: send once they are in.
export function sendWhenSettled() {
  voice.sendAfter = true;
  $("mic").classList.remove("working");
  $("send").classList.add("working");
}

// One element per word. Words already on screen stay put; only new or changed ones are added,
// each fading in a moment after the one before, so text rolls in instead of jumping.
function showWords() {
  const live = $("live");
  const words = joinText(joinText(voice.base, voice.finalText), voice.interim).split(/\s+/).filter(Boolean);
  let keep = 0;
  while (keep < live.children.length && keep < words.length && live.children[keep].textContent === words[keep] + " ") keep++;
  while (live.children.length > keep) live.lastChild.remove();
  words.slice(keep).forEach((word, i) => {
    const span = el("span", "word", word + " ");
    span.style.animationDelay = Math.min(i, 8) * 45 + "ms";
    live.append(span);
  });
  live.scrollTop = live.scrollHeight;
}

// Tell the server when voice fails on a device, so it shows up in the logs.
function reportVoice(step, err) {
  const detail = `${step}: ${err && (err.name || "")} ${err && (err.message || err)}`.slice(0, 300);
  fetch("/api/log", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: detail }) }).catch(() => {});
}

const within = (promise, ms) => Promise.race([promise, new Promise((done) => setTimeout(done, ms))]);

async function startListening() {
  if (state.busy || voice.active) return;
  window.speechSynthesis?.cancel();
  Object.assign(voice, {
    engine: state.stt, finishing: false, ready: false, base: input.value, finalText: "", interim: "",
    heard: false, gotAudio: false, started: performance.now(), lastSound: performance.now(),
    levels: [], chunks: [], level: 0, queue: [], ws: null,
  });
  if (voice.engine === "browser") return startBrowserRecognition();

  // iOS only lets audio start from inside the tap itself, so the audio context is created
  // and started here, before anything is awaited. Asking for the microphone comes after.
  try {
    voice.ctx = new (window.AudioContext || window.webkitAudioContext)();
    voice.ctx.resume().catch(() => {});
  } catch (err) {
    reportVoice("audio-context", err);
    toast("Talking isn't available in this browser.");
    return;
  }
  input.blur();
  setListening(true, "Starting…");
  const ctx = voice.ctx;
  const attempt = (voice.attempt = (voice.attempt || 0) + 1);
  const stale = () => !voice.active || voice.attempt !== attempt;
  // Loaded while the microphone is being opened, so listening starts sooner.
  const worklet = ctx.audioWorklet
    ? ctx.audioWorklet.addModule(new URL("./tap-worklet.js", import.meta.url)).then(() => true, (err) => { reportVoice("worklet-fallback", err); return false; })
    : Promise.resolve(false);

  try {
    voice.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    if (stale()) return;
    reportVoice("microphone", err);
    cancelListening();
    toast(err && err.name === "NotAllowedError" ? "Please allow the microphone so I can hear you." : "I couldn't open the microphone.");
    return;
  }
  if (stale()) { voice.stream.getTracks().forEach((t) => t.stop()); return; }

  // The connection opens while audio is being set up. Anything said before it is ready
  // waits in voice.queue, so the first words are not lost.
  if (voice.engine === "live") openSocket();

  try {
    await within(ctx.resume(), 1500);
    const useWorklet = await worklet;
    if (stale()) return;
    voice.source = ctx.createMediaStreamSource(voice.stream);
    const mute = ctx.createGain();
    mute.gain.value = 0;
    if (useWorklet) {
      voice.node = new AudioWorkletNode(ctx, "tap");
      voice.node.port.onmessage = (e) => onAudio(e.data);
    } else {
      // Older browsers: the deprecated but universal way of reading microphone audio.
      voice.node = ctx.createScriptProcessor(2048, 1, 1);
      voice.node.onaudioprocess = (e) => onAudio(new Float32Array(e.inputBuffer.getChannelData(0)));
    }
    voice.source.connect(voice.node);
    voice.node.connect(mute);
    mute.connect(ctx.destination);
  } catch (err) {
    if (stale()) return;
    reportVoice("audio-setup", err);
    cancelListening();
    toast("Talking isn't working on this device right now.");
    return;
  }

  if (voice.engine !== "live") {
    const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
    voice.recorder = new MediaRecorder(voice.stream, type ? { mimeType: type } : undefined);
    voice.recorder.ondataavailable = (e) => e.data.size && voice.chunks.push(e.data);
    voice.recorder.start();
  }
  voice.ready = true;
  voice.started = voice.lastSound = performance.now();
  $("live").dataset.hint = "Listening…";
  buzz();
  drawMeter();
}

function openSocket() {
  const ws = (voice.ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/listen`));
  ws.binaryType = "arraybuffer";
  ws.onopen = () => {
    for (const chunk of voice.queue) ws.send(chunk);
    voice.queue = [];
  };
  ws.onmessage = (e) => {
    if (voice.ws !== ws) return;
    const data = JSON.parse(e.data);
    if (data.error) { cancelListening(); toast(data.error); return; }
    if (data.heard !== undefined) { voice.finalText = data.heard; voice.interim = data.interim; }  // everything so far
    else if (data.final) { voice.finalText = joinText(voice.finalText, data.text); voice.interim = ""; }
    else voice.interim = data.text;
    voice.heard = true;
    if (voice.active) showWords();
  };
  ws.onerror = () => reportVoice("websocket", "connection error");
  ws.onclose = () => {
    if (voice.ws !== ws) return;
    // Dropped while still listening: keep what was heard instead of pretending to listen.
    if (voice.active && !voice.finishing) finishListening(false);
  };
}

// Called with ~40 ms of microphone audio at a time.
function onAudio(samples) {
  voice.gotAudio = true;
  let sum = 0;
  for (const v of samples) sum += v * v;
  const rms = Math.sqrt(sum / samples.length);
  const now = performance.now();
  if (rms > 0.02) { voice.lastSound = now; if (voice.engine !== "live" && now - voice.started > 250) voice.heard = true; }
  voice.level = Math.max(rms, (voice.level || 0) * 0.6);
  const ws = voice.ws;
  if (!ws || ws.readyState > WebSocket.OPEN || voice.finishing) return;
  // Deepgram gets 16 kHz 16-bit mono, whatever rate the phone records at.
  const ratio = voice.ctx.sampleRate / 16000;
  const out = new Int16Array(Math.floor(samples.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const from = Math.floor(i * ratio), to = Math.max(from + 1, Math.floor((i + 1) * ratio));
    let total = 0;
    for (let j = from; j < to; j++) total += samples[j];
    out[i] = Math.max(-1, Math.min(1, total / (to - from))) * 0x7fff;
  }
  if (ws.readyState === WebSocket.OPEN) ws.send(out.buffer);
  else if (voice.queue.length < 400) voice.queue.push(out.buffer);  // still connecting
}

function drawMeter() {
  // The last few seconds of sound, newest on the right: a bar when there was sound, a dot when not.
  const canvas = $("wave"), g = canvas.getContext("2d");
  const style = getComputedStyle(document.documentElement);
  const ink = style.getPropertyValue("--ink"), quiet = style.getPropertyValue("--muted");
  const BAR = 3.5, PITCH = 7;  // CSS pixels: bar thickness, and bar plus gap
  let lastPush = 0;
  const tick = (now) => {
    if (!voice.active || voice.finishing) return;
    if (now - lastPush > 80) { voice.levels.push(Math.min(1, (voice.level || 0) * 9)); if (voice.levels.length > 300) voice.levels.shift(); lastPush = now; }
    const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const count = Math.floor(w / PITCH), left = (w - count * PITCH + PITCH - BAR) / 2;
    for (let i = 0; i < count; i++) {
      const level = voice.levels[voice.levels.length - count + i] || 0;
      const loud = level > 0.07, size = loud ? Math.max(BAR * 2, level * h) : BAR;
      g.fillStyle = loud ? ink : quiet;
      g.beginPath();
      if (g.roundRect) g.roundRect(left + i * PITCH, (h - size) / 2, BAR, size, BAR / 2);
      else g.rect(left + i * PITCH, (h - size) / 2, BAR, size);
      g.fill();
    }
    const idle = performance.now() - voice.lastSound;
    // Never leave the microphone open on a silent room.
    if (!voice.gotAudio && performance.now() - voice.started > 4000) { reportVoice("no-audio", voice.ctx ? voice.ctx.state : "no context"); cancelListening(); toast("The microphone isn't sending sound. Please try again."); return; }
    if (!voice.heard && performance.now() - voice.started > 12000) { cancelListening(); toast("I didn't hear anything."); return; }
    if (voice.heard && idle > 7000) { finishListening(false); return; }
    voice.raf = requestAnimationFrame(tick);
  };
  voice.raf = requestAnimationFrame(tick);
}

function releaseMic() {
  cancelAnimationFrame(voice.raf);
  voice.stream?.getTracks().forEach((t) => t.stop());
  try { if (voice.node) voice.node.onaudioprocess = null; voice.node?.disconnect(); voice.source?.disconnect(); } catch { /* already gone */ }
  voice.ctx?.close().catch(() => {});
  voice.stream = voice.node = voice.source = voice.ctx = null;
}

export function cancelListening() {
  if (!voice.active) return;
  voice.finishing = true;
  if (voice.recognition) { voice.cancelled = true; voice.recognition.abort(); }
  if (voice.recorder && voice.recorder.state !== "inactive") { voice.recorder.onstop = null; voice.recorder.stop(); }
  voice.recorder = null;
  const ws = voice.ws;
  voice.ws = null;
  ws?.close();
  releaseMic();
  setListening(false);
}

// ■ and a long silence end here with send=false: the words stay in the box to be checked,
// fixed if needed, and sent with the send button. ↑ ends here with send=true.
export async function finishListening(send) {
  if (!voice.active || voice.finishing) return;
  if (!voice.ready && !voice.recognition) return cancelListening();
  voice.finishing = true;
  $("composer").classList.add("finishing");
  if (send) buzz();
  if (voice.recognition) { voice.sendAfter = send; voice.recognition.stop(); return; }
  let text = "";
  if (voice.engine === "live") {
    releaseMic();
    const ws = voice.ws, quick = joinText(voice.finalText, voice.interim);
    setSettling(send);
    const wait = (event) => new Promise((done) => { ws.addEventListener(event, done, { once: true }); setTimeout(done, 2500); });
    if (ws && ws.readyState === WebSocket.CONNECTING) await wait("open");
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send("stop");  // the last words arrive, then the server closes the socket
      await wait("close");
    }
    if (voice.ws !== ws || !voice.settling) { ws?.close(); return; }  // cancelled meanwhile
    voice.ws = null;
    ws?.close();
    text = joinText(voice.finalText, voice.interim);
    if (text !== quick) {  // let the late words finish fading in before the box takes over
      await sleep(450);
      if (!voice.settling) return;
    }
    send = voice.sendAfter;
  } else {
    const recorder = voice.recorder;
    const blob = await new Promise((done) => {
      recorder.onstop = () => done(new Blob(voice.chunks, { type: recorder.mimeType || "audio/webm" }));
      recorder.stop();
    });
    voice.recorder = null;
    releaseMic();
    if (voice.heard) {
      $("live").replaceChildren();
      $("live").dataset.hint = "Writing down what you said…";
      try {
        const form = new FormData();
        form.append("audio", blob, blob.type.includes("mp4") ? "speech.m4a" : "speech.webm");
        const r = await fetch("/api/transcribe", { method: "POST", body: form });
        const body = await r.json();
        if (!r.ok) throw new Error(body.detail);
        text = body.text;
      } catch (err) {
        toast(err.message || "I couldn't understand that. Please try again.");
      }
    }
  }
  deliver(text, send);
}

// Leave listening with this text in the message box. The box is measured only once it is
// visible again; measuring it while hidden left it one squashed line tall.
function place(value) {
  input.value = value;
  setListening(false);
  autosize();
  if (!phone.matches) input.focus();
}

function deliver(text, send) {
  const spokenOnly = !voice.base.trim();
  place(joinText(voice.base, text));
  if (!text.trim()) { toast("I didn't catch that."); return; }
  state.dictated = true;
  if (!send) return;
  if (spokenOnly) heard(text); else send_(input.value);
}
const send_ = (text) => send(text, { voice: true });

function startBrowserRecognition() {
  const rec = (voice.recognition = new SpeechRecognition());
  rec.lang = navigator.language || "en-US";
  rec.interimResults = true;
  rec.continuous = true;
  voice.cancelled = false; voice.sendAfter = false;
  rec.onresult = (e) => {
    voice.finalText = [...e.results].map((r) => r[0].transcript).join(" ");
    if (voice.active && !voice.cancelled) showWords();
  };
  rec.onerror = (e) => { if (e.error === "not-allowed" || e.error === "service-not-allowed") toast("Please allow the microphone so I can hear you."); };
  rec.onend = () => {
    voice.recognition = null;
    if (voice.cancelled) return;
    deliver(voice.finalText, voice.sendAfter);
  };
  setListening(true);
  try { rec.start(); } catch { voice.recognition = null; setListening(false); toast("Talking isn't available right now."); }
}

const YES = /^(yes|yeah|yep|yup|ok|okay|sure|correct|right|confirm|save|do it|go ahead|looks good|haan|han|ha|theek hai|thik hai|हाँ|हां|ठीक है)(\s|[.!,]|$)/i;
const NO = /^(no|nope|nah|cancel|stop|wrong|don't|do not|nahi|nahin|नहीं)(\s|[.!,]|$)/i;

// A spoken message with nothing typed around it. A short yes/no answers a waiting card.
export function heard(text) {
  if (!text || state.busy) return;
  const short = text.split(/\s+/).length <= 4, card = state.pendingCard;
  if (card && short && (YES.test(text) || NO.test(text))) {
    input.value = ""; autosize(); refreshComposer();
    showUser({ text, voice: true });
    state.voiceTurn = true;
    return confirmCard(card, YES.test(text) ? card.allIds : []);
  }
  send(text, { voice: true });
}

// After a spoken turn with "read replies aloud" on, say the reply. The microphone stays off.
export function afterTurn() {
  if (!state.voiceTurn) return;
  state.voiceTurn = false;
  const text = state.turnText.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/[*_`#]/g, "").replace(/\s+/g, " ").trim();
  if (!state.speak || !window.speechSynthesis || !text) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = navigator.language || "en-US";
  speechSynthesis.speak(utterance);
}

// Leaving the page or locking the phone always ends listening and frees the microphone.
document.addEventListener("visibilitychange", () => { if (document.hidden) cancelListening(); });
window.addEventListener("pagehide", cancelListening);

$("mic").addEventListener("click", startListening);
$("rec-done").addEventListener("click", () => { buzz(); finishListening(false); });
$("rec-send").addEventListener("click", () => finishListening(true));
$("rec-cancel").addEventListener("click", cancelListening);
$("speak-toggle").addEventListener("click", () => {
  state.speak = !state.speak;
  localStorage.setItem("speak", state.speak ? "1" : "0");
  $("speak-toggle").setAttribute("aria-checked", state.speak);
  if (!state.speak) window.speechSynthesis?.cancel();
  else if (window.speechSynthesis) speechSynthesis.speak(new SpeechSynthesisUtterance(""));  // iOS needs a tap to allow speech
  toast(state.speak ? "When you talk to me, I'll answer out loud." : "I'll stay quiet.");
});
