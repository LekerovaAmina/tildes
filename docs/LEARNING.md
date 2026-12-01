# LEARNING: как разобраться в проекте Tildes

Документ для тех, кто впервые открыл репозиторий: что это за проект, как он устроен,
что почитать и в каком порядке.

## Что это за проект

**Tildes** — тренажёр казахского языка. Пользователь проходит уровни, а в них модули и уроки
(слова, грамматика, тексты, тесты), повторяет слова карточками, набирает очки и видит себя в рейтинге.
Контент редактируется в админ-панели сайта (`/admin`).

| Часть | Технологии |
|---|---|
| Бэкенд | Python, Django 5.1, Django REST Framework, drf-spectacular (Swagger) |
| База | PostgreSQL 16 |
| Фронтенд | React 18, React Router, Vite |
| Запуск | Docker Compose: `db`, `redis`, `core`, `frontend` |

## Порядок знакомства

1. **Запустить проект** (нужен только Docker Desktop):
   ```powershell
   docker compose -f infra/docker-compose.yml up --build
   ```
   Сайт: http://localhost:5173, API: http://localhost:8000/api/
2. **Пройти сайт как пользователь**: регистрация, урок, карточки, рейтинг.
3. **Открыть Swagger** и вызвать пару запросов: см. [api/README.md](api/README.md).
4. **Зайти в админ-панель** http://localhost:5173/admin. Учётку администратора создаёт
   команда `ensure_admin` при старте контейнера `core` (см. `backend/README.md`).
5. **Прочитать код** в порядке из таблицы ниже.
6. **Разобраться с процессом работы**: ветки и PR, раздел ниже.

## Структура репозитория

| Путь | Что внутри |
|---|---|
| `backend/config/` | настройки Django (`settings.py`), корневые URL (`urls.py`) |
| `backend/learning/models.py` | модели: пользователь, уровни, модули, уроки, слова, тесты, прогресс |
| `backend/learning/urls.py` | все эндпоинты `/api/...` |
| `backend/learning/views.py` | API для учащегося: уровни, модули, карточки, прогресс, рейтинг |
| `backend/learning/auth.py` | регистрация, вход, выход по токену |
| `backend/learning/panel_api.py` | API админ-панели (`/api/panel/...`, только сотрудники) |
| `backend/learning/services.py` | бизнес-логика: очки и ранги, серии активных дней, колода карточек для повторения |
| `backend/learning/management/commands/` | `load_content` (загрузка контента из `data/content.json`), `ensure_admin` |
| `frontend/src/pages/` | страницы сайта |
| `frontend/src/panel/` | админ-панель сайта |
| `frontend/src/api/client.js` | обращения к API |
| `frontend/src/store/` | состояние: авторизация, контент, прогресс, карточки |
| `infra/docker-compose.yml` | запуск всего проекта |
| `docs/` | документация: ТЗ, план, API |
| `.github/` | шаблоны PR и Issue, CODEOWNERS |

## Как устроена работа с кодом

```
main     ← стабильная версия; только через PR из develop
develop  ← общая рабочая ветка; только через PR с ревью
feature/<задача>, fix/<что>, docs/<что>  ← твоя ветка под одну задачу
```

1. `git checkout develop` → `git pull` → `git checkout -b feature/<задача>`
2. Работа, `git add`, `git commit`, `git push -u origin feature/<задача>`
3. PR в **`develop`**. Описание заполняется шаблоном, ревьюер назначается по `CODEOWNERS`
4. Ревью → **Approve** → **Merge**

На `main` и `develop` включена защита: прямой `git push` запрещён, нужен PR с одобрением.

## Что почитать

- Django REST Framework, туториал: https://www.django-rest-framework.org/tutorial/quickstart/
- drf-spectacular: https://drf-spectacular.readthedocs.io/
- React: https://react.dev/learn
- Vite: https://vite.dev/guide/
- Docker Compose: https://docs.docker.com/compose/gettingstarted/
- Pull Request на GitHub: https://docs.github.com/ru/pull-requests
