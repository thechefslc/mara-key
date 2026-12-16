// Mara Key setup page (/setup): first steps in one place, and the cabinet's hooks. API: docs/API.md, docs/WEB.md.
"use strict";
const $ = (s) => document.querySelector(s);
let S = null;          // GET /v1/setup
let zones = null, idleOpts = null;

async function api(method, path, body) {
  const opt = { method, credentials: "same-origin", headers: {} };
  if (method !== "GET") opt.headers["X-Mara-Key"] = "page";
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) { const e = new Error((data && data.error) || `${r.status} ${r.statusText}`); e.data = data; throw e; }
  return data;
}
function toast(msg, bad) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, bad ? 5000 : 2200);
}
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function tick(id, done) { const t = $(id); t.classList.toggle("done", !!done); t.textContent = done ? "✓" : t.dataset.n || (t.dataset.n = t.textContent); }
function ago(s) { return s < 60 ? `${s} s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`; }
const opts = (list) => list.map(([v, name]) => { const o = el("option", null, name); o.value = v; return o; });

// -- state -------------------------------------------------------------------------------------------------------------
async function load() {
  try { S = await api("GET", "/v1/setup"); } catch (e) { $("#pwText").textContent = "Can't reach Mara Key: " + e.message; return; }
  const can = S.logged_in;
  $("#who").textContent = can ? "logged in" : (S.password_set ? "view only" : "view only (no password set)");
  $("#loginBtn").textContent = can ? "Log out" : "Log in";
  $("#loginBtn").disabled = !can && !S.password_set;
  document.querySelectorAll(".need").forEach((b) => { b.disabled = !can; });

  tick("#tkPw", S.password_set);
  $("#pwText").replaceChildren(...(S.password_set
    ? [can ? "Set, and you're logged in." : "Set. Log in (top right) to change things here."]
    : ["Not set yet, so everything is look-only. On the marquee box run ", el("code", null,
        "cd /opt/mara-key && sudo python3 -m marakey --set-password"), ", then log in (top right)."]));

  tick("#tkTime", S.time.synced);
  $("#timeText").textContent = (S.time.synced ? "The clock is set (network time). " : "Waiting for network time: clocks and countdowns stay hidden until then. ")
    + "Zone: " + (S.time.zone || "the box's own");
  if (zones && $("#zone").options.length !== zones.length + 1) {
    $("#zone").replaceChildren(...opts([["", "the box's own zone"], ...zones.map((z) => [z, z])]));
  }
  if (document.activeElement !== $("#zone")) $("#zone").value = S.time.zone || "";

  const idle = S.idle || {};
  const now = idle.rotation ? "a rotation of " + idle.rotation.of : idle.widget ? "widget " + idle.widget : "scene " + (idle.scene || "?");
  tick("#tkIdle", true);
  $("#idleText").textContent = "Now: " + now + ".";
  if (idleOpts && $("#idlePick").options.length !== idleOpts.length) $("#idlePick").replaceChildren(...opts(idleOpts));

  if (!$("#url").value) $("#url").value = S.url;
  const c = S.cabinet;
  tick("#tkCab", c && c.ago_s < 86400);
  $("#cabHeard").textContent = c ? `Last heard from a cabinet: ${ago(c.ago_s)}, from ${c.from} (${c.what}).`
    : "No cabinet has talked to the marquee since it started. Once the hooks are in, move around in EmulationStation and this line updates.";
  $("#cabHeard").classList.toggle("ok", !!c);
  if (!S.kit) $("#cabHeard").textContent += " (This marquee has no Batocera kit installed: update Mara Key.)";
  line();
}

function line() {
  const url = $("#url").value.trim().replace(/\/+$/, "");
  const o = [$("#optHi").checked ? "--hiscore" : "", $("#optIslands").checked ? "--islands" : ""].filter(Boolean).join(" ");
  $("#oneLine").textContent = `curl -s ${url}/setup/batocera.sh | sh` + (o ? ` -s -- ${o}` : "");
}
for (const id of ["#url", "#optHi", "#optIslands"]) $(id).addEventListener("input", line);

// -- actions -----------------------------------------------------------------------------------------------------------
$("#zoneSave").addEventListener("click", async () => {
  try { await api("PUT", "/v1/settings/time", { zone: $("#zone").value }); toast("Time zone saved"); setTimeout(load, 800); }
  catch (e) { toast(e.message, true); }
});
$("#idleSave").addEventListener("click", async () => {
  const [kind, name] = $("#idlePick").value.split(":");
  try { await api("PUT", "/v1/settings/idle", { [kind]: name }); toast("Idle screen saved"); setTimeout(load, 900); }
  catch (e) { toast(e.message, true); }
});
$("#copyLine").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#oneLine").textContent); toast("Copied"); }
  catch (e) { const r = document.createRange(); r.selectNodeContents($("#oneLine")); getSelection().removeAllRanges(); getSelection().addRange(r); toast("Selected: copy it with Ctrl+C"); }
});
async function cabinet(action) {
  const out = $("#cabOut");
  $("#cabBusy").textContent = action === "install" ? "Installing… (high scores: up to a minute)" : "Removing…";
  document.querySelectorAll("#cabForm button").forEach((b) => { b.disabled = true; });
  try {
    const r = await api("POST", "/v1/settings/cabinet", { action, host: $("#cabHost").value.trim(), user: $("#cabUser").value.trim(),
      password: $("#cabPw").value, url: $("#url").value.trim(), hiscore: $("#optHi").checked, islands: $("#optIslands").checked });
    out.textContent = r.output; toast(action === "install" ? "Installed on the cabinet" : "Removed from the cabinet");
  } catch (e) {
    out.textContent = (e.data && e.data.output) || e.message; toast(e.data && e.data.output ? "The cabinet said no: see below" : e.message, true);
  }
  out.hidden = false;
  $("#cabPw").value = "";
  $("#cabBusy").textContent = "";
  load();
}
$("#cabForm").addEventListener("submit", (ev) => { ev.preventDefault(); cabinet("install"); });
$("#cabRemove").addEventListener("click", () => { if (confirm("Remove the Mara Key hooks from the cabinet? (Its settings file stays.)")) cabinet("uninstall"); });

// -- login (same as the main page) -------------------------------------------------------------------------------------
$("#loginBtn").addEventListener("click", async () => {
  if (S && S.logged_in) { await api("POST", "/v1/logout").catch(() => {}); load(); return; }
  $("#loginErr").textContent = ""; $("#pw").value = ""; $("#loginDlg").showModal(); $("#pw").focus();
});
$("#loginCancel").addEventListener("click", () => $("#loginDlg").close());
$("#loginForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try { await api("POST", "/v1/login", { password: $("#pw").value }); $("#loginDlg").close(); toast("Logged in"); load(); }
  catch (e) { $("#loginErr").textContent = e.message; }
});

(async function start() {
  try { zones = (await api("GET", "/v1/time/zones")).zones; } catch (e) { zones = []; }
  try {
    const [sc, wg] = await Promise.all([api("GET", "/v1/scenes"), api("GET", "/v1/widgets")]);
    idleOpts = [...sc.scenes.map((s) => ["scene:" + s, "scene: " + s]), ...wg.widgets.map((w) => ["widget:" + w.name, "widget: " + w.name])];
  } catch (e) { idleOpts = []; }
  await load();
  setInterval(() => { if (!document.hidden) load(); }, 5000);
})();
