// Mara Key web page. Plain JS, no libraries, nothing loaded from outside. API: docs/API.md, docs/WEB.md.
"use strict";
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
let session = { logged_in: false, password_set: false };
let status = null;
let lib = { scenes: [], alerts: [], systems: {} };
let settings = { settings: {} };
const LIVE_MS = 2000, STATUS_MS = 3000;

async function api(method, path, body) {
  const opt = { method, credentials: "same-origin", headers: {} };
  if (method !== "GET") opt.headers["X-Mara-Key"] = "page";
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) throw new Error((data && data.error) || `${r.status} ${r.statusText}`);
  return data;
}

function toast(msg, bad) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, bad ? 5000 : 2200);
}

async function act(label, method, path, body) {
  try { await api(method, path, body); toast(label); setTimeout(refreshStatus, 300); setTimeout(refreshStatus, 1200); }
  catch (e) { toast(e.message, true); if (/log in/i.test(e.message)) refreshSession(); }
}

function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

function dur(s) {
  if (s == null) return "–";
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d} d ${h} h` : h ? `${h} h ${m} min` : `${m} min ${s % 60} s`;
}

// -- login -------------------------------------------------------------------------------------------------------------
async function refreshSession() {
  try { session = await api("GET", "/v1/session"); } catch (e) { return; }
  const can = session.logged_in;
  $("#who").textContent = can ? "logged in" : (session.password_set ? "view only" : "view only (no password set)");
  $("#loginBtn").textContent = can ? "Log out" : "Log in";
  $("#loginBtn").disabled = !can && !session.password_set;
  $$(".act").forEach((b) => { b.disabled = !can; });
  $$("#gameForm input, #gameForm select, #alertForm input, #alertForm select").forEach((i) => { i.disabled = !can; });
  const banner = $("#banner");
  if (!session.password_set) {
    const a = el("a", null, "setup page"); a.href = "/setup";
    banner.replaceChildren("New marquee? The ", a, " walks you through it. No password set, so this page is look-only. Set one on the marquee box: ",
      el("code", null, "cd /opt/mara-key && sudo python3 -m marakey --set-password"));
    banner.hidden = false;
  } else banner.hidden = true;
  if (typeof edRender === "function") edRender();
  if (typeof tmRender === "function") tmRender();
  if (typeof sfRender === "function") sfRender();
  if (typeof ssRender === "function") ssRender();
  if (typeof arRender === "function") arRender();
  if (typeof wgRender === "function") wgRender();
  if (typeof pkiLoad === "function") pkiLoad();
}

$("#loginBtn").addEventListener("click", async () => {
  if (session.logged_in) { await api("POST", "/v1/logout").catch(() => {}); refreshSession(); return; }
  $("#loginErr").textContent = ""; $("#pw").value = ""; $("#loginDlg").showModal(); $("#pw").focus();
});
$("#loginCancel").addEventListener("click", () => $("#loginDlg").close());
$("#loginForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try { await api("POST", "/v1/login", { password: $("#pw").value }); $("#loginDlg").close(); toast("Logged in"); refreshSession(); }
  catch (e) { $("#loginErr").textContent = e.message; }
});

// -- live view: only while the tab is visible (each grab = an ffmpeg start on the box) -------------------------------
let liveTimer = null, liveBusy = false;
function liveTick() {
  if (document.hidden || !$("#liveOn").checked || liveBusy) return;
  liveBusy = true;
  const img = new Image();
  img.onload = () => { $("#shot").src = img.src; const ed = $("#edShot"); if (ed) ed.src = img.src; liveBusy = false; $("#shotNote").textContent = "Updated " + new Date().toLocaleTimeString([], { hour12: false }) + ". Paused while this tab is hidden."; };
  img.onerror = async () => {   // an <img> hides the reason: ask for it
    let why = "Screenshot failed (is the screen on?)";
    try { const r = await fetch("/v1/screenshot.jpg"); if (!r.ok) why = (await r.json()).error || why; } catch (e) { /* box away */ }
    $("#shotNote").textContent = why; liveBusy = false;
  };
  img.src = "/v1/screenshot.jpg?t=" + Date.now();
}
function liveStart() { clearInterval(liveTimer); liveTick(); liveTimer = setInterval(liveTick, LIVE_MS); }
$("#liveOn").addEventListener("change", liveStart);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { liveStart(); refreshStatus(); } });

// -- status ------------------------------------------------------------------------------------------------------------
function layerText(name, l) {
  if (!l) return "";
  if (name === "alert") return l.name + (l.found ? "" : " (no file)");
  if (name === "cue") return (l.widget ? (l.preview ? "preview of widget " : "widget ") + l.widget : l.scene)
    + (l.jukebox ? ` (${l.jukebox.i + 1}/${l.jukebox.of})` : "") + (l.loop ? " (loop)" : "") + (l.then === "hold" ? ", then hold" : "");
  if (name === "game" && l.rom == null) return `system ${l.system}` + (l.match === "system_default" ? " (its own picture)" : " (name card)");
  if (name === "game") return `${l.system} / ${l.rom}` + (l.match !== "exact" ? ` (${l.match})` : "") + (l.how === "stopped" ? ", stopped" : "");
  const what = l.widget ? "widget " + l.widget + (l.jukebox ? ` (${l.jukebox.i + 1}/${l.jukebox.of})` : "") : l.scene;
  const r = l.rotation;
  return r ? `${what}, rotation ${r.i + 1}/${r.of}` + (r.paused ? " (paused)" : `, ${r.left_s} s left`) : what;
}

async function refreshStatus() {
  if (document.hidden) return;
  let st, sys;
  try { [st, sys] = await Promise.all([api("GET", "/v1/status"), api("GET", "/v1/system")]); }
  catch (e) { $("#uptime").textContent = "can't reach Mara Key"; return; }
  status = st;
  $("#version").textContent = "v" + st.version;
  for (const li of $$("#layers li")) {
    const n = li.dataset.layer, l = st.layers[n];
    li.querySelector("span").textContent = layerText(n, l);
    li.classList.toggle("has", !!l);
    li.classList.toggle("top", st.layer === n);
  }
  $("#uptime").textContent = "up " + dur(st.uptime_s);
  const r = st.renderer || {};
  const pct = (v) => v == null ? "–" : v + " %";
  const rows = [
    ["Showing", r.showing ? r.showing.label || r.showing.file : "–"],
    ["Overlays", (st.overlays.on_screen.join(", ") || "none") + (st.overlays.preset ? ` (preset ${st.overlays.preset})` : "")],
    ["ffmpeg", r.pid ? `pid ${r.pid}, ${pct(sys.ffmpeg_pct)} of a core` : "not running"],
    ["Mara Key", pct(sys.self_pct) + " of a core"],
    ["Whole box", `${pct(sys.cpu_pct)} of ${sys.cores} cores` + (sys.load ? `, load ${sys.load[0]}` : "")],
    ["Temperature", sys.temp_c == null ? "–" : sys.temp_c + " °C"],
    ["Switches", `${r.switches}, restarts ${r.restarts}` + (r.fallback ? ", FALLBACK CARD" : "")],
  ];
  if (st.cue_waiting) rows.push(["Cue waiting", st.cue_waiting.scene]);
  if (st.holiday) rows.push(["Holiday", `${st.holiday.title} (until ${st.holiday.until})`]);
  if (st.pending_select) rows.push(["Selecting", st.pending_select.rom == null ? `system ${st.pending_select.system}` : `${st.pending_select.system} / ${st.pending_select.rom}`]);
  if (sys.settings_error) rows.push(["Page settings", "REFUSED: " + sys.settings_error]);
  const w = st.weather || {};
  if (w.provider) {   // built-in weather: reading, age, error, and the data credit (CC BY asks for it)
    const now = Date.now() / 1000, rd = w.reading;
    const txt = (rd ? `${rd.text} ${rd.icon || ""}`.trim() : "no reading yet")
      + (w.ok_at ? `, ${dur(Math.max(0, Math.round(now - w.ok_at)))} ago` : "")
      + (w.error ? `; last try failed: ${w.error}` : "");
    const dd = el("dd", null, txt + " ");
    dd.append(el("br"), el("span", "muted small", w.credit));   // text only: the page links nowhere outside
    rows.push(["Weather", dd]);
  }
  $("#stats").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", null, k), v instanceof Node ? v : el("dd", null, v)]));
  renderScenes();
}

// -- scenes -----------------------------------------------------------------------------------------------------------
function renderScenes() {
  const idle = status ? status.layers.idle.scene : null;
  const saved = (settings.settings.idle || {}).scene;
  const can = session.logged_in;
  const items = lib.scenes.map((name) => {
    const li = el("li", name === idle ? "idle" : "");
    li.append(el("span", "name", name));
    if (name === idle) li.append(el("span", "tag", saved === name ? "idle, saved" : "idle"));
    const b1 = el("button", "act ghost small-btn", "Set as idle");
    b1.type = "button"; b1.disabled = !can || (name === idle && saved === name);
    b1.addEventListener("click", async () => { await act(`Idle scene: ${name} (saved)`, "PUT", "/v1/settings/idle", { scene: name }); loadSettings(); });
    const b2 = el("button", "act small-btn", "Play");
    b2.type = "button"; b2.disabled = !can;
    b2.addEventListener("click", () => act(`Playing ${name}`, "POST", "/v1/cue", { scene: name }));
    li.append(b1, b2);
    return li;
  });
  const key = JSON.stringify([lib.scenes, idle, saved, can]);
  if (renderScenes.key !== key) { renderScenes.key = key; $("#scenes").replaceChildren(...items); }
  $("#resetBtn").disabled = !can || !Object.keys(settings.settings).length;
}

async function loadSettings() {
  try { settings = await api("GET", "/v1/settings"); } catch (e) { return; }
  const n = Object.keys(settings.settings).length;
  $("#settingsNote").textContent = settings.error ? "Page settings refused: " + settings.error
    : n ? "Page changes are saved in " + settings.file + " (config.toml stays as you wrote it)." : "No page changes: everything comes from config.toml.";
  renderScenes();
}

$("#resetBtn").addEventListener("click", async () => {
  if (!confirm("Drop every change made on this page and go back to config.toml?")) return;
  await act("Page changes dropped", "DELETE", "/v1/settings"); loadSettings();
});

// -- art + tests -------------------------------------------------------------------------------------------------------
async function loadLibrary() {
  try { lib = await api("GET", "/v1/library"); } catch (e) { return; }
  const systems = Object.entries(lib.systems);
  const total = systems.reduce((a, [, n]) => a + n, 0);
  $("#artSummary").textContent = `${lib.scenes.length} scene(s), ${lib.alerts.length} alert(s), ${total} game marquee(s) in ${systems.length} system(s).`;
  $("#systems").replaceChildren(...systems.map(([s, n]) => el("li", null, `${s} ${n}`)));
  const sys = $("#sys"), keep = sys.value;
  sys.replaceChildren(...systems.map(([s]) => { const o = el("option", null, s); o.value = s; return o; }));
  if (keep && lib.systems[keep] != null) sys.value = keep;
  $("#alert").replaceChildren(...lib.alerts.map((a) => { const o = el("option", null, a); o.value = a; return o; }));
  loadRoms();
  renderScenes();
}

async function loadRoms() {
  const s = $("#sys").value;
  if (!s) return;
  try {
    const r = await api("GET", "/v1/library/games?system=" + encodeURIComponent(s));
    $("#roms").replaceChildren(...r.roms.map((x) => { const o = el("option"); o.value = x; return o; }));
  } catch (e) { /* keep the old list */ }
}
$("#sys").addEventListener("change", () => { $("#rom").value = ""; loadRoms(); });

$("#gameForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const system = $("#sys").value, rom = $("#rom").value.trim();
  act(`Showing ${system} / ${rom}`, "POST", "/v1/game/start", { system, rom });
});
$("#alertForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const name = $("#alert").value, hold = $("#hold").value;
  act(`Alert ${name}` + (hold ? ` for ${hold} s` : ""), "POST", "/v1/alert", hold ? { name, hold: Number(hold) } : { name });
});
const DO = {
  "alert-clear": ["Alert cleared", "DELETE", "/v1/alert"],
  "cue-clear": ["Cue cleared", "DELETE", "/v1/cue"],
  "idle": ["Back to idle", "POST", "/v1/idle"],
};
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-do]");
  if (b && DO[b.dataset.do]) act(...DO[b.dataset.do]);
});

// -- log ---------------------------------------------------------------------------------------------------------------
async function loadLog() {
  try {
    const r = await api("GET", "/v1/log?n=50");
    const pre = $("#log"), atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 4;
    pre.textContent = r.lines.join("\n") || "(nothing logged yet)";
    if (atEnd) pre.scrollTop = pre.scrollHeight;
  } catch (e) { /* next time */ }
}
$("#logBtn").addEventListener("click", loadLog);

// -- tabs: every card has data-tab; the live view is on all but the overlay editor's tab (it has its own picture) ----
const TABS = ["now", "overlays", "widgets", "art", "settings", "log"];
const OLD_ANCHORS = { editor: "overlays", timeCard: "overlays", widgetsCard: "widgets", artCard: "art", settingsCard: "settings" };
function showTab() {
  const h = location.hash.slice(1);
  const tab = TABS.includes(h) ? h : OLD_ANCHORS[h] || localStorage.getItem("marakey-tab") || "now";
  if (TABS.includes(tab)) localStorage.setItem("marakey-tab", tab);
  $$("main > section[data-tab]").forEach((s) => { s.hidden = s.dataset.tab !== tab; });
  $$("main > section[data-hide-on]").forEach((s) => { s.hidden = s.dataset.hideOn === tab; });
  $$("#tabs a").forEach((a) => { a.classList.toggle("sel", a.dataset.tab === tab); a.setAttribute("aria-current", a.dataset.tab === tab ? "page" : "false"); });
  if (tab === "overlays" && $("#edBody") && $("#edBody").hidden && $("#edToggle")) $("#edToggle").click();   // the tab IS the editor
  if (tab === "log") loadLog();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", showTab);
document.addEventListener("DOMContentLoaded", showTab);   // after editor.js etc. (all deferred) have set up

// -- start -------------------------------------------------------------------------------------------------------------
(async function start() {
  await refreshSession();
  await Promise.all([loadLibrary(), loadSettings()]);
  refreshStatus(); loadLog(); liveStart();
  setInterval(refreshStatus, STATUS_MS);
  setInterval(() => { if (!document.hidden) loadLog(); }, 10000);
  setInterval(() => { if (!document.hidden) { loadLibrary(); refreshSession(); } }, 60000);
})();
