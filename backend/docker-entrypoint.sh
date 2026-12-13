#!/bin/sh
# Выполняется при каждом старте контейнера core, перед основной командой (runserver или gunicorn).
# Шаги включаются переменными — на сервере (infra/env/*.env) часть из них выключена.
set -e

echo "==> Миграции"
python manage.py migrate --noinput

# SEED_CONTENT: always — каждый запуск (разработка), empty — только в пустую базу (сервер:
# правки учителей в панели не перезаписываются), never — не загружать
case "${SEED_CONTENT:-always}" in
  always)
    echo "==> Загрузка контента (data/content.json)"
    python manage.py load_content ;;
  empty)
    if python manage.py shell -c "from learning.models import Module; import sys; sys.exit(0 if Module.objects.exists() else 1)"; then
      echo "==> Контент уже есть — load_content пропущен"
    else
      echo "==> Пустая база: загрузка контента"
      python manage.py load_content
    fi ;;
  *) echo "==> load_content выключен (SEED_CONTENT=${SEED_CONTENT})" ;;
esac

echo "==> Демо-сценарии звонков (новые уроки; правки учителя не трогаются)"
python manage.py load_scenarios

if [ "${ENSURE_ADMIN:-1}" = "1" ]; then
  echo "==> Админ по умолчанию (только для разработки)"
  python manage.py ensure_admin || echo "ensure_admin пропущен"
fi

if [ "${COLLECTSTATIC:-0}" = "1" ]; then
  echo "==> Статика Django-админки (collectstatic)"
  python manage.py collectstatic --noinput -v 0
fi

# Запускаем то, что передано в CMD (по умолчанию — runserver)
exec "$@"
