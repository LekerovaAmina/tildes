# Tildes — бэкенд (Python + Django)

Django 5.1 + Django REST Framework + django-cors-headers + drf-spectacular. База — **только PostgreSQL** (16+).

## Установка

**Через Docker (рекомендуется)** — из корня репозитория: `docker compose --env-file .env -f infra/docker-compose.yml up --build`.
Контейнер `core` сам выполняет `migrate`, `load_content`, `load_scenarios` и `ensure_admin`. Подробнее — корневой `README.md`.
Команды Django в Docker: `docker compose -f infra/docker-compose.yml exec core python manage.py <команда>`.

**Без Docker (запасной вариант).** Нужен Python 3.10+ (`python --version`) и запущенный PostgreSQL. Сначала создайте базу и `.env` — см. раздел [PostgreSQL](#база-данных) ниже.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_content
python manage.py load_scenarios   # демо-сценарии звонков
python manage.py ensure_admin     # admin@admin.com / admin123, только для разработки
python manage.py runserver 8000
```

На macOS/Linux то же самое делают `sh setup.sh` (один раз) и `sh run.sh`.

- API: http://127.0.0.1:8000/api/levels/
- Документация API (Swagger UI): http://127.0.0.1:8000/api/docs/ — схема OpenAPI: http://127.0.0.1:8000/api/schema/
  (сохранить в файл: `python manage.py spectacular --file schema.yaml`)
- Админка (редактирование слов, тем, вопросов): http://127.0.0.1:8000/django-admin/ — сначала `python manage.py createsuperuser`
- Тесты: `python manage.py test learning`

## Структура

```
backend/
├── config/            настройки Django (settings.py, urls.py)
├── learning/          приложение
│   ├── models.py      схема БД: 24 таблицы (см. раздел «База данных»)
│   ├── services.py    баллы и их журнал, ранги, серия дней, взвешенная колода повторения
│   ├── views.py       API
│   ├── urls.py        маршруты /api/...
│   ├── admin.py       админка + журнал изменений (audit_log)
│   ├── data/content.json                    контент B2 (10 модулей, 225 слов, 50 вопросов)
│   └── management/commands/load_content.py  загрузка/обновление контента
├── db/schema.sql      справочный DDL для PostgreSQL 16
├── requirements.txt
├── Dockerfile, docker-entrypoint.sh   образ для Docker (infra/docker-compose.yml)
└── setup.sh / run.sh  запуск без Docker (macOS/Linux)
```

## База данных

24 таблицы (имена совпадают с макетом), плюс служебные таблицы Django (`django_*`, `auth_*`) и `authtoken_token` — токены входа.

| Группа | Таблицы |
|---|---|
| Пользователи | `users` (свой пользователь Django: email вместо логина, роли student / teacher / admin) |
| Контент | `levels` → `modules` → `lessons` → `lesson_blocks`, `words`, `texts`, `grammar_rules` (`grammar_table_rows`, `grammar_examples`), `quizzes` (`quiz_questions` → `quiz_options`); `media_files` |
| Админка | `audit_log` — кто, что и когда изменил в админке |
| Прогресс | `point_transactions`, `user_activity_days`, `user_word_progress`, `user_lesson_progress`, `user_step_progress`, `card_sessions` → `card_answers`, `quiz_attempts` → `quiz_attempt_answers` |

Зарезервированы на будущее: `listening_tasks`, `speaking_tasks`, `writing_tasks`.

- У контента есть статус `draft / review / published / archived`; API отдаёт только опубликованное.
- `users.points` — сумма записей `point_transactions` (хранится для быстрого рейтинга).
- В `content.json` у модуля 4 урока заданы только названиями, поэтому слова, грамматика, текст и тест модуля загружаются в его первый урок. Их можно разнести по урокам в админке — API соберёт тему обратно.

**PostgreSQL** (в Docker база создаётся автоматически — эти шаги нужны только для запуска без Docker):

1. В pgAdmin создайте пользователя (Login/Group Role) `tildes` с паролем и правом входа (Can login), затем базу `tildes` с владельцем `tildes`.
   Для запуска тестов (`python manage.py test`) пользователю нужно право создавать базы: `ALTER ROLE tildes CREATEDB;`
2. Скопируйте `.env.example` в `.env` (рядом с `manage.py`) и впишите пароль в `POSTGRES_PASSWORD`. Файл `.env` в git не попадает.
   Там же `DJANGO_ALLOWED_HOSTS` — домены, с которых Django принимает запросы (через запятую).
3. Драйвер `psycopg` входит в `requirements.txt`.
4. Создайте таблицы и загрузите контент: `python manage.py migrate`, затем `python manage.py load_content`.
5. Создайте администратора: `python manage.py createsuperuser` (email и пароль).

SQLite больше не поддерживается: старый `db.sqlite3` можно удалить.

## Пользователь и вход

Сайт сначала просит войти или зарегистрироваться (фронтенд не пускает дальше `/auth` без входа). API при этом по-прежнему умеет анонимный режим: без токена пользователь определяется по заголовку `X-Device-Id` — по нему создаётся запись в `users` с техническим email `<id>@device.tildes.local` и без пароля.

Вход по email и паролю — `learning/auth.py`, токены хранятся в таблице `authtoken_token`. Клиент шлёт `Authorization: Token <key>`; если заголовок есть, весь API (прогресс, карточки, рейтинг) работает от вошедшего пользователя. При регистрации с `X-Device-Id` анонимный пользователь устройства становится аккаунтом — баллы и прогресс сохраняются. Страница входа на сайте: http://localhost:5173/auth.

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/auth/register/` | `{email, password, name?}` → `{token, user}` (201) |
| POST | `/api/auth/login/` | `{email, password}` → `{token, user}`; неверный email или пароль → 401 `{detail}` |
| POST | `/api/auth/logout/` | удаляет токен (нужен `Authorization`) |
| GET | `/api/auth/me/` | `{user}` (нужен `Authorization`) |

Пароль проверяется стандартными валидаторами Django (≥ 8 символов, не только цифры, не из списка популярных). Вход и регистрация ограничены 20 запросами в минуту с IP (`AUTH_THROTTLE_RATE`).

Сотрудники входят в админку по email и паролю (`python manage.py createsuperuser`). Роль `teacher` (учитель) может менять только контент.

## API админ-панели

Для экрана `/admin` на фронтенде (макет Figma «Tildes — админ-панель»), код в `learning/panel_api.py`. Доступ с заголовком `Authorization: Token …`: контент — `IsTeacher` (teacher и admin), разделы «Пользователи», «Онлайн», «Журнал» — `IsAdmin` (`learning/permissions.py`). Все изменения пишутся в `audit_log`.

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/api/panel/dashboard/` | счётчики, покрытие уровней, черновики, активность учеников, последние изменения |
| GET | `/api/panel/search/?q=` | поиск по урокам и словам |
| GET / POST | `/api/panel/levels/` | уровни; создать уровень |
| PATCH | `/api/panel/levels/<code>/` | названия, описание, «виден ученикам» |
| GET / POST | `/api/panel/levels/<code>/modules/` | модули с уроками; создать модуль |
| POST | `/api/panel/levels/<code>/modules/reorder/` | `{ids}` — порядок модулей |
| PATCH | `/api/panel/modules/<id>/` | названия, эмодзи, цвет, статус |
| POST | `/api/panel/modules/<id>/lessons/` | новый урок (черновик) |
| GET / PATCH / DELETE | `/api/panel/lessons/<id>/` | конструктор урока: настройки, блоки, готовность к публикации |
| POST | `/api/panel/lessons/<id>/publish/` | опубликовать (только если все пункты готовности выполнены; иначе 400 `{detail, readiness}`, `ok` — `true`/`false`) |
| POST / DELETE | `/api/panel/lessons/<id>/blocks/…` | добавить или удалить блок `cards`, `grammar`, `text`, `quiz`; `reorder/` — порядок |
| GET / POST | `/api/panel/lessons/<id>/words/` | карточки урока; новая карточка |
| PATCH / DELETE | `/api/panel/words/<id>/` | изменить или удалить карточку |
| POST | `/api/panel/lessons/<id>/words/bulk/` | `{ids, action: publish \| delete}` |
| POST | `/api/panel/lessons/<id>/words/import/` | `{csv}` — строки `kz;ru;part_of_speech;example_kz;example_ru` |
| GET / PUT | `/api/panel/lessons/<id>/grammar/` | правило, таблица форм, примеры |
| GET / PUT | `/api/panel/lessons/<id>/text-quiz/` | текст для чтения и вопросы теста |
| POST | `/api/panel/media/` | загрузка картинки для карточки (multipart, поле `file`) |
| GET | `/api/panel/users/?q=&role=` | пользователи (только админ): поиск по имени/email, фильтр по роли; без пагинации — до 200 |
| GET | `/api/panel/users/<id>/` | карточка: уровень, баллы, регион, last_seen, дни занятий, история из audit_log |
| PATCH | `/api/panel/users/<id>/role/` | `{role}` — смена роли, запись в `audit_log`; свою роль менять нельзя |
| GET | `/api/panel/online/` | кто был на сайте за 5 минут (`users.last_seen_at`), гости — числом |

Готовность урока к публикации: название по-русски, не меньше 10 карточек, у грамматики есть объяснение и пример, есть текст, у каждого вопроса теста отмечен правильный ответ.

## API

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/levels/` | уровни A1–C1 (`available` — открыт ли) |
| GET | `/api/levels/b2/modules/` | список модулей уровня |
| GET | `/api/levels/b2/content/` | весь контент уровня одним запросом (так грузит фронтенд) |
| GET | `/api/levels/b2/path/` | путь по урокам: модули и уроки со статусом `locked` / `available` / `in_progress` / `completed` |
| GET | `/api/lessons/<id>/` | урок: шаги (`lesson_blocks`) со статусом `done` / `current` / `locked` и материал; закрытый урок — 403 |
| POST | `/api/lessons/<id>/steps/<block_id>/complete/` | шаг пройден (`user_step_progress`); предыдущий шаг не пройден или урок закрыт — 400 |
| GET | `/api/modules/<id>/` | модуль: слова, грамматика, текст, вопросы (без правильных ответов) |
| POST | `/api/modules/<id>/quiz/` | `{answers: [0,2,1,...]}` → результат, правильные ответы, баллы |
| GET | `/api/cards/review/?size=20` | колода «Повторение» из пройденных тем, трудные слова чаще |
| POST | `/api/cards/answer/` | `{word_id, result: "learned" \| "again"}` |
| POST | `/api/cards/complete/` | `{module_id}` — тема пройдена (`null` — повторение) |
| POST | `/api/topics/read/` | `{module_id, section: "words" \| "grammar" \| "text"}` — старый прогресс по темам, остаётся, пока фронтенд не перейдёт на уроки |
| GET / PATCH | `/api/progress/` | прогресс; PATCH `{name, level}` |
| POST | `/api/progress/reset/` | сбросить прогресс |
| GET | `/api/leaderboard/?region=&limit=100` | рейтинг учеников: `{top: [...], me: {place, points}}`; `me` — своё место, даже если не в top; без вкладки «Эта неделя» |

Все запросы (кроме контента) требуют заголовок `X-Device-Id` или `Authorization: Token <key>`.

## Баллы

«Я выучил» +10, «Учить ещё раз» +2, тема впервые +30, повтор +10, тест +5 за каждый правильный ответ сверх лучшего результата. Меняются в `learning/services.py` (`POINTS`) — и в `frontend/src/store/progress.jsx`, пока фронт считает локально.

## LLM (`learning/llm.py`)

Модели — через [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi): локальный прокси, который собирает бесплатные ключи разных провайдеров (Gemini, Groq, OpenRouter…) за одним OpenAI-совместимым API и сам переключается на следующую модель, когда у провайдера кончилась квота. Сервис `llm` в `infra/docker-compose.yml`, дашборд — http://localhost:3001.

1. `infra/.env` по шаблону `infra/.env.example`: `LLM_ENCRYPTION_KEY` (64 hex-символа, после первого запуска не менять).
2. `docker compose -f infra/docker-compose.yml up -d llm`, открыть http://localhost:3001, создать аккаунт (код настройки, если спросит, — в `docker compose logs llm`).
3. Страница **Keys**: добавить ключи провайдеров, в **Fallback Chain** расставить модели по приоритету, скопировать общий ключ `freellmapi-…` в `backend/.env` как `LLM_API_KEY`, перезапустить `core`.

```python
from learning.llm import chat, LLMError

try:
    answer = chat([{'role': 'user', 'content': 'Сәлем!'}], model='auto:fast')
except LLMError:  # LLM выключен (пустой LLM_API_KEY) или провайдеры недоступны
    ...
```

`model`: `auto` — по fallback-цепочке, `auto:fast` / `auto:smart`, или id модели (`gemini-2.5-flash`). Список: `GET http://localhost:3001/v1/models?available=true`, документация API: http://localhost:3001/v1/docs. Только для разработки и экспериментов: у бесплатных тарифов нет гарантий, квоты к вечеру кончаются. В тестах подменяйте `learning.llm.chat`.

## Звонки с персонажем (приложение `speaking`)

Ученик «созванивается» с персонажем по сценарию урока: читает фразы вслух (`read_aloud`) и отвечает на вопросы (`question`). Каждый ответ — аудио, которое проверяет ИИ-сервис через очередь (см. «ИИ-проверка ответов»). Таблицы: `characters`, `speaking_scenarios` (один на урок), `scenario_steps`, `call_sessions`, `call_answers`, `call_reports`, `voice_consents`.

| Кто | Метод и путь | Что делает |
|---|---|---|
| учитель | `GET` / `PUT /api/panel/lessons/{id}/scenario/` | сценарий урока: персонаж, статус, шаги (тип, текст kz/ru, эталон для `read_aloud` или примеры ответов для `question`). PUT заменяет целиком: шаги с `id` изменяются, без `id` — создаются, не переданные — удаляются |
| учитель | `GET /api/panel/scenarios/` | все сценарии по урокам |
| ученик | `GET` / `POST` / `DELETE /api/speaking/consent/` | согласие на запись голоса. Отзыв сразу удаляет все записи ученика |
| ученик | `GET /api/lessons/{id}/scenario/` | опубликованный сценарий, без эталонов |
| ученик | `GET` / `POST /api/calls/` | история звонков / начать звонок `{lesson_id}`. Без согласия — 403 `code=consent_required` |
| ученик | `POST /api/calls/{id}/answers/` | multipart `step_id`, `audio`, `duration_s` (для WAV не нужен) → **202**, ответ уходит в очередь ИИ. ≤ 60 с (или `max_seconds` шага), ≤ 5 МБ. Повтор шага заменяет запись |
| ученик | `POST /api/calls/{id}/finish/` | завершить звонок |
| ученик | `GET /api/calls/{id}/report/` | разбор: **202**, пока ИИ проверяет, **200**, когда готов |

Оценка: `read_aloud` — `(1 − WER) × 100` против текста шага. `question` — 100, если в ответе не меньше 2 слов (верного ответа у вопроса нет; примеры ответов ученик видит в разборе). Пропущенный шаг — 0. Итог — среднее по всем шагам сценария.

Разбор (`call_reports`): в каждом шаге — `hints` (3 подсказки воркера), для `read_aloud` — `words`, `letters`, `letter_errors`, а также `pace`; у непроверенного ответа (`status: failed`) — `error`, текст для ученика. На весь звонок: `tips` — 3 подсказки (сначала чаще встречавшиеся «что исправить»), `sounds` — казахские звуки по всем прочитанным фразам, `pace` — средний темп и паузы. `skills` — навыки 0…100 по тому, что умеет мерить ИИ: «Лексика» и «Грамматика» (проверка ответов на вопросы через LLM — `turns[].review`: исправленный ответ и ошибки с объяснением), «Произношение» (казахские звуки и точность по буквам), «Чтение вслух» (оценки read_aloud), «Беглость» (штрафы за паузы, долгий старт, темп), «Ответы на вопросы» (развёрнутость: 6+ слов — 100). Навык без данных не приходит; пропущенный шаг — 0, непроверенный не учитывается. `character` — персонаж сценария. У подсказок звонка есть `title`. Если LLM не ответил ни на один вопрос, «Лексики» и «Грамматики» в разборе нет.

Панель учителя: `GET /api/panel/ai/` — очередь ИИ-проверки звонков: сколько ответов в очереди, проверено и не проверено за сегодня, средняя оценка звонка, среднее время проверки, `stuck` (в очереди дольше 5 минут — воркер не запущен или ключи ядра и воркера не совпадают) и 20 последних звонков со статусом и причиной ошибок. Статусы ответов ИИ: `pending` / `done` / `failed` (старый `error` от прежнего воркера принимается как `failed`).

В «Готовности к публикации» урока есть пункт «Звонок»: нужен опубликованный сценарий хотя бы с одной репликой.

Демо-сценарии (первый урок каждого модуля) лежат в `speaking/fixtures/demo_scenarios.json`, их загружает `python manage.py load_scenarios` при старте `core`. Урок ищется по уровню и коду (`B2`, `1.1`). Сценарий, который у урока уже есть, не перезаписывается (`--force` — перезаписать).

Записи хранятся в `media/calls/` под случайными именами. Раз в сутки (cron) их нужно чистить:

```powershell
docker compose -f infra/docker-compose.yml exec core python manage.py purge_call_audio            # старше 90 дней
docker compose -f infra/docker-compose.yml exec core python manage.py purge_call_audio --dry-run  # только посчитать
```

Удаляются только файлы; транскрипты и оценки остаются. Срок задаёт `CALL_AUDIO_RETENTION_DAYS`, версию текста согласия — `VOICE_CONSENT_VERSION`: при новой версии согласие спрашивается заново.

## ИИ-проверка ответов (`learning/ai.py`)

Ядро не проверяет ответы само. `POST /api/ai/answers/` (поле `expected_text`, плюс `audio` (multipart) или `text`) создаёт строку в `ai_answers` со статусом `pending` и кладёт задачу `ai.process_answer` в очередь Celery `ai` (брокер Redis, `CELERY_BROKER_URL`, по умолчанию `REDIS_URL`). Задачу выполняет воркер `ai-service` (сервис `ai-worker`, профиль `ai`). Результат он присылает на `POST /api/internal/ai-results/<id>/` с заголовком `X-Internal-Key` = `AI_INTERNAL_KEY`. Статус и оценку ученик получает через `GET /api/ai/answers/<id>/`. Если Redis недоступен, ответ сразу получает статус `error`, а остальной сайт продолжает работать. Подробнее — `ai-service/README.md`.

## Перед продакшеном

Задайте переменные окружения `DJANGO_SECRET_KEY` и `DJANGO_DEBUG=0`, сузьте `ALLOWED_HOSTS` и `CORS_ALLOWED_ORIGINS` в `config/settings.py`, перейдите на PostgreSQL.

### Путь по урокам (`learning/path.py`)

Шаг урока — включённый `lesson_block` в порядке `sort_order`. Пройденные шаги лежат в `user_step_progress`, статус урока вычисляется: **закрыт** (предыдущий урок уровня не пройден), **доступен**, **в процессе** (часть шагов), **пройден** (все шаги). Первый урок уровня доступен всегда, следующий — после прохождения текущего; урок, где ученик уже прошёл шаг, обратно не закрывается. Учитель и админ видят всё, включая черновики. Шаги проходятся по порядку.
