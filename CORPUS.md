# CORPUS — корпус источников курса

Курс опирается на **верифицированный корпус** — библиотеку текстов,
по которым проверяются все цитаты и работает поиск. Сам репозиторий
GitHub включает только карту источников, правила цитирования и отчёт
проверки; полные тексты и индекс устанавливаются в рабочее пространство
(`COURSE_CORPUS_ROOT`) из архивов на **Hugging Face**
(`brics-edtech/histsci-corpus`), см. «Получение корпуса» ниже.

## Где живёт корпус

Путь к корпусу задаётся переменной окружения `COURSE_CORPUS_ROOT`:

```
<COURSE_CORPUS_ROOT>/
├── txt/          ← текстовые версии источников (UTF-8, *.txt)
├── index/        ← RAG-индекс: annoy.index, embeddings.npy, chunks.jsonl, config.json
├── sources/      ← исходные файлы (pdf/epub/djvu) каталога литературы
├── scripts/      ← рабочие скрипты локали (поиск, сборка, верификация)
└── catalog/      ← каталог литературы, план загрузки, логи
```

Инструменты репозитория (`make search`, `make verify`,
`tools/*.py`) используют `COURSE_CORPUS_ROOT` и не требуют фиксированных
путей. Индекс (эмбеддинги + чанки, точный косинусный поиск, `index.zip`
~254 МБ) и тексты (`texts.zip`, ~61 МБ) скачивает `make corpus-fetch`;
резервная схема через Google Диск — `docs/GOOGLE-DRIVE.md`.

## Получение корпуса (обязательный шаг развёртывания)

Курс **не готов к занятиям**, пока корпус не установлен: без текстов
цитируемый фрагмент нечем подтвердить. Поэтому получение корпуса — часть
развёртывания, а не отложенное действие обучающегося.

```
make corpus-fetch          # индекс + тексты, с проверкой SHA-256
make corpus-status         # только отчёт, ничего не скачивает
make corpus-fetch URL="<ссылка на индекс>" TEXTS_URL="<ссылка на тексты>"
make corpus-fetch FORCE=1  # переустановить, даже если корпус уже есть
```

Без `make` (любая ОС, включая Windows):

```
python tools/corpus_fetch.py
python tools/corpus_fetch.py --status
python tools/corpus_fetch.py --index-only     # только индекс
python tools/corpus_fetch.py --texts-only     # только тексты
```

`make index-fetch` сохранён для совместимости и делает то же, что
`make corpus-fetch`.

### Текущее состояние публикации (честно)

| Артефакт | Состояние | Что это значит |
|---|---|---|
| Индекс (`index-manifest.json`) | **опубликован** | версия `2026-11-07`, 638 файлов, 134 896 чанков, `index.zip` на Hugging Face, SHA-256 заполнены |
| Тексты (`txt/*.txt`) | **опубликованы** | `corpus-manifest.json`: `texts.zip` (Hugging Face, brics-edtech/histsci-corpus) с SHA-256 архива и каждого файла |

После `make corpus-fetch` `make verify` проверяет 64 цитаты курса (0 неудач).
Без корпуса `make verify` возвращает код 2 — «проверить нечем». Это **не**
означает, что цитаты неверны: подтвердить их локально нельзя. Если в манифесте
снова не окажется ссылки или она умрёт, `make corpus-fetch` напишет
`texts: no-url` или ошибку загрузки. Подставлять свою ссылку или собирать
«свой» корпус из случайных источников запрещено (см. правила цитирования в
`citations.md`) — вместо этого сообщите сопровождающему курса.

Что работает **без** текстов: `make session n=NN` (материал занятия),
`make assignment n=NN` (вопросы и задания), `make order` (порядок занятий),
`syllabus.md`, `lectures/`, `citations.md` и уже полученный отчёт
`verification/REPORT.md` (64 цитаты, 0 неудач — отчёт собран, когда корпус был
доступен локально).

Семантический поиск (`make search`) требует индекса, рабочего скрипта
`COURSE_CORPUS_ROOT/scripts/rag_search.py` (входит в `index.zip`) и пакетов
`numpy`, `fastembed`; `make serve` требует `scripts/rag_api.py`, которого в
архивах нет. `tools/status.py` проверяет каждое из этого и говорит прямо, чего
не хватает, а не молчит.

### Два артефакта, два манифеста

| Артефакт | Манифест | Что внутри |
|---|---|---|
| Индекс | `index-manifest.json` | `annoy.index`, `embeddings.npy`, `chunks.jsonl`, `config.json` |
| **Тексты** | `corpus-manifest.json` | `txt/*.txt` — тексты, по которым проверяются цитаты |

Оба нужны. Индекс без текстов находит фрагмент, но подтвердить его нечем,
поэтому `corpus_fetch.py` считает корпус неполным и говорит об этом прямо.

`corpus-manifest.example.json` — образец манифеста текстов; заполняется после
публикации архива (размер, SHA-256 архива, хэши каждого файла, `url`).

### Что делает загрузчик

1. Берёт ссылку из `--url` / `COURSE_INDEX_URL` (`--texts-url` /
   `COURSE_CORPUS_URL` для текстов), иначе — из манифеста.
2. Скачивает с учётом особенностей Google Диска (страница подтверждения для
   больших файлов; `gdown`, если установлен).
3. **Проверяет SHA-256 архива И каждого файла** до распаковки. Несовпадение —
   жёсткая остановка: артефакт повреждён, устарел или это не тот архив.
   Если хэшей нет — структурная проверка с явной пометкой «хэшем НЕ
   проверялось».
4. Устанавливает атомарно (`index/` → `index_old/`), чтобы неудачная загрузка
   не оставила полуразрушенный корпус на месте рабочего.

### Если что-то не так

| Симптом | Что делать |
|---|---|
| корпус отсутствует | `make corpus-fetch` |
| ссылка не работает / нет доступа | сообщить сопровождающему курса; **не** подставлять свою ссылку |
| не совпала контрольная сумма | остановиться, не использовать загрузку, сообщить ожидаемый и полученный хэш |
| `index/` есть, `txt/` пуст | догрузить тексты: цитаты проверять нечем |
| нет сети | сказать прямо; работать статически по `citations.md`, повторить позже |

CI (`tools/validate_course.py`) проверяет, что манифест с заполненным `url`
несёт `sha256` и хэши файлов: манифест без хэшей не отличает повреждённую
загрузку от исправной и валит сборку.

## Как собрать корпус

Корпус строится из каталога литературы (`catalog/`) стандартной
процедурой: загрузка источников → конвертация в `txt/` (включая DjVu) →
сборка RAG-индекса (`index/`). Конкретные команды зависят от локали и
задокументированы в каталоге; в репозитории хранится только карта
источников (`citations.md`) и верификация цитат.

## Что дают инструменты агента

| Инструмент | Что делает |
|---|---|
| `tools/rag_search.py` | локальный семантический поиск (нужен `COURSE_CORPUS_ROOT`) |
| `tools/verify_quotes.py` | проверка всех цитат курса по корпусу |
| `tools/session_material.py`, `tools/assignment_brief.py` | материал/задания занятия |
| `tools/status.py` | состояние репозитория и корпуса |
| `tools/rag_api.py`, `tools/serve_api.ps1` | локальный RAG-API (опционально) |

## Свободнолицензионные дополнения (2026-09)

В корпус добавлены статьи Wikipedia (CC BY-SA 4.0) по темам курса: история
науки в целом и по дисциплинам (математика, физика, астрономия, биология,
химия), научная и промышленная революции, радиолокация, беспилотные
системы, цифровые двойники, бионика, космическая гонка, история
вычислений и Интернета, искусственный интеллект — а также книга
У. Уэвелла «История индуктивных наук» (PD). Полный список и лицензии —
в PROVENANCE.md.

## Расширение корпуса 2026-11-07 (индекс 2026-11-07)

Корпус расширен с 364 до **581 файла**; индекс пересобран на GPU
(sentence-transformers + torch/CUDA; профиль курса сохранён: чанки
1400/140, модель paraphrase-multilingual-MiniLM-L12-v2, точный
косинусный поиск). Цель — гарантированное покрытие каждого из 30 занятий
(≥ 10 источников) и полный набор PD-первоисточников по упомянутым учёным.

### 1. PD-книги (Project Gutenberg, зеркало pglaf) — +54

| Тема | Добавлено |
|---|---|
| Дарвин/эволюция | Origin of Species (PG 22764), Descent of Man, Voyage of the Beagle, Foundations, Darwin and Natural Selection; Weismann ×2, Romanes, Mivart |
| Ламарк | Zoological Philosophy (EN + DE) |
| Галилей/астрономия | Sidereal Messenger (46036), Berry «Short History of Astronomy» |
| Математика | Heath «Archimedes», Heath «Copernicus of Antiquity» (Аристарх) |
| Химия | Лавуазье «Elements of Chemistry» + «Traité» (FR), Дальтон «New System», Менделеев «Principles of Chemistry», Shipley «Atomic Theory» |
| Электричество | Фарадей «Chemical History of a Candle» + «Experimental Researches in Electricity», Thompson «Michael Faraday», Лоренц «Maxwell's EM Theory», Chipman «Earliest Electromagnetic Instruments», Гальвани, Вольта, «Epitome of Electricity and Galvanism», Гильберт ×2, Шеele «Discovery of Oxygen», Торп «Priestley» |
| Геология | Лайель «Principles of Geology» + «Manual», Кювье «Theory of the Earth» |
| Биология/медицина | Клод Бернар (FR), Гельмгольц «Popular Lectures», Гиппократ, Весалий (Болл) |
| Пар/машины | «Steam Engine Explained» (42602), Ларднер, Rathbun, Hime «Gunpowder» |
| Вычислительная техника | Бэббидж «Passages» + «Calculating Engine» + «Exposition of 1851» |
| Авиация | Vivian «History of Aeronautics», Лилиенталь «Vogelflug» (DE) |
| Античность | Витрувий (лат. + англ. пересказ), Герон «Pneumatics» |
| Прочее | Рассел «Foundations of Geometry», Blades «Pentateuch of Printing» |

5 книг с зеркала 404 (Cajori, Hilbert, Poincaré, Newton Principia,
Sketch of Analytical Engine) — их эквиваленты уже есть в корпусе
(pd_principia, pd_foundationsgeom00hilbgoog и др.).

### 2. Wikipedia (CC BY-SA 4.0, с заголовком атрибуции) — +154

EN (~120): по всем 30 темам — History of science/technology/engineering,
Neolithic Revolution, Ancient Egyptian/Roman/Greek technology, Vitruvius,
Euclid, Archimedes, Al-Khwarizmi, Islamic Golden Age, House of Wisdom,
Needham question, Four Great Inventions, Gunpowder, Printing press,
Copernicus, De revolutionibus, Galileo, Telescope, Scientific revolution,
Newton, Principia, Leibniz, Royal Society, Steam engine, Newcomen, Watt,
Industrial Revolution, Faraday, Maxwell, Hertz, Radio, History of radar,
Phlogiston, Lavoisier, Priestley, Scheele, Dalton, Mendeleev, Periodic
table, Darwin, Origin of Species, Wallace, Haeckel, Bionics, Biomimetics,
Biomimicry, Soft robotics, Biomechatronics, Zhukovsky, History of
aviation, Wright brothers, Aerodynamics, Digital twin, Babbage,
Analytical engine, Ada Lovelace, Soviet science, Sputnik 1, Space Race,
Korolev, Tsiolkovsky, History of rocketry, AI, History of AI,
Cybernetics, NASA и др.

RU (~85): История науки, Неолитическая революция, Древний Египет,
Коперник, Галилео Галилей, Исаак Ньютон, Лейбниц, Паровая машина,
Промышленная революция, Фарадей, Максвелл, Герц, Радиолокация, Когерер,
Лавуазье, Менделеев, Дарвин, Геккель, Сеченов, Бионика, Биомиметика,
Жуковский, Кирпичёв, ЦАГИ, Бэббидж, Лавлейс, Спутник, Королёв,
Циолковский, Искусственный интеллект, Цифровой двойник, Беспилотный
летательный аппарат и др.

### 3. OA-статьи DOAJ (CC BY / CC BY-SA) — +20

Новая выборка принимает **только CC BY / CC BY-SA** (NC/ND исключены).
Тематика: неолитическая революция, древние укрепления, электромагнетизм
XIX в., дарвинизм и его рецепция, история микробиологии, цифровое
производство, датчики и цифровые двойники, история ракет. 12
нерелевантных статей (экономика, гидрология, атмосферная химия)
отфильтрованы. Манифест — `catalog/doaj-manifest-2026-11-07.json`.

### Проверка покрытия

Карта `catalog/sources-map.json` (генератор — `build-histsci/
build_sources_map.py` в каталоге сбора) фиксирует **≥ 10 источников на
каждое из 30 занятий** (минимум 10, максимум 42).

## Прежние расширения (2026-09-13)

Корпус вырос с 57 до 171 файла (47 781 чанка), затем до 364 (100 314
чанков, версия v2 — добавлены PD-первоисточники и статьи Wikipedia под
занятие 1).

| Категория | Файлов | Лицензия |
|---|---|---|
| `wikipedia__*.txt` | 96 | CC BY-SA 4.0 |
| `pd_*.txt` — первоисточники | 28 | общественное достояние |
| Прежний корпус | 47 | PD / документы правительства США |

| Категория | Файлов | Лицензия |
|---|---|---|
| `wikipedia__*.txt` | 96 | CC BY-SA 4.0 |
| `pd_*.txt` — первоисточники | 28 | общественное достояние |
| Прежний корпус | 47 | PD / документы правительства США |

**Первоисточники PD (`pd_*.txt`, Internet Archive OCR):** Коперник
«De Revolutionibus» (1543), Галилей «Dialogo» (1632), Бэкон «Novum
Organum» (1620), Декарт, Кантор, Гильберт, Буль, Евклид, Ньютон
«Principia», Бойль, Гук «Micrographia», Гильберт «On the Loadstone»,
Герц, Максвелл ×2, Гюйгенс, Фурье, Лаплас, Кельвин, Лавуазье (1790),
Менделеев ×2, Кекуле, Гарвей, Павлов, Тьюринг, Вольта.

**Удалено при чистке:** 2 пустых файла (0 байт) и 1 огрызок (Сеченов,
9 КБ) — они бы засорили индекс. Английский перевод «Диалога» Галилея
отклонён (HTTP 401, подписочный доступ) — взят итальянский оригинал.

Реконструируемая таблица лицензий и источников —
в `docs/corpus-new-sources.md`.

## Состав и лицензионная чистота

Корпус состоит из источников публичного достояния и документов
правительства США/NASA (public domain). Современные коммерческие издания
в корпус не включаются; появление недопустимых файлов выявляется на
этапе верификации и чистки индекса (`index_prune`). Список разрешённых
источников — в `citations.md`.

**Правило включения.** Текст попадает в корпус только если он в
общественном достоянии (подтверждено датой смерти автора и/или изданием
до 1923) либо под явной свободной лицензией (CC0 / CC-BY / CC-BY-SA).
«Открытый доступ без лицензии» (`oa_status: bronze`, `license: null`) —
не основание для включения: читать можно, распространять нельзя. Поэтому
современные книги Internet Archive (post-1923, только абонемент) и
OAPEN-записи без подтверждённой через Crossref лицензии в корпус не
вошли.