// Mara Key web page: the Marquee pack card: a folder of title-named marquees read in place; on/off, which systems,
// and every game we know a title for with the file it matched; fix a match by hand (pick a file, or none).
// Uses api/act/toast/el/session from app.js. API: GET /v1/pack, /v1/pack/search, /v1/pack/thumb.jpg,
// POST /v1/pack/rescan, PUT /v1/settings/pack (the whole table); imports: /v1/pack/import, /v1/pack/imported.
"use strict";
const PK = { data: null, tab: "check", filter: "", open: null, hits: [], thumbs: {}, limit: 150 };
const PK_TABS = [["check", "To check"], ["all", "All games"], ["none", "No match"], ["picked", "Picked by hand"]];
const PK_SURE = 0.95;   // auto matches under this are listed under "To check"

function pkFile(rel) { return rel ? rel.split("/").pop().replace(/\.[^.]+$/, "") : ""; }
function pkCheck(g) { return g.covered && (g.how === "auto" && g.score < PK_SURE || g.how === "no-match"); }

function pkTable(over) {   // the saved table + a change, as PUT /v1/settings/pack wants it
  const d = PK.data;
  return Object.assign({ on: d.on, systems: d.systems, min_score: d.min_score, matches: pkPicks() }, over || {});
}
function pkPicks() {
  const m = {};
  for (const g of PK.data.games) if (g.how === "picked" || g.how === "none") m[`${g.system}/${g.rom}`] = g.rel || "";
  return m;
}

async function pkSave(over, label) {
  try {
    await api("PUT", "/v1/settings/pack", pkTable(over));
    $("#pkErr").textContent = "";
    toast(label || "Pack saved");
    setTimeout(pkLoad, 700);
  } catch (e) { $("#pkErr").textContent = e.message; toast(e.message, true); }
}

function pkPick(g, rel) {   // rel: a file, "" = none, null = back to the automatic match
  const m = pkPicks(), key = `${g.system}/${g.rom}`;
  if (rel === null) delete m[key]; else m[key] = rel;
  PK.open = null;
  pkSave({ matches: m }, rel === null ? "Back to the automatic match" : rel ? "Picked " + pkFile(rel) : "No pack picture for it");
}

function pkThumb(rel) {
  const img = el("img", "pk-thumb");
  img.loading = "lazy"; img.alt = pkFile(rel);
  img.src = "/v1/pack/thumb.jpg?file=" + encodeURIComponent(rel);
  return img;
}

async function pkSearch(q, list) {
  try {
    const r = await api("GET", "/v1/pack/search?q=" + encodeURIComponent(q));
    PK.hits = r.files;
  } catch (e) { PK.hits = []; }
  list.replaceChildren(...PK.hits.map((rel) => {
    const li = el("li", "small", rel);
    li.title = "use this one";
    li.addEventListener("click", () => pkPick(PK.data.games.find((x) => `${x.system}/${x.rom}` === PK.open), rel));
    return li;
  }));
}

function pkRow(g, can) {
  const key = `${g.system}/${g.rom}`;
  const li = el("li", pkCheck(g) ? "check" : "");
  const name = el("span", "name", g.title || g.rom);
  const what = g.how === "picked" ? `picked: ${pkFile(g.rel)}` : g.how === "none" ? "picked: no pack picture"
    : g.how === "rom" ? `named by its rom: ${pkFile(g.rel)}`
    : g.how === "auto" ? `${pkFile(g.rel)} (${Math.round(g.score * 100)} % sure)`
    : g.how === "no-title" ? "no title yet (pick it once on the cabinet)"
    : g.suggest ? `no sure match · maybe ${pkFile(g.suggest)} (${Math.round(g.score * 100)} %)` : "no match in the pack";
  name.append(el("small", null, `${g.system}/${g.rom} · ${g.covered ? what : "system not using the pack"}`));
  const show = el("button", "act ghost small-btn", PK.thumbs[key] ? "Hide" : "Look");
  show.type = "button"; show.disabled = !(g.rel || g.suggest);
  show.addEventListener("click", () => { PK.thumbs[key] = !PK.thumbs[key]; pkRender(); });
  const test = el("button", "act ghost small-btn", "On the marquee");
  test.type = "button"; test.disabled = !can;
  test.addEventListener("click", () => act(`Showing ${g.title || g.rom}`, "POST", "/v1/game/start",
    { system: g.system, rom: g.rom, test: true }));
  const fix = el("button", "act small-btn", PK.open === key ? "Close" : "Change");
  fix.type = "button"; fix.disabled = !can;
  fix.addEventListener("click", () => { PK.open = PK.open === key ? null : key; pkRender(); });
  li.append(name, show, test);
  if (g.suggest && g.how === "no-match") {
    const use = el("button", "act small-btn", "Use it");
    use.type = "button"; use.disabled = !can; use.title = "pick " + pkFile(g.suggest);
    use.addEventListener("click", () => pkPick(g, g.suggest));
    li.append(use);
  }
  li.append(fix);
  const pic = g.rel || g.suggest;
  if (PK.thumbs[key] && pic) li.append(pkThumb(pic));
  if (PK.open === key) {
    const box = el("div", "pk-search");
    const q = el("input");
    q.type = "search"; q.placeholder = "search the pack"; q.value = g.title || g.rom;
    const hits = el("ul", "pk-hits");
    let t = null;
    q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => pkSearch(q.value, hits), 250); });
    const btns = el("div", "row");
    const none = el("button", "act ghost small-btn", "No pack picture");
    none.type = "button"; none.addEventListener("click", () => pkPick(g, ""));
    const auto = el("button", "act ghost small-btn", "Automatic match");
    auto.type = "button"; auto.disabled = !(g.how === "picked" || g.how === "none");
    auto.addEventListener("click", () => pkPick(g, null));
    btns.append(none, auto);
    box.append(q, hits, btns);
    li.append(box);
    pkSearch(q.value, hits);
    setTimeout(() => q.focus(), 0);
  }
  return li;
}

function pkRender() {
  const d = PK.data, can = session.logged_in;
  if (!d) return;
  $("#pkFolder").textContent = d.folder;
  const auto = d.games.filter((g) => g.how === "auto" || g.how === "rom" || g.how === "picked").length;
  $("#pkSummary").textContent = !d.found ? "folder not found" :
    `${d.on ? "on" : "off"} · ${d.files} files · ${auto} of ${d.games.length} games matched` + (d.error ? ` · ${d.error}` : "");
  if (document.activeElement !== $("#pkSystems")) $("#pkSystems").value = d.systems.join(", ");
  $("#pkOn").checked = d.on;
  for (const id of ["#pkOn", "#pkSystems", "#pkSave", "#pkRescan"]) $(id).disabled = !can;
  const count = { check: 0, all: d.games.length, none: 0, picked: 0 };
  for (const g of d.games) {
    if (pkCheck(g)) count.check++;
    if (g.how === "no-match" || g.how === "no-title") count.none++;
    if (g.how === "picked" || g.how === "none") count.picked++;
  }
  $("#pkTabs").replaceChildren(...PK_TABS.map(([k, t]) => {
    const b = el("button", PK.tab === k ? "sel" : "", `${t} ${count[k]}`);
    b.type = "button";
    b.addEventListener("click", () => { PK.tab = k; PK.open = null; pkRender(); });
    return b;
  }));
  if (document.activeElement && document.activeElement.closest("#pkList .pk-search")) return;   // don't fight typing
  const f = PK.filter.toLowerCase();
  const rows = d.games.filter((g) => (PK.tab === "all" || PK.tab === "check" && pkCheck(g)
      || PK.tab === "none" && (g.how === "no-match" || g.how === "no-title")
      || PK.tab === "picked" && (g.how === "picked" || g.how === "none"))
    && (!f || `${g.title} ${g.system}/${g.rom} ${g.rel || ""}`.toLowerCase().includes(f)));
  const items = rows.slice(0, PK.limit).map((g) => pkRow(g, can));
  if (!rows.length) items.push(el("li", "muted small", d.games.length ? "Nothing here." :
    "No games yet: pick a few games on the cabinet (the hook sends their titles), then come back."));
  if (rows.length > PK.limit) items.push(el("li", "muted small", `… ${rows.length - PK.limit} more (use the filter)`));
  $("#pkList").replaceChildren(...items);
}

async function pkLoad() {
  if (document.hidden) return;
  try { PK.data = await api("GET", "/v1/pack"); } catch (e) { return; }
  pkRender();
}

$("#pkFilter").addEventListener("input", () => { PK.filter = $("#pkFilter").value; pkRender(); });
$("#pkOn").addEventListener("change", () => pkSave({ on: $("#pkOn").checked }, $("#pkOn").checked ? "Pack on" : "Pack off"));
$("#pkForm").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const systems = $("#pkSystems").value.split(/[\s,]+/).filter(Boolean);
  pkSave({ on: $("#pkOn").checked, systems });
});
$("#pkRescan").addEventListener("click", async () => {
  try { const r = await api("POST", "/v1/pack/rescan"); toast(`Rescanned: ${r.files} files`); pkLoad(); }
  catch (e) { toast(e.message, true); }
});

// -- import from a download link: GET/POST/DELETE /v1/pack/import, DELETE /v1/pack/imported --------------
const PKI = { st: null, timer: null };
const PKI_BUSY = ["starting", "looking", "downloading", "unpacking"];
function pkMB(b) { return b == null ? "?" : (b / 1048576).toFixed(b < 10485760 ? 1 : 0); }
function pkiFile(url) { try { return decodeURIComponent(new URL(url).pathname.split("/").pop()) || url; } catch (e) { return url; } }

function pkiRender() {
  const st = PKI.st, box = $("#pkImp");
  box.hidden = !st || !session.logged_in;
  if (box.hidden) return;
  const busy = PKI_BUSY.includes(st.state);
  $("#pkImpGo").disabled = busy || !st.on;
  $("#pkImpUrl").disabled = busy || !st.on;
  $("#pkImpCancel").hidden = !busy;
  const name = pkiFile(st.url || "");
  const line = !st.on ? "Imports are off on this box (pack.import_max_gb = 0 in config.toml)."
    : st.state === "starting" ? `Starting ${name} …`
    : st.state === "looking" ? `Looking up ${st.what} …`
    : st.state === "downloading" ? `Downloading ${name}: ${pkMB(st.done)} of ${pkMB(st.total)} MB` +
        (st.total ? ` (${Math.floor(100 * st.done / st.total)} %)` : "") + (st.mbps ? ` · ${st.mbps} MB/s` : "")
    : st.state === "unpacking" ? `Unpacking ${name}: ${st.done || 0} of ${st.total} entries …`
    : st.state === "done" ? `Imported ${st.files} files into ${st.name}` + (st.skipped ? ` (${st.skipped} other files skipped)` : "")
    : st.state === "failed" ? `Import failed: ${st.error}`
    : st.state === "cancelled" ? "Import cancelled."
    : st.state === "choose" ? st.what : "";
  const p = $("#pkImpState");
  p.textContent = line;
  p.className = "small " + (st.state === "failed" ? "err" : "muted");
  $("#pkImpChoices").replaceChildren(...(st.state === "choose" ? st.choices : []).map((c) => {
    const li = el("li");
    li.append(el("span", "name", c.name), el("span", "muted small", `${c.mb} MB`));
    const go = el("button", "act small-btn", "Import");
    go.type = "button"; go.disabled = busy;
    go.addEventListener("click", () => pkiStart(c.url));
    li.append(go);
    return li;
  }));
  $("#pkImported").replaceChildren(...st.imported.map((x) => {
    const li = el("li");
    const n = el("span", "name", x.name);
    n.append(el("small", null, `imported · ${x.files} files · ${x.mb} MB`));
    const del = el("button", "act ghost small-btn", "Delete");
    del.type = "button"; del.disabled = busy;
    del.addEventListener("click", async () => {
      if (!confirm(`Delete the imported folder "${x.name}" (${x.files} files)?`)) return;
      try { await api("DELETE", "/v1/pack/imported?name=" + encodeURIComponent(x.name)); toast("Deleted " + x.name); }
      catch (e) { toast(e.message, true); }
      pkiLoad(); pkLoad();
    });
    li.append(n, del);
    return li;
  }));
}

async function pkiLoad() {
  clearTimeout(PKI.timer);
  if (document.hidden) { PKI.timer = setTimeout(pkiLoad, 20000); return; }
  if (!session.logged_in) { PKI.st = null; pkiRender(); return; }
  const was = PKI.st && PKI_BUSY.includes(PKI.st.state);
  try { PKI.st = await api("GET", "/v1/pack/import"); } catch (e) { PKI.st = null; }
  pkiRender();
  const busy = PKI.st && PKI_BUSY.includes(PKI.st.state);
  clearTimeout(PKI.timer);
  PKI.timer = setTimeout(pkiLoad, busy ? 1500 : 20000);
  if (was && !busy) pkLoad();   // finished: the file counts changed
}

async function pkiStart(url) {
  try {
    PKI.st = await api("POST", "/v1/pack/import", { url });
    $("#pkImpUrl").value = "";
    toast("Import started");
  } catch (e) { toast(e.message, true); }
  pkiLoad();
}

$("#pkImpForm").addEventListener("submit", (ev) => { ev.preventDefault(); pkiStart($("#pkImpUrl").value.trim()); });
$("#pkImpCancel").addEventListener("click", async () => {
  try { await api("DELETE", "/v1/pack/import"); toast("Cancelling …"); } catch (e) { toast(e.message, true); }
  pkiLoad();
});

(async function pkStart() {
  await pkLoad();
  setInterval(pkLoad, 1000 * 20);
  pkiLoad();
})();
