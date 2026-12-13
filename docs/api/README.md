# API Tildes

Все эндпоинты начинаются с `/api/`. Полное описание запросов и ответов — в Swagger
и в файле [`openapi.yaml`](openapi.yaml).

## Swagger (интерактивно)

Запустите проект (`docker compose -f infra/docker-compose.yml up --build`) и откройте:

- Swagger UI: http://localhost:8000/api/docs/
- Схема OpenAPI: http://localhost:8000/api/schema/

## Авторизация

Авторизация по токену DRF.

1. `POST /api/auth/login/` с телом `{"email": "...", "password": "..."}` вернёт `{token, user}`
   (регистрация: `POST /api/auth/register/` с `{email, password, name?}`).
2. В Swagger нажмите **Authorize** и введите `Token <token>`. Токен запоминается между перезагрузками.
3. В своих запросах передавайте заголовок `Authorization: Token <token>`.

## Группы эндпоинтов

| Префикс | Для кого | Что |
|---|---|---|
| `/api/auth/` | все | регистрация, вход, выход, текущий пользователь (`me`), восстановление пароля (`password/reset/`, `password/reset/confirm/`), вход через Google (`google/`) |
| `/api/me/` | вошедший пользователь (токен) | профиль: `GET`, `PATCH` — имя, уровень, регион |
| `/api/levels/`, `/api/modules/` | учащийся | уровни, модули, контент, отправка теста |
| `/api/levels/{code}/path/`, `/api/lessons/` | учащийся (учитель и админ — без замков) | путь по урокам, урок с шагами, «шаг пройден» |
| `/api/cards/` | учащийся | карточки: повторение, ответ, завершение сессии |
| `/api/topics/`, `/api/progress/`, `/api/leaderboard/` | учащийся | прочитанные темы, прогресс, рейтинг |
| `/api/panel/` | учитель и админ (`IsTeacher`) | админ-панель: уровни, модули, уроки, слова, грамматика, тесты, медиа |
| `/api/panel/users/`, `/api/panel/online/` | только админ (`IsAdmin`) | пользователи: список, карточка, смена роли; кто онлайн |

## `openapi.yaml`

[`openapi.yaml`](openapi.yaml) — снимок схемы API, сгенерированный из кода. Открыть его можно без
запуска проекта, например вставить в https://editor.swagger.io. По нему видно в PR, какие
эндпоинты изменились.

**Если вы изменили API, обновите схему в том же PR** (проект запущен в Docker):

```powershell
docker compose -f infra/docker-compose.yml exec core python manage.py spectacular --file openapi.yaml --validate
```
```powershell
Move-Item -Force backend\openapi.yaml docs\api\openapi.yaml
```

В контейнере `core` папка `/app` — это `backend/`, поэтому файл сначала появляется в `backend\`.
