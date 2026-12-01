# Как закинуть работу в Git

Репозиторий: https://github.com/LekerovaAmina/tildes
Основная ветка: `main`. Работа ведётся в отдельных ветках `feature/...`, а в `main` попадает через Pull Request.

Все команды выполняются в PowerShell из папки проекта:

```powershell
cd C:\Users\heroe\OneDrive\Desktop\tildes
```

---

## 1. Проверить, что изменилось

```powershell
git status
```

- красные файлы — изменены, но не добавлены в коммит;
- зелёные — уже добавлены (staged);
- `nothing to commit, working tree clean` — коммитить нечего.

Посмотреть сами изменения:

```powershell
git diff
```

## 2. Убедиться, что ты в своей ветке

```powershell
git branch
```

Текущая ветка отмечена `*`. **В `main` напрямую не коммитим.** Если ты в `main`, создай новую ветку:

```powershell
git checkout -b feature/короткое-название
```

Переключиться на уже существующую ветку:

```powershell
git checkout feature/postgres-swagger
```

## 3. Добавить файлы в коммит

Все изменения сразу:

```powershell
git add .
```

Или только конкретные файлы:

```powershell
git add core/settings.py DOCKER_GUIDE.md
```

> Не добавляй `.env`, пароли, ключи, `node_modules`, `__pycache__`. Проверь `git status` перед коммитом — если там такие файлы, их нужно внести в `.gitignore`.

## 4. Сделать коммит

```powershell
git commit -m "Коротко: что сделано"
```

Хорошее сообщение отвечает на вопрос «что делает этот коммит»: `Добавлен Swagger на /api/docs`, `Исправлен 401 при логине`.

## 5. Отправить на GitHub (push)

Первый пуш новой ветки:

```powershell
git push -u origin feature/короткое-название
```

Дальше в этой ветке достаточно:

```powershell
git push
```

Если при пуше ошибка `rejected ... fetch first` — на GitHub есть коммиты, которых нет у тебя. Подтяни их и пушни снова:

```powershell
git pull --rebase
```

```powershell
git push
```

## 6. Открыть Pull Request в `main`

Через сайт:

1. Открой https://github.com/LekerovaAmina/tildes
2. Появится жёлтая плашка **Compare & pull request** — нажми её
   (или вкладка **Pull requests → New pull request**, base: `main`, compare: твоя ветка).
3. Напиши заголовок и описание: что сделано, как проверить.
4. **Create pull request**.

Или через GitHub CLI (если установлен `gh`):

```powershell
gh pr create --base main --fill
```

## 7. Слить PR (merge)

После проверки на странице PR нажми **Merge pull request → Confirm merge**.
Затем обнови локальный `main`:

```powershell
git checkout main
```

```powershell
git pull
```

Ветку после слияния можно удалить:

```powershell
git branch -d feature/короткое-название
```

---

## Текущее состояние (на 01.12.2026)

- Ветка `feature/postgres-swagger` уже запушена на GitHub, незакоммиченных изменений нет.
- Она опережает `main` на 4 коммита (PostgreSQL + Swagger, Docker-окружение, правки гайда).
- **Осталось только шаг 6** — открыть Pull Request `feature/postgres-swagger → main` и слить его (шаг 7).

---

## Шпаргалка

| Что сделать | Команда |
|---|---|
| Что изменилось | `git status` |
| Новая ветка | `git checkout -b feature/имя` |
| Добавить всё | `git add .` |
| Коммит | `git commit -m "сообщение"` |
| Первый пуш ветки | `git push -u origin feature/имя` |
| Обычный пуш | `git push` |
| Подтянуть изменения | `git pull --rebase` |
| История | `git log --oneline -10` |
| Отменить изменения в файле (необратимо!) | `git restore путь/к/файлу` |
| Убрать файл из staged | `git restore --staged путь/к/файлу` |
