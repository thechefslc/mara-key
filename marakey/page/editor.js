// Mara Key overlay editor: drag overlays on the live view, change size/colour/font/shadow/box, preview on the
// marquee, save to the page's settings file. Uses api/act/toast/el/session from app.js. API: docs/API.md, docs/WEB.md.
"use strict";
const ED = { data: null, fonts: [], draft: {}, saved: {}, sel: null, previewing: false, timer: null, drag: null };
const POS = ["top-left", "top", "top-right", "left", "center", "right", "bottom-left", "bottom", "bottom-right"];
const ARROW = { "top-left": "↖", top: "↑", "top-right": "↗", left: "←", center: "•", right: "→",
                "bottom-left": "↙", bottom: "↓", "bottom-right": "↘" };
const SNAP_PX = 40;   // panel pixels: closer than this to a pos spot = snaps to it
const ALIGN = { left: 0, center: 0.5, right: 1 };    // share of the text width left of x (pixel x + align)
const ALIGN_NAME = [["left", "left"], ["center", "middle"], ["right", "right"]];
const WHERE_NAME = { idle: ["Idle screen", "the idle scene, widget or rotation"],
  game: ["Game marquees", "a game's own marquee"],
  system: ["System art", "a system's picture standing in for a game with no marquee of its own"],
  cue: ["Cues", "scenes and widgets played on cue (screensaver sync, previews)"],
  alert: ["Alerts", "shutdown screens and notices"] };
const isPx = (x) => /^\s*-?\d+\s*$/.test(String(x));
const alignOfPos = (pos) => pos.includes("left") ? "left" : pos.includes("right") ? "right" : "center";
const CLOCK_FMTS = [["%H:%M", "24 h"], ["%H:%M:%S", "24 h with seconds"], ["%-I:%M %p", "12 h"],
  ["%-I:%M:%S %p", "12 h with seconds"], ["%a %-d %b", "date: day month"], ["%A %-d %B", "date, long"],
  ["%a %b %-d", "date: month day"], ["%Y-%m-%d", "date: year-month-day"], ["%d/%m/%Y", "date: dd/mm/yyyy"],
  ["%m/%d/%Y", "date: mm/dd/yyyy"], ["%a %H:%M", "day + 24 h"], ["%a %-I:%M %p", "day + 12 h"]];
ED.sample = {};       // overlay id -> sample text for the draft format (sizes its box)

// -- helpers ----------------------------------------------------------------------------------------------------------
const clone = (o) => JSON.parse(JSON.stringify(o || {}));
function clean(d) { const o = {}; for (const [k, v] of Object.entries(d)) if (v && Object.keys(v).length) o[k] = v; return o; }
function stable(o) { return JSON.stringify(o, (k, v) => v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v); }
const dirty = () => stable(clean(ED.draft)) !== stable(clean(ED.saved));
const ovById = (id) => ED.data.overlays.find((o) => o.id === id);

function parseColor(c, fallback) {
  const m = /^#([0-9a-f]{6})(?:@([0-9.]+))?$/i.exec(c || "");
  return m ? { hex: "#" + m[1].toLowerCase(), a: m[2] == null ? 1 : Math.min(1, Number(m[2])) } : { hex: fallback, a: 0.6 };
}
const fmtColor = (hex, a) => (Number(a) >= 1 ? hex : `${hex}@${Number(a).toFixed(2)}`).toUpperCase();

// drawtext x/y formulas: numbers, w h tw th (and long names), + - * / ( ). Tiny parser: the page's CSP has no eval.
function evalExpr(src, vars) {
  const toks = String(src).match(/\d+(?:\.\d+)?|[A-Za-z_]+|[-+*/()]/g) || [];
  let i = 0;
  const peek = () => toks[i], next = () => toks[i++];
  function atom() {
    const t = next();
    if (t === "(") { const v = sum(); next(); return v; }
    if (t === "-") return -atom();
    if (t === "+") return atom();
    if (/^\d/.test(t)) return Number(t);
    if (t in vars) return vars[t];
    throw new Error("unknown " + t);
  }
  function prod() { let v = atom(); while (peek() === "*" || peek() === "/") v = next() === "*" ? v * atom() : v / atom(); return v; }
  function sum() { let v = prod(); while (peek() === "+" || peek() === "-") v = next() === "+" ? v + prod() : v - prod(); return v; }
  try { const v = sum(); return i === toks.length && isFinite(v) ? v : 0; } catch (e) { return 0; }
}

// text size on the panel, measured in the browser with a font like the box's (close enough for a handle)
const measureCanvas = document.createElement("canvas").getContext("2d");
function cssFont(path, size) {
  const n = (path || "").split("/").pop().replace(/\.[a-z]+$/i, "");
  const bold = /bold|-b$|-bi$|black|heavy/i.test(n) ? "bold " : "";
  const italic = /italic|oblique|-i$|-ri$|-bi$|-mi$|-li$/i.test(n) ? "italic " : "";
  const fam = /mono/i.test(n) ? "monospace" : /serif/i.test(n) && !/sans/i.test(n) ? "serif" : '"DejaVu Sans", sans-serif';
  return `${italic}${bold}${size}px ${fam}`;
}
function textBox(o, L) {
  measureCanvas.font = cssFont(L.font, L.size);
  const m = measureCanvas.measureText(ED.sample[o.id] || o.sample || o.id);
  const th = (m.actualBoundingBoxAscent || L.size * 0.75) + (m.actualBoundingBoxDescent || 0);
  return { tw: m.width, th: Math.max(th, L.size * 0.6) };
}

function lookOf(o) {   // config.toml look + this page's draft edits (same rules as the server)
  const L = { ...(o.base || o.look) }, e = ED.draft[o.id] || {};
  if ("pos" in e) { L.x = ""; L.y = ""; }
  if ("x" in e || "y" in e) L.pos = "";
  return Object.assign(L, e);
}
function anchor(pos, m, W, H, tw, th) {
  const xs = { l: m, c: (W - tw) / 2, r: W - tw - m }, ys = { t: m, c: (H - th) / 2, b: H - th - m };
  const col = pos.includes("left") ? "l" : pos.includes("right") ? "r" : "c";
  const row = pos.startsWith("top") ? "t" : pos.startsWith("bottom") ? "b" : "c";
  return { x: xs[col], y: ys[row] };
}
function placeOf(o) {
  const L = lookOf(o), { width: W, height: H } = ED.data.panel, { tw, th } = textBox(o, L);
  const p = L.pos ? anchor(L.pos, Number(L.margin) || 0, W, H, tw, th)
    : { x: evalExpr(L.x, { w: W, h: H, W, H, main_w: W, main_h: H, tw, th, text_w: tw, text_h: th }),
        y: evalExpr(L.y, { w: W, h: H, W, H, main_w: W, main_h: H, tw, th, text_w: tw, text_h: th }) };
  if (!L.pos && isPx(L.x)) p.x -= (ALIGN[L.align] || 0) * tw;   // x = left edge / middle / right edge
  return { ...p, tw, th, L };
}
// the x to save for a box whose left edge is at `left`, growing from `align`
const anchorX = (left, tw, align) => Math.round(left + (ALIGN[align] || 0) * tw);

// -- drawing ----------------------------------------------------------------------------------------------------------
function edRender() {
  if (!ED.data) return;
  const can = session.logged_in, { width: W, height: H } = ED.data.panel, layer = ED.data.layer;
  // boxes
  const boxes = ED.data.overlays.map((o) => {
    const p = placeOf(o), b = el("div", "ed-box");
    b.dataset.id = o.id;
    b.classList.toggle("sel", o.id === ED.sel);
    b.classList.toggle("off", !o.switched_on);
    b.classList.toggle("other", !whereNow(o).includes(layer));
    b.classList.toggle("right", p.x + p.tw / 2 > W * 0.6);
    Object.assign(b.style, { left: (p.x / W * 100) + "%", top: (p.y / H * 100) + "%",
                             width: (p.tw / W * 100) + "%", height: (p.th / H * 100) + "%" });
    b.append(el("span", null, o.id + (p.L.pos ? " · " + p.L.pos : "")));
    b.addEventListener("pointerdown", (ev) => dragStart(ev, o.id));
    return b;
  });
  $("#edBoxes").replaceChildren(...boxes);
  // tabs
  $("#edTabs").replaceChildren(...ED.data.overlays.map((o) => {
    const b = el("button", (o.id === ED.sel ? "sel" : "") + (stable(ED.draft[o.id] || {}) !== stable(ED.saved[o.id] || {}) ? " dirty" : ""), o.id);
    b.type = "button";
    b.addEventListener("click", () => { ED.sel = o.id; edRender(); });
    return b;
  }));
  // preset
  const ps = $("#edPreset");
  if (stable([...ps.options].map((x) => x.value)) !== stable(ED.data.presets)) {
    ps.replaceChildren(...ED.data.presets.map((n) => { const x = el("option", null, n); x.value = n; return x; }));
  }
  ps.value = ED.data.preset || ""; ps.disabled = !can || !ED.data.presets.length;
  // form
  const o = ED.sel && ovById(ED.sel);
  $("#edForm").hidden = !o;
  if (o) fillForm(o, can);
  // state line + buttons
  const st = $("#edState"), d = dirty();
  st.textContent = ED.previewing || ED.data.preview ? "On the marquee now, NOT saved (goes back by itself in 10 min)"
    : d ? "Changes not saved" : Object.keys(clean(ED.saved)).length ? "Saved (page changes over config.toml)" : "As in config.toml";
  st.className = "muted small" + (d || ED.data.preview ? " warn" : "");
  $("#edSave").disabled = !can || !d;
  $("#edUndo").disabled = !can || (!d && !ED.data.preview);
  $("#edPreviewBtn").disabled = !can || !d;
  $("#edPreviewBtn").hidden = $("#edAuto").checked;
}

function fillForm(o, can) {
  const { L } = placeOf(o);
  $("#edGrid").replaceChildren(...POS.map((name) => {
    const b = el("button", L.pos === name ? "sel" : "", ARROW[name]);
    b.type = "button"; b.title = name; b.disabled = !can;
    b.addEventListener("click", () => edit(o.id, { pos: name, margin: Number(L.margin) || 24, align: alignOfPos(name) }));
    return b;
  }));
  const set = (sel, v) => { const i = $(sel); if (document.activeElement !== i) i.value = v; i.disabled = !can; };
  set("#edMargin", L.margin); $("#edMargin").disabled = !can || !L.pos;
  const p = placeOf(o), al = L.pos ? alignOfPos(L.pos) : (L.align || "left");
  $("#edAlign").replaceChildren(...ALIGN_NAME.map(([a, name]) => {
    const b = el("button", a === al ? "sel" : "", name);
    b.type = "button"; b.disabled = !can;
    b.title = a === "center" ? "longer text grows both ways from its middle" : `longer text grows to the ${a === "left" ? "right" : "left"}`;
    b.addEventListener("click", () => edit(o.id, { x: anchorX(p.x, p.tw, a), y: Math.round(p.y), align: a }));
    return b;
  }));
  $("#edCenterRow").disabled = !can;
  set("#edX", anchorX(p.x, p.tw, al)); set("#edY", Math.round(p.y));
  set("#edSize", L.size); $("#edSizeOut").textContent = L.size;
  set("#edColor", parseColor(L.color, "#ffffff").hex);
  const fs = $("#edFont");
  const fonts = ED.fonts.some((f) => f.path === L.font) ? ED.fonts : [{ path: L.font, name: L.font.split("/").pop() }, ...ED.fonts];
  if (fs.options.length !== fonts.length) fs.replaceChildren(...fonts.map((f) => { const x = el("option", null, f.name); x.value = f.path; return x; }));
  set("#edFont", L.font);
  const sh = parseColor(L.shadow, "#000000"), bx = parseColor(L.box, "#1b0f2e");
  $("#edShadowOn").checked = !!L.shadow; $("#edShadowOn").disabled = !can;
  set("#edShadow", sh.hex); set("#edShadowA", sh.a);
  $("#edBoxOn").checked = !!L.box; $("#edBoxOn").disabled = !can;
  set("#edBox", bx.hex); set("#edBoxA", bx.a);
  for (const id of ["#edShadow", "#edShadowA"]) $(id).disabled = !can || !L.shadow;
  for (const id of ["#edBox", "#edBoxA"]) $(id).disabled = !can || !L.box;
  fillWhere(o, L, can);
  fillFormat(o, L, can);
  $("#edShow").checked = !!o.switched_on; $("#edShow").disabled = !can;
  const info = [`${o.kind} overlay`];
  if (o.by_hand != null) info.push(o.by_hand ? "switched on by hand" : "switched off by hand");
  if (o.moved_by_preset) info.push(`preset ${ED.data.preset} moves it: what you see on the marquee is the preset's place`);
  if (!o.sample) info.push("no text right now: the box is sized from its name");
  $("#edInfo").textContent = info.join("; ") + ".";
  $("#edBase").disabled = !can || !Object.keys(ED.draft[o.id] || {}).length;
}

// where the overlay shows with the draft's `on` and the picked preset (same rule as the server: what's in both)
function whereNow(o) {
  const on = lookOf(o).on || [];
  return o.preset_layers ? on.filter((w) => o.preset_layers.includes(w)) : on;
}

// -- where it shows ---------------------------------------------------------------------------------------------------
function fillWhere(o, L, can) {
  const on = L.on || [], now = whereNow(o);
  $("#edWhere").replaceChildren(...(ED.data.where || Object.keys(WHERE_NAME)).map((w) => {
    const [name, tip] = WHERE_NAME[w] || [w, ""];
    const lab = el("label", "chk" + (w === ED.data.layer ? " now" : "")), box = el("input");
    box.type = "checkbox"; box.checked = on.includes(w); box.disabled = !can;
    box.addEventListener("change", () => {
      const next = (ED.data.where || []).filter((x) => x === w ? box.checked : on.includes(x));
      edit(o.id, { on: next });
    });
    lab.title = tip + (w === ED.data.layer ? " (showing now)" : "");
    lab.append(box, " " + name);
    return lab;
  }));
  const narrowed = on.filter((w) => !now.includes(w));
  $("#edWhereNote").textContent = !on.length ? "Shows nowhere: tick at least one, or switch it off with Show instead."
    : narrowed.length ? `Preset ${ED.data.preset} keeps it off: ${narrowed.map((w) => (WHERE_NAME[w] || [w])[0].toLowerCase()).join(", ")}.`
    : "";
}

// -- format (clock) + countdown fields --------------------------------------------------------------------------------
function fillFormat(o, L, can) {
  const isClock = o.kind === "clock", isCd = o.kind === "countdown";
  $("#edFmtClock").hidden = !isClock; $("#edFmtCd").hidden = !isCd;
  const set = (sel, v) => { const i = $(sel); if (document.activeElement !== i) i.value = v; i.disabled = !can; };
  if (isClock) {
    const pick = $("#edFmtPick");
    if (!pick.options.length) {
      pick.replaceChildren(...CLOCK_FMTS.map(([f, name]) => { const x = el("option", null, name); x.value = f; return x; }),
                           Object.assign(el("option", null, "custom"), { value: "" }));
    }
    set("#edFmtPick", CLOCK_FMTS.some(([f]) => f === L.clock) ? L.clock : "");
    set("#edFmt", L.clock);
    fmtSample(o.id, L.clock);
  }
  if (isCd) {
    cdFill(L.countdown, set);
    set("#edCdTemplate", L.template); set("#edCdStyle", L.style);
    set("#edCdEnd", L.end_text); set("#edCdHold", L.end_hold);
    const al = $("#edCdAlert"), names = ["", ...(ED.data.alerts || [])];
    if (al.options.length !== names.length) al.replaceChildren(...names.map((n) => { const x = el("option", null, n || "(none)"); x.value = n; return x; }));
    set("#edCdAlert", L.end_alert || "");
    $("#edCdSample").textContent = cdSample(L);
    cdStatus();
  }
}

function fmtSample(id, fmt) {
  if (fmtSample.last === id + "|" + fmt) return;
  fmtSample.last = id + "|" + fmt;
  clearTimeout(fmtSample.t);
  fmtSample.t = setTimeout(async () => {
    try {
      const r = await api("GET", "/v1/time/sample?format=" + encodeURIComponent(fmt));
      ED.sample[id] = r.sample; $("#edFmtSample").textContent = r.sample || "(empty)";
    } catch (e) { $("#edFmtSample").textContent = e.message; }
  }, 250);
}

function cdLeft(s, style) {   // same rules as marakey/clock.py left_text
  s = Math.max(0, Math.ceil(s - 1e-6));
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  const p2 = (n) => String(n).padStart(2, "0");
  if (style === "hms") return `${d * 24 + h}:${p2(m)}:${p2(x)}`;
  if (style === "days") { const n = Math.max(1, Math.ceil(s / 86400)); return `${n} day${n === 1 ? "" : "s"}`; }
  if (style === "dhm") return s < 60 ? `${x} s` : [d ? `${d} d` : "", d || h ? `${h} h` : "", `${m} min`].filter(Boolean).join(" ");
  return d ? `${d} d ${h} h` : h ? `${h}:${p2(m)}:${p2(x)}` : `${m}:${p2(x)}`;
}
function cdSample(L) {
  let left = cdRunLeft(ED.sel) ?? cdLenOf(ED.sel);
  const full = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/.exec(L.countdown || "");
  const yearly = /^(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/.exec(L.countdown || "");
  const now = new Date();
  if (full) left = (new Date(+full[1], full[2] - 1, +full[3], +full[4], +full[5], +(full[6] || 0)) - now) / 1000;
  else if (yearly) {
    let t = new Date(now.getFullYear(), yearly[1] - 1, +yearly[2], +yearly[3], +yearly[4], +(yearly[5] || 0));
    if (t < now) t.setFullYear(t.getFullYear() + 1);
    left = (t - now) / 1000;
  } else if (L.countdown !== "timer") return "(counts to: timer, YYYY-MM-DD HH:MM or yearly MM-DD HH:MM)";
  if (left <= 0) return (L.end_text || "(nothing)") + "  (that time has passed)";
  const text = (L.template || "{left}").split("{left}").join(cdLeft(left, L.style));
  return L.countdown === "timer" ? text + `  (as a ${cdLeft(left, "auto")} timer)` : text;
}

// -- countdown picker: mode + date/time or yearly day or timer length -> the config string ----------------------------
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December"];
const MONTH_DAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
const YEAR_CHIPS = [["New Year", "01-01 00:00"], ["Valentine's", "02-14 00:00"], ["Halloween", "10-31 18:00"],
                    ["Christmas Eve", "12-24 18:00"], ["Christmas", "12-25 00:00"], ["New Year's Eve", "12-31 00:00"]];
const LEN_CHIPS = [[60, "1 min"], [300, "5 min"], [600, "10 min"], [900, "15 min"], [1800, "30 min"], [3600, "1 h"],
                   [7200, "2 h"]];
const pad2 = (n) => String(n).padStart(2, "0");
ED.cdLen = {};   // timer length per countdown id, seconds (page only; the timer itself starts on the box)

ED.cdAt = {};    // "back at" time per countdown id, "HH:MM" (page only too)
function cdLenOf(id) { return ED.cdLen[id] || 300; }

// the box's own wall time ([time] zone), from the Time card's poll; falls back to this browser's clock
function cdBoxNow() {
  const m = typeof TM !== "undefined" && TM.time && /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/.exec(TM.time.local || "");
  const d = new Date();
  return m ? m.slice(1).map(Number) : [d.getFullYear(), d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds()];
}
// "HH:MM" -> { until: "YYYY-MM-DD HH:MM:00" in the box's time, left: seconds }; a time already gone today = tomorrow
function cdBackAt(hhmm) {
  const t = /^(\d{2}):(\d{2})/.exec(hhmm || ""); if (!t) return null;
  const [y, mo, d, h, mi, se] = cdBoxNow();
  const now = Date.UTC(y, mo - 1, d, h, mi, se);
  let at = Date.UTC(y, mo - 1, d, +t[1], +t[2], 0);
  if (at <= now) at += 86400e3;
  const a = new Date(at);
  return { until: `${a.getUTCFullYear()}-${pad2(a.getUTCMonth() + 1)}-${pad2(a.getUTCDate())} ${pad2(a.getUTCHours())}:${pad2(a.getUTCMinutes())}:00`,
           left: (at - now) / 1000, tomorrow: a.getUTCDate() !== d };
}
// next round times from the box's clock: quarter hour, half hour, hour, the hour after
function cdAtChips() {
  const [, , , h, mi] = cdBoxNow(), m = h * 60 + mi, out = [];
  for (const [step, plus] of [[15, 0], [30, 0], [60, 0], [60, 60]]) {
    const n = ((Math.floor(m / step) + 1) * step + plus) % 1440;
    out.push(`${pad2(Math.floor(n / 60))}:${pad2(n % 60)}`);
  }
  return [...new Set(out)];
}
// seconds the Start button would run for, or null
function cdRunLeft(id) {
  if ($("#edCdHow").value !== "at") return cdLenOf(id);
  const b = cdBackAt(ED.cdAt[id] || $("#edCdAt").value);
  return b ? b.left : null;
}

function cdFill(target, set) {
  const once = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}(?::\d{2})?)$/.exec(target || "");
  const yearly = /^(\d{2})-(\d{2})[ T](\d{2}:\d{2}(?::\d{2})?)$/.exec(target || "");
  const mode = target === "timer" ? "timer" : once ? "once" : yearly ? "yearly" : "once";
  set("#edCdMode", mode);
  $("#edCdTarget").textContent = target || "(not set)";
  $("#edCdOnce").hidden = mode !== "once"; $("#edCdYearly").hidden = mode !== "yearly"; $("#edCdTimer").hidden = mode !== "timer";
  const mo = $("#edCdMonth");
  if (!mo.options.length) mo.replaceChildren(...MONTHS.map((n, i) => { const x = el("option", null, n); x.value = pad2(i + 1); return x; }));
  const yc = $("#edCdYearChips");
  if (!yc.children.length) yc.replaceChildren(...YEAR_CHIPS.map(([n, v]) => {
    const b = el("button", null, n); b.type = "button"; b.dataset.v = v;
    b.addEventListener("click", () => edit(ED.sel, { countdown: v })); return b;
  }));
  const lc = $("#edCdLenChips");
  if (!lc.children.length) lc.replaceChildren(...LEN_CHIPS.map(([v, n]) => {
    const b = el("button", null, n); b.type = "button"; b.dataset.v = v;
    b.addEventListener("click", () => { ED.cdLen[ED.sel] = v; edRender(); }); return b;
  }));
  if (once) {
    set("#edCdDate", once[1]); set("#edCdTime", once[2]);
    $("#edCdTime").step = once[2].length > 5 ? 1 : 60;
  }
  if (yearly) {
    set("#edCdMonth", yearly[1]); set("#edCdDay", +yearly[2]); set("#edCdYTime", yearly[3]);
    $("#edCdYTime").step = yearly[3].length > 5 ? 1 : 60;
    $("#edCdDay").max = MONTH_DAYS[+yearly[1] - 1];
  }
  for (const b of yc.children) b.classList.toggle("sel", b.dataset.v === target);
  const how = $("#edCdHow").value;
  $("#edCdAtBox").hidden = how !== "at"; $("#edCdLenBox").hidden = how === "at";
  if (how === "at") {
    const ac = $("#edCdAtChips"), want = cdAtChips();
    if (ac.dataset.k !== want.join()) {
      ac.dataset.k = want.join();
      ac.replaceChildren(...want.map((v) => {
        const b = el("button", null, v); b.type = "button"; b.dataset.v = v;
        b.addEventListener("click", () => { ED.cdAt[ED.sel] = v; edRender(); }); return b;
      }));
    }
    const at = ED.cdAt[ED.sel] || "";
    set("#edCdAt", at);
    for (const b of ac.children) { b.classList.toggle("sel", b.dataset.v === at); b.disabled = $("#edCdMode").disabled; }
    const b = cdBackAt(at);
    $("#edCdAtLeft").textContent = b ? `in ${cdLeft(b.left, "auto")}${b.tomorrow ? " (tomorrow)" : ""}` : "pick a time";
  }
  const len = cdLenOf(ED.sel);
  set("#edCdH", Math.floor(len / 3600)); set("#edCdM", Math.floor(len % 3600 / 60)); set("#edCdS", len % 60);
  for (const b of lc.children) b.classList.toggle("sel", +b.dataset.v === len);
  for (const b of [...yc.children, ...lc.children]) b.disabled = $("#edCdMode").disabled;
  $("#edCdGo").disabled = $("#edCdMode").disabled || cdRunLeft(ED.sel) == null;
}

// the picker's fields -> config string ("" while the fields don't make a valid time yet)
function cdTargetFromPicker(mode) {
  if (mode === "timer") return "timer";
  if (mode === "once") {
    const d = $("#edCdDate").value, t = $("#edCdTime").value;
    return /^\d{4}-\d{2}-\d{2}$/.test(d) && /^\d{2}:\d{2}/.test(t) ? `${d} ${t}` : "";
  }
  const m = $("#edCdMonth").value, t = $("#edCdYTime").value;
  const day = Math.min(MONTH_DAYS[+m - 1] || 31, Math.max(1, Math.round(Number($("#edCdDay").value) || 1)));   // Feb 30 -> 29
  if (!m || !/^\d{2}:\d{2}/.test(t)) return "";
  return `${m}-${pad2(day)} ${t}`;
}

function cdModeChange() {
  const o = ovById(ED.sel); if (!o) return;
  const mode = $("#edCdMode").value, cur = lookOf(o).countdown || "";
  const once = /^(\d{4})-(\d{2})-(\d{2})[ T](.+)$/.exec(cur), yearly = /^(\d{2})-(\d{2})[ T](.+)$/.exec(cur);
  let v = "timer";
  if (mode === "once") {   // keep the day from a yearly target (its next one), else tomorrow at noon
    const now = new Date();
    if (yearly) {
      let y = now.getFullYear();
      if (new Date(`${y}-${yearly[1]}-${yearly[2]}T${yearly[3]}`) < now) y++;
      v = `${y}-${yearly[1]}-${yearly[2]} ${yearly[3]}`;
    } else {
      const t = new Date(now.getTime() + 86400e3);
      v = `${t.getFullYear()}-${pad2(t.getMonth() + 1)}-${pad2(t.getDate())} 12:00`;
    }
  } else if (mode === "yearly") v = once ? `${once[2]}-${once[3]} ${once[4]}` : "01-01 00:00";
  edit(ED.sel, { countdown: v });
}

function cdPickerChange() {
  const v = cdTargetFromPicker($("#edCdMode").value);
  if (v) edit(ED.sel, { countdown: v });
  else $("#edCdTarget").textContent = "(pick a date and a time)";
}

function cdLenChange() {
  const n = (s, max) => Math.min(max, Math.max(0, Math.round(Number($(s).value) || 0)));
  const len = n("#edCdH", 23) * 3600 + n("#edCdM", 59) * 60 + n("#edCdS", 59);
  if (len > 0) { ED.cdLen[ED.sel] = len; edRender(); }
}

// running state of the selected countdown, from the Time card's 2-second poll (time.js)
function cdStatus() {
  const box = $("#edCdRun"); if (!box || typeof TM === "undefined") return;
  const c = (TM.cds || []).find((x) => x.id === ED.sel);
  box.textContent = !c ? "" : c.text ? `showing "${c.text}"` : c.started ? "running" : "not running";
  if (!$("#edCdAtBox").hidden) {
    const b = cdBackAt(ED.cdAt[ED.sel]);
    $("#edCdAtLeft").textContent = b ? `in ${cdLeft(b.left, "auto")}${b.tomorrow ? " (tomorrow)" : ""}` : "pick a time";
  }
}

// -- editing ----------------------------------------------------------------------------------------------------------
function edit(id, patch) {
  const d = (ED.draft[id] = { ...(ED.draft[id] || {}) });
  if ("pos" in patch) { delete d.x; delete d.y; }
  if ("x" in patch || "y" in patch) { delete d.pos; delete d.margin; }
  Object.assign(d, patch);
  edRender();
  schedulePreview();
}

function schedulePreview() {
  if (!$("#edAuto").checked) return;
  clearTimeout(ED.timer);
  ED.timer = setTimeout(preview, 700);
}

async function preview() {
  clearTimeout(ED.timer);
  try {
    if (!dirty()) {
      if (ED.previewing || ED.data.preview) await api("DELETE", "/v1/overlays/preview");
      ED.previewing = false;
    } else {
      await api("POST", "/v1/overlays/preview", { overlays: clean(ED.draft) });
      ED.previewing = true;
    }
  } catch (e) { toast(e.message, true); }
  edRender();
}

const num = (sel) => Math.round(Number($(sel).value));
$("#edMargin").addEventListener("change", () => edit(ED.sel, { margin: Math.max(0, num("#edMargin")) }));
for (const s of ["#edX", "#edY"]) $(s).addEventListener("change", () => {
  const o = ovById(ED.sel), L = lookOf(o);
  edit(ED.sel, { x: num("#edX"), y: num("#edY"), align: L.pos ? alignOfPos(L.pos) : L.align || "left" });
});
$("#edCenterRow").addEventListener("click", () => {
  const p = placeOf(ovById(ED.sel));
  edit(ED.sel, { x: Math.round(ED.data.panel.width / 2), y: Math.round(p.y), align: "center" });
});
$("#edSize").addEventListener("input", () => { $("#edSizeOut").textContent = $("#edSize").value; edit(ED.sel, { size: num("#edSize") }); });
$("#edColor").addEventListener("change", () => edit(ED.sel, { color: $("#edColor").value.toUpperCase() }));
$("#edFont").addEventListener("change", () => edit(ED.sel, { font: $("#edFont").value }));
const shadowVal = () => $("#edShadowOn").checked ? fmtColor($("#edShadow").value, $("#edShadowA").value) : "";
const boxVal = () => $("#edBoxOn").checked ? fmtColor($("#edBox").value, $("#edBoxA").value) : "";
for (const s of ["#edShadowOn", "#edShadow", "#edShadowA"]) $(s).addEventListener("change", () => edit(ED.sel, { shadow: shadowVal() }));
for (const s of ["#edBoxOn", "#edBox", "#edBoxA"]) $(s).addEventListener("change", () => edit(ED.sel, { box: boxVal() }));
$("#edFmtPick").addEventListener("change", () => { if ($("#edFmtPick").value) edit(ED.sel, { clock: $("#edFmtPick").value }); else $("#edFmt").focus(); });
$("#edFmt").addEventListener("input", () => fmtSample(ED.sel, $("#edFmt").value));
$("#edFmt").addEventListener("change", () => { if ($("#edFmt").value.trim()) edit(ED.sel, { clock: $("#edFmt").value }); });
const cdField = (sel, key, conv) => $(sel).addEventListener("change", () => edit(ED.sel, { [key]: conv ? conv($(sel).value) : $(sel).value }));
$("#edCdMode").addEventListener("change", cdModeChange);
for (const s of ["#edCdDate", "#edCdTime", "#edCdMonth", "#edCdDay", "#edCdYTime"]) $(s).addEventListener("change", cdPickerChange);
for (const s of ["#edCdH", "#edCdM", "#edCdS"]) $(s).addEventListener("change", cdLenChange);
$("#edCdHow").addEventListener("change", () => edRender());
$("#edCdAt").addEventListener("change", () => { ED.cdAt[ED.sel] = $("#edCdAt").value; edRender(); });
$("#edCdGo").addEventListener("click", async () => {
  const id = ED.sel;
  if ($("#edCdHow").value === "at") {
    const b = cdBackAt(ED.cdAt[id]); if (!b) return;
    await act(`${id}: until ${ED.cdAt[id]}`, "POST", `/v1/countdown/${encodeURIComponent(id)}`, { until: b.until });
  } else {
    const len = cdLenOf(id);
    await act(`${id}: ${cdLeft(len, "auto")}`, "POST", `/v1/countdown/${encodeURIComponent(id)}`, { seconds: len });
  }
  if (typeof tmLoad === "function") setTimeout(tmLoad, 300);
});
cdField("#edCdTemplate", "template"); cdField("#edCdStyle", "style");
cdField("#edCdEnd", "end_text"); cdField("#edCdHold", "end_hold", (v) => Math.max(0, Math.round(Number(v) || 0)));
cdField("#edCdAlert", "end_alert");
for (const s of ["#edCdTemplate", "#edCdStyle", "#edCdEnd"]) $(s).addEventListener("input", () => {
  const o = ovById(ED.sel); if (!o) return;
  const L = { ...lookOf(o), template: $("#edCdTemplate").value, style: $("#edCdStyle").value, end_text: $("#edCdEnd").value };
  $("#edCdSample").textContent = cdSample(L);
});
$("#edBase").addEventListener("click", () => { ED.draft[ED.sel] = {}; edRender(); schedulePreview(); });
$("#edShow").addEventListener("change", async () => {
  await act(($("#edShow").checked ? "Showing " : "Hiding ") + ED.sel, "POST", `/v1/overlay/${encodeURIComponent(ED.sel)}/${$("#edShow").checked ? "show" : "hide"}`);
  edLoad();
});
$("#edPreset").addEventListener("change", async () => { await act("Preset " + $("#edPreset").value, "POST", "/v1/overlays/preset", { name: $("#edPreset").value }); edLoad(); });
$("#edAuto").addEventListener("change", () => { edRender(); if ($("#edAuto").checked && dirty()) preview(); });
$("#edPreviewBtn").addEventListener("click", preview);
$("#edUndo").addEventListener("click", async () => {
  clearTimeout(ED.timer);
  ED.draft = clone(ED.saved);
  try { await api("DELETE", "/v1/overlays/preview"); } catch (e) { toast(e.message, true); }
  ED.previewing = false; toast("Back to the saved look"); edLoad();
  setTimeout(() => edLoad(true), 700);   // the box drops the preview a moment after answering
});
$("#edSave").addEventListener("click", async () => {
  clearTimeout(ED.timer);   // a preview still waiting would land after the save and show unsaved changes again
  try {
    await api("PUT", "/v1/settings/overlays", { overlays: clean(ED.draft) });
    ED.previewing = false; toast("Overlays saved");
    ED.saved = clone(ED.draft); ED.data.preview = false; edRender();   // the reload runs a moment later on the box
    setTimeout(() => edLoad(true), 800);
    if (typeof loadSettings === "function") loadSettings();
  } catch (e) { toast(e.message, true); }
});

// -- dragging on the live view ------------------------------------------------------------------------------------------
function dragStart(ev, id) {
  ED.sel = id;
  if (!session.logged_in) { edRender(); return; }
  const o = ovById(id), p = placeOf(o), box = ev.currentTarget;
  ev.preventDefault();
  box.setPointerCapture(ev.pointerId);
  const scale = $("#edStage").getBoundingClientRect().width / ED.data.panel.width;
  ED.drag = { id, box, sx: ev.clientX, sy: ev.clientY, x0: p.x, y0: p.y, p, scale, moved: false, out: null };
  box.classList.add("dragging");
  box.onpointermove = dragMove;
  box.onpointerup = box.onpointercancel = dragEnd;
}
function dragMove(ev) {
  const g = ED.drag; if (!g) return;
  const { width: W, height: H } = ED.data.panel, { tw, th, L } = g.p;
  const dx = (ev.clientX - g.sx) / g.scale, dy = (ev.clientY - g.sy) / g.scale;
  if (Math.abs(dx) + Math.abs(dy) > 3) g.moved = true;
  let x = Math.min(Math.max(g.x0 + dx, 0), Math.max(0, W - tw)), y = Math.min(Math.max(g.y0 + dy, 0), Math.max(0, H - th));
  const m = L.pos ? Number(L.margin) || 0 : 24;
  let snap = null, best = SNAP_PX;
  for (const name of POS) {
    const a = anchor(name, m, W, H, tw, th), dist = Math.hypot(a.x - x, a.y - y);
    if (dist < best) { best = dist; snap = { name, ...a }; }
  }
  // not at a pos spot: snap sideways only (any height) to the middle line or a side margin, which also sets align
  let line = null;
  if (!snap) {
    const lines = [["center", (W - tw) / 2], ["left", 24], ["right", W - tw - 24]];
    let bx = SNAP_PX / 2;
    for (const [a, lx] of lines) if (Math.abs(lx - x) < bx) { bx = Math.abs(lx - x); line = a; x = lx; }
  }
  const align = line || (L.pos ? alignOfPos(L.pos) : L.align || "left");
  if (snap) { x = snap.x; y = snap.y; }
  g.out = snap ? { pos: snap.name, margin: m, align: alignOfPos(snap.name) }
    : { x: anchorX(x, tw, align), y: Math.round(y), align };
  g.box.style.left = (x / W * 100) + "%"; g.box.style.top = (y / H * 100) + "%";
  g.box.querySelector("span").textContent = g.id + (snap ? " · " + snap.name : line ? ` · ${line === "center" ? "middle" : line} line` : ` · ${Math.round(x)}, ${Math.round(y)}`);
}
function dragEnd() {
  const g = ED.drag; ED.drag = null;
  if (!g) return;
  g.box.classList.remove("dragging");
  if (g.moved && g.out) edit(g.id, g.out); else edRender();
}

// -- loading ----------------------------------------------------------------------------------------------------------
async function edLoad(resetDraft) {
  let data;
  try { data = await api("GET", "/v1/overlays/editor"); } catch (e) { return; }
  const first = !ED.data;
  ED.data = data;
  ED.previewing = data.preview;
  const saved = Object.fromEntries(data.overlays.map((o) => [o.id, o.saved || {}]));
  if (first || resetDraft || !dirty()) { ED.saved = saved; ED.draft = clone(saved); } else ED.saved = saved;
  if (!ED.sel || !ovById(ED.sel)) ED.sel = data.overlays.length ? data.overlays[0].id : null;
  if (!ED.data.overlays.length) $("#edHint").textContent = "No overlays in config.toml yet: add [[overlay]] tables there first (docs/CONFIG.md).";
  if (!ED.drag) edRender();
}

function edOpen(open) {
  $("#edBody").hidden = !open;
  $("#edToggle").textContent = open ? "Close editor" : "Edit overlays";
  $("#edToggle").setAttribute("aria-expanded", String(open));
  try { localStorage.setItem("marakey-editor", open ? "1" : ""); } catch (e) { /* private mode */ }
  if (open) edRender();
}
$("#edToggle").addEventListener("click", () => edOpen($("#edBody").hidden));
try { edOpen(localStorage.getItem("marakey-editor") === "1"); } catch (e) { edOpen(false); }

(async function edStart() {
  try { ED.fonts = (await api("GET", "/v1/fonts")).fonts; } catch (e) { ED.fonts = []; }
  await edLoad(true);
  setInterval(() => { if (!document.hidden && !ED.drag) edLoad(); }, 15000);
})();
