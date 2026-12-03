"use strict";
// UI language. The app is written in Russian; for English every Russian text
// that lands in the DOM (text, title, placeholder, alt) is swapped through the
// table below as soon as it appears, so the rest of the code needs no changes.
// Strings with values inside go through PATTERNS.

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

    // ---- feature panel: groups, common words (features.py, features.js)
    "Функции прибора": "Scope functions",
    "Измерения": "Measure",
    "Курсоры": "Cursors",
    "Опорные": "Reference",
    "Декодирование": "Decode",
    "История": "History",
    "Маска": "Mask",
    "Дисплей": "Display",
    "Каналы": "Channels",
    "Настройки": "Setups",
    "Система": "System",
    "Применить": "Apply",
    "Да": "Yes",
    "не число": "not a number",
    "Действия": "Actions",
    "Вкл": "On",
    "Выкл": "Off",
    "Нет": "None",
    "Тип": "Type",
    "Связь": "Coupling",
    "Уровни": "Levels",
    "Сеть": "AC line",
    "Канал": "Channel",
    "дел": "div",
    "бод": "baud",
    "бит/с": "bit/s",
    "s/дел": "s/div",

    // ---- requirements shown next to settings
    "функция math = FFT": "math function = FFT",
    "тест по маске включён": "mask test enabled",
    "тест по маске включён и маска создана (кнопка «Создать маску»)":
      "mask test enabled and a mask created (“Create mask” button)",
    "история включена": "history enabled",
    "ячейка сохранена (кнопка «Сохранить в ячейку»)": "slot saved (“Save to slot” button)",
    "zoom включён кнопкой на приборе": "zoom switched on with the key on the scope",

    // ---- channels
    "Единицы": "Units",
    "Вольты": "Volts",
    "Амперы (токовый щуп)": "Amps (current probe)",
    "Компенсация задержки": "Skew",
    "−100…+100 нс, выравнивание щупов разной длины": "−100…+100 ns, aligns probes of different length",

    // ---- timebase
    "Развёртка окна (zoom)": "Zoom timebase",
    "Не больше основной развёртки. Сам zoom включается кнопкой на приборе":
      "Not more than the main timebase. Zoom itself is switched on with the key on the scope",
    "Положение окна (zoom)": "Zoom position",
    "Действует, только когда на приборе включён zoom": "Only works while zoom is on at the scope",
    "Режим XY": "XY mode",

    // ---- trigger
    "ФНЧ (подавл. ВЧ)": "LF pass (HF reject)",
    "ФВЧ (подавл. НЧ)": "HF pass (LF reject)",
    "Верхний уровень C1": "Upper level C1",
    "Верхний уровень C2": "Upper level C2",
    "Для типов «фронт (slew)» и runt": "For slew and runt types",
    "Высота окна": "Window height",
    "Скорость нарастания": "Slew rate",
    "Импульс": "Pulse",
    "Интервал": "Interval",
    "Рант (runt)": "Runt",
    "Пропадание (dropout)": "Dropout",
    "Видео": "Video",
    "По шине (настройка ниже)": "Serial bus (set up below)",
    "короче T1": "shorter than T1",
    "длиннее T1": "longer than T1",
    "в диапазоне T1…T2": "within T1…T2",
    "вне диапазона T1…T2": "outside T1…T2",
    "Синхронизация по шине задаётся формой «Синхронизация по шине»":
      "Bus trigger is set in the “Bus trigger” form",
    "Тип синхронизации": "Trigger type",
    "Задержка повтора": "Holdoff",
    "По времени": "By time",
    "Условие": "Condition",
    "T1 / время": "T1 / time",
    "Стандарт": "Standard",
    "Синхро": "Sync",
    "Любая строка": "Any line",
    "Выбранная строка": "Selected line",
    "Строка": "Line",
    "Поле": "Field",
    "Уровень и фронт задаются в панели справа; для slew/runt — ещё верхний уровень ниже":
      "Level and edge are set in the right panel; slew/runt also need the upper level below",
    "Принудительный запуск": "Force trigger",

    // ---- measurements
    "Статистика измерений": "Measurement statistics",
    "Частотомер": "Counter",
    "Размах": "Pk-Pk",
    "Макс": "Max",
    "Мин": "Min",
    "Амплитуда": "Amplitude",
    "Верх": "Top",
    "Основание": "Base",
    "Среднее": "Mean",
    "Среднее за период": "Cycle mean",
    "RMS за период": "Cycle RMS",
    "Выброс спада": "Fall overshoot",
    "Предвыброс спада": "Fall preshoot",
    "Выброс фронта": "Rise overshoot",
    "Предвыброс фронта": "Rise preshoot",
    "Период": "Period",
    "Частота": "Frequency",
    "+Длительность": "+Width",
    "−Длительность": "−Width",
    "Спад": "Fall",
    "Пачка": "Burst width",
    "+Скважность": "+Duty",
    "−Скважность": "−Duty",
    "Фаза": "Phase",
    "↑→↑ первый": "↑→↑ first",
    "↑→↓ первый": "↑→↓ first",
    "↓→↑ первый": "↓→↑ first",
    "↓→↓ первый": "↓→↓ first",
    "↑→↑ последний": "↑→↑ last",
    "↑→↓ последний": "↑→↓ last",
    "↓→↑ последний": "↓→↑ last",
    "↓→↓ последний": "↓→↓ last",
    "Расфазировка": "Skew",
    "Добавить измерение на экран": "Add a measurement to the screen",
    "Параметр": "Parameter",
    "Прибор показывает до 5 измерений; новое вытесняет самое старое":
      "The scope shows up to 5 measurements; a new one replaces the oldest",
    "Добавить межканальное измерение": "Add a channel-to-channel measurement",
    "Убрать все измерения": "Clear all measurements",
    "Измерения на экране прибора": "Measurements on the scope screen",
    "Статистика": "Statistics",
    "Межканальные": "Channel to channel",

    // ---- cursors
    "Слежение": "Track",
    "Ручной режим прибор по SCPI не принимает (fw 1.3.27), только с панели":
      "Manual mode can't be set over SCPI (fw 1.3.27), only from the front panel",
    "X (время)": "X (time)",
    "Y (напряжение)": "Y (voltage)",
    "X и Y": "X and Y",
    "Положение курсоров": "Cursor positions",
    "Позиции в делениях от центра экрана (ручной режим)": "Positions in divisions from screen centre (manual mode)",
    "Значения курсоров": "Cursor values",

    // ---- math / FFT
    "Вольт/дел math": "Math volts/div",
    "Для + − × ÷ (прибор хранит ×10, учтено)": "For + − × ÷ (the scope stores ×10, handled)",
    "Смещение math": "Math offset",
    "В пикселях от центра, 50 = одно деление": "In pixels from centre, 50 = one division",
    "Инверсия math": "Math invert",
    "Окно FFT": "FFT window",
    "Прямоугольное": "Rectangular",
    "Блэкмана": "Blackman",
    "Ханна": "Hanning",
    "Хэмминга": "Hamming",
    "Единицы FFT": "FFT units",
    "Масштаб FFT": "FFT scale",
    "dB/дел: 0.1…20; Vrms: 0.001…20": "dB/div: 0.1…20; Vrms: 0.001…20",
    "Центр FFT": "FFT centre",
    "Положение FFT": "FFT position",
    "Гц/дел FFT": "FFT Hz/div",
    "Экран FFT": "FFT display",
    "Разделённый": "Split",
    "Во весь экран": "Full screen",
    "Только FFT": "FFT only",
    "Функция": "Function",
    "Операция": "Operation",
    "Источник A": "Source A",
    "Источник B": "Source B",
    "Интеграл": "Integral",
    "Производная": "Derivative",
    "Корень": "Square root",
    "«Применить» включает math-трассу на приборе. Выключить её можно только кнопкой Math на самом приборе: по сети прошивка 1.3.27 этого не умеет (проверено)":
      "“Apply” turns the math trace on. Only the Math key on the scope turns it off: firmware 1.3.27 can't do that over the network (verified)",

    // ---- reference
    "Ячейка": "Slot",
    "Показывать": "Show",
    "Только для сохранённой ячейки": "Only for a saved slot",
    "Сохранить в ячейку": "Save to slot",
    "Выключить опорные": "Hide references",

    // ---- display
    "Послесвечение": "Persistence",
    "1 с": "1 s",
    "5 с": "5 s",
    "10 с": "10 s",
    "30 с": "30 s",
    "Бесконечно": "Infinite",
    "Отрисовка": "Draw",
    "Векторы": "Vectors",
    "Точки": "Dots",
    "Сетка": "Grid",
    "Полная": "Full",
    "Половина": "Half",
    "Яркость луча": "Trace intensity",
    "Яркость сетки": "Grid intensity",
    "Меню на экране": "On-screen menu",

    // ---- history
    "История кадров": "Frame history",
    "Список кадров": "Frame list",
    "Список кадров на экране прибора": "Frame list on the scope screen",
    "Текущий кадр": "Current frame",

    // ---- mask
    "Тест по маске": "Mask test",
    "Допуск по X": "X tolerance",
    "Допуск по Y": "Y tolerance",
    "Тест запущен": "Test running",
    "Стоп при ошибке": "Stop on fail",
    "Звук при ошибке": "Beep on fail",
    "Показывать счётчики": "Show counters",
    "Результат": "Result",
    "Создать маску из текущего сигнала": "Create mask from the current signal",

    // ---- decode / bus trigger
    "Шина декодирования": "Decode bus",
    "Шина": "Bus",
    "Протокол": "Protocol",
    "Порог SCL": "SCL threshold",
    "Порог SDA": "SDA threshold",
    "R/W в адресе": "R/W in address",
    "Порог CLK": "CLK threshold",
    "Фронт CLK": "CLK edge",
    "Данные (MOSI)": "Data (MOSI)",
    "Порог данных": "Data threshold",
    "Кадр": "Frame",
    "По тайм-ауту CLK": "By CLK timeout",
    "Тайм-аут": "Timeout",
    "Порог CS": "CS threshold",
    "Бит в слове": "Bits per word",
    "Порог RX": "RX threshold",
    "Скорость": "Baud rate",
    "Бит данных": "Data bits",
    "Чётность": "Parity",
    "Чёт": "Even",
    "Нечёт": "Odd",
    "Стоп-биты": "Stop bits",
    "Уровень покоя": "Idle level",
    "Высокий": "High",
    "Низкий": "Low",
    "Порядок бит": "Bit order",
    "LSB первым": "LSB first",
    "MSB первым": "MSB first",
    "Порог": "Threshold",
    "Прибор не отдаёт настройки шин по SCPI: здесь показаны последние отправленные отсюда. Расшифровку смотрите на вкладке «Экран прибора».":
      "The scope doesn't report bus settings over SCPI: shown here are the last ones sent from this page. See the decoded data on the “Scope screen” tab.",
    "Отображение": "Display",
    "Таблица": "List",
    "Формат": "Format",
    "Строк в таблице": "List lines",
    "Синхронизация по шине": "Bus trigger",
    "Нет ACK": "No ACK",
    "7-бит адрес + данные": "7-bit address + data",
    "10-бит адрес + данные": "10-bit address + data",
    "Направление": "Direction",
    "Любое": "Any",
    "Запись": "Write",
    "Чтение": "Read",
    "Адрес": "Address",
    "Данные": "Data",
    "Тайм-аут кадра": "Frame timeout",
    "Бит": "Bit",
    "Шаблон (0/1/X)": "Pattern (0/1/X)",
    "Ошибка": "Error",
    "Сравнение": "Compare",
    "ID + данные": "ID + data",
    "Длина ID": "ID length",
    "11 бит": "11 bit",
    "29 бит": "29 bit",
    "Данные (256 = любые)": "Data (256 = any)",
    "Переключает синхронизацию в режим Serial. Прибор не отдаёт эти настройки по SCPI, здесь последние отправленные отсюда.":
      "Switches the trigger to Serial. The scope doesn't report these settings over SCPI; shown are the last ones sent from this page.",

    // ---- system / setups
    "Звук кнопок": "Key beep",
    "Заставка": "Screen saver",
    "1 мин": "1 min",
    "5 мин": "5 min",
    "10 мин": "10 min",
    "30 мин": "30 min",
    "60 мин": "60 min",
    "IP-адрес": "IP address",
    "Меняется только с панели прибора": "Changed only from the scope's front panel",
    "Сохранить настройки в ячейку": "Save setup to slot",
    "Перезаписать ячейку настроек прибора?": "Overwrite the scope's setup slot?",
    "Загрузить настройки из ячейки": "Recall setup from slot",
    "Текущие настройки прибора будут заменены. Продолжить?": "The scope's current settings will be replaced. Continue?",
    "Заводские настройки (Default)": "Factory defaults (Default)",
    "Сбросить прибор к заводским настройкам?": "Reset the scope to factory defaults?",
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
