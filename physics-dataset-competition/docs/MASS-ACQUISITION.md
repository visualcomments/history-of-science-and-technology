# Массовый сбор первоисточников (физический датасет)

Модуль массового сбора научных статей, отчётов и исторических книг по 4 доменам
(**AERO**, **STR**, **RADAR**, **CTRL**) через официальные API. Система
право-гейтирована, вежлива к источникам и детерминирована.

## Источники (адаптеры)

| Адаптер | API | Что даёт |
|---|---|---|
| `openalex` | `api.openalex.org/works` | Open Access статьи, аннотации, PDF-ссылки |
| `arxiv` | `export.arxiv.org/api/query` | Препринты (физика, гидроаэродинамика, управление) |
| `crossref` | `api.crossref.org/works` | DOI, метаданные издателя, лицензии |
| `ntrs` | `ntrs.nasa.gov/api/citations/search` | Отчёты NACA/NASA (Public Domain) |
| `internet_archive` | `archive.org/advancedsearch.php` | Книги в общественном достоянии (до 1930 г.) |

## Использование

```bash
# Каталог встроенных тем поиска по доменам
python scripts/acquire_batch.py topics

# Массовый поиск (только метаданные) + опциональная загрузка в bronze
python scripts/acquire_batch.py mass \
    --domain AERO \
    --services openalex,arxiv,crossref,ntrs,internet_archive \
    --limit 10 \
    --out-manifest .local/physics-bronze/candidates.jsonl \
    --fetch --out-dir .local/physics-bronze
```

## Право-гейт и безопасность

- Скачиваются **только** материалы с `redistributable=True` (PD / CC0 / CC-BY);
- Только `https` и только хосты из allow-list (`download.py`);
- Байты кладутся **локально** (`.local/physics-bronze/`, вне git);
- Манифест содержит поля `abstract` (оригинал) и `abstract_ru` (перевод);
- Секреты (`OPENALEX_MAILTO`, `HF_TOKEN`) не логируются и не коммитятся;
- **Персональные данные слушателей не собираются и не хранятся.**

## Интеграция с харнессом

После сбора `manifest.jsonl` агент с `scientific-extraction-harness` в пакетном
режиме обходит манифест, извлекает числовые значения и условия эксперимента,
переводит аннотацию (`abstract` → `abstract_ru`) и валидирует записи по
`configs/schema/record.schema.json` (или `universal-record.schema.json`).

## CI

Workflow `.github/workflows/mass-acquisition.yml` по расписанию собирает
метаданные по всем доменам (без загрузки байтов), проверяет отсутствие токенов
и выгружает манифесты как артефакты.

## Secrets и переменные окружения

| Имя | Тип | Назначение |
|---|---|---|
| `OPENALEX_MAILTO` | repo **variable** | Контактный email для вежливого пула OpenAlex (не секрет) |
| `HF_TOKEN` | repo **secret** | Публикация датасета на Hugging Face (уже настроен) |
| `CROSSREF_MAILTO` | repo variable (опц.) | Контактный email для Crossref polite pool |
| `OPENALEX_API_KEY` | **secret** (опц.) | Ключ OpenAlex: дневной лимит ×10, постраничный обход дальше первой страницы. Передаётся заголовком `Authorization: Bearer`, в URL и манифесты не попадает |

### Проверка ключей

Перед сбором и перед публикацией проверьте ключи (значения не печатаются):

```bash
make physics-keys                          # заданы ли, нет ли кавычек/пробелов
make physics-keys ONLINE=1                 # + бесплатный запрос: OpenAlex /rate-limit, HF whoami
make physics-keys ONLINE=1 REQUIRE=HF_TOKEN   # перед публикацией в Hub
```

Коды: `0` — в порядке, `1` — ключ отклонён/не активирован/испорчен,
`2` — нет обязательной переменной, `3` — сервис недоступен. Для HF
печатается роль токена: с ролью `read` PR в датасет не создать.

Установка (без вывода значения в лог):

```bash
gh variable set OPENALEX_MAILTO --repo visualcomments/history-of-science-and-technology --body "you@example.org"
gh secret set HF_TOKEN --repo visualcomments/history-of-science-and-technology
```

Локальный запуск (токены — только из окружения, не из файлов):

```bash
export OPENALEX_MAILTO="you@example.org"
python physics-dataset-competition/scripts/acquire_batch.py mass --domain AERO \
    --services openalex,ntrs,internet_archive --limit 10 \
    --out-manifest .local/physics-bronze/candidates-AERO.jsonl --fetch
```

