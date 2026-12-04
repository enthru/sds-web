"use strict";
// "All scope functions" panel, rendered from /api/features/schema.

const Feat = (() => {
  let schema = null;
  let current = null;       // group id
  let data = null;          // last /group/<id> reply
  let busy = false;         // a write is in flight: don't overwrite inputs
  const formDraft = {};     // formId -> values being edited (unsent)

  const UNIT_SI = { "s": "s", "V": "V", "Hz": "Hz", "s/дел": "s", "s/div": "s" };

  function fmtVal(s, v) {
    if (v === null || v === undefined) return "—";
    if (s.kind === "num") return UNIT_SI[s.unit] ? si(v, UNIT_SI[s.unit]) : `${+v.toPrecision(6)}${s.unit ? " " + s.unit : ""}`;
    if (s.kind === "int") return `${v}${s.unit ? " " + s.unit : ""}`;
    return String(v);
  }
  function parseInput(kind, unit, text) {
    const v = UNIT_SI[unit] ? parseSI(text) : parseFloat(String(text).replace(",", "."));
    if (!isFinite(v)) throw new Error("не число");
    return kind === "int" ? Math.round(v) : v;
  }
  function el(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e[k] = v;
      else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
    }
    for (const c of kids.flat()) if (c != null) e.append(c);
    return e;
  }
  function note(msg, bad = false) {
    const n = $("#featNote");
    if (!n) return;
    n.textContent = msg || "";
    n.className = "feat-note" + (bad ? " bad" : "");
  }
  async function post(path, body) {
    busy = true;
    try {
      const r = await api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      return r;
    } finally { busy = false; }
  }

  // ------------------------------------------------------------ widgets
  function settingRow(s) {
    const v = data?.settings?.[s.id];
    const row = el("div", { class: "frow", "data-id": s.id });
    const lab = el("span", { class: "lbl", text: s.label });
    if (s.help || s.requires) lab.title = [s.help, s.requires && `Требует: ${s.requires}`].filter(Boolean).join("\n");
    row.append(lab);
    let ctl;
    if (s.readonly) {
      ctl = el("span", { class: "val mono", text: fmtVal(s, v) });
    } else if (s.kind === "bool") {
      const inp = el("input", { type: "checkbox" });
      inp.checked = !!v;
      inp.onchange = () => setValue(s, inp.checked);
      ctl = el("label", { class: "switch" }, inp, el("span"));
    } else if (s.kind === "enum") {
      ctl = el("select", {}, s.options.map(o => el("option", { value: o.value, text: o.label })));
      ctl.value = v ?? "";
      ctl.onchange = () => setValue(s, ctl.value);
    } else {
      ctl = el("input", { class: "num mono", type: "text", inputmode: "decimal", value: fmtVal(s, v) });
      ctl.onchange = () => {
        try { setValue(s, parseInput(s.kind, s.unit, ctl.value)); }
        catch (e) { note(`${s.label}: ${e.message}`, true); }
      };
    }
    row.append(ctl);
    if (s.requires) row.append(el("span", { class: "req", title: `Требует: ${s.requires}`, text: "ⓘ" }));
    return row;
  }

  function fieldVisible(f, values, fields) {
    if (!f.show_if) return true;
    return Object.entries(f.show_if).every(([k, allowed]) => {
      const ctrl = fields.find(x => x.name === k);
      if (ctrl && !fieldVisible(ctrl, values, fields)) return false;
      return allowed.map(String).includes(String(values[k]));
    });
  }

  function formCard(f) {
    const server = data?.forms?.[f.id] || {};
    const defaults = Object.fromEntries(f.fields.map(x => [x.name, x.default]));
    const values = Object.assign({}, defaults, server, formDraft[f.id] || {});
    const card = el("div", { class: "fcard" }, el("h4", { text: f.title }));
    const body = el("div", { class: "fform" });
    const render = () => {
      body.innerHTML = "";
      for (const fl of f.fields) {
        if (!fieldVisible(fl, values, f.fields)) continue;
        let ctl;
        if (fl.kind === "enum") {
          ctl = el("select", {}, fl.options.map(o => el("option", { value: o.value, text: o.label })));
          ctl.value = String(values[fl.name]);
          ctl.onchange = () => { values[fl.name] = ctl.value; formDraft[f.id] = values; render(); };
        } else if (fl.kind === "bool") {
          ctl = el("input", { type: "checkbox" });
          ctl.checked = !!values[fl.name];
          ctl.onchange = () => { values[fl.name] = ctl.checked; formDraft[f.id] = values; };
        } else if (fl.kind === "text") {
          ctl = el("input", { class: "num mono", type: "text", value: values[fl.name] ?? "" });
          ctl.onchange = () => { values[fl.name] = ctl.value; formDraft[f.id] = values; };
        } else {
          const shown = UNIT_SI[fl.unit] ? si(values[fl.name], UNIT_SI[fl.unit]) : String(values[fl.name] ?? "");
          ctl = el("input", { class: "num mono", type: "text", inputmode: "decimal", value: shown });
          ctl.onchange = () => {
            try { values[fl.name] = parseInput(fl.kind, fl.unit, ctl.value); formDraft[f.id] = values; note(""); }
            catch (e) { note(`${fl.label}: ${e.message}`, true); }
          };
        }
        body.append(el("div", { class: "frow" },
          el("span", { class: "lbl", text: fl.label + (fl.unit && !UNIT_SI[fl.unit] ? `, ${fl.unit}` : "") }), ctl));
      }
      const btn = el("button", { class: "btn small primary", text: "Применить" });
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const r = await post("/api/features/form", { id: f.id, values });
          delete formDraft[f.id];
          note(`Отправлено: ${r.sent.join(" · ")}`);
          await load(true);
        } catch (e) { note(e.message, true); }
        finally { btn.disabled = false; }
      };
      body.append(el("div", { class: "factions" }, btn));
    };
    render();
    card.append(body);
    if (f.help) card.append(el("p", { class: "fhelp", text: f.help }));
    return card;
  }

  function actionButton(a) {
    const wrap = el("div", { class: "frow act" });
    let argInp = null;
    if (a.arg) {
      argInp = el("input", { class: "num mono", type: "number", min: a.arg.min, max: a.arg.max, value: a.arg.min, style: "width:64px" });
      wrap.append(el("span", { class: "lbl", text: a.arg.label }), argInp);
    }
    const btn = el("button", { class: "btn small", text: a.label });
    const run = async () => {
      btn.disabled = true;
      try {
        const r = await post("/api/features/action", { id: a.id, arg: argInp ? Number(argInp.value) : null });
        note(`Выполнено: ${r.sent.join(" · ")}`);
        await load(true);
        if (typeof refreshState === "function") refreshState();
      } catch (e) { note(e.message, true); }
      finally { btn.disabled = false; }
    };
    btn.onclick = () => {
      if (!a.confirm) return run();
      // inline confirm instead of window.confirm()
      const yes = el("button", { class: "btn small danger", text: "Да" });
      const no = el("button", { class: "btn small", text: "Нет" });
      const box = el("span", { class: "confirm" }, el("span", { text: a.confirm + " " }), yes, no);
      btn.replaceWith(box);
      yes.onclick = () => { box.replaceWith(btn); run(); };
      no.onclick = () => box.replaceWith(btn);
    };
    wrap.append(btn);
    return wrap;
  }

  async function setValue(s, value) {
    try {
      const r = await post(`/api/features/set?lang=${I18N.lang}`, { id: s.id, value });
      const same = r.value === value || (typeof value === "number" && r.value != null && Math.abs(r.value - value) <= Math.abs(value) * 0.02 + 1e-12);
      if (same) note(`${s.label}: ${fmtVal(s, r.value)}`);
      else note(`${s.label}: прибор оставил ${fmtVal(s, r.value)}` + (r.requires ? ` — требуется: ${r.requires}` : " (значение вне допустимого?)"), true);
      await load(true);
      if (typeof refreshState === "function") refreshState();
    } catch (e) { note(e.message, true); }
  }

  // ----------------------------------------------------- group specials
  function extras(group) {
    const x = data?.extra || {};
    const out = [];
    if (group === "measure") {
      const rows = (x.custom || []).map(m => el("tr", {},
        el("td", { text: NAMES[m.source] || m.source }), el("td", { text: m.param }),
        el("td", { class: "mono", text: m.value == null ? "—" : si(m.value, "") })));
      out.push(el("div", { class: "fcard" }, el("h4", { text: "Измерения на экране прибора" }),
        rows.length ? el("table", { class: "ftable" }, rows) : el("p", { class: "fhelp", text: "Нет" }),
        ...(x.stats?.length ? [el("h4", { text: "Статистика" }), el("pre", { class: "mono fpre", text: x.stats.map(s => `${s.slot}: ${s.raw}`).join("\n") })] : [])));
      if (x.delays?.length) {
        out.push(el("div", { class: "fcard" }, el("h4", { text: "Межканальные" }),
          el("table", { class: "ftable" }, x.delays.map(d => el("tr", {},
            el("td", { text: d.pair }), el("td", { text: d.type }),
            el("td", { class: "mono", text: d.value == null ? "—" : (d.type === "PHA" ? `${d.value.toFixed(2)}°` : si(d.value, "s")) }))))));
      }
    }
    if (group === "cursor" && x.values && Object.keys(x.values).length) {
      out.push(el("div", { class: "fcard" }, el("h4", { text: "Значения курсоров" }),
        el("pre", { class: "mono fpre", text: Object.entries(x.values).map(([k, v]) => `${k}: ${v}`).join("\n") })));
    }
    if (group === "history" && x.frames != null) {
      const cur = data.settings.fram;
      out.push(el("p", { class: "fhelp", text: `Кадр ${cur}. После включения истории прибор показывает число сохранённых кадров.` }));
    }
    if (group === "save") {
      const up = el("input", { type: "file", accept: ".xml,application/xml" });
      up.onchange = async () => {
        const f = up.files[0];
        if (!f) return;
        try {
          busy = true;
          const r = await fetch("/api/features/setup.xml", { method: "POST", body: await f.arrayBuffer() });
          const j = await r.json();
          if (!r.ok) throw new Error(j.error || j.detail);
          note(`Настройки загружены в прибор (${j.bytes} байт)`);
          if (typeof refreshState === "function") refreshState();
        } catch (e) { note(e.message, true); }
        finally { busy = false; up.value = ""; }
      };
      out.push(el("div", { class: "fcard" }, el("h4", { text: "Файл настроек" }),
        el("div", { class: "frow" }, el("a", { class: "btn small", href: "/api/features/setup.xml", text: "Скачать настройки прибора (.xml)" })),
        el("div", { class: "frow" }, el("span", { class: "lbl", text: "Загрузить .xml в прибор" }), up),
        el("p", { class: "fhelp", text: "Полный снимок всех настроек. Можно хранить у себя и возвращать прибор в нужное состояние." })));
    }
    return out;
  }

  // ------------------------------------------------------------- render
  function render() {
    const body = $("#featBody");
    if (!schema || !current) return;
    if (busy) return;
    // keep focus/edits: don't re-render while an input inside has focus
    if (body.contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName)) {
      // still update read-only values
      for (const s of schema.settings.filter(s => s.group === current && s.readonly)) {
        const v = body.querySelector(`.frow[data-id="${CSS.escape(s.id)}"] .val`);
        if (v) v.textContent = fmtVal(s, data?.settings?.[s.id]);
      }
      return;
    }
    body.innerHTML = "";
    const settings = schema.settings.filter(s => s.group === current);
    const sections = {};
    for (const s of settings) (sections[s.section || ""] ||= []).push(s);
    const grid = el("div", { class: "fgrid" });
    for (const [sec, list] of Object.entries(sections)) {
      grid.append(el("div", { class: "fcard" }, sec ? el("h4", { text: sec }) : null, list.map(settingRow)));
    }
    for (const f of schema.forms.filter(f => f.group === current)) grid.append(formCard(f));
    const acts = schema.actions.filter(a => a.group === current);
    if (acts.length) grid.append(el("div", { class: "fcard" }, el("h4", { text: "Действия" }), acts.map(actionButton)));
    extras(current).forEach(x => grid.append(x));
    body.append(el("div", { id: "featNote", class: "feat-note" }), grid);
  }

  async function load(force = false) {
    if (!current) return;
    try {
      const fresh = await api(`/api/features/group/${current}`);
      // re-render only on change: rebuilding the DOM every poll would yank
      // controls out from under the pointer
      const changed = JSON.stringify(fresh) !== JSON.stringify(data);
      data = fresh;
      if (changed || force) render();
    } catch (e) {
      if (force) note(e.message, true);
    }
  }

  let last = null;  // group the chevron reopens
  function open(id) {
    current = id;
    if (id) { last = id; try { localStorage.setItem("featGroup", id); } catch (_) {} }
    $$("#featTabs .tab").forEach(t => t.classList.toggle("active", t.dataset.g === current));
    const fold = $("#featFold");
    fold.classList.toggle("open", !!current);
    fold.title = current ? "Свернуть панель" : "Развернуть панель";
    fold.setAttribute("aria-expanded", current ? "true" : "false");
    document.body.classList.toggle("feat-hidden", !current);
    $("#featBody").innerHTML = current ? '<p class="fhelp">Загрузка…</p>' : "";
    data = null;
    if (current) load(true);
    if (typeof draw === "function") requestAnimationFrame(draw);
  }

  async function init() {
    try { schema = await api(`/api/features/schema?lang=${I18N.lang}`); }
    catch (_) { setTimeout(init, 3000); return; }
    const tabs = $("#featTabs");
    tabs.append(el("span", { class: "feat-title", text: "Функции прибора" }));
    for (const g of schema.groups) {
      const b = el("button", { class: "tab", text: g.label, "data-g": g.id });
      b.onclick = () => open(current === g.id ? null : g.id);
      tabs.append(b);
    }
    const fold = el("button", { class: "feat-fold", id: "featFold", type: "button" });
    fold.innerHTML = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M4 10l4-4 4 4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    fold.onclick = () => open(current ? null : (last || schema.groups[0].id));
    // drawer handle centred on the divider above the panel
    $("#feat").prepend(el("div", { class: "feat-handle" }, fold));
    try {
      const saved = localStorage.getItem("featGroup");
      if (saved && schema.groups.some(g => g.id === saved)) last = saved;
    } catch (_) {}
    open(null);
    // poll the open group gently
    setInterval(() => { if (current && !document.hidden && !busy && !offline) load(); }, 2000);
  }
  init();
  return { reload: () => load(true) };
})();
