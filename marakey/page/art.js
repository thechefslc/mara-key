// Mara Key web page: the Art card: upload pictures/videos into the upload folder (art.uploads), rename/delete
// uploads, see every art file, and the games that had no marquee of their own. Hand-placed art is read-only here.
// Uses api/act/toast/el/session/lib/loadLibrary from app.js. Spec: docs/WEB.md "Art", API: docs/API.md "Art".
"use strict";
const AR = { data: null, missing: [], tab: "scenes", filter: "", limit: 150, file: null, renaming: null };
const AR_TABS = [["scenes", "Scenes"], ["alerts", "Alerts"], ["games", "Game marquees"], ["missing", "Missing"], ["defaults", "Defaults"]];
AR.defaults = null;   // GET /v1/art/defaults

// what a game with no marquee shows: the choices, as select options
function arShowOptions(withSame) {
  const D = AR.defaults, o = [];
  if (withSame) o.push(["", "same as all games"]);
  o.push(["system", "system marquee (its name on an island)"], ["idle", "the idle screen"]);
  for (const s of D.scenes) o.push(["scene:" + s, "scene: " + s]);
  for (const w of D.widgets) o.push(["widget:" + w, "widget: " + w]);
  return o;
}
function arShowText(v) {
  return !v || v === "idle" ? "the idle screen" : v === "system" ? "the system marquee" : v.replace(":", " ");
}
function arSelect(opts, value, can, onChange) {
  const s = el("select");
  const list = opts.some(([v]) => v === (value || "")) ? opts : [...opts, [value, value + " (missing)"]];
  s.replaceChildren(...list.map(([v, t]) => { const x = el("option", null, t); x.value = v; return x; }));
  s.value = value || ""; s.disabled = !can;
  s.addEventListener("change", () => onChange(s.value));
  return s;
}
async function arSaveGame(body, label) {
  try { await api("PUT", "/v1/settings/form/game", body); toast(label); setTimeout(arLoad, 800); }
  catch (e) { toast(e.message, true); }
}
function arTest(system) {
  act(`Testing ${system}: a game with no marquee`, "POST", "/v1/game/start", { system, rom: "~no-marquee-test~", test: true });
}
function arDefaultsRows(can, off, q) {
  const D = AR.defaults;
  if (!D) return [el("li", "muted small", "Loading…")];
  const top = el("li", "ar-def-top");
  const lab = el("span", "name");
  lab.append(el("b", null, "A game with no marquee of its own shows"),
             el("small", null, "unless its system has a pick below, or its own _default picture"));
  top.append(lab, arSelect(arShowOptions(false), D.default, can, (v) => arSaveGame({ default: v }, "Saved: games with no marquee show " + arShowText(v))));
  const rows = [top];
  const add = el("li", "ar-def-add");
  const inp = el("input"); inp.placeholder = "another system (its folder name, e.g. snes)"; inp.setAttribute("list", "arSystems");
  inp.disabled = !can; inp.autocomplete = "off"; inp.spellcheck = false;
  const addb = el("button", "ghost small-btn", "Test it"); addb.type = "button"; addb.disabled = !can;
  addb.addEventListener("click", () => { const s = inp.value.trim(); if (s) arTest(s); });
  add.append(inp, addb);
  for (const s of D.systems) {
    if (q && !`${s.id} ${s.name}`.toLowerCase().includes(q)) continue;
    const li = el("li");
    const name = el("span", "name");
    const uses = s.pick ? arShowText(s.pick) : s.picture ? "its own picture (_default)" : arShowText(D.default);
    name.append(el("b", null, s.name + (s.name.toLowerCase() !== s.id ? ` (${s.id})` : "")),
                el("small", null, `${s.kind}${s.sub ? " · " + s.sub : ""} · shows ${uses}`));
    const sel = arSelect(arShowOptions(true), s.pick || "", can, (v) => {
      const map = { ...(D.defaults_page || {}) };
      if (v) map[s.id] = v; else delete map[s.id];
      arSaveGame({ defaults: Object.keys(map).length ? map : null }, `Saved: ${s.id} shows ` + (v ? arShowText(v) : "the same as all games"));
    });
    sel.title = s.picture && !s.pick ? "It has its own _default picture; a pick here wins over it" : "";
    const pic = el("button", "ghost small-btn", s.picture ? "New picture" : "Picture"); pic.type = "button"; pic.disabled = off;
    pic.title = "upload a picture for this system's games with no marquee (" + s.id + "/_default)";
    pic.addEventListener("click", () => {
      $("#arKind").value = "game"; $("#arSystem").value = s.id; $("#arName").value = "_default"; $("#arName").dataset.auto = ""; arRender();
      $("#arPick").click();
    });
    const t = el("button", "act ghost small-btn", "Test"); t.type = "button"; t.disabled = !can;
    t.addEventListener("click", () => arTest(s.id));
    li.append(name, sel, pic, t);
    rows.push(li);
  }
  rows.push(add);
  return rows;
}

const arMB = (b) => b >= 1 << 30 ? `${(b / (1 << 30)).toFixed(1)} GB` : b >= 1 << 20 ? `${(b / (1 << 20)).toFixed(1)} MB`
  : `${Math.max(1, Math.round(b / 1024))} KB`;
const arStem = (f) => f.replace(/\.[^.]+$/, "").replace(/[\\/]/g, "_").replace(/^\.+/, "").slice(0, 120);
const arExt = (f) => (/\.([^.]+)$/.exec(f) || [, ""])[1].toLowerCase();

function arRender() {
  if (!AR.data) return;
  const can = session.logged_in, up = AR.data.uploads;
  // upload status line
  const st = $("#arUp");
  if (!up.enabled) st.textContent = "Uploads are off (art.uploads = \"\" in config.toml).";
  else if (!up.writable) st.replaceChildren(el("span", "warn", "Uploads can't be saved: "), `${up.folder}: ${up.fix}.`);
  else st.textContent = `Uploads go to ${up.folder} (up to ${up.max_mb} MB a file, ${up.free_mb != null ? arMB(up.free_mb * 1048576) : "?"} free).`
    + " Hand-placed art stays read-only here; an upload with the same name is used instead of it.";
  if (AR.data.own_art === false) st.replaceChildren(el("span", "warn", "Defaults mode with your own art hidden: "),
    "only Mara Key's art is in use and listed; uploads are kept but don't show until you Restore (Settings tab, Start over).");
  const off = !can || !up.enabled || !up.writable;
  for (const s of ["#arPick", "#arKind", "#arSystem", "#arName", "#arGo"]) $(s).disabled = off;
  $("#arDrop").classList.toggle("off", off);
  $("#arSysRow").hidden = $("#arKind").value !== "game";
  $("#arHolRow").hidden = $("#arKind").value === "game";
  $("#arHoliday").disabled = off;
  if (typeof HO !== "undefined" && HO.data) {   // holidays.js: built-in + your own holidays
    const sel = $("#arHoliday"), keep = sel.value;
    const want = ["", ...HO.data.holidays.map((h) => h.name)].join("|");
    if (sel.dataset.list !== want) {
      sel.replaceChildren(el("option", null, "no, all year"), ...HO.data.holidays.map((h) => {
        const o = el("option", null, h.title + (h.custom ? " (yours)" : "")); o.value = h.name; return o; }));
      sel.firstChild.value = ""; sel.value = keep; sel.dataset.list = want;
    }
  }
  $("#arGo").disabled = off || !AR.file;
  $("#arFile").textContent = AR.file ? `${AR.file.name} (${arMB(AR.file.size)})` : "Drop a picture or video here, or pick one";
  // tabs
  const counts = { scenes: 0, alerts: 0, games: 0, missing: AR.missing.length,
                   defaults: AR.defaults ? AR.defaults.systems.filter((s) => s.pick).length : 0 };
  for (const it of AR.data.items) counts[it.folder === "scenes" ? "scenes" : it.folder === "alerts" ? "alerts" : "games"]++;
  $("#arTabs").replaceChildren(...AR_TABS.map(([k, name]) => {
    const b = el("button", k === AR.tab ? "sel" : "", k === "defaults" ? name : `${name} ${counts[k]}`); b.type = "button";
    b.addEventListener("click", () => { AR.tab = k; AR.limit = 150; arRender(); });
    return b;
  }));
  // list
  const q = AR.filter.toLowerCase();
  let rows = [];
  if (AR.tab === "defaults") {
    rows = arDefaultsRows(can, off, q);
  } else if (AR.tab === "missing") {
    rows = AR.missing.filter((g) => !q || `${g.system}/${g.rom}`.toLowerCase().includes(q)).map((g) => arMissingRow(g, can, off));
    if (!AR.missing.length) rows = [el("li", "muted small", "No misses yet: every game asked for so far had its own marquee.")];
  } else {
    const items = AR.data.items.filter((it) => (AR.tab === "scenes" ? it.folder === "scenes" : AR.tab === "alerts"
      ? it.folder === "alerts" : it.folder !== "scenes" && it.folder !== "alerts") && (!q || it.rel.toLowerCase().includes(q)));
    items.sort((a, b) => (b.uploaded - a.uploaded) || a.rel.localeCompare(b.rel));
    rows = items.slice(0, AR.limit).map((it) => arItemRow(it, can));
    if (items.length > AR.limit) {
      const more = el("button", "ghost small-btn", `show ${Math.min(150, items.length - AR.limit)} more of ${items.length - AR.limit}`);
      more.type = "button"; more.addEventListener("click", () => { AR.limit += 150; arRender(); });
      const li = el("li"); li.append(more); rows.push(li);
    }
    if (!items.length) rows = [el("li", "muted small", q ? "Nothing matches." : "None yet.")];
  }
  $("#arClearMissing").hidden = AR.tab !== "missing" || !AR.missing.length;
  $("#arClearMissing").disabled = !can;
  const key = JSON.stringify([AR.data, AR.missing, AR.defaults, AR.tab, AR.filter, AR.limit, can, AR.renaming]);
  if (arRender.key !== key && !(document.activeElement && document.activeElement.closest("#arList input, #arList select"))) {
    arRender.key = key; $("#arList").replaceChildren(...rows);
  }
}

function arItemRow(it, can) {
  const li = el("li", it.hidden_by ? "hidden-by" : "");
  const name = el("span", "name");
  if (AR.renaming === it.rel) {
    const f = el("input"); f.value = it.folder === "scenes" || it.folder === "alerts" ? it.name : `${it.folder}/${it.name}`;
    f.title = "new name (for a game marquee: system/game)";
    const ok = el("button", "act small-btn", "Save"); ok.type = "button";
    const no = el("button", "ghost small-btn", "Cancel"); no.type = "button";
    ok.addEventListener("click", async () => {
      const v = f.value.trim(), slash = v.indexOf("/");
      const body = slash > 0 ? { file: it.rel, folder: v.slice(0, slash), name: v.slice(slash + 1) } : { file: it.rel, name: v };
      try { await api("POST", "/v1/art/rename", body); toast("Renamed"); AR.renaming = null; arLoad(); loadLibrary(); }
      catch (e) { toast(e.message, true); }
    });
    no.addEventListener("click", () => { AR.renaming = null; arRender(); });
    name.append(f, ok, no);
    li.append(name);
    return li;
  }
  name.append(el("b", null, it.folder === "scenes" || it.folder === "alerts" ? it.name : `${it.folder} / ${it.name}`),
              el("small", null, `${it.file} · ${it.kind} · ${arMB(it.size)}` + (it.hidden_by ? ` · not used: ${it.hidden_by} replaces it` : "")));
  li.append(name, el("span", it.uploaded ? "tag up" : it.where === "default" ? "tag def" : "tag",
    it.uploaded ? "uploaded" : it.where === "default" ? "default art" : "art folder"));
  const show = el("button", "act ghost small-btn", "Show"); show.type = "button"; show.disabled = !can || !!it.hidden_by;
  show.addEventListener("click", () => {
    if (it.folder === "scenes") act(`Playing ${it.name}`, "POST", "/v1/cue", { scene: it.name });
    else if (it.folder === "alerts") act(`Alert ${it.name} for 10 s`, "POST", "/v1/alert", { name: it.name, hold: 10 });
    else act(`Showing ${it.folder} / ${it.name}`, "POST", "/v1/game/start", { system: it.folder, rom: it.name });
  });
  li.append(show);
  if (it.uploaded) {
    const rn = el("button", "ghost small-btn", "Rename"); rn.type = "button"; rn.disabled = !can;
    rn.addEventListener("click", () => { AR.renaming = it.rel; arRender(); });
    const del = el("button", "ghost small-btn danger", "Delete"); del.type = "button"; del.disabled = !can;
    del.addEventListener("click", async () => {
      if (!confirm(`Delete the uploaded ${it.rel}?`)) return;
      try { await api("DELETE", "/v1/art/file?file=" + encodeURIComponent(it.rel)); toast("Deleted " + it.rel); arLoad(); loadLibrary(); }
      catch (e) { toast(e.message, true); }
    });
    li.append(rn, del);
  }
  return li;
}

function arMissingRow(g, can, off) {
  const li = el("li");
  const name = el("span", "name");
  const when = new Date(g.last * 1000);
  name.append(el("b", null, `${g.system} / ${g.rom}`),
              el("small", null, `asked ${g.count}× · last ${when.toLocaleDateString()} ${when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}`
                + ` · shows ${g.now === "system_default" ? "its system's picture" : arShowText(g.shows)}`));
  const upb = el("button", "act small-btn", "Upload"); upb.type = "button"; upb.disabled = off;
  upb.addEventListener("click", () => {
    $("#arKind").value = "game"; $("#arSystem").value = g.system; $("#arName").value = g.rom; arRender();
    $("#arPick").click();
  });
  const dis = el("button", "ghost small-btn", "Dismiss"); dis.type = "button"; dis.disabled = !can;
  dis.addEventListener("click", async () => {
    try { await api("DELETE", `/v1/art/missing?system=${encodeURIComponent(g.system)}&rom=${encodeURIComponent(g.rom)}`); arLoad(); }
    catch (e) { toast(e.message, true); }
  });
  li.append(name, upb, dis);
  return li;
}

function arSetFile(f) {
  AR.file = f || null;
  if (f && (!$("#arName").value || $("#arName").dataset.auto === "1")) {
    $("#arName").value = arStem(f.name); $("#arName").dataset.auto = "1";
  }
  arRender();
}

function arUpload(replace) {
  const f = AR.file, up = AR.data.uploads;
  if (!f) return;
  const ext = arExt(f.name), kind = $("#arKind").value, hol = kind === "game" ? "" : $("#arHoliday").value;
  let name = $("#arName").value.trim();
  if (hol && name && !name.includes("@")) name = `${name}@${hol}`;   // the holiday version of that scene/alert
  const folder = kind === "scene" ? "scenes" : kind === "alert" ? "alerts" : $("#arSystem").value.trim();
  if (!up.extensions.includes(ext)) { toast(`.${ext || "?"} files can't be shown: ${up.extensions.join(", ")}`, true); return; }
  if (f.size > up.max_mb * 1048576) { toast(`Too big: ${arMB(f.size)}, the limit is ${up.max_mb} MB (art.max_upload_mb)`, true); return; }
  if (!folder || !name) { toast(kind === "game" ? "Pick the system and the game's name (its ROM name, e.g. sf2)" : "Give it a name", true); return; }
  const q = new URLSearchParams({ folder, name, ext, replace: replace ? "1" : "0" });
  const x = new XMLHttpRequest();
  x.open("POST", "/v1/art/upload?" + q);
  x.setRequestHeader("X-Mara-Key", "page");
  x.setRequestHeader("Content-Type", "application/octet-stream");
  const bar = $("#arBar");
  bar.hidden = false; bar.value = 0; $("#arGo").disabled = true;
  x.upload.onprogress = (e) => { if (e.lengthComputable) bar.value = e.loaded / e.total; };
  x.onloadend = () => {
    bar.hidden = true;
    let r = null;
    try { r = JSON.parse(x.responseText); } catch (e) { r = null; }
    if (x.status === 201) {
      toast(`Uploaded ${r.rel}` + (r.replaced ? " (replaced)" : ""));
      AR.file = null; $("#arPick").value = ""; $("#arName").value = "";
      arLoad(); loadLibrary();
    } else if (x.status === 409 && r && /already uploaded/.test(r.error) && confirm(r.error.split(":")[0] + ": replace it?")) {
      arUpload(true); return;
    } else {
      toast((r && r.error) || (x.status ? `${x.status} ${x.statusText}` : "upload failed (network)"), true);
      if (x.status === 401) refreshSession();
    }
    arRender();
  };
  x.send(f);
}

async function arLoad() {
  try {
    const [a, m, dfl] = await Promise.all([api("GET", "/v1/art"), api("GET", "/v1/art/missing"), api("GET", "/v1/art/defaults")]);
    AR.data = a; AR.missing = m.games; AR.defaults = dfl;
  } catch (e) { return; }
  const dl = $("#arSystems"), systems = Object.keys(lib.systems || {});
  dl.replaceChildren(...systems.map((s) => { const o = el("option"); o.value = s; return o; }));
  arRender();
}

$("#arPick").addEventListener("change", () => arSetFile($("#arPick").files[0]));
$("#arKind").addEventListener("change", arRender);
$("#arName").addEventListener("input", () => { $("#arName").dataset.auto = ""; });
$("#arFilter").addEventListener("input", () => { AR.filter = $("#arFilter").value; AR.limit = 150; arRender(); });
$("#arGo").addEventListener("click", () => arUpload(false));
$("#arClearMissing").addEventListener("click", async () => {
  if (!confirm("Clear the whole missing list? Games show up again the next time they're asked for.")) return;
  try { await api("DELETE", "/v1/art/missing"); arLoad(); } catch (e) { toast(e.message, true); }
});
const arDrop = $("#arDrop");
arDrop.addEventListener("dragover", (e) => { e.preventDefault(); arDrop.classList.add("over"); });
arDrop.addEventListener("dragleave", () => arDrop.classList.remove("over"));
arDrop.addEventListener("drop", (e) => {
  e.preventDefault(); arDrop.classList.remove("over");
  if (!$("#arPick").disabled && e.dataTransfer.files.length) arSetFile(e.dataTransfer.files[0]);
});

arLoad();
setInterval(() => { if (!document.hidden) arLoad(); }, 30000);
