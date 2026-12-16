// Mara Key web page: the Holidays card: holiday versions on/off, each holiday on/off + its dates, preview.
// Uses api/act/toast/el/session from app.js. API: GET /v1/holidays, PUT /v1/settings/holidays, POST /v1/holidays/preview.
"use strict";
const HO = { data: null, draft: null, open: {}, dirty: false };
const HO_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function hoDay(iso) {   // "2030-12-01" -> "Dec 1"
  if (!iso) return "";
  const [, m, d] = iso.split("-").map(Number);
  return `${HO_MONTHS[m - 1]} ${d}`;
}

function hoDraftFrom(d) {
  return { on: d.on, skip: d.holidays.filter((h) => !h.on).map((h) => h.name),
           dates: Object.fromEntries(d.holidays.filter((h) => h.dates && !h.custom).map((h) => [h.name, h.dates])),
           custom: Object.fromEntries(d.holidays.filter((h) => h.custom).map((h) => [h.name, { title: h.title, dates: h.dates }])) };
}

function hoSlug(title) {   // "Game day!" -> "game-day" (the id in file names: island-cay@game-day.mp4)
  return title.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 32);
}

function hoRender() {
  const d = HO.data, can = session.logged_in;
  if (!d) return;
  const dr = HO.draft;
  const pv = d.preview;
  const now = $("#hoNow");
  if (pv) {
    const stop = el("button", "act ghost small-btn", "Stop preview");
    stop.type = "button"; stop.disabled = !can;
    stop.addEventListener("click", () => hoAct("preview stopped", ""));
    now.replaceChildren(`Previewing ${d.now ? d.now.title : pv.name} (${Math.ceil(pv.left_s / 60)} min left) `, stop);
  } else {
    now.textContent = d.now ? `On now: ${d.now.title} (until ${hoDay(d.now.until)})` : (d.on ? "No holiday today" : "Off");
  }
  $("#hoOn").checked = dr.on;
  $("#hoOn").disabled = !can;
  $("#hoSave").disabled = !can || !HO.dirty;
  $("#hoReset").disabled = !can || !Object.keys(dr.dates).length;
  if (document.activeElement && document.activeElement.matches("#hoList input")) return;   // don't fight typing
  const items = d.holidays.map((h) => {
    const on = !dr.skip.includes(h.name);
    const li = el("li", (on && dr.on ? "" : "off") + (d.now && d.now.name === h.name ? " now" : ""));
    const box = el("input");
    box.type = "checkbox"; box.checked = on; box.disabled = !can || !dr.on; box.title = `${h.title} on/off`;
    box.addEventListener("change", () => {
      dr.skip = box.checked ? dr.skip.filter((n) => n !== h.name) : [...dr.skip, h.name];
      hoChanged();
    });
    const mine = dr.custom[h.name];
    const own = mine ? mine.dates : dr.dates[h.name];
    const when = mine ? `${hoDay(h.start)} to ${hoDay(h.end)} · yours, files end in @${h.name}`
      : own ? `your dates ${own.replace("..", " to ")}` : h.start ? `${hoDay(h.start)} to ${hoDay(h.end)}` : "";
    const vars = (d.variants[h.name] || []).length;
    const name = el("span", "name", h.title);
    name.append(el("small", "muted", `${when}${h.computed ? " (moves each year)" : ""} · ${vars ? `${vars} scene${vars > 1 ? "s" : ""}` : "no scenes yet"}`));
    const datesBtn = el("button", "act ghost small-btn", HO.open[h.name] ? "Done" : "Dates");
    datesBtn.type = "button"; datesBtn.disabled = !can;
    datesBtn.addEventListener("click", () => { HO.open[h.name] = !HO.open[h.name]; hoRender(); });
    const prev = el("button", "act small-btn", "Preview");
    prev.type = "button"; prev.disabled = !can || !vars; prev.title = "play its scenes for 10 minutes (dates untouched)";
    prev.addEventListener("click", () => hoAct(`previewing ${h.title}`, h.name));
    li.append(box, name, datesBtn, prev);
    if (mine) {
      const del = el("button", "act ghost small-btn", "Delete");
      del.type = "button"; del.disabled = !can;
      del.title = "remove this holiday (its files stay in Art)";
      del.addEventListener("click", () => {
        if (!confirm(`Delete ${h.title}? Its files stay on the Art card.`)) return;
        delete dr.custom[h.name]; dr.skip = dr.skip.filter((n) => n !== h.name); hoChanged();
      });
      li.append(del);
    }
    if (HO.open[h.name]) {
      const [from, to] = (own || (h.computed ? "" : h.default)).split("..");
      const row = el("div", "ho-dates small");
      const a = el("input"), b = el("input");
      for (const [inp, v, ph] of [[a, from, "MM-DD"], [b, to, "MM-DD"]]) {
        inp.value = v || ""; inp.placeholder = ph; inp.maxLength = 5; inp.disabled = !can;
        inp.pattern = "[0-1][0-9]-[0-3][0-9]"; inp.inputMode = "numeric";
        inp.addEventListener("input", () => {
          if (/^\d\d-\d\d$/.test(a.value) && /^\d\d-\d\d$/.test(b.value)) {
            if (mine) mine.dates = `${a.value}..${b.value}`; else dr.dates[h.name] = `${a.value}..${b.value}`;
          }
          hoChanged(false);
        });
      }
      row.append("from", a, "to", b);
      if (!mine) {
        const def = el("button", "act ghost small-btn", "Built-in");
        def.type = "button"; def.disabled = !can || !own;
        def.title = `back to ${h.default}`;
        def.addEventListener("click", () => { delete dr.dates[h.name]; hoChanged(); });
        row.append(def, el("span", "muted", h.computed ? `built-in: ${h.default}` : `built-in ${h.default.replace("..", " to ")}`));
      }
      li.append(row);
    }
    return li;
  });
  // your own holidays not saved yet (added on this page): listed until Save
  for (const [id, c] of Object.entries(dr.custom)) {
    if (d.holidays.some((h) => h.name === id)) continue;
    const li = el("li", "");
    const name = el("span", "name", c.title);
    name.append(el("small", "muted", `${c.dates.replace("..", " to ")} · new, not saved yet · files end in @${id}`));
    const del = el("button", "act ghost small-btn", "Remove");
    del.type = "button";
    del.addEventListener("click", () => { delete dr.custom[id]; hoChanged(); });
    li.append(name, del);
    items.push(li);
  }
  $("#hoList").replaceChildren(...items);
  $("#hoAddGo").disabled = !can;
}

function hoChanged(redraw = true) {
  HO.dirty = true;
  $("#hoErr").textContent = "";
  if (redraw) hoRender(); else $("#hoSave").disabled = !session.logged_in;
}

async function hoAct(label, name) {
  await act(label, "POST", "/v1/holidays/preview", { name });
  setTimeout(hoLoad, 400);
}

async function hoLoad() {
  if (document.hidden) return;
  try { HO.data = await api("GET", "/v1/holidays"); } catch (e) { return; }
  if (!HO.dirty) HO.draft = hoDraftFrom(HO.data);
  hoRender();
}

$("#hoAddGo").addEventListener("click", () => {
  const t = $("#hoAddTitle").value.trim(), a = $("#hoAddFrom").value.trim(), b = $("#hoAddTo").value.trim() || a;
  const id = hoSlug(t);
  if (!t || !id) { toast("Give it a name", true); return; }
  if (!/^\d\d-\d\d$/.test(a) || !/^\d\d-\d\d$/.test(b)) { toast("Dates as MM-DD, e.g. 03-04", true); return; }
  if (HO.draft.custom[id] || HO.data.holidays.some((h) => h.name === id)) { toast(`There is already a holiday called ${id}`, true); return; }
  HO.draft.custom[id] = { title: t, dates: `${a}..${b}` };
  $("#hoAddTitle").value = $("#hoAddFrom").value = $("#hoAddTo").value = "";
  hoChanged();
});
$("#hoOn").addEventListener("change", () => { HO.draft.on = $("#hoOn").checked; hoChanged(); });
$("#hoReset").addEventListener("click", () => { HO.draft.dates = {}; hoChanged(); });
$("#hoForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  try {
    await api("PUT", "/v1/settings/holidays", HO.draft);
    HO.dirty = false; HO.open = {}; toast("Holidays saved");
    setTimeout(hoLoad, 800);
  } catch (e) { $("#hoErr").textContent = e.message; toast(e.message, true); }
});

(async function hoStart() {
  await hoLoad();
  setInterval(hoLoad, 1000 * 10);
})();
