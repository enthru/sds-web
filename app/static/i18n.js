"use strict";
// UI language. The page is written in Russian; for English every Russian text
// that lands in the DOM (text, title, placeholder, alt) is swapped through the
// table below as soon as it appears, so the rest of the code needs no changes.
// Strings with values inside go through PATTERNS. The feature panel's labels
// come from /api/features/schema already in the page's language (app/i18n.py).

const I18N = (() => {
  const KEY = "lang";
  let lang = null;
  try { lang = localStorage.getItem(KEY); } catch (_) {}
  if (lang !== "ru" && lang !== "en") lang = /^ru\b/i.test(navigator.language || "") ? "ru" : "en";
  document.documentElement.lang = lang;

  const EN = {
    // ---- header, view, side panel (index.html, app.js)
    "подключение…": "connecting…",
    "Осциллограмма": "Waveform",
    "Экран прибора": "Scope screen",
    "Экран осциллографа": "Scope screen",
    "PNG экрана": "Screen PNG",
    "CSV (полная запись)": "CSV (full record)",
    "Клик по графику ставит курсор A, второй клик курсор B, Esc сбрасывает":
      "Click the plot to set cursor A, click again for cursor B, Esc clears",
    "Оффлайн": "Offline",
    "Осциллограф недоступен (выключен?). Подключусь сам, как только он появится.":
      "Scope unreachable (switched off?). Will reconnect as soon as it is back.",
    "Развёртка": "Timebase",
    "Время/дел": "Time/div",
    "Задержка": "Delay",
    "Сбор данных": "Acquisition",
    "Режим": "Mode",
    "Обычный": "Normal",
    "Пиковый детектор": "Peak detect",
    "Усреднение": "Average",
    "Усреднений": "Averages",
    "Память": "Memory",
    "Интерполяция": "Interpolation",
    "линейная": "linear",
    "Синхронизация": "Trigger",
    "Источник": "Source",
    "Фронт": "Edge",
    "Нарастающий": "Rising",
    "Спадающий": "Falling",
    "Оба": "Both",
    "Уровень": "Level",
    "SCPI-консоль": "SCPI console",
    "Вкл/выкл": "On/off",
    "Вольт/дел": "Volts/div",
    "Смещение": "Offset",
    "Обнулить": "Zero",
    "Вход": "Input",
    "Щуп": "Probe",
    "Инв.": "Inv.",
    "Свернуть панель": "Collapse panel",
    "Развернуть панель": "Expand panel",
    "Загрузка…": "Loading…",

    // ---- feature panel (features.js); its labels come translated from the server
    "Функции прибора": "Scope functions",
    "Применить": "Apply",
    "Да": "Yes",
    "не число": "not a number",
    "Действия": "Actions",
    "Нет": "None",
    "Измерения на экране прибора": "Measurements on the scope screen",
    "Статистика": "Statistics",
    "Межканальные": "Channel to channel",
    "Значения курсоров": "Cursor values",
    "Файл настроек": "Setup file",
    "Скачать настройки прибора (.xml)": "Download scope setup (.xml)",
    "Загрузить .xml в прибор": "Upload .xml to the scope",
    "Полный снимок всех настроек. Можно хранить у себя и возвращать прибор в нужное состояние.":
      "A full snapshot of all settings. Keep it and bring the scope back to that state any time.",
  };

  // Texts with values inside. Captured parts are translated again when they
  // are themselves known strings (e.g. a requirement or a setting label).
  const PATTERNS = [
    [/^Требует: (.+)$/s, m => `Requires: ${t(m[1])}`],
    [/^Отправлено: (.+)$/s, m => `Sent: ${m[1]}`],
    [/^Выполнено: (.+)$/s, m => `Done: ${m[1]}`],
    [/^(.+): прибор оставил (.+?)(?: — требуется: (.+)| \(значение вне допустимого\?\))$/s,
      m => `${t(m[1])}: the scope kept ${m[2]}` + (m[3] ? ` — requires: ${t(m[3])}` : " (value out of range?)")],
    [/^Кадр (.+)\. После включения истории прибор показывает число сохранённых кадров\.$/s,
      m => `Frame ${m[1]}. With history on, the scope reports the number of stored frames.`],
    [/^Настройки загружены в прибор \((\d+) байт\)$/, m => `Setup loaded into the scope (${m[1]} bytes)`],
    [/^Сервер недоступен: (.*)$/s, m => `Server unreachable: ${m[1]}`],
    // "label, unit" as built by the feature panel ("X1, дел", "Скорость, бод")
    [/^([^,\n]+), ([^,\n]+)$/, m => `${t(m[1])}, ${t(m[2])}`],
  ];

  const CYR = /[А-Яа-яЁё]/;
  function t(s) {
    if (lang === "ru" || typeof s !== "string" || !CYR.test(s)) return s;
    const k = s.trim();
    if (EN[k] !== undefined) return s.replace(k, EN[k]);
    if (k.includes("\n") && !PATTERNS.some(([re]) => re.flags.includes("s") && re.test(k))) {
      return s.split("\n").map(t).join("\n");  // tooltip = help + requirement lines
    }
    for (const [re, f] of PATTERNS) {
      const m = k.match(re);
      if (m) return s.replace(k, f(m));
    }
    return s;
  }

  const ATTRS = ["title", "placeholder", "alt"];
  function fix(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const v = node.nodeValue, n = t(v);
      if (n !== v) node.nodeValue = n;
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    for (const a of ATTRS) {
      const v = node.getAttribute(a);
      if (v && CYR.test(v)) { const n = t(v); if (n !== v) node.setAttribute(a, n); }
    }
    for (const c of node.childNodes) fix(c);
  }

  function start() {
    const btn = document.getElementById("langBtn");
    if (btn) {
      btn.textContent = lang === "ru" ? "EN" : "RU";
      btn.title = lang === "ru" ? "Switch to English" : "Переключить на русский";
      btn.onclick = () => {
        try { localStorage.setItem(KEY, lang === "ru" ? "en" : "ru"); } catch (_) {}
        location.reload();
      };
    }
    if (lang === "ru") return;
    fix(document.body);
    document.title = t(document.title);
    new MutationObserver(muts => {
      for (const m of muts) {
        if (m.type === "characterData") fix(m.target);
        else if (m.type === "attributes") {
          const v = m.target.getAttribute(m.attributeName);
          if (v && CYR.test(v)) { const n = t(v); if (n !== v) m.target.setAttribute(m.attributeName, n); }
        }
        else m.addedNodes.forEach(fix);
      }
    }).observe(document.body, {
      subtree: true, childList: true, characterData: true,
      attributes: true, attributeFilter: ATTRS,
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();

  return { lang, t };
})();
