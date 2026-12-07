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

## Проверка полного текста по одному запросу

Из корня репозитория:

```bash
make physics-search DOMAIN=STR QUERY="aluminum fatigue" LIMIT=10 EVIDENCE=3
```

Без `EVIDENCE` поиск оставляет только метаданные. При поиске дубли по DOI
объединяются до ограничения выдачи. Если DOI отсутствует, используются
идентификатор и имя сервиса. В группе предпочтение отдаётся записи с
разрешённой ссылкой на скачивание.

`EVIDENCE=3` проверяет до трёх допустимых к загрузке источников и сохраняет
их в `.local/physics-bronze/evidence/`. Для PDF с текстовым слоем нужен
`pdftotext` из Poppler. В `full_text_evidence` сохраняются URL и хэш файла,
а для находок — страница PDF (нумерация с 1), строка извлечённого текста и
фрагмент. Проверка отмечает подписи, возможные строки таблиц и числа с
известными единицами. Такие признаки нужно сверить с источником. HTML,
сканы без текста и графики без текстового слоя автоматически не разбираются.

## Переранжирование по заголовкам и аннотациям

Опциональная установка зависимостей для Linux с CPU:

```bash
python3 -m venv .local/venv
.local/venv/bin/python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0'
.local/venv/bin/python -m pip install 'sentence-transformers==5.1.2' 'transformers<5'
```

```bash
make physics-search PY=.local/venv/bin/python DOMAIN=STR QUERY="aluminum fatigue" LIMIT=10 RERANK=1
```

`RERANK=1` оценивает до `3 × LIMIT` уникальных кандидатов, сравнивая исходный
запрос с заголовком и аннотацией. В JSONL записывается `rerank_score` и остаются
первые `LIMIT` работ. Если задан `EVIDENCE`, проверка полных текстов идёт
после пересортировки. Отдельный индекс статей для этого режима не нужен.

По умолчанию используется многоязычная модель
[mmarco-mMiniLMv2-L12-H384-v1](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1),
подходящая для русскоязычных и смешанных запросов.
При первом запуске веса и токенизатор (около 493 МБ) скачиваются с Hugging Face
и сохраняются в локальном кэше. Веса в репозитории не хранятся.
Через `RERANK_MODEL` можно выбрать другую модель или уже скачанный локальный
каталог совместимой модели с весами safetensors.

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

