// Mara Key web page: the Widgets card (list, editor, preview) and the idle Rotation.
// Uses api/act/toast/el/session/status from app.js. API: docs/API.md "Widgets".
"use strict";
const WG = { data: null, draft: null, editing: null, rot: null, rotDirty: false, designs: null, weatherOn: false,
             gallery: false, live: false, open: new Set() };
const WG_CLOCKS = [["%H:%M", "24 h  13:05"], ["%-I:%M %p", "12 h  1:05 PM"], ["%H:%M:%S", "with seconds"],
  ["%A %-d %B", "Monday 14 December"], ["%a %-d %b", "Mon 14 Dec"], ["%A", "Monday"], ["%-d %B %Y", "14 December 2030"]];
const WG_FIELDS = { now: "{icon} {temp} {cond} {hi} {lo} {unit}", daily: "{day} {dayname} {date} {month} {icon} {cond} {hi} {lo}",
  hourly: "{time} {icon} {cond} {temp}" };
const WG_NEW = {
  clock: () => ({ clock: "%H:%M", size: 160, pos: "center", color: "#F3EAD3", shadow: "#000000@0.45" }),
  date: () => ({ clock: "%A %-d %B", size: 54, pos: "bottom", color: "#CDB8F0", shadow: "#000000@0.45" }),
  now: () => ({ forecast: "now", entry: "{icon} {temp}°", size: 120, pos: "center", color: "#F3EAD3", shadow: "#000000@0.45" }),
  day: () => ({ forecast: "daily", entry: "{day} {icon} {hi}°/{lo}°", start: 0, count: 3, sep: "   ", size: 48, pos: "center", color: "#F3EAD3" }),
  hour: () => ({ forecast: "hourly", entry: "{time} {icon} {temp}°", start: 0, count: 4, step: 3, sep: "   ", hour_format: "%H:%M", size: 44, pos: "center", color: "#F3EAD3" }),
  text: () => ({ text: "Ahoy!", size: 80, pos: "center", color: "#F3EAD3", shadow: "#000000@0.45" }),
  countdown: () => ({ countdown: "timer", template: "Back in {left}", end_text: "Back!", end_hold: 30, size: 120, pos: "center", color: "#F3EAD3", shadow: "#000000@0.45" }),
};
const WG_POS = ["top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right"];
const WG_KINDS = { clock: "clock", file: "fed text", countdown: "countdown", text: "text" };

async function wgLoad() {
  try { WG.data = await api("GET", "/v1/widgets"); } catch (e) { return; }
  if (!WG.designs) {
    try { const r = await api("GET", "/v1/widgets/designs"); WG.designs = r.designs; WG.weatherOn = r.weather_on; } catch (e) { /* later */ }
  }
  if (!WG.rotDirty) WG.rot = (WG.data.idle.rotation || []).map((x) => ({ ...x }));
  wgRender();
}

function wgItemsText(w) {
  const n = (w.items || []).length;
  return n ? ` + ${n} item${n > 1 ? "s" : ""}` : "";
}

function wgBgText(w) {
  if (w.background === "color") return w.gradient ? `${w.color} to ${w.gradient} (${w.direction})` : w.color;
  if (w.background === "scene") return "scene " + w.scene;
  return `${w.scenes.length} scenes` + (w.shuffle ? ", shuffled" : "");
}

function wgOpt(v, label) { const o = el("option", null, label == null ? v : label); o.value = v; return o; }

function wgBtn(text, cls, fn, enabled) {
  const b = el("button", cls, text); b.type = "button"; b.disabled = !enabled;
  b.addEventListener("click", fn); return b;
}

function wgRender() {
  const d = WG.data, can = session.logged_in;
  if (!d) return;
  const idle = status ? status.layers.idle : {};
  const list = d.widgets.map((w) => {
    const li = el("li", idle.widget === w.name ? "idle" : "");
    const head = el("div", "wg-name");
    head.append(el("span", "name", w.name), el("span", "muted small", " " + wgBgText(w)));
    if (w.overlays.length) head.append(el("span", "muted small", " + " + w.overlays.join(", ")));
    if ((w.items || []).length) head.append(el("span", "muted small", wgItemsText(w)));
    if (w.design) head.append(el("span", "tag ghost-tag", "from " + w.design));
    if (idle.widget === w.name) head.append(el("span", "tag", "on idle"));
    if (w.source === "config.toml") head.append(el("span", "tag ghost-tag", "config.toml"));
    li.append(head);
    const btns = el("div", "wg-btns");
    btns.append(
      wgBtn("Play", "act small-btn", () => act(`Playing ${w.name}`, "POST", "/v1/cue", { widget: w.name, loop: true }), can),
      wgBtn("Set as idle", "act ghost small-btn", async () => {
        await act(`Idle: ${w.name} (saved)`, "PUT", "/v1/settings/idle", { widget: w.name }); WG.rotDirty = false;
        setTimeout(wgLoad, 400); if (typeof loadSettings === "function") loadSettings();
      }, can),
      wgBtn("Edit", "act ghost small-btn", () => wgEdit(w), can));
    if (w.source === "page") btns.append(wgBtn("Delete", "act ghost small-btn", async () => {
      if (!confirm(`Delete widget ${w.name}?`)) return;
      await act(`Deleted ${w.name}`, "DELETE", "/v1/settings/widgets/" + encodeURIComponent(w.name)); setTimeout(wgLoad, 400);
    }, can));
    li.append(btns);
    return li;
  });
  $("#wgList").replaceChildren(...(list.length ? list : [el("li", "muted small", "No widgets yet. Make one with New widget.")]));
  $("#wgNew").disabled = !can;
  wgRenderGallery();
  wgRenderEditor();
  wgRenderRotation();
}

// -- designs gallery ---------------------------------------------------------------------------------------------------
function wgPreview(widget, name) {
  return act("Previewing (not saved; goes away in 10 min)", "POST", "/v1/widgets/preview", { name: name || "preview", widget });
}

function wgFreeName(base) {
  const taken = new Set(WG.data.widgets.map((w) => w.name));
  if (!taken.has(base)) return base;
  for (let i = 2; ; i++) if (!taken.has(`${base}-${i}`)) return `${base}-${i}`;
}

function wgRenderGallery() {
  const box = $("#wgGallery"), can = session.logged_in;
  box.hidden = !WG.gallery;
  if (!WG.gallery || !WG.designs) return;
  const parts = [el("h3", "sub", "Start from a design")];
  parts.push(el("p", "muted small", "Preview shows it on the marquee as it would look; Use opens it in the editor, where you can change anything before saving."
    + (WG.weatherOn ? "" : " Weather designs need the built-in weather ([weather] in config.toml); without it they stay empty.")));
  const groups = {};
  for (const d of WG.designs) (groups[d.group_title] = groups[d.group_title] || []).push(d);
  for (const [title, list] of Object.entries(groups)) {
    parts.push(el("h4", "wg-group", title));
    const ul = el("ul", "wg-designs");
    for (const d of list) {
      const li = el("li");
      const txt = el("div", "grow");
      txt.append(el("b", null, d.title), el("br"), el("span", "muted small", d.about));
      if (d.scene_missing) txt.append(el("br"), el("span", "small err", `needs the scene ${d.needs_scene} (default art; put it in scenes/ or pick another background in the editor)`));
      li.append(txt, wgBtn("Preview", "act ghost small-btn", () => wgPreview(d.widget, d.name), can),
        wgBtn("Use", "act small-btn", () => { WG.gallery = false; wgEdit({ ...d.widget, name: wgFreeName(d.name), background: d.widget.scene ? "scene" : "color", overlays: [] }, true); }, can));
      ul.append(li);
    }
    parts.push(ul);
  }
  const end = el("div", "row end");
  end.append(wgBtn("Close", "ghost", () => { WG.gallery = false; wgRenderGallery(); }, true),
    wgBtn("Start blank", "act ghost", () => { WG.gallery = false; wgEdit(null); }, can));
  parts.push(end);
  box.replaceChildren(...parts);
}

// -- editor ------------------------------------------------------------------------------------------------------------
function wgEdit(w, fromDesign) {
  WG.editing = w && !fromDesign ? w.name : null;
  WG.open = new Set();
  WG.sel = null; WG.texts = null; WG.textsKey = "";
  wgRenderGallery();
  WG.draft = w ? {
    name: w.name, bg: w.background === "color" ? (w.gradient ? "gradient" : "color") : w.background,
    color: w.color || "#2B1B3D", gradient: w.gradient || "#5B3A8C", direction: w.direction || "horizontal",
    scene: w.scene || (WG.data.scenes[0] || ""), scenes: [...(w.scenes || [])], shuffle: !!w.shuffle, still_s: w.still_s || 10,
    overlays: [...w.overlays], place: JSON.parse(JSON.stringify(w.place || {})),
    items: JSON.parse(JSON.stringify(w.items || [])), design: w.design || "",
  } : {
    name: "", bg: "color", color: "#2B1B3D", gradient: "#5B3A8C", direction: "horizontal",
    scene: WG.data.scenes[0] || "", scenes: [], shuffle: false, still_s: 10, overlays: [], place: {}, items: [], design: "",
  };
  wgRenderEditor();
  $("#wgEditor").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function wgTable() {
  const d = WG.draft, t = {};
  if (d.bg === "color" || d.bg === "gradient") {
    t.color = d.color.toUpperCase();
    if (d.bg === "gradient") { t.gradient = d.gradient.toUpperCase(); t.direction = d.direction; }
  } else if (d.bg === "scene") t.scene = d.scene;
  else { t.scenes = d.scenes; t.shuffle = d.shuffle; t.still_s = Number(d.still_s) || 10; }
  t.overlays = d.overlays;
  const place = {};
  for (const id of d.overlays) {
    const p = d.place[id];
    if (p && Object.keys(p).length) place[id] = p;
  }
  t.place = place;
  t.items = d.items;
  if (d.design) t.design = d.design;
  return t;
}

// one of the widget's own items: what it shows + where + how big
function wgItemRow(it, i, d, redraw) {
  const li = el("li", "wg-item" + (WG.sel === "item:" + i ? " sel" : ""));
  li.dataset.key = "item:" + i;
  const kind = it.clock !== undefined ? "clock" : it.forecast ? "forecast" : it.countdown ? "countdown" : "text";
  const set = (k, v) => { if (v === "" || v == null) delete it[k]; else it[k] = v; };
  const det = el("details", "wg-item-det");
  det.open = WG.open.has(i);
  det.addEventListener("toggle", () => { if (det.open) WG.open.add(i); else WG.open.delete(i); });
  const head = el("summary", "wg-item-head");
  const label = kind === "clock" ? "Clock" : kind === "forecast" ? { now: "Weather now", daily: "Forecast: days", hourly: "Forecast: hours" }[it.forecast] : kind === "countdown" ? "Countdown" : "Text";
  const shows = kind === "clock" ? it.clock : kind === "text" ? it.text : kind === "countdown" ? it.countdown
    : (it.entry || "") + (it.forecast === "daily" ? ` · day ${it.start || 0}` : it.forecast === "hourly" ? ` · +${it.start || 0} h` : "");
  head.append(el("b", null, `${i + 1}. ${label}`), el("span", "muted small wg-sum", ` ${shows} · ${it.pos || "x/y"} · ${it.size || 40} px`),
    el("span", "grow"),
    wgBtn("↑", "ghost small-btn", () => { WG.open.clear(); [d.items[i - 1], d.items[i]] = [d.items[i], d.items[i - 1]]; redraw(); }, i > 0),
    wgBtn("↓", "ghost small-btn", () => { WG.open.clear(); [d.items[i + 1], d.items[i]] = [d.items[i], d.items[i + 1]]; redraw(); }, i < d.items.length - 1),
    wgBtn("Copy", "ghost small-btn", () => { WG.open.clear(); d.items.splice(i + 1, 0, JSON.parse(JSON.stringify(it))); redraw(); }, d.items.length < 40),
    wgBtn("✕", "ghost small-btn", () => { WG.open.clear(); d.items.splice(i, 1); redraw(); }, true));
  det.append(head);
  li.append(det);
  const what = el("div", "row");
  if (kind === "clock") {
    const known = WG_CLOCKS.some((c) => c[0] === it.clock);
    const custom = wgInput("text", it.clock, (v) => set("clock", v), { maxlength: 64, spellcheck: "false" });
    what.append(wgField("Shows", wgSelect([...WG_CLOCKS, ["", "custom…"]], known ? it.clock : "", (v) => { if (v) { it.clock = v; redraw(); } })),
      wgField("Format (strftime)", custom));
  } else if (kind === "text") {
    what.append(wgField("Text", wgInput("text", it.text, (v) => set("text", v), { maxlength: 120 })));
  } else if (kind === "countdown") {
    const timer = it.countdown === "timer";
    what.append(wgField("Counts", wgSelect([["timer", "a timer (start it on the Time card)"], ["date", "to a date"]], timer ? "timer" : "date",
      (v) => { it.countdown = v === "timer" ? "timer" : "12-25 00:00"; redraw(); })));
    if (!timer) what.append(wgField("To (YYYY-MM-DD HH:MM, or MM-DD HH:MM = every year)", wgInput("text", it.countdown, (v) => set("countdown", v), { spellcheck: "false" })));
    what.append(wgField("Text ({left} = time left)", wgInput("text", it.template || "{left}", (v) => set("template", v), { maxlength: 120 })),
      wgField("Time left looks like", wgSelect([["auto", "auto (18 d 4 h, 2:14:05, 4:05)"], ["hms", "h:mm:ss"], ["dhm", "d h m"], ["days", "days"]], it.style || "auto", (v) => set("style", v))),
      wgField("At zero shows", wgInput("text", it.end_text || "", (v) => set("end_text", v), { maxlength: 120 })),
      wgField("for (s)", wgInput("number", it.end_hold ?? 10, (v) => set("end_hold", Number(v)), { min: 0, max: 86400, inputmode: "numeric" })));
    what.append(el("p", "muted small wg-help", "Each countdown widget item is its own countdown: Start / Reset / Stop are on the Time card once the widget is saved."));
  } else {
    what.append(wgField("Kind", wgSelect([["now", "weather now"], ["daily", "days"], ["hourly", "hours"]], it.forecast,
      (v) => { it.forecast = v; delete it.entry; redraw(); })));
    what.append(wgField("Each entry", wgInput("text", it.entry || "", (v) => set("entry", v), { maxlength: 120, spellcheck: "false" })));
    if (it.forecast !== "now") {
      what.append(
        wgField(it.forecast === "daily" ? "From day (0 = today)" : "From hour (0 = next)", wgInput("number", it.start || 0, (v) => set("start", Number(v)), { min: 0, max: 240, inputmode: "numeric" })),
        wgField("How many", wgInput("number", it.count || 1, (v) => set("count", Number(v)), { min: 1, max: 24, inputmode: "numeric" })));
      if (it.forecast === "hourly") what.append(
        wgField("Every (h)", wgInput("number", it.step || 1, (v) => set("step", Number(v)), { min: 1, max: 24, inputmode: "numeric" })),
        wgField("Hour looks like", wgSelect([["%H:%M", "13:00"], ["%H", "13"], ["%-I %p", "1 PM"]], it.hour_format || "%H:%M", (v) => set("hour_format", v))));
      what.append(wgField("Between", wgSelect([["   ", "side by side"], ["\n", "one under the other"], ["  ·  ", "dots"]], it.sep ?? "   ", (v) => set("sep", v))));
    }
    what.append(el("p", "muted small wg-help", "Fields: " + WG_FIELDS[it.forecast]));
  }
  det.append(what);
  const look = el("div", "row");
  const custom = !it.pos;
  look.append(wgField("Spot", wgSelect([...WG_POS.map((x) => [x, x]), ["", "custom x / y"]], it.pos || "", (v) => {
    if (v) { it.pos = v; delete it.x; delete it.y; } else { delete it.pos; it.x = it.x || "(w-tw)/2"; it.y = it.y || "(h-th)/2"; }
    redraw();
  })));
  if (custom) look.append(wgField("x", wgInput("text", String(it.x ?? "0"), (v) => set("x", /^-?\d+$/.test(v) ? Number(v) : v), { spellcheck: "false" })),
    wgField("y", wgInput("text", String(it.y ?? "0"), (v) => set("y", /^-?\d+$/.test(v) ? Number(v) : v), { spellcheck: "false" })));
  look.append(wgField("Size", wgInput("number", it.size || 40, (v) => set("size", Number(v)), { min: 4, max: 400, inputmode: "numeric" })),
    wgField("Colour", wgInput("color", (it.color || "#FFFFFF").slice(0, 7), (v) => set("color", v.toUpperCase()))),
    wgField("Lines", wgSelect([["", "left"], ["center", "centred"], ["right", "right"]], it.text_align || "", (v) => set("text_align", v))));
  const sh = el("label", "toggle"); sh.append(wgInput("checkbox", !!it.shadow, (v) => set("shadow", v ? "#000000@0.45" : "")), " shadow");
  look.append(sh);
  det.append(look);
  return li;
}

// -- drag stage: the widget drawn on the page, a box per item / ticked overlay to drag + resize ----------------------
// Box texts come from the server (POST /v1/widgets/texts: the real clock, forecast, countdown text now); places are
// worked out here with the same rules as the server (anchor/evalExpr/align from editor.js), so a drag shows at once.
WG.texts = null; WG.textsKey = ""; WG.sel = null; WG.drag = null;
const wgPanel = () => (WG.texts && WG.texts.panel) || (typeof ED !== "undefined" && ED.data && ED.data.panel) || { width: 1920, height: 360 };
const WG_LINE = 1.17;   // drawtext's line step for DejaVu, as a share of the font size

function wgFetchTexts() {
  if (!WG.draft || !session.logged_in) return;
  const key = stable(wgTable());
  if (key === WG.textsKey) return;
  WG.textsKey = key;
  clearTimeout(wgFetchTexts.t);
  wgFetchTexts.t = setTimeout(async () => {
    if (!WG.draft) return;
    try { WG.texts = await api("POST", "/v1/widgets/texts", { widget: wgTable() }); }
    catch (e) { WG.texts = null; WG.textsKey = ""; return; }   // e.g. half-typed formula: keep the old boxes
    if (!WG.drag) wgRenderStage();
  }, 250);
}

// what is on the stage: the ticked overlays, then the items (the server's draw order)
function wgEntries() {
  const d = WG.draft, srv = (WG.texts && WG.texts.texts) || [], out = [];
  const fresh = srv.length === d.overlays.length + d.items.length;
  d.overlays.forEach((id, k) => {
    const s = fresh ? srv[k] : null, p = d.place[id] || {};
    const L = { x: s ? s.x : "w-tw-24", y: s ? s.y : "20", align: s ? s.align : "left", pos: p.pos || "", margin: p.margin ?? 24 };
    if (p.pos) { L.x = ""; L.y = ""; }   // the server already folded a saved pos into x/y; a new one wins
    if (p.x != null) { L.x = String(p.x); L.y = String(p.y ?? L.y); L.align = p.align || L.align; L.pos = ""; }
    out.push({ key: "ov:" + id, label: id, L, size: p.size || (s ? s.size : 40), font: s && s.font,
               text: s ? s.text : id, color: p.color || "#F3EAD3", talign: s ? s.text_align : "", target: p, ov: id });
  });
  d.items.forEach((it, i) => {
    const s = fresh ? srv[d.overlays.length + i] : null;
    const L = { pos: it.pos || "", margin: it.margin ?? 24, x: it.x == null ? "w-tw-24" : String(it.x),
                y: it.y == null ? "20" : String(it.y), align: it.align || "left" };
    out.push({ key: "item:" + i, label: String(i + 1), L, size: it.size || 40, font: s && s.font,
               text: s ? s.text : (it.text || it.clock || it.entry || "…"), color: it.color || "#FFFFFF",
               talign: it.text_align || "", target: it, item: i });
  });
  return out;
}

function wgMeasure(e) {
  measureCanvas.font = cssFont(e.font || "DejaVuSans-Bold", e.size);
  const lines = String(e.text).split("\n");
  let tw = 0;
  for (const l of lines) tw = Math.max(tw, measureCanvas.measureText(l).width);
  const m = measureCanvas.measureText(lines[0] || "X");
  const one = Math.max((m.actualBoundingBoxAscent || e.size * 0.75) + (m.actualBoundingBoxDescent || 0), e.size * 0.6);
  return { tw: Math.max(tw, 8), th: one + (lines.length - 1) * e.size * WG_LINE, lines: lines.length };
}

function wgPlace(L, tw, th) {
  const { width: W, height: H } = wgPanel();
  if (L.pos) return anchor(L.pos, Number(L.margin) || 0, W, H, tw, th);
  const v = { w: W, h: H, W, H, main_w: W, main_h: H, tw, th, text_w: tw, text_h: th };
  const p = { x: evalExpr(L.x, v), y: evalExpr(L.y, v) };
  if (isPx(L.x)) p.x -= (ALIGN[L.align] || 0) * tw;
  return p;
}

function wgStageBg() {
  const d = WG.draft, bg = $("#wgStage .wg-bg");
  if (!bg) return;
  const scene = d.bg === "scene" ? d.scene : d.bg === "scenes" ? d.scenes[0] : "";
  let css = d.color;
  if (d.bg === "gradient") css = `linear-gradient(${d.direction === "vertical" ? "to bottom" : "to right"}, ${d.color}, ${d.gradient})`;
  if (scene) css = `#102030 url("/v1/scene-still.jpg?name=${encodeURIComponent(scene)}") center / 100% 100% no-repeat`;
  if (bg.dataset.css !== css) { bg.style.background = css; bg.dataset.css = css; }
}

function wgRenderStage() {
  const stage = $("#wgStage");
  if (!stage || !WG.draft) return;
  const { width: W, height: H } = wgPanel();
  stage.style.aspectRatio = `${W} / ${H}`;
  wgStageBg();
  const boxes = wgEntries().map((e) => {
    const { tw, th, lines } = wgMeasure(e), p = wgPlace(e.L, tw, th);
    const b = el("div", "wg-box" + (WG.sel === e.key ? " sel" : ""));
    b.dataset.key = e.key;
    b.classList.toggle("right", p.x + tw / 2 > W * 0.6);
    Object.assign(b.style, { left: (p.x / W * 100) + "%", top: (p.y / H * 100) + "%",
                             width: (tw / W * 100) + "%", height: (th / H * 100) + "%" });
    const t = el("div", "wg-txt", e.text);
    Object.assign(t.style, { fontSize: `calc(${e.size} / ${W} * 100cqw)`, color: e.color, textAlign: e.talign || "left",
                             lineHeight: lines > 1 ? String(WG_LINE) : "1", font: undefined });
    t.style.fontFamily = /mono/i.test(e.font || "") ? "monospace" : /serif/i.test(e.font || "") && !/sans/i.test(e.font || "") ? "serif" : '"DejaVu Sans", sans-serif';
    t.style.fontWeight = /bold|black|heavy/i.test(e.font || "Bold") ? "bold" : "normal";
    const grip = el("div", "wg-grip");
    grip.title = "drag to resize";
    b.append(t, el("span", "wg-lab", e.label + (e.L.pos ? " · " + e.L.pos : "")), grip);
    b.addEventListener("pointerdown", (ev) => wgDragStart(ev, e, ev.target === grip));
    return b;
  });
  $("#wgStage .wg-boxes").replaceChildren(...boxes);
}

function wgDragStart(ev, e, resize) {
  WG.sel = e.key;
  if (!session.logged_in) { wgRenderStage(); return; }
  ev.preventDefault(); ev.stopPropagation();
  const box = ev.currentTarget, m = wgMeasure(e), p = wgPlace(e.L, m.tw, m.th);
  box.setPointerCapture(ev.pointerId);
  const scale = $("#wgStage").getBoundingClientRect().width / wgPanel().width;
  WG.drag = { e, box, resize, sx: ev.clientX, sy: ev.clientY, x0: p.x, y0: p.y, m, scale, moved: false, out: null };
  box.classList.add("dragging");
  box.onpointermove = wgDragMove;
  box.onpointerup = box.onpointercancel = wgDragEnd;
}

function wgDragMove(ev) {
  const g = WG.drag; if (!g) return;
  const { width: W, height: H } = wgPanel();
  const dx = (ev.clientX - g.sx) / g.scale, dy = (ev.clientY - g.sy) / g.scale;
  if (Math.abs(dx) + Math.abs(dy) > 3) g.moved = true;
  if (g.resize) {   // the corner: the box's width follows the pointer, the font size follows the width
    const size = Math.round(Math.min(400, Math.max(4, g.e.size * (g.m.tw + dx) / g.m.tw)));
    g.out = { size };
    const r = size / g.e.size;
    g.box.style.width = (g.m.tw * r / W * 100) + "%"; g.box.style.height = (g.m.th * r / H * 100) + "%";
    g.box.querySelector(".wg-txt").style.fontSize = `calc(${size} / ${W} * 100cqw)`;
    g.box.querySelector(".wg-lab").textContent = `${g.e.label} · ${size} px`;
    return;
  }
  const { tw, th } = g.m, L = g.e.L;
  let x = Math.min(Math.max(g.x0 + dx, 0), Math.max(0, W - tw)), y = Math.min(Math.max(g.y0 + dy, 0), Math.max(0, H - th));
  const mg = L.pos ? Number(L.margin) || 0 : 24;
  let snap = null, best = SNAP_PX;
  for (const name of POS) {
    const a = anchor(name, mg, W, H, tw, th), dist = Math.hypot(a.x - x, a.y - y);
    if (dist < best) { best = dist; snap = { name, ...a }; }
  }
  let line = null;
  if (!snap) {
    const lines = [["center", (W - tw) / 2], ["left", 24], ["right", W - tw - 24]];
    let bx = SNAP_PX / 2;
    for (const [a, lx] of lines) if (Math.abs(lx - x) < bx) { bx = Math.abs(lx - x); line = a; x = lx; }
  }
  const align = line || (L.pos ? alignOfPos(L.pos) : L.align || "left");
  if (snap) { x = snap.x; y = snap.y; }
  g.out = snap ? { pos: snap.name, margin: mg } : { x: anchorX(x, tw, align), y: Math.round(y), align };
  g.box.style.left = (x / W * 100) + "%"; g.box.style.top = (y / H * 100) + "%";
  g.box.querySelector(".wg-lab").textContent = g.e.label + (snap ? " · " + snap.name
    : line ? ` · ${line === "center" ? "middle" : line} line` : ` · ${Math.round(x)}, ${Math.round(y)}`);
}

function wgDragEnd() {
  const g = WG.drag; WG.drag = null;
  if (!g) return;
  g.box.classList.remove("dragging");
  const e = g.e;
  if (!g.moved || !g.out) {   // a tap: open that item's settings
    if (e.item != null) { WG.open = new Set([e.item]); wgRenderEditor();
      const row = $(`#wgEditor li.wg-item[data-key="item:${e.item}"]`); if (row) row.scrollIntoView({ behavior: "smooth", block: "nearest" }); }
    else wgRenderStage();
    return;
  }
  const t = e.ov != null ? (WG.draft.place[e.ov] = WG.draft.place[e.ov] || {}) : e.target;
  if ("size" in g.out) t.size = g.out.size;
  else if (g.out.pos) { t.pos = g.out.pos; t.margin = g.out.margin; delete t.x; delete t.y; delete t.align; }
  else { delete t.pos; delete t.margin; t.x = g.out.x; t.y = g.out.y; t.align = g.out.align; }
  if (e.ov != null && t.margin === 24) delete t.margin;
  if (e.item != null && t.margin === 24) delete t.margin;
  wgRenderEditor();
  wgTouched($("#wgEditor"));   // live preview on the marquee, if that box is ticked
}

let wgLiveT = null;
function wgTouched(target) {
  if (!WG.draft || !WG.live || !session.logged_in || !(target && target.closest && target.closest("#wgEditor"))) return;
  clearTimeout(wgLiveT);
  wgLiveT = setTimeout(() => {
    if (!WG.draft || !WG.live) return;   // saved or cancelled meanwhile
    api("POST", "/v1/widgets/preview", { name: WG.draft.name || "preview", widget: wgTable() })
      .then(() => setTimeout(refreshStatus, 600)).catch((e) => toast(e.message, true));
  }, 700);
}
document.addEventListener("change", (ev) => {
  wgTouched(ev.target);
  if (WG.draft && ev.target.closest && ev.target.closest("#wgEditor")) { wgRenderStage(); wgFetchTexts(); }
});
document.addEventListener("click", (ev) => { if (ev.target.closest && ev.target.closest("#wgEditor button") && !ev.target.closest(".wg-btn-row")) wgTouched(ev.target); });

function wgField(label, input) { const l = el("label", null, label); l.append(input); return l; }

function wgInput(type, value, on, attrs) {
  const i = el("input"); i.type = type; i.value = value;
  for (const [k, v] of Object.entries(attrs || {})) i.setAttribute(k, v);
  i.addEventListener(type === "color" || type === "checkbox" ? "input" : "change", () => on(type === "checkbox" ? i.checked : i.value));
  if (type === "checkbox") i.checked = !!value;
  return i;
}

function wgSelect(options, value, on) {
  const s = el("select");
  s.append(...options.map((o) => Array.isArray(o) ? wgOpt(o[0], o[1]) : wgOpt(o)));
  s.value = value; s.addEventListener("change", () => on(s.value));
  return s;
}

function wgRenderEditor() {
  const box = $("#wgEditor"), d = WG.draft, data = WG.data;
  box.hidden = !d;
  if (!d || !data) return;
  const redraw = () => wgRenderEditor();
  const parts = [];
  parts.push(el("h3", "sub", WG.editing ? `Edit ${WG.editing}` : "New widget"));
  const name = wgInput("text", d.name, (v) => { d.name = v.trim().toLowerCase(); }, { maxlength: 32, placeholder: "big-clock", autocomplete: "off", spellcheck: "false" });
  if (WG.editing) name.disabled = true;
  const bg = wgSelect([["color", "one colour"], ["gradient", "two-colour fade"], ["scene", "a scene (picture or video)"], ["scenes", "a list of scenes (jukebox)"]],
    d.bg, (v) => { d.bg = v; redraw(); });
  const row1 = el("div", "row"); row1.append(wgField("Name", name), wgField("Background", bg));
  parts.push(row1);
  const row2 = el("div", "row");
  if (d.bg === "color" || d.bg === "gradient") {
    row2.append(wgField("Colour", wgInput("color", d.color, (v) => { d.color = v; })));
    if (d.bg === "gradient") row2.append(wgField("Fades to", wgInput("color", d.gradient, (v) => { d.gradient = v; })),
      wgField("Direction", wgSelect([["horizontal", "left to right"], ["vertical", "top to bottom"]], d.direction, (v) => { d.direction = v; })));
  } else if (d.bg === "scene") {
    row2.append(wgField("Scene", wgSelect(data.scenes, d.scene, (v) => { d.scene = v; })));
  } else {
    const ul = el("ol", "wg-scenes");
    d.scenes.forEach((s, i) => {
      const li = el("li"); li.append(el("span", "grow", s));
      li.append(wgBtn("↑", "ghost small-btn", () => { if (i) { [d.scenes[i - 1], d.scenes[i]] = [d.scenes[i], d.scenes[i - 1]]; redraw(); } }, i > 0),
        wgBtn("↓", "ghost small-btn", () => { [d.scenes[i + 1], d.scenes[i]] = [d.scenes[i], d.scenes[i + 1]]; redraw(); }, i < d.scenes.length - 1),
        wgBtn("✕", "ghost small-btn", () => { d.scenes.splice(i, 1); redraw(); }, true));
      ul.append(li);
    });
    const add = wgSelect([["", "add a scene…"], ...data.scenes.map((s) => [s, s])], "", (v) => { if (v) { d.scenes.push(v); redraw(); } });
    row2.append(ul, wgField("Add", add),
      wgField("Picture shows (s)", wgInput("number", d.still_s, (v) => { d.still_s = v; }, { min: 1, max: 3600, inputmode: "numeric" })));
    const sh = el("label", "toggle"); sh.append(wgInput("checkbox", d.shuffle, (v) => { d.shuffle = v; }), " shuffle every round");
    row2.append(sh);
  }
  parts.push(row2);
  parts.push(el("h3", "sub", "On it"));
  parts.push(el("p", "muted small", "The widget's own clocks, dates, weather and text. Drag a box on the picture to move it (it snaps to the 9 spots and to the middle and side lines), drag its corner to make it bigger or smaller, tap it to open its settings. Or type a spot / custom x / y below (pixels, or formulas like w/2-tw/2: w/h = screen, tw/th = the text)."));
  const stage = el("div", "stage wg-stage"); stage.id = "wgStage";
  stage.append(el("div", "wg-bg"), el("div", "wg-boxes"));
  parts.push(stage);
  const items = el("ol", "wg-items");
  d.items.forEach((it, i) => items.append(wgItemRow(it, i, d, redraw)));
  parts.push(items);
  const add = el("div", "row");
  for (const [k, label] of [["clock", "+ Clock"], ["date", "+ Date"], ["now", "+ Weather now"], ["day", "+ Days"], ["hour", "+ Hours"], ["countdown", "+ Countdown"], ["text", "+ Text"]])
    add.append(wgBtn(label, "ghost small-btn", () => { d.items.push(WG_NEW[k]()); WG.open.add(d.items.length - 1); redraw(); }, d.items.length < 40));
  parts.push(add);
  parts.push(el("h3", "sub", "Overlays from config.toml"));
  parts.push(el("p", "muted small", "Ticked ones are drawn on this widget in the spot and size you pick here, whatever the overlay preset says. Empty spot = where the overlay normally sits."));
  const ovs = el("ul", "wg-ovs");
  for (const o of data.overlays) {
    const on = d.overlays.includes(o.id), p = d.place[o.id] || {};
    const li = el("li", on ? "on" : "");
    const tick = el("label", "toggle");
    tick.append(wgInput("checkbox", on, (v) => {
      d.overlays = v ? [...d.overlays, o.id] : d.overlays.filter((x) => x !== o.id); redraw();
    }), ` ${o.id} `, el("span", "muted small", WG_KINDS[o.kind] || o.kind));
    li.append(tick);
    if (on) {
      const set = (k, v) => { const q = d.place[o.id] = d.place[o.id] || {}; if (v === "" || v == null) delete q[k]; else q[k] = v; };
      li.append(
        wgField("Spot", wgSelect([["", `normal (${o.pos || "x/y"})`], ...WG_POS.map((x) => [x, x])], p.pos || "", (v) => set("pos", v))),
        wgField("Size", wgInput("number", p.size || "", (v) => set("size", v ? Number(v) : ""), { min: 4, max: 400, placeholder: String(o.size), inputmode: "numeric" })),
        wgField("Colour", wgInput("color", (p.color || o.color || "#FFFFFF").slice(0, 7), (v) => set("color", v.toUpperCase()))));
    }
    ovs.append(li);
  }
  if (!data.overlays.length) ovs.append(el("li", "muted small", "No overlays in config.toml yet."));
  parts.push(ovs);
  const btns = el("div", "row end wg-btn-row");
  const liveBox = el("label", "toggle grow");
  liveBox.append(wgInput("checkbox", WG.live, (v) => { WG.live = v; if (v) wgTouched($("#wgEditor")); }), " preview on the marquee as I change it");
  btns.append(liveBox,
    wgBtn("Cancel", "ghost", async () => {
      clearTimeout(wgLiveT);
      if (status && status.layers.cue && status.layers.cue.preview) await api("DELETE", "/v1/cue").catch(() => {});
      WG.draft = null; WG.editing = null; wgRenderEditor();
    }, true),
    wgBtn("Stop preview", "act ghost", () => act("Preview stopped", "DELETE", "/v1/cue"), session.logged_in),
    wgBtn("Preview on the marquee", "act ghost", () => act("Previewing (not saved; goes away in 10 min)", "POST", "/v1/widgets/preview",
      { name: d.name || "preview", widget: wgTable() }), session.logged_in),
    wgBtn("Save", "act", wgSave, session.logged_in));
  parts.push(btns);
  box.replaceChildren(...parts);
  wgRenderStage();
  wgFetchTexts();
}

async function wgSave() {
  const d = WG.draft;
  clearTimeout(wgLiveT);
  if (!/^[a-z0-9][a-z0-9_-]{0,31}$/.test(d.name)) { toast("Name: lower-case letters, digits, - and _", true); return; }
  if (!WG.editing && WG.data.widgets.some((w) => w.name === d.name) && !confirm(`Replace widget ${d.name}?`)) return;
  try {
    await api("PUT", "/v1/settings/widgets/" + encodeURIComponent(d.name), { widget: wgTable() });
    if (WG.live || (status && status.layers.cue && status.layers.cue.preview)) await api("DELETE", "/v1/cue").catch(() => {});
    toast(`Saved ${d.name}`); WG.draft = null; WG.editing = null;
    setTimeout(wgLoad, 400); if (typeof loadSettings === "function") loadSettings();
  } catch (e) { toast(e.message, true); }
}

// -- rotation ----------------------------------------------------------------------------------------------------------
function wgRenderRotation() {
  const d = WG.data, can = session.logged_in, rot = WG.rot || [];
  if (!d) return;
  const live = status ? status.layers.idle.rotation : null;
  const names = [...d.scenes.map((s) => ["scene:" + s, "scene " + s]), ...d.widgets.map((w) => ["widget:" + w.name, "widget " + w.name])];
  const dirty = () => { WG.rotDirty = true; wgRenderRotation(); };
  const items = rot.map((it, i) => {
    const li = el("li", live && !WG.rotDirty && live.i === i ? "now" : "");
    const key = it.widget ? "widget:" + it.widget : "scene:" + it.scene;
    const pick = wgSelect(names.some((n) => n[0] === key) ? names : [[key, key.replace(":", " ") + " (missing)"], ...names], key, (v) => {
      const [k, n] = v.split(/:(.*)/); delete it.scene; delete it.widget; it[k] = n; dirty();
    });
    const secs = wgInput("number", it.s, (v) => { it.s = Number(v); dirty(); }, { min: 5, max: 86400, inputmode: "numeric" });
    pick.disabled = secs.disabled = !can;
    li.append(pick, secs, el("span", "muted small", "s"),
      wgBtn("↑", "ghost small-btn", () => { [rot[i - 1], rot[i]] = [rot[i], rot[i - 1]]; dirty(); }, can && i > 0),
      wgBtn("↓", "ghost small-btn", () => { [rot[i + 1], rot[i]] = [rot[i], rot[i + 1]]; dirty(); }, can && i < rot.length - 1),
      wgBtn("✕", "ghost small-btn", () => { rot.splice(i, 1); dirty(); }, can));
    if (live && !WG.rotDirty && live.i === i) li.append(el("span", "tag", live.paused ? "paused" : `${live.left_s} s left`));
    return li;
  });
  $("#rotList").replaceChildren(...items);
  $("#rotNote").textContent = rot.length ? (WG.rotDirty ? "Not saved yet." : live ? "Playing on the idle screen." : "Saved, but the idle screen shows something else now (a scene or widget picked by hand). Start it again with Restart.")
    : "No rotation: the idle screen shows one scene or widget.";
  $("#rotAdd").disabled = !can || !names.length;
  $("#rotSave").disabled = !can || !WG.rotDirty || !rot.length || rot.some((x) => !(x.s >= 5));
  $("#rotRestart").disabled = !can || WG.rotDirty || !(d.idle.rotation || []).length;
}

$("#wgNew").addEventListener("click", () => { WG.gallery = true; WG.draft = null; wgRenderGallery(); wgRenderEditor();
  $("#wgGallery").scrollIntoView({ behavior: "smooth", block: "nearest" }); });
$("#rotAdd").addEventListener("click", () => {
  const d = WG.data, first = d.widgets[0] ? { widget: d.widgets[0].name } : { scene: d.scenes[0] };
  (WG.rot = WG.rot || []).push({ ...first, s: 30 }); WG.rotDirty = true; wgRenderRotation();
});
$("#rotSave").addEventListener("click", async () => {
  try {
    await api("PUT", "/v1/settings/idle", { rotation: WG.rot });
    toast("Rotation saved: it plays on the idle screen"); WG.rotDirty = false;
    setTimeout(wgLoad, 400); if (typeof loadSettings === "function") loadSettings();
  } catch (e) { toast(e.message, true); }
});
$("#rotRestart").addEventListener("click", () => act("Rotation restarted", "POST", "/v1/rotation"));

wgLoad();
setInterval(() => { if (!document.hidden && !WG.draft) wgLoad(); else if (!document.hidden) wgRenderRotation(); }, 5000);
