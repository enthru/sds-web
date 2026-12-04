# REST API

[English](../en/api.md) · **Русский** · [Руководство пользователя](user-guide.md)

Всё, что делает интерфейс, идёт через этот HTTP API, так что им могут пользоваться
и скрипты. Интерактивная документация (OpenAPI) — на `/api/docs`. В примерах адрес
`http://localhost:8000`.

Авторизации нет: если сервис доступен не только вам, закройте его.

## Ошибки

| Код | Когда | Тело |
|-----|-------|------|
| `400` | неверный аргумент | `{"error": "unknown action bogus"}` |
| `404` | неизвестный id функции или группа | `{"detail": "no such group"}` |
| `409` | экспорт осциллограммы выключенного канала | `{"detail": "channel off: C2"}` |
| `503` | прибор недоступен или не ответил | `{"error": "scope … offline: …", "offline": true}`, заголовок `Retry-After: 2` |

Пока прибор выключен, любой запрос к нему сразу получает `503` без обращения к
сети; сервер переподключается в фоне.

## Осторожно с записью

Прошивка роняет SCPI-службу примерно после сотни записей за несколько минут
(возвращает только перезагрузка по питанию) и может молча игнорировать настройки,
пришедшие чаще ~0,5 с. Чтение можно опрашивать сколько угодно; записи делайте с
паузами и не перебирайте настройки в цикле.

## Здоровье сервиса

### `GET /healthz`
Жив ли веб-сервис; к прибору не обращается. Для проб k8s.
```json
{"ok": true, "scope_online": true}
```

### `GET /readyz`
Отвечает ли сам прибор (`503`, если нет). Не для проб k8s: выключенный прибор
вывел бы UI из Service.
```json
{"ok": true, "idn": "Siglent Technologies,SDS1202X-E,…,1.3.27"}
```

## Состояние и данные прибора

### `GET /api/info`
Неизменные сведения: идентификатор (`null`, пока прибор выключен), адрес, каналы,
шаги 1-2-5 для В/дел и время/дел, включена ли SCPI-консоль.
```json
{"idn": "Siglent Technologies,SDS1202X-E,…,1.3.27", "host": "192.168.100.26",
 "channels": ["C1", "C2"], "vdiv_steps": [0.0005, 0.001, …, 10],
 "tdiv_steps": [1e-09, 2e-09, …, 100], "console": true}
```

### `GET /api/state`
Текущие настройки. Вкл/выкл каналов, режим и статус синхронизации читаются при
каждом вызове, остальное кэшируется до 3 с (сбрасывается любой записью через этот
сервис).
```json
{
  "channels": {
    "C1": {"on": true, "vdiv": 2.0, "ofst": 0.0, "cpl": "A1M", "attn": 10.0,
           "bwl": false, "unit": "V", "invert": false},
    "C2": {"on": false, …}
  },
  "timebase": {"tdiv": 0.0002, "delay": -0.0, "sara": 500000000.0,
               "msiz": "1.4M", "acqw": "SAMPLING"},
  "acquire": {"mode": "SAMPLING", "averages": 16, "msiz": "1.4M",
              "msiz_options": ["14K", "140K", "1.4M", "14M"], "sinx": true},
  "trigger": {"type": "EDGE", "source": "C1", "level": 0.0, "slope": "POS",
              "mode": "AUTO", "status": "Trig'd"}
}
```
`cpl`: `D1M` (DC), `A1M` (AC) или `GND`. `averages` — последнее число усреднений,
замеченное в режиме усреднения.

### `GET /api/measure/{ch}`
Автоматические измерения прибора для `C1` или `C2` в базовых единицах (В, с, Гц, %).
`null` там, где прибор показывает `****`. Пустой объект, если канал выключен
(запрос измерений включил бы канал).
```json
{"MAX": 0.52, "MIN": -0.51, "PKPK": 1.03, "AMPL": 1.0, "MEAN": 0.004, "RMS": 0.36,
 "PER": 1e-06, "FREQ": 1000000.0, "RISE": 2.9e-07, "FALL": 2.9e-07, "DUTY": 50.0, …}
```

### `GET /api/waveform?ch=C1,C2&points=1500`
Отображаемая осциллограмма для живого вида, сжатая до min/max-огибающей примерно
из `2 × points` отсчётов на канал (`points`: 100…20000, по умолчанию 2000).
Выключенные каналы пропускаются.
```json
{"channels": {"C1": {"t0": -3.5e-06, "dt": 2e-09, "n": 3500,
                     "idx": [0, 32, 35, 69, …], "v": [0.0, -0.208, -0.208, -0.392, …],
                     "vdiv": 0.2, "ofst": 0.0, "tdiv": 5e-07}},
 "ts": 1796286738.19}
```
Отсчёт `i` соответствует времени `t0 + idx[i] * dt` и напряжению `v[i]` (вольты);
`n` — сколько точек прочитано из прибора.

### `GET /api/export.csv?ch=C1,C2&full=true`
CSV: колонка `time_s` и по колонке `<канал>_V` на канал. `full=true` (по умолчанию)
читает всю запись (до 14 Мточек, долго), `full=false` — с разрешением живого вида.
`409`, если запрошенный канал выключен.

### `GET /api/screen.png?download=false`
Экран прибора в PNG (800 × 480), кэш 300 мс. `download=true` добавляет
`Content-Disposition: attachment`.

## Управление

### `POST /api/control`
```json
{"action": "vdiv", "ch": "C1", "value": 0.5}
```
Отвечает `{"ok": true}` после подтверждения прибора (`*OPC?`).

| `action` | `ch` | `value` |
|----------|------|---------|
| `run` | – | `"AUTO"` или `"NORM"` (в каком режиме запустить) |
| `stop`, `single`, `autoset`, `trig_50` | – | – |
| `trace` | `C1`/`C2` | `true` / `false` |
| `vdiv`, `ofst` | `C1`/`C2` | вольты (В/дел на конце щупа, смещение) |
| `cpl` | `C1`/`C2` | `"D1M"`, `"A1M"`, `"GND"` |
| `attn` | `C1`/`C2` | коэффициент щупа: 0.1 … 10000 (1-2-5) |
| `bwl`, `invert` | `C1`/`C2` | `true` / `false` |
| `tdiv` | – | секунды на деление |
| `delay` | – | задержка синхронизации, секунды |
| `trig_source` | – | `"C1"`, `"C2"`, `"EX"`, `"EX5"`, `"LINE"` |
| `trig_level` | канал-источник | вольты |
| `trig_slope` | канал-источник | `"POS"`, `"NEG"`, `"WINDOW"` |
| `acq_mode` | – | `"SAMPLING"`, `"PEAK_DETECT"`, `"AVERAGE"`, `"HIGH_RES"` |
| `averages` | – | 4, 16, 32, 64, 128, 256, 512, 1024 |
| `msiz` | – | глубина памяти из `state.acquire.msiz_options` |
| `sinx` | – | `true` (sin(x)/x) / `false` (линейная) |

### `POST /api/scpi`
Произвольная SCPI-команда, как в консоли интерфейса. С `SCPI_CONSOLE=0` выключено
(`403`).
```json
{"cmd": "TDIV?"}   →   {"reply": "5.00E-07"}
```
Команды записи отвечают `{"reply": ""}`. Двоичные запросы (`SCDP`, `…:WF?`)
отклоняются с `400`. Помните о побочных эффектах прибора: `Cx:PAVA?` и `Cx:WF?`
включают выключенный канал, `AVGA?` переключает сбор в усреднение.

## Функции прибора

Панель функций строится из реестра настроек, форм и действий (`app/features.py`).

Тексты для человека (подписи, подсказки, требования, единицы, подтверждения)
приходят на английском. Добавьте `?lang=ru` к `/api/features/schema` и
`/api/features/set`, чтобы получить их по-русски. Сообщения об ошибках всегда на
английском.

### `GET /api/features/schema?lang=ru`
```json
{"groups":   [{"id": "trigger", "label": "Синхронизация"}, …],
 "settings": [{"id": "C1.unit", "group": "channels", "label": "Единицы", "kind": "enum",
               "options": [{"value": "V", "label": "Вольты"}, …], "unit": "", "min": null,
               "max": null, "step": null, "help": "", "section": "CH1",
               "readonly": false, "requires": null}, …],
 "forms":    [{"id": "def", "group": "math", "title": "Функция", "help": "…",
               "write_only": false, "fields": […]}, …],
 "actions":  [{"id": "frtr", "group": "trigger", "label": "Принудительный запуск",
               "confirm": "", "arg": null}, …]}
```
Группы: `trigger`, `measure`, `cursor`, `math`, `reference`, `decode`, `history`,
`passfail`, `display`, `timebase`, `channels`, `save`, `system`. `kind`: `enum`,
`bool`, `num`, `int` или `text`; `requires` называет режим, от которого зависит
настройка.

### `GET /api/features/group/{group}`
Текущие значения группы и дополнительные данные некоторых групп (измерения на
экране, статистика, значения курсоров, число кадров истории).
```json
{"settings": {"pesu": "OFF", "dtjn": "OFF", "grds": "FULL", "ints.trace": 50.0,
              "ints.grid": 15.0, "menu": true},
 "forms": {}, "extra": {}}
```

### `POST /api/features/set?lang=ru`
```json
{"id": "ints.trace", "value": 60}   →   {"ok": true, "value": 60.0, "requires": null}
```
`value` — то, что прибор сообщил после записи. Если отличается от отправленного,
прибор значение не принял; `requires` подсказывает, какой режим нужен.

### `POST /api/features/form`
Несколько полей разом; имена полей — в схеме формы.
```json
{"id": "def", "values": {"op": "+", "a": "C1", "b": "C2"}}
→ {"ok": true, "sent": ["DEF EQN,'C1+C2'"]}
```
Форма `def` включает math-трассу; выключает её только кнопка Math на приборе.

### `POST /api/features/action`
```json
{"id": "frtr"}             →   {"ok": true, "sent": ["FRTR"]}
{"id": "sav", "arg": 3}    →   {"ok": true, "sent": ["*SAV 3"]}
```
Действия: `frtr` принудительный запуск, `pacl` убрать измерения, `pfcm` создать
маску, `refsa` сохранить опорную, `refcl` выключить опорные, `sav` / `rcl`
сохранить / загрузить ячейку настроек `arg` (1–20), `rst` заводской сброс.

### `GET /api/features/setup.xml` · `POST /api/features/setup.xml`
Скачать все настройки прибора или загрузить сохранённые ранее (тело запроса —
XML, до 512 КиБ).
```sh
curl -o setup.xml http://localhost:8000/api/features/setup.xml
curl --data-binary @setup.xml -H 'content-type: application/xml' \
     http://localhost:8000/api/features/setup.xml
```

### `GET /api/features/math`
Math-осциллограмма (не FFT) в делениях экрана: `{"div": [...], "n": 700}`.

## Примеры

```sh
# выключить CH2 и прочитать частоту CH1
curl -s -X POST localhost:8000/api/control -H 'content-type: application/json' \
     -d '{"action":"trace","ch":"C2","value":false}'
curl -s localhost:8000/api/measure/C1 | jq .FREQ

# сохранить экран
curl -s -o screen.png localhost:8000/api/screen.png
```

```python
import requests
base = "http://localhost:8000"
requests.post(f"{base}/api/control", json={"action": "tdiv", "value": 1e-3}).raise_for_status()
w = requests.get(f"{base}/api/waveform", params={"ch": "C1", "points": 1000}).json()["channels"]["C1"]
times = [w["t0"] + i * w["dt"] for i in w["idx"]]
volts = w["v"]
```
