// Mara Key web page: the Settings card: one form per config section, built from GET /v1/settings/forms.
// Saves to the page's settings file (PUT /v1/settings/form/<section>); config.toml stays as written. Uses api/act/
// toast/el/session from app.js. Spec: docs/WEB.md "Settings".
"use strict";
const SF = { forms: null, alerts: [], draft: {}, open: {} };   // draft: section -> {key: value | null (= config.toml)}

const sfSame = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const sfShow = (v) => v === true ? "on" : v === false ? "off" : v === "" ? "(empty)" :
  typeof v === "object" ? (Object.entries(v).map(([k, l]) => `${k} → ${l.join(", ") || "(none)"}`).join("; ") || "(none)") : String(v);

function sfValue(sec, f) {   // what the form shows: the draft, else the value in use
  const d = SF.draft[sec] || {};
  if (f.key in d) return d[f.key] === null ? f.base : d[f.key];
  return f.value;
}

function sfInput(sec, f, can) {
  const v = sfValue(sec, f), set = (x) => { (SF.draft[sec] = SF.draft[sec] || {})[f.key] = x; sfRender(); };
  let inp;
  if (f.type === "bool") {
    inp = el("input"); inp.type = "checkbox"; inp.checked = !!v;
    inp.addEventListener("change", () => set(inp.checked));
    const l = el("label", "toggle"); l.append(inp, " " + f.label); inp.disabled = !can;
    return l;
  }
  if (f.type === "choice" || f.type === "alert") {
    inp = el("select");
    const opts = f.type === "alert" ? ["", ...SF.alerts] : f.choices;
    if (f.type === "alert" && v && !opts.includes(v)) opts.push(v);
    inp.replaceChildren(...opts.map((c) => { const o = el("option", null, c || "(none)"); o.value = c; return o; }));
    inp.value = v;
    inp.addEventListener("change", () => set(inp.value));
  } else if (f.type === "int") {
    inp = el("input"); inp.type = "number"; inp.min = f.min; inp.max = f.max; inp.step = 1; inp.inputMode = "numeric";
    inp.value = v;
    inp.addEventListener("change", () => { const n = Math.round(Number(inp.value)); if (inp.value !== "" && isFinite(n)) set(n); });
  } else if (f.type === "color") {
    inp = el("input"); inp.type = "color"; inp.value = /^#[0-9a-f]{6}$/i.test(v) ? v.toLowerCase() : "#000000";
    inp.addEventListener("change", () => set(inp.value.toUpperCase()));
  } else if (f.type === "aliases") {
    return sfAliases(sec, f, v, can, set);
  } else {
    inp = el("input"); inp.value = v; inp.maxLength = f.max || 255; inp.autocomplete = "off";
    inp.addEventListener("change", () => set(inp.value));
  }
  inp.disabled = !can;
  const l = el("label", null, f.label); l.append(inp);
  return l;
}

// game.aliases: rows of system -> other folders (comma separated)
function sfAliases(sec, f, v, can, set) {
  const box = el("div", "sf-aliases");
  box.append(el("span", "sf-label", f.label));
  const rows = Object.entries(v || {});
  const emit = () => {
    const out = {};
    for (const r of box.querySelectorAll(".sf-arow")) {
      const k = r.querySelector(".k").value.trim(), l = r.querySelector(".l").value.split(",").map((x) => x.trim()).filter(Boolean);
      if (k) out[k] = l;
    }
    set(out);
  };
  const row = (k, l) => {
    const r = el("div", "sf-arow");
    const a = el("input", "k"); a.value = k; a.placeholder = "system"; a.disabled = !can; a.autocomplete = "off";
    const b = el("input", "l"); b.value = l.join(", "); b.placeholder = "also look in: fbneo, mame"; b.disabled = !can; b.autocomplete = "off";
    const x = el("button", "ghost small-btn", "×"); x.type = "button"; x.title = "remove"; x.disabled = !can;
    a.addEventListener("change", emit); b.addEventListener("change", emit);
    x.addEventListener("click", () => { r.remove(); emit(); });
    r.append(a, el("span", "muted", "→"), b, x);
    return r;
  };
  for (const [k, l] of rows) box.append(row(k, l));
  const add = el("button", "ghost small-btn", "+ alias"); add.type = "button"; add.disabled = !can;
  add.addEventListener("click", () => { box.insertBefore(row("", []), add); });
  box.append(add);
  return box;
}

function sfRender() {
  if (!SF.forms) return;
  const can = session.logged_in, active = document.activeElement;
  if (active && active.closest("#sfForms") && active.matches("input:not([type=checkbox]):not([type=color])")) return;   // typing
  const cards = SF.forms.map((form) => {
    const sec = form.section, draft = SF.draft[sec] || {};
    const det = el("details", "sf-sec"); det.open = !!SF.open[sec];
    det.addEventListener("toggle", () => { SF.open[sec] = det.open; });
    const changed = form.fields.filter((f) => f.page !== null).length;
    const sum = el("summary", null, form.title);
    if (changed) sum.append(el("span", "tag", `${changed} changed on the page`));
    det.append(sum, el("p", "muted small", form.help));
    for (const f of form.fields) {
      if (f.own_ui) {   // edited elsewhere on the page (game.default/defaults: Art card, Defaults)
        if (f.key === "default") det.append(el("p", "muted small", "Games with no marquee: set on the Art card, Defaults tab."));
        continue;
      }
      const row = el("div", "sf-row");
      row.append(sfInput(sec, f, can));
      const notes = [];
      if (f.help) notes.push(f.help);
      const pageNow = f.key in draft ? draft[f.key] !== null : f.page !== null;
      if (pageNow) notes.push(`config.toml: ${sfShow(f.base)}`);
      const n = el("p", "muted small"); n.textContent = notes.join(" · ");
      if (pageNow) {
        const back = el("button", "ghost small-btn", "use config.toml"); back.type = "button"; back.disabled = !can;
        back.addEventListener("click", () => { (SF.draft[sec] = SF.draft[sec] || {})[f.key] = null; sfRender(); });
        n.append(" ", back);
      }
      if (f.restart) n.append(el("span", "warn", " restart needed"));
      row.append(n);
      det.append(row);
    }
    const dirty = Object.keys(draft).length > 0;
    const bar = el("div", "row end");
    const undo = el("button", "ghost", "Undo"); undo.type = "button"; undo.disabled = !dirty;
    undo.addEventListener("click", () => { delete SF.draft[sec]; sfRender(); });
    const save = el("button", "act", `Save ${form.title.toLowerCase()}`); save.type = "button"; save.disabled = !can || !dirty;
    save.addEventListener("click", () => sfSave(form));
    bar.append(undo, save);
    det.append(bar);
    return det;
  });
  $("#sfForms").replaceChildren(...cards);
}

async function sfSave(form) {
  const sec = form.section, draft = SF.draft[sec] || {}, body = {};
  for (const f of form.fields) {
    if (!(f.key in draft)) continue;
    const v = draft[f.key];
    // back to config.toml when asked, or when the new value IS config.toml's (no point keeping a copy)
    body[f.key] = v === null || (sfSame(v, f.base) && f.type !== "aliases") ? null : v;
    if (f.type === "aliases" && v !== null) {   // keep only systems that differ from config.toml
      const out = {};
      for (const [k, l] of Object.entries(v)) if (!sfSame(l, (f.base || {})[k])) out[k] = l;
      for (const k of Object.keys(f.base || {})) if (!(k in v)) out[k] = [];
      body[f.key] = Object.keys(out).length ? out : null;
    }
  }
  try {
    const r = await api("PUT", `/v1/settings/form/${sec}`, body);
    delete SF.draft[sec];
    toast(r.restart ? `${form.title} saved: restart Mara Key for ${r.restart.join(", ")} (sudo systemctl restart mara-key)` : `${form.title} saved`, !!r.restart);
    setTimeout(sfLoad, 700);
    if (typeof loadSettings === "function") setTimeout(loadSettings, 700);
  } catch (e) { toast(e.message, true); }
}

async function sfLoad() {
  try { const r = await api("GET", "/v1/settings/forms"); SF.forms = r.forms; SF.alerts = r.alerts; } catch (e) { return; }
  sfRender();
  ssLoad();
}

// -- Start over: Reset to defaults + snapshots (POST /v1/settings/reset-defaults, /v1/settings/restore) -------------
const SS = { data: null };

async function ssLoad() {
  try { SS.data = await api("GET", "/v1/settings/snapshots"); } catch (e) { return; }
  ssRender();
}

function ssReloadSoon(msg) {   // most of the page shows the old setup: start it fresh once the box has reloaded
  toast(msg);
  setTimeout(() => location.reload(), 1500);
}

function ssRender() {
  const box = $("#ssBox"), s = SS.data, can = session && session.logged_in;
  if (!box || !s) return;
  const parts = [el("h3", "sub", "Start over")];
  parts.push(el("p", s.defaults_mode ? "ss-now def" : "ss-now",
    !s.defaults_mode ? "Now: your setup (config.toml + the changes made on this page)."
      : s.own_art ? "Now: Mara Key's defaults (the stock look, our default art first). Your own setup is in the snapshots below."
        : "Now: Mara Key's defaults with ONLY its own art (a fresh install's look; your art is hidden, not deleted). Your own setup is in the snapshots below."));
  parts.push(el("p", "muted small", "Reset to defaults saves a snapshot of this page's settings first, then shows the stock "
    + "look: the island idle scene, the stock overlays, widgets and presets, and our default art ahead of your files with "
    + "the same name (your game marquees still show). Kept as they are: " + s.keep.join(", ")
    + ". config.toml is never changed. Restore puts any snapshot back (and saves one of what it replaces)."));
  const row = el("div", "row");
  const hide = el("input"); hide.type = "checkbox"; hide.id = "ssHide"; hide.checked = s.defaults_mode && !s.own_art; hide.disabled = !can;
  const hideL = el("label", "toggle"); hideL.append(hide, " hide my own art too (game marquees, scenes, uploads: only Mara Key's art shows)");
  const reset = el("button", "act", s.defaults_mode ? "Reset to defaults again" : "Reset to defaults");
  reset.type = "button"; reset.disabled = !can;
  reset.addEventListener("click", async () => {
    if (!confirm("Switch to Mara Key's defaults? Your page settings are saved as a snapshot first; Restore brings them back.")) return;
    try { await api("POST", "/v1/settings/reset-defaults", { own_art: !hide.checked }); ssReloadSoon("Reset to defaults"); }
    catch (e) { toast(e.message, true); }
  });
  row.append(hideL, reset);
  parts.push(row);
  if (s.snapshots.length) {
    parts.push(el("h4", "wg-group", "Snapshots"));
    const ul = el("ul", "ss-list");
    for (const n of s.snapshots) {
      const li = el("li");
      const txt = el("div", "grow");
      const what = !n.ok ? "can't be read" : n.defaults ? "defaults" + (n.own_art ? "" : ", own art hidden") + (n.sections.length ? " + " + n.sections.join(", ") : "")
        : n.sections.length ? "your setup: " + n.sections.join(", ") : "your setup: config.toml alone";
      txt.append(el("b", null, n.time), el("br"), el("span", "muted small", `${n.why || "snapshot"} · ${what}`));
      const b = el("button", "act ghost small-btn", "Restore"); b.type = "button"; b.disabled = !can || !n.ok;
      b.addEventListener("click", async () => {
        if (!confirm(`Restore the settings saved ${n.time}? What is set now is saved as a snapshot first.`)) return;
        try { await api("POST", "/v1/settings/restore", { name: n.name }); ssReloadSoon("Restored " + n.time); }
        catch (e) { toast(e.message, true); }
      });
      li.append(txt, b);
      ul.append(li);
    }
    parts.push(ul);
  }
  box.replaceChildren(...parts);
}

sfLoad();
