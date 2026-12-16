// Mara Key web page: the Time card (clock sync, time zone, hide-until-synced) and countdown buttons.
// Uses api/act/toast/el/session from app.js. API: docs/API.md "Time + countdowns".
"use strict";
const TM = { time: null, zones: null, cds: [], minutes: {}, how: {}, at: {} };   // how/at: "for"|"at", "HH:MM" per id

function tmFmtLeft(s) {
  if (s == null) return "";
  s = Math.ceil(s);
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  const p2 = (n) => String(n).padStart(2, "0");
  return d ? `${d} d ${h} h` : h ? `${h}:${p2(m)}:${p2(x)}` : `${m}:${p2(x)}`;
}

function tmRender() {
  const t = TM.time, can = session.logged_in;
  if (!t) return;
  $("#tmNow").textContent = `${t.local.slice(11)} ${t.abbr}` + (t.zone ? ` (${t.zone})` : "");
  const sync = $("#tmSync");
  const svc = t.service ? ` by ${t.service}` : "";
  if (t.synced === true) sync.replaceChildren(el("span", "ok", "Clock synced"), `${svc}.`);
  else if (t.synced === false) sync.replaceChildren(el("span", "warn", "Clock NOT synced"),
    t.hidden ? ": clocks + countdowns are hidden until it is." : ": clocks show anyway (hiding is off).",
    " The box's time service (NTP) sets it; see docs/CONFIG.md \"Time\".");
  else sync.textContent = "Can't tell if the clock is synced on this box: clocks always show.";
  // form (don't fight the user's typing)
  const zs = $("#tmZone");
  if (TM.zones && zs.options.length !== TM.zones.length + 1) {
    const own = el("option", null, "the box's own" + (t.setting ? "" : t.zone ? ` (${t.zone})` : ""));
    own.value = "";
    zs.replaceChildren(own, ...TM.zones.map((z) => { const o = el("option", null, z); o.value = z; return o; }));
  }
  if (!tmRender.dirty) {
    zs.value = t.setting || "";
    $("#tmHide").checked = !!t.hide_unsynced;
    $("#tmText").value = t.unsynced_text || "";
  }
  for (const i of ["#tmZone", "#tmHide", "#tmText", "#tmSave"]) $(i).disabled = !can;
  $("#tmSave").disabled = !can || !tmRender.dirty;
  // countdowns
  $("#cdHead").hidden = !TM.cds.length;
  const items = TM.cds.map((c) => {
    const li = el("li", c.text ? "on" : "");
    const name = el("span", "name", c.label || c.id);
    const how = c.started ? (c.length ? `timer, ${Math.round(c.length / 60 * 10) / 10} min` : "started for a set time")
      : c.countdown === "timer" ? "timer, not running" : `counts to ${c.countdown}`;
    name.append(el("small", null, (c.text || (c.left_s ? `${tmFmtLeft(c.left_s)} left` : "not showing")) + ` · ${how}`
      + (c.switched_on ? "" : " · switched off")));
    // start it for a length (minutes) or until a "back at" time (cdBackAt/cdAtChips in editor.js: the box's clock)
    const pick = el("select"), atOk = typeof cdBackAt === "function";
    pick.title = "start for a length or until a time"; pick.disabled = !can;
    pick.replaceChildren(...[["for", "for"], ...(atOk ? [["at", "back at"]] : [])].map(([v, n]) => { const o = el("option", null, n); o.value = v; return o; }));
    pick.value = TM.how[c.id] || "for";
    pick.addEventListener("change", () => { TM.how[c.id] = pick.value; tmRender.key = null; tmRender(); });
    const min = el("input");
    min.type = "number"; min.min = "0.1"; min.max = "1440"; min.step = "any"; min.inputMode = "decimal";
    min.title = "minutes"; min.placeholder = "min"; min.disabled = !can;
    min.value = TM.minutes[c.id] || (c.length ? Math.round(c.length / 6) / 10 : 5);
    min.addEventListener("input", () => { TM.minutes[c.id] = min.value; });
    const at = el("input");
    at.type = "time"; at.title = "back at (the box's time)"; at.disabled = !can;
    if (atOk && !TM.at[c.id]) TM.at[c.id] = cdAtChips()[0];
    at.value = TM.at[c.id] || "";
    const atLeft = el("span", "muted small");
    const back = () => (atOk ? cdBackAt(TM.at[c.id]) : null);
    const showLeft = () => { const b = back(); atLeft.textContent = b ? `in ${tmFmtLeft(b.left)}${b.tomorrow ? " (tomorrow)" : ""}` : ""; };
    at.addEventListener("input", () => { TM.at[c.id] = at.value; showLeft(); go.disabled = !can || !back(); });
    showLeft();
    const byTime = pick.value === "at";
    const go = el("button", "act small-btn", "Start");
    go.type = "button"; go.disabled = !can || (byTime && !back());
    go.addEventListener("click", () => {
      const b = back();
      if (pick.value === "at" && b) tmAct(`${c.label || c.id}: until ${TM.at[c.id]}`, "POST", `/v1/countdown/${encodeURIComponent(c.id)}`, { until: b.until });
      else if (pick.value !== "at") tmAct(`${c.label || c.id}: ${min.value} min`, "POST", `/v1/countdown/${encodeURIComponent(c.id)}`, { minutes: Number(min.value) });
    });
    const reset = el("button", "act ghost small-btn", "Reset");
    reset.type = "button"; reset.disabled = !can || !c.length;
    reset.addEventListener("click", () => tmAct(`${c.id}: from the top`, "POST", `/v1/countdown/${encodeURIComponent(c.id)}/reset`));
    const stop = el("button", "act ghost small-btn", c.countdown === "timer" ? "Stop" : "Back to its date");
    stop.type = "button"; stop.disabled = !can || !c.started;
    stop.addEventListener("click", () => tmAct(`${c.id} stopped`, "DELETE", `/v1/countdown/${encodeURIComponent(c.id)}`));
    li.append(name, pick, ...(byTime ? [at, atLeft] : [min, el("span", "muted small", "min")]), go, reset, stop);
    return li;
  });
  const key = JSON.stringify([TM.cds, can, TM.how, Object.values(TM.how).includes("at") ? t.local : ""]);   // back-at hints tick
  if (tmRender.key !== key && !(document.activeElement && document.activeElement.matches("#countdowns input, #countdowns select"))) {
    tmRender.key = key; $("#countdowns").replaceChildren(...items);
  }
}

async function tmAct(label, method, path, body) {
  await act(label, method, path, body);
  setTimeout(tmLoad, 300);
}

async function tmLoad() {
  if (document.hidden) return;
  try {
    const [t, c] = await Promise.all([api("GET", "/v1/time"), api("GET", "/v1/countdowns")]);
    TM.time = t; TM.cds = c.countdowns;
  } catch (e) { return; }
  tmRender();
  if (typeof cdStatus === "function") cdStatus();
}

for (const i of ["#tmZone", "#tmHide", "#tmText"]) {
  $(i).addEventListener("input", () => { tmRender.dirty = true; tmRender(); });
  $(i).addEventListener("change", () => { tmRender.dirty = true; tmRender(); });
}
$("#tmForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try {
    await api("PUT", "/v1/settings/time", { zone: $("#tmZone").value, hide_unsynced: $("#tmHide").checked,
                                            unsynced_text: $("#tmText").value });
    tmRender.dirty = false; toast("Time settings saved");
    setTimeout(tmLoad, 800);
    if (typeof loadSettings === "function") loadSettings();
  } catch (e) { toast(e.message, true); }
});

(async function tmStart() {
  try { TM.zones = (await api("GET", "/v1/time/zones")).zones; } catch (e) { TM.zones = []; }
  await tmLoad();
  setInterval(tmLoad, 1000 * 2);
})();
