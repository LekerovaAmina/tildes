# План работ

Отмечай пункты по мере выполнения и обновляй этот файл в PR вместе с работой.

## Процесс и инфраструктура

- [x] Перевести проект на PostgreSQL, `ALLOWED_HOSTS` из `.env`, Swagger (drf-spectacular) — PR #1
- [x] Docker-окружение для разработки: `db`, `redis`, `core`, `frontend` — PR #1
- [x] Создать ветку `develop` от `main`
- [ ] Ревью Амины по PR #1 (был слит в `main` без ревью)
- [ ] Защита веток (ТЗ 10.5): `main` ✅, `develop` ⏳
- [ ] Проверить с нуля: `docker compose -f infra/docker-compose.yml up --build`
- [ ] Убрать гайды `DOCKER_GUIDE.md` и `GIT_GUIDE.md` из репозитория — PR #2 (→ main), PR #4 (→ develop)
- [ ] Документация `docs/` (ТЗ, LEARNING, план, api/) и `.github/` (шаблоны PR и Issue, CODEOWNERS)
- [ ] Перенести текст ТЗ в `docs/TZ.md`

## Фронтенд

- [ ] UI v2 по макету Figma — PR #3 (сейчас направлен в `main`, перенаправить в `develop`)
